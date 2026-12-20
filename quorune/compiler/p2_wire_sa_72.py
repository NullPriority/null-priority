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
from typing import Any

from ..rules.p2_sa_72 import (
    FINALE_OF_PROMISE_DEPS,
    FORGERS_FOUNDRY_DEPS,
    GONTI_CANNY_ACQUISITOR_DEPS,
    GRAYWATERS_FIXER_DEPS,
    HAZEZON_SHAPER_OF_SAND_DEPS,
    HEARTLESS_CONSCRIPTION_DEPS,
)
from .p2_wire_helpers import NodeWireSpec, rewrite_residual_nodes
from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler

FINALE_OF_PROMISE_NAME = "Finale of Promise"
FORGERS_FOUNDRY_NAME = "Forger's Foundry"
GONTI_CANNY_ACQUISITOR_NAME = "Gonti, Canny Acquisitor"
GRAYWATERS_FIXER_NAME = "Graywater's Fixer"
HAZEZON_SHAPER_OF_SAND_NAME = "Hazezon, Shaper of Sand"
HEARTLESS_CONSCRIPTION_NAME = "Heartless Conscription"


def compile_finale_of_promise_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=FINALE_OF_PROMISE_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=0,
                kind="spell_ability",
                active_zone="stack",
                event="resolve",
                template_id="p2-sa-72-finale-of-promise-v1",
                effects=({"op": "p2_sa_72_finale_of_promise", "p2_sa_72_version": 1},),
                mechanics=("p2-sa-72", "cr-107-3b-free-cast-x-zero", "cr-707-10-copy-spell"),
                capability_deps=FINALE_OF_PROMISE_DEPS,
                reason="Finale of Promise casts target instant/sorcery (MV <= X) from graveyard without paying mana costs, exiles them instead of graveyard, and copies twice if X >= 10.",
                startswith="You may cast up to one target instant card and/or up to one target sorcery card",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=1,
        require_siblings_exact=True,
    )


def compile_forgers_foundry_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=FORGERS_FOUNDRY_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=0,
                kind="mana_ability",
                active_zone="battlefield",
                event="activate",
                template_id="p2-sa-72-forgers-foundry-mana-v1",
                effects=({"op": "p2_sa_72_forgers_foundry_mana", "p2_sa_72_version": 1},),
                mechanics=("p2-sa-72", "cr-603-7-delayed-trigger", "cr-605-3b-mana-ability"),
                capability_deps=FORGERS_FOUNDRY_DEPS,
                reason="Forger's Foundry adds {U} with a delayed trigger allowing exile of an instant/sorcery spell with mana value 3 or less spent with that mana.",
                startswith="{T}: Add {U}. When you spend this mana to cast an instant or sorcery spell",
            ),
            NodeWireSpec(
                node_index=1,
                kind="activated_ability",
                active_zone="battlefield",
                event="activate",
                template_id="p2-sa-72-forgers-foundry-free-cast-v1",
                effects=({"op": "p2_sa_72_forgers_foundry_free_cast", "p2_sa_72_version": 1},),
                mechanics=("p2-sa-72", "cr-602-5d-sorcery-activation", "cr-607-2a-linked-abilities"),
                capability_deps=FORGERS_FOUNDRY_DEPS,
                reason="Forger's Foundry lets you free-cast any number of linked exiled cards as a sorcery.",
                startswith="{3}{U}{U}, {T}: You may cast any number of spells from among cards exiled",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


def compile_gonti_canny_acquisitor_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=GONTI_CANNY_ACQUISITOR_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=0,
                kind="static_ability",
                active_zone="battlefield",
                event="continuous",
                template_id="p2-sa-72-gonti-canny-acquisitor-discount-v1",
                effects=({"op": "p2_sa_72_gonti_canny_acquisitor_discount", "p2_sa_72_version": 1},),
                mechanics=("p2-sa-72", "cr-601-2f-cost-reduction"),
                capability_deps=GONTI_CANNY_ACQUISITOR_DEPS,
                reason="Gonti, Canny Acquisitor reduces the generic cost of spells you cast but don't own by {1}.",
                startswith="Spells you cast but don't own cost {1} less to cast.",
            ),
            NodeWireSpec(
                node_index=1,
                kind="triggered_ability",
                active_zone="battlefield",
                event="damage.dealt",
                event_condition={"field": "controller", "op": "eq", "value": "$source.controller"},
                template_id="p2-sa-72-gonti-canny-acquisitor-trigger-v1",
                effects=({"op": "p2_sa_72_gonti_canny_acquisitor_trigger", "p2_sa_72_version": 1},),
                mechanics=("p2-sa-72", "cr-406-3-face-down-exile", "cr-510-3a-combat-damage-trigger"),
                capability_deps=GONTI_CANNY_ACQUISITOR_DEPS,
                reason="Gonti, Canny Acquisitor looks at and exiles the top card of each damaged player's library face down with play permission and any-type mana.",
                startswith="Whenever one or more creatures you control deal combat damage to a player",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


def compile_graywaters_fixer_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=GRAYWATERS_FIXER_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=0,
                kind="static_ability",
                active_zone="battlefield",
                event="continuous",
                template_id="p2-sa-72-graywaters-fixer-v1",
                effects=({"op": "p2_sa_72_graywaters_fixer", "p2_sa_72_version": 1},),
                mechanics=("p2-sa-72", "cr-700-12-outlaw", "cr-702-141a-encore"),
                capability_deps=GRAYWATERS_FIXER_DEPS,
                reason="Graywater's Fixer grants encore {X} (where X is mana value) to each outlaw creature card in your graveyard.",
                startswith="Each outlaw creature card in your graveyard has encore {X}",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=1,
        require_siblings_exact=True,
    )


