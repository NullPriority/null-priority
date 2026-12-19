"""P2 auto-discovered face handlers wiring ``quorune/rules/p2_b34_saboteur_util.py`` cards.

Covers all 5 cards in family ``p2-b34-saboteur-util``:
- Deekah, Fractal Theorist
- Fandaniel, Telophoroi Ascian
- Guiltfeeder
- Heidegger, Shinra Executive
- Hunter's Prowess

Each handler preserves already-exact nodes untouched:
- Deekah's ``{3}{U}: Target creature token can't be blocked this turn.``
- Fandaniel's ``Whenever you cast an instant or sorcery spell, surveil 1.``
- Guiltfeeder's ``Fear``
- Heidegger's beginning-of-combat ``+X/+0`` trigger

Only the residual ability node is replaced with a typed, capability-gated
``OracleNode`` (``lowerable=False`` because the helpers execute outside generic
``SemanticProgram`` ops).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

# Card / face names
DEEKAH_NAME = "Deekah, Fractal Theorist"
FANDANIEL_NAME = "Fandaniel, Telophoroi Ascian"
GUILTFEEDER_NAME = "Guiltfeeder"
HEIDEGGER_NAME = "Heidegger, Shinra Executive"
HUNTERS_PROWESS_NAME = "Hunter's Prowess"

# Capability IDs
DEEKAH_CAPABILITY = "trigger.magecraft.deekah_fractal_token_mv_counters"
FANDANIEL_CAPABILITY = "trigger.end_step.fandaniel_nontoken_sacrifice_or_life_loss"
GUILTFEEDER_CAPABILITY = "trigger.unblocked.guiltfeeder_graveyard_life_loss"
HEIDEGGER_CAPABILITY = "trigger.end_step.heidegger_soldier_tokens_opponent_creatures"
HUNTERS_PROWESS_CAPABILITY = "spell.pump.hunters_prowess_trample_combat_draw"

P2_B34_SABOTEUR_UTIL_CAPABILITIES: dict[str, str] = {
    DEEKAH_NAME: DEEKAH_CAPABILITY,
    FANDANIEL_NAME: FANDANIEL_CAPABILITY,
    GUILTFEEDER_NAME: GUILTFEEDER_CAPABILITY,
    HEIDEGGER_NAME: HEIDEGGER_CAPABILITY,
    HUNTERS_PROWESS_NAME: HUNTERS_PROWESS_CAPABILITY,
}

P2_B34_SABOTEUR_UTIL_ORACLE_IDS: dict[str, str] = {
    DEEKAH_NAME: "6b071146-2f83-4fda-a55a-46fcb74e6f28",
    FANDANIEL_NAME: "3909ff79-2103-407c-a812-a5a5a996fce2",
    GUILTFEEDER_NAME: "0285bd20-f49e-48f7-8c8c-960f9fbe4d34",
    HEIDEGGER_NAME: "215024ba-811e-4011-bbc8-8dd14a34f973",
    HUNTERS_PROWESS_NAME: "e1a776d2-fb3a-4215-a14e-4b6e9bda95df",
}

# Template IDs
DEEKAH_TEMPLATE_ID = "deekah-magecraft-fractal-token-mv-counters-v1"
FANDANIEL_TEMPLATE_ID = "fandaniel-end-step-nontoken-sac-or-life-loss-v1"
GUILTFEEDER_TEMPLATE_ID = "guiltfeeder-unblocked-graveyard-life-loss-v1"
HEIDEGGER_TEMPLATE_ID = "heidegger-end-step-soldier-tokens-opponents-v1"
HUNTERS_PROWESS_TEMPLATE_ID = "hunters-prowess-pump-trample-combat-draw-v1"

# Canonical oracle clause texts (normalized whitespace)
_DEEKAH_TRIGGER_TEXT = (
    "Magecraft — Whenever you cast or copy an instant or sorcery spell, create a 0/0 green "
    "and blue Fractal creature token. Put X +1/+1 counters on it, where X is that spell's mana value."
)
_FANDANIEL_END_STEP_TEXT = (
    "At the beginning of your end step, each opponent may sacrifice a nontoken creature of "
    "their choice. Each opponent who doesn't loses 2 life for each instant and sorcery card "
    "in your graveyard."
)
_GUILTFEEDER_TRIGGER_TEXT = (
    "Whenever this creature attacks and isn't blocked, defending player loses 1 life for "
    "each card in their graveyard."
)
_HEIDEGGER_END_STEP_TEXT = (
    "At the beginning of your end step, create a number of 1/1 white Soldier creature tokens "
    "equal to the number of opponents who control more creatures than you."
)
_HUNTERS_PROWESS_TEXT = (
    "Until end of turn, target creature gets +3/+3 and gains trample and "
    '"Whenever this creature deals combat damage to a player, draw that many cards."'
)


def _norm(text: str, material_line_for: Any) -> str:
    return " ".join(material_line_for(text).split()).casefold()


def _kept_residuals_for_nodes(face: OracleFaceIR, replaced_indices: set[int]) -> list[Any]:
    removed_ids = {
        rid
        for idx, node in enumerate(face.nodes)
        if idx in replaced_indices
        for rid in node.residual_ids
    }
    return [r for r in face.residuals if r.residual_id not in removed_ids]


def _wire_node(
    *,
    face: OracleFaceIR,
    node: OracleNode,
    residuals: list[Any],
    capability: str,
    capability_registry: Any,
    capability_profile: str,
    kind: str,
    event: str,
    template_id: str,
    effect_op: str,
    mechanics: tuple[str, ...],
    reason: str,
    active_zone: str = "battlefield",
    event_condition: dict[str, Any] | None = None,
) -> OracleNode:
    gate = explicit_capabilities_gate(
        (capability,),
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
        event_condition=event_condition,
        lowerable=False,
        exact=not blocked,
        template_id=template_id,
        effects=({"op": effect_op, "version": 1},),
        mechanics=mechanics,
        residual_ids=blocked,
        capability_dependencies=tuple(sorted(gate.capabilities)),
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def _replace_matching_single_node(
    faces: Sequence[OracleFaceIR],
    *,
    face_name: str,
    expected_text: str,
    material_line_for: Any,
    capability: str,
    capability_registry: Any,
    capability_profile: str,
    kind: str,
    event: str,
    template_id: str,
    effect_op: str,
    mechanics: tuple[str, ...],
    reason: str,
    active_zone: str = "battlefield",
    event_condition: dict[str, Any] | None = None,
) -> tuple[OracleFaceIR, ...]:
    expected_norm = _norm(expected_text, material_line_for)
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != face_name:
            updated.append(face)
            continue
        target_idx: int | None = None
        for idx, node in enumerate(face.nodes):
            if _norm(node.text, material_line_for) == expected_norm:
                target_idx = idx
                break
        if target_idx is None:
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {target_idx})
        new_nodes: list[OracleNode] = []
        for idx, node in enumerate(face.nodes):
            if idx != target_idx:
                new_nodes.append(node)
                continue
            new_nodes.append(
                _wire_node(
                    face=face,
                    node=node,
                    residuals=residuals,
                    capability=capability,
                    capability_registry=capability_registry,
                    capability_profile=capability_profile,
                    kind=kind,
                    event=event,
                    template_id=template_id,
                    effect_op=effect_op,
                    mechanics=mechanics,
                    reason=reason,
                    active_zone=active_zone,
                    event_condition=event_condition,
                )
            )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(new_nodes),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_deekah_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_matching_single_node(
        faces,
        face_name=DEEKAH_NAME,
        expected_text=_DEEKAH_TRIGGER_TEXT,
        material_line_for=material_line_for,
        capability=DEEKAH_CAPABILITY,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        kind="triggered_ability",
        event="cast_or_copy_instant_or_sorcery",
        template_id=DEEKAH_TEMPLATE_ID,
        effect_op="deekah_magecraft_fractal_token",
        mechanics=("magecraft", "deekah-fractal-token", "cr-707-10-copy-spell"),
        reason=(
            "Deekah, Fractal Theorist requires magecraft instant/sorcery cast or stack-copy "
            "trigger creating a 0/0 Fractal token with mana-value +1/+1 counters."
        ),
        active_zone="battlefield",
        event_condition={"controller": "you", "spell_types": ["instant", "sorcery"], "copy_zone": "stack"},
    )


def compile_fandaniel_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_matching_single_node(
        faces,
        face_name=FANDANIEL_NAME,
        expected_text=_FANDANIEL_END_STEP_TEXT,
        material_line_for=material_line_for,
        capability=FANDANIEL_CAPABILITY,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        kind="triggered_ability",
        event="beginning_of_end_step",
        template_id=FANDANIEL_TEMPLATE_ID,
        effect_op="fandaniel_end_step_sac_or_life_loss",
        mechanics=("fandaniel-end-step", "apnap-simultaneous-sacrifice", "graveyard-count-life-loss"),
        reason=(
            "Fandaniel, Telophoroi Ascian requires APNAP nontoken creature sacrifice choice, "
            "simultaneous sacrifice, and 2 life loss per instant/sorcery card in graveyard."
        ),
        active_zone="battlefield",
        event_condition={"turn_owner": "you", "step": "end_step"},
    )


def compile_guiltfeeder_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_matching_single_node(
        faces,
        face_name=GUILTFEEDER_NAME,
        expected_text=_GUILTFEEDER_TRIGGER_TEXT,
        material_line_for=material_line_for,
        capability=GUILTFEEDER_CAPABILITY,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        kind="triggered_ability",
        event="attacks_and_isnt_blocked",
        template_id=GUILTFEEDER_TEMPLATE_ID,
        effect_op="guiltfeeder_unblocked_graveyard_life_loss",
        mechanics=("guiltfeeder-unblocked", "cr-509-1h-unblocked-attacker"),
        reason=(
            "Guiltfeeder requires an attacks-and-isn't-blocked declare-blockers trigger causing "
            "the defending player to lose 1 life for each card in their graveyard."
        ),
        active_zone="battlefield",
        event_condition={"step": "declare_blockers", "blockers_declared_count": 0},
    )


def compile_heidegger_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_matching_single_node(
        faces,
        face_name=HEIDEGGER_NAME,
        expected_text=_HEIDEGGER_END_STEP_TEXT,
        material_line_for=material_line_for,
        capability=HEIDEGGER_CAPABILITY,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        kind="triggered_ability",
        event="beginning_of_end_step",
        template_id=HEIDEGGER_TEMPLATE_ID,
        effect_op="heidegger_end_step_soldier_tokens",
        mechanics=("heidegger-end-step", "soldier-token-catch-up"),
        reason=(
            "Heidegger, Shinra Executive requires an end-step trigger creating 1/1 white "
            "Soldier tokens equal to opponents controlling more creatures than you."
        ),
        active_zone="battlefield",
        event_condition={"turn_owner": "you", "step": "end_step"},
    )


def compile_hunters_prowess_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_matching_single_node(
        faces,
        face_name=HUNTERS_PROWESS_NAME,
        expected_text=_HUNTERS_PROWESS_TEXT,
        material_line_for=material_line_for,
        capability=HUNTERS_PROWESS_CAPABILITY,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        kind="spell_ability",
        event="resolve",
        template_id=HUNTERS_PROWESS_TEMPLATE_ID,
        effect_op="hunters_prowess_pump_trample_combat_draw",
        mechanics=("hunters-prowess", "granted-combat-damage-draw-eot", "cr-702-19-trample"),
        reason=(
            "Hunter's Prowess requires granting +3/+3, trample, and a combat-damage-to-player "
            "draw trigger until end of turn."
        ),
        active_zone="stack",
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({DEEKAH_NAME}),
        compile_fn=compile_deekah_faces,
        source="p2_wire_b34_saboteur_util",
        required_capabilities=(DEEKAH_CAPABILITY,),
    ),
    P2FaceHandler(
        face_names=frozenset({FANDANIEL_NAME}),
        compile_fn=compile_fandaniel_faces,
        source="p2_wire_b34_saboteur_util",
        required_capabilities=(FANDANIEL_CAPABILITY,),
    ),
    P2FaceHandler(
        face_names=frozenset({GUILTFEEDER_NAME}),
        compile_fn=compile_guiltfeeder_faces,
        source="p2_wire_b34_saboteur_util",
        required_capabilities=(GUILTFEEDER_CAPABILITY,),
    ),
    P2FaceHandler(
        face_names=frozenset({HEIDEGGER_NAME}),
        compile_fn=compile_heidegger_faces,
        source="p2_wire_b34_saboteur_util",
        required_capabilities=(HEIDEGGER_CAPABILITY,),
    ),
    P2FaceHandler(
        face_names=frozenset({HUNTERS_PROWESS_NAME}),
        compile_fn=compile_hunters_prowess_faces,
        source="p2_wire_b34_saboteur_util",
        required_capabilities=(HUNTERS_PROWESS_CAPABILITY,),
    ),
)

__all__ = [
    "DEEKAH_CAPABILITY",
    "DEEKAH_NAME",
    "DEEKAH_TEMPLATE_ID",
    "FANDANIEL_CAPABILITY",
    "FANDANIEL_NAME",
    "FANDANIEL_TEMPLATE_ID",
    "GUILTFEEDER_CAPABILITY",
    "GUILTFEEDER_NAME",
    "GUILTFEEDER_TEMPLATE_ID",
    "HEIDEGGER_CAPABILITY",
    "HEIDEGGER_NAME",
    "HEIDEGGER_TEMPLATE_ID",
    "HUNTERS_PROWESS_CAPABILITY",
    "HUNTERS_PROWESS_NAME",
    "HUNTERS_PROWESS_TEMPLATE_ID",
    "P2_B34_SABOTEUR_UTIL_CAPABILITIES",
    "P2_B34_SABOTEUR_UTIL_ORACLE_IDS",
    "P2_FACE_HANDLERS",
    "compile_deekah_faces",
    "compile_fandaniel_faces",
    "compile_guiltfeeder_faces",
    "compile_heidegger_faces",
    "compile_hunters_prowess_faces",
]
