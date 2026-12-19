from __future__ import annotations

"""Closed Oracle lowering for one fixed positive Amass instruction."""

from dataclasses import dataclass
from ..native_rules import native
from typing import Any, Mapping

from ..amass import FixedAmassSpec, canonical_amass_subtype
from .fixed_numbers import fixed_number


@dataclass(frozen=True, slots=True)
class FixedAmassTemplate:
    spec: FixedAmassSpec

    @property
    def template_id(self) -> str:
        subtype = self.spec.subtype.casefold().replace(" ", "-")
        return f"amass-{subtype}-fixed-{self.spec.amount}-v1"

    @property
    def effects(self) -> tuple[Mapping[str, Any], ...]:
        return (
            {
                "op": "amass",
                "subtype": self.spec.subtype,
                "amount": self.spec.amount,
            },
        )

    @property
    def mechanics(self) -> tuple[str, ...]:
        return ("amass", "cr-111-tokens", "cr-122-counters")

    def compiled(
        self,
    ) -> tuple[
        str,
        tuple[Mapping[str, Any], ...],
        None,
        tuple[str, ...],
    ]:
        return self.template_id, self.effects, None, self.mechanics


def fixed_amass_effect_template(text: str) -> FixedAmassTemplate | None:
    """Parse exactly one unmodified fixed positive Amass action."""

    parsed = native.parse_fixed_amass(" ".join(text.split()), str.isdecimal)
    if parsed is None:
        return None
    subtype, count = parsed
    subtype = canonical_amass_subtype(subtype)
    amount = fixed_number(count)
    if subtype is None or amount <= 0:
        return None
    return FixedAmassTemplate(FixedAmassSpec(subtype=subtype, amount=amount))


def cast_amass_effect_template(binding, body):
    from ..cast_event_amounts import CAST_MANA_VALUE_MECHANIC
    from ..rules.amass_capability_shapes import cast_amass_condition, cast_amass_effect
    from ..scalar_effect_amount_model import SCALAR_AMOUNT_MECHANIC
    from ..replacement.immutable import FrozenMap

    if ((binding.event.value, binding.active_zone) != ("spell.cast", "battlefield")
            or FrozenMap(binding.event_condition or {}) != FrozenMap(cast_amass_condition())):
        return None
    subject = native.parse_cast_amass(" ".join(body.casefold().replace("’", "'").split()))
    subtype = canonical_amass_subtype(subject) if subject is not None else None
    if subtype is None:
        return None
    return ("controller-noncreature-cast-amass-mana-value-v1", (cast_amass_effect(subtype.title()),), None,
            ("amass", "cr-111-tokens", "cr-122-counters", SCALAR_AMOUNT_MECHANIC, CAST_MANA_VALUE_MECHANIC))


def compile_amass_then_hexproof_face(*, face_id, face_name, oracle_text, material_rows,
                                     trusted_mechanics, capability_registry, capability_profile, residuals):
    if len(material_rows) != 2 or not native.is_controller_and_permanents_turn_hexproof(material_rows[1][1]):
        return None
    amass = fixed_amass_effect_template(material_rows[0][1])
    if amass is None:
        return None
    from ..rules.all_player_turn_rules import controller_and_permanents_turn_hexproof_effects
    from ..rules.amass_capability_shapes import (
        AMASS_HEXPROOF_MECHANICS, AMASS_THEN_HEXPROOF_TEMPLATE, amass_then_hexproof_dependencies,
    )
    from .dependency_gate import explicit_capabilities_gate
    from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual

    effects = (*amass.effects, *controller_and_permanents_turn_hexproof_effects())
    gate = explicit_capabilities_gate(amass_then_hexproof_dependencies(effects, None),
        capability_registry=capability_registry, capability_profile=capability_profile)
    start, end = material_rows[0][2], material_rows[1][2]
    span = SourceSpan(start.start, end.end, start.line)
    residual_ids = (append_residual(
        residuals, kind="dependency_contract", text=oracle_text, span=span,
        reason="Amass and hexproof require their joint resolution authority", blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    node = OracleNode(node_id=f"{face_id}:n1", kind="spell_ability", text=oracle_text, span=span,
        active_zone="stack", event="resolve", effects=effects, mechanics=AMASS_HEXPROOF_MECHANICS,
        template_id=AMASS_THEN_HEXPROOF_TEMPLATE, lowerable=True, exact=not residual_ids,
        residual_ids=residual_ids, capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (), capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None)
    return OracleFaceIR(face_id=face_id, face_name=face_name, oracle_text=oracle_text,
                        nodes=(node,), residuals=tuple(residuals))


AMASSED_ARMY_RESULT_REF = "$amassed_army"


@dataclass(frozen=True, slots=True)
class AmassedArmyResultBinding:
    """Typed object-result binding for CR 701.47c ('the Army you amassed')."""

    object_id: str
    object_ref: str
    logical_object_id: str
    subtype: str

    def __post_init__(self) -> None:
        if any(
            type(value) is not str or not value
            for value in (self.object_id, self.object_ref, self.logical_object_id, self.subtype)
        ):
            raise ValueError("Amassed Army binding requires identity, ref, incarnation, and subtype")
        canonical = canonical_amass_subtype(self.subtype)
        if canonical is None:
            raise ValueError("Amassed Army binding requires a canonical creature subtype")
        object.__setattr__(self, "subtype", canonical.title())

    def to_dict(self) -> dict[str, str]:
        return {
            "object_id": self.object_id,
            "object_ref": self.object_ref,
            "logical_object_id": self.logical_object_id,
            "subtype": self.subtype,
        }


def bind_amassed_army_reference(
    binding: AmassedArmyResultBinding,
    effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Substitute '$amassed_army' placeholders in a follow-up effect mapping."""

    if not isinstance(binding, AmassedArmyResultBinding):
        raise ValueError("Amassed Army reference substitution requires a typed binding")
    if not isinstance(effect, Mapping):
        raise ValueError("Amassed Army follow-up effect must be a mapping")
    bound: dict[str, Any] = {}
    for key, value in effect.items():
        if value == AMASSED_ARMY_RESULT_REF:
            bound[key] = binding.object_ref
        else:
            bound[key] = value
    return bound


__all__ = [
    "AMASSED_ARMY_RESULT_REF",
    "AmassedArmyResultBinding",
    "FixedAmassTemplate",
    "bind_amassed_army_reference",
    "fixed_amass_effect_template",
]
