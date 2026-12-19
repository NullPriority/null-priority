"""Compiler-wiring, fail-closed gating, and Scryfall ruling tests for ``p2_wire_b27_morph_disguise``."""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from quorune.compiler.p2_wire_b27_morph_disguise import (
    COMPONENT_POUCH_CAPABILITY,
    COMPONENT_POUCH_NAME,
)
# Constants migrated from p2_wire_b27_morph_disguise to p2_wire_specs/sb_1.json (except Component Pouch).
YEDORA_NAME = "Yedora, Grave Gardener"
HOODED_HYDRA_NAME = "Hooded Hydra"
GHASTLY_CONSCRIPTION_NAME = "Ghastly Conscription"
CLAY_GOLEM_NAME = "Clay Golem"
YEDORA_CAPABILITY = "trigger.dies.return_face_down_as_forest_land"
HOODED_HYDRA_CAPABILITY = "replacement.turn_face_up.hooded_hydra_five_plus_one_counters"
GHASTLY_CONSCRIPTION_CAPABILITY = "spell.graveyard.exile_creatures_shuffle_manifest"
CLAY_GOLEM_CAPABILITY = "activated.die_roll.clay_golem_monstrosity_x"
P2_FACE_HANDLERS = tuple(h for h in discover_p2_face_handlers() if h.source == "p2_wire_b27_morph_disguise")
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import (
    CapabilityRegistry,
    DEFAULT_CAPABILITY_REGISTRY,
    load_default_capability_registry,
)
from quorune.rules.p2_b27_morph_disguise import (
    activate_clay_golem_monstrosity,
    can_turn_up_manifested_card,
    hooded_hydra_dies_snake_tokens,
    hooded_hydra_etb_counters,
    hooded_hydra_face_down_characteristics,
    hooded_hydra_turn_up_replacement,
    project_ghastly_conscription_for_viewer,
    resolve_clay_golem_berserk,
    resolve_clay_golem_monstrosity,
    resolve_component_pouch_mana,
    resolve_component_pouch_roll,
    resolve_ghastly_conscription,
    resolve_yedora_return,
    state_replay_hash,
    trail_of_mystery_etb_search_decision,
    trail_of_mystery_turn_up_pump_spec,
    turn_up_yedora_forest,
    yedora_death_trigger_eligible,
    yedora_face_down_forest_characteristics,
)

PINNED_DB = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)

PROFILE = "commander_review"

