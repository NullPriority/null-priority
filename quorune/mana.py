from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field, replace
from typing import Any, Iterable, Mapping, Sequence, TYPE_CHECKING

if TYPE_CHECKING:
    from .activation_mana_cost import ActivationManaCostOption
    from .mana_planning import ManaPlanFunding
    from .mana_spending_model import ManaSpendingPolicy
    from .triggered_mana import TriggeredManaOutput

from .carddb import CardRecord
from .intrinsic_basic_land_mana import BASIC_LAND_MANA
from .replacement.immutable import FrozenMap, thaw_value
from .util import (
    mana_cost_to_vector,
    normalize_mana_bundle,
)

from .native_rules import native as _quorune_rules_native

MANA_COLORS = ("W", "U", "B", "R", "G", "C")
SYMBOL_RE = re.compile(r"\{([WUBRGC])\}")
ADD_CLAUSE_RE = re.compile(
    r"\{T\}(?P<costs>(?:\s*,\s*[^:\n]+)?)\s*:\s*Add\s+(?P<output>[^\.\n]+)",
    re.IGNORECASE,
)
_DYNAMIC_OUTPUT_MARKERS = (
    "mana of any color among",
    "for each color among",
    "mana of each color among",
    "mana of any color that ",
)


@dataclass(frozen=True, slots=True)
class ManaModePrice:
    ability_id: str
    option: ActivationManaCostOption
    spend_context: str
    spending_policy: ManaSpendingPolicy | None

    @property
    def key(self) -> tuple[str, str]:
        return self.ability_id, self.option.option_id


@dataclass(frozen=True, slots=True)
class ManaStepInput:
    ability_id: str
    cost_option: str
    payment: FrozenMap

    def __post_init__(self):
        if any(type(value) is not str or not value for value in (self.ability_id, self.cost_option)):
            raise ValueError("A priced mana step requires an ability and cost option")
        if (not isinstance(self.payment, Mapping) or not self.payment
                or any(type(color) is not str or color not in MANA_COLORS or type(amount) is not int or amount <= 0
                       for color, amount in self.payment.items())):
            raise ValueError("A priced mana step requires an exact positive payment")
        object.__setattr__(self, "payment", FrozenMap(self.payment))

    @property
    def key(self):
        return self.ability_id, self.cost_option

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping) or set(value) != {"ability_id", "cost_option", "payment"}:
            raise ValueError("A priced mana step needs a closed input object")
        return cls(value["ability_id"], value["cost_option"], value["payment"])

    def to_dict(self):
        return {"ability_id": self.ability_id, "cost_option": self.cost_option, "payment": thaw_value(self.payment)}


