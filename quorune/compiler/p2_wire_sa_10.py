"""P2 face-handler wiring for Stage A ``sa-10`` (6 newest ``2026-11-13 TRC`` cards).

Preserves every already-exact node untouched:
- The Promise of Kahless (front:n1 residual)
- The Sword of Kahless (front:n1 residual; front:n2 Equip {2} preserved)
- Tribble Cluster (front:n2 residual; front:n1 combat counter trigger preserved)
- Tuvok, Chief Tactical Officer (front:n2 residual; front:n1:flash preserved)
- U.S.S. Defiant, Mirror Migrant (front:n2 residual; flash, station, 8+ | Flying, station-symbol-scope preserved)
- U.S.S. Enterprise-C, Time-Tossed (front:n1 residual; station, 3+ | Flying, station-symbol-scope preserved)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler, rewrite_residual_nodes

PROMISE_OF_KAHLESS_CAPABILITY = "spell.reanimate.optional_sac_klingon_or_warrior_return_all_other"
SWORD_OF_KAHLESS_CAPABILITY = "static.equipped.plus2_attack_top5_klingon_or_warrior_to_battlefield"
TRIBBLE_CLUSTER_CAPABILITY = "trigger.dies.create_x_tribble_tokens_lki_power"
TUVOK_CAPABILITY = "trigger.etb.declare_attackers_reselect_up_to_two"
USS_DEFIANT_CAPABILITY = "trigger.etb.phase_out_self_and_up_to_one_creature"
USS_ENTERPRISE_C_CAPABILITY = "trigger.etb_or_dies.optional_discard_hand_draw_equal"

PROMISE_OF_KAHLESS_CAPS: tuple[str, ...] = tuple(
    sorted({PROMISE_OF_KAHLESS_CAPABILITY, "zone.reanimate.after_mandatory_creature_sacrifice", "zone.reanimate.fixed_target_set"})
)
SWORD_OF_KAHLESS_CAPS: tuple[str, ...] = tuple(
    sorted({SWORD_OF_KAHLESS_CAPABILITY, "continuous.attached.fixed_characteristics", "trigger.event.normalized_public_action", "trigger.placement.apnap"})
)
TRIBBLE_CLUSTER_CAPS: tuple[str, ...] = tuple(
    sorted({TRIBBLE_CLUSTER_CAPABILITY, "token.creation.fixed_definition", "trigger.event.normalized_public_action", "trigger.placement.apnap"})
)
TUVOK_CAPS: tuple[str, ...] = tuple(
    sorted({TUVOK_CAPABILITY, "combat.attack.reselect_batch_recipients", "combat.attack.reselect_recipient", "trigger.event.normalized_public_action", "trigger.placement.apnap"})
)
USS_DEFIANT_CAPS: tuple[str, ...] = tuple(
    sorted({USS_DEFIANT_CAPABILITY, "permanent.phasing.fixed_phase_out", "permanent.phasing.optional_single_creature_entry", "trigger.event.normalized_public_action", "trigger.placement.apnap"})
)
USS_ENTERPRISE_C_CAPS: tuple[str, ...] = tuple(
    sorted({USS_ENTERPRISE_C_CAPABILITY, "choice.hand.optional_apnap_whole_hand_redraw", "trigger.event.normalized_public_action", "trigger.placement.apnap"})
)

_PRESERVE = frozenset({"event_condition"})

_PROMISE_SPEC = NodeWireSpec(
    kind="spell_ability",
    active_zone="stack",
    event="spell.resolve",
    template_id="p2-sa-10-promise-of-kahless-v1",
    effects=({"op": "p2_sa_10_promise_of_kahless", "p2_sa_10_version": 1},),
    capability_deps=PROMISE_OF_KAHLESS_CAPS,
    mechanics=("optional-sacrifice", "mass-reanimate-subtype", "cr-608-resolving-spells"),
    reason=(
        "The Promise of Kahless requires optional Klingon/Warrior sacrifice "
        "followed by mass reanimation of all other Klingon/Warrior creature cards."
    ),
    node_id="front:n1",
    exact_text=(
        "You may sacrifice a Klingon or Warrior. If you do, return all other "
        "Klingon and Warrior creature cards from your graveyard to the battlefield."
    ),
    preserve_fields=_PRESERVE,
)

_SWORD_SPEC = NodeWireSpec(
    kind="static_ability",
    active_zone="battlefield",
    event=None,
    template_id="p2-sa-10-sword-of-kahless-v1",
    effects=({"op": "p2_sa_10_sword_of_kahless", "p2_sa_10_version": 1},),
    capability_deps=SWORD_OF_KAHLESS_CAPS,
    mechanics=("equipment-static-grant", "attack-look-top-five", "cr-613-continuous-effects"),
    reason=(
        "The Sword of Kahless requires equipped +2/+2 and granted attack trigger "
        "looking at top five for a Klingon or Warrior creature card."
    ),
    node_id="front:n1",
    exact_text=(
        'Equipped creature gets +2/+2 and has "Whenever this creature attacks, '
        "look at the top five cards of your library. You may put a Klingon or "
        "Warrior creature card from among them onto the battlefield. Put the rest "
        'on the bottom of your library in a random order."'
    ),
    preserve_fields=_PRESERVE,
)

_TRIBBLE_SPEC = NodeWireSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="permanent.dies",
    template_id="p2-sa-10-tribble-cluster-dies-v1",
    effects=({"op": "p2_sa_10_tribble_cluster_dies", "p2_sa_10_version": 1},),
    capability_deps=TRIBBLE_CLUSTER_CAPS,
    mechanics=("dies-trigger", "last-known-information", "token-creation-cant-block"),
    reason=(
        "Tribble Cluster requires a dies trigger creating X 1/1 white Tribble tokens "
        "that can't block using last-known battlefield power."
    ),
    node_id="front:n2",
    exact_text=(
        "When this creature dies, create X 1/1 white Tribble creature tokens "
        'with "This token can\'t block," where X is this creature\'s power.'
    ),
    preserve_fields=_PRESERVE,
)

_TUVOK_SPEC = NodeWireSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="permanent.enters",
    template_id="p2-sa-10-tuvok-reselect-v1",
    effects=({"op": "p2_sa_10_tuvok_reselect", "p2_sa_10_version": 1},),
    capability_deps=TUVOK_CAPS,
    mechanics=("declare-attackers-etb", "reselect-attacking-defender", "cr-506-combat"),
    reason=(
        "Tuvok, Chief Tactical Officer requires a declare-attackers-step ETB trigger "
        "that reselects who up to two target attacking creatures are attacking."
    ),
    node_id="front:n2",
    exact_text=(
        "When Tuvok enters during the declare attackers step, choose up to two "
        "target attacking creatures. For each of them, you may reselect which "
        "player or permanent that creature is attacking. (A creature can't attack "
        "its controller.)"
    ),
    preserve_fields=_PRESERVE,
)

_DEFIANT_SPEC = NodeWireSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="permanent.enters",
    template_id="p2-sa-10-uss-defiant-phase-out-v1",
    effects=({"op": "p2_sa_10_uss_defiant_phase_out", "p2_sa_10_version": 1},),
    capability_deps=USS_DEFIANT_CAPS,
    mechanics=("phasing", "optional-target-fizzle", "cr-702-26-phasing"),
    reason=(
        "U.S.S. Defiant, Mirror Migrant requires an ETB trigger phasing out itself "
        "and up to one target creature you control."
    ),
    node_id="front:n2",
    exact_text=(
        "When U.S.S. Defiant enters, it and up to one target creature you control "
        "phase out. (Treat them and anything attached to them as though they don't "
        "exist until your next turn.)"
    ),
    preserve_fields=_PRESERVE,
)

_ENTERPRISE_SPEC = NodeWireSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="permanent.enters_or_dies",
    template_id="p2-sa-10-uss-enterprise-c-wheel-v1",
    effects=({"op": "p2_sa_10_uss_enterprise_c_wheel", "p2_sa_10_version": 1},),
    capability_deps=USS_ENTERPRISE_C_CAPS,
    mechanics=("enters-or-dies-trigger", "optional-discard-hand-draw", "cr-603-triggers"),
    reason=(
        "U.S.S. Enterprise-C, Time-Tossed requires an enters-or-dies trigger "
        "optionally discarding the controller's hand to draw that many cards."
    ),
    node_id="front:n1",
    exact_text=(
        "When U.S.S. Enterprise-C enters or dies, you may discard your hand. "
        "If you do, draw a card for each card discarded this way."
    ),
    preserve_fields=_PRESERVE,
)


def compile_promise_of_kahless_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="The Promise of Kahless", node_specs=(_PROMISE_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def compile_sword_of_kahless_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="The Sword of Kahless", node_specs=(_SWORD_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def compile_tribble_cluster_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Tribble Cluster", node_specs=(_TRIBBLE_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def compile_tuvok_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Tuvok, Chief Tactical Officer", node_specs=(_TUVOK_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def compile_uss_defiant_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="U.S.S. Defiant, Mirror Migrant", node_specs=(_DEFIANT_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def compile_uss_enterprise_c_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="U.S.S. Enterprise-C, Time-Tossed", node_specs=(_ENTERPRISE_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    build_face_handler("The Promise of Kahless", (_PROMISE_SPEC,), source="p2_wire_sa_10"),
    build_face_handler("The Sword of Kahless", (_SWORD_SPEC,), source="p2_wire_sa_10"),
    build_face_handler("Tribble Cluster", (_TRIBBLE_SPEC,), source="p2_wire_sa_10"),
    build_face_handler("Tuvok, Chief Tactical Officer", (_TUVOK_SPEC,), source="p2_wire_sa_10"),
    build_face_handler("U.S.S. Defiant, Mirror Migrant", (_DEFIANT_SPEC,), source="p2_wire_sa_10"),
    build_face_handler("U.S.S. Enterprise-C, Time-Tossed", (_ENTERPRISE_SPEC,), source="p2_wire_sa_10"),
)
