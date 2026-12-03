from __future__ import annotations

from . import regex_working_set as re
from dataclasses import dataclass, replace
from enum import Enum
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
    stack_target_schema,
)


class CounterTarget(str, Enum):
    SPELL = "spell"
    NONCREATURE_SPELL = "noncreature spell"
    NON_FAERIE_SPELL = "non-faerie spell"
    CREATURE_SPELL = "creature spell"
    CREATURE_OR_PLANESWALKER_SPELL = "creature or planeswalker spell"
    INSTANT_OR_SORCERY_SPELL = "instant or sorcery spell"
    SORCERY_SPELL = "sorcery spell"
    INSTANT_SPELL = "instant spell"
    ARTIFACT_OR_ENCHANTMENT_SPELL = "artifact or enchantment spell"
    ARTIFACT_SPELL = "artifact spell"
    CREATURE_OR_ENCHANTMENT_SPELL = "creature or enchantment spell"
    ARTIFACT_OR_CREATURE_SPELL = "artifact or creature spell"
    ARTIFACT_CREATURE_OR_PLANESWALKER_SPELL = "artifact, creature, or planeswalker spell"
    ENCHANTMENT_INSTANT_OR_SORCERY_SPELL = "enchantment, instant, or sorcery spell"
    BLUE_SPELL = "blue spell"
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
    INSTANT_SORCERY_OR_TRIGGERED_ABILITY = "instant spell, sorcery spell, or triggered ability"
    ABILITY_OR_NONCREATURE_SPELL = "activated ability, triggered ability, or noncreature spell"
    ABILITY_OR_LEGENDARY_SPELL = "activated ability, triggered ability, or legendary spell"
    BLUE_INSTANT_SPELL = "blue instant spell"
    ACTIVATED_ARTIFACT_SOURCE = "activated ability from an artifact source"
    NONCREATURE_ABILITY_SOURCE = "activated or triggered ability from a noncreature source"


_TYPE_DOMAINS: dict[CounterTarget, tuple[str, ...]] = {
    CounterTarget.CREATURE_SPELL: ("creature",),
    CounterTarget.CREATURE_OR_PLANESWALKER_SPELL: (
        "creature",
        "planeswalker",
    ),
    CounterTarget.INSTANT_OR_SORCERY_SPELL: ("instant", "sorcery"),
    CounterTarget.SORCERY_SPELL: ("sorcery",),
    CounterTarget.INSTANT_SPELL: ("instant",),
    CounterTarget.ARTIFACT_OR_ENCHANTMENT_SPELL: (
        "artifact",
        "enchantment",
    ),
    CounterTarget.ARTIFACT_SPELL: ("artifact",),
    CounterTarget.CREATURE_OR_ENCHANTMENT_SPELL: (
        "creature",
        "enchantment",
    ),
    CounterTarget.ARTIFACT_OR_CREATURE_SPELL: ("artifact", "creature"),
    CounterTarget.ARTIFACT_CREATURE_OR_PLANESWALKER_SPELL: ("artifact", "creature", "planeswalker"),
    CounterTarget.ENCHANTMENT_INSTANT_OR_SORCERY_SPELL: ("enchantment", "instant", "sorcery"),
}
_COLOR_DOMAINS: dict[CounterTarget, tuple[str, ...]] = {
    CounterTarget.BLUE_SPELL: ("U",),
    CounterTarget.RED_SPELL: ("R",),
    CounterTarget.GREEN_SPELL: ("G",),
    CounterTarget.RED_OR_GREEN_SPELL: ("R", "G"),
}
_MIXED_STACK_PREDICATES = {
    CounterTarget.TRIGGERED_ABILITY_OR_COLORLESS_SPELL: 'triggered_ability_or_colorless_spell',
    CounterTarget.INSTANT_SORCERY_OR_TRIGGERED_ABILITY: 'instant_sorcery_or_triggered_ability',
    CounterTarget.ABILITY_OR_NONCREATURE_SPELL: 'ability_or_noncreature_spell',
    CounterTarget.ABILITY_OR_LEGENDARY_SPELL: 'ability_or_legendary_spell',
    CounterTarget.BLUE_INSTANT_SPELL: 'blue_instant_spell',
    CounterTarget.ACTIVATED_ARTIFACT_SOURCE: 'activated_artifact_source',
    CounterTarget.NONCREATURE_ABILITY_SOURCE: 'noncreature_ability_source',
}


