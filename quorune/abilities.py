from __future__ import annotations

"""Conservative extraction of explicit activated abilities from Oracle text.

This module does *not* try to interpret arbitrary Magic prose.  It identifies
colon-form activated abilities, derives ordinary mana and a small set of
objective nonmana costs, and records anything else as uncompiled.  The rules
kernel can therefore expose Channel and other zone-specific abilities without
letting a pilot invent a cheaper cost or mutate state directly.
"""

from dataclasses import dataclass, field, replace
from .power_up_model import PowerUpSpec, POWER_UP_UNCOMPILED
from .fixed_mana_results import FixedManaResultSpec
from enum import Enum
import re
from typing import Any, Iterable, Mapping, Sequence
from .public_quantity_mana_model import validate_dynamic_mana_output as _validate_dynamic_mana_output

from .ability_line_normalization import strip_inline_reminder_and_granted_text as _strip_inline_reminder_and_granted_text
from .waterbend import FixedWaterbendCost
from .activation_usage import ActivationLimit
from .activation_cost_choice import CostChoice
from .rules.announced_hand_discard import announced_hand_discard_choice, validate_announced_hand_discard_ability
from .rules.announced_subtype_sacrifice import announced_subtype_sacrifice_choice, validate_announced_subtype_ability
from .activation_mana_cost import ActivationManaCostOption
from .rules.activation_counter_cost import SourceCounterRemovalCost
from .activation_condition_model import (
    ActivationCondition,
    ActivationConditionKind,
    activation_restriction_spec,
)
from .activation_restriction_composition import activation_restriction_from_effect
from .activated_ability_descriptor import (
    ABILITY_LOCAL_MANA_REDUCTION_FIELD, ACTIVATED_ABILITY_DESCRIPTOR_FIELDS, SOURCE_COUNTER_PLACEMENT_COST,
    SOURCE_COUNTER_PLACEMENT_FIELD, SOURCE_COUNTER_PLACEMENT_OFFER_FIELD,
    SOURCE_HAND_RETURN_FIELD, SOURCE_HAND_RETURN_OFFER, source_hand_return_mana_price,
    SOURCE_LIBRARY_BOTTOM_FIELD, SOURCE_LIBRARY_BOTTOM_OFFER,
    TOP_LIBRARY_EXILE_FIELD, decode_source_counter_placement_cost, source_library_bottom_mana_price, validate_activated_ability_descriptor,
)
from .characteristic_read_frames import read_compiled_descriptor
from . import native_rules
from .cumulative_counter_upkeep import CounterPlacementCostSpec
from .activation_cost_modifiers import (
    AbilityLocalManaReduction, ability_local_mana_reduction_from_dict, ability_local_reduction_origin_is_supported,
    validate_ability_local_mana_reduction,
)
from .granted_activation_model import (
    GRANTING_ATTACHMENT_PAYMENT_FIELD, GrantingAttachmentPayment,
    validate_bound_granting_attachment_payment,
)
from .boast import keyword_activation_restrictions,validate_boast_ability,validate_forecast_ability
from .forecast_model import FORECAST_UNCOMPILED
from .ability_line_normalization import forecast_cost_without_source_reveal
from .colored_hand_reveal_model import VariableColoredRevealPrice, VARIABLE_COLORED_REVEAL_PRICE_FIELD
from .replacement.immutable import FrozenMap, thaw_value
from .color_set_mana_abilities import ColorSetActivatedManaAbilitySpec
from .creature_subtypes import canonical_creature_subtype
from .fixed_mana_abilities import FixedManaMode, supports_hybrid_filter_price
from .activation_mana_restriction_text import _mana_spend_restriction
from .mana_restriction_model import valid_mana_ability_spend_restriction
from .rules.attachment_actions import fixed_equip_ability_spec
from .rules.source_references import (
    SourceReferenceSpec,
    source_self_permanent_type,
)
from .util import mana_cost_to_vector, normalize_mana_bundle, parse_mana_symbols

_ACTIVATE_ONLY_SORCERY = re.compile(
    r"(?:activate|craft) only as a sorcery", re.IGNORECASE
)
_PAY_LIFE = re.compile(r"^pay\s+(\d+)\s+life$", re.IGNORECASE)
_PAY_ENERGY = re.compile(
    r"^pay\s+(?:(?P<symbols>\{E\}(?:\s*\{E\})*)|"
    r"(?P<count>\d+|one|two|three|four|five|six|seven|eight|nine|ten)\s+\{E\})$",
    re.IGNORECASE,
)
_REMOVE_SOURCE_COUNTER = re.compile(
    r"^remove\s+(?P<count>a|an|one|two|three|four|five|six|seven|eight|"
    r"nine|ten|fifty|[1-9][0-9]*)\s+(?P<counter>[A-Za-z0-9+/-]+)\s+"
    r"counters?\s+from\s+(?P<source>.+)$",
    re.IGNORECASE,
)
_SACRIFICE_CHOICE = re.compile(
    r"^sacrifice\s+(?:(?P<another>another)\s+|(?P<count>a|an|one|two|three|\d+)\s+)"
    r"(?P<kind>creature|artifact|enchantment|land|permanent)s?(?:\s+you\s+control)?$",
    re.IGNORECASE,
)
_DISCARD_CHOICE = re.compile(
    r"^discard\s+(?P<count>a|an|one|two|three|\d+)\s+"
    r"(?:(?P<kind>creature|land|artifact|enchantment|instant|sorcery|planeswalker)\s+)?card(?:s)?$",
    re.IGNORECASE,
)
_RETURN_CHOICE = re.compile(
    r"^return\s+(?:a|an|one)\s+"
    r"(?P<kind>creature|artifact|enchantment|land|permanent|"
    r"plains|island|swamp|mountain|forest)"
    r"(?:\s+you\s+control)?\s+to\s+its\s+owner'?s\s+hand$",
    re.IGNORECASE,
)
_LIBRARY_LAND_SEARCH = re.compile(
    r"search your library for (?:an?|up to one) "
    r"(?P<types>[A-Za-z ]+?(?: or [A-Za-z ]+?)*) card, "
    r"put (?:it|that card) onto the battlefield",
    re.IGNORECASE,
)
_LIBRARY_MOVEMENT_SIGNAL = re.compile(
    r"\b(?:draw|draws|mill|mills|surveil|explore|discover|cascade|manifest|"
    r"cloak|recruit|connive|learn|ripple|hideaway|seek)\b",
    re.IGNORECASE,
)
_SUPPORTED_LIBRARY_LAND_SEARCH_TYPES = frozenset(
    {
        "basic land",
        "plains",
        "island",
        "swamp",
        "mountain",
        "forest",
    }
)

_NUMBER_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3}
_NUMBER_WORDS.update(
    {
        "four": 4,
        "five": 5,
        "six": 6,
        "seven": 7,
        "eight": 8,
        "nine": 9,
        "ten": 10,
        "fifty": 50,
    }
)


_DYNAMIC_MANA_OUTPUTS = frozenset({"opponent_land_colors"})


