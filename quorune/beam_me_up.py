from __future__ import annotations

"""Closed CR 702.196a / 702.196b Beam me up alternative-cost and exile owner."""

from collections.abc import Mapping
from dataclasses import dataclass
import hashlib
import re
from typing import Any

from .characteristic_evaluation import type_parts
from .errors import GameRuleError
from .model import StackItem
from .util import stable_json


BEAM_ME_UP_OPTION_ID = "beam_me_up"
BEAM_ME_UP_PAYMENT_FIELD = "beam_me_up_payment"
BEAM_ME_UP_STACK_CONTEXT_FIELD = "beam_me_up_cast"
BEAM_ME_UP_CAPABILITY_ID = "casting.beam_me_up.fixed_mana"
CANT_BE_BEAMED_UP_ANNOTATION = "cant_be_beamed_up"

_LINE = re.compile(r"^Beam me up\s+(?P<cost>(?:\{[^{}\s]+\})+)\.?$", re.IGNORECASE)
_SYMBOL = re.compile(r"\{([^{}\s]+)\}")
_COLOR_ORDER = ("W", "U", "B", "R", "G", "C")


class BeamMeUpError(GameRuleError):
    """A Beam me up declaration, creature return payment, or receipt is invalid."""


def _parse_fixed_mana_cost(raw: str) -> tuple[dict[str, int], str]:
    symbols = _SYMBOL.findall(raw)
    if not symbols or "".join(f"{{{s}}}" for s in symbols) != raw:
        raise BeamMeUpError("Beam me up requires an ordinary fixed mana cost")
    requirements = {"GENERIC": 0, **{color: 0 for color in _COLOR_ORDER}}
    generic_seen = False
    for symbol in symbols:
        token = symbol.upper()
        if token.isdigit():
            if generic_seen or len(token) > 1 and token.startswith("0"):
                raise BeamMeUpError("Malformed generic mana symbol in Beam me up cost")
            requirements["GENERIC"] += int(token)
            generic_seen = True
        elif token in _COLOR_ORDER:
            requirements[token] += 1
        else:
            raise BeamMeUpError(
                f"Unsupported mana symbol {{{symbol}}} in Beam me up cost"
            )
    parts: list[str] = []
    if requirements["GENERIC"] or all(requirements[c] == 0 for c in _COLOR_ORDER):
        parts.append(f"{{{requirements['GENERIC']}}}")
    for color in _COLOR_ORDER:
        parts.extend([f"{{{color}}}"] * requirements[color])
    return requirements, "".join(parts)


@dataclass(frozen=True, slots=True)
class BeamMeUpSpec:
    """Closed schema-1 specification for 'Beam me up [cost]' (CR 702.196a)."""

    cost_text: str
    generic: int
    colored: tuple[tuple[str, int], ...]
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise BeamMeUpError("Unsupported Beam me up spec schema version")
        if type(self.generic) is not int or self.generic < 0:
            raise BeamMeUpError("Beam me up generic cost must be a nonnegative integer")
        seen: set[str] = set()
        for color, count in self.colored:
            if color not in _COLOR_ORDER or color in seen:
                raise BeamMeUpError("Malformed colored mana entry in Beam me up spec")
            if type(count) is not int or count <= 0:
                raise BeamMeUpError("Beam me up colored mana counts must be positive")
            seen.add(color)
        parsed_reqs, canonical = _parse_fixed_mana_cost(self.cost_text)
        expected_colored = tuple(
            (color, parsed_reqs[color])
            for color in _COLOR_ORDER
            if parsed_reqs[color] > 0
        )
        if (
            self.cost_text != canonical
            or self.generic != parsed_reqs["GENERIC"]
            or self.colored != expected_colored
        ):
            raise BeamMeUpError("Beam me up spec fields do not match canonical cost text")

    @property
    def requirements(self) -> dict[str, int]:
        out = {"GENERIC": self.generic, **{color: 0 for color in _COLOR_ORDER}}
        for color, count in self.colored:
            out[color] = count
        return out

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(stable_json(self.to_dict()).encode("utf-8")).hexdigest()

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "cost_text": self.cost_text,
            "generic": self.generic,
            "colored": [[color, count] for color, count in self.colored],
        }

    @classmethod
    def from_cost(cls, cost_text: str) -> "BeamMeUpSpec":
        if type(cost_text) is not str:
            raise BeamMeUpError("Beam me up cost must be a string")
        reqs, canonical = _parse_fixed_mana_cost(cost_text.strip())
        colored = tuple(
            (color, reqs[color]) for color in _COLOR_ORDER if reqs[color] > 0
        )
        return cls(cost_text=canonical, generic=reqs["GENERIC"], colored=colored)

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "BeamMeUpSpec":
        expected = {"schema_version", "cost_text", "generic", "colored"}
        if not isinstance(value, Mapping) or set(value) != expected:
            raise BeamMeUpError("Beam me up spec has a closed field set")
        raw_colored = value["colored"]
        if not isinstance(raw_colored, (list, tuple)):
            raise BeamMeUpError("Beam me up colored cost must be a sequence")
        colored_pairs: list[tuple[str, int]] = []
        for entry in raw_colored:
            if not isinstance(entry, (list, tuple)) or len(entry) != 2:
                raise BeamMeUpError("Beam me up colored entry must be a [color, count] pair")
            colored_pairs.append((entry[0], entry[1]))
        return cls(
            schema_version=value["schema_version"],
            cost_text=value["cost_text"],
            generic=value["generic"],
            colored=tuple(colored_pairs),
        )


