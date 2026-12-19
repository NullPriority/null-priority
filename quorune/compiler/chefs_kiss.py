"""Compiler lowering for Chef's Kiss."""

from __future__ import annotations

from ..rules.chefs_kiss import DEPENDENCIES, MECHANIC, effect_spec, target_schema
from . import regex_working_set as re
from .gated_node import build_gated_spell_face


_PATTERN = re.compile(
    r"Gain control of target spell that targets only a single permanent or player\. "
    r"Copy it, then reselect the targets at random for the spell and the copy\. "
    r"The new targets can['’]t be you or a permanent you control\.?",
    re.IGNORECASE,
)


def compile_chefs_kiss_face(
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
            "Gaining control of a single-target spell, copying it, and randomly "
            "retargeting excluding you requires capability authority."
        ),
        template_id="steal-copy-random-retarget-excluding-self-v1",
        target_schema=target_schema(),
        effects_fn=lambda _match: (effect_spec(),),
        mechanics=(MECHANIC, "cr-115-targets", "cr-707-10-copy-spell"),
    )
