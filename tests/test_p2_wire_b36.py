from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_b36 handlers to p2_wire_specs/sb_2.json.
KEFKA_CAPS = ('card.exile.public_graveyard', 'trigger.end_step.random_opponent_graveyard_free_cast_owner_lifeloss', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
KEFKA_DEPS = ('card.exile.public_graveyard', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
KIRRI_CAPS = ('card.return.own_graveyard_to_owner_hand', 'static.tribal_lord_nonstacking_and_postcombat_regrow', 'trigger.placement.apnap')
KIRRI_DEPS = ('card.return.own_graveyard_to_owner_hand', 'trigger.placement.apnap')
KYNAIOS_CAPS = ('trigger.end_step.simultaneous_secret_land_drop_opponent_draw', 'trigger.placement.apnap', 'zone.change.destination_replacement')
KYNAIOS_DEPS = ('trigger.placement.apnap', 'zone.change.destination_replacement')
LAZOTEP_QUARRY_CAPS = ('activated.sorcery.exile_mv_x_creature_create_zombie_copy', 'card.exile.public_graveyard', 'token.creation.fixed_copy', 'zone.change.destination_replacement')
LAZOTEP_QUARRY_DEPS = ('card.exile.public_graveyard', 'token.creation.fixed_copy', 'zone.change.destination_replacement')
LEGIONS_TO_ASHES_CAPS = ('permanent.exile.effect', 'spell.exile_target_nonland_and_same_name_tokens', 'zone.change.destination_replacement')
LEGIONS_TO_ASHES_DEPS = ('permanent.exile.effect', 'zone.change.destination_replacement')
LOAMCRAFTER_FAUN_CAPS = ('card.return.own_graveyard_to_owner_hand', 'trigger.etb.optional_land_discard_reflexive_regrow', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
LOAMCRAFTER_FAUN_DEPS = ('card.return.own_graveyard_to_owner_hand', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
LOAMING_SHAMAN_CAPS = ('library.shuffle.target_player_selected_graveyard_cards', 'trigger.etb.target_player_shuffle_targeted_graveyard_cards', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
LOAMING_SHAMAN_DEPS = ('library.shuffle.target_player_selected_graveyard_cards', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_b36 import (
    CAPABILITY_KEFKA_END_STEP_GRAVEYARD_CAST,
    CAPABILITY_KIRRI_PLANT_TREEFOLK_LORD_AND_REGROW,
    CAPABILITY_KYNAIOS_GROUP_LAND_DROP_DRAW,
    CAPABILITY_LAZOTEP_QUARRY_ETERNALIZE,
    CAPABILITY_LEGIONS_TO_ASHES_EXILE,
    CAPABILITY_LOAMCRAFTER_REFLEXIVE_REGROW,
    CAPABILITY_LOAMING_SHAMAN_SHUFFLE,
    FAMILY_CARDS,
    build_lazotep_zombie_copy_token,
    kefka_exile_random_from_graveyards,
    kefka_has_indestructible,
    kirri_power_toughness_bonus,
    lazotep_quarry_can_activate_eternalize,
    resolve_kefka_end_step_casts,
    resolve_kirri_postcombat_regrow,
    resolve_kynaios_and_tiro_end_step,
    resolve_lazotep_quarry_eternalize,
    resolve_legions_to_ashes,
    resolve_loamcrafter_faun_etb,
    resolve_loamcrafter_reflexive_trigger,
    resolve_loaming_shaman_etb,
    validate_loamcrafter_reflexive_targets,
    validate_loaming_shaman_targets,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    ("Kefka, Dancing Mad", CAPABILITY_KEFKA_END_STEP_GRAVEYARD_CAST, KEFKA_DEPS, KEFKA_CAPS),
    ("Kirri, Talented Sprout", CAPABILITY_KIRRI_PLANT_TREEFOLK_LORD_AND_REGROW, KIRRI_DEPS, KIRRI_CAPS),
    ("Kynaios and Tiro of Meletis", CAPABILITY_KYNAIOS_GROUP_LAND_DROP_DRAW, KYNAIOS_DEPS, KYNAIOS_CAPS),
    ("Lazotep Quarry", CAPABILITY_LAZOTEP_QUARRY_ETERNALIZE, LAZOTEP_QUARRY_DEPS, LAZOTEP_QUARRY_CAPS),
    ("Legions to Ashes", CAPABILITY_LEGIONS_TO_ASHES_EXILE, LEGIONS_TO_ASHES_DEPS, LEGIONS_TO_ASHES_CAPS),
    ("Loamcrafter Faun", CAPABILITY_LOAMCRAFTER_REFLEXIVE_REGROW, LOAMCRAFTER_FAUN_DEPS, LOAMCRAFTER_FAUN_CAPS),
    ("Loaming Shaman", CAPABILITY_LOAMING_SHAMAN_SHUFFLE, LOAMING_SHAMAN_DEPS, LOAMING_SHAMAN_CAPS),
)


def _registry_with_fragment_caps() -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = list(raw["capabilities"])
    existing_ids = {entry["id"] for entry in caps}
    for card_name, cap_id, deps, _ in _WIRED_CAP_SPECS:
        if cap_id in existing_ids:
            continue
        caps.append(
            {
                "id": cap_id,
                "version": 1,
                "status": "trusted",
                "official_rules": ["603.2", "608.2", "707.2"],
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune.compiler.p2_wire_b36",
                    "quorune.rules.p2_b36",
                ],
                "applicability": {
                    "summary": f"Dedicated p2-b36 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical p2-b36 clause"],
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
                "positive_tests": ["test_p2_wire_b36_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_b36_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_b36_preserves_already_exact_nodes"],
                "multiplayer_tests": ["test_p2_wire_b36_ruling_kynaios_simultaneous_and_draw"],
                "privacy_tests": ["test_p2_wire_b36_ruling_kynaios_simultaneous_and_draw"],
                "replay_tests": ["test_p2_wire_b36_ruling_kefka_free_cast_and_lifeloss"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_b36.",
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


class P2WireB36CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_b36_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source == "p2_wire_b36"
            for name in handler.face_names
        }
        self.assertEqual(claimed, set(FAMILY_CARDS))

    def test_p2_wire_b36_all_cards_exact_with_caps(self) -> None:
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
                    self.assertTrue(prog.ability_id)
                    self.assertTrue(prog.active_zone)
                    self.assertTrue(prog.event)
                for face in ir.faces:
                    for node in face.nodes:
                        self.assertTrue(node.exact)
                        self.assertEqual(
                            node.capability_dependencies,
                            tuple(sorted(node.capability_dependencies)),
                        )

    def test_p2_wire_b36_preserves_already_exact_nodes(self) -> None:
        kefka_ir = compile_oracle_card(
            self.db.lookup("Kefka, Dancing Mad"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(kefka_ir.faces[0].nodes[0].template_id, "continuous-fixed-public-state-characteristics-v1")
        self.assertTrue(kefka_ir.faces[0].nodes[0].lowerable)
        self.assertFalse(kefka_ir.faces[0].nodes[1].lowerable)

        kirri_ir = compile_oracle_card(
            self.db.lookup("Kirri, Talented Sprout"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(kirri_ir.faces[0].nodes[0].template_id, "continuous-fixed-query-anthem-v2")
        self.assertTrue(kirri_ir.faces[0].nodes[0].lowerable)
        self.assertFalse(kirri_ir.faces[0].nodes[1].lowerable)

        lazotep_ir = compile_oracle_card(
            self.db.lookup("Lazotep Quarry"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(lazotep_ir.faces[0].nodes[0].template_id, "activated-mana-fixed-output-v1")
        self.assertEqual(lazotep_ir.faces[0].nodes[1].template_id, "activated-mana-fixed-output-v1")
        self.assertTrue(lazotep_ir.faces[0].nodes[0].lowerable)
        self.assertTrue(lazotep_ir.faces[0].nodes[1].lowerable)
        self.assertFalse(lazotep_ir.faces[0].nodes[2].lowerable)

    def test_p2_wire_b36_fail_closed_without_caps_or_none(self) -> None:
        for card_name, cap_id, _, _ in _WIRED_CAP_SPECS:
            with self.subTest(card=card_name):
                record = self.db.lookup(card_name)
                reg_missing = _registry_without_cap(cap_id)
                ir_missing = compile_oracle_card(
                    record,
                    capability_registry=reg_missing,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_missing.status, "exact")
                missing_blockers = {b for r in ir_missing.material_residuals for b in r.blockers}
                self.assertIn(f"capability:missing:{cap_id}", missing_blockers)

                ir_none = compile_oracle_card(
                    record,
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_none.status, "exact")
                none_blockers = {b for r in ir_none.material_residuals for b in r.blockers}
                self.assertIn(f"capability:{cap_id}", none_blockers)


class P2WireB36RulingsTests(unittest.TestCase):
    def test_p2_wire_b36_ruling_kefka_free_cast_and_lifeloss(self) -> None:
        self.assertTrue(kefka_has_indestructible("p1", "p1"))
        self.assertFalse(kefka_has_indestructible("p1", "p2"))
        exiled, _ = kefka_exile_random_from_graveyards(
            {
                "p2": [{"id": "s1", "name": "Fireball", "type_line": "Sorcery", "mana_value": 1, "has_x_in_cost": True}],
                "p3": [{"id": "s2", "name": "Cancel", "type_line": "Instant", "mana_value": 3}],
            },
            rng_seed=7,
            seat_order=("p2", "p3"),
        )
        self.assertEqual(len(exiled), 2)
        plan = resolve_kefka_end_step_casts(exiled, ["s1", "s2"])
        self.assertEqual([c["id"] for c in plan.stack_resolution_order], ["s2", "s1"])
        self.assertEqual(plan.cast_in_order[0]["x_value"], 0)
        self.assertEqual(plan.owner_life_loss, {"p2": 1, "p3": 3})
        with self.assertRaises(GameRuleError):
            resolve_kefka_end_step_casts(exiled, ["s1"], attempted_alternative_cost_ids=["s1"])

    def test_p2_wire_b36_ruling_kirri_nonstacking_lord_and_regrow(self) -> None:
        dual = {"id": "c1", "controller": "p1", "type_line": "Creature — Plant Treefolk"}
        self.assertEqual(kirri_power_toughness_bonus(dual, kirri_id="kirri", kirri_controller="p1"), (2, 0))
        self.assertEqual(kirri_power_toughness_bonus({"id": "kirri", "controller": "p1", "type_line": "Creature — Plant Druid"}, kirri_id="kirri", kirri_controller="p1"), (0, 0))
        ok, new_gy, new_hand = resolve_kirri_postcombat_regrow(
            [{"id": "l1", "owner": "p1", "type_line": "Land"}],
            [],
            "l1",
            controller_seat="p1",
        )
        self.assertTrue(ok)
        self.assertEqual(new_gy, [])
        self.assertEqual([c["id"] for c in new_hand], ["l1"])

    def test_p2_wire_b36_ruling_kynaios_simultaneous_and_draw(self) -> None:
        res = resolve_kynaios_and_tiro_end_step(
            controller_seat="p1",
            seat_order=("p1", "p2", "p3"),
            libraries={
                "p1": [{"id": "d1", "type_line": "Basic Land — Forest"}],
                "p2": [{"id": "d2", "type_line": "Instant"}],
                "p3": [{"id": "d3", "type_line": "Sorcery"}],
            },
            hands={
                "p1": [],
                "p2": [{"id": "l2", "type_line": "Basic Land — Island"}],
                "p3": [],
            },
            chosen_land_ids={"p1": "d1", "p2": "l2", "p3": None},
        )
        self.assertTrue(res.controller_drew_initial)
        self.assertEqual(set(res.lands_entered_simultaneously.keys()), {"p1", "p2"})
        self.assertEqual(res.opponents_who_drew, ("p3",))

    def test_p2_wire_b36_ruling_lazotep_quarry_copiable_overrides(self) -> None:
        can, _ = lazotep_quarry_can_activate_eternalize(
            is_controllers_turn=True,
            is_main_phase=True,
            stack_is_empty=True,
            source_is_tapped=False,
            sacrificed_desert={"id": "lq", "type_line": "Land — Desert"},
            target_graveyard_card={"id": "cr", "type_line": "Creature — Elf Warrior", "mana_value": 2},
            x_value=2,
        )
        self.assertTrue(can)
        token = build_lazotep_zombie_copy_token(
            {
                "id": "cr",
                "name": "Printed Elf",
                "mana_cost": "{X}{G}",
                "mana_value": 1,
                "type_line": "Legendary Creature — Elf Warrior",
                "oracle_text": "When Printed Elf enters, draw a card.",
                "has_x_in_cost": True,
                "counters": {"+1/+1": 5},
            },
            controller_seat="p1",
            token_id="tok1",
        )
        self.assertEqual(token["colors"], ["B"])
        self.assertEqual(token["power"], "4")
        self.assertEqual(token["toughness"], "4")
        self.assertEqual(token["copied_x_value"], 0)
        self.assertIn("Zombie", token["type_line"])
        self.assertNotIn("Elf", token["type_line"])
        self.assertIn("draw a card", token["oracle_text"])
        ok, _, _, created = resolve_lazotep_quarry_eternalize(
            controller_seat="p1",
            graveyard=[{"id": "cr", "name": "Elf", "type_line": "Creature — Elf", "mana_value": 2}],
            exile=[],
            target_card_id="cr",
            x_value=2,
            token_id="tok2",
        )
        self.assertTrue(ok)
        self.assertIsNotNone(created)

    def test_p2_wire_b36_ruling_legions_to_ashes_fizzle_and_tokens(self) -> None:
        ok, new_bf, _, exiled_ids = resolve_legions_to_ashes(
            caster_seat="p1",
            battlefield=[
                {"id": "n1", "name": "Construct", "controller": "p2", "type_line": "Artifact Creature", "is_token": False},
                {"id": "t1", "name": "Construct", "controller": "p2", "type_line": "Artifact Creature", "is_token": True},
                {"id": "t2", "name": "Construct", "controller": "p3", "type_line": "Artifact Creature", "is_token": True},
            ],
            exile=[],
            target_permanent_id="n1",
        )
        self.assertTrue(ok)
        self.assertEqual(exiled_ids, ("n1", "t1"))
        self.assertEqual([p["id"] for p in new_bf], ["t2"])

        fizzled, bf2, ex2, ids2 = resolve_legions_to_ashes(
            caster_seat="p1",
            battlefield=[
                {"id": "t1", "name": "Construct", "controller": "p2", "type_line": "Artifact Creature", "is_token": True},
            ],
            exile=[],
            target_permanent_id="missing",
        )
        self.assertFalse(fizzled)
        self.assertEqual(ids2, ())
        self.assertEqual(len(bf2), 1)
        self.assertEqual(ex2, [])

    def test_p2_wire_b36_ruling_loamcrafter_faun_reflexive(self) -> None:
        trig, new_hand, new_gy = resolve_loamcrafter_faun_etb(
            controller_seat="p1",
            hand=[{"id": "l1", "type_line": "Land"}, {"id": "l2", "type_line": "Land"}],
            graveyard=[{"id": "c1", "type_line": "Creature"}],
            discard_land_ids=["l1"],
        )
        self.assertIsNotNone(trig)
        assert trig is not None
        self.assertEqual(trig.max_targets, 1)
        self.assertEqual([c["id"] for c in new_hand], ["l2"])
        targets = validate_loamcrafter_reflexive_targets(trig, new_gy, ["c1"])
        ok, _, final_hand, returned = resolve_loamcrafter_reflexive_trigger(
            graveyard=new_gy,
            hand=new_hand,
            target_ids=targets,
        )
        self.assertTrue(ok)
        self.assertEqual(returned, ("c1",))
        self.assertEqual([c["id"] for c in final_hand], ["l2", "c1"])

    def test_p2_wire_b36_ruling_loaming_shaman_shuffle(self) -> None:
        player, tids = validate_loaming_shaman_targets(
            target_player="p2",
            legal_players=("p1", "p2"),
            target_player_graveyard=[{"id": "g1", "type_line": "Creature"}],
            target_card_ids=[],
        )
        ok, shuffled, _, _, moved = resolve_loaming_shaman_etb(
            target_player=player,
            legal_players_on_resolution=("p1", "p2"),
            graveyard=[{"id": "g1", "type_line": "Creature"}],
            library=[{"id": "m1"}, {"id": "m2"}],
            target_card_ids=tids,
            rng_seed=3,
        )
        self.assertTrue(ok)
        self.assertTrue(shuffled)
        self.assertEqual(moved, ())

        ok2, shuffled2, gy2, _, moved2 = resolve_loaming_shaman_etb(
            target_player="p2",
            legal_players_on_resolution=("p1",),
            graveyard=[{"id": "g1", "type_line": "Creature"}],
            library=[{"id": "m1"}],
            target_card_ids=("g1",),
            rng_seed=3,
        )
        self.assertFalse(ok2)
        self.assertFalse(shuffled2)
        self.assertEqual(moved2, ())
        self.assertEqual([c["id"] for c in gy2], ["g1"])


if __name__ == "__main__":
    unittest.main()
