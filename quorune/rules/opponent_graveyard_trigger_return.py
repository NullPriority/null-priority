"""One optional announced creature card per opponent's public graveyard."""

from collections.abc import Mapping

from ..replacement.immutable import FrozenMap


CAPABILITY = "zone.reanimate.opponent_graveyard_target_groups"
MECHANIC = "fixed-per-player-target-set"
FIELD = "opponent_graveyard_trigger_return"
SCHEMA_FIELD = "opponent_graveyard_target_groups"
ROLE_SEATS = "opponent_graveyard_announcement_seats"
ARRIVAL_SCHEMA = "opponent_graveyard_arrival_groups"
ARRIVAL_CAPABILITY = "spell.assimilate.each_opponent_graveyard_died_this_turn"
ARRIVAL_DEPENDENCIES = (
    ARRIVAL_CAPABILITY, "target.set.one_per_player", "target.revalidate_resolution",
    "zone.change.destination_replacement", "counter.producer.effect_entry",
    "counter.placement.quantity_replacement", "trigger.event.normalized_zone_change", "trigger.placement.apnap",
)
DEPENDENCIES = (CAPABILITY, "target.set.one_per_player", "target.revalidate_resolution",
                "zone.move.fixed_public_set", "zone.change.destination_replacement",
                "trigger.event.normalized_zone_change", "trigger.placement.apnap")


def _graveyard_group():
    return {"id": "opponent_graveyard", "zones": ["graveyard"], "categories": ["card"],
            "types_any": ["creature"], "token": False, "owner_relation": "opponent", "min": 0, "max": 1}


def opponent_graveyard_target_schema():
    return {SCHEMA_FIELD: True, "globally_distinct": True, "groups": [_graveyard_group()]}


def opponent_arrival_target_schema():
    from ..target_history import GRAVEYARD_BATTLEFIELD_ARRIVAL_FIELD

    group = {**_graveyard_group(), GRAVEYARD_BATTLEFIELD_ARRIVAL_FIELD: True}
    return {ARRIVAL_SCHEMA: True, "globally_distinct": True, "groups": [group]}


def is_opponent_arrival_schema(schema):
    from ..target_history import GRAVEYARD_BATTLEFIELD_ARRIVAL_FIELD

    if (not isinstance(schema, Mapping) or schema.get(ARRIVAL_SCHEMA) is not True
            or schema.get("globally_distinct") is not True
            or FrozenMap(schema) != FrozenMap(opponent_arrival_target_schema())):
        return False
    group, = schema["groups"]
    return (type(group["min"]) is int and type(group["max"]) is int and group["token"] is False
            and group[GRAVEYARD_BATTLEFIELD_ARRIVAL_FIELD] is True)


def bind_opponent_arrival_targets(host, controller, schema):
    """Freeze one role per live opponent at announcement, shared by offers and commands."""
    from ..team import TeamLedger

    seats = tuple(host.active_seats)
    if not is_opponent_arrival_schema(schema) or controller not in seats:
        raise ValueError("Malformed current-turn opponent graveyard targets")
    teams = TeamLedger.read(host.state)
    context = {ROLE_SEATS: [seat for seat in seats if teams.are_opponents(controller, seat)]}
    return bind_opponent_graveyard_target_schema(schema, context, seats)


def validate_opponent_arrival_stack_schema(program, item, schema, seats):
    """Copies inherit the announced roles. Never derive new ones from the resolving controller."""
    from ..target_history import GRAVEYARD_BATTLEFIELD_ARRIVAL_FIELD
    from ..replacement.immutable import thaw_value
    from ..util import stable_json

    template = getattr(program, "target_schema", None)
    if not (isinstance(template, Mapping) and ARRIVAL_SCHEMA in template):
        if isinstance(schema, Mapping) and (ARRIVAL_SCHEMA in schema or any(
            isinstance(group, Mapping) and group.get("owner_relation") == "opponent"
            and GRAVEYARD_BATTLEFIELD_ARRIVAL_FIELD in group for group in schema.get("groups") or ()
        )):
            raise ValueError("An opponent arrival override needs its original spell")
        return
    if (item.kind not in {"spell", "spell_copy"} or not is_opponent_arrival_schema(template)
            or "target_schema_override" not in item.context or not isinstance(schema, Mapping)):
        raise ValueError("Missing original opponent graveyard roles")
    groups = item.context.get("target_groups")
    snapshots = item.context.get("target_snapshots")
    if not isinstance(groups, Mapping) or not isinstance(snapshots, Mapping):
        raise ValueError("Missing announced graveyard targets")
    roles = [seat for seat in seats if f"seat_{seat.casefold()}" in groups]
    expected = bind_opponent_graveyard_target_schema(template, {ROLE_SEATS: roles}, seats)
    if (len(roles) != len(groups) or stable_json(thaw_value(schema)) != stable_json(expected)
            or stable_json(thaw_value(item.context["target_schema_override"])) != stable_json(expected)):
        raise ValueError("Changed opponent graveyard roles")
    announced = []
    for group in expected["groups"]:
        chosen = groups[group["id"]]
        if not isinstance(chosen, (tuple, list)) or len(chosen) > 1:
            raise ValueError("Only one target may be announced per opposing graveyard")
        for ref in chosen:
            snapshot = snapshots.get(ref) if type(ref) is str else None
            if (not isinstance(snapshot, Mapping) or snapshot.get("owner") != group["owner_seat"]
                    or snapshot.get("zone") != "graveyard" or snapshot.get("ref") != ref
                    or snapshot.get("category") != "card" or "stack_id" in snapshot
                    or type(snapshot.get("object_id")) is not str or not snapshot["object_id"]
                    or type(snapshot.get("zone_change_counter")) is not int or snapshot["zone_change_counter"] < 0):
                raise ValueError("Changed opposing graveyard target")
            announced.append(ref)
    if (len(set(announced)) != len(announced) or set(snapshots) != set(announced)
            or len(item.targets) != len(announced)
            or any(now != original and not (now is None and item.context.get("targets_revalidated") is True)
                   for now, original in zip(item.targets, announced))):
        raise ValueError("Changed opponent graveyard target slots")