def compile_hazezon_shaper_of_sand_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=HAZEZON_SHAPER_OF_SAND_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=1,
                kind="static_ability",
                active_zone="battlefield",
                event="continuous",
                template_id="p2-sa-72-hazezon-shaper-of-sand-static-v1",
                effects=({"op": "p2_sa_72_hazezon_shaper_of_sand_static", "p2_sa_72_version": 1},),
                mechanics=("p2-sa-72", "cr-305-1-play-land-graveyard", "cr-205-3i-desert"),
                capability_deps=HAZEZON_SHAPER_OF_SAND_DEPS,
                reason="Hazezon, Shaper of Sand lets you play Desert lands from your graveyard following normal timing and land-play limits.",
                startswith="You may play Desert lands from your graveyard.",
            ),
            NodeWireSpec(
                node_index=2,
                kind="triggered_ability",
                active_zone="battlefield",
                event="permanent.enter",
                event_condition={"field": "controller", "op": "eq", "value": "$source.controller"},
                template_id="p2-sa-72-hazezon-shaper-of-sand-trigger-v1",
                effects=({"op": "p2_sa_72_hazezon_shaper_of_sand_trigger", "p2_sa_72_version": 1},),
                mechanics=("p2-sa-72", "cr-205-3i-desert", "cr-111-10-creature-tokens"),
                capability_deps=HAZEZON_SHAPER_OF_SAND_DEPS,
                reason="Hazezon, Shaper of Sand creates two 1/1 red, green, and white Sand Warrior tokens whenever a Desert you control enters.",
                startswith="Whenever a Desert you control enters, create two 1/1",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=3,
        require_siblings_exact=True,
    )


def compile_heartless_conscription_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=HEARTLESS_CONSCRIPTION_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=0,
                kind="spell_ability",
                active_zone="stack",
                event="resolve",
                template_id="p2-sa-72-heartless-conscription-v1",
                effects=({"op": "p2_sa_72_heartless_conscription", "p2_sa_72_version": 1},),
                mechanics=("p2-sa-72", "cr-406-5-exile-play", "cr-608-2h-exile-self"),
                capability_deps=HEARTLESS_CONSCRIPTION_DEPS,
                reason="Heartless Conscription exiles all creatures, grants play permission with any-type mana while exiled, and exiles itself.",
                startswith="Exile all creatures. For each card exiled this way",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=1,
        require_siblings_exact=True,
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
