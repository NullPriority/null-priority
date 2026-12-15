from __future__ import annotations

from ..announced_counter_allocation import BOUND_COUNTER_SHARES, validate_bound_counter_shares
from ..rules.opponent_blight import OPPONENT_BLIGHT_BATCH_KIND, OpponentBlightBatchIntent
from ..bounded_hand_cast_model import ResolveBoundedHandCastIntent, validate_bounded_hand_cast_identity
from ..resolving_cast_budget_model import ResolveBudgetedCastIntent, validate_intent_identity as validate_budgeted_cast_identity
from ..rules.ripple_resolution_model import (ResolveRippleCastIntent,RippleBottomIntent,
    validate_ripple_cast_identity,validate_ripple_bottom_identity)
from ..semantic_runtime.life_batch_intent import LifeLossBatchIntent
from ..semantic_runtime.life_gain_cost_intent import LifeGainCostBatchIntent
from ..incubate_model import IncubateIntent,decode_incubate_intent_identity
from ..discover_model import DiscoverCastIntent,DiscoverCleanupIntent,decode_discover_cast_identity,decode_discover_cleanup_identity
from ..fixed_top_exile import ResolvingExileLandPlayIntent, validate_resolving_land_play_identity
from ..rules.shared_type_library_play_model import (
    ResolvingSharedTypeLibraryPlayIntent, validate_shared_type_play_identity,
)
from ..rules.qualified_library_cast import ResolveQualifiedLibraryCastIntent, validate_qualified_library_cast_identity
from ..rules.named_card_copy import SettleNamedCardCopyIntent, validate_settlement_identity
from ..drawing.captured_hand import ResolveCapturedDrawCastIntent, validate_captured_draw_cast_identity
from ..targeted_graveyard_cast_model import GraveyardCastIntent, decode_graveyard_cast_identity
from .linked_resolution_intents import (
    LINKED_RESOLUTION_INTENT_TYPES, LinkedResolutionIntent, linked_resolution_intent_decoder,
    linked_resolution_intent_identity,
)
from ..rules.graveyard_copy_cast_model import ExileGraveyardCopiesIntent, decode_exile_graveyard_copies_identity
from ..cipher_model import EncodeCipherIntent, cipher_intent_identity, validate_cipher_intent_identity
from ..discard_result_model import DiscardWholeHandsResultIntent, decode_discard_result_identity
from ..hand_library_redraw_model import HandLibraryRedrawIntent
from ..semantic_runtime.counter_movement_intent import (
    COUNTER_MOVEMENT_INTENT_TYPES, CounterMovementIntent, DistributeSourceCountersIntent,
    decode_counter_distribution_identity, decode_counter_movement_identity,
)
from ..semantic_runtime.exploit_intent import ExploitSacrificeIntent,validate_exploit_identity
from ..semantic_runtime.graveyard_exile_result_intent import (
    GraveyardExileLifeResultIntent, validate_graveyard_exile_life_result_identity,
)
from ..semantic_runtime.counted_sacrifice_token_intent import (
    COUNTED_SACRIFICE_TOKEN_INTENT_KIND, COUNTED_SACRIFICE_QUANTITY_INTENT_KIND,
    CountedSacrificeTokenIntent, CountedSacrificeQuantityIntent,
    validate_counted_sacrifice_token_identity, validate_counted_sacrifice_quantity_identity,
)
from ..semantic_runtime.targeted_power_sacrifice_life_intent import (
    TargetedPowerSacrificeLifeIntent, validate_targeted_power_sacrifice_life_identity,
)
from ..semantic_runtime.champion_intent import (
    CHAMPION_INTENT_TYPES, ChampionExileIntent, ReturnLinkedAbilityExileIntent,
    champion_intent_identity, decode_champion_intent_identity,
)

from dataclasses import replace
from typing import Any, Mapping, Sequence

from ..affected_permanents import (
    AffectedPermanentSetError,
    AffectedPermanentSetSpec,
)
from ..entry_counter_model import EntryCounterError, EffectEntryCounter
from ..library_battlefield_model import LIBRARY_SHUFFLE_REMAINDER, RevealedCreatureEntryFollowup
from ..library_order_model import LibraryArrivalOrder
from ..replacement.immutable import FrozenMap, thaw_value
from ..semantic_runtime import (
    CounterPlacementAmount,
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
    ProliferateSubject,
    SurveilLibraryIntent,
    ZoneMoveIntent,
)
from ..semantic_runtime.zone_move_intent import simultaneous_move_intent_identity
from .surveil_intent_identity import (
    surveil_intent_identity as _surveil_intent_identity, validate_surveil_intent_identity,
)
from ..rules.library_selection import (
    LibrarySelectionArrangement,
    LibrarySelectionError,
    LibrarySelectionObjectIdentity,
)
from ..zone_trigger_events import ZoneTransitionKind
from .model import SemanticChoiceError
from .destruction_intent_identity import DESTRUCTION_INTENT_TYPES, destruction_intent_identity, validate_destruction_intent_identity


_REASON_FIELD = "reason"
_COUNTER_INTENT_FIELDS = {
    "actor",
    "object_refs",
    "counter_name",
    "amount",
    _REASON_FIELD,
    "source_ref",
}
_COUNTER_BATCH_INTENT_FIELDS = {
    "actor",
    "object_ref",
    "placements",
    _REASON_FIELD,
    "source_ref",
}
_COUNTER_BATCH_ENTRY_FIELDS = {"counter", "amount"}
_COUNTER_SET_INTENT_FIELDS = {
    "actor",
    "spec",
    "counter_name",
    "amount",
    _REASON_FIELD,
    "source_ref",
}
_COUNTER_TARGET_SET_INTENT_FIELDS = {
    "actor",
    "object_refs",
    "maximum_targets",
    "counter_name",
    "amount",
    _REASON_FIELD,
    "source_ref",
}
_PLAYER_COUNTER_INTENT_FIELDS = {
    "actor",
    "player_ids",
    "counter_name",
    "amount",
    _REASON_FIELD,
    "source_ref",
}
_ZONE_MOVE_FIELDS = {
    "actor",
    "object_ref",
    "expected_zones",
    "destination",
    _REASON_FIELD,
    "required_types",
    "owned_only",
    "controlled_only",
    "new_controller",
    "tapped_policy",
    "semantic_events",
    "optional_if_missing",
}
_ZONE_MOVE_EFFECT_ENTRY_FIELDS = _ZONE_MOVE_FIELDS | {
    "expected_zone_change_counter",
    "effect_entry_counters",
}
_SIMULTANEOUS_MOVE_FIELDS = {
    "actor",
    "object_refs",
    "expected_zones",
    "destination",
    _REASON_FIELD,
    "owned_only",
    "controlled_only",
}
_SIMULTANEOUS_MOVE_TRANSITION_FIELDS = _SIMULTANEOUS_MOVE_FIELDS | {
    "transition_kind"
}
_PROLIFERATE_FIELDS = {
    "actor",
    "subjects",
    _REASON_FIELD,
    "source_ref",
}
_PROLIFERATE_SUBJECT_FIELDS = {
    "subject_kind",
    "subject_id",
    "ref",
    "counter_names",
    "logical_object_id",
}
_CREATE_TOKEN_FIELDS_V1 = {
    "actor",
    "controller",
    "name",
    "quantity",
    _REASON_FIELD,
    "characteristics",
    "copy_of",
    "temporary_keywords",
    "sacrifice_at_end_step",
    "sacrifice_on_controller_end_step",
}
_CREATE_TOKEN_FIELDS = _CREATE_TOKEN_FIELDS_V1 | {
    "tapped",
    "attacking_assignments",
}
_CREATE_TOKEN_FIELDS_V3 = _CREATE_TOKEN_FIELDS | {
    "exile_at_end_of_combat"
}
_CREATE_TOKEN_FIELDS_V4 = _CREATE_TOKEN_FIELDS_V3 | {"copy_snapshot"}
_CREATE_TOKEN_FIELDS_V5 = _CREATE_TOKEN_FIELDS | {"attacking_groups"}
_CREATE_TOKEN_FIELDS_V6 = _CREATE_TOKEN_FIELDS_V3 | {"attacking_groups"}
_CREATE_TOKEN_FIELDS_V7 = _CREATE_TOKEN_FIELDS_V4 | {"attacking_groups"}
_LIFE_CHANGE_FIELDS = {
    "actor",
    "player",
    "amount",
    _REASON_FIELD,
    "source_ref",
}
_LIBRARY_SELECTION_FIELDS = {
    "actor",
    "player",
    "arrangement",
    _REASON_FIELD,
    "source_stack_ref",
    "looked_are_public",
    "selected_are_public",
}
_LIBRARY_SELECTION_ARRANGEMENT_FIELDS = {
    "looked",
    "selected_refs",
    "remainder_refs",
    "remainder_destination",
    "remainder_order",
}


