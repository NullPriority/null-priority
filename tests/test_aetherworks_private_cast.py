"""Aetherworks earns its sixth energy and uses the original private cast and random remainder."""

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
from quorune.rules.revealed_library_cast import ENERGY_LOOK_CAPABILITY
from scripts.build_test_database import build_fixture_database


CARD = "Aetherworks Marvel"


class AetherworksPrivateCastTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "aetherworks-private-cast.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/aetherworks-private-cast-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Six energy look", [DeckEntry(commander, 1, "commander"),
                                                      DeckEntry("Plains", 30)], [commander])

    def test_pinned_native_look_and_graveyard_trigger_in_each_supported_profile(self):
        record = self.db.lookup(CARD, fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertEqual({"permanent.graveyard", "activate"}, {node.event for node in ir.faces[0].nodes})
                activation, = [node for node in ir.faces[0].nodes if node.event == "activate"]
                self.assertIn(ENERGY_LOOK_CAPABILITY, activation.capability_dependencies)
                with patch("quorune.native_rules.native.native_energy_top_six_free_cast_text", return_value=False):
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_controller_death_pays_actual_six_energy_for_private_free_cast_and_random_remainder(self):
        for choice in ("cast", "decline"):
            with self.subTest(choice=choice):
                game = self.session(62948700 + int(choice == "cast"))
                source = self.add(game.engine, CARD, ref="marvel-original")
                creature = self.add(game.engine, "Grizzly Bears", ref="marvel-energy-creature")
                kill = self.add(game.engine, "Murder", zone="hand", seat="B", ref="marvel-removal")
                beyond = self.add(game.engine, "Grizzly Bears", zone="library", ref="marvel-hidden-seventh")
                lands = [self.add(game.engine, "Plains", zone="library", ref=f"marvel-private-plains-{index}")
                         for index in range(5)]
                spell = self.add(game.engine, "Colossal Dreadmaw", zone="library", ref="marvel-top-spell")
                self.assert_closed(game, source)
                self.prepare(game)
                game.state.players["A"].energy = 5
                game.state.players["B"].mana_pool.update({"C": 1, "B": 2})
                self.checkpoint(game)

                self.cast_for(game, "B", kill, [creature.ref])
                self.assertIsNone(self.resolve(game))
                self.assertEqual(6, game.state.players["A"].energy)
                self.priority(game, "A")
                rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                action, = [row for row in rows if row["id"].startswith(f"activate:{source.ref}:")]
                activation = game.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
                self.assertTrue(activation.ok, activation.summary)
                self.assertEqual(0, game.state.players["A"].energy)
                self.assertTrue(game.state.cards[source.object_id].tapped)
                original = tuple(game.state.players["A"].zones["library"])
                pending = self.resolve(game)
                self.assertIsNotNone(pending)
                self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                context = game.packet("pilot:A", full=True)["decision"]["ctx"]
                private = context.get("context", context)
                self.assertEqual({card.ref for card in (*lands, spell)}, {row["id"] for row in private["objects"]})
                option, = private["cast_options"]
                self.assertEqual(spell.ref, option["card"])
                for seat in "BCD":
                    public = json.dumps(game.packet("pilot:" + seat, full=True))
                    self.assertTrue(all(card.ref not in public for card in (*lands, spell)))
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", {"action_id": "choose", "choice": "cast",
                                                     "cast": {"card": beyond.ref, "cost_option": option["id"]}}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                game = self.replay(game, load=True)
                command = {"action_id": "choose", "choice": choice}
                if choice == "cast":
                    command["cast"] = {"card": spell.ref, "cost_option": option["id"], "pay": "auto"}
                outcome = game.act("pilot:A", command)
                self.assertTrue(outcome.ok, outcome.summary)
                remainder = lands if choice == "cast" else [*lands, spell]
                library = tuple(game.state.players["A"].zones["library"])
                self.assertEqual({card.object_id for card in remainder}, set(library[:len(remainder)]))
                self.assertEqual(original[:-6], library[len(remainder):])
                if choice == "cast":
                    item, = [row for row in game.state.stack if row.card_object_id == spell.object_id]
                    self.assertEqual("library", item.context["cast_origin"])
                    self.resolve_top(game)
                self.assertEqual("battlefield" if choice == "cast" else "library", game.state.cards[spell.object_id].zone)
                self.replay(game, load=True)