def compile_beam_me_up(material_line: str) -> BeamMeUpSpec | None:
    """Compile one standalone 'Beam me up [cost]' line, or return None if unsupported."""
    if type(material_line) is not str:
        return None
    match = _LINE.fullmatch(material_line.strip())
    if match is None:
        return None
    try:
        return BeamMeUpSpec.from_cost(match.group("cost"))
    except BeamMeUpError:
        return None


def beam_me_up_cast_allowed(type_line: str | None, *, origin: str) -> bool:
    """CR 702.196a: castable from graveyard only if resulting spell is instant or sorcery."""
    if origin != "graveyard":
        return False
    types, _, _ = type_parts(type_line or "")
    return bool({"instant", "sorcery"} & types)


def creature_can_be_beamed_up(card: Any) -> bool:
    """CR 702.196b: return False when the creature cannot be beamed up."""
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get(CANT_BE_BEAMED_UP_ANNOTATION):
        return False
    return True


def _is_eligible_return_creature(host: Any, seat: str, card: Any) -> bool:
    if (
        card is None
        or getattr(card, "zone", None) != "battlefield"
        or getattr(card, "controller", None) != seat
        or getattr(card, "phased_out", False)
    ):
        return False
    types, _, _ = type_parts(str(host._effective_card_data(card).get("type_line") or ""))
    if "creature" not in types:
        return False
    return creature_can_be_beamed_up(card)


def eligible_beam_me_up_creatures(host: Any, seat: str) -> tuple[Any, ...]:
    """Return battlefield creatures controlled by seat that can be beamed up (CR 702.196a/b)."""
    return tuple(
        sorted(
            (
                card
                for card in host.state.cards.values()
                if _is_eligible_return_creature(host, seat, card)
            ),
            key=lambda c: (str(getattr(c, "ref", "")), str(getattr(c, "object_id", ""))),
        )
    )


def build_beam_me_up_option(
    host: Any,
    seat: str,
    card: Any,
    spec: BeamMeUpSpec,
    *,
    return_creature_id: str,
    resulting_type_line: str | None = None,
) -> dict[str, Any]:
    """Build a closed, bound Beam me up alternative-cost cast option (CR 702.196a/b)."""
    if not isinstance(spec, BeamMeUpSpec):
        raise BeamMeUpError("Beam me up option requires a typed BeamMeUpSpec")
    effective_type = (
        resulting_type_line
        if resulting_type_line is not None
        else str(host._effective_card_data(card).get("type_line") or "")
    )
    if not beam_me_up_cast_allowed(effective_type, origin=getattr(card, "zone", "")):
        raise BeamMeUpError(
            "Beam me up can only cast an instant or sorcery spell from your graveyard"
        )
    creature = host.state.cards.get(return_creature_id)
    if creature is None or not _is_eligible_return_creature(host, seat, creature):
        raise BeamMeUpError(
            "Selected creature cannot be returned to pay the Beam me up cost"
        )
    payment = {
        "schema_version": 1,
        "spec_fingerprint": spec.fingerprint,
        "object_id": creature.object_id,
        "object_ref": creature.ref,
        "logical_object_id": creature.logical_object_id,
    }
    return {
        "id": BEAM_ME_UP_OPTION_ID,
        "kind": "alternate",
        "source_zone": "graveyard",
        "label": f"Beam me up {spec.cost_text}",
        "requirements": spec.requirements,
        "beam_me_up_fingerprint": spec.fingerprint,
        BEAM_ME_UP_PAYMENT_FIELD: payment,
    }


