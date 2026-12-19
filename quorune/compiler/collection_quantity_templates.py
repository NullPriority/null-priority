from __future__ import annotations

"""Closed layer-safe collection values over the existing object-query parser."""

from dataclasses import replace
from . import regex_working_set as re

from ..characteristic_fragments import CharacteristicQuantityReduction, CharacteristicQuantityScope, CharacteristicQuantitySpec
from .fixed_numbers import fixed_number
from ..object_predicate import ObjectQuerySpec


_NAMED_COUNT_RELATION = (
    r"on the battlefield|you control|your opponents control|an opponent controls|"
    r"in your graveyard|in all graveyards|in each graveyard|in your opponents['’] graveyards|in an opponent['’]s graveyard"
)
_NAME_CONNECTORS = frozenset("a an and at by for from in into of on the to under upon with".split())


def named_collection_quantity(text: str, *, compile_count) -> CharacteristicQuantitySpec | None:
    if text.casefold().count(" named ") != 1:
        return None
    suffix = re.fullmatch(rf"(?P<objects>.+?) named (?P<name>.+?) (?P<relation>{_NAMED_COUNT_RELATION})", text, re.I)
    prefix = re.fullmatch(rf"(?P<objects>.+?) (?P<relation>{_NAMED_COUNT_RELATION}) named (?P<name>.+)", text, re.I)
    match = suffix or prefix
    if match is None:
        return None
    name = match["name"]
    words = re.findall(r"[^\W_]+(?:['’\-][^\W_]+)*", name)
    if (not re.fullmatch(r"(?:[^\W_]|[ ,.'’\-])+", name) or not words
            or not words[0][0].isupper()
            or any(word[0].islower() and word not in _NAME_CONNECTORS for word in words)):
        return None
    relation = match["relation"]
    if relation.casefold() == "in each graveyard":
        relation = "in all graveyards"
    quantity = compile_count(f"{match['objects']} {relation}")
    if quantity is None or quantity.schema_version != 1 or quantity.query is None:
        return None
    query = replace(quantity.query, token=False) if quantity.query.zones == ("graveyard",) else quantity.query
    try:
        return replace(quantity, query=query, schema_version=7, literal_name=name)
    except ValueError:
        return None


def fixed_devotion_condition(text: str):
    from ..continuous_conditions import FixedPublicStateConditionSpec, FixedPublicStateConditionKind
    match = re.fullmatch(
        r'(?P<quantity>your devotion to (?:white|blue|black|red|green)(?: and (?:white|blue|black|red|green))?) '
        r'is (?:less than (?P<less>one|two|three|four|five|six|seven|eight|nine|ten|[0-9]+)'
        r'|(?P<at_least>one|two|three|four|five|six|seven|eight|nine|ten|[0-9]+) or greater)',
        text, re.I,
    )
    if match is None:
        return None
    quantity = collection_quantity(match['quantity'], compile_count=lambda _text: None)
    if quantity is None:
        return None
    if match['less'] is not None:
        amount = fixed_number(match['less'])
        if amount < 1:
            return None
        return FixedPublicStateConditionSpec(FixedPublicStateConditionKind.QUERY_COUNT_AT_MOST,
            amount=amount - 1, quantity=quantity, schema_version=2)
    amount = fixed_number(match['at_least'])
    if amount < 1:
        return None
    return FixedPublicStateConditionSpec(FixedPublicStateConditionKind.QUERY_COUNT_AT_LEAST,
        amount=amount, quantity=quantity, schema_version=2)


