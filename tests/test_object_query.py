from __future__ import annotations

import unittest
from types import SimpleNamespace

from quorune.object_query import (
    ObjectQueryError,
    ObjectQueryResult,
    ObjectQuerySpec,
    exact_numeric_characteristic,
    query_objects,
)


class ObjectQueryTests(unittest.TestCase):
    def test_native_affinity_counts_each_source_once_across_overlapping_qualities(self):
        from unittest.mock import patch

        from quorune import object_query as owner
        from quorune.casting_payment_keywords import AffinitySpec

        native = owner._quorune_rules_native
        if native is None:
            self.skipTest("Native rules extension is not installed")
        rows = tuple(ObjectQueryResult(
            str(index), f"R{index}", "Synthetic", "A", "A", "battlefield",
            types=("artifact", "creature") if index % 2 else ("creature",),
            supertypes=("legendary",) if index % 3 else (), phased_out=index == 5,
        ) for index in range(9))
        queries = AffinitySpec.for_quality("historic permanents").queries_any
        with patch.object(native, "count_characteristic_matches", wraps=native.count_characteristic_matches) as count:
            actual = owner.count_characteristic_matches(iter(rows), queries)
            count.assert_called_once()
        self.assertEqual(6, actual)
        self.assertEqual(sum(any(owner.object_matches_query(row, query) for query in queries) for row in rows), actual)

    def test_native_receiver_union_keeps_branch_local_exclusion_and_order(self):
        from unittest.mock import patch

        from quorune import object_query as owner
        from quorune.characteristic_read_frames import characteristic_read_frame

        native = owner._quorune_rules_native
        if native is None:
            self.skipTest("Native rules extension is not installed")
        rows = tuple(ObjectQueryResult(
            str(index), f"R{index}", "Synthetic", "A", "A", "battlefield",
            types=("creature", "artifact") if index % 2 else ("creature",), colors=("R",) if index % 3 else (),
        ) for index in range(8))
        query = ObjectQuerySpec(zones=("battlefield",), controller="A", any_of=(
            ObjectQuerySpec(zones=("battlefield",), types_all=("artifact",), exclude_ref="R1"),
            ObjectQuerySpec(zones=("battlefield",), colors_all=("R",), exclude_ref="R2"),
        ))
        expected = tuple(row for row in rows if owner.object_matches_query(row, query))
        with patch.object(native, "ObjectTable", wraps=native.ObjectTable) as prepare:
            with characteristic_read_frame(object()):
                for _ in range(4):
                    self.assertEqual(expected, query_objects(rows, query))
            prepare.assert_called_once()
        self.assertIn(rows[1], expected)
        self.assertNotIn(rows[2], expected)

    def test_prepared_table_keeps_keyword_state_and_counter_facts_together(self):
        from unittest.mock import patch

        from quorune import object_query as owner
        from quorune.characteristic_read_frames import characteristic_read_frame
        from quorune.object_predicate import CounterAbsenceSpec, PermanentStatePredicateSpec

        native = owner._quorune_rules_native
        if native is None:
            self.skipTest("Native rules extension is not installed")
        rows = tuple(ObjectQueryResult(
            str(index), f"R{index}", "Synthetic", "A", "A", "battlefield",
            types=("creature",), keywords=("Flying",) if index % 2 else (),
            tapped=index % 3 == 0, entered_this_turn=index % 2 == 1,
            attacking=index == 7, monstrous_value=0 if index == 7 else None, face_down=index == 0,
            counters={"charge": index, "shield": index % 2},
        ) for index in range(8))
        keyword = ObjectQuerySpec(zones=("battlefield",), keywords_all=("Flying",))
        state = ObjectQuerySpec(zones=("battlefield",), state_predicate=PermanentStatePredicateSpec(
            entered_this_turn=True, tapped=False, attacking=True, monstrous=True,
        ))
        face_down = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",),
                                    state_predicate=PermanentStatePredicateSpec(face_down=True))
        counters = ObjectQuerySpec(zones=("battlefield",), state_predicate=PermanentStatePredicateSpec(
            counter_absence=CounterAbsenceSpec(),
        ))
        named = ObjectQuerySpec(zones=("battlefield",), state_predicate=PermanentStatePredicateSpec(
            counter_name="charge", minimum_counter_count=4,
        ))
        total = ObjectQuerySpec(zones=("battlefield",), state_predicate=PermanentStatePredicateSpec(
            minimum_total_counter_count=5,
        ))
        with patch.object(native, "ObjectTable", wraps=native.ObjectTable) as prepare:
            with characteristic_read_frame(object()):
                for query in (keyword, keyword, keyword, state, face_down, keyword, counters, named, total, keyword):
                    expected = tuple(row for row in rows if owner.object_matches_query(row, query))
                    self.assertEqual(expected, query_objects(rows, query))
            self.assertEqual(prepare.call_count, 3)

    def test_numeric_native_queries_match_signed_and_missing_characteristics(self):
        from unittest.mock import patch

        from quorune import object_query as owner
        from quorune.characteristic_read_frames import characteristic_read_frame
        from quorune.target_numeric import TargetNumericCharacteristic, TargetNumericCharacteristicSpec, TargetNumericComparison

        native = owner._quorune_rules_native
        if native is None:
            self.skipTest("Native rules extension is not installed")
        powers = ((1, 3), (None, 7), (-2, 3), (-1, -2), (5, None), (None, None), (2**63 - 1, 5), (3, 0),
                  (4, 4), (4, 2), (3, 4))
        rows = tuple(ObjectQueryResult(
            str(index), f"R{index}", "Synthetic", "A", "A", "battlefield",
            types=("creature",), effective_power=power, effective_toughness=toughness,
        ) for index, (power, toughness) in enumerate(powers))
        queries = []
        for characteristic in TargetNumericCharacteristic:
            for comparison in TargetNumericComparison:
                pair = characteristic is TargetNumericCharacteristic.POWER_AND_TOUGHNESS
                if pair != (comparison is TargetNumericComparison.EQUAL):
                    with self.assertRaises(ValueError):
                        TargetNumericCharacteristicSpec(characteristic, comparison, 4)
                    continue
                queries.append(ObjectQuerySpec(
                    zones=("battlefield",), types_all=("creature",), token=False,
                    numeric_characteristic=TargetNumericCharacteristicSpec(characteristic, comparison, 4),
                ))
        with patch.object(native, "ObjectTable", wraps=native.ObjectTable) as prepare:
            with characteristic_read_frame(object()):
                for query in queries:
                    expected = tuple(row for row in rows if owner.object_matches_query(row, query))
                    self.assertEqual(expected, query_objects(rows, query))
                for query in queries[:2]:
                    expected = tuple(row for row in rows if owner.object_matches_query(row, query))
                    self.assertEqual(expected, query_objects(rows, query))
            prepare.assert_called_once()

    def test_direct_numeric_creature_query_uses_public_controller_and_exact_first_pass(self):
        from unittest.mock import patch

        from quorune import object_query as owner
        from quorune.target_numeric import TargetNumericCharacteristic, TargetNumericCharacteristicSpec, TargetNumericComparison

        native = owner._quorune_rules_native
        if native is None:
            self.skipTest("Native rules extension is not installed")
        rows = tuple(ObjectQueryResult(
            str(index), f"R{index}", "Synthetic", "B", "A" if index != 7 else "B", "battlefield",
            types=("creature",), phased_out=index == 6, effective_power=index - 5,
        ) for index in range(9))
        query = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), controller="A",
            numeric_characteristic=TargetNumericCharacteristicSpec(
                TargetNumericCharacteristic.POWER, TargetNumericComparison.AT_LEAST, 0,
            ),
        )
        with (
            patch.object(native, "numeric_creature_positions", wraps=native.numeric_creature_positions) as select,
            patch.object(native, "ObjectTable", wraps=native.ObjectTable) as prepare,
        ):
            self.assertEqual((rows[5], rows[8]), query_objects(rows, query))
            select.assert_called_once()
            prepare.assert_not_called()

    def test_native_greatest_power_retains_ordered_ties_and_ignores_phased_out_creatures(self):
        from dataclasses import replace
        from unittest.mock import patch

        from quorune import public_characteristic_aggregates as aggregates

        native = aggregates._quorune_rules_native
        if native is None:
            self.skipTest("Native rules extension is not installed")
        first = ObjectQueryResult("z", "Z", "Synthetic", "A", "A", "battlefield",
                                  types=("creature",), effective_power=-2)
        second = replace(first, object_id="a", ref="A", owner="B", controller="B")
        phased = replace(first, object_id="p", ref="P", effective_power=100, phased_out=True)
        artifact = replace(first, object_id="t", ref="T", effective_power=100, types=("artifact",))
        rows = (first, second, phased, artifact)
        with patch.object(native, "greatest_power_positions", wraps=native.greatest_power_positions) as select:
            self.assertEqual((first, second), aggregates.greatest_power_creatures(rows))
            select.assert_called_once()
        self.assertIsNone(aggregates.current_creature_power_control(
            (*rows, replace(first, object_id="unknown", ref="U", effective_power=None)), "A", require_all=False,
        ))

    def test_power_threshold_reuses_native_snapshot_of_controlled_public_creatures(self):
        from unittest.mock import patch

        from quorune import object_query as owner
        from quorune.card_programs.runtime import _FixedPublicStateSnapshotResolver
        from quorune.characteristic_read_frames import characteristic_read_frame
        from quorune.continuous_conditions import FixedPublicStateConditionKind, FixedPublicStateConditionSpec
        from quorune.public_characteristic_aggregate_model import (
            CONTROLLED_CREATURES_POWER_QUERY,
            PublicCharacteristicAggregateSpec,
        )

        native = owner._quorune_rules_native
        if native is None:
            self.skipTest("Native rules extension is not installed")
        cards = {
            str(index): SimpleNamespace(object_id=str(index), zone="battlefield", controller="A",
                                       phased_out=index == 9)
            for index in range(10)
        }
        cards["8"].controller = "B"
        scope = SimpleNamespace(cards=cards, players={"A": SimpleNamespace(zones={"battlefield": tuple(cards)})})
        source = SimpleNamespace(controller="A")
        specs = {key: ObjectQueryResult(key, "ref-" + key, "Synthetic", "B", card.controller, card.zone,
                                       types=("creature",), effective_power=int(key) - 2)
                 for key, card in cards.items()}
        aggregate = PublicCharacteristicAggregateSpec("power", "sum", "source_controller",
                                                      CONTROLLED_CREATURES_POWER_QUERY)
        distinct = PublicCharacteristicAggregateSpec("power", "distinct_count", "source_controller",
                                                      CONTROLLED_CREATURES_POWER_QUERY, schema_version=2)
        conditions = [
            FixedPublicStateConditionSpec(FixedPublicStateConditionKind.PUBLIC_POWER_AGGREGATE_AT_LEAST,
                                          amount=amount, aggregate=operation, schema_version=9)
            for operation, amount in ((aggregate, 12), (aggregate, 13), (distinct, 8), (distinct, 9))
        ]
        resolver = _FixedPublicStateSnapshotResolver(scope, lambda card: specs[card.object_id], None)
        with patch.object(native, "public_power_totals", wraps=native.public_power_totals) as prepare:
            with characteristic_read_frame(object()):
                actual = [resolver._condition_quantity(source, condition) for condition in conditions]
            prepare.assert_called_once()
        self.assertEqual([1, 0, 1, 0], actual)

    def test_optional_native_query_preserves_fractional_values_and_row_order(self):
        from unittest.mock import patch
        from quorune import object_query as owner

        native = owner._quorune_rules_native
        if native is None:
            self.skipTest("Native rules extension is not installed")
        values = (1, 3.5, 2.5, 3, float("nan"), 0, 4, 1.5)
        rows = tuple(owner.ObjectQueryResult(
            str(index), f"A{index}", "Synthetic", "A", "A", "graveyard",
            types=("creature",), mana_value=value,
        ) for index, value in enumerate(values))
        query = owner.ObjectQuerySpec(zones=("graveyard",), types_all=("creature",), token=False, mana_value_max=3)
        from quorune.characteristic_read_frames import characteristic_read_frame

        with patch.object(native, "ObjectTable", wraps=native.ObjectTable) as prepare:
            with characteristic_read_frame(object()):
                actual = owner.query_objects(rows, query)
                prepare.assert_not_called()
                for _ in range(3):
                    self.assertEqual(actual, owner.query_objects(rows, query))
        prepare.assert_called_once()
        with patch.object(owner, "_quorune_rules_native", None):
            self.assertEqual(actual, owner.query_objects(rows, query))
        self.assertEqual(tuple(row.ref for row in actual), ("A0", "A2", "A3", "A5", "A7"))
        mutable = list(rows)
        with patch.object(native, "ObjectTable", wraps=native.ObjectTable) as prepare:
            with characteristic_read_frame(object()):
                for _ in range(3):
                    self.assertEqual(owner.query_objects(mutable, query), actual)
                mutable.reverse()
                for _ in range(3):
                    self.assertEqual(owner.query_objects(mutable, query), tuple(reversed(actual)))
        self.assertEqual(prepare.call_count, 2)

    def test_native_permanent_mana_value_uses_the_live_bound(self):
        from unittest.mock import patch

        from quorune import object_query as owner
        from quorune.characteristic_read_frames import characteristic_read_frame

        native = owner._quorune_rules_native
        if native is None:
            self.skipTest("Native rules extension is not installed")
        rows = tuple(ObjectQueryResult(
            str(index), f"R{index}", "Synthetic", "A", "A", "battlefield",
            types=("creature",), mana_value=value,
        ) for index, value in enumerate((0, 1, 2.5, 3, 3.5, 4, float("nan"), 5)))
        query = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), permanent_mana_value_max=3)
        with patch.object(native, "ObjectTable", wraps=native.ObjectTable) as prepare:
            with characteristic_read_frame(object()):
                for _ in range(4):
                    self.assertEqual(rows[:4], query_objects(rows, query))
            prepare.assert_called_once()


    def test_nonowner_control_matches_public_live_controller_without_changing_owner(self):
        from dataclasses import replace

        query = ObjectQuerySpec(zones=("battlefield",), controller="A", types_all=("creature",),
                                controlled_by_nonowner=True)
        creature = ObjectQueryResult(object_id="body", ref="BODY", printed_name="Fixture",
                                     owner="B", controller="A", zone="battlefield", types=("creature",))
        self.assertEqual((creature,), query_objects((creature,), query))
        for change in ({"controller": "B"}, {"owner": "A"}, {"controller": "C"},
                       {"zone": "hand"}, {"phased_out": True}, {"types": ("artifact",)}, {"owner": ""}):
            with self.subTest(change=change):
                self.assertFalse(query_objects((replace(creature, **change),), query))
        shifted = replace(creature, controller="C")
        self.assertEqual((shifted,), query_objects((shifted,), replace(query, controller="C")))
        self.assertEqual("B", shifted.owner)

    def test_omitting_the_nonowner_qualification_is_detected(self):
        from dataclasses import replace
        from unittest.mock import patch
        from quorune.object_query import object_matches_query

        def omit_owner(row, compiled):
            altered = replace(compiled,controlled_by_nonowner=False,_serialization_version=2)
            return object_matches_query(row,altered)

        with patch("quorune.object_query.object_matches_query",side_effect=omit_owner):
            result = unittest.TestResult()
            type(self)("test_nonowner_control_matches_public_live_controller_without_changing_owner").run(result)
        self.assertEqual([],result.errors)
        self.assertTrue(any("'owner': 'A'" in str(case) for case, _detail in result.failures))

    def test_nonowner_control_preserves_old_bytes_and_requires_exact_raw_scope(self):
        from dataclasses import replace

        from quorune.object_predicate import NONOWNER_CONTROL_QUERY_CAPABILITY, object_query_capabilities

        legacy = ObjectQuerySpec(zones=("battlefield",), controller="A", types_all=("creature",))
        historical = legacy.to_dict()
        query = replace(legacy, controlled_by_nonowner=True)
        wire = query.to_dict()
        self.assertEqual({**historical,"controlled_by_nonowner":True}, wire)
        self.assertEqual(historical, ObjectQuerySpec.from_dict(historical).to_dict())
        self.assertEqual(wire, ObjectQuerySpec.from_dict(wire).to_dict())
        self.assertEqual((NONOWNER_CONTROL_QUERY_CAPABILITY,), object_query_capabilities(wire))
        self.assertEqual((NONOWNER_CONTROL_QUERY_CAPABILITY,), object_query_capabilities(query))
        for change in ({"controlled_by_nonowner": False}, {"controlled_by_nonowner": 1},
                       {"zones": ["graveyard"]}, {"owner": "B"}, {"include_phased_out": True},
                       {"types_all": ["artifact"]}, {"colors_all": ["G"]}, {"token": True}, {"unknown": True}):
            with self.subTest(change=change), self.assertRaises(ObjectQueryError):
                ObjectQuerySpec.from_dict({**wire,**change})

    def test_fixed_public_graveyard_mana_bound_omission_is_killed(self):
        from dataclasses import replace
        from unittest.mock import patch
        from quorune.object_query import object_matches_query

        def omit_bound(row, query):
            if query.mana_value_max is not None:
                query = replace(query, mana_value_max=None, _serialization_version=2)
            return object_matches_query(row, query)

        with patch("quorune.object_query.object_matches_query", side_effect=omit_bound):
            with self.assertRaises(AssertionError):
                self.test_fixed_public_graveyard_mana_value_bound_preserves_older_wire_shapes()

    def test_fixed_public_graveyard_mana_value_bound_preserves_older_wire_shapes(self):
        from dataclasses import replace
        from quorune.object_query import ObjectQueryResult, query_objects

        old = ObjectQuerySpec(zones=("graveyard",), types_all=("creature",), token=False)
        before = old.to_dict()
        self.assertNotIn("mana_value_max", before)
        bounded = replace(old, mana_value_max=2)
        wire = bounded.to_dict()
        self.assertEqual(2, wire["mana_value_max"])
        self.assertEqual(wire, ObjectQuerySpec.from_dict(wire).to_dict())
        self.assertEqual(before, ObjectQuerySpec.from_dict(before).to_dict())
        rows = tuple(ObjectQueryResult(object_id=str(value), logical_object_id=str(value)+":0",
            ref="mana-"+str(value), printed_name="Public card", owner="A", controller="A",
            zone="graveyard", types=("creature",), token=False, mana_value=value)
            for value in (0, 2, 3))
        self.assertEqual({"mana-0", "mana-2"}, {row.ref for row in query_objects(rows, bounded)})
        self.assertEqual({"mana-0"}, {row.ref for row in query_objects(rows, replace(old, mana_value_max=0))})
        for value in (True, False, -1, 21, 2.0, "2"):
            with self.subTest(bound=value), self.assertRaises(ValueError):
                replace(old, mana_value_max=value)
        hand_bounded = replace(bounded, zones=("hand",))
        self.assertEqual(("hand",), hand_bounded.zones)
        self.assertEqual(2, hand_bounded.mana_value_max)
        for fields in ({"zones": ("battlefield",)}, {"zones": ("exile",)}, {"zones": ("library",)}, {"token": None}, {"token": True}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                replace(bounded, **fields)
        for malformed in ({**wire, "mana_value_max": None}, {**wire, "mana_value_max": None, "commander": False},
                {**wire, "future_field": True}):
            with self.subTest(wire=malformed), self.assertRaises(ValueError):
                ObjectQuerySpec.from_dict(malformed)

    def test_numeric_public_query_uses_exact_effective_stats_and_preserves_legacy_shapes(self):
        from dataclasses import replace
        from quorune.target_numeric import TargetNumericCharacteristic, TargetNumericCharacteristicSpec, TargetNumericComparison
        numeric = TargetNumericCharacteristicSpec(TargetNumericCharacteristic.POWER, TargetNumericComparison.AT_LEAST, 4)
        query = ObjectQuerySpec(zones=('battlefield',), types_all=('creature',), numeric_characteristic=numeric)
        rows = [replace(self.rows[1], zone='battlefield', effective_power=value) for value in (None, 3, 4, 5)]
        self.assertEqual((4, 5), tuple(row.effective_power for row in query_objects(rows, query)))
        serialized = query.to_dict()
        self.assertEqual(query, ObjectQuerySpec.from_dict(serialized))
        legacy = ObjectQuerySpec(types_all=('creature',)).to_dict()
        self.assertNotIn('numeric_characteristic', legacy)
        self.assertEqual(legacy, ObjectQuerySpec.from_dict(legacy).to_dict())
        malformed = dict(serialized)
        malformed['numeric_characteristic'] = {**numeric.to_dict(), 'value': True}
        with self.assertRaises(ObjectQueryError):
            ObjectQuerySpec.from_dict(malformed)

    def test_numeric_public_query_cannot_implicitly_enter_live_layers_or_quantities(self):
        from quorune.target_numeric import TargetNumericCharacteristicSpec, TargetNumericCharacteristic, TargetNumericComparison
        from quorune.characteristic_fragments import CharacteristicQuantitySpec, CharacteristicQuantityScope, CharacteristicFragmentError
        from quorune.continuous_effects import _matches, CharacteristicState, ContinuousEffectError
        query = ObjectQuerySpec(zones=('battlefield',), types_all=('creature',), numeric_characteristic=
            TargetNumericCharacteristicSpec(TargetNumericCharacteristic.POWER, TargetNumericComparison.AT_LEAST, 4))
        with self.assertRaises(CharacteristicFragmentError):
            CharacteristicQuantitySpec(scope=CharacteristicQuantityScope.CONTROLLER_ZONE, query=query)
        with self.assertRaises(ContinuousEffectError):
            _matches(query, CharacteristicState(name='Boundary', controller='A', card_types={'Creature'}, power=4, toughness=4), {})

    def setUp(self):
        self.rows = (
            ObjectQueryResult(
                object_id="one",
                ref="C1",
                printed_name="Citadel",
                owner="A",
                controller="A",
                zone="battlefield",
                types=("artifact", "land"),
                subtypes=("swamp",),
                supertypes=(),
                colors=(),
                keywords=("indestructible",),
            ),
            ObjectQueryResult(
                object_id="two",
                ref="C2",
                printed_name="Familiar",
                owner="A",
                controller="B",
                zone="graveyard",
                types=("creature",),
                subtypes=("cat",),
                supertypes=(),
                colors=("B",),
                keywords=(),
                tapped=True,
            ),
        )

    def test_query_composes_zone_relation_and_effective_characteristics(self):
        self.assertEqual(
            ("C1",),
            tuple(
                row.ref
                for row in query_objects(
                    self.rows,
                    ObjectQuerySpec(
                        zones=("battlefield",),
                        controller="A",
                        types_all=("land",),
                        subtypes_all=("swamp",),
                        keywords_all=("indestructible",),
                    ),
                )
            ),
        )

    def test_types_any_is_distinct_from_types_all(self):
        self.assertEqual(
            ("C1", "C2"),
            tuple(
                row.ref
                for row in query_objects(
                    self.rows,
                    ObjectQuerySpec(types_any=("land", "creature")),
                )
            ),
        )
        self.assertEqual(
            (),
            tuple(
                row.ref
                for row in query_objects(
                    self.rows,
                    ObjectQuerySpec(types_all=("land", "creature")),
                )
            ),
        )

    def test_non_target_query_preserves_owner_controller_distinction(self):
        self.assertEqual(
            ("C2",),
            tuple(
                row.ref
                for row in query_objects(
                    self.rows,
                    ObjectQuerySpec(
                        zones=("graveyard",),
                        owner="A",
                        controller="B",
                        types_all=("creature",),
                        tapped=True,
                    ),
                )
            ),
        )

    def test_inputs_and_results_are_immutable(self):
        original = list(self.rows)
        result = query_objects(original, ObjectQuerySpec(types_all=("land",)))
        original.clear()
        self.assertEqual(("C1",), tuple(row.ref for row in result))

    def test_exact_numeric_characteristics_apply_counters_and_fail_closed(self):
        card = SimpleNamespace(
            annotations={"until_end_of_turn": {"power": 1}},
            counters={"+1/+1": 2, "-1/-1": 1},
        )
        self.assertEqual(
            5,
            exact_numeric_characteristic(
                card,
                {"power": "3", "toughness": "*"},
                "power",
            ),
        )
        self.assertIsNone(
            exact_numeric_characteristic(
                card,
                {"power": "3", "toughness": "*"},
                "toughness",
            )
        )
        with self.assertRaisesRegex(ValueError, "power or toughness"):
            exact_numeric_characteristic(card, {}, "loyalty")

    def test_color_all_any_and_known_visibility_are_distinct(self):
        rows = (
            ObjectQueryResult(
                "both", "BOTH", "Both", "A", "A", "battlefield",
                colors=("U", "R"),
            ),
            ObjectQueryResult(
                "red", "RED", "Red", "A", "A", "battlefield",
                colors=("R",),
            ),
            ObjectQueryResult(
                "hidden", "HIDDEN", "Hidden", "A", "A", "graveyard",
                colors=("U", "R"), known_to_actor=False,
            ),
        )
        self.assertEqual(
            ("BOTH",),
            tuple(
                row.ref
                for row in query_objects(
                    rows,
                    ObjectQuerySpec(
                        colors_all=("R", "U"), known_to_actor=True
                    ),
                )
            ),
        )
        self.assertEqual(
            ("BOTH", "RED"),
            tuple(
                row.ref
                for row in query_objects(
                    rows,
                    ObjectQuerySpec(colors_any=("R",), known_to_actor=True),
                )
            ),
        )

    def test_query_serialization_is_strict_and_canonical(self):
        spec = ObjectQuerySpec(
            zones=("GRAVEYARD", "battlefield"),
            types_all=("Creature",),
            colors_all=("u",),
            colors_any=("R",),
            known_to_actor=True,
        )
        serialized = spec.to_dict()
        self.assertEqual(spec, ObjectQuerySpec.from_dict(serialized))
        self.assertEqual(["battlefield", "graveyard"], serialized["zones"])
        self.assertEqual(["U"], serialized["colors_all"])
        self.assertEqual([], serialized["types_any"])
        malformed = dict(serialized)
        malformed["surprise"] = True
        with self.assertRaisesRegex(ObjectQueryError, "unknown surprise"):
            ObjectQuerySpec.from_dict(malformed)

    def test_opponent_exclusion_and_color_cardinality_are_canonical(self):
        rows = (
            ObjectQueryResult(
                "own", "OWN", "Own", "A", "A", "battlefield",
                colors=("R", "U"),
            ),
            ObjectQueryResult(
                "mono", "MONO", "Mono", "B", "B", "battlefield",
                colors=("U",),
            ),
            ObjectQueryResult(
                "multi", "MULTI", "Multi", "C", "C", "battlefield",
                colors=("G", "W"),
            ),
        )
        spec = ObjectQuerySpec(
            zones=("battlefield",),
            excluded_controllers=("A",),
            minimum_color_count=2,
        )
        self.assertEqual(
            ("MULTI",),
            tuple(row.ref for row in query_objects(rows, spec)),
        )
        serialized = spec.to_dict()
        self.assertEqual(["A"], serialized["excluded_controllers"])
        self.assertEqual(2, serialized["minimum_color_count"])
        self.assertEqual(spec, ObjectQuerySpec.from_dict(serialized))
        with self.assertRaisesRegex(ObjectQueryError, "minimum_color_count"):
            ObjectQuerySpec(minimum_color_count=True)
        with self.assertRaisesRegex(ObjectQueryError, "unique strings"):
            ObjectQuerySpec(excluded_controllers=("A", "A"))

    def test_legacy_query_shape_round_trips_without_changing_record_bytes(self):
        serialized = ObjectQuerySpec(types_all=("creature",)).to_dict()
        serialized.pop("types_any")
        restored = ObjectQuerySpec.from_dict(serialized)
        self.assertEqual(serialized, restored.to_dict())
        self.assertEqual([], restored.canonical_dict()["types_any"])

    def test_negative_keyword_query_is_versioned_and_round_trips(self):
        rows = (
            ObjectQueryResult(
                "ground",
                "GROUND",
                "Ground",
                "A",
                "A",
                "battlefield",
                types=("creature",),
            ),
            ObjectQueryResult(
                "flying",
                "FLYING",
                "Flying",
                "B",
                "B",
                "battlefield",
                types=("creature",),
                keywords=("flying",),
            ),
        )
        spec = ObjectQuerySpec(
            zones=("battlefield",),
            types_all=("creature",),
            keywords_none=("flying",),
        )
        self.assertEqual(
            ("GROUND",),
            tuple(row.ref for row in query_objects(rows, spec)),
        )
        serialized = spec.to_dict()
        self.assertEqual(["flying"], serialized["keywords_none"])
        self.assertEqual(spec, ObjectQuerySpec.from_dict(serialized))

    def test_term_lists_reject_nonstrings_empty_values_and_case_duplicates(self):
        malformed_values = (
            (1,),
            (True,),
            ({"type": "creature"},),
            ("",),
            ("Creature", "creature"),
        )
        for values in malformed_values:
            with self.subTest(values=values), self.assertRaises(
                ObjectQueryError
            ):
                ObjectQuerySpec(types_all=values)

        serialized = ObjectQuerySpec().to_dict()
        for values in malformed_values:
            malformed = dict(serialized)
            malformed["keywords_all"] = list(values)
            with self.subTest(persisted=values), self.assertRaises(
                ObjectQueryError
            ):
                ObjectQuerySpec.from_dict(malformed)

    def test_identity_fields_reject_coercion_and_empty_values(self):
        for field_name in ("owner", "controller", "exclude_ref"):
            for value in (1, True, {"seat": "A"}, ""):
                with self.subTest(
                    field=field_name, value=value
                ), self.assertRaises(ObjectQueryError):
                    ObjectQuerySpec(**{field_name: value})

        canonical = ObjectQuerySpec(owner="A", controller="B")
        self.assertEqual("A", canonical.owner)
        self.assertEqual("B", canonical.controller)
