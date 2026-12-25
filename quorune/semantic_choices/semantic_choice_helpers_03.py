"""Shared prepare/version/actor/continuation helpers for semantic choice modules."""
from __future__ import annotations

from typing import Any, Callable, Mapping as TypingMapping

from .model import SemanticChoiceError, choice_source_binding, require_choice_version


def shared_actor_and_source_ref(
    effect: TypingMapping[str, Any],
    context: Any,
) -> tuple[str, str]:
    actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
    source_ref = str(effect.get("_source_ref") or "")
    return actor, source_ref


def shared_actor_source_fallback(
    effect: TypingMapping[str, Any],
    context: Any,
) -> tuple[str, str]:
    actor = str(
        effect.get("_actor")
        or effect.get("controller")
        or getattr(context, "actor", "")
        or ""
    )
    source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
    return actor, source_ref


def shared_actor_source_oid(
    effect: TypingMapping[str, Any],
    context: Any,
) -> tuple[str, str, str]:
    actor, source_ref = shared_actor_and_source_ref(effect, context)
    source_oid = str(effect.get("_source_object_id") or "")
    return actor, source_ref, source_oid


def shared_continuation_phase_controller_source(
    continuation_effect: TypingMapping[str, Any],
) -> tuple[str, str, str]:
    phase = str(continuation_effect.get("phase") or "")
    controller = str(continuation_effect.get("controller") or "")
    source_ref = str(continuation_effect.get("source_ref") or "")
    return phase, controller, source_ref


def shared_target_resolution_flags(
    effect: TypingMapping[str, Any],
) -> tuple[str, bool, bool]:
    target_ref = str(effect.get("target_ref") or "")
    had_target = bool(effect.get("had_target", True))
    target_illegal = bool(effect.get("target_illegal", False))
    return target_ref, had_target, target_illegal


def shared_require_version_actor_source(
    effect: TypingMapping[str, Any],
    context: Any,
    version_key: str,
    version_error: str,
) -> tuple[str, str]:
    require_choice_version(effect, version_key, version_error)
    return shared_actor_and_source_ref(effect, context)


def shared_actor_source_turn_seq(
    effect: TypingMapping[str, Any],
    context: Any,
    turn_seq_fn: Callable[[Any], int],
) -> tuple[str, str, int]:
    actor, source_ref = shared_actor_and_source_ref(effect, context)
    return actor, source_ref, turn_seq_fn(context)


def shared_require_version_actor_source_turn_seq(
    effect: TypingMapping[str, Any],
    context: Any,
    version_key: str,
    version_error: str,
    turn_seq_fn: Callable[[Any], int],
) -> tuple[str, str, int]:
    require_choice_version(effect, version_key, version_error)
    return shared_actor_source_turn_seq(effect, context, turn_seq_fn)


def shared_validate_version_and_actor(
    effect: TypingMapping[str, Any],
    context: Any,
    version_key: str,
    version_error: str,
    actor_error: str,
    *,
    expected_version: int = 1,
) -> str:
    if effect.get(version_key) != expected_version:
        raise SemanticChoiceError(version_error)
    actor = effect.get("_actor") or getattr(context, "actor", None)
    if type(actor) is not str or not actor:
        raise SemanticChoiceError(actor_error)
    return actor


def shared_bind_continuation_source(
    effect: TypingMapping[str, Any],
    controller: Any,
    source_ref: Any,
    *,
    source_object_id: Any = None,
) -> dict[str, Any]:
    continuation = dict(effect)
    continuation["controller"] = controller
    continuation["source_ref"] = source_ref
    if source_object_id:
        continuation["source_object_id"] = source_object_id
    return continuation


def shared_unpack_continuation_actor(
    continuation: Any,
    query: Any = None,
) -> tuple[Any, Any]:
    del query
    effect = continuation.effect
    return effect, effect.get("_actor")


def shared_unpack_continuation_player_candidates(
    continuation: Any,
) -> tuple[Any, Any, Any]:
    effect = continuation.effect
    return effect, effect.get("player"), effect.get("_candidates")


def shared_selected_max_one(
    response: TypingMapping[str, Any],
    error_message: str,
    *,
    key: str = "cards",
) -> Any:
    selected = response.get(key, ())
    if not isinstance(selected, (list, tuple)) or len(selected) > 1:
        raise SemanticChoiceError(error_message)
    return selected


def shared_choice_source_binding_and_target(
    effect: TypingMapping[str, Any],
    item: Any,
    resolve_target_ref: Callable[[Any, Any], str],
) -> tuple[Any, str, str, str]:
    controller, source_ref = choice_source_binding(effect, item)
    source_object_id = str(
        effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
    )
    target_ref = str(effect.get("target_ref") or resolve_target_ref(effect, item))
    return controller, source_ref, source_object_id, target_ref
