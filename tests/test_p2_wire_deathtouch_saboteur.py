"""Tests for P2 face-registry wiring of Deathtouch saboteurs & copy engines."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_deathtouch_saboteur to p2_wire_specs/sb_3.json.
ANHELO_DEPENDENCIES = ('casting.additional_cost.casualty_fixed', 'casting.grant.first_instant_sorcery_casualty_fixed')
ANHELO_NAME = 'Anhelo, the Painter'
ASHNOD_DEPENDENCIES = ('trigger.copy.activated_ability_with_permanent_sacrifice', 'trigger.placement.apnap')
ASHNOD_NAME = 'Ashnod the Uncaring'
SHADOW_DEPENDENCIES = ('combat.damage.player_optional_sacrifice_nonland_draw_mv_loss', 'trigger.event.normalized_damage', 'trigger.placement.apnap', 'zone.draw.library_to_hand')
SHADOW_NAME = 'Shadow, Mysterious Assassin'
SILAS_DEPENDENCIES = ('combat.damage.player_target_graveyard_artifact_cast_turn', 'trigger.event.normalized_damage', 'trigger.placement.apnap')
SILAS_NAME = 'Silas Renn, Seeker Adept'
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry
from quorune.rules.p2_deathtouch_saboteur import (
    CAPABILITY_ANHELO_FIRST_SPELL_CASUALTY,
    CAPABILITY_ASHNOD_SACRIFICE_ABILITY_COPY,
    CAPABILITY_SHADOW_THROW,
    CAPABILITY_SILAS_GRAVEYARD_ARTIFACT_CAST,
    FAMILY_ORACLE_IDS,
    consume_silas_cast_permission,
    evaluate_anhelo_casualty_payment,
    evaluate_damia_upkeep_trigger,
    grant_silas_artifact_cast_permission,
    resolve_ashnod_ability_copy,
    resolve_damia_upkeep_refill,
    resolve_reaver_combat_damage_trigger,
    resolve_shadow_throw_trigger,
)

DB_PATH = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
)
REGISTRY_PATH = (
    Path(__file__).resolve().parents[1]
    / "quorune"
    / "rules"
    / "capability-registry.json"
)

CAP_SPECS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        CAPABILITY_SHADOW_THROW,
        ("trigger.event.normalized_damage", "trigger.placement.apnap", "zone.draw.library_to_hand"),
    ),
    (
        CAPABILITY_SILAS_GRAVEYARD_ARTIFACT_CAST,
        ("trigger.event.normalized_damage", "trigger.placement.apnap"),
    ),
    (
        CAPABILITY_ANHELO_FIRST_SPELL_CASUALTY,
        ("casting.additional_cost.casualty_fixed",),
    ),
    (
        CAPABILITY_ASHNOD_SACRIFICE_ABILITY_COPY,
        ("trigger.placement.apnap",),
    ),
)

NEW_CAP_IDS: tuple[str, ...] = tuple(cap_id for cap_id, _ in CAP_SPECS)

WIRED_CARD_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (SHADOW_NAME, CAPABILITY_SHADOW_THROW, SHADOW_DEPENDENCIES),
    (SILAS_NAME, CAPABILITY_SILAS_GRAVEYARD_ARTIFACT_CAST, SILAS_DEPENDENCIES),
    (ANHELO_NAME, CAPABILITY_ANHELO_FIRST_SPELL_CASUALTY, ANHELO_DEPENDENCIES),
    (ASHNOD_NAME, CAPABILITY_ASHNOD_SACRIFICE_ABILITY_COPY, ASHNOD_DEPENDENCIES),
)


def _write_registry(tmpdir: Path, filename: str, payload: dict) -> CapabilityRegistry:
    path = tmpdir / filename
    raw = json.dumps(payload)
    path.write_text(raw, encoding="utf-8")
    registry = CapabilityRegistry.from_path(path)
    registry.mark_evidence_verified(hashlib.sha256(raw.encode("utf-8")).hexdigest())
    return registry


def _make_cap_entry(cap_id: str, dependencies: tuple[str, ...]) -> dict:
    return {
        "applicability": {
            "exclusions": [],
            "inputs": ["card oracle contract"],
            "outputs": ["typed p2_deathtouch_saboteur contract"],
            "summary": f"Temporary trusted test entry for {cap_id}.",
        },
        "blockers": [],
        "dependencies": list(dependencies),
        "dependency_fail_closed_rationale": "Covered by negative tests in test_p2_wire_deathtouch_saboteur.",
        "dependency_fail_closed_status": "passed",
        "id": cap_id,
        "implementation_components": ["quorune.compiler.p2_wire_deathtouch_saboteur"],
        "implementation_mutation_rationale": "Fail-closed line verification in p2_wire_deathtouch_saboteur.",
        "implementation_mutation_status": "killed",
        "interaction_tests": ["test_p2_wire_deathtouch_saboteur_all_six_exact_under_reg_with_caps"],
        "multiplayer_tests": ["test_p2_wire_deathtouch_saboteur_ruling_shadow_x_zero_and_lki_mv"],
        "negative_tests": ["test_p2_wire_deathtouch_saboteur_fail_closed_without_cap_or_registry"],
        "official_rules": ["603.2"],
        "positive_tests": ["test_p2_wire_deathtouch_saboteur_all_six_exact_under_reg_with_caps"],
        "privacy_tests": ["test_p2_wire_deathtouch_saboteur_ruling_damia_upkeep_recheck_and_multiplier"],
        "replay_tests": ["test_p2_wire_deathtouch_saboteur_generated_programs_contract"],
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


def _build_temp_registries(tmpdir: Path) -> tuple[CapabilityRegistry, dict[str, CapabilityRegistry]]:
    base = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    with_payload = copy.deepcopy(base)
    caps_list = with_payload["capabilities"]
    by_id = {entry["id"]: idx for idx, entry in enumerate(caps_list)}
    for cap_id, deps in CAP_SPECS:
        entry = _make_cap_entry(cap_id, deps)
        if cap_id in by_id:
            caps_list[by_id[cap_id]] = entry
        else:
            caps_list.append(entry)
    reg_with_caps = _write_registry(tmpdir, "reg_with_caps.json", with_payload)

    without_by_cap: dict[str, CapabilityRegistry] = {}
    for cap_id in NEW_CAP_IDS:
        without_payload = copy.deepcopy(with_payload)
        without_payload["capabilities"] = [
            entry for entry in without_payload["capabilities"] if entry["id"] != cap_id
        ]
        without_by_cap[cap_id] = _write_registry(tmpdir, f"without_{cap_id}.json", without_payload)
    return reg_with_caps, without_by_cap


class P2WireDeathtouchSaboteurTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory()
        cls.reg_with_caps, cls.reg_without_cap = _build_temp_registries(Path(cls._tmpdir.name))
        cls.db = CardDatabase(DB_PATH)
        cls.records = {name: cls.db.lookup(name) for name in FAMILY_ORACLE_IDS}

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls._tmpdir.cleanup()

    def test_p2_wire_deathtouch_saboteur_handlers_auto_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        sources = {name: handler.source for handler in handlers for name in handler.face_names}
        for name in (SHADOW_NAME, SILAS_NAME, ANHELO_NAME, ASHNOD_NAME):
            self.assertEqual(sources.get(name), "p2_wire_deathtouch_saboteur")
        self.assertNotIn("Damia, Sage of Stone", sources)
        self.assertNotIn("Liliana's Reaver", sources)

    def test_p2_wire_deathtouch_saboteur_all_six_exact_under_reg_with_caps(self) -> None:
        for name, expected_oid in FAMILY_ORACLE_IDS.items():
            record = self.records[name]
            self.assertEqual(record.oracle_id, expected_oid)
            ir = compile_oracle_card(
                record,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            )
            self.assertEqual(ir.status, "exact", msg=f"{name}: {ir.material_residuals}")
            self.assertEqual(ir.material_residuals, ())
            self.assertTrue(all(face.exact for face in ir.faces))

    def test_p2_wire_deathtouch_saboteur_node_contracts_and_sorted_deps(self) -> None:
        for name, cap_id, expected_deps in WIRED_CARD_SPECS:
            ir = compile_oracle_card(
                self.records[name],
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            )
            face = ir.faces[0]
            # Deathtouch node stays untouched and exact/lowerable.
            self.assertEqual(face.nodes[0].template_id, "printed-keyword-list-v1")
            self.assertTrue(face.nodes[0].exact)
            self.assertTrue(face.nodes[0].lowerable)

            # Wired node is exact, lowerable=False, with sorted dependencies.
            wired = face.nodes[1]
            self.assertTrue(wired.exact)
            self.assertFalse(wired.lowerable)
            self.assertEqual(wired.residual_ids, ())
            self.assertEqual(wired.capability_dependencies, tuple(sorted(expected_deps)))
            self.assertIn(cap_id, wired.capability_dependencies)
            self.assertTrue(wired.capability_fingerprint)

            if name == SILAS_NAME:
                # Partner sibling node stays untouched.
                self.assertEqual(face.nodes[2].template_id, "commander-pairing-eligibility-v1")
                self.assertTrue(face.nodes[2].exact)
                self.assertEqual(wired.target_schema["card_type"], "artifact")

    def test_p2_wire_deathtouch_saboteur_fail_closed_without_cap_or_registry(self) -> None:
        for name, cap_id, _ in WIRED_CARD_SPECS:
            record = self.records[name]
            ir_missing = compile_oracle_card(
                record,
                capability_registry=self.reg_without_cap[cap_id],
                capability_profile="commander_review",
            )
            self.assertNotEqual(ir_missing.status, "exact", msg=name)
            self.assertTrue(ir_missing.material_residuals, msg=name)
            blockers = {b for res in ir_missing.material_residuals for b in res.blockers}
            self.assertIn(f"capability:missing:{cap_id}", blockers)

            ir_none = compile_oracle_card(
                record,
                capability_registry=None,
                capability_profile="commander_review",
            )
            self.assertNotEqual(ir_none.status, "exact", msg=name)
            self.assertTrue(ir_none.material_residuals, msg=name)

    def test_p2_wire_deathtouch_saboteur_generated_programs_contract(self) -> None:
        expected_counts = {
            "Damia, Sage of Stone": 3,
            "Liliana's Reaver": 2,
            "Shadow, Mysterious Assassin": 1,
            "Silas Renn, Seeker Adept": 2,
            "Anhelo, the Painter": 1,
            "Ashnod the Uncaring": 1,
        }
        for name, expected_count in expected_counts.items():
            programs = generated_programs(
                self.db,
                self.records[name],
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            )
            self.assertIsInstance(programs, list)
            self.assertEqual(len(programs), expected_count, msg=name)

    def test_p2_wire_deathtouch_saboteur_ruling_damia_upkeep_recheck_and_multiplier(self) -> None:
        # 2011-09-22: >= 7 cards at beginning of upkeep does not trigger.
        self.assertFalse(evaluate_damia_upkeep_trigger(7).should_trigger)
        self.assertTrue(evaluate_damia_upkeep_trigger(4).should_trigger)
        # 2011-09-22: >= 7 on resolution has no effect; Thought Reflection doubles 3 -> 6.
        self.assertEqual(resolve_damia_upkeep_refill(7).cards_to_draw, 0)
        self.assertEqual(resolve_damia_upkeep_refill(4, draw_multiplier=2).cards_to_draw, 6)

    def test_p2_wire_deathtouch_saboteur_ruling_reaver_empty_hand_still_creates_token(self) -> None:
        # 2013-07-01: Empty hand still creates the tapped 2/2 black Zombie token.
        res = resolve_reaver_combat_damage_trigger(
            source_object_id="reaver:1",
            controller="p1",
            damaged_player="p2",
            damaged_player_hand=(),
        )
        self.assertIsNone(res.discarded_card_id)
        self.assertEqual(res.created_token_profile, "zombie_2_2_black_tapped_v1")
        self.assertTrue(res.token_tapped)

    def test_p2_wire_deathtouch_saboteur_ruling_shadow_x_zero_and_lki_mv(self) -> None:
        # 2025-06-06: {X} counts as 0; use battlefield LKI mana value.
        res = resolve_shadow_throw_trigger(
            source_object_id="shadow:1",
            controller="p1",
            active_seats=("p1", "p2", "p3"),
            active_player="p1",
            sacrificed_permanent={
                "object_id": "hyd:1",
                "controller": "p1",
                "card_types": ("creature",),
                "lki_mana_value": 2,  # e.g., {X}{G}{G} => X=0 => MV 2
            },
        )
        self.assertTrue(res.did_sacrifice)
        self.assertEqual(res.sacrificed_mana_value, 2)
        self.assertEqual(res.cards_drawn, 2)
        self.assertEqual(res.opponent_life_loss, (("p2", 2), ("p3", 2)))

    def test_p2_wire_deathtouch_saboteur_ruling_silas_timing_persistence_and_no_land(self) -> None:
        # 2020-11-10: persists if Silas leaves, single-use, normal timing, cannot play lands.
        perm = grant_silas_artifact_cast_permission(
            source_object_id="silas:1",
            controller="p1",
            target_card={
                "object_id": "art:1",
                "owner": "p1",
                "zone": "graveyard",
                "card_types": ("artifact",),
                "incarnation_id": "art:1:gy:3",
            },
            turn_number=3,
        )
        self.assertTrue(perm.persists_after_source_leaves)
        self.assertFalse(perm.changes_timing)
        with self.assertRaises(GameRuleError):
            consume_silas_cast_permission(
                perm,
                current_turn=3,
                current_zone="graveyard",
                current_incarnation_id="art:1:gy:3",
                card_types=("artifact", "land"),
                is_main_phase_empty_stack=True,
            )
        with self.assertRaises(GameRuleError):
            consume_silas_cast_permission(
                perm,
                current_turn=3,
                current_zone="graveyard",
                current_incarnation_id="art:1:gy:3",
                card_types=("artifact",),
                is_main_phase_empty_stack=False,
            )
        used = consume_silas_cast_permission(
            perm,
            current_turn=3,
            current_zone="graveyard",
            current_incarnation_id="art:1:gy:3",
            card_types=("artifact",),
            is_main_phase_empty_stack=True,
        )
        self.assertTrue(used.consumed)
        with self.assertRaises(GameRuleError):
            consume_silas_cast_permission(
                used,
                current_turn=3,
                current_zone="graveyard",
                current_incarnation_id="art:1:gy:3",
                card_types=("artifact",),
                is_main_phase_empty_stack=True,
            )

    def test_p2_wire_deathtouch_saboteur_ruling_anhelo_casualty_copy_order_and_not_cast(self) -> None:
        # 2022-04-29: single copy, resolves before original, not cast.
        res = evaluate_anhelo_casualty_payment(
            spell_types=("instant",),
            spell_controller="p1",
            anhelo_controller="p1",
            prior_instant_or_sorcery_casts_this_turn=0,
            sacrificed_creature={
                "object_id": "cr:1",
                "controller": "p1",
                "card_types": ("creature",),
                "power": 2,
            },
            new_targets=("p2",),
        )
        self.assertTrue(res.paid_casualty)
        self.assertEqual(res.copy_count, 1)
        self.assertTrue(res.resolves_before_original)
        self.assertFalse(res.copy_is_cast)

    def test_p2_wire_deathtouch_saboteur_ruling_ashnod_treasure_mana_sacrifice_excluded(self) -> None:
        # 2022-10-14: Sacrificing an artifact for mana does not trigger Ashnod.
        mana_sac = resolve_ashnod_ability_copy(
            {
                "ability_id": "ab:treasure",
                "activator": "p1",
                "source_types": ("artifact",),
                "is_mana_ability": True,
                "direct_permanent_sacrifices": ("treasure:1",),
            },
            ashnod_controller="p1",
        )
        self.assertFalse(mana_sac.triggered)
        self.assertEqual(mana_sac.copy_count, 0)

        direct_sac = resolve_ashnod_ability_copy(
            {
                "ability_id": "ab:bauble",
                "activator": "p1",
                "source_types": ("artifact",),
                "is_mana_ability": False,
                "direct_permanent_sacrifices": ("bauble:1",),
            },
            ashnod_controller="p1",
        )
        self.assertTrue(direct_sac.triggered)
        self.assertEqual(direct_sac.copy_count, 1)
        self.assertTrue(direct_sac.resolves_before_original)


if __name__ == "__main__":
    unittest.main()
