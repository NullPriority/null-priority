"""Check owner library placement choices and ordered source results."""

from collections.abc import Mapping

from ..continuous_effect_model import ContinuousObjectIdentity
from ..public_zone_moves import (
    FIXED_OWNER_ZONE_MOVE_CAPABILITY, FIXED_OWNER_ZONE_MOVE_MECHANIC, OWNER_LIBRARY_POSITION_CAPABILITY,
    OWNER_LIBRARY_POSITION_MECHANIC, OWNER_LIBRARY_POSITION_OPERATION,
)
from ..replacement.immutable import freeze_value, thaw_value
from ..target_controller_information import (
    TARGET_OWNER_INFORMATION_CAPABILITY, TARGET_OWNER_INFORMATION_MECHANIC, owner_reference_index, target_owner_reference,
)
from .random_activation_target import random_activation_has_tap_price as has_exact_tap_price
from .rdup_5_common import is_closed_native_program


DRAW_SOURCE_OWNER_TOP_FIELD = 'draw_source_owner_top_version'
DRAW_SOURCE_OWNER_TOP_CAPABILITY = 'zone.library_top.source_after_private_draw'
DRAW_SOURCE_OWNER_TOP_MECHANIC = 'private-draw-then-source-owner-top'
_PRIVATE_DRAW = {'op': 'draw', 'player': '$controller', 'count': 1, 'private': True}
_SOURCE_OWNER_TOP = {'op': 'move', 'card': '$source.zone_object', 'destination': 'library', 'position': 'top'}
END_STEP_SOURCE_OWNER_SHUFFLE_FIELD = "end_step_source_owner_shuffle"
END_STEP_SOURCE_OWNER_SHUFFLE_CAPABILITY = "zone.move.end_step_source_owner_shuffle"
END_STEP_SOURCE_OWNER_SHUFFLE_MECHANIC = "fixed-end-step-source-owner-shuffle"
_END_STEP = {"all": [{"field": "step", "op": "eq", "value": "end_step"}]}
_END_STEP_SHUFFLE_DEPENDENCIES = (
    END_STEP_SOURCE_OWNER_SHUFFLE_CAPABILITY, FIXED_OWNER_ZONE_MOVE_CAPABILITY,
    "library.shuffle.fixed_controller", "trigger.event.normalized_public_action",
    "trigger.placement.apnap", "zone.change.destination_replacement",
)


def end_step_source_owner_shuffle_effect():
    return {
        "op": "shuffle_into_library",
        END_STEP_SOURCE_OWNER_SHUFFLE_FIELD: f"$context.{END_STEP_SOURCE_OWNER_SHUFFLE_FIELD}",
    }


def end_step_source_owner_shuffle_capabilities(effects, target_schema, mechanics):
    if (len(effects) != 1 or target_schema is not None or END_STEP_SOURCE_OWNER_SHUFFLE_MECHANIC not in mechanics
            or thaw_value(effects[0]) != end_step_source_owner_shuffle_effect()):
        return ()
    return _END_STEP_SHUFFLE_DEPENDENCIES


def end_step_source_owner_shuffle_dependencies(program):
    from .effect_shape_walkers import contains_nested_key

    secondary = (program.event_condition, program.target_schema, program.cost_schema, program.handlers)
    if (END_STEP_SOURCE_OWNER_SHUFFLE_CAPABILITY not in program.capability_dependencies
            and not contains_nested_key((program.effects, *secondary), END_STEP_SOURCE_OWNER_SHUFFLE_FIELD)):
        return ()
    required = end_step_source_owner_shuffle_capabilities(program.effects, program.target_schema, program.coverage)
    if (not required or (program.event, program.active_zone) != ("step.begin", "battlefield")
            or thaw_value(program.event_condition) != _END_STEP or program.handlers or program.cost_schema is not None
            or program.trigger_limit is not None or program.destination is not None
            or contains_nested_key(secondary, END_STEP_SOURCE_OWNER_SHUFFLE_FIELD)):
        raise ValueError("Source-owner shuffle requires the original untargeted end-step trigger")
    return required


