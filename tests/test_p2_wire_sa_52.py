"""Compiler wiring, fail-closed gating, and Scryfall ruling tests for Stage A wave sa-52."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sqlite3
import unittest

from quorune.carddb import CardDatabase
# Constants migrated from retired quorune.compiler.p2_wire_sa_52 to p2_wire_specs/sa_43_56.json.
import json as _sa_json
from pathlib import Path as _sa_Path

_SA_SPEC_HANDLERS = {h["handler_id"]: h for h in _sa_json.loads((_sa_Path(__file__).resolve().parent.parent / "quorune" / "compiler" / "p2_wire_specs" / "sa_43_56.json").read_text(encoding="utf-8"))["handlers"]}
CAP_GATE_TO_THE_AFTERLIFE = 'activation.search_multi_zone.named_god_pharaohs_gift_six_creatures'
CAP_GOD_PHARAOHS_GIFT = 'trigger.begin_combat.exile_gy_creature_token_copy_4_4_black_zombie_haste'
CAP_LOST_MONARCH_OF_IFNIR = 'trigger.second_main.zombie_combat_damage_mill_three_return_creature'
CAP_NISSA_WORLDSOUL_SPEAKER = 'casting.alternative_cost.eight_energy_for_permanent_spells'
CAP_ON_WINGS_OF_GOLD = 'continuous.power_toughness_flying.controlled_zombie_or_token_anthem'
CAP_PEEMA_AETHER_SEER = 'trigger.etb.energy_equal_greatest_power_controlled'
GATE_TO_THE_AFTERLIFE_DEPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-52-gate-to-the-afterlife"]["nodes"][0]["capability_deps"])
GOD_PHARAOHS_GIFT_DEPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-52-god-pharaoh-s-gift"]["nodes"][0]["capability_deps"])
LOST_MONARCH_OF_IFNIR_DEPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-52-lost-monarch-of-ifnir"]["nodes"][0]["capability_deps"])
NISSA_WORLDSOUL_SPEAKER_DEPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-52-nissa-worldsoul-speaker"]["nodes"][0]["capability_deps"])
ON_WINGS_OF_GOLD_DEPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-52-on-wings-of-gold"]["nodes"][0]["capability_deps"])
PEEMA_AETHER_SEER_DEPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-52-peema-aether-seer"]["nodes"][0]["capability_deps"])
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_52 import (
    can_activate_gate_to_the_afterlife,
    can_trigger_lost_monarch_second_main,
    gate_triggers_on_simultaneous_death,
    nissa_energy_alt_cost_payment,
    on_wings_of_gold_buff,
    on_wings_of_gold_token_count_for_gy_leave,
    peema_aether_seer_block_requirement,
    peema_aether_seer_etb_energy,
    resolve_gate_to_the_afterlife_search,
    resolve_god_pharaohs_gift_trigger,
    resolve_lost_monarch_second_main,
    zombie_afflict_amount,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
REGISTRY_PATH = REPO_ROOT / "quorune" / "rules" / "capability-registry.json"
PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)
FRAGMENT_PATH = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\pr615-repair\cap-fragments\P2_wire_sa_52_capabilities.json"
)
PROFILE = "commander_review"


def _load_raw_registry() -> dict:
    return json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))


def _registry_with_fragment_caps(base: CapabilityRegistry) -> CapabilityRegistry:
    raw = _load_raw_registry()
    frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    caps = raw["capabilities"]
    template = next(c for c in caps if c.get("status") == "trusted")
    existing_ids = {entry["id"] for entry in caps}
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
        if promoted["id"] in existing_ids:
            caps[:] = [promoted if c["id"] == promoted["id"] else c for c in caps]
        else:
            caps.append(promoted)
            existing_ids.add(promoted["id"])
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(base.evidence_fingerprint)
    return reg


def _registry_without(base: CapabilityRegistry, *cap_ids: str) -> CapabilityRegistry:
    removed = set(cap_ids)
    raw = _load_raw_registry()
    raw["capabilities"] = [entry for entry in raw["capabilities"] if entry.get("id") not in removed]
    for entry in raw["capabilities"]:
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


class P2WireSa52Tests(unittest.TestCase):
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

        # Positive: all fragment capabilities promoted & trusted.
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

        # Negative: missing required capability fails closed with capability:missing:<id>.
        reg_without = _registry_without(self.base_registry, cap_id)
        ir_stripped = compile_oracle_card(
            rec,
            capability_registry=reg_without,
            capability_profile=PROFILE,
        )
        self.assertNotEqual("exact", ir_stripped.status)
        self.assertTrue(ir_stripped.material_residuals)
        self.assertIn(f"capability:missing:{cap_id}", _all_blockers(ir_stripped))

        # Negative: capability_registry=None fails closed with capability:<id>.
        ir_none = compile_oracle_card(
            rec,
            capability_registry=None,
            capability_profile=PROFILE,
        )
        self.assertNotEqual("exact", ir_none.status)
        self.assertTrue(ir_none.material_residuals)
        self.assertIn(f"capability:{cap_id}", _all_blockers(ir_none))

    def test_p2_wire_sa_52_gate_to_the_afterlife_exact_and_fail_closed(self) -> None:
        self._assert_card_exact_and_fail_closed(
            name="Gate to the Afterlife",
            cap_id=CAP_GATE_TO_THE_AFTERLIFE,
            deps=GATE_TO_THE_AFTERLIFE_DEPS,
            expected_node_count=2,
            kept_exact_indices=((0, "fixed-typed-effect-creature-death-trigger-v1"),),
            wired_indices=(1,),
            expected_program_count=2,
        )

    def test_p2_wire_sa_52_god_pharaohs_gift_exact_and_fail_closed(self) -> None:
        self._assert_card_exact_and_fail_closed(
            name="God-Pharaoh's Gift",
            cap_id=CAP_GOD_PHARAOHS_GIFT,
            deps=GOD_PHARAOHS_GIFT_DEPS,
            expected_node_count=1,
            kept_exact_indices=(),
            wired_indices=(0,),
            expected_program_count=0,
        )

    def test_p2_wire_sa_52_lost_monarch_of_ifnir_exact_and_fail_closed(self) -> None:
        self._assert_card_exact_and_fail_closed(
            name="Lost Monarch of Ifnir",
            cap_id=CAP_LOST_MONARCH_OF_IFNIR,
            deps=LOST_MONARCH_OF_IFNIR_DEPS,
            expected_node_count=4,
            kept_exact_indices=(
                (0, "fixed-keyword-afflict-event-effect-v1"),
                (1, "continuous-fixed-keyword-event-grant-v1"),
                (2, "fixed-keyword-afflict-event-effect-v1"),
            ),
            wired_indices=(3,),
            expected_program_count=3,
        )

    def test_p2_wire_sa_52_nissa_worldsoul_speaker_exact_and_fail_closed(self) -> None:
        self._assert_card_exact_and_fail_closed(
            name="Nissa, Worldsoul Speaker",
            cap_id=CAP_NISSA_WORLDSOUL_SPEAKER,
            deps=NISSA_WORLDSOUL_SPEAKER_DEPS,
            expected_node_count=2,
            kept_exact_indices=((0, "fixed-counter-controlled-land-entry-trigger-v1"),),
            wired_indices=(1,),
            expected_program_count=1,
        )

    def test_p2_wire_sa_52_on_wings_of_gold_exact_and_fail_closed(self) -> None:
        self._assert_card_exact_and_fail_closed(
            name="On Wings of Gold",
            cap_id=CAP_ON_WINGS_OF_GOLD,
            deps=ON_WINGS_OF_GOLD_DEPS,
            expected_node_count=2,
            kept_exact_indices=((1, "fixed-typed-effect-public-zone-trigger-v1"),),
            wired_indices=(0,),
            expected_program_count=1,
        )

    def test_p2_wire_sa_52_peema_aether_seer_exact_and_fail_closed(self) -> None:
        self._assert_card_exact_and_fail_closed(
            name="Peema Aether-Seer",
            cap_id=CAP_PEEMA_AETHER_SEER,
            deps=PEEMA_AETHER_SEER_DEPS,
            expected_node_count=2,
            kept_exact_indices=((1, "activated-target-block-this-turn-eot-v1"),),
            wired_indices=(0,),
            expected_program_count=1,
        )

    def test_p2_wire_sa_52_gate_to_the_afterlife_rulings(self) -> None:
        rulings = _fetch_rulings("5a682ec5-78e6-4238-b5c2-e94b7a8f8066")
        self.assertEqual(2, len(rulings))

        five_creatures = [{"id": f"c{i}", "type_line": "Creature — Human"} for i in range(5)]
        self.assertFalse(can_activate_gate_to_the_afterlife(five_creatures))
        six_creatures = five_creatures + [{"id": "c5", "type_line": "Artifact Creature — Construct"}]
        self.assertTrue(can_activate_gate_to_the_afterlife(six_creatures))

        shuffled = []
        res_hand = resolve_gate_to_the_afterlife_search(
            graveyard=six_creatures,
            hand=[{"id": "gpg1", "name": "God-Pharaoh's Gift"}],
            library=[{"id": "lib1", "name": "Swamp"}],
            search_library=False,
            shuffle_fn=lambda: shuffled.append(True),
        )
        self.assertEqual("gpg1", res_hand.found_card_id)
        self.assertEqual("hand", res_hand.source_zone)
        self.assertTrue(res_hand.put_onto_battlefield)
        self.assertFalse(res_hand.library_shuffled)
        self.assertEqual([], shuffled)

        res_lib = resolve_gate_to_the_afterlife_search(
            graveyard=six_creatures,
            hand=[],
            library=[{"id": "gpg2", "name": "God-Pharaoh's Gift"}],
            search_library=True,
            shuffle_fn=lambda: shuffled.append(True),
        )
        self.assertEqual("gpg2", res_lib.found_card_id)
        self.assertEqual("library", res_lib.source_zone)
        self.assertTrue(res_lib.library_shuffled)
        self.assertEqual([True], shuffled)

        # Ruling 2017-04-18: triggers for nontoken creatures dying simultaneously.
        count = gate_triggers_on_simultaneous_death(
            [
                {"controller": "p1", "is_token": False, "type_line": "Creature — Zombie"},
                {"controller": "p1", "is_token": True, "type_line": "Creature — Zombie"},
                {"controller": "p2", "is_token": False, "type_line": "Creature — Elf"},
            ],
            controller="p1",
        )
        self.assertEqual(1, count)

    def test_p2_wire_sa_52_god_pharaohs_gift_rulings(self) -> None:
        rulings = _fetch_rulings("9f2d2fda-f098-4375-8fe9-63f929e3928c")
        self.assertEqual(5, len(rulings))

        declined = resolve_god_pharaohs_gift_trigger([], chosen_card_id=None)
        self.assertFalse(declined.did_exile)

        gy = [
            {
                "id": "angel1",
                "name": "Angel of Invention",
                "type_line": "Creature — Angel",
                "mana_cost": "{3}{W}{W}",
                "mana_value": 5,
                "etb_abilities": ("fabricate 2",),
            },
            {"id": "inst1", "name": "Cancel", "type_line": "Instant"},
        ]
        token = resolve_god_pharaohs_gift_trigger(gy, chosen_card_id="angel1")
        self.assertTrue(token.did_exile)
        self.assertEqual(4, token.power)
        self.assertEqual(4, token.toughness)
        self.assertEqual(("B",), token.colors)
        self.assertEqual(("Zombie",), token.subtypes)
        self.assertEqual("{3}{W}{W}", token.mana_cost)
        self.assertEqual(5, token.mana_value)
        self.assertEqual(("fabricate 2",), token.etb_abilities)
        self.assertEqual(("haste",), token.temporary_abilities_eot)

        with self.assertRaises(ValueError):
            resolve_god_pharaohs_gift_trigger(gy, chosen_card_id="inst1")

    def test_p2_wire_sa_52_lost_monarch_of_ifnir_rules(self) -> None:
        self.assertEqual(
            3,
            zombie_afflict_amount(
                is_source=True,
                is_zombie=True,
                same_controller=True,
                source_on_battlefield=True,
            ),
        )
        self.assertEqual(
            3,
            zombie_afflict_amount(
                is_source=False,
                is_zombie=True,
                same_controller=True,
                source_on_battlefield=True,
            ),
        )
        self.assertEqual(
            0,
            zombie_afflict_amount(
                is_source=False,
                is_zombie=True,
                same_controller=False,
                source_on_battlefield=True,
            ),
        )
        self.assertFalse(
            can_trigger_lost_monarch_second_main(zombie_dealt_combat_damage_to_player_this_turn=False)
        )
        no_hit = resolve_lost_monarch_second_main(
            [{"id": "m1", "type_line": "Creature — Zombie"}],
            [],
            zombie_dealt_combat_damage_to_player_this_turn=False,
        )
        self.assertFalse(no_hit.triggered)

        hit = resolve_lost_monarch_second_main(
            [
                {"id": "m1", "type_line": "Creature — Zombie"},
                {"id": "m2", "type_line": "Land"},
                {"id": "m3", "type_line": "Instant"},
                {"id": "m4", "type_line": "Creature — Demon"},
            ],
            [],
            zombie_dealt_combat_damage_to_player_this_turn=True,
            return_card_id="m1",
        )
        self.assertTrue(hit.triggered)
        self.assertEqual(("m1", "m2", "m3"), hit.milled_card_ids)
        self.assertEqual("m1", hit.returned_card_id)

    def test_p2_wire_sa_52_nissa_worldsoul_speaker_rulings(self) -> None:
        rulings = _fetch_rulings("00037840-6089-42ec-8c5c-281f9f474504")
        self.assertEqual(8, len(rulings))

        ok = nissa_energy_alt_cost_payment(
            10,
            type_line="Legendary Creature — Avatar",
            same_controller=True,
            choose_energy_alt_cost=True,
        )
        self.assertTrue(ok.allowed)
        self.assertTrue(ok.paid_alternative_cost)
        self.assertEqual(8, ok.energy_spent)
        self.assertEqual(2, ok.energy_remaining)

        too_low = nissa_energy_alt_cost_payment(
            7,
            type_line="Artifact",
            same_controller=True,
            choose_energy_alt_cost=True,
        )
        self.assertFalse(too_low.allowed)
        self.assertEqual("insufficient_energy", too_low.reason)

        non_perm = nissa_energy_alt_cost_payment(
            10,
            type_line="Sorcery",
            same_controller=True,
            choose_energy_alt_cost=True,
        )
        self.assertFalse(non_perm.allowed)
        self.assertEqual("non_permanent_spell", non_perm.reason)

    def test_p2_wire_sa_52_on_wings_of_gold_rules(self) -> None:
        zombie_tok = on_wings_of_gold_buff(
            type_line="Creature — Zombie",
            is_token=True,
            same_controller=True,
        )
        self.assertEqual((1, 1, ("flying",)), (zombie_tok.power_bonus, zombie_tok.toughness_bonus, zombie_tok.granted_keywords))

        non_zombie_non_tok = on_wings_of_gold_buff(
            type_line="Creature — Human",
            is_token=False,
            same_controller=True,
        )
        self.assertEqual((0, 0, ()), (non_zombie_non_tok.power_bonus, non_zombie_non_tok.toughness_bonus, non_zombie_non_tok.granted_keywords))

        opp_zombie = on_wings_of_gold_buff(
            type_line="Creature — Zombie",
            is_token=False,
            same_controller=False,
        )
        self.assertEqual((0, 0, ()), (opp_zombie.power_bonus, opp_zombie.toughness_bonus, opp_zombie.granted_keywords))

        self.assertEqual(0, on_wings_of_gold_token_count_for_gy_leave([]))
        self.assertEqual(1, on_wings_of_gold_token_count_for_gy_leave([{"id": "a"}, {"id": "b"}]))

    def test_p2_wire_sa_52_peema_aether_seer_rulings(self) -> None:
        rulings = _fetch_rulings("4a00f56e-e558-4239-bc75-fb0af7639042")
        self.assertEqual(12, len(rulings))

        # Ruling 2017-02-09: negative greatest power or empty board yields 0 {E}.
        self.assertEqual(0, peema_aether_seer_etb_energy([]))
        self.assertEqual(0, peema_aether_seer_etb_energy([{"power": -2}]))
        self.assertEqual(5, peema_aether_seer_etb_energy([{"power": 3}, {"power": 5}, {"power": 2}]))

        must = peema_aether_seer_block_requirement(
            3,
            target_is_tapped=False,
            cant_block=False,
            has_blocking_cost=False,
            defender_has_attackers=True,
        )
        self.assertTrue(must.must_block)
        self.assertTrue(must.blocker_controller_chooses_attacker)
        self.assertEqual(3, must.energy_spent)

        unpaid_cost = peema_aether_seer_block_requirement(
            3,
            target_is_tapped=False,
            cant_block=False,
            has_blocking_cost=True,
            pay_blocking_cost=False,
            defender_has_attackers=True,
        )
        self.assertFalse(unpaid_cost.must_block)
        self.assertEqual("blocking_cost_unpaid", unpaid_cost.reason)


if __name__ == "__main__":
    unittest.main()
