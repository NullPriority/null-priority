"""P2 auto-discovered face compiler handlers for ``quorune/rules/p2_sa_61.py``.

Wires the 5 non-exact cards among the 6 newest Commander precon cards in ``sa-61``
to ``status="exact"`` under fail-closed ``explicit_capabilities_gate`` checks while
preserving every already-exact node untouched:

1. Ms. Bumbleflower — ``front:n1`` (Vigilance) kept exact, ``front:n2`` wired.
2. Octomancer — ALREADY ``exact`` in baseline IR (skipped, not registered).
3. Pyreswipe Hawk — ``front:n1`` (Flying, haste) & ``front:n2`` (attack pump) kept exact,
   ``front:n3`` (expend 6 gain control) wired.
4. Rapid Augmenter — ``front:n1`` (Haste) kept exact, ``front:n2`` & ``front:n3`` wired.
5. Skyfisher Spider — ``front:n1`` (Reach) & ``front:n2`` (reflexive ETB sac/destroy) kept
   exact, ``front:n3`` (dies optional lifegain + exile self) wired.
6. Sword of the Squeak — ``front:n1`` (base P/T 1 static pump) wired, ``front:n2`` (tribal
   ETB attach) & ``front:n3`` (Equip {2}) kept exact.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ..rules.p2_sa_61 import (
    MS_BUMBLEFLOWER_DEPS,
    MS_BUMBLEFLOWER_NAME,
    PYRESWIPE_HAWK_DEPS,
    PYRESWIPE_HAWK_NAME,
    RAPID_AUGMENTER_BASE_POWER_DEPS,
    RAPID_AUGMENTER_NAME,
    RAPID_AUGMENTER_UNCAST_DEPS,
    SKYFISHER_SPIDER_DEPS,
    SKYFISHER_SPIDER_NAME,
    SWORD_OF_THE_SQUEAK_DEPS,
    SWORD_OF_THE_SQUEAK_NAME,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

_BUMBLEFLOWER_LINE_2 = (
    "Whenever you cast a spell, target opponent draws a card. Put a +1/+1 counter on "
    "target creature. It gains flying until end of turn. If this is the second time this "
    "ability has resolved this turn, you draw two cards."
)
_PYRESWIPE_LINE_3 = (
    "Whenever you expend 6, gain control of up to one target artifact for as long as you "
    "control this creature."
)
_RAPID_LINE_2 = (
    "Whenever another creature you control with base power 1 enters, it gains haste until "
    "end of turn."
)
_RAPID_LINE_3 = (
    "Whenever another creature you control enters, if it wasn't cast, put a +1/+1 counter "
    "on this creature and this creature can't be blocked this turn."
)
_SKYFISHER_LINE_3 = (
    "When this creature dies, you may gain 1 life for each creature card in your graveyard. "
    "If you do, exile this card from your graveyard."
)
_SWORD_LINE_1 = (
    "Equipped creature gets +1/+1 for each creature you control with base power or "
    "toughness 1."
)


@dataclass(frozen=True, slots=True)
class _NodeSpec:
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


def _wire_node(
    node: OracleNode,
    *,
    face: OracleFaceIR,
    spec: _NodeSpec,
    residuals: list[Any],
    capability_registry: Any,
    capability_profile: str,
) -> OracleNode:
    gate = explicit_capabilities_gate(
        spec.dependencies,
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
                reason=spec.reason,
                blockers=gate.blockers,
            ),
        )
        if gate.blockers
        else ()
    )
    return OracleNode(
        node_id=node.node_id,
        kind=spec.kind,
        text=text,
        span=span,
        active_zone=spec.active_zone,
        event=spec.event,
        event_condition=spec.event_condition,
        lowerable=False,
        exact=not blocked,
        template_id=spec.template_id,
        effects=(spec.effect,),
        mechanics=spec.mechanics,
        residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def _rewrite_nodes_face(
    faces: Sequence[OracleFaceIR],
    *,
    face_name: str,
    expected_node_count: int,
    node_specs: dict[int, _NodeSpec],
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != face_name or len(nodes) != expected_node_count:
            updated.append(face)
            continue
        # Preserve all non-target already-exact nodes untouched; bail if any sibling has residuals.
        if any(
            n.residual_ids or not n.exact
            for i, n in enumerate(nodes)
            if i not in node_specs
        ):
            updated.append(face)
            continue
        if any(
            _norm(material_line_for(nodes[i].text)) != _norm(spec.expected_text)
            for i, spec in node_specs.items()
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        for idx, spec in node_specs.items():
            nodes[idx] = _wire_node(
                nodes[idx],
                face=face,
                spec=spec,
                residuals=residuals,
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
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


_BUMBLEFLOWER_SPEC_2 = _NodeSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="spell.cast",
    template_id="sa-61-ms-bumbleflower-spell-cast-v1",
    effect={
        "op": "ms_bumbleflower_spell_cast_trigger",
        "opponent_draws": 1,
        "plus_one_counters": 1,
        "granted_keyword_eot": "flying",
        "second_resolution_controller_draws": 2,
        "p2_sa_61_version": 1,
    },
    mechanics=(
        "sa-61-ms-bumbleflower",
        "cr-603-2-triggered-ability",
        "cr-121-1-draw-card",
        "cr-122-1a-plus-one-counter",
        "cr-702-9a-flying",
    ),
    dependencies=MS_BUMBLEFLOWER_DEPS,
    reason="Ms. Bumbleflower spell-cast trigger requires trusted capability.",
    expected_text=_BUMBLEFLOWER_LINE_2,
    event_condition={"actor": "controller", "event": "spell_cast"},
)

_PYRESWIPE_SPEC_3 = _NodeSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="spell.mana_paid",
    template_id="sa-61-pyreswipe-hawk-expend-6-v1",
    effect={
        "op": "expend_n_gain_control_artifact",
        "expend_threshold": 6,
        "max_targets": 1,
        "target_type": "artifact",
        "duration": "while_source_controlled",
        "p2_sa_61_version": 1,
    },
    mechanics=(
        "sa-61-pyreswipe-hawk-expend-6",
        "cr-700-14-expend",
        "cr-611-2b-continuous-duration",
    ),
    dependencies=PYRESWIPE_HAWK_DEPS,
    reason="Pyreswipe Hawk expend 6 trigger requires trusted capability.",
    expected_text=_PYRESWIPE_LINE_3,
    event_condition={"actor": "controller", "event": "expend", "threshold": 6},
)

_RAPID_SPEC_2 = _NodeSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="permanent.enter",
    template_id="sa-61-rapid-augmenter-base-power-1-haste-v1",
    effect={
        "op": "other_base_power_1_etb_gain_haste_eot",
        "base_power": 1,
        "granted_keyword_eot": "haste",
        "p2_sa_61_version": 1,
    },
    mechanics=(
        "sa-61-rapid-augmenter-base-power-1",
        "cr-208-1-power-toughness",
        "cr-702-10a-haste",
    ),
    dependencies=RAPID_AUGMENTER_BASE_POWER_DEPS,
    reason="Rapid Augmenter base-power-1 ETB haste trigger requires trusted capability.",
    expected_text=_RAPID_LINE_2,
    event_condition={"subject": "other_controlled_creature", "base_power": 1},
)

_RAPID_SPEC_3 = _NodeSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="permanent.enter",
    template_id="sa-61-rapid-augmenter-uncast-etb-v1",
    effect={
        "op": "other_uncast_creature_etb_counter_unblockable_eot",
        "plus_one_counters_on_source": 1,
        "unblockable_eot": True,
        "p2_sa_61_version": 1,
    },
    mechanics=(
        "sa-61-rapid-augmenter-uncast-etb",
        "cr-603-4-intervening-if",
        "cr-509-1b-cant-be-blocked",
    ),
    dependencies=RAPID_AUGMENTER_UNCAST_DEPS,
    reason="Rapid Augmenter non-cast ETB trigger requires trusted capability.",
    expected_text=_RAPID_LINE_3,
    event_condition={"subject": "other_controlled_creature", "was_cast": False},
)

_SKYFISHER_SPEC_3 = _NodeSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="creature.dies.self",
    template_id="sa-61-skyfisher-spider-dies-lifegain-exile-v1",
    effect={
        "op": "optional_gain_life_per_gy_creature_and_exile_self",
        "count_zone": "controller_graveyard",
        "count_type": "creature",
        "optional": True,
        "exile_source_from_graveyard": True,
        "p2_sa_61_version": 1,
    },
    mechanics=(
        "sa-61-skyfisher-spider-dies",
        "cr-603-6c-leaves-battlefield-trigger",
        "cr-119-3-gain-life",
    ),
    dependencies=SKYFISHER_SPIDER_DEPS,
    reason="Skyfisher Spider dies trigger requires trusted capability.",
    expected_text=_SKYFISHER_LINE_3,
    event_condition={"subject": "self", "event": "dies"},
)

_SWORD_SPEC_1 = _NodeSpec(
    kind="static_ability",
    active_zone="battlefield",
    event="continuous",
    template_id="sa-61-sword-of-the-squeak-static-pump-v1",
    effect={
        "op": "equipped_creature_pump_per_base_pt_1_creature",
        "power_per_match": 1,
        "toughness_per_match": 1,
        "base_pt_value": 1,
        "p2_sa_61_version": 1,
    },
    mechanics=(
        "sa-61-sword-of-the-squeak-static",
        "cr-301-5-equipment",
        "cr-613-4c-pt-modifying-effects",
        "cr-208-1-power-toughness",
    ),
    dependencies=SWORD_OF_THE_SQUEAK_DEPS,
    reason="Sword of the Squeak static pump requires trusted capability.",
    expected_text=_SWORD_LINE_1,
)


def compile_ms_bumbleflower_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Ms. Bumbleflower ``front:n2`` while keeping ``front:n1`` exact."""
    return _rewrite_nodes_face(
        faces,
        face_name=MS_BUMBLEFLOWER_NAME,
        expected_node_count=2,
        node_specs={1: _BUMBLEFLOWER_SPEC_2},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_pyreswipe_hawk_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Pyreswipe Hawk ``front:n3`` while keeping ``front:n1`` and ``front:n2`` exact."""
    return _rewrite_nodes_face(
        faces,
        face_name=PYRESWIPE_HAWK_NAME,
        expected_node_count=3,
        node_specs={2: _PYRESWIPE_SPEC_3},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_rapid_augmenter_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Rapid Augmenter ``front:n2`` & ``front:n3`` while keeping ``front:n1`` exact."""
    return _rewrite_nodes_face(
        faces,
        face_name=RAPID_AUGMENTER_NAME,
        expected_node_count=3,
        node_specs={1: _RAPID_SPEC_2, 2: _RAPID_SPEC_3},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_skyfisher_spider_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Skyfisher Spider ``front:n3`` while keeping ``front:n1`` and ``front:n2`` exact."""
    return _rewrite_nodes_face(
        faces,
        face_name=SKYFISHER_SPIDER_NAME,
        expected_node_count=3,
        node_specs={2: _SKYFISHER_SPEC_3},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_sword_of_the_squeak_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Sword of the Squeak ``front:n1`` while keeping ``front:n2`` and ``front:n3`` exact."""
    return _rewrite_nodes_face(
        faces,
        face_name=SWORD_OF_THE_SQUEAK_NAME,
        expected_node_count=3,
        node_specs={0: _SWORD_SPEC_1},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({MS_BUMBLEFLOWER_NAME}),
        compile_fn=compile_ms_bumbleflower_faces,
        required_capabilities=MS_BUMBLEFLOWER_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({PYRESWIPE_HAWK_NAME}),
        compile_fn=compile_pyreswipe_hawk_faces,
        required_capabilities=PYRESWIPE_HAWK_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({RAPID_AUGMENTER_NAME}),
        compile_fn=compile_rapid_augmenter_faces,
        required_capabilities=tuple(
            dict.fromkeys((*RAPID_AUGMENTER_BASE_POWER_DEPS, *RAPID_AUGMENTER_UNCAST_DEPS))
        ),
    ),
    P2FaceHandler(
        face_names=frozenset({SKYFISHER_SPIDER_NAME}),
        compile_fn=compile_skyfisher_spider_faces,
        required_capabilities=SKYFISHER_SPIDER_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({SWORD_OF_THE_SQUEAK_NAME}),
        compile_fn=compile_sword_of_the_squeak_faces,
        required_capabilities=SWORD_OF_THE_SQUEAK_DEPS,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "compile_ms_bumbleflower_faces",
    "compile_pyreswipe_hawk_faces",
    "compile_rapid_augmenter_faces",
    "compile_skyfisher_spider_faces",
    "compile_sword_of_the_squeak_faces",
]
