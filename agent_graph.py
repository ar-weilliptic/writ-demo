"""payout-agent: a hand-written graph of steps, in the style of LangGraph. LangGraph itself is not used."""
import time
from agent_runtime import PACE, STEPS, active, main, use_tool


def pick(s):
    s["left"] -= 1
    return "pay" if s["left"] >= 0 and active(s["job"]) else "end"


def pay(s):
    ok = use_tool(s["job"], "transfer_funds", {"source_account": "operating", "destination_account": "Northwind Supply",
                                               "amount_cents": 250_000, "currency": "USD"})
    return "wait" if ok else "end"


def wait(s):
    time.sleep(PACE)
    return "pick"


GRAPH = {"pick": pick, "pay": pay, "wait": wait}


def work(job):
    state, at = {"job": job, "left": STEPS}, "pick"
    while at != "end":
        at = GRAPH[at](state)


main(work)
