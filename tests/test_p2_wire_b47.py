"""Compiler-wiring, fail-closed gating, and Scryfall ruling tests for ``p2_wire_b47``."""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_b47 to p2_wire_specs/sb_3.json.
P2_B47_CAPABILITIES = {'Veteran Explorer': 'trigger.dies.veteran_explorer_apnap_basic_search', 'Villainous Wealth': 'spell.announced_x.villainous_wealth_exile_cast', 'Volcanic Offering': 'spell.opponent_chosen_targets.volcanic_offering', 'Volcanic Vision': 'spell.graveyard_return.volcanic_vision_sweep_exile', 'Wave of Vitriol': 'spell.mass_sacrifice.wave_of_vitriol_basic_search', 'Weathered Sentinels': 'combat.defender_override.weathered_sentinels', "Wolfcaller's Howl": 'trigger.upkeep.wolfcallers_howl_tokens'}
P2_B47_ORACLE_IDS = {'Veteran Explorer': 'fa9677d2-1535-4c57-baa8-c0408e15da47', 'Villainous Wealth': 'f2fae95d-074b-4c0c-99cd-f9385a424c05', 'Volcanic Offering': '05e0a10d-532a-451c-a54e-27e64969fe0e', 'Volcanic Vision': 'fe3b4c74-2bf8-464a-8f55-9de401a8c4b9', 'Wave of Vitriol': '5b8b1f03-9e2e-40f2-97e0-c9fb8d780d56', 'Weathered Sentinels': '0903b941-82f1-4d3e-9717-29ab7d0c8cef', "Wolfcaller's Howl": 'e4383685-04e2-4516-b089-863c8d309250'}
P2_FACE_HANDLERS = tuple(h for h in discover_p2_face_handlers(refresh=True) if h.source == "p2_wire_b47")
VETERAN_EXPLORER_CAPABILITY = 'trigger.dies.veteran_explorer_apnap_basic_search'
VETERAN_EXPLORER_NAME = 'Veteran Explorer'
VILLAINOUS_WEALTH_CAPABILITY = 'spell.announced_x.villainous_wealth_exile_cast'
VILLAINOUS_WEALTH_NAME = 'Villainous Wealth'
VOLCANIC_OFFERING_CAPABILITY = 'spell.opponent_chosen_targets.volcanic_offering'
VOLCANIC_OFFERING_NAME = 'Volcanic Offering'
VOLCANIC_VISION_CAPABILITY = 'spell.graveyard_return.volcanic_vision_sweep_exile'
VOLCANIC_VISION_NAME = 'Volcanic Vision'
WAVE_OF_VITRIOL_CAPABILITY = 'spell.mass_sacrifice.wave_of_vitriol_basic_search'
WAVE_OF_VITRIOL_NAME = 'Wave of Vitriol'
WEATHERED_SENTINELS_CAPABILITY = 'combat.defender_override.weathered_sentinels'
WEATHERED_SENTINELS_NAME = 'Weathered Sentinels'
WOLFCALLERS_HOWL_CAPABILITY = 'trigger.upkeep.wolfcallers_howl_tokens'
WOLFCALLERS_HOWL_NAME = "Wolfcaller's Howl"
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import (
    CapabilityRegistry,
    DEFAULT_CAPABILITY_REGISTRY,
    load_default_capability_registry,
)
from quorune.rules.p2_b47 import (
    can_weathered_sentinels_attack,
    resolve_veteran_explorer,
    resolve_villainous_wealth,
    resolve_volcanic_offering,
    resolve_volcanic_vision,
    resolve_wave_of_vitriol,
    resolve_weathered_sentinels_attack_trigger,
    resolve_wolfcallers_howl,
    should_trigger_veteran_explorer,
    should_trigger_wolfcallers_howl,
    validate_volcanic_offering_targets,
)

PINNED_DB = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)

PROFILE = "commander_review"

