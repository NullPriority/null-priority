"""Inspiring Refrain exiles its own physical spell with three time counters."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.cast_spell_suspend import current_cast_suspended_exile
from quorune.suspend import SUSPEND_UPKEEP_SEMANTIC_KEY
from scripts.build_test_database import build_fixture_database


CARD = "Inspiring Refrain"
COMMANDER = "Generic Bound Commander"


class InspiringRefrainTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "inspiring-refrain.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database(
            [fixtures / "bound-effect-program-cards.json", fixtures / "inspiring-refrain-cards.json"], database,
        )
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Inspiring Refrain",
            [DeckEntry(COMMANDER, 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            [COMMANDER],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _cast_refrain(self, seed, *, copy=False):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        spell = self.add(game.engine, CARD, zone="hand", ref="refrain-original")
        self.assert_closed(game, spell)
        other = None
        if copy:
            other = self.add(game.engine, "Reverberate", seat="B", zone="hand", ref="refrain-copy-spell")
            self.assert_closed(game, other)
        self.prepare(game, mana={"U": 2, "C": 4})
        if copy:
            game.state.players["B"].mana_pool["R"] = 2
        self.checkpoint(game)
        self.cast(game, "A", spell)
        return game, spell, other

    def _wait_for_upkeep_trigger(self, game, spell):
        def ready(session):
            return ((session.state.active_player, session.state.step) == ("A", "upkeep")
                    and any(item.semantic_key == SUSPEND_UPKEEP_SEMANTIC_KEY
                            and item.source_object_id == spell.object_id for item in session.state.stack))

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
        self.fail("The physical exiled spell did not trigger its printed Suspend at its owner's upkeep")

    def test_original_resolution_exiles_the_physical_spell_and_reuses_printed_suspend(self):
        game, spell, _ = self._cast_refrain(92235691)
        hand_size = len(game.state.players["A"].zones["hand"])
        stack_incarnation = game.state.cards[spell.object_id].logical_object_id
        self.assertIsNone(self.resolve(game))
        live = game.state.cards[spell.object_id]
        self.assertEqual(hand_size + 2, len(game.state.players["A"].zones["hand"]))
        self.assertEqual(("exile", 3), (live.zone, live.counters.get("time")))
        self.assertNotEqual(stack_incarnation, live.logical_object_id)
        self.assertIsNone(current_cast_suspended_exile(live))

        game = self.replay(game, load=True)
        self._wait_for_upkeep_trigger(game, spell)
        self.resolve_top(game)
        self.assertEqual(2, game.state.cards[spell.object_id].counters.get("time"))
        self.replay(game, load=True)

    def test_spell_copy_draws_for_its_controller_without_exiling_the_original(self):
        game, spell, copy = self._cast_refrain(92235692, copy=True)
        original = game.state.stack[-1].ref
        self.cast_for(game, "B", copy, [original])
        self.resolve_top(game)
        copy_item = game.state.stack[-1]
        self.assertEqual(("spell_copy", "B"), (copy_item.kind, copy_item.controller))
        b_hand = len(game.state.players["B"].zones["hand"])
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(b_hand + 2, len(game.state.players["B"].zones["hand"]))
        self.assertEqual("stack", game.state.cards[spell.object_id].zone)
        self.assertEqual([original], [item.ref for item in game.state.stack])
        self.assertFalse(any(card.printed_name == CARD and card.zone == "exile" for card in game.state.cards.values()))
        self.resolve_top(game)
        self.assertEqual(("exile", 3), (game.state.cards[spell.object_id].zone,
                                        game.state.cards[spell.object_id].counters.get("time")))
        self.replay(game, load=True)

    def test_original_self_exile_requires_the_native_printed_matcher_and_fixed_counter_result(self):
        game, spell, _ = self._cast_refrain(92235693)
        card = self.db.lookup(CARD, fuzzy=False)
        self.assertEqual("exact", compile_oracle_card(
            card, capability_registry=self.registry, capability_profile="commander_review",
        ).status)
        with patch("quorune.effect_runtime.cast_spell_suspend.SELF_SUSPEND_COUNTERS", 1):
            self.assertIsNone(self.resolve(game))
        self.assertEqual(("exile", 1), (game.state.cards[spell.object_id].zone,
                                        game.state.cards[spell.object_id].counters.get("time")))
