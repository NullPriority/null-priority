"""P2 face-handler wiring for Stage A batch ``sa-07``.

Wires the 4 residual TRC cards in ``quorune/rules/p2_sa_07.py``:
- Lieutenant Nyota Uhura (front:n1)
- Lt. Arex, Ever-Adapting (front:n3; front:n1 Trample and front:n2 P/T CDA preserved untouched)
- Pavel Chekov, First Posting (front:n1)
- Planet Killer (front:n3; front:n1 Flying/indestructible and front:n2 attacks-each-combat preserved untouched)

Leaves already-exact cards untouched:
- Optimization Annex (exact in all profiles)
- Own the Day (exact in ``commander_review``; Battlefront reduction uses existing
  ``commander_review``-scoped trusted capability ``quantity_expression.opponents_attacked_this_turn``)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

UHURA_CAPABILITY = "activated.exile.opponent_top_distinct_lands_free_instant_sorcery_cast_bottom_random"
AREX_CAPABILITY = "trigger.etb.draw_three_optional_put_up_to_three_lands_tapped"
CHEKOV_CAPABILITY = "replacement.draw.optional_choose_land_or_nonland_reveal_bottom_random"
PLANET_KILLER_CAPABILITY = "trigger.combat_damage.player_self_plus_one_counters_per_land_controlled"

UHURA_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            UHURA_CAPABILITY,
            "activation.mana_cost.static_generic",
            "casting.alternative_cost.conditional_zero_mana",
            "quantity_expression.distinct_public_names",
        }
    )
)

AREX_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            AREX_CAPABILITY,
            "quantity_expression.distinct_public_names",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        }
    )
)

CHEKOV_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            CHEKOV_CAPABILITY,
            "replacement.draw.opponent_multidraw_split",
            "zone.draw.replacement.controller_library_choice",
        }
    )
)

PLANET_KILLER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            PLANET_KILLER_CAPABILITY,
            "counter.producer.fixed_effect",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

_MARKER_FIELD = "p2_sa_07_version"

_UHURA_TEXT = (
    "Strange new worlds — {4}, {T}: Target opponent exiles the top X cards of their library, "
    "where X is the number of differently named lands you control. You may cast an instant or "
    "sorcery spell from among them without paying its mana cost. Then that player puts the rest "
    "on the bottom of their library in a random order."
)

_AREX_TEXT = (
    "When Lt. Arex enters, draw three cards. You may put up to three land cards from your hand "
    "onto the battlefield tapped."
)

_CHEKOV_TEXT = (
    "If you would draw a card, you may instead choose land or nonland and reveal cards from "
    "the top of your library until you reveal a card of the chosen kind. Put that card into "
    "your hand and put all other cards revealed this way on the bottom of your library in a "
    "random order."
)

_PLANET_KILLER_TEXT = (
    "Whenever this creature deals combat damage to a player, put a +1/+1 counter on it for "
    "each land that player controls."
)


def _norm(text: str) -> str:
    return " ".join(str(text or "").split()).casefold()


def _replace_node_with_gated_node(
    face: OracleFaceIR,
    *,
    node_index: int,
    expected_text: str,
    required_caps: tuple[str, ...],
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
    template_id: str,
    operation: str,
    reason: str,
    mechanics: tuple[str, ...],
) -> OracleFaceIR:
    nodes = list(face.nodes)
    if node_index >= len(nodes):
        return face
    target = nodes[node_index]
    if target.exact and not target.residual_ids:
        return face
    line_text = material_line_for(target.text)
    if _norm(line_text) != _norm(expected_text) and _norm(target.text) != _norm(expected_text):
        return face

    drop_ids = set(target.residual_ids)
    residuals = [r for r in face.residuals if r.residual_id not in drop_ids]

    gate = explicit_capabilities_gate(
        required_caps,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    closure = gate.closure
    span = SourceSpan(target.span.start, target.span.end, target.span.line)
    text = face.oracle_text[span.start : span.end]
    blocked = (
        (
            append_residual(
                residuals,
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
        kind=target.kind,
        text=text,
        span=span,
        active_zone=target.active_zone,
        event=target.event,
        event_condition=target.event_condition,
        lowerable=False,
        exact=not blocked,
        template_id=template_id,
        effects=({"op": operation, _MARKER_FIELD: 1},),
        mechanics=tuple(dict.fromkeys((*target.mechanics, *mechanics))),
        residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
    nodes[node_index] = new_node
    return OracleFaceIR(
        face_id=face.face_id,
        face_name=face.face_name,
        oracle_text=face.oracle_text,
        nodes=tuple(nodes),
        residuals=tuple(residuals),
    )


def compile_uhura_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Lieutenant Nyota Uhura" or len(face.nodes) != 1:
            updated.append(face)
            continue
        updated.append(
            _replace_node_with_gated_node(
                face,
                node_index=0,
                expected_text=_UHURA_TEXT,
                required_caps=UHURA_CAPS,
                material_line_for=material_line_for,
                capability_registry=capability_registry,
                capability_profile=capability_profile,
                template_id="sa-07-uhura-activated-exile-free-cast-v1",
                operation="sa_07_uhura_exile_free_cast",
                reason=(
                    "Lieutenant Nyota Uhura requires distinct-land top-library exile, "
                    "free instant/sorcery cast rules, and random bottom ordering."
                ),
                mechanics=(
                    "sa-07-uhura-strange-new-worlds",
                    "cr-118-9-without-paying-mana-cost",
                    "cr-602-activated-abilities",
                ),
            )
        )
    return tuple(updated)


def compile_arex_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Lt. Arex, Ever-Adapting" or len(face.nodes) != 3:
            updated.append(face)
            continue
        # Preserve already-exact front:n1 (Trample) and front:n2 (P/T CDA) untouched.
        updated.append(
            _replace_node_with_gated_node(
                face,
                node_index=2,
                expected_text=_AREX_TEXT,
                required_caps=AREX_CAPS,
                material_line_for=material_line_for,
                capability_registry=capability_registry,
                capability_profile=capability_profile,
                template_id="sa-07-arex-etb-draw-three-lands-tapped-v1",
                operation="sa_07_arex_etb_draw_lands",
                reason=(
                    "Lt. Arex, Ever-Adapting requires ETB draw three followed by optional "
                    "put up to three land cards from hand onto the battlefield tapped."
                ),
                mechanics=(
                    "sa-07-arex-etb",
                    "cr-603-handling-triggered-abilities",
                ),
            )
        )
    return tuple(updated)


def compile_chekov_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Pavel Chekov, First Posting" or len(face.nodes) != 1:
            updated.append(face)
            continue
        updated.append(
            _replace_node_with_gated_node(
                face,
                node_index=0,
                expected_text=_CHEKOV_TEXT,
                required_caps=CHEKOV_CAPS,
                material_line_for=material_line_for,
                capability_registry=capability_registry,
                capability_profile=capability_profile,
                template_id="sa-07-chekov-draw-replacement-v1",
                operation="sa_07_chekov_draw_replacement",
                reason=(
                    "Pavel Chekov, First Posting requires optional per-draw replacement "
                    "choosing land or nonland with reveal and random bottom ordering."
                ),
                mechanics=(
                    "sa-07-chekov-draw-replacement",
                    "cr-614-replacement-effects",
                    "cr-121-drawing-a-card",
                ),
            )
        )
    return tuple(updated)


def compile_planet_killer_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Planet Killer" or len(face.nodes) != 3:
            updated.append(face)
            continue
        # Preserve already-exact front:n1 (Flying, indestructible) and front:n2 (must attack).
        updated.append(
            _replace_node_with_gated_node(
                face,
                node_index=2,
                expected_text=_PLANET_KILLER_TEXT,
                required_caps=PLANET_KILLER_CAPS,
                material_line_for=material_line_for,
                capability_registry=capability_registry,
                capability_profile=capability_profile,
                template_id="sa-07-planet-killer-combat-damage-counters-v1",
                operation="sa_07_planet_killer_counters",
                reason=(
                    "Planet Killer requires combat-damage-to-player trigger adding a +1/+1 "
                    "counter for each land that player controls."
                ),
                mechanics=(
                    "sa-07-planet-killer-combat-damage",
                    "cr-603-handling-triggered-abilities",
                    "cr-122-counters",
                ),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({"Lieutenant Nyota Uhura"}),
        compile_fn=compile_uhura_faces,
        source="p2_wire_sa_07",
        required_capabilities=UHURA_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Lt. Arex, Ever-Adapting"}),
        compile_fn=compile_arex_faces,
        source="p2_wire_sa_07",
        required_capabilities=AREX_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Pavel Chekov, First Posting"}),
        compile_fn=compile_chekov_faces,
        source="p2_wire_sa_07",
        required_capabilities=CHEKOV_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Planet Killer"}),
        compile_fn=compile_planet_killer_faces,
        source="p2_wire_sa_07",
        required_capabilities=PLANET_KILLER_CAPS,
    ),
)

__all__ = [
    "AREX_CAPABILITY",
    "AREX_CAPS",
    "CHEKOV_CAPABILITY",
    "CHEKOV_CAPS",
    "P2_FACE_HANDLERS",
    "PLANET_KILLER_CAPABILITY",
    "PLANET_KILLER_CAPS",
    "UHURA_CAPABILITY",
    "UHURA_CAPS",
    "compile_arex_faces",
    "compile_chekov_faces",
    "compile_planet_killer_faces",
    "compile_uhura_faces",
]
