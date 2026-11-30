"""Prepare and complete the controller's non-target linked creature choice."""

from ..continuous_effect_model import ContinuousObjectIdentity
from ..replacement.immutable import FrozenMap
from ..rules.chosen_creature_departure import (
    CHOSEN_CREATURE_CANDIDATES,
    LINKED_CREATURE_FIELD,
    linked_creature_choice_instruction,
    linked_creature_debuff_result,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _choice_candidates(query, actor):
    rows = (
        row for row in query.objects(zones=("battlefield",))
        if row.controller != actor and row.controller in query.active_seats and "creature" in row.types
    )
    # Checkpoint loading can change insertion order without changing these objects.
    return tuple(sorted(rows, key=lambda row: (row.ref, row.logical_object_id)))


def _exact_instruction(effect):
    literal = {key: value for key, value in effect.items() if key != CHOSEN_CREATURE_CANDIDATES}
    return type(literal.get(LINKED_CREATURE_FIELD)) is int and literal == linked_creature_choice_instruction()


def prepare_chosen_creature_departure(effect, context):
    if (not _exact_instruction(effect) or CHOSEN_CREATURE_CANDIDATES in effect
            or context.actor != context.stack_controller):
        raise SemanticChoiceError("Expected the exact resolving creature choice")
    rows = _choice_candidates(context.query, context.actor)
    if not rows:
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(effect),
            auto_continue=AutoContinue(
                reason="No opponent controls an eligible creature",
                prepend_effects=(FrozenMap(linked_creature_debuff_result(None, context.stack_ref)),),
            ),
        )
    return SemanticChoicePreparation(
        request=SemanticChoiceRequest(
            prompt="Choose a creature an opponent controls.",
            choice=ObjectChoice(
                field_name="objects", zones=("battlefield",), legal_refs=tuple(row.ref for row in rows),
                minimum=1, maximum=1,
            ),
            public_context=FrozenMap({
                "stack": context.stack_ref,
                "objects": [
                    {"id": row.ref, "name": row.printed_name if row.known_to_actor else "Face-down creature"}
                    for row in rows
                ],
            }),
        ),
        continuation_effect=FrozenMap({
            **dict(effect),
            CHOSEN_CREATURE_CANDIDATES: {row.ref: row.logical_object_id for row in rows},
        }),
    )


def complete_chosen_creature_departure(continuation, response, query):
    effect = continuation.effect
    if not _exact_instruction(effect):
        raise SemanticChoiceError("The linked creature choice changed")
    refs = response.get("objects")
    if not isinstance(refs, (tuple, list)) or len(refs) != 1 or type(refs[0]) is not str:
        raise SemanticChoiceError("Choose exactly one current opposing creature")
    candidates = effect.get(CHOSEN_CREATURE_CANDIDATES)
    if not isinstance(candidates, FrozenMap):
        raise SemanticChoiceError("The original candidate identities are unavailable")
    controller = continuation.semantic_frame.controller
    chosen = next((row for row in _choice_candidates(query, controller) if row.ref == refs[0]), None)
    if chosen is None or candidates.get(chosen.ref) != chosen.logical_object_id:
        raise SemanticChoiceError("The original chosen creature is no longer available")
    selected = ContinuousObjectIdentity(chosen.object_id, chosen.logical_object_id)
    return SemanticChoiceCompletion(
        prepend_effects=(FrozenMap(linked_creature_debuff_result(selected, continuation.stack_ref)),),
    )
