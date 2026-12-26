"""Inspect trigger conditions and capture public facts before event matching."""

from collections.abc import Mapping, Sequence
from typing import Any


def condition_mentions_field(
    condition: Mapping[str, Any] | None,
    field: str,
) -> bool:
    if not isinstance(condition, Mapping):
        return False
    if condition.get("field") == field:
        return True
    for key in ("all", "any"):
        values = condition.get(key)
        if isinstance(values, Sequence) and not isinstance(values, (str, bytes)):
            if any(
                condition_mentions_field(value, field)
                for value in values
                if isinstance(value, Mapping)
            ):
                return True
    nested = condition.get("not")
    return isinstance(nested, Mapping) and condition_mentions_field(
        nested, field
    )


def public_action_trigger_context(host, source, program, event, context, discovery_context):
    """Keep the match facts separate from the context saved on the stack."""
    if event == "damage.dealt":
        if not condition_mentions_field(program.event_condition, "goaded_creature_hit_opponent"):
            return discovery_context, context
        from .semantic_runtime.combat_triggers_06_runtime import goaded_combat_hit

        if not goaded_combat_hit(host, source.controller, context):
            return None
        fact = {"goaded_creature_hit_opponent": True}
        return {**discovery_context, **fact}, {**context, **fact}

    from .rules.linked_play_damage import play_trigger_context

    return play_trigger_context(host, source, program, event, context, discovery_context)
