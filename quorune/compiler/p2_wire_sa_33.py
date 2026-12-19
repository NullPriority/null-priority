"""P2 face-handler wiring for Stage A ``sa-33`` (6 newest Commander precon cards).

Preserves every already-exact node and card untouched:
- Entrancing Melody (already 100% exact in oracle_ir; NO handler registered)
- Eriette of the Charmed Apple (front:n1 residual wired; front:n2 end-step drain preserved)
- Expansion Algorithm (front:n1 residual wired)
- Fateful Tempest (front:n1 residual wired)
- Forum Filibuster (front:n1 residual wired)
- Furygale Flocking (front:n2 residual wired; front:n1 cost reduction preserved)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

ERIETTE_CAPABILITY = "static.aura_enchanted_cant_attack_controller_or_planeswalkers"
EXPANSION_ALGORITHM_CAPABILITY = "spell.proliferate_x_times"
FATEFUL_TEMPEST_CAPABILITY = "spell.councils_dilemma_past_mill_burn_present_impulse"
FORUM_FILIBUSTER_CAPABILITY = (
    "trigger.upkeep.create_inkling_reflexive_return_aura_or_equipment"
)
FURYGALE_FLOCKING_CAPABILITY = (
    "spell.per_opponent_create_two_elementals_flying_attack_if_able_haste"
)

ERIETTE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            ERIETTE_CAPABILITY,
            "attachment.aura.public_state_restriction",
            "attachment.aura.simple_object",
            "combat.declaration.bound_static_rules",
        }
    )
)

EXPANSION_ALGORITHM_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            EXPANSION_ALGORITHM_CAPABILITY,
            "counter.producer.proliferate",
            "quantity_expression.declared_effect_amount",
        }
    )
)

FATEFUL_TEMPEST_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            FATEFUL_TEMPEST_CAPABILITY,
            "choice.public.planar_vote",
            "zone.impulse_access.declared_count",
            "zone.impulse_access.next_end_step",
        }
    )
)

FORUM_FILIBUSTER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            FORUM_FILIBUSTER_CAPABILITY,
            "attachment.action.controlled_aura_or_equipment",
            "attachment.action.optional_entry_aura_reattachment",
            "trigger.effect.fixed_event",
            "trigger.placement.apnap",
        }
    )
)

FURYGALE_FLOCKING_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            FURYGALE_FLOCKING_CAPABILITY,
            "combat.block.flying",
            "combat.declaration.opponent_forced_attack_token_end_step",
            "combat.requirement.resolved_attack_this_turn",
        }
    )
)

_MARKER_FIELD = "p2_sa_33_version"

_ERIETTE_STATIC_TEXT = (
    "Each creature that's enchanted by an Aura you control can't attack you "
    "or planeswalkers you control."
)
_EXPANSION_ALGORITHM_TEXT = (
    "Proliferate X times. (To proliferate, choose any number of permanents and/or "
    "players, then give each another counter of each kind already there.)"
)
_FATEFUL_TEMPEST_TEXT = (
    "Council's dilemma — Starting with you, each player votes for past or present. "
    "You mill a card for each past vote, then Fateful Tempest deals damage to each "
    "opponent equal to the total mana value of cards milled this way. Exile the top "
    "card of your library for each present vote. Until the end of your next turn, "
    "you may play the exiled cards."
)
_FORUM_FILIBUSTER_TEXT = (
    "At the beginning of your upkeep, create a 2/1 white and black Inkling creature "
    "token with flying. When you do, return up to one target Aura or Equipment card "
    "from your graveyard to the battlefield attached to that token."
)
_FURYGALE_FLOCKING_TEXT = (
    "For each opponent, create two 3/3 blue and red Elemental creature tokens with "
    "flying that attack that opponent this turn if able. They gain haste until end of turn."
)


def _norm(text: str, material_line_for: Any) -> str:
    return " ".join(material_line_for(text).split()).casefold()


def _build_gated_node(
    face: OracleFaceIR,
    node: OracleNode,
    *,
    kind: str,
    template_id: str,
    op: str,
    reason: str,
    mechanics: tuple[str, ...],
    required_caps: tuple[str, ...],
    capability_registry: Any,
    capability_profile: str,
    residuals: list[Any],
    active_zone: str = "battlefield",
    event: str | None = None,
) -> OracleNode:
    gate = explicit_capabilities_gate(
        required_caps,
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
        # Dedicated P2 wire handler; not a generic SemanticProgram op.
        lowerable=False,
        exact=not blocked,
        template_id=template_id,
        effects=({"op": op, _MARKER_FIELD: 1},),
        mechanics=mechanics,
        residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def _compile_eriette(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Eriette of the Charmed Apple" or len(face.nodes) != 2:
            updated.append(face)
            continue
        static_node, trigger_node = face.nodes
        if (
            _norm(static_node.text, material_line_for) != _norm(_ERIETTE_STATIC_TEXT, material_line_for)
            or trigger_node.residual_ids
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        new_static = _build_gated_node(
            face,
            static_node,
            kind="static_ability",
            template_id="p2-sa-33-eriette-aura-attack-restriction-v1",
            op="eriette_aura_attack_restriction",
            reason=(
                "Eriette of the Charmed Apple requires static attack-restriction lowering "
                "for creatures enchanted by Auras you control."
            ),
            mechanics=(
                "eriette-aura-attack-restriction",
                "cr-303-4-auras",
                "cr-508-1c-attack-restrictions",
            ),
            required_caps=ERIETTE_CAPS,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            residuals=residuals,
            active_zone="battlefield",
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(new_static, trigger_node),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def _compile_expansion_algorithm(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Expansion Algorithm" or len(face.nodes) != 1:
            updated.append(face)
            continue
        node = face.nodes[0]
        if _norm(node.text, material_line_for) != _norm(_EXPANSION_ALGORITHM_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals: list[Any] = []
        new_node = _build_gated_node(
            face,
            node,
            kind="spell_ability",
            template_id="p2-sa-33-expansion-algorithm-proliferate-x-v1",
            op="expansion_algorithm_proliferate_x",
            reason="Expansion Algorithm requires repeated X-times proliferate lowering.",
            mechanics=(
                "expansion-algorithm-proliferate-x",
                "cr-107-3a-x-value",
                "cr-701-34-proliferate",
            ),
            required_caps=EXPANSION_ALGORITHM_CAPS,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            residuals=residuals,
            active_zone="stack",
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(new_node,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def _compile_fateful_tempest(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Fateful Tempest" or len(face.nodes) != 1:
            updated.append(face)
            continue
        node = face.nodes[0]
        if _norm(node.text, material_line_for) != _norm(_FATEFUL_TEMPEST_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals: list[Any] = []
        new_node = _build_gated_node(
            face,
            node,
            kind="spell_ability",
            template_id="p2-sa-33-fateful-tempest-councils-dilemma-v1",
            op="fateful_tempest_councils_dilemma",
            reason=(
                "Fateful Tempest requires Council's dilemma voting with past mill/burn "
                "and present impulse-exile until end of next turn."
            ),
            mechanics=(
                "fateful-tempest-councils-dilemma",
                "cr-701-38-vote",
                "cr-701-17-mill",
            ),
            required_caps=FATEFUL_TEMPEST_CAPS,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            residuals=residuals,
            active_zone="stack",
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(new_node,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def _compile_forum_filibuster(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Forum Filibuster" or len(face.nodes) != 1:
            updated.append(face)
            continue
        node = face.nodes[0]
        if _norm(node.text, material_line_for) != _norm(_FORUM_FILIBUSTER_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals: list[Any] = []
        new_node = _build_gated_node(
            face,
            node,
            kind="triggered_ability",
            template_id="p2-sa-33-forum-filibuster-upkeep-inkling-v1",
            op="forum_filibuster_upkeep_inkling_reflexive",
            reason=(
                "Forum Filibuster requires upkeep Inkling token creation paired with a "
                "reflexive graveyard Aura/Equipment return-and-attach trigger."
            ),
            mechanics=(
                "forum-filibuster-upkeep-inkling-reflexive",
                "cr-603-12-reflexive-triggers",
                "cr-303-4f-aura-attach",
            ),
            required_caps=FORUM_FILIBUSTER_CAPS,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            residuals=residuals,
            active_zone="battlefield",
            event="step.upkeep",
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(new_node,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def _compile_furygale_flocking(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Furygale Flocking" or len(face.nodes) != 2:
            updated.append(face)
            continue
        cost_node, spell_node = face.nodes
        if (
            cost_node.residual_ids
            or _norm(spell_node.text, material_line_for) != _norm(_FURYGALE_FLOCKING_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        new_spell = _build_gated_node(
            face,
            spell_node,
            kind="spell_ability",
            template_id="p2-sa-33-furygale-flocking-tokens-v1",
            op="furygale_flocking_per_opponent_tokens",
            reason=(
                "Furygale Flocking requires per-opponent Elemental token creation with "
                "flying, haste until end of turn, and forced attack on that opponent."
            ),
            mechanics=(
                "furygale-flocking-per-opponent-tokens",
                "cr-508-1d-attack-requirements",
                "cr-702-10b-haste",
            ),
            required_caps=FURYGALE_FLOCKING_CAPS,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            residuals=residuals,
            active_zone="stack",
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(cost_node, new_spell),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({"Eriette of the Charmed Apple"}),
        compile_fn=_compile_eriette,
        source="p2_wire_sa_33",
        required_capabilities=ERIETTE_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Expansion Algorithm"}),
        compile_fn=_compile_expansion_algorithm,
        source="p2_wire_sa_33",
        required_capabilities=EXPANSION_ALGORITHM_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Fateful Tempest"}),
        compile_fn=_compile_fateful_tempest,
        source="p2_wire_sa_33",
        required_capabilities=FATEFUL_TEMPEST_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Forum Filibuster"}),
        compile_fn=_compile_forum_filibuster,
        source="p2_wire_sa_33",
        required_capabilities=FORUM_FILIBUSTER_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Furygale Flocking"}),
        compile_fn=_compile_furygale_flocking,
        source="p2_wire_sa_33",
        required_capabilities=FURYGALE_FLOCKING_CAPS,
    ),
)

__all__ = [
    "ERIETTE_CAPABILITY",
    "ERIETTE_CAPS",
    "EXPANSION_ALGORITHM_CAPABILITY",
    "EXPANSION_ALGORITHM_CAPS",
    "FATEFUL_TEMPEST_CAPABILITY",
    "FATEFUL_TEMPEST_CAPS",
    "FORUM_FILIBUSTER_CAPABILITY",
    "FORUM_FILIBUSTER_CAPS",
    "FURYGALE_FLOCKING_CAPABILITY",
    "FURYGALE_FLOCKING_CAPS",
    "P2_FACE_HANDLERS",
]
