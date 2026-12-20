"""CR 106.6 and 605.3. Keep activation and spend gates independent."""
from quorune.rules.capabilities import read_capability_registry_document
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.mana_restrictions import (
    ability_mana_spend_context, mana_restriction_allows, spell_mana_spend_context,
    with_spell_spend_colors,
)
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class ShrineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "shrine.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/special-restricted-mana-cards.json",
            ROOT / "tests/fixtures/precons-wave3-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Shrine", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_withdrawal(self):
        import json

        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import CapabilityRegistry

        record = self.db.by_oracle_id("8ea46945-d5ab-4209-b473-4769e7b8b962")
        capability = "mana.activated.restricted_fixed_output"
        profile = "commander_review"
        exact = compile_oracle_card(record, capability_registry=self.registry, capability_profile=profile)
        self.assertEqual("exact", exact.status, exact.material_residuals)
        self.assertIn(capability, {key for face in exact.faces for node in face.nodes
                                   for key in node.capability_closure})

        # Other capabilities depend on this row. Withdraw trust without dangling edges.
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        row = next(entry for entry in raw["capabilities"] if entry["id"] == capability)
        self.assertEqual("trusted", row["status"])
        row["status"] = "tested"
        withheld = CapabilityRegistry(raw)
        withheld.mark_evidence_verified(self.registry.evidence_fingerprint)
        closure = withheld.closure([capability], profile=profile)
        self.assertEqual((f"status:{capability}:tested",), closure.blockers)
        denied = compile_oracle_card(record, capability_registry=withheld, capability_profile=profile)
        self.assertNotEqual("exact", denied.status, (record.name, capability))

    def test_color_mutation(self):
        context = spell_mana_spend_context("Artifact")
        rule = "colorless_spell_only"
        self.assertTrue(mana_restriction_allows(rule, with_spell_spend_colors(context, ())))
        self.assertFalse(mana_restriction_allows(rule, with_spell_spend_colors(context, ("R",))))
        self.assertFalse(mana_restriction_allows(rule, context))
        self.assertFalse(mana_restriction_allows(rule, ability_mana_spend_context("Artifact")))

    def test_threshold_replay(self):
        for count in (6, 7):
            with self.subTest(count=count):
                game = self.session(605300 + count)
                shrine = self.add(game.engine, "Shrine of the Forsaken Gods")
                for i in range(count - 1):
                    self.add(game.engine, "Generic Bound Plains", ref=f"land-{i}").tapped = True
                weapon = self.add(game.engine, "Bonesplitter", zone="hand")
                self.prepare(game, mana={})
                self.assert_closed(game, shrine)
                self.priority(game, "A")
                self.checkpoint(game)
                plain, double = game.engine._activated_abilities(shrine)
                self.assertEqual("colorless_spell_only", double.mana_spend_restriction)
                prefix = "activate:" + shrine.ref + ":"
                before = authoritative_state_hash(game.state)
                action = game.act("pilot:A", {"action_id": prefix + double.ability_id})
                if count == 6:
                    self.assertFalse(action.ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    action = game.act("pilot:A", {"action_id": prefix + plain.ability_id})
                self.assertTrue(action.ok, action.summary)
                game = self.replay(game, load=True)
                self.assertEqual(count - 5, game.state.players["A"].mana_pool.get("C", 0))
                self.priority(game, "A")
                cast = game.act("pilot:A", {"action_id": "cast:" + weapon.ref, "pay": "auto"})
                self.assertTrue(cast.ok, cast.summary)
                self.assertEqual(count - 6, game.state.players["A"].mana_pool.get("C", 0))
                self.replay(game, load=True)
