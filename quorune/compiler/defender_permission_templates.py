from __future__ import annotations

"""Defender-only static grants through existing layer-six query owners."""

from . import regex_working_set as re
from ..ability_fragments import ability_fragment_to_dict
from ..defender_permission import (
    DefenderAttackPermission, DEFENDER_PERMISSION_CAPABILITY,
    DEFENDER_PERMISSION_HANDLER, CONDITIONAL_DEFENDER_PERMISSION_HANDLER,
    DEFENDER_RULE_VERSION,
    DEFENDER_TEMPORARY_MECHANIC, DEFENDER_TEMPORARY_OPERATION,
    DEFENDER_DECLARATION_CAPABILITY, DEFENDER_DECLARATION_EVENT, DEFENDER_DECLARATION_HANDLER,
    DEFENDER_ATTACHMENT_CAPABILITIES, DEFENDER_ATTACHMENT_HANDLER, DefenderAttachmentScope,
)
from ..declaration_costs import normalized_oracle_line
from .continuous_templates import (
    fixed_query_keyword_grant_handler, attached_fixed_characteristics_handler,
    fixed_public_state_characteristics_handler,
)
from .descriptor_template_common import descriptor_envelope
from .fixed_resolution_characteristics import _subject
from .fixed_target_effect_sequences import _keyword_list

_PERMISSION = re.compile(r"can attack as though (?:it|they) didn't have defender", re.IGNORECASE)
_SPLIT_TEMPORARY_PERMISSION = re.compile(
    r"(?P<subject>.+?) gets (?P<power>[+-]\d+)/(?P<toughness>[+-]\d+) and gains "
    r"(?P<keywords>[^.]+?) until end of turn\. It can attack this turn as though "
    r"it didn't have defender\.?",
    re.IGNORECASE,
)


def static_defender_permission_handler(text: str, *, source_name: str):
    normalized = normalized_oracle_line(text, card_name=source_name)
    attachment = attachment_defender_permission_handler(normalized)
    if attachment is not None:
        return attachment
    late = declaration_defender_permission_handler(text, source_name=source_name)
    if late is not None:
        return late
    fragment = ability_fragment_to_dict(DefenderAttackPermission())
    if normalized == "this creature can attack as though it didn't have defender.":
        return ('static-defender-attack-permission-v1', descriptor_envelope(
            DEFENDER_PERMISSION_HANDLER,
            'continuous',
            fragment=fragment,
        ), (DEFENDER_PERMISSION_CAPABILITY,))
    if 'until end' in text.casefold() or len(_PERMISSION.findall(text)) != 1:
        return None
    # Existing fixed keyword grammar determines subject, condition and any
    # fixed P/T prefix. Replace only its sentinel grant with the typed fact.
    synthetic = _PERMISSION.sub('has vigilance', text)
    synthetic = re.sub(r', it has vigilance', ', this creature has vigilance', synthetic, flags=re.I)
    synthetic = re.sub(r'and has ([^.]+?) and has vigilance', r'and has \1 and vigilance', synthetic, flags=re.I)
    synthetic = re.sub(r'has ([^.]+?) and has vigilance', r'has \1 and vigilance', synthetic, flags=re.I)
    compiled = fixed_public_state_characteristics_handler(synthetic, source_name=source_name)
    conditional = compiled is not None
    if compiled is None:
        compiled = attached_fixed_characteristics_handler(synthetic, source_name=source_name)
    if compiled is None:
        compiled = fixed_query_keyword_grant_handler(synthetic)
    if compiled is None:
        return None
    _, raw, required = compiled
    handler = dict(raw); modifier = dict(handler['modifier'])
    abilities = list(modifier.get('add_abilities', ()))
    if abilities.count('Vigilance') != 1:
        return None
    abilities.remove('Vigilance');modifier['add_abilities'] = abilities
    modifier['add_ability_fragments'] = [fragment]
    handler['modifier'] = modifier
    capabilities = set(required) - {'combat.attack.vigilance'}
    capabilities.add(DEFENDER_PERMISSION_CAPABILITY)
    if conditional:
        handler.update(handler_id=CONDITIONAL_DEFENDER_PERMISSION_HANDLER, schema_version=3)
        if not abilities:capabilities.discard('continuous.ability.fixed_query_keyword_grant')
    elif handler['handler_id'] == 'continuous.ability.fixed-query-keyword-grant.v1':
        handler['handler_id'] = 'continuous.ability.fixed-query-grant.v1'
        capabilities.discard('continuous.ability.fixed_query_keyword_grant')
        capabilities.add('continuous.ability.fixed_query_grant')
    return 'static-defender-permission-composition-v1', handler, tuple(sorted(capabilities))


