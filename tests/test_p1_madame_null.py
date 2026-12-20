"""Madame Null, Power Broker: optional pay life equal to entrant power for +1/+1 counters."""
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
from quorune.rules.entry_pay_life_counters import (
    EVENT, EVENT_CONDITION, FIELD, child_effect, instruction,
)
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card

REGISTRY_PATH = ROOT / "quorune/rules/capability-registry.json"


class MadameNullP1Tests(InheritedNativeFixture, unittest.TestCase):
    playing = native_turns.NextPlayerUntapRestrictionTests.playing

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "madame-null.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/p1-madame-null-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Madame Null", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def choose_optional(self, game, seat, choice):
        self.until(game, lambda s: s.state.pending_decision is not None and s.state.pending_decision.kind == "semantic.choice")
        decision = game.state.pending_decision
        self.assertEqual([seat], list(decision.actors))
        result = game.act(f"pilot:{seat}", {"action_id": "choose", "choice": choice})
        self.assertTrue(result.ok, result.summary)

    def test_madame_null_complete_original_and_fail_closed_mutations(self):
        admitted, semantics = register_card(self.db, self.registry, "Madame Null, Power Broker")
        self.assertTrue(admitted["strict_capability_ready"], admitted["blockers"])
        record = self.db.lookup("Madame Null, Power Broker", fuzzy=False)
        programs = semantics.programs_for_oracle(record.oracle_id)
        trigger, = (program for program in programs if program.event == EVENT)
        self.assertEqual(EVENT_CONDITION, dict(trigger.event_condition))
        self.assertEqual([instruction()], [dict(trigger.effects[0])])

        for changed in (
            replace(trigger, event="permanent.enter"),
            replace(trigger, event_condition={"field": "controller", "op": "eq", "value": "$source.controller"}),
            replace(trigger, effects=[{"op": "offer_optional_effect", "player": "$controller", "effects": [{**child_effect(), FIELD: True}]}]),
        ):
            self.assertFalse(bind_semantic_program_runtime(
                changed, capability_registry=self.registry, profile="commander_review",
            )["strict"])

        for text in (
            record.oracle_text.replace("its power", "its toughness"),
            record.oracle_text.replace("another creature", "a creature"),
        ):
            self.assertNotEqual(
                "exact",
                compile_oracle_card(
                    replace(record, oracle_text=text),
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                ).status,
            )

        for cap_id in ("life.change.effect", "counter.producer.fixed_effect"):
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

    def test_4p_accept_pays_life_equal_to_power_and_adds_counters_with_replay(self):
        game = self.playing(71002001)
        madame = self.add(game.engine, "Madame Null, Power Broker")
        body = self.add(game.engine, "Fixture Three Body", zone="hand")
        for card in (madame, body):
            self.assert_closed(game, card)
        self.prepare(game, actor="A", active="A", mana={"C": 1, "B": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", body)
        self.choose_optional(game, "A", "apply")
        self.assertIsNone(self.resolve(game))
        self.assertEqual(37, game.state.players["A"].life)
        self.assertEqual(3, game.state.cards[body.object_id].counters.get("+1/+1", 0))
        self.replay(game, load=True)

    def test_4p_decline_leaves_life_and_counters_unchanged(self):
        game = self.playing(71002002)
        madame = self.add(game.engine, "Madame Null, Power Broker")
        body = self.add(game.engine, "Fixture Three Body", zone="hand")
        for card in (madame, body):
            self.assert_closed(game, card)
        self.prepare(game, actor="A", active="A", mana={"C": 1, "B": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", body)
        self.choose_optional(game, "A", "decline")
        self.assertIsNone(self.resolve(game))
        self.assertEqual(40, game.state.players["A"].life)
        self.assertEqual(0, game.state.cards[body.object_id].counters.get("+1/+1", 0))
        self.replay(game, load=True)

    def test_4p_insufficient_life_cannot_pay_and_adds_no_counters(self):
        game = self.playing(71002003)
        madame = self.add(game.engine, "Madame Null, Power Broker")
        body = self.add(game.engine, "Fixture Three Body", zone="hand")
        for card in (madame, body):
            self.assert_closed(game, card)
        self.prepare(game, actor="A", active="A", mana={"C": 1, "B": 1})
        game.state.players["A"].life = 2
        self.checkpoint(game)
        self.cast_for(game, "A", body)
        self.choose_optional(game, "A", "apply")
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, game.state.players["A"].life)
        self.assertEqual(0, game.state.cards[body.object_id].counters.get("+1/+1", 0))
        self.replay(game, load=True)

    def test_4p_opponent_creature_and_self_entry_do_not_trigger(self):
        game = self.playing(71002004)
        madame = self.add(game.engine, "Madame Null, Power Broker", zone="hand")
        opp_body = self.add(game.engine, "Fixture Three Body", seat="B", zone="hand")
        for card in (madame, opp_body):
            self.assert_closed(game, card)
        self.prepare(game, actor="A", active="A", mana={"C": 2, "B": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", madame)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(40, game.state.players["A"].life)
        self.assertEqual(0, game.state.cards[madame.object_id].counters.get("+1/+1", 0))
        self.prepare(game, actor="B", active="B", mana={"C": 1, "B": 1})
        self.checkpoint(game)
        self.cast_for(game, "B", opp_body)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(40, game.state.players["A"].life)
        self.assertEqual(0, game.state.cards[opp_body.object_id].counters.get("+1/+1", 0))
        self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
