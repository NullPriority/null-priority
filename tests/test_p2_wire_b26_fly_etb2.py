"""Compiler-wiring, fail-closed gating, and Scryfall ruling tests for ``p2_wire_b26_fly_etb2``."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import random
import tempfile
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_b26_fly_etb2 to p2_wire_specs/sb_1.json.
BLOODLORD_NAME = "Bloodlord of Vaasgoth"
CELES_NAME = "Celes, Rune Knight"
EBONY_FLY_NAME = "Ebony Fly"
ESIX_NAME = "Esix, Fractal Bloom"
ESTINIEN_NAME = "Estinien Varlineau"
FELISA_NAME = "Felisa, Fang of Silverquill"
GUARDIAN_SCALELORD_NAME = "Guardian Scalelord"
HARPER_RECRUITER_NAME = "Harper Recruiter"
BLOODLORD_CAPABILITY = "trigger.spell_cast.grant_vampire_bloodthirst_three"
CELES_CAPABILITY = "trigger.etb.batch_graveyard_entry_team_counter"
EBONY_FLY_CAPABILITY = "activated.die_roll.ebony_fly_optional_animate"
ESIX_CAPABILITY = "replacement.token_creation.first_each_turn_creature_copy"
ESTINIEN_CAPABILITY = "trigger.second_main.combat_hit_dragon_draw_lose_life"
FELISA_CAPABILITY = "trigger.dies.nontoken_counters_to_inkling_tokens"
GUARDIAN_SCALELORD_CAPABILITY = "trigger.backup.attack_reanimate_nonland_mv_le_power"
HARPER_RECRUITER_CAPABILITY = "trigger.attack.look_four_party_reveal_random_bottom"
P2_FACE_HANDLERS = tuple(h for h in discover_p2_face_handlers() if h.source == "p2_wire_b26_fly_etb2")
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import (
    CapabilityRegistry,
    DEFAULT_CAPABILITY_REGISTRY,
    load_default_capability_registry,
)
from quorune.rules.p2_b26_fly_etb2 import (
    EsixTurnState,
    bloodlord_grants_bloodthirst,
    celes_graveyard_entry_triggers,
    ebony_fly_entry_state,
    estinien_noncreature_cast_triggers,
    felisa_total_counters,
    is_legal_ebony_fly_attack_target,
    is_legal_scalelord_reanimate_target,
    record_token_created_before_esix,
    resolve_bloodlord_bloodthirst_entry,
    resolve_celes_counter_trigger,
    resolve_celes_etb,
    resolve_ebony_fly_animate,
    resolve_ebony_fly_attack_trigger,
    resolve_esix_token_creation,
    resolve_estinien_cast_trigger,
    resolve_estinien_second_main,
    resolve_felisa_death_trigger,
    resolve_felisa_mentor,
    resolve_guardian_scalelord_backup,
    resolve_harper_recruiter_attack,
    resolve_scalelord_attack_reanimate,
    snapshot_guardian_scalelord_backup,
    validate_harper_recruiter_picks,
)
from common import resolve_pinned_card_db

PINNED_DB = resolve_pinned_card_db()

PROFILE = "commander_review"

_NEW_CAP_SPECS: tuple[dict[str, object], ...] = (
    {
        "id": BLOODLORD_CAPABILITY,
        "official_rules": ["603.2", "702.9", "702.54a"],
        "dependencies": [
            "counter.producer.bloodthirst",
            "trigger.event.normalized_spell_cast",
            "trigger.placement.apnap",
        ],
        "implementation_components": [
            "quorune.rules.p2_b26_fly_etb2.bloodlord_grants_bloodthirst",
            "quorune.rules.p2_b26_fly_etb2.resolve_bloodlord_bloodthirst_entry",
            "quorune.compiler.p2_wire_b26_fly_etb2.compile_bloodlord_faces",
        ],
        "tests": [
            "tests.test_p2_wire_b26_fly_etb2.P2WireB26FlyEtb2Tests.test_p2_wire_b26_fly_etb2_bloodlord_exact_and_fail_closed",
            "tests.test_p2_wire_b26_fly_etb2.P2WireB26FlyEtb2Tests.test_p2_wire_b26_fly_etb2_bloodlord_rulings",
        ],
    },
    {
        "id": CELES_CAPABILITY,
        "official_rules": ["603.2c", "603.4"],
        "dependencies": [
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        ],
        "implementation_components": [
            "quorune.rules.p2_b26_fly_etb2.resolve_celes_etb",
            "quorune.rules.p2_b26_fly_etb2.celes_graveyard_entry_triggers",
            "quorune.rules.p2_b26_fly_etb2.resolve_celes_counter_trigger",
            "quorune.compiler.p2_wire_b26_fly_etb2.compile_celes_faces",
        ],
        "tests": [
            "tests.test_p2_wire_b26_fly_etb2.P2WireB26FlyEtb2Tests.test_p2_wire_b26_fly_etb2_celes_exact_and_fail_closed",
            "tests.test_p2_wire_b26_fly_etb2.P2WireB26FlyEtb2Tests.test_p2_wire_b26_fly_etb2_celes_rulings",
        ],
    },
    {
        "id": EBONY_FLY_CAPABILITY,
        "official_rules": ["602.1", "706.2"],
        "dependencies": [
            "activation.mana_cost.static_generic",
            "random.die.controller_extra_ignore_lowest",
        ],
        "implementation_components": [
            "quorune.rules.p2_b26_fly_etb2.ebony_fly_entry_state",
            "quorune.rules.p2_b26_fly_etb2.resolve_ebony_fly_animate",
            "quorune.rules.p2_b26_fly_etb2.is_legal_ebony_fly_attack_target",
            "quorune.rules.p2_b26_fly_etb2.resolve_ebony_fly_attack_trigger",
            "quorune.compiler.p2_wire_b26_fly_etb2.compile_ebony_fly_faces",
        ],
        "tests": [
            "tests.test_p2_wire_b26_fly_etb2.P2WireB26FlyEtb2Tests.test_p2_wire_b26_fly_etb2_ebony_fly_exact_and_fail_closed",
            "tests.test_p2_wire_b26_fly_etb2.P2WireB26FlyEtb2Tests.test_p2_wire_b26_fly_etb2_ebony_fly_rulings",
        ],
    },
    {
        "id": ESIX_CAPABILITY,
        "official_rules": ["614.1", "707.2", "704.5j"],
        "dependencies": [
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        ],
        "implementation_components": [
            "quorune.rules.p2_b26_fly_etb2.record_token_created_before_esix",
            "quorune.rules.p2_b26_fly_etb2.can_apply_esix_replacement",
            "quorune.rules.p2_b26_fly_etb2.resolve_esix_token_creation",
            "quorune.compiler.p2_wire_b26_fly_etb2.compile_esix_faces",
        ],
        "tests": [
            "tests.test_p2_wire_b26_fly_etb2.P2WireB26FlyEtb2Tests.test_p2_wire_b26_fly_etb2_esix_exact_and_fail_closed",
            "tests.test_p2_wire_b26_fly_etb2.P2WireB26FlyEtb2Tests.test_p2_wire_b26_fly_etb2_esix_rulings",
        ],
    },
    {
        "id": ESTINIEN_CAPABILITY,
        "official_rules": ["505.1", "603.2"],
        "dependencies": [
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        ],
        "implementation_components": [
            "quorune.rules.p2_b26_fly_etb2.estinien_noncreature_cast_triggers",
            "quorune.rules.p2_b26_fly_etb2.resolve_estinien_cast_trigger",
            "quorune.rules.p2_b26_fly_etb2.estinien_second_main_count",
            "quorune.rules.p2_b26_fly_etb2.resolve_estinien_second_main",
            "quorune.compiler.p2_wire_b26_fly_etb2.compile_estinien_faces",
        ],
        "tests": [
            "tests.test_p2_wire_b26_fly_etb2.P2WireB26FlyEtb2Tests.test_p2_wire_b26_fly_etb2_estinien_exact_and_fail_closed",
            "tests.test_p2_wire_b26_fly_etb2.P2WireB26FlyEtb2Tests.test_p2_wire_b26_fly_etb2_estinien_rulings",
        ],
    },
    {
        "id": FELISA_CAPABILITY,
        "official_rules": ["603.10a", "702.134"],
        "dependencies": [
            "counter.producer.mentor",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        ],
        "implementation_components": [
            "quorune.rules.p2_b26_fly_etb2.felisa_mentor_can_target",
            "quorune.rules.p2_b26_fly_etb2.resolve_felisa_mentor",
            "quorune.rules.p2_b26_fly_etb2.felisa_total_counters",
            "quorune.rules.p2_b26_fly_etb2.resolve_felisa_death_trigger",
            "quorune.compiler.p2_wire_b26_fly_etb2.compile_felisa_faces",
        ],
        "tests": [
            "tests.test_p2_wire_b26_fly_etb2.P2WireB26FlyEtb2Tests.test_p2_wire_b26_fly_etb2_felisa_exact_and_fail_closed",
            "tests.test_p2_wire_b26_fly_etb2.P2WireB26FlyEtb2Tests.test_p2_wire_b26_fly_etb2_felisa_rulings",
        ],
    },
    {
        "id": GUARDIAN_SCALELORD_CAPABILITY,
        "official_rules": ["603.2", "702.165"],
        "dependencies": [
            "trigger.keyword.backup",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        ],
        "implementation_components": [
            "quorune.rules.p2_b26_fly_etb2.snapshot_guardian_scalelord_backup",
            "quorune.rules.p2_b26_fly_etb2.resolve_guardian_scalelord_backup",
            "quorune.rules.p2_b26_fly_etb2.is_legal_scalelord_reanimate_target",
            "quorune.rules.p2_b26_fly_etb2.resolve_scalelord_attack_reanimate",
            "quorune.compiler.p2_wire_b26_fly_etb2.compile_guardian_scalelord_faces",
        ],
        "tests": [
            "tests.test_p2_wire_b26_fly_etb2.P2WireB26FlyEtb2Tests.test_p2_wire_b26_fly_etb2_guardian_scalelord_exact_and_fail_closed",
            "tests.test_p2_wire_b26_fly_etb2.P2WireB26FlyEtb2Tests.test_p2_wire_b26_fly_etb2_guardian_scalelord_rulings",
        ],
    },
    {
        "id": HARPER_RECRUITER_CAPABILITY,
        "official_rules": ["603.2", "702.9"],
        "dependencies": [
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        ],
        "implementation_components": [
            "quorune.rules.p2_b26_fly_etb2.validate_harper_recruiter_picks",
            "quorune.rules.p2_b26_fly_etb2.resolve_harper_recruiter_attack",
            "quorune.compiler.p2_wire_b26_fly_etb2.compile_harper_recruiter_faces",
        ],
        "tests": [
            "tests.test_p2_wire_b26_fly_etb2.P2WireB26FlyEtb2Tests.test_p2_wire_b26_fly_etb2_harper_recruiter_exact_and_fail_closed",
            "tests.test_p2_wire_b26_fly_etb2.P2WireB26FlyEtb2Tests.test_p2_wire_b26_fly_etb2_harper_recruiter_rulings",
        ],
    },
)

ALL_NEW_CAP_IDS: tuple[str, ...] = tuple(str(spec["id"]) for spec in _NEW_CAP_SPECS)


def _trusted_row(spec: dict[str, object]) -> dict[str, object]:
    cap_id = str(spec["id"])
    tests = list(spec["tests"])  # type: ignore[arg-type]
    return {
        "applicability": {
            "summary": f"Dedicated P2 b26_fly_etb2 capability {cap_id}.",
            "inputs": ["pinned catalog oracle face IR and validated helper contract"],
            "outputs": ["exact fail-closed OracleFaceIR lowering"],
            "exclusions": ["unmatched oracle text or missing trusted dependencies"],
        },
        "blockers": [],
        "dependencies": list(spec["dependencies"]),  # type: ignore[arg-type]
        "dependency_fail_closed_rationale": f"Verified fail-closed gating in {tests[0]}.",
        "dependency_fail_closed_status": "passed",
        "id": cap_id,
        "implementation_components": list(spec["implementation_components"]),  # type: ignore[arg-type]
        "implementation_mutation_rationale": f"Verified ruling invariants in {tests[1]}.",
        "implementation_mutation_status": "killed",
        "interaction_tests": tests,
        "multiplayer_tests": tests,
        "negative_tests": [tests[0]],
        "official_rules": list(spec["official_rules"]),  # type: ignore[arg-type]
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
    if drop:
        changed = True
        while changed:
            changed = False
            for row in caps:
                cid = row["id"]
                if cid not in drop and drop.intersection(row.get("dependencies", ())):
                    drop.add(cid)
                    changed = True
    caps = [row for row in caps if row["id"] not in drop]
    existing = {row["id"] for row in caps}
    for spec in _NEW_CAP_SPECS:
        cid = str(spec["id"])
        if cid in include_ids and cid != omit_id and cid not in existing:
            caps.append(_trusted_row(spec))
    payload["capabilities"] = caps
    registry = CapabilityRegistry(payload)
    if evidence_fingerprint is not None:
        registry._evidence_fingerprint = evidence_fingerprint
    return registry


class P2WireB26FlyEtb2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls._tmp_path = Path(cls._tmp.name)
        cls.base_data = read_capability_registry_document(Path(DEFAULT_CAPABILITY_REGISTRY))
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
            self.assertEqual(prog.oracle_id, ir_exact.oracle_id)
            self.assertIsInstance(prog.active_zone, str)

        reg_missing = self._reg_without_cap(cap_id)
        ir_missing = compile_oracle_card(
            rec,
            capability_registry=reg_missing,
            capability_profile=PROFILE,
        )
        self.assertNotEqual(ir_missing.status, "exact")
        blockers_missing = {
            b for f in ir_missing.faces for r in f.residuals for b in r.blockers
        }
        self.assertTrue(any(cap_id in b for b in blockers_missing))

        ir_none = compile_oracle_card(
            rec,
            capability_registry=None,
            capability_profile=PROFILE,
        )
        self.assertNotEqual(ir_none.status, "exact")
        blockers_none = {
            b for f in ir_none.faces for r in f.residuals for b in r.blockers
        }
        self.assertTrue(any(cap_id in b for b in blockers_none))

    def test_p2_wire_b26_fly_etb2_registry_discovery(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        discovered_faces = {
            name for handler in handlers if handler.source == "p2_wire_b26_fly_etb2" for name in handler.face_names
        }
        expected_faces = {
            BLOODLORD_NAME,
            CELES_NAME,
            EBONY_FLY_NAME,
            ESIX_NAME,
            ESTINIEN_NAME,
            FELISA_NAME,
            GUARDIAN_SCALELORD_NAME,
            HARPER_RECRUITER_NAME,
        }
        self.assertEqual(len(P2_FACE_HANDLERS), 8)
        self.assertEqual(discovered_faces, expected_faces)

    def test_p2_wire_b26_fly_etb2_bloodlord_exact_and_fail_closed(self) -> None:
        self._assert_wired_exact_and_fail_closed(BLOODLORD_NAME, BLOODLORD_CAPABILITY, 3, (0, 1), (2,))

    def test_p2_wire_b26_fly_etb2_bloodlord_rulings(self) -> None:
        self.assertFalse(
            bloodlord_grants_bloodthirst("p1", {"controller": "p1", "cast": True, "types": ["creature"], "subtypes": ["Shapeshifter"]})
        )
        self.assertFalse(
            bloodlord_grants_bloodthirst("p1", {"controller": "p1", "cast": False, "types": ["creature"], "subtypes": ["Vampire"]})
        )
        self.assertFalse(
            bloodlord_grants_bloodthirst("p1", {"controller": "p1", "cast": True, "is_token": True, "types": ["creature"], "subtypes": ["Vampire"]})
        )
        self.assertTrue(
            bloodlord_grants_bloodthirst("p1", {"controller": "p1", "cast": True, "types": ["creature"], "subtypes": ["Vampire"]})
        )
        res = resolve_bloodlord_bloodthirst_entry("v1", (1,), opponent_damaged=True, bloodlord_grants=1)
        self.assertEqual(res["counters_placed"], 4)

    def test_p2_wire_b26_fly_etb2_celes_exact_and_fail_closed(self) -> None:
        self._assert_wired_exact_and_fail_closed(CELES_NAME, CELES_CAPABILITY, 2, (0,), (1,))

    def test_p2_wire_b26_fly_etb2_celes_rulings(self) -> None:
        res = resolve_celes_etb("celes", [{"id": "c1"}], (), [{"id": "l1"}])
        self.assertEqual(len(res.discarded_cards), 0)
        self.assertEqual(len(res.drawn_cards), 1)
        triggered, ids = celes_graveyard_entry_triggers(
            "celes",
            "p1",
            [
                {"id": "celes", "controller": "p1", "types": ["creature"], "from_zone": "graveyard"},
                {"id": "g1", "controller": "p1", "types": ["creature"], "from_zone": "graveyard"},
                {"id": "g2", "controller": "p1", "types": ["creature"], "cast_from_zone": "graveyard"},
            ],
        )
        self.assertTrue(triggered)
        self.assertEqual(ids, ("g1", "g2"))
        updated, affected = resolve_celes_counter_trigger(
            "celes",
            "p1",
            [{"id": "celes", "controller": "p1", "types": ["creature"]}, {"id": "opp", "controller": "p2", "types": ["creature"]}],
        )
        self.assertEqual(affected, ("celes",))
        self.assertEqual(updated[0]["counters"]["+1/+1"], 1)

    def test_p2_wire_b26_fly_etb2_ebony_fly_exact_and_fail_closed(self) -> None:
        self._assert_wired_exact_and_fail_closed(EBONY_FLY_NAME, EBONY_FLY_CAPABILITY, 4, (0, 1, 3), (2,))

    def test_p2_wire_b26_fly_etb2_ebony_fly_rulings(self) -> None:
        entered = ebony_fly_entry_state({"id": "ef", "types": ["artifact"]})
        self.assertTrue(entered["tapped"])
        res = resolve_ebony_fly_animate(
            "ef", "p1", 42, "k1", entered, accept_animate=True, result_modifier=2
        )
        self.assertEqual(res.modified_result, res.natural_result + 2)
        self.assertFalse(res.priority_window_after_roll)
        self.assertFalse(res.can_animate_later_without_reactivating)
        ok, reason = is_legal_ebony_fly_attack_target("ef", {"id": "ef", "types": ["creature"], "attacking": True})
        self.assertFalse(ok)
        self.assertEqual(reason, "cannot_target_self")
        creatures, status = resolve_ebony_fly_attack_trigger(
            "ef", "a1", {"a1": {"id": "a1", "types": ["creature"], "attacking": True}}
        )
        self.assertEqual(status, "resolved")
        self.assertIn("Flying", creatures["a1"]["granted_keywords_eot"])

    def test_p2_wire_b26_fly_etb2_esix_exact_and_fail_closed(self) -> None:
        self._assert_wired_exact_and_fail_closed(ESIX_NAME, ESIX_CAPABILITY, 2, (0,), (1,))

    def test_p2_wire_b26_fly_etb2_esix_rulings(self) -> None:
        state = EsixTurnState(controller_seat="p1", turn_number=1)
        declined = resolve_esix_token_creation(
            state,
            active_seat="p1",
            creator_seat="p1",
            token_quantity=1,
            original_token={"name": "Treasure"},
            esix_id="esix",
            accept=False,
        )
        self.assertTrue(declined["offered"])
        self.assertFalse(declined["applied"])
        self.assertTrue(declined["state"].replacement_offered_this_turn)
        legend = resolve_esix_token_creation(
            state,
            active_seat="p1",
            creator_seat="p1",
            token_quantity=2,
            original_token={"name": "Treasure"},
            esix_id="esix",
            chosen_creature={"id": "c1", "name": "Legend", "supertypes": ["Legendary"], "types": ["Creature"]},
            accept=True,
        )
        self.assertTrue(legend["applies_before_entry_modifiers"])
        self.assertTrue(legend["legend_rule_check_required"])
        blocked_state = record_token_created_before_esix(state, active_seat="p1", creator_seat="p1", token_quantity=1)
        self.assertTrue(blocked_state.tokens_created_before_esix)

    def test_p2_wire_b26_fly_etb2_estinien_exact_and_fail_closed(self) -> None:
        self._assert_wired_exact_and_fail_closed(ESTINIEN_NAME, ESTINIEN_CAPABILITY, 2, (0,), (1,))

    def test_p2_wire_b26_fly_etb2_estinien_rulings(self) -> None:
        self.assertTrue(estinien_noncreature_cast_triggers("p1", {"controller": "p1", "types": ["instant"]}))
        cast_res = resolve_estinien_cast_trigger("est", {"id": "est"}, triggering_spell_countered=True)
        self.assertTrue(cast_res["resolves_before_spell"])
        self.assertEqual(cast_res["updated_permanent"]["counters"]["+1/+1"], 1)
        m2 = resolve_estinien_second_main(
            "est",
            "est",
            "p1",
            "p1",
            "second_main",
            ("p1", "p2", "p3"),
            [
                {"is_combat": True, "amount": 3, "target_player": "p2", "source_id": "est", "source_subtypes": []},
                {"is_combat": True, "amount": 5, "target_player": "p3", "source_id": "d1", "source_subtypes": ["Dragon"]},
                {"is_combat": True, "amount": 2, "target_player": "p2", "source_id": "d1", "source_subtypes": ["Dragon"]},
            ],
        )
        self.assertEqual(m2["draw_cards"], 2)
        self.assertEqual(m2["lose_life"], 2)

    def test_p2_wire_b26_fly_etb2_felisa_exact_and_fail_closed(self) -> None:
        self._assert_wired_exact_and_fail_closed(FELISA_NAME, FELISA_CAPABILITY, 3, (0, 1), (2,))

    def test_p2_wire_b26_fly_etb2_felisa_rulings(self) -> None:
        updated, status, meta = resolve_felisa_mentor(
            "fel",
            "fel",
            mentor_current_power=None,
            mentor_last_known_power=3,
            target_creature={"id": "t1", "types": ["creature"], "attacking": True, "power": 2},
        )
        self.assertEqual(status, "resolved")
        self.assertTrue(meta["used_last_known_power"])
        self.assertEqual(updated["counters"]["+1/+1"], 1)
        self.assertEqual(felisa_total_counters({"counters": {"+1/+1": 2, "shield": 1}}), 3)
        death = resolve_felisa_death_trigger(
            "fel",
            "p1",
            {"controller": "p1", "types": ["creature"], "is_token": False, "counters": {"+1/+1": 2, "flying": 1}},
        )
        self.assertTrue(death["triggered"])
        self.assertEqual(death["quantity"], 3)
        self.assertTrue(death["tapped"])

    def test_p2_wire_b26_fly_etb2_guardian_scalelord_exact_and_fail_closed(self) -> None:
        self._assert_wired_exact_and_fail_closed(
            GUARDIAN_SCALELORD_NAME, GUARDIAN_SCALELORD_CAPABILITY, 3, (1,), (0, 2)
        )

    def test_p2_wire_b26_fly_etb2_guardian_scalelord_rulings(self) -> None:
        snap = snapshot_guardian_scalelord_backup("gs", gained_abilities_ignored=("Haste",))
        self.assertNotIn("Haste", snap.printed_abilities)
        self_res, self_granted = resolve_guardian_scalelord_backup(snap, {"id": "gs"})
        self.assertEqual(self_res["counters"]["+1/+1"], 1)
        self.assertEqual(self_granted, ())
        other_res, other_granted = resolve_guardian_scalelord_backup(snap, {"id": "other"})
        self.assertEqual(other_res["counters"]["+1/+1"], 1)
        self.assertEqual(other_granted, snap.printed_abilities)
        ok, _ = is_legal_scalelord_reanimate_target(
            {"id": "l1", "owner": "p1", "zone": "graveyard", "types": ["land"], "mana_value": 0},
            attacker_power=4,
            owner_seat="p1",
        )
        self.assertFalse(ok)
        reanim = resolve_scalelord_attack_reanimate(
            "gs",
            "gs",
            attacker_power=3,
            owner_seat="p1",
            graveyard=[{"id": "c1", "owner": "p1", "zone": "graveyard", "types": ["creature"], "mana_value": 3}],
            target_card_id="c1",
        )
        self.assertEqual(reanim["status"], "resolved")
        self.assertEqual(reanim["returned_card"]["zone"], "battlefield")

    def test_p2_wire_b26_fly_etb2_harper_recruiter_exact_and_fail_closed(self) -> None:
        self._assert_wired_exact_and_fail_closed(
            HARPER_RECRUITER_NAME, HARPER_RECRUITER_CAPABILITY, 2, (0,), (1,)
        )

    def test_p2_wire_b26_fly_etb2_harper_recruiter_rulings(self) -> None:
        lib = [
            {"id": "c1", "subtypes": ["Human", "Cleric"]},
            {"id": "c2", "subtypes": ["Rogue", "Warrior"]},
            {"id": "c3", "subtypes": ["Elf"]},
            {"id": "c4", "subtypes": ["Wizard"]},
            {"id": "c5", "subtypes": ["Beast"]},
        ]
        ok, reason = validate_harper_recruiter_picks(lib[:4], {"rogue": "c2", "warrior": "c2"})
        self.assertFalse(ok)
        self.assertEqual(reason, "duplicate_card_pick:c2")
        res = resolve_harper_recruiter_attack("hr", lib, {"cleric": "c1", "wizard": "c4"}, rng=random.Random(7))
        self.assertEqual({c["id"] for c in res.revealed_to_hand}, {"c1", "c4"})
        self.assertEqual({c["id"] for c in res.bottomed_cards}, {"c2", "c3"})
        self.assertFalse(res.is_shuffle_event)
