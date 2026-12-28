from __future__ import annotations

from . import regex_working_set as re
from dataclasses import replace
from typing import Any, Mapping

from ..ability_fragments import (
    QueryCharacteristicModifierSpec,
    QueryPowerToughnessDefinitionSpec,
    ability_fragment_to_dict,
)
from ..characteristic_fragments import (
    CHOSEN_COLOR_DEFINITION_CAPABILITY, CHOSEN_COLOR_DEFINITION_QUANTITY_VERSION, CHOSEN_COLOR_DEFINITION_TEMPLATE,
    CONTROLLER_GREEN_MANA_CAPABILITY, CONTROLLER_TURN_LIFE_LOSS_CAPABILITIES, CONTROLLER_TURN_LIFE_LOSS_MODIFIER_TEMPLATE,
    DISTINCT_LAND_NAMES_QUERY, DISTINCT_PUBLIC_NAMES_CAPABILITY,
    CharacteristicQuantityScope,
    CharacteristicQuantityReduction,
    CharacteristicQuantitySpec,
    PowerToughnessCalculation,
)
from ..keyword_abilities import (
    FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES,
    FIXED_CHARACTERISTIC_KEYWORDS,
)
from ..object_predicate import FACE_DOWN_CREATURE_QUERY_CAPABILITY, ObjectQuerySpec, PermanentStatePredicateSpec
from ..rules.source_references import SourceReferenceSpec, source_self_permanent_pattern
from ..creature_subtypes import canonical_creature_subtype
from .collection_quantity_templates import collection_quantity, fixed_quantity_arithmetic, additive_quantity, public_card_quantity, named_collection_quantity
from .noncreature_quantity_subtypes import noncreature_quantity_subtype_fields
from .descriptor_template_common import descriptor_envelope


_TRAILING_REMINDER = re.compile(r"\s+\([^()]*\)\.?$")
_SELF_QUERY_MARKER = re.compile(r" for each |as long as |, where [XY] is ", re.IGNORECASE)
_DEFINITION_QUERY_MARKER = re.compile(r" equal to ", re.IGNORECASE)
_CONTROLLER_TURN_LAND_POWER = re.compile(
    r"As long as it['’]s your turn and you control "
    r"(?P<minimum>one|two|three|four|five|six|seven|eight|nine|ten|[1-9][0-9]*) or more "
    r"(?P<lands>Plains|Islands|Swamps|Mountains|Forests), this creature gets \+X/\+0, "
    r"where X is the number of (?P=lands) you control\.?",
    re.IGNORECASE,
)
_COLOR_SYMBOLS = {
    "black": "B",
    "blue": "U",
    "green": "G",
    "red": "R",
    "white": "W",
}
_IRREGULAR_CREATURE_PLURALS = dict(
    value.split(":", 1)
    for value in (
        "aetherborn:aetherborn|allies:ally|dwarves:dwarf|elves:elf|"
        "faeries:faerie|heroes:hero|kithkin:kithkin|merfolk:merfolk|"
        "mice:mouse|myr:myr|phyrexians:phyrexian|treefolk:treefolk|"
        "wolves:wolf"
    ).split("|")
)
_CONDITION_NUMBER_WORDS = {
    "no": 0,
    "a": 1,
    "an": 1,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}


def _self_subject_pattern(source_name: str) -> str:
    source = SourceReferenceSpec(source_name).regex_pattern
    return rf"(?:{source_self_permanent_pattern()}|This token|{source})"


def _singular_creature_subtype(plural: str) -> str | None:
    value = plural.casefold()
    if value in _IRREGULAR_CREATURE_PLURALS:
        candidate = _IRREGULAR_CREATURE_PLURALS[value]
        return canonical_creature_subtype(candidate)
    if value.endswith("s") and not value.endswith("ss") and len(value) > 2:
        return canonical_creature_subtype(value[:-1])
    return None


def _fixed_condition_amount(value: str) -> int | None:
    normalized = value.strip().casefold()
    if normalized.isdigit():
        return int(normalized)
    return _CONDITION_NUMBER_WORDS.get(normalized)


_PERMANENT_CARD_TYPES = (
    "artifact",
    "battle",
    "creature",
    "enchantment",
    "land",
    "planeswalker",
)
def _definition_subtype_union(normalized, fields):
    union_parts = re.split(
        r",\s*(?:and/or\s+)?|\s+and/or\s+",
        normalized,
    )
    if len(union_parts) >= 2 and all(union_parts):
        subtypes = tuple(
            subtype
            for part in union_parts
            if (
                (subtype := canonical_creature_subtype(part)) is not None
                or (
                    subtype := _singular_creature_subtype(part)
                )
                is not None
            )
        )
        if len(subtypes) == len(union_parts) and len(set(subtypes)) == len(subtypes):
            return ObjectQuerySpec(**fields, subtypes_any=subtypes)
    return None


def _canonical_tap_quantity_query(query: ObjectQuerySpec) -> ObjectQuerySpec:
    """Preserve the legacy count encoding for an equivalent pure tap state."""
    state = query.state_predicate
    if (state is not None and state.tapped is not None
            and state == PermanentStatePredicateSpec(tapped=state.tapped)
            and query.tapped in (None, state.tapped)):
        return replace(query, tapped=state.tapped, state_predicate=None)
    return query


def _battlefield_quantity_descriptor(normalized, *, exclude_source, definition_extensions):
    from .public_state_queries import fixed_characteristic_battlefield_query_subject

    non_type = re.fullmatch(r'non(?P<kind>artifact|creature|enchantment|land) (?P<body>.+)', normalized)
    if non_type is not None:
        nested = _query_quantity_descriptor(
            non_type['body'], zone="battlefield", definition_extensions=definition_extensions,
        )
        if nested is not None and not nested[1] and not nested[0].types_all and not nested[0].types_any:
            return replace(nested[0], excluded_types=(non_type['kind'],)), exclude_source
    plural = re.sub(r'\b(artifact|battle|creature|enchantment|land|permanent|planeswalker|token)\b',
        lambda match: match[1] + 's', normalized, count=1)
    parsed = fixed_characteristic_battlefield_query_subject(plural, allow_negative_keyword=True)
    if parsed is not None and parsed[0] == 'any' and not parsed[2]:
        return _canonical_tap_quantity_query(parsed[1]), exclude_source
    return None


