"""P2 face handlers wiring ``quorune/rules/p2_lifelink_curses.py`` into ``oracle_ir``.

Auto-discovered by ``quorune/compiler/p2_face_registry.py`` via the ``p2_wire_*.py`` glob.

Covers the 6 residual cards from ``p2-lifelink-crs``:
- ``G'raha Tia, Scion Reborn`` (``front:n2``; ``front:n1`` Lifelink stays untouched)
- ``Krile Baldesion`` (``front:n2``; ``front:n1`` Lifelink stays untouched)
- ``Mog, Moogle Warrior`` (``front:n2``; ``front:n1`` Lifelink stays untouched)
- ``Curse of Vitality`` (``front:n2``; ``front:n1`` Enchant player stays untouched)
- ``Archnemesis`` (``front:n2`` and ``front:n3``; ``front:n1`` Enchant opponent stays untouched)
- ``Become the Pilot`` (``front:n3``; ``front:n1`` Enchant noncommander creature and ``front:n2`` control stay untouched)

``Glass-Cast Heart`` is already ``status="exact"`` (``material_residuals=()``) under the
default capability registry for ``commander_review`` and is intentionally left untouched.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_lifelink_curses import CAPABILITIES
from .ir_model import OracleFaceIR, OracleNode
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, normalize_line, rewrite_residual_nodes

# ---------------------------------------------------------------------------
# Card texts & dependency contracts (sorted tuples)
# ---------------------------------------------------------------------------

GRAHA_TIA_NAME = "G'raha Tia, Scion Reborn"
GRAHA_TIA_CAP = CAPABILITIES["graha_tia_noncreature_cast_hero"]
GRAHA_TIA_TRIGGER_TEXT = (
    "Throw Wide the Gates — Whenever you cast a noncreature spell, you may pay X life, "
    "where X is that spell's mana value. If you do, create a 1/1 colorless Hero creature "
    "token and put X +1/+1 counters on it. Do this only once each turn."
)
GRAHA_TIA_DEPS: tuple[str, ...] = tuple(
    sorted(
        (
            GRAHA_TIA_CAP,
            "life.change.effect",
            "token.creation.fixed_definition",
            "trigger.event.normalized_spell_cast",
            "trigger.placement.apnap",
        )
    )
)

KRILE_NAME = "Krile Baldesion"
KRILE_CAP = CAPABILITIES["krile_baldesion_graveyard_return"]
KRILE_TRIGGER_TEXT = (
    "Trace Aether — Whenever you cast a noncreature spell, you may return target creature "
    "card with mana value equal to that spell's mana value from your graveyard to your hand. "
    "Do this only once each turn."
)
KRILE_DEPS: tuple[str, ...] = tuple(
    sorted(
        (
            KRILE_CAP,
            "target.revalidate_resolution",
            "trigger.event.normalized_spell_cast",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
        )
    )
)

MOG_NAME = "Mog, Moogle Warrior"
MOG_CAP = CAPABILITIES["mog_moogle_warrior_dance"]
MOG_TRIGGER_TEXT = (
    "Dance — At the beginning of your end step, each player may discard a card. "
    "Each player who discarded a card this way draws a card. If a creature card was "
    "discarded this way, you create a 1/2 white Moogle creature token with lifelink. "
    "Then if a noncreature card was discarded this way, put a +1/+1 counter on each "
    "Moogle you control."
)
MOG_DEPS: tuple[str, ...] = tuple(
    sorted(
        (
            MOG_CAP,
            "damage.result.lifelink",
            "token.creation.fixed_definition",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        )
    )
)

CURSE_OF_VITALITY_NAME = "Curse of Vitality"
CURSE_OF_VITALITY_CAP = CAPABILITIES["curse_of_vitality_attack_life"]
CURSE_OF_VITALITY_TRIGGER_TEXT = (
    "Whenever enchanted player is attacked, you gain 2 life. Each opponent attacking "
    "that player does the same."
)
CURSE_OF_VITALITY_DEPS: tuple[str, ...] = tuple(
    sorted(
        (
            CURSE_OF_VITALITY_CAP,
            "life.change.effect",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        )
    )
)

ARCHNEMESIS_NAME = "Archnemesis"
ARCHNEMESIS_ATTACK_CAP = CAPABILITIES["archnemesis_attack_drain_draw"]
ARCHNEMESIS_REATTACH_CAP = CAPABILITIES["archnemesis_reattach_attacker"]
ARCHNEMESIS_ATTACK_TEXT = (
    "Whenever you attack enchanted player, that player loses 2 life. You draw a card "
    "and gain 2 life."
)
ARCHNEMESIS_REATTACH_TEXT = (
    "Whenever a player attacks you, you may attach this Aura to that player."
)
ARCHNEMESIS_ATTACK_DEPS: tuple[str, ...] = tuple(
    sorted(
        (
            ARCHNEMESIS_ATTACK_CAP,
            "life.change.effect",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        )
    )
)
ARCHNEMESIS_REATTACH_DEPS: tuple[str, ...] = tuple(
    sorted(
        (
            ARCHNEMESIS_REATTACH_CAP,
            "attachment.aura.typed_restriction",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        )
    )
)

BECOME_THE_PILOT_NAME = "Become the Pilot"
BECOME_THE_PILOT_CAP = CAPABILITIES["become_the_pilot_control_evasion"]
BECOME_THE_PILOT_STATIC_TEXT = (
    "Enchanted creature gets +2/+2 and can't be blocked unless it's attacking its owner "
    "or a permanent its owner controls."
)
BECOME_THE_PILOT_DEPS: tuple[str, ...] = tuple(
    sorted(
        (
            BECOME_THE_PILOT_CAP,
            "attachment.aura.typed_restriction",
            "continuous.control.attached_source",
        )
    )
)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _norm(material_line_for: Any, text: str) -> str:
    return normalize_line(material_line_for(text))


def _wire_node(
    *,
    face: OracleFaceIR,
    node: OracleNode,
    residuals: list[Any],
    dependencies: tuple[str, ...],
    capability_registry: Any,
    capability_profile: str,
    kind: str,
    active_zone: str,
    event: str | None,
    template_id: str,
    effect_op: str,
    marker_field: str,
    mechanics: tuple[str, ...],
    reason: str,
) -> OracleNode:
    spec = NodeWireSpec(
        kind=kind,
        active_zone=active_zone,
        event=event,
        template_id=template_id,
        effects=({"op": effect_op, marker_field: 1},),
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


def _compile_single_residual_face(
    faces: Sequence[OracleFaceIR],
    *,
    face_name: str,
    expected_node_count: int,
    target_index: int,
    expected_text: str,
    dependencies: tuple[str, ...],
    kind: str,
    active_zone: str,
    event: str | None,
    template_id: str,
    effect_op: str,
    marker_field: str,
    mechanics: tuple[str, ...],
    reason: str,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    expected_norm = " ".join(expected_text.split()).casefold()
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != face_name or len(nodes) != expected_node_count:
            updated.append(face)
            continue
        if _norm(material_line_for, nodes[target_index].text) != expected_norm:
            updated.append(face)
            continue
        if any(n.residual_ids for idx, n in enumerate(nodes) if idx != target_index):
            updated.append(face)
            continue

        residuals: list[Any] = []
        wired = _wire_node(
            face=face,
            node=nodes[target_index],
            residuals=residuals,
            dependencies=dependencies,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind=kind,
            active_zone=active_zone,
            event=event,
            template_id=template_id,
            effect_op=effect_op,
            marker_field=marker_field,
            mechanics=mechanics,
            reason=reason,
        )
        nodes[target_index] = wired
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(nodes),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


# ---------------------------------------------------------------------------
# Face handler compile functions
# ---------------------------------------------------------------------------


def compile_graha_tia_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _compile_single_residual_face(
        faces,
        face_name=GRAHA_TIA_NAME,
        expected_node_count=2,
        target_index=1,
        expected_text=GRAHA_TIA_TRIGGER_TEXT,
        dependencies=GRAHA_TIA_DEPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="spell.cast",
        template_id="p2-graha-tia-noncreature-hero-v1",
        effect_op="graha_tia_noncreature_cast_hero",
        marker_field="p2_graha_tia_version",
        mechanics=(
            "cr-111-tokens",
            "cr-202-mana-cost-and-color",
            "cr-603-handling-triggered-abilities",
            "p2-lifelink-curses",
        ),
        reason=(
            "G'raha Tia, Scion Reborn requires noncreature cast trigger with optional "
            "pay-X-life Hero token creation and once-per-turn gate."
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_krile_baldesion_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _compile_single_residual_face(
        faces,
        face_name=KRILE_NAME,
        expected_node_count=2,
        target_index=1,
        expected_text=KRILE_TRIGGER_TEXT,
        dependencies=KRILE_DEPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="spell.cast",
        template_id="p2-krile-baldesion-graveyard-return-v1",
        effect_op="krile_baldesion_graveyard_return",
        marker_field="p2_krile_baldesion_version",
        mechanics=(
            "cr-202-mana-cost-and-color",
            "cr-603-handling-triggered-abilities",
            "p2-lifelink-curses",
        ),
        reason=(
            "Krile Baldesion requires noncreature cast trigger returning a graveyard "
            "creature card with matching mana value and once-per-turn gate."
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_mog_moogle_warrior_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _compile_single_residual_face(
        faces,
        face_name=MOG_NAME,
        expected_node_count=2,
        target_index=1,
        expected_text=MOG_TRIGGER_TEXT,
        dependencies=MOG_DEPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="step.end",
        template_id="p2-mog-moogle-warrior-dance-v1",
        effect_op="mog_moogle_warrior_dance",
        marker_field="p2_mog_moogle_warrior_version",
        mechanics=(
            "cr-111-tokens",
            "cr-603-handling-triggered-abilities",
            "lifelink",
            "p2-lifelink-curses",
        ),
        reason=(
            "Mog, Moogle Warrior requires end-step Dance discard/draw trigger with "
            "boolean creature Moogle token creation followed by noncreature +1/+1 counters."
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_curse_of_vitality_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _compile_single_residual_face(
        faces,
        face_name=CURSE_OF_VITALITY_NAME,
        expected_node_count=2,
        target_index=1,
        expected_text=CURSE_OF_VITALITY_TRIGGER_TEXT,
        dependencies=CURSE_OF_VITALITY_DEPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="player.attacked",
        template_id="p2-curse-of-vitality-attack-life-v1",
        effect_op="curse_of_vitality_attack_life",
        marker_field="p2_curse_of_vitality_version",
        mechanics=(
            "cr-119-life",
            "cr-603-handling-triggered-abilities",
            "p2-lifelink-curses",
        ),
        reason=(
            "Curse of Vitality requires direct-attack trigger on enchanted player "
            "granting 2 life to controller and each attacking opponent."
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_archnemesis_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    attack_norm = " ".join(ARCHNEMESIS_ATTACK_TEXT.split()).casefold()
    reattach_norm = " ".join(ARCHNEMESIS_REATTACH_TEXT.split()).casefold()
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != ARCHNEMESIS_NAME or len(nodes) != 3:
            updated.append(face)
            continue
        if (
            _norm(material_line_for, nodes[1].text) != attack_norm
            or _norm(material_line_for, nodes[2].text) != reattach_norm
            or nodes[0].residual_ids
        ):
            updated.append(face)
            continue

        residuals: list[Any] = []
        attack_node = _wire_node(
            face=face,
            node=nodes[1],
            residuals=residuals,
            dependencies=ARCHNEMESIS_ATTACK_DEPS,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="triggered_ability",
            active_zone="battlefield",
            event="player.attacked",
            template_id="p2-archnemesis-attack-drain-draw-v1",
            effect_op="archnemesis_attack_drain_draw",
            marker_field="p2_archnemesis_attack_version",
            mechanics=(
                "cr-119-life",
                "cr-603-handling-triggered-abilities",
                "p2-lifelink-curses",
            ),
            reason=(
                "Archnemesis requires enchanted-opponent attack trigger causing "
                "loss of 2 life, draw a card, and gain 2 life."
            ),
        )
        reattach_node = _wire_node(
            face=face,
            node=nodes[2],
            residuals=residuals,
            dependencies=ARCHNEMESIS_REATTACH_DEPS,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="triggered_ability",
            active_zone="battlefield",
            event="player.attacked",
            template_id="p2-archnemesis-reattach-attacker-v1",
            effect_op="archnemesis_reattach_attacker",
            marker_field="p2_archnemesis_reattach_version",
            mechanics=(
                "cr-303-enchantments",
                "cr-603-handling-triggered-abilities",
                "p2-lifelink-curses",
            ),
            reason=(
                "Archnemesis requires attacked-player trigger permitting optional "
                "reattachment of this Aura to the attacking opponent."
            ),
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], attack_node, reattach_node),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_become_the_pilot_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _compile_single_residual_face(
        faces,
        face_name=BECOME_THE_PILOT_NAME,
        expected_node_count=3,
        target_index=2,
        expected_text=BECOME_THE_PILOT_STATIC_TEXT,
        dependencies=BECOME_THE_PILOT_DEPS,
        kind="static_ability",
        active_zone="battlefield",
        event=None,
        template_id="p2-become-the-pilot-pump-evasion-v1",
        effect_op="become_the_pilot_pump_evasion",
        marker_field="p2_become_the_pilot_version",
        mechanics=(
            "cr-303-enchantments",
            "cr-509-declare-blockers-step",
            "p2-lifelink-curses",
        ),
        reason=(
            "Become the Pilot requires Aura static +2/+2 and conditional unblockability "
            "unless attacking its owner or a planeswalker/battle its owner controls."
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({GRAHA_TIA_NAME}),
        compile_fn=compile_graha_tia_faces,
        required_capabilities=GRAHA_TIA_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({KRILE_NAME}),
        compile_fn=compile_krile_baldesion_faces,
        required_capabilities=KRILE_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({MOG_NAME}),
        compile_fn=compile_mog_moogle_warrior_faces,
        required_capabilities=MOG_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({CURSE_OF_VITALITY_NAME}),
        compile_fn=compile_curse_of_vitality_faces,
        required_capabilities=CURSE_OF_VITALITY_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({ARCHNEMESIS_NAME}),
        compile_fn=compile_archnemesis_faces,
        required_capabilities=tuple(sorted(set(ARCHNEMESIS_ATTACK_DEPS) | set(ARCHNEMESIS_REATTACH_DEPS))),
    ),
    P2FaceHandler(
        face_names=frozenset({BECOME_THE_PILOT_NAME}),
        compile_fn=compile_become_the_pilot_faces,
        required_capabilities=BECOME_THE_PILOT_DEPS,
    ),
)

__all__ = [
    "ARCHNEMESIS_ATTACK_DEPS",
    "ARCHNEMESIS_REATTACH_DEPS",
    "BECOME_THE_PILOT_DEPS",
    "CURSE_OF_VITALITY_DEPS",
    "GRAHA_TIA_DEPS",
    "KRILE_DEPS",
    "MOG_DEPS",
    "P2_FACE_HANDLERS",
    "compile_archnemesis_faces",
    "compile_become_the_pilot_faces",
    "compile_curse_of_vitality_faces",
    "compile_graha_tia_faces",
    "compile_krile_baldesion_faces",
    "compile_mog_moogle_warrior_faces",
]
