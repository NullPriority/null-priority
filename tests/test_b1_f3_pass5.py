"""Focused F3 Pass #5 tests for Spelljack and Soul Partition."""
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
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.counter_spelljack import (
    counter_spelljack_effect,
    counter_spelljack_node_capabilities,
)
from quorune.rules.owner_cast_exile import (
    OWNER_CAPABILITY,
    SoulPartitionPermission,
    soul_partition_opponent_tax,
    soul_partition_play_permission,
)
from quorune.zone_trigger_events import COUNTER_DESTINATION_CAPABILITY
from test_controller_creature_keyword_absence import register_card


PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        str(ROOT / "local" / "test-data" / "ci.sqlite3"),
    )
)
PROFILE = "commander_review"


class F3Pass5CardsTests(InheritedNativeFixture, unittest.TestCase):
    playing = untap_fixture.NextPlayerUntapRestrictionTests.playing

    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = TemporaryDirectory()
        cls.db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "F3 Pass 5 Fixture",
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

    def test_spelljack_compiles_strict_and_rejects_mutations(self) -> None:
        record = self.db.lookup("Spelljack", fuzzy=False)
        compiled = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        self.assertEqual((), compiled.material_residuals)

        binding, semantics = register_card(self.db, self.registry, "Spelljack")
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        self.assertTrue(binding["compatible_ready"], binding["blockers"])

        program, = semantics.programs_for_oracle(record.oracle_id)
        for cap in (
            COUNTER_DESTINATION_CAPABILITY,
            "stack.counter.effect",
            "casting.permission.one_shot_exile_without_mana",
        ):
            reduced = [c for c in program.capability_dependencies if c != cap]
            closure = self.registry.closure(reduced, profile=PROFILE).to_dict() if reduced else None
            tampered = replace(program, capability_dependencies=reduced, capability_closure=closure)
            self.assertFalse(
                bind_semantic_program_runtime(
                    tampered, capability_registry=self.registry, profile=PROFILE,
                )["strict"],
                f"Expected missing {cap} to fail strict binding for Spelljack",
            )

        for old, new in (
            ("Counter target spell.", "Counter target creature spell."),
            ("for as long as it remains exiled.", "until end of turn."),
        ):
            changed = replace(record, oracle_text=record.oracle_text.replace(old, new, 1))
            self.assertNotEqual(
                "exact",
                compile_oracle_card(changed, capability_registry=self.registry, capability_profile=PROFILE).status,
            )

        with self.assertRaises(ValueError):
            counter_spelljack_node_capabilities(
                counter_spelljack_effect(),
                {"zones": ["stack"], "categories": ["spell"], "count": 1},
            )

    def test_spelljack_counters_to_exile_casts_free_and_replays(self) -> None:
        game = self.playing(61607001)
        spelljack = self.add(game.engine, "Spelljack", seat="A", zone="hand", ref="spelljack-a")
        bears = self.add(game.engine, "Grizzly Bears", seat="B", zone="hand", ref="bears-b")
        self.add(game.engine, "Forest", seat="B", ref="forest-b")
        self.add(game.engine, "Plains", seat="B", ref="plains-b")
        for i in range(3):
            self.add(game.engine, "Island", seat="A", ref=f"island-a-{i}")
            self.add(game.engine, "Plains", seat="A", ref=f"plains-a-{i}")

        self.assert_closed(game, spelljack)
        self.assert_closed(game, bears)
        self.prepare(game, mana={}, active="B")
        self.checkpoint(game)

        self.priority(game, "B")
        cast_b = game.act("pilot:B", {"action_id": f"cast:{bears.ref}", "pay": "auto"})
        self.assertTrue(cast_b.ok, cast_b.summary)
        target_stack_ref = game.state.stack[-1].ref

        self.priority(game, "A")
        sj_offer = self.action(game, "A", spelljack)
        cast_sj = game.act(
            "pilot:A",
            {"action_id": sj_offer["id"], "targets": [target_stack_ref], "pay": "auto"},
        )
        self.assertTrue(cast_sj.ok, cast_sj.summary)
        self.pass_stack(game)

        exiled = game.state.cards[bears.object_id]
        self.assertEqual("exile", exiled.zone)
        self.assertFalse(exiled.face_down)
        perm = exiled.annotations["temporary_play_permission"]
        self.assertEqual("A", perm["player"])
        self.assertTrue(perm["without_mana_cost"])
        self.assertTrue(perm["allow_land"])
        self.assertTrue(perm["allow_spell"])
        self.assertEqual("until_used", perm["duration"])
        self.assertEqual(exiled.logical_object_id, perm["linked_play_incarnation"])

        # Advance to A's turn: cast Bears for FREE (without_mana_cost) and verify 0 lands are tapped.
        self.advance_to(game, target_player="A", target_step="main")
        self.priority(game, "A")
        free_offer = self.action(game, "A", exiled)
        self.assertTrue(any(opt["id"] == "without_mana_cost" for opt in free_offer["cost_options"]))
        cast_free = game.act(
            "pilot:A",
            {"action_id": free_offer["id"], "cost_option": "without_mana_cost", "pay": "auto"},
        )
        self.assertTrue(cast_free.ok, cast_free.summary)
        self.pass_stack(game)
        for i in range(3):
            self.assertFalse(game.state.cards[next(oid for oid, c in game.state.cards.items() if c.ref == f"island-a-{i}")].tapped)
            self.assertFalse(game.state.cards[next(oid for oid, c in game.state.cards.items() if c.ref == f"plains-a-{i}")].tapped)

        entered = game.state.cards[bears.object_id]
        self.assertEqual(("battlefield", "A", "B"), (entered.zone, entered.controller, entered.owner))
        self.replay(game, load=True)

    def test_soul_partition_compiles_strict_and_rejects_mutations(self) -> None:
        record = self.db.lookup("Soul Partition", fuzzy=False)
        compiled = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        self.assertEqual((), compiled.material_residuals)

        binding, semantics = register_card(self.db, self.registry, "Soul Partition")
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        self.assertTrue(binding["compatible_ready"], binding["blockers"])

        program, = semantics.programs_for_oracle(record.oracle_id)
        for cap in (OWNER_CAPABILITY, "zone.move.fixed_public_set", "target.revalidate_resolution"):
            reduced = [c for c in program.capability_dependencies if c != cap]
            closure = self.registry.closure(reduced, profile=PROFILE).to_dict() if reduced else None
            tampered = replace(program, capability_dependencies=reduced, capability_closure=closure)
            self.assertFalse(
                bind_semantic_program_runtime(
                    tampered, capability_registry=self.registry, profile=PROFILE,
                )["strict"],
                f"Expected missing {cap} to fail strict binding for Soul Partition",
            )

        for old, new in (
            ("costs {2} more to cast.", "costs {1} more to cast."),
            ("target nonland permanent.", "target permanent."),
            ("its owner may play it.", "its controller may play it."),
        ):
            changed = replace(record, oracle_text=record.oracle_text.replace(old, new, 1))
            self.assertNotEqual(
                "exact",
                compile_oracle_card(changed, capability_registry=self.registry, capability_profile=PROFILE).status,
            )

        valid = SoulPartitionPermission("B", "obj@1", "A").to_dict()
        for bad in (
            {**valid, "schema_version": True},
            {**valid, "extra": 1},
            {**valid, "caster": ""},
        ):
            with self.assertRaises(ValueError):
                SoulPartitionPermission.from_dict(bad)

    def test_soul_partition_taxes_opponent_not_self_and_replays(self) -> None:
        # Case A: A exiles B's Grizzly Bears -> B pays {2} more ({3}{G} total).
        game = self.playing(61607002)
        partition = self.add(game.engine, "Soul Partition", seat="A", zone="hand", ref="sp-opp")
        bears = self.add(game.engine, "Grizzly Bears", seat="B", ref="bears-opp")
        self.add(game.engine, "Forest", seat="B", ref="b-forest")
        for i in range(3):
            self.add(game.engine, "Plains", seat="B", ref=f"b-plains-{i}")
        self.assert_closed(game, partition)
        self.assert_closed(game, bears)
        self.prepare(game, mana={"C": 1, "W": 1}, active="A")
        self.checkpoint(game)

        cast_sp = game.act(
            "pilot:A",
            {"action_id": f"cast:{partition.ref}", "targets": [bears.ref], "pay": "auto"},
        )
        self.assertTrue(cast_sp.ok, cast_sp.summary)
        self.pass_stack(game)

        exiled = game.state.cards[bears.object_id]
        self.assertEqual("exile", exiled.zone)
        self.assertIsNotNone(soul_partition_play_permission(exiled, "B"))
        self.assertIsNone(soul_partition_play_permission(exiled, "A"))
        self.assertEqual(2, soul_partition_opponent_tax(exiled, "B"))

        self.advance_to(game, target_player="B", target_step="main")
        self.priority(game, "B")
        offer = self.action(game, "B", exiled)
        normal, = [opt for opt in offer["cost_options"] if opt["id"] == "normal"]
        self.assertEqual(3, normal["requirements"]["GENERIC"])
        self.assertEqual(1, normal["requirements"]["G"])
        recast = game.act("pilot:B", {"action_id": offer["id"], "pay": "auto"})
        self.assertTrue(recast.ok, recast.summary)
        self.pass_stack(game)
        self.assertEqual(("battlefield", "B"), (game.state.cards[bears.object_id].zone, game.state.cards[bears.object_id].controller))
        self.replay(game, load=True)

        # Case B: A exiles A's own Grizzly Bears -> NO {2} tax ({1}{G} only).
        game2 = self.playing(61607003)
        partition2 = self.add(game2.engine, "Soul Partition", seat="A", zone="hand", ref="sp-self")
        bears2 = self.add(game2.engine, "Grizzly Bears", seat="A", ref="bears-self")
        self.add(game2.engine, "Forest", seat="A", ref="a-forest")
        self.add(game2.engine, "Plains", seat="A", ref="a-plains")
        self.assert_closed(game2, partition2)
        self.assert_closed(game2, bears2)
        self.prepare(game2, mana={"C": 1, "W": 1}, active="A")
        self.checkpoint(game2)

        cast_sp2 = game2.act(
            "pilot:A",
            {"action_id": f"cast:{partition2.ref}", "targets": [bears2.ref], "pay": "auto"},
        )
        self.assertTrue(cast_sp2.ok, cast_sp2.summary)
        self.pass_stack(game2)

        exiled2 = game2.state.cards[bears2.object_id]
        self.assertEqual(0, soul_partition_opponent_tax(exiled2, "A"))
        self.priority(game2, "A")
        offer2 = self.action(game2, "A", exiled2)
        normal2, = [opt for opt in offer2["cost_options"] if opt["id"] == "normal"]
        self.assertEqual(1, normal2["requirements"]["GENERIC"])
        self.assertEqual(1, normal2["requirements"]["G"])
        recast2 = game2.act("pilot:A", {"action_id": offer2["id"], "pay": "auto"})
        self.assertTrue(recast2.ok, recast2.summary)
        self.pass_stack(game2)
        self.assertEqual(("battlefield", "A"), (game2.state.cards[bears2.object_id].zone, game2.state.cards[bears2.object_id].controller))
        self.replay(game2, load=True)


if __name__ == "__main__":
    unittest.main()
