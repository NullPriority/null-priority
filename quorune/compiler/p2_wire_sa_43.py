"""P2 face-handler wiring for the ``sa-43`` Commander precon card family.

Covers the 6 cards with baseline compiler residuals in ``quorune/rules/p2_sa_43.py``:
- Vraska, Betrayal's Sting (wires front:n1, front:n3, front:n4; preserves exact front:n2)
- Depthshaker Titan (wires front:n1, front:n2)
- Eumidian Hatchery (wires front:n1, front:n2)
- Eumidian Wastewaker (wires front:n1; preserves exact front:n2 Encore)
- Evendo Brushrazer (wires front:n1, front:n2; preserves exact front:n3 mana ability)
- Exploration Broodship (wires front:n4; preserves exact front:n1, front:n2,
  front:station-symbol-scope, front:n3)
"""

from __future__ import annotations

from ..rules.p2_sa_43 import (
    DEPTHSHAKER_CAPABILITY,
    EUMIDIAN_HATCHERY_CAPABILITY,
    EUMIDIAN_WASTEWAKER_CAPABILITY,
    EVENDO_BRUSHRAZER_CAPABILITY,
    EXPLORATION_BROODSHIP_CAPABILITY,
    VRASKA_CAPABILITY,
)
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler

VRASKA_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            VRASKA_CAPABILITY,
            "activation.loyalty.committed_usage",
            "counter.producer.proliferate",
            "library.draw.current_turn_settlement",
            "life.change.effect",
            "mana.activated.color_set",
            "mana.payment.black_to_phyrexian_life",
        }
    )
)
DEPTHSHAKER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            DEPTHSHAKER_CAPABILITY,
            "combat.attack.haste",
            "combat.damage.assignment.trample",
            "combat.trigger.melee",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
EUMIDIAN_HATCHERY_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            EUMIDIAN_HATCHERY_CAPABILITY,
            "mana.activated.fixed_output",
            "token.creation.fixed_definition",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        }
    )
)
EUMIDIAN_WASTEWAKER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            EUMIDIAN_WASTEWAKER_CAPABILITY,
            "library.draw.current_turn_settlement",
            "trigger.event.normalized_self_attack",
            "trigger.placement.apnap",
            "zone.discard.typed_cause",
        }
    )
)
EVENDO_BRUSHRAZER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            EVENDO_BRUSHRAZER_CAPABILITY,
            "mana.activated.fixed_output",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
            "zone.impulse_access.fixed",
        }
    )
)
EXPLORATION_BROODSHIP_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            EXPLORATION_BROODSHIP_CAPABILITY,
            "continuous.characteristics.station_symbols",
            "counter.producer.station",
            "mana.production.current_turn_land_play",
        }
    )
)

_MARKER_FIELD = "p2_sa_43_version"
_PRESERVE_ALL = frozenset(
    {
        "kind",
        "active_zone",
        "event",
        "cost",
        "target_schema",
        "event_condition",
        "trigger_limit",
        "runtime_coverage",
        "mechanics",
        "linked_static_paragraph",
    }
)


def _spec(
    exact_text: str,
    template_id: str,
    op_name: str,
    caps: tuple[str, ...],
    reason: str,
) -> NodeWireSpec:
    return NodeWireSpec(
        exact_text=exact_text,
        kind="residual",
        active_zone="battlefield",
        event=None,
        template_id=template_id,
        effects=({"op": op_name, _MARKER_FIELD: 1},),
        capability_deps=caps,
        reason=reason,
        preserve_fields=_PRESERVE_ALL,
    )


_VRASKA_REASON = "Vraska, Betrayal's Sting requires trusted compleated/treasure/poison capability closure."
_DEPTHSHAKER_REASON = "Depthshaker Titan requires trusted animate/melee/trample/haste capability closure."
_HATCHERY_REASON = "Eumidian Hatchery requires trusted hatchling mana and death-token capability closure."
_WASTEWAKER_REASON = "Eumidian Wastewaker requires trusted discard/sacrifice/land-draw capability closure."
_BRUSHRAZER_REASON = "Evendo Brushrazer requires trusted linked-exile impulse-play capability closure."
_BROODSHIP_REASON = "Exploration Broodship requires trusted graveyard-cast-sac-land capability closure."

