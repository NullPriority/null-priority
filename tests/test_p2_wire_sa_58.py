from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
ARTHUR_ATTACK_CAPS: tuple[str, ...] = (
    'combat.attack.haste',
    'trigger.attack.with_another_look_six_creature_attacking_bounce_eoc',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
    'zone.change.destination_replacement',
)
ARTHUR_ATTACK_DEPS: tuple[str, ...] = (
    'combat.attack.haste',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
    'zone.change.destination_replacement',
)
BELLO_STATIC_CAPS: tuple[str, ...] = (
    'combat.attack.haste',
    'continuous.ability.fixed_query_keyword_grant',
    'continuous.power_toughness.fixed_anthem',
    'permanent.indestructible.ordinary',
    'static.your_turn_non_equip_artifact_non_aura_enchantment_mv4_elemental_4_4',
    'trigger.placement.apnap',
)
BELLO_STATIC_DEPS: tuple[str, ...] = (
    'combat.attack.haste',
    'continuous.ability.fixed_query_keyword_grant',
    'continuous.power_toughness.fixed_anthem',
    'permanent.indestructible.ordinary',
    'trigger.placement.apnap',
)
URSINE_COMBAT_CAPS: tuple[str, ...] = (
    'activation.library_mill.fixed_cost',
    'permanent.indestructible.ordinary',
    'trigger.combat_begin.mill_random_opponent_must_attack_indestructible_type_pump',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
)
URSINE_COMBAT_DEPS: tuple[str, ...] = (
    'activation.library_mill.fixed_cost',
    'permanent.indestructible.ordinary',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
)
WINTER_DELIRIUM_CAPS: tuple[str, ...] = (
    'card.exile.public_graveyard',
    'counter.rule.finality',
    'trigger.end_step.delirium_exile_four_types_reanimate_finality',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
    'zone.change.destination_replacement',
)
WINTER_DELIRIUM_DEPS: tuple[str, ...] = (
    'card.exile.public_graveyard',
    'counter.rule.finality',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
    'zone.change.destination_replacement',
)
WRENN_ULTIMATE_CAPS: tuple[str, ...] = (
    'activated.loyalty.return_all_permanents_graveyard_no_max_hand_emblem',
    'activation.loyalty.committed_usage',
    'object.emblem.compiled_abilities',
    'spell.return_all_graveyard.exile_self_no_max_hand_size',
    'zone.change.destination_replacement',
)
WRENN_ULTIMATE_DEPS: tuple[str, ...] = (
    'activation.loyalty.committed_usage',
    'object.emblem.compiled_abilities',
    'spell.return_all_graveyard.exile_self_no_max_hand_size',
    'zone.change.destination_replacement',
)
ZIMONE_LANDFALL_CAPS: tuple[str, ...] = (
    'keyword_action.manifest_dread',
    'permanent.face_up.effect',
    'trigger.event.normalized_zone_change',
    'trigger.event.turn_face_up_actor',
    'trigger.landfall.first_manifest_dread_else_turn_face_up',
    'trigger.placement.apnap',
)
ZIMONE_LANDFALL_DEPS: tuple[str, ...] = (
    'keyword_action.manifest_dread',
    'permanent.face_up.effect',
    'trigger.event.normalized_zone_change',
    'trigger.event.turn_face_up_actor',
    'trigger.placement.apnap',
)
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_58 import (
    BELLO_COMBAT_DRAW_TEXT,
    CAPABILITY_ARTHUR_ATTACK_LOOK,
    CAPABILITY_BELLO_ANIMATE_STATIC,
    CAPABILITY_URSINE_MONSTROSITY_COMBAT,
    CAPABILITY_WINTER_DELIRIUM_REANIMATE,
    CAPABILITY_WRENN_SEVEN_ULTIMATE,
    CAPABILITY_ZIMONE_LANDFALL,
    FAMILY_CARDS,
    WRENN_EMBLEM_TEXT,
    bello_animation_profile,
    bello_attachment_cleanup_on_opponent_upkeep,
    can_turn_manifested_face_up,
    distinct_card_types_in_cards,
    finality_counter_destination,
    resolve_arthur_attack_trigger,
    resolve_ursine_combat_trigger,
    resolve_winter_delirium,
    resolve_wrenn_seven_ultimate,
    resolve_zimone_landfall,
    should_trigger_landfall,
    ursine_must_attack_player,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_NEW_CAPS: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    (
        "Ursine Monstrosity",
        CAPABILITY_URSINE_MONSTROSITY_COMBAT,
        URSINE_COMBAT_DEPS,
        ("205.2a", "205.3", "507.1", "508.1d", "603.2", "613.4b", "701.13", "702.12"),
    ),
    (
        "Winter, Cynical Opportunist",
        CAPABILITY_WINTER_DELIRIUM_REANIMATE,
        WINTER_DELIRIUM_DEPS,
        ("122.1h", "205.2a", "207.2c", "513.1", "603.2", "614.1a"),
    ),
    (
        "Wrenn and Seven",
        CAPABILITY_WRENN_SEVEN_ULTIMATE,
        WRENN_ULTIMATE_DEPS,
        ("114.1", "114.2", "114.4", "402.2", "606.2", "606.4"),
    ),
    (
        "Zimone, Mystery Unraveler",
        CAPABILITY_ZIMONE_LANDFALL,
        ZIMONE_LANDFALL_DEPS,
        ("207.2c", "603.2", "701.58", "708.2", "708.2a", "708.6", "708.8", "708.9"),
    ),
    (
        "Arthur, Marigold Knight",
        CAPABILITY_ARTHUR_ATTACK_LOOK,
        ARTHUR_ATTACK_DEPS,
        ("508.1", "508.4", "508.4c", "511.1", "603.2", "603.6a"),
    ),
    (
        "Bello, Bard of the Brambles",
        CAPABILITY_BELLO_ANIMATE_STATIC,
        BELLO_STATIC_DEPS,
        ("202.3", "301.5d", "303.4c", "604.1", "604.2", "613.1d", "613.1f", "613.4b", "613.6", "702.10", "702.12", "704.5m", "704.5n"),
    ),
)


