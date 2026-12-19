from __future__ import annotations

"""Static prohibition: players can't pay life to cast spells or activate non-mana abilities."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..entry_copy import copiable_oracle_id
from ..life_gain_permission import LIFE_GAIN_PROHIBITION_EVENT
from ..semantic_runtime.context import SemanticNodeError
from ..semantic_runtime.current_ability_components import program_has_current_ability_fragments


CAST_ACTIVATE_LIFE_PROHIBITION_CAPABILITY = "static.prohibition.pay_life_cast_activate"
CAST_ACTIVATE_LIFE_PROHIBITION_HANDLER = "life.payment.prohibition.cast-activate.v1"
CAST_ACTIVATE_LIFE_PROHIBITION_TEMPLATE = "static-pay-life-cast-activate-prohibition-v1"
CAST_ACTIVATE_LIFE_PROHIBITION_EVENT = LIFE_GAIN_PROHIBITION_EVENT

_EXPECTED_CONDITION = {"scope": "cast_or_nonmana_activate", "players": "any"}


def cast_activate_life_prohibition_descriptor() -> dict[str, Any]:
    return {
        "handler_id": CAST_ACTIVATE_LIFE_PROHIBITION_HANDLER,
        "schema_version": 1,
        "event": CAST_ACTIVATE_LIFE_PROHIBITION_EVENT,
        "condition": dict(_EXPECTED_CONDITION),
    }


def decode_cast_activate_life_prohibition(descriptor: Mapping[str, Any]) -> dict[str, Any]:
    if (
        not isinstance(descriptor, Mapping)
        or set(descriptor) != {"handler_id", "schema_version", "event", "condition"}
        or descriptor.get("handler_id") != CAST_ACTIVATE_LIFE_PROHIBITION_HANDLER
        or type(descriptor.get("schema_version")) is not int
        or descriptor.get("schema_version") != 1
        or descriptor.get("event") != CAST_ACTIVATE_LIFE_PROHIBITION_EVENT
        or not isinstance(descriptor.get("condition"), Mapping)
        or dict(descriptor["condition"]) != _EXPECTED_CONDITION
    ):
        raise ValueError("Cast/activation life-payment prohibition descriptor is malformed")
    return dict(_EXPECTED_CONDITION)


@dataclass(frozen=True, slots=True)
class CastActivateLifeProhibitionHandler:
    handler_id: str = CAST_ACTIVATE_LIFE_PROHIBITION_HANDLER
    schema_version: int = 1
    family: str = "life.payment.prohibition"
    event: str = CAST_ACTIVATE_LIFE_PROHIBITION_EVENT
    rule_references: tuple[str, ...] = ("101.2", "118.3", "119.4", "605.1a")
    capability_dependencies: tuple[str, ...] = (CAST_ACTIVATE_LIFE_PROHIBITION_CAPABILITY,)

    def validate(self, descriptor: Mapping[str, Any]) -> dict[str, Any]:
        try:
            return decode_cast_activate_life_prohibition(descriptor)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc

    def describe(self) -> dict[str, Any]:
        return {
            "handler_id": self.handler_id,
            "schema_version": self.schema_version,
            "family": self.family,
            "event": self.event,
            "rule_references": list(self.rule_references),
            "capability_dependencies": list(self.capability_dependencies),
        }

    def lower(self, descriptor: Mapping[str, Any], context: Any) -> tuple[dict[str, Any], ...]:
        del context
        return (self.validate(descriptor),)


def has_cast_activate_life_prohibition_program(host: Any) -> bool:
    semantics = getattr(host, "semantics", None)
    programs_for_event = getattr(semantics, "programs_for_event", None)
    if programs_for_event is None:
        return False
    return any(
        isinstance(descriptor, Mapping)
        and descriptor.get("handler_id") == CAST_ACTIVATE_LIFE_PROHIBITION_HANDLER
        for program in programs_for_event(CAST_ACTIVATE_LIFE_PROHIBITION_EVENT)
        for descriptor in program.handlers
    )


def cast_activate_life_payment_prohibited(host: Any, player: str | None = None) -> bool:
    """Return True if any live battlefield permanent prohibits paying life to cast/activate."""
    del player
    if not has_cast_activate_life_prohibition_program(host):
        return False
    # Respect capability gate when the host carries a registry.
    capabilities = getattr(host, "capabilities", None)
    if capabilities is not None and capabilities.capability(CAST_ACTIVATE_LIFE_PROHIBITION_CAPABILITY) is None:
        return False
    sources = host._semantic_event_sources(zones={"battlefield"})
    for card in sources:
        if getattr(card, "zone", None) != "battlefield" or getattr(card, "phased_out", False):
            continue
        effective = host._effective_card_data(card)
        oracle_id = copiable_oracle_id(card, effective)
        if not oracle_id:
            continue
        for program in host.semantics.programs_for_oracle(oracle_id):
            if (
                program.event != CAST_ACTIVATE_LIFE_PROHIBITION_EVENT
                or program.active_zone not in {"battlefield", "all"}
                or not host.semantic_program_is_current_trusted(program)
                or not program_has_current_ability_fragments(program, effective)
            ):
                continue
            for descriptor in program.handlers:
                if (
                    isinstance(descriptor, Mapping)
                    and descriptor.get("handler_id") == CAST_ACTIVATE_LIFE_PROHIBITION_HANDLER
                ):
                    decode_cast_activate_life_prohibition(descriptor)
                    return True
    return False


__all__ = [
    "CAST_ACTIVATE_LIFE_PROHIBITION_CAPABILITY",
    "CAST_ACTIVATE_LIFE_PROHIBITION_EVENT",
    "CAST_ACTIVATE_LIFE_PROHIBITION_HANDLER",
    "CAST_ACTIVATE_LIFE_PROHIBITION_TEMPLATE",
    "CastActivateLifeProhibitionHandler",
    "cast_activate_life_payment_prohibited",
    "cast_activate_life_prohibition_descriptor",
    "decode_cast_activate_life_prohibition",
    "has_cast_activate_life_prohibition_program",
]
