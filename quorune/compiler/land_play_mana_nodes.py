from __future__ import annotations

"""Compile the exact current-turn land-play alternative before generic mana rules."""

from ..land_play_mana_model import (
    LAND_PLAY_MANA_CAPABILITY, LAND_PLAY_MANA_HANDLER_ID, LandPlayActivatedManaSpec, LandPlayManaOutput,
)
from ..public_quantity_mana_abilities import compile_mana_activation_costs
from . import regex_working_set as re
from .activated_costs import activated_ability_cost
from .descriptor_template_common import descriptor_envelope
from .gated_node import build_gated_mana_node


_PRINTED = re.compile(
    r"Add \{(?P<ordinary>[WUBRGC])\}\. If you played a land this turn, add \{(?P<played>[WUBRGC])\} instead\.",
    re.IGNORECASE,
)


def compile_land_play_mana(ability):
    match = _PRINTED.fullmatch(" ".join(ability.effect_text.split()))
    if match is None:
        return None
    costs = compile_mana_activation_costs(ability)
    if costs is None:
        return None
    try:
        return LandPlayActivatedManaSpec(
            costs, LandPlayManaOutput(match["ordinary"].upper(), match["played"].upper()),
        )
    except ValueError:
        return None


def land_play_activated_mana_node(ability, node_id, line, span, capability_registry, capability_profile, residuals):
    spec = compile_land_play_mana(ability)
    if spec is None:
        return None
    return build_gated_mana_node(
        node_id=node_id,
        line=line,
        span=span,
        dependencies=(LAND_PLAY_MANA_CAPABILITY,),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        reason="Land-play mana lacks the typed current-turn history and output authority",
        template_id="activated-mana-land-play-output-v1",
        cost=activated_ability_cost(ability),
        handlers=(descriptor_envelope(
            LAND_PLAY_MANA_HANDLER_ID,
            "activate",
            ability=spec.to_dict(),
        ),),
        exact_uses_blockers=True,
    )
