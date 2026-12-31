from __future__ import annotations

"""Closed public-state shells around separately compiled typed abilities."""

from . import regex_working_set as re
from typing import Any, Mapping

from ..continuous_conditions import (
    FIXED_PUBLIC_STATE_GRANTED_ABILITY_CAPABILITY_ID,
    FIXED_PUBLIC_STATE_GRANTED_ABILITY_HANDLER_ID,
    GRAVEYARD_TYPED_GRANT_CAPABILITY_ID,GRAVEYARD_QUERY_GRANT_HANDLER_ID,
    GRAVEYARD_CONDITIONAL_GRANT_HANDLER_ID,
)
from .continuous_templates import (
    _ATTACHED_QUOTED_ABILITY_SENTINELS,
    _attached_ability_capabilities,
    fixed_public_state_characteristics_handler,
    fixed_query_keyword_grant_handler,
)
from .descriptor_template_common import descriptor_envelope


def graveyard_quoted_source_parts(text):
    match=re.fullmatch(r'As long as this card is in your graveyard(?P<tail>, .+| and .+)',text,re.I)
    if match is None:return None
    tail=match['tail']
    return (tail[2:],False) if tail.startswith(', ') else ('As long as '+tail[5:],True)


def _equipment_turn_keywords(text: str, *, source_name: str):
    """Read the turn relative to the granting source, including when the wearer changes control."""
    equipped = re.fullmatch(
        r"During your turn, as long as (?P<source>.+?) is equipped, it has "
        r"(?P<keywords>[A-Za-z]+(?: [A-Za-z]+)? and [A-Za-z]+(?: [A-Za-z]+)?)\.",
        text, re.I,
    )
    if equipped is not None:
        from ..rules.source_references import SourceReferenceSpec

        subject = equipped["source"]
        if subject.casefold() != "this creature" and not (source_name and SourceReferenceSpec(source_name).matches(subject)):
            return None
        return fixed_public_state_characteristics_handler(
            f"As long as it's your turn and this creature is equipped, it has {equipped['keywords']}.",
            source_name=source_name,
        )

    pair = re.fullmatch(
        r"Equipped creature has (?P<own>[A-Za-z ]+) during your turn\. Otherwise, it has (?P<other>[A-Za-z ]+)\.",
        text, re.I,
    )
    if pair is None:
        return None
    own = fixed_public_state_characteristics_handler(
        f"During your turn, equipped creature has {pair['own']}.", source_name=source_name,
    )
    other = fixed_public_state_characteristics_handler(
        f"During turns other than yours, equipped creature has {pair['other']}.", source_name=source_name,
    )
    if own is None or other is None or own[1]["target"] != other[1]["target"] or own[1]["target"]["kind"] != "attached":
        return None
    return ("attached-turn-keywords-v1", (own[1], other[1]), tuple(sorted(set(own[2]) | set(other[2]))))


def _land_subtype_self_grants(text: str, *, source_name: str):
    """Keep each explicit self modifier paired with its own current land subtype."""
    if not text.startswith("This creature ") or not text.endswith("."):
        return None
    clauses = text[len("This creature "):-1].split(", ")
    if not 3 <= len(clauses) <= 5 or not clauses[-1].startswith("and "):
        return None
    clauses[-1] = clauses[-1][len("and "):]
    handlers = []
    required = set()
    seen = set()
    for clause in clauses:
        match = re.fullmatch(
            r"(?:gets [+-][0-9]+/[+-][0-9]+|has [a-z]+(?: [a-z]+)?) as long as you control "
            r"(?P<land>a Plains|an Island|a Swamp|a Mountain|a Forest)", clause,
        )
        if match is None or match["land"] in seen:
            return None
        seen.add(match["land"])
        compiled = fixed_public_state_characteristics_handler(
            f"This creature {clause}.", source_name=source_name,
        )
        if compiled is None or compiled[1]["target"]["kind"] != "source":
            return None
        modifier = compiled[1]["modifier"]
        if not (modifier["power"] or modifier["toughness"] or modifier["add_abilities"]):
            return None
        handlers.append(compiled[1])
        required.update(compiled[2])
    return "continuous-land-subtype-self-grants-v1", tuple(handlers), tuple(sorted(required))


