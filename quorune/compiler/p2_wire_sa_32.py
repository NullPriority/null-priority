"""P2 face-handler wiring for Stage A ``sa-32`` (6 newest Commander precon cards).

Preserves every already-exact node and face untouched:
- Augusta, Order Returned: front:n2 residual wired; front:n1 (Flying, vigilance) preserved
- Brass Infiniscope: front:n1 residual wired
- Changing Loyalty: front:n2 residual wired; front:n1:flash, front:n3, front:n4 preserved
- Dirgur Focusmage // Braingeyser: Dirgur Focusmage:n2 and Braingeyser:n1 residuals wired;
  Dirgur Focusmage:n1 cost modifier preserved
- Eccentric Pestfinder // Turn Stones: Turn Stones:n1 residual wired;
  Eccentric Pestfinder face already 100% exact (NO handler registered)
- Elusive Otter // Grove's Bounty: Grove's Bounty:n1 residual wired;
  Elusive Otter face already 100% exact (NO handler registered)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

AUGUSTA_CAPABILITY = "trigger.attack.each_player_exile_gy_reflexive_nonland_counters"
BRASS_INFINISCOPE_CAPABILITY = (
    "mana.activated.colorless_two_delayed_next_x_spell_draw_half_x_life"
)
CHANGING_LOYALTY_CAPABILITY = "casting.additional_cost.replicate_fixed_mana_aura"
DIRGUR_FOCUSMAGE_CAPABILITY = (
    "trigger.spell_cast.hand_mv5_instant_sorcery_becomes_prepared"
)
BRAINGEYSER_CAPABILITY = "spell.draw.target_player_x_cards"
TURN_STONES_CAPABILITY = "spell.token.each_opponent_pest_death_gain_life"
GROVES_BOUNTY_CAPABILITY = "spell.adventure.distribute_x_plus1_counters_controlled"

AUGUSTA_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            AUGUSTA_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

BRASS_INFINISCOPE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            BRASS_INFINISCOPE_CAPABILITY,
            "mana.activated.fixed_output",
            "trigger.event.first_x_cost_spell_cast",
            "trigger.placement.apnap",
        }
    )
)

CHANGING_LOYALTY_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            CHANGING_LOYALTY_CAPABILITY,
            "casting.additional_cost.replicate_fixed_mana",
            "trigger.placement.apnap",
        }
    )
)

DIRGUR_FOCUSMAGE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            DIRGUR_FOCUSMAGE_CAPABILITY,
            "casting.cost.modifier.fixed_query",
            "trigger.event.normalized_spell_cast",
            "trigger.placement.apnap",
        }
    )
)

BRAINGEYSER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            BRAINGEYSER_CAPABILITY,
        }
    )
)

TURN_STONES_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            TURN_STONES_CAPABILITY,
            "life.gain.fixed_public_scope",
            "token.creation.fixed_distributed",
        }
    )
)

GROVES_BOUNTY_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            GROVES_BOUNTY_CAPABILITY,
            "casting.lifecycle.adventure",
        }
    )
)

_MARKER_FIELD = "p2_sa_32_version"

_AUGUSTA_TEXT = (
    "Whenever Augusta attacks, each player exiles a card from their graveyard. "
    "When one or more nonland cards are exiled this way, put that many +1/+1 "
    "counters on target attacking creature."
)
_BRASS_INFINISCOPE_TEXT = (
    "{T}: Add {C}{C}. When you next cast a spell with {X} in its mana cost this "
    "turn, you draw a card and gain half X life, rounded down."
)
_CHANGING_LOYALTY_TEXT = (
    "Replicate {2} (When you cast this spell, copy it for each time you paid "
    "its replicate cost. You may choose new targets for the copies. Copies "
    "become tokens.)"
)
_DIRGUR_FOCUSMAGE_TEXT = (
    "Whenever you cast an instant or sorcery spell with mana value 5 or "
    "greater from your hand, this creature becomes prepared."
)
_BRAINGEYSER_TEXT = "Target player draws X cards."
_TURN_STONES_TEXT = (
    'For each opponent, you create a 1/1 black and green Pest creature token '
    'with "When this token dies, you gain 1 life."'
)
_GROVES_BOUNTY_TEXT = (
    "Distribute X +1/+1 counters among any number of target creatures you "
    "control. (Then exile this card. You may cast the creature later from exile.)"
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
        expected_line = material_line_for(expected_text)
        if (
            _normalize(line_text) != _normalize(expected_line)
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


def compile_augusta_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Augusta, Order Returned",
        node_id="front:n2",
        expected_text=_AUGUSTA_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=AUGUSTA_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.attacks",
        template_id="p2-sa-32-augusta-attack-exile-reflexive-v1",
        op_name="p2_sa_32_augusta_attack_exile_reflexive",
        mechanics=("apnap-choice", "reflexive-trigger", "cr-603-12-reflexive"),
        reason=(
            "Augusta, Order Returned requires an attack trigger where each player "
            "chooses a graveyard card in turn order to exile simultaneously, firing "
            "a reflexive +1/+1 counter trigger for nonland cards exiled."
        ),
    )


def compile_brass_infiniscope_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Brass Infiniscope",
        node_id="front:n1",
        expected_text=_BRASS_INFINISCOPE_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=BRASS_INFINISCOPE_CAPS,
        kind="activated_ability",
        active_zone="battlefield",
        event=None,
        template_id="p2-sa-32-brass-infiniscope-mana-delayed-x-v1",
        op_name="p2_sa_32_brass_infiniscope_mana_delayed_x",
        mechanics=("mana-ability", "delayed-trigger", "cr-603-7-delayed-triggers"),
        reason=(
            "Brass Infiniscope requires a mana ability adding {C}{C} and creating a "
            "delayed trigger on the next {X}-cost spell cast this turn to draw a card "
            "and gain half X life, rounded down."
        ),
    )


def compile_changing_loyalty_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Changing Loyalty",
        node_id="front:n2",
        expected_text=_CHANGING_LOYALTY_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=CHANGING_LOYALTY_CAPS,
        kind="keyword_ability",
        active_zone="stack",
        event=None,
        template_id="p2-sa-32-changing-loyalty-replicate-aura-v1",
        op_name="p2_sa_32_changing_loyalty_replicate_aura",
        mechanics=("replicate", "copy-permanent-spell", "cr-702-56-replicate"),
        reason=(
            "Changing Loyalty requires Replicate {2} support on an Aura permanent "
            "spell, creating non-cast token copies on the stack."
        ),
    )


def compile_dirgur_focusmage_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Dirgur Focusmage",
        node_id="Dirgur Focusmage:n2",
        expected_text=_DIRGUR_FOCUSMAGE_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=DIRGUR_FOCUSMAGE_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="spell.cast",
        template_id="p2-sa-32-dirgur-focusmage-prepare-trigger-v1",
        op_name="p2_sa_32_dirgur_focusmage_prepare_trigger",
        mechanics=("prepare", "mana-value-check", "spell-cast-from-hand"),
        reason=(
            "Dirgur Focusmage requires a trigger when casting an instant or sorcery "
            "with base mana value 5+ from hand to become prepared."
        ),
    )


def compile_braingeyser_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Braingeyser",
        node_id="Braingeyser:n1",
        expected_text=_BRAINGEYSER_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=BRAINGEYSER_CAPS,
        kind="spell_ability",
        active_zone="stack",
        event=None,
        template_id="p2-sa-32-braingeyser-x-draw-v1",
        op_name="p2_sa_32_braingeyser_x_draw",
        mechanics=("variable-x-draw", "cr-121-drawing-a-card"),
        reason=(
            "Braingeyser requires a targeted variable-X card draw spell ability."
        ),
    )


def compile_turn_stones_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Turn Stones",
        node_id="Turn Stones:n1",
        expected_text=_TURN_STONES_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=TURN_STONES_CAPS,
        kind="spell_ability",
        active_zone="stack",
        event=None,
        template_id="p2-sa-32-turn-stones-pest-tokens-v1",
        op_name="p2_sa_32_turn_stones_pest_tokens",
        mechanics=("per-opponent-token", "pest-token", "cr-111-tokens"),
        reason=(
            "Turn Stones requires creating one 1/1 black and green Pest creature "
            "token with a death life-gain trigger per opponent."
        ),
    )


def compile_groves_bounty_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Grove's Bounty",
        node_id="Grove's Bounty:n1",
        expected_text=_GROVES_BOUNTY_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=GROVES_BOUNTY_CAPS,
        kind="spell_ability",
        active_zone="stack",
        event=None,
        template_id="p2-sa-32-groves-bounty-distribute-x-v1",
        op_name="p2_sa_32_groves_bounty_distribute_x",
        mechanics=("distribute-counters", "adventure", "cr-601-2d-distribution"),
        reason=(
            "Grove's Bounty requires distributing X +1/+1 counters among any number "
            "of target creatures you control with Adventure exile on resolution."
        ),
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({"Augusta, Order Returned"}),
        compile_fn=compile_augusta_faces,
        source="p2_wire_sa_32",
        required_capabilities=AUGUSTA_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Brass Infiniscope"}),
        compile_fn=compile_brass_infiniscope_faces,
        source="p2_wire_sa_32",
        required_capabilities=BRASS_INFINISCOPE_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Changing Loyalty"}),
        compile_fn=compile_changing_loyalty_faces,
        source="p2_wire_sa_32",
        required_capabilities=CHANGING_LOYALTY_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Dirgur Focusmage"}),
        compile_fn=compile_dirgur_focusmage_faces,
        source="p2_wire_sa_32",
        required_capabilities=DIRGUR_FOCUSMAGE_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Braingeyser"}),
        compile_fn=compile_braingeyser_faces,
        source="p2_wire_sa_32",
        required_capabilities=BRAINGEYSER_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Turn Stones"}),
        compile_fn=compile_turn_stones_faces,
        source="p2_wire_sa_32",
        required_capabilities=TURN_STONES_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Grove's Bounty"}),
        compile_fn=compile_groves_bounty_faces,
        source="p2_wire_sa_32",
        required_capabilities=GROVES_BOUNTY_CAPS,
    ),
)
