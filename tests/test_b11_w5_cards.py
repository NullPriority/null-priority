"""Batch 11 Wave 5: Spectral Prison, Crystallization (Aura target announcement generalization)."""
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import generated_programs
from quorune.compiler.target_announcement_bindings import target_announcement_binding_spec
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class Batch11Wave5Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b11-w5.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/b11-w5-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "Batch 11 Wave 5 fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)],
            [commander],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _attach_aura(self, game, aura, target):
        game.state.cards[aura.object_id].attached_to = target.object_id
        target_card = game.state.cards[target.object_id]
        if aura.object_id not in target_card.attachments:
            target_card.attachments.append(aura.object_id)

    def _assert_b11w5_requires_capability(self, record, capability_id):
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for entry in raw["capabilities"]:
            if entry["id"] == capability_id:
                entry["status"] = "implemented"
        demoted = CapabilityRegistry(raw)
        demoted.mark_evidence_verified(self.registry.evidence_fingerprint)
        ir = compile_oracle_card(
            record,
            capability_registry=demoted,
            capability_profile="commander_review",
        )
        self.assertNotEqual("exact", ir.status, f"{record.name} should fail closed without {capability_id}")
        self.assertTrue(ir.material_residuals)

    def test_b11w5_cards_compile_exact_and_trusted_and_fail_closed(self):
        cases = (
            ("Spectral Prison", 3, "trigger.event.normalized_target_announcement"),
            ("Crystallization", 3, "trigger.event.normalized_target_announcement"),
        )
        for name, program_count, required_cap in cases:
            with self.subTest(card=name):
                record = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status, ir.material_residuals)
                programs = generated_programs(
                    self.db,
                    record,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                    trust_level="trusted",
                )
                self.assertEqual(program_count, len(programs))
                self.assertTrue(all(p.trust_level == "trusted" for p in programs))
                self._assert_b11w5_requires_capability(record, required_cap)

        # Spinal Graft (requires regeneration prohibition on attached destruction via Rust) stays fail-closed.
        spinal = self.db.lookup("Spinal Graft", fuzzy=False)
        spinal_ir = compile_oracle_card(
            spinal,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertNotEqual("exact", spinal_ir.status)
        self.assertTrue(spinal_ir.material_residuals)

    def test_b11w5_negative_template_guards(self):
        spell_only = target_announcement_binding_spec(
            "When enchanted creature becomes the target of a spell, sacrifice this Aura.",
            card_name="Spectral Prison",
        )
        self.assertIsNotNone(spell_only)
        self.assertEqual(
            {
                "all": [
                    {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.card"},
                    {"field": "stack_kind", "op": "in", "value": ["spell", "spell_copy"]},
                ]
            },
            spell_only.condition,
        )
        ability_only = target_announcement_binding_spec(
            "When enchanted creature becomes the target of an ability, sacrifice this Aura.",
            card_name="Test",
        )
        self.assertIsNone(ability_only)

    def test_b11w5_spectral_prison_sacrifices_on_spell_not_ability_and_replays(self):
        game = self.session(71150101)
        game.state.config.semantic_policy = "trusted_only"
        bear = self.add(game.engine, "Grizzly Bears", seat="B", ref="prison-bear")
        prison = self.add(game.engine, "Spectral Prison", seat="A", ref="prison")
        self._attach_aura(game, prison, bear)
        self.assert_closed(game, prison)
        pinger = self.add(game.engine, "Prodigal Sorcerer", seat="A", ref="pinger")
        pinger.entered_battlefield_turn_sequence = -1
        pinger.acquired_control_turn_count = -1
        bolt = self.add(game.engine, "Lightning Bolt", seat="A", zone="hand", ref="spell-bolt")
        self.prepare(game, actor="A", active="A", mana={"R": 1})
        self.checkpoint(game)

        # Negative: targeting enchanted creature with an activated ABILITY does NOT trigger Spectral Prison.
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        ping_action = next(a for a in actions if a.get("id", "").startswith(f"activate:{pinger.ref}:"))
        pinged = game.act("pilot:A", {"action_id": ping_action["id"], "targets": [bear.ref]})
        self.assertTrue(pinged.ok, pinged.summary)
        self.assertEqual(0, self.trigger_count(game, prison))
        self.resolve(game)
        self.assertEqual("battlefield", game.state.cards[prison.object_id].zone)
        self.assertEqual(1, game.state.cards[bear.object_id].marked_damage)

        # Positive: targeting enchanted creature with a SPELL triggers and sacrifices Spectral Prison.
        self.cast_for(game, "A", bolt, targets=[bear.ref])
        self.assertEqual(1, self.trigger_count(game, prison))
        self.resolve(game)
        self.assertEqual("graveyard", game.state.cards[prison.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[bear.object_id].zone)
        self.replay(game, load=True)

    def test_b11w5_crystallization_exiles_enchanted_creature_when_targeted_not_other_and_replays(self):
        game = self.session(71150102)
        game.state.config.semantic_policy = "trusted_only"
        bear = self.add(game.engine, "Grizzly Bears", seat="B", ref="crys-bear")
        other = self.add(game.engine, "Isamaru, Hound of Konda", seat="B", ref="crys-other")
        crystal = self.add(game.engine, "Crystallization", seat="A", ref="crystal")
        self._attach_aura(game, crystal, bear)
        self.assert_closed(game, crystal)
        bolt1 = self.add(game.engine, "Lightning Bolt", seat="A", zone="hand", ref="bolt-other")
        bolt2 = self.add(game.engine, "Lightning Bolt", seat="A", zone="hand", ref="bolt-enc")
        self.prepare(game, actor="A", active="A", mana={"R": 2})
        self.checkpoint(game)

        # Negative: targeting another creature does NOT trigger Crystallization.
        self.cast_for(game, "A", bolt1, targets=[other.ref])
        self.assertEqual(0, self.trigger_count(game, crystal))
        self.resolve(game)
        self.assertEqual("battlefield", game.state.cards[bear.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[other.object_id].zone)

        # Positive: targeting enchanted creature triggers Crystallization and EXILES enchanted creature before Bolt resolves.
        self.cast_for(game, "A", bolt2, targets=[bear.ref])
        self.assertEqual(1, self.trigger_count(game, crystal))
        self.resolve(game)
        self.assertEqual("exile", game.state.cards[bear.object_id].zone)
        self.replay(game, load=True)