@dataclass(frozen=True, slots=True)
class ManaMode:
    bundle: dict[str, int]
    conditional: bool = False
    restriction: str = ""
    side_effects: tuple[dict[str, Any], ...] = ()
    requires_choice: bool = False
    tap_source: bool = True
    price: ManaModePrice | None = None
    intermediate_only: bool = False
    triggered_mana: tuple[TriggeredManaOutput, ...] = ()
    base_fundable: bool = True
    tap_mana_multipliers: tuple[tuple[str, int], ...] = ()
    artifact_hand_mana: str | None = None
    double_unspent: bool = False
    devotion_color: str | None = None
    land_mana_replacement_providers: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if type(self.double_unspent) is not bool or self.double_unspent and (
            self.restriction or self.requires_choice or not self.tap_source or self.side_effects
        ):
            raise ValueError("Unspent mana doubling needs one ordinary unrestricted tap mode")
        if type(self.tap_source) is not bool:
            raise ValueError('Mana mode tap cost must be Boolean')
        if self.artifact_hand_mana is not None and (
            type(self.artifact_hand_mana) is not str or not self.artifact_hand_mana
            or not self.requires_choice or not self.tap_source
        ):
            raise ValueError("Artifact hand mana requires its exact selectable tap mode")
        if self.devotion_color is not None and (
            self.devotion_color not in ("W", "U", "B", "R", "G")
            or not self.tap_source or self.requires_choice
            or {color for color, amount in self.bundle.items() if amount > 0} != {self.devotion_color}
        ):
            raise ValueError("A planned devotion output requires one positive ordinary color and a tap")

    @property
    def total(self) -> int:
        return sum(self.bundle.values())

    @property
    def exiles_hand_source(self) -> bool:
        return any(effect.get("op") == "exile_hand_source" for effect in self.side_effects)

    @property
    def sacrifices_source(self) -> bool:
        return any(effect.get("op") == "sacrifice_source" for effect in self.side_effects)

    @property
    def consumes_source(self) -> bool:
        return self.exiles_hand_source or self.sacrifices_source

    def projected_controller_life_cost(self) -> int:
        """Compare announced life payment and self-damage before replacements."""
        return sum(
            effect["amount"] for effect in self.side_effects
            if effect.get("op") in {"damage_self", "pay_life"}
        )

    def production_output(self, departed: frozenset[str] = frozenset()) -> dict[str, int]:
        from math import prod

        factors = tuple(value for provider, value in self.tap_mana_multipliers if provider not in departed)
        active_replacements = sum(provider not in departed for provider in self.land_mana_replacement_providers)
        if active_replacements:
            from .mana_ability_runtime import land_mana_outputs

            return max(land_mana_outputs(self.bundle, factors, active_replacements), key=lambda output: sum(output.values()))
        factor = prod(factors)
        return {color: amount * factor for color, amount in self.bundle.items()} if factor != 1 else self.bundle

    def funding_output(self, *, base_snow: bool = False, departed: frozenset[str] = frozenset(),
                       base_fundable: bool | None = None) -> tuple[dict[str, int], dict[str, int]]:
        base_fundable = self.base_fundable if base_fundable is None else base_fundable
        if base_fundable and not (self.triggered_mana or self.tap_mana_multipliers or self.land_mana_replacement_providers):
            return self.bundle, self.bundle if base_snow else {}
        pool = normalize_mana_bundle(self.production_output(departed) if base_fundable else None)
        snow = dict(pool) if base_snow else normalize_mana_bundle(None)
        for output in self.triggered_mana:
            if not output.survives(departed):
                continue
            for color, count in output.bundle.bundle.items():
                pool[color] += count
                if output.snow:
                    snow[color] += count
        return pool, snow

    def to_compact(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"m": {k: v for k, v in self.bundle.items() if v}}
        if self.conditional:
            payload["cond"] = self.restriction or True
        if self.side_effects:
            payload["fx"] = list(self.side_effects)
        if self.requires_choice:
            payload["choice"] = True
        if self.double_unspent:
            payload["double_unspent"] = True
        if self.artifact_hand_mana is not None:
            from .artifact_hand_mana_model import ARTIFACT_HAND_MANA_STEP

            payload[ARTIFACT_HAND_MANA_STEP] = {"ability_id": self.artifact_hand_mana}
        if not self.tap_source:
            payload['tap'] = False
        if self.price is not None:
            payload["price"] = {"ability_id": self.price.ability_id, **self.price.option.compact()}
        if self.triggered_mana:
            from .triggered_mana import triggered_mana_selection
            from .triggered_mana_model import TRIGGERED_MANA_OPTION_FIELD

            payload["triggered_mana"] = [
                {"source": output.provider_ref, "m": {k: v for k, v in output.bundle.bundle.items() if v},
                 "snow": output.snow}
                for output in self.triggered_mana
            ]
            selection = triggered_mana_selection(self.bundle, self.triggered_mana)
            if selection is not None:
                payload[TRIGGERED_MANA_OPTION_FIELD] = selection
        return payload


def mana_modes_preserving_source(modes: tuple[ManaMode, ...]) -> tuple[ManaMode, ...]:
    return tuple(mode for mode in modes if not mode.consumes_source)


@dataclass(frozen=True, slots=True)
class ManaSource:
    object_id: str
    ref: str
    name: str
    modes: tuple[ManaMode, ...]
    snow: bool = False
    treasure: bool = False

    def to_compact(self) -> dict[str, Any]:
        result = {
            "id": self.ref,
            "n": self.name,
            "modes": [mode.to_compact() for mode in self.modes],
        }
        if self.snow:
            result["snow"] = True
        return result


@dataclass(slots=True)
class ManaPlan:
    activations: list[dict[str, Any]] = field(default_factory=list)
    payment: dict[str, int] = field(default_factory=lambda: normalize_mana_bundle(None))
    snow_payment: dict[str, int] = field(
        default_factory=lambda: normalize_mana_bundle(None)
    )
    warnings: list[str] = field(default_factory=list)


class ManaPlanError(RuntimeError):
    pass


def effective_mana_record(
    record: CardRecord | None,
    effective: Mapping[str, Any],
) -> CardRecord | None:
    """Overlay current face/layer characteristics onto a printed record."""

    if record is None:
        return None
    return replace(
        record,
        name=str(effective.get("name") or record.name),
        type_line=str(effective.get("type_line") or ""),
        oracle_text=str(effective.get("oracle_text") or ""),
        keywords=tuple(effective.get("keywords") or ()),
        produced_mana=tuple(effective.get("produced_mana") or ()),
    )


