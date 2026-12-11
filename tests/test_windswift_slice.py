import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.excess_damage import BITE_EXCESS_ELF_CAPABILITY
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.committed_quantity_followups import CommittedQuantityFollowup
from scripts.build_test_database import build_fixture_database


class WindswiftSliceTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "windswift-slice.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json", fixtures / "windswift-slice-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Windswift Slice", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_slice_uses_damage_actually_dealt(self):
        for mode, expected in (("ordinary", 6), ("prevention", 2), ("source_leaves", 0)):
            with self.subTest(mode=mode):
                session = self.session(1270410)
                spell = self.add(session.engine, "Windswift Slice", zone="hand")
                source = self.add(session.engine, "Grizzly Bears", ref="slice-damage-source")
                target = self.add(session.engine, "Grizzly Bears", seat="B", ref="slice-damage-recipient")
                source.counters["+1/+1"] = 6
                if mode == "prevention":
                    response = self.add(session.engine, "Mending Hands", seat="B", zone="hand")
                    self.add(session.engine, "Generic Bound Plains", seat="B", ref="slice-prevention-mana")
                elif mode == "source_leaves":
                    response = self.add(session.engine, "Unsummon", seat="B", zone="hand")
                    self.add(session.engine, "Island", seat="B", ref="slice-bounce-mana")
                self.assert_closed(session, spell)
                self.prepare(session, mana={"C": 2, "G": 1})
                self.checkpoint(session)
                self.cast_for(session, "A", spell, [source.ref, target.ref])
                if mode != "ordinary":
                    self.cast_for(session, "B", response, [(target if mode == "prevention" else source).ref])
                    self.resolve_top(session)
                session = self.replay(session, load=True)
                self.resolve_top(session)
                live = [card for card in session.state.cards.values() if card.is_token and card.zone == "battlefield"]
                self.assertEqual(expected, len(live))
                for card in live:
                    self.assertEqual("A", card.controller)
                    self.assertEqual((1, 1), tuple(session.engine._numeric_stat(card.object_id, stat)
                                                    for stat in ("power", "toughness")))
                    _, subtypes, _ = session.engine._type_parts(session.engine._effective_card_data(card)["type_line"])
                    self.assertTrue({"elf", "warrior"} <= set(subtypes))
                self.assertEqual("battlefield" if mode == "source_leaves" else "graveyard",
                                 session.state.cards[target.object_id].zone)
                self.replay(session, load=True)

    def test_slice_requires_its_exact_committed_excess_capability(self):
        record = self.db.by_oracle_id("39ab72e2-04f2-41cc-ae33-4cc564b1542b")
        options = {"capability_profile": "commander_review"}
        exact = compile_oracle_card(record, capability_registry=self.registry, **options)
        self.assertEqual("exact", exact.status, exact.material_residuals)
        raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_bytes())
        raw["capabilities"] = [entry for entry in raw["capabilities"] if entry["id"] != BITE_EXCESS_ELF_CAPABILITY]
        withheld = CapabilityRegistry(raw)
        withheld.mark_evidence_verified(self.registry.evidence_fingerprint)
        result = compile_oracle_card(record, capability_registry=withheld, **options)
        self.assertNotEqual("exact", result.status)

    def test_slice_cannot_replace_committed_excess_with_zero(self):
        test = type(self)("test_slice_uses_damage_actually_dealt")
        with patch("quorune.excess_damage.bite_excess_elf_followup", return_value=CommittedQuantityFollowup(())):
            result = test.run()
        self.assertEqual(2, len(result.failures), result.errors)
        self.assertFalse(result.errors)
