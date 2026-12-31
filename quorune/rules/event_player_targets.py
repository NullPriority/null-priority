"""Bind an original occurrence seat through the native target authority."""

from ..native_rules import native
EventPlayerTargets = native.EventPlayerTargets


DAMAGED_PLAYER_GRAVEYARD_EXILE_CAPABILITY = "zone.exile.damaged_player_graveyard_targets"
ORIGINAL_CASTER_TARGET_CAPABILITY = "target.player.other_than_original_spell_caster"
ORIGINAL_CASTER_TARGET_FIELD = "excluded_player_seat"
ORIGINAL_CASTER_ROLE = "$context.original_spell_caster"


def damaged_player_graveyard_schema():
    return EventPlayerTargets.damaged_schema()


def damaged_player_graveyard_effect():
    return EventPlayerTargets.damaged_effect()


def is_damaged_player_graveyard_exile(schema, effects):
    return EventPlayerTargets.closed_damage(schema, effects)


def is_source_combat_damage_player_binding(event, condition):
    return EventPlayerTargets.source_combat(event, condition)


def event_player_direct_target_schema(schema, effects):
    return EventPlayerTargets.direct(schema, effects)


def bound_event_player_controller_schema(schema, context):
    if schema and "$context.stack_controller" in (schema.get("controller_seat"), schema.get("owner_seat")):
        from .target_announcements import announcing_controller_destroy_result
        from ..replacement.immutable import thaw_value
        from ..util import stable_json

        if stable_json(thaw_value(schema)) != stable_json(announcing_controller_destroy_result()[1]):
            raise ValueError("The announcing controller requires one mandatory nonland target")
    return EventPlayerTargets.bind(schema, context)


def is_graveyard_type_opponent_upkeep_binding(event, condition):
    return EventPlayerTargets.upkeep(event, condition)


def event_player_target_runtime_dependencies(program):
    from .monarch_capability_shapes import monarch_equipment_dependencies

    if required := monarch_equipment_dependencies(program):
        return required
    from .paid_attack_counter_results import SOURCE_TAP, defender_target_dependencies
    if SOURCE_TAP in program.capability_dependencies:
        return defender_target_dependencies(program)
    return EventPlayerTargets.dependencies(program)


def first_cast_other_player_damage_node_capabilities(effects, target_schema, mechanics):
    return EventPlayerTargets.node(effects, target_schema, mechanics)
