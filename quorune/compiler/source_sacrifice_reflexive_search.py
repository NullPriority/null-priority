"""Lower one exact self-entry sacrifice and its separate basic-land search trigger."""

from ..source_sacrifice_model import fixed_source_sacrifice_dependencies, reflexive_search_sacrifice_effect
from ..rules.source_sacrifice_reflexive_search import MECHANICS, child_program
from . import regex_working_set as re
from .gated_node import build_gated_triggered_node
from .library_search_templates import fixed_library_search_effect_template


_LINE = re.compile(
    r"When this land enters, sacrifice it\. When you do, (?P<search>search your library for "
    r"a basic [A-Za-z]+, [A-Za-z]+, or [A-Za-z]+ card, put it onto the battlefield tapped, then shuffle)"
    r" and you gain 1 life\.", re.I,
)


def source_sacrifice_reflexive_search_node(
    *, node_id, line, material_line, span, capability_registry, capability_profile, residuals,
):
    match = _LINE.fullmatch(" ".join(material_line.split()))
    if match is None:
        return None
    try:
        search = fixed_library_search_effect_template(match["search"] + ".")
        if search is None:
            return None
        _, (search_effect,), _, _ = search.compiled()
        effect = reflexive_search_sacrifice_effect(child_program(search_effect))
        required = fixed_source_sacrifice_dependencies(effect)
    except (TypeError, ValueError):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=required,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event="permanent.enter.self",
        reason="Reflexive source sacrifice requires its original search and life owners",
        template_id="source-entry-sacrifice-reflexive-search-v1", effects=(effect,),
        mechanics=MECHANICS,
    )
