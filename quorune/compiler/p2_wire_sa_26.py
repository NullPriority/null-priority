"""P2 face-handler wiring for Stage A ``sa-26`` (6 newest Commander precon cards).

Preserves every already-exact node untouched:
- Namor, Atlantean King (``front:n3`` residual wired; ``front:n1`` Flying and ``front:n2`` token trigger preserved)
- Negative Zone Portal (``front:n1`` and ``front:n2`` residuals wired)
- Nova Flame (``front:n1`` residual wired)
- Okoye, Mighty and Adored (``front:n2`` residual wired; ``front:n1`` ETB monarch preserved)
- Panther Habit (``front:n1`` residual wired; ``front:n2`` Equip {2} preserved)
- Power Pack (``front:n2`` residual wired; ``front:n1`` keyword line preserved)"""

from __future__ import annotations

from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler

NAMOR_ATTACK_CAPABILITY = (
    "trigger.attack_player_more_life.other_attackers_same_player_plus2_0"
)
NEGATIVE_ZONE_EXILE_CAPABILITY = (
    "activated.exile_opponent_graveyard_creature_draw"
)
NEGATIVE_ZONE_UPKEEP_CAPABILITY = (
    "trigger.upkeep.four_exiled_creatures_coin_flip_sac_return_random"
)
NOVA_FLAME_CAPABILITY = (
    "spell.put_x_plus1_counters_then_bite_each_other_creature"
)
OKOYE_COMBAT_CAPABILITY = (
    "trigger.begin_combat.counter_delayed_attack_monarch_double_strike_trample"
)
PANTHER_HABIT_CAPABILITY = (
    "static.equipped_creature_prevent_damage_plus1_counters"
)
POWER_PACK_CAPABILITY = (
    "trigger.combat_damage_player.exile_random_gy_spell_cast_next_upkeep_free"
)
NAMOR_ATTACK_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            NAMOR_ATTACK_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
NEGATIVE_ZONE_EXILE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            NEGATIVE_ZONE_EXILE_CAPABILITY,
            "state_query.public_zone.condition",
            "zone.change.destination_replacement",
        }
    )
)
NEGATIVE_ZONE_UPKEEP_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            NEGATIVE_ZONE_UPKEEP_CAPABILITY,
            "state_query.public_zone.condition",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
NEGATIVE_ZONE_ALL_CAPS: tuple[str, ...] = tuple(
    sorted(set(NEGATIVE_ZONE_EXILE_CAPS) | set(NEGATIVE_ZONE_UPKEEP_CAPS))
)
NOVA_FLAME_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            NOVA_FLAME_CAPABILITY,
            "counter.placement.mixed_controlled_recipients_plus_one",
        }
    )
)
OKOYE_COMBAT_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            OKOYE_COMBAT_CAPABILITY,
            "combat.damage.assignment.trample",
            "trigger.event.normalized_monarch_change",
            "trigger.placement.apnap",
        }
    )
)
PANTHER_HABIT_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            PANTHER_HABIT_CAPABILITY,
            "damage.prevention.attached_recipient",
            "damage.prevention.order",
        }
    )
)
POWER_PACK_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            POWER_PACK_CAPABILITY,
            "casting.resolution.random_own_graveyard_exile",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
