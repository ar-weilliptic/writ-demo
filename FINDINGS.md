# Where the paper and SDK 0.1.2 differ

Each behavior below was reproduced with the published SDK against a local stand-in for Sentinel, not the live network.

| The paper says | The SDK does | Decision needed |
|---|---|---|
| Every decision is recorded | If writing the verdict fails, an allowed call still runs, with no record | Fix the SDK, or soften the claim |
| The record can settle a disputed payment | Writ's verdict holds only the wallet, verdict and rule. The LangChain and ADK adapters add the tool, arguments and response, but as the agent's own report, and failed writes are ignored | Say which record the paper means |
| `!contractors` keeps contractors out | An agent with organization-wide access passes even if it is a contractor. The SDK documents this as intended | State it in the paper |
| `acme.payments` | Groups are written `payments.acme` | Correct the paper |
| `@secured_policy` caps payments | It is not in the published package | Ship it, or mark it as planned |
| No answer means denied | True. If Sentinel is stopped, refusal is immediate. If it hangs, refusal took 2 minutes | Shorten the timeout |

Also worth knowing: a signed request can be replayed for up to 5 minutes. The paper already lists replay protection as planned.

## Questions

1. Who operates the WeilChain nodes? The claim that no single operator can rewrite the record depends on it.
2. How will `@secured_policy` connect to a policy?
3. How quickly does a revocation reach every replica?