def _query_quantity_descriptor(
    value: str,
    *,
    zone: str,
    definition_extensions: bool = False,
) -> tuple[ObjectQuerySpec, bool] | None:
    """Parse one intentionally small public object-description vocabulary."""

    normalized = " ".join(value.strip().casefold().split())
    exclude_source = False
    if normalized.startswith("other "):
        normalized = normalized[len("other ") :]
        exclude_source = True
    elif normalized.startswith("another "):
        normalized = normalized[len("another ") :]
        exclude_source = True
    if zone == "battlefield" and not exclude_source and normalized in {"face-down creature", "face-down creatures"}:
        return ObjectQuerySpec(
            zones=("battlefield",), types_all=("creature",),
            state_predicate=PermanentStatePredicateSpec(face_down=True),
        ), False
    from .public_state_queries import _negative_supertype_fields
    negative = _negative_supertype_fields(normalized)
    if negative is not None:
        if zone != 'battlefield':
            return None
        return ObjectQuerySpec(zones=(zone,), **negative), exclude_source
    normalized = re.sub(r"\bcards?$", "", normalized).strip()
    fields: dict[str, Any] = {"zones": (zone,)}
    if normalized in {"", "card"}:
        return (ObjectQuerySpec(**fields), exclude_source)

    if zone == "battlefield" and (battlefield := _battlefield_quantity_descriptor(
        normalized, exclude_source=exclude_source, definition_extensions=definition_extensions,
    )):
        return battlefield

    type_unions = {
        "artifact and/or creature": ("artifact", "creature"),
        "artifact and/or enchantment": ("artifact", "enchantment"),
        "artifacts and/or creatures": ("artifact", "creature"),
        "artifacts and/or enchantments": ("artifact", "enchantment"),
        "creature and/or enchantment": ("creature", "enchantment"),
        "creatures and/or enchantments": ("creature", "enchantment"),
        "instant and sorcery": ("instant", "sorcery"),
    }
    if definition_extensions and normalized in type_unions:
        fields["types_any"] = type_unions[normalized]
        return (ObjectQuerySpec(**fields), exclude_source)
    if definition_extensions and normalized in {
        "noncreature, nonland",
        "noncreature nonland",
    }:
        fields["excluded_types"] = ("creature", "land")
        return (ObjectQuerySpec(**fields), exclude_source)
    if definition_extensions and normalized in {
        "nonland permanent",
        "nonland permanents",
    }:
        fields["types_any"] = _PERMANENT_CARD_TYPES
        fields["excluded_types"] = ("land",)
        return (ObjectQuerySpec(**fields), exclude_source)

    if definition_extensions:
        union = _definition_subtype_union(normalized, fields)
        if union is not None:
            return union, exclude_source

    from .receiver_union_queries import characteristic_quantity_union
    union = characteristic_quantity_union(normalized, zone=zone)
    if union is not None:
        return union, exclude_source

    singulars = {
        "artifacts": "artifact",
        "battles": "battle",
        "creatures": "creature",
        "enchantments": "enchantment",
        "lands": "land",
        "planeswalkers": "planeswalker",
        "permanents": "permanent",
        "tokens": "token",
        "auras": "aura",
        "equipment": "equipment",
        "gates": "gate",
        "deserts": "desert",
    }
    if definition_extensions:
        singulars.update(
            {
                "plains": "plains",
                "islands": "island",
                "swamps": "swamp",
                "mountains": "mountain",
                "forests": "forest",
                "artifact creatures": "artifact creature",
            }
        )
    singular = singulars.get(normalized, normalized)
    singular = re.sub(r'\btokens$', 'token', singular)
    words = singular.split()
    if words and words[0] in {'tapped','untapped'}:
        if zone!='battlefield':return None
        fields['tapped']=words.pop(0)=='tapped'
    if words and words[0] in {"basic", "legendary", "snow"}:
        supertype = words.pop(0)
        fields["supertypes_all"] = (supertype,)
    if words and words[0] in _COLOR_SYMBOLS:
        fields["colors_all"] = (_COLOR_SYMBOLS[words.pop(0)],)
    elif definition_extensions and words and words[0] == "colorless":
        fields["colorless"] = True
        words.pop(0)
    if words and words[0] in {"token", "nontoken"}:
        fields["token"] = words.pop(0) == "token"
    elif words and words[-1] == "token":
        fields["token"] = True
        words.pop()
    if not words:
        return (ObjectQuerySpec(**fields), exclude_source)

    descriptor = " ".join(words)
    descriptor = {
        "artifacts": "artifact",
        "battles": "battle",
        "creatures": "creature",
        "enchantments": "enchantment",
        "lands": "land",
        "planeswalkers": "planeswalker",
        "permanents": "permanent",
    }.get(descriptor, descriptor)
    if descriptor in _PERMANENT_CARD_TYPES or (
            definition_extensions and zone == 'graveyard' and descriptor in {'instant', 'sorcery'}):
        fields["types_all"] = (descriptor,)
        if zone == 'graveyard' and descriptor in {'instant', 'sorcery'}:
            fields['token'] = False
    elif descriptor == "permanent":
        fields["types_any"] = _PERMANENT_CARD_TYPES
    elif (subtype_fields := noncreature_quantity_subtype_fields(descriptor,
            zone=zone, definition_extensions=definition_extensions)) is not None:
        fields.update(subtype_fields)
    elif descriptor == "artifact creature":
        fields["types_all"] = ("artifact", "creature")
    else:
        subtype = canonical_creature_subtype(descriptor)
        if subtype is None:
            subtype = _singular_creature_subtype(descriptor)
        if subtype is None:
            return None
        fields["subtypes_all"] = (subtype,)
    return (ObjectQuerySpec(**fields), exclude_source)


