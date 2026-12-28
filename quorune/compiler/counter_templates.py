from __future__ import annotations

from . import regex_working_set as re
from .qualified_zone_event_bindings import _regex_fullmatch
from dataclasses import dataclass, replace
from enum import Enum

from ..native_rules import native as _native
from typing import Any, Mapping

from ..query_effect_amount_model import CastXAmountSpec
from ..stack_spell_targeting import CURRENT_TARGET_COUNTER, StackSpellTargetPredicate
from ..replacement.immutable import FrozenMap
from ..rules.stack_controller_payment_cost import (
    COUNTER_PAYMENT_FOLLOWUP_FIELD, MANA_PAYMENT_KEYS, STACK_CONTROLLER_DESTINATION_PAYMENT_VERSION,
    STACK_CONTROLLER_FOLLOWUP_PAYMENT_VERSION, STACK_CONTROLLER_PAYMENT_MECHANIC, STACK_CONTROLLER_QUANTITY_PAYMENT_VERSION,
    StackControllerPaymentCost,
)
from ..util import mana_cost_to_vector
from ..zone_trigger_events import COUNTER_DESTINATION_FIELD, COUNTER_SUSPEND_DESTINATION, counter_destination_fields

from .direct_target import (
    DirectTargetEffectTemplate, compiled_direct_target,
    direct_target_effect,
    direct_target_slug,
)


class CounterTarget(str, Enum):
    SPELL = "spell"
    SPELL_FROM_OUTSIDE_HAND = "spell that wasn't cast from its owner's hand"
    SPELL_FROM_GRAVEYARD = "spell cast from a graveyard"
    NONCREATURE_SPELL = "noncreature spell"
    NONARTIFACT_SPELL = "nonartifact spell"
    NON_FAERIE_SPELL = "non-faerie spell"
    CREATURE_SPELL_POWER_OR_TOUGHNESS_LE_2 = "creature spell with power or toughness 2 or less"
    CREATURE_SPELL = "creature spell"
    CREATURE_OR_AURA_SPELL = "creature or aura spell"
    RED_INSTANT_OR_SORCERY_SPELL = "red instant or sorcery spell"
    CREATURE_OR_PLANESWALKER_SPELL = "creature or planeswalker spell"
    CREATURE_OR_SORCERY_SPELL = "creature or sorcery spell"
    SPIRIT_OR_ARCANE_SPELL = "spirit or arcane spell"
    WHITE_OR_BLACK_SPELL = "white or black spell"
    INSTANT_OR_SORCERY_SPELL = "instant or sorcery spell"
    SORCERY_SPELL = "sorcery spell"
    INSTANT_SPELL = "instant spell"
    ARTIFACT_OR_ENCHANTMENT_SPELL = "artifact or enchantment spell"
    ARTIFACT_SPELL = "artifact spell"
    ENCHANTMENT_SPELL = "enchantment spell"
    CREATURE_OR_ENCHANTMENT_SPELL = "creature or enchantment spell"
    ARTIFACT_OR_CREATURE_SPELL = "artifact or creature spell"
    ARTIFACT_CREATURE_OR_PLANESWALKER_SPELL = "artifact, creature, or planeswalker spell"
    ENCHANTMENT_INSTANT_OR_SORCERY_SPELL = "enchantment, instant, or sorcery spell"
    BLUE_SPELL = "blue spell"
    WHITE_SPELL = "white spell"
    BLACK_SPELL = "black spell"
    RED_SPELL = "red spell"
    GREEN_SPELL = "green spell"
    RED_OR_GREEN_SPELL = "red or green spell"
    NONBLUE_SPELL = "nonblue spell"
    COLORLESS_SPELL = "colorless spell"
    MULTICOLORED_SPELL = "multicolored spell"
    ACTIVATED_ABILITY = "activated ability"
    TRIGGERED_ABILITY = "triggered ability"
    ACTIVATED_OR_TRIGGERED_ABILITY = "activated or triggered ability"
    OTHER_CONTROLLER_ABILITY = "activated or triggered ability you don't control"
    SPELL_OR_ABILITY = "spell, activated ability, or triggered ability"
    TRIGGERED_ABILITY_OR_COLORLESS_SPELL = "triggered ability or colorless spell"
    ABILITY_OR_NONCREATURE_SPELL = "activated ability, triggered ability, or noncreature spell"
    ABILITY_OR_LEGENDARY_SPELL = "activated ability, triggered ability, or legendary spell"
    BLUE_INSTANT_SPELL = "blue instant spell"
    ACTIVATED_ARTIFACT_SOURCE = "activated ability from an artifact source"
    NONCREATURE_ABILITY_SOURCE = "activated or triggered ability from a noncreature source"
    INSTANT_SORCERY_OR_TRIGGERED_ABILITY = "instant spell, sorcery spell, or triggered ability"
    INSTANT_SORCERY_OR_ABILITY = "instant spell, sorcery spell, activated ability, or triggered ability"


