"""P2 face-handler wiring for Stage A ``sa-04`` (2026-11-13 TRC Commander precon cards).

Covers the 5 cards with baseline compiler residuals:
- Extraction Integrant (front:n1)
- Ezri Dax, Newly Joined (front:n2; front:n1:flash already exact and preserved)
- Gift of Perfection (front:n1)
- Grilka, Widowed Warrior (front:n1)
- Guinan, Ancient Advisor (front:n1)

``Geordi La Forge, Innovator`` is already ``exact`` in baseline compilation and is NOT registered.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_sa_04 import (
    EXTRACTION_INTEGRANT_CAPABILITY,
    EXTRACTION_INTEGRANT_NAME,
    EZRI_DAX_CAPABILITY,
    EZRI_DAX_NAME,
    GIFT_OF_PERFECTION_CAPABILITY,
    GIFT_OF_PERFECTION_NAME,
    GRILKA_CAPABILITY,
    GRILKA_NAME,
    GUINAN_CAPABILITY,
    GUINAN_NAME,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

EXTRACTION_INTEGRANT_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            EXTRACTION_INTEGRANT_CAPABILITY,
            "combat.block.menace",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

EZRI_DAX_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            EZRI_DAX_CAPABILITY,
            "timing.cast.printed_flash",
            "zone.change.destination_replacement",
        }
    )
)

GIFT_OF_PERFECTION_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            GIFT_OF_PERFECTION_CAPABILITY,
            "zone.change.destination_replacement",
        }
    )
)

GRILKA_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            GRILKA_CAPABILITY,
            "combat.attack.haste",
            "combat.damage.assignment.trample",
            "token.creation.fixed_definition",
            "trigger.effect.fixed_event",
            "trigger.event.normalized_damage",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        }
    )
)

GUINAN_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            GUINAN_CAPABILITY,
            "counter.placement.mixed_controlled_recipients_plus_one",
            "zone.draw.library_to_hand",
        }
    )
)

_MARKER_FIELD = "p2_sa_04_version"

_EXTRACTION_INTEGRANT_TEXT = (
    'Artifact creatures you control have menace and '
    '"Whenever a creature blocks this creature, that creature gets -1/-1 until end of turn."'
)
_EZRI_DAX_TEXT = (
    "You may have Ezri Dax enter as a copy of any creature card in your graveyard that was put "
    "there from the battlefield this turn, except her name is Ezri Dax, Newly Joined and she's "
    "a legendary Trill in addition to her other types."
)
_GIFT_OF_PERFECTION_TEXT = (
    "Each opponent reveals cards from the top of their library until they reveal a creature card. "
    "Assimilate one of the creature cards revealed this way. Then each opponent puts the other "
    "cards they revealed this way on the bottom of their library in a random order."
)
_GRILKA_TEXT = (
    "When Grilka enters, gain control of target creature an opponent controls until end of turn. "
    "Untap it. Until end of turn, it gains trample, haste, and "
    '"Whenever this creature deals combat damage to a player, create that many tapped Treasure tokens."'
)
_GUINAN_TEXT = (
    "{1}, {T}: Put a +1/+1 counter on each creature you control that entered this turn. "
    "If you put two or more +1/+1 counters on creatures this way, draw a card."
)


def _norm(text: str) -> str:
    return " ".join(text.split()).casefold()


def _replace_single_node(
    face: OracleFaceIR,
    *,
    node_index: int,
    node_kind: str,
    template_id: str,
    operation: str,
    caps: tuple[str, ...],
    reason: str,
    active_zone: str,
    mechanics: tuple[str, ...],
    capability_registry: Any,
    capability_profile: str,
    event: str | None = None,
) -> OracleFaceIR:
    nodes = list(face.nodes)
    target = nodes[node_index]
    residuals = [
        r for r in face.residuals if r.residual_id not in set(target.residual_ids)
    ]
    gate = explicit_capabilities_gate(
        caps,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    closure = gate.closure
    span = SourceSpan(target.span.start, target.span.end, target.span.line)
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
    nodes[node_index] = OracleNode(
        node_id=target.node_id,
        kind=node_kind,
        text=text,
        span=span,
        active_zone=active_zone,
        event=event,
        # Dedicated sa-04 rules contract; not a generic SemanticProgram op.
        lowerable=False,
        exact=not blocked,
        template_id=template_id,
        effects=({"op": operation, _MARKER_FIELD: 1},),
        mechanics=mechanics,
        residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
    return OracleFaceIR(
        face_id=face.face_id,
        face_name=face.face_name,
        oracle_text=face.oracle_text,
        nodes=tuple(nodes),
        residuals=tuple(residuals),
    )


def _compile_extraction_integrant(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != EXTRACTION_INTEGRANT_NAME or len(face.nodes) != 1:
            updated.append(face)
            continue
        if _norm(material_line_for(face.nodes[0].text)) != _norm(_EXTRACTION_INTEGRANT_TEXT):
            updated.append(face)
            continue
        if face.nodes[0].exact:
            updated.append(face)
            continue
        updated.append(
            _replace_single_node(
                face,
                node_index=0,
                node_kind="static_ability",
                template_id="p2-sa-04-extraction-integrant-v1",
                operation="extraction_integrant_grant",
                caps=EXTRACTION_INTEGRANT_CAPS,
                reason="Extraction Integrant requires artifact creature menace and per-blocker shrink trigger grant.",
                active_zone="battlefield",
                mechanics=("extraction-integrant", "menace", "cr-613-layers", "cr-603-triggers"),
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
        )
    return tuple(updated)


def _compile_ezri_dax(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != EZRI_DAX_NAME or len(face.nodes) != 2:
            updated.append(face)
            continue
        # Preserve front:n1:flash untouched when already exact.
        if _norm(material_line_for(face.nodes[1].text)) != _norm(_EZRI_DAX_TEXT):
            updated.append(face)
            continue
        if face.nodes[1].exact:
            updated.append(face)
            continue
        updated.append(
            _replace_single_node(
                face,
                node_index=1,
                node_kind="static_ability",
                template_id="p2-sa-04-ezri-dax-newly-joined-v1",
                operation="ezri_dax_graveyard_copy_entry",
                caps=EZRI_DAX_CAPS,
                reason="Ezri Dax, Newly Joined requires graveyard-from-battlefield-this-turn copy entry replacement.",
                active_zone="battlefield",
                mechanics=("ezri-dax-newly-joined", "cr-707-copying-objects", "cr-614-replacement-effects"),
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
        )
    return tuple(updated)


def _compile_gift_of_perfection(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != GIFT_OF_PERFECTION_NAME or len(face.nodes) != 1:
            updated.append(face)
            continue
        if _norm(material_line_for(face.nodes[0].text)) != _norm(_GIFT_OF_PERFECTION_TEXT):
            updated.append(face)
            continue
        if face.nodes[0].exact:
            updated.append(face)
            continue
        updated.append(
            _replace_single_node(
                face,
                node_index=0,
                node_kind="spell_ability",
                template_id="p2-sa-04-gift-of-perfection-v1",
                operation="gift_of_perfection_assimilate",
                caps=GIFT_OF_PERFECTION_CAPS,
                reason="Gift of Perfection requires opponent reveal-until-creature, assimilate, and random bottom ordering.",
                active_zone="stack",
                mechanics=("gift-of-perfection", "assimilate", "cr-613-layers", "cr-701-shuffle"),
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
        )
    return tuple(updated)


def _compile_grilka(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != GRILKA_NAME or len(face.nodes) != 1:
            updated.append(face)
            continue
        if _norm(material_line_for(face.nodes[0].text)) != _norm(_GRILKA_TEXT):
            updated.append(face)
            continue
        if face.nodes[0].exact:
            updated.append(face)
            continue
        updated.append(
            _replace_single_node(
                face,
                node_index=0,
                node_kind="triggered_ability",
                template_id="p2-sa-04-grilka-widowed-warrior-v1",
                operation="grilka_etb_steal_treasure_saboteur",
                caps=GRILKA_CAPS,
                reason="Grilka, Widowed Warrior requires temporary control steal, keyword grants, and tapped Treasure saboteur trigger.",
                active_zone="battlefield",
                event="permanent.enters_battlefield",
                mechanics=("grilka-widowed-warrior", "haste", "trample", "treasure", "cr-603-triggers"),
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
        )
    return tuple(updated)


def _compile_guinan(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != GUINAN_NAME or len(face.nodes) != 1:
            updated.append(face)
            continue
        if _norm(material_line_for(face.nodes[0].text)) != _norm(_GUINAN_TEXT):
            updated.append(face)
            continue
        if face.nodes[0].exact:
            updated.append(face)
            continue
        updated.append(
            _replace_single_node(
                face,
                node_index=0,
                node_kind="activated_ability",
                template_id="p2-sa-04-guinan-ancient-advisor-v1",
                operation="guinan_entered_this_turn_counters_draw",
                caps=GUINAN_CAPS,
                reason="Guinan, Ancient Advisor requires entered-this-turn +1/+1 counter placement and >=2 threshold draw.",
                active_zone="battlefield",
                mechanics=("guinan-ancient-advisor", "cr-602-activated-abilities", "cr-122-counters"),
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({EXTRACTION_INTEGRANT_NAME}),
        compile_fn=_compile_extraction_integrant,
        source="p2_wire_sa_04",
        required_capabilities=EXTRACTION_INTEGRANT_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({EZRI_DAX_NAME}),
        compile_fn=_compile_ezri_dax,
        source="p2_wire_sa_04",
        required_capabilities=EZRI_DAX_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({GIFT_OF_PERFECTION_NAME}),
        compile_fn=_compile_gift_of_perfection,
        source="p2_wire_sa_04",
        required_capabilities=GIFT_OF_PERFECTION_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({GRILKA_NAME}),
        compile_fn=_compile_grilka,
        source="p2_wire_sa_04",
        required_capabilities=GRILKA_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({GUINAN_NAME}),
        compile_fn=_compile_guinan,
        source="p2_wire_sa_04",
        required_capabilities=GUINAN_CAPS,
    ),
)

__all__ = [
    "EXTRACTION_INTEGRANT_CAPS",
    "EZRI_DAX_CAPS",
    "GIFT_OF_PERFECTION_CAPS",
    "GRILKA_CAPS",
    "GUINAN_CAPS",
    "P2_FACE_HANDLERS",
]
