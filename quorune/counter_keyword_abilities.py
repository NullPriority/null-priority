from __future__ import annotations

"""Typed fixed counter-producing keyword activation descriptors."""

from dataclasses import dataclass
import re
from typing import Any, Mapping

from .abilities import ActivatedAbility
from .fixed_mana_abilities import MANA_COST_KEYS
from .replacement.immutable import FrozenMap, thaw_value
from .util import mana_cost_to_vector


COUNTER_KEYWORD_ACTIVATION_HANDLER_ID = (
    "ability.activated.fixed-counter-keyword.v1"
)
_KEYWORD_ZONES = {
    "level up": "battlefield",
    "outlast": "battlefield",
    "reinforce": "hand",
    "scavenge": "graveyard",
}


FIXED_COUNTER_KEYWORD_MECHANICS = frozenset(_KEYWORD_ZONES)


def counter_keyword_zone(mechanic: str) -> str:
    return _KEYWORD_ZONES[mechanic]


_ABILITY_ID = re.compile(r"^ab[1-9][0-9]*$")
_ORDINARY_COST = r"(?:\{(?:0|[1-9]\d*|[WUBRGC])\})+"
_GRAMMARS = {
    "level up": re.compile(
        rf"^Level up\s+(?P<cost>{_ORDINARY_COST})\.?$",
        re.IGNORECASE,
    ),
    "outlast": re.compile(
        rf"^Outlast\s+(?P<cost>{_ORDINARY_COST})\.?$",
        re.IGNORECASE,
    ),
    "reinforce": re.compile(
        rf"^Reinforce\s+(?P<amount>[1-9]\d*)\s*[\-\u2013\u2014]\s*"
        rf"(?P<cost>{_ORDINARY_COST})\.?$",
        re.IGNORECASE,
    ),
    "scavenge": re.compile(
        rf"^Scavenge\s+(?P<cost>{_ORDINARY_COST})\.?$",
        re.IGNORECASE,
    ),
}
_CREATURE_TARGET = FrozenMap(
    {
        "zones": ["battlefield"],
        "categories": ["permanent"],
        "types_any": ["creature"],
        "count": 1,
    }
)


class CounterKeywordAbilityError(ValueError):
    """A fixed counter-keyword activation descriptor is malformed."""


def _exact_fields(
    value: Mapping[str, Any], expected: set[str], *, field: str
) -> None:
    missing = sorted(expected - set(value))
    unknown = sorted(set(value) - expected)
    if missing:
        raise CounterKeywordAbilityError(
            f"{field} is missing required fields: {', '.join(missing)}"
        )
    if unknown:
        raise CounterKeywordAbilityError(
            f"{field} has unknown fields: {', '.join(unknown)}"
        )


