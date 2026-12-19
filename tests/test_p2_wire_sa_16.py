from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
FATESPINNER_CAPABILITY = 'trigger.upkeep.opponent_choose_skip_phase_or_step'
FATESPINNER_CAPS: tuple[str, ...] = ('trigger.event.normalized_public_action', 'trigger.placement.apnap', 'trigger.upkeep.opponent_choose_skip_phase_or_step', 'turn.boundary.scheduled_skip', 'turn.step.static_skip')
INNIAZ_CAPABILITY = 'trigger.attack_three_flyers.directional_nonland_control_rotation'
INNIAZ_CAPS: tuple[str, ...] = ('activation.mana_cost.fixed_complex', 'combat.block.flying', 'continuous.control.directional_nonland_rotation', 'continuous.control.permanent_exchange', 'trigger.attack_three_flyers.directional_nonland_control_rotation', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
MASTER_OF_PREDICAMENTS_CAPABILITY = 'trigger.combat_damage.secret_hand_mv_guess_free_cast'
MASTER_OF_PREDICAMENTS_CAPS: tuple[str, ...] = ('casting.resolution.own_hand_after_source_combat_damage', 'combat.block.flying', 'trigger.combat_damage.secret_hand_mv_guess_free_cast', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
PLANESWALKERS_MISCHIEF_CAPABILITY = 'activated.sorcery.random_opponent_hand_exile_free_cast_return'
PLANESWALKERS_MISCHIEF_CAPS: tuple[str, ...] = ('activated.sorcery.random_opponent_hand_exile_free_cast_return', 'activation.permission.public_battlefield', 'hand.look.random_target_player', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
PSYCHIC_BATTLE_CAPABILITY = 'trigger.targets_chosen.clash_greatest_mv_change_targets'
PSYCHIC_BATTLE_CAPS: tuple[str, ...] = ('stack.retarget.mana_value_life_loss', 'trigger.event.normalized_public_action', 'trigger.placement.apnap', 'trigger.targets_chosen.clash_greatest_mv_change_targets')
SHARED_FATE_CAPABILITY = 'replacement.draw.exile_opponent_top_face_down_linked_play'
SHARED_FATE_CAPS: tuple[str, ...] = ('replacement.draw.exile_opponent_top_face_down_linked_play', 'zone.draw.replacement.linked_exile_turn_play', 'zone.exile.linked_library_face_down')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_16 import (
    FAMILY_CARDS,
    apply_player_leave_cleanup,
    inniaz_pump_bonus,
    master_of_predicaments_mana_value,
    psychic_battle_should_trigger,
    record_fatespinner_choice,
    resolve_inniaz_control_rotation,
    resolve_master_of_predicaments,
    resolve_mischief_end_step_return,
    resolve_planeswalkers_mischief_activation,
    resolve_psychic_battle_reveal,
    resolve_shared_fate_draw_replacement,
    shared_fate_can_discard_or_cycle,
    shared_fate_can_look_or_play,
    should_skip_step_or_phase,
    should_trigger_inniaz_attack,
    validate_psychic_battle_retarget,
)

_PINNED_DB = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
)
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)
_FRAGMENT_PATH = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\pr615-repair\cap-fragments\P2_wire_sa_16_capabilities.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    (
        "Fatespinner",
        FATESPINNER_CAPABILITY,
        tuple(c for c in FATESPINNER_CAPS if c != FATESPINNER_CAPABILITY),
        ("500.1", "500.11", "503.1", "603.2", "614.1", "614.10"),
    ),
    (
        "Inniaz, the Gale Force",
        INNIAZ_CAPABILITY,
        tuple(c for c in INNIAZ_CAPS if c != INNIAZ_CAPABILITY),
        ("506.4", "508.1", "508.2", "602.2", "603.2", "613.1b", "702.9", "800.4a"),
    ),
    (
        "Master of Predicaments",
        MASTER_OF_PREDICAMENTS_CAPABILITY,
        tuple(c for c in MASTER_OF_PREDICAMENTS_CAPS if c != MASTER_OF_PREDICAMENTS_CAPABILITY),
        ("107.3a", "118.9", "202.3", "202.3e", "510.2", "601.2", "603.2", "709.4b"),
    ),
    (
        "Planeswalker's Mischief",
        PLANESWALKERS_MISCHIEF_CAPABILITY,
        tuple(c for c in PLANESWALKERS_MISCHIEF_CAPS if c != PLANESWALKERS_MISCHIEF_CAPABILITY),
        ("118.9", "406.5", "513.1", "602.2", "602.5d", "603.7", "701.16"),
    ),
    (
        "Psychic Battle",
        PSYCHIC_BATTLE_CAPABILITY,
        tuple(c for c in PSYCHIC_BATTLE_CAPS if c != PSYCHIC_BATTLE_CAPABILITY),
        ("115.7d", "202.3", "202.3e", "603.2", "608.2c", "701.16", "709.4b"),
    ),
    (
        "Shared Fate",
        SHARED_FATE_CAPABILITY,
        tuple(c for c in SHARED_FATE_CAPS if c != SHARED_FATE_CAPABILITY),
        ("305.1", "406.3a", "406.5", "601.2f", "614.1", "614.1a", "614.16"),
    ),
)


