"""Azure Beastbinder applies only the relevant layers until its trigger controller's next turn."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import _quorune_rules_native as native

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.continuous_effects import Layer
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


CARD = "Azure Beastbinder"
COMMANDER = "Generic Bound Commander"


class WithoutBaseSetting:
    def __init__(self, original):
        self.original = original

    def __getattr__(self, field):
        return getattr(self.original, field)

    def attack_suppression_recipient(self, *args):
        result = self.original.attack_suppression_recipient(*args)
        return None if result is None else False


class AzureBeastbinderTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "azure-beastbinder.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database(
            [fixtures / "bound-effect-program-cards.json", fixtures / "azure-beastbinder-cards.json"], database,
        )
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Azure Beastbinder",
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
        source = self.add(game.engine, CARD, ref="beastbinder-source")
        target = self.add(game.engine, "Serra Angel", seat="B", ref="beastbinder-angel")
        ring = self.add(game.engine, "Sol Ring", seat="B", ref="beastbinder-ring")
        ally = self.add(game.engine, "Serra Angel", ref="beastbinder-ally")
        source.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, [(source, "C")])
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        return game, source, target, ring, ally

    @staticmethod
    def _effects_on(game, card):
        return tuple(effect for effect in game.state.continuous_effects
                     if any(identity.object_id == card.object_id for identity in effect.locked_objects))

    def _next_a_turn(self, game):
        starts = game.state.turn_sequence

        def ready(session):
            return session.state.active_player == "A" and session.state.turn_sequence > starts

        def reached_or_cleanup(session):
            decision = session.state.pending_decision
            return ready(session) or (decision is not None and decision.kind == "cleanup.discard")
        for _ in range(len(game.state.turn_order) + 1):
            self.until(game, reached_or_cleanup)
            if ready(game):
                return
            seat, = game.state.pending_decision.actors
            context = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]
            selected = [row["id"] for row in context["hand"][:context["count"]]]
            result = game.act("pilot:" + seat, {"action_id": "discard", "cards": selected})
            self.assertTrue(result.ok, result.summary)
        self.fail("The resolving controller's next turn did not begin")

    def test_exact_attack_suppresses_creature_and_expires_at_the_attackers_next_turn(self):
        game, _, angel, _, ally = self._attack(92235791)
        before = authoritative_state_hash(game.state)
        illegal = game.act("pilot:A", {"action_id": "choose", "targets": [ally.ref]})
        self.assertFalse(illegal.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.target(game, "A", [angel.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual((2, 2), (game.engine._numeric_stat(angel.object_id, "power"),
                                  game.engine._numeric_stat(angel.object_id, "toughness")))
        self.assertFalse(game.engine._combat_keywords(game.state.cards[angel.object_id]) & {"flying", "vigilance"})
        effects = self._effects_on(game, angel)
        self.assertEqual({Layer.ABILITY, Layer.POWER_TOUGHNESS}, {effect.layer for effect in effects})
        self.assertEqual({"A"}, {effect.expires_on_next_turn_of for effect in effects})
        self.assertEqual(1, len({effect.timestamp for effect in effects}))
        game = self.replay(game, load=True)
        self._next_a_turn(game)
        self.assertEqual(4, game.engine._numeric_stat(angel.object_id, "power"))
        self.assertIn("flying", game.engine._combat_keywords(game.state.cards[angel.object_id]))
        self.assertEqual((), self._effects_on(game, angel))
        self.replay(game, load=True)

    def test_nontarget_and_noncreature_paths_keep_the_exact_layer_scope(self):
        for artifact in (False, True):
            with self.subTest(artifact=artifact):
                game, _, angel, ring, _ = self._attack(92235792 + int(artifact))
                self.target(game, "A", [ring.ref] if artifact else [])
                self.assertIsNone(self.resolve(game))
                layers = {effect.layer for effect in self._effects_on(game, ring)}
                self.assertEqual({Layer.ABILITY} if artifact else set(), layers)
                self.assertEqual((), self._effects_on(game, angel))
                self.replay(game, load=True)

    def test_native_current_type_mutation_changes_the_ordinary_creature_result(self):
        game, _, angel, _, _ = self._attack(92235794)
        self.target(game, "A", [angel.ref])
        with patch("_quorune_rules_native.EntryCharacteristicPlans", WithoutBaseSetting(native.EntryCharacteristicPlans)):
            self.assertIsNone(self.resolve(game))
        self.assertEqual(4, game.engine._numeric_stat(angel.object_id, "power"))
        self.assertEqual({Layer.ABILITY}, {effect.layer for effect in self._effects_on(game, angel)})
