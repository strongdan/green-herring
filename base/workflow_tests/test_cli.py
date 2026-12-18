"""Integration tests use generated fixtures and make no provider requests."""
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch

import bench
import challenge
import experiment as exp
import workflow as w


def answer(context, model):
    plans = bench.examples()
    for name, item in plans.items():
        item.update(ids=context["archive"]["answers"][name], why="Test fixture")
    signals = {name: dict(type="choice", choice="abstain", confidence=1,
                          probabilities=dict(A=0, B=0, C=0, abstain=1))
               for name in plans}
    return dict(answer=plans if model == "savant" else signals,
                input_tokens=5000, output_tokens=200 if model == "savant" else 0, seconds=0.5)


class RoutingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = w.prepare(43)

    def test_requests_are_independent_and_use_the_same_links(self):
        seen = []
        started, release = Event(), Event()

        def dispatch(model, body, key):
            seen.append(model)
            if model == "snap":
                started.set()
                if not release.wait(3):
                    raise TimeoutError
            else:
                if not started.wait(3):
                    raise TimeoutError
                release.set()
            return answer(self.ctx, model)

        rec = w.collect(self.ctx, "fixture", dispatch)
        self.assertCountEqual(seen, ["snap", "savant"])
        self.assertEqual((rec["savant"]["records"], rec["snap"]["records"]), (1536, 12))
        long = self.ctx["bodies"]["savant"]["messages"][0]["content"]
        short = self.ctx["bodies"]["snap"]["state"]
        self.assertIn("ONE flat object", long)
        self.assertNotIn("Test fixture", short)
        self.assertNotIn('"answers"', long + short)
        self.assertEqual(len(short.split("HANDOFFS\n")[1].splitlines()), 12)
        self.assertTrue(all(x in long for x in short.split("HANDOFFS\n")[1].splitlines()))
        self.assertEqual(w.decide(self.ctx, rec)["status"], "PASS")

    def test_slow_or_broken_snap_is_optional(self):
        done = Event()
        def delayed(model, body, key):
            if model == "snap":
                done.wait(3)
            return answer(self.ctx, model)
        try:
            self.assertIsNone(w.collect(self.ctx, "fixture", delayed)["snap"])
        finally:
            done.set()

        def offline(model, body, key):
            if model == "snap":
                raise TimeoutError
            return answer(self.ctx, model)
        self.assertIsNone(w.collect(self.ctx, "fixture", offline)["snap"])

    def test_savant_failure_has_no_fallback_or_retry(self):
        seen = []
        def broken(model, body, key):
            seen.append(model)
            if model == "savant":
                raise TimeoutError
            return answer(self.ctx, model)
        with self.assertRaises(w.Hold):
            w.collect(self.ctx, "fixture", broken)
        self.assertEqual(seen.count("savant"), 1)

    def test_advisory_thread_failure_does_not_disable_savant(self):
        seen = []
        def dispatch(model, *_):
            seen.append(model)
            return answer(self.ctx, model)
        with patch.object(w.Thread, "start", side_effect=RuntimeError):
            record = w.collect(self.ctx, "fixture", dispatch)
        self.assertEqual(seen, ["savant"])
        self.assertIsNone(record["snap"])
        self.assertEqual(w.decide(self.ctx, record)["status"], "PASS")

    def test_changed_shortlist_cannot_be_sent(self):
        original = challenge.build
        def diverge(mode, **config):
            prompt, archive, ids = original(mode, **config)
            if mode == "short":
                next(r for r in archive["records"] if r["id"] in ids)["text"] = "Changed"
            return prompt, archive, ids
        with patch.object(challenge, "build", side_effect=diverge), self.assertRaises(w.Hold):
            w.prepare(43)

    def test_switched_matches_its_own_rules(self):
        ctx = w.prepare(43, True)
        def dispatch(model, body, key):
            result = answer(ctx, model)
            if model == "savant":
                for case, choice in zip(exp.CASES, "CBB"):
                    result["answer"][case]["patch"] = choice
            return result
        rec = w.collect(ctx, "fixture", dispatch)
        self.assertEqual(w.decide(ctx, rec)["status"], "PASS")
        with self.assertRaises(w.Hold):
            w.decide(self.ctx, rec)


class InterfaceTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = Path(folder.name) / "new.json"
        self.current = Path(folder.name) / "archive.json"
        self.ctx = w.prepare(43)

    def invoke(self, status, *args):
        buf = StringIO()
        with redirect_stdout(buf):
            code = w.main(["--json", *map(str, args)])
        self.assertEqual(code, 0 if status == "PASS" else 1, buf.getvalue())
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["status"], status)
        return payload

    def test_bundled_workflow_is_offline_and_reproducible(self):
        with patch.object(w, "collect") as calls:
            report = self.invoke("PASS")
            calls.assert_not_called()
        self.assertEqual(report["seed"], 43)
        self.assertEqual(report["receipt_sha256"],
                         "4d3933bd31aa16d67838cfcc3091c940e839ccdf23ac1a5a4fd8ab0fcfd3ef0d")
        self.assertEqual(sum(c["controls_passed"] for c in report["cases"].values()), 15)
        self.assertEqual(sum(c["sweep_passed"] for c in report["cases"].values()), 22818)

    def test_demo_rechecks_five_scenarios(self):
        import workflow_demo
        viewer = workflow_demo.render()
        self.assertEqual(viewer.encode("utf8"), (w.BASE / "workflow.html").read_bytes())
        self.assertIn("Handoffs change", viewer)
        self.assertIn("H00523 · H00691 · H00818", viewer)
        with patch.object(workflow_demo.history, "changed_ids", return_value=[]):
            with self.assertRaisesRegex(ValueError, "three changed transfers"):
                workflow_demo.changed_panel(w.replay.read_receipt(w.EXAMPLE))

    def test_hold_on_missing_or_changed_data_before_any_network(self):
        rows = self.ctx["archive"]["records"]
        updates = [None, rows[1:], rows[::-1], [rows[0], *rows[:-1]],
                   [dict(rows[0], text="unrelated text"), *rows[1:]]]
        with patch.object(w, "collect") as calls:
            for changed in updates:
                self.current.write_text(json.dumps(changed))
                self.invoke("HOLD", "--live", "--save", self.out, "--against", self.current)
            calls.assert_not_called()
            self.assertFalse(self.out.exists())

    def test_no_call_or_clobber_on_existing_output(self):
        self.out.write_text("existing")
        with patch.object(w, "collect") as calls:
            self.invoke("HOLD", "--live", "--save", self.out)
            self.assertEqual(self.out.read_text(), "existing")
            calls.assert_not_called()

    def test_missing_key_and_duplicate_fields_hold(self):
        with patch.dict(os.environ, {"SUBQ_API_KEY": ""}):
            self.invoke("HOLD", "--live", "--save", self.out)
        self.assertFalse(self.out.exists())
        self.out.write_text('{"seed":43,"seed":43}')
        self.invoke("HOLD", "--capture", self.out)

    def test_broken_manifest_holds_before_provider(self):
        self.current.write_text("{}")
        with patch.object(w, "LOCK", self.current), patch.object(w, "collect") as calls:
            self.invoke("HOLD", "--live", "--save", self.out)
            calls.assert_not_called()

    def test_withheld_policy_cannot_be_planned(self):
        original = challenge.build
        def drop(mode, **config):
            return original(mode, withhold="midnight", **config)
        with patch.object(challenge, "build", side_effect=drop), patch.object(w, "collect") as calls:
            self.invoke("HOLD", "--live", "--save", self.out)
            calls.assert_not_called()