@dataclass(frozen=True, slots=True)
class ActivatedAbility:
    ability_id: str
    line_index: int
    oracle_line: str
    cost_text: str
    effect_text: str
    zones: tuple[str, ...]
    mana: Mapping[str, int]
    complex_symbols: tuple[str, ...] = ()
    mana_cost_options: tuple[ActivationManaCostOption, ...] = ()
    tap_source: bool = False
    untap_source: bool = False
    discard_source: bool = False
    sacrifice_source: bool = False
    exile_source: bool = False
    life_payment: int = 0
    energy_payment: int = 0
    random_discard_payment: int = 0
    waterbend: FixedWaterbendCost | None = None
    loyalty_delta: int | None = None
    source_counter_removal_cost: SourceCounterRemovalCost | None = None
    choices: tuple[CostChoice, ...] = ()
    uncompiled_costs: tuple[str, ...] = ()
    mana_ability: bool = False
    sorcery_speed: bool = False
    generic_reduction_per_legendary_creature: int = 0
    builtin_semantic_key: str | None = None
    target_schema: FrozenMap | None = None
    crew_threshold: int | None = None
    fixed_mana_outputs: tuple[FixedManaMode, ...] = ()
    color_set_mana_output: ColorSetActivatedManaAbilitySpec | None = None
    activation_limit: ActivationLimit | None = None
    library_search_types: tuple[str, ...] = ()
    activation_conditions: tuple[ActivationCondition, ...] = ()
    dynamic_mana_output: str | FrozenMap | None = None
    mana_spend_restriction: str | None = None
    power_up: PowerUpSpec | None = None
    fixed_mana_result: FixedManaResultSpec | None = None
    announced_x_symbols: int | None = None
    announced_x_minimum: int = 0
    boast: bool = False
    reconfigure: bool = False
    forecast: bool = False
    granting_attachment_payment: GrantingAttachmentPayment | None = None
    saddle_threshold: int | None = None
    ability_local_mana_reduction: AbilityLocalManaReduction | None = None
    variable_colored_reveal_price: VariableColoredRevealPrice | None = None
    mill_library_cost: int = 0
    exile_library_top: bool = False
    exert_source: bool = False
    discard_hand: bool = False
    source_library_bottom: bool = False
    source_hand_return: bool = False
    source_counter_placement_cost: CounterPlacementCostSpec | None = None
    loyalty_x: bool = False
    announced_energy_reanimation: bool = False
    activation_grantor: str | None = None
    linked_exile_mana_value: bool = False

    def __post_init__(self) -> None:
        if type(self.reconfigure) is not bool:
            raise ValueError('Reconfigure marker must be boolean')
        if self.activation_grantor is not None and (
            type(self.activation_grantor) is not str or not self.activation_grantor.strip()
            or self.activation_grantor.startswith("$") or not self.builtin_semantic_key
            or self.zones != ("battlefield",) or self.mana_ability
        ):
            raise ValueError("An activation grantor requires one bound battlefield ability")
        if self.granting_attachment_payment is not None:
            validate_bound_granting_attachment_payment(self)
        from .activation_x import validate_activation_x_ability
        validate_activation_x_ability(self)
        validate_announced_subtype_ability(self)
        from .rules.announced_energy_reanimation import validate_energy_reanimation_ability
        validate_energy_reanimation_ability(self)
        from .rules.announced_artifact_sacrifice_return import validate_announced_artifact_sacrifice_ability
        validate_announced_artifact_sacrifice_ability(self)
        from .rules.named_counter_bounce import validate_named_counter_bounce_ability
        validate_named_counter_bounce_ability(self)
        validate_announced_hand_discard_ability(self)
        from .rules.selected_untap_price import validate_untap_activation
        validate_untap_activation(self)
        from .rules.linked_loyalty_exile_model import validate_loyalty_x_ability
        validate_loyalty_x_ability(self)
        price = self.variable_colored_reveal_price
        if price is not None and (
            not isinstance(price, VariableColoredRevealPrice) or not price.matches_mana(self.mana)
            or self.zones != ("battlefield",) or not self.sacrifice_source
            or self.loyalty_delta is not None or self.announced_x_symbols is not None
            or any((self.mana_ability, self.tap_source, self.untap_source, self.discard_source,
                self.exile_source, self.life_payment, self.energy_payment, self.random_discard_payment,
                self.mana_cost_options, self.waterbend, self.choices, self.uncompiled_costs,
                self.complex_symbols, self.source_counter_removal_cost))
        ):
            raise ValueError("Variable colored reveal requires its ordinary battlefield activation price")
        if self.fixed_mana_result is not None and not isinstance(self.fixed_mana_result,FixedManaResultSpec):
            raise ValueError('Fixed mana result must be typed')
        _validate_ability_identity_and_cost(self)
        _validate_ability_sequences_and_scalars(self)
        if (type(self.source_library_bottom) is not bool or type(self.source_hand_return) is not bool
                or self.source_library_bottom and self.source_hand_return):
            raise ValueError("A fixed source destination requires one Boolean marker")
        if self.source_library_bottom or self.source_hand_return:
            _validate_fixed_source_destination(self)
        if (type(self.mill_library_cost) is not int or self.mill_library_cost not in {0, 1}
                or self.mill_library_cost and (
                    self.zones != ("battlefield",) or not self.tap_source or self.mana_ability
                    or self.target_schema is not None or any(self.mana.values()) or self.loyalty_delta is not None
                    or self.source_counter_removal_cost is not None
                    or any((self.untap_source, self.discard_source, self.sacrifice_source, self.exile_source,
                            self.choices, self.uncompiled_costs, self.complex_symbols, self.life_payment,
                            self.energy_payment, self.mana_cost_options, self.random_discard_payment, self.waterbend))
                )):
            raise ValueError("A library Mill price requires one card and its ordinary battlefield tap activation")
        if type(self.exert_source) is not bool:
            raise ValueError("The exert price must be boolean")
        if type(self.discard_hand) is not bool:
            raise ValueError("The whole-hand discard price must be boolean")
        if self.discard_hand:
            from .rules.whole_hand_mana import check_discard_hand_activation
            check_discard_hand_activation(self)
        if self.exert_source:
            from .rules.exert import check_tap_exert_price
            check_tap_exert_price(self)
        if type(self.exile_library_top) is not bool:
            raise ValueError("The library-top exile price must be boolean")
        if self.exile_library_top:
            from .rules.controller_top_exile_activation import has_only_library_top_exile_price

            if not has_only_library_top_exile_price(self):
                raise ValueError("Library-top exile requires its standalone targetless battlefield price")
        _normalize_and_validate_ability_descriptors(self)
        _validate_ability_closed_vocabulary(self)
        if self.ability_local_mana_reduction is not None:
            validate_ability_local_mana_reduction(self.ability_local_mana_reduction)
            if (self.mana_ability or self.mana_cost_options
                    or self.complex_symbols or self.announced_x_symbols is not None
                    or self.generic_reduction_per_legendary_creature or not self.mana.get("GENERIC")
                    or not ability_local_reduction_origin_is_supported(self.zones, self.discard_source,
                                                                       self.ability_local_mana_reduction)):
                raise ValueError("Ability-local reductions require a represented ordinary fixed activation price")
        if self.saddle_threshold is not None:
            from .saddle import validate_saddle_ability
            validate_saddle_ability(self)
        validate_boast_ability(self)
        validate_forecast_ability(self)

    @property
    def chooses_activation_x(self) -> bool:
        from .rules.activation_counter_cost import announced_named_counter_cost

        return (self.loyalty_x or self.announced_x_symbols is not None or self.variable_colored_reveal_price is not None
                or self.announced_energy_reanimation or announced_subtype_sacrifice_choice(self) is not None
                or announced_named_counter_cost(self) is not None
                or announced_hand_discard_choice(self) is not None
                or any(choice.count_parameter is not None for choice in self.choices))

    def to_dict(self) -> dict[str, Any]:
        result = {
            "schema_version": 1,
            "ability_id": self.ability_id,
            "line_index": self.line_index,
            "oracle_line": self.oracle_line,
            "cost_text": self.cost_text,
            "effect_text": self.effect_text,
            "zones": list(self.zones),
            "mana": thaw_value(self.mana),
            "complex_symbols": list(self.complex_symbols),
            "tap_source": self.tap_source,
            "untap_source": self.untap_source,
            "discard_source": self.discard_source,
            "sacrifice_source": self.sacrifice_source,
            "exile_source": self.exile_source,
            "life_payment": self.life_payment,
            "energy_payment": self.energy_payment,
            "loyalty_delta": self.loyalty_delta,
            "choices": [choice.to_dict() for choice in self.choices],
            "uncompiled_costs": list(self.uncompiled_costs),
            "mana_ability": self.mana_ability,
            "sorcery_speed": self.sorcery_speed,
            "generic_reduction_per_legendary_creature": (
                self.generic_reduction_per_legendary_creature
            ),
            "builtin_semantic_key": self.builtin_semantic_key,
            "target_schema": (
                None
                if self.target_schema is None
                else thaw_value(self.target_schema)
            ),
            "crew_threshold": self.crew_threshold,
            "fixed_mana_outputs": [
                mode.to_dict() for mode in self.fixed_mana_outputs
            ],
            "color_set_mana_output": (
                None
                if self.color_set_mana_output is None
                else self.color_set_mana_output.to_dict()
            ),
            "activation_limit": (
                None
                if self.activation_limit is None
                else self.activation_limit.value
            ),
            "library_search_types": list(self.library_search_types),
            "activation_conditions": [
                condition.to_dict() for condition in self.activation_conditions
            ],
            "dynamic_mana_output": thaw_value(self.dynamic_mana_output) if isinstance(self.dynamic_mana_output, Mapping) else self.dynamic_mana_output,
            "mana_spend_restriction": self.mana_spend_restriction,
        }
        if self.mana_cost_options:
            result["mana_cost_options"] = [
                option.to_dict() for option in self.mana_cost_options
            ]
        if self.source_counter_removal_cost is not None:
            result["source_counter_removal_cost"] = (
                self.source_counter_removal_cost.to_dict()
            )
        if self.power_up is not None:result['power_up']=self.power_up.to_dict()
        if self.fixed_mana_result is not None:result['fixed_mana_result']=self.fixed_mana_result.to_dict()
        if self.waterbend is not None:result['waterbend']=self.waterbend.to_dict()
        if self.random_discard_payment:result['random_discard_payment']=self.random_discard_payment
        if self.source_library_bottom:
            result[SOURCE_LIBRARY_BOTTOM_FIELD] = True
        if self.source_hand_return:
            result[SOURCE_HAND_RETURN_FIELD] = True
        if self.exert_source:
            result["exert_source"] = True
        if self.discard_hand:
            result["discard_hand"] = True
        if self.exile_library_top:
            result[TOP_LIBRARY_EXILE_FIELD] = True
        if self.mill_library_cost:
            result['mill_library_cost'] = self.mill_library_cost
        if self.source_counter_placement_cost is not None:
            result[SOURCE_COUNTER_PLACEMENT_FIELD] = self.source_counter_placement_cost.to_dict()
        if self.linked_exile_mana_value:
            result['linked_exile_mana_value'] = True
        if self.announced_x_symbols is not None:result['announced_x_symbols']=self.announced_x_symbols
        if self.announced_x_minimum:result['announced_x_minimum']=self.announced_x_minimum
        if self.variable_colored_reveal_price is not None:
            result[VARIABLE_COLORED_REVEAL_PRICE_FIELD] = self.variable_colored_reveal_price.to_dict()
        if self.loyalty_x:
            result["loyalty_x"] = True
        if self.announced_energy_reanimation:
            result["announced_energy_reanimation"] = True
        if self.boast:result['boast']=True
        if self.reconfigure:result['reconfigure']=True
        if self.forecast:result['forecast']=True
        if self.granting_attachment_payment is not None:
            result[GRANTING_ATTACHMENT_PAYMENT_FIELD] = self.granting_attachment_payment.to_dict()
        if self.saddle_threshold is not None:
            result["saddle_threshold"] = self.saddle_threshold
        if self.ability_local_mana_reduction is not None:
            result[ABILITY_LOCAL_MANA_REDUCTION_FIELD] = self.ability_local_mana_reduction.to_dict()
        if self.activation_grantor is not None:
            result["activation_grantor"] = self.activation_grantor
        return result

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "ActivatedAbility":
        value = validate_activated_ability_descriptor(value)
        return cls(
            activation_grantor=value.get("activation_grantor"),
            linked_exile_mana_value=value.get("linked_exile_mana_value", False),
            ability_id=value["ability_id"],
            ability_local_mana_reduction=(
                ability_local_mana_reduction_from_dict(value[ABILITY_LOCAL_MANA_REDUCTION_FIELD])
                if ABILITY_LOCAL_MANA_REDUCTION_FIELD in value else None
            ),
            announced_x_symbols=value.get('announced_x_symbols'),
            announced_x_minimum=value.get('announced_x_minimum', 0),
            announced_energy_reanimation=value.get("announced_energy_reanimation", False),
            variable_colored_reveal_price=(
                VariableColoredRevealPrice.from_dict(value[VARIABLE_COLORED_REVEAL_PRICE_FIELD])
                if VARIABLE_COLORED_REVEAL_PRICE_FIELD in value else None
            ),
            boast=value.get('boast',False),
            reconfigure=value.get('reconfigure', False),
            forecast=value.get('forecast', False),
            granting_attachment_payment=(GrantingAttachmentPayment.from_dict(value[GRANTING_ATTACHMENT_PAYMENT_FIELD])
                                         if GRANTING_ATTACHMENT_PAYMENT_FIELD in value else None),
            fixed_mana_result=FixedManaResultSpec.from_dict(value['fixed_mana_result']) if 'fixed_mana_result' in value else None,
            power_up=PowerUpSpec.from_dict(value['power_up']) if 'power_up' in value else None,
            line_index=value["line_index"],
            oracle_line=value["oracle_line"],
            cost_text=value["cost_text"],
            effect_text=value["effect_text"],
            zones=tuple(value["zones"]),
            mana=FrozenMap(value["mana"]),
            complex_symbols=tuple(value["complex_symbols"]),
            mana_cost_options=tuple(
                ActivationManaCostOption.from_dict(option)
                for option in value.get("mana_cost_options", ())
            ),
            tap_source=value["tap_source"],
            untap_source=value["untap_source"],
            discard_source=value["discard_source"],
            sacrifice_source=value["sacrifice_source"],
            exile_source=value["exile_source"],
            life_payment=value["life_payment"],
            energy_payment=value["energy_payment"],
            random_discard_payment=value.get('random_discard_payment',0),
            waterbend=FixedWaterbendCost.from_dict(value['waterbend']) if 'waterbend' in value else None,
            mill_library_cost=value.get('mill_library_cost', 0),
            exile_library_top=value.get(TOP_LIBRARY_EXILE_FIELD, False),
            exert_source=value.get("exert_source", False),
            discard_hand=value.get("discard_hand", False),
            source_library_bottom=value.get(SOURCE_LIBRARY_BOTTOM_FIELD, False),
            source_hand_return=value.get(SOURCE_HAND_RETURN_FIELD, False),
            source_counter_placement_cost=(
                decode_source_counter_placement_cost(value[SOURCE_COUNTER_PLACEMENT_FIELD])
                if SOURCE_COUNTER_PLACEMENT_FIELD in value else None
            ),
            loyalty_delta=value["loyalty_delta"],
            loyalty_x=value.get("loyalty_x", False),
            source_counter_removal_cost=(
                None
                if value.get("source_counter_removal_cost") is None
                else SourceCounterRemovalCost.from_dict(
                    value["source_counter_removal_cost"]
                )
            ),
            choices=tuple(
                CostChoice.from_dict(choice) for choice in value["choices"]
            ),
            uncompiled_costs=tuple(value["uncompiled_costs"]),
            mana_ability=value["mana_ability"],
            sorcery_speed=value["sorcery_speed"],
            generic_reduction_per_legendary_creature=value[
                "generic_reduction_per_legendary_creature"
            ],
            builtin_semantic_key=value["builtin_semantic_key"],
            target_schema=(
                None
                if value["target_schema"] is None
                else FrozenMap(value["target_schema"])
            ),
            crew_threshold=value["crew_threshold"],
            saddle_threshold=value.get("saddle_threshold"),
            fixed_mana_outputs=tuple(
                FixedManaMode.from_dict(mode)
                for mode in value["fixed_mana_outputs"]
            ),
            color_set_mana_output=(
                None
                if value["color_set_mana_output"] is None
                else ColorSetActivatedManaAbilitySpec.from_dict(
                    value["color_set_mana_output"]
                )
            ),
            activation_limit=value["activation_limit"],
            library_search_types=tuple(value["library_search_types"]),
            activation_conditions=tuple(
                ActivationCondition.from_dict(condition)
                for condition in value["activation_conditions"]
            ),
            dynamic_mana_output=value["dynamic_mana_output"],
            mana_spend_restriction=value["mana_spend_restriction"],
        )

    @property
    def compiled_cost(self) -> bool:
        random_closed=not self.random_discard_payment or (self.zones==('battlefield',) and not self.mana_ability
            and not (self.choices or self.discard_source or self.sacrifice_source or self.exile_source))
        waterbend_closed=self.waterbend is None or (self.zones==('battlefield',) and not self.mana_ability
            and not (self.choices or self.discard_source or self.sacrifice_source or self.exile_source or self.untap_source or self.mana_cost_options))
        blight_closed = True
        if self.choices:
            from .rules.selected_counter_costs import blight_activation_choice, blight_activation_cost_is_closed

            blight_closed = blight_activation_choice(self) is None or (
                len(self.choices) == 1 and blight_activation_cost_is_closed(self)
            )
        return not self.complex_symbols and not self.uncompiled_costs and random_closed and waterbend_closed and blight_closed

    def compact(self, *, source_ref: str, zone: str) -> dict[str, Any]:
        result: dict[str, Any] = {
            "s": source_ref,
            "z": zone,
            "a": self.ability_id,
            "i": self.line_index,
        }
        mana = {key: value for key, value in self.mana.items() if value}
        if self.announced_x_symbols is not None:result['announced_x_symbols']=self.announced_x_symbols
        if self.announced_x_minimum:result['announced_x_minimum']=self.announced_x_minimum
        if mana:
            result["m"] = mana
        if self.mana_cost_options:
            result["mana_options"] = [
                option.compact() for option in self.mana_cost_options
            ]
        if self.tap_source:
            result["tap"] = 1
        if self.discard_source:
            result["discard_self"] = 1
        if self.sacrifice_source:
            result["sac_self"] = 1
        if self.exile_source:
            result["exile_self"] = 1
        if self.life_payment:
            result["life"] = self.life_payment
        if self.energy_payment:
            result["energy"] = self.energy_payment
        if self.announced_energy_reanimation:
            result["announced_energy_reanimation"] = True
        if self.waterbend is not None:result['waterbend']=self.waterbend.to_dict()
        if self.random_discard_payment:
            result['random_discard']=self.random_discard_payment
        if self.source_library_bottom:
            result[SOURCE_LIBRARY_BOTTOM_OFFER] = 1
        if self.source_hand_return:
            result[SOURCE_HAND_RETURN_OFFER] = 1
        if self.exert_source:
            result["exert_source"] = True
        if self.discard_hand:
            result["discard_hand"] = 1
        if self.exile_library_top:
            result[TOP_LIBRARY_EXILE_FIELD] = True
        if self.mill_library_cost:
            result['mill_library'] = self.mill_library_cost
        if self.source_counter_placement_cost is not None:
            result[SOURCE_COUNTER_PLACEMENT_OFFER_FIELD] = self.source_counter_placement_cost.to_dict()
        if self.loyalty_x:
            result["loyalty_x"] = True
        elif self.loyalty_delta is not None:
            result["loyalty"] = self.loyalty_delta
        if self.source_counter_removal_cost is not None:
            result["remove_source_counter"] = (
                self.source_counter_removal_cost.to_dict()
            )
        if self.choices:
            result["choose_cost"] = [choice.compact() for choice in self.choices]
        if not self.compiled_cost:
            result["needs_rules"] = 1
        if self.mana_ability:
            result["mana_ability"] = 1
        if self.sorcery_speed:
            result["sorcery"] = 1
        if self.generic_reduction_per_legendary_creature:
            result["legend_discount"] = self.generic_reduction_per_legendary_creature
        if self.target_schema is not None:
            result["target_schema"] = thaw_value(self.target_schema)
        if self.crew_threshold is not None:
            result["crew"] = self.crew_threshold
        if self.saddle_threshold is not None:
            result["saddle"] = self.saddle_threshold
        if self.activation_limit is not None:
            result["activation_limit"] = self.activation_limit.value
        if self.library_search_types:
            result["search_types"] = list(self.library_search_types)
        return result


