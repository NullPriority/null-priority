from __future__ import annotations
from .event_counter_reference import event_counter_recipient_context
from .rules.block_trigger_multiplicity import block_trigger_already_collected
from .rules.opposing_end_step_advantage import counted_public_trigger_coverage
from .entry_copy import copiable_oracle_id
from .characteristic_read_frames import (
    characteristic_read_frame, characteristic_read_method, read_characteristic_field, release_characteristic_reads,
)
from .evoke import is_evoked_annotation
from .state_trigger_model import STATE_TRIGGER_EVENT
from .triggered_mana_model import SOURCE_MANA_TAP_EVENT, source_mana_tap_observer_mismatch
from .keyword_abilities import normalized_characteristic_keywords

import copy
from collections.abc import Mapping, Sequence
from .trigger_conditions import (
    condition_mentions_field as _condition_mentions_field,
    match_trigger_source,
    public_action_trigger_context,
)
from typing import Any, Protocol, TYPE_CHECKING

from .ability_fragments import (
    CURRENT_ABILITY_FRAGMENT_COVERAGE,
    SpellCastKeywordTriggerKind,
    SpellCastKeywordTriggerSpec,
    canonical_ability_fragments,
    granted_triggered_specs_for_event,
    GrantedTriggeredAbilitySpec,
    GRANTED_ATTACK_ATTACHMENT_PROVIDER_VERSION,
    GRANTED_TRIGGER_PROVIDER_VERSION,
)
from .semantic_runtime.current_ability_components import (
    program_has_current_ability_fragments,
)
from .creature_power_damage import (
    capture_creature_power_damage_source_lki,
    CREATURE_POWER_DAMAGE_LKI_CONTEXT,
    occurrence_power_trigger_context,
)
from .errors import GameRuleError
from .granted_activation_model import GRANTING_ATTACHMENT_PAYMENT_FIELD
from .increment_model import CONDITION_FIELD as INCREMENT_CONDITION_FIELD
from .continuous_conditions import (
    FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD,
    FIXED_PUBLIC_STATE_INTERVENING_COVERAGE,
    FixedPublicStateConditionSpec,
)
from .rules.event_subscriptions import (
    DRAW_EXCEPT_FIRST_OWN_STEP_EVENT, LAND_PLAY_EVENT, LEGACY_GREATEST_ARTIFACT_MANA_VALUE_FIELD,
    PLAYED_LAND_REFERENCE_FIELD, FixedEventSubscriptionSet,
    combat_draw_count_intervening_recheck, intervening_recheck_condition,
    public_state_intervening_actual, prowess_fragment_count,
    source_event_intervening_recheck, cast_source_requires_full_discovery,
)
from .evolve import EVOLVE_EVENT_CONDITION_FIELD
from .rules.evolve_entrant import GREATER_POWER_ENTRY_FIELD, evolve_entrant_trigger_context, evolve_event_condition_holds
from .soulbond_model import SOULBOND_PARTNER_LOGICAL_ID
from .rules.target_announcements import TARGET_ANNOUNCEMENT_EVENT
from .rules.trigger_source_information import trigger_attachment_context
from .rules.trigger_condition_values import (
    _extended_action_condition_actual,
    _keyword_intervening_condition_actual,
    _source_attachment_condition_actual,
    source_controller_characteristic_count,
)
from .echo import (
    ECHO_CONTROL_CONDITION_FIELD,
    EchoError,
    echo_control_condition_holds,
)
from .death_return import (
    DEATH_RETURN_EVENT_CONDITION_FIELD,
    DeathReturnError,
    death_return_condition_holds,
    death_return_counter_snapshot,
)
from .model import CardInstance, StackItem
from .activation_usage import commit_trigger_usage
from .renown import RENOWN_EVENT_CONDITION_FIELD
from .modular import (
    MODULAR_COUNTER_COUNT_FIELD,
    MODULAR_COUNTER_SNAPSHOT_FIELD,
    ModularError,
    modular_counter_count,
    modular_counter_snapshot,
)
from .semantics import SemanticProgram
from .spell_history_transform import (
    SPELL_HISTORY_TRANSFORM_CONDITION_FIELD,
    SPELL_HISTORY_TRANSFORM_COVERAGE,
    SpellHistoryTransformError,
    upkeep_transform_condition,
)
from .semantic_runtime.ability_fragments import fragments_from_descriptors
from .trigger_processing import (
    _shared_blitz_trigger_item, _shared_evoke_trigger_item, enqueue_trigger_batch, trigger_occurrence_observations,
)
from .trigger_participation import (
    StaticTriggerParticipation,
    TriggerMultiplierPredicate,
    TriggerMultiplierSpec,
)


from .discard_effect_origin import OPPONENT_SOURCE_DISCARD_EVENT, event_source_zone
from .zone_trigger_events import VISIBLE_OBJECT_PUT_INTO_HAND_OR_LIBRARY_EVENT

if TYPE_CHECKING:
    from .rules.trigger_limits import TriggerUsagePlan

_DEPARTURE_EVENTS = frozenset(
    {
        OPPONENT_SOURCE_DISCARD_EVENT,
        "artifact.graveyard",
        "creature.dies",
        "permanent.graveyard",
        "permanent.leave",
        "spell.countered",
        VISIBLE_OBJECT_PUT_INTO_HAND_OR_LIBRARY_EVENT,
    }
)
_ENTER_EVENTS = frozenset(
    {
        "permanent.enter",
        "artifact.enter",
        "creature.enter",
        "land.enter",
        "enchantment.enter",
    }
)

class TriggerDiscoveryHost(Protocol):
    state: Any
    active_seats: Sequence[str]
    seats: Sequence[str]
    semantics: Any

    def _semantic_event_sources(
        self, *, zones: set[str] | None = None
    ) -> list[CardInstance]: ...

    def _effective_card_data(
        self, card: str | CardInstance
    ) -> Mapping[str, Any]: ...

    def _copyable_characteristics(self, card: CardInstance) -> Mapping[str, Any]: ...

    def _type_parts(
        self, type_line: str
    ) -> tuple[set[str], set[str], set[str]]: ...

    def _resolve_object(
        self, actor: str, ref: str, *, zones: set[str]
    ) -> CardInstance: ...

    def _numeric_stat(self, object_id: str, stat: str) -> int: ...

    def _fixed_public_state_condition_holds(
        self,
        source: CardInstance,
        condition: FixedPublicStateConditionSpec,
    ) -> bool: ...

    def card_record(self, card: CardInstance) -> Any: ...

    def semantic_program_is_current_trusted(
        self, program: SemanticProgram
    ) -> bool: ...

    def _pause_for_unsupported_semantic(
        self,
        *,
        program: SemanticProgram,
        event: str,
        source: CardInstance,
    ) -> None: ...

    def _next_ref(self, prefix: str) -> str: ...

    def _stable_runtime_id(self, kind: str, ref: str) -> str: ...


def semantic_event_value(
    host: TriggerDiscoveryHost,
    value: Any,
    *,
    source: CardInstance,
    context: Mapping[str, Any],
) -> Any:
    if value=='$source.logical_object_id':
        identity=(context.get('source_logical_object_id') if 'intervening_condition_controller' in context
            else getattr(source,'logical_object_id',None))
        if type(identity)is not str or not identity:
            raise GameRuleError('Event source requires its nonempty logical object identity')
        return identity
    if value == SOULBOND_PARTNER_LOGICAL_ID:
        from .soulbond_state import paired_object_identity

        partner = paired_object_identity(host.state, source)
        return partner.logical_object_id if partner is not None else None
    locked_controller = context.get(
        "intervening_condition_controller",
        None if source is None else source.controller,
    )
    substitutions = {
        "$source.controller": locked_controller,
        "$source.owner": None if source is None else source.owner,
        "$source.ref": None if source is None else source.ref,
        "$source.object_id": None if source is None else source.object_id,
        "$active_player": getattr(getattr(host, "state", None), "active_player", None),
    }
    if isinstance(value, str) and value in substitutions:
        return substitutions[value]
    if isinstance(value, str) and value.startswith("$context."):
        return context.get(value.removeprefix("$context."))
    if isinstance(value, list):
        return [
            semantic_event_value(
                host,
                item,
                source=source,
                context=context,
            )
            for item in value
        ]
    return value