def extract_effective_mana_modes(
    record: CardRecord,
    effective: Mapping[str, Any],
    commander_identity: Iterable[str] = (),
) -> tuple[ManaMode, ...]:
    return extract_mana_modes(
        effective_mana_record(record, effective) or record,
        commander_identity,
    )


def _bundle_from_symbols(text: str) -> dict[str, int]:
    bundle = normalize_mana_bundle(None)
    for symbol in SYMBOL_RE.findall(text.upper()):
        bundle[symbol] += 1
    return bundle


def _any_color_modes(quantity: int = 1, allowed: Iterable[str] = ("W", "U", "B", "R", "G")) -> list[ManaMode]:
    return [ManaMode({**normalize_mana_bundle(None), color: quantity}) for color in allowed]


def _has_unresolved_dynamic_output(oracle_text: str) -> bool:
    normalized = oracle_text.casefold()
    return any(marker in normalized for marker in _DYNAMIC_OUTPUT_MARKERS)


def _is_unrestricted_any_output(output_text: str) -> bool:
    if _quorune_rules_native is not None and type(output_text) is str:
        try:
            result = _quorune_rules_native.is_unrestricted_any_output(output_text)
        except UnicodeError:
            result = None
        if result is not None:
            return result
    return (
        "among" not in output_text
        and "that " not in output_text
        and (
            "one mana of any color" in output_text
            or "one mana of any type" in output_text
        )
    )


def extract_mana_modes(record: CardRecord, commander_identity: Iterable[str] = ()) -> tuple[ManaMode, ...]:
    """Conservatively extract tap-mana modes for packet display and auto-pay.

    Complex modes remain visible but are marked conditional/requires-choice, so
    the planner will not silently use them without an explicit override.
    """

    modes: list[ManaMode] = []
    type_line = record.type_line.casefold()
    oracle = record.oracle_text or ""
    oracle_lower = oracle.casefold()
    commander_colors = tuple(color for color in commander_identity if color in "WUBRG")

    # Basic land types confer intrinsic mana abilities.
    for basic_type, color in BASIC_LAND_MANA.items():
        if basic_type in type_line:
            bundle = normalize_mana_bundle(None)
            bundle[color] = 1
            modes.append(ManaMode(bundle))

    for match in ADD_CLAUSE_RE.finditer(oracle):
        clause = match.group("output").strip()
        extra_costs = match.group("costs").casefold()
        lower = clause.casefold()
        line_end = oracle.find("\n", match.start())
        ability_line = oracle[
            match.start() : (line_end if line_end >= 0 else len(oracle))
        ].strip()
        ability_lower = ability_line.casefold()
        conditional = any(
            marker in ability_lower
            for marker in (
                "only",
                "can't be spent",
                "if ",
                "unless",
                "for each",
                "equal to",
                "could produce",
                "among",
            )
        )
        requires_choice = any(
            marker in lower
            for marker in ("sacrifice", "remove a counter", "choose a color of a permanent")
        )
        side_effects_list: list[dict[str, Any]] = []
        self_damage = re.search(
            r"deals? (?P<amount>\d+) damage to you",
            ability_lower,
        )
        if self_damage:
            side_effects_list.append(
                {
                    "op": "damage_self",
                    "amount": int(self_damage.group("amount")),
                }
            )
        else:
            tapped_damage = re.search(
                r"whenever this land becomes tapped, it deals? "
                r"(?P<amount>\d+) damage to you",
                oracle_lower,
            )
            if tapped_damage:
                side_effects_list.append(
                    {
                        "op": "damage_self",
                        "amount": int(tapped_damage.group("amount")),
                    }
                )
        pay_life = re.search(r"pay\s+(\d+)\s+life", extra_costs)
        if pay_life:
            side_effects_list.append({"op": "pay_life", "amount": int(pay_life.group(1))})
        if re.search(r"\bsacrifice this (?:artifact|creature|land|permanent|token)\b", extra_costs):
            side_effects_list.append({"op": "sacrifice_source"})
        side_effects = tuple(side_effects_list)

        if "three mana of any one color" in lower:
            modes.extend(
                ManaMode(
                        mode.bundle,
                        conditional=conditional,
                        restriction=ability_line,
                        side_effects=side_effects,
                        requires_choice=requires_choice,
                    )
                for mode in _any_color_modes(3)
            )
            continue
        if "two mana of any one color" in lower:
            modes.extend(
                ManaMode(
                        mode.bundle,
                        conditional=conditional,
                        restriction=ability_line,
                        side_effects=side_effects,
                        requires_choice=requires_choice,
                    )
                for mode in _any_color_modes(2)
            )
            continue
        if "one mana of any color in your commander's color identity" in lower:
            allowed = commander_colors or tuple(color for color in record.color_identity if color in "WUBRG")
            modes.extend(
                ManaMode(
                        mode.bundle,
                        conditional=conditional,
                        restriction=ability_line,
                        side_effects=side_effects,
                        requires_choice=requires_choice,
                    )
                for mode in _any_color_modes(1, allowed)
            )
            continue
        if _is_unrestricted_any_output(lower):
            allowed = ("W", "U", "B", "R", "G", "C") if "any type" in lower else ("W", "U", "B", "R", "G")
            modes.extend(
                ManaMode(
                        mode.bundle,
                        conditional=conditional,
                        restriction=ability_line,
                        side_effects=side_effects,
                        requires_choice=requires_choice,
                    )
                for mode in _any_color_modes(1, allowed)
            )
            continue

        symbols = _bundle_from_symbols(clause)
        if sum(symbols.values()) > 0:
            # "{U} or {R}" is separate one-mana modes rather than a bundle.
            if " or " in lower and sum(symbols.values()) > 1:
                for color, amount in symbols.items():
                    if not amount:
                        continue
                    bundle = normalize_mana_bundle(None)
                    bundle[color] = 1
                    modes.append(
                        ManaMode(
                            bundle,
                            conditional=conditional,
                            restriction=ability_line,
                            side_effects=side_effects,
                            requires_choice=requires_choice,
                        )
                    )
            else:
                modes.append(
                    ManaMode(
                        symbols,
                        conditional=conditional,
                        restriction=ability_line,
                        side_effects=side_effects,
                        requires_choice=requires_choice,
                    )
                )

    # Scryfall's produced_mana is a useful fallback, but not enough evidence to
    # claim a complex source is unconditional.
    if not modes and record.produced_mana and not _has_unresolved_dynamic_output(oracle):
        # produced_mana says what a card can make, not whether the activation is
        # currently legal or what nonmana costs/restrictions apply. A fallback
        # is therefore always conditional and is never silently auto-spent by
        # the authoritative engine.
        fallback_conditional = True
        for color in record.produced_mana:
            if color not in MANA_COLORS:
                continue
            bundle = normalize_mana_bundle(None)
            bundle[color] = 1
            modes.append(
                ManaMode(
                    bundle,
                    conditional=fallback_conditional,
                    restriction="Oracle-dependent mana mode" if fallback_conditional else "",
                    requires_choice=fallback_conditional,
                )
            )

    # Deduplicate modes while retaining the stricter representation.
    dedup: dict[tuple[tuple[str, int], ...], ManaMode] = {}
    for mode in modes:
        key = tuple(sorted((k, v) for k, v in mode.bundle.items() if v))
        prior = dedup.get(key)
        if prior is None or (prior.conditional and not mode.conditional):
            dedup[key] = mode
    return tuple(dedup.values())


