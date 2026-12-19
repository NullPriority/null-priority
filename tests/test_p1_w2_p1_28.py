"""P1-28 audit & E2E verification: Lattice Library (#7), Szadek (#56), and already-closed candidates."""

from __future__ import annotations

import os
from pathlib import Path
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.combat_damage_counters_mill import (
    CombatDamageCountersMillHandler,
    CombatDamageCountersMillPlan,
    combat_damage_counters_mill_descriptor,
    plan_combat_damage_counters_mill,
)
from quorune.rules.x_cost_spell_history import x_cost_spells_cast_this_turn
from quorune.semantics import SemanticRegistry


PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)


class P1Wave28AuditAndE2ETests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pinned_db = CardDatabase(PINNED_DB)
        cls.db = cls.pinned_db
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "P1-28",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Plains", 59),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls):
        cls.pinned_db.close()

    def _add_card(self, engine, record, *, seat: str = "A", zone: str = "hand", ref: str) -> CardInstance:
        card = CardInstance(
            object_id=f"fixture:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=seat,
            zone=zone,
            zone_timestamp=engine._next_zone_timestamp(),
            known_to=list(engine.seats) if zone == "battlefield" else [seat],
            revealed_to=list(engine.seats) if zone == "battlefield" else [seat],
        )
        engine.state.cards[card.object_id] = card
        if zone in engine.state.players[seat].zones:
            engine.state.players[seat].zones[zone].append(card.object_id)
        return card

    def _cast_spell(self, game, ref: str, *, x: int | None = None, seat: str = "A"):
        pkt = game.packet(f"pilot:{seat}", full=True)
        act = next(
            a for a in pkt["decision"]["ctx"]["legal"]["actions"]
            if a.get("id") == f"cast:{ref}"
        )
        payload = {
            "action_id": f"cast:{ref}",
            "cost_option": act["cost_options"][0]["id"],
            "pay": "auto",
        }
        if x is not None:
            payload["x"] = x
        res = game.act(f"pilot:{seat}", payload)
        self.assertTrue(res.ok, res.summary)
        return res

    def _fractal_sizes(self, state) -> list[int]:
        return sorted(
            card.counters.get("+1/+1", 0)
            for card in state.cards.values()
            if card.is_token and card.zone == "battlefield" and card.printed_name == "Fractal Token"
        )

    def test_p1_28_lattice_library_e2e_across_turns_and_replay(self) -> None:
        rec_ll = self.pinned_db.lookup("Lattice Library", fuzzy=False)
        rec_fs = self.pinned_db.lookup("Fractal Summoning", fuzzy=False)
        rec_div = self.pinned_db.lookup("Divination", fuzzy=False)

        game = self.session(20262801)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            register_generated_programs(
                self.pinned_db,
                engine.semantics,
                (rec_ll, rec_fs, rec_div),
                capability_registry=self.registry,
                capability_profile="commander_review",
                promote_exact_runtime_handlers=True,
                promote_exact_trigger_programs=True,
                promote_exact_effect_programs=True,
                promote_exact_capability_declarations=True,
            )
            ll = self._add_card(engine, rec_ll, ref="LL")
            fs_same = self._add_card(engine, rec_fs, ref="FS-SAME")
            div = self._add_card(engine, rec_div, ref="DIV")
            fs_first = self._add_card(engine, rec_fs, ref="FS-FIRST")
            fs_second = self._add_card(engine, rec_fs, ref="FS-SECOND")

            self.prepare(game, mana={"G": 20, "U": 20})
            self.checkpoint(game)

            # Turn 1: Cast Lattice Library for X=3 -> enters with 3 study counters,
            # ETB creates a 0/0 Fractal Token with 3 +1/+1 counters.
            self._cast_spell(game, ll.ref, x=3)
            while game.state.stack:
                self.assertIsNone(self.resolve(game))
            self.assertEqual("battlefield", ll.zone)
            self.assertEqual(3, ll.counters.get("study", 0))
            self.assertEqual(1, x_cost_spells_cast_this_turn(game.state, "A"))
            self.assertEqual([3], self._fractal_sizes(game.state))

            # Same turn: Lattice Library itself was the 1st {X} spell, so FS-SAME is ordinal 2
            # and must NOT trigger Lattice Library (only FS-SAME's own 2/2 Fractal enters).
            self._cast_spell(game, fs_same.ref, x=2)
            while game.state.stack:
                self.assertIsNone(self.resolve(game))
            self.assertEqual(2, x_cost_spells_cast_this_turn(game.state, "A"))
            self.assertEqual([2, 3], self._fractal_sizes(game.state))

            # Advance to a new turn for seat A with fresh mana.
            game.state.turn_sequence += 1
            engine.state.players["A"].mana_pool.update({"G": 20, "U": 20})
            self.assertEqual(0, x_cost_spells_cast_this_turn(game.state, "A"))

            # Non-{X} spell does NOT trigger Lattice Library and does NOT consume the first-{X} slot.
            self._cast_spell(game, div.ref)
            while game.state.stack:
                self.assertIsNone(self.resolve(game))
            self.assertEqual(0, x_cost_spells_cast_this_turn(game.state, "A"))
            self.assertEqual([2, 3], self._fractal_sizes(game.state))

            # First {X} spell on the new turn (FS-FIRST, X=1) DOES trigger Lattice Library.
            # Bump study counters to 4 before resolution to prove CR 608.2h resolution-time read.
            self._cast_spell(game, fs_first.ref, x=1)
            ll.counters["study"] = 4
            while game.state.stack:
                self.assertIsNone(self.resolve(game))
            self.assertEqual(1, x_cost_spells_cast_this_turn(game.state, "A"))
            self.assertEqual([1, 2, 3, 4], self._fractal_sizes(game.state))

            # Second {X} spell on the same new turn (FS-SECOND, X=5) does NOT trigger Lattice Library.
            self._cast_spell(game, fs_second.ref, x=5)
            while game.state.stack:
                self.assertIsNone(self.resolve(game))
            self.assertEqual(2, x_cost_spells_cast_this_turn(game.state, "A"))
            self.assertEqual([1, 2, 3, 4, 5], self._fractal_sizes(game.state))

            self.checkpoint(game)
            self.assertEqual(
                authoritative_state_hash(engine.state),
                authoritative_state_hash(self.replay(game, load=True).state),
            )
        finally:
            engine.card_db = orig_db

    def test_p1_28_szadek_compile_and_stub_lower_audit(self) -> None:
        record = self.pinned_db.lookup("Szadek, Lord of Secrets", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual(
            CombatDamageCountersMillPlan("sz", "B", 5, 5, 5),
            plan_combat_damage_counters_mill(
                source_ref="sz", damaged_player="B", damage_amount=5, is_combat=True, target_kind="player",
            ),
        )
        # Audit pin: CombatDamageCountersMillHandler.lower() is currently a no-op stub returning ().
        # Once wired to a real ReplacementEffect / aftermath operation, update this check to verify
        # live combat damage prevention + +1/+1 counters + mill.
        handler = CombatDamageCountersMillHandler()
        self.assertEqual((), handler.lower(combat_damage_counters_mill_descriptor(), object()))

    def test_p1_28_four_already_implemented_candidates_compile_and_bind_closed(self) -> None:
        for name in (
            "Duskmantle Guildmage",
            "Nin, the Pain Artist",
            "Runed Arch",
            "Primo, the Unbounded",
        ):
            with self.subTest(card=name):
                record = self.pinned_db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(
                    record, capability_registry=self.registry, capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status, ir.material_residuals)
                program = compile_best_available_card_program(
                    self.pinned_db,
                    record,
                    semantic_registry=SemanticRegistry(),
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                self.assertEqual("capability_closed", program.trust_closure.get("trust_basis"))
                self.assertEqual([], program.trust_closure.get("blockers"))
                bound = bind_card_program_runtime(
                    program, capability_registry=self.registry, profile="commander_review",
                )
                self.assertEqual([], bound.get("blockers"))


if __name__ == "__main__":
    unittest.main()