_NEW_CAP_SPECS: tuple[dict[str, object], ...] = (
    {
        "id": YEDORA_CAPABILITY,
        "official_rules": ["603.2", "708.2", "708.8"],
        "dependencies": [
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        ],
        "implementation_components": [
            "quorune.rules.p2_b27_morph_disguise.yedora_face_down_forest_characteristics",
            "quorune.rules.p2_b27_morph_disguise.yedora_death_trigger_eligible",
            "quorune.rules.p2_b27_morph_disguise.resolve_yedora_return",
            "quorune.rules.p2_b27_morph_disguise.turn_up_yedora_forest",
            "quorune.compiler.p2_wire_b27_morph_disguise.compile_yedora_faces",
        ],
        "tests": [
            "tests.test_p2_wire_b27_morph_disguise.P2WireB27MorphDisguiseTests.test_p2_wire_b27_morph_disguise_yedora_exact_and_fail_closed",
            "tests.test_p2_wire_b27_morph_disguise.P2WireB27MorphDisguiseTests.test_p2_wire_b27_morph_disguise_yedora_rulings",
        ],
    },
    {
        "id": HOODED_HYDRA_CAPABILITY,
        "official_rules": ["614.1", "702.37e", "708.2"],
        "dependencies": [
            "casting.morph.fixed_mana",
        ],
        "implementation_components": [
            "quorune.rules.p2_b27_morph_disguise.hooded_hydra_face_down_characteristics",
            "quorune.rules.p2_b27_morph_disguise.hooded_hydra_etb_counters",
            "quorune.rules.p2_b27_morph_disguise.hooded_hydra_turn_up_replacement",
            "quorune.rules.p2_b27_morph_disguise.hooded_hydra_dies_snake_tokens",
            "quorune.compiler.p2_wire_b27_morph_disguise.compile_hooded_hydra_faces",
        ],
        "tests": [
            "tests.test_p2_wire_b27_morph_disguise.P2WireB27MorphDisguiseTests.test_p2_wire_b27_morph_disguise_hooded_hydra_exact_and_fail_closed",
            "tests.test_p2_wire_b27_morph_disguise.P2WireB27MorphDisguiseTests.test_p2_wire_b27_morph_disguise_hooded_hydra_rulings",
        ],
    },
    {
        "id": GHASTLY_CONSCRIPTION_CAPABILITY,
        "official_rules": ["701.34", "708.2", "708.5"],
        "dependencies": [
            "keyword_action.manifest.card",
        ],
        "implementation_components": [
            "quorune.rules.p2_b27_morph_disguise.resolve_ghastly_conscription",
            "quorune.rules.p2_b27_morph_disguise.project_ghastly_conscription_for_viewer",
            "quorune.rules.p2_b27_morph_disguise.can_turn_up_manifested_card",
            "quorune.compiler.p2_wire_b27_morph_disguise.compile_ghastly_conscription_faces",
        ],
        "tests": [
            "tests.test_p2_wire_b27_morph_disguise.P2WireB27MorphDisguiseTests.test_p2_wire_b27_morph_disguise_ghastly_conscription_exact_and_fail_closed",
            "tests.test_p2_wire_b27_morph_disguise.P2WireB27MorphDisguiseTests.test_p2_wire_b27_morph_disguise_ghastly_conscription_rulings",
        ],
    },
    {
        "id": COMPONENT_POUCH_CAPABILITY,
        "official_rules": ["605.1", "706.2"],
        "dependencies": [
            "random.die.controller_extra_ignore_lowest",
        ],
        "implementation_components": [
            "quorune.rules.p2_b27_morph_disguise.resolve_component_pouch_mana",
            "quorune.rules.p2_b27_morph_disguise.resolve_component_pouch_roll",
            "quorune.compiler.p2_wire_b27_morph_disguise.compile_component_pouch_faces",
        ],
        "tests": [
            "tests.test_p2_wire_b27_morph_disguise.P2WireB27MorphDisguiseTests.test_p2_wire_b27_morph_disguise_component_pouch_exact_and_fail_closed",
            "tests.test_p2_wire_b27_morph_disguise.P2WireB27MorphDisguiseTests.test_p2_wire_b27_morph_disguise_component_pouch_rulings",
        ],
    },
    {
        "id": CLAY_GOLEM_CAPABILITY,
        "official_rules": ["602.1", "701.37", "706.2"],
        "dependencies": [
            "activation.mana_cost.static_generic",
            "permanent.designation.monstrous",
            "random.die.controller_extra_ignore_lowest",
        ],
        "implementation_components": [
            "quorune.rules.p2_b27_morph_disguise.activate_clay_golem_monstrosity",
            "quorune.rules.p2_b27_morph_disguise.resolve_clay_golem_monstrosity",
            "quorune.rules.p2_b27_morph_disguise.resolve_clay_golem_berserk",
            "quorune.compiler.p2_wire_b27_morph_disguise.compile_clay_golem_faces",
        ],
        "tests": [
            "tests.test_p2_wire_b27_morph_disguise.P2WireB27MorphDisguiseTests.test_p2_wire_b27_morph_disguise_clay_golem_exact_and_fail_closed",
            "tests.test_p2_wire_b27_morph_disguise.P2WireB27MorphDisguiseTests.test_p2_wire_b27_morph_disguise_clay_golem_rulings",
        ],
    },
)

ALL_NEW_CAP_IDS: tuple[str, ...] = tuple(str(spec["id"]) for spec in _NEW_CAP_SPECS)


def _trusted_row(spec: dict[str, object]) -> dict[str, object]:
    cap_id = str(spec["id"])
    tests = list(spec["tests"])
    return {
        "applicability": {
            "summary": f"Dedicated P2 b27_morph_disguise capability {cap_id}.",
            "inputs": ["pinned catalog oracle face IR and validated helper contract"],
            "outputs": ["exact fail-closed OracleFaceIR lowering"],
            "exclusions": ["unmatched oracle text or missing trusted dependencies"],
        },
        "blockers": [],
        "dependencies": list(spec["dependencies"]),
        "dependency_fail_closed_rationale": f"Verified fail-closed gating in {tests[0]}.",
        "dependency_fail_closed_status": "passed",
        "id": cap_id,
        "implementation_components": list(spec["implementation_components"]),
        "implementation_mutation_rationale": f"Verified ruling invariants in {tests[1]}.",
        "implementation_mutation_status": "killed",
        "interaction_tests": tests,
        "multiplayer_tests": tests,
        "negative_tests": [tests[0]],
        "official_rules": list(spec["official_rules"]),
        "positive_tests": tests,
        "privacy_tests": tests,
        "replay_tests": tests,
        "required_evidence": [
            "positive",
            "negative",
            "interaction",
            "multiplayer",
            "privacy",
            "replay",
        ],
        "status": "trusted",
        "supported_profiles": ["traditional", "commander_duel", "commander_review"],
        "version": 1,
    }


