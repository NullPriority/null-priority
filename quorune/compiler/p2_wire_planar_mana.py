"""Compiler face wiring for P2 family ``p2-planar-mana``.

Wires the residual nodes on:
- Fractured Powerstone: ``{T}: Roll the planar die. Activate only as a sorcery.``
- Ichor Elixir: ``If you would roll one or more planar dice, instead roll that many planar dice plus one and ignore one.``

Already-exact nodes are left completely untouched:
- Fractured Powerstone ``{T}: Add {C}.``
- Ichor Elixir ``{T}: Add {C}{C}.``
- Eldrazi Temple (both mana abilities are already exact under baseline compilation)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_planar_mana import (
    is_extra_planar_die_ignore_one_clause,
    is_roll_planar_die_clause,
)
from .ir_model import OracleFaceIR, OracleNode
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler, rewrite_residual_nodes

FRACTURED_POWERSTONE_NAME = "Fractured Powerstone"
ICHOR_ELIXIR_NAME = "Ichor Elixir"

FRACTURED_POWERSTONE_CAPABILITY = "random.planar_die.activated_sorcery_roll"
ICHOR_ELIXIR_CAPABILITY = "random.planar_die.extra_roll_ignore_one"

FRACTURED_POWERSTONE_DEPS: tuple[str, ...] = (FRACTURED_POWERSTONE_CAPABILITY,)
ICHOR_ELIXIR_DEPS: tuple[str, ...] = (ICHOR_ELIXIR_CAPABILITY,)

FRACTURED_POWERSTONE_TEMPLATE_ID = "planar-die-activated-sorcery-roll-v1"
ICHOR_ELIXIR_TEMPLATE_ID = "planar-die-extra-roll-ignore-one-v1"

FRACTURED_POWERSTONE_EFFECT = {
    "op": "roll_planar_die",
    "timing": "sorcery",
    "counts_as_special_action": False,
    "planar_die_version": 1,
}
ICHOR_ELIXIR_EFFECT = {
    "op": "planar_die_extra_roll_ignore_one",
    "extra_rolls": 1,
    "ignore_count": 1,
    "planar_die_version": 1,
}


def _match_fractured_powerstone(node: OracleNode, material_line_for: Any) -> bool:
    if node.kind != "activated_ability" or ":" not in node.text:
        return False
    effect_part = material_line_for(node.text.split(":", 1)[1].strip())
    return is_roll_planar_die_clause(effect_part)


def _match_ichor_elixir(node: OracleNode, material_line_for: Any) -> bool:
    if node.kind != "replacement_effect":
        return False
    return is_extra_planar_die_ignore_one_clause(material_line_for(node.text))


_FRACTURED_POWERSTONE_SPECS: tuple[NodeWireSpec, ...] = (
    NodeWireSpec(
        kind="activated_ability",
        active_zone="battlefield",
        event=None,
        template_id=FRACTURED_POWERSTONE_TEMPLATE_ID,
        effects=(FRACTURED_POWERSTONE_EFFECT,),
        capability_deps=FRACTURED_POWERSTONE_DEPS,
        mechanics=(
            "planar-die-activated-sorcery-roll",
            "cr-602-activating-abilities",
            "cr-901-9-planar-die",
        ),
        reason=(
            "Fractured Powerstone requires trusted sorcery-speed planar die "
            "activation support."
        ),
        matcher=_match_fractured_powerstone,
    ),
)

_ICHOR_ELIXIR_SPECS: tuple[NodeWireSpec, ...] = (
    NodeWireSpec(
        kind="replacement_effect",
        active_zone="battlefield",
        event=None,
        template_id=ICHOR_ELIXIR_TEMPLATE_ID,
        effects=(ICHOR_ELIXIR_EFFECT,),
        capability_deps=ICHOR_ELIXIR_DEPS,
        mechanics=(
            "planar-die-extra-roll-ignore-one",
            "cr-614-replacement-effects",
            "cr-901-9-planar-die",
        ),
        reason=(
            "Ichor Elixir requires trusted planar die extra-roll-and-ignore-one "
            "replacement support."
        ),
        matcher=_match_ichor_elixir,
    ),
)


def _compile_fractured_powerstone_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=FRACTURED_POWERSTONE_NAME,
        node_specs=_FRACTURED_POWERSTONE_SPECS,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def _compile_ichor_elixir_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=ICHOR_ELIXIR_NAME,
        node_specs=_ICHOR_ELIXIR_SPECS,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    build_face_handler(FRACTURED_POWERSTONE_NAME, _FRACTURED_POWERSTONE_SPECS),
    build_face_handler(ICHOR_ELIXIR_NAME, _ICHOR_ELIXIR_SPECS),
)

__all__ = [
    "FRACTURED_POWERSTONE_CAPABILITY",
    "FRACTURED_POWERSTONE_DEPS",
    "FRACTURED_POWERSTONE_EFFECT",
    "FRACTURED_POWERSTONE_NAME",
    "FRACTURED_POWERSTONE_TEMPLATE_ID",
    "ICHOR_ELIXIR_CAPABILITY",
    "ICHOR_ELIXIR_DEPS",
    "ICHOR_ELIXIR_EFFECT",
    "ICHOR_ELIXIR_NAME",
    "ICHOR_ELIXIR_TEMPLATE_ID",
    "P2_FACE_HANDLERS",
]
