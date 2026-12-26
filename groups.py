"""Group expressions: `!` binds tightest, then `&`, then `|`. Parentheses allowed."""
import re

TOKEN = re.compile(r"\s*([&|!()]|[A-Za-z0-9_\-]+(?:\.[A-Za-z0-9_\-]+)*)")


def satisfies(expr: str, groups: set[str]) -> bool:
    toks, i = [], 0
    expr = expr.strip()
    while i < len(expr):
        m = TOKEN.match(expr, i)
        if not m:
            raise ValueError(f"bad group expression: {expr!r}")
        toks.append(m.group(1))
        i = m.end()
    pos = 0

    def peek():
        return toks[pos] if pos < len(toks) else None

    def take():
        nonlocal pos
        pos += 1
        return toks[pos - 1]

    def either():
        v = both()
        while peek() == "|":
            take()
            r = both()
            v = v or r
        return v

    def both():
        v = unary()
        while peek() == "&":
            take()
            r = unary()
            v = v and r
        return v

    def unary():
        t = peek()
        if t == "!":
            take()
            return not unary()
        if t == "(":
            take()
            v = either()
            if peek() != ")":
                raise ValueError("missing )")
            take()
            return v
        if t is None or t in "&|)":
            raise ValueError(f"bad group expression: {expr!r}")
        return take() in groups

    result = either()
    if pos != len(toks):
        raise ValueError(f"bad group expression: {expr!r}")
    return result
