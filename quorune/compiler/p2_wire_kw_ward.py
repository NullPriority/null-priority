"""P2 auto-discovered face compiler handlers for the 8 remaining CR 702.21a
non-sticker Ward grant/modifier/suppression cards.

Each handler gates strictly on its dedicated capability (staged in
``cap-fragments/KW2_ward_protection_capabilities.json``) so every face fails
closed until Hub registers the capability fragment into
``quorune/rules/capability-registry.json``. Already-exact nodes and unrelated
card-body residuals (Invasion of Pyrulea front face, Fugitive of the Judoon
chapter III, The Tarrasque fight trigger) are preserved untouched.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.kw2_ward_grants import (
    CONDITIONAL_CAST_WARD_CAPABILITY,
    CULTIST_GRANT_CAPABILITY,
    DANCING_SWORD_CAPABILITY,
    HALL_OF_STORM_GIANTS_CAPABILITY,
    JUDOON_TOKEN_CAPABILITY,
    LEYLINE_IMMERSION_CAPABILITY,
    NOWHERE_TO_RUN_CAPABILITY,
    TRANSFORMED_WARD_GRANT_CAPABILITY,
    cultist_grant_spec,
    dancing_sword_animation_spec,
    hall_of_storm_giants_animation_spec,
    judoon_chapter_one_spec,
    leyline_immersion_grant_spec,
    nowhere_to_run_suppression_spec,
    slabhorn_grant_spec,
    tarrasque_grant_spec,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler


def _replace_matching_node(
    faces: Sequence[OracleFaceIR],
    *,
    face_name: str,
    text_prefix: str,
    template_id: str,
    handler: dict[str, Any],
    capabilities: tuple[str, ...],
    capability_registry: Any,
    capability_profile: str,
    residual_kind: str = "dependency_contract",
) -> tuple[OracleFaceIR, ...]:
    gate = explicit_capabilities_gate(
        capabilities,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    updated_faces: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != face_name:
            updated_faces.append(face)
            continue
        target_node: OracleNode | None = None
        for node in face.nodes:
            if not node.exact and node.text.startswith(text_prefix):
                target_node = node
                break
        if target_node is None:
            updated_faces.append(face)
            continue
        dropped_ids = set(target_node.residual_ids)
        kept_residuals = [r for r in face.residuals if r.residual_id not in dropped_ids]
        new_residual_ids: tuple[str, ...] = ()
        if gate.blockers:
            rid = append_residual(
                kept_residuals,
                kind=residual_kind,
                text=target_node.text,
                span=target_node.span if isinstance(target_node.span, SourceSpan) else SourceSpan(0, 0, 1),
                reason=f"capability pending registration for {template_id}",
                blockers=gate.blockers,
            )
            new_residual_ids = (rid,)
        closure = gate.closure
        new_node = OracleNode(
            node_id=target_node.node_id,
            kind=target_node.kind,
            text=target_node.text,
            span=target_node.span,
            active_zone=target_node.active_zone,
            event=target_node.event,
            lowerable=True,
            exact=not new_residual_ids,
            template_id=template_id,
            cost=target_node.cost,
            effects=target_node.effects,
            handlers=(handler,),
            target_schema=target_node.target_schema,
            event_condition=target_node.event_condition,
            mechanics=target_node.mechanics,
            residual_ids=new_residual_ids,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure is not None else (),
            capability_profile=closure.profile if closure is not None else None,
            capability_fingerprint=closure.fingerprint if closure is not None else None,
        )
        new_nodes = tuple(new_node if n.node_id == target_node.node_id else n for n in face.nodes)
        updated_faces.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=new_nodes,
                residuals=tuple(kept_residuals),
            )
        )
    return tuple(updated_faces)


def _make_handler(
    face_name: str,
    text_prefix: str,
    template_id: str,
    handler_fn: Any,
    capability: str,
    extra_caps: tuple[str, ...] = (),
) -> P2FaceHandler:
    caps = tuple(sorted({capability, *extra_caps}))

    def _compile(
        faces: Sequence[OracleFaceIR],
        *,
        material_line_for: Any = None,
        capability_registry: Any = None,
        capability_profile: str = "commander_review",
    ) -> tuple[OracleFaceIR, ...]:
        del material_line_for
        return _replace_matching_node(
            faces,
            face_name=face_name,
            text_prefix=text_prefix,
            template_id=template_id,
            handler=handler_fn(),
            capabilities=caps,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )

    return P2FaceHandler(
        face_names=(face_name,),
        compile_fn=_compile,
        source="kw2_ward_protection",
        required_capabilities=caps,
    )


P2_FACE_HANDLERS = (
    _make_handler(
        "Gargantuan Slabhorn",
        "Other transformed permanents you control have trample and ward {2}.",
        "kw2-transformed-permanents-ward-grant-v1",
        slabhorn_grant_spec,
        TRANSFORMED_WARD_GRANT_CAPABILITY,
        ("trigger.keyword.ward.fixed_generic", "continuous.ability.fixed_query_keyword_grant"),
    ),
    _make_handler(
        "Cultist of the Absolute",
        "Commander creatures you own get +3/+3 and have flying, deathtouch,",
        "kw2-cultist-compound-ward-grant-v1",
        cultist_grant_spec,
        CULTIST_GRANT_CAPABILITY,
        ("trigger.keyword.ward.fixed_nonmana", "state_query.commander.designation"),
    ),
    _make_handler(
        "Dancing Sword",
        "When equipped creature dies, you may have this Equipment become a 2/1",
        "kw2-dancing-sword-animation-ward-v1",
        dancing_sword_animation_spec,
        DANCING_SWORD_CAPABILITY,
        ("trigger.keyword.ward.fixed_generic", "trigger.event.normalized_zone_change"),
    ),
    _make_handler(
        "Fugitive of the Judoon",
        "I — Create a 1/1 white Human creature token with ward {2}",
        "kw2-judoon-chapter-one-ward-token-v1",
        judoon_chapter_one_spec,
        JUDOON_TOKEN_CAPABILITY,
        ("trigger.keyword.ward.fixed_generic",),
    ),
    _make_handler(
        "Hall of Storm Giants",
        "{5}{U}: Until end of turn, this land becomes a 7/7 blue Giant creature",
        "kw2-hall-of-storm-giants-ward-animation-v1",
        hall_of_storm_giants_animation_spec,
        HALL_OF_STORM_GIANTS_CAPABILITY,
        ("trigger.keyword.ward.fixed_generic",),
    ),
    _make_handler(
        "Leyline Immersion",
        "Enchanted creature has ward {2} and",
        "kw2-leyline-immersion-ward-mana-grant-v1",
        leyline_immersion_grant_spec,
        LEYLINE_IMMERSION_CAPABILITY,
        ("trigger.keyword.ward.fixed_generic",),
    ),
    _make_handler(
        "Nowhere to Run",
        "Creatures your opponents control can be the targets of spells and abilities",
        "kw2-nowhere-to-run-ward-suppression-v1",
        nowhere_to_run_suppression_spec,
        NOWHERE_TO_RUN_CAPABILITY,
        ("trigger.keyword.ward.fixed_generic",),
    ),
    _make_handler(
        "The Tarrasque",
        "The Tarrasque has haste and ward {10} as long as it was cast.",
        "kw2-tarrasque-cast-haste-ward-v1",
        tarrasque_grant_spec,
        CONDITIONAL_CAST_WARD_CAPABILITY,
        ("trigger.keyword.ward.fixed_generic",),
    ),
)

__all__ = ["P2_FACE_HANDLERS"]
