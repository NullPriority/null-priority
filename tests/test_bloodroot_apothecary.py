"""The opponent who sacrifices a noncreature token gets fixed poison counters."""

from dataclasses import replace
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
from quorune.rules.event_player_result_shapes import SACRIFICED_NONCREATURE_TOKEN_POISON_CAPABILITY
from scripts.build_test_database import build_fixture_database


class BloodrootApothecaryTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "bloodroot.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json", fixtures / "bloodroot-apothecary-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Bloodroot", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def treasure(self, session, seat):
        token, = (card for card in session.state.cards.values()
                  if card.zone == "battlefield" and card.is_token and card.controller == seat
                  and card.printed_name == "Treasure Token")
        return token

    def sacrifice_treasure(self, session, seat):
        token = self.treasure(session, seat)
        self.priority(session, seat)
        mana, = (ability for ability in session.engine._activated_abilities(token) if ability.mana_ability)
        bundle = next(dict(output.bundle) for output in mana.fixed_mana_outputs if output.bundle.get("G", 0) > 0)
        result = session.act("pilot:" + seat, {
            "action_id": "activate:" + token.ref + ":" + mana.ability_id,
            "mana_output": bundle, "pay": "auto",
        })
        self.assertTrue(result.ok, result.summary)
        self.assertFalse(any(card.object_id == token.object_id and card.zone == "battlefield"
                             for card in session.state.cards.values()))

    def test_apothecary_counts_only_opponents_committed_token_sacrifices(self):
        for destroy in (False, True):
            with self.subTest(destroy=destroy):
                session = self.session(179216 + destroy)
                source = self.add(session.engine, "Bloodroot Apothecary", zone="hand")
                removal = self.add(session.engine, "Disenchant", zone="hand")
                self.assert_closed(session, source)
                self.prepare(session, mana={"C": 3, "G": 1, "W": 1})
                self.checkpoint(session)
                self.cast_for(session, "A", source, reserve={"C": 1, "W": 1})
                self.target(session, "A", ["B"])
                self.resolve_top(session)
                self.sacrifice_treasure(session, "A")
                self.assertEqual(0, self.trigger_count(session, source))
                if destroy:
                    self.cast_for(session, "A", removal, [self.treasure(session, "B").ref])
                    self.resolve_top(session)
                    self.assertEqual(0, self.trigger_count(session, source))
                else:
                    self.sacrifice_treasure(session, "B")
                    self.assertEqual(1, self.trigger_count(session, source))
                    self.assertEqual([0, 0, 0, 0], [session.state.players[seat].poison for seat in "ABCD"])
                    session = self.replay(session, load=True)
                    self.resolve_top(session)
                self.assertEqual([0, 0 if destroy else 2, 0, 0],
                                 [session.state.players[seat].poison for seat in "ABCD"])
                self.replay(session, load=True)

    def test_apothecary_requires_exact_sacrifice_predicate_and_dependency(self):
        source = self.db.by_oracle_id("09ecb8df-2a17-4e5a-814c-474bce54794d")
        options = {"capability_profile": "commander_review"}
        ir = compile_oracle_card(source, capability_registry=self.registry, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        altered = replace(source, oracle_text=source.oracle_text.replace("noncreature token", "token"))
        result = compile_oracle_card(altered, capability_registry=self.registry, **options)
        self.assertFalse(any(SACRIFICED_NONCREATURE_TOKEN_POISON_CAPABILITY in node.capability_dependencies
                             for face in result.faces for node in face.nodes))
        raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_bytes())
        raw["capabilities"] = [entry for entry in raw["capabilities"] if entry["id"] != SACRIFICED_NONCREATURE_TOKEN_POISON_CAPABILITY]
        withheld = CapabilityRegistry(raw)
        withheld.mark_evidence_verified(self.registry.evidence_fingerprint)
        denied = compile_oracle_card(source, capability_registry=withheld, **options)
        self.assertNotEqual("exact", denied.status)

    def test_apothecary_sacrifice_poison_mutation_is_killed(self):
        test = type(self)("test_apothecary_counts_only_opponents_committed_token_sacrifices")
        with patch("quorune.rules.event_player_result_shapes._bind_sacrificed_noncreature_token_poison",
                   return_value=None):
            result = test.run()
        self.assertEqual(1, len(result.failures), result.errors)
        self.assertFalse(result.errors)
