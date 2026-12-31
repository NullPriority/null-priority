from __future__ import annotations

"""Closed source-spanned Devour keyword productions."""

from . import regex_working_set as re
from ..devour import (DevourSpec, DevourQuality, DEVOUR_HANDLER, DEVOUR_CAPABILITY,
    DevourEntryAmount)
from ..zone_devour import devour_entry_result_node_capabilities
from ..rules.source_references import SourceReferenceSpec
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from .dependency_gate import dependency_gate, explicit_capabilities_gate
from .descriptor_template_common import descriptor_envelope
from .gated_node import build_gated_static_node, build_gated_triggered_node
from .ir_model import SourceSpan


def _parts(material):
    if not re.match(r'^devour\b',material,re.I):return None
    result=[]
    for text in re.split(r',\s*(?=devour\b)',material.strip().rstrip('.'),flags=re.I):
        fixed=re.fullmatch(r'Devour(?: (?P<quality>artifact|Food))? (?P<count>\d+)',text,re.I)
        if fixed is not None:spec=DevourSpec(DevourQuality((fixed['quality'] or 'creature').casefold()),int(fixed['count']))
        elif re.fullmatch(r'Devour X, where X is the number of creatures devoured this way',text,re.I):spec=DevourSpec(DevourQuality.CREATURE,'devoured_count')
        else:return None
        result.append((text,spec))
    return result


def devour_keyword_nodes(*,node_id,line,material_line,span,capability_registry,capability_profile,residuals):
    parts=_parts(material_line)
    if parts is None:return None
    gate=explicit_capabilities_gate((DEVOUR_CAPABILITY,'counter.placement.quantity_replacement'),
        capability_registry=capability_registry,capability_profile=capability_profile)
    nodes=[];cursor=0
    for index,(text,spec) in enumerate(parts):
        if len(parts)==1:source,part_span=line,span
        else:
            match=re.search(r'\s+'.join(map(re.escape,text.split())),line[cursor:],re.I)
            if match is None:return None
            start=cursor+match.start();end=cursor+match.end();cursor=end
            source=line[start:end];part_span=SourceSpan(span.start+start,span.start+end,span.line)
        nodes.append(build_gated_static_node(
            node_id=node_id+('' if len(parts)==1 else f':devour:{index}'),
            line=source,span=part_span,gate=gate,residuals=residuals,
            reason='Devour requires its canonical combined-entry and counter capabilities',
            active_zone='all',event='zone.change',template_id='devour-entry-v1',
            handlers=(descriptor_envelope(DEVOUR_HANDLER, 'zone.change', devour=spec.to_dict()),),
            runtime_coverage=('typed_devour_entry',CURRENT_ABILITY_FRAGMENT_COVERAGE),
            exact_uses_blockers=True,
        ))
    return tuple(nodes)


def devour_result_trigger_compiler(record, *, fallback, ordinary_effect, material_rows):
    if record.faces or record.layout != "normal" or not record.is_creature:
        return fallback
    devour_rows = [material for _, material, _ in material_rows if re.match(r"Devour\b", material, re.I)]
    if len(devour_rows) != 1 or re.fullmatch(r"Devour [0-9]+\.?", devour_rows[0], re.I) is None:
        return fallback

    def compile_trigger(**values):
        result = _devour_result_node(ordinary_effect=ordinary_effect, **values)
        return result if result is not None else fallback(**values)

    return compile_trigger


def _devour_result_node(*, node_id, line, span, card_name, trusted_mechanics,
                        capability_registry, capability_profile, residuals, ordinary_effect,
                        material_line=None, **_ignored):
    source = SourceReferenceSpec(card_name).regex_pattern
    text = material_line or line
    subtype = None
    match = re.fullmatch(
        rf"When (?:this creature|{source}) enters, (?P<body>.+?) for each creature it devoured\.?",
        text, re.I,
    )
    if match is not None:
        body = match["body"]
        if re.fullmatch(r"draw a card", body, re.I):
            field, coefficient = "count", 1
        elif re.fullmatch(r"target player discards a card", body, re.I):
            field, coefficient = "count", 1
        elif (life := re.fullmatch(r"you gain ([123]) life", body, re.I)) is not None:
            field, coefficient = "delta", int(life[1])
        else:
            return None
        ordinary_body = body + "."
    else:
        damage_match = re.fullmatch(
            rf"When (?:this creature|{source}) enters, it deals damage to any target equal to "
            r"(?:(?P<mult>twice|three times) )?the number of (?P<subtype>[A-Z][A-Za-z'’-]+) it devoured\.?",
            text, re.I,
        )
        if damage_match is None:
            return None
        from ..creature_subtypes import canonical_creature_subtype_surface

        subtype = canonical_creature_subtype_surface(damage_match["subtype"])
        if subtype is None:
            return None
        mult_word = (damage_match["mult"] or "").casefold()
        coefficient = {"": 1, "twice": 2, "three times": 3}[mult_word]
        field = "amount"
        ordinary_body = f"{card_name} deals {coefficient} damage to any target."

    template, fixed, schema, leaf_mechanics = ordinary_effect(ordinary_body, card_name=card_name)
    if template is None or len(fixed) != 1 or field not in fixed[0]:
        return None
    effects = ({**fixed[0], field: DevourEntryAmount(coefficient, subtype=subtype).to_dict()},)
    mechanics = ("cr-603-handling-triggered-abilities", "trigger-event-normalized-zone-change", *leaf_mechanics)
    required = devour_entry_result_node_capabilities(effects=effects, target_schema=schema, mechanic_ids=mechanics)
    gate = dependency_gate(mechanics=mechanics, effects=effects, target_schema=schema,
        trusted_mechanics=trusted_mechanics, capability_registry=capability_registry,
        capability_profile=capability_profile, explicit_capabilities=required)
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, gate=gate, residuals=residuals,
        event="permanent.enter.self",
        reason="Devour entry results require the committed original sacrifice count and fixed instruction",
        template_id="committed-devour-entry-result-v1", effects=effects, target_schema=schema,
        mechanics=mechanics, runtime_coverage=(),
    )