def conditional_typed_keyword_handler(text: str, *, source_name: str):
    """Gate an existing complete keyword modifier without discarding fragments."""
    from .public_state_queries import fixed_public_state_parts
    from .continuous_templates import _TRAILING_REMINDER, _conditional_target, bind_conditional_subject
    from ..continuous_conditions import FixedPublicStateConditionKind
    if ", and " in text and text.count(" as long as you control ") > 1:
        if grants := _land_subtype_self_grants(text, source_name=source_name):
            return grants
    if text.casefold().startswith(("during your turn, as long as ", "equipped creature has ")):
        if equipment := _equipment_turn_keywords(_TRAILING_REMINDER.sub('', text.strip()), source_name=source_name):
            return equipment
    parts = fixed_public_state_parts(text, source_name=source_name)
    if parts is None:
        return None
    source_condition, body = parts
    body = _TRAILING_REMINDER.sub('', body.strip()).rstrip('.')
    body = bind_conditional_subject(body, source_condition)
    match = re.fullmatch(r'(?P<prefix>.+?)(?P<verb>has|have) (?P<abilities>.+)', body, re.I)
    if match is None or '"' in text:
        return None
    granted = fixed_query_keyword_grant_handler('Creatures you control have ' + match['abilities'] + '.')
    if granted is None or not granted[1]['modifier'].get('add_ability_fragments'):
        return None
    for sentinel in _ATTACHED_QUOTED_ABILITY_SENTINELS:
        compiled = _conditional_target(match['prefix'] + match['verb'] + ' ' + sentinel, source_name=source_name)
        if compiled is None:
            continue
        target, raw_modifier, body_capabilities = compiled
        modifier = dict(raw_modifier)
        if modifier['add_abilities'] != [sentinel]:
            return None
        modifier.update(granted[1]['modifier'])
        descriptor = dict(handler_id='continuous.characteristics.public-state-keywords.v1',
            schema_version=7, event='characteristics.evaluate', target=dict(target),
            modifier=modifier, source_condition=source_condition.to_dict())
        capabilities = (
            (set(body_capabilities) - _attached_ability_capabilities((sentinel,)))
            | set(granted[2]) | {'continuous.characteristics.fixed_public_state'}
        )
        if source_condition.kind is FixedPublicStateConditionKind.CONTROLLER_IS_MONARCH:
            capabilities.add('variant.monarch.designate')
        elif source_condition.kind is FixedPublicStateConditionKind.CONTROLLER_MAX_SPEED:
            capabilities.add('variant.speed.player')
        if any(leaf.fact is not None and leaf.fact.value=='source_renowned' for leaf in source_condition.leaf_conditions()):
            capabilities.add('permanent.designation.renowned')
        return 'continuous-conditional-typed-keywords-v1', descriptor, tuple(sorted(capabilities))
    return None


TURN_SOURCE_ENCHANTMENT_CREATURE_KEYWORDS_TEMPLATE = "continuous-turn-source-enchantment-creature-keywords-v1"


def turn_source_enchantment_creature_keyword_handler(text: str, *, source_name: str):
    """Apply one closed typed grant over the disjoint source and creature sets."""
    from ..rules.source_references import SourceReferenceSpec

    match = re.fullmatch(
        r"During your turn, (?P<source>.+?) and (?:other )?enchantment creatures you control "
        r"have (?P<keywords>.+)",
        text.strip(), re.I,
    )
    if match is None:
        return None
    source = match["source"]
    if source.casefold() != "this creature" and not SourceReferenceSpec(source_name).matches(source):
        return None
    keywords = match["keywords"]
    self_grant = conditional_typed_keyword_handler(
        "During your turn, this creature has " + keywords, source_name=source_name,
    )
    other_grant = conditional_typed_keyword_handler(
        "During your turn, other enchantment creatures you control have " + keywords, source_name=source_name,
    )
    if self_grant is None or other_grant is None:
        return None
    return (
        TURN_SOURCE_ENCHANTMENT_CREATURE_KEYWORDS_TEMPLATE,
        (self_grant[1], other_grant[1]),
        tuple(sorted(set(self_grant[2]) | set(other_grant[2]))),
    )


