"""P2 face-handler wiring for Stage A ``sa-21`` (6 newest Commander precon cards).

Covers the 5 residual cards in ``quorune/rules/p2_sa_21.py``:
- Fight for the Throne (front:n1)
- First Family (front:n1)
- Flame On! (front:n1; front:n2 Rebound already exact and preserved)
- Galactus, Devourer of Worlds (front:n3; front:n1 keywords and front:n2 ETB exile already exact and preserved)
- Genesis Ultimatum (front:n1)

``Falcon and Redwing`` is already ``exact`` in the baseline compiler and is NOT registered
here so it remains completely untouched.
"""

from __future__ import annotations

from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler

FIGHT_FOR_THE_THRONE_CAPABILITY = "spell.fight.counter_target_delayed_dies_monarch"
FIRST_FAMILY_CAPABILITY = "spell.draw_gain_life.colors_among_permanents_and_cast_spells"
FLAME_ON_CAPABILITY = "spell.counters_and_flying.noncreature_nonland_graveyard_count"
GALACTUS_CAPABILITY = "static.combat.attack_most_life_opponent_unless_named_creature"
GENESIS_ULTIMATUM_CAPABILITY = (
    "spell.library_top_five.permanent_cards_battlefield_rest_hand_exile_self"
)

FIGHT_FOR_THE_THRONE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            FIGHT_FOR_THE_THRONE_CAPABILITY,
            "counter.producer.fixed_effect",
            "monarch.become_controller",
            "trigger.placement.apnap",
        }
    )
)

FIRST_FAMILY_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            FIRST_FAMILY_CAPABILITY,
            "life.gain.fixed_public_scope",
            "zone.draw.library_to_hand",
        }
    )
)

FLAME_ON_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            FLAME_ON_CAPABILITY,
            "counter.producer.fixed_effect",
        }
    )
)

GALACTUS_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            GALACTUS_CAPABILITY,
            "combat.attack.defender",
        }
    )
)

GENESIS_ULTIMATUM_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            GENESIS_ULTIMATUM_CAPABILITY,
            "attachment.aura.simple_object",
            "trigger.placement.apnap",
            "zone.move.fixed_private_hand_choice",
        }
    )
)

_MARKER_FIELD = "p2_sa_21_version"
_PRESERVE = frozenset({"cost", "event_condition", "target_schema"})

