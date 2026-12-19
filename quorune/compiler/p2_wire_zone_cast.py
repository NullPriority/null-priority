"""P2 auto-discovered face compiler handlers for ``quorune/rules/p2_zone_cast.py``.

Wires the four ``p2-zone-cast`` cards to ``status="exact"`` with fail-closed
``explicit_capabilities_gate`` checks while leaving every already-exact
``fixed-public-cast-lifecycle-v1`` node untouched:

1. Flamerush Rider — Attack copy-token trigger (wired) + Dash {2}{R}{R} (kept exact)
2. Phthisis — Destroy + power+toughness life loss (wired) + Suspend 5—{1}{B} (kept exact)
3. Transpose — Loot/lose 1 + hand-cast Wizard token (wired) + Rebound (kept exact)
4. Ultimate Magic: Meteor — 7 dmg + exile-cast artifact/land destroy (wired) + Foretell {5}{R} (kept exact)
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ..rules.p2_zone_cast import (
    FLAMERUSH_RIDER_NAME,
    P2_ZONE_CAST_CAPABILITIES,
    PHTHISIS_NAME,
    TRANSPOSE_NAME,
    ULTIMATE_MAGIC_METEOR_NAME,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

CAPABILITY_FLAMERUSH_COPY_ATTACK = "trigger.attack.copy_attacking_creature_exile_eoc"
CAPABILITY_PHTHISIS_DESTROY_PT_LOSS = (
    "spell.destroy.target_creature_controller_loses_power_plus_toughness"
)
CAPABILITY_TRANSPOSE_LOOT_WIZARD = (
    "spell.loot_lose_life.hand_cast_wizard_noncreature_ping_token"
)
CAPABILITY_METEOR_DAMAGE_EXILE_DESTROY = (
    "spell.damage.each_creature_exile_cast_destroy_opponent_artifact_or_land"
)

FLAMERUSH_RIDER_DEPS = (
    CAPABILITY_FLAMERUSH_COPY_ATTACK,
    *P2_ZONE_CAST_CAPABILITIES,
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
PHTHISIS_DEPS = (
    CAPABILITY_PHTHISIS_DESTROY_PT_LOSS,
    *P2_ZONE_CAST_CAPABILITIES,
)
TRANSPOSE_DEPS = (
    CAPABILITY_TRANSPOSE_LOOT_WIZARD,
    *P2_ZONE_CAST_CAPABILITIES,
)
ULTIMATE_MAGIC_METEOR_DEPS = (
    CAPABILITY_METEOR_DAMAGE_EXILE_DESTROY,
    *P2_ZONE_CAST_CAPABILITIES,
)

_FLAMERUSH_LINE = (
    "Whenever this creature attacks, create a token that's a copy of another target "
    "attacking creature and that's tapped and attacking. Exile the token at end of combat."
)
_PHTHISIS_LINE = (
    "Destroy target creature. Its controller loses life equal to its power plus its toughness."
)
_TRANSPOSE_LINE = (
    "Draw a card, then discard a card. You lose 1 life. If this spell was cast from your "
    'hand, create a 0/1 black Wizard creature token with "Whenever you cast a noncreature '
    'spell, this token deals 1 damage to each opponent."'
)
_METEOR_LINE = (
    "Ultimate Magic: Meteor deals 7 damage to each creature. If this spell was cast from "
    "exile, for each opponent, choose an artifact or land that player controls. Destroy "
    "the chosen permanents."
)


@dataclass(frozen=True, slots=True)
class _ZoneCastNodeSpec:
    kind: str
    active_zone: str
    event: str | None
    template_id: str
    effect: dict[str, Any]
    mechanics: tuple[str, ...]
    dependencies: tuple[str, ...]
    reason: str
    expected_text: str
    event_condition: dict[str, Any] | None = None


def _norm(text: str) -> str:
    return " ".join(text.split()).casefold()


def _rewrite_first_node(
    faces: Sequence[OracleFaceIR],
    *,
    face_name: str,
    spec: _ZoneCastNodeSpec,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != face_name or len(nodes) != 2:
            updated.append(face)
            continue
        # Keep already-exact fixed-public-cast-lifecycle-v1 node untouched; abort if blocked.
        if nodes[1].residual_ids or not nodes[1].exact:
            updated.append(face)
            continue
        node0 = nodes[0]
        if _norm(material_line_for(node0.text)) != _norm(spec.expected_text):
            updated.append(face)
            continue

        gate = explicit_capabilities_gate(
            spec.dependencies,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        span = SourceSpan(node0.span.start, node0.span.end, node0.span.line)
        text = face.oracle_text[span.start:span.end]
        residuals: list[Any] = []
        blocked = (
            (
                append_residual(
                    residuals,
                    kind="dependency_contract",
                    text=text,
                    span=span,
                    reason=spec.reason,
                    blockers=gate.blockers,
                ),
            )
            if gate.blockers
            else ()
        )
        wired_node = OracleNode(
            node_id=node0.node_id,
            kind=spec.kind,
            text=text,
            span=span,
            active_zone=spec.active_zone,
            event=spec.event,
            event_condition=spec.event_condition,
            # Dedicated card-family effect lowering; not a generic SemanticProgram op.
            lowerable=False,
            exact=not blocked,
            template_id=spec.template_id,
            effects=(dict(spec.effect),),
            mechanics=spec.mechanics,
            residual_ids=blocked,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(wired_node, nodes[1]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_flamerush_rider_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _ZoneCastNodeSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.attacks",
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        template_id="p2-flamerush-rider-attack-copy-v1",
        effect={"op": "p2_flamerush_attack_copy", "p2_zone_cast_version": 1},
        mechanics=(
            "p2-zone-cast",
            "cr-508-4-put-onto-battlefield-attacking",
            "cr-603-handling-triggered-abilities",
            "cr-707-2-copying-objects",
        ),
        dependencies=FLAMERUSH_RIDER_DEPS,
        reason=(
            "Flamerush Rider requires an attack-triggered tapped-and-attacking copy token "
            "of another target attacking creature with end-of-combat exile cleanup."
        ),
        expected_text=_FLAMERUSH_LINE,
    )
    return _rewrite_first_node(
        faces,
        face_name=FLAMERUSH_RIDER_NAME,
        spec=spec,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_phthisis_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _ZoneCastNodeSpec(
        kind="spell_ability",
        active_zone="stack",
        event=None,
        template_id="p2-phthisis-destroy-pt-loss-v1",
        effect={"op": "p2_phthisis_destroy_and_lose_life", "p2_zone_cast_version": 1},
        mechanics=(
            "p2-zone-cast",
            "cr-107-1b-negative-numbers",
            "cr-701-8-destroy",
        ),
        dependencies=PHTHISIS_DEPS,
        reason=(
            "Phthisis requires destroying a target creature and causing its controller to "
            "lose max(0, power + toughness) life even when not destroyed."
        ),
        expected_text=_PHTHISIS_LINE,
    )
    return _rewrite_first_node(
        faces,
        face_name=PHTHISIS_NAME,
        spec=spec,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_transpose_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _ZoneCastNodeSpec(
        kind="spell_ability",
        active_zone="stack",
        event=None,
        template_id="p2-transpose-loot-wizard-token-v1",
        effect={"op": "p2_transpose_loot_and_wizard", "p2_zone_cast_version": 1},
        mechanics=(
            "p2-zone-cast",
            "cr-702-88-rebound",
        ),
        dependencies=TRANSPOSE_DEPS,
        reason=(
            "Transpose requires draw/discard/lose 1 life plus a hand-cast-only 0/1 black "
            "Wizard token that deals 1 damage to each opponent on noncreature spells."
        ),
        expected_text=_TRANSPOSE_LINE,
    )
    return _rewrite_first_node(
        faces,
        face_name=TRANSPOSE_NAME,
        spec=spec,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_ultimate_magic_meteor_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _ZoneCastNodeSpec(
        kind="spell_ability",
        active_zone="stack",
        event=None,
        template_id="p2-ultimate-magic-meteor-v1",
        effect={"op": "p2_ultimate_magic_meteor", "p2_zone_cast_version": 1},
        mechanics=(
            "p2-zone-cast",
            "cr-702-143-foretell",
            "cr-701-8-destroy",
        ),
        dependencies=ULTIMATE_MAGIC_METEOR_DEPS,
        reason=(
            "Ultimate Magic: Meteor requires 7 damage to each creature and, when cast from "
            "exile, destroying one chosen artifact or land controlled by each opponent."
        ),
        expected_text=_METEOR_LINE,
    )
    return _rewrite_first_node(
        faces,
        face_name=ULTIMATE_MAGIC_METEOR_NAME,
        spec=spec,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        frozenset({FLAMERUSH_RIDER_NAME}),
        compile_flamerush_rider_faces,
        required_capabilities=FLAMERUSH_RIDER_DEPS,
    ),
    P2FaceHandler(
        frozenset({PHTHISIS_NAME}),
        compile_phthisis_faces,
        required_capabilities=PHTHISIS_DEPS,
    ),
    P2FaceHandler(
        frozenset({TRANSPOSE_NAME}),
        compile_transpose_faces,
        required_capabilities=TRANSPOSE_DEPS,
    ),
    P2FaceHandler(
        frozenset({ULTIMATE_MAGIC_METEOR_NAME}),
        compile_ultimate_magic_meteor_faces,
        required_capabilities=ULTIMATE_MAGIC_METEOR_DEPS,
    ),
)

__all__ = [
    "CAPABILITY_FLAMERUSH_COPY_ATTACK",
    "CAPABILITY_PHTHISIS_DESTROY_PT_LOSS",
    "CAPABILITY_TRANSPOSE_LOOT_WIZARD",
    "CAPABILITY_METEOR_DAMAGE_EXILE_DESTROY",
    "FLAMERUSH_RIDER_DEPS",
    "PHTHISIS_DEPS",
    "TRANSPOSE_DEPS",
    "ULTIMATE_MAGIC_METEOR_DEPS",
    "P2_FACE_HANDLERS",
    "compile_flamerush_rider_faces",
    "compile_phthisis_faces",
    "compile_transpose_faces",
    "compile_ultimate_magic_meteor_faces",
]
