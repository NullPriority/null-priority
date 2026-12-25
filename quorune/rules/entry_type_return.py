from __future__ import annotations

"""Read public characteristics from the original entered object."""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from ..native_rules import native
native_bound_land_entry_mana = native.native_bound_land_entry_mana
native_entry_has_land_subtype = native.native_entry_has_land_subtype
native_entry_land_mana_observation = native.native_entry_land_mana_observation
native_entry_observation_identifies = native.native_entry_observation_identifies
native_entry_observation_identity = native.native_entry_observation_identity

from ..continuous_effect_model import ContinuousObjectIdentity
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, freeze_value, thaw_value
from ..target_forms import SharedPermanentTypeScope
from ..trigger_processing import pin_trigger_context_entry
from .controlled_return import ControlledReturn, uses_shared_entry_return
from .landfall_plains_return import (
    LANDFALL_DAMAGE_MANA_CAPABILITY, landfall_damage_mana_subtype, landfall_return_effect,
    landfall_return_options, landfall_return_runtime_dependencies, uses_landfall_damage_mana, uses_landfall_return,
)


ENTRY_TYPE_RETURN_CONTEXT = "entry_type_return_entrant"
LANDFALL_RETURN_CONTEXT = "landfall_plains_return_entrant"
LANDFALL_MANA_CONTEXT = "landfall_damage_and_mana_entrant"
_PERMANENT_TYPES = SharedPermanentTypeScope.PERMANENT.types
_OBSERVATION_FIELDS = {"identity", "reference", "last_known_types"}


@dataclass(frozen=True, slots=True)
class EntryTypeReturnObservation:
    identity: ContinuousObjectIdentity
    reference: str
    last_known_types: tuple[str, ...] | None = None

    def __post_init__(self):
        if (not isinstance(self.identity, ContinuousObjectIdentity)
                or type(self.reference) is not str or not self.reference):
            raise ValueError("Shared entry return requires the entrant identity and reference")
        types = self.last_known_types
        if types is not None and (
            not isinstance(types, tuple) or any(type(value) is not str for value in types)
            or tuple(sorted(set(types))) != types or not set(types) <= _PERMANENT_TYPES
        ):
            raise ValueError("Shared entry return requires canonical last-known permanent types")

    def to_dict(self):
        return {
            "identity": self.identity.to_dict(), "reference": self.reference,
            "last_known_types": None if self.last_known_types is None else list(self.last_known_types),
        }

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping) or set(value) != _OBSERVATION_FIELDS:
            raise ValueError("Shared entry return lost its entrant observation")
        types = value["last_known_types"]
        if types is not None and not isinstance(types, (list, tuple)):
            raise ValueError("Shared entry return last-known types must be a sequence")
        return cls(ContinuousObjectIdentity.from_dict(value["identity"]), value["reference"],
                   None if types is None else tuple(types))

    def identifies(self, card):
        return native_entry_observation_identifies(card, self.reference, self.identity.object_id,
                                                   self.identity.logical_object_id)


@dataclass(frozen=True, slots=True)
class LandfallReturnObservation:
    entrant: EntryTypeReturnObservation
    last_known_was_plains: bool | None = None

    def to_dict(self):
        return {"entrant": self.entrant.to_dict(), "last_known_was_plains": self.last_known_was_plains}

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping) or set(value) != {"entrant", "last_known_was_plains"}:
            raise ValueError("Plains return lost its entrant observation")
        plains = value["last_known_was_plains"]
        if plains is not None and type(plains) is not bool:
            raise ValueError("Plains return requires a canonical last-known subtype fact")
        entrant = EntryTypeReturnObservation.from_dict(value["entrant"])
        if entrant.last_known_types is not None:
            raise ValueError("Plains return cannot substitute another entrant observation")
        return cls(entrant, plains)


def battlefield_entry_observation(event, context, *, expected_event="permanent.enter"):
    object_id = native_entry_observation_identity(event, expected_event, context)
    return EntryTypeReturnObservation(ContinuousObjectIdentity(object_id, context["card_object_identity"]),
                                      context.get("card"))


