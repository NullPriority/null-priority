"""P2 auto-discovered face compiler handlers for ``quorune/rules/p2_sa_64.py``.

Wires only the residual nodes of the five non-exact Stage A ``sa-64`` cards to
``exact=True`` with fail-closed ``explicit_capabilities_gate`` checks, leaving
every already-exact node completely untouched (Corrupted Crossroads is already
100% exact and is intentionally NOT registered):

1. Dark Depths — nodes 1 (remove ice counter) & 2 (state trigger); keeps node 0 exact
2. Desert Warfare — nodes 0 (delayed Desert return) & 1 (Sand Warrior tokens)
3. Disa the Restless — nodes 0 (Lhurgoyf return) & 1 (Tarmogoyf token)
4. Exterminator Magmarch — node 0 (copy single-target spell); keeps node 1 (Regenerate) exact
5. Filigree Racer — node 1 (attack pay {E}{E} jump-start); keeps nodes 0 (ETB {E}) & 2 (Crew 1) exact
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ..rules.p2_sa_64 import (
    DARK_DEPTHS_REMOVE_COUNTER_DEPS,
    DARK_DEPTHS_STATE_TRIGGER_DEPS,
    DESERT_WARFARE_RETURN_DEPS,
    DESERT_WARFARE_TOKENS_DEPS,
    DISA_LHURGOYF_RETURN_DEPS,
    DISA_TARMOGOYF_TOKEN_DEPS,
    FILIGREE_RACER_JUMP_START_DEPS,
    MAGMARCH_COPY_SPELL_DEPS,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

DARK_DEPTHS_NAME = "Dark Depths"
DESERT_WARFARE_NAME = "Desert Warfare"
DISA_NAME = "Disa the Restless"
MAGMARCH_NAME = "Exterminator Magmarch"
FILIGREE_RACER_NAME = "Filigree Racer"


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


def compile_dark_depths_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    remove_spec = _NodeWireSpec(
        kind="activated_ability",
        active_zone="battlefield",
        event=None,
        template_id="p2-sa-64-dark-depths-remove-ice-counter-v1",
        effect={"op": "p2_sa_64_dark_depths_remove_ice_counter", "p2_sa_64_version": 1},
        mechanics=("p2-sa-64", "cr-122-counters", "cr-602-activating-abilities"),
        dependencies=DARK_DEPTHS_REMOVE_COUNTER_DEPS,
        reason="Dark Depths requires an activated ability removing an ice counter from itself.",
        expected_prefix="{3}: Remove an ice counter from Dark Depths.",
    )
    state_spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="state.condition",
        event_condition={"field": "counters.ice", "op": "eq", "value": 0},
        template_id="p2-sa-64-dark-depths-state-trigger-v1",
        effect={"op": "p2_sa_64_dark_depths_marit_lage", "p2_sa_64_version": 1},
        mechanics=("p2-sa-64", "cr-603-8-state-trigger", "legendary-token"),
        dependencies=DARK_DEPTHS_STATE_TRIGGER_DEPS,
        reason="Dark Depths requires a CR 603.8 state trigger creating Marit Lage if sacrificed.",
        expected_prefix="When Dark Depths has no ice counters on it, sacrifice it.",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=DARK_DEPTHS_NAME,
        expected_node_count=3,
        specs_by_index={1: remove_spec, 2: state_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_desert_warfare_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return_spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="zone.change",
        event_condition={"field": "to_zone", "op": "eq", "value": "graveyard"},
        template_id="p2-sa-64-desert-warfare-delayed-return-v1",
        effect={"op": "p2_sa_64_desert_warfare_return_desert", "p2_sa_64_version": 1},
        mechanics=("p2-sa-64", "cr-603-7-delayed-trigger", "graveyard-return"),
        dependencies=DESERT_WARFARE_RETURN_DEPS,
        reason="Desert Warfare requires a delayed end-step return trigger for sacrificed/milled/discarded Deserts.",
        expected_prefix="Whenever you sacrifice a Desert",
    )
    tokens_spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="step.begin",
        event_condition={"field": "step", "op": "eq", "value": "beginning_of_combat"},
        template_id="p2-sa-64-desert-warfare-sand-warriors-v1",
        effect={"op": "p2_sa_64_desert_warfare_sand_warriors", "p2_sa_64_version": 1},
        mechanics=("p2-sa-64", "cr-603-4-intervening-if", "cr-702-10a-haste"),
        dependencies=DESERT_WARFARE_TOKENS_DEPS,
        reason="Desert Warfare requires an intervening-if combat trigger creating Sand Warrior tokens with haste.",
        expected_prefix="At the beginning of combat on your turn, if you control five or more Deserts",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=DESERT_WARFARE_NAME,
        expected_node_count=2,
        specs_by_index={0: return_spec, 1: tokens_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_disa_the_restless_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    lhurgoyf_spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="zone.change",
        event_condition={"field": "to_zone", "op": "eq", "value": "graveyard"},
        template_id="p2-sa-64-disa-lhurgoyf-return-v1",
        effect={"op": "p2_sa_64_disa_lhurgoyf_return", "p2_sa_64_version": 1},
        mechanics=("p2-sa-64", "cr-603-6c-zone-change-trigger", "non-battlefield-graveyard-return"),
        dependencies=DISA_LHURGOYF_RETURN_DEPS,
        reason="Disa the Restless requires returning Lhurgoyf permanent cards put into graveyard from non-battlefield zones.",
        expected_prefix="Whenever a Lhurgoyf permanent card is put into your graveyard",
    )
    tarmogoyf_spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="damage.dealt",
        event_condition={"field": "is_combat", "op": "eq", "value": True},
        template_id="p2-sa-64-disa-tarmogoyf-token-v1",
        effect={"op": "p2_sa_64_disa_tarmogoyf_token", "p2_sa_64_version": 1},
        mechanics=("p2-sa-64", "cr-111-10-predefined-token", "cr-510-2-combat-damage"),
        dependencies=DISA_TARMOGOYF_TOKEN_DEPS,
        reason="Disa the Restless requires creating a Tarmogoyf token per player dealt combat damage.",
        expected_prefix="Whenever one or more creatures you control deal combat damage to a player",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=DISA_NAME,
        expected_node_count=2,
        specs_by_index={0: lhurgoyf_spec, 1: tarmogoyf_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_exterminator_magmarch_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    copy_spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="spell.cast",
        event_condition={"field": "controller", "op": "eq", "value": "$source.controller"},
        template_id="p2-sa-64-magmarch-copy-spell-v1",
        effect={"op": "p2_sa_64_magmarch_copy_spell", "p2_sa_64_version": 1},
        mechanics=("p2-sa-64", "cr-707-10-copying-spells", "cr-603-4-intervening-if"),
        dependencies=MAGMARCH_COPY_SPELL_DEPS,
        reason="Exterminator Magmarch requires copying single-target opponent nonland spells onto another opponent's permanent.",
        expected_prefix="Whenever you cast an instant or sorcery spell that targets only a single nonland permanent",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=MAGMARCH_NAME,
        expected_node_count=2,
        specs_by_index={0: copy_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_filigree_racer_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    jump_start_spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.attacks",
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        template_id="p2-sa-64-filigree-racer-jump-start-v1",
        effect={"op": "p2_sa_64_filigree_racer_jump_start", "p2_sa_64_version": 1},
        mechanics=("p2-sa-64", "cr-603-12-reflexive-trigger", "cr-702-133a-jump-start"),
        dependencies=FILIGREE_RACER_JUMP_START_DEPS,
        reason="Filigree Racer requires a reflexive energy payment granting jump-start to a graveyard instant or sorcery.",
        expected_prefix="Whenever this Vehicle attacks, you may pay {E}{E}.",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=FILIGREE_RACER_NAME,
        expected_node_count=3,
        specs_by_index={1: jump_start_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


P2_FACE_HANDLERS = (
    P2FaceHandler(
        face_names=frozenset({DARK_DEPTHS_NAME}),
        compile_fn=compile_dark_depths_faces,
        required_capabilities=tuple(
            dict.fromkeys((*DARK_DEPTHS_REMOVE_COUNTER_DEPS, *DARK_DEPTHS_STATE_TRIGGER_DEPS))
        ),
    ),
    P2FaceHandler(
        face_names=frozenset({DESERT_WARFARE_NAME}),
        compile_fn=compile_desert_warfare_faces,
        required_capabilities=tuple(
            dict.fromkeys((*DESERT_WARFARE_RETURN_DEPS, *DESERT_WARFARE_TOKENS_DEPS))
        ),
    ),
    P2FaceHandler(
        face_names=frozenset({DISA_NAME}),
        compile_fn=compile_disa_the_restless_faces,
        required_capabilities=tuple(
            dict.fromkeys((*DISA_LHURGOYF_RETURN_DEPS, *DISA_TARMOGOYF_TOKEN_DEPS))
        ),
    ),
    P2FaceHandler(
        face_names=frozenset({MAGMARCH_NAME}),
        compile_fn=compile_exterminator_magmarch_faces,
        required_capabilities=MAGMARCH_COPY_SPELL_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({FILIGREE_RACER_NAME}),
        compile_fn=compile_filigree_racer_faces,
        required_capabilities=FILIGREE_RACER_JUMP_START_DEPS,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "compile_dark_depths_faces",
    "compile_desert_warfare_faces",
    "compile_disa_the_restless_faces",
    "compile_exterminator_magmarch_faces",
    "compile_filigree_racer_faces",
]
