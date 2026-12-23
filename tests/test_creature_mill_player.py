import scenario_protocol_fixture as scenario
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from dataclasses import replace

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.committed_nonland_mill import CREATURE_MILL_EVENT
from scripts.build_test_database import build_fixture_database


class CreatureMillPlayerTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="creature-mill-player.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "legendary-coattacker-draw-cards.json",
            "each-player-mill-cards.json",
            "creature-mill-player-cards.json",
        ),
        deck_name="Individual player mill results",
        land="Generic Bound Plains",
    )

    def test_creature_mill_event_keeps_its_per_player_group_and_fixed_token(self):
        record = self.db.lookup("Zellix, Sanity Flayer", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = (node for node in ir.faces[0].nodes if node.event == CREATURE_MILL_EVENT)
        self.assertIn("zone.mill.committed_public_cards", node.capability_dependencies)
        self.assertEqual(1, node.effects[0]["quantity"])
        for before, after in (("a player mills", "an opponent mills"), ("one or more", "exactly two"),
                              ("creature cards", "land cards")):
            with self.subTest(after=after):
                changed = replace(record, oracle_text=record.oracle_text.replace(before, after, 1))
                self.assertTrue(compile_oracle_card(changed, **options).material_residuals)

    def test_simultaneous_mill_creates_one_token_per_qualifying_player_not_per_creature(self):
        for index, seats in enumerate(((), ("B", "B"), ("A", "B", "B"))):
            with self.subTest(seats=seats):
                game = self.session(611813 + index)
                source = self.add(game.engine, "Zellix, Sanity Flayer")
                spell = self.add(game.engine, "Sibsig Host", zone="hand")
                self.assert_closed(game, source)
                self.assert_closed(game, spell)
                self.add(game.engine, "Unsummon", seat="C", zone="library", ref="milled-nonland")
                creatures = [self.add(game.engine, "Grizzly Bears", seat=seat, zone="library", ref=f"milled-{i}")
                             for i, seat in enumerate(seats)]
                scenario.prepare_checkpoint(self, game, mana={"B": 1, "C": 4})
                self.cast(game, "A", spell)
                self.resolve_top(game)
                self.resolve_top(game)
                self.assertTrue(all(game.state.cards[c.object_id].zone == "graveyard" for c in creatures))
                if len(set(seats)) > 1:
                    self.assertEqual("trigger.order", game.state.pending_decision.kind)
                    refs = [item.ref for batch in game.state.pending_trigger_batches for item in batch.items]
                    self.assertEqual(len(set(seats)), len(refs))
                    result = game.act("pilot:A", {"action_id": "order", "triggers": refs})
                    self.assertTrue(result.ok, result.summary)
                self.assertEqual(len(set(seats)), self.trigger_count(game, source))
                self.assertEqual(set(seats), {item.context["player"] for item in game.state.stack})
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                tokens = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
                self.assertEqual(len(set(seats)), len(tokens))
                for token in tokens:
                    data = game.engine._effective_card_data(token)
                    self.assertEqual("A", token.controller)
                    self.assertEqual(("Horror Token", "1", "1"), (data["name"], data["power"], data["toughness"]))
                    self.assertEqual(["B"], data["colors"])
                self.replay(game, load=True)
