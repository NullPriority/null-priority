from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_b41 handlers to p2_wire_specs/sb_2.json.
REYHAN_CAPABILITY = 'counters.zone_change.transfer_plus_one_counters_dies_or_command'
REYHAN_CAPS = ('counter.producer.fixed_effect', 'counters.zone_change.transfer_plus_one_counters_dies_or_command', 'trigger.event.normalized_zone_change', 'trigger.placement.apnap')
ROSE_ROOM_CAPABILITY = 'trigger.alliance.resolution_count_treasure_or_reflexive_x_damage'
ROSE_ROOM_CAPS = ('damage.amount.positive', 'token.creation.fixed_definition', 'trigger.alliance.resolution_count_treasure_or_reflexive_x_damage', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
RUINOUS_INTRUSION_CAPABILITY = 'removal.exile.artifact_or_enchantment_and_lki_mv_counters'
RUINOUS_INTRUSION_CAPS = ('counter.producer.fixed_effect', 'permanent.exile.effect', 'removal.exile.artifact_or_enchantment_and_lki_mv_counters', 'zone.change.destination_replacement')
SCRAP_MASTERY_CAPABILITY = 'zone.mass_swap.graveyard_artifacts_exile_sacrifice_return'
SCRAP_MASTERY_CAPS = ('card.exile.public_graveyard', 'zone.change.destination_replacement', 'zone.mass_swap.graveyard_artifacts_exile_sacrifice_return')
SEPHIROTH_CAPABILITY = 'combat.modified.jenova_base_pt_and_graveyard_reunion'
SEPHIROTH_CAPS = ('combat.modified.jenova_base_pt_and_graveyard_reunion', 'counter.producer.fixed_effect', 'trigger.event.normalized_self_attack', 'trigger.placement.apnap', 'zone.self_move.activated')
SETZER_CAPABILITY = 'token.vehicle_blackjack_and_coin_flip_win_treasures'
SETZER_CAPS = ('token.creation.fixed_definition', 'token.creation.fixed_vehicle_crew', 'token.vehicle_blackjack_and_coin_flip_win_treasures', 'trigger.event.qualified_damage_singular', 'trigger.placement.apnap')
SEVEN_OF_NINE_CAPABILITY = 'activated.loot.reflexive_nonland_discard_charge_counters'
SEVEN_OF_NINE_CAPS = ('activated.loot.reflexive_nonland_discard_charge_counters', 'counter.producer.fixed_effect', 'trigger.placement.apnap', 'zone.discard.typed_cause', 'zone.draw.library_to_hand')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_b41 import (
    AttachedPermanentInfo,
    CELL_COUNTER,
    CHARGE_COUNTER,
    CreatureModificationState,
    P2_B41_CARDS,
    PLUS_ONE_COUNTER,
    SETZER_TREASURE_COUNT,
    activate_the_reunion,
    build_reyhan_death_or_command_trigger,
    can_activate_seven_of_nine,
    compute_layer7_pt,
    has_partner_keyword,
    is_creature_modified,
    record_rose_room_countered_trigger,
    resolve_jenova_cells_attack_trigger,
    resolve_reyhan_transfer,
    resolve_rose_room_alliance,
    resolve_rose_room_reflexive_damage,
    resolve_ruinous_intrusion,
    resolve_scrap_mastery,
    resolve_setzer_coin_flip_win,
    resolve_setzer_etb,
    resolve_setzer_vehicle_combat_damage,
    resolve_seven_of_nine_draw_discard,
    resolve_seven_of_nine_reflexive_trigger,
    reyhan_entry_counters,
    RoseRoomTurnState,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Reyhan, Last of the Abzan",
        REYHAN_CAPABILITY,
        tuple(c for c in REYHAN_CAPS if c != REYHAN_CAPABILITY),
    ),
    (
        "Rose Room Treasurer",
        ROSE_ROOM_CAPABILITY,
        tuple(c for c in ROSE_ROOM_CAPS if c != ROSE_ROOM_CAPABILITY),
    ),
    (
        "Ruinous Intrusion",
        RUINOUS_INTRUSION_CAPABILITY,
        tuple(c for c in RUINOUS_INTRUSION_CAPS if c != RUINOUS_INTRUSION_CAPABILITY),
    ),
    (
        "Scrap Mastery",
        SCRAP_MASTERY_CAPABILITY,
        tuple(c for c in SCRAP_MASTERY_CAPS if c != SCRAP_MASTERY_CAPABILITY),
    ),
    (
        "Sephiroth, Fallen Hero",
        SEPHIROTH_CAPABILITY,
        tuple(c for c in SEPHIROTH_CAPS if c != SEPHIROTH_CAPABILITY),
    ),
    (
        "Setzer, Wandering Gambler",
        SETZER_CAPABILITY,
        tuple(c for c in SETZER_CAPS if c != SETZER_CAPABILITY),
    ),
    (
        "Seven of Nine, Tertiary Adjunct",
        SEVEN_OF_NINE_CAPABILITY,
        tuple(c for c in SEVEN_OF_NINE_CAPS if c != SEVEN_OF_NINE_CAPABILITY),
    ),
)


