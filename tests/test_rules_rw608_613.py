"""Audit and regression tests for CR 608.2d, 608.2f, 613.1, 613.5, 700.2e, and 700.7.

Each test exercises current engine owner behavior (positive, negative, and
interaction cases) and pins exact fail-closed boundaries for the six rules
retained as honestly ``blocked`` pending broader architectural work.
"""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from quorune.compiler.modal_templates import (
    FIXED_NONREPEATING_MODAL_MECHANIC,
    FixedNonrepeatingModalTemplate,
)
from quorune.continuous_effect_model import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectOrigin,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from quorune.continuous_effects import (
    CharacteristicState,
    evaluate_continuous_effects,
    order_continuous_effects,
)
from quorune.delayed_object_actions import (
    apply_delayed_object_action,
    collect_target_death_return,
)
from quorune.delayed_object_model import (
    RESOLVE_OBJECT_ACTION,
    SCHEDULE_OBJECT_ACTION,
    TARGET_DEATH_RETURN_CONDITION,
    TARGET_DEATH_RETURN_EVENT,
    target_death_return_effect,
)
from quorune.delayed_triggers import materialize_delayed_trigger
from quorune.errors import GameRuleError
from quorune.model import DelayedTrigger
from quorune.object_predicate import ObjectQuerySpec
from quorune.rules.experience_target_death import (
    EVENT as EXPERIENCE_EVENT,
    IDENTITY as EXPERIENCE_IDENTITY,
    collect_experience_death,
)
from quorune.rules.modal_selection import canonical_modes
from quorune.rules.source_references import source_self_permanent_type
from quorune.selection.apnap import (
    ActionProcessingDeclaration,
    AffectedActionSubject,
    MultiObjectProcessingMode,
    declare_action_processing,
    resolve_relative_action_order,
)
from quorune.semantic_choices.engine_coordination import (
    build_untargeted_distribution_choice,
    validate_untargeted_distribution,
)
from quorune.semantic_choices.model import SemanticChoiceError


