"""Exercise the two reviewed scope producers through actual decisions."""
import scenario_protocol_fixture as scenario
import json
import unittest
from unittest.mock import patch

from quorune.record import authoritative_state_hash
from quorune.rules.resolved_land_name import DESIGNATION_FIELD


class IntegratedNames(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import test_entry_card_name_static_restrictions as entry
        import test_announced_mana_value_targets as land

        class Entry(entry.EntryCardNameStaticRestrictionsTests):
            pass

        class Land(land.AuthenticatedCounterActivationTests):
            pass

        # Share only input catalog rows. Compile each original source normally.
        build = entry.build_fixture_database
        catalogs = []

        def entry_catalog(paths, database):
            meld = database.with_name("hanweir.json")
            cards = [
                ("Hanweir Battlements", "Land"),
                ("Hanweir Garrison", "Creature — Human Soldier"),
                ("Hanweir, the Writhing Township", "Legendary Creature — Eldrazi Ooze"),
            ]
            meld.write_text(json.dumps({
                "schema_version": 1, "rulings": [],
                "cards": [dict(oracle_id=f"hanweir-{i}", layout="meld", name=name, type_line=line)
                          for i, (name, line) in enumerate(cards)],
            }), encoding="utf-8")
            catalogs.extend([paths[-1], meld])
            return build([*paths, meld], database)

        with patch.object(entry, "build_fixture_database", entry_catalog):
            Entry.setUpClass()
        cls.addClassCleanup(Entry.tearDownClass)
        with patch.object(land, "build_fixture_database",
                          lambda paths, database: build([*paths, *catalogs], database)):
            Land.setUpClass()
        cls.addClassCleanup(Land.tearDownClass)
        cls.entry, cls.land = Entry(), Land()

    def check_scopes(self, seed, name):
        e = self.entry
        game = e.session(seed)
        source = e.add(game.engine, "Meddling Mage", zone="hand")
        e.assert_closed(game, source)
        e.prepare(game, mana={"W": 1, "U": 1})
        e.checkpoint(game)
        e.cast_for(game, "A", source)
        game = e.choose_name(game, source, name, nonland=True, submitted=name.lower())
        restored = e.replay(game, load=True)
        self.assertEqual(name, restored.state.cards[source.object_id].annotations["chosen_name"])

        land = self.land
        game = land.session(seed + 100)
        source = land.add(game.engine, land.HAMLET, zone="hand")
        land.prepare(game, mana={})
        land.assert_closed(game, source)
        land.checkpoint(game)
        played = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": f"play-land:{source.ref}"})
        self.assertEqual("semantic.choice", land.resolve(game).kind)
        game = land.replay(game, load=True)
        command = {"action_id": "choose", "card_name": "hanweir battlements"}
        before = authoritative_state_hash(game.state)
        land.reject_unchanged(game, "B", command)
        land.reject_unchanged(game, "A", dict(command, card_name=name))
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertIsNone(land.resolve(game))
        restored = land.replay(game, load=True)
        fact = restored.state.cards[source.object_id].annotations[DESIGNATION_FIELD]
        self.assertEqual(["Hanweir Battlements"], list(fact["names"]))

    def test_repair279_integrated_names_IntegratedNames_flip(self):
        self.check_scopes(27951, "Stabwhisker the Odious")

    def test_repair279_integrated_names_IntegratedNames_meld(self):
        self.check_scopes(27952, "Hanweir, the Writhing Township")

    def test_repair279_integrated_names_IntegratedNames_insets(self):
        for i, name in enumerate(("Zoological Study", "Charring Bite", "Pest Friend")):
            with self.subTest(name=name):
                self.check_scopes(27953 + i, name)
