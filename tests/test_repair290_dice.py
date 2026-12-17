import unittest
from unittest.mock import Mock, patch

from quorune.semantics import SemanticProgram, SemanticRegistry
from quorune.semantic_runtime.context import SemanticNodeError
from tests import test_repair285_dice as mixed


class RegisteredTests(unittest.TestCase):
    def setUp(self):
        self.case = mixed.MixedTests()
        self.case.setUp()
        self.host = self.case.host
        self.host.semantics = SemanticRegistry(include_builtin_packs=False)
        self.host.semantic_program_is_current_trusted = Mock(return_value=True)
        self.store = dict(op="store_dice", sides=6, count=2, adjustment=-2, ability_pair="private-pair")
        self.register(dict(op="reroll_stored_dice", ability_pair="private-pair"))
        self.register(self.store)

    def register(self, effect, trust="trusted"):
        event = "permanent.enter.self" if effect["op"] == "store_dice" else "step.begin"
        from copy import deepcopy
        from quorune.rules.cumulative_object_upkeep import CONTROLLER_UPKEEP

        program = SemanticProgram(
            ability_id="trigger:" + event,
            event_condition=deepcopy(CONTROLLER_UPKEEP) if event == "step.begin" else None,
            key=event, label="Fixture", active_zone="battlefield", event=event,
            oracle_id=self.case.f.card.oracle_id, trust_level=trust, effects=[dict(effect)],
            provenance=dict(source_oracle_hash="fixture", source_rulings_hash="fixture",
                            authored_by="fixture", review_status="fixture"), tests=[self.id()],
        )
        self.host.semantics.put(program)
        item = self.host.state.stack[-1]
        item.semantic_key = event
        if event == "step.begin":
            item.context.update(event=event, step="upkeep", player=item.controller)
        else:
            card = self.case.f.card
            item.context.update(event="permanent.enter", card=card.ref, to="battlefield",
                                card_object_identity=card.logical_object_id, types=["creature"],
                                card_zone_change_counter=card.zone_change_counter)

    def test_registered_pair(self):
        with patch("quorune.rules.die_roll_occurrence.roll_fixed_die", side_effect=[1, 5]) as rolls:
            self.assertIsNone(self.case.resolve(self.store))
        self.assertEqual(2, rolls.call_count)
        self.assertEqual([(6, -1), (6, 3)], [(s.sides, s.value) for s in self.case.f.read().slots])
        self.case.f.command("S2")
        effect = dict(op="reroll_stored_dice", ability_pair="private-pair")
        self.register(effect)
        offer = self.case.resolve(effect)
        self.assertEqual("B", offer["player"])
        select, = offer["then_by_choice"]["1"]
        finish, = self.case.resolve(select)["then_by_choice"]["finish"]
        self.host.semantic_program_is_current_trusted.return_value = False
        with self.assertRaises(SemanticNodeError):
            self.case.resolve(finish)
        self.host.semantic_program_is_current_trusted.return_value = True
        with patch("quorune.rules.die_roll_occurrence.roll_fixed_die", return_value=4):
            self.assertIsNone(self.case.resolve(finish))
        self.assertEqual([-1, 4], [s.value for s in self.case.f.read().slots])

    def test_foreign(self):
        for changes in (dict(count=True), dict(sides=0), dict(adjustment=False)):
            with self.assertRaises(ValueError):
                self.register(dict(self.store, **changes))
        with self.assertRaises(ValueError):
            self.register(self.store, trust="provisional")
        with patch("quorune.rules.die_roll_occurrence.roll_fixed_die") as sampler:
            for changes in (dict(count=1), dict(adjustment=0), dict(ability_pair="other")):
                with self.assertRaises(SemanticNodeError):
                    self.case.resolve(dict(self.store, **changes))
            sampler.assert_not_called()
        self.assertFalse(self.case.f.read().slots)
        self.host._dispatch_semantic_event.assert_not_called()

    def test_pair_and_subscription(self):
        from dataclasses import replace

        registry = self.host.semantics
        partner = registry.get("step.begin")
        with self.assertRaises(ValueError):
            replace(partner, event_condition=None)
        with self.assertRaises(ValueError):
            self.register(dict(self.store, ability_pair=" private-pair"))
        registry.remove(partner.key)
        with self.assertRaises(SemanticNodeError):
            self.case.resolve(self.store)
        registry.put(partner)
        registry.put(replace(partner, key="duplicate", ability_id="trigger:duplicate"))
        with self.assertRaises(SemanticNodeError):
            self.case.resolve(self.store)
        self.assertFalse(self.case.f.read().slots)

    def test_event_binding(self):
        item = self.host.state.stack[-1]
        item.context["card_object_identity"] = "other@0"
        with self.assertRaises(SemanticNodeError):
            self.case.resolve(self.store)
        self.case.f.command("S2")
        effect = dict(op="reroll_stored_dice", ability_pair="private-pair")
        self.register(effect)
        context = self.host.state.stack[-1].context
        for field, wrong in (("event", None), ("step", "beginning_combat"), ("player", "A")):
            with patch.dict(context, {field: wrong}), self.assertRaises(SemanticNodeError):
                self.case.resolve(effect)
        self.host._dispatch_semantic_event.assert_not_called()
