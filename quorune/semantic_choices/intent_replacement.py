from __future__ import annotations

from dataclasses import replace
from typing import Any, Mapping, Sequence

from ..bounded_hand_cast_model import ResolveBoundedHandCastIntent, validate_bounded_hand_cast_identity
from ..cipher_model import EncodeCipherIntent, validate_cipher_intent_identity
from ..discard_result_model import DiscardWholeHandsResultIntent, decode_discard_result_identity
from ..discover_model import (
    DiscoverCastIntent,
    DiscoverCleanupIntent,
    decode_discover_cast_identity,
    decode_discover_cleanup_identity,
)
from ..drawing.captured_hand import ResolveCapturedDrawCastIntent, validate_captured_draw_cast_identity
from ..fixed_top_exile import ResolvingExileLandPlayIntent, validate_resolving_land_play_identity
from ..hand_library_redraw_model import HandLibraryRedrawIntent
from ..incubate_model import IncubateIntent, decode_incubate_intent_identity
from ..replacement.immutable import FrozenMap, thaw_value
from ..resolving_cast_budget_model import (
    ResolveBudgetedCastIntent,
    validate_intent_identity as validate_budgeted_cast_identity,
)
from ..rules.graveyard_copy_cast_model import ExileGraveyardCopiesIntent, decode_exile_graveyard_copies_identity
from ..rules.named_card_copy import SettleNamedCardCopyIntent, validate_settlement_identity
from ..rules.opponent_blight import OPPONENT_BLIGHT_BATCH_KIND, OpponentBlightBatchIntent
from ..rules.qualified_library_cast import ResolveQualifiedLibraryCastIntent, validate_qualified_library_cast_identity
from ..rules.ripple_resolution_model import (
    ResolveRippleCastIntent,
    validate_ripple_bottom_identity,
    validate_ripple_cast_identity,
)
from ..rules.shared_type_library_play_model import (
    ResolvingSharedTypeLibraryPlayIntent,
    validate_shared_type_play_identity,
)
from ..rules.time_travel import TimeTravelIntent, validate_time_identity
from ..semantic_runtime import (
    CreateTokenIntent,
    LifeChangeIntent,
    LibrarySelectionIntent,
    MoveObjectsSimultaneouslyIntent,
    PlaceCounterBatchIntent,
    PlaceCountersIntent,
    PlaceCountersOnSetIntent,
    PlaceCountersOnTargetsIntent,
    PlacePlayerCountersIntent,
    ProliferateIntent,
    SurveilLibraryIntent,
    ZoneMoveIntent,
)
from ..semantic_runtime.champion_intent import (
    CHAMPION_INTENT_TYPES,
    ChampionExileIntent,
    ReturnLinkedAbilityExileIntent,
    decode_champion_intent_identity,
)
from ..semantic_runtime.counter_movement_intent import (
    COUNTER_MOVEMENT_INTENT_TYPES,
    CounterMovementIntent,
    decode_counter_distribution_identity,
    decode_counter_movement_identity,
)
from ..semantic_runtime.counted_sacrifice_token_intent import (
    COUNTED_SACRIFICE_QUANTITY_INTENT_KIND,
    COUNTED_SACRIFICE_TOKEN_INTENT_KIND,
    validate_counted_sacrifice_quantity_identity,
    validate_counted_sacrifice_token_identity,
)
from ..semantic_runtime.exploit_intent import validate_exploit_identity
from ..semantic_runtime.graveyard_exile_result_intent import validate_graveyard_exile_life_result_identity
from ..semantic_runtime.life_batch_intent import LifeLossBatchIntent
from ..semantic_runtime.life_gain_cost_intent import LifeGainCostBatchIntent
from ..semantic_runtime.targeted_power_sacrifice_life_intent import validate_targeted_power_sacrifice_life_identity
from ..targeted_graveyard_cast_model import GraveyardCastIntent, decode_graveyard_cast_identity
from .destruction_intent_identity import DESTRUCTION_INTENT_TYPES, validate_destruction_intent_identity
from .intent_replacement_counter_validators import (
    _validate_counter_batch_intent_identity,
    _validate_counter_set_intent_identity,
    _validate_counter_target_set_intent_identity,
    _validate_create_token_intent_identity,
    _validate_library_selection_intent_identity,
    _validate_player_counter_intent_identity,
    _validate_proliferate_intent_identity,
    _validate_surveil_intent_identity,
)
from .intent_replacement_identity import (
    _COUNTER_BATCH_ENTRY_FIELDS,
    _COUNTER_BATCH_INTENT_FIELDS,
    _COUNTER_INTENT_FIELDS,
    _COUNTER_SET_INTENT_FIELDS,
    _COUNTER_TARGET_SET_INTENT_FIELDS,
    _CREATE_TOKEN_FIELDS,
    _CREATE_TOKEN_FIELDS_V1,
    _CREATE_TOKEN_FIELDS_V3,
    _CREATE_TOKEN_FIELDS_V4,
    _CREATE_TOKEN_FIELDS_V5,
    _CREATE_TOKEN_FIELDS_V6,
    _CREATE_TOKEN_FIELDS_V7,
    _LIBRARY_SELECTION_ARRANGEMENT_FIELDS,
    _LIBRARY_SELECTION_FIELDS,
    _LIFE_CHANGE_FIELDS,
    _PLAYER_COUNTER_INTENT_FIELDS,
    _PROLIFERATE_FIELDS,
    _PROLIFERATE_SUBJECT_FIELDS,
    _REASON_FIELD,
    _SIMULTANEOUS_MOVE_FIELDS,
    _SIMULTANEOUS_MOVE_TRANSITION_FIELDS,
    _ZONE_MOVE_EFFECT_ENTRY_FIELDS,
    _ZONE_MOVE_FIELDS,
    _counter_batch_intent_identity,
    _create_token_intent_identity,
    _library_selection_intent_identity,
    _life_intent_identity,
    _resolving_cast_intent_identity,
    counter_intent_identity,
    semantic_intent_identity,
    validate_counter_intent_identity,
)
from .intent_replacement_move_validators import (
    _string_sequence,
    _validate_enchantment_entry_identity,
    _validate_life_change_intent_identity,
    _validate_simultaneous_move_intent_identity,
    _validate_zone_move_intent_identity,
)
from .linked_resolution_intents import (
    LINKED_RESOLUTION_INTENT_TYPES,
    LinkedResolutionIntent,
    linked_resolution_intent_decoder,
)
from .model import SemanticChoiceError