@dataclass(frozen=True, slots=True)
class TargetedCounterEffectTemplate(DirectTargetEffectTemplate):
    """Closed lowering for one mandatory direct stack counter instruction."""

    target: CounterTarget
    mana_value_predicate: tuple[str, int] | None = None
    counter_destination: str | None = None
    only_if_no_mana_spent: bool = False
    only_if_mana_value_equals_x: bool = False
    only_if_controller_has_more_creatures: bool = False
    only_if_controller_is_poisoned: bool = False
    only_if_mana_value_le_greatest_permanent: bool = False
    only_if_shares_color_with_controlled_creature: bool = False

    def __post_init__(self):
        _native.native_validate_direct_counter(self, CounterTarget, counter_destination_fields)

    @property
    def template_id(self):
        return _native.native_counter_template_id(self, direct_target_slug, COUNTER_SUSPEND_DESTINATION)

    @property
    def effects(self):
        return _native.native_counter_effects(self, globals())

    @property
    def target_schema(self):
        return _native.native_direct_counter_schema(self, _other_controller_ability_counter_schema)

    @property
    def mechanics(self):
        return ("counter", "cr-115-targets")


def _other_controller_ability_counter_schema():
    from ..stack_counter import other_controller_ability_counter_schema

    return other_controller_ability_counter_schema()


def _no_mana_spent_counter_field():
    from ..stack_counter import NO_MANA_SPENT_COUNTER_FIELD

    return NO_MANA_SPENT_COUNTER_FIELD


def _announced_x_counter_field():
    from ..stack_counter import ANNOUNCED_X_COUNTER_FIELD

    return ANNOUNCED_X_COUNTER_FIELD


def _creature_count_counter_field():
    from ..stack_counter import CREATURE_COUNT_COUNTER_FIELD

    return CREATURE_COUNT_COUNTER_FIELD


def _controller_poisoned_counter_field():
    from ..stack_counter import CONTROLLER_POISONED_COUNTER_FIELD

    return CONTROLLER_POISONED_COUNTER_FIELD


def _greatest_permanent_mv_counter_field():
    from ..stack_counter import GREATEST_PERMANENT_MV_COUNTER_FIELD

    return GREATEST_PERMANENT_MV_COUNTER_FIELD


def _shared_creature_color_counter_field():
    from ..stack_counter import SHARED_CREATURE_COLOR_COUNTER_FIELD

    return SHARED_CREATURE_COLOR_COUNTER_FIELD


def _without_parenthetical_reminder(text):
    from .oracle_source_text import without_parenthetical_reminder

    return without_parenthetical_reminder(text)


def _regex_search(pattern, text, flags):
    return re.search(pattern, text, flags)


def _counter_destination_clause(text):
    return _native.native_counter_destination_clause(text, globals())


def targeted_counter_effect_template(text):
    return _native.native_direct_counter_template(text, globals())


def other_controller_ability_counter_effect_template(text):
    return _native.native_other_ability_counter(text, globals())


@dataclass(frozen=True, slots=True)
class SpellTargetingCounterTemplate:
    predicate: StackSpellTargetPredicate

    def compiled(self):
        return compiled_direct_target(
            template_id=f"counter-{direct_target_slug(self.predicate.value)}",
            effects=(dict(CURRENT_TARGET_COUNTER),),
            target_schema=self.predicate.target_schema(),
            mechanics=("counter", "cr-115-targets"),
        )


def spell_targeting_counter_effect_template(text: str) -> SpellTargetingCounterTemplate | None:
    predicate = _native.native_stack_subject_counter_predicate(text)
    return SpellTargetingCounterTemplate(StackSpellTargetPredicate(predicate)) if predicate is not None else None


def is_intrinsically_uncounterable_spell(text: str) -> bool:
    """Recognize only the complete intrinsic counter prohibition sentence."""

    return bool(
        re.fullmatch(
            r"this spell can(?:not|'t) be countered\.?",
            text.strip(),
            re.IGNORECASE,
        )
    )


