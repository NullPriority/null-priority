from __future__ import annotations

"""Spell results measured by the distinct mana colors committed to their own cast."""

from collections.abc import Mapping
from dataclasses import replace
from . import regex_working_set as re

from ..mana_spent_amounts import MANA_COLOR_AMOUNT_CAPABILITY, MANA_COLOR_AMOUNT_MECHANIC
from ..query_effect_amount_model import CAST_X_AMOUNT_KIND, CastXAmountSpec
from ..rules.source_references import SourceReferenceSpec
from ..scalar_effect_amount_model import ScalarAmountOrigin, ScalarEffectAmountSpec, SCALAR_AMOUNT_MECHANIC
from .declared_effect_amounts import declared_effect_amount_template
from .dependency_gate import dependency_gate
from .ir_model import OracleNode
from .oracle_source_text import shared_mana_color_results
from .token_templates import fixed_token_creation_effect_template


def _defined_color_result(record, material, effect_template, amount):
    if 'X' in record.mana_cost:
        return None
    reference = SourceReferenceSpec(record.name)
    shared = shared_mana_color_results(record.oracle_text)
    if shared is not None and not reference.matches(shared["source"]):
        return None
    source = reference.regex_pattern
    match = re.fullmatch(rf'(?P<body>.+?), where X is the number of colors of mana spent to cast '
        rf'(?:this spell|{source})\.(?P<tail>\s*(?:Then |That creature ).+)?', material, re.I)
    if match is None:
        return None
    tail = match['tail'] or ''
    if re.search(r'\bX\b', tail):
        return None
    def fixed_instruction(body):
        if tail.strip().casefold().startswith('then '):
            body = body.rstrip('.') + ', then ' + tail.strip()[5:]
        else:
            body += tail
        return effect_template(body, card_name=record.name)
    fixed = declared_effect_amount_template(match['body'] + '.', source_name=record.name,
        cast_x_available=True, compile_fixed=fixed_instruction)
    if fixed is None or (isinstance(fixed[2], Mapping) and 'count_parameter' in fixed[2]):
        return None

    def project(value):
        if isinstance(value, Mapping):
            if value.get('kind') == CAST_X_AMOUNT_KIND:
                return replace(amount, coefficient=CastXAmountSpec.from_dict(value).coefficient).to_dict()
            return {key: project(child) for key, child in value.items()}
        if isinstance(value, (list, tuple)):
            return type(value)(project(child) for child in value)
        return value

    return tuple(project(effect) for effect in fixed[1]), fixed[2], fixed[3]


def _token_for_each_color(material, amount):
    match = re.fullmatch(
        r'(?P<creation>Create a \d+/\d+ [^.,]+? creature token(?: with [A-Za-z -]+)?) '
        r'for each color of mana spent to cast this spell\.', material, re.I)
    if match is None:
        return None
    token = fixed_token_creation_effect_template(match['creation'] + '.')
    if token is None or token.template_id != 'create-fixed-creature-token-v2':
        return None
    # A printed {X} changes the cost only. The original payment determines quantity.
    return ({**token.effect, 'quantity': amount.to_dict()},), None, token.mechanics


def mana_color_result_node(*, record, node_id, line, material_line, span, effect_template,
        trusted_mechanics, capability_registry, capability_profile, residuals):
    if (' of mana spent' not in material_line.casefold() or record.faces
            or not (record.is_instant or record.is_sorcery)):
        return None
    material = re.sub(r'^Converge\s+—\s+', '', material_line.strip(), flags=re.I)
    amount = ScalarEffectAmountSpec(ScalarAmountOrigin.CAST_MANA_COLOR_COUNT, schema_version=6)
    result = (_token_for_each_color(material, amount)
              or _defined_color_result(record, material, effect_template, amount))
    if result is None:
        return None
    effects, target_schema, result_mechanics = result
    mechanics = tuple(dict.fromkeys((*result_mechanics, SCALAR_AMOUNT_MECHANIC, MANA_COLOR_AMOUNT_MECHANIC)))
    gate = dependency_gate(mechanics=mechanics, effects=effects, target_schema=target_schema,
        trusted_mechanics=trusted_mechanics, capability_registry=capability_registry,
        capability_profile=capability_profile, explicit_capabilities=(MANA_COLOR_AMOUNT_CAPABILITY,))
    ids = gate.blocked_residuals(residuals, text=line, span=span,
        reason='Spent mana-color results require committed spell payment and complete result owners',)
    return OracleNode(node_id=node_id, kind='spell_ability', text=line, span=span,
        active_zone='stack', event='resolve', lowerable=True, exact=not ids,
        template_id='spent-mana-color-count-result-v1', effects=effects, target_schema=target_schema,
        mechanics=mechanics, residual_ids=ids, **gate.node_capabilities(),)
