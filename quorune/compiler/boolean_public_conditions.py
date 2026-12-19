from __future__ import annotations

"""Bounded Boolean composition of independently closed public-state leaves."""

from . import regex_working_set as re

from ..continuous_conditions import FixedPublicStateConditionKind,FixedPublicStateConditionSpec,FixedPublicStateFact
from ..external_entry_state_model import PERMANENT_CARD_TYPES


def compose_public_conditions(text: str, *, compile_atomic, source_pattern: str):
    cleaned = text.strip().rstrip('.')
    low = cleaned.casefold()
    if " and " not in low and " or " not in low:
        return None
    history_subject = '|'.join((*sorted(PERMANENT_CARD_TYPES), 'permanent', 'card'))
    passive_history = rf'(?:a|an) (?:{history_subject}) (?:entered|died|left|was)\b'
    pattern=rf'\s+(and|or)\s+(?=(?:you\b|your\b|an opponent\b|a player\b|there\b|enchanted\b|equipped\b|{passive_history}|{source_pattern}\b))'
    parts=re.split(pattern,cleaned,flags=re.I)
    if len(parts)==1:
        controlled=re.fullmatch(r'you control (?P<subjects>.+)',parts[0],re.I)
        if controlled is not None:
            subjects=re.split(r'\s+(and|or)\s+(?=(?:a|an|another)\b)',
                controlled['subjects'],flags=re.I)
            if len(subjects)>1 and all(re.match(r'^(?:a|an|another)\b',value,re.I)
                    for value in subjects[::2]):
                parts=[('you control '+value) if index%2==0 else value
                    for index,value in enumerate(subjects)]
    operators=parts[1::2];texts=parts[::2]
    if not 2<=len(texts)<=4 or len(set(op.casefold() for op in operators))!=1:return None
    leaves=tuple(compile_atomic(term) for term in texts)
    if any(leaf is None for leaf in leaves):return None
    return FixedPublicStateConditionSpec(FixedPublicStateConditionKind.ALL if operators[0].casefold()=='and'
        else FixedPublicStateConditionKind.ANY,schema_version=6,terms=leaves)


def public_condition_parts_result(condition,body):
    if condition is None:return None
    leaves=condition.leaf_conditions()
    if any(leaf.fact is FixedPublicStateFact.UNIQUE_PLAYER_MAXIMUM for leaf in leaves):return None
    if any(leaf.kind in {
        FixedPublicStateConditionKind.CONTROLLER_CREATURE_NUMERIC_EXISTS,
        FixedPublicStateConditionKind.PUBLIC_POWER_AGGREGATE_AT_LEAST,
    } or leaf.predicate is not None and leaf.predicate.numeric_characteristic is not None for leaf in leaves):return None
    objects=[leaf for leaf in leaves if leaf.kind in {FixedPublicStateConditionKind.ATTACHED_MATCHES_QUERY,
        FixedPublicStateConditionKind.SOURCE_MATCHES_QUERY,FixedPublicStateConditionKind.SOURCE_COUNTER_AT_LEAST}]
    if re.match(r'^it\b',body,re.I) and any(leaf.kind is FixedPublicStateConditionKind.ATTACHED_MATCHES_QUERY for leaf in objects) and len(objects)>1:return None
    return condition,body
