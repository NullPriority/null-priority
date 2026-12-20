"""P2 face-handler wiring for Stage A ``sa-33`` (6 newest Commander precon cards).

Preserves every already-exact node and card untouched:
- Entrancing Melody (already 100% exact in oracle_ir; NO handler registered)
- Eriette of the Charmed Apple (front:n1 residual wired; front:n2 end-step drain preserved)
- Expansion Algorithm (front:n1 residual wired)
- Fateful Tempest (front:n1 residual wired)
- Forum Filibuster (front:n1 residual wired)
- Furygale Flocking (front:n2 residual wired; front:n1 cost reduction preserved)
"""

from __future__ import annotations

from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler

ERIETTE_CAPABILITY = "static.aura_enchanted_cant_attack_controller_or_planeswalkers"
EXPANSION_ALGORITHM_CAPABILITY = "spell.proliferate_x_times"
FATEFUL_TEMPEST_CAPABILITY = "spell.councils_dilemma_past_mill_burn_present_impulse"
FORUM_FILIBUSTER_CAPABILITY = (
    "trigger.upkeep.create_inkling_reflexive_return_aura_or_equipment"
)
FURYGALE_FLOCKING_CAPABILITY = (
    "spell.per_opponent_create_two_elementals_flying_attack_if_able_haste"
)

ERIETTE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            ERIETTE_CAPABILITY,
            "attachment.aura.public_state_restriction",
            "attachment.aura.simple_object",
            "combat.declaration.bound_static_rules",
        }
    )
)
EXPANSION_ALGORITHM_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            EXPANSION_ALGORITHM_CAPABILITY,
            "counter.producer.proliferate",
            "quantity_expression.declared_effect_amount",
        }
    )
)
FATEFUL_TEMPEST_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            FATEFUL_TEMPEST_CAPABILITY,
            "choice.public.planar_vote",
            "zone.impulse_access.declared_count",
            "zone.impulse_access.next_end_step",
        }
    )
)
FORUM_FILIBUSTER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            FORUM_FILIBUSTER_CAPABILITY,
            "attachment.action.controlled_aura_or_equipment",
            "attachment.action.optional_entry_aura_reattachment",
            "trigger.effect.fixed_event",
            "trigger.placement.apnap",
        }
    )
)
FURYGALE_FLOCKING_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            FURYGALE_FLOCKING_CAPABILITY,
            "combat.block.flying",
            "combat.declaration.opponent_forced_attack_token_end_step",
            "combat.requirement.resolved_attack_this_turn",
        }
    )
)

_MARKER_FIELD = "p2_sa_33_version"

_ERIETTE_HANDLER = build_face_handler(
    "Eriette of the Charmed Apple",
    (
        NodeWireSpec(
            kind="static_ability",
            active_zone="battlefield",
            event=None,
            template_id="p2-sa-33-eriette-aura-attack-restriction-v1",
            effects=({"op": "eriette_aura_attack_restriction", _MARKER_FIELD: 1},),
            capability_deps=ERIETTE_CAPS,
            mechanics=(
                "eriette-aura-attack-restriction",
                "cr-303-4-auras",
                "cr-508-1c-attack-restrictions",
            ),
            reason=(
                "Eriette of the Charmed Apple requires static attack-restriction lowering "
                "for creatures enchanted by Auras you control."
            ),
            exact_material=(
                "Each creature that's enchanted by an Aura you control can't attack you "
                "or planeswalkers you control."
            ),
            node_index=0,
        ),
    ),
    source="p2_wire_sa_33",
    expected_node_count=2,
    require_siblings_exact=True,
    required_capabilities=ERIETTE_CAPS,
)

_EXPANSION_ALGORITHM_HANDLER = build_face_handler(
    "Expansion Algorithm",
    (
        NodeWireSpec(
            kind="spell_ability",
            active_zone="stack",
            event=None,
            template_id="p2-sa-33-expansion-algorithm-proliferate-x-v1",
            effects=({"op": "expansion_algorithm_proliferate_x", _MARKER_FIELD: 1},),
            capability_deps=EXPANSION_ALGORITHM_CAPS,
            mechanics=(
                "expansion-algorithm-proliferate-x",
                "cr-107-3a-x-value",
                "cr-701-34-proliferate",
            ),
            reason="Expansion Algorithm requires repeated X-times proliferate lowering.",
            exact_text=(
                "Proliferate X times. (To proliferate, choose any number of permanents and/or "
                "players, then give each another counter of each kind already there.)"
            ),
            node_index=0,
        ),
    ),
    source="p2_wire_sa_33",
    expected_node_count=1,
    required_capabilities=EXPANSION_ALGORITHM_CAPS,
)

