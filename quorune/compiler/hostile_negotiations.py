"""Compiler lowering for Hostile Negotiations."""

from __future__ import annotations

from ..rules.hostile_negotiations import DEPENDENCIES, MECHANIC, effect_spec
from . import regex_working_set as re
from .gated_node import build_gated_spell_face


_PATTERN = re.compile(
    r"Exile the top three cards of your library in a face-down pile, "
    r"then exile the top three cards of your library in another face-down pile\. "
    r"Look at the cards in each pile, then turn a pile of your choice face up\. "
    r"An opponent chooses one of those piles\. "
    r"Put that pile into your hand and the other into your graveyard\. "
    r"You lose (?P<loss>[1-9][0-9]*) life\.?",
    re.IGNORECASE,
)


def compile_hostile_negotiations_face(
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
            "Exiling two private face-down piles, turning one face up, and having an "
            "opponent pick one requires hidden-info pile authority."
        ),
        template_id="exile-two-face-down-piles-opponent-choice-v1",
        effects_fn=lambda match: (effect_spec(pile_size=3, life_loss=int(match["loss"])),),
        mechanics=(MECHANIC, "cr-406-3-face-down-exile", "cr-119-life"),
    )
