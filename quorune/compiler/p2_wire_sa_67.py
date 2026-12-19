"""P2 auto-discovered face compiler handlers for ``quorune/rules/p2_sa_67.py``.

Wires only the residual nodes of the six Stage A ``sa-67`` cards to ``exact=True``
with fail-closed ``explicit_capabilities_gate`` checks, leaving every already-exact
node completely untouched:

1. Overclocked Electromancer — nodes 1 (attack double power) & 2 (excess damage energy); keeps node 0 exact
2. Rampant Frogantua — nodes 1 (+10/+10 per player lost) & 2 (combat damage mill/land); keeps node 0 exact
3. Razorfield Ripper — nodes 0 (self/equipped attack energy pump) & 1 (Reconfigure)
4. Salvation Colossus — node 2 (Unearth—Pay eight {E}); keeps nodes 0 & 1 exact
5. Satya, Aetherflux Genius — node 1 (attack copy token + energy + end-step sac); keeps node 0 exact
6. Selective Obliteration — node 0 (each player chooses color, exile others)
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ..rules.p2_sa_67 import (
    FROGANTUA_LOST_DEPS,
    FROGANTUA_MILL_DEPS,
    OVERCLOCKED_DOUBLE_DEPS,
    OVERCLOCKED_EXCESS_DEPS,
    RAZORFIELD_ATTACK_DEPS,
    RAZORFIELD_RECONFIGURE_DEPS,
    SALVATION_UNEARTH_DEPS,
    SATYA_ATTACK_DEPS,
    SELECTIVE_OBLITERATION_DEPS,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

OVERCLOCKED_NAME = "Overclocked Electromancer"
FROGANTUA_NAME = "Rampant Frogantua"
RAZORFIELD_NAME = "Razorfield Ripper"
SALVATION_NAME = "Salvation Colossus"
SATYA_NAME = "Satya, Aetherflux Genius"
SELECTIVE_NAME = "Selective Obliteration"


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
        if any(nodes[i].residual_ids for i in range(expected_node_count) if i not in specs_by_index):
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


def compile_overclocked_electromancer_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    double_spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.attacks",
        template_id="p2-sa-67-overclocked-double-power-v1",
        effect={"op": "p2_sa_67_overclocked_double_power", "p2_sa_67_version": 1},
        mechanics=("p2-sa-67", "cr-613-interaction-of-continuous-effects"),
        dependencies=OVERCLOCKED_DOUBLE_DEPS,
        reason="Overclocked Electromancer doubles its power until end of turn on attack.",
        expected_prefix="Whenever this creature attacks, double its power until end of turn.",
    )
    excess_spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="damage.dealt.self",
        template_id="p2-sa-67-overclocked-excess-energy-v1",
        effect={"op": "p2_sa_67_overclocked_excess_energy", "p2_sa_67_version": 1},
        mechanics=("p2-sa-67", "cr-120-damage", "cr-122-counters"),
        dependencies=OVERCLOCKED_EXCESS_DEPS,
        reason="Overclocked Electromancer grants energy equal to excess combat damage dealt to a creature.",
        expected_prefix="Whenever this creature deals combat damage to a creature, if that creature was dealt excess damage",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=OVERCLOCKED_NAME,
        expected_node_count=3,
        specs_by_index={1: double_spec, 2: excess_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_rampant_frogantua_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    lost_spec = _NodeWireSpec(
        kind="static_ability",
        active_zone="battlefield",
        event=None,
        template_id="p2-sa-67-frogantua-lost-players-v1",
        effect={"op": "p2_sa_67_frogantua_lost_players", "p2_sa_67_version": 1},
        mechanics=("p2-sa-67", "cr-104-ending-the-game", "cr-613-interaction-of-continuous-effects"),
        dependencies=FROGANTUA_LOST_DEPS,
        reason="Rampant Frogantua gets +10/+10 for each player who has lost the game.",
        expected_prefix="This creature gets +10/+10 for each player who has lost the game.",
    )
    mill_spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="damage.dealt.self",
        template_id="p2-sa-67-frogantua-combat-mill-lands-v1",
        effect={"op": "p2_sa_67_frogantua_combat_mill", "p2_sa_67_version": 1},
        mechanics=("p2-sa-67", "cr-701-13-mill"),
        dependencies=FROGANTUA_MILL_DEPS,
        reason="Rampant Frogantua optionally mills equal to combat damage and deploys lands tapped.",
        expected_prefix="Whenever this creature deals combat damage to a player, you may mill that many cards.",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=FROGANTUA_NAME,
        expected_node_count=3,
        specs_by_index={1: lost_spec, 2: mill_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_razorfield_ripper_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    attack_spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.attacks",
        template_id="p2-sa-67-razorfield-attack-energy-pump-v1",
        effect={"op": "p2_sa_67_razorfield_attack", "p2_sa_67_version": 1},
        mechanics=("p2-sa-67", "cr-122-counters"),
        dependencies=RAZORFIELD_ATTACK_DEPS,
        reason="Razorfield Ripper grants {E} then pumps itself or equipped creature by +{E}/+{E} on attack.",
        expected_prefix="Whenever this creature or equipped creature attacks, you get {E}",
    )
    reconfig_spec = _NodeWireSpec(
        kind="activated_ability",
        active_zone="battlefield",
        event=None,
        template_id="p2-sa-67-razorfield-reconfigure-v1",
        effect={"op": "p2_sa_67_razorfield_reconfigure", "p2_sa_67_version": 1},
        mechanics=("p2-sa-67", "cr-702-151-reconfigure"),
        dependencies=RAZORFIELD_RECONFIGURE_DEPS,
        reason="Razorfield Ripper has Reconfigure with alternate {2} or {E}{E}{E} payment.",
        expected_prefix="Reconfigure—Pay {2} or {E}{E}{E}.",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=RAZORFIELD_NAME,
        expected_node_count=2,
        specs_by_index={0: attack_spec, 1: reconfig_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_salvation_colossus_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    unearth_spec = _NodeWireSpec(
        kind="activated_ability",
        active_zone="graveyard",
        event=None,
        template_id="p2-sa-67-salvation-colossus-unearth-v1",
        effect={"op": "p2_sa_67_salvation_unearth", "p2_sa_67_version": 1},
        mechanics=("p2-sa-67", "cr-702-84-unearth"),
        dependencies=SALVATION_UNEARTH_DEPS,
        reason="Salvation Colossus has Unearth—Pay eight {E}.",
        expected_prefix="Unearth—Pay eight {E}.",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=SALVATION_NAME,
        expected_node_count=3,
        specs_by_index={2: unearth_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_satya_aetherflux_genius_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    attack_spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.attacks",
        template_id="p2-sa-67-satya-attack-copy-v1",
        effect={"op": "p2_sa_67_satya_attack", "p2_sa_67_version": 1},
        mechanics=("p2-sa-67", "cr-508-4-attacking-tokens", "cr-707-2-copy"),
        dependencies=SATYA_ATTACK_DEPS,
        reason="Satya creates a tapped and attacking copy token, grants {E}{E}, and requires end-step energy payment.",
        expected_prefix="Whenever Satya attacks, create a tapped and attacking token",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=SATYA_NAME,
        expected_node_count=2,
        specs_by_index={1: attack_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_selective_obliteration_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spell_spec = _NodeWireSpec(
        kind="spell_ability",
        active_zone="stack",
        event="resolve",
        template_id="p2-sa-67-selective-obliteration-v1",
        effect={"op": "p2_sa_67_selective_obliteration", "p2_sa_67_version": 1},
        mechanics=("p2-sa-67", "cr-105-color", "cr-701-10-exile"),
        dependencies=SELECTIVE_OBLITERATION_DEPS,
        reason="Selective Obliteration lets each player choose a color and exiles non-colorless non-mono-chosen permanents.",
        expected_prefix="Each player chooses a color. Then exile each permanent",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=SELECTIVE_NAME,
        expected_node_count=1,
        specs_by_index={0: spell_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


P2_FACE_HANDLERS = (
    P2FaceHandler(
        face_names=frozenset({OVERCLOCKED_NAME}),
        compile_fn=compile_overclocked_electromancer_faces,
        required_capabilities=tuple(dict.fromkeys((*OVERCLOCKED_DOUBLE_DEPS, *OVERCLOCKED_EXCESS_DEPS))),
    ),
    P2FaceHandler(
        face_names=frozenset({FROGANTUA_NAME}),
        compile_fn=compile_rampant_frogantua_faces,
        required_capabilities=tuple(dict.fromkeys((*FROGANTUA_LOST_DEPS, *FROGANTUA_MILL_DEPS))),
    ),
    P2FaceHandler(
        face_names=frozenset({RAZORFIELD_NAME}),
        compile_fn=compile_razorfield_ripper_faces,
        required_capabilities=tuple(dict.fromkeys((*RAZORFIELD_ATTACK_DEPS, *RAZORFIELD_RECONFIGURE_DEPS))),
    ),
    P2FaceHandler(
        face_names=frozenset({SALVATION_NAME}),
        compile_fn=compile_salvation_colossus_faces,
        required_capabilities=SALVATION_UNEARTH_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({SATYA_NAME}),
        compile_fn=compile_satya_aetherflux_genius_faces,
        required_capabilities=SATYA_ATTACK_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({SELECTIVE_NAME}),
        compile_fn=compile_selective_obliteration_faces,
        required_capabilities=SELECTIVE_OBLITERATION_DEPS,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "compile_overclocked_electromancer_faces",
    "compile_rampant_frogantua_faces",
    "compile_razorfield_ripper_faces",
    "compile_salvation_colossus_faces",
    "compile_satya_aetherflux_genius_faces",
    "compile_selective_obliteration_faces",
]
