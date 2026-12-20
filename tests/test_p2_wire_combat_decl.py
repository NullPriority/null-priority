"""Compiler wiring, fail-closed gating, and Scryfall ruling tests for p2-combat-decl."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import sqlite3
import unittest

from quorune.carddb import CardDatabase
# Constants migrated from retired quorune.compiler.p2_wire_combat_decl to p2_wire_specs/sb_3.json.
DAXOS_DEPS = ('combat.damage.player_exile_lifegain_any_color_cast', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
GOBLIN_SPYMASTER_DEPS = ('combat.declaration.opponent_forced_attack_token_end_step', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
JESKAI_DEPS = ('combat.damage.player_exile_shuffle_manifest_pile', 'keyword_action.manifest.card', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
LOCKE_DEPS = ('combat.attack.mug_mill_treasure_single_graveyard_cast', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
ODRIC_DEPS = ('combat.declaration.attacker_chooses_blockers_on_four_attackers', 'combat.block.capacity', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
SABIN_DEPS = ('casting.alternative_cost.blitz_discard_from_graveyard', 'casting.lifecycle.battlefield_blitz_grant', 'combat.damage.participation.strike_steps')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_combat_decl import (
    CAPABILITY_DAXOS_HIT_EXILE,
    CAPABILITY_GOBLIN_SPYMASTER,
    CAPABILITY_JESKAI_MANIFEST_PILE,
    CAPABILITY_LOCKE_MUG,
    CAPABILITY_ODRIC_BLOCK_CHOICE,
    CAPABILITY_SABIN_BLITZ_GY,
    DAXOS_OF_MELETIS_ORACLE_ID,
    GOBLIN_SPYMASTER_ORACLE_ID,
    JESKAI_INFILTRATOR_ORACLE_ID,
    LOCKE_TREASURE_HUNTER_ORACLE_ID,
    ODRIC_MASTER_TACTICIAN_ORACLE_ID,
    SABIN_MASTER_MONK_ORACLE_ID,
    CardSnapshot,
    activate_odric_block_control,
    can_block_pair,
    can_cast_sabin,
    can_cast_with_daxos_permission,
    can_turn_up_manifested,
    cast_sabin_with_blitz,
    cast_with_locke_mug,
    daxos_combat_damage_trigger,
    goblin_spymaster_attack_requirements,
    goblin_spymaster_end_step_trigger,
    jeskai_infiltrator_combat_damage_trigger,
    locke_mug_attack_trigger,
    make_copy_without_blitz,
    project_manifested_for_viewer,
    resolve_sabin_blitz,
    sabin_blitz_dies_trigger,
    sabin_blitz_end_step_sacrifice,
    turn_up_manifested,
    validate_forced_attack_declaration,
    validate_odric_block_proposal,
)
from common import resolve_pinned_card_db

PINNED_DB = resolve_pinned_card_db()
FRAGMENT_PATH = (Path(__file__).resolve().parent / "fixtures" / "cap-fragments" / "P2_wire_combat_decl_capabilities.json")
PROFILE = "commander_review"


def _load_raw_registry() -> dict:
    return read_capability_registry_document(Path("quorune/rules/capability-registry.json"))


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


class P2WireCombatDeclTests(unittest.TestCase):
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
        kept_exact_template: str,
        wired_indices: tuple[int, ...],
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
        self.assertTrue(ir.faces[0].nodes[0].exact)
        self.assertEqual(kept_exact_template, ir.faces[0].nodes[0].template_id)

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
        self.assertEqual(1, len(programs))

        # Fail closed when capability is withdrawn.
        reg_without = _registry_without(self.base_registry, cap_id)
        ir_stripped = compile_oracle_card(
            rec,
            capability_registry=reg_without,
            capability_profile=PROFILE,
        )
        self.assertNotEqual("exact", ir_stripped.status)
        self.assertTrue(ir_stripped.material_residuals)
        self.assertIn(f"capability:missing:{cap_id}", _all_blockers(ir_stripped))

        # Fail closed when no registry is supplied.
        ir_none = compile_oracle_card(
            rec,
            capability_registry=None,
            capability_profile=PROFILE,
        )
        self.assertNotEqual("exact", ir_none.status)
        self.assertTrue(ir_none.material_residuals)

    def test_p2_wire_combat_decl_goblin_spymaster_exact_and_fail_closed(self) -> None:
        self._assert_card_exact_and_fail_closed(
            name="Goblin Spymaster",
            cap_id=CAPABILITY_GOBLIN_SPYMASTER,
            deps=GOBLIN_SPYMASTER_DEPS,
            expected_node_count=2,
            kept_exact_template="printed-keyword-list-v1",
            wired_indices=(1,),
        )

    def test_p2_wire_combat_decl_odric_exact_and_fail_closed(self) -> None:
        self._assert_card_exact_and_fail_closed(
            name="Odric, Master Tactician",
            cap_id=CAPABILITY_ODRIC_BLOCK_CHOICE,
            deps=ODRIC_DEPS,
            expected_node_count=2,
            kept_exact_template="printed-keyword-list-v1",
            wired_indices=(1,),
        )

    def test_p2_wire_combat_decl_sabin_exact_and_fail_closed(self) -> None:
        self._assert_card_exact_and_fail_closed(
            name="Sabin, Master Monk",
            cap_id=CAPABILITY_SABIN_BLITZ_GY,
            deps=SABIN_DEPS,
            expected_node_count=3,
            kept_exact_template="printed-keyword-list-v1",
            wired_indices=(1, 2),
        )

    def test_p2_wire_combat_decl_daxos_exact_and_fail_closed(self) -> None:
        self._assert_card_exact_and_fail_closed(
            name="Daxos of Meletis",
            cap_id=CAPABILITY_DAXOS_HIT_EXILE,
            deps=DAXOS_DEPS,
            expected_node_count=2,
            kept_exact_template="intrinsic-blocker-stat-evasion-v1",
            wired_indices=(1,),
        )

    def test_p2_wire_combat_decl_jeskai_exact_and_fail_closed(self) -> None:
        self._assert_card_exact_and_fail_closed(
            name="Jeskai Infiltrator",
            cap_id=CAPABILITY_JESKAI_MANIFEST_PILE,
            deps=JESKAI_DEPS,
            expected_node_count=2,
            kept_exact_template="intrinsic-no-other-creature-evasion-v1",
            wired_indices=(1,),
        )

    def test_p2_wire_combat_decl_locke_exact_and_fail_closed(self) -> None:
        self._assert_card_exact_and_fail_closed(
            name="Locke, Treasure Hunter",
            cap_id=CAPABILITY_LOCKE_MUG,
            deps=LOCKE_DEPS,
            expected_node_count=2,
            kept_exact_template="intrinsic-source-stat-evasion-v1",
            wired_indices=(1,),
        )

    def test_p2_wire_combat_decl_goblin_spymaster_rulings(self) -> None:
        rulings = _fetch_rulings(GOBLIN_SPYMASTER_ORACLE_ID)
        self.assertEqual(1, len(rulings))

        spy = CardSnapshot("s1", "s1@1", "Goblin Spymaster", GOBLIN_SPYMASTER_ORACLE_ID, "A", "A", "battlefield", "Creature — Goblin Rogue", power=2, toughness=1, keywords=("First strike",), capabilities=frozenset({CAPABILITY_GOBLIN_SPYMASTER}))
        self.assertIsNone(goblin_spymaster_end_step_trigger(spy, end_step_player="A", token_object_id="t0"))
        token = goblin_spymaster_end_step_trigger(spy, end_step_player="B", token_object_id="t1")
        self.assertIsNotNone(token)
        assert token is not None

        able = CardSnapshot("c1", "c1@1", "Bear", "o1", "B", "B", "battlefield", "Creature — Bear", power=2, toughness=2)
        tapped = CardSnapshot("c2", "c2@1", "Tapped", "o2", "B", "B", "battlefield", "Creature — Elf", power=1, toughness=1, tapped=True)
        cant = CardSnapshot("c3", "c3@1", "Pacified", "o3", "B", "B", "battlefield", "Creature", power=2, toughness=2, cant_attack=True)
        costly = CardSnapshot("c4", "c4@1", "Taxed", "o4", "B", "B", "battlefield", "Creature", power=2, toughness=2, attack_cost_required=True)
        bf = [spy, token, able, tapped, cant, costly]
        reqs = goblin_spymaster_attack_requirements("B", bf)
        self.assertEqual(["c1"], [r.variable for r in reqs])
        self.assertEqual((False, ("c1",)), validate_forced_attack_declaration("B", [], bf))
        self.assertEqual((True, ()), validate_forced_attack_declaration("B", ["c1"], bf))

    def test_p2_wire_combat_decl_odric_rulings(self) -> None:
        rulings = _fetch_rulings(ODRIC_MASTER_TACTICIAN_ORACLE_ID)
        self.assertEqual(3, len(rulings))

        odric = CardSnapshot("od", "od@1", "Odric, Master Tactician", ODRIC_MASTER_TACTICIAN_ORACLE_ID, "A", "A", "battlefield", "Legendary Creature — Human Soldier", power=3, toughness=4, keywords=("First strike",), capabilities=frozenset({CAPABILITY_ODRIC_BLOCK_CHOICE}))
        others = [CardSnapshot(f"a{i}", f"a{i}@1", f"Attacker {i}", f"oa{i}", "A", "A", "battlefield", "Creature", power=2, toughness=2) for i in range(3)]
        blocker_free = CardSnapshot("b1", "b1@1", "Wall", "ob1", "B", "B", "battlefield", "Creature", power=2, toughness=4)
        blocker_cost = CardSnapshot("b2", "b2@1", "Guard", "ob2", "B", "B", "battlefield", "Creature", power=2, toughness=2, block_cost_required=True)
        ctrl = activate_odric_block_control(odric, [odric, *others], combat_id="c1")
        self.assertIsNotNone(ctrl)
        assert ctrl is not None
        bf = [odric, *others, blocker_free, blocker_cost]
        att_map = {c.object_id: c for c in [odric, *others]}
        def_map = {c.object_id: "B" for c in [odric, *others]}
        # Can choose no blockers.
        self.assertTrue(validate_odric_block_proposal(ctrl, combat_id="c1", proposer="A", proposal={}, attackers_by_id=att_map, attack_defender_by_attacker=def_map, battlefield_cards=bf).accepted)
        # Declined optional blocking cost requires reproposal.
        verdict = validate_odric_block_proposal(ctrl, combat_id="c1", proposer="A", proposal={"b2": ["a0"]}, attackers_by_id=att_map, attack_defender_by_attacker=def_map, battlefield_cards=bf, declined_block_cost_ids=("b2",))
        self.assertFalse(verdict.accepted)
        self.assertTrue(verdict.reproposal_required)
        self.assertEqual(("b2",), verdict.declined_blockers)

    def test_p2_wire_combat_decl_sabin_rulings(self) -> None:
        rulings = _fetch_rulings(SABIN_MASTER_MONK_ORACLE_ID)
        self.assertEqual(5, len(rulings))

        sabin = CardSnapshot("sb", "sb@1", "Sabin, Master Monk", SABIN_MASTER_MONK_ORACLE_ID, "A", "A", "graveyard", "Legendary Creature — Human Noble Monk", mana_cost="{4}{R}", mana_value=5, power=4, toughness=3, keywords=("Double strike", "Blitz"), capabilities=frozenset({CAPABILITY_SABIN_BLITZ_GY}))
        discard = CardSnapshot("d1", "d1@1", "Mountain", "dm1", "A", "A", "hand", "Basic Land — Mountain")
        draw_card = CardSnapshot("dr", "dr@1", "Bolt", "dr1", "A", "A", "library", "Instant")
        hand = [discard]
        gy = [sabin]
        stack: list[CardSnapshot] = []
        bf: list[CardSnapshot] = []
        lib = [draw_card]
        self.assertFalse(can_cast_sabin(sabin, seat="A", use_blitz=False, is_main_phase_empty_stack=True, hand_card_ids=["d1"])[0])
        receipt = cast_sabin_with_blitz(sabin, seat="A", turn_number=3, is_main_phase_empty_stack=True, hand=hand, discard_choice_id="d1", graveyard=gy, stack=stack)
        resolve_sabin_blitz(sabin, receipt, stack=stack, battlefield=bf)
        copy = make_copy_without_blitz(sabin, new_object_id="cp", controller="A")
        self.assertFalse(copy.has_keyword("haste"))
        self.assertIsNone(sabin_blitz_dies_trigger(copy, receipt, library=lib, hand=hand))
        self.assertTrue(sabin_blitz_end_step_sacrifice(receipt, battlefield=bf, graveyard=gy))
        self.assertEqual(draw_card, sabin_blitz_dies_trigger(sabin, receipt, library=lib, hand=hand))
        # Second end-step sac is a no-op because Sabin is no longer on the battlefield.
        self.assertFalse(sabin_blitz_end_step_sacrifice(receipt, battlefield=bf, graveyard=gy))

    def test_p2_wire_combat_decl_daxos_rulings(self) -> None:
        rulings = _fetch_rulings(DAXOS_OF_MELETIS_ORACLE_ID)
        self.assertEqual(4, len(rulings))

        daxos = CardSnapshot("dx", "dx@1", "Daxos of Meletis", DAXOS_OF_MELETIS_ORACLE_ID, "A", "A", "battlefield", "Legendary Creature — Human Soldier", power=2, toughness=2, capabilities=frozenset({CAPABILITY_DAXOS_HIT_EXILE}))
        small = CardSnapshot("sm", "sm@1", "Bear", "osm", "B", "B", "battlefield", "Creature", power=2, toughness=2)
        big = CardSnapshot("bg", "bg@1", "Hill Giant", "obg", "B", "B", "battlefield", "Creature", power=3, toughness=3)
        self.assertTrue(can_block_pair(daxos, small, battlefield_cards=[daxos, small])[0])
        self.assertFalse(can_block_pair(daxos, big, battlefield_cards=[daxos, big])[0])

        land = CardSnapshot("ld", "ld@1", "Island", "old", "B", "B", "library", "Basic Land — Island", mana_value=0)
        exile: list[CardSnapshot] = []
        life = {"A": 40}
        res_land = daxos_combat_damage_trigger(daxos, target_kind="player", damaged_player="B", damage_amount=2, is_combat=True, damaged_player_library=[land], exile=exile, life_totals=life, turn_number=2)
        self.assertEqual(0, res_land.life_gained)
        assert res_land.permission is not None
        self.assertFalse(can_cast_with_daxos_permission(res_land.permission, actor="A", current_turn=2, exile=exile, is_normal_timing_legal=True)[0])

    def test_p2_wire_combat_decl_jeskai_rulings(self) -> None:
        rulings = _fetch_rulings(JESKAI_INFILTRATOR_ORACLE_ID)
        self.assertEqual(30, len(rulings))

        ji = CardSnapshot("ji", "ji@1", "Jeskai Infiltrator", JESKAI_INFILTRATOR_ORACLE_ID, "B", "A", "battlefield", "Creature — Human Monk", mana_cost="{2}{U}", power=2, toughness=3, capabilities=frozenset({CAPABILITY_JESKAI_MANIFEST_PILE}))
        top = CardSnapshot("tp", "tp@1", "Grizzly Bears", "otp", "A", "A", "library", "Creature — Bear", mana_cost="{1}{G}", power=2, toughness=2)
        bf = [ji]
        lib = [top]
        exile: list[CardSnapshot] = []
        res = jeskai_infiltrator_combat_damage_trigger(ji, target_kind="player", damage_amount=2, is_combat=True, battlefield=bf, controller_library=lib, exile=exile, shuffle_seed="seed-1")
        self.assertEqual(2, len(res.manifested_ids))
        # Owner B can identify their own stolen face-down card; third-party C cannot.
        ji_view_b = project_manifested_for_viewer(ji, viewer="B")
        ji_view_c = project_manifested_for_viewer(ji, viewer="C")
        self.assertIn("visible_identity", ji_view_b)
        self.assertNotIn("visible_identity", ji_view_c)
        # Turning up preserves tapped state.
        ji.tapped = True
        self.assertTrue(can_turn_up_manifested(ji, actor="A")[0])
        self.assertTrue(turn_up_manifested(ji, actor="A")[0])
        self.assertTrue(ji.tapped)

    def test_p2_wire_combat_decl_locke_rulings(self) -> None:
        rulings = _fetch_rulings(LOCKE_TREASURE_HUNTER_ORACLE_ID)
        self.assertEqual(6, len(rulings))

        locke = CardSnapshot("lk", "lk@1", "Locke, Treasure Hunter", LOCKE_TREASURE_HUNTER_ORACLE_ID, "A", "A", "battlefield", "Legendary Creature — Human Rogue", power=2, toughness=3, capabilities=frozenset({CAPABILITY_LOCKE_MUG}))
        c_a = CardSnapshot("la", "la@1", "Mountain", "ola", "A", "A", "library", "Basic Land — Mountain")
        c_b = CardSnapshot("lb", "lb@1", "Swamp", "olb", "B", "B", "library", "Basic Land — Swamp")
        c_c = CardSnapshot("lc", "lc@1", "Bolt", "olc", "C", "C", "library", "Instant")
        bf = [locke]
        gys: dict[str, list[CardSnapshot]] = {"A": [], "B": [], "C": []}
        res = locke_mug_attack_trigger(
            locke,
            is_declared_attacker=True,
            active_seats=("A", "B", "C"),
            active_player="A",
            libraries={"A": [c_a], "B": [c_b], "C": [c_c]},
            graveyards=gys,
            battlefield=bf,
            turn_number=4,
            treasure_object_id="tr1",
        )
        self.assertEqual(2, res.lands_milled_count)
        self.assertTrue(res.treasure_created)
        self.assertEqual(1, sum(1 for c in bf if c.name == "Treasure Token"))
        assert res.permission is not None
        # Using another permission does not consume Locke's remaining cast.
        self.assertTrue(cast_with_locke_mug(res.permission, actor="A", card_object_id="lc", current_turn=4, graveyards=gys, is_normal_timing_legal=True, use_locke_permission=False)[0])
        self.assertEqual(1, res.permission.remaining_casts)
        self.assertTrue(cast_with_locke_mug(res.permission, actor="A", card_object_id="lc", current_turn=4, graveyards=gys, is_normal_timing_legal=True, use_locke_permission=True)[0])
        self.assertEqual(0, res.permission.remaining_casts)


if __name__ == "__main__":
    unittest.main()
