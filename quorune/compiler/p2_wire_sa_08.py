"""P2 face-handler wiring for the ``sa-08`` TRC (2026-11-13) card family.

Cards in batch:
- Queen's Diamond: already ``exact`` in baseline compiler — NOT registered or modified here.
- Reg Barclay, Fidgety Fantasist: front:n1 (Seek out)
- Right of Vengeance: front:n1 (delayed combat damage destroy + Klingon Warrior token)
- Rite of Ascension: front:n1 (Battlefront tapped/attacking Klingon Warrior tokens)
- S.S. Botany Bay: front:n1 (linked graveyard exile), front:n4 (combat damage creature return);
  preserves already-exact front:n2, front:n3, front:station-symbol-scope untouched.
- Shuttlecraft Galileo: front:n4 (up to 7 attacking creatures gain flying);
  preserves already-exact front:n1, front:n2, front:n3, front:station-symbol-scope untouched.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler, rewrite_residual_nodes

REG_BARCLAY_CAPABILITY = "trigger.second_draw.temporary_nonlegendary_illusion_artifact_haste_copy_token"
RIGHT_OF_VENGEANCE_CAPABILITY = "spell.delayed_combat_damage_destroy_and_klingon_token"
RITE_OF_ASCENSION_CAPABILITY = "trigger.attack.battlefront_klingon_warrior_tokens"
BOTANY_BAY_EXILE_CAPABILITY = "activation.linked_graveyard_exile_each_opponent_and_optional_self"
BOTANY_BAY_RETURN_CAPABILITY = "trigger.combat_damage.linked_exile_return_owned_creatures"
SHUTTLECRAFT_GALILEO_CAPABILITY = "trigger.attack.up_to_seven_attacking_creatures_flying"

REG_BARCLAY_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            REG_BARCLAY_CAPABILITY,
            "token.creation.fixed_definition",
            "trigger.event.active_player_second_draw_or_cast",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
RIGHT_OF_VENGEANCE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            RIGHT_OF_VENGEANCE_CAPABILITY,
            "permanent.destroy.effect",
            "token.creation.fixed_definition",
            "trigger.delayed.combat_damage_controller_reflection",
            "trigger.delayed.controlled_opponent_combat_token",
            "trigger.placement.apnap",
        }
    )
)
RITE_OF_ASCENSION_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            RITE_OF_ASCENSION_CAPABILITY,
            "token.creation.fixed_definition",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
BOTANY_BAY_EXILE_CAPS: tuple[str, ...] = tuple(sorted({BOTANY_BAY_EXILE_CAPABILITY, "card.exile.public_graveyard"}))
BOTANY_BAY_RETURN_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            BOTANY_BAY_RETURN_CAPABILITY,
            BOTANY_BAY_EXILE_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "zone.reanimate.fixed_target_set",
        }
    )
)
BOTANY_BAY_CAPS: tuple[str, ...] = tuple(sorted(set(BOTANY_BAY_EXILE_CAPS) | set(BOTANY_BAY_RETURN_CAPS)))
SHUTTLECRAFT_GALILEO_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SHUTTLECRAFT_GALILEO_CAPABILITY,
            "combat.block.flying",
            "continuous.ability.fixed_query_keyword_grant",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

_PRESERVE = frozenset({"cost", "target_schema", "event_condition"})

_REG_BARCLAY_SPEC = NodeWireSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="player.draw_second_card",
    template_id="p2-sa-08-reg-barclay-seek-out-v1",
    effects=({"op": "p2_sa_08_reg_barclay_seek_out", "p2_sa_08_version": 1},),
    capability_deps=REG_BARCLAY_CAPS,
    mechanics=("p2-sa-08-reg-barclay-seek-out", "cr-603-7b-delayed-end-step-exile", "cr-707-9-copy-exceptions"),
    reason=(
        "Reg Barclay, Fidgety Fantasist requires a second-draw trigger "
        "creating a nonlegendary Illusion artifact haste token copy with "
        "delayed end-step exile."
    ),
    node_index=0,
    exact_text=(
        "Seek out — Whenever you draw your second card each turn, create a token "
        "that's a copy of another target creature you control, except it isn't "
        "legendary, it's an Illusion artifact in addition to its other types, and "
        "it has haste. Exile that token at the beginning of the next end step."
    ),
    preserve_fields=_PRESERVE,
)

_RIGHT_OF_VENGEANCE_SPEC = NodeWireSpec(
    kind="spell_ability",
    active_zone="stack",
    event="resolve",
    template_id="p2-sa-08-right-of-vengeance-v1",
    effects=({"op": "p2_sa_08_right_of_vengeance_resolve", "p2_sa_08_version": 1},),
    capability_deps=RIGHT_OF_VENGEANCE_CAPS,
    mechanics=("p2-sa-08-right-of-vengeance", "cr-603-7a-delayed-triggered-abilities", "cr-701-7-destroy"),
    reason=(
        "Right of Vengeance requires an until-end-of-turn delayed trigger "
        "that destroys a creature dealing combat damage to you and creates "
        "a 2/1 red Klingon Warrior token with haste regardless of destruction."
    ),
    node_index=0,
    exact_text=(
        "Until end of turn, whenever a creature deals combat damage to you, "
        "destroy that creature and create a 2/1 red Klingon Warrior creature token "
        "with haste."
    ),
    preserve_fields=_PRESERVE,
)

_RITE_OF_ASCENSION_SPEC = NodeWireSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="player.attacks",
    template_id="p2-sa-08-rite-of-ascension-battlefront-v1",
    effects=({"op": "p2_sa_08_rite_of_ascension_battlefront", "p2_sa_08_version": 1},),
    capability_deps=RITE_OF_ASCENSION_CAPS,
    mechanics=("p2-sa-08-rite-of-ascension-battlefront", "cr-508-3a-you-attack", "cr-508-4-tapped-and-attacking-token"),
    reason=(
        "Rite of Ascension requires counting opponents attacked directly "
        "this turn (including those who left the game) and creating tapped "
        "and attacking 2/1 red Klingon Warrior tokens with haste."
    ),
    node_index=0,
    exact_text=(
        "Battlefront — Whenever you attack, for each opponent you attacked this "
        "turn, create a tapped and attacking 2/1 red Klingon Warrior creature token "
        "with haste."
    ),
    preserve_fields=_PRESERVE,
)

_BOTANY_BAY_SPECS = (
    NodeWireSpec(
        kind="activated_ability",
        active_zone="battlefield",
        event=None,
        template_id="p2-sa-08-ss-botany-bay-exile-v1",
        effects=({"op": "p2_sa_08_ss_botany_bay_exile", "p2_sa_08_version": 1},),
        capability_deps=BOTANY_BAY_EXILE_CAPS,
        mechanics=("p2-sa-08-ss-botany-bay-linked-exile", "cr-406-1-exile", "cr-607-2a-linked-abilities"),
        reason=(
            "S.S. Botany Bay requires each opponent to exile a card from their "
            "graveyard and allows its controller to exile one, linked to this "
            "incarnation."
        ),
        node_index=0,
        exact_text="{T}: Each opponent exiles a card from their graveyard. You may exile a card from your graveyard.",
        preserve_fields=_PRESERVE,
    ),
    NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="permanent.deals_combat_damage_to_player",
        template_id="p2-sa-08-ss-botany-bay-return-v1",
        effects=({"op": "p2_sa_08_ss_botany_bay_return", "p2_sa_08_version": 1},),
        capability_deps=BOTANY_BAY_RETURN_CAPS,
        mechanics=("p2-sa-08-ss-botany-bay-linked-return", "cr-400-7-new-object-incarnation", "cr-607-2a-linked-abilities"),
        reason=(
            "S.S. Botany Bay requires returning each creature card you own "
            "exiled with this incarnation when it deals combat damage to a player."
        ),
        node_index=4,
        exact_text=(
            "Whenever S.S. Botany Bay deals combat damage to a player, return each "
            "creature card you own exiled with it to the battlefield."
        ),
        preserve_fields=_PRESERVE,
    ),
)

_SHUTTLECRAFT_GALILEO_SPEC = NodeWireSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="creature.attacks",
    template_id="p2-sa-08-shuttlecraft-galileo-flying-v1",
    effects=({"op": "p2_sa_08_shuttlecraft_galileo_flying", "p2_sa_08_version": 1},),
    capability_deps=SHUTTLECRAFT_GALILEO_CAPS,
    mechanics=("p2-sa-08-shuttlecraft-galileo-flying", "cr-608-2b-partial-resolution", "cr-613-1f-layer-6-abilities", "cr-702-9-flying"),
    reason=(
        "Shuttlecraft Galileo requires granting flying until end of turn "
        "to up to seven target attacking creatures when it attacks."
    ),
    node_index=4,
    exact_text="Whenever Shuttlecraft Galileo attacks, up to seven target attacking creatures gain flying until end of turn.",
    preserve_fields=_PRESERVE,
)


def compile_reg_barclay_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Reg Barclay, Fidgety Fantasist", node_specs=(_REG_BARCLAY_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=1,
    )


def compile_right_of_vengeance_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Right of Vengeance", node_specs=(_RIGHT_OF_VENGEANCE_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=1,
    )


def compile_rite_of_ascension_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Rite of Ascension", node_specs=(_RITE_OF_ASCENSION_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=1,
    )


def compile_ss_botany_bay_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="S.S. Botany Bay", node_specs=_BOTANY_BAY_SPECS,
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=5, require_siblings_exact=True,
    )


def compile_shuttlecraft_galileo_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Shuttlecraft Galileo", node_specs=(_SHUTTLECRAFT_GALILEO_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=5, require_siblings_exact=True,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    build_face_handler("Reg Barclay, Fidgety Fantasist", (_REG_BARCLAY_SPEC,), expected_node_count=1),
    build_face_handler("Right of Vengeance", (_RIGHT_OF_VENGEANCE_SPEC,), expected_node_count=1),
    build_face_handler("Rite of Ascension", (_RITE_OF_ASCENSION_SPEC,), expected_node_count=1),
    build_face_handler("S.S. Botany Bay", _BOTANY_BAY_SPECS, expected_node_count=5, require_siblings_exact=True),
    build_face_handler("Shuttlecraft Galileo", (_SHUTTLECRAFT_GALILEO_SPEC,), expected_node_count=5, require_siblings_exact=True),
)

__all__ = [
    "BOTANY_BAY_CAPS",
    "BOTANY_BAY_EXILE_CAPABILITY",
    "BOTANY_BAY_EXILE_CAPS",
    "BOTANY_BAY_RETURN_CAPABILITY",
    "BOTANY_BAY_RETURN_CAPS",
    "P2_FACE_HANDLERS",
    "REG_BARCLAY_CAPABILITY",
    "REG_BARCLAY_CAPS",
    "RIGHT_OF_VENGEANCE_CAPABILITY",
    "RIGHT_OF_VENGEANCE_CAPS",
    "RITE_OF_ASCENSION_CAPABILITY",
    "RITE_OF_ASCENSION_CAPS",
    "SHUTTLECRAFT_GALILEO_CAPABILITY",
    "SHUTTLECRAFT_GALILEO_CAPS",
    "compile_reg_barclay_faces",
    "compile_right_of_vengeance_faces",
    "compile_rite_of_ascension_faces",
    "compile_shuttlecraft_galileo_faces",
    "compile_ss_botany_bay_faces",
]
