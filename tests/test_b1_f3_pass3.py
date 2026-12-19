"""Focused F3 Pass #3 tests for Battle Screech and Return Upon the Tide."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
import test_next_player_untap_restrictions as untap_fixture
from quorune.carddb import CardDatabase
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.deck import DeckDefinition, DeckEntry
from quorune.flashback import (
    FLASHBACK_CAPABILITY_ID,
    FixedTapFlashbackSpec,
)
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.reanimation_capability_shapes import FIXED_TARGET_REANIMATION_CAPABILITY
from quorune.rules.reanimation_followup import QUALITY_CAPABILITY, ReturnedCreatureSubtypeTokens
from quorune.rules.tap_additional_cost import (
    COLOR_TAP_ADDITIONAL_COST_CAPABILITY,
    MULTI_COLOR_TAP_SCHEMA_VERSION,
    TAP_ADDITIONAL_COST_CAPABILITY,
    FixedTapAdditionalCost,
)
from test_controller_creature_keyword_absence import register_card


PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        str(ROOT / "local" / "test-data" / "ci.sqlite3"),
    )
)
PROFILE = "commander_review"


class F3Pass3CardsTests(InheritedNativeFixture, unittest.TestCase):
    playing = untap_fixture.NextPlayerUntapRestrictionTests.playing

    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = TemporaryDirectory()
        cls.db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "F3 Pass 3 Fixture",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Plains", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.temporary.cleanup()

    def pass_stack(self, game) -> None:
        for _ in range(40):
            if not game.state.stack:
                return
            decision = game.state.pending_decision
            seat = decision.actors[0]
            result = game.act(f"pilot:{seat}", {"action_id": "pass"})
            self.assertTrue(result.ok, result.summary)
        raise AssertionError("Stack did not empty within 40 passes")

    def test_battle_screech_compiles_strict_and_rejects_mutations(self) -> None:
        record = self.db.lookup("Battle Screech", fuzzy=False)
        compiled = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        self.assertEqual((), compiled.material_residuals)

        binding, semantics = register_card(self.db, self.registry, "Battle Screech")
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        self.assertTrue(binding["compatible_ready"], binding["blockers"])

        programs = semantics.programs_for_oracle(record.oracle_id)
        for cap in (
            FLASHBACK_CAPABILITY_ID,
            TAP_ADDITIONAL_COST_CAPABILITY,
            COLOR_TAP_ADDITIONAL_COST_CAPABILITY,
        ):
            program = next(p for p in programs if cap in p.capability_dependencies)
            reduced = [c for c in program.capability_dependencies if c != cap]
            closure = self.registry.closure(reduced, profile=PROFILE).to_dict() if reduced else None
            tampered = replace(program, capability_dependencies=reduced, capability_closure=closure)
            self.assertFalse(
                bind_semantic_program_runtime(
                    tampered, capability_registry=self.registry, profile=PROFILE,
                )["strict"],
                f"Expected missing {cap} to fail strict binding for Battle Screech",
            )

        for old, new in (
            ("Tap three untapped white creatures you control.", "Tap two untapped white creatures you control."),
            ("Tap three untapped white creatures you control.", "Tap three untapped green creatures you control."),
            ("Tap three untapped white creatures you control.", "Tap three untapped creatures you control."),
        ):
            changed = replace(record, oracle_text=record.oracle_text.replace(old, new, 1))
            self.assertNotEqual(
                "exact",
                compile_oracle_card(changed, capability_registry=self.registry, capability_profile=PROFILE).status,
            )

        # Malformed descriptors fail closed.
        line = record.oracle_text.splitlines()[1]
        valid = FixedTapFlashbackSpec("ab2", 1, line).to_dict()
        for bad in (
            {**valid, "schema_version": True},
            {**valid, "extra": 1},
            {**valid, "ability_id": "ab1"},
        ):
            with self.assertRaises(ValueError):
                FixedTapFlashbackSpec.from_dict(bad)
        with self.assertRaises(ValueError):
            FixedTapAdditionalCost(
                count=0,
                permanent_types=("creature",),
                schema_version=MULTI_COLOR_TAP_SCHEMA_VERSION,
                colors_all=("W",),
            )

    def test_battle_screech_flashback_taps_three_white_creatures_and_exiles_and_replays(self) -> None:
        game = self.playing(61605001)
        screech = self.add(game.engine, "Battle Screech", seat="A", zone="graveyard", ref="screech-a")
        w1 = self.add(game.engine, "Isamaru, Hound of Konda", seat="A", ref="w1")
        w2 = self.add(game.engine, "Savannah Lions", seat="A", ref="w2")
        w3 = self.add(game.engine, "Elite Vanguard", seat="A", ref="w3")
        green = self.add(game.engine, "Grizzly Bears", seat="A", ref="g1")

        self.assert_closed(game, screech)
        self.assert_closed(game, w1)
        self.assert_closed(game, w2)
        self.assert_closed(game, w3)
        self.assert_closed(game, green)
        self.prepare(game, mana={}, active="A")
        self.checkpoint(game)

        self.priority(game, "A")
        offer = self.action(game, "A", screech)
        # Non-white Grizzly Bears must not be legal for the white-creature tap cost.
        flashback_option, = [opt for opt in offer["cost_options"] if opt["id"] == "flashback"]
        legal_refs = flashback_option["choice_schema"]["tap_cost_cards"]["legal_refs"]
        self.assertEqual({w1.ref, w2.ref, w3.ref}, set(legal_refs))
        self.assertNotIn(green.ref, legal_refs)

        rejected = game.act(
            "pilot:A",
            {
                "action_id": offer["id"],
                "cost_option": "flashback",
                "tap_cost_cards": [w1.ref, w2.ref, green.ref],
                "pay": "auto",
            },
        )
        self.assertFalse(rejected.ok, rejected.summary)

        cast = game.act(
            "pilot:A",
            {
                "action_id": offer["id"],
                "cost_option": "flashback",
                "tap_cost_cards": [w1.ref, w2.ref, w3.ref],
                "pay": "auto",
            },
        )
        self.assertTrue(cast.ok, cast.summary)
        self.pass_stack(game)

        for ref in (w1.ref, w2.ref, w3.ref):
            self.assertTrue(game.state.cards[next(oid for oid, c in game.state.cards.items() if c.ref == ref)].tapped)
        self.assertFalse(game.state.cards[green.object_id].tapped)
        # Flashback exiles Battle Screech instead of returning it to graveyard.
        self.assertEqual("exile", game.state.cards[screech.object_id].zone)
        birds = [
            game.state.cards[oid]
            for oid in game.state.players["A"].zones["battlefield"]
            if game.state.cards[oid].is_token and game.engine.display_name(oid) == "Bird Token"
        ]
        self.assertEqual(2, len(birds))
        self.replay(game, load=True)

    def test_return_upon_the_tide_compiles_strict_and_rejects_mutations(self) -> None:
        record = self.db.lookup("Return Upon the Tide", fuzzy=False)
        compiled = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        self.assertEqual((), compiled.material_residuals)

        binding, semantics = register_card(self.db, self.registry, "Return Upon the Tide")
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        self.assertTrue(binding["compatible_ready"], binding["blockers"])

        programs = semantics.programs_for_oracle(record.oracle_id)
        for cap in (
            FIXED_TARGET_REANIMATION_CAPABILITY,
            QUALITY_CAPABILITY,
            "token.creation.fixed_definition",
        ):
            program = next(p for p in programs if cap in p.capability_dependencies)
            reduced = [c for c in program.capability_dependencies if c != cap]
            closure = self.registry.closure(reduced, profile=PROFILE).to_dict() if reduced else None
            tampered = replace(program, capability_dependencies=reduced, capability_closure=closure)
            self.assertFalse(
                bind_semantic_program_runtime(
                    tampered, capability_registry=self.registry, profile=PROFILE,
                )["strict"],
                f"Expected missing {cap} to fail strict binding for Return Upon the Tide",
            )

        for old, new in (
            ("If it's an Elf", "If it's a Goblin"),
            ("create two 1/1 green Elf Warrior creature tokens.", "create three 1/1 green Elf Warrior creature tokens."),
            ("from your graveyard", "from an opponent's graveyard"),
        ):
            changed = replace(record, oracle_text=record.oracle_text.replace(old, new, 1))
            self.assertNotEqual(
                "exact",
                compile_oracle_card(changed, capability_registry=self.registry, capability_profile=PROFILE).status,
            )

        valid = ReturnedCreatureSubtypeTokens("elf").to_dict()
        for bad in (
            {**valid, "count": 3},
            {**valid, "subtype": "goblin"},
            {**valid, "count": True},
        ):
            with self.assertRaises(ValueError):
                ReturnedCreatureSubtypeTokens.from_dict(bad)

    def test_return_upon_the_tide_elf_vs_non_elf_and_replay(self) -> None:
        # Case A: Elf returns and creates two 1/1 green Elf Warrior tokens.
        game = self.playing(61605002)
        spell = self.add(game.engine, "Return Upon the Tide", seat="A", zone="hand", ref="tide-elf")
        elf = self.add(game.engine, "Llanowar Elves", seat="A", zone="graveyard", ref="gy-elf")
        self.assert_closed(game, spell)
        self.assert_closed(game, elf)
        self.prepare(game, mana={"C": 4, "B": 1}, active="A")
        self.checkpoint(game)

        cast = game.act("pilot:A", {"action_id": f"cast:{spell.ref}", "targets": [elf.ref], "pay": "auto"})
        self.assertTrue(cast.ok, cast.summary)
        self.pass_stack(game)
        self.assertEqual("battlefield", game.state.cards[elf.object_id].zone)
        tokens = [
            game.state.cards[oid]
            for oid in game.state.players["A"].zones["battlefield"]
            if game.state.cards[oid].is_token and game.engine.display_name(oid) == "Elf Warrior Token"
        ]
        self.assertEqual(2, len(tokens))
        self.replay(game, load=True)

        # Case B: Non-Elf returns with zero tokens created.
        game2 = self.playing(61605003)
        spell2 = self.add(game2.engine, "Return Upon the Tide", seat="A", zone="hand", ref="tide-bear")
        bear = self.add(game2.engine, "Grizzly Bears", seat="A", zone="graveyard", ref="gy-bear")
        self.assert_closed(game2, spell2)
        self.assert_closed(game2, bear)
        self.prepare(game2, mana={"C": 4, "B": 1}, active="A")
        self.checkpoint(game2)

        cast2 = game2.act("pilot:A", {"action_id": f"cast:{spell2.ref}", "targets": [bear.ref], "pay": "auto"})
        self.assertTrue(cast2.ok, cast2.summary)
        self.pass_stack(game2)
        self.assertEqual("battlefield", game2.state.cards[bear.object_id].zone)
        tokens2 = [
            game2.state.cards[oid]
            for oid in game2.state.players["A"].zones["battlefield"]
            if game2.state.cards[oid].is_token
        ]
        self.assertEqual(0, len(tokens2))
        self.replay(game2, load=True)


if __name__ == "__main__":
    unittest.main()
