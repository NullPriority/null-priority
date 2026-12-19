"""P2 auto-discovered face compiler handlers for ``quorune/rules/p2_sa_72.py``.

Wires only the residual nodes of the six Stage A ``sa-72`` cards to ``exact=True``
with fail-closed ``explicit_capabilities_gate`` checks, leaving every already-exact
node completely untouched:

1. Finale of Promise — node 0 (cast instant/sorcery MV <= X, exile, copy twice if X >= 10)
2. Forger's Foundry — node 0 (mana ability w/ delayed exile), node 1 (linked free-cast)
3. Gonti, Canny Acquisitor — node 0 (foreign spell discount), node 1 (combat exile play)
4. Graywater's Fixer — node 0 (graveyard outlaw creatures gain encore MV)
5. Hazezon, Shaper of Sand — node 1 (play Deserts from graveyard), node 2 (ETB tokens);
   keeps node 0 (Desertwalk) exact and untouched
6. Heartless Conscription — node 0 (exile all creatures, play w/ any mana, exile self)
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ..rules.p2_sa_72 import (
    FINALE_OF_PROMISE_DEPS,
    FORGERS_FOUNDRY_DEPS,
    GONTI_CANNY_ACQUISITOR_DEPS,
    GRAYWATERS_FIXER_DEPS,
    HAZEZON_SHAPER_OF_SAND_DEPS,
    HEARTLESS_CONSCRIPTION_DEPS,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

FINALE_OF_PROMISE_NAME = "Finale of Promise"
FORGERS_FOUNDRY_NAME = "Forger's Foundry"
GONTI_CANNY_ACQUISITOR_NAME = "Gonti, Canny Acquisitor"
GRAYWATERS_FIXER_NAME = "Graywater's Fixer"
HAZEZON_SHAPER_OF_SAND_NAME = "Hazezon, Shaper of Sand"
HEARTLESS_CONSCRIPTION_NAME = "Heartless Conscription"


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


def compile_finale_of_promise_faces(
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
        template_id="p2-sa-72-finale-of-promise-v1",
        effect={"op": "p2_sa_72_finale_of_promise", "p2_sa_72_version": 1},
        mechanics=("p2-sa-72", "cr-107-3b-free-cast-x-zero", "cr-707-10-copy-spell"),
        dependencies=FINALE_OF_PROMISE_DEPS,
        reason="Finale of Promise casts target instant/sorcery (MV <= X) from graveyard without paying mana costs, exiles them instead of graveyard, and copies twice if X >= 10.",
        expected_prefix="You may cast up to one target instant card and/or up to one target sorcery card",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=FINALE_OF_PROMISE_NAME,
        expected_node_count=1,
        specs_by_index={0: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_forgers_foundry_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    mana_spec = _NodeWireSpec(
        kind="mana_ability",
        active_zone="battlefield",
        event="activate",
        template_id="p2-sa-72-forgers-foundry-mana-v1",
        effect={"op": "p2_sa_72_forgers_foundry_mana", "p2_sa_72_version": 1},
        mechanics=("p2-sa-72", "cr-603-7-delayed-trigger", "cr-605-3b-mana-ability"),
        dependencies=FORGERS_FOUNDRY_DEPS,
        reason="Forger's Foundry adds {U} with a delayed trigger allowing exile of an instant/sorcery spell with mana value 3 or less spent with that mana.",
        expected_prefix="{T}: Add {U}. When you spend this mana to cast an instant or sorcery spell",
    )
    act_spec = _NodeWireSpec(
        kind="activated_ability",
        active_zone="battlefield",
        event="activate",
        template_id="p2-sa-72-forgers-foundry-free-cast-v1",
        effect={"op": "p2_sa_72_forgers_foundry_free_cast", "p2_sa_72_version": 1},
        mechanics=("p2-sa-72", "cr-602-5d-sorcery-activation", "cr-607-2a-linked-abilities"),
        dependencies=FORGERS_FOUNDRY_DEPS,
        reason="Forger's Foundry lets you free-cast any number of linked exiled cards as a sorcery.",
        expected_prefix="{3}{U}{U}, {T}: You may cast any number of spells from among cards exiled",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=FORGERS_FOUNDRY_NAME,
        expected_node_count=2,
        specs_by_index={0: mana_spec, 1: act_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_gonti_canny_acquisitor_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    static_spec = _NodeWireSpec(
        kind="static_ability",
        active_zone="battlefield",
        event="continuous",
        template_id="p2-sa-72-gonti-canny-acquisitor-discount-v1",
        effect={"op": "p2_sa_72_gonti_canny_acquisitor_discount", "p2_sa_72_version": 1},
        mechanics=("p2-sa-72", "cr-601-2f-cost-reduction"),
        dependencies=GONTI_CANNY_ACQUISITOR_DEPS,
        reason="Gonti, Canny Acquisitor reduces the generic cost of spells you cast but don't own by {1}.",
        expected_prefix="Spells you cast but don't own cost {1} less to cast.",
    )
    trigger_spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="damage.dealt",
        event_condition={"field": "controller", "op": "eq", "value": "$source.controller"},
        template_id="p2-sa-72-gonti-canny-acquisitor-trigger-v1",
        effect={"op": "p2_sa_72_gonti_canny_acquisitor_trigger", "p2_sa_72_version": 1},
        mechanics=("p2-sa-72", "cr-406-3-face-down-exile", "cr-510-3a-combat-damage-trigger"),
        dependencies=GONTI_CANNY_ACQUISITOR_DEPS,
        reason="Gonti, Canny Acquisitor looks at and exiles the top card of each damaged player's library face down with play permission and any-type mana.",
        expected_prefix="Whenever one or more creatures you control deal combat damage to a player",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=GONTI_CANNY_ACQUISITOR_NAME,
        expected_node_count=2,
        specs_by_index={0: static_spec, 1: trigger_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_graywaters_fixer_faces(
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
        template_id="p2-sa-72-graywaters-fixer-v1",
        effect={"op": "p2_sa_72_graywaters_fixer", "p2_sa_72_version": 1},
        mechanics=("p2-sa-72", "cr-700-12-outlaw", "cr-702-141a-encore"),
        dependencies=GRAYWATERS_FIXER_DEPS,
        reason="Graywater's Fixer grants encore {X} (where X is mana value) to each outlaw creature card in your graveyard.",
        expected_prefix="Each outlaw creature card in your graveyard has encore {X}",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=GRAYWATERS_FIXER_NAME,
        expected_node_count=1,
        specs_by_index={0: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_hazezon_shaper_of_sand_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    static_spec = _NodeWireSpec(
        kind="static_ability",
        active_zone="battlefield",
        event="continuous",
        template_id="p2-sa-72-hazezon-shaper-of-sand-static-v1",
        effect={"op": "p2_sa_72_hazezon_shaper_of_sand_static", "p2_sa_72_version": 1},
        mechanics=("p2-sa-72", "cr-305-1-play-land-graveyard", "cr-205-3i-desert"),
        dependencies=HAZEZON_SHAPER_OF_SAND_DEPS,
        reason="Hazezon, Shaper of Sand lets you play Desert lands from your graveyard following normal timing and land-play limits.",
        expected_prefix="You may play Desert lands from your graveyard.",
    )
    trigger_spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="permanent.enter",
        event_condition={"field": "controller", "op": "eq", "value": "$source.controller"},
        template_id="p2-sa-72-hazezon-shaper-of-sand-trigger-v1",
        effect={"op": "p2_sa_72_hazezon_shaper_of_sand_trigger", "p2_sa_72_version": 1},
        mechanics=("p2-sa-72", "cr-205-3i-desert", "cr-111-10-creature-tokens"),
        dependencies=HAZEZON_SHAPER_OF_SAND_DEPS,
        reason="Hazezon, Shaper of Sand creates two 1/1 red, green, and white Sand Warrior tokens whenever a Desert you control enters.",
        expected_prefix="Whenever a Desert you control enters, create two 1/1",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=HAZEZON_SHAPER_OF_SAND_NAME,
        expected_node_count=3,
        specs_by_index={1: static_spec, 2: trigger_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_heartless_conscription_faces(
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
        template_id="p2-sa-72-heartless-conscription-v1",
        effect={"op": "p2_sa_72_heartless_conscription", "p2_sa_72_version": 1},
        mechanics=("p2-sa-72", "cr-406-5-exile-play", "cr-608-2h-exile-self"),
        dependencies=HEARTLESS_CONSCRIPTION_DEPS,
        reason="Heartless Conscription exiles all creatures, grants play permission with any-type mana while exiled, and exiles itself.",
        expected_prefix="Exile all creatures. For each card exiled this way",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=HEARTLESS_CONSCRIPTION_NAME,
        expected_node_count=1,
        specs_by_index={0: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


P2_FACE_HANDLERS = (
    P2FaceHandler(
        face_names=frozenset({FINALE_OF_PROMISE_NAME}),
        compile_fn=compile_finale_of_promise_faces,
        required_capabilities=FINALE_OF_PROMISE_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({FORGERS_FOUNDRY_NAME}),
        compile_fn=compile_forgers_foundry_faces,
        required_capabilities=FORGERS_FOUNDRY_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({GONTI_CANNY_ACQUISITOR_NAME}),
        compile_fn=compile_gonti_canny_acquisitor_faces,
        required_capabilities=GONTI_CANNY_ACQUISITOR_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({GRAYWATERS_FIXER_NAME}),
        compile_fn=compile_graywaters_fixer_faces,
        required_capabilities=GRAYWATERS_FIXER_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({HAZEZON_SHAPER_OF_SAND_NAME}),
        compile_fn=compile_hazezon_shaper_of_sand_faces,
        required_capabilities=HAZEZON_SHAPER_OF_SAND_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({HEARTLESS_CONSCRIPTION_NAME}),
        compile_fn=compile_heartless_conscription_faces,
        required_capabilities=HEARTLESS_CONSCRIPTION_DEPS,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "compile_finale_of_promise_faces",
    "compile_forgers_foundry_faces",
    "compile_gonti_canny_acquisitor_faces",
    "compile_graywaters_fixer_faces",
    "compile_hazezon_shaper_of_sand_faces",
    "compile_heartless_conscription_faces",
]
