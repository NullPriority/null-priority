"""Focused verification tests for Elementalist's Palette and Priest of the Crossing unlocks."""
from __future__ import annotations

import os
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.scalar_effect_amounts import scalar_amount_shape_context
from quorune.counter_placement_sets import uses_source_power_combat_counter_set
from quorune.mana_restrictions import (
    ability_mana_spend_context,
    mana_restriction_allows,
    spell_mana_spend_context,
    with_spell_spend_colors,
)
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry


def _make_record(name: str, type_line: str, oracle_text: str, mana_cost: str = "{1}", power: str | None = None, toughness: str | None = None, keywords: tuple[str, ...] = ()) -> CardRecord:
    return CardRecord(
        oracle_id=f"c5-{name.lower().replace(' ', '-')}",
        name=name,
        mana_cost=mana_cost,
        mana_value=1.0,
        type_line=type_line,
        oracle_text=oracle_text,
        power=power,
        toughness=toughness,
        loyalty=None,
        defense=None,
        colors=(),
        color_identity=(),
        keywords=keywords,
        produced_mana=(),
        layout="normal",
        released_at="2026-01-01",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )


class Batch1Commit5UnlocksTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()

    def _compile(self, record: CardRecord):
        return compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )

    def test_elementalists_palette_compiles_exact_and_restricts_x_costs(self):
        rec = _make_record(
            "Elementalist's Palette",
            "Artifact",
            (
                "Whenever you cast a spell with {X} in its mana cost, put two charge counters on this artifact.\n"
                "{T}: Add one mana of any color.\n"
                "{T}: Add {C} for each charge counter on this artifact. Spend this mana only on costs that contain {X}."
            ),
            mana_cost="{3}",
        )
        ir = self._compile(rec)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
        r = "x_cost_only"
        # Spells
        base_spell = spell_mana_spend_context("Sorcery")
        self.assertTrue(mana_restriction_allows(r, with_spell_spend_colors(base_spell, ("R",), spell_cost="X")))
        self.assertFalse(mana_restriction_allows(r, with_spell_spend_colors(base_spell, ("R",), spell_cost="5+")))
        self.assertFalse(mana_restriction_allows(r, with_spell_spend_colors(base_spell, ("R",))))
        # Abilities
        self.assertTrue(mana_restriction_allows(r, ability_mana_spend_context("Artifact", has_x=True)))
        self.assertFalse(mana_restriction_allows(r, ability_mana_spend_context("Artifact", has_x=False)))
        self.assertFalse(mana_restriction_allows(r, ability_mana_spend_context("Artifact")))

    def test_priest_of_the_crossing_compiles_exact_and_keeps_forged_scalars_closed(self):
        rec = _make_record(
            "Priest of the Crossing",
            "Creature — Zombie Bird Cleric",
            "Flying\nAt the beginning of each end step, put X +1/+1 counters on each creature you control, where X is the number of creatures that died under your control this turn.",
            mana_cost="{3}{W}",
            power="3",
            toughness="3",
            keywords=("Flying",),
        )
        ir = self._compile(rec)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
        trigger = ir.faces[0].nodes[1]
        effect, = trigger.effects
        self.assertFalse(uses_source_power_combat_counter_set(effect))
        self.assertIsNotNone(scalar_amount_shape_context((effect,), trigger.mechanics))
        # Forged/malformed history_count scalar must still be caught by uses_source_power_combat_counter_set
        forged = {**effect, "amount": {**effect["amount"], "history_count": {"bad": True}}}
        self.assertTrue(uses_source_power_combat_counter_set(forged))

    def test_commit5_pinned_catalog_exactness_when_available(self):
        pinned = os.environ.get("QUORUNE_PINNED_CARD_DB")
        if not pinned or not Path(pinned).exists():
            self.skipTest("pinned catalog DB not configured")
        with CardDatabase(pinned) as db:
            for name in ("Elementalist's Palette", "Priest of the Crossing"):
                row = db.connection.execute("SELECT oracle_id FROM cards WHERE name = ? LIMIT 1", (name,)).fetchone()
                self.assertIsNotNone(row, name)
                ir = self._compile(db.by_oracle_id(row[0]))
                self.assertEqual("exact", ir.status, (name, ir.material_residuals))
                self.assertEqual((), ir.material_residuals, name)


if __name__ == "__main__":
    unittest.main()
