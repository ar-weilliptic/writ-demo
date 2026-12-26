"""Start everything: python3 run.py   (add --port N or --no-browser if needed)"""
import argparse, atexit, collections, json, os, secrets, signal, socket, subprocess, sys, tempfile, threading, time, uuid, webbrowser
from common import digest, post, serve, sign

HERE = os.path.dirname(os.path.abspath(__file__))
ap = argparse.ArgumentParser()
ap.add_argument("--port", type=int, default=8765)
ap.add_argument("--no-browser", action="store_true")
opt = ap.parse_args()

GROUPS = {"payables-agent": ["acme.payables"], "settlement-agent": ["acme.payments"],
          "payout-agent": ["acme.payments"], "refund-agent": ["acme.payments"],
          "dana": ["acme.payables", "acme.payments"], "alice": ["acme.marketing"]}
KEYS = {n: secrets.token_hex(32) for n in GROUPS}
TOKEN = secrets.token_hex(16)
DIR = tempfile.TemporaryDirectory(prefix="writ-demo-")
STORE = os.path.join(DIR.name, "authority.json")
LOCK = threading.RLock()
procs = {}


NODES = ["node1", "node2", "node3", "node4"]
ROGUE = "node3"
PAIR = ["payout-agent", "refund-agent"]
NODE_FILE = {n: os.path.join(DIR.name, n + ".json") for n in NODES}
SCRIPT = {**{n: "node.py" for n in NODES}, "authority": "authority.py", "tools": "tools.py", "tools2": "tools.py",
          "gateway": "gateway.py", "payout-agent": "agent_graph.py", "refund-agent": "agent_loop.py"}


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
    env = {**os.environ, "AUTHORITY_URL": URL["authority"], "PYTHONDONTWRITEBYTECODE": "1"}
    if name == "authority":
        env["ADMIN_TOKEN"] = TOKEN
    if name in PAIR:
        env["AGENT_KEY"] = KEYS[name]  # each agent process holds only its own key
    procs[name] = subprocess.Popen([sys.executable, os.path.join(HERE, SCRIPT[name]), *map(str, ARGS[name])], env=env)
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", P[name]), 0.1).close()
            return
        except OSError:
            time.sleep(0.05)
    raise RuntimeError(f"{name} did not start")


def stop(name):
    if name in procs:
        procs[name].kill()
        procs[name].wait()


def fresh_store():
    with open(STORE, "w") as f:
        json.dump({"principals": {n: {"key": KEYS[n], "groups": list(g)} for n, g in GROUPS.items()},
                   "originator_checks": False, "log": []}, f)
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
    env = {"agent": agent, "call": call, "sig": sign(KEYS[agent], call)}
    return post(URL["tools" if b["direct"] else "gateway"] + "/call", env, timeout=12)


def delegation(agent, person, task):
    return {"task": task, "originator": person, "originator_sig": sign(KEYS[person], {"task": task, "agent": agent})}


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
            admin("/membership", {"who": ["settlement-agent"], "group": "acme.payments", "member": a == "restore"})
        elif a in ("revoke_pair", "restore_pair"):
            admin("/membership", {"who": PAIR, "group": "acme.payments", "member": a == "restore_pair"})
        elif a == "run_pair":
            task = "task-" + uuid.uuid4().hex[:6]
            for n in PAIR:
                post(URL[n] + "/run", {"delegation": delegation(n, "dana", task)})
        elif a == "rewrite":
            return rewrite_history()
        elif a == "compare":
            return compare_nodes()
        elif a == "originator":
            admin("/originator", {"on": bool(b["on"])})
        elif a == "stop":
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
            row["decision"], row["reason"] = "allow", "all checks passed"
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
            admin("/membership", {"who": ["settlement-agent", *PAIR], "group": "acme.payments", "member": True})
            admin("/originator", {"on": False})
            post(URL["tools"] + "/reset", {})
            post(URL["tools2"] + "/reset", {})
            post(URL["gateway"] + "/reset", {})
        else:
            raise ValueError("unknown action")
    return {"ok": True}


def do_state(_b, _h):
    up = procs["authority"].poll() is None
    out = {"authority_up": up, "tools": post(URL["tools"] + "/state", {}), "gateway": post(URL["gateway"] + "/state", {}),
           "pair": {n: post(URL[n] + "/state", {}) for n in PAIR}}
    if up:
        try:
            out["authority"] = post(URL["authority"] + "/view", {})
        except Exception:
            out["authority_up"] = False
    return out


def shutdown():
    for n in list(procs):
        stop(n)
    DIR.cleanup()


atexit.register(shutdown)
signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
fresh_store()
for n in SCRIPT:
    start(n)
with open(os.path.join(HERE, "index.html"), "rb") as f:
    PAGE = f.read()
link = f"http://127.0.0.1:{opt.port}"
print(f"Writ demo: {link}   (Ctrl-C to stop)", flush=True)
if not opt.no_browser:
    threading.Timer(0.6, webbrowser.open, [link]).start()
try:
    serve(opt.port, {"/api/call": do_call, "/api/action": do_action, "/api/state": do_state}, PAGE)
except KeyboardInterrupt:
    pass
