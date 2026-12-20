"""Lower the source-death counter result with its exact printed shuffle if present."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.death_counter_shuffle import (
    DEATH_COUNTER_PLACEMENT_DEPENDENCIES, death_counter_placement_effects,
    DEATH_COUNTER_SHUFFLE_DEPENDENCIES,
    death_counter_shuffle_effects,
    death_counter_shuffle_target_schema,
)
from ..rules.source_references import SourceReferenceSpec
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual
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

    material = " ".join(material_line.split())
    if pyro_etb.matches_line(material, card_name=card_name):
        gate = explicit_capabilities_gate(
            pyro_etb.DEPS,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        blocked = (append_residual(
            residuals, kind="dependency_contract", text=line, span=span,
            reason="ETB discard-two draw-two nonland Elementals requires its trigger capability",
            blockers=gate.blockers,
        ),) if gate.blockers else ()
        closure = gate.closure
        return OracleNode(
            node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
            event="permanent.enter.self", event_condition=None,
            template_id=pyro_etb.TEMPLATE_ID, effects=pyro_etb.effects(),
            mechanics=("cr-603-handling-triggered-abilities", "cr-701-discard", "cr-121-drawing-a-card", "cr-111-tokens", pyro_etb.MECHANIC),
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,), lowerable=True, exact=not blocked,
            residual_ids=blocked, capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
    if minus_counter_death.matches_line(material, card_name=card_name):
        gate = explicit_capabilities_gate(
            minus_counter_death.DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        blocked = (append_residual(
            residuals, kind="dependency_contract", text=line, span=span,
            reason="Minus-counter death draw/drain requires its LKI counter trigger capability",
            blockers=gate.blockers,
        ),) if gate.blockers else ()
        closure = gate.closure
        return OracleNode(
            node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
            event="creature.dies.self", event_condition=minus_counter_death.CONDITION,
            template_id=minus_counter_death.TEMPLATE, effects=minus_counter_death.effects(),
            mechanics=("cr-603-handling-triggered-abilities", "cr-121-drawing-a-card", "cr-119-life"),
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,), lowerable=True, exact=not blocked,
            residual_ids=blocked, capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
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
    else:
        template = None

    if template is not None:
        gate = explicit_capabilities_gate(dependencies,
            capability_registry=capability_registry, capability_profile=capability_profile)
        blocked = (append_residual(
            residuals, kind="dependency_contract", text=line, span=span,
            reason="The result requires the dying source's last-known power", blockers=gate.blockers,
        ),) if gate.blockers else ()
        closure = gate.closure
        return OracleNode(
            node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
            event="creature.dies.self", template_id=template, effects=(result,),
            mechanics=("cr-603-handling-triggered-abilities", *mechanics),
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,), lowerable=True, exact=not blocked,
            residual_ids=blocked, capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )

    match = _BODY.fullmatch(material_line)
    if match is None or (match["subject"].casefold() != "this creature"
                         and not SourceReferenceSpec(card_name).matches(match["subject"])):
        return None
    shuffle = match["shuffle"] is not None
    gate = explicit_capabilities_gate(
        DEATH_COUNTER_SHUFFLE_DEPENDENCIES if shuffle else DEATH_COUNTER_PLACEMENT_DEPENDENCIES,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="Departure counter placement and owner shuffle require their original target and effect owners",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="creature.dies.self", lowerable=True, exact=not blocked,
        template_id="source-death-counter-owner-shuffle-v1" if shuffle else "source-death-counter-placement-v1",
        effects=death_counter_shuffle_effects() if shuffle else death_counter_placement_effects(),
        target_schema=death_counter_shuffle_target_schema(),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        mechanics=("cr-603-handling-triggered-abilities",),
        residual_ids=blocked, capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
