from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

from ..hideaway_model import uses_hideaway_selection, validate_hideaway_selection
from ..library_battlefield_model import (
    BUDGETED_NONLAND_ENTRY_VERSION,
    LAND_COUNT_CREATURE_ENTRY_VERSION,
    LIBRARY_REVEALED_ENTRY_FOLLOWUP_VERSION,
    PRIVATE_CREATURE_ENTRY_COUNTER_VERSION,
    PUBLIC_REVEALED_LAND_GRAVEYARD_VERSION,
    REVEALED_CREATURE_AND_LAND_ENTRY_VERSION,
)
from ..linked_library_imprint_model import (
    uses_library_imprint_selection,
    validate_library_imprint_selection,
)
from ..object_predicate import ObjectQueryError, ObjectQuerySpec
from ..private_opponent_library_cast_model import (
    uses_private_opponent_library_cast_selection,
    validate_private_opponent_library_cast_selection,
)
from ..rules.blocked_damage_cast import (
    represents_window,
    window_dependencies,
    window_predicate,
)
from ..rules.library_play_partition import (
    uses_private_hand_bottom_exile,
    validate_private_hand_bottom_exile,
)
from ..rules.library_selection_capability_shapes import (
    CHOSEN_TYPE_LIBRARY_SELECTION_VERSION,
    DOUBLE_FACED_LIBRARY_CARD,
    FIXED_UP_TO_TWO_HAND_SELECTION_VERSION,
    PRIVATE_ONE_HAND_ORDERED_BOTTOM_VERSION,
    REVEALED_SELECTION_RANDOM_BOTTOM_VERSIONS,
    REVEALED_TO_HAND_RANDOM_BOTTOM_VERSION,
    TOP_RANDOM_BOTTOM_VERSIONS,
    is_private_land_or_double_faced_selection,
    private_one_hand_ordered_bottom_shape,
    uses_double_faced_library_predicate,
    validate_chosen_type_library_selection,
    validate_fixed_top_random_bottom_selection,
    validate_fixed_up_to_two_hand_selection,
    validate_revealed_to_hand_random_bottom_selection,
    validate_revealed_top_random_bottom_selection,
)
from ..rules.revealed_legendary_graveyard_treasure import (
    LEGENDARY_QUERY,
    TREASURE_FIELD,
    validate_revealed_legendary_treasure_effect,
)
from .context import SemanticChoiceContext
from .model import SemanticChoiceError

_EFFECT_FIELDS = {
    "op",
    "player",
    "look_count",
    "public_reveal",
    "selected_reveal",
    "selection_policy",
    "minimum",
    "maximum",
    "predicate_groups",
    "remainder_destination",
    "remainder_order",
}

LibrarySelectionPredicate = ObjectQuerySpec | Literal["double_faced_card"]


def _specs(value: Any) -> tuple[tuple[ObjectQuerySpec, ...], ...]:
    if not isinstance(value, (list, tuple)):
        raise SemanticChoiceError(
            "Library selection predicate groups must be an array"
        )
    groups: list[tuple[ObjectQuerySpec, ...]] = []
    try:
        for raw_group in value:
            if not isinstance(raw_group, (list, tuple)) or not raw_group:
                raise SemanticChoiceError(
                    "Library selection predicate groups must be nonempty"
                )
            groups.append(
                tuple(ObjectQuerySpec.from_dict(raw) for raw in raw_group)
            )
    except (ObjectQueryError, TypeError, ValueError) as exc:
        raise SemanticChoiceError(
            "Library selection predicates are malformed"
        ) from exc
    return tuple(groups)


def ordinary_selection_predicates(
    effect: Mapping[str, Any],
    context: SemanticChoiceContext,
    *,
    operation: str,
) -> tuple[tuple[ObjectQuerySpec, ...], ...]:
    version_two = type(effect.get('schema_version')) is int and effect.get('schema_version') == 2
    if type(effect.get('schema_version')) is int and effect.get('schema_version') in (
        3, LIBRARY_REVEALED_ENTRY_FOLLOWUP_VERSION, LAND_COUNT_CREATURE_ENTRY_VERSION,
        PUBLIC_REVEALED_LAND_GRAVEYARD_VERSION,
        REVEALED_CREATURE_AND_LAND_ENTRY_VERSION,
        PRIVATE_CREATURE_ENTRY_COUNTER_VERSION,
        BUDGETED_NONLAND_ENTRY_VERSION,
    ):
        from ..library_battlefield_model import validate_library_battlefield_effect, fixed_selection_without_entry_fields
        try:
            validate_library_battlefield_effect(effect)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        effect = fixed_selection_without_entry_fields(effect)
    expected = _EFFECT_FIELDS | {'schema_version', 'selected_destination'} if version_two else _EFFECT_FIELDS
    if (set(effect) != expected or version_two and (effect.get('selected_destination') != 'library_top'
            or effect.get('remainder_destination') != 'exile' or effect.get('selection_policy') != 'up_to_any'
            or type(effect.get('minimum')) is not int or effect['minimum'] != 0
            or type(effect.get('maximum')) is not int or effect['maximum'] != 1
            or effect.get('remainder_order') != 'chosen' or effect.get('public_reveal') is not False
            or effect.get('selected_reveal') is not False) or effect.get('selection_policy') == 'up_to_any' and not version_two):
        raise SemanticChoiceError(
            "Fixed library selection effects have a closed field set"
        )
    if (
        effect.get("op") != operation
        or effect.get("player") != context.actor
        or context.stack_controller != context.actor
        or type(effect.get("look_count")) is not int
        or effect["look_count"] <= 0
        or type(effect.get("minimum")) is not int
        or type(effect.get("maximum")) is not int
        or effect["minimum"] < 0
        or effect["maximum"] <= 0
        or effect["minimum"] > effect["maximum"]
        or effect["maximum"] > effect["look_count"]
        or type(effect.get("public_reveal")) is not bool
        or type(effect.get("selected_reveal")) is not bool
        or effect.get("selection_policy")
        not in {
            "fixed_any",
            "up_to_matching",
            "all_matching",
            "optional_slots",
            "up_to_any",
        }
        or effect.get("remainder_destination")
        not in ({'exile'} if version_two else {"graveyard", "library_bottom"})
        or effect.get("remainder_order") not in {"chosen", "random"}
    ):
        raise SemanticChoiceError(
            "Fixed library selection effect is malformed"
        )
    groups = _specs(effect["predicate_groups"])
    policy = effect["selection_policy"]
    if (
        (policy in {"fixed_any", 'up_to_any'} and groups)
        or (
            policy in {"up_to_matching", "all_matching"}
            and len(groups) != 1
        )
        or (
            policy == "optional_slots"
            and len(groups) != effect["maximum"]
        )
    ):
        raise SemanticChoiceError(
            "Fixed library selection policy and predicates disagree"
        )
    return groups