def parsed_cost(cost: str, commander_tax: int = 0) -> dict[str, int]:
    requirements, complex_symbols = mana_cost_to_vector(cost)
    if complex_symbols:
        raise ManaPlanError(f"Cost contains unsupported symbols: {complex_symbols}")
    requirements["GENERIC"] += commander_tax
    return requirements


def _ordinary_payment_sufficient(
    pool: Mapping[str, int],
    fixed_need: Mapping[str, int],
    generic_need: int,
    reserve: Mapping[str, int],
    spending_policy: Any | None = None,
) -> bool:
    if spending_policy is not None:
        return spending_policy.allocate(pool,{**fixed_need,'GENERIC':generic_need},reserve=reserve) is not None
    remaining = dict(pool)
    for color in MANA_COLORS:
        needed = fixed_need[color] + reserve[color]
        if remaining[color] < needed:
            return False
        remaining[color] -= fixed_need[color]
    return sum(remaining.values()) >= generic_need + sum(reserve.values())


def _snow_payment_option(
    pool: Mapping[str, int],
    snow_pool: Mapping[str, int],
    *,
    fixed_need: Mapping[str, int],
    generic_need: int,
    reserve: Mapping[str, int],
    snow_required: int,
    spending_policy: Any | None = None,
) -> dict[str, int] | None:
    if not snow_required:
        return (
            normalize_mana_bundle(None)
            if _ordinary_payment_sufficient(
                pool,
                fixed_need,
                generic_need,
                reserve,
                spending_policy,
            )
            else None
        )
    if (spending_policy is None and _quorune_rules_native is not None
            and _quorune_rules_native.MANA_SEARCH_COLORS == MANA_COLORS):
        prepared = _quorune_rules_native.unrestricted_snow_payment(
            pool, snow_pool, fixed_need, reserve, generic_need, snow_required,
        )
        if prepared is not None:
            payable, amounts = prepared
            return dict(zip(MANA_COLORS, amounts, strict=True)) if payable else None
    option = normalize_mana_bundle(None)
    order = tuple(
        sorted(
            MANA_COLORS,
            key=lambda color: (
                pool[color] - fixed_need[color] - reserve[color],
                color == "C",
                color,
            ),
            reverse=True,
        )
    )

    def choose(index: int, remaining: int) -> dict[str, int] | None:
        if remaining == 0:
            after = dict(pool)
            for color in MANA_COLORS:
                after[color] -= option[color]
            return (
                dict(option)
                if _ordinary_payment_sufficient(
                    after,
                    fixed_need,
                    generic_need,
                    reserve,
                    spending_policy,
                )
                else None
            )
        if index >= len(order):
            return None
        color = order[index]
        maximum = min(remaining, snow_pool[color], pool[color])
        for amount in range(maximum, -1, -1):
            option[color] = amount
            found = choose(index + 1, remaining - amount)
            if found is not None:
                return found
        option[color] = 0
        return None

    return choose(0, snow_required)


