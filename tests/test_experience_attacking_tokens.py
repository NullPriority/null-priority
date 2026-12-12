"""Player experience is measured after the attack trigger puts on its counter."""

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


class ExperienceAttackingTokensTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "experience-attacking-tokens.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "experience-attacking-token-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Experience attackers", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_otharri_counts_player_experience_after_its_attack_and_assigns_each_rebel(self):
        game = self.session(60363242)
        source = self.add(game.engine, "Otharri, Suns' Glory")
        source.acquired_control_turn_count = -1
        game.state.players["A"].counters["experience"] = 1
        game.state.players["B"].counters["experience"] = 4
        self.assert_closed(game, source)
        self.prepare(game)
        self.checkpoint(game)

        self.attack(game, [(source, "B")])
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        self.assertEqual(2, game.state.players["A"].counters["experience"])
        context = game.packet("pilot:A", full=True)["decision"]["ctx"]
        refs = context["legal_actions"][0]["choice_schema"]["legal_refs"]
        self.assertEqual(2, len(refs))
        self.assertLessEqual({"B", "C"}, set(context["destinations"]))
        command = {"action_id": "choose", "attacking": dict(zip(refs, ("B", "C"), strict=True))}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

        game = self.replay(game, load=True)
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        tokens = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertEqual(2, len(tokens))
        self.assertTrue(all(card.controller == "A" and card.tapped for card in tokens))
        self.assertTrue(all("rebel" in game.engine._type_parts(
            game.engine._effective_card_data(card)["type_line"],
        )[1] for card in tokens))
        self.assertEqual({"B", "C"}, {game.state.combat.attackers[card.object_id] for card in tokens})
        self.assertEqual(4, game.state.players["B"].counters["experience"])
        self.replay(game, load=True)
