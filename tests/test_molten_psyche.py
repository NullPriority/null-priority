import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.redraw_history_damage import CAPABILITY
from quorune.turn_history import drawn_hand_incarnations_this_turn
from scripts.build_test_database import build_fixture_database


class MoltenPsycheTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "molten-psyche.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json", fixtures / "molten-psyche-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Molten Psyche", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_redraw_commits_before_independent_draw_damage_counts(self):
        for metalcraft in (False, True):
            with self.subTest(metalcraft=metalcraft):
                session = self.session(6012033)
                spell = self.add(session.engine, "Molten Psyche", zone="hand")
                earlier = self.add(session.engine, "Think Twice", seat="B", zone="hand")
                self.add(session.engine, "Island", seat="B", ref="molten-draw-blue")
                self.add(session.engine, "Generic Bound Plains", seat="B", ref="molten-draw-generic")
                self.add(session.engine, "Sol Ring")
                self.add(session.engine, "Arcane Signet")
                if metalcraft:
                    self.add(session.engine, "Mind Stone")
                self.assert_closed(session, spell)
                self.prepare(session, mana={"C": 1, "R": 2})
                for seat, count in (("B", 3), ("C", 2), ("D", 0)):
                    refs = list(session.state.players[seat].zones["hand"])
                    if seat == "B":
                        refs.remove(earlier.object_id)
                        refs.insert(0, earlier.object_id)
                    for ref in refs[count:]:
                        session.engine.move_card(ref, "library", log=False)
                self.checkpoint(session)
                self.cast_for(session, "B", earlier)
                self.resolve_top(session)
                self.assertEqual(3, len(session.state.players["B"].zones["hand"]))
                self.cast_for(session, "A", spell)
                session = self.replay(session, load=True)
                self.resolve_top(session)
                totals = tuple(len(drawn_hand_incarnations_this_turn(
                    session.state.turn_history, turn_sequence=session.state.turn_sequence, player=seat,
                )) for seat in "BCD")
                self.assertEqual((4, 2, 0), totals)
                self.assertEqual([3, 2, 0], [len(session.state.players[seat].zones["hand"]) for seat in "BCD"])
                self.assertEqual((36, 38, 40) if metalcraft else (40, 40, 40),
                                 tuple(session.state.players[seat].life for seat in "BCD"))
                self.replay(session, load=True)

    def test_redraw_damage_requires_its_complete_ordered_capability(self):
        record = self.db.by_oracle_id("6f98c1eb-0f52-4d21-a266-e8d52f98c1b3")
        options = {"capability_profile": "commander_review"}
        exact = compile_oracle_card(record, capability_registry=self.registry, **options)
        self.assertEqual("exact", exact.status, exact.material_residuals)
        raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_bytes())
        raw["capabilities"] = [entry for entry in raw["capabilities"] if entry["id"] != CAPABILITY]
        withheld = CapabilityRegistry(raw)
        withheld.mark_evidence_verified(self.registry.evidence_fingerprint)
        denied = compile_oracle_card(record, capability_registry=withheld, **options)
        self.assertNotEqual("exact", denied.status)

    def test_redraw_damage_mutation_that_skips_history_is_killed(self):
        test = type(self)("test_redraw_commits_before_independent_draw_damage_counts")
        with patch("_quorune_rules_native.native_metalcraft_redraw_damage_shares", return_value=[]):
            result = test.run()
        self.assertEqual(1, len(result.failures), result.errors)
        self.assertFalse(result.errors)
