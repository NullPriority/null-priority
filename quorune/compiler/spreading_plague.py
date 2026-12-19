"""Compiler lowering for Spreading Plague-style color-sharing entry destruction."""

from __future__ import annotations

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.spreading_plague import CAPABILITY, DEPENDENCIES, MECHANIC, effect_spec
from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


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
    gate = explicit_capabilities_gate(
        DEPENDENCIES,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    blocked = (
        append_residual(
            residuals,
            kind="dependency_contract",
            text=line,
            span=span,
            reason=(
                "Color-sharing entry destruction requires sealed entering-creature "
                "color matching and non-regenerable mass destruction authority."
            ),
            blockers=gate.blockers,
        ),
    ) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id,
        kind="triggered_ability",
        text=line,
        span=span,
        active_zone="battlefield",
        event="creature.enter",
        lowerable=True,
        exact=not blocked,
        template_id="destroy-other-creatures-sharing-color-no-regen-v1",
        effects=(effect_spec(),),
        mechanics=(MECHANIC, "cr-105-colors", "cr-701-8-destroy"),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
