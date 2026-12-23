from __future__ import annotations

from _quorune_rules_native import native_chosen_type_original_recipient

from ..replacement.immutable import FrozenMap
from .model import SemanticChoiceCompletion, SemanticChoiceError
from .model import intent_completion


def complete_chosen_type_protection(continuation, query, scope, subtype, chosen, actor):
    """Prepare the fixed public grant from the authentic resolving source and choice."""
    source = query.resolution_source
    item = query.stack_object(continuation.stack_ref)
    if (source is None or source.stack_ref != continuation.stack_ref or item is None
            or item.controller != actor or item.kind not in {"triggered_ability", "triggered_ability_copy"}):
        raise SemanticChoiceError("Chosen-type protection requires the original resolving trigger")
    original_ref = None
    if source.card_ref is not None and source.object_id is not None:
        candidate = query.object(source.card_ref, zones=("battlefield",))
        if candidate is not None and native_chosen_type_original_recipient(
            source.object_id, source.logical_object_id, candidate.object_id, candidate.logical_object_id,
        ):
            original_ref = candidate.ref
    predicate = scope.battlefield_query(subtype, actor=actor, exclude_source=original_ref)
    result = FrozenMap({
        "op": "modify_all_matching_permanents_until_end_of_turn",
        "predicate": predicate.to_dict(),
        "keywords": ["Hexproof", "Indestructible"],
    })
    return intent_completion(intent=chosen, prepend_effects=(result,))
