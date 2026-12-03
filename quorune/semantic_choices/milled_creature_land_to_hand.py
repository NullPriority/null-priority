from __future__ import annotations

"""Choose cards with the original public Mill receipt and its selection limits."""

from ..replacement.immutable import FrozenMap
from ..rules.milled_creature_land_to_hand import MILL_HAND_MOVE, mill_hand_choice
from .model import (
    ObjectChoice, SemanticChoiceCompletion, SemanticChoiceError, SemanticChoicePreparation, SemanticChoiceRequest,
)


def _eligible(effect, *, actor, query):
    if actor not in query.active_seats:
        raise SemanticChoiceError("Committed Mill hand choice needs its active controller")
    try:
        spec, candidates = mill_hand_choice(effect, actor=actor)
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    rows = []
    for candidate in candidates:
        row = query.object(candidate.ref, zones=(candidate.zone,))
        if (row is None or row.object_id != candidate.object_id or row.owner != actor
                or row.logical_object_id != candidate.logical_object_id or not row.known_to_actor
                or not row.physical_card or row.token or row.face_down or not spec.eligible(row.types, row.subtypes, row.mana_value)):
            raise SemanticChoiceError("Committed Mill hand choice lost a public eligible incarnation")
        rows.append((candidate, row))
    return spec, tuple(rows)


def prepare_milled_hand_choice(effect, context):
    if context.actor != context.stack_controller:
        raise SemanticChoiceError("Committed Mill hand choice changed its resolving controller")
    spec, rows = _eligible(effect, actor=context.actor, query=context.query)
    return SemanticChoicePreparation(
        request=SemanticChoiceRequest(
            prompt=spec.prompt,
            choice=ObjectChoice(
                field_name="cards", legal_refs=tuple(row.ref for _, row in rows),
                zones=tuple(dict.fromkeys(row.zone for _, row in rows)),
                minimum=spec.minimum, maximum=min(spec.maximum, len(rows)),
                optional=spec.minimum == 0, owner_relation="actor",
            ),
            public_context=FrozenMap({
                "stack": context.stack_ref, "operation": "choose_option",
                "objects": tuple({"id": row.ref, "name": row.printed_name} for _, row in rows),
            }),
        ),
        continuation_effect=FrozenMap(effect),
    )


def complete_milled_hand_choice(continuation, response, query):
    actor = continuation.semantic_frame.controller
    spec, rows = _eligible(continuation.effect, actor=actor, query=query)
    candidate_by_ref = {candidate.ref: candidate for candidate, _row in rows}
    selected = response.get("cards", ())
    offered = set(query.choice_candidate_refs())
    if (not isinstance(selected, (tuple, list)) or not spec.minimum <= len(selected) <= spec.maximum
            or any(type(ref) is not str or ref not in candidate_by_ref or ref not in offered for ref in selected)
            or len(set(selected)) != len(selected)):
        if spec.minimum:
            if spec.schema_version == 3:
                raise SemanticChoiceError("Choose exactly one creature from the committed Mill")
            raise SemanticChoiceError("Choose exactly one eligible card from the committed Mill")
        if spec.schema_version == 1:
            raise SemanticChoiceError("Choose up to two distinct cards from the committed Mill")
        if spec.schema_version == 2:
            raise SemanticChoiceError("Choose at most one land from the committed Mill")
        raise SemanticChoiceError("Choose at most one eligible card from the committed Mill")
    if not selected:
        return SemanticChoiceCompletion(prepend_effects=spec.no_selection_effects())
    return SemanticChoiceCompletion(prepend_effects=(FrozenMap({
        "op": "move_if_in_zone", "player": actor,
        MILL_HAND_MOVE: spec.receipt([candidate_by_ref[ref].to_dict() for ref in selected]),
    }),))
