"""Shared contract helpers for untargeted self-entry reveal-until trigger rules."""

from __future__ import annotations

from ..replacement.immutable import FrozenMap


def reveal_effect(operation: str) -> dict[str, object]:
    return {"op": operation, "schema_version": 1, "player": "$controller"}


def reveal_template(text: str, *, pattern, template_id: str, operation: str, mechanic: str):
    if not pattern.fullmatch(" ".join(str(text or "").split())):
        return None
    return template_id, (reveal_effect(operation),), None, (mechanic,)


def reveal_node_capabilities(
    *, effects, target_schema, mechanic_ids, operation: str, mechanic: str, dependencies: tuple[str, ...]
):
    if (
        target_schema is None
        and mechanic in set(mechanic_ids or ())
        and len(effects) == 1
        and FrozenMap(effects[0]) == FrozenMap(reveal_effect(operation))
    ):
        return dependencies
    return ()


def reveal_runtime_dependencies(
    program,
    *,
    capability: str,
    operation: str,
    mechanic: str,
    dependencies: tuple[str, ...],
    error_message: str,
) -> tuple[str, ...]:
    effects = getattr(program, "effects", ()) or ()
    has_op = any(hasattr(e, "get") and e.get("op") == operation for e in effects)
    has_cap = capability in set(getattr(program, "capability_dependencies", ()) or ())
    if not has_op and not has_cap:
        return ()
    required = reveal_node_capabilities(
        effects=effects,
        target_schema=getattr(program, "target_schema", None),
        mechanic_ids=getattr(program, "coverage", ()),
        operation=operation,
        mechanic=mechanic,
        dependencies=dependencies,
    )
    if not required or (getattr(program, "event", None), getattr(program, "active_zone", None)) != (
        "permanent.enter.self",
        "battlefield",
    ):
        raise ValueError(error_message)
    return required