_COMPILED_ACTIVATION_MODELS = getattr(native_rules.native, "CompiledActivationModels", None)


def compiled_activation_models(value):
    """Expose typed rows only to the internal characteristic evaluator."""
    if type(value) is _COMPILED_ACTIVATION_MODELS:
        return value.models
    return None


def activation_wire(value):
    models = compiled_activation_models(value)
    return [ability.to_dict() for ability in models] if models is not None else value


def snapshot_activation_models(abilities, *, retain=False):
    """Materialize ordered wire values, or keep exact typed rows for an internal read."""
    if retain and _COMPILED_ACTIVATION_MODELS is not None:
        abilities = tuple(abilities)
        if abilities and all(type(ability) is ActivatedAbility for ability in abilities):
            return _COMPILED_ACTIVATION_MODELS(abilities)
    return [ability.to_dict() for ability in abilities]


def read_compiled_activated_ability(value: Mapping[str, Any]) -> ActivatedAbility:
    """Reuse immutable ordinary descriptors during one verified read scope."""
    decode = ActivatedAbility.from_dict
    native = native_rules.native
    if (
        native is None or type(value) is not dict
        or len(value) != len(ACTIVATED_ABILITY_DESCRIPTOR_FIELDS)
        or value.get("choices") != [] or value.get("activation_conditions") != []
        or any(value.get(field) is not None for field in (
            "target_schema", "activation_limit", "dynamic_mana_output", "color_set_mana_output",
        ))
    ):
        return decode(value)
    return read_compiled_descriptor(value, decode)


