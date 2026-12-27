"""Start everything. Normally run through ./start.command (options: --port N, --no-browser)."""
import argparse, atexit, collections, json, os, secrets, signal, socket, subprocess, sys, tempfile, threading, time, uuid, webbrowser
from common import digest, post, serve, usable_port
from identity import Identity
from principals import new_principal

HERE = os.path.dirname(os.path.abspath(__file__))
ap = argparse.ArgumentParser()
ap.add_argument("--port", type=int, default=8765)
ap.add_argument("--no-browser", action="store_true")
opt = ap.parse_args()
opt.port = usable_port(opt.port)
LIVE_VARS = ["SENTINEL_HOST", "WEIL_PAYMENTS_RULE"] + [f"WEIL_AGENT_{x}_{k}" for x in "AB" for k in ("IDENTITY", "SECRET_KEY")]
# The simulated scenes must never see the live settings: a real rule would make every simulated check fail.
CLEAN = {k: v for k, v in os.environ.items() if k not in LIVE_VARS}
CLEAN.setdefault("AGENT_STEPS", "30")

GROUPS = {"payables-agent": ["payables.acme"], "settlement-agent": ["payments.acme"],
          "payout-agent": ["payments.acme"], "refund-agent": ["payments.acme"],
          "dana": ["payables.acme", "payments.acme"], "alice": ["marketing.acme"]}
ORG = "acme"
PRINCIPALS, AUTH_KEYS = {}, {}
for _n in GROUPS:
    PRINCIPALS[_n], AUTH_KEYS[_n] = new_principal(_n)
TOKEN = secrets.token_hex(16)
DIR = tempfile.TemporaryDirectory(prefix="writ-demo-")
STORE = os.path.join(DIR.name, "authority.json")
LOG = open(os.path.join(DIR.name, "errors.log"), "a")  # expected refusals print long tracebacks; keep them off the terminal
LOCK = threading.RLock()
procs = {}


NODES = ["node1", "node2", "node3", "node4"]
ROGUE = "node3"
PAIR = ["payout-agent", "refund-agent"]
NODE_FILE = {n: os.path.join(DIR.name, n + ".json") for n in NODES}
SCRIPT = {**{n: "node.py" for n in NODES}, "authority": "sentinel_stub.py", "tools": "tools.py", "tools2": "tools.py",
          "gateway": "gateway.py", "payout-agent": "agent_langchain.py", "refund-agent": "agent_adk.py"}


def free_ports(names):
    socks = {n: socket.create_server(("127.0.0.1", 0)) for n in names}  # held together so none repeats
    ports = {n: s.getsockname()[1] for n, s in socks.items()}
    for s in socks.values():
        s.close()
    return ports


P = free_ports(SCRIPT)
URL = {n: f"http://127.0.0.1:{p}" for n, p in P.items()}
ARGS = {"authority": [STORE, P["authority"], *(URL[n] for n in NODES)], "tools": [P["tools"]], "tools2": [P["tools2"]],
        "gateway": [P["gateway"], URL["tools"]],
        "payout-agent": ["payout-agent", P["payout-agent"], URL["tools"]],
        "refund-agent": ["refund-agent", P["refund-agent"], URL["tools2"]],
        **{n: [NODE_FILE[n], P[n], *(URL[m] for m in NODES if m != n)] for n in NODES}}


def start(name):
    if name in procs and procs[name].poll() is None:
        return
    env = {**CLEAN, "SENTINEL_HOST": URL["authority"], "WEIL_ORG": ORG, "PYTHONDONTWRITEBYTECODE": "1", "LANGSMITH_TRACING": "false"}
    if name == "authority":
        env["ADMIN_TOKEN"] = TOKEN
    if name in PAIR:
        env["WEIL_AGENT_IDENTITY"], env["WEIL_AGENT_SECRET_KEY"] = PRINCIPALS[name]["identity"], AUTH_KEYS[name]  # each agent process holds only its own key
    procs[name] = subprocess.Popen([sys.executable, os.path.join(HERE, SCRIPT[name]), *map(str, ARGS[name])], env=env, stderr=LOG)
    for _ in range(600):  # the frameworks take a few seconds to import
        try:
            socket.create_connection(("127.0.0.1", P[name]), 0.1).close()
            return
        except OSError:
            time.sleep(0.05)
    sys.exit(f"{name} did not start:\n" + open(LOG.name).read()[-1500:])


