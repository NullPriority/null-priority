"""Native authority for one controlled-creature combat recipient's goad set."""

from _quorune_rules_native import CombatRecipientGoad

CAPABILITY = "combat.goad.combat_damage_recipient_creatures"
MECHANIC = "combat-recipient-creature-goad"


def combat_recipient_condition():
    return CombatRecipientGoad.condition()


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