def attachment_defender_permission_handler(normalized: str):
    if re.fullmatch(
        r"as long as this creature is (?:enchanted or equipped|equipped or enchanted), "
        r"(?:this creature|it) can attack as though it didn't have defender\.?",
        normalized, re.I,
    ):
        scope = DefenderAttachmentScope.ENCHANTED_OR_EQUIPPED_SOURCE
    elif re.fullmatch(
        r"as long as equipped creature has defender, it can attack as though it didn't have defender\.?",
        normalized, re.I,
    ):
        scope = DefenderAttachmentScope.EQUIPPED_CREATURE
    else:
        return None
    return 'declaration-current-attachment-defender-permission-v1', descriptor_envelope(
        DEFENDER_ATTACHMENT_HANDLER,
        DEFENDER_DECLARATION_EVENT,
        permission='ignore_defender',
        scope=scope.value,
    ), DEFENDER_ATTACHMENT_CAPABILITIES


def declaration_defender_permission_handler(text: str, *, source_name: str):
    from .public_state_queries import fixed_public_state_condition
    from ..semantic_runtime.defender_declarations import DefenderDeclarationRule

    normalized = normalized_oracle_line(text, card_name=source_name)
    match = re.fullmatch(r"as long as (?P<condition>.+?), (?P<subject>this creature|it) can attack as though "
        r"it didn't have defender\.?", normalized, re.I)
    if match is None:
        return None
    condition = fixed_public_state_condition(match['condition'], source_name=source_name)
    if condition is None:
        return None
    if match['subject'].casefold() == 'it' and condition.kind.value != 'source_matches_query':
        return None
    try:
        DefenderDeclarationRule(condition)
    except ValueError:
        return None
    return 'declaration-current-numeric-defender-permission-v1', descriptor_envelope(
        DEFENDER_DECLARATION_HANDLER,
        DEFENDER_DECLARATION_EVENT,
        permission='ignore_defender',
        source_condition=condition.to_dict(),
    ), (DEFENDER_DECLARATION_CAPABILITY,)


def temporary_defender_permission_template(text: str, *, source_name: str,
        source_is_permanent: bool | None, source_card_types: tuple[str, ...]):
    normalized = text.strip()
    split = _SPLIT_TEMPORARY_PERMISSION.fullmatch(normalized)
    if split is not None:
        normalized = (
            f"{split['subject']} gets {split['power']}/{split['toughness']} until end of turn "
            f"and gains {split['keywords']} until end of turn and can attack this turn "
            "as though it didn't have defender."
        )
    match = re.fullmatch(
        r"(?P<subject>.+?) (?:(?:gets (?P<power>[+-]\d+)/(?P<toughness>[+-]\d+) "
        r"until end of turn(?: and gains (?P<pt_keywords>.+?) until end of turn)? and )|"
        r"(?:gains? (?P<keywords>.+?) until end of turn and ))?"
        r"can attack this turn as though (?:it|they) didn't have defender\.?",
        normalized, re.IGNORECASE,
    )
    if match is None:
        return None
    subject = match['subject']
    defender_group = subject.casefold() == "creatures you control with defender"
    selected = _subject("Creatures you control" if defender_group else subject, source_name=source_name,
        source_is_permanent=source_is_permanent, source_card_types=source_card_types)
    if selected is None:
        return None
    selection, schema = selected
    predicate = selection.get("predicate")
    live_group = predicate is not None and predicate.get("exclude_ref") is None
    if defender_group:
        if not live_group:
            return None
        selection = {"predicate": {**predicate, "keywords_all": ["defender"]}}
    if schema is not None and schema.get('types_any',schema.get('types_all'))!=['creature']:return None
    keywords = _keyword_list(match['keywords'] or match['pt_keywords']) if (match['keywords'] or match['pt_keywords']) else ()
    if keywords is None:
        return None
    version = DEFENDER_RULE_VERSION if live_group or split is not None else 3
    instruction = {'op': DEFENDER_TEMPORARY_OPERATION, 'schema_version': version, 'permission': 'ignore_defender',
        'power': int(match['power'] or 0), 'toughness': int(match['toughness'] or 0),
        'keywords': list(keywords), **selection}
    return ('fixed-temporary-defender-permission-v1', (instruction,), schema,
        (DEFENDER_TEMPORARY_MECHANIC, 'cr-611-continuous-effects',
            *(('cr-115-targets',) if schema is not None else ()),
            *(keyword.casefold() for keyword in keywords)))
