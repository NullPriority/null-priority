"""P2 face-handler wiring for Stage A ``sa-59`` (6 Commander precon cards).

Leaves all already-exact baseline nodes untouched:
- ``Domri, Anarch of Bolas`` ``front:n1`` (anthem) and ``front:n3`` (fight)
- ``Echoing Assault`` ``front:n1`` (menace grant)
- ``Evercoat Ursine`` ``front:n1`` (trample)
- ``Fisher's Talent`` ``front:class-reminder``, ``front:class-level:2``,
  ``front:class-level:2:scope``, ``front:class-level:3``,
  ``front:class-level:3:scope``

Wires only residual nodes as typed, fail-closed ``OracleNode`` entries with
``lowerable=False`` gated via ``explicit_capabilities_gate``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_sa_59 import (
    CAPABILITY_CACHE_GRAB,
    CAPABILITY_COMMUNAL_BREWING_CAST,
    CAPABILITY_COMMUNAL_BREWING_ETB,
    CAPABILITY_DOMRI_PLUS_ONE,
    CAPABILITY_ECHOING_ASSAULT_TRIGGER,
    CAPABILITY_EVERCOAT_DAMAGE,
    CAPABILITY_EVERCOAT_HIDEAWAY,
    CAPABILITY_FISHERS_TALENT_FISH_TO_SHARK,
    CAPABILITY_FISHERS_TALENT_SHARK_TO_OCTOPUS,
    CAPABILITY_FISHERS_TALENT_UPKEEP,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

_MARKER_FIELD = "p2_sa_59_version"

# Verified trusted dependencies from quorune/rules/capability-registry.json
CACHE_GRAB_DEPS: tuple[str, ...] = (
    "token.creation.fixed_definition",
    "zone.mill.food_paid_public_permanent_recovery",
)
COMMUNAL_BREWING_ETB_DEPS: tuple[str, ...] = (
    "counter.producer.fixed_effect",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "zone.draw.library_to_hand",
)
COMMUNAL_BREWING_CAST_DEPS: tuple[str, ...] = (
    "counter.producer.fixed_effect",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
DOMRI_PLUS_ONE_DEPS: tuple[str, ...] = (
    "activation.loyalty.positive_counter_cost",
    "mana.activated.fixed_output",
)
ECHOING_ASSAULT_TRIGGER_DEPS: tuple[str, ...] = (
    "token.creation.fixed_copy",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
EVERCOAT_HIDEAWAY_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_zone_change",
    "trigger.keyword.hideaway_numbered",
    "trigger.placement.apnap",
)
EVERCOAT_DAMAGE_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
    "zone.exile.linked_hideaway_play",
)
FISHERS_TALENT_UPKEEP_DEPS: tuple[str, ...] = (
    "permanent.class.fixed_lifecycle",
    "token.creation.fixed_definition",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
    "zone.draw.library_to_hand",
)
FISHERS_TALENT_FISH_TO_SHARK_DEPS: tuple[str, ...] = (
    "permanent.class.fixed_lifecycle",
    "token.creation.fixed_definition",
    "zone.change.destination_replacement",
)
FISHERS_TALENT_SHARK_TO_OCTOPUS_DEPS: tuple[str, ...] = (
    "permanent.class.fixed_lifecycle",
    "token.creation.fixed_definition",
    "zone.change.destination_replacement",
)

CACHE_GRAB_CAPS: tuple[str, ...] = tuple(sorted({CAPABILITY_CACHE_GRAB, *CACHE_GRAB_DEPS}))
COMMUNAL_BREWING_ETB_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_COMMUNAL_BREWING_ETB, *COMMUNAL_BREWING_ETB_DEPS})
)
COMMUNAL_BREWING_CAST_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_COMMUNAL_BREWING_CAST, *COMMUNAL_BREWING_CAST_DEPS})
)
COMMUNAL_BREWING_ALL_CAPS: tuple[str, ...] = tuple(
    sorted({*COMMUNAL_BREWING_ETB_CAPS, *COMMUNAL_BREWING_CAST_CAPS})
)
DOMRI_PLUS_ONE_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_DOMRI_PLUS_ONE, *DOMRI_PLUS_ONE_DEPS})
)
ECHOING_ASSAULT_TRIGGER_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_ECHOING_ASSAULT_TRIGGER, *ECHOING_ASSAULT_TRIGGER_DEPS})
)
EVERCOAT_HIDEAWAY_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_EVERCOAT_HIDEAWAY, *EVERCOAT_HIDEAWAY_DEPS})
)
EVERCOAT_DAMAGE_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_EVERCOAT_DAMAGE, *EVERCOAT_DAMAGE_DEPS})
)
EVERCOAT_ALL_CAPS: tuple[str, ...] = tuple(
    sorted({*EVERCOAT_HIDEAWAY_CAPS, *EVERCOAT_DAMAGE_CAPS})
)
FISHERS_TALENT_UPKEEP_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_FISHERS_TALENT_UPKEEP, *FISHERS_TALENT_UPKEEP_DEPS})
)
FISHERS_TALENT_FISH_TO_SHARK_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_FISHERS_TALENT_FISH_TO_SHARK, *FISHERS_TALENT_FISH_TO_SHARK_DEPS})
)
FISHERS_TALENT_SHARK_TO_OCTOPUS_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_FISHERS_TALENT_SHARK_TO_OCTOPUS, *FISHERS_TALENT_SHARK_TO_OCTOPUS_DEPS})
)
FISHERS_TALENT_ALL_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            *FISHERS_TALENT_UPKEEP_CAPS,
            *FISHERS_TALENT_FISH_TO_SHARK_CAPS,
            *FISHERS_TALENT_SHARK_TO_OCTOPUS_CAPS,
        }
    )
)

_CACHE_GRAB_TEXT = (
    "Mill four cards. You may put a permanent card from among the cards milled this way into "
    "your hand. If you control a Squirrel or returned a Squirrel card to your hand this way, "
    "create a Food token."
)
_COMMUNAL_BREWING_ETB_TEXT = (
    "When this enchantment enters, any number of target opponents each draw a card. Put an "
    "ingredient counter on this enchantment, then put an ingredient counter on it for each card "
    "drawn this way."
)
_COMMUNAL_BREWING_CAST_TEXT = (
    "Whenever you cast a creature spell, that creature enters with X additional +1/+1 counters "
    "on it, where X is the number of ingredient counters on this enchantment."
)
_DOMRI_PLUS_ONE_TEXT = "+1: Add {R} or {G}. Creature spells you cast this turn can't be countered."
_ECHOING_ASSAULT_TRIGGER_TEXT = (
    "Whenever you attack a player, choose target nontoken creature that's attacking that player. "
    "Create a token that's a copy of that creature, except it's 1/1. The token enters tapped and "
    "attacking that player. Sacrifice it at the beginning of the next end step."
)
_EVERCOAT_HIDEAWAY_TEXT = "Hideaway 3, hideaway 3"
_EVERCOAT_DAMAGE_TEXT = (
    "Whenever this creature deals combat damage to a player, if there are cards exiled with it, "
    "you may play one of them without paying its mana cost."
)
_FISHERS_TALENT_UPKEEP_TEXT = (
    "At the beginning of your upkeep, look at the top card of your library. You may reveal it if "
    "it's a land card. Create a 1/1 blue Fish creature token if you revealed it this way. Then "
    "draw a card."
)
_FISHERS_TALENT_FISH_TO_SHARK_TEXT = (
    "If you would create a Fish token, create a 3/3 blue Shark creature token instead."
)
_FISHERS_TALENT_SHARK_TO_OCTOPUS_TEXT = (
    "If you would create a Shark token, create an 8/8 blue Octopus creature token instead."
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


def compile_cache_grab_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Cache Grab" or len(face.nodes) != 1:
            updated.append(face)
            continue
        n0 = face.nodes[0]
        if not _node_matches(n0, _CACHE_GRAB_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals: list[Any] = []
        w0 = _wire_node(
            face=face,
            node=n0,
            residuals=residuals,
            kind="spell_ability",
            active_zone="stack",
            event="resolve",
            template_id="p2-sa-59-cache-grab-v1",
            operation="p2_sa_59_cache_grab",
            mechanics=("p2-sa-59-mill-four-food", "cr-111-1", "cr-608-2c", "cr-701-13"),
            required_capabilities=CACHE_GRAB_CAPS,
            reason="Cache Grab mills four, optionally returns a permanent, and creates Food if Squirrel.",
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


def compile_communal_brewing_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Communal Brewing" or len(face.nodes) != 2:
            updated.append(face)
            continue
        n0, n1 = face.nodes
        if not (
            _node_matches(n0, _COMMUNAL_BREWING_ETB_TEXT, material_line_for)
            and _node_matches(n1, _COMMUNAL_BREWING_CAST_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        w0 = _wire_node(
            face=face,
            node=n0,
            residuals=residuals,
            kind="triggered_ability",
            active_zone="battlefield",
            event="permanent.enter.self",
            template_id="p2-sa-59-communal-brewing-etb-v1",
            operation="p2_sa_59_communal_brewing_etb",
            mechanics=("p2-sa-59-ingredient-counters-etb", "cr-115-6", "cr-122-1", "cr-603-2"),
            required_capabilities=COMMUNAL_BREWING_ETB_CAPS,
            reason="Communal Brewing ETB draws for any number of target opponents and adds ingredient counters.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        w1 = _wire_node(
            face=face,
            node=n1,
            residuals=residuals,
            kind="triggered_ability",
            active_zone="battlefield",
            event="spell.cast",
            template_id="p2-sa-59-communal-brewing-cast-v1",
            operation="p2_sa_59_communal_brewing_cast",
            mechanics=("p2-sa-59-ingredient-counters-cast", "cr-122-1", "cr-603-2", "cr-608-2h"),
            required_capabilities=COMMUNAL_BREWING_CAST_CAPS,
            reason="Communal Brewing gives cast creature spells X additional +1/+1 counters using LKI.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(w0, w1),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_domri_anarch_of_bolas_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Domri, Anarch of Bolas" or len(face.nodes) != 3:
            updated.append(face)
            continue
        n0, n1, n2 = face.nodes
        if not _node_matches(n1, _DOMRI_PLUS_ONE_TEXT, material_line_for):
            updated.append(face)
            continue
        # Preserve already-exact front:n1 (anthem) and front:n3 (fight) untouched!
        preserved_ids = set(n0.residual_ids) | set(n2.residual_ids)
        residuals = [r for r in face.residuals if r.residual_id in preserved_ids]
        w1 = _wire_node(
            face=face,
            node=n1,
            residuals=residuals,
            kind="activated_ability",
            active_zone="battlefield",
            event="activate",
            template_id="p2-sa-59-domri-plus-one-v1",
            operation="p2_sa_59_domri_plus_one",
            mechanics=("p2-sa-59-domri-plus-one", "cr-602-2", "cr-605-1a", "cr-606-3"),
            required_capabilities=DOMRI_PLUS_ONE_CAPS,
            reason="Domri +1 loyalty ability adds {R} or {G} and makes creature spells uncounterable this turn.",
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


def compile_echoing_assault_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Echoing Assault" or len(face.nodes) != 2:
            updated.append(face)
            continue
        n0, n1 = face.nodes
        if not _node_matches(n1, _ECHOING_ASSAULT_TRIGGER_TEXT, material_line_for):
            updated.append(face)
            continue
        # Preserve already-exact front:n1 (menace grant) untouched!
        preserved_ids = set(n0.residual_ids)
        residuals = [r for r in face.residuals if r.residual_id in preserved_ids]
        w1 = _wire_node(
            face=face,
            node=n1,
            residuals=residuals,
            kind="triggered_ability",
            active_zone="battlefield",
            event="combat.player_attacked",
            template_id="p2-sa-59-echoing-assault-trigger-v1",
            operation="p2_sa_59_echoing_assault_trigger",
            mechanics=("p2-sa-59-echoing-assault-copy", "cr-508-4", "cr-603-7", "cr-707-2", "cr-707-9b"),
            required_capabilities=ECHOING_ASSAULT_TRIGGER_CAPS,
            reason="Echoing Assault creates a 1/1 tapped-and-attacking token copy sacrificed at next end step.",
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


def compile_evercoat_ursine_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Evercoat Ursine" or len(face.nodes) != 3:
            updated.append(face)
            continue
        n0, n1, n2 = face.nodes
        if not (
            _node_matches(n1, _EVERCOAT_HIDEAWAY_TEXT, material_line_for)
            and _node_matches(n2, _EVERCOAT_DAMAGE_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        # Preserve already-exact front:n1 (Trample) untouched!
        preserved_ids = set(n0.residual_ids)
        residuals = [r for r in face.residuals if r.residual_id in preserved_ids]
        w1 = _wire_node(
            face=face,
            node=n1,
            residuals=residuals,
            kind="static_ability",
            active_zone="battlefield",
            event="permanent.enter.self",
            template_id="p2-sa-59-evercoat-hideaway-v1",
            operation="p2_sa_59_evercoat_hideaway",
            mechanics=("p2-sa-59-double-hideaway", "cr-702-75a", "cr-702-75b"),
            required_capabilities=EVERCOAT_HIDEAWAY_CAPS,
            reason="Evercoat Ursine has two independent Hideaway 3 ETB triggers.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        w2 = _wire_node(
            face=face,
            node=n2,
            residuals=residuals,
            kind="triggered_ability",
            active_zone="battlefield",
            event="combat.damage.player",
            template_id="p2-sa-59-evercoat-damage-v1",
            operation="p2_sa_59_evercoat_damage",
            mechanics=("p2-sa-59-hideaway-play-free", "cr-107-3b", "cr-118-9c", "cr-305-2", "cr-603-4"),
            required_capabilities=EVERCOAT_DAMAGE_CAPS,
            reason="Evercoat Ursine lets you play an exiled hideaway card for free on combat damage.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n0, w1, w2),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_fishers_talent_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Fisher's Talent" or len(face.nodes) != 8:
            updated.append(face)
            continue
        nodes = list(face.nodes)
        if not (
            _node_matches(nodes[1], _FISHERS_TALENT_UPKEEP_TEXT, material_line_for)
            and _node_matches(nodes[4], _FISHERS_TALENT_FISH_TO_SHARK_TEXT, material_line_for)
            and _node_matches(nodes[7], _FISHERS_TALENT_SHARK_TO_OCTOPUS_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        # Preserve all 5 already-exact class lifecycle nodes untouched!
        exact_indices = (0, 2, 3, 5, 6)
        preserved_ids = {rid for idx in exact_indices for rid in nodes[idx].residual_ids}
        residuals = [r for r in face.residuals if r.residual_id in preserved_ids]
        w1 = _wire_node(
            face=face,
            node=nodes[1],
            residuals=residuals,
            kind="triggered_ability",
            active_zone="battlefield",
            event="step.begin",
            template_id="p2-sa-59-fishers-talent-upkeep-v1",
            operation="p2_sa_59_fishers_talent_upkeep",
            mechanics=("p2-sa-59-fishers-talent-upkeep", "cr-111-1", "cr-603-2", "cr-716-2a"),
            required_capabilities=FISHERS_TALENT_UPKEEP_CAPS,
            reason="Fisher's Talent level 1 upkeep trigger reveals top land for Fish token then draws.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        w4 = _wire_node(
            face=face,
            node=nodes[4],
            residuals=residuals,
            kind="replacement_effect",
            active_zone="battlefield",
            event="replace",
            template_id="p2-sa-59-fishers-talent-fish-to-shark-v1",
            operation="p2_sa_59_fishers_talent_fish_to_shark",
            mechanics=("p2-sa-59-fish-to-shark", "cr-614-1a", "cr-614-6", "cr-616-1", "cr-716-2a"),
            required_capabilities=FISHERS_TALENT_FISH_TO_SHARK_CAPS,
            reason="Fisher's Talent level 2 replaces any Fish token creation with a 3/3 blue Shark.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        w7 = _wire_node(
            face=face,
            node=nodes[7],
            residuals=residuals,
            kind="replacement_effect",
            active_zone="battlefield",
            event="replace",
            template_id="p2-sa-59-fishers-talent-shark-to-octopus-v1",
            operation="p2_sa_59_fishers_talent_shark_to_octopus",
            mechanics=("p2-sa-59-shark-to-octopus", "cr-614-1a", "cr-614-6", "cr-616-1", "cr-716-2a"),
            required_capabilities=FISHERS_TALENT_SHARK_TO_OCTOPUS_CAPS,
            reason="Fisher's Talent level 3 replaces any Shark token creation with an 8/8 blue Octopus.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], w1, nodes[2], nodes[3], w4, nodes[5], nodes[6], w7),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        frozenset({"Cache Grab"}),
        compile_cache_grab_faces,
        required_capabilities=CACHE_GRAB_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Communal Brewing"}),
        compile_communal_brewing_faces,
        required_capabilities=COMMUNAL_BREWING_ALL_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Domri, Anarch of Bolas"}),
        compile_domri_anarch_of_bolas_faces,
        required_capabilities=DOMRI_PLUS_ONE_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Echoing Assault"}),
        compile_echoing_assault_faces,
        required_capabilities=ECHOING_ASSAULT_TRIGGER_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Evercoat Ursine"}),
        compile_evercoat_ursine_faces,
        required_capabilities=EVERCOAT_ALL_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Fisher's Talent"}),
        compile_fishers_talent_faces,
        required_capabilities=FISHERS_TALENT_ALL_CAPS,
    ),
)

__all__ = [
    "CACHE_GRAB_CAPS",
    "CACHE_GRAB_DEPS",
    "COMMUNAL_BREWING_ALL_CAPS",
    "COMMUNAL_BREWING_CAST_CAPS",
    "COMMUNAL_BREWING_CAST_DEPS",
    "COMMUNAL_BREWING_ETB_CAPS",
    "COMMUNAL_BREWING_ETB_DEPS",
    "DOMRI_PLUS_ONE_CAPS",
    "DOMRI_PLUS_ONE_DEPS",
    "ECHOING_ASSAULT_TRIGGER_CAPS",
    "ECHOING_ASSAULT_TRIGGER_DEPS",
    "EVERCOAT_ALL_CAPS",
    "EVERCOAT_DAMAGE_CAPS",
    "EVERCOAT_DAMAGE_DEPS",
    "EVERCOAT_HIDEAWAY_CAPS",
    "EVERCOAT_HIDEAWAY_DEPS",
    "FISHERS_TALENT_ALL_CAPS",
    "FISHERS_TALENT_FISH_TO_SHARK_CAPS",
    "FISHERS_TALENT_FISH_TO_SHARK_DEPS",
    "FISHERS_TALENT_SHARK_TO_OCTOPUS_CAPS",
    "FISHERS_TALENT_SHARK_TO_OCTOPUS_DEPS",
    "FISHERS_TALENT_UPKEEP_CAPS",
    "FISHERS_TALENT_UPKEEP_DEPS",
    "P2_FACE_HANDLERS",
    "compile_cache_grab_faces",
    "compile_communal_brewing_faces",
    "compile_domri_anarch_of_bolas_faces",
    "compile_echoing_assault_faces",
    "compile_evercoat_ursine_faces",
    "compile_fishers_talent_faces",
]
