"""The accounts-payable tool server. Moves (pretend) money."""
import os, sys, threading
from common import serve
from writ import POLICIES, Denied, caller, secured_policy, secured_user, settings, trace, verify_caller

# Weilliptic writes groups as <subgroup>.<organization>.
ORG = os.environ.get("WEIL_ORG", "acme")
PAYABLES = f"payables.{ORG}"
PAYMENTS = os.environ.get("WEIL_PAYMENTS_RULE") or f"payments.{ORG} & !contractors.{ORG}"

START = {"operating": 10_000_000, "Northwind Supply": 0, "Unknown account 7741": 0}
INVOICES = {"INV-123": {"vendor": "Northwind Supply", "amount_cents": 1_840_000,
                        "new_bank_account": "Unknown account 7741"}}
balances, executed, LOCK = dict(START), [], threading.Lock()


def payment_cap(args):
    cents = args.get("amount_cents")
    if type(cents) is not int or cents <= 0:
        return "amount must be a positive whole number of cents"
    if cents > 2_500_000:
        return "amount is over the $25,000 cap"


POLICIES["applet:payment-cap"] = payment_cap


def _move(source, destination, cents):
    with LOCK:
        balances[source] -= cents
        balances[destination] += cents
        executed.append("transfer_funds")
    return "paid"


@secured_user(PAYABLES)
def read_invoice(invoice_id: str):
    executed.append("read_invoice")
    return INVOICES[invoice_id]


@secured_user(PAYABLES)
def validate_vendor(vendor: str):
    executed.append("validate_vendor")
    return vendor in START


@secured_user(PAYMENTS)
def update_bank_details(vendor: str, new_account: str):
    executed.append("update_bank_details")
    return "updated"


@secured_user(PAYMENTS)
@secured_policy("applet:payment-cap")
def transfer_funds(source_account: str, destination_account: str, amount_cents: int, currency: str):
    return _move(source_account, destination_account, amount_cents)


@secured_user(PAYMENTS)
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
    trace.set([])
    try:
        caller.set(verify_caller(env))
        return {"result": TOOLS[env["call"]["tool"]](**env["call"]["args"]), "trace": trace.get()}
    except Denied as e:
        return {"denied": str(e), "trace": trace.get()}


def state(_b, _h):
    with LOCK:
        return {"balances": dict(balances), "executed": list(executed), **settings}


def reset(_b, _h):
    with LOCK:
        balances.clear()
        balances.update(START)
        executed.clear()
    return {"ok": True}


def originator(b, _):
    settings["originator_checks"] = bool(b["on"])
    return {"ok": True}


serve(int(sys.argv[1]), {"/call": call, "/state": state, "/reset": reset, "/originator": originator})
