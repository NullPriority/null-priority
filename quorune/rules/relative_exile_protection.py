"""Native source-relative exile and retained battlefield-color protection."""

from ..native_rules import native
RelativeExileProtection = native.RelativeExileProtection
from ..errors import GameRuleError
from ..replacement_effects import ReplacementChoiceRequired
from .rdup_5_common import is_closed_native_program

FIELD = "relative_exile_color_protection"
CAPABILITY = "zone.exile.greater_source_power_legendary_color_protection"
MECHANIC = "greater-source-power-exile-color-protection"


def relative_exile_protection_template(binding, body):
    return RelativeExileProtection.compile(binding, body)


def relative_exile_protection_entry_template(body):
    return RelativeExileProtection.compile_entry(body)


def relative_exile_protection_node_capabilities(*, effects, target_schema, mechanic_ids, **_):
    return RelativeExileProtection.node(effects, target_schema, mechanic_ids)


def relative_exile_protection_runtime_dependencies(program):
    return RelativeExileProtection.runtime(program)


def is_closed_relative_exile_protection_program(program):
    return is_closed_native_program(relative_exile_protection_runtime_dependencies, program)


def bind_relative_exile_protection(host, item, raw):
    try:
        return RelativeExileProtection.bind(host, item, raw)
    except (ValueError, TypeError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc


def validate_relative_exile(effect):
    return RelativeExileProtection.validate_exile(effect)


def apply_relative_exile(host, effect, *, actor, reason):
    try:
        return RelativeExileProtection.apply_exile(host, effect, actor, reason)
    except ReplacementChoiceRequired:
        raise
    except (ValueError, TypeError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc


def apply_relative_exile_protection(host, effect, *, actor):
    try:
        return RelativeExileProtection.apply_protect(host, effect, actor)
    except (ValueError, TypeError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
