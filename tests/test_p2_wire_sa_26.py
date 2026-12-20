from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
NAMOR_ATTACK_CAPABILITY = 'trigger.attack_player_more_life.other_attackers_same_player_plus2_0'
NAMOR_ATTACK_CAPS: tuple[str, ...] = ('trigger.attack_player_more_life.other_attackers_same_player_plus2_0', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
NEGATIVE_ZONE_EXILE_CAPABILITY = 'activated.exile_opponent_graveyard_creature_draw'
NEGATIVE_ZONE_EXILE_CAPS: tuple[str, ...] = ('activated.exile_opponent_graveyard_creature_draw', 'state_query.public_zone.condition', 'zone.change.destination_replacement')
NEGATIVE_ZONE_UPKEEP_CAPABILITY = 'trigger.upkeep.four_exiled_creatures_coin_flip_sac_return_random'
NEGATIVE_ZONE_UPKEEP_CAPS: tuple[str, ...] = ('state_query.public_zone.condition', 'trigger.event.normalized_public_action', 'trigger.placement.apnap', 'trigger.upkeep.four_exiled_creatures_coin_flip_sac_return_random')
NOVA_FLAME_CAPABILITY = 'spell.put_x_plus1_counters_then_bite_each_other_creature'
NOVA_FLAME_CAPS: tuple[str, ...] = ('counter.placement.mixed_controlled_recipients_plus_one', 'spell.put_x_plus1_counters_then_bite_each_other_creature')
OKOYE_COMBAT_CAPABILITY = 'trigger.begin_combat.counter_delayed_attack_monarch_double_strike_trample'
OKOYE_COMBAT_CAPS: tuple[str, ...] = ('combat.damage.assignment.trample', 'trigger.begin_combat.counter_delayed_attack_monarch_double_strike_trample', 'trigger.event.normalized_monarch_change', 'trigger.placement.apnap')
PANTHER_HABIT_CAPABILITY = 'static.equipped_creature_prevent_damage_plus1_counters'
PANTHER_HABIT_CAPS: tuple[str, ...] = ('damage.prevention.attached_recipient', 'damage.prevention.order', 'static.equipped_creature_prevent_damage_plus1_counters')
POWER_PACK_CAPABILITY = 'trigger.combat_damage_player.exile_random_gy_spell_cast_next_upkeep_free'
POWER_PACK_CAPS: tuple[str, ...] = ('casting.resolution.random_own_graveyard_exile', 'trigger.combat_damage_player.exile_random_gy_spell_cast_next_upkeep_free', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_26 import (
    ALREADY_EXACT_CARDS,
    FAMILY_CARDS,
    build_okoye_combat_trigger,
    resolve_namor_attack_trigger,
    resolve_negative_zone_exile_ability,
    resolve_negative_zone_upkeep_trigger,
    resolve_nova_flame,
    resolve_okoye_delayed_attack_trigger,
    resolve_panther_habit_damage_prevention,
    resolve_power_pack_combat_damage_trigger,
    resolve_power_pack_spell_destination,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)
_FRAGMENT_PATH = (Path(__file__).resolve().parent / "fixtures" / "cap-fragments" / "P2_wire_sa_26_capabilities.json")

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Namor, Atlantean King",
        NAMOR_ATTACK_CAPABILITY,
        tuple(c for c in NAMOR_ATTACK_CAPS if c != NAMOR_ATTACK_CAPABILITY),
    ),
    (
        "Negative Zone Portal",
        NEGATIVE_ZONE_EXILE_CAPABILITY,
        tuple(c for c in NEGATIVE_ZONE_EXILE_CAPS if c != NEGATIVE_ZONE_EXILE_CAPABILITY),
    ),
    (
        "Negative Zone Portal",
        NEGATIVE_ZONE_UPKEEP_CAPABILITY,
        tuple(c for c in NEGATIVE_ZONE_UPKEEP_CAPS if c != NEGATIVE_ZONE_UPKEEP_CAPABILITY),
    ),
    (
        "Nova Flame",
        NOVA_FLAME_CAPABILITY,
        tuple(c for c in NOVA_FLAME_CAPS if c != NOVA_FLAME_CAPABILITY),
    ),
    (
        "Okoye, Mighty and Adored",
        OKOYE_COMBAT_CAPABILITY,
        tuple(c for c in OKOYE_COMBAT_CAPS if c != OKOYE_COMBAT_CAPABILITY),
    ),
    (
        "Panther Habit",
        PANTHER_HABIT_CAPABILITY,
        tuple(c for c in PANTHER_HABIT_CAPS if c != PANTHER_HABIT_CAPABILITY),
    ),
    (
        "Power Pack",
        POWER_PACK_CAPABILITY,
        tuple(c for c in POWER_PACK_CAPS if c != POWER_PACK_CAPABILITY),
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
                "official_rules": ["603.2", "608.2c", "613.1f"],
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune.compiler.p2_wire_sa_26",
                    "quorune.rules.p2_sa_26",
                ],
                "applicability": {
                    "summary": f"Dedicated sa-26 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical sa-26 clause"],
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
                "positive_tests": ["test_p2_wire_sa_26_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_26_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_26_preserves_exact_nodes"],
                "multiplayer_tests": ["test_p2_wire_sa_26_ruling_namor_and_okoye"],
                "privacy_tests": ["test_p2_wire_sa_26_ruling_negative_zone_and_power_pack"],
                "replay_tests": ["test_p2_wire_sa_26_all_cards_exact_with_caps"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_26.",
                "implementation_mutation_status": "killed",
                "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
            }
        )
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