def graveyard_static_characteristics_handler(text: str, *, source_name: str):
    """CR 113.6b: explicit graveyard activity with an independent live condition."""
    match = re.fullmatch(r'As long as this card is in your graveyard and (?P<tail>.+)', text.strip(), re.I)
    if match is None:
        return None
    compiled = fixed_public_state_characteristics_handler('As long as ' + match['tail'], source_name=source_name)
    if compiled is None:
        land = re.fullmatch(r'you control (?:a|an) (?P<land>Plains|Island|Swamp|Mountain|Forest), (?P<body>.+)', match['tail'], re.I)
        if land is None:
            return None
        from .public_state_queries import fixed_characteristic_battlefield_query_subject
        from ..characteristic_fragments import CharacteristicQuantitySpec, CharacteristicQuantityScope
        from ..continuous_conditions import FixedPublicStateConditionSpec, FixedPublicStateConditionKind
        from .continuous_templates import _conditional_target
        query = fixed_characteristic_battlefield_query_subject(land['land'] + ('s' if land['land'].casefold() != 'plains' else '') + ' you control')
        body = _conditional_target(land['body'], source_name=source_name)
        if query is None or body is None:
            return None
        condition = FixedPublicStateConditionSpec(FixedPublicStateConditionKind.QUERY_COUNT_AT_LEAST, amount=1,
            quantity=CharacteristicQuantitySpec(scope=CharacteristicQuantityScope.CONTROLLER_ZONE, query=query[1]), schema_version=2)
        compiled = ('continuous-public-state-grant-v1', descriptor_envelope('continuous.characteristics.fixed-public-state.v1', 'characteristics.evaluate', source_condition=condition.to_dict(), target=body[0], modifier=body[1]), ('continuous.characteristics.fixed_public_state', *body[2]))
    if compiled is None or compiled[1]['target']['kind'] != 'fixed_query':
        return None
    if compiled[1]['modifier']['power'] or compiled[1]['modifier']['toughness']:
        return None
    descriptor = {**compiled[1], 'handler_id': 'continuous.characteristics.graveyard-public-state.v1'}
    return 'continuous-graveyard-public-state-grant-v1', descriptor, tuple(sorted({
        *compiled[2], 'continuous.ability.graveyard_static_grant',
    }))


def _conditional_quoted_ability_shell(
    oracle_line: str, *, source_name: str,
) -> tuple[str, tuple[str, Mapping[str, Any], tuple[str, ...]], str] | None:
    if oracle_line.count('"') != 2:
        return None
    start, end = oracle_line.find('"'), oracle_line.rfind('"')
    quoted = oracle_line[start + 1:end].strip()
    if not quoted or "\n" in quoted:
        return None
    from .granted_characteristic_nodes import granted_characteristic_reference_is_closed
    static_characteristic = granted_characteristic_reference_is_closed(quoted)
    graveyard = graveyard_quoted_source_parts(oracle_line)
    for sentinel in _ATTACHED_QUOTED_ABILITY_SENTINELS:
        if sentinel.casefold() in oracle_line.casefold():
            continue
        synthetic = oracle_line[:start] + sentinel + oracle_line[end + 1:]
        graveyard_synthetic=graveyard_quoted_source_parts(synthetic) if graveyard else None
        # Both forms conjoin a fixed modifier and independently granted abilities.
        synthetic = re.sub(
            r", has (?P<keywords>[^,.]+), and has " + re.escape(sentinel),
            lambda match: " and has " + match.group("keywords") + " and " + sentinel,
            synthetic, flags=re.IGNORECASE,
        )
        if graveyard_synthetic is not None and not graveyard_synthetic[1]:
            compiled = fixed_query_keyword_grant_handler(graveyard_synthetic[0])
            if compiled is not None:
                compiled=(compiled[0],{**compiled[1],'handler_id':GRAVEYARD_QUERY_GRANT_HANDLER_ID},compiled[2])
        else:
            compiled = fixed_public_state_characteristics_handler(
                graveyard_synthetic[0] if graveyard_synthetic is not None else synthetic,
                source_name=source_name, attached_permanent_subject=static_characteristic,
            )
            if compiled is not None and graveyard_synthetic is not None:
                if compiled[1]['target']['kind'] != 'fixed_query':continue
                compiled=(compiled[0],{**compiled[1],'handler_id':GRAVEYARD_CONDITIONAL_GRANT_HANDLER_ID},compiled[2])
        if compiled is None and graveyard_synthetic is None:
            from .conditional_color_grants import conditional_color_grant_shell
            compiled = conditional_color_grant_shell(synthetic, source_name=source_name)
        if compiled is not None and compiled[1]["modifier"]["add_abilities"].count(sentinel) == 1:
            return quoted, compiled, sentinel
    return None


