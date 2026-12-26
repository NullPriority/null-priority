from __future__ import annotations

from dataclasses import replace
from . import regex_working_set as re
from .attached_transformation_templates import attached_transformation_modifier as _attached_transformation_modifier
from typing import Any, Mapping

from ..conditional_recipient_model import (
    ATTACHED_CREATURE_CONDITION_SUBJECT,
    attached_creature_another_creature_condition,
    attached_creature_no_other_creatures_condition,
)
from ..object_predicate import ObjectQuerySpec
from ..ability_fragments import (
    ConditionalKeywordSpec,
    DynamicPowerToughnessSpec,
    ability_fragment_to_dict,
    parse_protection_line,
)
from ..characteristic_fragments import (
    CharacteristicCountKind,
    PowerToughnessCalculation,
)
from ..keyword_abilities import (
    FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES,
    FIXED_CHARACTERISTIC_KEYWORDS,
    triggered_keyword_grant,
)
from ..creature_subtypes import CREATURE_SUBTYPES, canonical_creature_subtype
from .fixed_resolution_characteristic_queries import (
    fixed_resolution_characteristic_query_is_closed,
)
from .public_state_queries import (
    controlled_creature_fixed_modifier,
    fixed_characteristic_battlefield_query_subject,
    fixed_power_toughness_battlefield_query,
    fixed_public_state_parts,
)
from .query_characteristic_templates import query_characteristic_quantity
from .collection_quantity_templates import recipient_attachment_quantity
from .attached_ability_templates import (
    _ATTACHED_SUPPORTED_ABILITIES, _attached_abilities,
    _attached_granted_abilities, _attached_ability_capabilities, _toxic_ability_fragments, _fixed_query_granted_abilities,
)
from .descriptor_template_common import descriptor_envelope
from ..rules.source_references import SourceReferenceSpec
from ..continuous_conditions import (
    FIXED_PUBLIC_STATE_CHARACTERISTICS_HANDLER_ID,
    FixedPublicStateConditionKind,
)


_BASIC_LAND_TYPE_ADDITION = re.compile(
    r"^Each land is (?:a|an) "
    r"(?P<subtype>Plains|Island|Swamp|Mountain|Forest) "
    r"in addition to its other land types\.?$",
    re.IGNORECASE,
)
_ATTACHED_SUBJECT = r"(?:Enchanted creature|Equipped creature|Fortified land)"
_ATTACHED_FIXED_CHARACTERISTICS = re.compile(
    rf"^(?P<subject>{_ATTACHED_SUBJECT}) (?P<body>.+?)\.?$",
    re.IGNORECASE,
)
_ATTACHED_OBJECT_KEYWORD_GRANT = re.compile(
    r"^(?P<subject>Enchanted (?:artifact|battle|enchantment|land|permanent|planeswalker)) "
    r"(?P<body>has .+?)\.?$", re.IGNORECASE,
)
_ATTACHED_FIXED_PT = re.compile(
    r"^gets (?P<power>[+-]\d+)/(?P<toughness>[+-]\d+)"
    r"(?: and has (?P<abilities>.+))?$",
    re.IGNORECASE,
)
_ATTACHED_HAS_OR_LOSES = re.compile(
    r"^(?P<verb>has|loses) (?P<abilities>.+)$",
    re.IGNORECASE,
)
_ATTACHED_ADDED_TYPE = re.compile(
    r"^is (?:a|an) (?P<type>[A-Z][A-Za-z'-]*) "
    r"in addition to its other types$",
)

_ATTACHED_QUOTED_ABILITY_SENTINELS = (
    "Flying",
    "Reach",
    "Vigilance",
    "Haste",
)


def _fixed_query_quoted_ability_shell(
    oracle_line: str,
) -> tuple[
    str,
    tuple[str, Mapping[str, Any], tuple[str, ...]],
] | None:
    """Parse one quoted ability behind an existing public battlefield query."""

    text = _TRAILING_REMINDER.sub("", oracle_line.strip()).strip()
    if text.count('"') != 2:
        return None
    quote_start = text.find('"')
    quote_end = text.rfind('"')
    quoted = text[quote_start + 1 : quote_end].strip()
    if not quoted or "\n" in quoted:
        return None
    if text[:quote_start].casefold() == "artifact creatures you control have menace and ":
        from .qualified_block_pairs import new_blocker_pair_spec

        if text[quote_end + 1:] or new_blocker_pair_spec(quoted) is None:
            return None
        # Parse the real keyword separately. No synthetic keyword may reach the grant.
        compiled = fixed_query_keyword_grant_handler(text[:quote_start - len(" and ")])
        if compiled is None or compiled[1]["modifier"] != {"add_abilities": ["Menace"]}:
            return None
        return quoted, compiled
    for sentinel in _ATTACHED_QUOTED_ABILITY_SENTINELS:
        synthetic = text[:quote_start] + sentinel + text[quote_end + 1 :]
        compiled = fixed_query_keyword_grant_handler(synthetic)
        if compiled is None:
            continue
        modifier = compiled[1].get("modifier")
        if not isinstance(modifier, Mapping) or list(
            modifier.get("add_abilities", ())
        ) != [sentinel]:
            continue
        return quoted, compiled
    return None


def fixed_query_quoted_ability_text(oracle_line: str) -> str | None:
    """Return the sole quote when a closed live battlefield query owns it."""

    shell = _fixed_query_quoted_ability_shell(oracle_line)
    return shell[0] if shell is not None else None


def fixed_query_quoted_ability_handler(
    oracle_line: str,
    *,
    fragment: Mapping[str, Any],
    fragment_capabilities: tuple[str, ...],
) -> tuple[str, Mapping[str, Any], tuple[str, ...]] | None:
    """Grant one independently exact typed ability to a queried live set."""

    shell = _fixed_query_quoted_ability_shell(oracle_line)
    if shell is None:
        return None
    _quoted, compiled = shell
    condition = compiled[1].get("condition")
    if not isinstance(condition, Mapping):
        return None
    template = "continuous-fixed-query-granted-ability-v1"
    modifier = {"add_ability_fragments": [dict(fragment)]}
    extra = ()
    if compiled[1]["modifier"].get("add_abilities") == ["Menace"]:
        from ..rules.node_capability_shapes import BLOCKER_SHRINK_GRANT, BLOCKER_SHRINK_GRANT_TEMPLATE

        if fragment.get("kind") != "granted_triggered" or fragment["value"]["event"] != "creature.becomes_blocked_by":
            return None
        template = BLOCKER_SHRINK_GRANT_TEMPLATE
        modifier["add_abilities"] = ["Menace"]
        extra = (BLOCKER_SHRINK_GRANT, *compiled[2])
    return (
        template,
        descriptor_envelope(
            "continuous.ability.fixed-query-grant.v1",
            "characteristics.evaluate",
            condition=dict(condition),
            modifier=modifier,
        ),
        tuple(
            sorted(
                {
                    "continuous.ability.fixed_query_grant",
                    *extra,
                    *fragment_capabilities,
                    *(('state_query.commander.designation',) if condition['predicate'].get('commander') is True else ()),
                }
            )
        ),
    )
