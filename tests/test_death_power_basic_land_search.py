"""Rampant Rejuvenator searches privately using signed source-death power."""

from dataclasses import replace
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
from quorune.rules.query_bound_library_search import SOURCE_DEATH_POWER_SEARCH_CAPABILITY
from scripts.build_test_database import build_fixture_database


class DeathPowerBasicLandSearchTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "death-power-basic-land-search.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/death-power-basic-land-search-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Death power search", [DeckEntry(commander, 1, "commander"),
                                                          DeckEntry("Plains", 30)], [commander])

    def test_native_exact_death_search_in_all_supported_profiles(self):
        record = self.db.lookup("Rampant Rejuvenator", fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node, = [node for node in ir.faces[0].nodes if node.kind == "triggered_ability"]
                self.assertIn(SOURCE_DEATH_POWER_SEARCH_CAPABILITY, node.capability_dependencies)
                mutant = replace(record, oracle_text=record.oracle_text.replace("creature's power", "creature's toughness"))
                self.assertNotEqual("exact", compile_oracle_card(mutant, **options).status)
                with patch("quorune.native_rules.native.native_source_death_power_basic_land_search_text", return_value=False):
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_actual_buffed_death_freezes_the_private_maximum_and_puts_basics_in_untapped(self):
        game = self.session(62947300)
        source = self.add(game.engine, "Rampant Rejuvenator", zone="hand", ref="death-search-source")
        growth = self.add(game.engine, "Giant Growth", zone="hand", ref="death-search-growth")
        destroy = self.add(game.engine, "Murder", seat="B", zone="hand", ref="death-search-removal")
        lands = [self.add(game.engine, "Plains", zone="library", ref=f"death-search-basic-{index}")
                 for index in range(6)]
        creature = self.add(game.engine, "Grizzly Bears", zone="library", ref="death-search-nonland")
        for card in (source, growth, destroy):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 3, "G": 2})
        game.state.players["B"].mana_pool.update({"C": 1, "B": 2})
        self.checkpoint(game)
        opening = self.action(game, "A", source)
        cast = game.act("pilot:A", {"action_id": opening["id"], "pay": "manual",
                                     "payment": {"C": 3, "G": 1}})
        self.assertTrue(cast.ok, cast.summary)
        self.resolve_top(game)
        self.assertEqual(2, game.engine._numeric_stat(source.object_id, "power"))
        self.cast(game, "A", growth, [source.ref])
        self.resolve_top(game)
        self.assertEqual(5, game.engine._numeric_stat(source.object_id, "power"))
        self.cast_for(game, "B", destroy, [source.ref])
        pending = self.resolve(game)
        self.assertIsNotNone(pending)
        self.assertEqual(("semantic.search", ["A"]), (pending.kind, pending.actors))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        schema = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal_actions"][0]["choice_schema"]
        self.assertEqual((0, 5), (schema["minimum"], schema["maximum"]))
        self.assertTrue(all(land.ref in schema["legal_refs"] for land in lands))
        self.assertNotIn(creature.ref, schema["legal_refs"])
        for actor in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = json.dumps(game.packet(actor, full=True))
            self.assertTrue(all(land.ref not in packet for land in lands))
        before = authoritative_state_hash(game.state)
        for actor, refs in (("pilot:A", [land.ref for land in lands]), ("pilot:A", [creature.ref]),
                            ("pilot:B", [lands[0].ref])):
            self.assertFalse(game.act(actor, {"action_id": "choose", "search_cards": refs}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))

        game = self.replay(game, load=True)
        shuffles = game.state.players["A"].stats.get("shuffle_count", 0)
        result = game.act("pilot:A", {"action_id": "choose", "search_cards": [land.ref for land in lands[:5]]})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        for land in lands[:5]:
            entered = game.state.cards[land.object_id]
            self.assertEqual(("battlefield", False), (entered.zone, entered.tapped))
        self.assertEqual("library", game.state.cards[lands[-1].object_id].zone)
        self.assertEqual(shuffles + 1, game.state.players["A"].stats.get("shuffle_count", 0))
        self.replay(game, load=True)
