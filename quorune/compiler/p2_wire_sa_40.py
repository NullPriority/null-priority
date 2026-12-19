"""P2 face-handler wiring for Stage A ``sa-40`` (6 newest Commander precon cards).

Preserves every already-exact node untouched:
- Shellshock (front:n1 residual wired)
- Shredder, Shadow Master (front:n1 residual wired; front:n2 combat-damage half-life preserved)
- Special Move (front:n1..front:n4 residuals wired)
- Swift Demise (front:n1 residual wired)
- Burning Curiosity (front:n1 residuals r1/r2 wired)
- Cavalier of Thorns (front:n2 ETB & front:n3 dies wired; front:n1 Reach preserved)
"""

from __future__ import annotations

from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler

SHELLSHOCK_CAPABILITY = "spell.x_damage_per_opponent_creature_mutagen_tokens"
SHREDDER_ATTACK_COPY_CAPABILITY = (
    "trigger.attack_player.myriad_nonlegendary_self_copy_end_combat_sac"
)
SPECIAL_MOVE_CAPABILITY = "spell.modal_two_jump_kick_dash_attack_foot_toss"
SWIFT_DEMISE_CAPABILITY = (
    "spell.damage_one_then_destroy_damaged_opponents_creatures"
)
BURNING_CURIOSITY_CAPABILITY = (
    "spell.optional_blight_impulse_exile_play_until_next_turn"
)
CAVALIER_ETB_CAPABILITY = (
    "trigger.etb.reveal_top_five_land_to_bf_rest_graveyard"
)
CAVALIER_DIES_CAPABILITY = (
    "trigger.dies.may_exile_self_other_graveyard_card_to_top"
)

SHELLSHOCK_CAPS: tuple[str, ...] = tuple(
    sorted({SHELLSHOCK_CAPABILITY, "token.ability.fixed_mutagen"})
)
SHREDDER_ATTACK_COPY_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SHREDDER_ATTACK_COPY_CAPABILITY,
            "trigger.event.normalized_self_attack",
            "trigger.placement.apnap",
        }
    )
)
SPECIAL_MOVE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SPECIAL_MOVE_CAPABILITY,
            "choice.modal.fixed_nonrepeating",
            "counter.producer.fixed_effect",
            "permanent.sacrifice.fixed_source",
        }
    )
)
SWIFT_DEMISE_CAPS: tuple[str, ...] = tuple(
    sorted({SWIFT_DEMISE_CAPABILITY, "trigger.event.normalized_damage"})
)
BURNING_CURIOSITY_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            BURNING_CURIOSITY_CAPABILITY,
            "casting.additional_cost.fixed_blight",
            "keyword_action.blight.fixed",
            "zone.impulse_access.declared_count",
        }
    )
)
CAVALIER_ETB_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            CAVALIER_ETB_CAPABILITY,
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        }
    )
)
CAVALIER_DIES_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            CAVALIER_DIES_CAPABILITY,
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        }
    )
)
CAVALIER_ALL_CAPS: tuple[str, ...] = tuple(
    sorted(set(CAVALIER_ETB_CAPS) | set(CAVALIER_DIES_CAPS))
)

_MARKER_FIELD = "p2_sa_40_version"
_PRESERVE = frozenset({"event_condition"})

_SPECIAL_MOVE_REASON = (
    "Special Move requires a choose-two modal spell supporting "
    "Jump Kick, Dash Attack, and Foot Toss."
)
_SPECIAL_MOVE_MECHANICS = ("modal-choose-two", "destroy-artifact", "bite-then-sacrifice")

