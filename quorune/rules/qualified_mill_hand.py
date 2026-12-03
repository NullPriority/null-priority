"""Bounded public Mill hand selection over the canonical movement owner."""

from collections.abc import Mapping
from dataclasses import dataclass
import re

from ..external_entry_state_model import PERMANENT_CARD_TYPES
from ..replacement.immutable import FrozenMap, thaw_value
from ..util import ORDINARY_FIXED_MANA_PATTERN, mana_cost_to_vector
from .committed_mill_cards import PUBLIC_MILLED_CARDS_CAPABILITY
from .milled_creature_land_to_hand import MillCreatureLandToHand


CAPABILITY = "zone.mill.committed_qualified_hand_choice"
MECHANIC = "committed-qualified-mill-hand-choice"
KIND = "choose_one_qualified_milled_card_to_hand"
VERSION = 4
TEMPLATE = "committed-qualified-mill-hand-choice-v4"
SELECTORS = {
    "permanent card": "permanent",
    "creature card": "creature",
    "artifact, creature, or land card": "artifact_creature_land",
    "artifact or land card": "artifact_land",
    "instant or sorcery card": "instant_sorcery",
    "artifact creature card or vehicle card": "artifact_creature_vehicle",
    "hero or enchantment card": "hero_enchantment",
}
DEPENDENCIES = (
    CAPABILITY, "zone.mill.fixed", PUBLIC_MILLED_CARDS_CAPABILITY,
    "zone.change.destination_replacement",
)
GAIN_TWO = FrozenMap({"op": "life", "player": "$controller", "delta": 2})
_TYPES = {
    "permanent": PERMANENT_CARD_TYPES, "creature": frozenset({"creature"}),
    "artifact_creature_land": frozenset({"artifact", "creature", "land"}),
    "artifact_land": frozenset({"artifact", "land"}),
    "instant_sorcery": frozenset({"instant", "sorcery"}),
}
_SOURCE_EVENT = FrozenMap({"field": "card", "op": "eq", "value": "$source.ref"})
_ENTRY_EVENTS = frozenset({"permanent.enter", "creature.enter", "artifact.enter", "enchantment.enter"})
_PRICE = re.compile(rf"(?P<mana>{ORDINARY_FIXED_MANA_PATTERN}), (?P<action>\{{T\}}|Sacrifice this artifact)")


@dataclass(frozen=True, slots=True)
class QualifiedMillHandToHand(MillCreatureLandToHand):
    count: int = 1
    selector: str = "permanent"
    schema_version = VERSION
    kind = KIND
    maximum = 1
    dependencies = DEPENDENCIES
    prompt = "You may put one eligible card from the committed Mill into your hand."

    def __post_init__(self):
        if (type(self.count) is not int or not 1 <= self.count <= 5 or type(self.selector) is not str
                or self.selector not in SELECTORS.values()):
            raise ValueError("The qualified Mill needs a represented printed selector and fixed count")

    def to_dict(self):
        return {"schema_version": self.schema_version, "kind": self.kind,
                "count": self.count, "selector": self.selector}

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping) or set(value) != {"schema_version", "kind", "count", "selector"}
                or type(value["schema_version"]) is not int or value["schema_version"] != VERSION
                or value["kind"] != KIND):
            raise ValueError("The qualified Mill instruction has a closed versioned shape")
        return cls(value["count"], value["selector"])

    def eligible(self, types, subtypes=(), mana_value=None):
        if self.selector == "artifact_creature_vehicle":
            return {"artifact", "creature"} <= set(types) or "vehicle" in subtypes
        if self.selector == "hero_enchantment":
            return "hero" in subtypes or "enchantment" in types
        return bool(_TYPES[self.selector].intersection(types))

    def receipt(self, candidates):
        return {"schema_version": self.schema_version, "count": self.count, "selector": self.selector,
                "candidates": candidates}


def is_qualified_mill_effect(effect):
    followup = effect.get("followup")
    return effect.get("op") == "mill" and isinstance(followup, Mapping) and followup.get("kind") == KIND


def qualified_mill_node_capabilities(effects, target_schema):
    if len(effects) not in {1, 2} or target_schema is not None or not is_qualified_mill_effect(effects[0]):
        return ()
    mill = effects[0]
    try:
        spec = QualifiedMillHandToHand.from_dict(mill["followup"])
    except (TypeError, ValueError, KeyError):
        return ()
    if type(mill.get("count")) is not int or FrozenMap(mill) != FrozenMap(spec.effect()):
        return ()
    if len(effects) == 2:
        life = effects[1]
        if type(life.get("delta")) is not int or FrozenMap(life) != GAIN_TWO:
            return ()
        return (*DEPENDENCIES, "life.change.effect")
    return DEPENDENCIES