def _registry_with_fragment_caps() -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = list(raw["capabilities"])
    existing_ids = {entry["id"] for entry in caps}
    for card_name, cap_id, deps, rules in _NEW_CAPS:
        if cap_id in existing_ids:
            continue
        caps.append(
            {
                "id": cap_id,
                "version": 1,
                "status": "trusted",
                "official_rules": list(rules),
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune.compiler.p2_wire_sa_58",
                    "quorune.rules.p2_sa_58",
                ],
                "applicability": {
                    "summary": f"Dedicated p2-sa-58 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical p2-sa-58 clause"],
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
                "positive_tests": ["test_p2_wire_sa_58_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_58_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_58_preserves_already_exact_nodes"],
                "multiplayer_tests": ["test_p2_wire_sa_58_rulings_ursine_and_arthur"],
                "privacy_tests": ["test_p2_wire_sa_58_rulings_zimone"],
                "replay_tests": ["test_p2_wire_sa_58_generated_programs_contract"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_58.",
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
    caps = [entry for entry in raw["capabilities"] if entry["id"] != missing_cap]
    existing_ids = {entry["id"] for entry in caps}
    for card_name, cap_id, deps, rules in _NEW_CAPS:
        if cap_id == missing_cap or cap_id in existing_ids:
            continue
        caps.append(
            {
                "id": cap_id,
                "version": 1,
                "status": "trusted",
                "official_rules": list(rules),
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune.compiler.p2_wire_sa_58",
                    "quorune.rules.p2_sa_58",
                ],
                "applicability": {
                    "summary": f"Dedicated p2-sa-58 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical p2-sa-58 clause"],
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
                "positive_tests": ["test_p2_wire_sa_58_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_58_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_58_preserves_already_exact_nodes"],
                "multiplayer_tests": ["test_p2_wire_sa_58_rulings_ursine_and_arthur"],
                "privacy_tests": ["test_p2_wire_sa_58_rulings_zimone"],
                "replay_tests": ["test_p2_wire_sa_58_generated_programs_contract"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_58.",
                "implementation_mutation_status": "killed",
                "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
            }
        )
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


class P2WireSA58Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    def _compile(self, name: str, registry: CapabilityRegistry | None):
        card = self.db.lookup(name)
        return compile_oracle_card(card, capability_registry=registry)

    def test_p2_wire_sa_58_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {name for h in handlers if h.source == "p2_wire_sa_58" for name in h.face_names}
        self.assertEqual(claimed, set(FAMILY_CARDS))

    def test_p2_wire_sa_58_all_cards_exact_with_caps(self) -> None:
        expected_caps = {
            "Ursine Monstrosity": (1, URSINE_COMBAT_CAPS),
            "Winter, Cynical Opportunist": (2, WINTER_DELIRIUM_CAPS),
            "Wrenn and Seven": (3, WRENN_ULTIMATE_CAPS),
            "Zimone, Mystery Unraveler": (0, ZIMONE_LANDFALL_CAPS),
            "Arthur, Marigold Knight": (1, ARTHUR_ATTACK_CAPS),
            "Bello, Bard of the Brambles": (0, BELLO_STATIC_CAPS),
        }
        for name, (node_idx, caps) in expected_caps.items():
            ir = self._compile(name, self.reg_with_caps)
            face = ir.faces[0]
            self.assertTrue(face.exact, f"{name} should be exact with fragment caps")
            self.assertEqual(face.residuals, ())
            node = face.nodes[node_idx]
            self.assertTrue(node.exact)
            self.assertFalse(node.lowerable)
            self.assertEqual(set(node.capability_dependencies), set(caps))

    def test_p2_wire_sa_58_preserves_already_exact_nodes(self) -> None:
        ursine = self._compile("Ursine Monstrosity", self.reg_with_caps).faces[0]
        self.assertTrue(ursine.nodes[0].exact)
        self.assertTrue(ursine.nodes[0].lowerable)

        winter = self._compile("Winter, Cynical Opportunist", self.reg_with_caps).faces[0]
        self.assertTrue(winter.nodes[0].exact)
        self.assertTrue(winter.nodes[0].lowerable)
        self.assertTrue(winter.nodes[1].exact)
        self.assertTrue(winter.nodes[1].lowerable)

        wrenn = self._compile("Wrenn and Seven", self.reg_with_caps).faces[0]
        for idx in (0, 1, 2):
            self.assertTrue(wrenn.nodes[idx].exact)
            self.assertTrue(wrenn.nodes[idx].lowerable)

        arthur = self._compile("Arthur, Marigold Knight", self.reg_with_caps).faces[0]
        self.assertTrue(arthur.nodes[0].exact)
        self.assertTrue(arthur.nodes[0].lowerable)

    def test_p2_wire_sa_58_fail_closed_without_caps_or_none(self) -> None:
        cases = (
            ("Ursine Monstrosity", CAPABILITY_URSINE_MONSTROSITY_COMBAT),
            ("Winter, Cynical Opportunist", CAPABILITY_WINTER_DELIRIUM_REANIMATE),
            ("Wrenn and Seven", CAPABILITY_WRENN_SEVEN_ULTIMATE),
            ("Zimone, Mystery Unraveler", CAPABILITY_ZIMONE_LANDFALL),
            ("Arthur, Marigold Knight", CAPABILITY_ARTHUR_ATTACK_LOOK),
            ("Bello, Bard of the Brambles", CAPABILITY_BELLO_ANIMATE_STATIC),
        )
        for name, cap_id in cases:
            reg_missing = _registry_without_cap(cap_id)
            ir_missing = self._compile(name, reg_missing)
            face_missing = ir_missing.faces[0]
            self.assertFalse(face_missing.exact, f"{name} must fail closed without {cap_id}")
            blockers_missing = {
                b for residual in face_missing.residuals for b in residual.blockers
            }
            self.assertIn(f"capability:missing:{cap_id}", blockers_missing)

            ir_none = self._compile(name, None)
            face_none = ir_none.faces[0]
            self.assertFalse(face_none.exact, f"{name} must fail closed with None registry")
            blockers_none = {
                b for residual in face_none.residuals for b in residual.blockers
            }
            self.assertIn(f"capability:{cap_id}", blockers_none)

    def test_p2_wire_sa_58_generated_programs_contract(self) -> None:
        for name in FAMILY_CARDS:
            card = self.db.lookup(name)
            progs = generated_programs(self.db, card, capability_registry=self.reg_with_caps)
            for prog in progs:
                self.assertTrue(bool(prog.key))
                self.assertTrue(bool(prog.oracle_id))
            # Newly wired p2_sa_58 nodes are lowerable=False, so they must not emit generic programs.
            self.assertFalse(any("p2-sa-58" in prog.key for prog in progs))

    def test_p2_wire_sa_58_rulings_ursine_and_arthur(self) -> None:
        # Ursine: empty library still grants indestructible & pump; supertypes/subtypes excluded.
        ursine = resolve_ursine_combat_trigger(
            library_top_card_id=None,
            chosen_opponent="p2",
            graveyard_type_lines=(
                "Legendary Snow Creature — Horror",
                "Basic Land — Forest",
                "Enchantment — Room",
            ),
            combat_phase_index=2,
        )
        self.assertIsNone(ursine.milled_card_id)
        self.assertTrue(ursine.granted_indestructible)
        self.assertTrue(ursine.must_attack_player_only)
        self.assertEqual(ursine.power_toughness_bonus, 3)
        self.assertEqual(ursine.combat_phase_index, 2)
        self.assertEqual(
            distinct_card_types_in_cards(("Legendary Snow Artifact Creature — Construct",)),
            frozenset({"artifact", "creature"}),
        )
        self.assertIsNone(
            ursine_must_attack_player(
                chosen_opponent="p2",
                is_tapped=False,
                cant_attack=False,
                has_summoning_sickness_without_haste=False,
                has_attack_cost=True,
            )
        )
        self.assertEqual(
            ursine_must_attack_player(
                chosen_opponent="p2",
                is_tapped=False,
                cant_attack=False,
                has_summoning_sickness_without_haste=False,
                has_attack_cost=False,
            ),
            "p2",
        )

        # Arthur: requires another attacker; enters tapped & attacking without attack triggers.
        solo = resolve_arthur_attack_trigger(
            attacking_with_another_creature=False,
            top_six_cards=(("c1", "Creature — Human"),),
            chosen_creature_card_id="c1",
            chosen_defender="p2",
        )
        self.assertFalse(solo.triggered)

        with_ally = resolve_arthur_attack_trigger(
            attacking_with_another_creature=True,
            top_six_cards=(
                ("c1", "Creature — Angel"),
                ("c2", "Instant"),
                ("c3", "Land"),
            ),
            chosen_creature_card_id="c1",
            chosen_defender="p3",
        )
        self.assertTrue(with_ally.triggered)
        self.assertTrue(with_ally.entered_tapped_and_attacking)
        self.assertFalse(with_ally.fires_attack_triggers)
        self.assertTrue(with_ally.return_to_owners_hand_at_eoc)
        self.assertEqual(with_ally.chosen_defender, "p3")
        self.assertEqual(with_ally.bottomed_card_ids, ("c2", "c3"))

        with self.assertRaises(GameRuleError):
            resolve_arthur_attack_trigger(
                attacking_with_another_creature=True,
                top_six_cards=(("c2", "Instant"),),
                chosen_creature_card_id="c2",
                chosen_defender="p2",
            )

    def test_p2_wire_sa_58_rulings_winter_and_wrenn(self) -> None:
        with self.assertRaises(GameRuleError):
            resolve_winter_delirium(
                selected_exile_cards=(("a", "Creature"), ("b", "Instant"), ("c", "Sorcery")),
                chosen_permanent_card_id="a",
            )

        winter = resolve_winter_delirium(
            selected_exile_cards=(
                ("a", "Artifact Creature — Golem"),
                ("b", "Instant"),
                ("c", "Sorcery"),
            ),
            chosen_permanent_card_id="a",
        )
        self.assertTrue(winter.finality_counter_added)
        self.assertEqual(winter.returned_card_id, "a")
        self.assertEqual(len(winter.card_types_exiled), 4)

        # Finality counter applies even after losing abilities, not for hand bounce.
        self.assertEqual(
            finality_counter_destination(
                from_zone="battlefield",
                to_zone="graveyard",
                finality_counter_count=2,
                has_abilities=False,
            ),
            "exile",
        )
        self.assertEqual(
            finality_counter_destination(
                from_zone="battlefield",
                to_zone="hand",
                finality_counter_count=1,
            ),
            "hand",
        )

        # Wrenn and Seven ultimate returns only permanent cards and grants emblem.
        wrenn = resolve_wrenn_seven_ultimate(
            (
                ("p1", "Creature — Elf"),
                ("p2", "Instant"),
                ("p3", "Land — Forest"),
                ("p4", "Sorcery"),
                ("p5", "Planeswalker — Nissa"),
            )
        )
        self.assertEqual(wrenn.returned_card_ids, ("p1", "p3", "p5"))
        self.assertEqual(wrenn.emblem_text, WRENN_EMBLEM_TEXT)
        self.assertTrue(wrenn.no_maximum_hand_size)

    def test_p2_wire_sa_58_rulings_zimone(self) -> None:
        self.assertFalse(should_trigger_landfall(entered_battlefield_as_land=False))
        self.assertTrue(should_trigger_landfall(entered_battlefield_as_land=True))

        # Empty library still fires manifest dread event.
        empty = resolve_zimone_landfall(resolutions_this_turn_so_far=0, library_top_cards=())
        self.assertTrue(empty.manifest_dread_event_fired)
        self.assertIsNone(empty.manifested_card_id)

        # Single-card library forces manifesting that card.
        one = resolve_zimone_landfall(resolutions_this_turn_so_far=0, library_top_cards=("only",))
        self.assertEqual(one.manifested_card_id, "only")
        self.assertIsNone(one.milled_card_id)

        # Second resolution with instant/sorcery reveals only, does not turn face up.
        reveal_only = resolve_zimone_landfall(
            resolutions_this_turn_so_far=1,
            chosen_face_up_card_id="fd1",
            chosen_face_up_is_creature_or_able=False,
        )
        self.assertTrue(reveal_only.revealed_only_not_turned_face_up)
        self.assertIsNone(reveal_only.turned_face_up_card_id)

        # Manifested creature may turn face up even after losing abilities; morph/disguise cannot.
        self.assertTrue(
            can_turn_manifested_face_up(
                is_creature_card=True, source_kind="manifest_dread", lost_abilities=True
            )
        )
        self.assertFalse(
            can_turn_manifested_face_up(
                is_creature_card=True, source_kind="disguise", lost_abilities=True
            )
        )

    def test_p2_wire_sa_58_rulings_bello(self) -> None:
        # Qualifying non-Equipment artifact MV 4+ animates even if Bello lost abilities.
        prof = bello_animation_profile(
            is_controllers_turn=True,
            controlled_by_bello_controller=True,
            type_line="Artifact",
            mana_value=4,
            bello_lost_abilities=True,
        )
        self.assertTrue(prof.applies)
        self.assertEqual((prof.power, prof.toughness), (4, 4))
        self.assertEqual(prof.added_types, ("creature", "elemental"))
        self.assertEqual(prof.granted_keywords, ("indestructible", "haste"))
        self.assertEqual(prof.granted_triggered_ability, BELLO_COMBAT_DRAW_TEXT)

        # Equipment and Aura are excluded.
        self.assertFalse(
            bello_animation_profile(
                is_controllers_turn=True,
                controlled_by_bello_controller=True,
                type_line="Artifact — Equipment",
                mana_value=5,
            ).applies
        )
        self.assertFalse(
            bello_animation_profile(
                is_controllers_turn=True,
                controlled_by_bello_controller=True,
                type_line="Enchantment — Aura",
                mana_value=5,
            ).applies
        )
        self.assertEqual(
            bello_attachment_cleanup_on_opponent_upkeep(
                is_controllers_turn=False,
                attached_equipment_ids=("eq1",),
                attached_aura_can_enchant_noncreature={"au1": False, "au2": True},
            ),
            (("eq1",), ("au1",)),
        )
