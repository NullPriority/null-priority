"""Focused F3 Pass #7 tests for Unbury and Yawgmoth's Vile Offering."""
from __future__ import annotations

from dataclasses import replace
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
import test_next_player_untap_restrictions as untap_fixture
from quorune.carddb import CardDatabase
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.shared_creature_type_model import SHARED_CREATURE_TYPE_QUERY_CAPABILITY
from quorune.targets import TargetGroup
from test_controller_creature_keyword_absence import register_card


PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        str(ROOT / "local" / "test-data" / "ci.sqlite3"),
    )
)
PROFILE = "commander_review"
YVO_NAME = "Yawgmoth's Vile Offering"


class F3Pass7CardsTests(InheritedNativeFixture, unittest.TestCase):
    playing = untap_fixture.NextPlayerUntapRestrictionTests.playing

    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = TemporaryDirectory()
        cls.db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "F3 Pass 7 Fixture",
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
            if decision is None or decision.kind != "priority":
                return
            seat = decision.actors[0]
            result = game.act(f"pilot:{seat}", {"action_id": "pass"})
            self.assertTrue(result.ok, result.summary)
        raise AssertionError("Stack did not empty within 40 passes")

    def test_unbury_compiles_strict_and_rejects_invalid_shapes(self) -> None:
        record = self.db.lookup("Unbury", fuzzy=False)
        compiled = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        self.assertEqual((), compiled.material_residuals)

        binding, semantics = register_card(self.db, self.registry, "Unbury")
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        self.assertTrue(binding["compatible_ready"], binding["blockers"])

        program, = semantics.programs_for_oracle(record.oracle_id)
        reduced = [c for c in program.capability_dependencies if c != SHARED_CREATURE_TYPE_QUERY_CAPABILITY]
        closure = self.registry.closure(reduced, profile=PROFILE).to_dict() if reduced else None
        tampered = replace(program, capability_dependencies=reduced, capability_closure=closure)
        self.assertFalse(
            bind_semantic_program_runtime(tampered, capability_registry=self.registry, profile=PROFILE)["strict"],
        )

        # TargetGroup validation rejects invalid shared_creature_type domains.
        with self.assertRaises(ValueError):
            TargetGroup.from_mapping({
                "zones": ["graveyard"], "categories": ["card"], "owner_relation": "you",
                "types_any": ["creature"], "count": 1, "shared_creature_type": True,
            })
        with self.assertRaises(ValueError):
            TargetGroup.from_mapping({
                "zones": ["graveyard"], "categories": ["card"], "owner_relation": "any",
                "types_any": ["creature"], "count": 2, "shared_creature_type": True,
            })

    def test_unbury_mode_two_requires_shared_creature_type_and_replays(self) -> None:
        game = self.playing(61609001)
        unbury = self.add(game.engine, "Unbury", seat="A", zone="hand", ref="unbury-a")
        bear1 = self.add(game.engine, "Grizzly Bears", seat="A", zone="graveyard", ref="bear-1")
        bear2 = self.add(game.engine, "Runeclaw Bear", seat="A", zone="graveyard", ref="bear-2")
        hound = self.add(game.engine, "Isamaru, Hound of Konda", seat="A", zone="graveyard", ref="dog-1")
        self.add(game.engine, "Swamp", seat="A", ref="swamp-a-0")
        self.add(game.engine, "Plains", seat="A", ref="plains-a-0")

        self.assert_closed(game, unbury)
        self.assert_closed(game, bear1)
        self.assert_closed(game, bear2)
        self.assert_closed(game, hound)
        self.prepare(game, mana={}, active="A")
        self.checkpoint(game)
        self.priority(game, "A")

        offer = self.action(game, "A", unbury)
        # Mode 2 rejects non-matching creature types (Bear + Dog).
        bad = game.act(
            "pilot:A",
            {"action_id": offer["id"], "modes": ["mode_2"], "targets": [bear1.ref, hound.ref], "pay": "auto"},
        )
        self.assertFalse(bad.ok)

        # Mode 2 accepts matching creature types (Bear + Bear), returns both, and replays.
        good = game.act(
            "pilot:A",
            {"action_id": offer["id"], "modes": ["mode_2"], "targets": [bear1.ref, bear2.ref], "pay": "auto"},
        )
        self.assertTrue(good.ok, good.summary)
        self.pass_stack(game)
        self.assertEqual("hand", game.state.cards[bear1.object_id].zone)
        self.assertEqual("hand", game.state.cards[bear2.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[hound.object_id].zone)
        self.replay(game, load=True)

    def test_yawgmoths_vile_offering_compiles_strict_and_rejects_mutations(self) -> None:
        record = self.db.lookup(YVO_NAME, fuzzy=False)
        compiled = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        self.assertEqual((), compiled.material_residuals)

        binding, semantics = register_card(self.db, self.registry, YVO_NAME)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        self.assertTrue(binding["compatible_ready"], binding["blockers"])

        program, = semantics.programs_for_oracle(record.oracle_id)
        for cap in ("zone.exile.resolving_spell", "permanent.destroy.effect", "zone.reanimate.fixed_target"):
            reduced = [c for c in program.capability_dependencies if c != cap]
            closure = self.registry.closure(reduced, profile=PROFILE).to_dict() if reduced else None
            tampered = replace(program, capability_dependencies=reduced, capability_closure=closure)
            self.assertFalse(
                bind_semantic_program_runtime(tampered, capability_registry=self.registry, profile=PROFILE)["strict"],
                f"Expected dropping {cap} to fail strict binding",
            )

        # Non-legendary sorcery with identical text does not match.
        non_legendary = replace(record, type_line="Sorcery")
        self.assertNotEqual(
            "exact",
            compile_oracle_card(non_legendary, capability_registry=self.registry, capability_profile=PROFILE).status,
        )

    def test_yawgmoths_vile_offering_both_targets_and_optional_empty_reanimate(self) -> None:
        game = self.playing(61609002)
        yvo = self.add(game.engine, YVO_NAME, seat="A", zone="hand", ref="yvo-a")
        self.add(game.engine, "Isamaru, Hound of Konda", seat="A", ref="isamaru-a")
        bears = self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard", ref="bears-gy-b")
        mystic = self.add(game.engine, "Elvish Mystic", seat="B", ref="mystic-b")
        self.add(game.engine, "Swamp", seat="A", ref="swamp-a-0")
        for i in range(4):
            self.add(game.engine, "Plains", seat="A", ref=f"plains-a-{i}")

        self.assert_closed(game, yvo)
        self.assert_closed(game, bears)
        self.assert_closed(game, mystic)
        self.prepare(game, mana={}, active="A")
        self.checkpoint(game)
        self.priority(game, "A")

        offer = self.action(game, "A", yvo)
        cast = game.act(
            "pilot:A",
            {
                "action_id": offer["id"],
                "targets": {"clause_0": [bears.ref], "clause_1": [mystic.ref]},
                "pay": "auto",
            },
        )
        self.assertTrue(cast.ok, cast.summary)
        self.pass_stack(game)
        self.assertEqual("battlefield", bears.zone)
        self.assertEqual("A", bears.controller)
        self.assertEqual("graveyard", mystic.zone)
        self.assertEqual("exile", yvo.zone)
        self.replay(game, load=True)

        # Second game: 0 reanimate targets chosen still destroys and self-exiles cleanly.
        game2 = self.playing(61609003)
        yvo2 = self.add(game2.engine, YVO_NAME, seat="A", zone="hand", ref="yvo-a-2")
        self.add(game2.engine, "Isamaru, Hound of Konda", seat="A", ref="isamaru-a-2")
        mystic2 = self.add(game2.engine, "Elvish Mystic", seat="B", ref="mystic-b-2")
        self.add(game2.engine, "Swamp", seat="A", ref="swamp-a2-0")
        for i in range(4):
            self.add(game2.engine, "Plains", seat="A", ref=f"plains-a2-{i}")

        self.assert_closed(game2, yvo2)
        self.assert_closed(game2, mystic2)
        self.prepare(game2, mana={}, active="A")
        self.checkpoint(game2)
        self.priority(game2, "A")

        offer2 = self.action(game2, "A", yvo2)
        cast2 = game2.act(
            "pilot:A",
            {
                "action_id": offer2["id"],
                "targets": {"clause_0": [], "clause_1": [mystic2.ref]},
                "pay": "auto",
            },
        )
        self.assertTrue(cast2.ok, cast2.summary)
        self.pass_stack(game2)
        self.assertEqual("graveyard", mystic2.zone)
        self.assertEqual("exile", yvo2.zone)
        self.replay(game2, load=True)


if __name__ == "__main__":
    unittest.main()
