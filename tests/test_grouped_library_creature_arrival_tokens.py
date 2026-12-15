from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.library_creature_arrival import CAPABILITY, EVENT, arrival_program_dependencies
from scripts.build_test_database import build_fixture_database


class GroupedLibraryCreatureArrivalTokensTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "grouped-library-creature-arrival-token.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/grouped-library-creature-arrival-token-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Grouped library creature arrival token", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_grouped_arrival_admits_only_the_exact_token_and_keeps_return_validation(self):
        game = self.session(35340001)
        source = self.add(game.engine, "Sidisi, Brood Tyrant")
        record = self.db.lookup(source.printed_name, fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=profile)
                self.assertEqual("exact", ir.status, ir.material_residuals)
        program, = (program for program in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if program.event == EVENT)
        required = arrival_program_dependencies(program)
        self.assertIn(CAPABILITY, required)
        self.assertIn("token.creation.fixed_definition", required)
        verdict = bind_semantic_program_runtime(program, capability_registry=self.registry, profile="commander_review")
        self.assertTrue(verdict["strict"], verdict["blockers"])
        for malformed in (
            replace(program, effects=({**program.effects[0], "quantity": True},)),
            replace(program, effects=({**program.effects[0], "quantity": 2},)),
            replace(program, effects=({**program.effects[0], "controller": "B"},)),
            replace(program, event_condition=None),
        ):
            with self.assertRaisesRegex(ValueError, "original grouped battlefield trigger"):
                arrival_program_dependencies(malformed)

    def test_investigate_once_for_two_creatures_in_one_mill_batch(self):
        game = self.session(35340003)
        source = self.add(game.engine, "Unshakable Tail")
        self.assert_closed(game, source)
        spell = self.add(game.engine, "Tome Scour", zone="hand")
        cards = [self.add(game.engine, name, zone="library", ref=f"mill-{i}") for i, name in enumerate(
            ("Grizzly Bears", "Grizzly Bears", "Generic Bound Plains", "Generic Bound Plains", "Generic Bound Plains")
        )]
        self.prepare(game, mana={"U": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", spell, ["A"])
        self.assertIsNone(self.resolve(game))
        self.assertTrue(all(game.state.cards[c.object_id].zone == "graveyard" for c in cards))
        clue, = [c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield"]
        self.assertEqual("A", clue.controller)
        self.assertIn("Clue", game.engine._effective_card_data(clue)["type_line"])
        self.replay(game, load=True)

    def test_actual_entry_and_attack_create_one_zombie_per_committed_mill_batch(self):
        game = self.session(35340002)
        source = self.add(game.engine, "Sidisi, Brood Tyrant", zone="hand")
        self.add(game.engine, "Fervor")
        batches = []
        for batch in range(2):
            cards = [self.add(game.engine, "Grizzly Bears", zone="library", ref=f"sidisi-{batch}-creature-{i}")
                     for i in range(2)]
            cards.append(self.add(game.engine, "Generic Bound Plains", zone="library", ref=f"sidisi-{batch}-land"))
            batches.append(cards)
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 1, "U": 1, "B": 1, "G": 1})
        self.checkpoint(game)

        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        first = [card for card in game.state.cards.values() if card.zone == "battlefield" and card.is_token]
        self.assertEqual(1, len(first))
        self.assertTrue(all(game.state.cards[card.object_id].zone == "graveyard" for card in batches[1]))
        self.assertTrue(all(game.state.cards[card.object_id].zone == "library" for card in batches[0]))

        self.attack(game, [(source, "B")])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        tokens = [card for card in game.state.cards.values() if card.zone == "battlefield" and card.is_token]
        self.assertEqual(2, len(tokens))
        self.assertTrue(all(game.state.cards[card.object_id].zone == "graveyard" for card in batches[0]))
        for token in tokens:
            self.assertEqual("A", token.controller)
            self.assertIn("Zombie", game.engine._effective_card_data(token)["type_line"])
            self.assertEqual(2, game.engine._numeric_stat(token.object_id, "power"))
        self.replay(game, load=True)
