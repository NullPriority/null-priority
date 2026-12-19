"""P2 face-handler wiring for Stage A ``sa-58`` (6 newest Commander precon cards).

Leaves all already-exact baseline nodes untouched:
- ``Ursine Monstrosity`` ``front:n1`` (Trample)
- ``Winter, Cynical Opportunist`` ``front:n1`` (Deathtouch) and ``front:n2`` (attack mill 3)
- ``Wrenn and Seven`` ``front:n1`` (``+1``), ``front:n2`` (``0``), ``front:n3`` (``−3``)
- ``Arthur, Marigold Knight`` ``front:n1`` (Haste)

Wires only residual nodes as typed, fail-closed ``OracleNode`` entries with
``lowerable=False`` gated via ``explicit_capabilities_gate``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_sa_58 import (
    CAPABILITY_ARTHUR_ATTACK_LOOK,
    CAPABILITY_BELLO_ANIMATE_STATIC,
    CAPABILITY_URSINE_MONSTROSITY_COMBAT,
    CAPABILITY_WINTER_DELIRIUM_REANIMATE,
    CAPABILITY_WRENN_SEVEN_ULTIMATE,
    CAPABILITY_ZIMONE_LANDFALL,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

_MARKER_FIELD = "p2_sa_58_version"

# Verified trusted dependencies from quorune/rules/capability-registry.json
URSINE_COMBAT_DEPS: tuple[str, ...] = (
    "activation.library_mill.fixed_cost",
    "permanent.indestructible.ordinary",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
WINTER_DELIRIUM_DEPS: tuple[str, ...] = (
    "card.exile.public_graveyard",
    "counter.rule.finality",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
)
WRENN_ULTIMATE_DEPS: tuple[str, ...] = (
    "activation.loyalty.committed_usage",
    "object.emblem.compiled_abilities",
    "spell.return_all_graveyard.exile_self_no_max_hand_size",
    "zone.change.destination_replacement",
)
ZIMONE_LANDFALL_DEPS: tuple[str, ...] = (
    "keyword_action.manifest_dread",
    "permanent.face_up.effect",
    "trigger.event.normalized_zone_change",
    "trigger.event.turn_face_up_actor",
    "trigger.placement.apnap",
)
ARTHUR_ATTACK_DEPS: tuple[str, ...] = (
    "combat.attack.haste",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
)
BELLO_STATIC_DEPS: tuple[str, ...] = (
    "combat.attack.haste",
    "continuous.ability.fixed_query_keyword_grant",
    "continuous.power_toughness.fixed_anthem",
    "permanent.indestructible.ordinary",
    "trigger.placement.apnap",
)

URSINE_COMBAT_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_URSINE_MONSTROSITY_COMBAT, *URSINE_COMBAT_DEPS})
)
WINTER_DELIRIUM_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_WINTER_DELIRIUM_REANIMATE, *WINTER_DELIRIUM_DEPS})
)
WRENN_ULTIMATE_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_WRENN_SEVEN_ULTIMATE, *WRENN_ULTIMATE_DEPS})
)
ZIMONE_LANDFALL_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_ZIMONE_LANDFALL, *ZIMONE_LANDFALL_DEPS})
)
ARTHUR_ATTACK_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_ARTHUR_ATTACK_LOOK, *ARTHUR_ATTACK_DEPS})
)
BELLO_STATIC_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_BELLO_ANIMATE_STATIC, *BELLO_STATIC_DEPS})
)

_URSINE_COMBAT_TEXT = (
    "At the beginning of combat on your turn, mill a card and choose an opponent at random. "
    "This creature attacks that player this combat if able. Until end of turn, this creature "
    "gains indestructible and gets +1/+1 for each card type among cards in your graveyard."
)
_WINTER_DELIRIUM_TEXT = (
    "Delirium — At the beginning of your end step, you may exile any number of cards from "
    "your graveyard with four or more card types among them. If you do, put a permanent card "
    "from among them onto the battlefield with a finality counter on it."
)
_WRENN_ULTIMATE_TEXT = (
    '−8: Return all permanent cards from your graveyard to your hand. '
    'You get an emblem with "You have no maximum hand size."'
)
_ZIMONE_LANDFALL_TEXT = (
    "Landfall — Whenever a land you control enters, manifest dread if this is the first time "
    "this ability has resolved this turn. Otherwise, you may turn a permanent you control face up."
)
_ARTHUR_ATTACK_TEXT = (
    "Whenever Arthur and at least one other creature attack, look at the top six cards of "
    "your library. You may put a creature card from among them onto the battlefield tapped "
    "and attacking. Put the rest on the bottom of your library in a random order. Return that "
    "creature to its owner's hand at end of combat."
)
_BELLO_STATIC_TEXT = (
    "During your turn, each non-Equipment artifact and non-Aura enchantment you control with "
    'mana value 4 or greater is a 4/4 Elemental creature in addition to its other types and has '
    'indestructible, haste, and "Whenever this creature deals combat damage to a player, draw a card."'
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


def compile_ursine_monstrosity_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Ursine Monstrosity" or len(face.nodes) != 2:
            updated.append(face)
            continue
        n0, n1 = face.nodes
        if not n0.exact or not _node_matches(n1, _URSINE_COMBAT_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals: list[Any] = []
        w1 = _wire_node(
            face=face,
            node=n1,
            residuals=residuals,
            kind="triggered_ability",
            active_zone="battlefield",
            event="combat.beginning",
            template_id="p2-sa-58-ursine-monstrosity-combat-v1",
            operation="p2_sa_58_ursine_monstrosity_combat",
            mechanics=("p2-sa-58-random-must-attack-type-pump", "cr-507-1", "cr-508-1d", "cr-603-2"),
            required_capabilities=URSINE_COMBAT_CAPS,
            reason=(
                "Ursine Monstrosity requires beginning-of-combat mill, random opponent "
                "must-attack requirement, indestructible, and graveyard card-type pump."
            ),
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


def compile_winter_cynical_opportunist_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Winter, Cynical Opportunist" or len(face.nodes) != 3:
            updated.append(face)
            continue
        n0, n1, n2 = face.nodes
        if not (n0.exact and n1.exact) or not _node_matches(n2, _WINTER_DELIRIUM_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals: list[Any] = []
        w2 = _wire_node(
            face=face,
            node=n2,
            residuals=residuals,
            kind="triggered_ability",
            active_zone="battlefield",
            event="step.end_step",
            template_id="p2-sa-58-winter-delirium-reanimate-v1",
            operation="p2_sa_58_winter_delirium_reanimate",
            mechanics=("p2-sa-58-delirium-finality-reanimate", "cr-122-1h", "cr-513-1", "cr-603-2"),
            required_capabilities=WINTER_DELIRIUM_CAPS,
            reason=(
                "Winter, Cynical Opportunist requires delirium end-step exile of four or more "
                "card types to return a permanent card with a finality counter."
            ),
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


def compile_wrenn_and_seven_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Wrenn and Seven" or len(face.nodes) != 4:
            updated.append(face)
            continue
        n0, n1, n2, n3 = face.nodes
        if not (n0.exact and n1.exact and n2.exact) or not _node_matches(
            n3, _WRENN_ULTIMATE_TEXT, material_line_for
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        w3 = _wire_node(
            face=face,
            node=n3,
            residuals=residuals,
            kind="activated_ability",
            active_zone="battlefield",
            event=None,
            template_id="p2-sa-58-wrenn-seven-ultimate-v1",
            operation="p2_sa_58_wrenn_seven_ultimate",
            mechanics=("p2-sa-58-graveyard-permanents-no-max-hand-emblem", "cr-114-1", "cr-402-2", "cr-606-2"),
            required_capabilities=WRENN_ULTIMATE_CAPS,
            reason=(
                "Wrenn and Seven's -8 loyalty ability returns all permanent cards from graveyard "
                "to hand and creates a no-maximum-hand-size emblem."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n0, n1, n2, w3),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_zimone_mystery_unraveler_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Zimone, Mystery Unraveler" or len(face.nodes) != 1:
            updated.append(face)
            continue
        n0 = face.nodes[0]
        if not _node_matches(n0, _ZIMONE_LANDFALL_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals: list[Any] = []
        w0 = _wire_node(
            face=face,
            node=n0,
            residuals=residuals,
            kind="triggered_ability",
            active_zone="battlefield",
            event="permanent.enters_battlefield",
            template_id="p2-sa-58-zimone-landfall-v1",
            operation="p2_sa_58_zimone_landfall",
            mechanics=("p2-sa-58-landfall-manifest-dread-turn-face-up", "cr-603-2", "cr-701-58", "cr-708-6"),
            required_capabilities=ZIMONE_LANDFALL_CAPS,
            reason=(
                "Zimone, Mystery Unraveler requires landfall tracking for first-resolution "
                "manifest dread versus optional turn-face-up."
            ),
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


def compile_arthur_marigold_knight_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Arthur, Marigold Knight" or len(face.nodes) != 2:
            updated.append(face)
            continue
        n0, n1 = face.nodes
        if not n0.exact or not _node_matches(n1, _ARTHUR_ATTACK_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals: list[Any] = []
        w1 = _wire_node(
            face=face,
            node=n1,
            residuals=residuals,
            kind="triggered_ability",
            active_zone="battlefield",
            event="combat.declare_attackers",
            template_id="p2-sa-58-arthur-attack-look-v1",
            operation="p2_sa_58_arthur_attack_look",
            mechanics=("p2-sa-58-attack-with-another-look-six-eoc", "cr-508-4", "cr-511-1", "cr-603-2"),
            required_capabilities=ARTHUR_ATTACK_CAPS,
            reason=(
                "Arthur, Marigold Knight requires co-attack trigger, look-six creature entry "
                "tapped and attacking, random bottoming, and end-of-combat bounce."
            ),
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


def compile_bello_bard_of_the_brambles_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Bello, Bard of the Brambles" or len(face.nodes) != 1:
            updated.append(face)
            continue
        n0 = face.nodes[0]
        if not _node_matches(n0, _BELLO_STATIC_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals: list[Any] = []
        w0 = _wire_node(
            face=face,
            node=n0,
            residuals=residuals,
            kind="static_ability",
            active_zone="battlefield",
            event=None,
            template_id="p2-sa-58-bello-animate-static-v1",
            operation="p2_sa_58_bello_animate_static",
            mechanics=("p2-sa-58-your-turn-mv4-elemental-animation", "cr-604-2", "cr-613-1d", "cr-613-1f", "cr-613-4b"),
            required_capabilities=BELLO_STATIC_CAPS,
            reason=(
                "Bello, Bard of the Brambles requires controller-turn layer-4/6/7b animation "
                "of non-Equipment artifacts and non-Aura enchantments with mana value 4+."
            ),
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


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({"Ursine Monstrosity"}),
        compile_fn=compile_ursine_monstrosity_faces,
        source="p2_wire_sa_58",
        required_capabilities=URSINE_COMBAT_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Winter, Cynical Opportunist"}),
        compile_fn=compile_winter_cynical_opportunist_faces,
        source="p2_wire_sa_58",
        required_capabilities=WINTER_DELIRIUM_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Wrenn and Seven"}),
        compile_fn=compile_wrenn_and_seven_faces,
        source="p2_wire_sa_58",
        required_capabilities=WRENN_ULTIMATE_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Zimone, Mystery Unraveler"}),
        compile_fn=compile_zimone_mystery_unraveler_faces,
        source="p2_wire_sa_58",
        required_capabilities=ZIMONE_LANDFALL_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Arthur, Marigold Knight"}),
        compile_fn=compile_arthur_marigold_knight_faces,
        source="p2_wire_sa_58",
        required_capabilities=ARTHUR_ATTACK_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Bello, Bard of the Brambles"}),
        compile_fn=compile_bello_bard_of_the_brambles_faces,
        source="p2_wire_sa_58",
        required_capabilities=BELLO_STATIC_CAPS,
    ),
)

__all__ = [
    "ARTHUR_ATTACK_CAPS",
    "ARTHUR_ATTACK_DEPS",
    "BELLO_STATIC_CAPS",
    "BELLO_STATIC_DEPS",
    "P2_FACE_HANDLERS",
    "URSINE_COMBAT_CAPS",
    "URSINE_COMBAT_DEPS",
    "WINTER_DELIRIUM_CAPS",
    "WINTER_DELIRIUM_DEPS",
    "WRENN_ULTIMATE_CAPS",
    "WRENN_ULTIMATE_DEPS",
    "ZIMONE_LANDFALL_CAPS",
    "ZIMONE_LANDFALL_DEPS",
    "compile_arthur_marigold_knight_faces",
    "compile_bello_bard_of_the_brambles_faces",
    "compile_ursine_monstrosity_faces",
    "compile_winter_cynical_opportunist_faces",
    "compile_wrenn_and_seven_faces",
    "compile_zimone_mystery_unraveler_faces",
]
