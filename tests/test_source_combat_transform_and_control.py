from __future__ import annotations

import unittest

from common import minimal_card_record
from quorune.compiler.fixed_control_templates import FIXED_CONTROL_CAPABILITY
from quorune.compiler.public_state_queries import fixed_battlefield_query_subject
from quorune.object_predicate import ObjectQuerySpec
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry


def _compile(name, text, **fields):
    record = minimal_card_record(
        oracle_id="96118404-537c-4868-a060-1aa1bb07bf8d",
        name=name,
        mana_cost="{2}{U}",
        mana_value=3,
        type_line="Creature — Spirit",
        oracle_text=text,
        **fields,
    )
    return compile_oracle_card(
        record,
        capability_registry=load_default_capability_registry(),
        capability_profile="commander_review",
    )


class SourceCombatTransformTests(unittest.TestCase):
    def test_source_combat_transform_binds_original_face_and_snapshot(self):
        attack = "When this creature deals combat damage to a player, transform it."
        front_text = f"Skulk (This creature can't be blocked by creatures with greater power.)\n{attack}"
        back_text = "This creature can't be blocked."
        faces = (
            {"name": "Uninvited Geist", "mana_cost": "{2}{U}", "type_line": "Creature — Spirit",
             "oracle_text": front_text, "power": "2", "toughness": "2"},
            {"name": "Unimpeded Trespasser", "type_line": "Creature — Spirit",
             "oracle_text": back_text, "power": "3", "toughness": "3", "color_indicator": ["U"]},
        )
        front, back = _compile(
            "Uninvited Geist // Unimpeded Trespasser",
            f"{front_text}\n//\n{back_text}",
            faces=faces, layout="transform", keywords=("Skulk",),
        ).faces
        (trigger,) = [node for node in front.nodes if node.text == attack]
        self.assertTrue(trigger.exact, trigger.residual_ids)
        self.assertEqual(trigger.span.line, 2)
        self.assertEqual(trigger.event, "damage.dealt.self")
        self.assertIsNone(trigger.target_schema)
        self.assertEqual(trigger.effects, ({
            "op": "transform", "card": "$source.zone_object",
            "expected_transform_count": "$source.transform_count",
        },))
        self.assertIn("permanent.transform.face_change", trigger.capability_dependencies)
        self.assertIn(trigger.text, front.oracle_text)
        self.assertFalse(any(effect.get("op") == "transform" for node in back.nodes for effect in node.effects))

    def test_source_attack_optional_transform_uses_the_original_source_and_chooser(self):
        source = "Guarded Spirit"
        text = "Whenever this creature attacks, you may transform it."
        (face,) = _compile(source, text).faces
        (trigger,) = face.nodes
        self.assertTrue(trigger.exact, face.residuals)
        self.assertEqual(trigger.event, "creature.attacks")
        self.assertIsNone(trigger.target_schema)
        (optional,) = trigger.effects
        self.assertEqual(optional["op"], "offer_optional_effect")
        self.assertEqual(optional["player"], "$controller")
        (transform,) = optional["effects"]
        self.assertEqual(transform, {"op": "transform", "card": "$source.zone_object",
                                     "expected_transform_count": "$source.transform_count"})

        for denied in (
            "Whenever a creature you control attacks, you may transform it.",
            "Whenever this creature attacks, you may transform target creature.",
            "Whenever this creature attacks, you may transform it and draw a card.",
        ):
            with self.subTest(text=denied):
                (refused,) = _compile(source, denied).faces
                self.assertTrue(any(residual.material and residual.text == denied for residual in refused.residuals))

    def test_source_attack_paid_transform_quotes_exact_price_and_rejects_unbound_result(self):
        text = "Whenever Pathfinder attacks, you may pay {1}{G}. If you do, transform her."
        name = "Pathfinder, Wild"
        (face,) = _compile(name, text).faces
        (trigger,) = face.nodes
        self.assertTrue(trigger.exact, face.residuals)
        self.assertEqual(trigger.event, "creature.attacks")
        (payment,) = trigger.effects
        self.assertEqual(payment["op"], "offer_optional_mana_payment")
        self.assertEqual(payment["player"], "$controller")
        self.assertEqual(payment["cost"], {"GENERIC": 1, "G": 1, "W": 0, "U": 0, "B": 0, "R": 0, "C": 0})
        self.assertEqual(list(payment["effects"]), [{"op": "transform", "card": "$source.zone_object",
                                                    "expected_transform_count": "$source.transform_count"}])
        for denied in (text.replace("{1}{G}", "{X}{G}"), text.replace("transform her", "transform that player")):
            with self.subTest(text=denied):
                (refused,) = _compile(name, denied).faces
                self.assertTrue(any(residual.material and residual.text == denied for residual in refused.residuals))

    def test_source_ordinal_cast_optional_transform_binds_exact_count_and_named_source(self):
        name = "Caster, Watchful"
        text = "Whenever you cast your third spell in a turn, you may transform Caster."
        (face,) = _compile(name, text).faces
        (trigger,) = face.nodes
        self.assertTrue(trigger.exact, face.residuals)
        self.assertEqual(trigger.event, "spell.cast")
        self.assertIn({"field": "caster_spell_number", "op": "eq", "value": 3},
                      trigger.event_condition["all"])
        self.assertIsNone(trigger.target_schema)
        (effect,) = trigger.effects
        self.assertEqual(effect["player"], "$controller")
        self.assertEqual(effect["effects"][0]["expected_transform_count"], "$source.transform_count")

        opponent = text.replace("you cast your", "an opponent casts their").replace("in a turn", "each turn")
        (opponent_face,) = _compile(name, opponent).faces
        (opponent_trigger,) = opponent_face.nodes
        self.assertTrue(opponent_trigger.exact, opponent_face.residuals)
        self.assertNotEqual(opponent_trigger.event_condition, trigger.event_condition)

        for denied in (
            text.replace("transform Caster", "transform it"),
            text.replace("your third spell in a turn", "your third spell this game"),
        ):
            with self.subTest(text=denied):
                (refused,) = _compile(name, denied).faces
                self.assertTrue(any(residual.material and residual.text == denied for residual in refused.residuals))

    def test_source_combat_transform_rejects_other_antecedents_and_partial_body(self):
        for text in (
            "When another creature you control deals combat damage to a player, transform it.",
            "When this creature deals combat damage to a player, transform that player.",
            "When this creature deals combat damage to a player, transform it and that player.",
        ):
            with self.subTest(text=text):
                (face,) = _compile("Synthetic Spirit", text).faces
                self.assertTrue(any(residual.material and residual.text == text for residual in face.residuals))
                self.assertFalse(any(node.exact and node.effects for node in face.nodes))


