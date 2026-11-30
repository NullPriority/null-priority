"""Seal each player's spared permanents before a simultaneous sacrifice."""

from collections.abc import Mapping

from ..object_predicate import ObjectQuerySpec


KEEP_THREE_SACRIFICE_FIELD = "keep_three_then_sacrifice"
KEEP_UP_TO_TWO_SACRIFICE_FIELD = "keep_up_to_two_then_sacrifice"
KEEP_UP_TO_TWO_CAPABILITY = "choice.affected_player.keep_up_to_two_then_sacrifice"
KEEP_UP_TO_TWO_TEMPLATE = "opponent-end-step-keep-up-to-two-creatures-v1"
KEEP_UP_TO_TWO_VARIANT = "opponent_end_step_keep_up_to_two_creatures"


def opponent_end_step_retention_condition():
    return {"all": [
        {"field": "step", "op": "eq", "value": "end_step"},
        {"field": "player", "op": "ne", "value": "$source.controller"},
    ]}


def keep_up_to_two_sacrifice_effect(*, actor="$controller", player="$context.player"):
    return {
        "op": "choose_cards_apnap", "actor": actor, "players": [player], "zone": "battlefield",
        "predicate": ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)).to_dict(),
        "count": 2, "then": "sacrifice", KEEP_UP_TO_TWO_SACRIFICE_FIELD: 1,
        "prompt": "Choose up to two creatures you control to keep.",
    }


def keep_up_to_two_sacrifice_is_closed(effect, *, actor="$controller", player="$context.player"):
    from ..replacement.immutable import thaw_value

    return (isinstance(effect, Mapping)
            and type(effect.get(KEEP_UP_TO_TWO_SACRIFICE_FIELD)) is int
            and type(effect.get("count")) is int
            and thaw_value(effect) == keep_up_to_two_sacrifice_effect(actor=actor, player=player))


def keep_up_to_two_sacrifice_node_capabilities(effects, target_schema):
    if target_schema is not None or len(effects) != 1 or not keep_up_to_two_sacrifice_is_closed(effects[0]):
        return ()
    from .scheduled_player_shapes import SCHEDULED_PLAYER_CAPABILITY

    return (KEEP_UP_TO_TWO_CAPABILITY, SCHEDULED_PLAYER_CAPABILITY, "choice.affected_player.fixed_sacrifice",
            "trigger.placement.apnap", "zone.change.destination_replacement")


def keep_up_to_two_sacrifice_runtime_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..replacement.immutable import thaw_value
    from .effect_shape_walkers import contains_nested_key
    from .scheduled_player_shapes import SCHEDULED_PLAYER_DEPARTURE_COVERAGE

    if (not contains_nested_key((*program.effects, *program.handlers), KEEP_UP_TO_TWO_SACRIFICE_FIELD)
            and KEEP_UP_TO_TWO_CAPABILITY not in program.capability_dependencies
            and getattr(program, "provenance", {}).get("template_id") != KEEP_UP_TO_TWO_TEMPLATE):
        return ()
    required = keep_up_to_two_sacrifice_node_capabilities(program.effects, program.target_schema)
    if (not required or (program.event, program.active_zone) != ("step.begin", "battlefield")
            or thaw_value(program.event_condition) != opponent_end_step_retention_condition()
            or program.handlers or program.cost_schema is not None or program.trigger_limit is not None
            or not {CURRENT_ABILITY_FRAGMENT_COVERAGE, SCHEDULED_PLAYER_DEPARTURE_COVERAGE} <= set(program.coverage)):
        raise ValueError("Choosing up to two creatures requires the original opposing end-step trigger")
    return required


def keep_three_sacrifice_effect(*, lands_only: bool, actor: str = "$controller"):
    if type(lands_only) is not bool or type(actor) is not str or not actor:
        raise ValueError("Keep-three sacrifice requires its exact scope and resolving player")
    subject = "lands" if lands_only else "permanents"
    return {
        "op": "choose_cards_apnap", "actor": actor, "players": "all", "zone": "battlefield",
        "predicate": ObjectQuerySpec(zones=("battlefield",),
                                     types_all=("land",) if lands_only else ()).to_dict(),
        "count": 3, "then": "sacrifice", KEEP_THREE_SACRIFICE_FIELD: 1,
        "prompt": f"Choose three {subject} you control to keep.",
    }


