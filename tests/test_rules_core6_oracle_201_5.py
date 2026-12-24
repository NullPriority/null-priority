"""Focused tests (Core6) for CR 201.5a / 201.5b wiring in `quorune.oracle_ir`."""

from __future__ import annotations

import os
from pathlib import Path
import unittest

from common import ROOT, resolve_pinned_card_db
from quorune.carddb import CardDatabase
from quorune.compiler.ir_model import OracleCardIR, OracleFaceIR, OracleNode, SourceSpan
from quorune.oracle_ir import (
    attach_granted_source_reference_provenance,
    bind_granted_source_references,
    compile_oracle_card,
    generated_programs,
    granted_source_reference_nodes,
    register_generated_programs,
    rewrite_gained_ability_node_text,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.source_references import (
    PUBLIC_ZONES,
    GrantedSourceReference,
    SourceReferenceError,
)
from quorune.semantics import SemanticProgram, SemanticRegistry
from native_database_fixture import native_database_teardown


def _resolve_db_path() -> Path:
    configured = os.environ.get("MTG_CARD_DB")
    if configured:
        return Path(configured)
    return resolve_pinned_card_db()


def _synthetic_ir(
    *,
    card_name: str,
    node_id: str,
    kind: str,
    text: str,
    line: int = 1,
    template_id: str | None = "synthetic-granted-v1",
) -> OracleCardIR:
    node = OracleNode(
        node_id=node_id,
        kind=kind,
        text=text,
        span=SourceSpan(start=0, end=len(text), line=line),
        active_zone="battlefield",
        event="activate",
        lowerable=True,
        exact=True,
        template_id=template_id,
    )
    face = OracleFaceIR(
        face_id="front",
        face_name=card_name,
        oracle_text=text,
        nodes=(node,),
        residuals=(),
    )
    return OracleCardIR(
        oracle_id="core6-synthetic",
        card_name=card_name,
        schema_version=1,
        compiler_version="oracle-ir-test",
        oracle_hash="0" * 64,
        faces=(face,),
        semantic_hash="1" * 64,
    )


class RulesCore6Oracle2015Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        db_path = _resolve_db_path()
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_core6_real_granted_equipment_nodes_and_programs_emit_201_5a_provenance(self) -> None:
        expected_cards = (
            ("Deconstruction Hammer", "ability:granted:front:n1", "front:n1:granted"),
            ("Ember Rig", "trigger:front:n1:granted", "front:n1:granted"),
            ("Heartseeker", "ability:granted:front:n1", "front:n1:granted"),
            ("Leonin Bola", "ability:granted:front:n1", "front:n1:granted"),
        )
        for card_name, expected_ability_id, expected_node_id in expected_cards:
            with self.subTest(card=card_name):
                record = self.db.lookup(card_name, fuzzy=False)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                detected = granted_source_reference_nodes(ir)
                self.assertEqual({expected_node_id: card_name}, detected)

                programs = generated_programs(
                    self.db,
                    record,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                expected_marker = {
                    "rule": "201.5a",
                    "granting_source_name": card_name,
                    "node_id": expected_node_id,
                    "binding": "physical_object",
                    "rebind_on_public_zone_move": True,
                    "preserve_on_copy": True,
                }
                granted_programs = [p for p in programs if p.ability_id == expected_ability_id]
                self.assertEqual(1, len(granted_programs))
                self.assertEqual(
                    expected_marker,
                    granted_programs[0].provenance.get("granted_source_reference"),
                )
                for other in programs:
                    if other.ability_id != expected_ability_id:
                        self.assertNotIn("granted_source_reference", other.provenance)

                # Both uncached and cached register_generated_programs emit the exact marker.
                for use_cache in (False, True):
                    sem_registry = SemanticRegistry()
                    cache = {record.oracle_id: (record, ir)} if use_cache else None
                    register_generated_programs(
                        self.db,
                        sem_registry,
                        (record,),
                        capability_registry=self.registry,
                        capability_profile="commander_review",
                        compiled_oracle_irs=cache,
                    )
                    registered = {
                        p.ability_id: p for p in sem_registry.programs_for_oracle(record.oracle_id)
                    }
                    self.assertEqual(
                        expected_marker,
                        registered[expected_ability_id].provenance.get("granted_source_reference"),
                    )
                    for aid, prog in registered.items():
                        if aid != expected_ability_id:
                            self.assertNotIn("granted_source_reference", prog.provenance)

    def test_core6_bind_granted_source_references_copy_and_public_zone_rebind(self) -> None:
        record = self.db.lookup("Ember Rig", fuzzy=False)
        ir = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        bindings = bind_granted_source_references(
            ir,
            granting_source_object_id="ember-1@bf",
            granted_to_object_id="bear-1@bf",
        )
        self.assertEqual(["front:n1:granted"], sorted(bindings))
        bound = bindings["front:n1:granted"]
        self.assertIsInstance(bound, GrantedSourceReference)
        self.assertTrue(bound.matches_object("ember-1@bf", printed_name="Renamed Equipment"))
        self.assertFalse(bound.matches_object("ember-2@bf", printed_name="Ember Rig"))

        copied = bound.copy_to_new_object("bear-copy-2@bf")
        self.assertEqual("bear-copy-2@bf", copied.granted_to_object_id)
        self.assertTrue(copied.matches_object("ember-1@bf"))
        self.assertFalse(copied.matches_object("ember-2@bf"))

        unchanged = copied.rebind_after_public_zone_move(
            "ember-1@gy", to_zone="graveyard", moved_by_granted_ability=False
        )
        self.assertEqual("ember-1@bf", unchanged.current_object_id)

        for zone in sorted(PUBLIC_ZONES):
            rebound = copied.rebind_after_public_zone_move(
                f"ember-1@{zone}", to_zone=zone, moved_by_granted_ability=True
            )
            self.assertTrue(rebound.matches_object(f"ember-1@{zone}"))
            self.assertFalse(rebound.matches_object("ember-1@bf"))
            re_copied = rebound.copy_to_new_object("bear-copy-3@bf")
            self.assertEqual("ember-1@bf", re_copied.granting_source_object_id)
            self.assertTrue(re_copied.matches_object(f"ember-1@{zone}"))

        for private_zone in ("hand", "library", "sideboard"):
            with self.assertRaises(SourceReferenceError):
                copied.rebind_after_public_zone_move(
                    "ember-1@hidden", to_zone=private_zone, moved_by_granted_ability=True
                )

    def test_core6_sakashima_copy_ability_excluded_from_201_5a_and_rewrites_via_201_5b(self) -> None:
        record = self.db.lookup("Sakashima the Impostor", fuzzy=False)
        ir = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual({}, granted_source_reference_nodes(ir))

        copy_node = next(n for n in ir.faces[0].nodes if n.node_id == "front:n1:copy-ability")
        rewritten = rewrite_gained_ability_node_text(
            copy_node,
            original_name="Sakashima the Impostor",
            recipient_name="Quicksilver Elemental",
        )
        self.assertEqual(
            "{2}{U}{U}: Return Quicksilver Elemental to its owner's hand at the beginning of the next end step.",
            rewritten,
        )
        self.assertEqual(
            copy_node.text,
            rewrite_gained_ability_node_text(
                copy_node,
                original_name="sakashima the impostor",
                recipient_name="Sakashima the Impostor",
            ),
        )

        programs = generated_programs(
            self.db,
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        for program in programs:
            self.assertNotIn("granted_source_reference", program.provenance)

    def test_core6_synthetic_boundaries_literal_named_sentinel_and_non_qualifying_programs(self) -> None:
        # Shortened CR 201.5c name matches.
        short_ir = _synthetic_ir(
            card_name="Skithiryx, the Blight Dragon",
            node_id="front:n1:granted",
            kind="granted_activated_ability",
            text="{B}{B}: Regenerate Skithiryx.",
        )
        self.assertEqual(
            {"front:n1:granted": "Skithiryx, the Blight Dragon"},
            granted_source_reference_nodes(short_ir),
        )
        self.assertEqual(
            "{B}{B}: Regenerate Quicksilver Elemental.",
            rewrite_gained_ability_node_text(
                short_ir.faces[0].nodes[0],
                original_name="Skithiryx, the Blight Dragon",
                recipient_name="Quicksilver Elemental",
            ),
        )

        # Curly apostrophe matches straight apostrophe printed name.
        apos_ir = _synthetic_ir(
            card_name="The Ever-Changing 'Dane",
            node_id="front:n1:granted",
            kind="granted_activated_ability",
            text="{1}: Sacrifice The Ever-Changing ’Dane.",
        )
        self.assertEqual(
            {"front:n1:granted": "The Ever-Changing 'Dane"},
            granted_source_reference_nodes(apos_ir),
        )

        # Hyphen boundary and literal `named <X>` must NOT trigger CR 201.5a.
        for text in (
            "Ant-Man deals 1 damage.",
            "Destroy target creature named Ant.",
        ):
            with self.subTest(text=text):
                ir = _synthetic_ir(
                    card_name="Ant",
                    node_id="front:n1:granted",
                    kind="granted_activated_ability",
                    text=text,
                )
                self.assertEqual({}, granted_source_reference_nodes(ir))

        # Sentinel substring already present in text does not cause false negative.
        sentinel_ir = _synthetic_ir(
            card_name="Glacial Ray",
            node_id="front:n1:granted",
            kind="granted_activated_ability",
            text="Glacial Ray deals 2 damage. \x00__CR_201_5_SELF__\x00",
        )
        self.assertEqual(
            {"front:n1:granted": "Glacial Ray"},
            granted_source_reference_nodes(sentinel_ir),
        )

        # Backslash-literal recipient stays literal under CR 201.5b.
        self.assertEqual(
            r"Unit \1 deals 2 damage. \x00__CR_201_5_SELF__\x00".replace(r"\x00", "\x00"),
            rewrite_gained_ability_node_text(
                sentinel_ir.faces[0].nodes[0],
                original_name="Glacial Ray",
                recipient_name=r"Unit \1",
            ),
        )

        # Non-granted / non-oracle-ir-v* programs are skipped cleanly; marker dicts are defensive copies.
        non_granted = SemanticProgram(
            key="fixture:non-granted",
            label="Non-granted fixture",
            oracle_id="core6-synthetic",
            ability_id="ability:front:n1",
            event="activate",
            trust_level="provisional",
            provenance={
                "authored_by": "oracle-ir-v1267",
                "face_id": "front",
                "source_span": {"start": 0, "end": 10, "line": 1},
                "template_id": "synthetic-granted-v1",
            },
        )
        non_ir = SemanticProgram(
            key="fixture:handwritten",
            label="Handwritten fixture",
            oracle_id="core6-synthetic",
            ability_id="ability:granted:front:n1",
            event="activate",
            trust_level="provisional",
            provenance={
                "authored_by": "manual",
                "granted_only": True,
                "face_id": "front",
                "source_span": {"start": 0, "end": 10, "line": 1},
                "template_id": "synthetic-granted-v1",
            },
        )
        qualifying_a = SemanticProgram(
            key="fixture:qual-a",
            label="Qualifying A",
            oracle_id="core6-synthetic",
            ability_id="ability:granted:front:n1",
            event="activate",
            trust_level="provisional",
            provenance={
                "authored_by": "oracle-ir-v1267",
                "granted_only": True,
                "face_id": "front",
                "source_span": {"start": 0, "end": 10, "line": 1},
                "template_id": "synthetic-granted-v1",
            },
        )
        qualifying_b = SemanticProgram(
            key="fixture:qual-b",
            label="Qualifying B",
            oracle_id="core6-synthetic",
            ability_id="ability:granted:front:n1:b",
            event="activate",
            trust_level="provisional",
            provenance={
                "authored_by": "oracle-ir-v1267",
                "granted_only": True,
                "face_id": "front",
                "source_span": {"start": 0, "end": 10, "line": 1},
                "template_id": "synthetic-granted-v1",
            },
        )
        attach_granted_source_reference_provenance(
            short_ir, [non_granted, non_ir, qualifying_a, qualifying_b]
        )
        self.assertNotIn("granted_source_reference", non_granted.provenance)
        self.assertNotIn("granted_source_reference", non_ir.provenance)
        self.assertIn("granted_source_reference", qualifying_a.provenance)
        self.assertIn("granted_source_reference", qualifying_b.provenance)
        qualifying_a.provenance["granted_source_reference"]["granting_source_name"] = "MUTATED"
        self.assertEqual(
            "Skithiryx, the Blight Dragon",
            qualifying_b.provenance["granted_source_reference"]["granting_source_name"],
        )


if __name__ == "__main__":
    unittest.main()
