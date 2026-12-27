"""Local stub of a Weilliptic Sentinel, so the real SDK can run without an account.

Beyond the checks, it stores the audit entries the LangChain and ADK adapters send. It does not verify their signatures.
It answers the five HTTP calls weil-ai 0.1.2 makes: fetch an agent wallet (two calls), sign a
payload, resolve an applet name, and execute an applet method (key_has_purpose, publish).
The wire format was read from the SDK source, not from a real Sentinel.

Published verdicts are appended to a hash chain once 3 of the 4 nodes (node.py) vote for them.
This is NOT WeilChain: this one process answers every check and leads every vote.
"""
import base64, datetime, gzip, hashlib, hmac, secrets, json, os, sys, threading
from coincurve import PrivateKey, PublicKey, ecdsa
from common import digest, first_break, post, serve

PATH, PORT, TOKEN = sys.argv[1], int(sys.argv[2]), os.environ["ADMIN_TOKEN"]
NODES, QUORUM, ORG = sys.argv[3:], 3, os.environ["WEIL_ORG"]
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
    if len(yes) < QUORUM:  # nothing is saved. The SDK ignores a failed publish and still allows the call
        raise RuntimeError(f"only {len(yes)} of {len(NODES)} nodes agreed")
    for n in yes:
        ask(n, "/commit", e)
    log.append(e)
    save(s)
    return e


def wallet_of(s, identity):
    return next(p for p in s["principals"].values() if p["identity"] == identity)


CHALLENGES = {}


def challenge(b, _):
    wallet_of(load(), b["identity"])
    CHALLENGES[b["identity"]] = secrets.token_hex(16)
    return {"challenge": CHALLENGES[b["identity"]]}


def agent_wallet(b, _):
    p = wallet_of(load(), b["identity"])
    if CHALLENGES.pop(b["identity"], None) != b["challenge"]:
        raise PermissionError("unknown challenge")
    parts = (b"WEIL-GETID-V1", b["identity"].encode(), b["challenge"].encode())
    message = b"".join(len(x).to_bytes(4, "big") + x for x in parts)
    der = ecdsa.cdata_to_der(ecdsa.deserialize_compact(bytes.fromhex(b["signature"])))
    if not PublicKey(bytes.fromhex(p["auth_public"])).verify(der, message):
        raise PermissionError("bad challenge signature")
    return {"type": "wallet", "xprv": p["token"], "external_accounts": [], "derived_accounts": [
        {"index": 0, "account_address": p["address"], "public_key": p["public"], "active_org": 0, "orgs": [{"org": ORG, "subgroup": ""}]}]}


def sign_payload(b, _):
    p = next(p for p in load()["principals"].values() if hmac.compare_digest(p["token"], b["wallet"]["xprv"]))
    message = json.dumps(b["payload"], separators=(",", ":"), sort_keys=True).encode()
    return {"signature": PrivateKey(bytes.fromhex(p["secret"])).sign_recoverable(message)[:64].hex()}


APPLETS = {}  # contract id -> (service, organization)


def applet_address(b, _):
    service, _, org = b["svc_name"].partition("::")
    if (service, org) not in (("identity", ORG), ("publisher", ORG), ("auditor", "weil")):
        return {"Err": f"{b['svc_name']} not found"}
    raw = (1).to_bytes(4, "big") + hashlib.sha256(b["svc_name"].encode()).digest()
    cid = base64.b32encode(raw).decode().lower().rstrip("=")
    APPLETS[cid] = (service, org)
    return {"Ok": cid}


def key_has_purpose(s, org, a):
    """Keys are "<subgroup>_<address>", or the bare address for organization-wide access."""
    for p in s["principals"].values():
        for g in p["groups"]:
            sub, _, o = g.rpartition(".")
            if o == org and a["key"] == (f"{sub}_" if sub else "") + p["address"]:
                return a["purpose"] == "Execution"
    return False


def publish(s, a):
    """All the SDK sends is one sentence: wallet, verdict and rule. No function, arguments or originator."""
    if a["topic"] != "security":  # the adapters also publish run traces; the stub accepts and ignores them
        return
    address, verdict, rest = a["payload"].split(" ", 2)
    name = next((n for n, p in s["principals"].items() if p["address"] == address), address[:12])
    append(s, kind="decision", decision="allow" if verdict == "passed" else "deny", agent=name,
           function=rest.removeprefix("@secured check for "), payload=a["payload"])


def audit(s, a):
    """What the framework adapters report about themselves: event, agent, tool, arguments, response."""
    log = json.loads(a["log"])
    name = next((n for n, p in s["principals"].items() if p["address"] == log.get("wallet")), "unknown")
    append(s, kind="audit", agent=name, function=log.get("tool") or log["event"], event=log["event"], payload=a["log"],
           args=log.get("args"))


def execute(raw, headers):
    part = raw.split(b"\r\n\r\n", 1)[1]
    boundary = headers["Content-Type"].split("boundary=")[1].encode()
    txn = json.loads(gzip.decompress(part.rsplit(b"\r\n--" + boundary, 1)[0]))["transaction"]["user_txn"]
    service, org = APPLETS[txn["contract_address"]]
    args = json.loads(txn["contract_input_bytes"])
    with LOCK:
        s = load()
        if (service, txn["contract_method"]) == ("identity", "key_has_purpose"):
            out = key_has_purpose(s, org, args)
        elif (service, txn["contract_method"]) == ("publisher", "publish"):
            out = publish(s, args)
        elif (service, txn["contract_method"]) == ("auditor", "audit"):
            out = audit(s, args)
        else:
            raise ValueError("unknown method")
    return {"status": "Finalized", "txn_result": json.dumps({"Ok": json.dumps(out)})}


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


def view(_b, _h):
    with LOCK:
        s = load()
    return {"log": s["log"], "groups": {k: v["groups"] for k, v in s["principals"].items()}}


def verify(_b, _h):
    with LOCK:
        log = load()["log"]
    broken = first_break(log)
    return {"ok": broken is None, "seq": broken, "count": len(log)}


serve(PORT, {"/get_agent_wallet_challenge": challenge, "/get_agent_wallet": agent_wallet, "/sign_payload": sign_payload,
             "/get_applet_address": applet_address, "/membership": membership, "/view": view, "/verify": verify},
      raw={"/contracts/execute_smartcontract": execute})
