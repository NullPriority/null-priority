from __future__ import annotations

"""Source-incarnation maintenance on entry or a fixed turn step."""

from dataclasses import dataclass
from . import regex_working_set as re
from typing import Any, Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..continuous_conditions import (
    FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD, FIXED_PUBLIC_STATE_INTERVENING_COVERAGE,
    FixedPublicStateConditionSpec,
)
from ..public_history_query_model import public_history_query_dependencies
from ..rules.capabilities import CapabilityRegistry
from ..rules.source_references import SourceReferenceSpec, source_self_permanent_type
from ..source_maintenance import SourceMaintenanceSpec, SOURCE_MAINTENANCE_MECHANIC, controller_upkeep_condition
from ..fixed_effect_payment import ENTRY_PERMANENT_TAP_PAYMENT_VERSION, FIXED_EFFECT_PAYMENT_MECHANIC, FixedEffectPaymentSpec
from ..object_predicate import ObjectQuerySpec
from .fixed_effect_payment_templates import fixed_effect_payment_spec
from .dependency_gate import explicit_capabilities_gate
from .fixed_counter_trigger_nodes import FIXED_PUBLIC_STATE_INTERVENING_CAPABILITY
from .ir_model import OracleNode, OracleResidual, SourceSpan, append_residual
from .public_history_conditions import fixed_public_history_condition


_STEP = re.compile(r"At the beginning of (?P<step>your upkeep|your end step|each upkeep|the end step), (?P<body>.+)", re.I)
_ENTRY = re.compile(r"When (?P<subject>.+?) enters, (?P<body>.+)", re.I)
_ATTACKS_OR_BLOCKS = re.compile(r"Whenever (?P<subject>.+?) attacks or blocks, (?P<body>.+)", re.I)
_CONDITIONAL_BODY = re.compile(r"if (?P<condition>[^,]+), (?P<body>sacrifice .+)", re.I)
_BODY = re.compile(r"sacrifice (?P<subject>.+?)(?: unless you (?P<payment>.+?))?\.?$", re.I)
_UPKEEP_TAP = re.compile(r"tap this creature unless you (?P<payment>pay [1-9][0-9]* life)\.?$", re.I)
_REQUIRED_CREATURE = re.compile(r"sacrifice a creature[.] If you can['’]t, sacrifice (?P<source>.+?)[.]$", re.I)


@dataclass(frozen=True, slots=True)
class SourceMaintenanceTemplate:
    spec: SourceMaintenanceSpec
    event: str
    condition: Mapping[str, Any] | None
    history_condition: FixedPublicStateConditionSpec | None = None
    extra_capabilities: tuple[str, ...] = ()
    extra_mechanics: tuple[str, ...] = ()