_MARKER_FIELD = "p2_sa_26_version"
_NAMOR_ATTACK_TEXT = (
    "Whenever Namor attacks a player who has more life than you, other creatures "
    "you control attacking that player get +2/+0 until end of turn."
)
_NEGATIVE_ZONE_EXILE_TEXT = (
    "{2}, {T}: Exile target card from an opponent's graveyard. "
    "If it's a creature card, draw a card."
)
_NEGATIVE_ZONE_UPKEEP_TEXT = (
    "At the beginning of your upkeep, if there are four or more creature cards "
    "exiled with this artifact, flip a coin. If you lose the flip, sacrifice this "
    "artifact and return a card exiled with it at random to its owner's hand."
)
_NOVA_FLAME_TEXT = (
    "Put X +1/+1 counters on target creature you control. "
    "It deals damage equal to its power to each other creature."
)
_OKOYE_COMBAT_TEXT = (
    "At the beginning of combat on your turn, put a +1/+1 counter on target creature. "
    "Whenever that creature attacks the monarch this turn, it gains double strike "
    "and trample until end of turn."
)
_PANTHER_HABIT_TEXT = (
    "If equipped creature would be dealt damage, prevent that damage and put "
    "that many +1/+1 counters on it."
)
_POWER_PACK_TEXT = (
    "Whenever Power Pack deals combat damage to a player, exile target instant or "
    "sorcery card from your graveyard chosen at random. At the beginning of your "
    "next upkeep, you may cast that card without paying its mana cost. If that "
    "spell would be put into your graveyard, exile it instead."
)

_PRESERVE = frozenset({'event_condition'})

_NAMOR_HANDLER = build_face_handler(
    'Namor, Atlantean King',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='creature.attacks',
            template_id='p2-sa-26-namor-attack-more-life-pump-v1',
            effects=({"op": 'p2_sa_26_namor_attack_more_life_pump', _MARKER_FIELD: 1},),
            capability_deps=NAMOR_ATTACK_CAPS,
            mechanics=('attack-trigger', 'life-comparison', 'other-attackers-pump'),
            reason='Namor, Atlantean King requires an attack trigger that gives other creatures attacking the same higher-life player +2/+0 until end of turn.',
            exact_text=_NAMOR_ATTACK_TEXT,
            node_id='front:n3',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_26",
    require_siblings_exact=False,
    required_capabilities=NAMOR_ATTACK_CAPS,
)