def query_characteristic_quantity(
    value: str,
    *,
    source_name: str,
    definition_extensions: bool = False,
) -> CharacteristicQuantitySpec | None:
    text = " ".join(value.strip().rstrip(".").split())
    if re.fullmatch(r"creature cards? in all graveyards", text, re.IGNORECASE):
        return CharacteristicQuantitySpec(
            scope=CharacteristicQuantityScope.ALL_ZONES,
            query=ObjectQuerySpec(zones=("graveyard",), types_all=("creature",), token=False),
        )
    def compile_count(objects):
        return query_characteristic_quantity(objects, source_name=source_name, definition_extensions=definition_extensions)

    from .commander_cast_quantity_templates import commander_cast_quantity
    commander_count = commander_cast_quantity(text)
    if commander_count is not None:
        return commander_count
    named = named_collection_quantity(text, compile_count=compile_count)
    if named is not None:
        return named
    from .public_zone_quantities import public_zone_quantity
    zone=public_zone_quantity(text)
    if zone is not None:return zone
    if text.casefold() in {'opponent you have','opponents you have'}:
        return CharacteristicQuantitySpec(scope=CharacteristicQuantityScope.CONTROLLER_OPPONENT_COUNT,schema_version=2)
    reduced = collection_quantity(text, compile_count=compile_count)
    if reduced is not None:
        return reduced
    source = SourceReferenceSpec(source_name).regex_pattern
    total_counter = re.fullmatch(
        rf"counters? on (?:it|him|her|this (?:artifact|Aura|creature|enchantment|Equipment|land|permanent|token)|{source})", text, re.I)
    if total_counter is not None:
        return CharacteristicQuantitySpec(scope=CharacteristicQuantityScope.SOURCE_COUNTER,
            schema_version=2, reduction=CharacteristicQuantityReduction.TOTAL_COUNTERS)
    counter = re.fullmatch(
        rf"(?P<counter>[A-Za-z0-9+/-]+) counters? on "
        rf"(?:it|him|her|this (?:artifact|Aura|creature|enchantment|Equipment|land|permanent|token)|{source})",
        text,
        re.IGNORECASE,
    )
    if counter is not None:
        try:
            return CharacteristicQuantitySpec(
                scope=CharacteristicQuantityScope.SOURCE_COUNTER,
                counter_name=counter.group("counter"),
            )
        except ValueError:
            return None

    attachment = re.fullmatch(
        rf"(?P<object>Auras?|Equipment) attached to "
        rf"(?:it|him|her|this (?:creature|permanent|token)|{source})",
        text,
        re.IGNORECASE,
    )
    if attachment is not None:
        parsed = _query_quantity_descriptor(
            attachment.group("object"),
            zone="battlefield",
            definition_extensions=definition_extensions,
        )
        if parsed is None:
            return None
        query, _ = parsed
        return CharacteristicQuantitySpec(
            scope=CharacteristicQuantityScope.ATTACHED_TO_SOURCE,
            query=query,
        )

    from .receiver_union_queries import relative_characteristic_quantity_query
    relative = relative_characteristic_quantity_query(text, compile_descriptor=lambda body:
        _query_quantity_descriptor(body, zone='battlefield', definition_extensions=definition_extensions))
    if relative is not None:
        return CharacteristicQuantitySpec(
            scope=CharacteristicQuantityScope.CONTROLLER_ZONE, query=relative)

    return _parse_relative_quantity_query(definition_extensions, text, zone)


def _parse_relative_quantity_query(definition_extensions, text, zone):
    relations = (
        (
            r"(?P<objects>.+?) (?P<relation>you control|your opponents control|on the battlefield) "
            r"(?P<qualifier>(?:with|without) .+)",
            None,
            "battlefield",
        ),
        (
            r"(?P<object>.+?) you control",
            CharacteristicQuantityScope.CONTROLLER_ZONE,
            "battlefield",
        ),
        (
            r"(?P<object>.+?) (?:your opponents control|an opponent controls?)",
            CharacteristicQuantityScope.OPPONENT_ZONES,
            "battlefield",
        ),
        (
            r"(?P<object>.+?) in your opponents' graveyards",
            CharacteristicQuantityScope.OPPONENT_ZONES,
            "graveyard",
        ),
        (
            r"(?P<object>.+?) in an opponent's graveyard",
            CharacteristicQuantityScope.OPPONENT_ZONES,
            "graveyard",
        ),
        (
            r"(?P<object>.+?) in your graveyard",
            CharacteristicQuantityScope.CONTROLLER_ZONE,
            "graveyard",
        ),
        (
            r"(?P<object>cards?) in your hand",
            CharacteristicQuantityScope.CONTROLLER_ZONE,
            "hand",
        ),
        (
            r"(?P<object>.+?) on the battlefield",
            CharacteristicQuantityScope.ALL_ZONES,
            "battlefield",
        ),
    )
    if definition_extensions:
        relations = (
            *relations,
            (
                r"(?P<object>.+?) in all graveyards",
                CharacteristicQuantityScope.ALL_ZONES,
                "graveyard",
            ),
        )
    for pattern, scope, zone in relations:
        match = re.fullmatch(pattern, text, re.IGNORECASE)
        if match is None:
            continue
        if scope is None:
            scope = {
                'you control': CharacteristicQuantityScope.CONTROLLER_ZONE,
                'your opponents control': CharacteristicQuantityScope.OPPONENT_ZONES,
                'on the battlefield': CharacteristicQuantityScope.ALL_ZONES,
            }[match['relation'].casefold()]
            descriptor = match['objects'] + ' ' + match['qualifier']
        else:
            descriptor = match.group("object")
        parsed = _query_quantity_descriptor(
            descriptor,
            zone=zone,
            definition_extensions=definition_extensions,
        )
        if parsed is None:
            continue
        query, exclude_source = parsed
        return CharacteristicQuantitySpec(
            scope=scope,
            query=query,
            exclude_source=exclude_source,
            schema_version=6 if query.keywords_all or query.keywords_none else 1,
        )
    from .shared_characteristic_queries import shared_characteristic_quantity
    return shared_characteristic_quantity(text)