@dataclass(frozen=True, slots=True)
class FixedCounterKeywordAbilitySpec:
    ability_id: str
    line_index: int
    oracle_line: str
    mechanic: str
    cost_text: str
    mana_cost: FrozenMap
    amount: int

    def __post_init__(self) -> None:
        if (
            type(self.ability_id) is not str
            or _ABILITY_ID.fullmatch(self.ability_id) is None
        ):
            raise CounterKeywordAbilityError("Ability ID must be abN")
        if type(self.line_index) is not int or self.line_index < 0:
            raise CounterKeywordAbilityError(
                "Ability line_index must be nonnegative"
            )
        if type(self.oracle_line) is not str or not self.oracle_line:
            raise CounterKeywordAbilityError(
                "Ability oracle_line must be nonempty"
            )
        if self.mechanic not in FIXED_COUNTER_KEYWORD_MECHANICS:
            raise CounterKeywordAbilityError(
                "Counter-keyword mechanic is unsupported"
            )
        if (
            type(self.cost_text) is not str
            or re.fullmatch(_ORDINARY_COST, self.cost_text) is None
        ):
            raise CounterKeywordAbilityError(
                "Counter-keyword cost must use fixed ordinary mana symbols"
            )
        if not isinstance(self.mana_cost, FrozenMap):
            if not isinstance(self.mana_cost, Mapping):
                raise CounterKeywordAbilityError("Mana cost must be an object")
            object.__setattr__(self, "mana_cost", FrozenMap(self.mana_cost))
        mana = thaw_value(self.mana_cost)
        if set(mana) != set(MANA_COST_KEYS) or any(
            type(value) is not int or value < 0 for value in mana.values()
        ):
            raise CounterKeywordAbilityError(
                "Mana cost must contain canonical nonnegative keys"
            )
        expected_mana, complex_symbols = mana_cost_to_vector(self.cost_text)
        if complex_symbols or mana != expected_mana:
            raise CounterKeywordAbilityError(
                "Mana cost does not match the printed cost"
            )
        if type(self.amount) is not int or self.amount <= 0:
            raise CounterKeywordAbilityError(
                "Counter amount must be a positive exact integer"
            )
        if self.mechanic in {"level up", "outlast"} and self.amount != 1:
            raise CounterKeywordAbilityError(
                f"{self.mechanic.title()} must place exactly one counter"
            )

    @property
    def counter_name(self) -> str:
        return "level" if self.mechanic == "level up" else "+1/+1"

    @property
    def targets_creature(self) -> bool:
        return self.mechanic in {"reinforce", "scavenge"}

    @property
    def active_zone(self) -> str:
        return counter_keyword_zone(self.mechanic)

    @property
    def has_zone_change_source_cost(self) -> bool:
        return self.mechanic in {"reinforce", "scavenge"}

    @property
    def sorcery_speed(self) -> bool:
        return self.mechanic in {"level up", "outlast", "scavenge"}

    def to_dict(self) -> dict[str, Any]:
        return {
            "ability_id": self.ability_id,
            "line_index": self.line_index,
            "oracle_line": self.oracle_line,
            "mechanic": self.mechanic,
            "cost_text": self.cost_text,
            "mana_cost": thaw_value(self.mana_cost),
            "amount": self.amount,
        }

    @classmethod
    def from_dict(
        cls, value: Mapping[str, Any]
    ) -> "FixedCounterKeywordAbilitySpec":
        _exact_fields(
            value,
            {
                "ability_id",
                "line_index",
                "oracle_line",
                "mechanic",
                "cost_text",
                "mana_cost",
                "amount",
            },
            field="fixed counter-keyword ability",
        )
        if not all(
            type(value[field]) is str
            for field in (
                "ability_id",
                "oracle_line",
                "mechanic",
                "cost_text",
            )
        ):
            raise CounterKeywordAbilityError(
                "Counter-keyword ability text fields must be strings"
            )
        mana_cost = value["mana_cost"]
        if not isinstance(mana_cost, Mapping):
            raise CounterKeywordAbilityError("Mana cost must be an object")
        return cls(
            ability_id=value["ability_id"],
            line_index=value["line_index"],
            oracle_line=value["oracle_line"],
            mechanic=value["mechanic"],
            cost_text=value["cost_text"],
            mana_cost=FrozenMap(mana_cost),
            amount=value["amount"],
        )

    def counter_effect(self) -> dict[str, Any]:
        """Keep the v1 program stable. Scavenge binds its quantity at resolution."""
        return {
            "op": "place_counters",
            "card": "$target.0" if self.targets_creature else "$source.zone_object",
            "counter": self.counter_name,
            "amount": self.amount,
            "source": "$source",
        }

    def to_activated_ability(self) -> ActivatedAbility:
        cost_tail = {
            "level up": "",
            "outlast": ", {T}",
            "reinforce": ", Discard this card",
            "scavenge": ", Exile this card from your graveyard",
        }[self.mechanic]
        return ActivatedAbility(
            ability_id=self.ability_id,
            line_index=self.line_index,
            oracle_line=self.oracle_line,
            cost_text=f"{self.cost_text}{cost_tail}",
            effect_text=(
                f"Put {self.amount} {self.counter_name} counter"
                f"{'s' if self.amount != 1 else ''} on "
                f"{'target creature' if self.targets_creature else 'this permanent'}."
            ),
            zones=(self.active_zone,),
            mana=thaw_value(self.mana_cost),
            tap_source=self.mechanic == "outlast",
            discard_source=self.mechanic == "reinforce",
            exile_source=self.mechanic == "scavenge",
            sorcery_speed=self.sorcery_speed,
            target_schema=_CREATURE_TARGET if self.targets_creature else None,
        )