class Rw608613RuleTests(unittest.TestCase):
    # ------------------------------------------------------------------
    # CR 608.2d — untargeted distribution helper legality & boundaries
    # ------------------------------------------------------------------
    def test_rw608_2d_untargeted_distribution_enforces_minimum_one_and_caps(self) -> None:
        choice = build_untargeted_distribution_choice(
            "damage_split",
            total=5,
            legal_recipients=("r3", "r1", "r2"),
            exact_total=True,
            minimum_each=1,
            recipient_limits={"r1": 2, "r2": 2, "r3": 0},
        )
        self.assertIsNotNone(choice)
        assert choice is not None
        self.assertEqual(("r1", "r2"), choice.legal_refs)
        self.assertEqual(4, choice.exact_total)
        self.assertEqual(1, choice.minimum_each)

        accepted = validate_untargeted_distribution(
            {"r2": 2, "r1": 2},
            total=5,
            legal_recipients=("r3", "r1", "r2"),
            exact_total=True,
            minimum_each=1,
            recipient_limits={"r1": 2, "r2": 2, "r3": 0},
        )
        self.assertEqual({"r1": 2, "r2": 2}, accepted)
        self.assertEqual(["r1", "r2"], list(accepted.keys()))

        for bad in (
            {"r1": 3, "r2": 1},          # exceeds r1 cap
            {"r1": 2, "r2": 2, "r3": 0}, # zero share violates min-1
            {"r1": True, "r2": 3},       # bool rejected
            {"r1": 2.0, "r2": 2},        # float rejected
            {"r1": 2, "r2": 1},          # wrong exact total
            {"other": 4},                # illegal recipient
        ):
            with self.subTest(bad=bad), self.assertRaises(SemanticChoiceError):
                validate_untargeted_distribution(
                    bad,
                    total=5,
                    legal_recipients=("r3", "r1", "r2"),
                    exact_total=True,
                    minimum_each=1,
                    recipient_limits={"r1": 2, "r2": 2, "r3": 0},
                )

    def test_rw608_2d_untargeted_distribution_impossible_total_accepts_only_empty(self) -> None:
        self.assertIsNone(
            build_untargeted_distribution_choice("split", total=0, legal_recipients=("a",))
        )
        self.assertIsNone(
            build_untargeted_distribution_choice("split", total=3, legal_recipients=())
        )
        self.assertEqual({}, validate_untargeted_distribution({}, total=3, legal_recipients=()))
        with self.assertRaises(SemanticChoiceError):
            validate_untargeted_distribution({"a": 1}, total=0, legal_recipients=("a",))

    # ------------------------------------------------------------------
    # CR 608.2f — processing declarations & APNAP + controller ordering
    # ------------------------------------------------------------------
    def test_rw608_2f_processing_mode_defaults_simultaneous_and_validates_individual(self) -> None:
        default_decl = declare_action_processing({"op": "destroy"})
        self.assertEqual(MultiObjectProcessingMode.SIMULTANEOUS, default_decl.mode)
        self.assertIsNone(default_decl.non_simultaneous_reason)

        ind_decl = declare_action_processing(
            {
                "op": "exile_top",
                "processing_mode": "individual",
                "non_simultaneous_reason": "Each target exiles the current top card separately",
            }
        )
        self.assertEqual(ind_decl, ActionProcessingDeclaration.from_dict(ind_decl.to_dict()))

        for bad in (
            {"processing_mode": "individual"},
            {"processing_mode": "individual", "non_simultaneous_reason": "  "},
            {"processing_mode": "simultaneous", "non_simultaneous_reason": "invalid"},
            {"processing_mode": "unknown"},
        ):
            with self.subTest(bad=bad), self.assertRaises(GameRuleError):
                declare_action_processing(bad)

    def test_rw608_2f_apnap_primary_and_controller_secondary_skips_eliminated(self) -> None:
        subjects = (
            AffectedActionSubject(ref="c_a1", affected_player="A", kind="object"),
            AffectedActionSubject(ref="p_b", affected_player="B", kind="player"),
            AffectedActionSubject(ref="c_d", affected_player="D", kind="object"),
            AffectedActionSubject(ref="c_b", affected_player="B", kind="object"),
            AffectedActionSubject(ref="c_a2", affected_player="A", kind="object"),
        )
        ordered = resolve_relative_action_order(
            subjects,
            apnap_order=("B", "C", "A"),  # D eliminated; C has no subjects
            controller_orders={"B": ("c_b", "p_b"), "A": ("c_a2", "c_a1")},
        )
        self.assertEqual(
            ("c_b", "p_b", "c_a2", "c_a1"),
            tuple(item.ref for item in ordered),
        )
        with self.assertRaises(GameRuleError):
            resolve_relative_action_order(
                subjects,
                apnap_order=("B", "C", "A"),
                controller_orders={"B": ("c_b", "c_b")},
            )

    # ------------------------------------------------------------------
    # CR 613.1 & 613.5 — layers 1-7 from actual/copiable object & reeval
    # ------------------------------------------------------------------
    def test_rw613_1_base_object_through_layers_and_copiable_snapshot(self) -> None:
        base = CharacteristicState(
            name="Printed",
            controller="A",
            card_types={"Artifact"},
            colors=set(),
        )
        copy_eff = ContinuousEffect(
            "copy", "s1", Layer.COPY, "1a", 10,
            (ContinuousOperation("copy_values", {
                "name": "Clone", "card_types": ["Artifact", "Creature"],
                "colors": ["U"], "power": 2, "toughness": 2,
            }),),
        )
        control_eff = ContinuousEffect(
            "control", "s2", Layer.CONTROL, "2", 9,
            (ContinuousOperation("set_controller", "B"),),
        )
        type_eff = ContinuousEffect(
            "type", "s3", Layer.TYPE, "4", 8,
            (ContinuousOperation("add_types", ("Golem",), field="subtypes"),),
            applies=ObjectQuerySpec(controller="B"),
        )
        color_eff = ContinuousEffect(
            "color", "s4", Layer.COLOR, "5", 7,
            (ContinuousOperation("set_colors", ("W",)),),
            applies=ObjectQuerySpec(subtypes_all=("golem",)),
        )
        ability_eff = ContinuousEffect(
            "ability", "s5", Layer.ABILITY, "6", 6,
            (ContinuousOperation("add_ability", "Vigilance"),),
            applies=ObjectQuerySpec(colors_all=("W",)),
        )
        pt_eff = ContinuousEffect(
            "boost", "s6", Layer.POWER_TOUGHNESS, "7c", 5,
            (ContinuousOperation("modify_power_toughness", (1, 2)),),
            applies=ObjectQuerySpec(types_all=("creature",), colors_all=("W",)),
        )
        result = evaluate_continuous_effects(
            base, (pt_eff, ability_eff, color_eff, type_eff, control_eff, copy_eff)
        )
        self.assertEqual(
            ("copy", "control", "type", "color", "ability", "boost"),
            result.applied_effects,
        )
        self.assertEqual((), result.dependency_cycles)
        chars = result.characteristics
        self.assertEqual("B", chars["controller"])
        self.assertEqual(["Golem"], chars["subtypes"])
        self.assertEqual(["W"], chars["colors"])
        self.assertEqual(["Vigilance"], chars["abilities"])
        self.assertEqual((3, 4), (chars["power"], chars["toughness"]))
        # Copiable values stop at layer 1 (CR 613.2c / 613.1a).
        copiable = chars["copiable_values"]
        self.assertEqual("A", copiable["controller"])
        self.assertEqual(["U"], copiable["colors"])
        self.assertEqual([], copiable["subtypes"])
        self.assertEqual((2, 2), (copiable["power"], copiable["toughness"]))

    def test_rw613_5_instant_reevaluation_and_explicit_dependency_only_boundary(self) -> None:
        identity = ContinuousObjectIdentity("obj", "obj@1")
        paint_white = ContinuousEffect(
            "paint", "src_paint", Layer.COLOR, "5", 1,
            (ContinuousOperation("set_colors", ("W",)),),
            duration=ContinuousEffectDuration.WHILE_SOURCE_PRESENT,
            source_present=True,
        )
        anthem = ContinuousEffect(
            "anthem", "src_anthem", Layer.POWER_TOUGHNESS, "7c", 2,
            (ContinuousOperation("modify_power_toughness", (1, 1)),),
            origin=ContinuousEffectOrigin.STATIC_ABILITY,
            applies=ObjectQuerySpec(colors_all=("W",)),
        )
        base = CharacteristicState("Bear", controller="A", card_types={"Creature"}, power=2, toughness=2)

        with_paint = evaluate_continuous_effects(base, (paint_white, anthem), context=identity.to_dict())
        self.assertEqual((3, 3), (with_paint.characteristics["power"], with_paint.characteristics["toughness"]))

        without_paint = evaluate_continuous_effects(
            CharacteristicState("Bear", controller="A", card_types={"Creature"}, power=2, toughness=2),
            (ContinuousEffect(
                "paint", "src_paint", Layer.COLOR, "5", 1,
                (ContinuousOperation("set_colors", ("W",)),),
                duration=ContinuousEffectDuration.WHILE_SOURCE_PRESENT,
                source_present=False,
            ), anthem),
            context=identity.to_dict(),
        )
        self.assertEqual((2, 2), (without_paint.characteristics["power"], without_paint.characteristics["toughness"]))
        self.assertIn("paint", without_paint.inapplicable_effects)
        self.assertIn("anthem", without_paint.inapplicable_effects)

        # Boundary: same-layer ordering without explicit depends_on uses timestamps;
        # arbitrary non-keyword/non-type dependency inference is not automatic.
        set_red = ContinuousEffect("set_red", "s1", Layer.COLOR, "5", 1, (ContinuousOperation("set_colors", ("R",)),))
        set_blue = ContinuousEffect("set_blue", "s2", Layer.COLOR, "5", 2, (ContinuousOperation("set_colors", ("U",)),))
        ordered, cycles = order_continuous_effects((set_blue, set_red))
        self.assertEqual(["set_red", "set_blue"], [e.effect_id for e in ordered])
        self.assertEqual([], cycles)

    # ------------------------------------------------------------------
    # CR 700.2e — modal schema rejects undeclared delegation fields
    # ------------------------------------------------------------------
    def test_rw700_2e_canonical_modes_and_template_reject_delegated_chooser_field(self) -> None:
        schema = {
            "mode_count": 1,
            "min_modes": 1,
            "max_modes": 1,
            "modes": {
                "mode_1": {"groups": [], "effects": [{"op": "draw", "amount": 1}], "mechanics": ["m"]},
                "mode_2": {"groups": [], "effects": [{"op": "gain_life", "amount": 2}], "mechanics": ["m"]},
            },
        }
        self.assertEqual(("mode_2",), canonical_modes(schema, ["mode_2"]))
        with self.assertRaises(ValueError):
            canonical_modes(schema, [])
        with self.assertRaises(ValueError):
            canonical_modes(schema, ["mode_1", "mode_2"])
        with self.assertRaises(ValueError):
            canonical_modes(schema, ["mode_9"])

        # FixedNonrepeatingModalTemplate fails closed if an unexpected mode_chooser
        # field is injected into its schema.
        delegated_schema = {**schema, "mode_chooser": "opponent"}
        with self.assertRaises(ValueError):
            FixedNonrepeatingModalTemplate(
                component_template_ids=("t1", "t2"),
                minimum_modes=1,
                maximum_modes=1,
                context_prefix="",
                _target_schema=delegated_schema,
                mechanic_ids=(FIXED_NONREPEATING_MODAL_MECHANIC,),
            )

    # ------------------------------------------------------------------
    # CR 700.7 — identity tracking persists across characteristic changes
    # ------------------------------------------------------------------
    def test_rw700_7_delayed_object_action_ignores_type_subtype_and_color_changes(self) -> None:
        # Start as a creature; mutate all characteristics without changing
        # logical_object_id. Delayed destroy must still hit the same object.
        card = SimpleNamespace(
            object_id="perm-1",
            ref="PERM1",
            logical_object_id="perm-1@3",
            zone="battlefield",
            controller="B",
            phased_out=False,
            card_types={"Enchantment"},  # no longer a creature
            subtypes=set(),
            colors={"W"},
        )
        host = SimpleNamespace(
            state=SimpleNamespace(cards={"perm-1": card}, turn_sequence=5, delayed_triggers=[]),
            _next_ref=Mock(return_value="DT-700-7"),
            _stable_runtime_id=Mock(return_value="delayed:7007"),
            _log=Mock(),
            apply_effect=Mock(),
        )
        schedule_effect = {
            "op": SCHEDULE_OBJECT_ACTION,
            "schema_version": 1,
            "object": {"reference": "PERM1", "logical_object_id": "perm-1@3"},
            "action": "destroy",
            "timing": "next_end_step",
            "_runtime_source": {
                "object_id": "src-1",
                "logical_object_id": "src-1@1",
                "card_ref": "SRC1",
                "stack_ref": "S-700-7",
            },
        }
        self.assertEqual(
            "DT-700-7",
            apply_delayed_object_action(
                host, schedule_effect, actor="A", operation=SCHEDULE_OBJECT_ACTION, reason="CR 700.7 schedule"
            ),
        )
        trigger = DelayedTrigger.from_dict(host.state.delayed_triggers[0].to_dict())
        item = materialize_delayed_trigger(trigger, ref="S-DT-700-7", stack_id="stack:7007", visibility=("A", "B"))
        future = item.context["dynamic_effects"][0]

        apply_delayed_object_action(
            host, future, actor="A", operation=RESOLVE_OBJECT_ACTION, reason="CR 700.7 resolve"
        )
        host.apply_effect.assert_called_once_with(
            {"op": "destroy", "card": "PERM1", "reason": "CR 700.7 resolve"}, actor="A"
        )

        # Negative (CR 400.7): new zone incarnation must NOT match.
        host.apply_effect.reset_mock()
        card.logical_object_id = "perm-1@4"
        apply_delayed_object_action(
            host, future, actor="A", operation=RESOLVE_OBJECT_ACTION, reason="CR 700.7 blink"
        )
        host.apply_effect.assert_not_called()

    def test_rw700_7_watched_death_and_experience_triggers_match_identity_not_types(self) -> None:
        watched = ContinuousObjectIdentity("obj-9", "obj-9@2")
        exp_trigger = DelayedTrigger(
            trigger_id="dt:exp",
            ref="DT-EXP",
            controller="A",
            label="Gain experience",
            event_kind=EXPERIENCE_EVENT,
            condition={EXPERIENCE_IDENTITY: watched.to_dict()},
            stack_template={},
            source_object_id="src",
            source_logical_object_id="src@1",
            referred_object_ids=[watched.object_id],
            once=True,
            created_turn_sequence=2,
            expires_turn_sequence=2,
            active=True,
        )
        ret_trigger = DelayedTrigger(
            trigger_id="dt:ret",
            ref="DT-RET",
            controller="A",
            label="Return card",
            event_kind=TARGET_DEATH_RETURN_EVENT,
            condition={TARGET_DEATH_RETURN_CONDITION: watched.to_dict()},
            stack_template={},
            source_object_id="src",
            source_logical_object_id="src@1",
            referred_object_ids=[watched.object_id],
            once=True,
            created_turn_sequence=2,
            expires_turn_sequence=2,
            active=True,
        )
        host = SimpleNamespace(
            state=SimpleNamespace(turn_sequence=2, delayed_triggers=[exp_trigger, ret_trigger], stack=[]),
            active_seats=("A", "B"),
            seats=("A", "B"),
            _next_ref=Mock(side_effect=["S-1", "S-2"]),
            _stable_runtime_id=Mock(side_effect=["id-1", "id-2"]),
        )
        # Departing object is now an Artifact (not Creature); identity still matches!
        occurrence = SimpleNamespace(
            object_id="obj-9",
            previous_logical_object_id="obj-9@2",
            current_logical_object_id="obj-9@3",
            origin="battlefield",
            destination="graveyard",
            owner="A",
            card_object=True,
            token=False,
            composition=None,
            types=("artifact",),
        )
        pending_exp: list = []
        collect_experience_death(host, occurrence, pending_exp)
        self.assertEqual(1, len(pending_exp))

        pending_ret: list = []
        collect_target_death_return(host, occurrence, (), pending_ret)
        self.assertEqual(1, len(pending_ret))
        self.assertFalse(ret_trigger.active)
        self.assertEqual(
            "resolve_fixed_object_action",
            pending_ret[0].context["dynamic_effects"][0]["op"],
        )
        # Ensure compiled helper shape remains consistent.
        self.assertEqual("schedule_fixed_object_action", target_death_return_effect()["op"])

        # Compile-time descriptor mapping resolves permanent type without becoming a predicate.
        self.assertEqual("creature", source_self_permanent_type("this creature"))
        self.assertEqual("enchantment", source_self_permanent_type("this Aura"))
        self.assertEqual("artifact", source_self_permanent_type("this Vehicle"))
        self.assertIsNone(source_self_permanent_type("this nonexistent"))


if __name__ == "__main__":
    unittest.main()
