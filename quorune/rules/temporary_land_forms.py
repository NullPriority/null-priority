"""Closed retaining land forms and their independently bound temporary grants."""

from dataclasses import dataclass

from ..activation_x import exact_mana_only_x_activation_cost
from ..characteristic_fragments import (
    CharacteristicQuantityScope, CharacteristicQuantitySpec, characteristic_quantity_capabilities,
)
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap
from ..resolution_characteristic_model import CHARACTERISTIC_OPERATION, FixedResolutionCharacteristicsSpec
from ..static_component_scope import GRANTED_STATIC_CHARACTERISTIC_CAPABILITY, GRANTED_STATIC_CHARACTERISTIC_EVENT

STRIKE = "During your turn, this creature has first strike."
COUNT = "This creature's power and toughness are each equal to the number of creature cards in your graveyard."
PUMP = "{X}: This creature gets +X/+0 until end of turn."
SWITCH = "{0}: Switch this creature's power and toughness until end of turn."
GRAVE_COUNT = CharacteristicQuantitySpec(
    CharacteristicQuantityScope.CONTROLLER_ZONE,
    query=ObjectQuerySpec(zones=("graveyard",), types_all=("creature",)), schema_version=2,
)
COUNT_TEMPLATE = "granted-controller-graveyard-creatures-base-v1"
TEMPLATE = "retaining-land-temporary-child-v1"


def grave_descriptor():
    from .granted_land_animation import HANDLER
    return {"handler_id": HANDLER, "schema_version": 1, "event": GRANTED_STATIC_CHARACTERISTIC_EVENT,
            "quantity": GRAVE_COUNT.to_dict()}


def grave_dependencies():
    from .granted_land_animation import CAPABILITY
    return (CAPABILITY, GRANTED_STATIC_CHARACTERISTIC_CAPABILITY, *characteristic_quantity_capabilities(GRAVE_COUNT))


@dataclass(frozen=True)
class Form:
    cost: str
    description: str
    quote: str
    colors: tuple
    stats: tuple

    @property
    def text(self):
        return (f'{self.cost}: Until end of turn, this land becomes a {self.description} creature '
                f'with "{self.quote}" It\'s still a land.')

    def effect(self):
        settings = FixedResolutionCharacteristicsSpec(
            card_types=("Creature",), creature_subtypes=("Plant", "Zombie") if self.quote == COUNT else ("Elemental",),
            colors=self.colors, retain_types=True, retain_creature_subtypes=True,
            base_power=self.stats[0], base_toughness=self.stats[1],
        )
        return {"op": CHARACTERISTIC_OPERATION, "schema_version": 2, "card": "$source.zone_object",
                "characteristics": settings.to_dict()}

    def accepts(self, fragment):
        value = fragment["value"]
        if self.quote in (STRIKE, COUNT):
            return (fragment["kind"] == "static_component" and value.get("schema_version") == 3
                    and value.get("event") == GRANTED_STATIC_CHARACTERISTIC_EVENT
                    and value.get("grant_timestamp") is None)
        cost, _, body = self.quote.partition(": ")
        return (fragment["kind"] == "granted_activated" and value["cost_text"] == cost
                and value["effect_text"] == body and not value["tap_source"] and not value["mana_ability"]
                and not value["sorcery_speed"] and not any(dict(value["mana"]).values())
                and value["schema_version"] == (7 if self.quote == PUMP else 1))


FORMS = (
    Form("{U}{R}", "2/1 blue and red Elemental", STRIKE, ("U", "R"), (2, 1)),
    Form("{1}{B}{R}", "2/2 black and red Elemental", PUMP, ("B", "R"), (2, 2)),
    Form("{2}{U}{R}", "1/4 blue and red Elemental", SWITCH, ("U", "R"), (1, 4)),
    Form("{3}{B}{G}", "black and green Plant Zombie", COUNT, ("B", "G"), (0, 0)),
)


def match_form(line):
    return next((form for form in FORMS if line.replace("’", "'") == form.text), None)


