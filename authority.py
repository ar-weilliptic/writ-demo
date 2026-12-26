"""Local stand-in for the IdentityToken, policy applets and the WeilChain record.

One process, one JSON file. Every decision and every change of authority is
appended to a hash chain once at least 3 of the 4 nodes (node.py) vote for it.
This is NOT WeilChain. This process alone evaluates each verdict and leads every vote.
"""
import datetime, hmac, json, os, sys, threading
from common import digest, first_break, post, serve, sign
from groups import satisfies

PATH, PORT, TOKEN = sys.argv[1], int(sys.argv[2]), os.environ["ADMIN_TOKEN"]
NODES, QUORUM = sys.argv[3:], 3
LOCK = threading.Lock()


def load():
    with open(PATH) as f:
        return json.load(f)


def save(s):
    tmp = PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(s, f, indent=1)
    os.replace(tmp, PATH)


def ask(node, path, entry):
    try:
        return post(node + path, {"entry": entry}, timeout=0.4)
    except Exception:
        return {}


def append(s, **fields):
    log = s["log"]
    e = {"seq": len(log) + 1, "time": datetime.datetime.now().isoformat(timespec="milliseconds"),
         **fields, "prev": log[-1]["hash"] if log else "0" * 64}
    e["hash"] = digest(e)
    yes = [n for n in NODES if ask(n, "/vote", e).get("yes") is True]
    if len(yes) < QUORUM:  # nothing is saved, so the caller fails closed
        raise RuntimeError(f"only {len(yes)} of {len(NODES)} nodes agreed")
    for n in yes:
        ask(n, "/commit", e)
    log.append(e)
    save(s)
    return e


# Policy "applets": they see the actual arguments of the call.
def payment_cap(args):
    cents = args.get("amount_cents")
    if type(cents) is not int or cents <= 0:
        return "amount must be a positive whole number of cents"
    if cents > 2_500_000:
        return "amount is over the $25,000 cap"


POLICIES = {"applet:payment-cap": payment_cap}


def decide(s, b):
    env = b["envelope"]
    who = s["principals"].get(env.get("agent"))
    if not who or not hmac.compare_digest(sign(who["key"], env["call"]), env.get("sig", "")):
        return "caller identity could not be verified"
    if not satisfies(b["requires"], set(who["groups"])):
        return f"agent does not satisfy {b['requires']}"
    if s["originator_checks"]:
        call = env["call"]
        person = s["principals"].get(call.get("originator"))
        claim = {"task": call.get("task"), "agent": env["agent"]}
        if not person or not hmac.compare_digest(sign(person["key"], claim), call.get("originator_sig") or ""):
            return "originator could not be verified"
        if not satisfies(b["requires"], set(person["groups"])):
            return f"originator {call['originator']} does not satisfy {b['requires']}"
    if b.get("policy"):
        rule = POLICIES.get(b["policy"])
        return rule(b["args"]) if rule else "unknown policy"


def check(b, _):
    with LOCK:
        s = load()
        why = decide(s, b)
        call = b["envelope"]["call"]
        e = append(s, kind="decision", decision="deny" if why else "allow", function=b["function"],
                   args=b["args"], agent=b["envelope"].get("agent"), originator=call.get("originator"),
                   task=call.get("task"), reason=why or "all checks passed")
        return {"allow": why is None, "reason": e["reason"], "seq": e["seq"]}


def admin(fn):
    def inner(b, headers):
        if not hmac.compare_digest(headers.get("X-Admin", ""), TOKEN):
            raise PermissionError("admin only")
        with LOCK:
            s = load()
            fn(s, b)
            return {"ok": True}
    return inner


@admin
def membership(s, b):
    """Change one or more agents in a single step, leaving a single entry."""
    g = b["group"]
    changed = [w for w in b["who"] if b["member"] != (g in s["principals"][w]["groups"])]
    if not changed:
        return
    for w in changed:
        groups = s["principals"][w]["groups"]
        groups.append(g) if b["member"] else groups.remove(g)
    append(s, kind="grant" if b["member"] else "revoke", agent=", ".join(changed), function=g,
           reason="changed by admin")


@admin
def originator(s, b):
    if s["originator_checks"] != b["on"]:
        s["originator_checks"] = b["on"]
        append(s, kind="setting", function="originator checks", reason="on" if b["on"] else "off")


def view(_b, _h):
    with LOCK:
        s = load()
    return {"log": s["log"], "originator_checks": s["originator_checks"],
            "groups": {k: v["groups"] for k, v in s["principals"].items()}}


def verify(_b, _h):
    with LOCK:
        log = load()["log"]
    broken = first_break(log)
    return {"ok": broken is None, "seq": broken, "count": len(log)}


serve(PORT, {"/check": check, "/membership": membership, "/originator": originator, "/view": view, "/verify": verify})
