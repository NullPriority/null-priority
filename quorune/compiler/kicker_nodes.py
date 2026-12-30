from __future__ import annotations

from typing import Any

from ..kicker import (
    compile_fixed_kicked_entry,
    compile_fixed_mana_kicker,
    compile_positive_generic_kicker,
    supports_positive_generic_kicker,
    kicked_entry_handler_descriptor,
    kicker_cost_handler_descriptor,
    KICKED_ENTRY_CAPABILITY_ID,
    KICKER_CAPABILITY_ID,
    KICKER_MECHANIC_ID,
    KICKER_RUNTIME_EVENT,
    POSITIVE_GENERIC_KICKER_CAPABILITY,
)
from ..rules.capabilities import CapabilityRegistry
from .dependency_gate import explicit_capability_gate
from .ir_model import append_residual, OracleNode, OracleResidual, SourceSpan
from .oracle_source_text import without_parenthetical_reminder


def single_positive_generic_kicker_for_source(record, face_id):
    if not supports_positive_generic_kicker(record, face_id) or not any(
        keyword.casefold() == KICKER_MECHANIC_ID for keyword in record.keywords
    ):
        return None
    kicker_lines = tuple(
        (index, line) for index, line in enumerate(record.oracle_text.splitlines())
        if line.strip().casefold().startswith(("kicker ", "kicker—"))
    )
    if len(kicker_lines) != 1:
        return None
    (index, line), = kicker_lines
    return compile_positive_generic_kicker(
        material_line=without_parenthetical_reminder(line), oracle_line=line, line_index=index,
    )


