from __future__ import annotations

"""Compose complete additive static clauses over existing characteristic owners."""

from . import regex_working_set as re

from .closed_effect_programs import _top_level_positions
from ..characteristic_fragments import (
    CharacteristicQuantityScope, CharacteristicQuantitySpec, characteristic_quantity_capabilities,
)
from ..continuous_conditions import (
    FIXED_PUBLIC_STATE_CHARACTERISTICS_HANDLER_ID, FixedPublicStateConditionKind, FixedPublicStateConditionSpec,
)
from ..object_predicate import ObjectQuerySpec
from .continuous_templates import (
    _conditional_target, attached_fixed_characteristics_handler, fixed_public_state_characteristics_handler,
)
from .descriptor_template_common import descriptor_envelope


def attached_otherwise_stat_handler(text: str, *, source_name: str):
    match = re.fullmatch(
        r'Enchanted creature gets (?P<then_p>[+-][0-9]+)/(?P<then_t>[+-][0-9]+) '
        r'as long as (?P<condition>[^.]+)\. Otherwise, it gets '
        r'(?P<else_p>[+-][0-9]+)/(?P<else_t>[+-][0-9]+)\.?', text.strip(), re.I)
    if match is None:
        return None
    condition, count = re.subn(r"^it(?:'s| is)\s+", 'enchanted creature is ',
        match['condition'], count=1, flags=re.I)
    if count != 1:
        return None
    otherwise = (int(match['else_p']), int(match['else_t']))
    correction = (int(match['then_p']) - otherwise[0], int(match['then_t']) - otherwise[1])
    base = attached_fixed_characteristics_handler(
        f'Enchanted creature gets {otherwise[0]:+d}/{otherwise[1]:+d}.', source_name=source_name)
    # Even equal branches require a separately recognized condition; a sentinel
    # modifier validates its complete grammar without executing a dummy effect.
    p, t = correction if any(correction) else (1, 0)
    conditional = fixed_public_state_characteristics_handler(
        f'As long as {condition}, enchanted creature gets {p:+d}/{t:+d}.', source_name=source_name)
    if base is None or conditional is None:
        return None
    handlers = (base[1], conditional[1]) if any(correction) else (base[1],)
    return ('attached-otherwise-fixed-stats-v1', handlers, tuple(sorted(set(base[2]) | set(conditional[2]))))


def _additive_public_state_pair(text: str, *, source_name: str):
    positions = _top_level_positions(text, ". ")
    if not positions or len(positions) != 1:
        return None
    split = positions[0]
    extra = text[split + 2:]
    if not re.fullmatch(
        r"[^.]+ gets? an additional [+-]\d+/[+-]\d+ as long as [^.]+\.?",
        extra,
        re.I,
    ):
        return None
    base = fixed_public_state_characteristics_handler(text[:split + 1], source_name=source_name)
    added = fixed_public_state_characteristics_handler(extra, source_name=source_name)
    if base is None or added is None or base[1]["target"] != added[1]["target"]:
        return None
    return (
        "fixed-additive-public-state-pair-v1",
        (base[1], added[1]),
        tuple(sorted(set(base[2]) | set(added[2]))),
    )


def _named_equipment_additive_pair(text: str, *, source_name: str):
    match = re.fullmatch(
        r"(?P<base>Equipped creature gets [+-][0-9]+/[+-][0-9]+\.) "
        r"It gets an additional (?P<modifier>[+-][0-9]+/[+-][0-9]+ and has [^.]+?) "
        r"as long as an Equipment named (?P<name>[^\W\d_][\w’'\-]*(?: (?!or\b)[\w’'\-]+)*) "
        r"is attached to a creature you control\.?",
        text.strip(), re.IGNORECASE,
    )
    if match is None:
        return None
    base = attached_fixed_characteristics_handler(match["base"], source_name=source_name)
    added = _conditional_target(
        "Equipped creature gets " + match["modifier"] + ".", source_name=source_name,
    )
    if base is None or added is None:
        return None
    target, modifier, capabilities = added
    if target["kind"] != "attached" or target["types_all"] != ["creature"]:
        return None
    condition = FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.QUERY_COUNT_AT_LEAST,
        schema_version=2, amount=1,
        quantity=CharacteristicQuantitySpec(
            CharacteristicQuantityScope.EQUIPMENT_ON_CONTROLLED_CREATURES,
            query=ObjectQuerySpec(zones=("battlefield",), types_all=("artifact",), subtypes_all=("equipment",)),
            literal_name=match["name"], schema_version=7,
        ),
    ).to_dict()
    conditional = descriptor_envelope(
        FIXED_PUBLIC_STATE_CHARACTERISTICS_HANDLER_ID,
        "characteristics.evaluate",
        source_condition=condition,
        target=target,
        modifier=modifier,
    )
    required = {"continuous.characteristics.fixed_public_state", *base[2], *capabilities,
                *characteristic_quantity_capabilities(condition)}
    return "attached-additive-named-equipment-v1", (base[1], conditional), tuple(sorted(required))


def _attached_base_with_conditionals(text: str, *, source_name: str):
    positions = _top_level_positions(text.strip(), ". ")
    if not positions or not 1 <= len(positions) <= 3:
        return None
    parts = []
    start = 0
    for pos in positions:
        parts.append(text.strip()[start:pos + 1].strip())
        start = pos + 2
    parts.append(text.strip()[start:].strip())
    head = re.fullmatch(
        r"(?P<subj>Equipped|Enchanted) creature (?:gets|has) [^.]+\.",
        parts[0], re.IGNORECASE,
    )
    if head is None:
        return None
    subject = f"{head['subj'].capitalize()} creature"
    base = attached_fixed_characteristics_handler(parts[0], source_name=source_name)
    if base is None:
        return None
    handlers = [base[1]]
    required = set(base[2])
    for clause in parts[1:]:
        cond = re.fullmatch(
            r"As long as (?:it(?:'s|’s| is)|(?P<subj>equipped|enchanted) creature is) "
            r"(?P<predicate>[^,]+), (?:it|(?P=subj) creature) (?P<tail>[^.]+\.?)",
            clause, re.IGNORECASE,
        )
        if cond is None:
            return None
        if cond["subj"] and cond["subj"].casefold() != head["subj"].casefold():
            return None
        compiled = fixed_public_state_characteristics_handler(
            f"As long as {subject} is {cond['predicate']}, {subject} {cond['tail']}",
            source_name=source_name,
        )
        if compiled is None:
            return None
        handlers.append(compiled[1])
        required.update(compiled[2])
    return ("attached-base-with-conditionals-v1", tuple(handlers), tuple(sorted(required)))


def composed_public_state_characteristics_handler(text: str, *, source_name: str):
    return (attached_otherwise_stat_handler(text, source_name=source_name)
        or _named_equipment_additive_pair(text, source_name=source_name)
        or _attached_base_with_conditionals(text, source_name=source_name)
        or fixed_public_state_characteristics_handler(text, source_name=source_name)
        or _additive_public_state_pair(text, source_name=source_name))
