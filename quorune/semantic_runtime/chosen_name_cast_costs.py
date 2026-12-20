from __future__ import annotations

"""Static spell cost increases matching the source's retained chosen card name."""

from dataclasses import dataclass
from typing import Any, Mapping

from ..cast_cost_modifiers import CastCostAffectedController, PublicCastCostModifierV2Spec
from ..object_predicate import ObjectQuerySpec
from ..card_printing import normalized_printing_name
from .component_registry import exact_fields
from .context import SemanticNodeError


CHOSEN_NAME_CAST_COST_CAPABILITY = "casting.cost.modifier.chosen_name_generic_increase"
CHOSEN_NAME_CAST_COST_HANDLER_ID = "cost.spell.chosen-name-generic-increase.v1"
CHOSEN_NAME_CAST_COST_TEMPLATE = "public-chosen-name-spell-cost-increase-v1"
CHOSEN_NAME_CAST_COST_RULES = ("109.5", "118.7a", "201.2", "601.2f", "614.12")
MAX_CHOSEN_NAME_COST_INCREASE = 10


def chosen_name_cost_descriptor(
    *,
    amount: int,
    player_scope: CastCostAffectedController = CastCostAffectedController.ALL_PLAYERS,
) -> dict[str, Any]:
    if type(amount) is not int or not 1 <= amount <= MAX_CHOSEN_NAME_COST_INCREASE:
        raise ValueError("Chosen-name spell cost increase requires a bounded positive integer")
    if not isinstance(player_scope, CastCostAffectedController):
        raise ValueError("Chosen-name spell cost increase requires a typed player scope")
    return {
        "handler_id": CHOSEN_NAME_CAST_COST_HANDLER_ID,
        "schema_version": 1,
        "event": "cast.cost.modify",
        "player_scope": player_scope.value,
        "amount": amount,
    }


@dataclass(frozen=True, slots=True)
class ChosenNameSpellCostIncreaseHandler:
    handler_id: str = CHOSEN_NAME_CAST_COST_HANDLER_ID
    schema_version: int = 1
    family: str = "casting.cost.modifier.chosen_name_generic_increase"
    event: str = "cast.cost.modify"
    rule_references: tuple[str, ...] = CHOSEN_NAME_CAST_COST_RULES
    capability_dependencies: tuple[str, ...] = (CHOSEN_NAME_CAST_COST_CAPABILITY,)

    def validate(self, descriptor: Mapping[str, Any]) -> tuple[CastCostAffectedController, int]:
        exact_fields(
            descriptor,
            {"handler_id", "schema_version", "event", "player_scope", "amount"},
            field="chosen-name spell cost increase",
        )
        if (
            descriptor["handler_id"] != self.handler_id
            or descriptor["event"] != self.event
            or type(descriptor["schema_version"]) is not int
            or descriptor["schema_version"] != self.schema_version
        ):
            raise SemanticNodeError("Chosen-name spell cost increase handler identity changed")
        amount = descriptor["amount"]
        if type(amount) is not int or not 1 <= amount <= MAX_CHOSEN_NAME_COST_INCREASE:
            raise SemanticNodeError("Chosen-name spell cost increase requires a bounded positive integer")
        try:
            player_scope = CastCostAffectedController(descriptor["player_scope"])
        except ValueError as exc:
            raise SemanticNodeError("Chosen-name spell cost increase player scope is invalid") from exc
        return player_scope, amount

    def lower(
        self,
        descriptor: Mapping[str, Any],
        operand: tuple[Any, str],
    ) -> tuple[PublicCastCostModifierV2Spec, ...]:
        player_scope, amount = self.validate(descriptor)
        source, spell_name = operand
        if source is None:
            return ()
        chosen_raw = str(source.annotations.get("chosen_name") or "")
        chosen = normalized_printing_name(chosen_raw)
        if not chosen or not spell_name:
            return ()
        if normalized_printing_name(spell_name) != chosen:
            return ()
        return (
            PublicCastCostModifierV2Spec(
                affected_controller=player_scope,
                predicates_any=(ObjectQuerySpec(),),
                mana_adjustment=(("GENERIC", amount),),
            ),
        )