def _strip_cap_and_dependents(caps: list[dict], cap_id: str) -> list[dict]:
    removed = {cap_id}
    changed = True
    while changed:
        changed = False
        for entry in caps:
            if entry["id"] not in removed and removed.intersection(entry.get("dependencies", ())):
                removed.add(entry["id"])
                changed = True
    return [entry for entry in caps if entry["id"] not in removed]


def _registry_without_cap(cap_id: str) -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    raw["capabilities"] = _strip_cap_and_dependents(list(raw["capabilities"]), cap_id)
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


def _registry_with_fragment_caps(*, status: str = "trusted") -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = [dict(entry) for entry in raw["capabilities"]]
    by_id = {entry["id"]: entry for entry in caps}
    existing_ids = set(by_id)
    for card_name, cap_id, deps in _WIRED_CAP_SPECS:
        if cap_id in existing_ids:
            if status != "trusted":
                by_id[cap_id]["status"] = status
            continue
        entry: dict[str, object] = {
            "id": cap_id,
            "version": 1,
            "status": status,
            "official_rules": ["603.2", "608.2", "613.1"],
            "supported_profiles": ["traditional", "commander_duel", "commander_review"],
            "dependencies": list(deps),
            "implementation_components": [
                "quorune.compiler.p2_wire_b41",
                "quorune.rules.p2_b41",
            ],
            "applicability": {
                "summary": f"Dedicated p2-b41 lowering for {card_name}.",
                "inputs": ["oracle text matching canonical p2-b41 clause"],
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
            "positive_tests": ["test_p2_wire_b41_all_cards_exact_with_caps"],
            "negative_tests": ["test_p2_wire_b41_fail_closed_without_caps_or_none"],
            "interaction_tests": [
                "test_p2_wire_b41_preserves_reyhan_exact_nodes_and_marks_wired_non_lowerable"
            ],
            "multiplayer_tests": ["test_p2_wire_b41_ruling_scrap_mastery_sequential_and_replacement"],
            "privacy_tests": ["test_p2_wire_b41_all_cards_exact_with_caps"],
            "replay_tests": ["test_p2_wire_b41_all_cards_exact_with_caps"],
            "blockers": [],
            "dependency_fail_closed_status": "passed",
            "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_b41.",
            "implementation_mutation_status": "killed",
            "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
        }
        caps.append(entry)
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


class P2WireB41CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not _PINNED_DB.is_file():
            raise unittest.SkipTest(f"Pinned catalog database unavailable: {_PINNED_DB}")
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps(status="trusted")
        cls.reg_implemented = _registry_with_fragment_caps(status="implemented")
        cls.reg_default = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_b41_auto_discovery_registers_all_seven_cards(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        discovered_faces: set[str] = set()
        for handler in handlers:
            if handler.source == "p2_wire_b41":
                discovered_faces.update(handler.face_names)
        self.assertEqual(discovered_faces, set(P2_B41_CARDS))

    def test_p2_wire_b41_all_cards_exact_with_caps(self) -> None:
        for card_name, cap_id, _deps in _WIRED_CAP_SPECS:
            rec = self.db.lookup(card_name)
            ir = compile_oracle_card(
                rec,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            )
            self.assertEqual(ir.status, "exact", card_name)
            self.assertEqual(ir.material_residuals, (), card_name)
            all_deps = {dep for face in ir.faces for node in face.nodes for dep in node.capability_dependencies}
            self.assertIn(cap_id, all_deps, card_name)

    def test_p2_wire_b41_preserves_reyhan_exact_nodes_and_marks_wired_non_lowerable(self) -> None:
        reyhan = self.db.lookup("Reyhan, Last of the Abzan")
        ir = compile_oracle_card(
            reyhan,
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        nodes = ir.faces[0].nodes
        self.assertEqual(len(nodes), 3)
        self.assertEqual(nodes[0].template_id, "fixed-self-entry-counter-v1")
        self.assertTrue(nodes[0].exact)
        self.assertTrue(nodes[0].lowerable)
        self.assertEqual(nodes[1].template_id, "p2-b41-reyhan-counter-transfer-v1")
        self.assertTrue(nodes[1].exact)
        self.assertFalse(nodes[1].lowerable)
        self.assertEqual(nodes[2].template_id, "commander-pairing-eligibility-v1")
        self.assertTrue(nodes[2].exact)
        self.assertTrue(nodes[2].lowerable)

        for card_name in P2_B41_CARDS:
            rec = self.db.lookup(card_name)
            programs = generated_programs(
                self.db,
                rec,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            )
            for prog in programs:
                self.assertEqual(prog.oracle_id, rec.oracle_id)
                self.assertNotIn("p2_b41", prog.key)

    def test_p2_wire_b41_fail_closed_without_caps_or_none(self) -> None:
        for card_name, cap_id, _deps in _WIRED_CAP_SPECS:
            rec = self.db.lookup(card_name)
            reg_missing = _registry_without_cap(cap_id)
            ir_missing = compile_oracle_card(
                rec,
                capability_registry=reg_missing,
                capability_profile="commander_review",
            )
            self.assertNotEqual(ir_missing.status, "exact", card_name)
            blockers_missing = {b for r in ir_missing.material_residuals for b in r.blockers}
            self.assertIn(f"capability:missing:{cap_id}", blockers_missing, card_name)

            ir_impl = compile_oracle_card(
                rec,
                capability_registry=self.reg_implemented,
                capability_profile="commander_review",
            )
            self.assertNotEqual(ir_impl.status, "exact", card_name)
            blockers_impl = {b for r in ir_impl.material_residuals for b in r.blockers}
            self.assertTrue(any(cap_id in b for b in blockers_impl), (card_name, blockers_impl))

            ir_none = compile_oracle_card(
                rec,
                capability_registry=None,
                capability_profile="commander_review",
            )
            self.assertNotEqual(ir_none.status, "exact", card_name)
            blockers_none = {b for r in ir_none.material_residuals for b in r.blockers}
            self.assertIn(f"capability:{cap_id}", blockers_none, card_name)


class P2WireB41RulingsTests(unittest.TestCase):
    def test_p2_wire_b41_ruling_reyhan_pre_sba_counters_and_command_zone(self) -> None:
        self.assertEqual(reyhan_entry_counters(), {PLUS_ONE_COUNTER: 3})
        self.assertTrue(has_partner_keyword(["Partner"]))
        trigger = build_reyhan_death_or_command_trigger(
            reyhan_controller="p1",
            departed_object_id="reyhan-1",
            departed_logical_object_id="log-reyhan",
            departed_controller="p1",
            departed_is_creature=True,
            from_zone="battlefield",
            to_zone="command",
            plus_one_counters_before_sba=3,
        )
        assert trigger is not None
        res = resolve_reyhan_transfer(
            trigger,
            accept=True,
            target_id="bear-1",
            target_logical_object_id="log-bear",
        )
        self.assertFalse(res.fizzled)
        self.assertEqual(res.counters_placed, 3)

        self_res = resolve_reyhan_transfer(
            trigger,
            accept=True,
            target_id="reyhan-2",
            target_logical_object_id="log-reyhan",
        )
        self.assertTrue(self_res.fizzled)
        self.assertEqual(self_res.counters_placed, 0)

    def test_p2_wire_b41_ruling_rose_room_alliance_resolution_count_and_reflexive(self) -> None:
        st = RoseRoomTurnState(turn_number=1, source_object_id="rrt-1", source_controller="p1")
        st = record_rose_room_countered_trigger(st)
        self.assertEqual(st.resolved_count, 0)

        r1 = resolve_rose_room_alliance(st, entering_object_id="c1", entering_controller="p1", entering_is_creature=True)
        self.assertEqual(r1.created_treasure_count, 1)
        r2 = resolve_rose_room_alliance(r1.state, entering_object_id="c2", entering_controller="p1", entering_is_creature=True)
        self.assertEqual(r2.created_treasure_count, 1)
        r3 = resolve_rose_room_alliance(
            r2.state, entering_object_id="c3", entering_controller="p1", entering_is_creature=True, pay_x=4
        )
        self.assertTrue(r3.offered_x_payment)
        assert r3.reflexive_trigger is not None
        dmg = resolve_rose_room_reflexive_damage(
            r3.reflexive_trigger,
            target_id="p2",
            target_legal=True,
            source_still_on_battlefield=False,
        )
        self.assertTrue(dmg.source_on_battlefield_used_lki)
        self.assertEqual(dmg.damage_dealt, 4)

    def test_p2_wire_b41_ruling_ruinous_intrusion_lki_mv_and_partial_legality(self) -> None:
        res = resolve_ruinous_intrusion(
            caster="p1",
            target_permanent_id="art-1",
            target_permanent_types="Artifact",
            target_permanent_legal=True,
            target_permanent_lki_mana_value=5,
            target_creature_id="cr-1",
            target_creature_controller="p1",
            target_creature_legal=True,
        )
        self.assertFalse(res.fizzled)
        self.assertEqual(res.exiled_mana_value_lki, 5)
        self.assertEqual(res.counters_placed, 5)

        fizzle = resolve_ruinous_intrusion(
            caster="p1",
            target_permanent_id="art-1",
            target_permanent_types="Artifact",
            target_permanent_legal=False,
            target_permanent_lki_mana_value=5,
            target_creature_id="cr-1",
            target_creature_controller="p1",
            target_creature_legal=False,
        )
        self.assertTrue(fizzle.fizzled)

    def test_p2_wire_b41_ruling_scrap_mastery_sequential_and_replacement(self) -> None:
        res = resolve_scrap_mastery(
            active_players=("p1", "p2"),
            graveyard_artifacts_by_player={"p1": ("gy-a1",), "p2": ("gy-a2",)},
            battlefield_artifacts_by_player={"p1": ("bf-a1",), "p2": ("bf-a2",)},
            sacrifice_replacement_exiled_ids=("bf-a1",),
        )
        self.assertEqual(res.returned_to_battlefield["p1"], ("gy-a1",))
        self.assertEqual(res.replacement_exiled_on_sacrifice["p1"], ("bf-a1",))
        self.assertNotIn("bf-a1", res.returned_to_battlefield["p1"])

    def test_p2_wire_b41_ruling_sephiroth_modified_layers_and_reunion(self) -> None:
        opp_aura = AttachedPermanentInfo("a1", "p2", "aura")
        opp_eq = AttachedPermanentInfo("e1", "p2", "equipment")
        self.assertFalse(is_creature_modified(controller="p1", attached_auras=(opp_aura,)))
        self.assertTrue(is_creature_modified(controller="p1", attached_equipment=(opp_eq,)))
        self.assertTrue(is_creature_modified(controller="p1", counters={CELL_COUNTER: 1}))

        self.assertEqual(
            compute_layer7_pt(
                base_power=2,
                base_toughness=2,
                set_base_pt_effects=((1, 1), (7, 5)),
                pt_modifiers=((2, 0),),
                plus_one_counters=1,
            ),
            (10, 6),
        )

        c1 = CreatureModificationState(object_id="c1", controller="p1", counters={})
        jenova = resolve_jenova_cells_attack_trigger(controller="p1", creatures=(c1,), counter_target_id="c1")
        self.assertEqual(jenova.affected_modified_creature_ids, ("c1",))

        reunion = activate_the_reunion(
            sephiroth_object_id="seph-1",
            sephiroth_zone="graveyard",
            owner="p1",
            activator="p1",
            sacrifice_creature=CreatureModificationState(
                object_id="c1", controller="p1", counters={CELL_COUNTER: 1}
            ),
            generic_mana_available=3,
        )
        self.assertTrue(reunion.activated)
        self.assertTrue(reunion.returned_tapped)

    def test_p2_wire_b41_ruling_setzer_blackjack_and_no_winner_coin_flip(self) -> None:
        etb = resolve_setzer_etb(controller="p1")
        self.assertEqual(etb.token_spec["name"], "The Blackjack")
        dmg = resolve_setzer_vehicle_combat_damage(
            setzer_controller="p1",
            damaging_controller="p1",
            damaging_types="Artifact — Vehicle",
            damage_amount=3,
            target_is_player=True,
            flip_outcome="win",
        )
        self.assertTrue(dmg.triggers_treasure_ability)
        self.assertIsNone(resolve_setzer_coin_flip_win(controller="p1", won=True, flip_has_winner=False))
        treasures = resolve_setzer_coin_flip_win(controller="p1", won=True, flip_has_winner=True)
        assert treasures is not None
        self.assertEqual(treasures.count, SETZER_TREASURE_COUNT)
        self.assertTrue(treasures.tapped)

    def test_p2_wire_b41_ruling_seven_of_nine_reflexive_up_to_one_artifact(self) -> None:
        ok, reason = can_activate_seven_of_nine(on_battlefield=True, tapped=False, summoning_sick=False)
        self.assertTrue(ok)
        self.assertIsNone(reason)

        land_loot = resolve_seven_of_nine_draw_discard(
            source_object_id="seven-1",
            source_controller="p1",
            drawn_card_id="d1",
            discarded_card_id="l1",
            discarded_card_types="Basic Land — Island",
        )
        self.assertIsNone(land_loot.reflexive_trigger)

        spell_loot = resolve_seven_of_nine_draw_discard(
            source_object_id="seven-1",
            source_controller="p1",
            drawn_card_id="d2",
            discarded_card_id="s1",
            discarded_card_types="Instant",
        )
        assert spell_loot.reflexive_trigger is not None
        self.assertTrue(spell_loot.reflexive_trigger.target_chosen_on_stack)
        none_res = resolve_seven_of_nine_reflexive_trigger(spell_loot.reflexive_trigger, target_id=None)
        self.assertFalse(none_res.fizzled)
        self.assertEqual(none_res.counters_placed, 0)
        hit_res = resolve_seven_of_nine_reflexive_trigger(spell_loot.reflexive_trigger, target_id="sol-ring")
        self.assertEqual(hit_res.counter_name, CHARGE_COUNTER)
        self.assertEqual(hit_res.counters_placed, 2)


if __name__ == "__main__":
    unittest.main()
