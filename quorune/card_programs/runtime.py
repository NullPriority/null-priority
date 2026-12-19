from __future__ import annotations
from quorune.native_rules import native as _native, translated_wire as _generated_wire

from ..entry_copy import copiable_oracle_id
from ..team import TeamLedger
from ..rules.influence_snapshot import EffectOrigin, influence_snapshot, in_scope

from dataclasses import dataclass, field, replace
from typing import Any, TYPE_CHECKING, Callable, Mapping, Protocol, Sequence

from ..attachments import attached_object_identity,current_attached_player_seat
from ..ability_fragments import canonical_ability_fragments, static_component_keys, static_component_keys_from_canonical
from ..characteristic_query_boundary_model import characteristic_query_boundary_version
from ..entry_designations import LINKED_PLAYER_PROTECTION_HANDLER_ID
from ..rules.linked_entry_opponent import bound_linked_entry_player
from ..continuous_effects import ContinuousEffect
from ..continuous_conditions import (
    FIXED_PUBLIC_STATE_CHARACTERISTICS_HANDLER_ID,
    FIXED_PUBLIC_STATE_GRANTED_ABILITY_HANDLER_ID,
    BLOCK_DECLARATION_TIMING_FACTS,
    GREATEST_CREATURE_POWER_FACTS,
    FixedPublicStateConditionKind,
    FixedPublicStateFact,
    FixedPublicStateConditionSpec,
    FixedPublicStateConditionSnapshot,
    FixedPublicStateConditionError,
)
from ..defender_permission import CONDITIONAL_DEFENDER_PERMISSION_HANDLER
from ..as_unblocked import CONDITIONAL_AS_UNBLOCKED_HANDLER
from ..continuous_effects import Layer
from ..characteristic_fragments import CharacteristicQuantitySpec
from ..drawing.restrictions import drawn_this_turn
from ..object_query import ObjectQueryResult, ObjectQuerySpec, object_matches_query
from ..permanent_designations import current_class_level, permanent_numeric_designations
from ..rules.player_speed_model import player_speed
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.context import SemanticNodeError
from ..semantic_runtime import (
    ATTACHED_FIXED_CHARACTERISTICS_HANDLER_ID,
    ContinuousEffectSourceContext,
    default_continuous_effect_component_registry,
)
from ..turn_history import current_turn_history_events
from ..card_program_faces import room_program_face_is_active
from ..cipher_model import CIPHER_GRANT_HANDLER
from ..combat import current_block_counterpart_ids
from ..continuous_conditions import (
    GRAVEYARD_CONDITIONAL_GRANT_HANDLER_ID,
    GRAVEYARD_QUERY_GRANT_HANDLER_ID,
    OwnerRelativeConditionSource,
)
from ..continuous_effect_model import ContinuousObjectIdentity
from ..entry_designations import LINKED_COLOR_PROTECTION_HANDLER_ID
from ..leveler_bands import LEVELER_BANDS_HANDLER_ID
from ..linked_card_type import PROTECTION_HANDLER as _LINKED_CARD_TYPE_PROTECTION_HANDLER, bound_card_type
from ..linked_exile_activation_model import (
    LINKED_EXILE_ACTIVATION_HANDLER,
    LINKED_SELF_ACTIVATION_HANDLER,
    descriptor_binding as _linked_exile_descriptor_binding,
    self_descriptor_binding as _linked_exile_self_descriptor_binding,
)
from ..protection_attachment_exceptions import (
    CONTROLLED_ATTACHMENT_PROTECTION_HANDLER,
    simultaneous_attached_protection_cutoff,
)
from ..public_history_query_model import (
    current_plus_one_counter_placement_query,
    matching_public_history_events,
)
from ..rules.granted_characteristic_shapes import granted_characteristic_handlers_are_closed
from ..rules.resolved_land_name import (
    DESIGNATION_FIELD as _LAND_NAME_DESIGNATION_FIELD,
    current_linked_land_names,
)
from ..semantic_runtime.combat_metadata import LIVE_COMBAT_COUNTERPART_LIFELINK_HANDLER
from ..semantic_runtime.qualified_attached_settings import HANDLER as _QUALIFIED_ATTACHMENT_HANDLER
from ..soulbond_model import SOULBOND_GRANT_HANDLER
from ..composition_characteristics import copied_static_component_instances_from_canonical

_HOT_RUNTIME_IMPORTS: dict[str, Any] = {}
_SOURCE_CONTEXT_MODS: tuple[Any, ...] | None = None


def _hot_import(key: str, loader: Callable[[], Any]) -> Any:
    value = _HOT_RUNTIME_IMPORTS.get(key)
    if value is None:
        value = loader()
        _HOT_RUNTIME_IMPORTS[key] = value
    return value


def _source_context_mods():
    global _SOURCE_CONTEXT_MODS
    if _SOURCE_CONTEXT_MODS is None:
        from .. import linked_exile_characteristic_model
        from ..semantic_runtime import (
            chosen_name_land_mana,
            experience_characteristics,
            quantified_anthems,
        )
        # Store module refs so unittest.mock.patch on any helper remains live.
        _SOURCE_CONTEXT_MODS = (
            linked_exile_characteristic_model,
            chosen_name_land_mana,
            experience_characteristics,
            quantified_anthems,
        )
    return _SOURCE_CONTEXT_MODS

if TYPE_CHECKING:
    from ..semantics import SemanticRegistry
    from ..semantics import SemanticProgram


class ContinuousRuntimeState(Protocol):
    turn_order: Sequence[str]
    players: Mapping[str, Any]
    cards: Mapping[str, Any]
    characteristic_query_boundary_version: int | None
    phase: str
    step: str
    combat: Any
    unblocked_attacker_event_version: int | None


@dataclass(slots=True)
class ContinuousEffectCollectionMetrics:
    collection_calls: int = 0
    battlefield_objects_inspected: int = 0
    card_program_lookups: int = 0
    descriptors_inspected: int = 0
    effects_produced: int = 0

    def to_dict(self) -> dict[str, int]:
        if type(self) is ContinuousEffectCollectionMetrics:
            native = _generated_wire("wire_continuous_effect_collection_metrics", self)
            if native is not None:
                return native
        return {
            "collection_calls": self.collection_calls,
            "battlefield_objects_inspected": self.battlefield_objects_inspected,
            "card_program_lookups": self.card_program_lookups,
            "descriptors_inspected": self.descriptors_inspected,
            "effects_produced": self.effects_produced,
        }


