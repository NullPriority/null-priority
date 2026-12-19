"""P2 face-handler wiring for Stage A ``sa-28`` (6 newest Commander precon cards).

Preserves every already-exact node and card untouched:
- Shuri, the Black Panther (already 100% exact in oracle_ir; NO handler registered)
- Silver Surfer, Galactus's Herald (front:n3 residual wired; front:n1 Flying and front:n2 ETB search preserved)
- Stilt-Man, Towering Terror (front:n2 residual wired; front:n1 Reach preserved)
- Storm, Queen of Wakanda (front:n2 and front:n3 residuals wired; front:n1 Flying preserved)
- Superior Foes of Spider-Man (front:n2 residual wired; front:n1 Trample preserved)
- The Fantasticar (front:n2 residual wired; front:n1 Flying and front:n3 fourth-spell token trigger preserved)"""

from __future__ import annotations

from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler

SILVER_SURFER_COMBAT_FORCE_ATTACK_CAPABILITY = (
    "trigger.combat_damage_player.force_target_attack_player_until_next_turn"
)
STILT_MAN_VILLAIN_STEAL_CAPABILITY = (
    "trigger.villain_combat_damage_player.steal_noncreature_nonland_no_sac_until_next_turn"
)
STORM_ATTACK_FLYING_PUMP_CAPABILITY = (
    "trigger.attack.another_attacker_flying_and_power_pump"
)
STORM_DEFEND_FLYING_DAMAGE_CAPABILITY = (
    "trigger.flying_attacks_you.source_deals_power_damage_to_attacker"
)
SUPERIOR_FOES_IMPULSE_CAPABILITY = (
    "trigger.cast_mv_four_or_more.optional_exile_top_play_until_next_exile"
)
FANTASTICAR_ANIMATE_CAPABILITY = (
    "trigger.cast_noncreature.optional_vehicle_become_artifact_creature_eot"
)
SILVER_SURFER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SILVER_SURFER_COMBAT_FORCE_ATTACK_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
STILT_MAN_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            STILT_MAN_VILLAIN_STEAL_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
STORM_ATTACK_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            STORM_ATTACK_FLYING_PUMP_CAPABILITY,
            "combat.block.flying",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
STORM_DEFEND_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            STORM_DEFEND_FLYING_DAMAGE_CAPABILITY,
            "combat.block.flying",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
STORM_ALL_CAPS: tuple[str, ...] = tuple(
    sorted(set(STORM_ATTACK_CAPS) | set(STORM_DEFEND_CAPS))
)
SUPERIOR_FOES_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SUPERIOR_FOES_IMPULSE_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "zone.impulse_access.declared_count",
        }
    )
)
FANTASTICAR_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            FANTASTICAR_ANIMATE_CAPABILITY,
            "continuous.resolution.target_vehicle_animation",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
_MARKER_FIELD = "p2_sa_28_version"
_SILVER_SURFER_TEXT = (
    "Whenever Silver Surfer deals combat damage to a player, until the end of your "
    "next turn, target creature attacks that player each combat if able."
)
_STILT_MAN_TEXT = (
    "Whenever one or more Villains you control deal combat damage to a player, gain "
    "control of target noncreature, nonland permanent that player controls until the "
    'end of your next turn. It gains "This permanent can\'t be sacrificed" until the '
    "end of your next turn."
)
_STORM_ATTACK_TEXT = (
    "Whenever Storm attacks, until end of turn, another target attacking creature "
    "gains flying and gets +X/+0, where X is Storm's power."
)
_STORM_DEFEND_TEXT = (
    "Whenever a creature with flying attacks you, Storm deals damage equal to her "
    "power to that creature."
)
_SUPERIOR_FOES_TEXT = (
    "Whenever you cast a spell with mana value 4 or greater, you may exile the top "
    "card of your library. If you do, you may play that card until you exile another "
    "card with this creature."
)
_FANTASTICAR_TEXT = (
    "Whenever you cast a noncreature spell, you may have The Fantasticar become an "
    "artifact creature until end of turn."
)

_PRESERVE = frozenset({'event_condition'})

_SILVER_SURFER_HANDLER = build_face_handler(
    "Silver Surfer, Galactus's Herald",
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='damage.dealt.self',
            template_id='p2-sa-28-silver-surfer-force-attack-v1',
            effects=({"op": 'p2_sa_28_silver_surfer_force_attack', _MARKER_FIELD: 1},),
            capability_deps=SILVER_SURFER_CAPS,
            mechanics=('combat-damage-trigger', 'forced-attack-requirement', 'cr-508-1d'),
            reason="Silver Surfer, Galactus's Herald requires a combat-damage-to-player trigger forcing target creature to attack that player each combat if able until the end of the controller's next turn.",
            exact_text=_SILVER_SURFER_TEXT,
            node_id='front:n3',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_28",
    require_siblings_exact=False,
    required_capabilities=SILVER_SURFER_CAPS,
)

