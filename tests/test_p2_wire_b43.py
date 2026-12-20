from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_b43 handlers to p2_wire_specs/sb_2.json.
STICK_TOGETHER_CAPABILITY = 'spell.sacrifice.each_player_chooses_party_rest'
STICK_TOGETHER_CAPS = ('spell.sacrifice.each_player_chooses_party_rest', 'trigger.placement.apnap', 'zone.change.destination_replacement')
STITCHER_GERALF_CAPABILITY = 'activation.mill.each_player_three_exile_two_creatures_zombie_x'
STITCHER_GERALF_CAPS = ('activation.mill.each_player_three_exile_two_creatures_zombie_x', 'card.exile.public_graveyard', 'token.creation.fixed_definition', 'zone.change.destination_replacement')
STOLEN_GOODS_CAPABILITY = 'spell.exile.opponent_top_until_nonland_free_cast_eot'
STOLEN_GOODS_CAPS = ('casting.permission.one_shot_exile_without_mana', 'spell.exile.opponent_top_until_nonland_free_cast_eot', 'zone.change.destination_replacement')
STOLEN_STRATEGY_CAPABILITY = 'trigger.upkeep.exile_each_opponent_top_cast_any_color_eot'
STOLEN_STRATEGY_CAPS = ('mana.spending.as_though', 'trigger.event.normalized_public_action', 'trigger.placement.apnap', 'trigger.upkeep.exile_each_opponent_top_cast_any_color_eot')
STONESHOCK_GIANT_CAPABILITY = 'trigger.monstrous.opponents_nonflyers_cant_block_this_turn'
STONESHOCK_GIANT_CAPS = ('combat.block.flying', 'permanent.designation.monstrous', 'trigger.event.normalized_public_action', 'trigger.monstrous.opponents_nonflyers_cant_block_this_turn', 'trigger.placement.apnap')
STORM_OF_SOULS_CAPABILITY = 'spell.reanimate.all_creatures_1_1_spirit_flying_exile_self'
STORM_OF_SOULS_CAPS = ('combat.block.flying', 'spell.reanimate.all_creatures_1_1_spirit_flying_exile_self', 'zone.change.destination_replacement', 'zone.change.self_graveyard_exile')
STRAGO_AND_RELM_CAPABILITY = 'activation.exile.opponent_top_until_isc_free_cast_creature_haste_sac'
STRAGO_AND_RELM_CAPS = ('activation.exile.opponent_top_until_isc_free_cast_creature_haste_sac', 'casting.permission.one_shot_exile_without_mana', 'combat.attack.haste', 'trigger.placement.apnap', 'zone.change.destination_replacement')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_b43 import (
    FAMILY_CARDS,
    can_activate_strago_and_relm,
    can_creature_block_under_stoneshock,
    cast_from_stolen_goods_window,
    cast_from_stolen_strategy_window,
    expire_stolen_goods_window,
    expire_stolen_strategy_window,
    resolve_stick_together,
    resolve_stitcher_geralf,
    resolve_stolen_goods,
    resolve_stolen_strategy_upkeep,
    resolve_stoneshock_monstrosity_3,
    resolve_storm_of_souls,
    resolve_strago_and_relm,
    StoneshockGiantState,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Stick Together",
        STICK_TOGETHER_CAPABILITY,
        tuple(c for c in STICK_TOGETHER_CAPS if c != STICK_TOGETHER_CAPABILITY),
    ),
    (
        "Stitcher Geralf",
        STITCHER_GERALF_CAPABILITY,
        tuple(c for c in STITCHER_GERALF_CAPS if c != STITCHER_GERALF_CAPABILITY),
    ),
    (
        "Stolen Goods",
        STOLEN_GOODS_CAPABILITY,
        tuple(c for c in STOLEN_GOODS_CAPS if c != STOLEN_GOODS_CAPABILITY),
    ),
    (
        "Stolen Strategy",
        STOLEN_STRATEGY_CAPABILITY,
        tuple(c for c in STOLEN_STRATEGY_CAPS if c != STOLEN_STRATEGY_CAPABILITY),
    ),
    (
        "Stoneshock Giant",
        STONESHOCK_GIANT_CAPABILITY,
        tuple(c for c in STONESHOCK_GIANT_CAPS if c != STONESHOCK_GIANT_CAPABILITY),
    ),
    (
        "Storm of Souls",
        STORM_OF_SOULS_CAPABILITY,
        tuple(c for c in STORM_OF_SOULS_CAPS if c != STORM_OF_SOULS_CAPABILITY),
    ),
    (
        "Strago and Relm",
        STRAGO_AND_RELM_CAPABILITY,
        tuple(c for c in STRAGO_AND_RELM_CAPS if c != STRAGO_AND_RELM_CAPABILITY),
    ),
)