@dataclass(slots=True)
class _FixedPublicStateSnapshotResolver:
    state: ContinuousRuntimeState
    public_object_resolver: Callable[[Any], ObjectQueryResult] | None
    quantity_resolver: Callable[[Any, CharacteristicQuantitySpec], int] | None
    public_object_cache: dict[str, ObjectQueryResult] = field(
        default_factory=dict
    )
    controlled_power_cache: dict[tuple[str, ObjectQuerySpec], tuple[int, int] | None] = field(default_factory=dict)
    quantity_cache: dict[tuple[str, CharacteristicQuantitySpec], int] = field(
        default_factory=dict
    )

    def _public_object(self, candidate: Any) -> ObjectQueryResult | None:
        if self.public_object_resolver is None:
            return None
        object_id = str(candidate.object_id)
        if object_id not in self.public_object_cache:
            self.public_object_cache[object_id] = self.public_object_resolver(
                candidate
            )
        return self.public_object_cache[object_id]

    def _query_matches(
        self,
        candidate: Any | None,
        condition: FixedPublicStateConditionSpec,
    ) -> bool | None:
        if self.public_object_resolver is None:
            return None
        if candidate is None:
            return False
        assert condition.predicate is not None
        row = self._public_object(candidate)
        assert row is not None
        numeric = condition.predicate.numeric_characteristic
        if numeric is not None and row.zone == 'battlefield' and not row.phased_out and 'creature' in row.types:
            from ..target_numeric import TargetNumericCharacteristic
            value = (row.effective_power if numeric.characteristic is TargetNumericCharacteristic.POWER
                else row.effective_toughness)
            if value is None:
                return None
        return object_matches_query(row, condition.predicate)

    def _power_aggregate_result(self, source: Any, condition: FixedPublicStateConditionSpec) -> int | None:
        from ..public_characteristic_aggregates import controlled_creature_power_totals

        if self.public_object_resolver is None:
            return None
        aggregate = condition.aggregate
        key = (source.controller, aggregate.query)
        if key not in self.controlled_power_cache:
            rows = self._controlled_battlefield(source.controller)
            self.controlled_power_cache[key] = (
                controlled_creature_power_totals(rows, aggregate.query) if rows is not None else None
            )
        totals = self.controlled_power_cache[key]
        if totals is None:
            return None
        total, distinct = totals
        value = total if aggregate.reduction == "sum" else distinct
        return int(value >= condition.amount)

    def _controlled_battlefield(self, controller: str) -> tuple[ObjectQueryResult, ...] | None:
        rows = []
        for object_id in self.state.players[controller].zones["battlefield"]:
            card = self.state.cards.get(object_id)
            if card is None:
                return None
            if card.zone != "battlefield" or card.phased_out or card.controller != controller:
                continue
            row = self._public_object(card)
            if row is None:
                return None
            rows.append(row)
        return tuple(rows)

    def _greatest_creature_power_result(
        self, source: Any, condition: FixedPublicStateConditionSpec,
    ) -> int | None:
        from ..public_characteristic_aggregates import current_creature_power_control

        if self.public_object_resolver is None:
            return None
        rows = []
        reached = _effect_seats(self.state, source)
        for card in self.state.cards.values():
            if card.zone != "battlefield" or card.phased_out or not in_scope(card, reached):
                continue
            row = self._public_object(card)
            if row is None:
                return None
            rows.append(row)
        result = current_creature_power_control(
            tuple(rows), source.controller,
            require_all=condition.fact is FixedPublicStateFact.CONTROLS_EACH_GREATEST_POWER_CREATURE,
        )
        return int(result) if result is not None else None

    def _condition_quantity(
        self,
        source: Any,
        condition: FixedPublicStateConditionSpec,
    ) -> int | None:
        if condition.fact is FixedPublicStateFact.CONTROLLER_UNLOCKED_ROOM_DOORS:
            from ..card_program_faces import controlled_unlocked_room_door_count

            return (controlled_unlocked_room_door_count(self.state, source.controller, self._public_object)
                    if source is not None else None)
        if condition.fact is FixedPublicStateFact.UNIQUE_PLAYER_MAXIMUM:
            from ..player_maximum import current_player_maximum
            from ..player_maximum_model import PlayerMaximumSpec
            try:return int(current_player_maximum(self.state,PlayerMaximumSpec(condition.fact_parameter),public_object_resolver=self._public_object) is not None)
            except ValueError:return None
        if condition.fact is FixedPublicStateFact.OPPONENT_HAS_GREATER_METRIC:
            from ..player_maximum import opponent_has_greater_metric
            from ..player_maximum_model import PlayerMaximumSpec
            try:return int(opponent_has_greater_metric(self.state,source.controller,PlayerMaximumSpec(condition.fact_parameter),public_object_resolver=self._public_object))
            except ValueError:return None
        if condition.fact is FixedPublicStateFact.OPPONENT_CREATURE_COUNT_MAXIMUM:
            from ..player_maximum import maximum_opponent_creature_count

            return maximum_opponent_creature_count(
                self.state, source.controller, public_object_resolver=self._public_object,
            ) if source is not None else None
        if condition.fact is FixedPublicStateFact.OPPONENT_LAND_COUNT_MAXIMUM:
            from ..player_maximum import maximum_opponent_land_count

            return maximum_opponent_land_count(
                self.state, source.controller, public_object_resolver=self._public_object,
            ) if source is not None else None
        if condition.fact is FixedPublicStateFact.CONTROLS_A_GREATEST_MANA_VALUE_ARTIFACT:
            from ..public_characteristic_aggregates import current_greatest_artifact_mana_value_control

            result = current_greatest_artifact_mana_value_control(
                self.state, source.controller, self._public_object,
            )
            return int(result) if result is not None else None
        if condition.fact in GREATEST_CREATURE_POWER_FACTS:
            return self._greatest_creature_power_result(source, condition)
        if condition.aggregate is not None:
            return self._power_aggregate_result(source, condition)
        if condition.history_query is not None:
            from ..public_history_query_model import public_history_query_value
            return public_history_query_value(self.state,source.controller,condition.history_query,
                                              source_incarnation=getattr(source,"logical_object_id",None))
        if condition.kind is FixedPublicStateConditionKind.CONTROLLER_CREATURE_NUMERIC_EXISTS:
            if self.public_object_resolver is None:
                return None
            assert condition.predicate is not None
            rows = tuple(self._public_object(self.state.cards[oid])
                for oid in self.state.players[source.controller].zones['battlefield'])
            numeric = condition.predicate.numeric_characteristic
            assert numeric is not None
            from ..target_numeric import TargetNumericCharacteristic
            if any(row is not None and not row.phased_out and 'creature' in row.types
                    and (row.effective_power if numeric.characteristic is TargetNumericCharacteristic.POWER
                        else row.effective_toughness) is None for row in rows):
                return None
            predicate = (replace(condition.predicate, exclude_ref=source.ref)
                if condition.predicate.exclude_ref == '$source.zone_object' else condition.predicate)
            return sum(object_matches_query(row, predicate) for row in rows if row is not None)
        if condition.kind is FixedPublicStateConditionKind.PUBLIC_FACT_AT_LEAST:
            return self._public_fact_quantity(source, condition)
        if self.quantity_resolver is None or condition.quantity is None:
            return None
        key = (source.object_id, condition.quantity)
        if key not in self.quantity_cache:
            self.quantity_cache[key] = self.quantity_resolver(
                source,
                condition.quantity,
            )
        return self.quantity_cache[key]

    def _public_fact_quantity(
        self,
        source: Any,
        condition: FixedPublicStateConditionSpec,
    ) -> int | None:
        fact = condition.fact
        if not isinstance(fact, FixedPublicStateFact):
            return None
        if fact in BLOCK_DECLARATION_TIMING_FACTS:
            from ..rules.combat_window import combat_fact_holds

            return int(combat_fact_holds(self.state, getattr(source, "controller", None), fact))
        if fact is FixedPublicStateFact.PERMANENT_COLOR_IS_MOST_COMMON:
            return self._most_common_color_quantity(condition, source)
        if source is None:
            return None
        from ..initiative_model import DUNGEON_STATUS_FACTS, dungeon_status_value
        if fact.value in DUNGEON_STATUS_FACTS:
            return dungeon_status_value(self.state, source.controller, fact.value, condition.fact_parameter)
        from ..public_zone_condition_model import public_zone_fact_value
        zone_value = public_zone_fact_value(self.state, source.controller, fact.value, condition.fact_parameter)
        if zone_value is not None:
            return zone_value
        if fact is FixedPublicStateFact.CONTROLLER_LARGEST_CREATURE_TYPE_GROUP:
            from collections import Counter
            from ..shared_creature_type_model import canonical_creature_types

            rows = self._controlled_battlefield(source.controller)
            if rows is None:
                return None
            # One common subtype must cover the whole group. A changeling
            # cannot connect two creatures that share no type with each other.
            counts = Counter(subtype for row in rows if "creature" in row.types
                             for subtype in canonical_creature_types(row.subtypes))
            return max(counts.values(), default=0)
        if fact is FixedPublicStateFact.CONTROLLER_CONTROLS_OWN_COMMANDER:
            return int(any(card.zone == 'battlefield' and not card.phased_out
                and card.is_commander and card.owner == source.controller and card.controller == source.controller
                for card in self.state.cards.values()))
        if fact is FixedPublicStateFact.CONTROLLER_LACKS_RING_BEARER:
            from ..ring_state import player_controls_ring_bearer

            return int(not player_controls_ring_bearer(self.state, source.controller))
        if fact is FixedPublicStateFact.CONTROLLER_TOKENS_CREATED_THIS_TURN:
            from ..turn_history import committed_token_count

            return committed_token_count(self.state, source.controller)
        if fact is FixedPublicStateFact.SOURCE_RENOWNED:
            return int(source.zone == 'battlefield' and not source.phased_out and source.renowned)
        if fact is FixedPublicStateFact.SOURCE_JESKAI_TEMUR_TEMUR_CHOSEN:
            from ..entry_designations import EntryDesignationKind

            return int(source.zone == "battlefield" and not source.phased_out
                       and source.annotations.get(EntryDesignationKind.JESKAI_TEMUR_FACTION.annotation) == "Temur")
        if fact is FixedPublicStateFact.SOURCE_PAID_IMPENDING_WITH_TIME_COUNTER:
            from ..rules.impending import has_paid_impending_time_counter

            return int(has_paid_impending_time_counter(source))
        if fact in {
            FixedPublicStateFact.CONTROLLER_GRAVEYARD_DISTINCT_CARD_TYPES,
            FixedPublicStateFact.CONTROLLER_GRAVEYARD_DISTINCT_MANA_VALUES,
            FixedPublicStateFact.CONTROLLER_GRAVEYARD_HAS_INSTANT_AND_SORCERY,
        }:
            return self._graveyard_fact_quantity(source, fact)
        if fact in {
            FixedPublicStateFact.CONTROLLER_HAND_ADVANTAGE,
            FixedPublicStateFact.CONTROLLER_LIFE_ABOVE_STARTING,
            FixedPublicStateFact.CONTROLLER_AT_OR_ABOVE_STARTING_LIFE,
            FixedPublicStateFact.CONTROLLER_BELOW_STARTING_LIFE,
            FixedPublicStateFact.CONTROLLER_AT_OR_BELOW_HALF_STARTING_LIFE,
        }:
            return self._player_fact_quantity(source, fact)
        return self._history_fact_quantity(source, condition)

    def _most_common_color_quantity(
        self, condition: FixedPublicStateConditionSpec, source: Any = None,
    ) -> int | None:
        if self.public_object_resolver is None:
            return None
        if source is None and influence_snapshot(self.state) is not None:
            return None
        reached = _effect_seats(self.state, source)
        counts = dict.fromkeys('WUBRG', 0)
        for candidate in self.state.cards.values():
            if candidate.zone != 'battlefield' or candidate.phased_out or not in_scope(candidate, reached):
                continue
            row = self._public_object(candidate)
            assert row is not None
            for color in set(row.colors):
                if color not in counts:
                    raise SemanticNodeError('A current public permanent color is malformed')
                counts[color] += 1
        return int(counts[str(condition.fact_parameter)] >= max(counts.values()))

    def _graveyard_fact_quantity(
        self,
        source: Any,
        fact: FixedPublicStateFact,
    ) -> int | None:
        if self.public_object_resolver is None:
            return None
        rows = tuple(
            self._public_object(card)
            for object_id in self.state.players[source.controller].zones["graveyard"]
            if (card := self.state.cards[object_id]).is_card_object
        )
        if any(row is None for row in rows):
            return None
        public_rows = tuple(row for row in rows if row is not None)
        if fact is FixedPublicStateFact.CONTROLLER_GRAVEYARD_DISTINCT_CARD_TYPES:
            return len({value for row in public_rows for value in row.types})
        if fact is FixedPublicStateFact.CONTROLLER_GRAVEYARD_DISTINCT_MANA_VALUES:
            return len({row.mana_value for row in public_rows})
        present_types = {value for row in public_rows for value in row.types}
        return int({"instant", "sorcery"} <= present_types)

    def _history_fact_quantity(
        self,
        source: Any,
        condition: FixedPublicStateConditionSpec,
    ) -> int | None:
        fact = condition.fact
        assert isinstance(fact, FixedPublicStateFact)
        controller = source.controller
        history = getattr(self.state, "turn_history", None)
        turn_sequence = max(0, int(getattr(self.state, "turn_sequence", 0)))
        if history is None or history.schema_version != 1 or history.turn_sequence != turn_sequence:
            return None

        def events(kind: str) -> tuple[Any, ...]:
            recorded = current_turn_history_events(
                history,
                turn_sequence=turn_sequence,
                kind=kind,
            )
            reached = _effect_seats(self.state, source)
            if reached is None:
                return recorded
            # Life events belong to the player whose total changed. For
            # permanent events use control at the event, never current control.
            if kind in {"player_gained_life", "player_lost_life"}:
                return tuple(event for event in recorded if event.target in reached)
            return tuple(event for event in recorded if event.actor in reached)

        if fact is FixedPublicStateFact.ANY_CREATURE_DIED_THIS_TURN:
            return len(events("creature_died"))
        if fact is FixedPublicStateFact.CONTROLLER_COMMITTED_CRIME_THIS_TURN:
            if history.crime_history_version!=1:return None
            return sum(event.actor==controller for event in events('crime_committed'))
        if fact is FixedPublicStateFact.CONTROLLER_ATTACKED_THIS_TURN:
            return sum(event.actor == controller for event in events("creature_attacked"))
        if fact is FixedPublicStateFact.CONTROLLER_DISTINCT_CREATURES_ATTACKED_THIS_TURN:
            return len({event.object_incarnation for event in events("creature_attacked")
                        if event.actor == controller and event.object_incarnation is not None})
        if fact is FixedPublicStateFact.CONTROLLER_PERMANENT_LEFT_THIS_TURN:
            if history.departure_history_version != 1:
                return None
            return sum(event.actor == controller for event in events("permanent_left"))
        if fact is FixedPublicStateFact.OPPONENT_LOST_LIFE_THIS_TURN:
            opponents = _effect_opponents(self.state, source)
            return sum(event.amount for event in events("player_lost_life")
                       if event.target in opponents)

        if fact in {
            FixedPublicStateFact.CONTROLLER_LIFE_GAINED_THIS_TURN,
            FixedPublicStateFact.CONTROLLER_LIFE_LOST_THIS_TURN,
        }:
            event_kind = (
                "player_gained_life"
                if fact is FixedPublicStateFact.CONTROLLER_LIFE_GAINED_THIS_TURN
                else "player_lost_life"
            )
            return sum(
                event.amount
                for event in events(event_kind)
                if event.target == controller
            )
        event_kinds = {
            FixedPublicStateFact.CONTROLLER_PERMANENTS_SACRIFICED_THIS_TURN: (
                "permanent_sacrificed"
            ),
            FixedPublicStateFact.CONTROLLER_CREATURES_DIED_THIS_TURN: (
                "creature_died"
            ),
        }
        if fact in event_kinds:
            return sum(
                event.actor == controller for event in events(event_kinds[fact])
            )
        if fact in {
            FixedPublicStateFact.CONTROLLER_NONLAND_PERMANENTS_ENTERED_THIS_TURN,
            FixedPublicStateFact.CONTROLLER_LANDS_ENTERED_THIS_TURN,
            FixedPublicStateFact.CONTROLLER_OTHER_CREATURES_ENTERED_THIS_TURN,
            FixedPublicStateFact.CONTROLLER_ARTIFACTS_ENTERED_THIS_TURN,
        }:
            entered = tuple(
                event
                for event in events("permanent_entered")
                if event.actor == controller
            )
            if fact is (
                FixedPublicStateFact
                .CONTROLLER_NONLAND_PERMANENTS_ENTERED_THIS_TURN
            ):
                return sum("land" not in event.types for event in entered)
            if fact is FixedPublicStateFact.CONTROLLER_ARTIFACTS_ENTERED_THIS_TURN:
                return sum("artifact" in event.types for event in entered)
            if fact is FixedPublicStateFact.CONTROLLER_LANDS_ENTERED_THIS_TURN:
                return sum('land' in event.types for event in entered)
            return sum(
                "creature" in event.types
                and event.object_incarnation != source.logical_object_id
                for event in entered
            )
        attacks = events("creature_attacked")
        if fact in {
            FixedPublicStateFact.SOURCE_ATTACKED_THIS_TURN,
            FixedPublicStateFact.SOURCE_ATTACKED_BATTLE_THIS_TURN,
        }:
            return sum(
                event.object_incarnation == source.logical_object_id
                and (
                    fact is FixedPublicStateFact.SOURCE_ATTACKED_THIS_TURN
                    or event.target_kind == "battle"
                )
                for event in attacks
            )
        if fact is FixedPublicStateFact.CONTROLLER_ATTACKED_WITH_SUBTYPE_THIS_TURN:
            subtype = str(condition.fact_parameter or "")
            matching = tuple(
                event
                for event in attacks
                if event.actor == controller and subtype in event.types
            )
            if condition.schema_version == 3:
                return len(matching)
            return len(
                {
                    event.object_incarnation
                    for event in matching
                    if event.object_incarnation is not None
                }
            )
        return None

    def _player_fact_quantity(
        self,
        source: Any,
        fact: FixedPublicStateFact,
    ) -> int | None:
        controller = source.controller
        if fact is FixedPublicStateFact.CONTROLLER_HAND_ADVANTAGE:
            controller_count = len(self.state.players[controller].zones["hand"])
            opponent_counts = tuple(
                len(self.state.players[player].zones["hand"])
                for player in _effect_opponents(self.state, source)
            )
            return int(
                bool(opponent_counts)
                and all(controller_count > count for count in opponent_counts)
            )
        starting_life = getattr(
            getattr(self.state, "config", None),
            "starting_life",
            None,
        )
        if type(starting_life) is not int or starting_life <= 0:
            return None
        life = int(self.state.players[controller].life)
        if fact is FixedPublicStateFact.CONTROLLER_LIFE_ABOVE_STARTING:
            return max(0, life - starting_life)
        if fact is FixedPublicStateFact.CONTROLLER_AT_OR_ABOVE_STARTING_LIFE:
            return int(life >= starting_life)
        if fact is FixedPublicStateFact.CONTROLLER_BELOW_STARTING_LIFE:
            return int(life < starting_life)
        if fact is (
            FixedPublicStateFact.CONTROLLER_AT_OR_BELOW_HALF_STARTING_LIFE
        ):
            return int(life * 2 <= starting_life)
        return None

    def snapshot(
        self,
        source: Any,
        condition: FixedPublicStateConditionSpec,
    ) -> FixedPublicStateConditionSnapshot:
        if condition.terms:
            snapshots=tuple(self.snapshot(source,leaf) for leaf in condition.terms)
            return replace(snapshots[0],term_snapshots=snapshots)
        controller = self.state.players[source.controller]
        kind = condition.kind
        turn_sequence = max(0, int(getattr(self.state, "turn_sequence", 0)))
        controller_draw_count = (
            drawn_this_turn(self, source.controller)
            if kind
            is FixedPublicStateConditionKind.CONTROLLER_DRAW_COUNT_AT_LEAST
            else 0
        )
        controller_spell_cast_count = 0
        controller_noncreature_spell_cast_count = 0
        controller_instant_sorcery_cast_count = 0
        if kind in {
            FixedPublicStateConditionKind.CONTROLLER_SPELL_CAST_COUNT_AT_LEAST,
            FixedPublicStateConditionKind
            .CONTROLLER_NONCREATURE_SPELL_CAST_COUNT_AT_LEAST,
            FixedPublicStateConditionKind
            .CONTROLLER_INSTANT_SORCERY_CAST_COUNT_AT_LEAST,
        }:
            cast_events = (
                event
                for event in current_turn_history_events(
                    getattr(self.state, "turn_history", None),
                    turn_sequence=turn_sequence,
                    kind="spell_cast",
                )
                if event.actor == source.controller
            )
            if kind is (
                FixedPublicStateConditionKind.CONTROLLER_SPELL_CAST_COUNT_AT_LEAST
            ):
                controller_spell_cast_count = sum(1 for _event in cast_events)
            elif kind is (
                FixedPublicStateConditionKind
                .CONTROLLER_NONCREATURE_SPELL_CAST_COUNT_AT_LEAST
            ):
                controller_noncreature_spell_cast_count = sum(
                    "creature" not in event.types for event in cast_events
                )
            else:
                controller_instant_sorcery_cast_count = sum(
                    bool({"instant", "sorcery"}.intersection(event.types))
                    for event in cast_events
                )
        opponent_poison_counter_counts = (
            tuple(
                max(0, int(getattr(self.state.players[other], "poison", 0)))
                for other in _effect_opponents(self.state, source)
            )
            if kind
            is FixedPublicStateConditionKind.OPPONENT_POISON_COUNTER_AT_LEAST
            else ()
        )
        player_hand_counts = (
            tuple(
                len(self.state.players[player].zones["hand"])
                for player in _effect_turn_order(self.state, source)
                if self.state.players[player].in_game
            )
            if kind
            is FixedPublicStateConditionKind.ANY_PLAYER_HAND_COUNT_AT_MOST
            else ()
        )
        controller_is_monarch = kind is (
            FixedPublicStateConditionKind.CONTROLLER_IS_MONARCH
        ) and getattr(self.state, "monarch", None) == source.controller
        from ..city_blessing_model import player_has_citys_blessing
        controller_has_citys_blessing=(kind is FixedPublicStateConditionKind.CONTROLLER_HAS_CITYS_BLESSING
            and player_has_citys_blessing(controller))
        attached = (
            self.state.cards.get(source.attached_to)
            if kind is FixedPublicStateConditionKind.ATTACHED_MATCHES_QUERY
            and getattr(source, "attached_to", None)
            else None
        )
        if attached is not None and not in_scope(attached, _effect_seats(self.state, source)):
            attached = None
        return FixedPublicStateConditionSnapshot(
            source_controller=source.controller,
            active_player=getattr(self.state, "active_player", None),
            controller_hand_count=len(controller.zones["hand"]),
            controller_graveyard_card_count=len(
                controller.zones["graveyard"]
            ),
            controller_life=int(controller.life),
            opponent_life_totals=tuple(
                int(self.state.players[other].life)
                for other in _effect_opponents(self.state, source)
            ),
            turn_sequence=turn_sequence,
            source_entered_battlefield_turn_sequence=max(
                0,
                int(
                    getattr(
                        source,
                        "entered_battlefield_turn_sequence",
                        0,
                    )
                ),
            ),
            source_counters=tuple(
                sorted(
                    (str(name), int(amount))
                    for name, amount in source.counters.items()
                )
            ),
            controller_draw_count=controller_draw_count,
            controller_spell_cast_count=controller_spell_cast_count,
            controller_noncreature_spell_cast_count=(
                controller_noncreature_spell_cast_count
            ),
            controller_instant_sorcery_cast_count=(
                controller_instant_sorcery_cast_count
            ),
            opponent_poison_counter_counts=opponent_poison_counter_counts,
            player_hand_counts=player_hand_counts,
            controller_is_monarch=controller_is_monarch,
            controller_has_citys_blessing=controller_has_citys_blessing,
            controller_speed=player_speed(controller) or 0,
            source_query_matches=(
                self._query_matches(source, condition)
                if condition.kind
                is FixedPublicStateConditionKind.SOURCE_MATCHES_QUERY
                else None
            ),
            attached_query_matches=(
                self._query_matches(attached, condition)
                if condition.kind
                is FixedPublicStateConditionKind.ATTACHED_MATCHES_QUERY
                else None
            ),
            condition_quantity=self._condition_quantity(source, condition),
        )