def _entry_condition_actual(host, field, condition, *, source, context):
    from .rules.noncast_entry_illusion_copy import CONDITION_FIELD as NONCAST_ENTRY_COPY

    if field == GREATER_POWER_ENTRY_FIELD:
        return evolve_event_condition_holds(host, source, context, power_only=True)
    if field == NONCAST_ENTRY_COPY:
        from .rules.entry_cast_information import entry_condition_actual
        return entry_condition_actual(host, field, condition, source=source, context=context)

    from .rules.unpaid_creature_entry import GRAVEYARD_COPY_CONDITION, graveyard_copy_condition_actual
    from .rules.nonhand_cast_entry_haste import CONDITION as ENTRY_HASTE_CONDITION

    if field == GRAVEYARD_COPY_CONDITION:
        return graveyard_copy_condition_actual(condition, context, source)
    if field == "other_creatures_on_battlefield_at_least":
        from .rules.event_subscriptions import other_creatures_on_battlefield_at_least_holds

        return other_creatures_on_battlefield_at_least_holds(host, condition, context, controller=source.controller)
    if field == "first_x_cost_spell_this_turn":
        from .rules.spell_cast_events import first_x_cost_spell_this_turn_holds

        return first_x_cost_spell_this_turn_holds(host, condition, context, source=source)
    from .rules.etb_if_madness_paid_return_gy import (
        ENTRY_CONDITION_FIELD as MADNESS_ENTRY_CONDITION_FIELD,
        madness_entry_condition_holds,
    )
    if field == MADNESS_ENTRY_CONDITION_FIELD:
        return madness_entry_condition_holds(condition, context, source=source)
    from .rules.variable_kicker_effects import (
        VARIABLE_KICKER_CONDITION_FIELD,
        variable_kicker_entry_condition_holds,
    )
    if field == VARIABLE_KICKER_CONDITION_FIELD:
        return variable_kicker_entry_condition_holds(condition, context, source=source)
    if field in {'unpaid_creature_entry_group_has_first_member', 'source_entry_cast_by_controller',
                 'entrant_cast_by_controller_from_nonhand', ENTRY_HASTE_CONDITION}:
        from .rules.entry_cast_information import entry_condition_actual

        return entry_condition_actual(host, field, condition, source=source, context=context)
    return None


def _semantic_condition_actual(
    host: TriggerDiscoveryHost,
    condition: Mapping[str, Any],
    *,
    source: CardInstance,
    context: Mapping[str, Any],
) -> Any:
    field = str(condition.get("field") or "")
    if not field:
        raise GameRuleError("Semantic event condition requires a field")
    from .rules.chosen_creature_departure import LINKED_CREATURE_CONDITION, chosen_creature_departure_matches

    if field == "played_type_matches_linked_exile":
        from .rules.linked_play_damage import matches

        pair = condition["value"]
        return pair if matches(host, source.object_id, source.logical_object_id, pair, context) else None
    if field == LINKED_CREATURE_CONDITION:
        return chosen_creature_departure_matches(source, context)
    from .rules.transform_opponent_win import FIELD as TRANSFORM_OPPONENT_LOST_FIELD, chosen_transform_opponent_lost

    if field == TRANSFORM_OPPONENT_LOST_FIELD:
        try:
            return chosen_transform_opponent_lost(host.state, source, condition, context)
        except ValueError as exc:
            raise GameRuleError(str(exc)) from exc
    from .rules.linked_landfall_play import EXPLORE_CONDITION_FIELD, exploration_links
    if field == EXPLORE_CONDITION_FIELD:
        return bool(exploration_links(host,source.object_id,source.logical_object_id))
    if field=='ravenous_entry_x_at_least':
        from .rules.ravenous import ravenous_condition_value
        try:return ravenous_condition_value(condition,source,context)
        except (ValueError,TypeError) as exc:raise GameRuleError(str(exc)) from exc
    entry = _entry_condition_actual(host, field, condition, source=source, context=context)
    if entry is not None:
        return entry
    handled,actual=_extended_action_condition_actual(host,condition,source=source,context=context)
    if handled:return actual
    from .rules.opponent_off_turn_draw import OFF_TURN_DRAW_FIELD, off_turn_draw_holds

    if field == OFF_TURN_DRAW_FIELD:
        try:
            return off_turn_draw_holds(host.state, context)
        except ValueError as exc:
            raise GameRuleError(str(exc)) from exc
    if field == "counter_names":
        names = context.get(field)
        if (not isinstance(names, Sequence) or isinstance(names, (str, bytes))
                or any(type(name) is not str or not name for name in names)
                or list(names) != sorted(set(names))):
            raise GameRuleError("Counter-qualified zone event requires sealed counter facts")
        return names
    from .rules.trigger_source_information import trigger_public_predicate_value
    if (public_predicate := trigger_public_predicate_value(host, field, source=source, context=context)) is not None:
        return public_predicate
    if field == FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD:
        return public_state_intervening_actual(
            host,
            condition,
            source=source,
            context=context,
        )
    if field == "source_controller_subtype_count":
        subtype = str(condition.get("subtype") or "").casefold()
        if not subtype:
            raise GameRuleError("Subtype-count condition requires a subtype")
        return source_controller_characteristic_count(host, source, subtype, 1)
    if field == "source_controller_type_count":
        card_type = str(condition.get("type") or "").casefold()
        if not card_type:
            raise GameRuleError("Type-count condition requires a card type")
        return source_controller_characteristic_count(host, source, card_type, 0)
    if field == LEGACY_GREATEST_ARTIFACT_MANA_VALUE_FIELD:
        # Historical serialized reviewed programs retain this field.
        from .continuous_conditions import greatest_artifact_mana_value_condition

        return host._fixed_public_state_condition_holds(source, greatest_artifact_mana_value_condition())
    if field == "controls_another_nontoken_pirate":
        from .rules.p2_b1_w02 import controls_another_nontoken_pirate_on_engine

        return controls_another_nontoken_pirate_on_engine(host, source, context.get("controller") or source.controller)
    if field in {EVOLVE_EVENT_CONDITION_FIELD, RENOWN_EVENT_CONDITION_FIELD,INCREMENT_CONDITION_FIELD,
                 'soulbond_self_entry_available', 'soulbond_other_entry_available'}:
        return _keyword_intervening_condition_actual(
            host,
            field,
            source=source,
            context=context,
        )
    if field == ECHO_CONTROL_CONDITION_FIELD:
        try:
            return echo_control_condition_holds(source, context)
        except EchoError as exc:
            raise GameRuleError(str(exc)) from exc
    if field == DEATH_RETURN_EVENT_CONDITION_FIELD:
        counter = condition.get("counter")
        counters = context.get("death_return_counter_snapshot")
        if counters is None:
            counters = source.counters
        if not isinstance(counters, Mapping):
            raise GameRuleError(
                "Death-return event requires last-known counter facts"
            )
        try:
            return death_return_condition_holds(counters, str(counter or ""))
        except DeathReturnError as exc:
            raise GameRuleError(str(exc)) from exc
    if field in {"controller_upkeep_each_life_at_most_ten", SPELL_HISTORY_TRANSFORM_CONDITION_FIELD}:
        try:
            return upkeep_transform_condition(host, source, condition, context)
        except SpellHistoryTransformError as exc:
            raise GameRuleError(str(exc)) from exc
    from .rules.combat_enchantment_copy import CONDITION as COMBAT_COPY_CONDITION, condition_actual as combat_copy_condition
    if field == COMBAT_COPY_CONDITION:
        return combat_copy_condition(host, condition, source, context)
    from .rules.graveyard_entry_counters import CONDITION as GRAVEYARD_ENTRY_COUNTER_CONDITION, condition_actual as graveyard_entry_counter_actual

    if field == GRAVEYARD_ENTRY_COUNTER_CONDITION:
        return graveyard_entry_counter_actual(condition, context, source)
    if field.startswith("source_annotation."):
        from .rules.chosen_type_events import CHOSEN_TYPE_FIELD,chosen_type_event_value
        if field==CHOSEN_TYPE_FIELD:
            try:return chosen_type_event_value(source)
            except (TypeError,ValueError) as exc:raise GameRuleError(str(exc)) from exc
        return source.annotations.get(field.removeprefix("source_annotation."))
    if field == "source_active_face":
        if source.active_face:
            return source.active_face
        record = host.card_record(source)
        if record is not None and record.faces:
            return str(record.faces[0].get("name") or "")
        return host._effective_card_data(source).get("name")
    if field in ("source_attachment_target_ref", "source_attachment_target_logical_id",
                 "source_attached_player", "source_attachment_controller"):
        return _source_attachment_condition_actual(host, field, condition, source)
    from .rules.named_artifact_echo import CONDITION as NAMED_ARTIFACT_ECHO, condition_holds as named_echo_holds

    if field == NAMED_ARTIFACT_ECHO:
        try:
            return named_echo_holds(host, condition, source, context)
        except (ValueError, TypeError) as exc:
            raise GameRuleError(str(exc)) from exc
    if field == "played_land":
        from .rules.unplayed_opponent_land_entry import is_played_land_entry_context

        return is_played_land_entry_context(context)
    if field == "source_controller_is_active_player":
        return source.controller == host.state.active_player
    if field == "defender_is_source_opponent":
        defender = context.get("defender")
        if type(defender) is not str or defender not in host.state.players:
            return False
        from .team import TeamLedger

        return TeamLedger.read(host.state).are_opponents(source.controller, defender)
    from .extra_combat_model import (
        MAIN_PHASE_EXTRA_COMBAT_CONDITION_FIELD, main_phase_extra_combat_condition, own_main_phase_for_combat,
    )

    if field == MAIN_PHASE_EXTRA_COMBAT_CONDITION_FIELD:
        expected = main_phase_extra_combat_condition()["all"][1]
        if dict(condition) != expected or condition.get("value") is not True:
            raise GameRuleError("Main-phase combat needs its exact own-main condition")
        return own_main_phase_for_combat(host.state, source.controller)
    return context.get(field)


