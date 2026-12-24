import unittest
from unittest.mock import patch

from quorune.errors import GameRuleError
from quorune.model import StackItem
from quorune.trigger_processing import collect_trigger_items, place_trigger_items


class UsageTests(unittest.TestCase):
    def setUp(self):
        from tests.test_repair282_trigger import TriggerTests
        fixture = TriggerTests()
        fixture.setUp()
        self.f = fixture.f

    def test_repair285_usage_UsageTests_draw(self):
        from tests.test_limited_event_triggers import OptionalResultTriggerRuntimeTests as Base
        class Runtime(Base):
            pass
        Runtime.setUpClass()
        self.addCleanup(Runtime.tearDownClass)
        f = Runtime()
        f.setUp()
        self.addCleanup(f.tearDown)
        for performed in (False, True):
            session = f.session(825001)
            f.add(session.engine, "Terrasymbiosis")
            bear = f.add(session.engine, "Grizzly Bears")
            growth = f.add(session.engine, "Battlegrowth", zone="hand")
            f.prepare(session, mana={"G": 1})
            f.checkpoint(session)
            f.cast(session, "A", growth, [bear.ref])
            f.resolve_choice(session)
            if performed:
                f.choose(session, choice="apply")
            else:
                # A successful continuation alone must not spend the use.
                original = session.engine._continue_resolution
                def skip(**kwargs):
                    kwargs["effects"] = []
                    return original(**kwargs)
                with patch.object(session.engine, "_continue_resolution", side_effect=skip) as resume:
                    f.choose(session, choice="apply")
                    resume.assert_called_once()
            self.assertEqual(int(performed), len(f.uses(session)))

    def test_repair285_usage_UsageTests_window(self):
        from types import SimpleNamespace as NS
        f = self.f
        f.host.state.players = {s: NS(zones={"exile": []}) for s in "ABC"}
        f.host.state.active_player = "A"
        def schedule(seat):
            return f.owner.schedule_delayed_trigger(controller=seat, **{
                **f.args, "condition": {"step": "upkeep"}})
        schedule("B")
        schedule("C")
        def dispatch(kind, context, **kwargs):
            context["step"] = "end"
            schedule("A")
        f.host._next_ref.side_effect = (f"ref{i}" for i in range(20))
        f.host._dispatch_semantic_event.side_effect = dispatch
        def step(name):
            return [i.controller for i in collect_trigger_items(f.host, "step.begin", {"step": name, "player": "A"})]
        self.assertEqual(["B", "C"], step("upkeep"))
        f.host._dispatch_semantic_event.side_effect = None
        self.assertEqual([], step("end"))
        self.assertEqual(["A"], step("upkeep"))
        self.assertEqual([], step("upkeep"))

    def test_repair285_usage_UsageTests_controller(self):
        from unittest.mock import ANY
        f = self.f
        row = f.owner.schedule_delayed_trigger(controller="B", **f.args)
        window = f.owner.delayed_event_window()
        def bind(actor):
            return f.owner.bind_delayed_events("step.begin", ({}, {}), window=window,
                                               choices={row.ref: (actor, 1)})
        with self.assertRaises(GameRuleError):
            bind(ANY)
        self.assertTrue(row.active)
        self.assertEqual(["B"], [i.controller for i in bind("B")])
        self.assertFalse(row.active)

    def test_targets(self):
        f = self.f
        item = StackItem("one", "S", "triggered_ability", "A", "Trigger").to_dict()
        for invalid in ("C1", [" "], [True]):
            with self.assertRaises(GameRuleError):
                place_trigger_items(f.host, [{**item, "targets": invalid}])
            self.assertFalse(f.state.stack)
            f.host._log.assert_not_called()
        place_trigger_items(f.host, [{**item, "targets": ["C1"]}])
        self.assertEqual(["C1"], list(f.state.stack[0].targets))
