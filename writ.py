"""The enforcement point: @secured_user and @secured_policy.

The check runs before the function body. Anything other than an explicit
{"allow": true} from the authority means the body does not run.
"""
import contextvars, functools, inspect, os
from common import post

envelope = contextvars.ContextVar("envelope")
trace = contextvars.ContextVar("trace")


class Denied(Exception):
    pass


def secured_policy(address: str):
    """Place under @secured_user. Both are evaluated in a single check."""
    def mark(fn):
        fn.__writ_policy__ = address
        return fn
    return mark


def secured_user(requires: str):
    def wrap(fn):
        sig = inspect.signature(fn)

        @functools.wraps(fn)
        def guarded(*a, **kw):
            bound = sig.bind(*a, **kw)
            bound.apply_defaults()
            row = {"function": fn.__name__, "requires": requires}
            trace.get().append(row)
            try:
                v = post(os.environ["AUTHORITY_URL"] + "/check", {
                    "envelope": envelope.get(), "function": fn.__name__, "requires": requires,
                    "policy": getattr(fn, "__writ_policy__", None), "args": dict(bound.arguments)})
                ok = v.get("allow") is True
                row["reason"], row["seq"] = v["reason"], v["seq"]
            except Exception:
                ok = False
                row["reason"] = "authorization service unreachable, failing closed"
            row["decision"] = "allow" if ok else "deny"
            if not ok:
                raise Denied(row["reason"])
            return fn(*a, **kw)
        return guarded
    return wrap
