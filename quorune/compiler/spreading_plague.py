"""Compiler lowering for Spreading Plague-style color-sharing entry destruction."""

from __future__ import annotations

from ..rules.spreading_plague import DEPENDENCIES, MECHANIC, effect_spec
from . import regex_working_set as re
from .gated_node import build_gated_triggered_node


_PATTERN = re.compile(
    r"Whenever a creature enters(?: the battlefield)?, "
    r"destroy all other creatures that share a color with it\. "
    r"They can['’]t be regenerated\.?",
    re.IGNORECASE,
)


def spreading_plague_node(
    *,
    node_id,
    line,
    material_line,
    span,
    capability_registry,
    capability_profile,
    residuals,
):
    normalized = " ".join(material_line.split())
    if _PATTERN.fullmatch(normalized) is None:
        return None
    return build_gated_triggered_node(
        node_id=node_id,
        line=line,
        span=span,
        dependencies=DEPENDENCIES,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        event="creature.enter",
        reason=(
            "Color-sharing entry destruction requires sealed entering-creature "
            "color matching and non-regenerable mass destruction authority."
        ),
        template_id="destroy-other-creatures-sharing-color-no-regen-v1",
        effects=(effect_spec(),),
        mechanics=(MECHANIC, "cr-105-colors", "cr-701-8-destroy"),
    )
