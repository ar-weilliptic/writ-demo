"""refund-agent: a real Google ADK agent bound to a Weilliptic identity. The model is scripted, not an LLM."""
import asyncio
from google.adk.agents import LlmAgent
from google.adk.models import BaseLlm, LlmResponse
from google.adk.runners import InMemoryRunner
from google.genai import types
from agent_runtime import STEPS, active, bind, main, pause, use_tool


class ScriptedModel(BaseLlm):
    """Asks for one refund per turn until a refund is refused, the run is stopped, or the steps run out."""
    job: dict

    async def generate_content_async(self, llm_request, stream=False):
        results = [p.function_response.response for c in llm_request.contents for p in c.parts or [] if p.function_response]
        if results:
            await asyncio.to_thread(pause)
        if len(results) >= STEPS or not active(self.job) or (results and "denied" in results[-1]):
            part = types.Part(text="Finished.")
        else:
            part = types.Part(function_call=types.FunctionCall(name="issue_refund", args={
                "customer": f"C-{1001 + len(results)}", "amount_cents": 4_500}))
        yield LlmResponse(content=types.Content(role="model", parts=[part]))


def work(job):
    def issue_refund(customer: str, amount_cents: int) -> dict:
        """Refund a customer."""
        return use_tool(job, agent, "issue_refund", dict(customer=customer, amount_cents=amount_cents))

    agent = bind(lambda: LlmAgent(name="refund_agent", model=ScriptedModel(model="scripted", job=job), tools=[issue_refund]))
    agent.setup_secure_a2a(pensieve=False)  # Weilliptic's signing and audit hooks, without its memory tools

    async def go():
        runner = InMemoryRunner(app=agent.app())
        session = await runner.session_service.create_session(app_name=runner.app_name, user_id="demo")
        ask = types.Content(role="user", parts=[types.Part(text="Issue the approved refunds.")])
        async for _ in runner.run_async(user_id="demo", session_id=session.id, new_message=ask):
            pass

    asyncio.run(go())


main(work, "Google ADK")
