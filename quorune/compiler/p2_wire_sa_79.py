"""P2 auto-discovered face compiler handlers for ``quorune/rules/p2_sa_79.py``.

Wires only the residual nodes of the six Stage A ``sa-79`` cards to ``exact=True``
with fail-closed ``explicit_capabilities_gate`` checks, leaving every already-exact
node completely untouched:

1. ED-E, Lonesome Eyebot — nodes 1, 2 (attack trigger & sac-draw); keeps Flying exact
2. Endurance Bobblehead — node 1 (sorcery-speed up-to-X indestructible); keeps mana ability exact
3. Expert-Level Safe — nodes 0, 1 (ETB face-down exile & secret-choice unlock)
4. Gary Clone — node 2 (attack pump for creatures named Gary Clone); keeps Squad {2} exact
5. Glowing One — nodes 1, 2 (combat rad counters & mill nonland life); keeps Deathtouch exact
6. Gunner Conscript — nodes 2, 3 (dies enchanted/equipped Junk); keeps Trample & static pump exact
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ..rules.p2_sa_79 import (
    EDE_LONESOME_EYEBOT_DEPS,
    ENDURANCE_BOBBLEHEAD_DEPS,
    EXPERT_LEVEL_SAFE_DEPS,
    GARY_CLONE_DEPS,
    GLOWING_ONE_DEPS,
    GUNNER_CONSCRIPT_DEPS,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

EDE_LONESOME_EYEBOT_NAME = "ED-E, Lonesome Eyebot"
ENDURANCE_BOBBLEHEAD_NAME = "Endurance Bobblehead"
EXPERT_LEVEL_SAFE_NAME = "Expert-Level Safe"
GARY_CLONE_NAME = "Gary Clone"
GLOWING_ONE_NAME = "Glowing One"
GUNNER_CONSCRIPT_NAME = "Gunner Conscript"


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


def compile_ede_lonesome_eyebot_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    attack_spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="player.attack",
        event_condition={"field": "attacker", "op": "eq", "value": "$source.controller"},
        template_id="p2-sa-79-ede-lonesome-eyebot-attack-v1",
        effect={"op": "p2_sa_79_ede_my_love", "p2_sa_79_version": 1},
        mechanics=("p2-sa-79", "cr-603-4-intervening-if", "quest-counter"),
        dependencies=EDE_LONESOME_EYEBOT_DEPS,
        reason="ED-E My Love uses an intervening-if check comparing attacking creatures to quest counters.",
        expected_prefix="ED-E My Love — Whenever you attack",
    )
    sac_spec = _NodeWireSpec(
        kind="activated_ability",
        active_zone="battlefield",
        event="activate",
        template_id="p2-sa-79-ede-lonesome-eyebot-sac-draw-v1",
        effect={"op": "p2_sa_79_ede_sacrifice_draw", "p2_sa_79_version": 1},
        mechanics=("p2-sa-79", "cr-121-1-draw", "quest-counter"),
        dependencies=EDE_LONESOME_EYEBOT_DEPS,
        reason="ED-E's activated sacrifice ability draws one card plus one for each quest counter on it.",
        expected_prefix="{2}, Sacrifice ED-E: Draw a card",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=EDE_LONESOME_EYEBOT_NAME,
        expected_node_count=3,
        specs_by_index={1: attack_spec, 2: sac_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_endurance_bobblehead_faces(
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
        template_id="p2-sa-79-endurance-bobblehead-pump-v1",
        effect={"op": "p2_sa_79_endurance_bobblehead_pump", "p2_sa_79_version": 1},
        mechanics=("p2-sa-79", "cr-602-5d-sorcery-speed", "cr-702-12a-indestructible"),
        dependencies=ENDURANCE_BOBBLEHEAD_DEPS,
        reason="Endurance Bobblehead locks X to Bobbleheads controlled at activation and grants +1/+0 and indestructible.",
        expected_prefix="{3}, {T}: Up to X target creatures you control",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=ENDURANCE_BOBBLEHEAD_NAME,
        expected_node_count=2,
        specs_by_index={1: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_expert_level_safe_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    etb_spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="permanent.enter.self",
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        template_id="p2-sa-79-expert-level-safe-etb-v1",
        effect={"op": "p2_sa_79_expert_level_safe_etb", "p2_sa_79_version": 1},
        mechanics=("p2-sa-79", "cr-406-3-face-down-exile", "cr-607-2a-linked-abilities"),
        dependencies=EXPERT_LEVEL_SAFE_DEPS,
        reason="Expert-Level Safe exiles top two cards face down linked to this instance.",
        expected_prefix="When this artifact enters, exile the top two cards",
    )
    act_spec = _NodeWireSpec(
        kind="activated_ability",
        active_zone="battlefield",
        event="activate",
        template_id="p2-sa-79-expert-level-safe-unlock-v1",
        effect={"op": "p2_sa_79_expert_level_safe_unlock", "p2_sa_79_version": 1},
        mechanics=("p2-sa-79", "cr-607-2a-linked-abilities", "secret-choice-reveal"),
        dependencies=EXPERT_LEVEL_SAFE_DEPS,
        reason="Expert-Level Safe compares simultaneous secret choices of 1, 2, or 3.",
        expected_prefix="{1}, {T}: You and target opponent each secretly choose",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=EXPERT_LEVEL_SAFE_NAME,
        expected_node_count=2,
        specs_by_index={0: etb_spec, 1: act_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_gary_clone_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.attacks",
        event_condition={"field": "attacker", "op": "eq", "value": "$source.ref"},
        template_id="p2-sa-79-gary-clone-attack-v1",
        effect={"op": "p2_sa_79_gary_clone_attack", "p2_sa_79_version": 1},
        mechanics=("p2-sa-79", "cr-508-3a-attack-trigger", "cr-613-4c-pt-modify"),
        dependencies=GARY_CLONE_DEPS,
        reason="Gary Clone grants +1/+0 until end of turn to each creature you control named Gary Clone when it attacks.",
        expected_prefix="Whenever this creature attacks, each creature you control named Gary Clone",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=GARY_CLONE_NAME,
        expected_node_count=3,
        specs_by_index={2: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_glowing_one_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    combat_spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="damage.dealt.self",
        event_condition={"field": "source", "op": "eq", "value": "$source.ref"},
        template_id="p2-sa-79-glowing-one-combat-rad-v1",
        effect={"op": "p2_sa_79_glowing_one_combat_rad", "p2_sa_79_version": 1},
        mechanics=("p2-sa-79", "cr-729-1-rad-counters", "cr-510-3a-combat-damage"),
        dependencies=GLOWING_ONE_DEPS,
        reason="Glowing One gives a damaged player four rad counters.",
        expected_prefix="Whenever this creature deals combat damage to a player, they get four rad counters",
    )
    mill_spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="library.mill.nonland",
        template_id="p2-sa-79-glowing-one-mill-life-v1",
        effect={"op": "p2_sa_79_glowing_one_mill_life", "p2_sa_79_version": 1},
        mechanics=("p2-sa-79", "cr-701-17a-mill", "cr-119-3-gain-life"),
        dependencies=GLOWING_ONE_DEPS,
        reason="Glowing One triggers once for each nonland card milled by any player to gain 1 life.",
        expected_prefix="Whenever a player mills a nonland card, you gain 1 life",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=GLOWING_ONE_NAME,
        expected_node_count=3,
        specs_by_index={1: combat_spec, 2: mill_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_gunner_conscript_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    enchanted_spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.dies.self",
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        template_id="p2-sa-79-gunner-conscript-dies-enchanted-v1",
        effect={"op": "p2_sa_79_gunner_conscript_dies_enchanted", "p2_sa_79_version": 1},
        mechanics=("p2-sa-79", "cr-603-10a-look-back-trigger", "cr-111-10a-junk-token"),
        dependencies=GUNNER_CONSCRIPT_DEPS,
        reason="Gunner Conscript creates a Junk token when it dies if it was enchanted.",
        expected_prefix="When this creature dies, if it was enchanted, create a Junk token",
    )
    equipped_spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.dies.self",
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        template_id="p2-sa-79-gunner-conscript-dies-equipped-v1",
        effect={"op": "p2_sa_79_gunner_conscript_dies_equipped", "p2_sa_79_version": 1},
        mechanics=("p2-sa-79", "cr-603-10a-look-back-trigger", "cr-111-10a-junk-token"),
        dependencies=GUNNER_CONSCRIPT_DEPS,
        reason="Gunner Conscript creates a Junk token when it dies if it was equipped.",
        expected_prefix="When this creature dies, if it was equipped, create a Junk token",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=GUNNER_CONSCRIPT_NAME,
        expected_node_count=4,
        specs_by_index={2: enchanted_spec, 3: equipped_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


P2_FACE_HANDLERS = (
    P2FaceHandler(
        face_names=frozenset({EDE_LONESOME_EYEBOT_NAME}),
        compile_fn=compile_ede_lonesome_eyebot_faces,
        required_capabilities=EDE_LONESOME_EYEBOT_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({ENDURANCE_BOBBLEHEAD_NAME}),
        compile_fn=compile_endurance_bobblehead_faces,
        required_capabilities=ENDURANCE_BOBBLEHEAD_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({EXPERT_LEVEL_SAFE_NAME}),
        compile_fn=compile_expert_level_safe_faces,
        required_capabilities=EXPERT_LEVEL_SAFE_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({GARY_CLONE_NAME}),
        compile_fn=compile_gary_clone_faces,
        required_capabilities=GARY_CLONE_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({GLOWING_ONE_NAME}),
        compile_fn=compile_glowing_one_faces,
        required_capabilities=GLOWING_ONE_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({GUNNER_CONSCRIPT_NAME}),
        compile_fn=compile_gunner_conscript_faces,
        required_capabilities=GUNNER_CONSCRIPT_DEPS,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "compile_ede_lonesome_eyebot_faces",
    "compile_endurance_bobblehead_faces",
    "compile_expert_level_safe_faces",
    "compile_gary_clone_faces",
    "compile_glowing_one_faces",
    "compile_gunner_conscript_faces",
]
