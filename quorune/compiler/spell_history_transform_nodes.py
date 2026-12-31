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
from .gated_node import build_gated_triggered_node
from .ir_model import OracleNode, OracleResidual, SourceSpan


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
        return build_gated_triggered_node(
            node_id=node_id, line=line, span=span, gate=gate, residuals=residuals,
            event="step.begin", reason="Upkeep life threshold transform requires trusted capabilities",
            template_id="upkeep-all-life-threshold-transform-v1",
            effects=({"op": "transform", "card": "$source.zone_object",
                      "expected_transform_count": "$source.transform_count"},),
            event_condition={"field": "controller_upkeep_each_life_at_most_ten", "op": "eq", "value": True},
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition", SPELL_HISTORY_TRANSFORM_COVERAGE),
            mechanics=("cr-603-handling-triggered-abilities", "upkeep-all-life-threshold-transform"),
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
    return build_gated_triggered_node(
        node_id=node_id,
        line=line,
        span=span,
        gate=gate,
        residuals=residuals,
        event="step.begin",
        reason=(
            "Previous-turn self-transform requires its typed history "
            "and transform owners"
        ),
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
        closure_is_not_none=True,
    )


def paid_noncreature_counter_transform_node(
    *, node_id, line, material_line, span, card_name, capability_registry,
    capability_profile, residuals, **_,
):
    from ..rules.paid_noncreature_counter_transform import (
        COVERAGE, DEPENDENCIES, MECHANIC, TEMPLATE, event_condition, ordered_effects,
        TREASURE_COVERAGE, TREASURE_DEPENDENCIES, TREASURE_MECHANIC, TREASURE_TEMPLATE,
    )
    from ..fixed_token_production import treasure_token_effect
    from .oracle_source_text import without_ability_word_label

    source = SourceReferenceSpec(card_name).regex_pattern
    body = without_ability_word_label(material_line) or ""
    prefix = "Whenever you cast a noncreature spell, if at least four mana was spent to cast it, "
    if body.casefold() == (prefix + "create a Treasure token.").casefold():
        template, dependencies, coverage = TREASURE_TEMPLATE, TREASURE_DEPENDENCIES, TREASURE_COVERAGE
        effects = (treasure_token_effect(1),)
        mechanics = (TREASURE_MECHANIC, "cr-111-tokens")
    elif re.fullmatch(
        prefix + rf"put a \+1/\+1 counter on {source}\. Then if it has three or more \+1/\+1 counters on it, transform it\.",
        material_line, re.IGNORECASE,
    ):
        template, dependencies, coverage = TEMPLATE, DEPENDENCIES, COVERAGE
        effects, mechanics = ordered_effects(), (MECHANIC,)
    else:
        return None

    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=dependencies,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event="spell.cast",
        reason="The paid noncreature cast requires the committed occurrence and its complete result",
        template_id=template, effects=effects, event_condition=event_condition(),
        mechanics=mechanics, runtime_coverage=coverage,
    )


__all__ = ["paid_noncreature_counter_transform_node", "previous_turn_transform_trigger_node"]