def _echo_control_context(
    source: Any,
    event_condition: Mapping[str, Any] | None,
) -> dict[str, Any]:
    if not _condition_mentions_field(
        event_condition,
        ECHO_CONTROL_CONDITION_FIELD,
    ):
        return {}
    return {
        "echo_control_acquisition_controller": source.controller,
        "echo_control_acquisition_timestamp": (
            source.acquired_control_timestamp
        ),
    }


def _semantic_condition_operator_matches(
    op: str,
    actual: Any,
    expected: Any,
) -> bool:
    if op == "eq":
        return actual == expected
    if op == "ne":
        return actual != expected
    if op == "in":
        return actual in (expected or [])
    if op == "not_in":
        return actual not in (expected or [])
    if op == "contains_any":
        return bool(set(actual or []).intersection(expected or []))
    if op == "count_gte":
        if (
            not isinstance(actual, Sequence)
            or isinstance(actual, (str, bytes))
            or type(expected) is not int
            or expected < 0
        ):
            raise GameRuleError(
                "Semantic event count_gte requires a sequence and "
                "nonnegative integer"
            )
        return len(actual) >= expected
    if op == "gte":
        return actual is not None and actual >= expected
    if op == "gt":
        return actual is not None and actual > expected
    if op == "lte":
        return actual is not None and actual <= expected
    if op == "lt":
        return actual is not None and actual < expected
    if op == "truthy":
        return bool(actual)
    if op == "falsy":
        return not bool(actual)
    raise GameRuleError(
        f"Unsupported semantic event condition operator {op!r}"
    )


def semantic_event_condition_matches(
    host: TriggerDiscoveryHost,
    condition: Mapping[str, Any],
    *,
    source: CardInstance,
    context: Mapping[str, Any],
) -> bool:
    """Evaluate one read-only declarative condition over normalized facts."""

    if "all" in condition:
        values = condition.get("all")
        if not isinstance(values, Sequence) or isinstance(values, (str, bytes)):
            raise GameRuleError("Semantic event 'all' must be a list")
        if (
            len(values) == 3
            and any(
                isinstance(item, Mapping)
                and item.get("field") == "played_land"
                and item.get("op") == "eq"
                and item.get("value") is False
                for item in values
            )
        ):
            from .replacement.immutable import thaw_value
            from .rules.unplayed_opponent_land_entry import (
                event_matches_unplayed_opponent_land_entry,
                unplayed_opponent_land_entry_condition,
            )

            if thaw_value(condition) == unplayed_opponent_land_entry_condition():
                return event_matches_unplayed_opponent_land_entry(
                    host,
                    source_controller=source.controller,
                    context=context,
                )
        return all(
            semantic_event_condition_matches(
                host,
                dict(item),
                source=source,
                context=context,
            )
            for item in values
            if isinstance(item, Mapping)
        )
    if "any" in condition:
        values = condition.get("any")
        if not isinstance(values, Sequence) or isinstance(values, (str, bytes)):
            raise GameRuleError("Semantic event 'any' must be a list")
        return any(
            semantic_event_condition_matches(
                host,
                dict(item),
                source=source,
                context=context,
            )
            for item in values
            if isinstance(item, Mapping)
        )
    if "not" in condition:
        nested = condition.get("not")
        if not isinstance(nested, Mapping):
            raise GameRuleError("Semantic event 'not' must be an object")
        return not semantic_event_condition_matches(
            host,
            nested,
            source=source,
            context=context,
        )

    actual = _semantic_condition_actual(
        host,
        condition,
        source=source,
        context=context,
    )
    expected = semantic_event_value(
        host,
        condition.get("value"),
        source=source,
        context=context,
    )
    op = str(condition.get("op") or "eq")
    if op == "opponent_of":
        if type(actual) is not str or type(expected) is not str:
            return False
        from .team import TeamLedger

        return TeamLedger.read(host.state).are_opponents(expected, actual)
    return _semantic_condition_operator_matches(
        op,
        actual,
        expected,
    )


