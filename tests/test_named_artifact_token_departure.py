"""An exact intrinsic token ability survives its original token's departure."""

import tempfile
import unittest
from pathlib import Path

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class NamedArtifactTokenDepartureTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="named-artifact-token-departure.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "named-artifact-token-departure-cards.json",
        ),
        deck_name="Named artifact token",
        commander="Generic Bound Commander",
        land="Generic Bound Plains",
    )

    def test_weapons_manufacturing_creates_one_munition_and_its_departure_deals_two_after_replay(self):
        game = self.session(60363231)
        source = self.add(game.engine, "Weapons Manufacturing")
        artifact = self.add(game.engine, "Sol Ring", zone="hand")
        destroy = self.add(game.engine, "Disenchant", seat="B", zone="hand")
        for card in (source, artifact, destroy):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 1})
        game.state.players["B"].mana_pool.update({"C": 1, "W": 1})
        self.checkpoint(game)

        self.cast_for(game, "A", artifact)
        self.assertIsNone(self.resolve(game))
        token, = (card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield")
        view = game.engine._effective_card_data(token)
        self.assertEqual(("Munitions", "A"), (token.printed_name, token.controller))
        self.assertEqual({"artifact"}, game.engine._type_parts(view["type_line"])[0])

        self.cast_for(game, "B", destroy, [token.ref])
        pending = self.resolve(game)
        self.assertEqual(("semantic.target", ["A"]), (pending.kind, pending.actors))
        self.assertFalse(any(card.object_id == token.object_id and card.zone == "battlefield"
                             for card in game.state.cards.values()))
        command = {"action_id": "choose", "targets": ["C"]}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([40, 40, 38, 40], [game.state.players[seat].life for seat in "ABCD"])
        self.replay(game, load=True)