_CARD_TYPE_WORDS = frozenset(
    {
        "artifact",
        "battle",
        "creature",
        "enchantment",
        "land",
        "planeswalker",
    }
)
_TRAILING_REMINDER = re.compile(r"\s+\([^()]*\)\.?$")
_FIXED_QUERY_CHARACTERISTIC_GRANT = re.compile(
    r"^(?P<subject>.+?) gets? "
    r"(?P<power>[+-]\d+)/(?P<toughness>[+-]\d+) and ha(?:ve|s) "
    r"(?P<abilities>.+?)\.?$",
    re.IGNORECASE,
)
_FIXED_QUERY_POWER_TOUGHNESS = re.compile(
    r"^(?P<subject>.+?) gets? (?P<power>[+-]\d+)/(?P<toughness>[+-]\d+)\.?$",
    re.IGNORECASE,
)
def fixed_power_toughness_anthem_handler(
    oracle_line: str,
    *,
    source_name: str = "source",
) -> tuple[str, Mapping[str, Any], str | tuple[str, ...]] | None:
    text = _TRAILING_REMINDER.sub("", oracle_line.strip()).strip()
    from ..native_rules import native

    compound = native.native_anthem_ward_clauses(text)
    if compound is not None:
        anthem = fixed_power_toughness_anthem_handler(compound[0], source_name=source_name)
        ward = fixed_query_keyword_grant_handler(compound[1])
        if anthem is None or ward is None or anthem[1]["condition"] != ward[1]["condition"]:
            return None
        required = tuple(dict.fromkeys((
            *((anthem[2],) if isinstance(anthem[2], str) else anthem[2]), *ward[2],
        )))
        return "continuous-fixed-query-anthem-and-ward-v1", (anthem[1], ward[1]), required
    if "for each" in text.casefold():
        from .source_counter_anthems import source_counter_anthem_handler
        return source_counter_anthem_handler(text, source_name=source_name,
            compile_fixed=lambda body: fixed_power_toughness_anthem_handler(body))
    match = _FIXED_QUERY_POWER_TOUGHNESS.fullmatch(text)
    if match is None:
        return None
    subject = match.group("subject")
    if subject.casefold() == "each legendary creature you control":
        subject = "Legendary creatures you control"
        text = f"{subject} get {match['power']}/{match['toughness']}."
    parsed = fixed_power_toughness_battlefield_query(subject, text)
    if parsed is None:
        return None
    relation, predicate, exclude_source = parsed
    power = int(match.group("power"))
    toughness = int(match.group("toughness"))
    if power == 0 and toughness == 0:
        return None
    capability = "continuous.power_toughness.fixed_anthem"
    if predicate.subtypes_all == ("spacecraft",):
        if (power, toughness) != (3, 3) or relation != "source_controller" or exclude_source:
            return None
        capability = (capability, "static.anthem.spacecraft_creatures_plus_three")
    elif predicate.state_predicate is not None and predicate.state_predicate.face_down is True:
        from ..object_predicate import FACE_DOWN_CREATURE_QUERY_CAPABILITY

        capability = (capability, FACE_DOWN_CREATURE_QUERY_CAPABILITY)
    elif predicate.commander is True:
        capability = (capability, "state_query.commander.designation")
    return (
        "continuous-fixed-query-anthem-v2",
        {
            "handler_id": "continuous.anthem.fixed-query.v2",
            "schema_version": 2,
            "event": "characteristics.evaluate",
            "condition": {
                "target_controller": relation,
                "predicate": predicate.to_dict(),
                "exclude_source": exclude_source,
            },
            "modifier": {"power": power, "toughness": toughness},
        },
        capability,
    )


def fixed_query_keyword_grant_handler(
    oracle_line: str,
    *, allow_disjoint_negative: bool = False,
) -> tuple[str, Mapping[str, Any], tuple[str, ...]] | None:
    """Lower one closed live-set combat-keyword grant.

    The grammar represents fixed battlefield sets through one canonical
    ``ObjectQuerySpec`` shared with layer-7c modifiers.  Dynamic counts,
    chosen and hidden-zone sets remain residual. Keyword qualifiers are
    evaluated against current abilities. Each grant declares its trusted combat,
    damage, destruction, or targeting consumer capability.
    """

    text = _TRAILING_REMINDER.sub("", oracle_line.strip()).strip()
    match = re.fullmatch(
        # Relative 'that has/have' belongs to the subject (CR 702.1d).
        r"(?P<subject>.+?)(?<!\bthat) ha(?:ve|s) (?P<abilities>.+?)\.?",
        text,
        flags=re.IGNORECASE,
    )
    if match is None:
        return None
    subject = match["subject"]
    placement = re.fullmatch(
        r"Each (?P<other>other )?creature you control that you(?:['’]ve| have) put "
        r"one or more \+1/\+1 counters on this turn",
        subject, re.IGNORECASE,
    )
    parsed = (
        ("source_controller", ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
         bool(placement["other"]))
        if placement is not None
        else fixed_characteristic_battlefield_query_subject(
            subject, allow_negative_keyword=allow_disjoint_negative,
        )
    )
    commander = re.fullmatch(r'(?P<other>Other )?Commanders you (?P<relation>own|control)',
                             match.group('subject'), re.I)
    if commander is not None:
        parsed = ('source_owner' if commander['relation'].casefold() == 'own' else 'source_controller',
                  ObjectQuerySpec(zones=('battlefield',), commander=True), bool(commander['other']))
    from .ability_qualified_query_grants import ability_qualified_query_subject
    qualified = ability_qualified_query_subject(subject, match["abilities"])
    if qualified is not None:
        parsed, qualified_dependencies, qualified_template = qualified
    abilities_text = match.group("abilities")
    quoted_banding = re.fullmatch(r'["“]bands with other legendary creatures[.]?["”]', abilities_text, re.I)
    if quoted_banding:
        qualifier = re.fullmatch(r"(white|blue|black|red|green) legendary creatures you control", subject, re.I)
        if qualifier is None:
            return None
        from ..banding_model import LEGENDARY_BANDING_KEYWORD

        symbol = _ATTACHED_COLOR_SYMBOLS[qualifier[1].casefold()]
        parsed = ("source_controller", ObjectQuerySpec(
            zones=("battlefield",), types_all=("creature",), supertypes_all=("legendary",), colors_all=(symbol,),
        ), False)
    if parsed is None:
        return None
    relation, predicate, exclude_source = parsed

    if quoted_banding:
        granted, ward_capability = ((LEGENDARY_BANDING_KEYWORD,), ()), ()
    else:
        granted, ward_capability = _fixed_query_granted_abilities(abilities_text, relation, predicate, exclude_source)
    if granted is None:
        return None
    abilities, fragments = granted
    if any(ability.startswith("Toxic ") for ability in abilities):
        from ..native_rules import native

        if not native.is_other_controlled_rat_toxic_one_text(text):
            return None
        predicate = ObjectQuerySpec(zones=("battlefield",), subtypes_all=("rat",))
        relation, exclude_source = "source_controller", True
    negative=bool(predicate.keywords_none)
    if negative and (len(predicate.keywords_none)!=1 or fragments
            or set(predicate.keywords_none).intersection(a.casefold() for a in abilities)):
        return None
    capabilities = {
        "continuous.ability.fixed_query_keyword_grant",
        *_attached_ability_capabilities(abilities), *ward_capability,
        *(qualified_dependencies if qualified is not None else ()),
        *(('state_query.commander.designation',) if predicate.commander is True and predicate.types_all else ()),
        *(('continuous.ability.disjoint_negative_keyword_grant',) if negative else ()),
    }
    from ..rules.commander_keyword_grants import (
        COMMANDER_KEYWORD_GRANT_HANDLER, commander_permanent_query_dependencies,
    )
    capabilities.update(commander_permanent_query_dependencies(predicate.to_dict()))
    if placement is not None:
        if fragments:
            return None
        from ..semantic_runtime.counter_placement_keyword_grants import CounterPlacementKeywordGrantHandler
        placement_handler = CounterPlacementKeywordGrantHandler()
        capabilities.update(placement_handler.capability_dependencies)
    return (
        "continuous-counter-placement-keyword-grant-v1" if placement is not None else
        qualified_template if qualified is not None else
        "continuous-fixed-query-keyword-grant-v2",
        {
            "handler_id": (placement_handler.handler_id if placement is not None else
                           COMMANDER_KEYWORD_GRANT_HANDLER if commander is not None else
                           'continuous.ability.disjoint-negative-keyword-grant.v1' if negative else
                           'continuous.ability.fixed-query-protection-grant.v2' if 'Protection' in abilities
                           else "continuous.ability.fixed-query-keyword-grant.v1"),
            "schema_version": 1 if commander is not None else 2 if 'Protection' in abilities else 1,
            "event": "characteristics.evaluate",
            "condition": {
                "target_controller": relation,
                "predicate": predicate.to_dict(),
                "exclude_source": exclude_source,
            },
            "modifier": {
                "add_abilities": list(abilities),
                **(
                    {
                        "add_ability_fragments": [
                            dict(value) for value in fragments
                        ]
                    }
                    if fragments
                    else {}
                ),
            },
        },
        tuple(sorted(capabilities)),
    )


