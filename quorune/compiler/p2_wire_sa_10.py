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

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

PROMISE_OF_KAHLESS_CAPABILITY = (
    "spell.reanimate.optional_sac_klingon_or_warrior_return_all_other"
)
SWORD_OF_KAHLESS_CAPABILITY = (
    "static.equipped.plus2_attack_top5_klingon_or_warrior_to_battlefield"
)
TRIBBLE_CLUSTER_CAPABILITY = "trigger.dies.create_x_tribble_tokens_lki_power"
TUVOK_CAPABILITY = "trigger.etb.declare_attackers_reselect_up_to_two"
USS_DEFIANT_CAPABILITY = "trigger.etb.phase_out_self_and_up_to_one_creature"
USS_ENTERPRISE_C_CAPABILITY = (
    "trigger.etb_or_dies.optional_discard_hand_draw_equal"
)

PROMISE_OF_KAHLESS_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            PROMISE_OF_KAHLESS_CAPABILITY,
            "zone.reanimate.after_mandatory_creature_sacrifice",
            "zone.reanimate.fixed_target_set",
        }
    )
)

SWORD_OF_KAHLESS_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SWORD_OF_KAHLESS_CAPABILITY,
            "continuous.attached.fixed_characteristics",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

TRIBBLE_CLUSTER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            TRIBBLE_CLUSTER_CAPABILITY,
            "token.creation.fixed_definition",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

TUVOK_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            TUVOK_CAPABILITY,
            "combat.attack.reselect_batch_recipients",
            "combat.attack.reselect_recipient",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

USS_DEFIANT_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            USS_DEFIANT_CAPABILITY,
            "permanent.phasing.fixed_phase_out",
            "permanent.phasing.optional_single_creature_entry",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

USS_ENTERPRISE_C_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            USS_ENTERPRISE_C_CAPABILITY,
            "choice.hand.optional_apnap_whole_hand_redraw",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

_MARKER_FIELD = "p2_sa_10_version"

_PROMISE_TEXT = (
    "You may sacrifice a Klingon or Warrior. If you do, return all other "
    "Klingon and Warrior creature cards from your graveyard to the battlefield."
)
_SWORD_TEXT = (
    'Equipped creature gets +2/+2 and has "Whenever this creature attacks, '
    "look at the top five cards of your library. You may put a Klingon or "
    "Warrior creature card from among them onto the battlefield. Put the rest "
    'on the bottom of your library in a random order."'
)
_TRIBBLE_TEXT = (
    "When this creature dies, create X 1/1 white Tribble creature tokens "
    'with "This token can\'t block," where X is this creature\'s power.'
)
_TUVOK_TEXT = (
    "When Tuvok enters during the declare attackers step, choose up to two "
    "target attacking creatures. For each of them, you may reselect which "
    "player or permanent that creature is attacking. (A creature can't attack "
    "its controller.)"
)
_DEFIANT_TEXT = (
    "When U.S.S. Defiant enters, it and up to one target creature you control "
    "phase out. (Treat them and anything attached to them as though they don't "
    "exist until your next turn.)"
)
_ENTERPRISE_TEXT = (
    "When U.S.S. Enterprise-C enters or dies, you may discard your hand. "
    "If you do, draw a card for each card discarded this way."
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
        if _normalize(line_text) != _normalize(expected_text) and _normalize(target.text) != _normalize(expected_text):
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
        text = face.oracle_text[span.start:span.end]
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


def compile_promise_of_kahless_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="The Promise of Kahless",
        node_id="front:n1",
        expected_text=_PROMISE_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=PROMISE_OF_KAHLESS_CAPS,
        kind="spell_ability",
        active_zone="stack",
        event="spell.resolve",
        template_id="p2-sa-10-promise-of-kahless-v1",
        op_name="p2_sa_10_promise_of_kahless",
        mechanics=("optional-sacrifice", "mass-reanimate-subtype", "cr-608-resolving-spells"),
        reason=(
            "The Promise of Kahless requires optional Klingon/Warrior sacrifice "
            "followed by mass reanimation of all other Klingon/Warrior creature cards."
        ),
    )