_STILT_MAN_HANDLER = build_face_handler(
    'Stilt-Man, Towering Terror',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='damage.dealt',
            template_id='p2-sa-28-stilt-man-villain-steal-v1',
            effects=({"op": 'p2_sa_28_stilt_man_villain_steal', _MARKER_FIELD: 1},),
            capability_deps=STILT_MAN_CAPS,
            mechanics=('villain-batch-combat-damage', 'temporary-control-change', 'sacrifice-prohibition'),
            reason="Stilt-Man, Towering Terror requires a Villain batch combat-damage trigger that gains control of target noncreature, nonland permanent and prevents it from being sacrificed until the end of the controller's next turn.",
            exact_text=_STILT_MAN_TEXT,
            node_id='front:n2',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_28",
    require_siblings_exact=False,
    required_capabilities=STILT_MAN_CAPS,
)

_STORM_HANDLER = build_face_handler(
    'Storm, Queen of Wakanda',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='creature.attacks',
            template_id='p2-sa-28-storm-attack-flying-pump-v1',
            effects=({"op": 'p2_sa_28_storm_attack_flying_pump', _MARKER_FIELD: 1},),
            capability_deps=STORM_ATTACK_CAPS,
            mechanics=('attack-trigger', 'grant-flying', 'power-scaled-pump'),
            reason="Storm, Queen of Wakanda requires an attack trigger granting flying and +X/+0 until end of turn to another target attacking creature, where X is Storm's power.",
            exact_text=_STORM_ATTACK_TEXT,
            node_id='front:n2',
            preserve_fields=_PRESERVE,
        ),
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='creature.attacks',
            template_id='p2-sa-28-storm-defend-flying-damage-v1',
            effects=({"op": 'p2_sa_28_storm_defend_flying_damage', _MARKER_FIELD: 1},),
            capability_deps=STORM_DEFEND_CAPS,
            mechanics=('attacked-by-flying-trigger', 'power-scaled-damage', 'cr-508-2'),
            reason='Storm, Queen of Wakanda requires a defensive trigger dealing damage equal to her power to a creature with flying that attacks her controller.',
            exact_text=_STORM_DEFEND_TEXT,
            node_id='front:n3',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_28",
    require_siblings_exact=False,
    require_all_specs_matched=False,
    required_capabilities=STORM_ALL_CAPS,
)

_SUPERIOR_FOES_HANDLER = build_face_handler(
    'Superior Foes of Spider-Man',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='spell.cast',
            template_id='p2-sa-28-superior-foes-impulse-v1',
            effects=({"op": 'p2_sa_28_superior_foes_impulse', _MARKER_FIELD: 1},),
            capability_deps=SUPERIOR_FOES_CAPS,
            mechanics=('mana-value-4-cast-trigger', 'linked-impulse-exile', 'normal-timing-rules'),
            reason='Superior Foes of Spider-Man requires a mana-value-4-or-greater cast trigger that optionally exiles the top card and allows playing it until another card is exiled with the creature.',
            exact_text=_SUPERIOR_FOES_TEXT,
            node_id='front:n2',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_28",
    require_siblings_exact=False,
    required_capabilities=SUPERIOR_FOES_CAPS,
)

_FANTASTICAR_HANDLER = build_face_handler(
    'The Fantasticar',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='spell.cast',
            template_id='p2-sa-28-fantasticar-animate-v1',
            effects=({"op": 'p2_sa_28_fantasticar_animate', _MARKER_FIELD: 1},),
            capability_deps=FANTASTICAR_CAPS,
            mechanics=('noncreature-cast-trigger', 'optional-vehicle-animation', 'cr-301-7b'),
            reason='The Fantasticar requires a noncreature spell cast trigger that optionally animates it into an artifact creature until end of turn.',
            exact_text=_FANTASTICAR_TEXT,
            node_id='front:n2',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_28",
    require_siblings_exact=False,
    required_capabilities=FANTASTICAR_CAPS,
)

compile_silver_surfer_faces = _SILVER_SURFER_HANDLER.compile_fn
compile_stilt_man_faces = _STILT_MAN_HANDLER.compile_fn
compile_storm_faces = _STORM_HANDLER.compile_fn
compile_superior_foes_faces = _SUPERIOR_FOES_HANDLER.compile_fn
compile_fantasticar_faces = _FANTASTICAR_HANDLER.compile_fn

P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    _SILVER_SURFER_HANDLER,
    _STILT_MAN_HANDLER,
    _STORM_HANDLER,
    _SUPERIOR_FOES_HANDLER,
    _FANTASTICAR_HANDLER,
)
