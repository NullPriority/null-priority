"""Compiler lowering for Zoyowa's Justice."""

from __future__ import annotations

from ..rules.zoyowas_justice import DEPENDENCIES, MECHANIC, effect_spec, target_schema
from . import regex_working_set as re
from .gated_node import build_gated_spell_face


_PATTERN = re.compile(
    r"The owner of target artifact or creature with mana value 1 or greater shuffles it into their library\. "
    r"Then that player discovers X, where X is its mana value\."
    r"(?: \(They exile cards from the top of their library until they exile a nonland card with that mana value or less\..*?\))?",
    re.IGNORECASE,
)


def compile_zoyowas_justice_face(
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
            "Shuffling a target permanent into its owner's library followed by "
            "owner-scoped Discover X requires capability authority."
        ),
        template_id="shuffle-permanent-owner-discovers-mv-v1",
        target_schema=target_schema(),
        effects_fn=lambda _match: (effect_spec(),),
        mechanics=(MECHANIC, "cr-115-targets", "cr-701-55-discover"),
    )
