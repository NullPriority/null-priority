"""P2 auto-discovered face compiler handlers for ``quorune/rules/p2_sa_73.py``.

Wires only the residual nodes of the six Stage A ``sa-73`` cards to ``exact=True``
with fail-closed ``explicit_capabilities_gate`` checks, leaving every already-exact
node completely untouched:

1. Lock and Load — node 0 (draw 1 + other instants/sorceries cast); keeps Plot exact
2. Mari, the Killing Quill — node 0 (opponent creature dies -> exile with hit counter),
   node 1 (Assassins/Mercenaries/Rogues deathtouch + hit-counter combat trigger)
3. Nashi, Moon Sage's Scion — node 1 (combat damage exile each top, play one paying life);
   keeps Ninjutsu exact
4. Orochi Soul-Reaver — node 1 (one or more creatures combat damage -> Treasure + manifest);
   keeps Ninjutsu exact
5. Pyretic Charge — node 0 (discard hand, draw 4, creatures get +1/+0 per discarded);
   keeps Plot exact
6. Sand Scout — node 1 (one or more lands put into graveyard -> 1/1 Sand Warrior, once/turn);
   keeps ETB Desert search exact
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ..rules.p2_sa_73 import (
    LOCK_AND_LOAD_DEPS,
    MARI_DEATH_EXILE_DEPS,
    MARI_SUBTYPE_GRANT_DEPS,
    NASHI_DEPS,
    OROCHI_DEPS,
    PYRETIC_CHARGE_DEPS,
    SAND_SCOUT_DEPS,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

LOCK_AND_LOAD_NAME = "Lock and Load"
MARI_NAME = "Mari, the Killing Quill"
NASHI_NAME = "Nashi, Moon Sage's Scion"
OROCHI_NAME = "Orochi Soul-Reaver"
PYRETIC_CHARGE_NAME = "Pyretic Charge"
SAND_SCOUT_NAME = "Sand Scout"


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


def compile_lock_and_load_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="spell_ability",
        active_zone="stack",
        event="resolve",
        template_id="p2-sa-73-lock-and-load-draw-v1",
        effect={"op": "p2_sa_73_lock_and_load_draw", "p2_sa_73_version": 1},
        mechanics=("p2-sa-73", "cr-121-1-draw", "cr-601-2i-cast-history"),
        dependencies=LOCK_AND_LOAD_DEPS,
        reason="Lock and Load draws a card plus one for each other instant and sorcery spell cast this turn.",
        expected_prefix="Draw a card, then draw a card for each other instant and sorcery spell",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=LOCK_AND_LOAD_NAME,
        expected_node_count=2,
        specs_by_index={0: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_mari_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    death_spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.dies",
        event_condition={"field": "controller", "op": "ne", "value": "$source.controller"},
        template_id="p2-sa-73-mari-opponent-creature-dies-exile-hit-v1",
        effect={"op": "p2_sa_73_mari_death_exile_hit", "p2_sa_73_version": 1},
        mechanics=("p2-sa-73", "cr-603-6c-leaves-battlefield", "cr-122-1a-hit-counter"),
        dependencies=MARI_DEATH_EXILE_DEPS,
        reason="Mari exiles each dying creature an opponent controls with a hit counter on it.",
        expected_prefix="Whenever a creature an opponent controls dies, exile it with a hit counter",
    )
    grant_spec = _NodeWireSpec(
        kind="static_ability",
        active_zone="battlefield",
        event="continuous",
        template_id="p2-sa-73-mari-subtype-grant-v1",
        effect={"op": "p2_sa_73_mari_subtype_grant", "p2_sa_73_version": 1},
        mechanics=("p2-sa-73", "cr-613-1f-layer-6-grant", "cr-702-2a-deathtouch"),
        dependencies=MARI_SUBTYPE_GRANT_DEPS,
        reason="Mari grants Assassins, Mercenaries, and Rogues deathtouch and a hit-counter combat damage trigger.",
        expected_prefix="Assassins, Mercenaries, and Rogues you control have deathtouch",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=MARI_NAME,
        expected_node_count=2,
        specs_by_index={0: death_spec, 1: grant_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_nashi_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="damage.dealt.self",
        event_condition={"field": "source", "op": "eq", "value": "$source.ref"},
        template_id="p2-sa-73-nashi-combat-damage-exile-play-v1",
        effect={"op": "p2_sa_73_nashi_combat_exile_play", "p2_sa_73_version": 1},
        mechanics=("p2-sa-73", "cr-510-3a-combat-damage-trigger", "cr-118-9-alternative-cost-life"),
        dependencies=NASHI_DEPS,
        reason="Nashi exiles the top card of each player's library and lets you play one, paying life equal to MV for spells.",
        expected_prefix="Whenever Nashi deals combat damage to a player, exile the top card",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=NASHI_NAME,
        expected_node_count=2,
        specs_by_index={1: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_orochi_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="damage.dealt",
        event_condition={"field": "combat", "op": "eq", "value": True},
        template_id="p2-sa-73-orochi-combat-damage-treasure-manifest-v1",
        effect={"op": "p2_sa_73_orochi_combat_treasure_manifest", "p2_sa_73_version": 1},
        mechanics=("p2-sa-73", "cr-510-3a-combat-damage-trigger", "cr-701-34a-manifest"),
        dependencies=OROCHI_DEPS,
        reason="Orochi Soul-Reaver creates a Treasure token and manifests the top card of the damaged player's library.",
        expected_prefix="Whenever one or more creatures you control deal combat damage to a player",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=OROCHI_NAME,
        expected_node_count=2,
        specs_by_index={1: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_pyretic_charge_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="spell_ability",
        active_zone="stack",
        event="resolve",
        template_id="p2-sa-73-pyretic-charge-wheel-pump-v1",
        effect={"op": "p2_sa_73_pyretic_charge_wheel_pump", "p2_sa_73_version": 1},
        mechanics=("p2-sa-73", "cr-701-8a-discard", "cr-611-2c-locked-set-pump"),
        dependencies=PYRETIC_CHARGE_DEPS,
        reason="Pyretic Charge discards your hand, draws four cards, and gives creatures you control +1/+0 per discarded card.",
        expected_prefix="Discard your hand, then draw four cards.",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=PYRETIC_CHARGE_NAME,
        expected_node_count=2,
        specs_by_index={0: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_sand_scout_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="zone.change",
        event_condition={"field": "to_zone", "op": "eq", "value": "graveyard"},
        template_id="p2-sa-73-sand-scout-land-gy-token-v1",
        effect={"op": "p2_sa_73_sand_scout_land_gy_token", "p2_sa_73_version": 1},
        mechanics=("p2-sa-73", "cr-603-2-trigger", "cr-603-10a-on-battlefield-check"),
        dependencies=SAND_SCOUT_DEPS,
        reason="Sand Scout creates a 1/1 Sand Warrior token once each turn when one or more lands enter your graveyard.",
        expected_prefix="Whenever one or more land cards are put into your graveyard from anywhere",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=SAND_SCOUT_NAME,
        expected_node_count=2,
        specs_by_index={1: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({LOCK_AND_LOAD_NAME}),
        compile_fn=compile_lock_and_load_faces,
        required_capabilities=LOCK_AND_LOAD_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({MARI_NAME}),
        compile_fn=compile_mari_faces,
        required_capabilities=MARI_DEATH_EXILE_DEPS + MARI_SUBTYPE_GRANT_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({NASHI_NAME}),
        compile_fn=compile_nashi_faces,
        required_capabilities=NASHI_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({OROCHI_NAME}),
        compile_fn=compile_orochi_faces,
        required_capabilities=OROCHI_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({PYRETIC_CHARGE_NAME}),
        compile_fn=compile_pyretic_charge_faces,
        required_capabilities=PYRETIC_CHARGE_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({SAND_SCOUT_NAME}),
        compile_fn=compile_sand_scout_faces,
        required_capabilities=SAND_SCOUT_DEPS,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "compile_lock_and_load_faces",
    "compile_mari_faces",
    "compile_nashi_faces",
    "compile_orochi_faces",
    "compile_pyretic_charge_faces",
    "compile_sand_scout_faces",
]
