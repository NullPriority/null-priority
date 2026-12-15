"""Role definition children remain attached to the selected self-entry mode."""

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


class EntryRoleChoiceModesTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "entry-role-choice-modes.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "entry-role-choice-mode-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Role choice on entry", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_charming_scoundrel_chooses_modes_and_targets_before_resolving(self):
        for index, mode in enumerate(("mode_1", "mode_2", "mode_3")):
            with self.subTest(mode=mode):
                game = self.session(60367750 + index)
                source = self.add(game.engine, "Charming Scoundrel", zone="hand")
                own = self.add(game.engine, "Grizzly Bears", ref="own-role-bear")
                foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="other-role-bear")
                discard = self.add(game.engine, "Generic Bound Plains", zone="hand", ref="discard-first")
                destroy = self.add(game.engine, "Murder", seat="B", zone="hand")
                self.assert_closed(game, source)
                self.prepare(game, mana={"C": 1, "R": 1})
                game.state.players["B"].mana_pool.update({"C": 1, "B": 2})
                self.checkpoint(game)
                self.cast_for(game, "A", source)
                self.until(game, lambda session: session.state.pending_decision is not None
                           and session.state.pending_decision.kind == "semantic.target")
                decision = game.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]
                self.assertEqual(["mode_1", "mode_2", "mode_3"], decision["legal_modes"])
                targets = [own.ref] if mode == "mode_3" else []
                command = {"action_id": "choose", "modes": [mode], "targets": targets}
                wrong_targets = [foreign.ref] if mode == "mode_3" else [own.ref]
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", {**command, "targets": wrong_targets}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                game = self.replay(game, load=True)
                chosen = game.act("pilot:A", command)
                self.assertTrue(chosen.ok, chosen.summary)
                trigger = game.state.stack[-1]
                self.assertEqual(([mode], targets), (trigger.modes, trigger.targets))
                self.assertFalse(any(card.is_token for card in game.state.cards.values()))
                if mode == "mode_1":
                    top = game.state.players["A"].zones["library"][-1]
                    self.assertEqual("choice.apnap", self.resolve(game).kind)
                    self.assertEqual("library", game.state.cards[top].zone)
                    self.assertEqual("hand", game.state.cards[discard.object_id].zone)
                    game = self.replay(game, load=True)
                    result = game.act("pilot:A", {"action_id": "choose", "cards": [discard.ref]})
                    self.assertTrue(result.ok, result.summary)
                    self.settle(game)
                    self.assertEqual("graveyard", game.state.cards[discard.object_id].zone)
                    self.assertEqual("hand", game.state.cards[top].zone)
                elif mode == "mode_2":
                    self.resolve_top(game)
                    token, = (card for card in game.state.cards.values() if card.is_token)
                    self.assertEqual(("Treasure Token", "A"), (token.printed_name, token.controller))
                else:
                    self.resolve_top(game)
                    role, = (card for card in game.state.cards.values() if card.is_token)
                    self.assertEqual(own.object_id, role.attached_to)
                    self.assertEqual((3, 3), tuple(
                        game.engine._numeric_stat(own.object_id, field) for field in ("power", "toughness")
                    ))
                    before_life = {seat: player.life for seat, player in game.state.players.items()}
                    self.cast_for(game, "B", destroy, [own.ref])
                    self.settle(game)
                    self.assertEqual({seat: life - (seat != "A") for seat, life in before_life.items()},
                                     {seat: player.life for seat, player in game.state.players.items()})
                self.replay(game, load=True)
