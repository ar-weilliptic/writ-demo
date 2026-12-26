"""What both agent processes share: their own Weilliptic identity, a tool client and start/stop. No LLM."""
import os, sys, threading, time
from common import post, serve
from identity import Identity

NAME, PORT, TOOLS_URL = sys.argv[1], int(sys.argv[2]), sys.argv[3]
ME = Identity(os.environ["WEIL_AGENT_IDENTITY"], os.environ["WEIL_AGENT_SECRET_KEY"], os.environ["SENTINEL_HOST"])
PACE = float(os.environ.get("AGENT_PACE", "1.5"))
LOCK = threading.Lock()
run = {"id": 0, "running": False, "trace": [], "done": 0}


def use_tool(job, tool, args):
    """Returns True if the tool ran. The tool server, not this process, makes the check."""
    call = {"tool": tool, "args": args, **job["delegation"]}
    r = post(TOOLS_URL + "/call", {"agent": NAME, "call": call, "auth": ME.sign(call)}, timeout=30)
    with LOCK:
        if run["id"] == job["id"]:
            run["trace"] += [{**t, "agent": NAME, "at": time.time()} for t in r["trace"]]
            run["done"] += "result" in r
    return "result" in r


def active(job):
    return run["id"] == job["id"]


def main(work):
    def body(job):
        try:
            work(job)
        finally:
            with LOCK:
                if active(job):
                    run["running"] = False

    def start(b, _):
        with LOCK:
            run.update(id=run["id"] + 1, running=True, trace=[], done=0)
            job = {"id": run["id"], "delegation": b["delegation"]}
        threading.Thread(target=body, args=(job,), daemon=True).start()
        return {"ok": True}

    def reset(_b, _h):
        with LOCK:
            run.update(id=run["id"] + 1, running=False, trace=[], done=0)
        return {"ok": True}

    def state(_b, _h):
        with LOCK:
            return {k: run[k] for k in ("running", "trace", "done")}

    serve(PORT, {"/run": start, "/reset": reset, "/state": state})
