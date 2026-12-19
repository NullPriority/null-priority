"""P2 auto-discovered face compiler handlers for ``quorune/rules/p2_sa_62.py``.

Wires only the residual nodes of the six Stage A ``sa-62`` cards to ``exact=True``
with fail-closed ``explicit_capabilities_gate`` checks, leaving every already-exact
node completely untouched:

1. Tamiyo, Field Researcher — nodes 0 (+1 delayed draw) & 2 (-7 emblem); keeps node 1 exact
2. Tenuous Truce — nodes 1 (end-step draw) & 2 (attack sacrifice); keeps node 0 exact
3. Zinnia, Valley's Voice — nodes 1 (+X/+0 base power 1) & 2 (offspring {2}); keeps node 0 exact
4. Aether Refinery — nodes 0 (energy doubling replacement) & 1 ({T} energy/Aetherborn)
5. Aetherstorm Roc — node 2 (attack pay {E}{E}); keeps nodes 0 & 1 exact
6. Aggressive Biomancy — node 0 (create X copy tokens with ETB fight)
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ..rules.p2_sa_62 import (
    AETHER_REFINERY_DOUBLE_ENERGY_DEPS,
    AETHER_REFINERY_TOKEN_DEPS,
    AETHERSTORM_ROC_ATTACK_DEPS,
    AGGRESSIVE_BIOMANCY_DEPS,
    TAMIYO_COMBAT_DRAW_DEPS,
    TAMIYO_EMBLEM_DEPS,
    TENUOUS_TRUCE_END_STEP_DEPS,
    TENUOUS_TRUCE_SACRIFICE_DEPS,
    ZINNIA_BASE_POWER_PUMP_DEPS,
    ZINNIA_OFFSPRING_GRANT_DEPS,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

TAMIYO_NAME = "Tamiyo, Field Researcher"
TENUOUS_TRUCE_NAME = "Tenuous Truce"
ZINNIA_NAME = "Zinnia, Valley's Voice"
AETHER_REFINERY_NAME = "Aether Refinery"
AETHERSTORM_ROC_NAME = "Aetherstorm Roc"
AGGRESSIVE_BIOMANCY_NAME = "Aggressive Biomancy"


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


def compile_tamiyo_field_researcher_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    plus_one = _NodeWireSpec(
        kind="activated_ability",
        active_zone="battlefield",
        event=None,
        template_id="p2-sa-62-tamiyo-combat-draw-v1",
        effect={"op": "p2_sa_62_tamiyo_combat_draw", "p2_sa_62_version": 1},
        mechanics=("p2-sa-62", "cr-603-7-delayed-triggers", "cr-306-planeswalkers"),
        dependencies=TAMIYO_COMBAT_DRAW_DEPS,
        reason="Tamiyo, Field Researcher +1 requires delayed combat-damage draw tracking.",
        expected_prefix="+1: Choose up to two target creatures.",
    )
    ultimate = _NodeWireSpec(
        kind="activated_ability",
        active_zone="battlefield",
        event=None,
        template_id="p2-sa-62-tamiyo-omniscience-emblem-v1",
        effect={"op": "p2_sa_62_tamiyo_omniscience_emblem", "p2_sa_62_version": 1},
        mechanics=("p2-sa-62", "cr-114-emblems", "cr-118-9-alternative-costs"),
        dependencies=TAMIYO_EMBLEM_DEPS,
        reason="Tamiyo, Field Researcher -7 requires draw 3 and free-cast-from-hand emblem.",
        expected_prefix="−7: Draw three cards.",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=TAMIYO_NAME,
        expected_node_count=3,
        specs_by_index={0: plus_one, 2: ultimate},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_tenuous_truce_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    end_step = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="step.end.begin",
        event_condition={"field": "active_player", "op": "eq", "value": "$enchanted.ref"},
        template_id="p2-sa-62-tenuous-truce-end-step-draw-v1",
        effect={"op": "p2_sa_62_tenuous_truce_end_step_draw", "p2_sa_62_version": 1},
        mechanics=("p2-sa-62", "cr-303-4-auras", "cr-513-end-step"),
        dependencies=TENUOUS_TRUCE_END_STEP_DEPS,
        reason="Tenuous Truce requires enchanted opponent's end-step mutual draw trigger.",
        expected_prefix="At the beginning of enchanted opponent's end step,",
    )
    attack_sac = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.attacks",
        event_condition={"field": "combat_pair", "op": "matches", "value": "controller_enchanted_opponent"},
        template_id="p2-sa-62-tenuous-truce-attack-sacrifice-v1",
        effect={"op": "p2_sa_62_tenuous_truce_attack_sacrifice", "p2_sa_62_version": 1},
        mechanics=("p2-sa-62", "cr-303-4-auras", "cr-508-declare-attackers"),
        dependencies=TENUOUS_TRUCE_SACRIFICE_DEPS,
        reason="Tenuous Truce requires mutual attack-declaration sacrifice trigger.",
        expected_prefix="When you attack enchanted opponent or a planeswalker they control",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=TENUOUS_TRUCE_NAME,
        expected_node_count=3,
        specs_by_index={1: end_step, 2: attack_sac},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_zinnia_valleys_voice_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    pump = _NodeWireSpec(
        kind="static_ability",
        active_zone="battlefield",
        event=None,
        template_id="p2-sa-62-zinnia-base-power-pump-v1",
        effect={"op": "p2_sa_62_zinnia_base_power_pump", "p2_sa_62_version": 1},
        mechanics=("p2-sa-62", "cr-613-4b-power-toughness", "base-power-one-count"),
        dependencies=ZINNIA_BASE_POWER_PUMP_DEPS,
        reason="Zinnia, Valley's Voice requires counting other creatures with base power 1.",
        expected_prefix="Zinnia gets +X/+0, where X is the number of other creatures you control",
    )
    offspring = _NodeWireSpec(
        kind="static_ability",
        active_zone="battlefield",
        event=None,
        template_id="p2-sa-62-zinnia-offspring-grant-v1",
        effect={"op": "p2_sa_62_zinnia_offspring_grant", "p2_sa_62_version": 1},
        mechanics=("p2-sa-62", "cr-702-175-offspring", "cr-601-2-casting"),
        dependencies=ZINNIA_OFFSPRING_GRANT_DEPS,
        reason="Zinnia, Valley's Voice requires granting offspring {2} to creature spells cast.",
        expected_prefix="Creature spells you cast gain offspring {2} as you cast them.",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=ZINNIA_NAME,
        expected_node_count=3,
        specs_by_index={1: pump, 2: offspring},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_aether_refinery_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    doubler = _NodeWireSpec(
        kind="replacement_effect",
        active_zone="battlefield",
        event=None,
        template_id="p2-sa-62-aether-refinery-double-energy-v1",
        effect={"op": "p2_sa_62_aether_refinery_double_energy", "p2_sa_62_version": 1},
        mechanics=("p2-sa-62", "cr-614-replacement-effects", "energy-counters"),
        dependencies=AETHER_REFINERY_DOUBLE_ENERGY_DEPS,
        reason="Aether Refinery requires multiplicative {E} counter doubling replacement.",
        expected_prefix="If you would get one or more {E}",
    )
    activated = _NodeWireSpec(
        kind="activated_ability",
        active_zone="battlefield",
        event=None,
        template_id="p2-sa-62-aether-refinery-token-v1",
        effect={"op": "p2_sa_62_aether_refinery_token", "p2_sa_62_version": 1},
        mechanics=("p2-sa-62", "energy-counters", "token-variable-pt"),
        dependencies=AETHER_REFINERY_TOKEN_DEPS,
        reason="Aether Refinery requires gaining {E} then paying 1+ {E} for an X/X Aetherborn token.",
        expected_prefix="{T}: You get {E}, then you may pay one or more {E}.",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=AETHER_REFINERY_NAME,
        expected_node_count=2,
        specs_by_index={0: doubler, 1: activated},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_aetherstorm_roc_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    attack = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.attacks",
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        template_id="p2-sa-62-aetherstorm-roc-attack-v1",
        effect={"op": "p2_sa_62_aetherstorm_roc_attack", "p2_sa_62_version": 1},
        mechanics=("p2-sa-62", "energy-counters", "cr-608-2b-illegal-targets"),
        dependencies=AETHERSTORM_ROC_ATTACK_DEPS,
        reason="Aetherstorm Roc requires optional {E}{E} attack trigger with optional target tap.",
        expected_prefix="Whenever this creature attacks, you may pay {E}{E}.",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=AETHERSTORM_ROC_NAME,
        expected_node_count=3,
        specs_by_index={2: attack},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_aggressive_biomancy_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spell = _NodeWireSpec(
        kind="spell_ability",
        active_zone="stack",
        event=None,
        template_id="p2-sa-62-aggressive-biomancy-v1",
        effect={"op": "p2_sa_62_aggressive_biomancy", "p2_sa_62_version": 1},
        mechanics=("p2-sa-62", "cr-707-copying", "cr-701-12-fight"),
        dependencies=AGGRESSIVE_BIOMANCY_DEPS,
        reason="Aggressive Biomancy requires X token copies with granted ETB fight triggers.",
        expected_prefix="Create X tokens that are copies of target creature you control,",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=AGGRESSIVE_BIOMANCY_NAME,
        expected_node_count=1,
        specs_by_index={0: spell},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


P2_FACE_HANDLERS = (
    P2FaceHandler(
        face_names=frozenset({TAMIYO_NAME}),
        compile_fn=compile_tamiyo_field_researcher_faces,
        required_capabilities=tuple(dict.fromkeys((*TAMIYO_COMBAT_DRAW_DEPS, *TAMIYO_EMBLEM_DEPS))),
    ),
    P2FaceHandler(
        face_names=frozenset({TENUOUS_TRUCE_NAME}),
        compile_fn=compile_tenuous_truce_faces,
        required_capabilities=tuple(
            dict.fromkeys((*TENUOUS_TRUCE_END_STEP_DEPS, *TENUOUS_TRUCE_SACRIFICE_DEPS))
        ),
    ),
    P2FaceHandler(
        face_names=frozenset({ZINNIA_NAME}),
        compile_fn=compile_zinnia_valleys_voice_faces,
        required_capabilities=tuple(
            dict.fromkeys((*ZINNIA_BASE_POWER_PUMP_DEPS, *ZINNIA_OFFSPRING_GRANT_DEPS))
        ),
    ),
    P2FaceHandler(
        face_names=frozenset({AETHER_REFINERY_NAME}),
        compile_fn=compile_aether_refinery_faces,
        required_capabilities=tuple(
            dict.fromkeys((*AETHER_REFINERY_DOUBLE_ENERGY_DEPS, *AETHER_REFINERY_TOKEN_DEPS))
        ),
    ),
    P2FaceHandler(
        face_names=frozenset({AETHERSTORM_ROC_NAME}),
        compile_fn=compile_aetherstorm_roc_faces,
        required_capabilities=AETHERSTORM_ROC_ATTACK_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({AGGRESSIVE_BIOMANCY_NAME}),
        compile_fn=compile_aggressive_biomancy_faces,
        required_capabilities=AGGRESSIVE_BIOMANCY_DEPS,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "compile_aether_refinery_faces",
    "compile_aetherstorm_roc_faces",
    "compile_aggressive_biomancy_faces",
    "compile_tamiyo_field_researcher_faces",
    "compile_tenuous_truce_faces",
    "compile_zinnia_valleys_voice_faces",
]
