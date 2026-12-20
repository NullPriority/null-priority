from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
ANGELIC_ABERRATION_CAPS: tuple[str, ...] = (
    'combat.attack.vigilance',
    'combat.block.flying',
    'token.creation.fixed_definition',
    'trigger.etb.sacrifice_base_pt_lte_one_create_eldrazi_angel_tokens',
    'trigger.event.normalized_zone_change',
    'trigger.placement.apnap',
)
ANGELIC_ABERRATION_DEPS: tuple[str, ...] = (
    'combat.attack.vigilance',
    'combat.block.flying',
    'token.creation.fixed_definition',
    'trigger.event.normalized_zone_change',
    'trigger.placement.apnap',
)
AURORA_SHIFTER_CAPS: tuple[str, ...] = (
    'continuous.resolution.self_copy_retains_trigger',
    'cost.energy.fixed_resolution_payment',
    'counter.producer.fixed_player_effect',
    'trigger.begin_combat.pay_two_energy_reflexive_copy_retaining_energy_abilities',
    'trigger.placement.apnap',
)
AURORA_SHIFTER_DEPS: tuple[str, ...] = (
    'continuous.resolution.self_copy_retains_trigger',
    'cost.energy.fixed_resolution_payment',
    'counter.producer.fixed_player_effect',
    'trigger.placement.apnap',
)
BENTHIC_ANOMALY_CAPS: tuple[str, ...] = (
    'continuous.characteristics.devoid',
    'token.copy.optional_controlled_set',
    'trigger.cast.each_opponent_creature_total_pt_colorless_eldrazi_copy_token',
    'trigger.event.normalized_spell_cast',
    'trigger.placement.apnap',
)
BENTHIC_ANOMALY_DEPS: tuple[str, ...] = (
    'continuous.characteristics.devoid',
    'token.copy.optional_controlled_set',
    'trigger.event.normalized_spell_cast',
    'trigger.placement.apnap',
)
BISMUTH_MINDRENDER_CAPS: tuple[str, ...] = (
    'trigger.combat_damage.exile_until_nonland_free_cast_pay_life_mv',
    'trigger.event.normalized_damage',
    'trigger.placement.apnap',
    'zone.exile.combat_damage_opponent_library_cast',
)
BISMUTH_MINDRENDER_DEPS: tuple[str, ...] = (
    'trigger.event.normalized_damage',
    'trigger.placement.apnap',
    'zone.exile.combat_damage_opponent_library_cast',
)
BLASTER_HULK_ALL_CAPS: tuple[str, ...] = (
    'casting.cost.battlefield_target_generic_reduction',
    'cost.energy.fixed_resolution_payment',
    'counter.producer.fixed_player_effect',
    'damage.result.battle_defense',
    'damage.result.creature_mark',
    'damage.result.planeswalker_loyalty',
    'damage.result.player_life',
    'static.cost_reduction.generic_per_energy_paid_or_lost_this_turn',
    'trigger.attack.gain_two_energy_reflexive_pay_eight_divided_eight_damage',
    'trigger.event.normalized_self_attack',
    'trigger.placement.apnap',
)
BLASTER_HULK_ATTACK_CAPS: tuple[str, ...] = (
    'cost.energy.fixed_resolution_payment',
    'counter.producer.fixed_player_effect',
    'damage.result.battle_defense',
    'damage.result.creature_mark',
    'damage.result.planeswalker_loyalty',
    'damage.result.player_life',
    'trigger.attack.gain_two_energy_reflexive_pay_eight_divided_eight_damage',
    'trigger.event.normalized_self_attack',
    'trigger.placement.apnap',
)
BLASTER_HULK_ATTACK_DEPS: tuple[str, ...] = (
    'cost.energy.fixed_resolution_payment',
    'counter.producer.fixed_player_effect',
    'damage.result.battle_defense',
    'damage.result.creature_mark',
    'damage.result.planeswalker_loyalty',
    'damage.result.player_life',
    'trigger.event.normalized_self_attack',
    'trigger.placement.apnap',
)
BLASTER_HULK_COST_CAPS: tuple[str, ...] = (
    'casting.cost.battlefield_target_generic_reduction',
    'counter.producer.fixed_player_effect',
    'static.cost_reduction.generic_per_energy_paid_or_lost_this_turn',
)
BLASTER_HULK_COST_DEPS: tuple[str, ...] = (
    'casting.cost.battlefield_target_generic_reduction',
    'counter.producer.fixed_player_effect',
)
CORAM_ALL_CAPS: tuple[str, ...] = (
    'casting.permission.source_current_mill',
    'continuous.power_toughness.live_quantity',
    'static.permission.play_land_and_cast_spell_from_graveyards_milled_this_turn',
    'static.power_toughness.greatest_power_in_all_graveyards',
    'zone.mill.fixed',
)
CORAM_PERMISSION_CAPS: tuple[str, ...] = (
    'casting.permission.source_current_mill',
    'static.permission.play_land_and_cast_spell_from_graveyards_milled_this_turn',
    'zone.mill.fixed',
)
CORAM_PERMISSION_DEPS: tuple[str, ...] = (
    'casting.permission.source_current_mill',
    'zone.mill.fixed',
)
CORAM_PT_CAPS: tuple[str, ...] = (
    'continuous.power_toughness.live_quantity',
    'static.power_toughness.greatest_power_in_all_graveyards',
)
CORAM_PT_DEPS: tuple[str, ...] = (
    'continuous.power_toughness.live_quantity',
)
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_63 import (
    AURORA_BEGIN_COMBAT_ABILITY,
    AURORA_COMBAT_ENERGY_ABILITY,
    CAPABILITY_ANGELIC_ABERRATION_ETB,
    CAPABILITY_AURORA_SHIFTER_COPY,
    CAPABILITY_BENTHIC_ANOMALY_CAST,
    CAPABILITY_BISMUTH_MINDRENDER_HIT,
    CAPABILITY_BLASTER_HULK_ATTACK,
    CAPABILITY_BLASTER_HULK_COST,
    CAPABILITY_CORAM_PERMISSION,
    CAPABILITY_CORAM_PT,
    FAMILY_CARDS,
    AberrationCreature,
    CopiableCreature,
    CoramGraveyardCard,
    CoramPermissionState,
    LibraryCard,
    can_play_with_coram,
    compute_blaster_hulk_cast_cost,
    compute_coram_power,
    consume_coram_permission,
    is_angelic_aberration_sacrifice_eligible,
    resolve_angelic_aberration_etb,
    resolve_aurora_shifter_trigger,
    resolve_benthic_anomaly_cast_trigger,
    resolve_bismuth_mindrender_trigger,
    resolve_blaster_hulk_attack_trigger,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_NEW_CAPS: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    (
        "Angelic Aberration",
        CAPABILITY_ANGELIC_ABERRATION_ETB,
        ANGELIC_ABERRATION_DEPS,
        ("603.2", "701.21a", "111.1", "208.4", "208.4b"),
    ),
    (
        "Aurora Shifter",
        CAPABILITY_AURORA_SHIFTER_COPY,
        AURORA_SHIFTER_DEPS,
        ("507.1", "603.12", "707.2", "707.3", "122.1"),
    ),
    (
        "Benthic Anomaly",
        CAPABILITY_BENTHIC_ANOMALY_CAST,
        BENTHIC_ANOMALY_DEPS,
        ("601.2", "603.2", "707.2", "707.9a", "707.9b"),
    ),
    (
        "Bismuth Mindrender",
        CAPABILITY_BISMUTH_MINDRENDER_HIT,
        BISMUTH_MINDRENDER_DEPS,
        ("510.1", "701.13a", "118.9", "118.9c", "107.3b"),
    ),
    (
        "Blaster Hulk",
        CAPABILITY_BLASTER_HULK_COST,
        BLASTER_HULK_COST_DEPS,
        ("601.2f", "122.1"),
    ),
    (
        "Blaster Hulk",
        CAPABILITY_BLASTER_HULK_ATTACK,
        BLASTER_HULK_ATTACK_DEPS,
        ("508.1", "603.12", "120.3", "601.2d", "608.2b"),
    ),
    (
        "Coram, the Undertaker",
        CAPABILITY_CORAM_PT,
        CORAM_PT_DEPS,
        ("613.4c", "604.2", "208.2a"),
    ),
    (
        "Coram, the Undertaker",
        CAPABILITY_CORAM_PERMISSION,
        CORAM_PERMISSION_DEPS,
        ("305.1", "305.2", "601.3", "701.17a"),
    ),
)


