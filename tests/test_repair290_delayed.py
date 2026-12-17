import unittest
from types import SimpleNamespace
from unittest.mock import patch

from quorune.errors import GameRuleError
from quorune.trigger_processing import PriorEventWindow, dispatch_prior_events


class PriorGroup(unittest.TestCase):
    def test_repair290_delayed_PriorGroup_selection(self):
        from tests.test_repair279_delayed import ReceiptTests
        f = ReceiptTests()
        f.setUp()
        row = f.owner.schedule_delayed_trigger(controller="B", **f.args)
        ordinary = SimpleNamespace(sources=(), source_zones={}, source_characteristics={})
        before = PriorEventWindow("step.begin", ordinary, f.owner.delayed_event_window())
        pending = ["held"]

        def send(choice):
            dispatch_prior_events(f.host, before, before.event, iter(({"n": 1}, {"n": 2})),
                                  trigger_batch=pending, choices={row.ref: choice})

        def observe(host, event, context, **kwargs):
            kwargs["trigger_batch"].append(context["n"])

        with patch("quorune.trigger_discovery.dispatch_semantic_event", side_effect=observe) as dispatch:
            for choice in (("C", 1), ("B", True), ("B", 2)):
                with self.assertRaises(GameRuleError):
                    send(choice)
                dispatch.assert_not_called()
                self.assertTrue(row.active)
                self.assertEqual(["held"], pending)
            send(("B", 1))
        self.assertEqual(["held", 1, 2], pending[:-1])
        self.assertEqual(row.ref, pending[-1].context["delayed_trigger_ref"])
        self.assertFalse(row.active)

    def test_late(self):
        from tests.test_repair289_zone import Zone
        f = Zone()
        self.addCleanup(f.doCleanups)
        f.setUp()
        event = "permanent.phases_out"
        from quorune.trigger_processing import capture_prior_observers
        early = f.delay(event)
        before = capture_prior_observers(f.engine, event)
        late = f.delay(event)
        pending = []
        dispatch_prior_events(f.engine, before, event, ({"card": "C1"}, {"card": "C2"}),
                              trigger_batch=pending, choices={early.ref: ("B", 0)})
        self.assertEqual([early.ref], [item.context["delayed_trigger_ref"] for item in pending])
        self.assertTrue(late.active)
