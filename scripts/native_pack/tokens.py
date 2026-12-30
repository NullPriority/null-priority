"""Derive complete fixed creature token definitions from typed V2 effect data."""

import hashlib
import json

from quorune.characteristic_evaluation import type_parts
from quorune.fixed_token_production import fixed_token_effect_shape_is_closed, literal_token_name_version

from .context import COLORS, KEYWORDS, PackError
from .quantities import amount_binding_id, lower_amount


def _printed_integer(value):
    if type(value) is not str:
        return None
    try:
        number = int(value)
    except ValueError:
        return None
    return number if -(2**31) <= number < 2**31 and str(number) == value else None


def _mapped(values, mapping, convert=lambda value: value):
    if not isinstance(values, list) or any(type(value) is not str for value in values):
        return None
    mapped = [mapping.get(convert(value)) for value in values]
    if None in mapped or len(set(mapped)) != len(mapped):
        return None
    return mapped


def lower_fixed_creature_token(context, effect):
    """Admit the ordinary untapped fixed-creature descriptor with complete traits."""
    if (not fixed_token_effect_shape_is_closed(effect) or "tapped" in effect
            or effect["quantity"] >= 2**32
            or "token.creation.fixed_definition" not in context.current_ability.capability_dependencies):
        return None
    values = effect["characteristics"]
    required = {"type_line", "colors", "power", "toughness", "literal_token_name_version"}
    if not required <= set(values) <= required | {"keywords"}:
        return None
    try:
        version = literal_token_name_version(values)
    except ValueError:
        return None
    if version != 1 or type(values["type_line"]) is not str:
        return None
    type_line = values["type_line"]
    if (context.schema_version >= 4 and type_line.startswith("Token Creature \ufffd ")
            and type_line.count("\ufffd") == 1):
        # The pinned declared-amount compiler uses this separator in otherwise
        # complete literal token type lines. Keep the source and exact suffix.
        type_line = type_line.replace(" \ufffd ", " \u2014 ", 1)
    types, subtypes, supertypes = type_parts(type_line)
    if types != {"creature"} or not subtypes or supertypes - {"token"}:
        return None
    # The ordinary type-line helper intentionally ignores unknown left-hand words.
    # A closed derivative accepts only its known ordinary creature type.
    head = type_line.replace("\u2013", "\u2014").partition("\u2014")[0].casefold().split()
    if head != ["token", "creature"]:
        return None
    power = _printed_integer(values["power"])
    toughness = _printed_integer(values["toughness"])
    colors = _mapped(values["colors"], COLORS)
    keywords = _mapped(values.get("keywords", []), KEYWORDS, str.casefold)
    if power is None or toughness is None or colors is None or keywords is None or "colorless" in colors:
        return None

    parent_ability = context.current_ability.key
    card_id = context.record.oracle_id
    token_id, path = context.token_scope()
    definition = {
        "id": token_id,
        "parent_card": card_id,
        "parent_ability": parent_ability,
        "name": effect["name"],
        "card_types": ["creature"],
        "subtypes": sorted(subtypes),
        "colors": colors,
        "power": power,
        "toughness": toughness,
        "keywords": keywords,
        "abilities": [],
    }
    if path is not None:
        definition["instruction_path"] = path
    payload = json.dumps(definition, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    definition["definition_sha256"] = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    context.add_token(definition)
    return {"op": "create_token", "token": token_id, "count": effect["quantity"]}


def lower_creature_token(context, effect):
    quantity = effect.get("quantity")
    if not isinstance(quantity, dict):
        return lower_fixed_creature_token(context, effect)
    if context is None or context.schema_version < 3:
        return None
    amount = lower_amount(quantity)
    if amount == {"captured": "announced_x"}:
        from .amount_binding import require_announced_x

        require_announced_x(context)
    elif not set(amount) <= {"source_stat", "public_query"}:
        raise PackError("token quantity needs current source or a represented public query")
    binding = amount_binding_id(quantity)
    if binding is not None and sum(
        amount_binding_id(node.get("quantity")) == binding for node in context.current_ability.effects
    ) != 1:
        raise PackError("token quantity does not have one closed binding in this instruction")
    # The derivative definition is independent of the number made by this instruction.
    traits = lower_fixed_creature_token(context, {**effect, "quantity": 1})
    if traits is None:
        return None
    return {"op": "create_token_amount", "token": traits["token"], "amount": amount}