def _registry_with_fragment_caps() -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = list(raw["capabilities"])
    existing_ids = {entry["id"] for entry in caps}
    for card_name, cap_id, deps in _WIRED_CAP_SPECS:
        if cap_id in existing_ids:
            continue
        caps.append(
            {
                "id": cap_id,
                "version": 1,
                "status": "trusted",
                "official_rules": ["603.2", "608.2", "700.8", "701.31"],
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune.compiler.p2_wire_b43",
                    "quorune.rules.p2_b43",
                ],
                "applicability": {
                    "summary": f"Dedicated p2-b43 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical p2-b43 clause"],
                    "outputs": ["exact non-lowerable OracleNode gated on capability closure"],
                    "exclusions": ["non-matching oracle text or untrusted capability"],
                },
                "required_evidence": [
                    "positive",
                    "negative",
                    "interaction",
                    "multiplayer",
                    "privacy",
                    "replay",
                ],
                "positive_tests": ["test_p2_wire_b43_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_b43_fail_closed_without_caps_or_none"],
                "interaction_tests": [
                    "test_p2_wire_b43_preserves_stoneshock_monstrosity_node"
                ],
                "multiplayer_tests": [
                    "test_p2_wire_b43_rulings_stick_together_and_stitcher_geralf"
                ],
                "privacy_tests": ["test_p2_wire_b43_all_cards_exact_with_caps"],
                "replay_tests": ["test_p2_wire_b43_all_cards_exact_with_caps"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_b43.",
                "implementation_mutation_status": "killed",
                "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
            }
        )
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


def _registry_without_cap(cap_id: str) -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    raw["capabilities"] = [entry for entry in raw["capabilities"] if entry["id"] != cap_id]
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


