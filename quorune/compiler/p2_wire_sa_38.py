"""P2 face-handler wiring for the ``sa-38`` Commander precon batch.

Covers all 6 cards in ``quorune/rules/p2_sa_38.py``:
- Coin of Mastery (preserves ``front:n2`` exact; wires ``front:n1``)
- Dimension X Pizzasaur (preserves ``front:n2`` exact; wires ``front:n1``)
- Electric Seaweed (preserves ``front:n1`` and ``front:n3`` exact; wires ``front:n2``)
- Fast Forward (preserves ``front:n2`` exact; wires ``front:n1``)
- Foot Chopper (preserves ``front:n1``, ``front:n2``, ``front:n4`` exact; wires ``front:n3``)
- Here Comes a New Hero! (wires ``front:n1``)

Each handler replaces only the card's residual node(s) with typed,
capability-gated ``OracleNode`` entries (``lowerable=False`` because the
dedicated ``p2_sa_38`` helpers execute outside generic ``SemanticProgram`` ops).
"""

from __future__ import annotations

from ..rules.p2_sa_38 import (
    CAPABILITY_COIN_OF_MASTERY_ARTIFACT_MANA_COUNTERS,
    CAPABILITY_ELECTRIC_SEAWEED_DELAYED_DIES_DAMAGE,
    CAPABILITY_FAST_FORWARD_OPPONENTS_ATTACKED_REDUCTION,
    CAPABILITY_FOOT_CHOPPER_SABOTEUR_SAC_DRAW,
    CAPABILITY_HERO_DRAW_X_AND_COPY_TOKEN,
    CAPABILITY_PIZZASAUR_REFLEXIVE_DESTROY,
)
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler

_MARKER_FIELD = "p2_sa_38_version"
_PRESERVE = frozenset({"cost", "event_condition", "target_schema"})

COIN_OF_MASTERY_DEPS: tuple[str, ...] = (
    "counter.placement.quantity_replacement",
    "trigger.event.normalized_public_action",
    "zone.change.destination_replacement",
)
PIZZASAUR_DEPS: tuple[str, ...] = (
    "counter.placement.quantity_replacement",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
ELECTRIC_SEAWEED_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
)
FAST_FORWARD_DEPS: tuple[str, ...] = (
    "casting.cost.modifier.fixed_query",
    "trigger.event.normalized_public_action",
)
FOOT_CHOPPER_DEPS: tuple[str, ...] = (
    "attachment.equip.fixed_mana",
    "permanent.sacrifice.fixed_source",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
HERO_DEPS: tuple[str, ...] = (
    "token.creation.fixed_copy",
    "zone.change.destination_replacement",
)

COIN_OF_MASTERY_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_COIN_OF_MASTERY_ARTIFACT_MANA_COUNTERS, *COIN_OF_MASTERY_DEPS})
)
PIZZASAUR_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_PIZZASAUR_REFLEXIVE_DESTROY, *PIZZASAUR_DEPS})
)
ELECTRIC_SEAWEED_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_ELECTRIC_SEAWEED_DELAYED_DIES_DAMAGE, *ELECTRIC_SEAWEED_DEPS})
)
FAST_FORWARD_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_FAST_FORWARD_OPPONENTS_ATTACKED_REDUCTION, *FAST_FORWARD_DEPS})
)
FOOT_CHOPPER_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_FOOT_CHOPPER_SABOTEUR_SAC_DRAW, *FOOT_CHOPPER_DEPS})
)
HERO_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_HERO_DRAW_X_AND_COPY_TOKEN, *HERO_DEPS})
)

