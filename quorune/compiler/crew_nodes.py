from __future__ import annotations

from . import regex_working_set as re

from ..ability_fragment_primitives import (
    CREW_POWER_BONUS_HANDLER_ID, CREW_SADDLE_POWER_BONUS_HANDLER_ID, CrewPowerBonusSpec,
    CREW_TOUGHNESS_HANDLER, CREW_SADDLE_TOUGHNESS_HANDLER, CrewToughnessSpec,
)
from ..ability_fragments import ability_fragment_to_dict
from ..crew import (
    CREW_CAPABILITY_ID,
    CREW_MECHANIC_ID,
    compile_ordinary_crew_ability,
    ordinary_crew_handler_descriptor,
)
from ..rules.capabilities import CapabilityRegistry
from .activated_costs import activated_ability_cost
from .dependency_gate import explicit_capabilities_gate, explicit_capability_gate
from .descriptor_template_common import descriptor_envelope
from .ir_model import append_residual, OracleNode, OracleResidual, SourceSpan


def crew_prohibition_handler(text: str):
    """Exact source-local restriction. Granting other objects remains distinct."""
    if not re.fullmatch(r"This creature can['\u2019]t crew Vehicles\.?", text, re.IGNORECASE):
        return None
    from ..crew import CREW_PROHIBITION_HANDLER, CREW_PROHIBITION_CAPABILITY, CrewProhibitionSpec

    return "cant-crew-vehicles-v1", descriptor_envelope(
        CREW_PROHIBITION_HANDLER,
        "characteristics.evaluate",
        fragment=ability_fragment_to_dict(CrewProhibitionSpec()),
    ), CREW_PROHIBITION_CAPABILITY


def crew_power_bonus_handler(text: str):
    """Compile a complete fixed self-relative Crew or Crew-and-Saddle clause."""
    match = re.fullmatch(
        r"This creature (?P<saddle>saddles Mounts and )?crews Vehicles "
        r"as though its power were (?P<amount>[1-9][0-9]*) greater\.?",
        text, re.IGNORECASE,
    )
    if match is None:
        return None
    saddle = match["saddle"] is not None
    spec = CrewPowerBonusSpec(int(match["amount"]), schema_version=2 if saddle else 1, saddle_mounts=saddle)
    template = "crew-and-saddle-power-bonus-v1" if saddle else "crew-power-bonus-v1"
    return template, descriptor_envelope(
        CREW_SADDLE_POWER_BONUS_HANDLER_ID if saddle else CREW_POWER_BONUS_HANDLER_ID,
        "characteristics.evaluate",
        fragment=ability_fragment_to_dict(spec),
    ), spec.capability_id


def crew_toughness_handler(text: str):
    """Compile a current self ability to read toughness for a Crew or Saddle cost."""
    match = re.fullmatch(
        r"This creature (?P<saddle>saddles Mounts and )?crews Vehicles "
        r"using its toughness rather than its power\.?",
        text, re.IGNORECASE,
    )
    if match is None:
        return None
    saddle = match["saddle"] is not None
    spec = CrewToughnessSpec(saddle_mounts=saddle)
    return (
        "crew-and-saddle-toughness-contribution-v1" if saddle else "crew-toughness-contribution-v1",
        descriptor_envelope(
            CREW_SADDLE_TOUGHNESS_HANDLER if saddle else CREW_TOUGHNESS_HANDLER,
            "characteristics.evaluate",
            fragment=ability_fragment_to_dict(spec),
        ),
        spec.capability_id,
    )


def self_vehicle_animation_template(text):
    """Lower a self-Vehicle animation line to the shared additive type result."""
    if re.fullmatch(r"This Vehicle becomes an artifact creature until end of turn\.?", text, re.IGNORECASE) is None:
        return None
    from ..rules.crew_capability_shapes import SELF_VEHICLE_ANIMATION_MECHANIC, self_vehicle_animation_effect

    return ("self-vehicle-animation-v1", (self_vehicle_animation_effect(),), None,
            (SELF_VEHICLE_ANIMATION_MECHANIC, "cr-611-continuous-effects"))


