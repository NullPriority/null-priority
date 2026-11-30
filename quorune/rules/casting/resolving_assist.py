"""Scope ordinary Assist to one retained targeted graveyard cast."""

from collections.abc import Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace

from ...errors import GameRuleError
from ...replacement.immutable import FrozenMap, thaw_value


@dataclass(frozen=True, slots=True)
class _ResolvingAssistScope:
    host: object
    caster: str
    logical_object_id: str
    choice: FrozenMap | None


_SCOPE = ContextVar("quorune_resolving_assist", default=None)


@contextmanager
def resolving_assist_scope(host, caster, card, *, choice=None):
    if card.zone != "graveyard":
        raise GameRuleError("Resolving Assist needs its current graveyard card")
    token = _SCOPE.set(_ResolvingAssistScope(host, caster, card.logical_object_id, choice))
    try:
        yield
    finally:
        _SCOPE.reset(token)


def current_resolving_assist(host, caster, card):
    from .source_placement import _CastAffordabilityHost

    if isinstance(host, _CastAffordabilityHost):
        host = host.original
    scope = _SCOPE.get()
    if (scope is not None and scope.host is host and scope.caster == caster
            and scope.logical_object_id == card.logical_object_id and card.zone == "graveyard"):
        return scope
    return None


def retained_resolving_assist_choice(choice, caster, source_ref):
    from ...semantic_choices.completed_choice import decode_remaining_completion
    from ...targeted_graveyard_cast_model import GRAVEYARD_CAST_OPERATION, GraveyardCastIntent, any_type_paid_graveyard_cast

    rows = choice.get("intents")
    if (not isinstance(rows, (list, tuple)) or len(rows) != 1
            or not isinstance(rows[0], Mapping) or rows[0].get("kind") != "GraveyardCastIntent"
            or not isinstance(rows[0].get("fields"), Mapping) or "assist_payment" in rows[0]["fields"]):
        raise GameRuleError("Resolving Assist requires one unpaid original graveyard cast intent")
    try:
        continuation, actor, response, completion = decode_remaining_completion(thaw_value(choice))
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    if (actor != caster or continuation.semantic_frame.controller != caster or not completion
            or len(completion.intents) != 1 or completion.repeat_effect is not None or completion.prepend_effects
            or continuation.effect.get("op") != GRAVEYARD_CAST_OPERATION):
        raise GameRuleError("Resolving Assist lost its original cast continuation")
    intent, = completion.intents
    if (not isinstance(intent, GraveyardCastIntent) or not any_type_paid_graveyard_cast(intent.effect)
            or intent.assist_payment is not None
            or intent.stack_ref != continuation.stack_ref or intent.effect["player"] != caster
            or intent.effect["card"] != source_ref):
        raise GameRuleError("Resolving Assist lost its original cast intent")
    return continuation, actor, response, completion, intent


def decode_resolving_assist_choice(host, choice, caster, source_ref):
    continuation, actor, response, completion, intent = retained_resolving_assist_choice(choice, caster, source_ref)
    item = next((item for item in host.state.stack if item.ref == continuation.stack_ref), None)
    if item is None or item.controller != caster or not item.context.get("currently_resolving"):
        raise GameRuleError("Resolving Assist lost its original parent stack object")
    host._validate_semantic_frame(continuation.semantic_frame.to_dict(), item)
    return item, continuation, actor, response, completion, intent


def preview_resolving_assist(host, frame):
    from ...semantic_choices.targeted_graveyard_cast import execute_targeted_graveyard_cast

    *_, intent = decode_resolving_assist_choice(host, frame.resolving_choice, frame.caster, frame.source_ref)
    execute_targeted_graveyard_cast(host, intent, assist_frame=frame, assist_preview=True)


def finish_resolving_assist(host, frame, caster_payment):
    from ...semantic_choices.counter_coordination import continue_semantic_completion

    item, continuation, actor, response, completion, intent = decode_resolving_assist_choice(
        host, frame.resolving_choice, frame.caster, frame.source_ref,
    )
    paid = replace(intent, assist_payment=FrozenMap({"frame": frame.to_dict(), "caster_payment": caster_payment}))
    continue_semantic_completion(
        host, item=item, continuation=continuation, actor=actor, response=response,
        completion=replace(completion, intents=(paid,)), committed_completion=True,
    )


def retry_resolving_assist(host, frame):
    from ...semantic_choices.targeted_graveyard_cast import _instruction

    item, continuation, *_ = decode_resolving_assist_choice(host, frame.resolving_choice, frame.caster, frame.source_ref)
    host._begin_registered_semantic_choice(
        item=item, effect=_instruction(thaw_value(continuation.effect)),
        remaining=[thaw_value(value) for value in continuation.remaining],
        destination=continuation.destination, note=continuation.note,
        instruction_pointer=continuation.semantic_frame.instruction_pointer,
    )
