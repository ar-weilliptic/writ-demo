# Writ live demo

Six short scenes that show Writ stopping real function calls. About eight minutes. No real money moves.

## Start

Unzip, open Terminal, type `bash ` (with a space), drag `start.command` into the window and press Return.

The first start installs everything into this folder and needs internet access. It takes a minute or two. After that
it starts in seconds and opens in your browser. If your Mac's Python is too new for the SDK, it downloads a private copy.
Press Ctrl-C to stop.

## Present

Click the orange **Next** button, or press the right arrow key. Press **N** to show or hide what to say.
[PRESENTER.md](PRESENTER.md) has the full script, likely questions and what not to claim.

## What is real

| Part | Status |
|---|---|
| Agent identities, signing, signature checks and `@secured_user` group rules | Real: Weilliptic's published SDK, `weil-ai` 0.1.2 |
| Refusing the call when the authorization service gives no answer | Real SDK behavior |
| The LangChain and Google ADK agents in the last scene | Real frameworks, connected through Weilliptic's own adapters |
| The AI model behind them | Scripted. It asks for one payment or refund at a time until it is refused |
| Sentinel and the WeilChain nodes | Simulated on this computer, unless you connect your network (below) |
| Payment cap (`@secured_policy`) and originator checks | Previews written for this demo. Neither is in the published SDK |
| Company, money and the other agents | Simulated |

## Show it on the Weilliptic network

1. In the Weilliptic console, create two agents and give both access to a payments group.
2. In Terminal, set the variables listed at the top of [live_check.py](live_check.py).
3. Start the demo from that same window. A **Live network** tab appears once both agents connect.
4. Click **Start both agents**, then remove both from the group in the console.
5. The moment you save, click **I removed both**. If the console takes them one at a time, use the button for each agent.
   Each agent should say "stopped by Writ" and how long that took.

The time runs from your click to the refusal, so it is only as exact as your click. After the click, calls are about a second
apart plus the time of the check itself. The screen also shows the last allowed call; the change took effect between the two.

Live runs write to your organization's real record: the verdicts, plus the made-up payment details the framework
adapters report. The screen lists what this computer saw; it does not read the network's record back.

### Results so far

| Date | Agents | Test | Result |
|---|---|---|---|
| 26 Dec 2026 | Two real identities, stand-in agent code | Checked against the live network | Both allowed |
| 26 Dec 2026 | Same | Both removed from the group mid-run | Both stopped by Writ |
| 26 Dec 2026 | Two real identities, LangChain and Google ADK | Both removed from the group mid-run | Both stopped by Writ |

These runs did not record the time from removal to refusal. Timed live runs now save it to `live-results.csv` in this folder.

On the simulated network, on one Mac, 30 revocations out of 30 were enforced on the very next call. That call was refused
in 36 ms (median; slowest 45 ms). This shows Writ keeps no stale permission. It says nothing about delays on the live network.

## Tests

```bash
.venv-weil/bin/python test_demo.py
```
