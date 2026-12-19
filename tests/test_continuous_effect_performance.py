from __future__ import annotations

from copy import deepcopy
from types import SimpleNamespace
import unittest
from unittest import mock

from quorune.ability_fragments import StaticComponentSpec
from quorune.characteristic_evaluation_host import CharacteristicEvaluationHostMixin
from quorune.characteristic_read_frames import characteristic_read_frame
from quorune.card_programs.runtime import (
    ContinuousEffectCollectionMetrics,
    collect_card_program_continuous_effects,
)
from quorune.continuous_effects import (
    CharacteristicState,
    ContinuousEffect,
    ContinuousOperation,
    Layer,
    evaluate_continuous_effects,
)
from quorune.object_predicate import ObjectQuerySpec
from quorune.model import CardInstance, PlayerState
from quorune.static_component_scope import StaticComponentApplicabilitySpec, StaticComponentScopeSpec
from scripts.benchmark_continuous_effects import _source_hash_bytes


def _descriptor() -> dict:
    return {
        "handler_id": "continuous.anthem.power_toughness.v1",
        "schema_version": 1,
        "event": "characteristics.evaluate",
        "condition": {
            "target_controller": "source_controller",
            "target_subtypes_all": ["thopter"],
        },
        "modifier": {"power": 1, "toughness": 1},
    }


def _fixture(*, players: int, permanents_per_player: int, descriptors: int = 1):
    seats = [chr(ord("A") + index) for index in range(players)]
    cards = {}
    player_rows = {}
    programs = {}
    for seat in seats:
        battlefield = []
        for index in range(permanents_per_player):
            object_id = f"{seat}-{index}"
            oracle_id = f"oracle-{seat}-{index}"
            battlefield.append(object_id)
            cards[object_id] = CardInstance(
                object_id=object_id,
                ref=f"P-{seat}-{index}",
                oracle_id=oracle_id,
                printed_name="Performance fixture source",
                controller=seat,
                owner=seat,zone='battlefield',
                phased_out=False,
                zone_timestamp=index,
            )
            programs[oracle_id] = (
                SimpleNamespace(
                    key=f"program:{oracle_id}",
                    provenance={},
                    handlers=[_descriptor() for _ in range(descriptors)],
                ),
            )
        player_rows[seat] = PlayerState(seat=seat, name=f"Performance {seat}")
        player_rows[seat].zones["battlefield"] = battlefield
    state = SimpleNamespace(
        turn_order=seats,
        players=player_rows,
        cards=cards,
    )

    class Semantics:
        def runtime_handler_programs_for_oracle(
            self, oracle_id, *, active_zone, event
        ):
            if active_zone != "battlefield" or event != "characteristics.evaluate":
                raise AssertionError("unexpected collection query")
            return programs.get(oracle_id, ())

    return state, Semantics()


