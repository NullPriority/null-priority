"""Exact end-of-combat results over the source's live combat counterparts."""

from ..end_combat_counterpart_model import (
    END_COMBAT_COUNTERPART_TEMPLATE, EndCombatCounterpartResult, EndCombatCounterpartSpec,
    end_combat_counterpart_condition,
)
from ..rules.capabilities import CapabilityRegistry
from ..rules.source_references import SourceReferenceSpec
from . import regex_working_set as re
from .gated_node import build_gated_triggered_node
from .fixed_public_event_trigger_bindings import FixedPublicEventBindingSpec
from .ir_model import OracleNode, OracleResidual, SourceSpan


def fixed_end_combat_counterpart_result(
    text: str, *, source_name: str,
) -> tuple[FixedPublicEventBindingSpec, EndCombatCounterpartSpec] | None:
    prefix = re.fullmatch(r"At end of combat, (?P<body>.+)", text.strip().removesuffix("."), re.I)
    if prefix is None:
        return None
    body = prefix["body"]
    match = re.fullmatch(
        r"(?P<result>destroy all creatures|put a -0/-2 counter on each creature) "
        r"blocking or blocked by (?P<source>.+)",
        body, re.I,
    )
    if match is None or (
        match["source"].casefold() != "this creature"
        and not SourceReferenceSpec(source_name).matches(match["source"])
    ):
        return None
    result = (
        EndCombatCounterpartResult.DESTROY if match["result"].casefold().startswith("destroy")
        else EndCombatCounterpartResult.PLACE_MINUS_ZERO_MINUS_TWO_COUNTER
    )
    return FixedPublicEventBindingSpec(
        event="step.begin", variant="end_combat_current_counterparts", body=body,
        template_id=END_COMBAT_COUNTERPART_TEMPLATE,
        mechanic="cr-603-handling-triggered-abilities",
        condition=end_combat_counterpart_condition(),
    ), EndCombatCounterpartSpec(result)


def end_combat_counterpart_node(
    *, node_id: str, line: str, material_line: str, span: SourceSpan, card_name: str,
    capability_registry: CapabilityRegistry | None, capability_profile: str,
    residuals: list[OracleResidual],
) -> OracleNode | None:
    template = fixed_end_combat_counterpart_result(material_line, source_name=card_name)
    if template is None:
        return None
    binding, spec = template
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=spec.capabilities,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event=binding.event,
        reason='End-of-combat counterparts require the live combat query and simultaneous result owners',
        template_id=binding.template_id, effects=(spec.to_effect(),), active_zone=binding.active_zone,
        event_condition=binding.condition, mechanics=(binding.mechanic, 'fixed-typed-event-effect-trigger'),
    )
