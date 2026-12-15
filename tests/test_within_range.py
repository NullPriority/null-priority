"""Resolve one attack-declaration trigger with independent current opponent counts."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.per_player_query_life import (
    OPPONENT_DIRECT_ATTACKER_COUNT_CAPABILITY, per_player_query_life_program_dependencies,
)
from scripts.build_test_database import build_fixture_database


CARD = "Within Range"
COMMANDER = "Generic Bound Commander"


class WithinRangeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "within-range.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database(
            [fixtures / "bound-effect-program-cards.json", fixtures / "within-range-cards.json"], database,
        )
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Within Range",
            [DeckEntry(COMMANDER, 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            [COMMANDER],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _attack(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, CARD, ref="within-range-source")
        walker = self.add(game.engine, "Jace Beleren", seat="D", ref="within-range-walker")
        walker.counters["loyalty"] = 3
        walker.annotations["loyalty_initialized"] = True
        self.add(game.engine, "Island", seat="B", ref="within-range-island")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand", ref="within-range-bounce")
        attackers = [
            self.add(game.engine, "Grizzly Bears", ref=f"within-range-attacker-{i}")
            for i in range(4)
        ]
        for attacker in attackers:
            attacker.acquired_control_turn_count = -1
        for card in (source, bounce):
            self.assert_closed(game, card)
        self.prepare(game)
        self.checkpoint(game)
        self.until(game, lambda session: session.state.pending_decision.kind == "combat.attackers")
        declaration = {"action_id": "attack", "attackers": dict(zip(
            (card.ref for card in attackers), ("B", "B", "C", walker.ref),
        ))}
        result = game.act("pilot:A", declaration)
        self.assertTrue(result.ok, result.summary)
        trigger, = [row for row in game.state.stack if row.source_object_id == source.object_id]
        self.assertFalse(trigger.targets)
        self.assertEqual("A", trigger.controller)
        return game, bounce, attackers[0]

    def test_declared_attack_batch_counts_current_direct_attackers_per_opponent(self):
        game, bounce, departed = self._attack(92236541)
        self.cast_for(game, "B", bounce, [departed.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[departed.object_id].zone)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual([40, 39, 39, 40], [game.state.players[seat].life for seat in "ABCD"])
        self.replay(game, load=True)

    def test_exact_life_loss_requires_the_original_attack_batch_and_capability(self):
        game = self.session(92236542)
        source = self.add(game.engine, CARD, ref="within-range-closure")
        self.assert_closed(game, source)
        program, = [row for row in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if row.event == "creature.attacks"]
        self.assertIn(OPPONENT_DIRECT_ATTACKER_COUNT_CAPABILITY,
                      per_player_query_life_program_dependencies(program))
        with self.assertRaises(ValueError):
            per_player_query_life_program_dependencies(replace(program, event_condition=None))
        dependencies = tuple(cap for cap in program.capability_dependencies
                             if cap != OPPONENT_DIRECT_ATTACKER_COUNT_CAPABILITY)
        program = replace(program, capability_dependencies=dependencies,
                          capability_closure=self.registry.closure(dependencies, profile="commander_review").to_dict())
        audit = bind_semantic_program_runtime(program, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(audit["strict"])

    def test_mutation_of_live_attacker_query_changes_multiplayer_loss(self):
        original, _, _ = self._attack(92236543)
        self.resolve_top(original)
        self.assertEqual([38, 39, 40], [original.state.players[seat].life for seat in "BCD"])
        mutated, _, _ = self._attack(92236544)
        with patch("quorune.semantic_runtime.per_player_query_life.current_live_battlefield_count", return_value=0):
            self.resolve_top(mutated)
        self.assertEqual([40, 40, 40], [mutated.state.players[seat].life for seat in "BCD"])
