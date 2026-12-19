"""P2 auto-discovered face compiler handlers for ``quorune/rules/p2_sa_20.py``.

Wires the five non-exact Stage A ``sa-20`` Commander precon cards to
``status="exact"`` under fail-closed ``explicit_capabilities_gate`` checks while
leaving every already-exact card and node untouched:

1. Doctor Doom, King of Latveria — land-discard trigger + begin-combat Villain menace/connive trigger
2. Doom's Time Platform — attack trigger exiling target nonland graveyard card with two time counters & suspend
3. Dragon Man, Reformed Robot — Flying (kept exact) + power CDA (wired) + graveyard cast permission (kept exact)
4. Endless Ranks of HYDRA — Villain token per opponent spell + graveyard commander enters/attacks optional return trigger
5. Extract Power — look at & exile top card of each player's library face down with free-play permission

``Dora Milaje Elite`` already compiles ``status="exact"`` with zero residuals
under the default trusted capability registry and is intentionally left untouched.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ..rules.p2_sa_20 import (
    DOCTOR_DOOM_DEPS,
    DOOMS_TIME_PLATFORM_DEPS,
    DRAGON_MAN_DEPS,
    ENDLESS_RANKS_OF_HYDRA_DEPS,
    EXTRACT_POWER_DEPS,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

DOCTOR_DOOM_NAME = "Doctor Doom, King of Latveria"
DOOMS_TIME_PLATFORM_NAME = "Doom's Time Platform"
DRAGON_MAN_NAME = "Dragon Man, Reformed Robot"
ENDLESS_RANKS_OF_HYDRA_NAME = "Endless Ranks of HYDRA"
EXTRACT_POWER_NAME = "Extract Power"


@dataclass(frozen=True, slots=True)
class _NodeWireSpec:
    kind: str
    active_zone: str
    event: str | None
    template_id: str
    effect: dict[str, Any]
    mechanics: tuple[str, ...]
    dependencies: tuple[str, ...]
    reason: str
    event_condition: dict[str, Any] | None = None
    expected_prefix: str = ""


def _norm(text: str) -> str:
    return " ".join(text.split()).casefold()


def _rewrite_residual_nodes(
    faces: Sequence[OracleFaceIR],
    *,
    face_name: str,
    expected_node_count: int,
    specs_by_index: dict[int, _NodeWireSpec],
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
        if any(
            nodes[i].residual_ids
            for i in range(expected_node_count)
            if i not in specs_by_index
        ):
            updated.append(face)
            continue
        matched = True
        for idx, spec in specs_by_index.items():
            line = _norm(material_line_for(nodes[idx].text))
            if spec.expected_prefix and not line.startswith(_norm(spec.expected_prefix)):
                matched = False
                break
        if not matched:
            updated.append(face)
            continue

        residuals: list[Any] = []
        new_nodes: list[OracleNode] = []
        for idx, node in enumerate(nodes):
            spec = specs_by_index.get(idx)
            if spec is None:
                new_nodes.append(node)
                continue
            gate = explicit_capabilities_gate(
                spec.dependencies,
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
            closure = gate.closure
            span = SourceSpan(node.span.start, node.span.end, node.span.line)
            text = face.oracle_text[span.start:span.end]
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
            new_nodes.append(
                OracleNode(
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
                    effects=(dict(spec.effect),),
                    mechanics=spec.mechanics,
                    residual_ids=blocked,
                    capability_dependencies=gate.capabilities,
                    capability_closure=closure.reachable if closure else (),
                    capability_profile=closure.profile if closure else None,
                    capability_fingerprint=closure.fingerprint if closure else None,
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


def compile_doctor_doom_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    discard_spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="player.discard",
        event_condition={"field": "cards_include_land", "op": "eq", "value": True},
        template_id="p2-sa20-doctor-doom-land-discard-v1",
        effect={"op": "p2_sa20_doctor_doom_land_discard", "p2_sa_20_version": 1},
        mechanics=(
            "p2-sa-20",
            "cr-603-handling-triggered-abilities",
            "cr-701-discard",
        ),
        dependencies=DOCTOR_DOOM_DEPS,
        reason="Doctor Doom requires a batched one-or-more land discard trigger causing each opponent to lose 2 life.",
        expected_prefix="Whenever you discard one or more land cards, each opponent loses 2 life.",
    )
    combat_spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="phase.beginning_of_combat",
        event_condition={"field": "active_player", "op": "eq", "value": "$controller"},
        template_id="p2-sa20-doctor-doom-begin-combat-v1",
        effect={"op": "p2_sa20_doctor_doom_begin_combat", "p2_sa_20_version": 1},
        mechanics=(
            "p2-sa-20",
            "cr-507-beginning-of-combat-step",
            "cr-701-connive",
            "cr-702-menace",
        ),
        dependencies=DOCTOR_DOOM_DEPS,
        reason="Doctor Doom requires a beginning-of-combat trigger targeting a Villain you control for menace and connive.",
        expected_prefix="At the beginning of combat on your turn, target Villain you control gains menace until end of turn. It connives.",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=DOCTOR_DOOM_NAME,
        expected_node_count=2,
        specs_by_index={0: discard_spec, 1: combat_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_dooms_time_platform_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    attack_spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="player.attacks",
        event_condition={"field": "controller", "op": "eq", "value": "$controller"},
        template_id="p2-sa20-dooms-time-platform-attack-v1",
        effect={"op": "p2_sa20_dooms_time_platform_attack", "p2_sa_20_version": 1},
        mechanics=(
            "p2-sa-20",
            "cr-508-declare-attackers-step",
            "cr-702-suspend",
        ),
        dependencies=DOOMS_TIME_PLATFORM_DEPS,
        reason="Doom's Time Platform requires an attack trigger exiling a nonland graveyard card with two time counters and granting suspend.",
        expected_prefix="Whenever you attack, exile target nonland card from your graveyard with two time counters on it. If it doesn't have suspend, it gains suspend.",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=DOOMS_TIME_PLATFORM_NAME,
        expected_node_count=1,
        specs_by_index={0: attack_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_dragon_man_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    cda_spec = _NodeWireSpec(
        kind="static_ability",
        active_zone="all",
        event=None,
        template_id="p2-sa20-dragon-man-power-cda-v1",
        effect={"op": "p2_sa20_dragon_man_power_cda", "p2_sa_20_version": 1},
        mechanics=(
            "p2-sa-20",
            "cr-604-characteristic-defining-abilities",
            "cr-613-layer-7a-cda",
        ),
        dependencies=DRAGON_MAN_DEPS,
        reason="Dragon Man, Reformed Robot requires a power CDA equal to the greatest MV among controlled noncreature permanents and graveyard noncreature cards.",
        expected_prefix="Dragon Man's power is equal to the greatest mana value among noncreature permanents you control and noncreature cards in your graveyard.",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=DRAGON_MAN_NAME,
        expected_node_count=3,
        specs_by_index={1: cda_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_endless_ranks_of_hydra_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spell_spec = _NodeWireSpec(
        kind="spell_ability",
        active_zone="stack",
        event=None,
        template_id="p2-sa20-endless-ranks-hydra-tokens-v1",
        effect={"op": "p2_sa20_endless_ranks_hydra_tokens", "p2_sa_20_version": 1},
        mechanics=(
            "p2-sa-20",
            "cr-111-tokens",
            "cr-702-menace",
        ),
        dependencies=ENDLESS_RANKS_OF_HYDRA_DEPS,
        reason="Endless Ranks of HYDRA requires creating one 2/1 black Villain token with menace per opponent.",
        expected_prefix="For each opponent, you create a 2/1 black Villain creature token with menace.",
    )
    gy_trigger_spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="graveyard",
        event="commander.enters_or_attacks",
        event_condition={"field": "owner", "op": "eq", "value": "$controller"},
        template_id="p2-sa20-endless-ranks-hydra-return-v1",
        effect={"op": "p2_sa20_endless_ranks_hydra_return", "p2_sa_20_version": 1},
        mechanics=(
            "p2-sa-20",
            "cr-603-handling-triggered-abilities",
            "cr-903-commander",
        ),
        dependencies=ENDLESS_RANKS_OF_HYDRA_DEPS,
        reason="Endless Ranks of HYDRA requires a graveyard-zone trigger when your commander enters or attacks with an optional {1}{B} return to hand.",
        expected_prefix="Whenever your commander enters or attacks, you may pay {1}{B}. If you do, return this card from your graveyard to your hand.",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=ENDLESS_RANKS_OF_HYDRA_NAME,
        expected_node_count=2,
        specs_by_index={0: spell_spec, 1: gy_trigger_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_extract_power_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spell_spec = _NodeWireSpec(
        kind="spell_ability",
        active_zone="stack",
        event=None,
        template_id="p2-sa20-extract-power-v1",
        effect={"op": "p2_sa20_extract_power", "p2_sa_20_version": 1},
        mechanics=(
            "p2-sa-20",
            "cr-406-exile-face-down",
            "cr-118-without-paying-mana-cost",
        ),
        dependencies=EXTRACT_POWER_DEPS,
        reason="Extract Power requires looking at and exiling the top card of each player's library face down with linked free-play permission.",
        expected_prefix="Look at the top card of each player's library, then exile those cards face down. You may play them without paying their mana costs for as long as they remain exiled.",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=EXTRACT_POWER_NAME,
        expected_node_count=1,
        specs_by_index={0: spell_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({DOCTOR_DOOM_NAME}),
        compile_fn=compile_doctor_doom_faces,
        source="p2_wire_sa_20",
        required_capabilities=DOCTOR_DOOM_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({DOOMS_TIME_PLATFORM_NAME}),
        compile_fn=compile_dooms_time_platform_faces,
        source="p2_wire_sa_20",
        required_capabilities=DOOMS_TIME_PLATFORM_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({DRAGON_MAN_NAME}),
        compile_fn=compile_dragon_man_faces,
        source="p2_wire_sa_20",
        required_capabilities=DRAGON_MAN_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({ENDLESS_RANKS_OF_HYDRA_NAME}),
        compile_fn=compile_endless_ranks_of_hydra_faces,
        source="p2_wire_sa_20",
        required_capabilities=ENDLESS_RANKS_OF_HYDRA_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({EXTRACT_POWER_NAME}),
        compile_fn=compile_extract_power_faces,
        source="p2_wire_sa_20",
        required_capabilities=EXTRACT_POWER_DEPS,
    ),
)

__all__ = [
    "DOCTOR_DOOM_NAME",
    "DOOMS_TIME_PLATFORM_NAME",
    "DRAGON_MAN_NAME",
    "ENDLESS_RANKS_OF_HYDRA_NAME",
    "EXTRACT_POWER_NAME",
    "P2_FACE_HANDLERS",
    "compile_doctor_doom_faces",
    "compile_dooms_time_platform_faces",
    "compile_dragon_man_faces",
    "compile_endless_ranks_of_hydra_faces",
    "compile_extract_power_faces",
]
