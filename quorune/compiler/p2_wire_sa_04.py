"""P2 face-handler wiring for Stage A ``sa-04`` (2026-11-13 TRC Commander precon cards).

Covers the 5 cards with baseline compiler residuals:
- Extraction Integrant (front:n1)
- Ezri Dax, Newly Joined (front:n2; front:n1:flash already exact and preserved)
- Gift of Perfection (front:n1)
- Grilka, Widowed Warrior (front:n1)
- Guinan, Ancient Advisor (front:n1)

``Geordi La Forge, Innovator`` is already ``exact`` in baseline compilation and is NOT registered.
"""

from __future__ import annotations

from ..rules.p2_sa_04 import (
    EXTRACTION_INTEGRANT_CAPABILITY,
    EXTRACTION_INTEGRANT_NAME,
    EZRI_DAX_CAPABILITY,
    EZRI_DAX_NAME,
    GIFT_OF_PERFECTION_CAPABILITY,
    GIFT_OF_PERFECTION_NAME,
    GRILKA_CAPABILITY,
    GRILKA_NAME,
    GUINAN_CAPABILITY,
    GUINAN_NAME,
)
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler

EXTRACTION_INTEGRANT_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            EXTRACTION_INTEGRANT_CAPABILITY,
            "combat.block.menace",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
EZRI_DAX_CAPS: tuple[str, ...] = tuple(
    sorted({EZRI_DAX_CAPABILITY, "timing.cast.printed_flash", "zone.change.destination_replacement"})
)
GIFT_OF_PERFECTION_CAPS: tuple[str, ...] = tuple(
    sorted({GIFT_OF_PERFECTION_CAPABILITY, "zone.change.destination_replacement"})
)
GRILKA_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            GRILKA_CAPABILITY,
            "combat.attack.haste",
            "combat.damage.assignment.trample",
            "token.creation.fixed_definition",
            "trigger.effect.fixed_event",
            "trigger.event.normalized_damage",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        }
    )
)
GUINAN_CAPS: tuple[str, ...] = tuple(
    sorted({GUINAN_CAPABILITY, "counter.placement.mixed_controlled_recipients_plus_one", "zone.draw.library_to_hand"})
)

_EXTRACTION_INTEGRANT_SPEC = NodeWireSpec(
    kind="static_ability",
    active_zone="battlefield",
    event=None,
    template_id="p2-sa-04-extraction-integrant-v1",
    effects=({"op": "extraction_integrant_grant", "p2_sa_04_version": 1},),
    capability_deps=EXTRACTION_INTEGRANT_CAPS,
    mechanics=("extraction-integrant", "menace", "cr-613-layers", "cr-603-triggers"),
    reason="Extraction Integrant requires artifact creature menace and per-blocker shrink trigger grant.",
    node_index=0,
    exact_material=(
        'Artifact creatures you control have menace and '
        '"Whenever a creature blocks this creature, that creature gets -1/-1 until end of turn."'
    ),
)

_EZRI_DAX_SPEC = NodeWireSpec(
    kind="static_ability",
    active_zone="battlefield",
    event=None,
    template_id="p2-sa-04-ezri-dax-newly-joined-v1",
    effects=({"op": "ezri_dax_graveyard_copy_entry", "p2_sa_04_version": 1},),
    capability_deps=EZRI_DAX_CAPS,
    mechanics=("ezri-dax-newly-joined", "cr-707-copying-objects", "cr-614-replacement-effects"),
    reason="Ezri Dax, Newly Joined requires graveyard-from-battlefield-this-turn copy entry replacement.",
    node_index=1,
    exact_material=(
        "You may have Ezri Dax enter as a copy of any creature card in your graveyard that was put "
        "there from the battlefield this turn, except her name is Ezri Dax, Newly Joined and she's "
        "a legendary Trill in addition to her other types."
    ),
)

_GIFT_OF_PERFECTION_SPEC = NodeWireSpec(
    kind="spell_ability",
    active_zone="stack",
    event=None,
    template_id="p2-sa-04-gift-of-perfection-v1",
    effects=({"op": "gift_of_perfection_assimilate", "p2_sa_04_version": 1},),
    capability_deps=GIFT_OF_PERFECTION_CAPS,
    mechanics=("gift-of-perfection", "assimilate", "cr-613-layers", "cr-701-shuffle"),
    reason="Gift of Perfection requires opponent reveal-until-creature, assimilate, and random bottom ordering.",
    node_index=0,
    exact_material=(
        "Each opponent reveals cards from the top of their library until they reveal a creature card. "
        "Assimilate one of the creature cards revealed this way. Then each opponent puts the other "
        "cards they revealed this way on the bottom of their library in a random order."
    ),
)

_GRILKA_SPEC = NodeWireSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="permanent.enters_battlefield",
    template_id="p2-sa-04-grilka-widowed-warrior-v1",
    effects=({"op": "grilka_etb_steal_treasure_saboteur", "p2_sa_04_version": 1},),
    capability_deps=GRILKA_CAPS,
    mechanics=("grilka-widowed-warrior", "haste", "trample", "treasure", "cr-603-triggers"),
    reason="Grilka, Widowed Warrior requires temporary control steal, keyword grants, and tapped Treasure saboteur trigger.",
    node_index=0,
    exact_material=(
        "When Grilka enters, gain control of target creature an opponent controls until end of turn. "
        "Untap it. Until end of turn, it gains trample, haste, and "
        '"Whenever this creature deals combat damage to a player, create that many tapped Treasure tokens."'
    ),
)

_GUINAN_SPEC = NodeWireSpec(
    kind="activated_ability",
    active_zone="battlefield",
    event=None,
    template_id="p2-sa-04-guinan-ancient-advisor-v1",
    effects=({"op": "guinan_entered_this_turn_counters_draw", "p2_sa_04_version": 1},),
    capability_deps=GUINAN_CAPS,
    mechanics=("guinan-ancient-advisor", "cr-602-activated-abilities", "cr-122-counters"),
    reason="Guinan, Ancient Advisor requires entered-this-turn +1/+1 counter placement and >=2 threshold draw.",
    node_index=0,
    exact_material=(
        "{1}, {T}: Put a +1/+1 counter on each creature you control that entered this turn. "
        "If you put two or more +1/+1 counters on creatures this way, draw a card."
    ),
)

P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    build_face_handler(EXTRACTION_INTEGRANT_NAME, (_EXTRACTION_INTEGRANT_SPEC,), source="p2_wire_sa_04", expected_node_count=1),
    build_face_handler(EZRI_DAX_NAME, (_EZRI_DAX_SPEC,), source="p2_wire_sa_04", expected_node_count=2),
    build_face_handler(GIFT_OF_PERFECTION_NAME, (_GIFT_OF_PERFECTION_SPEC,), source="p2_wire_sa_04", expected_node_count=1),
    build_face_handler(GRILKA_NAME, (_GRILKA_SPEC,), source="p2_wire_sa_04", expected_node_count=1),
    build_face_handler(GUINAN_NAME, (_GUINAN_SPEC,), source="p2_wire_sa_04", expected_node_count=1),
)

__all__ = [
    "EXTRACTION_INTEGRANT_CAPS",
    "EZRI_DAX_CAPS",
    "GIFT_OF_PERFECTION_CAPS",
    "GRILKA_CAPS",
    "GUINAN_CAPS",
    "P2_FACE_HANDLERS",
]
