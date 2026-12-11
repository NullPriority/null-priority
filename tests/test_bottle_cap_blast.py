import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.excess_damage import PERMANENT_EXCESS_TREASURE_CAPABILITY
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.committed_quantity_followups import CommittedQuantityFollowup
from scripts.build_test_database import build_fixture_database


class BottleCapBlastTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "bottle-cap-blast.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json", fixtures / "bottle-cap-blast-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Bottle-Cap Blast", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_blast_uses_only_the_actual_permanent_excess(self):
        for kind, expected in (("creature", 3), ("planeswalker", 2), ("player", 0), ("prevented", 0)):
            with self.subTest(kind=kind):
                session = self.session(12010171)
                spell = self.add(session.engine, "Bottle-Cap Blast", zone="hand")
                if kind == "planeswalker":
                    target = self.add(session.engine, "Jace Beleren", seat="B")
                    target.counters["loyalty"] = 3
                    target.annotations["loyalty_initialized"] = True
                else:
                    target = self.add(session.engine, "Grizzly Bears", seat="B", ref="blast-recipient")
                if kind == "prevented":
                    protection = self.add(session.engine, "Mending Hands", seat="B", zone="hand")
                    self.add(session.engine, "Generic Bound Plains", seat="B", ref="blast-prevention-mana")
                self.assert_closed(session, spell)
                self.prepare(session, mana={"C": 6, "R": 1})
                self.checkpoint(session)
                self.cast_for(session, "A", spell, ["B" if kind == "player" else target.ref])
                if kind == "prevented":
                    self.cast_for(session, "B", protection, [target.ref])
                    self.resolve_top(session)
                session = self.replay(session, load=True)
                self.resolve_top(session)
                treasures = [card for card in session.state.cards.values()
                             if card.zone == "battlefield" and card.is_token]
                self.assertEqual(expected, len(treasures))
                self.assertTrue(all(card.printed_name == "Treasure Token" and card.tapped and card.controller == "A"
                                    for card in treasures))
                actual = session.state.cards[target.object_id]
                if kind == "prevented":
                    self.assertEqual(("battlefield", 1), (actual.zone, actual.marked_damage))
                elif kind == "player":
                    self.assertEqual(35, session.state.players["B"].life)
                    self.assertEqual("battlefield", actual.zone)
                else:
                    self.assertEqual("graveyard", actual.zone)
                self.replay(session, load=True)

    def test_blast_requires_the_exact_permanent_excess_capability(self):
        source = self.db.by_oracle_id("e9c78601-4bec-4d16-8fd9-88c6053bd9c4")
        options = {"capability_profile": "commander_review"}
        exact = compile_oracle_card(source, capability_registry=self.registry, **options)
        self.assertEqual("exact", exact.status, exact.material_residuals)
        raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_bytes())
        raw["capabilities"] = [item for item in raw["capabilities"] if item["id"] != PERMANENT_EXCESS_TREASURE_CAPABILITY]
        withheld = CapabilityRegistry(raw)
        withheld.mark_evidence_verified(self.registry.evidence_fingerprint)
        result = compile_oracle_card(source, capability_registry=withheld, **options)
        self.assertNotEqual("exact", result.status)

    def test_blast_missing_committed_treasures_is_detected(self):
        test = type(self)("test_blast_uses_only_the_actual_permanent_excess")
        with patch("quorune.excess_damage.permanent_excess_treasure_followup", return_value=CommittedQuantityFollowup(())):
            result = test.run()
        self.assertEqual(2, len(result.failures), result.errors)
        self.assertFalse(result.errors)