def _validate_fixed_source_destination(ability: ActivatedAbility) -> None:
    price = (source_hand_return_mana_price(ability.cost_text, tap_source=ability.tap_source)
             if ability.source_hand_return else source_library_bottom_mana_price(ability.cost_text))
    if (
        ability.zones != ("battlefield",) or price != dict(ability.mana)
        or ability.source_library_bottom and (ability.tap_source is not True or not any(ability.mana.values()))
        or ability.mana_ability or ability.loyalty_delta is not None or ability.announced_x_symbols is not None
        or any((ability.discard_source, ability.sacrifice_source, ability.exile_source, ability.untap_source,
                ability.complex_symbols, ability.choices, ability.uncompiled_costs, ability.mana_cost_options,
                ability.life_payment, ability.energy_payment, ability.random_discard_payment, ability.waterbend,
                ability.mill_library_cost, ability.source_counter_placement_cost, ability.source_counter_removal_cost,
                ability.granting_attachment_payment, ability.ability_local_mana_reduction,
                ability.generic_reduction_per_legendary_creature))
        or ability.source_hand_return and (ability.announced_energy_reanimation or ability.exile_library_top)
    ):
        raise ValueError("A fixed source destination requires its exact battlefield activation cost")


def _validate_ability_identity_and_cost(ability: ActivatedAbility) -> None:
    for field_name in ("ability_id", "oracle_line", "cost_text", "effect_text"):
        value = getattr(ability, field_name)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(
                f"activated ability {field_name} must be nonempty"
            )
    if type(ability.line_index) is not int or ability.line_index < 0:
        raise ValueError("activated ability line_index must be nonnegative")
    if (
        not isinstance(ability.zones, tuple)
        or not ability.zones
        or any(
            not isinstance(zone, str) or not zone.strip()
            for zone in ability.zones
        )
        or len(ability.zones) != len(set(ability.zones))
    ):
        raise ValueError(
            "activated ability zones must be unique nonempty strings"
        )
    mana_keys = ("GENERIC", "W", "U", "B", "R", "G", "C")
    if not isinstance(ability.mana, Mapping) or not set(ability.mana).issubset(
        mana_keys
    ):
        raise ValueError("activated ability mana contains unsupported keys")
    if any(
        type(amount) is not int or amount < 0
        for amount in ability.mana.values()
    ):
        raise ValueError(
            "activated ability mana amounts must be nonnegative integers"
        )
    object.__setattr__(
        ability,
        "mana",
        FrozenMap({key: int(ability.mana.get(key, 0)) for key in mana_keys}),
    )


