"""Resolve a fixed fallback when the printed qualified Mill move is unchosen."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..fixed_token_production import treasure_token_effect
from ..public_quantity_reductions import public_mana_value
from ..replacement.immutable import FrozenMap
from .qualified_mill_hand import CAPABILITY as QUALIFIED_CAPABILITY
from .qualified_mill_hand import QualifiedMillHandToHand, original_entry_event_is_closed

CAPABILITY = "zone.mill.committed_qualified_hand_choice_fallback"
MECHANIC = "committed-qualified-mill-hand-choice-fallback"
KIND = "choose_one_qualified_milled_card_or_fixed_fallback"
VERSION = 5
TEMPLATE = "committed-qualified-mill-hand-choice-fallback-v5"
SELECTORS = {
    "land card": "land",
    "artifact card": "artifact",
    "creature card": "creature",
    "noncreature, nonland card": "noncreature_nonland",
    "plains card or a creature card with mana value 3 or less": "plains_or_low_creature",
}
DEPENDENCIES = (CAPABILITY, QUALIFIED_CAPABILITY, "zone.mill.fixed",
                "zone.mill.committed_public_cards", "zone.change.destination_replacement")
_COUNTER = FrozenMap({"op": "place_counters", "card": "$source.zone_object", "counter": "+1/+1",
                      "amount": 1, "source": "$source"})


@dataclass(frozen=True, slots=True)
class MillHandChoiceWithFallback(QualifiedMillHandToHand):
    count: int = 3
    selector: str = "land"
    fallback: str = "counter"
    schema_version = VERSION
    kind = KIND

    def __post_init__(self):
        if (type(self.count) is not int or self.count != 3
                or type(self.selector) is not str or self.selector not in SELECTORS.values()
                or type(self.fallback) is not str or self.fallback not in {"counter", "treasure"}
                or self.fallback == "treasure" and self.selector != "land"):
            raise ValueError("The Mill fallback needs its fixed printed selector and result")

    @property
    def minimum(self):
        return int(self.fallback == "treasure")

    @property
    def prompt(self):
        if self.minimum:
            return "Put one eligible card from the committed Mill into your hand."
        return "You may put one eligible card from the committed Mill into your hand."

    @property
    def dependencies(self):
        rider = "token.creation.fixed_definition" if self.minimum else "counter.producer.fixed_effect"
        return (*DEPENDENCIES, rider)

    def to_dict(self):
        return {"schema_version": self.schema_version, "kind": self.kind,
                "count": self.count, "selector": self.selector, "fallback": self.fallback}

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping) or set(value) != {"schema_version", "kind", "count", "selector", "fallback"}
                or type(value["schema_version"]) is not int or value["schema_version"] != VERSION
                or value["kind"] != KIND):
            raise ValueError("The Mill fallback instruction has a closed versioned shape")
        return cls(value["count"], value["selector"], value["fallback"])

    def eligible(self, types, subtypes=(), mana_value=None):
        if self.selector == "noncreature_nonland":
            return not {"creature", "land"}.intersection(types)
        if self.selector == "plains_or_low_creature":
            if "plains" in subtypes:
                return True
            if "creature" not in types:
                return False
            try:
                return public_mana_value({"mana_value": mana_value}) <= 3
            except ValueError:
                return False
        return self.selector in types

    def receipt(self, candidates):
        return {"schema_version": self.schema_version, "count": self.count, "selector": self.selector,
                "fallback": self.fallback, "candidates": candidates}

    def no_selection_effects(self):
        return (FrozenMap(treasure_token_effect(1)),) if self.minimum else (_COUNTER,)


def is_fallback_mill_effect(effect):
    followup = effect.get("followup")
    return effect.get("op") == "mill" and isinstance(followup, Mapping) and followup.get("kind") == KIND


def mill_fallback_node_capabilities(effects, target_schema):
    if len(effects) != 1 or target_schema is not None or not is_fallback_mill_effect(effects[0]):
        return ()
    mill, = effects
    try:
        spec = MillHandChoiceWithFallback.from_dict(mill["followup"])
    except (TypeError, ValueError, KeyError):
        return ()
    if type(mill.get("count")) is int and FrozenMap(mill) == FrozenMap(spec.effect()):
        return spec.dependencies
    return ()


def mill_fallback_program_dependencies(program, marked):
    required = mill_fallback_node_capabilities(marked, program.target_schema)
    if (not required or tuple(program.effects) != marked or program.trigger_limit is not None
            or program.cost_schema is not None or program.handlers or program.destination is not None
            or program.active_zone != "battlefield" or not original_entry_event_is_closed(program)):
        raise ValueError("The fixed Mill fallback requires its one original battlefield entry result")
    return required


def is_closed_fallback_program(program):
    if not program.effects or not is_fallback_mill_effect(program.effects[0]):
        return False
    try:
        required = mill_fallback_program_dependencies(program, (program.effects[0],))
    except (TypeError, ValueError, KeyError):
        return False
    return set(required) <= set(program.capability_dependencies)


def fallback_move_requires_original_program(host, item, spec):
    if item.kind not in {"triggered_ability", "triggered_ability_copy"}:
        return False
    known = host.semantics.get(item.semantic_key) if item.semantic_key else None
    return (known is not None and is_closed_fallback_program(known)
            and host.semantic_program_is_current_trusted(known)
            and FrozenMap(known.effects[0]["followup"]) == FrozenMap(spec.to_dict()))