def shared_entry_return_trigger_context(program, event, context):
    if not any(uses_shared_entry_return(effect) for effect in program.effects):
        return {}
    observation = battlefield_entry_observation(event, context)
    if "artifact" in context["types"]:
        raise ValueError("Shared entry return requires a committed nonartifact permanent entry")
    return {ENTRY_TYPE_RETURN_CONTEXT: observation.to_dict()}


def landfall_return_trigger_context(program, event, context):
    if any(uses_landfall_damage_mana(effect) for effect in program.effects):
        landfall_return_runtime_dependencies(program)
        entrant = battlefield_entry_observation(event, context, expected_event="land.enter")
        if "land" not in context["types"]:
            raise ValueError("Damage then subtype mana requires a committed land entry")
        subtype = landfall_damage_mana_subtype(program.effects)
        return {LANDFALL_MANA_CONTEXT: {"schema_version": 1, "entrant": entrant.to_dict(), "subtype": subtype,
                                        "last_known_matches": None}}
    if not any(uses_landfall_return(effect) for effect in program.effects):
        return {}
    entrant = battlefield_entry_observation(event, context, expected_event="land.enter")
    if "land" not in context["types"]:
        raise ValueError("Plains return requires a committed land entry")
    return {LANDFALL_RETURN_CONTEXT: LandfallReturnObservation(entrant).to_dict()}


def battlefield_permanent_types(host, card):
    data = host._effective_card_data(card)
    types, _, _ = host._type_parts(str(data.get("type_line") or ""))
    return tuple(sorted(_PERMANENT_TYPES.intersection(types)))


def pin_entry_type_return_departures(host, cards, *, error_type=GameRuleError):
    departing = {card.object_id: card for card in cards if card.zone == "battlefield" and not card.phased_out}
    if not departing:
        return

    def capture(context):
        observation = EntryTypeReturnObservation.from_dict(context[ENTRY_TYPE_RETURN_CONTEXT])
        card = departing.get(observation.identity.object_id)
        if not observation.identifies(card):
            return None
        return replace(observation, last_known_types=battlefield_permanent_types(host, card)).to_dict()

    try:
        pin_trigger_context_entry(host, ENTRY_TYPE_RETURN_CONTEXT, capture)
        pin_trigger_context_entry(host, LANDFALL_RETURN_CONTEXT,
                                  lambda context: pin_landfall_return_departure(host, departing, context))
        pin_trigger_context_entry(host, LANDFALL_MANA_CONTEXT,
                                  lambda context: _pin_landfall_mana_departure(host, departing, context))
    except (KeyError, TypeError, ValueError) as exc:
        raise error_type(str(exc)) from exc


def bind_shared_entry_return(host, effect, item):
    scope = ControlledReturn.from_effect(effect, actor="$controller")
    context = item.context
    if (scope.schema_version != 2 or item.kind != "triggered_ability"
            or context.get("event") != "permanent.enter" or item.targets):
        raise ValueError("Shared entry return requires its untargeted entry trigger")
    observation = EntryTypeReturnObservation.from_dict(context.get(ENTRY_TYPE_RETURN_CONTEXT))
    if (observation.reference != context.get("card")
            or observation.identity.logical_object_id != context.get("card_object_identity")):
        raise ValueError("Shared entry return cannot change the event entrant")
    card = host.state.cards.get(observation.identity.object_id)
    current = observation.identifies(card)
    types = battlefield_permanent_types(host, card) if current else observation.last_known_types
    if types is None:
        raise ValueError("Shared entry return lacks the entrant's last-known public types")
    return ControlledReturn.shared_entry(actor=item.controller, types=types,
                                         exclude_ref=observation.reference if current else None).effect()


def _battlefield_land_has_subtype(host, card, subtype):
    data = host._effective_card_data(card)
    types, subtypes, _ = host._type_parts(str(data.get("type_line") or ""))
    return native_entry_has_land_subtype(types, subtypes, subtype)