def targeted_vehicle_animation_template(text):
    """Lower a printed Vehicle target to the shared additive type result."""
    match = re.fullmatch(
        r"(?P<subject>Target Vehicle(?: you control)?|Another target Vehicle you control|"
        r"Up to one other target Vehicle you control) becomes an artifact creature until end of turn\.?",
        text, re.IGNORECASE,
    )
    if match is None:
        return None
    from ..rules.crew_capability_shapes import VEHICLE_ANIMATION_MECHANIC, vehicle_animation_effect
    from .direct_target import direct_permanent_target_spec

    subject = match["subject"].casefold()
    optional = subject.startswith("up to one ")
    if optional:
        subject = "another target vehicle you control"
    spec = direct_permanent_target_spec(subject)
    if spec is None:
        return None
    schema = spec.to_target_schema()
    if optional:
        del schema["count"]
        schema["up_to"] = 1
    return ("targeted-vehicle-animation-v1", (vehicle_animation_effect(),), schema,
            (VEHICLE_ANIMATION_MECHANIC, "cr-115-targets", "cr-611-continuous-effects"))


def contributor_bonus_node(*, node_id, line, material_line, span,
                           capability_registry, capability_profile, residuals):
    """Crew and saddle refer to the cost contributor, before the ability resolves."""
    crew = "Whenever this creature crews a Vehicle, that Vehicle "
    both = ("Whenever this creature saddles a Mount or crews a Vehicle during your main phase, "
            "that Mount or Vehicle ")
    include_saddle = material_line.startswith(both)
    if not include_saddle and not material_line.startswith(crew):
        return None
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules import crew_capability_shapes as rules
    from .fixed_target_effect_sequences import fixed_source_characteristics_effect_template
    from .gated_node import build_gated_triggered_node

    result = material_line.removeprefix(both if include_saddle else crew)
    if not result.startswith(("gets ", "gains ")) or not result.endswith(" until end of turn."):
        return None
    # Parse only the characteristic change. Its subject comes from the paid event.
    bonus = fixed_source_characteristics_effect_template(
        "this creature " + result, source_is_permanent=True, source_card_types=("creature",),
    )
    if bonus is None or len(bonus.keywords) > 1:
        return None
    condition = rules.contributor_bonus_condition(include_saddle=include_saddle)
    try:
        effect = rules.contributor_bonus_effect(
            power=bonus.power, toughness=bonus.toughness,
            keywords=tuple(keyword.casefold() for keyword in bonus.keywords),
        )
        dependencies = rules.contributor_bonus_dependencies(condition=condition, effects=(effect,))
    except ValueError:
        return None
    if not dependencies:
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, residuals=residuals,
        capability_registry=capability_registry, capability_profile=capability_profile,
        dependencies=dependencies, template_id=rules.CONTRIBUTOR_BONUS_TEMPLATE,
        event=rules.CONTRIBUTOR_BONUS_EVENT, event_condition=condition, effects=(effect,),
        mechanics=("cr-603-handling-triggered-abilities", "cr-611-continuous-effects"),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, rules.CONTRIBUTOR_BONUS_MECHANIC),
        reason="This contribution needs the actual crew or saddle payment and the original paid permanent",
    )


_FIRST_CREW_COPY = re.compile(
    r"Whenever this Vehicle becomes crewed for the first time each turn, "
    r"(?P<body>until end of turn, this Vehicle becomes a copy of target nonlegendary creature that crewed it "
    r"this turn, except it['’]s 4/3, it['’]s a Vehicle artifact in addition to its other types, and it has flying\.)",
    re.IGNORECASE,
)