class ContinuousEffectPerformanceTests(unittest.TestCase):
    def test_static_presence_reuses_board_resolution_reads_within_a_frame(self):
        from quorune import static_component_participation as owner
        from quorune.continuous_effects import ContinuousEffectDuration

        first = SimpleNamespace(effect_id="one", layer=Layer.ABILITY, source_present=True,
                                duration=ContinuousEffectDuration.WHILE_SOURCE_PRESENT)
        second = SimpleNamespace(effect_id="two", layer=Layer.ABILITY, source_present=True,
                                 duration=ContinuousEffectDuration.WHILE_SOURCE_PRESENT)
        candidates = (first, second)
        cards = {key: SimpleNamespace(zone="battlefield", object_id=key) for key in ("A", "B")}
        plan = mock.Mock(return_value=(candidates, {"one": ("A", "p1"), "two": ("B", "p2")}))
        host = SimpleNamespace(
            state=SimpleNamespace(cards=cards), card_record=lambda *_: None,
            _static_component_candidate_plan=plan,
            _static_component_presence_at_ability_start=lambda *_: True,
            _compiled_base_characteristics=lambda *a, **k: {},
            _apply_layered_characteristic_annotations=lambda *a, **k: {},
        )
        with (
            mock.patch.object(owner, "active_resolution_effects", return_value=()) as reads,
            mock.patch.object(owner, "ordered_static_source_candidates", return_value=candidates),
            mock.patch.object(owner, "current_source_designations", return_value={}),
            mock.patch.object(owner, "static_component_keys", return_value=("p1", "p2")),
        ):
            with characteristic_read_frame(host):
                self.assertTrue(owner.static_component_presence_at_ability_start(host, cards["A"], "p1"))
                self.assertTrue(owner.static_component_presence_at_ability_start(host, cards["B"], "p2"))
                self.assertEqual(2, reads.call_count)
                plan.assert_called_once_with()
            first.source_present = False
            with characteristic_read_frame(host):
                self.assertFalse(owner.static_component_presence_at_ability_start(host, cards["A"], "p1"))
                self.assertEqual(4, reads.call_count)

    def test_native_static_selection_observes_replaced_board_and_exact_false(self):
        from quorune.native_rules import native

        one = SimpleNamespace(effect_id="one", layer=Layer.ABILITY)
        two = SimpleNamespace(effect_id="two", layer=Layer.ABILITY)
        three = SimpleNamespace(effect_id="three", layer=Layer.TYPE)
        calls = []
        host = SimpleNamespace(state=SimpleNamespace(cards={"first": "original", "second": "old"}))

        def present(source, key):
            calls.append((source, key))
            if key == "one":
                host.state = SimpleNamespace(cards={"second": "new"})
                return False
            return 0

        host._static_component_presence_at_ability_start = present
        self.assertEqual((two, three), native.select_eligible_static_effects(
            (one, two, three), {"one": ("first", "one"), "two": ("second", "two")}, host, Layer.ABILITY,
        ))
        self.assertEqual([("original", "one"), ("new", "two")], calls)

    def test_native_printed_face_preparation_retains_order_and_rejects_custom_values(self):
        from quorune.native_rules import native

        faces = ({"name": "First"}, {"name": "Second"}, {})
        self.assertEqual(("First", ("First", "Second", "front")), native.prepared_activation_faces(faces, None))
        self.assertEqual(("Second", ("First", "Second", "front")), native.prepared_activation_faces(faces, "Second"))
        self.assertIsNone(native.prepared_activation_faces(({"name": 42},), None))

    def test_owned_characteristic_projection_keeps_aliases_without_exposing_other_fields(self):
        from quorune.characteristic_read_frames import select_owned_characteristics

        shared = ["same"]
        fields = {"keywords": shared, "colors": shared, "activated_abilities": [object()]}
        projected = select_owned_characteristics(fields, ("keywords", "colors", "missing"), None)
        self.assertEqual({"keywords": ["same"], "colors": ["same"]}, projected)
        self.assertIs(projected["keywords"], projected["colors"])
        self.assertIs(projected["keywords"], shared)
        self.assertIsNot(projected, fields)

    def test_native_granted_trigger_matching_keeps_physical_grant_order(self):
        from quorune.ability_fragments import granted_triggered_specs_for_event

        class Grant:
            def __init__(self, event):
                self.event = event

        from quorune.native_rules import native
        first, other, second = Grant("fixture.event.self"), Grant("other"), Grant("fixture.event")
        observed = native.AbilityFragmentModels.grants_for_event((first, other, second, first), Grant, "fixture.event")
        self.assertEqual((first, second, first), observed)
        self.assertEqual((), granted_triggered_specs_for_event((), "fixture.event"))

    def test_empty_static_catalog_proof_refreshes_and_leaves_custom_readers_alone(self):
        from quorune.characteristic_read_frames import pinned_oracle_program_reads
        from quorune.compiled_ability_fragments import stock_static_catalog_is_empty
        from quorune.semantics import SemanticProgram, SemanticRegistry

        semantics = SemanticRegistry(include_builtin_packs=False)
        oracle = "fixture:static-source"
        source = SimpleNamespace(zone="battlefield", face_down=False)
        with pinned_oracle_program_reads(semantics):
            self.assertTrue(stock_static_catalog_is_empty(semantics, source, oracle))
            semantics.put(SemanticProgram(
                "fixture:spell", "Fixture spell", oracle_id=oracle, ability_id="spell:front",
            ))
            self.assertTrue(stock_static_catalog_is_empty(semantics, source, oracle))
            semantics.put(SemanticProgram(
                "fixture:program", "Fixture program", oracle_id=oracle, ability_id="ability:fixture",
                event="activate", active_zone="battlefield",
            ))
            self.assertFalse(stock_static_catalog_is_empty(semantics, source, oracle))
        with mock.patch.object(semantics, "_oracle_candidates",
                               side_effect=AssertionError("Custom reader was bypassed")) as override:
            self.assertFalse(stock_static_catalog_is_empty(semantics, source, oracle))
            override.assert_not_called()

    def test_banding_removal_and_prohibition_keep_legendary_banding_rules(self):
        from quorune.banding_model import LEGENDARY_BANDING_KEYWORD

        for operation in ("remove_ability", "prohibit_ability"):
            with self.subTest(operation=operation):
                base = CharacteristicState("Fixture", abilities=["Flying", LEGENDARY_BANDING_KEYWORD])
                effect = ContinuousEffect(
                    "fixture:lose-banding", "fixture", Layer.ABILITY, "6", 1,
                    (ContinuousOperation(operation, "Banding"),),
                )
                effects = (effect,)
                if operation == "prohibit_ability":
                    effects += (ContinuousEffect(
                        "fixture:regain-banding", "fixture", Layer.ABILITY, "6", 2,
                        (ContinuousOperation("add_ability", LEGENDARY_BANDING_KEYWORD),),
                    ),)
                evaluate_continuous_effects(base, effects)
                self.assertEqual(["Flying"], base.abilities)

    def test_static_source_reads_load_compatibility_only_for_a_missing_direct_key(self):
        from quorune.card_programs.runtime import _applicable_static_programs

        def program(key):
            return SimpleNamespace(
                key=key, handlers=[{}], active_zone="battlefield",
                event="characteristics.evaluate", ability_id="static:fixture",
            )

        direct, legacy = program("a"), program("z")
        registry = SimpleNamespace(
            runtime_handler_compatibility_enabled=False,
            get={"a": direct}.get,
            runtime_handler_programs_for_oracle=mock.Mock(return_value=[legacy]),
        )
        source = SimpleNamespace(oracle_id="fixture", annotations={})
        self.assertEqual((direct,), _applicable_static_programs(registry, source, ["a", "a", "", 42]))
        registry.runtime_handler_programs_for_oracle.assert_not_called()

        self.assertEqual((direct, legacy), _applicable_static_programs(registry, source, ["z", "a", "z"]))
        registry.runtime_handler_programs_for_oracle.assert_called_once_with(
            "fixture", active_zone="battlefield", event="characteristics.evaluate",
        )
        registry.runtime_handler_programs_for_oracle.reset_mock()
        registry.runtime_handler_compatibility_enabled = True
        self.assertEqual((direct,), _applicable_static_programs(registry, source, ["a"]))
        registry.runtime_handler_programs_for_oracle.assert_called_once()

    def test_empty_static_source_avoids_fragment_partition_and_validates_designations(self):
        from quorune.card_programs import runtime
        from quorune.permanent_designations import PermanentDesignationError

        registry = SimpleNamespace(runtime_handler_programs_for_oracle=mock.Mock(return_value=[]))
        source = SimpleNamespace(zone="battlefield", oracle_id="fixture", annotations={})
        with mock.patch.object(runtime, "static_component_keys", side_effect=AssertionError("empty partition")):
            self.assertEqual((), runtime._continuous_programs_for_source(registry, source, lambda _source: ()))
            registry.runtime_handler_programs_for_oracle.assert_called_once_with(
                "fixture", active_zone="battlefield", event="characteristics.evaluate",
            )
            source.class_level = True
            with self.assertRaises(PermanentDesignationError):
                runtime._continuous_programs_for_source(registry, source, lambda _source: ())

    def test_battlefield_annotation_fragments_keep_live_precedence_and_grants(self):
        from quorune.card_programs import runtime

        native = runtime._NATIVE_ANNOTATED_STATIC_FRAGMENTS
        if native is None:
            self.skipTest("native battlefield annotation reader is unavailable")
        copied, printed, token, grant = map(StaticComponentSpec, ("copied", "object", "token", "granted"))
        annotations = {
            "copy_overrides": {"ability_fragments": [copied]},
            "object_characteristics": {"ability_fragments": (printed,)},
            "token_characteristics": {"ability_fragments": [token]},
            "granted_ability_fragments": [grant],
        }
        source = SimpleNamespace(annotations=annotations)
        self.assertEqual((copied, grant), native(annotations))
        self.assertEqual(("copied", "granted"), runtime._annotated_static_component_keys(source))
        annotations["copy_overrides"]["ability_fragments"].clear()
        self.assertEqual(("granted",), runtime._annotated_static_component_keys(source))
        del annotations["copy_overrides"]["ability_fragments"]
        self.assertEqual(("granted", "object"), runtime._annotated_static_component_keys(source))
        annotations["object_characteristics"].clear()
        self.assertEqual(("granted", "token"), runtime._annotated_static_component_keys(source))
        with mock.patch.object(runtime, "_NATIVE_ANNOTATED_STATIC_FRAGMENTS", None):
            self.assertEqual(("granted", "token"), runtime._annotated_static_component_keys(source))

    def test_battlefield_annotation_reader_declines_before_custom_key_and_iterable_hooks(self):
        from quorune.card_programs import runtime

        native = runtime._NATIVE_ANNOTATED_STATIC_FRAGMENTS
        if native is None:
            self.skipTest("native battlefield annotation reader is unavailable")
        callbacks = []

        class ObservedKey(str):
            __hash__ = str.__hash__

            def __eq__(self, other):
                callbacks.append(other)
                return super().__eq__(other)

        source = SimpleNamespace(annotations={ObservedKey("object_characteristics"): {}})
        self.assertIsNone(native(source.annotations))
        self.assertEqual([], callbacks)
        self.assertEqual((), runtime._annotated_static_component_keys(source))
        self.assertEqual(["object_characteristics"], callbacks)

        class LiveFragments:
            def __iter__(self):
                callbacks.append("iterate")
                source.annotations["granted_ability_fragments"] = [StaticComponentSpec("late")]
                return iter((StaticComponentSpec("early"),))

        source.annotations = {"object_characteristics": {"ability_fragments": LiveFragments()}}
        self.assertIsNone(native(source.annotations))
        self.assertEqual(["object_characteristics"], callbacks)
        self.assertEqual(("early", "late"), runtime._annotated_static_component_keys(source))
        self.assertEqual(["object_characteristics", "iterate"], callbacks)

    def test_battlefield_candidate_reads_keep_printed_callbacks_and_annotated_shadowing(self):
        from quorune.card_programs import runtime

        calls = []
        source = SimpleNamespace(zone="battlefield", oracle_id="fixture", annotations={})

        class PrintedProvenance(dict):
            def get(self, key, default=None):
                calls.append(f"printed:{key}")
                source.annotations["granted_ability_fragments"] = [
                    StaticComponentSpec("z"), StaticComponentSpec("a"),
                ]
                return super().get(key, default)

        def program(key, provenance=None):
            return SimpleNamespace(key=key, handlers=[{}], active_zone="battlefield",
                event="characteristics.evaluate", ability_id="static:fixture", provenance=provenance)

        printed = program("a", PrintedProvenance())
        annotated = {"a": program("a"), "z": program("z")}

        def handlers(oracle_id, *, active_zone, event):
            calls.append(("oracle", oracle_id, active_zone, event))
            return (printed,)

        def get(key):
            calls.append(f"key:{key}")
            return annotated[key]

        registry = SimpleNamespace(runtime_handler_compatibility_enabled=False,
            runtime_handler_programs_for_oracle=handlers, get=get)
        self.assertEqual((annotated["a"], annotated["z"]),
            runtime._base_battlefield_static_programs(registry, source, None))
        self.assertEqual([("oracle", "fixture", "battlefield", "characteristics.evaluate"),
            "printed:granted_only", "key:a", "key:z"], calls)
        source.annotations = {"copy_overrides": {"ability_fragments": [StaticComponentSpec("z")]}}
        calls.clear()
        self.assertEqual((annotated["z"],), runtime._base_battlefield_static_programs(registry, source, None))
        self.assertEqual(["key:z"], calls)

    def test_native_descriptor_keys_preserve_shape_limits_and_python_json_edges(self):
        from json import dumps
        from quorune.util import rules_descriptor_cache_key

        def chain(length):
            value = None
            for _ in range(length):
                value = [value]
            return value

        def canonical(value):
            return dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

        payload = {"\ud800": float("inf"), "whole": 2**120, "label": "\udfff"}
        self.assertEqual(canonical(payload), rules_descriptor_cache_key(payload))
        self.assertEqual(canonical(payload), rules_descriptor_cache_key(payload, characteristic_copy=True))
        self.assertIsNone(rules_descriptor_cache_key({"large": 2**120, "tuple": (1,)}))
        self.assertIsNone(rules_descriptor_cache_key({1: "not a wire key"}))

        admitted = {"x": chain(11)}
        self.assertEqual(canonical(admitted), rules_descriptor_cache_key(admitted))
        self.assertIsNone(rules_descriptor_cache_key({"x": chain(12)}))
        admitted = {"keywords": ["guard"], "activated_abilities": chain(12)}
        self.assertEqual(canonical(admitted), rules_descriptor_cache_key(admitted, characteristic_copy=True))
        for payload in (
            {"activated_abilities": chain(13)},
            {"ability_fragments": {"value": []}},
            {"keywords": [["guard"]]},
            {"unprojected_source_data": {"marker": "value"}},
        ):
            with self.subTest(payload=payload):
                self.assertIsNone(rules_descriptor_cache_key(payload, characteristic_copy=True))

    def test_activation_catalog_reuses_validated_content_without_freezing_source_edits(self):
        from quorune.abilities import ActivatedAbility
        from quorune.semantic_runtime.activated_abilities import (
            _decode_catalog_activation, activated_abilities_from_descriptors, activated_ability_catalog_descriptor,
        )

        ability = ActivatedAbility("tap", 0, "{T}: Activate", "{T}", "Activate", ("battlefield",), {}, tap_source=True)
        descriptor = activated_ability_catalog_descriptor(ability)
        _decode_catalog_activation.cache_clear()
        self.addCleanup(_decode_catalog_activation.cache_clear)
        first, = activated_abilities_from_descriptors([descriptor])
        cached, = activated_abilities_from_descriptors([deepcopy(descriptor)])
        self.assertIs(first, cached)
        descriptor["ability"]["effect_text"] = "Revised"
        updated, = activated_abilities_from_descriptors([descriptor])
        self.assertEqual(("Activate", "Revised"), (first.effect_text, updated.effect_text))

    def test_copy_layer_reuses_only_the_same_flat_payload_and_object(self):
        from quorune.characteristic_evaluation import _cached_copy_effect, _copy_effect

        state, _ = _fixture(players=1, permanents_per_player=2)
        first, second = state.cards.values()
        overrides = {"type_line": "Artifact Creature — Thopter", "keywords": ["Flying"], "power": 2}
        _cached_copy_effect.cache_clear()
        self.addCleanup(_cached_copy_effect.cache_clear)

        before = _copy_effect(first, overrides)
        self.assertIsNotNone(before)
        self.assertIs(before, _copy_effect(first, deepcopy(overrides)))
        self.assertEqual(second.object_id, _copy_effect(second, overrides).source_id)

        overrides["keywords"].append("Haste")
        after = _copy_effect(first, overrides)
        self.assertEqual(("Flying",), before.operations[0].value["abilities"])
        self.assertEqual(("Flying", "Haste"), after.operations[0].value["abilities"])
        self.assertEqual(2, after.operations[0].value["power"])

        overrides["power"] = 2.0
        self.assertNotIn("power", _copy_effect(first, overrides).operations[0].value)
        counts = _cached_copy_effect.cache_info()
        nested = {**overrides, "unprojected_source_data": {"marker": "value"}}
        self.assertEqual(_copy_effect(first, nested), _copy_effect(first, deepcopy(nested)))
        tuple_values = {**overrides, "keywords": tuple(overrides["keywords"])}
        self.assertEqual(_copy_effect(first, tuple_values).operations[0].value["abilities"], ("Flying", "Haste"))
        self.assertEqual(counts, _cached_copy_effect.cache_info())

    def test_copy_layer_reuses_exact_nested_ability_descriptors(self):
        from quorune.ability_fragments import StaticComponentSpec, ability_fragment_to_dict
        from quorune.characteristic_evaluation import _cached_copy_effect, _copy_effect

        state, _ = _fixture(players=1, permanents_per_player=1)
        card = state.cards["A-0"]
        source = {"ability_fragments": [ability_fragment_to_dict(StaticComponentSpec("first"))]}
        _cached_copy_effect.cache_clear()
        self.addCleanup(_cached_copy_effect.cache_clear)
        effect = _copy_effect(card, source)
        self.assertIs(effect, _copy_effect(card, deepcopy(source)))
        source["ability_fragments"][0]["value"]["semantic_key"] = "second"
        revised = _copy_effect(card, source)
        self.assertIsNot(effect, revised)
        self.assertEqual("first", effect.operations[0].value["ability_fragments"][0]["value"]["semantic_key"])
        self.assertEqual("second", revised.operations[0].value["ability_fragments"][0]["value"]["semantic_key"])

    def test_ability_layer_preview_runs_only_for_potential_quantity_fragments(self):
        from quorune.ability_fragments import ability_fragment_to_dict
        from quorune.characteristic_evaluation import evaluate_card_characteristics
        from quorune.characteristic_fragments import (
            CharacteristicQuantityScope, CharacteristicQuantitySpec,
            PowerToughnessCalculation, QueryCharacteristicModifierSpec,
        )

        state, _ = _fixture(players=1, permanents_per_player=1)
        card = state.cards["A-0"]
        base = {"name": card.printed_name, "type_line": "Creature", "power": "2", "toughness": "2"}
        quantity = CharacteristicQuantitySpec(
            CharacteristicQuantityScope.CONTROLLER_ZONE,
            query=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
        )
        fragment = ability_fragment_to_dict(QueryCharacteristicModifierSpec(
            quantity, PowerToughnessCalculation.FIXED_IF_THRESHOLD,
            power=0, toughness=0, minimum_count=2, add_abilities=("Flying",),
        ))
        count = mock.Mock(return_value=3)

        def effect(operation, layer, sublayer, *, timestamp=1):
            return ContinuousEffect(
                "quantity-fixture:" + operation.op, card.object_id, layer, sublayer, timestamp,
                (operation,),
            )

        cases = (
            (base, (effect(ContinuousOperation("add_ability", "Vigilance"), Layer.ABILITY, "6"),), False),
            ({**base, "ability_fragments": [fragment]}, (), True),
            (base, (effect(ContinuousOperation("copy_values", {"ability_fragments": [fragment]}), Layer.COPY, "1a"),), True),
            (base, (effect(ContinuousOperation("face_down", {"ability_fragments": [fragment]}), Layer.COPY, "1b"),), True),
            (base, (effect(ContinuousOperation("add_ability_fragment", fragment), Layer.ABILITY, "6"),), True),
            ({**base, "ability_fragments": [fragment]},
             (effect(ContinuousOperation("remove_all_abilities"), Layer.ABILITY, "6", timestamp=2),), False),
        )
        from quorune import characteristic_evaluation
        with mock.patch.object(
            characteristic_evaluation, "evaluate_continuous_effects",
            wraps=evaluate_continuous_effects,
        ) as evaluate:
            for index, (characteristics, effects, flying) in enumerate(cases):
                with self.subTest(case=index):
                    evaluate.reset_mock()
                    count.reset_mock()
                    data = evaluate_card_characteristics(
                        card, characteristics, runtime_effects=effects,
                        maximum_layer=Layer.ABILITY, query_count_resolver=count,
                    )
                    self.assertEqual(flying, "flying" in {keyword.casefold() for keyword in data["keywords"]})
                    self.assertEqual(int(flying), count.call_count)
                    # A printed quantity fragment needs no preview when the earlier layers have no effects.
                    self.assertEqual(1 if index in (0, 1) else 2, evaluate.call_count)

    def test_render_keeps_the_canonical_layered_activation_snapshot(self):
        from quorune.abilities import ActivatedAbility
        from quorune.characteristic_evaluation import evaluate_card_characteristics

        state, _ = _fixture(players=1, permanents_per_player=1)
        card = state.cards["A-0"]
        base = {"name": card.printed_name, "type_line": "Basic Land — Island"}
        effect = ContinuousEffect(
            "activation-fixture", card.object_id, Layer.ABILITY, "6", 1,
            (ContinuousOperation("add_ability", "Vigilance"),),
        )
        with mock.patch.object(ActivatedAbility, "from_dict", wraps=ActivatedAbility.from_dict) as parse:
            first = evaluate_card_characteristics(card, base, runtime_effects=(effect,))
            ability = first["activated_abilities"][0]
            self.assertEqual(1, ability["fixed_mana_outputs"][0]["bundle"]["U"])
            unchanged = deepcopy(ability)
            ability["fixed_mana_outputs"][0]["bundle"]["U"] = 2
            second = evaluate_card_characteristics(card, base, runtime_effects=(effect,))
            parse.assert_not_called()
        self.assertEqual([unchanged], second["activated_abilities"])
        self.assertEqual(unchanged, ActivatedAbility.from_dict(unchanged).to_dict())

    def test_static_cast_rule_collection_is_scoped_to_the_active_read(self):
        from quorune.semantic_runtime.static_cast_rules import active_static_cast_rules

        state, _ = _fixture(players=2, permanents_per_player=1)
        source = state.cards["A-0"]
        host = SimpleNamespace(
            _semantic_event_sources=mock.Mock(return_value=(source,)),
            semantics=SimpleNamespace(runtime_handler_programs_for_oracle=mock.Mock(return_value=())),
            card_db=SimpleNamespace(require_oracle_id=mock.Mock()),
            card_record=mock.Mock(return_value=None),
        )
        with characteristic_read_frame(host):
            self.assertEqual((), active_static_cast_rules(host))
            self.assertEqual((), active_static_cast_rules(host))
        host._semantic_event_sources.assert_called_once_with(zones={"battlefield"})
        host.card_db.require_oracle_id.assert_called_once_with(source.oracle_id)
        host.card_record.assert_not_called()

        source.zone = "graveyard"
        with characteristic_read_frame(host):
            self.assertEqual((), active_static_cast_rules(host))
        self.assertEqual(2, host._semantic_event_sources.call_count)
        host.card_db.require_oracle_id.assert_called_once_with(source.oracle_id)

        source.zone = "battlefield"
        host.card_db.require_oracle_id.side_effect = KeyError("Unknown oracle_id: " + source.oracle_id)
        with characteristic_read_frame(host), self.assertRaisesRegex(KeyError, "Unknown oracle_id"):
            active_static_cast_rules(host)
        host.card_record.assert_not_called()

    def test_static_cast_rules_keep_current_copied_face_and_required_components(self):
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
        from quorune.compiler.static_cast_rule_templates import static_cast_rule_handler
        from quorune.copiable_program_source import COPIABLE_ORACLE_FIELD
        from quorune.entry_copy import COPIABLE_FACE_FIELD
        from quorune.semantic_runtime.static_cast_rules import (
            STATIC_CAST_RULE_EVENT, STATIC_CAST_TIMING_HANDLER_ID, StaticCastRuleKind, active_static_cast_rules,
        )
        from quorune.semantics import SemanticProgram, SemanticRegistry

        state, _ = _fixture(players=2, permanents_per_player=1)
        source = state.cards["A-0"]
        current = SimpleNamespace(oracle_id="copy-identity", faces=({"name": "Front"}, {"name": "Back"}))
        source.annotations["copy_overrides"] = {
            COPIABLE_ORACLE_FIELD: current.oracle_id, COPIABLE_FACE_FIELD: "Front",
        }
        _, descriptor, _ = static_cast_rule_handler(
            "Each opponent can cast spells only any time they could cast a sorcery.",
            source_name="Teferi, Time Raveler",
        )
        program = SemanticProgram(
            key="cast-timing-copy", label="Cast timing copy", oracle_id=current.oracle_id,
            active_zone="battlefield", ability_id="static:back", event=STATIC_CAST_RULE_EVENT,
            provenance={"face_id": "back"}, handlers=[descriptor], coverage=[CURRENT_ABILITY_FRAGMENT_COVERAGE],
        )
        semantics = SemanticRegistry(include_builtin_packs=False)
        semantics.put(SemanticProgram(
            key="printed-source", label="Printed source", oracle_id=source.oracle_id,
            active_zone="battlefield", ability_id="static:printed", event=STATIC_CAST_RULE_EVENT,
            handlers=[descriptor],
        ))
        host = SimpleNamespace(
            state=state, semantics=semantics,
            _semantic_event_sources=lambda **_options: (source,),
            card_db=SimpleNamespace(require_oracle_id=mock.Mock()),
            card_record=mock.Mock(return_value=current),
            semantic_program_is_current_trusted=mock.Mock(return_value=True),
            _effective_card_data=lambda card: {
                "ability_fragments": () if card.face_down else (StaticComponentSpec(program.key),),
            },
        )
        self.assertEqual((), active_static_cast_rules(host))
        host.card_db.require_oracle_id.assert_called_once_with(current.oracle_id)
        host.card_record.assert_not_called()

        semantics.put(program)
        self.assertEqual((), active_static_cast_rules(host))
        host.card_record.assert_called_once_with(source)
        source.annotations["copy_overrides"][COPIABLE_FACE_FIELD] = "Back"
        result, = active_static_cast_rules(host, handler_id=descriptor["handler_id"])
        self.assertEqual((StaticCastRuleKind.CAST_PROHIBITION, source.ref), (result.kind, result.source_ref))
        self.assertEqual((), active_static_cast_rules(host, handler_id=STATIC_CAST_TIMING_HANDLER_ID))
        source.face_down = True
        self.assertEqual((), active_static_cast_rules(host))
        source.face_down = False
        host.semantic_program_is_current_trusted.return_value = False
        self.assertEqual((), active_static_cast_rules(host))

    def test_characteristic_collection_reuses_only_the_current_read_and_layer(self):
        state, semantics = _fixture(players=2, permanents_per_player=1)

        class Host(CharacteristicEvaluationHostMixin):
            _commander_identity = mock.Mock()
            _registered_commander_identity = mock.Mock(return_value=None)
            _public_object_query_result = mock.Mock()
            _static_component_keys_at_layer = mock.Mock()
            _copied_static_source_fragments = mock.Mock(return_value=None)
            semantic_program_is_current_trusted = mock.Mock()

        host = Host()
        host.state = state
        host.semantics = semantics
        source = state.cards["A-0"]
        effect = ContinuousEffect(
            "type-fixture", source.object_id, Layer.COPY, "1a", 1,
            (ContinuousOperation("copy_values", {"card_types": ["Creature"]}),),
        )

        def collect(*_args, maximum_layer, **_kwargs):
            return () if source.phased_out or maximum_layer is not None else (effect,)

        def read(layer, enforce):
            return host._battlefield_program_characteristic_effects(
                maximum_layer=layer, enforce_static_components=enforce,
                keys={} if enforce else None,
            )

        with mock.patch(
            "quorune.characteristic_evaluation_host.collect_card_program_continuous_effects",
            side_effect=collect,
        ) as collector, mock.patch.object(
            host, "_effective_static_component_fragment_map", return_value={},
        ) as fragments:
            with characteristic_read_frame(host):
                plan = read(None, True)
                self.assertEqual((effect,), plan)
                self.assertIs(plan, read(None, True))
                self.assertEqual((), read(Layer.TYPE, True))
                alternate = read(None, False)
                self.assertEqual(plan, alternate)
                self.assertIsNot(plan, alternate)
                self.assertEqual(3, collector.call_count)
                self.assertEqual(2, fragments.call_count)

                with self.assertRaises(TypeError):
                    plan[0] = effect
                terms = plan[0].operations[0].value
                with self.assertRaises(TypeError):
                    terms["card_types"][0] = "Artifact"
                descriptor = plan[0].to_dict()
                descriptor["operations"][0]["value"]["card_types"].append("Artifact")
                self.assertEqual(("Creature",), read(None, True)[0].operations[0].value["card_types"])

            with characteristic_read_frame(host):
                next_frame = read(None, True)
                self.assertEqual(plan, next_frame)
                self.assertIsNot(plan, next_frame)
            source.phased_out = True
            with characteristic_read_frame(host):
                self.assertEqual((), read(None, True))
                self.assertEqual(5, collector.call_count)
                self.assertEqual(4, fragments.call_count)

    def test_static_discovery_reuses_plain_sources_and_skips_programs_for_local_changes(self):
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

        state, _ = _fixture(players=1, permanents_per_player=3)
        first, second, face_down = state.cards.values()
        second.oracle_id = first.oracle_id
        face_down.face_down = True
        fragment = StaticComponentSpec("fixture:public")
        historical = SimpleNamespace(active_zone="all", ability_id="fixture",
                                     coverage=[CURRENT_ABILITY_FRAGMENT_COVERAGE])
        semantics = SimpleNamespace(
            _oracle_lookup_identity=object(),
            runtime_handler_compatibility_enabled=True,
            programs_for_oracle=mock.Mock(return_value=[]),
            runtime_handler_programs_for_oracle=mock.Mock(return_value=[historical]),
        )
        host = SimpleNamespace(
            state=state,
            semantics=semantics,
            _static_component_candidate_effects=lambda: (),
            _read_compiled_base=lambda source: {"ability_fragments": (fragment,)},
            _attachment_public_state=lambda source, **kwargs: (False, False, False),
            _apply_layered_characteristic_annotations=lambda *args, **kwargs: {},
        )
        with mock.patch("quorune.characteristic_evaluation_host.active_resolution_effects", return_value=()):
            result = CharacteristicEvaluationHostMixin._read_static_component_fragments(host)
        self.assertEqual({first.object_id: (fragment,), second.object_id: (fragment,), face_down.object_id: ()}, result)
        semantics.programs_for_oracle.assert_called_once_with(first.oracle_id)
        semantics.runtime_handler_programs_for_oracle.assert_called_once_with(
            first.oracle_id, active_zone="battlefield", event="characteristics.evaluate",
        )

    def test_static_component_keys_are_read_only_and_fresh_in_a_new_frame(self):
        state, _ = _fixture(players=4, permanents_per_player=2)
        host = CharacteristicEvaluationHostMixin()
        host.state = state
        fragments = {object_id: () for object_id in state.cards}
        source = state.cards["A-0"]
        fragments[source.object_id] = (
            StaticComponentSpec("test:parent"),
            StaticComponentSpec("test:child"),
            StaticComponentScopeSpec(
                parent_semantic_key="test:parent",
                child_semantic_keys=("test:child",),
                keywords=(),
                applicability=StaticComponentApplicabilitySpec(
                    kind="controller_speed_equals", designation="controller_speed", minimum=4,
                ),
            ),
        )
        with mock.patch.object(host, "_effective_static_component_fragment_map", return_value=fragments) as collect:
            with characteristic_read_frame(host):
                keys = host._effective_static_component_key_map()
                self.assertEqual(("test:parent",), keys[source.object_id])
                self.assertEqual((), keys["B-0"])
                self.assertIs(keys, host._effective_static_component_key_map())
                with self.assertRaises(TypeError):
                    keys[source.object_id] = ()
                collect.assert_called_once_with()

            state.players[source.controller].stats["speed"] = 4
            with characteristic_read_frame(host):
                current = host._effective_static_component_key_map()
                self.assertEqual(("test:child", "test:parent"), current[source.object_id])
                self.assertEqual(("test:parent",), keys[source.object_id])

            source.phased_out = True
            del fragments[source.object_id]
            with characteristic_read_frame(host):
                self.assertNotIn(source.object_id, host._effective_static_component_key_map())
            self.assertEqual(3, collect.call_count)

    def test_static_plan_uses_full_collection_as_soon_as_a_removal_is_known(self):
        from quorune import characteristic_evaluation_host as owner

        removal = ContinuousEffect(
            "fixture:removal", "fixture", Layer.ABILITY, "6", 1,
            (ContinuousOperation("remove_all_abilities"),),
        )
        host = SimpleNamespace(
            state=SimpleNamespace(continuous_effects=(removal,)),
            semantics=object(),
            semantic_program_is_current_trusted=lambda *_: True,
            _commander_identity=lambda *_: None,
            _registered_commander_identity=lambda *_: None,
            _public_object_query_result=lambda *args, **kwargs: None,
            _copied_static_source_fragments=lambda *_: (),
        )

        def collect(*args, static_component_presence_only, generated_effect_sources, **kwargs):
            if static_component_presence_only:
                generated_effect_sources["discarded"] = ("fixture", "sparse")
            else:
                generated_effect_sources["kept"] = ("fixture", "full")
            return (removal,)

        with (
            mock.patch.object(owner, "current_ring_rule_views", return_value=()),
            mock.patch.object(owner, "ring_legendary_effects", return_value=()),
            mock.patch.object(owner, "collect_card_program_continuous_effects", side_effect=collect) as scan,
        ):
            result = CharacteristicEvaluationHostMixin._read_static_component_candidate_plan(host)
            self.assertEqual(((removal,), {"kept": ("fixture", "full")}), result)
            self.assertEqual([False], [call.kwargs["static_component_presence_only"] for call in scan.call_args_list])
            scan.reset_mock()
            host.state.continuous_effects = ()
            result = CharacteristicEvaluationHostMixin._read_static_component_candidate_plan(host)
            self.assertEqual(((removal,), {"kept": ("fixture", "full")}), result)
            self.assertEqual([True, False], [call.kwargs["static_component_presence_only"] for call in scan.call_args_list])

    def test_static_component_read_projects_only_an_independent_typed_trigger_grant(self):
        from dataclasses import replace

        from quorune.ability_fragments import (
            GrantedTriggeredAbilitySpec, ability_fragment_to_dict, canonical_ability_fragments, granted_triggered_specs,
        )
        from quorune.characteristic_evaluation import evaluate_card_characteristics
        from quorune.continuous_effects import ContinuousEffectOrigin
        from quorune.static_component_scope import GRANTED_STATIC_CHARACTERISTIC_EVENT

        state, _ = _fixture(players=1, permanents_per_player=1)
        state.continuous_effects = ()
        source = state.cards["A-0"]
        trigger = GrantedTriggeredAbilitySpec("trigger:granted", "fixture:trigger",
            "permanent.enter.self", "Fixture granted trigger")
        printed = StaticComponentSpec("fixture:printed")
        copied = StaticComponentSpec("fixture:copied")
        granted = StaticComponentSpec(
            "fixture:granted", schema_version=3, event=GRANTED_STATIC_CHARACTERISTIC_EVENT,
        )
        base = {
            "name": source.printed_name,
            "type_line": "Creature",
            "ability_fragments": [ability_fragment_to_dict(printed)],
            "activated_abilities": [],
        }

        def add(fragment):
            return ContinuousOperation("add_ability_fragment", ability_fragment_to_dict(fragment))

        grant = ContinuousEffect(
            "fixture:grant", source.object_id, Layer.ABILITY, "6", 1, (add(trigger),),
            origin=ContinuousEffectOrigin.STATIC_ABILITY,
            applies=ObjectQuerySpec(zones=("battlefield",)),
        )
        copy_values = ContinuousEffect(
            "fixture:copy", source.object_id, Layer.COPY, "1a", 1,
            (ContinuousOperation("copy_values", {"ability_fragments": [ability_fragment_to_dict(copied)]}),),
        )
        remove = ContinuousEffect(
            "fixture:remove", source.object_id, Layer.ABILITY, "6", 2,
            (ContinuousOperation("remove_all_abilities"),),
        )

        class Host(CharacteristicEvaluationHostMixin):
            def __init__(self, effects, compatibility=False):
                self.state = state
                self.semantics = SimpleNamespace(
                    runtime_handler_compatibility_enabled=compatibility,
                    programs_for_oracle=lambda *_: (),
                    runtime_handler_programs_for_oracle=lambda *_, **__: (),
                )
                self._static_component_candidate_effects = lambda: effects
                self._attachment_public_state = lambda *_, **__: (False, False, False)
                self._apply_layered_characteristic_annotations = mock.Mock(
                    side_effect=lambda card, raw, runtime_effects, maximum_layer, **_: evaluate_card_characteristics(
                        card, raw, runtime_effects=runtime_effects, maximum_layer=maximum_layer,
                    )
                )

            def card_record(self, card):
                return SimpleNamespace(faces=())

            def _compiled_base_characteristics(self, *_, **__):
                return base

        full = evaluate_card_characteristics(source, base, runtime_effects=(grant,), maximum_layer=Layer.ABILITY)
        self.assertEqual((trigger,), granted_triggered_specs(canonical_ability_fragments(full["ability_fragments"])))
        type_bonus = ContinuousEffect(
            "fixture:type", source.object_id, Layer.TYPE, "4", 1,
            (ContinuousOperation("add_types", ("Artifact",), field="card_types"),),
        )
        for effects in ((grant,), (type_bonus, grant)):
            with self.subTest(effects=tuple(effect.effect_id for effect in effects)):
                host = Host(effects)
                self.assertEqual({source.object_id: (printed,)}, host._effective_static_component_fragment_map())
                host._apply_layered_characteristic_annotations.assert_not_called()

        cases = (
            ("disabling", (grant, remove), (), (), False),
            ("effects introduce a static occurrence", (replace(grant, operations=(add(trigger), add(granted))),),
             (), ("fixture:granted", "fixture:printed"), False),
            ("copy changes static identity", (grant, copy_values), (), ("fixture:copied",), False),
            ("explicit order", (replace(grant, depends_on=("fixture:earlier",)),), (), ("fixture:printed",), False),
            ("local resolution", (grant,), (remove,), (), False),
            ("historical compatibility", (grant,), (), ("fixture:printed",), True),
        )
        for label, effects, active, keys, compatibility in cases:
            with self.subTest(label=label), mock.patch(
                "quorune.characteristic_evaluation_host.active_resolution_effects", return_value=active,
            ):
                host = Host(effects, compatibility)
                self.assertEqual(keys, host._effective_static_component_key_map()[source.object_id])
                host._apply_layered_characteristic_annotations.assert_called_once()

    def test_runtime_source_fingerprint_is_line_ending_stable(self):
        self.assertEqual(
            _source_hash_bytes(b"first\nsecond\n"),
            _source_hash_bytes(b"first\r\nsecond\r\n"),
        )

    def test_empty_battlefield_has_zero_scan_work(self):
        state, semantics = _fixture(players=4, permanents_per_player=0)
        metrics = ContinuousEffectCollectionMetrics()
        effects = collect_card_program_continuous_effects(
            state, semantics, lambda _program: True, metrics=metrics
        )
        self.assertEqual((), effects)
        self.assertEqual(
            {
                "collection_calls": 1,
                "battlefield_objects_inspected": 0,
                "card_program_lookups": 0,
                "descriptors_inspected": 0,
                "effects_produced": 0,
            },
            metrics.to_dict(),
        )

    def test_four_by_ten_collection_work_is_linear_and_bounded(self):
        state, semantics = _fixture(players=4, permanents_per_player=10)
        metrics = ContinuousEffectCollectionMetrics()
        effects = collect_card_program_continuous_effects(
            state, semantics, lambda _program: True, metrics=metrics
        )
        self.assertEqual(40, len(effects))
        self.assertEqual(40, metrics.battlefield_objects_inspected)
        self.assertEqual(40, metrics.card_program_lookups)
        self.assertEqual(40, metrics.descriptors_inspected)
        self.assertEqual(40, metrics.effects_produced)

    def test_multiple_components_and_repeated_queries_have_exact_counts(self):
        state, semantics = _fixture(
            players=4, permanents_per_player=10, descriptors=2
        )
        metrics = ContinuousEffectCollectionMetrics()
        for _ in range(25):
            effects = collect_card_program_continuous_effects(
                state, semantics, lambda _program: True, metrics=metrics
            )
            self.assertEqual(80, len(effects))
        self.assertEqual(25, metrics.collection_calls)
        self.assertEqual(1_000, metrics.battlefield_objects_inspected)
        self.assertEqual(1_000, metrics.card_program_lookups)
        self.assertEqual(2_000, metrics.descriptors_inspected)
        self.assertEqual(2_000, metrics.effects_produced)

    def test_earlier_layer_subtype_change_enables_later_anthem(self):
        type_change = ContinuousEffect(
            effect_id="type-change",
            source_id="type-source",
            layer=Layer.TYPE,
            sublayer="4",
            timestamp=2,
            operations=(
                ContinuousOperation(
                    "add_types", ["Thopter"], field="subtypes"
                ),
            ),
        )
        anthem = ContinuousEffect(
            effect_id="anthem",
            source_id="anthem-source",
            layer=Layer.POWER_TOUGHNESS,
            sublayer="7c",
            timestamp=1,
            operations=(
                ContinuousOperation("modify_power_toughness", [1, 1]),
            ),
            applies=ObjectQuerySpec(
                controller="A", subtypes_all=("thopter",)
            ),
        )
        result = evaluate_continuous_effects(
            CharacteristicState(
                name="Benchmark Creature",
                controller="A",
                card_types={"Creature"},
                subtypes={"Goblin"},
                power=1,
                toughness=1,
            ),
            [anthem, type_change],
        )
        self.assertEqual(("type-change", "anthem"), result.applied_effects)
        self.assertEqual(2, result.characteristics["power"])