def _unit_mana_colors(
    grouped: Sequence[tuple[ManaSource, Sequence[ManaMode]]],
) -> tuple[str, ...] | None:
    colors = []
    for _, modes in grouped:
        if len(modes) != 1:
            return None
        mode = modes[0]
        if (mode.side_effects or mode.triggered_mana or mode.tap_mana_multipliers or mode.land_mana_replacement_providers
                or not mode.base_fundable or mode.double_unspent or mode.devotion_color is not None):
            return None
        if any(color not in MANA_COLORS or type(amount) is not int or amount not in (0, 1)
               for color, amount in mode.bundle.items()):
            return None
        produced = [color for color, amount in mode.bundle.items() if amount]
        if len(produced) != 1:
            return None
        colors.append(produced[0])
    return tuple(colors)


def _select_unit_payment_sources(
    grouped: Sequence[tuple[ManaSource, Sequence[ManaMode]]],
    colors: tuple[str, ...],
    starting_pool: Mapping[str, int],
    fixed_need: Mapping[str, int],
    reserve: Mapping[str, int],
    target_total: int,
) -> list[tuple[ManaSource, ManaMode]] | None:
    if (_quorune_rules_native is not None and len(grouped) == len(colors)
            and _quorune_rules_native.MANA_SEARCH_COLORS == MANA_COLORS):
        prepared = _quorune_rules_native.select_unit_mana_sources(
            colors, starting_pool, fixed_need, reserve, target_total,
        )
        if prepared is not None:
            payable, positions = prepared
            return [(grouped[position][0], grouped[position][1][0]) for position in positions] if payable else None
    deficits = {color: max(0, fixed_need[color] + reserve[color] - starting_pool[color]) for color in MANA_COLORS}
    capacity = Counter(colors)
    if any(amount > capacity[color] for color, amount in deficits.items()):
        return None
    required = sum(deficits.values())
    count = max(required, target_total - sum(starting_pool.values()))
    if count > len(colors):
        return None

    # Every source adds one unit and costs one activation. Use an early
    # source if it fills a deficit or leaves enough slots for all deficits.
    # This is the first minimum-size subset in the native search order.
    chosen = []
    for (source, modes), color in zip(grouped, colors, strict=True):
        if len(chosen) == count:
            break
        if deficits[color]:
            deficits[color] -= 1
            required -= 1
        elif len(chosen) + required == count:
            continue
        chosen.append((source, modes[0]))
    return chosen