def _validate_ability_sequences_and_scalars(ability: ActivatedAbility) -> None:
    for field_name in (
        "complex_symbols",
        "uncompiled_costs",
        "library_search_types",
    ):
        values = getattr(ability, field_name)
        if not isinstance(values, tuple) or any(
            not isinstance(value, str) or not value.strip()
            for value in values
        ):
            raise ValueError(
                f"activated ability {field_name} must contain strings"
            )
    if not isinstance(ability.choices, tuple) or any(
        not isinstance(choice, CostChoice) for choice in ability.choices
    ):
        raise ValueError("activated ability choices must be typed")
    if ability.waterbend is not None and not isinstance(ability.waterbend,FixedWaterbendCost):raise ValueError('Activation Waterbend cost must be typed')
    if not isinstance(ability.mana_cost_options, tuple) or any(
        not isinstance(option, ActivationManaCostOption)
        for option in ability.mana_cost_options
    ):
        raise ValueError(
            "activated ability mana_cost_options must contain typed options"
        )
    option_ids = [option.option_id for option in ability.mana_cost_options]
    if len(option_ids) != len(set(option_ids)):
        raise ValueError("activation mana-cost option ids must be unique")
    if ability.mana_cost_options and (
        ability.complex_symbols or (ability.mana_ability and not supports_hybrid_filter_price(
            ability, ability.mana_cost_options, ability.fixed_mana_outputs
        ))
    ):
        raise ValueError(
            "typed mana costs require normalized symbols and a closed price"
        )
    if not isinstance(ability.activation_conditions, tuple) or any(
        not isinstance(condition, ActivationCondition)
        for condition in ability.activation_conditions
    ):
        raise ValueError("activation_conditions must contain typed predicates")
    for field_name in (
        "tap_source",
        "untap_source",
        "discard_source",
        "sacrifice_source",
        "exile_source",
        "mana_ability",
        "sorcery_speed",
    ):
        if type(getattr(ability, field_name)) is not bool:
            raise ValueError(f"activated ability {field_name} must be boolean")
    for field_name in (
        "life_payment",
        "energy_payment",
        "random_discard_payment",
        "generic_reduction_per_legendary_creature",
    ):
        value = getattr(ability, field_name)
        if type(value) is not int or value < 0:
            raise ValueError(
                f"activated ability {field_name} must be nonnegative"
            )
    if ability.random_discard_payment>4:
        raise ValueError('Fixed random-discard activation costs support at most four cards')


def _normalize_and_validate_ability_descriptors(
    ability: ActivatedAbility,
) -> None:
    for field_name in ("loyalty_delta", "crew_threshold"):
        value = getattr(ability, field_name)
        if value is not None and type(value) is not int:
            raise ValueError(
                f"activated ability {field_name} must be an integer or null"
            )
    if ability.crew_threshold is not None and ability.crew_threshold < 0:
        raise ValueError("activated ability crew_threshold cannot be negative")
    if ability.target_schema is not None and not isinstance(
        ability.target_schema, FrozenMap
    ):
        object.__setattr__(
            ability, "target_schema", FrozenMap(ability.target_schema)
        )
    if not isinstance(ability.fixed_mana_outputs, tuple) or any(
        not isinstance(mode, FixedManaMode)
        for mode in ability.fixed_mana_outputs
    ):
        raise ValueError("fixed_mana_outputs must contain typed modes")
    if ability.color_set_mana_output is not None and not isinstance(
        ability.color_set_mana_output, ColorSetActivatedManaAbilitySpec
    ):
        raise ValueError(
            "color_set_mana_output must be a typed color-set descriptor"
        )
    if ability.activation_limit is not None and not isinstance(
        ability.activation_limit, ActivationLimit
    ):
        try:
            object.__setattr__(
                ability,
                "activation_limit",
                ActivationLimit(ability.activation_limit),
            )
        except (TypeError, ValueError) as exc:
            raise ValueError("activation_limit is unsupported") from exc
    if ability.power_up is not None and (not isinstance(ability.power_up,PowerUpSpec) or ability.activation_limit!=ActivationLimit.POWER_UP_ONCE or ability.zones!=('battlefield',) or not ability.mana_cost_options or ability.mana_ability):
        raise ValueError('Power-up requires typed battlefield pricing and once-only usage')
    if ability.activation_limit is ActivationLimit.POWER_UP_ONCE and ability.power_up is None:raise ValueError('Power-up usage requires its typed price descriptor')
    if ability.source_counter_removal_cost is not None and not isinstance(
        ability.source_counter_removal_cost, SourceCounterRemovalCost
    ):
        raise ValueError(
            "source_counter_removal_cost must be a typed cost or null"
        )
    if ability.source_counter_removal_cost is not None and ability.source_counter_removal_cost.schema_version == 2:
        if (ability.zones != ('battlefield',) or ability.mana_ability or ability.choices
                or ability.discard_source or ability.sacrifice_source or ability.exile_source):
            raise ValueError('Any-kind source counter costs require one ordinary battlefield activation')


def _validate_ability_closed_vocabulary(ability: ActivatedAbility) -> None:
    cost = ability.source_counter_placement_cost
    if cost is not None and (
        cost != SOURCE_COUNTER_PLACEMENT_COST
        or ability.zones != ("battlefield",)
        or ability.target_schema is not None
        or ability.loyalty_delta is not None
        or any(ability.mana.values())
        or any((ability.mana_ability, ability.complex_symbols, ability.mana_cost_options,
                ability.tap_source, ability.untap_source, ability.discard_source,
                ability.sacrifice_source, ability.exile_source, ability.life_payment,
                ability.energy_payment, ability.random_discard_payment, ability.waterbend,
                ability.source_counter_removal_cost, ability.choices, ability.uncompiled_costs,
                ability.announced_x_symbols, ability.announced_x_minimum, ability.mill_library_cost, ability.granting_attachment_payment,
                ability.source_library_bottom, ability.source_hand_return, ability.exile_library_top,
                ability.crew_threshold is not None, ability.saddle_threshold is not None,
                ability.activation_conditions, ability.activation_limit is not None,
                ability.sorcery_speed, ability.power_up, ability.boast, ability.forecast, ability.reconfigure))
    ):
        raise ValueError("The source counter placement requires the closed ordinary nonmana activation")
    if ability.builtin_semantic_key is not None and (
        not isinstance(ability.builtin_semantic_key, str)
        or not ability.builtin_semantic_key.strip()
    ):
        raise ValueError(
            "activated ability builtin_semantic_key must be null or nonempty"
        )
    if (
        len(ability.library_search_types)
        != len(set(ability.library_search_types))
        or any(
            value not in _SUPPORTED_LIBRARY_LAND_SEARCH_TYPES
            for value in ability.library_search_types
        )
    ):
        raise ValueError("library_search_types are unsupported")
    _validate_dynamic_mana_output(ability)
    if ability.mana_spend_restriction is not None and (
        not valid_mana_ability_spend_restriction(ability.mana_spend_restriction)
    ):
        raise ValueError("mana_spend_restriction is unsupported")


def _number(value: str) -> int:
    return _NUMBER_WORDS.get(value.casefold(), int(value) if value.isdigit() else 1)


def _strip_keyword_prefix(cost_text: str) -> tuple[str, str | None]:
    """Return the actual cost text and an optional named ability prefix."""
    if "—" in cost_text:
        prefix, remainder = cost_text.split("—", 1)
        if prefix.strip() and remainder.strip():
            return remainder.strip(), prefix.strip()
    if "-" in cost_text:
        # Oracle uses an em dash, but tolerate normalized text while avoiding
        # subtraction/negative loyalty symbols.
        prefix, remainder = cost_text.split("-", 1)
        if prefix.strip().isalpha() and remainder.strip():
            return remainder.strip(), prefix.strip()
    return cost_text.strip(), None


