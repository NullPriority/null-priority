"""Exact Oracle-IR wiring and fail-closed tests for 8 P1-W2 cards."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.fblthp_lost_on_the_range import FBLTHP_CAPABILITY
from quorune.rules.invasion_of_gobakhan import END_STEP_CAPABILITY, ETB_CAPABILITY
from quorune.rules.master_warcraft import (
    CAPABILITY as MASTER_WARCRAFT_CAPABILITY,
    CAST_RESTRICTION_CAPABILITY as MASTER_WARCRAFT_RESTRICTION_CAPABILITY,
)
from quorune.rules.memory_vampire import MEMORY_VAMPIRE_CAPABILITY
from quorune.rules.possibility_storm import POSSIBILITY_STORM_CAPABILITY
from quorune.rules.share_the_spoils import SHARE_THE_SPOILS_CAPABILITY
from quorune.rules.thousand_moons_smithy import (
    BACK_FACE as SMITHY_BACK_FACE,
    CAPABILITY_FRONT as SMITHY_FRONT_CAPABILITY,
    FRONT_FACE as SMITHY_FRONT_FACE,
)
from quorune.rules.unbound_flourishing import (
    CAPABILITY_COPY_X,
    CAPABILITY_DOUBLE_X,
)
from common import resolve_pinned_card_db
from native_database_fixture import native_database_teardown


PINNED_DB = resolve_pinned_card_db()
PROFILE = "commander_review"


def _registry_without(base: CapabilityRegistry, *cap_ids: str) -> CapabilityRegistry:
    removed = set(cap_ids)
    raw = read_capability_registry_document(Path("quorune/rules/capability-registry.json"))
    caps = raw["capabilities"]
    if isinstance(caps, dict):
        for cap_id in removed:
            caps.pop(cap_id, None)
        entries = caps.values()
    else:
        raw["capabilities"] = [entry for entry in caps if entry.get("id") not in removed]
        entries = raw["capabilities"]
    # Keep the registry graph valid while testing direct node gating on removed IDs.
    for entry in entries:
        deps = entry.get("dependencies")
        if deps:
            entry["dependencies"] = [dep for dep in deps if dep not in removed]
    stripped = CapabilityRegistry(raw)
    stripped.mark_evidence_verified(base.evidence_fingerprint)
    return stripped


class EightExactWireTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _compile(self, name: str, registry: CapabilityRegistry | None = None):
        rec = self.db.lookup(name, fuzzy=False)
        self.assertIsNotNone(rec, f"missing card in pinned DB: {name}")
        return compile_oracle_card(
            rec,
            capability_registry=registry,
            capability_profile=PROFILE,
        )

    def test_seven_cards_compile_exact_on_default_registry(self) -> None:
        exact_cards = (
            "Unbound Flourishing",
            "Memory Vampire",
            "Share the Spoils",
            "Fblthp, Lost on the Range",
            "Invasion of Gobakhan // Lightshield Array",
            "Master Warcraft",
            "Possibility Storm",
        )
        for name in exact_cards:
            with self.subTest(card=name):
                ir = self._compile(name, self.registry)
                self.assertEqual(
                    "exact",
                    ir.status,
                    f"{name} residuals={ir.material_residuals!r}",
                )
                self.assertEqual((), ir.material_residuals)
                for face in ir.faces:
                    for node in face.nodes:
                        self.assertTrue(node.exact, f"{name} {node.node_id} not exact")
                # Ensure compiling exact IR does not emit invalid SemanticProgram ops.
                rec = self.db.lookup(name, fuzzy=False)
                self.assertIsNotNone(rec)
                generated_programs(
                    self.db,
                    rec,
                    capability_registry=self.registry,
                    capability_profile=PROFILE,
                )

    def test_each_exact_card_fails_closed_when_capability_withdrawn(self) -> None:
        cases = (
            ("Unbound Flourishing", CAPABILITY_DOUBLE_X),
            ("Unbound Flourishing", CAPABILITY_COPY_X),
            ("Memory Vampire", MEMORY_VAMPIRE_CAPABILITY),
            ("Share the Spoils", SHARE_THE_SPOILS_CAPABILITY),
            ("Fblthp, Lost on the Range", FBLTHP_CAPABILITY),
            ("Invasion of Gobakhan // Lightshield Array", ETB_CAPABILITY),
            ("Invasion of Gobakhan // Lightshield Array", END_STEP_CAPABILITY),
            ("Master Warcraft", MASTER_WARCRAFT_CAPABILITY),
            ("Master Warcraft", MASTER_WARCRAFT_RESTRICTION_CAPABILITY),
            ("Possibility Storm", POSSIBILITY_STORM_CAPABILITY),
        )
        for name, withdrawn_cap in cases:
            with self.subTest(card=name, withdrawn=withdrawn_cap):
                stripped = _registry_without(self.registry, withdrawn_cap)
                ir = self._compile(name, stripped)
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)
                all_blockers = {
                    blocker
                    for res in ir.material_residuals
                    for blocker in res.blockers
                }
                self.assertIn(f"capability:missing:{withdrawn_cap}", all_blockers)

    def test_each_exact_card_fails_closed_without_registry(self) -> None:
        for name in (
            "Unbound Flourishing",
            "Memory Vampire",
            "Share the Spoils",
            "Fblthp, Lost on the Range",
            "Invasion of Gobakhan // Lightshield Array",
            "Master Warcraft",
            "Possibility Storm",
        ):
            with self.subTest(card=name):
                ir = self._compile(name, None)
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def test_master_warcraft_restriction_capability_id_is_current(self) -> None:
        self.assertEqual(
            "casting.restriction.declare_attackers_window",
            MASTER_WARCRAFT_RESTRICTION_CAPABILITY,
        )

    def test_thousand_moons_smithy_honestly_stays_partial_on_back_n2(self) -> None:
        name = "Thousand Moons Smithy // Barracks of the Thousand"
        ir = self._compile(name, self.registry)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
        front, back = ir.faces
        self.assertEqual(SMITHY_FRONT_FACE, front.face_name)
        self.assertTrue(front.exact)
        self.assertEqual((), front.residuals)
        self.assertEqual(SMITHY_BACK_FACE, back.face_name)
        self.assertTrue(back.nodes[0].exact)
        self.assertTrue(back.nodes[1].exact)
        self.assertEqual("spell.cast", back.nodes[1].event)

        # Withdrawing back capability gates back face fail-closed.
        stripped_back = _registry_without(self.registry, "trigger.barracks.mana_provenance_cast_gnome_token")
        ir_no_back = self._compile(name, stripped_back)
        self.assertEqual("partial", ir_no_back.status)
        self.assertFalse(ir_no_back.faces[1].nodes[1].exact)
        self.assertTrue(ir_no_back.faces[1].residuals)

        # Withdrawing front capability still fails closed on front face.
        stripped = _registry_without(self.registry, SMITHY_FRONT_CAPABILITY)
        ir_stripped = self._compile(name, stripped)
        self.assertFalse(ir_stripped.faces[0].exact)
        self.assertTrue(ir_stripped.faces[0].residuals)


if __name__ == "__main__":
    unittest.main()