@dataclass(frozen=True, slots=True)
class TargetedCounterEffectTemplate(DirectTargetEffectTemplate):
    """Closed lowering for one mandatory direct stack counter instruction."""

    target: CounterTarget
    mana_value_predicate: tuple[str, int] | None = None
    counter_destination: str | None = None
    only_if_no_mana_spent: bool = False
    only_if_mana_value_equals_x: bool = False
    only_if_controller_has_more_creatures: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.target, CounterTarget):
            raise ValueError("Counter target domain is unsupported")
        if type(self.only_if_no_mana_spent) is not bool or self.only_if_no_mana_spent and (
            self.target is not CounterTarget.SPELL or self.mana_value_predicate is not None
            or self.counter_destination is not None
        ):
            raise ValueError("Zero mana spent is a resolution condition on the ordinary spell counter")
        if type(self.only_if_mana_value_equals_x) is not bool or self.only_if_mana_value_equals_x and (
            self.only_if_no_mana_spent or self.target is not CounterTarget.SPELL
            or self.mana_value_predicate is not None or self.counter_destination is not None
        ):
            raise ValueError("Announced X equality is a resolution condition on an ordinary spell counter")
        if type(self.only_if_controller_has_more_creatures) is not bool or self.only_if_controller_has_more_creatures and (
            self.target is not CounterTarget.SPELL or self.mana_value_predicate is not None
            or self.only_if_no_mana_spent or self.only_if_mana_value_equals_x or self.counter_destination is not None
        ):
            raise ValueError("Creature-count comparison is a resolution condition on the ordinary spell counter")
        if self.counter_destination is not None:
            counter_destination_fields(self.counter_destination)
            if self.target_schema.get("categories") != ["spell"]:
                raise ValueError("A countered-spell destination requires a spell target")
        if self.mana_value_predicate is not None:
            if type(self.mana_value_predicate) is not tuple or len(self.mana_value_predicate) != 2:
                raise ValueError("Fixed stack mana-value predicate must be an immutable field/value pair")
            field, value = self.mana_value_predicate
            if (field not in {"mana_value", "mana_value_min", "mana_value_max"}
                    or type(value) is not int or value < 0
                    or "ability" in self.target.value):
                raise ValueError("Fixed stack mana value requires one spell target and nonnegative integer bound")

    @property
    def template_id(self) -> str:
        if self.only_if_no_mana_spent:
            return "counter-target-spell-if-no-mana-spent-v1"
        if self.only_if_mana_value_equals_x:
            return "counter-target-spell-if-mana-value-equals-x-v1"
        if self.only_if_controller_has_more_creatures:
            return "counter-target-spell-if-controller-has-more-creatures-v1"
        slug = direct_target_slug(self.target.value)
        if self.mana_value_predicate is not None:
            field, value = self.mana_value_predicate
            slug += f"-{field.replace('_', '-')}-{value}"
        if self.counter_destination == COUNTER_SUSPEND_DESTINATION:
            return "counter-target-spell-exile-suspend-v1"
        suffix = "-destination-v1" if self.counter_destination is not None else "-v2"
        return f"counter-target-{slug}{suffix}"

    @property
    def effects(self) -> tuple[Mapping[str, Any], ...]:
        effect, = direct_target_effect("counter_stack_target", reference_field="stack")
        if self.only_if_no_mana_spent:
            from ..stack_counter import NO_MANA_SPENT_COUNTER_FIELD

            effect = {**effect, NO_MANA_SPENT_COUNTER_FIELD: 1}
        if self.only_if_mana_value_equals_x:
            from ..stack_counter import ANNOUNCED_X_COUNTER_FIELD

            effect = {**effect, ANNOUNCED_X_COUNTER_FIELD: CastXAmountSpec().to_dict()}
        if self.only_if_controller_has_more_creatures:
            from ..stack_counter import CREATURE_COUNT_COUNTER_FIELD

            effect = {**effect, CREATURE_COUNT_COUNTER_FIELD: 1}
        if self.counter_destination is not None:
            effect = {**effect, COUNTER_DESTINATION_FIELD: self.counter_destination}
        return (effect,)

    @property
    def target_schema(self) -> Mapping[str, Any]:
        if self.target is CounterTarget.OTHER_CONTROLLER_ABILITY:
            from ..stack_counter import other_controller_ability_counter_schema

            return other_controller_ability_counter_schema()
        categories = (
            ["spell", "ability"]
            if self.target is CounterTarget.SPELL_OR_ABILITY or self.target in {
                CounterTarget.TRIGGERED_ABILITY_OR_COLORLESS_SPELL,
                CounterTarget.INSTANT_SORCERY_OR_TRIGGERED_ABILITY,
                CounterTarget.ABILITY_OR_NONCREATURE_SPELL,
                CounterTarget.ABILITY_OR_LEGENDARY_SPELL,
            }
            else ["ability"]
            if self.target in {
                CounterTarget.ACTIVATED_ABILITY,
                CounterTarget.TRIGGERED_ABILITY,
                CounterTarget.ACTIVATED_OR_TRIGGERED_ABILITY,
                CounterTarget.ACTIVATED_ARTIFACT_SOURCE,
                CounterTarget.NONCREATURE_ABILITY_SOURCE,
            }
            else ["spell"]
        )
        options: dict[str, Any] = {}
        if self.target in _MIXED_STACK_PREDICATES:
            options['predicate'] = _MIXED_STACK_PREDICATES[self.target]
        elif self.target in _TYPE_DOMAINS:
            options["types_any"] = _TYPE_DOMAINS[self.target]
        elif self.target is CounterTarget.NONCREATURE_SPELL:
            options["types_none"] = ("creature",)
        elif self.target is CounterTarget.NON_FAERIE_SPELL:
            options["subtypes_none"] = ("faerie",)
        elif self.target in _COLOR_DOMAINS:
            options["colors_any"] = _COLOR_DOMAINS[self.target]
        elif self.target is CounterTarget.NONBLUE_SPELL:
            options["predicate"] = "nonblue_spell"
        elif self.target is CounterTarget.COLORLESS_SPELL:
            options["colorless"] = True
        elif self.target is CounterTarget.ACTIVATED_ABILITY:
            options["predicate"] = "activated_ability"
        elif self.target is CounterTarget.TRIGGERED_ABILITY:
            options["predicate"] = "triggered_ability"
        schema = dict(stack_target_schema(categories=categories, **options))
        if self.target is CounterTarget.MULTICOLORED_SPELL:
            schema["color_count_min"] = 2
        if self.mana_value_predicate is not None:
            field, value = self.mana_value_predicate
            schema[field] = value
        return schema

    @property
    def mechanics(self) -> tuple[str, ...]:
        return ("counter", "cr-115-targets")


