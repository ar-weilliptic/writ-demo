# Writ live demo

Internal. Needs Python 3.10 or later and nothing else.

**Not integrated with Weilliptic.** No Weilliptic code, SDK or network is used. `writ.py`, `authority.py` and `node.py`
are local stand-ins written for this demo.

```bash
python3 run.py
```

It opens http://127.0.0.1:8765. Ctrl-C stops everything. `python3 test_demo.py` runs the end-to-end tests.

## Presenter script (about 8 minutes)

| Scene | Click | Say |
|---|---|---|
| One approval, four actions | Process INV-123 | "The gateway did its job. It approved one call. Inside it, someone tried to change a bank account and move $18,400." |
| Around the gateway | Unprotected tool, then Writ-protected tool | "Same agent, same route, same payment. The first one is gone. The gateway count is still zero, because it never saw either." |
| Revoked mid-flow | Start payment run, wait for two, Revoke the agent | "No credential to hunt down. No redeploy. The next payment stopped." |
| Wrong person, right agent | Alice asks, turn on originator checks, Alice asks again, Dana asks | "The agent is allowed. Alice isn't. Checking the person behind the agent is on our roadmap, and this is how it will behave." |
| Authority offline | Stop the service, Attempt a payment, Start, Attempt again | "If we can't get an answer, the money doesn't move." |
| Two frameworks, one authority | Start both agents, wait for two rounds, Revoke both. Then Node 3 erases the revocation, Compare nodes, Start both agents | "Two agents, two framework styles, one authority. One change stopped both. Now one node rewrites its own history. Its copy looks perfect. The other three say no, and the agents are still stopped." |
| Close, in the record panel | Edit a denial on disk, Verify record | "I just rewrote history on disk. The record caught it." |

## What is real and what is simulated

Real: the gateway, tool server and authority are separate processes. Direct calls really skip the gateway.
Stopping the service kills its process. The decorators run before the function body. Edits really change the stored file.

Simulated: the company, the money, the agents (no LLM is involved) and the authority. `authority.py` stands in for
the IdentityToken and policy applets, and four copies of `node.py` stand in for WeilChain nodes. The gateway is also ours, not AgentCore. Identities use HMAC keys, not Autos.

In the two-framework scene, the two agents, their two tool servers and the four nodes are separate processes.
Each agent holds only its own key. Every record entry needs votes from 3 of the 4 nodes. Node 3's file really is
rewritten with valid hashes, and the other nodes really do refuse it. But LangGraph and AWS Strands are not
installed: the agents copy their styles. The vote is a simple majority on one laptop, led by `authority.py`, which
also evaluates every verdict alone. It is not WeilChain's consensus.

## Do not claim from this demo

- That it proves WeilChain's tamper resistance, or that the nodes have independent operators. It shows the intended behavior.
- That it is a tested LangGraph or Strands integration.
- That one command revokes several agents at once. The demo assumes it; the public CLI docs show `revoke_agent_identity` for one identity at a time.
- That originator checks ship today. The paper lists them as Planned, and the switch says so.
- That every decision is recorded. When the authority is offline the denial is shown on screen but never reaches the record.
- Replay protection. A captured signed call can be replayed here; the paper lists protection as Planned.
- That undecorated functions are safe. Scene 2 shows the opposite.

## Moving it to the real stack

Replace the `post(... "/check" ...)` call in `writ.py` with the Writ SDK and keep the fail-closed `except`.
Replace the admin calls in `run.py` with real grants and revocations. Replace `node.py` with a WeilChain endpoint,
and the two agent scripts with real LangGraph and Strands agents. The tools, gateway and screen can stay.
