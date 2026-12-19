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

from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler, rewrite_residual_nodes

USS_FARRAGUT_CAPABILITY = "trigger.landfall.optional_hand_creature_haste_delayed_bottom_draw"
USS_STARGAZER_CAPABILITY = "trigger.attack.create_tapped_attacking_spacecraft_illusion_exile_eoc"
UNIFICATION_CH1_CAPABILITY = "saga.chapter.target_owner_draws_two_then_shuffles_into_library"
UNIFICATION_CH2_CAPABILITY = "saga.chapter.optional_put_spacecraft_from_hand_or_graveyard"
VOX_CAPABILITY = "trigger.etb_or_main.grant_undaunted_next_artifact_creature_and_spacecraft"
WORLD_AT_WAR_CAPABILITY = "spell.extra_combat_and_main_after_second_main_delayed_untap_attackers"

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
    sorted({UNIFICATION_CH1_CAPABILITY, "counter.producer.saga_lore", "trigger.event.normalized_public_action", "trigger.placement.apnap"})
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
    sorted({VOX_CAPABILITY, "casting.cost.undaunted", "trigger.event.normalized_public_action", "trigger.placement.apnap"})
)
WORLD_AT_WAR_CAPS: tuple[str, ...] = tuple(
    sorted({WORLD_AT_WAR_CAPABILITY, "trigger.event.normalized_public_action", "trigger.placement.apnap", "turn.phase.extra_combat_and_main_after_main"})
)

_PRESERVE = frozenset({"event_condition"})

_FARRAGUT_SPEC = NodeWireSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="land.enter",
    template_id="p2-sa-11-uss-farragut-landfall-v1",
    effects=({"op": "uss_farragut_landfall", "p2_sa_11_version": 1},),
    capability_deps=USS_FARRAGUT_CAPS,
    mechanics=("landfall", "hand_to_battlefield", "haste", "delayed_end_step_bottom", "reflexive_draw"),
    reason="U.S.S. Farragut Landfall requires trusted sa-11 capability closure.",
    node_id="front:n1",
    exact_text=(
        "Landfall — Whenever a land you control enters, you may put a creature card "
        "from your hand onto the battlefield. That creature gains haste. At the "
        "beginning of the next end step, put it on the bottom of your library. "
        "When you do, draw a card."
    ),
    preserve_fields=_PRESERVE,
)

_STARGAZER_SPEC = NodeWireSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="creature.attacks",
    template_id="p2-sa-11-uss-stargazer-attack-v1",
    effects=({"op": "uss_stargazer_attack_token", "p2_sa_11_version": 1},),
    capability_deps=USS_STARGAZER_CAPS,
    mechanics=("attack_trigger", "tapped_and_attacking_token", "exile_at_end_of_combat"),
    reason="U.S.S. Stargazer Picard Maneuver requires trusted sa-11 capability closure.",
    node_id="front:n3",
    exact_text=(
        "Picard Maneuver — Whenever U.S.S. Stargazer attacks, create a tapped and "
        "attacking 4/3 colorless Spacecraft Illusion artifact creature token with "
        "flying. Exile that token at end of combat."
    ),
    preserve_fields=_PRESERVE,
)

_UNIFICATION_SPECS = (
    NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="saga.chapter.1",
        template_id="p2-sa-11-unification-ch1-v1",
        effects=({"op": "unification_chapter_1", "p2_sa_11_version": 1},),
        capability_deps=UNIFICATION_CH1_CAPS,
        mechanics=("saga_chapter", "up_to_one_target", "draw_two", "shuffle_into_library"),
        reason="Unification chapter I requires trusted sa-11 capability closure.",
        node_id="front:n1",
        exact_text="I — The owner of up to one target creature draws two cards, then shuffles that creature into their library.",
        preserve_fields=_PRESERVE,
    ),
    NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="saga.chapter.2",
        template_id="p2-sa-11-unification-ch2-v1",
        effects=({"op": "unification_chapter_2", "p2_sa_11_version": 1},),
        capability_deps=UNIFICATION_CH2_CAPS,
        mechanics=("saga_chapter", "spacecraft", "hand_or_graveyard_to_battlefield"),
        reason="Unification chapter II requires trusted sa-11 capability closure.",
        node_id="front:n2",
        exact_text="II — You may put a Spacecraft card from your hand or graveyard onto the battlefield.",
        preserve_fields=_PRESERVE,
    ),
)

_VOX_SPEC = NodeWireSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="permanent.enter",
    template_id="p2-sa-11-vox-undaunted-v1",
    effects=({"op": "vox_grant_undaunted", "p2_sa_11_version": 1},),
    capability_deps=VOX_CAPS,
    mechanics=("etb_trigger", "main_phase_trigger", "undaunted", "cost_reduction"),
    reason="Võx undaunted grant requires trusted sa-11 capability closure.",
    node_id="front:n1",
    exact_text=(
        "When Võx enters and at the beginning of your first main phase, the next "
        "artifact creature spell and the next Spacecraft spell you cast this turn "
        "have undaunted. (They cost {1} less to cast for each opponent.)"
    ),
    preserve_fields=_PRESERVE,
)

_WORLD_AT_WAR_SPEC = NodeWireSpec(
    kind="spell_ability",
    active_zone="stack",
    event="resolve",
    template_id="p2-sa-11-world-at-war-v1",
    effects=({"op": "world_at_war_extra_combat", "p2_sa_11_version": 1},),
    capability_deps=WORLD_AT_WAR_CAPS,
    mechanics=("extra_combat", "extra_main", "delayed_combat_begin_untap"),
    reason="World at War extra combat requires trusted sa-11 capability closure.",
    node_id="front:n1",
    exact_text=(
        "After the second main phase this turn, there's an additional combat phase "
        "followed by an additional main phase. At the beginning of that combat, "
        "untap all creatures that attacked this turn."
    ),
    preserve_fields=_PRESERVE,
)


def compile_uss_farragut_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="U.S.S. Farragut, Bold Explorer", node_specs=(_FARRAGUT_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def compile_uss_stargazer_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="U.S.S. Stargazer, Here and There", node_specs=(_STARGAZER_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def compile_unification_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Unification", node_specs=_UNIFICATION_SPECS,
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def compile_vox_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Võx, Child of the Collective", node_specs=(_VOX_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def compile_world_at_war_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="World at War", node_specs=(_WORLD_AT_WAR_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    build_face_handler("U.S.S. Farragut, Bold Explorer", (_FARRAGUT_SPEC,), source="p2_wire_sa_11"),
    build_face_handler("U.S.S. Stargazer, Here and There", (_STARGAZER_SPEC,), source="p2_wire_sa_11"),
    build_face_handler("Unification", _UNIFICATION_SPECS, source="p2_wire_sa_11"),
    build_face_handler("Võx, Child of the Collective", (_VOX_SPEC,), source="p2_wire_sa_11"),
    build_face_handler("World at War", (_WORLD_AT_WAR_SPEC,), source="p2_wire_sa_11"),
)