def fixed_public_state_condition_matches(
    state: ContinuousRuntimeState,
    source: Any,
    condition: FixedPublicStateConditionSpec,
    *,
    public_object_resolver: Callable[[Any], ObjectQueryResult] | None,
    quantity_resolver: Callable[[Any, CharacteristicQuantitySpec], int] | None,
    require_available: bool = False,
) -> bool:
    """Evaluate one shared public-state condition at its canonical boundary."""

    resolver = _FixedPublicStateSnapshotResolver(
        state=state,
        public_object_resolver=public_object_resolver,
        quantity_resolver=quantity_resolver,
    )
    snapshot = resolver.snapshot(source, condition)
    quantity_kinds={
        FixedPublicStateConditionKind.QUERY_COUNT_AT_LEAST,
        FixedPublicStateConditionKind.QUERY_COUNT_AT_MOST,
        FixedPublicStateConditionKind.PUBLIC_FACT_AT_LEAST,
        FixedPublicStateConditionKind.CONTROLLER_CREATURE_NUMERIC_EXISTS,
        FixedPublicStateConditionKind.HISTORY_COUNT_AT_LEAST,
        FixedPublicStateConditionKind.HISTORY_COUNT_AT_MOST,
        FixedPublicStateConditionKind.PUBLIC_POWER_AGGREGATE_AT_LEAST,
    }
    leaves=condition.leaf_conditions();snapshots=snapshot.term_snapshots if condition.terms else (snapshot,)
    if require_available and any(leaf.kind in quantity_kinds and child.condition_quantity is None for leaf,child in zip(leaves,snapshots)):
        raise FixedPublicStateConditionError("The public resolution condition is unavailable")
    if require_available and any((leaf.kind is FixedPublicStateConditionKind.SOURCE_MATCHES_QUERY and child.source_query_matches is None)
            or (leaf.kind is FixedPublicStateConditionKind.ATTACHED_MATCHES_QUERY and child.attached_query_matches is None)
            for leaf,child in zip(leaves,snapshots)):
        raise FixedPublicStateConditionError('The public object condition is unavailable')
    return condition.matches(snapshot)


