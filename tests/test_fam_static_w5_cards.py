"""Family D Wave 5: 4-card artifact-to-Equipment conversion cluster
(Armed with Proof, Arterial Alchemy, Dan Lewis, Gemcutter Buccaneer).
End-to-end typed compiler + runtime handler, fail-closed under the default
registry until `continuous.ability.artifact_equipment_conversion_grant` is registered.
"""
from quorune.rules.capabilities import read_capability_registry_document

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from common import ROOT
from quorune.carddb import CardDatabase
from quorune.compiler.artifact_equipment_grants import artifact_equipment_conversion_shell
from quorune.continuous_effect_model import Layer
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.semantic_runtime.artifact_equipment_grants import (
    ARTIFACT_EQUIPMENT_CONVERSION_CAPABILITY,
    ArtifactEquipmentConversionHandler,
)
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown


def _synthetic_registry(default_registry):
    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    template_row = deepcopy(
        next(r for r in raw["capabilities"] if r["id"] == "continuous.ability.fixed_subtype_composite_grant")
    )
    template_row.update(
        {
            "id": ARTIFACT_EQUIPMENT_CONVERSION_CAPABILITY,
            "status": "trusted",
            "official_rules": [
                "205.1b",
                "205.3g",
                "301.5",
                "611.3a",
                "611.3b",
                "613.1d",
                "613.1f",
                "613.6",
                "702.6a",
            ],
            "dependencies": [
                "continuous.characteristics.fixed_public_setting",
                "continuous.ability.fixed_query_grant",
                "continuous.attached.fixed_characteristics",
                "attachment.equip.fixed_mana",
            ],
            "blockers": [],
        }
    )
    raw["capabilities"] = [r for r in raw["capabilities"] if r["id"] != ARTIFACT_EQUIPMENT_CONVERSION_CAPABILITY]
    raw["capabilities"].append(template_row)
    synth = CapabilityRegistry(raw)
    synth.mark_evidence_verified(default_registry.evidence_fingerprint)
    return synth