def fixed_query_characteristic_grant_handler(
    oracle_line: str,
) -> tuple[str, Mapping[str, Any], tuple[str, ...]] | None:
    """Lower one fixed query that grants P/T and represented keywords.

    Both halves must independently satisfy the existing live-set grammars and
    resolve to the same canonical query.  Compound wording therefore cannot
    widen either the layer-6 or layer-7c boundary.
    """

    text = _TRAILING_REMINDER.sub("", oracle_line.strip()).strip()
    match = _FIXED_QUERY_CHARACTERISTIC_GRANT.fullmatch(text)
    if match is None:
        return None
    subject = match.group("subject")
    anthem = fixed_power_toughness_anthem_handler(
        f"{subject} get {match.group('power')}/{match.group('toughness')}."
    )
    keywords = fixed_query_keyword_grant_handler(
        f"{subject} have {match.group('abilities')}."
    )
    if anthem is None or keywords is None:
        return None
    anthem_condition = anthem[1]["condition"]
    keyword_condition = keywords[1]["condition"]
    if anthem_condition != keyword_condition:
        return None
    return (
        "continuous-fixed-query-characteristic-grant-v1",
        {
            "handler_id": (
                'continuous.characteristics.fixed-query-protection-grant.v2'
                if keywords[1]['schema_version'] == 2 else "continuous.characteristics.fixed-query-grant.v1"
            ),
            "schema_version": keywords[1]['schema_version'],
            "event": "characteristics.evaluate",
            "condition": dict(keyword_condition),
            "modifier": {
                "add_abilities": list(
                    keywords[1]["modifier"]["add_abilities"]
                ),
                **(
                    {
                        "add_ability_fragments": [
                            dict(value)
                            for value in keywords[1]["modifier"].get(
                                "add_ability_fragments", ()
                            )
                        ]
                    }
                    if keywords[1]["modifier"].get(
                        "add_ability_fragments"
                    )
                    else {}
                ),
                "power": int(anthem[1]["modifier"]["power"]),
                "toughness": int(anthem[1]["modifier"]["toughness"]),
            },
        },
        tuple(sorted({*((anthem[2],) if isinstance(anthem[2],str) else anthem[2]), *keywords[2]})),
    )


def _self_subject_pattern(source_name: str) -> str:
    from ..rules.source_references import source_self_permanent_pattern
    source = SourceReferenceSpec(source_name).regex_pattern
    return rf"(?:{source_self_permanent_pattern()}|This token|{source})"


def conditional_self_keyword_handler(
    oracle_line: str,
    *,
    source_name: str,
) -> tuple[str, Mapping[str, Any], str] | None:
    pattern = re.compile(
        rf"^{_self_subject_pattern(source_name)} has haste as long as an "
        r"opponent has (?P<life>\d+) or less life\.?$",
        re.IGNORECASE,
    )
    match = pattern.fullmatch(oracle_line.strip())
    if match is None:
        return None
    fragment = ConditionalKeywordSpec(
        keyword="Haste",
        opponent_life_at_most=int(match.group("life")),
    )
    return (
        "continuous-self-conditional-keyword-v1",
        descriptor_envelope(
            "ability.static.conditional-keyword.v1",
            "continuous",
            fragment=ability_fragment_to_dict(fragment),
        ),
        "continuous.characteristics.conditional_keyword",
    )


def dynamic_self_power_toughness_handler(
    oracle_line: str,
    *,
    source_name: str,
) -> tuple[str, Mapping[str, Any], str] | None:
    subject = _self_subject_pattern(source_name)
    per_object = re.compile(
        rf"^{subject} gets \+1/\+1 for each (?P<object>artifact you "
        r"control|creature card in your graveyard)\.?$",
        re.IGNORECASE,
    ).fullmatch(oracle_line.strip())
    if per_object is not None:
        count_kind = (
            CharacteristicCountKind.CONTROLLER_BATTLEFIELD_ARTIFACTS
            if per_object.group("object").casefold().startswith("artifact")
            else CharacteristicCountKind.OWNER_GRAVEYARD_CREATURE_CARDS
        )
        fragment = DynamicPowerToughnessSpec(
            count_kind=count_kind,
            calculation=PowerToughnessCalculation.PER_MATCHING_OBJECT,
            power=1,
            toughness=1,
        )
    else:
        threshold = re.compile(
            rf"^{subject} gets \+2/\+2 as long as there are three or more "
            r"land cards in your graveyard\.?$",
            re.IGNORECASE,
        ).fullmatch(oracle_line.strip())
        if threshold is None:
            return None
        fragment = DynamicPowerToughnessSpec(
            count_kind=CharacteristicCountKind.OWNER_GRAVEYARD_LAND_CARDS,
            calculation=PowerToughnessCalculation.FIXED_IF_THRESHOLD,
            power=2,
            toughness=2,
            minimum_count=3,
        )
    return (
        "continuous-self-dynamic-power-toughness-v1",
        descriptor_envelope(
            "ability.static.dynamic-power-toughness.v1",
            "continuous",
            fragment=ability_fragment_to_dict(fragment),
        ),
        "continuous.characteristics.dynamic_power_toughness",
    )