def keep_three_sacrifice_scope(effect: Mapping, *, actor: str = "$controller"):
    if (effect.get(KEEP_THREE_SACRIFICE_FIELD) != 1
            or type(effect.get(KEEP_THREE_SACRIFICE_FIELD)) is not int
            or type(effect.get("count")) is not int):
        raise ValueError("Keep-three sacrifice requires the exact version and choice count")
    for lands_only in (False, True):
        if effect == keep_three_sacrifice_effect(lands_only=lands_only, actor=actor):
            return "land" if lands_only else "permanent"
    raise ValueError("Keep-three sacrifice changed the required set or player scope")


def unkept_permanents_in_apnap_order(player_order, offered, kept, current, *, quota=3, allow_fewer=False):
    order = tuple(player_order)
    if (type(allow_fewer) is not bool or type(quota) is not int or quota not in ((2,) if allow_fewer else (1, 3))
            or not order or len(order) != len(set(order)) or any(type(seat) is not str or not seat for seat in order)
            or any(not isinstance(table, Mapping) or set(table) != set(order)
                   for table in (offered, kept, current))):
        raise ValueError("Keep-up-to-two sacrifice requires its affected player's choice" if allow_fewer
                         else "Keep-three sacrifice requires a complete APNAP round")
    seen = set()
    unkept = []
    for seat in order:
        members = offered[seat]
        chosen = kept[seat]
        if (not isinstance(members, Mapping) or members != current[seat]
                or any(type(ref) is not str or not ref or type(identity) is not str or not identity
                       for ref, identity in members.items())
                or set(members) & seen):
            raise ValueError("A permanent or its current incarnation changed during the choice")
        seen.update(members)
        maximum = min(quota, len(members))
        if (not isinstance(chosen, (list, tuple)) or any(type(ref) is not str for ref in chosen)
                or not (len(chosen) <= maximum if allow_fewer else len(chosen) == maximum)
                or len(chosen) != len(set(chosen))
                or not all(ref in members for ref in chosen)):
            raise ValueError("Choose up to two objects from the affected player's set" if allow_fewer
                             else "Each player keeps exactly the available quota from their own set")
        protected = set(chosen)
        unkept.extend(ref for ref in sorted(members) if ref not in protected)
    return tuple(unkept)


KEEP_THREE_SACRIFICE_CAPABILITY = "choice.affected_player.keep_three_then_sacrifice"
KEEP_THREE_OFFERED_FIELD = "keep_three_offered_incarnations"
KEEP_UP_TO_TWO_OFFERED_FIELD = "keep_up_to_two_offered_incarnations"


def keep_three_sacrifice_node_capabilities(*, effects, target_schema, mechanic_ids):
    if (len(effects) != 1 or KEEP_THREE_SACRIFICE_FIELD not in effects[0] or target_schema is not None
            or not {"fixed-affected-player-sacrifice", "sacrifice"} <= set(mechanic_ids)):
        return ()
    from ..replacement.immutable import freeze_value, thaw_value

    try:
        keep_three_sacrifice_scope(thaw_value(freeze_value(effects[0])))
    except (TypeError, ValueError):
        return ()
    return (KEEP_THREE_SACRIFICE_CAPABILITY, "choice.affected_player.fixed_sacrifice",
            "zone.change.destination_replacement")


def keep_three_sacrifice_runtime_dependencies(program):
    from .effect_shape_walkers import contains_nested_key
    from ..replacement.immutable import freeze_value, thaw_value

    if not contains_nested_key((*program.effects, *getattr(program, "handlers", ())), KEEP_THREE_SACRIFICE_FIELD):
        return ()
    required = keep_three_sacrifice_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if not required or program.event_condition is not None or getattr(program, "handlers", ()):
        raise ValueError("A keep-three sacrifice requires one complete untargeted effect")
    scope = keep_three_sacrifice_scope(thaw_value(freeze_value(program.effects[0])))
    if scope == "land":
        if (not program.ability_id.startswith("trigger:") or program.event != "permanent.enter.self"
                or program.active_zone != "battlefield" or program.cost_schema is not None):
            raise ValueError("Keeping three lands requires the original source entry")
        return (*required, "trigger.event.normalized_zone_change", "trigger.placement.apnap")
    if not program.ability_id.startswith("spell:"):
        raise ValueError("Keeping three permanents requires the admitted resolving spell")
    return required