def collection_quantity(value: str, *, compile_count) -> CharacteristicQuantitySpec | None:
    if re.fullmatch(
        r"Aura(?: you control that['’]s attached to a creature|s you control that are attached to creatures)",
        value, re.I,
    ):
        return CharacteristicQuantitySpec(CharacteristicQuantityScope.CONTROLLED_CREATURE_AURAS, schema_version=4)
    if value.startswith("+1/+1 "):
        named_counter = re.fullmatch(
            r"\+1/\+1 counters? on (?P<objects>(?:other )?(?:creatures|lands) you control)",
            value, re.I,
        )
        if named_counter is not None:
            quantity = compile_count(named_counter["objects"])
            if quantity is None or quantity.schema_version != 1:
                return None
            try:
                return replace(
                    quantity, schema_version=2, counter_name="+1/+1",
                    reduction=CharacteristicQuantityReduction.NAMED_COUNTER_TOTAL,
                )
            except ValueError:
                return None
    counter_total = re.fullmatch(r'(?:the )?(?:number of )?counters (?:among|on) (?P<objects>.+)', value, re.I)
    if counter_total is not None:
        quantity = compile_count(counter_total['objects'])
        if quantity is None or quantity.schema_version != 1 or quantity.query is None or quantity.query.zones != ('battlefield',):
            return None
        return replace(quantity, schema_version=2, reduction=CharacteristicQuantityReduction.TOTAL_COUNTERS)
    devotion = re.fullmatch(r'your devotion to (?P<first>white|blue|black|red|green)(?: and (?P<second>white|blue|black|red|green))?', value, re.I)
    if devotion is not None:
        colors={'white':'W','blue':'U','black':'B','red':'R','green':'G'}
        selected=tuple(sorted(colors[color.casefold()] for color in (devotion['first'],devotion['second']) if color))
        if len(set(selected))!=len(selected):return None
        return CharacteristicQuantitySpec(scope=CharacteristicQuantityScope.CONTROLLER_ZONE,
            query=ObjectQuerySpec(zones=('battlefield',)),schema_version=2,
            reduction=CharacteristicQuantityReduction.DEVOTION,mana_colors=selected)
    symbol = re.fullmatch(
        r"(?P<color>white|blue|black|red|green|\{H\}) mana symbols in the mana costs of (?P<objects>.+)",
        value, re.IGNORECASE,
    )
    match = re.fullmatch(
        r"(?P<kind>basic land types?|card types?|colors?) among (?P<objects>.+)", value,
        re.IGNORECASE,
    )
    if symbol is not None:
        match = symbol
        reduction = CharacteristicQuantityReduction.COLORED_MANA_SYMBOLS
    elif match is not None:
        reduction = {
            "basic land type": CharacteristicQuantityReduction.DISTINCT_BASIC_LAND_TYPES,
            "basic land types": CharacteristicQuantityReduction.DISTINCT_BASIC_LAND_TYPES,
            "card type": CharacteristicQuantityReduction.DISTINCT_CARD_TYPES,
            "card types": CharacteristicQuantityReduction.DISTINCT_CARD_TYPES,
            "color": CharacteristicQuantityReduction.DISTINCT_COLORS,
            "colors": CharacteristicQuantityReduction.DISTINCT_COLORS,
        }[match.group("kind").casefold()]
    else:
        match = re.fullmatch(
            r"(?:the )?(?P<kind>greatest|highest|total) mana value (?:among|of) (?P<objects>.+)",
            value, re.IGNORECASE,
        )
        if match is None:
            return None
        reduction = (CharacteristicQuantityReduction.TOTAL_MANA_VALUE if match.group("kind").casefold() == "total"
                     else CharacteristicQuantityReduction.MAXIMUM_MANA_VALUE)
    quantity = compile_count(match.group("objects"))
    if quantity is None or quantity.schema_version != 1:
        return None
    if quantity.query is None:
        return None
    try:
        if reduction is CharacteristicQuantityReduction.DISTINCT_CARD_TYPES or (
            quantity.query.zones == ("graveyard",)
            and re.search(r"\bcards?\b", match.group("objects"), re.IGNORECASE)
        ):
            quantity = replace(quantity, query=replace(quantity.query, token=False))
        mana_colors = ()
        if symbol is not None:
            color_symbols = {"{h}": "H", "white": "W", "blue": "U", "black": "B", "red": "R", "green": "G"}
            mana_colors = (color_symbols[symbol.group("color").casefold()],)
        return replace(quantity, schema_version=2, reduction=reduction, mana_colors=mana_colors)
    except ValueError:
        return None


def additive_quantity(value: str, *, compile_value) -> CharacteristicQuantitySpec | None:
    match = re.fullmatch(r"(?P<first>(?:the )?number of .+?) plus (?P<second>(?:the )?number of .+)", value, re.IGNORECASE)
    if match is None:
        return None
    terms = tuple(public_card_quantity(compile_value(match.group(field)), match.group(field)) for field in ("first", "second"))
    if any(term is None or term.schema_version == 3 for term in terms):
        return None
    try:
        return CharacteristicQuantitySpec(
            scope=CharacteristicQuantityScope.CONTROLLER_ZONE, schema_version=3,
            reduction=CharacteristicQuantityReduction.SUM_QUANTITIES, terms=terms,
        )
    except ValueError:
        return None


def fixed_quantity_arithmetic(value: str, *, compile_value) -> CharacteristicQuantitySpec | None:
    constant = r"one|two|three|four|five|six|seven|eight|nine|ten|[0-9]+"
    prefix = re.fullmatch(rf"(?P<constant>{constant}) plus (?P<value>.+)", value, re.IGNORECASE)
    suffix = re.fullmatch(rf"(?P<value>.+) plus (?P<constant>{constant})", value, re.IGNORECASE)
    multiple = re.fullmatch(rf"(?P<multiplier>twice|(?:{constant}) times) (?P<value>.+)", value, re.IGNORECASE)
    match = prefix or suffix or multiple
    if match is None:
        return None
    quantity = public_card_quantity(compile_value(match.group("value")), match.group("value"))
    if quantity is None:
        return None
    multiplier = 1
    offset = 0
    if multiple is None:
        offset = fixed_number(match.group("constant"))
    elif multiple.group("multiplier").casefold() == "twice":
        multiplier = 2
    else:
        multiplier = fixed_number(multiple.group("multiplier").split()[0])
    try:
        version = quantity.schema_version if quantity.schema_version in {5, 7} else 2
        return replace(quantity, schema_version=version, multiplier=quantity.multiplier * multiplier,
                       offset=quantity.offset * multiplier + offset)
    except ValueError:
        return None


def public_card_quantity(quantity, source_text: str):
    """Make the card domain explicit only for new versioned value forms."""
    if quantity is not None and quantity.query is not None and quantity.query.zones == ("graveyard",) and re.search(r"\bcards?\b", source_text, re.IGNORECASE):
        return replace(quantity, schema_version=7 if quantity.schema_version == 7 else 2,
            query=replace(quantity.query, token=False))
    return quantity


def recipient_attachment_quantity(text: str):
    """Count one closed current attachment set belonging to an attached recipient."""
    match = re.fullmatch(r'(?P<objects>Equipment|Auras?|Aura and Equipment|Auras and Equipment) attached to it', text, re.I)
    if match is None:
        return None
    objects = match['objects'].casefold()
    if objects == 'equipment':
        predicate = ObjectQuerySpec(zones=('battlefield',), types_all=('artifact',), subtypes_all=('equipment',))
    elif objects in {'aura','auras'}:
        predicate = ObjectQuerySpec(zones=('battlefield',), types_all=('enchantment',), subtypes_all=('aura',))
    else:
        predicate = ObjectQuerySpec(zones=('battlefield',), types_any=('artifact','enchantment'), subtypes_any=('aura','equipment'))
    return CharacteristicQuantitySpec(scope=CharacteristicQuantityScope.ATTACHED_TO_RECIPIENT,
        query=predicate, schema_version=2)
