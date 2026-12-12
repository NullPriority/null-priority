"""Observe the opponent's cast turn and create one fixed creature token."""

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
from quorune.rules.spell_cast_events import OFF_TURN_OPPONENT_TOKEN_CAPABILITY
from scripts.build_test_database import build_fixture_database


class OffTurnOpponentCastTokenTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "off-turn-opponent-cast.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json", fixtures / "off-turn-opponent-cast-token-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("March", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_march_uses_only_original_opponent_off_turn_casts_and_replays(self):
        for active, caster in (("A", "B"), ("B", "B"), ("B", "A")):
            with self.subTest(active=active, caster=caster):
                session = self.session(180205)
                origin = self.add(session.engine, "March of the World Ooze")
                spell = self.add(session.engine, "Unsummon", seat=caster, zone="hand")
                bear = self.add(session.engine, "Grizzly Bears", seat="C")
                self.add(session.engine, "Island", seat=caster, ref="march-spell-land")
                self.assert_closed(session, origin)
                self.prepare(session, actor=active, active=active)
                self.checkpoint(session)
                self.cast_for(session, caster, spell, [bear.ref])
                eligible = active == "A" and caster == "B"
                self.assertEqual(int(eligible), self.trigger_count(session, origin))
                session = self.replay(session, load=True)
                if eligible:
                    self.resolve_top(session)
                self.resolve_top(session)
                tokens = [card for card in session.state.cards.values() if card.is_token and card.zone == "battlefield"]
                self.assertEqual(int(eligible), len(tokens))
                if eligible:
                    token, = tokens
                    self.assertEqual(("A", "Elephant Token"), (token.controller, token.printed_name))
                    self.assertEqual(6, session.engine._numeric_stat(token.object_id, "power"))
                    self.assertEqual(6, session.engine._numeric_stat(token.object_id, "toughness"))
                self.replay(session, load=True)

    def test_march_requires_exact_cast_result_dependency(self):
        original = self.db.by_oracle_id("a04696c4-4138-47e2-8da4-81d61748519f")
        options = {"capability_profile": "commander_review"}
        ir = compile_oracle_card(original, capability_registry=self.registry, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_bytes())
        raw["capabilities"] = [entry for entry in raw["capabilities"] if entry["id"] != OFF_TURN_OPPONENT_TOKEN_CAPABILITY]
        withheld = CapabilityRegistry(raw)
        withheld.mark_evidence_verified(self.registry.evidence_fingerprint)
        result = compile_oracle_card(original, capability_registry=withheld, **options)
        self.assertNotEqual("exact", result.status)

    def test_march_off_turn_match_mutation_is_killed(self):
        test = type(self)("test_march_requires_exact_cast_result_dependency")
        with patch("_quorune_rules_native.native_off_turn_opponent_elephant_text", return_value=False):
            result = test.run()
        self.assertEqual(1, len(result.failures), result.errors)
        self.assertFalse(result.errors)