def validate_fixed_library_selection_effect(
    effect: Mapping[str, Any],
    context: SemanticChoiceContext,
    *,
    operation: str,
) -> tuple[tuple[LibrarySelectionPredicate, ...], ...]:
    from ..rules.library_selection_capability_shapes import private_hand_top_shape
    if private_hand_top_shape(effect, player=context.actor):
        if context.stack_controller != context.actor:
            raise SemanticChoiceError("The private partition belongs to its resolving controller")
        return ()
    if uses_double_faced_library_predicate(effect):
        if (context.stack_controller != context.actor
                or not is_private_land_or_double_faced_selection(effect, player=context.actor)):
            raise SemanticChoiceError("The double-faced selection requires the original private library instruction")
        land = ObjectQuerySpec.from_dict(effect["predicate_groups"][0][0])
        return ((land, DOUBLE_FACED_LIBRARY_CARD),)
    if uses_private_hand_bottom_exile(effect):
        if context.stack_controller != context.actor:
            raise SemanticChoiceError("The private partition belongs to its resolving controller")
        try:
            validate_private_hand_bottom_exile(effect, player=context.actor)
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        return ()
    if represents_window(effect):
        if context.stack_controller != context.actor:
            raise SemanticChoiceError("The private damage window belongs to its resolving controller")
        try:
            window_dependencies(effect, actor=context.actor)
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        return ((window_predicate(),),)
    if uses_hideaway_selection(effect):
        if context.stack_controller != context.actor:
            raise SemanticChoiceError("Hideaway belongs to the controller of the resolving trigger")
        try:
            validate_hideaway_selection(effect, player=context.actor)
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        return ()
    if uses_private_opponent_library_cast_selection(effect):
        player = effect.get("player")
        if context.stack_controller != context.actor or player == context.actor or player not in context.query.active_seats:
            raise SemanticChoiceError("Private opponent library selection needs its resolving controller and opponent")
        try:
            validate_private_opponent_library_cast_selection(effect, player=player)
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        return ()
    if uses_library_imprint_selection(effect):
        if context.stack_controller != context.actor:
            raise SemanticChoiceError("Private library imprint belongs to its resolving controller")
        try:
            validate_library_imprint_selection(effect, player=context.actor)
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        return ()
    if effect.get("schema_version") == CHOSEN_TYPE_LIBRARY_SELECTION_VERSION:
        if context.stack_controller != context.actor:
            raise SemanticChoiceError("Chosen-type library selection requires its resolving controller")
        try:
            query = validate_chosen_type_library_selection(effect, actor=context.actor)
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        return ((query,),) if query is not None else ((),)
    if effect.get("schema_version") == FIXED_UP_TO_TWO_HAND_SELECTION_VERSION:
        if context.stack_controller != context.actor:
            raise SemanticChoiceError("The private hand selection requires its resolving controller")
        try:
            validate_fixed_up_to_two_hand_selection(effect, player=context.actor)
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        return ()
    if effect.get("schema_version") in REVEALED_SELECTION_RANDOM_BOTTOM_VERSIONS:
        if context.stack_controller != context.actor:
            raise SemanticChoiceError("The revealed choice belongs to the resolving controller")
        try:
            if effect["schema_version"] == REVEALED_TO_HAND_RANDOM_BOTTOM_VERSION:
                return (validate_revealed_to_hand_random_bottom_selection(effect, player=context.actor),)
            return ((validate_revealed_top_random_bottom_selection(effect, player=context.actor),),)
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
    if effect.get("schema_version") in TOP_RANDOM_BOTTOM_VERSIONS:
        if context.stack_controller != context.actor:
            raise SemanticChoiceError("The private top selection requires its resolving controller")
        try:
            validate_fixed_top_random_bottom_selection(effect, player=context.actor)
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        return ()
    if (type(effect.get("schema_version")) is int
            and effect["schema_version"] == PRIVATE_ONE_HAND_ORDERED_BOTTOM_VERSION):
        if (context.stack_controller != context.actor
                or not private_one_hand_ordered_bottom_shape(effect, player=context.actor)):
            raise SemanticChoiceError("The private hand and bottom partition is malformed")
        return ()
    if TREASURE_FIELD in effect:
        if context.stack_controller != context.actor:
            raise SemanticChoiceError("The revealed legendary choice belongs to the resolving controller")
        try:
            validate_revealed_legendary_treasure_effect(effect, player=context.actor)
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        return ((LEGENDARY_QUERY,),)
    return ordinary_selection_predicates(effect, context, operation=operation)
