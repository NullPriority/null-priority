from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Inlined from declarative spec p2_wire_specs/sa_01_14.json
BORG_INCURSION_CAPABILITY = 'spell.tokens_and_artifact_creature_protection_choice'
BORG_INCURSION_CAPS = ('continuous.ability.temporary_each_color_protection', 'spell.tokens_and_artifact_creature_protection_choice', 'token.creation.fixed_definition')
CAPTAIN_KIRK_ANTHEM_CAPABILITY = 'static.anthem.spacecraft_creatures_plus_three'
CAPTAIN_KIRK_ANTHEM_CAPS = ('continuous.power_toughness.fixed_anthem', 'static.anthem.spacecraft_creatures_plus_three')
CAPTAIN_KIRK_SEARCH_CAPABILITY = 'trigger.etb_or_attack.search_basic_land_or_named_card_to_hand'
CAPTAIN_KIRK_SEARCH_CAPS = ('library.search.basic_land_after_shuffle_untap', 'trigger.etb_or_attack.search_basic_land_or_named_card_to_hand', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
CHIEF_MONTGOMERY_SCOTT_CAPABILITY = 'activation.hand_to_battlefield.creature_or_spacecraft_distinct_land_counters'
CHIEF_MONTGOMERY_SCOTT_CAPS = ('activation.condition.shared_land_name', 'activation.hand_to_battlefield.creature_or_spacecraft_distinct_land_counters', 'zone.reanimate.entry_counters')
CHRONOMANTIC_ESCAPE_CAPABILITY = 'spell.prevent_attacks_until_next_turn_and_exile_with_time_counters'
CHRONOMANTIC_ESCAPE_CAPS = ('combat.attack.chosen_set_next_turn', 'spell.prevent_attacks_until_next_turn_and_exile_with_time_counters', 'stack.exile.resolving_spell_suspend')
CMDR_TROI_CAPABILITY = 'activation.target_active_opponent_free_hand_cast_copy_or_draw'
CMDR_TROI_CAPS = ('activation.target_active_opponent_free_hand_cast_copy_or_draw', 'casting.permission.one_shot_exile_without_mana', 'stack.copy.cast_event_spell')
COLOSSAL_CLONE_MASTER_CAPABILITY = 'replacement.entry.copy_creature_nonlegendary_distinct_lands_pt'
COLOSSAL_CLONE_MASTER_CAPS = ('activation.condition.shared_land_name', 'continuous.characteristics.composition_copiable_values', 'replacement.entry.copy_creature_nonlegendary_distinct_lands_pt', 'zone.change.destination_replacement')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_02 import (
    BORG_COLORS,
    FAMILY_CARDS,
    STARSHIP_ENTERPRISE_NAME,
    can_attack_defender_with_chronomantic_escape,
    captain_kirk_spacecraft_bonus,
    compute_colossal_clone_copy,
    count_differently_named_lands,
    is_captain_kirk_searchable_card,
    resolve_borg_incursion,
    resolve_captain_kirk_search,
    resolve_chief_montgomery_scott,
    resolve_chronomantic_escape,
    resolve_cmdr_troi,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Borg Incursion",
        BORG_INCURSION_CAPABILITY,
        tuple(c for c in BORG_INCURSION_CAPS if c != BORG_INCURSION_CAPABILITY),
    ),
    (
        "Captain Kirk, Boldly Going",
        CAPTAIN_KIRK_ANTHEM_CAPABILITY,
        tuple(c for c in CAPTAIN_KIRK_ANTHEM_CAPS if c != CAPTAIN_KIRK_ANTHEM_CAPABILITY),
    ),
    (
        "Captain Kirk, Boldly Going",
        CAPTAIN_KIRK_SEARCH_CAPABILITY,
        tuple(c for c in CAPTAIN_KIRK_SEARCH_CAPS if c != CAPTAIN_KIRK_SEARCH_CAPABILITY),
    ),
    (
        "Chief Montgomery Scott",
        CHIEF_MONTGOMERY_SCOTT_CAPABILITY,
        tuple(c for c in CHIEF_MONTGOMERY_SCOTT_CAPS if c != CHIEF_MONTGOMERY_SCOTT_CAPABILITY),
    ),
    (
        "Chronomantic Escape",
        CHRONOMANTIC_ESCAPE_CAPABILITY,
        tuple(c for c in CHRONOMANTIC_ESCAPE_CAPS if c != CHRONOMANTIC_ESCAPE_CAPABILITY),
    ),
    (
        "Cmdr. Troi, Outgoing Empath",
        CMDR_TROI_CAPABILITY,
        tuple(c for c in CMDR_TROI_CAPS if c != CMDR_TROI_CAPABILITY),
    ),
    (
        "Colossal Clone Master",
        COLOSSAL_CLONE_MASTER_CAPABILITY,
        tuple(c for c in COLOSSAL_CLONE_MASTER_CAPS if c != COLOSSAL_CLONE_MASTER_CAPABILITY),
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
                "official_rules": ["608.2", "614.1"],
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune/compiler/p2_wire_specs/sa_01_14.json",
                    "quorune.rules.p2_sa_02",
                ],
                "applicability": {
                    "summary": f"Dedicated sa-02 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical sa-02 clause"],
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
                "positive_tests": ["test_p2_wire_sa_02_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_02_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_02_preserves_exact_nodes_untouched"],
                "multiplayer_tests": ["test_p2_wire_sa_02_ruling_chronomantic_escape_and_troi"],
                "privacy_tests": ["test_p2_wire_sa_02_ruling_captain_kirk_and_scott"],
                "replay_tests": ["test_p2_wire_sa_02_all_cards_exact_with_caps"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_specs/sa_01_14.json.",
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


class TestP2WireSa02(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    def test_p2_wire_sa_02_handlers_discovered(self) -> None:
        discovered = {
            name
            for handler in discover_p2_face_handlers(refresh=True)
            for name in handler.face_names
        }
        for name in FAMILY_CARDS:
            self.assertIn(name, discovered)

    def test_p2_wire_sa_02_all_cards_exact_with_caps(self) -> None:
        for name in FAMILY_CARDS:
            card = self.db.lookup(name)
            ir = compile_oracle_card(card, capability_registry=self.reg_with_caps, capability_profile="commander_review")
            self.assertEqual(ir.status, "exact", f"{name} expected exact, got {ir.status}")
            for face in ir.faces:
                self.assertTrue(face.exact, f"{name} face {face.face_name} not exact")
                self.assertEqual(face.residuals, ())
                for node in face.nodes:
                    self.assertTrue(node.exact)
                    if node.template_id and node.template_id.startswith("p2-sa-02-"):
                        self.assertFalse(node.lowerable)

    def test_p2_wire_sa_02_preserves_exact_nodes_untouched(self) -> None:
        kirk = self.db.lookup("Captain Kirk, Boldly Going")
        kirk_ir = compile_oracle_card(kirk, capability_registry=self.reg_with_caps, capability_profile="commander_review")
        self.assertEqual(kirk_ir.faces[0].nodes[0].template_id, "printed-keyword-list-v1")
        self.assertTrue(kirk_ir.faces[0].nodes[0].lowerable)

        escape = self.db.lookup("Chronomantic Escape")
        escape_ir = compile_oracle_card(escape, capability_registry=self.reg_with_caps, capability_profile="commander_review")
        self.assertEqual(escape_ir.faces[0].nodes[1].template_id, "fixed-public-cast-lifecycle-v1")
        self.assertTrue(escape_ir.faces[0].nodes[1].lowerable)

        troi = self.db.lookup("Cmdr. Troi, Outgoing Empath")
        troi_ir = compile_oracle_card(troi, capability_registry=self.reg_with_caps)
        self.assertEqual(troi_ir.faces[0].nodes[0].template_id, "printed-keyword-list-v1")
        self.assertTrue(troi_ir.faces[0].nodes[0].lowerable)

    def test_p2_wire_sa_02_fail_closed_without_caps_or_none(self) -> None:
        for card_name, cap_id, _deps in _WIRED_CAP_SPECS:
            card = self.db.lookup(card_name)
            reg_missing = _registry_without_cap(cap_id)
            ir_missing = compile_oracle_card(card, capability_registry=reg_missing, capability_profile="commander_review")
            blockers_missing = {
                b
                for f in ir_missing.faces
                for r in f.residuals
                for b in r.blockers
            }
            self.assertIn(f"capability:missing:{cap_id}", blockers_missing)

            ir_none = compile_oracle_card(card, capability_registry=None, capability_profile="commander_review")
            blockers_none = {
                b
                for f in ir_none.faces
                for r in f.residuals
                for b in r.blockers
            }
            self.assertIn(f"capability:{cap_id}", blockers_none)

    def test_p2_wire_sa_02_generated_programs(self) -> None:
        expected_counts = {
            "Borg Incursion": 0,
            "Captain Kirk, Boldly Going": 1,
            "Chief Montgomery Scott": 1,
            "Chronomantic Escape": 1,
            "Cmdr. Troi, Outgoing Empath": 2,
            "Colossal Clone Master": 0,
        }
        for name in FAMILY_CARDS:
            card = self.db.lookup(name)
            progs = generated_programs(
                self.db,
                card,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            )
            for prog in progs:
                self.assertTrue(prog.key)
                self.assertTrue(prog.oracle_id)
            self.assertEqual(len(progs), expected_counts[name], f"{name}: {progs}")

    def test_p2_wire_sa_02_ruling_borg_incursion(self) -> None:
        self.assertEqual(len(BORG_COLORS), 5)
        result = resolve_borg_incursion(
            controller="p1",
            chosen_color="Blue",
            existing_battlefield=[
                {"object_id": "a1", "controller": "p1", "types": ("artifact", "creature")},
                {"object_id": "c1", "controller": "p1", "types": ("creature",)},
                {"object_id": "a2", "controller": "p2", "types": ("artifact", "creature")},
            ],
        )
        self.assertEqual(len(result.created_tokens), 2)
        self.assertEqual(result.chosen_color, "blue")
        self.assertEqual(result.expires, "end_of_turn")
        self.assertEqual(
            result.protected_object_ids,
            ("a1", "p1:borg_token:1", "p1:borg_token:2"),
        )
        with self.assertRaises(ValueError):
            resolve_borg_incursion(controller="p1", chosen_color="colorless", existing_battlefield=())

    def test_p2_wire_sa_02_ruling_captain_kirk_and_scott(self) -> None:
        self.assertEqual(
            captain_kirk_spacecraft_bonus(
                {"controller": "p1", "types": ("artifact", "creature"), "subtypes": ("Spacecraft",)},
                controller="p1",
            ),
            (3, 3),
        )
        self.assertEqual(
            captain_kirk_spacecraft_bonus(
                {"controller": "p1", "types": ("artifact",), "subtypes": ("Spacecraft",)},
                controller="p1",
            ),
            (0, 0),
        )
        self.assertTrue(
            is_captain_kirk_searchable_card({"name": STARSHIP_ENTERPRISE_NAME, "types": ("artifact",)})
        )
        self.assertTrue(
            is_captain_kirk_searchable_card({"name": "Plains", "supertypes": ("Basic",), "types": ("land",)})
        )
        self.assertFalse(is_captain_kirk_searchable_card({"name": "Sol Ring", "types": ("artifact",)}))

        gy_only = resolve_captain_kirk_search(
            controller="p1",
            searched_library=False,
            searched_graveyard=True,
            chosen_card={"object_id": "se1", "name": STARSHIP_ENTERPRISE_NAME, "types": ("artifact",)},
            chosen_zone="graveyard",
        )
        self.assertTrue(gy_only.moved_to_hand)
        self.assertFalse(gy_only.shuffled_library)

        lib_search = resolve_captain_kirk_search(
            controller="p1",
            searched_library=True,
            searched_graveyard=False,
            chosen_card=None,
            chosen_zone=None,
        )
        self.assertTrue(lib_search.shuffled_library)

        battlefield = [
            {"controller": "p1", "types": ("land",), "name": "Island"},
            {"controller": "p1", "types": ("land",), "name": "Island"},
            {"controller": "p1", "types": ("land",), "name": "Forest"},
            {"controller": "p1", "types": ("creature",), "name": "Dryad"},
            {"controller": "p2", "types": ("land",), "name": "Swamp"},
        ]
        self.assertEqual(count_differently_named_lands(battlefield, controller="p1"), 2)

        both = resolve_chief_montgomery_scott(
            controller="p1",
            chosen_hand_card={"object_id": "sc1", "types": ("artifact", "creature"), "subtypes": ("Spacecraft",)},
            battlefield=battlefield,
        )
        self.assertEqual(both.plus_one_counters, 2)
        self.assertEqual(both.charge_counters, 2)

        non_crea = resolve_chief_montgomery_scott(
            controller="p1",
            chosen_hand_card={"object_id": "sc2", "types": ("artifact",), "subtypes": ("Spacecraft",)},
            battlefield=battlefield,
        )
        self.assertEqual(non_crea.plus_one_counters, 0)
        self.assertEqual(non_crea.charge_counters, 2)

        with self.assertRaises(ValueError):
            resolve_chief_montgomery_scott(
                controller="p1",
                chosen_hand_card={"object_id": "x1", "types": ("instant",), "subtypes": ()},
                battlefield=battlefield,
            )

    def test_p2_wire_sa_02_ruling_chronomantic_escape_and_troi(self) -> None:
        state = resolve_chronomantic_escape(controller="p1")
        self.assertEqual(state.exiled_with_time_counters, 3)
        self.assertFalse(
            can_attack_defender_with_chronomantic_escape(
                state, current_turn_owner="p2", defender_kind="player", defender_id="p1"
            )
        )
        self.assertTrue(
            can_attack_defender_with_chronomantic_escape(
                state, current_turn_owner="p2", defender_kind="planeswalker", defender_id="pw_p1"
            )
        )
        self.assertTrue(
            can_attack_defender_with_chronomantic_escape(
                state, current_turn_owner="p1", defender_kind="player", defender_id="p1"
            )
        )

        cast_res = resolve_cmdr_troi(
            controller="p1",
            target_opponent="p2",
            active_player="p2",
            chosen_spell={"object_id": "s1", "name": "Fireball", "has_x": True, "modal": True},
        )
        self.assertEqual(cast_res.effective_x, 0)
        self.assertFalse(cast_res.copy_is_cast)
        self.assertTrue(cast_res.copy_resolves_before_original)
        self.assertFalse(cast_res.copy_token_counts_as_created)
        self.assertTrue(cast_res.copy_inherits_mode)
        self.assertFalse(cast_res.alternative_costs_allowed)
        self.assertFalse(cast_res.controller_drew_card)

        declined = resolve_cmdr_troi(
            controller="p1",
            target_opponent="p2",
            active_player="p2",
            chosen_spell=None,
        )
        self.assertTrue(declined.controller_drew_card)
        with self.assertRaises(ValueError):
            resolve_cmdr_troi(controller="p1", target_opponent="p2", active_player="p3", chosen_spell=None)

    def test_p2_wire_sa_02_ruling_colossal_clone_master(self) -> None:
        battlefield = [
            {"controller": "p1", "types": ("land",), "name": "Island"},
            {"controller": "p1", "types": ("land",), "name": "Plains"},
            {"controller": "p1", "types": ("land",), "name": "Island"},
            {"controller": "p1", "types": ("land",), "name": "Command Tower"},
        ]
        target = {
            "name": "Modified Token",
            "supertypes": ("Legendary",),
            "types": ("creature",),
            "subtypes": ("Human",),
            "power": 99,
            "toughness": 99,
            "copiable_values": {
                "name": "Hydra Hero",
                "supertypes": ("Legendary",),
                "types": ("creature",),
                "subtypes": ("Hydra",),
                "mana_cost": "{X}{G}{G}",
                "power": 0,
                "toughness": 0,
            },
        }
        copied = compute_colossal_clone_copy(
            controller="p1",
            target_creature=target,
            battlefield=battlefield,
        )
        self.assertEqual(copied.name, "Hydra Hero")
        self.assertNotIn("Legendary", copied.supertypes)
        self.assertEqual(copied.power, 3)
        self.assertEqual(copied.toughness, 3)
        self.assertEqual(copied.effective_x, 0)
        self.assertTrue(copied.copied_from_copiable_values)

        unchosen = compute_colossal_clone_copy(
            controller="p1",
            target_creature=None,
            battlefield=battlefield,
        )
        self.assertEqual(unchosen.name, "Colossal Clone Master")
        self.assertEqual(unchosen.power, 0)
        self.assertEqual(unchosen.toughness, 0)
        self.assertFalse(unchosen.has_distinct_lands_cda)