def dependencies(effects, target_schema, mechanics, cost):
    from .resolution_characteristic_shapes import fixed_resolution_characteristic_capabilities
    from .temporary_ability_grant import TEMPORARY_QUOTED_GRANT_CAPABILITY, decode_temporary_ability_grant
    from ..util import mana_cost_to_vector

    if target_schema is not None or len(effects) != 2 or not cost:
        return ()
    form = next((f for f in FORMS if f.cost == cost.get("text")), None)
    if (form is None or FrozenMap(effects[0]) != FrozenMap(form.effect())
            or any(cost.get(field) for field in ("tap_source", "untap_source", "sacrifice_source",
                "discard_source", "exile_source", "uncompiled_costs", "choices", "life_payment",
                "energy_payment", "source_counter_removal_cost", "complex_symbols"))
            or cost.get("mana") != mana_cost_to_vector(form.cost)[0]
            or any(type(amount) is not int for amount in cost["mana"].values())):
        return ()
    grant = effects[1]
    try:
        keywords, fragments = decode_temporary_ability_grant(grant, land_form=True)
        if (keywords or len(fragments) != 1 or grant["card"] != "$source.zone_object"
                or grant["exclude_source"] or grant["printed_only"] or not form.accepts(fragments[0])):
            return ()
    except (KeyError, TypeError, ValueError):
        return ()
    base = fixed_resolution_characteristic_capabilities(
        effects=effects[:1], target_schema=None, mechanic_ids=mechanics)
    extra = (GRANTED_STATIC_CHARACTERISTIC_CAPABILITY,) if form.quote in (COUNT, STRIKE) else ()
    return (*base, TEMPORARY_QUOTED_GRANT_CAPABILITY, *extra) if base else ()


def validate_child(program, lookup):
    if len(program.effects) != 2 or not program.cost_schema:
        return
    form = next((f for f in FORMS if f.cost == program.cost_schema.get("text")), None)
    if form is None or program.effects[0].get("op") != CHARACTERISTIC_OPERATION or not (
            program.effects[1].get("ability_fragments") or program.provenance.get("template_id") == TEMPLATE):
        return
    if (program.provenance.get("template_id") != TEMPLATE or program.event != "activate"
            or not dependencies(program.effects, program.target_schema, program.coverage, program.cost_schema)):
        raise ValueError("Invalid retaining source animation")
    value = program.effects[1]["ability_fragments"][0]["value"]
    child = lookup(value["semantic_key"])
    if (child is None or child.oracle_id != program.oracle_id or child.target_schema is not None
            or child.active_zone != "battlefield" or child.provenance.get("granted_only") is not True):
        raise ValueError("Missing recipient-only animation child")
    if form.quote == COUNT:
        valid = tuple(map(FrozenMap, child.handlers)) == (FrozenMap(grave_descriptor()),)
    elif form.quote == STRIKE:
        valid = len(child.handlers) == 1 and strike_descriptor(child.handlers[0])
    else:
        valid = (child.ability_id == value["ability_id"] and child.event == "activate"
                 and child.cost_schema and child.cost_schema["text"] == value["cost_text"]
                 and len(child.effects) == 1 and child.label.endswith(form.quote))
        if form.quote == PUMP:
            valid = valid and exact_mana_only_x_activation_cost(child.cost_schema)
        else:
            from .power_toughness_switch import is_power_toughness_switch
            valid = (valid and is_power_toughness_switch(child.effects[0])
                     and child.effects[0].get("card") == "$source.zone_object")
    if not valid:
        raise ValueError("Wrong animation child")


def strike_descriptor(descriptor):
    from ..continuous_conditions import FIXED_PUBLIC_STATE_CHARACTERISTICS_HANDLER_ID, FixedPublicStateConditionKind, FixedPublicStateConditionSpec
    from ..semantic_runtime.conditional_continuous import FixedPublicStateCharacteristicsHandler
    if descriptor.get("handler_id") != FIXED_PUBLIC_STATE_CHARACTERISTICS_HANDLER_ID or "recipient" in descriptor:
        return False
    node = FixedPublicStateCharacteristicsHandler().validate(descriptor)
    return (node.target_kind == "source" and not node.fragments and node.power == node.toughness == 0
            and node.abilities == ("First Strike",)
            and node.source_condition == FixedPublicStateConditionSpec(FixedPublicStateConditionKind.CONTROLLER_TURN))
