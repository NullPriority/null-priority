from __future__ import annotations

from dataclasses import dataclass
from . import regex_working_set as re
from typing import Any, Iterable, Mapping, Sequence

from ..bloodthirst import BLOODTHIRST_MECHANIC, BloodthirstSpec
from ..aura import is_enchant_keyword_line, parse_enchant_line
from ..enchant_spec import TypedEnchantSpec
from ..ability_fragments import parse_protection_line
from ..characteristic_fragments import characteristic_quantity_capabilities
from ..rules.attachment_actions import fixed_equip_ability_spec
from .ward_cost_templates import fixed_ward_spec
from .keyword_templates import printed_keyword_parts
from ..death_return import PERSIST_KEYWORD, UNDYING_KEYWORD
from ..rules.capabilities import (
    CapabilityClosure,
    CapabilityRegistry,
    capability_covered_mechanics,
    capability_dependencies_for_node,
)

from .ir_model import OracleResidual, SourceSpan, append_residual


_PROWESS_MECHANIC = "prowess"
_AFTERLIFE_MECHANIC = "afterlife"


@dataclass(frozen=True, slots=True)
class DependencyGate:
    blockers: tuple[str, ...]
    capabilities: tuple[str, ...] = ()
    closure: CapabilityClosure | None = None


    def node_capabilities(self, *, closure_is_not_none: bool = False) -> dict[str, Any]:
        """Project this gate's exact capability closure into OracleNode fields."""
        closure = self.closure
        has_closure = closure is not None if closure_is_not_none else bool(closure)
        return {
            "capability_dependencies": self.capabilities,
            "capability_closure": closure.reachable if has_closure else (),
            "capability_profile": closure.profile if has_closure else None,
            "capability_fingerprint": closure.fingerprint if has_closure else None,
        }

    def blocked_residuals(
        self,
        residuals: list[OracleResidual],
        *,
        text: str,
        span: SourceSpan,
        reason: str,
        kind: str = "dependency_contract",
    ) -> tuple[str, ...]:
        """Append the canonical diagnostic only when this gate has blockers."""
        if not self.blockers:
            return ()
        return (
            append_residual(
                residuals,
                kind=kind,
                text=text,
                span=span,
                reason=reason,
                blockers=self.blockers,
            ),
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class BloodthirstGate(DependencyGate):
    """Bind the parsed printed value to the closure requested for that line."""

    material_line: str
    spec: BloodthirstSpec


def dependency_gate(
    *,
    mechanics: Iterable[str],
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    trusted_mechanics: frozenset[str],
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    cost_schema: Mapping[str, Any] | None = None,
    explicit_capabilities: Iterable[str] = (),
) -> DependencyGate:
    mechanic_ids = tuple(str(value).casefold() for value in mechanics)
    capabilities = tuple(
        sorted(
            {
                *capability_dependencies_for_node(
                    effects=effects,
                    target_schema=target_schema,
                    mechanic_ids=mechanic_ids,
                    cost_schema=cost_schema,
                ),
                *(str(value) for value in explicit_capabilities),
                *characteristic_quantity_capabilities(effects),
            }
        )
    )
    if capability_registry is not None and capabilities:
        closure = capability_registry.closure(
            capabilities,
            profile=capability_profile,
        )
        covered = set(capability_covered_mechanics(capabilities))
        unmapped = sorted(set(mechanic_ids) - trusted_mechanics - covered)
        return DependencyGate(
            blockers=(
                *(f"capability:{blocker}" for blocker in closure.blockers),
                *(f"mechanic:{mechanic}" for mechanic in unmapped),
            ),
            capabilities=capabilities,
            closure=closure,
        )
    blockers = tuple(
        f"mechanic:{mechanic}"
        for mechanic in sorted(set(mechanic_ids) - trusted_mechanics)
    )
    if capability_registry is None and capabilities and target_schema:
        from ..rules.opponent_graveyard_trigger_return import ARRIVAL_CAPABILITY, ARRIVAL_SCHEMA

        from ..stack_spell_copy_model import STACK_SPELL_COPY_CAPABILITY
        from ..token_copy_recipes import TOKEN_COPY_BATCH_CAPABILITY

        paired_copy = ("fixed-nonrepeating-modal" in mechanic_ids
                       and STACK_SPELL_COPY_CAPABILITY in capabilities
                       and TOKEN_COPY_BATCH_CAPABILITY in capabilities)
        if paired_copy or (ARRIVAL_SCHEMA in target_schema and ARRIVAL_CAPABILITY in capabilities):
            missing = explicit_capabilities_gate(
                capabilities, capability_registry=None, capability_profile=capability_profile,
            )
            return DependencyGate(blockers=(*blockers, *missing.blockers), capabilities=missing.capabilities)
    if capability_registry is None and capabilities:
        from ..bounded_hand_cast_model import HIDDEN_HAND_GUESS_CAPABILITY
        from ..public_zone_moves import TARGET_PLAYER_COMMANDER_RETURN_CAPABILITY
        from ..rules.controller_private_top_exile_model import EACH_PRIVATE_TOP_MECHANIC
        from ..rules.directional_control import DONATION_CAPABILITY, DONATION_MECHANIC

        if (EACH_PRIVATE_TOP_MECHANIC in mechanic_ids
                or (DONATION_MECHANIC in mechanic_ids and DONATION_CAPABILITY in capabilities)):
            missing = explicit_capabilities_gate(
                capabilities, capability_registry=None, capability_profile=capability_profile,
            )
            return DependencyGate(blockers=(*blockers, *missing.blockers), capabilities=missing.capabilities)

        from ..rules.clash import CLASH_CAPABILITY
        from ..rules.entry_return_capability_shapes import ARTIFACT_RETURN_CAPABILITY
        from ..rules.damage_permanent_recipients import FILTERED_DAMAGE_DESTROY_CAPABILITY
        from ..rules.source_counter_distribution import LIFE_GAINED_COUNTER_CAPABILITY
        from ..rules.monarch_capability_shapes import CONTROLLER_MONARCH_UPKEEP_TOKEN_CAPABILITY
        from ..rules.temporary_copy_subject import REVEALED_TOP_COPY_CAPABILITY
        from ..targeted_graveyard_cast_model import PAID_RELATIVE_CAST_CAPABILITY
        from ..turn_skip_model import UPKEEP_SKIP_CAPABILITY

        if (CLASH_CAPABILITY in capabilities or LIFE_GAINED_COUNTER_CAPABILITY in capabilities
                or ARTIFACT_RETURN_CAPABILITY in capabilities
                or FILTERED_DAMAGE_DESTROY_CAPABILITY in capabilities
                or UPKEEP_SKIP_CAPABILITY in capabilities
                or PAID_RELATIVE_CAST_CAPABILITY in capabilities
                or CONTROLLER_MONARCH_UPKEEP_TOKEN_CAPABILITY in capabilities
                or REVEALED_TOP_COPY_CAPABILITY in capabilities
                or HIDDEN_HAND_GUESS_CAPABILITY in capabilities
                or TARGET_PLAYER_COMMANDER_RETURN_CAPABILITY in capabilities):
            missing = explicit_capabilities_gate(
                capabilities, capability_registry=None, capability_profile=capability_profile,
            )
            return DependencyGate(blockers=(*blockers, *missing.blockers), capabilities=missing.capabilities)
    return DependencyGate(blockers=blockers)


def explicit_capability_gate(
    capability: str,
    *,
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
) -> DependencyGate:
    return explicit_capabilities_gate(
        (capability,),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def explicit_capabilities_gate(
    capabilities: Iterable[str],
    *,
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
) -> DependencyGate:
    required = tuple(sorted(set(capabilities)))
    if not required:
        return DependencyGate(blockers=())
    if capability_registry is None:
        return DependencyGate(
            blockers=tuple(f"capability:{value}" for value in required),
            capabilities=required,
        )
    closure = capability_registry.closure(
        required, profile=capability_profile
    )
    return DependencyGate(
        blockers=tuple(
            f"capability:{blocker}" for blocker in closure.blockers
        ),
        capabilities=required,
        closure=closure,
    )


def _bloodthirst_dependency_gate(
    mechanics: tuple[str, ...],
    material_line: str,
    *,
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
) -> DependencyGate | None:
    if mechanics != (BLOODTHIRST_MECHANIC,):
        return None
    spec = BloodthirstSpec.parse(material_line)
    if spec is not None:
        gate = explicit_capabilities_gate(
            spec.capabilities,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        return BloodthirstGate(
            blockers=gate.blockers,
            capabilities=gate.capabilities,
            closure=gate.closure,
            material_line=material_line,
            spec=spec,
        )
    return DependencyGate(
        blockers=("mechanic:bloodthirst-unsupported-wording",),
        capabilities=("counter.producer.bloodthirst",),
    )


def _ward_dependency_gate(
    mechanics: tuple[str, ...],
    material_line: str,
    *,
    trusted_mechanics: frozenset[str],
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    source_name: str | None = None,
) -> DependencyGate | None:
    if "ward" not in mechanics:
        return None
    ward_parts = tuple(
        part.strip()
        for part in printed_keyword_parts(material_line)
        if part.strip().casefold().startswith("ward")
    )
    specs = tuple(fixed_ward_spec(part, source_name=source_name) for part in ward_parts)
    if (
        len(ward_parts) != mechanics.count("ward")
        or not ward_parts
        or any(spec is None for spec in specs)
    ):
        return DependencyGate(
            blockers=("mechanic:ward-unsupported-cost",),
            capabilities=("trigger.keyword.ward.fixed_generic",),
        )
    from ..rules.blight_model import BLIGHT_CAPABILITY

    ward_capabilities = tuple(spec.capability_id for spec in specs if spec is not None)
    if any(spec is not None and spec.waterbend_cost is not None for spec in specs):
        ward_capabilities = (*ward_capabilities, "cost.waterbend.fixed")
    if any(spec is not None and spec.blight_amount is not None for spec in specs):
        ward_capabilities = (*ward_capabilities, BLIGHT_CAPABILITY)
    ward_gate = explicit_capabilities_gate(
        ward_capabilities,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    other_mechanics = tuple(mechanic for mechanic in mechanics if mechanic != "ward")
    other_gate = _protection_dependency_gate(
        material_line, other_mechanics,
        trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    ) or dependency_gate(
        mechanics=other_mechanics,
        effects=(),
        target_schema=None,
        trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    combined_gate = explicit_capabilities_gate(
        (*ward_gate.capabilities, *other_gate.capabilities),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    return DependencyGate(
        blockers=tuple(
            dict.fromkeys(
                (
                    *combined_gate.blockers,
                    *ward_gate.blockers,
                    *other_gate.blockers,
                )
            )
        ),
        capabilities=combined_gate.capabilities,
        closure=combined_gate.closure,
    )


def _spell_cast_trigger_dependency_gate(
    mechanics: tuple[str, ...],
    material_line: str,
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
) -> DependencyGate | None:
    if mechanics not in {(_CASCADE_MECHANIC,), (_PROWESS_MECHANIC,)}:
        return None
    mechanic = mechanics[0]
    capability_id = f"trigger.keyword.{mechanic}"
    if material_line.strip().rstrip(".").casefold() == mechanic:
        return explicit_capability_gate(
            capability_id,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
    return DependencyGate(
        blockers=(f"mechanic:{mechanic}-unsupported-wording",),
        capabilities=(capability_id,),
    )


def _enchant_dependency_gate(
    material_line: str,
    *,
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
) -> DependencyGate | None:
    enchant_spec = parse_enchant_line(material_line)
    from ..rules.enchant_public_state import public_state_enchant_spec_dependencies
    public_state = public_state_enchant_spec_dependencies(enchant_spec)
    if public_state:
        return explicit_capabilities_gate(public_state, capability_registry=capability_registry,
            capability_profile=capability_profile)
    if enchant_spec is not None:
        return explicit_capability_gate(
            (
                "attachment.aura.typed_restriction"
                if isinstance(enchant_spec, TypedEnchantSpec)
                else "attachment.aura.simple_object"
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
    if is_enchant_keyword_line(material_line):
        # The keyword is structurally represented; its exact restriction
        # remains one source-spanned residual from the Enchant compiler.
        return DependencyGate(blockers=())
    return None


def _protection_dependency_gate(
    material_line: str,
    mechanics: tuple[str, ...],
    *,
    trusted_mechanics: frozenset[str],
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
) -> DependencyGate | None:
    protection_parts = tuple(
        part.strip()
        for part in printed_keyword_parts(material_line)
        if part.strip().casefold().startswith("protection from ")
    )
    if (
        "protection" not in mechanics
        or len(protection_parts) != mechanics.count("protection")
        or not all(parse_protection_line(part) for part in protection_parts)
    ):
        return None
    protection_gate = explicit_capability_gate(
        "protection.typed.debt",
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    other_gate = dependency_gate(
        mechanics=(
            mechanic for mechanic in mechanics if mechanic != "protection"
        ),
        effects=(),
        target_schema=None,
        trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    combined_gate = explicit_capabilities_gate(
        (*protection_gate.capabilities, *other_gate.capabilities),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    return DependencyGate(
        blockers=tuple(
            dict.fromkeys(
                (
                    *combined_gate.blockers,
                    *protection_gate.blockers,
                    *other_gate.blockers,
                )
            )
        ),
        capabilities=combined_gate.capabilities,
        closure=combined_gate.closure,
    )


def _dedicated_lowering_keyword_gate(
    *,
    material_line: str,
    mechanics: tuple[str, ...],
) -> DependencyGate | None:
    if mechanics == (_AFTERLIFE_MECHANIC,):
        return DependencyGate(
            blockers=("mechanic:afterlife-dedicated-lowering-required",),
            capabilities=("trigger.keyword.afterlife.fixed",),
        )
    if "fortify" in mechanics:
        return DependencyGate(blockers=("mechanic:fortify-dedicated-lowering-required",))
    if mechanics == ("epic",):
        from ..rules.epic import EPIC_CAPABILITY, parse_epic_line

        blocker = (
            "mechanic:epic-dedicated-lowering-required"
            if parse_epic_line(material_line)
            else "mechanic:epic-unsupported-wording"
        )
        return DependencyGate(blockers=(blocker,), capabilities=(EPIC_CAPABILITY,))
    if mechanics == ("haunt",):
        from ..rules.haunt import HAUNT_CAPABILITY, parse_haunt_line

        blocker = (
            "mechanic:haunt-dedicated-lowering-required"
            if parse_haunt_line(material_line)
            else "mechanic:haunt-unsupported-wording"
        )
        return DependencyGate(blockers=(blocker,), capabilities=(HAUNT_CAPABILITY,))
    if mechanics == ("aura swap",):
        from ..rules.aura_swap import AURA_SWAP_CAPABILITY, parse_aura_swap_line

        blocker = (
            "mechanic:aura-swap-dedicated-lowering-required"
            if parse_aura_swap_line(material_line) is not None
            else "mechanic:aura-swap-unsupported-wording"
        )
        return DependencyGate(blockers=(blocker,), capabilities=(AURA_SWAP_CAPABILITY,))
    if mechanics == ("transfigure",):
        from ..rules.transfigure import TRANSFIGURE_CAPABILITY, parse_transfigure_line

        blocker = (
            "mechanic:transfigure-dedicated-lowering-required"
            if parse_transfigure_line(material_line) is not None
            else "mechanic:transfigure-unsupported-wording"
        )
        return DependencyGate(blockers=(blocker,), capabilities=(TRANSFIGURE_CAPABILITY,))
    return None


def _counter_keyword_dependency_gate(
    mechanics: tuple[str, ...],
    material_line: str,
    *,
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
) -> DependencyGate | None:
    if mechanics == (_FABRICATE_MECHANIC,):
        matches = tuple(
            part
            for part in material_line.rstrip(".").split(",")
            if re.fullmatch(
                r"Fabricate\s+[1-9]\d*\.?",
                part.strip(),
                re.IGNORECASE,
            )
        )
        if len(matches) == 1:
            return explicit_capability_gate(
                "counter.producer.fabricate",
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
        return DependencyGate(
            blockers=("mechanic:fabricate-unsupported-wording",),
            capabilities=("counter.producer.fabricate",),
        )
    if mechanics == (_EVOLVE_MECHANIC,):
        instances = tuple(
            part
            for part in material_line.rstrip(".").split(",")
            if part.strip().casefold() == _EVOLVE_MECHANIC
        )
        if instances:
            return explicit_capabilities_gate(
                ("counter.producer.evolve", "counter.producer.fixed_effect"),
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
        return DependencyGate(
            blockers=("mechanic:evolve-unsupported-wording",),
            capabilities=("counter.producer.evolve",),
        )
    if mechanics in {(_PERSIST_MECHANIC,), (_UNDYING_MECHANIC,)}:
        mechanic = mechanics[0]
        if material_line.strip().rstrip(".").casefold() == mechanic:
            return explicit_capability_gate(
                f"counter.producer.{mechanic}",
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
        return DependencyGate(
            blockers=(f"mechanic:{mechanic}-unsupported-wording",),
            capabilities=(f"counter.producer.{mechanic}",),
        )
    return None


def keyword_dependency_gate(
    *,
    material_line: str,
    mechanics: tuple[str, ...],
    trusted_mechanics: frozenset[str],
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    source_name: str | None = None,
) -> DependencyGate:
    """Select a reviewed keyword capability before generic mechanic gating."""

    dedicated_gate = _dedicated_lowering_keyword_gate(
        material_line=material_line,
        mechanics=mechanics,
    )
    if dedicated_gate is not None:
        return dedicated_gate
    if "space sculptor" in mechanics:
        from ..rules.sectors import SCULPTOR_KEYWORD
        if mechanics != (SCULPTOR_KEYWORD,) or material_line.strip().removesuffix(".").casefold() != SCULPTOR_KEYWORD:
            return DependencyGate(blockers=("mechanic:space-sculptor-unsupported-wording",))
        return explicit_capability_gate(
            "state.sector.space_sculptor", capability_registry=capability_registry,
            capability_profile=capability_profile,
        )

    equip = fixed_equip_ability_spec(material_line)
    if mechanics == ("equip",) and equip is not None:
        if equip.requires_catalog:
            return DependencyGate(blockers=('mechanic:equip-nonmana-dedicated-lowering-required',),
                capabilities=(equip.capability_id,))
        return explicit_capability_gate(
            equip.capability_id,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
    if mechanics == (_DREDGE_MECHANIC,) and re.fullmatch(
        r"Dredge\s+[1-9]\d*\.?",
        material_line,
        re.IGNORECASE,
    ):
        return explicit_capability_gate(
            "zone.draw.library_to_hand",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
    if bloodthirst := _bloodthirst_dependency_gate(
        mechanics,
        material_line,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    ):
        return bloodthirst
    if counter_gate := _counter_keyword_dependency_gate(
        mechanics,
        material_line,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    ):
        return counter_gate
    spell_cast_trigger = _spell_cast_trigger_dependency_gate(
        mechanics, material_line, capability_registry, capability_profile
    )
    if spell_cast_trigger is not None:
        return spell_cast_trigger
    if ward := _ward_dependency_gate(
        mechanics,
        material_line,
        trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        source_name=source_name,
    ):
        return ward
    if mechanics == ("enchant",):
        enchant_gate = _enchant_dependency_gate(
            material_line,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        if enchant_gate is not None:
            return enchant_gate
    protection_gate = _protection_dependency_gate(
        material_line,
        mechanics,
        trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    if protection_gate is not None:
        return protection_gate
    return dependency_gate(
        mechanics=mechanics,
        effects=(),
        target_schema=None,
        trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


__all__ = [
    "BloodthirstGate",
    "DependencyGate",
    "dependency_gate",
    "explicit_capabilities_gate",
    "explicit_capability_gate",
    "keyword_dependency_gate",
]

_DREDGE_MECHANIC = "dredge"
_CASCADE_MECHANIC = "cascade"
_FABRICATE_MECHANIC = "fabricate"
_EVOLVE_MECHANIC = "evolve"
_PERSIST_MECHANIC = PERSIST_KEYWORD
_UNDYING_MECHANIC = UNDYING_KEYWORD
