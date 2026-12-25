"""Commit #15 Rust unlocks: Dispersal Shield and Jaded Response."""

from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.stack_counter import (
    GREATEST_PERMANENT_MV_COUNTER_FIELD,
    SHARED_CREATURE_COLOR_COUNTER_FIELD,
    bind_greatest_permanent_mv_counter,
    bind_shared_creature_color_counter,
)
from common import resolve_pinned_card_db
from capability_registry_support import compile_pinned_card


class Batch1Commit15RustUnlockTests(unittest.TestCase):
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

    def test_dispersal_shield_greatest_permanent_mv_exact_and_gated(self):
        ir = self._compile_pinned("Dispersal Shield")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        raw = {"op": "counter_stack_target", "stack": "$target.0", GREATEST_PERMANENT_MV_COUNTER_FIELD: 1}
        effect = {"op": "counter_stack_target", "stack": "S:1"}

        def _host(perm_mvs):
            cards = {}
            bf = []
            for idx, mv in enumerate(perm_mvs):
                oid = f"p{idx}"
                bf.append(oid)
                cards[oid] = SimpleNamespace(zone="battlefield", phased_out=False, controller="A", mv=mv)
            return SimpleNamespace(
                state=SimpleNamespace(
                    stack=[SimpleNamespace(ref="S:1", kind="spell", controller="B", card_object_id="s1")],
                    players={"A": SimpleNamespace(zones={"battlefield": bf})},
                    cards=cards,
                ),
            )

        class _FakeMV:
            def __init__(self, value):
                self._value = value

            def mana_value(self):
                return self._value

        with (
            patch("quorune.rules.stack_controller_payment_cost._target_spell_mana_value", return_value=3),
            patch("quorune.rules.stack_controller_payment_cost._ReferencedManaCost.read", side_effect=lambda _h, c: _FakeMV(c.mv)),
        ):
            self.assertEqual(effect, bind_greatest_permanent_mv_counter(_host([2, 3]), SimpleNamespace(controller="A"), raw, effect))
            self.assertEqual(effect, bind_greatest_permanent_mv_counter(_host([5]), SimpleNamespace(controller="A"), raw, effect))
            self.assertIsNone(bind_greatest_permanent_mv_counter(_host([2]), SimpleNamespace(controller="A"), raw, effect))
            self.assertIsNone(bind_greatest_permanent_mv_counter(_host([]), SimpleNamespace(controller="A"), raw, effect))

        # No permanents fails closed even for a 0-mana spell (CR 202.3 / Gatherer ruling).
        with (
            patch("quorune.rules.stack_controller_payment_cost._target_spell_mana_value", return_value=0),
            patch("quorune.rules.stack_controller_payment_cost._ReferencedManaCost.read", side_effect=lambda _h, c: _FakeMV(c.mv)),
        ):
            self.assertIsNone(bind_greatest_permanent_mv_counter(_host([]), SimpleNamespace(controller="A"), raw, effect))

    def test_jaded_response_shared_creature_color_exact_and_gated(self):
        ir = self._compile_pinned("Jaded Response")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        raw = {"op": "counter_stack_target", "stack": "$target.0", SHARED_CREATURE_COLOR_COUNTER_FIELD: 1}
        effect = {"op": "counter_stack_target", "stack": "S:1"}

        def _type_parts(type_line):
            return ({token.lower() for token in type_line.replace("—", " ").split()}, set(), set())

        def _host(target_colors, permanents):
            cards = {"s1": SimpleNamespace(zone="stack", data={"colors": list(target_colors), "type_line": "Instant"})}
            bf = []
            for idx, (type_line, colors, phased_out) in enumerate(permanents):
                oid = f"p{idx}"
                bf.append(oid)
                cards[oid] = SimpleNamespace(
                    zone="battlefield", phased_out=phased_out, controller="A",
                    data={"colors": list(colors), "type_line": type_line},
                )
            return SimpleNamespace(
                state=SimpleNamespace(
                    stack=[SimpleNamespace(ref="S:1", kind="spell", controller="B", card_object_id="s1")],
                    players={"A": SimpleNamespace(zones={"battlefield": bf})},
                    cards=cards,
                ),
                _effective_card_data=lambda card: card.data,
                _type_parts=_type_parts,
            )

        actor = SimpleNamespace(controller="A")
        self.assertEqual(effect, bind_shared_creature_color_counter(_host(("U", "R"), [("Creature — Elf", ("R",), False)]), actor, raw, effect))
        self.assertIsNone(bind_shared_creature_color_counter(_host(("B",), [("Creature — Elf", ("G",), False)]), actor, raw, effect))
        self.assertIsNone(bind_shared_creature_color_counter(_host(("R",), [("Enchantment", ("R",), False)]), actor, raw, effect))
        self.assertIsNone(bind_shared_creature_color_counter(_host(("R",), [("Creature — Goblin", ("R",), True)]), actor, raw, effect))
        self.assertIsNone(bind_shared_creature_color_counter(_host((), [("Creature — Myr", (), False)]), actor, raw, effect))


if __name__ == "__main__":
    unittest.main()
