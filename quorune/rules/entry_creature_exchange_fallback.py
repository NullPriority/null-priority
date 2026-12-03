from __future__ import annotations

"""One source-entry exchange with a sacrifice fallback after target revalidation."""

from collections.abc import Mapping

from ..continuous_effect_state import ResolutionEffectSource
from ..control_exchange_model import PERMANENT_CONTROL_EXCHANGE_DEPENDENCIES, PERMANENT_CONTROL_EXCHANGE_MECHANIC
from ..errors import GameRuleError
from ..replacement.immutable import thaw_value
from ..source_sacrifice_model import FixedSourceSacrificeIntent, SELF_MOVE_CAPABILITY, SOURCE_SACRIFICE_CAPABILITY
from .entry_type_return import battlefield_entry_observation


OPERATION = "resolve_entry_creature_exchange_or_sacrifice"
CAPABILITY = "target.resolution.entry_creature_exchange_fallback"
EVENT = "permanent.enter.self"
RULES = ("101.1", "115.1d", "400.7", "603.3d", "608.2b", "701.12a", "701.23a")
MECHANICS = (PERMANENT_CONTROL_EXCHANGE_MECHANIC, "cr-115-targets", "cr-611-continuous-effects")
DEPENDENCIES = (
    CAPABILITY, *PERMANENT_CONTROL_EXCHANGE_DEPENDENCIES,
    SOURCE_SACRIFICE_CAPABILITY, SELF_MOVE_CAPABILITY, "zone.change.destination_replacement",
)


def instruction():
    return {"op": OPERATION, "schema_version": 1}


def exchange_target_schema():
    return {
        "zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"],
        "controller_relation": "opponent", "up_to": 1,
    }


def validate_instruction(effect):
    if (not isinstance(effect, Mapping) or type(effect.get("schema_version")) is not int
            or thaw_value(effect) != instruction()):
        raise ValueError("Entry exchange fallback requires its complete instruction")


def node_dependencies(*, effects, target_schema, mechanic_ids):
    target = exchange_target_schema()
    if (len(effects) != 1 or not set(MECHANICS) <= set(mechanic_ids)
            or not isinstance(target_schema, Mapping)
            or type(target_schema.get("up_to")) is not int
            or thaw_value(target_schema) != target):
        return ()
    try:
        validate_instruction(effects[0])
    except ValueError:
        return ()
    return DEPENDENCIES


def runtime_dependencies(program):
    from .effect_shape_walkers import nested_effects

    if CAPABILITY not in program.capability_dependencies and not any(
        effect.get("op") == OPERATION for effect in nested_effects((program.effects, program.handlers))
    ):
        return ()
    required = node_dependencies(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if (not required or (program.event, program.active_zone) != (EVENT, "battlefield")
            or program.handlers or program.cost_schema is not None or program.event_condition is not None
            or program.trigger_limit is not None):
        raise ValueError("Entry exchange fallback requires its exact self-entry trigger")
    return required


def _original_entry(host, item, program):
    context = item.context
    if (item.kind != "triggered_ability" or program is None or not runtime_dependencies(program)
            or CAPABILITY not in program.capability_dependencies
            or not host.semantic_program_is_current_trusted(program)
            or context.get("controller") != item.controller):
        raise ValueError("Entry exchange fallback requires its trusted original trigger")
    entry = battlefield_entry_observation(context.get("event"), context)
    if (entry.identity.object_id != item.source_object_id
            or context.get("source_logical_object_id") != entry.identity.logical_object_id):
        raise ValueError("Entry exchange fallback lost its original source incarnation")
    return entry


def accepts_all_illegal_targets(host, item, program):
    if program is None or CAPABILITY not in program.capability_dependencies:
        return False
    try:
        _original_entry(host, item, program)
    except (ValueError, TypeError, KeyError):
        return False
    return item.context.get("targets_revalidated") is True and tuple(item.targets) == (None,)


def apply_result(host, effect, *, actor, operation, reason):
    from ..semantic_runtime.context import semantic_source_context
    from ..semantic_runtime.control_intents import ExchangePermanentControlIntent
    from ..semantic_runtime.source_sacrifice import apply_fixed_source_sacrifice

    try:
        private = {"_runtime_source", "_replacement_selections", "reason"}
        validate_instruction({key: value for key, value in effect.items() if key not in private})
        runtime = ResolutionEffectSource.from_effect(effect)
        item = next((candidate for candidate in host.state.stack if candidate.ref == runtime.stack_ref), None)
        if (item is None or item.controller != actor or item.context.get("currently_resolving") is not True
                or item.context.get("targets_revalidated") is not True
                or thaw_value(effect["_runtime_source"]) != semantic_source_context(item, host.state.cards).to_dict()):
            raise ValueError("Entry exchange fallback requires its resolving source and revalidated targets")
        entry = _original_entry(host, item, host.semantics.get(item.semantic_key))
        selected = tuple(item.targets)
        if len(selected) > 1 or any(value is not None and type(value) is not str for value in selected):
            raise ValueError("Entry exchange fallback requires at most one revalidated target")
        replacement_selections = effect.get("_replacement_selections", ())
        if not isinstance(replacement_selections, (list, tuple)):
            raise ValueError("Entry exchange fallback replacement choices must be an array")
    except (ValueError, TypeError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    source = host.state.cards.get(entry.identity.object_id)
    if not entry.identifies(source):
        return None
    target_ref = selected[0] if selected else None
    if target_ref is not None:
        snapshot = item.context.get("target_snapshots", {}).get(target_ref, {})
        if (not isinstance(snapshot, Mapping) or type(snapshot.get("object_id")) is not str
                or type(snapshot.get("zone_change_counter")) is not int):
            raise GameRuleError("Entry exchange fallback lost its original announced target identity")
        if host._target_identity_matches_snapshot(target_ref, snapshot):
            references = (source.ref, target_ref)
            committed = host.gain_control_set_intent(ExchangePermanentControlIntent(
                actor, references, runtime, reason,
            ))
            if committed == references:
                return committed
            if committed:
                raise GameRuleError("Entry exchange returned an inconsistent atomic result")
    return apply_fixed_source_sacrifice(host, FixedSourceSacrificeIntent(
        actor, runtime.stack_ref, source.object_id, source.logical_object_id, source.ref, reason,
        replacement_selections=tuple(replacement_selections),
    ))
