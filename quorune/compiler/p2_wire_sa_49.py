"""P2 face-handler wiring for Stage A ``sa-49`` (6 Commander precon cards).

Leaves all already-exact baseline nodes untouched:
- ``Necropolis Fiend`` ``front:n1:delve`` (Delve) & ``front:n2`` (Flying)
- ``Neriv, Crackling Vanguard`` ``front:n1`` (Flying, deathtouch) & ``front:n2`` (ETB Goblins)
- ``Protector of the Wastes`` ``front:n1`` (Flying) & ``front:n3`` (Monstrosity 3)
- ``Shiko and Narset, Unified`` ``front:n1`` (Flying, vigilance)

Wires only residual nodes as typed, fail-closed ``OracleNode`` entries with
``lowerable=False`` gated via ``explicit_capabilities_gate``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_sa_49 import (
    CAPABILITY_NECROPOLIS_FIEND_ACTIVATED,
    CAPABILITY_NERIV_ATTACK_EXILE,
    CAPABILITY_PROTECTOR_EXILE_TRIGGER,
    CAPABILITY_REUNION_REANIMATE,
    CAPABILITY_SELVALAS_STAMPEDE,
    CAPABILITY_SHIKO_NARSET_FLURRY,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

_MARKER_FIELD = "p2_sa_49_version"

# Verified trusted dependencies from quorune/rules/capability-registry.json
NECROPOLIS_FIEND_DEPS: tuple[str, ...] = (
    "activation.cost.exile_graveyard_cards",
    "casting.payment.delve",
)
NERIV_ATTACK_EXILE_DEPS: tuple[str, ...] = (
    "token.creation.fixed_definition",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
)
PROTECTOR_EXILE_DEPS: tuple[str, ...] = (
    "keyword_action.monstrosity.fixed",
    "permanent.designation.monstrous",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)
REUNION_REANIMATE_DEPS: tuple[str, ...] = (
    "card.exile.public_graveyard",
    "zone.change.destination_replacement",
)
SELVALAS_STAMPEDE_DEPS: tuple[str, ...] = (
    "library.order.fixed_target_then_optional_shuffle",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
)
SHIKO_NARSET_FLURRY_DEPS: tuple[str, ...] = (
    "stack.copy.cast_event_spell",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)

NECROPOLIS_FIEND_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_NECROPOLIS_FIEND_ACTIVATED, *NECROPOLIS_FIEND_DEPS})
)
NERIV_ATTACK_EXILE_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_NERIV_ATTACK_EXILE, *NERIV_ATTACK_EXILE_DEPS})
)
PROTECTOR_EXILE_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_PROTECTOR_EXILE_TRIGGER, *PROTECTOR_EXILE_DEPS})
)
REUNION_REANIMATE_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_REUNION_REANIMATE, *REUNION_REANIMATE_DEPS})
)
SELVALAS_STAMPEDE_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_SELVALAS_STAMPEDE, *SELVALAS_STAMPEDE_DEPS})
)
SHIKO_NARSET_FLURRY_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_SHIKO_NARSET_FLURRY, *SHIKO_NARSET_FLURRY_DEPS})
)

_NECROPOLIS_FIEND_TEXT = (
    "{X}, {T}, Exile X cards from your graveyard: Target creature gets -X/-X until end of turn."
)
_NERIV_ATTACK_TEXT = (
    "Whenever Neriv attacks, exile a number of cards from the top of your library equal to "
    "the number of differently named tokens you control. During any turn you attacked with "
    "a commander, you may play those cards."
)
_PROTECTOR_TRIGGER_TEXT = (
    "When this creature enters or becomes monstrous, exile up to two target artifacts "
    "and/or enchantments controlled by different players."
)
_REUNION_TEXT = (
    "Return any number of target creature cards with total power 10 or less from your "
    "graveyard to the battlefield. Exile Reunion of the House."
)
_SELVALAS_STAMPEDE_TEXT = (
    "Council's dilemma — Starting with you, each player votes for wild or free. Reveal cards "
    "from the top of your library until you reveal a creature card for each wild vote. Put "
    "those creature cards onto the battlefield, then shuffle the rest into your library. You "
    "may put a permanent card from your hand onto the battlefield for each free vote."
)
_SHIKO_NARSET_TEXT = (
    "Flurry — Whenever you cast your second spell each turn, copy that spell if it targets a "
    "permanent or player, and you may choose new targets for the copy. If you don't copy a "
    "spell this way, draw a card."
)


def _norm_text(text: str) -> str:
    return " ".join(text.split()).casefold()


def _node_matches(node: OracleNode, expected_text: str, material_line_for: Any) -> bool:
    line = material_line_for(node.text)
    target = _norm_text(expected_text)
    return _norm_text(line) == target or _norm_text(node.text) == target


def _wire_node(
    *,
    face: OracleFaceIR,
    node: OracleNode,
    residuals: list[Any],
    kind: str,
    active_zone: str,
    event: str | None,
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
    text = face.oracle_text[span.start:span.end]
    blocked = (
        append_residual(
            residuals,
            kind="dependency_contract",
            text=text,
            span=span,
            reason=reason,
            blockers=gate.blockers,
        ),
    ) if gate.blockers else ()
    return OracleNode(
        node_id=node.node_id,
        kind=kind,
        text=text,
        span=span,
        active_zone=active_zone,
        event=event,
        event_condition=None,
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


def compile_necropolis_fiend_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Necropolis Fiend" or len(face.nodes) != 3:
            updated.append(face)
            continue
        n0, n1, n2 = face.nodes
        if not _node_matches(n2, _NECROPOLIS_FIEND_TEXT, material_line_for):
            updated.append(face)
            continue
        preserved_ids = set(n0.residual_ids) | set(n1.residual_ids)
        residuals = [r for r in face.residuals if r.residual_id in preserved_ids]
        w2 = _wire_node(
            face=face,
            node=n2,
            residuals=residuals,
            kind="activated_ability",
            active_zone="battlefield",
            event=None,
            template_id="p2-sa-49-necropolis-fiend-activated-v1",
            operation="p2_sa_49_necropolis_fiend_activated",
            mechanics=("p2-sa-49-exile-x-graveyard-minus-x", "cr-107-3a", "cr-602-2", "cr-613-4c"),
            required_capabilities=NECROPOLIS_FIEND_CAPS,
            reason="Necropolis Fiend activated ability requires X exile graveyard cost and -X/-X until end of turn.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n0, n1, w2),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_neriv_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Neriv, Crackling Vanguard" or len(face.nodes) != 3:
            updated.append(face)
            continue
        n0, n1, n2 = face.nodes
        if not _node_matches(n2, _NERIV_ATTACK_TEXT, material_line_for):
            updated.append(face)
            continue
        preserved_ids = set(n0.residual_ids) | set(n1.residual_ids)
        residuals = [r for r in face.residuals if r.residual_id in preserved_ids]
        w2 = _wire_node(
            face=face,
            node=n2,
            residuals=residuals,
            kind="triggered_ability",
            active_zone="battlefield",
            event="creature.attacks",
            template_id="p2-sa-49-neriv-attack-exile-v1",
            operation="p2_sa_49_neriv_attack_exile",
            mechanics=("p2-sa-49-distinct-token-impulse-exile", "cr-111-4", "cr-603-2"),
            required_capabilities=NERIV_ATTACK_EXILE_CAPS,
            reason="Neriv attack trigger exiles top cards equal to differently named tokens and grants play if commander attacked.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n0, n1, w2),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_protector_of_the_wastes_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Protector of the Wastes" or len(face.nodes) != 3:
            updated.append(face)
            continue
        n0, n1, n2 = face.nodes
        if not _node_matches(n1, _PROTECTOR_TRIGGER_TEXT, material_line_for):
            updated.append(face)
            continue
        preserved_ids = set(n0.residual_ids) | set(n2.residual_ids)
        residuals = [r for r in face.residuals if r.residual_id in preserved_ids]
        w1 = _wire_node(
            face=face,
            node=n1,
            residuals=residuals,
            kind="triggered_ability",
            active_zone="battlefield",
            event="creature.enters_or_becomes_monstrous",
            template_id="p2-sa-49-protector-exile-trigger-v1",
            operation="p2_sa_49_protector_exile_trigger",
            mechanics=("p2-sa-49-etb-monstrous-exile-two", "cr-115-1", "cr-603-2", "cr-701-37a"),
            required_capabilities=PROTECTOR_EXILE_CAPS,
            reason="Protector of the Wastes trigger exiles up to two target artifacts/enchantments controlled by different players.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n0, w1, n2),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_reunion_of_the_house_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Reunion of the House" or len(face.nodes) != 1:
            updated.append(face)
            continue
        node = face.nodes[0]
        if not _node_matches(node, _REUNION_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wire_node(
            face=face,
            node=node,
            residuals=residuals,
            kind="spell_ability",
            active_zone="stack",
            event=None,
            template_id="p2-sa-49-reunion-reanimate-v1",
            operation="p2_sa_49_reunion_reanimate",
            mechanics=("p2-sa-49-total-power-ten-reanimate", "cr-115-1c", "cr-208-3", "cr-608-2b"),
            required_capabilities=REUNION_REANIMATE_CAPS,
            reason="Reunion of the House returns any number of target creature cards with total power 10 or less and exiles itself.",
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


def compile_selvalas_stampede_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Selvala's Stampede" or len(face.nodes) != 1:
            updated.append(face)
            continue
        node = face.nodes[0]
        if not _node_matches(node, _SELVALAS_STAMPEDE_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wire_node(
            face=face,
            node=node,
            residuals=residuals,
            kind="spell_ability",
            active_zone="stack",
            event=None,
            template_id="p2-sa-49-selvalas-stampede-v1",
            operation="p2_sa_49_selvalas_stampede",
            mechanics=("p2-sa-49-councils-dilemma-stampede", "cr-603-3b", "cr-608-2c", "cr-701-24"),
            required_capabilities=SELVALAS_STAMPEDE_CAPS,
            reason="Selvala's Stampede runs Council's dilemma voting for wild/free reveals and hand permanent drops.",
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


def compile_shiko_narset_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Shiko and Narset, Unified" or len(face.nodes) != 2:
            updated.append(face)
            continue
        n0, n1 = face.nodes
        if not _node_matches(n1, _SHIKO_NARSET_TEXT, material_line_for):
            updated.append(face)
            continue
        preserved_ids = set(n0.residual_ids)
        residuals = [r for r in face.residuals if r.residual_id in preserved_ids]
        w1 = _wire_node(
            face=face,
            node=n1,
            residuals=residuals,
            kind="triggered_ability",
            active_zone="battlefield",
            event="spell.cast_second_each_turn",
            template_id="p2-sa-49-shiko-narset-flurry-v1",
            operation="p2_sa_49_shiko_narset_flurry",
            mechanics=("p2-sa-49-flurry-copy-or-draw", "cr-121-1", "cr-603-2", "cr-707-10f"),
            required_capabilities=SHIKO_NARSET_FLURRY_CAPS,
            reason="Shiko and Narset flurry trigger copies targeting second spells or draws a card otherwise.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n0, w1),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        frozenset({"Necropolis Fiend"}),
        compile_necropolis_fiend_faces,
        required_capabilities=NECROPOLIS_FIEND_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Neriv, Crackling Vanguard"}),
        compile_neriv_faces,
        required_capabilities=NERIV_ATTACK_EXILE_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Protector of the Wastes"}),
        compile_protector_of_the_wastes_faces,
        required_capabilities=PROTECTOR_EXILE_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Reunion of the House"}),
        compile_reunion_of_the_house_faces,
        required_capabilities=REUNION_REANIMATE_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Selvala's Stampede"}),
        compile_selvalas_stampede_faces,
        required_capabilities=SELVALAS_STAMPEDE_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Shiko and Narset, Unified"}),
        compile_shiko_narset_faces,
        required_capabilities=SHIKO_NARSET_FLURRY_CAPS,
    ),
)

__all__ = [
    "NECROPOLIS_FIEND_CAPS",
    "NECROPOLIS_FIEND_DEPS",
    "NERIV_ATTACK_EXILE_CAPS",
    "NERIV_ATTACK_EXILE_DEPS",
    "P2_FACE_HANDLERS",
    "PROTECTOR_EXILE_CAPS",
    "PROTECTOR_EXILE_DEPS",
    "REUNION_REANIMATE_CAPS",
    "REUNION_REANIMATE_DEPS",
    "SELVALAS_STAMPEDE_CAPS",
    "SELVALAS_STAMPEDE_DEPS",
    "SHIKO_NARSET_FLURRY_CAPS",
    "SHIKO_NARSET_FLURRY_DEPS",
    "compile_necropolis_fiend_faces",
    "compile_neriv_faces",
    "compile_protector_of_the_wastes_faces",
    "compile_reunion_of_the_house_faces",
    "compile_selvalas_stampede_faces",
    "compile_shiko_narset_faces",
]
