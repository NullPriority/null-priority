import json
import scenario_protocol_fixture as scenario
import tempfile
import unittest
from pathlib import Path

from common import ROOT
import test_boast_restrictions as helpers
from quorune.carddb import CardDatabase
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


_TOXIC_STENCH_RECORD = {
    "oracle_id": "9c3be33b-0be9-49ec-8160-898cbcab8814",
    "name": "Toxic Stench",
    "mana_cost": "{1}{B}",
    "cmc": 2.0,
    "type_line": "Instant",
    "oracle_text": "Target nonblack creature gets -1/-1 until end of turn.\nThreshold \u2014 If there are seven or more cards in your graveyard, instead destroy that creature. It can't be regenerated.",
    "power": None,
    "toughness": None,
    "loyalty": None,
    "defense": None,
    "colors": ["B"],
    "color_identity": ["B"],
    "keywords": ["Threshold"],
    "produced_mana": [],
    "layout": "normal",
    "released_at": "2002-05-27",
    "legalities": {
        "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal",
        "competitivebrawl": "not_legal", "duel": "legal", "future": "not_legal",
        "gladiator": "not_legal", "historic": "not_legal", "legacy": "legal",
        "modern": "not_legal", "oathbreaker": "legal", "oldschool": "not_legal",
        "pauper": "legal", "paupercommander": "legal", "penny": "legal",
        "pioneer": "not_legal", "predh": "legal", "premodern": "legal",
        "standard": "not_legal", "standardbrawl": "not_legal", "timeless": "not_legal",
        "tlr": "legal", "vintage": "legal",
    },
}

_RANCID_EARTH_RECORD = {
    "oracle_id": "c1972a20-5308-4ee4-b234-751b805d30e4",
    "name": "Rancid Earth",
    "mana_cost": "{1}{B}{B}",
    "cmc": 3.0,
    "type_line": "Sorcery",
    "oracle_text": "Destroy target land.\nThreshold \u2014 If there are seven or more cards in your graveyard, instead destroy that land and Rancid Earth deals 1 damage to each creature and each player.",
    "power": None,
    "toughness": None,
    "loyalty": None,
    "defense": None,
    "colors": ["B"],
    "color_identity": ["B"],
    "keywords": ["Threshold"],
    "produced_mana": [],
    "layout": "normal",
    "released_at": "2002-02-04",
    "legalities": {
        "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal",
        "competitivebrawl": "not_legal", "duel": "legal", "future": "not_legal",
        "gladiator": "not_legal", "historic": "not_legal", "legacy": "legal",
        "modern": "not_legal", "oathbreaker": "legal", "oldschool": "not_legal",
        "pauper": "legal", "paupercommander": "legal", "penny": "not_legal",
        "pioneer": "not_legal", "predh": "legal", "premodern": "legal",
        "standard": "not_legal", "standardbrawl": "not_legal", "timeless": "not_legal",
        "tlr": "legal", "vintage": "legal",
    },
}

_KAMAHLS_SLEDGE_RECORD = {
    "oracle_id": "defa9b92-4b54-4b00-852e-6c5ec4015643",
    "name": "Kamahl's Sledge",
    "mana_cost": "{5}{R}{R}",
    "cmc": 7.0,
    "type_line": "Sorcery",
    "oracle_text": "Kamahl's Sledge deals 4 damage to target creature.\nThreshold \u2014 If there are seven or more cards in your graveyard, instead Kamahl's Sledge deals 4 damage to that creature and 4 damage to that creature's controller.",
    "power": None,
    "toughness": None,
    "loyalty": None,
    "defense": None,
    "colors": ["R"],
    "color_identity": ["R"],
    "keywords": ["Threshold"],
    "produced_mana": [],
    "layout": "normal",
    "released_at": "2002-02-04",
    "legalities": {
        "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal",
        "competitivebrawl": "not_legal", "duel": "legal", "future": "not_legal",
        "gladiator": "not_legal", "historic": "not_legal", "legacy": "legal",
        "modern": "not_legal", "oathbreaker": "legal", "oldschool": "not_legal",
        "pauper": "legal", "paupercommander": "legal", "penny": "not_legal",
        "pioneer": "not_legal", "predh": "legal", "premodern": "legal",
        "standard": "not_legal", "standardbrawl": "not_legal", "timeless": "not_legal",
        "tlr": "legal", "vintage": "legal",
    },
}

