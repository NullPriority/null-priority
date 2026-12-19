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

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

REG_BARCLAY_CAPABILITY = (
    "trigger.second_draw.temporary_nonlegendary_illusion_artifact_haste_copy_token"
)
RIGHT_OF_VENGEANCE_CAPABILITY = (
    "spell.delayed_combat_damage_destroy_and_klingon_token"
)
RITE_OF_ASCENSION_CAPABILITY = (
    "trigger.attack.battlefront_klingon_warrior_tokens"
)
BOTANY_BAY_EXILE_CAPABILITY = (
    "activation.linked_graveyard_exile_each_opponent_and_optional_self"
)
BOTANY_BAY_RETURN_CAPABILITY = (
    "trigger.combat_damage.linked_exile_return_owned_creatures"
)
SHUTTLECRAFT_GALILEO_CAPABILITY = (
    "trigger.attack.up_to_seven_attacking_creatures_flying"
)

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

BOTANY_BAY_EXILE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            BOTANY_BAY_EXILE_CAPABILITY,
            "card.exile.public_graveyard",
        }
    )
)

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

BOTANY_BAY_CAPS: tuple[str, ...] = tuple(
    sorted(set(BOTANY_BAY_EXILE_CAPS) | set(BOTANY_BAY_RETURN_CAPS))
)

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

_MARKER_FIELD = "p2_sa_08_version"

_REG_BARCLAY_TEXT = (
    "Seek out — Whenever you draw your second card each turn, create a token "
    "that's a copy of another target creature you control, except it isn't "
    "legendary, it's an Illusion artifact in addition to its other types, and "
    "it has haste. Exile that token at the beginning of the next end step."
)
_RIGHT_OF_VENGEANCE_TEXT = (
    "Until end of turn, whenever a creature deals combat damage to you, "
    "destroy that creature and create a 2/1 red Klingon Warrior creature token "
    "with haste."
)
_RITE_OF_ASCENSION_TEXT = (
    "Battlefront — Whenever you attack, for each opponent you attacked this "
    "turn, create a tapped and attacking 2/1 red Klingon Warrior creature token "
    "with haste."
)
_BOTANY_BAY_EXILE_TEXT = (
    "{T}: Each opponent exiles a card from their graveyard. You may exile a "
    "card from your graveyard."
)
_BOTANY_BAY_RETURN_TEXT = (
    "Whenever S.S. Botany Bay deals combat damage to a player, return each "
    "creature card you own exiled with it to the battlefield."
)
_SHUTTLECRAFT_GALILEO_TEXT = (
    "Whenever Shuttlecraft Galileo attacks, up to seven target attacking "
    "creatures gain flying until end of turn."
)


def _norm_text(text: str) -> str:
    return " ".join(text.split()).casefold()


def _node_matches(node: OracleNode, expected_text: str, material_line_for: Any) -> bool:
    line = material_line_for(node.text)
    expected = _norm_text(expected_text)
    return _norm_text(line) == expected or _norm_text(node.text) == expected


