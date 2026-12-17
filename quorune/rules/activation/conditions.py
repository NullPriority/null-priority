from __future__ import annotations

"""Evaluation of compiler-pinned activated-ability conditions."""

from collections import Counter
from collections.abc import Mapping
from typing import Any, Protocol

from ...abilities import (
    ActivatedAbility,
    ActivationCondition,
    ActivationConditionKind,
)
from ...activation_usage import (
    ActivationUsageError,
    activation_usage_verdict,
)
from ...external_entry_state_model import PERMANENT_CARD_TYPES
from ...object_query import object_matches_query, object_query_result
from ...permanent_designations import (
    PermanentDesignationError,
    current_class_level,
)


GRAVEYARD_PERMANENT_TYPES_CAPABILITY = "activation.condition.graveyard_distinct_permanent_types"


class ActivationConditionHost(Protocol):
    state: Any

    def _effective_card_data(self, card: Any) -> dict[str, Any]: ...

    def _public_object_query_result(self, card: Any) -> Any: ...

    def _type_parts(
        self, type_line: str
    ) -> tuple[set[str], set[str], set[str]]: ...


def _effective_card_types(
    host: ActivationConditionHost,
    card: Any,
) -> frozenset[str] | None:
    """Return the canonical effective card types or fail closed."""

    try:
        data = host._effective_card_data(card)
    except (AttributeError, KeyError, TypeError, ValueError):
        return None
    if not isinstance(data, Mapping):
        return None
    type_line = data.get("type_line")
    if not isinstance(type_line, str) or not type_line.strip():
        return None
    try:
        parts = host._type_parts(type_line)
    except (AttributeError, TypeError, ValueError):
        return None
    if not isinstance(parts, tuple) or len(parts) != 3:
        return None
    card_types = parts[0]
    if not isinstance(card_types, (set, frozenset)) or any(
        not isinstance(value, str) or not value.strip()
        for value in card_types
    ):
        return None
    return frozenset(value.casefold() for value in card_types)


def _public_query_count(
    host: ActivationConditionHost,
    seat: str,
    condition: ActivationCondition,
) -> int | None:
    query = condition.query
    if query is None:
        return None
    zone = query.zones[0]
    try:
        object_ids = tuple(host.state.players[seat].zones[zone])
    except (AttributeError, KeyError, TypeError):
        return None
    if zone == "hand":
        return len(object_ids)
    count = 0
    for object_id in object_ids:
        try:
            card = host.state.cards[object_id]
            if zone == "battlefield" and (
                card.controller != seat or card.phased_out
            ):
                continue
            effective = host._effective_card_data(card)
            type_parts = host._type_parts(
                str(effective.get("type_line") or "")
            )
            attached = host.state.cards.get(card.attached_to or "")
            row = object_query_result(
                card,
                effective,
                type_parts=type_parts,
                known_to_actor=True,
                attached_to_ref=(
                    attached.ref if attached is not None else None
                ),
            )
        except (AttributeError, KeyError, TypeError, ValueError):
            return None
        if object_matches_query(row, query):
            count += 1
    return count


def _same_named_land_condition_status(host: ActivationConditionHost, seat: str) -> tuple[str, str | None]:
    counts: Counter[str] = Counter()
    try:
        for object_id in host.state.players[seat].zones["battlefield"]:
            permanent = host.state.cards[object_id]
            if permanent.controller != seat or permanent.phased_out:
                continue
            row = host._public_object_query_result(permanent)
            if "land" in row.types:
                counts.update({name.casefold() for name in row.public_rules_names})
    except (AttributeError, KeyError, TypeError, ValueError):
        return "unresolved", "unavailable_public_land_names"
    if max(counts.values(), default=0) >= 3:
        return "payable", None
    return "unavailable", "requires_three_lands_with_same_name"


def _charge_counter_status(source):
    from ...counter_snapshot import permanent_counter_snapshot

    if source is None or source.zone != "battlefield":
        return "unresolved", "activation_source_required"
    try:
        count = permanent_counter_snapshot(source.counters).get("charge", 0)
    except ValueError:
        return "unresolved", "unknown_charge_counter_count"
    return ("unavailable", "requires_no_charge_counters") if count else ("payable", None)


