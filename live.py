"""The on-screen demo against a real Sentinel: .venv-weil/bin/python live.py

Uses the same environment variables as live_check.py. Two agents run with your real identities, and you
revoke them in the Weilliptic console or CLI while they run. There is no stub and no simulated node here.
Every check makes the SDK publish a verdict to your organization's real record. No real money moves.
"""
import argparse, atexit, os, signal, socket, subprocess, sys, tempfile, threading, time, uuid, webbrowser
from common import post, serve, usable_port
from identity import live_settings

HERE = os.path.dirname(os.path.abspath(__file__))
ap = argparse.ArgumentParser()
ap.add_argument("--port", type=int, default=8766)
ap.add_argument("--no-browser", action="store_true")
opt = ap.parse_args()
opt.port = usable_port(opt.port)
AGENTS = live_settings()
PAIR = {"payout-agent": ("agent_langchain.py", "tools", AGENTS["A"]), "refund-agent": ("agent_adk.py", "tools2", AGENTS["B"])}
BASE = {**{k: v for k, v in os.environ.items() if not k.startswith("WEIL_AGENT_")}, "PYTHONDONTWRITEBYTECODE": "1", "LANGSMITH_TRACING": "false"}
BASE.setdefault("AGENT_PACE", "3")    # slow enough to go and revoke
BASE.setdefault("AGENT_STEPS", "200")  # once a removal is marked, calls are at most 1 second apart
procs, URL = {}, {}
RESULTS = os.environ.get("LIVE_RESULTS", os.path.join(HERE, "live-results.csv"))
SAVED, SAVE = set(), threading.Lock()
MARKS = {}  # agent -> when the presenter clicked to say it was removed
LOG = tempfile.NamedTemporaryFile("a", prefix="writ-live-", suffix=".log")  # tracebacks from expected refusals


def start(name, script, *args, **env):
    with socket.create_server(("127.0.0.1", 0)) as s:
        port = s.getsockname()[1]
    URL[name] = f"http://127.0.0.1:{port}"
    head = [name] if name in PAIR else []
    procs[name] = subprocess.Popen([sys.executable, os.path.join(HERE, script), *head, str(port), *args], env={**BASE, **env}, stderr=LOG)
    end = time.time() + 90  # loading an identity talks to the network
    while time.time() < end and procs[name].poll() is None:
        try:
            return socket.create_connection(("127.0.0.1", port), 0.1).close()
        except OSError:
            time.sleep(0.05)
    said = [l for l in open(LOG.name).read().splitlines() if l.strip()] or ["no answer within 90 seconds"]
    sys.exit(f"{name} could not connect. Check its identity, its key and SENTINEL_HOST.\n{said[-1]}")


def shutdown():
    for p in procs.values():
        p.kill()
        p.wait()


def action(b, _):
    if b["action"] == "run_pair":
        MARKS.clear()
        SAVED.clear()
        task = "task-" + uuid.uuid4().hex[:6]
        for n in PAIR:
            post(URL[n] + "/run", {"delegation": {"task": task}})
    elif b["action"] == "mark":
        now = time.time()
        for n in b["agents"]:
            if n in PAIR and n not in MARKS:
                MARKS[n] = now
                post(URL[n] + "/mark", {})
    elif b["action"] in ("stop_pair", "reset"):
        for n in PAIR:
            post(URL[n] + ("/stop" if b["action"] == "stop_pair" else "/reset"), {})
    else:
        raise ValueError("not available in live mode")
    return {"ok": True}


def timer(name, agent):
    """Seconds from the click to the last allowed call and to the refusal. The console's own save time is not visible here."""
    if name not in MARKS:
        return None
    at = {t["decision"]: t["at"] - MARKS[name] for t in agent["trace"]}  # the latest of each
    return {"refused": at.get("deny"), "last_allowed": at.get("allow"), "waiting": time.time() - MARKS[name]}


def save(name, agent, t):
    """Keep each measured stop, so nobody has to copy numbers off the screen."""
    with SAVE:
        if t and t["refused"] is not None and name in MARKS and name not in SAVED:
            SAVED.add(name)
            last = "" if t["last_allowed"] is None else f"{t['last_allowed']:.1f}"
            new = not os.path.exists(RESULTS)
            with open(RESULTS, "a") as f:
                if new:
                    f.write("time,sentinel,framework,refused_s_after_click,last_allowed_s_after_click\n")
                f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')},{os.environ['SENTINEL_HOST']},{agent['framework']},{t['refused']:.1f},{last}\n")


def state(_b, _h):
    pair = {n: post(URL[n] + "/state", {}) for n in PAIR}
    for n, a in pair.items():
        a["timer"] = timer(n, a)
        save(n, a, a["timer"])
    return {"host": os.environ["SENTINEL_HOST"], "rule": os.environ["WEIL_PAYMENTS_RULE"],
            "pair": pair}


atexit.register(shutdown)
signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
for t in ("tools", "tools2"):
    start(t, "tools.py")
for n, (script, tool, (identity, key)) in PAIR.items():
    start(n, script, URL[tool], WEIL_AGENT_IDENTITY=identity, WEIL_AGENT_SECRET_KEY=key)
with open(os.path.join(HERE, "index.html"), "rb") as f:
    PAGE = f.read().replace(b"<body>", b'<body data-live="1">')
link = f"http://127.0.0.1:{opt.port}"
print(f"Writ live: {link}   (Ctrl-C to stop)", flush=True)
if not opt.no_browser:
    threading.Timer(0.6, webbrowser.open, [link]).start()
try:
    serve(opt.port, {"/api/action": action, "/api/state": state}, PAGE)
except KeyboardInterrupt:
    pass
