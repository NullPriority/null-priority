"""P2 face-handler wiring for Stage A ``sa-21`` (6 newest Commander precon cards).

Covers the 5 residual cards in ``quorune/rules/p2_sa_21.py``:
- Fight for the Throne (front:n1)
- First Family (front:n1)
- Flame On! (front:n1; front:n2 Rebound already exact and preserved)
- Galactus, Devourer of Worlds (front:n3; front:n1 keywords and front:n2 ETB exile already exact and preserved)
- Genesis Ultimatum (front:n1)

``Falcon and Redwing`` is already ``exact`` in the baseline compiler and is NOT registered
here so it remains completely untouched.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

FIGHT_FOR_THE_THRONE_CAPABILITY = "spell.fight.counter_target_delayed_dies_monarch"
FIRST_FAMILY_CAPABILITY = "spell.draw_gain_life.colors_among_permanents_and_cast_spells"
FLAME_ON_CAPABILITY = "spell.counters_and_flying.noncreature_nonland_graveyard_count"
GALACTUS_CAPABILITY = "static.combat.attack_most_life_opponent_unless_named_creature"
GENESIS_ULTIMATUM_CAPABILITY = (
    "spell.library_top_five.permanent_cards_battlefield_rest_hand_exile_self"
)

FIGHT_FOR_THE_THRONE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            FIGHT_FOR_THE_THRONE_CAPABILITY,
            "counter.producer.fixed_effect",
            "monarch.become_controller",
            "trigger.placement.apnap",
        }
    )
)

FIRST_FAMILY_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            FIRST_FAMILY_CAPABILITY,
            "life.gain.fixed_public_scope",
            "zone.draw.library_to_hand",
        }
    )
)

FLAME_ON_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            FLAME_ON_CAPABILITY,
            "counter.producer.fixed_effect",
        }
    )
)

GALACTUS_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            GALACTUS_CAPABILITY,
            "combat.attack.defender",
        }
    )
)

GENESIS_ULTIMATUM_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            GENESIS_ULTIMATUM_CAPABILITY,
            "attachment.aura.simple_object",
            "trigger.placement.apnap",
            "zone.move.fixed_private_hand_choice",
        }
    )
)

_MARKER_FIELD = "p2_sa_21_version"

_FIGHT_FOR_THE_THRONE_TEXT = (
    "Put a +1/+1 counter on target creature you control. Then it fights target creature an "
    "opponent controls. When the creature an opponent controls dies this turn, if you control "
    "your commander, you become the monarch."
)
_FIRST_FAMILY_TEXT = (
    "You draw X cards and gain X life, where X is the number of colors among permanents you "
    "control and spells you've cast this turn."
)
_FLAME_ON_TEXT = (
    "Put X +1/+1 counters on target creature, where X is the number of noncreature, nonland "
    "cards in your graveyard. It gains flying until end of turn."
)
_GALACTUS_TEXT = (
    "Insatiable Hunger — Galactus attacks an opponent with the most life among your opponents "
    "each combat if able unless you control a creature named Silver Surfer, Galactus's Herald."
)
_GENESIS_ULTIMATUM_TEXT = (
    "Look at the top five cards of your library. Put any number of permanent cards from among "
    "them onto the battlefield and the rest into your hand. Exile Genesis Ultimatum."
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
    effect_payload: dict[str, Any] = {"op": operation, _MARKER_FIELD: 1}
    return OracleNode(
        node_id=node.node_id,
        kind=kind,
        text=text,
        span=span,
        active_zone=active_zone,
        event=event,
        # Dedicated sa-21 runtime hook; op is not a generic SemanticProgram op.
        lowerable=False,
        exact=not blocked,
        template_id=template_id,
        cost=node.cost,
        effects=(effect_payload,),
        target_schema=node.target_schema,
        event_condition=node.event_condition,
        mechanics=mechanics,
        residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def compile_fight_for_the_throne_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Fight for the Throne's spell effect."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Fight for the Throne"
            or len(face.nodes) != 1
            or not _node_matches(face.nodes[0], _FIGHT_FOR_THE_THRONE_TEXT, material_line_for)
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
            template_id="p2-sa-21-fight-for-the-throne-v1",
            operation="p2_sa_21_fight_for_the_throne_resolve",
            mechanics=(
                "p2-sa-21-fight-delayed-monarch",
                "cr-603-4-intervening-if",
                "cr-701-12-fight",
                "cr-724-the-monarch",
            ),
            required_capabilities=FIGHT_FOR_THE_THRONE_CAPS,
            reason=(
                "Fight for the Throne requires putting a +1/+1 counter on target creature you "
                "control, having it fight target creature an opponent controls, and creating a "
                "delayed dies-this-turn trigger with an intervening-if commander check to become "
                "the monarch."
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


def compile_first_family_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire First Family's spell effect."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "First Family"
            or len(face.nodes) != 1
            or not _node_matches(face.nodes[0], _FIRST_FAMILY_TEXT, material_line_for)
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
            template_id="p2-sa-21-first-family-v1",
            operation="p2_sa_21_first_family_resolve",
            mechanics=(
                "p2-sa-21-first-family-color-count",
                "cr-105-colors",
                "cr-119-life",
                "cr-121-drawing-a-card",
            ),
            required_capabilities=FIRST_FAMILY_CAPS,
            reason=(
                "First Family requires counting the distinct colors among permanents you control "
                "and spells you've cast this turn, then drawing X cards and gaining X life."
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


def compile_flame_on_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Flame On!'s front:n1 while preserving exact front:n2 (Rebound)."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Flame On!"
            or len(face.nodes) != 2
            or not face.nodes[1].exact
            or not _node_matches(face.nodes[0], _FLAME_ON_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_n1 = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="spell_ability",
            event="resolve",
            active_zone="stack",
            template_id="p2-sa-21-flame-on-v1",
            operation="p2_sa_21_flame_on_resolve",
            mechanics=(
                "p2-sa-21-flame-on-counters-flying",
                "cr-122-1a-plus-counters",
                "cr-611-2b-until-end-of-turn",
                "cr-702-9a-flying",
            ),
            required_capabilities=FLAME_ON_CAPS,
            reason=(
                "Flame On! requires counting noncreature, nonland cards in your graveyard, "
                "putting X +1/+1 counters on target creature, and granting it flying until end "
                "of turn."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(wired_n1, face.nodes[1]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_galactus_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Galactus, Devourer of Worlds' front:n3 while preserving exact front:n1 and front:n2."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Galactus, Devourer of Worlds"
            or len(face.nodes) != 3
            or not face.nodes[0].exact
            or not face.nodes[1].exact
            or not _node_matches(face.nodes[2], _GALACTUS_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_n3 = _wired_node(
            face=face,
            node=face.nodes[2],
            residuals=residuals,
            kind="static_ability",
            event="continuous",
            active_zone="battlefield",
            template_id="p2-sa-21-galactus-insatiable-hunger-v1",
            operation="p2_sa_21_galactus_insatiable_hunger_static",
            mechanics=(
                "p2-sa-21-galactus-attack-most-life",
                "cr-508-1d-attack-requirements",
                "cr-508-1e-max-requirements",
            ),
            required_capabilities=GALACTUS_CAPS,
            reason=(
                "Galactus, Devourer of Worlds requires attacking an opponent with the most life "
                "among your opponents each combat if able unless you control a creature named "
                "Silver Surfer, Galactus's Herald."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(face.nodes[0], face.nodes[1], wired_n3),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_genesis_ultimatum_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Genesis Ultimatum's spell effect."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Genesis Ultimatum"
            or len(face.nodes) != 1
            or not _node_matches(face.nodes[0], _GENESIS_ULTIMATUM_TEXT, material_line_for)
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
            template_id="p2-sa-21-genesis-ultimatum-v1",
            operation="p2_sa_21_genesis_ultimatum_resolve",
            mechanics=(
                "p2-sa-21-genesis-ultimatum-top-five",
                "cr-303-4f-aura-noncast-entry",
                "cr-406-2-exile",
                "cr-603-6a-deferred-etb-triggers",
            ),
            required_capabilities=GENESIS_ULTIMATUM_CAPS,
            reason=(
                "Genesis Ultimatum requires looking at the top five cards of your library, "
                "putting any number of permanent cards onto the battlefield (honoring CR 303.4f "
                "for Auras), putting the rest into your hand privately, and exiling itself "
                "before any ETB triggers are placed on the stack."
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
        frozenset({"Fight for the Throne"}),
        compile_fight_for_the_throne_faces,
        required_capabilities=FIGHT_FOR_THE_THRONE_CAPS,
    ),
    P2FaceHandler(
        frozenset({"First Family"}),
        compile_first_family_faces,
        required_capabilities=FIRST_FAMILY_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Flame On!"}),
        compile_flame_on_faces,
        required_capabilities=FLAME_ON_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Galactus, Devourer of Worlds"}),
        compile_galactus_faces,
        required_capabilities=GALACTUS_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Genesis Ultimatum"}),
        compile_genesis_ultimatum_faces,
        required_capabilities=GENESIS_ULTIMATUM_CAPS,
    ),
)

__all__ = [
    "FIGHT_FOR_THE_THRONE_CAPABILITY",
    "FIGHT_FOR_THE_THRONE_CAPS",
    "FIRST_FAMILY_CAPABILITY",
    "FIRST_FAMILY_CAPS",
    "FLAME_ON_CAPABILITY",
    "FLAME_ON_CAPS",
    "GALACTUS_CAPABILITY",
    "GALACTUS_CAPS",
    "GENESIS_ULTIMATUM_CAPABILITY",
    "GENESIS_ULTIMATUM_CAPS",
    "P2_FACE_HANDLERS",
    "compile_fight_for_the_throne_faces",
    "compile_first_family_faces",
    "compile_flame_on_faces",
    "compile_galactus_faces",
    "compile_genesis_ultimatum_faces",
]