def _ability_zones(
    *,
    line: str,
    cost_text: str,
    keyword_prefix: str | None,
    keywords: Iterable[str],
    discard_source: bool,
) -> tuple[str, ...]:
    lower_line = line.casefold()
    lower_cost = cost_text.casefold()
    keyword_set = {keyword.casefold() for keyword in keywords}
    prefix = (keyword_prefix or "").casefold()

    if prefix == "channel" or ("channel" in keyword_set and lower_line.startswith("channel")):
        return ("hand",)
    if discard_source or prefix in {"cycling", "forecast"}:
        return ("hand",)
    from .fixed_mana_abilities import HAND_EXILE_MANA_COSTS

    if lower_cost in HAND_EXILE_MANA_COSTS:
        return ("hand",)
    if "exile this card from your graveyard" in lower_cost:
        return ("graveyard",)
    if re.search(
        r"activate (?:this ability )?only (?:from|if this card is in) "
        r"(?:your|a) graveyard",
        lower_line,
    ):
        return ("graveyard",)
    if any(keyword in keyword_set for keyword in {"unearth", "encore", "scavenge", "embalm", "eternalize"}):
        if any(lower_line.startswith(keyword) for keyword in {"unearth", "encore", "scavenge", "embalm", "eternalize"}):
            return ("graveyard",)
    if "from exile" in lower_line and "activate" in lower_line:
        return ("exile",)
    return ("battlefield",)


def _split_cost_clauses(cost_text: str) -> list[str]:
    # Explicit activated costs conventionally use comma-separated clauses.
    # Oracle card names in self-discard costs are represented as "this card",
    # so a conservative split is preferable to accepting an opaque full cost.
    return [clause.strip() for clause in cost_text.split(",") if clause.strip()]


def _builtin_effect_descriptor(
    effect_text: str,
) -> tuple[str | None, FrozenMap | None]:
    normalized = " ".join(effect_text.casefold().strip(" .").split())
    normalized = re.sub(
        r"\.?\s*activate only as a sorcery$", "", normalized
    ).strip(" .")
    if normalized == "target creature you control explores":
        return (
            "builtin:explore-target",
            FrozenMap(
                {
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "controller": "you",
                    "creature": True,
                    "count": 1,
                }
            ),
        )
    gain = re.fullmatch(r"you gain (?P<amount>\d+) life", normalized)
    if gain is not None:
        return f"builtin:gain-life:{int(gain.group('amount'))}", None
    return None, None


def _library_search_types(effect_text: str) -> tuple[str, ...]:
    """Compile the closed ordinary fetch-land search descriptor once."""

    match = _LIBRARY_LAND_SEARCH.search(effect_text)
    if match is None:
        return ()
    values = tuple(
        part.strip()
        for part in re.split(r"\s+or\s+", match.group("types").casefold())
    )
    if not values or any(
        value not in _SUPPORTED_LIBRARY_LAND_SEARCH_TYPES
        for value in values
    ):
        return ()
    return values


def _equip_effect_descriptor() -> tuple[str, FrozenMap]:
    """Return the closed CR 702.6 target/effect contract for Equip.

    The keyword normalizer has already proved that this is a printed Equip
    ability with an ordinary mana cost. Keeping the target contract on the
    parsed ability lets proposal validation, projection, and replay use the
    same generic activation path as other activated abilities.
    """

    return (
        "builtin:equip",
        FrozenMap(
            {
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "controller": "you",
                "creature": True,
                "count": 1,
            }
        ),
    )


def _fixed_equip_keyword_ability(
    raw_line: str,
    line_index: int,
    card_name: str,
) -> ActivatedAbility | None:
    spec = fixed_equip_ability_spec(_strip_inline_reminder_and_granted_text(raw_line))
    if spec is None:
        return None
    cost = _parse_cost(spec.cost_text, card_name)
    target = "planeswalker" if spec.planeswalker else "creature"
    return ActivatedAbility(
        ability_id=f"ab{line_index + 1}",
        line_index=line_index,
        oracle_line=raw_line.strip(),
        cost_text=spec.cost_text,
        effect_text=(
            f"Attach this Equipment to target {target} you control. "
            "Activate only as a sorcery."
        ) + (' ' + spec.local_cost_text if spec.local_cost_text else ''),
        zones=("battlefield",),
        mana=cost.mana,
        complex_symbols=cost.complex_symbols,
        tap_source=cost.tap_source,
        untap_source=cost.untap_source,
        discard_source=cost.discard_source,
        sacrifice_source=cost.sacrifice_source,
        exile_source=cost.exile_source,
        life_payment=cost.life_payment,
        energy_payment=cost.energy_payment,
        random_discard_payment=cost.random_discard_payment,
        waterbend=cost.waterbend,
        loyalty_delta=cost.loyalty_delta,
        choices=cost.choices,
        uncompiled_costs=cost.uncompiled,
        sorcery_speed=True,
        builtin_semantic_key=spec.semantic_key,
        target_schema=FrozenMap(spec.target_schema),
        source_counter_removal_cost=cost.source_counter_removal_cost,
        activation_limit=(
            ActivationLimit.ONCE_PER_TURN if spec.once_per_turn else None
        ),
    )


def _craft_keyword_abilities(
    line: str,
    line_index: int,
) -> tuple[ActivatedAbility, ...]:
    match = re.fullmatch(
        r"Craft with (?P<kind>[A-Za-z]+) (?P<mana>(?:\{[^{}]+\})+) "
        r"\((?P<reminder>.+)\)",
        line,
        re.IGNORECASE,
    )
    if match is None or ":" not in match.group("reminder"):
        return ()
    kind = match.group("kind").casefold()
    cost_text, effect_text = match.group("reminder").split(":", 1)
    choice_match = re.search(
        rf"Exile an? {re.escape(kind)} you control or an? {re.escape(kind)} "
        r"card from your graveyard",
        cost_text,
        re.IGNORECASE,
    )
    if (
        choice_match is None
        or "exile this artifact" not in cost_text.casefold()
    ):
        return ()
    requirements, complex_symbols = mana_cost_to_vector(match.group("mana"))
    if complex_symbols:
        return ()
    effect = effect_text.strip()
    return tuple(
        ActivatedAbility(
            ability_id=f"craft_{zone}",
            line_index=line_index * 2 + offset,
            oracle_line=line,
            cost_text=cost_text.strip(),
            effect_text=effect,
            zones=("battlefield",),
            mana=requirements,
            exile_source=True,
            choices=(
                CostChoice(
                    kind="exile",
                    count=1,
                    zone=zone,
                    card_type=kind,
                ),
            ),
            sorcery_speed=bool(_ACTIVATE_ONLY_SORCERY.search(effect)),
        )
        for offset, zone in enumerate(("battlefield", "graveyard"))
    )


@dataclass(frozen=True, slots=True)
class _ParsedCost:
    mana: Mapping[str, int]
    complex_symbols: tuple[str, ...]
    tap_source: bool
    untap_source: bool
    discard_source: bool
    sacrifice_source: bool
    exile_source: bool
    life_payment: int
    energy_payment: int
    loyalty_delta: int | None
    source_counter_removal_cost: SourceCounterRemovalCost | None
    choices: tuple[CostChoice, ...]
    uncompiled: tuple[str, ...]
    random_discard_payment: int = 0
    waterbend: FixedWaterbendCost | None = None
    loyalty_x: bool = False


def _fixed_activation_energy_payment(clause: str) -> int | None:
    match=_PAY_ENERGY.fullmatch(clause.strip())
    if match is None:return None
    return _number(match['count']) if match['count'] is not None else len(parse_mana_symbols(match['symbols']))


def _fixed_random_discard_payment(clause: str) -> int | None:
    match=re.fullmatch(r'discard (?P<count>a|an|one|two|three|four|[1-4]) (?P<noun>cards?) at random',clause.strip(),re.I)
    if match is None:return None
    count=_number(match['count'])
    return count if match['noun'].casefold()==('card' if count==1 else 'cards') else None


def _activation_cost_clauses(actual_cost: str, card_name: str) -> list[str]:
    """Recognize one complete joined cost using the existing source-cost owner."""
    joined = re.fullmatch(r'(?P<removal>Remove .+?) and sacrifice it', actual_cost.strip(), re.I)
    if joined is not None and _source_counter_removal_cost(joined['removal'], card_name=card_name) is not None:
        return [joined['removal'], 'Sacrifice this permanent']
    return _split_cost_clauses(actual_cost)


