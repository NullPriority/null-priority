"""P2 face-handler wiring for the ``p2-b33-control-steal`` family.

Covers the 5 cards with baseline compiler residuals in
``quorune/rules/p2_b33_control_steal.py``:
- Vedalken Humiliator (front:n1)
- Confiscation Coup (front:n1)
- Disorder in the Court (front:n1)
- Domineering Will (front:n1)
- Espers to Magicite (front:n1)

``Dreamborn Muse`` is already ``status="exact"`` (``front:n1`` via
``fixed-typed-effect-step-trigger-v1``) under the default compiler and is
intentionally left untouched.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .ir_model import OracleFaceIR, OracleNode
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, normalize_line, rewrite_residual_nodes

VEDALKEN_HUMILIATOR_CAPABILITY = "trigger.attack.metalcraft_opponents_creatures_humiliate"
CONFISCATION_COUP_CAPABILITY = "spell.energy.gain_four_pay_mv_gain_control"
DISORDER_IN_THE_COURT_CAPABILITY = "spell.exile_x.investigate_x_delayed_tapped_return"
DOMINEERING_WILL_CAPABILITY = "spell.control.target_player_three_nonattacking_untap_block"
ESPERS_TO_MAGICITE_CAPABILITY = "spell.graveyard_exile.reflexive_artifact_only_copy_token"

VEDALKEN_HUMILIATOR_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            VEDALKEN_HUMILIATOR_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

CONFISCATION_COUP_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            CONFISCATION_COUP_CAPABILITY,
            "continuous.control.fixed_resolution",
            "cost.energy.fixed_resolution_payment",
        }
    )
)

DISORDER_IN_THE_COURT_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            DISORDER_IN_THE_COURT_CAPABILITY,
            "keyword_action.investigate.fixed",
            "permanent.exile.effect",
            "token.creation.fixed_definition",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
        }
    )
)

DOMINEERING_WILL_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            DOMINEERING_WILL_CAPABILITY,
            "combat.block.requirement_this_combat",
            "continuous.control.announced_creature_set",
            "permanent.untap.effect",
        }
    )
)

ESPERS_TO_MAGICITE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            ESPERS_TO_MAGICITE_CAPABILITY,
            "card.exile.public_graveyard",
            "token.creation.fixed_copy",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
        }
    )
)

_MARKER_FIELD = "p2_b33_control_steal_version"

_VEDALKEN_HUMILIATOR_TEXT = (
    "Metalcraft — Whenever this creature attacks, if you control three or more artifacts, "
    "creatures your opponents control lose all abilities and have base power and toughness "
    "1/1 until end of turn."
)
_CONFISCATION_COUP_TEXT = (
    "Choose target artifact or creature. You get {E}{E}{E}{E} (four energy counters), "
    "then you may pay an amount of {E} equal to that permanent's mana value. "
    "If you do, gain control of it."
)
_DISORDER_IN_THE_COURT_TEXT = (
    "Exile X target creatures, then investigate X times. Return the exiled cards to the "
    "battlefield tapped under their owners' control at the beginning of the next end step. "
    '(To investigate, create a Clue token. It\'s an artifact with "{2}, Sacrifice this token: Draw a card.")'
)
_DOMINEERING_WILL_TEXT = (
    "Target player gains control of up to three target nonattacking creatures until end "
    "of turn. Untap those creatures. They block this turn if able."
)
_ESPERS_TO_MAGICITE_TEXT = (
    "Exile each opponent's graveyard. When you do, choose up to one target creature card "
    "exiled this way. Create a token that's a copy of that card, except it's an artifact "
    "and it loses all other card types."
)


def _norm_text(text: str) -> str:
    return normalize_line(text)


def _wired_node(
    *,
    face: OracleFaceIR,
    node: OracleNode,
    residuals: list[Any],
    kind: str,
    event: str,
    active_zone: str,
    template_id: str,
    operation: str,
    mechanics: tuple[str, ...],
    required_capabilities: tuple[str, ...],
    reason: str,
    capability_registry: Any,
    capability_profile: str,
    cost: dict[str, Any] | None = None,
    target_schema: dict[str, Any] | None = None,
    event_condition: dict[str, Any] | None = None,
    effect_extra: dict[str, Any] | None = None,
) -> OracleNode:
    effect_payload: dict[str, Any] = {"op": operation, _MARKER_FIELD: 1}
    if effect_extra:
        effect_payload.update(effect_extra)
    spec = NodeWireSpec(
        kind=kind,
        active_zone=active_zone,
        event=event,
        template_id=template_id,
        effects=(effect_payload,),
        capability_deps=required_capabilities,
        reason=reason,
        mechanics=mechanics,
        node_id=node.node_id,
        cost=cost,
        target_schema=target_schema,
        event_condition=event_condition,
        preserve_fields=frozenset({"cost", "target_schema", "event_condition"}),
        matcher=lambda _n, _mlf: True,
    )
    existing_ids = {r.residual_id for r in residuals}
    sentinel = OracleNode(
        node_id="__preserve__",
        kind="keyword",
        text="",
        span=node.span,
        active_zone=node.active_zone,
        event=None,
        lowerable=False,
        exact=True,
        residual_ids=tuple(sorted(existing_ids)),
    )
    target = node if not (node.exact and not node.residual_ids) else OracleNode(
        node_id=node.node_id,
        kind=node.kind,
        text=node.text,
        span=node.span,
        active_zone=node.active_zone,
        event=node.event,
        lowerable=node.lowerable,
        exact=False,
        cost=node.cost,
        target_schema=node.target_schema,
        event_condition=node.event_condition,
        residual_ids=node.residual_ids,
    )
    temp_face = OracleFaceIR(
        face_id=face.face_id,
        face_name=face.face_name,
        oracle_text=face.oracle_text,
        nodes=(target, sentinel),
        residuals=tuple(residuals),
    )
    rewritten = rewrite_residual_nodes(
        (temp_face,),
        face_name=face.face_name,
        node_specs=(spec,),
        material_line_for=lambda t: t,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )[0]
    for res in rewritten.residuals:
        if res.residual_id not in existing_ids:
            residuals.append(res)
    return rewritten.nodes[0]


def _matches_single_node(
    face: OracleFaceIR,
    *,
    face_name: str,
    expected_text: str,
    material_line_for: Any,
) -> bool:
    if face.face_name != face_name or len(face.nodes) != 1:
        return False
    line = material_line_for(face.nodes[0].text)
    return _norm_text(line) == _norm_text(expected_text) or _norm_text(face.nodes[0].text) == _norm_text(expected_text)


def compile_vedalken_humiliator_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Vedalken Humiliator's metalcraft intervening-if attack trigger."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if not _matches_single_node(
            face,
            face_name="Vedalken Humiliator",
            expected_text=_VEDALKEN_HUMILIATOR_TEXT,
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
            event="creature.attacks",
            active_zone="battlefield",
            template_id="p2-b33-vedalken-humiliator-metalcraft-v1",
            operation="p2_b33_vedalken_humiliator_trigger",
            mechanics=(
                "p2-b33-metalcraft-humiliate-snapshot",
                "cr-603-4-intervening-if",
                "cr-613-1f-layer-6-abilities",
                "cr-613-4b-layer-7b-set-pt",
            ),
            required_capabilities=VEDALKEN_HUMILIATOR_CAPS,
            reason=(
                "Vedalken Humiliator requires a metalcraft intervening-if attack trigger "
                "creating a snapshot layer 6/7b continuous effect on all opponents' creatures."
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


def compile_confiscation_coup_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Confiscation Coup's energy gain and optional MV payment control change."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if not _matches_single_node(
            face,
            face_name="Confiscation Coup",
            expected_text=_CONFISCATION_COUP_TEXT,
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
            template_id="p2-b33-confiscation-coup-energy-control-v1",
            operation="p2_b33_confiscation_coup_resolve",
            mechanics=(
                "p2-b33-energy-gain-pay-mv-control",
                "cr-202-3-mana-value",
                "cr-613-1b-layer-2-control",
                "cr-800-4a-multiplayer-leave-game",
            ),
            required_capabilities=CONFISCATION_COUP_CAPS,
            reason=(
                "Confiscation Coup requires gaining four energy counters on resolution and "
                "optionally paying the target permanent's mana value in energy to gain control."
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


def compile_disorder_in_the_court_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Disorder in the Court's exile-X, investigate-X, and delayed return."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if not _matches_single_node(
            face,
            face_name="Disorder in the Court",
            expected_text=_DISORDER_IN_THE_COURT_TEXT,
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
            template_id="p2-b33-disorder-in-the-court-exile-clues-v1",
            operation="p2_b33_disorder_in_the_court_resolve",
            mechanics=(
                "p2-b33-exile-x-investigate-delayed-return",
                "cr-603-7-delayed-triggered-abilities",
                "cr-608-2b-partial-resolution",
                "cr-701-35-investigate",
            ),
            required_capabilities=DISORDER_IN_THE_COURT_CAPS,
            reason=(
                "Disorder in the Court requires exiling X target creatures, investigating X times, "
                "and returning nontoken exiled cards tapped under their owners' control at end step."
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


def compile_domineering_will_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Domineering Will's target-player control change, untap, and must-block."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if not _matches_single_node(
            face,
            face_name="Domineering Will",
            expected_text=_DOMINEERING_WILL_TEXT,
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
            template_id="p2-b33-domineering-will-control-block-v1",
            operation="p2_b33_domineering_will_resolve",
            mechanics=(
                "p2-b33-target-player-control-untap-must-block",
                "cr-509-1c-blocking-requirements",
                "cr-613-1b-layer-2-control",
                "cr-701-21b-untap",
            ),
            required_capabilities=DOMINEERING_WILL_CAPS,
            reason=(
                "Domineering Will requires granting a target player control of up to three "
                "nonattacking creatures until end of turn, untapping them, and requiring them to block."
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


def compile_espers_to_magicite_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Espers to Magicite's graveyard exile and reflexive artifact-only copy."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if not _matches_single_node(
            face,
            face_name="Espers to Magicite",
            expected_text=_ESPERS_TO_MAGICITE_TEXT,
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
            template_id="p2-b33-espers-to-magicite-exile-copy-v1",
            operation="p2_b33_espers_to_magicite_resolve",
            mechanics=(
                "p2-b33-exile-opponents-gy-reflexive-artifact-copy",
                "cr-205-3d-subtypes-on-type-change",
                "cr-603-12-reflexive-triggered-abilities",
                "cr-707-2-copiable-values",
            ),
            required_capabilities=ESPERS_TO_MAGICITE_CAPS,
            reason=(
                "Espers to Magicite requires exiling each opponent's graveyard and firing a "
                "reflexive trigger that creates an artifact-only token copy of an exiled creature card."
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


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        frozenset({"Vedalken Humiliator"}),
        compile_vedalken_humiliator_faces,
        required_capabilities=VEDALKEN_HUMILIATOR_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Confiscation Coup"}),
        compile_confiscation_coup_faces,
        required_capabilities=CONFISCATION_COUP_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Disorder in the Court"}),
        compile_disorder_in_the_court_faces,
        required_capabilities=DISORDER_IN_THE_COURT_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Domineering Will"}),
        compile_domineering_will_faces,
        required_capabilities=DOMINEERING_WILL_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Espers to Magicite"}),
        compile_espers_to_magicite_faces,
        required_capabilities=ESPERS_TO_MAGICITE_CAPS,
    ),
)

__all__ = [
    "CONFISCATION_COUP_CAPABILITY",
    "CONFISCATION_COUP_CAPS",
    "DISORDER_IN_THE_COURT_CAPABILITY",
    "DISORDER_IN_THE_COURT_CAPS",
    "DOMINEERING_WILL_CAPABILITY",
    "DOMINEERING_WILL_CAPS",
    "ESPERS_TO_MAGICITE_CAPABILITY",
    "ESPERS_TO_MAGICITE_CAPS",
    "P2_FACE_HANDLERS",
    "VEDALKEN_HUMILIATOR_CAPABILITY",
    "VEDALKEN_HUMILIATOR_CAPS",
    "compile_confiscation_coup_faces",
    "compile_disorder_in_the_court_faces",
    "compile_domineering_will_faces",
    "compile_espers_to_magicite_faces",
    "compile_vedalken_humiliator_faces",
]
