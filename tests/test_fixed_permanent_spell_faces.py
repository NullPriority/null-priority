import unittest

from common import minimal_card_record
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry


def _faces(text, *, layout="split", back_type="Sorcery", prefix=""):
    front = "Draw a card." if not prefix else prefix
    back_cost = "{X}{B}{G}" if back_type == "Sorcery" else ""
    return compile_oracle_card(
        minimal_card_record(
            oracle_id="face-fixture", mana_value=1,
            name="First // Second",
            mana_cost="{U}",
            type_line=f"Sorcery // {back_type}",
            oracle_text=f"{front} // {text}",
            layout=layout,
            faces=(
                {"name": "First", "oracle_text": front, "mana_cost": "{U}", "type_line": "Sorcery"},
                {"name": "Second", "oracle_text": text, "mana_cost": back_cost, "type_line": back_type},
            ),
        ),
        capability_registry=load_default_capability_registry(),
        capability_profile="commander_review",
    ).faces


class FixedPermanentSpellFacesTests(unittest.TestCase):
    def test_secondary_fortify_untap_and_hexproof_share_the_exact_creature_slot(self):
        text = "Put two +1/+1 counters on target creature and untap it. It gains hexproof until end of turn."
        _, back = _faces(text)
        (spell,) = back.nodes
        self.assertTrue(spell.exact)
        self.assertFalse(back.residuals)
        self.assertEqual(spell.target_schema["types_any"], ["creature"])
        self.assertEqual([effect["op"] for effect in spell.effects],
                         ["place_counters", "untap", "grant_keyword_until_end_of_turn"])
        self.assertEqual([effect["card"] for effect in spell.effects], ["$target.0"] * 3)
        _, near_miss = _faces(text + " Then each opponent draws a card.")
        self.assertTrue(near_miss.residuals)

    def test_secondary_animation_is_mandatory_and_keeps_the_artifact_target(self):
        text = "Target noncreature artifact you control becomes a 0/0 artifact creature. Put four +1/+1 counters on it."
        _, back = _faces(text)
        (spell,) = back.nodes
        self.assertTrue(spell.exact)
        self.assertEqual(spell.target_schema["controller_relation"], "you")
        self.assertEqual(spell.target_schema["types_none"], ["creature"])
        self.assertEqual(spell.effects[0]["target_artifact_animation"], "indefinite_zero")
        self.assertEqual(spell.effects[1]["amount"], 4)
        _, near_miss = _faces(text.replace("you control", "an opponent controls"))
        self.assertTrue(near_miss.residuals)

    def test_secondary_sweep_preserves_exact_paid_amount_and_battlefield_type_union(self):
        text = "Destroy each artifact, creature, and enchantment with mana value X."
        _, back = _faces(text)
        (spell,) = back.nodes
        (effect,) = spell.effects
        self.assertTrue(spell.exact)
        self.assertIsNone(spell.target_schema)
        self.assertEqual(effect["set"]["query"]["types_any"], ["artifact", "creature", "enchantment"])
        self.assertEqual(effect["set"]["mana_value_filter"]["comparison"], "equal")
        self.assertEqual(effect["set"]["mana_value_filter"]["value"]["kind"], "cast_x_effect_amount")
        _, near_miss = _faces(text.replace("value X.", "value X plus 1."))
        self.assertTrue(near_miss.residuals)

    def test_transformed_block_trigger_binds_the_actual_blocking_creature(self):
        text = ("Whenever this creature becomes blocked by a creature, "
                "the blocking creature gets -1/-1 until end of turn.")
        _, back = _faces(text, layout="transform", back_type="Creature")
        (trigger,) = back.nodes
        self.assertTrue(trigger.exact)
        self.assertFalse(back.residuals)
        self.assertEqual(trigger.event, "creature.becomes_blocked_by")
        self.assertEqual(trigger.effects[0]["card"], "$event.block_counterpart")
        _, near_miss = _faces(text.replace("the blocking creature", "target creature"),
                              layout="transform", back_type="Creature")
        self.assertFalse(any(effect.get("card") == "$event.block_counterpart"
                             for node in near_miss.nodes for effect in node.effects))
