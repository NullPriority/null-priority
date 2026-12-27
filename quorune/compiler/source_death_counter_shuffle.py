"""Lower the source-death counter result with its exact printed shuffle if present."""

from ..rules.death_counter_shuffle import (
    DEATH_COUNTER_PLACEMENT_DEPENDENCIES, death_counter_placement_effects,
    DEATH_COUNTER_SHUFFLE_DEPENDENCIES,
    death_counter_shuffle_effects,
    death_counter_shuffle_target_schema,
)
from ..rules.source_references import SourceReferenceSpec
from .gated_node import build_gated_triggered_node
from . import regex_working_set as re


_BODY = re.compile(
    r"when (?P<subject>.+?) dies, put (?:its counters|the counters it had) on target creature you control"
    r"(?P<shuffle>(?:,|\.) then shuffle this card into its owner['’]s library)?\.?",
    re.IGNORECASE,
)


def source_death_counter_shuffle_node(*, node_id, line, material_line, span, card_name,
                                     capability_registry, capability_profile, residuals):
    from ..native_rules import native
    from ..rules.query_bound_library_search import (
        SOURCE_DEATH_POWER_SEARCH_TEMPLATE, source_death_power_search_spec, source_death_power_search_dependencies,
    )

    from ..rules import etb_discard_draw_nonland_tokens as pyro_etb, minus_counter_death, source_death_power_rad
    from .fixed_token_production_templates import dying_power_token_template

    material = " ".join(material_line.split())
    if pyro_etb.matches_line(material, card_name=card_name):
        return build_gated_triggered_node(
            node_id=node_id, line=line, span=span, dependencies=pyro_etb.DEPS,
            capability_registry=capability_registry, capability_profile=capability_profile,
            residuals=residuals, event="permanent.enter.self",
            reason="ETB discard-two draw-two nonland Elementals requires its trigger capability",
            template_id=pyro_etb.TEMPLATE_ID, effects=pyro_etb.effects(),
            mechanics=("cr-603-handling-triggered-abilities", "cr-701-discard", "cr-121-drawing-a-card", "cr-111-tokens", pyro_etb.MECHANIC),
        )
    if minus_counter_death.matches_line(material, card_name=card_name):
        return build_gated_triggered_node(
            node_id=node_id, line=line, span=span, dependencies=minus_counter_death.DEPENDENCIES,
            capability_registry=capability_registry, capability_profile=capability_profile,
            residuals=residuals, event="creature.dies.self",
            reason="Minus-counter death draw/drain requires its LKI counter trigger capability",
            template_id=minus_counter_death.TEMPLATE, effects=minus_counter_death.effects(),
            event_condition=minus_counter_death.CONDITION,
            mechanics=("cr-603-handling-triggered-abilities", "cr-121-drawing-a-card", "cr-119-life"),
        )
    from ..rules import source_death_named_counters as named

    if named.matches_line(material, card_name=card_name):
        from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

        return build_gated_triggered_node(
            node_id=node_id, line=line, span=span, dependencies=named.DEPENDENCIES,
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            capability_registry=capability_registry, capability_profile=capability_profile,
            residuals=residuals, event="creature.dies.self",
            reason="Named creature counters require a verified death power and live cohort",
            template_id=named.TEMPLATE, effects=(named.effect(card_name),),
            mechanics=("cr-603-handling-triggered-abilities", "cr-122-counters", named.MECHANIC),
        )
    if native.native_source_death_power_basic_land_search_text(material):
        search = source_death_power_search_spec()
        template, result = SOURCE_DEATH_POWER_SEARCH_TEMPLATE, search.effect()
        dependencies = source_death_power_search_dependencies()
        mechanics = search.compiled()[3]
    elif native.native_source_death_power_rad_text(material):
        template, result = source_death_power_rad.TEMPLATE, source_death_power_rad.effect()
        dependencies = source_death_power_rad.DEPENDENCIES
        mechanics = ("cr-122-counters",)
    elif token := dying_power_token_template(material):
        from ..rules import source_death_token_quantity as death_tokens

        template = death_tokens.TEMPLATE
        result = death_tokens.instruction(token.effect)
        dependencies = death_tokens.payload_dependencies(result)
        mechanics = token.mechanics
    else:
        template = None

    if template is not None:
        return build_gated_triggered_node(
            node_id=node_id, line=line, span=span, dependencies=dependencies,
            capability_registry=capability_registry, capability_profile=capability_profile,
            residuals=residuals, event="creature.dies.self",
            reason="The result requires the dying source's last-known power",
            template_id=template, effects=(result,),
            mechanics=("cr-603-handling-triggered-abilities", *mechanics),
        )

    match = _BODY.fullmatch(material_line)
    if match is None or (match["subject"].casefold() != "this creature"
                         and not SourceReferenceSpec(card_name).matches(match["subject"])):
        return None
    shuffle = match["shuffle"] is not None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span,
        dependencies=DEATH_COUNTER_SHUFFLE_DEPENDENCIES if shuffle else DEATH_COUNTER_PLACEMENT_DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event="creature.dies.self",
        reason="Departure counter placement and owner shuffle require their original target and effect owners",
        template_id="source-death-counter-owner-shuffle-v1" if shuffle else "source-death-counter-placement-v1",
        effects=death_counter_shuffle_effects() if shuffle else death_counter_placement_effects(),
        target_schema=death_counter_shuffle_target_schema(),
        mechanics=("cr-603-handling-triggered-abilities",),
    )
