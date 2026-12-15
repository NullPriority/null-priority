"""Pirate triggers spend only the announced mode and its legal targets."""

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


class PirateAttackModeChoicesTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "pirate-attack-mode-choice.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "pirate-attack-mode-choice-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Pirate attack modes", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_breeches_chooses_each_mode_once_and_announces_only_its_target(self):
        game = self.session(60367840)
        source = self.add(game.engine, "Breeches, Eager Pillager")
        pirates = [self.add(game.engine, "Goblin Trailblazer", ref=f"pirate-{index}") for index in range(3)]
        for card in (source, *pirates):
            card.acquired_control_turn_count = -1
        restricted = self.add(game.engine, "Grizzly Bears", seat="B", ref="target-blocker")
        allowed = self.add(game.engine, "Grizzly Bears", seat="B", ref="other-blocker")
        self.assert_closed(game, source)
        self.prepare(game)
        self.checkpoint(game)
        exile_id = game.state.players["A"].zones["library"][-1]
        self.attack(game, [(card, "B") for card in (source, *pirates)])
        cases = [
            ("mode_2", ["mode_1", "mode_2", "mode_3"], [restricted.ref]),
            ("mode_1", ["mode_1", "mode_3"], []),
            ("mode_3", ["mode_3"], []),
        ]
        for selected, available, targets in cases:
            self.assertEqual("semantic.target", game.state.pending_decision.kind)
            self.assertEqual(["pilot:A"], game.pending_principals())
            decision = game.packet("pilot:A", full=True)["decision"]
            self.assertEqual(available, decision["ctx"]["target_schema"]["legal_modes"])
            self.assertFalse(any(card.is_token for card in game.state.cards.values()))
            before = authoritative_state_hash(game.state)
            inadmissible = {"modes": ["mode_2"],
                            "targets": [] if "mode_2" in available else [restricted.ref]}
            self.assertFalse(game.act("pilot:A", {"action_id": "choose", **inadmissible}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
            game = self.replay(game, load=True)
            chosen = game.act("pilot:A", {"action_id": "choose", "modes": [selected], "targets": targets})
            self.assertTrue(chosen.ok, chosen.summary)
        self.assertEqual("priority", game.state.pending_decision.kind)
        self.assertEqual(3, self.trigger_count(game, source))
        targeted, = [item for item in game.state.stack if item.targets]
        self.assertEqual((["mode_2"], [restricted.ref]), (targeted.modes, targeted.targets))

        self.assertIsNone(self.resolve(game))
        treasure, = [card for card in game.state.cards.values() if card.is_token]
        self.assertEqual(("Treasure Token", "A"), (treasure.printed_name, treasure.controller))
        self.assertEqual("exile", game.state.cards[exile_id].zone)
        self.until(game, lambda session: session.state.pending_decision is not None
                   and session.state.pending_decision.kind == "combat.blockers")
        blocks = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal_blocks"]
        self.assertIn(source.ref, blocks[allowed.ref])
        self.assertNotIn(source.ref, blocks.get(restricted.ref, []))
        self.until(game, lambda session: session.state.phase == "postcombat_main"
                   and session.state.pending_decision is not None
                   and session.state.pending_decision.kind == "priority")
        self.priority(game, "A")
        ref = game.state.cards[exile_id].ref
        played = game.act("pilot:A", {"action_id": f"play-land:{ref}"})
        self.assertTrue(played.ok, played.summary)
        self.assertEqual("battlefield", game.state.cards[exile_id].zone)
        self.replay(game, load=True)
