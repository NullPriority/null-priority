from __future__ import annotations

import scenario_protocol_fixture as scenario
import copy
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import load_assets, make_rules_fixture_session
from common import minimal_card_record
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardRecord
from quorune.attachments import attach_objects
from quorune.compiler.continuous_templates import (
    controlled_characteristic_until_end_of_turn_effect,
    controlled_creature_fixed_modifier,
    controlled_creature_until_end_of_turn_effect,
    fixed_power_toughness_anthem_handler,
)
from quorune.compiler.fixed_public_characteristic_sets import (
    FIXED_PUBLIC_CHARACTERISTIC_SET_TEMPLATE_ID,
    fixed_public_characteristic_set_effect_template,
)
from quorune.compiler.fixed_resolution_characteristic_queries import (
    fixed_resolution_characteristic_query_is_closed,
)
from quorune.compiler.dependency_gate import DependencyGate
from quorune.characteristic_evaluation import (
    evaluate_card_characteristics,
    type_parts,
)
from quorune.continuous_effect_state import (
    expire_end_of_turn_continuous_effects,
)
from quorune.continuous_effects import (
    CharacteristicState,
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectError,
    ContinuousEffectOrigin,
    ContinuousEffectRelation,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
    evaluate_continuous_effects,
)
from quorune.model import CardInstance, CombatState, GameState, StackItem
from quorune.object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.projection import StateProjector
from quorune.record import checkpoint_envelope, replay_record
from quorune.rules.capabilities import (
    capability_dependencies_for_node,
    load_default_capability_registry,
)
from quorune.semantic_runtime import (
    ContinuousEffectSourceContext,
    FixedQueryPowerToughnessAnthemHandler,
    SemanticSourceContext,
    SemanticNodeError,
    default_semantic_interpreter,
)
from quorune.semantic_runtime.intents import (
    SetCardDesignationIntent,
)
from quorune.semantics import SemanticProgram
from native_database_fixture import native_database_teardown
from common import assert_saved_fixture_replay
from fixture_db_support import attach_fixture_db_deck


def activated_characteristic_card(text: str) -> CardRecord:
    return minimal_card_record(
        oracle_id="00000000-0000-4000-8000-000000611200",
        name="Activated Characteristic Fixture",
        mana_cost="{2}",
        mana_value=2.0,
        type_line="Artifact Creature — Test",
        oracle_text=text,
        power="2",
        toughness="2",
    )


def characteristic_card(
    text: str,
    *,
    type_line: str,
    name: str,
    oracle_suffix: int,
) -> CardRecord:
    creature = "Creature" in type_line
    return minimal_card_record(
        oracle_id=f"00000000-0000-4000-8000-{oracle_suffix:012d}",
        name=name,
        mana_cost="{2}",
        mana_value=2.0,
        type_line=type_line,
        oracle_text=text,
        power="2" if creature else None,
        toughness="2" if creature else None,
        loyalty="4" if "Planeswalker" in type_line else None,
        colors=("G",),
        color_identity=("G",),
    )


def locked_effect(
    *identities: ContinuousObjectIdentity,
) -> ContinuousEffect:
    return ContinuousEffect(
        effect_id="CE1",
        source_id="S1",
        layer=Layer.POWER_TOUGHNESS,
        sublayer="7c",
        timestamp=1,
        operations=(
            ContinuousOperation("modify_power_toughness", [2, 2]),
        ),
        origin=ContinuousEffectOrigin.RESOLUTION,
        duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        applies=ObjectQuerySpec(zones=("battlefield",)),
        locked_objects=identities,
    )


def trace_native_layer_evaluation(native):
    name = "evaluate_scoped_layers"
    return patch.object(native, name, wraps=getattr(native, name))


