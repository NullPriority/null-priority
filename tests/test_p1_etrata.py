"""Etrata, the Silencer: combat damage exile + hit counter + 3-card loss + owner shuffle."""
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
import test_next_player_untap_restrictions as native_turns
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.event_outcome_shapes import PLAYER_LOSS_CAPABILITY
from quorune.rules.hit_counter_combat_exile import (
    EVENT, FIELD, TARGET_SCHEMA, event_condition, instruction,
)
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card

REGISTRY_PATH = ROOT / "quorune/rules/capability-registry.json"


class EtrataP1Tests(InheritedNativeFixture, unittest.TestCase):
    playing = native_turns.NextPlayerUntapRestrictionTests.playing

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "etrata.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/p1-etrata-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Etrata", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def attack_player(self, game, attacker, defender):
        self.until(game, lambda s: s.state.pending_decision is not None and s.state.pending_decision.kind == "combat.attackers")
        result = game.act("pilot:A", {"action_id": "attack", "attackers": {attacker.ref: defender}})
        self.assertTrue(result.ok, result.summary)

    def test_etrata_complete_original_and_fail_closed_mutations(self):
        admitted, semantics = register_card(self.db, self.registry, "Etrata, the Silencer")
        self.assertTrue(admitted["strict_capability_ready"], admitted["blockers"])
        record = self.db.lookup("Etrata, the Silencer", fuzzy=False)
        programs = semantics.programs_for_oracle(record.oracle_id)
        trigger, = (program for program in programs if program.event == EVENT)
        self.assertEqual(event_condition(), dict(trigger.event_condition))
        self.assertEqual(TARGET_SCHEMA, dict(trigger.target_schema))
        self.assertEqual([instruction()], [dict(trigger.effects[0])])

        for changed in (
            replace(trigger, event="damage.dealt"),
            replace(trigger, target_schema={**TARGET_SCHEMA, "controller_seat": None}),
            replace(trigger, effects=[{**instruction(), FIELD: True}]),
            replace(trigger, effects=[{**instruction(), "schema_version": True}]),
        ):
            self.assertFalse(bind_semantic_program_runtime(
                changed, capability_registry=self.registry, profile="commander_review",
            )["strict"])

        for text in (
            record.oracle_text.replace("three or more", "two or more"),
            record.oracle_text.replace("exiled cards with hit counters", "cards in exile"),
        ):
            self.assertNotEqual(
                "exact",
                compile_oracle_card(
                    replace(record, oracle_text=text),
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                ).status,
            )

        for cap_id in (PLAYER_LOSS_CAPABILITY, "library.shuffle.fixed_controller"):
            with self.subTest(withdrawn=cap_id):
                raw = read_capability_registry_document(REGISTRY_PATH)
                entry = next(row for row in raw["capabilities"] if row["id"] == cap_id)
                entry["status"] = "blocked"
                entry["blockers"] = ["withdrawal check"]
                self.assertNotEqual(
                    "exact",
                    compile_oracle_card(
                        record,
                        capability_registry=CapabilityRegistry(raw),
                        capability_profile="commander_review",
                    ).status,
                )

    def test_4p_third_hit_counter_eliminates_damaged_owner_and_shuffles_etrata(self):
        game = self.playing(71003001)
        etrata = self.add(game.engine, "Etrata, the Silencer", ref="etrata-1")
        etrata.acquired_control_turn_count = -1
        victim = self.add(game.engine, "Fixture Target Bear", seat="B", ref="victim-b")
        other_creature = self.add(game.engine, "Fixture Target Bear", seat="C", ref="other-c")
        for idx in range(2):
            prior = self.add(game.engine, "Fixture Target Bear", seat="B", zone="exile", ref=f"prior-hit-{idx}")
            prior.counters["hit"] = 1
        for card in (etrata, victim, other_creature):
            self.assert_closed(game, card)
        self.prepare(game, actor="A", active="A")
        self.checkpoint(game)
        self.attack_player(game, etrata, "B")
        self.until(game, lambda s: s.state.pending_decision is not None and s.state.pending_decision.kind == "semantic.target")
        before_hash = authoritative_state_hash(game.state)
        bad = game.act("pilot:A", {"action_id": "choose", "targets": [other_creature.ref]})
        self.assertFalse(bad.ok)
        self.assertEqual(before_hash, authoritative_state_hash(game.state))
        self.target(game, "A", [victim.ref])
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.players["B"].in_game)
        self.assertTrue(game.state.players["C"].in_game)
        self.assertEqual("library", game.state.cards[etrata.object_id].zone)
        self.replay(game, load=True)

    def test_4p_below_threshold_exiles_with_hit_counter_and_keeps_owner_alive(self):
        game = self.playing(71003002)
        etrata = self.add(game.engine, "Etrata, the Silencer", ref="etrata-2")
        etrata.acquired_control_turn_count = -1
        victim = self.add(game.engine, "Fixture Target Bear", seat="B", ref="victim-b2")
        # Two hit-counter cards owned by C should NOT count against B!
        for idx in range(2):
            c_hit = self.add(game.engine, "Fixture Target Bear", seat="C", zone="exile", ref=f"c-hit-{idx}")
            c_hit.counters["hit"] = 1
        b_hit = self.add(game.engine, "Fixture Target Bear", seat="B", zone="exile", ref="b-hit-0")
        b_hit.counters["hit"] = 1
        for card in (etrata, victim):
            self.assert_closed(game, card)
        self.prepare(game, actor="A", active="A")
        self.checkpoint(game)
        self.attack_player(game, etrata, "B")
        self.target(game, "A", [victim.ref])
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.players["B"].in_game)
        self.assertEqual("exile", game.state.cards[victim.object_id].zone)
        self.assertEqual(1, game.state.cards[victim.object_id].counters.get("hit", 0))
        self.assertEqual("library", game.state.cards[etrata.object_id].zone)
        self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
