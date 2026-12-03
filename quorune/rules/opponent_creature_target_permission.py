"""Current spell and ability targeting permissions for opponents' creatures."""

from collections.abc import Mapping

from ..ability_fragments import StaticComponentSpec
from ..characteristic_evaluation import type_parts


EVENT = "target.opponent-creature.permission"
HANDLER = "rule.target.opponent-creature-hexproof-ward.v1"
CAPABILITY = "target.permission.opponent_creature_hexproof_ward"


def descriptor():
    return {"handler_id": HANDLER, "schema_version": 1, "event": EVENT}


def validate(raw):
    if not isinstance(raw, Mapping) or dict(raw) != descriptor() or type(raw["schema_version"]) is not int:
        raise ValueError("Opponent creature targeting permission requires its exact current descriptor")
    return True


def opposing_creature_permission_applies(host, target, effective):
    """Query the current rule for the target incarnation regardless of the targeting actor."""
    if target.zone != "battlefield" or target.phased_out or target.controller not in host.active_seats:
        return False
    programs = {program.key: program for program in host.semantics.programs_for_event(EVENT)}
    if not programs or "creature" not in type_parts(str(effective.get("type_line") or ""))[0]:
        return False
    for source in host.state.cards.values():
        if (source.zone != "battlefield" or source.phased_out or source.controller == target.controller
                or source.controller not in host.active_seats):
            continue
        for fragment in host._effective_ability_fragments(source):
            if not isinstance(fragment, StaticComponentSpec):
                continue
            program = programs.get(fragment.semantic_key)
            if (program is None or program.active_zone != "battlefield" or program.effects
                    or program.target_schema is not None or program.event_condition is not None
                    or len(program.handlers) != 1 or not host.semantic_program_is_current_trusted(program)):
                continue
            if validate(program.handlers[0]):
                return True
    return False