def query_characteristic_value(value: str, *, source_name: str) -> CharacteristicQuantitySpec | None:
    """A whole value definition, distinct from a bare object-count phrase."""
    text = " ".join(value.strip().rstrip(".").split())
    adjusted = fixed_quantity_arithmetic(text, compile_value=lambda base: query_characteristic_value(base, source_name=source_name))
    return adjusted if adjusted is not None else _unadjusted_characteristic_value(text, source_name=source_name)


def _unadjusted_characteristic_value(text: str, *, source_name: str) -> CharacteristicQuantitySpec | None:
    if text.casefold() == "the number of differently named lands you control":
        return CharacteristicQuantitySpec(
            CharacteristicQuantityScope.CONTROLLER_ZONE, query=DISTINCT_LAND_NAMES_QUERY,
            schema_version=2, reduction=CharacteristicQuantityReduction.DISTINCT_PUBLIC_NAMES,
        )
    from .public_zone_quantities import public_zone_quantity
    zone=public_zone_quantity(text)
    if zone is not None:return zone
    if text.casefold().startswith('your devotion to '):
        return query_characteristic_quantity(text,source_name=source_name,definition_extensions=True)
    added = additive_quantity(text, compile_value=lambda base: _unadjusted_characteristic_value(base, source_name=source_name))
    if added is not None:
        return added
    count = re.fullmatch(r"(?:the )?number of (?P<quantity>.+)", text, re.IGNORECASE)
    if count is not None:
        return query_characteristic_quantity(count.group("quantity"), source_name=source_name, definition_extensions=True)
    if re.match(r"(?:the )?(?:greatest|highest|total) mana value\b", text, re.IGNORECASE):
        return query_characteristic_quantity(text, source_name=source_name, definition_extensions=True)
    return None


def _combat_land_count_definition(text: str, *, subject: str) -> CharacteristicQuantitySpec | None:
    """Match the complete nonattacking and attacking clauses together."""
    match = re.fullmatch(
        rf"As long as {subject} isn['’]t attacking, its power and toughness "
        r"are each equal to the number of (?P<land>Plains|Islands|Swamps|Mountains|Forests) you control\. "
        rf"As long as {subject} is attacking, its power and toughness "
        r"are each equal to the number of (?P=land) (?:the )?defending player controls\.?",
        " ".join(text.split()), re.IGNORECASE,
    )
    if match is None:
        return None
    plural = match["land"].casefold()
    subtype = "plains" if plural == "plains" else plural[:-1]
    return CharacteristicQuantitySpec(
        scope=CharacteristicQuantityScope.COMBAT_STATE_BASIC_LAND_ZONE,
        query=ObjectQuerySpec(zones=("battlefield",), types_all=("land",), subtypes_any=(subtype,)),
        schema_version=2,
    )


def _query_definition_descriptor(fragment: QueryPowerToughnessDefinitionSpec) -> Mapping[str, Any]:
    return descriptor_envelope(
        "ability.static.query-power-toughness-definition.v1",
        "continuous",
        fragment=ability_fragment_to_dict(fragment),
    )


def _linked_opponent_definition_handler(text, *, subject):
    from ..characteristic_fragments import (
        LINKED_OPPONENT_HAND_QUERY, LINKED_OPPONENT_TAPPED_LANDS_QUERY, LINKED_OPPONENT_CREATURES_QUERY,
        LINKED_OPPONENT_NONBASIC_LANDS_QUERY, LINKED_OPPONENT_GREEN_CREATURE_CARDS_QUERY,
    )
    from ..entry_designations import (
        ENTRY_DESIGNATION_CAPABILITY, LINKED_OPPONENT_DEFINITION_TEMPLATE, LINKED_PLAYER_GRAVEYARD_DEFINITION_TEMPLATE,
    )

    prefix = re.fullmatch(rf"{subject}['’]s (?P<body>.+)", text, re.I)
    if prefix is None:
        return None
    body = prefix["body"].casefold().rstrip(".").replace("’", "'")
    if body == "power and toughness are each equal to the number of cards in the chosen player's graveyard":
        quantity = CharacteristicQuantitySpec(CharacteristicQuantityScope.LINKED_PLAYER_GRAVEYARD, schema_version=12)
        return (
            LINKED_PLAYER_GRAVEYARD_DEFINITION_TEMPLATE,
            _query_definition_descriptor(QueryPowerToughnessDefinitionSpec(quantity, True, True)),
            ("continuous.characteristics.query_power_toughness_definition", ENTRY_DESIGNATION_CAPABILITY),
        )
    definitions = {
        "power is equal to the number of tapped lands the chosen player controls": (LINKED_OPPONENT_TAPPED_LANDS_QUERY, False, 0),
        "power and toughness are each equal to 1 plus the number of creatures the chosen player controls":
            (LINKED_OPPONENT_CREATURES_QUERY, True, 1),
        "power and toughness are each equal to the number of cards in the chosen player's hand":
            (LINKED_OPPONENT_HAND_QUERY, True, 0),
        "power and toughness are each equal to the number of nonbasic lands the chosen player controls":
            (LINKED_OPPONENT_NONBASIC_LANDS_QUERY, True, 0),
        "power is equal to 1 plus the number of green creature cards in the chosen player's graveyard":
            (LINKED_OPPONENT_GREEN_CREATURE_CARDS_QUERY, False, 1),
    }
    if body not in definitions:
        return None
    query, define_toughness, offset = definitions[body]
    fragment = QueryPowerToughnessDefinitionSpec(
        quantity=CharacteristicQuantitySpec(CharacteristicQuantityScope.LINKED_OPPONENT_DEFINITION,
                                            query=query, schema_version=10, offset=offset),
        define_power=True, define_toughness=define_toughness,
    )
    return (
        LINKED_OPPONENT_DEFINITION_TEMPLATE, _query_definition_descriptor(fragment),
        ("continuous.characteristics.query_power_toughness_definition", ENTRY_DESIGNATION_CAPABILITY),
    )