_FATEFUL_TEMPEST_HANDLER = build_face_handler(
    "Fateful Tempest",
    (
        NodeWireSpec(
            kind="spell_ability",
            active_zone="stack",
            event=None,
            template_id="p2-sa-33-fateful-tempest-councils-dilemma-v1",
            effects=({"op": "fateful_tempest_councils_dilemma", _MARKER_FIELD: 1},),
            capability_deps=FATEFUL_TEMPEST_CAPS,
            mechanics=(
                "fateful-tempest-councils-dilemma",
                "cr-701-38-vote",
                "cr-701-17-mill",
            ),
            reason=(
                "Fateful Tempest requires Council's dilemma voting with past mill/burn "
                "and present impulse-exile until end of next turn."
            ),
            exact_material=(
                "Council's dilemma — Starting with you, each player votes for past or present. "
                "You mill a card for each past vote, then Fateful Tempest deals damage to each "
                "opponent equal to the total mana value of cards milled this way. Exile the top "
                "card of your library for each present vote. Until the end of your next turn, "
                "you may play the exiled cards."
            ),
            node_index=0,
        ),
    ),
    source="p2_wire_sa_33",
    expected_node_count=1,
    required_capabilities=FATEFUL_TEMPEST_CAPS,
)

_FORUM_FILIBUSTER_HANDLER = build_face_handler(
    "Forum Filibuster",
    (
        NodeWireSpec(
            kind="triggered_ability",
            active_zone="battlefield",
            event="step.upkeep",
            template_id="p2-sa-33-forum-filibuster-upkeep-inkling-v1",
            effects=({"op": "forum_filibuster_upkeep_inkling_reflexive", _MARKER_FIELD: 1},),
            capability_deps=FORUM_FILIBUSTER_CAPS,
            mechanics=(
                "forum-filibuster-upkeep-inkling-reflexive",
                "cr-603-12-reflexive-triggers",
                "cr-303-4f-aura-attach",
            ),
            reason=(
                "Forum Filibuster requires upkeep Inkling token creation paired with a "
                "reflexive graveyard Aura/Equipment return-and-attach trigger."
            ),
            exact_material=(
                "At the beginning of your upkeep, create a 2/1 white and black Inkling creature "
                "token with flying. When you do, return up to one target Aura or Equipment card "
                "from your graveyard to the battlefield attached to that token."
            ),
            node_index=0,
        ),
    ),
    source="p2_wire_sa_33",
    expected_node_count=1,
    required_capabilities=FORUM_FILIBUSTER_CAPS,
)

_FURYGALE_FLOCKING_HANDLER = build_face_handler(
    "Furygale Flocking",
    (
        NodeWireSpec(
            kind="spell_ability",
            active_zone="stack",
            event=None,
            template_id="p2-sa-33-furygale-flocking-tokens-v1",
            effects=({"op": "furygale_flocking_per_opponent_tokens", _MARKER_FIELD: 1},),
            capability_deps=FURYGALE_FLOCKING_CAPS,
            mechanics=(
                "furygale-flocking-per-opponent-tokens",
                "cr-508-1d-attack-requirements",
                "cr-702-10b-haste",
            ),
            reason=(
                "Furygale Flocking requires per-opponent Elemental token creation with "
                "flying, haste until end of turn, and forced attack on that opponent."
            ),
            exact_material=(
                "For each opponent, create two 3/3 blue and red Elemental creature tokens with "
                "flying that attack that opponent this turn if able. They gain haste until end of turn."
            ),
            node_index=1,
        ),
    ),
    source="p2_wire_sa_33",
    expected_node_count=2,
    require_siblings_exact=True,
    required_capabilities=FURYGALE_FLOCKING_CAPS,
)

P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    _ERIETTE_HANDLER,
    _EXPANSION_ALGORITHM_HANDLER,
    _FATEFUL_TEMPEST_HANDLER,
    _FORUM_FILIBUSTER_HANDLER,
    _FURYGALE_FLOCKING_HANDLER,
)

__all__ = [
    "ERIETTE_CAPABILITY",
    "ERIETTE_CAPS",
    "EXPANSION_ALGORITHM_CAPABILITY",
    "EXPANSION_ALGORITHM_CAPS",
    "FATEFUL_TEMPEST_CAPABILITY",
    "FATEFUL_TEMPEST_CAPS",
    "FORUM_FILIBUSTER_CAPABILITY",
    "FORUM_FILIBUSTER_CAPS",
    "FURYGALE_FLOCKING_CAPABILITY",
    "FURYGALE_FLOCKING_CAPS",
    "P2_FACE_HANDLERS",
]
