from __future__ import annotations

"""Typed dataclass specification for fixed-output activated mana abilities."""

from dataclasses import dataclass
from typing import Any, Mapping

from .activation_condition_model import ActivationCondition
from .activation_mana_cost import ActivationManaCostOption
from .activation_usage import ActivationLimit
from .fixed_mana_abilities_modes import (
    FixedManaAbilityError,
    FixedManaMode,
    LUCK_COUNTER_MANA_OUTPUT,
    MANA_COST_KEYS,
    MANA_KEYS,
    _ABILITY_ID,
    _colored_mana_modes,
    _exact_fields,
    _fixed_hybrid_filter_modes,
    _life_modes_match,
    _parse_fixed_mana_modes,
    _selected_mana_choice_is_closed,
    _symbol_bundle,
)
from .fixed_mana_results import (
    DISCARD_HAND_MANA_SOURCE,
    EXERT_MANA_SOURCE,
    FixedManaResultSpec,
    GAIN_CONTROLLER_LIFE,
    LOSE_LIFE_ALL,
    SOURCE_COUNTER_MANA_RESULTS,
)
from .fixed_mana_spend_templates import fixed_mana_spend_rule_template
from .mana_restriction_model import valid_mana_ability_spend_restriction
from .mana_spend_rules import DRAGON_LIFE_GAIN_MANA_RESTRICTION, decode_mana_spend_rule
from .native_rules import native
from .next_cast_library_model import NEXT_CAST_LIBRARY_ACCESS, printed_next_cast_library_mana
from .replacement.immutable import FrozenMap, thaw_value
from .rules.activation_counter_cost import SourceCounterRemovalCost
from .rules.exert_mana import EXERT_MANA_PRICE, EXERT_MANA_RESTRICTION, has_exact_exert_mana_text
from .rules.forage_mana import forage_mana_modes, forage_mana_text, has_forage_mana_choice
from .rules.whole_hand_mana import whole_hand_mana_text