def compile_sword_of_kahless_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="The Sword of Kahless",
        node_id="front:n1",
        expected_text=_SWORD_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=SWORD_OF_KAHLESS_CAPS,
        kind="static_ability",
        active_zone="battlefield",
        event=None,
        template_id="p2-sa-10-sword-of-kahless-v1",
        op_name="p2_sa_10_sword_of_kahless",
        mechanics=("equipment-static-grant", "attack-look-top-five", "cr-613-continuous-effects"),
        reason=(
            "The Sword of Kahless requires equipped +2/+2 and granted attack trigger "
            "looking at top five for a Klingon or Warrior creature card."
        ),
    )


def compile_tribble_cluster_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Tribble Cluster",
        node_id="front:n2",
        expected_text=_TRIBBLE_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=TRIBBLE_CLUSTER_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="permanent.dies",
        template_id="p2-sa-10-tribble-cluster-dies-v1",
        op_name="p2_sa_10_tribble_cluster_dies",
        mechanics=("dies-trigger", "last-known-information", "token-creation-cant-block"),
        reason=(
            "Tribble Cluster requires a dies trigger creating X 1/1 white Tribble tokens "
            "that can't block using last-known battlefield power."
        ),
    )


def compile_tuvok_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Tuvok, Chief Tactical Officer",
        node_id="front:n2",
        expected_text=_TUVOK_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=TUVOK_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="permanent.enters",
        template_id="p2-sa-10-tuvok-reselect-v1",
        op_name="p2_sa_10_tuvok_reselect",
        mechanics=("declare-attackers-etb", "reselect-attacking-defender", "cr-506-combat"),
        reason=(
            "Tuvok, Chief Tactical Officer requires a declare-attackers-step ETB trigger "
            "that reselects who up to two target attacking creatures are attacking."
        ),
    )


def compile_uss_defiant_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="U.S.S. Defiant, Mirror Migrant",
        node_id="front:n2",
        expected_text=_DEFIANT_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=USS_DEFIANT_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="permanent.enters",
        template_id="p2-sa-10-uss-defiant-phase-out-v1",
        op_name="p2_sa_10_uss_defiant_phase_out",
        mechanics=("phasing", "optional-target-fizzle", "cr-702-26-phasing"),
        reason=(
            "U.S.S. Defiant, Mirror Migrant requires an ETB trigger phasing out itself "
            "and up to one target creature you control."
        ),
    )


def compile_uss_enterprise_c_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="U.S.S. Enterprise-C, Time-Tossed",
        node_id="front:n1",
        expected_text=_ENTERPRISE_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=USS_ENTERPRISE_C_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="permanent.enters_or_dies",
        template_id="p2-sa-10-uss-enterprise-c-wheel-v1",
        op_name="p2_sa_10_uss_enterprise_c_wheel",
        mechanics=("enters-or-dies-trigger", "optional-discard-hand-draw", "cr-603-triggers"),
        reason=(
            "U.S.S. Enterprise-C, Time-Tossed requires an enters-or-dies trigger "
            "optionally discarding the controller's hand to draw that many cards."
        ),
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({"The Promise of Kahless"}),
        compile_fn=compile_promise_of_kahless_faces,
        source="p2_wire_sa_10",
        required_capabilities=PROMISE_OF_KAHLESS_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"The Sword of Kahless"}),
        compile_fn=compile_sword_of_kahless_faces,
        source="p2_wire_sa_10",
        required_capabilities=SWORD_OF_KAHLESS_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Tribble Cluster"}),
        compile_fn=compile_tribble_cluster_faces,
        source="p2_wire_sa_10",
        required_capabilities=TRIBBLE_CLUSTER_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Tuvok, Chief Tactical Officer"}),
        compile_fn=compile_tuvok_faces,
        source="p2_wire_sa_10",
        required_capabilities=TUVOK_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"U.S.S. Defiant, Mirror Migrant"}),
        compile_fn=compile_uss_defiant_faces,
        source="p2_wire_sa_10",
        required_capabilities=USS_DEFIANT_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"U.S.S. Enterprise-C, Time-Tossed"}),
        compile_fn=compile_uss_enterprise_c_faces,
        source="p2_wire_sa_10",
        required_capabilities=USS_ENTERPRISE_C_CAPS,
    ),
)