def _native_mana_sources(grouped, starting_pool, starting_snow_pool, fixed_need,
                         reserve, generic_need, snow_required, prefer_lower_life_cost):
    from .triggered_mana import TriggeredManaOutput

    if (not grouped or len(grouped) > 128 or type(prefer_lower_life_cost) is not bool
            or type(generic_need) is not int or type(snow_required) is not int
            or min(generic_need, snow_required) < 0
            or any(set(values) != set(MANA_COLORS) for values in (
                starting_pool, starting_snow_pool, fixed_need, reserve,
            ))):
        return None

    def pool(values):
        if any(key not in MANA_COLORS or type(amount) is not int or not 0 <= amount <= 10**9
               for key, amount in values.items()):
            raise ValueError("Native mana search requires nonnegative integer mana pools")
        return tuple(values.get(color, 0) for color in MANA_COLORS)

    identities = {}

    def intern(value):
        if type(value) is not str:
            raise ValueError("Mana provider identities must be strings")
        return identities.setdefault(value, len(identities))

    groups = []
    try:
        for source, choices in grouped:
            if type(source) is not ManaSource or type(source.snow) is not bool:
                return None
            modes = []
            for mode in choices:
                if (type(mode) is not ManaMode or type(mode.conditional) is not bool
                        or mode.land_mana_replacement_providers
                        or any(type(output) is not TriggeredManaOutput for output in mode.triggered_mana)):
                    return None
                life = mode.projected_controller_life_cost() if prefer_lower_life_cost else 0
                if life < 0 or any(type(factor) is not int or factor < 1 for _, factor in mode.tap_mana_multipliers):
                    return None
                modes.append({
                    "base": pool(mode.bundle),
                    "multipliers": [(intern(provider), n) for provider, n in mode.tap_mana_multipliers],
                    "bonuses": [
                        (intern(output.provider_id), intern(output.modifier_id) if output.modifier_id is not None else None,
                         pool(output.bundle.bundle), output.snow) for output in mode.triggered_mana
                    ],
                    "base_fundable": mode.base_fundable, "conditional": mode.conditional,
                    "consumed": mode.consumes_source, "life": life,
                })
            groups.append({"index": intern(source.object_id), "snow": source.snow, "modes": modes})
        if len(identities) > 128:
            return None
        return _quorune_rules_native.select_mana_sources(
            groups, pool(starting_pool), pool(starting_snow_pool),
            {"fixed": pool(fixed_need), "reserve": pool(reserve), "generic": generic_need, "snow": snow_required},
            prefer_lower_life_cost,
        )
    except (TypeError, ValueError, OverflowError, UnicodeError):
        return None


def _select_payment_sources(
    grouped: Sequence[tuple[ManaSource, Sequence[ManaMode]]],
    *,
    starting_pool: Mapping[str, int],
    starting_snow_pool: Mapping[str, int],
    fixed_need: Mapping[str, int],
    generic_need: int,
    reserve: Mapping[str, int],
    snow_required: int,
    spending_policy: Any | None = None,
    prefer_lower_life_cost: bool = False,
) -> list[tuple[ManaSource, ManaMode]] | None:
    target_total = (
        sum(fixed_need.values())
        + generic_need
        + snow_required
        + sum(reserve.values())
    )
    if (not snow_required and spending_policy is None and generic_need >= 0
            and min(fixed_need.values()) >= 0 and min(reserve.values()) >= 0 and min(starting_pool.values()) >= 0):
        unit_colors = _unit_mana_colors(grouped)
        if unit_colors is not None:
            return _select_unit_payment_sources(grouped, unit_colors, starting_pool, fixed_need, reserve, target_total)
    simple = spending_policy is None and not snow_required
    if _quorune_rules_native is not None and spending_policy is None:
        native = _native_mana_sources(
            grouped, starting_pool, starting_snow_pool, fixed_need,
            reserve, generic_need, snow_required, prefer_lower_life_cost,
        )
        if native is not None:
            selected, positions, _ = native
            return [(grouped[i][0], grouped[i][1][j]) for i, j in positions] if selected else None

    suffix_capacity = [0] * (len(grouped) + 1)
    for index in range(len(grouped) - 1, -1, -1):
        capacities = []
        for mode in grouped[index][1]:
            output, _ = mode.funding_output()
            capacity = sum(output.values())
            if mode.land_mana_replacement_providers:
                uncapped = mode.production_output(frozenset(mode.land_mana_replacement_providers))
                capacity += max(0, sum(uncapped.values()) - sum(mode.production_output().values()))
            capacities.append(capacity)
        suffix_capacity[index] = suffix_capacity[index + 1] + max(capacities)
    best: list[tuple[ManaSource, ManaMode]] | None = None
    best_score: tuple[int, int] | None = None
    # The remaining search only reads the pools, the source index and departed
    # providers. A previously explored path can replace this prefix if its
    # activation/life score is at least as good. Keep the first path on ties.
    visited: dict[tuple[int, tuple[int, ...], tuple[int, ...], frozenset[str]], tuple[int, int]] = {}

    providers = {ref for _, modes in grouped for mode in modes for output in mode.triggered_mana
                 for ref in (output.provider_id, output.modifier_id)}
    providers.update(ref for _, modes in grouped for mode in modes for ref, _ in mode.tap_mana_multipliers)
    providers.update(ref for _, modes in grouped for mode in modes for ref in mode.land_mana_replacement_providers)
    needs = tuple((color, fixed_need[color] + reserve[color]) for color in MANA_COLORS
                  if fixed_need[color] + reserve[color])

    def dfs(
        index: int,
        pool: dict[str, int],
        snow_pool: dict[str, int],
        chosen: list[tuple[ManaSource, ManaMode]],
        departed: frozenset[str],
        life_cost: int,
    ) -> None:
        nonlocal best, best_score
        score = (len(chosen), life_cost)
        if best_score is not None and score >= best_score:
            return
        # Excess colors are interchangeable only for unrestricted generic
        # payments. Retain actual mana and chosen steps for the winning path.
        balances = ((sum(pool.values()), *(min(pool[c], amount) for c, amount in needs))
                    if simple else tuple(pool.values()))
        key = index, balances, () if simple else tuple(snow_pool.values()), departed & providers
        previous = visited.get(key)
        if previous is not None and previous <= score:
            return
        if previous is not None or len(visited) < 32_768:
            visited[key] = score
        if _snow_payment_option(
            pool,
            snow_pool,
            fixed_need=fixed_need,
            generic_need=generic_need,
            reserve=reserve,
            snow_required=snow_required,
            spending_policy=spending_policy,
        ) is not None:
            best = list(chosen)
            best_score = score
            return
        if index >= len(grouped):
            return
        if sum(pool.values()) + suffix_capacity[index] < target_total:
            return
        source, modes = grouped[index]
        projected = [(mode, *mode.funding_output(base_snow=source.snow, departed=departed)) for mode in modes]
        projected.sort(
            key=lambda step: (
                -sum(
                    min(step[1].get(color, 0), fixed_need[color])
                    for color in MANA_COLORS
                ),
                -sum(step[1].values()),
                step[0].conditional,
            ),
        )
        for mode, produced, snow in projected:
            next_pool = dict(pool)
            next_snow_pool = dict(snow_pool)
            _add_planned_output(next_pool, next_snow_pool, produced, snow)
            chosen.append((source, mode))
            mode_cost = mode.projected_controller_life_cost() if prefer_lower_life_cost else 0
            dfs(index + 1, next_pool, next_snow_pool, chosen,
                departed | {source.object_id} if mode.consumes_source else departed,
                life_cost + mode_cost)
            chosen.pop()
        dfs(index + 1, pool, snow_pool, chosen, departed, life_cost)

    dfs(0, dict(starting_pool), dict(starting_snow_pool), [], frozenset(), 0)
    return best