_FIGHT_FOR_THE_THRONE_HANDLER = build_face_handler(
    "Fight for the Throne",
    (
        NodeWireSpec(
            kind="spell_ability",
            active_zone="stack",
            event="resolve",
            template_id="p2-sa-21-fight-for-the-throne-v1",
            effects=({"op": "p2_sa_21_fight_for_the_throne_resolve", _MARKER_FIELD: 1},),
            capability_deps=FIGHT_FOR_THE_THRONE_CAPS,
            mechanics=(
                "p2-sa-21-fight-delayed-monarch",
                "cr-603-4-intervening-if",
                "cr-701-12-fight",
                "cr-724-the-monarch",
            ),
            reason=(
                "Fight for the Throne requires putting a +1/+1 counter on target creature you "
                "control, having it fight target creature an opponent controls, and creating a "
                "delayed dies-this-turn trigger with an intervening-if commander check to become "
                "the monarch."
            ),
            exact_text=(
                "Put a +1/+1 counter on target creature you control. Then it fights target creature an "
                "opponent controls. When the creature an opponent controls dies this turn, if you control "
                "your commander, you become the monarch."
            ),
            node_index=0,
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_21",
    expected_node_count=1,
    require_siblings_exact=True,
    required_capabilities=FIGHT_FOR_THE_THRONE_CAPS,
)

_FIRST_FAMILY_HANDLER = build_face_handler(
    "First Family",
    (
        NodeWireSpec(
            kind="spell_ability",
            active_zone="stack",
            event="resolve",
            template_id="p2-sa-21-first-family-v1",
            effects=({"op": "p2_sa_21_first_family_resolve", _MARKER_FIELD: 1},),
            capability_deps=FIRST_FAMILY_CAPS,
            mechanics=(
                "p2-sa-21-first-family-color-count",
                "cr-105-colors",
                "cr-119-life",
                "cr-121-drawing-a-card",
            ),
            reason=(
                "First Family requires counting the distinct colors among permanents you control "
                "and spells you've cast this turn, then drawing X cards and gaining X life."
            ),
            exact_text=(
                "You draw X cards and gain X life, where X is the number of colors among permanents you "
                "control and spells you've cast this turn."
            ),
            node_index=0,
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_21",
    expected_node_count=1,
    require_siblings_exact=True,
    required_capabilities=FIRST_FAMILY_CAPS,
)

_FLAME_ON_HANDLER = build_face_handler(
    "Flame On!",
    (
        NodeWireSpec(
            kind="spell_ability",
            active_zone="stack",
            event="resolve",
            template_id="p2-sa-21-flame-on-v1",
            effects=({"op": "p2_sa_21_flame_on_resolve", _MARKER_FIELD: 1},),
            capability_deps=FLAME_ON_CAPS,
            mechanics=(
                "p2-sa-21-flame-on-counters-flying",
                "cr-122-1a-plus-counters",
                "cr-611-2b-until-end-of-turn",
                "cr-702-9a-flying",
            ),
            reason=(
                "Flame On! requires counting noncreature, nonland cards in your graveyard, "
                "putting X +1/+1 counters on target creature, and granting it flying until end "
                "of turn."
            ),
            exact_text=(
                "Put X +1/+1 counters on target creature, where X is the number of noncreature, nonland "
                "cards in your graveyard. It gains flying until end of turn."
            ),
            node_index=0,
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_21",
    expected_node_count=2,
    require_siblings_exact=True,
    required_capabilities=FLAME_ON_CAPS,
)

_GALACTUS_HANDLER = build_face_handler(
    "Galactus, Devourer of Worlds",
    (
        NodeWireSpec(
            kind="static_ability",
            active_zone="battlefield",
            event="continuous",
            template_id="p2-sa-21-galactus-insatiable-hunger-v1",
            effects=({"op": "p2_sa_21_galactus_insatiable_hunger_static", _MARKER_FIELD: 1},),
            capability_deps=GALACTUS_CAPS,
            mechanics=(
                "p2-sa-21-galactus-attack-most-life",
                "cr-508-1d-attack-requirements",
                "cr-508-1e-max-requirements",
            ),
            reason=(
                "Galactus, Devourer of Worlds requires attacking an opponent with the most life "
                "among your opponents each combat if able unless you control a creature named "
                "Silver Surfer, Galactus's Herald."
            ),
            exact_text=(
                "Insatiable Hunger — Galactus attacks an opponent with the most life among your opponents "
                "each combat if able unless you control a creature named Silver Surfer, Galactus's Herald."
            ),
            node_index=2,
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_21",
    expected_node_count=3,
    require_siblings_exact=True,
    required_capabilities=GALACTUS_CAPS,
)

_GENESIS_ULTIMATUM_HANDLER = build_face_handler(
    "Genesis Ultimatum",
    (
        NodeWireSpec(
            kind="spell_ability",
            active_zone="stack",
            event="resolve",
            template_id="p2-sa-21-genesis-ultimatum-v1",
            effects=({"op": "p2_sa_21_genesis_ultimatum_resolve", _MARKER_FIELD: 1},),
            capability_deps=GENESIS_ULTIMATUM_CAPS,
            mechanics=(
                "p2-sa-21-genesis-ultimatum-top-five",
                "cr-303-4f-aura-noncast-entry",
                "cr-406-2-exile",
                "cr-603-6a-deferred-etb-triggers",
            ),
            reason=(
                "Genesis Ultimatum requires looking at the top five cards of your library, "
                "putting any number of permanent cards onto the battlefield (honoring CR 303.4f "
                "for Auras), putting the rest into your hand privately, and exiling itself "
                "before any ETB triggers are placed on the stack."
            ),
            exact_text=(
                "Look at the top five cards of your library. Put any number of permanent cards from among "
                "them onto the battlefield and the rest into your hand. Exile Genesis Ultimatum."
            ),
            node_index=0,
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_21",
    expected_node_count=1,
    require_siblings_exact=True,
    required_capabilities=GENESIS_ULTIMATUM_CAPS,
)

compile_fight_for_the_throne_faces = _FIGHT_FOR_THE_THRONE_HANDLER.compile_fn
compile_first_family_faces = _FIRST_FAMILY_HANDLER.compile_fn
compile_flame_on_faces = _FLAME_ON_HANDLER.compile_fn
compile_galactus_faces = _GALACTUS_HANDLER.compile_fn
compile_genesis_ultimatum_faces = _GENESIS_ULTIMATUM_HANDLER.compile_fn

P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    _FIGHT_FOR_THE_THRONE_HANDLER,
    _FIRST_FAMILY_HANDLER,
    _FLAME_ON_HANDLER,
    _GALACTUS_HANDLER,
    _GENESIS_ULTIMATUM_HANDLER,
)

__all__ = [
    "FIGHT_FOR_THE_THRONE_CAPABILITY",
    "FIGHT_FOR_THE_THRONE_CAPS",
    "FIRST_FAMILY_CAPABILITY",
    "FIRST_FAMILY_CAPS",
    "FLAME_ON_CAPABILITY",
    "FLAME_ON_CAPS",
    "GALACTUS_CAPABILITY",
    "GALACTUS_CAPS",
    "GENESIS_ULTIMATUM_CAPABILITY",
    "GENESIS_ULTIMATUM_CAPS",
    "P2_FACE_HANDLERS",
    "compile_fight_for_the_throne_faces",
    "compile_first_family_faces",
    "compile_flame_on_faces",
    "compile_galactus_faces",
    "compile_genesis_ultimatum_faces",
]
