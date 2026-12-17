"""Group committed library-to-graveyard arrivals by owner and printed condition."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..native_rules import native
from ..replacement.immutable import FrozenMap
from ..zone_trigger_events import sealed_public_characteristic_facts
from .effect_shape_walkers import nested_effects


EVENT = "card.library_creature_graveyard_arrival.v1"
VARIANT = "one_or_more_owned_library_creature_graveyard_arrivals"
OPERATION = "choose_library_arrival_to_battlefield"
MECHANIC = "grouped-library-creature-arrival-return"
CAPABILITY = "trigger.event.owned_library_creature_arrival_group"
DEPENDENCIES = (CAPABILITY, "trigger.event.normalized_zone_change", "trigger.effect.fixed_event",
                "trigger.placement.apnap", "zone.change.destination_replacement", "variant.commander.zone_return")
EVENT_FIELD = "library_creature_arrivals"
LAND_EVENT = "card.library_land_graveyard_arrival.v1"
LAND_VARIANT = "one_or_more_owned_library_land_graveyard_arrivals"
LAND_OPERATION = "return_grouped_library_lands_tapped"
LAND_MECHANIC = "grouped-library-land-arrival-return"
LAND_CAPABILITY = "trigger.event.owned_library_land_arrival_group"
LAND_DEPENDENCIES = (LAND_CAPABILITY, *DEPENDENCIES[1:])
ANY_ORIGIN_LAND_EVENT = "card.owned_land_graveyard_arrival.v1"
ANY_ORIGIN_LAND_CAPABILITY = "trigger.event.owned_land_graveyard_arrival_group"
ANY_ORIGIN_LAND_DEPENDENCIES = (
    ANY_ORIGIN_LAND_CAPABILITY, "trigger.event.normalized_zone_change", "trigger.effect.fixed_event",
    "trigger.placement.apnap", "zone.draw.library_to_hand",
)


@dataclass(frozen=True, slots=True)
class LibraryArrivalReturn:
    card_type: str
    event: str
    variant: str
    operation: str
    mechanic: str
    dependencies: tuple[str, ...]
    event_field: str
    printed_result: str
    keep_graveyard_owner: bool = False

    def effect(self):
        return {"op": self.operation, "schema_version": 1, "player": "$controller",
                "arrivals": f"$context.{self.event_field}",
                **({"graveyard_owner": "$context.owner"} if self.keep_graveyard_owner else {})}


CREATURE_RETURN = LibraryArrivalReturn(
    "creature", EVENT, VARIANT, OPERATION, MECHANIC, DEPENDENCIES,
    EVENT_FIELD, "put one of them onto the battlefield.",
)
LAND_RETURN = LibraryArrivalReturn(
    "land", LAND_EVENT, LAND_VARIANT, LAND_OPERATION, LAND_MECHANIC, LAND_DEPENDENCIES,
    "library_land_arrivals", "put them onto the battlefield tapped.", keep_graveyard_owner=True,
)
RETURNS = (CREATURE_RETURN, LAND_RETURN)


def arrival_condition():
    return {"field":"owner","op":"eq","value":"$source.controller"}


def arrival_effect():
    return CREATURE_RETURN.effect()


def arrival_node_capabilities(effects, target_schema, mechanics, cost_schema):
    matches = tuple(family for family in RETURNS if family.mechanic in mechanics
                    or any(effect.get("op") == family.operation for effect in effects))
    if not matches:
        return None
    if (len(matches) != 1 or target_schema is not None or cost_schema is not None or len(effects) != 1
            or type(effects[0].get("schema_version")) is not int
            or FrozenMap(effects[0]) != FrozenMap(matches[0].effect())):
        return ()
    return matches[0].dependencies


_CREATURE_TOKEN_DEPENDENCIES = (
    CAPABILITY, "token.creation.fixed_definition", "trigger.event.normalized_zone_change",
    "trigger.effect.fixed_event", "trigger.placement.apnap",
)


def _library_arrival_creature_token_program_is_closed(program):
    if program.event != EVENT or len(program.effects) != 1:
        return False
    effect = program.effects[0]
    characteristics = effect.get("characteristics")
    if (effect.get("op") != "create_token" or type(effect.get("quantity")) is not int
            or not isinstance(characteristics, Mapping) or type(characteristics.get("literal_token_name_version")) is not int):
        return False
    expected = {"op": "create_token", "controller": "$controller", "name": "Zombie Token", "quantity": 1,
                "characteristics": {"type_line": "Token Creature — Zombie", "literal_token_name_version": 1,
                                    "colors": ["B"], "power": "2", "toughness": "2"}}
    if effect.get("name") == "Clue Token":
        from ..fixed_token_production import clue_token_effect

        expected = clue_token_effect(1)
    return native.native_closed_turn_result(
        program, ("trigger:", EVENT, "battlefield"), ((expected,), None, arrival_condition()),
        ("one_or_more_event_batch",),
    )


def arrival_program_dependencies(program):
    if _library_arrival_creature_token_program_is_closed(program):
        if program.effects[0].get("name") == "Clue Token":
            from ..fixed_token_production import INVESTIGATE_CAPABILITY_ID

            return (CAPABILITY, INVESTIGATE_CAPABILITY_ID, "trigger.event.normalized_zone_change",
                    "trigger.effect.fixed_event", "trigger.placement.apnap")
        return _CREATURE_TOKEN_DEPENDENCIES
    operations = {effect.get("op") for effect in nested_effects((program.effects, program.handlers))}
    matches = tuple(family for family in RETURNS if program.event == family.event
                    or family.mechanic in program.coverage or family.operation in operations)
    if not matches:
        return ()
    owned = arrival_node_capabilities(program.effects, program.target_schema, program.coverage, program.cost_schema)
    if (len(matches) != 1 or not owned or not program.ability_id.startswith("trigger:") or program.handlers
            or (program.event, program.active_zone) != (matches[0].event, "battlefield")
            or "one_or_more_event_batch" not in program.coverage
            or FrozenMap(program.event_condition or {}) != FrozenMap(arrival_condition())):
        raise ValueError("A library arrival return requires its original grouped battlefield trigger")
    return owned


FIRST_LAND_DEPENDENCIES = (
    *ANY_ORIGIN_LAND_DEPENDENCIES[:-1], "condition.history.graveyard_card_types", "token.creation.fixed_definition",
)


def first_land_condition():
    return {"all": [arrival_condition(), {"field": "first_owned_land_batch", "op": "eq", "value": True}]}


def owned_land_arrival_program_dependencies(program):
    if program.event != ANY_ORIGIN_LAND_EVENT and ANY_ORIGIN_LAND_CAPABILITY not in program.capability_dependencies:
        return ()
    if FrozenMap(program.event_condition or {}) == FrozenMap(first_land_condition()):
        from .controlled_creature_counter_tokens import _insect_token

        if not native.native_closed_turn_result(
            program, ("trigger:", ANY_ORIGIN_LAND_EVENT, "battlefield"),
            ((_insect_token("$controller", 1),), None, first_land_condition()), (),
        ):
            raise ValueError("First land arrival requires a fixed Insect token")
        return FIRST_LAND_DEPENDENCIES
    if (not native.owned_land_graveyard_draw_program(program, ANY_ORIGIN_LAND_EVENT)
            or FrozenMap(program.event_condition or {}) != FrozenMap(arrival_condition())):
        raise ValueError("Owned land arrival needs its exact group owner and fixed controller draw")
    return ANY_ORIGIN_LAND_DEPENDENCIES


def dispatch_grouped_owned_land_arrivals(host, occurrences, *, trigger_batch):
    from .event_subscriptions import event_has_capability_subscriber

    if not event_has_capability_subscriber(host, ANY_ORIGIN_LAND_EVENT, ANY_ORIGIN_LAND_CAPABILITY):
        return
    groups = native.grouped_physical_graveyard_arrivals(occurrences, sealed_public_characteristic_facts, None, "land")
    for owner in host.apnap_order():
        if group := groups.get(owner):
            payload = {"owner": owner, "owned_land_arrivals": group}
            history = getattr(host.state, "turn_history", None)
            if getattr(history, "graveyard_type_history_version", None) == 1:
                from ..turn_history import current_turn_history_events

                arrivals = current_turn_history_events(
                    history, turn_sequence=host.state.turn_sequence, kind="card_arrived_graveyard",
                )
                payload["first_owned_land_batch"] = native.first_owned_land_batch(arrivals, owner, group)
            host._dispatch_semantic_event(ANY_ORIGIN_LAND_EVENT, payload, trigger_batch=trigger_batch)


def dispatch_grouped_library_arrivals(host, occurrences, *, trigger_batch):
    dispatch_grouped_library_creature_arrivals(host, occurrences, trigger_batch=trigger_batch)
    _dispatch_grouped_library_arrival(host, occurrences, LAND_RETURN, trigger_batch=trigger_batch)


def dispatch_grouped_library_creature_arrivals(host, occurrences, *, trigger_batch):
    _dispatch_grouped_library_arrival(host, occurrences, CREATURE_RETURN, trigger_batch=trigger_batch)


def _dispatch_grouped_library_arrival(host, occurrences, family, *, trigger_batch):
    from .event_subscriptions import event_has_capability_subscriber

    if not event_has_capability_subscriber(host, family.event, family.dependencies[0]):
        return
    groups = native.grouped_physical_graveyard_arrivals(
        occurrences, sealed_public_characteristic_facts, "library", family.card_type,
    )
    for owner in host.apnap_order():
        if group := groups.get(owner):
            host._dispatch_semantic_event(
                family.event, {"owner": owner, family.event_field: group}, trigger_batch=trigger_batch,
            )