@dataclass(frozen=True, slots=True)
class TargetedControllerPaymentTemplate:
    counter: TargetedCounterEffectTemplate
    payment: StackControllerPaymentCost
    printed_x_only: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.counter, TargetedCounterEffectTemplate) or not isinstance(self.payment, StackControllerPaymentCost):
            raise ValueError("Controller payment requires closed target and cost values")
        if (type(self.printed_x_only) is not bool
                or self.printed_x_only and (self.counter.target is not CounterTarget.SPELL
                                            or self.counter.counter_destination is not None)):
            raise ValueError("Printed X payment requires its original stack spell")
        if self.counter.counter_destination is not None and self.payment.schema_version != 2:
            raise ValueError("Counter destination payment requires a fixed or announced-X vector")

    def compiled(self):
        from ..stack_counter import printed_x_spell_schema

        destination = self.counter.counter_destination
        version = STACK_CONTROLLER_DESTINATION_PAYMENT_VERSION if destination is not None else self.payment.schema_version
        subject = "printed-x-spell" if self.printed_x_only else self.counter.template_id.removeprefix("counter-target-").removesuffix("-v2")
        return (
            f"counter-controller-payment-{subject}-v{version}",
            ({"op": "counter_unless_pay", "schema_version": version,
              "stack": "$target.0", "player": "$target.current_controller.0",
              "cost": self.payment.to_dict(),
              **({COUNTER_DESTINATION_FIELD: destination} if destination is not None else {})},),
            printed_x_spell_schema() if self.printed_x_only else self.counter.target_schema,
            (*self.counter.mechanics, STACK_CONTROLLER_PAYMENT_MECHANIC),
        )



_QUANTITY_PAYMENT_COUNT = re.compile(
    r"(?:\{(?P<base>[1-9][0-9]*)\} plus an additional )?"
    r"\{(?P<multiplier>[1-9][0-9]*)\} for each (?P<subject>.+)",
    re.I,
)
_QUANTITY_PAYMENT_X = re.compile(r"\{X\}, where X is (?P<value>.+)", re.I)


def _controller_payment_operand(text, *, source_name):
    from ..query_effect_amount_model import PublicQueryAmountSpec
    from ..rules.stack_controller_payment_cost import (
        COUNTER_PAYMENT_ONE_PLUS_PARTY, TARGET_SPELL_TAX_MANA_VALUE,
    )
    from .collection_quantity_templates import public_card_quantity
    from .query_characteristic_templates import query_characteristic_quantity, query_characteristic_value

    count = _QUANTITY_PAYMENT_COUNT.fullmatch(text)
    if count is not None:
        subject = count["subject"]
        if (
            int(count["base"] or 0) == 1
            and int(count["multiplier"]) == 1
            and subject.casefold() == "creature in your party"
        ):
            return COUNTER_PAYMENT_ONE_PLUS_PARTY
        quantity = public_card_quantity(query_characteristic_quantity(subject, source_name=source_name), subject)
        if quantity is None:
            return None
        return PublicQueryAmountSpec(replace(
            quantity, schema_version=2, multiplier=int(count["multiplier"]), offset=int(count["base"] or 0),
        )).to_dict()
    definition = _QUANTITY_PAYMENT_X.fullmatch(text)
    if definition is None:
        return None
    value = definition["value"]
    if value.casefold() == "its mana value":
        return TARGET_SPELL_TAX_MANA_VALUE
    if value.casefold() == "the greatest power among creatures you control":
        from ..public_characteristic_aggregate_model import CONTROLLED_CREATURES_POWER_QUERY, PublicCharacteristicAggregateSpec
        from ..scalar_effect_amount_model import ScalarAmountOrigin, ScalarEffectAmountSpec

        aggregate = PublicCharacteristicAggregateSpec("power", "maximum", "source_controller", CONTROLLED_CREATURES_POWER_QUERY)
        return ScalarEffectAmountSpec(ScalarAmountOrigin.PUBLIC_AGGREGATE, schema_version=3, aggregate=aggregate).to_dict()
    quantity = query_characteristic_value(value, source_name=source_name)
    return PublicQueryAmountSpec(quantity).to_dict() if quantity is not None else None


def _quantity_controller_payment_template(text, *, source_name):
    match = re.fullmatch(
        r"(?P<body>Counter target .+?) unless its controller pays (?P<amount>.+?)\.?", text.strip(), re.I,
    )
    if match is None:
        return None
    counter = targeted_counter_effect_template(match["body"] + ".")
    if counter is None or counter.target_schema.get("categories") != ["spell"]:
        return None
    try:
        amount = _controller_payment_operand(match["amount"], source_name=source_name)
        if amount is None:
            return None
        cost = {key: 0 for key in MANA_PAYMENT_KEYS}
        cost["GENERIC"] = amount
        return TargetedControllerPaymentTemplate(
            counter, StackControllerPaymentCost(cost, STACK_CONTROLLER_QUANTITY_PAYMENT_VERSION),
        )
    except (TypeError, ValueError):
        return None