def _wired_node(
    *,
    face: OracleFaceIR,
    node: OracleNode,
    residuals: list[Any],
    kind: str,
    event: str | None,
    active_zone: str,
    template_id: str,
    operation: str,
    mechanics: tuple[str, ...],
    required_capabilities: tuple[str, ...],
    reason: str,
    capability_registry: Any,
    capability_profile: str,
) -> OracleNode:
    gate = explicit_capabilities_gate(
        required_capabilities,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    closure = gate.closure
    span = SourceSpan(node.span.start, node.span.end, node.span.line)
    text = face.oracle_text[span.start : span.end]
    blocked = (
        (
            append_residual(
                residuals,
                kind="dependency_contract",
                text=text,
                span=span,
                reason=reason,
                blockers=gate.blockers,
            ),
        )
        if gate.blockers
        else ()
    )
    return OracleNode(
        node_id=node.node_id,
        kind=kind,
        text=text,
        span=span,
        active_zone=active_zone,
        event=event,
        # Dedicated p2-sa-08 runtime hook; op is not a generic SemanticProgram op.
        lowerable=False,
        exact=not blocked,
        template_id=template_id,
        cost=node.cost,
        effects=({"op": operation, _MARKER_FIELD: 1},),
        target_schema=node.target_schema,
        event_condition=node.event_condition,
        mechanics=mechanics,
        residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def _matches_single_node(
    face: OracleFaceIR,
    *,
    face_name: str,
    expected_text: str,
    material_line_for: Any,
) -> bool:
    return (
        face.face_name == face_name
        and len(face.nodes) == 1
        and _node_matches(face.nodes[0], expected_text, material_line_for)
    )


def compile_reg_barclay_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Reg Barclay, Fidgety Fantasist's Seek out copy-token trigger."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if not _matches_single_node(
            face,
            face_name="Reg Barclay, Fidgety Fantasist",
            expected_text=_REG_BARCLAY_TEXT,
            material_line_for=material_line_for,
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="triggered_ability",
            event="player.draw_second_card",
            active_zone="battlefield",
            template_id="p2-sa-08-reg-barclay-seek-out-v1",
            operation="p2_sa_08_reg_barclay_seek_out",
            mechanics=(
                "p2-sa-08-reg-barclay-seek-out",
                "cr-603-7b-delayed-end-step-exile",
                "cr-707-9-copy-exceptions",
            ),
            required_capabilities=REG_BARCLAY_CAPS,
            reason=(
                "Reg Barclay, Fidgety Fantasist requires a second-draw trigger "
                "creating a nonlegendary Illusion artifact haste token copy with "
                "delayed end-step exile."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(wired,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_right_of_vengeance_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Right of Vengeance's delayed combat-damage destroy + Klingon token spell."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if not _matches_single_node(
            face,
            face_name="Right of Vengeance",
            expected_text=_RIGHT_OF_VENGEANCE_TEXT,
            material_line_for=material_line_for,
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="spell_ability",
            event="resolve",
            active_zone="stack",
            template_id="p2-sa-08-right-of-vengeance-v1",
            operation="p2_sa_08_right_of_vengeance_resolve",
            mechanics=(
                "p2-sa-08-right-of-vengeance",
                "cr-603-7a-delayed-triggered-abilities",
                "cr-701-7-destroy",
            ),
            required_capabilities=RIGHT_OF_VENGEANCE_CAPS,
            reason=(
                "Right of Vengeance requires an until-end-of-turn delayed trigger "
                "that destroys a creature dealing combat damage to you and creates "
                "a 2/1 red Klingon Warrior token with haste regardless of destruction."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(wired,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_rite_of_ascension_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Rite of Ascension's Battlefront attack trigger."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if not _matches_single_node(
            face,
            face_name="Rite of Ascension",
            expected_text=_RITE_OF_ASCENSION_TEXT,
            material_line_for=material_line_for,
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="triggered_ability",
            event="player.attacks",
            active_zone="battlefield",
            template_id="p2-sa-08-rite-of-ascension-battlefront-v1",
            operation="p2_sa_08_rite_of_ascension_battlefront",
            mechanics=(
                "p2-sa-08-rite-of-ascension-battlefront",
                "cr-508-3a-you-attack",
                "cr-508-4-tapped-and-attacking-token",
            ),
            required_capabilities=RITE_OF_ASCENSION_CAPS,
            reason=(
                "Rite of Ascension requires counting opponents attacked directly "
                "this turn (including those who left the game) and creating tapped "
                "and attacking 2/1 red Klingon Warrior tokens with haste."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(wired,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_ss_botany_bay_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire S.S. Botany Bay's front:n1 and front:n4 while preserving exact nodes n2/n3/scope."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "S.S. Botany Bay"
            or len(face.nodes) != 5
            or not _node_matches(face.nodes[0], _BOTANY_BAY_EXILE_TEXT, material_line_for)
            or not _node_matches(face.nodes[4], _BOTANY_BAY_RETURN_TEXT, material_line_for)
            or not (face.nodes[1].exact and face.nodes[2].exact and face.nodes[3].exact)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_n1 = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="activated_ability",
            event=None,
            active_zone="battlefield",
            template_id="p2-sa-08-ss-botany-bay-exile-v1",
            operation="p2_sa_08_ss_botany_bay_exile",
            mechanics=(
                "p2-sa-08-ss-botany-bay-linked-exile",
                "cr-406-1-exile",
                "cr-607-2a-linked-abilities",
            ),
            required_capabilities=BOTANY_BAY_EXILE_CAPS,
            reason=(
                "S.S. Botany Bay requires each opponent to exile a card from their "
                "graveyard and allows its controller to exile one, linked to this "
                "incarnation."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        wired_n4 = _wired_node(
            face=face,
            node=face.nodes[4],
            residuals=residuals,
            kind="triggered_ability",
            event="permanent.deals_combat_damage_to_player",
            active_zone="battlefield",
            template_id="p2-sa-08-ss-botany-bay-return-v1",
            operation="p2_sa_08_ss_botany_bay_return",
            mechanics=(
                "p2-sa-08-ss-botany-bay-linked-return",
                "cr-400-7-new-object-incarnation",
                "cr-607-2a-linked-abilities",
            ),
            required_capabilities=BOTANY_BAY_RETURN_CAPS,
            reason=(
                "S.S. Botany Bay requires returning each creature card you own "
                "exiled with this incarnation when it deals combat damage to a player."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(wired_n1, face.nodes[1], face.nodes[2], face.nodes[3], wired_n4),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_shuttlecraft_galileo_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Shuttlecraft Galileo's front:n4 while preserving exact nodes n1/n2/n3/scope."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Shuttlecraft Galileo"
            or len(face.nodes) != 5
            or not _node_matches(face.nodes[4], _SHUTTLECRAFT_GALILEO_TEXT, material_line_for)
            or not (
                face.nodes[0].exact
                and face.nodes[1].exact
                and face.nodes[2].exact
                and face.nodes[3].exact
            )
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_n4 = _wired_node(
            face=face,
            node=face.nodes[4],
            residuals=residuals,
            kind="triggered_ability",
            event="creature.attacks",
            active_zone="battlefield",
            template_id="p2-sa-08-shuttlecraft-galileo-flying-v1",
            operation="p2_sa_08_shuttlecraft_galileo_flying",
            mechanics=(
                "p2-sa-08-shuttlecraft-galileo-flying",
                "cr-608-2b-partial-resolution",
                "cr-613-1f-layer-6-abilities",
                "cr-702-9-flying",
            ),
            required_capabilities=SHUTTLECRAFT_GALILEO_CAPS,
            reason=(
                "Shuttlecraft Galileo requires granting flying until end of turn "
                "to up to seven target attacking creatures when it attacks."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(face.nodes[0], face.nodes[1], face.nodes[2], face.nodes[3], wired_n4),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        frozenset({"Reg Barclay, Fidgety Fantasist"}),
        compile_reg_barclay_faces,
        required_capabilities=REG_BARCLAY_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Right of Vengeance"}),
        compile_right_of_vengeance_faces,
        required_capabilities=RIGHT_OF_VENGEANCE_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Rite of Ascension"}),
        compile_rite_of_ascension_faces,
        required_capabilities=RITE_OF_ASCENSION_CAPS,
    ),
    P2FaceHandler(
        frozenset({"S.S. Botany Bay"}),
        compile_ss_botany_bay_faces,
        required_capabilities=BOTANY_BAY_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Shuttlecraft Galileo"}),
        compile_shuttlecraft_galileo_faces,
        required_capabilities=SHUTTLECRAFT_GALILEO_CAPS,
    ),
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
