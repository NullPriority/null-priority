from __future__ import annotations

from typing import Any, Mapping

from ..announced_counter_allocation import BOUND_COUNTER_SHARES
from ..bounded_hand_cast_model import ResolveBoundedHandCastIntent
from ..cipher_model import EncodeCipherIntent, cipher_intent_identity
from ..discard_result_model import DiscardWholeHandsResultIntent
from ..discover_model import DiscoverCastIntent, DiscoverCleanupIntent
from ..drawing.captured_hand import ResolveCapturedDrawCastIntent
from ..fixed_top_exile import ResolvingExileLandPlayIntent
from ..hand_library_redraw_model import HandLibraryRedrawIntent
from ..incubate_model import IncubateIntent
from ..replacement.immutable import thaw_value
from ..resolving_cast_budget_model import ResolveBudgetedCastIntent
from ..rules.graveyard_copy_cast_model import ExileGraveyardCopiesIntent
from ..rules.named_card_copy import SettleNamedCardCopyIntent
from ..rules.opponent_blight import OPPONENT_BLIGHT_BATCH_KIND, OpponentBlightBatchIntent
from ..rules.qualified_library_cast import ResolveQualifiedLibraryCastIntent
from ..rules.ripple_resolution_model import ResolveRippleCastIntent, RippleBottomIntent
from ..rules.shared_type_library_play_model import ResolvingSharedTypeLibraryPlayIntent
from ..rules.time_travel import TimeTravelIntent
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
from ..semantic_runtime.champion_intent import CHAMPION_INTENT_TYPES, champion_intent_identity
from ..semantic_runtime.counter_movement_intent import (
    COUNTER_MOVEMENT_INTENT_TYPES,
    DistributeSourceCountersIntent,
)
from ..semantic_runtime.counted_sacrifice_token_intent import (
    COUNTED_SACRIFICE_QUANTITY_INTENT_KIND,
    COUNTED_SACRIFICE_TOKEN_INTENT_KIND,
    CountedSacrificeQuantityIntent,
    CountedSacrificeTokenIntent,
)
from ..semantic_runtime.exploit_intent import ExploitSacrificeIntent
from ..semantic_runtime.graveyard_exile_result_intent import GraveyardExileLifeResultIntent
from ..semantic_runtime.life_batch_intent import LifeLossBatchIntent
from ..semantic_runtime.life_gain_cost_intent import LifeGainCostBatchIntent
from ..semantic_runtime.targeted_power_sacrifice_life_intent import TargetedPowerSacrificeLifeIntent
from ..semantic_runtime.zone_move_intent import simultaneous_move_intent_identity
from ..targeted_graveyard_cast_model import GraveyardCastIntent
from .destruction_intent_identity import DESTRUCTION_INTENT_TYPES, destruction_intent_identity
from .linked_resolution_intents import linked_resolution_intent_identity
from .model import SemanticChoiceError
from .surveil_intent_identity import surveil_intent_identity as _surveil_intent_identity
from .zone_move_identity import zone_move_intent_identity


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
    from ..semantic_runtime.counter_placement_handlers import TARGET_EACH_KIND_INCREMENT_AMOUNT
    all_kinds = (
        type(amount) is str
        and amount in (ALL_COUNTER_AMOUNTS, TARGET_EACH_KIND_INCREMENT_AMOUNT)
        and name is None
    )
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
                **({"split_hand_ref": intent.arrangement.split_hand_ref} if intent.arrangement.split_hand_ref is not None else {}),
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
        from ..affected_permanents import replacement_set_identity

        return (
            "place_counters_on_set",
            {
                "actor": intent.actor,
                **({"rules_name": intent.rules_name} if intent.rules_name is not None else {}),
                "spec": replacement_set_identity(intent.spec),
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
    if isinstance(intent, TimeTravelIntent):
        return ("time_travel", intent.identity())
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
        return zone_move_intent_identity(intent)
    if isinstance(intent, MoveObjectsSimultaneouslyIntent):
        return simultaneous_move_intent_identity(intent)
    if isinstance(intent, SurveilLibraryIntent):
        return _surveil_intent_identity(intent)
    if isinstance(intent, LibrarySelectionIntent):
        return _library_selection_intent_identity(intent)
    raise SemanticChoiceError(
        "Semantic replacement continuation requires a supported typed intent"
    )