def battlefield_land_is_plains(host, card):
    return _battlefield_land_has_subtype(host, card, "plains")


def pin_landfall_return_departure(host, departing, context):
    observation = LandfallReturnObservation.from_dict(context[LANDFALL_RETURN_CONTEXT])
    card = departing.get(observation.entrant.identity.object_id)
    if not observation.entrant.identifies(card):
        return None
    return replace(observation, last_known_was_plains=battlefield_land_is_plains(host, card)).to_dict()


def bind_landfall_return(host, effect, item):
    context = item.context
    if (effect != landfall_return_effect() or item.kind != "triggered_ability"
            or context.get("event") != "land.enter" or context.get("targets_revalidated") is not True
            or len(item.targets) != 1):
        raise ValueError("Plains return requires its original targeted land-entry trigger")
    observation = LandfallReturnObservation.from_dict(context.get(LANDFALL_RETURN_CONTEXT))
    entrant = observation.entrant
    if (entrant.reference != context.get("card")
            or entrant.identity.logical_object_id != context.get("card_object_identity")):
        raise ValueError("Plains return cannot change the event entrant")
    card = host.state.cards.get(entrant.identity.object_id)
    plains = battlefield_land_is_plains(host, card) if entrant.identifies(card) else observation.last_known_was_plains
    if plains is None:
        raise ValueError("Plains return lacks the entrant's last-known land subtype")
    return landfall_return_options(item.controller, item.targets[0], plains=plains)


def _landfall_mana_observation(context):
    raw = context.get(LANDFALL_MANA_CONTEXT)
    if not isinstance(raw, Mapping):
        raise ValueError("Land entry mana has no original subtype observation")
    raw_entrant, subtype, last_known = native_entry_land_mana_observation(raw)
    entrant = EntryTypeReturnObservation.from_dict(raw_entrant)
    if (entrant.last_known_types is not None or entrant.reference != context.get("card")
            or entrant.identity.logical_object_id != context.get("card_object_identity")):
        raise ValueError("Land entry mana has a different entrant")
    return entrant, subtype, last_known


def _pin_landfall_mana_departure(host, departing, context):
    entrant, subtype, _ = _landfall_mana_observation(context)
    card = departing.get(entrant.identity.object_id)
    if not entrant.identifies(card):
        return None
    return {**context[LANDFALL_MANA_CONTEXT], "last_known_matches": _battlefield_land_has_subtype(host, card, subtype)}


def bind_landfall_damage_mana(host, item, effect):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    context = item.context
    is_copy = item.kind == "triggered_ability_copy" and type(context.get("copied_from_stack")) is str and context["copied_from_stack"]
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or LANDFALL_DAMAGE_MANA_CAPABILITY not in program.capability_dependencies
            or not set(landfall_return_runtime_dependencies(program)) <= set(program.capability_dependencies)
            or FrozenMap(effect) != FrozenMap(program.effects[1]) or item.targets
            or (item.kind != "triggered_ability" and not is_copy)
            or context.get("controller") not in host.state.players
            or (not is_copy and context.get("controller") != item.controller)
            or context.get("event") != "land.enter" or context.get("currently_resolving") is not True):
        raise ValueError("Land entry mana requires its original trusted resolving trigger")
    entrant, subtype, last_known = _landfall_mana_observation(context)
    if subtype != landfall_damage_mana_subtype(program.effects):
        raise ValueError("Land entry mana changed the qualified subtype")
    card = host.state.cards.get(entrant.identity.object_id)
    matches = _battlefield_land_has_subtype(host, card, subtype) if entrant.identifies(card) else last_known
    if matches is None:
        raise ValueError("Land entry mana lost the original land's last-known subtype")
    bound = native_bound_land_entry_mana(thaw_value(freeze_value(effect)), matches)
    if bound is not None:
        bound["player"] = item.controller
        bound["source"] = host._semantic_value("$source", item)
    return bound
