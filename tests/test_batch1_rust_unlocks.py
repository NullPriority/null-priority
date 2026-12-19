"""Focused tests for Ajani Unyielding, Tainted Aether, and Confounding Conundrum unlocks."""
from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from quorune.carddb import CardDatabase, CardRecord
from quorune.counter_placement_sets import (
    CounterPlacementSetError,
    PAIRED_PLANESWALKER_LOYALTY_FIELD,
    paired_planeswalker_loyalty_includes_source,
)
from quorune.land_entry_condition_model import (
    opponent_other_land_arrival_condition,
    other_land_arrival_return_effect,
    other_land_arrival_return_effect_is_closed,
)
from quorune.native_rules import native
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.event_player_choice_shapes import event_bound_public_choice_recipient_has_left


def _make_record(name: str, type_line: str, oracle_text: str, mana_cost: str = "{1}", loyalty: str | None = None) -> CardRecord:
    return CardRecord(
        oracle_id=f"unlock-{name.lower().replace(' ', '-')}",
        name=name,
        mana_cost=mana_cost,
        mana_value=1.0,
        type_line=type_line,
        oracle_text=oracle_text,
        power=None,
        toughness=None,
        loyalty=loyalty,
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


class Batch1RustUnlocksTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()

    def _compile(self, record: CardRecord):
        return compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )

    def test_ajani_unyielding_compiles_exact_and_validates_amounts(self):
        rec = _make_record(
            "Ajani Unyielding",
            "Legendary Planeswalker — Ajani",
            (
                "+2: Reveal the top three cards of your library. Put all nonland permanent cards revealed this way into your hand and the rest on the bottom of your library in any order.\n"
                "−2: Exile target creature. Its controller gains life equal to its power.\n"
                "−9: Put five +1/+1 counters on each creature you control and five loyalty counters on each other planeswalker you control."
            ),
            mana_cost="{4}{G}{W}",
            loyalty="4",
        )
        ir = self._compile(rec)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
        ult = ir.faces[0].nodes[-1]
        effect, = ult.effects
        self.assertEqual("place_counters_on_set", effect["op"])
        self.assertEqual("+1/+1", effect["counter"])
        self.assertEqual(5, effect["amount"])
        self.assertEqual(1, effect[PAIRED_PLANESWALKER_LOYALTY_FIELD])
        self.assertFalse(paired_planeswalker_loyalty_includes_source(effect))
        # Negative validation: zero, bool, negative amounts fail closed
        for bad in (0, -5, True):
            with self.assertRaises(CounterPlacementSetError):
                paired_planeswalker_loyalty_includes_source({**effect, "amount": bad})
        # Native authority accepts amount=5 and rejects amount=0 / bool
        self.assertTrue(native.counter_pair_source_authority(("obj1", "inc1"), False, "$source", "+1/+1", 5))
        self.assertFalse(native.counter_pair_source_authority(("obj1", "inc1"), False, "$source", "+1/+1", 0))
        self.assertFalse(native.counter_pair_source_authority(("obj1", "inc1"), False, "$source", "+1/+1", True))
        # Mismatched counts must fail closed
        bad_rec = _make_record(
            "Mismatched Ajani",
            "Legendary Planeswalker — Ajani",
            "−9: Put five +1/+1 counters on each creature you control and two loyalty counters on each other planeswalker you control.",
            loyalty="4",
        )
        self.assertNotEqual("exact", self._compile(bad_rec).status)

    def test_tainted_aether_compiles_exact_and_binds_entering_controller(self):
        rec = _make_record(
            "Tainted Aether",
            "Enchantment",
            "Whenever a creature enters, its controller sacrifices a creature or land of their choice.",
            mana_cost="{2}{B}{B}",
        )
        ir = self._compile(rec)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual("creature.enter", node.event)
        effect, = node.effects
        self.assertEqual(["$context.controller"], effect["players"])
        self.assertEqual(["creature", "land"], effect["predicate"]["types_any"])
        self.assertEqual(1, effect["count"])

    def test_confounding_conundrum_compiles_exact_and_validates_closed_effect(self):
        rec = _make_record(
            "Confounding Conundrum",
            "Enchantment",
            (
                "When this enchantment enters, draw a card.\n"
                "Whenever a land an opponent controls enters, if that player had another land enter the battlefield under their control this turn, they return a land they control to its owner's hand."
            ),
            mana_cost="{1}{U}",
        )
        ir = self._compile(rec)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
        trigger = ir.faces[0].nodes[1]
        self.assertEqual("land.enter", trigger.event)
        self.assertEqual(opponent_other_land_arrival_condition(), trigger.event_condition)
        effect, = trigger.effects
        self.assertEqual(other_land_arrival_return_effect(), effect)
        self.assertTrue(other_land_arrival_return_effect_is_closed(effect))
        self.assertFalse(other_land_arrival_return_effect_is_closed({**effect, "count": 2}))
        # Departed recipient check
        fake_host = SimpleNamespace(state=SimpleNamespace(players={
            "A": SimpleNamespace(in_game=True),
            "B": SimpleNamespace(in_game=False),
        }))
        self.assertFalse(event_bound_public_choice_recipient_has_left(fake_host, effect, {**effect, "players": ["A"]}))
        self.assertTrue(event_bound_public_choice_recipient_has_left(fake_host, effect, {**effect, "players": ["B"]}))

    def test_commit3_pinned_catalog_exactness_when_available(self):
        pinned = os.environ.get("QUORUNE_PINNED_CARD_DB")
        if not pinned or not Path(pinned).exists():
            self.skipTest("pinned catalog DB not configured")
        with CardDatabase(pinned) as db:
            for name in ("Ajani Unyielding", "Tainted Aether", "Confounding Conundrum"):
                row = db.connection.execute("SELECT oracle_id FROM cards WHERE name = ? LIMIT 1", (name,)).fetchone()
                self.assertIsNotNone(row, name)
                ir = self._compile(db.by_oracle_id(row[0]))
                self.assertEqual("exact", ir.status, (name, ir.material_residuals))
                self.assertEqual((), ir.material_residuals, name)


if __name__ == "__main__":
    unittest.main()
