import unittest
from types import SimpleNamespace as NS

from quorune.compiler.counter_movement_templates import (
    departure_counter_transfer_binding, fixed_counter_movement_trigger_result)
from quorune.rules.departure_counter_transfer import DEPARTURE_PREFIX
from quorune.semantic_choices.departure_counter_transfer import (
    DepartureCounterTransferHandler, SemanticChoiceError)


class RoutedCounters(unittest.TestCase):
    def test_repair288_counters_RoutedCounters_transfer(self):
        def parse(names):
            return departure_counter_transfer_binding(
                DEPARTURE_PREFIX + f"put its {names} counters on target permanent you control.")

        for bad in ("charge or flying", "charge, flying", "charge, lore, and charge",
                    "hexproof from purple", "+1/1", "charge and draw a card"):
            self.assertIsNone(parse(bad), bad)
        spec = parse("hexproof from red, +1/+1, and lore")
        binding = NS(event=NS(value=spec.event), variant=spec.variant, body=spec.body,
                     active_zone=spec.active_zone, event_condition=spec.condition)
        _, (effect,), _, _ = fixed_counter_movement_trigger_result(binding, binding.body)
        query = NS(active_seats=["A", "B"], object=lambda ref, zones: NS(
            phased_out=False, controller="A", logical_object_id="A:1"))
        context = NS(actor="A", stack_controller="A", stack_label="transfer", stack_ref="item", query=query)
        resolved = dict(effect, card="target", player="A",
                        counters={"hexproof from red": 1, "+1/+1": 3, "charge": 2})
        handler = DepartureCounterTransferHandler()
        intent, = handler.prepare(resolved, context).preparation_intents
        self.assertEqual({p.counter_name: p.amount for p in intent.placements},
                         {"hexproof from red": 1, "+1/+1": 3})
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(dict(resolved, counter_kinds=["charge or flying"]), context)

    def test_crossing(self):
        from tests.test_impl241_57 import CommittedPlacementTests
        from quorune.rules.counter_threshold_reset import printed_threshold_reset

        fixture = CommittedPlacementTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        line = ("When the third lore counter is put on this artifact, shuffle your hand and "
                "graveyard into your library, then draw seven cards. Exile this artifact.")
        _, condition = printed_threshold_reset(line)
        for start, expected in ((2, 1), (3, 0)):
            batch = fixture.capture(fixture.placement("one", start, 5, kind="lore"))
            self.assertEqual(len(fixture.crossings(batch, condition)), expected)
        self.assertIsNone(printed_threshold_reset(line.replace("lore", "lore or charge")))
