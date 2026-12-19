"""Focused verification tests for Eldrazi Temple, Stern Scolding, and Crucible of the Spirit Dragon."""
from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from quorune.carddb import CardDatabase, CardRecord
from quorune.errors import GameRuleError
from quorune.mana_restrictions import (
    ability_mana_spend_context,
    add_spell_colors,
    mana_restriction_allows,
    spell_mana_spend_context,
)
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules import storage_mana
from quorune.target_predicates import target_predicate_matches


def _make_record(name: str, type_line: str, oracle_text: str, mana_cost: str = "{1}") -> CardRecord:
    return CardRecord(
        oracle_id=f"c4-{name.lower().replace(' ', '-')}",
        name=name,
        mana_cost=mana_cost,
        mana_value=1.0,
        type_line=type_line,
        oracle_text=oracle_text,
        power=None,
        toughness=None,
        loyalty=None,
        defense=None,
        colors=(),
        color_identity=(),
        keywords=(),
        produced_mana=(),
        layout="normal",
        released_at="2026-01-01",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )


class Batch1Commit4UnlocksTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()

    def _compile(self, record: CardRecord):
        return compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )

    def test_eldrazi_temple_compiles_exact_and_restricts_spells_and_abilities(self):
        rec = _make_record(
            "Eldrazi Temple",
            "Land",
            "{T}: Add {C}.\n{T}: Add {C}{C}. Spend this mana only to cast colorless Eldrazi spells or activate abilities of colorless Eldrazi.",
            mana_cost="",
        )
        ir = self._compile(rec)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
        r = "colorless_eldrazi_spell_or_ability"
        # Spells
        self.assertTrue(mana_restriction_allows(r, add_spell_colors(spell_mana_spend_context("Creature — Eldrazi"), ())))
        self.assertFalse(mana_restriction_allows(r, add_spell_colors(spell_mana_spend_context("Creature — Eldrazi"), ("U",))))
        self.assertFalse(mana_restriction_allows(r, add_spell_colors(spell_mana_spend_context("Artifact Creature — Construct"), ())))
        # Abilities
        self.assertTrue(mana_restriction_allows(r, ability_mana_spend_context("Creature — Eldrazi", source_colors=())))
        self.assertFalse(mana_restriction_allows(r, ability_mana_spend_context("Creature — Eldrazi", source_colors=("R",))))
        self.assertFalse(mana_restriction_allows(r, ability_mana_spend_context("Creature — Human", source_colors=())))
        self.assertFalse(mana_restriction_allows(r, ability_mana_spend_context("Creature — Eldrazi")))

    def test_stern_scolding_compiles_exact_and_filters_stack_creature_stats(self):
        rec = _make_record(
            "Stern Scolding",
            "Instant",
            "Counter target creature spell with power or toughness 2 or less.",
            mana_cost="{U}",
        )
        ir = self._compile(rec)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual("creature_spell_power_or_toughness_le_2", node.target_schema["predicate"])

        from quorune.model import CardInstance

        class _Host:
            def __init__(self, stats):
                self._stats = stats
                self.state = SimpleNamespace(cards={}, stack=())

            def _effective_card_data(self, card):
                return self._stats[card.object_id]

        stats = {
            "c1": {"power": "1", "toughness": "3"},
            "c2": {"power": "3", "toughness": "1"},
            "c3": {"power": "2", "toughness": "2"},
            "c4": {"power": "3", "toughness": "3"},
            "c5": {"power": "*", "toughness": "*"},
            "c6": {"power": "-1", "toughness": "5"},
        }
        host = _Host(stats)
        for oid, expected in (("c1", True), ("c2", True), ("c3", True), ("c4", False), ("c5", False), ("c6", True)):
            card = CardInstance(object_id=oid, oracle_id=oid, printed_name=oid, owner="A", controller="A", zone="stack", ref=oid)
            row = {"zone": "stack", "category": "spell", "card": card}
            self.assertEqual(
                expected,
                target_predicate_matches(
                    host, SimpleNamespace(predicate="creature_spell_power_or_toughness_le_2"), row,
                    types={"creature"}, supertypes=set(), colors=set(), derived={},
                ),
                oid,
            )
        # Non-creature spell fails
        noncreature = CardInstance(object_id="c1", oracle_id="c1", printed_name="c1", owner="A", controller="A", zone="stack", ref="c1")
        self.assertFalse(
            target_predicate_matches(
                host, SimpleNamespace(predicate="creature_spell_power_or_toughness_le_2"),
                {"zone": "stack", "category": "spell", "card": noncreature},
                types={"instant"}, supertypes=set(), colors=set(), derived={},
            )
        )

    def test_crucible_of_the_spirit_dragon_compiles_exact_and_validates_5color_split(self):
        rec = _make_record(
            "Crucible of the Spirit Dragon",
            "Land",
            (
                "{T}: Add {C}.\n"
                "{1}, {T}: Put a storage counter on this land.\n"
                "{T}, Remove X storage counters from this land: Add X mana in any combination of colors. Spend this mana only to cast Dragon spells or activate abilities of Dragons."
            ),
            mana_cost="",
        )
        ir = self._compile(rec)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
        split = storage_mana.split("WUBRG", 4, {"W": 1, "U": 1, "R": 2})
        self.assertEqual({"W": 1, "U": 1, "R": 2, "B": 0, "G": 0, "C": 0}, split)
        with self.assertRaises(GameRuleError):
            storage_mana.split("WUBRG", 4, {"C": 4})
        with self.assertRaises(GameRuleError):
            storage_mana.split("WUBRG", 3, {"W": 1, "U": 1, "R": 2})
        m = storage_mana.mode("WUBRG", {"R": 2, "G": 1}, tap_source=True, restriction="mana-restriction-v1|ability.subtypes_any=dragon|spell.subtypes_any=dragon")
        self.assertTrue(m.tap_source)
        self.assertEqual("mana-restriction-v1|ability.subtypes_any=dragon|spell.subtypes_any=dragon", m.restriction)

    def test_commit4_pinned_catalog_exactness_when_available(self):
        pinned = os.environ.get("QUORUNE_PINNED_CARD_DB")
        if not pinned or not Path(pinned).exists():
            self.skipTest("pinned catalog DB not configured")
        with CardDatabase(pinned) as db:
            for name in ("Eldrazi Temple", "Stern Scolding", "Crucible of the Spirit Dragon"):
                row = db.connection.execute("SELECT oracle_id FROM cards WHERE name = ? LIMIT 1", (name,)).fetchone()
                self.assertIsNotNone(row, name)
                ir = self._compile(db.by_oracle_id(row[0]))
                self.assertEqual("exact", ir.status, (name, ir.material_residuals))
                self.assertEqual((), ir.material_residuals, name)


if __name__ == "__main__":
    unittest.main()
