"""P2 auto-discovered face compiler handlers for ``quorune/rules/p2_sa_57.py``.

Wires all 6 newest Commander precon cards to ``status="exact"`` under fail-closed
``explicit_capabilities_gate`` checks while leaving every already-exact node and
face untouched:

1. Kianne, Corrupted Memory — ``front:n1`` & ``front:n2`` wired; ``front:n3`` kept exact.
2. Polluted Cistern // Dim Oubliette — ``Polluted Cistern:n1`` wired; ``Dim Oubliette`` kept exact.
3. Rendmaw, Creaking Nest — ``front:n2`` wired; ``front:n1`` (reach, menace) kept exact.
4. Sadistic Shell Game — ``front:n1`` wired.
5. Shriekwood Devourer — ``front:n2`` wired; ``front:n1`` (trample) kept exact.
6. Star Athlete — ``front:n2`` wired; ``front:n1`` (menace) & ``front:n3`` (blitz) kept exact.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ..rules.p2_sa_57 import (
    KIANNE_EVEN_DEPS,
    KIANNE_NAME,
    KIANNE_ODD_DEPS,
    POLLUTED_CISTERN_DEPS,
    POLLUTED_CISTERN_FACE_NAME,
    RENDMAW_DEPS,
    RENDMAW_NAME,
    SADISTIC_SHELL_GAME_DEPS,
    SADISTIC_SHELL_GAME_NAME,
    SHRIEKWOOD_DEVOURER_DEPS,
    SHRIEKWOOD_DEVOURER_NAME,
    STAR_ATHLETE_DEPS,
    STAR_ATHLETE_NAME,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

_KIANNE_LINE_1 = (
    "As long as Kianne's power is even, you may cast noncreature spells as though they had flash."
)
_KIANNE_LINE_2 = (
    "As long as Kianne's power is odd, you may cast creature spells as though they had flash."
)
_POLLUTED_CISTERN_LINE = (
    "Whenever one or more cards are put into your graveyard from your library, "
    "each opponent loses 1 life for each card type among those cards."
)
_RENDMAW_LINE_2 = (
    "When Rendmaw enters and whenever you play a card with two or more card types, "
    "each player creates a tapped 2/2 black Bird creature token with flying. "
    "The tokens are goaded for the rest of the game."
)
_SADISTIC_SHELL_GAME_LINE = (
    "Starting with the next opponent in turn order, each player chooses a creature "
    "you don't control. Destroy the chosen creatures."
)
_SHRIEKWOOD_DEVOURER_LINE_2 = (
    "Whenever you attack with one or more creatures, untap up to X lands, "
    "where X is the greatest power among those creatures."
)
_STAR_ATHLETE_LINE_2 = (
    "Whenever this creature attacks, choose up to one target nonland permanent. "
    "Its controller may sacrifice it. If they don't, this creature deals 5 damage to that player."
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


_KIANNE_SPEC_1 = _NodeSpec(
    kind="static_ability",
    active_zone="battlefield",
    event=None,
    template_id="sa-57-kianne-even-noncreature-flash-v1",
    effect={"op": "grant_noncreature_spells_flash_if_power_even", "p2_sa_57_version": 1},
    mechanics=("sa-57-kianne-flash", "cr-604-static-abilities", "cr-702-8-flash"),
    dependencies=KIANNE_EVEN_DEPS,
    reason="Kianne, Corrupted Memory requires trusted even-power noncreature flash permission.",
    expected_text=_KIANNE_LINE_1,
)

_KIANNE_SPEC_2 = _NodeSpec(
    kind="static_ability",
    active_zone="battlefield",
    event=None,
    template_id="sa-57-kianne-odd-creature-flash-v1",
    effect={"op": "grant_creature_spells_flash_if_power_odd", "p2_sa_57_version": 1},
    mechanics=("sa-57-kianne-flash", "cr-604-static-abilities", "cr-702-8-flash"),
    dependencies=KIANNE_ODD_DEPS,
    reason="Kianne, Corrupted Memory requires trusted odd-power creature flash permission.",
    expected_text=_KIANNE_LINE_2,
)

_POLLUTED_CISTERN_SPEC = _NodeSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="cards.put_into_graveyard_from_library",
    event_condition={"field": "owner", "op": "eq", "value": "$controller"},
    template_id="sa-57-polluted-cistern-mill-loss-v1",
    effect={"op": "each_opponent_loses_life_per_card_type", "p2_sa_57_version": 1},
    mechanics=("sa-57-polluted-cistern", "cr-709-5-rooms", "cr-300-1-card-types"),
    dependencies=POLLUTED_CISTERN_DEPS,
    reason="Polluted Cistern requires trusted library-to-graveyard card-type life loss capability.",
    expected_text=_POLLUTED_CISTERN_LINE,
)

_RENDMAW_SPEC_2 = _NodeSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="permanent.enters_or_play_multitype_card",
    event_condition={"field": "player", "op": "eq", "value": "$controller"},
    template_id="sa-57-rendmaw-goaded-birds-v1",
    effect={"op": "each_player_creates_tapped_goaded_bird_token", "p2_sa_57_version": 1},
    mechanics=("sa-57-rendmaw-birds", "cr-701-15-goad", "cr-111-tokens"),
    dependencies=RENDMAW_DEPS,
    reason="Rendmaw, Creaking Nest requires trusted goaded Bird token trigger capability.",
    expected_text=_RENDMAW_LINE_2,
)

_SADISTIC_SHELL_GAME_SPEC = _NodeSpec(
    kind="spell_ability",
    active_zone="stack",
    event=None,
    template_id="sa-57-sadistic-shell-game-v1",
    effect={"op": "turn_order_choose_uncontrolled_creature_destroy", "p2_sa_57_version": 1},
    mechanics=("sa-57-sadistic-shell-game", "cr-101-4-turn-order", "cr-701-8-destroy"),
    dependencies=SADISTIC_SHELL_GAME_DEPS,
    reason="Sadistic Shell Game requires trusted sequential turn-order destroy capability.",
    expected_text=_SADISTIC_SHELL_GAME_LINE,
)

_SHRIEKWOOD_DEVOURER_SPEC_2 = _NodeSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="player.attacks_with_one_or_more_creatures",
    event_condition={"field": "player", "op": "eq", "value": "$controller"},
    template_id="sa-57-shriekwood-devourer-untap-v1",
    effect={"op": "untap_up_to_x_lands_greatest_attacker_power", "p2_sa_57_version": 1},
    mechanics=("sa-57-shriekwood-devourer", "cr-508-3a-attack-triggers", "cr-701-26-untap"),
    dependencies=SHRIEKWOOD_DEVOURER_DEPS,
    reason="Shriekwood Devourer requires trusted attack untap-up-to-X-lands capability.",
    expected_text=_SHRIEKWOOD_DEVOURER_LINE_2,
)

_STAR_ATHLETE_SPEC_2 = _NodeSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="creature.attacks",
    event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
    template_id="sa-57-star-athlete-attack-v1",
    effect={"op": "target_nonland_sacrifice_or_deal_5_damage", "p2_sa_57_version": 1},
    mechanics=("sa-57-star-athlete", "cr-508-3a-attack-triggers", "cr-701-21-sacrifice"),
    dependencies=STAR_ATHLETE_DEPS,
    reason="Star Athlete requires trusted attack sacrifice-or-5-damage capability.",
    expected_text=_STAR_ATHLETE_LINE_2,
)


def compile_kianne_corrupted_memory_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Kianne's two conditional flash static abilities while keeping her draw trigger exact."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != KIANNE_NAME or len(nodes) != 3:
            updated.append(face)
            continue
        if nodes[2].residual_ids or not nodes[2].exact:
            updated.append(face)
            continue
        if (
            _norm(material_line_for(nodes[0].text)) != _norm(_KIANNE_SPEC_1.expected_text)
            or _norm(material_line_for(nodes[1].text)) != _norm(_KIANNE_SPEC_2.expected_text)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        new_n0 = _wire_node(
            nodes[0],
            face=face,
            spec=_KIANNE_SPEC_1,
            residuals=residuals,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        new_n1 = _wire_node(
            nodes[1],
            face=face,
            spec=_KIANNE_SPEC_2,
            residuals=residuals,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(new_n0, new_n1, nodes[2]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_polluted_cistern_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Polluted Cistern while leaving Dim Oubliette untouched."""
    return _rewrite_single_node_face(
        faces,
        face_name=POLLUTED_CISTERN_FACE_NAME,
        target_index=0,
        expected_node_count=1,
        spec=_POLLUTED_CISTERN_SPEC,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_rendmaw_creaking_nest_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Rendmaw's triggered ability while keeping reach/menace exact."""
    return _rewrite_single_node_face(
        faces,
        face_name=RENDMAW_NAME,
        target_index=1,
        expected_node_count=2,
        spec=_RENDMAW_SPEC_2,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_sadistic_shell_game_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Sadistic Shell Game under strict capability gating."""
    return _rewrite_single_node_face(
        faces,
        face_name=SADISTIC_SHELL_GAME_NAME,
        target_index=0,
        expected_node_count=1,
        spec=_SADISTIC_SHELL_GAME_SPEC,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_shriekwood_devourer_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Shriekwood Devourer's attack trigger while keeping trample exact."""
    return _rewrite_single_node_face(
        faces,
        face_name=SHRIEKWOOD_DEVOURER_NAME,
        target_index=1,
        expected_node_count=2,
        spec=_SHRIEKWOOD_DEVOURER_SPEC_2,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_star_athlete_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Star Athlete's attack trigger while keeping menace and blitz exact."""
    return _rewrite_single_node_face(
        faces,
        face_name=STAR_ATHLETE_NAME,
        target_index=1,
        expected_node_count=3,
        spec=_STAR_ATHLETE_SPEC_2,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({KIANNE_NAME}),
        compile_fn=compile_kianne_corrupted_memory_faces,
        required_capabilities=tuple(dict.fromkeys((*KIANNE_EVEN_DEPS, *KIANNE_ODD_DEPS))),
    ),
    P2FaceHandler(
        face_names=frozenset({POLLUTED_CISTERN_FACE_NAME}),
        compile_fn=compile_polluted_cistern_faces,
        required_capabilities=POLLUTED_CISTERN_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({RENDMAW_NAME}),
        compile_fn=compile_rendmaw_creaking_nest_faces,
        required_capabilities=RENDMAW_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({SADISTIC_SHELL_GAME_NAME}),
        compile_fn=compile_sadistic_shell_game_faces,
        required_capabilities=SADISTIC_SHELL_GAME_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({SHRIEKWOOD_DEVOURER_NAME}),
        compile_fn=compile_shriekwood_devourer_faces,
        required_capabilities=SHRIEKWOOD_DEVOURER_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({STAR_ATHLETE_NAME}),
        compile_fn=compile_star_athlete_faces,
        required_capabilities=STAR_ATHLETE_DEPS,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "compile_kianne_corrupted_memory_faces",
    "compile_polluted_cistern_faces",
    "compile_rendmaw_creaking_nest_faces",
    "compile_sadistic_shell_game_faces",
    "compile_shriekwood_devourer_faces",
    "compile_star_athlete_faces",
]
