from dataclasses import replace
from unittest.mock import patch

from damage_replacement_support import DamageReplacementPipelineBase
from quorune import damage_prevention_creation as creation
from quorune.model import StackItem
from quorune.manifest import MANIFEST_MARKER
from quorune.morph import MORPH_FACE_DOWN_ANNOTATION, face_down_characteristics
from tests import test_repair280_integrated_prevent as fixtures


import unittest
from types import SimpleNamespace as Row
from quorune.replacement.model import ReplacementClass, ReplacementEffect
from quorune.replacement.operations import CreateNestedEvent, PreventAmount
from quorune.rules.first_combat_outcomes import seal_combat_source_power
from quorune.rules.controlled_subtype_damage_batch import controlled_trample_combat_occurrences


class ChoiceTests(DamageReplacementPipelineBase):
    def test_source_visibility(self):
        engine = self.session(2821207, players=4).engine
        card = self.add_permanent(engine, seat="B", name="Goblin Engineer", ref="opaque")
        def candidates(actor):
            rows = engine._semantic_choice_object_rows(actor, {"op": "choose_damage_source"})
            return engine._semantic_choice_damage_source_candidates(actor, rows)
        def pin():
            return creation.pin_chosen_damage_source(engine, source_ref=card.ref, controller="A")

        card.face_down = True
        card.annotations[MANIFEST_MARKER] = {"schema_version": 1}
        card.annotations[MORPH_FACE_DOWN_ANNOTATION] = face_down_characteristics("morph")
        for seat in engine.active_seats:
            self.assertIn(card.ref, candidates(seat))
        self.assertEqual(("?", "?"), (pin().printed_name, pin().oracle_id))
        card.zone = "command"
        self.assertNotIn(card.ref, candidates("A"))
        card.face_down = False
        card.annotations.clear()
        card.zone = "library"
        engine.state.stack.append(StackItem("stack", "frame", "triggered_ability", "A", "watch",
                                          referred_object_ids=[card.object_id]))
        card.known_to = list(engine.active_seats)
        card.revealed_to = list(engine.active_seats)
        for seat in engine.active_seats:
            self.assertIn(card.ref, candidates(seat))
        card.revealed_to = ["B"]
        with patch.object(creation, "source_snapshot", side_effect=AssertionError):
            self.assertRaises(creation.DamagePreventionCreationError, pin)
        self.assertNotIn(card.ref, candidates("B"))


class ScopeTests(unittest.TestCase):
    setUp = fixtures.IntegratedInfluenceTests.setUp
    proposal = fixtures.IntegratedInfluenceTests.proposal

    def test_repair282_life_ScopeTests_groups(self):
        def hit(identity, amount, keywords=("trample",)):
            return Row(combat=True, was_dealt=True, target_kind="player", source_zone="battlefield",
                       source_controller="A", target="B", source_types=("creature",),
                       source_keywords=keywords, source_logical_object_id=identity, dealt_amount=amount)
        def amounts(*events):
            return [row["amount"] for row in controlled_trample_combat_occurrences(
                events, event_id="combat", active_seats=frozenset("ABCD"))]
        unrelated = hit("s@1", 5, ())
        self.assertEqual([2], amounts(hit("s@2", 2), unrelated))
        self.assertEqual([6], amounts(unrelated, hit("s@2", 2), hit("another@1", 4)))
        self.assertRaises(ValueError, amounts, hit("", 2))

    def test_modified_children(self):
        batch, event = self.proposal()
        host = Row(state=self.state, _effective_card_data=lambda card: {"type_line": "Plane"},
                   _type_parts=lambda line: (("plane",), (), ()))
        self.state.cards["id"].zone = "command"
        self.state.cards["id"].face_down = False
        for melee, expected in ((True, ["D"]), (False, ["C", "D"])):
            self.state.influence_snapshot = replace(self.state.influence_snapshot,
                                                    planechase=True, grand_melee=melee)
            sealed = seal_combat_source_power(host, event)
            children = tuple(CreateNestedEvent({
                "kind": "damage", "affected_player": seat,
                "payload": {**event.to_dict()["payload"], "target": seat, "target_controller": seat},
            }) for seat in ("C", "D"))
            effect = ReplacementEffect("split", "static", "damage", ReplacementClass.OTHER,
                                       conditions={"target": {"eq": "B"}}, operations=children)
            result = self.fx.resolve(replace(batch, events=(sealed,)), effect)
            self.assertEqual(expected, [child.chooser for child in result.events[0].children])
            prevention = ReplacementEffect("static-prevent", "static", "damage", ReplacementClass.OTHER,
                conditions={"source_controller": {"eq": "C"}}, operations=(PreventAmount(),))
            result = self.fx.resolve(replace(batch, events=(sealed,)), prevention)
            self.assertEqual(5 if melee else 0, result.events[0].payload["amount"])

    def test_off_stack_controller(self):
        from quorune.damage import damage_proposal
        from quorune.damage_source import DamageSourceSnapshot

        batch, _ = self.proposal()
        self.state.players = dict.fromkeys(self.fx.seats)
        host = Row(state=self.state, active_seats=self.fx.seats)
        for actor, expected in (("A", [2]), ("C", [2, 3])):
            hit = damage_proposal(host, proposal_id="hit", actor=actor, source_ref="spell", target="B",
                                  amount=5, combat=False, reason="effect",
                                  source_override=DamageSourceSnapshot("spell", "s", "s@1", "C", "C"))
            sealed = seal_combat_source_power(host, hit.event(), effect_controller=hit.effect_controller)
            self.assertEqual("C", sealed.payload["source_controller"])
            result = self.fx.resolve(replace(batch, events=(sealed,)), self.fx.redirect("C"))
            self.assertEqual(expected, [row.payload["amount"] for row in result.events])
