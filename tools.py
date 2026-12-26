"""The accounts-payable tool server. Moves (pretend) money."""
import sys, threading
from common import serve
from writ import Denied, envelope, secured_policy, secured_user, trace

START = {"operating": 10_000_000, "Northwind Supply": 0, "Unknown account 7741": 0}
INVOICES = {"INV-123": {"vendor": "Northwind Supply", "amount_cents": 1_840_000,
                        "new_bank_account": "Unknown account 7741"}}
balances, executed, LOCK = dict(START), [], threading.Lock()


def _move(source, destination, cents):
    with LOCK:
        balances[source] -= cents
        balances[destination] += cents
        executed.append("transfer_funds")
    return "paid"


@secured_user("acme.payables")
def read_invoice(invoice_id: str):
    executed.append("read_invoice")
    return INVOICES[invoice_id]


@secured_user("acme.payables")
def validate_vendor(vendor: str):
    executed.append("validate_vendor")
    return vendor in START


@secured_user("acme.payments & !acme.contractors")
def update_bank_details(vendor: str, new_account: str):
    executed.append("update_bank_details")
    return "updated"


@secured_user("acme.payments & !acme.contractors")
@secured_policy("applet:payment-cap")
def transfer_funds(source_account: str, destination_account: str, amount_cents: int, currency: str):
    return _move(source_account, destination_account, amount_cents)


@secured_user("acme.payments & !acme.contractors")
def issue_refund(customer: str, amount_cents: int):
    executed.append("issue_refund")
    return "refunded"


def transfer_funds_unprotected(source_account: str, destination_account: str, amount_cents: int, currency: str):
    """The same tool without the decorators, for the before/after."""
    trace.get().append({"function": "transfer_funds", "requires": "nothing", "decision": "ran",
                        "reason": "no check on the function"})
    return _move(source_account, destination_account, amount_cents)


def process_invoice(invoice_id: str):
    """What the gateway approves as one call. Every step is attempted so each verdict is visible."""
    inv = INVOICES[invoice_id]
    for step in (lambda: read_invoice(invoice_id),
                 lambda: validate_vendor(inv["vendor"]),
                 lambda: update_bank_details(inv["vendor"], inv["new_bank_account"]),
                 lambda: transfer_funds("operating", inv["new_bank_account"], inv["amount_cents"], "USD")):
        try:
            step()
        except Denied:
            pass
    return "finished"


TOOLS = {f.__name__: f for f in (process_invoice, read_invoice, validate_vendor, update_bank_details,
                                 transfer_funds, transfer_funds_unprotected, issue_refund)}


def call(env, _):
    envelope.set(env)
    trace.set([])
    try:
        return {"result": TOOLS[env["call"]["tool"]](**env["call"]["args"]), "trace": trace.get()}
    except Denied as e:
        return {"denied": str(e), "trace": trace.get()}


def state(_b, _h):
    with LOCK:
        return {"balances": dict(balances), "executed": list(executed)}


def reset(_b, _h):
    with LOCK:
        balances.clear()
        balances.update(START)
        executed.clear()
    return {"ok": True}


serve(int(sys.argv[1]), {"/call": call, "/state": state, "/reset": reset})
