"""Group committed library-to-graveyard arrivals by owner and printed condition."""

from dataclasses import dataclass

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


def arrival_program_dependencies(program):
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


def dispatch_grouped_library_arrivals(host, occurrences, *, trigger_batch):
    dispatch_grouped_library_creature_arrivals(host, occurrences, trigger_batch=trigger_batch)
    _dispatch_grouped_library_arrival(host, occurrences, LAND_RETURN, trigger_batch=trigger_batch)


def dispatch_grouped_library_creature_arrivals(host, occurrences, *, trigger_batch):
    _dispatch_grouped_library_arrival(host, occurrences, CREATURE_RETURN, trigger_batch=trigger_batch)


def _dispatch_grouped_library_arrival(host, occurrences, family, *, trigger_batch):
    from .event_subscriptions import event_has_capability_subscriber

    groups = {}
    for occurrence in occurrences:
        if (occurrence.origin != "library" or occurrence.destination != "graveyard"
                or not occurrence.card_object or occurrence.token):
            continue
        types = sealed_public_characteristic_facts(occurrence.current_characteristics)["types"]
        if family.card_type in types:
            groups.setdefault(occurrence.owner, []).append({
                "ref": occurrence.card_ref, "logical_id": occurrence.current_logical_object_id,
                "counter": occurrence.zone_change_counter,
            })
    if not groups or not event_has_capability_subscriber(host, family.event, family.dependencies[0]):
        return
    for owner in host.apnap_order():
        if group := groups.get(owner):
            host._dispatch_semantic_event(
                family.event, {"owner": owner, family.event_field: group}, trigger_batch=trigger_batch,
            )