def _parse_cost(actual_cost: str, card_name: str) -> _ParsedCost:
    requirements, raw_complex = mana_cost_to_vector(actual_cost)
    complex_symbols = [value for value in raw_complex if value not in {"T", "Q"}]
    flags = {"discard": False, "sacrifice": False, "exile": False}
    life_payment = 0
    energy_payment = 0
    random_discard_payment = 0
    from .rules.linked_loyalty_exile_model import is_loyalty_x_cost

    waterbend = None
    loyalty_x = is_loyalty_x_cost(actual_cost)
    loyalty_delta = 0 if loyalty_x else None
    source_counter_removal_cost: SourceCounterRemovalCost | None = None
    loyalty_clauses = 0
    choices: list[CostChoice] = []
    uncompiled: list[str] = []
    source_reference = SourceReferenceSpec(card_name)
    source_costs = {
        "discard": {"discard this card"},
        "sacrifice": {
            "sacrifice this permanent", "sacrifice this artifact",
            "sacrifice this battle", "sacrifice this creature",
            "sacrifice this enchantment", "sacrifice this equipment",
            "sacrifice this aura", "sacrifice this land",
            "sacrifice this planeswalker", "sacrifice this token",
            "sacrifice this card",
        },
        "exile": {
            "exile this card from your graveyard", "exile this card",
            "exile this permanent", "exile this artifact",
            "exile this battle", "exile this creature",
            "exile this enchantment", "exile this land",
            "exile this planeswalker", "exile this token",
        },
    }
    for clause in _activation_cost_clauses(actual_cost, card_name):
        bend=re.fullmatch(r'Waterbend \{(?P<amount>\d+)\}',clause.strip(),re.I)
        if bend is not None:
            if waterbend is not None:uncompiled.append(clause.strip())
            else:waterbend=FixedWaterbendCost(int(bend['amount']))
            continue
        symbols = parse_mana_symbols(clause)
        if 'E' in symbols:
            payment=_fixed_activation_energy_payment(clause)
            if payment is None:uncompiled.append(clause.strip())
            else:
                energy_payment+=payment
                complex_symbols=[value for value in complex_symbols if value!='E']
            continue
        random_count=_fixed_random_discard_payment(clause)
        if random_count is not None:
            if random_discard_payment:uncompiled.append(clause.strip())
            else:random_discard_payment=random_count
            continue
        residue = re.sub(r"\{[^{}]+\}", "", clause).strip()
        if not residue:
            continue
        if loyalty_x:
            continue
        lower = residue.casefold().strip(" .")
        loyalty_match = re.fullmatch(r"(?:(?P<sign>[+\-\u2212])(?P<amount>\d+)|0)", residue)
        if loyalty_match:
            amount = int(loyalty_match.group("amount") or 0)
            loyalty_clauses += 1
            loyalty_delta = amount if loyalty_match.group("sign") == "+" else -amount
            if loyalty_clauses > 1:
                loyalty_delta = None
                if loyalty_clauses == 2:
                    uncompiled.append(
                        "multiple loyalty-symbol costs require combined-cost semantics"
                    )
            continue
        if lower.startswith("channel"):
            continue
        matched_source = next(
            (kind for kind, values in source_costs.items() if lower in values), None
        )
        if matched_source is None:
            named_source = re.fullmatch(
                r"(?P<kind>discard|sacrifice|exile) (?P<name>.+)",
                residue,
                re.IGNORECASE,
            )
            if named_source is not None and source_reference.matches(
                named_source.group("name").strip(" .")
            ):
                matched_source = named_source.group("kind").casefold()
        if matched_source is not None:
            flags[matched_source] = True
            continue
        life_match = _PAY_LIFE.match(lower)
        if life_match:
            life_payment += int(life_match.group(1))
            continue
        counter_cost = _source_counter_removal_cost(
            residue,
            card_name=card_name,
        )
        if counter_cost is not None:
            if source_counter_removal_cost is None:
                source_counter_removal_cost = counter_cost
            else:
                uncompiled.append(residue)
            continue
        choice = _cost_choice(lower)
        if choice is not None:
            choices.append(choice)
            continue
        uncompiled.append(residue)
    return _ParsedCost(
        mana=requirements,
        complex_symbols=tuple(complex_symbols),
        tap_source="{T}" in actual_cost.upper(),
        untap_source="{Q}" in actual_cost.upper(),
        discard_source=flags["discard"],
        sacrifice_source=flags["sacrifice"],
        exile_source=flags["exile"],
        life_payment=life_payment,
        energy_payment=energy_payment,
        random_discard_payment=random_discard_payment,
        waterbend=waterbend,
        loyalty_delta=loyalty_delta,
        loyalty_x=loyalty_x,
        source_counter_removal_cost=source_counter_removal_cost,
        choices=tuple(choices),
        uncompiled=tuple(uncompiled),
    )


def _source_counter_removal_cost(
    clause: str,
    *,
    card_name: str,
) -> SourceCounterRemovalCost | None:
    match = _REMOVE_SOURCE_COUNTER.fullmatch(clause.strip().strip(" ."))
    if match is None:
        return None
    source = match.group("source").strip(" .")
    if (
        source_self_permanent_type(source) is None
        and not SourceReferenceSpec(card_name).matches(source)
    ):
        return None
    raw_count = match.group("count").casefold()
    amount = int(raw_count) if raw_count.isdigit() else _NUMBER_WORDS[raw_count]
    return SourceCounterRemovalCost(
        counter_name=match.group("counter"),
        amount=amount,
    )


def _cost_choice(lower: str) -> CostChoice | None:
    from _quorune_rules_native import native_legendary_graveyard_exile_cost
    if native_legendary_graveyard_exile_cost(lower):
        from .rules.legendary_graveyard_turn_play import cost_choice
        return cost_choice()
    sacrifice = _SACRIFICE_CHOICE.match(lower)
    if sacrifice:
        return CostChoice(
            kind="sacrifice",
            count=_number(sacrifice.group("count") or "one"),
            zone="battlefield",
            card_type=sacrifice.group("kind").casefold(),
            another=bool(sacrifice.group("another")),
        )
    discard = _DISCARD_CHOICE.match(lower)
    if discard:
        return CostChoice(
            kind="discard",
            count=_number(discard.group("count")),
            zone="hand",
            card_type=discard.group("kind") or None,
        )
    returned = _RETURN_CHOICE.match(lower)
    if returned:
        return CostChoice(
            kind="return",
            zone="battlefield",
            card_type=returned.group("kind").casefold(),
        )
    return None


def _normalized_ability_line(raw_line: str) -> tuple[str,str | None]:
    from .ability_line_normalization import normalized_ability_line
    return normalized_ability_line(raw_line)


def _activation_conditions(effect_text: str, *, source_name=None) -> tuple[ActivationCondition, ...]:
    lower = " ".join(effect_text.casefold().split())
    marker = "activate only "
    if marker in lower:
        restriction = lower.rsplit(marker, 1)[1]
        represented = activation_restriction_spec(restriction,source_name=source_name)
        if represented is not None:
            return represented.conditions
        if ' and only ' in restriction:return (ActivationCondition(ActivationConditionKind.UNSUPPORTED),)
    result: list[ActivationCondition] = []
    if "activate only during your turn" in lower:
        result.append(ActivationCondition(ActivationConditionKind.CONTROLLERS_TURN))
    if "activate only if it's not your turn" in lower:
        result.append(
            ActivationCondition(ActivationConditionKind.NOT_CONTROLLERS_TURN)
        )
    if "activate only if you created a token this turn" in lower:
        result.append(
            ActivationCondition(ActivationConditionKind.TOKEN_CREATED_THIS_TURN)
        )
    if (
        "activate only if there are four or more card types among "
        "cards in your graveyard"
    ) in lower:
        result.append(
            ActivationCondition(
                ActivationConditionKind.GRAVEYARD_DISTINCT_TYPES,
                minimum=4,
            )
        )
    controlled = re.search(
        r"activate only if you control "
        r"(?:(?P<count>\d+|one|two|three|four|five|six|seven|eight|nine|ten) "
        r"or more |an? )?(?P<kind>artifacts?|creatures?|lands?)(?:\.|$)",
        lower,
    )
    if controlled is not None:
        raw_count = controlled.group("count") or "one"
        result.append(
            ActivationCondition(
                ActivationConditionKind.CONTROLS_TYPE,
                minimum=(
                    int(raw_count)
                    if raw_count.isdigit()
                    else _NUMBER_WORDS[raw_count]
                ),
                card_type=controlled.group("kind").removesuffix("s"),
            )
        )
    recognized_if = any(
        condition.kind
        in {
            ActivationConditionKind.NOT_CONTROLLERS_TURN,
            ActivationConditionKind.TOKEN_CREATED_THIS_TURN,
            ActivationConditionKind.CONTROLS_TYPE,
            ActivationConditionKind.GRAVEYARD_DISTINCT_TYPES,
        }
        for condition in result
    )
    if "activate only if" in lower and not recognized_if:
        result.append(ActivationCondition(ActivationConditionKind.UNSUPPORTED))
    return tuple(result)


