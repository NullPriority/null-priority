"""The committed combat hit reveals and partitions exactly that prefix."""

import tempfile
import unittest
from pathlib import Path

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class CombatDamageSubtypeEntryTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "combat-damage-subtype-entry.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "combat-damage-subtype-entry-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Combat damage subtype entry", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_gishath_reveals_dealt_count_and_puts_any_subset_of_dinosaurs_onto_battlefield(self):
        game = self.session(60367880)
        source = self.add(game.engine, "Gishath, Sun's Avatar")
        outside = self.add(game.engine, "Colossal Dreadmaw", zone="library", ref="outside-hit-prefix")
        first = self.add(game.engine, "Colossal Dreadmaw", zone="library", ref="first-revealed-dino")
        second = self.add(game.engine, "Thrashing Brontodon", zone="library")
        declined = self.add(game.engine, "Charging Monstrosaur", zone="library")
        wrong_type = self.add(game.engine, "Grizzly Bears", zone="library")
        lands = [self.add(game.engine, "Generic Bound Plains", zone="library", ref=f"reveal-land-{index}")
                 for index in range(3)]
        self.assert_closed(game, source)
        self.prepare(game)
        self.checkpoint(game)
        prefix = {card.object_id for card in (first, second, declined, wrong_type, *lands)}
        self.assertEqual(prefix, set(game.state.players["A"].zones["library"][-7:]))
        before = game.state.players["B"].life
        self.attack(game, [(source, "B")])
        self.until(game, lambda session: self.trigger_count(session, source) == 1)
        self.assertEqual(before - 7, game.state.players["B"].life)
        game = self.replay(game, load=True)
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        choices = pending.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]
        self.assertEqual({first.ref, second.ref, declined.ref}, set(choices["legal_refs"]))
        before_choice = authoritative_state_hash(game.state)
        for invalid in (wrong_type, outside):
            self.assertFalse(game.act("pilot:A", {"action_id": "choose", "cards": [invalid.ref]}).ok)
            self.assertEqual(before_choice, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        result = game.act("pilot:A", {"action_id": "choose", "cards": [first.ref, second.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        for selected in (first, second):
            card = game.state.cards[selected.object_id]
            self.assertEqual(("battlefield", "A", False), (card.zone, card.controller, card.tapped))
        library = game.state.players["A"].zones["library"]
        self.assertEqual(outside.object_id, library[-1])
        self.assertEqual({card.object_id for card in (declined, wrong_type, *lands)}, set(library[:5]))
        self.replay(game, load=True)
