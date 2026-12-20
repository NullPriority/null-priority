from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from quorune.compiler.p2_wire_sa_24 import (
    KIMOYO_BEADS_CAPABILITY,
    KIMOYO_BEADS_CAPS,
)
KLAW_COMBAT_EXILE_PLAY_CAPABILITY = 'trigger.combat_damage.exile_opponent_top_facedown_play_any_mana'
KLAW_COMBAT_EXILE_PLAY_CAPS: tuple[str, ...] = ('trigger.combat_damage.exile_opponent_top_facedown_play_any_mana', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
KLAW_PLAY_FROM_EXILE_CAPABILITY = 'trigger.play_from_exile.self_indestructible_eot'
KLAW_PLAY_FROM_EXILE_CAPS: tuple[str, ...] = ('trigger.event.normalized_public_action', 'trigger.placement.apnap', 'trigger.play_from_exile.self_indestructible_eot')
LADY_LOKI_CAPABILITY = 'trigger.spell_cast.first_instant_sorcery_villain_exile_cascade_diff_damage'
LADY_LOKI_CAPS: tuple[str, ...] = ('damage.amount.positive', 'trigger.event.normalized_public_action', 'trigger.placement.apnap', 'trigger.spell_cast.first_instant_sorcery_villain_exile_cascade_diff_damage')
LIVING_LASER_CAPABILITY = 'trigger.attack.token_copy_self_nonlegendary_per_discard_exile_end_step'
LIVING_LASER_CAPS: tuple[str, ...] = ('token.copy.optional_controlled_set', 'trigger.attack.token_copy_self_nonlegendary_per_discard_exile_end_step', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
LOKI_DECEIVER_CAPABILITY = 'trigger.attack.token_copy_other_villain_nonlegendary_illusion_sacrifice_end_step'
LOKI_DECEIVER_CAPS: tuple[str, ...] = ('token.copy.optional_controlled_set', 'trigger.attack.token_copy_other_villain_nonlegendary_illusion_sacrifice_end_step', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
LOVE_ON_BATTLEFIELD_CAPABILITY = 'trigger.attack.exactly_two_first_strike_draw_delayed_combat_counter'
LOVE_ON_BATTLEFIELD_CAPS: tuple[str, ...] = ('counter.producer.fixed_effect', 'trigger.attack.exactly_two_first_strike_draw_delayed_combat_counter', 'trigger.event.normalized_public_action', 'trigger.placement.apnap', 'zone.draw.library_to_hand')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_24 import (
    FAMILY_CARDS,
    RESIDUAL_CARDS,
    resolve_kimoyo_beads_end_step,
    resolve_klaw_combat_damage_exile,
    resolve_klaw_play_from_exile,
    resolve_lady_loki_first_spell_trigger,
    resolve_living_laser_attack,
    resolve_loki_attack,
    resolve_love_on_the_battlefield_attack,
    resolve_love_on_the_battlefield_combat_damage,
    state_replay_hash,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    (
        "Kimoyo Beads",
        KIMOYO_BEADS_CAPABILITY,
        tuple(c for c in KIMOYO_BEADS_CAPS if c != KIMOYO_BEADS_CAPABILITY),
        ("111.1", "119.3", "121.1", "400.7", "403.3", "603.2", "608.2", "700.2", "700.2d"),
    ),
    (
        "Klaw, Master of Sound",
        KLAW_PLAY_FROM_EXILE_CAPABILITY,
        tuple(c for c in KLAW_PLAY_FROM_EXILE_CAPS if c != KLAW_PLAY_FROM_EXILE_CAPABILITY),
        ("406.2", "601.2", "603.2", "702.12"),
    ),
    (
        "Klaw, Master of Sound",
        KLAW_COMBAT_EXILE_PLAY_CAPABILITY,
        tuple(c for c in KLAW_COMBAT_EXILE_PLAY_CAPS if c != KLAW_COMBAT_EXILE_PLAY_CAPABILITY),
        ("401.3", "406.3", "601.2", "603.2", "609.4", "609.7a", "708.2"),
    ),
    (
        "Lady Loki, Agent of Chaos",
        LADY_LOKI_CAPABILITY,
        tuple(c for c in LADY_LOKI_CAPS if c != LADY_LOKI_CAPABILITY),
        ("118.9", "120.1", "202.3", "406.2", "601.2b", "603.2", "603.4"),
    ),
    (
        "Living Laser",
        LIVING_LASER_CAPABILITY,
        tuple(c for c in LIVING_LASER_CAPS if c != LIVING_LASER_CAPABILITY),
        ("205.4a", "400.7", "508.4", "603.2", "603.7", "704.5j", "707.2", "707.9b"),
    ),
    (
        "Loki, the Deceiver",
        LOKI_DECEIVER_CAPABILITY,
        tuple(c for c in LOKI_DECEIVER_CAPS if c != LOKI_DECEIVER_CAPABILITY),
        ("205.4a", "508.4", "603.2", "603.7", "701.17", "707.2", "707.9b", "707.9d"),
    ),
    (
        "Love on the Battlefield",
        LOVE_ON_BATTLEFIELD_CAPABILITY,
        tuple(c for c in LOVE_ON_BATTLEFIELD_CAPS if c != LOVE_ON_BATTLEFIELD_CAPABILITY),
        ("121.1", "122.1a", "508.1", "510.1", "603.2", "603.7", "702.7"),
    ),
)


def _registry_with_fragment_caps() -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = list(raw["capabilities"])
    existing_ids = {entry["id"] for entry in caps}
    for card_name, cap_id, deps, official_rules in _WIRED_CAP_SPECS:
        if cap_id in existing_ids:
            continue
        caps.append(
            {
                "id": cap_id,
                "version": 1,
                "status": "trusted",
                "official_rules": list(official_rules),
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune.compiler.p2_wire_sa_24",
                    "quorune.rules.p2_sa_24",
                ],
                "applicability": {
                    "summary": f"Dedicated sa-24 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical sa-24 clause"],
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
                "positive_tests": ["test_p2_wire_sa_24_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_24_fail_closed_missing_cap_and_none_registry"],
                "interaction_tests": ["test_p2_wire_sa_24_preserves_already_exact_nodes"],
                "multiplayer_tests": ["test_p2_wire_sa_24_lady_loki_first_spell_diff_damage"],
                "privacy_tests": ["test_p2_wire_sa_24_klaw_exile_play_and_facedown_privacy"],
                "replay_tests": ["test_p2_wire_sa_24_kimoyo_beads_modal_and_blink_reset"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_24.",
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


class P2WireSa24CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_sa_24_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source == "p2_wire_sa_24"
            for name in handler.face_names
        }
        self.assertEqual(claimed, set(RESIDUAL_CARDS))

    def test_p2_wire_sa_24_all_cards_exact_with_caps(self) -> None:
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

    def test_p2_wire_sa_24_fail_closed_missing_cap_and_none_registry(self) -> None:
        for card_name, cap_id, _deps, _rules in _WIRED_CAP_SPECS:
            with self.subTest(card=card_name, cap=cap_id):
                record = self.db.lookup(card_name)
                reg_missing = _registry_without_cap(cap_id)
                ir_missing = compile_oracle_card(
                    record,
                    capability_registry=reg_missing,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_missing.status, "exact")
                blockers_missing = {
                    b for r in ir_missing.material_residuals for b in r.blockers
                }
                self.assertIn(f"capability:missing:{cap_id}", blockers_missing)

                ir_none = compile_oracle_card(
                    record,
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_none.status, "exact")
                blockers_none = {
                    b for r in ir_none.material_residuals for b in r.blockers
                }
                self.assertIn(f"capability:{cap_id}", blockers_none)

    def test_p2_wire_sa_24_preserves_already_exact_nodes(self) -> None:
        klaw = self.db.lookup("Klaw, Master of Sound")
        ir_klaw = compile_oracle_card(
            klaw,
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(ir_klaw.faces[0].nodes[0].template_id, "printed-keyword-list-v1")
        self.assertTrue(ir_klaw.faces[0].nodes[0].exact)
        self.assertFalse(ir_klaw.faces[0].nodes[1].lowerable)
        self.assertFalse(ir_klaw.faces[0].nodes[2].lowerable)

        laser = self.db.lookup("Living Laser")
        ir_laser = compile_oracle_card(
            laser,
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(ir_laser.faces[0].nodes[0].template_id, "printed-keyword-list-v1")
        self.assertTrue(ir_laser.faces[0].nodes[0].exact)
        self.assertFalse(ir_laser.faces[0].nodes[1].lowerable)

        loki = self.db.lookup("Loki, the Deceiver")
        ir_loki = compile_oracle_card(
            loki,
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(
            ir_loki.faces[0].nodes[1].template_id,
            "fixed-typed-effect-public-damage-trigger-v1",
        )
        self.assertTrue(ir_loki.faces[0].nodes[1].exact)
        self.assertFalse(ir_loki.faces[0].nodes[0].lowerable)


class P2WireSa24RulingsTests(unittest.TestCase):
    def test_p2_wire_sa_24_kimoyo_beads_modal_and_blink_reset(self) -> None:
        step1 = resolve_kimoyo_beads_end_step(
            mode="av_bead",
            chosen_modes=(),
            controller="p1",
            owner="p1",
            incarnation_id="kb-1",
        )
        self.assertEqual(step1["cards_drawn"], 1)
        self.assertEqual(step1["chosen_modes"], ("av_bead",))
        with self.assertRaises(ValueError):
            resolve_kimoyo_beads_end_step(
                mode="av_bead",
                chosen_modes=step1["chosen_modes"],
                controller="p1",
                owner="p1",
                incarnation_id="kb-1",
            )

        step2 = resolve_kimoyo_beads_end_step(
            mode="communication_bead",
            chosen_modes=step1["chosen_modes"],
            controller="p1",
            owner="p1",
            incarnation_id="kb-1",
        )
        self.assertEqual(len(step2["tokens_created"]), 2)
        self.assertEqual(step2["tokens_created"][0]["subtypes"], ("Soldier",))

        # Prime Bead blinks Kimoyo Beads under owner's control and resets chosen modes (CR 400.7).
        step3 = resolve_kimoyo_beads_end_step(
            mode="prime_bead",
            chosen_modes=step2["chosen_modes"],
            controller="p2",
            owner="p1",
            incarnation_id="kb-1",
            next_incarnation_id="kb-2",
        )
        self.assertEqual(step3["life_gained"], 3)
        self.assertTrue(step3["blinked"])
        self.assertEqual(step3["returned_under"], "p1")
        self.assertEqual(step3["incarnation_id"], "kb-2")
        self.assertEqual(step3["chosen_modes"], ())
        self.assertEqual(len(state_replay_hash(step3)), 64)

        with self.assertRaises(ValueError):
            resolve_kimoyo_beads_end_step(
                mode="prime_bead",
                chosen_modes=(),
                controller="p1",
                owner="p1",
                incarnation_id="kb-1",
                next_incarnation_id="kb-1",
            )

    def test_p2_wire_sa_24_klaw_exile_play_and_facedown_privacy(self) -> None:
        hit = resolve_klaw_play_from_exile(
            source_controller="p1",
            actor="p1",
            origin_zone="exile",
            card_id="c-exiled",
        )
        self.assertTrue(hit["triggered"])
        self.assertEqual(hit["keyword_granted"], "indestructible")
        self.assertEqual(hit["duration"], "until_end_of_turn")

        miss_hand = resolve_klaw_play_from_exile(
            source_controller="p1",
            actor="p1",
            origin_zone="hand",
            card_id="c-hand",
        )
        self.assertFalse(miss_hand["triggered"])

        miss_opp = resolve_klaw_play_from_exile(
            source_controller="p1",
            actor="p2",
            origin_zone="exile",
            card_id="c-opp",
        )
        self.assertFalse(miss_opp["triggered"])

        exiled = resolve_klaw_combat_damage_exile(
            source_controller="p1",
            damaged_player="p2",
            opponent_library=[
                {"card_id": "opp-spell", "card_types": ["Instant"]},
                {"card_id": "opp-next", "card_types": ["Land"]},
            ],
        )
        self.assertTrue(exiled["face_down"])
        self.assertEqual(exiled["visible_to"], ("p1",))
        self.assertEqual(exiled["playable_by"], "p1")
        self.assertEqual(exiled["play_duration"], "as_long_as_exiled")
        self.assertTrue(exiled["mana_of_any_type"])
        self.assertEqual(exiled["library_remaining"], ["opp-next"])

        exiled_land = resolve_klaw_combat_damage_exile(
            source_controller="p1",
            damaged_player="p2",
            opponent_library=[{"card_id": "opp-land", "card_types": ["Land"]}],
        )
        self.assertFalse(exiled_land["mana_of_any_type"])

    def test_p2_wire_sa_24_lady_loki_first_spell_diff_damage(self) -> None:
        lib = [
            {"card_id": "l1", "card_types": ["Land"], "mana_value": 0},
            {"card_id": "s1", "card_types": ["Sorcery"], "mana_value": 2},
            {"card_id": "c3", "card_types": ["Creature"], "mana_value": 4},
        ]
        res = resolve_lady_loki_first_spell_trigger(
            spell={"card_id": "v1", "card_types": ["Creature"], "subtypes": ["Villain"], "mana_value": 5},
            controller="p1",
            opponents=("p2", "p3"),
            library=lib,
            prior_matching_spells_this_turn=0,
        )
        self.assertTrue(res["triggered"])
        self.assertEqual(res["exiled_spell_id"], "v1")
        self.assertEqual(res["exiled_from_library"], ("l1", "s1"))
        self.assertEqual(res["hit_nonland_card_id"], "s1")
        self.assertEqual(res["damage_per_opponent"], 3)
        self.assertEqual(res["damage_by_opponent"], {"p2": 3, "p3": 3})
        self.assertTrue(res["cast_without_paying_mana_cost"])
        self.assertEqual(res["cast_card_id"], "s1")
        self.assertEqual(res["library_remaining"], ["c3"])

        second = resolve_lady_loki_first_spell_trigger(
            spell={"card_id": "i2", "card_types": ["Instant"], "mana_value": 1},
            controller="p1",
            opponents=("p2", "p3"),
            library=lib,
            prior_matching_spells_this_turn=1,
        )
        self.assertFalse(second["triggered"])

        all_lands = resolve_lady_loki_first_spell_trigger(
            spell={"card_id": "i3", "card_types": ["Instant"], "mana_value": 4},
            controller="p1",
            opponents=("p2",),
            library=[{"card_id": "l-only", "card_types": ["Land"], "mana_value": 0}],
            prior_matching_spells_this_turn=0,
        )
        self.assertTrue(all_lands["triggered"])
        self.assertIsNone(all_lands["hit_nonland_card_id"])
        self.assertEqual(all_lands["damage_per_opponent"], 0)
        self.assertFalse(all_lands["cast_without_paying_mana_cost"])

    def test_p2_wire_sa_24_living_laser_discard_copies_and_exile(self) -> None:
        res = resolve_living_laser_attack(
            source_id="laser-1",
            controller="p1",
            defending_player="p2",
            cards_discarded_this_turn=3,
        )
        self.assertEqual(res["token_count"], 3)
        for tok in res["tokens"]:
            self.assertFalse(tok["legendary"])
            self.assertTrue(tok["tapped"])
            self.assertEqual(tok["attacking"], "p2")
            self.assertEqual(tok["delayed_action"], "exile_at_next_end_step")
        self.assertEqual(res["delayed_trigger"]["action"], "exile")
        self.assertEqual(len(res["delayed_trigger"]["token_ids"]), 3)

        zero = resolve_living_laser_attack(
            source_id="laser-1",
            controller="p1",
            defending_player="p2",
            cards_discarded_this_turn=0,
        )
        self.assertEqual(zero["token_count"], 0)
        self.assertIsNone(zero["delayed_trigger"])

    def test_p2_wire_sa_24_loki_villain_illusion_copy_and_sacrifice(self) -> None:
        res = resolve_loki_attack(
            source_id="loki-1",
            controller="p1",
            defending_player="p2",
            target={
                "object_id": "klaw-1",
                "name": "Klaw, Master of Sound",
                "controller": "p1",
                "supertypes": ("Legendary",),
                "subtypes": ("Elemental", "Rogue", "Villain"),
            },
        )
        tok = res["token"]
        self.assertFalse(tok["legendary"])
        self.assertEqual(tok["supertypes"], ())
        self.assertEqual(tok["subtypes"], ("Elemental", "Rogue", "Villain", "Illusion"))
        self.assertTrue(tok["tapped"])
        self.assertEqual(tok["attacking"], "p2")
        self.assertEqual(res["delayed_trigger"]["action"], "sacrifice")

        with self.assertRaises(ValueError):
            resolve_loki_attack(
                source_id="loki-1",
                controller="p1",
                defending_player="p2",
                target={"object_id": "loki-1", "controller": "p1", "subtypes": ("Villain",)},
            )
        with self.assertRaises(ValueError):
            resolve_loki_attack(
                source_id="loki-1",
                controller="p1",
                defending_player="p2",
                target={"object_id": "not-v", "controller": "p1", "subtypes": ("Wizard",)},
            )

    def test_p2_wire_sa_24_love_on_the_battlefield_exact_two_attackers(self) -> None:
        one = resolve_love_on_the_battlefield_attack(attackers=("c1",), controller="p1")
        self.assertFalse(one["triggered"])
        three = resolve_love_on_the_battlefield_attack(
            attackers=("c1", "c2", "c3"), controller="p1"
        )
        self.assertFalse(three["triggered"])

        two = resolve_love_on_the_battlefield_attack(attackers=("c1", "c2"), controller="p1")
        self.assertTrue(two["triggered"])
        self.assertEqual(two["first_strike_granted_to"], ("c1", "c2"))
        self.assertEqual(two["duration"], "until_end_of_turn")
        self.assertEqual(two["cards_drawn"], 1)

        dmg_ok = resolve_love_on_the_battlefield_combat_damage(
            watched_creatures=two["watched_combat_damage_creatures"],
            dealing_creature="c1",
            is_combat_damage=True,
            damaged_is_player=True,
            same_combat=True,
        )
        self.assertTrue(dmg_ok["triggered"])
        self.assertEqual(dmg_ok["counters_added"], {"+1/+1": 1})

        dmg_wrong_combat = resolve_love_on_the_battlefield_combat_damage(
            watched_creatures=two["watched_combat_damage_creatures"],
            dealing_creature="c1",
            is_combat_damage=True,
            damaged_is_player=True,
            same_combat=False,
        )
        self.assertFalse(dmg_wrong_combat["triggered"])


if __name__ == "__main__":
    unittest.main()