_COIN_OF_MASTERY_HANDLER = build_face_handler(
    "Coin of Mastery",
    (
        NodeWireSpec(
            kind="static_ability",
            active_zone="battlefield",
            event="zone.enter.battlefield",
            template_id="sa-38-coin-of-mastery-entry-counters-v1",
            effects=({"op": "sa_38_coin_of_mastery_entry_counters", _MARKER_FIELD: 1},),
            capability_deps=COIN_OF_MASTERY_CAPS,
            mechanics=(
                "sa-38-coin-of-mastery",
                "cr-122-counters",
                "cr-614-replacement-effects",
            ),
            reason=(
                "Coin of Mastery requires entry replacement counters scaling with "
                "mana from artifact sources spent to cast each creature."
            ),
            exact_text=(
                "Each creature you control enters with an additional +1/+1 counter on it for each "
                "mana from an artifact source spent to cast it."
            ),
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_38",
    required_capabilities=COIN_OF_MASTERY_CAPS,
)

_PIZZASAUR_HANDLER = build_face_handler(
    "Dimension X Pizzasaur",
    (
        NodeWireSpec(
            kind="triggered_ability",
            active_zone="battlefield",
            event="permanent.enters_battlefield",
            template_id="sa-38-pizzasaur-reflexive-destroy-v1",
            effects=({"op": "sa_38_pizzasaur_reflexive_destroy", _MARKER_FIELD: 1},),
            capability_deps=PIZZASAUR_CAPS,
            mechanics=(
                "sa-38-dimension-x-pizzasaur",
                "cr-603-12-reflexive-triggers",
                "cr-122-counters",
                "cr-701-7-destroy",
            ),
            reason=(
                "Dimension X Pizzasaur requires ETB +1/+1 counter placement followed by "
                "a CR 603.12 reflexive destroy trigger capped at total counters controlled."
            ),
            exact_text=(
                "When this creature enters, put two +1/+1 counters on target creature. When you do, "
                "destroy up to one target creature with mana value less than or equal to the number "
                "of counters among permanents you control."
            ),
            event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_38",
    required_capabilities=PIZZASAUR_CAPS,
)

_ELECTRIC_SEAWEED_HANDLER = build_face_handler(
    "Electric Seaweed",
    (
        NodeWireSpec(
            kind="triggered_ability",
            active_zone="battlefield",
            event="permanent.enters_battlefield",
            template_id="sa-38-electric-seaweed-delayed-dies-damage-v1",
            effects=({"op": "sa_38_electric_seaweed_delayed_dies_damage", _MARKER_FIELD: 1},),
            capability_deps=ELECTRIC_SEAWEED_CAPS,
            mechanics=(
                "sa-38-electric-seaweed",
                "cr-603-7-delayed-triggered-abilities",
                "cr-700-4-dies",
            ),
            reason=(
                "Electric Seaweed requires an until-end-of-turn delayed dies trigger "
                "that deals 1 damage to each non-Wall creature."
            ),
            exact_text=(
                "When this creature enters, until end of turn, whenever another creature dies, "
                "this creature deals 1 damage to each non-Wall creature."
            ),
            event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_38",
    required_capabilities=ELECTRIC_SEAWEED_CAPS,
)

_FAST_FORWARD_HANDLER = build_face_handler(
    "Fast Forward",
    (
        NodeWireSpec(
            kind="static_ability",
            active_zone="stack",
            event=None,
            template_id="sa-38-fast-forward-cost-reduction-v1",
            effects=({"op": "sa_38_fast_forward_cost_reduction", _MARKER_FIELD: 1},),
            capability_deps=FAST_FORWARD_CAPS,
            mechanics=(
                "sa-38-fast-forward",
                "cr-601-2f-total-cost",
                "cr-701-38-goad",
            ),
            reason=(
                "Fast Forward requires a cross-profile self cost reduction for each "
                "opponent attacked this turn while keeping mana value unchanged at 5."
            ),
            exact_text=(
                "This spell costs {1} less to cast for each opponent you attacked this turn."
            ),
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_38",
    required_capabilities=FAST_FORWARD_CAPS,
)

_FOOT_CHOPPER_HANDLER = build_face_handler(
    "Foot Chopper",
    (
        NodeWireSpec(
            kind="triggered_ability",
            active_zone="battlefield",
            event="combat_damage.dealt_to_player",
            template_id="sa-38-foot-chopper-saboteur-sac-draw-v1",
            effects=({"op": "sa_38_foot_chopper_saboteur_sac_draw", _MARKER_FIELD: 1},),
            capability_deps=FOOT_CHOPPER_CAPS,
            mechanics=(
                "sa-38-foot-chopper",
                "cr-510-2-combat-damage",
                "cr-608-2h-last-known-information",
                "cr-701-17a-sacrifice",
            ),
            reason=(
                "Foot Chopper requires an equipped-creature combat-damage trigger "
                "with optional sacrifice and card draw equal to last-known power."
            ),
            exact_text=(
                "Whenever equipped creature deals combat damage to a player, you may sacrifice it. "
                "If you do, draw cards equal to its power."
            ),
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_38",
    required_capabilities=FOOT_CHOPPER_CAPS,
)

_HERO_HANDLER = build_face_handler(
    "Here Comes a New Hero!",
    (
        NodeWireSpec(
            kind="spell_ability",
            active_zone="stack",
            event="spell.resolve",
            template_id="sa-38-hero-draw-x-copy-token-v1",
            effects=({"op": "sa_38_hero_draw_x_copy_token", _MARKER_FIELD: 1},),
            capability_deps=HERO_CAPS,
            mechanics=(
                "sa-38-here-comes-a-new-hero",
                "cr-107-3-x-spells",
                "cr-202-3e-mana-value-x",
                "cr-707-2-copy-tokens",
            ),
            reason=(
                "Here Comes a New Hero! requires drawing X cards and creating a copy "
                "token of up to one target creature with mana value X or less."
            ),
            exact_text=(
                "Target player draws X cards. Create a token that's a copy of up to one target "
                "creature with mana value X or less."
            ),
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_38",
    required_capabilities=HERO_CAPS,
)

compile_coin_of_mastery_faces = _COIN_OF_MASTERY_HANDLER.compile_fn
compile_dimension_x_pizzasaur_faces = _PIZZASAUR_HANDLER.compile_fn
compile_electric_seaweed_faces = _ELECTRIC_SEAWEED_HANDLER.compile_fn
compile_fast_forward_faces = _FAST_FORWARD_HANDLER.compile_fn
compile_foot_chopper_faces = _FOOT_CHOPPER_HANDLER.compile_fn
compile_here_comes_a_new_hero_faces = _HERO_HANDLER.compile_fn

P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    _COIN_OF_MASTERY_HANDLER,
    _PIZZASAUR_HANDLER,
    _ELECTRIC_SEAWEED_HANDLER,
    _FAST_FORWARD_HANDLER,
    _FOOT_CHOPPER_HANDLER,
    _HERO_HANDLER,
)

__all__ = [
    "COIN_OF_MASTERY_CAPS",
    "COIN_OF_MASTERY_DEPS",
    "ELECTRIC_SEAWEED_CAPS",
    "ELECTRIC_SEAWEED_DEPS",
    "FAST_FORWARD_CAPS",
    "FAST_FORWARD_DEPS",
    "FOOT_CHOPPER_CAPS",
    "FOOT_CHOPPER_DEPS",
    "HERO_CAPS",
    "HERO_DEPS",
    "P2_FACE_HANDLERS",
    "PIZZASAUR_CAPS",
    "PIZZASAUR_DEPS",
    "compile_coin_of_mastery_faces",
    "compile_dimension_x_pizzasaur_faces",
    "compile_electric_seaweed_faces",
    "compile_fast_forward_faces",
    "compile_foot_chopper_faces",
    "compile_here_comes_a_new_hero_faces",
]