def _applicable_static_programs(
    semantics: "SemanticRegistry",
    source: Any,
    semantic_keys: Sequence[str],
) -> tuple["SemanticProgram", ...]:
    if type(semantic_keys) in (tuple, list) and not semantic_keys:
        return ()
    if _native is None:
        raise RuntimeError("Build the native rules extension to select static programs")
    return _native.select_applicable_static_programs(
        semantics, source, semantic_keys, copiable_oracle_id,
        bool(getattr(semantics, "runtime_handler_compatibility_enabled", True)),
    )


_NATIVE_ANNOTATED_STATIC_FRAGMENTS = getattr(_native, "read_battlefield_static_fragments", None)
_STOCK_ANNOTATION_MAPPING = Mapping
_STOCK_STATIC_SELECTION = _applicable_static_programs
_STOCK_STATIC_SELECTION_CODE = _STOCK_STATIC_SELECTION.__code__


def _annotated_static_component_keys(source: Any) -> tuple[str, ...]:
    annotations = getattr(source, "annotations", {}) or {}
    if _NATIVE_ANNOTATED_STATIC_FRAGMENTS is not None and Mapping is _STOCK_ANNOTATION_MAPPING:
        fragments = _NATIVE_ANNOTATED_STATIC_FRAGMENTS(annotations)
        if fragments is not None:
            select = _source_static_component_keys
            if not fragments and select is _STOCK_SOURCE_STATIC_KEYS and select.__code__ is _STOCK_SOURCE_STATIC_KEYS_CODE:
                current_class_level(source)
                return ()
            return select(source, fragments)

    copy_overrides = annotations.get("copy_overrides")
    characteristics = (
        copy_overrides
        if isinstance(copy_overrides, Mapping)
        and "ability_fragments" in copy_overrides
        else annotations.get("object_characteristics")
        or annotations.get("token_characteristics")
        or {}
    )
    raw = (
        characteristics.get("ability_fragments", ())
        if isinstance(characteristics, Mapping)
        else ()
    )
    fragments = (*raw, *(annotations.get("granted_ability_fragments") or ()))
    return _source_static_component_keys(source, fragments)


def _source_static_component_keys(source: Any, fragments: Sequence[Any]) -> tuple[str, ...]:
    if type(fragments) in (tuple, list) and not fragments:
        current_class_level(source)
        return ()
    return static_component_keys(fragments, source_designations=permanent_numeric_designations(source))


