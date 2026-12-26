"""refund-agent: a model-and-tools loop, in the style of AWS Strands. Strands is not used and the model is scripted."""
import time
from agent_runtime import PACE, active, main, use_tool


def scripted_model(history):
    if len(history) >= 12 or (history and not history[-1]):
        return None
    return "issue_refund", {"customer": f"C-{1001 + len(history)}", "amount_cents": 4_500}


def work(job):
    history = []
    while active(job) and (step := scripted_model(history)):
        history.append(use_tool(job, *step))
        if history[-1]:
            time.sleep(PACE)


main(work)
