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

from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler, rewrite_residual_nodes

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

_PRESERVE = frozenset({"kind", "active_zone", "event", "event_condition"})

_UHURA_SPEC = NodeWireSpec(
    kind="activated_ability",
    active_zone="battlefield",
    event=None,
    template_id="sa-07-uhura-activated-exile-free-cast-v1",
    effects=({"op": "sa_07_uhura_exile_free_cast", "p2_sa_07_version": 1},),
    capability_deps=UHURA_CAPS,
    mechanics=("sa-07-uhura-strange-new-worlds", "cr-118-9-without-paying-mana-cost", "cr-602-activated-abilities"),
    reason=(
        "Lieutenant Nyota Uhura requires distinct-land top-library exile, "
        "free instant/sorcery cast rules, and random bottom ordering."
    ),
    node_index=0,
    exact_text=(
        "Strange new worlds — {4}, {T}: Target opponent exiles the top X cards of their library, "
        "where X is the number of differently named lands you control. You may cast an instant or "
        "sorcery spell from among them without paying its mana cost. Then that player puts the rest "
        "on the bottom of their library in a random order."
    ),
    preserve_fields=_PRESERVE,
)

_AREX_SPEC = NodeWireSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event=None,
    template_id="sa-07-arex-etb-draw-three-lands-tapped-v1",
    effects=({"op": "sa_07_arex_etb_draw_lands", "p2_sa_07_version": 1},),
    capability_deps=AREX_CAPS,
    mechanics=("cr-603-handling-triggered-abilities", "trigger-event-normalized-zone-change", "sa-07-arex-etb"),
    reason=(
        "Lt. Arex, Ever-Adapting requires ETB draw three followed by optional "
        "put up to three land cards from hand onto the battlefield tapped."
    ),
    node_index=2,
    exact_text=(
        "When Lt. Arex enters, draw three cards. You may put up to three land cards from your hand "
        "onto the battlefield tapped."
    ),
    preserve_fields=_PRESERVE,
)

_CHEKOV_SPEC = NodeWireSpec(
    kind="replacement_effect",
    active_zone="battlefield",
    event=None,
    template_id="sa-07-chekov-draw-replacement-v1",
    effects=({"op": "sa_07_chekov_draw_replacement", "p2_sa_07_version": 1},),
    capability_deps=CHEKOV_CAPS,
    mechanics=("sa-07-chekov-draw-replacement", "cr-614-replacement-effects", "cr-121-drawing-a-card"),
    reason=(
        "Pavel Chekov, First Posting requires optional per-draw replacement "
        "choosing land or nonland with reveal and random bottom ordering."
    ),
    node_index=0,
    exact_text=(
        "If you would draw a card, you may instead choose land or nonland and reveal cards from "
        "the top of your library until you reveal a card of the chosen kind. Put that card into "
        "your hand and put all other cards revealed this way on the bottom of your library in a "
        "random order."
    ),
    preserve_fields=_PRESERVE,
)

_PLANET_KILLER_SPEC = NodeWireSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event=None,
    template_id="sa-07-planet-killer-combat-damage-counters-v1",
    effects=({"op": "sa_07_planet_killer_counters", "p2_sa_07_version": 1},),
    capability_deps=PLANET_KILLER_CAPS,
    mechanics=("cr-603-handling-triggered-abilities", "sa-07-planet-killer-combat-damage", "cr-122-counters"),
    reason=(
        "Planet Killer requires combat-damage-to-player trigger adding a +1/+1 "
        "counter for each land that player controls."
    ),
    node_index=2,
    exact_text=(
        "Whenever this creature deals combat damage to a player, put a +1/+1 counter on it for "
        "each land that player controls."
    ),
    preserve_fields=_PRESERVE,
)


def compile_uhura_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Lieutenant Nyota Uhura", node_specs=(_UHURA_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=1,
    )


def compile_arex_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Lt. Arex, Ever-Adapting", node_specs=(_AREX_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=3,
    )


def compile_chekov_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Pavel Chekov, First Posting", node_specs=(_CHEKOV_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=1,
    )


def compile_planet_killer_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Planet Killer", node_specs=(_PLANET_KILLER_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=3,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    build_face_handler("Lieutenant Nyota Uhura", (_UHURA_SPEC,), source="p2_wire_sa_07", expected_node_count=1),
    build_face_handler("Lt. Arex, Ever-Adapting", (_AREX_SPEC,), source="p2_wire_sa_07", expected_node_count=3),
    build_face_handler("Pavel Chekov, First Posting", (_CHEKOV_SPEC,), source="p2_wire_sa_07", expected_node_count=1),
    build_face_handler("Planet Killer", (_PLANET_KILLER_SPEC,), source="p2_wire_sa_07", expected_node_count=3),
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
