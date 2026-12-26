"""A working gateway: checks agent, tool and arguments, then forwards. It can only see what reaches it."""
import re, sys
from common import post, serve

PORT, TOOLS_URL = int(sys.argv[1]), sys.argv[2]
RULES = {("payables-agent", "process_invoice"): lambda a: bool(re.fullmatch(r"INV-\d+", str(a.get("invoice_id")))),
         ("settlement-agent", "transfer_funds"): lambda a: type(a.get("amount_cents")) is int}
seen = []


def call(env, _):
    c = env["call"]
    rule = RULES.get((env["agent"], c["tool"]))
    ok = bool(rule and rule(c["args"]))
    seen.append({"agent": env["agent"], "tool": c["tool"], "decision": "allow" if ok else "deny"})
    if not ok:
        return {"gateway": "deny", "trace": []}
    return {"gateway": "allow", **post(TOOLS_URL + "/call", env, timeout=30)}


serve(PORT, {"/call": call, "/state": lambda *_: {"seen": seen}, "/reset": lambda *_: (seen.clear(), {"ok": True})[1]})