def query_power_toughness_definition_handler(
    oracle_line: str,
    *,
    source_name: str,
) -> tuple[str, Mapping[str, Any], tuple[str, ...]] | None:
    """Compile one closed all-zone query-derived characteristic definition."""

    from ..characteristic_fragments import LINKED_GRAVEYARD_CHARACTERISTIC_VERSION
    from ..native_rules import native

    if native.is_linked_graveyard_count_definition(oracle_line, source_name):
        quantity = CharacteristicQuantitySpec(CharacteristicQuantityScope.LINKED_GRAVEYARD_CHARACTERISTIC_COUNT,
            schema_version=LINKED_GRAVEYARD_CHARACTERISTIC_VERSION)
        definition = QueryPowerToughnessDefinitionSpec(quantity, define_power=True, define_toughness=True)
        return ("continuous-linked-graveyard-exile-definition-v1", _query_definition_descriptor(definition),
                ("continuous.characteristics.query_power_toughness_definition", "zone.exile.linked_ability_pair"))

    if _DEFINITION_QUERY_MARKER.search(oracle_line) is None:
        return None
    text = _TRAILING_REMINDER.sub("", oracle_line.strip()).strip()
    ability_word = re.fullmatch(
        r"[A-Z][A-Za-z0-9' ]{0,80} — (?P<body>.+)", text
    )
    if ability_word is not None:
        text = ability_word.group("body").strip()
    subject = _self_subject_pattern(source_name)
    life_definition = re.fullmatch(
        rf"{subject}['’]s power and toughness are each equal to "
        r"(?P<quantity>your life total|half the highest life total among your opponents, rounded up)\.?",
        text, re.I,
    )
    if life_definition is not None:
        scope = (CharacteristicQuantityScope.DEFINING_LIFE_TOTAL
                 if life_definition["quantity"].casefold() == "your life total"
                 else CharacteristicQuantityScope.DEFINING_HALF_MAXIMUM_OPPONENT_LIFE)
        quantity = CharacteristicQuantitySpec(scope, schema_version=11)
        return (
            "continuous-query-life-power-toughness-definition-v1",
            _query_definition_descriptor(QueryPowerToughnessDefinitionSpec(
                quantity=quantity, define_power=True, define_toughness=True,
            )),
            ("continuous.characteristics.query_power_toughness_definition", "quantity_expression.current_player_value"),
        )
    if linked_definition := _linked_opponent_definition_handler(text, subject=subject):
        return linked_definition
    if definition := _chosen_color_definition(text, subject=subject):
        return definition
    if text.casefold().startswith("as long as "):
        quantity = _combat_land_count_definition(text, subject=subject)
        if quantity is None:
            return None
        return (
            "continuous-combat-state-basic-land-definition-v1",
            _query_definition_descriptor(QueryPowerToughnessDefinitionSpec(
                quantity=quantity, define_power=True, define_toughness=True,
            )),
            ("continuous.characteristics.query_power_toughness_definition",),
        )
    paired = re.fullmatch(
        rf"{subject}'s power is equal to (?P<quantity>.+?) and (?:its|his|her) toughness is equal to (?:that number|the number) plus (?P<offset>[0-9]+)\.?$",
        text, re.IGNORECASE,
    )
    match = paired or re.fullmatch(
        rf"{subject}'s (?:(?P<both>power and toughness are each)|"
        r"(?P<power>power is)|(?P<toughness>toughness is)) equal to "
        r"(?P<quantity>.+?)\.?$",
        text,
        re.IGNORECASE,
    )
    if match is None:
        return None
    quantity = query_characteristic_value(
        match.group("quantity"),
        source_name=source_name,
    )
    if quantity is None or quantity.schema_version == 6:
        return None
    if paired is not None:
        quantity = public_card_quantity(quantity, match.group("quantity"))
    fragment = QueryPowerToughnessDefinitionSpec(
        quantity=quantity,
        define_power=paired is not None or match.group("both") is not None or match.group("power") is not None,
        define_toughness=paired is not None or match.group("both") is not None or match.group("toughness") is not None,
        schema_version=2 if paired is not None else 1,
        toughness_adjustment=int(paired.group("offset")) if paired is not None else 0,
    )
    extra = ((DISTINCT_PUBLIC_NAMES_CAPABILITY,)
             if quantity.reduction is CharacteristicQuantityReduction.DISTINCT_PUBLIC_NAMES else ())
    return (
        "continuous-query-power-toughness-definition-v1",
        _query_definition_descriptor(fragment),
        ("continuous.characteristics.query_power_toughness_definition", *extra),
    )


def _chosen_color_definition(text, *, subject):
    from ..entry_designations import ENTRY_DESIGNATION_CAPABILITY

    if re.fullmatch(
        rf"{subject}['’]s power and toughness are each equal to "
        r"the number of permanents of the chosen color your opponents control\.?$",
        text, re.I,
    ) is None:
        return None
    quantity = CharacteristicQuantitySpec(
        CharacteristicQuantityScope.OPPONENT_CHOSEN_COLOR_PERMANENTS,
        schema_version=CHOSEN_COLOR_DEFINITION_QUANTITY_VERSION,
    )
    return (
        CHOSEN_COLOR_DEFINITION_TEMPLATE,
        _query_definition_descriptor(QueryPowerToughnessDefinitionSpec(quantity, True, True)),
        ("continuous.characteristics.query_power_toughness_definition",
         ENTRY_DESIGNATION_CAPABILITY, CHOSEN_COLOR_DEFINITION_CAPABILITY),
    )


