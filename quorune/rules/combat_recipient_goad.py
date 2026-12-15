"""Native authority for one controlled-creature combat recipient's goad set."""

from _quorune_rules_native import CombatRecipientGoad

CAPABILITY = "combat.goad.combat_damage_recipient_creatures"
MECHANIC = "combat-recipient-creature-goad"
EQUIPMENT_CAPABILITY = "combat.goad.self_or_equipped_combat_recipient"


def combat_recipient_condition():
    return CombatRecipientGoad.condition()


def equipment_combat_recipient_condition(text):
    return CombatRecipientGoad.equipment_binding_condition(text)


def capture_equipment_combat_recipient(host, source, program, event, context):
    if EQUIPMENT_CAPABILITY not in program.capability_dependencies:
        return {}
    return CombatRecipientGoad.capture_equipment(host, source, program, event, context)


def combat_recipient_goad_template(binding, body):
    return CombatRecipientGoad.compile(binding, body)


def combat_recipient_goad_node_capabilities(*, effects, target_schema, mechanic_ids, **_):
    return CombatRecipientGoad.node(effects, target_schema, mechanic_ids)


def combat_recipient_goad_runtime_dependencies(program):
    return CombatRecipientGoad.runtime(program)


def bind_combat_recipient_goad(host, item, effect):
    return CombatRecipientGoad.bind(host, item, effect)


def is_closed_combat_recipient_goad_program(program):
    try:
        required = combat_recipient_goad_runtime_dependencies(program)
    except (TypeError, ValueError, KeyError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)
