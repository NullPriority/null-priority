"""Choose one creature card exiled with Emperor of Bones when more than one is linked."""

from __future__ import annotations

from ..replacement.immutable import FrozenMap
from ..rules.linked_exile_counter_reanimate import (
    CHOICE_CANDIDATES,
    CHOICE_FIELD,
    COMMIT_FIELD,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _commit_effect(effect, ref, identity):
    object_id, logical_object_id = identity
    return {
        "op": "reanimate",
        COMMIT_FIELD: 1,
        "card": ref,
        "object_id": object_id,
        "logical_object_id": logical_object_id,
        "source_object_id": effect.get("source_object_id"),
        "source_logical_object_id": effect.get("source_logical_object_id"),
        "stack_ref": effect.get("stack_ref"),
        "label": effect.get("label"),
    }


def prepare_linked_exile_reanimate(effect, context):
    options = dict(effect.get(CHOICE_CANDIDATES) or {})
    if effect.get("op") != "choose_objects" or effect.get(CHOICE_FIELD) != 1 or not options:
        raise SemanticChoiceError("Linked exile reanimation choice requires candidate identities")
    if len(options) == 1:
        ref, identity = next(iter(options.items()))
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(effect),
            auto_continue=AutoContinue(
                reason="Single linked exiled creature is determined",
                prepend_effects=(_commit_effect(effect, ref, identity),),
            ),
        )
    refs = tuple(sorted(options))
    return SemanticChoicePreparation(
        request=SemanticChoiceRequest(
            prompt="Choose a creature card exiled with this creature to put onto the battlefield.",
            choice=ObjectChoice(field_name="objects", legal_refs=refs, zones=("exile",), minimum=1, maximum=1),
            public_context=FrozenMap({
                "stack": context.stack_ref,
                "operation": "choose_objects",
                "objects": [{"id": ref} for ref in refs],
            }),
        ),
        continuation_effect=FrozenMap(effect),
    )


def complete_linked_exile_reanimate(continuation, response, query):
    effect = continuation.effect
    options = dict(effect.get(CHOICE_CANDIDATES) or {})
    chosen = response.get("objects")
    if (
        set(response) - {"objects", "action", "choice_schema"}
        or response.get("action", "choose") != "choose"
        or not isinstance(chosen, (list, tuple))
        or len(chosen) != 1
    ):
        raise SemanticChoiceError("Choose exactly one linked exiled creature card")
    ref, = chosen
    if ref not in options:
        raise SemanticChoiceError("The chosen card is not in the linked exile options")
    refs = tuple(sorted(options))
    if "choice_schema" in response:
        expected = ObjectChoice(field_name="objects", legal_refs=refs, zones=("exile",), minimum=1, maximum=1).choice_schema()
        if FrozenMap(response["choice_schema"]) != FrozenMap(expected):
            raise SemanticChoiceError("The linked exile choices changed")
    row = query.object(ref)
    if row is None or tuple(options[ref]) != (row.object_id, row.logical_object_id):
        raise SemanticChoiceError("The chosen linked exiled creature is no longer available")
    return SemanticChoiceCompletion(prepend_effects=(_commit_effect(effect, ref, options[ref]),))