def _query_characteristic_condition(
    value: str,
    *,
    source_name: str,
) -> tuple[CharacteristicQuantitySpec, int] | None:
    text = " ".join(value.strip().rstrip(".").split())
    threshold = re.fullmatch(
        r"there (?:are|is) (?P<count>one|two|three|four|five|six|seven|"
        r"eight|nine|ten|[1-9]\d*) or more (?P<quantity>.+)",
        text,
        re.IGNORECASE,
    )
    if threshold is not None:
        count = _fixed_condition_amount(threshold.group("count"))
        quantity = query_characteristic_quantity(
            threshold.group("quantity"), source_name=source_name
        )
        return (quantity, count) if quantity is not None and count else None

    controlled = re.fullmatch(
        r"you control (?P<count>a|an|one|two|three|four|five|six|seven|"
        r"eight|nine|ten|[1-9]\d*)(?: or more)? (?P<object>.+)",
        text,
        re.IGNORECASE,
    )
    if controlled is not None:
        count = _fixed_condition_amount(controlled.group("count"))
        quantity = query_characteristic_quantity(
            f"{controlled.group('object')} you control",
            source_name=source_name,
        )
        return (quantity, count) if quantity is not None and count else None
    another = re.fullmatch(
        r"you control another (?P<object>.+)", text, re.IGNORECASE
    )
    if another is not None:
        quantity = query_characteristic_quantity(
            f"other {another.group('object')} you control",
            source_name=source_name,
        )
        return (quantity, 1) if quantity is not None else None

    opponent = re.fullmatch(
        r"an opponent controls (?P<article>a|an|one) (?P<object>.+)",
        text,
        re.IGNORECASE,
    )
    if opponent is not None:
        quantity = query_characteristic_quantity(
            f"{opponent.group('object')} an opponent control",
            source_name=source_name,
        )
        return (quantity, 1) if quantity is not None else None
    opponent_graveyard = re.fullmatch(
        r"an opponent has (?P<count>one|two|three|four|five|six|seven|"
        r"eight|nine|ten|[1-9]\d*) or more cards in their graveyard",
        text,
        re.IGNORECASE,
    )
    if opponent_graveyard is not None:
        count = _fixed_condition_amount(opponent_graveyard.group("count"))
        quantity = CharacteristicQuantitySpec(
            scope=CharacteristicQuantityScope.OPPONENT_ZONES,
            query=ObjectQuerySpec(zones=("graveyard",)),
        )
        return (quantity, count) if count else None

    unspent_mana = re.fullmatch(
        r"you have (?P<count>one|two|three|four|five|six|seven|"
        r"eight|nine|ten|[1-9]\d*) or more unspent mana",
        text,
        re.IGNORECASE,
    )
    if unspent_mana is not None:
        count = _fixed_condition_amount(unspent_mana.group("count"))
        if count:
            return (
                CharacteristicQuantitySpec(
                    CharacteristicQuantityScope.CONTROLLER_UNSPENT_MANA,
                    schema_version=4,
                ),
                count,
            )

    return None


def _query_gate_is_cycle_safe(quantity: CharacteristicQuantitySpec) -> bool:
    """Return whether a new threshold grammar stays on the public layer-5 path."""

    if quantity.scope is CharacteristicQuantityScope.CONTROLLER_UNSPENT_MANA:
        return True
    return bool(
        quantity.scope
        in {
            CharacteristicQuantityScope.CONTROLLER_ZONE,
            CharacteristicQuantityScope.OPPONENT_ZONES,
            CharacteristicQuantityScope.ALL_ZONES,
        }
        and quantity.query is not None
        and quantity.query.zones in {("battlefield",), ("graveyard",)}
    )


def _fixed_characteristic_abilities(value: str | None) -> tuple[str, ...] | None:
    if value is None:
        return ()
    normalized = re.sub(r",?\s+and\s+", ",", value, flags=re.IGNORECASE)
    abilities = tuple(
        ability.strip().title()
        for ability in normalized.split(",")
        if ability.strip()
    )
    if (
        not abilities
        or len(set(abilities)) != len(abilities)
        or any(
            ability not in FIXED_CHARACTERISTIC_KEYWORDS
            for ability in abilities
        )
    ):
        return None
    return abilities


def _query_gated_self_characteristics(
    text: str,
    *,
    source_name: str,
) -> tuple[CharacteristicQuantitySpec, int, int, int, tuple[str, ...]] | None:
    """Parse new prefix or keyword-only query gates over public objects."""

    prefix = re.fullmatch(
        r"As long as (?P<condition>.+?), (?P<body>.+?)\.?$",
        text,
        re.IGNORECASE,
    )
    if prefix is not None:
        condition_text = prefix.group("condition")
        body = prefix.group("body")
    else:
        marker = text.casefold().rfind(" as long as ")
        if marker <= 0:
            return None
        condition_text = text[marker + len(" as long as ") :].rstrip(".")
        body = text[:marker]
    parsed = _query_characteristic_condition(
        condition_text,
        source_name=source_name,
    )
    if parsed is None or not _query_gate_is_cycle_safe(parsed[0]):
        return None
    quantity, minimum = parsed
    subject = _self_subject_pattern(source_name)
    power_toughness = re.fullmatch(
        rf"{subject} gets (?P<power>[+-]\d+)/(?P<toughness>[+-]\d+)"
        r"(?: and has (?P<abilities>.+))?",
        body,
        re.IGNORECASE,
    )
    if power_toughness is not None:
        abilities = _fixed_characteristic_abilities(
            power_toughness.group("abilities")
        )
        if abilities is None:
            return None
        return (
            quantity,
            minimum,
            int(power_toughness.group("power")),
            int(power_toughness.group("toughness")),
            abilities,
        )
    keyword_only = re.fullmatch(
        rf"{subject} has (?P<abilities>.+)",
        body,
        re.IGNORECASE,
    )
    if keyword_only is None:
        return None
    abilities = _fixed_characteristic_abilities(keyword_only.group("abilities"))
    if abilities is None:
        return None
    return (quantity, minimum, 0, 0, abilities)