def validate_beam_me_up_commit(
    host: Any,
    seat: str,
    card: Any,
    spec: BeamMeUpSpec,
    option: Mapping[str, Any],
    *,
    resulting_type_line: str | None = None,
) -> Any:
    """Revalidate a bound Beam me up cast option and return the live creature to bounce."""
    if not isinstance(spec, BeamMeUpSpec) or not isinstance(option, Mapping):
        raise BeamMeUpError("Malformed Beam me up cast option")
    if (
        option.get("id") != BEAM_ME_UP_OPTION_ID
        or option.get("source_zone") != "graveyard"
        or option.get("beam_me_up_fingerprint") != spec.fingerprint
    ):
        raise BeamMeUpError("Beam me up cast contract changed or is unbound")
    effective_type = (
        resulting_type_line
        if resulting_type_line is not None
        else str(host._effective_card_data(card).get("type_line") or "")
    )
    if not beam_me_up_cast_allowed(effective_type, origin=getattr(card, "zone", "")):
        raise BeamMeUpError(
            "Beam me up can only cast an instant or sorcery spell from your graveyard"
        )
    payment = option.get(BEAM_ME_UP_PAYMENT_FIELD)
    expected_keys = {
        "schema_version",
        "spec_fingerprint",
        "object_id",
        "object_ref",
        "logical_object_id",
    }
    if (
        not isinstance(payment, Mapping)
        or set(payment) != expected_keys
        or type(payment["schema_version"]) is not int
        or payment["schema_version"] != 1
        or payment["spec_fingerprint"] != spec.fingerprint
    ):
        raise BeamMeUpError("Beam me up return payment receipt is malformed")
    creature = host.state.cards.get(payment["object_id"])
    if (
        creature is None
        or creature.ref != payment["object_ref"]
        or creature.logical_object_id != payment["logical_object_id"]
    ):
        raise BeamMeUpError("Beam me up creature changed before commit")
    if not creature_can_be_beamed_up(creature):
        raise BeamMeUpError("This creature can't be beamed up")
    if not _is_eligible_return_creature(host, seat, creature):
        raise BeamMeUpError(
            "Selected creature is no longer a controlled battlefield creature"
        )
    return creature


def commit_beam_me_up_return(host: Any, seat: str, creature: Any) -> Any:
    """Pay the return-a-creature portion of Beam me up (to its owner's hand, CR 702.196a)."""
    if not _is_eligible_return_creature(host, seat, creature):
        if creature is not None and not creature_can_be_beamed_up(creature):
            raise BeamMeUpError("This creature can't be beamed up")
        raise BeamMeUpError(
            "Beam me up requires returning a creature you control to its owner's hand"
        )
    return host.move_card(
        creature.object_id,
        "hand",
        reason="beam_me_up_cost",
        semantic_events=True,
    )


def mark_beam_me_up_stack_item(item: StackItem, spec: BeamMeUpSpec) -> None:
    """Record on a stack item that its Beam me up alternative cost was paid."""
    if not isinstance(spec, BeamMeUpSpec):
        raise BeamMeUpError("Beam me up stack marker requires a typed BeamMeUpSpec")
    item.context[BEAM_ME_UP_STACK_CONTEXT_FIELD] = {
        "schema_version": 1,
        "spec_fingerprint": spec.fingerprint,
        "cost_text": spec.cost_text,
    }


def is_beam_me_up_stack_item(item: StackItem) -> bool:
    raw = item.context.get(BEAM_ME_UP_STACK_CONTEXT_FIELD)
    if not isinstance(raw, Mapping):
        return False
    return (
        set(raw) == {"schema_version", "spec_fingerprint", "cost_text"}
        and type(raw["schema_version"]) is int
        and raw["schema_version"] == 1
        and isinstance(raw["spec_fingerprint"], str)
        and bool(raw["spec_fingerprint"])
        and isinstance(raw["cost_text"], str)
        and bool(raw["cost_text"])
    )


def beam_me_up_leave_stack_destination(
    item: StackItem,
    destination: str | None,
) -> str | None:
    """CR 702.196a: exile instead of putting anywhere else when leaving the stack."""
    if is_beam_me_up_stack_item(item):
        return "exile"
    return destination


__all__ = [
    "BEAM_ME_UP_CAPABILITY_ID",
    "BEAM_ME_UP_OPTION_ID",
    "BEAM_ME_UP_PAYMENT_FIELD",
    "BEAM_ME_UP_STACK_CONTEXT_FIELD",
    "CANT_BE_BEAMED_UP_ANNOTATION",
    "BeamMeUpError",
    "BeamMeUpSpec",
    "beam_me_up_cast_allowed",
    "beam_me_up_leave_stack_destination",
    "build_beam_me_up_option",
    "commit_beam_me_up_return",
    "compile_beam_me_up",
    "creature_can_be_beamed_up",
    "eligible_beam_me_up_creatures",
    "is_beam_me_up_stack_item",
    "mark_beam_me_up_stack_item",
    "validate_beam_me_up_commit",
]
