"""Lethal Vapors: creature-entry destruction and public self-destroy + turn skip."""
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import generated_programs
from quorune.compiler.scheduled_turn_skip_templates import self_destroy_then_turn_skip_template
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.entry_permanent_results import (
    ENTRY_DESTROY_OPERATION,
    ENTRY_PERMANENT_RESULT_CAPABILITY,
    ENTRY_PERMANENT_RESULT_MECHANIC,
    entry_permanent_result_binding,
    entry_permanent_result_capabilities,
)
from quorune.rules.scheduled_turn_skip_shapes import scheduled_turn_skip_node_capabilities
from quorune.turn_skip_model import TURN_SKIP_CAPABILITY, TURN_SKIP_MECHANIC, TurnBoundary
from scripts.build_test_database import build_fixture_database


class LethalVaporsTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "f5-lethal-vapors.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/f5-lethal-vapors-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "Lethal Vapors witness",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)],
            [commander],
        )

    def position(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Lethal Vapors")
        self.assert_closed(game, source)
        return game, source

    def activate_public(self, game, seat, source):
        actions = game.packet(f"pilot:{seat}", full=True)["decision"]["ctx"]["legal"]["actions"]
        matches = [
            row for row in actions
            if row["id"].startswith(f"activate:{source.ref}:")
        ]
        self.assertEqual(1, len(matches), f"expected one public activation for {seat}, got {matches}")
        result = game.act(f"pilot:{seat}", {"action_id": matches[0]["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        return result

    def pass_until_priority(self, game, seat):
        self.priority(game, seat)

    def assert_capability_required_by_status(self, record, capability):
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        found = False
        for entry in raw["capabilities"]:
            if entry["id"] == capability:
                entry["status"] = "implemented"
                found = True
        self.assertTrue(found, f"missing capability {capability}")
        demoted = CapabilityRegistry(raw)
        demoted.mark_evidence_verified(self.registry.evidence_fingerprint)
        denied = compile_oracle_card(
            record,
            capability_registry=demoted,
            capability_profile="commander_review",
        )
        self.assertNotEqual("exact", denied.status, (record.name, capability))

    def test_compiles_exact_and_requires_each_capability(self):
        record = self.db.lookup("Lethal Vapors", fuzzy=False)
        ir = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        data = ir.to_dict()
        self.assertEqual("exact", data["status"])
        self.assertEqual(0, data["material_residual_count"])

        programs = generated_programs(
            self.db,
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
            trust_level="trusted",
        )
        self.assertEqual(2, len(programs))
        self.assertEqual(["trusted", "trusted"], [p.trust_level for p in programs])

        for capability in (
            "permanent.destroy.effect",
            ENTRY_PERMANENT_RESULT_CAPABILITY,
            TURN_SKIP_CAPABILITY,
            "activation.permission.public_battlefield",
        ):
            with self.subTest(capability=capability):
                self.assert_capability_required_by_status(record, capability)

    def test_negative_compiler_and_capability_guards(self):
        self.assertIsNone(
            self_destroy_then_turn_skip_template(
                "Destroy this artifact. You skip your next turn.",
                type_line="Enchantment",
            )
        )
        self.assertIsNotNone(
            self_destroy_then_turn_skip_template(
                "Destroy this enchantment. You skip your next turn.",
                type_line="Enchantment",
            )
        )
        self.assertIsNone(
            self_destroy_then_turn_skip_template(
                "Destroy this permanent. Target player skips their next turn.",
                type_line="Enchantment",
            )
        )

        self.assertTrue(
            entry_permanent_result_binding(
                "creature.enter",
                {"field": "token", "op": "in", "value": [False, True]},
                ENTRY_DESTROY_OPERATION,
            )
        )
        self.assertFalse(
            entry_permanent_result_binding(
                "creature.enter",
                {"field": "token", "op": "in", "value": [False]},
                ENTRY_DESTROY_OPERATION,
            )
        )
        self.assertFalse(
            entry_permanent_result_binding(
                "creature.enter",
                {"field": "token", "op": "in", "value": [0, 1]},
                ENTRY_DESTROY_OPERATION,
            )
        )
        self.assertFalse(
            entry_permanent_result_binding(
                "permanent.enter",
                {"field": "token", "op": "in", "value": [False, True]},
                ENTRY_DESTROY_OPERATION,
            )
        )
        self.assertEqual(
            (),
            entry_permanent_result_capabilities(
                effects=({"op": "destroy", "card": "$source.zone_object"},),
                target_schema=None,
                mechanic_ids=(ENTRY_PERMANENT_RESULT_MECHANIC,),
            ),
        )

        valid_skip = {
            "op": "schedule_turn_skip",
            "spec": {"boundary": "turn", "scope": "next", "count": 1},
            "player": "$controller",
        }
        self.assertEqual(
            ("permanent.destroy.effect", TURN_SKIP_CAPABILITY),
            scheduled_turn_skip_node_capabilities(
                effects=({"op": "destroy", "card": "$source.zone_object"}, valid_skip),
                target_schema=None,
                mechanic_ids=("destroy", TURN_SKIP_MECHANIC),
            ),
        )
        self.assertEqual(
            (),
            scheduled_turn_skip_node_capabilities(
                effects=({"op": "destroy", "card": "$source"}, valid_skip),
                target_schema=None,
                mechanic_ids=("destroy", TURN_SKIP_MECHANIC),
            ),
        )
        self.assertEqual(
            (),
            scheduled_turn_skip_node_capabilities(
                effects=({"op": "destroy", "card": "$source.zone_object"}, {**valid_skip, "player": "$target.0"}),
                target_schema=None,
                mechanic_ids=("destroy", TURN_SKIP_MECHANIC),
            ),
        )
        self.assertEqual(
            (),
            scheduled_turn_skip_node_capabilities(
                effects=(
                    {"op": "destroy", "card": "$source.zone_object"},
                    valid_skip,
                    {"op": "draw", "player": "$controller", "count": 1},
                ),
                target_schema=None,
                mechanic_ids=("destroy", TURN_SKIP_MECHANIC),
            ),
        )

    def test_destroys_nontoken_and_token_creatures_respects_indestructible(self):
        game, source = self.position(75590101)
        bears = self.add(game.engine, "Grizzly Bears", seat="B", zone="hand")
        myr = self.add(game.engine, "Darksteel Myr", seat="B", zone="hand")
        alarm = self.add(game.engine, "Raise the Alarm", seat="A", zone="hand")
        self.assert_closed(game, alarm)
        self.prepare(game, actor="B", active="B", mana={"C": 4, "G": 1})
        game.state.players["A"].mana_pool.update({"C": 1, "W": 1})

        self.cast_for(game, "B", bears)
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, source))
        self.resolve(game)
        self.assertEqual("graveyard", game.state.cards[bears.object_id].zone)

        self.cast_for(game, "B", myr)
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, source))
        self.resolve(game)
        self.assertEqual("battlefield", game.state.cards[myr.object_id].zone)

        self.cast_for(game, "A", alarm)
        self.resolve_top(game)
        self.assertEqual("trigger.order", game.state.pending_decision.kind)
        items = [item for batch in game.state.pending_trigger_batches for item in batch.items]
        self.assertEqual(2, len(items))
        ordered = game.act("pilot:A", {"action_id": "order", "triggers": [item.ref for item in items]})
        self.assertTrue(ordered.ok, ordered.summary)
        self.assertEqual(2, self.trigger_count(game, source))
        self.resolve(game)
        soldiers = [
            card for card in game.state.cards.values()
            if card.is_token and card.zone == "battlefield" and card.controller == "A"
        ]
        self.assertEqual([], soldiers)
        self.assertEqual("battlefield", game.state.cards[myr.object_id].zone)

    def test_trigger_survives_source_destruction_and_skips_cleanly_if_entrant_left(self):
        game, source = self.position(75590102)
        bears = self.add(game.engine, "Grizzly Bears", seat="B", zone="hand")
        self.prepare(game, actor="B", active="B", mana={"C": 1, "G": 1})
        self.cast_for(game, "B", bears)
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, source))

        # Controller A destroys Lethal Vapors while the trigger is still on the stack.
        self.pass_until_priority(game, "A")
        self.activate_public(game, "A", source)
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual(
            [("A", TurnBoundary.TURN)],
            [(grant.player, grant.spec.boundary) for grant in game.state.scheduled_turn_skips],
        )
        # CR 113.7a: the queued trigger still resolves and destroys Grizzly Bears.
        self.resolve(game)
        self.assertEqual("graveyard", game.state.cards[bears.object_id].zone)

        # Second check: entrant already departed before its trigger resolves.
        game2, source2 = self.position(75590103)
        bears2 = self.add(game2.engine, "Grizzly Bears", seat="B", zone="hand")
        self.prepare(game2, actor="B", active="B", mana={"C": 1, "G": 1})
        self.cast_for(game2, "B", bears2)
        self.resolve_top(game2)
        self.assertEqual(1, self.trigger_count(game2, source2))
        game2.engine.move_card(bears2.object_id, "graveyard", reason="test departure")
        self.resolve(game2)
        self.assertEqual("graveyard", game2.state.cards[bears2.object_id].zone)
        self.assertTrue(
            any(
                event.code == "effect.target.skipped"
                for event in game2.state.events
            )
        )

    def test_opponent_public_activation_destroys_and_skips_activators_next_turn(self):
        game, source = self.position(75590104)
        self.prepare(game, actor="A", active="A", mana={})
        self.checkpoint(game)
        start = game.state.event_sequence

        self.pass_until_priority(game, "B")
        self.activate_public(game, "B", source)
        self.resolve(game)

        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual(
            [("B", TurnBoundary.TURN)],
            [(grant.player, grant.spec.boundary) for grant in game.state.scheduled_turn_skips],
        )
        game = self.replay(game, load=True)
        self.until(game, lambda g: g.state.active_player == "C" and g.state.phase == "precombat_main")
        self.assertFalse(game.state.scheduled_turn_skips)
        b_turns = [
            event for event in game.state.events
            if event.event_id > start and event.code == "turn.begin" and event.active_player == "B"
        ]
        self.assertEqual([], b_turns)
        skips = [
            event for event in game.state.events
            if event.event_id > start and event.code == "turn.skip.applied" and event.actor == "B"
        ]
        self.assertEqual(1, len(skips))
        self.replay(game, load=True)

    def test_double_activation_in_response_still_skips_both_players_turns(self):
        game, source = self.position(75590105)
        self.prepare(game, actor="A", active="A", mana={})
        for seat in "ABCD":
            while len(game.state.players[seat].zones["hand"]) > 5:
                game.engine.move_card(
                    game.state.players[seat].zones["hand"][-1],
                    "graveyard",
                    reason="test hand size",
                )
        self.checkpoint(game)
        start = game.state.event_sequence

        self.pass_until_priority(game, "B")
        self.activate_public(game, "B", source)
        # B retains priority or passes; let's reach A and respond with A's activation.
        self.pass_until_priority(game, "A")
        self.activate_public(game, "A", source)
        before_resolve = authoritative_state_hash(game.state)
        self.assertEqual(2, len(game.state.stack))

        # A's activation resolves first, destroying Lethal Vapors and scheduling A's skip.
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual(
            [("A", TurnBoundary.TURN)],
            [(grant.player, grant.spec.boundary) for grant in game.state.scheduled_turn_skips],
        )

        # B's activation resolves second: source is gone, destroy is skipped, B's skip is STILL scheduled.
        self.resolve_top(game)
        self.assertEqual(
            [("A", TurnBoundary.TURN), ("B", TurnBoundary.TURN)],
            [(grant.player, grant.spec.boundary) for grant in game.state.scheduled_turn_skips],
        )
        self.assertTrue(
            any(
                event.code == "effect.target.skipped" and event.details.get("operation") == "destroy"
                for event in game.state.events
            )
        )

        game = self.replay(game, load=True)
        self.assertNotEqual(before_resolve, authoritative_state_hash(game.state))
        # Advance through C, D, then back to C (both B and A skip their next turn).
        self.until(game, lambda g: g.state.active_player == "C" and g.state.phase == "precombat_main")
        self.until(game, lambda g: g.state.active_player == "D" and g.state.phase == "precombat_main")
        self.until(game, lambda g: g.state.active_player == "C" and g.state.phase == "precombat_main")
        self.assertFalse(game.state.scheduled_turn_skips)
        skipped_players = [
            event.actor for event in game.state.events
            if event.event_id > start and event.code == "turn.skip.applied"
        ]
        self.assertEqual(["B", "A"], skipped_players)
        self.replay(game, load=True)
