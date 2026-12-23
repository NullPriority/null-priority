import scenario_protocol_fixture as scenario
import tempfile
import unittest
from pathlib import Path

from common import ROOT
import test_boast_restrictions as helpers
from quorune.carddb import CardDatabase
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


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
        path = Path(temp.name) / "threshold.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures" / name for name in (
            "bound-effect-program-cards.json", "boast-restriction-cards.json", "precons-wave5-cards.json",
        )], path)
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
