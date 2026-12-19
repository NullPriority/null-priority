"""P2 auto-discovered face compiler handlers for ``quorune/rules/p2_sa_70.py``.

Wires only the residual nodes of the six Stage A ``sa-70`` cards to ``exact=True``
with fail-closed ``explicit_capabilities_gate`` checks, leaving every already-exact
node completely untouched:

1. Aetherborn Marauder — node 1 (ETB move +1/+1 counters); keeps Flying, lifelink exact
2. Arcane Bombardment — node 0 (first instant/sorcery exile random, copy, free-cast)
3. Back in Town — node 0 (return X target outlaw creature cards)
4. Bladegriff Prototype — node 1 (combat damage opponent-chosen destroy); keeps Flying exact
5. Bloodthirsty Adversary — node 1 (ETB pay {2}{R}* reflexive trigger); keeps Haste exact
6. Cataclysmic Prospecting — node 0 (X damage each creature, Desert mana Treasures)
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ..rules.p2_sa_70 import (
    AETHERBORN_MARAUDER_DEPS,
    ARCANE_BOMBARDMENT_DEPS,
    BACK_IN_TOWN_DEPS,
    BLADEGRIFF_PROTOTYPE_DEPS,
    BLOODTHIRSTY_ADVERSARY_DEPS,
    CATACLYSMIC_PROSPECTING_DEPS,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

AETHERBORN_MARAUDER_NAME = "Aetherborn Marauder"
ARCANE_BOMBARDMENT_NAME = "Arcane Bombardment"
BACK_IN_TOWN_NAME = "Back in Town"
BLADEGRIFF_PROTOTYPE_NAME = "Bladegriff Prototype"
BLOODTHIRSTY_ADVERSARY_NAME = "Bloodthirsty Adversary"
CATACLYSMIC_PROSPECTING_NAME = "Cataclysmic Prospecting"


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


def compile_aetherborn_marauder_faces(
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
        template_id="p2-sa-70-aetherborn-marauder-etb-v1",
        effect={"op": "p2_sa_70_aetherborn_marauder_etb", "p2_sa_70_version": 1},
        mechanics=("p2-sa-70", "cr-122-5-moving-counters", "cr-704-5g-lethal-damage"),
        dependencies=AETHERBORN_MARAUDER_DEPS,
        reason="Aetherborn Marauder moves any number of +1/+1 counters from other permanents you control onto itself.",
        expected_prefix="When this creature enters, move any number of +1/+1 counters",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=AETHERBORN_MARAUDER_NAME,
        expected_node_count=2,
        specs_by_index={1: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_arcane_bombardment_faces(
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
        event_condition={"field": "caster", "op": "eq", "value": "$source.controller"},
        template_id="p2-sa-70-arcane-bombardment-trigger-v1",
        effect={"op": "p2_sa_70_arcane_bombardment_trigger", "p2_sa_70_version": 1},
        mechanics=("p2-sa-70", "cr-607-2a-linked-abilities", "cr-707-12-copy-card-free-cast"),
        dependencies=ARCANE_BOMBARDMENT_DEPS,
        reason="Arcane Bombardment exiles a random instant/sorcery from graveyard and copies/free-casts linked exiled cards.",
        expected_prefix="Whenever you cast your first instant or sorcery spell each turn",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=ARCANE_BOMBARDMENT_NAME,
        expected_node_count=1,
        specs_by_index={0: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_back_in_town_faces(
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
        template_id="p2-sa-70-back-in-town-v1",
        effect={"op": "p2_sa_70_back_in_town", "p2_sa_70_version": 1},
        mechanics=("p2-sa-70", "cr-700-12-outlaw", "graveyard-reanimate-x-targets"),
        dependencies=BACK_IN_TOWN_DEPS,
        reason="Back in Town returns X target outlaw creature cards from your graveyard to the battlefield.",
        expected_prefix="Return X target outlaw creature cards from your graveyard",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=BACK_IN_TOWN_NAME,
        expected_node_count=1,
        specs_by_index={0: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_bladegriff_prototype_faces(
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
        template_id="p2-sa-70-bladegriff-prototype-trigger-v1",
        effect={"op": "p2_sa_70_bladegriff_prototype_trigger", "p2_sa_70_version": 1},
        mechanics=("p2-sa-70", "cr-115-1d-opponent-chooses-target", "cr-800-4a-player-leaves-game"),
        dependencies=BLADEGRIFF_PROTOTYPE_DEPS,
        reason="Bladegriff Prototype destroys a nonland permanent of the damaged player's choice controlled by an opponent.",
        expected_prefix="Whenever this creature deals combat damage to a player, destroy target nonland permanent",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=BLADEGRIFF_PROTOTYPE_NAME,
        expected_node_count=2,
        specs_by_index={1: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_bloodthirsty_adversary_faces(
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
        template_id="p2-sa-70-bloodthirsty-adversary-etb-v1",
        effect={"op": "p2_sa_70_bloodthirsty_adversary_etb", "p2_sa_70_version": 1},
        mechanics=("p2-sa-70", "cr-603-12-reflexive-trigger", "cr-707-12-copy-card-free-cast"),
        dependencies=BLOODTHIRSTY_ADVERSARY_DEPS,
        reason="Bloodthirsty Adversary uses a reflexive trigger when {2}{R} is paid one or more times.",
        expected_prefix="When this creature enters, you may pay {2}{R} any number of times",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=BLOODTHIRSTY_ADVERSARY_NAME,
        expected_node_count=2,
        specs_by_index={1: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_cataclysmic_prospecting_faces(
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
        template_id="p2-sa-70-cataclysmic-prospecting-v1",
        effect={"op": "p2_sa_70_cataclysmic_prospecting", "p2_sa_70_version": 1},
        mechanics=("p2-sa-70", "cr-107-3a-x-spell", "cr-111-10a-treasure-token"),
        dependencies=CATACLYSMIC_PROSPECTING_DEPS,
        reason="Cataclysmic Prospecting deals X damage to each creature and creates tapped Treasures per Desert mana spent.",
        expected_prefix="Cataclysmic Prospecting deals X damage to each creature",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=CATACLYSMIC_PROSPECTING_NAME,
        expected_node_count=1,
        specs_by_index={0: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


P2_FACE_HANDLERS = (
    P2FaceHandler(
        face_names=frozenset({AETHERBORN_MARAUDER_NAME}),
        compile_fn=compile_aetherborn_marauder_faces,
        required_capabilities=AETHERBORN_MARAUDER_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({ARCANE_BOMBARDMENT_NAME}),
        compile_fn=compile_arcane_bombardment_faces,
        required_capabilities=ARCANE_BOMBARDMENT_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({BACK_IN_TOWN_NAME}),
        compile_fn=compile_back_in_town_faces,
        required_capabilities=BACK_IN_TOWN_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({BLADEGRIFF_PROTOTYPE_NAME}),
        compile_fn=compile_bladegriff_prototype_faces,
        required_capabilities=BLADEGRIFF_PROTOTYPE_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({BLOODTHIRSTY_ADVERSARY_NAME}),
        compile_fn=compile_bloodthirsty_adversary_faces,
        required_capabilities=BLOODTHIRSTY_ADVERSARY_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({CATACLYSMIC_PROSPECTING_NAME}),
        compile_fn=compile_cataclysmic_prospecting_faces,
        required_capabilities=CATACLYSMIC_PROSPECTING_DEPS,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "compile_aetherborn_marauder_faces",
    "compile_arcane_bombardment_faces",
    "compile_back_in_town_faces",
    "compile_bladegriff_prototype_faces",
    "compile_bloodthirsty_adversary_faces",
    "compile_cataclysmic_prospecting_faces",
]