class ContinuousEffectModelTests(unittest.TestCase):
    def test_prepared_recipients_follow_object_and_incarnation(self):
        from quorune import continuous_effects as owner

        native = owner._quorune_rules_native
        if native is None:
            self.skipTest("Scoped native continuous layers are unavailable")
        old = ContinuousObjectIdentity("permanent", "old")
        new = ContinuousObjectIdentity("permanent", "new")
        effects = (
            locked_effect(old),
            ContinuousEffect(
                "source-only", "permanent", Layer.POWER_TOUGHNESS, "7c", 2,
                (ContinuousOperation("modify_power_toughness", [1, 1]),),
                origin=ContinuousEffectOrigin.STATIC_ABILITY,
                relation=ContinuousEffectRelation.SOURCE_OBJECT,
                related_object=new,
            ),
        )
        cases = ((old, 4, ("CE1",)), (new, 3, ("source-only",)),
                 (ContinuousObjectIdentity("other", "old"), 2, ()), (old, 4, ("CE1",)))

        def read(identity):
            state = CharacteristicState(
                "Synthetic", card_types={"Creature"}, abilities=["Flying"], power=2, toughness=2,
            )
            result = evaluate_continuous_effects(state, effects, context={
                "zone": "battlefield", "object_id": identity.object_id, "logical_object_id": identity.logical_object_id,
            })
            self.assertIs(type(state.abilities), list)
            state.abilities.append("Fixture mutation")
            self.assertEqual(["Flying"], result.characteristics["abilities"])
            return result

        with trace_native_layer_evaluation(native) as evaluate:
            actual = [read(identity) for identity, _, _ in cases]
        self.assertEqual(len(cases), evaluate.call_count)
        self.assertTrue(all(call.kwargs == {"immutable_output": True, "effect_ids": True}
                            for call in evaluate.call_args_list))
        arguments = evaluate.call_args_list[0].args
        layer_input, *remaining = arguments
        self.assertIs(type(layer_input), tuple)
        first_wire, hit = native.evaluate_scoped_layers(*arguments)
        self.assertTrue(hit)

        legacy_input = {
            "card_types": ("Creature",), "subtypes": (), "supertypes": (), "colors": (),
            "pt": (2, 2), "mana_value": 0, "fragments": (), "fragment_removals": {},
            "zone": "battlefield", "context_owner": None, "context_controller": "",
            "controller": None, "name": "Synthetic", "text": "", "executable_text": "",
            "abilities": ("Flying",), "reference": "unrepresented", "phased_out": False, "token": False,
        }
        legacy_wire, shared_cache_hit = native.evaluate_scoped_layers(legacy_input, *remaining)
        self.assertTrue(shared_cache_hit)
        self.assertEqual(first_wire, legacy_wire)

        class DerivedTerm(str):
            pass

        for term in ("Créature", "Creature\n", DerivedTerm("Creature")):
            with self.subTest(term=term), self.assertRaises(TypeError):
                _, *groups = layer_input
                wrong_categories = ({term}, set(), set(), set())
                native.evaluate_scoped_layers((wrong_categories, *groups), *remaining)

        def freeze_output(value):
            if isinstance(value, (tuple, list)):
                return tuple(freeze_output(item) for item in value)
            return value

        def assert_immutable_output(value):
            if type(value) is tuple:
                for item in value:
                    assert_immutable_output(item)
            else:
                self.assertIn(type(value), (str, int, bool, type(None)))

        shared_wire, hit = native.evaluate_scoped_layers(*arguments, immutable_output=True)
        self.assertTrue(hit)
        assert_immutable_output(shared_wire)
        self.assertEqual(freeze_output(first_wire), shared_wire)
        engine_wire, hit = native.evaluate_scoped_layers(*arguments, immutable_output=True, effect_ids=True)
        self.assertTrue(hit)
        self.assertEqual((("CE1",), ("source-only",), ()), engine_wire[3])
        self.assertIs(engine_wire, native.evaluate_scoped_layers(
            *arguments, immutable_output=True, effect_ids=True,
        )[0])
        second_shared_wire, hit = native.evaluate_scoped_layers(legacy_input, *remaining, immutable_output=True)
        self.assertTrue(hit)
        self.assertIs(shared_wire, second_shared_wire)

        from quorune.continuous_native import _vocabulary

        _, program, recipient, _, legacy, track_temporary = arguments
        fresh_vocabulary = _vocabulary.__wrapped__()
        fresh_args = (layer_input, program, recipient, fresh_vocabulary, legacy, track_temporary)
        one_use_wire, hit = native.evaluate_scoped_layers(*fresh_args, immutable_output=True)
        self.assertFalse(hit)
        first_reused_wire, hit = native.evaluate_scoped_layers(*fresh_args, immutable_output=True)
        self.assertTrue(hit)
        self.assertEqual(one_use_wire, first_reused_wire)
        self.assertIsNot(one_use_wire, first_reused_wire)
        self.assertIs(first_reused_wire, native.evaluate_scoped_layers(*fresh_args, immutable_output=True)[0])

        other_wire, hit = native.evaluate_scoped_layers(
            *evaluate.call_args_list[1].args, immutable_output=True,
        )
        self.assertTrue(hit)
        self.assertIsNot(shared_wire, other_wire)

        first_wire[0][0].append("Fixture cache mutation")
        first_wire[6][4].append("Fixture ability mutation")
        next_wire, hit = native.evaluate_scoped_layers(*arguments)
        self.assertTrue(hit)
        self.assertEqual(freeze_output(next_wire), shared_wire)
        with patch("quorune.continuous_native.evaluate_static_layers", return_value=None):
            self.assertEqual([read(identity) for identity, _, _ in cases], actual)
        for result, (_, power, applied) in zip(actual, cases, strict=True):
            self.assertEqual(power, result.characteristics["power"])
            self.assertEqual(applied, result.applied_effects)

    def test_native_layer_wire_reuses_effect_ids_across_recipient_rows_until_purge(self):
        from sys import getrefcount

        from quorune import continuous_effects as owner
        from quorune.continuous_native import _lower, _vocabulary

        native = owner._quorune_rules_native
        if native is None:
            self.skipTest("Scoped native continuous layers are unavailable")
        selected = ContinuousObjectIdentity("fixture-object", "current")
        program, _, _, _ = _lower.__wrapped__((locked_effect(selected),))
        vocabulary = _vocabulary.__wrapped__()
        layer_input = (
            (("Creature",), (), (), ()),
            ((2, 2), 0),
            ((), None),
            (None, "Synthetic", "", "", ()),
            {"zone": "battlefield"},
        )

        def read(recipient):
            return native.evaluate_scoped_layers(
                layer_input, program, recipient, vocabulary, False, False,
                immutable_output=True, effect_ids=True,
            )

        first, hit = read((selected.object_id, selected.logical_object_id))
        self.assertFalse(hit)
        other, hit = read((selected.object_id, "later"))
        self.assertFalse(hit)
        self.assertEqual((4, 4), first[1])
        self.assertEqual((2, 2), other[1])
        self.assertEqual((("CE1",), (), ()), first[3])
        self.assertEqual(((), ("CE1",), ()), other[3])
        effect_id = first[3][0][0]
        self.assertIs(effect_id, other[3][1][0])

        warm, hit = read((selected.object_id, selected.logical_object_id))
        self.assertTrue(hit)
        self.assertEqual(first, warm)
        self.assertIsNot(first, warm)
        self.assertIs(effect_id, warm[3][0][0])
        self.assertIs(warm, read((selected.object_id, selected.logical_object_id))[0])

        all_rows = getrefcount(effect_id)
        del first, other, warm
        cached = getrefcount(effect_id)
        self.assertEqual(all_rows - 2, cached)
        del vocabulary
        program_only = getrefcount(effect_id)
        self.assertEqual(cached - 1, program_only)
        del program
        self.assertEqual(program_only - 1, getrefcount(effect_id))

    def test_native_layer_fragments_preserve_current_values_and_physical_grants(self):
        from quorune import continuous_effects as owner, continuous_native as adapter
        from quorune.ability_fragments import StaticComponentSpec, ability_fragment_to_dict

        native = owner._quorune_rules_native
        if native is None:
            self.skipTest("Scoped native continuous layers are unavailable")

        first, second = StaticComponentSpec("first"), StaticComponentSpec("second")

        def effect(name, operation, stamp):
            return ContinuousEffect(name, "fixture", Layer.ABILITY, "6", stamp, (operation,))

        passive = effect("keyword", ContinuousOperation("add_ability", "Vigilance"), 1)
        remove = effect("remove", ContinuousOperation("remove_ability_fragment", ability_fragment_to_dict(first)), 2)
        grant = effect("grant", ContinuousOperation("add_ability_fragment", ability_fragment_to_dict(second)), 3)
        clear = effect("clear", ContinuousOperation("remove_all_abilities"), 4)
        cases = (
            ((passive,), [first, first], [first, first]),
            ((passive,), [second, second], [second, second]),
            ((remove,), [first, second, first], [second]),
            ((grant, remove), [first, second, first], [second, second]),
            ((clear,), [first, second], []),
        )

        def read(effects, fragments):
            base = CharacteristicState("Fixture", ability_fragments=list(fragments))
            return evaluate_continuous_effects(base, effects), base

        for effects, fragments, retained in cases:
            with self.subTest(effects=effects):
                with trace_native_layer_evaluation(native) as evaluate, patch.object(
                    adapter, "_fragment_key", wraps=adapter._fragment_key,
                ) as encode_key:
                    result, state = read(effects, fragments)
                evaluate.assert_called_once()
                if grant not in effects:
                    encode_key.assert_not_called()
                with patch("quorune.continuous_native.evaluate_static_layers", return_value=None):
                    reference, _ = read(effects, fragments)
                self.assertEqual(reference, result)
                self.assertEqual(retained, state.ability_fragments)
                state.ability_fragments.clear()
                self.assertEqual([ability_fragment_to_dict(fragment) for fragment in retained],
                                 result.characteristics["ability_fragments"])

    def test_optional_native_layers_preserve_prepared_recipient_scope(self):
        from unittest.mock import patch

        from quorune import continuous_effects as owner
        from quorune.continuous_type_dependencies import TypeEffectOrder
        from quorune.object_predicate import ObjectQuerySpec

        native = owner._quorune_rules_native
        if native is None:
            self.skipTest("Native rules extension is not installed")
        scope = {
            "origin": owner.ContinuousEffectOrigin.STATIC_ABILITY,
            "duration": owner.ContinuousEffectDuration.WHILE_SOURCE_PRESENT,
            "recipient_scope_anchor": "animate",
            "applies": ObjectQuerySpec(
                zones=("battlefield",), types_all=("enchantment",),
                excluded_subtypes=("aura",), controller="A", exclude_ref="source",
            ),
        }
        animate = owner.ContinuousEffect(
            "animate", "source", owner.Layer.TYPE, "4", 1,
            (owner.ContinuousOperation("add_creature_for_enchantment_threshold", 5),), **scope,
        )
        printed = owner.ContinuousEffect(
            "printed", "source", owner.Layer.POWER_TOUGHNESS, "7b", 1,
            (owner.ContinuousOperation("set_power_toughness_to_mana_value"),), **scope,
        )
        def read():
            base = owner.CharacteristicState("Synthetic", card_types={"Enchantment"}, mana_value=4.8, controller="A")
            return owner.evaluate_continuous_effects(base, (printed, animate), type_order=TypeEffectOrder(("animate",), ()))
        with trace_native_layer_evaluation(native) as evaluate:
            actual = read()
        evaluate.assert_called_once()
        with patch("quorune.continuous_native.evaluate_static_layers", return_value=None):
            reference = read()
        self.assertEqual(actual, reference)
        self.assertEqual(actual.applied_effects, ("animate", "printed"))
        self.assertEqual(actual.characteristics["power"], 4)
        self.assertEqual(actual.characteristics["toughness"], 4)

    def test_optional_native_tail_uses_copied_characteristics(self):
        from unittest.mock import patch

        from quorune import continuous_effects as owner
        from quorune.object_predicate import ObjectQuerySpec

        native = owner._quorune_rules_native
        if native is None:
            self.skipTest("Native rules extension is not installed")
        copy = owner.ContinuousEffect(
            "copy", "source", owner.Layer.COPY, "1a", 1,
            (owner.ContinuousOperation("copy_values", {"name": "Copy", "card_types": ["Artifact"]}),),
        )
        color = owner.ContinuousEffect(
            "color", "source", owner.Layer.COLOR, "5", 2,
            (owner.ContinuousOperation("add_colors", ("U",)),),
            applies=ObjectQuerySpec(types_all=("artifact",)),
        )
        def read():
            state = owner.CharacteristicState("Printed", card_types={"Creature"})
            return owner.evaluate_continuous_effects(state, (color, copy))
        with trace_native_layer_evaluation(native) as evaluate:
            actual = read()
        evaluate.assert_called_once()
        with patch("quorune.continuous_native.evaluate_static_layers", return_value=None):
            reference = read()
        self.assertEqual(actual, reference)
        self.assertEqual(actual.applied_effects, ("copy", "color"))
        self.assertEqual(actual.characteristics["colors"], ["U"])
        self.assertEqual(actual.characteristics["copiable_values"]["colors"], [])

    def test_optional_native_layer_uses_earlier_types_before_applying_stats(self):
        from unittest.mock import patch

        from quorune import continuous_effects as owner
        from quorune.object_predicate import ObjectQuerySpec

        native = owner._quorune_rules_native
        if native is None:
            self.skipTest("Native rules extension is not installed")
        types = owner.ContinuousEffect(
            "types", "source", owner.Layer.TYPE, "4", 1,
            (owner.ContinuousOperation("add_types", ("Artifact",)),),
        )
        stats = owner.ContinuousEffect(
            "stats", "source", owner.Layer.POWER_TOUGHNESS, "7c", 1,
            (owner.ContinuousOperation("modify_power_toughness", (1, 2)),),
            applies=ObjectQuerySpec(types_all=("artifact",)),
        )
        def read():
            base = owner.CharacteristicState("Synthetic", card_types={"Creature"}, power=2, toughness=3)
            return owner.evaluate_continuous_effects(base, (stats, types))
        with trace_native_layer_evaluation(native) as evaluate:
            actual = read()
        evaluate.assert_called_once()
        with patch("quorune.continuous_native.evaluate_static_layers", return_value=None):
            reference = read()
        self.assertEqual(actual, reference)
        self.assertEqual(actual.applied_effects, ("types", "stats"))
        self.assertEqual(actual.characteristics["power"], 3)
        self.assertEqual(actual.characteristics["toughness"], 5)

    def test_optional_native_lock_index_tracks_replaced_rows_and_incarnations(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        from quorune import continuous_effect_state as state_effects
        from quorune.continuous_effects import (
            ContinuousEffect, ContinuousEffectDuration, ContinuousEffectOrigin,
            ContinuousObjectIdentity, ContinuousOperation, Layer,
        )

        native = state_effects._quorune_rules_native
        if native is None:
            self.skipTest("Native rules extension is not installed")

        def effect(key, incarnation):
            return ContinuousEffect(
                key, "source", Layer.POWER_TOUGHNESS, "7c", 1,
                (ContinuousOperation("modify_power_toughness", (1, 0)),),
                origin=ContinuousEffectOrigin.RESOLUTION,
                duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                locked_objects=(ContinuousObjectIdentity("target", incarnation),),
            )

        first, second = effect("first", "old"), effect("second", "old")
        returned = effect("returned", "new")
        state = SimpleNamespace(continuous_effects=[first, second])
        target = SimpleNamespace(object_id="target", logical_object_id="old")
        with patch.object(native, "LockedEffects", wraps=native.LockedEffects) as compile_locks:
            self.assertEqual(state_effects.active_resolution_effects(state, target), (first, second))
            self.assertEqual(state_effects.active_resolution_effects(state, target), (first, second))
            compile_locks.assert_called_once()
            state.continuous_effects.reverse()
            self.assertEqual(state_effects.active_resolution_effects(state, target), (second, first))
            state.continuous_effects[0] = returned
            self.assertEqual(state_effects.active_resolution_effects(state, target), (first,))
            target.logical_object_id = "new"
            self.assertEqual(state_effects.active_resolution_effects(state, target), (returned,))
        self.assertEqual(compile_locks.call_count, 3)

    def test_copy_projection_keeps_order_incarnation_and_noncopy_duration_checks(self):
        from types import SimpleNamespace
        from quorune import continuous_effect_state as state_effects
        from quorune import control_effects
        from quorune.source_continuity import SourceContinuitySnapshot

        identity = ContinuousObjectIdentity("object", "incarnation")
        target = SimpleNamespace(object_id=identity.object_id, logical_object_id=identity.logical_object_id)
        late = locked_effect(identity)
        first = replace(
            late, effect_id="first copy", layer=Layer.COPY, sublayer="1a",
            operations=(ContinuousOperation("copy_values", {"name": "Synthetic copy"}),),
        )
        second = replace(first, effect_id="second copy")
        state = SimpleNamespace(continuous_effects=[second, late, first, first])
        expected = (second, first, first)
        self.assertEqual(state_effects.active_resolution_effects(state, target, copy_only=True), expected)
        target.logical_object_id = "other incarnation"
        self.assertEqual(state_effects.active_resolution_effects(state, target, copy_only=True), ())
        target.logical_object_id = identity.logical_object_id

        duration_source = ContinuousObjectIdentity(late.source_id, "source incarnation")
        history = SourceContinuitySnapshot(0, 0, 0)
        dynamic = replace(
            late, duration=ContinuousEffectDuration.UNTIL_SOURCE_LEAVES_OR_UNTAPS,
            duration_source=duration_source, duration_history=history,
        )
        state.continuous_effects[1] = dynamic
        with patch.object(control_effects, "characteristic_source_duration_is_current", return_value=False) as current:
            self.assertEqual(state_effects.active_resolution_effects(state, target, copy_only=True), expected)
            current.assert_called_once_with(state, duration_source, history, dynamic.duration)
        with patch.object(control_effects, "characteristic_source_duration_is_current", side_effect=ValueError("duration")):
            with self.assertRaisesRegex(ValueError, "duration"):
                state_effects.active_resolution_effects(state, target, copy_only=True)
        state.continuous_effects[1] = late
        self.assertEqual(state_effects.active_resolution_effects(state, target, copy_only=True), expected)

        class CustomLayer:
            def __eq__(self, other):
                calls.append(other)
                raise TypeError("layer comparison")

        calls = []
        object.__setattr__(late, "layer", CustomLayer())
        with self.assertRaisesRegex(TypeError, "layer comparison"):
            state_effects.active_resolution_effects(state, target, copy_only=True)
        self.assertEqual(calls, [Layer.COPY])

    def test_copy_projection_preserves_live_duration_attribute_order(self):
        from types import SimpleNamespace
        from quorune import continuous_effect_state as state_effects
        from quorune import control_effects
        from quorune.source_continuity import SourceContinuitySnapshot

        identity = ContinuousObjectIdentity("object", "incarnation")
        late = locked_effect(identity)
        dynamic = replace(
            late, duration=ContinuousEffectDuration.UNTIL_SOURCE_LEAVES_OR_UNTAPS,
            duration_source=ContinuousObjectIdentity(late.source_id, "source incarnation"),
            duration_history=SourceContinuitySnapshot(0, 0, 0),
        )
        target = SimpleNamespace(object_id=identity.object_id, logical_object_id=identity.logical_object_id)
        state = SimpleNamespace(continuous_effects=[dynamic])
        state_effects._native_locked_effects(state.continuous_effects, identity)
        calls = []

        def record_duration(*_args):
            calls.append("duration check")
            return True

        def observing_slot(name):
            member = vars(ContinuousEffect)[name]

            def read(effect):
                calls.append(name)
                return member.__get__(effect)

            return property(read)

        with patch.object(control_effects, "characteristic_source_duration_is_current", record_duration):
            with (
                patch.object(ContinuousEffect, "duration_source", observing_slot("duration_source")),
                patch.object(ContinuousEffect, "attachment_duration", observing_slot("attachment_duration")),
            ):
                self.assertEqual(state_effects.active_resolution_effects(state, target, copy_only=True), ())
            self.assertEqual(calls, ["duration_source", "duration_source", "duration check", "attachment_duration"])
            calls.clear()

            with (
                patch.object(ContinuousEffect, "duration_source", observing_slot("duration_source")),
                patch.object(ContinuousEffect, "attachment_duration", observing_slot("attachment_duration")),
            ):
                self.assertEqual(state_effects.active_resolution_effects(state, target), (dynamic,))
            self.assertEqual(calls, ["duration_source", "duration_source", "duration check", "attachment_duration"])
            calls.clear()

            def observed_getattribute(effect, name):
                calls.append(name)
                return object.__getattribute__(effect, name)

            with patch.object(ContinuousEffect, "__getattribute__", observed_getattribute):
                self.assertEqual(state_effects.active_resolution_effects(state, target, copy_only=True), ())
            self.assertEqual(calls, [
                "duration_source", "layer", "duration_source", "duration_history", "duration",
                "duration check", "attachment_duration", "layer",
            ])

    def test_copy_projection_does_not_probe_custom_lock_index_attributes(self):
        from types import SimpleNamespace
        from quorune import continuous_effect_state as state_effects

        native = state_effects._quorune_rules_native
        if native is None:
            self.skipTest("Native rules extension is not installed")
        calls = []

        class CustomLocks:
            def __init__(self, _effects):
                pass

            @property
            def lookup_with_stock_duration_slots(self):
                raise AssertionError("custom index unexpectedly probed for the stock method")

            def lookup(self, object_id, incarnation):
                calls.append((object_id, incarnation))
                return (0,)

        identity = ContinuousObjectIdentity("object", "incarnation")
        state = SimpleNamespace(continuous_effects=[locked_effect(identity)])
        target = SimpleNamespace(object_id=identity.object_id, logical_object_id=identity.logical_object_id)
        with patch.object(native, "LockedEffects", CustomLocks):
            self.assertEqual(state_effects.active_resolution_effects(state, target, copy_only=True), ())
        self.assertEqual(calls, [("object", "incarnation")])

    def test_expiring_stat_baseline_respects_per_field_sets_and_switch_order(self):
        identity = ContinuousObjectIdentity("object", "incarnation")
        temporary = replace(
            locked_effect(identity), sublayer="7b",
            operations=(ContinuousOperation("set_power_toughness", [0, 4]),),
        )
        permanent_power = replace(
            temporary, effect_id="CE2", timestamp=2,
            duration=ContinuousEffectDuration.ZONE_OBJECT,
            operations=(ContinuousOperation("set_power", 0),),
        )
        permanent_switch = replace(
            permanent_power, effect_id="CE3", sublayer="7d", timestamp=3,
            operations=(ContinuousOperation("switch_power_toughness"),),
        )
        effects = (permanent_switch, temporary, permanent_power)
        context = {"object_id": "object", "logical_object_id": "incarnation"}
        untracked = evaluate_continuous_effects(
            CharacteristicState("Body", power=2, toughness=5), effects, context=context,
        )
        tracked = evaluate_continuous_effects(
            CharacteristicState("Body", power=2, toughness=5), effects, context=context,
            track_temporary_pt=True,
        )
        self.assertEqual(untracked.characteristics, tracked.characteristics)
        self.assertEqual((4, 0), (tracked.characteristics["power"], tracked.characteristics["toughness"]))
        self.assertEqual((-1, 0), tracked.temporary_pt)

    def test_expiring_ability_removal_makes_layered_stat_comparison_indeterminate(self):
        identity = ContinuousObjectIdentity("object", "incarnation")
        stat = replace(
            locked_effect(identity), sublayer="7b",
            operations=(ContinuousOperation("set_power_toughness", [1, 1]),),
        )
        ability = replace(
            stat, effect_id="CE2", layer=Layer.ABILITY, sublayer="6",
            operations=(ContinuousOperation("remove_all_abilities"),),
        )
        tracked = evaluate_continuous_effects(
            CharacteristicState("Body", power=0, toughness=2), (stat, ability),
            context={"object_id": "object", "logical_object_id": "incarnation"}, track_temporary_pt=True,
        )
        self.assertEqual((1, 1), (tracked.characteristics["power"], tracked.characteristics["toughness"]))
        self.assertEqual((None, None), tracked.temporary_pt)

    def test_same_controller_guard_retains_history_version_validation(self):
        from types import SimpleNamespace
        from quorune.control_history import ControlHistoryError, record_control_change

        card = SimpleNamespace(controller="A", annotations={})
        from quorune.model import CONTROL_HISTORY_VERSION

        state = SimpleNamespace(control_history_version=CONTROL_HISTORY_VERSION + 1, continuous_effects=None)
        with self.assertRaisesRegex(ControlHistoryError, "Unsupported control-history version"):
            record_control_change(state, card, lambda: 32, previous_controller="A")

    def test_same_controller_acquisition_guard_mutant_is_killed(self):
        import inspect
        from types import SimpleNamespace
        from quorune import control_history as owner

        source = inspect.getsource(owner.record_control_change)
        guard = "if previous_controller == permanent.controller:"
        self.assertEqual(1, source.count(guard))
        namespace = dict(vars(owner))
        exec(source.replace(guard, "if False:"), namespace)

        def witness(record):
            card = SimpleNamespace(
                controller="A", acquired_control_turn_count=2,
                acquired_control_timestamp=21,
                annotations={"until_end_of_turn": {"control_previous": "B"}},
            )
            state = SimpleNamespace(
                players={"A": SimpleNamespace(turns_begun=3)},
                control_history_version=1, continuous_effects=None,
            )
            record(state, card, lambda: 32, previous_controller="A")
            self.assertEqual((2, 21), (
                card.acquired_control_turn_count, card.acquired_control_timestamp,
            ))
            self.assertNotIn("control_previous", card.annotations["until_end_of_turn"])

        witness(owner.record_control_change)
        with self.assertRaises(AssertionError):
            witness(namespace["record_control_change"])

    def test_same_controller_invalidates_restoration_without_new_acquisition(self):
        from types import SimpleNamespace
        from quorune.control_history import record_control_change

        card = SimpleNamespace(
            controller="A", acquired_control_turn_count=2,
            acquired_control_timestamp=21,
            annotations={"until_end_of_turn": {"control_previous": "B"}},
        )
        state = SimpleNamespace(
            players={"A": SimpleNamespace(turns_begun=3)},
            control_history_version=1, continuous_effects=None,
        )
        timestamps = []
        def timestamp():
            timestamps.append(32)
            return 32
        record_control_change(state, card, timestamp, previous_controller="A")
        self.assertNotIn("control_previous", card.annotations["until_end_of_turn"])
        self.assertEqual([], timestamps)
        self.assertEqual((2, 21), (
            card.acquired_control_turn_count, card.acquired_control_timestamp,
        ))
        record_control_change(state, card, timestamp, previous_controller="B")
        self.assertEqual([32], timestamps)
        self.assertEqual((3, 32), (
            card.acquired_control_turn_count, card.acquired_control_timestamp,
        ))

    def test_control_restoration_invalidation_mutant_is_killed(self):
        import inspect
        from types import SimpleNamespace
        from quorune import control_history as owner
        source = inspect.getsource(owner.record_control_change)
        expression = 'temporary.pop("control_previous", None)'
        self.assertEqual(1, source.count(expression))
        namespace = dict(vars(owner))
        exec(source.replace(expression, "pass"), namespace)
        def witness(record):
            card = SimpleNamespace(controller="C", annotations={"until_end_of_turn":{"control_previous":"A"}})
            state = SimpleNamespace(players={"C":SimpleNamespace(turns_begun=0)}, control_history_version=None,
                continuous_effects=None)
            record(state, card, None, previous_controller="B")
            self.assertEqual("C", card.annotations["until_end_of_turn"].get("control_previous", card.controller))
        witness(owner.record_control_change)
        with self.assertRaises(AssertionError):
            witness(namespace["record_control_change"])

    def test_temporary_control_restoration_tracks_the_latest_indefinite_boundary(self):
        from types import SimpleNamespace
        from quorune.control_history import record_control_change
        from quorune.effect_runtime import dispatch_effect
        for sequence, expected in (
            (((True, "B"), (True, "C")), "A"),
            (((True, "B"), (False, "C"), (True, "B")), "C"),
            (((False, "B"), (True, "C")), "B"),
            (((True, "B"), (False, "B")), "B"),
        ):
            with self.subTest(sequence=sequence):
                card = SimpleNamespace(object_id="object", ref="OBJECT", zone="battlefield", controller="A",
                    annotations={}, acquired_control_turn_count=0)
                state = SimpleNamespace(players={seat:SimpleNamespace(turns_begun=0) for seat in "ABC"},
                    control_history_version=None, continuous_effects=None)
                def change(object_id, controller, **kwargs):
                    previous = card.controller
                    card.controller = controller
                    record_control_change(state, card, None, previous_controller=previous)
                host = SimpleNamespace(state=state, _resolve_object=lambda *args, **kwargs:card, change_control=change)
                for temporary, controller in sequence:
                    operation = "change_control_until_end_of_turn" if temporary else "change_control"
                    dispatch_effect(host, {"op":operation, "card":card.ref, "controller":controller},
                        actor=controller, operation=operation, reason="generic control boundary")
                restoration = card.annotations.get("until_end_of_turn", {}).get("control_previous", card.controller)
                self.assertEqual(expected, restoration)

    def test_type_parser_preserves_hyphenated_printed_subtypes(self):
        card_types, subtypes, supertypes = type_parts(
            "Artifact Creature — Assembly-Worker"
        )
        self.assertEqual({"artifact", "creature"}, card_types)
        self.assertEqual({"assembly-worker"}, subtypes)
        self.assertEqual(set(), supertypes)

    def test_type_parser_preserves_time_lord_as_one_creature_subtype(self):
        card_types, subtypes, supertypes = type_parts(
            "Legendary Creature — Time Lord Doctor"
        )
        self.assertEqual({"creature"}, card_types)
        self.assertEqual({"time lord", "doctor"}, subtypes)
        self.assertEqual({"legendary"}, supertypes)

    def test_power_toughness_layer_preserves_printed_type_line(self):
        card = CardInstance(
            object_id="object",
            ref="A01",
            oracle_id="oracle",
            printed_name="Worker",
            owner="A",
            controller="A",
            zone="battlefield",
        )
        result = evaluate_card_characteristics(
            card,
            {
                "name": "Worker",
                "mana_cost": "{2}",
                "mana_value": 2,
                "type_line": "Artifact Creature — Assembly-Worker",
                "oracle_text": "",
                "power": "1",
                "toughness": "1",
                "keywords": [],
                "colors": [],
            },
            runtime_effects=(
                locked_effect(
                    ContinuousObjectIdentity(
                        card.object_id, card.logical_object_id
                    )
                ),
            ),
        )
        self.assertEqual(
            "Artifact Creature — Assembly-Worker", result["type_line"]
        )
        self.assertEqual("3", result["power"])

    def test_operation_and_effect_input_trees_are_deeply_immutable(self):
        supplied = {"name": "Before", "abilities": ["Flying"]}
        operation = ContinuousOperation("copy_values", supplied)
        supplied["name"] = "After"
        supplied["abilities"].append("Haste")

        effect = ContinuousEffect(
            effect_id="copy",
            source_id="source",
            layer=Layer.COPY,
            sublayer="1a",
            timestamp=1,
            operations=(operation,),
        )
        self.assertEqual("Before", operation.value["name"])
        self.assertEqual(("Flying",), operation.value["abilities"])
        before = effect.fingerprint
        serialized = effect.to_dict()
        serialized["operations"][0]["value"]["abilities"].append(
            "Trample"
        )
        self.assertEqual(before, effect.fingerprint)

    def test_copy_values_preserve_duplicate_ability_instances_only(self):
        operation = ContinuousOperation(
            "copy_values",
            {"abilities": ["Toxic 1", "Toxic 1"]},
        )
        self.assertEqual(
            ("Toxic 1", "Toxic 1"), operation.value["abilities"]
        )
        with self.assertRaisesRegex(ContinuousEffectError, "unique"):
            ContinuousOperation(
                "copy_values",
                {"colors": ["G", "g"]},
            )

    def test_canonical_round_trip_and_construction_order_share_fingerprint(self):
        first = ContinuousOperation(
            "copy_values", {"colors": ["G"], "name": "Copy"}
        )
        second = ContinuousOperation(
            "copy_values", {"name": "Copy", "colors": ["G"]}
        )
        left = ContinuousEffect(
            effect_id="copy",
            source_id="source",
            layer=Layer.COPY,
            sublayer="1a",
            timestamp=4,
            operations=(first,),
        )
        right = ContinuousEffect(
            effect_id="copy",
            source_id="source",
            layer=Layer.COPY,
            sublayer="1a",
            timestamp=4,
            operations=(second,),
        )
        self.assertEqual(left.fingerprint, right.fingerprint)
        self.assertEqual(
            left.to_dict(), ContinuousEffect.from_dict(left.to_dict()).to_dict()
        )

    def test_malformed_models_fail_closed(self):
        with self.assertRaisesRegex(
            ContinuousEffectError, "ObjectQuerySpec"
        ):
            ContinuousEffect(
                effect_id="bad",
                source_id="source",
                layer=Layer.ABILITY,
                sublayer="6",
                timestamp=0,
                operations=(ContinuousOperation("add_ability", "Flying"),),
                applies={},
            )
        with self.assertRaisesRegex(ContinuousEffectError, "locked object"):
            ContinuousEffect(
                effect_id="bad",
                source_id="source",
                layer=Layer.ABILITY,
                sublayer="6",
                timestamp=0,
                operations=(ContinuousOperation("add_ability", "Flying"),),
                origin=ContinuousEffectOrigin.RESOLUTION,
            )
        payload = locked_effect(
            ContinuousObjectIdentity("object", "object@0")
        ).to_dict()
        payload["unknown"] = True
        with self.assertRaisesRegex(ContinuousEffectError, "fields"):
            ContinuousEffect.from_dict(payload)
        scalar_payload = locked_effect(
            ContinuousObjectIdentity("object", "object@0")
        ).to_dict()
        scalar_payload["timestamp"] = "1"
        with self.assertRaisesRegex(ContinuousEffectError, "scalar fields"):
            ContinuousEffect.from_dict(scalar_payload)
        operation_payload = ContinuousOperation(
            "add_ability", "Flying"
        ).to_dict()
        operation_payload["op"] = 6
        with self.assertRaisesRegex(ContinuousEffectError, "names"):
            ContinuousOperation.from_dict(operation_payload)
        with self.assertRaisesRegex(ContinuousEffectError, "integer pair"):
            ContinuousOperation("modify_power_toughness", [1, True])
        with self.assertRaisesRegex(ContinuousEffectError, "integer layer"):
            ContinuousEffect(
                effect_id="boolean-layer",
                source_id="source",
                layer=True,
                sublayer="1a",
                timestamp=0,
                operations=(
                    ContinuousOperation("copy_values", {"name": "Copy"}),
                ),
            )
        with self.assertRaisesRegex(ContinuousEffectError, "not in layer"):
            ContinuousEffect(
                effect_id="unknown-sublayer",
                source_id="source",
                layer=Layer.ABILITY,
                sublayer="6x",
                timestamp=0,
                operations=(ContinuousOperation("add_ability", "Flying"),),
            )
        with self.assertRaisesRegex(ContinuousEffectError, "unknown fields"):
            ContinuousOperation("face_down", {"forged": True})
        with self.assertRaisesRegex(ContinuousEffectError, "does not accept"):
            ContinuousOperation("add_ability", "Flying", field="abilities")
        with self.assertRaisesRegex(ContinuousEffectError, "represented layer"):
            ContinuousEffect(
                effect_id="wrong-layer",
                source_id="source",
                layer=Layer.ABILITY,
                sublayer="6",
                timestamp=0,
                operations=(
                    ContinuousOperation("modify_power_toughness", [1, 1]),
                ),
            )

    def test_resolution_set_is_locked_to_logical_objects(self):
        effect = locked_effect(
            ContinuousObjectIdentity("object", "object@0")
        )

        def evaluate(object_id: str, incarnation: str, subtype: str):
            return evaluate_continuous_effects(
                CharacteristicState(
                    name="Creature",
                    controller="A",
                    card_types={"Creature"},
                    subtypes={subtype},
                    power=1,
                    toughness=1,
                ),
                (effect,),
                context={
                    "object_id": object_id,
                    "logical_object_id": incarnation,
                    "ref": "A01",
                    "owner": "A",
                    "zone": "battlefield",
                },
            )

        self.assertEqual(3, evaluate("object", "object@0", "Elf").characteristics["power"])
        self.assertEqual(3, evaluate("object", "object@0", "Dragon").characteristics["power"])
        self.assertEqual(1, evaluate("new", "new@0", "Elf").characteristics["power"])
        self.assertEqual(1, evaluate("object", "object@1", "Elf").characteristics["power"])

    def test_resolution_and_static_ability_changes_share_layer_six_ordering(self):
        identity = ContinuousObjectIdentity("object", "object@0")
        grant = ContinuousEffect(
            effect_id="grant",
            source_id="resolved-source",
            layer=Layer.ABILITY,
            sublayer="6",
            timestamp=1,
            operations=(ContinuousOperation("add_ability", "Flying"),),
            origin=ContinuousEffectOrigin.RESOLUTION,
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            applies=ObjectQuerySpec(zones=("battlefield",)),
            locked_objects=(identity,),
        )
        removal = ContinuousEffect(
            effect_id="removal",
            source_id="static-source",
            layer=Layer.ABILITY,
            sublayer="6",
            timestamp=2,
            operations=(ContinuousOperation("remove_ability", "Flying"),),
            origin=ContinuousEffectOrigin.STATIC_ABILITY,
            applies=ObjectQuerySpec(
                zones=("battlefield",),
                controller="A",
                types_all=("creature",),
            ),
        )
        context = {
            "object_id": "object",
            "logical_object_id": "object@0",
            "ref": "A01",
            "owner": "A",
            "zone": "battlefield",
        }
        state = CharacteristicState(
            name="Creature",
            controller="A",
            card_types={"Creature"},
            power=1,
            toughness=1,
        )
        removed = evaluate_continuous_effects(
            state,
            (grant, removal),
            context=context,
        )
        self.assertNotIn("Flying", removed.characteristics["abilities"])
        added_last = evaluate_continuous_effects(
            state,
            (removal, ContinuousEffect.from_dict({**grant.to_dict(), "timestamp": 3})),
            context=context,
        )
        self.assertIn("Flying", added_last.characteristics["abilities"])

    def test_duplicate_continuous_effect_ids_fail_closed(self):
        effect = locked_effect(
            ContinuousObjectIdentity("object", "object@0")
        )
        with self.assertRaisesRegex(ContinuousEffectError, "IDs must be unique"):
            evaluate_continuous_effects(
                CharacteristicState(
                    name="Creature",
                    controller="A",
                    card_types={"Creature"},
                    power=1,
                    toughness=1,
                ),
                (effect, effect),
                context={
                    "object_id": "object",
                    "logical_object_id": "object@0",
                    "ref": "A01",
                    "owner": "A",
                    "zone": "battlefield",
                },
            )

    def test_other_officers_anthem_scope(self):
        descriptor = fixed_power_toughness_anthem_handler(
            "Other Officers you control get +1/+1."
        )
        self.assertIsNotNone(descriptor)
        self.assertEqual("continuous-fixed-query-anthem-v2", descriptor[0])
        self.assertIsNone(fixed_power_toughness_anthem_handler(
            "Other Officelings you control get +1/+1."
        ))
        effect = FixedQueryPowerToughnessAnthemHandler().lower(
            descriptor[1],
            ContinuousEffectSourceContext(
                source_object_id="source",
                source_ref="A01",
                source_controller="A",
                source_timestamp=2,
                component_id="anthem",
            ),
        )[0]
        for ref, controller, subtype, expected in (
            ("A02", "A", "Officer", (3, 4)),
            ("A01", "A", "Officer", (2, 3)),
            ("A03", "B", "Officer", (2, 3)),
            ("A04", "A", "Soldier", (2, 3)),
        ):
            with self.subTest(ref=ref):
                result = evaluate_continuous_effects(
                    CharacteristicState(
                        name="Crew",
                        controller=controller,
                        card_types={"Creature"},
                        subtypes={subtype},
                        power=2,
                        toughness=3,
                    ),
                    (effect,),
                    context={"ref": ref, "owner": "A"},
                ).characteristics
                self.assertEqual(expected, (result["power"], result["toughness"]))

    def test_static_set_recomputes_and_source_presence_is_required(self):
        descriptor = fixed_power_toughness_anthem_handler(
            "Other Dragon creatures you control get +3/+3."
        )
        self.assertIsNotNone(descriptor)
        handler = FixedQueryPowerToughnessAnthemHandler()
        effect = handler.lower(
            descriptor[1],
            ContinuousEffectSourceContext(
                source_object_id="source",
                source_ref="A01",
                source_controller="A",
                source_timestamp=2,
                component_id="anthem",
            ),
        )[0]
        dragon = evaluate_continuous_effects(
            CharacteristicState(
                name="Dragon",
                controller="A",
                card_types={"Creature"},
                subtypes={"Dragon"},
                power=2,
                toughness=2,
            ),
            (effect,),
            context={"ref": "A02", "owner": "A"},
        )
        goblin = evaluate_continuous_effects(
            CharacteristicState(
                name="Goblin",
                controller="A",
                card_types={"Creature"},
                subtypes={"Goblin"},
                power=2,
                toughness=2,
            ),
            (effect,),
            context={"ref": "A02", "owner": "A"},
        )
        source = evaluate_continuous_effects(
            CharacteristicState(
                name="Source",
                controller="A",
                card_types={"Creature"},
                subtypes={"Dragon"},
                power=2,
                toughness=2,
            ),
            (effect,),
            context={"ref": "A01", "owner": "A"},
        )
        self.assertEqual(5, dragon.characteristics["power"])
        self.assertEqual(2, goblin.characteristics["power"])
        self.assertEqual(2, source.characteristics["power"])
        absent = copy.deepcopy(effect.to_dict())
        absent["source_present"] = False
        self.assertFalse(
            evaluate_continuous_effects(
                CharacteristicState(
                    name="Dragon",
                    controller="A",
                    card_types={"Creature"},
                    subtypes={"Dragon"},
                    power=2,
                    toughness=2,
                ),
                (ContinuousEffect.from_dict(absent),),
                context={"ref": "A02", "owner": "A"},
            ).applied_effects
        )

    def test_static_anthem_is_controller_scoped_in_four_player_evaluation(self):
        descriptor = fixed_power_toughness_anthem_handler(
            "Creatures you control get +1/+1."
        )
        effect = FixedQueryPowerToughnessAnthemHandler().lower(
            descriptor[1],
            ContinuousEffectSourceContext(
                source_object_id="source",
                source_ref="A01",
                source_controller="A",
                source_timestamp=2,
                component_id="multiplayer-anthem",
            ),
        )[0]
        powers = {}
        for seat in "ABCD":
            powers[seat] = evaluate_continuous_effects(
                CharacteristicState(
                    name=f"{seat} creature",
                    controller=seat,
                    card_types={"Creature"},
                    power=1,
                    toughness=1,
                ),
                (effect,),
                context={"ref": f"{seat}02", "owner": seat},
            ).characteristics["power"]
        self.assertEqual({"A": 2, "B": 1, "C": 1, "D": 1}, powers)

    def test_compiler_rejects_conditional_or_stateful_anthem_lookalikes(self):
        self.assertIsNone(
            controlled_creature_fixed_modifier(
                "Attacking creatures you control get +1/+0.",
                until_end_of_turn=False,
            )
        )
        self.assertIsNone(
            fixed_power_toughness_anthem_handler(
                "As long as you control ten lands, creatures you control get +2/+2."
            )
        )
        self.assertIsNotNone(
            controlled_creature_until_end_of_turn_effect(
                "Creatures you control get +1/+1 until end of turn."
            )
        )
        other = controlled_creature_until_end_of_turn_effect(
            "Other creatures you control get +1/+1 until end of turn."
        )
        self.assertEqual("$source", other[1][0]["predicate"]["exclude_ref"])

    def test_fixed_controlled_characteristics_compile_across_contexts(self):
        registry = load_default_capability_registry()
        cases = (
            (
                "spell",
                "Creatures you control gain flying until end of turn.",
                "Instant",
            ),
            (
                "triggered",
                (
                    "When this creature enters, other creatures you control "
                    "gain vigilance until end of turn."
                ),
                "Creature — Test",
            ),
            (
                "activated",
                (
                    "{2}: Artifact creatures you control gain flying until "
                    "end of turn."
                ),
                "Artifact Creature — Test",
            ),
            (
                "loyalty",
                (
                    "+1: Creatures you control gain vigilance until end of "
                    "turn."
                ),
                "Legendary Planeswalker — Test",
            ),
            (
                "modal",
                (
                    "Choose one —\n"
                    "• Rally — Creature tokens you control gain trample until "
                    "end of turn.\n"
                    "• Recover — You gain 3 life."
                ),
                "Sorcery",
            ),
        )
        for index, (context, text, type_line) in enumerate(cases):
            with self.subTest(context=context):
                ir = compile_oracle_card(
                    characteristic_card(
                        text,
                        type_line=type_line,
                        name=f"Characteristic {context}",
                        oracle_suffix=611_210 + index,
                    ),
                    capability_registry=registry,
                    capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertEqual((), ir.material_residuals)
                self.assertIn(
                    "continuous.resolution.fixed_characteristics_until_end_of_turn",
                    {
                        capability
                        for node in ir.faces[0].nodes
                        for capability in node.capability_dependencies
                    },
                )

    def test_fixed_controlled_characteristic_query_grammar_is_closed(self):
        supported = (
            "Creatures you control gain flying until end of turn.",
            "Until end of turn, other creatures you control gain haste and trample.",
            "Creature tokens you control gain vigilance until end of turn.",
            "Nontoken creatures you control gain lifelink until end of turn.",
            "Red creatures you control gain first strike until end of turn.",
            "Colorless creatures you control gain menace until end of turn.",
            "Legendary creatures you control gain indestructible until end of turn.",
            "Goblin creatures you control get +1/+1 and gain vigilance until end of turn.",
            "Artifacts you control gain indestructible until end of turn.",
            "Lands you control gain hexproof until end of turn.",
            "Until end of turn, permanents you control gain shroud.",
            "Creatures you control with a +1/+1 counter on them gain "
            "trample until end of turn.",
        )
        for text in supported:
            with self.subTest(text=text):
                lowered = controlled_characteristic_until_end_of_turn_effect(text)
                self.assertIsNotNone(lowered)
                assert lowered is not None
                self.assertEqual(
                    "modify-controlled-fixed-characteristics-eot-v2",
                    lowered[0],
                )

        unsupported = (
            "Target creature you control gains flying until end of turn.",
            "Creatures you control get +X/+X until end of turn.",
            "Creatures you control gain protection from red until end of turn.",
            "Creatures you control gain prowess until end of turn.",
            "Creatures you control gain \"{T}: Add {G}.\" until end of turn.",
            "Creatures you control become artifacts until end of turn.",
            "Creatures you control gain flying until your next turn.",
        )
        for text in unsupported:
            with self.subTest(text=text):
                self.assertIsNone(
                    controlled_characteristic_until_end_of_turn_effect(text)
                )

    def test_fixed_public_creature_sets_compile_across_shared_contexts(self):
        registry = load_default_capability_registry()
        cases = (
            (
                "spell-all",
                "All creatures get -2/-2 until end of turn.",
                "Sorcery",
                None,
                None,
                None,
            ),
            (
                "spell-opponents",
                "Creatures your opponents control get -1/-1 until end of turn.",
                "Instant",
                None,
                ["$controller"],
                None,
            ),
            (
                "spell-target-player",
                "Creatures target player controls get +2/+0 until end of turn.",
                "Sorcery",
                "$target.0",
                None,
                None,
            ),
            (
                "activated-attacking",
                "{2}: Attacking creatures gain trample until end of turn.",
                "Artifact",
                None,
                None,
                "attacking",
            ),
            (
                "loyalty-blocking",
                "+1: Blocking creatures get +0/+3 until end of turn.",
                "Legendary Planeswalker — Test",
                None,
                None,
                "blocking",
            ),
            (
                "triggered-other-attacking",
                "Whenever this creature attacks, other attacking creatures "
                "get +1/+0 until end of turn.",
                "Creature — Soldier",
                None,
                None,
                "attacking",
            ),
            (
                "spell-other-blocking",
                "Other blocking creatures get +1/+1 until end of turn.",
                "Instant",
                None,
                None,
                "blocking",
            ),
            (
                "modal",
                "Choose one —\n"
                "• Advance — Attacking creatures get +1/+0 until end of turn.\n"
                "• Recover — You gain 3 life.",
                "Sorcery",
                None,
                None,
                "attacking",
            ),
            (
                "spell-target-opponent",
                "Creatures target opponent controls get -1/-1 until end of turn.",
                "Instant",
                "$target.0",
                None,
                None,
            ),
        )
        for index, (
            context,
            text,
            type_line,
            controller,
            excluded_controllers,
            state_field,
        ) in enumerate(cases):
            with self.subTest(context=context):
                ir = compile_oracle_card(
                    characteristic_card(
                        text,
                        type_line=type_line,
                        name=f"Public set {context}",
                        oracle_suffix=611_300 + index,
                    ),
                    capability_registry=registry,
                    capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status, ir.material_residuals)
                if context == "modal":
                    self.assertIn(
                        "continuous.resolution.fixed_characteristics_until_end_of_turn",
                        ir.faces[0].nodes[0].capability_dependencies,
                    )
                    continue
                nodes = [
                    node
                    for node in ir.faces[0].nodes
                    if any(
                        effect.get("op")
                        == "modify_all_matching_permanents_until_end_of_turn"
                        for effect in node.effects
                    )
                ]
                self.assertEqual(1, len(nodes))
                if context not in {"triggered-other-attacking", "modal"}:
                    self.assertEqual(
                        FIXED_PUBLIC_CHARACTERISTIC_SET_TEMPLATE_ID,
                        nodes[0].template_id,
                    )
                effect = next(
                    effect
                    for effect in nodes[0].effects
                    if effect.get("op")
                    == "modify_all_matching_permanents_until_end_of_turn"
                )
                predicate = effect["predicate"]
                self.assertTrue(
                    fixed_resolution_characteristic_query_is_closed(
                        ObjectQuerySpec.from_dict(predicate),
                        target_schema=nodes[0].target_schema,
                    )
                )
                self.assertEqual(controller, predicate["controller"])
                self.assertEqual(
                    excluded_controllers or [],
                    predicate.get("excluded_controllers", []),
                )
                state = predicate.get("state_predicate")
                if state_field is not None:
                    self.assertTrue(state[state_field])
                if context in {
                    "spell-other-blocking",
                    "triggered-other-attacking",
                }:
                    self.assertEqual("$source", predicate["exclude_ref"])
                if context in {"spell-target-player", "spell-target-opponent"}:
                    self.assertEqual(
                        {
                            "zones": ["player"],
                            "categories": ["player"],
                            "player_relation": "opponent" if context == "spell-target-opponent" else "any",
                            "count": 1,
                        },
                        nodes[0].target_schema,
                    )
                else:
                    self.assertIsNone(nodes[0].target_schema)

    def test_fixed_public_creature_set_near_misses_remain_material(self):
        registry = load_default_capability_registry()
        cases = (
            "Tapped creatures get -1/-1 until end of turn.",
            "Attacking creatures with flying get +1/+1 until end of turn.",
            "Creatures target opponent controls with ward get -1/-1 until end of turn.",
            "Creatures your opponents control get +X/+X until end of turn.",
            "All creatures become artifacts until end of turn.",
            "All creatures get -1/-1 until the end of your next turn.",
            "If you attacked, attacking creatures get +1/+0 until end of turn.",
        )
        for index, text in enumerate(cases):
            with self.subTest(text=text):
                ir = compile_oracle_card(
                    characteristic_card(
                        text,
                        type_line="Instant",
                        name="Public set near miss",
                        oracle_suffix=611_320 + index,
                    ),
                    capability_registry=registry,
                    capability_profile="commander_review",
                )
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def test_fixed_public_creature_set_compiler_mutant_is_killed(self):
        record = characteristic_card(
            "All creatures get -1/-1 until end of turn.",
            type_line="Sorcery",
            name="Public set mutation",
            oracle_suffix=611_340,
        )
        registry = load_default_capability_registry()
        self.assertEqual(
            "exact",
            compile_oracle_card(
                record,
                capability_registry=registry,
                capability_profile="commander_review",
            ).status,
        )
        with patch(
            "quorune.oracle_ir.fixed_public_characteristic_set_effect_template",
            return_value=None,
        ):
            self.assertNotEqual(
                "exact",
                compile_oracle_card(
                    record,
                    capability_registry=registry,
                    capability_profile="commander_review",
                ).status,
            )

    def test_fixed_resolution_characteristic_shape_excludes_dynamic_queries(self):
        template = controlled_creature_until_end_of_turn_effect(
            "Other creatures you control get +1/+1 until end of turn."
        )
        self.assertIsNotNone(template)
        assert template is not None
        _template_id, effects, mechanics = template
        capability = (
            "continuous.resolution.fixed_characteristics_until_end_of_turn"
        )
        self.assertIn(
            capability,
            capability_dependencies_for_node(
                effects=effects,
                target_schema=None,
                mechanic_ids=mechanics,
            ),
        )
        effect = effects[0]
        for mutated in (
            {**effect, "power": {"kind": "dynamic"}},
            {
                **effect,
                "predicate": {
                    **effect["predicate"],
                    "state_predicate": {"kind": "attacking"},
                },
            },
            {
                **effect,
                "predicate": {
                    **effect["predicate"],
                    "controller": "$target.0",
                },
            },
        ):
            with self.subTest(effect=mutated):
                self.assertNotIn(
                    capability,
                    capability_dependencies_for_node(
                        effects=(mutated,),
                        target_schema=None,
                        mechanic_ids=mechanics,
                    ),
                )

    def test_fixed_resolution_keyword_shape_requires_exact_consumers(self):
        lowered = controlled_characteristic_until_end_of_turn_effect(
            "Other Goblin creatures you control get +1/+1 and gain flying "
            "until end of turn."
        )
        self.assertIsNotNone(lowered)
        assert lowered is not None
        _template_id, effects, mechanics = lowered
        capability = (
            "continuous.resolution.fixed_characteristics_until_end_of_turn"
        )
        self.assertIn(
            capability,
            capability_dependencies_for_node(
                effects=effects,
                target_schema=None,
                mechanic_ids=mechanics,
            ),
        )
        effect = effects[0]
        mutations = (
            ({**effect, "keywords": ["Flying", "Flying"]}, mechanics),
            ({**effect, "keywords": ["Protection"]}, mechanics),
            (
                effect,
                tuple(
                    mechanic
                    for mechanic in mechanics
                    if mechanic != "flying"
                ),
            ),
            (
                {
                    **effect,
                    "predicate": {
                        **effect["predicate"],
                        "controller": "$target.0",
                    },
                },
                mechanics,
            ),
        )
        for mutated_effect, mutated_mechanics in mutations:
            with self.subTest(effect=mutated_effect):
                self.assertNotIn(
                    capability,
                    capability_dependencies_for_node(
                        effects=(mutated_effect,),
                        target_schema=None,
                        mechanic_ids=mutated_mechanics,
                    ),
                )

    def test_activated_fixed_characteristic_effects_are_capability_closed(self):
        registry = load_default_capability_registry()
        cases = (
            (
                "{B}: This creature gets +1/+1 until end of turn.",
                "fixed-source-characteristics-until-end-of-turn-v1",
                "apply_source_characteristics_until_end_of_turn",
                "continuous.resolution.fixed_source_characteristics_until_end_of_turn",
            ),
            (
                "{5}: Creatures you control get +1/+1 until end of turn.",
                "modify-controlled-creatures-fixed-stats-eot-v1",
                "modify_all_matching_permanents_until_end_of_turn",
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
            ),
            (
                "{4}: Other creatures you control get +1/+0 until end of turn.",
                "modify-controlled-creatures-fixed-stats-eot-v1",
                "modify_all_matching_permanents_until_end_of_turn",
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
            ),
        )
        for text, template_id, operation, capability in cases:
            with self.subTest(text=text):
                ir = compile_oracle_card(
                    activated_characteristic_card(text),
                    capability_registry=registry,
                    capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status)
                node = ir.faces[0].nodes[0]
                self.assertEqual(template_id, node.template_id)
                self.assertEqual(operation, node.effects[0]["op"])
                self.assertIn(
                    capability,
                    node.capability_dependencies,
                )

        for keyword in (
            "deathtouch",
            "double strike",
            "first strike",
            "flying",
            "haste",
            "hexproof",
            "indestructible",
            "lifelink",
            "menace",
            "reach",
            "trample",
            "vigilance",
        ):
            with self.subTest(keyword=keyword):
                ir = compile_oracle_card(
                    activated_characteristic_card(
                        f"{{1}}: This creature gains {keyword} until end of turn."
                    ),
                    capability_registry=registry,
                    capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status)
                node = ir.faces[0].nodes[0]
                self.assertEqual(
                    "apply_source_characteristics_until_end_of_turn",
                    node.effects[0]["op"],
                )
                self.assertEqual([keyword.title()],node.effects[0]['keywords'])
                self.assertIn(
                    "continuous.resolution.fixed_source_characteristics_until_end_of_turn",
                    node.capability_dependencies,
                )

    def test_dynamic_activated_characteristic_effects_remain_residual(self):
        registry = load_default_capability_registry()
        for text in (
            "{1}: This creature gets +X/+X until end of turn.",
            "{1}: This creature gets +1/+1.",
            "{1}: This creature gains protection from red until your next turn.",
        ):
            with self.subTest(text=text):
                ir = compile_oracle_card(
                    activated_characteristic_card(text),
                    capability_registry=registry,
                    capability_profile="commander_review",
                )
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def test_declared_public_count_characteristic_activation_uses_existing_owners(self):
        registry = load_default_capability_registry()
        for suffix, predicate in (
            ("", None),
            (" with power 4 or greater", {"characteristic": "power", "comparison": "at_least", "value": 4}),
        ):
            with self.subTest(suffix=suffix):
                ir = compile_oracle_card(
                    activated_characteristic_card(
                        "{1}: Creatures you control get +X/+X until end of turn, where "
                        f"X is the number of creatures you control{suffix}."
                    ),
                    capability_registry=registry,
                    capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status)
                self.assertFalse(ir.material_residuals)
                node = ir.faces[0].nodes[0]
                self.assertIn("quantity_expression.declared_effect_amount", node.capability_dependencies)
                self.assertIn("quantity_expression.public_query_effect_amount", node.capability_dependencies)
                self.assertIn("continuous.resolution.fixed_characteristics_until_end_of_turn", node.capability_dependencies)
                effect = node.effects[0]
                self.assertEqual("modify_all_matching_permanents_until_end_of_turn", effect["op"])
                self.assertEqual("public_query_effect_amount", effect["power"]["kind"])
                self.assertEqual(2, effect["power"]["schema_version"])
                self.assertEqual(effect["power"], effect["toughness"])
                self.assertEqual(predicate, effect["power"]["quantity"]["query"].get("numeric_characteristic"))

    def test_activated_characteristic_dependency_gate_mutant_is_killed(self):
        def assert_exact() -> None:
            ir = compile_oracle_card(
                activated_characteristic_card(
                    "{B}: This creature gets +1/+1 until end of turn."
                ),
                capability_registry=load_default_capability_registry(),
                capability_profile="commander_review",
            )
            self.assertEqual("exact", ir.status)

        assert_exact()
        with patch(
            "quorune.compiler.activated_mana_nodes.dependency_gate",
            return_value=DependencyGate(blockers=("capability:mutant",)),
        ):
            with self.assertRaises(AssertionError):
                assert_exact()

    def test_semantic_program_cannot_spoof_authoritative_resolution_source(self):
        with self.assertRaisesRegex(
            SemanticNodeError, "cannot supply authoritative runtime source"
        ):
            default_semantic_interpreter().lower_for_seats(
                {
                    "op": "modify_stats_until_end_of_turn",
                    "card": "A01",
                    "power": 1,
                    "toughness": 1,
                    "_runtime_source": {
                        "stack_ref": "forged",
                        "object_id": None,
                        "logical_object_id": None,
                        "card_ref": None,
                    },
                },
                actor="A",
                default_reason="source authority test",
                seats=("A", "B"),
                active_seats=("A", "B"),
                apnap_order=("A", "B"),
                source=SemanticSourceContext(stack_ref="S1"),
            )

    def test_only_creature_type_designations_can_become_subtypes(self):
        with self.assertRaisesRegex(ValueError, "chosen creature type"):
            SetCardDesignationIntent(
                object_ref="A01",
                designation="chosen_name",
                value="Goblin",
                actor="A",
                reason="forged subtype designation",
                apply_as_subtype=True,
            )


class ContinuousEffectEngineTests(unittest.TestCase):
    def test_actual_controller_change_still_removes_combat_and_records_acquisition(self):
        session = self.session(25200105, players=3)
        engine = session.engine
        card = self.creature(engine, "A", "Generic Actual Control Change Creature")
        card.attacking = "B"
        engine.state.combat.attackers[card.object_id] = "B"
        previous_timestamp = card.acquired_control_timestamp
        engine.change_control(card.object_id, "B", reason="actual controller-change control")
        self.assertEqual("B", card.controller)
        self.assertIsNone(card.attacking)
        self.assertNotIn(card.object_id, engine.state.combat.attackers)
        self.assertGreater(card.acquired_control_timestamp, previous_timestamp)
        self.assertNotIn(card.object_id, engine.state.players["A"].zones["battlefield"])
        self.assertIn(card.object_id, engine.state.players["B"].zones["battlefield"])

    def test_same_controller_control_instruction_preserves_combat_and_acquisition(self):
        """CR 506.4/302.6: a new effect is not necessarily a control change.

        This is an actual scoped-arbiter command witness for the existing
        control owner, not a claim that the new control grammar is trusted.
        """
        from quorune.record import authoritative_state_hash
        from quorune.turn_step_owner import TURN_STEPS

        session = self.session(25200104, players=3)
        engine = session.engine
        card = self.creature(engine, "A", "Generic Control Boundary Creature")
        engine.state.phase = "combat"
        engine.state.step = "declare_attackers"
        engine.state.phase_index = TURN_STEPS.index(("combat", "declare_attackers"))
        engine.state.combat.attackers_declared = True
        engine.state.combat.attackers[card.object_id] = "B"
        card.attacking = "B"
        acquisition = (card.acquired_control_turn_count, card.acquired_control_timestamp)
        key = "test:control:same-controller"
        engine.semantics.put(SemanticProgram(
            key=key, ability_id=key, label="Generic scoped control fixture",
            effects=[], trust_level="provisional", requires_arbiter=True,
        ))
        engine.state.stack.append(StackItem(
            stack_id="control:same-controller", ref="CONTROL:same-controller",
            kind="triggered_ability", controller="A", label="Generic control boundary",
            semantic_key=key, visibility=list("ABC"),
        ))
        engine._prepare_stack_resolution()
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        result = scenario.accepted_action(self, session.act, "arbiter", {"action_id": "resolve", "effects": [
            {"op": "change_control", "card": card.ref, "controller": "A"},
        ]})
        card = engine.state.cards[card.object_id]
        with self.subTest(boundary="combat"):
            self.assertEqual("B", card.attacking)
            self.assertEqual("B", engine.state.combat.attackers.get(card.object_id))
        with self.subTest(boundary="acquisition"):
            self.assertEqual(acquisition, (
                card.acquired_control_turn_count, card.acquired_control_timestamp,
            ))
        expected = authoritative_state_hash(engine.state)
        replay = assert_saved_fixture_replay(self, session, "same-controller-control-record")
        self.assertEqual(expected, replay["final_state_hash"])

        archive = getattr(self, "archive_same_control_record", None)
        if archive is not None:
            session.save(archive)

    def test_actual_arbiter_control_commands_cleanup_rollback_projection_and_replay(self):
        from quorune.record import authoritative_state_hash
        from quorune.session import CommanderSession
        from quorune.turn_step_owner import TURN_STEPS
        session = self.session(25200102, players=4)
        engine = session.engine
        card = next(value for value in engine.state.cards.values()
                    if value.owner == "A" and value.printed_name == "Sol Ring")
        engine.move_card(card.object_id, "battlefield", controller="A")
        engine.state.phase = "ending"
        engine.state.step = "end_step"
        engine.state.phase_index = TURN_STEPS.index(("ending", "end_step"))
        for suffix, controller in (("indefinite", "C"), ("temporary", "B")):
            key = "test:control:" + suffix
            engine.semantics.put(SemanticProgram(key=key, ability_id=key, label="Generic arbiter control fixture",
                effects=[], trust_level="provisional", requires_arbiter=True))
            engine.state.stack.append(StackItem(stack_id="control:" + suffix, ref="CONTROL:" + suffix,
                kind="triggered_ability", controller=controller, label="Generic control command fixture",
                semantic_key=key, visibility=list("ABCD")))
        engine._prepare_stack_resolution()
        initial_turn = engine.state.turn_sequence
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        def resolve(operation, controller):
            result = scenario.accepted_action(self, session.act, "arbiter", {"action_id":"resolve", "effects":[
                {"op":operation, "card":card.ref, "controller":controller}]})
        before = authoritative_state_hash(engine.state)
        rejected = session.act("pilot:A", {"action_id":"resolve", "effects":[{"op":"change_control", "card":card.ref, "controller":"C"}]})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        resolve("change_control_until_end_of_turn", "B")
        self.assertEqual("B", engine.state.cards[card.object_id].controller)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "pending-control"
            session.save(path)
            session = CommanderSession.load(self.db, path)
        engine = session.engine
        for _ in range(30):
            principal = session.pending_principals()[0]
            decision = session.packet(principal, full=True)["decision"]
            if decision["kind"] == "arbiter.resolve":
                break
            self.assertEqual("priority", decision["kind"])
            self.assertTrue(session.act(principal, {"action_id":"pass"}).ok)
        before = authoritative_state_hash(engine.state)
        rejected = session.act("arbiter", {"action_id":"resolve", "effects":[
            {"op":"change_control", "card":card.ref, "controller":"C"},
            {"op":"change_control", "card":card.ref, "controller":"missing-seat"}]})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        resolve("change_control", "C")
        self.assertEqual("C", engine.state.cards[card.object_id].controller)
        for seat in "ABCD":
            self.assertNotIn("control_previous", json.dumps(session.packet("pilot:" + seat, full=True)))
        for _ in range(40):
            if engine.state.turn_sequence > initial_turn:
                break
            principal = session.pending_principals()[0]
            decision = session.packet(principal, full=True)["decision"]
            self.assertEqual("priority", decision["kind"])
            self.assertTrue(session.act(principal, {"action_id":"pass"}).ok)
        self.assertEqual("C", engine.state.cards[card.object_id].controller)
        expected = authoritative_state_hash(engine.state)
        replay = assert_saved_fixture_replay(self, session, "control-record")
        self.assertEqual(expected, replay["final_state_hash"])
        archive = getattr(self, "archive_control_record", None)
        if archive is not None:
            session.save(archive)

    def test_newer_indefinite_control_change_survives_older_temporary_cleanup(self):
        from quorune.effect_runtime import dispatch_effect
        session = self.session(25200101, players=3)
        engine = session.engine
        card = next(value for value in engine.state.cards.values()
                    if value.owner == "A" and value.printed_name == "Sol Ring")
        engine.move_card(card.object_id, "battlefield", controller="A")
        dispatch_effect(engine, {"op":"change_control_until_end_of_turn", "card":card.ref, "controller":"B"},
            actor="B", operation="change_control_until_end_of_turn", reason="generic temporary control instruction")
        self.assertEqual("B", card.controller)
        dispatch_effect(engine, {"op":"change_control", "card":card.ref, "controller":"C"},
            actor="C", operation="change_control", reason="generic newer indefinite control instruction")
        self.assertEqual("C", card.controller)
        engine._finish_cleanup()
        self.assertEqual("C", card.controller,
            "Expiring the older control effect must not overwrite the newer indefinite effect")
        self.assertIn(card.object_id, engine.state.players["C"].zones["battlefield"])
        self.assertNotIn(card.object_id, engine.state.players["A"].zones["battlefield"])

    def test_temporary_control_does_not_restore_a_reentered_incarnation(self):
        session = self.session(25200103, players=3)
        engine = session.engine
        card = next(value for value in engine.state.cards.values()
                    if value.owner == "A" and value.printed_name == "Sol Ring")
        engine.move_card(card.object_id, "battlefield", controller="A")
        original = card.logical_object_id
        engine.apply_effect({"op":"change_control_until_end_of_turn", "card":card.ref, "controller":"B"}, actor="B")
        engine.move_card(card.object_id, "graveyard")
        engine.move_card(card.object_id, "battlefield", controller="C")
        self.assertNotEqual(original, card.logical_object_id)
        engine._finish_cleanup()
        self.assertEqual("C", card.controller)


    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def session(self, seed: int, *, players: int = 2):
        return make_rules_fixture_session(self.db, self.mishra, self.zimone, seed=seed, players=players)

    @staticmethod
    def creature(engine, controller: str, name: str):
        ref = engine.create_token(
            controller,
            name=name,
            characteristics={
                "type_line": "Token Creature — Test",
                "power": "1",
                "toughness": "1",
            },
            reason="continuous-effect witness",
        )[0]
        return engine._resolve_object(controller, ref, zones={"battlefield"})

    def add_registered_card(
        self,
        engine,
        *,
        seat: str,
        name: str,
        ref: str,
        active_face: str | None = None,
    ) -> CardInstance:
        record = self.db.lookup(name)
        self.assertIsNotNone(record, name)
        register_generated_programs(
            self.db,
            engine.semantics,
            (record,),
            capability_registry=load_default_capability_registry(),
            capability_profile="commander_review",
            promote_exact_runtime_handlers=True,
        )
        value = CardInstance(
            object_id=f"continuous-assurance:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=seat,
            zone="battlefield",
            active_face=active_face,
            zone_timestamp=engine.state.timestamp_sequence + 1,
            known_to=list(engine.seats),
            revealed_to=list(engine.seats),
        )
        engine.state.cards[value.object_id] = value
        engine.state.players[seat].zones["battlefield"].append(
            value.object_id
        )
        return value

    def test_tapped_duration_restarts_only_before_first_application(self):
        from quorune.continuous_effect_state import ResolutionEffectSource, apply_fixed_resolution_characteristics
        from quorune.control_effects import record_source_transition
        from quorune.source_continuity import SourceContinuityHistory

        engine = self.session(6112901).engine
        card = self.creature(engine, "A", "Anchor")
        card.source_continuity = SourceContinuityHistory()
        source = ResolutionEffectSource("S-anchor", card.object_id, card.logical_object_id, card.ref)
        effect = {
            "op": "apply_source_characteristics_until_end_of_turn", "schema_version": 13,
            "characteristics": {"power": 2, "toughness": 2},
            "predicate": ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)).to_dict(),
            "while_source_remains_tapped": True, "_runtime_source": source.to_dict(),
            "_runtime_source_continuity": {
                "history": card.source_continuity.snapshot().to_dict(),
                "resolution_timestamp": engine._next_zone_timestamp(),
            },
        }

        def change(tapped):
            previous = card.tapped
            card.tapped = tapped
            record_source_transition(engine, card, previous_tapped=previous)

        def apply():
            return apply_fixed_resolution_characteristics(engine, effect, actor="A", reason="duration")

        def assert_no_start():
            before = checkpoint_envelope(engine.state)
            self.assertEqual([], apply())
            self.assertEqual(before, checkpoint_envelope(engine.state))

        assert_no_start()
        change(True)
        change(False)
        assert_no_start()
        change(True)
        self.assertIn(card.ref, apply())
        self.assertEqual(3, engine._numeric_stat(card.object_id, "power"))
        change(False)
        change(True)
        self.assertEqual(1, engine._numeric_stat(card.object_id, "power"))
        effect["_runtime_source_continuity"]["resolution_timestamp"] = engine._next_zone_timestamp()
        assert_no_start()

    def test_mixed_rule_tracks_newcomers_independently(self):
        from quorune.continuous_effect_state import (
            LiveDeclarationComponent, ResolutionContinuousComponent, ResolutionEffectSource,
            active_resolution_declaration_rule_effects, create_resolution_continuous_effect_components,
        )
        from quorune.rules.temporary_declaration_restrictions import temporary_declaration_restriction

        engine = self.session(6112902, players=4).engine
        first = self.creature(engine, "B", "First")
        query = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",),
                                keywords_none=("flying",), controller="B")
        live = LiveDeclarationComponent(temporary_declaration_restriction("cant_block"), query)
        component = ResolutionContinuousComponent(
            Layer.POWER_TOUGHNESS, "7c", (ContinuousOperation("modify_power_toughness", (2, 2)),),
        )

        def commit(targets, declaration, *, until=None):
            return create_resolution_continuous_effect_components(
                engine, source=ResolutionEffectSource("S-mixed"), targets=targets,
                components=(component,), live_declaration=declaration,
                expires_on_next_turn_of=until,
            )

        def rules(card):
            return active_resolution_declaration_rule_effects(
                engine.state, card, query_row=engine._public_object_query_result(card),
            )

        before = checkpoint_envelope(engine.state)
        with self.assertRaises(ContinuousEffectError):
            commit((first,), replace(live, query=replace(query, zones=("hand",))))
        self.assertEqual(before, checkpoint_envelope(engine.state))
        boost, restriction = commit((first,), live)
        self.assertEqual(boost.timestamp, restriction.timestamp)
        self.assertEqual(restriction, type(restriction).from_dict(restriction.to_dict()))
        later = self.creature(engine, "B", "Later")
        self.assertEqual((restriction,), rules(later))
        self.assertEqual(1, engine._numeric_stat(later.object_id, "power"))
        restored = GameState.from_dict(engine.state.to_dict())
        self.assertEqual([row.to_dict() for row in engine.state.continuous_effects],
                         [row.to_dict() for row in restored.continuous_effects])
        for observer in ("pilot:A", "pilot:C", "pilot:D"):
            snapshot = StateProjector(self.db, engine.state)._snapshot(observer)
            rendered = json.dumps(snapshot, sort_keys=True)
            self.assertNotIn("continuous_effects", rendered)
            self.assertNotIn(first.logical_object_id, rendered)
            self.assertNotIn(restriction.effect_id, rendered)
        engine.change_control(first.object_id, "D", reason="scope")
        self.assertEqual((), rules(first))
        self.assertEqual(3, engine._numeric_stat(first.object_id, "power"))
        expire_end_of_turn_continuous_effects(engine.state)
        self.assertEqual((), rules(later))
        self.assertEqual(1, engine._numeric_stat(first.object_id, "power"))
        only_rule, = commit((), live)
        self.assertEqual((only_rule,), rules(later))
        expire_end_of_turn_continuous_effects(engine.state)

        from quorune.continuous_effect_state import expire_next_turn_continuous_effects

        boost, restriction = commit((later,), live, until="C")
        self.assertEqual("C", restriction.expires_on_next_turn_of)
        expire_end_of_turn_continuous_effects(engine.state)
        expire_next_turn_continuous_effects(engine.state, "B")
        self.assertEqual((restriction,), rules(later))
        self.assertEqual(3, engine._numeric_stat(later.object_id, "power"))
        expire_next_turn_continuous_effects(engine.state, "C")
        self.assertEqual((), rules(later))
        self.assertEqual(1, engine._numeric_stat(later.object_id, "power"))

    def test_counted_animation_freezes_at_resolution(self):
        from quorune.continuous_effect_state import apply_fixed_resolution_characteristics
        from quorune.resolution_characteristic_model import CountedTargetLandAnimationSpec

        engine = self.session(6112903, players=4).engine

        def permanent(kind, name, seat="A"):
            ref, = engine.create_token(seat, name=name, characteristics={"type_line": "Token " + kind},
                                       reason="resolution count")
            return engine._resolve_object(seat, ref, zones={"battlefield"})

        land = permanent("Land", "Field")
        permanent("Enchantment", "One")
        permanent("Enchantment", "Two")
        effect = dict(CountedTargetLandAnimationSpec().effect(), card=land.ref)
        permanent("Enchantment", "Foreign", "D")
        permanent("Enchantment", "Three")
        apply_fixed_resolution_characteristics(engine, effect, actor="A", reason="animation")
        self.assertEqual(3, engine._numeric_stat(land.object_id, "power"))
        permanent("Enchantment", "Four")
        self.assertEqual(3, engine._numeric_stat(land.object_id, "power"))
        self.assertEqual(3, engine._numeric_stat(land.object_id, "toughness"))
        for row in engine.state.continuous_effects:
            self.assertEqual(row, type(row).from_dict(row.to_dict()))
        expire_end_of_turn_continuous_effects(engine.state)
        self.assertNotIn("creature", engine._effective_type_parts(land)[0])

    def test_mass_resolution_locks_set_across_entry_control_and_zone_change(self):
        session = self.session(6112001, players=4)
        engine = session.engine
        first = self.creature(engine, "A", "First")
        opponent = self.creature(engine, "B", "Opponent")
        predicate = ObjectQuerySpec(
            zones=("battlefield",),
            controller="A",
            types_all=("creature",),
        )
        engine.apply_effect(
            {
                "op": "modify_all_matching_permanents_until_end_of_turn",
                "predicate": predicate.to_dict(),
                "power": 2,
                "toughness": 2,
            },
            actor="A",
        )
        later = self.creature(engine, "A", "Later")
        self.assertEqual(3, engine._numeric_stat(first.object_id, "power"))
        self.assertEqual(1, engine._numeric_stat(later.object_id, "power"))
        self.assertEqual(1, engine._numeric_stat(opponent.object_id, "power"))

        engine.change_control(first.object_id, "B", reason="locked-set test")
        self.assertEqual(3, engine._numeric_stat(first.object_id, "power"))
        engine.move_card(first.object_id, "graveyard", reason="identity test")
        engine.move_card(first.object_id, "battlefield", controller="B", reason="identity test")
        self.assertEqual(1, engine._numeric_stat(first.object_id, "power"))

    def test_fixed_controlled_characteristics_lock_effective_set_and_cleanup(self):
        session = self.session(6112010, players=4)
        engine = session.engine
        source = self.creature(engine, "A", "Source")
        first = self.creature(engine, "A", "First")
        second = self.creature(engine, "A", "Second")
        opponent = self.creature(engine, "B", "Opponent")
        artifact_ref = engine.create_token(
            "A",
            name="Animated artifact",
            characteristics={
                "type_line": "Token Artifact — Device",
                "power": "1",
                "toughness": "1",
            },
            reason="effective type boundary witness",
        )[0]
        artifact = engine._resolve_object(
            "A", artifact_ref, zones={"battlefield"}
        )
        engine.apply_effect(
            {
                "op": "add_types_until_end_of_turn",
                "card": artifact.ref,
                "types": ["Creature"],
            },
            actor="A",
        )
        engine.apply_effect(
            {
                "op": "modify_all_matching_permanents_until_end_of_turn",
                "predicate": ObjectQuerySpec(
                    zones=("battlefield",),
                    controller="A",
                    types_all=("creature",),
                    exclude_ref=source.ref,
                ).to_dict(),
                "power": 1,
                "toughness": 2,
                "keywords": ["Haste", "Trample"],
            },
            actor="A",
        )
        engine.apply_effect(
            {
                "op": "modify_all_matching_permanents_until_end_of_turn",
                "predicate": ObjectQuerySpec(
                    zones=("battlefield",),
                    controller="A",
                    types_all=("artifact", "creature"),
                ).to_dict(),
                "power": 0,
                "toughness": 0,
                "keywords": ["Flying"],
            },
            actor="A",
        )
        later = self.creature(engine, "A", "Later")

        first_data = engine._effective_card_data(first)
        artifact_data = engine._effective_card_data(artifact)
        self.assertEqual("2", first_data["power"])
        self.assertEqual("3", first_data["toughness"])
        self.assertGreaterEqual(
            set(first_data["keywords"]), {"Haste", "Trample"}
        )
        self.assertIn("Flying", artifact_data["keywords"])
        self.assertNotIn("Haste", engine._effective_card_data(source)["keywords"])
        self.assertNotIn("Haste", engine._effective_card_data(later)["keywords"])
        self.assertNotIn(
            "Haste", engine._effective_card_data(opponent)["keywords"]
        )

        engine.change_control(first.object_id, "B", reason="locked-set test")
        self.assertIn("Haste", engine._effective_card_data(first)["keywords"])
        engine.move_card(source.object_id, "graveyard", reason="source departure")
        self.assertIn("Haste", engine._effective_card_data(second)["keywords"])
        engine.move_card(first.object_id, "graveyard", reason="identity test")
        engine.move_card(
            first.object_id,
            "battlefield",
            controller="B",
            reason="identity test",
        )
        self.assertNotIn("Haste", engine._effective_card_data(first)["keywords"])

        projected = StateProjector(self.db, engine.state)._snapshot("pilot:C")
        rendered = json.dumps(projected, sort_keys=True)
        self.assertNotIn("continuous_effects", rendered)
        self.assertNotIn(second.object_id, rendered)
        self.assertGreater(expire_end_of_turn_continuous_effects(engine.state), 0)
        second_data = engine._effective_card_data(second)
        self.assertEqual("1", second_data["power"])
        self.assertEqual("1", second_data["toughness"])
        self.assertNotIn("Haste", second_data["keywords"])
        self.assertNotIn(
            "Flying", engine._effective_card_data(artifact)["keywords"]
        )

    def test_fixed_public_characteristic_sets_lock_multiplayer_membership(self):
        session = self.session(6112020, players=4)
        engine = session.engine
        source = self.creature(engine, "A", "Source")
        ally = self.creature(engine, "A", "Ally")
        opponent_b = self.creature(engine, "B", "Opponent B")
        opponent_c = self.creature(engine, "C", "Opponent C")
        opponent_d = self.creature(engine, "D", "Opponent D")
        engine.state.combat = CombatState(
            attackers={source.object_id: "B", ally.object_id: "B"},
            blockers={source.object_id: [opponent_b.object_id]},
        )
        source.attacking = "B"
        ally.attacking = "B"
        opponent_b.blocking = source.object_id
        effects = (
            (
                ObjectQuerySpec(
                    zones=("battlefield",),
                    types_all=("creature",),
                ),
                "Flying",
            ),
            (
                ObjectQuerySpec(
                    zones=("battlefield",),
                    excluded_controllers=("A",),
                    types_all=("creature",),
                ),
                "Menace",
            ),
            (
                ObjectQuerySpec(
                    zones=("battlefield",),
                    types_all=("creature",),
                    state_predicate=PermanentStatePredicateSpec(attacking=True),
                ),
                "Trample",
            ),
            (
                ObjectQuerySpec(
                    zones=("battlefield",),
                    types_all=("creature",),
                    state_predicate=PermanentStatePredicateSpec(blocking=True),
                ),
                "Vigilance",
            ),
            (
                ObjectQuerySpec(
                    zones=("battlefield",),
                    types_all=("creature",),
                    exclude_ref=source.ref,
                    state_predicate=PermanentStatePredicateSpec(attacking=True),
                ),
                "First Strike",
            ),
        )
        for predicate, keyword in effects:
            engine.apply_effect(
                {
                    "op": "modify_all_matching_permanents_until_end_of_turn",
                    "predicate": predicate.to_dict(),
                    "power": 0,
                    "toughness": 0,
                    "keywords": [keyword],
                },
                actor="A",
            )
        later = self.creature(engine, "B", "Later")

        source_keywords = set(engine._effective_card_data(source)["keywords"])
        ally_keywords = set(engine._effective_card_data(ally)["keywords"])
        b_keywords = set(engine._effective_card_data(opponent_b)["keywords"])
        c_keywords = set(engine._effective_card_data(opponent_c)["keywords"])
        d_keywords = set(engine._effective_card_data(opponent_d)["keywords"])
        self.assertGreaterEqual(source_keywords, {"Flying", "Trample"})
        self.assertNotIn("First Strike", source_keywords)
        self.assertGreaterEqual(
            ally_keywords,
            {"Flying", "Trample", "First Strike"},
        )
        self.assertGreaterEqual(b_keywords, {"Flying", "Menace", "Vigilance"})
        self.assertGreaterEqual(c_keywords, {"Flying", "Menace"})
        self.assertGreaterEqual(d_keywords, {"Flying", "Menace"})
        self.assertFalse(
            {"Flying", "Menace", "Trample", "Vigilance", "First Strike"}
            .intersection(engine._effective_card_data(later)["keywords"])
        )

        engine.change_control(ally.object_id, "B", reason="locked public set")
        self.assertIn("First Strike", engine._effective_card_data(ally)["keywords"])
        engine.move_card(source.object_id, "graveyard", reason="source departure")
        self.assertIn("Menace", engine._effective_card_data(opponent_c)["keywords"])
        engine.move_card(ally.object_id, "graveyard", reason="identity reset")
        engine.move_card(ally.object_id, "battlefield", controller="B", reason="identity reset")
        self.assertNotIn("First Strike", engine._effective_card_data(ally)["keywords"])

        rendered = json.dumps(
            StateProjector(self.db, engine.state)._snapshot("pilot:D"),
            sort_keys=True,
        )
        self.assertNotIn(opponent_c.object_id, rendered)
        self.assertNotIn("continuous_effects", rendered)
        self.assertGreater(expire_end_of_turn_continuous_effects(engine.state), 0)
        self.assertNotIn("Menace", engine._effective_card_data(opponent_c)["keywords"])

    def test_target_player_characteristic_set_resolves_and_replays(self):
        session = self.session(6112021, players=4)
        engine = session.engine
        source = self.creature(engine, "A", "Source")
        controlled_b = self.creature(engine, "B", "Controlled B")
        controlled_c = self.creature(engine, "C", "Controlled C")
        compiled = fixed_public_characteristic_set_effect_template(
            "Creatures target player controls gain lifelink until end of turn."
        )
        self.assertIsNotNone(compiled)
        assert compiled is not None
        template_id, effects, target_schema, _mechanics = compiled
        program = SemanticProgram(
            key="test:target-player-public-characteristics",
            label="Target player public characteristics",
            effects=list(effects),
            target_schema=target_schema,
            trust_level="provisional",
        )
        engine.semantics.put(program)
        spell = next(
            card for card in engine.state.cards.values()
            if card.owner == "A" and card.printed_name == "Abrade"
        )
        engine._remove_from_zone(spell)
        engine._reset_zone_change(spell, "stack")
        spell.zone = "stack"
        spell.controller = "A"
        spell.known_to = list(engine.seats)
        spell.revealed_to = list(engine.seats)
        engine.state.stack.append(
            StackItem(
                stack_id="target-player-public-characteristics",
                ref="S-target-player-public-characteristics",
                kind="spell",
                controller="A",
                label=program.label,
                semantic_key=program.key,
                card_object_id=spell.object_id,
                source_object_id=source.object_id,
                targets=["B"],
                visibility=list(engine.seats),
                context={
                    "source_logical_object_id": source.logical_object_id,
                    "target_groups": {"target_0": ["B"]},
                    "target_snapshots": {"B": engine._target_snapshot("B")},
                    "targets_revalidated": False,
                    "targets_chosen_at_creation": True,
                    "public_characteristic_template": template_id,
                },
            )
        )
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine._grant_priority("A")
        engine._issue_priority("A")
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        for principal in ("pilot:A", "pilot:B", "pilot:C", "pilot:D"):
            result = scenario.accepted_action(self, session.act, principal, {"action_id": "pass"})

        self.assertIn(
            "Lifelink",
            engine._effective_card_data(controlled_b)["keywords"],
        )
        self.assertNotIn(
            "Lifelink",
            engine._effective_card_data(controlled_c)["keywords"],
        )
        rendered = json.dumps(session.packet("pilot:D", full=True), sort_keys=True)
        self.assertNotIn(controlled_b.object_id, rendered)
        self.assertNotIn(controlled_b.logical_object_id, rendered)
        replay = assert_saved_fixture_replay(self, session, "target-player-characteristic-record")
        self.assertEqual(4, replay["commands"])

    def test_malformed_fixed_characteristic_keywords_roll_back(self):
        for index, keywords in enumerate(
            (["Flying", "Flying"], ["Unsupported"])
        ):
            with self.subTest(keywords=keywords):
                session = self.session(6112011 + index)
                engine = session.engine
                self.creature(engine, "A", "Target")
                before = engine.state.to_dict()
                with self.assertRaisesRegex(
                    Exception,
                    "list|unique supported keywords",
                ):
                    engine.apply_effect(
                        {
                            "op": (
                                "modify_all_matching_permanents_"
                                "until_end_of_turn"
                            ),
                            "predicate": ObjectQuerySpec(
                                zones=("battlefield",),
                                controller="A",
                                types_all=("creature",),
                            ).to_dict(),
                            "power": 1,
                            "toughness": 1,
                            "keywords": keywords,
                        },
                        actor="A",
                    )
                self.assertEqual(before, engine.state.to_dict())

    def test_targeted_effect_expires_and_round_trips_without_private_projection(self):
        session = self.session(6112002)
        engine = session.engine
        creature = self.creature(engine, "A", "Target")
        engine.apply_effect(
            {
                "op": "modify_stats_until_end_of_turn",
                "card": creature.ref,
                "power": 2,
                "toughness": 1,
            },
            actor="A",
        )
        self.assertEqual(3, engine._numeric_stat(creature.object_id, "power"))
        restored = GameState.from_dict(engine.state.to_dict())
        self.assertEqual(
            engine.state.continuous_effects[0].fingerprint,
            restored.continuous_effects[0].fingerprint,
        )
        projected = StateProjector(self.db, engine.state)._snapshot("pilot:B")
        rendered = json.dumps(projected, sort_keys=True)
        self.assertNotIn("continuous_effects", rendered)
        self.assertNotIn(creature.object_id, rendered)
        public_object = next(
            value
            for value in projected["players"]["A"]["bf"]
            if value["id"] == creature.ref
        )
        self.assertEqual(3, public_object["p"])
        self.assertEqual(2, public_object["q"])
        self.assertEqual(1, expire_end_of_turn_continuous_effects(engine.state))
        self.assertEqual(1, engine._numeric_stat(creature.object_id, "power"))

    def test_exact_continuous_effects_compose_while_replacements_stay_residual(
        self,
    ):
        from quorune.opponent_discard_entry_model import OPPONENT_DISCARD_ENTRY_CAPABILITY

        session = self.session(6112006)
        engine = session.engine
        registry = load_default_capability_registry()
        liege = compile_oracle_card(
            self.db.lookup("Wilt-Leaf Liege"),
            capability_registry=registry,
            capability_profile="commander_review",
        )
        self.assertEqual("exact", liege.status, liege.material_residuals)
        replacement, = (node for node in liege.faces[0].nodes if node.kind == "replacement_effect")
        self.assertIn(OPPONENT_DISCARD_ENTRY_CAPABILITY, replacement.capability_dependencies)

        synthetic = characteristic_card(
            "If an opponent would make you discard this card, put it on the bottom of your library instead.",
            type_line="Creature — Test",
            name="Unowned discard destination witness",
            oracle_suffix=611208,
        )
        compiled = compile_oracle_card(
            synthetic, capability_registry=registry, capability_profile="commander_review",
        )
        self.assertNotEqual("exact", compiled.status)
        residual, = compiled.material_residuals
        self.assertEqual("replacement_effect", residual.kind)
        self.assertGreaterEqual(
            set(residual.blockers),
            {"replacement applicability", "self-replacement and prevention ordering"},
        )

        # Disturb and its source-local exile replacement close Drogskol.
        drogskol = compile_oracle_card(self.db.lookup("Drogskol Infantry // Drogskol Armaments"),
            capability_registry=registry, capability_profile="commander_review")
        self.assertEqual("exact", drogskol.status, drogskol.material_residuals)
        self.assertLessEqual({'casting.lifecycle.disturb_fixed_mana','zone.change.self_graveyard_exile'},
            {dependency for face in drogskol.faces for node in face.nodes for dependency in node.capability_dependencies})
        # The private reveal-or-tapped entry owner also closes Flamekin Village.
        village_ir = compile_oracle_card(
            self.db.lookup("Flamekin Village"),
            capability_registry=registry,
            capability_profile="commander_review",
        )
        self.assertEqual("exact", village_ir.status, village_ir.material_residuals)
        self.assertEqual((), village_ir.material_residuals)
        self.assertIn(
            "zone.entry.reveal_hand_or_tapped",
            {
                dependency
                for face in village_ir.faces
                for node in face.nodes
                for dependency in node.capability_dependencies
            },
        )

        target_ref = engine.create_token(
            "A",
            name="Residual-boundary creature",
            characteristics={
                "type_line": "Token Creature — Spirit",
                "colors": ["G", "W"],
                "power": "2",
                "toughness": "2",
                "keywords": [],
            },
        )[0]
        target = engine._resolve_object(
            "A", target_ref, zones={"battlefield"}
        )
        anthem = self.add_registered_card(
            engine,
            seat="A",
            name="Wilt-Leaf Liege",
            ref="ASSURANCE-ANTHEM",
        )
        aura = self.add_registered_card(
            engine,
            seat="A",
            name="Drogskol Infantry // Drogskol Armaments",
            ref="ASSURANCE-ARMAMENTS",
            active_face="Drogskol Armaments",
        )
        village = self.add_registered_card(
            engine,
            seat="A",
            name="Flamekin Village",
            ref="ASSURANCE-VILLAGE",
        )
        attach_objects(
            engine.state.cards,
            aura,
            target,
            source_timestamp=engine._next_zone_timestamp(),
        )
        engine.apply_effect(
            {
                "op": "grant_keyword_until_end_of_turn",
                "card": target.ref,
                "keyword": "Haste",
            },
            actor="A",
        )

        characteristics = engine._effective_card_data(target)
        self.assertEqual("6", characteristics["power"])
        self.assertEqual("6", characteristics["toughness"])
        self.assertIn("Haste", characteristics["keywords"])
        self.assertEqual("battlefield", anthem.zone)
        self.assertEqual(target.object_id, aura.attached_to)
        self.assertEqual("battlefield", village.zone)

    def test_malformed_mass_predicate_rolls_back_without_effect(self):
        session = self.session(6112003)
        before = session.engine.state.to_dict()
        with self.assertRaisesRegex(Exception, "Object query fields"):
            session.engine.apply_effect(
                {
                    "op": "modify_all_matching_permanents_until_end_of_turn",
                    "predicate": {"zones": ["battlefield"]},
                    "power": 1,
                    "toughness": 1,
                },
                actor="A",
            )
        self.assertEqual(before, session.engine.state.to_dict())

    def test_historical_checkpoint_without_journal_remains_explicitly_legacy(self):
        session = self.session(6112005)
        creature = self.creature(session.engine, "A", "Historical target")
        payload = session.engine.state.to_dict()
        payload.pop("continuous_effects")
        payload["cards"][creature.object_id]["annotations"]["until_end_of_turn"] = {"power": 2, "toughness": 1}
        restored = GameState.from_dict(payload)
        self.assertIsNone(restored.continuous_effects)
        self.assertNotIn("continuous_effects", restored.to_dict())
        projected = StateProjector(self.db, restored)._snapshot("pilot:B")
        public_object = next(value for value in projected["players"]["A"]["bf"] if value["id"] == creature.ref)
        self.assertEqual((3, 2), (public_object["p"], public_object["q"]))

    def test_temporary_effect_command_replays_exactly(self):
        session = self.session(6112004)
        engine = session.engine
        source = self.creature(engine, "A", "Source")
        program = SemanticProgram(
            key="test:locked-temporary-effect",
            label="Locked temporary effect",
            effects=[
                {
                    "op": "modify_stats_until_end_of_turn",
                    "card": "$source",
                    "power": 2,
                    "toughness": 2,
                }
            ],
            trust_level="provisional",
        )
        engine.semantics.put(program)
        engine.state.stack.append(
            StackItem(
                stack_id="locked-temporary-effect",
                ref="S-locked-temporary-effect",
                kind="triggered_ability",
                controller="A",
                label=program.label,
                semantic_key=program.key,
                source_object_id=source.object_id,
                visibility=["A", "B"],
                context={
                    "source_logical_object_id": source.logical_object_id
                },
            )
        )
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine._grant_priority("A")
        engine._issue_priority("A")
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        for principal in ("pilot:A", "pilot:B"):
            result = scenario.accepted_action(self, session.act, principal, {"action_id": "pass"})
        self.assertEqual(3, engine._numeric_stat(source.object_id, "power"))
        replay = assert_saved_fixture_replay(self, session, "continuous-duration-record")
        self.assertEqual(2, replay["commands"])

    def test_fixed_controlled_characteristic_command_replays_exactly(self):
        session = self.session(6112012)
        engine = session.engine
        source = self.creature(engine, "A", "Source")
        target = self.creature(engine, "A", "Target")
        program = SemanticProgram(
            key="test:locked-controlled-characteristics",
            label="Locked controlled characteristics",
            effects=[
                {
                    "op": "modify_all_matching_permanents_until_end_of_turn",
                    "predicate": ObjectQuerySpec(
                        zones=("battlefield",),
                        controller="A",
                        types_all=("creature",),
                        exclude_ref=source.ref,
                    ).to_dict(),
                    "power": 1,
                    "toughness": 1,
                    "keywords": ["Flying"],
                }
            ],
            trust_level="provisional",
        )
        self._resolve_and_replay_characteristics(session, source, program)
        target_data = engine._effective_card_data(target)
        self.assertEqual("2", target_data["power"])
        self.assertIn("Flying", target_data["keywords"])

    def test_declared_x_locks_three_creatures_and_replays(self):
        session = self.session(6112904)
        engine = session.engine
        source = self.creature(engine, "A", "Source")
        target = self.creature(engine, "A", "Target")
        ir = compile_oracle_card(
            activated_characteristic_card(
                "{1}: Creatures you control get +X/+X until end of turn, where "
                "X is the number of creatures you control."
            ),
            capability_registry=load_default_capability_registry(),
            capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status)
        program = SemanticProgram(
            key="test:locked-variable-characteristics",
            label="Locked variable characteristics",
            effects=list(ir.faces[0].nodes[0].effects),
            trust_level="provisional",
        )
        third = self.creature(engine, "A", "Third")
        opponent = self.creature(engine, "B", "Opponent")
        self._resolve_and_replay_characteristics(session, source, program)
        later = self.creature(engine, "A", "Later")
        for card in (source, target, third):
            self.assertEqual(4, engine._numeric_stat(card.object_id, "power"))
            self.assertEqual(4, engine._numeric_stat(card.object_id, "toughness"))
        for card in (later, opponent):
            self.assertEqual(1, engine._numeric_stat(card.object_id, "power"))
        expire_end_of_turn_continuous_effects(engine.state)
        self.assertEqual(1, engine._numeric_stat(target.object_id, "power"))

    def _resolve_and_replay_characteristics(self, session, source, program):
        engine = session.engine
        engine.semantics.put(program)
        engine.state.stack.append(
            StackItem(
                stack_id="locked-controlled-characteristics",
                ref="S-locked-controlled-characteristics",
                kind="triggered_ability",
                controller="A",
                label=program.label,
                semantic_key=program.key,
                source_object_id=source.object_id,
                visibility=["A", "B"],
                context={
                    "source_logical_object_id": source.logical_object_id
                },
            )
        )
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine._grant_priority("A")
        engine._issue_priority("A")
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        for principal in ("pilot:A", "pilot:B"):
            result = scenario.accepted_action(self, session.act, principal, {"action_id": "pass"})
        replay = assert_saved_fixture_replay(self, session, "controlled-characteristic-record")
        self.assertEqual(2, replay["commands"])


