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
from .dependency_gate import explicit_capability_gate
from .ir_model import append_residual, OracleNode, OracleResidual, SourceSpan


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
    return template, {
        "handler_id": CREW_SADDLE_POWER_BONUS_HANDLER_ID if saddle else CREW_POWER_BONUS_HANDLER_ID,
        "schema_version": 1,
        "event": "characteristics.evaluate",
        "fragment": ability_fragment_to_dict(spec),
    }, spec.capability_id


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
        {
            "handler_id": CREW_SADDLE_TOUGHNESS_HANDLER if saddle else CREW_TOUGHNESS_HANDLER,
            "schema_version": 1,
            "event": "characteristics.evaluate",
            "fragment": ability_fragment_to_dict(spec),
        },
        spec.capability_id,
    )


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


def resolved_source_crew_spec(material_line):
    from ..crew import RESOLVED_CREW_CAPABILITY, RESOLVED_CREW_EVENT, RESOLVED_CREW_VARIANT
    from .public_event_binding_spec import public_event_binding as _spec

    match = re.fullmatch(
        r"Whenever this Vehicle becomes crewed, (?P<body>.+)",
        material_line, re.IGNORECASE,
    )
    if match is None:
        return None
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
    gate = explicit_capability_gate(
        CREW_CAPABILITY_ID,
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
                reason="ordinary Crew lacks trusted capability closure",
                blockers=gate.blockers,
            ),
        )
        if gate.blockers
        else ()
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
        capability_dependencies=gate.capabilities,
        capability_closure=(
            gate.closure.reachable if gate.closure is not None else ()
        ),
        capability_profile=(
            gate.closure.profile if gate.closure is not None else None
        ),
        capability_fingerprint=(
            gate.closure.fingerprint if gate.closure is not None else None
        ),
    )


__all__ = ["crew_power_bonus_handler", "ordinary_crew_keyword_node"]
