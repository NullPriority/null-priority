"""Auto-discovered P2 compiler wiring for Stage A wave ``sa-52``.

Wires the residual nodes of all six ``sa-52`` cards to ``status="exact"`` under
strict fail-closed ``explicit_capabilities_gate`` checks while preserving every
already-exact node untouched:

1. Gate to the Afterlife — node 0 exact (kept); node 1 activated multi-zone search
2. God-Pharaoh's Gift — node 0 begin-combat exile + 4/4 black Zombie token copy w/ haste
3. Lost Monarch of Ifnir — nodes 0..2 exact (kept); node 3 second-main intervening-if trigger
4. Nissa, Worldsoul Speaker — node 0 exact (kept); node 1 eight-{E} permanent alt cost
5. On Wings of Gold — node 0 Zombie/token +1/+1 & flying anthem; node 1 exact (kept)
6. Peema Aether-Seer — node 0 ETB energy = greatest power; node 1 exact (kept)
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

GATE_TO_THE_AFTERLIFE_NAME = "Gate to the Afterlife"
GOD_PHARAOHS_GIFT_NAME = "God-Pharaoh's Gift"
LOST_MONARCH_OF_IFNIR_NAME = "Lost Monarch of Ifnir"
NISSA_WORLDSOUL_SPEAKER_NAME = "Nissa, Worldsoul Speaker"
ON_WINGS_OF_GOLD_NAME = "On Wings of Gold"
PEEMA_AETHER_SEER_NAME = "Peema Aether-Seer"

CAP_GATE_TO_THE_AFTERLIFE = "activation.search_multi_zone.named_god_pharaohs_gift_six_creatures"
CAP_GOD_PHARAOHS_GIFT = "trigger.begin_combat.exile_gy_creature_token_copy_4_4_black_zombie_haste"
CAP_LOST_MONARCH_OF_IFNIR = "trigger.second_main.zombie_combat_damage_mill_three_return_creature"
CAP_NISSA_WORLDSOUL_SPEAKER = "casting.alternative_cost.eight_energy_for_permanent_spells"
CAP_ON_WINGS_OF_GOLD = "continuous.power_toughness_flying.controlled_zombie_or_token_anthem"
CAP_PEEMA_AETHER_SEER = "trigger.etb.energy_equal_greatest_power_controlled"

GATE_TO_THE_AFTERLIFE_DEPS = (
    CAP_GATE_TO_THE_AFTERLIFE,
    "activation.condition.public_query",
    "activation.source_zone_change.fixed",
    "zone.change.destination_replacement",
)
GOD_PHARAOHS_GIFT_DEPS = (
    CAP_GOD_PHARAOHS_GIFT,
    "token.creation.fixed_definition",
    "trigger.placement.apnap",
)
LOST_MONARCH_OF_IFNIR_DEPS = (
    CAP_LOST_MONARCH_OF_IFNIR,
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
NISSA_WORLDSOUL_SPEAKER_DEPS = (
    CAP_NISSA_WORLDSOUL_SPEAKER,
    "cost.energy.fixed_resolution_payment",
    "counter.producer.fixed_player_effect",
)
ON_WINGS_OF_GOLD_DEPS = (
    CAP_ON_WINGS_OF_GOLD,
    "combat.block.flying",
    "continuous.power_toughness.fixed_anthem",
)
PEEMA_AETHER_SEER_DEPS = (
    CAP_PEEMA_AETHER_SEER,
    "counter.producer.fixed_player_effect",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)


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
    expected_prefix: str
    event_condition: dict[str, Any] | None = None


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
            if not line.startswith(_norm(spec.expected_prefix)):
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
                    effects=(spec.effect,),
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


def compile_gate_to_the_afterlife_faces(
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
        template_id="p2-sa52-gate-to-the-afterlife-search-v1",
        effect={"op": "p2_sa52_gate_to_the_afterlife_search", "p2_sa52_version": 1},
        mechanics=("p2-sa-52", "cr-602-activating-abilities", "cr-701-23-shuffle"),
        dependencies=GATE_TO_THE_AFTERLIFE_DEPS,
        reason="Gate to the Afterlife requires six-creature GY condition and multi-zone named search.",
        expected_prefix="{2}, {T}, Sacrifice this artifact: Search your graveyard, hand, and/or library",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=GATE_TO_THE_AFTERLIFE_NAME,
        expected_node_count=2,
        specs_by_index={1: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_god_pharaohs_gift_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="step.begin",
        event_condition={"field": "step", "op": "eq", "value": "begin_combat"},
        template_id="p2-sa52-god-pharaohs-gift-token-copy-v1",
        effect={"op": "p2_sa52_god_pharaohs_gift_token_copy", "p2_sa52_version": 1},
        mechanics=("p2-sa-52", "cr-603-handling-triggered-abilities", "cr-707-9-copy-exceptions"),
        dependencies=GOD_PHARAOHS_GIFT_DEPS,
        reason="God-Pharaoh's Gift requires non-targeted GY exile and 4/4 black Zombie token copy with haste.",
        expected_prefix="At the beginning of combat on your turn, you may exile a creature card from your graveyard.",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=GOD_PHARAOHS_GIFT_NAME,
        expected_node_count=1,
        specs_by_index={0: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_lost_monarch_of_ifnir_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="phase.begin",
        event_condition={"field": "phase", "op": "eq", "value": "postcombat_main"},
        template_id="p2-sa52-lost-monarch-second-main-v1",
        effect={"op": "p2_sa52_lost_monarch_second_main", "p2_sa52_version": 1},
        mechanics=("p2-sa-52", "cr-603-4-intervening-if", "cr-701-13-mill"),
        dependencies=LOST_MONARCH_OF_IFNIR_DEPS,
        reason="Lost Monarch of Ifnir requires intervening-if second main mill-3 and optional creature return.",
        expected_prefix="At the beginning of your second main phase, if a player was dealt combat damage by a Zombie",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=LOST_MONARCH_OF_IFNIR_NAME,
        expected_node_count=4,
        specs_by_index={3: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_nissa_worldsoul_speaker_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="static_ability",
        active_zone="battlefield",
        event="continuous",
        template_id="p2-sa52-nissa-energy-alt-cost-v1",
        effect={"op": "p2_sa52_nissa_energy_alt_cost", "p2_sa52_version": 1},
        mechanics=("p2-sa-52", "cr-118-9-alternative-costs", "cr-122-1e-energy-counters"),
        dependencies=NISSA_WORLDSOUL_SPEAKER_DEPS,
        reason="Nissa, Worldsoul Speaker requires paying eight {E} as an alternative cost for permanent spells.",
        expected_prefix="You may pay eight {E} rather than pay the mana cost for permanent spells you cast.",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=NISSA_WORLDSOUL_SPEAKER_NAME,
        expected_node_count=2,
        specs_by_index={1: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_on_wings_of_gold_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="static_ability",
        active_zone="battlefield",
        event="continuous",
        template_id="p2-sa52-on-wings-of-gold-anthem-v1",
        effect={"op": "p2_sa52_on_wings_of_gold_anthem", "p2_sa52_version": 1},
        mechanics=("p2-sa-52", "cr-613-1f-abilities", "cr-613-4c-pt-modifiers"),
        dependencies=ON_WINGS_OF_GOLD_DEPS,
        reason="On Wings of Gold requires a Zombie-or-token +1/+1 and flying anthem.",
        expected_prefix="Creatures you control that are Zombies and/or tokens get +1/+1 and have flying.",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=ON_WINGS_OF_GOLD_NAME,
        expected_node_count=2,
        specs_by_index={0: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_peema_aether_seer_faces(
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
        template_id="p2-sa52-peema-aether-seer-etb-energy-v1",
        effect={"op": "p2_sa52_peema_aether_seer_etb_energy", "p2_sa52_version": 1},
        mechanics=("p2-sa-52", "cr-122-1e-energy-counters", "cr-603-handling-triggered-abilities"),
        dependencies=PEEMA_AETHER_SEER_DEPS,
        reason="Peema Aether-Seer requires ETB energy equal to greatest power among controlled creatures.",
        expected_prefix="When this creature enters, you get an amount of {E}",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=PEEMA_AETHER_SEER_NAME,
        expected_node_count=2,
        specs_by_index={0: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


P2_FACE_HANDLERS = (
    P2FaceHandler(
        face_names=frozenset({GATE_TO_THE_AFTERLIFE_NAME}),
        compile_fn=compile_gate_to_the_afterlife_faces,
        required_capabilities=GATE_TO_THE_AFTERLIFE_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({GOD_PHARAOHS_GIFT_NAME}),
        compile_fn=compile_god_pharaohs_gift_faces,
        required_capabilities=GOD_PHARAOHS_GIFT_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({LOST_MONARCH_OF_IFNIR_NAME}),
        compile_fn=compile_lost_monarch_of_ifnir_faces,
        required_capabilities=LOST_MONARCH_OF_IFNIR_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({NISSA_WORLDSOUL_SPEAKER_NAME}),
        compile_fn=compile_nissa_worldsoul_speaker_faces,
        required_capabilities=NISSA_WORLDSOUL_SPEAKER_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({ON_WINGS_OF_GOLD_NAME}),
        compile_fn=compile_on_wings_of_gold_faces,
        required_capabilities=ON_WINGS_OF_GOLD_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({PEEMA_AETHER_SEER_NAME}),
        compile_fn=compile_peema_aether_seer_faces,
        required_capabilities=PEEMA_AETHER_SEER_DEPS,
    ),
)

__all__ = [
    "CAP_GATE_TO_THE_AFTERLIFE",
    "CAP_GOD_PHARAOHS_GIFT",
    "CAP_LOST_MONARCH_OF_IFNIR",
    "CAP_NISSA_WORLDSOUL_SPEAKER",
    "CAP_ON_WINGS_OF_GOLD",
    "CAP_PEEMA_AETHER_SEER",
    "GATE_TO_THE_AFTERLIFE_DEPS",
    "GOD_PHARAOHS_GIFT_DEPS",
    "LOST_MONARCH_OF_IFNIR_DEPS",
    "NISSA_WORLDSOUL_SPEAKER_DEPS",
    "ON_WINGS_OF_GOLD_DEPS",
    "P2_FACE_HANDLERS",
    "PEEMA_AETHER_SEER_DEPS",
    "compile_gate_to_the_afterlife_faces",
    "compile_god_pharaohs_gift_faces",
    "compile_lost_monarch_of_ifnir_faces",
    "compile_nissa_worldsoul_speaker_faces",
    "compile_on_wings_of_gold_faces",
    "compile_peema_aether_seer_faces",
]
