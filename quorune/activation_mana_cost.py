from __future__ import annotations

"""Closed fixed mana-cost options for compiler-pinned activations."""

from dataclasses import dataclass
from typing import Any, Mapping, Protocol, Sequence

from .power_up_model import MANA_KEYS as _MANA_KEYS, reduce_ordinary_requirements
from .replacement.immutable import FrozenMap, thaw_value
from .printed_mana_cost_model import PrintedSymbol
from .mana_restrictions import (
    ability_has_c_if_relevant, ability_has_x_if_relevant, ability_mana_spend_context,
    ability_source_colors_if_relevant,
)


_MAX_OPTIONS = 128


def activation_mana_option_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Keep typed activation price alternatives bound to their existing owner."""
    from .cycling_abilities import CYCLING_HANDLER_ID, OrdinaryCyclingAbilitySpec
    from .fixed_mana_abilities import FIXED_MANA_HANDLER_ID

    schema = getattr(program, "cost_schema", None)
    for descriptor in getattr(program, "handlers", ()):
        if descriptor.get("handler_id") == CYCLING_HANDLER_ID:
            ability = descriptor.get("ability")
            if not isinstance(ability, Mapping):
                raise ValueError("Cycling requires a typed activation descriptor")
            spec = OrdinaryCyclingAbilitySpec.from_dict(ability)
            if ("/" in spec.cost_text or spec.cost_text in {"Pay 2 life", "Sacrifice a land"}
                    or (isinstance(schema, Mapping) and ("mana_cost_options" in schema or schema.get("life_payment") or schema.get("choices")))):
                from .compiler.activated_costs import activated_ability_cost

                expected = activated_ability_cost(spec.to_activated_ability())
                if (not isinstance(schema, Mapping) or FrozenMap(schema) != FrozenMap(expected)
                        or type(schema.get("life_payment")) is not int or schema.get("discard_source") is not True):
                    raise ValueError("Cycling requires the complete printed price and self-discard")
            continue
        if descriptor.get("handler_id") != FIXED_MANA_HANDLER_ID:
            continue
        ability = descriptor.get("ability")
        if not isinstance(ability, Mapping) or "mana_cost_options" not in ability:
            continue
        rows = schema.get("mana_cost_options") if isinstance(schema, Mapping) else None
        if (not isinstance(rows, (list, tuple)) or schema.get("tap_source") is not True
                or tuple(ActivationManaCostOption.from_dict(row) for row in rows)
                != tuple(ActivationManaCostOption.from_dict(row) for row in ability["mana_cost_options"])):
            raise ValueError("Fixed mana filter prices must match their activation cost schema")
    if not isinstance(schema, Mapping) or not schema.get("mana_cost_options"):
        return ()
    rows = schema["mana_cost_options"]
    if not isinstance(rows, (list, tuple)) or getattr(program, "event", None) != "activate":
        raise ValueError("Activation mana options require their complete activation cost schema")
    options = tuple(ActivationManaCostOption.from_dict(row) for row in rows)
    if len({option.option_id for option in options}) != len(options):
        raise ValueError("Activation mana option identities must be unique")
    return ("activation.mana_cost.fixed_complex",)


def _requirements(value: Mapping[str, int]) -> dict[str, int]:
    unknown = set(value).difference(_MANA_KEYS)
    if unknown:
        raise ValueError("activation mana-cost option has unsupported mana")
    if any(type(amount) is not int or amount < 0 for amount in value.values()):
        raise ValueError("activation mana-cost requirements are invalid")
    return {key: value.get(key, 0) for key in _MANA_KEYS}


@dataclass(frozen=True, slots=True)
class ActivationManaCostOption:
    option_id: str
    requirements: FrozenMap
    life_payment: int = 0
    snow_payment: int = 0
    schema_version: int = 1

    def __post_init__(self) -> None:
        if (
            type(self.schema_version) is not int
            or self.schema_version != 1
            or type(self.option_id) is not str
            or not self.option_id.strip()
        ):
            raise ValueError("activation mana-cost option identity is invalid")
        requirements = _requirements(self.requirements)
        object.__setattr__(self, "requirements", FrozenMap(requirements))
        if type(self.life_payment) is not int or self.life_payment < 0:
            raise ValueError("activation mana-cost life payment is invalid")
        if type(self.snow_payment) is not int or self.snow_payment < 0:
            raise ValueError("activation snow-mana payment is invalid")

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "ActivationManaCostOption":
        expected = {
            "schema_version",
            "id",
            "requirements",
            "life_payment",
            "snow_payment",
        }
        if not isinstance(value, Mapping) or set(value) != expected:
            raise ValueError("activation mana-cost options use a closed schema")
        if not isinstance(value["requirements"], Mapping):
            raise ValueError("activation mana-cost requirements must be an object")
        return cls(
            option_id=value["id"],
            requirements=FrozenMap(value["requirements"]),
            life_payment=value["life_payment"],
            snow_payment=value["snow_payment"],
            schema_version=value["schema_version"],
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "id": self.option_id,
            "requirements": thaw_value(self.requirements),
            "life_payment": self.life_payment,
            "snow_payment": self.snow_payment,
        }

    def compact(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "id": self.option_id,
            "m": {
                key: value
                for key, value in self.requirements.items()
                if value
            },
        }
        if self.life_payment:
            result["life"] = self.life_payment
        if self.snow_payment:
            result["snow"] = self.snow_payment
        return result


def _option_key(
    value: tuple[dict[str, int], int, int],
) -> tuple[int, int, tuple[int, ...]]:
    mana, life, snow = value
    return life, snow, tuple(mana[key] for key in _MANA_KEYS)


def fixed_complex_activation_mana_options(
    base_mana: Mapping[str, int],
    complex_symbols: Sequence[str],
) -> tuple[ActivationManaCostOption, ...]:
    """Expand one closed fixed complex cost without consulting game state."""

    if not complex_symbols:
        return ()
    variants: list[tuple[dict[str, int], int, int]] = [
        (_requirements(base_mana), 0, 0)
    ]
    for raw_symbol in complex_symbols:
        if type(raw_symbol) is not str or not raw_symbol.isascii():
            return ()
        try:
            choices = PrintedSymbol(raw_symbol.upper()).complex_payment_choices()
        except ValueError:
            return ()
        if not choices:
            return ()
        expanded: list[tuple[dict[str, int], int, int]] = []
        for mana, life, snow in variants:
            for kind, raw_value in choices:
                next_mana = dict(mana)
                next_life = life
                next_snow = snow
                if kind == "mana":
                    next_mana[str(raw_value)] += 1
                elif kind == "generic":
                    next_mana["GENERIC"] += int(raw_value)
                elif kind == "life":
                    next_life += int(raw_value)
                else:
                    next_snow += int(raw_value)
                expanded.append((next_mana, next_life, next_snow))
        deduplicated = {
            _option_key(value): value for value in expanded
        }
        variants = [deduplicated[key] for key in sorted(deduplicated)]
        if len(variants) > _MAX_OPTIONS:
            return ()
    multiple = len(variants) > 1
    return tuple(
        ActivationManaCostOption(
            option_id=(f"complex-{index}" if multiple else "complex"),
            requirements=FrozenMap(mana),
            life_payment=life,
            snow_payment=snow,
        )
        for index, (mana, life, snow) in enumerate(variants, start=1)
    )


def reduced_activation_mana_options(
    options: Sequence[ActivationManaCostOption],
    *,
    generic_reduction: int = 0,
) -> tuple[ActivationManaCostOption, ...]:
    if type(generic_reduction) is not int or generic_reduction < 0:
        raise ValueError("Invalid activation generic reduction")
    reduction = generic_reduction
    result = []
    for option in options:
        requirements = reduce_ordinary_requirements(
            option.requirements, {"GENERIC": reduction}
        )
        result.append(
            ActivationManaCostOption(
                option.option_id,
                requirements,
                life_payment=option.life_payment,
                snow_payment=option.snow_payment,
            )
        )
    return tuple(result)


class ActivationManaCostHost(Protocol):
    state: Any

    def _legendary_creatures_controlled(self, seat: str) -> int: ...

    def _effective_card_data(self, card: Any) -> Mapping[str, Any]: ...

    def _type_parts(
        self, type_line: str
    ) -> tuple[set[str], set[str], set[str]]: ...

    def _cost_is_affordable(
        self,
        seat: str,
        requirements: Mapping[str, int],
        *,
        exclude_sources: set[str] | None = None,
        spend_context: str | None = None,
        snow_required: int = 0,
    ) -> bool: ...


def legendary_activation_reduction(host: ActivationManaCostHost, seat: str, ability: Any) -> int:
    coefficient = getattr(ability, "generic_reduction_per_legendary_creature", 0)
    if type(coefficient) is not int or coefficient < 0:
        raise ValueError("Invalid legendary creature reduction")
    if not coefficient:
        return 0
    count = host._legendary_creatures_controlled(seat)
    if type(count) is not int or count < 0:
        raise ValueError("Invalid legendary creature count")
    return coefficient * count


def current_activation_mana_options(
    host: ActivationManaCostHost,
    seat: str,
    ability: Any,
    source: Any | None = None,
    *, modifiers=(), announced_x=0,
) -> tuple[ActivationManaCostOption, ...]:
    options = tuple(getattr(ability, "mana_cost_options", ()))
    x_symbols = getattr(ability, "announced_x_symbols", None)
    if x_symbols and announced_x:
        options = tuple(ActivationManaCostOption(
            option.option_id, FrozenMap({**option.requirements,
                "GENERIC": option.requirements["GENERIC"] + x_symbols * announced_x}),
            life_payment=option.life_payment, snow_payment=option.snow_payment,
        ) for option in options)
    reduction = legendary_activation_reduction(host, seat, ability)
    if modifiers:
        return _modified_activation_mana_options(
            host, source, ability, modifiers, options,
            legendary=reduction, stable_ids=bool(x_symbols),
        )
    options = reduced_activation_mana_options(
        options,
        generic_reduction=reduction,
    )
    if getattr(ability,'power_up',None) is not None:
        from .power_up import current_power_up_mana_options
        return current_power_up_mana_options(host,source,ability,options)
    return options


def _modified_activation_mana_options(
    host, source, ability, modifiers, options, *, legendary: int, stable_ids=False,
):
    import hashlib
    from .activation_cost_modifiers import ActivationManaReduction, activation_cost_prices
    from .util import stable_json

    power_up = ()
    if ability.power_up is not None:
        from .power_up import current_power_up_reductions
        power_up = current_power_up_reductions(host, source, ability)
    variants = {}
    for option in options:
        for power_reduction in power_up or (FrozenMap(),):
            reductions = (ActivationManaReduction(FrozenMap({'GENERIC': legendary})),
                ActivationManaReduction(power_reduction))
            for price in activation_cost_prices(option.requirements, modifiers,
                    own_reductions=reductions, snow_payment=option.snow_payment):
                identity = {'requirements': dict(price.requirements),
                    'life': option.life_payment, 'snow': option.snow_payment}
                if stable_ids:
                    # The two colored arms always remain distinct and keep stable IDs across X.
                    key = option.option_id
                else:
                    digest = hashlib.sha256(stable_json(identity).encode('utf-8')).hexdigest()[:16]
                    key = 'modified-' + digest
                variants[key] = ActivationManaCostOption(key, price.requirements,
                    life_payment=option.life_payment, snow_payment=option.snow_payment)
                if len(variants) > _MAX_OPTIONS:
                    raise ValueError('Modified activation mana choices exceed the closed bound')
    return tuple(variants[key] for key in sorted(variants))


def payable_activation_mana_options(
    host: ActivationManaCostHost,
    seat: str,
    source: Any,
    ability: Any,
    *, modifiers=(), announced_x=0,
) -> tuple[ActivationManaCostOption, ...]:
    base_life = int(getattr(ability, "life_payment", 0))
    excluded = (
        {source.object_id}
        if bool(getattr(ability, "tap_source", False))
        else set()
    )
    spend_context = ability_mana_spend_context(
        str(host._effective_card_data(source).get("type_line") or ""), source_zone=source.zone,
        activation_id=ability.ability_id, payer=seat,
        source_colors=ability_source_colors_if_relevant(host, seat, source),
        has_x=ability_has_x_if_relevant(host, seat, ability),
        has_c=ability_has_c_if_relevant(host, seat, ability),
    )
    from .rules.class_level_restricted_mana import class_level_context
    spend_context=class_level_context(host,source,ability,spend_context)
    from .life_state import available_life_for_payment

    available = available_life_for_payment(host, seat)
    return tuple(
        option
        for option in current_activation_mana_options(
            host,
            seat,
            ability,
            source,
            modifiers=modifiers,
            announced_x=announced_x,
        )
        if available >= base_life + option.life_payment
        and host._cost_is_affordable(
            seat,
            option.requirements,
            exclude_sources=excluded,
            spend_context=spend_context,
            snow_required=option.snow_payment,
        )
    )


def select_activation_mana_option(
    host: ActivationManaCostHost,
    seat: str,
    source: Any,
    ability: Any,
    requested_id: object,
    *, modifiers=(), announced_x=0,
) -> ActivationManaCostOption:
    # A malformed declaration must not become an implicit choice when
    # reductions leave just one payable option, even at zero mana.
    if requested_id is not None and type(requested_id) is not str:
        raise ValueError("Invalid activation mana cost identity")
    payable = payable_activation_mana_options(host, seat, source, ability, modifiers=modifiers, announced_x=announced_x)
    if requested_id is None:
        if len(payable) == 1:
            return payable[0]
        raise ValueError("Select one currently payable activation mana cost")
    option = next(
        (value for value in payable if value.option_id == requested_id),
        None,
    )
    if option is None:
        raise ValueError("Selected activation mana cost is not payable")
    return option


__all__ = [
    "ActivationManaCostOption",
    "fixed_complex_activation_mana_options",
    "current_activation_mana_options",
    "payable_activation_mana_options",
    "reduced_activation_mana_options",
    "select_activation_mana_option",
]