_NEW_CAP_SPECS: tuple[dict[str, object], ...] = (
    {
        "id": VETERAN_EXPLORER_CAPABILITY,
        "official_rules": ["101.4", "603.2", "701.19"],
        "dependencies": [
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        ],
        "implementation_components": [
            "quorune.rules.p2_b47.should_trigger_veteran_explorer",
            "quorune.rules.p2_b47.resolve_veteran_explorer",
            "quorune.compiler.p2_wire_b47.compile_veteran_explorer_faces",
        ],
        "tests": [
            "tests.test_p2_wire_b47.P2WireB47Tests.test_p2_wire_b47_veteran_explorer_exact_and_fail_closed",
            "tests.test_p2_wire_b47.P2WireB47Tests.test_p2_wire_b47_veteran_explorer_rulings",
        ],
    },
    {
        "id": VILLAINOUS_WEALTH_CAPABILITY,
        "official_rules": ["107.3b", "118.9", "608.2g"],
        "dependencies": [
            "trigger.event.normalized_public_action",
        ],
        "implementation_components": [
            "quorune.rules.p2_b47.resolve_villainous_wealth",
            "quorune.compiler.p2_wire_b47.compile_villainous_wealth_faces",
        ],
        "tests": [
            "tests.test_p2_wire_b47.P2WireB47Tests.test_p2_wire_b47_villainous_wealth_exact_and_fail_closed",
            "tests.test_p2_wire_b47.P2WireB47Tests.test_p2_wire_b47_villainous_wealth_rulings",
        ],
    },
    {
        "id": VOLCANIC_OFFERING_CAPABILITY,
        "official_rules": ["115.1a", "120.1", "601.2c", "608.2b"],
        "dependencies": [
            "trigger.event.normalized_public_action",
        ],
        "implementation_components": [
            "quorune.rules.p2_b47.validate_volcanic_offering_targets",
            "quorune.rules.p2_b47.resolve_volcanic_offering",
            "quorune.compiler.p2_wire_b47.compile_volcanic_offering_faces",
        ],
        "tests": [
            "tests.test_p2_wire_b47.P2WireB47Tests.test_p2_wire_b47_volcanic_offering_exact_and_fail_closed",
            "tests.test_p2_wire_b47.P2WireB47Tests.test_p2_wire_b47_volcanic_offering_rulings",
        ],
    },
    {
        "id": VOLCANIC_VISION_CAPABILITY,
        "official_rules": ["107.3f", "120.1", "608.2b"],
        "dependencies": [
            "trigger.event.normalized_public_action",
        ],
        "implementation_components": [
            "quorune.rules.p2_b47.resolve_volcanic_vision",
            "quorune.compiler.p2_wire_b47.compile_volcanic_vision_faces",
        ],
        "tests": [
            "tests.test_p2_wire_b47.P2WireB47Tests.test_p2_wire_b47_volcanic_vision_exact_and_fail_closed",
            "tests.test_p2_wire_b47.P2WireB47Tests.test_p2_wire_b47_volcanic_vision_rulings",
        ],
    },
    {
        "id": WAVE_OF_VITRIOL_CAPABILITY,
        "official_rules": ["101.4", "701.17", "701.19"],
        "dependencies": [
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        ],
        "implementation_components": [
            "quorune.rules.p2_b47.resolve_wave_of_vitriol",
            "quorune.compiler.p2_wire_b47.compile_wave_of_vitriol_faces",
        ],
        "tests": [
            "tests.test_p2_wire_b47.P2WireB47Tests.test_p2_wire_b47_wave_of_vitriol_exact_and_fail_closed",
            "tests.test_p2_wire_b47.P2WireB47Tests.test_p2_wire_b47_wave_of_vitriol_rulings",
        ],
    },
    {
        "id": WEATHERED_SENTINELS_CAPABILITY,
        "official_rules": ["508.1", "702.3", "603.2"],
        "dependencies": [
            "trigger.event.normalized_public_action",
        ],
        "implementation_components": [
            "quorune.rules.p2_b47.can_weathered_sentinels_attack",
            "quorune.rules.p2_b47.resolve_weathered_sentinels_attack_trigger",
            "quorune.compiler.p2_wire_b47.compile_weathered_sentinels_faces",
        ],
        "tests": [
            "tests.test_p2_wire_b47.P2WireB47Tests.test_p2_wire_b47_weathered_sentinels_exact_and_fail_closed",
            "tests.test_p2_wire_b47.P2WireB47Tests.test_p2_wire_b47_weathered_sentinels_rulings",
        ],
    },
    {
        "id": WOLFCALLERS_HOWL_CAPABILITY,
        "official_rules": ["111.1", "503.1", "603.2", "608.2h"],
        "dependencies": [
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        ],
        "implementation_components": [
            "quorune.rules.p2_b47.should_trigger_wolfcallers_howl",
            "quorune.rules.p2_b47.resolve_wolfcallers_howl",
            "quorune.compiler.p2_wire_b47.compile_wolfcallers_howl_faces",
        ],
        "tests": [
            "tests.test_p2_wire_b47.P2WireB47Tests.test_p2_wire_b47_wolfcallers_howl_exact_and_fail_closed",
            "tests.test_p2_wire_b47.P2WireB47Tests.test_p2_wire_b47_wolfcallers_howl_rulings",
        ],
    },
)

