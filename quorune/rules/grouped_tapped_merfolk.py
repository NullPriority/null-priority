"""Bind one token trigger to each qualifying committed tap group."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..replacement.immutable import FrozenMap


EVENT = "permanent.tap_group.nontoken_merfolk"
CAPABILITY = "trigger.event.grouped_nontoken_merfolk_tap"
TEMPLATE = "grouped-nontoken-merfolk-tap-token-v1"
DEPENDENCIES = (
    CAPABILITY, "trigger.event.normalized_public_action", "trigger.effect.fixed_event",
    "trigger.placement.apnap", "token.creation.fixed_definition",
)
TOKEN_TEXT = "Create a 1/1 blue Merfolk creature token with hexproof."


def condition():
    return {"field": "controller", "op": "eq", "value": "$source.controller"}


def token_template():
    from ..compiler.token_templates import fixed_token_creation_effect_template

    return fixed_token_creation_effect_template(TOKEN_TEXT)


def grouped_tap_node(*, node_id, line, material_line, span, capability_registry,
                     capability_profile, residuals):
    from ..native_rules import native

    if not native.native_tapped_merfolk_group_text(" ".join(material_line.split())):
        return None

    from ..compiler.dependency_gate import explicit_capabilities_gate
    from ..compiler.ir_model import OracleNode, append_residual

    token = token_template()
    if token is None:
        return None
    gate = explicit_capabilities_gate(DEPENDENCIES, capability_registry=capability_registry,
                                      capability_profile=capability_profile)
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="The token result requires a qualifying committed tap group",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event=EVENT, event_condition=condition(), effects=(token.effect,), lowerable=True,
        exact=not blocked, template_id=TEMPLATE, mechanics=("cr-603-handling-triggered-abilities", *token.mechanics),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,), residual_ids=blocked,
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def runtime_dependencies(program):
    if (program.event != EVENT and CAPABILITY not in program.capability_dependencies
            and program.provenance.get("template_id") != TEMPLATE):
        return ()

    from ..native_rules import native

    token = token_template()
    if (token is None or len(program.effects) != 1 or type(program.effects[0].get("quantity")) is not int
            or FrozenMap(program.event_condition or {}) != FrozenMap(condition())
            or not native.native_closed_turn_result(
                program, ("trigger:", EVENT, "battlefield"), ((token.effect,), None, condition()),
                (CURRENT_ABILITY_FRAGMENT_COVERAGE,), TEMPLATE,
            )):
        raise ValueError("Grouped tap requires the exact controller condition and fixed token")
    return DEPENDENCIES


def collect_grouped_tap_triggers(host, contexts):
    """Collect one ordinary trigger occurrence per currently qualifying seat."""
    from .event_subscriptions import event_has_capability_subscriber

    if not event_has_capability_subscriber(host, EVENT, CAPABILITY):
        return ()

    from ..native_rules import native
    from ..trigger_processing import collect_trigger_items

    controllers = native.native_nontoken_merfolk_tap_controllers([
        (context["controller"], context["token"], context["subtypes"]) for context in contexts
    ])
    sources = sorted(host._semantic_event_sources(), key=lambda source: source.object_id)
    return [
        item for controller in controllers
        for item in collect_trigger_items(host, EVENT, {"controller": controller}, sources=sources)
    ]
