"""Use one announced target and observe the controller's Mouse at resolution."""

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
from quorune.rules.ferocious_keyword_append import SUBTYPE_PUMP_CANTRIP_CAPABILITY
from scripts.build_test_database import build_fixture_database


class MightOfTheMeekTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "might-of-the-meek.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json", fixtures / "might-of-the-meek-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Might", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_might_uses_one_target_and_current_mouse_then_draws(self):
        for mode in ("mouse_present", "mouse_leaves", "target_leaves"):
            with self.subTest(mode=mode):
                session = self.session(154616)
                spell = self.add(session.engine, "Might of the Meek", zone="hand")
                creature = self.add(session.engine, "Grizzly Bears")
                mouse = self.add(session.engine, "Universal Automaton", ref="might-own-changeling")
                self.add(session.engine, "Universal Automaton", seat="C", ref="might-foreign-changeling")
                bounce = self.add(session.engine, "Unsummon", seat="B", zone="hand")
                self.add(session.engine, "Island", seat="B", ref="might-bounce-mana")
                self.assert_closed(session, spell)
                self.prepare(session, mana={"R": 1})
                self.checkpoint(session)
                self.cast_for(session, "A", spell, [creature.ref])
                if mode != "mouse_present":
                    self.cast_for(session, "B", bounce, [(mouse if mode == "mouse_leaves" else creature).ref])
                    self.resolve_top(session)
                session = self.replay(session, load=True)
                hand = len(session.state.players["A"].zones["hand"])
                self.resolve_top(session)
                self.assertEqual(hand + (mode != "target_leaves"), len(session.state.players["A"].zones["hand"]))
                if mode == "target_leaves":
                    self.assertEqual("hand", session.state.cards[creature.object_id].zone)
                else:
                    self.assertEqual(3 if mode == "mouse_present" else 2,
                                     session.engine._numeric_stat(creature.object_id, "power"))
                    self.assertIn("trample", session.engine._combat_keywords(session.state.cards[creature.object_id]))
                self.replay(session, load=True)

    def test_might_requires_its_ordered_result_capability(self):
        record = self.db.by_oracle_id("19b5c94b-b4fa-41a9-b649-51c4e6f03602")
        options = {"capability_profile": "commander_review"}
        exact = compile_oracle_card(record, capability_registry=self.registry, **options)
        self.assertEqual("exact", exact.status, exact.material_residuals)
        raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_bytes())
        raw["capabilities"] = [entry for entry in raw["capabilities"] if entry["id"] != SUBTYPE_PUMP_CANTRIP_CAPABILITY]
        withheld = CapabilityRegistry(raw)
        withheld.mark_evidence_verified(self.registry.evidence_fingerprint)
        result = compile_oracle_card(record, capability_registry=withheld, **options)
        self.assertNotEqual("exact", result.status)

    def test_might_subtype_query_mutation_is_killed(self):
        test = type(self)("test_might_uses_one_target_and_current_mouse_then_draws")
        from quorune.semantic_choices.resolution_condition import PublicResolutionConditionHandler

        original = PublicResolutionConditionHandler.prepare

        def skip_mouse(handler, effect, context):
            chosen = original(handler, effect, context)
            if "mouse" in str(effect.get("condition")) and chosen.auto_continue is not None:
                from dataclasses import replace
                return replace(chosen, auto_continue=replace(chosen.auto_continue, prepend_effects=()))
            return chosen

        with patch.object(PublicResolutionConditionHandler, "prepare", skip_mouse):
            result = test.run()
        self.assertEqual(1, len(result.failures), result.errors)
        self.assertFalse(result.errors)
