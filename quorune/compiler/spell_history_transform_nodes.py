from __future__ import annotations

"""Closed Oracle lowering for legacy upkeep self-transform triggers."""

from . import regex_working_set as re

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.capabilities import CapabilityRegistry
from ..rules.source_references import SourceReferenceSpec
from ..spell_history_transform_model import (
    PreviousTurnSpellCondition,
    SPELL_HISTORY_TRANSFORM_CAPABILITY_ID,
    SPELL_HISTORY_TRANSFORM_COVERAGE,
    SPELL_HISTORY_TRANSFORM_MECHANIC_ID,
    SpellHistoryTransformSpec,
)
from .dependency_gate import explicit_capabilities_gate, explicit_capability_gate
from .ir_model import OracleNode, OracleResidual, SourceSpan, append_residual


def previous_turn_transform_trigger_node(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: SourceSpan,
    card_name: str,
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    residuals: list[OracleResidual],
) -> OracleNode | None:
    """Lower exactly the two historical Innistrad spell-count wordings."""

    if " ".join(material_line.casefold().split()) == (
        "at the beginning of your upkeep, if each player has 10 or less life, transform this artifact."
    ):
        gate = explicit_capabilities_gate(
            ("trigger.condition.fixed_public_state", "permanent.transform.face_change"),
            capability_registry=capability_registry, capability_profile=capability_profile,
        )
        if gate.blockers:
            return None
        return OracleNode(
            node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
            event="step.begin", lowerable=True, exact=True, template_id="upkeep-all-life-threshold-transform-v1",
            effects=({"op": "transform", "card": "$source.zone_object",
                      "expected_transform_count": "$source.transform_count"},),
            event_condition={"field": "controller_upkeep_each_life_at_most_ten", "op": "eq", "value": True},
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition", SPELL_HISTORY_TRANSFORM_COVERAGE),
            mechanics=("cr-603-handling-triggered-abilities", "upkeep-all-life-threshold-transform"),
            residual_ids=(), capability_dependencies=gate.capabilities,
            capability_closure=gate.closure.reachable if gate.closure else (),
            capability_profile=gate.closure.profile if gate.closure else None,
            capability_fingerprint=gate.closure.fingerprint if gate.closure else None,
        )
    source_name = SourceReferenceSpec(card_name).regex_pattern
    match = re.fullmatch(
        rf"At the beginning of each upkeep, if (?P<condition>"
        rf"no spells were cast last turn|"
        rf"a player cast two or more spells last turn), "
        rf"transform (?P<source>this (?:creature|permanent)|{source_name})\.?",
        material_line.strip(),
        re.IGNORECASE,
    )
    if match is None:
        return None
    condition = (
        PreviousTurnSpellCondition.NO_SPELLS
        if match.group("condition").casefold().startswith("no spells")
        else PreviousTurnSpellCondition.ONE_PLAYER_TWO_OR_MORE
    )
    spec = SpellHistoryTransformSpec(condition=condition)
    gate = explicit_capability_gate(
        SPELL_HISTORY_TRANSFORM_CAPABILITY_ID,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    residual_ids = (
        (
            append_residual(
                residuals,
                kind="dependency_contract",
                text=line,
                span=span,
                reason=(
                    "Previous-turn self-transform requires its typed history "
                    "and transform owners"
                ),
                blockers=gate.blockers,
            ),
        )
        if gate.blockers
        else ()
    )
    closure = gate.closure
    return OracleNode(
        node_id=node_id,
        kind="triggered_ability",
        text=line,
        span=span,
        active_zone="battlefield",
        event="step.begin",
        lowerable=True,
        exact=not residual_ids,
        template_id=spec.template_id,
        effects=(spec.effect(),),
        event_condition=spec.event_condition(),
        runtime_coverage=(
            CURRENT_ABILITY_FRAGMENT_COVERAGE,
            "intervening_condition",
            SPELL_HISTORY_TRANSFORM_COVERAGE,
        ),
        mechanics=(
            "cr-603-handling-triggered-abilities",
            SPELL_HISTORY_TRANSFORM_MECHANIC_ID,
        ),
        residual_ids=residual_ids,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure is not None else (),
        capability_profile=closure.profile if closure is not None else None,
        capability_fingerprint=(
            closure.fingerprint if closure is not None else None
        ),
    )


def paid_noncreature_counter_transform_node(
    *, node_id, line, material_line, span, card_name, capability_registry,
    capability_profile, residuals, **_,
):
    from ..rules.paid_noncreature_counter_transform import (
        COVERAGE, DEPENDENCIES, MECHANIC, TEMPLATE, event_condition, ordered_effects,
    )

    source = SourceReferenceSpec(card_name).regex_pattern
    if re.fullmatch(
        rf"Whenever you cast a noncreature spell, if at least four mana was spent to cast it, "
        rf"put a \+1/\+1 counter on {source}\. Then if it has three or more \+1/\+1 counters on it, transform it\.",
        material_line, re.IGNORECASE,
    ) is None:
        return None
    gate = explicit_capabilities_gate(
        DEPENDENCIES, capability_registry=capability_registry, capability_profile=capability_profile,
    )
    rejected = ()
    if gate.blockers:
        rejected = (append_residual(
            residuals, kind="dependency_contract", text=line, span=span,
            reason="The paid noncreature cast requires the committed occurrence and its ordered transform",
            blockers=gate.blockers,
        ),)
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span,
        active_zone="battlefield", event="spell.cast", lowerable=True, exact=not rejected,
        template_id=TEMPLATE, effects=ordered_effects(), event_condition=event_condition(),
        runtime_coverage=COVERAGE, mechanics=(MECHANIC,), residual_ids=rejected,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


__all__ = ["paid_noncreature_counter_transform_node", "previous_turn_transform_trigger_node"]