_ATTACHED_COLOR_SYMBOLS = {
    "white": "W",
    "blue": "U",
    "black": "B",
    "red": "R",
    "green": "G",
}


def _attached_modifier() -> dict[str, Any]:
    return {
        "type_operations": [],
        "color_operations": [],
        "add_abilities": [],
        "remove_abilities": [],
        "remove_all_abilities": False,
        "add_rules_text": [],
        "add_ability_fragments": [],
        "power": 0,
        "toughness": 0,
        "base_power": None,
        "base_toughness": None,
        "quantity": None,
        "quantity_power": 0,
        "quantity_toughness": 0,
    }


def _grant_attached_abilities(
    modifier: dict[str, Any], value: str
) -> bool:
    granted = _attached_granted_abilities(value)
    if granted is None:
        return False
    abilities, fragments = granted
    if set(modifier["add_abilities"]).intersection(abilities):
        return False
    modifier["add_abilities"].extend(abilities)
    modifier["add_ability_fragments"].extend(fragments)
    return True


def _attached_type_values(value: str) -> tuple[str, ...] | None:
    phrase = re.sub(r"^(?:a|an)\s+", "", value.strip(), flags=re.IGNORECASE)
    whole = canonical_creature_subtype(phrase)
    if whole is not None:
        return (whole.title(),)
    values = tuple(part for part in phrase.split() if part)
    canonical = tuple(canonical_creature_subtype(part) for part in values)
    if not values or any(value is None for value in canonical):
        return None
    return tuple(str(value).title() for value in canonical)


def _add_attached_type_phrase(
    modifier: dict[str, Any],
    value: str,
    *,
    addition: bool,
) -> bool:
    phrase = re.sub(r"^(?:a|an)\s+", "", value.strip(), flags=re.IGNORECASE)
    if phrase.casefold() in {"all creature types", "every creature type"}:
        modifier["type_operations"].append(
            {
                "op": "add_types",
                "field": "subtypes",
                "values": sorted(value.title() for value in CREATURE_SUBTYPES),
            }
        )
        return True
    if phrase.casefold() == "legendary":
        modifier["type_operations"].append(
            {
                "op": "add_types",
                "field": "supertypes",
                "values": ["Legendary"],
            }
        )
        return True
    if phrase.casefold() in _CARD_TYPE_WORDS:
        modifier["type_operations"].append(
            {
                "op": "add_types" if addition else "set_types",
                "field": "card_types",
                "values": [phrase.title()],
            }
        )
        return True
    subtypes = _attached_type_values(phrase)
    if subtypes is None:
        return False
    modifier["type_operations"].append(
        {
            "op": "add_types" if addition else "set_types",
            "field": "subtypes",
            "values": list(subtypes),
        }
    )
    return True


def _attached_definition(
    modifier: dict[str, Any],
    value: str,
    *,
    addition: bool,
) -> bool:
    phrase = re.sub(r"^(?:a|an)\s+", "", value.strip(), flags=re.IGNORECASE)
    if re.search(r"\bnamed\b", phrase, re.IGNORECASE):
        return False
    colors: list[str] = []
    if phrase.casefold().startswith("colorless "):
        modifier["color_operations"].append({"op": "remove_all_colors"})
        phrase = phrase[len("colorless ") :]
    else:
        while True:
            match = re.match(
                r"^(white|blue|black|red|green)(?:\s+and)?\s+",
                phrase,
                re.IGNORECASE,
            )
            if match is None:
                break
            colors.append(_ATTACHED_COLOR_SYMBOLS[match.group(1).casefold()])
            phrase = phrase[match.end() :]
        if colors:
            modifier["color_operations"].append(
                {
                    "op": "add_colors" if addition else "set_colors",
                    "values": colors,
                }
            )
    words = phrase.split()
    card_types = [
        word.title()
        for word in words
        if word.casefold() in _CARD_TYPE_WORDS
    ]
    subtype_words = [
        word for word in words if word.casefold() not in _CARD_TYPE_WORDS
    ]
    if card_types:
        modifier["type_operations"].append(
            {
                "op": "add_types" if addition else "set_types",
                "field": "card_types",
                "values": card_types,
            }
        )
    if subtype_words and not _add_attached_type_phrase(
        modifier,
        " ".join(subtype_words),
        addition=addition,
    ):
        return False
    return bool(card_types or subtype_words)


def _attached_dynamic_modifier(
    body: str,
    *,
    source_name: str,
) -> dict[str, Any] | None:
    modifier = _attached_modifier()
    leading = re.fullmatch(
        r"has (?P<abilities>.+?)(?:,)? and (?:it )?(?P<remainder>gets .+)",
        body,
        re.IGNORECASE,
    )
    if leading is not None:
        if not _grant_attached_abilities(modifier, leading.group("abilities")):
            return None
        body = leading.group("remainder")

    fixed = re.fullmatch(
        r"gets (?P<power>[+-]\d+)/(?P<toughness>[+-]\d+) for each "
        r"(?P<quantity>.+?)(?:(?: and has (?P<abilities>.+))|"
        r"(?: and is (?P<type>.+?) in addition to its other types))?",
        body,
        re.IGNORECASE,
    )
    variable = re.fullmatch(
        r"gets (?P<power>[+-](?:X|\d+))/(?P<toughness>[+-](?:X|\d+)), "
        r"where X is the number of (?P<quantity>.+)",
        body,
        re.IGNORECASE,
    )
    if variable is None:
        variable=re.fullmatch(r'gets (?P<power>[+-](?:X|\d+))/(?P<toughness>[+-](?:X|\d+)), where X is (?P<quantity>its mana value)',body,re.I)
    match = fixed or variable
    if match is None:
        return None
    quantity_text = match.group("quantity")
    from .live_modifier_quantities import attached_object_quantity
    quantity = attached_object_quantity(quantity_text) or recipient_attachment_quantity(quantity_text)
    if re.search(
        r"(?:attached to (?:it|this creature)|\bits controller's\b|"
        r"\bof its\b|\bon it\b)",
        quantity_text,
        re.IGNORECASE,
    ) and quantity is None:
        return None
    quantity = quantity or query_characteristic_quantity(
        quantity_text,
        source_name=source_name,
        definition_extensions=True,
    )
    if quantity is None:
        return None
    if (
        quantity.exclude_source
        and re.match(r"other creatures?\b", quantity_text, re.IGNORECASE)
    ):
        quantity = replace(
            quantity,
            exclude_source=False,
            exclude_attached_object=True,
        )

    for field in ("power", "toughness"):
        raw = match.group(field).upper()
        if raw in {"+X", "-X"}:
            modifier[f"quantity_{field}"] = 1 if raw == "+X" else -1
        else:
            value = int(raw)
            if fixed is not None:
                modifier[f"quantity_{field}"] = value
            else:
                modifier[field] = value
    modifier["quantity"] = quantity.to_dict()
    abilities = match.groupdict().get("abilities")
    if abilities and not _grant_attached_abilities(modifier, abilities):
        return None
    added_type = match.groupdict().get("type")
    if added_type and not _add_attached_type_phrase(
        modifier,
        added_type,
        addition=True,
    ):
        return None
    return modifier


