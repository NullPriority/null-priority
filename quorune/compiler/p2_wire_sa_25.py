"""P2 face-handler wiring for Stage A ``sa-25`` (6 newest Commander precon cards).

Preserves every already-exact node and card untouched:
- M'Baku, Jabari Chieftain (front:n1 and front:n2 residuals wired)
- Mister Fantastic (front:n3 residual wired; front:n1 Reach/vigilance and front:n2 combat draw preserved)
- Molecule Man (front:n1 residual wired)
- Moonstone, Harsh Mistress (front:n2 residual wired; front:n1 Flying preserved)
- N'Yami-Class Mother Ship (front:n2 residual wired; front:n1 keywords and front:n3 Crew 3 preserved)
- Nakia, Wakandan Operative (already 100% exact in oracle_ir; NO handler registered)"""

from __future__ import annotations

from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler

MBAKU_END_STEP_CAPABILITY = (
    "trigger.end_step.if_no_monarch_target_opponent_becomes_monarch"
)
MBAKU_ATTACK_MONARCH_CAPABILITY = (
    "trigger.attack_opponent.if_monarch_pump_plus1_trample"
)
MISTER_FANTASTIC_CAPABILITY = "activated.copy_target_triggered_ability_twice"
MOLECULE_MAN_CAPABILITY = "static.hand_nonland_cards_have_miracle_zero"
MOONSTONE_CAPABILITY = (
    "trigger.discard.may_exile_from_graveyard_play_until_next_turn"
)
NYAMI_MOTHER_SHIP_CAPABILITY = (
    "trigger.combat_damage_player.look_top_permanent_to_bf_or_hand"
)
MBAKU_END_STEP_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            MBAKU_END_STEP_CAPABILITY,
            "monarch.become_controller",
            "trigger.event.normalized_monarch_change",
            "trigger.placement.apnap",
        }
    )
)
MBAKU_ATTACK_MONARCH_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            MBAKU_ATTACK_MONARCH_CAPABILITY,
            "combat.damage.assignment.trample",
            "trigger.event.normalized_monarch_change",
            "trigger.placement.apnap",
        }
    )
)
MBAKU_ALL_CAPS: tuple[str, ...] = tuple(
    sorted(set(MBAKU_END_STEP_CAPS) | set(MBAKU_ATTACK_MONARCH_CAPS))
)
MISTER_FANTASTIC_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            MISTER_FANTASTIC_CAPABILITY,
            "stack.copy.announced_controlled_abilities",
        }
    )
)
MOLECULE_MAN_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            MOLECULE_MAN_CAPABILITY,
            "casting.miracle.fixed_mana",
        }
    )
)
MOONSTONE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            MOONSTONE_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "zone.impulse_access.declared_count",
        }
    )
)
NYAMI_MOTHER_SHIP_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            NYAMI_MOTHER_SHIP_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
_MARKER_FIELD = "p2_sa_25_version"
_MBAKU_END_STEP_TEXT = (
    "At the beginning of your end step, if there is no monarch, "
    "target opponent becomes the monarch."
)
_MBAKU_ATTACK_TEXT = (
    "Whenever a creature attacks one of your opponents, if that player is "
    "the monarch, that creature gets +1/+1 and gains trample until end of turn."
)
_MISTER_FANTASTIC_TEXT = (
    "{R}{G}{W}{U}, {T}: Copy target triggered ability you control twice. "
    "You may choose new targets for the copies."
)
_MOLECULE_MAN_TEXT = (
    "Nonland cards in your hand have miracle {0}. (You may cast a card for "
    "its miracle cost when you draw it if it's the first card you drew this turn.)"
)
_MOONSTONE_TEXT = (
    "Whenever you discard a card, you may exile that card from your graveyard. "
    "If you do, until the end of your next turn, you may play that card."
)
_NYAMI_TEXT = (
    "Whenever this Vehicle deals combat damage to a player, look at the top "
    "card of your library. If it's a permanent card, you may put it onto the "
    "battlefield. If you don't put it onto the battlefield, put it into your hand."
)

_PRESERVE = frozenset({'event_condition'})

_MBAKU_HANDLER = build_face_handler(
    "M'Baku, Jabari Chieftain",
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='step.end',
            template_id='p2-sa-25-mbaku-end-step-monarch-v1',
            effects=({"op": 'p2_sa_25_mbaku_end_step_monarch', _MARKER_FIELD: 1},),
            capability_deps=MBAKU_END_STEP_CAPS,
            mechanics=('intervening-if', 'monarch', 'cr-726-monarch'),
            reason="M'Baku, Jabari Chieftain requires an end-step intervening-if trigger that makes target opponent the monarch when there is no monarch.",
            exact_text=_MBAKU_END_STEP_TEXT,
            node_id='front:n1',
            preserve_fields=_PRESERVE,
        ),
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='creature.attacks',
            template_id='p2-sa-25-mbaku-attack-monarch-pump-v1',
            effects=({"op": 'p2_sa_25_mbaku_attack_monarch_pump', _MARKER_FIELD: 1},),
            capability_deps=MBAKU_ATTACK_MONARCH_CAPS,
            mechanics=('intervening-if', 'monarch', 'combat-pump-trample'),
            reason="M'Baku, Jabari Chieftain requires an attack trigger granting +1/+1 and trample until end of turn when a creature attacks an opponent who is the monarch.",
            exact_text=_MBAKU_ATTACK_TEXT,
            node_id='front:n2',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_25",
    require_siblings_exact=False,
    require_all_specs_matched=False,
    required_capabilities=MBAKU_ALL_CAPS,
)