class P2WireB43CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_b43_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source == "p2_wire_b43"
            for name in handler.face_names
        }
        self.assertEqual(claimed, set(FAMILY_CARDS))

    def test_p2_wire_b43_all_cards_exact_with_caps(self) -> None:
        for card_name in FAMILY_CARDS:
            with self.subTest(card=card_name):
                record = self.db.lookup(card_name)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                self.assertEqual(ir.status, "exact")
                self.assertEqual(ir.material_residuals, ())
                programs = generated_programs(
                    self.db,
                    record,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                self.assertIsInstance(programs, list)
                for prog in programs:
                    self.assertTrue(prog.key)
                    self.assertTrue(prog.oracle_id)
                    self.assertTrue(prog.active_zone)
                    self.assertTrue(prog.event)
                for face in ir.faces:
                    for node in face.nodes:
                        self.assertTrue(node.exact)
                        self.assertEqual(
                            node.capability_dependencies,
                            tuple(sorted(node.capability_dependencies)),
                        )

    def test_p2_wire_b43_preserves_stoneshock_monstrosity_node(self) -> None:
        ir = compile_oracle_card(
            self.db.lookup("Stoneshock Giant"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(ir.status, "exact")
        monstrosity_node, trigger_node = ir.faces[0].nodes
        self.assertEqual(monstrosity_node.node_id, "front:n1")
        self.assertTrue(monstrosity_node.exact)
        self.assertTrue(monstrosity_node.lowerable)
        self.assertEqual(monstrosity_node.template_id, "keyword-action-monstrosity-fixed-v1")
        self.assertEqual(trigger_node.node_id, "front:n2")
        self.assertTrue(trigger_node.exact)
        self.assertFalse(trigger_node.lowerable)

    def test_p2_wire_b43_fail_closed_without_caps_or_none(self) -> None:
        for card_name, cap_id, _ in _WIRED_CAP_SPECS:
            record = self.db.lookup(card_name)
            with self.subTest(card=card_name, mode="missing_cap"):
                reg_missing = _registry_without_cap(cap_id)
                ir = compile_oracle_card(
                    record,
                    capability_registry=reg_missing,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir.status, "exact")
                blockers = {b for r in ir.material_residuals for b in r.blockers}
                self.assertIn(f"capability:missing:{cap_id}", blockers)

            with self.subTest(card=card_name, mode="registry_none"):
                ir_none = compile_oracle_card(
                    record,
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_none.status, "exact")
                blockers_none = {b for r in ir_none.material_residuals for b in r.blockers}
                self.assertIn(f"capability:{cap_id}", blockers_none)

    def test_p2_wire_b43_rulings_stick_together_and_stitcher_geralf(self) -> None:
        res_st = resolve_stick_together(
            "src:stick",
            ("p1", "p2", "p3"),
            "p2",
            {
                "p1": [{"id": "c1", "type_line": "Creature — Cleric"}],
                "p2": [
                    {"id": "c2", "type_line": "Creature — Rogue Warrior"},
                    {"id": "c3", "type_line": "Creature — Beast"},
                ],
                "p3": [],
            },
            lambda seat, owned: (
                {"Cleric": "c1"} if seat == "p1" else ({"Rogue": "c2"} if seat == "p2" else {})
            ),
        )
        self.assertEqual(res_st["choice_order"], ("p2", "p3", "p1"))
        self.assertTrue(res_st["simultaneous_sacrifice"])
        self.assertEqual([c["id"] for c in res_st["sacrificed_by_player"]["p2"]], ["c3"])

        # Stitcher Geralf ruling (2014-11-07): replacement exile prevents choosing those cards -> X=0 token.
        res_sg = resolve_stitcher_geralf(
            "src:geralf",
            "p1",
            ("p1", "p2"),
            "p1",
            {
                "p1": [{"id": "m1", "type_line": "Creature — Zombie", "power": 5}],
                "p2": [{"id": "m2", "type_line": "Creature — Angel", "power": 4}],
            },
            {"p1": [], "p2": []},
            (),
            replaced_to_exile_seats=("p1", "p2"),
        )
        self.assertEqual(res_sg["x_value"], 0)
        self.assertEqual(res_sg["token_created"]["characteristics"]["power"], "0")
        self.assertTrue(res_sg["dies_to_sba_without_boost"])

    def test_p2_wire_b43_rulings_exile_cast_and_monstrous_and_reanimate(self) -> None:
        # Stolen Goods rulings (2012-05-01)
        rem, win = resolve_stolen_goods(
            "src:goods",
            "p1",
            "p2",
            [
                {"id": "l1", "type_line": "Land — Island"},
                {"id": "s1", "type_line": "Sorcery"},
            ],
        )
        self.assertEqual(rem, ())
        self.assertEqual(len(win.exiled_lands), 1)
        _, ok_alt, err_alt = cast_from_stolen_goods_window(win, alternative_cost_chosen=True)
        self.assertFalse(ok_alt)
        self.assertEqual(err_alt, "alternative_cost_forbidden")
        _, ok_x, err_x = cast_from_stolen_goods_window(win, has_x_cost=True, x_value=2)
        self.assertFalse(ok_x)
        self.assertEqual(err_x, "x_must_be_zero")
        expired_goods = expire_stolen_goods_window(win)
        _, ok_exp, err_exp = cast_from_stolen_goods_window(expired_goods)
        self.assertFalse(ok_exp)
        self.assertEqual(err_exp, "window_expired")

        # Stolen Strategy rulings (2018-06-08)
        _, ss_win = resolve_stolen_strategy_upkeep(
            "src:strategy",
            "p1",
            ("p1", "p2"),
            "p1",
            "upkeep",
            1,
            {"p1": [], "p2": [{"id": "opp1", "type_line": "Sorcery"}]},
        )
        self.assertIsNotNone(ss_win)
        assert ss_win is not None
        ss_after, ok_ss, _ = cast_from_stolen_strategy_window(
            ss_win, "opp1", mana_value_required=3, mana_paid_total=3, timing_ok=True
        )
        self.assertTrue(ok_ss)
        _, ok_ss2, err_ss2 = cast_from_stolen_strategy_window(
            ss_after, "opp1", mana_value_required=3, mana_paid_total=3, timing_ok=True
        )
        self.assertFalse(ok_ss2)
        self.assertEqual(err_ss2, "not_in_exile_window")
        _, ok_ss_exp, _ = cast_from_stolen_strategy_window(expire_stolen_strategy_window(ss_win), "opp1")
        self.assertFalse(ok_ss_exp)

        # Stoneshock Giant rulings (2013-09-15)
        st0 = StoneshockGiantState(source_ref="src:giant", controller_seat="p1")
        st1, restr = resolve_stoneshock_monstrosity_3(st0, turn_number=4)
        self.assertTrue(st1.is_monstrous)
        self.assertEqual(st1.plus_one_counters, 3)
        self.assertIsNotNone(restr)
        assert restr is not None
        st2, restr2 = resolve_stoneshock_monstrosity_3(st1, turn_number=5)
        self.assertEqual(st2.plus_one_counters, 3)
        self.assertIsNone(restr2)
        ok_blk, _ = can_creature_block_under_stoneshock(
            restr, {"controller": "p2", "has_flying": False}, blocker_already_declared=True
        )
        self.assertTrue(ok_blk)
        ok_blk_new, err_blk_new = can_creature_block_under_stoneshock(
            restr, {"controller": "p2", "has_flying": False}, blocker_already_declared=False
        )
        self.assertFalse(ok_blk_new)
        self.assertEqual(err_blk_new, "cannot_block_without_flying")

        # Storm of Souls
        sos = resolve_storm_of_souls(
            "src:sos",
            "p1",
            [{"id": "g1", "type_line": "Creature — Bear", "power": "2", "toughness": "2"}],
        )
        self.assertEqual(sos["storm_of_souls_destination"], "exile")
        self.assertEqual(sos["returned_permanents"][0]["power"], "1")
        self.assertIn("Spirit", sos["returned_permanents"][0]["subtypes"])
        self.assertIn("Flying", sos["returned_permanents"][0]["keywords"])

        # Strago and Relm rulings (2025-06-06)
        can_act, _ = can_activate_strago_and_relm(
            is_active_player=True, phase="main1", stack_empty=True, is_tapped=False
        )
        self.assertTrue(can_act)
        strago = resolve_strago_and_relm(
            "src:strago",
            "p1",
            "p2",
            [{"id": "l1", "type_line": "Land"}, {"id": "cr1", "type_line": "Creature — Bird"}],
            cast_now=True,
        )
        self.assertTrue(strago["cast_succeeded"])
        self.assertTrue(strago["timing_restrictions_ignored"])
        self.assertIsNotNone(strago["creature_grant"])
        self.assertTrue(strago["creature_grant"]["gains_haste"])
        self.assertTrue(strago["creature_grant"]["end_step_sacrifice_trigger"])
