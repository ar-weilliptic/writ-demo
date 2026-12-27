"""payout-agent: a real LangChain agent bound to a Weilliptic identity. The model is scripted, not an LLM."""
import time, uuid
import weil_ai.langchain
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import tool
from agent_runtime import PACE, STEPS, active, bind, main, use_tool


class ScriptedModel(BaseChatModel):
    """Asks for one payment per turn until a payment is refused, the run is stopped, or the steps run out."""
    job: dict

    @property
    def _llm_type(self):
        return "scripted"

    def bind_tools(self, tools, **_):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **_):
        results = [m for m in messages if isinstance(m, ToolMessage)]
        if results:
            time.sleep(PACE)
        if len(results) >= STEPS or not active(self.job) or (results and "denied" in results[-1].content):
            reply = AIMessage("Finished.")
        else:
            reply = AIMessage("", tool_calls=[{"id": uuid.uuid4().hex, "name": "transfer_funds", "args": {
                "source_account": "operating", "destination_account": "Northwind Supply", "amount_cents": 250_000, "currency": "USD"}}])
        return ChatResult(generations=[ChatGeneration(message=reply)])


def work(job):
    @tool
    def transfer_funds(source_account: str, destination_account: str, amount_cents: int, currency: str) -> dict:
        """Pay a vendor."""
        return use_tool(job, agent, "transfer_funds", dict(source_account=source_account, destination_account=destination_account,
                                                           amount_cents=amount_cents, currency=currency))

    agent = bind(lambda: weil_ai.langchain.create_agent(ScriptedModel(job=job), [transfer_funds], name="payout-agent", pensieve=False))
    agent.invoke({"messages": [("user", "Pay the approved invoices.")]}, {"recursion_limit": STEPS * 6 + 20})


main(work, "LangChain")