def compile_fixed_counter_keyword_ability(
    *,
    material_line: str,
    oracle_line: str,
    line_index: int,
    mechanic: str,
    printed_power: str | None,
) -> FixedCounterKeywordAbilitySpec | None:
    """Compile one bounded keyword activation or return ``None``."""

    normalized_mechanic = mechanic.casefold()
    grammar = _GRAMMARS.get(normalized_mechanic)
    if grammar is None:
        return None
    match = grammar.fullmatch(material_line.strip())
    if match is None:
        return None
    if normalized_mechanic == "reinforce":
        amount = int(match.group("amount"))
    elif normalized_mechanic == "scavenge":
        normalized_power = str(printed_power or "").strip()
        if re.fullmatch(r"[1-9]\d*", normalized_power) is None:
            return None
        amount = int(normalized_power)
    else:
        amount = 1
    cost_text = match.group("cost").upper()
    mana_cost, complex_symbols = mana_cost_to_vector(cost_text)
    if complex_symbols:
        return None
    return FixedCounterKeywordAbilitySpec(
        ability_id=f"ab{line_index + 1}",
        line_index=line_index,
        oracle_line=oracle_line,
        mechanic=normalized_mechanic,
        cost_text=cost_text,
        mana_cost=FrozenMap(mana_cost),
        amount=amount,
    )


_SCAVENGE_PAYMENT = "scavenge_paid_exile_v1"
_SCAVENGE_LKI = "scavenge_exile_power_v1"


def _scavenge_spec(host, item) -> FixedCounterKeywordAbilitySpec | None:
    context = getattr(item, "context", {}) or {}
    bound = _SCAVENGE_PAYMENT in context or _SCAVENGE_LKI in context
    activated = getattr(item, "kind", None) == "activated_ability"
    program = host.semantics.get(item.semantic_key) if activated else None
    if program is None or program.active_zone != counter_keyword_zone("scavenge"):
        if bound:
            raise CounterKeywordAbilityError("Scavenge payment lacks its activated program")
        return None
    from .semantic_runtime.counter_keyword_abilities import fixed_counter_keyword_specs_from_descriptors

    specs = fixed_counter_keyword_specs_from_descriptors(program.handlers)
    if not any(spec.mechanic == "scavenge" for spec in specs):
        if bound:
            raise CounterKeywordAbilityError("Scavenge payment lacks its keyword descriptor")
        return None
    if len(specs) != 1 or program.event != "activate":
        raise CounterKeywordAbilityError("Scavenge requires one activated keyword descriptor")
    spec = specs[0]
    if tuple(program.effects) != (spec.counter_effect(),):
        raise CounterKeywordAbilityError("Scavenge does not match its counter effect")
    return spec


def _expected_exile_identity(item) -> str:
    # CR 400.7j. Targeted activation is announced before the source cost.
    # The first move changes the graveyard incarnation to the paid object.
    origin = item.context.get("source_logical_object_id")
    source_id = item.source_object_id
    if type(origin) is not str or type(source_id) is not str or not source_id:
        raise CounterKeywordAbilityError("Missing Scavenge payment identity")
    physical, _, serial = origin.rpartition("@")
    if physical != source_id or re.fullmatch(r"0|[1-9][0-9]*", serial) is None:
        raise CounterKeywordAbilityError("Invalid Scavenge payment identity")
    return f"{source_id}@{int(serial) + 1}"


def record_scavenge_payment(host, card, *, error_type) -> None:
    """Consume the announced graveyard incarnation immediately after its move."""
    try:
        pending = []
        for item in host.state.stack:
            if item.source_object_id != card.object_id or _scavenge_spec(host, item) is None:
                continue
            if _SCAVENGE_PAYMENT in item.context:
                # A later activation may pay with the same physical card.
                if _paid_exile_identity(item) == card.logical_object_id:
                    raise CounterKeywordAbilityError("Duplicate Scavenge payment")
                continue
            if (_expected_exile_identity(item) != card.logical_object_id
                    or card.zone != "exile" or card.face_down
                    or _SCAVENGE_LKI in item.context):
                raise CounterKeywordAbilityError("Invalid Scavenge exile payment")
            pending.append(item)
        if len(pending) > 1:
            raise CounterKeywordAbilityError("Ambiguous Scavenge exile payment")
    except (TypeError, ValueError) as exc:
        raise error_type(str(exc)) from exc
    if pending:
        pending[0].context[_SCAVENGE_PAYMENT] = card.logical_object_id