def _add_planned_output(pool, snow_pool, produced, snow):
    for color, amount in produced.items():
        pool[color] += amount
    for color, amount in snow.items():
        snow_pool[color] += amount


def _planned_output_pools(steps, starting_pool, starting_snow_pool):
    pool, snow_pool = dict(starting_pool), dict(starting_snow_pool)
    departed: frozenset[str] = frozenset()
    for source, mode in steps:
        _add_planned_output(pool, snow_pool, *mode.funding_output(base_snow=source.snow, departed=departed))
        if mode.consumes_source:
            departed |= {source.object_id}
    return pool, snow_pool


def auto_plan_payment(
    requirements: dict[str, int],
    sources: Iterable[ManaSource],
    *,
    allow_conditional: bool = False,
    reserve: dict[str, int] | None = None,
    starting_pool: dict[str, int] | None = None,
    snow_required: int = 0,
    starting_snow_pool: dict[str, int] | None = None,
    spending_policy: Any | None = None,
    funding: ManaPlanFunding | None = None,
    prefer_lower_life_cost: bool = False,
) -> ManaPlan:
    """Find a deterministic one-activation-per-source payment plan.

    This planner is intentionally conservative.  Sources with sacrifice costs,
    opponent-dependent output, or other unresolved choices are excluded unless
    ``allow_conditional`` is requested.  The chosen exact activations remain in
    the event history for auditability.
    """

    reserve = normalize_mana_bundle(reserve)
    starting_pool = normalize_mana_bundle(starting_pool)
    starting_snow_pool = normalize_mana_bundle(starting_snow_pool)
    if type(snow_required) is not int or snow_required < 0:
        raise ManaPlanError("Snow-mana requirement must be nonnegative")
    if any(
        starting_snow_pool[color] > starting_pool[color]
        for color in MANA_COLORS
    ):
        raise ManaPlanError("Snow-mana provenance exceeds the starting pool")
    fixed_need = normalize_mana_bundle(None)
    for color in MANA_COLORS:
        fixed_need[color] = int(requirements.get(color, 0))
    generic_need = int(requirements.get("GENERIC", 0))

    # DFS chooses at most one mode per source.  Commander boards are small enough
    # for this bounded search; pruning keeps it practical.
    sources = tuple(sources)
    grouped: list[tuple[ManaSource, list[ManaMode]]] = []
    for source in sources:
        modes = [
            mode
            for mode in source.modes
            if mode.price is None and not mode.intermediate_only
            and not mode.requires_choice and (allow_conditional or not mode.conditional)
        ]
        if modes:
            grouped.append((source, modes))
    providers = {provider for source in sources for mode in source.modes for output in mode.triggered_mana
                 for provider in (output.provider_id, output.modifier_id)}
    grouped.sort(key=lambda pair: (pair[0].object_id in providers and any(mode.consumes_source for mode in pair[1]),
        len(pair[1]), -max(sum(mode.funding_output()[0].values()) for mode in pair[1]), pair[0].ref))

    best = _select_payment_sources(
        grouped,
        starting_pool=starting_pool,
        starting_snow_pool=starting_snow_pool,
        fixed_need=fixed_need,
        generic_need=generic_need,
        reserve=reserve,
        snow_required=snow_required,
        spending_policy=spending_policy,
        prefer_lower_life_cost=prefer_lower_life_cost,
    )
    if (best is not None and funding is not None and funding.life_budget is not None
            and sum(funding.life_debit(mode) for _, mode in best) > funding.life_budget):
        best = None
    if best is None:
        if funding is None:
            raise ManaPlanError("No conservative mana plan can satisfy the declared cost")
        from .mana_planning import ordered_mana_selection

        def can_pay(pool, snow_pool):
            return _snow_payment_option(
                pool, snow_pool, fixed_need=fixed_need, generic_need=generic_need,
                reserve=reserve, snow_required=snow_required, spending_policy=spending_policy,
            ) is not None

        unrestricted_demand = (fixed_need, generic_need, reserve) if spending_policy is None and not snow_required else None
        ordered = ordered_mana_selection(
            sources, funding, can_pay, allow_conditional=allow_conditional,
            unrestricted_demand=unrestricted_demand,
            minimum_total=sum(fixed_need.values()) + generic_need + sum(reserve.values()),
        )
        if ordered is None:
            raise ManaPlanError("No conservative mana plan can satisfy the declared cost")
        steps, pool, snow_pool = ordered
    else:
        pool, snow_pool = _planned_output_pools(best, starting_pool, starting_snow_pool)
        steps = [(source, mode, {}) for source, mode in best]
    activations = _mana_plan_steps(steps)

    snow_payment = _snow_payment_option(
        pool,
        snow_pool,
        fixed_need=fixed_need,
        generic_need=generic_need,
        reserve=reserve,
        snow_required=snow_required,
        spending_policy=spending_policy,
    )
    if snow_payment is None:
        raise ManaPlanError("Planner could not assign required snow mana")
    for color in MANA_COLORS:
        pool[color] -= snow_payment[color]
    if spending_policy is not None:
        payment=spending_policy.allocate(pool,requirements,reserve=reserve)
        if payment is None:raise ManaPlanError('Planner could not allocate actual mana under spending permissions')
        return ManaPlan(activations=activations,payment=payment,snow_payment=snow_payment)
    payment = normalize_mana_bundle(None)
    # Pay fixed symbols first.
    for color in MANA_COLORS:
        amount = fixed_need[color]
        if pool[color] < amount:
            raise ManaPlanError(f"Planner internal error: missing {color}")
        pool[color] -= amount
        payment[color] += amount
    # Preserve requested reserves while paying generic.
    for _ in range(generic_need):
        candidates = [
            color for color in MANA_COLORS if pool[color] > reserve[color]
        ]
        if not candidates:
            raise ManaPlanError("Planner could not preserve requested mana reserve")
        color = sorted(candidates, key=lambda c: (pool[c] - reserve[c], c), reverse=True)[0]
        pool[color] -= 1
        payment[color] += 1

    return ManaPlan(
        activations=activations,
        payment=payment,
        snow_payment=snow_payment,
    )


def _mana_plan_steps(steps):
    activations = []
    departed: frozenset[str] = frozenset()
    for source, mode, payment in steps:
        activations.append(_mana_plan_step(source, mode, payment, departed))
        if mode.consumes_source:
            departed |= {source.object_id}
    return activations


def _mana_plan_step(source, mode, payment, departed):
    activation = {
        "source": source.ref if mode.exiles_hand_source else source.object_id,
        "source_ref": source.ref,
        "bundle": {color: amount for color, amount in mode.bundle.items() if amount},
        "side_effects": list(mode.side_effects),
        "conditional": mode.conditional,
        "restriction": mode.restriction,
    }
    if not mode.tap_source:
        activation["tap_source"] = False
    if mode.price is not None:
        activation["input"] = ManaStepInput(*mode.price.key, payment).to_dict()
    if mode.triggered_mana:
        from .triggered_mana import triggered_mana_selection
        from .triggered_mana_model import TRIGGERED_MANA_OPTION_FIELD

        surviving = tuple(output for output in mode.triggered_mana if output.survives(departed))
        selection = triggered_mana_selection(mode.bundle, surviving)
        if selection is not None:
            activation[TRIGGERED_MANA_OPTION_FIELD] = selection
    return activation
