"""P2 auto-discovered face handlers wiring ``quorune/rules/p2_x_sinks.py`` cards.

Covers all 6 cards in family ``p2-x-sinks``:
- Geth, Lord of the Vault
- Heroes' Podium
- Hydra Broodmaster
- Killer Service
- Urianger Augurelt
- Avenge

Each handler preserves already-exact nodes untouched and replaces only the card's
residual nodes with typed, capability-gated ``OracleNode`` entries
(``lowerable=False`` because the helpers execute outside generic
``SemanticProgram`` ops).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_x_sinks import (
    AVENGE_CAPABILITY,
    AVENGE_OPERATION,
    GETH_CAPABILITY,
    GETH_OPERATION,
    HEROES_PODIUM_CAPABILITY,
    HEROES_PODIUM_OPERATION,
    HYDRA_BROODMASTER_CAPABILITY,
    HYDRA_BROODMASTER_OPERATION,
    KILLER_SERVICE_CAPABILITY,
    KILLER_SERVICE_END_STEP_OPERATION,
    URIANGER_AUGURELT_CAPABILITY,
    URIANGER_DRAW_ARCANUM_OPERATION,
    URIANGER_PLAY_ARCANUM_OPERATION,
)
from .ir_model import OracleFaceIR, OracleNode
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, normalize_line, rewrite_residual_nodes

# Card names
GETH_NAME = "Geth, Lord of the Vault"
HEROES_PODIUM_NAME = "Heroes' Podium"
HYDRA_BROODMASTER_NAME = "Hydra Broodmaster"
KILLER_SERVICE_NAME = "Killer Service"
URIANGER_AUGURELT_NAME = "Urianger Augurelt"
AVENGE_NAME = "Avenge"

# Canonical oracle clause text (normalized whitespace) for exact matching.
_GETH_ACTIVATE_TEXT = (
    "{X}{B}: Put target artifact or creature card with mana value X from an opponent's "
    "graveyard onto the battlefield tapped under your control. Then that player mills X cards."
)
_HEROES_PODIUM_STATIC_TEXT = (
    "Each legendary creature you control gets +1/+1 for each other legendary creature you control."
)
_HEROES_PODIUM_ACTIVATE_TEXT = (
    "{X}, {T}: Look at the top X cards of your library. You may reveal a legendary creature "
    "card from among them and put it into your hand. Put the rest on the bottom of your "
    "library in a random order."
)
_HYDRA_BROODMASTER_ACTIVATE_TEXT = (
    "{X}{X}{G}: Monstrosity X."
)
_HYDRA_BROODMASTER_TRIGGER_TEXT = (
    "When this creature becomes monstrous, create X X/X green Hydra creature tokens."
)
_KILLER_SERVICE_END_STEP_TEXT = (
    "At the beginning of your end step, you may pay {2} and sacrifice a token. "
    "If you do, create a 4/4 green Rhino Warrior creature token."
)
_URIANGER_DRAW_ARCANUM_TEXT = (
    "Draw Arcanum — {T}: Look at the top card of your library. You may exile it face down."
)
_URIANGER_PLAY_ARCANUM_TEXT = (
    "Play Arcanum — {T}: Until end of turn, you may play cards exiled with Urianger Augurelt. "
    "Spells you cast this way cost {2} less to cast."
)
_AVENGE_DISCOUNT_TEXT = (
    "This spell costs {2} less to cast if a player attacked you during their last turn."
)

# Template IDs
GETH_TEMPLATE_ID = "geth-reanimate-and-mill-v1"
HEROES_PODIUM_STATIC_TEMPLATE_ID = "heroes-podium-legendary-anthem-v1"
HEROES_PODIUM_ACTIVATE_TEMPLATE_ID = "heroes-podium-look-reveal-legend-v1"
HYDRA_BROODMASTER_ACTIVATE_TEMPLATE_ID = "hydra-broodmaster-monstrosity-x-v1"
HYDRA_BROODMASTER_TRIGGER_TEMPLATE_ID = "hydra-broodmaster-monstrous-tokens-v1"
KILLER_SERVICE_END_STEP_TEMPLATE_ID = "killer-service-end-step-sacrifice-rhino-v1"
URIANGER_DRAW_ARCANUM_TEMPLATE_ID = "urianger-draw-arcanum-exile-face-down-v1"
URIANGER_PLAY_ARCANUM_TEMPLATE_ID = "urianger-play-arcanum-discount-v1"
AVENGE_DISCOUNT_TEMPLATE_ID = "avenge-attacked-last-turn-discount-v1"

# Capability dependencies (card capability + currently trusted registry deps only)
GETH_DEPENDENCIES: tuple[str, ...] = (
    GETH_CAPABILITY,
    "activation.mana_cost.announced_x",
)
HEROES_PODIUM_DEPENDENCIES: tuple[str, ...] = (
    HEROES_PODIUM_CAPABILITY,
    "activation.mana_cost.announced_x",
    "continuous.power_toughness.fixed_anthem",
)
HYDRA_BROODMASTER_DEPENDENCIES: tuple[str, ...] = (
    HYDRA_BROODMASTER_CAPABILITY,
    "keyword_action.monstrosity.fixed",
)
KILLER_SERVICE_DEPENDENCIES: tuple[str, ...] = (
    KILLER_SERVICE_CAPABILITY,
)
URIANGER_AUGURELT_DEPENDENCIES: tuple[str, ...] = (
    URIANGER_AUGURELT_CAPABILITY,
    "life.change.effect",
)
AVENGE_DEPENDENCIES: tuple[str, ...] = (
    AVENGE_CAPABILITY,
    "life.change.effect",
)


def _norm(text: str, material_line_for: Any) -> str:
    return normalize_line(material_line_for(text))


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
    dependencies: tuple[str, ...],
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
    spec = NodeWireSpec(
        kind=kind,
        active_zone=active_zone,
        event=event,
        event_condition=event_condition,
        template_id=template_id,
        effects=({"op": effect_op, "schema_version": 1},),
        capability_deps=dependencies,
        reason=reason,
        mechanics=mechanics,
        node_id=node.node_id,
        matcher=lambda _n, _mlf: True,
    )
    existing_ids = {r.residual_id for r in residuals}
    sentinel = OracleNode(
        node_id="__preserve__",
        kind="keyword",
        text="",
        span=node.span,
        active_zone=node.active_zone,
        event=None,
        lowerable=False,
        exact=True,
        residual_ids=tuple(sorted(existing_ids)),
    )
    target = node if not (node.exact and not node.residual_ids) else OracleNode(
        node_id=node.node_id,
        kind=node.kind,
        text=node.text,
        span=node.span,
        active_zone=node.active_zone,
        event=node.event,
        lowerable=node.lowerable,
        exact=False,
        cost=node.cost,
        target_schema=node.target_schema,
        event_condition=node.event_condition,
        residual_ids=node.residual_ids,
    )
    temp_face = OracleFaceIR(
        face_id=face.face_id,
        face_name=face.face_name,
        oracle_text=face.oracle_text,
        nodes=(target, sentinel),
        residuals=tuple(residuals),
    )
    rewritten = rewrite_residual_nodes(
        (temp_face,),
        face_name=face.face_name,
        node_specs=(spec,),
        material_line_for=lambda t: t,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )[0]
    for res in rewritten.residuals:
        if res.residual_id not in existing_ids:
            residuals.append(res)
    return rewritten.nodes[0]


def compile_geth_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Geth, Lord of the Vault's ``{X}{B}`` reanimate-and-mill ability."""
    target_text = _GETH_ACTIVATE_TEXT.casefold()
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != GETH_NAME or len(face.nodes) != 2:
            updated.append(face)
            continue
        if _norm(face.nodes[1].text, material_line_for) != target_text:
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {1})
        wired = _wire_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            dependencies=GETH_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="activated_ability",
            event="activate",
            template_id=GETH_TEMPLATE_ID,
            effect_op=GETH_OPERATION,
            mechanics=(
                "p2-x-sinks-geth",
                "cr-202-3e-x-mana-value",
                "cr-602-activating-abilities",
            ),
            reason=(
                "Geth, Lord of the Vault requires announced-X exact-MV graveyard reanimation "
                "tapped under your control followed by milling X cards."
            ),
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(face.nodes[0], wired),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_heroes_podium_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Heroes' Podium's legendary anthem and ``{X}, {T}`` look-and-reveal ability."""
    static_text = _HEROES_PODIUM_STATIC_TEXT.casefold()
    activate_text = _HEROES_PODIUM_ACTIVATE_TEXT.casefold()
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != HEROES_PODIUM_NAME or len(face.nodes) != 2:
            updated.append(face)
            continue
        if (
            _norm(face.nodes[0].text, material_line_for) != static_text
            or _norm(face.nodes[1].text, material_line_for) != activate_text
        ):
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {0, 1})
        wired_static = _wire_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            dependencies=HEROES_PODIUM_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="static_ability",
            event="continuous",
            template_id=HEROES_PODIUM_STATIC_TEMPLATE_ID,
            effect_op=HEROES_PODIUM_OPERATION,
            mechanics=(
                "p2-x-sinks-heroes-podium",
                "cr-613-1f-power-toughness-layer",
            ),
            reason=(
                "Heroes' Podium requires a continuous legendary-creature anthem "
                "counting each other legendary creature you control."
            ),
        )
        wired_activate = _wire_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            dependencies=HEROES_PODIUM_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="activated_ability",
            event="activate",
            template_id=HEROES_PODIUM_ACTIVATE_TEMPLATE_ID,
            effect_op=HEROES_PODIUM_OPERATION,
            mechanics=(
                "p2-x-sinks-heroes-podium",
                "cr-602-activating-abilities",
            ),
            reason=(
                "Heroes' Podium requires announced-X top-X library look, optional legendary "
                "creature reveal to hand, and random-order bottoming."
            ),
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(wired_static, wired_activate),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_hydra_broodmaster_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Hydra Broodmaster's ``{X}{X}{G}: Monstrosity X`` and monstrous trigger."""
    activate_text = _HYDRA_BROODMASTER_ACTIVATE_TEXT.casefold()
    trigger_text = _HYDRA_BROODMASTER_TRIGGER_TEXT.casefold()
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != HYDRA_BROODMASTER_NAME or len(face.nodes) != 2:
            updated.append(face)
            continue
        if (
            _norm(face.nodes[0].text, material_line_for) != activate_text
            or _norm(face.nodes[1].text, material_line_for) != trigger_text
        ):
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {0, 1})
        wired_activate = _wire_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            dependencies=HYDRA_BROODMASTER_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="activated_ability",
            event="activate",
            template_id=HYDRA_BROODMASTER_ACTIVATE_TEMPLATE_ID,
            effect_op=HYDRA_BROODMASTER_OPERATION,
            mechanics=(
                "p2-x-sinks-hydra-broodmaster",
                "cr-701-31-monstrosity",
                "cr-602-activating-abilities",
            ),
            reason=(
                "Hydra Broodmaster requires double-X monstrosity activation tracking "
                "announced X independently of counter replacements."
            ),
        )
        wired_trigger = _wire_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            dependencies=HYDRA_BROODMASTER_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="triggered_ability",
            event="permanent.designated_monstrous.self",
            template_id=HYDRA_BROODMASTER_TRIGGER_TEMPLATE_ID,
            effect_op=HYDRA_BROODMASTER_OPERATION,
            mechanics=(
                "p2-x-sinks-hydra-broodmaster",
                "cr-701-31-monstrosity",
                "cr-603-handling-triggered-abilities",
            ),
            reason=(
                "Hydra Broodmaster requires creating X X/X green Hydra creature tokens "
                "using the announced X value when it becomes monstrous."
            ),
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(wired_activate, wired_trigger),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_killer_service_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Killer Service's optional end-step pay-{2}-and-sacrifice-token trigger."""
    end_step_text = _KILLER_SERVICE_END_STEP_TEXT.casefold()
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != KILLER_SERVICE_NAME or len(face.nodes) != 2:
            updated.append(face)
            continue
        if _norm(face.nodes[1].text, material_line_for) != end_step_text:
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {1})
        wired = _wire_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            dependencies=KILLER_SERVICE_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="triggered_ability",
            event="step.begin",
            template_id=KILLER_SERVICE_END_STEP_TEMPLATE_ID,
            effect_op=KILLER_SERVICE_END_STEP_OPERATION,
            mechanics=(
                "p2-x-sinks-killer-service",
                "cr-603-handling-triggered-abilities",
            ),
            reason=(
                "Killer Service requires optional end-step payment of {2} and sacrifice "
                "of any controlled token to create a 4/4 green Rhino Warrior token."
            ),
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(face.nodes[0], wired),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_urianger_augurelt_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Urianger Augurelt's Draw Arcanum and Play Arcanum activated abilities."""
    draw_text = _URIANGER_DRAW_ARCANUM_TEXT.casefold()
    play_text = _URIANGER_PLAY_ARCANUM_TEXT.casefold()
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != URIANGER_AUGURELT_NAME or len(face.nodes) != 3:
            updated.append(face)
            continue
        if (
            _norm(face.nodes[1].text, material_line_for) != draw_text
            or _norm(face.nodes[2].text, material_line_for) != play_text
        ):
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {1, 2})
        wired_draw = _wire_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            dependencies=URIANGER_AUGURELT_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="activated_ability",
            event="activate",
            template_id=URIANGER_DRAW_ARCANUM_TEMPLATE_ID,
            effect_op=URIANGER_DRAW_ARCANUM_OPERATION,
            mechanics=(
                "p2-x-sinks-urianger",
                "cr-607-linked-abilities",
                "cr-602-activating-abilities",
            ),
            reason=(
                "Urianger Augurelt requires Draw Arcanum face-down linked exile "
                "visible only to its controller."
            ),
        )
        wired_play = _wire_node(
            face=face,
            node=face.nodes[2],
            residuals=residuals,
            dependencies=URIANGER_AUGURELT_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="activated_ability",
            event="activate",
            template_id=URIANGER_PLAY_ARCANUM_TEMPLATE_ID,
            effect_op=URIANGER_PLAY_ARCANUM_OPERATION,
            mechanics=(
                "p2-x-sinks-urianger",
                "cr-607-linked-abilities",
                "cr-601-2f-total-cost",
            ),
            reason=(
                "Urianger Augurelt requires Play Arcanum until-end-of-turn linked exile "
                "play permission with {2} generic spell cost reduction."
            ),
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(face.nodes[0], wired_draw, wired_play),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_avenge_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Avenge's self cost-reduction clause (preserving its exact wrath+life node)."""
    discount_text = _AVENGE_DISCOUNT_TEXT.casefold()
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != AVENGE_NAME or len(face.nodes) != 2:
            updated.append(face)
            continue
        if _norm(face.nodes[0].text, material_line_for) != discount_text:
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {0})
        wired = _wire_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            dependencies=AVENGE_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="spell_ability",
            event="resolve",
            active_zone="stack",
            template_id=AVENGE_DISCOUNT_TEMPLATE_ID,
            effect_op=AVENGE_OPERATION,
            mechanics=(
                "p2-x-sinks-avenge",
                "cr-601-2f-total-cost",
            ),
            reason=(
                "Avenge requires self generic cost reduction of {2} when an opponent "
                "attacked you during their last turn."
            ),
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(wired, face.nodes[1]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({GETH_NAME}),
        compile_fn=compile_geth_faces,
        required_capabilities=GETH_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({HEROES_PODIUM_NAME}),
        compile_fn=compile_heroes_podium_faces,
        required_capabilities=HEROES_PODIUM_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({HYDRA_BROODMASTER_NAME}),
        compile_fn=compile_hydra_broodmaster_faces,
        required_capabilities=HYDRA_BROODMASTER_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({KILLER_SERVICE_NAME}),
        compile_fn=compile_killer_service_faces,
        required_capabilities=KILLER_SERVICE_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({URIANGER_AUGURELT_NAME}),
        compile_fn=compile_urianger_augurelt_faces,
        required_capabilities=URIANGER_AUGURELT_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({AVENGE_NAME}),
        compile_fn=compile_avenge_faces,
        required_capabilities=AVENGE_DEPENDENCIES,
    ),
)