def first_crew_copy_spec(material_line):
    from ..crew import CREW_RESOLVED_COPY_CAPABILITY, FIRST_CREW_COPY_VARIANT, RESOLVED_CREW_EVENT
    from ..rules.temporary_self_copy import FIRST_CREW_COPY_CONDITION, FIRST_CREW_COPY_TEMPLATE
    from .public_event_binding_spec import public_event_binding as _spec

    match = _FIRST_CREW_COPY.fullmatch(material_line)
    if match is None:
        return None
    return _spec(RESOLVED_CREW_EVENT, FIRST_CREW_COPY_VARIANT, match["body"], FIRST_CREW_COPY_TEMPLATE,
                 "cr-603-handling-triggered-abilities", condition=FIRST_CREW_COPY_CONDITION,
                 capabilities=(CREW_RESOLVED_COPY_CAPABILITY,))


def first_crew_copy_result(binding):
    from ..crew import FIRST_CREW_COPY_VARIANT
    from ..rules.temporary_self_copy import FIRST_CREW_COPY_TEMPLATE, first_crew_copy_effect, first_crew_copy_target_schema

    if binding.variant != FIRST_CREW_COPY_VARIANT:
        return None
    return (FIRST_CREW_COPY_TEMPLATE, (first_crew_copy_effect(),),
            first_crew_copy_target_schema(), ("cr-115-targets",))


def resolved_source_crew_spec(material_line):
    from ..crew import RESOLVED_CREW_CAPABILITY, RESOLVED_CREW_EVENT, RESOLVED_CREW_VARIANT
    from .public_event_binding_spec import public_event_binding as _spec

    match = re.fullmatch(
        r"Whenever this Vehicle becomes crewed, (?P<body>.+)",
        material_line, re.IGNORECASE,
    )
    if match is None:
        return first_crew_copy_spec(material_line)
    result = targeted_vehicle_animation_template(match["body"])
    if result is None or not result[2].get("source_exclusion"):
        return None
    return _spec(RESOLVED_CREW_EVENT, RESOLVED_CREW_VARIANT, match["body"],
                 "fixed-source-crew-resolution-trigger-v1", "cr-603-handling-triggered-abilities",
                 condition={"field": "card", "op": "eq", "value": "$source.ref"},
                 capabilities=(RESOLVED_CREW_CAPABILITY,))


