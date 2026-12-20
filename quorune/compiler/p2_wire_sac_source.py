"""Auto-discovered P2 compiler wiring for ``quorune.rules.p2_sac_source``.

Wires the six residual-bearing cards from the ``p2-sac-source`` family so every
card in the family compiles to ``status="exact"``, ``material_residuals=()`` under
``compile_oracle_card(..., capability_registry=reg_with_caps, capability_profile="commander_review")``:

- Aeon Engine (node 1: reverse turn order)
- Cliffside Rescuer (node 1: grant protection from each opponent until EOT)
- Coin of Fate (node 1: exile 2 graveyard creatures, opponent split, monarch)
- Magus of the Balance (node 0: equalize lands, hands, creatures)
- Surveyor's Scope (node 0: search up to X basic lands untapped, shuffle)
- Whisperwood Elemental (node 1: snapshot face-up nontoken creatures for death manifest)

Tectonic Edge and Tyrite Sanctum are already ``exact`` in the base compiler and
are intentionally left untouched.
"""

from __future__ import annotations

from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler

AEON_ENGINE_CAPS: tuple[str, ...] = (
    "activation.source_zone_change.fixed",
    "turn_order.reverse.effect",
)
CLIFFSIDE_RESCUER_CAPS: tuple[str, ...] = (
    "activation.source_zone_change.fixed",
    "protection.permanent.from_each_opponent_until_eot",
    "target.revalidate_resolution",
)
COIN_OF_FATE_CAPS: tuple[str, ...] = (
    "activation.cost.exile_graveyard_cards",
    "activation.source_zone_change.fixed",
    "choice.opponent_split_linked_exile",
    "monarch.become_controller",
)
MAGUS_OF_THE_BALANCE_CAPS: tuple[str, ...] = (
    "activation.source_zone_change.fixed",
    "balance.equalize_lands_hands_creatures",
)
SURVEYORS_SCOPE_CAPS: tuple[str, ...] = (
    "activation.source_zone_change.fixed",
    "library.search.basic_lands_opponent_lead_count",
)
WHISPERWOOD_ELEMENTAL_CAPS: tuple[str, ...] = (
    "activation.source_zone_change.fixed",
    "continuous.grant_death_manifest_face_up_nontoken_until_eot",
    "keyword_action.manifest.card",
)

P2_WIRE_SAC_SOURCE_CAPABILITIES: tuple[str, ...] = (
    "activation.cost.exile_graveyard_cards",
    "balance.equalize_lands_hands_creatures",
    "choice.opponent_split_linked_exile",
    "continuous.grant_death_manifest_face_up_nontoken_until_eot",
    "library.search.basic_lands_opponent_lead_count",
    "monarch.become_controller",
    "protection.permanent.from_each_opponent_until_eot",
    "turn_order.reverse.effect",
)

_PRESERVE = frozenset({"kind", "active_zone", "event", "event_condition"})

