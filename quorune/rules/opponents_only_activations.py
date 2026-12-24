"""Closed opponents-only activated ability results reusing existing ops."""
from __future__ import annotations

from collections.abc import Mapping
import re

from ..activation_condition_model import (
    PUBLIC_ACTIVATION_CAPABILITY,
    PublicActivationTiming,
    public_activation_program_timing,
)
from ..replacement.immutable import FrozenMap

DESTROY_SELF_AURA_TEMPLATE = "destroy-self-aura-v1"
DESTROY_SELF_AURA_MECHANIC = "destroy-self-aura"
DESTROY_SELF_AURA_EFFECTS = (
    {"op": "destroy", "card": "$source.zone_object"},
)
DESTROY_SELF_AURA_DEPS = (
    PUBLIC_ACTIVATION_CAPABILITY,
    "permanent.destroy.effect",
    "zone.change.destination_replacement",
)

GOAT_STEAL_TEMPLATE = "draw-gain-control-source-minus-counter-v1"
GOAT_STEAL_MECHANIC = "draw-gain-control-source-minus-counter"
GOAT_STEAL_EFFECTS = (
    {"op": "draw", "player": "$controller", "count": 1, "private": True},
    {"op": "change_control", "card": "$source.zone_object", "controller": "$controller"},
    {"op": "place_counters", "card": "$source.zone_object", "counter": "-1/-1", "amount": 1, "source": "$source"},
)
GOAT_STEAL_DEPS = (
    PUBLIC_ACTIVATION_CAPABILITY,
    "zone.draw.library_to_hand",
    "continuous.control.fixed_resolution",
    "counter.producer.fixed_effect",
)

_DESTROY_AURA_RE = re.compile(r"Destroy this Aura\.?", re.I)
_GOAT_STEAL_RE = re.compile(
    r"Draw a card\. Gain control of this creature and put a -1/-1 counter on it\.?",
    re.I,
)


def compile_result(text: str, *, public_timing: PublicActivationTiming | None):
    if public_timing is None or not public_timing.opponents_only:
        return None
    cleaned = " ".join(text.strip().split())
    if public_timing.is_sorcery:
        cleaned = re.sub(r"\s*Activate only as a sorcery\.?$", "", cleaned, flags=re.I)
    if _DESTROY_AURA_RE.fullmatch(cleaned):
        return (DESTROY_SELF_AURA_TEMPLATE, DESTROY_SELF_AURA_EFFECTS, None, (DESTROY_SELF_AURA_MECHANIC,))
    if _GOAT_STEAL_RE.fullmatch(cleaned):
        return (GOAT_STEAL_TEMPLATE, GOAT_STEAL_EFFECTS, None, (GOAT_STEAL_MECHANIC,))
    return None


def activation_gate(*, effects, active_zone, cost_schema, target_schema, mechanics, capability_registry, capability_profile):
    from ..compiler.dependency_gate import DependencyGate, explicit_capabilities_gate

    if DESTROY_SELF_AURA_MECHANIC in mechanics:
        if (
            active_zone != "battlefield"
            or target_schema is not None
            or not isinstance(cost_schema, Mapping)
            or tuple(FrozenMap(e) for e in effects) != tuple(FrozenMap(e) for e in DESTROY_SELF_AURA_EFFECTS)
        ):
            return DependencyGate(blockers=("capability:permanent.destroy.effect",))
        return explicit_capabilities_gate(
            DESTROY_SELF_AURA_DEPS,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
    if GOAT_STEAL_MECHANIC in mechanics:
        if (
            active_zone != "battlefield"
            or target_schema is not None
            or not isinstance(cost_schema, Mapping)
            or tuple(FrozenMap(e) for e in effects) != tuple(FrozenMap(e) for e in GOAT_STEAL_EFFECTS)
        ):
            return DependencyGate(blockers=("capability:continuous.control.fixed_resolution",))
        return explicit_capabilities_gate(
            GOAT_STEAL_DEPS,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
    return None


def is_closed_program(program) -> bool:
    if (
        getattr(program, "event", None) != "activate"
        or getattr(program, "active_zone", None) != "battlefield"
        or getattr(program, "target_schema", None) is not None
        or not isinstance(getattr(program, "cost_schema", None), Mapping)
        or len(getattr(program, "handlers", ())) != 1
        or getattr(program, "event_condition", None) is not None
        or getattr(program, "trigger_limit", None) is not None
    ):
        return False
    try:
        timing = public_activation_program_timing(program)
    except ValueError:
        return False
    if timing is None or not timing.opponents_only:
        return False
    effects = tuple(FrozenMap(e) for e in program.effects)
    deps = set(program.capability_dependencies)
    if effects == tuple(FrozenMap(e) for e in DESTROY_SELF_AURA_EFFECTS):
        return set(DESTROY_SELF_AURA_DEPS) <= deps
    if effects == tuple(FrozenMap(e) for e in GOAT_STEAL_EFFECTS):
        return set(GOAT_STEAL_DEPS) <= deps
    return False
