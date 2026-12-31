from __future__ import annotations

from typing import Any, Mapping

from ..affected_permanents import AffectedPermanentSetError, AffectedPermanentSetSpec
from ..announced_counter_allocation import BOUND_COUNTER_SHARES, validate_bound_counter_shares
from ..library_battlefield_model import LIBRARY_SHUFFLE_REMAINDER, RevealedCreatureEntryFollowup
from ..replacement.immutable import FrozenMap
from ..rules.library_selection import (
    LibrarySelectionArrangement,
    LibrarySelectionError,
    LibrarySelectionObjectIdentity,
)
from ..semantic_runtime import (
    CounterPlacementAmount,
    CreateTokenIntent,
    LibrarySelectionIntent,
    PlaceCounterBatchIntent,
    ProliferateSubject,
)
from .intent_replacement_identity import (
    _COUNTER_BATCH_ENTRY_FIELDS,
    _COUNTER_BATCH_INTENT_FIELDS,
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
    _PLAYER_COUNTER_INTENT_FIELDS,
    _PROLIFERATE_FIELDS,
    _PROLIFERATE_SUBJECT_FIELDS,
    _REASON_FIELD,
    _counter_batch_intent_identity,
    _create_token_intent_identity,
    semantic_intent_identity,
)
from .model import SemanticChoiceError
from .surveil_intent_identity import validate_surveil_intent_identity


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
    actual = set(value) - {"rules_name"}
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
        from ..affected_permanents import split_replacement_set_identity

        ordinary, membership = split_replacement_set_identity(value["spec"])
        spec = AffectedPermanentSetSpec.from_dict(ordinary)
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
    if membership and ("rules_name" in value or counter_name != "+1/+1" or amount != 1 or not source):
        raise SemanticChoiceError("Changed sector counter placement")
    if "rules_name" in value:
        from ..counter_placement_sets import controlled_counter_subjects

        literal = value["rules_name"]
        if (type(literal) is not str or not literal.strip() or literal != literal.strip()
                or spec != controlled_counter_subjects("creature") or counter_name != "+1/+1" or not source):
            raise SemanticChoiceError("Named placement lost its original cohort")
    return {
        "actor": actor,
        "spec": {**spec.to_dict(), **membership},
        **({"rules_name": value["rules_name"]} if "rules_name" in value else {}),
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
    if new_entry and raw.get("split_hand_ref") is not None:
        expected_fields = expected_fields | {"split_hand_ref"}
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
            split_hand_ref=raw.get("split_hand_ref"),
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
    return _create_token_intent_identity(intent)
