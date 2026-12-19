"""Activated mana that pays {X}, {T}, Sacrifice self for X colored mana."""
from __future__ import annotations

from dataclasses import dataclass, replace
import re

from . import storage_mana

CAPABILITY = "mana.activated.paid_x_combination"
HANDLER = "ability.activated.mana.paid-x-combination.v1"
OUTPUT = "paid_x_combination:WUBRG"
COLORS = "WUBRG"

_COST_RE = re.compile(
    r"\{X\}, \{T\}, Sacrifice this (?:artifact|battle|creature|enchantment|land|permanent|planeswalker)"
)
_EFFECT_RE = re.compile(r"Add X mana in any combination of colors\.?")


def is_ability(ability) -> bool:
    return getattr(ability, "dynamic_mana_output", None) == OUTPUT


def _has_forbidden_fields(ability) -> bool:
    return bool(
        ability.untap_source
        or ability.choices
        or ability.exile_source
        or ability.discard_source
        or ability.life_payment
        or ability.energy_payment
        or ability.mana_cost_options
        or ability.uncompiled_costs
        or ability.fixed_mana_outputs
        or ability.fixed_mana_result
        or ability.color_set_mana_output
        or ability.activation_limit
        or ability.activation_conditions
        or ability.target_schema
        or ability.announced_x_minimum
        or ability.generic_reduction_per_legendary_creature
        or ability.power_up
        or ability.forecast
        or ability.reconfigure
        or ability.boast
        or ability.mill_library_cost
        or ability.granting_attachment_payment
        or ability.source_counter_placement_cost
        or ability.source_counter_removal_cost is not None
        or ability.crew_threshold is not None
        or ability.saddle_threshold is not None
        or ability.ability_local_mana_reduction
        or ability.variable_colored_reveal_price
        or ability.exile_library_top
        or ability.library_search_types
        or ability.exert_source
        or ability.discard_hand
        or ability.source_library_bottom
        or ability.source_hand_return
        or ability.loyalty_x
        or ability.loyalty_delta is not None
        or ability.announced_energy_reanimation
        or ability.sorcery_speed
        or ability.waterbend
        or ability.random_discard_payment
        or ability.mana_spend_restriction
        or ability.linked_exile_mana_value
    )


def _matches_printed_text(ability) -> bool:
    cost_text = " ".join(ability.cost_text.split())
    effect_text = " ".join(ability.effect_text.split())
    return bool(_COST_RE.fullmatch(cost_text) and _EFFECT_RE.fullmatch(effect_text))


def validate_ability(ability) -> None:
    if (
        not is_ability(ability)
        or not ability.mana_ability
        or ability.zones != ("battlefield",)
        or not ability.tap_source
        or not ability.sacrifice_source
        or sum(ability.mana.values()) != 0
        or ability.complex_symbols
        or ability.announced_x_symbols != 1
        or _has_forbidden_fields(ability)
        or not _matches_printed_text(ability)
    ):
        raise ValueError("Invalid paid-X combination mana ability")


def specialize(ability):
    if is_ability(ability):
        validate_ability(ability)
        return ability
    if (
        not ability.mana_ability
        or ability.zones != ("battlefield",)
        or not ability.tap_source
        or not ability.sacrifice_source
        or sum(ability.mana.values()) != 0
        or ability.complex_symbols != ("X",)
        or ability.announced_x_symbols is not None
        or ability.dynamic_mana_output is not None
        or _has_forbidden_fields(ability)
        or not _matches_printed_text(ability)
    ):
        return None
    bound = replace(
        ability,
        complex_symbols=(),
        announced_x_symbols=1,
        dynamic_mana_output=OUTPUT,
    )
    validate_ability(bound)
    return bound


def split(x, output):
    return storage_mana.split(COLORS, x, output)


@dataclass(frozen=True, slots=True)
class PaidXCombinationManaSpec:
    ability: object

    def __post_init__(self):
        validate_ability(self.ability)

    def to_dict(self):
        return self.ability.to_dict()

    def to_activated_ability(self):
        return self.ability


def compile_node(ability, node_id, line, span, capability_registry, capability_profile, residuals):
    from ..compiler.activated_costs import activated_ability_cost, activated_ability_cost_capabilities
    from ..compiler.dependency_gate import explicit_capabilities_gate
    from ..compiler.ir_model import OracleNode, append_residual

    if not ability.mana_ability:
        return None
    try:
        bound = specialize(ability)
    except ValueError:
        return None
    if bound is None:
        return None
    gate = explicit_capabilities_gate(
        (CAPABILITY, storage_mana.CAPABILITY, *activated_ability_cost_capabilities(bound)),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    residual_ids = (
        append_residual(
            residuals,
            kind="dependency_contract",
            text=line,
            span=span,
            reason="Paid-X combination mana requires its announced-X mana capability",
            blockers=gate.blockers,
        ),
    ) if gate.blockers else ()
    return bound, OracleNode(
        node_id=node_id,
        kind="mana_ability",
        text=line,
        span=span,
        active_zone="battlefield",
        event="activate",
        lowerable=True,
        exact=not gate.blockers,
        template_id="paid-x-combination-mana-v1",
        cost=activated_ability_cost(bound),
        handlers=(
            {
                "handler_id": HANDLER,
                "schema_version": 1,
                "event": "activate",
                "ability": bound.to_dict(),
            },
        ),
        mechanics=(),
        residual_ids=residual_ids,
        capability_dependencies=gate.capabilities,
        capability_closure=gate.closure.reachable if gate.closure else (),
        capability_profile=gate.closure.profile if gate.closure else None,
        capability_fingerprint=gate.closure.fingerprint if gate.closure else None,
    )