def ordinary_crew_keyword_node(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: SourceSpan,
    mechanics: tuple[str, ...],
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    residuals: list[OracleResidual],
) -> OracleNode | None:
    """Lower one source-spanned printed ``Crew N`` activation."""

    if mechanics != (CREW_MECHANIC_ID,):
        return None
    spec = compile_ordinary_crew_ability(
        material_line=material_line,
        oracle_line=line,
        line_index=span.line - 1,
    )
    if spec is None:
        residual_id = append_residual(
            residuals,
            kind="unsupported_crew_cost",
            text=line,
            span=span,
            reason="Crew is outside the closed fixed nonnegative power grammar",
            blockers=(
                "variable or nonnumeric Crew thresholds",
                "alternative or additional Crew costs",
                "Crew permission and prohibition modifiers",
                "granted, copied, removed, or text-changing Crew",
            ),
        )
        return OracleNode(
            node_id=node_id,
            kind="activated_ability",
            text=line,
            span=span,
            active_zone="battlefield",
            event="activate",
            lowerable=False,
            exact=False,
            template_id="ordinary-crew-residual-v1",
            mechanics=mechanics,
            residual_ids=(residual_id,),
        )
    req_caps = (CREW_CAPABILITY_ID,)
    if spec.once_each_turn:
        from ..activation_usage import ACTIVATION_ONCE_PER_TURN_CAPABILITY
        req_caps = (CREW_CAPABILITY_ID, ACTIVATION_ONCE_PER_TURN_CAPABILITY)
    gate = explicit_capabilities_gate(
        req_caps,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    residual_ids = (
        gate.blocked_residuals(
            residuals,
            text=line,
            span=span,
            reason="ordinary Crew lacks trusted capability closure",
        )
    )
    return OracleNode(
        node_id=node_id,
        kind="activated_ability",
        text=line,
        span=span,
        active_zone="battlefield",
        event="activate",
        lowerable=True,
        exact=not residual_ids,
        template_id="ordinary-crew-activation-v1",
        cost=activated_ability_cost(spec.to_activated_ability()),
        effects=(
            {
                "op": "add_types_until_end_of_turn",
                "card": "$source.zone_object",
                "types": ["Artifact", "Creature"],
            },
        ),
        handlers=(ordinary_crew_handler_descriptor(spec),),
        mechanics=mechanics,
        residual_ids=residual_ids,
        **gate.node_capabilities(closure_is_not_none=True),
    )


def first_crew_combat_draw_nodes(*, record, face_id, node_id, line, material_line,
        span, source_name, trusted_mechanics, capability_registry, capability_profile,
        residuals, compile_inner, effect_template, trigger_effect_template, trigger_node, **scope):
    """Bind a fixed-count first Crew result to one separately compiled draw grant."""
    material_line_for = scope["material_line_for"]
    from .attached_granted_ability_nodes import attached_granted_ability_plan
    from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number
    from ..crew import RESOLVED_CREW_EVENT
    from ..rules.crew_capability_shapes import (
        FIRST_CREW_DRAW_CAPABILITIES, FIRST_CREW_DRAW_TEMPLATE, first_crew_draw_condition,
        first_crew_draw_grant,
    )
    from ..rules.source_references import SourceReferenceSpec

    match = re.fullmatch(
        rf'Whenever (?P<source>.+?) becomes crewed for the first time each turn, '
        rf'if it was crewed by exactly (?P<count>{FIXED_COUNT_PATTERN}) creatures, it gains '
        rf'"(?P<child>Whenever this creature deals combat damage to a player, '
        rf'draw (?:{FIXED_COUNT_PATTERN}) cards?\.?)" until end of turn\.',
        material_line, re.IGNORECASE,
    )
    if match is None or (match["source"].casefold() != "this vehicle"
                         and not SourceReferenceSpec(source_name).matches(match["source"])):
        return None
    count = fixed_number(match["count"])
    if count < 1:
        return None
    quoted = match["child"]
    start = line.find(quoted)
    if start < 0:
        return None
    child_span = SourceSpan(span.start + start, span.start + start + len(quoted), span.line)
    invalid_child = []
    fields = dict(node_id=f"{node_id}:granted", line=quoted, material_line=material_line_for(quoted + ("" if quoted.endswith(".") else ".")),
        span=child_span, card_name="Granted creature", trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=invalid_child)
    child = compile_inner(**fields, type_line="Creature — Fixture", keywords=(),
                          effect_template=effect_template, trigger_effect_template=trigger_effect_template)
    if child is None and not invalid_child:
        child = trigger_node(**fields, effect_template=trigger_effect_template)
    if child is None or not child.exact or invalid_child:
        return None
    plan = attached_granted_ability_plan(node=child, quoted_text=quoted,
        oracle_id=record.oracle_id, face_id=face_id, source_line=span.line,
        card_name="Granted creature", keywords=())
    if plan is None or plan.node_kind != "granted_triggered_ability":
        return None
    from .gated_node import build_gated_triggered_node
    from dataclasses import replace

    outer = build_gated_triggered_node(
        node_id=node_id,
        line=line,
        span=span,
        dependencies=(*FIRST_CREW_DRAW_CAPABILITIES, *child.capability_dependencies),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        event=RESOLVED_CREW_EVENT,
        reason="The first Crew result requires its actual payment history and complete temporary granted ability",
        template_id=FIRST_CREW_DRAW_TEMPLATE,
        event_condition=first_crew_draw_condition(count),
        effects=(first_crew_draw_grant(plan.fragment),),
        mechanics=("cr-603-handling-triggered-abilities", "cr-611-continuous-effects"),
    )
    return outer, replace(child, kind=plan.node_kind, text=quoted, span=child_span)


__all__ = ["crew_power_bonus_handler", "ordinary_crew_keyword_node"]
