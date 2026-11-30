from __future__ import annotations

"""Resolve a retained type designation at the shared public cast-cost boundary."""

from dataclasses import dataclass, replace

from ..cast_cost_modifiers import (
    CHOSEN_TYPE_CAST_COST_CAPABILITY, CHOSEN_TYPE_CAST_COST_HANDLER_ID,
    CastCostAffectedController, CastCostModifierError, PublicCastCostModifierV2Spec,
)
from ..linked_card_type import CAPABILITY as LINKED_CARD_TYPE_CAPABILITY, COST_HANDLER, LISTED_SPELL_TYPES, OPTIONS
from ..object_predicate import ObjectQuerySpec
from ..rules.chosen_type_events import chosen_type_event_value
from ..rules.nonland_imprint_cost import (
    COST_HANDLER as NONLAND_IMPRINT_COST_HANDLER, REQUIREMENTS as NONLAND_IMPRINT_REQUIREMENTS,
    nonland_imprint_cost_pair, nonland_imprint_modifier,
)
from .component_registry import exact_fields
from .context import SemanticNodeError


@dataclass(frozen=True, slots=True)
class ChosenTypeSpellCostModifierHandler:
    handler_id: str = CHOSEN_TYPE_CAST_COST_HANDLER_ID
    schema_version: int = 1
    family: str = "casting.cost.modifier.fixed_query"
    event: str = "cast.cost.modify"
    rule_references: tuple[str, ...] = ("109.5", "118.7a", "601.2f", "707.6")
    capability_dependencies: tuple[str, ...] = (CHOSEN_TYPE_CAST_COST_CAPABILITY,)

    def validate(self, descriptor):
        exact_fields(descriptor, {"handler_id", "schema_version", "event", "modifier"},
                     field="chosen creature-type cast-cost modifier")
        if (descriptor["handler_id"] != self.handler_id or descriptor["event"] != self.event
                or type(descriptor["schema_version"]) is not int or descriptor["schema_version"] != 1):
            raise SemanticNodeError("Chosen type cast-cost handler identity changed")
        try:
            modifier = PublicCastCostModifierV2Spec.from_dict(descriptor["modifier"])
        except (CastCostModifierError, TypeError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        mana = dict(modifier.mana_adjustment)
        if (
            modifier.affected_controller not in (CastCostAffectedController.SOURCE_CONTROLLER,
                                                 CastCostAffectedController.ALL_PLAYERS)
            or modifier.predicates_any not in ((ObjectQuerySpec(),), (ObjectQuerySpec(types_all=("creature",)),))
            or modifier != PublicCastCostModifierV2Spec(
                modifier.affected_controller, modifier.predicates_any, modifier.mana_adjustment,
            )
            or any(amount > 0 for amount in mana.values())
            or "C" in mana or ("GENERIC" in mana and len(mana) != 1)
            or "GENERIC" not in mana and modifier.affected_controller is not CastCostAffectedController.SOURCE_CONTROLLER
        ):
            raise SemanticNodeError("Chosen type modifiers require a fixed generic or colored-only reduction")
        return modifier

    def lower(self, descriptor, source):
        modifier = self.validate(descriptor)
        if source is None:
            raise SemanticNodeError("Chosen type reduction requires a current source")
        try:
            chosen_type = chosen_type_event_value(source)
        except ValueError as exc:
            raise SemanticNodeError(str(exc)) from exc
        if chosen_type is None:
            return ()
        predicate = replace(modifier.predicates_any[0], subtypes_all=(chosen_type,))
        return (replace(modifier, predicates_any=(predicate,)),)


def linked_card_type_cost_descriptor():
    modifier = PublicCastCostModifierV2Spec(
        affected_controller=CastCostAffectedController.SOURCE_CONTROLLER,
        predicates_any=(ObjectQuerySpec(),),
        mana_adjustment=(("GENERIC", -1),),
    )
    return {"handler_id": COST_HANDLER, "schema_version": 1, "event": "cast.cost.modify",
            "modifier": modifier.to_dict()}


@dataclass(frozen=True, slots=True)
class LinkedCardTypeSpellCostModifierHandler(ChosenTypeSpellCostModifierHandler):
    handler_id: str = COST_HANDLER
    rule_references: tuple[str, ...] = ("109.5", "118.7a", "205.2b", "601.2f", "607.2d", "707.6")
    capability_dependencies: tuple[str, ...] = (LINKED_CARD_TYPE_CAPABILITY,)

    def validate(self, descriptor):
        modifier = ChosenTypeSpellCostModifierHandler.validate(self, descriptor)
        if modifier.to_dict() != linked_card_type_cost_descriptor()["modifier"]:
            raise SemanticNodeError("Linked card-type costs require the exact fixed own-spell reduction")
        return modifier

    def lower(self, descriptor, card_type):
        modifier = self.validate(descriptor)
        if card_type is None:
            return ()
        if card_type not in OPTIONS and card_type not in LISTED_SPELL_TYPES:
            raise SemanticNodeError("Linked card-type reduction requires a legal entry choice")
        return (replace(modifier, predicates_any=(ObjectQuerySpec(types_all=(card_type,)),)),)


@dataclass(frozen=True, slots=True)
class NonlandImprintSpellCostModifierHandler(ChosenTypeSpellCostModifierHandler):
    handler_id: str = NONLAND_IMPRINT_COST_HANDLER
    rule_references: tuple[str, ...] = ("109.5", "118.7a", "205.2a", "601.2f", "607.2a", "607.3")
    capability_dependencies: tuple[str, ...] = NONLAND_IMPRINT_REQUIREMENTS

    def validate(self, descriptor):
        try:
            nonland_imprint_cost_pair(descriptor)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        return nonland_imprint_modifier()

    def lower(self, descriptor, card_types):
        modifier = self.validate(descriptor)
        if not card_types:
            return ()
        return (replace(modifier, predicates_any=(ObjectQuerySpec(types_any=card_types),)),)