class FamilyStaticWave5Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-static-w5.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/fam-static-w5-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.default_registry = load_default_capability_registry()
        cls.synth_registry = _synthetic_registry(cls.default_registry)

    tearDownClass = native_database_teardown()

    def test_fam_static_w5_all_four_equipment_cards_fail_closed_default_and_exact_with_cap(self):
        expected_cap_blocker = f"capability:missing:{ARTIFACT_EQUIPMENT_CONVERSION_CAPABILITY}"
        stripped_raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        stripped_raw["capabilities"] = [
            r for r in stripped_raw["capabilities"] if r["id"] != ARTIFACT_EQUIPMENT_CONVERSION_CAPABILITY
        ]
        stripped_registry = CapabilityRegistry(stripped_raw)
        stripped_registry.mark_evidence_verified(self.default_registry.evidence_fingerprint)
        for name in ("Armed with Proof", "Arterial Alchemy", "Dan Lewis", "Gemcutter Buccaneer"):
            with self.subTest(card=name):
                record = self.db.lookup(name, fuzzy=False)
                stripped_ir = compile_oracle_card(
                    record,
                    capability_registry=stripped_registry,
                    capability_profile="commander_review",
                )
                self.assertNotEqual("exact", stripped_ir.status)
                blockers = {b for r in stripped_ir.material_residuals for b in r.blockers}
                self.assertIn(expected_cap_blocker, blockers)

                default_ir = compile_oracle_card(
                    record,
                    capability_registry=self.default_registry,
                    capability_profile="commander_review",
                )
                self.assertEqual("exact", default_ir.status, default_ir.material_residuals)

                synth_ir = compile_oracle_card(
                    record,
                    capability_registry=self.synth_registry,
                    capability_profile="commander_review",
                )
                self.assertEqual("exact", synth_ir.status, synth_ir.material_residuals)

    def test_fam_static_w5_lowering_emits_layer4_equipment_and_layer6_fragments(self):
        handler = ArtifactEquipmentConversionHandler()
        cases = (
            ("Armed with Proof", ("clue",), (), (), None, 2),
            ("Arterial Alchemy", ("blood",), (), (), True, 2),
            ("Dan Lewis", (), ("creature",), ("equipment",), None, 2),
            ("Gemcutter Buccaneer", ("treasure",), (), (), None, 3),
        )
        for name, subtypes_all, excluded_types, excluded_subtypes, token, fragment_count in cases:
            with self.subTest(card=name):
                record = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.synth_registry,
                    capability_profile="commander_review",
                )
                node = next(n for n in ir.faces[0].nodes if n.handlers and n.handlers[0].get("handler_id") == handler.handler_id)
                descriptor = node.handlers[0]
                context = SimpleNamespace(
                    source_object_id="conv",
                    source_ref="conv-ref",
                    source_controller="A",
                    source_timestamp=11,
                    component_id="comp",
                )
                effects = handler.lower(descriptor, context)
                self.assertEqual(Layer.TYPE, effects[0].layer)
                self.assertEqual("add_types", effects[0].operations[0].op)
                self.assertEqual("subtypes", effects[0].operations[0].field)
                self.assertEqual(("Equipment",), effects[0].operations[0].value)
                self.assertEqual(2, len(effects))
                self.assertEqual({11}, {e.timestamp for e in effects})
                self.assertEqual(Layer.ABILITY, effects[1].layer)
                self.assertEqual(fragment_count, len(effects[1].operations))
                for op in effects[1].operations:
                    self.assertEqual("add_ability_fragment", op.op)
                applies = effects[0].applies
                self.assertEqual("A", applies.controller)
                self.assertEqual(subtypes_all, applies.subtypes_all)
                self.assertEqual(excluded_types, applies.excluded_types)
                self.assertEqual(excluded_subtypes, applies.excluded_subtypes)
                self.assertEqual(token, applies.token)

    def test_fam_static_w5_negative_schema_and_scope_mutants(self):
        # Unsupported subject / missing equip / unsupported equip verb fail closed.
        for bad_line in (
            'Foods you control are Equipment in addition to their other types and have "Equipped creature gets +2/+0" and equip {2}.',
            'Clues you control are Equipment in addition to their other types and have "Equipped creature gets +2/+0".',
            'Clues you control are Vehicles in addition to their other types and have "Equipped creature gets +2/+0" and equip {2}.',
        ):
            self.assertIsNone(artifact_equipment_conversion_shell(bad_line), bad_line)

        record = self.db.lookup("Armed with Proof", fuzzy=False)
        ir = compile_oracle_card(
            record,
            capability_registry=self.synth_registry,
            capability_profile="commander_review",
        )
        handler = ArtifactEquipmentConversionHandler()
        descriptor = next(
            n.handlers[0]
            for n in ir.faces[0].nodes
            if n.handlers and n.handlers[0].get("handler_id") == handler.handler_id
        )
        mutants = (
            lambda v: v.update(schema_version=True),
            lambda v: v.update(extra=1),
            lambda v: v["target"].update(controller="any"),
            lambda v: v["target"].update(exclude_source=True),
            lambda v: v["target"]["predicate"].update(include_phased_out=True),
            lambda v: v["target"]["predicate"].update(subtypes_all=["food"]),
            lambda v: v["modifier"].update(power=1),
            lambda v: v["modifier"].update(remove_all_abilities=True),
            lambda v: v["modifier"]["type_operations"][0].update(op="set_types"),
            lambda v: v["modifier"]["type_operations"][0].update(values=["Food"]),
            lambda v: v["modifier"].update(add_ability_fragments=v["modifier"]["add_ability_fragments"][:1]),
        )
        for mutate in mutants:
            changed = deepcopy(descriptor)
            mutate(changed)
            with self.assertRaises(ValueError):
                handler.validate(changed)

    def test_fam_static_w5_arixmethes_boundary_preserved(self):
        from quorune.compiler.fixed_characteristic_settings import fixed_characteristic_setting_handler
        # CR 205.1a card-type replacement ("it's a land. (It's not a creature.)")
        # stays outside fixed_setting_modifier_node's add_types-only invariant.
        self.assertIsNone(
            fixed_characteristic_setting_handler(
                "As long as Arixmethes has a slumber counter on it, it's a land. (It's not a creature.)",
                source_name="Arixmethes, Slumbering Isle",
            )
        )