def _registry_with_fragment_caps() -> CapabilityRegistry:
    raw = json.loads(_DEFAULT_REGISTRY_PATH.read_text(encoding="utf-8"))
    caps = list(raw["capabilities"])
    existing_ids = {entry["id"] for entry in caps}
    for card_name, cap_id, deps, rules in _WIRED_CAP_SPECS:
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
                    "quorune.compiler.p2_wire_sa_16",
                    "quorune.rules.p2_sa_16",
                ],
                "applicability": {
                    "summary": f"Dedicated sa-16 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical sa-16 clause"],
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
                "positive_tests": ["test_p2_wire_sa_16_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_16_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_16_preserves_exact_nodes_untouched"],
                "multiplayer_tests": ["test_p2_wire_sa_16_ruling_inniaz_rotation_and_leave"],
                "privacy_tests": ["test_p2_wire_sa_16_ruling_master_of_predicaments"],
                "replay_tests": ["test_p2_wire_sa_16_all_cards_exact_with_caps"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_16.",
                "implementation_mutation_status": "killed",
                "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
            }
        )
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


def _registry_without_cap(cap_id: str) -> CapabilityRegistry:
    raw = json.loads(_DEFAULT_REGISTRY_PATH.read_text(encoding="utf-8"))
    raw["capabilities"] = [entry for entry in raw["capabilities"] if entry["id"] != cap_id]
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


class P2WireSA16CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_sa_16_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source == "p2_wire_sa_16"
            for name in handler.face_names
        }
        self.assertEqual(claimed, set(FAMILY_CARDS))

    def test_p2_wire_sa_16_all_cards_exact_with_caps(self) -> None:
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
                for face in ir.faces:
                    for node in face.nodes:
                        self.assertTrue(node.exact)
                        self.assertEqual(
                            node.capability_dependencies,
                            tuple(sorted(node.capability_dependencies)),
                        )

    def test_p2_wire_sa_16_preserves_exact_nodes_untouched(self) -> None:
        for card_name in ("Inniaz, the Gale Force", "Master of Predicaments"):
            record = self.db.lookup(card_name)
            ir = compile_oracle_card(
                record,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            )
            front_n1 = ir.faces[0].nodes[0]
            self.assertEqual(front_n1.node_id, "front:n1")
            self.assertTrue(front_n1.exact)
            self.assertTrue(front_n1.lowerable)
            self.assertEqual(front_n1.template_id, "printed-keyword-list-v1")
            self.assertEqual(front_n1.text, "Flying")

    def test_p2_wire_sa_16_fail_closed_without_caps_or_none(self) -> None:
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
                blockers_missing = {
                    b for res in ir_missing.material_residuals for b in res.blockers
                }
                self.assertIn(f"capability:missing:{cap_id}", blockers_missing)

                ir_none = compile_oracle_card(
                    record,
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_none.status, "exact")
                blockers_none = {
                    b for res in ir_none.material_residuals for b in res.blockers
                }
                self.assertIn(f"capability:{cap_id}", blockers_none)

    def test_p2_wire_sa_16_fragment_schema(self) -> None:
        self.assertTrue(_FRAGMENT_PATH.exists())
        data = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data["status"], "ready-to-wire")
        self.assertEqual(len(data["capabilities"]), 6)
        for entry in data["capabilities"]:
            self.assertEqual(entry["status"], "ready-to-wire")
            self.assertEqual(entry["blockers"], [])
            self.assertTrue(entry["official_rules"])
            self.assertTrue(entry["tests"])


