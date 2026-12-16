"""Compose a retaining land form with an independently bound attack trigger."""

from dataclasses import replace

from . import regex_working_set as re
from .activated_costs import (
    activated_ability_cost, activated_ability_cost_capabilities, parse_compiled_activation_line,
)
from .ir_model import SourceSpan
from ..rules.retaining_attack_grant import animation_effect, animation_dependencies
from ..rules.temporary_ability_grant import TEMPORARY_QUOTED_GRANT_MECHANIC
from ..resolution_characteristic_model import PERMANENT_CHARACTERISTIC_MECHANIC


_FORM = re.compile(
    r'\{2\}\{R\}\{G\}: Until end of turn, this land becomes a 3/3 red and green Elemental creature '
    r'with "(?P<quoted>Whenever this creature attacks, put a \+1/\+1 counter on it\.)" '
    r"It['’]s still a land\.", re.I,
)


def attack_grant_match(text, types):
    return _FORM.fullmatch(text) if "land" in types else None


def animation_nodes(*, record, node_id, line, span, source_name, quoted, inner, plan,
                    capability_registry, capability_profile, residuals):
    from .temporary_quoted_ability_nodes import _targeted_grant_effect, _temporary_grant_outer_node

    offset = line.find(quoted)
    from ..rules.temporary_land_forms import TEMPLATE, match_form
    form = match_form(line)
    if offset < 0 or (not form and plan.node_kind != "granted_triggered_ability") or inner.target_schema is not None:
        return None
    if form and plan.node_kind == "granted_static_ability":
        from .granted_static_costs import bind_granted_plan_dependencies
        inner = bind_granted_plan_dependencies(inner, plan, capability_registry, capability_profile)
        if inner is None:
            return None
    abilities, timing = parse_compiled_activation_line(line, card_name=source_name, keywords=record.keywords)
    if len(abilities) != 1 or timing is not None or abilities[0].zones != ("battlefield",):
        return None
    cost = activated_ability_cost(abilities[0])
    grant = {**_targeted_grant_effect(plan.fragment), "card": "$source.zone_object"}
    effects = (form.effect() if form else animation_effect(), grant)
    mechanics = (TEMPORARY_QUOTED_GRANT_MECHANIC, PERMANENT_CHARACTERISTIC_MECHANIC,
                 "cr-611-continuous-effects")
    required = animation_dependencies(effects, None, mechanics, cost)
    if not required:
        return None
    outer = _temporary_grant_outer_node(
        node_id=node_id, line=line, span=span, paid=True,
        template=TEMPLATE if form else "retaining-land-attack-grant-v1",
        cost=cost, effects=effects, schema=None, mechanics=mechanics,
        dependencies=tuple(sorted({*required, *inner.capability_dependencies, *plan.capability_dependencies,
                                   *activated_ability_cost_capabilities(abilities[0])})),
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
    )
    child_span = SourceSpan(span.start + offset, span.start + offset + len(quoted), span.line)
    return outer, replace(inner, kind=plan.node_kind, text=quoted, span=child_span, active_zone="battlefield")
