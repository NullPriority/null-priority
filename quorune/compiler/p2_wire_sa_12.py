"""P2 face-handler wiring for Stage A ``sa-12`` (6 newest Commander precon cards).

Preserves every already-exact card and node untouched:
- Cemetery Recruitment (already exact: ``fixed-graveyard-return-subtype-draw-v1``)
- Defy Death (already exact: ``fixed-reanimation-subtype-counters-v1``)
- Goddric, Cloaked Reveler (``front:n2`` residual; ``front:n1`` Haste preserved)
- Kalitas, Traitor of Ghet (``front:n2`` residual; ``front:n1`` Lifelink & ``front:n3`` activated ability preserved)
- Pugnacious Hammerskull (``front:n1`` residual)
- Sarkhan, Dragon Ascendant (``front:n1`` & ``front:n2`` residuals)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler, rewrite_residual_nodes

GODDRIC_CAPABILITY = "static.celebration.become_dragon_4_4_flying_firebreathing"
KALITAS_CAPABILITY = "replacement.dies.opponent_nontoken_exile_create_zombie"
PUGNACIOUS_HAMMERSKULL_CAPABILITY = "trigger.attack.intervening_if_no_other_dinosaur_stun_counter"
SARKHAN_BEHOLD_CAPABILITY = "trigger.etb.optional_behold_dragon_create_treasure"
SARKHAN_DRAGON_ETB_CAPABILITY = "trigger.etb.controlled_dragon_counter_become_dragon_flying"

GODDRIC_CAPS: tuple[str, ...] = tuple(
    sorted({GODDRIC_CAPABILITY, "continuous.characteristics.fixed_type_replacement", "trigger.event.normalized_public_action"})
)
KALITAS_CAPS: tuple[str, ...] = tuple(
    sorted({KALITAS_CAPABILITY, "token.creation.fixed_definition", "zone.change.destination_replacement"})
)
PUGNACIOUS_HAMMERSKULL_CAPS: tuple[str, ...] = tuple(
    sorted({PUGNACIOUS_HAMMERSKULL_CAPABILITY, "counter.producer.fixed_effect", "trigger.event.normalized_public_action", "trigger.placement.apnap"})
)
SARKHAN_BEHOLD_CAPS: tuple[str, ...] = tuple(
    sorted({SARKHAN_BEHOLD_CAPABILITY, "token.creation.fixed_definition", "trigger.event.normalized_zone_change", "trigger.placement.apnap"})
)
SARKHAN_DRAGON_ETB_CAPS: tuple[str, ...] = tuple(
    sorted({SARKHAN_DRAGON_ETB_CAPABILITY, "counter.producer.fixed_effect", "trigger.event.normalized_zone_change", "trigger.placement.apnap"})
)
SARKHAN_ALL_CAPS: tuple[str, ...] = tuple(sorted(set(SARKHAN_BEHOLD_CAPS) | set(SARKHAN_DRAGON_ETB_CAPS)))

_PRESERVE = frozenset({"event_condition"})

_GODDRIC_SPEC = NodeWireSpec(
    kind="static_ability",
    active_zone="battlefield",
    event=None,
    template_id="p2-sa-12-goddric-celebration-v1",
    effects=({"op": "p2_sa_12_goddric_celebration", "p2_sa_12_version": 1},),
    capability_deps=GODDRIC_CAPS,
    mechanics=("celebration", "type-replacement-dragon", "base-pt-4-4", "cr-613-continuous-effects"),
    reason=(
        "Goddric, Cloaked Reveler requires Celebration static "
        "Dragon 4/4 flying and firebreathing characteristic modification."
    ),
    node_id="front:n2",
    exact_text=(
        "Celebration — As long as two or more nonland permanents entered the "
        "battlefield under your control this turn, Goddric is a Dragon with base "
        'power and toughness 4/4, flying, and "{R}: Dragons you control get +1/+0 '
        'until end of turn." (He loses all other creature types.)'
    ),
    preserve_fields=_PRESERVE,
)

_KALITAS_SPEC = NodeWireSpec(
    kind="replacement_effect",
    active_zone="battlefield",
    event=None,
    template_id="p2-sa-12-kalitas-death-replacement-v1",
    effects=({"op": "p2_sa_12_kalitas_death_replacement", "p2_sa_12_version": 1},),
    capability_deps=KALITAS_CAPS,
    mechanics=("dies-replacement-exile", "token-creation-zombie", "cr-614-replacement-effects"),
    reason=(
        "Kalitas, Traitor of Ghet requires a replacement effect "
        "exiling dying nontoken opponent creatures and creating a "
        "2/2 black Zombie creature token."
    ),
    node_id="front:n2",
    exact_text=(
        "If a nontoken creature an opponent controls would die, instead exile "
        "that card and create a 2/2 black Zombie creature token."
    ),
    preserve_fields=_PRESERVE,
)

_PUGNACIOUS_SPEC = NodeWireSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="creature.attacks",
    template_id="p2-sa-12-pugnacious-hammerskull-v1",
    effects=({"op": "p2_sa_12_pugnacious_hammerskull", "p2_sa_12_version": 1},),
    capability_deps=PUGNACIOUS_HAMMERSKULL_CAPS,
    mechanics=("attack-trigger-condition", "stun-counter", "cr-603-triggers"),
    reason=(
        "Pugnacious Hammerskull requires an attack trigger checking "
        "whether you control another Dinosaur on declaration and "
        "placing a stun counter."
    ),
    node_id="front:n1",
    exact_text=(
        "Whenever this creature attacks while you don't control another Dinosaur, "
        "put a stun counter on it. (If a permanent with a stun counter would "
        "become untapped, remove one from it instead.)"
    ),
    preserve_fields=_PRESERVE,
)

_SARKHAN_SPECS = (
    NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="permanent.enters",
        template_id="p2-sa-12-sarkhan-behold-v1",
        effects=({"op": "p2_sa_12_sarkhan_behold", "p2_sa_12_version": 1},),
        capability_deps=SARKHAN_BEHOLD_CAPS,
        mechanics=("behold-dragon", "treasure-token", "cr-603-triggers"),
        reason=(
            "Sarkhan, Dragon Ascendant requires an ETB trigger to "
            "optionally behold a Dragon and create a Treasure token."
        ),
        node_id="front:n1",
        exact_text=(
            "When Sarkhan enters, you may behold a Dragon. If you do, create a "
            "Treasure token. (To behold a Dragon, choose a Dragon you control or "
            "reveal a Dragon card from your hand.)"
        ),
        preserve_fields=_PRESERVE,
    ),
    NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="permanent.enters",
        template_id="p2-sa-12-sarkhan-dragon-etb-v1",
        effects=({"op": "p2_sa_12_sarkhan_dragon_etb", "p2_sa_12_version": 1},),
        capability_deps=SARKHAN_DRAGON_ETB_CAPS,
        mechanics=("dragon-etb-trigger", "plus-one-counter", "temporary-dragon-flying", "cr-613-continuous-effects"),
        reason=(
            "Sarkhan, Dragon Ascendant requires a Dragon-ETB trigger "
            "adding a +1/+1 counter and granting Dragon and flying "
            "until end of turn."
        ),
        node_id="front:n2",
        exact_text=(
            "Whenever a Dragon you control enters, put a +1/+1 counter on Sarkhan. "
            "Until end of turn, Sarkhan becomes a Dragon in addition to his other "
            "types and gains flying."
        ),
        preserve_fields=_PRESERVE,
    ),
)


def compile_goddric_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Goddric, Cloaked Reveler", node_specs=(_GODDRIC_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def compile_kalitas_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Kalitas, Traitor of Ghet", node_specs=(_KALITAS_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def compile_pugnacious_hammerskull_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Pugnacious Hammerskull", node_specs=(_PUGNACIOUS_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def compile_sarkhan_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Sarkhan, Dragon Ascendant", node_specs=_SARKHAN_SPECS,
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    build_face_handler("Goddric, Cloaked Reveler", (_GODDRIC_SPEC,), source="p2_wire_sa_12"),
    build_face_handler("Kalitas, Traitor of Ghet", (_KALITAS_SPEC,), source="p2_wire_sa_12"),
    build_face_handler("Pugnacious Hammerskull", (_PUGNACIOUS_SPEC,), source="p2_wire_sa_12"),
    build_face_handler("Sarkhan, Dragon Ascendant", _SARKHAN_SPECS, source="p2_wire_sa_12"),
)