@dataclass(frozen=True, slots=True)
class FixedActivatedManaAbilitySpec:
    ability_id: str
    line_index: int
    oracle_line: str
    cost_text: str
    effect_text: str
    mana_cost: FrozenMap
    tap_source: bool
    sacrifice_source: bool
    life_payment: int
    modes: tuple[FixedManaMode, ...]
    spend_restriction: str | None = None
    activation_limit: ActivationLimit | None = None
    activation_conditions: tuple[ActivationCondition, ...] = ()
    source_counter_removal_cost: SourceCounterRemovalCost | None = None
    source_counter_placement_cost: Any = None
    result: FixedManaResultSpec | None = None
    choices: tuple[Any, ...] = ()
    mana_cost_options: tuple[ActivationManaCostOption, ...] = ()
    luck_counter_color_choice: bool = False
    exile_source_from_hand: bool = False
    energy_payment: int = 0

    def _validate_choices(self):
        if not isinstance(self.choices, tuple):
            raise FixedManaAbilityError("Fixed mana choices must be immutable")
        if not self.choices:
            return
        from .abilities import CostChoice
        if has_forage_mana_choice(self):
            self._validate_forage_mana_choices(CostChoice(kind="forage"))
            return
        if (
            not isinstance(self.choices, tuple) or len(self.choices) != 1
            or not isinstance(self.choices[0], CostChoice)
            or not _selected_mana_choice_is_closed(self.choices[0]) or self.result is not None
        ):
            raise FixedManaAbilityError("Selected fixed mana requires one closed discard, sacrifice or tap cost and no result rider")

    def _validate_forage_mana_choices(self, choice):
        if (
            self.choices != (choice,) or not self.tap_source
            or not forage_mana_text(self.cost_text, self.effect_text)
            or self.modes != forage_mana_modes() or any(self.mana_cost.values())
            or any((
                self.sacrifice_source, self.life_payment, self.result, self.spend_restriction,
                self.activation_limit, self.activation_conditions, self.mana_cost_options,
                self.source_counter_removal_cost, self.luck_counter_color_choice, self.exile_source_from_hand,
            ))
        ):
            raise FixedManaAbilityError("Forage mana requires its exact tap, resource selection and two-color bundle")

    def _validate_source_counter_result(self):
        if self.result is None or self.result.schema_version not in SOURCE_COUNTER_MANA_RESULTS:
            return
        placed = self.result.counter_name
        output = native.native_mana_counter_output(placed)
        if (
            not self.tap_source or self.cost_text.strip() != "{T}"
            or self.modes != _parse_fixed_mana_modes(output)
            or any((
                self.sacrifice_source, self.life_payment, self.choices, self.activation_limit,
                self.activation_conditions, self.spend_restriction, self.source_counter_removal_cost,
                self.mana_cost_options, sum(self.mana_cost.values()),
            ))
        ):
            raise FixedManaAbilityError(f"A mana {placed} counter requires its exact unmodified tap ability")

    def _validate_energy_price(self):
        if type(self.energy_payment) is not int or self.energy_payment not in (0, 1, 3):
            raise FixedManaAbilityError("Invalid fixed energy price")
        if self.energy_payment and (
            not self.tap_source or any(self.mana_cost.values())
            or self.modes != _colored_mana_modes(self.energy_payment)
            or any((
                self.life_payment, self.sacrifice_source, self.choices, self.spend_restriction,
                self.activation_limit, self.activation_conditions, self.source_counter_removal_cost,
                self.result, self.mana_cost_options, self.luck_counter_color_choice, self.exile_source_from_hand,
            ))
        ):
            raise FixedManaAbilityError("Energy mana requires a tap and matching unrestricted colored output")

    def _validate_exert_price(self):
        if self.result is None or self.result.kind != EXERT_MANA_SOURCE:
            return
        if (
            not self.tap_source or self.modes != (FixedManaMode(red=2),)
            or dict(self.mana_cost) != EXERT_MANA_PRICE or self.spend_restriction != EXERT_MANA_RESTRICTION
            or not has_exact_exert_mana_text(self.cost_text, self.effect_text)
            or any((
                self.sacrifice_source, self.life_payment, self.choices, self.activation_limit,
                self.activation_conditions, self.source_counter_removal_cost,
                self.mana_cost_options, self.luck_counter_color_choice, self.exile_source_from_hand,
            ))
        ):
            raise FixedManaAbilityError("Exert mana requires its exact red tap price, output and spend rider")

    def _validate_whole_hand_mana_price(self):
        if self.result is None or self.result.kind != DISCARD_HAND_MANA_SOURCE:
            return
        if (
            self.tap_source or not self.sacrifice_source
            or not whole_hand_mana_text(self.cost_text, self.effect_text)
            or self.modes != _parse_fixed_mana_modes("Add three mana of any one color.")
            or any(self.mana_cost.values())
            or any((
                self.life_payment, self.choices, self.activation_limit,
                self.activation_conditions, self.spend_restriction, self.source_counter_removal_cost,
                self.mana_cost_options, self.luck_counter_color_choice, self.exile_source_from_hand,
            ))
        ):
            raise FixedManaAbilityError("Whole-hand mana costs require their exact sacrifice and three-mana choice")

    def _validate_mana_doubling(self):
        from .fixed_mana_results import DOUBLE_UNSPENT_MANA, double_unspent_mana_text

        if self.result is None or self.result.kind != DOUBLE_UNSPENT_MANA:
            return
        if (
            not self.tap_source or self.modes or self.mana_cost["GENERIC"] != 3
            or any(self.mana_cost[color] for color in MANA_KEYS)
            or not double_unspent_mana_text(self.cost_text, self.effect_text)
            or any((
                self.sacrifice_source, self.life_payment, self.spend_restriction,
                self.choices, self.activation_limit, self.activation_conditions,
                self.source_counter_removal_cost, self.mana_cost_options,
                self.luck_counter_color_choice, self.exile_source_from_hand,
            ))
        ):
            raise FixedManaAbilityError("Mana doubling requires its ordinary tap price and no fixed output")

    def _validate_next_cast_library_mana(self):
        if self.result is None or self.result.kind != NEXT_CAST_LIBRARY_ACCESS:
            return
        if (
            not self.tap_source or not printed_next_cast_library_mana(self.cost_text, self.effect_text)
            or self.modes != (_symbol_bundle("{W}{U}{B}{R}{G}"),)
            or self.mana_cost.get("GENERIC") != 4 or sum(self.mana_cost.values()) != 4
            or any((
                self.sacrifice_source, self.life_payment, self.choices, self.activation_limit,
                self.activation_conditions, self.spend_restriction, self.source_counter_removal_cost,
                self.mana_cost_options, self.luck_counter_color_choice, self.exile_source_from_hand,
            ))
        ):
            raise FixedManaAbilityError("Next-cast library mana requires exactly four mana, a source tap and WUBRG")

    def _validate_identity_and_costs(self) -> dict[str, int]:
        if self.result is not None and not isinstance(self.result, FixedManaResultSpec):
            raise FixedManaAbilityError("Fixed mana result must be typed or absent")
        if self.result is not None and self.sacrifice_source and self.result.schema_version not in {3, 6}:
            raise FixedManaAbilityError("Fixed mana result with source sacrifice requires independent information timing")
        if self.result is not None and self.result.schema_version == 2:
            cost = self.source_counter_removal_cost
            if cost is None or cost.schema_version != 1 or cost.counter_name != self.result.counter_name:
                raise FixedManaAbilityError("Counter-depletion results require their matching named source-counter cost")
        if (
            not isinstance(self.ability_id, str)
            or _ABILITY_ID.fullmatch(self.ability_id) is None
        ):
            raise FixedManaAbilityError("Fixed mana ability ID must be abN")
        if type(self.line_index) is not int or self.line_index < 0:
            raise FixedManaAbilityError(
                "Fixed mana ability line_index must be nonnegative"
            )
        if any(
            not isinstance(value, str) or not value
            for value in (
                self.oracle_line,
                self.cost_text,
                self.effect_text,
            )
        ):
            raise FixedManaAbilityError(
                "Fixed mana ability text fields must be nonempty"
            )
        if not isinstance(self.mana_cost, FrozenMap):
            if not isinstance(self.mana_cost, Mapping):
                raise FixedManaAbilityError(
                    "Fixed mana activation cost must be an object"
                )
            object.__setattr__(self, "mana_cost", FrozenMap(self.mana_cost))
        mana = thaw_value(self.mana_cost)
        if set(mana) != set(MANA_COST_KEYS) or any(
            type(value) is not int or value < 0 for value in mana.values()
        ):
            raise FixedManaAbilityError(
                "Fixed mana activation cost must contain canonical mana keys"
            )
        if type(self.tap_source) is not bool or type(self.sacrifice_source) is not bool:
            raise FixedManaAbilityError(
                "Fixed mana source-cost flags must be booleans"
            )
        self._validate_energy_price()
        if type(self.life_payment) is not int or self.life_payment < 0:
            raise FixedManaAbilityError(
                "Fixed mana life payment must be a nonnegative integer"
            )
        if (
            not isinstance(self.modes, tuple)
            or (not self.modes and (self.result is None or self.result.schema_version != 7))
            or any(not isinstance(mode, FixedManaMode) for mode in self.modes)
        ):
            raise FixedManaAbilityError(
                "Fixed mana ability requires typed output modes"
            )
        if len(self.modes) != len({tuple(mode.bundle.items()) for mode in self.modes}):
            raise FixedManaAbilityError(
                "Fixed mana ability output modes must be unique"
            )
        return mana

    def _validate_riders_and_flags(self, mana: dict[str, int]) -> None:
        self._validate_source_counter_result()
        self._validate_exert_price()
        self._validate_whole_hand_mana_price()
        self._validate_mana_doubling()
        self._validate_next_cast_library_mana()
        if self.result is not None and self.result.kind in {GAIN_CONTROLLER_LIFE, LOSE_LIFE_ALL} and (
            self.cost_text != "{T}" or not self.tap_source or any(mana.values())
            or not _life_modes_match(self.result, self.modes)
            or any((
                self.sacrifice_source, self.life_payment, self.spend_restriction, self.choices,
                self.activation_limit, self.activation_conditions, self.source_counter_removal_cost,
                self.mana_cost_options,
            ))
        ):
            raise FixedManaAbilityError("Printed life gain requires an ordinary tap and its exact output modes")
        if self.mana_cost_options and (
            not isinstance(self.mana_cost_options, tuple) or not self.tap_source or any(mana.values())
            or any((
                self.sacrifice_source, self.life_payment, self.choices, self.activation_limit,
                self.activation_conditions, self.spend_restriction, self.result, self.source_counter_removal_cost,
            ))
            or not _fixed_hybrid_filter_modes(self.mana_cost_options, self.modes)
        ):
            raise FixedManaAbilityError("Priced fixed mana requires a closed hybrid tap filter")
        if self.spend_restriction is not None and (
            not valid_mana_ability_spend_restriction(self.spend_restriction)
        ):
            raise FixedManaAbilityError(
                "Fixed mana spending restriction is unsupported"
            )
        if self.spend_restriction == DRAGON_LIFE_GAIN_MANA_RESTRICTION and (
            self.cost_text != "{T}" or not self.tap_source or self.modes != (_symbol_bundle("{G}"),)
            or any(mana.values())
            or any((
                self.sacrifice_source, self.life_payment, self.choices,
                self.activation_limit, self.activation_conditions, self.result,
                self.source_counter_removal_cost, self.mana_cost_options,
            ))
            or fixed_mana_spend_rule_template(" ".join(self.effect_text.split())) != ("Add {G}.", self.spend_restriction)
        ):
            raise FixedManaAbilityError("The Dragon life rider requires the exact tap and green output")
        spend_rule = decode_mana_spend_rule(self.spend_restriction)
        if spend_rule is not None and spend_rule.requires_choice and self.sacrifice_source:
            raise FixedManaAbilityError("Source-bound mana spending requires an available designation source")
        if self.activation_limit is not None and not isinstance(
            self.activation_limit, ActivationLimit
        ):
            try:
                object.__setattr__(
                    self,
                    "activation_limit",
                    ActivationLimit(self.activation_limit),
                )
            except (TypeError, ValueError) as exc:
                raise FixedManaAbilityError(
                    "Fixed mana activation limit is unsupported"
                ) from exc
        if not isinstance(self.activation_conditions, tuple) or any(
            not isinstance(condition, ActivationCondition)
            for condition in self.activation_conditions
        ):
            raise FixedManaAbilityError(
                "Fixed mana activation conditions must be typed predicates"
            )
        if self.source_counter_removal_cost is not None and not isinstance(
            self.source_counter_removal_cost, SourceCounterRemovalCost
        ):
            raise FixedManaAbilityError(
                "Fixed mana source counter cost must be typed or null"
            )
        if type(self.luck_counter_color_choice) is not bool or (
            self.luck_counter_color_choice and (
                not self.tap_source or self.modes != (_symbol_bundle("{C}"),)
                or any(mana.values())
                or any((
                    self.sacrifice_source, self.life_payment, self.choices, self.activation_limit,
                    self.activation_conditions, self.spend_restriction, self.result,
                    self.source_counter_removal_cost, self.mana_cost_options,
                ))
            )
        ):
            raise FixedManaAbilityError("Luck-counter color choice requires a tap-only colorless base mode")
        if type(self.exile_source_from_hand) is not bool:
            raise FixedManaAbilityError("Hand mana exile must be Boolean")
        if self.exile_source_from_hand and (
            any(mana.values()) or len(self.modes) != 1 or sum(self.modes[0].bundle.values()) != 1
            or any((
                self.tap_source, self.sacrifice_source, self.life_payment, self.choices,
                self.activation_limit, self.activation_conditions, self.spend_restriction,
                self.result, self.source_counter_removal_cost, self.mana_cost_options,
                self.luck_counter_color_choice,
            ))
        ):
            raise FixedManaAbilityError("Hand exile mana requires only its source and one fixed mana")

    def __post_init__(self) -> None:
        self._validate_choices()
        mana = self._validate_identity_and_costs()
        self._validate_riders_and_flags(mana)

    def to_dict(self) -> dict[str, Any]:
        value = {
            "ability_id": self.ability_id,
            "line_index": self.line_index,
            "oracle_line": self.oracle_line,
            "cost_text": self.cost_text,
            "effect_text": self.effect_text,
            "mana_cost": thaw_value(self.mana_cost),
            "tap_source": self.tap_source,
            "sacrifice_source": self.sacrifice_source,
            "life_payment": self.life_payment,
            "modes": [mode.to_dict() for mode in self.modes],
        }
        if self.energy_payment:
            value["energy_payment"] = self.energy_payment
        if self.luck_counter_color_choice:
            value["luck_counter_color_choice"] = True
        if self.exile_source_from_hand:
            value["exile_source_from_hand"] = True
        if self.result is not None:
            value["result"] = self.result.to_dict()
        if self.choices:
            value["choices"] = [choice.to_dict() for choice in self.choices]
        if self.mana_cost_options:
            value["mana_cost_options"] = [option.to_dict() for option in self.mana_cost_options]
        if self.activation_limit is not None:
            value["activation_limit"] = self.activation_limit.value
        if self.activation_conditions:
            value["activation_conditions"] = [
                condition.to_dict() for condition in self.activation_conditions
            ]
        if self.spend_restriction is not None:
            value["spend_restriction"] = self.spend_restriction
        if self.source_counter_removal_cost is not None:
            value["source_counter_removal_cost"] = (
                self.source_counter_removal_cost.to_dict()
            )
        if self.source_counter_placement_cost is not None:
            value["source_counter_placement_cost"] = (
                self.source_counter_placement_cost.to_dict()
            )
        return value

    @classmethod
    def from_dict(
        cls, value: Mapping[str, Any]
    ) -> "FixedActivatedManaAbilitySpec":
        from .abilities import CostChoice
        expected = {
            "ability_id",
            "line_index",
            "oracle_line",
            "cost_text",
            "effect_text",
            "mana_cost",
            "tap_source",
            "sacrifice_source",
            "life_payment",
            "modes",
        }
        if "energy_payment" in value:
            if value["energy_payment"] not in (1, 3):
                raise FixedManaAbilityError("An absent energy payment must be omitted")
            expected.add("energy_payment")
        if "activation_limit" in value:
            expected.add("activation_limit")
        if "activation_conditions" in value:
            expected.add("activation_conditions")
        if "spend_restriction" in value:
            expected.add("spend_restriction")
        if "source_counter_removal_cost" in value:
            expected.add("source_counter_removal_cost")
        if "source_counter_placement_cost" in value:
            expected.add("source_counter_placement_cost")
        if "result" in value:
            expected.add("result")
        if "choices" in value:
            expected.add("choices")
        if "mana_cost_options" in value:
            expected.add("mana_cost_options")
            if not isinstance(value["mana_cost_options"], list) or not value["mana_cost_options"]:
                raise FixedManaAbilityError("Declared hybrid filter prices must be a nonempty array")
        if "luck_counter_color_choice" in value:
            if value["luck_counter_color_choice"] is not True:
                raise FixedManaAbilityError("An absent luck-counter color choice must be omitted")
            expected.add("luck_counter_color_choice")
        if "exile_source_from_hand" in value:
            if value["exile_source_from_hand"] is not True:
                raise FixedManaAbilityError("An absent hand mana exile cost must be omitted")
            expected.add("exile_source_from_hand")
        _exact_fields(value, expected, field="fixed mana ability")
        mana_cost = value["mana_cost"]
        modes = value["modes"]
        activation_conditions = value.get("activation_conditions", [])
        raw_source_counter_cost = value.get("source_counter_removal_cost")
        raw_choices = value.get("choices", [])
        if not isinstance(raw_choices, list) or "choices" in value and not raw_choices:
            raise FixedManaAbilityError("Fixed mana choices must be a nonempty array when declared")
        if not isinstance(mana_cost, Mapping):
            raise FixedManaAbilityError("Fixed mana activation cost must be an object")
        if not isinstance(modes, list) or any(
            not isinstance(mode, Mapping) for mode in modes
        ):
            raise FixedManaAbilityError("Fixed mana output modes must be an array")
        if not isinstance(activation_conditions, list) or any(
            not isinstance(condition, Mapping)
            for condition in activation_conditions
        ):
            raise FixedManaAbilityError(
                "Fixed mana activation conditions must be an array"
            )
        if raw_source_counter_cost is not None and not isinstance(
            raw_source_counter_cost, Mapping
        ):
            raise FixedManaAbilityError(
                "Fixed mana source counter cost must be an object"
            )
        for field in ("ability_id", "oracle_line", "cost_text", "effect_text"):
            if not isinstance(value[field], str):
                raise FixedManaAbilityError(
                    f"Fixed mana ability {field} must be a string"
                )
        try:
            conditions = tuple(
                ActivationCondition.from_dict(condition)
                for condition in activation_conditions
            )
        except (TypeError, ValueError) as exc:
            raise FixedManaAbilityError(str(exc)) from exc
        return cls(
            ability_id=value["ability_id"],
            line_index=value["line_index"],
            oracle_line=value["oracle_line"],
            cost_text=value["cost_text"],
            effect_text=value["effect_text"],
            mana_cost=FrozenMap(mana_cost),
            tap_source=value["tap_source"],
            sacrifice_source=value["sacrifice_source"],
            life_payment=value["life_payment"],
            energy_payment=value.get("energy_payment", 0),
            modes=tuple(FixedManaMode.from_dict(mode) for mode in modes),
            spend_restriction=value.get("spend_restriction"),
            activation_limit=value.get("activation_limit"),
            activation_conditions=conditions,
            source_counter_removal_cost=(
                None
                if raw_source_counter_cost is None
                else SourceCounterRemovalCost.from_dict(
                    raw_source_counter_cost
                )
            ),
            source_counter_placement_cost=(
                None
                if "source_counter_placement_cost" not in value
                else __import__(
                    "quorune.activated_ability_descriptor",
                    fromlist=("decode_source_counter_placement_cost",),
                ).decode_source_counter_placement_cost(value["source_counter_placement_cost"])
            ),
            result=FixedManaResultSpec.from_dict(value["result"]) if "result" in value else None,
            luck_counter_color_choice=value.get("luck_counter_color_choice", False),
            exile_source_from_hand=value.get("exile_source_from_hand", False),
            choices=tuple(CostChoice.from_dict(choice) for choice in raw_choices),
            mana_cost_options=tuple(
                ActivationManaCostOption.from_dict(option)
                for option in value.get("mana_cost_options", ())
            ),
        )

    def to_activated_ability(self) -> Any:
        from .abilities import ActivatedAbility

        return ActivatedAbility(
            ability_id=self.ability_id,
            line_index=self.line_index,
            oracle_line=self.oracle_line,
            cost_text=self.cost_text,
            effect_text=self.effect_text,
            zones=("hand",) if self.exile_source_from_hand else ("battlefield",),
            mana=thaw_value(self.mana_cost),
            tap_source=self.tap_source,
            sacrifice_source=self.sacrifice_source,
            exile_source=self.exile_source_from_hand,
            life_payment=self.life_payment,
            energy_payment=self.energy_payment,
            mana_ability=True,
            fixed_mana_outputs=self.modes,
            dynamic_mana_output=LUCK_COUNTER_MANA_OUTPUT if self.luck_counter_color_choice else None,
            mana_spend_restriction=self.spend_restriction,
            activation_limit=self.activation_limit,
            activation_conditions=self.activation_conditions,
            source_counter_removal_cost=self.source_counter_removal_cost,
            source_counter_placement_cost=self.source_counter_placement_cost,
            fixed_mana_result=self.result,
            choices=self.choices,
            mana_cost_options=self.mana_cost_options,
        )
