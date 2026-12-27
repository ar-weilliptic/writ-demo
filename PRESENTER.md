# Presenter guide

Start the demo a few minutes early and click **Reset demo** before the audience arrives.

| Scene | Do | Say |
|---|---|---|
| 1. One approval, four actions | Process INV-123 | "The gateway did its job. It approved one call. Inside it, someone tried to change a bank account and move $18,400." |
| 2. Around the gateway | Unprotected tool, then Writ-protected tool | "Same agent, same route, same payment. The first one is gone. The gateway count is still zero, because it never saw either." |
| 3. Revoked mid-flow | Start the run, wait for two payments, revoke | "No credential to hunt down. No redeploy. The next payment stopped." |
| 4. Wrong person, right agent | Alice asks, turn on originator checks, Alice asks again, Dana asks | "The agent is allowed. Alice isn't. Checking the person behind the agent is on our roadmap, and this is how it will behave." |
| 5. Authority offline | Stop the service, attempt a payment, start it, attempt again | "If we can't get an answer, the money doesn't move." |
| 6. Two frameworks, one authority | Start both, wait for two rounds, revoke both, let node 3 erase the revocation, compare nodes | "One agent on LangChain, one on Google ADK, one authority. One change stopped both. Now one node rewrites its own history. Its copy looks perfect. The others say no." |

**Extra close:** in the record panel, click **Edit a denial on disk**, then **Verify record**. "I just rewrote history on disk. The record caught it."

If you have the Live network tab, show it after scene 6. Remove the agents from the group; don't revoke their
identities, because that stops them before Writ gets to decide.

## Questions to expect

- **"Is this running on your network?"** The six scenes run on this laptop. The checks use the published SDK. On 26 December 2026,
  a LangChain agent and a Google ADK agent ran on the live network with real identities, and Writ stopped both when they were
  removed from their group.
- **"How fast does a revocation take effect?"** "On the next call. In our laptop test, 30 out of 30 revocations stopped the very
  next call." On the live network both agents were stopped, but the delay hasn't been recorded. Don't quote the laptop's
  milliseconds as live performance.
- **"Is an AI deciding?"** No. The model is scripted so the demo is repeatable. The check is the same whatever makes the call.
- **"What about a function nobody protected?"** Writ can't stop it. Scene 2 shows exactly that.
- **"Who runs the nodes?"** Have your answer ready. This demo doesn't provide one.
- **"Does the check slow things down?"** Every check is a live network call. A whole call, check included, took about 40 ms on the simulated network. Live network speed hasn't been measured.

## Don't claim

- That the six scenes run on WeilChain, or that the simulated nodes have independent operators.
- That originator checks or the payment cap ship today.
- That one command revokes several agents. The public documentation shows one identity at a time.
- That every decision is always recorded. In SDK 0.1.2, a call is still allowed if writing its record fails.