def _cap_entry(
    card_name: str, cap_id: str, deps: tuple[str, ...], rules: tuple[str, ...]
) -> dict[str, object]:
    return {
        "id": cap_id,
        "version": 1,
        "status": "trusted",
        "official_rules": list(rules),
        "supported_profiles": ["traditional", "commander_duel", "commander_review"],
        "dependencies": list(deps),
        "implementation_components": [
            "quorune.compiler.p2_wire_sa_63",
            "quorune.rules.p2_sa_63",
        ],
        "applicability": {
            "summary": f"Dedicated p2-sa-63 lowering for {card_name}.",
            "inputs": ["oracle text matching canonical p2-sa-63 clause"],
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
        "positive_tests": ["test_p2_wire_sa_63_all_cards_exact_with_caps"],
        "negative_tests": ["test_p2_wire_sa_63_fail_closed_without_caps_or_none"],
        "interaction_tests": ["test_p2_wire_sa_63_rulings_angelic_aberration"],
        "multiplayer_tests": ["test_p2_wire_sa_63_rulings_benthic_anomaly"],
        "privacy_tests": ["test_p2_wire_sa_63_rulings_bismuth_mindrender"],
        "replay_tests": ["test_p2_wire_sa_63_rulings_coram"],
        "blockers": [],
        "dependency_fail_closed_status": "passed",
        "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_63.",
        "implementation_mutation_status": "killed",
        "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
    }


def _registry_with_sa_63(status: str = "trusted") -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = list(raw["capabilities"])
    by_id = {c["id"]: c for c in caps}
    for card_name, cap_id, deps, rules in _NEW_CAPS:
        entry = _cap_entry(card_name, cap_id, deps, rules)
        entry["status"] = status
        if cap_id in by_id:
            caps.remove(by_id[cap_id])
        caps.append(entry)
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


class P2WireSA63Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.base_registry = load_default_capability_registry()
        cls.full_registry = _registry_with_sa_63("trusted")
        cls.impl_registry = _registry_with_sa_63("implemented")

    def test_p2_wire_sa_63_handlers_discovered(self) -> None:
        handlers = [h for h in discover_p2_face_handlers() if h.source == "p2_wire_sa_63"]
        covered = set().union(*(h.face_names for h in handlers))
        self.assertEqual(covered, set(FAMILY_CARDS))
        self.assertEqual(len(handlers), 6)

    def test_p2_wire_sa_63_all_cards_exact_with_caps(self) -> None:
        expected_caps = {
            "Angelic Aberration": {"front:n3": ANGELIC_ABERRATION_CAPS},
            "Aurora Shifter": {"front:n2": AURORA_SHIFTER_CAPS},
            "Benthic Anomaly": {"front:n2": BENTHIC_ANOMALY_CAPS},
            "Bismuth Mindrender": {"front:n3": BISMUTH_MINDRENDER_CAPS},
            "Blaster Hulk": {
                "front:n1": BLASTER_HULK_COST_CAPS,
                "front:n3": BLASTER_HULK_ATTACK_CAPS,
            },
            "Coram, the Undertaker": {
                "front:n1": CORAM_PT_CAPS,
                "front:n3": CORAM_PERMISSION_CAPS,
            },
        }
        for name, node_caps in expected_caps.items():
            card = self.db.lookup(name)
            ir = compile_oracle_card(
                card,
                capability_registry=self.full_registry,
                capability_profile="commander_review",
            )
            face = ir.faces[0]
            self.assertEqual(face.residuals, (), f"{name} had residuals: {face.residuals}")
            nodes_by_id = {n.node_id: n for n in face.nodes}
            for nid, caps in node_caps.items():
                node = nodes_by_id[nid]
                self.assertTrue(node.exact, f"{name}:{nid} not exact")
                self.assertFalse(node.lowerable, f"{name}:{nid} should be lowerable=False")
                self.assertEqual(node.capability_dependencies, caps)
                self.assertEqual(node.capability_profile, "commander_review")
                self.assertIsNotNone(node.capability_fingerprint)
            self.assertIsInstance(
                generated_programs(
                    self.db,
                    card,
                    capability_registry=self.full_registry,
                    capability_profile="commander_review",
                ),
                list,
            )
        self.assertTrue(set(BLASTER_HULK_COST_CAPS).issubset(set(BLASTER_HULK_ALL_CAPS)))
        self.assertTrue(set(CORAM_PT_CAPS).issubset(set(CORAM_ALL_CAPS)))

    def test_p2_wire_sa_63_fail_closed_without_caps_or_none(self) -> None:
        raw_base = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
        sa_63_ids = {cap_id for _, cap_id, _, _ in _NEW_CAPS}
        raw_base["capabilities"] = [c for c in raw_base["capabilities"] if c["id"] not in sa_63_ids]
        missing_registry = CapabilityRegistry(raw_base, _owns_document=True)
        missing_registry.mark_evidence_verified(self.base_registry._evidence_fingerprint)
        for name, cap_id, _, _ in _NEW_CAPS:
            card = self.db.lookup(name)
            ir_missing = compile_oracle_card(
                card,
                capability_registry=missing_registry,
                capability_profile="commander_review",
            )
            blockers_missing = {b for f in ir_missing.faces for r in f.residuals for b in r.blockers}
            self.assertIn(f"capability:missing:{cap_id}", blockers_missing)

            ir_impl = compile_oracle_card(
                card,
                capability_registry=self.impl_registry,
                capability_profile="commander_review",
            )
            blockers_impl = {b for f in ir_impl.faces for r in f.residuals for b in r.blockers}
            self.assertTrue(any(cap_id in b for b in blockers_impl))

            ir_none = compile_oracle_card(
                card,
                capability_registry=None,
                capability_profile="commander_review",
            )
            blockers_none = {b for f in ir_none.faces for r in f.residuals for b in r.blockers}
            self.assertIn(f"capability:{cap_id}", blockers_none)

    def test_p2_wire_sa_63_rulings_angelic_aberration(self) -> None:
        c_ok_buffed = AberrationCreature("c1", "p1", base_power=0, base_toughness=0, bonus_power=5, bonus_toughness=5)
        c_ok_t1 = AberrationCreature("c2", "p1", base_power=4, base_toughness=1)
        c_big = AberrationCreature("c3", "p1", base_power=2, base_toughness=2)
        c_opp = AberrationCreature("c4", "p2", base_power=1, base_toughness=1)

        self.assertTrue(is_angelic_aberration_sacrifice_eligible(c_ok_buffed, controller="p1"))
        self.assertTrue(is_angelic_aberration_sacrifice_eligible(c_ok_t1, controller="p1"))
        self.assertFalse(is_angelic_aberration_sacrifice_eligible(c_big, controller="p1"))
        self.assertFalse(is_angelic_aberration_sacrifice_eligible(c_opp, controller="p1"))

        res = resolve_angelic_aberration_etb(
            controller="p1",
            creatures=(c_ok_buffed, c_ok_t1, c_big, c_opp),
            chosen_refs=("c1", "c2"),
        )
        self.assertEqual(res.sacrificed_refs, ("c1", "c2"))
        self.assertEqual(len(res.created_tokens), 2)
        tok = res.created_tokens[0]
        self.assertEqual((tok.power, tok.toughness), (4, 4))
        self.assertEqual(tok.colors, frozenset())
        self.assertEqual(tok.subtypes, frozenset({"eldrazi", "angel"}))
        self.assertEqual(tok.keywords, frozenset({"flying", "vigilance"}))

        with self.assertRaises(GameRuleError):
            resolve_angelic_aberration_etb(
                controller="p1",
                creatures=(c_big,),
                chosen_refs=("c3",),
            )

    def test_p2_wire_sa_63_rulings_aurora_shifter(self) -> None:
        inner = CopiableCreature(
            ref="hydra",
            name="Mistcutter Hydra",
            controller="p1",
            mana_cost="{X}{G}",
            supertypes=frozenset(),
            card_types=frozenset({"creature"}),
            subtypes=frozenset({"hydra"}),
            colors=frozenset({"G"}),
            power=0,
            toughness=0,
            keywords=frozenset({"haste"}),
            abilities=("This spell can't be countered.",),
        )
        clone = CopiableCreature(
            ref="clone",
            name="Clone",
            controller="p1",
            mana_cost="{3}{U}",
            supertypes=frozenset(),
            card_types=frozenset({"creature"}),
            subtypes=frozenset({"shapeshifter"}),
            colors=frozenset({"U"}),
            power=0,
            toughness=0,
            is_tapped=True,
            counters={"+1/+1": 3},
            attached_refs=("aura1",),
            copy_override=inner,
        )
        declined = resolve_aurora_shifter_trigger(
            source_ref="aurora",
            controller="p1",
            available_energy=3,
            pay_energy=False,
            target=clone,
        )
        self.assertFalse(declined.reflexive_triggered)
        self.assertEqual(declined.remaining_energy, 3)

        copied = resolve_aurora_shifter_trigger(
            source_ref="aurora",
            controller="p1",
            available_energy=3,
            pay_energy=True,
            target=clone,
        )
        self.assertTrue(copied.reflexive_triggered)
        self.assertTrue(copied.resolved)
        self.assertEqual(copied.remaining_energy, 1)
        self.assertFalse(copied.etb_triggers_fired)
        assert copied.new_copiable_values is not None
        self.assertEqual(copied.new_copiable_values["name"], "Mistcutter Hydra")
        self.assertEqual(copied.new_copiable_values["x_value"], 0)
        self.assertFalse(copied.new_copiable_values["is_tapped"])
        self.assertEqual(copied.new_copiable_values["counters"], {})
        self.assertEqual(copied.new_copiable_values["attached_refs"], ())
        self.assertIn(AURORA_BEGIN_COMBAT_ABILITY, copied.new_copiable_values["abilities"])
        self.assertIn(AURORA_COMBAT_ENERGY_ABILITY, copied.new_copiable_values["abilities"])

        fizzled = resolve_aurora_shifter_trigger(
            source_ref="aurora",
            controller="p1",
            available_energy=2,
            pay_energy=True,
            target=clone,
            target_still_legal=False,
        )
        self.assertTrue(fizzled.reflexive_triggered)
        self.assertFalse(fizzled.resolved)
        self.assertEqual(fizzled.remaining_energy, 0)

        with self.assertRaises(GameRuleError):
            resolve_aurora_shifter_trigger(
                source_ref="aurora",
                controller="p1",
                available_energy=1,
                pay_energy=True,
                target=clone,
            )

    def test_p2_wire_sa_63_rulings_benthic_anomaly(self) -> None:
        c2 = CopiableCreature(
            ref="opp2_c",
            name="Legendary Giant",
            controller="p2",
            mana_cost="{4}{G}",
            supertypes=frozenset({"legendary"}),
            card_types=frozenset({"creature", "artifact"}),
            subtypes=frozenset({"giant"}),
            colors=frozenset({"G"}),
            power=5,
            toughness=6,
            keywords=frozenset({"trample"}),
            abilities=("When this enters, draw a card.",),
        )
        c3 = CopiableCreature(
            ref="opp3_c",
            name="Bear",
            controller="p3",
            mana_cost="{1}{G}",
            supertypes=frozenset(),
            card_types=frozenset({"creature"}),
            subtypes=frozenset({"bear"}),
            colors=frozenset({"G"}),
            power=2,
            toughness=2,
        )
        res = resolve_benthic_anomaly_cast_trigger(
            controller="p1",
            opponents_in_order=("p2", "p3", "p4"),
            chosen_by_opponent={"p2": c2, "p3": c3},
            copy_base_opponent="p2",
            source_countered=True,
        )
        self.assertTrue(res.resolved_after_source_countered)
        self.assertEqual((res.total_power, res.total_toughness), (7, 8))
        assert res.created_token is not None
        self.assertEqual(res.created_token["colors"], frozenset())
        self.assertEqual(res.created_token["supertypes"], frozenset({"legendary"}))
        self.assertEqual(res.created_token["card_types"], frozenset({"creature"}))
        self.assertEqual(res.created_token["subtypes"], frozenset({"eldrazi"}))
        self.assertTrue(res.created_token["triggers_etb"])

    def test_p2_wire_sa_63_rulings_bismuth_mindrender(self) -> None:
        lib = (
            LibraryCard("l1", "Island", is_land=True, mana_value=0),
            LibraryCard("l2", "Swamp", is_land=True, mana_value=0),
            LibraryCard("s1", "Hydroid Krasis", is_land=False, mana_value=2, has_x_in_cost=True),
        )
        cast_res = resolve_bismuth_mindrender_trigger(
            library_top_first=lib,
            controller_life=20,
            choose_to_cast=True,
        )
        self.assertEqual(cast_res.exiled_refs, ("l1", "l2", "s1"))
        self.assertTrue(cast_res.cast_from_exile)
        self.assertEqual(cast_res.life_paid, 2)
        self.assertEqual(cast_res.remaining_life, 18)
        self.assertTrue(cast_res.ignored_timing_restrictions)
        self.assertTrue(cast_res.x_forced_zero)

        decline = resolve_bismuth_mindrender_trigger(
            library_top_first=lib,
            controller_life=20,
            choose_to_cast=False,
        )
        self.assertFalse(decline.cast_from_exile)
        self.assertTrue(decline.left_in_exile)

        with self.assertRaises(GameRuleError):
            resolve_bismuth_mindrender_trigger(
                library_top_first=lib,
                controller_life=20,
                choose_to_cast=True,
                using_other_alt_cost=True,
            )

    def test_p2_wire_sa_63_rulings_blaster_hulk(self) -> None:
        self.assertEqual(compute_blaster_hulk_cast_cost(energy_paid_or_lost_this_turn=0), (6, "{R}{R}"))
        self.assertEqual(compute_blaster_hulk_cast_cost(energy_paid_or_lost_this_turn=4), (2, "{R}{R}"))
        self.assertEqual(compute_blaster_hulk_cast_cost(energy_paid_or_lost_this_turn=12), (0, "{R}{R}"))

        partial = resolve_blaster_hulk_attack_trigger(
            starting_energy=6,
            pay_eight=True,
            damage_division={"t1": 5, "t2": 3},
            illegal_targets=("t2",),
        )
        self.assertEqual(partial.energy_after_gain, 8)
        self.assertEqual(partial.remaining_energy, 0)
        self.assertTrue(partial.resolved)
        self.assertEqual(partial.damage_dealt, {"t1": 5})
        self.assertEqual(partial.lost_damage, 3)

        all_illegal = resolve_blaster_hulk_attack_trigger(
            starting_energy=8,
            pay_eight=True,
            damage_division={"t1": 8},
            illegal_targets=("t1",),
        )
        self.assertFalse(all_illegal.resolved)
        self.assertEqual(all_illegal.damage_dealt, {})
        self.assertEqual(all_illegal.lost_damage, 8)

        with self.assertRaises(GameRuleError):
            resolve_blaster_hulk_attack_trigger(
                starting_energy=8,
                pay_eight=True,
                damage_division={"t1": 7},
            )

    def test_p2_wire_sa_63_rulings_coram(self) -> None:
        self.assertEqual(compute_coram_power(zone="graveyard", graveyard_creature_powers=(9,)), 0)
        self.assertEqual(compute_coram_power(zone="hand", graveyard_creature_powers=(9,)), 0)
        self.assertEqual(compute_coram_power(zone="battlefield", graveyard_creature_powers=()), 0)
        self.assertEqual(compute_coram_power(zone="battlefield", graveyard_creature_powers=(-2, 7, 3)), 7)

        land_milled = CoramGraveyardCard("g1", frozenset({"land"}), put_from_library_this_turn=True)
        land_discard = CoramGraveyardCard("g2", frozenset({"land"}), put_from_library_this_turn=False)
        spell_milled = CoramGraveyardCard("g3", frozenset({"creature"}), put_from_library_this_turn=True)

        st = CoramPermissionState(coram_instance_id="coram_1")
        self.assertTrue(can_play_with_coram(card=land_milled, is_your_turn=True, state=st, action="play_land"))
        self.assertFalse(can_play_with_coram(card=land_milled, is_your_turn=False, state=st, action="play_land"))
        self.assertFalse(can_play_with_coram(card=land_discard, is_your_turn=True, state=st, action="play_land"))

        st2 = consume_coram_permission(st, action="play_land")
        self.assertFalse(can_play_with_coram(card=land_milled, is_your_turn=True, state=st2, action="play_land"))
        self.assertTrue(can_play_with_coram(card=spell_milled, is_your_turn=True, state=st2, action="cast_spell"))

        st3 = consume_coram_permission(st2, action="cast_spell")
        self.assertFalse(can_play_with_coram(card=spell_milled, is_your_turn=True, state=st3, action="cast_spell"))

        # New Coram instance grants a fresh land + spell permission
        fresh = CoramPermissionState(coram_instance_id="coram_2")
        self.assertTrue(can_play_with_coram(card=land_milled, is_your_turn=True, state=fresh, action="play_land"))
        self.assertTrue(can_play_with_coram(card=spell_milled, is_your_turn=True, state=fresh, action="cast_spell"))


if __name__ == "__main__":
    unittest.main()
