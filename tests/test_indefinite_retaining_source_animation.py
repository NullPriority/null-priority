"""Keep the animated enchantment's original types and its current zone duration."""

import scenario_protocol_fixture as scenario
import tempfile
import unittest
from pathlib import Path

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class IndefiniteRetainingSourceAnimationTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="indefinite-retaining-source-animation.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "indefinite-retaining-source-animation-cards.json",
        ),
        deck_name="Retaining source animation",
        commander="Generic Bound Commander",
        land="Generic Bound Plains",
    )

    def test_shoopuf_retains_enchantment_and_landfall_until_it_changes_zones(self):
        game = self.session(60367740)
        source = self.add(game.engine, "Ride the Shoopuf")
        blink = self.add(game.engine, "Cloudshift", zone="hand")
        land = self.add(game.engine, "Generic Bound Plains", zone="hand", ref="landfall-play")
        self.assert_closed(game, source)
        self.assert_closed(game, blink)
        # Leave room for the two scenario cards through ordinary cleanup after playing the land.
        hand = game.state.players["A"].zones["hand"]
        spare = next(object_id for object_id in hand if object_id not in {land.object_id, blink.object_id})
        game.engine.move_card(spare, "library", log=False, semantic_events=False)
        scenario.prepare_checkpoint(self, game, mana={"C": 5, "G": 2})
        offered = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        activation, = (row for row in offered if row["id"].startswith(f"activate:{source.ref}:"))
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": activation["id"], "pay": "auto"})
        self.resolve_top(game)
        self.assertEqual(({"enchantment", "creature"}, {"beast"}),
                         game.engine._effective_type_parts(game.state.cards[source.object_id])[:2])
        self.assertEqual((7, 7), tuple(
            game.engine._numeric_stat(source.object_id, stat) for stat in ("power", "toughness")
        ))
        self.priority(game, "A")
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": f"play-land:{land.ref}"})
        self.target(game, "A", [source.ref])
        self.resolve_top(game)
        self.assertEqual(8, game.engine._numeric_stat(source.object_id, "power"))
        turn = game.state.turn_sequence
        self.until(game, lambda session: session.state.turn_sequence > turn
                   and session.state.pending_decision is not None
                   and session.state.pending_decision.kind == "priority")
        game = self.replay(game, load=True)
        current = game.state.cards[source.object_id]
        self.assertEqual(({"enchantment", "creature"}, {"beast"}), game.engine._effective_type_parts(current)[:2])
        prior_incarnation = current.logical_object_id
        self.cast_for(game, "A", blink, [current.ref])
        self.resolve_top(game)
        returned = game.state.cards[source.object_id]
        self.assertNotEqual(prior_incarnation, returned.logical_object_id)
        self.assertEqual({"enchantment"}, game.engine._effective_type_parts(returned)[0])
        self.assertFalse(returned.counters)
        self.replay(game, load=True)
