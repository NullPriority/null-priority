from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from capability_registry_support import registry_without_cap, build_wired_capability_registry
from wire_assertion_support import assert_p2_handlers_discovered
FATESPINNER_CAPABILITY = 'trigger.upkeep.opponent_choose_skip_phase_or_step'
FATESPINNER_CAPS: tuple[str, ...] = ('trigger.event.normalized_public_action', 'trigger.placement.apnap', 'trigger.upkeep.opponent_choose_skip_phase_or_step', 'turn.boundary.scheduled_skip', 'turn.step.static_skip')
INNIAZ_CAPABILITY = 'trigger.attack_three_flyers.directional_nonland_control_rotation'
INNIAZ_CAPS: tuple[str, ...] = (
    'continuous.control.fixed_resolution',
    'trigger.attack_three_flyers.directional_nonland_control_rotation',
    'trigger.effect.fixed_event',
    'trigger.event.normalized_public_action',
    'trigger.event.qualified_attack_batch',
    'trigger.placement.apnap',
)
MASTER_OF_PREDICAMENTS_CAPABILITY = 'trigger.combat_damage.secret_hand_mv_guess_free_cast'
MASTER_OF_PREDICAMENTS_CAPS: tuple[str, ...] = (
    "casting.resolution.fixed_bounded_hand", MASTER_OF_PREDICAMENTS_CAPABILITY,
    "trigger.effect.fixed_event", "trigger.event.normalized_damage", "trigger.placement.apnap",
)
PLANESWALKERS_MISCHIEF_CAPABILITY = 'activated.sorcery.random_opponent_hand_exile_free_cast_return'
PLANESWALKERS_MISCHIEF_CAPS: tuple[str, ...] = (
    'activated.sorcery.random_opponent_hand_exile_free_cast_return',
    'target.revalidate_resolution',
    'trigger.placement.apnap',
    'zone.change.destination_replacement',
    'zone.linked_exile_return.fixed',
    'casting.permission.one_shot_exile_without_mana',
)
PSYCHIC_BATTLE_CAPABILITY = 'trigger.targets_chosen.clash_greatest_mv_change_targets'
PSYCHIC_BATTLE_CAPS: tuple[str, ...] = (
    PSYCHIC_BATTLE_CAPABILITY, "trigger.effect.fixed_event", "trigger.placement.apnap",
    "trigger.event.normalized_target_announcement", "target.revalidate_resolution",
    "library.top.reveal_each_player_result",
)
SHARED_FATE_CAPABILITY = 'replacement.draw.exile_opponent_top_face_down_linked_play'
SHARED_FATE_CAPS: tuple[str, ...] = ('replacement.draw.exile_opponent_top_face_down_linked_play', 'zone.draw.replacement.linked_exile_turn_play', 'zone.exile.linked_library_face_down')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry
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
from p2_wire_compiler_assertions import assert_wire_card_exact
from common import resolve_pinned_card_db
from native_database_fixture import native_database_teardown

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)
_FRAGMENT_PATH = (Path(__file__).resolve().parent / "fixtures" / "cap-fragments" / "P2_wire_sa_16_capabilities.json")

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
        ("118.9", "406.5", "513.1", "602.2", "602.5d", "603.7", "701.20a"),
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
    return build_wired_capability_registry(
        _DEFAULT_REGISTRY_PATH,
        _WIRED_CAP_SPECS,
        implementation_components=['quorune.compiler.p2_wire_sa_16', 'quorune.rules.p2_sa_16'],
        summary_template='Dedicated sa-16 lowering for {card_name}.',
        inputs=['oracle text matching canonical sa-16 clause'],
        positive_tests=['test_p2_wire_sa_16_all_cards_exact_with_caps'],
        negative_tests=['test_p2_wire_sa_16_fail_closed_without_caps_or_none'],
        interaction_tests=['test_p2_wire_sa_16_preserves_exact_nodes_untouched'],
        multiplayer_tests=['test_p2_wire_sa_16_ruling_inniaz_rotation_and_leave'],
        privacy_tests=['test_p2_wire_sa_16_ruling_master_of_predicaments'],
        replay_tests=['test_p2_wire_sa_16_all_cards_exact_with_caps'],
        dependency_fail_closed_rationale='Verified by explicit_capabilities_gate in p2_wire_sa_16.',
    )