_COUNTER_DESTINATION_SENTENCES = {
    "exile it instead of putting it into its owner's graveyard": "exile",
    "put it into its owner's hand instead of into that player's graveyard": "owner_hand",
    "put it on top of its owner's library instead of into that player's graveyard": "library_top",
    "put it on the bottom of its owner's library instead of into that player's graveyard": "library_bottom",
}


def _counter_destination_clause(text: str) -> tuple[str, str | None]:
    normalized = text.strip()
    match = re.fullmatch(
        r"(Counter target [^.\n]+\.) If (?:that|the) spell is countered this way, ([^.\n]+)\.",
        normalized, re.I,
    )
    if match is None:
        return normalized, None
    destination = _COUNTER_DESTINATION_SENTENCES.get(match[2].casefold().replace("’", "'"))
    return (match[1], destination) if destination is not None else (normalized, None)


def targeted_counter_effect_template(
    text: str,
) -> TargetedCounterEffectTemplate | None:
    if "gains suspend" in text.casefold():
        from .oracle_source_text import without_parenthetical_reminder

        material = " ".join(without_parenthetical_reminder(text).split()).casefold().replace("’", "'")
        if material == (
            "counter target spell. if the spell is countered this way, exile it with three time counters on it "
            "instead of putting it into its owner's graveyard. if it doesn't have suspend, it gains suspend."
        ):
            return TargetedCounterEffectTemplate(CounterTarget.SPELL, counter_destination=COUNTER_SUSPEND_DESTINATION)
    if re.fullmatch(r"Counter target spell if no mana was spent to cast it[.]?", text.strip(), re.I):
        return TargetedCounterEffectTemplate(CounterTarget.SPELL, only_if_no_mana_spent=True)
    if re.fullmatch(r"Counter target spell if its mana value is X[.]?", text.strip(), re.I):
        return TargetedCounterEffectTemplate(CounterTarget.SPELL, only_if_mana_value_equals_x=True)
    if re.fullmatch(
        r"Counter target spell if you control more creatures than that spell['’]s controller[.]?",
        text.strip(), re.I,
    ):
        return TargetedCounterEffectTemplate(CounterTarget.SPELL, only_if_controller_has_more_creatures=True)
    normalized, destination = _counter_destination_clause(text)
    quantity = re.search(r" with mana value (?P<value>[0-9]+)(?P<comparison> or less| or greater)?\.?$", normalized, re.I)
    numeric = None
    if quantity is not None:
        comparison = (quantity["comparison"] or "").casefold()
        field = "mana_value_max" if comparison == " or less" else "mana_value_min" if comparison == " or greater" else "mana_value"
        numeric = (field, int(quantity["value"]))
        normalized = normalized[:quantity.start()] + "."
    match = re.fullmatch(
        r"counter target (?P<target>spell|noncreature spell|non-faerie spell|creature spell|"
        r"creature or planeswalker spell|instant or sorcery spell|"
        r"sorcery spell|instant spell|artifact or enchantment spell|"
        r"artifact spell|creature or enchantment spell|"
        r"artifact or creature spell|artifact, creature, or planeswalker spell|"
        r"enchantment, instant, or sorcery spell|blue spell|red spell|green spell|"
        r"red or green spell|nonblue spell|colorless spell|multicolored spell|"
        r"activated ability|triggered ability|"
        r"activated or triggered ability|"
        r"spell, activated ability, or triggered ability|"
        r"triggered ability or colorless spell|"
        r"instant spell, sorcery spell, or triggered ability|"
        r"activated ability, triggered ability, or noncreature spell|"
        r"activated ability, triggered ability, or legendary spell|"
        r"blue instant spell|activated ability from an artifact source|"
        r"activated or triggered ability from a noncreature source)\.?",
        normalized,
        re.IGNORECASE,
    )
    if match is None:
        return None
    if (numeric is not None or destination is not None) and "ability" in match["target"].casefold():
        return None
    return TargetedCounterEffectTemplate(
        CounterTarget(match.group("target").casefold()), mana_value_predicate=numeric,
        counter_destination=destination,
    )


