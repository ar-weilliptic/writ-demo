"""What both agent processes share: their own Weilliptic identity, a tool client and start/stop. No LLM."""
import os, sys, threading, time
import weil_ai
from common import post, serve

NAME, PORT, TOOLS_URL = sys.argv[1], int(sys.argv[2]), sys.argv[3]
_identity = weil_ai.agent(identity=os.environ["WEIL_AGENT_IDENTITY"], secret_key=os.environ["WEIL_AGENT_SECRET_KEY"],
                         sentinel_host=os.environ["SENTINEL_HOST"])
PACE = float(os.environ.get("AGENT_PACE", "1.5"))
STEPS = int(os.environ.get("AGENT_STEPS", "12"))
LOCK = threading.Lock()
run = {"id": 0, "running": False, "trace": [], "done": 0, "error": "", "fast": False}


def bind(factory):
    """Build a framework agent under this process's Weilliptic identity."""
    return _identity(factory)()


def use_tool(job, agent, tool, args):
    """Call the tool server, signed as this agent. That server, not this process, makes the check."""
    call = {"tool": tool, "args": args, **job["delegation"]}
    r = post(TOOLS_URL + "/call", {"agent": NAME, "call": call, "auth": agent.get_auth_headers(body=call)}, timeout=30)
    with LOCK:
        if run["id"] == job["id"]:
            run["trace"] += [{**t, "agent": NAME, "at": time.time()} for t in r["trace"]]
            run["done"] += "result" in r
    return {"status": "done"} if "result" in r else {"status": "denied", "denied": r["denied"]}


def pause():
    """Wait between calls. Marking a removal shortens the gap at once, so the stop time is accurate to about a second."""
    began = time.time()
    while time.time() - began < (min(PACE, 1) if run["fast"] else PACE):
        time.sleep(0.05)


def active(job):
    return run["id"] == job["id"]


def main(work, framework):
    def body(job):
        try:
            work(job)
        except Exception as e:  # for example, Sentinel refused to sign for a revoked identity
            with LOCK:
                if active(job):
                    run["error"] = f"{type(e).__name__}: {e}"[:200]
        finally:
            with LOCK:
                if active(job):
                    run["running"] = False

    def start(b, _):
        with LOCK:
            run.update(id=run["id"] + 1, running=True, trace=[], done=0, error="", fast=False)
            job = {"id": run["id"], "delegation": b["delegation"]}
        threading.Thread(target=body, args=(job,), daemon=True).start()
        return {"ok": True}

    def reset(_b, _h):
        with LOCK:
            run.update(id=run["id"] + 1, running=False, trace=[], done=0, error="")
        return {"ok": True}

    def stop(_b, _h):
        with LOCK:
            run.update(id=run["id"] + 1, running=False)
        return {"ok": True}

    def mark(_b, _h):
        run["fast"] = True
        return {"ok": True}

    def state(_b, _h):
        with LOCK:
            return {"framework": framework, **{k: run[k] for k in ("running", "trace", "done", "error")}}

    serve(PORT, {"/run": start, "/reset": reset, "/stop": stop, "/mark": mark, "/state": state})