_STOCK_SOURCE_STATIC_KEYS = _source_static_component_keys
_STOCK_SOURCE_STATIC_KEYS_CODE = _STOCK_SOURCE_STATIC_KEYS.__code__


def _base_battlefield_static_programs(
    semantics: "SemanticRegistry", source: Any, copied_source_fragments: Sequence[Any] | None,
) -> tuple["SemanticProgram", ...]:
    if copied_source_fragments is not None:
        return _applicable_static_programs(
            semantics, source, _source_static_component_keys(source, copied_source_fragments),
        )

    copy_overrides = (getattr(source, "annotations", {}) or {}).get("copy_overrides")
    copied_components = isinstance(copy_overrides, Mapping) and "ability_fragments" in copy_overrides
    printed = () if copied_components else semantics.runtime_handler_programs_for_oracle(
        copiable_oracle_id(source), active_zone="battlefield", event="characteristics.evaluate",
    )
    programs = None
    if type(printed) not in (tuple, list) or printed:
        programs = {
            program.key: program for program in printed
            if not program.provenance.get("granted_only") and room_program_face_is_active(source, program)
        }
    select = _applicable_static_programs
    annotated_keys = _annotated_static_component_keys(source)
    if (not programs and type(annotated_keys) is tuple and not annotated_keys
            and select is _STOCK_STATIC_SELECTION and select.__code__ is _STOCK_STATIC_SELECTION_CODE):
        return ()
    annotated = select(semantics, source, annotated_keys)
    if not programs and (not annotated or len(annotated) == 1 and type(annotated[0].key) is str):
        return annotated
    programs = programs or {}
    for program in annotated:
        programs[program.key] = program
    return tuple(programs[key] for key in sorted(programs))


def _cipher_encoded_object(state, source, descriptor):
    if descriptor.get('handler_id') != CIPHER_GRANT_HANDLER:
        return None
    current_cipher_encoding = _hot_import(
        "current_cipher_encoding",
        lambda: __import__("quorune.rules.cipher", fromlist=("current_cipher_encoding",)).current_cipher_encoding,
    )
    link = current_cipher_encoding(state, source)
    return link.creature if link is not None else None


def _continuous_programs_for_source(
    semantics: "SemanticRegistry",
    source: Any,
    static_component_resolver: Callable[[Any], Sequence[str]] | None,
    early_static_component_resolver: Callable[[Any, Layer], Sequence[str]] | None = None,
    maximum_layer: Layer | None = None,
    ability_source_participation: Callable[[Any,str],bool|None] | None = None,
    *, completed_layer_queries: bool = False,
    command_program_trust=None,
    copied_source_fragments=None,
) -> tuple["SemanticProgram", ...]:
    if source.zone == 'command':
        command_emblem_programs = _hot_import(
            "command_emblem_programs",
            lambda: __import__("quorune.emblem_programs", fromlist=("command_emblem_programs",)).command_emblem_programs,
        )
        return tuple(p for p in command_emblem_programs(semantics, source,
            program_is_trusted=command_program_trust) if p.event == 'characteristics.evaluate')
    if source.zone == 'exile':
        return tuple(p for p in semantics.runtime_handler_programs_for_oracle(source.oracle_id,
            active_zone='exile', event='characteristics.evaluate') if any(d.get('handler_id') == CIPHER_GRANT_HANDLER for d in p.handlers))
    if source.zone == 'graveyard':
        return tuple(p for p in semantics.runtime_handler_programs_for_oracle(source.oracle_id,
            active_zone='graveyard', event='characteristics.evaluate') if any(
            d.get('handler_id') in {'continuous.characteristics.graveyard-public-state.v1',
                GRAVEYARD_QUERY_GRANT_HANDLER_ID,GRAVEYARD_CONDITIONAL_GRANT_HANDLER_ID} for d in p.handlers))
    if static_component_resolver is not None:
        effective = _applicable_static_programs(semantics, source, static_component_resolver(source))
        programs = {program.key: program for program in effective} if effective else None
        base = _base_battlefield_static_programs(semantics, source, copied_source_fragments)
        if not base and not programs:
            return ()
        programs = programs or {}
        registry = default_continuous_effect_component_registry()
        for program in base:
            layer = min((registry.source_component_layer(descriptor) for descriptor in program.handlers),
                default=Layer.ABILITY)
            if layer >= Layer.ABILITY:
                if ability_source_participation is not None and (maximum_layer is None or maximum_layer>=Layer.ABILITY):
                    present=ability_source_participation(source,program.key)
                    if present is not None:
                        programs.pop(program.key,None)
                        if present:programs[program.key]=program
                continue
            if maximum_layer is not None and (
                maximum_layer < layer or (maximum_layer == layer and not completed_layer_queries)
            ):
                programs.pop(program.key, None)
                continue
            if early_static_component_resolver is None:
                raise SemanticNodeError('Early-layer static components require their source-layer query')
            programs.pop(program.key, None)
            if program.key in early_static_component_resolver(source, layer):
                programs[program.key] = program
        return tuple(programs[key] for key in sorted(programs))
    return _base_battlefield_static_programs(semantics, source, copied_source_fragments)


def _component_public_state_snapshot(
    source, descriptor, *, maximum_layer, public_state_resolver, setting_state_resolver,
):
    """Keep early-layer settings separate from characteristic query conditions."""
    handler_id = descriptor.get('handler_id')
    if maximum_layer is not None and maximum_layer < Layer.ABILITY:
        equipped_combat_strike_handler, _ = _hot_import(
            "attached_combat_strike",
            lambda: (
                (m := __import__("quorune.semantic_runtime.attached_combat_strike", fromlist=("EQUIPPED_COMBAT_STRIKE_HANDLER", "equipped_block_counterpart_facts"))),
                (m.EQUIPPED_COMBAT_STRIKE_HANDLER, m.equipped_block_counterpart_facts),
            )[1],
        )
        commander_protection_handler = _hot_import(
            "commander_protection_handler",
            lambda: __import__("quorune.semantic_runtime.attached_commander_protection", fromlist=("COMMANDER_COMPLEMENT_PROTECTION_HANDLER",)).COMMANDER_COMPLEMENT_PROTECTION_HANDLER,
        )
        chosen_land_mana_handler = _hot_import(
            "chosen_land_mana_handler",
            lambda: __import__("quorune.semantic_runtime.chosen_name_land_mana", fromlist=("HANDLER",)).HANDLER,
        )
        if handler_id in {
            equipped_combat_strike_handler, commander_protection_handler, chosen_land_mana_handler,
        }:
            return True, None
    if maximum_layer is not None and maximum_layer < Layer.POWER_TOUGHNESS:
        quantified_anthem_handler = _hot_import(
            "quantified_anthem_handler",
            lambda: __import__("quorune.semantic_runtime.quantified_anthems", fromlist=("QUANTIFIED_ANTHEM_HANDLER",)).QUANTIFIED_ANTHEM_HANDLER,
        )
        shared_name_anthem_handler, shared_type_anthem_handler = _hot_import(
            "shared_type_anthem_handlers",
            lambda: (
                (m := __import__("quorune.semantic_runtime.shared_type_anthems", fromlist=("SHARED_NAME_ANTHEM_HANDLER", "SHARED_TYPE_ANTHEM_HANDLER"))),
                (m.SHARED_NAME_ANTHEM_HANDLER, m.SHARED_TYPE_ANTHEM_HANDLER),
            )[1],
        )
        if handler_id in {quantified_anthem_handler, shared_type_anthem_handler, shared_name_anthem_handler}:
            return True, None
    if handler_id == 'continuous.characteristics.conditional-creature-type-removal.v1':
        conditional_type_removal_cls = _hot_import(
            "conditional_type_removal_cls",
            lambda: __import__("quorune.semantic_runtime.fixed_characteristic_settings", fromlist=("ConditionalCreatureTypeRemovalHandler",)).ConditionalCreatureTypeRemovalHandler,
        )
        conditional_type_removal_cls().validate(descriptor)
        # Devotion reads through layer 3 (CR 700.5a); this component emits
        # only layer 4, so its live condition cannot participate in that read.
        if maximum_layer is not None and maximum_layer < Layer.TYPE:
            return True, None
        return False, setting_state_resolver.snapshot(source,
            FixedPublicStateConditionSpec.from_dict(descriptor['source_condition']))
    is_setting = handler_id in ('continuous.characteristics.fixed-public-setting.v2',
        'continuous.ability.public-state-color-grant.v1')
    if is_setting:
        raw_condition = descriptor.get('source_condition')
        return (False, None if raw_condition is None else setting_state_resolver.snapshot(
            source, FixedPublicStateConditionSpec.from_dict(raw_condition)))
    aura_count_handler, controlled_aura_handler = _hot_import(
        "fixed_characteristic_setting_handlers",
        lambda: (
            (m := __import__("quorune.semantic_runtime.fixed_characteristic_settings", fromlist=("AURA_COUNT_SETTING_HANDLER_ID", "CONTROLLED_AURA_RECIPIENT_SETTING_HANDLER_ID"))),
            (m.AURA_COUNT_SETTING_HANDLER_ID, m.CONTROLLED_AURA_RECIPIENT_SETTING_HANDLER_ID),
        )[1],
    )

    if (handler_id == controlled_aura_handler
            and maximum_layer is not None and maximum_layer < Layer.ABILITY):
        return True, None
    is_conditional = handler_id in (
        aura_count_handler,
        FIXED_PUBLIC_STATE_CHARACTERISTICS_HANDLER_ID,
        FIXED_PUBLIC_STATE_GRANTED_ABILITY_HANDLER_ID,
        CONDITIONAL_DEFENDER_PERMISSION_HANDLER, CONDITIONAL_AS_UNBLOCKED_HANDLER,
        'continuous.block-capacity.public-state.v1', 'continuous.declaration.public-state.v1',
        'continuous.characteristics.graveyard-public-state.v1',
        'continuous.ability.graveyard-public-state-grant.v2',
        'continuous.characteristics.public-state-keywords.v1',
        'continuous.characteristics.conditional-chosen-designation.v1',
        'continuous.ability.conditional-flash.v1',
    )
    if is_conditional and maximum_layer is not None and maximum_layer < Layer.ABILITY:
        # These components emit only layers 6/7; their query conditions must
        # not recurse through the layer-5 characteristic boundary.
        return True, None
    if handler_id == FIXED_PUBLIC_STATE_CHARACTERISTICS_HANDLER_ID and 'condition_subject' in descriptor:
        fixed_pub_chars_cls = _hot_import(
            "fixed_pub_chars_cls",
            lambda: __import__("quorune.semantic_runtime.conditional_continuous", fromlist=("FixedPublicStateCharacteristicsHandler",)).FixedPublicStateCharacteristicsHandler,
        )
        node = fixed_pub_chars_cls().validate(descriptor)
        cards = public_state_resolver.state.cards
        attachment = attached_object_identity(cards, source, players=public_state_resolver.state.players)
        if attachment is None:
            return True, None
        return False, public_state_resolver.snapshot(cards[attachment.object_id], node.source_condition)
    return False, (public_state_resolver.snapshot(source,
        FixedPublicStateConditionSpec.from_dict(descriptor['source_condition'])) if is_conditional else None)


