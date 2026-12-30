"""Lower a closed self-entry replacement by delegating to entry_extensions."""

from . import entry_extensions


def _zone_change_handler(context, ability, *, min_version):
    if (
        context is None
        or context.schema_version < min_version
        or ability.event != "zone.change"
        or ability.active_zone != "all"
        or ability.effects
        or ability.event_condition is not None
        or ability.destination is not None
        or ability.target_schema is not None
        or ability.cost_schema is not None
        or ability.trigger_limit is not None
        or "current_ability_fragment_required" not in ability.coverage
        or len(ability.handlers) != 1
    ):
        return None
    handler = ability.handlers[0]
    return handler if isinstance(handler, dict) else None


def lower(context, ability):
    handler = _zone_change_handler(context, ability, min_version=3)
    if handler is None:
        return None
    return entry_extensions.lower_v6(
        handler,
        schema_version=context.schema_version,
        capabilities=ability.capability_dependencies,
    )


def lower_kicked_entry(context, ability):
    """Thin wrapper for callers invoking kicked-entry lowering directly."""
    handler = _zone_change_handler(context, ability, min_version=6)
    if handler is None:
        return None
    return entry_extensions.lower_kicked_entry(
        handler, capabilities=ability.capability_dependencies,
    )


def lower_dynamic_self_entry_counter(context, ability):
    """Thin wrapper for callers invoking dynamic self-entry counter lowering directly."""
    handler = _zone_change_handler(context, ability, min_version=6)
    if handler is None:
        return None
    return entry_extensions.lower_dynamic_self_entry_counter(
        handler,
        schema_version=context.schema_version,
        capabilities=ability.capability_dependencies,
    )


def lower_opponent_discard_entry(context, ability):
    """Thin wrapper for callers invoking opponent-discard entry lowering directly."""
    handler = _zone_change_handler(context, ability, min_version=6)
    if handler is None:
        return None
    return entry_extensions.lower_opponent_discard_entry(
        handler,
        schema_version=context.schema_version,
        capabilities=ability.capability_dependencies,
    )


def lower_madness_discard(context, ability):
    """Thin wrapper for callers invoking madness discard lowering directly."""
    handler = _zone_change_handler(context, ability, min_version=6)
    if handler is None:
        return None
    return entry_extensions.lower_madness_discard(
        handler,
        schema_version=context.schema_version,
        capabilities=ability.capability_dependencies,
    )


def lower_intrinsic_entry_counter(context, ability):
    """Delegate V6 ``intrinsic_entry`` card-form counter lowering (loyalty/defense/lore/keyword)."""
    return entry_extensions.lower_intrinsic_entry_counter(context, ability)