def _build_temp_registry(
    base_data: dict[str, object],
    tmp_dir: Path,
    filename: str,
    *,
    include_ids: tuple[str, ...],
    omit_id: str | None = None,
    evidence_fingerprint: str | None = None,
) -> CapabilityRegistry:
    payload = json.loads(json.dumps(base_data))
    caps = list(payload["capabilities"])
    drop = set(ALL_NEW_CAP_IDS) if omit_id is None else {omit_id}
    if include_ids:
        drop = {omit_id} if omit_id is not None else set()
    caps = [row for row in caps if row["id"] not in drop]
    existing = {row["id"] for row in caps}
    for spec in _NEW_CAP_SPECS:
        cid = str(spec["id"])
        if cid in include_ids and cid != omit_id and cid not in existing:
            caps.append(_trusted_row(spec))
    payload["capabilities"] = caps
    target = tmp_dir / filename
    target.write_text(json.dumps(payload), encoding="utf-8")
    registry = CapabilityRegistry.from_path(target)
    if evidence_fingerprint is not None:
        registry._evidence_fingerprint = evidence_fingerprint
    return registry


class P2WireB27MorphDisguiseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls._tmp_path = Path(cls._tmp.name)
        cls.base_data = json.loads(Path(DEFAULT_CAPABILITY_REGISTRY).read_text(encoding="utf-8"))
        cls._evidence_fingerprint = load_default_capability_registry()._evidence_fingerprint
        cls.reg_with_caps = _build_temp_registry(
            cls.base_data,
            cls._tmp_path,
            "reg_with_caps.json",
            include_ids=ALL_NEW_CAP_IDS,
            evidence_fingerprint=cls._evidence_fingerprint,
        )
        cls.db = CardDatabase(PINNED_DB)
        cls.addClassCleanup(cls.db.close)
        cls.addClassCleanup(cls._tmp.cleanup)

    def _reg_without_cap(self, cap_id: str) -> CapabilityRegistry:
        safe = cap_id.replace(".", "_")
        return _build_temp_registry(
            self.base_data,
            self._tmp_path,
            f"reg_without_{safe}.json",
            include_ids=ALL_NEW_CAP_IDS,
            omit_id=cap_id,
            evidence_fingerprint=self._evidence_fingerprint,
        )

    def _assert_wired_exact_and_fail_closed(
        self,
        card_name: str,
        cap_id: str,
        expected_node_count: int,
        expected_exact_node_indices: tuple[int, ...],
        expected_wired_node_indices: tuple[int, ...],
    ) -> None:
        rec = self.db.lookup(card_name)

        ir_exact = compile_oracle_card(
            rec,
            capability_registry=self.reg_with_caps,
            capability_profile=PROFILE,
        )
        self.assertEqual(ir_exact.status, "exact", f"{card_name} should compile exact under reg_with_caps")
        self.assertEqual(ir_exact.material_residuals, (), f"{card_name} should have no material residuals")
        face = ir_exact.faces[0]
        self.assertEqual(len(face.nodes), expected_node_count)
        for idx in expected_exact_node_indices:
            self.assertTrue(face.nodes[idx].exact)
            self.assertEqual(face.nodes[idx].residual_ids, ())
        for idx in expected_wired_node_indices:
            self.assertTrue(face.nodes[idx].exact)
            self.assertFalse(face.nodes[idx].lowerable)
            self.assertEqual(face.nodes[idx].residual_ids, ())
            self.assertIn(cap_id, face.nodes[idx].capability_dependencies)

        programs = generated_programs(
            self.db,
            rec,
            capability_registry=self.reg_with_caps,
            capability_profile=PROFILE,
        )
        for prog in programs:
            self.assertTrue(prog.key)

        ir_missing = compile_oracle_card(
            rec,
            capability_registry=self._reg_without_cap(cap_id),
            capability_profile=PROFILE,
        )
        self.assertNotEqual(ir_missing.status, "exact")
        missing_blockers = {b for r in ir_missing.material_residuals for b in r.blockers}
        self.assertIn(f"capability:missing:{cap_id}", missing_blockers)

        ir_none = compile_oracle_card(
            rec,
            capability_registry=None,
            capability_profile=PROFILE,
        )
        self.assertNotEqual(ir_none.status, "exact")
        none_blockers = {b for r in ir_none.material_residuals for b in r.blockers}
        self.assertIn(f"capability:{cap_id}", none_blockers)

    def test_p2_wire_b27_morph_disguise_discovery_and_trail_of_mystery_preserved(self) -> None:
        discovered = discover_p2_face_handlers(refresh=True)
        sources = {h.source for h in discovered}
        self.assertIn("p2_wire_b27_morph_disguise", sources)
        self.assertEqual(len(P2_FACE_HANDLERS), 5)

        rec = self.db.lookup("Trail of Mystery")
        ir = compile_oracle_card(rec, capability_registry=self.reg_with_caps, capability_profile=PROFILE)
        self.assertEqual(ir.status, "exact")
        self.assertEqual(ir.material_residuals, ())
        self.assertEqual(len(ir.faces[0].nodes), 2)
        self.assertEqual(ir.faces[0].nodes[0].template_id, "fixed-typed-effect-face-down-entry-v1")
        self.assertEqual(ir.faces[0].nodes[1].template_id, "fixed-typed-effect-public-face-up-trigger-v1")

    def test_p2_wire_b27_morph_disguise_yedora_exact_and_fail_closed(self) -> None:
        self._assert_wired_exact_and_fail_closed(
            YEDORA_NAME, YEDORA_CAPABILITY, 1, (), (0,)
        )

    def test_p2_wire_b27_morph_disguise_yedora_rulings(self) -> None:
        chars = yedora_face_down_forest_characteristics()
        self.assertEqual(chars["name"], "")
        self.assertEqual(chars["colors"], [])
        self.assertEqual(chars["card_types"], ["Land"])
        self.assertEqual(chars["subtypes"], ["Forest"])
        self.assertEqual(chars["abilities"], ["{T}: Add {G}."])

        self.assertFalse(
            yedora_death_trigger_eligible(
                yedora_object_id="y1",
                yedora_controller="p1",
                dying_object_id="y1",
                dying_controller="p1",
                is_token=False,
                is_creature=True,
            )
        )
        res = resolve_yedora_return(
            yedora_object_id="y1",
            yedora_controller="p1",
            dying_card={"object_id": "c1", "controller": "p1", "owner": "p2", "is_creature": True, "name": "Morph Bear", "morph_cost": "{2}"},
        )
        self.assertTrue(res["returned"])
        self.assertEqual(res["controller"], "p2")
        flipped = turn_up_yedora_forest(res, paid_morph_cost=True)
        self.assertFalse(flipped["forest_land_overlay"])
        self.assertEqual(flipped["restored_name"], "Morph Bear")

    def test_p2_wire_b27_morph_disguise_hooded_hydra_exact_and_fail_closed(self) -> None:
        self._assert_wired_exact_and_fail_closed(
            HOODED_HYDRA_NAME, HOODED_HYDRA_CAPABILITY, 4, (0, 1, 2), (3,)
        )

    def test_p2_wire_b27_morph_disguise_hooded_hydra_rulings(self) -> None:
        fd = hooded_hydra_face_down_characteristics()
        self.assertEqual(fd["power"], 2)
        self.assertEqual(fd["toughness"], 2)
        self.assertEqual(hooded_hydra_etb_counters(3), 3)
        rep_morph = hooded_hydra_turn_up_replacement(1, via_morph=True)
        self.assertFalse(rep_morph["uses_stack"])
        self.assertTrue(rep_morph["is_replacement"])
        self.assertEqual(rep_morph["total_plus_one_counters"], 6)
        rep_other = hooded_hydra_turn_up_replacement(0, via_morph=False)
        self.assertEqual(rep_other["counters_added"], 5)
        toks = hooded_hydra_dies_snake_tokens(source_ref="h1", controller="p1", plus_one_counters_lki=6)
        self.assertEqual(toks["quantity"], 6)

    def test_p2_wire_b27_morph_disguise_ghastly_conscription_exact_and_fail_closed(self) -> None:
        self._assert_wired_exact_and_fail_closed(
            GHASTLY_CONSCRIPTION_NAME, GHASTLY_CONSCRIPTION_CAPABILITY, 1, (), (0,)
        )

    def test_p2_wire_b27_morph_disguise_ghastly_conscription_rulings(self) -> None:
        gy = [
            {"object_id": "c1", "name": "Bear", "is_creature": True, "owner": "p2", "mana_cost": "{1}{G}"},
            {"object_id": "c2", "name": "Spell", "is_creature": False, "owner": "p2", "mana_cost": "{U}"},
        ]
        res1 = resolve_ghastly_conscription(caster_seat="p1", target_player="p2", graveyard_cards=gy, rng_seed=42)
        res2 = resolve_ghastly_conscription(caster_seat="p1", target_player="p2", graveyard_cards=gy, rng_seed=42)
        self.assertEqual(state_replay_hash(res1), state_replay_hash(res2))
        self.assertEqual(res1["exiled_count"], 1)
        perm = res1["manifested"][0]
        self.assertTrue(project_ghastly_conscription_for_viewer(perm, "p1")["can_inspect"])
        self.assertFalse(project_ghastly_conscription_for_viewer(perm, "p2")["can_inspect"])
        self.assertNotIn("printed_name", project_ghastly_conscription_for_viewer(perm, "p2"))
        turn = can_turn_up_manifested_card(dict(perm, has_abilities=False))
        self.assertTrue(turn["can_turn_up"])
        self.assertEqual(turn["methods"], ("mana_cost",))

    def test_p2_wire_b27_morph_disguise_component_pouch_exact_and_fail_closed(self) -> None:
        self._assert_wired_exact_and_fail_closed(
            COMPONENT_POUCH_NAME, COMPONENT_POUCH_CAPABILITY, 4, (), (0, 1, 2, 3)
        )

    def test_p2_wire_b27_morph_disguise_component_pouch_rulings(self) -> None:
        mana = resolve_component_pouch_mana(source_ref="cp1", tapped=False, component_counters=2, chosen_colors=("G", "U"))
        self.assertEqual(mana["mana_added"], ("G", "U"))
        self.assertEqual(mana["component_counters_after"], 1)
        with self.assertRaises(ValueError):
            resolve_component_pouch_mana(source_ref="cp1", tapped=False, component_counters=2, chosen_colors=("G", "G"))
        low = resolve_component_pouch_roll(source_ref="cp1", tapped=False, component_counters=0, natural_roll=9)
        self.assertEqual(low["counters_added"], 1)
        high = resolve_component_pouch_roll(source_ref="cp1", tapped=False, component_counters=0, natural_roll=3, extra_rolls=(10,))
        self.assertEqual(high["counters_added"], 2)

    def test_p2_wire_b27_morph_disguise_clay_golem_exact_and_fail_closed(self) -> None:
        self._assert_wired_exact_and_fail_closed(
            CLAY_GOLEM_NAME, CLAY_GOLEM_CAPABILITY, 2, (1,), (0,)
        )

    def test_p2_wire_b27_morph_disguise_clay_golem_rulings(self) -> None:
        act = activate_clay_golem_monstrosity(source_ref="cg1", mana_paid=6, natural_roll=2, extra_rolls=(7,), already_monstrous=True)
        self.assertTrue(act["die_rolled_as_cost"])
        self.assertEqual(act["rolled_x"], 7)
        already = resolve_clay_golem_monstrosity(source_ref="cg1", rolled_x=7, on_battlefield=True, is_monstrous=True, current_plus_one_counters=3, previous_monstrous_value=3)
        self.assertFalse(already["became_monstrous"])
        self.assertFalse(already["berserk_triggered"])
        first = resolve_clay_golem_monstrosity(source_ref="cg1", rolled_x=5, on_battlefield=True, is_monstrous=False, current_plus_one_counters=0)
        self.assertTrue(first["became_monstrous"])
        self.assertTrue(first["berserk_triggered"])
        self.assertEqual(first["total_plus_one_counters"], 5)
        self.assertTrue(resolve_clay_golem_berserk(target_ref="t1", target_on_battlefield=True)["destroyed"])
        self.assertFalse(resolve_clay_golem_berserk(target_ref="t1", target_on_battlefield=True, target_indestructible=True)["destroyed"])
        self.assertEqual(trail_of_mystery_turn_up_pump_spec()["power"], 2)
        self.assertTrue(
            trail_of_mystery_etb_search_decision(
                source_controller="p1",
                entering_controller="p1",
                face_down=True,
                is_creature=True,
                library_cards=[{"ref": "b1", "type_line": "Basic Land — Forest"}],
                chosen_basic_ref="b1",
            )["shuffled"]
        )


if __name__ == "__main__":
    unittest.main()
