"""P2 auto-discovered compiler face handlers for ``quorune/rules/p2_equip_token.py``.

Wires all 6 cards in family ``p2-equip-token`` into ``compile_oracle_card`` via
``P2_FACE_HANDLERS`` with strict fail-closed capability gating:
- Assault Suit (#194)
- Conformer Shuriken
- Psychic Paper
- Astrologian's Planisphere
- Blue Mage's Cane
- Dancer's Chakrams

Already-exact Equip and Job select nodes are preserved untouched. Residual nodes
are lowered with ``lowerable=False`` and sorted ``capability_dependencies``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_equip_token import (
    ASSAULT_SUIT_CAPABILITY,
    BLUE_MAGES_CANE_CAPABILITY,
    CONFORMER_SHURIKEN_CAPABILITY,
    DANCERS_CHAKRAMS_CAPABILITY,
    EQUIP_BASE_DEPENDENCIES,
    JOB_SELECT_BASE_DEPENDENCIES,
    PLANISPHERE_CAPABILITY,
    PSYCHIC_PAPER_CAPABILITY,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import normalize_line

MARKER_FIELD = "p2_equip_token_version"

# Sorted, deduplicated dependency tuples per card.
ASSAULT_SUIT_DEPENDENCIES = tuple(sorted({ASSAULT_SUIT_CAPABILITY, *EQUIP_BASE_DEPENDENCIES}))
CONFORMER_SHURIKEN_DEPENDENCIES = tuple(
    sorted({CONFORMER_SHURIKEN_CAPABILITY, *EQUIP_BASE_DEPENDENCIES})
)
PSYCHIC_PAPER_DEPENDENCIES = tuple(sorted({PSYCHIC_PAPER_CAPABILITY, *EQUIP_BASE_DEPENDENCIES}))
PLANISPHERE_DEPENDENCIES = tuple(sorted({PLANISPHERE_CAPABILITY, *JOB_SELECT_BASE_DEPENDENCIES}))
BLUE_MAGES_CANE_DEPENDENCIES = tuple(
    sorted({BLUE_MAGES_CANE_CAPABILITY, *JOB_SELECT_BASE_DEPENDENCIES})
)
DANCERS_CHAKRAMS_DEPENDENCIES = tuple(
    sorted({DANCERS_CHAKRAMS_CAPABILITY, *JOB_SELECT_BASE_DEPENDENCIES})
)

# Exact oracle line text for every residual node in candidate287.
_ASSAULT_SUIT_STATIC_TEXT = (
    "Equipped creature gets +2/+2, has haste, can't attack you or planeswalkers you control, "
    "and can't be sacrificed."
)
_ASSAULT_SUIT_UPKEEP_TEXT = (
    "At the beginning of each opponent's upkeep, you may have that player gain control of "
    "equipped creature until end of turn. If you do, untap it."
)
_CONFORMER_SHURIKEN_GRANT_TEXT = (
    'Equipped creature has "Whenever this creature attacks, tap target creature defending player '
    "controls. If that creature has greater power than this creature, put a number of +1/+1 "
    'counters on this creature equal to the difference."'
)
_PSYCHIC_PAPER_CHOICE_TEXT = (
    "As this Equipment becomes attached to a creature, choose a creature card name and a "
    "creature type."
)
_PSYCHIC_PAPER_STATIC_TEXT = (
    "Equipped creature has ward {1}, it can't be blocked, and its name and creature type are the "
    "last chosen name and creature type."
)
_PLANISPHERE_GRANT_TEXT = (
    'Equipped creature is a Wizard in addition to its other types and has "Whenever you cast a '
    "noncreature spell and whenever you draw your third card each turn, put a +1/+1 counter on "
    'this creature."'
)
_BLUE_MAGES_CANE_GRANT_TEXT = (
    'Equipped creature gets +0/+2, is a Wizard in addition to its other types, and has "Whenever '
    "this creature attacks, exile up to one target instant or sorcery card from defending player's "
    "graveyard. If you do, copy it. You may cast the copy by paying {3} rather than paying its "
    'mana cost."'
)
_DANCERS_CHAKRAMS_GRANT_TEXT = (
    'Equipped creature gets +2/+2, has lifelink and "Other commanders you control get +2/+2 and '
    'have lifelink," and is a Performer in addition to its other types.'
)


def _normalize_line(material_line_for: Any, text: str) -> str:
    return normalize_line(material_line_for(text))


def _wire_node(
    face: OracleFaceIR,
    node: OracleNode,
    residuals: list[Any],
    *,
    gate: Any,
    reason: str,
    template_id: str,
    op: str,
    mechanics: tuple[str, ...],
    event: str | None = None,
    event_condition: dict[str, Any] | None = None,
) -> OracleNode:
    closure = gate.closure
    span = SourceSpan(node.span.start, node.span.end, node.span.line)
    text = face.oracle_text[span.start:span.end]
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
    resolved_event = node.event if event is None else event
    resolved_event_condition = node.event_condition if event_condition is None else event_condition
    return OracleNode(
        node_id=node.node_id,
        kind=node.kind,
        text=text,
        span=span,
        active_zone="battlefield",
        event=resolved_event,
        event_condition=resolved_event_condition,
        lowerable=False,
        exact=not blocked,
        template_id=template_id,
        effects=({"op": op, MARKER_FIELD: 1},),
        mechanics=mechanics,
        residual_ids=blocked,
        capability_dependencies=tuple(sorted(gate.capabilities)),
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def _compile_assault_suit_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != "Assault Suit" or len(nodes) != 3:
            updated.append(face)
            continue
        if (
            _normalize_line(material_line_for, nodes[0].text) != _ASSAULT_SUIT_STATIC_TEXT.casefold()
            or _normalize_line(material_line_for, nodes[1].text) != _ASSAULT_SUIT_UPKEEP_TEXT.casefold()
            or nodes[2].residual_ids
        ):
            updated.append(face)
            continue
        gate = explicit_capabilities_gate(
            ASSAULT_SUIT_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        residuals: list[Any] = []
        n0 = _wire_node(
            face,
            nodes[0],
            residuals,
            gate=gate,
            reason=(
                "Assault Suit static bonus, haste, attack restriction, and sacrifice lock "
                "require the trusted p2.equip_token.assault_suit contract."
            ),
            template_id="p2-assault-suit-static-v1",
            op="p2_assault_suit_static",
            mechanics=(
                "p2-equip-token-assault-suit-static",
                "cr-301-5-equipment",
                "cr-508-1c-attack-restrictions",
                "cr-613-4c-pt-modify",
                "cr-613-6-ability-grant",
                "cr-701-17a-sacrifice-prohibition",
            ),
            event="continuous",
        )
        n1 = _wire_node(
            face,
            nodes[1],
            residuals,
            gate=gate,
            reason=(
                "Assault Suit opponent-upkeep optional control donation and untap require "
                "the trusted p2.equip_token.assault_suit contract."
            ),
            template_id="p2-assault-suit-upkeep-trigger-v1",
            op="p2_assault_suit_upkeep_trigger",
            mechanics=(
                "p2-equip-token-assault-suit-upkeep",
                "cr-603-1-triggered-abilities",
                "cr-611-2-control-duration",
            ),
            event="step.begin",
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n0, n1, nodes[2]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def _compile_conformer_shuriken_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != "Conformer Shuriken" or len(nodes) != 2:
            updated.append(face)
            continue
        if (
            _normalize_line(material_line_for, nodes[0].text) != _CONFORMER_SHURIKEN_GRANT_TEXT.casefold()
            or nodes[1].residual_ids
        ):
            updated.append(face)
            continue
        gate = explicit_capabilities_gate(
            CONFORMER_SHURIKEN_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        residuals: list[Any] = []
        n0 = _wire_node(
            face,
            nodes[0],
            residuals,
            gate=gate,
            reason=(
                "Conformer Shuriken granted attack trigger (tap defender's creature and add "
                "+1/+1 counters equal to positive power difference) requires the trusted "
                "p2.equip_token.conformer_shuriken contract."
            ),
            template_id="p2-conformer-shuriken-attack-grant-v1",
            op="p2_conformer_shuriken_attack_grant",
            mechanics=(
                "p2-equip-token-conformer-shuriken",
                "cr-122-1a-plus-one-counters",
                "cr-301-5-equipment",
                "cr-508-1-declare-attackers",
                "cr-603-1-triggered-abilities",
                "cr-701-21a-tap",
            ),
            event="continuous",
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n0, nodes[1]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def _compile_psychic_paper_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != "Psychic Paper" or len(nodes) != 3:
            updated.append(face)
            continue
        if (
            _normalize_line(material_line_for, nodes[0].text) != _PSYCHIC_PAPER_CHOICE_TEXT.casefold()
            or _normalize_line(material_line_for, nodes[1].text) != _PSYCHIC_PAPER_STATIC_TEXT.casefold()
            or nodes[2].residual_ids
        ):
            updated.append(face)
            continue
        gate = explicit_capabilities_gate(
            PSYCHIC_PAPER_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        residuals: list[Any] = []
        n0 = _wire_node(
            face,
            nodes[0],
            residuals,
            gate=gate,
            reason=(
                "Psychic Paper attach-time creature card name and creature type choice requires "
                "the trusted p2.equip_token.psychic_paper contract."
            ),
            template_id="p2-psychic-paper-attach-choice-v1",
            op="p2_psychic_paper_attach_choice",
            mechanics=(
                "p2-equip-token-psychic-paper-choice",
                "cr-205-3m-creature-types",
                "cr-301-5-equipment",
                "cr-614-12-attach-replacement",
            ),
            event="continuous",
        )
        n1 = _wire_node(
            face,
            nodes[1],
            residuals,
            gate=gate,
            reason=(
                "Psychic Paper static ward {1}, unblockable, and last-chosen name/creature type "
                "override require the trusted p2.equip_token.psychic_paper contract."
            ),
            template_id="p2-psychic-paper-static-v1",
            op="p2_psychic_paper_static",
            mechanics=(
                "p2-equip-token-psychic-paper-static",
                "cr-205-3m-creature-types",
                "cr-509-1b-block-restrictions",
                "cr-613-1d-type-changing",
                "cr-702-21a-ward",
            ),
            event="continuous",
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n0, n1, nodes[2]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def _compile_planisphere_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != "Astrologian's Planisphere" or len(nodes) != 3:
            updated.append(face)
            continue
        if (
            nodes[0].residual_ids
            or _normalize_line(material_line_for, nodes[1].text) != _PLANISPHERE_GRANT_TEXT.casefold()
            or nodes[2].residual_ids
        ):
            updated.append(face)
            continue
        gate = explicit_capabilities_gate(
            PLANISPHERE_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        residuals: list[Any] = []
        n1 = _wire_node(
            face,
            nodes[1],
            residuals,
            gate=gate,
            reason=(
                "Astrologian's Planisphere Wizard subtype grant and noncreature-cast / third-draw "
                "+1/+1 counter trigger require the trusted p2.equip_token.astrologians_planisphere "
                "contract."
            ),
            template_id="p2-planisphere-static-trigger-grant-v1",
            op="p2_planisphere_static_trigger_grant",
            mechanics=(
                "p2-equip-token-planisphere",
                "cr-121-1-draw",
                "cr-122-1a-plus-one-counters",
                "cr-205-3m-creature-types",
                "cr-301-5-equipment",
                "cr-603-2-triggered-abilities",
                "cr-702-182a-job-select",
            ),
            event="continuous",
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], n1, nodes[2]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def _compile_blue_mages_cane_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != "Blue Mage's Cane" or len(nodes) != 3:
            updated.append(face)
            continue
        if (
            nodes[0].residual_ids
            or _normalize_line(material_line_for, nodes[1].text) != _BLUE_MAGES_CANE_GRANT_TEXT.casefold()
            or nodes[2].residual_ids
        ):
            updated.append(face)
            continue
        gate = explicit_capabilities_gate(
            BLUE_MAGES_CANE_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        residuals: list[Any] = []
        n1 = _wire_node(
            face,
            nodes[1],
            residuals,
            gate=gate,
            reason=(
                "Blue Mage's Cane +0/+2, Wizard subtype grant, and attack-triggered graveyard "
                "instant/sorcery exile-copy-{3} cast require the trusted "
                "p2.equip_token.blue_mages_cane contract."
            ),
            template_id="p2-blue-mages-cane-static-attack-grant-v1",
            op="p2_blue_mages_cane_static_attack_grant",
            mechanics=(
                "p2-equip-token-blue-mages-cane",
                "cr-118-9-alternative-cost",
                "cr-205-3m-creature-types",
                "cr-301-5-equipment",
                "cr-603-2-triggered-abilities",
                "cr-702-182a-job-select",
                "cr-707-10-copying-spells",
            ),
            event="continuous",
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], n1, nodes[2]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def _compile_dancers_chakrams_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != "Dancer's Chakrams" or len(nodes) != 3:
            updated.append(face)
            continue
        if (
            nodes[0].residual_ids
            or _normalize_line(material_line_for, nodes[1].text) != _DANCERS_CHAKRAMS_GRANT_TEXT.casefold()
            or nodes[2].residual_ids
        ):
            updated.append(face)
            continue
        gate = explicit_capabilities_gate(
            DANCERS_CHAKRAMS_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        residuals: list[Any] = []
        n1 = _wire_node(
            face,
            nodes[1],
            residuals,
            gate=gate,
            reason=(
                "Dancer's Chakrams +2/+2, lifelink, Performer subtype grant, and other-commanders "
                "anthem require the trusted p2.equip_token.dancers_chakrams contract."
            ),
            template_id="p2-dancers-chakrams-static-anthem-v1",
            op="p2_dancers_chakrams_static_anthem",
            mechanics=(
                "p2-equip-token-dancers-chakrams",
                "cr-205-3m-creature-types",
                "cr-301-5-equipment",
                "cr-613-4c-pt-modify",
                "cr-613-6-ability-grant",
                "cr-702-15a-lifelink",
                "cr-702-182a-job-select",
                "cr-903-3-commander",
            ),
            event="continuous",
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], n1, nodes[2]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({"Assault Suit"}),
        compile_fn=_compile_assault_suit_faces,
        required_capabilities=ASSAULT_SUIT_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({"Conformer Shuriken"}),
        compile_fn=_compile_conformer_shuriken_faces,
        required_capabilities=CONFORMER_SHURIKEN_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({"Psychic Paper"}),
        compile_fn=_compile_psychic_paper_faces,
        required_capabilities=PSYCHIC_PAPER_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({"Astrologian's Planisphere"}),
        compile_fn=_compile_planisphere_faces,
        required_capabilities=PLANISPHERE_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({"Blue Mage's Cane"}),
        compile_fn=_compile_blue_mages_cane_faces,
        required_capabilities=BLUE_MAGES_CANE_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({"Dancer's Chakrams"}),
        compile_fn=_compile_dancers_chakrams_faces,
        required_capabilities=DANCERS_CHAKRAMS_DEPENDENCIES,
    ),
)

__all__ = [
    "ASSAULT_SUIT_DEPENDENCIES",
    "BLUE_MAGES_CANE_DEPENDENCIES",
    "CONFORMER_SHURIKEN_DEPENDENCIES",
    "DANCERS_CHAKRAMS_DEPENDENCIES",
    "MARKER_FIELD",
    "P2_FACE_HANDLERS",
    "PLANISPHERE_DEPENDENCIES",
    "PSYCHIC_PAPER_DEPENDENCIES",
]