def counter_intent_identity(intent: PlaceCountersIntent) -> dict[str, Any]:
    if not isinstance(intent, PlaceCountersIntent):
        raise SemanticChoiceError(
            "Counter continuation requires a typed placement intent"
        )
    return {
        "actor": intent.actor,
        "object_refs": list(intent.object_refs),
        "counter_name": intent.counter_name,
        "amount": intent.amount,
        _REASON_FIELD: intent.reason,
        "source_ref": intent.source_ref,
        **({"effect_generated": False} if not intent.effect_generated else {}),
        **({"ordered_cost_version": 2} if intent.ordered_cost_version == 2 else {}),
    }


def validate_counter_intent_identity(value: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise SemanticChoiceError("Counter intent identity must be an object")
    actual = set(value)
    ordered = (actual == _COUNTER_INTENT_FIELDS | {"effect_generated", "ordered_cost_version"}
        and value["effect_generated"] is False and type(value["ordered_cost_version"]) is int
        and value["ordered_cost_version"] == 2 and type(value["amount"]) is int and value["amount"] == 1)
    cost = ordered or actual == _COUNTER_INTENT_FIELDS | {"effect_generated"} and value["effect_generated"] is False
    if actual != _COUNTER_INTENT_FIELDS and not cost:
        missing = sorted(_COUNTER_INTENT_FIELDS - actual)
        unknown = sorted(actual - _COUNTER_INTENT_FIELDS)
        details = [
            *(f"missing {name}" for name in missing),
            *(f"unknown {name}" for name in unknown),
        ]
        raise SemanticChoiceError(
            "Counter intent identity fields: " + "; ".join(details)
        )
    actor = value["actor"]
    refs = value["object_refs"]
    name = value["counter_name"]
    amount = value["amount"]
    reason = value[_REASON_FIELD]
    source = value["source_ref"]
    from ..counter_names import ALL_COUNTER_AMOUNTS
    all_kinds=type(amount) is str and amount==ALL_COUNTER_AMOUNTS and name is None
    if (
        not isinstance(actor, str)
        or not actor
        or not isinstance(refs, (list, tuple))
        or not refs
        or any(not isinstance(ref, str) or not ref for ref in refs)
        or not ordered and len(refs) != len(set(refs))
        or (not all_kinds and (not isinstance(name,str) or not name or type(amount) is not int or amount<0))
        or not isinstance(reason, str)
        or (source is not None and (not isinstance(source, str) or not source))
    ):
        raise SemanticChoiceError("Counter intent identity is malformed")
    return {
        "actor": actor,
        "object_refs": list(refs),
        "counter_name": name,
        "amount": amount,
        _REASON_FIELD: reason,
        "source_ref": source,
        **({"effect_generated": False} if cost else {}),
        **({"ordered_cost_version": 2} if ordered else {}),
    }


def _library_selection_intent_identity(
    intent: LibrarySelectionIntent,
) -> tuple[str, dict[str, Any]]:
    return (
        "library_selection",
        {
            "actor": intent.actor,
            "player": intent.player,
            "arrangement": {
                "looked": [
                    identity.to_dict()
                    for identity in intent.arrangement.looked
                ],
                "selected_refs": list(intent.arrangement.selected_refs),
                "remainder_refs": list(intent.arrangement.remainder_refs),
                "remainder_destination": (
                    intent.arrangement.remainder_destination
                ),
                "remainder_order": intent.arrangement.remainder_order,
                **({'selected_destination':intent.arrangement.selected_destination} if intent.arrangement.selected_destination!='hand' else {}),
                **({'entry_tapped':intent.arrangement.entry_tapped} if intent.arrangement.selected_destination=='battlefield' else {}),
                **({"entry_followup": intent.arrangement.entry_followup.to_dict()} if intent.arrangement.entry_followup is not None else {}),
                **({"silver_exile": True} if intent.arrangement.silver_exile else {}),
                **({"searched_pair": True} if intent.arrangement.searched_pair else {}),
            },
            _REASON_FIELD: intent.reason,
            "source_stack_ref": intent.source_stack_ref,
            "looked_are_public": intent.looked_are_public,
            "selected_are_public": intent.selected_are_public,
            **({"require_graveyard_order": True} if intent.require_graveyard_order else {}),
            **({"graveyard_orders": intent.graveyard_orders.to_dict()} if intent.graveyard_orders is not None else {}),
            **({"committed_graveyard_treasure": True} if intent.committed_graveyard_treasure else {}),
        },
    )


def _create_token_intent_identity(
    intent: CreateTokenIntent,
) -> dict[str, Any]:
    identity = {
        "actor": intent.actor,
        "controller": intent.controller,
        "name": intent.name,
        "quantity": intent.quantity,
        _REASON_FIELD: intent.reason,
        "characteristics": thaw_value(intent.characteristics),
        "copy_of": intent.copy_of,
        "temporary_keywords": list(intent.temporary_keywords),
        "tapped": intent.tapped,
        "attacking_assignments": list(intent.attacking_assignments),
        "sacrifice_at_end_step": intent.sacrifice_at_end_step,
        "sacrifice_on_controller_end_step": (
            intent.sacrifice_on_controller_end_step
        ),
    }
    if intent.exile_at_end_of_combat:
        identity["exile_at_end_of_combat"] = True
    if intent.copy_snapshot is not None:
        identity["copy_snapshot"] = thaw_value(intent.copy_snapshot)
    if intent.attacking_groups:
        identity["attacking_groups"] = list(intent.attacking_groups)
    if intent.token_cleanup is not None:
        identity['token_cleanup'] = intent.token_cleanup.to_dict()
    return identity


def _resolving_cast_intent_identity(intent: Any) -> tuple[str, dict[str, Any]] | None:
    if isinstance(intent,ResolveRippleCastIntent):return 'ripple_cast',intent.identity()
    if isinstance(intent,RippleBottomIntent):return 'ripple_bottom',intent.identity()
    if isinstance(intent, ResolveBoundedHandCastIntent):return "resolving_bounded_hand_cast", intent.identity()
    if isinstance(intent, ResolveBudgetedCastIntent):return "resolving_budgeted_cast", intent.identity()
    if isinstance(intent,DiscoverCastIntent):return 'discover_cast',intent.identity()
    if isinstance(intent, ResolvingExileLandPlayIntent):return 'resolving_exile_land_play', intent.identity()
    if isinstance(intent, ResolvingSharedTypeLibraryPlayIntent):
        return 'resolving_shared_type_library_play', intent.identity()
    if isinstance(intent, SettleNamedCardCopyIntent):
        return "settle_distinct_named_copy", intent.identity()
    if isinstance(intent, ResolveQualifiedLibraryCastIntent):
        return 'resolving_qualified_library_cast', intent.identity()
    if isinstance(intent, ResolveCapturedDrawCastIntent):return 'resolving_captured_draw_cast', intent.identity()
    if isinstance(intent,GraveyardCastIntent):return 'targeted_graveyard_cast',intent.identity()
    return linked_resolution_intent_identity(intent)


def _life_intent_identity(intent: Any) -> tuple[str, dict[str, Any]] | None:
    """Keep fixed-life and repeated-cost identities in one closed codec family."""
    if isinstance(intent,LifeGainCostBatchIntent):return 'life_gain_cost_batch',intent.identity()
    if isinstance(intent,LifeLossBatchIntent):return 'life_loss_batch',intent.identity()
    if isinstance(intent, LifeChangeIntent):
        return (
            "life_change",
            {
                "actor": intent.actor,
                "player": intent.player,
                "amount": intent.amount,
                _REASON_FIELD: intent.reason,
                "source_ref": intent.source_ref,
            },
        )
    return None


def _counter_batch_intent_identity(intent: PlaceCounterBatchIntent) -> dict[str, Any]:
    value = {
        "actor": intent.actor,
        "object_ref": intent.object_ref,
        "placements": [
            {"counter": row.counter_name, "amount": row.amount} for row in intent.placements
        ],
        _REASON_FIELD: intent.reason,
        "source_ref": intent.source_ref,
    }
    if intent.paired_source_ref is not None:
        value["paired_source"] = {"schema_version": 1, "ref": intent.paired_source_ref}
    if intent.recipient_identity is not None:
        value["recipient_identity"] = intent.recipient_identity
        if intent.source_departure:
            value["source_departure"] = True
    if intent.graveyard_cost:
        value["graveyard_cost"] = True
    return value


def semantic_intent_identity(intent: Any) -> tuple[str, dict[str, Any]]:
    """Return the closed identity of a replacement-capable typed intent."""
    if life_identity := _life_intent_identity(intent):
        return life_identity

    if isinstance(intent,IncubateIntent):return 'incubate',intent.identity()
    if isinstance(intent,DiscoverCleanupIntent):return 'discover_cleanup',intent.identity()
    if cast_identity := _resolving_cast_intent_identity(intent):
        return cast_identity
    if isinstance(intent,ExileGraveyardCopiesIntent):return 'exile_graveyard_copies',intent.identity()
    if isinstance(intent, EncodeCipherIntent):return 'cipher_encode', cipher_intent_identity(intent)
    if isinstance(intent, DiscardWholeHandsResultIntent):return 'discard_hand_result', intent.identity()
    if isinstance(intent, HandLibraryRedrawIntent):return 'hand_library_redraw', intent.identity()
    if isinstance(intent,ExploitSacrificeIntent):return 'exploit_sacrifice',intent.identity()
    if isinstance(intent,GraveyardExileLifeResultIntent):return 'graveyard_exile_life_result',intent.identity()
    if isinstance(intent, CountedSacrificeTokenIntent):
        return COUNTED_SACRIFICE_TOKEN_INTENT_KIND, intent.identity()
    if isinstance(intent, CountedSacrificeQuantityIntent):
        return COUNTED_SACRIFICE_QUANTITY_INTENT_KIND, intent.identity()
    if isinstance(intent, TargetedPowerSacrificeLifeIntent):
        return "targeted_power_sacrifice_life", intent.identity()
    if isinstance(intent, CHAMPION_INTENT_TYPES):return champion_intent_identity(intent)
    if isinstance(intent, DESTRUCTION_INTENT_TYPES):
        return destruction_intent_identity(intent)

    if isinstance(intent, PlaceCountersIntent):
        return "place_counters", counter_intent_identity(intent)
    if isinstance(intent, DistributeSourceCountersIntent):
        return "distribute_source_counters", intent.identity()
    if isinstance(intent, COUNTER_MOVEMENT_INTENT_TYPES):
        return "move_counters", intent.identity()
    if isinstance(intent, OpponentBlightBatchIntent):
        return OPPONENT_BLIGHT_BATCH_KIND, intent.identity()
    if isinstance(intent, PlaceCounterBatchIntent):
        return "place_counter_batch", _counter_batch_intent_identity(intent)
    if isinstance(intent, PlaceCountersOnSetIntent):
        return (
            "place_counters_on_set",
            {
                "actor": intent.actor,
                "spec": intent.spec.to_dict(),
                "counter_name": intent.counter_name,
                "amount": intent.amount,
                _REASON_FIELD: intent.reason,
                "source_ref": intent.source_ref,
            },
        )
    if isinstance(intent, PlaceCountersOnTargetsIntent):
        return (
            "place_counters_on_targets",
            {
                "actor": intent.actor,
                "object_refs": list(intent.object_refs),
                "maximum_targets": intent.maximum_targets,
                "counter_name": intent.counter_name,
                "amount": intent.amount,
                _REASON_FIELD: intent.reason,
                "source_ref": intent.source_ref,
                **({BOUND_COUNTER_SHARES: dict(intent.target_shares)} if intent.target_shares is not None else {}),
                **({"resolution_allocation_version": intent.resolution_allocation_version}
                   if intent.resolution_allocation_version is not None else {}),
            },
        )
    if isinstance(intent, PlacePlayerCountersIntent):
        return (
            "place_player_counters",
            {
                "actor": intent.actor,
                "player_ids": list(intent.player_ids),
                "counter_name": intent.counter_name,
                "amount": intent.amount,
                _REASON_FIELD: intent.reason,
                "source_ref": intent.source_ref,
            },
        )
    if isinstance(intent, ProliferateIntent):
        return (
            "proliferate",
            {
                "actor": intent.actor,
                "subjects": [
                    {
                        "subject_kind": subject.subject_kind,
                        "subject_id": subject.subject_id,
                        "ref": subject.ref,
                        "counter_names": list(subject.counter_names),
                        "logical_object_id": subject.logical_object_id,
                    }
                    for subject in intent.subjects
                ],
                _REASON_FIELD: intent.reason,
                "source_ref": intent.source_ref,
                **({"choose_phase_out": True} if intent.choose_phase_out else {}),
            },
        )
    if isinstance(intent, CreateTokenIntent):
        return "create_token", _create_token_intent_identity(intent)
    if isinstance(intent, ZoneMoveIntent):
        identity = {
            "actor": intent.actor,
            "object_ref": intent.object_ref,
            "expected_zones": list(intent.expected_zones),
            "destination": intent.destination,
            _REASON_FIELD: intent.reason,
            "required_types": list(intent.required_types),
            "owned_only": intent.owned_only,
            "controlled_only": intent.controlled_only,
            "new_controller": intent.new_controller,
            "tapped_policy": intent.tapped_policy,
            "semantic_events": intent.semantic_events,
            "optional_if_missing": intent.optional_if_missing,
        }
        if (
            intent.expected_zone_change_counter is not None
            or intent.effect_entry_counters
        ):
            identity.update(
                {
                    "expected_zone_change_counter": (
                        intent.expected_zone_change_counter
                    ),
                    "effect_entry_counters": [
                        counter.to_dict()
                        for counter in intent.effect_entry_counters
                    ],
                }
            )
        if intent.library_face_down_entry:
            identity['cloak_entry' if intent.cloak_entry else 'manifest_entry'] = True
        from ..semantic_runtime.borg_return_intent import BorgReturnIntent
        if isinstance(intent,BorgReturnIntent):
            return "borg_assimilation_return", {**identity,"linked_source":intent.linked_source.to_dict(),"linked_pair":intent.linked_pair,"entry_source_ref":intent.entry_source_ref}
        from ..semantic_runtime.entry_enchantment_return_intent import EntryEnchantmentReturnIntent

        if isinstance(intent, EntryEnchantmentReturnIntent):
            return "enchantment_entry_return", {**identity, "entry_source_ref": intent.entry_source_ref}
        if intent.transformed_entry:
            identity["transformed_entry"] = True
        return "zone_move", identity
    if isinstance(intent, MoveObjectsSimultaneouslyIntent):
        return simultaneous_move_intent_identity(intent)
    if isinstance(intent, SurveilLibraryIntent):
        return _surveil_intent_identity(intent)
    if isinstance(intent, LibrarySelectionIntent):
        return _library_selection_intent_identity(intent)
    raise SemanticChoiceError(
        "Semantic replacement continuation requires a supported typed intent"
    )


def _string_sequence(value: Any, *, field_name: str) -> list[str]:
    if (
        not isinstance(value, (list, tuple))
        or any(type(item) is not str or not item for item in value)
        or len(value) != len(set(value))
    ):
        raise SemanticChoiceError(f"{field_name} must be unique strings")
    return list(value)


def _validate_player_counter_intent_identity(
    value: Mapping[str, Any],
) -> dict[str, Any]:
    from ..counter_names import ALL_COUNTER_AMOUNTS

    if not isinstance(value, Mapping):
        raise SemanticChoiceError(
            "Player counter intent identity must be an object"
        )
    actual = set(value)
    if actual != _PLAYER_COUNTER_INTENT_FIELDS:
        missing = sorted(_PLAYER_COUNTER_INTENT_FIELDS - actual)
        unknown = sorted(actual - _PLAYER_COUNTER_INTENT_FIELDS)
        details = [
            *(f"missing {name}" for name in missing),
            *(f"unknown {name}" for name in unknown),
        ]
        raise SemanticChoiceError(
            "Player counter intent identity fields: " + "; ".join(details)
        )
    actor = value["actor"]
    players = value["player_ids"]
    counter_name = value["counter_name"]
    amount = value["amount"]
    reason = value[_REASON_FIELD]
    source = value["source_ref"]
    if (
        type(actor) is not str
        or not actor
        or not isinstance(players, (list, tuple))
        or not players
        or any(type(player) is not str or not player for player in players)
        or len(players) != len(set(players))
        or type(reason) is not str
        or not reason
        or (source is not None and (type(source) is not str or not source))
    ):
        raise SemanticChoiceError(
            "Player counter intent identity is malformed"
        )
    if amount == ALL_COUNTER_AMOUNTS:
        if counter_name is not None or tuple(players) != (actor,):
            raise SemanticChoiceError("All-kind doubling requires the original controller alone")
    elif type(counter_name) is not str or not counter_name or type(amount) is not int or amount <= 0:
        raise SemanticChoiceError("Player counter intent identity is malformed")
    return {
        "actor": actor,
        "player_ids": list(players),
        "counter_name": counter_name,
        "amount": amount,
        _REASON_FIELD: reason,
        "source_ref": source,
    }


def _validate_counter_set_intent_identity(
    value: Mapping[str, Any],
) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise SemanticChoiceError(
            "Counter-set intent identity must be an object"
        )
    actual = set(value)
    if actual != _COUNTER_SET_INTENT_FIELDS:
        missing = sorted(_COUNTER_SET_INTENT_FIELDS - actual)
        unknown = sorted(actual - _COUNTER_SET_INTENT_FIELDS)
        details = [
            *(f"missing {name}" for name in missing),
            *(f"unknown {name}" for name in unknown),
        ]
        raise SemanticChoiceError(
            "Counter-set intent identity fields: " + "; ".join(details)
        )
    try:
        spec = AffectedPermanentSetSpec.from_dict(value["spec"])
    except (AffectedPermanentSetError, TypeError) as exc:
        raise SemanticChoiceError(
            "Counter-set intent specification is malformed"
        ) from exc
    actor = value["actor"]
    counter_name = value["counter_name"]
    amount = value["amount"]
    reason = value[_REASON_FIELD]
    source = value["source_ref"]
    if (
        type(actor) is not str
        or not actor
        or type(counter_name) is not str
        or not counter_name
        or type(amount) is not int
        or amount <= 0
        or type(reason) is not str
        or not reason
        or (source is not None and (type(source) is not str or not source))
        or (spec.exclude_source and source is None)
    ):
        raise SemanticChoiceError("Counter-set intent identity is malformed")
    return {
        "actor": actor,
        "spec": spec.to_dict(),
        "counter_name": counter_name,
        "amount": amount,
        _REASON_FIELD: reason,
        "source_ref": source,
    }


def _validate_counter_target_set_intent_identity(
    value: Mapping[str, Any],
) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise SemanticChoiceError(
            "Counter-target intent identity must be an object"
        )
    actual = set(value) - {BOUND_COUNTER_SHARES, "resolution_allocation_version"}
    if actual != _COUNTER_TARGET_SET_INTENT_FIELDS:
        missing = sorted(_COUNTER_TARGET_SET_INTENT_FIELDS - actual)
        unknown = sorted(actual - _COUNTER_TARGET_SET_INTENT_FIELDS)
        details = [
            *(f"missing {name}" for name in missing),
            *(f"unknown {name}" for name in unknown),
        ]
        raise SemanticChoiceError(
            "Counter-target intent identity fields: " + "; ".join(details)
        )
    actor = value["actor"]
    refs = value["object_refs"]
    maximum = value["maximum_targets"]
    counter_name = value["counter_name"]
    amount = value["amount"]
    reason = value[_REASON_FIELD]
    source = value["source_ref"]
    if (
        type(actor) is not str
        or not actor
        or not isinstance(refs, (list, tuple))
        or any(type(ref) is not str or not ref for ref in refs)
        or len(refs) != len(set(refs))
        or type(maximum) is not int
        or maximum <= 0
        or len(refs) > maximum
        or type(counter_name) is not str
        or not counter_name
        or (amount != "existing_named_counter_count" and (type(amount) is not int or amount <= 0))
        or type(reason) is not str
        or not reason
        or (source is not None and (type(source) is not str or not source))
    ):
        raise SemanticChoiceError(
            "Counter-target intent identity is malformed"
        )
    result = {}
    allocation_version = value.get("resolution_allocation_version")
    if "resolution_allocation_version" in value:
        if allocation_version is None or BOUND_COUNTER_SHARES not in value:
            raise SemanticChoiceError("A resolution allocation requires a version and sealed shares")
        result["resolution_allocation_version"] = allocation_version
    if BOUND_COUNTER_SHARES in value:
        try:
            shares = validate_bound_counter_shares(
                value[BOUND_COUNTER_SHARES], refs=refs, counter_name=counter_name,
                amount=amount, maximum_targets=maximum,
                resolution_allocation_version=allocation_version,
            )
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        result[BOUND_COUNTER_SHARES] = dict(shares)
    return {
        **result,
        "actor": actor,
        "object_refs": list(refs),
        "maximum_targets": maximum,
        "counter_name": counter_name,
        "amount": amount,
        _REASON_FIELD: reason,
        "source_ref": source,
    }


def _validate_surveil_intent_identity(value: Mapping[str, Any]) -> dict[str, Any]:
    return validate_surveil_intent_identity(value, semantic_intent_identity)


def _validate_library_selection_intent_identity(
    value: Mapping[str, Any],
) -> dict[str, Any]:
    from ..graveyard_arrival_order_model import GraveyardArrivalOrders
    from ..hideaway_model import HIDEAWAY_DESTINATION
    from ..linked_library_imprint_model import LIBRARY_IMPRINT_DESTINATION
    from ..private_opponent_library_cast_model import PRIVATE_OPPONENT_LIBRARY_CAST_DESTINATION
    from ..rules.library_selection import PRIVATE_PARTITION_ROLE_DESTINATIONS

    if (
        not isinstance(value, Mapping)
        or not _LIBRARY_SELECTION_FIELDS <= set(value) <= (
            _LIBRARY_SELECTION_FIELDS | {"require_graveyard_order", "graveyard_orders", "committed_graveyard_treasure"}
        )
        or "require_graveyard_order" in value and value["require_graveyard_order"] is not True
        or "committed_graveyard_treasure" in value and value["committed_graveyard_treasure"] is not True
    ):
        raise SemanticChoiceError(
            "Library selection intent identity fields are malformed"
        )
    raw = value["arrangement"]
    new_entry=isinstance(raw,Mapping) and raw.get('selected_destination')=='battlefield'
    expected_fields=(_LIBRARY_SELECTION_ARRANGEMENT_FIELDS|{'selected_destination','entry_tapped'} if new_entry else
        _LIBRARY_SELECTION_ARRANGEMENT_FIELDS|{'selected_destination'} if isinstance(raw,Mapping) and 'selected_destination' in raw else
        _LIBRARY_SELECTION_ARRANGEMENT_FIELDS)
    if new_entry and raw.get("remainder_destination") == LIBRARY_SHUFFLE_REMAINDER:
        expected_fields = expected_fields | {"entry_followup"}
    if isinstance(raw, Mapping) and raw.get("silver_exile") is True:
        expected_fields = expected_fields | {"silver_exile"}
    if raw.get("searched_pair") is True:
        expected_fields = expected_fields | {"searched_pair"}
    if (
        not isinstance(raw, Mapping)
        or set(raw) != expected_fields
        or 'selected_destination' in raw and raw['selected_destination'] not in {
            'library_top', 'battlefield', LIBRARY_IMPRINT_DESTINATION,
            HIDEAWAY_DESTINATION, PRIVATE_OPPONENT_LIBRARY_CAST_DESTINATION,
            *PRIVATE_PARTITION_ROLE_DESTINATIONS,
        }
        or not isinstance(raw["looked"], (list, tuple))
    ):
        raise SemanticChoiceError(
            "Library selection intent arrangement is malformed"
        )
    try:
        arrangement = LibrarySelectionArrangement(
            looked=tuple(
                LibrarySelectionObjectIdentity.from_dict(identity)
                for identity in raw["looked"]
            ),
            selected_refs=tuple(raw["selected_refs"]),
            remainder_refs=tuple(raw["remainder_refs"]),
            remainder_destination=raw["remainder_destination"],
            remainder_order=raw["remainder_order"],
            selected_destination=raw.get('selected_destination','hand'),
            entry_tapped=raw.get('entry_tapped',False),
            entry_followup=RevealedCreatureEntryFollowup.from_dict(raw["entry_followup"]) if "entry_followup" in raw else None,
            silver_exile=raw.get("silver_exile", False),
            searched_pair=raw.get("searched_pair", False),
        )
        intent = LibrarySelectionIntent(
            actor=value["actor"],
            player=value["player"],
            arrangement=arrangement,
            reason=value[_REASON_FIELD],
            source_stack_ref=value["source_stack_ref"],
            looked_are_public=value["looked_are_public"],
            selected_are_public=value["selected_are_public"],
            require_graveyard_order=value.get("require_graveyard_order", False),
            committed_graveyard_treasure=value.get("committed_graveyard_treasure", False),
            graveyard_orders=GraveyardArrivalOrders.from_dict(value["graveyard_orders"])
            if "graveyard_orders" in value else None,
        )
    except (LibrarySelectionError, TypeError, ValueError) as exc:
        raise SemanticChoiceError(
            "Library selection intent identity is malformed"
        ) from exc
    return semantic_intent_identity(intent)[1]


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
    if kind == "proliferate":
        return _validate_proliferate_intent_identity(value)
    if kind == "create_token":
        return _validate_create_token_intent_identity(value)
    if kind == "surveil_library":
        return _validate_surveil_intent_identity(value)
    if kind == "library_selection":
        return _validate_library_selection_intent_identity(value)
    from ..semantic_runtime.opponent_land_prefix_intent import INTENT_KIND, OpponentLandPrefixMoveIntent

    if kind == INTENT_KIND:
        try:
            return OpponentLandPrefixMoveIntent.from_identity(value).identity()
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
    if kind in {"move_objects_simultaneously", "graveyard_library_cost_batch"}:
        return _validate_simultaneous_move_intent_identity(value, kind=kind)
    if kind == "borg_assimilation_return":
        from ..semantic_runtime.borg_return_intent import validate_borg_return_identity

        return validate_borg_return_identity(value, _validate_zone_move_intent_identity)
    if kind == "enchantment_entry_return":
        return _validate_enchantment_entry_identity(value)
    if kind != "zone_move":
        raise SemanticChoiceError("Unknown semantic intent continuation kind")
    return _validate_zone_move_intent_identity(value)


def _validate_enchantment_entry_identity(value):
    if not isinstance(value, Mapping):
        raise SemanticChoiceError("Enchantment return identity must be an object")
    source = value.get("entry_source_ref")
    fields = {key: child for key, child in value.items() if key != "entry_source_ref"}
    if "transformed_entry" in fields:
        raise SemanticChoiceError("Transformed entry cannot carry an enchantment-setting intent")
    result = _validate_zone_move_intent_identity(fields)
    if (type(source) is not str or not source or source.startswith("$")
            or result["expected_zones"] != ["graveyard"] or result["destination"] != "battlefield"
            or type(result.get("expected_zone_change_counter")) is not int or not result["optional_if_missing"]
            or result["new_controller"] is None or result.get("effect_entry_counters") != []):
        raise SemanticChoiceError("Enchantment return lost its original source or graveyard incarnation")
    return {**result, "entry_source_ref": source}


def _validate_zone_move_intent_identity(value):
    if not isinstance(value, Mapping):
        raise SemanticChoiceError("Zone-move intent identity must be an object")
    manifest_entry = value.get('manifest_entry', False)
    cloak_entry = value.get('cloak_entry', False)
    if (type(manifest_entry) is not bool or type(cloak_entry) is not bool
            or manifest_entry and cloak_entry or 'cloak_entry' in value and not cloak_entry):
        raise SemanticChoiceError('A face-down zone intent requires one valid entry method')
    transformed_entry = value.get("transformed_entry", False)
    if "transformed_entry" in value and transformed_entry is not True:
        raise SemanticChoiceError("Transformed entry must use its canonical intent marker")
    actual = set(value) - {'manifest_entry', 'cloak_entry', 'transformed_entry'}
    if (
        actual != _ZONE_MOVE_FIELDS
        and actual != _ZONE_MOVE_EFFECT_ENTRY_FIELDS
    ):
        expected = (
            _ZONE_MOVE_EFFECT_ENTRY_FIELDS
            if actual.intersection(
                {"expected_zone_change_counter", "effect_entry_counters"}
            )
            else _ZONE_MOVE_FIELDS
        )
        missing = sorted(expected - actual)
        unknown = sorted(actual - expected)
        details = [
            *(f"missing {name}" for name in missing),
            *(f"unknown {name}" for name in unknown),
        ]
        raise SemanticChoiceError(
            "Zone-move intent identity fields: " + "; ".join(details)
        )
    actor = value["actor"]
    object_ref = value["object_ref"]
    destination = value["destination"]
    reason = value[_REASON_FIELD]
    new_controller = value["new_controller"]
    tapped_policy = value["tapped_policy"]
    if any(
        type(item) is not str or not item
        for item in (actor, object_ref, destination, reason)
    ):
        raise SemanticChoiceError("Zone-move intent identity is malformed")
    if new_controller is not None and (
        type(new_controller) is not str or not new_controller
    ):
        raise SemanticChoiceError("Zone-move controller identity is malformed")
    if tapped_policy not in {"preserve", "land_entry", "tapped", "untapped"}:
        raise SemanticChoiceError("Zone-move tapped policy is malformed")
    for field_name in (
        "owned_only",
        "controlled_only",
        "semantic_events",
        "optional_if_missing",
    ):
        if type(value[field_name]) is not bool:
            raise SemanticChoiceError(
                f"Zone-move {field_name} must be a boolean"
            )
    result = {
        "actor": actor,
        "object_ref": object_ref,
        "expected_zones": _string_sequence(
            value["expected_zones"], field_name="expected_zones"
        ),
        "destination": destination,
        _REASON_FIELD: reason,
        "required_types": _string_sequence(
            value["required_types"], field_name="required_types"
        ),
        "owned_only": value["owned_only"],
        "controlled_only": value["controlled_only"],
        "new_controller": new_controller,
        "tapped_policy": tapped_policy,
        "semantic_events": value["semantic_events"],
        "optional_if_missing": value["optional_if_missing"],
    }
    if manifest_entry or cloak_entry:
        from ..manifest import face_down_entry_source_zone

        zones = value["expected_zones"]
        if (len(zones) != 1 or not face_down_entry_source_zone(zones[0], cloaked=cloak_entry)
                or zones[0] == "hand" and value["owned_only"] is not True
                or destination != 'battlefield' or new_controller != actor
                or type(value.get('expected_zone_change_counter')) is not int):
            raise SemanticChoiceError('Face-down intent source and controller binding is malformed')
        result['cloak_entry' if cloak_entry else 'manifest_entry'] = True
    if transformed_entry:
        if (manifest_entry or cloak_entry or value["expected_zones"] != ["graveyard"] or destination != "battlefield"
                or new_controller is None or tapped_policy != "tapped"
                or type(value.get("expected_zone_change_counter")) is not int or value["expected_zone_change_counter"] < 1
                or value.get("effect_entry_counters")):
            raise SemanticChoiceError("Transformed return has an invalid original graveyard identity")
        result["transformed_entry"] = True
    if actual == _ZONE_MOVE_EFFECT_ENTRY_FIELDS:
        incarnation = value["expected_zone_change_counter"]
        if incarnation is not None and (
            type(incarnation) is not int or incarnation < 0
        ):
            raise SemanticChoiceError(
                "Zone-move zone-change counter is malformed"
            )
        raw_counters = value["effect_entry_counters"]
        if not isinstance(raw_counters, (list, tuple)):
            raise SemanticChoiceError(
                "Zone-move effect entry counters must be an array"
            )
        try:
            counters = tuple(
                EffectEntryCounter.from_dict(counter)
                for counter in raw_counters
            )
        except (EntryCounterError, TypeError) as exc:
            raise SemanticChoiceError(
                "Zone-move effect entry counters are malformed"
            ) from exc
        if counters and incarnation is None:
            raise SemanticChoiceError(
                "Effect-generated entry counters require pinned object identity"
            )
        if counters and value["destination"] != "battlefield":
            raise SemanticChoiceError(
                "Effect-generated entry counters require a battlefield move"
            )
        result.update(
            {
                "expected_zone_change_counter": incarnation,
                "effect_entry_counters": [
                    counter.to_dict() for counter in counters
                ],
            }
        )
    return result


def _validate_simultaneous_move_intent_identity(
    value: Mapping[str, Any],
    *, kind: str = "move_objects_simultaneously",
) -> dict[str, Any]:
    if kind == 'graveyard_library_cost_batch':
        from ..semantic_runtime.graveyard_library_cost_intent import GraveyardLibraryCostBatchIntent
        try:return GraveyardLibraryCostBatchIntent.from_identity(value).identity()
        except (TypeError, ValueError, KeyError) as exc:raise SemanticChoiceError(str(exc)) from exc
    from ..discard_effect_origin import DiscardEffectOrigin

    from ..public_zone_moves import PublicBattlefieldController

    from ..semantic_runtime.zone_move_intent import (
        GroupedLibraryLandReturnIntent, MultiownerFrontFaceGraveyardReturnIntent, OpposingHandCreatureExileIntent,
    )

    optional = {"library_order", "discard_effect_origin", "entry_life_payment_refs", "multiowner_graveyard_creature_return",
                "linked_landfall_settlement", "grouped_library_land_return", "opposing_hand_creature_exile"}
    if not isinstance(value, Mapping) or set(value) - optional not in {
        frozenset(_SIMULTANEOUS_MOVE_FIELDS),
        frozenset(_SIMULTANEOUS_MOVE_TRANSITION_FIELDS),
    }:
        raise SemanticChoiceError(
            "Simultaneous-move intent identity fields are malformed"
        )
    try:
        multiowner = "multiowner_graveyard_creature_return" in value
        multiowner_version = value.get("multiowner_graveyard_creature_return")
        if multiowner and (type(multiowner_version) is not int or multiowner_version not in {1, 2}):
            raise ValueError("Malformed multiowner creature return")
        grouped_return = "grouped_library_land_return" in value
        hand_exile = "opposing_hand_creature_exile" in value
        group = value.get("grouped_library_land_return")
        if grouped_return and (not isinstance(group, Mapping) or set(group) != {"schema_version", "graveyard_owner"}
                or type(group["schema_version"]) is not int or group["schema_version"] != 1):
            raise ValueError("Malformed grouped library land return")
        if sum((multiowner, grouped_return, hand_exile, "linked_landfall_settlement" in value)) > 1:
            raise ValueError("A move cannot carry multiple specialized movement authorities")
        from ..semantic_runtime.linked_landfall_settlement_intent import linked_landfall_intent_fields
        if grouped_return:
            owner, extra = GroupedLibraryLandReturnIntent, {"graveyard_owner": group["graveyard_owner"]}
        elif hand_exile:
            owner, extra = OpposingHandCreatureExileIntent, {"receipt": FrozenMap(value["opposing_hand_creature_exile"])}
        elif multiowner:
            owner, extra = MultiownerFrontFaceGraveyardReturnIntent, {}
        else:
            owner, extra = linked_landfall_intent_fields(value)
        intent = owner(
            **extra,
            actor=value["actor"],
            object_refs=tuple(value["object_refs"]),
            expected_zones=tuple(value["expected_zones"]),
            destination=value["destination"],
            reason=value[_REASON_FIELD],
            owned_only=value["owned_only"],
            controlled_only=value["controlled_only"],
            transition_kind=ZoneTransitionKind(
                value.get("transition_kind", ZoneTransitionKind.ORDINARY.value)
            ),
            library_order=LibraryArrivalOrder.from_dict(value["library_order"]) if "library_order" in value else None,
            discard_effect_origin=DiscardEffectOrigin.from_dict(value["discard_effect_origin"]) if "discard_effect_origin" in value else None,
            battlefield_controller=(PublicBattlefieldController.OWNER if multiowner_version == 1
                else PublicBattlefieldController.ACTOR
                if multiowner or grouped_return or "entry_life_payment_refs" in value else None),
            battlefield_tapped=grouped_return,
            entry_life_payment_refs=tuple(value.get("entry_life_payment_refs", ())),
        )
    except (TypeError, ValueError) as exc:
        raise SemanticChoiceError(
            "Simultaneous-move intent identity is malformed"
        ) from exc
    canonical = semantic_intent_identity(intent)[1]
    if "entry_life_payment_refs" in value and canonical.get("entry_life_payment_refs") != value["entry_life_payment_refs"]:
        raise SemanticChoiceError("Simultaneous-move entry-payment identity is not canonical")
    return canonical


def _validate_life_change_intent_identity(
    value: Mapping[str, Any],
) -> dict[str, Any]:
    if not isinstance(value, Mapping) or set(value) != _LIFE_CHANGE_FIELDS:
        raise SemanticChoiceError(
            "Life-change intent identity fields are malformed"
        )
    actor = value["actor"]
    player = value["player"]
    amount = value["amount"]
    reason = value[_REASON_FIELD]
    source = value["source_ref"]
    if (
        any(
            type(item) is not str or not item
            for item in (actor, player, reason)
        )
        or type(amount) is not int
        or (source is not None and (type(source) is not str or not source))
    ):
        raise SemanticChoiceError("Life-change intent identity is malformed")
    return {
        "actor": actor,
        "player": player,
        "amount": amount,
        _REASON_FIELD: reason,
        "source_ref": source,
    }


def _validate_counter_batch_intent_identity(
    value: Mapping[str, Any],
) -> dict[str, Any]:
    optional = {"paired_source", "recipient_identity", "source_departure", "graveyard_cost"}
    if not isinstance(value, Mapping) or set(value) - optional != _COUNTER_BATCH_INTENT_FIELDS:
        raise SemanticChoiceError("Counter batch intent identity fields are malformed")
    if "graveyard_cost" in value and value["graveyard_cost"] is not True:
        raise SemanticChoiceError("Graveyard-cost counter batch requires its exact scope")
    if "source_departure" in value and (value["source_departure"] is not True or "recipient_identity" not in value):
        raise SemanticChoiceError(
            "Counter batch intent identity fields are malformed"
        )
    paired_source = None
    if "paired_source" in value:
        binding = value["paired_source"]
        if (not isinstance(binding, Mapping) or set(binding) != {"schema_version", "ref"}
                or type(binding["schema_version"]) is not int or binding["schema_version"] != 1
                or type(binding["ref"]) is not str or not binding["ref"]):
            raise SemanticChoiceError("Paired counter batch source identity is malformed")
        paired_source = binding["ref"]
    if "recipient_identity" in value and (type(value["recipient_identity"]) is not str or not value["recipient_identity"]):
        raise SemanticChoiceError("Counter batch recipient identity must be nonempty")
    raw_placements = value["placements"]
    if not isinstance(raw_placements, (list, tuple)):
        raise SemanticChoiceError(
            "Counter batch intent placements must be an array"
        )
    try:
        placements = tuple(
            CounterPlacementAmount(
                counter_name=raw["counter"],
                amount=raw["amount"],
            )
            for raw in raw_placements
            if isinstance(raw, Mapping)
            and set(raw) == _COUNTER_BATCH_ENTRY_FIELDS
        )
        if len(placements) != len(raw_placements):
            raise ValueError("Malformed counter batch entry")
        intent = PlaceCounterBatchIntent(
            actor=value["actor"],
            object_ref=value["object_ref"],
            placements=placements,
            reason=value[_REASON_FIELD],
            source_ref=value["source_ref"],
            paired_source_ref=paired_source,
            recipient_identity=value.get("recipient_identity"),
            source_departure=value.get("source_departure", False),
            graveyard_cost=value.get("graveyard_cost", False),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise SemanticChoiceError(
            "Counter batch intent identity is malformed"
        ) from exc
    return _counter_batch_intent_identity(intent)


def _validate_proliferate_intent_identity(
    value: Mapping[str, Any],
) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise SemanticChoiceError(
            "Proliferate intent identity must be an object"
        )
    actual = set(value)
    expected = _PROLIFERATE_FIELDS | ({"choose_phase_out"} if "choose_phase_out" in value else set())
    if actual != expected:
        missing = sorted(expected - actual)
        unknown = sorted(actual - expected)
        details = [
            *(f"missing {name}" for name in missing),
            *(f"unknown {name}" for name in unknown),
        ]
        raise SemanticChoiceError(
            "Proliferate intent identity fields: " + "; ".join(details)
        )
    if "choose_phase_out" in value and value["choose_phase_out"] is not True:
        raise SemanticChoiceError("An absent Proliferate phase-out choice must be omitted")
    actor = value["actor"]
    reason = value[_REASON_FIELD]
    source = value["source_ref"]
    raw_subjects = value["subjects"]
    if (
        type(actor) is not str
        or not actor
        or type(reason) is not str
        or not reason
        or (source is not None and (type(source) is not str or not source))
        or not isinstance(raw_subjects, (list, tuple))
    ):
        raise SemanticChoiceError("Proliferate intent identity is malformed")
    subjects: list[dict[str, Any]] = []
    identities: set[tuple[str, str]] = set()
    for raw in raw_subjects:
        if not isinstance(raw, Mapping) or set(raw) != _PROLIFERATE_SUBJECT_FIELDS:
            raise SemanticChoiceError(
                "Proliferate subject identity fields are malformed"
            )
        raw_names = raw["counter_names"]
        if not isinstance(raw_names, (list, tuple)):
            raise SemanticChoiceError(
                "Proliferate counter identity must be a sequence"
            )
        try:
            subject = ProliferateSubject(
                subject_kind=raw["subject_kind"],
                subject_id=raw["subject_id"],
                ref=raw["ref"],
                counter_names=tuple(raw_names),
                logical_object_id=raw["logical_object_id"],
            )
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(
                "Proliferate subject identity is malformed"
            ) from exc
        identity = (subject.subject_kind, subject.subject_id)
        if identity in identities:
            raise SemanticChoiceError(
                "Proliferate subject identities must be unique"
            )
        identities.add(identity)
        subjects.append(
            {
                "subject_kind": subject.subject_kind,
                "subject_id": subject.subject_id,
                "ref": subject.ref,
                "counter_names": list(subject.counter_names),
                "logical_object_id": subject.logical_object_id,
            }
        )
    return {
        "actor": actor,
        "subjects": subjects,
        _REASON_FIELD: reason,
        "source_ref": source,
        **({"choose_phase_out": True} if "choose_phase_out" in value else {}),
    }


def _validate_create_token_intent_identity(
    value: Mapping[str, Any],
) -> dict[str, Any]:
    plan = None
    if isinstance(value, Mapping) and 'token_cleanup' in value:
        from ..created_token_cleanup import CreatedTokenCleanupPlan
        try:
            plan = CreatedTokenCleanupPlan.from_dict(value['token_cleanup'])
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticChoiceError('Token cleanup intent identity is malformed') from exc
        value = {key: child for key, child in value.items() if key != 'token_cleanup'}
    if not isinstance(value, Mapping) or set(value) not in {
        frozenset(_CREATE_TOKEN_FIELDS_V1),
        frozenset(_CREATE_TOKEN_FIELDS),
        frozenset(_CREATE_TOKEN_FIELDS_V3),
        frozenset(_CREATE_TOKEN_FIELDS_V4),
        frozenset(_CREATE_TOKEN_FIELDS_V5),
        frozenset(_CREATE_TOKEN_FIELDS_V6),
        frozenset(_CREATE_TOKEN_FIELDS_V7),
    }:
        raise SemanticChoiceError(
            "Token-creation intent identity fields are malformed"
        )
    characteristics = value["characteristics"]
    temporary_keywords = value["temporary_keywords"]
    attacking_assignments = value.get("attacking_assignments", ())
    attacking_groups = value.get("attacking_groups", ())
    if not isinstance(characteristics, Mapping) or not isinstance(
        temporary_keywords, (list, tuple)
    ) or not isinstance(attacking_assignments, (list, tuple)) or not isinstance(
        attacking_groups, (list, tuple)
    ):
        raise SemanticChoiceError(
            "Token-creation intent identity is malformed"
        )
    try:
        intent = CreateTokenIntent(
            actor=value["actor"],
            controller=value["controller"],
            name=value["name"],
            quantity=value["quantity"],
            reason=value[_REASON_FIELD],
            characteristics=FrozenMap(characteristics),
            copy_of=value["copy_of"],
            copy_snapshot=(
                FrozenMap(value["copy_snapshot"])
                if isinstance(value.get("copy_snapshot"), Mapping)
                else None
            ),
            temporary_keywords=tuple(temporary_keywords),
            tapped=value.get("tapped", False),
            attacking_assignments=tuple(attacking_assignments),
            attacking_groups=tuple(attacking_groups),
            sacrifice_at_end_step=value["sacrifice_at_end_step"],
            sacrifice_on_controller_end_step=(
                value["sacrifice_on_controller_end_step"]
            ),
            exile_at_end_of_combat=value.get(
                "exile_at_end_of_combat", False
            ),
            token_cleanup=plan,
        )
    except (TypeError, ValueError) as exc:
        raise SemanticChoiceError(
            "Token-creation intent identity is malformed"
        ) from exc
    identity = {
        "actor": intent.actor,
        "controller": intent.controller,
        "name": intent.name,
        "quantity": intent.quantity,
        _REASON_FIELD: intent.reason,
        "characteristics": thaw_value(intent.characteristics),
        "copy_of": intent.copy_of,
        "temporary_keywords": list(intent.temporary_keywords),
        "tapped": intent.tapped,
        "attacking_assignments": list(intent.attacking_assignments),
        "sacrifice_at_end_step": intent.sacrifice_at_end_step,
        "sacrifice_on_controller_end_step": (
            intent.sacrifice_on_controller_end_step
        ),
    }
    if intent.exile_at_end_of_combat:
        identity["exile_at_end_of_combat"] = True
    if intent.copy_snapshot is not None:
        identity["copy_snapshot"] = thaw_value(intent.copy_snapshot)
    if intent.attacking_groups:
        identity["attacking_groups"] = list(intent.attacking_groups)
    if intent.token_cleanup is not None:
        identity['token_cleanup'] = intent.token_cleanup.to_dict()
    return identity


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
