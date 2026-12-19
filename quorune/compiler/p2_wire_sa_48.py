"""P2 face-handler wiring for Stage A ``sa-48`` (6 newest Commander precon cards).

Leaves already-exact card and nodes untouched:
- ``Lord of the Forsaken`` (entire card already exact — NOT registered here)
- ``Hammerhead Tyrant`` ``front:n1`` (Flying, ``printed-keyword-list-v1``)
- ``Infantry Shield`` ``front:n2`` (Equip {2}, ``printed-keyword-list-v1``)
- ``Lier, Disciple of the Drowned`` ``front:n1`` (Spells can't be countered,
  ``static-spell-query-uncounterable-v1``)

Wires only residual nodes as typed, fail-closed ``OracleNode`` entries with
``lowerable=False`` gated via ``explicit_capabilities_gate``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_sa_48 import (
    CAPABILITY_HAMMERHEAD_BOUNCE,
    CAPABILITY_INFANTRY_SHIELD,
    CAPABILITY_IRONWILL_FORGER,
    CAPABILITY_KAYA_MINUS_SIX,
    CAPABILITY_KAYA_MINUS_TWO,
    CAPABILITY_KAYA_PLUS_ONE,
    CAPABILITY_LIER_FLASHBACK,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

_MARKER_FIELD = "p2_sa_48_version"

# Verified trusted dependencies from quorune/rules/capability-registry.json
HAMMERHEAD_BOUNCE_DEPS: tuple[str, ...] = (
    "permanent.return.owner_hand",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
INFANTRY_SHIELD_DEPS: tuple[str, ...] = (
    "attachment.equip.fixed_mana",
    "combat.block.menace",
    "token.creation.fixed_definition",
    "trigger.keyword.mobilize.fixed",
)
IRONWILL_FORGER_DEPS: tuple[str, ...] = (
    "token.creation.fixed_copy",
    "trigger.placement.apnap",
)
KAYA_PLUS_ONE_DEPS: tuple[str, ...] = (
    "activation.loyalty.committed_usage",
    "combat.damage.assignment.deathtouch",
    "continuous.ability.fixed_query_keyword_grant",
)
KAYA_MINUS_TWO_DEPS: tuple[str, ...] = (
    "activation.loyalty.committed_usage",
    "token.creation.global_quantity_replacement",
)
KAYA_MINUS_SIX_DEPS: tuple[str, ...] = (
    "activation.loyalty.committed_usage",
    "card.exile.public_graveyard",
    "combat.block.flying",
    "token.creation.fixed_definition",
)
LIER_FLASHBACK_DEPS: tuple[str, ...] = (
    "casting.flashback.target_printed_mana_until_cleanup",
    "stack.counter.prohibition.fixed_query_static",
    "zone.change.destination_replacement",
)

HAMMERHEAD_BOUNCE_CAPS: tuple[str, ...] = tuple(sorted({CAPABILITY_HAMMERHEAD_BOUNCE, *HAMMERHEAD_BOUNCE_DEPS}))
INFANTRY_SHIELD_CAPS: tuple[str, ...] = tuple(sorted({CAPABILITY_INFANTRY_SHIELD, *INFANTRY_SHIELD_DEPS}))
IRONWILL_FORGER_CAPS: tuple[str, ...] = tuple(sorted({CAPABILITY_IRONWILL_FORGER, *IRONWILL_FORGER_DEPS}))
KAYA_PLUS_ONE_CAPS: tuple[str, ...] = tuple(sorted({CAPABILITY_KAYA_PLUS_ONE, *KAYA_PLUS_ONE_DEPS}))
KAYA_MINUS_TWO_CAPS: tuple[str, ...] = tuple(sorted({CAPABILITY_KAYA_MINUS_TWO, *KAYA_MINUS_TWO_DEPS}))
KAYA_MINUS_SIX_CAPS: tuple[str, ...] = tuple(sorted({CAPABILITY_KAYA_MINUS_SIX, *KAYA_MINUS_SIX_DEPS}))
KAYA_ALL_CAPS: tuple[str, ...] = tuple(
    sorted({*KAYA_PLUS_ONE_CAPS, *KAYA_MINUS_TWO_CAPS, *KAYA_MINUS_SIX_CAPS})
)
LIER_FLASHBACK_CAPS: tuple[str, ...] = tuple(sorted({CAPABILITY_LIER_FLASHBACK, *LIER_FLASHBACK_DEPS}))

_HAMMERHEAD_TRIGGER_TEXT = (
    "Whenever you cast a spell, return up to one target nonland permanent an opponent "
    "controls with mana value less than or equal to that spell's mana value to its owner's hand."
)
_INFANTRY_SHIELD_STATIC_TEXT = (
    "Equipped creature has menace and mobilize X, where X is its power. (Whenever it attacks, "
    "create X tapped and attacking 1/1 red Warrior creature tokens. Sacrifice them at the "
    "beginning of the next end step.)"
)
_IRONWILL_FORGER_TEXT = (
    "Lieutenant — At the beginning of combat on your turn, if you control your commander, "
    "target nonlegendary creature you control gains myriad until end of turn. (Whenever it "
    "attacks, for each opponent other than defending player, you may create a token copy "
    "that's tapped and attacking that player or a planeswalker they control. Exile the tokens "
    "at end of combat.)"
)
_KAYA_PLUS_ONE_TEXT = (
    "+1: Creatures you control gain deathtouch until end of turn. Put a +1/+1 counter on "
    "up to one target creature token you control."
)
_KAYA_MINUS_TWO_TEXT = (
    "−2: Until end of turn, if one or more tokens would be created under your control, "
    "twice that many of those tokens are created instead."
)
_KAYA_MINUS_SIX_TEXT = (
    "−6: Exile all cards from all graveyards, then create a 1/1 white Spirit creature "
    "token with flying for each card exiled this way."
)
_LIER_FLASHBACK_TEXT = (
    "Each instant and sorcery card in your graveyard has flashback. The flashback cost is "
    "equal to that card's mana cost."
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


def compile_hammerhead_tyrant_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Hammerhead Tyrant" or len(face.nodes) != 2:
            updated.append(face)
            continue
        n0, n1 = face.nodes
        if not _node_matches(n1, _HAMMERHEAD_TRIGGER_TEXT, material_line_for):
            updated.append(face)
            continue
        # Preserve already-exact front:n1 (Flying) untouched!
        preserved_ids = set(n0.residual_ids)
        residuals = [r for r in face.residuals if r.residual_id in preserved_ids]
        w1 = _wire_node(
            face=face,
            node=n1,
            residuals=residuals,
            kind="triggered_ability",
            active_zone="battlefield",
            event="spell.cast",
            template_id="p2-sa-48-hammerhead-bounce-v1",
            operation="p2_sa_48_hammerhead_bounce",
            mechanics=("p2-sa-48-cast-spell-mv-bounce", "cr-202-3", "cr-202-3e", "cr-603-2"),
            required_capabilities=HAMMERHEAD_BOUNCE_CAPS,
            reason="Hammerhead Tyrant bounces up to one nonland opponent permanent with MV <= cast spell MV.",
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


def compile_infantry_shield_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Infantry Shield" or len(face.nodes) != 2:
            updated.append(face)
            continue
        n0, n1 = face.nodes
        if not _node_matches(n0, _INFANTRY_SHIELD_STATIC_TEXT, material_line_for):
            updated.append(face)
            continue
        # Preserve already-exact front:n2 (Equip {2}) untouched!
        preserved_ids = set(n1.residual_ids)
        residuals = [r for r in face.residuals if r.residual_id in preserved_ids]
        w0 = _wire_node(
            face=face,
            node=n0,
            residuals=residuals,
            kind="static_ability",
            active_zone="battlefield",
            event=None,
            template_id="p2-sa-48-infantry-shield-static-v1",
            operation="p2_sa_48_infantry_shield_static",
            mechanics=("p2-sa-48-equip-menace-mobilize-power", "cr-301-5", "cr-702-110", "cr-508-4"),
            required_capabilities=INFANTRY_SHIELD_CAPS,
            reason="Infantry Shield grants equipped creature menace and mobilize X where X is its power.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(w0, n1),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_ironwill_forger_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Ironwill Forger" or len(face.nodes) != 1:
            updated.append(face)
            continue
        n0 = face.nodes[0]
        if not _node_matches(n0, _IRONWILL_FORGER_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals: list[Any] = []
        w0 = _wire_node(
            face=face,
            node=n0,
            residuals=residuals,
            kind="triggered_ability",
            active_zone="battlefield",
            event="step.beginning_of_combat",
            template_id="p2-sa-48-ironwill-forger-myriad-v1",
            operation="p2_sa_48_ironwill_forger_myriad",
            mechanics=("p2-sa-48-lieutenant-myriad-grant", "cr-508-4", "cr-603-4", "cr-702-116", "cr-707-2"),
            required_capabilities=IRONWILL_FORGER_CAPS,
            reason="Ironwill Forger grants myriad until end of turn to target nonlegendary creature if you control your commander.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(w0,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_kaya_geist_hunter_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Kaya, Geist Hunter" or len(face.nodes) != 3:
            updated.append(face)
            continue
        n0, n1, n2 = face.nodes
        if not (
            _node_matches(n0, _KAYA_PLUS_ONE_TEXT, material_line_for)
            and _node_matches(n1, _KAYA_MINUS_TWO_TEXT, material_line_for)
            and _node_matches(n2, _KAYA_MINUS_SIX_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        w0 = _wire_node(
            face=face,
            node=n0,
            residuals=residuals,
            kind="activated_ability",
            active_zone="battlefield",
            event=None,
            template_id="p2-sa-48-kaya-plus-one-v1",
            operation="p2_sa_48_kaya_plus_one",
            mechanics=("p2-sa-48-kaya-team-deathtouch-token-counter", "cr-602-2", "cr-606-3", "cr-702-2"),
            required_capabilities=KAYA_PLUS_ONE_CAPS,
            reason="Kaya +1 grants deathtouch to creatures you control EOT and puts a +1/+1 counter on up to one creature token.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        w1 = _wire_node(
            face=face,
            node=n1,
            residuals=residuals,
            kind="activated_ability",
            active_zone="battlefield",
            event=None,
            template_id="p2-sa-48-kaya-minus-two-v1",
            operation="p2_sa_48_kaya_minus_two",
            mechanics=("p2-sa-48-kaya-token-doubler-eot", "cr-602-2", "cr-606-3", "cr-611-2b", "cr-614-1a"),
            required_capabilities=KAYA_MINUS_TWO_CAPS,
            reason="Kaya -2 doubles tokens created under your control until end of turn.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        w2 = _wire_node(
            face=face,
            node=n2,
            residuals=residuals,
            kind="activated_ability",
            active_zone="battlefield",
            event=None,
            template_id="p2-sa-48-kaya-minus-six-v1",
            operation="p2_sa_48_kaya_minus_six",
            mechanics=("p2-sa-48-kaya-exile-graveyards-spirits", "cr-111-1", "cr-602-2", "cr-606-3", "cr-702-9"),
            required_capabilities=KAYA_MINUS_SIX_CAPS,
            reason="Kaya -6 exiles all cards from all graveyards and creates a 1/1 white Spirit with flying for each.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(w0, w1, w2),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_lier_disciple_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Lier, Disciple of the Drowned" or len(face.nodes) != 2:
            updated.append(face)
            continue
        n0, n1 = face.nodes
        if not _node_matches(n1, _LIER_FLASHBACK_TEXT, material_line_for):
            updated.append(face)
            continue
        # Preserve already-exact front:n1 (Spells can't be countered.) untouched!
        preserved_ids = set(n0.residual_ids)
        residuals = [r for r in face.residuals if r.residual_id in preserved_ids]
        w1 = _wire_node(
            face=face,
            node=n1,
            residuals=residuals,
            kind="static_ability",
            active_zone="battlefield",
            event=None,
            template_id="p2-sa-48-lier-flashback-v1",
            operation="p2_sa_48_lier_flashback",
            mechanics=("p2-sa-48-lier-graveyard-flashback", "cr-601-2b", "cr-601-2f", "cr-613-1f", "cr-702-34a"),
            required_capabilities=LIER_FLASHBACK_CAPS,
            reason="Lier grants flashback equal to mana cost to each instant and sorcery card in your graveyard.",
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
        frozenset({"Hammerhead Tyrant"}),
        compile_hammerhead_tyrant_faces,
        required_capabilities=HAMMERHEAD_BOUNCE_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Infantry Shield"}),
        compile_infantry_shield_faces,
        required_capabilities=INFANTRY_SHIELD_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Ironwill Forger"}),
        compile_ironwill_forger_faces,
        required_capabilities=IRONWILL_FORGER_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Kaya, Geist Hunter"}),
        compile_kaya_geist_hunter_faces,
        required_capabilities=KAYA_ALL_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Lier, Disciple of the Drowned"}),
        compile_lier_disciple_faces,
        required_capabilities=LIER_FLASHBACK_CAPS,
    ),
)

__all__ = [
    "HAMMERHEAD_BOUNCE_CAPS",
    "HAMMERHEAD_BOUNCE_DEPS",
    "INFANTRY_SHIELD_CAPS",
    "INFANTRY_SHIELD_DEPS",
    "IRONWILL_FORGER_CAPS",
    "IRONWILL_FORGER_DEPS",
    "KAYA_ALL_CAPS",
    "KAYA_MINUS_SIX_CAPS",
    "KAYA_MINUS_SIX_DEPS",
    "KAYA_MINUS_TWO_CAPS",
    "KAYA_MINUS_TWO_DEPS",
    "KAYA_PLUS_ONE_CAPS",
    "KAYA_PLUS_ONE_DEPS",
    "LIER_FLASHBACK_CAPS",
    "LIER_FLASHBACK_DEPS",
    "P2_FACE_HANDLERS",
    "compile_hammerhead_tyrant_faces",
    "compile_infantry_shield_faces",
    "compile_ironwill_forger_faces",
    "compile_kaya_geist_hunter_faces",
    "compile_lier_disciple_faces",
]