def end_step_source_owner_shuffle_context(source, program):
    if not end_step_source_owner_shuffle_dependencies(program):
        return {}
    if source.zone != "battlefield" or type(source.owner) is not str or not source.owner:
        raise ValueError("Source-owner shuffle requires its original battlefield object and owner")
    identity = ContinuousObjectIdentity(source.object_id, source.logical_object_id)
    return {END_STEP_SOURCE_OWNER_SHUFFLE_FIELD: {"schema_version": 1, "source": identity.to_dict(), "owner": source.owner}}


def resolve_end_step_source_owner_shuffle(host, effect, *, actor):
    item = next((entry for entry in reversed(host.state.stack)
                 if entry.context.get("currently_resolving") is True), None)
    program = host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    snapshot = effect.get(END_STEP_SOURCE_OWNER_SHUFFLE_FIELD)
    if (
        item is None or item.controller != actor or item.kind not in {"triggered_ability", "triggered_ability_copy"}
        or (item.context.get("event"), item.context.get("step")) != ("step.begin", "end_step")
        or item.targets or program is None or not host.semantic_program_is_current_trusted(program)
        or not end_step_source_owner_shuffle_dependencies(program)
        or set(effect) - {"op", END_STEP_SOURCE_OWNER_SHUFFLE_FIELD, "reason", "_replacement_selections", "_runtime_source"}
        or not isinstance(snapshot, Mapping) or set(snapshot) != {"schema_version", "source", "owner"}
        or type(snapshot["schema_version"]) is not int or snapshot["schema_version"] != 1
        or thaw_value(snapshot) != thaw_value(item.context.get(END_STEP_SOURCE_OWNER_SHUFFLE_FIELD))
    ):
        raise ValueError("Source-owner shuffle lost its original resolving end-step occurrence")
    identity = ContinuousObjectIdentity.from_dict(snapshot["source"])
    owner = snapshot["owner"]
    if identity.object_id != item.source_object_id or type(owner) is not str or owner not in host.state.players:
        raise ValueError("Source-owner shuffle lost its original owner or source identity")
    if owner not in host.active_seats:
        return None
    card = host.state.cards.get(identity.object_id)
    # The library must still be shuffled when the expected object is unavailable (CR 701.24c).
    if card is None or card.zone != "battlefield" or card.phased_out or card.logical_object_id != identity.logical_object_id:
        return owner, None
    if card.owner != owner:
        raise ValueError("Source-owner shuffle's current object owner changed")
    return owner, card


def draw_source_owner_top_effects():
    return dict(_PRIVATE_DRAW), {**_SOURCE_OWNER_TOP, DRAW_SOURCE_OWNER_TOP_FIELD: 1}


def _is_draw_source_owner_top_move(effect):
    return isinstance(effect, Mapping) and DRAW_SOURCE_OWNER_TOP_FIELD in effect


def _valid_source_move(effect):
    return (type(effect.get(DRAW_SOURCE_OWNER_TOP_FIELD)) is int
            and effect == draw_source_owner_top_effects()[1])


def draw_source_owner_top_capabilities(effects, target_schema, active_zone, cost_schema, mechanics):
    if (len(effects) != 2 or target_schema is not None or active_zone != 'battlefield'
            or DRAW_SOURCE_OWNER_TOP_MECHANIC not in mechanics or not has_exact_tap_price(cost_schema)):
        return ()
    draw, move = effects
    if (draw != _PRIVATE_DRAW or type(draw.get('count')) is not int or draw.get('private') is not True
            or not _valid_source_move(move)):
        return ()
    from .public_zone_move_capability_shapes import fixed_owner_zone_move_node_capabilities

    required = fixed_owner_zone_move_node_capabilities(
        effects=(_SOURCE_OWNER_TOP,), target_schema=None, mechanic_ids=(FIXED_OWNER_ZONE_MOVE_MECHANIC,),
    )
    return (*required, DRAW_SOURCE_OWNER_TOP_CAPABILITY, 'zone.draw.library_to_hand') if required else ()


