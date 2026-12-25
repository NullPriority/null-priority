"""Commit #13 Rust unlocks: Cultivator Drone and Queen's Diamond."""

from types import SimpleNamespace
import unittest

from quorune.carddb import CardDatabase
from quorune.mana_restrictions import (
    ability_has_c_if_relevant,
    ability_mana_spend_context,
    mana_restriction_allows,
    spell_mana_spend_context,
    with_spell_spend_colors,
)
from quorune.oracle_ir import compile_oracle_card
from quorune.replacement.applicability import condition_matches
from quorune.replacement.immutable import thaw_value
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.source_qualified_damage_double import (
    current_counter_source_ids,
    required_counter_type,
    requires_chosen_subtype,
    requires_counter_source_ids,
    SourceQualifiedDamageDoubleHandler,
)
from common import resolve_pinned_card_db
from capability_registry_support import compile_pinned_card


class Batch1Commit13RustUnlockTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()
        cls.pinned_db = resolve_pinned_card_db()

    def _compile_pinned(self, name):
        with CardDatabase(self.pinned_db) as db:
            row = db.connection.execute(
                "SELECT oracle_id FROM cards WHERE name = ? LIMIT 1", (name,)
            ).fetchone()
            self.assertIsNotNone(row, name)
            return compile_pinned_card(
                self.registry, db.by_oracle_id(row[0]),
                compile_card_fn=compile_oracle_card,
            )

    def test_cultivator_drone_colorless_or_c_cost_mana_exact_and_restricted(self):
        ir = self._compile_pinned("Cultivator Drone")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        artifact_ctx = spell_mana_spend_context("Artifact")
        sorcery_ctx = spell_mana_spend_context("Sorcery")
        colorless_spell = with_spell_spend_colors(artifact_ctx, (), cast_flags="")
        colored_c_spell = with_spell_spend_colors(sorcery_ctx, ("U",), cast_flags="C")
        colored_plain_spell = with_spell_spend_colors(sorcery_ctx, ("U",), cast_flags="")

        colorless_ability = ability_mana_spend_context("Artifact", source_colors=(), has_c=False)
        colored_c_ability = ability_mana_spend_context("Creature", source_colors=("R",), has_c=True)
        colored_plain_ability = ability_mana_spend_context("Creature", source_colors=("R",), has_c=False)
        plain_ability = "mana-activate-ability-v1"

        self.assertTrue(mana_restriction_allows("colorless_or_c_cost_only", colorless_spell))
        self.assertTrue(mana_restriction_allows("colorless_or_c_cost_only", colored_c_spell))
        self.assertTrue(mana_restriction_allows("colorless_or_c_cost_only", colorless_ability))
        self.assertTrue(mana_restriction_allows("colorless_or_c_cost_only", colored_c_ability))

        self.assertFalse(mana_restriction_allows("colorless_or_c_cost_only", colored_plain_spell))
        self.assertFalse(mana_restriction_allows("colorless_or_c_cost_only", colored_plain_ability))
        self.assertFalse(mana_restriction_allows("colorless_or_c_cost_only", plain_ability))

        drone = SimpleNamespace(phased_out=False, controller="A")
        player = SimpleNamespace(zones={"battlefield": ["d"]}, stats={}, mana_pool={})
        host = SimpleNamespace(
            state=SimpleNamespace(players={"A": player}, cards={"d": drone}),
            _activated_abilities=lambda _card: (
                SimpleNamespace(mana_spend_restriction="colorless_or_c_cost_only"),
            ),
        )
        self.assertTrue(ability_has_c_if_relevant(host, "A", SimpleNamespace(mana={"C": 1})))
        self.assertFalse(ability_has_c_if_relevant(host, "A", SimpleNamespace(mana={"1": 1})))

    def test_queens_diamond_commander_mana_exact_and_restricted(self):
        ir = self._compile_pinned("Queen's Diamond")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        creature_ctx = spell_mana_spend_context("Legendary Creature — Human")
        commander_spell = with_spell_spend_colors(creature_ctx, ("W",), cast_flags="M")
        non_commander_spell = with_spell_spend_colors(creature_ctx, ("W",), cast_flags="")
        ability_ctx = ability_mana_spend_context("Artifact", source_colors=())

        self.assertTrue(mana_restriction_allows("commander_spell_only", commander_spell))
        self.assertFalse(mana_restriction_allows("commander_spell_only", non_commander_spell))
        self.assertFalse(mana_restriction_allows("commander_spell_only", ability_ctx))
        self.assertFalse(mana_restriction_allows("commander_spell_only", "mana-activate-ability-v1"))

    def test_uncivil_unrest_plus_one_counter_damage_double_exact_and_filtered(self):
        ir = self._compile_pinned("Uncivil Unrest")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        handler = SourceQualifiedDamageDoubleHandler()
        desc = {
            "handler_id": handler.handler_id,
            "schema_version": 1,
            "event": "damage",
            "condition": {"scope": "creature_with_plus_one_counters"},
            "modification": {"multiplier": 2, "additional": 0},
        }
        self.assertTrue(requires_counter_source_ids(desc))
        self.assertFalse(requires_chosen_subtype(desc))
        self.assertEqual("+1/+1", required_counter_type(desc))

        cards = {
            "p1": SimpleNamespace(zone="battlefield", phased_out=False, controller="A", counters={"+1/+1": 1}, logical_object_id="p1@1"),
            "charge": SimpleNamespace(zone="battlefield", phased_out=False, controller="A", counters={"charge": 2}, logical_object_id="charge@1"),
            "opp": SimpleNamespace(zone="battlefield", phased_out=False, controller="B", counters={"+1/+1": 1}, logical_object_id="opp@1"),
        }
        state = SimpleNamespace(cards=cards)
        self.assertEqual(("p1@1",), current_counter_source_ids(state, "A", "+1/+1"))
        self.assertEqual(("p1@1", "charge@1"), current_counter_source_ids(state, "A", None))

        ctx = SimpleNamespace(
            source_ref="UU", source_controller="A", component_id="uu:0",
            qualified_damage_counter_ids=("p1@1",),
        )
        effects = handler.lower(desc, ctx)
        self.assertEqual(1, len(effects))
        cond = thaw_value(effects[0].conditions)
        self.assertEqual({"in": ["p1@1"]}, cond["source_logical_object_id"])
        self.assertEqual({"contains_all": ["creature"]}, cond["source_characteristics"])

    def test_fire_servant_red_instant_sorcery_damage_double_exact_and_filtered(self):
        ir = self._compile_pinned("Fire Servant")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        handler = SourceQualifiedDamageDoubleHandler()
        desc = {
            "handler_id": handler.handler_id,
            "schema_version": 1,
            "event": "damage",
            "condition": {"scope": "red_instant_or_sorcery_spell"},
            "modification": {"multiplier": 2, "additional": 0},
        }
        self.assertFalse(requires_counter_source_ids(desc))
        self.assertFalse(requires_chosen_subtype(desc))
        self.assertIsNone(required_counter_type(desc))

        ctx = SimpleNamespace(source_ref="FS", source_controller="A", component_id="fs:0")
        effects = handler.lower(desc, ctx)
        self.assertEqual(1, len(effects))
        cond = thaw_value(effects[0].conditions)
        self.assertEqual({"eq": "stack"}, cond["source_zone"])
        self.assertEqual({"contains_any": ["R"]}, cond["source_colors"])
        self.assertEqual({"contains_any": ["instant", "sorcery"]}, cond["source_types"])
        self.assertEqual({"eq": "A"}, cond["source_controller"])
        self.assertTrue(condition_matches(effects[0].conditions, SimpleNamespace(payload={
            "amount": 3, "source_controller": "A", "source_zone": "stack",
            "source_colors": ["R"], "source_types": ["instant"],
        })))
        self.assertFalse(condition_matches(effects[0].conditions, SimpleNamespace(payload={
            "amount": 3, "source_controller": "A", "source_zone": "stack",
            "source_colors": ["U"], "source_types": ["instant"],
        })))
        self.assertFalse(condition_matches(effects[0].conditions, SimpleNamespace(payload={
            "amount": 3, "source_controller": "A", "source_zone": "battlefield",
            "source_colors": ["R"], "source_types": ["creature"],
        })))
        self.assertFalse(condition_matches(effects[0].conditions, SimpleNamespace(payload={
            "amount": 3, "source_controller": "B", "source_zone": "stack",
            "source_colors": ["R"], "source_types": ["sorcery"],
        })))


if __name__ == "__main__":
    unittest.main()
