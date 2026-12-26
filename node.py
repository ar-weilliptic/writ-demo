"""Stand-in for one WeilChain node. Four run at once, each with its own file.

A node votes for a new entry only if it extends the chain that node already holds.
This is a simple majority vote led by authority.py, not WeilChain's consensus protocol.
"""
import json, os, sys, threading
from common import digest, first_break, post, serve

PATH, PORT, PEERS = sys.argv[1], int(sys.argv[2]), sys.argv[3:]
LOCK = threading.Lock()


def load():
    with open(PATH) as f:
        return json.load(f)


def extends(log, e):
    return e["seq"] == len(log) + 1 and e["prev"] == (log[-1]["hash"] if log else "0" * 64) and digest(e) == e["hash"]


def vote(b, _):
    with LOCK:
        return {"yes": extends(load(), b["entry"])}


def commit(b, _):
    with LOCK:
        log = load()
        if not extends(log, b["entry"]):
            return {"ok": False}
        log.append(b["entry"])
        with open(PATH + ".tmp", "w") as f:
            json.dump(log, f, indent=1)
        os.replace(PATH + ".tmp", PATH)
        return {"ok": True}


def push(b, _):
    """Ask every peer to accept this node's version of one entry."""
    with LOCK:
        entry = load()[b["seq"] - 1]
    return {"asked": len(PEERS), "accepted": sum(post(p + "/vote", {"entry": entry})["yes"] for p in PEERS)}


def status(_b, _h):
    with LOCK:
        log = load()
    return {"self_check": first_break(log) is None, "head": log[-1]["hash"] if log else "0" * 64, "count": len(log)}


serve(PORT, {"/vote": vote, "/commit": commit, "/push": push, "/status": status})
