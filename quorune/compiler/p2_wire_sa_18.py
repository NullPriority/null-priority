"""P2 face-handler wiring for Stage A ``sa-18`` (6 newest Commander precon cards).

Preserves every already-exact node untouched:
- Lathiel, the Bounteous Dawn (front:n2 residual; front:n1 Lifelink preserved)
- Phyrexian Processor (front:n1, front:n2 residuals)
- Song of Freyalise (front:n1, front:n2 residuals)
- Age of Ultron (front:n2, front:n3 residuals; front:n1 Chapter I preserved)
- Ancestral Communion (front:n1 residual; front:n2 return-permanent preserved)
- Baron Strucker, HYDRA Overlord (front:n2 residual; front:n1 Villain cost modifier preserved)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler, rewrite_residual_nodes

LATHIEL_CAPABILITY = "trigger.end_step.intervening_if_life_gained_distribute_counters"
PHYREXIAN_PROCESSOR_CAPABILITY = "artifact.etb_pay_any_life_linked_token_factory"
SONG_OF_FREYALISE_CAPABILITY = "saga.song_of_freyalise.mana_grant_and_chapter_iii_buff"
AGE_OF_ULTRON_CAPABILITY = "saga.age_of_ultron.robot_villain_tokens_and_artifact_buff"
ANCESTRAL_COMMUNION_CAPABILITY = "trigger.cast.while_control_commander_copy_spell"
BARON_STRUCKER_CAPABILITY = "trigger.etb.other_villain_optional_connive_once_each_turn"

LATHIEL_CAPS: tuple[str, ...] = tuple(
    sorted({LATHIEL_CAPABILITY, "damage.result.lifelink", "life.gain.fixed_public_scope", "trigger.event.normalized_public_action", "trigger.placement.apnap"})
)
PHYREXIAN_PROCESSOR_CAPS: tuple[str, ...] = tuple(
    sorted({PHYREXIAN_PROCESSOR_CAPABILITY, "token.creation.fixed_definition", "zone.change.destination_replacement"})
)
SONG_OF_FREYALISE_CAPS: tuple[str, ...] = tuple(
    sorted({SONG_OF_FREYALISE_CAPABILITY, "combat.attack.vigilance", "combat.damage.assignment.trample", "counter.producer.saga_lore", "permanent.indestructible.ordinary", "state_based.saga_final_chapter", "trigger.event.normalized_public_action", "trigger.placement.apnap"})
)
AGE_OF_ULTRON_CAPS: tuple[str, ...] = tuple(
    sorted({AGE_OF_ULTRON_CAPABILITY, "combat.damage.assignment.deathtouch", "counter.producer.saga_lore", "damage.result.deathtouch", "state_based.saga_final_chapter", "token.creation.fixed_definition", "trigger.event.normalized_public_action", "trigger.placement.apnap"})
)
ANCESTRAL_COMMUNION_CAPS: tuple[str, ...] = tuple(
    sorted({ANCESTRAL_COMMUNION_CAPABILITY, "stack.copy.additional_spell_copy", "stack.copy.cast_event_spell", "trigger.event.normalized_public_action", "trigger.placement.apnap"})
)
BARON_STRUCKER_CAPS: tuple[str, ...] = tuple(
    sorted({BARON_STRUCKER_CAPABILITY, "casting.cost.modifier.fixed_query", "hand.connive.fixed_count", "trigger.event.normalized_public_action", "trigger.placement.apnap"})
)

_PRESERVE = frozenset({"event_condition"})

_LATHIEL_SPEC = NodeWireSpec(
    kind="triggered_ability", active_zone="battlefield", event="step.begin",
    template_id="p2-sa-18-lathiel-end-step-v1",
    effects=({"op": "p2_sa_18_lathiel_end_step", "p2_sa_18_version": 1},),
    capability_deps=LATHIEL_CAPS,
    mechanics=("intervening-if-life-gained", "distribute-counters", "cr-603-4-intervening-if"),
    reason="Lathiel, the Bounteous Dawn requires an end-step intervening-if life-gained trigger that distributes up to that many +1/+1 counters.",
    node_id="front:n2",
    exact_text="At the beginning of each end step, if you gained life this turn, distribute up to that many +1/+1 counters among any number of other target creatures.",
    preserve_fields=_PRESERVE,
)

_PROCESSOR_SPECS = (
    NodeWireSpec(
        kind="replacement_effect", active_zone="battlefield", event="replace",
        template_id="p2-sa-18-phyrexian-processor-etb-v1",
        effects=({"op": "p2_sa_18_phyrexian_processor_etb", "p2_sa_18_version": 1},),
        capability_deps=PHYREXIAN_PROCESSOR_CAPS,
        mechanics=("as-enters-pay-life", "linked-ability", "cr-614-replacement-effects"),
        reason="Phyrexian Processor requires an as-enters replacement effect paying any amount of life linked to its activated ability.",
        node_id="front:n1", exact_text="As this artifact enters, pay any amount of life.", preserve_fields=_PRESERVE,
    ),
    NodeWireSpec(
        kind="activated_ability", active_zone="battlefield", event="activate",
        template_id="p2-sa-18-phyrexian-processor-token-v1",
        effects=({"op": "p2_sa_18_phyrexian_processor_token", "p2_sa_18_version": 1},),
        capability_deps=PHYREXIAN_PROCESSOR_CAPS,
        mechanics=("linked-ability", "variable-pt-token", "cr-607-linked-abilities"),
        reason="Phyrexian Processor requires an activated ability creating an X/X black Phyrexian Minion token using the linked life paid.",
        node_id="front:n2", exact_text="{4}, {T}: Create an X/X black Phyrexian Minion creature token, where X is the life paid as this artifact entered.", preserve_fields=_PRESERVE,
    ),
)

_SONG_SPECS = (
    NodeWireSpec(
        kind="triggered_ability", active_zone="battlefield", event="saga.chapter.1_2",
        template_id="p2-sa-18-song-of-freyalise-i-ii-v1",
        effects=({"op": "p2_sa_18_song_of_freyalise_i_ii", "p2_sa_18_version": 1},),
        capability_deps=SONG_OF_FREYALISE_CAPS,
        mechanics=("saga-chapter", "mana-ability-grant", "cr-714-sagas"),
        reason="Song of Freyalise requires Saga chapters I and II granting creatures you control a tap-for-any-color mana ability until your next turn.",
        node_id="front:n1", exact_text='I, II — Until your next turn, creatures you control gain "{T}: Add one mana of any color."', preserve_fields=_PRESERVE,
    ),
    NodeWireSpec(
        kind="triggered_ability", active_zone="battlefield", event="saga.chapter.3",
        template_id="p2-sa-18-song-of-freyalise-iii-v1",
        effects=({"op": "p2_sa_18_song_of_freyalise_iii", "p2_sa_18_version": 1},),
        capability_deps=SONG_OF_FREYALISE_CAPS,
        mechanics=("saga-chapter", "team-counters-and-keywords", "cr-714-sagas"),
        reason="Song of Freyalise requires Saga chapter III putting a +1/+1 counter on each creature you control and granting vigilance, trample, and indestructible.",
        node_id="front:n2", exact_text="III — Put a +1/+1 counter on each creature you control. Those creatures gain vigilance, trample, and indestructible until end of turn.", preserve_fields=_PRESERVE,
    ),
)

_ULTRON_SPECS = (
    NodeWireSpec(
        kind="triggered_ability", active_zone="battlefield", event="saga.chapter.2",
        template_id="p2-sa-18-age-of-ultron-ii-v1",
        effects=({"op": "p2_sa_18_age_of_ultron_ii", "p2_sa_18_version": 1},),
        capability_deps=AGE_OF_ULTRON_CAPS,
        mechanics=("saga-chapter", "per-opponent-token-creation", "cr-714-sagas"),
        reason="Age of Ultron requires Saga chapter II creating a 2/2 colorless Robot Villain artifact creature token for each opponent.",
        node_id="front:n2", exact_text="II — For each opponent, you create a 2/2 colorless Robot Villain artifact creature token.", preserve_fields=_PRESERVE,
    ),
    NodeWireSpec(
        kind="triggered_ability", active_zone="battlefield", event="saga.chapter.3",
        template_id="p2-sa-18-age-of-ultron-iii-v1",
        effects=({"op": "p2_sa_18_age_of_ultron_iii", "p2_sa_18_version": 1},),
        capability_deps=AGE_OF_ULTRON_CAPS,
        mechanics=("saga-chapter", "artifact-creature-deathtouch-counter", "cr-714-sagas"),
        reason="Age of Ultron requires Saga chapter III granting deathtouch and putting a +1/+1 counter on each artifact creature you control.",
        node_id="front:n3", exact_text="III — Artifact creatures you control gain deathtouch until end of turn. Put a +1/+1 counter on each of them.", preserve_fields=_PRESERVE,
    ),
)

_COMMUNION_SPEC = NodeWireSpec(
    kind="triggered_ability", active_zone="stack", event="spell.cast",
    template_id="p2-sa-18-ancestral-communion-copy-v1",
    effects=({"op": "p2_sa_18_ancestral_communion_copy", "p2_sa_18_version": 1},),
    capability_deps=ANCESTRAL_COMMUNION_CAPS,
    mechanics=("cast-trigger", "intervening-if-commander", "copy-spell"),
    reason="Ancestral Communion requires a cast trigger with intervening-if commander control that copies the spell with an optional new target.",
    node_id="front:n1", exact_text="When you cast this spell while you control your commander, copy this spell. You may choose a new target for the copy.", preserve_fields=_PRESERVE,
)

_STRUCKER_SPEC = NodeWireSpec(
    kind="triggered_ability", active_zone="battlefield", event="permanent.enter",
    template_id="p2-sa-18-baron-strucker-connive-v1",
    effects=({"op": "p2_sa_18_baron_strucker_connive", "p2_sa_18_version": 1},),
    capability_deps=BARON_STRUCKER_CAPS,
    mechanics=("other-subtype-etb", "optional-connive", "once-each-turn"),
    reason="Baron Strucker, HYDRA Overlord requires an ETB trigger for another Villain you control with optional connive usable once each turn.",
    node_id="front:n2",
    exact_text="Whenever another Villain you control enters, you may have it connive. Do this only once each turn. (Draw a card, then discard a card. If you discarded a nonland card, put a +1/+1 counter on that creature.)",
    preserve_fields=_PRESERVE,
)


def compile_lathiel_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Lathiel, the Bounteous Dawn", node_specs=(_LATHIEL_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def compile_phyrexian_processor_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Phyrexian Processor", node_specs=_PROCESSOR_SPECS,
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def compile_song_of_freyalise_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Song of Freyalise", node_specs=_SONG_SPECS,
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def compile_age_of_ultron_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Age of Ultron", node_specs=_ULTRON_SPECS,
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def compile_ancestral_communion_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Ancestral Communion", node_specs=(_COMMUNION_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def compile_baron_strucker_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Baron Strucker, HYDRA Overlord", node_specs=(_STRUCKER_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    build_face_handler("Lathiel, the Bounteous Dawn", (_LATHIEL_SPEC,), source="p2_wire_sa_18"),
    build_face_handler("Phyrexian Processor", _PROCESSOR_SPECS, source="p2_wire_sa_18"),
    build_face_handler("Song of Freyalise", _SONG_SPECS, source="p2_wire_sa_18"),
    build_face_handler("Age of Ultron", _ULTRON_SPECS, source="p2_wire_sa_18"),
    build_face_handler("Ancestral Communion", (_COMMUNION_SPEC,), source="p2_wire_sa_18"),
    build_face_handler("Baron Strucker, HYDRA Overlord", (_STRUCKER_SPEC,), source="p2_wire_sa_18"),
)
