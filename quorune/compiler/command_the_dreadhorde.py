"""Compiler lowering for Command the Dreadhorde."""

from __future__ import annotations

from ..rules.command_the_dreadhorde import DEPENDENCIES, MECHANIC, effect_spec, target_schema
from ..rules.source_references import SourceReferenceSpec
from . import regex_working_set as re
from .gated_node import build_gated_spell_face


_PATTERN = re.compile(
    r"Choose any number of target creature and/or planeswalker cards in graveyards\. "
    r"(?P<source>.+?) deals damage to you equal to the total mana value of those cards\. "
    r"Put them onto the battlefield under your control\.?",
    re.IGNORECASE,
)


def compile_command_the_dreadhorde_face(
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
            "Mass graveyard reanimation with self-damage equal to total mana value "
            "requires capability authority."
        ),
        template_id="mass-graveyard-creature-pw-return-self-damage-v1",
        target_schema=target_schema(),
        effects_fn=lambda _match: (effect_spec(),),
        mechanics=(MECHANIC, "cr-115-targets", "cr-120-damage", "cr-400-7-new-object"),
        match_validator=lambda match: SourceReferenceSpec(face_name).matches(match["source"]),
    )