def bind_draw_source_owner_top_move(item, effect):
    if not _is_draw_source_owner_top_move(effect):
        return effect
    if not _valid_source_move(effect) or item.kind != 'activated_ability':
        raise ValueError('The source library move requires its original activated result')
    return dict(_SOURCE_OWNER_TOP)


def is_closed_draw_source_owner_top_program(program):
    if DRAW_SOURCE_OWNER_TOP_CAPABILITY not in program.capability_dependencies:
        return False
    return is_closed_native_program(owner_library_position_runtime_dependencies, program)


OWNER_POSITION_ENTRY_TEMPLATE = "entry-optional-other-nonland-owner-position-v1"
_ENTRY_MECHANIC = "optional-other-nonland-owner-position-entry"
_ENTRY_DEPENDENCIES = (
    "trigger.event.normalized_zone_change", "trigger.effect.fixed_event",
    "trigger.placement.apnap", "zone.change.destination_replacement",
)


def owner_library_position_entry():
    schema = {
        "zones": ["battlefield"], "categories": ["permanent"], "types_none": ["land"],
        "source_exclusion": True, "up_to": 1,
    }
    effect = {
        "op": OWNER_LIBRARY_POSITION_OPERATION, "schema_version": 1,
        "card": "$target.0", "player": target_owner_reference(),
    }
    mechanics = (
        "cr-603-handling-triggered-abilities", _ENTRY_MECHANIC, "cr-115-targets",
        "fixed-public-zone-move", FIXED_OWNER_ZONE_MOVE_MECHANIC,
        OWNER_LIBRARY_POSITION_MECHANIC, TARGET_OWNER_INFORMATION_MECHANIC,
    )
    return (effect,), schema, mechanics


def is_closed_owner_library_position_entry_program(program):
    return (program.provenance.get("template_id") == OWNER_POSITION_ENTRY_TEMPLATE
            and is_closed_native_program(owner_library_position_runtime_dependencies, program))


def owner_library_entry_declined(host, item, raw_effect):
    """Skip the dependent owner lookup only when no target was announced."""
    if (raw_effect.get("op") != OWNER_LIBRARY_POSITION_OPERATION or item.targets
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}):
        return False
    context = item.context
    groups = context.get("target_groups")
    parent = context.get("copied_from_stack")
    if (context.get("currently_resolving") is not True or context.get("targets_revalidated") is not True
            or context.get("targets_chosen_at_creation") is not True or item.modes
            or context.get("target_snapshots") != {} or not isinstance(groups, Mapping)
            or any(refs != [] for refs in groups.values())
            or ("copied_from_stack" in context and (type(parent) is not str or not parent or parent == item.ref))
            or (item.kind == "triggered_ability_copy" and not parent)):
        return False
    program = host.semantics.get(item.semantic_key)
    return bool(program and is_closed_owner_library_position_entry_program(program)
                and host.semantic_program_is_current_trusted(program)
                and freeze_value(raw_effect) == freeze_value(program.effects[0]))


