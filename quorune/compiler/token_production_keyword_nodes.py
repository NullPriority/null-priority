from __future__ import annotations

"""Closed keyword lowering for token-producing triggered abilities."""

from . import regex_working_set as re

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..fixed_token_production import (
    AFTERLIFE_CAPABILITY_ID,
    AFTERLIFE_MECHANIC_ID,
    FIXED_TOKEN_PRODUCTION_MECHANIC_ID,
    FixedAfterlifeSpec,
)
from ..rules.capabilities import CapabilityRegistry
from .dependency_gate import explicit_capability_gate
from .ir_model import OracleNode, OracleResidual, SourceSpan, append_residual


def fixed_afterlife_keyword_node(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: SourceSpan,
    mechanics: tuple[str, ...],
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    residuals: list[OracleResidual],
    **_unused: object,
) -> OracleNode | None:
    """Lower one canonical positive fixed Afterlife instance."""

    if mechanics != (AFTERLIFE_MECHANIC_ID,):
        return None
    match = re.fullmatch(
        r"Afterlife (?P<count>[1-9]\d*)\.?",
        material_line.strip(),
        re.IGNORECASE,
    )
    spec = None
    if match is not None:
        try:
            spec = FixedAfterlifeSpec(int(match.group("count")))
        except ValueError:
            spec = None
    gate = explicit_capability_gate(
        AFTERLIFE_CAPABILITY_ID,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    blockers = (
        gate.blockers
        if spec is not None
        else ("fixed positive Afterlife count from one to twenty",)
    )
    residual_ids = (
        (
            append_residual(
                residuals,
                kind=(
                    "dependency_contract"
                    if spec is not None
                    else "keyword_grammar"
                ),
                text=line,
                span=span,
                reason=(
                    "Afterlife depends on its typed death-trigger token owner"
                    if spec is not None
                    else "Afterlife count is outside the fixed positive grammar"
                ),
                blockers=blockers,
            ),
        )
        if blockers
        else ()
    )
    closure = gate.closure
    return OracleNode(
        node_id=node_id,
        kind="triggered_ability",
        text=line,
        span=span,
        active_zone="battlefield",
        event="permanent.graveyard.self",
        lowerable=spec is not None,
        exact=spec is not None and not residual_ids,
        template_id=(
            "afterlife-fixed-token-trigger-v1" if spec is not None else None
        ),
        effects=((spec.effect(),) if spec is not None else ()),
        runtime_coverage=(
            (CURRENT_ABILITY_FRAGMENT_COVERAGE,)
            if spec is not None
            else ()
        ),
        mechanics=(
            AFTERLIFE_MECHANIC_ID,
            FIXED_TOKEN_PRODUCTION_MECHANIC_ID,
            "cr-111-tokens",
            "cr-603-handling-triggered-abilities",
        ),
        residual_ids=residual_ids,
        **gate.node_capabilities(closure_is_not_none=True),
    )


def fixed_populate_keyword_node(*, node_id: str, line: str, material_line: str, span: SourceSpan,
                               mechanics: tuple[str, ...], capability_registry: CapabilityRegistry | None,
                               capability_profile: str, **_unused: object) -> OracleNode | None:
    from .token_copy_templates import token_copy_recipe_template
    from .dependency_gate import dependency_gate
    if mechanics != ("populate",):
        return None
    template = token_copy_recipe_template(material_line, source_name="Generic Source")
    if template is None:
        return None
    gate = dependency_gate(mechanics=template.mechanics, effects=(template.effect,), target_schema=None,
        trusted_mechanics=frozenset(), capability_registry=capability_registry, capability_profile=capability_profile)
    if gate.blockers or gate.closure is None:
        return None
    return OracleNode(node_id=node_id, kind="spell_ability", text=line, span=span, active_zone="stack",
        event="resolve", lowerable=True, exact=True, template_id=template.template_id, effects=(template.effect,),
        mechanics=template.mechanics, capability_dependencies=gate.capabilities, capability_closure=gate.closure.reachable,
        capability_profile=gate.closure.profile, capability_fingerprint=gate.closure.fingerprint)


def fixed_token_action_keyword_node(**values):
    if values['mechanics'] in {('manifest',), ('manifest dread',)}:
        from .manifest_templates import manifest_keyword_node
        return manifest_keyword_node(**values)
    return fixed_populate_keyword_node(**values)


__all__ = ["fixed_afterlife_keyword_node", "fixed_populate_keyword_node", "fixed_token_action_keyword_node"]