def stop(name):
    if name in procs:
        procs[name].kill()
        procs[name].wait()


def fresh_store():
    with open(STORE, "w") as f:
        json.dump({"principals": {n: {**PRINCIPALS[n], "groups": list(g)} for n, g in GROUPS.items()}, "log": []}, f)
    for path in NODE_FILE.values():
        with open(path, "w") as f:
            f.write("[]")


def admin(path, body):
    return post(URL["authority"] + path, body, headers={"X-Admin": TOKEN})


def do_call(b, _):
    """Act as the agent: sign the call, then send it through the gateway or straight to the tool."""
    agent, person = b["agent"], b["originator"]
    task = b.get("task") or "task-" + uuid.uuid4().hex[:6]
    call = {"tool": b["tool"], "args": b["args"], **delegation(agent, person, task)}
    env = {"agent": agent, "call": call, "auth": WHO[agent].sign(call)}
    return env if b.get("sign_only") else send(b, env)


def send(b, env):
    return post(URL["tools" if b["direct"] else "gateway"] + "/call", env, timeout=40)


early = {}  # the payment signed just before an outage
OUTAGE_CALL = {"agent": "settlement-agent", "originator": "dana", "direct": False, "tool": "transfer_funds", "args": {
    "source_account": "operating", "destination_account": "Northwind Supply", "amount_cents": 900_000, "currency": "USD"}}


def handle_call(b, headers):
    """Sentinel signs for the agent, so during an outage an agent cannot even sign a new request.
    To reach the check itself, use a request that was signed just before the service stopped."""
    if procs["authority"].poll() is None:
        return do_call(b, headers)
    if any(b[k] != OUTAGE_CALL[k] for k in OUTAGE_CALL):
        raise RuntimeError("the agent cannot sign while the authorization service is down")
    return send(b, early["env"])


def delegation(agent, person, task):
    return {"task": task, "originator": person, "originator_auth": WHO[person].sign({"task": task, "agent": agent})}


def rewrite_history():
    """As the owner of one node: turn the last revocation into a grant and rebuild every later hash."""
    with open(NODE_FILE[ROGUE]) as f:
        log = json.load(f)
    at = next((i for i in reversed(range(len(log))) if log[i]["kind"] == "revoke"), None)
    if at is None:
        return {"error": "There is no revocation on this node to erase."}
    log[at]["kind"] = "grant"
    for i in range(at, len(log)):
        log[i]["prev"] = log[i - 1]["hash"] if i else "0" * 64
        log[i]["hash"] = digest(log[i])
    with open(NODE_FILE[ROGUE], "w") as f:
        json.dump(log, f)
    return {"seq": at + 1, **post(URL[ROGUE] + "/push", {"seq": at + 1})}


def compare_nodes():
    rows = [{"node": n, **post(URL[n] + "/status", {})} for n in NODES]
    head, votes = collections.Counter(r["head"] for r in rows).most_common(1)[0]
    for r in rows:
        r["agrees"] = r["head"] == head
    return {"nodes": rows, "agree": votes}