def _conditional_subtype_grant(text: str, source_name: str):
    """Split a conditional self definition and quote across the existing layer owners."""
    if 'with base power and toughness' not in text or '"' not in text:
        return None
    from ..rules.source_references import SourceReferenceSpec
    from .fixed_characteristic_settings import fixed_characteristic_setting_handler

    match = re.fullmatch(
        r'(?:Celebration — )?(?P<condition>As long as two or more nonland permanents entered '
        r'the battlefield under your control this turn, )'
        rf'(?:This creature|{SourceReferenceSpec(source_name).regex_pattern})'
        r' is (?P<definition>a [A-Za-z]+ with base power and toughness [0-9]+/[0-9]+), '
        r'flying, and (?P<quote>"[^"]+")(?: \(He loses all other creature types\.\))?',
        text, re.I,
    )
    if match is None:
        return None
    prefix = match["condition"] + "this creature"
    setting = fixed_characteristic_setting_handler(
        prefix + " is " + match["definition"] + ".", source_name=source_name,
    )
    if setting is None or setting[1].get("source_condition") is None:
        return None
    operations = setting[1]["modifier"]["type_operations"]
    if [(op["field"], op["op"]) for op in operations] != [
        ("subtypes", "remove_types"), ("subtypes", "add_types"),
    ]:
        return None
    return setting, prefix + " has flying and " + match["quote"]


def conditional_quoted_ability_text(oracle_line: str, *, source_name: str) -> str | None:
    split = _conditional_subtype_grant(oracle_line, source_name)
    shell = _conditional_quoted_ability_shell(split[1] if split else oracle_line, source_name=source_name)
    return shell[0] if shell is not None else None


def conditional_quoted_ability_handler(
    oracle_line: str, *, source_name: str,
    fragment: Mapping[str, Any], fragment_capabilities: tuple[str, ...],
) -> tuple[str, Mapping[str, Any] | tuple[Mapping[str, Any], ...], tuple[str, ...]] | None:
    split = _conditional_subtype_grant(oracle_line, source_name)
    shell = _conditional_quoted_ability_shell(split[1] if split else oracle_line, source_name=source_name)
    if shell is None:
        return None
    _, compiled, sentinel = shell
    descriptor = dict(compiled[1])
    modifier = dict(descriptor["modifier"])
    modifier["add_abilities"] = [a for a in modifier["add_abilities"] if a != sentinel]
    modifier["add_ability_fragments"] = [dict(fragment)]
    if descriptor['handler_id'] == GRAVEYARD_QUERY_GRANT_HANDLER_ID:
        descriptor['modifier']={'add_ability_fragments':[dict(fragment)],
            **({'add_abilities':modifier['add_abilities']} if modifier['add_abilities'] else {})}
        grant_capability=GRAVEYARD_TYPED_GRANT_CAPABILITY_ID
        extra={'continuous.ability.fixed_query_grant','continuous.ability.graveyard_static_grant'}
    elif descriptor['handler_id'] == GRAVEYARD_CONDITIONAL_GRANT_HANDLER_ID:
        descriptor.update(schema_version=2,modifier=modifier)
        grant_capability=GRAVEYARD_TYPED_GRANT_CAPABILITY_ID
        extra={FIXED_PUBLIC_STATE_GRANTED_ABILITY_CAPABILITY_ID,'continuous.ability.graveyard_static_grant'}
    elif 'set_colors' in descriptor:
        from ..semantic_runtime.conditional_color_grants import CONDITIONAL_COLOR_GRANT_CAPABILITY
        descriptor['modifier'] = modifier
        grant_capability = CONDITIONAL_COLOR_GRANT_CAPABILITY
        extra={FIXED_PUBLIC_STATE_GRANTED_ABILITY_CAPABILITY_ID}
    else:
        descriptor.update(handler_id=FIXED_PUBLIC_STATE_GRANTED_ABILITY_HANDLER_ID,
            schema_version=2, modifier=modifier)
        grant_capability = FIXED_PUBLIC_STATE_GRANTED_ABILITY_CAPABILITY_ID
        extra={FIXED_PUBLIC_STATE_GRANTED_ABILITY_CAPABILITY_ID}
    capabilities = (
        set(compiled[2]) - set(_attached_ability_capabilities((sentinel,)))
    ) | set(fragment_capabilities) | {grant_capability,*extra}
    from ..continuous_conditions import FixedPublicStateFact
    raw_condition=descriptor.get('source_condition')
    if isinstance(raw_condition,Mapping) and raw_condition.get('fact')==FixedPublicStateFact.SOURCE_RENOWNED.value:
        capabilities.add('permanent.designation.renowned')
    if split:
        setting, _ = split
        if descriptor.get("source_condition") != setting[1]["source_condition"]:
            return None
        return ("continuous-conditional-subtype-grant-v1", (setting[1], descriptor),
                tuple(sorted(capabilities.union(setting[2]))))
    return "continuous-public-conditional-typed-grant-v1", descriptor, tuple(sorted(capabilities))