def _descriptor_characteristic_quantity(source,descriptor,*,quantity_resolver,maximum_layer):
    """Project supported continuous quantities once through the layer-safe owner."""
    handler_id = descriptor.get("handler_id")
    land_count_handler, land_count_cls = _hot_import(
        "granted_land_animation",
        lambda: (
            (m := __import__("quorune.rules.granted_land_animation", fromlist=("HANDLER", "GrantedLandCountBaseHandler"))),
            (m.HANDLER, m.GrantedLandCountBaseHandler),
        )[1],
    )
    if handler_id == land_count_handler:
        if maximum_layer is not None and maximum_layer < Layer.POWER_TOUGHNESS:
            return None
        if quantity_resolver is None:
            raise SemanticNodeError("A live land count requires the type-layer quantity owner")
        quantity = land_count_cls().validate(descriptor)
        return quantity_resolver(source, quantity, _maximum_layer=Layer.TYPE)
    modifier=descriptor.get('modifier')
    raw=modifier.get('quantity') if isinstance(modifier,Mapping) else None
    if isinstance(raw, Mapping) and quantity_resolver is not None and (maximum_layer is None or maximum_layer >= Layer.POWER_TOUGHNESS):
        quantified_anthem_handler = _hot_import(
            "quantified_anthem_handler",
            lambda: __import__("quorune.semantic_runtime.quantified_anthems", fromlist=("QUANTIFIED_ANTHEM_HANDLER",)).QUANTIFIED_ANTHEM_HANDLER,
        )
        if handler_id in {ATTACHED_FIXED_CHARACTERISTICS_HANDLER_ID, quantified_anthem_handler, _QUALIFIED_ATTACHMENT_HANDLER}:
            return quantity_resolver(source, CharacteristicQuantitySpec.from_dict(raw))
    return None


def _effect_seats(state, source) -> tuple[str, ...] | None:
    snapshot = influence_snapshot(state)
    if snapshot is None:
        return None
    return snapshot.scope(source.controller, EffectOrigin.from_types(getattr(source, "types", ())))


def _effect_turn_order(state, source):
    reached = _effect_seats(state, source)
    if reached is None:
        return state.turn_order
    return tuple(seat for seat in state.turn_order if seat in reached)


def _effect_opponents(state, source) -> tuple[str, ...]:
    ledger = TeamLedger.read(state)
    return tuple(seat for seat in _effect_turn_order(state, source)
                 if state.players[seat].in_game and ledger.are_opponents(source.controller, seat))


def _scope_shared_anthem(source, descriptor, effects, *, state):
    _, shared_type_anthem_handler = _hot_import(
        "shared_type_anthem_handlers",
        lambda: (
            (m := __import__("quorune.semantic_runtime.shared_type_anthems", fromlist=("SHARED_NAME_ANTHEM_HANDLER", "SHARED_TYPE_ANTHEM_HANDLER"))),
            (m.SHARED_NAME_ANTHEM_HANDLER, m.SHARED_TYPE_ANTHEM_HANDLER),
        )[1],
    )
    if descriptor.get("handler_id") != shared_type_anthem_handler:
        return effects
    reached = _effect_seats(state, source)
    if reached is None:
        return effects
    # Restrict recipients separately from the kin list. Keep controller
    # evaluation in the existing layer predicate, after control changes.
    excluded = set(state.turn_order).difference(reached)
    if not excluded:
        return effects
    return tuple(replace(effect, applies=replace(
        effect.applies,
        excluded_controllers=tuple(sorted(excluded.union(effect.applies.excluded_controllers))),
    )) for effect in effects)


def _descriptor_public_type_objects(source,descriptor,*,state,resolver):
    handler_id = descriptor.get("handler_id")
    equipped_pw_handler, current_equipped_creature = _hot_import(
        "equipped_planeswalker",
        lambda: (
            (m := __import__("quorune.rules.equipped_planeswalker", fromlist=("EQUIPPED_PLANESWALKER_HANDLER", "current_equipped_creature"))),
            (m.EQUIPPED_PLANESWALKER_HANDLER, m.current_equipped_creature),
        )[1],
    )
    if handler_id == equipped_pw_handler:
        recipient = current_equipped_creature(state, source, resolver._public_object)
        return () if recipient is None else (recipient,)
    equipped_combat_strike_handler, equipped_block_counterpart_facts = _hot_import(
        "attached_combat_strike",
        lambda: (
            (m := __import__("quorune.semantic_runtime.attached_combat_strike", fromlist=("EQUIPPED_COMBAT_STRIKE_HANDLER", "equipped_block_counterpart_facts"))),
            (m.EQUIPPED_COMBAT_STRIKE_HANDLER, m.equipped_block_counterpart_facts),
        )[1],
    )
    if handler_id == equipped_combat_strike_handler:
        return equipped_block_counterpart_facts(state, source, resolver._public_object)
    _, controlled_aura_handler = _hot_import(
        "fixed_characteristic_setting_handlers",
        lambda: (
            (m := __import__("quorune.semantic_runtime.fixed_characteristic_settings", fromlist=("AURA_COUNT_SETTING_HANDLER_ID", "CONTROLLED_AURA_RECIPIENT_SETTING_HANDLER_ID"))),
            (m.AURA_COUNT_SETTING_HANDLER_ID, m.CONTROLLED_AURA_RECIPIENT_SETTING_HANDLER_ID),
        )[1],
    )
    if handler_id == controlled_aura_handler:
        if resolver.public_object_resolver is None:
            raise SemanticNodeError("Controlled Aura settings need cycle-safe public attachment facts")
        participants = set()
        for card in state.cards.values():
            identity = attached_object_identity(state.cards, card, players=state.players)
            if identity is not None:
                participants.update((card.object_id, identity.object_id))
        return tuple(resolver._public_object(state.cards[object_id]) for object_id in sorted(participants))
    chosen_land_mana_handler = _hot_import(
        "chosen_land_mana_handler",
        lambda: __import__("quorune.semantic_runtime.chosen_name_land_mana", fromlist=("HANDLER",)).HANDLER,
    )
    if handler_id == chosen_land_mana_handler:
        if _LAND_NAME_DESIGNATION_FIELD not in source.annotations:
            return ()
    shared_name_anthem_handler, shared_type_anthem_handler = _hot_import(
        "shared_type_anthem_handlers",
        lambda: (
            (m := __import__("quorune.semantic_runtime.shared_type_anthems", fromlist=("SHARED_NAME_ANTHEM_HANDLER", "SHARED_TYPE_ANTHEM_HANDLER"))),
            (m.SHARED_NAME_ANTHEM_HANDLER, m.SHARED_TYPE_ANTHEM_HANDLER),
        )[1],
    )
    if handler_id not in {shared_type_anthem_handler, shared_name_anthem_handler, chosen_land_mana_handler}:
        return None
    if descriptor.get('relation')=='source_attached_to_object' and not getattr(source,'attached_to',None):
        return None
    if resolver.public_object_resolver is None:
        raise SemanticNodeError('Shared-type effects require a cycle-safe public object resolver')
    reached = _effect_seats(state, source)
    objects = (card for card in state.cards.values()
               if card.zone == "battlefield" and not card.phased_out and in_scope(card, reached))
    return tuple(resolver._public_object(card) for card in sorted(objects,key=lambda card:card.object_id))