def _registry_without_cap(missing_cap: str) -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = list(raw["capabilities"])
    existing_ids = {entry["id"] for entry in caps}
    for card_name, cap_id, deps in _WIRED_CAP_SPECS:
        if cap_id == missing_cap or cap_id in existing_ids:
            continue
        caps.append(
            {
                "id": cap_id,
                "version": 1,
                "status": "trusted",
                "official_rules": ["603.2", "608.2c", "613.1f"],
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune.compiler.p2_wire_sa_26",
                    "quorune.rules.p2_sa_26",
                ],
                "applicability": {
                    "summary": f"Dedicated sa-26 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical sa-26 clause"],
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
                "positive_tests": ["test_p2_wire_sa_26_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_26_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_26_preserves_exact_nodes"],
                "multiplayer_tests": ["test_p2_wire_sa_26_ruling_namor_and_okoye"],
                "privacy_tests": ["test_p2_wire_sa_26_ruling_negative_zone_and_power_pack"],
                "replay_tests": ["test_p2_wire_sa_26_all_cards_exact_with_caps"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_26.",
                "implementation_mutation_status": "killed",
                "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
            }
        )
    removed = {missing_cap}
    changed = True
    while changed:
        changed = False
        for entry in caps:
            if entry["id"] not in removed and removed.intersection(entry.get("dependencies", ())):
                removed.add(entry["id"])
                changed = True
    raw["capabilities"] = [entry for entry in caps if entry["id"] not in removed]
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


def _blockers_on(ir) -> set[str]:
    return {b for face in ir.faces for res in face.residuals for b in res.blockers}