def _attached_compound_modifier(body: str) -> dict[str, Any] | None:
    modifier = _attached_modifier()
    pt_type = re.fullmatch(
        r"gets (?P<power>[+-]\d+)/(?P<toughness>[+-]\d+)(?:, has "
        r"(?P<abilities>.+?),)? and is (?P<type>.+?)(?: in addition to "
        r"its other types)?",
        body,
        re.IGNORECASE,
    )
    ability_type = re.fullmatch(
        r"has (?P<abilities>.+?) and is (?P<type>.+?) in addition to its other types",
        body,
        re.IGNORECASE,
    )
    legendary = re.fullmatch(
        r"is legendary, gets (?P<power>[+-]\d+)/(?P<toughness>[+-]\d+), "
        r"and has (?P<abilities>.+)",
        body,
        re.IGNORECASE,
    )
    ability_removal = re.fullmatch(
        r"(?:gets (?P<power>[+-]\d+)/(?P<toughness>[+-]\d+) and )?"
        r"(?:(?:(?:has (?P<abilities>.+?) and )?loses (?P<removed>(?!all abilities$).+))|"
        r"(?:loses (?P<all>all abilities)))",
        body,
        re.IGNORECASE,
    )
    match = pt_type or ability_type or legendary or ability_removal
    if match is None:
        return None
    values = match.groupdict()
    if values.get("power") is not None:
        modifier["power"] = int(values["power"])
        modifier["toughness"] = int(values["toughness"])
    if match is legendary:
        if not _add_attached_type_phrase(
            modifier, "legendary", addition=True
        ):
            return None
    added_type = values.get("type")
    if added_type and not _add_attached_type_phrase(
        modifier,
        added_type,
        addition=True,
    ):
        return None
    abilities = values.get("abilities")
    if abilities and not _grant_attached_abilities(modifier, abilities):
        return None
    removed = values.get("removed")
    if removed:
        parsed = _attached_abilities(removed)
        if parsed is None or _toxic_ability_fragments(parsed):
            return None
        modifier["remove_abilities"].extend(parsed)
    if values.get("all"):
        modifier["remove_all_abilities"] = True
    return modifier


def attached_fixed_characteristics_handler(
    oracle_line: str,
    *,
    source_name: str = "source",
) -> tuple[str, Mapping[str, Any], tuple[str, ...]] | None:
    """Lower one closed attached-object characteristic sentence.

    Conditions, open target-relative quantities, declaration rules and
    unrepresented mechanics remain residual.
    """

    from .attached_protection_exceptions import attached_protection_exception_handler
    special=attached_protection_exception_handler(oracle_line,source_name=source_name)
    if special is not None:return special
    text = _TRAILING_REMINDER.sub("", oracle_line.strip()).strip()
    if re.fullmatch(
        r"Equipped creature has base power and toughness X/X, where X is your life total\.?",
        text, re.I,
    ):
        from ..semantic_runtime.attached_continuous import EQUIPPED_CONTROLLER_LIFE_BASE_QUANTITY

        modifier = _attached_modifier()
        modifier["quantity"] = EQUIPPED_CONTROLLER_LIFE_BASE_QUANTITY.to_dict()
        modifier["base_stats_from_quantity"] = True
        return _attached_characteristics_descriptor(["creature"], modifier)
    if re.fullmatch(
        r"Equipped permanent isn['’]t a planeswalker and is a creature in addition to its other types\.?",
        text,
        re.I,
    ):
        return _equipped_creature_type_modifier()
    if re.fullmatch(
        r"Equipped creature gets \+X/\+X, where X is the greatest mana value among your commanders\.?",
        text, re.I,
    ):
        from ..characteristic_fragments import (
            CharacteristicQuantityReduction, CharacteristicQuantityScope, CharacteristicQuantitySpec,
        )

        quantity = CharacteristicQuantitySpec(
            CharacteristicQuantityScope.OWNED_COMMANDERS, schema_version=4,
            reduction=CharacteristicQuantityReduction.MAXIMUM_MANA_VALUE,
        )
        modifier = _attached_modifier()
        modifier.update(quantity=quantity.to_dict(), quantity_power=1, quantity_toughness=1)
        return _attached_characteristics_descriptor(["creature"], modifier)
    match = _ATTACHED_FIXED_CHARACTERISTICS.fullmatch(text)
    object_keyword = _ATTACHED_OBJECT_KEYWORD_GRANT.fullmatch(text) if match is None else None
    if object_keyword is not None:match=object_keyword
    if match is None:
        return None
    subject_types_all = (
        ["land"]
        if match.group("subject").casefold() == "fortified land"
        else ["creature"]
    )
    if object_keyword is not None:
        kind=match.group('subject').casefold().split()[-1]
        subject_types_all=[] if kind=='permanent' else [kind]
    body = match.group("body")
    modifier = (
        _attached_dynamic_modifier(body, source_name=source_name)
        or _attached_transformation_modifier(
            body, modifier=_attached_modifier(),
            apply_definition=_attached_definition, grant_abilities=_grant_attached_abilities,
        )
        or _attached_compound_modifier(body)
    )
    if modifier is None:
        modifier = _attached_modifier()

    pt_match = _ATTACHED_FIXED_PT.fullmatch(body)
    ability_match = _ATTACHED_HAS_OR_LOSES.fullmatch(body)
    type_match = _ATTACHED_ADDED_TYPE.fullmatch(body)
    if any(
        (
            modifier["type_operations"],
            modifier["color_operations"],
            modifier["add_abilities"],
            modifier["remove_abilities"],
            modifier["remove_all_abilities"],
            modifier["power"],
            modifier["toughness"],
            modifier["base_power"] is not None,
            modifier["quantity"] is not None,
        )
    ):
        pass
    elif pt_match is not None:
        modifier["power"] = int(pt_match.group("power"))
        modifier["toughness"] = int(pt_match.group("toughness"))
        if pt_match.group("abilities"):
            if not _grant_attached_abilities(
                modifier, pt_match.group("abilities")
            ):
                return None
    elif ability_match is not None:
        parsed = _attached_abilities(ability_match.group("abilities"))
        if ability_match.group("verb").casefold() == "has":
            if not _grant_attached_abilities(
                modifier, ability_match.group("abilities")
            ):
                return None
        else:
            if parsed is None:
                return None
            if _toxic_ability_fragments(parsed):
                # Removing a typed granted/printed ability requires a closed
                # fragment-removal descriptor, which this handler does not yet
                # own. Do not leave the executable fragment behind.
                return None
            modifier["remove_abilities"].extend(parsed)
    elif type_match is not None:
        if not _add_attached_type_phrase(
            modifier,
            type_match.group("type"),
            addition=True,
        ):
            return None
    else:
        return None

    if not (
        modifier["type_operations"]
        or modifier["color_operations"]
        or modifier["add_abilities"]
        or modifier["remove_abilities"]
        or modifier["remove_all_abilities"]
        or modifier["add_ability_fragments"]
        or modifier["power"]
        or modifier["toughness"]
        or modifier["base_power"] is not None
        or modifier["quantity"] is not None
    ):
        return None
    return _attached_characteristics_descriptor(subject_types_all, modifier)


