"""Focused F3 Pass #9 tests for Synod Sanctum."""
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
from quorune.rules.linked_exile_play import linked_exile_play_dependencies
from test_controller_creature_keyword_absence import register_card


PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        str(ROOT / "local" / "test-data" / "ci.sqlite3"),
    )
)
PROFILE = "commander_review"
SYNOD = "Synod Sanctum"


class F3Pass9CardsTests(InheritedNativeFixture, unittest.TestCase):
    playing = untap_fixture.NextPlayerUntapRestrictionTests.playing

    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = TemporaryDirectory()
        cls.db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "F3 Pass 9 Fixture",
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

    def advance_to(self, game, *, target_player: str, target_step: str) -> None:
        for _ in range(400):
            if game.state.active_player == target_player and game.state.step == target_step:
                return
            decision = game.state.pending_decision
            seat = decision.actors[0]
            if decision.kind == "priority":
                result = game.act(f"pilot:{seat}", {"action_id": "pass"})
            elif decision.kind == "combat.attackers":
                result = game.act(f"pilot:{seat}", {"action_id": "attack", "attacks": {}})
            elif decision.kind == "combat.blockers":
                result = game.act(f"pilot:{seat}", {"action_id": "block", "blocks": {}})
            else:
                raise AssertionError(f"Unexpected decision: {decision.kind}")
            self.assertTrue(result.ok, result.summary)
        raise AssertionError(f"Did not reach {target_player}/{target_step}")

    def test_synod_sanctum_compiles_strict_and_rejects_mutations(self) -> None:
        record = self.db.lookup(SYNOD, fuzzy=False)
        compiled = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        self.assertEqual((), compiled.material_residuals)

        binding, semantics = register_card(self.db, self.registry, SYNOD)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        self.assertTrue(binding["compatible_ready"], binding["blockers"])

        programs = semantics.programs_for_oracle(record.oracle_id)
        ab1 = next(p for p in programs if p.ability_id.endswith("ab1"))
        ab2 = next(p for p in programs if p.ability_id.endswith("ab2"))

        for prog, cap in (
            (ab1, "zone.exile.linked_ability_pair"),
            (ab2, "zone.exile.linked_ability_pair"),
            (ab2, "activation.source_zone_change.fixed"),
        ):
            reduced = [c for c in prog.capability_dependencies if c != cap]
            closure = self.registry.closure(reduced, profile=PROFILE).to_dict() if reduced else None
            tampered = replace(prog, capability_dependencies=reduced, capability_closure=closure)
            self.assertFalse(
                bind_semantic_program_runtime(tampered, capability_registry=self.registry, profile=PROFILE)["strict"],
                f"Expected dropping {cap} on {prog.ability_id} to fail strict binding",
            )

        with self.assertRaises(ValueError):
            linked_exile_play_dependencies(replace(ab2, cost_schema=None))

        changed = replace(record, oracle_text=record.oracle_text.replace("under your control", "under their owners' control"))
        self.assertNotEqual(
            "exact",
            compile_oracle_card(changed, capability_registry=self.registry, capability_profile=PROFILE).status,
        )

    def test_synod_sanctum_exiles_two_permanents_sacrifices_and_returns_both_and_replays(self) -> None:
        game = self.playing(61611001)
        sanctum = self.add(game.engine, SYNOD, seat="A", ref="sanctum-a")
        bears = self.add(game.engine, "Grizzly Bears", seat="A", ref="bears-a")
        ring = self.add(game.engine, "Sol Ring", seat="A", ref="ring-a")
        for i in range(4):
            self.add(game.engine, "Plains", seat="A", ref=f"plains-a-{i}")

        self.assert_closed(game, sanctum)
        self.assert_closed(game, bears)
        self.assert_closed(game, ring)
        self.prepare(game, mana={}, active="A")
        self.checkpoint(game)

        def find_activate(needle: str):
            actions = game.state.pending_decision.to_dict()["payload_by_actor"]["A"]["legal"]["actions"]
            matches = [
                row for row in actions
                if row.get("action") == "activate" and needle in str(row.get("id", ""))
            ]
            self.assertEqual(1, len(matches), (needle, actions))
            return matches[0]

        # Turn 1: Exile Grizzly Bears with Synod Sanctum.
        self.priority(game, "A")
        ab1_offer = find_activate(f"{sanctum.ref}:ab1")
        act1 = game.act("pilot:A", {"action_id": ab1_offer["id"], "targets": [bears.ref], "pay": "auto"})
        self.assertTrue(act1.ok, act1.summary)
        self.pass_stack(game)
        self.assertEqual("exile", game.state.cards[bears.object_id].zone)

        # Next A turn (Sanctum untaps): Exile Sol Ring with Synod Sanctum.
        self.advance_to(game, target_player="B", target_step="end_step")
        self.advance_to(game, target_player="A", target_step="main")
        self.priority(game, "A")
        ab1_offer2 = find_activate(f"{sanctum.ref}:ab1")
        act2 = game.act("pilot:A", {"action_id": ab1_offer2["id"], "targets": [ring.ref], "pay": "auto"})
        self.assertTrue(act2.ok, act2.summary)
        self.pass_stack(game)
        self.assertEqual("exile", game.state.cards[ring.object_id].zone)

        # Activate ab2 ({2}, Sacrifice this artifact) — Sanctum leaves before resolution, yet both return!
        self.priority(game, "A")
        ab2_offer = find_activate(f"{sanctum.ref}:ab2")
        sac = game.act("pilot:A", {"action_id": ab2_offer["id"], "pay": "auto"})
        self.assertTrue(sac.ok, sac.summary)
        self.assertEqual("graveyard", game.state.cards[sanctum.object_id].zone)
        self.pass_stack(game)

        self.assertEqual("battlefield", game.state.cards[bears.object_id].zone)
        self.assertEqual("A", game.state.cards[bears.object_id].controller)
        self.assertEqual("battlefield", game.state.cards[ring.object_id].zone)
        self.assertEqual("A", game.state.cards[ring.object_id].controller)
        self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