ALL_NEW_CAP_IDS: tuple[str, ...] = tuple(str(spec["id"]) for spec in _NEW_CAP_SPECS)


def _trusted_row(spec: dict[str, object]) -> dict[str, object]:
    cap_id = str(spec["id"])
    tests = list(spec["tests"])  # type: ignore[arg-type]
    return {
        "applicability": {
            "summary": f"Dedicated P2 b47 capability {cap_id}.",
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


class P2WireB47Tests(unittest.TestCase):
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
        self.assertEqual(rec.oracle_id, P2_B47_ORACLE_IDS[card_name])

        ir_exact = compile_oracle_card(
            rec,
            capability_registry=self.reg_with_caps,
            capability_profile=PROFILE,
        )
        self.assertEqual(ir_exact.status, "exact")
        self.assertEqual(ir_exact.material_residuals, ())
        face = ir_exact.faces[0]
        self.assertTrue(face.exact)
        self.assertEqual(len(face.nodes), expected_node_count)
        for idx in expected_exact_node_indices:
            self.assertTrue(face.nodes[idx].exact)
            self.assertEqual(face.nodes[idx].residual_ids, ())
        for idx in expected_wired_node_indices:
            self.assertTrue(face.nodes[idx].exact)
            self.assertFalse(face.nodes[idx].lowerable)
            self.assertEqual(face.nodes[idx].capability_dependencies, (cap_id,))

        programs = generated_programs(
            self.db,
            rec,
            capability_registry=self.reg_with_caps,
            capability_profile=PROFILE,
        )
        for program in programs:
            self.assertEqual(program.oracle_id, rec.oracle_id)
            self.assertTrue(program.key)

        ir_missing = compile_oracle_card(
            rec,
            capability_registry=self._reg_without_cap(cap_id),
            capability_profile=PROFILE,
        )
        self.assertNotEqual(ir_missing.status, "exact")
        missing_blockers = {
            blocker
            for residual in ir_missing.material_residuals
            for blocker in residual.blockers
        }
        self.assertIn(f"capability:missing:{cap_id}", missing_blockers)

        ir_none = compile_oracle_card(
            rec,
            capability_registry=None,
            capability_profile=PROFILE,
        )
        self.assertNotEqual(ir_none.status, "exact")
        none_blockers = {
            blocker
            for residual in ir_none.material_residuals
            for blocker in residual.blockers
        }
        self.assertIn(f"capability:{cap_id}", none_blockers)

    def test_p2_wire_b47_discovery_and_handler_count(self) -> None:
        discovered = discover_p2_face_handlers()
        b47_handlers = [h for h in discovered if h.source == "p2_wire_b47"]
        self.assertEqual(len(b47_handlers), len(P2_FACE_HANDLERS))
        self.assertEqual(len(b47_handlers), 7)
        self.assertEqual(set(P2_B47_CAPABILITIES), set(P2_B47_ORACLE_IDS))

    def test_p2_wire_b47_veteran_explorer_exact_and_fail_closed(self) -> None:
        self._assert_wired_exact_and_fail_closed(
            VETERAN_EXPLORER_NAME,
            VETERAN_EXPLORER_CAPABILITY,
            expected_node_count=1,
            expected_exact_node_indices=(),
            expected_wired_node_indices=(0,),
        )

    def test_p2_wire_b47_veteran_explorer_rulings(self) -> None:
        self.assertTrue(
            should_trigger_veteran_explorer(
                {"card_id": "ve1", "from_zone": "battlefield", "to_zone": "graveyard"},
                "ve1",
            )
        )
        self.assertFalse(
            should_trigger_veteran_explorer(
                {"card_id": "ve1", "from_zone": "battlefield", "to_zone": "exile"},
                "ve1",
            )
        )
        res = resolve_veteran_explorer(
            seats=("p1", "p2", "p3"),
            active_seat="p2",
            libraries={
                "p1": [{"id": "l1", "type_line": "Basic Land — Forest"}],
                "p2": [{"id": "l2", "type_line": "Basic Land — Plains"}, {"id": "l3", "type_line": "Basic Land — Island"}],
                "p3": [{"id": "l4", "type_line": "Basic Land — Swamp"}],
            },
            choices={"p2": ("l2",), "p3": None, "p1": ()},
            rng_seed=42,
        )
        self.assertEqual(res["apnap_order"], ("p2", "p3", "p1"))
        self.assertEqual(res["search_order"], ("p2", "p1"))
        self.assertEqual(res["shuffled_players"], ("p2", "p1"))
        self.assertEqual(res["entered_ids"]["p2"], ["l2"])
        self.assertEqual(res["entered_ids"]["p3"], [])
        self.assertEqual(res["entered_ids"]["p1"], [])
        self.assertFalse(res["entered_untapped"]["p2"][0]["tapped"])

    def test_p2_wire_b47_villainous_wealth_exact_and_fail_closed(self) -> None:
        self._assert_wired_exact_and_fail_closed(
            VILLAINOUS_WEALTH_NAME,
            VILLAINOUS_WEALTH_CAPABILITY,
            expected_node_count=1,
            expected_exact_node_indices=(),
            expected_wired_node_indices=(0,),
        )

    def test_p2_wire_b47_villainous_wealth_rulings(self) -> None:
        lib = [
            {"id": "c1", "name": "Bear", "type_line": "Creature — Bear", "mana_value": 2},
            {"id": "c2", "name": "Blaze", "type_line": "Sorcery", "mana_value": 1, "has_x_in_mana_cost": True},
            {"id": "c3", "name": "Forest", "type_line": "Basic Land — Forest", "mana_value": 0},
        ]
        res = resolve_villainous_wealth(
            caster_seat="p1",
            target_opponent="p2",
            x_value=3,
            target_library=lib,
            cast_choices=[{"id": "c1"}, {"id": "c2", "chosen_x": 0}],
        )
        self.assertEqual(res["stack_resolution_order"], ["c2", "c1"])
        self.assertEqual([c["id"] for c in res["remaining_in_exile"]], ["c3"])
        with self.assertRaises(GameRuleError):
            resolve_villainous_wealth(
                caster_seat="p1",
                target_opponent="p2",
                x_value=3,
                target_library=lib,
                cast_choices=[{"id": "c2", "chosen_x": 2}],
            )
        with self.assertRaises(GameRuleError):
            resolve_villainous_wealth(
                caster_seat="p1",
                target_opponent="p2",
                x_value=3,
                target_library=lib,
                cast_choices=[{"id": "c3"}],
            )

    def test_p2_wire_b47_volcanic_offering_exact_and_fail_closed(self) -> None:
        self._assert_wired_exact_and_fail_closed(
            VOLCANIC_OFFERING_NAME,
            VOLCANIC_OFFERING_CAPABILITY,
            expected_node_count=2,
            expected_exact_node_indices=(),
            expected_wired_node_indices=(0, 1),
        )

    def test_p2_wire_b47_volcanic_offering_rulings(self) -> None:
        perms = {
            "land1": {"controller": "p2", "type_line": "Land"},
            "cr1": {"controller": "p3", "type_line": "Creature — Elf"},
        }
        targets = validate_volcanic_offering_targets(
            caster_seat="p1",
            opponents=("p2", "p3"),
            land_opponent="p2",
            creature_opponent="p2",
            caster_land_target="land1",
            opponent_land_target="land1",
            caster_creature_target="cr1",
            opponent_creature_target="cr1",
            permanents=perms,
        )
        res = resolve_volcanic_offering(targets, perms)
        self.assertFalse(res["fizzled"])
        self.assertEqual(res["destroyed_lands"], ["land1"])
        self.assertEqual(res["damage_dealt"], {"cr1": 14})

        fizzled = resolve_volcanic_offering(targets, perms, illegal_targets=("land1", "cr1"))
        self.assertTrue(fizzled["fizzled"])

    def test_p2_wire_b47_volcanic_vision_exact_and_fail_closed(self) -> None:
        self._assert_wired_exact_and_fail_closed(
            VOLCANIC_VISION_NAME,
            VOLCANIC_VISION_CAPABILITY,
            expected_node_count=1,
            expected_exact_node_indices=(),
            expected_wired_node_indices=(0,),
        )

    def test_p2_wire_b47_volcanic_vision_rulings(self) -> None:
        gy = [{"id": "s1", "type_line": "Sorcery", "mana_value": 5, "x_value_on_stack": 4}]
        bf = [
            {"id": "mine", "controller": "p1", "type_line": "Creature"},
            {"id": "theirs", "controller": "p2", "type_line": "Creature"},
        ]
        res = resolve_volcanic_vision(
            caster_seat="p1",
            target_card_id="s1",
            caster_graveyard=gy,
            battlefield=bf,
        )
        self.assertEqual(res["damage_amount"], 1)
        self.assertEqual(res["damage_dealt"], {"theirs": 1})
        self.assertEqual(res["self_destination"], "exile")

        fizz = resolve_volcanic_vision(
            caster_seat="p1",
            target_card_id="s1",
            caster_graveyard=gy,
            battlefield=bf,
            target_is_legal=False,
        )
        self.assertTrue(fizz["fizzled"])
        self.assertEqual(fizz["damage_dealt"], {})
        self.assertEqual(fizz["self_destination"], "graveyard")

    def test_p2_wire_b47_wave_of_vitriol_exact_and_fail_closed(self) -> None:
        self._assert_wired_exact_and_fail_closed(
            WAVE_OF_VITRIOL_NAME,
            WAVE_OF_VITRIOL_CAPABILITY,
            expected_node_count=1,
            expected_exact_node_indices=(),
            expected_wired_node_indices=(0,),
        )

    def test_p2_wire_b47_wave_of_vitriol_rulings(self) -> None:
        bf = [
            {"id": "a1", "controller": "p1", "type_line": "Artifact"},
            {"id": "nb1", "controller": "p1", "type_line": "Land"},
            {"id": "b1", "controller": "p1", "type_line": "Basic Land — Forest"},
            {"id": "al2", "controller": "p2", "type_line": "Artifact Land"},
        ]
        libs = {
            "p1": [{"id": "lib1", "type_line": "Basic Land — Forest"}],
            "p2": [{"id": "lib2", "type_line": "Basic Land — Island"}],
        }
        res = resolve_wave_of_vitriol(
            seats=("p1", "p2"),
            active_seat="p1",
            battlefield=bf,
            libraries=libs,
            choices={"p1": ("lib1",), "p2": ("lib2",)},
            rng_seed=7,
        )
        self.assertEqual(res["sacrificed_ids"]["p1"], ["a1", "nb1"])
        self.assertEqual(res["sacrificed_ids"]["p2"], ["al2"])
        self.assertEqual(res["land_quotas"], {"p1": 1, "p2": 1})
        self.assertEqual([c["id"] for c in res["survivors"]], ["b1"])
        self.assertTrue(res["entered_tapped"]["p1"][0]["tapped"])
        self.assertTrue(res["entered_tapped"]["p2"][0]["tapped"])

    def test_p2_wire_b47_weathered_sentinels_exact_and_fail_closed(self) -> None:
        self._assert_wired_exact_and_fail_closed(
            WEATHERED_SENTINELS_NAME,
            WEATHERED_SENTINELS_CAPABILITY,
            expected_node_count=3,
            expected_exact_node_indices=(0, 2),
            expected_wired_node_indices=(1,),
        )
        rec = self.db.lookup(WEATHERED_SENTINELS_NAME)
        ir_exact = compile_oracle_card(
            rec,
            capability_registry=self.reg_with_caps,
            capability_profile=PROFILE,
        )
        nodes = ir_exact.faces[0].nodes
        self.assertEqual(nodes[0].template_id, "printed-keyword-list-v1")
        self.assertTrue(nodes[0].lowerable)
        self.assertEqual(nodes[2].template_id, "fixed-typed-effect-source-attacks-trigger-v1")
        self.assertTrue(nodes[2].lowerable)

    def test_p2_wire_b47_weathered_sentinels_rulings(self) -> None:
        self.assertEqual(
            can_weathered_sentinels_attack(
                controller_seat="p1",
                defender_seat="p2",
                attacked_you_last_turn=("p2",),
            ),
            (True, None),
        )
        self.assertFalse(
            can_weathered_sentinels_attack(
                controller_seat="p1",
                defender_seat="p3",
                attacked_you_last_turn=("p2",),
            )[0]
        )
        self.assertFalse(
            can_weathered_sentinels_attack(
                controller_seat="p1",
                defender_seat="p2",
                attacked_you_last_turn=("p2",),
                defender_kind="planeswalker",
            )[0]
        )
        pumped = resolve_weathered_sentinels_attack_trigger({"power": 2, "toughness": 5})["creature"]
        self.assertEqual((pumped["power"], pumped["toughness"]), (5, 8))
        self.assertIn("indestructible", pumped["keywords"])

    def test_p2_wire_b47_wolfcallers_howl_exact_and_fail_closed(self) -> None:
        self._assert_wired_exact_and_fail_closed(
            WOLFCALLERS_HOWL_NAME,
            WOLFCALLERS_HOWL_CAPABILITY,
            expected_node_count=1,
            expected_exact_node_indices=(),
            expected_wired_node_indices=(0,),
        )

    def test_p2_wire_b47_wolfcallers_howl_rulings(self) -> None:
        self.assertTrue(
            should_trigger_wolfcallers_howl(step="upkeep", active_seat="p1", controller_seat="p1")
        )
        self.assertFalse(
            should_trigger_wolfcallers_howl(step="upkeep", active_seat="p2", controller_seat="p1")
        )
        res = resolve_wolfcallers_howl(
            controller_seat="p1",
            hand_sizes_at_resolution={"p1": 7, "p2": 4, "p3": 3, "p4": 6},
        )
        self.assertEqual(res["qualifying_opponents"], ("p2", "p4"))
        self.assertEqual(res["quantity"], 2)
        self.assertEqual(res["token"]["name"], "Wolf")


if __name__ == "__main__":
    unittest.main()
