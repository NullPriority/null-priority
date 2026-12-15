"""A committed controller discard group makes the matching batch of tapped Zombies."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.discard_effect_origin import DISCARD_BATCH_EVENT
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.discarded_card_exile import (
    DISCARD_BATCH_TOKEN_CAPABILITY, discard_batch_token_effect, discarded_card_exile_runtime_dependencies,
)
from scripts.build_test_database import build_fixture_database


CARD = "Cryptcaller Chariot"
COMMANDER = "Generic Bound Commander"


class DiscardBatchTokenCreationTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "discard-batch-tokens.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database(
            [fixtures / "bound-effect-program-cards.json", fixtures / "discard-batch-token-creation-cards.json"],
            database,
        )
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Discard batch tokens",
            [DeckEntry(COMMANDER, 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            [COMMANDER],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _discard_two(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, CARD, ref="discard-chariot-a")
        other_source = self.add(game.engine, CARD, seat="B", ref="discard-chariot-b")
        looting = self.add(game.engine, "Faithless Looting", zone="hand", ref="discard-looting")
        voice = self.add(game.engine, "Tormenting Voice", zone="hand", ref="discard-voice")
        cards = [
            self.add(game.engine, "Generic Bound Body", zone="hand", ref=f"discard-chariot-card-{i}")
            for i in range(3)
        ]
        private = self.add(game.engine, "Generic Bound Growth", zone="hand", ref="discard-chariot-private")
        for card in (source, other_source, looting, voice):
            self.assert_closed(game, card)
        self.prepare(game, mana={"R": 2, "C": 1})
        self.checkpoint(game)
        self.cast(game, "A", looting)
        decision = self.resolve(game)
        self.assertEqual(["A"], decision.actors)
        self.assertNotIn(private.ref, json.dumps(game.packet("pilot:B", full=True)))
        command = {"action_id": "choose", "cards": [card.ref for card in cards[:2]]}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        trigger, = [row for row in game.state.stack if row.context.get("event") == DISCARD_BATCH_EVENT]
        self.assertEqual((source.object_id, "A", 2),
                         (trigger.source_object_id, trigger.controller, trigger.context["discard_count"]))
        return game, source, voice, cards[-1]

    @staticmethod
    def _zombies(game):
        return [card for card in game.state.cards.values()
                if card.is_token and card.printed_name == "Zombie Token" and card.zone == "battlefield"]

    def test_original_reuses_only_its_committed_controller_discard_occurrence(self):
        game, source, voice, payment = self._discard_two(92235871)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        first = self._zombies(game)
        self.assertEqual(2, len(first))
        self.assertTrue(all(card.tapped and card.controller == "A" for card in first))
        self.assertTrue(all(game.engine._numeric_stat(card.object_id, "power") == 2 for card in first))
        self.priority(game, "A")
        action = {"action_id": f"cast:{voice.ref}", "cost_cards": [payment.ref], "pay": "auto"}
        result = game.act("pilot:A", action)
        self.assertTrue(result.ok, result.summary)
        trigger, = [row for row in game.state.stack if row.context.get("event") == DISCARD_BATCH_EVENT]
        self.assertEqual((source.object_id, 1), (trigger.source_object_id, trigger.context["discard_count"]))
        self.assertIsNone(self.resolve(game))
        zombies = self._zombies(game)
        self.assertEqual(3, len(zombies))
        self.assertTrue(all(card.tapped and card.controller == "A" for card in zombies))
        self.replay(game, load=True)

    def test_closed_token_result_requires_the_original_group_and_registry_authority(self):
        game = self.session(92235872)
        source = self.add(game.engine, CARD, ref="discard-chariot-binding")
        self.assert_closed(game, source)
        program, = [row for row in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if row.event == DISCARD_BATCH_EVENT]
        self.assertEqual((discard_batch_token_effect(),), tuple(program.effects))
        self.assertIn(DISCARD_BATCH_TOKEN_CAPABILITY, discarded_card_exile_runtime_dependencies(program))
        for invalid in (
            replace(program, event="card.discarded"),
            replace(program, effects=({**program.effects[0], "tapped": False},)),
        ):
            with self.assertRaises(ValueError):
                discarded_card_exile_runtime_dependencies(invalid)
        reduced = tuple(cap for cap in program.capability_dependencies if cap != DISCARD_BATCH_TOKEN_CAPABILITY)
        changed = replace(
            program, capability_dependencies=reduced,
            capability_closure=self.registry.closure(reduced, profile="commander_review").to_dict(),
        )
        result = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(result["strict"])

    def test_discard_quantity_mutation_changes_the_normal_token_result(self):
        game, _, _, _ = self._discard_two(92235873)
        with patch("quorune.rules.discarded_card_exile.read_controller_discard_count", return_value=1):
            self.assertIsNone(self.resolve(game))
        self.assertEqual(1, len(self._zombies(game)))