def _continuous_program_instances(semantics,source,programs,granted_resolver,copied_resolver=None,copied_instances=None):
    if (granted_resolver is None and copied_resolver is None and copied_instances is None) or source.zone == 'command':
        return tuple((program, None, None) for program in programs)
    result = [(program, None, None) for program in programs
        if not (program.provenance.get('granted_only') and program.ability_id.startswith('static:granted:')
            and program.event == 'characteristics.evaluate')]
    copied=copied_instances if copied_instances is not None else copied_resolver(source) if copied_resolver is not None else ()
    if type(copied) is not tuple or copied:
        by_key = {program.key: program for program in programs}
        copied_keys = {key for key, _timestamp in copied}
        result = [entry for entry in result if entry[0].key not in copied_keys]
        result.extend((by_key[key], timestamp, f'copy:{ordinal}') for ordinal, (key, timestamp) in enumerate(copied)
            if key in by_key)
    for ordinal, (key, timestamp) in enumerate(granted_resolver(source) if granted_resolver is not None else ()):
        program = semantics.get(key)
        if (program is None or program.provenance.get('granted_only') is not True
                or program.active_zone != 'battlefield' or program.event != 'characteristics.evaluate'
                or not program.ability_id.startswith('static:granted:') or program.effects
                or not granted_characteristic_handlers_are_closed(program.handlers)):
            raise SemanticNodeError('Current granted characteristic references an unknown or different static child')
        result.append((program, timestamp, ordinal))
    return tuple(result)


def _characteristic_occurrence_order(value):
    timestamp,occurrence,key=value
    return timestamp,(0,occurrence) if type(occurrence) is int else (1,occurrence),key


def _granted_characteristic_timestamp_order(effects, grant_order):
    if not grant_order:
        return tuple(effects)
    groups = {}
    for effect in effects:
        groups.setdefault((effect.source_id, effect.layer, effect.sublayer, effect.timestamp), []).append(effect)
    replacements = {}
    for group in groups.values():
        if not any(effect.effect_id in grant_order for effect in group):
            continue
        ordered = sorted(group, key=lambda effect: (effect.effect_id in grant_order,
            _characteristic_occurrence_order(grant_order.get(effect.effect_id,(0,0,''))),effect.effect_id))
        for previous, effect in zip(ordered, ordered[1:]):
            if effect.effect_id in grant_order:
                replacements[effect.effect_id] = replace(effect,
                    depends_on=tuple(sorted({*effect.depends_on, previous.effect_id})))
    return tuple(replacements.get(effect.effect_id, effect) for effect in effects)


def _current_block_counterpart_identities(state, source, descriptor):
    if (descriptor.get("handler_id") != LIVE_COMBAT_COUNTERPART_LIFELINK_HANDLER
            or source.zone != "battlefield" or source.phased_out):
        return ()
    combat = state.combat
    live_attackers = combat.attackers if combat.detached_blocker_ids is not None else None
    cards = state.cards
    return tuple(ContinuousObjectIdentity(card.object_id, card.logical_object_id)
                 for object_id in current_block_counterpart_ids(
                     combat.blockers, source.object_id, live_attackers=live_attackers,
                 )
                 if (card := cards.get(object_id)) is not None
                 and card.zone == "battlefield" and not card.phased_out)


def _counter_placement_recipient_identities(state, source, descriptor):
    """Use historical identity while leaving current control and type to layers."""
    counter_placement_handler = _hot_import(
        "counter_placement_handler",
        lambda: __import__("quorune.semantic_runtime.counter_placement_keyword_grants", fromlist=("COUNTER_PLACEMENT_KEYWORD_GRANT_HANDLER",)).COUNTER_PLACEMENT_KEYWORD_GRANT_HANDLER,
    )
    if descriptor.get("handler_id") != counter_placement_handler:
        return ()
    events = matching_public_history_events(state, source.controller, current_plus_one_counter_placement_query())
    if not events:
        return ()
    incarnations = {event.object_incarnation for event in events}
    return tuple(
        ContinuousObjectIdentity(card.object_id, card.logical_object_id)
        for card in state.cards.values()
        if card.zone == "battlefield" and card.logical_object_id in incarnations
    )


def _linked_protection_player(semantics, program_is_trusted, source, descriptor):
    if descriptor.get("handler_id") == LINKED_PLAYER_PROTECTION_HANDLER_ID:
        return bound_linked_entry_player(semantics, program_is_trusted, source)
    return None


def _continuous_component_source_context(
    state: ContinuousRuntimeState, source: Any, program: "SemanticProgram",
    descriptor: Mapping[str, Any], *, descriptor_index: int,
    grant_timestamp: int | None, occurrence: int | str | None,
    public_state: Any, resolved_quantity: Any,
    public_state_resolver: _FixedPublicStateSnapshotResolver,
    linked_player: str | None,
    source_commander_colors: tuple[str, ...] | None,
    source_without_commander: bool,
) -> ContinuousEffectSourceContext:
    """Prepare the typed current-source facts used by one registered component."""
    handler_id = descriptor.get("handler_id")
    linked_card_type = (
        bound_card_type(source, program.key) if handler_id == _LINKED_CARD_TYPE_PROTECTION_HANDLER else None
    )
    linked_color = None
    if handler_id == LINKED_COLOR_PROTECTION_HANDLER_ID:
        current_linked_entry_color = _hot_import(
            "current_linked_entry_color",
            lambda: __import__("quorune.rules.chosen_color_target_shapes", fromlist=("current_linked_entry_color",)).current_linked_entry_color,
        )
        linked_color = current_linked_entry_color(source, program_key=program.key)
    (
        linked_exile_char_mod,
        chosen_name_land_mana_mod,
        experience_characteristics_mod,
        quantified_anthems_mod,
    ) = _source_context_mods()
    linked_characteristic_cards = ()
    if handler_id == linked_exile_char_mod.HANDLER_ID:
        characteristic_link_binding, face_up_characteristic_links = _hot_import(
            "linked_exile_characteristics",
            lambda: (
                (m := __import__("quorune.rules.linked_exile_characteristics", fromlist=("characteristic_link_binding", "face_up_characteristic_links"))),
                (m.characteristic_link_binding, m.face_up_characteristic_links),
            )[1],
        )
        linked_characteristic_cards = face_up_characteristic_links(state, source, characteristic_link_binding(descriptor))

    linked_ability_pair = None
    if handler_id in {LINKED_EXILE_ACTIVATION_HANDLER, LINKED_SELF_ACTIVATION_HANDLER}:
        source_pair = _hot_import(
            "linked_exile_source_pair",
            lambda: __import__("quorune.rules.linked_exile_activations", fromlist=("source_pair",)).source_pair,
        )
        binding = (_linked_exile_self_descriptor_binding(descriptor)
                   if handler_id == LINKED_SELF_ACTIVATION_HANDLER else _linked_exile_descriptor_binding(descriptor))
        linked_ability_pair = source_pair(source, binding)
    paired_object = None
    if handler_id == SOULBOND_GRANT_HANDLER:
        paired_object_identity = _hot_import(
            "paired_object_identity",
            lambda: __import__("quorune.soulbond_state", fromlist=("paired_object_identity",)).paired_object_identity,
        )
        paired_object = paired_object_identity(state, source)

    attached_object = (
        attached_object_identity(state.cards, source, players=state.players) if getattr(source, "attached_to", None) else None
    )
    protection_cutoff = None
    if handler_id == CONTROLLED_ATTACHMENT_PROTECTION_HANDLER and attached_object is not None:
        protection_cutoff = simultaneous_attached_protection_cutoff(source, attached_object.logical_object_id)
    modifier = descriptor.get("modifier")
    uses_signed_base_quantity = (
        handler_id == ATTACHED_FIXED_CHARACTERISTICS_HANDLER_ID
        and (type(modifier) is dict or isinstance(modifier, Mapping))
        and modifier.get("base_stats_from_quantity") is True
    )
    land_names = (current_linked_land_names(source, program)
                  if handler_id == chosen_name_land_mana_mod.HANDLER else ())
    annotations = getattr(source, "annotations", None)
    if annotations:
        source_designations = {
            key: value for key, value in annotations.items()
            if key in {"chosen_color", "chosen_creature_type", "chosen_basic_land_type"}
        }
    else:
        source_designations = {}
    if land_names:
        source_designations["resolved_land_names"] = land_names
    resolved_quantity = experience_characteristics_mod.experience_static_quantity(
        state, source, descriptor, resolved_quantity,
    )
    return ContinuousEffectSourceContext(
        cipher_encoded_object=_cipher_encoded_object(state, source, descriptor),
        enchanted_player=current_attached_player_seat(source,state.players, cards=state.cards),
        source_object_id=source.object_id,
        source_ref=source.ref,
        source_controller=source.controller,
        source_timestamp=max(
            0, int(source.zone_timestamp), grant_timestamp if grant_timestamp is not None else 0
        ),
        component_id=(
            f"{program.key}:{descriptor_index}" + (f':grant:{occurrence}' if occurrence is not None else '')
        ),
        source_logical_object_id=source.logical_object_id,
        source_counters=FrozenMap(
            getattr(source, "counters", {}) or {}
        ),
        source_designations=FrozenMap(source_designations),
        public_state=public_state,
        resolved_quantity=None if uses_signed_base_quantity else resolved_quantity,
        resolved_base_stat_quantity=resolved_quantity if uses_signed_base_quantity else None,
        recipient_attack_counts=quantified_anthems_mod.recipient_attack_history_facts(state, descriptor),
        paired_object=paired_object,
        linked_player=linked_player,
        linked_color=linked_color,
        linked_card_type=linked_card_type,
        linked_characteristic_cards=linked_characteristic_cards,
        linked_ability_pair=linked_ability_pair,
        source_commander_colors=source_commander_colors,
        source_without_commander=source_without_commander,
        current_block_counterparts=_current_block_counterpart_identities(state, source, descriptor),
        counter_placement_recipients=_counter_placement_recipient_identities(state, source, descriptor),
        public_type_objects=_descriptor_public_type_objects(source,descriptor,state=state,
                                                           resolver=public_state_resolver),
        attached_object=attached_object,
        attachment_protection_cutoff=protection_cutoff,
    )