def _equipped_creature_type_modifier():
    modifier = _attached_modifier()
    modifier["type_operations"] = [
        {"op": "add_types", "field": "card_types", "values": ["Creature"]},
        {"op": "remove_planeswalker_card_type"},
    ]
    modifier["default_creature_stats"] = True
    return _attached_characteristics_descriptor([], modifier)


def _attached_characteristics_descriptor(subject_types_all, modifier):
    from ..semantic_runtime.attached_continuous import ATTACHED_NAME_SETTING_CAPABILITY, AttachedFixedCharacteristicsHandler

    descriptor = (
        "continuous-attached-fixed-characteristics-v1",
        descriptor_envelope(
            "continuous.attached.fixed-characteristics.v1",
            "characteristics.evaluate",
            condition={
                "relation": "source_attached_object",
                "types_all": subject_types_all,
            },
            modifier={
                **modifier,
            },
        ),
        tuple(
            sorted(
                {
                    "continuous.attached.fixed_characteristics",
                    *((ATTACHED_NAME_SETTING_CAPABILITY,) if "set_name" in modifier else ()),
                    *_attached_ability_capabilities(
                        (
                            *modifier["add_abilities"],
                            *modifier["remove_abilities"],
                        )
                    ),
                }
            )
        ),
    )
    if "set_name" in modifier:
        from ..semantic_runtime.context import SemanticNodeError

        try:
            AttachedFixedCharacteristicsHandler().validate(descriptor[1])
        except SemanticNodeError:
            return None
    return descriptor


def _attached_quoted_ability_shell(
    oracle_line: str,
    *,
    source_name: str,
) -> tuple[
    str,
    tuple[str, Mapping[str, Any], tuple[str, ...]],
    str,
] | None:
    """Parse one quoted ability without widening the outer attachment grammar."""

    text = _TRAILING_REMINDER.sub("", oracle_line.strip()).strip()
    if text.count('"') != 2:
        return None
    quote_start = text.find('"')
    quote_end = text.rfind('"')
    quoted = text[quote_start + 1 : quote_end].strip()
    suffix = text[quote_end + 1 :]
    separator = ""
    if quoted.endswith(",") and re.match(r"\s+and\b", suffix):
        # Oracle's quoted list separator belongs to the outer sentence.
        # The complete synthetic shell and independent child still validate.
        quoted = quoted[:-1].rstrip()
        separator = ","
    if (
        not quoted
        or "\n" in quoted
        or not text[:quote_start].casefold().startswith(
            ("enchanted artifact ", "enchanted battle ", "enchanted creature ",
             "enchanted enchantment ", "enchanted land ", "enchanted permanent ",
             "enchanted planeswalker ", "equipped creature ")
        )
    ):
        return None
    lowered = text.casefold()
    for sentinel in _ATTACHED_QUOTED_ABILITY_SENTINELS:
        if sentinel.casefold() in lowered:
            continue
        synthetic = (
            text[:quote_start]
            + sentinel
            + separator
            + suffix
        )
        if synthetic.casefold().startswith("enchanted land "):
            synthetic = "Fortified land " + synthetic[len("Enchanted land "):]
        compiled = attached_fixed_characteristics_handler(
            synthetic,
            source_name=source_name,
        )
        if compiled is None:
            continue
        modifier = compiled[1].get("modifier")
        if not isinstance(modifier, Mapping) or list(
            modifier.get("add_abilities", ())
        ).count(sentinel) != 1:
            continue
        return quoted, compiled, sentinel
    return None


def attached_quoted_ability_text(
    oracle_line: str,
    *,
    source_name: str = "source",
) -> str | None:
    """Return the sole quoted ability when the existing outer owner accepts it."""

    shell = _attached_quoted_ability_shell(
        oracle_line,
        source_name=source_name,
    )
    return shell[0] if shell is not None else None


def attached_quoted_ability_handler(
    oracle_line: str,
    *,
    fragment: Mapping[str, Any],
    fragment_capabilities: tuple[str, ...],
    source_name: str = "source",
) -> tuple[str, Mapping[str, Any], tuple[str, ...]] | None:
    """Add one separately compiled typed ability to an accepted outer shell."""

    shell = _attached_quoted_ability_shell(
        oracle_line,
        source_name=source_name,
    )
    if shell is None:
        return None
    _quoted, compiled, sentinel = shell
    _template_id, raw_handler, raw_capabilities = compiled
    handler = dict(raw_handler)
    modifier = {
        key: list(value) if isinstance(value, list) else value
        for key, value in dict(handler["modifier"]).items()
    }
    modifier["add_abilities"].remove(sentinel)
    modifier["add_ability_fragments"].append(dict(fragment))
    handler["modifier"] = modifier
    sentinel_capabilities = _attached_ability_capabilities((sentinel,))
    return (
        "continuous-attached-fixed-characteristics-granted-ability-v1",
        handler,
        tuple(
            sorted(
                {
                    *(
                        capability
                        for capability in raw_capabilities
                        if capability not in sentinel_capabilities
                    ),
                    *fragment_capabilities,
                }
            )
        ),
    )


