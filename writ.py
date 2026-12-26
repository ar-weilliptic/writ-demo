"""Weilliptic's real @secured_user, plus the parts the published SDK does not have.

Real (weil-ai 0.1.2): signature verification, the group rule, the live lookup, failing
closed, and publishing the verdict.
Ours, standing in for features the SDK lacks: @secured_policy (runs in this process) and
originator checks (the real group check, run a second time for the person behind the agent).
"""
import contextvars, functools, inspect, logging, os
import weil_ai
from weil_ai.auth import full_address_from_headers, verify_weil_request
from weil_ai.mcp import reset_current_wallet_addr, set_current_wallet_addr
from weil_wallet.errors import WalletNotPermittedError

HOST = os.environ["SENTINEL_HOST"]
caller = contextvars.ContextVar("caller")          # {"address", "person"}: both already verified
trace = contextvars.ContextVar("trace")
problems = contextvars.ContextVar("problems", default=None)
settings = {"originator_checks": False}


class Denied(Exception):
    pass


class _Problems(logging.Handler):
    """The SDK reports an outage as a plain denial and only logs the cause. Keep the cause for the screen."""
    def emit(self, record):
        if problems.get() is not None and record.levelno == logging.WARNING:
            problems.get().append(record.getMessage())


_log = logging.getLogger("weil_ai.mcp")
_log.addHandler(_Problems())
_log.propagate = False


def verify_caller(env: dict) -> dict:
    """Verify the agent's signature over the call, and the person's over {task, agent}."""
    if not verify_weil_request(env["auth"], env["call"]):
        raise Denied("caller signature did not verify")
    call, person = env["call"], None
    claim = {"task": call.get("task"), "agent": env["agent"]}
    if call.get("originator_auth") and verify_weil_request(call["originator_auth"], claim):
        person = full_address_from_headers(call["originator_auth"])
    return {"address": full_address_from_headers(env["auth"]), "person": person}


def _as(address, fn, *a, **kw):
    tokens = set_current_wallet_addr(address, sentinel_host=HOST)
    try:
        return fn(*a, **kw)
    finally:
        reset_current_wallet_addr(tokens)


POLICIES = {}


def secured_policy(name: str):
    """STAND-IN. Place under @secured_user. The published Python SDK has no @secured_policy."""
    def mark(fn):
        fn.__policy__ = name
        return fn
    return mark


def secured_user(rule: str):
    real = weil_ai.secured_user(rule)
    person_check = real(lambda: None)

    def wrap(fn):
        sig = inspect.signature(fn)

        def body(*a, **kw):
            policy = getattr(fn, "__policy__", None)
            why = POLICIES[policy](sig.bind(*a, **kw).arguments) if policy else None
            if why:
                raise Denied(why)
            row = trace.get()[-1]
            row["decision"], row["reason"] = "allow", "all checks passed"
            return fn(*a, **kw)

        checked = real(body)

        @functools.wraps(fn)
        def guarded(*a, **kw):
            who, row = caller.get(), {"function": fn.__name__, "requires": rule, "decision": "deny"}
            trace.get().append(row)
            token = problems.set([])
            subject = "originator"
            try:
                if settings["originator_checks"]:
                    if not who["person"]:
                        raise Denied("originator could not be verified")
                    _as(who["person"], person_check)
                subject = "agent"
                return _as(who["address"], checked, *a, **kw)
            except WalletNotPermittedError:
                row["reason"] = ("authorization service unreachable, SDK failed closed" if problems.get()
                                 else f"{subject} does not satisfy {rule}")
                raise Denied(row["reason"]) from None
            except Denied as e:
                row["reason"] = str(e)
                raise
            finally:
                problems.reset(token)
        return guarded
    return wrap
