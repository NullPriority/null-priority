"""Lock one controlled Treefolk and Forest union after paying the source exile cost."""

import scenario_protocol_fixture as scenario
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup, bound_native_database_setup


class CreatureAndForestKeywordSetTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = bound_native_database_setup(
        filename="creature-and-forest-keyword-set.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "creature-and-forest-keyword-cards.json",
        ),
        deck_name="Treefolk and Forests",
    )

    def is_indestructible(self, game, card):
        current = game.state.cards[card.object_id]
        return "indestructible" in {
            keyword.casefold() for keyword in game.engine._effective_card_data(current).get("keywords", ())
        }

    def test_sapling_protects_only_current_controlled_treefolk_and_forests(self):
        game = self.session(60368080)
        source = self.add(game.engine, "Sapling Nursery")
        treefolk = self.add(game.engine, "Treefolk Harbinger", ref="protected-treefolk")
        forest = self.add(game.engine, "Forest", ref="protected-forest")
        late = self.add(game.engine, "Forest", zone="hand", ref="later-forest")
        plain = self.add(game.engine, "Generic Bound Plains", ref="nonforest-land")
        bear = self.add(game.engine, "Grizzly Bears", ref="nontreefolk")
        foreign_treefolk = self.add(game.engine, "Treefolk Harbinger", seat="B", ref="foreign-treefolk")
        foreign_forest = self.add(game.engine, "Forest", seat="B", ref="foreign-forest")
        removal = self.add(game.engine, "Beast Within", seat="B", zone="hand")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 1, "G": 1})
        game.state.players["B"].mana_pool.update({"C": 2, "G": 1})
        self.checkpoint(game)

        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        activation, = (row for row in actions if row["id"].startswith(f"activate:{source.ref}:"))
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": activation["id"], "pay": "auto"})
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        for card in (treefolk, forest):
            self.assertTrue(self.is_indestructible(game, card))
        for card in (plain, bear, foreign_treefolk, foreign_forest):
            self.assertFalse(self.is_indestructible(game, card))

        self.cast_for(game, "B", removal, [forest.ref])
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[forest.object_id].zone)
        self.priority(game, "A")
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": f"play-land:{late.ref}"})
        self.assertFalse(self.is_indestructible(game, late))
        turn = game.state.turn_sequence
        self.until(game, lambda session: session.state.turn_sequence > turn
                   and session.state.pending_decision is not None
                   and session.state.pending_decision.kind == "priority")
        self.assertFalse(self.is_indestructible(game, forest))
        self.assertFalse(self.is_indestructible(game, treefolk))
        self.replay(game, load=True)
