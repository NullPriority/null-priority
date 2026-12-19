"""P2 face-handler wiring for Stage A ``sa-11`` (6 newest Commander precon cards).

Preserves every already-exact card and node untouched:
- ``U.S.S. Prometheus, Prototype`` is already ``exact`` and is NOT claimed here.
- ``U.S.S. Farragut, Bold Explorer`` (front:n1 residual; front:n2, front:n3, front:station-symbol-scope preserved)
- ``U.S.S. Stargazer, Here and There`` (front:n3 residual; front:n1, front:n2, front:station-symbol-scope preserved)
- ``Unification`` (front:n1 and front:n2 residual; front:n3 ordinary-saga-chapter-3-v1 preserved)
- ``Võx, Child of the Collective`` (front:n1 residual)
- ``World at War`` (front:n1 residual; front:n2 Rebound preserved)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

USS_FARRAGUT_CAPABILITY = (
    "trigger.landfall.optional_hand_creature_haste_delayed_bottom_draw"
)
USS_STARGAZER_CAPABILITY = (
    "trigger.attack.create_tapped_attacking_spacecraft_illusion_exile_eoc"
)
UNIFICATION_CH1_CAPABILITY = (
    "saga.chapter.target_owner_draws_two_then_shuffles_into_library"
)
UNIFICATION_CH2_CAPABILITY = (
    "saga.chapter.optional_put_spacecraft_from_hand_or_graveyard"
)
VOX_CAPABILITY = (
    "trigger.etb_or_main.grant_undaunted_next_artifact_creature_and_spacecraft"
)
WORLD_AT_WAR_CAPABILITY = (
    "spell.extra_combat_and_main_after_second_main_delayed_untap_attackers"
)

USS_FARRAGUT_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            USS_FARRAGUT_CAPABILITY,
            "combat.attack.haste",
            "library.move.bottom_committed_creature_result",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

USS_STARGAZER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            USS_STARGAZER_CAPABILITY,
            "token.creation.fixed_definition",
            "trigger.attack.create_tapped_attacking_legendary_token_exile_eoc",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

UNIFICATION_CH1_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            UNIFICATION_CH1_CAPABILITY,
            "counter.producer.saga_lore",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

UNIFICATION_CH2_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            UNIFICATION_CH2_CAPABILITY,
            "counter.producer.saga_lore",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "zone.reanimate.fixed_target_set",
        }
    )
)

VOX_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            VOX_CAPABILITY,
            "casting.cost.undaunted",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

WORLD_AT_WAR_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            WORLD_AT_WAR_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "turn.phase.extra_combat_and_main_after_main",
        }
    )
)

_MARKER_FIELD = "p2_sa_11_version"

_FARRAGUT_TEXT = (
    "Landfall — Whenever a land you control enters, you may put a creature card "
    "from your hand onto the battlefield. That creature gains haste. At the "
    "beginning of the next end step, put it on the bottom of your library. "
    "When you do, draw a card."
)
_STARGAZER_TEXT = (
    "Picard Maneuver — Whenever U.S.S. Stargazer attacks, create a tapped and "
    "attacking 4/3 colorless Spacecraft Illusion artifact creature token with "
    "flying. Exile that token at end of combat."
)
_UNIFICATION_CH1_TEXT = (
    "I — The owner of up to one target creature draws two cards, then shuffles "
    "that creature into their library."
)
_UNIFICATION_CH2_TEXT = (
    "II — You may put a Spacecraft card from your hand or graveyard onto the "
    "battlefield."
)
_VOX_TEXT = (
    "When Võx enters and at the beginning of your first main phase, the next "
    "artifact creature spell and the next Spacecraft spell you cast this turn "
    "have undaunted. (They cost {1} less to cast for each opponent.)"
)
_WORLD_AT_WAR_TEXT = (
    "After the second main phase this turn, there's an additional combat phase "
    "followed by an additional main phase. At the beginning of that combat, "
    "untap all creatures that attacked this turn."
)


def _normalize(text: str) -> str:
    return " ".join(text.split()).casefold()


def _replace_single_node(
    faces: Sequence[OracleFaceIR],
    *,
    face_name: str,
    node_id: str,
    expected_text: str,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
    capabilities: tuple[str, ...],
    kind: str,
    active_zone: str,
    event: str | None,
    template_id: str,
    op_name: str,
    mechanics: tuple[str, ...],
    reason: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != face_name:
            updated.append(face)
            continue
        target_idx = next(
            (idx for idx, node in enumerate(face.nodes) if node.node_id == node_id),
            None,
        )
        if target_idx is None:
            updated.append(face)
            continue
        target = face.nodes[target_idx]
        line_text = material_line_for(target.text)
        if (
            _normalize(line_text) != _normalize(expected_text)
            and _normalize(target.text) != _normalize(expected_text)
        ):
            updated.append(face)
            continue

        target_residuals = set(target.residual_ids)
        kept_residuals = [
            res for res in face.residuals if res.residual_id not in target_residuals
        ]
        gate = explicit_capabilities_gate(
            capabilities,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        span = SourceSpan(target.span.start, target.span.end, target.span.line)
        text = face.oracle_text[span.start : span.end]
        blocked = (
            (
                append_residual(
                    kept_residuals,
                    kind="dependency_contract",
                    text=text,
                    span=span,
                    reason=reason,
                    blockers=gate.blockers,
                ),
            )
            if gate.blockers
            else ()
        )
        new_node = OracleNode(
            node_id=target.node_id,
            kind=kind,
            text=text,
            span=span,
            active_zone=active_zone,
            event=event,
            event_condition=target.event_condition,
            lowerable=False,
            exact=not blocked,
            template_id=template_id,
            effects=({"op": op_name, _MARKER_FIELD: 1},),
            mechanics=mechanics,
            residual_ids=blocked,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        new_nodes = list(face.nodes)
        new_nodes[target_idx] = new_node
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(new_nodes),
                residuals=tuple(kept_residuals),
            )
        )
    return tuple(updated)


def compile_uss_farragut_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="U.S.S. Farragut, Bold Explorer",
        node_id="front:n1",
        expected_text=_FARRAGUT_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=USS_FARRAGUT_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="land.enter",
        template_id="p2-sa-11-uss-farragut-landfall-v1",
        op_name="uss_farragut_landfall",
        mechanics=("landfall", "hand_to_battlefield", "haste", "delayed_end_step_bottom", "reflexive_draw"),
        reason="U.S.S. Farragut Landfall requires trusted sa-11 capability closure.",
    )


def compile_uss_stargazer_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="U.S.S. Stargazer, Here and There",
        node_id="front:n3",
        expected_text=_STARGAZER_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=USS_STARGAZER_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.attacks",
        template_id="p2-sa-11-uss-stargazer-attack-v1",
        op_name="uss_stargazer_attack_token",
        mechanics=("attack_trigger", "tapped_and_attacking_token", "exile_at_end_of_combat"),
        reason="U.S.S. Stargazer Picard Maneuver requires trusted sa-11 capability closure.",
    )


def compile_unification_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    after_ch1 = _replace_single_node(
        faces,
        face_name="Unification",
        node_id="front:n1",
        expected_text=_UNIFICATION_CH1_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=UNIFICATION_CH1_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="saga.chapter.1",
        template_id="p2-sa-11-unification-ch1-v1",
        op_name="unification_chapter_1",
        mechanics=("saga_chapter", "up_to_one_target", "draw_two", "shuffle_into_library"),
        reason="Unification chapter I requires trusted sa-11 capability closure.",
    )
    return _replace_single_node(
        after_ch1,
        face_name="Unification",
        node_id="front:n2",
        expected_text=_UNIFICATION_CH2_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=UNIFICATION_CH2_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="saga.chapter.2",
        template_id="p2-sa-11-unification-ch2-v1",
        op_name="unification_chapter_2",
        mechanics=("saga_chapter", "spacecraft", "hand_or_graveyard_to_battlefield"),
        reason="Unification chapter II requires trusted sa-11 capability closure.",
    )


def compile_vox_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Võx, Child of the Collective",
        node_id="front:n1",
        expected_text=_VOX_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=VOX_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="permanent.enter",
        template_id="p2-sa-11-vox-undaunted-v1",
        op_name="vox_grant_undaunted",
        mechanics=("etb_trigger", "main_phase_trigger", "undaunted", "cost_reduction"),
        reason="Võx undaunted grant requires trusted sa-11 capability closure.",
    )


def compile_world_at_war_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="World at War",
        node_id="front:n1",
        expected_text=_WORLD_AT_WAR_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=WORLD_AT_WAR_CAPS,
        kind="spell_ability",
        active_zone="stack",
        event="resolve",
        template_id="p2-sa-11-world-at-war-v1",
        op_name="world_at_war_extra_combat",
        mechanics=("extra_combat", "extra_main", "delayed_combat_begin_untap"),
        reason="World at War extra combat requires trusted sa-11 capability closure.",
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({"U.S.S. Farragut, Bold Explorer"}),
        compile_fn=compile_uss_farragut_faces,
        source="p2_wire_sa_11",
        required_capabilities=USS_FARRAGUT_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"U.S.S. Stargazer, Here and There"}),
        compile_fn=compile_uss_stargazer_faces,
        source="p2_wire_sa_11",
        required_capabilities=USS_STARGAZER_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Unification"}),
        compile_fn=compile_unification_faces,
        source="p2_wire_sa_11",
        required_capabilities=tuple(sorted(set(UNIFICATION_CH1_CAPS) | set(UNIFICATION_CH2_CAPS))),
    ),
    P2FaceHandler(
        face_names=frozenset({"Võx, Child of the Collective"}),
        compile_fn=compile_vox_faces,
        source="p2_wire_sa_11",
        required_capabilities=VOX_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"World at War"}),
        compile_fn=compile_world_at_war_faces,
        source="p2_wire_sa_11",
        required_capabilities=WORLD_AT_WAR_CAPS,
    ),
)