def fixed_mana_kicker_keyword_node(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: SourceSpan,
    mechanics: tuple[str, ...],
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    residuals: list[OracleResidual],
    record: Any = None,
    face_id: str = "front",
    **_unused: Any,
) -> OracleNode | None:
    """Lower one ordinary-mana Kicker or exact positive generic X."""

    if mechanics != (KICKER_MECHANIC_ID,):
        return None
    from .nonmana_kicker import nonmana_kicker_keyword_node
    from ..paired_kicker import PAIRED_KICKER_CAPABILITY, paired_kicker_descriptor, paired_kicker_spec
    nonmana=nonmana_kicker_keyword_node(node_id=node_id,line=line,material_line=material_line,span=span,
        capability_registry=capability_registry,capability_profile=capability_profile,residuals=residuals)
    if nonmana is not None:return nonmana
    paired = paired_kicker_spec(material_line)
    spec = paired or compile_fixed_mana_kicker(
        material_line=material_line,
        oracle_line=line,
        line_index=span.line - 1,
    )
    if spec is None:
        variable = single_positive_generic_kicker_for_source(record, face_id)
        if variable is not None and variable.line_index == span.line - 1:
            spec = variable
    if spec is None:
        from .variable_kicker_effects_templates import variable_kicker_keyword_node
        vk_node = variable_kicker_keyword_node(
            node_id=node_id, line=line, material_line=material_line, span=span,
            record=record, capability_registry=capability_registry,
            capability_profile=capability_profile, residuals=residuals,
        )
        if vk_node is not None:
            return vk_node
    if spec is None:
        residual_id = append_residual(
            residuals,
            kind="keyword_grammar",
            text=line,
            span=span,
            reason="Kicker cost is outside the single fixed ordinary-mana grammar",
            blockers=(
                "multiple, and/or, variable, hybrid, Phyrexian, snow, and nonmana Kicker costs",
                "copied, granted, modified, and repeated Kicker instances",
            ),
        )
        return OracleNode(
            node_id=node_id,
            kind="keyword_ability",
            text=line,
            span=span,
            active_zone="all",
            event=KICKER_RUNTIME_EVENT,
            lowerable=False,
            exact=False,
            template_id="single-fixed-mana-kicker-residual-v1",
            mechanics=mechanics,
            residual_ids=(residual_id,),
        )
    gate = explicit_capability_gate(
        PAIRED_KICKER_CAPABILITY if paired is not None else (
            POSITIVE_GENERIC_KICKER_CAPABILITY if spec.has_positive_generic_x else KICKER_CAPABILITY_ID),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    residual_ids = (
        gate.blocked_residuals(
            residuals,
            text=line,
            span=span,
            reason="Kicker lacks trusted capability closure",
        )
    )
    return OracleNode(
        node_id=node_id,
        kind="keyword_ability",
        text=line,
        span=span,
        active_zone="all",
        event=KICKER_RUNTIME_EVENT,
        lowerable=True,
        exact=not residual_ids,
        template_id=("paired-fixed-mana-kicker-v1" if paired is not None else (
            "single-positive-generic-x-kicker-v2" if spec.has_positive_generic_x else "single-fixed-mana-kicker-v1")),
        handlers=(paired_kicker_descriptor(paired) if paired is not None else kicker_cost_handler_descriptor(spec),),
        runtime_coverage=("optional_additional_mana_cost", "kicked_cast_fact"),
        mechanics=mechanics,
        residual_ids=residual_ids,
        **gate.node_capabilities(closure_is_not_none=True),
    )


def fixed_kicked_entry_node(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: SourceSpan,
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    residuals: list[OracleResidual],
    **_unused: Any,
) -> OracleNode | None:
    """Lower the closed kicked counter-plus-keyword entry replacement."""

    if "was kicked" not in material_line.casefold():
        return None
    spec = compile_fixed_kicked_entry(material_line)
    if spec is None:
        from ..paired_kicker import PAIRED_KICKED_ENTRY_TEMPLATE, compile_paired_kicked_entry

        paired_entry = compile_paired_kicked_entry(material_line)
        if paired_entry is None:
            from .variable_kicker_effects_templates import variable_kicker_effect_node
            return variable_kicker_effect_node(
                node_id=node_id, line=line, material_line=material_line, span=span,
                capability_registry=capability_registry, capability_profile=capability_profile,
                residuals=residuals,
            )
        residual_id = append_residual(
            residuals,
            kind="replacement_effect",
            text=line,
            span=span,
            reason="paired kicked-entry replacement awaits runtime handler wiring",
            blockers=(
                "replacement.zone.paired-kicked-entry.v1 runtime handler",
                "ZoneChangeSubjectSnapshot.paired_kicker_paid",
                *(
                    ("GrantAffectedObjectAbility replacement operation",)
                    if paired_entry.granted_ability is not None
                    else ()
                ),
            ),
        )
        return OracleNode(
            node_id=node_id,
            kind="replacement_effect",
            text=line,
            span=span,
            active_zone="all",
            event="zone.change",
            lowerable=False,
            exact=False,
            template_id=f"{PAIRED_KICKED_ENTRY_TEMPLATE}-residual",
            mechanics=(KICKER_MECHANIC_ID,),
            residual_ids=(residual_id,),
        )
    gate = explicit_capability_gate(
        KICKED_ENTRY_CAPABILITY_ID,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    residual_ids = (
        gate.blocked_residuals(
            residuals,
            text=line,
            span=span,
            reason="fixed kicked entry lacks trusted capability closure",
        )
    )
    return OracleNode(
        node_id=node_id,
        kind="replacement_effect",
        text=line,
        span=span,
        active_zone="all",
        event="zone.change",
        lowerable=True,
        exact=not residual_ids,
        template_id="fixed-kicked-counter-keyword-entry-v1",
        handlers=(kicked_entry_handler_descriptor(spec),),
        runtime_coverage=(
            "kicked_cast_fact",
            "replacement_aware_entry_counters",
            "zone_object_entry_keyword",
        ),
        mechanics=(KICKER_MECHANIC_ID,),
        residual_ids=residual_ids,
        **gate.node_capabilities(closure_is_not_none=True),
    )


__all__ = ["fixed_kicked_entry_node", "fixed_mana_kicker_keyword_node"]