def _self_collection_quantity(phrase, *, source_name, value_form):
    if not value_form and phrase.casefold() == "unspent green mana you have":
        return CharacteristicQuantitySpec(CharacteristicQuantityScope.CONTROLLER_GREEN_MANA, schema_version=4)
    if not value_form and phrase.casefold() == "unspent mana you have":
        return CharacteristicQuantitySpec(CharacteristicQuantityScope.CONTROLLER_UNSPENT_MANA, schema_version=4)
    if value_form and phrase.casefold().replace("’", "'") == "the amount of life you've lost this turn":
        return CharacteristicQuantitySpec(CharacteristicQuantityScope.CONTROLLER_TURN_LIFE_LOSS, schema_version=4)
    from .live_modifier_quantities import source_modifier_quantity
    current=source_modifier_quantity(phrase)
    if current is not None:return current
    if value_form:
        return query_characteristic_value(phrase,source_name=source_name)
    quantity=query_characteristic_quantity(phrase,source_name=source_name)
    if quantity is not None:return quantity
    terms=re.split(r' and each ',phrase,flags=re.IGNORECASE)
    if len(terms)==2:
        return query_characteristic_value(' plus '.join('the number of '+term for term in terms),source_name=source_name)
    return public_card_quantity(query_characteristic_quantity(phrase,source_name=source_name,definition_extensions=True),phrase)


def _self_quantity_coefficient(value):
    if value.endswith('0'):return 0
    return -1 if value.startswith('-') else 1


def _self_quantity_modifier(where, per_object, *, source_name):
    matched = where or per_object
    quantity = _self_collection_quantity(matched["quantity"], source_name=source_name, value_form=where is not None)
    # Multiple stat and fixed keyword changes need independent capability owners.
    if quantity is None or (per_object is not None and per_object.group("abilities") is not None):
        return None
    if quantity.scope in {
        CharacteristicQuantityScope.CONTROLLER_GREEN_MANA,
        CharacteristicQuantityScope.CONTROLLER_UNSPENT_MANA,
    } and (
        per_object is None or (per_object["power"], per_object["toughness"]) != ("+1", "+1")
    ):
        return None
    if quantity.scope is CharacteristicQuantityScope.CONTROLLER_TURN_LIFE_LOSS and (
        where is None or (where["power"].upper(), where["toughness"]) != ("+X", "+0")
    ):
        return None
    coefficient = _self_quantity_coefficient if where is not None else int
    return QueryCharacteristicModifierSpec(
        quantity=quantity, calculation=PowerToughnessCalculation.PER_MATCHING_OBJECT,
        power=coefficient(matched["power"]), toughness=coefficient(matched["toughness"]),
    )


def _linked_opponent_hand_modifier(oracle_line: str):
    if re.fullmatch(r"This creature gets -1/-1 for each card in the chosen player['’]s hand[.]?",
                    oracle_line.strip(), re.IGNORECASE) is None:
        return None
    from ..entry_designations import ENTRY_DESIGNATION_CAPABILITY, LINKED_OPPONENT_HAND_MODIFIER_TEMPLATE

    fragment = QueryCharacteristicModifierSpec(
        quantity=CharacteristicQuantitySpec(CharacteristicQuantityScope.LINKED_OPPONENT_HAND, schema_version=9),
        calculation=PowerToughnessCalculation.PER_MATCHING_OBJECT, power=-1, toughness=-1,
    )
    return (
        LINKED_OPPONENT_HAND_MODIFIER_TEMPLATE,
        descriptor_envelope(
            "ability.static.query-characteristic-modifier.v1",
            "continuous",
            fragment=ability_fragment_to_dict(fragment),
        ),
        ("continuous.characteristics.query_count_modifier", ENTRY_DESIGNATION_CAPABILITY),
    )


def _source_linked_exile_modifier(oracle_line: str):
    from ..characteristic_fragments import SOURCE_LINKED_EXILE_MODIFIER_TEMPLATE, SOURCE_LINKED_EXILE_QUANTITY_VERSION
    from ..linked_exile_return_model import CONDITIONAL_EXILE_CAPABILITY

    if re.fullmatch(r"This creature gets \+2/\+2 for each card exiled with it\.", oracle_line.strip(), re.I) is None:
        return None
    fragment = QueryCharacteristicModifierSpec(
        quantity=CharacteristicQuantitySpec(CharacteristicQuantityScope.SOURCE_LINKED_EXILE,
                                            schema_version=SOURCE_LINKED_EXILE_QUANTITY_VERSION),
        calculation=PowerToughnessCalculation.PER_MATCHING_OBJECT, power=2, toughness=2,
    )
    return (
        SOURCE_LINKED_EXILE_MODIFIER_TEMPLATE,
        descriptor_envelope(
            "ability.static.query-characteristic-modifier.v1",
            "continuous",
            fragment=ability_fragment_to_dict(fragment),
        ),
        ("continuous.characteristics.query_count_modifier", CONDITIONAL_EXILE_CAPABILITY),
    )