class TokenSubtypeControlTests(unittest.TestCase):
    def test_token_subtype_control_compiles_untargeted_permanent_control_on_entry(self):
        text = "When this creature enters, gain control of all Rat tokens."
        (face,) = _compile("Synthetic Spirit", text).faces
        (trigger,) = face.nodes
        self.assertTrue(trigger.exact, trigger.residual_ids)
        self.assertEqual(trigger.event, "permanent.enter.self")
        self.assertIsNone(trigger.target_schema)
        self.assertIn(FIXED_CONTROL_CAPABILITY, trigger.capability_dependencies)
        (effect,) = trigger.effects
        self.assertEqual(effect["op"], "gain_control_set")
        self.assertEqual(effect["controller"], "$controller")
        self.assertEqual(effect["source"], "$source")
        self.assertEqual(effect["duration"], "zone_object")
        self.assertEqual(effect["steps"], ["gain_control"])
        self.assertEqual(
            ObjectQuerySpec.from_dict(effect["predicate"]),
            ObjectQuerySpec(zones=("battlefield",), subtypes_all=("rat",), token=True),
        )

    def test_token_subtype_control_rejects_unrecognized_qualifiers_and_instruction_tails(self):
        self.assertIsNone(fixed_battlefield_query_subject("Unknowncreature tokens"))
        self.assertIsNone(fixed_battlefield_query_subject("Rat tokens in graveyards"))
        text = "When this creature enters, gain control of all Rat tokens. Put them in a face-down sideboard."
        (face,) = _compile("Synthetic Spirit", text).faces
        self.assertTrue(any(residual.material for residual in face.residuals))
        self.assertFalse(any(node.exact and node.effects for node in face.nodes))
