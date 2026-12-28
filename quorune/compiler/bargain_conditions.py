"""Complete same-target Bargain result replacement or appended keyword clauses."""
from copy import deepcopy
from functools import partial
from . import regex_working_set as re
from ..bargain_model import BARGAIN_INSTANCE
from ..declared_cast_cost_model import DECLARED_CAST_COST_MECHANIC, DeclaredCastCostKind
from ..declared_cost_conditions import DeclaredCastCostCondition, validate_declared_cost_instruction
from ..library_search_model import BARGAIN_SEARCH_VERSION
from ..resolution_conditions import RESOLUTION_CONDITION_MECHANIC
from ..rules.bargain_search import BARGAIN_SEARCH_MECHANIC, bargain_search_effect


_BARGAIN_SEARCH = re.compile(
    r"Search your library for a card, exile it face down, then shuffle\. "
    r"If this spell was bargained, you may cast the exiled card without paying its mana cost "
    r"if that spell['’]s mana value is (?P<maximum>0|[1-9][0-9]*) or less\. "
    r"Put the exiled card into your hand if it wasn['’]t cast this way\.",
    re.IGNORECASE,
)


def bargain_private_search_template(text):
    """Retain the linked private result and its entire printed fallback."""
    match = _BARGAIN_SEARCH.fullmatch(" ".join(text.split()))
    if match is None:
        return None
    try:
        effect = bargain_search_effect(int(match["maximum"]))
    except ValueError:
        return None
    return f"bargained-private-search-cast-v{BARGAIN_SEARCH_VERSION}", (effect,), None, (BARGAIN_SEARCH_MECHANIC,)


def bargain_same_target_template(text, *, source_name, compile_component):
    if damage := _bargain_announced_damage(text, source_name, compile_component):
        return damage
    targeted = _bargain_additional_target(text, compile_component)
    if targeted is not None:
        return targeted
    if private_search := bargain_private_search_template(text):
        return private_search
    procedure = bargain_procedure_template(text, compile_component=compile_component)
    if procedure is not None:return procedure
    match = re.fullmatch(r'(?P<normal>.+?\.) If this spell was bargained, (?P<other>that creature .+)\.', text.strip(), re.I)
    if match is None:return None
    normal = compile_component(match['normal'])
    schema = normal[2]
    if normal[0] is None or schema is None or schema.get('types_any') != ['creature'] or schema.get('count') != 1:return None
    body = match['other']
    replacement = re.fullmatch(r'that creature (?P<result>gets .+) instead', body, re.I)
    appended = re.fullmatch(r'that creature also (?P<result>gains .+)', body, re.I)
    if replacement is None and appended is None:return None
    other = compile_component('Target creature ' + (replacement or appended)['result'] + '.')
    if other[0] is None or other[2] != schema:return None
    effects = other[1] if replacement else (*normal[1], *other[1])
    ids = other[3] if replacement else tuple(dict.fromkeys((*normal[3], *other[3])))
    return _same_target_branches(normal, effects, ids)


def _bargain_announced_damage(text, source_name, compile_component):
    from ..rules.source_references import SourceReferenceSpec
    from .declared_effect_amounts import declared_effect_amount_template

    # The contextual atomic compiler binds this flag from the printed casting cost.
    if not isinstance(compile_component, partial) or compile_component.keywords.get("cast_x_available") is not True:
        return None
    match = re.fullmatch(
        r"(?P<source>.+?) deals X damage to target creature or planeswalker\. "
        r"If this spell was bargained, it deals twice X damage to that permanent instead\.",
        " ".join(text.split()), re.I,
    )
    if match is None or not SourceReferenceSpec(source_name).matches(match["source"]):
        return None
    normal, doubled = (
        declared_effect_amount_template(
            f"{match['source']} deals {amount} damage to target creature or planeswalker.",
            source_name=source_name, compile_fixed=compile_component, cast_x_available=True,
        )
        for amount in ("X", "twice X")
    )
    if not normal or not doubled or normal[2] != doubled[2]:
        return None
    return _same_target_branches(normal, doubled[1], doubled[3])