def semantic_intervening_condition_matches(
    host: TriggerDiscoveryHost,
    program: SemanticProgram,
    *,
    source: CardInstance | None,
    context: Mapping[str, Any],
    controller: str | None = None,source_object_id: str | None = None,
) -> bool:
    """Recheck one intervening-if program at its trigger-owner boundary."""

    from .rules.linked_landfall_play import EXPLORE_SETTLE_CAPABILITY, exploration_links

    from .rules.linked_play_damage import matches, reader_pair

    from .rules import nontoken_entry_copy

    if nontoken_entry_copy.MECHANIC in program.coverage:
        try:
            return nontoken_entry_copy.recheck(host, program, source_object_id, context)
        except (KeyError, TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
    if pair := reader_pair(program):
        return matches(host, source_object_id, context.get("source_logical_object_id"), pair, context)
    if EXPLORE_SETTLE_CAPABILITY in program.capability_dependencies:
        return bool(exploration_links(host,source_object_id or getattr(source,"object_id",None),
                                      context.get("source_logical_object_id")))
    source_event_result = source_event_intervening_recheck(
        host, program, context=context, controller=controller, source_object_id=source_object_id,
    )
    if source_event_result is not None:
        return source_event_result
    draw_count_result = combat_draw_count_intervening_recheck(
        host, program, context=context, controller=controller,
    )
    if draw_count_result is not None:
        return draw_count_result
    if "copied_from_stack" in context:
        from .rules.source_counter_distribution import (
            LIFE_GAINED_COUNTER_CAPABILITY, life_gained_counter_program_dependencies,
        )

        if LIFE_GAINED_COUNTER_CAPABILITY in program.capability_dependencies:
            # CR 109.5, 603.4 and 707.10. Recheck the copy controller's gain
            # without altering the original occurrence or its announced slots.
            try:
                required = life_gained_counter_program_dependencies(program)
            except (TypeError, ValueError, KeyError) as exc:
                raise GameRuleError(str(exc)) from exc
            parent = context["copied_from_stack"]
            locked = context.get("intervening_condition_controller")
            if (not required or type(parent) is not str or not parent
                    or type(locked) is not str or locked not in host.state.players
                    or type(controller) is not str or controller not in host.state.players):
                raise GameRuleError("Copied life-gain trigger lost its occurrence or controller")
            context = {**context, "intervening_condition_controller": controller}
    return bool(
        source is not None
        and program.event_condition is not None
        and (
            FIXED_PUBLIC_STATE_INTERVENING_COVERAGE in program.coverage
            or source.zone == program.active_zone
        )
        and semantic_event_condition_matches(
            host,
            intervening_recheck_condition(program, context=context, controller=controller),
            source=source,
            context=context,
        )
    )


_UNDECODED_SUBSCRIPTIONS = object()


def _selected_event_subscription(
    program: SemanticProgram,
    event: str,
    *,
    decoded=_UNDECODED_SUBSCRIPTIONS,
) -> tuple[bool, bool, Mapping[str, Any] | None]:
    """Return match, self-event, and condition for one occurrence."""

    subscriptions = (
        FixedEventSubscriptionSet.from_condition(program.event_condition)
        if decoded is _UNDECODED_SUBSCRIPTIONS else decoded
    )
    if subscriptions is None:
        self_event = program.event.endswith(".self")
        program_event = (
            program.event.removesuffix(".self")
            if self_event
            else program.event
        )
        return program_event == event, self_event, program.event_condition
    for subscription in subscriptions.subscriptions:
        self_event = subscription.event.endswith(".self")
        subscribed_event = (
            subscription.event.removesuffix(".self")
            if self_event
            else subscription.event
        )
        if subscribed_event == event:
            return (
                True,
                self_event,
                dict(subscription.condition)
                if subscription.condition is not None
                else None,
            )
    return False, False, None


def semantic_event_matches(
    host: TriggerDiscoveryHost,
    program: SemanticProgram,
    source: CardInstance,
    event: str,
    context: Mapping[str, Any],
    *,
    source_zone: str | None = None,
) -> bool:
    if context.get("artifact_mana_tap_only") is True:
        from .rules.artifact_mana_tap_control import MECHANIC, SOURCE_MANA_TAP_EVENT

        if event != SOURCE_MANA_TAP_EVENT or MECHANIC not in program.coverage:
            return False
    event_matches, self_event, event_condition = _selected_event_subscription(
        program,
        event,
    )
    if not event_matches or program.active_zone != event_source_zone(event, source_zone or source.zone):
        return False
    if event == TARGET_ANNOUNCEMENT_EVENT:
        from .rules.target_announcements import ANNOUNCING_CONTROLLER_DESTROY_CAPABILITY

        if ANNOUNCING_CONTROLLER_DESTROY_CAPABILITY in program.capability_dependencies:
            from .rules.trigger_source_information import trigger_public_predicate_value

            # CR 102.3. A different announcing controller can be a teammate.
            # Check at announcement only. Keep the sealed seat for the destruction target.
            if not trigger_public_predicate_value(
                host, "player_is_source_opponent", source=source,
                context={"player": context.get("stack_controller")},
            ):
                return False
    if event == "step.begin" and any("upkeep_skip_choice" in effect for effect in program.effects):
        from .rules.trigger_source_information import trigger_public_predicate_value

        if not trigger_public_predicate_value(host, "player_is_source_opponent", source=source, context=context):
            return False
    source_match = match_trigger_source(
        host, program, source, event, context, self_event=self_event, departure_events=_DEPARTURE_EVENTS,
    )
    if source_match is not None:
        return source_match
    if event in ("creature.dies", "damage.dealt"):
        from .rules.nontoken_subtype_death_or_damage import (
            CAPABILITY_ID as NONTOKEN_SUBTYPE_DEATH_OR_DAMAGE_CAPABILITY,
            extract_nontoken_subtype_from_condition,
            matches_nontoken_subtype_death_or_damage_event,
        )

        is_nontoken_subtype = (
            NONTOKEN_SUBTYPE_DEATH_OR_DAMAGE_CAPABILITY in program.capability_dependencies
            or (
                isinstance(program.event_condition, Mapping)
                and "event_subscriptions" in program.event_condition
                and extract_nontoken_subtype_from_condition(program.event_condition) is not None
            )
        )
        if is_nontoken_subtype:
            subtype = extract_nontoken_subtype_from_condition(program.event_condition)
            if subtype is None:
                return False
            observer_logical_id = (
                context.get("source_logical_object_id")
                if "intervening_condition_controller" in context
                else source.logical_object_id
            )
            observer_controller = context.get(
                "intervening_condition_controller",
                source.controller,
            )
            return matches_nontoken_subtype_death_or_damage_event(
                event,
                context,
                subtype=subtype,
                source_ref=source.ref,
                source_logical_object_id=observer_logical_id,
                source_controller=observer_controller,
            )
    if event == "creature.dies":
        from .rules.alone_combat_death_exile import (
            CAPABILITY as ALONE_COMBAT_DEATH_CAPABILITY,
            SNAPSHOT_FIELD as ALONE_COMBAT_DEATH_SNAPSHOT,
            is_alone_combat_death_event,
        )

        if ALONE_COMBAT_DEATH_CAPABILITY in program.capability_dependencies:
            if ALONE_COMBAT_DEATH_SNAPSHOT not in context:
                return False
            try:
                return is_alone_combat_death_event(
                    {**context, "event": event},
                    source_object_id=source.object_id,
                )
            except ValueError as exc:
                raise GameRuleError(str(exc)) from exc
    if event_condition is not None:
        return semantic_event_condition_matches(
            host,
            event_condition,
            source=source,
            context=context,
        )
    if event == "land.enter":
        entered = host._resolve_object(
            source.controller,
            str(context.get("card")),
            zones={"battlefield"},
        )
        return entered.controller == source.controller
    if event == "card.second_draw":
        return context.get("player") == source.controller
    if event == "step.begin":
        return (
            context.get("player") == source.controller
            and context.get("step") == "beginning_combat"
        )
    if event == "artifact.enter":
        entered = host._resolve_object(
            source.controller,
            str(context.get("card")),
            zones={"battlefield"},
        )
        return entered.controller == source.controller
    if event == "creature.dies" and not self_event:
        return context.get("previous_controller") == source.controller
    return True


def _trigger_controller(
    program: SemanticProgram,
    source: CardInstance,
    event: str,
    context: Mapping[str, Any],
) -> str:
    if program.active_zone == "exile":
        from .rules.suspended_time_triggers import COVERAGE as SUSPENDED_TIME

        if SUSPENDED_TIME in program.coverage:
            return source.owner
    if (
        program.event.endswith(".self")
        and str(context.get("card") or "") == source.ref
        and context.get("previous_controller") is not None
        and event in _DEPARTURE_EVENTS
    ):
        return str(context["previous_controller"])
    return source.controller


def trigger_multiplier_participations(
    host: TriggerDiscoveryHost,
    *,
    controller: str,
) -> tuple[StaticTriggerParticipation, ...]:
    """Snapshot current typed multiplier sources for one trigger controller."""

    values: list[StaticTriggerParticipation] = []
    for permanent_id in host.state.players[controller].zones["battlefield"]:
        permanent = host.state.cards[permanent_id]
        if permanent.controller != controller or permanent.phased_out:
            continue
        fragments = canonical_ability_fragments(
            read_characteristic_field(host, permanent, "ability_fragments", ())
        )
        for spec in fragments:
            if not isinstance(spec, TriggerMultiplierSpec):
                continue
            chosen_type = (
                str(
                    permanent.annotations.get("chosen_creature_type") or ""
                ).strip()
                or None
            )
            try:
                values.append(
                    StaticTriggerParticipation(
                        source_object_id=permanent.object_id,
                        source_logical_object_id=permanent.logical_object_id,
                        source_controller=permanent.controller,
                        active_zone="battlefield",
                        spec=spec,
                        chosen_creature_type=chosen_type,
                    )
                )
            except ValueError as exc:
                raise GameRuleError(str(exc)) from exc
    return tuple(
        sorted(values, key=lambda value: value.fingerprint)
    )


@characteristic_read_method
def applicable_trigger_multipliers(
    host: TriggerDiscoveryHost,
    *,
    source: CardInstance,
    controller: str,
    event: str,
    context: Mapping[str, Any],
    participation_sources=None,
    participation_characteristics=None,
    ability_characteristics=None,
    active_zone=None,
) -> tuple[StaticTriggerParticipation, ...]:
    entering_types = {
        str(value).casefold() for value in context.get("types", [])
    }
    source_types, source_subtypes, _ = host._type_parts(
        str(read_characteristic_field(host, source, "type_line") or "")
    )
    result: list[StaticTriggerParticipation] = []
    for participation in trigger_multiplier_participations(
        host,
        controller=controller,
    ):
        spec = participation.spec
        if not isinstance(spec, TriggerMultiplierSpec):
            continue
        if spec.schema_version==2:continue
        applies = False
        if (
            spec.predicate
            is TriggerMultiplierPredicate.ARTIFACT_OR_CREATURE_ENTERS
        ):
            applies = bool(
                event in _ENTER_EVENTS
                and entering_types.intersection({"artifact", "creature"})
                and source.zone == "battlefield"
            )
        elif (
            spec.predicate
            is TriggerMultiplierPredicate.ANOTHER_CREATURE_OF_CHOSEN_TYPE
        ):
            applies = bool(
                "creature" in source_types
                and participation.source_object_id != source.object_id
                and participation.chosen_creature_type in source_subtypes
            )
        if applies:
            result.extend([participation] * spec.additional_count)
    from .rules.trigger_participation_runtime import typed_trigger_participations
    additions,prevented=typed_trigger_participations(host,source=source,controller=controller,event=event,context=context,
        sources=participation_sources,source_characteristics=participation_characteristics,
        ability_characteristics=ability_characteristics,active_zone=active_zone or source.zone)
    if not prevented:result.extend(additions)
    else:return ()
    return tuple(result)


def additional_trigger_count(
    host: TriggerDiscoveryHost,
    *,
    source: CardInstance,
    controller: str,
    event: str,
    context: Mapping[str, Any],
) -> int:
    return 1 + len(
        applicable_trigger_multipliers(
            host,
            source=source,
            controller=controller,
            event=event,
            context=context,
        )
    )


def _uses_specialized_stack_spell_cast_owner(program: SemanticProgram) -> bool:
    """Keep intrinsic cast keywords in their dedicated occurrence owners."""

    if program.active_zone != "stack" or program.event != "spell.cast":
        return False
    return any(
        isinstance(fragment, SpellCastKeywordTriggerSpec)
        and fragment.kind
        in {
            SpellCastKeywordTriggerKind.CASCADE,
            SpellCastKeywordTriggerKind.STORM,
            SpellCastKeywordTriggerKind.COMMANDER_CAST_COPY,
            SpellCastKeywordTriggerKind.COMMANDER_CAST_COPY_NEW_TARGETS,
        }
        for fragment in fragments_from_descriptors(program.handlers)
    )


def _source_is_visible_to_all_players(
    host: TriggerDiscoveryHost,
    source: CardInstance,
    active_zone: str,
    event: str,
    *,
    event_context: Mapping[str, Any] | None = None,
) -> bool:
    """CR 603.2f: an object must be visible to all players in order to trigger."""
    from .command_sources import may_observe

    if source.face_down and active_zone in {"battlefield", "stack", "exile"}:
        return False
    if not may_observe(host, source, active_zone):
        return False
    if active_zone in {"hand", "library"}:
        if event_context is not None and event_context.get("source_revealed") is True:
            return True
        if event in {
            "card.cycled",
            "card.cycled.self",
            OPPONENT_SOURCE_DISCARD_EVENT,
            "card.draw.miracle_revealed",
        }:
            return (
                event_context is None
                or str(event_context.get("card") or "") == source.ref
            )
        return False
    return True


def _event_programs_for_source(
    host: TriggerDiscoveryHost,
    source: CardInstance,
    event: str,
    *,
    source_zones: Mapping[str, str] | None,
    source_characteristics: Mapping[
        str, Mapping[str, Any]
    ] | None,
    event_context: Mapping[str, Any] | None = None,
) -> tuple[str, Mapping[str, Any], list[tuple[SemanticProgram, GrantedTriggeredAbilitySpec | None]]]:
    """Collect printed and individually bound granted abilities from one current source."""

    if event == STATE_TRIGGER_EVENT and source_zones is None and source_characteristics is None:
        from .native_observer_interest import can_skip_state_observer

        if can_skip_state_observer(host, source):
            return source.zone, {}, []
    active_zone = source_zones.get(source.object_id, source.zone) if source_zones is not None else source.zone
    characteristics = (
        source_characteristics.get(source.object_id)
        if source_characteristics is not None
        else None
    ) or host._effective_card_data(source)
    if source.zone == 'command' and source.object_kind == 'emblem':
        from .emblem_programs import command_emblem_programs
        programs = command_emblem_programs(host.semantics, source,
            program_is_trusted=host.semantic_program_is_current_trusted)
        return active_zone, characteristics, [(p, None) for p in programs if p.event != 'characteristics.evaluate']
    from .command_sources import may_observe

    if active_zone in {"hand", "library"} and not _source_is_visible_to_all_players(
        host, source, active_zone, event, event_context=event_context,
    ):
        return active_zone, characteristics, []
    concealed = (
        (source.face_down and active_zone in {"battlefield", "stack", "exile"})
        or not may_observe(host, source, active_zone)
    )
    if concealed and active_zone != "battlefield":
        return active_zone, characteristics, []
    # In layer three a captured box replaces even a recipient's printed
    # triggers. A blank donor has no program source to supply in their place.
    captured = active_zone == "battlefield" and characteristics.get("has_captured_text_box") is True
    programs = (
        []
        if concealed or captured
        else [
            program
            for program in host.semantics.programs_for_oracle(
                copiable_oracle_id(source, characteristics),
                active_zone=event_source_zone(event, active_zone),
            )
            if not program.provenance.get("granted_only")
        ]
    )
    if not concealed or captured:
        from .composition_characteristics import copiable_source_trigger_programs
        copied_programs=copiable_source_trigger_programs(host,characteristics,active_zone)
        if copied_programs is not None:programs=copied_programs
        elif source.permanent_composition is not None:programs=[]
    from .card_program_faces import current_shared_type_doors, room_program_face_is_active
    if current_shared_type_doors(source) is not None:
        programs = [program for program in programs if room_program_face_is_active(source, program)]
    discovered = [(program, None) for program in programs]
    for granted in granted_triggered_specs_for_event(
        canonical_ability_fragments(characteristics.get("ability_fragments", ())), event,
    ):
        if granted.cipher_card_ref is not None:
            from .rules.cipher import cipher_granted_program
            program = cipher_granted_program(host, source, granted)
            if program is None:
                continue
        else:
            program = host.semantics.get(granted.semantic_key)
        if program is None:
            raise GameRuleError(
                "A typed granted trigger references an unknown "
                f"semantic program {granted.semantic_key!r}"
            )
        if program.event != granted.event:
            raise GameRuleError(
                "A typed granted trigger disagrees with its semantic "
                "program event"
            )
        payment = granted.granting_attachment_payment
        if payment is not None and payment.granting_object is None:
            raise GameRuleError('A granting Equipment trigger requires its captured incarnation')
        if granted.schema_version == GRANTED_TRIGGER_PROVIDER_VERSION:
            from .rules.trigger_limits import TriggerLimitSpec

            if (granted.granting_source is None or program.trigger_limit != TriggerLimitSpec().to_dict()
                    or not program.provenance.get("granted_only")):
                raise GameRuleError("A limited grant requires its bound provider and original once-per-turn program")
        discovered.append((program, granted))
    return active_zone, characteristics, discovered


_STANDARD_TRIGGER_SOURCE_READ = _event_programs_for_source
_STANDARD_TRIGGER_SOURCE_CODE = _STANDARD_TRIGGER_SOURCE_READ.__code__


def _semantic_trigger_context(
    host: TriggerDiscoveryHost,
    *,
    source: CardInstance,
    program: SemanticProgram,
    event: str,
    context: Mapping[str, Any],
    active_zone: str,
    source_characteristics: Mapping[str, Any],
) -> dict[str, Any]:
    from .rules.stack_damage_sources import cycled_damage_trigger_source, linked_receiving_player_context
    source, active_zone, source_characteristics = cycled_damage_trigger_source(
        host, source, program, event, active_zone, source_characteristics)
    from .rules.nonhand_cast_entry_haste import CONDITION as ENTRY_HASTE_CONDITION
    from .rules.loyalty_permission_programs import LOYALTY_ABSENCE_FIELD
    from .rules.noncast_entry_illusion_copy import CONDITION_FIELD as NONCAST_ENTRY_COPY

    from .rules.monarch_capability_shapes import CONTROLLER_MONARCH_UPKEEP_FIELD

    _matches, _self_event, selected_condition = _selected_event_subscription(
        program,
        event,
    )
    stack_context = {
        "event": event,
        **copy.deepcopy(dict(context)),
        **linked_receiving_player_context(host, source, program, event, context),
        **event_counter_recipient_context(program,event,context),
        **trigger_attachment_context(host.state.cards, source, program),
        "source_zone": active_zone,
        "intervening_condition": (
            copy.deepcopy(dict(selected_condition))
            if isinstance(selected_condition, Mapping)
            else {}
        ),
        **_echo_control_context(source, program.event_condition),
        **(
            evolve_entrant_trigger_context(host, context)
            if _condition_mentions_field(selected_condition, EVOLVE_EVENT_CONDITION_FIELD)
            or _condition_mentions_field(selected_condition, GREATER_POWER_ENTRY_FIELD)
            else {}
        ),
        **(
            {"intervening_condition_controller": source.controller}
            if _condition_mentions_field(
                selected_condition,
                FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD,
            ) or counted_public_trigger_coverage(selected_condition)
            or _condition_mentions_field(selected_condition, ENTRY_HASTE_CONDITION)
            or _condition_mentions_field(selected_condition, LOYALTY_ABSENCE_FIELD)
            or _condition_mentions_field(selected_condition, NONCAST_ENTRY_COPY)
            or _condition_mentions_field(selected_condition, CONTROLLER_MONARCH_UPKEEP_FIELD)
            else {}
        ),
        **(
            {"trigger_target_selection_pending": True}
            if program.target_schema
            else {}
        ),
    }
    if program.target_schema and "attack_limit" in program.target_schema:
        from .rules.opponents_attacked import opponents_attacked, OpponentsAttacked
        from .target_cardinality import bind_any_number_target_schema

        schema = dict(program.target_schema)
        OpponentsAttacked.from_dict(schema.pop("attack_limit"))
        stack_context["target_schema_override"] = bind_any_number_target_schema(
            schema, opponents_attacked(host.state, _trigger_controller(program, source, event, context)),
        )
    from .rules.departure_counter_copy import (
        DEPARTURE_COUNTER_COPY_MECHANIC, DEPARTURE_COUNTERS, DEPARTURE_HAS_COUNTERS,
        DEPARTURE_MUTAGEN_CAPABILITY, DEPARTURE_PLUS_COUNT,
    )
    from .rules.departure_counter_transfer import DEPARTURE_COUNTER_SNAPSHOT_FIELD, DEPARTURE_COUNTER_TRANSFER_COVERAGE
    from .rules.treasure_paid_cast import CAPABILITY as TREASURE_PAID_CAST_CAPABILITY
    from .rules.amass_capability_shapes import CAST_AMASS_CAPABILITY
    from .rules.cast_spell_color_counters import COLOR_RESULTS

    from .rules.legendary_hand_reveal import CAPABILITY as LEGENDARY_HAND_REVEAL

    if {TREASURE_PAID_CAST_CAPABILITY, CAST_AMASS_CAPABILITY, *COLOR_RESULTS,
        LEGENDARY_HAND_REVEAL}.intersection(program.capability_dependencies):
        stack_context["event_context"] = copy.deepcopy(dict(context))

    if DEPARTURE_COUNTER_TRANSFER_COVERAGE not in program.coverage:
        stack_context.pop(DEPARTURE_COUNTER_SNAPSHOT_FIELD, None)
    if DEPARTURE_COUNTER_COPY_MECHANIC not in program.coverage:
        stack_context.pop(DEPARTURE_COUNTERS, None)
        stack_context.pop(DEPARTURE_HAS_COUNTERS, None)
    if DEPARTURE_MUTAGEN_CAPABILITY not in program.capability_dependencies:
        stack_context.pop(DEPARTURE_PLUS_COUNT, None)
    if 'cipher_grant' in program.provenance:
        stack_context['cipher_grant'] = copy.deepcopy(program.provenance['cipher_grant'])
    # CR 603.1a: "This ability can't be countered" functions while on the stack
    # as a property of the triggered ability, separate from its effects.
    if (
        isinstance(program.provenance, Mapping)
        and program.provenance.get("cant_be_countered") is True
    ):
        stack_context["cant_be_countered"] = True
    from .rules.state_triggers import state_trigger_context
    stack_context.update(state_trigger_context(source,program))
    from .rules.linked_clue_copy import linked_clue_copy_trigger_context
    stack_context.update(linked_clue_copy_trigger_context(source, program))
    from .rules.linked_exile_activations import linked_exile_activation_trigger_context

    stack_context.update(linked_exile_activation_trigger_context(source, program))
    from .triggered_mana import land_ability_origin
    stack_context.update(land_ability_origin(host, source))
    from .rules.source_death_delayed_hand_return import capture_controlled_death_observer
    stack_context.update(capture_controlled_death_observer(source, program))
    from .effect_runtime.temporary_ability_bundle import printed_backup_source_context
    stack_context.update(trigger_occurrence_observations(host, program, event, context))
    from .token_copy_references import grouped_graveyard_copy_reference_context

    stack_context.update(grouped_graveyard_copy_reference_context(host, program, source, context))
    stack_context.update(printed_backup_source_context(source,program))
    from .rules.trigger_limits import event_source_incarnation_context, event_source_usage_context
    from .rules.sphinx_attack_mill_cast import capture_count as capture_sphinx_attack_count
    stack_context.update(capture_sphinx_attack_count(host,source,program,event,context))
    from .rules.first_cast_reveal import capture as capture_first_cast_reveal

    stack_context.update(capture_first_cast_reveal(program, event, context, source.controller))
    stack_context.update(event_source_usage_context(source,program,host.state.turn_sequence))
    stack_context.update(event_source_incarnation_context(source, program))
    from .connive import connive_trigger_departure_context
    stack_context.update(connive_trigger_departure_context(host, source, program, characteristics=source_characteristics))
    if "identity_pinned_graft_counter_movement" in program.coverage:
        recipient = next((card for card in host.state.cards.values()
                          if card.ref == context.get("card")), None)
        if recipient is None:
            raise GameRuleError("Graft entry trigger lost its entering creature")
        stack_context["source_logical_object_id"] = source.logical_object_id
        stack_context["graft_recipient_identity"] = recipient.logical_object_id
    if 'identity_pinned_soulbond_pairing' in program.coverage:
        stack_context['source_logical_object_id'] = source.logical_object_id
        stack_context['intervening_condition_controller'] = source.controller
    from .rules.aggregated_arrival_counters import capture_trigger_aggregation_context
    capture_trigger_aggregation_context(stack_context, program, source, event, context)
    from .rules.opposing_token_copy import capture_opposing_token_copy_context

    stack_context.update(capture_opposing_token_copy_context(host, program, source, event, context))
    if any(
        effect.get("op") == "choose_myriad_token_destinations"
        for effect in program.effects
    ):
        from .token_creation import token_copy_snapshot

        stack_context["myriad_copy_snapshot"] = token_copy_snapshot(host, source)
    if (
        isinstance(program.event_condition, Mapping)
        and program.event_condition.get("field")
        == DEATH_RETURN_EVENT_CONDITION_FIELD
    ):
        try:
            stack_context["death_return_counter_snapshot"] = dict(
                death_return_counter_snapshot(source.counters)
            )
        except DeathReturnError as exc:
            raise GameRuleError(str(exc)) from exc
    return _seal_trigger_history_context(context, host, program, active_zone, event, source, source_characteristics, stack_context)


def _seal_trigger_history_context(context, host, program, active_zone, event, source, source_characteristics, stack_context):
    if any(
        effect.get("op") == "offer_modular_counter_transfer"
        for effect in program.effects
    ):
        try:
            counter_snapshot = modular_counter_snapshot(source.counters)
            stack_context[MODULAR_COUNTER_SNAPSHOT_FIELD] = dict(
                counter_snapshot
            )
            stack_context[MODULAR_COUNTER_COUNT_FIELD] = (
                modular_counter_count(counter_snapshot)
            )
        except ModularError as exc:
            raise GameRuleError(str(exc)) from exc
    if SPELL_HISTORY_TRANSFORM_COVERAGE in program.coverage or any(
        "end_step_reward_counter_threshold" in effect for effect in program.effects
    ):
        stack_context["source_transform_count"] = source.transform_count
    if "identity_pinned_exile_cast_choice" in program.coverage:
        stack_context["source_logical_object_id"] = source.logical_object_id
    from .delayed_object_actions import filter_graveyard_receipt_context
    filter_graveyard_receipt_context(event, stack_context, program)
    from .rules.trigger_source_information import trigger_result_source_information
    stack_context.update(trigger_result_source_information(host, source=source, program=program,
        event=event, stack_context=stack_context, occurrence_context=context, source_characteristics=source_characteristics, active_zone=active_zone))
    from .rules.enchanted_player_graveyard_mill import capture_enchanted_player_mill_context

    stack_context.update(capture_enchanted_player_mill_context(host.state, source, program))
    return stack_context


def trigger_multiplier_copies(
    host: TriggerDiscoveryHost,
    *,
    item: StackItem,
    source: CardInstance,
    event: str,
    context: Mapping[str, Any],
    participation_sources=None,
    participation_characteristics=None,
    ability_characteristics=None,
    active_zone=None,
) -> list[StackItem]:
    copies: list[StackItem] = []
    for copy_index, participation in enumerate(
        applicable_trigger_multipliers(
            host,
            source=source,
            controller=item.controller,
            event=event,
            context=context,
            participation_sources=participation_sources,participation_characteristics=participation_characteristics,
            ability_characteristics=ability_characteristics,active_zone=active_zone,
        ),
        start=1,
    ):
        copy_ref = host._next_ref("S")
        copied = StackItem.from_dict(item.to_dict())
        copied.stack_id = host._stable_runtime_id("stack", copy_ref)
        copied.ref = copy_ref
        copied.context = {
            **copy.deepcopy(item.context),
            "additional_trigger_copy": copy_index,
            "additional_trigger_source": participation.to_dict(),
        }
        copies.append(copied)
    return copies


def _ordered_event_sources(host, sources, source_zones=None):
    from .zone_trigger_processing import order_observing_trigger_sources
    return order_observing_trigger_sources(host, sources, source_zones)


def _granted_prowess_trigger_items(host, source, event, context, *, active_zone, characteristics, programs,
        participation_sources=None,participation_characteristics=None):
    """Materialize granted instances without duplicating printed Prowess programs."""
    if (event != 'spell.cast' or active_zone != 'battlefield' or source.phased_out
            or context.get('controller') != source.controller
            or 'creature' in {str(t).casefold() for t in context.get('types', ())}):
        return ()
    total = prowess_fragment_count(characteristics.get("ability_fragments", ()))
    printed = sum(
        program.provenance.get('template_id') == 'prowess-noncreature-spell-trigger-v1'
        and program_has_current_ability_fragments(program, characteristics)
        for program, _ in programs
    )
    result = []
    for instance in range(max(0, total-printed)):
        ref = host._next_ref('S')
        item = StackItem(
            stack_id=host._stable_runtime_id('stack', ref), ref=ref,
            kind='triggered_ability', controller=source.controller,
            label=source.printed_name+' granted Prowess', source_object_id=source.object_id,
            visibility=list(host.seats), context={
                'event':event,'event_context':copy.deepcopy(dict(context)),
                'source_logical_object_id':source.logical_object_id,'granted_prowess_instance':instance,
                'dynamic_effects':[{'op':'modify_stats_until_end_of_turn','card':'$source.zone_object','power':1,'toughness':1}],
            },
        )
        result.append(item)
        result.extend(trigger_multiplier_copies(host, item=item, source=source, event=event, context=context,
            participation_sources=participation_sources,participation_characteristics=participation_characteristics,
            ability_characteristics=characteristics,active_zone=active_zone))
    return tuple(result)


def _trigger_program_is_current_trusted(host, program):
    if 'cipher_grant' in program.provenance:
        from .rules.cipher import cipher_program_is_current_trusted
        return cipher_program_is_current_trusted(host, program)
    return host.semantic_program_is_current_trusted(program)


def _program_trigger_ability_is_present(program, characteristics, *, grant=None):
    if ('identity_pinned_champion' in program.coverage
            and 'champion' not in {str(keyword).casefold() for keyword in characteristics.get('keywords', ())}):
        return False
    if ('identity_pinned_soulbond_pairing' in program.coverage
            and 'soulbond' not in {str(keyword).casefold() for keyword in characteristics.get('keywords', ())}):
        return False
    return (CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or program_has_current_ability_fragments(program, characteristics, granted_trigger=grant))


def _new_semantic_trigger_item(host, *, source, program, event, context, active_zone, characteristics,
                               departure_characteristics=None, granting_attachment_payment=None,
                               granted_attachment_trigger=None):
    """Construct one occurrence with source-pinned context before batching."""
    ref = host._next_ref("S")
    stack_context = _semantic_trigger_context(
        host, source=source, program=program, event=event, context=context,
        active_zone=active_zone, source_characteristics=characteristics,
    )
    if granting_attachment_payment is not None:
        stack_context[GRANTING_ATTACHMENT_PAYMENT_FIELD] = granting_attachment_payment.to_dict()
    if granted_attachment_trigger is not None:
        from .rules.granted_attack_attachment_counters import (
            ATTACK_ATTACHMENT_CONTEXT, granted_attack_attachment_context,
        )
        try:
            stack_context[ATTACK_ATTACHMENT_CONTEXT] = granted_attack_attachment_context(
                host, source, program, granted_attachment_trigger.granting_source,
            )
        except ValueError as exc:
            raise GameRuleError(str(exc)) from exc
    from .rules.event_counter_threshold import initial_event_counter_threshold
    stack_context.update(initial_event_counter_threshold(program.effects, source=source,
        current=host.state.cards.get(source.object_id)))
    from .drawing.miracle_triggers import miracle_trigger_context
    from .rules.controlled_destruction_source_counters import creature_role_trigger_context
    from .rules.opponent_graveyard_trigger_return import opponent_graveyard_trigger_context
    from .reflexive_trigger_model import bound_reflexive_has_targets
    from .relative_power_target import bind_relative_mana_value_trigger_schema
    from .rules.artifact_graveyard_departure import bind_departure_artifact_return_target
    from .rules.cast_x_half_life_draw import capture_cast_x_half_life_draw_amount
    from .target_source import BOUND_TARGETING_SOURCE_VERSION, capture_targeting_source, TARGETING_SOURCE_CONTEXT
    try:
        cast_x = capture_cast_x_half_life_draw_amount(host, source, program, event, context)
        from .rules.cast_x_reveal_creatures import capture as capture_cast_x_reveal
        if cast_x is None:
            cast_x = capture_cast_x_reveal(host, source, program, event, context)
        stack_context.update(creature_role_trigger_context(program.target_schema, host, source))
        stack_context.update(opponent_graveyard_trigger_context(program.target_schema,
            controller=_trigger_controller(program, source, event, context), seats=host.active_seats))
        stack_context.update(bind_departure_artifact_return_target(program, context))
        from .rules.multikicker_entry_return import bind_entry
        stack_context.update(bind_entry(program, context))
        from .rules.death_toughness_return import bind_death_toughness_target

        from .rules.lesser_mana_value_death_return import bind_target as bind_lesser_mana_value_death_target

        stack_context.update(bind_death_toughness_target(program, context))
        stack_context.update(bind_lesser_mana_value_death_target(program, context))
        from .rules.owned_subtype_turn_death import capture_death_power_context

        stack_context.update(capture_death_power_context(host, program, event, context))
        stack_context.update(bind_relative_mana_value_trigger_schema(
            host, source, program.target_schema,
            death_context=context if event == "creature.dies" else None,
            source_characteristics=characteristics,
        ))
        from .rules.destruction_result_model import NEXT_END_STEP_DESTRUCTION_FIELD
        from .rules.paid_attack_counter_results import SOURCE_TAP
        if (bound_reflexive_has_targets(program.effects)
            or SOURCE_TAP in program.capability_dependencies
            or any(NEXT_END_STEP_DESTRUCTION_FIELD in effect for effect in program.effects)):
            stack_context[TARGETING_SOURCE_CONTEXT] = capture_targeting_source(
                host, source, characteristics=characteristics, zone=active_zone, schema_version=BOUND_TARGETING_SOURCE_VERSION,
            ).to_dict()
        stack_context.update(occurrence_power_trigger_context(
            host, program, event, context, departure_characteristics,
        ))
        stack_context.update(miracle_trigger_context(
            source=source, program=program, event=event, context=context, trigger_ref=ref,
        ))
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    return StackItem(
        stack_id=host._stable_runtime_id("stack", ref), ref=ref, kind="triggered_ability",
        controller=_trigger_controller(program, source, event, context), label=program.label,
        source_object_id=source.object_id, semantic_key=program.key,
        visibility=list(host.seats), context=stack_context, x_value=cast_x,
    )


def _source_may_observe_event(source, event, programs, *, context=None, characteristics=None, entrant=None):
    """Retain sources with shared keywords or a potentially matching subscription."""
    if event == "permanent.enter" and is_evoked_annotation(source.annotations.get("evoked")):
        return True
    if event == "permanent.graveyard" and "death_exile_life_designation" in source.annotations:
        return True
    blitz = source.annotations.get("fixed_blitz_designation")
    if isinstance(blitz, Mapping):
        legacy = blitz.get("schema_version", 1) == 1
        if event == ("creature.dies" if legacy else "permanent.graveyard"):
            return True
    if event == "spell.cast" and cast_source_requires_full_discovery(source, programs, characteristics):
        return True
    if context is not None and any(program.event == STATE_TRIGGER_EVENT for program, _ in programs): context = None
    for program, _ in programs:
        if program.trust_level == "unresolved" or not isinstance(program.event, str):
            return True
        try:
            matched, self_only, condition = _selected_event_subscription(program, event)
            # Apply the same self-only check as semantic_event_matches before
            # evaluating global prohibitions or suspending the read frame.
            if self_only and entrant is not None and entrant != source.ref:
                continue
            if matched and not source_mana_tap_observer_mismatch(source, program, event, condition, context):
                return True
        except (TypeError, ValueError, KeyError):
            # Leave malformed subscription handling with the normal trigger owner.
            return True
    return False


def _unrelated_copied_token_enter_observer(host, source, event, context) -> bool:
    """Reject a non-entrant copy whose only possible entrant programs are self triggers."""
    entrant = context.get("card")
    if (event not in {"permanent.enter", "creature.enter", "artifact.enter"}
            or source.zone != "battlefield" or source.phased_out
            or not source.is_token or type(entrant) is not str or not entrant or entrant == source.ref):
        return False
    isolated = getattr(host, "_copied_token_observer_isolated", None)
    if isolated is None or not isolated(source):
        return False
    for program in host.semantics.programs_for_oracle(
        copiable_oracle_id(source), active_zone=event_source_zone(event, source.zone),
    ):
        if program.provenance.get("granted_only"):
            continue
        if program.trust_level == "unresolved" or not isinstance(program.event, str):
            return False
        try:
            matched, self_event, _ = _selected_event_subscription(program, event)
        except (TypeError, ValueError, KeyError):
            return False
        if matched and not self_event:
            return False
    return True


def _iter_event_observers(host, sources, event, read_programs, *, context=None, prevents=None,
                          shared_reads=False, entrant=None):
    if event in {"card.drawn", "card.second_draw", DRAW_EXCEPT_FIRST_OWN_STEP_EVENT}:
        # Draw observers are read from the same committed state before any
        # trigger usage, pending control duration, or stack writes.
        with characteristic_read_frame(host):
            observations = [(source, read_programs(source)) for source in sources]
        for source, (active_zone, characteristics, programs) in observations:
            if _source_may_observe_event(source, event, programs) and not (prevents and prevents(source, active_zone, characteristics)):
                with release_characteristic_reads(host):
                    yield source, (active_zone, characteristics, programs)
        return

    remaining = iter(sources)
    while True:
        with characteristic_read_frame(host):
            for source in remaining:
                active_zone, characteristics, programs = read_programs(source)
                if _source_may_observe_event(
                    source, event, programs, context=context, characteristics=characteristics, entrant=entrant,
                ):
                    prevented = prevents is not None and prevents(source, active_zone, characteristics)
                    break
            else:
                return
        # Prevention is read-only. Processing the observer can change trigger usage or source markers.
        if not prevented:
            if shared_reads:
                # The next observer and any following state scan can reuse
                # pure reads after all preceding mutations finish.
                with release_characteristic_reads(host):
                    yield source, (active_zone, characteristics, programs)
            else:
                yield source, (active_zone, characteristics, programs)


def _collect_admitted_trigger(
    host: TriggerDiscoveryHost,
    triggered: list[StackItem],
    *,
    item: StackItem,
    source: CardInstance,
    program: SemanticProgram,
    event: str,
    context: Mapping[str, Any],
    participation_sources: Sequence[CardInstance],
    source_characteristics: Mapping[str, Mapping[str, Any]] | None,
    characteristics: Mapping[str, Any],
    active_zone: str,
    usage: TriggerUsagePlan | None,
) -> None:
    """Commit an admitted trigger's pending effects and collect it before its copies."""
    from .control_effects import pin_pending_control_duration

    pin_pending_control_duration(host, item)
    if usage is not None and usage.live_source is not None:
        commit_trigger_usage(
            usage.live_source,
            ability_id=usage.ability_id or program.ability_id,
            turn_sequence=host.state.turn_sequence,
        )
    triggered.append(item)
    if usage is None or usage.allows_multipliers:
        triggered.extend(
            trigger_multiplier_copies(
                host,
                item=item,
                source=source,
                event=event,
                context=context,
                participation_sources=participation_sources,
                participation_characteristics=source_characteristics,
                ability_characteristics=characteristics,
                active_zone=active_zone,
            )
        )


_REGISTERED_ONLY_EVENTS = frozenset({
    "card.enter_graveyard", "creature.enter", "permanent.sacrificed",
    "spell.cast_or_copy", "spell.mana_paid",
})
_PLAIN_OBSERVER_EVENTS = _REGISTERED_ONLY_EVENTS | {"permanent.tap", "permanent.untap"}


def _no_registered_observers(host, event, sources) -> bool:
    """Prove the registry cannot supply an observer before reading characteristics."""
    if (event not in _REGISTERED_ONLY_EVENTS
            or getattr(host.semantics, "runtime_handler_compatibility_enabled", True)):
        return False
    from .native_observer_interest import no_observer_in_pinned_batch
    return no_observer_in_pinned_batch(host, event, sources)


def _event_source_reader(host, event, discovery_context, *, source_zones, source_characteristics):
    from .zone_trigger_processing import plain_hand_card_has_no_trigger_program

    skip_plain_live_observer = None
    if (event in _PLAIN_OBSERVER_EVENTS
            and source_zones is None and source_characteristics is None):
        from .native_observer_interest import can_skip_plain_live_observer

        skip_plain_live_observer = can_skip_plain_live_observer

    def read_programs(source):
        if (event == "card.draw.miracle_revealed" and source.ref == discovery_context.get("card")
                and "miracle_opportunity" in discovery_context):
            from .drawing.miracle_discovery import granted_trigger
            program = granted_trigger(host, source, discovery_context)
            if program is not None:
                return source.zone, host._effective_card_data(source), [(program, None)]
        if source_characteristics is None and source_zones is None and (
            (event != "intrinsic_ability" and plain_hand_card_has_no_trigger_program(host, source))
            or _unrelated_copied_token_enter_observer(host, source, event, discovery_context)
            or (skip_plain_live_observer is not None
                and _event_programs_for_source is _STANDARD_TRIGGER_SOURCE_READ
                and _event_programs_for_source.__code__ is _STANDARD_TRIGGER_SOURCE_CODE
                and skip_plain_live_observer(host, source, event))
        ):
            return source.zone, {}, []
        def read():
            return _event_programs_for_source(
                host, source, event, source_zones=source_zones,
                source_characteristics=source_characteristics,
                event_context=discovery_context,
            )

        if (event in {"card.leave_graveyard", "card.enter_graveyard", STATE_TRIGGER_EVENT}
                and source_zones is None and source_characteristics is None
                and _event_programs_for_source is _STANDARD_TRIGGER_SOURCE_READ):
            from .characteristic_read_frames import memoized_characteristic_read

            return memoized_characteristic_read(
                host, ("zone-event-programs", id(source), event), read, identity=source, immutable=True,
            )
        return read()

    return read_programs


def _event_observers(host, event, context, discovery_context, participation_sources, source_zones,
                     source_characteristics, shared_reads):
    read_programs = _event_source_reader(
        host, event, discovery_context, source_zones=source_zones, source_characteristics=source_characteristics,
    )
    interest_context = discovery_context if event == SOURCE_MANA_TAP_EVENT and source_characteristics is None and source_zones is None else None
    from .rules.trigger_participation_runtime import bind_trigger_observer_prevention
    prevents = bind_trigger_observer_prevention(host, event, context, participation_sources, source_characteristics)
    return _iter_event_observers(
        host, participation_sources, event, read_programs, context=interest_context, prevents=prevents, shared_reads=shared_reads,
        entrant=context.get("card") if event in {"permanent.enter", "creature.enter", "artifact.enter",
                                                "land.enter", "enchantment.enter"} else None,
    )


def dispatch_semantic_event(
    host: TriggerDiscoveryHost,
    event: str,
    context: Mapping[str, Any],
    *,
    sources: Sequence[CardInstance] | None = None,
    source_zones: Mapping[str, str] | None = None,
    source_characteristics: Mapping[
        str, Mapping[str, Any]
    ] | None = None,
    trigger_batch: list[StackItem] | None = None,
    played_land_reference: str | None = None,
    target_announcement_subtypes: tuple[str, ...] | None = None,
    shared_reads: bool = False,
) -> list[str]:
    """Detect data-driven triggers for one normalized authoritative event."""

    # Keep discovery-only facts out of recorded event envelopes.
    discovery_context = context
    if event == LAND_PLAY_EVENT and played_land_reference is not None:
        discovery_context = {**context, PLAYED_LAND_REFERENCE_FIELD: played_land_reference}
    elif event == TARGET_ANNOUNCEMENT_EVENT:
        discovery_context = {**context, "subtypes": target_announcement_subtypes or ()}
    triggered: list[StackItem] = []
    participation_sources = _ordered_event_sources(host, sources, source_zones)
    if _no_registered_observers(host, event, participation_sources):
        return []
    source_programs = _event_observers(
        host, event, context, discovery_context, participation_sources, source_zones, source_characteristics, shared_reads,
    )

    def collect_intrinsic(
        item: StackItem | None, source: CardInstance, active_zone: str, characteristics: Mapping[str, Any],
    ) -> None:
        if item is None:
            return
        triggered.append(item)
        triggered.extend(trigger_multiplier_copies(
            host, item=item, source=source, event=event, context=context,
            participation_sources=participation_sources, participation_characteristics=source_characteristics,
            ability_characteristics=characteristics, active_zone=active_zone,
        ))

    for source, (active_zone, characteristics, programs) in source_programs:
        evoke_item = _shared_evoke_trigger_item(host, source, event, context, characteristics=characteristics)
        collect_intrinsic(evoke_item, source, active_zone, characteristics)
        triggered.extend(_granted_prowess_trigger_items(host, source, event, context,
            active_zone=active_zone, characteristics=characteristics, programs=programs,
            participation_sources=participation_sources,participation_characteristics=source_characteristics))
        blitz_item = _shared_blitz_trigger_item(
            host,
            source,
            event,
            context,
            characteristics=characteristics,
        )
        collect_intrinsic(blitz_item, source, active_zone, characteristics)
        from .rules.death_exile_life_grant import death_exile_life_trigger_item

        death_exile_item = death_exile_life_trigger_item(
            host, source, event, context, characteristics=characteristics,
        )
        collect_intrinsic(death_exile_item, source, active_zone, characteristics)
        for program, grant in programs:
            if _uses_specialized_stack_spell_cast_owner(program):
                continue
            if program.trust_level == "unresolved":
                continue
            if not _program_trigger_ability_is_present(program, characteristics, grant=grant):
                continue
            from .rules.state_triggers import state_trigger_available
            if not state_trigger_available(host,source,program,trigger_batch):continue
            match_context, occurrence_context = discovery_context, context
            if event in {LAND_PLAY_EVENT, "spell.cast", "damage.dealt"}:
                capture = public_action_trigger_context(host, source, program, event, context, discovery_context)
                if capture is None:
                    continue
                match_context, occurrence_context = capture
            if not semantic_event_matches(
                host,
                program,
                source,
                event,
                match_context,
                source_zone=active_zone,
            ):
                continue
            if event == 'creature.blocks' and block_trigger_already_collected(program.key,
                    source.object_id, context, _selected_event_subscription(program, event)[2], trigger_batch):
                continue
            if (
                host.state.config.semantic_policy == "trusted_only"
                and not _trigger_program_is_current_trusted(host, program)
            ):
                host._pause_for_unsupported_semantic(
                    program=program,
                    event=event,
                    source=source,
                )
                return [item.ref for item in triggered]
            from .rules.opposing_token_copy import coalesce_opposing_token_copy_before_usage

            if coalesce_opposing_token_copy_before_usage(
                host, program, source, event, occurrence_context, (*(trigger_batch or ()), *triggered),
            ):
                continue
            usage = None
            if program.trigger_limit is not None:
                from .rules.trigger_limits import trigger_usage_plan
                try:usage=trigger_usage_plan(host.state,source,program,(*(trigger_batch or ()),*triggered),grant=grant)
                except (ValueError,TypeError) as exc:raise GameRuleError(str(exc)) from exc
                if usage is None:continue
            item = _new_semantic_trigger_item(
                host, source=source, program=program, event=event, context=occurrence_context,
                active_zone=active_zone, characteristics=characteristics,
                departure_characteristics=source_characteristics,
                granting_attachment_payment=grant.granting_attachment_payment if grant is not None else None,
                granted_attachment_trigger=(grant if grant is not None and
                    grant.schema_version == GRANTED_ATTACK_ATTACHMENT_PROVIDER_VERSION else None),
            )
            if trigger_batch is not None and "one_or_more_event_batch" in program.coverage:
                from .rules.aggregated_arrival_counters import coalesce_trigger_aggregation

                try:
                    if coalesce_trigger_aggregation(item, trigger_batch):
                        continue
                except ValueError as exc:
                    raise GameRuleError(str(exc)) from exc
            _collect_admitted_trigger(
                host, triggered, item=item, source=source, program=program, event=event, context=context,
                participation_sources=participation_sources, source_characteristics=source_characteristics,
                characteristics=characteristics, active_zone=active_zone, usage=usage,
            )
            if "consume_evoked_marker" in program.coverage:
                source.annotations.pop("evoked", None)
    if triggered:
        from .rules.attack_trigger_copy import ENTRY_EVENT, append_entry_trigger_observers

        if event != ENTRY_EVENT:
            append_entry_trigger_observers(host, event, context, triggered, participation_sources)
    if trigger_batch is not None:
        trigger_batch.extend(triggered)
    elif triggered:
        enqueue_trigger_batch(host, triggered)
    return [item.ref for item in triggered]


__all__ = [
    "TriggerDiscoveryHost",
    "additional_trigger_count",
    "applicable_trigger_multipliers",
    "dispatch_semantic_event",
    "semantic_event_condition_matches",
    "semantic_intervening_condition_matches",
    "semantic_event_matches",
    "semantic_event_value",
    "trigger_multiplier_participations",
    "trigger_multiplier_copies",
]