def _conditional_self_target(
    body: str,
    *,
    source_name: str,
) -> tuple[Mapping[str, Any], Mapping[str, Any], tuple[str, ...]] | None:
    """Compile the normalized source-only characteristic body."""

    normalized = body
    subject = _self_subject_pattern(source_name)
    subject = rf"(?:{subject}|This artifact|This enchantment|This land|This planeswalker)"
    self_pt = re.fullmatch(
        rf"{subject} gets (?P<power>[+-]\d+)/(?P<toughness>[+-]\d+)"
        r"(?: and has (?P<abilities>.+))?\.?",
        normalized,
        re.IGNORECASE,
    )
    self_keyword = re.fullmatch(
        rf"{subject} has (?P<abilities>.+?)\.?",
        normalized,
        re.IGNORECASE,
    )
    if self_pt is not None or self_keyword is not None:
        abilities_text = (
            self_pt.group("abilities")
            if self_pt is not None
            else self_keyword.group("abilities")
        )
        abilities: tuple[str, ...] = ()
        capabilities: set[str] = set()
        if abilities_text:
            normalized_abilities = re.sub(
                r",?\s+and\s+",
                ",",
                abilities_text.strip(),
                flags=re.IGNORECASE,
            )
            abilities = tuple(
                value.strip().title()
                for value in normalized_abilities.rstrip(".").split(",")
                if value.strip()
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
            capabilities.update(
                capability
                for ability in abilities
                for capability in FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES[
                    ability
                ]
            )
            capabilities.add(
                "continuous.ability.fixed_query_keyword_grant"
            )
        power = int(self_pt.group("power")) if self_pt is not None else 0
        toughness = (
            int(self_pt.group("toughness")) if self_pt is not None else 0
        )
        if power or toughness:
            capabilities.add("continuous.power_toughness.fixed_anthem")
        return (
            {
                "kind": "source",
                "target_controller": None,
                "predicate": None,
                "exclude_source": False,
                "types_all": [],
            },
            {
                "add_abilities": list(abilities),
                "power": power,
                "toughness": toughness,
            },
            tuple(sorted(capabilities)),
        )

    return None


def _fixed_additive_modifier_body(body: str) -> str:
    """Discard additive prose only around a complete fixed modifier body."""

    additive = re.fullmatch(
        r"(?P<subject>.+?) (?:also )?(?P<verb>gets?) "
        r"(?:an additional )?(?P<bonus>[+-]\d+/[+-]\d+)"
        r"(?P<tail>(?: and (?:has|have) .+?)?\.?)",
        body,
        re.IGNORECASE,
    )
    if additive is not None:
        return (
            f"{additive['subject']} {additive['verb']} "
            f"{additive['bonus']}{additive['tail']}"
        )
    return body


def bind_conditional_subject(body,source_condition,*,attached_permanent_subject=False):
    """Bind a leading pronoun through its already parsed public condition."""
    source_placement = any(
        leaf.history_query is not None and leaf.history_query.source_only
        for leaf in source_condition.leaf_conditions()
    )
    pronoun = r"^(?:it|he|she)\b" if source_placement else r"^it\b"
    if not re.match(pronoun, body, re.I):
        return body
    attached=next((leaf for leaf in source_condition.leaf_conditions()
        if leaf.kind is FixedPublicStateConditionKind.ATTACHED_MATCHES_QUERY),None)
    if attached is None:subject='This creature'
    else:
        assert attached.predicate is not None
        subject=('Enchanted land' if 'land' in attached.predicate.types_all else
            'Enchanted permanent' if attached_permanent_subject and 'creature' not in attached.predicate.types_all else 'Enchanted creature')
    return re.sub(pronoun, subject, body, count=1, flags=re.I)


def _conditional_target(
    body: str,
    *,
    source_name: str,
) -> tuple[Mapping[str, Any], Mapping[str, Any], tuple[str, ...]] | None:
    """Compile one fixed characteristic body without its state condition."""

    normalized = _fixed_additive_modifier_body(
        _TRAILING_REMINDER.sub("", body.strip()).strip()
    )
    source = _conditional_self_target(normalized, source_name=source_name)
    if source is not None:
        return source

    for compiler in (
        fixed_query_characteristic_grant_handler,
        fixed_query_keyword_grant_handler,
        fixed_power_toughness_anthem_handler,
    ):
        compiled = compiler(normalized)
        if compiled is None:
            continue
        descriptor = compiled[1]
        condition = descriptor["condition"]
        modifier = descriptor["modifier"]
        if modifier.get("add_ability_fragments"):
            continue
        return (
            {
                "kind": "fixed_query",
                "target_controller": condition["target_controller"],
                "predicate": condition["predicate"],
                "exclude_source": condition["exclude_source"],
                "types_all": [],
            },
            {
                "add_abilities": list(
                    modifier.get("add_abilities", [])
                ),
                "power": int(modifier.get("power", 0)),
                "toughness": int(modifier.get("toughness", 0)),
            },
            (
                (compiled[2],)
                if isinstance(compiled[2], str)
                else tuple(compiled[2])
            ),
        )

    attached = attached_fixed_characteristics_handler(normalized)
    if attached is None:
        return None
    condition = attached[1]["condition"]
    modifier = attached[1]["modifier"]
    if any(
        modifier[field]
        for field in (
            "type_operations",
            "color_operations",
            "remove_abilities",
            "remove_all_abilities",
            "add_rules_text",
            "add_ability_fragments",
            "base_power",
            "base_toughness",
            "quantity",
            "quantity_power",
            "quantity_toughness",
        )
    ):
        return None
    return (
        {
            "kind": "attached",
            "target_controller": None,
            "predicate": None,
            "exclude_source": False,
            "types_all": list(condition["types_all"]),
        },
        {
            "add_abilities": list(modifier["add_abilities"]),
            "power": int(modifier["power"]),
            "toughness": int(modifier["toughness"]),
        },
        tuple(attached[2]),
    )


def fixed_public_state_characteristics_handler(
    oracle_line: str,
    *,
    source_name: str,
    attached_permanent_subject: bool = False,
) -> tuple[str, Mapping[str, Any], tuple[str, ...]] | None:
    """Lower fixed characteristics gated by closed public state or queries.

    Dynamic quantities, open comparisons, quoted abilities, characteristic
    changes, and ability-presence predicates remain residual. Both represented
    layers use one target and source condition.
    """

    material = " ".join(oracle_line.casefold().replace("\u2019", "'").split())
    attached_creature = re.fullmatch(
        r"enchanted creature has (?P<kw>intimidate) as long as its controller controls no other creatures\.?"
        r"(?: \(it can't be blocked except by artifact creatures and/or creatures that share a color with it\.\))?"
        r"|enchanted creature has (?P<shroud>shroud) as long as its controller controls another creature\.?"
        r"(?: \(it can't be the target of spells or abilities\.\))?",
        material,
    )
    parsed = (
        (
            (attached_creature_another_creature_condition(), "Enchanted creature has shroud.")
            if attached_creature["shroud"]
            else (attached_creature_no_other_creatures_condition(), "Enchanted creature has intimidate.")
        )
        if attached_creature
        else fixed_public_state_parts(oracle_line, source_name=source_name)
    )
    if parsed is None:
        return None
    source_condition, body = parsed
    body=bind_conditional_subject(body,source_condition,attached_permanent_subject=attached_permanent_subject)
    compiled = _conditional_target(body, source_name=source_name)
    if compiled is None:
        return None
    target, modifier, body_capabilities = compiled
    from ..initiative_model import dungeon_condition_dependencies
    condition_capabilities = (
        ("variant.monarch.designate",)
        if source_condition.kind
        is FixedPublicStateConditionKind.CONTROLLER_IS_MONARCH
        else ('variant.speed.player',) if source_condition.kind is FixedPublicStateConditionKind.CONTROLLER_MAX_SPEED else ()
    )
    if any(leaf.fact is not None and leaf.fact.value == "controller_unlocked_room_doors"
           for leaf in source_condition.leaf_conditions()):
        from ..shared_type_doors import ROOM_UNLOCKED_COUNT_CAPABILITY

        condition_capabilities = (*condition_capabilities, ROOM_UNLOCKED_COUNT_CAPABILITY)
    if any(leaf.fact is not None and leaf.fact.value == 'source_renowned' for leaf in source_condition.leaf_conditions()):
        condition_capabilities = (*condition_capabilities,'permanent.designation.renowned')
    return (
        "continuous-fixed-public-state-characteristics-v1",
        {
            "handler_id": FIXED_PUBLIC_STATE_CHARACTERISTICS_HANDLER_ID,
            "schema_version": 1,
            "event": "characteristics.evaluate",
            "source_condition": source_condition.to_dict(),
            "target": dict(target),
            "modifier": dict(modifier),
            **({"condition_subject": ATTACHED_CREATURE_CONDITION_SUBJECT} if attached_creature else {}),
        },
        tuple(
            sorted(
                {
                    "continuous.characteristics.fixed_public_state",
                    *condition_capabilities,
                    *dungeon_condition_dependencies(source_condition),
                    *body_capabilities,
                }
            )
        ),
    )


def controlled_creature_until_end_of_turn_effect(
    oracle_line: str,
) -> tuple[str, tuple[Mapping[str, Any], ...], tuple[str, ...]] | None:
    parsed = controlled_creature_fixed_modifier(
        oracle_line, until_end_of_turn=True
    )
    if parsed is None:
        return None
    predicate, power, toughness, exclude_source = parsed
    predicate_fields = {
        **predicate.to_dict(),
        "controller": "$controller",
    }
    if exclude_source:
        predicate_fields["exclude_ref"] = "$source"
    return (
        "modify-controlled-creatures-fixed-stats-eot-v1",
        (
            {
                "op": "modify_all_matching_permanents_until_end_of_turn",
                "predicate": ObjectQuerySpec.from_dict(
                    predicate_fields
                ).to_dict(),
                "power": power,
                "toughness": toughness,
            },
        ),
        ("cr-611-continuous-effects",),
    )


def controlled_characteristic_until_end_of_turn_effect(
    oracle_line: str,
) -> tuple[str, tuple[Mapping[str, Any], ...], tuple[str, ...]] | None:
    """Lower one fixed, resolution-locked controlled characteristic set."""

    existing = controlled_creature_until_end_of_turn_effect(oracle_line)
    if existing is not None:
        return existing
    text = _TRAILING_REMINDER.sub("", oracle_line.strip()).strip()
    prefix = re.fullmatch(
        r"Until end of turn, (?P<body>.+?)\.?",
        text,
        flags=re.IGNORECASE,
    )
    suffix = re.fullmatch(
        r"(?P<body>.+?) until end of turn\.?",
        text,
        flags=re.IGNORECASE,
    )
    match = prefix or suffix
    if match is None:
        return None
    body = match.group("body").rstrip(".")
    existing = controlled_creature_until_end_of_turn_effect(
        f"{body} until end of turn."
    )
    if existing is not None:
        return existing
    from ..native_rules import native as _native_rules_mod
    TemporaryInteractionCompiler = _native_rules_mod.TemporaryInteractionCompiler

    if TemporaryInteractionCompiler.controlled_treefolk_and_forests_indestructible_text(body):
        from .fixed_resolution_characteristic_queries import CONTROLLED_TREEFOLK_AND_FORESTS_QUERY

        effect = {"op": "modify_all_matching_permanents_until_end_of_turn",
                  "predicate": CONTROLLED_TREEFOLK_AND_FORESTS_QUERY.to_dict(),
                  "power": 0, "toughness": 0, "keywords": ["Indestructible"]}
        return ("modify-controlled-treefolk-and-forests-indestructible-eot-v1", (effect,),
                ("cr-611-continuous-effects", "indestructible"))
    protection = re.fullmatch(
        r"creatures you control gain (?P<keywords>.+?),? and protection from each color",
        body,
        flags=re.IGNORECASE,
    )
    if protection is not None:
        body = f"Creatures you control gain {protection['keywords']}"
    normalized = re.sub(
        r"\bgain\b",
        "have",
        body,
        count=1,
        flags=re.IGNORECASE,
    )
    lowered = fixed_query_characteristic_grant_handler(normalized)
    if lowered is None:
        lowered = fixed_query_keyword_grant_handler(normalized)
    if lowered is None:
        return None
    _template_id, descriptor, _capabilities = lowered
    condition = descriptor["condition"]
    if condition["target_controller"] != "source_controller":
        return None
    predicate = ObjectQuerySpec.from_dict(
        {
            **condition["predicate"],
            "controller": "$controller",
            **(
                {"exclude_ref": "$source"}
                if condition["exclude_source"]
                else {}
            ),
        }
    )
    if not fixed_resolution_characteristic_query_is_closed(
        predicate,
        target_schema=None,
    ):
        return None
    modifier = descriptor["modifier"]
    if modifier.get("add_ability_fragments"):
        # This legacy resolution-set codec carries ordinary keyword labels only.
        # A typed quality or trigger must not be silently discarded here.
        return None
    keywords = tuple(modifier["add_abilities"])
    mechanics = tuple(
        sorted(
            {
                "cr-611-continuous-effects",
                *(keyword.casefold() for keyword in keywords),
                *(("protection",) if protection is not None else ()),
            }
        )
    )
    if protection is not None:
        from ..rules.fixed_resolution_characteristic_shapes import EACH_COLOR_PROTECTION_FIELD
    return (
        "modify-controlled-fixed-characteristics-eot-v2",
        (
            {
                "op": "modify_all_matching_permanents_until_end_of_turn",
                "predicate": predicate.to_dict(),
                "power": int(modifier.get("power", 0)),
                "toughness": int(modifier.get("toughness", 0)),
                "keywords": list(keywords),
                **({EACH_COLOR_PROTECTION_FIELD: True} if protection is not None else {}),
            },
        ),
        mechanics,
    )


def basic_land_type_addition_handler(
    oracle_line: str,
) -> tuple[str, Mapping[str, Any], str] | None:
    """Lower the exact CR 305.7 additive basic-land-type wording.

    This intentionally recognizes only the closed, nonconditional wording.
    Type-setting effects and restricted object sets require different layer-4
    contracts and remain residual rather than being approximated here.
    """

    match = _BASIC_LAND_TYPE_ADDITION.fullmatch(oracle_line.strip())
    if match is None:
        return None
    subtype = match.group("subtype").casefold()
    return (
        "continuous-add-basic-land-type-all-lands-v1",
        descriptor_envelope(
            "continuous.basic_land_type.add_all_lands.v1",
            "characteristics.evaluate",
            condition={"target_types_all": ["land"]},
            modifier={"basic_land_type": subtype},
        ),
        "continuous.basic_land_type.add_all_lands",
    )