class StaticComponentPresenceCollectionTests(unittest.TestCase):
    def fixture(self):
        from quorune.compiler.continuous_templates import fixed_public_state_characteristics_handler

        compiled = fixed_public_state_characteristics_handler(
            "As long as you control three or more creatures, creatures you control get +1/+0 and have vigilance.",
            source_name="Source",
        )
        self.assertIsNotNone(compiled)
        descriptor = compiled[1]
        state, semantics = _fixture(players=2, permanents_per_player=1)
        for player in state.players.values():
            player.zones['hand'] = []
            player.life = 40
            player.in_game = True
        programs = []
        for source in state.cards.values():
            source.counters = {}
            program = semantics.runtime_handler_programs_for_oracle(
                source.oracle_id, active_zone='battlefield', event='characteristics.evaluate')[0]
            program.handlers = [deepcopy(descriptor)]
            programs.append(program)
        return state, semantics, programs

    @staticmethod
    def presence_effects(effects):
        return tuple(effect for effect in effects if any(operation.op in {
            'add_ability_fragment', 'remove_ability_fragment', 'remove_all_abilities',
        } for operation in effect.operations))

    def test_presence_candidates_preserve_result_and_avoid_irrelevant_live_queries(self):
        state, semantics, _programs = self.fixture()
        quantity = mock.Mock(return_value=3)
        full = collect_card_program_continuous_effects(
            state, semantics, lambda _program: True, quantity_resolver=quantity)
        self.assertEqual(4, len(full))
        self.assertEqual({Layer.ABILITY, Layer.POWER_TOUGHNESS}, {effect.layer for effect in full})
        self.assertEqual(2, quantity.call_count)
        quantity.reset_mock()
        candidates = collect_card_program_continuous_effects(
            state, semantics, lambda _program: True, maximum_layer=Layer.ABILITY,
            quantity_resolver=quantity, static_component_presence_only=True)
        self.assertEqual(self.presence_effects(full), self.presence_effects(candidates))
        quantity.assert_not_called()

    def test_presence_candidates_retain_fragments_and_recheck_current_descriptor(self):
        from quorune.semantic_runtime.conditional_continuous import FixedPublicStateGrantedAbilityHandler
        from quorune.semantic_runtime.context import SemanticNodeError
        from test_continuous_effect_components import ability_grant_descriptor

        state, semantics, programs = self.fixture()
        handler = FixedPublicStateGrantedAbilityHandler()
        fragment = ability_grant_descriptor()['modifier']['add_ability_fragments'][0]
        originals = [deepcopy(program.handlers[0]) for program in programs]
        for program in programs:
            descriptor = program.handlers[0]
            descriptor.update(handler_id=handler.handler_id, schema_version=handler.schema_version)
            descriptor['modifier']['add_ability_fragments'] = [deepcopy(fragment)]
        for count, expected in ((3, 2), (0, 0)):
            with self.subTest(current_count=count):
                quantity = mock.Mock(return_value=count)
                full = collect_card_program_continuous_effects(
                    state, semantics, lambda _program: True, quantity_resolver=quantity)
                candidates = collect_card_program_continuous_effects(
                    state, semantics, lambda _program: True, maximum_layer=Layer.ABILITY,
                    quantity_resolver=quantity, static_component_presence_only=True)
                self.assertEqual(expected, len(self.presence_effects(candidates)))
                self.assertEqual(self.presence_effects(full), self.presence_effects(candidates))
                self.assertEqual(4, quantity.call_count)
        programs[0].handlers[0]['modifier']['add_ability_fragments'] = []
        with self.assertRaisesRegex(SemanticNodeError, 'exactly one'):
            collect_card_program_continuous_effects(
                state, semantics, lambda _program: True, quantity_resolver=lambda *_args: 0,
                static_component_presence_only=True)
        for program, descriptor in zip(programs, originals):
            program.handlers = [descriptor]
        programs[0].handlers[0]['modifier']['power'] = '1'
        with self.assertRaisesRegex(SemanticNodeError, 'integers'):
            collect_card_program_continuous_effects(
                state, semantics, lambda _program: True, static_component_presence_only=True)

    def test_presence_candidates_do_not_repeat_retained_fragment_validation(self):
        from quorune.semantic_runtime.conditional_continuous import (
            FixedPublicStateCharacteristicsHandler, FixedPublicStateGrantedAbilityHandler)
        from test_continuous_effect_components import ability_grant_descriptor

        state, semantics, programs = self.fixture()
        handler = FixedPublicStateGrantedAbilityHandler()
        fragment = ability_grant_descriptor()['modifier']['add_ability_fragments'][0]
        for program in programs:
            descriptor = program.handlers[0]
            descriptor.update(handler_id=handler.handler_id, schema_version=handler.schema_version)
            descriptor['modifier']['add_ability_fragments'] = [deepcopy(fragment)]
        collect = lambda **kwargs: collect_card_program_continuous_effects(
            state, semantics, lambda _program: True, maximum_layer=Layer.ABILITY,
            quantity_resolver=lambda *_args: 3, **kwargs)
        collect()
        validations = []
        original = FixedPublicStateCharacteristicsHandler.validate

        def observe(current, descriptor):
            validations.append(current.handler_id)
            return original(current, descriptor)

        with mock.patch.object(FixedPublicStateCharacteristicsHandler, 'validate', observe):
            full = collect()
            full_validations = list(validations)
            self.assertEqual(len(programs), len(full_validations))
            validations.clear()
            candidates = collect(static_component_presence_only=True)
            self.assertEqual(full, candidates)
            self.assertEqual(full_validations, validations)

    def test_presence_filter_retains_unclassified_or_overridden_handlers(self):
        from quorune.semantic_runtime.conditional_continuous import FixedPublicStateCharacteristicsHandler
        from quorune.semantic_runtime.continuous_components import (
            ContinuousEffectComponentRegistry, FixedPowerToughnessAnthemHandler)

        class FutureHandler(FixedPublicStateCharacteristicsHandler):
            def lower(self, descriptor, context):
                self.validate(descriptor)
                return (ContinuousEffect(
                    effect_id=context.component_id, source_id=context.source_object_id,
                    layer=Layer.ABILITY, sublayer='6', timestamp=context.source_timestamp,
                    operations=(ContinuousOperation('remove_all_abilities'),)),)

        handler = FutureHandler(handler_id='fixture.future-presence')
        registry = ContinuousEffectComponentRegistry((handler, FixedPowerToughnessAnthemHandler())).freeze()
        self.assertTrue(registry.may_affect_static_components(_descriptor()))
        state, semantics, programs = self.fixture()
        for program in programs:
            program.handlers[0]['handler_id'] = handler.handler_id
        with mock.patch('quorune.card_programs.runtime.default_continuous_effect_component_registry', return_value=registry):
            full = collect_card_program_continuous_effects(state, semantics, lambda _program: True)
            candidates = collect_card_program_continuous_effects(
                state, semantics, lambda _program: True, static_component_presence_only=True)
        self.assertEqual(2, len(self.presence_effects(candidates)))
        self.assertEqual(full, candidates)


if __name__ == "__main__":
    unittest.main()