_SHELLSHOCK_HANDLER = build_face_handler(
    "Shellshock",
    (
        NodeWireSpec(
            kind="spell_ability",
            active_zone="stack",
            event="resolve",
            template_id="p2-sa-40-shellshock-x-damage-mutagen-v1",
            effects=({"op": "p2_sa_40_shellshock_x_damage_mutagen", _MARKER_FIELD: 1},),
            capability_deps=SHELLSHOCK_CAPS,
            mechanics=("x-damage", "mutagen-token", "cr-111-10-predefined-tokens"),
            reason=(
                "Shellshock requires per-opponent optional creature targeting, X damage, "
                "and creating a Mutagen token per creature dealt damage."
            ),
            exact_text=(
                "For each opponent, choose up to one target creature that player controls. "
                "Shellshock deals X damage to each of those creatures. You create a Mutagen token "
                "for each creature dealt damage this way. (They're artifacts with \"{1}, {T}, "
                "Sacrifice this token: Put a +1/+1 counter on target creature. Activate only as a sorcery.\")"
            ),
            node_id="front:n1",
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_40",
    require_siblings_exact=False,
    required_capabilities=SHELLSHOCK_CAPS,
)

_SHREDDER_HANDLER = build_face_handler(
    "Shredder, Shadow Master",
    (
        NodeWireSpec(
            kind="triggered_ability",
            active_zone="battlefield",
            event="creature.attacks",
            template_id="p2-sa-40-shredder-attack-copy-v1",
            effects=({"op": "p2_sa_40_shredder_attack_copy", _MARKER_FIELD: 1},),
            capability_deps=SHREDDER_ATTACK_COPY_CAPS,
            mechanics=("myriad-copy", "nonlegendary-token-copy", "end-of-combat-sacrifice"),
            reason=(
                "Shredder, Shadow Master requires an attack-a-player trigger creating "
                "tapped and attacking nonlegendary token copies for each other opponent, "
                "sacrificed at end of combat."
            ),
            exact_text=(
                "Whenever Shredder attacks a player, for each other opponent, create a token "
                "that's a copy of Shredder tapped and attacking that player, except it isn't "
                "legendary. Sacrifice those tokens at end of combat."
            ),
            node_id="front:n1",
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_40",
    require_siblings_exact=False,
    required_capabilities=SHREDDER_ATTACK_COPY_CAPS,
)

_SPECIAL_MOVE_HANDLER = build_face_handler(
    "Special Move",
    (
        NodeWireSpec(
            kind="spell_ability",
            active_zone="stack",
            event="resolve",
            template_id="p2-sa-40-special-move-n1-v1",
            effects=({"op": "p2_sa_40_special_move_header", _MARKER_FIELD: 1},),
            capability_deps=SPECIAL_MOVE_CAPS,
            mechanics=_SPECIAL_MOVE_MECHANICS,
            reason=_SPECIAL_MOVE_REASON,
            exact_text="Choose two —",
            node_id="front:n1",
            node_index=0,
            preserve_fields=_PRESERVE,
        ),
        NodeWireSpec(
            kind="spell_ability",
            active_zone="stack",
            event="resolve",
            template_id="p2-sa-40-special-move-n2-v1",
            effects=({"op": "p2_sa_40_special_move_jump_kick", _MARKER_FIELD: 1},),
            capability_deps=SPECIAL_MOVE_CAPS,
            mechanics=_SPECIAL_MOVE_MECHANICS,
            reason=_SPECIAL_MOVE_REASON,
            exact_text="• Jump Kick — Destroy target artifact.",
            node_id="front:n2",
            node_index=1,
            preserve_fields=_PRESERVE,
        ),
        NodeWireSpec(
            kind="spell_ability",
            active_zone="stack",
            event="resolve",
            template_id="p2-sa-40-special-move-n3-v1",
            effects=({"op": "p2_sa_40_special_move_dash_attack", _MARKER_FIELD: 1},),
            capability_deps=SPECIAL_MOVE_CAPS,
            mechanics=_SPECIAL_MOVE_MECHANICS,
            reason=_SPECIAL_MOVE_REASON,
            exact_text=(
                "• Dash Attack — Put two +1/+1 counters on target attacking or blocking creature you control."
            ),
            node_id="front:n3",
            node_index=2,
            preserve_fields=_PRESERVE,
        ),
        NodeWireSpec(
            kind="spell_ability",
            active_zone="stack",
            event="resolve",
            template_id="p2-sa-40-special-move-n4-v1",
            effects=({"op": "p2_sa_40_special_move_foot_toss", _MARKER_FIELD: 1},),
            capability_deps=SPECIAL_MOVE_CAPS,
            mechanics=_SPECIAL_MOVE_MECHANICS,
            reason=_SPECIAL_MOVE_REASON,
            exact_text=(
                "• Foot Toss — Target creature you control deals damage equal to its power to any other target. Then sacrifice it."
            ),
            node_id="front:n4",
            node_index=3,
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_40",
    expected_node_count=4,
    require_siblings_exact=False,
    require_all_specs_matched=True,
    required_capabilities=SPECIAL_MOVE_CAPS,
)

_SWIFT_DEMISE_HANDLER = build_face_handler(
    "Swift Demise",
    (
        NodeWireSpec(
            kind="spell_ability",
            active_zone="stack",
            event="resolve",
            template_id="p2-sa-40-swift-demise-v1",
            effects=({"op": "p2_sa_40_swift_demise", _MARKER_FIELD: 1},),
            capability_deps=SWIFT_DEMISE_CAPS,
            mechanics=("damage-then-destroy", "damage-history-this-turn"),
            reason=(
                "Swift Demise requires dealing 1 damage to a target creature and then "
                "destroying each creature you don't control that was dealt damage this turn."
            ),
            exact_text=(
                "Swift Demise deals 1 damage to target creature. Then destroy each creature you don't "
                "control that was dealt damage this turn."
            ),
            node_id="front:n1",
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_40",
    require_siblings_exact=False,
    required_capabilities=SWIFT_DEMISE_CAPS,
)

_BURNING_CURIOSITY_HANDLER = build_face_handler(
    "Burning Curiosity",
    (
        NodeWireSpec(
            kind="spell_ability",
            active_zone="stack",
            event="resolve",
            template_id="p2-sa-40-burning-curiosity-blight-impulse-v1",
            effects=({"op": "p2_sa_40_burning_curiosity_blight_impulse", _MARKER_FIELD: 1},),
            capability_deps=BURNING_CURIOSITY_CAPS,
            mechanics=("optional-blight", "impulse-exile", "play-until-next-turn"),
            reason=(
                "Burning Curiosity requires an optional blight 1 additional cost and "
                "exiling top 2 (or 3 if paid) cards with play permission until end of next turn."
            ),
            exact_text=(
                "As an additional cost to cast this spell, you may blight 1. (You may put a -1/-1 counter "
                "on a creature you control.)\n"
                "Exile the top two cards of your library. If this spell's additional cost was paid, exile "
                "the top three cards instead. Until the end of your next turn, you may play those cards."
            ),
            node_id="front:n1",
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_40",
    require_siblings_exact=False,
    required_capabilities=BURNING_CURIOSITY_CAPS,
)

_CAVALIER_OF_THORNS_HANDLER = build_face_handler(
    "Cavalier of Thorns",
    (
        NodeWireSpec(
            kind="triggered_ability",
            active_zone="battlefield",
            event="permanent.enter.self",
            template_id="p2-sa-40-cavalier-etb-reveal-land-v1",
            effects=({"op": "p2_sa_40_cavalier_etb_reveal_land", _MARKER_FIELD: 1},),
            capability_deps=CAVALIER_ETB_CAPS,
            mechanics=("etb-reveal-top-five", "land-to-battlefield", "rest-to-graveyard"),
            reason=(
                "Cavalier of Thorns requires an ETB trigger revealing the top five cards, "
                "putting a land onto the battlefield and the rest into the graveyard."
            ),
            exact_text=(
                "When this creature enters, reveal the top five cards of your library. Put a land card "
                "from among them onto the battlefield and the rest into your graveyard."
            ),
            node_id="front:n2",
            preserve_fields=_PRESERVE,
        ),
        NodeWireSpec(
            kind="triggered_ability",
            active_zone="battlefield",
            event="creature.dies.self",
            template_id="p2-sa-40-cavalier-dies-exile-top-v1",
            effects=({"op": "p2_sa_40_cavalier_dies_exile_top", _MARKER_FIELD: 1},),
            capability_deps=CAVALIER_DIES_CAPS,
            mechanics=("dies-optional-exile", "graveyard-to-library-top"),
            reason=(
                "Cavalier of Thorns requires a dies trigger that may exile itself to put "
                "another target card from the controller's graveyard on top of their library."
            ),
            exact_text=(
                "When this creature dies, you may exile it. If you do, put another target card from your "
                "graveyard on top of your library."
            ),
            node_id="front:n3",
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_40",
    require_siblings_exact=False,
    require_all_specs_matched=False,
    required_capabilities=CAVALIER_ALL_CAPS,
)

compile_shellshock_faces = _SHELLSHOCK_HANDLER.compile_fn
compile_shredder_faces = _SHREDDER_HANDLER.compile_fn
compile_special_move_faces = _SPECIAL_MOVE_HANDLER.compile_fn
compile_swift_demise_faces = _SWIFT_DEMISE_HANDLER.compile_fn
compile_burning_curiosity_faces = _BURNING_CURIOSITY_HANDLER.compile_fn
compile_cavalier_of_thorns_faces = _CAVALIER_OF_THORNS_HANDLER.compile_fn

P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    _SHELLSHOCK_HANDLER,
    _SHREDDER_HANDLER,
    _SPECIAL_MOVE_HANDLER,
    _SWIFT_DEMISE_HANDLER,
    _BURNING_CURIOSITY_HANDLER,
    _CAVALIER_OF_THORNS_HANDLER,
)

__all__ = [
    "BURNING_CURIOSITY_CAPABILITY",
    "BURNING_CURIOSITY_CAPS",
    "CAVALIER_ALL_CAPS",
    "CAVALIER_DIES_CAPABILITY",
    "CAVALIER_DIES_CAPS",
    "CAVALIER_ETB_CAPABILITY",
    "CAVALIER_ETB_CAPS",
    "P2_FACE_HANDLERS",
    "SHELLSHOCK_CAPABILITY",
    "SHELLSHOCK_CAPS",
    "SHREDDER_ATTACK_COPY_CAPABILITY",
    "SHREDDER_ATTACK_COPY_CAPS",
    "SPECIAL_MOVE_CAPABILITY",
    "SPECIAL_MOVE_CAPS",
    "SWIFT_DEMISE_CAPABILITY",
    "SWIFT_DEMISE_CAPS",
    "compile_burning_curiosity_faces",
    "compile_cavalier_of_thorns_faces",
    "compile_shellshock_faces",
    "compile_shredder_faces",
    "compile_special_move_faces",
    "compile_swift_demise_faces",
]