def validate_semantic_intent_identity(
    kind: str,
    value: Mapping[str, Any],
) -> dict[str, Any]:
    if kind in (COUNTED_SACRIFICE_TOKEN_INTENT_KIND, COUNTED_SACRIFICE_QUANTITY_INTENT_KIND):
        decoder = (validate_counted_sacrifice_token_identity if kind == COUNTED_SACRIFICE_TOKEN_INTENT_KIND
                   else validate_counted_sacrifice_quantity_identity)
        try:
            return decoder(value)
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
    if kind == OPPONENT_BLIGHT_BATCH_KIND:
        try:
            return OpponentBlightBatchIntent.from_identity(value).identity()
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
    if kind == "targeted_power_sacrifice_life":
        try:
            return validate_targeted_power_sacrifice_life_identity(value)
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
    if kind == 'graveyard_exile_life_result':
        try:return validate_graveyard_exile_life_result_identity(value)
        except (TypeError, ValueError) as exc:raise SemanticChoiceError(str(exc)) from exc
    if decoder := linked_resolution_intent_decoder(kind):
        return decoder(value)
    if kind == 'targeted_graveyard_cast':
        try:return decode_graveyard_cast_identity(value)
        except (TypeError,ValueError) as exc:raise SemanticChoiceError(str(exc)) from exc
    if kind == 'exile_graveyard_copies':
        try:return decode_exile_graveyard_copies_identity(value)
        except (TypeError,ValueError) as exc:raise SemanticChoiceError(str(exc)) from exc
    if kind == "settle_distinct_named_copy":
        try:
            return validate_settlement_identity(value)
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
    if kind == 'resolving_qualified_library_cast':
        try:
            return validate_qualified_library_cast_identity(value)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
    if kind == 'resolving_shared_type_library_play':
        try: return validate_shared_type_play_identity(value)
        except (TypeError, ValueError) as exc: raise SemanticChoiceError(str(exc)) from exc
    if kind == 'resolving_exile_land_play':
        try:return validate_resolving_land_play_identity(value)
        except (TypeError, ValueError) as exc:raise SemanticChoiceError(str(exc)) from exc
    if kind=='ripple_cast':
        try:return validate_ripple_cast_identity(value)
        except (TypeError,ValueError) as exc:raise SemanticChoiceError(str(exc)) from exc
    if kind=='ripple_bottom':
        try:return validate_ripple_bottom_identity(value)
        except (TypeError,ValueError) as exc:raise SemanticChoiceError(str(exc)) from exc
    if kind == 'resolving_budgeted_cast':
        try:return validate_budgeted_cast_identity(value)
        except (TypeError, ValueError) as exc:raise SemanticChoiceError(str(exc)) from exc
    if kind == 'resolving_bounded_hand_cast':
        try:return validate_bounded_hand_cast_identity(value)
        except (TypeError, ValueError) as exc:raise SemanticChoiceError(str(exc)) from exc
    if kind == 'resolving_captured_draw_cast':
        try:
            return validate_captured_draw_cast_identity(value)
        except (ValueError, TypeError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
    if kind=='discover_cast':
        try:return decode_discover_cast_identity(value)
        except (TypeError,ValueError) as exc:raise SemanticChoiceError(str(exc)) from exc
    if kind=='discover_cleanup':
        try:return decode_discover_cleanup_identity(value)
        except (TypeError,ValueError) as exc:raise SemanticChoiceError(str(exc)) from exc
    if kind == 'incubate':
        try:return decode_incubate_intent_identity(value)
        except (TypeError,ValueError) as exc:raise SemanticChoiceError(str(exc)) from exc
    if kind == 'discard_hand_result':
        try:return decode_discard_result_identity(value)
        except (ValueError, TypeError) as exc:raise SemanticChoiceError(str(exc)) from exc
    if kind == 'hand_library_redraw':
        try:return HandLibraryRedrawIntent.from_identity(value).identity()
        except (ValueError, TypeError) as exc:raise SemanticChoiceError(str(exc)) from exc
    if kind == 'cipher_encode':
        try:return validate_cipher_intent_identity(value)
        except (ValueError, TypeError) as exc:raise SemanticChoiceError(str(exc)) from exc
    if kind in {'champion_exile', 'champion_return'}:
        try:return decode_champion_intent_identity(kind, value)
        except (TypeError, ValueError) as exc:raise SemanticChoiceError(str(exc)) from exc
    if kind=='exploit_sacrifice':
        try:return validate_exploit_identity(value)
        except ValueError as exc:raise SemanticChoiceError(str(exc)) from exc
    if kind in {"destroy_permanent", "destroy_permanent_set", "destroy_permanent_targets"}:
        return validate_destruction_intent_identity(kind, value)
    if kind=='life_gain_cost_batch':
        if not isinstance(value,Mapping) or set(value)!={'actor','players','amount','reason','source_ref'} or not isinstance(value['players'],(list,tuple)):
            raise SemanticChoiceError('Life-gain cost batch continuation identity is malformed')
        try:return LifeGainCostBatchIntent(value['actor'],tuple(value['players']),value['amount'],value['reason'],value['source_ref']).identity()
        except (TypeError,ValueError) as exc:raise SemanticChoiceError(str(exc)) from exc
    if kind=='life_loss_batch':
        if not isinstance(value,Mapping) or set(value)!={'actor','players','amount','reason','source_ref'} or not isinstance(value['players'],(list,tuple)):
            raise SemanticChoiceError('Life loss batch continuation identity is malformed')
        try:return LifeLossBatchIntent(value['actor'],tuple(value['players']),value['amount'],value['reason'],value['source_ref']).identity()
        except (TypeError,ValueError) as exc:raise SemanticChoiceError(str(exc)) from exc
    if kind == "life_change":
        return _validate_life_change_intent_identity(value)
    if kind == "place_counters":
        return validate_counter_intent_identity(value)
    if kind in {"move_counters", "distribute_source_counters"}:
        try:
            decoder = decode_counter_movement_identity if kind == "move_counters" else decode_counter_distribution_identity
            return decoder(value)
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
    if kind == "place_counter_batch":
        return _validate_counter_batch_intent_identity(value)
    if kind == "place_counters_on_set":
        return _validate_counter_set_intent_identity(value)
    if kind == "place_counters_on_targets":
        return _validate_counter_target_set_intent_identity(value)
    if kind == "place_player_counters":
        return _validate_player_counter_intent_identity(value)
    if kind == "time_travel":
        return validate_time_identity(value)
    if kind == "proliferate":
        return _validate_proliferate_intent_identity(value)
    if kind == "create_token":
        return _validate_create_token_intent_identity(value)
    if kind == "surveil_library":
        return _validate_surveil_intent_identity(value)
    if kind == "library_selection":
        return _validate_library_selection_intent_identity(value)
    return _validate_zone_change_continuation(kind, value)


def _validate_zone_change_continuation(
    kind: str,
    value: Mapping[str, Any],
) -> dict[str, Any]:
    """Validate specialized zone changes before accepting a plain zone move."""
    from ..semantic_runtime.opponent_land_prefix_intent import INTENT_KIND, OpponentLandPrefixMoveIntent

    if kind == INTENT_KIND:
        try:
            return OpponentLandPrefixMoveIntent.from_identity(value).identity()
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
    if kind in {"move_objects_simultaneously", "graveyard_library_cost_batch"}:
        return _validate_simultaneous_move_intent_identity(value, kind=kind)
    if kind == "delayed_bottom_draw":
        from .zone_move_identity import validate_delayed_bottom_identity

        try:
            return validate_delayed_bottom_identity(value, _validate_zone_move_intent_identity)
        except (ValueError, KeyError, TypeError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
    if kind == "library_assimilation":
        from ..semantic_runtime.borg_return_intent import validate_library_assimilation_identity

        try:
            return validate_library_assimilation_identity(value)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticChoiceError("Invalid library assimilation continuation") from exc
    if kind == "borg_assimilation_return":
        from ..semantic_runtime.borg_return_intent import validate_borg_return_identity

        return validate_borg_return_identity(value, _validate_zone_move_intent_identity)
    if kind == "artifact_entry_return":
        result = _validate_enchantment_entry_identity(value)
        if result["new_controller"] != result["actor"] or result["required_types"] != ["creature"]:
            raise SemanticChoiceError("Artifact return lost its creature or controller")
        return result
    if kind == "enchantment_entry_return":
        return _validate_enchantment_entry_identity(value)
    if kind != "zone_move":
        raise SemanticChoiceError("Unknown semantic intent continuation kind")
    return _validate_zone_move_intent_identity(value)


def with_replacement_selections(
    intent: Any,
    selections: Sequence[str | FrozenMap | Mapping[str, Any]],
) -> (
    DiscoverCastIntent
    | ResolvingExileLandPlayIntent
    | ResolvingSharedTypeLibraryPlayIntent
    | ResolveQualifiedLibraryCastIntent
    | SettleNamedCardCopyIntent
    | ResolveCapturedDrawCastIntent
    | ResolveBoundedHandCastIntent
    | ResolveBudgetedCastIntent
    | ResolveRippleCastIntent
    | GraveyardCastIntent
    | LinkedResolutionIntent
    | ExileGraveyardCopiesIntent
    | DiscoverCleanupIntent
    | IncubateIntent
    | PlaceCountersIntent
    | CounterMovementIntent
    | LifeChangeIntent
    | OpponentBlightBatchIntent
    | PlaceCounterBatchIntent
    | PlaceCountersOnSetIntent
    | PlaceCountersOnTargetsIntent
    | PlacePlayerCountersIntent
    | TimeTravelIntent
    | ProliferateIntent
    | CreateTokenIntent
    | SurveilLibraryIntent
    | LibrarySelectionIntent
    | ZoneMoveIntent
    | MoveObjectsSimultaneouslyIntent
    | ChampionExileIntent
    | ReturnLinkedAbilityExileIntent
):
    if not isinstance(
        intent,
        (
            *DESTRUCTION_INTENT_TYPES,
            *CHAMPION_INTENT_TYPES,
            DiscoverCastIntent,
            ResolvingExileLandPlayIntent,
            ResolvingSharedTypeLibraryPlayIntent,
            ResolveQualifiedLibraryCastIntent,
            SettleNamedCardCopyIntent,
            ResolveCapturedDrawCastIntent,
            ResolveBoundedHandCastIntent,
            ResolveBudgetedCastIntent,
            ResolveRippleCastIntent,
            GraveyardCastIntent,
            *LINKED_RESOLUTION_INTENT_TYPES,
            ExileGraveyardCopiesIntent,
            DiscoverCleanupIntent,
            IncubateIntent,
            EncodeCipherIntent,
            DiscardWholeHandsResultIntent,
            HandLibraryRedrawIntent,
            PlaceCountersIntent,
            LifeChangeIntent,
            LifeLossBatchIntent,
            LifeGainCostBatchIntent,
            *COUNTER_MOVEMENT_INTENT_TYPES,
            OpponentBlightBatchIntent,
            PlaceCounterBatchIntent,
            PlaceCountersOnSetIntent,
            PlaceCountersOnTargetsIntent,
            PlacePlayerCountersIntent,
            TimeTravelIntent,
            ProliferateIntent,
            CreateTokenIntent,
            SurveilLibraryIntent,
            LibrarySelectionIntent,
            ZoneMoveIntent,
            MoveObjectsSimultaneouslyIntent,
        ),
    ):
        raise SemanticChoiceError(
            "Semantic replacement continuation no longer names a supported intent"
        )
    return replace(intent, replacement_selections=tuple(selections))


def serialized_replacement_selections(
    selections: Sequence[str | FrozenMap | Mapping[str, Any]],
) -> list[str | dict[str, Any]]:
    return [
        value if isinstance(value, str) else thaw_value(value)
        for value in selections
    ]

# Top-level assignments preserve static AST exports for capability resolution.
from .intent_replacement_identity import (
    semantic_intent_identity as _cap_export_semantic_intent_identity,
    validate_counter_intent_identity as _cap_export_validate_counter_intent_identity,
)
semantic_intent_identity = _cap_export_semantic_intent_identity
validate_counter_intent_identity = _cap_export_validate_counter_intent_identity