def _paid_exile_identity(item) -> str:
    paid = item.context.get(_SCAVENGE_PAYMENT)
    if type(paid) is not str or paid != _expected_exile_identity(item):
        raise CounterKeywordAbilityError("Missing or inconsistent Scavenge exile payment")
    return paid


def _public_exile_power(host, card) -> int:
    from .object_query import exact_numeric_characteristic

    if card.zone != "exile" or card.face_down:
        raise CounterKeywordAbilityError("Scavenge requires a public exiled source")
    power = exact_numeric_characteristic(card, host._effective_card_data(card), "power")
    if type(power) is not int:
        raise CounterKeywordAbilityError("Scavenge power is not represented")
    return power


def pin_scavenge_departures(host, cards, *, error_type) -> None:
    """Capture only the paid incarnation before exile departure, including batches."""
    departing = {card.object_id: card for card in cards if card.zone == "exile"}
    if not departing:
        return
    updates = []
    try:
        for item in host.state.stack:
            card = departing.get(item.source_object_id)
            if card is None or _scavenge_spec(host, item) is None:
                continue
            identity = _paid_exile_identity(item)
            if card.logical_object_id != identity:
                continue
            fact = {"identity": identity, "power": _public_exile_power(host, card)}
            if _SCAVENGE_LKI in item.context:
                old = item.context[_SCAVENGE_LKI]
                if (not isinstance(old, Mapping) or type(old.get("power")) is not int
                        or old != fact):
                    raise CounterKeywordAbilityError("Conflicting Scavenge departure")
            updates.append((item, fact))
    except (TypeError, ValueError) as exc:
        raise error_type(str(exc)) from exc
    for item, fact in updates:
        item.context[_SCAVENGE_LKI] = fact


def scavenge_power(host, item) -> int:
    """CR 608.2h. Never inspect characteristics of a later incarnation."""
    identity = _paid_exile_identity(item)
    card = host.state.cards.get(item.source_object_id)
    if card is not None and card.logical_object_id == identity:
        if _SCAVENGE_LKI in item.context:
            raise CounterKeywordAbilityError("Premature Scavenge departure")
        return _public_exile_power(host, card)
    fact = item.context.get(_SCAVENGE_LKI)
    if (not isinstance(fact, Mapping) or set(fact) != {"identity", "power"}
            or fact["identity"] != identity or type(fact["power"]) is not int):
        raise CounterKeywordAbilityError("Missing or invalid Scavenge exile departure power")
    return fact["power"]


def bind_scavenge_amount(host, item, effect: dict[str, Any]) -> dict[str, Any]:
    context = getattr(item, "context", None) or {}
    if effect.get("card") != "$target.0" and _SCAVENGE_PAYMENT not in context:
        return effect
    spec = _scavenge_spec(host, item)
    if spec is None:
        return effect
    if effect != spec.counter_effect() or type(effect.get("amount")) is not int:
        raise CounterKeywordAbilityError("Unexpected Scavenge placement")
    return {**effect, "amount": max(0, scavenge_power(host, item))}


def fixed_counter_keyword_handler_descriptor(
    spec: FixedCounterKeywordAbilitySpec,
) -> dict[str, Any]:
    return {
        "handler_id": COUNTER_KEYWORD_ACTIVATION_HANDLER_ID,
        "schema_version": 1,
        "event": "activate",
        "ability": spec.to_dict(),
    }


__all__ = [
    "COUNTER_KEYWORD_ACTIVATION_HANDLER_ID",
    "FIXED_COUNTER_KEYWORD_MECHANICS",
    "CounterKeywordAbilityError",
    "FixedCounterKeywordAbilitySpec",
    "compile_fixed_counter_keyword_ability",
    "fixed_counter_keyword_handler_descriptor",
]
