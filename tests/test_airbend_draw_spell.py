"""Airbending Lesson binds a single target and the resulting owner's exile option."""

import scenario_protocol_fixture as scenario
import tempfile
import unittest
from pathlib import Path

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.airbend import current_airbend_cast_permission
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class AirbendDrawSpellTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="airbend-draw-spell.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "airbend-draw-spell-cards.json",
        ),
        deck_name="Airbend and draw",
        commander="Generic Bound Commander",
        land="Generic Bound Plains",
    )

    def test_airbending_lesson_draws_after_legal_airbend_and_only_owner_can_recast(self):
        for invalidated in (False, True):
            with self.subTest(invalidated=invalidated):
                game = self.session(60368000 + invalidated)
                filler = game.state.players["A"].zones["hand"][0]
                game.engine.move_card(filler, "library", log=False)
                source = self.add(game.engine, "Airbending Lesson", zone="hand")
                target = self.add(game.engine, "Grizzly Bears", seat="B")
                reply = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                self.add(game.engine, "Island", seat="B")
                for index in range(2):
                    self.add(game.engine, "Generic Bound Plains", seat="B", ref=f"airbend-price-{index}")
                scenario.prepare_checkpoint(self, game, source, mana={"C": 4, "W": 2})
                initial = len(game.state.players["A"].zones["hand"])
                self.cast_for(game, "A", source, [target.ref])
                if invalidated:
                    self.cast_for(game, "B", reply, [target.ref])
                    self.resolve_top(game)
                game = self.replay(game, load=True)
                self.resolve_top(game)
                card = game.state.cards[target.object_id]
                self.assertEqual("hand" if invalidated else "exile", card.zone)
                self.assertEqual(initial - invalidated, len(game.state.players["A"].zones["hand"]))
                self.assertIsNone(current_airbend_cast_permission(card, "A"))
                if not invalidated:
                    permission = current_airbend_cast_permission(card, "B")
                    self.assertEqual(card.logical_object_id, permission.logical_object_id)
                    self.until(game, lambda session: (session.state.active_player, session.state.phase) == ("B", "precombat_main")
                               and session.state.pending_decision is not None
                               and session.state.pending_decision.kind == "priority")
                    self.priority(game, "B")
                    result = game.act("pilot:B", {"action_id": "cast:" + card.ref,
                                                "cost_option": "airbend", "pay": "auto"})
                    self.assertTrue(result.ok, result.summary)
                    self.resolve_top(game)
                    self.assertEqual("battlefield", game.state.cards[target.object_id].zone)
                self.replay(game, load=True)
