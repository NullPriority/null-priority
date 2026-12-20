from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_sa_46 to p2_wire_specs/sa_43_56.json.
import json as _sa_json
from pathlib import Path as _sa_Path

_SA_SPEC_HANDLERS = {h["handler_id"]: h for h in _sa_json.loads((_sa_Path(__file__).resolve().parent.parent / "quorune" / "compiler" / "p2_wire_specs" / "sa_43_56.json").read_text(encoding="utf-8"))["handlers"]}
ADAPTIVE_TRAINING_POST_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-46-adaptive-training-post"]["nodes"][0]["capability_deps"])
ADAPTIVE_TRAINING_POST_DEPS = ('counter.producer.fixed_effect', 'trigger.event.normalized_spell_cast', 'trigger.placement.apnap')
AFTERLIFE_FROM_THE_LOAM_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-46-afterlife-from-the-loam"]["nodes"][0]["capability_deps"])
AFTERLIFE_FROM_THE_LOAM_DEPS = ('zone.reanimate.each_graveyard_choice', 'zone.reanimate.fixed_entry_subtype', 'zone.reanimate.fixed_target_set')
BALDIN_ATTACK_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-46-baldin-century-herdmaster"]["nodes"][0]["capability_deps"])
BALDIN_ATTACK_DEPS = ('continuous.power_toughness.live_quantity', 'trigger.event.normalized_self_attack', 'trigger.placement.apnap')
BARAL_AND_KARI_ZEV_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-46-baral-and-kari-zev"]["nodes"][0]["capability_deps"])
BARAL_AND_KARI_ZEV_DEPS = ('token.creation.fixed_definition', 'trigger.event.qualified_spell_ordinal', 'trigger.placement.apnap')
BEARS_ALL_CAPS = ('continuous.characteristics.changeling', 'continuous.resolution.derived_base_power_toughness', 'counter.producer.saga_lore', 'damage.creature_power.fixed_multiple', 'damage.result.creature_mark', 'damage.result.planeswalker_loyalty', 'saga.bears_of_littjara.chapter_three_power_four_bite', 'saga.bears_of_littjara.chapter_two_base_pt_4_4', 'state_based.saga_final_chapter', 'trigger.placement.apnap')
BEARS_CH2_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-46-the-bears-of-littjara"]["nodes"][0]["capability_deps"])
BEARS_CH2_DEPS = ('continuous.characteristics.changeling', 'continuous.resolution.derived_base_power_toughness', 'counter.producer.saga_lore', 'trigger.placement.apnap')
BEARS_CH3_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-46-the-bears-of-littjara"]["nodes"][1]["capability_deps"])
BEARS_CH3_DEPS = ('counter.producer.saga_lore', 'damage.creature_power.fixed_multiple', 'damage.result.creature_mark', 'damage.result.planeswalker_loyalty', 'state_based.saga_final_chapter', 'trigger.placement.apnap')
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_46 import (
    ALREADY_EXACT_CARDS,
    BALDIN_CANONICAL_ALIAS,
    BALDIN_MAX_TARGETS,
    CAPABILITY_ADAPTIVE_TRAINING_POST,
    CAPABILITY_AFTERLIFE_FROM_THE_LOAM,
    CAPABILITY_BALDIN_ATTACK,
    CAPABILITY_BARAL_AND_KARI_ZEV,
    CAPABILITY_BEARS_CH2,
    CAPABILITY_BEARS_CH3,
    FAMILY_CARDS,
    BasePTEffect,
    baldin_effective_name,
    compute_effective_pt,
    is_shapeshifter_creature,
    resolve_adaptive_training_post_trigger,
    resolve_afterlife_from_the_loam,
    resolve_baldin_attack_trigger,
    resolve_baral_and_kari_zev_trigger,
    resolve_bears_ch2_base_pt,
    resolve_bears_ch3_bite,
    should_trigger_adaptive_training_post,
    should_trigger_baral_and_kari_zev,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_NEW_CAPS: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    (
        "The Bears of Littjara",
        CAPABILITY_BEARS_CH2,
        BEARS_CH2_DEPS,
        ("714.2b", "613.4b", "611.2b"),
    ),
    (
        "The Bears of Littjara",
        CAPABILITY_BEARS_CH3,
        BEARS_CH3_DEPS,
        ("714.3", "120.3", "115.1d"),
    ),
    (
        "Adaptive Training Post",
        CAPABILITY_ADAPTIVE_TRAINING_POST,
        ADAPTIVE_TRAINING_POST_DEPS,
        ("603.2", "603.4", "122.1"),
    ),
    (
        "Afterlife from the Loam",
        CAPABILITY_AFTERLIFE_FROM_THE_LOAM,
        AFTERLIFE_FROM_THE_LOAM_DEPS,
        ("608.2b", "613.1d", "205.3m"),
    ),
    (
        "Baldin, Century Herdmaster",
        CAPABILITY_BALDIN_ATTACK,
        BALDIN_ATTACK_DEPS,
        ("508.1", "613.4c", "107.3a"),
    ),
    (
        "Baral and Kari Zev",
        CAPABILITY_BARAL_AND_KARI_ZEV,
        BARAL_AND_KARI_ZEV_DEPS,
        ("118.9", "118.9c", "111.1", "702.10"),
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
            "quorune.compiler.p2_wire_sa_46",
            "quorune.rules.p2_sa_46",
        ],
        "applicability": {
            "summary": f"Dedicated p2-sa-46 lowering for {card_name}.",
            "inputs": ["oracle text matching canonical p2-sa-46 clause"],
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
        "positive_tests": ["test_p2_wire_sa_46_all_cards_exact_with_caps"],
        "negative_tests": ["test_p2_wire_sa_46_fail_closed_without_caps_or_none"],
        "interaction_tests": ["test_p2_wire_sa_46_preserves_already_exact_nodes"],
        "multiplayer_tests": ["test_p2_wire_sa_46_rulings_afterlife_and_baldin"],
        "privacy_tests": ["test_p2_wire_sa_46_rulings_baral_and_kari_zev"],
        "replay_tests": ["test_p2_wire_sa_46_generated_programs_contract"],
        "blockers": [],
        "dependency_fail_closed_status": "passed",
        "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_46.",
        "implementation_mutation_status": "killed",
        "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
    }


def _registry_with_fragment_caps() -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = list(raw["capabilities"])
    existing_ids = {entry["id"] for entry in caps}
    for card_name, cap_id, deps, rules in _NEW_CAPS:
        if cap_id not in existing_ids:
            caps.append(_cap_entry(card_name, cap_id, deps, rules))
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
        caps.append(_cap_entry(card_name, cap_id, deps, rules))
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


class P2WireSA46Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    def _compile(self, name: str, registry: CapabilityRegistry | None):
        card = self.db.lookup(name)
        return compile_oracle_card(
            card, capability_registry=registry, capability_profile="commander_review"
        )

    def test_p2_wire_sa_46_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {name for h in handlers if h.source.startswith("p2_wire_specs.sa_43_56:sa-46-") for name in h.face_names}
        self.assertEqual(claimed, set(FAMILY_CARDS))
        for exact_name in ALREADY_EXACT_CARDS:
            self.assertNotIn(exact_name, claimed)

    def test_p2_wire_sa_46_all_cards_exact_with_caps(self) -> None:
        tazri = self._compile("Tazri, Beacon of Unity", self.reg_with_caps)
        self.assertEqual(tazri.status, "exact")
        self.assertTrue(tazri.faces[0].exact)
        self.assertEqual(tazri.faces[0].residuals, ())

        expected_caps = {
            "The Bears of Littjara": (1, BEARS_CH2_CAPS),
            "Adaptive Training Post": (0, ADAPTIVE_TRAINING_POST_CAPS),
            "Afterlife from the Loam": (1, AFTERLIFE_FROM_THE_LOAM_CAPS),
            "Baldin, Century Herdmaster": (1, BALDIN_ATTACK_CAPS),
            "Baral and Kari Zev": (1, BARAL_AND_KARI_ZEV_CAPS),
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
        bears = self._compile("The Bears of Littjara", self.reg_with_caps).faces[0]
        self.assertEqual(set(bears.nodes[2].capability_dependencies), set(BEARS_CH3_CAPS))

    def test_p2_wire_sa_46_preserves_already_exact_nodes(self) -> None:
        preserved = {
            "The Bears of Littjara": (0, "front:n1"),
            "Adaptive Training Post": (1, "front:n2"),
            "Afterlife from the Loam": (0, "front:n1:delve"),
            "Baldin, Century Herdmaster": (0, "front:n1"),
            "Baral and Kari Zev": (0, "front:n1"),
        }
        for name, (node_idx, node_id) in preserved.items():
            face = self._compile(name, self.reg_with_caps).faces[0]
            node = face.nodes[node_idx]
            self.assertEqual(node.node_id, node_id)
            self.assertTrue(node.exact)
            self.assertTrue(node.lowerable)

    def test_p2_wire_sa_46_fail_closed_without_caps_or_none(self) -> None:
        checks = (
            ("The Bears of Littjara", CAPABILITY_BEARS_CH2, BEARS_ALL_CAPS),
            ("The Bears of Littjara", CAPABILITY_BEARS_CH3, BEARS_ALL_CAPS),
            (
                "Adaptive Training Post",
                CAPABILITY_ADAPTIVE_TRAINING_POST,
                ADAPTIVE_TRAINING_POST_CAPS,
            ),
            (
                "Afterlife from the Loam",
                CAPABILITY_AFTERLIFE_FROM_THE_LOAM,
                AFTERLIFE_FROM_THE_LOAM_CAPS,
            ),
            ("Baldin, Century Herdmaster", CAPABILITY_BALDIN_ATTACK, BALDIN_ATTACK_CAPS),
            ("Baral and Kari Zev", CAPABILITY_BARAL_AND_KARI_ZEV, BARAL_AND_KARI_ZEV_CAPS),
        )
        for name, missing_cap, all_caps in checks:
            face_missing = self._compile(name, _registry_without_cap(missing_cap)).faces[0]
            self.assertFalse(face_missing.exact)
            missing_blockers = {b for r in face_missing.residuals for b in r.blockers}
            self.assertIn(f"capability:missing:{missing_cap}", missing_blockers)

            face_none = self._compile(name, None).faces[0]
            self.assertFalse(face_none.exact)
            none_blockers = {b for r in face_none.residuals for b in r.blockers}
            for cap_id in all_caps:
                self.assertIn(f"capability:{cap_id}", none_blockers)

    def test_p2_wire_sa_46_generated_programs_contract(self) -> None:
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
        tazri_card = self.db.lookup("Tazri, Beacon of Unity")
        self.assertGreaterEqual(
            len(
                generated_programs(
                    self.db,
                    tazri_card,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
            ),
            1,
        )

    def test_p2_wire_sa_46_rulings_bears_of_littjara(self) -> None:
        # Changeling counts as Shapeshifter unless type line was overwritten in Layer 4.
        self.assertTrue(is_shapeshifter_creature("Creature — Elf", has_changeling=True))
        self.assertFalse(
            is_shapeshifter_creature(
                "Creature — Goat", has_changeling=True, type_overwritten=True
            )
        )
        ch2 = resolve_bears_ch2_base_pt(
            [
                {"ref": "c1", "controller": "p1", "type_line": "Creature — Elf", "has_changeling": True},
                {"ref": "c2", "controller": "p2", "type_line": "Creature — Shapeshifter"},
                {"ref": "c3", "controller": "p1", "type_line": "Creature — Goat", "has_changeling": True, "type_overwritten": True},
            ],
            controller="p1",
            timestamp=10,
        )
        self.assertEqual([e.target_ref for e in ch2.effects], ["c1"])
        self.assertEqual(ch2.effects[0].duration, "indefinite")
        self.assertEqual(ch2.skipped_illegal, ("c2", "c3"))

        # Layer 7b timestamp order + Layer 7c modifiers/counters apply afterwards.
        earlier = BasePTEffect("c1", "p1", 1, 1, timestamp=5)
        ch2_eff = ch2.effects[0]
        self.assertEqual(
            compute_effective_pt(
                (2, 2),
                [earlier, ch2_eff],
                modifiers_pt=(1, 0),
                plus_one_counters=2,
            ),
            (7, 6),
        )
        later = BasePTEffect("c1", "p1", 3, 5, timestamp=15)
        self.assertEqual(compute_effective_pt((2, 2), [ch2_eff, later]), (3, 5))

        # Chapter III: up to 1 target creature/planeswalker, power >= 4 deals power damage.
        ch3_none = resolve_bears_ch3_bite(None, [], controller="p1")
        self.assertFalse(ch3_none.fizzled)
        self.assertEqual(ch3_none.damage_events, ())

        ch3_hit = resolve_bears_ch3_bite(
            {"ref": "pw1", "type_line": "Legendary Planeswalker — Kaya"},
            [
                {"ref": "a", "controller": "p1", "power": 4},
                {"ref": "b", "controller": "p1", "power": 3},
                {"ref": "c", "controller": "p1", "power": 6},
                {"ref": "d", "controller": "p2", "power": 8},
            ],
            controller="p1",
        )
        self.assertFalse(ch3_hit.fizzled)
        self.assertEqual(
            [(e.source_ref, e.amount) for e in ch3_hit.damage_events],
            [("a", 4), ("c", 6)],
        )

    def test_p2_wire_sa_46_rulings_adaptive_training_post(self) -> None:
        self.assertTrue(should_trigger_adaptive_training_post(["Instant"], 0))
        self.assertTrue(should_trigger_adaptive_training_post(["Sorcery"], 2))
        self.assertFalse(should_trigger_adaptive_training_post(["Instant"], 3))
        self.assertFalse(should_trigger_adaptive_training_post(["Creature"], 0))

        res_ok = resolve_adaptive_training_post_trigger(2)
        self.assertTrue(res_ok.added_counter)
        self.assertEqual(res_ok.new_charge_counters, 3)

        # Intervening-if rechecked on resolution (CR 603.4).
        res_cap = resolve_adaptive_training_post_trigger(3)
        self.assertFalse(res_cap.added_counter)
        self.assertEqual(res_cap.new_charge_counters, 3)
        self.assertEqual(res_cap.reason, "intervening_if_failed_at_resolution")

        res_ltb = resolve_adaptive_training_post_trigger(1, source_on_battlefield=False)
        self.assertFalse(res_ltb.added_counter)
        self.assertEqual(res_ltb.reason, "source_left_battlefield")

    def test_p2_wire_sa_46_rulings_afterlife_and_baldin(self) -> None:
        afterlife = resolve_afterlife_from_the_loam(
            controller="p1",
            players=("p1", "p2", "p3"),
            chosen_targets_by_player={
                "p1": {"ref": "g1", "zone": "graveyard", "owner": "p1", "type_line": "Creature — Elf"},
                "p2": {"ref": "g2", "zone": "graveyard", "owner": "p2", "type_line": "Artifact Creature — Golem"},
                "p3": {"ref": "g3", "zone": "graveyard", "owner": "p3", "type_line": "Instant"},
            },
        )
        self.assertEqual([(e.card_ref, e.controller, e.added_subtype) for e in afterlife.reanimated], [
            ("g1", "p1", "Zombie"),
            ("g2", "p1", "Zombie"),
        ])
        self.assertEqual(afterlife.skipped_illegal, ("g3",))

        with self.assertRaises(GameRuleError):
            resolve_afterlife_from_the_loam(
                controller="p1",
                players=("p1",),
                chosen_targets_by_player={"p9": None},
            )

        self.assertEqual(baldin_effective_name("Baldin, Century Herdmaster"), BALDIN_CANONICAL_ALIAS)
        baldin_res = resolve_baldin_attack_trigger(
            [{"ref": "m1", "type_line": "Creature — Bear"}, {"ref": "m2", "type_line": "Artifact"}],
            hand_size=5,
        )
        self.assertEqual([(p.target_ref, p.power_delta, p.toughness_delta) for p in baldin_res.pumps], [
            ("m1", 0, 5),
        ])
        self.assertEqual(baldin_res.skipped_illegal, ("m2",))

        too_many = [{"ref": f"c{i}", "type_line": "Creature"} for i in range(BALDIN_MAX_TARGETS + 1)]
        with self.assertRaises(GameRuleError):
            resolve_baldin_attack_trigger(too_many, hand_size=1)

    def test_p2_wire_sa_46_rulings_baral_and_kari_zev(self) -> None:
        self.assertTrue(
            should_trigger_baral_and_kari_zev(
                ["Instant"], prior_instant_or_sorcery_casts_this_turn=0
            )
        )
        self.assertFalse(
            should_trigger_baral_and_kari_zev(
                ["Sorcery"], prior_instant_or_sorcery_casts_this_turn=1
            )
        )

        # Decline free cast -> First Mate Ragavan token with haste until EOT.
        declined = resolve_baral_and_kari_zev_trigger(
            trigger_spell_types=["Sorcery"],
            trigger_spell_mv=4,
            chosen_hand_card=None,
        )
        self.assertIsNotNone(declined.token_created)
        self.assertEqual(declined.token_created.name, "First Mate Ragavan")
        self.assertTrue(declined.token_created.legendary)
        self.assertEqual((declined.token_created.power, declined.token_created.toughness), (2, 1))
        self.assertEqual(declined.token_created.temporary_keywords, ("haste",))
        self.assertEqual(declined.token_created.temporary_keyword_duration, "end_of_turn")

        # Cast free spell from hand: lesser MV, shared type, ignores timing, X=0.
        cast_res = resolve_baral_and_kari_zev_trigger(
            trigger_spell_types=["Sorcery"],
            trigger_spell_mv=4,
            chosen_hand_card={
                "ref": "s1",
                "zone": "hand",
                "mana_value": 2,
                "type_line": "Sorcery",
                "has_x_in_mana_cost": True,
            },
            chosen_x=0,
        )
        self.assertEqual(cast_res.cast_free_spell_ref, "s1")
        self.assertTrue(cast_res.ignores_card_type_timing)
        self.assertEqual(cast_res.chosen_x, 0)
        self.assertIsNone(cast_res.token_created)

        with self.assertRaises(GameRuleError):
            resolve_baral_and_kari_zev_trigger(
                trigger_spell_types=["Sorcery"],
                trigger_spell_mv=4,
                chosen_hand_card={
                    "ref": "s1",
                    "zone": "hand",
                    "mana_value": 2,
                    "type_line": "Sorcery",
                    "has_x_in_mana_cost": True,
                },
                chosen_x=3,
            )
        with self.assertRaises(GameRuleError):
            resolve_baral_and_kari_zev_trigger(
                trigger_spell_types=["Sorcery"],
                trigger_spell_mv=4,
                chosen_hand_card={
                    "ref": "s2",
                    "zone": "hand",
                    "mana_value": 4,
                    "type_line": "Sorcery",
                },
            )
        with self.assertRaises(GameRuleError):
            resolve_baral_and_kari_zev_trigger(
                trigger_spell_types=["Sorcery"],
                trigger_spell_mv=4,
                chosen_hand_card={
                    "ref": "s3",
                    "zone": "hand",
                    "mana_value": 1,
                    "type_line": "Instant",
                },
            )
        with self.assertRaises(GameRuleError):
            resolve_baral_and_kari_zev_trigger(
                trigger_spell_types=["Sorcery"],
                trigger_spell_mv=4,
                chosen_hand_card={
                    "ref": "s4",
                    "zone": "hand",
                    "mana_value": 1,
                    "type_line": "Sorcery",
                },
                using_alternative_cost=True,
            )
