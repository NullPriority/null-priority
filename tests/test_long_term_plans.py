"""Private unrestricted search, shuffle, then fixed library placement."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.library_search_model import FixedCountedLibrarySearchTemplate
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database

NAME = "Long-Term Plans"


class LongTermPlansTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fixed-library-depth.sqlite3"
        files = ROOT / "tests" / "fixtures"
        build_fixture_database([files / "long-term-plans-cards.json", files / "bound-effect-program-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Private search", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_full_source_closes_only_the_mandatory_private_shuffle_then_placement(self):
        card = self.db.lookup(NAME, fuzzy=False)

        def compile_card(text):
            return compile_oracle_card(replace(card, oracle_text=text),
                                       capability_registry=self.registry, capability_profile="commander_review")

        ir = compile_card(card.oracle_text)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        effect, = node.effects
        spec = FixedCountedLibrarySearchTemplate.from_effect(effect)
        self.assertEqual("library_third", spec.destination)
        self.assertEqual({}, spec.selector)
        self.assertEqual(1, spec.count)
        self.assertFalse(spec.optional_count or spec.reveal or effect["shuffle_after"])
        self.assertTrue(effect["shuffle_before_placement"])
        for altered in (
            {**effect, "selector": {"types": ["land"]}},
            {**effect, "count": {"minimum": 0, "maximum": 1}},
            {**effect, "reveal": True},
            {**effect, "shuffle_after": True},
        ):
            with self.assertRaises(ValueError):
                FixedCountedLibrarySearchTemplate.from_effect(altered)
        for changed in (
            card.oracle_text.replace("third", "fourth"),
            card.oracle_text.replace("for a card", "for a land card"),
            card.oracle_text.replace("then shuffle and put", "then reveal it and put"),
        ):
            self.assertNotEqual("exact", compile_card(changed).status)
        inherited = compile_card("Search your library for a card, then shuffle and put that card on top.")
        self.assertEqual("exact", inherited.status, inherited.material_residuals)
        self.assertEqual("library_top", inherited.faces[0].nodes[0].effects[0]["destination"])

    def test_actual_cast_privately_places_third_or_bottom_and_replays(self):
        for short_library in (False, True):
            with self.subTest(short_library=short_library):
                game = self.session(2615660 + short_library)
                spell = self.add(game.engine, NAME, zone="hand", ref="private-depth-spell")
                seat = game.state.players["A"]
                if short_library:
                    for object_id in seat.zones["library"][1:]:
                        del game.state.cards[object_id]
                    del seat.zones["library"][1:]
                selected = self.add(
                    game.engine, "Generic Bound Plains", zone="library", ref="private-depth-selection",
                )
                self.assert_closed(game, spell)
                self.prepare(game, mana={"C": 2, "U": 1})
                self.checkpoint(game)
                before_shuffles = seat.stats.get("shuffle_count", 0)
                before_library = set(seat.zones["library"])

                self.cast(game, "A", spell)
                choice = self.resolve(game)
                self.assertEqual(("semantic.search", ("A",)), (choice.kind, tuple(choice.actors)))
                active = game.packet("pilot:A", full=True)["decision"]["legal_actions"][0]["choice_schema"]
                self.assertIn(selected.ref, active["legal_refs"])
                current = authoritative_state_hash(game.state)
                for principal, selection in (("pilot:B", [selected.ref]), ("pilot:A", [])):
                    command = {"action_id": "choose", "search_cards": selection}
                    self.assertFalse(game.act(principal, command).ok)
                    self.assertEqual(current, authoritative_state_hash(game.state))
                for viewer in "BCD":
                    self.assertNotIn(selected.ref, json.dumps(game.packet("pilot:" + viewer, full=True)))

                game = self.replay(game, load=True)
                result = game.act("pilot:A", {"action_id": "choose", "search_cards": [selected.ref]})
                self.assertTrue(result.ok, result.summary)
                self.settle(game)
                player = game.state.players["A"]
                library = player.zones["library"]
                self.assertEqual(before_library, set(library))
                self.assertEqual(before_shuffles + 1, player.stats["shuffle_count"])
                self.assertEqual(selected.object_id, library[0 if short_library else -3])
                for viewer in "BCD":
                    self.assertNotIn(selected.ref, json.dumps(game.packet("pilot:" + viewer, full=True)))
                self.replay(game, load=True)