def collect_card_program_continuous_effects(
    state: ContinuousRuntimeState,
    semantics: "SemanticRegistry",
    program_is_trusted: Callable[["SemanticProgram"], bool],
    *,
    metrics: ContinuousEffectCollectionMetrics | None = None,
    maximum_layer: Layer | None = None,
    public_object_resolver: Callable[[Any], ObjectQueryResult] | None = None,
    commander_identity_resolver: Callable[[str], frozenset[str] | None] | None = None,
    quantity_resolver: Callable[[Any, CharacteristicQuantitySpec], int]
    | None = None,
    setting_quantity_resolver: Callable[[Any, CharacteristicQuantitySpec], int] | None = None,
    static_component_resolver: Callable[[Any], Sequence[str]] | None = None,
    early_static_component_resolver: Callable[[Any, Layer], Sequence[str]] | None = None,
    static_component_presence_only: bool = False,
    granted_characteristic_resolver: Callable[[Any], Sequence[tuple[str, int]]] | None = None,
    copied_characteristic_resolver: Callable[[Any], Sequence[tuple[str,int]]] | None = None,
    copied_static_source_resolver: Callable[[Any], Sequence[Any] | None] | None = None,
    ability_source_participation: Callable[[Any,str],bool|None] | None = None,
    generated_effect_sources: dict[str,tuple[str,str]] | None = None,
    handler_ids: frozenset[str] | None = None,
) -> tuple[ContinuousEffect, ...]:
    completed_layer_queries = characteristic_query_boundary_version(
        getattr(state, 'characteristic_query_boundary_version', None)
    ) is not None
    commander_protection_handler = _hot_import(
        "commander_protection_handler",
        lambda: __import__("quorune.semantic_runtime.attached_commander_protection", fromlist=("COMMANDER_COMPLEMENT_PROTECTION_HANDLER",)).COMMANDER_COMPLEMENT_PROTECTION_HANDLER,
    )

    registry = default_continuous_effect_component_registry()
    registered_handler_ids = registry.handler_ids
    if handler_ids is not None:
        registered_handler_ids = registered_handler_ids & handler_ids
    if metrics is not None:
        metrics.collection_calls += 1
    effects: list[ContinuousEffect] = []
    grant_order = {}
    public_state_resolver = _FixedPublicStateSnapshotResolver(
        state=state,
        public_object_resolver=public_object_resolver,
        quantity_resolver=quantity_resolver,
    )
    setting_state_resolver = _FixedPublicStateSnapshotResolver(
        state=state, public_object_resolver=None,
        quantity_resolver=setting_quantity_resolver or quantity_resolver,
    )

    for seat in state.turn_order:
        player = state.players[seat]
        for object_id in [*player.zones['battlefield'], *player.zones['graveyard'], *player.zones['exile'],
                          *(oid for oid in player.zones['command'] if state.cards[oid].object_kind == 'emblem')]:
            source = state.cards[object_id]
            if metrics is not None and source.zone == 'battlefield':
                metrics.battlefield_objects_inspected += 1
            if (
                (source.owner if source.zone in {'graveyard', 'exile'} else source.controller) != seat
                or source.phased_out
                or getattr(source, "face_down", False) and granted_characteristic_resolver is None
            ):
                continue
            if source.zone == 'graveyard':
                source = OwnerRelativeConditionSource(source)
            copied_fragments=copied_static_source_resolver(source) if copied_static_source_resolver is not None else None
            programs = () if getattr(source, 'face_down', False) else _continuous_programs_for_source(
                semantics, source, static_component_resolver, early_static_component_resolver, maximum_layer,
                ability_source_participation,
                completed_layer_queries=completed_layer_queries,
                command_program_trust=program_is_trusted,
                copied_source_fragments=copied_fragments,
            )
            if metrics is not None:
                metrics.card_program_lookups += 1
            copied_instances = None
            if copied_fragments is not None:
                canonical = canonical_ability_fragments(copied_fragments)
                copied_instances = copied_static_component_instances_from_canonical(
                    canonical, static_component_keys_from_canonical(canonical),
                )
            for program, grant_timestamp, occurrence in _continuous_program_instances(
                    semantics,source,programs,granted_characteristic_resolver,copied_characteristic_resolver,copied_instances):
                if not program_is_trusted(program):
                    continue
                for descriptor_index, descriptor in enumerate(
                    program.handlers
                ):
                    if metrics is not None:
                        metrics.descriptors_inspected += 1
                    if str(
                        descriptor.get("handler_id") or ""
                    ) not in registered_handler_ids:
                        continue
                    if source.zone != "battlefield" and descriptor.get("handler_id") == LEVELER_BANDS_HANDLER_ID:
                        continue
                    if static_component_presence_only and not registry.may_affect_static_components(descriptor):
                        continue
                    skip, public_state = _component_public_state_snapshot(source, descriptor,
                        maximum_layer=maximum_layer, public_state_resolver=public_state_resolver,
                        setting_state_resolver=setting_state_resolver)
                    if skip:
                        continue
                    resolved_quantity = _descriptor_characteristic_quantity(source,descriptor,
                        quantity_resolver=quantity_resolver,maximum_layer=maximum_layer)
                    commander_colors = None
                    without_commander = False
                    if (descriptor.get('handler_id') == commander_protection_handler
                            and getattr(source, 'attached_to', None)):
                        if commander_identity_resolver is None:
                            raise SemanticNodeError("Missing commander identity resolver")
                        identity = commander_identity_resolver(source.controller)
                        if identity is None:
                            without_commander = True
                        elif type(identity) is frozenset and all(type(color) is str and color in {"W", "U", "B", "R", "G"} for color in identity):
                            commander_colors = tuple(sorted(identity))
                        else:
                            raise SemanticNodeError("Malformed registered commander identity")
                    context = _continuous_component_source_context(state,source,program,descriptor,
                        descriptor_index=descriptor_index,grant_timestamp=grant_timestamp,occurrence=occurrence,
                        public_state=public_state,resolved_quantity=resolved_quantity,
                        public_state_resolver=public_state_resolver,
                        linked_player=_linked_protection_player(semantics, program_is_trusted, source, descriptor),
                        source_commander_colors=commander_colors, source_without_commander=without_commander)
                    lowered = _scope_shared_anthem(
                        source, descriptor, registry.lower(descriptor, context), state=state,
                    )
                    if maximum_layer is not None:
                        lowered = tuple(
                            effect
                            for effect in lowered
                            if effect.layer <= maximum_layer
                        )
                    effects.extend(lowered)
                    if generated_effect_sources is not None:
                        generated_effect_sources.update({effect.effect_id:(source.object_id,program.key) for effect in lowered})
                    if grant_timestamp is not None:
                        grant_order.update({effect.effect_id:(grant_timestamp, occurrence, program.key) for effect in lowered})
                    if metrics is not None:
                        metrics.effects_produced += len(lowered)
    return tuple(
        sorted(
            _granted_characteristic_timestamp_order(effects, grant_order),
            key=lambda effect: (
                int(effect.layer),
                effect.sublayer,
                effect.timestamp,
                effect.effect_id,
            ),
        )
    )