__all__ = [
    "AVENGE_DEPENDENCIES",
    "AVENGE_DISCOUNT_TEMPLATE_ID",
    "AVENGE_NAME",
    "GETH_DEPENDENCIES",
    "GETH_NAME",
    "GETH_TEMPLATE_ID",
    "HEROES_PODIUM_ACTIVATE_TEMPLATE_ID",
    "HEROES_PODIUM_DEPENDENCIES",
    "HEROES_PODIUM_NAME",
    "HEROES_PODIUM_STATIC_TEMPLATE_ID",
    "HYDRA_BROODMASTER_ACTIVATE_TEMPLATE_ID",
    "HYDRA_BROODMASTER_DEPENDENCIES",
    "HYDRA_BROODMASTER_NAME",
    "HYDRA_BROODMASTER_TRIGGER_TEMPLATE_ID",
    "KILLER_SERVICE_DEPENDENCIES",
    "KILLER_SERVICE_END_STEP_TEMPLATE_ID",
    "KILLER_SERVICE_NAME",
    "P2_FACE_HANDLERS",
    "URIANGER_AUGURELT_DEPENDENCIES",
    "URIANGER_AUGURELT_NAME",
    "URIANGER_DRAW_ARCANUM_TEMPLATE_ID",
    "URIANGER_PLAY_ARCANUM_TEMPLATE_ID",
    "compile_avenge_faces",
    "compile_geth_faces",
    "compile_heroes_podium_faces",
    "compile_hydra_broodmaster_faces",
    "compile_killer_service_faces",
    "compile_urianger_augurelt_faces",
]