class P2WireSA16CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_p2_wire_sa_16_handlers_discovered(self) -> None:
        assert_p2_handlers_discovered(
            self, discover_p2_face_handlers, "p2_wire_sa_16", set(FAMILY_CARDS) - {"Shared Fate", "Fatespinner", "Master of Predicaments", "Psychic Battle", "Inniaz, the Gale Force", "Planeswalker's Mischief"}
        )
        registered = {name for handler in discover_p2_face_handlers() for name in handler.face_names}
        self.assertFalse(registered.intersection({"Shared Fate", "Fatespinner", "Master of Predicaments", "Psychic Battle", "Inniaz, the Gale Force", "Planeswalker's Mischief"}))

    def test_p2_wire_sa_16_all_cards_exact_with_caps(self) -> None:
        for card_name in FAMILY_CARDS:
            with self.subTest(card=card_name):
                record = self.db.lookup(card_name)
                assert_wire_card_exact(
                    self, record, lambda: compile_oracle_card, lambda: generated_programs,
                )

    def test_neutral_draw_and_skip_programs_bind_printed_nodes(self) -> None:
        for name, capability, count, event in (
            ("Fatespinner", FATESPINNER_CAPABILITY, 1, "step.begin"),
            ("Shared Fate", SHARED_FATE_CAPABILITY, 2, "draw"),
        ):
            with self.subTest(card=name):
                record = self.db.lookup(name)
                opts = dict(capability_registry=self.reg_with_caps, capability_profile="commander_review")
                face, = compile_oracle_card(record, **opts).faces
                self.assertEqual(count, len(face.nodes))
                self.assertTrue(all(node.exact and node.lowerable for node in face.nodes))
                programs = generated_programs(self.db, record, **opts)
                self.assertEqual(count, len(programs))
                self.assertIn(event, {p.event for p in programs})
                self.assertTrue(all(capability in p.capability_dependencies for p in programs))
                self.assertFalse(any(p.provenance["template_id"].startswith("p2-sa-16-") for p in programs))

    def test_hidden_hand_guess_binds_only_the_exact_player_damage_trigger(self) -> None:
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
        from quorune.bounded_hand_cast_model import SOURCE_COMBAT_DAMAGE_PLAYER_CONDITION
        from quorune.compiler.bounded_hand_cast_templates import hidden_hand_guess_trigger_result
        from quorune.compiler.fixed_counter_trigger_nodes import fixed_counter_trigger_binding
        from quorune.replacement.immutable import FrozenMap
        from quorune.rules.capabilities import capability_dependencies_for_node

        record = self.db.lookup("Master of Predicaments")
        opts = dict(capability_registry=self.reg_with_caps, capability_profile="commander_review")
        face, = compile_oracle_card(record, **opts).faces
        flying, trigger = face.nodes
        self.assertEqual("printed-keyword-list-v1", flying.template_id)
        self.assertTrue(trigger.exact and trigger.lowerable)
        self.assertEqual(("front:n2", "damage.dealt.self", "battlefield"),
                         (trigger.node_id, trigger.event, trigger.active_zone))
        self.assertEqual("fixed-typed-effect-source-combat-damage-player-trigger-v1", trigger.template_id)
        self.assertEqual(SOURCE_COMBAT_DAMAGE_PLAYER_CONDITION, FrozenMap(trigger.event_condition))
        self.assertIsNone(trigger.target_schema)
        binding = fixed_counter_trigger_binding(trigger.text, card_name=record.name)
        self.assertIsNotNone(binding)
        (template, effects, target, mechanics), current = hidden_hand_guess_trigger_result(binding, binding.body)
        self.assertEqual("hidden-hand-guess-v1", template)
        self.assertTrue(current)
        self.assertIsNone(target)
        self.assertEqual(("fixed-bounded-hand-free-cast", "hidden-hand-guess"), mechanics)
        self.assertEqual(({"op": "hidden_hand_guess", "player": "$controller",
                           "bounded_hand_cast": {"schema_version": 12, "threshold": 4, "guesser": "$context.target"}},),
                         effects)
        self.assertEqual(effects, trigger.effects)
        self.assertEqual(set(MASTER_OF_PREDICAMENTS_CAPS), set(trigger.capability_dependencies))
        programs = generated_programs(self.db, record, **opts)
        damage, = [p for p in programs if p.event == "damage.dealt.self"]
        self.assertEqual(trigger.template_id, damage.provenance["template_id"])
        self.assertIn(CURRENT_ABILITY_FRAGMENT_COVERAGE, damage.coverage)
        self.assertEqual("hidden_hand_guess", damage.effects[0]["op"])
        self.assertLessEqual(set(MASTER_OF_PREDICAMENTS_CAPS), set(damage.capability_dependencies))

        def dependencies(*, body=effects, target=None, cost=None, markers=trigger.mechanics):
            return capability_dependencies_for_node(
                effects=body, target_schema=target, cost_schema=cost, mechanic_ids=markers,
            )

        self.assertEqual(set(MASTER_OF_PREDICAMENTS_CAPS), set(dependencies()))
        self.assertEqual((), dependencies(body=effects + effects))
        self.assertEqual((), dependencies(cost={"tap_source": True}))
        self.assertEqual((), dependencies(target={"kind": "player"}))
        self.assertEqual((), dependencies(body=({**effects[0], "op": "choose_objects"},)))
        for marker in mechanics:
            self.assertEqual((), dependencies(markers=tuple(m for m in trigger.mechanics if m != marker)))
        permission = effects[0]["bounded_hand_cast"]
        self.assertEqual((), dependencies(body=({**effects[0], "bounded_hand_cast": {**permission, "threshold": 5}},)))

    def test_psychic_battle_binds_one_untargeted_player_choice(self) -> None:
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

        record = self.db.lookup("Psychic Battle")
        opts = dict(capability_registry=self.reg_with_caps, capability_profile="commander_review")
        face, = compile_oracle_card(record, **opts).faces
        trigger, = face.nodes
        self.assertTrue(trigger.exact and trigger.lowerable)
        self.assertEqual("front:n1", trigger.node_id)
        self.assertEqual("greatest-reveal-target-change-v1", trigger.template_id)
        self.assertEqual(("player.chose_targets.v1", "battlefield"), (trigger.event, trigger.active_zone))
        self.assertIsNone(trigger.target_schema)
        self.assertEqual(({
            "op": "greatest_reveal_target_change", "excluded_name": "Psychic Battle", "stack": "$context.stack",
            "greatest_reveal_change": 1,
        },), trigger.effects)
        generated, = generated_programs(self.db, record, trust_level="trusted", **opts)
        self.assertIn(CURRENT_ABILITY_FRAGMENT_COVERAGE, generated.coverage)
        self.assertEqual(trigger.template_id, generated.provenance["template_id"])
        self.assertIn(PSYCHIC_BATTLE_CAPABILITY, generated.capability_dependencies)
        self.assertIn("target.revalidate_resolution", generated.capability_dependencies)
        self.assertIn("library.top.reveal_each_player_result", generated.capability_dependencies)
        self.assertLessEqual(set(PSYCHIC_BATTLE_CAPS), set(generated.capability_dependencies))

    def test_reveal_change_requires_whole_source_and_version(self) -> None:
        from dataclasses import replace
        from quorune.card_programs.admission import program_has_declared_complete_source_admission
        from quorune.card_programs.binding import bind_semantic_program_runtime

        record = self.db.lookup("Psychic Battle")
        registry = self.reg_with_caps
        program, = generated_programs(self.db, record, trust_level="trusted",
                                      capability_registry=registry, capability_profile="commander_review")
        self.assertTrue(program_has_declared_complete_source_admission(program))

        def strict(candidate):
            return bind_semantic_program_runtime(
                candidate, capability_registry=registry, profile="commander_review",
            )["strict"]

        self.assertTrue(strict(program))
        for key in ("requires_complete_card_program", "card_program_admission"):
            altered = {k: v for k, v in program.provenance.items() if k != key}
            self.assertFalse(strict(replace(program, provenance=altered)))
        proof = {**program.provenance["card_program_admission"], "material_residual_count": 1}
        self.assertFalse(strict(replace(program, provenance={**program.provenance, "card_program_admission": proof})))
        for value in (True, 0, 2):
            self.assertFalse(strict(replace(program, effects=[{**program.effects[0], "greatest_reveal_change": value}])))

    def test_flightrotation_generated_activation_and_trigger_are_distinct(self) -> None:
        from quorune.compiler.fixed_resolution_characteristic_queries import ATTACKING_FLYERS
        from quorune.replacement.immutable import thaw_value
        from quorune.rules.directional_control import donation_choice, flying_declaration_condition

        record = self.db.lookup("Inniaz, the Gale Force", fuzzy=False)
        opts = dict(capability_registry=self.reg_with_caps, capability_profile="commander_review")
        face, = compile_oracle_card(record, **opts).faces
        flying, activation, trigger = face.nodes
        self.assertTrue(all(node.lowerable and node.exact for node in face.nodes))
        self.assertEqual(flying.template_id, "printed-keyword-list-v1")
        self.assertEqual(activation.template_id, "attacking-flyers-fixed-pump-v1")
        self.assertEqual(trigger.template_id, "fixed-typed-effect-public-attack-trigger-v1")
        self.assertEqual(activation.cost["text"], "{2}{W/U}")
        self.assertFalse(activation.cost["tap_source"])
        self.assertEqual(len(activation.cost["mana_cost_options"]), 2)
        self.assertIsNone(activation.target_schema)
        self.assertIsNone(trigger.target_schema)
        self.assertEqual(thaw_value(activation.effects[0]), {
            "op": "modify_all_matching_permanents_until_end_of_turn",
            "predicate": ATTACKING_FLYERS.to_dict(), "power": 1, "toughness": 1,
        })
        self.assertEqual(thaw_value(trigger.effects[0]), donation_choice())
        self.assertEqual(thaw_value(trigger.event_condition), flying_declaration_condition())
        self.assertNotIn(INNIAZ_CAPABILITY, activation.capability_dependencies)
        self.assertIn("activation.mana_cost.fixed_complex", activation.capability_dependencies)
        self.assertTrue(set(INNIAZ_CAPS) <= set(trigger.capability_dependencies))
        self.assertFalse({"continuous.control.permanent_exchange", "continuous.control.directional_nonland_rotation"}
                         & set(trigger.capability_dependencies))
        programs = generated_programs(self.db, record, **opts)
        self.assertEqual(len(programs), 3)
        pump, = (p for p in programs if p.event == "activate")
        attack, = (p for p in programs if p.event == "creature.attacks")
        self.assertEqual(len(pump.handlers), 1)
        self.assertEqual(pump.handlers[0]["handler_id"], "activation.catalog.pinned.v1")
        self.assertEqual(thaw_value(attack.effects[0]), donation_choice())

    def test_flightrotation_paid_snapshot_shape_denies_trigger_and_price_drift(self) -> None:
        from dataclasses import replace
        from quorune.replacement.immutable import thaw_value
        from quorune.rules.fixed_resolution_characteristic_shapes import (
            fixed_resolution_characteristics_runtime_dependencies as dependencies,
        )

        record = self.db.lookup("Inniaz, the Gale Force", fuzzy=False)
        programs = generated_programs(self.db, record, capability_registry=self.reg_with_caps,
                                      capability_profile="commander_review")
        pump, = (p for p in programs if p.event == "activate")
        from quorune.compiler.resolution_characteristic_program_closure import is_closed_resolution_characteristic_program

        self.assertTrue(is_closed_resolution_characteristic_program(pump))
        self.assertIn("activation.mana_cost.fixed_complex", dependencies(pump))
        effect = thaw_value(pump.effects[0])
        cost = thaw_value(pump.cost_schema)
        options = cost["mana_cost_options"]
        for changed in (
            dict(event="creature.attacks"), dict(handlers=()), dict(cost_schema=None),
            dict(cost_schema={**cost, "text": "{2}{W}"}),
            dict(cost_schema={**cost, "mana_cost_options": options[:1]}),
            dict(cost_schema={**cost, "tap_source": True}),
            dict(cost_schema={**cost, "unreviewed": False}),
            dict(cost_schema={**cost, "mana": {**cost["mana"], "GENERIC": 1}}),
            dict(effects=({**effect, "power": True},)),
            dict(effects=({**effect, "toughness": 2},)),
            dict(effects=({**effect, "predicate": {**effect["predicate"], "controller": "$controller"}},)),
            dict(effects=({**effect, "keywords": ["Flying"]},)),
        ):
            with self.assertRaises(ValueError):
                dependencies(replace(pump, **changed))

    def test_p2_wire_sa_16_preserves_exact_nodes_untouched(self) -> None:
        from quorune.card_programs.binding import bind_semantic_program_runtime

        record = self.db.lookup("Planeswalker's Mischief")
        options = dict(capability_registry=self.reg_with_caps, capability_profile="commander_review")
        face, = compile_oracle_card(record, **options).faces
        node, = face.nodes
        self.assertEqual(("front:n1", "activated_ability", "battlefield", record.oracle_text),
                         (node.node_id, node.kind, node.active_zone, node.text))
        self.assertTrue(node.exact and node.lowerable)
        self.assertEqual("random-hand-exile-free-cast-return-v1", node.template_id)
        self.assertTrue(set(PLANESWALKERS_MISCHIEF_CAPS) <= set(node.capability_dependencies))
        self.assertNotIn("hand.look.random_target_player", node.capability_dependencies)
        instruction, = node.effects
        self.assertEqual("reveal_random_hand_exile_cast", instruction["op"])
        activation, = [program for program in generated_programs(self.db, record, trust_level="trusted", **options)
                       if program.event == "activate" and PLANESWALKERS_MISCHIEF_CAPABILITY in program.capability_dependencies]
        self.assertEqual("battlefield", activation.active_zone)
        self.assertFalse(activation.requires_arbiter)
        self.assertEqual(node.template_id, activation.provenance["template_id"])
        self.assertTrue(bind_semantic_program_runtime(
            activation, capability_registry=self.reg_with_caps, profile="commander_review",
        )["strict"])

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
                reg_missing = registry_without_cap(_DEFAULT_REGISTRY_PATH, cap_id)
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
        # Rightward helper order. In this 3-player game p2 has no nonlands: p1 gains nothing, p2 gets from p3, p3 gets from p1.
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

    def test_flightrotation_physical_order_is_independent_of_turn_direction(self) -> None:
        # This historical helper takes a rightward ring. The game seating list is leftward.
        seats = ("A", "B", "C", "D")
        rightward = (seats[0], *reversed(seats[1:]))
        objects = {p: [{"object_id": p.lower(), "type_line": "Artifact"}] for p in seats}
        chosen = {p: p.lower() for p in seats}
        result = resolve_inniaz_control_rotation(rightward, objects, chosen)
        self.assertEqual(set(result.transfers), {
            ("d", "D", "A"), ("a", "A", "B"), ("b", "B", "C"), ("c", "C", "D"),
        })
        self.assertEqual(len(result.transfers), 4)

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
