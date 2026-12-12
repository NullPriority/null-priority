"""Current permanent components that retain a color of mana across step boundaries."""
from collections.abc import Mapping

from ..ability_fragments import StaticComponentSpec
from ..replacement.immutable import FrozenMap

RETENTION_EVENT = "mana.step.retention"
RETENTION_HANDLER = "rule.mana.step-color-retention.v1"
RETENTION_CAPABILITY = "mana.pool.static_color_retention"
ALL_PLAYERS = "all_players_keep_mana"
COLORLESS_REPLACEMENT = "controller_replaces_loss_with_colorless"


def retention_descriptor(color="R"):
    if color in (ALL_PLAYERS, COLORLESS_REPLACEMENT):
        return {"handler_id": RETENTION_HANDLER, "schema_version": 1, "event": RETENTION_EVENT, "mode": color}
    return {"handler_id": RETENTION_HANDLER, "schema_version": 1, "event": RETENTION_EVENT, "color": color}


def validate_retention_descriptor(descriptor):
    color = descriptor.get("color", descriptor.get("mode")) if isinstance(descriptor, Mapping) else None
    if (color not in ("R", "G", ALL_PLAYERS, COLORLESS_REPLACEMENT)
            or FrozenMap(descriptor) != FrozenMap(retention_descriptor(color))
            or type(descriptor["schema_version"]) is not int):
        raise ValueError("Mana retention requires an exact color, global retention or controller replacement")
    return color


def current_mana_retention(host):
    programs={program.key:program for program in host.semantics.programs_for_event(RETENTION_EVENT)}
    if not programs:
        return {}, frozenset()
    result={}
    converting = set()
    for source in host.state.cards.values():
        if source.zone!="battlefield" or source.phased_out or source.controller not in host.active_seats:
            continue
        for fragment in host._effective_ability_fragments(source):
            if not isinstance(fragment,StaticComponentSpec):
                continue
            program=programs.get(fragment.semantic_key)
            if program is None or not host.semantic_program_is_current_trusted(program):
                continue
            for handler in program.handlers:
                if handler.get("handler_id")==RETENTION_HANDLER:
                    mode = validate_retention_descriptor(handler)
                    if mode == ALL_PLAYERS:
                        for seat in host.active_seats:
                            result.setdefault(seat, set()).update("WUBRGC")
                    elif mode == COLORLESS_REPLACEMENT:
                        converting.add(source.controller)
                    else:
                        result.setdefault(source.controller, set()).add(mode)
    return result, frozenset(converting)
