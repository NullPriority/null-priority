"""Compiler lowering for Murmurs from Beyond."""

from __future__ import annotations

from ..rules.murmurs_from_beyond import DEPENDENCIES, MECHANIC, effect_spec
from . import regex_working_set as re
from .gated_node import build_gated_spell_face


_PATTERN = re.compile(
    r"Reveal the top three cards of your library\. "
    r"An opponent chooses one of them\. "
    r"Put that card into your graveyard and the rest into your hand\.?",
    re.IGNORECASE,
)


def compile_murmurs_from_beyond_face(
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
            "Revealing the top three cards of your library for an opponent to choose "
            "one for the graveyard requires split-choice authority."
        ),
        template_id="reveal-top-3-opponent-chooses-1-graveyard-v1",
        effects_fn=lambda _match: (effect_spec(count=3),),
        mechanics=(MECHANIC, "cr-401-4-library-order", "cr-608-2c"),
    )
