from __future__ import annotations

from . import regex_working_set as re

from ..announced_damage import (
    ALLOCATED_DAMAGE_RIDERS_FIELD,
    ANNOUNCED_DAMAGE_EFFECT_FIELD,
    DAMAGE_ALLOCATION_FIELD,
    TURN_DAMAGE_MAXIMUM,
    DamageAllocationSpec,
    VariableDamageAllocationSpec,
)
from .damage_templates import (
    FixedDamageEffectTemplate,
    fixed_damage_effect_template,
    source_pronoun_damage_effect_template,
)


_DIVIDED_DAMAGE = re.compile(
    r"(?P<source>.+?) deals (?P<amount>[1-9][0-9]*) damage divided as you choose among "
    r"(?P<count>one or two|one, two, or three|any number of) (?P<domain>.+?)\.?",
    re.IGNORECASE,
)
_VARIABLE_DIVIDED_DAMAGE = re.compile(
    r"(?P<source>.+?) deals (?P<amount>X(?: plus 1)?) damage divided as you choose among "
    r"(?P<count>any number of|up to two) (?P<domain>[^.]+?)"
    r"(?:, where X is (?:(?P<quantity>[^.]+?) as you cast this spell|"
    r"(?P<turn_damage>the greatest amount of damage dealt by a source to a permanent or player this turn)))?\."
    r"(?: If X is (?P<double_from>6) or more, (?P=source) deals twice X damage divided as you choose among them instead\.)?",
    re.IGNORECASE,
)
_ALLOCATED_DAMAGE_RIDERS = re.compile(
    r"(?P<allocation>.+?\.) Tap each creature dealt damage this way\. "
    r"Players dealt damage this way can[\u2019\x27]t cast noncreature spells this turn\.",
    re.I,
)
_DIRECT_RECIPIENTS = {
    "targets": "any target",
    "target creatures": "target creature",
    "target creatures with flying": "target creature with flying",
    "target creatures and/or planeswalkers": "target creature or planeswalker",
    "target creatures and/or planeswalkers your opponents control": "target creature or planeswalker an opponent controls",
    "target white and/or blue creatures": "target white or blue creature",
    "target attacking creatures": "target attacking creature",
    "target attacking or blocking creatures": "target attacking or blocking creature",
}
_VARIABLE_RECIPIENTS = {
    **_DIRECT_RECIPIENTS,
    "target attacking or blocking creatures without flying": "target attacking or blocking creature without flying",
}
VARIABLE_DAMAGE_TEMPLATE_ID = "damage-announced-allocation-v2"


def controlled_creature_damage_template(text: str, *, source_name: str):
    match = re.fullmatch(
        r"(?P<source>.+?) deals X damage to target player or planeswalker and each creature "
        r"that player or that planeswalker['’]s controller controls\.", " ".join(text.split()), re.I,
    )
    if match is None:
        return None
    direct = fixed_damage_effect_template(
        f"{match['source']} deals 1 damage to target player or planeswalker.", card_name=source_name,
    )
    if not isinstance(direct, FixedDamageEffectTemplate) or direct.target_schema is None:
        return None
    from ..rules.controlled_creature_damage import effect

    return "damage-target-and-controlled-creatures-v1", (effect(),), direct.target_schema, direct.mechanics


def scaled_announced_target_damage_template(text: str, *, source_name: str):
    fixed = re.fullmatch(r"(?P<source>.+?) deals 4 damage to each of X targets\.?",
                         " ".join(text.split()), re.IGNORECASE)
    if fixed:
        from ..rules.announced_x_damage_sets import exact_four_effect, scaled_announced_target_damage_schema
        from .announced_target_sets import ANNOUNCED_TARGET_SET_MECHANIC

        direct = fixed_damage_effect_template(f"{fixed['source']} deals 4 damage to any target.", card_name=source_name)
        if not isinstance(direct, FixedDamageEffectTemplate) or direct.target_schema is None:
            return None
        return ("damage-four-each-of-x-targets-v1", (exact_four_effect(),),
                scaled_announced_target_damage_schema(exact=True), (*direct.mechanics, ANNOUNCED_TARGET_SET_MECHANIC))
    match = re.fullmatch(r"(?P<source>.+?) deals five times X damage to each of up to X targets\.?",
                         " ".join(text.split()), re.IGNORECASE)
    if match is None:
        return None
    direct = fixed_damage_effect_template(f"{match['source']} deals 5 damage to any target.", card_name=source_name)
    if not isinstance(direct, FixedDamageEffectTemplate) or direct.target_schema is None:
        return None
    from ..rules.announced_x_damage_sets import scaled_announced_target_damage_effect, scaled_announced_target_damage_schema
    from .announced_target_sets import ANNOUNCED_TARGET_SET_MECHANIC

    return ("damage-fivefold-x-each-of-up-to-x-targets-v1", (scaled_announced_target_damage_effect(),),
            scaled_announced_target_damage_schema(), (*direct.mechanics, ANNOUNCED_TARGET_SET_MECHANIC))


