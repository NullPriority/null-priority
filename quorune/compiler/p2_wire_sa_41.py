"""P2 face-handler wiring for Stage A ``sa-41`` (6 newest Commander precon cards).

Preserves every already-exact node untouched:
- Cream of the Crop (front:n1 residual wired)
- Eventide's Shadow (front:n1 residual wired)
- Ferrafor, Young Yew (front:n1 residual wired; front:n2 all-kind-counter-doubling-v1 preserved)
- Haunting Voyage (front:n1 residual wired; front:n2 fixed-public-cast-lifecycle-v1 Foretell preserved)
- Hoarder's Greed (front:n1 residual wired)
- Incremental Blight (front:n1 residual wired)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler, rewrite_residual_nodes

CREAM_OF_THE_CROP_CAPABILITY = (
    "trigger.creature_enter.look_top_power_one_top_rest_bottom"
)
EVENTIDES_SHADOW_CAPABILITY = (
    "spell.remove_any_counters_battlefield_draw_lose_life"
)
FERRAFOR_ETB_CAPABILITY = (
    "trigger.etb_self.create_saprolings_target_player_creature_counters"
)
HAUNTING_VOYAGE_CAPABILITY = (
    "spell.choose_creature_type_return_two_or_all_if_foretold"
)
HOARDERS_GREED_CAPABILITY = (
    "spell.lose_life_draw_clash_repeat_on_win"
)
INCREMENTAL_BLIGHT_CAPABILITY = (
    "spell.three_distinct_creatures_one_two_three_minus_counters"
)

CREAM_OF_THE_CROP_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            CREAM_OF_THE_CROP_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
EVENTIDES_SHADOW_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            EVENTIDES_SHADOW_CAPABILITY,
            "counter.producer.all_kind_doubling",
            "life.change.effect",
        }
    )
)
FERRAFOR_ETB_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            FERRAFOR_ETB_CAPABILITY,
            "counter.producer.all_kind_doubling",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
HAUNTING_VOYAGE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            HAUNTING_VOYAGE_CAPABILITY,
            "choice.creature_type.own_graveyard_creature_return",
        }
    )
)
HOARDERS_GREED_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            HOARDERS_GREED_CAPABILITY,
            "life.change.effect",
            "trigger.attack.marvo_clash_and_win_free_cast",
        }
    )
)
INCREMENTAL_BLIGHT_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            INCREMENTAL_BLIGHT_CAPABILITY,
            "counter.producer.announced_three_target_allocation",
        }
    )
)

_MARKER_FIELD = "p2_sa_41_version"
_PRESERVE_EVENT_COND = frozenset({"event_condition"})

_CREAM_OF_THE_CROP_SPEC = NodeWireSpec(
    node_id="front:n1",
    exact_text=(
        "Whenever a creature you control enters, you may look at the top X cards of your "
        "library, where X is that creature's power. If you do, put one of those cards on "
        "top of your library and the rest on the bottom of your library in any order."
    ),
    kind="triggered_ability",
    active_zone="battlefield",
    event="creature.enter",
    template_id="p2-sa-41-cream-of-the-crop-v1",
    effects=({"op": "p2_sa_41_cream_of_the_crop", _MARKER_FIELD: 1},),
    mechanics=("creature-enter-trigger", "look-top-power-lki", "top-one-rest-bottom"),
    capability_deps=CREAM_OF_THE_CROP_CAPS,
    reason=(
        "Cream of the Crop requires a creature-enter trigger that looks at the top X cards "
        "using resolution/LKI power and puts one on top and the rest on the bottom."
    ),
    preserve_fields=_PRESERVE_EVENT_COND,
)

_EVENTIDES_SHADOW_SPEC = NodeWireSpec(
    node_id="front:n1",
    exact_text=(
        "Remove any number of counters from among permanents on the battlefield. "
        "You draw cards and lose life equal to the number of counters removed this way."
    ),
    kind="spell_ability",
    active_zone="stack",
    event="resolve",
    template_id="p2-sa-41-eventides-shadow-v1",
    effects=({"op": "p2_sa_41_eventides_shadow", _MARKER_FIELD: 1},),
    mechanics=("remove-any-counters-battlefield", "draw-cards", "lose-life"),
    capability_deps=EVENTIDES_SHADOW_CAPS,
    reason=(
        "Eventide's Shadow requires removing any number of counters from permanents "
        "controlled by any player and drawing cards / losing life equal to the count removed."
    ),
    preserve_fields=_PRESERVE_EVENT_COND,
)

_FERRAFOR_SPEC = NodeWireSpec(
    node_id="front:n1",
    exact_text=(
        "When Ferrafor enters, create a number of 1/1 green Saproling creature tokens "
        "equal to the number of counters among creatures target player controls."
    ),
    kind="triggered_ability",
    active_zone="battlefield",
    event="permanent.enter.self",
    template_id="p2-sa-41-ferrafor-etb-saprolings-v1",
    effects=({"op": "p2_sa_41_ferrafor_etb_saprolings", _MARKER_FIELD: 1},),
    mechanics=("etb-self-trigger", "count-counters-on-resolution", "saproling-tokens"),
    capability_deps=FERRAFOR_ETB_CAPS,
    reason=(
        "Ferrafor, Young Yew requires an ETB trigger creating 1/1 green Saproling tokens "
        "equal to the counters among creatures target player controls on resolution."
    ),
    preserve_fields=_PRESERVE_EVENT_COND,
)

_HAUNTING_VOYAGE_SPEC = NodeWireSpec(
    node_id="front:n1",
    exact_text=(
        "Choose a creature type. Return up to two creature cards of that type from your "
        "graveyard to the battlefield. If this spell was foretold, return all creature "
        "cards of that type from your graveyard to the battlefield instead."
    ),
    kind="spell_ability",
    active_zone="stack",
    event="resolve",
    template_id="p2-sa-41-haunting-voyage-v1",
    effects=({"op": "p2_sa_41_haunting_voyage", _MARKER_FIELD: 1},),
    mechanics=("choose-creature-type", "graveyard-reanimate-nontargeted", "foretell-upgrade"),
    capability_deps=HAUNTING_VOYAGE_CAPS,
    reason=(
        "Haunting Voyage requires choosing an existing creature type on resolution and "
        "returning up to two matching creature cards, or all of them if foretold."
    ),
    preserve_fields=_PRESERVE_EVENT_COND,
)

_HOARDERS_GREED_SPEC = NodeWireSpec(
    node_id="front:n1",
    exact_text=(
        "You lose 2 life and draw two cards, then clash with an opponent. If you win, "
        "repeat this process. (Each clashing player reveals the top card of their library, "
        "then puts that card on their choice of the top or bottom. A player wins if their "
        "card had a greater mana value.)"
    ),
    kind="spell_ability",
    active_zone="stack",
    event="resolve",
    template_id="p2-sa-41-hoarders-greed-v1",
    effects=({"op": "p2_sa_41_hoarders_greed", _MARKER_FIELD: 1},),
    mechanics=("lose-life", "draw-cards", "clash", "mandatory-repeat-on-win"),
    capability_deps=HOARDERS_GREED_CAPS,
    reason=(
        "Hoarder's Greed requires losing 2 life, drawing 2 cards, clashing with an opponent, "
        "and automatically repeating until the controller does not win the clash."
    ),
    preserve_fields=_PRESERVE_EVENT_COND,
)

_INCREMENTAL_BLIGHT_SPEC = NodeWireSpec(
    node_id="front:n1",
    exact_text=(
        "Put a -1/-1 counter on target creature, two -1/-1 counters on another target "
        "creature, and three -1/-1 counters on a third target creature."
    ),
    kind="spell_ability",
    active_zone="stack",
    event="resolve",
    template_id="p2-sa-41-incremental-blight-v1",
    effects=({"op": "p2_sa_41_incremental_blight", _MARKER_FIELD: 1},),
    mechanics=("three-distinct-targets", "minus-one-minus-one-counters"),
    capability_deps=INCREMENTAL_BLIGHT_CAPS,
    reason=(
        "Incremental Blight requires three distinct target creatures receiving 1, 2, and 3 "
        "-1/-1 counters respectively."
    ),
    preserve_fields=_PRESERVE_EVENT_COND,
)


def _make_compiler(face_name: str, spec: NodeWireSpec):
    def _compile(
        faces: Sequence[OracleFaceIR],
        *,
        material_line_for: Any,
        capability_registry: Any,
        capability_profile: str,
    ) -> tuple[OracleFaceIR, ...]:
        return rewrite_residual_nodes(
            faces,
            face_name=face_name,
            node_specs=(spec,),
            material_line_for=material_line_for,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )

    return _compile


compile_cream_of_the_crop_faces = _make_compiler("Cream of the Crop", _CREAM_OF_THE_CROP_SPEC)
compile_eventides_shadow_faces = _make_compiler("Eventide's Shadow", _EVENTIDES_SHADOW_SPEC)
compile_ferrafor_faces = _make_compiler("Ferrafor, Young Yew", _FERRAFOR_SPEC)
compile_haunting_voyage_faces = _make_compiler("Haunting Voyage", _HAUNTING_VOYAGE_SPEC)
compile_hoarders_greed_faces = _make_compiler("Hoarder's Greed", _HOARDERS_GREED_SPEC)
compile_incremental_blight_faces = _make_compiler("Incremental Blight", _INCREMENTAL_BLIGHT_SPEC)

P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    build_face_handler("Cream of the Crop", (_CREAM_OF_THE_CROP_SPEC,), source="p2_wire_sa_41"),
    build_face_handler("Eventide's Shadow", (_EVENTIDES_SHADOW_SPEC,), source="p2_wire_sa_41"),
    build_face_handler("Ferrafor, Young Yew", (_FERRAFOR_SPEC,), source="p2_wire_sa_41"),
    build_face_handler("Haunting Voyage", (_HAUNTING_VOYAGE_SPEC,), source="p2_wire_sa_41"),
    build_face_handler("Hoarder's Greed", (_HOARDERS_GREED_SPEC,), source="p2_wire_sa_41"),
    build_face_handler("Incremental Blight", (_INCREMENTAL_BLIGHT_SPEC,), source="p2_wire_sa_41"),
)