def _graveyard_distinct_types_status(host, seat, condition):
    permanent_only = condition.kind is ActivationConditionKind.GRAVEYARD_DISTINCT_PERMANENT_TYPES
    card_types: set[str] = set()
    for object_id in host.state.players[seat].zones["graveyard"]:
        if permanent_only and host.state.cards[object_id].object_kind != "card":
            continue
        object_types = _effective_card_types(host, object_id)
        if object_types is None:
            return "unresolved", "malformed_effective_type_line"
        card_types.update(object_types)
    if permanent_only:
        card_types.intersection_update(PERMANENT_CARD_TYPES)
    if len(card_types) >= int(condition.minimum or 0):
        return "payable", None
    return "unavailable", ("requires_distinct_graveyard_permanent_types" if permanent_only else "requires_delirium")


def _typed_condition_status(
    host: ActivationConditionHost,
    seat: str,
    condition: ActivationCondition,
    source: Any | None,
) -> tuple[str, str | None]:
    kind = condition.kind
    if kind is ActivationConditionKind.CONTROLS_THREE_SAME_NAMED_LANDS:
        return _same_named_land_condition_status(host, seat)
    if kind is ActivationConditionKind.FIXED_PUBLIC_STATE:
        from .public_state_conditions import activation_public_state_status
        return activation_public_state_status(host,seat,source,condition)
    if kind in {ActivationConditionKind.CONTROLLER_CAST_INSTANT_SORCERY_THIS_TURN,ActivationConditionKind.OPPONENT_LOST_LIFE_THIS_TURN}:
        from .turn_event_conditions import activation_turn_event_status
        return activation_turn_event_status(host,seat,kind)
    if kind is ActivationConditionKind.SOURCE_ATTACKED_THIS_TURN:
        from .source_attack import source_attack_condition_status
        return source_attack_condition_status(host,source)
    if kind is ActivationConditionKind.SOURCE_NO_CHARGE_COUNTERS:
        return _charge_counter_status(source)
    if kind is ActivationConditionKind.SOURCE_ATTACHED_TO_CREATURE:
        target = host.state.cards.get(getattr(source, 'attached_to', None))
        attached = (source is not None and source.zone == 'battlefield'
            and target is not None and target.zone == 'battlefield'
            and source.object_id in target.attachments
            and 'creature' in (_effective_card_types(host, target) or ()))
        return ('payable', None) if attached else ('unavailable', 'requires_attached_to_creature')
    if kind is ActivationConditionKind.CONTROLLER_HAS_CITYS_BLESSING:
        from ...city_blessing_model import player_has_citys_blessing
        return ('payable',None) if player_has_citys_blessing(host.state.players[seat]) else ('unavailable','requires_citys_blessing')
    if kind is ActivationConditionKind.CONTROLLERS_TURN:
        return (
            ("payable", None)
            if host.state.active_player == seat
            else ("unavailable", "only_during_your_turn")
        )
    if kind is ActivationConditionKind.END_OF_COMBAT_STEP:
        from ...native_rules import native

        permits = getattr(native, "activation_end_combat_step_permitted", None)
        if permits is None:
            return "unresolved", "native_end_combat_activation_unavailable"
        if not permits(host.state.phase, host.state.step):
            return "unavailable", "only_during_end_of_combat"
        return "payable", None
    if kind in {ActivationConditionKind.CONTROLLERS_UPKEEP, ActivationConditionKind.ANY_UPKEEP}:
        from ...native_rules import native

        if native.activation_upkeep_permitted(
            kind.value, host.state.phase, host.state.step, host.state.active_player == seat,
        ):
            return "payable", None
        reason = "only_during_upkeep" if kind is ActivationConditionKind.ANY_UPKEEP else "only_during_your_upkeep"
        return "unavailable", reason
    if kind is ActivationConditionKind.CONTROLLERS_TURN_BEFORE_ATTACKERS:
        from ...extra_combat_model import first_combat_phase_holds

        state = host.state
        opening = (state.phase, state.step) == ("combat", "beginning_combat")
        before_attackers = state.phase == "beginning" or (state.phase, state.step) == ("precombat_main", "main") or opening
        history = getattr(state, "turn_history", None)
        # A bare before-attackers restriction uses the first combat. Historical
        # games without combat counts retain their original timing behavior.
        if before_attackers and history is not None and history.combat_phase_history_version is not None:
            before_attackers = history.turn_sequence == state.turn_sequence and (
                first_combat_phase_holds(state) if opening else
                type(history.combat_phases_begun) is int and history.combat_phases_begun == 0
            )
        return (
            ("payable", None)
            if host.state.active_player == seat and before_attackers
            else ("unavailable", "only_before_attackers_are_declared")
        )
    if kind is ActivationConditionKind.NOT_CONTROLLERS_TURN:
        return (
            ("unavailable", "only_during_another_players_turn")
            if host.state.active_player == seat
            else ("payable", None)
        )
    if kind is ActivationConditionKind.RED_NONCOMBAT_FOUR:
        from ...damage_turn_history import red_noncombat_damage
        amount = red_noncombat_damage(host.state, seat)
        if amount is None:
            return "unresolved", "damage_history_unavailable"
        return ("payable", None) if amount >= 4 else ("unavailable", "requires_four_red_noncombat_damage")
    if kind is ActivationConditionKind.TOKEN_CREATED_THIS_TURN:
        from ...turn_history import committed_token_count

        created = committed_token_count(host.state, seat)
        if created is None:
            return "unresolved", "token_creation_history_unavailable"
        return (
            ("payable", None)
            if created > 0
            else ("unavailable", "requires_token_created_this_turn")
        )
    if kind is ActivationConditionKind.CONTROLS_TYPE:
        controlled = 0
        for object_id in host.state.players[seat].zones["battlefield"]:
            permanent = host.state.cards[object_id]
            if permanent.controller != seat or permanent.phased_out:
                continue
            card_types = _effective_card_types(host, permanent)
            if card_types is None:
                return "unresolved", "malformed_effective_type_line"
            if condition.card_type in card_types:
                controlled += 1
        required = int(condition.minimum or 0)
        return (
            ("payable", None)
            if controlled >= required
            else (
                "unavailable",
                f"requires_{required}_{condition.card_type}s",
            )
        )
    if kind in {
        ActivationConditionKind.GRAVEYARD_DISTINCT_TYPES,
        ActivationConditionKind.GRAVEYARD_DISTINCT_PERMANENT_TYPES,
    }:
        return _graveyard_distinct_types_status(host, seat, condition)
    if kind is ActivationConditionKind.PUBLIC_QUERY_COUNT:
        count = _public_query_count(host, seat, condition)
        if count is None:
            return "unresolved", "malformed_public_activation_query"
        minimum = int(condition.minimum or 0)
        maximum = condition.maximum
        return (
            ("payable", None)
            if count >= minimum and (maximum is None or count <= maximum)
            else ("unavailable", "requires_public_activation_query")
        )
    if kind is ActivationConditionKind.CLASS_LEVEL_EQUALS:
        if source is None:
            return "unresolved", "activation_source_required"
        try:
            level = current_class_level(source)
        except PermanentDesignationError:
            return "unresolved", "malformed_class_level"
        required = int(condition.minimum or 0)
        return (
            ("payable", None)
            if level == required
            else ("unavailable", f"requires_class_level_{required}")
        )
    return "unresolved", "unresolved_activation_condition"


def activation_condition_status(
    host: ActivationConditionHost,
    seat: str,
    ability: ActivatedAbility,
    source: Any | None = None,
) -> tuple[str, str | None]:
    """Evaluate closed predicates and usage limits without Oracle text reads."""

    if ability.activation_limit is not None:
        if source is None:
            return "unresolved", "activation_source_required"
        try:
            from ..boast_allowance import maximum_boast_activations

            usage = activation_usage_verdict(
                source,
                ability_id=ability.ability_id,
                limit=ability.activation_limit,
                turn_sequence=host.state.turn_sequence,
                maximum=maximum_boast_activations(host, seat, ability, source),
            )
        except ActivationUsageError:
            return "unresolved", "malformed_activation_usage"
        if not usage.available:
            return "unavailable", usage.reason
    for condition in ability.activation_conditions:
        status, reason = _typed_condition_status(
            host, seat, condition, source
        )
        if status != "payable":
            return status, reason
    return "payable", None


__all__ = ["ActivationConditionHost", "activation_condition_status"]