class P2WireSa26Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()
        cls.default_reg = load_default_capability_registry()

    def test_p2_wire_sa_26_handlers_discovered(self) -> None:
        handlers = [h for h in discover_p2_face_handlers(refresh=True) if h.source == "p2_wire_sa_26"]
        covered = set().union(*(h.face_names for h in handlers))
        self.assertEqual(covered, set(FAMILY_CARDS))
        self.assertEqual(ALREADY_EXACT_CARDS, ())

    def test_p2_wire_sa_26_all_cards_exact_with_caps(self) -> None:
        for name in FAMILY_CARDS:
            card = self.db.lookup(name)
            ir = compile_oracle_card(card, capability_registry=self.reg_with_caps)
            self.assertEqual(ir.status, "exact", f"{name} expected exact, got {ir.status}")
            self.assertTrue(all(f.exact for f in ir.faces), name)
            self.assertTrue(all(not f.residuals for f in ir.faces), name)
            # Generated programs compile cleanly for lowerable nodes only.
            programs = generated_programs(
                self.db,
                card,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            )
            self.assertIsInstance(programs, list)
            for prog in programs:
                self.assertTrue(prog.key)
                self.assertTrue(prog.oracle_id)
            for node in (n for f in ir.faces for n in f.nodes if n.effects and n.effects[0].get("p2_sa_26_version")):
                self.assertFalse(node.lowerable)
                self.assertTrue(node.exact)

    def test_p2_wire_sa_26_preserves_exact_nodes(self) -> None:
        namor = compile_oracle_card(self.db.lookup("Namor, Atlantean King"), capability_registry=self.reg_with_caps)
        n1, n2, n3 = namor.faces[0].nodes
        self.assertTrue(n1.lowerable and n1.template_id == "printed-keyword-list-v1")
        self.assertTrue(n2.lowerable and n2.template_id == "fixed-typed-effect-controller-spell-cast-trigger-v1")
        self.assertFalse(n3.lowerable)

        okoye = compile_oracle_card(self.db.lookup("Okoye, Mighty and Adored"), capability_registry=self.reg_with_caps)
        self.assertTrue(okoye.faces[0].nodes[0].lowerable)
        self.assertEqual(okoye.faces[0].nodes[0].template_id, "become-monarch-controller-v1")
        self.assertFalse(okoye.faces[0].nodes[1].lowerable)

        habit = compile_oracle_card(self.db.lookup("Panther Habit"), capability_registry=self.reg_with_caps)
        self.assertFalse(habit.faces[0].nodes[0].lowerable)
        self.assertTrue(habit.faces[0].nodes[1].lowerable)
        self.assertEqual(habit.faces[0].nodes[1].template_id, "printed-keyword-list-v1")

        pack = compile_oracle_card(self.db.lookup("Power Pack"), capability_registry=self.reg_with_caps)
        self.assertTrue(pack.faces[0].nodes[0].lowerable)
        self.assertEqual(pack.faces[0].nodes[0].template_id, "printed-keyword-list-v1")
        self.assertFalse(pack.faces[0].nodes[1].lowerable)

    def test_p2_wire_sa_26_fail_closed_without_caps_or_none(self) -> None:
        for card_name, cap_id, _deps in _WIRED_CAP_SPECS:
            card = self.db.lookup(card_name)
            reg_missing = _registry_without_cap(cap_id)
            ir_missing = compile_oracle_card(card, capability_registry=reg_missing)
            self.assertNotEqual(ir_missing.status, "exact", f"{card_name} should fail without {cap_id}")
            self.assertIn(f"capability:missing:{cap_id}", _blockers_on(ir_missing))

            ir_none = compile_oracle_card(card, capability_registry=None)
            self.assertNotEqual(ir_none.status, "exact", f"{card_name} should fail with None registry")
            self.assertIn(f"capability:{cap_id}", _blockers_on(ir_none))

    def test_p2_wire_sa_26_ruling_namor_and_okoye(self) -> None:
        # Namor: only buffs OTHER creatures attacking the SAME higher-life player.
        res = resolve_namor_attack_trigger(
            namor_id="namor",
            controller="p1",
            defending_player="p2",
            life_totals={"p1": 30, "p2": 40, "p3": 25},
            attackers=[
                {"object_id": "namor", "controller": "p1", "defending_player": "p2"},
                {"object_id": "merfolk1", "controller": "p1", "defending_player": "p2"},
                {"object_id": "merfolk2", "controller": "p1", "defending_player": "p3"},
            ],
        )
        self.assertTrue(res.triggered)
        self.assertEqual(res.buffed_creature_ids, ("merfolk1",))
        self.assertEqual((res.power_delta, res.toughness_delta), (2, 0))

        # Tied life does not trigger.
        tied = resolve_namor_attack_trigger(
            namor_id="namor",
            controller="p1",
            defending_player="p2",
            life_totals={"p1": 40, "p2": 40},
            attackers=[{"object_id": "merfolk1", "controller": "p1", "defending_player": "p2"}],
        )
        self.assertFalse(tied.triggered)

        # Okoye: delayed trigger only fires for the chosen creature attacking the monarch this turn.
        spec = build_okoye_combat_trigger(target_creature_id="warrior1")
        self.assertEqual(spec.counters_added, 1)
        self.assertEqual(
            resolve_okoye_delayed_attack_trigger(
                spec=spec,
                attacking_creature_id="warrior1",
                defending_player="p2",
                current_monarch="p2",
            ),
            ("double strike", "trample"),
        )
        self.assertEqual(
            resolve_okoye_delayed_attack_trigger(
                spec=spec,
                attacking_creature_id="warrior1",
                defending_player="p3",
                current_monarch="p2",
            ),
            (),
        )
        self.assertEqual(
            resolve_okoye_delayed_attack_trigger(
                spec=spec,
                attacking_creature_id="warrior1",
                defending_player="p2",
                current_monarch="p2",
                is_same_turn=False,
            ),
            (),
        )

    def test_p2_wire_sa_26_ruling_negative_zone_and_power_pack(self) -> None:
        # Negative Zone Portal: draws only on creature card.
        exile_creature = resolve_negative_zone_exile_ability(
            source_id="nzp",
            controller="p1",
            target_card={"object_id": "c1", "owner": "p2", "zone": "graveyard", "type_line": "Creature — Bear"},
        )
        self.assertTrue(exile_creature.drew_card)
        exile_land = resolve_negative_zone_exile_ability(
            source_id="nzp",
            controller="p1",
            target_card={"object_id": "l1", "owner": "p2", "zone": "graveyard", "type_line": "Land"},
        )
        self.assertFalse(exile_land.drew_card)

        # Upkeep: 3 creatures + 1 land does NOT trigger.
        mixed_three = [
            {"object_id": "c1", "owner": "p2", "type_line": "Creature"},
            {"object_id": "c2", "owner": "p2", "type_line": "Creature"},
            {"object_id": "c3", "owner": "p2", "type_line": "Creature"},
            {"object_id": "l1", "owner": "p2", "type_line": "Land"},
        ]
        self.assertFalse(
            resolve_negative_zone_upkeep_trigger(exiled_cards=mixed_three, coin_flip_won=False).triggered
        )
        # 4 creatures + 1 land triggers and can return ANY exiled card (including the land).
        mixed_four = [*mixed_three, {"object_id": "c4", "owner": "p3", "type_line": "Creature"}]
        lost = resolve_negative_zone_upkeep_trigger(
            exiled_cards=mixed_four, coin_flip_won=False, random_index=3
        )
        self.assertTrue(lost.triggered and lost.sacrificed_source)
        self.assertEqual(lost.returned_card_id, "l1")
        self.assertEqual(lost.returned_to_owner, "p2")
        won = resolve_negative_zone_upkeep_trigger(exiled_cards=mixed_four, coin_flip_won=True)
        self.assertTrue(won.triggered and not won.sacrificed_source)

        # Power Pack: exiles random instant/sorcery from controller's graveyard and redirects graveyard->exile.
        pp = resolve_power_pack_combat_damage_trigger(
            controller="p1",
            graveyard_cards=[
                {"object_id": "c1", "owner": "p1", "zone": "graveyard", "type_line": "Creature"},
                {"object_id": "s1", "owner": "p1", "zone": "graveyard", "type_line": "Sorcery"},
                {"object_id": "i1", "owner": "p2", "zone": "graveyard", "type_line": "Instant"},
            ],
            random_index=0,
        )
        self.assertEqual(pp.exiled_card_id, "s1")
        self.assertEqual(pp.cast_window, "next_upkeep")
        self.assertTrue(pp.exile_if_graveyard)
        self.assertEqual(resolve_power_pack_spell_destination(cast_via_power_pack=True, intended_zone="graveyard"), "exile")
        self.assertEqual(resolve_power_pack_spell_destination(cast_via_power_pack=False, intended_zone="graveyard"), "graveyard")

    def test_p2_wire_sa_26_ruling_nova_flame_and_panther_habit(self) -> None:
        # Nova Flame: adds X counters BEFORE reading power; damages each OTHER creature.
        nf = resolve_nova_flame(
            controller="p1",
            target_creature={"object_id": "hero", "controller": "p1", "power": 2},
            x_value=3,
            battlefield_creatures=[
                {"object_id": "hero"},
                {"object_id": "foe1"},
                {"object_id": "ally1"},
            ],
        )
        self.assertEqual(nf.counters_added, 3)
        self.assertEqual(nf.damage_amount, 5)
        self.assertEqual(nf.damaged_creature_ids, ("foe1", "ally1"))

        # Panther Habit: prevents damage to equipped creature and adds equal +1/+1 counters.
        ph = resolve_panther_habit_damage_prevention(
            damage_amount=4,
            equipped_creature_id="bp",
            target_creature_id="bp",
        )
        self.assertEqual((ph.prevented_damage, ph.remaining_damage, ph.counters_added), (4, 0, 4))
        ph_other = resolve_panther_habit_damage_prevention(
            damage_amount=4,
            equipped_creature_id="bp",
            target_creature_id="other",
        )
        self.assertEqual((ph_other.prevented_damage, ph_other.remaining_damage, ph_other.counters_added), (0, 4, 0))

    def test_p2_wire_sa_26_fragment_schema(self) -> None:
        self.assertTrue(_FRAGMENT_PATH.exists())
        fragment = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(fragment["status"], "ready-to-wire")
        self.assertEqual(len(fragment["capabilities"]), len(_WIRED_CAP_SPECS))
        for cap in fragment["capabilities"]:
            self.assertEqual(cap["status"], "ready-to-wire")
            self.assertEqual(cap["blockers"], [])
            self.assertTrue(all(t.startswith("tests.test_p2_wire_sa_26.P2WireSa26Tests.test_p2_wire_sa_26_") for t in cap["tests"]))


if __name__ == "__main__":
    unittest.main()
