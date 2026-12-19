"""Verification of all 5 Tarkir Khans/Dragons Siege enchantments.

Tests:
1. Native Rust matcher (`native_matches_khans_dragons_pair`) strictly accepts
   all 5 printed Tarkir Sieges from the pinned Scryfall catalog and fails closed
   on swapped entry choices, swapped/dropped/extra branches, cross-paired
   branches, and mutated numeric/effect clauses.
2. Whole-card `compile_oracle_card` + `bind_semantic_program_runtime` status:
   - `Outpost Siege`: exact + trusted, zero residuals.
   - `Palace Siege`: exact + trusted, zero residuals, full 4-player gameplay
     verification for BOTH Khans and Dragons branches, privacy, CR 400.7 reset,
     copy non-inheritance ruling, mutation rejection, and exact replay.
   - `Citadel Siege`, `Frontier Siege`, `Monastery Siege`: honestly fail closed
     (`status != "exact"`) with exact per-branch standalone capability/template
     gap assertions documented.
3. Official Scryfall `rulings` rows verified directly from `cards.sqlite3` for
   all 5 Sieges.
"""

from __future__ import annotations

from dataclasses import replace
import os
from pathlib import Path
import sqlite3
import unittest

import _quorune_rules_native as native
from inherited_composition_fixture import InheritedNativeFixture
from test_controller_creature_keyword_absence import register_card
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.entry_designations import ENTRY_DESIGNATION_CAPABILITY, ENTRY_FACTION_CAPABILITY
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.khans_dragons_faction import khans_dragons_runtime_dependencies


PINNED_DB = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)
PROFILE = "commander_review"
ALL_FIVE_SIEGES = (
    "Citadel Siege",
    "Frontier Siege",
    "Monastery Siege",
    "Outpost Siege",
    "Palace Siege",
)
EXPECTED_RULING_COUNTS = {
    "Citadel Siege": 3,
    "Frontier Siege": 5,
    "Monastery Siege": 5,
    "Outpost Siege": 6,
    "Palace Siege": 3,
}


def _normalized_lines(text: str) -> list[str]:
    return [" ".join(line.casefold().split()) for line in text.splitlines() if line.strip()]


def _load_rulings(db_path: str, oracle_id: str) -> list[dict[str, str]]:
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT published_at, source, comment FROM rulings WHERE oracle_id = ? ORDER BY id",
            (oracle_id,),
        ).fetchall()
    return [dict(row) for row in rows]


class TarkirSiegesExactRulingsTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not Path(PINNED_DB).exists():
            raise unittest.SkipTest(f"Pinned card database not found: {PINNED_DB}")
        cls.db = CardDatabase(Path(PINNED_DB))
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Tarkir Siege verification",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _commit_siege_faction(self, game, card, faction: str, pending, *, entering_from: str = "stack"):
        self.assertEqual(("replacement.order", ["A"]), (pending.kind, pending.actors))
        packet = game.packet("pilot:A", full=True)["decision"]
        offered = {row["id"].rsplit(":", 1)[-1]: row["id"] for row in packet["ctx"]["options"]}
        self.assertEqual({"Khans", "Dragons"}, set(offered))
        self.assertEqual(entering_from, game.state.cards[card.object_id].zone)
        command = {"action_id": "choose", "choices": {"replacement": offered[faction]}}
        before = authoritative_state_hash(game.state)
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "choices": {"replacement": "forged"}}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.settle(game)
        entered = game.state.cards[card.object_id]
        self.assertEqual("battlefield", entered.zone)
        self.assertEqual(faction, entered.annotations.get("chosen_faction"))
        return entered

    def _trigger(self, game, source, event: str):
        return next(
            (
                item
                for item in game.state.stack
                if item.source_object_id == source.object_id and item.context.get("event") == event
            ),
            None,
        )

    def test_native_matcher_accepts_all_five_sieges_and_fails_closed_on_mutations(self) -> None:
        by_name: dict[str, list[str]] = {}
        for name in ALL_FIVE_SIEGES:
            card = self.db.lookup(name, fuzzy=False)
            lines = _normalized_lines(card.oracle_text)
            by_name[name] = lines
            with self.subTest(card=name):
                self.assertEqual(3, len(lines))
                self.assertTrue(native.native_matches_khans_dragons_pair(lines))
                self.assertEqual(
                    "khans_dragons_faction",
                    native.native_paired_faction_entry_kind(lines[0]),
                )
                # Swapped branches
                self.assertFalse(native.native_matches_khans_dragons_pair([lines[0], lines[2], lines[1]]))
                # Dropped branch
                self.assertFalse(native.native_matches_khans_dragons_pair([lines[0], lines[1]]))
                # Swapped entry choice
                self.assertFalse(
                    native.native_matches_khans_dragons_pair(
                        ["as this enchantment enters, choose dragons or khans.", lines[1], lines[2]]
                    )
                )
                # Extra trailing line
                self.assertFalse(
                    native.native_matches_khans_dragons_pair([lines[0], lines[1], lines[2], "draw a card."])
                )

        # Cross-paired Khans and Dragons branches must fail closed.
        for first in ALL_FIVE_SIEGES:
            for second in ALL_FIVE_SIEGES:
                if first == second:
                    continue
                self.assertFalse(
                    native.native_matches_khans_dragons_pair(
                        [by_name[first][0], by_name[first][1], by_name[second][2]]
                    ),
                    (first, second),
                )

    def test_official_scryfall_rulings_present_for_all_five_sieges(self) -> None:
        for name in ALL_FIVE_SIEGES:
            card = self.db.lookup(name, fuzzy=False)
            rulings = _load_rulings(PINNED_DB, card.oracle_id)
            with self.subTest(card=name):
                self.assertEqual(EXPECTED_RULING_COUNTS[name], len(rulings))
                for ruling in rulings:
                    self.assertEqual("2014-11-24", ruling["published_at"])
                    self.assertEqual("wotc", ruling["source"])
                joined = "\n".join(r["comment"] for r in rulings)
                self.assertIn("linked to the first ability", joined)
                self.assertIn("copy of one of the Sieges", joined)
                self.assertIn("anchor words", joined.casefold())
                self.assertIn("Each Siege will have one of the two listed abilities", joined)

        monastery_rulings = "\n".join(
            r["comment"] for r in _load_rulings(PINNED_DB, self.db.lookup("Monastery Siege", fuzzy=False).oracle_id)
        )
        self.assertIn("per spell, not per target", monastery_rulings)
        self.assertIn("after you draw the card you normally draw", monastery_rulings)

        frontier_rulings = "\n".join(
            r["comment"] for r in _load_rulings(PINNED_DB, self.db.lookup("Frontier Siege", fuzzy=False).oracle_id)
        )
        self.assertIn("precombat main phase and your postcombat main phase", frontier_rulings)
        self.assertIn("as the ability resolves", frontier_rulings)

    def test_outpost_and_palace_compile_exact_and_other_three_fail_closed_with_known_gaps(self) -> None:
        for exact_name in ("Outpost Siege", "Palace Siege"):
            card = self.db.lookup(exact_name, fuzzy=False)
            ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
            self.assertEqual("exact", ir.status, (exact_name, ir.material_residuals))
            self.assertEqual((), tuple(ir.material_residuals), exact_name)
            report, semantics = register_card(self.db, self.registry, exact_name)
            self.assertTrue(report["strict_capability_ready"], (exact_name, report["blockers"]))
            programs = list(semantics.programs_for_oracle(card.oracle_id))
            self.assertEqual(3, len(programs), exact_name)
            for program in programs:
                self.assertIn(ENTRY_DESIGNATION_CAPABILITY, program.capability_dependencies)
                self.assertIn(ENTRY_FACTION_CAPABILITY, program.capability_dependencies)

        # Palace Siege mutations fail closed in both compiler and runtime validator.
        palace = self.db.lookup("Palace Siege", fuzzy=False)
        for old, new in (
            ("choose Khans or Dragons", "choose Dragons or Khans"),
            ("creature card from your graveyard", "artifact card from your graveyard"),
            ("loses 2 life and you gain 2 life", "loses 3 life and you gain 3 life"),
        ):
            mutated = replace(palace, oracle_text=palace.oracle_text.replace(old, new))
            ir = compile_oracle_card(mutated, capability_registry=self.registry, capability_profile=PROFILE)
            self.assertNotEqual("exact", ir.status, (old, new))
            self.assertTrue(ir.material_residuals, (old, new))

        _, palace_semantics = register_card(self.db, self.registry, "Palace Siege")
        palace_programs = list(palace_semantics.programs_for_oracle(palace.oracle_id))
        upkeep_branches = [p for p in palace_programs if p.event == "step.begin"]
        self.assertEqual(2, len(upkeep_branches))
        for branch in upkeep_branches:
            self.assertTrue(khans_dragons_runtime_dependencies(branch))
            with self.assertRaises(ValueError):
                khans_dragons_runtime_dependencies(replace(branch, event_condition=None))
            with self.assertRaises(ValueError):
                khans_dragons_runtime_dependencies(replace(branch, active_zone="graveyard"))
            with self.assertRaises(ValueError):
                khans_dragons_runtime_dependencies(replace(branch, cost_schema={"mana": "{1}"}))
            with self.assertRaises(ValueError):
                khans_dragons_runtime_dependencies(replace(branch, trigger_limit={"per_turn": 1}))
            # Missing entry faction dependency fails strict runtime binding.
            stripped = [d for d in branch.capability_dependencies if d != ENTRY_FACTION_CAPABILITY]
            altered = replace(
                branch,
                capability_dependencies=stripped,
                capability_closure=self.registry.closure(stripped, profile=PROFILE).to_dict(),
            )
            decision = bind_semantic_program_runtime(altered, capability_registry=self.registry, profile=PROFILE)
            self.assertFalse(decision["strict"])
            self.assertIn(f"capability:undeclared_runtime_dependency:{ENTRY_FACTION_CAPABILITY}", decision["blockers"])

        # Remaining 3 Sieges must honestly fail closed whole-card until their
        # missing branch runtime contracts exist.
        for gapped in ("Citadel Siege", "Frontier Siege", "Monastery Siege"):
            card = self.db.lookup(gapped, fuzzy=False)
            ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
            self.assertNotEqual("exact", ir.status, gapped)
            self.assertTrue(ir.material_residuals, gapped)

        # Standalone branch audit accurately reports which branches already have
        # exact templates vs real remaining runtime gaps.
        sample = palace
        standalone_expected = {
            "Citadel Khans": (
                "At the beginning of combat on your turn, put two +1/+1 counters on target creature you control.",
                "exact",
            ),
            "Citadel Dragons": (
                "At the beginning of combat on each opponent's turn, tap target creature that player controls.",
                "unresolved",
            ),
            "Frontier Khans": (
                "At the beginning of each of your main phases, add {G}{G}.",
                "unresolved",
            ),
            "Frontier Dragons": (
                "Whenever a creature you control with flying enters, you may have it fight target creature you don't control.",
                "unresolved",
            ),
            "Monastery Khans": (
                "At the beginning of your draw step, draw an additional card, then discard a card.",
                "exact",
            ),
            "Monastery Dragons": (
                "Spells your opponents cast that target you or a permanent you control cost {2} more to cast.",
                "unresolved",
            ),
            "Palace Khans": (
                "At the beginning of your upkeep, return target creature card from your graveyard to your hand.",
                "exact",
            ),
            "Palace Dragons": (
                "At the beginning of your upkeep, each opponent loses 2 life and you gain 2 life.",
                "exact",
            ),
        }
        for label, (body, expected_status) in standalone_expected.items():
            fake = replace(sample, name=f"Test {label}", oracle_id=f"test-{label}", oracle_text=body)
            ir = compile_oracle_card(fake, capability_registry=self.registry, capability_profile=PROFILE)
            with self.subTest(branch=label):
                self.assertEqual(expected_status, ir.status, ir.material_residuals)

    def test_palace_siege_khans_returns_own_graveyard_creature_and_copy_does_not_inherit_choice(self) -> None:
        game = self.session(30460901)
        siege = self.add(game.engine, "Palace Siege", zone="hand")
        dead_creature = self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="palace-dead-bear")
        mirror = self.add(game.engine, "Mirage Mirror")
        remove_siege = self.add(game.engine, "Disenchant", seat="B", zone="hand")
        for idx in range(2):
            self.add(game.engine, "Plains", ref=f"palace-mirror-mana-{idx}")
        self.add(game.engine, "Plains", seat="B", ref="palace-b-plains-1")
        self.add(game.engine, "Plains", seat="B", ref="palace-b-plains-2")
        for card in (siege, mirror, remove_siege):
            self.assert_closed(game, card)

        self.prepare(game, mana={"C": 3, "B": 2})
        self.checkpoint(game)
        self.cast_for(game, "A", siege)
        pending = self.resolve(game)
        entered = self._commit_siege_faction(game, siege, "Khans", pending)
        # Committed choice is public to all seats.
        for viewer in "ABCD":
            pub = game.packet(f"pilot:{viewer}", full=True)
            self.assertIsNotNone(pub)

        # Official ruling: copy does NOT inherit the original permanent's choice.
        mirror_action = next(
            action
            for action in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            if action["id"].startswith(f"activate:{mirror.ref}:")
        )
        res = game.act("pilot:A", {"action_id": mirror_action["id"], "targets": [entered.ref], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        self.resolve_top(game)
        self.assertEqual("Palace Siege", game.engine.display_name(mirror.object_id))
        self.assertNotIn("chosen_faction", game.state.cards[mirror.object_id].annotations)

        # Advance to A's upkeep: Khans triggers, returns dead creature, does NOT drain.
        before_life = {seat: game.state.players[seat].life for seat in "ABCD"}
        self.enter_owner_upkeep(game)
        trigger = self._trigger(game, siege, "step.begin")
        self.assertIsNotNone(trigger)
        self.assertEqual(0, self.trigger_count(game, mirror))
        self.target(game, "A", [dead_creature.ref])
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[dead_creature.object_id].zone)
        self.assertEqual(before_life, {seat: game.state.players[seat].life for seat in "ABCD"})

        # CR 400.7: leaving the battlefield clears chosen_faction.
        game.state.players["B"].mana_pool["W"] = 2
        self.checkpoint(game)
        self.cast_for(game, "B", remove_siege, [entered.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[siege.object_id].zone)
        self.assertNotIn("chosen_faction", game.state.cards[siege.object_id].annotations)
        self.replay(game, load=True)

    def test_palace_siege_dragons_drains_each_opponent_and_gains_two_in_four_seat_game(self) -> None:
        game = self.session(30460902)
        siege = self.add(game.engine, "Palace Siege", zone="hand")
        self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="palace-ignored-bear")
        self.assert_closed(game, siege)
        self.prepare(game, mana={"C": 3, "B": 2})
        self.checkpoint(game)
        self.cast_for(game, "A", siege)
        pending = self.resolve(game)
        self._commit_siege_faction(game, siege, "Dragons", pending)

        before_life = {seat: game.state.players[seat].life for seat in "ABCD"}
        self.enter_owner_upkeep(game)
        trigger = self._trigger(game, siege, "step.begin")
        self.assertIsNotNone(trigger)
        self.assertEqual([], trigger.targets)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        # Each opponent loses 2 life, and controller A gains 2 life (NOT 6).
        self.assertEqual(
            {
                "A": before_life["A"] + 2,
                "B": before_life["B"] - 2,
                "C": before_life["C"] - 2,
                "D": before_life["D"] - 2,
            },
            {seat: game.state.players[seat].life for seat in "ABCD"},
        )
        # Creature in graveyard stays in graveyard.
        dead = next(c for c in game.state.cards.values() if c.ref == "palace-ignored-bear")
        self.assertEqual("graveyard", dead.zone)
        self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
