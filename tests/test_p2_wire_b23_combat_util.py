"""Compiler wiring, fail-closed gating, and Scryfall ruling tests for p2-b23-combat-util."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sqlite3
import unittest

from quorune.carddb import CardDatabase
# Constants migrated from retired quorune.compiler.p2_wire_b23_combat_util to p2_wire_specs/sb_1.json.
_SB1_HANDLERS = {h["handler_id"]: h for h in json.loads((Path(__file__).resolve().parent.parent / "quorune" / "compiler" / "p2_wire_specs" / "sb_1.json").read_text(encoding="utf-8"))["handlers"]}
CAPABILITY_STALKING_LEONIN = "trigger.etb.secret_opponent_reveal_exile_attacker"
CAPABILITY_SHADRIX_SILVERQUILL = "trigger.begin_combat.modal_two_distinct_players"
CAPABILITY_TARDIS = "trigger.attack.time_lord_cascade_grant_planeswalk"
CAPABILITY_WREXIAL = "trigger.combat_damage.player_free_graveyard_cast_exile"
STALKING_LEONIN_DEPS = tuple(_SB1_HANDLERS["b23-stalking-leonin"]["nodes"][0]["capability_deps"])
SHADRIX_SILVERQUILL_DEPS = tuple(_SB1_HANDLERS["b23-shadrix-silverquill"]["nodes"][0]["capability_deps"])
TARDIS_DEPS = tuple(_SB1_HANDLERS["b23-tardis"]["nodes"][0]["capability_deps"])
WREXIAL_DEPS = tuple(_SB1_HANDLERS["b23-wrexial-the-risen-deep"]["nodes"][0]["capability_deps"])
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_b23_combat_util import (
    activate_and_resolve_stalking_leonin,
    can_activate_stalking_leonin,
    can_crew_tardis,
    consume_tardis_cascade_grant,
    record_stalking_leonin_entry_choice,
    resolve_barret_wallace_attack_trigger,
    resolve_battle_screech,
    resolve_cascade_exile,
    resolve_shadrix_trigger,
    resolve_tardis_attack_trigger,
    resolve_wrexial_cast,
    stalking_leonin_public_view,
    validate_shadrix_modes,
    wrexial_can_be_blocked,
)

PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)
FRAGMENT_PATH = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\pr615-repair\cap-fragments\P2_wire_b23_combat_util_capabilities.json"
)
PROFILE = "commander_review"


def _load_raw_registry() -> dict:
    return json.loads(
        Path("quorune/rules/capability-registry.json").read_text(encoding="utf-8")
    )


def _registry_with_fragment_caps(base: CapabilityRegistry) -> CapabilityRegistry:
    raw = _load_raw_registry()
    frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    caps = raw["capabilities"]
    template = next(c for c in (caps if isinstance(caps, list) else caps.values()) if c.get("status") == "trusted")
    existing_ids = {entry["id"] for entry in caps} if isinstance(caps, list) else set(caps)
    for entry in frag["capabilities"]:
        promoted = dict(template)
        promoted["id"] = entry["id"]
        promoted["version"] = entry["version"]
        promoted["status"] = "trusted"
        promoted["official_rules"] = list(entry["official_rules"])
        promoted["supported_profiles"] = list(entry["supported_profiles"])
        promoted["dependencies"] = list(entry["dependencies"])
        promoted["implementation_components"] = list(entry["implementation_components"])
        promoted["blockers"] = []
        tests = list(entry["tests"])
        for field in (
            "positive_tests",
            "negative_tests",
            "interaction_tests",
            "multiplayer_tests",
            "privacy_tests",
            "replay_tests",
        ):
            promoted[field] = tests
        if isinstance(caps, list):
            if promoted["id"] in existing_ids:
                caps[:] = [promoted if c["id"] == promoted["id"] else c for c in caps]
            else:
                caps.append(promoted)
                existing_ids.add(promoted["id"])
        else:
            caps[promoted["id"]] = promoted
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(base.evidence_fingerprint)
    return reg


def _registry_without(base: CapabilityRegistry, *cap_ids: str) -> CapabilityRegistry:
    removed = set(cap_ids)
    raw = _load_raw_registry()
    caps = raw["capabilities"]
    if isinstance(caps, dict):
        for cap_id in removed:
            caps.pop(cap_id, None)
        entries = caps.values()
    else:
        raw["capabilities"] = [entry for entry in caps if entry.get("id") not in removed]
        entries = raw["capabilities"]
    for entry in entries:
        deps = entry.get("dependencies")
        if deps:
            entry["dependencies"] = [dep for dep in deps if dep not in removed]
    stripped = CapabilityRegistry(raw)
    stripped.mark_evidence_verified(base.evidence_fingerprint)
    return stripped


def _all_blockers(ir) -> set[str]:
    return {
        blocker
        for residual in ir.material_residuals
        for blocker in residual.blockers
    }


def _fetch_rulings(oracle_id: str) -> list[dict[str, object]]:
    conn = sqlite3.connect(PINNED_DB)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT id, published_at, source, comment FROM rulings WHERE oracle_id = ? ORDER BY id",
            (oracle_id,),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


class P2WireB23CombatUtilTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        base = load_default_capability_registry()
        cls.base_registry = base
        cls.reg_with_caps = _registry_with_fragment_caps(base)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _assert_card_exact_and_fail_closed(
        self,
        *,
        name: str,
        cap_id: str,
        deps: tuple[str, ...],
        expected_node_count: int,
        kept_exact_indices: tuple[tuple[int, str], ...],
        wired_indices: tuple[int, ...],
        expected_program_count: int,
    ) -> None:
        rec = self.db.lookup(name, fuzzy=False)
        self.assertIsNotNone(rec, name)

        ir = compile_oracle_card(
            rec,
            capability_registry=self.reg_with_caps,
            capability_profile=PROFILE,
        )
        self.assertEqual("exact", ir.status, f"{name} residuals={ir.material_residuals!r}")
        self.assertEqual((), ir.material_residuals)
        self.assertTrue(ir.faces[0].exact)
        self.assertEqual(expected_node_count, len(ir.faces[0].nodes))

        for idx, template_id in kept_exact_indices:
            self.assertTrue(ir.faces[0].nodes[idx].exact)
            self.assertEqual(template_id, ir.faces[0].nodes[idx].template_id)

        for idx in wired_indices:
            node = ir.faces[0].nodes[idx]
            self.assertTrue(node.exact)
            self.assertFalse(node.lowerable)
            self.assertEqual(tuple(sorted(deps)), node.capability_dependencies)
            self.assertEqual(PROFILE, node.capability_profile)
            self.assertTrue(node.capability_closure)

        programs = generated_programs(
            self.db,
            rec,
            capability_registry=self.reg_with_caps,
            capability_profile=PROFILE,
        )
        self.assertEqual(expected_program_count, len(programs))
        for prog in programs:
            self.assertEqual(rec.oracle_id, prog.oracle_id)
            self.assertTrue(prog.key)

        reg_without = _registry_without(self.base_registry, cap_id)
        ir_stripped = compile_oracle_card(
            rec,
            capability_registry=reg_without,
            capability_profile=PROFILE,
        )
        self.assertNotEqual("exact", ir_stripped.status)
        self.assertTrue(ir_stripped.material_residuals)
        self.assertIn(f"capability:missing:{cap_id}", _all_blockers(ir_stripped))

        ir_none = compile_oracle_card(
            rec,
            capability_registry=None,
            capability_profile=PROFILE,
        )
        self.assertNotEqual("exact", ir_none.status)
        self.assertTrue(ir_none.material_residuals)

    def test_p2_wire_b23_combat_util_stalking_leonin_exact_and_fail_closed(self) -> None:
        self._assert_card_exact_and_fail_closed(
            name="Stalking Leonin",
            cap_id=CAPABILITY_STALKING_LEONIN,
            deps=STALKING_LEONIN_DEPS,
            expected_node_count=2,
            kept_exact_indices=(),
            wired_indices=(0, 1),
            expected_program_count=1,
        )

    def test_p2_wire_b23_combat_util_shadrix_exact_and_fail_closed(self) -> None:
        self._assert_card_exact_and_fail_closed(
            name="Shadrix Silverquill",
            cap_id=CAPABILITY_SHADRIX_SILVERQUILL,
            deps=SHADRIX_SILVERQUILL_DEPS,
            expected_node_count=5,
            kept_exact_indices=((0, "printed-keyword-list-v1"),),
            wired_indices=(1, 2, 3, 4),
            expected_program_count=1,
        )

    def test_p2_wire_b23_combat_util_tardis_exact_and_fail_closed(self) -> None:
        self._assert_card_exact_and_fail_closed(
            name="TARDIS",
            cap_id=CAPABILITY_TARDIS,
            deps=TARDIS_DEPS,
            expected_node_count=3,
            kept_exact_indices=((0, "printed-keyword-list-v1"), (2, "ordinary-crew-activation-v1")),
            wired_indices=(1,),
            expected_program_count=2,
        )

    def test_p2_wire_b23_combat_util_wrexial_exact_and_fail_closed(self) -> None:
        self._assert_card_exact_and_fail_closed(
            name="Wrexial, the Risen Deep",
            cap_id=CAPABILITY_WREXIAL,
            deps=WREXIAL_DEPS,
            expected_node_count=2,
            kept_exact_indices=((0, "printed-keyword-list-v1"),),
            wired_indices=(1,),
            expected_program_count=1,
        )

    def test_p2_wire_b23_combat_util_untouched_already_exact_cards(self) -> None:
        for name in ("Barret Wallace", "Battle Screech"):
            rec = self.db.lookup(name, fuzzy=False)
            self.assertIsNotNone(rec, name)
            ir = compile_oracle_card(
                rec,
                capability_registry=self.base_registry,
                capability_profile=PROFILE,
            )
            self.assertEqual("exact", ir.status, name)
            self.assertEqual((), ir.material_residuals, name)

    def test_p2_wire_b23_combat_util_stalking_leonin_rulings(self) -> None:
        rulings = _fetch_rulings("6ec98a34-5c04-423c-98e5-8cf3047135c1")
        self.assertEqual(5, len(rulings))

        state = record_stalking_leonin_entry_choice("leonin-1", "p1", ("p1", "p2", "p3"), "p2")
        self.assertIsNone(stalking_leonin_public_view(state, "p2")["chosen_opponent"])
        self.assertEqual("p2", stalking_leonin_public_view(state, "p1")["chosen_opponent"])

        ok_pw, reason_pw = can_activate_stalking_leonin(
            state,
            {"controller": "p2", "attacking_player": "pw_p1", "is_creature": True},
        )
        self.assertFalse(ok_pw)
        self.assertEqual("not_attacking_controller", reason_pw)

        spent, outcome = activate_and_resolve_stalking_leonin(
            state,
            {"controller": "p2", "attacking_player": "p1", "is_creature": True},
        )
        self.assertEqual("exiled", outcome)
        self.assertTrue(spent.activated)
        self.assertTrue(spent.revealed)
        self.assertEqual("p2", stalking_leonin_public_view(spent, "p3")["chosen_opponent"])

    def test_p2_wire_b23_combat_util_shadrix_rulings(self) -> None:
        rulings = _fetch_rulings("2143f413-7baa-4fd6-a7ca-32f52bfa553f")
        self.assertEqual(2, len(rulings))

        self.assertTrue(validate_shadrix_modes(("p1", "p2"), ())[0])
        self.assertFalse(validate_shadrix_modes(("p1", "p2"), (("inkling", "p1"),))[0])
        self.assertFalse(validate_shadrix_modes(("p1", "p2"), (("inkling", "p1"), ("draw_lose_life", "p1")))[0])

        ok, status, result = resolve_shadrix_trigger(
            ("p1", "p2"),
            (("inkling", "p1"), ("counters", "p2")),
            creature_counts={"p2": 0},
        )
        self.assertTrue(ok)
        self.assertEqual("resolved", status)
        self.assertEqual(0, result["outcomes"][1]["creatures_getting_counter"])

    def test_p2_wire_b23_combat_util_tardis_rulings(self) -> None:
        rulings = _fetch_rulings("9167a585-b742-427d-b840-e024f6878a5c")
        self.assertEqual(11, len(rulings))

        ok_crew, _ = can_crew_tardis(
            {"c1": {"controller": "p1", "is_creature": True, "tapped": False, "power": 2}},
            ("c1",),
            "p1",
        )
        self.assertTrue(ok_crew)

        grant_no, ok_no, reason_no = resolve_tardis_attack_trigger(
            controller="p1",
            turn_number=3,
            battlefield=(),
            planechase_enabled=True,
            choose_planeswalk=True,
        )
        self.assertFalse(ok_no)
        self.assertEqual("intervening_if_failed_no_time_lord", reason_no)
        self.assertFalse(grant_no.planeswalked_on_resolve)

        grant, ok, _ = resolve_tardis_attack_trigger(
            controller="p1",
            turn_number=3,
            battlefield=({"controller": "p1", "subtypes": ("Time Lord",)},),
            planechase_enabled=True,
            choose_planeswalk=True,
        )
        self.assertTrue(ok)
        self.assertTrue(grant.planeswalked_on_resolve)
        _, consumed = consume_tardis_cascade_grant(grant, current_turn=3)
        self.assertTrue(consumed)

        cascade = resolve_cascade_exile(
            ({"name": "DFC", "is_land": False, "mana_value": 2},),
            spell_mana_value=3,
            resulting_spell_mana_value=4,
        )
        self.assertFalse(cascade["cast_allowed"])
        self.assertIsNone(cascade["cast_card"])

    def test_p2_wire_b23_combat_util_wrexial_rulings(self) -> None:
        rulings = _fetch_rulings("fd36cc16-d3d9-4c9d-9d28-bbe7e5459d75")
        self.assertEqual(4, len(rulings))

        self.assertFalse(wrexial_can_be_blocked(("Island",)))
        self.assertTrue(wrexial_can_be_blocked(("Forest", "Mountain")))

        res = resolve_wrexial_cast(
            {"zone": "graveyard", "owner": "p2", "types": ("Sorcery",)},
            damaged_player="p2",
            leave_stack_reason="countered",
        )
        self.assertTrue(res["cast"])
        self.assertTrue(res["ignored_type_timing"])
        self.assertFalse(res["alternative_cost_allowed"])
        self.assertTrue(res["additional_cost_allowed"])
        self.assertEqual("exile", res["destination"])

        no_targets = resolve_wrexial_cast(
            {"zone": "graveyard", "owner": "p2", "types": ("Instant",)},
            damaged_player="p2",
            has_legal_targets=False,
        )
        self.assertFalse(no_targets["cast"])
        self.assertEqual("graveyard", no_targets["destination"])

    def test_p2_wire_b23_combat_util_barret_and_battle_screech_rulings(self) -> None:
        barret_res = resolve_barret_wallace_attack_trigger(
            (
                {"controller": "p1", "is_creature": True, "is_equipped": True},
                {"controller": "p1", "is_creature": True, "attached_equipment_count": 2},
            ),
            controller="p1",
            defending_player="p2",
        )
        self.assertEqual(2, barret_res["damage"])
        self.assertEqual("resolution", barret_res["counted_at"])

        screech = resolve_battle_screech(
            caster="p1",
            from_flashback=True,
            creatures={
                "w1": {"controller": "p1", "is_creature": True, "tapped": False, "colors": ("W",)},
                "w2": {"controller": "p1", "is_creature": True, "tapped": False, "colors": ("W",)},
                "w3": {"controller": "p1", "is_creature": True, "tapped": False, "colors": ("W",)},
            },
            tap_ids=("w1", "w2", "w3"),
            leave_stack_reason="countered",
        )
        self.assertTrue(screech["cast"])
        self.assertEqual("exile", screech["destination"])


if __name__ == "__main__":
    unittest.main()