def do_action(b, _):
    a = b["action"]
    with LOCK:
        if a == "revoke" or a == "restore":
            admin("/membership", {"who": ["settlement-agent"], "group": "payments.acme", "member": a == "restore"})
        elif a in ("revoke_pair", "restore_pair"):
            admin("/membership", {"who": PAIR, "group": "payments.acme", "member": a == "restore_pair"})
        elif a == "run_pair":
            task = "task-" + uuid.uuid4().hex[:6]
            for n in PAIR:
                post(URL[n] + "/run", {"delegation": delegation(n, "dana", task)})
        elif a == "rewrite":
            return rewrite_history()
        elif a == "compare":
            return compare_nodes()
        elif a == "originator":
            for t in ("tools", "tools2"):
                post(URL[t] + "/originator", {"on": bool(b["on"])})
        elif a == "stop":
            early["env"] = do_call({**OUTAGE_CALL, "sign_only": True}, None)
            stop("authority")
        elif a == "start":
            start("authority")
        elif a == "verify":
            return post(URL["authority"] + "/verify", {})
        elif a == "tamper":  # edit the stored file directly, as someone with disk access would
            with open(STORE) as f:
                s = json.load(f)
            row = next((e for e in s["log"] if e.get("decision") == "deny"), None)
            if not row:
                return {"error": "There is no denied decision to edit yet."}
            row["decision"], row["payload"] = "allow", row["payload"].replace(" failed ", " passed ")
            with open(STORE, "w") as f:
                json.dump(s, f)
            return {"ok": True, "seq": row["seq"]}
        elif a in ("scene", "reset"):  # clean starting point; "reset" also clears the record
            for n in PAIR:
                post(URL[n] + "/reset", {})
            if a == "reset":
                stop("authority")
                fresh_store()
            start("authority")
            admin("/membership", {"who": ["settlement-agent", *PAIR], "group": "payments.acme", "member": True})
            for t in ("tools", "tools2"):
                post(URL[t] + "/originator", {"on": False})
                post(URL[t] + "/reset", {})
            post(URL["gateway"] + "/reset", {})
        else:
            raise ValueError("unknown action")
    return {"ok": True}


def do_state(_b, _h):
    up = procs["authority"].poll() is None
    out = {"live_url": live["url"], "authority_up": up, "tools_url": URL["tools"], "tools": post(URL["tools"] + "/state", {}), "gateway": post(URL["gateway"] + "/state", {}),
           "pair": {n: post(URL[n] + "/state", {}) for n in PAIR}}
    if up:
        try:
            out["authority"] = post(URL["authority"] + "/view", {})
        except Exception:
            out["authority_up"] = False
    return out


live = {"url": None}


def start_live():
    """With all the live settings present, run live.py alongside and link to it once it is ready."""
    port = usable_port(8766)
    p = procs["live"] = subprocess.Popen([sys.executable, os.path.join(HERE, "live.py"), "--no-browser", "--port", str(port)],
                                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if p.stdout.readline().startswith("Writ live"):
        live["url"] = f"http://127.0.0.1:{port}"
        print(f"Live network: {live['url']}", flush=True)
    else:
        print("The live network scene is unavailable; the other scenes work.\n" + p.stderr.read(), flush=True)


def shutdown():
    for n in reversed(list(procs)):
        if n == "live":
            procs[n].terminate()  # lets it stop its own agents
            procs[n].wait()
        else:
            stop(n)
    LOG.close()
    DIR.cleanup()


atexit.register(shutdown)
signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
print("Starting...", flush=True)
fresh_store()
for n in SCRIPT:
    start(n)
WHO = {n: Identity(PRINCIPALS[n]["identity"], AUTH_KEYS[n], URL["authority"]) for n in GROUPS if n not in PAIR}
with open(os.path.join(HERE, "index.html"), "rb") as f:
    PAGE = f.read()
link = f"http://127.0.0.1:{opt.port}"
print(f"Writ demo: {link}   (Ctrl-C to stop)", flush=True)
if all(os.environ.get(v) for v in LIVE_VARS):
    threading.Thread(target=start_live, daemon=True).start()
if not opt.no_browser:
    threading.Timer(0.6, webbrowser.open, [link]).start()
try:
    serve(opt.port, {"/api/call": handle_call, "/api/action": do_action, "/api/state": do_state}, PAGE)
except KeyboardInterrupt:
    pass
