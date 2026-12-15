from __future__ import annotations

"""Lower one complete grouped public Mill counter trigger and the shared Rad result."""

from ..rules.committed_nonland_mill import (
    MILL_EVENT, MILL_MECHANIC, MILL_VARIANT, MILL_DRAW_COUNTER_VARIANT, MILL_DRAW_COUNTER_REQUIREMENTS,
    committed_mill_counter_effect, committed_mill_draw_counter_effects,
    committed_mill_counter_target_schema, committed_mill_trigger_condition,
)
from .fixed_public_event_trigger_bindings import _spec


_MILL_HEAD = "whenever one or more nonland cards are milled, "
_MILL_BODY = ("put a +1/+1 counter on each of up to x target creatures, "
              "where x is the number of nonland cards milled this way.")


def committed_nonland_mill_binding_spec(material_line):
    from ..native_rules import native

    normalized = " ".join(material_line.split())
    if native.OutcomeTemplates.committed_nonland_mill_draw_counter_text(normalized):
        return _spec(MILL_EVENT, MILL_DRAW_COUNTER_VARIANT, normalized[len(_MILL_HEAD):],
                     "fixed-committed-nonland-mill-draw-counter-v1", MILL_MECHANIC,
                     condition=committed_mill_trigger_condition(), capabilities=MILL_DRAW_COUNTER_REQUIREMENTS)
    if normalized.casefold() != _MILL_HEAD + _MILL_BODY:
        return None
    return _spec(MILL_EVENT, MILL_VARIANT, normalized[len(_MILL_HEAD):],
                 "fixed-committed-nonland-mill-counter-trigger-v1", MILL_MECHANIC,
                 condition=committed_mill_trigger_condition())


def committed_nonland_mill_counter_result(binding, body):
    if (binding.variant == MILL_DRAW_COUNTER_VARIANT and binding.event.value == MILL_EVENT
            and body == binding.body):
        return ("committed-nonland-mill-draw-counter-v1", committed_mill_draw_counter_effects(), None,
                ("cr-121-drawing-a-card", "cr-122-counters", MILL_MECHANIC))
    if (binding.variant != MILL_VARIANT or binding.event.value != MILL_EVENT
            or body != binding.body or body.casefold() != _MILL_BODY):
        return None
    from ..rules.counter_target_set_shapes import QUANTIFIED_COUNTER_MECHANIC

    return ("committed-nonland-mill-counter-targets-v1", (committed_mill_counter_effect(),),
            committed_mill_counter_target_schema(),
            ("cr-122-counters", "cr-115-targets", QUANTIFIED_COUNTER_MECHANIC, MILL_MECHANIC))


def source_enters_attacks_rad_result(binding, body):
    if (binding.variant != "source_enters_or_attacks" or binding.active_zone != "battlefield"
            or body != binding.body or body.casefold() != "each player gets a rad counter."):
        return None
    from .counter_placement_templates import fixed_player_counter_placement_effect_template

    template = fixed_player_counter_placement_effect_template(body)
    return template.compiled() if template is not None else None


def creature_mill_token_node(*, node_id, line, span, material_line, capability_registry, capability_profile, residuals):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..native_rules import native
    from ..rules.committed_nonland_mill import (
        CREATURE_MILL_EVENT, CREATURE_MILL_REQUIREMENTS, CREATURE_MILL_TEMPLATE, creature_mill_token_effect,
    )
    from .dependency_gate import explicit_capabilities_gate
    from .ir_model import OracleNode, append_residual

    if not native.OutcomeTemplates.creature_mill_token_text(" ".join(material_line.split())):
        return None
    gate = explicit_capabilities_gate(CREATURE_MILL_REQUIREMENTS, capability_registry=capability_registry,
                                      capability_profile=capability_profile)
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="The token requires a creature in this player's public committed mill result",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event=CREATURE_MILL_EVENT, lowerable=True, exact=not blocked, effects=(creature_mill_token_effect(),),
        template_id=CREATURE_MILL_TEMPLATE, residual_ids=blocked,
        mechanics=("cr-603-handling-triggered-abilities", "cr-111-tokens", "fixed-token-production",
                   "trigger-event-normalized-public-action"),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