_MISTER_FANTASTIC_HANDLER = build_face_handler(
    'Mister Fantastic',
    (
        NodeWireSpec(
            kind='activated_ability',
            active_zone='battlefield',
            event=None,
            template_id='p2-sa-25-mister-fantastic-copy-twice-v1',
            effects=({"op": 'p2_sa_25_mister_fantastic_copy_twice', _MARKER_FIELD: 1},),
            capability_deps=MISTER_FANTASTIC_CAPS,
            mechanics=('copy-triggered-ability', 'retarget-copies', 'cr-707-10-copying-stack'),
            reason='Mister Fantastic requires an activated ability that copies target triggered ability you control twice with optional new targets.',
            exact_text=_MISTER_FANTASTIC_TEXT,
            node_id='front:n3',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_25",
    require_siblings_exact=False,
    required_capabilities=MISTER_FANTASTIC_CAPS,
)

_MOLECULE_MAN_HANDLER = build_face_handler(
    'Molecule Man',
    (
        NodeWireSpec(
            kind='static_ability',
            active_zone='battlefield',
            event=None,
            template_id='p2-sa-25-molecule-man-miracle-zero-v1',
            effects=({"op": 'p2_sa_25_molecule_man_miracle_zero', _MARKER_FIELD: 1},),
            capability_deps=MOLECULE_MAN_CAPS,
            mechanics=('static-hand-grant', 'miracle-zero', 'cr-702-94-miracle'),
            reason="Molecule Man requires a static ability granting miracle {0} to nonland cards in its controller's hand.",
            exact_text=_MOLECULE_MAN_TEXT,
            node_id='front:n1',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_25",
    require_siblings_exact=False,
    required_capabilities=MOLECULE_MAN_CAPS,
)

_MOONSTONE_HANDLER = build_face_handler(
    'Moonstone, Harsh Mistress',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='player.discard',
            template_id='p2-sa-25-moonstone-discard-impulse-v1',
            effects=({"op": 'p2_sa_25_moonstone_discard_impulse', _MARKER_FIELD: 1},),
            capability_deps=MOONSTONE_CAPS,
            mechanics=('discard-trigger', 'exile-from-graveyard', 'impulse-play-next-turn'),
            reason="Moonstone, Harsh Mistress requires a discard trigger that may exile the discarded card from the graveyard and grant play permission until the end of the controller's next turn.",
            exact_text=_MOONSTONE_TEXT,
            node_id='front:n2',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_25",
    require_siblings_exact=False,
    required_capabilities=MOONSTONE_CAPS,
)

_NYAMI_MOTHER_SHIP_HANDLER = build_face_handler(
    "N'Yami-Class Mother Ship",
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='combat_damage.player',
            template_id='p2-sa-25-nyami-combat-look-top-v1',
            effects=({"op": 'p2_sa_25_nyami_combat_look_top', _MARKER_FIELD: 1},),
            capability_deps=NYAMI_MOTHER_SHIP_CAPS,
            mechanics=('combat-damage-trigger', 'look-top-card', 'permanent-to-bf-or-hand'),
            reason="N'Yami-Class Mother Ship requires a combat-damage-to-player trigger that looks at the top card and optionally puts a permanent card onto the battlefield, otherwise into the controller's hand.",
            exact_text=_NYAMI_TEXT,
            node_id='front:n2',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_25",
    require_siblings_exact=False,
    required_capabilities=NYAMI_MOTHER_SHIP_CAPS,
)

compile_mbaku_faces = _MBAKU_HANDLER.compile_fn
compile_mister_fantastic_faces = _MISTER_FANTASTIC_HANDLER.compile_fn
compile_molecule_man_faces = _MOLECULE_MAN_HANDLER.compile_fn
compile_moonstone_faces = _MOONSTONE_HANDLER.compile_fn
compile_nyami_mother_ship_faces = _NYAMI_MOTHER_SHIP_HANDLER.compile_fn

P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    _MBAKU_HANDLER,
    _MISTER_FANTASTIC_HANDLER,
    _MOLECULE_MAN_HANDLER,
    _MOONSTONE_HANDLER,
    _NYAMI_MOTHER_SHIP_HANDLER,
)