def source_maintenance_template(text: str, *, card_name: str) -> SourceMaintenanceTemplate | None:
    stripped = text.strip()
    step = _STEP.fullmatch(stripped)
    entry = _ENTRY.fullmatch(stripped) if step is None else None
    attacks_or_blocks = _ATTACKS_OR_BLOCKS.fullmatch(stripped) if (step is None and entry is None) else None
    match = step or entry or attacks_or_blocks
    if match is None:
        return None
    reference = SourceReferenceSpec(card_name)
    def is_source(subject: str) -> bool:
        return source_self_permanent_type(subject) is not None or reference.matches(subject)
    if (entry is not None or attacks_or_blocks is not None) and not is_source(match["subject"]):
        return None
    body_text = match["body"]
    if step is not None and step["step"].casefold() == "your upkeep":
        required = _REQUIRED_CREATURE.fullmatch(body_text)
        if required is not None and is_source(required["source"]):
            return SourceMaintenanceTemplate(
                SourceMaintenanceSpec.creature_sacrifice_with_source_fallback(), "step.begin", controller_upkeep_condition(),
            )
    tap = _UPKEEP_TAP.fullmatch(body_text) if step is not None and step["step"].casefold() == "your upkeep" else None
    if tap is not None:
        price = fixed_effect_payment_spec(tap["payment"])
        if price is not None:
            return SourceMaintenanceTemplate(
                SourceMaintenanceSpec(price, decline="tap"), "step.begin", _maintenance_step_condition("your upkeep"),
            )
    guarded = _CONDITIONAL_BODY.fullmatch(body_text) if step is not None else None
    history_condition = None
    if guarded is not None:
        history_condition = fixed_public_history_condition(guarded["condition"])
        if history_condition is None:
            return None
        body_text = guarded["body"]
    body = _BODY.fullmatch(body_text)
    if body is None or not (
        is_source(body["subject"])
        or (entry is not None or attacks_or_blocks is not None) and body["subject"].casefold() == "it"
    ):
        return None
    payment_text = body["payment"]
    if entry is not None and payment_text is not None and payment_text.casefold() == "tap an untapped permanent you control":
        payment = FixedEffectPaymentSpec("tap", schema_version=ENTRY_PERMANENT_TAP_PAYMENT_VERSION,
            predicate=ObjectQuerySpec(zones=("battlefield",), controller="$controller", tapped=False))
    else:
        payment = fixed_effect_payment_spec(payment_text) if payment_text is not None else None
    if body["payment"] is not None and (payment is None or history_condition is not None):
        return None
    spec = SourceMaintenanceSpec(payment)
    if entry is not None:
        return SourceMaintenanceTemplate(spec, "permanent.enter.self", None)
    if attacks_or_blocks is not None:
        return SourceMaintenanceTemplate(
            spec,
            "creature.attacks",
            {"event_subscriptions": [
                {"event": "creature.attacks", "condition": {"field": "card", "op": "eq", "value": "$source.ref"}},
                {"event": "creature.blocks", "condition": {"field": "card", "op": "eq", "value": "$source.ref"}},
            ]},
            extra_capabilities=("trigger.subscription.fixed_multi_event",),
            extra_mechanics=("trigger-event-normalized-public-action",),
        )
    return SourceMaintenanceTemplate(spec, "step.begin", _maintenance_step_condition(
        step["step"].casefold(), history_condition,
    ), history_condition)


def _maintenance_step_condition(variant, history_condition=None):
    conditions = [{"field": "step", "op": "eq", "value": "upkeep" if "upkeep" in variant else "end_step"}]
    if variant.startswith("your"):
        conditions.insert(0, {"field": "player", "op": "eq", "value": "$source.controller"})
    if history_condition is not None:
        conditions.append({
            "field": FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD,
            "op": "truthy", "value": True, "condition": history_condition.to_dict(),
        })
    return {"all": conditions}


def source_maintenance_node(*, node_id: str, line: str, material_line: str,
    span: SourceSpan, card_name: str, capability_registry: CapabilityRegistry | None,
    capability_profile: str, residuals: list[OracleResidual]) -> OracleNode | None:
    template = source_maintenance_template(material_line, card_name=card_name)
    if template is None:
        return None
    dependencies = (*template.spec.capabilities, *template.extra_capabilities)
    coverage = ()
    if template.spec.payment is not None and template.spec.payment.schema_version == ENTRY_PERMANENT_TAP_PAYMENT_VERSION:
        coverage = (CURRENT_ABILITY_FRAGMENT_COVERAGE,)
    if template.history_condition is not None:
        dependencies = (*dependencies, FIXED_PUBLIC_STATE_INTERVENING_CAPABILITY,
                        *public_history_query_dependencies(template.history_condition.to_dict()))
        coverage = (CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition", FIXED_PUBLIC_STATE_INTERVENING_COVERAGE)
    gate = explicit_capabilities_gate(dependencies,
        capability_registry=capability_registry, capability_profile=capability_profile)
    residual_ids = ()
    if gate.blockers:
        residual_ids = (append_residual(residuals, kind="dependency_contract", text=line,
            span=span, reason="source maintenance requires verified fixed payment and default-result owners", blockers=gate.blockers),)
    closure = gate.closure
    return OracleNode(node_id=node_id, kind="triggered_ability", text=line, span=span,
        active_zone="battlefield", event=template.event, event_condition=template.condition,
        lowerable=True, exact=not residual_ids, template_id="fixed-source-maintenance-v1",
        effects=(template.spec.effect(),), runtime_coverage=coverage, mechanics=(SOURCE_MAINTENANCE_MECHANIC,
            FIXED_EFFECT_PAYMENT_MECHANIC, *template.extra_mechanics, "cr-603-handling-triggered-abilities"),
        residual_ids=residual_ids, capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None)