def owner_library_position_node_capabilities(*, effects, target_schema, mechanic_ids):
    if len(effects) != 1 or not isinstance(target_schema, Mapping):
        return ()
    schema = thaw_value(freeze_value(target_schema))
    if schema.get("zones") != ["battlefield"]:
        return ()
    mechanics = set(mechanic_ids)
    if not {OWNER_LIBRARY_POSITION_MECHANIC, TARGET_OWNER_INFORMATION_MECHANIC,
            FIXED_OWNER_ZONE_MOVE_MECHANIC, "cr-115-targets"} <= mechanics:
        return ()
    leaf, = effects
    if (not isinstance(leaf, Mapping) or set(leaf) != {"op", "schema_version", "card", "player"}
            or leaf["op"] != OWNER_LIBRARY_POSITION_OPERATION
            or type(leaf["schema_version"]) is not int or leaf["schema_version"] != 1
            or leaf["card"] != "$target.0"):
        return ()
    try:
        if owner_reference_index(leaf["player"]) != 0:
            return ()
    except (TypeError, ValueError):
        return ()
    from .public_zone_move_capability_shapes import fixed_owner_zone_move_node_capabilities

    owners = set()
    if _ENTRY_MECHANIC in mechanics:
        _, expected, coverage = owner_library_position_entry()
        if (schema != expected or type(schema.get("up_to")) is not int
                or schema.get("source_exclusion") is not True or not set(coverage) <= mechanics):
            return ()
        # The move sees the one surviving announced object, never a range.
        schema.pop("up_to")
        schema["count"] = 1
        owners.update(_ENTRY_DEPENDENCIES)
    for position in ("top", "bottom"):
        move = {"op": "move", "card": "$target.0", "destination": "library", "position": position}
        required = fixed_owner_zone_move_node_capabilities(
            effects=(move,), target_schema=schema, mechanic_ids=mechanics,
        )
        if not required:
            return ()
        owners.update(required)
    return tuple(sorted(owners | {OWNER_LIBRARY_POSITION_CAPABILITY, TARGET_OWNER_INFORMATION_CAPABILITY,
                                  "target.revalidate_resolution"}))


def owner_library_position_runtime_dependencies(program):
    from .ordered_source_owner_hand_entry import ordered_source_owner_hand_entry_dependencies

    if required := ordered_source_owner_hand_entry_dependencies(program):
        return required
    if required := end_step_source_owner_shuffle_dependencies(program):
        return required
    from .effect_shape_walkers import nested_effects
    marked = [effect for effect in nested_effects((*program.effects, *getattr(program, 'handlers', ())))
              if _is_draw_source_owner_top_move(effect)]
    if marked or DRAW_SOURCE_OWNER_TOP_CAPABILITY in program.capability_dependencies:
        required = draw_source_owner_top_capabilities(program.effects, program.target_schema, program.active_zone,
                                                     program.cost_schema, program.coverage)
        if (not required or len(marked) != 1 or program.event != 'activate' or program.event_condition is not None
                or program.provenance.get('granted_only') is True or len(program.handlers) != 1):
            raise ValueError('Draw and source placement require the original ordinary tap activation')
        from ..compiler.activated_costs import activated_ability_cost
        from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

        ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
        if (ability.builtin_semantic_key != program.key or ability.zones != ('battlefield',) or ability.mana_ability
                or ability.target_schema is not None or not has_exact_tap_price(activated_ability_cost(ability))):
            raise ValueError('The activation catalog changed the source placement price or target scope')
        return required

    positions = [effect for effect in nested_effects((*program.effects, *getattr(program, "handlers", ())))
                 if effect.get("op") == OWNER_LIBRARY_POSITION_OPERATION]
    entry = program.provenance.get("template_id") == OWNER_POSITION_ENTRY_TEMPLATE
    if entry or _ENTRY_MECHANIC in program.coverage:
        if (not entry or _ENTRY_MECHANIC not in program.coverage or len(program.effects) != 1
                or not positions or not program.ability_id.startswith("trigger:")
                or (program.event, program.active_zone) != ("permanent.enter.self", "battlefield")
                or program.event_condition is not None or program.cost_schema is not None
                or program.handlers or program.destination is not None or program.trigger_limit is not None
                or program.provenance.get("granted_only") is True):
            raise ValueError("Optional owner placement requires the original self-entry trigger")
    if not positions:
        return ()
    if len(positions) != 1 or not program.effects or positions[0] != program.effects[0]:
        raise ValueError("Owner library placement requires one original announced target")
    required = owner_library_position_node_capabilities(
        effects=(program.effects[0],), target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if not required:
        raise ValueError("Owner library placement lacks its complete target and choice authority")
    return required