def fixed_announced_damage_template(text: str, *, card_name: str, allow_source_pronoun: bool = False):
    match = _DIVIDED_DAMAGE.fullmatch(text.strip())
    if match is None:
        return None
    recipient = _DIRECT_RECIPIENTS.get(match["domain"].casefold())
    if recipient is None:
        return None
    amount = int(match["amount"])
    direct_body = f"{match['source']} deals {amount} damage to {recipient}."
    direct = fixed_damage_effect_template(direct_body, card_name=card_name)
    if direct is None and allow_source_pronoun:
        direct = source_pronoun_damage_effect_template(direct_body)
    if not isinstance(direct, FixedDamageEffectTemplate) or direct.target_schema is None:
        return None
    count = match["count"].casefold()
    minimum, maximum = {
        "one or two": (1, 2),
        "one, two, or three": (1, 3),
        "any number of": (0, amount),
    }[count]
    group = dict(direct.target_schema)
    del group["count"]
    group.update({"min": minimum, "max": min(maximum, amount)})
    schema = {
        "groups": [group],
        DAMAGE_ALLOCATION_FIELD: DamageAllocationSpec(amount).to_dict(),
    }
    effect = {
        "op": "damage_fixed_set",
        "source": "$source",
        "amount": amount,
        ANNOUNCED_DAMAGE_EFFECT_FIELD: True,
    }
    return "damage-announced-allocation-v1", (effect,), schema, direct.mechanics


def variable_announced_damage_template(text: str, *, card_name: str, has_cast_x: bool):
    material = " ".join(text.split())
    death = re.fullmatch(
        r"(?P<allocation>.+? deals X damage divided as you choose among any number of target creatures\.) "
        r"Whenever a creature dealt damage this way dies this turn, populate\.", material, re.I)
    riders = death or _ALLOCATED_DAMAGE_RIDERS.fullmatch(material)
    match = _VARIABLE_DIVIDED_DAMAGE.fullmatch(riders["allocation"] if riders is not None else material)
    if match is None:
        return None
    recipient = _VARIABLE_RECIPIENTS.get(match["domain"].casefold())
    if recipient is None:
        return None
    direct = fixed_damage_effect_template(f"{match['source']} deals 1 damage to {recipient}.", card_name=card_name)
    if not isinstance(direct, FixedDamageEffectTemplate) or direct.target_schema is None:
        return None
    quantity = None
    if match["turn_damage"] is not None:
        if has_cast_x or match["count"].casefold() != "any number of" or recipient != "target creature":
            return None
        quantity = TURN_DAMAGE_MAXIMUM
    elif match["quantity"] is not None:
        if has_cast_x:
            return None
        from .live_battlefield_quantities import resolution_quantity
        from .public_characteristic_aggregates import public_characteristic_aggregate

        quantity = resolution_quantity(match["quantity"], source_name=card_name, complete_value=True)
        if quantity is None:
            scalar = public_characteristic_aggregate(match["quantity"])
            quantity = scalar.aggregate if scalar is not None else None
        if quantity is None:
            return None
    elif not has_cast_x:
        return None
    try:
        spec = VariableDamageAllocationSpec(
            quantity=quantity, increment=int(match["amount"].casefold() == "x plus 1"),
            double_from=int(match["double_from"]) if match["double_from"] else None,
        )
    except (TypeError, ValueError):
        return None
    if riders is not None and (
        not has_cast_x or spec != VariableDamageAllocationSpec()
        or recipient != ("target creature" if death else "any target") or match["count"].casefold() != "any number of"
    ):
        return None
    group = dict(direct.target_schema)
    del group["count"]
    group.update(min=0, max=2 if match["count"].casefold() == "up to two" else 0)
    schema = {"groups": [group], DAMAGE_ALLOCATION_FIELD: spec.to_dict()}
    effect = {
        "op": "damage_fixed_set", "source": "$source", "amount": spec.to_dict(),
        ANNOUNCED_DAMAGE_EFFECT_FIELD: True,
    }
    if death:
        return "damage-allocated-death-populate-v1", ({**effect, ALLOCATED_DAMAGE_RIDERS_FIELD: 2},), schema, direct.mechanics
    if riders is not None:
        return "damage-committed-allocated-riders-v1", ({**effect, ALLOCATED_DAMAGE_RIDERS_FIELD: 1},), schema, direct.mechanics
    return VARIABLE_DAMAGE_TEMPLATE_ID, (effect,), schema, direct.mechanics