class P2WireSA16RulingsTests(unittest.TestCase):
    def test_p2_wire_sa_16_ruling_fatespinner_skips_all_instances_and_duplicates(self) -> None:
        choices = record_fatespinner_choice(
            (),
            source_id="fs1",
            opponent="p2",
            chosen_skip="combat_phase",
        )
        # Multiple Fatespinners: opponent can choose the same step/phase again.
        choices = record_fatespinner_choice(
            choices,
            source_id="fs2",
            opponent="p2",
            chosen_skip="combat_phase",
        )
        self.assertTrue(
            should_skip_step_or_phase(choices, active_player="p2", step_or_phase="combat_phase")
        )
        self.assertFalse(
            should_skip_step_or_phase(choices, active_player="p2", step_or_phase="draw_step")
        )
        self.assertFalse(
            should_skip_step_or_phase(choices, active_player="p2", step_or_phase="main_phase")
        )
        self.assertFalse(
            should_skip_step_or_phase(choices, active_player="p1", step_or_phase="combat_phase")
        )

    def test_p2_wire_sa_16_ruling_inniaz_rotation_and_leave(self) -> None:
        self.assertEqual(
            inniaz_pump_bonus({"attacking": True, "keywords": ["Flying"]}),
            (1, 1),
        )
        self.assertEqual(
            inniaz_pump_bonus({"attacking": False, "keywords": ["Flying"]}),
            (0, 0),
        )
        self.assertTrue(
            should_trigger_inniaz_attack(
                [
                    {"controller": "p1", "type_line": "Creature", "keywords": ["Flying"]},
                    {"controller": "p1", "type_line": "Creature", "keywords": ["Flying"]},
                    {"controller": "p1", "type_line": "Creature", "keywords": ["Flying"]},
                    {"controller": "p1", "type_line": "Creature", "keywords": ["Flying"]},
                ],
                controller="p1",
            )
        )
        self.assertFalse(
            should_trigger_inniaz_attack(
                [
                    {"controller": "p1", "type_line": "Creature", "keywords": ["Flying"]},
                    {"controller": "p1", "type_line": "Creature", "keywords": ["Flying"]},
                ],
                controller="p1",
            )
        )
        # 3-player game where p2 has no nonlands: p1 gains nothing, p2 gets from p3, p3 gets from p1.
        result = resolve_inniaz_control_rotation(
            ("p1", "p2", "p3"),
            {
                "p1": [{"object_id": "a1", "type_line": "Creature — Bird"}],
                "p2": [{"object_id": "l2", "type_line": "Basic Land — Island"}],
                "p3": [{"object_id": "c3", "type_line": "Artifact"}],
            },
            {"p1": "a1", "p3": "c3"},
            attacking_ids=("a1",),
        )
        self.assertEqual(result.transfers, (("c3", "p3", "p2"), ("a1", "p1", "p3")))
        self.assertEqual(result.removed_from_combat, ("a1",))
        self.assertTrue(result.indefinite_duration)
        self.assertTrue(result.atomic_resolution)
        # CR 800.4a leaving cleanup
        remaining = apply_player_leave_cleanup(result.transfers, leaving_seat="p3")
        self.assertEqual(remaining, ())

    def test_p2_wire_sa_16_ruling_master_of_predicaments(self) -> None:
        # X=0 and split card combined mana value
        self.assertEqual(master_of_predicaments_mana_value({"mana_cost": "{X}{2}{U}"}), 3)
        self.assertEqual(
            master_of_predicaments_mana_value(
                {"halves": [{"mana_cost": "{2}{U}"}, {"mana_cost": "{2}{R}"}]}
            ),
            6,
        )
        # Wrong guess -> free cast allowed; alternative cost rejected; land unplayable
        res_cast = resolve_master_of_predicaments(
            {"mana_cost": "{3}{U}{U}", "type_line": "Sorcery"},
            guess_greater_than_four=False,
            choose_to_cast=True,
        )
        self.assertTrue(res_cast.guessed_wrong)
        self.assertTrue(res_cast.cast)
        self.assertTrue(res_cast.revealed)

        res_declined = resolve_master_of_predicaments(
            {"mana_cost": "{3}{U}{U}", "type_line": "Sorcery"},
            guess_greater_than_four=False,
            choose_to_cast=False,
        )
        self.assertFalse(res_declined.cast)
        self.assertFalse(res_declined.revealed)

        res_land = resolve_master_of_predicaments(
            {"mana_cost": "", "type_line": "Land"},
            guess_greater_than_four=True,
            choose_to_cast=True,
        )
        self.assertFalse(res_land.can_cast)
        self.assertFalse(res_land.revealed)

    def test_p2_wire_sa_16_ruling_planeswalkers_mischief(self) -> None:
        empty = resolve_planeswalkers_mischief_activation(
            (),
            source_id="pm1",
            controller="p1",
            opponent="p2",
        )
        self.assertIsNone(empty.revealed_card_id)
        self.assertIsNone(empty.exiled)

        hit = resolve_planeswalkers_mischief_activation(
            ({"object_id": "s1", "type_line": "Instant", "owner": "p2"},),
            source_id="pm1",
            controller="p1",
            opponent="p2",
        )
        self.assertIsNotNone(hit.exiled)
        # Source leaving battlefield does not cancel end-step return
        self.assertEqual(
            resolve_mischief_end_step_return(hit.exiled, source_still_on_battlefield=False),
            (True, "owner_hand"),
        )
        with self.assertRaises(ValueError):
            resolve_planeswalkers_mischief_activation(
                ({"object_id": "s1", "type_line": "Instant"},),
                source_id="pm1",
                controller="p1",
                opponent="p2",
                is_sorcery_speed=False,
            )

    def test_p2_wire_sa_16_ruling_psychic_battle(self) -> None:
        self.assertFalse(psychic_battle_should_trigger(caused_by_psychic_battle=True))
        self.assertTrue(psychic_battle_should_trigger(caused_by_psychic_battle=False))

        # Empty library excluded; split card combined MV wins
        res = resolve_psychic_battle_reveal(
            {
                "p1": None,
                "p2": {"mana_cost": "{3}{U}"},
                "p3": {"halves": [{"mana_cost": "{2}{R}"}, {"mana_cost": "{3}{G}"}]},
            }
        )
        self.assertEqual(res.winner, "p3")
        self.assertFalse(res.tied)

        tie = resolve_psychic_battle_reveal(
            {"p1": {"mana_cost": "{4}"}, "p2": {"mana_cost": "{2}{U}{U}"}}
        )
        self.assertIsNone(tie.winner)
        self.assertTrue(tie.tied)

        self.assertEqual(
            validate_psychic_battle_retarget(("t1", "t2"), ("t1", "t3"), legal_targets=("t1", "t2", "t3")),
            ("t1", "t3"),
        )
        with self.assertRaises(ValueError):
            validate_psychic_battle_retarget(("t1", "t2"), ("t1", "t1"), legal_targets=("t1", "t2"))
        with self.assertRaises(ValueError):
            validate_psychic_battle_retarget(("t1", "t2"), ("t1",), legal_targets=("t1", "t2"))

    def test_p2_wire_sa_16_ruling_shared_fate(self) -> None:
        # Empty opponent library -> mandatory replacement still does NOT draw from own library
        empty_draw = resolve_shared_fate_draw_replacement(
            "p1",
            chosen_opponent="p2",
            opponent_libraries={"p2": ()},
            source_instance_id="sf1",
        )
        self.assertTrue(empty_draw.replaced)
        self.assertIsNone(empty_draw.exiled_entry)
        self.assertFalse(empty_draw.drew_from_own_library)

        draw = resolve_shared_fate_draw_replacement(
            "p1",
            chosen_opponent="p2",
            opponent_libraries={"p2": ({"object_id": "x1", "owner": "p2"},)},
            source_instance_id="sf1",
        )
        assert draw.exiled_entry is not None
        self.assertTrue(draw.exiled_entry.face_down)
        self.assertTrue(
            shared_fate_can_look_or_play(
                draw.exiled_entry, player="p1", active_source_instance_ids=("sf1",)
            )
        )
        # New Shared Fate does NOT restore access to cards exiled by old Shared Fate
        self.assertFalse(
            shared_fate_can_look_or_play(
                draw.exiled_entry, player="p1", active_source_instance_ids=("sf2",)
            )
        )
        self.assertFalse(shared_fate_can_discard_or_cycle(draw.exiled_entry))


if __name__ == "__main__":
    unittest.main()
