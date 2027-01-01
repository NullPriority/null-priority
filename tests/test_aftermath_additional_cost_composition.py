"""Check Aftermath composition and counter-qualified homogeneous target sets."""

import unittest

from common import minimal_card_record
from quorune.compiler.any_number_target_sets import any_number_target_set_template
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry


_AFTER = "Aftermath (Cast this spell only from your graveyard. Then exile it.)"
_SACRIFICE = "As an additional cost to cast this spell, sacrifice a creature."


def _split(*, front="Draw a card.", back):
    record = minimal_card_record(
        oracle_id="6e0b42e2-12d6-4fd1-b1eb-9b87c2c03f2d",
        name="Study // Sentence",
        mana_cost="{1}{U} // {2}{B}",
        mana_value=5,
        type_line="Instant // Sorcery",
        oracle_text=f"{front}\n//\n{back}",
        colors=("U", "B"),
        color_identity=("U", "B"),
        keywords=("Aftermath",),
        layout="split",
        faces=(
            {
                "name": "Study", "type_line": "Instant", "oracle_text": front,
                "mana_cost": "{1}{U}", "colors": ["U"], "keywords": [],
            },
            {
                "name": "Sentence", "type_line": "Sorcery", "oracle_text": back,
                "mana_cost": "{2}{B}", "colors": ["B"], "keywords": ["Aftermath"],
            },
        ),
    )
    return compile_oracle_card(
        record, capability_registry=load_default_capability_registry(),
        capability_profile="commander_review",
    )


class AftermathCompositionTests(unittest.TestCase):
    def test_aftermath_binds_the_back_face_sacrifice_without_altering_the_front(self):
        ir = _split(back=f"{_AFTER}\n{_SACRIFICE}\nDestroy target creature.")
        front, back = ir.faces
        self.assertEqual(front.face_name, "Study")
        self.assertEqual(back.face_name, "Sentence")
        self.assertFalse(front.residuals)
        self.assertFalse(back.residuals)
        self.assertEqual([node.kind for node in back.nodes], ["keyword_ability", "spell_ability"])
        keyword, spell = back.nodes
        self.assertEqual(keyword.span.line, 1)
        self.assertEqual(spell.span.line, 2)
        self.assertEqual(spell.cost["additional_costs"][0]["kind"], "sacrifice")
        self.assertEqual(spell.cost["additional_costs"][0]["predicate"]["controller"], "$actor")
        self.assertEqual(tuple(spell.cost["additional_costs"][0]["predicate"]["types_any"]), ("creature",))
        self.assertEqual(spell.effects[0]["op"], "destroy")
        self.assertEqual(tuple(spell.target_schema["types_any"]), ("creature",))
        self.assertIs(front.nodes[0].cost, None)


    def test_aftermath_keeps_unsupported_prices_or_extra_results_uncompiled(self):
        for body in (
            "As an additional cost to cast this spell, sacrifice target creature.\nDestroy target creature.",
            f"{_SACRIFICE}\nDestroy target creature.\nYou gain 2 life.",
        ):
            back = _split(back=f"{_AFTER}\n{body}").faces[1]
            self.assertTrue(back.residuals)
            self.assertFalse(any(node.exact and node.kind == "spell_ability" and node.cost for node in back.nodes))


    def test_plural_counter_qualifier_preserves_the_selected_creature_set(self):
        compiled = any_number_target_set_template(
            "Exile any number of target creatures that have -1/-1 counters on them."
        )
        self.assertIsNot(compiled, None)
        _, (effect,), schema, _ = compiled
        self.assertEqual(effect, {
            "op": "exile_permanent_targets",
            "cards": "$targets",
            "maximum_targets": {"kind": "selected_target_count", "schema_version": 1},
            "announced_target_count": True,
        })
        self.assertEqual(schema["zones"], ["battlefield"])
        self.assertEqual(schema["types_any"], ["creature"])
        self.assertEqual(schema["state_predicate"]["counter_name"], "-1/-1")
        self.assertEqual(schema["state_predicate"]["minimum_counter_count"], 1)
        self.assertEqual(schema["count_parameter"]["selection"], "up_to")


    def test_plural_counter_normalization_does_not_drop_a_count_or_qualifier(self):
        for phrase in (
            "that have two -1/-1 counters on them",
            "that have -1/-1 counters on them and are tapped",
        ):
            self.assertIs(any_number_target_set_template(
                f"Exile any number of target creatures {phrase}."
            ), None)


    def test_owned_permanent_return_keeps_ownership_in_the_announced_set(self):
        _, (effect,), schema, _ = any_number_target_set_template(
            "Return any number of target permanents you own to your hand."
        )
        self.assertEqual(effect["op"], "return_permanent_targets_to_owner_hand")
        self.assertEqual(effect["maximum_targets"], {"kind": "selected_target_count", "schema_version": 1})
        self.assertEqual(schema["zones"], ["battlefield"])
        self.assertEqual(schema["owner_relation"], "you")
        self.assertNotIn("controller_relation", schema)
        self.assertEqual(schema["count_parameter"]["selection"], "up_to")
        self.assertIs(any_number_target_set_template(
            "Return any number of target permanents you control to your hand."
        ), None)
