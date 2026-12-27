"""End-to-end tests against the real running processes: .venv-weil/bin/python test_demo.py"""
import json, os, signal, socket, subprocess, sys, tempfile, time, unittest, urllib.request
from common import post
from principals import new_principal

HERE = os.path.dirname(os.path.abspath(__file__))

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
        cls.p = subprocess.Popen([sys.executable, os.path.join(here, "run.py"), "--port", str(PORT), "--no-browser"], env={**os.environ, "AGENT_PACE": "0.15", "AGENT_STEPS": "60",
            "SENTINEL_HOST": "https://sentinel.invalid", "WEIL_PAYMENTS_RULE": "payments.someone-else"}, stdout=subprocess.PIPE, text=True)
        while "Writ demo" not in cls.p.stdout.readline(): pass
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
            self.assertLess(a["done"], 60)
        revokes = [e for e in state()["authority"]["log"] if e["kind"] == "revoke"]
        self.assertEqual([e["agent"] for e in revokes], ["payout-agent, refund-agent"])
        self.assertEqual({n: a["framework"] for n, a in p.items()}, {"payout-agent": "LangChain", "refund-agent": "Google ADK"})
        audits = [e for e in state()["authority"]["log"] if e["kind"] == "audit" and e["event"].endswith("tool.before")]
        self.assertEqual({(e["agent"], e["event"], e["function"]) for e in audits},
                         {("payout-agent", "langchain.tool.before", "transfer_funds"), ("refund-agent", "adk.tool.before", "issue_refund")})
        self.assertTrue(all(e["args"]["amount_cents"] for e in audits))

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


class Live(unittest.TestCase):
    """live.py and live_check.py, with the stub playing the remote Sentinel."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = os.path.join(self.tmp.name, "s.json")
        with socket.create_server(("127.0.0.1", 0)) as a, socket.create_server(("127.0.0.1", 0)) as b:
            stub, self.port = a.getsockname()[1], b.getsockname()[1]
        pa, ka = new_principal("a")
        pb, kb = new_principal("b")
        self.write({"a": {**pa, "groups": ["payments.acme"]}, "b": {**pb, "groups": ["payments.acme"]}})
        self.env = {**os.environ, "SENTINEL_HOST": f"http://127.0.0.1:{stub}", "WEIL_PAYMENTS_RULE": "payments.acme", "WEIL_ORG": "acme",
                    "WEIL_AGENT_A_IDENTITY": pa["identity"], "WEIL_AGENT_A_SECRET_KEY": ka, "ADMIN_TOKEN": "t",
                    "WEIL_AGENT_B_IDENTITY": pb["identity"], "WEIL_AGENT_B_SECRET_KEY": kb, "AGENT_PACE": "0.1", "LIVE_RESULTS": os.path.join(self.tmp.name, "r.csv")}
        self.stub = subprocess.Popen([sys.executable, os.path.join(HERE, "sentinel_stub.py"), self.store, str(stub)], env=self.env)
        for _ in range(300):
            try: socket.create_connection(("127.0.0.1", stub), .1).close(); break
            except OSError: time.sleep(.05)

    def tearDown(self):
        self.stub.kill(); self.stub.wait(); self.tmp.cleanup()

    def write(self, principals):
        self.people = principals
        with open(self.store + ".new", "w") as f: json.dump({"principals": principals, "log": []}, f)
        os.replace(self.store + ".new", self.store)

    def test_live_screen_shows_group_removal_and_identity_revocation(self):
        p = subprocess.Popen([sys.executable, os.path.join(HERE, "live.py"), "--port", str(self.port), "--no-browser"], env=self.env, stdout=subprocess.PIPE, text=True)
        try:
            self.assertIn("Writ live", p.stdout.readline())
            url = f"http://127.0.0.1:{self.port}/api/"
            for _ in range(50):
                try: post(url + "state", {}); break
                except OSError: time.sleep(.1)
            post(url + "action", {"action": "run_pair"})
            def until(ok):
                end = time.time() + 15
                while time.time() < end:
                    s = post(url + "state", {})["pair"]
                    if ok(s): return s
                    time.sleep(.05)
                self.fail(f"timed out: {s}")
            until(lambda s: all(a["done"] >= 2 for a in s.values()))
            a, b = self.people["a"], self.people["b"]
            self.assertIsNone(post(url + "state", {})["pair"]["payout-agent"]["timer"])
            post(url + "action", {"action": "mark", "agents": ["payout-agent"]})
            time.sleep(1.5)  # the removal takes effect a known time after the click
            self.write({"a": {**a, "groups": []}, "b": {**b, "token": "revoked"}})
            s = until(lambda s: not any(x["running"] for x in s.values()))
            self.assertEqual(s["payout-agent"]["trace"][-1]["decision"], "deny")
            self.assertEqual(s["payout-agent"]["error"], "")
            t = s["payout-agent"]["timer"]
            self.assertTrue(1.5 <= t["refused"] < 2.5, t)
            self.assertTrue(0 < t["last_allowed"] < t["refused"], t)
            self.assertIsNone(s["refund-agent"]["timer"])
            with open(self.env["LIVE_RESULTS"]) as f:
                saved = f.read().splitlines()
            self.assertEqual(len(saved), 2, saved)
            self.assertIn(f",LangChain,{t['refused']:.1f},", saved[1])
            self.assertTrue(s["refund-agent"]["error"])
            self.assertTrue(all(t["decision"] == "allow" for t in s["refund-agent"]["trace"]))
        finally:
            p.send_signal(signal.SIGTERM); p.wait(10); p.stdout.close()

    def test_live_check(self):
        self.people["b"]["groups"] = []
        self.write(self.people)
        r = subprocess.run([sys.executable, os.path.join(HERE, "live_check.py")], env=self.env, capture_output=True, text=True, timeout=60)
        self.assertIn("Agent A: ALLOWED", r.stdout); self.assertIn("Agent B: DENIED", r.stdout)

    def test_missing_settings_are_named(self):
        env = {k: v for k, v in self.env.items() if k != "WEIL_AGENT_B_SECRET_KEY"}
        r = subprocess.run([sys.executable, os.path.join(HERE, "live.py")], env=env, capture_output=True, text=True, timeout=30)
        self.assertIn("WEIL_AGENT_B_SECRET_KEY", r.stderr); self.assertNotEqual(r.returncode, 0)


unittest.main(verbosity=2)
