import scenario_protocol_fixture as scenario
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from quorune.record import authoritative_state_hash


class RingLegendaryColorSearchNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        import json
        from common import ROOT
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database
        from scripts.compact_ci_dependencies import read_card_fixture

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        original = ROOT / "tests/fixtures/bound-effect-program-cards.json"
        stock = read_card_fixture(original)
        body = next(row for row in stock["cards"] if row["name"] == "Generic Bound Body")
        spell = {**body, "type_line": "Sorcery", "mana_cost": "{0}", "cmc": 0, "power": None, "toughness": None}
        cards = [
            {**spell, "oracle_id": "00000000-0000-4000-8000-000000012830", "name": "Journey for Kindred Light",
             "oracle_text": "The Ring tempts you. Search your library for a card that shares a color with a legendary creature you control, reveal it, put it into your hand, then shuffle."},
            {**body, "oracle_id": "00000000-0000-4000-8000-000000012290", "name": "Moss Keeper",
             "colors": ["G"], "color_identity": ["G"], "oracle_text": ""},
            {**body, "oracle_id": "00000000-0000-4000-8000-000000012291", "name": "Empty Lantern",
             "colors": [], "color_identity": [], "oracle_text": ""},
            {**body, "oracle_id": "00000000-0000-4000-8000-000000012292", "name": "Red Watcher",
             "type_line": "Legendary Creature — Scout", "colors": ["R"], "color_identity": ["R"], "oracle_text": ""},
            {**spell, "oracle_id": "00000000-0000-4000-8000-000000012293", "name": "Fern Folio",
             "colors": ["G"], "color_identity": ["G"], "oracle_text": "Draw a card."},
            {**spell, "oracle_id": "00000000-0000-4000-8000-000000012294", "name": "Cinder Folio",
             "colors": ["R"], "color_identity": ["R"], "oracle_text": "Draw a card."},
        ]
        fixture = folder / "ring-color-search-original.json"
        fixture.write_text(json.dumps({**stock, "cards": cards, "rulings": []}), encoding="utf-8")
        path = folder / "ring-color-search.sqlite3"
        build_fixture_database([original, fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Ring then physical color search", [DeckEntry("Generic Bound Commander", 1, "commander"),
                                  DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def _ring_search(self, *, colored):
        game = self.session(122831 + colored)
        game.state.config.semantic_policy = "trusted_only"
        spell = self.add(game.engine, "Journey for Kindred Light", zone="hand")
        bearer = self.add(game.engine, "Moss Keeper" if colored else "Empty Lantern")
        self.add(game.engine, "Red Watcher", seat="B")
        green = self.add(game.engine, "Fern Folio", zone="library", ref="green-private-pick")
        red = self.add(game.engine, "Cinder Folio", zone="library", ref="foreign-color-pick")
        scenario.prepare_checkpoint(self, game, spell)
        self.cast_for(game, "A", spell)
        ring = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (ring.kind, list(ring.actors)))
        self.assertEqual("library", game.state.cards[green.object_id].zone)
        result = game.act("pilot:A", {"action_id": "choose", "objects": [bearer.ref]})
        self.assertTrue(result.ok, result.summary)
        return game, bearer, green, red

    def test_search_sees_new_legendary_bearer_and_keeps_foreign_colors_ineligible(self):
        import json

        game, bearer, green, red = self._ring_search(colored=True)
        current = game.state.cards[bearer.object_id]
        self.assertIn("legendary", game.engine._type_parts(game.engine._effective_card_data(current)["type_line"])[2])
        choice = game.state.pending_decision
        self.assertIsNotNone(choice, "The newly legendary bearer provides an eligible color")
        self.assertEqual(("semantic.search", ["A"]), (choice.kind, list(choice.actors)),
                         "The newly legendary bearer provides an eligible color")
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": "choose", "search_cards": [green.ref]}).ok)
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "search_cards": [red.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertNotIn(green.ref, json.dumps(game.packet("pilot:B", full=True)))
        game = self.replay(game, load=True)
        result = game.act("pilot:A", {"action_id": "choose", "search_cards": [green.ref]})
        self.assertTrue(result.ok, f"The newly legendary bearer provides an eligible color. {result.summary}")
        self.assertEqual("hand", game.state.cards[green.object_id].zone)
        self.assertEqual("library", game.state.cards[red.object_id].zone)
        self.assertTrue(any(event.code == "library.shuffle" and event.actor == "A" for event in game.state.events))
        self.replay(game, load=True)

    def test_empty_shared_color_scope_keeps_search_and_shuffle_without_eligible_cards(self):
        game, _, green, red = self._ring_search(colored=False)
        choice = game.state.pending_decision
        if choice is not None and choice.kind == "semantic.search":
            self.assertFalse(game.act("pilot:A", {"action_id": "choose", "search_cards": [green.ref]}).ok)
            self.assertFalse(game.act("pilot:A", {"action_id": "choose", "search_cards": [red.ref]}).ok)
            result = game.act("pilot:A", {"action_id": "choose", "search_cards": []})
            self.assertTrue(result.ok, result.summary)
        self.resolve(game)
        for miss in (green, red):
            self.assertEqual("library", game.state.cards[miss.object_id].zone)
        self.assertTrue(any(event.code == "library.search" and event.actor == "A" for event in game.state.events))
        self.assertTrue(any(event.code == "library.shuffle" and event.actor == "A" for event in game.state.events))
        self.replay(game, load=True)
        from quorune.errors import GameRuleError
        from quorune.rules.ring_capability_shapes import _counted_color_search, ring_legendary_color_search_effects
        from quorune.stack_resolution import arbiter_resolution_effects

        for forged in (ring_legendary_color_search_effects()[1], _counted_color_search(())):
            with self.assertRaises(GameRuleError):
                arbiter_resolution_effects([forged])

    def test_discarding_new_bearer_colors_mutation_is_killed(self):
        from unittest.mock import patch
        from quorune.native_rules import native

        self.test_search_sees_new_legendary_bearer_and_keeps_foreign_colors_ineligible()
        with patch.object(native, "legendary_color_search_union", return_value=[]):
            with self.assertRaisesRegex(AssertionError, "The newly legendary bearer provides an eligible color"):
                self.test_search_sees_new_legendary_bearer_and_keeps_foreign_colors_ineligible()