_NEGATIVE_ZONE_PORTAL_HANDLER = build_face_handler(
    'Negative Zone Portal',
    (
        NodeWireSpec(
            kind='activated_ability',
            active_zone='battlefield',
            event=None,
            template_id='p2-sa-26-negative-zone-exile-draw-v1',
            effects=({"op": 'p2_sa_26_negative_zone_exile_draw', _MARKER_FIELD: 1},),
            capability_deps=NEGATIVE_ZONE_EXILE_CAPS,
            mechanics=('linked-exile', 'opponent-graveyard', 'conditional-draw'),
            reason="Negative Zone Portal requires an activated ability that exiles a target card from an opponent's graveyard and draws a card if it is a creature card.",
            exact_text=_NEGATIVE_ZONE_EXILE_TEXT,
            node_id='front:n1',
            preserve_fields=_PRESERVE,
        ),
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='step.upkeep',
            template_id='p2-sa-26-negative-zone-upkeep-flip-v1',
            effects=({"op": 'p2_sa_26_negative_zone_upkeep_flip', _MARKER_FIELD: 1},),
            capability_deps=NEGATIVE_ZONE_UPKEEP_CAPS,
            mechanics=('intervening-if', 'linked-exile', 'coin-flip', 'return-random'),
            reason='Negative Zone Portal requires an upkeep intervening-if trigger checking four or more exiled creature cards, flipping a coin, and sacrificing to return a random exiled card on a loss.',
            exact_text=_NEGATIVE_ZONE_UPKEEP_TEXT,
            node_id='front:n2',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_26",
    require_siblings_exact=False,
    require_all_specs_matched=False,
    required_capabilities=NEGATIVE_ZONE_ALL_CAPS,
)

_NOVA_FLAME_HANDLER = build_face_handler(
    'Nova Flame',
    (
        NodeWireSpec(
            kind='spell_ability',
            active_zone='stack',
            event=None,
            template_id='p2-sa-26-nova-flame-x-counters-damage-v1',
            effects=({"op": 'p2_sa_26_nova_flame_x_counters_damage', _MARKER_FIELD: 1},),
            capability_deps=NOVA_FLAME_CAPS,
            mechanics=('x-counters', 'sequential-damage', 'power-based-damage'),
            reason='Nova Flame requires putting X +1/+1 counters on target controlled creature and then having it deal damage equal to its updated power to each other creature.',
            exact_text=_NOVA_FLAME_TEXT,
            node_id='front:n1',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_26",
    require_siblings_exact=False,
    required_capabilities=NOVA_FLAME_CAPS,
)

_OKOYE_HANDLER = build_face_handler(
    'Okoye, Mighty and Adored',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='step.begin_combat',
            template_id='p2-sa-26-okoye-combat-delayed-monarch-v1',
            effects=({"op": 'p2_sa_26_okoye_combat_delayed_monarch', _MARKER_FIELD: 1},),
            capability_deps=OKOYE_COMBAT_CAPS,
            mechanics=('delayed-trigger', 'monarch', 'double-strike-trample'),
            reason='Okoye, Mighty and Adored requires a beginning-of-combat trigger placing a +1/+1 counter and creating a delayed trigger that grants double strike and trample when that creature attacks the monarch this turn.',
            exact_text=_OKOYE_COMBAT_TEXT,
            node_id='front:n2',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_26",
    require_siblings_exact=False,
    required_capabilities=OKOYE_COMBAT_CAPS,
)

_PANTHER_HABIT_HANDLER = build_face_handler(
    'Panther Habit',
    (
        NodeWireSpec(
            kind='static_ability',
            active_zone='battlefield',
            event=None,
            template_id='p2-sa-26-panther-habit-prevent-counters-v1',
            effects=({"op": 'p2_sa_26_panther_habit_prevent_counters', _MARKER_FIELD: 1},),
            capability_deps=PANTHER_HABIT_CAPS,
            mechanics=('damage-prevention', 'replacement-effect', 'plus-one-counters'),
            reason='Panther Habit requires a static prevention replacement effect preventing damage to equipped creature and placing that many +1/+1 counters on it.',
            exact_text=_PANTHER_HABIT_TEXT,
            node_id='front:n1',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_26",
    require_siblings_exact=False,
    required_capabilities=PANTHER_HABIT_CAPS,
)

_POWER_PACK_HANDLER = build_face_handler(
    'Power Pack',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='combat_damage.player',
            template_id='p2-sa-26-power-pack-random-spell-upkeep-v1',
            effects=({"op": 'p2_sa_26_power_pack_random_spell_upkeep', _MARKER_FIELD: 1},),
            capability_deps=POWER_PACK_CAPS,
            mechanics=('combat-damage-trigger', 'random-graveyard-exile', 'free-cast-exile-rider'),
            reason='Power Pack requires a combat-damage-to-player trigger exiling a random instant or sorcery from the graveyard with a delayed free-cast trigger at the next upkeep and a graveyard-to-exile replacement rider.',
            exact_text=_POWER_PACK_TEXT,
            node_id='front:n2',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_26",
    require_siblings_exact=False,
    required_capabilities=POWER_PACK_CAPS,
)

compile_namor_faces = _NAMOR_HANDLER.compile_fn
compile_negative_zone_portal_faces = _NEGATIVE_ZONE_PORTAL_HANDLER.compile_fn
compile_nova_flame_faces = _NOVA_FLAME_HANDLER.compile_fn
compile_okoye_faces = _OKOYE_HANDLER.compile_fn
compile_panther_habit_faces = _PANTHER_HABIT_HANDLER.compile_fn
compile_power_pack_faces = _POWER_PACK_HANDLER.compile_fn

P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    _NAMOR_HANDLER,
    _NEGATIVE_ZONE_PORTAL_HANDLER,
    _NOVA_FLAME_HANDLER,
    _OKOYE_HANDLER,
    _PANTHER_HABIT_HANDLER,
    _POWER_PACK_HANDLER,
)
