"""P2 face-handler wiring for the ``sa-38`` Commander precon batch.

Covers all 6 cards in ``quorune/rules/p2_sa_38.py``:
- Coin of Mastery (preserves ``front:n2`` exact; wires ``front:n1``)
- Dimension X Pizzasaur (preserves ``front:n2`` exact; wires ``front:n1``)
- Electric Seaweed (preserves ``front:n1`` and ``front:n3`` exact; wires ``front:n2``)
- Fast Forward (preserves ``front:n2`` exact; wires ``front:n1``)
- Foot Chopper (preserves ``front:n1``, ``front:n2``, ``front:n4`` exact; wires ``front:n3``)
- Here Comes a New Hero! (wires ``front:n1``)

Each handler replaces only the card's residual node(s) with typed,
capability-gated ``OracleNode`` entries (``lowerable=False`` because the
dedicated ``p2_sa_38`` helpers execute outside generic ``SemanticProgram`` ops).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_sa_38 import (
    CAPABILITY_COIN_OF_MASTERY_ARTIFACT_MANA_COUNTERS,
    CAPABILITY_ELECTRIC_SEAWEED_DELAYED_DIES_DAMAGE,
    CAPABILITY_FAST_FORWARD_OPPONENTS_ATTACKED_REDUCTION,
    CAPABILITY_FOOT_CHOPPER_SABOTEUR_SAC_DRAW,
    CAPABILITY_HERO_DRAW_X_AND_COPY_TOKEN,
    CAPABILITY_PIZZASAUR_REFLEXIVE_DESTROY,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

_MARKER_FIELD = "p2_sa_38_version"

COIN_OF_MASTERY_DEPS: tuple[str, ...] = (
    "counter.placement.quantity_replacement",
    "trigger.event.normalized_public_action",
    "zone.change.destination_replacement",
)
PIZZASAUR_DEPS: tuple[str, ...] = (
    "counter.placement.quantity_replacement",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
ELECTRIC_SEAWEED_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
)
FAST_FORWARD_DEPS: tuple[str, ...] = (
    "casting.cost.modifier.fixed_query",
    "trigger.event.normalized_public_action",
)
FOOT_CHOPPER_DEPS: tuple[str, ...] = (
    "attachment.equip.fixed_mana",
    "permanent.sacrifice.fixed_source",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
HERO_DEPS: tuple[str, ...] = (
    "token.creation.fixed_copy",
    "zone.change.destination_replacement",
)

COIN_OF_MASTERY_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_COIN_OF_MASTERY_ARTIFACT_MANA_COUNTERS, *COIN_OF_MASTERY_DEPS})
)
PIZZASAUR_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_PIZZASAUR_REFLEXIVE_DESTROY, *PIZZASAUR_DEPS})
)
ELECTRIC_SEAWEED_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_ELECTRIC_SEAWEED_DELAYED_DIES_DAMAGE, *ELECTRIC_SEAWEED_DEPS})
)
FAST_FORWARD_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_FAST_FORWARD_OPPONENTS_ATTACKED_REDUCTION, *FAST_FORWARD_DEPS})
)
FOOT_CHOPPER_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_FOOT_CHOPPER_SABOTEUR_SAC_DRAW, *FOOT_CHOPPER_DEPS})
)
HERO_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_HERO_DRAW_X_AND_COPY_TOKEN, *HERO_DEPS})
)

_COIN_OF_MASTERY_TEXT = (
    "Each creature you control enters with an additional +1/+1 counter on it for each "
    "mana from an artifact source spent to cast it."
)
_PIZZASAUR_TEXT = (
    "When this creature enters, put two +1/+1 counters on target creature. When you do, "
    "destroy up to one target creature with mana value less than or equal to the number "
    "of counters among permanents you control."
)
_ELECTRIC_SEAWEED_TEXT = (
    "When this creature enters, until end of turn, whenever another creature dies, "
    "this creature deals 1 damage to each non-Wall creature."
)
_FAST_FORWARD_TEXT = (
    "This spell costs {1} less to cast for each opponent you attacked this turn."
)
_FOOT_CHOPPER_TEXT = (
    "Whenever equipped creature deals combat damage to a player, you may sacrifice it. "
    "If you do, draw cards equal to its power."
)
_HERO_TEXT = (
    "Target player draws X cards. Create a token that's a copy of up to one target "
    "creature with mana value X or less."
)


def _norm_text(text: str) -> str:
    return " ".join(text.split()).casefold()


def _node_matches(node: OracleNode, expected_text: str, material_line_for: Any) -> bool:
    line = material_line_for(node.text)
    target = _norm_text(expected_text)
    return _norm_text(line) == target or _norm_text(node.text) == target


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
    cost: dict[str, Any] | None = None,
    target_schema: dict[str, Any] | None = None,
    event_condition: dict[str, Any] | None = None,
    effect_extra: dict[str, Any] | None = None,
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
    if effect_extra:
        effect_payload.update(effect_extra)
    return OracleNode(
        node_id=node.node_id,
        kind=kind,
        text=text,
        span=span,
        active_zone=active_zone,
        event=event,
        # Dedicated sa-38 runtime helper; op is not a generic SemanticProgram op.
        lowerable=False,
        exact=not blocked,
        template_id=template_id,
        cost=cost if cost is not None else node.cost,
        effects=(effect_payload,),
        target_schema=target_schema if target_schema is not None else node.target_schema,
        event_condition=event_condition if event_condition is not None else node.event_condition,
        mechanics=mechanics,
        residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def _wire_matching_node(
    faces: Sequence[OracleFaceIR],
    *,
    face_name: str,
    expected_text: str,
    material_line_for: Any,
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
    target_schema: dict[str, Any] | None = None,
    event_condition: dict[str, Any] | None = None,
    effect_extra: dict[str, Any] | None = None,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != face_name:
            updated.append(face)
            continue
        target_idx = next(
            (i for i, n in enumerate(face.nodes) if _node_matches(n, expected_text, material_line_for)),
            None,
        )
        if target_idx is None:
            updated.append(face)
            continue
        target_node = face.nodes[target_idx]
        if target_node.exact:
            updated.append(face)
            continue
        dropped_residuals = set(target_node.residual_ids)
        kept_residuals = [r for r in face.residuals if r.residual_id not in dropped_residuals]
        new_node = _wired_node(
            face=face,
            node=target_node,
            residuals=kept_residuals,
            kind=kind,
            event=event,
            active_zone=active_zone,
            template_id=template_id,
            operation=operation,
            mechanics=mechanics,
            required_capabilities=required_capabilities,
            reason=reason,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            target_schema=target_schema,
            event_condition=event_condition,
            effect_extra=effect_extra,
        )
        new_nodes = list(face.nodes)
        new_nodes[target_idx] = new_node
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(new_nodes),
                residuals=tuple(kept_residuals),
            )
        )
    return tuple(updated)


def compile_coin_of_mastery_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _wire_matching_node(
        faces,
        face_name="Coin of Mastery",
        expected_text=_COIN_OF_MASTERY_TEXT,
        material_line_for=material_line_for,
        kind="static_ability",
        event="zone.enter.battlefield",
        active_zone="battlefield",
        template_id="sa-38-coin-of-mastery-entry-counters-v1",
        operation="sa_38_coin_of_mastery_entry_counters",
        mechanics=(
            "sa-38-coin-of-mastery",
            "cr-122-counters",
            "cr-614-replacement-effects",
        ),
        required_capabilities=COIN_OF_MASTERY_CAPS,
        reason=(
            "Coin of Mastery requires entry replacement counters scaling with "
            "mana from artifact sources spent to cast each creature."
        ),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_dimension_x_pizzasaur_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _wire_matching_node(
        faces,
        face_name="Dimension X Pizzasaur",
        expected_text=_PIZZASAUR_TEXT,
        material_line_for=material_line_for,
        kind="triggered_ability",
        event="permanent.enters_battlefield",
        active_zone="battlefield",
        template_id="sa-38-pizzasaur-reflexive-destroy-v1",
        operation="sa_38_pizzasaur_reflexive_destroy",
        mechanics=(
            "sa-38-dimension-x-pizzasaur",
            "cr-603-12-reflexive-triggers",
            "cr-122-counters",
            "cr-701-7-destroy",
        ),
        required_capabilities=PIZZASAUR_CAPS,
        reason=(
            "Dimension X Pizzasaur requires ETB +1/+1 counter placement followed by "
            "a CR 603.12 reflexive destroy trigger capped at total counters controlled."
        ),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
    )


def compile_electric_seaweed_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _wire_matching_node(
        faces,
        face_name="Electric Seaweed",
        expected_text=_ELECTRIC_SEAWEED_TEXT,
        material_line_for=material_line_for,
        kind="triggered_ability",
        event="permanent.enters_battlefield",
        active_zone="battlefield",
        template_id="sa-38-electric-seaweed-delayed-dies-damage-v1",
        operation="sa_38_electric_seaweed_delayed_dies_damage",
        mechanics=(
            "sa-38-electric-seaweed",
            "cr-603-7-delayed-triggered-abilities",
            "cr-700-4-dies",
        ),
        required_capabilities=ELECTRIC_SEAWEED_CAPS,
        reason=(
            "Electric Seaweed requires an until-end-of-turn delayed dies trigger "
            "that deals 1 damage to each non-Wall creature."
        ),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
    )


def compile_fast_forward_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _wire_matching_node(
        faces,
        face_name="Fast Forward",
        expected_text=_FAST_FORWARD_TEXT,
        material_line_for=material_line_for,
        kind="static_ability",
        event=None,
        active_zone="stack",
        template_id="sa-38-fast-forward-cost-reduction-v1",
        operation="sa_38_fast_forward_cost_reduction",
        mechanics=(
            "sa-38-fast-forward",
            "cr-601-2f-total-cost",
            "cr-701-38-goad",
        ),
        required_capabilities=FAST_FORWARD_CAPS,
        reason=(
            "Fast Forward requires a cross-profile self cost reduction for each "
            "opponent attacked this turn while keeping mana value unchanged at 5."
        ),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_foot_chopper_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _wire_matching_node(
        faces,
        face_name="Foot Chopper",
        expected_text=_FOOT_CHOPPER_TEXT,
        material_line_for=material_line_for,
        kind="triggered_ability",
        event="combat_damage.dealt_to_player",
        active_zone="battlefield",
        template_id="sa-38-foot-chopper-saboteur-sac-draw-v1",
        operation="sa_38_foot_chopper_saboteur_sac_draw",
        mechanics=(
            "sa-38-foot-chopper",
            "cr-510-2-combat-damage",
            "cr-608-2h-last-known-information",
            "cr-701-17a-sacrifice",
        ),
        required_capabilities=FOOT_CHOPPER_CAPS,
        reason=(
            "Foot Chopper requires an equipped-creature combat-damage trigger "
            "with optional sacrifice and card draw equal to last-known power."
        ),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_here_comes_a_new_hero_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _wire_matching_node(
        faces,
        face_name="Here Comes a New Hero!",
        expected_text=_HERO_TEXT,
        material_line_for=material_line_for,
        kind="spell_ability",
        event="spell.resolve",
        active_zone="stack",
        template_id="sa-38-hero-draw-x-copy-token-v1",
        operation="sa_38_hero_draw_x_copy_token",
        mechanics=(
            "sa-38-here-comes-a-new-hero",
            "cr-107-3-x-spells",
            "cr-202-3e-mana-value-x",
            "cr-707-2-copy-tokens",
        ),
        required_capabilities=HERO_CAPS,
        reason=(
            "Here Comes a New Hero! requires drawing X cards and creating a copy "
            "token of up to one target creature with mana value X or less."
        ),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({"Coin of Mastery"}),
        compile_fn=compile_coin_of_mastery_faces,
        source="p2_wire_sa_38",
        required_capabilities=COIN_OF_MASTERY_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Dimension X Pizzasaur"}),
        compile_fn=compile_dimension_x_pizzasaur_faces,
        source="p2_wire_sa_38",
        required_capabilities=PIZZASAUR_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Electric Seaweed"}),
        compile_fn=compile_electric_seaweed_faces,
        source="p2_wire_sa_38",
        required_capabilities=ELECTRIC_SEAWEED_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Fast Forward"}),
        compile_fn=compile_fast_forward_faces,
        source="p2_wire_sa_38",
        required_capabilities=FAST_FORWARD_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Foot Chopper"}),
        compile_fn=compile_foot_chopper_faces,
        source="p2_wire_sa_38",
        required_capabilities=FOOT_CHOPPER_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Here Comes a New Hero!"}),
        compile_fn=compile_here_comes_a_new_hero_faces,
        source="p2_wire_sa_38",
        required_capabilities=HERO_CAPS,
    ),
)

__all__ = [
    "COIN_OF_MASTERY_CAPS",
    "COIN_OF_MASTERY_DEPS",
    "ELECTRIC_SEAWEED_CAPS",
    "ELECTRIC_SEAWEED_DEPS",
    "FAST_FORWARD_CAPS",
    "FAST_FORWARD_DEPS",
    "FOOT_CHOPPER_CAPS",
    "FOOT_CHOPPER_DEPS",
    "HERO_CAPS",
    "HERO_DEPS",
    "P2_FACE_HANDLERS",
    "PIZZASAUR_CAPS",
    "PIZZASAUR_DEPS",
    "compile_coin_of_mastery_faces",
    "compile_dimension_x_pizzasaur_faces",
    "compile_electric_seaweed_faces",
    "compile_fast_forward_faces",
    "compile_foot_chopper_faces",
    "compile_here_comes_a_new_hero_faces",
]
