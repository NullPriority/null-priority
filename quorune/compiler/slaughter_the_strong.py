"""Compiler lowering for Slaughter the Strong."""

from __future__ import annotations

from ..rules.slaughter_the_strong import DEPENDENCIES, MECHANIC, effect_spec
from . import regex_working_set as re
from .gated_node import build_gated_spell_face


_PATTERN = re.compile(
    r"Each player chooses any number of creatures they control with total power "
    r"(?P<limit>[0-9]+) or less, then sacrifices all other creatures they control\.?",
    re.IGNORECASE,
)


def compile_slaughter_the_strong_face(
    *,
    face_id,
    face_name,
    oracle_text,
    material_rows,
    capability_registry,
    capability_profile,
    residuals,
):
    return build_gated_spell_face(
        face_id=face_id,
        face_name=face_name,
        oracle_text=oracle_text,
        material_rows=material_rows,
        pattern=_PATTERN,
        dependencies=DEPENDENCIES,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        reason=(
            "Each player keeping creatures up to a total power limit before simultaneous "
            "sacrifice requires APNAP subset-choice authority."
        ),
        template_id="each-player-keep-total-power-sacrifice-rest-v1",
        effects_fn=lambda match: (effect_spec(power_limit=int(match["limit"])),),
        mechanics=(MECHANIC, "cr-101-4-apnap", "cr-701-14-sacrifice"),
    )