def _dynamic_mana_output(effect_text: str) -> str | None:
    lower = " ".join(effect_text.casefold().split())
    if (
        "add one mana of any color that a land an opponent controls "
        "could produce"
    ) in lower:
        return "opponent_land_colors"
    return None


def _may_move_card_to_or_from_library(
    cost_text: str,
    effect_text: str,
) -> bool:
    """Conservatively reject CR 605.1a library-movement candidates.

    The generic activated-ability parser does not prove arbitrary movement
    prose.  A direct library reference or a keyword/action that can remove a
    card from a library therefore makes the ability nonmana until a narrower
    typed compiler proves otherwise.
    """

    normalized = " ".join(f"{cost_text} {effect_text}".casefold().split())
    return "library" in normalized or bool(
        _LIBRARY_MOVEMENT_SIGNAL.search(normalized)
    )


def _parse_activated_line(
    raw_line: str,
    line_index: int,
    card_name: str,
    keywords: Sequence[str],
) -> tuple[ActivatedAbility, ...]:
    from .crew import legacy_crew_keyword_ability

    raw = raw_line.strip()
    crew = legacy_crew_keyword_ability(raw, line_index)
    if crew is not None:
        return (crew,)
    craft = _craft_keyword_abilities(raw, line_index)
    if craft:
        return craft
    equip = _fixed_equip_keyword_ability(raw, line_index, card_name)
    if equip is not None:
        return (equip,)
    line, keyword_override = _normalized_ability_line(raw)
    if not line or ":" not in line:
        return ()
    left, effect_text = line.split(":", 1)
    effect_text = effect_text.strip()
    if not effect_text:
        return ()
    actual_cost, keyword_prefix = _strip_keyword_prefix(left.strip())
    prefix = (keyword_override or keyword_prefix or "").casefold()
    parsed_cost, forecast = forecast_cost_without_source_reveal(prefix, actual_cost)
    cost = _parse_cost(parsed_cost, card_name)
    from .fixed_mana_abilities import is_hand_exile_mana_text
    from .fixed_mana_results import double_unspent_mana_text

    if not prefix and is_hand_exile_mana_text(actual_cost, effect_text):
        cost = replace(cost, exile_source=True, uncompiled=())
    if prefix == "exhaust":
        effect_text = re.sub(
            r"\s*\(activate each exhaust ability only once\.\)\s*$",
            "",
            effect_text,
            flags=re.IGNORECASE,
        ).strip()
    effect_lower = effect_text.casefold()
    from .next_cast_library_model import printed_next_cast_library_mana

    mana_ability = bool(
        cost.loyalty_delta is None
        and "target" not in effect_lower
        and (effect_lower.startswith("add ") or "add one mana" in effect_lower
             or not prefix and double_unspent_mana_text(actual_cost, effect_text))
        and (
            not _may_move_card_to_or_from_library(actual_cost, effect_text)
            or printed_next_cast_library_mana(actual_cost, effect_text)
        )
    )
    builtin_semantic_key, target_schema = _builtin_effect_descriptor(effect_text)
    if (keyword_override or keyword_prefix or "").casefold() == "equip":
        builtin_semantic_key, target_schema = _equip_effect_descriptor()
    activation_limit,conditions,boast=keyword_activation_restrictions(prefix,effect_lower,_activation_conditions(effect_text,source_name=card_name),source_name=card_name)
    restriction=activation_restriction_from_effect(effect_text,source_name=card_name)
    return (
        ActivatedAbility(
            ability_id=f"ab{line_index + 1}",
            line_index=line_index,
            oracle_line=line,
            cost_text=actual_cost,
            effect_text=effect_text,
            zones=_ability_zones(
                line=line,
                cost_text=actual_cost,
                keyword_prefix=keyword_override or keyword_prefix,
                keywords=keywords,
                discard_source=cost.discard_source,
            ),
            mana=cost.mana,
            complex_symbols=cost.complex_symbols,
            tap_source=cost.tap_source,
            untap_source=cost.untap_source,
            discard_source=cost.discard_source,
            sacrifice_source=cost.sacrifice_source,
            exile_source=cost.exile_source,
            life_payment=cost.life_payment,
            energy_payment=cost.energy_payment,
            random_discard_payment=cost.random_discard_payment,
            waterbend=cost.waterbend,
            loyalty_delta=cost.loyalty_delta,
            loyalty_x=cost.loyalty_x,
            source_counter_removal_cost=cost.source_counter_removal_cost,
            choices=cost.choices,
            uncompiled_costs=(*cost.uncompiled, *((POWER_UP_UNCOMPILED,) if prefix == "power-up" else ()), *((FORECAST_UNCOMPILED,) if prefix == 'forecast' and not forecast else ())),
            mana_ability=mana_ability,
            sorcery_speed=(restriction.sorcery_speed if restriction is not None else bool(_ACTIVATE_ONLY_SORCERY.search(effect_text))),
            generic_reduction_per_legendary_creature=int(
                bool(
                    re.search(
                        r"this ability costs \{1\} less to activate for each legendary creature you control",
                        effect_text,
                        re.IGNORECASE,
                    )
                )
            ),
            builtin_semantic_key=builtin_semantic_key,
            target_schema=target_schema,
            activation_limit=activation_limit,
            boast=boast,
            forecast=forecast,
            library_search_types=_library_search_types(effect_text),
            activation_conditions=conditions,
            dynamic_mana_output=_dynamic_mana_output(effect_text),
            mana_spend_restriction=_mana_spend_restriction(
                effect_text.rsplit(" Activate only ", 1)[0]
                if restriction is not None and conditions else effect_text
            ),
        ),
    )


def parse_activated_abilities(
    *,
    card_name: str,
    oracle_text: str,
    keywords: Sequence[str] = (),
) -> tuple[ActivatedAbility, ...]:
    abilities: list[ActivatedAbility] = []
    for line_index, raw_line in enumerate(oracle_text.splitlines()):
        abilities.extend(
            _parse_activated_line(raw_line, line_index, card_name, keywords)
        )
    return tuple(abilities)


def choose_ability(
    abilities: Sequence[ActivatedAbility],
    selector: Any,
) -> ActivatedAbility:
    if not abilities:
        raise ValueError("No explicit activated ability was found")
    if selector is None or selector == "":
        if len(abilities) == 1:
            return abilities[0]
        raise ValueError("Select an ability by its ability id or line index")
    text = str(selector).casefold().strip()
    for ability in abilities:
        if text in {
            ability.ability_id.casefold(),
            str(ability.line_index),
            str(ability.line_index + 1),
        }:
            return ability
    raise ValueError(f"Unknown activated ability selector {selector!r}")


def reduced_requirements(
    ability: ActivatedAbility,
    *,
    legendary_creatures: int = 0,
    announced_x: int = 0,
) -> dict[str, int]:
    from .activation_cost_modifiers import base_activation_requirements
    return base_activation_requirements(ability, legendary_creatures=legendary_creatures,
        announced_x=announced_x)
