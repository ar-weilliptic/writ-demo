"""End-to-end tests against the real running processes: .venv-weil/bin/python test_demo.py"""
import os, signal, socket, subprocess, sys, time, unittest, urllib.request
from common import post

with socket.create_server(("127.0.0.1", 0)) as _s:
    PORT = _s.getsockname()[1]
BASE = f"http://127.0.0.1:{PORT}/api/"
BAD, GOOD = "Unknown account 7741", "Northwind Supply"


def act(action, **k): return post(BASE + "action", {"action": action, **k}, timeout=15)
def state(): return post(BASE + "state", {}, timeout=15)
def call(agent, tool, args, direct=False, originator="dana"):
    return post(BASE + "call", dict(agent=agent, tool=tool, args=args, direct=direct, originator=originator), timeout=15)
def tools_url(): return state()["tools_url"]
def pay(to=GOOD, cents=900_000):
    return dict(source_account="operating", destination_account=to, amount_cents=cents, currency="USD")


class Demo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        here = os.path.dirname(os.path.abspath(__file__))
        cls.p = subprocess.Popen([sys.executable, os.path.join(here, "run.py"), "--port", str(PORT), "--no-browser"], env={**os.environ, "AGENT_PACE": "0.15"}, stdout=subprocess.PIPE, text=True)
        cls.p.stdout.readline()
        for _ in range(50):
            try: urllib.request.urlopen(f"http://127.0.0.1:{PORT}/", timeout=1).close(); break
            except OSError: time.sleep(.1)

    @classmethod
    def tearDownClass(cls):
        cls.p.send_signal(signal.SIGTERM); cls.p.wait(10); cls.p.stdout.close()

    def setUp(self): act("reset")

    def moved(self): return 10_000_000 - state()["tools"]["balances"]["operating"]

    def test_invoice_matches_paper_table(self):
        r = call("payables-agent", "process_invoice", {"invoice_id": "INV-123"})
        self.assertEqual(r["gateway"], "allow")
        self.assertEqual([(t["function"], t["decision"]) for t in r["trace"]],
                         [("read_invoice", "allow"), ("validate_vendor", "allow"), ("update_bank_details", "deny"), ("transfer_funds", "deny")])
        self.assertEqual(state()["tools"]["executed"], ["read_invoice", "validate_vendor"])

    def test_around_gateway(self):
        self.assertIn("denied", call("payables-agent", "transfer_funds", pay(BAD), direct=True))
        self.assertEqual((self.moved(), state()["gateway"]["seen"]), (0, []))
        call("payables-agent", "transfer_funds_unprotected", pay(BAD), direct=True)
        self.assertEqual((self.moved(), state()["gateway"]["seen"]), (900_000, []))

    def test_revoke_and_restore(self):
        self.assertEqual(call("settlement-agent", "transfer_funds", pay())["result"], "paid")
        act("revoke")
        self.assertIn("denied", call("settlement-agent", "transfer_funds", pay()))
        self.assertEqual(self.moved(), 900_000)
        act("restore")
        self.assertEqual(call("settlement-agent", "transfer_funds", pay())["result"], "paid")

    def test_originator(self):
        self.assertIn("result", call("settlement-agent", "transfer_funds", pay(), originator="alice"))
        act("originator", on=True)
        self.assertIn("originator does not", call("settlement-agent", "transfer_funds", pay(), originator="alice")["denied"])
        self.assertIn("result", call("settlement-agent", "transfer_funds", pay()))

    def test_fails_closed_then_recovers(self):
        act("stop")
        r = call("settlement-agent", "transfer_funds", pay())
        self.assertIn("SDK failed closed", r["denied"])
        self.assertEqual((state()["tools"]["executed"], self.moved()), ([], 0))
        act("start")
        self.assertEqual(call("settlement-agent", "transfer_funds", pay())["result"], "paid")

    def test_policy_sees_arguments(self):
        for cents in (2_500_001, -5, 0):
            self.assertIn("denied", call("settlement-agent", "transfer_funds", pay(cents=cents)))
        self.assertEqual(self.moved(), 0)

    def test_tamper_detected(self):
        call("payables-agent", "process_invoice", {"invoice_id": "INV-123"})
        self.assertTrue(act("verify")["ok"])
        n = act("tamper")["seq"]
        v = act("verify")
        self.assertEqual((v["ok"], v["seq"]), (False, n))

    def wait_pair(self, cond):
        end = time.time() + 8
        while time.time() < end:
            p = state()["pair"]
            if cond(p.values()): return p
            time.sleep(.03)
        self.fail("agents never reached the expected state")

    def test_one_revocation_stops_both(self):
        act("run_pair")
        self.wait_pair(lambda ps: all(p["done"] >= 2 for p in ps))
        act("revoke_pair")
        p = self.wait_pair(lambda ps: not any(p["running"] for p in ps))
        for a in p.values():
            self.assertEqual(a["trace"][-1]["decision"], "deny")
            self.assertLess(a["done"], 12)
        revokes = [e for e in state()["authority"]["log"] if e["kind"] == "revoke"]
        self.assertEqual([e["agent"] for e in revokes], ["payout-agent, refund-agent"])

    def test_one_node_cannot_rewrite(self):
        self.assertEqual(act("compare")["agree"], 4)
        act("revoke_pair")
        self.assertEqual(act("compare")["agree"], 4)
        r = act("rewrite")
        self.assertEqual((r["accepted"], r["asked"]), (0, 3))
        c = act("compare")
        self.assertEqual([n["agrees"] for n in c["nodes"]], [True, True, False, True])
        self.assertTrue(c["nodes"][2]["self_check"])  # its own chain looks fine; only the others expose it
        act("run_pair")  # the revocation still holds, and 3 of 4 nodes still record it
        p = self.wait_pair(lambda ps: all(p["trace"] and not p["running"] for p in ps))
        self.assertEqual([a["done"] for a in p.values()], [0, 0])
        self.assertEqual(act("compare")["agree"], 3)

    def test_changed_call_is_rejected(self):
        env = post(BASE + "call", dict(agent="settlement-agent", tool="transfer_funds", args=pay(), direct=True,
                                       originator="dana", sign_only=True), timeout=15)
        self.assertIn("auth", env)
        env["call"]["args"]["destination_account"] = BAD
        # talk to the tool server directly, as an attacker holding a captured request would
        self.assertIn("signature", post(tools_url() + "/call", env, timeout=15)["denied"])
        self.assertEqual(self.moved(), 0)

    def test_checks_go_through_the_published_sdk(self):
        import inspect, weil_ai
        call("settlement-agent", "transfer_funds", pay())
        e = state()["authority"]["log"][-1]
        self.assertRegex(e["payload"], r"^[0-9a-f]{72} passed @secured check for payments\.acme & !contractors\.acme$")
        self.assertIn("@secured check for", inspect.getsource(weil_ai.mcp))


unittest.main(verbosity=2)
