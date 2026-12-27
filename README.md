# Writ live demo

Internal. Every group check goes through Weilliptic's published Python SDK (`weil-ai` 0.1.2). The network behind it is
a local stub until you supply real agent identities. The first version, with no Weilliptic code, is on `main`.

## Set up and run

Use Python 3.13. On 3.15, the SDK's `coincurve` dependency does not build.

```bash
python3.13 -m venv .venv-weil && .venv-weil/bin/pip install -r requirements.txt
```

```bash
.venv-weil/bin/python run.py
```

It opens http://127.0.0.1:8765. Ctrl-C stops everything. `.venv-weil/bin/python test_demo.py` runs the tests.

## Run on your network

`live_check.py` sends two real identities through the same tool server and prints ALLOWED or DENIED. No money moves,
but the SDK publishes each verdict to your organization's real record. The environment variables are listed at the top of the file.

Once both show ALLOWED, use the same variables for the on-screen version:

```bash
.venv-weil/bin/python live.py
```

Besides verdicts, the LangChain and ADK adapters write audit entries and run traces to your organization's real record,
including the made-up payment details. It has one scene, "Live network": two agents run with your identities until you stop them, about five minutes at most.
Revoke them in the Weilliptic console while they run. Removing an agent from the group should show "stopped by Writ".
Revoking its identity will probably show "stopped before Writ", because Sentinel signs for agents and stops serving that
identity. The screen lists the verdicts seen on this Mac; it does not read the network's record. The other scenes stay
in `run.py`, on the stub.

### Results on the real network

Reported by Anand, who ran these. The output was not saved, and the time from removal to denial was not measured.

| Date | Version | Test | Result |
|---|---|---|---|
| 26 Dec 2026 | `e2011f0`, imitation agents | `live_check.py`, two real identities | Both ALLOWED |
| 26 Dec 2026 | `e2011f0`, imitation agents | `live.py`, both removed from the group mid-run | Both stopped by Writ |
| Not yet run | `framework-agents`, LangChain and Google ADK | `live.py`, same steps | |

The LangChain and ADK version has completed a full 100-step run, and a revocation, against the stub only.

## Presenter script (about 8 minutes)

| Scene | Click | Say |
|---|---|---|
| One approval, four actions | Process INV-123 | "The gateway did its job. It approved one call. Inside it, someone tried to change a bank account and move $18,400." |
| Around the gateway | Unprotected tool, then Writ-protected tool | "Same agent, same route, same payment. The first one is gone. The gateway count is still zero, because it never saw either." |
| Revoked mid-flow | Start payment run, wait for two, Revoke the agent | "No credential to hunt down. No redeploy. The next payment stopped." |
| Wrong person, right agent | Alice asks, turn on originator checks, Alice asks again, Dana asks | "The agent is allowed. Alice isn't. Checking the person behind the agent is on our roadmap, and this is how it will behave." |
| Authority offline | Stop the service, Attempt a payment, Start, Attempt again | "If we can't get an answer, the money doesn't move." |
| Two frameworks, one authority | Start both agents, wait for two rounds, Revoke both. Then Node 3 erases the revocation, Compare nodes, Start both agents | "One agent on LangChain, one on Google ADK, one authority. One change stopped both. Now one node rewrites its own history. Its copy looks perfect. The other three say no, and the agents are still stopped." |
| Close, in the record panel | Edit a denial on disk, Verify record | "I just rewrote history on disk. The record caught it." |

## What is real and what is simulated

| Part | Status |
|---|---|
| Loading an agent identity, remote signing, verifying signatures | Real SDK |
| `@secured_user` group rules, live lookup on every call, failing closed, publishing the verdict | Real SDK |
| `@secured_policy` (payment cap) | Ours. The SDK has no such decorator |
| Originator checks | Ours, built by running the real group check a second time for the person |
| Sentinel, identity and publisher applets | `sentinel_stub.py`. Wire format read from the SDK source, never compared with a real Sentinel |
| WeilChain nodes | `node.py`. A simple 3-of-4 vote on one laptop, led by the stub |
| The two agents in the last scene, and in `live.py` | Real LangChain 1.7.1 and Google ADK 2.17.1 agents, bound to Weilliptic identities with `weil_ai.agent` |
| Their model | Scripted, not an LLM. It asks for one payment or refund per turn until it is refused |
| The other agents, company, money | Simulated |

In "Authority offline", the payment is signed just before the service stops. Sentinel signs for agents, so an agent
cannot sign anything new during an outage.

## SDK 0.1.2 behavior to know before presenting

Each was reproduced by running the SDK against a local stub.

- **A call can be allowed with no record.** Publishing the verdict is best effort; if it fails, the call still runs.
- **The verdict record is thin.** It holds the wallet, the verdict and the rule, not the function, arguments, originator or task.
- **The LangChain and ADK adapters fill part of the gap.** They write separate audit entries with the tool name, arguments
  and response. Those are the agent's own report, not Writ's, and a failed write is ignored. They appear on screen as "Reported by agent".
- **Organization-wide access skips `!` rules.** An agent with org-level access passes `payments.acme & !contractors.acme` even if it is a contractor.
- **A hung Sentinel blocks for about 2 minutes** before the call is refused. A stopped one is refused at once.
- **A signed request can be replayed** for up to 5 minutes. The paper lists replay protection as Planned.
- **Groups are `payments.acme`.** The paper's `acme.payments` means group "acme" in organization "payments".

## Do not claim from this demo

- That it runs on WeilChain, or that the nodes have independent operators.
- That an AI model is making the decisions. The model is scripted.
- That AWS Strands was tested.
- That one command revokes several agents. The public CLI docs show `revoke_agent_identity` for one identity at a time.
- That originator checks or `@secured_policy` ship today.
- That undecorated functions are safe. Scene 2 shows the opposite.
