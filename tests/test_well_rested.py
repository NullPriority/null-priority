import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.attachments import attach_objects
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.well_rested_untap import CAPABILITY
from scripts.build_test_database import build_fixture_database


class WellRestedTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "well-rested.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json", fixtures / "well-rested-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Well Rested", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def activate(self, game, freed, ability_id):
        self.priority(game, "A")
        result = game.act("pilot:A", {"action_id": f"activate:{freed.ref}:{ability_id}", "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.resolve_top(game)

    def test_each_well_rested_grant_triggers_once_for_the_creature_controller(self):
        for grants in (1, 2):
            with self.subTest(grants=grants):
                game = self.session(6037210 + grants)
                target = self.add(game.engine, "Grizzly Bears", seat="B")
                target.tapped = True
                freed = self.add(game.engine, "Freed from the Real")
                providers = [self.add(game.engine, "Well Rested", ref=f"well-rested-provider-{i}")
                             for i in range(grants)]
                for aura in (freed, *providers):
                    attach_objects(game.state.cards, aura, target, source_timestamp=aura.zone_timestamp,
                                   players=game.state.players)
                    self.assert_closed(game, aura)
                self.prepare(game, mana={"U": 3})
                self.checkpoint(game)
                hand = len(game.state.players["B"].zones["hand"])
                self.activate(game, freed, "ab3")
                decision = game.state.pending_decision
                if decision.kind == "trigger.order":
                    self.assertEqual(["B"], decision.actors)
                    refs = [item.ref for batch in game.state.pending_trigger_batches for item in batch.items]
                    result = game.act("pilot:B", {"action_id": "order", "triggers": refs})
                    self.assertTrue(result.ok, result.summary)
                else:
                    self.assertEqual("priority", decision.kind)
                self.assertEqual(grants, self.trigger_count(game, target))
                self.assertTrue(all(item.controller == "B" for item in game.state.stack))
                game = self.replay(game, load=True)
                for i in range(grants):
                    self.resolve_top(game)
                    self.assertEqual(2 * (i + 1), game.state.cards[target.object_id].counters["+1/+1"])
                self.assertEqual((40 + 2 * grants, hand + grants),
                                 (game.state.players["B"].life, len(game.state.players["B"].zones["hand"])))
                self.assertEqual(40, game.state.players["A"].life)
                self.activate(game, freed, "ab2")
                self.assertTrue(game.state.cards[target.object_id].tapped)
                self.activate(game, freed, "ab3")
                self.assertFalse(game.state.cards[target.object_id].tapped)
                self.assertEqual(0, self.trigger_count(game, target))
                self.replay(game, load=True)

    def test_well_rested_requires_its_limited_attached_result_capability(self):
        record = self.db.by_oracle_id("f8cebb33-9235-4f63-8171-15af8b8e1436")
        options = {"capability_profile": "commander_review"}
        exact = compile_oracle_card(record, capability_registry=self.registry, **options)
        self.assertEqual("exact", exact.status, exact.material_residuals)
        raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_bytes())
        raw["capabilities"] = [item for item in raw["capabilities"] if item["id"] != CAPABILITY]
        withheld = CapabilityRegistry(raw)
        withheld.mark_evidence_verified(self.registry.evidence_fingerprint)
        denied = compile_oracle_card(record, capability_registry=withheld, **options)
        self.assertNotEqual("exact", denied.status)

    def test_well_rested_unbound_provider_mutation_is_detected(self):
        test = type(self)("test_each_well_rested_grant_triggers_once_for_the_creature_controller")
        with patch("quorune.semantic_runtime.attached_continuous._bind_granting_attachment", side_effect=lambda f, c: f):
            result = test.run()
        self.assertEqual(2, len(result.failures), result.errors)
        self.assertFalse(result.errors)
