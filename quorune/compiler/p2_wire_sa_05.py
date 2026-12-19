"""P2 auto-discovered face compiler handlers for ``quorune/rules/p2_sa_05.py``.

Wires all 6 newest ``2026-11-13 TRC`` Commander precon cards to ``status="exact"``
under fail-closed ``explicit_capabilities_gate`` checks while leaving every
already-exact node untouched:

1. Hugh, First of Many — ``front:n1`` wired (replicate {2}{U} grant).
2. Janice Rand, Essential Aide — ``front:n1`` wired (commander ETB/attack ramp).
3. Jean-Luc Picard, Luminary — ``front:n1`` & ``front:n2`` wired (historic draw + Seek out).
4. Join the Collective — ``front:n1`` wired (destroy all creatures + Borg tokens).
5. Julian Bashir, Frontier Doctor — ``front:n1`` kept exact, ``front:n2`` wired (attack reanimate).
6. K't'inga-Class Battle Cruiser — ``front:n1`` wired (flying grant), ``front:n2``/``front:n3``/
   ``front:station-symbol-scope`` kept exact.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ..rules.p2_sa_05 import (
    HUGH_DEPS,
    HUGH_NAME,
    JANICE_RAND_DEPS,
    JANICE_RAND_NAME,
    JEAN_LUC_PICARD_NAME,
    JOIN_THE_COLLECTIVE_DEPS,
    JOIN_THE_COLLECTIVE_NAME,
    JULIAN_BASHIR_DEPS,
    JULIAN_BASHIR_NAME,
    KTINGA_DEPS,
    KTINGA_NAME,
    PICARD_HISTORIC_DEPS,
    PICARD_SEEK_OUT_DEPS,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

_HUGH_LINE = "Artifact spells you cast have replicate {2}{U}."
_JANICE_LINE = (
    "Whenever a commander you control enters or attacks, put a +1/+1 counter on it, "
    "then reveal cards from the top of your library until you reveal a land card. "
    "Put that card onto the battlefield tapped and the rest on the bottom of your "
    "library in a random order."
)
_PICARD_LINE_1 = (
    "Whenever another historic permanent you control with mana value 3 or greater enters, "
    "draw a card."
)
_PICARD_LINE_2 = (
    "Seek out — Whenever you draw your second card each turn, put a +1/+1 counter on "
    "up to one other target creature and two charge counters on up to one target Spacecraft."
)
_JOIN_LINE = (
    "Destroy all creatures. Create X 1/1 colorless Borg artifact creature tokens, "
    "where X is the number of nonartifact creatures destroyed this way."
)
_BASHIR_LINE_2 = (
    "Whenever Julian Bashir attacks, return target creature card with mana value X or less "
    "from your graveyard to the battlefield, where X is Julian Bashir's power."
)
_KTINGA_LINE_1 = (
    "Whenever this Spacecraft enters or attacks, one or two target Klingons and/or Warriors "
    "you control gain flying until end of turn."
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


def _rewrite_single_node_face(
    faces: Sequence[OracleFaceIR],
    *,
    face_name: str,
    target_index: int,
    expected_node_count: int,
    spec: _NodeSpec,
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
        # Preserve all other already-exact nodes untouched; bail if any sibling has residuals.
        if any(n.residual_ids or not n.exact for i, n in enumerate(nodes) if i != target_index):
            updated.append(face)
            continue
        target = nodes[target_index]
        if _norm(material_line_for(target.text)) != _norm(spec.expected_text):
            updated.append(face)
            continue
        residuals: list[Any] = []
        nodes[target_index] = _wire_node(
            target,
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


_HUGH_SPEC = _NodeSpec(
    kind="static_ability",
    active_zone="battlefield",
    event=None,
    template_id="sa-05-hugh-artifact-replicate-grant-v1",
    effect={"op": "grant_artifact_spells_replicate", "cost": "{2}{U}", "p2_sa_05_version": 1},
    mechanics=("sa-05-hugh-replicate", "cr-702-56-replicate", "cr-707-10-copying-spells"),
    dependencies=HUGH_DEPS,
    reason="Hugh, First of Many requires trusted replicate grant capability.",
    expected_text=_HUGH_LINE,
)

_JANICE_SPEC = _NodeSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="permanent.enters_or_attacks",
    event_condition={"field": "subject", "op": "is_commander_you_control"},
    template_id="sa-05-janice-commander-counter-land-v1",
    effect={"op": "commander_counter_and_reveal_land_tapped", "p2_sa_05_version": 1},
    mechanics=("sa-05-janice-commander-ramp", "cr-603-triggered-abilities", "cr-903-commander"),
    dependencies=JANICE_RAND_DEPS,
    reason="Janice Rand, Essential Aide requires trusted commander ETB/attack ramp capability.",
    expected_text=_JANICE_LINE,
)

_PICARD_SPEC_1 = _NodeSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="permanent.enters",
    event_condition={"field": "subject", "op": "other_historic_mv_ge_3_you_control"},
    template_id="sa-05-picard-historic-mv3-draw-v1",
    effect={"op": "draw_cards", "amount": 1, "p2_sa_05_version": 1},
    mechanics=("sa-05-picard-historic-draw", "cr-603-triggered-abilities", "cr-700-6-historic"),
    dependencies=PICARD_HISTORIC_DEPS,
    reason="Jean-Luc Picard, Luminary requires trusted historic MV>=3 ETB draw capability.",
    expected_text=_PICARD_LINE_1,
)

_PICARD_SPEC_2 = _NodeSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="player.draw_second_card",
    event_condition={"field": "player", "op": "eq", "value": "$controller"},
    template_id="sa-05-picard-seek-out-counters-v1",
    effect={"op": "seek_out_creature_and_spacecraft_counters", "p2_sa_05_version": 1},
    mechanics=("sa-05-picard-seek-out", "cr-603-triggered-abilities", "cr-122-counters"),
    dependencies=PICARD_SEEK_OUT_DEPS,
    reason="Jean-Luc Picard, Luminary requires trusted Seek out counter placement capability.",
    expected_text=_PICARD_LINE_2,
)

_JOIN_SPEC = _NodeSpec(
    kind="spell_ability",
    active_zone="stack",
    event=None,
    template_id="sa-05-join-collective-sweep-v1",
    effect={"op": "destroy_all_creatures_and_create_borg_tokens", "p2_sa_05_version": 1},
    mechanics=("sa-05-join-collective", "cr-701-7-destroy", "cr-111-tokens"),
    dependencies=JOIN_THE_COLLECTIVE_DEPS,
    reason="Join the Collective requires trusted sweep-and-Borg-token capability.",
    expected_text=_JOIN_LINE,
)

_BASHIR_SPEC_2 = _NodeSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="creature.attacks",
    event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
    template_id="sa-05-bashir-attack-reanimate-mv-power-v1",
    effect={"op": "reanimate_creature_mv_le_source_power", "p2_sa_05_version": 1},
    mechanics=("sa-05-bashir-reanimate", "cr-603-triggered-abilities", "cr-400-7-lki"),
    dependencies=JULIAN_BASHIR_DEPS,
    reason="Julian Bashir, Frontier Doctor requires trusted attack reanimate MV<=power capability.",
    expected_text=_BASHIR_LINE_2,
)

_KTINGA_SPEC_1 = _NodeSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="permanent.enters_or_attacks",
    event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
    template_id="sa-05-ktinga-flying-grant-v1",
    effect={"op": "grant_klingon_or_warrior_flying_eot", "p2_sa_05_version": 1},
    mechanics=("sa-05-ktinga-flying", "cr-702-9-flying", "cr-702-184-station"),
    dependencies=KTINGA_DEPS,
    reason="K't'inga-Class Battle Cruiser requires trusted flying-grant trigger capability.",
    expected_text=_KTINGA_LINE_1,
)


def compile_hugh_first_of_many_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Hugh, First of Many under strict capability gating."""
    return _rewrite_single_node_face(
        faces,
        face_name=HUGH_NAME,
        target_index=0,
        expected_node_count=1,
        spec=_HUGH_SPEC,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_janice_rand_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Janice Rand, Essential Aide under strict capability gating."""
    return _rewrite_single_node_face(
        faces,
        face_name=JANICE_RAND_NAME,
        target_index=0,
        expected_node_count=1,
        spec=_JANICE_SPEC,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_jean_luc_picard_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower both triggered abilities of Jean-Luc Picard, Luminary under strict gating."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != JEAN_LUC_PICARD_NAME or len(nodes) != 2:
            updated.append(face)
            continue
        if (
            _norm(material_line_for(nodes[0].text)) != _norm(_PICARD_SPEC_1.expected_text)
            or _norm(material_line_for(nodes[1].text)) != _norm(_PICARD_SPEC_2.expected_text)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        new_n0 = _wire_node(
            nodes[0],
            face=face,
            spec=_PICARD_SPEC_1,
            residuals=residuals,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        new_n1 = _wire_node(
            nodes[1],
            face=face,
            spec=_PICARD_SPEC_2,
            residuals=residuals,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(new_n0, new_n1),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_join_the_collective_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Join the Collective under strict capability gating."""
    return _rewrite_single_node_face(
        faces,
        face_name=JOIN_THE_COLLECTIVE_NAME,
        target_index=0,
        expected_node_count=1,
        spec=_JOIN_SPEC,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_julian_bashir_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Julian Bashir's attack trigger while keeping his Seek out node exact."""
    return _rewrite_single_node_face(
        faces,
        face_name=JULIAN_BASHIR_NAME,
        target_index=1,
        expected_node_count=2,
        spec=_BASHIR_SPEC_2,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_ktinga_class_battle_cruiser_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower K't'inga-Class Battle Cruiser's trigger while keeping its 3 station nodes exact."""
    return _rewrite_single_node_face(
        faces,
        face_name=KTINGA_NAME,
        target_index=0,
        expected_node_count=4,
        spec=_KTINGA_SPEC_1,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({HUGH_NAME}),
        compile_fn=compile_hugh_first_of_many_faces,
        required_capabilities=HUGH_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({JANICE_RAND_NAME}),
        compile_fn=compile_janice_rand_faces,
        required_capabilities=JANICE_RAND_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({JEAN_LUC_PICARD_NAME}),
        compile_fn=compile_jean_luc_picard_faces,
        required_capabilities=tuple(dict.fromkeys((*PICARD_HISTORIC_DEPS, *PICARD_SEEK_OUT_DEPS))),
    ),
    P2FaceHandler(
        face_names=frozenset({JOIN_THE_COLLECTIVE_NAME}),
        compile_fn=compile_join_the_collective_faces,
        required_capabilities=JOIN_THE_COLLECTIVE_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({JULIAN_BASHIR_NAME}),
        compile_fn=compile_julian_bashir_faces,
        required_capabilities=JULIAN_BASHIR_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({KTINGA_NAME}),
        compile_fn=compile_ktinga_class_battle_cruiser_faces,
        required_capabilities=KTINGA_DEPS,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "compile_hugh_first_of_many_faces",
    "compile_janice_rand_faces",
    "compile_jean_luc_picard_faces",
    "compile_join_the_collective_faces",
    "compile_julian_bashir_faces",
    "compile_ktinga_class_battle_cruiser_faces",
]
