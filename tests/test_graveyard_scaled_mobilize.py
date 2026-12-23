"""Mobilize reads the current creature-card graveyard as its attack resolves."""

import scenario_protocol_fixture as scenario
import tempfile
import unittest
from pathlib import Path

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class GraveyardScaledMobilizeTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="graveyard-scaled-mobilize.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "graveyard-scaled-mobilize-cards.json",
        ),
        deck_name="Graveyard Mobilize",
        commander="Generic Bound Commander",
        land="Generic Bound Plains",
    )

    def test_avenger_uses_live_graveyard_creatures_and_sacrifices_the_actual_warriors(self):
        for remove in (False, True):
            with self.subTest(remove=remove):
                game = self.session(60368100 + remove)
                source = self.add(game.engine, "Avenger of the Fallen")
                source.acquired_control_turn_count = -1
                self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="mobilize-bear-one")
                self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="mobilize-bear-two")
                self.add(game.engine, "Unsummon", zone="graveyard")
                self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard", ref="foreign-bear")
                crypt = self.add(game.engine, "Tormod's Crypt", seat="B")
                scenario.prepare_checkpoint(self, game, source)
                self.attack(game, [(source, "B")])
                self.assertEqual(1, self.trigger_count(game, source))
                if remove:
                    self.priority(game, "B")
                    actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
                    action, = (row for row in actions if row["id"].startswith(f"activate:{crypt.ref}:"))
                    result = game.act("pilot:B", {"action_id": action["id"], "targets": ["A"], "pay": "auto"})
                    self.assertTrue(result.ok, result.summary)
                    self.resolve_top(game)
                    self.assertFalse(game.state.players["A"].zones["graveyard"])
                game = self.replay(game, load=True)
                pending = self.resolve(game)
                if remove:
                    self.assertIsNone(pending)
                    self.assertFalse(any(card.is_token for card in game.state.cards.values()))
                else:
                    self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                    schema = pending.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]
                    refs = schema["legal_refs"]
                    self.assertEqual(2, len(refs))
                    game = self.replay(game, load=True)
                    result = game.act("pilot:A", {"action_id": "choose",
                                                 "attacking": dict(zip(refs, ("B", "C"), strict=True))})
                    self.assertTrue(result.ok, result.summary)
                    self.assertIsNone(self.resolve(game))
                    warriors = [card for card in game.state.cards.values() if card.is_token]
                    self.assertEqual(2, len(warriors))
                    self.assertTrue(all(card.tapped and card.printed_name == "Warrior Token" for card in warriors))
                    self.assertEqual({"B", "C"}, {game.state.combat.attackers[card.object_id] for card in warriors})
                    self.until(game, lambda session: session.state.step == "end_step" and bool(session.state.stack))
                    self.assertIsNone(self.resolve(game))
                    self.assertFalse(any(card.is_token and card.zone == "battlefield" for card in game.state.cards.values()))
                self.replay(game, load=True)
