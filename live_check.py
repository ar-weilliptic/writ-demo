"""Check two real agent identities against a real Sentinel, through the demo's own tool server.

    export SENTINEL_HOST=https://sentinel.weilliptic.ai
    export WEIL_PAYMENTS_RULE="payments.<your org>"
    export WEIL_AGENT_A_IDENTITY=weil_...   WEIL_AGENT_A_SECRET_KEY=...
    export WEIL_AGENT_B_IDENTITY=weil_...   WEIL_AGENT_B_SECRET_KEY=...
    .venv-weil/bin/python live_check.py

No money moves. Each check makes the SDK publish a verdict to your organization's real record.
Run it, revoke one agent, run it again: that agent should flip to DENIED.
"""
import os, socket, subprocess, sys, time
from common import post
from identity import Identity

need = ["SENTINEL_HOST", "WEIL_PAYMENTS_RULE"] + [f"WEIL_AGENT_{x}_{k}" for x in "AB" for k in ("IDENTITY", "SECRET_KEY")]
missing = [n for n in need if not os.environ.get(n)]
if missing:
    sys.exit("Set these first: " + ", ".join(missing))

with socket.create_server(("127.0.0.1", 0)) as s:
    port = s.getsockname()[1]
clean = {k: v for k, v in os.environ.items() if not k.endswith("_SECRET_KEY")}  # the tool server never needs them
server = subprocess.Popen([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools.py"), str(port)], env=clean)
failed = False
try:
    for _ in range(200):
        try:
            socket.create_connection(("127.0.0.1", port), 0.1).close()
            break
        except OSError:
            time.sleep(0.05)
    for x in "AB":
        try:
            who = Identity(os.environ[f"WEIL_AGENT_{x}_IDENTITY"], os.environ[f"WEIL_AGENT_{x}_SECRET_KEY"], os.environ["SENTINEL_HOST"])
            call = {"tool": "issue_refund", "args": {"customer": "C-1001", "amount_cents": 100}, "task": "live-check"}
            t = time.time()
            r = post(f"http://127.0.0.1:{port}/call", {"agent": x, "call": call, "auth": who.sign(call)}, timeout=300)
            print(f"Agent {x}: {'ALLOWED' if 'result' in r else 'DENIED, ' + r['denied']}  ({time.time() - t:.1f}s)")
        except Exception as e:
            failed = True
            print(f"Agent {x}: could not check, {type(e).__name__}: {e}")
finally:
    server.kill()
    server.wait()
sys.exit(failed)