def targeted_controller_payment_template(
    text: str, *, cast_x_available: bool = False, source_name: str = "",
) -> TargetedControllerPaymentTemplate | None:
    if type(cast_x_available) is not bool:
        raise ValueError("Announced-X availability must be a strict Boolean")
    normalized, destination = _counter_destination_clause(text)
    match = re.fullmatch(
        r"(?P<body>Counter target .+?) unless its controller pays "
        r"(?P<cost>(?:\{(?:[0-9]+|[WUBRGCX])\})+)\.?", normalized, re.I,
    )
    if match is None:
        return _quantity_controller_payment_template(text, source_name=source_name) if destination is None else None
    printed_x_only = destination is None and _native.native_printed_x_counter_payment_text(match["body"], match["cost"])
    counter = (TargetedCounterEffectTemplate(CounterTarget.SPELL) if printed_x_only
               else targeted_counter_effect_template(match["body"] + "."))
    if (counter is None and destination is None and match["body"].casefold() == "counter target spell or ability"
            and "X" not in match["cost"].upper()):
        counter = TargetedCounterEffectTemplate(CounterTarget.SPELL_OR_ABILITY)
    if counter is None or destination is not None and counter.target_schema.get("categories") != ["spell"]:
        return None
    if destination is not None:
        counter = replace(counter, counter_destination=destination)
    requirements, symbols = mana_cost_to_vector(match["cost"])
    if symbols:
        if not cast_x_available or tuple(symbols) != ("X",) or requirements["GENERIC"]:
            return None
        requirements["GENERIC"] = CastXAmountSpec().to_dict()
    return TargetedControllerPaymentTemplate(
        counter, StackControllerPaymentCost(FrozenMap(requirements)), printed_x_only=printed_x_only,
    )


def targeted_controller_payment_followup_template(
    text: str, *, source_name: str, cast_x_available: bool, compile_component,
):
    from ..rules.source_references import SourceReferenceSpec
    from ..rules.stack_controller_payment_shapes import stack_controller_payment_node_capabilities

    prefix, separator, tail = text.strip().partition(". ")
    if not separator or not prefix.casefold().startswith("counter target "):
        return None
    payment = targeted_controller_payment_template(
        prefix + ".", cast_x_available=cast_x_available, source_name=source_name,
    )
    if payment is None or payment.counter.counter_destination is not None or payment.payment.schema_version != 2:
        return None

    when = "always"
    payer = "$target.current_controller.0"
    x_field = None
    paid = re.fullmatch(r"If they do, (?P<result>.+)", tail, re.I)
    if paid is not None:
        when, body = "paid", paid["result"]
    elif re.fullmatch(r"That player discards a card\.", tail, re.I):
        body = "Target player discards a card."
    elif re.fullmatch(r"You gain X life\.", tail, re.I):
        body, x_field = "You gain 1 life.", "delta"
    elif re.fullmatch(
        rf"{SourceReferenceSpec(source_name).regex_pattern} deals X damage to that spell['’]s controller\.",
        tail, re.I,
    ):
        body, x_field = f"{source_name} deals 1 damage to target player.", "amount"
    else:
        return None

    result_id, result_effects, result_schema, result_mechanics = compile_component(body)
    if result_id is None or len(result_effects) != 1:
        return None
    result = dict(result_effects[0])
    if x_field is not None:
        if not payment.payment.uses_cast_x or result.get(x_field) != 1:
            return None
        result[x_field] = CastXAmountSpec().to_dict()
    if result_schema is not None:
        if result.get("target") != "$target.0":
            return None
        result["target"] = payer
        if result["op"] == "choose_cards_apnap" and result.get("players") == ["$target.0"]:
            result["players"] = [payer]
    template, effects, schema, mechanics = payment.compiled()
    effect = {**effects[0], "schema_version": STACK_CONTROLLER_FOLLOWUP_PAYMENT_VERSION,
        COUNTER_PAYMENT_FOLLOWUP_FIELD: {"when": when, "effect": result, "mechanic_ids": list(result_mechanics)}}
    combined_mechanics = tuple(dict.fromkeys((*mechanics, *result_mechanics)))
    if not stack_controller_payment_node_capabilities(
        effects=(effect,), target_schema=schema, mechanic_ids=combined_mechanics,
    ):
        return None
    return f"{template}-followup-{result['op'].replace('_', '-')}-v1", (effect,), schema, combined_mechanics



__all__ = [
    "CounterTarget",
    "TargetedCounterEffectTemplate",
    "TargetedControllerPaymentTemplate",
    "is_intrinsically_uncounterable_spell",
    "targeted_counter_effect_template",
    "other_controller_ability_counter_effect_template",
    "spell_targeting_counter_effect_template",
    "targeted_controller_payment_template",
]
