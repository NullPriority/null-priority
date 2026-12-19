"""P2 auto-discovered face compiler handlers for Stage A ``sa-47``.

Wires the 5 residual ``sa-47`` Commander precon cards to ``status="exact"`` with fail-closed
``explicit_capabilities_gate`` checks while leaving every already-exact card and node untouched:

1. Betor, Ancestor's Voice — Flying, lifelink (kept exact) + end-step counters/reanimate trigger
2. Colfenor's Urn — Linked toughness>=4 death exile trigger + end-step sacrifice/return trigger
3. Diviner of Mist — Flying (kept exact) + attack mill 4 + free graveyard instant/sorcery cast + exile rider
4. Eshki, Temur's Roar — Cast-creature trigger (+1/+1 counter, draw at power>=4, damage at power>=6)
5. Expel the Interlopers — Choose 0..10 inclusive; destroy all creatures with power >= chosen number

Canopy Gargantuan already compiles ``status="exact"`` with ``material_residuals=()`` under the
default trusted capability registry and is intentionally left untouched.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ..rules.p2_sa_47 import (
    BETOR_CAPABILITY,
    BETOR_DEPS,
    COLFENORS_URN_CAPABILITY,
    COLFENORS_URN_DEPS,
    DIVINER_OF_MIST_CAPABILITY,
    DIVINER_OF_MIST_DEPS,
    ESHKI_CAPABILITY,
    ESHKI_DEPS,
    EXPEL_INTERLOPERS_CAPABILITY,
    EXPEL_INTERLOPERS_DEPS,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

BETOR_NAME = "Betor, Ancestor's Voice"
COLFENORS_URN_NAME = "Colfenor's Urn"
DIVINER_OF_MIST_NAME = "Diviner of Mist"
ESHKI_NAME = "Eshki, Temur's Roar"
EXPEL_INTERLOPERS_NAME = "Expel the Interlopers"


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


def compile_betor_ancestors_voice_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="end_step_begin",
        template_id="sa47-betor-end-step-counters-reanimate-v1",
        effect={
            "operation": "betor_end_step_counters_and_reanimate",
            "counter_type": "+1/+1",
            "counter_amount": "life_gained_this_turn",
            "counter_target": "up_to_one_other_target_creature_you_control",
            "reanimate_target": "up_to_one_target_creature_card_mv_le_life_lost_this_turn",
        },
        mechanics=(BETOR_CAPABILITY,),
        dependencies=BETOR_DEPS,
        reason=(
            "Betor, Ancestor's Voice requires an end-step trigger that adds +1/+1 counters "
            "equal to life gained this turn and reanimates a creature with MV <= life lost this turn."
        ),
        event_condition={"step": "end_step", "controller": "you"},
        expected_prefix="at the beginning of your end step, put a number of +1/+1 counters",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=BETOR_NAME,
        expected_node_count=2,
        specs_by_index={1: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_colfenors_urn_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    death_spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature_put_into_your_graveyard_from_battlefield",
        template_id="sa47-colfenors-urn-death-exile-v1",
        effect={
            "operation": "colfenors_urn_linked_exile_on_death",
            "min_toughness": 4,
            "optional": True,
            "linked_zone": "exile",
        },
        mechanics=(COLFENORS_URN_CAPABILITY,),
        dependencies=COLFENORS_URN_DEPS,
        reason=(
            "Colfenor's Urn requires a linked death trigger that optionally exiles creatures "
            "with toughness 4 or greater put into your graveyard from the battlefield."
        ),
        event_condition={"min_toughness": 4, "graveyard_owner": "you"},
        expected_prefix="whenever a creature with toughness 4 or greater is put into your graveyard",
    )
    end_step_spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="end_step_begin",
        template_id="sa47-colfenors-urn-end-step-return-v1",
        effect={
            "operation": "colfenors_urn_end_step_sacrifice_return",
            "min_linked_exiled": 3,
            "requires_source_sacrifice": True,
            "return_under": "owner_control",
        },
        mechanics=(COLFENORS_URN_CAPABILITY,),
        dependencies=COLFENORS_URN_DEPS,
        reason=(
            "Colfenor's Urn requires an intervening-if end-step trigger checking 3+ cumulative "
            "linked exiled cards, forcing sacrifice and returning them only if sacrificed."
        ),
        event_condition={"step": "end_step", "intervening_if_min_linked_exiled": 3},
        expected_prefix="at the beginning of the end step, if three or more cards have been exiled",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=COLFENORS_URN_NAME,
        expected_node_count=2,
        specs_by_index={0: death_spec, 1: end_step_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_diviner_of_mist_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="self_attacks",
        template_id="sa47-diviner-of-mist-attack-mill-cast-v1",
        effect={
            "operation": "diviner_of_mist_mill_and_free_graveyard_cast",
            "mill_count": 4,
            "cast_types": ["instant", "sorcery"],
            "max_mana_value": 4,
            "without_paying_mana_cost": True,
            "graveyard_replacement": "exile",
        },
        mechanics=(DIVINER_OF_MIST_CAPABILITY,),
        dependencies=DIVINER_OF_MIST_DEPS,
        reason=(
            "Diviner of Mist requires an attack trigger that mills 4 cards and allows casting "
            "an instant or sorcery with MV 4 or less from graveyard for free with exile replacement."
        ),
        event_condition={"attacker": "self"},
        expected_prefix="whenever this creature attacks, mill four cards.",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=DIVINER_OF_MIST_NAME,
        expected_node_count=2,
        specs_by_index={1: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_eshki_temurs_roar_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="cast_creature_spell",
        template_id="sa47-eshki-cast-creature-thresholds-v1",
        effect={
            "operation": "eshki_cast_creature_counter_draw_damage",
            "counter_type": "+1/+1",
            "counter_count": 1,
            "draw_power_threshold": 4,
            "damage_power_threshold": 6,
            "damage_amount": "source_power",
            "damage_recipients": "each_opponent",
        },
        mechanics=(ESHKI_CAPABILITY,),
        dependencies=ESHKI_DEPS,
        reason=(
            "Eshki, Temur's Roar requires a cast-creature trigger adding a +1/+1 counter, "
            "drawing at power 4+, and dealing damage equal to Eshki's power to each opponent at power 6+."
        ),
        event_condition={"controller": "you", "spell_type": "creature"},
        expected_prefix="whenever you cast a creature spell, put a +1/+1 counter on eshki.",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=ESHKI_NAME,
        expected_node_count=1,
        specs_by_index={0: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_expel_the_interlopers_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="spell_ability",
        active_zone="stack",
        event=None,
        template_id="sa47-expel-interlopers-choose-0-to-10-v1",
        effect={
            "operation": "expel_the_interlopers_destroy_power_gte",
            "min_choice": 0,
            "max_choice": 10,
            "comparison": "power_gte_chosen",
        },
        mechanics=(EXPEL_INTERLOPERS_CAPABILITY,),
        dependencies=EXPEL_INTERLOPERS_DEPS,
        reason=(
            "Expel the Interlopers requires choosing an integer between 0 and 10 inclusive "
            "and destroying all creatures with power greater than or equal to the chosen number."
        ),
        expected_prefix="choose a number between 0 and 10.",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=EXPEL_INTERLOPERS_NAME,
        expected_node_count=1,
        specs_by_index={0: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


P2_FACE_HANDLERS = (
    P2FaceHandler(
        face_names=frozenset({BETOR_NAME}),
        compile_fn=compile_betor_ancestors_voice_faces,
        required_capabilities=BETOR_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({COLFENORS_URN_NAME}),
        compile_fn=compile_colfenors_urn_faces,
        required_capabilities=COLFENORS_URN_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({DIVINER_OF_MIST_NAME}),
        compile_fn=compile_diviner_of_mist_faces,
        required_capabilities=DIVINER_OF_MIST_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({ESHKI_NAME}),
        compile_fn=compile_eshki_temurs_roar_faces,
        required_capabilities=ESHKI_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({EXPEL_INTERLOPERS_NAME}),
        compile_fn=compile_expel_the_interlopers_faces,
        required_capabilities=EXPEL_INTERLOPERS_DEPS,
    ),
)

__all__ = [
    "BETOR_NAME",
    "COLFENORS_URN_NAME",
    "DIVINER_OF_MIST_NAME",
    "ESHKI_NAME",
    "EXPEL_INTERLOPERS_NAME",
    "P2_FACE_HANDLERS",
    "compile_betor_ancestors_voice_faces",
    "compile_colfenors_urn_faces",
    "compile_diviner_of_mist_faces",
    "compile_eshki_temurs_roar_faces",
    "compile_expel_the_interlopers_faces",
]