def other_controller_ability_counter_effect_template(text: str) -> TargetedCounterEffectTemplate | None:
    if re.fullmatch(r"counter target activated or triggered ability you don['’]t control[.]?", text.strip(), re.I):
        return TargetedCounterEffectTemplate(CounterTarget.OTHER_CONTROLLER_ABILITY)
    return None


_SPELL_TARGET_SUBJECTS = {
    "a player": StackSpellTargetPredicate.PLAYER,
    "you": StackSpellTargetPredicate.CONTROLLER,
    "a creature": StackSpellTargetPredicate.CREATURE,
    "an enchantment": StackSpellTargetPredicate.ENCHANTMENT,
    "a permanent you control": StackSpellTargetPredicate.CONTROLLED_PERMANENT,
    "you or a permanent you control": StackSpellTargetPredicate.CONTROLLER_OR_CONTROLLED_PERMANENT,
    "a creature you control": StackSpellTargetPredicate.CONTROLLED_CREATURE,
    "an artifact or creature you control": StackSpellTargetPredicate.CONTROLLED_ARTIFACT_OR_CREATURE,
    "this creature": StackSpellTargetPredicate.SOURCE,
}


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
    if re.fullmatch(r"Counter target spell that wasn['’]t cast from its owner['’]s hand[.]?",
                    text.strip(), re.I):
        return SpellTargetingCounterTemplate(StackSpellTargetPredicate.NOT_OWNER_HAND)
    match = re.fullmatch(
        r"Counter target (?P<kind>spell|spell or ability|instant or Aura spell) that targets (?P<subject>[^.\n]+)\.?",
        text.strip(), re.I,
    )
    if match is None:
        return None
    if match["kind"].casefold() == "spell or ability":
        if match["subject"].casefold() == "you or a creature you control":
            return SpellTargetingCounterTemplate(StackSpellTargetPredicate.STACK_CONTROLLER_OR_CONTROLLED_CREATURE)
        return None
    subject = _SPELL_TARGET_SUBJECTS.get(match["subject"].casefold())
    if match["kind"].casefold() == "instant or aura spell":
        if subject is not StackSpellTargetPredicate.CONTROLLED_PERMANENT:
            return None
        subject = StackSpellTargetPredicate.INSTANT_OR_AURA_CONTROLLED_PERMANENT
    return SpellTargetingCounterTemplate(subject) if subject is not None else None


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
    optional_spell: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.counter, TargetedCounterEffectTemplate) or not isinstance(self.payment, StackControllerPaymentCost):
            raise ValueError("Controller payment requires closed target and cost values")
        if self.counter.counter_destination is not None and self.payment.schema_version != 2:
            raise ValueError("Counter destination payment requires a fixed or announced-X vector")

    def compiled(self):
        destination = self.counter.counter_destination
        version = STACK_CONTROLLER_DESTINATION_PAYMENT_VERSION if destination is not None else self.payment.schema_version
        counter_kind = self.counter.template_id.removeprefix("counter-target-").removesuffix("-v2")
        target_schema = self.counter.target_schema
        if self.optional_spell:
            from ..rules.stack_controller_payment_shapes import optional_spell_quantity_payment_schema

            counter_kind = "optional-spell"
            target_schema = optional_spell_quantity_payment_schema()
        return (
            f"counter-controller-payment-{counter_kind}-v{version}",
            ({"op": "counter_unless_pay", "schema_version": version,
              "stack": "$target.0", "player": "$target.current_controller.0",
              "cost": self.payment.to_dict(),
              **({COUNTER_DESTINATION_FIELD: destination} if destination is not None else {})},),
            target_schema,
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
    from ..rules.stack_controller_payment_cost import TARGET_SPELL_TAX_MANA_VALUE
    from .collection_quantity_templates import public_card_quantity
    from .query_characteristic_templates import query_characteristic_quantity, query_characteristic_value

    count = _QUANTITY_PAYMENT_COUNT.fullmatch(text)
    if count is not None:
        subject = count["subject"]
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
        from ..rules.stack_controller_payment_shapes import controlled_creature_power_payment_operand

        return controlled_creature_power_payment_operand()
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


_OPTIONAL_CONTROLLED_CREATURE_POWER_PAYMENT = re.compile(
    r"Counter (?:up to one|zero or one) target spell unless its controller pays "
    r"(?:an amount of )?mana equal to the greatest power among creatures you control\.?",
    re.IGNORECASE,
)


def _optional_controlled_creature_power_payment(text):
    if _OPTIONAL_CONTROLLED_CREATURE_POWER_PAYMENT.fullmatch(text.strip()) is None:
        return None
    from ..rules.stack_controller_payment_shapes import controlled_creature_power_payment_operand

    requirements = dict.fromkeys(MANA_PAYMENT_KEYS, 0)
    requirements["GENERIC"] = controlled_creature_power_payment_operand()
    counter = targeted_counter_effect_template("Counter target spell.")
    payment = StackControllerPaymentCost(requirements, STACK_CONTROLLER_QUANTITY_PAYMENT_VERSION)
    return TargetedControllerPaymentTemplate(counter, payment, optional_spell=True)


def targeted_controller_payment_template(
    text: str, *, cast_x_available: bool = False, source_name: str = "",
) -> TargetedControllerPaymentTemplate | None:
    if type(cast_x_available) is not bool:
        raise ValueError("Announced-X availability must be a strict Boolean")
    if optional := _optional_controlled_creature_power_payment(text):
        return optional
    normalized, destination = _counter_destination_clause(text)
    match = re.fullmatch(
        r"(?P<body>Counter target .+?) unless its controller pays "
        r"(?P<cost>(?:\{(?:[0-9]+|[WUBRGCX])\})+)\.?", normalized, re.I,
    )
    if match is None:
        return _quantity_controller_payment_template(text, source_name=source_name) if destination is None else None
    counter = targeted_counter_effect_template(match["body"] + ".")
    if counter is None or destination is not None and counter.target_schema.get("categories") != ["spell"]:
        return None
    if destination is not None:
        counter = replace(counter, counter_destination=destination)
    requirements, symbols = mana_cost_to_vector(match["cost"])
    if symbols:
        if not cast_x_available or tuple(symbols) != ("X",) or requirements["GENERIC"]:
            return None
        requirements["GENERIC"] = CastXAmountSpec().to_dict()
    return TargetedControllerPaymentTemplate(counter, StackControllerPaymentCost(FrozenMap(requirements)))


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
