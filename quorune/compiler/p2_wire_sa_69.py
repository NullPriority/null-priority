"""P2 auto-discovered face compiler handlers for ``quorune/rules/p2_sa_69.py``.

Wires only the residual nodes of the six Stage A ``sa-69`` cards to ``exact=True``
with fail-closed ``explicit_capabilities_gate`` checks, leaving every already-exact
node completely untouched:

1. Twins of Discord — nodes 0 (attack odd/even block lock) & 1 (bloodthirst 2 static)
2. Ulalek, Fused Atrocity — node 1 (Eldrazi cast {C}{C} copy stack); keeps Devoid exact
3. Ulamog's Nullifier — node 3 (ETB process 2 to counter spell); keeps Devoid/Flash/Flying exact
4. Unstable Amulet — node 2 ({T}, Pay {E}{E} impulse exile); keeps ETB energy & non-hand ping exact
5. Vile Redeemer — node 2 (cast {C} Eldrazi Scion tokens); keeps Devoid/Flash exact
6. Wonderscape Sage — node 1 ({T}, bounce land draw/discard unless nonbasic type); keeps Flying exact
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ..rules.p2_sa_69 import (
    AMULET_EXILE_PLAY_DEPS,
    NULLIFIER_PROCESS_DEPS,
    REDEEMER_SCIONS_DEPS,
    TWINS_ATTACK_DEPS,
    TWINS_BLOODTHIRST_DEPS,
    ULALEK_COPY_DEPS,
    WONDERSCAPE_BOUNCE_LOOT_DEPS,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

TWINS_NAME = "Twins of Discord"
ULALEK_NAME = "Ulalek, Fused Atrocity"
NULLIFIER_NAME = "Ulamog's Nullifier"
AMULET_NAME = "Unstable Amulet"
REDEEMER_NAME = "Vile Redeemer"
WONDERSCAPE_NAME = "Wonderscape Sage"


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


def compile_twins_of_discord_faces(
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
        event_condition={"field": "attacking_player", "op": "eq", "value": "$source.controller"},
        template_id="p2-sa-69-twins-attack-odd-even-v1",
        effect={"op": "p2_sa_69_twins_attack_odd_even", "p2_sa_69_version": 1},
        mechanics=("p2-sa-69", "cr-202-3-mana-value", "cr-509-1b-blocking-restrictions"),
        dependencies=TWINS_ATTACK_DEPS,
        reason="Twins of Discord requires choosing odd or even to restrict blocking by mana value.",
        expected_prefix="Whenever you attack, choose odd or even.",
    )
    bloodthirst_spec = _NodeWireSpec(
        kind="static_ability",
        active_zone="battlefield",
        event="continuous",
        template_id="p2-sa-69-twins-bloodthirst-two-v1",
        effect={"op": "p2_sa_69_twins_bloodthirst_two", "p2_sa_69_version": 1},
        mechanics=("p2-sa-69", "cr-702-54-bloodthirst", "cr-613-interaction-of-continuous-effects"),
        dependencies=TWINS_BLOODTHIRST_DEPS,
        reason="Twins of Discord requires granting bloodthirst 2 to other colorless creatures.",
        expected_prefix="Each other colorless creature you control has bloodthirst 2.",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=TWINS_NAME,
        expected_node_count=2,
        specs_by_index={0: attack_spec, 1: bloodthirst_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_ulalek_fused_atrocity_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="spell.cast",
        event_condition={"field": "controller", "op": "eq", "value": "$source.controller"},
        template_id="p2-sa-69-ulalek-copy-stack-v1",
        effect={"op": "p2_sa_69_ulalek_copy_stack", "p2_sa_69_version": 1},
        mechanics=("p2-sa-69", "cr-707-10-copying-spells-and-abilities", "eldrazi-cast-trigger"),
        dependencies=ULALEK_COPY_DEPS,
        reason="Ulalek requires paying {C}{C} to copy all controlled spells then other abilities.",
        expected_prefix="Whenever you cast an Eldrazi spell, you may pay {C}{C}.",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=ULALEK_NAME,
        expected_node_count=2,
        specs_by_index={1: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_ulamogs_nullifier_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="permanent.enter.self",
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        template_id="p2-sa-69-nullifier-process-counter-v1",
        effect={"op": "p2_sa_69_nullifier_process_counter", "p2_sa_69_version": 1},
        mechanics=("p2-sa-69", "cr-701-5-counter", "processor-exile-to-graveyard"),
        dependencies=NULLIFIER_PROCESS_DEPS,
        reason="Ulamog's Nullifier requires processing two opponents' exiled cards to counter a spell.",
        expected_prefix="When this creature enters, you may put two cards your opponents own from exile",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=NULLIFIER_NAME,
        expected_node_count=4,
        specs_by_index={3: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_unstable_amulet_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="activated_ability",
        active_zone="battlefield",
        event="activate",
        template_id="p2-sa-69-unstable-amulet-exile-play-v1",
        effect={"op": "p2_sa_69_unstable_amulet_exile_play", "p2_sa_69_version": 1},
        mechanics=("p2-sa-69", "cr-107-14-energy", "linked-impulse-exile"),
        dependencies=AMULET_EXILE_PLAY_DEPS,
        reason="Unstable Amulet requires spending {E}{E} to exile top card playable until next exile.",
        expected_prefix="{T}, Pay {E}{E}: Exile the top card of your library.",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=AMULET_NAME,
        expected_node_count=3,
        specs_by_index={2: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_vile_redeemer_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="stack",
        event="spell.cast",
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        template_id="p2-sa-69-vile-redeemer-scions-v1",
        effect={"op": "p2_sa_69_vile_redeemer_scions", "p2_sa_69_version": 1},
        mechanics=("p2-sa-69", "cr-111-10c-eldrazi-scion", "nontoken-death-history"),
        dependencies=REDEEMER_SCIONS_DEPS,
        reason="Vile Redeemer requires paying {C} on cast to create Eldrazi Scions per nontoken death.",
        expected_prefix="When you cast this spell, you may pay {C}.",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=REDEEMER_NAME,
        expected_node_count=3,
        specs_by_index={2: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_wonderscape_sage_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="activated_ability",
        active_zone="battlefield",
        event="activate",
        template_id="p2-sa-69-wonderscape-sage-bounce-loot-v1",
        effect={"op": "p2_sa_69_wonderscape_sage_bounce_loot", "p2_sa_69_version": 1},
        mechanics=("p2-sa-69", "cr-205-3i-land-types", "cr-608-2h-last-known-information"),
        dependencies=WONDERSCAPE_BOUNCE_LOOT_DEPS,
        reason="Wonderscape Sage requires checking last-known nonbasic land types for discard waiver.",
        expected_prefix="{T}, Return a land you control to its owner's hand:",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=WONDERSCAPE_NAME,
        expected_node_count=2,
        specs_by_index={1: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


P2_FACE_HANDLERS = (
    P2FaceHandler(
        face_names=frozenset({TWINS_NAME}),
        compile_fn=compile_twins_of_discord_faces,
        required_capabilities=tuple(dict.fromkeys((*TWINS_ATTACK_DEPS, *TWINS_BLOODTHIRST_DEPS))),
    ),
    P2FaceHandler(
        face_names=frozenset({ULALEK_NAME}),
        compile_fn=compile_ulalek_fused_atrocity_faces,
        required_capabilities=ULALEK_COPY_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({NULLIFIER_NAME}),
        compile_fn=compile_ulamogs_nullifier_faces,
        required_capabilities=NULLIFIER_PROCESS_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({AMULET_NAME}),
        compile_fn=compile_unstable_amulet_faces,
        required_capabilities=AMULET_EXILE_PLAY_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({REDEEMER_NAME}),
        compile_fn=compile_vile_redeemer_faces,
        required_capabilities=REDEEMER_SCIONS_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({WONDERSCAPE_NAME}),
        compile_fn=compile_wonderscape_sage_faces,
        required_capabilities=WONDERSCAPE_BOUNCE_LOOT_DEPS,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "compile_twins_of_discord_faces",
    "compile_ulalek_fused_atrocity_faces",
    "compile_ulamogs_nullifier_faces",
    "compile_unstable_amulet_faces",
    "compile_vile_redeemer_faces",
    "compile_wonderscape_sage_faces",
]