def opponent_graveyard_return_effect():
    return {"op": "choose_option", "player": "$controller", FIELD: 1, "cards": "$targets"}


def is_opponent_graveyard_return(effect):
    return isinstance(effect, Mapping) and FIELD in effect


SPELL_SCHEMA = "opponent_graveyard_spell_groups"


def opponent_spell_target_schema():
    group = {**_graveyard_group(), "types_any": ["instant", "sorcery"]}
    return {SPELL_SCHEMA: True, "globally_distinct": True, "groups": [group]}


def is_opponent_spell_schema(schema):
    if (not isinstance(schema, Mapping) or schema.get(SPELL_SCHEMA) is not True
            or schema.get("globally_distinct") is not True
            or FrozenMap(schema) != FrozenMap(opponent_spell_target_schema())):
        return False
    group, = schema["groups"]
    return type(group["min"]) is int and type(group["max"]) is int and group["token"] is False


def _uses_role_template(schema):
    return isinstance(schema, Mapping) and (SCHEMA_FIELD in schema or SPELL_SCHEMA in schema)


def _is_role_template(schema):
    if (not isinstance(schema, Mapping) or schema.get(SCHEMA_FIELD) is not True
            or schema.get("globally_distinct") is not True
            or FrozenMap(schema) != FrozenMap(opponent_graveyard_target_schema())):
        return False
    group, = schema["groups"]
    return type(group["min"]) is int and type(group["max"]) is int and group["token"] is False


def opponent_graveyard_trigger_context(schema, *, controller, seats):
    if not _uses_role_template(schema):
        return {}
    if not (_is_role_template(schema) or is_opponent_spell_schema(schema)):
        raise ValueError("Malformed opponent graveyard target groups")
    return {ROLE_SEATS: [seat for seat in seats if seat != controller]}


def bind_opponent_graveyard_target_schema(schema, context, seats):
    if not _uses_role_template(schema) and not (isinstance(schema, Mapping) and ARRIVAL_SCHEMA in schema):
        return schema
    roles = context.get(ROLE_SEATS)
    if (not (_is_role_template(schema) or is_opponent_spell_schema(schema) or is_opponent_arrival_schema(schema))
            or not isinstance(roles, (list, tuple)) or not roles
            or any(type(seat) is not str or seat not in seats for seat in roles)
            or len(set(roles)) != len(roles)):
        raise ValueError("Opponent graveyard targeting lost its original role seats")
    return {"globally_distinct": True,
            "groups": [{**schema["groups"][0], "id": f"seat_{seat.casefold()}", "owner_seat": seat}
                       for seat in roles]}


def opponent_graveyard_return_node_capabilities(effects, target_schema, mechanic_ids):
    if (MECHANIC not in mechanic_ids or not _is_role_template(target_schema)
            or len(effects) != 1 or type(effects[0].get(FIELD)) is not int
            or FrozenMap(effects[0]) != FrozenMap(opponent_graveyard_return_effect())):
        return ()
    return DEPENDENCIES


def opponent_graveyard_return_program_dependencies(program):
    from .effect_shape_walkers import nested_effects

    if (not (isinstance(program.target_schema, Mapping) and SCHEMA_FIELD in program.target_schema)
            and CAPABILITY not in program.capability_dependencies
            and not any(is_opponent_graveyard_return(effect) for effect in nested_effects((program.effects, program.handlers)))):
        return ()
    required = opponent_graveyard_return_node_capabilities(program.effects, program.target_schema, program.coverage)
    if (not required or (program.event, program.active_zone) != ("permanent.enter.self", "battlefield")
            or program.event_condition is not None or program.cost_schema is not None or program.handlers
            or program.trigger_limit is not None):
        raise ValueError("Opponent graveyard return requires its whole original source-entry trigger")
    return required