P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    build_face_handler(
        "Vraska, Betrayal's Sting",
        (
            _spec(
                "Compleated ({B/P} can be paid with {B} or 2 life. If life was paid, "
                "this planeswalker enters with two fewer loyalty counters.)",
                "vraska-compleated-entry-v1",
                "vraska_compleated_entry",
                VRASKA_CAPS,
                _VRASKA_REASON,
            ),
            _spec(
                '−2: Target creature becomes a Treasure artifact with '
                '"{T}, Sacrifice this artifact: Add one mana of any color" '
                'and loses all other card types and abilities.',
                "vraska-treasure-overwrite-v1",
                "vraska_treasure_overwrite",
                VRASKA_CAPS,
                _VRASKA_REASON,
            ),
            _spec(
                "−9: If target player has fewer than nine poison counters, "
                "they get a number of poison counters equal to the difference.",
                "vraska-poison-difference-v1",
                "vraska_poison_difference",
                VRASKA_CAPS,
                _VRASKA_REASON,
            ),
        ),
        source="p2_wire_sa_43",
        require_all_specs_matched=False,
    ),
    build_face_handler(
        "Depthshaker Titan",
        (
            _spec(
                "When this creature enters, any number of target noncreature artifacts you control "
                "become 3/3 artifact creatures. Sacrifice them at the beginning of the next end step.",
                "depthshaker-etb-animate-v1",
                "depthshaker_etb_animate",
                DEPTHSHAKER_CAPS,
                _DEPTHSHAKER_REASON,
            ),
            _spec(
                "Each artifact creature you control has melee, trample, and haste. "
                "(Whenever a creature with melee attacks, it gets +1/+1 until end of turn "
                "for each opponent you attacked this combat.)",
                "depthshaker-artifact-keywords-v1",
                "depthshaker_artifact_keywords",
                DEPTHSHAKER_CAPS,
                _DEPTHSHAKER_REASON,
            ),
        ),
        source="p2_wire_sa_43",
        require_all_specs_matched=False,
    ),
    build_face_handler(
        "Eumidian Hatchery",
        (
            _spec(
                "{T}, Pay 1 life: Add {B}. Put a hatchling counter on this land.",
                "eumidian-hatchery-mana-v1",
                "eumidian_hatchery_mana",
                EUMIDIAN_HATCHERY_CAPS,
                _HATCHERY_REASON,
            ),
            _spec(
                "When this land is put into a graveyard from the battlefield, for each hatchling "
                "counter on it, create a 1/1 black Insect creature token with flying.",
                "eumidian-hatchery-dies-tokens-v1",
                "eumidian_hatchery_dies_tokens",
                EUMIDIAN_HATCHERY_CAPS,
                _HATCHERY_REASON,
            ),
        ),
        source="p2_wire_sa_43",
        require_all_specs_matched=False,
    ),
    build_face_handler(
        "Eumidian Wastewaker",
        (
            _spec(
                "Whenever this creature attacks, you and defending player each discard a card or "
                "sacrifice a permanent. You draw a card for each land card put into a graveyard this way.",
                "eumidian-wastewaker-attack-v1",
                "eumidian_wastewaker_attack",
                EUMIDIAN_WASTEWAKER_CAPS,
                _WASTEWAKER_REASON,
            ),
        ),
        source="p2_wire_sa_43",
        require_all_specs_matched=False,
    ),
    build_face_handler(
        "Evendo Brushrazer",
        (
            _spec(
                "Whenever you sacrifice a nontoken permanent, exile the top card of your library.",
                "evendo-brushrazer-exile-trigger-v1",
                "evendo_brushrazer_exile_trigger",
                EVENDO_BRUSHRAZER_CAPS,
                _BRUSHRAZER_REASON,
            ),
            _spec(
                "During your turn, as long as you've sacrificed a nontoken permanent this turn, "
                "you may play cards exiled with this creature.",
                "evendo-brushrazer-play-permission-v1",
                "evendo_brushrazer_play_permission",
                EVENDO_BRUSHRAZER_CAPS,
                _BRUSHRAZER_REASON,
            ),
        ),
        source="p2_wire_sa_43",
        require_all_specs_matched=False,
    ),
    build_face_handler(
        "Exploration Broodship",
        (
            _spec(
                "Once during each of your turns, you may cast a permanent spell from your graveyard "
                "by sacrificing a land in addition to paying its other costs.",
                "exploration-broodship-gy-cast-v1",
                "exploration_broodship_gy_cast",
                EXPLORATION_BROODSHIP_CAPS,
                _BROODSHIP_REASON,
            ),
        ),
        source="p2_wire_sa_43",
        require_all_specs_matched=False,
    ),
)

__all__ = [
    "DEPTHSHAKER_CAPABILITY",
    "DEPTHSHAKER_CAPS",
    "EUMIDIAN_HATCHERY_CAPABILITY",
    "EUMIDIAN_HATCHERY_CAPS",
    "EUMIDIAN_WASTEWAKER_CAPABILITY",
    "EUMIDIAN_WASTEWAKER_CAPS",
    "EVENDO_BRUSHRAZER_CAPABILITY",
    "EVENDO_BRUSHRAZER_CAPS",
    "EXPLORATION_BROODSHIP_CAPABILITY",
    "EXPLORATION_BROODSHIP_CAPS",
    "P2_FACE_HANDLERS",
    "VRASKA_CAPABILITY",
    "VRASKA_CAPS",
]