def supported_activation_price(value):
    if not isinstance(value, Mapping) or type(value.get("text")) is not str:
        return False
    parsed = _PRICE.fullmatch(value["text"])
    if not parsed:
        return False
    mana, unsupported = mana_cost_to_vector(parsed["mana"])
    actual = value.get("mana")
    flags = ("tap_source", "untap_source", "discard_source", "sacrifice_source", "exile_source")
    amounts = ("life_payment", "energy_payment")
    expected = {
        "text": value["text"], "mana": mana, "loyalty_delta": None, "complex_symbols": [],
        "source_counter_removal_cost": None, "choices": [], "uncompiled_costs": [],
        **dict.fromkeys(flags, False), **dict.fromkeys(amounts, 0),
        "tap_source": parsed["action"] == "{T}", "sacrifice_source": parsed["action"] == "Sacrifice this artifact",
    }
    return (not unsupported and isinstance(actual, Mapping) and all(type(amount) is int for amount in actual.values())
            and all(type(value.get(key)) is bool for key in flags)
            and all(type(value.get(key)) is int for key in amounts)
            and FrozenMap(value) == FrozenMap(expected))


def _activated_program_is_closed(program):
    from ..compiler.activated_costs import activated_ability_cost
    from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors

    if len(program.handlers) != 1 or not supported_activation_price(program.cost_schema):
        return False
    abilities = activated_abilities_from_descriptors(program.handlers)
    if len(abilities) != 1:
        return False
    ability, = abilities
    return (ability.builtin_semantic_key == program.key and program.ability_id == f"ability:{ability.ability_id}"
            and ability.zones == ("battlefield",) and not ability.mana_ability and not ability.sorcery_speed
            and not ability.activation_conditions and ability.activation_limit is None and ability.target_schema is None
            and activated_ability_cost(ability) == thaw_value(program.cost_schema))


def original_entry_event_is_closed(program):
    condition = FrozenMap(program.event_condition or {})
    return (program.event in _ENTRY_EVENTS and condition == _SOURCE_EVENT
            or program.event.endswith(".self") and program.event.removesuffix(".self") in _ENTRY_EVENTS
            and program.event_condition is None)


def qualified_mill_program_dependencies(program, marked):
    effects = tuple(program.effects)
    required = qualified_mill_node_capabilities(effects, program.target_schema)
    if len(marked) != 1 or not required or marked[0] != effects[0] or program.trigger_limit is not None:
        raise ValueError("Qualified Mill needs its original untargeted result and ordered steps")
    carrier = (program.event, program.active_zone)
    if (carrier == ("resolve", "stack") and program.cost_schema is None and not program.handlers
            and program.event_condition is None and program.destination in {None, "graveyard"}
            and program.ability_id.startswith("spell:")):
        return required
    if (carrier == ("activate", "battlefield") and program.destination is None and program.event_condition is None
            and len(effects) == 1 and _activated_program_is_closed(program)):
        return required
    if (program.active_zone == "battlefield" and program.destination is None and program.cost_schema is None
            and not program.handlers and len(effects) == 1):
        condition = FrozenMap(program.event_condition or {})
        if original_entry_event_is_closed(program) or (
            program.event == "creature.attacks" and condition == _SOURCE_EVENT
        ):
            return required
    raise ValueError("Qualified Mill requires its original fixed spell, attack, entry or paid activation")


def is_closed_qualified_program(program):
    if not program.effects or not is_qualified_mill_effect(program.effects[0]):
        return False
    try:
        required = qualified_mill_program_dependencies(program, (program.effects[0],))
    except (TypeError, ValueError, KeyError):
        return False
    return set(required) <= set(program.capability_dependencies)


def qualified_move_requires_original_program(host, item, spec):
    known = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if known is None or not is_closed_qualified_program(known) or not host.semantic_program_is_current_trusted(known):
        return False
    if FrozenMap(known.effects[0]["followup"]) != FrozenMap(spec.to_dict()):
        return False
    if known.event == "resolve":
        return item.kind in {"spell", "spell_copy"}
    if known.event == "activate":
        return item.kind in {"activated_ability", "activated_ability_copy"}
    return item.kind in {"triggered_ability", "triggered_ability_copy"}