if __name__ == "__main__":
    unittest.main()


class EntryDeathShrinkNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from os import environ

        from common import ROOT
        from scripts.build_test_database import build_fixture_database

        cls.temporary = tempfile.TemporaryDirectory()
        fixtures = ROOT / "tests/fixtures"
        path = Path(cls.temporary.name) / "own-entry-death-shrink.sqlite3"
        target = Path(environ.get("QUORUNE_MASSACRE_GIRL_TEST_FIXTURE", fixtures / "massacre-girl-cards.json"))
        build_fixture_database([fixtures / "bound-effect-program-cards.json", target], path)
        attach_fixture_db_deck(
            cls,
            path,
            'Entry and death shrink',
            commander='Isamaru, Hound of Konda',
        )

    def scene(self, seed, *, mana=None):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Massacre Girl", zone="hand")
        private = self.add(game.engine, "Memnite", seat="D", zone="hand", ref="death-shrink-private-card")
        self.assertEqual("63e6cb7d-cc27-4200-85fc-ff6472318c1a", source.oracle_id)
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 3, "B": 2} if mana is None else mana)
        return game, source, private

    def current(self, game, card):
        return game.state.cards[card.object_id]

    def stats(self, game, card):
        return tuple(game.engine._numeric_stat(card.object_id, field) for field in ("power", "toughness"))

    def enter(self, game, source):
        self.cast(game, "A", source)
        self.resolve_top(game)
        self.assertEqual("battlefield", self.current(game, source).zone)
        item = game.state.stack[-1]
        self.assertEqual(("A", source.object_id, []), (item.controller, item.source_object_id, item.targets))
        return item

    def clocks(self, game):
        from quorune.rules.entry_death_shrink import DEATH_EVENT

        return [trigger for trigger in game.state.delayed_triggers if trigger.event_kind == DEATH_EVENT]

    def delayed(self, game):
        return [item for item in game.state.stack if item.context.get("delayed_trigger_ref")]

    def assert_private(self, game, private):
        for seat in "ABC":
            self.assertNotIn(private.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        self.assertIn(private.ref, json.dumps(game.packet("pilot:D", full=True)))

    def assert_rejected(self, game, seat, command):
        from quorune.record import authoritative_state_hash

        before = authoritative_state_hash(game.state)
        def projection(player):
            return StateProjector(self.db, game.state)._snapshot("pilot:" + player)

        projections = {player: projection(player) for player in "ABCD"}
        result = scenario.rejected_action_without_message(self, game.act, "pilot:" + seat, command)
        self.assertEqual(before, authoritative_state_hash(game.state))
        for player, original in projections.items():
            self.assertEqual(original, projection(player))
        return result

    def order(self, game):
        decision = game.state.pending_decision
        if decision is None or decision.kind != "trigger.order":
            return
        seat, = decision.actors
        rows = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["triggers"]
        command = {"action_id": "order", "triggers": [row["id"] for row in rows]}
        self.assert_rejected(game, "D", command)
        result = scenario.accepted_action(self, game.act, "pilot:" + seat, command)

    def test_actual_massacre_girl_simultaneous_deaths_and_menace(self):
        game, source, private = self.scene(60371101)
        victims = (self.add(game.engine, "Memnite", seat="B", ref="first-wave-b"),
                   self.add(game.engine, "Savannah Lions", seat="C"))
        sentinel = self.add(game.engine, "Darksteel Sentinel", seat="D")
        blockers = (self.add(game.engine, "Colossal Dreadmaw", seat="B"),
                    self.add(game.engine, "Pelakka Wurm", seat="B"))
        self.add(game.engine, "Fervor")
        self.checkpoint(game)
        self.enter(game, source)
        self.assertFalse(self.clocks(game))
        self.resolve_top(game)
        for card in victims:
            self.assertEqual("graveyard", self.current(game, card).zone)
        self.assertEqual((2, 2), self.stats(game, sentinel))
        self.order(game)
        self.assertEqual(2, len(self.delayed(game)))
        self.assertEqual({"A"}, {item.controller for item in self.delayed(game)})
        self.assert_private(game, private)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual((1, 1), self.stats(game, sentinel))
        self.resolve_top(game)
        self.assertEqual("graveyard", self.current(game, sentinel).zone)
        self.assertEqual(1, len(self.delayed(game)))
        self.resolve_top(game)
        self.assertEqual((4, 4), self.stats(game, source))
        self.assertEqual([(2, 2), (3, 3)], [self.stats(game, card) for card in blockers])
        self.assertEqual(1, len(self.clocks(game)))
        self.attack(game, [(source, "B")])
        self.until(game, lambda s: s.state.pending_decision is not None and s.state.pending_decision.kind == "combat.blockers")
        half = {"action_id": "block", "blocks": {blockers[0].ref: source.ref}}
        rejected = self.assert_rejected(game, "B", half)
        self.assertIn("menace", rejected.summary.casefold())
        accepted = game.act("pilot:B", {"action_id": "block", "blocks": {card.ref: source.ref for card in blockers}})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual({card.object_id for card in blockers}, set(game.state.combat.blockers[source.object_id]))
        self.replay(game, load=True)

    def test_actual_massacre_girl_ignores_prior_death_and_exile_and_ends_with_turn(self):
        from optional_result_followup_fixture import OptionalResultFollowupFixture

        game, source, private = self.scene(60371102, mana={"C": 4, "B": 2, "U": 1})
        first = self.add(game.engine, "Memnite", seat="C", ref="dead-before-clock")
        victim = self.add(game.engine, "Colossal Dreadmaw", seat="B")
        spare = self.add(game.engine, "Pelakka Wurm", seat="C")
        exiled = self.add(game.engine, "Darksteel Sentinel", seat="D")
        ring = self.add(game.engine, "Sol Ring", seat="D")
        bounce = self.add(game.engine, "Unsummon", zone="hand")
        murder = self.add(game.engine, "Murder", seat="B", zone="hand")
        later = self.add(game.engine, "Murder", seat="B", zone="hand", ref="murder-after-turn")
        swords = self.add(game.engine, "Swords to Plowshares", seat="C", zone="hand")
        naturalize = self.add(game.engine, "Naturalize", seat="C", zone="hand")
        for index, name in enumerate(("Swamp", "Swamp", "Wastes", "Swamp", "Swamp", "Wastes")):
            self.add(game.engine, name, seat="B", ref=f"death-shrink-response-land-{index}")
        for name in ("Wastes", "Plains", "Forest"):
            self.add(game.engine, name, seat="C")
        second = self.add(game.engine, "Murder", seat="B", zone="hand", ref="murder-after-source-left")
        self.checkpoint(game)
        initial = self.enter(game, source)
        original = initial.context["source_logical_object_id"]
        self.cast(game, "B", murder, [first.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", self.current(game, first).zone)
        self.assertFalse(self.clocks(game))
        self.assertFalse(self.delayed(game))
        self.cast_for(game, "A", bounce, [source.ref], reserve={})
        self.resolve_top(game)
        self.assertEqual("hand", self.current(game, source).zone)
        self.resolve_top(game)
        clock, = self.clocks(game)
        self.assertEqual(("A", original), (clock.controller, clock.source_logical_object_id))
        self.assertEqual((5, 5), self.stats(game, victim))
        self.assertFalse(self.delayed(game))
        self.cast(game, "C", swords, [exiled.ref])
        self.resolve_top(game)
        self.assertEqual("exile", self.current(game, exiled).zone)
        self.assertFalse(self.delayed(game))
        self.cast(game, "C", naturalize, [ring.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", self.current(game, ring).zone)
        self.assertFalse(self.delayed(game))
        self.cast(game, "B", second, [victim.ref])
        self.resolve_top(game)
        self.assertEqual(1, len(self.delayed(game)))
        self.assert_private(game, private)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual((5, 5), self.stats(game, spare))
        OptionalResultFollowupFixture.finish_turn(self, game)
        self.assertEqual((7, 7), self.stats(game, spare))
        self.cast(game, "B", later, [spare.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", self.current(game, spare).zone)
        self.assertFalse(self.delayed(game))
        self.replay(game, load=True)

    def test_actual_massacre_girl_returned_incarnation_has_separate_scope(self):
        game, source, private = self.scene(60371103, mana={"C": 4, "B": 2, "W": 1})
        blink = self.add(game.engine, "Cloudshift", zone="hand")
        body = self.add(game.engine, "Pelakka Wurm", seat="B")
        self.checkpoint(game)
        previous = self.enter(game, source).context["source_logical_object_id"]
        self.cast_for(game, "A", blink, [source.ref], reserve={})
        self.resolve_top(game)
        returned = self.current(game, source).logical_object_id
        self.assertNotEqual(previous, returned)
        self.assertEqual((4, 4), self.stats(game, source))
        self.resolve_top(game)
        self.assertEqual((4, 4), self.stats(game, source))
        self.assertEqual((6, 6), self.stats(game, body))
        self.resolve_top(game)
        self.assertEqual((3, 3), self.stats(game, source))
        self.assertEqual((5, 5), self.stats(game, body))
        self.assertEqual({previous, returned}, {trigger.source_logical_object_id for trigger in self.clocks(game)})
        self.assert_private(game, private)
        self.replay(game, load=True)

    def test_actual_massacre_girl_control_change_and_later_creature_entries(self):
        game, source, private = self.scene(60371104, mana={"C": 5, "B": 2, "W": 1, "G": 1})
        theft = self.add(game.engine, "Act of Treason", seat="B", zone="hand")
        self.add(game.engine, "Vedalken Orrery", seat="B")
        fresh = self.add(game.engine, "Raise the Alarm", zone="hand")
        village = self.add(game.engine, "Treetop Village")
        self.assert_closed(game, village)
        victim = self.add(game.engine, "Darksteel Sentinel", seat="C")
        survivor = self.add(game.engine, "Pelakka Wurm", seat="D")
        murder = self.add(game.engine, "Murder", seat="C", zone="hand")
        for seat, names in (("B", ("Wastes", "Wastes", "Mountain")),
                            ("C", ("Swamp", "Swamp", "Wastes", "Swamp", "Swamp", "Wastes"))):
            for index, name in enumerate(names):
                self.add(game.engine, name, seat=seat, ref=f"death-shrink-{seat}-mana-{index}")
        self.checkpoint(game)
        origin = self.enter(game, source).context["source_logical_object_id"]
        self.cast(game, "B", theft, [source.ref])
        self.resolve_top(game)
        self.assertEqual(("B", origin), (self.current(game, source).controller, self.current(game, source).logical_object_id))
        self.resolve_top(game)
        self.assertEqual((4, 4), self.stats(game, source))
        self.assertEqual((6, 6), self.stats(game, survivor))
        self.cast_for(game, "A", fresh, reserve={})
        self.resolve_top(game)
        soldiers = [card for card in game.state.cards.values() if card.zone == "battlefield" and card.is_token]
        self.assertEqual([(1, 1), (1, 1)], [self.stats(game, card) for card in soldiers])
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        ability, = (row for row in actions if row["id"].startswith("activate:" + village.ref + ":")
                    and row.get("cost_summary", {}).get("m"))
        activated = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": ability["id"], "pay": "auto"})
        self.resolve_top(game)
        self.assertEqual((3, 3), self.stats(game, village))
        self.cast(game, "C", murder, [source.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", self.current(game, source).zone)
        self.assertEqual(("A", origin), (self.delayed(game)[0].controller,
                                        self.delayed(game)[0].context["source_logical_object_id"]))
        self.resolve_top(game)
        self.order(game)
        self.assertEqual(2, len(self.delayed(game)))
        self.assertFalse(any(card.zone == "battlefield" and card.is_token for card in game.state.cards.values()))
        self.assertEqual((5, 5), self.stats(game, survivor))
        self.assert_private(game, private)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((1, 1), self.stats(game, survivor))
        self.assertEqual("graveyard", self.current(game, village).zone)
        self.assertEqual("graveyard", self.current(game, victim).zone)
        self.replay(game, load=True)

    def test_entry_death_shrink_parser_and_runtime_authority_fail_closed(self):
        from quorune.rules.entry_death_shrink import (
            CAPABILITY, FIELD, entry_death_shrink_program_dependencies,
        )

        record = self.db.lookup("Massacre Girl")
        original = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", original.status, original.material_residuals)
        for old, new in (("each creature other than Massacre Girl", "each creature other than another creature"),
                         ("Whenever a creature dies", "Whenever an opponent's creature dies"),
                         ("gets -1/-1 until end of turn. Whenever", "gets -2/-1 until end of turn. Whenever"),
                         ("Whenever a creature dies this turn", "Whenever a creature dies next turn")):
            with self.subTest(phrase=new):
                altered = replace(record, oracle_text=record.oracle_text.replace(old, new))
                compiled = compile_oracle_card(altered, capability_registry=self.registry, capability_profile="commander_review")
                self.assertNotEqual("exact", compiled.status)
        with patch("quorune.compiler.entry_death_shrink._BODY") as parser:
            parser.fullmatch.return_value = None
            mutant = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
            self.assertNotEqual("exact", mutant.status)
        game, source, _ = self.scene(60371105)
        program, = [p for p in game.engine.semantics.programs_for_oracle(source.oracle_id) if CAPABILITY in p.capability_dependencies]
        self.assertIn(CAPABILITY, entry_death_shrink_program_dependencies(program))
        with self.assertRaises(ValueError):
            entry_death_shrink_program_dependencies(replace(program, event="permanent.enter"))
        effect = copy.deepcopy(program.to_dict()["effects"][0])
        effect[FIELD]["schema_version"] = True
        with self.assertRaises(ValueError):
            entry_death_shrink_program_dependencies(replace(program, effects=(effect,)))


class OpponentCreatureSetNativeTests(InheritedNativeFixture, unittest.TestCase):
    """CR 115.1a, 608.2b and 611.2c. Target one opponent, snapshot their creatures on resolution."""

    stats = EntryDeathShrinkNativeTests.stats
    assert_private = EntryDeathShrinkNativeTests.assert_private

    @classmethod
    def setUpClass(cls):
        from common import ROOT
        from fixture_db_support import write_fixture_card_subset
        from native_database_fixture import finish_bound_native_database
        from scripts.build_test_database import build_fixture_database

        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests" / "fixtures"
        shared = json.loads((fixtures / "shared-card-records.json").read_bytes())["cards"]
        support = ("Swamp", "Ashcoat Bear", "Gladecover Scout", "Runeclaw Bear", "Ivory Mask",
                   "Raging Goblin", "Cremate", "Counterspell")
        legalities = {
            "alchemy": "legal", "brawl": "legal", "commander": "legal", "competitivebrawl": "legal",
            "duel": "legal", "future": "legal", "gladiator": "legal", "historic": "legal",
            "legacy": "legal", "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
            "pauper": "not_legal", "paupercommander": "not_legal", "penny": "not_legal", "pioneer": "legal",
            "predh": "not_legal", "premodern": "not_legal", "standard": "legal", "standardbrawl": "legal",
            "timeless": "legal", "tlr": "legal", "vintage": "legal",
        }
        common = {
            "mana_cost": "{2}{B}", "cmc": 3.0, "type_line": "Instant", "layout": "normal",
            "power": None, "toughness": None, "loyalty": None, "defense": None,
            "colors": ["B"], "color_identity": ["B"], "produced_mana": [], "faces": [],
        }
        shrink = "Creatures target opponent controls get -1/-1 until end of turn."
        cards = [
            {
                **common, "oracle_id": "b793141d-581c-4cc7-b09f-1fe8bd5536c5", "name": "Neutralize the Guards",
                "oracle_text": shrink + " Surveil 2. (Look at the top two cards of your library, then put any number "
                              "of them into your graveyard and the rest on top of your library in any order.)",
                "keywords": ["Surveil"], "released_at": "2024-04-19",
                "legalities": {**legalities, "alchemy": "not_legal", "future": "not_legal"},
            },
            {
                **common, "oracle_id": "fc0abdf3-3a88-4cb2-ba79-35fcaebbf7d2", "name": "Wail of War",
                "oracle_text": "Choose one —\n• " + shrink
                               + "\n• Return up to two target creature cards from your graveyard to your hand.",
                "keywords": [], "released_at": "2025-04-11", "legalities": legalities,
            },
        ]
        fixture = folder / "opponent-creature-sets.json"
        fixture.write_text(json.dumps({
            "schema_version": 1,
            "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
            "cards": [*cards, *(shared[name] for name in support)],
            "rulings": [],
        }), encoding="utf-8")
        path = folder / "opponent-creature-sets.sqlite3"
        # Veil's reviewed spell and its current generated program share both source pins.
        veil = write_fixture_card_subset(fixtures, folder, "veil-color-spell-protection-cards.json", {"Veil of Summer"})
        build_fixture_database([fixtures / "bound-effect-program-cards.json", fixture, veil], path)
        finish_bound_native_database(cls, path, deck_name="Target opponent's creatures")

    def test_exact_opponent_only_scope_and_independent_followup_authority(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime

        game = self.session(6112300)
        for name, modal in (("Neutralize the Guards", False), ("Wail of War", True)):
            with self.subTest(card=name):
                record = self.db.lookup(name, fuzzy=False)
                options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertEqual((), ir.material_residuals)
                face, = ir.faces
                node, = face.nodes
                self.assertEqual(record.oracle_text, record.oracle_text[node.span.start:node.span.end])
                if modal:
                    self.assertEqual(1, node.target_schema["mode_count"])
                    modes = node.target_schema["modes"]
                    self.assertEqual(["mode_1", "mode_2"], list(modes))
                    schema = {k: v for k, v in modes["mode_1"].items() if k not in ("effects", "mechanics")}
                    shrink, = modes["mode_1"]["effects"]
                    self.assertEqual(2, modes["mode_2"]["up_to"])
                    returned, = modes["mode_2"]["effects"]
                    self.assertEqual("return_graveyard_targets_to_owner_hand", returned["op"])
                    followup = "choice.modal.fixed_one"
                else:
                    self.assertEqual("closed-effect-program-v1", node.template_id)
                    self.assertIn("resolution.effect_program.closed_components", node.capability_dependencies)
                    schema = node.target_schema
                    shrink, surveil = node.effects
                    self.assertEqual({"op": "surveil", "player": "$controller", "count": 2}, surveil)
                    followup = "library.surveil.fixed_controller"
                self.assertEqual({"zones": ["player"], "categories": ["player"],
                                  "player_relation": "opponent", "count": 1}, schema)
                self.assertEqual("modify_all_matching_permanents_until_end_of_turn", shrink["op"])
                self.assertEqual((-1, -1), (shrink["power"], shrink["toughness"]))
                query = ObjectQuerySpec.from_dict(shrink["predicate"])
                self.assertEqual(ObjectQuerySpec(zones=("battlefield",), controller="$target.0",
                                                 types_all=("creature",)), query)
                for patch_fields in ({"count": True}, {"count": 2}, {"player_relation": "controller"},
                                     {"zones": ["battlefield"]}, {"optional": True}):
                    self.assertFalse(fixed_resolution_characteristic_query_is_closed(
                        query, target_schema={**schema, **patch_fields},
                    ))
                unsupported = replace(
                    record, oracle_text=record.oracle_text.replace("target opponent", "two target opponents"),
                )
                self.assertNotEqual("exact", compile_oracle_card(unsupported, **options).status)

                source = self.add(game.engine, name, zone="hand")
                self.assert_closed(game, source)
                program, = game.engine.semantics.programs_for_oracle(source.oracle_id)
                self.assertTrue(game.engine.semantic_program_is_current_trusted(program))
                binding = {"capability_registry": self.registry, "profile": "commander_review"}
                bound = bind_semantic_program_runtime(program, **binding)
                self.assertTrue(bound["strict"], bound)
                required = ("continuous.resolution.fixed_characteristics_until_end_of_turn", followup)
                if not modal:
                    required += ("resolution.effect_program.closed_components",)
                for cap in required:
                    self.assertIn(cap, program.capability_dependencies)
                    self.assertIn(cap, bound["required_registered_capabilities"])
                    deps = tuple(c for c in program.capability_dependencies if c != cap)
                    reduced = replace(program, capability_dependencies=deps,
                                      capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
                    refused = bind_semantic_program_runtime(reduced, **binding)
                    self.assertFalse(refused["strict"], refused)
                    self.assertIn("capability:undeclared_runtime_dependency:" + cap, refused["blockers"])

    def _scene(self, seed, name):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        spell = self.add(game.engine, name, zone="hand")
        private = self.add(game.engine, "Counterspell", zone="hand", seat="D", ref="opponent-set-private")
        for i in range(3):
            self.add(game.engine, "Swamp", ref=f"opponent-set-land-{i}")
        return game, spell, private

    def _reject(self, game, seat, command):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + seat, command)

    def _cast_shrink(self, game, spell, *, modal):
        self.add(game.engine, "Ivory Mask", seat="D")
        scenario.prepare_checkpoint(self, game, spell)
        offer = self.action(game, "A", spell)
        schema = offer["target_schema"]
        if modal:
            schema, = schema["mode_schemas"]["mode_1"]["groups"]
        self.assertEqual({"B", "C"}, set(schema["legal_refs"]))
        command = {"action_id": offer["id"], "targets": ["B"], "pay": "auto"}
        if modal:
            command["modes"] = ["mode_1"]
        self._reject(game, "C", command)
        for targets in ([], ["A"], ["D"], ["B", "C"]):
            self._reject(game, "A", {**command, "targets": targets})
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual(["B"], game.state.stack[-1].targets)
        return game.state.stack[-1].ref

    def _surveil(self, game, top, below):
        from quorune.semantic_choices.defaults import default_semantic_choice_registry
        from quorune.semantic_choices.surveil import SurveilChoiceHandler

        self.assertEqual("semantic.choice", game.state.pending_decision.kind)
        registry = default_semantic_choice_registry()
        descriptor = registry.describe_exact_choice(SurveilChoiceHandler())
        self.assertEqual(["library.surveil.fixed_controller"], descriptor["capability_dependencies"])
        handler, pending = registry.decode_continuation(game.state.pending_decision.continuation)
        self.assertIs(handler, registry.handler_for_operation("surveil"))
        self.assertEqual(("choice.library.surveil.v1", 1), (pending.handler_id, pending.handler_version))
        self.assertEqual(game.state.stack[-1].ref, pending.stack_ref)
        choice = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual([top.ref, below.ref], [row["id"] for row in choice["objects"]])
        for seat in "BCD":
            packet = game.packet("pilot:" + seat, full=True)
            self.assertIsNone(packet["decision"])
            for card in (top, below):
                self.assertNotIn(card.ref, json.dumps(packet))
        command = {"action_id": "choose", "cards": {"top": [below.ref], "graveyard": [top.ref]}}
        self._reject(game, "B", command)
        self._reject(game, "A", {"action_id": "choose", "cards": {"top": [top.ref], "graveyard": [top.ref]}})
        game = self.replay(game, load=True)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(below.object_id, game.state.players["A"].zones["library"][-1])
        self.assertIn(top.object_id, game.state.players["A"].zones["graveyard"])
        event, = (event for event in game.state.events if event.code == "library.surveil")
        self.assertEqual((2, [top.ref]), (event.details["looked_count"], event.details["objects"]))
        for seat in "BCD":
            self.assertNotIn(below.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        return game

    def test_both_spells_snapshot_one_opponents_creatures_and_expire_in_cleanup(self):
        for modal, name in ((False, "Neutralize the Guards"), (True, "Wail of War")):
            with self.subTest(card=name):
                game, spell, private = self._scene(6112301 + modal, name)
                own = self.add(game.engine, "Grizzly Bears")
                victim = self.add(game.engine, "Runeclaw Bear", seat="B")
                protected = self.add(game.engine, "Gladecover Scout", seat="B")
                other = self.add(game.engine, "Grizzly Bears", seat="C", ref="other-controller")
                early = self.add(game.engine, "Ashcoat Bear", seat="B", zone="hand", ref="before-resolution")
                late = self.add(game.engine, "Ashcoat Bear", seat="B", zone="hand", ref="after-resolution")
                for i in range(4):
                    self.add(game.engine, "Forest", seat="B", ref=f"flash-land-{i}")
                below = self.add(game.engine, "Grizzly Bears", zone="library", ref="second-private-look")
                top = self.add(game.engine, "Runeclaw Bear", zone="library", ref="first-private-look")
                self._cast_shrink(game, spell, modal=modal)
                self.cast_for(game, "B", early)
                self.resolve_top(game)
                game = self.replay(game, load=True)
                decision = self.resolve(game)
                self.assertEqual((1, 1), self.stats(game, victim))
                self.assertEqual((1, 1), self.stats(game, early))
                self.assertEqual((2, 2), self.stats(game, own))
                self.assertEqual((2, 2), self.stats(game, other))
                if modal:
                    self.assertIsNone(decision)
                    self.assertEqual(top.object_id, game.state.players["A"].zones["library"][-1])
                else:
                    game = self._surveil(game, top, below)
                self.assertEqual("graveyard", game.state.cards[protected.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                self.cast_for(game, "B", late)
                self.assertIsNone(self.resolve(game))
                self.assertEqual((2, 2), self.stats(game, late))
                self.assertEqual((1, 1), self.stats(game, early))
                turn = game.state.turn_sequence
                self.until(game, lambda current: current.state.turn_sequence > turn)
                for card in (victim, early, late):
                    self.assertEqual((2, 2), self.stats(game, card))
                self.assert_private(game, private)
                self.replay(game, load=True)

    def test_opponent_gaining_hexproof_in_response_prevents_the_modifier_and_surveil(self):
        game, spell, private = self._scene(6112303, "Neutralize the Guards")
        creature = self.add(game.engine, "Grizzly Bears", seat="B")
        veil = self.add(game.engine, "Veil of Summer", zone="hand", seat="B")
        forest = self.add(game.engine, "Forest", seat="B")
        self.assert_closed(game, veil)
        ref = self._cast_shrink(game, spell, modal=False)
        library = list(game.state.players["A"].zones["library"])
        self.cast_for(game, "B", veil)
        self.resolve_top(game)
        self.assertTrue(game.state.cards[forest.object_id].tapped)
        self.assertEqual("graveyard", game.state.cards[veil.object_id].zone)
        self.assertTrue(any(e.code == "effect.temporary_spell_and_hexproof_permissions"
                            and e.details["player"] == "B" and "B" in e.details["colors"]
                            for e in game.state.events))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(any(e.details.get("stack") == ref and e.details.get("reason") == "all targets illegal on resolution"
                            for e in game.state.events))
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.assertEqual((2, 2), self.stats(game, creature))
        self.assertEqual(library, game.state.players["A"].zones["library"])
        self.assertFalse(any(e.code == "library.surveil" for e in game.state.events))
        self.assert_private(game, private)
        self.replay(game, load=True)

    def test_return_mode_uses_zero_to_two_distinct_own_creature_cards_and_rechecks_each(self):
        for count, exile_first in ((0, False), (1, False), (2, False), (1, True), (2, True)):
            with self.subTest(count=count, exile_first=exile_first):
                game, spell, private = self._scene(6112310 + 2 * count + exile_first, "Wail of War")
                creatures = [self.add(game.engine, name, zone="graveyard") for name in
                             ("Grizzly Bears", "Runeclaw Bear", "Raging Goblin")]
                noncreature = self.add(game.engine, "Generic Bound Growth", zone="graveyard")
                foreign = self.add(game.engine, "Generic Bound Body", zone="graveyard", seat="B")
                body = self.add(game.engine, "Generic Bound Body", seat="B", ref="unaffected-by-return")
                if exile_first:
                    removal = self.add(game.engine, "Cremate", zone="hand", seat="B")
                    self.add(game.engine, "Swamp", seat="B", ref="response-land")
                scenario.prepare_checkpoint(self, game, spell)
                offer = self.action(game, "A", spell)
                self.assertEqual(["mode_1", "mode_2"], offer["target_schema"]["legal_modes"])
                refs = [c.ref for c in creatures]
                group, = offer["target_schema"]["mode_schemas"]["mode_2"]["groups"]
                self.assertEqual(set(refs), set(group["legal_refs"]))
                command = {"action_id": offer["id"], "pay": "auto", "modes": ["mode_2"], "targets": refs[:count]}
                if count == 0:
                    for targets in (refs, refs[:1] * 2, [noncreature.ref], [foreign.ref], ["B"]):
                        self._reject(game, "A", {**command, "targets": targets})
                    for modes in ([], ["mode_1", "mode_2"]):
                        self._reject(game, "A", {**command, "modes": modes})
                scenario.accepted_action(self, game.act, "pilot:A", command)
                item, = game.state.stack
                self.assertEqual(["mode_2"], item.modes)
                if exile_first:
                    self.cast_for(game, "B", removal, refs[:1])
                    self.resolve_top(game)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                resolved = any(e.code == "stack.resolve" and e.details.get("stack") == item.ref
                               for e in game.state.events)
                self.assertEqual(not (count == 1 and exile_first), resolved)
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                for index, card in enumerate(creatures):
                    zone = "hand" if index < count else "graveyard"
                    if exile_first and index == 0:
                        zone = "exile"
                    self.assertEqual(zone, game.state.cards[card.object_id].zone)
                    self.assertIn(card.object_id, game.state.players["A"].zones[zone])
                for card in (noncreature, foreign):
                    self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
                self.assertEqual((2, 6), self.stats(game, body))
                self.assert_private(game, private)
                self.replay(game, load=True)
