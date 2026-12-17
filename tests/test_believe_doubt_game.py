"""Normal action witnesses for paired death and owner-return branches."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
import test_faction_entry_trigger as faction
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.controlled_return import OWNED_RETURN_DRAW
from quorune.semantic_choices.controlled_return import complete_controlled_return
from scripts.build_test_database import build_fixture_database


NAME = "Phenomenon Investigators"
ORACLE = "cc9088c4-6f6b-4a1a-90f1-794eb1e938c6"


class PairedEntryGames(InheritedNativeFixture, unittest.TestCase):
    commit_faction = faction.FactionEntryTriggerTests.commit_faction

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "paired-entry.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database(
            [fixtures / "bound-effect-program-cards.json", fixtures / "priority23-cards.json"], path,
        )
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Paired entry", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def enter(self, game, choice):
        source = self.add(game.engine, NAME, zone="hand")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 2, "U": 1, "B": 1})
        if choice == "Believe":
            # Four {1}{B}{B} casts must remain payable regardless of generic auto-payment order.
            game.state.players["B"].mana_pool.update({"B": 12})
        self.checkpoint(game)
        self.cast_for(game, "A", source)
        return self.commit_faction(game, source, choice, self.resolve(game), siege=False,
                                   entering_from="stack", expected={"Believe", "Doubt"})

    def test_actual_doubt_returns_owned_nonland_then_draws_or_declines(self):
        game = self.session(2026121511)
        owned = self.add(game.engine, "Grizzly Bears", ref="owned-by-a")
        borrowed = self.add(game.engine, "Grizzly Bears", seat="B", ref="owned-by-b")
        land = self.add(game.engine, "Generic Bound Plains", ref="owned-land")
        game.engine.change_control(owned.object_id, "B", reason="ownership fixture")
        game.engine.change_control(borrowed.object_id, "A", reason="ownership fixture")
        source = self.enter(game, "Doubt")
        self.until(game, lambda current: self.trigger_count(current, source) == 1)
        self.assertEqual("A", game.state.active_player)
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, list(decision.actors)))
        for seat in "BCD":
            self.assertIsNone(game.packet(f"pilot:{seat}", full=True)["decision"])
        before = authoritative_state_hash(game.state)
        for seat, refs in (("B", [owned.ref]), ("A", [borrowed.ref]), ("A", [land.ref]),
                           ("A", [source.ref, owned.ref])):
            result = game.act(f"pilot:{seat}", {"action_id": "choose", "objects": refs})
            self.assertFalse(result.ok, result.summary)
            self.assertEqual(before, authoritative_state_hash(game.state))
        count = len(game.state.players["A"].draw_history)
        declined = self.replay(game, load=True)
        result = declined.act("pilot:A", {"action_id": "choose", "objects": []})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(count, len(declined.state.players["A"].draw_history))
        self.assertEqual("battlefield", declined.state.cards[owned.object_id].zone)
        self.replay(declined, load=True)
        result = game.act("pilot:A", {"action_id": "choose", "objects": [owned.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertIn(owned.object_id, game.state.players["A"].zones["hand"])
        self.assertEqual("battlefield", game.state.cards[borrowed.object_id].zone)
        self.assertEqual(count + 1, len(game.state.players["A"].draw_history), "missing payment draw")
        self.replay(game, load=True)

    def test_actual_believe_self_death_creates_horror_and_ignores_foreign_and_token_deaths(self):
        game = self.session(2026121512)
        foreign = self.add(game.engine, "Grizzly Bears", seat="C", ref="foreign")
        own = self.add(game.engine, "Grizzly Bears", ref="own")
        spells = [self.add(game.engine, "Murder", seat="B", zone="hand", ref=f"death-{i}") for i in range(4)]
        source = self.enter(game, "Believe")

        def kill(index, creature):
            self.cast_for(game, "B", spells[index], [creature.ref])
            self.resolve_top(game)

        kill(0, foreign)
        self.assertFalse(game.state.stack)
        kill(1, own)
        self.assertEqual(1, self.trigger_count(game, source))
        self.resolve_top(game)
        token, = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
        data = game.engine._effective_card_data(token)
        self.assertEqual(("A", "Horror Token", "2", "2", ["B"]),
                         (token.controller, data["name"], data["power"], data["toughness"], data["colors"]))
        self.assertIn("Enchantment", data["type_line"])
        kill(2, token)
        self.assertFalse(game.state.stack)
        kill(3, source)
        self.assertEqual(1, self.trigger_count(game, source))
        self.resolve_top(game)
        self.assertEqual(1, sum(card.is_token and card.zone == "battlefield" and card.printed_name == "Horror Token"
                                for card in game.state.cards.values()))
        self.replay(game, load=True)

    def test_owned_nonland_draw_requires_capability(self):
        self.assert_requires_capability(ORACLE, OWNED_RETURN_DRAW)

    def test_owned_nonland_draw_mutation_is_detected(self):
        def omit_draw(*args, **kwargs):
            return replace(complete_controlled_return(*args, **kwargs), prepend_effects=())

        case = type(self)("test_actual_doubt_returns_owned_nonland_then_draws_or_declines")
        with patch("quorune.semantic_choices.controlled_return.complete_controlled_return", omit_draw):
            result = case.run()
        self.assertFalse(result.errors, result.errors)
        self.assertEqual(1, len(result.failures), result.failures)
        self.assertIn("missing payment draw", result.failures[0][1])