_LIGHTNING_SURGE_RECORD = {
    "oracle_id": "dc55e69e-e1b8-4129-902c-c71bcb952418",
    "name": "Lightning Surge",
    "mana_cost": "{3}{R}{R}",
    "cmc": 5.0,
    "type_line": "Sorcery",
    "oracle_text": "Lightning Surge deals 4 damage to any target.\nThreshold \u2014 If there are seven or more cards in your graveyard, instead Lightning Surge deals 6 damage to that permanent or player and the damage can't be prevented.\nFlashback {5}{R}{R} (You may cast this card from your graveyard for its flashback cost. Then exile it.)",
    "power": None,
    "toughness": None,
    "loyalty": None,
    "defense": None,
    "colors": ["R"],
    "color_identity": ["R"],
    "keywords": ["Threshold", "Flashback"],
    "produced_mana": [],
    "layout": "normal",
    "released_at": "2002-05-27",
    "legalities": {
        "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal",
        "competitivebrawl": "not_legal", "duel": "legal", "future": "not_legal",
        "gladiator": "not_legal", "historic": "not_legal", "legacy": "legal",
        "modern": "not_legal", "oathbreaker": "legal", "oldschool": "not_legal",
        "pauper": "not_legal", "paupercommander": "not_legal", "penny": "legal",
        "pioneer": "not_legal", "predh": "legal", "premodern": "legal",
        "standard": "not_legal", "standardbrawl": "not_legal", "timeless": "not_legal",
        "tlr": "legal", "vintage": "legal",
    },
}


class ThresholdDestructionTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = helpers.BoastRestrictionTests.session
    add = helpers.BoastRestrictionTests.add
    checkpoint = helpers.BoastRestrictionTests.checkpoint
    replay = helpers.BoastRestrictionTests.replay
    resolve = helpers.BoastRestrictionTests.resolve
    prepare = helpers.BoastRestrictionTests.prepare
    cast = helpers.BoastRestrictionTests.cast
    assert_closed = helpers.BoastRestrictionTests.assert_closed

    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        extra_fixture = Path(temp.name) / "threshold-extra-cards.json"
        extra_fixture.write_text(json.dumps({
            "schema_version": 1,
            "fixture_kind": "threshold-destruction-extra-cards",
            "cards": [_TOXIC_STENCH_RECORD, _RANCID_EARTH_RECORD, _KAMAHLS_SLEDGE_RECORD, _LIGHTNING_SURGE_RECORD],
            "rulings": [],
        }), encoding="utf-8")
        path = Path(temp.name) / "threshold.sqlite3"
        build_fixture_database([
            *(ROOT / "tests/fixtures" / name for name in (
                "bound-effect-program-cards.json", "boast-restriction-cards.json", "precons-wave5-cards.json",
            )),
            extra_fixture,
        ], path)
        cls.db = CardDatabase(path)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        cls.deck = helpers.DeckDefinition("Threshold", [
            helpers.DeckEntry("Generic Bound Commander", 1, "commander"),
            helpers.DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_threshold_before_destruction(self):
        for count, expected in ((6, 0), (7, 2)):
            with self.subTest(count=count):
                session = self.session(760210 + count)
                spell = self.add(session.engine, "Kirtar's Wrath", zone="hand", ref="wrath")
                self.assert_closed(session, spell)
                for i in range(count):
                    self.add(session.engine, "Generic Bound Plains", zone="graveyard", ref=f"dead{i}")
                victims = [self.add(session.engine, "Grizzly Bears", seat=s, ref="bear" + s)
                           for s in ("A", "B")]
                scenario.prepare_checkpoint(self, session, mana={"W": 6})
                self.cast(session, "A", spell)
                self.assertIsNone(self.resolve(session))
                for victim in victims:
                    self.assertEqual("graveyard", session.state.cards[victim.object_id].zone)
                spirits = [c for c in session.state.cards.values() if c.zone == "battlefield"
                           and "Spirit" in c.printed_name and c.controller == "A"]
                self.assertEqual(expected, len(spirits))
                for spirit in spirits:
                    data = session.engine._effective_card_data(spirit)
                    self.assertIn("Flying", data["keywords"])
                    self.assertEqual(("1", "1"), (str(data["power"]), str(data["toughness"])))
                    self.assertEqual(["W"], list(data["colors"]))
                self.assertEqual("graveyard", session.state.cards[spell.object_id].zone)
                self.replay(session, load=True)

    def test_toxic_stench_threshold_stat_mod_vs_destroy_no_regen(self):
        for count, expected_zone, expected_pt in ((6, "battlefield", ("1", "1")), (7, "graveyard", None)):
            with self.subTest(count=count):
                session = self.session(760230 + count)
                spell = self.add(session.engine, "Toxic Stench", zone="hand", ref="stench")
                self.assert_closed(session, spell)
                for i in range(count):
                    self.add(session.engine, "Generic Bound Plains", zone="graveyard", ref=f"dead{i}")
                victim = self.add(session.engine, "Grizzly Bears", seat="B", ref="victim")
                if count == 7:
                    victim.regeneration_shields = 1
                scenario.prepare_checkpoint(self, session, mana={"B": 1, "C": 1})
                self.cast(session, "A", spell, [victim.ref])
                self.assertIsNone(self.resolve(session))
                current = session.state.cards[victim.object_id]
                self.assertEqual(expected_zone, current.zone)
                if expected_pt is not None:
                    data = session.engine._effective_card_data(current)
                    self.assertEqual(expected_pt, (str(data["power"]), str(data["toughness"])))
                self.replay(session, load=True)

    def test_rancid_earth_threshold_land_destroy_and_sweep(self):
        for count, expected_life, expected_damage in ((6, 40, 0), (7, 39, 1)):
            with self.subTest(count=count):
                session = self.session(760250 + count)
                spell = self.add(session.engine, "Rancid Earth", zone="hand", ref="rancid")
                self.assert_closed(session, spell)
                for i in range(count):
                    self.add(session.engine, "Generic Bound Plains", zone="graveyard", ref=f"dead{i}")
                land = self.add(session.engine, "Generic Bound Plains", seat="B", ref="target-land")
                bear = self.add(session.engine, "Grizzly Bears", seat="B", ref="sweep-bear")
                scenario.prepare_checkpoint(self, session, mana={"B": 2, "C": 1})
                self.cast(session, "A", spell, [land.ref])
                self.assertIsNone(self.resolve(session))
                self.assertEqual("graveyard", session.state.cards[land.object_id].zone)
                self.assertEqual(expected_life, session.state.players["A"].life)
                self.assertEqual(expected_life, session.state.players["B"].life)
                self.assertEqual(expected_damage, session.state.cards[bear.object_id].marked_damage)
                self.replay(session, load=True)

    def test_kamahls_sledge_threshold_creature_and_controller_damage(self):
        for count, expected_controller_life in ((6, 40), (7, 36)):
            with self.subTest(count=count):
                session = self.session(760270 + count)
                spell = self.add(session.engine, "Kamahl's Sledge", zone="hand", ref="sledge")
                self.assert_closed(session, spell)
                for i in range(count):
                    self.add(session.engine, "Generic Bound Plains", zone="graveyard", ref=f"dead{i}")
                body = self.add(session.engine, "Generic Bound Body", seat="B", ref="sledge-body")
                scenario.prepare_checkpoint(self, session, mana={"R": 2, "C": 5})
                self.cast(session, "A", spell, [body.ref])
                self.assertIsNone(self.resolve(session))
                self.assertEqual(4, session.state.cards[body.object_id].marked_damage)
                self.assertEqual(expected_controller_life, session.state.players["B"].life)
                self.assertEqual(40, session.state.players["A"].life)
                self.replay(session, load=True)

    def test_lightning_surge_threshold_unpreventable_damage(self):
        from quorune.damage_modifier_state import (
            DamageModifierDuration, DamagePreventionShield, DamageSubject, PreventionMode,
        )

        for count, expected_life in ((6, 40), (7, 34)):
            with self.subTest(count=count):
                session = self.session(760290 + count)
                spell = self.add(session.engine, "Lightning Surge", zone="hand", ref="surge")
                self.assert_closed(session, spell)
                for i in range(count):
                    self.add(session.engine, "Generic Bound Plains", zone="graveyard", ref=f"dead{i}")
                session.state.damage_prevention_shields.append(DamagePreventionShield(
                    shield_id=f"surge-shield-{count}",
                    source_id=f"effect:surge-shield-{count}",
                    controller="B",
                    subject=DamageSubject(ref="B", kind="player", controller="B"),
                    mode=PreventionMode.AMOUNT,
                    remaining=6,
                    duration=DamageModifierDuration.UNTIL_END_OF_TURN,
                    created_turn_sequence=session.state.turn_sequence,
                    label="Fixture prevention shield",
                ))
                scenario.prepare_checkpoint(self, session, mana={"R": 2, "C": 3})
                self.cast(session, "A", spell, ["B"])
                self.assertIsNone(self.resolve(session))
                self.assertEqual(expected_life, session.state.players["B"].life)
                self.replay(session, load=True)