def query_self_characteristics_handler(
    oracle_line: str,
    *,
    source_name: str,
) -> tuple[str, Mapping[str, Any], tuple[str, ...]] | None:
    """Compile a closed self modifier over one public typed quantity."""

    if linked := _linked_opponent_hand_modifier(oracle_line) or _source_linked_exile_modifier(oracle_line):
        return linked
    if _SELF_QUERY_MARKER.search(oracle_line) is None:
        return None
    text = _TRAILING_REMINDER.sub("", oracle_line.strip()).strip()
    ability_word = re.fullmatch(
        r"[A-Z][A-Za-z0-9' ]{0,80} — (?P<body>.+)", text
    )
    if ability_word is not None:
        text = ability_word.group("body").strip()
    subject = _self_subject_pattern(source_name)
    where = re.fullmatch(
        rf'{subject} gets (?P<power>[+-](?:X|0))/(?P<toughness>[+-](?:X|0)), where X is (?P<quantity>.+?)\.?',
        text, re.IGNORECASE,
    )
    per_object = re.fullmatch(
        rf"{subject} gets (?P<power>[+-]\d+)/(?P<toughness>[+-]\d+) "
        r"for each (?P<quantity>.+?)(?: and has (?P<abilities>.+))?\.?$",
        text,
        re.IGNORECASE,
    )
    attacking_defender = None
    if text.casefold().startswith(("as long as ", "while ")):
        attacking_defender = re.fullmatch(
            rf"(?:As long as|While) {subject} is attacking, it gets \+X/\+0, "
            r"where X is the number of lands (?:the )?defending player controls[.]?",
            text, re.IGNORECASE,
        )
    turn_lands = _CONTROLLER_TURN_LAND_POWER.fullmatch(text)
    if turn_lands is not None:
        plural = turn_lands["lands"].casefold()
        subtype = plural if plural == "plains" else plural.removesuffix("s")
        minimum = _fixed_condition_amount(turn_lands["minimum"])
        fragment = QueryCharacteristicModifierSpec(
            quantity=CharacteristicQuantitySpec(
                CharacteristicQuantityScope.CONTROLLER_ZONE,
                query=ObjectQuerySpec(zones=("battlefield",), types_all=("land",), subtypes_all=(subtype,)),
            ),
            calculation=PowerToughnessCalculation.PER_MATCHING_OBJECT,
            power=1, toughness=0, minimum_count=minimum,
            controller_turn_only=True, schema_version=2,
        )
        abilities = ()
    elif re.fullmatch(r"This creature gets \+1/\+0 for each transformed permanent you control\.?", text, re.I):
        fragment = QueryCharacteristicModifierSpec(
            quantity=CharacteristicQuantitySpec(
                CharacteristicQuantityScope.CONTROLLER_TRANSFORMED_PERMANENTS, schema_version=4,
            ),
            calculation=PowerToughnessCalculation.PER_MATCHING_OBJECT, power=1, toughness=0,
        )
        abilities = ()
    elif attacking_defender is not None:
        quantity = CharacteristicQuantitySpec(
            scope=CharacteristicQuantityScope.ATTACKING_DEFENDER_ZONE,
            query=ObjectQuerySpec(zones=("battlefield",), types_all=("land",)),
            schema_version=2,
        )
        fragment = QueryCharacteristicModifierSpec(
            quantity=quantity, calculation=PowerToughnessCalculation.PER_MATCHING_OBJECT,
            power=1, toughness=0,
        )
        abilities = ()
    elif per_object is not None or where is not None:
        fragment = _self_quantity_modifier(where, per_object, source_name=source_name)
        if fragment is None:
            return None
        abilities: tuple[str, ...] = ()
    else:
        threshold = re.fullmatch(
            rf"{subject} gets (?P<power>[+-]\d+)/(?P<toughness>[+-]\d+)"
            r"(?: and has (?P<abilities>.+?))? as long as (?P<condition>.+?)\.?$",
            text,
            re.IGNORECASE,
        )
        if threshold is not None:
            parsed = _query_characteristic_condition(
                threshold.group("condition"), source_name=source_name
            )
            if parsed is None:
                return None
            quantity, minimum = parsed
            abilities = _fixed_characteristic_abilities(
                threshold.group("abilities")
            )
            if abilities is None:
                return None
            fixed = (
                quantity,
                minimum,
                int(threshold.group("power")),
                int(threshold.group("toughness")),
                abilities,
            )
        else:
            fixed = _query_gated_self_characteristics(
                text,
                source_name=source_name,
            )
        if fixed is None:
            return None
        abilities = fixed[4]
        if fixed[0].schema_version == 6 and abilities:
            return None
        fragment = QueryCharacteristicModifierSpec(
            quantity=fixed[0],
            calculation=PowerToughnessCalculation.FIXED_IF_THRESHOLD,
            power=fixed[2],
            toughness=fixed[3],
            minimum_count=fixed[1],
            add_abilities=abilities,
        )
    capabilities = {
        "continuous.characteristics.query_count_modifier",
        *(
            capability
            for ability in abilities
            for capability in FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES[
                ability
            ]
        ),
    }
    query = fragment.quantity.query
    if query is not None and query.state_predicate is not None and query.state_predicate.face_down is True:
        capabilities.add(FACE_DOWN_CREATURE_QUERY_CAPABILITY)
    template = "continuous-self-query-characteristics-v1"
    if fragment.quantity.scope in {
        CharacteristicQuantityScope.CONTROLLER_GREEN_MANA,
        CharacteristicQuantityScope.CONTROLLER_UNSPENT_MANA,
    }:
        capabilities.add(CONTROLLER_GREEN_MANA_CAPABILITY)
    if fragment.quantity.scope is CharacteristicQuantityScope.CONTROLLER_TURN_LIFE_LOSS:
        capabilities.update(CONTROLLER_TURN_LIFE_LOSS_CAPABILITIES)
        template = CONTROLLER_TURN_LIFE_LOSS_MODIFIER_TEMPLATE
    return (
        template,
        descriptor_envelope(
            "ability.static.query-characteristic-modifier.v1",
            "continuous",
            fragment=ability_fragment_to_dict(fragment),
        ),
        tuple(sorted(capabilities)),
    )


__all__ = [
    "query_characteristic_quantity",
    "query_characteristic_value",
    "query_power_toughness_definition_handler",
    "query_self_characteristics_handler",
]