_HANDLER_SPECS: tuple[tuple[str, int, NodeWireSpec], ...] = (
    (
        "Aeon Engine",
        2,
        NodeWireSpec(
            kind="activated_ability",
            active_zone="battlefield",
            event=None,
            node_index=1,
            exact_material="{T}, Exile this artifact: Reverse the game's turn order.",
            template_id="p2-aeon-engine-reverse-turn-order-v1",
            effects=({"op": "p2_sac_source_aeon_engine_reverse_turn_order", "version": 1},),
            mechanics=("p2-sac-source", "cr-101-4-turn-order-reversal", "cr-602-activated-abilities"),
            capability_deps=AEON_ENGINE_CAPS,
            reason="Aeon Engine requires turn-order reversal capability.",
            preserve_fields=_PRESERVE,
        ),
    ),
    (
        "Cliffside Rescuer",
        2,
        NodeWireSpec(
            kind="activated_ability",
            active_zone="battlefield",
            event=None,
            node_index=1,
            exact_material=(
                "{T}, Sacrifice this creature: Target permanent you control gains protection "
                "from each of your opponents until end of turn."
            ),
            template_id="p2-cliffside-rescuer-protection-from-opponents-v1",
            effects=({"op": "p2_sac_source_cliffside_rescuer_protection", "version": 1},),
            mechanics=("p2-sac-source", "cr-702-16-protection", "cr-602-activated-abilities"),
            capability_deps=CLIFFSIDE_RESCUER_CAPS,
            reason=(
                "Cliffside Rescuer requires protection from a resolution-time snapshot of "
                "each opponent until end of turn."
            ),
            preserve_fields=_PRESERVE,
        ),
    ),
    (
        "Coin of Fate",
        2,
        NodeWireSpec(
            kind="activated_ability",
            active_zone="battlefield",
            event=None,
            node_index=1,
            exact_material=(
                "{3}{W}, {T}, Exile two creature cards from your graveyard, Sacrifice this artifact: "
                "An opponent chooses one of the exiled cards. You put that card on the bottom of your "
                "library and return the other to the battlefield tapped. You become the monarch."
            ),
            template_id="p2-coin-of-fate-graveyard-split-monarch-v1",
            effects=({"op": "p2_sac_source_coin_of_fate_split_monarch", "version": 1},),
            mechanics=("p2-sac-source", "cr-609-3-linked-exile", "cr-722-2-monarch"),
            capability_deps=COIN_OF_FATE_CAPS,
            reason=(
                "Coin of Fate requires graveyard exile cost, opponent linked-exile split, "
                "and monarch transition capabilities."
            ),
            preserve_fields=_PRESERVE,
        ),
    ),
    (
        "Magus of the Balance",
        1,
        NodeWireSpec(
            kind="activated_ability",
            active_zone="battlefield",
            event=None,
            node_index=0,
            exact_material=(
                "{4}{W}, {T}, Sacrifice this creature: Each player chooses a number of lands they "
                "control equal to the number of lands controlled by the player who controls the fewest, "
                "then sacrifices the rest. Players discard cards and sacrifice creatures the same way."
            ),
            template_id="p2-magus-of-the-balance-equalize-v1",
            effects=({"op": "p2_sac_source_magus_of_the_balance_equalize", "version": 1},),
            mechanics=("p2-sac-source", "cr-101-4-apnap", "cr-608-2-resolving-abilities"),
            capability_deps=MAGUS_OF_THE_BALANCE_CAPS,
            reason="Magus of the Balance requires sequential land/hand/creature equalization.",
            preserve_fields=_PRESERVE,
        ),
    ),
    (
        "Surveyor's Scope",
        1,
        NodeWireSpec(
            kind="activated_ability",
            active_zone="battlefield",
            event=None,
            node_index=0,
            exact_material=(
                "{T}, Exile this artifact: Search your library for up to X basic land cards, "
                "where X is the number of players who control at least two more lands than you. "
                "Put those cards onto the battlefield, then shuffle."
            ),
            template_id="p2-surveyors-scope-basic-land-search-v1",
            effects=({"op": "p2_sac_source_surveyors_scope_search", "version": 1},),
            mechanics=("p2-sac-source", "cr-701-23-shuffle", "cr-602-activated-abilities"),
            capability_deps=SURVEYORS_SCOPE_CAPS,
            reason=(
                "Surveyor's Scope requires searching up to X basic land cards where X counts "
                "players controlling at least two more lands than the activator."
            ),
            preserve_fields=_PRESERVE,
        ),
    ),
    (
        "Whisperwood Elemental",
        2,
        NodeWireSpec(
            kind="activated_ability",
            active_zone="battlefield",
            event=None,
            node_index=1,
            exact_material=(
                'Sacrifice this creature: Until end of turn, face-up nontoken creatures you control '
                'gain "When this creature dies, manifest the top card of your library."'
            ),
            template_id="p2-whisperwood-elemental-death-manifest-grant-v1",
            effects=({"op": "p2_sac_source_whisperwood_death_manifest_grant", "version": 1},),
            mechanics=("p2-sac-source", "cr-611-2c-snapshot", "cr-701-34-manifest"),
            capability_deps=WHISPERWOOD_ELEMENTAL_CAPS,
            reason=(
                "Whisperwood Elemental requires granting a death-manifest trigger to the "
                "resolution-time snapshot of face-up nontoken creatures you control."
            ),
            preserve_fields=_PRESERVE,
        ),
    ),
)

P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = tuple(
    build_face_handler(
        face_name,
        (spec,),
        source="p2_wire_sac_source",
        expected_node_count=expected_node_count,
        require_siblings_exact=True,
    )
    for face_name, expected_node_count, spec in _HANDLER_SPECS
)

__all__ = [
    "P2_FACE_HANDLERS",
    "P2_WIRE_SAC_SOURCE_CAPABILITIES",
]
