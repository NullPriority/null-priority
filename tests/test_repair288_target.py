import unittest
from types import SimpleNamespace as NS

from quorune.aura.grammar import parse_enchant_lines
from quorune.damage_modifier_state import DamageSubject, PlaceCountersPreventionAftermath
from quorune.damage_prevention_creation import DamageSourceReferences
from quorune.enchant_spec import enchant_spec_to_dict, enchant_spec_from_dict, AuraRuleError
from quorune.errors import GameRuleError
from quorune.face_up_effect_model import validate_face_up_instruction
from quorune.effect_runtime.face_up import apply_targeted_face_up
from quorune.targets import TargetGroup
from quorune.zone_transitions import ZoneTransitionOwner


class TargetTests(unittest.TestCase):
    def test_conjunction(self):
        lines = ["Enchant tapped creature", "Enchant artifact"]
        spec = parse_enchant_lines(lines)
        self.assertIsNotNone(spec)
        self.assertEqual(spec, parse_enchant_lines(lines[::-1]))
        encoded = enchant_spec_to_dict(spec)
        self.assertEqual(spec, enchant_spec_from_dict(encoded))
        schema = spec.target_schema()
        TargetGroup.from_mapping(schema)
        self.assertEqual(["artifact", "creature"], schema["types_all"])
        self.assertIs(True, schema["tapped"])
        encoded["value"]["tapped"] = False
        with self.assertRaises(AuraRuleError):
            enchant_spec_from_dict(encoded)
        self.assertIsNone(parse_enchant_lines(lines + ["Enchant player"]))

    def test_waiting_reference(self):
        card = NS(object_id="c", logical_object_id="c1", zone="graveyard", ref="R",
                  face_down=False, phased_out=False)
        recipient = DamageSubject("R", "permanent", "A", "c", "c1", "A")
        pending = PlaceCountersPreventionAftermath(recipient, "+1/+1", "A", fixed_amount=1)
        shield = NS(subject=DamageSubject("B", "player", "B"), chosen_source=None,
                    aftermath=(pending,))
        state = NS(cards={"c": card}, stack=[], delayed_triggers=[], damage_redirections=[],
                   damage_prevention_shields=[shield])
        self.assertTrue(DamageSourceReferences.collect(state).permits(card, "R"))
        card.zone = "library"
        self.assertFalse(DamageSourceReferences.collect(state).permits(card, "R"))
        card.zone, card.logical_object_id = "graveyard", "c2"
        self.assertFalse(DamageSourceReferences.collect(state).permits(card, "R"))

    def test_repair288_target_TargetTests_flip(self):
        from tests import test_aura_targeting_entry as fixtures
        case = fixtures.AuraTargetingEntryEngineTests()
        case.setUpClass()
        self.addCleanup(case.tearDownClass)
        session, aura, target, records = case.fixture()
        engine = session.engine
        engine.move_card(aura.object_id, "battlefield", controller="A", log=False)
        with records:
            self.assertTrue(ZoneTransitionOwner(engine).turn_face_down(aura))
            effect = dict(op="turn_face_up", schema_version=3, card=aura.ref,
                          aura_attachment_ref=target.ref)
            with self.assertRaises(ValueError):
                validate_face_up_instruction(dict(effect, schema_version=1))
            with self.assertRaises(GameRuleError):
                apply_targeted_face_up(engine, dict(effect, aura_attachment_ref=aura.ref),
                                       actor="A", operation="turn_face_up", reason="fixture")
            current = engine.state.cards[aura.object_id]
            self.assertTrue(current.face_down)
            self.assertIsNone(current.attached_to)
            apply_targeted_face_up(engine, effect, actor="A", operation="turn_face_up", reason="fixture")
            current = engine.state.cards[aura.object_id]
            self.assertFalse(current.face_down)
            self.assertEqual(target.object_id, current.attached_to)
