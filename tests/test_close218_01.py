"""CR 701.60 and 702.171. Designations on a current permanent."""

import unittest

from inherited_composition_fixture import InheritedNativeFixture
from quorune.permanent_designations import apply_suspect_designation
from quorune.record import authoritative_state_hash
from quorune.saddle import SADDLE_OPERATION, apply_saddle_effect, is_saddled
from quorune.suspect_model import SuspectIntent


class DesignationBoundaries218(InheritedNativeFixture, unittest.TestCase):
    def test_suspicion_changes_once_and_is_never_copied(self):
        game = self.session(2180160)
        engine = game.engine
        body = self.add(engine, "Generic Bound Body", ref="suspect-body")
        hand = self.add(engine, "Generic Bound Body", zone="hand", ref="suspect-hand")
        before = dict(engine._copyable_characteristics(body))
        self.assertIsNone(body.suspected_at)
        intent = SuspectIntent("A", body.ref, False)
        self.assertEqual((body.ref,), apply_suspect_designation(engine, intent))
        self.assertIsNotNone(body.suspected_at)
        self.assertEqual(before, engine._copyable_characteristics(body))
        self.assertIn("menace", engine._combat_keywords(body))
        marked = authoritative_state_hash(game.state)
        self.assertEqual((), apply_suspect_designation(engine, intent))
        self.assertEqual(marked, authoritative_state_hash(game.state))
        self.assertEqual((), apply_suspect_designation(
            engine, SuspectIntent("A", hand.ref, False)
        ))
        self.assertIsNone(hand.suspected_at)
        self.assertEqual((body.ref,), apply_suspect_designation(
            engine, SuspectIntent("A", None, True)
        ))
        self.assertIsNone(body.suspected_at)
        self.assertNotIn("menace", engine._combat_keywords(body))
        self.assertEqual((body.ref,), apply_suspect_designation(engine, intent))

    def test_saddled_marker_does_not_change_copiable_values(self):
        game = self.session(2180171)
        engine = game.engine
        body = self.add(engine, "Generic Bound Body", ref="saddle-body")
        before = dict(engine._copyable_characteristics(body))
        self.assertFalse(is_saddled(body))
        self.assertEqual(body.ref, apply_saddle_effect(
            engine, {"card": body.ref}, actor="A", operation=SADDLE_OPERATION,
            reason="Saddle resolved",
        ))
        self.assertTrue(is_saddled(body))
        self.assertEqual(before, engine._copyable_characteristics(body))


class CloakedMorph218(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from common import ROOT
        from scripts.build_test_database import build_fixture_database
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry

        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "cloak-morph.sqlite3"
        cards = ROOT / "tests" / "fixtures"
        build_fixture_database([
            cards / "bound-effect-program-cards.json",
            cards / "morph-partial-card.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Cloak and morph", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_cloaked_elemental_offers_both_prices_only_to_its_controller(self):
        import test_cloak_library_entry as fixtures
        from quorune.rules.morph_actions import build_turn_face_up_offers

        game = self.session(2180158)
        engine = game.engine
        card = self.add(engine, "Brine Elemental", zone="library")
        self.assert_closed(game, card)
        fixtures.CloakLibraryEntryTests.cloak(self, game, card)
        for actor in ("A", "B"):
            game.state.players[actor].mana_pool.update({"U": 2, "C": 5})
        self.assertFalse(build_turn_face_up_offers(engine, "B", card))
        offers = build_turn_face_up_offers(engine, "A", card)
        self.assertEqual({"morph", "cloak"}, {o.to_dict()["method"] for o in offers})
        game.state.players["A"].mana_pool["C"] = 4
        affordable = build_turn_face_up_offers(engine, "A", card)
        self.assertEqual(["cloak"], [o.to_dict()["method"] for o in affordable])
