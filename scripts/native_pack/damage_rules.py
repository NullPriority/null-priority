"""Lower fixed additive damage from a closed static quantity component."""

from .context import COLORS


def lower(context, ability):
    """Return an addition rule only for the represented V2 static descriptor."""
    del context
    if (
        ability.event != "damage"
        or ability.active_zone != "battlefield"
        or ability.event_condition is not None
        or ability.cost_schema is not None
        or ability.target_schema is not None
        or ability.trigger_limit is not None
        or ability.destination is not None
        or ability.effects
        or len(ability.handlers) != 1
        or "current_ability_fragment_required" not in ability.coverage
    ):
        return None
    handler = ability.handlers[0]
    condition = handler.get("condition") or {}
    colors = condition.get("source_colors_all")
    change = handler.get("modification") or {}
    amount = change.get("additional")
    if (
        not isinstance(colors, list)
        or len(colors) != 1
        or not isinstance(colors[0], str)
        or colors[0] not in COLORS
        or COLORS[colors[0]] == "colorless"
        or type(amount) is not int
        or not 0 < amount < 2**31
    ):
        return None
    expected = {
        "condition": {
            "combat": None,
            "exclude_source_ref": False,
            "source_colors_all": colors,
            "source_controller_relation": "source_controller",
            "source_types_all": [],
            "source_types_any": [],
            "target_controller_relation": "opponent",
            "target_kinds": [],
            "target_types_all": [],
        },
        "event": "damage",
        "handler_id": "replacement.damage.quantity.v2",
        "modification": {"additional": amount, "multiplier": 1},
        "schema_version": 2,
    }
    if handler != expected:
        return None
    return {
        "kind": "damage_rule",
        "rule": {
            "kind": "add_amount",
            "source": {"controller": "context_controller", "colors_all": [COLORS[colors[0]]]},
            "recipient": "opponent_or_opponent_permanent",
            "amount": amount,
        },
    }


def lower_prevention_prohibition(context, ability):
    """Fail-closed helper for damage.prevention.prohibition.v1 (e.g. Questing Beast static:n3).

    Pending parent wiring: scripts/native_pack/lowering.py (damage.permission event dispatch).
    """
    from quorune.damage_prevention_permission import (
        UNPREVENTABLE_EVENT,
        UNPREVENTABLE_HANDLER,
        decode_static_unpreventability,
    )

    from .context import PackError

    if context is None or context.schema_version < 4:
        return None
    if not any(
        isinstance(handler, dict) and handler.get("handler_id") == UNPREVENTABLE_HANDLER
        for handler in ability.handlers
    ):
        return None
    if (
        ability.event != UNPREVENTABLE_EVENT
        or ability.active_zone != "battlefield"
        or ability.event_condition is not None
        or ability.cost_schema is not None
        or ability.target_schema is not None
        or ability.trigger_limit is not None
        or ability.destination is not None
        or ability.effects
        or len(ability.handlers) != 1
        or "current_ability_fragment_required" not in ability.coverage
    ):
        raise PackError("damage prevention prohibition lacks its exact static battlefield envelope")
    try:
        spec = decode_static_unpreventability(ability.handlers[0])
    except (TypeError, ValueError, KeyError) as error:
        raise PackError(f"damage prevention prohibition rejected: {error}") from error
    if not set(spec.capability_dependencies) <= set(ability.capability_dependencies):
        raise PackError("damage prevention prohibition lacks its required closed capabilities")
    return {
        "kind": "damage_rule",
        "rule": {
            "kind": "prevention_prohibition",
            "scope": spec.scope,
        },
    }