def _same_target_branches(normal, effects, ids):
    schema = normal[2]
    wrapper = {'op': 'apply_if_public_condition', 'schema_version': 12, 'player': '$controller',
        'condition': DeclaredCastCostCondition(DeclaredCastCostKind.BARGAIN, BARGAIN_INSTANCE).to_dict(),
        'cast_fact': '$context.declared_cast_costs', 'effects': deepcopy(list(effects)), 'mechanic_ids': list(ids),
        'otherwise_effects': deepcopy(list(normal[1])), 'otherwise_mechanic_ids': list(normal[3])}
    try:validate_declared_cost_instruction(wrapper)
    except (ValueError, TypeError):return None
    return ('linked-bargain-same-target-v1', (wrapper,), deepcopy(schema),
        tuple(dict.fromkeys((RESOLUTION_CONDITION_MECHANIC, DECLARED_CAST_COST_MECHANIC, *ids, *normal[3]))))


def bargain_procedure_template(text, *, compile_component):
    from .procedure_variants import literal_procedure_variant, compiled_procedure_branches
    variant = literal_procedure_variant(text)
    if variant is None or variant.condition.casefold() != 'this spell was bargained':return None
    branches = compiled_procedure_branches(variant, compile_component)
    if branches is None:return None
    normal, alternative = branches
    wrapper = {'op': 'apply_if_public_condition', 'schema_version': 12, 'player': '$controller',
        'condition': DeclaredCastCostCondition(DeclaredCastCostKind.BARGAIN, BARGAIN_INSTANCE).to_dict(),
        'cast_fact': '$context.declared_cast_costs', 'effects': deepcopy(list(alternative[1])), 'mechanic_ids': list(alternative[3]),
        'otherwise_effects': deepcopy(list(normal[1])), 'otherwise_mechanic_ids': list(normal[3])}
    try:validate_declared_cost_instruction(wrapper)
    except (ValueError, TypeError):return None
    return ('linked-bargain-procedure-replacement-v1', (wrapper,), None,
        tuple(dict.fromkeys((RESOLUTION_CONDITION_MECHANIC, DECLARED_CAST_COST_MECHANIC, *normal[3], *alternative[3]))))


def _bargain_additional_target(text, compile_component):
    """One fixed creature modifier with zero or one preceding atomic sentence."""
    from .bargain_nodes import bargain_target_binding
    from ..bargain_model import FixedBargainSpec
    from ..declared_cost_conditions import bargain_target_schema
    from ..rules.declared_cost_condition_shapes import declared_cost_condition_capabilities

    match = re.fullmatch(
        r'(?:(?P<prefix>Draw a card\.|Target creature gets [+-][0-9]+/[+-][0-9]+ until end of turn\.) )?'
        r'If this spell was bargained, (?P<another>another )?'
        r'target creature (?P<body>gets [+-][0-9]+/[+-][0-9]+ until end of turn\.)',
        text.strip(), re.I,
    )
    if match is None:
        return None
    prefix = compile_component(match['prefix']) if match['prefix'] else (None, (), None, ())
    conditional = compile_component('Target creature ' + match['body'])
    if (match['prefix'] and prefix[0] is None) or not conditional[0] or len(conditional[1]) != 1:
        return None
    child, = conditional[1]
    if child.get('card') != '$target.0':
        return None
    try:
        condition, binding = bargain_target_binding(
            FixedBargainSpec(), conditional[2], prefix_schema=prefix[2], distinct=bool(match['another']))
        # The ordinary schema is the decline. Payment adds a role via the cost option.
        schema = bargain_target_schema(binding, False)
        child = {**deepcopy(child), 'card': '$target.1' if schema else '$target.0'}
        wrapper = {
            'op': 'apply_if_public_condition', 'schema_version': 12, 'player': '$controller',
            'condition': condition.to_dict(), 'cast_fact': '$context.declared_cast_costs',
            'target_binding': binding, 'effects': [child], 'mechanic_ids': list(conditional[3]),
            'otherwise_effects': [], 'otherwise_mechanic_ids': [], 'prefix_mechanic_ids': list(prefix[3]),
        }
        effects = (*deepcopy(prefix[1]), wrapper)
        ids = tuple(dict.fromkeys((RESOLUTION_CONDITION_MECHANIC, DECLARED_CAST_COST_MECHANIC,
                                   *prefix[3], *conditional[3])))
        if not declared_cost_condition_capabilities(effects=effects, target_schema=schema, mechanic_ids=ids):
            return None
    except (TypeError, ValueError, KeyError):
        return None
    return 'linked-bargain-additional-target-v1', effects, schema, ids
