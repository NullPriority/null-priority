"""Forgotten Creation offers a private, result-bound controller hand redraw."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class OptionalControllerHandRedrawTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "optional-controller-hand-redraw.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/optional-controller-hand-redraw-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Controller hand redraw", [DeckEntry(commander, 1, "commander"),
                                                              DeckEntry("Plains", 30)], [commander])

    def test_exact_native_upkeep_optional_hand_redraw(self):
        record = self.db.lookup("Forgotten Creation", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = [node for node in ir.faces[0].nodes if node.kind == "triggered_ability"]
        self.assertEqual(("step.begin", "offer_optional_effect"), (trigger.event, trigger.effects[0]["op"]))
        self.assertIn("zone.discard.whole_hand_result", trigger.capability_dependencies)
        with patch("quorune.native_rules.native.native_optional_controller_whole_hand_redraw_text", return_value=False):
            self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_accepted_upkeep_redraw_commits_actual_cards_and_declining_keeps_them_private(self):
        for choice in ("apply", "decline"):
            with self.subTest(choice=choice):
                game = self.session(62947800 + int(choice == "apply"))
                source = self.add(game.engine, "Forgotten Creation", ref="redraw-upkeep-source")
                for object_id in tuple(game.state.players["A"].zones["hand"]):
                    game.engine.move_card(object_id, "library", log=False)
                hand = [self.add(game.engine, "Grizzly Bears", zone="hand", ref="redraw-old-creature"),
                        self.add(game.engine, "Plains", zone="hand", ref="redraw-old-land")]
                draws = [self.add(game.engine, "Mountain", zone="library", ref="redraw-next-mountain"),
                         self.add(game.engine, "Plains", zone="library", ref="redraw-next-plains")]
                untouched = self.add(game.engine, "Mountain", zone="hand", seat="B", ref="redraw-foreign")
                preceding = game.state.turn_order[game.state.turn_order.index("A") - 1]
                game.state.last_normal_turn_player = preceding
                self.assert_closed(game, source)
                self.prepare(game, actor=preceding, active=preceding)
                self.checkpoint(game)
                self.until(game, lambda current: current.state.active_player == "A" and current.state.step == "upkeep")
                decision = self.resolve(game)
                self.assertIsNotNone(decision)
                self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
                for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                    view = json.dumps(game.packet(viewer, full=True))
                    self.assertTrue(all(card.ref not in view for card in (*hand, *draws)))
                command = {"action_id": "choose", "choice": choice}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:B", command).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                game = self.replay(game, load=True)
                result = game.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                zones = {card.object_id: game.state.cards[card.object_id].zone for card in (*hand, *draws, untouched)}
                self.assertEqual("hand", zones[untouched.object_id])
                self.assertEqual({"graveyard" if choice == "apply" else "hand"}, {zones[card.object_id] for card in hand})
                self.assertEqual({"hand" if choice == "apply" else "library"}, {zones[card.object_id] for card in draws})
                self.replay(game, load=True)
