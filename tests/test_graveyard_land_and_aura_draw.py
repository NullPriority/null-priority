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
from quorune.attachments import attach_to_player
from quorune.record import authoritative_state_hash
from scripts.build_test_database import build_fixture_database


class GraveyardLandAndAuraDrawTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="graveyard-land-and-aura-draw.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "legendary-coattacker-draw-cards.json",
            "ring-original-cards.json",
            "mayhem-cards.json",
            "graveyard-land-and-aura-draw-cards.json",
        ),
        deck_name="Land entry and enchanted draws",
        land="Generic Bound Plains",
    )

    def test_unsupported_origins_and_draw_modifiers_remain_residual(self):
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        for name, before, after in (
            ("Oscorp Industries", "a graveyard", "a library"),
            ("Psychic Possession", "draws a card", "draws their second card each turn"),
            ("Curse of Fool's Wisdom", "they lose 2", "they lose 3"),
        ):
            with self.subTest(after=after):
                record = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                changed = replace(record, oracle_text=record.oracle_text.replace(before, after, 1))
                self.assertTrue(compile_oracle_card(changed, **options).material_residuals)

    def test_only_the_land_play_from_the_graveyard_loses_life(self):
        for mayhem in (False, True):
            with self.subTest(mayhem=mayhem):
                game = self.session(484012 + int(mayhem))
                land = self.add(game.engine, "Oscorp Industries", zone="hand")
                self.assert_closed(game, land)
                spell = self.add(game.engine, "Faithless Looting", zone="hand")
                other = self.add(game.engine, "Grizzly Bears", zone="hand")
                scenario.prepare_checkpoint(self, game, mana={"R": 1})
                if mayhem:
                    self.cast(game, "A", spell)
                    self.assertEqual(["A"], self.resolve(game).actors)
                    result = game.act("pilot:A", {"action_id": "choose", "cards": [land.ref, other.ref]})
                    self.assertTrue(result.ok, result.summary)
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("graveyard", game.state.cards[land.object_id].zone)
                before = game.state.players["A"].life
                result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "play-land:" + land.ref})
                self.assertTrue(game.state.cards[land.object_id].tapped)
                self.assertEqual(int(mayhem), self.trigger_count(game, land))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(before - 2 * int(mayhem), game.state.players["A"].life)
                self.replay(game, load=True)

    def test_draw_of_the_enchanted_player_only_and_optional_controller_draw(self):
        for index, (name, enchanted, choice) in enumerate((
            ("Psychic Possession", "A", "apply"),
            ("Psychic Possession", "A", "decline"),
            ("Psychic Possession", "C", None),
            ("Curse of Fool's Wisdom", "A", None),
            ("Curse of Fool's Wisdom", "C", None),
        )):
            with self.subTest(name=name, enchanted=enchanted, choice=choice):
                game = self.session(484031 + index)
                source = self.add(game.engine, name, seat="B")
                spell = self.add(game.engine, "Birthday Escape", zone="hand")
                self.assert_closed(game, source)
                attach_to_player(game.state.cards, game.state.players, source, enchanted,
                                 source_timestamp=game.engine._next_zone_timestamp())
                scenario.prepare_checkpoint(self, game, mana={"U": 1})
                before = {s: game.state.players[s].life for s in "ABCD"}
                draws = len(game.state.players["B"].draw_history)
                self.cast(game, "A", spell)
                self.resolve_top(game)
                self.assertEqual(int(enchanted == "A"), self.trigger_count(game, source))
                decision = self.resolve(game)
                if choice:
                    self.assertEqual(["B"], decision.actors)
                    game = self.replay(game, load=True)
                    command = {"action_id": "choose", "choice": choice}
                    snapshot = authoritative_state_hash(game.state)
                    self.assertFalse(game.act("pilot:C", command).ok)
                    self.assertEqual(snapshot, authoritative_state_hash(game.state))
                    result = scenario.accepted_action(self, game.act, "pilot:B", command)
                    self.assertIsNone(self.resolve(game))
                else:
                    self.assertIsNone(decision)
                self.assertEqual(draws + int(choice == "apply"), len(game.state.players["B"].draw_history))
                if name == "Curse of Fool's Wisdom" and enchanted == "A":
                    before["A"] -= 2
                    before["B"] += 2
                self.assertEqual(before, {s: game.state.players[s].life for s in "ABCD"})
                self.replay(game, load=True)
