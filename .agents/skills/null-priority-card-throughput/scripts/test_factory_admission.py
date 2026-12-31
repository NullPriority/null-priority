"""Factory opt-in at the existing sealed controller boundary, using a temporary ledger."""
import json
import os
import unittest
from unittest.mock import Mock, patch

import governor
import hub_control as ctl
import test_hub_control
from test_campaign_planner import family, seal


class FactoryAdmission(unittest.TestCase):
    def setUp(self):
        f = self.f = test_hub_control.ControllerPaths()
        self.addCleanup(f.doCleanups)
        f.setUp()
        self.enterContext(patch.dict(os.environ, CODEX_THREAD_ID="trusted"))
        f.settings["run"].update(initial_authors=10, author_cap=10)
        f.context["authority"]["author_cap"] = 10
        f.context["capacity"].update(active_authors=2, author_cap=10)
        f.context["governor"] = governor.evaluate_model(25, 20, 80, 0, 8, 16, 1, 0, .55, False, False)
        f.state["cards"] = [card for name in "abcdefghij" for card in family(
            name, 10, classification="new", source_qualified=True, eligible=True)]
        f.state["handoffs"] = [seal(name, 30, status="running") for name in ("a", "b")]

    def transition(self, mode):
        with self.f.ledger.open("a") as stream:
            stream.write(json.dumps(dict(phase="factory_transition", previous="trusted",
                                         factory_mode=mode, controller_id="trusted", recorded_ns=stream.tell(),
                                         target_revision=self.f.target.revision)) + "\n")

    def plan(self):
        f = self.f
        return ctl.record_plan(f.target, f.settings, f.context, f.state, 1000, factory_author=True)

    def test_running_assignments_charge_author_slots_only(self):
        f = self.f
        with patch.dict(f.context, governor=governor.evaluate(25, 20, 80, 0, 8, 16, 1)):
            self.assertFalse(f.decision()["actions"])
        self.transition("active")
        row = self.plan()
        decision = ctl.guard.artifact(f.artifacts, row["decision"], True)
        plan = decision["decision"]["plan"]
        self.assertEqual(8, len(row["actions"]))
        self.assertEqual(f.state["handoffs"], plan["preserved_handoffs"])
        self.assertEqual(set("cdefghij"), {h["owner"] for h in plan["handoffs"]})
        f.state["handoffs"].append(seal("waiting", 60, status="ready"))
        self.assertFalse(self.plan()["actions"])

    def test_authority_native_and_sealed_caps(self):
        self.transition("active")
        f = self.f
        f.context["authority"]["author_cap"] = 5
        self.assertEqual(3, len(self.plan()["actions"]))
        f.context["governor"] = governor.evaluate_model(25, 20, 80, 0, 8, 9, 1, 0, .55, False, False)
        self.assertEqual(1, len(self.plan()["actions"]))
        f.context["sealed"] = {"author_cap": 10}
        with self.assertRaisesRegex(ValueError, "sealed"):
            self.plan()

    def test_busy_generator_never_grants_heavy_actions(self):
        f = self.f
        f.state["metrics"]["active_heavy_producers"] = 1
        f.state["generation"] = dict(source=f.state["source"], owners=[
            dict(owner="reports", key="a", status="missing", evidence_ref="proof")])
        with patch.dict(f.context, governor=governor.evaluate(25, 20, 80, 0, 8, 16, 1)):
            with self.assertRaisesRegex(ValueError, "producer capacity"):
                f.decision()
        self.transition("active")
        self.assertEqual({"PROPOSE_HANDOFF"}, {a["kind"] for a in self.plan()["actions"]})
        with patch.dict(f.settings["identity"], role="hub"), self.assertRaises(ValueError):
            self.plan()
        with patch.dict(f.state, verification_dispatch={}), self.assertRaises(ValueError):
            self.plan()

    def test_measured_memory_admits_only_factory_handoffs(self):
        f = self.f
        sample = governor.evaluate_model(25, 3.9, 80, 0, 8, 16, 1, .2, .55, False, False)
        self.assertTrue(sample["model_only"])
        self.assertEqual("red", governor.evaluate(25, 1.99, 80, 0, 8, 16, 1)["state"])
        f.context["governor"] = json.loads(json.dumps(sample))
        with self.assertRaisesRegex(ValueError, "author-only"):
            f.decision()
        self.transition("active")
        row = self.plan()
        self.assertEqual(3, len(row["actions"]))
        self.assertEqual({"PROPOSE_HANDOFF"}, {a["kind"] for a in row["actions"]})

    def test_model_gate_recomputes_headroom_and_streak(self):
        sample = governor.evaluate_model(25, 2.8, 80, 0, 8, 16, 1, .2, .55, False, False)
        self.assertEqual(1, governor._model_slots(sample))
        for change in (dict(green_streak=1), dict(reserve_gib=0), dict(model_gib=None),
                       dict(model_gib=True), dict(model_gib=.7), dict(available_gib=5.9),
                       dict(model_max_add=2), dict(model_only=False), dict(hold=True),
                       dict(after_reserve_gib=5.99), dict(quota=True), dict(state="amber"),
                       dict(cpu_pct=82), dict(queue=50), dict(disk_gib=24), dict(limit=8)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                governor._model_slots({**sample, **change})
        with self.assertRaises(ValueError):
            governor._model_slots({**governor.evaluate(25, 1.99, 80, 0, 8, 16, 1),
                                   "state": "green", "model_max_add": 1})
        legacy = governor.evaluate(25, 20, 80, 0, 8, 16, 1)
        self.assertEqual(2, governor._model_slots(dict(legacy, model_max_add=8)))

    def test_original_model_receipt_stays_on_its_recorded_policy(self):
        old = dict(state="green", hold=False, green_streak=2, cpu_pct=25, available_gib=7.9,
                   after_reserve_gib=7.9 - (.2 + 3 * .55), disk_gib=80, queue=0, active=8,
                   limit=16, max_add=0, quota=False, reserve_gib=.2, model_gib=.55,
                   model_only=True, model_max_add=3)
        self.assertEqual(3, governor._model_slots(old))
        with self.assertRaises(ValueError):
            governor._model_slots(dict(old, model_max_add=4))
        with self.assertRaises(ValueError):
            governor._model_slots(dict(old, available_gib=3.9, after_reserve_gib=3.9 - (.2 + 3 * .55)))

    def test_pressure_invalidates_pending_approval(self):
        self.transition("active")
        f = self.f
        row = self.plan()
        for invalid in (dict(state="red"), dict(after_reserve_gib=4), dict(cpu_pct=92),
                        dict(hold=True), dict(model_max_add=True), dict(disk_gib=None)):
            with self.subTest(invalid), patch.dict(f.context["governor"], invalid), self.assertRaises(ValueError):
                self.plan()
        with self.assertRaisesRegex(ValueError, "superseded"):
            ctl.authorize_action(f.target, row["decision"], row["actions"][0]["key"],
                                 "PROPOSE_HANDOFF", source=f.state["source"], factory_author=True)

    def test_consumer_rechecks_dispatcher_under_writer_lease(self):
        f = self.f
        with self.assertRaisesRegex(ValueError, "fenced"):
            self.plan()
        self.transition("active")
        with self.assertRaisesRegex(ValueError, "fenced"):
            f.decision()
        row = self.plan()
        operation = Mock()
        args = (f.target, row["decision"], row["actions"][0]["key"], "PROPOSE_HANDOFF")
        kwargs = dict(source=f.state["source"], operation=operation, controller_id="trusted")
        with self.assertRaisesRegex(ValueError, "dispatcher"):
            ctl.apply_action(*args, **kwargs)
        self.transition("paused")
        with self.assertRaisesRegex(ValueError, "fenced"):
            ctl.apply_action(*args, **kwargs, factory_author=True)
        operation.assert_not_called()

    def test_same_controller_must_replan_after_pause(self):
        self.transition("active")
        f = self.f
        row = self.plan()
        self.transition("paused")
        self.transition("active")
        with self.assertRaisesRegex(ValueError, "dispatcher changed"):
            ctl.authorize_action(f.target, row["decision"], row["actions"][0]["key"],
                                 "PROPOSE_HANDOFF", source=f.state["source"], factory_author=True)
        new = self.plan()
        self.assertNotEqual(row["decision"], new["decision"])
        ctl.authorize_action(f.target, new["decision"], new["actions"][0]["key"],
                             "PROPOSE_HANDOFF", source=f.state["source"], factory_author=True)
