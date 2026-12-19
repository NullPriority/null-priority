"""P2 face-handler wiring for Stage A ``sa-23`` (newest Commander precon cards).

Covers all 6 residual cards in ``quorune/rules/p2_sa_23.py``:
- Invisible Woman (front:n2; front:n1 beginning-of-combat token already exact and preserved)
- Iron Man, Armored Avenger (front:n3; front:n1 Flying and front:n2 draw counter already exact and preserved)
- Iron Monger, Sadistic Tycoon (front:n2; front:n1 Flying already exact and preserved)
- Jocasta, Automaton Avenger (front:n2, front:n3; front:n1 Flying already exact and preserved)
- Kang Prime (front:n2; front:n1 Flying already exact and preserved)
- Killmonger, Ruthless Usurper (front:n2, front:n3; front:n1 Trample already exact and preserved)"""

from __future__ import annotations

from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler

INVISIBLE_WOMAN_CAPABILITY = "trigger.attack.optional_pay_rgwu_reflexive_pump_unblockable"
IRON_MAN_CAPABILITY = "trigger.attack.other_attacking_modified_creatures_gain_flying"
IRON_MONGER_CAPABILITY = "trigger.connive.controlled_creature_counters_each_villain"
JOCASTA_DAMAGE_CAPABILITY = "trigger.combat_damage.commander_self_counter"
JOCASTA_ATTACK_CAPABILITY = "trigger.attack.commander_graveyard_return_tapped_attacking"
KANG_PRIME_CAPABILITY = "trigger.enter_or_attack.exile_until_nonland_suspend_two"
KILLMONGER_ATTACK_CAPABILITY = "trigger.attack.self_power_per_defending_artifact"
KILLMONGER_DAMAGE_CAPABILITY = "trigger.combat_damage.player_sacrifice_artifact_treasure"
INVISIBLE_WOMAN_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            INVISIBLE_WOMAN_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
IRON_MAN_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            IRON_MAN_CAPABILITY,
            "combat.block.flying",
            "trigger.event.normalized_self_attack",
            "trigger.placement.apnap",
        }
    )
)
IRON_MONGER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            IRON_MONGER_CAPABILITY,
            "counter.producer.fixed_effect",
            "hand.connive.fixed_count",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
JOCASTA_DAMAGE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            JOCASTA_DAMAGE_CAPABILITY,
            "counter.producer.fixed_effect",
            "state_query.commander.permanent_designation",
            "trigger.event.normalized_damage",
            "trigger.placement.apnap",
        }
    )
)
JOCASTA_ATTACK_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            JOCASTA_ATTACK_CAPABILITY,
            "state_query.commander.permanent_designation",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "zone.reanimate.fixed_target",
        }
    )
)
JOCASTA_ALL_CAPS: tuple[str, ...] = tuple(sorted({*JOCASTA_DAMAGE_CAPS, *JOCASTA_ATTACK_CAPS}))
KANG_PRIME_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            KANG_PRIME_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
KILLMONGER_ATTACK_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            KILLMONGER_ATTACK_CAPABILITY,
            "trigger.event.normalized_self_attack",
            "trigger.placement.apnap",
        }
    )
)
KILLMONGER_DAMAGE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            KILLMONGER_DAMAGE_CAPABILITY,
            "choice.affected_player.fixed_sacrifice",
            "trigger.event.normalized_damage",
            "trigger.placement.apnap",
        }
    )
)
KILLMONGER_ALL_CAPS: tuple[str, ...] = tuple(
    sorted({*KILLMONGER_ATTACK_CAPS, *KILLMONGER_DAMAGE_CAPS})
)
_MARKER_FIELD = "p2_sa_23_version"
_INVISIBLE_WOMAN_TEXT = (
    "Whenever you attack, you may pay {R}{G}{W}{U}. When you do, target creature gets "
    "+1/+0 until end of turn for each creature you control and can't be blocked this turn."
)
_IRON_MAN_TEXT = (
    "Whenever Iron Man attacks, other attacking modified creatures gain flying until "
    "end of turn. (Equipment, Auras you control, and counters are modifications.)"
)
_IRON_MONGER_TEXT = (
    "Whenever a creature you control connives, put a +1/+1 counter on each Villain you control."
)
_JOCASTA_DAMAGE_TEXT = (
    "Whenever your commander deals combat damage to a player, put a +1/+1 counter on Jocasta."
)
_JOCASTA_ATTACK_TEXT = (
    "Whenever you attack with your commander, if this card is in your graveyard, "
    "you may return it to the battlefield tapped and attacking."
)
_KANG_PRIME_TEXT = (
    "Whenever Kang Prime enters or attacks, exile cards from the top of your library "
    "until you exile a nonland card. Put two time counters on that card. If it doesn't "
    "have suspend, it gains suspend. (At the beginning of your upkeep, remove a time "
    "counter. When the last is removed, you may cast it without paying its mana cost. "
    "If it's a creature, it has haste.)"
)
_KILLMONGER_ATTACK_TEXT = (
    "Whenever Killmonger attacks, he gets +1/+0 until end of turn for each artifact "
    "defending player controls."
)
_KILLMONGER_DAMAGE_TEXT = (
    "Whenever Killmonger deals combat damage to a player, that player sacrifices an "
    "artifact of their choice and you create a Treasure token."
)

_PRESERVE = frozenset({'cost', 'event_condition', 'target_schema'})

_INVISIBLE_WOMAN_HANDLER = build_face_handler(
    'Invisible Woman',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='creature.attacks',
            template_id='p2-sa-23-invisible-woman-attack-v1',
            effects=({"op": 'p2_sa_23_invisible_woman_attack', _MARKER_FIELD: 1},),
            capability_deps=INVISIBLE_WOMAN_CAPS,
            mechanics=('p2-sa-23-invisible-woman-reflexive-pump-unblockable', 'cr-509-1b-cant-be-blocked', 'cr-603-12-reflexive-triggered-ability', 'cr-611-2c-locked-value'),
            reason='Invisible Woman requires an optional {R}{G}{W}{U} attack payment with a reflexive trigger granting +X/+0 and unblockable until end of turn.',
            exact_text=_INVISIBLE_WOMAN_TEXT,
            node_index=1,
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_23",
    expected_node_count=2,
    require_siblings_exact=True,
    required_capabilities=INVISIBLE_WOMAN_CAPS,
)

_IRON_MAN_ARMORED_AVENGER_HANDLER = build_face_handler(
    'Iron Man, Armored Avenger',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='creature.attacks',
            template_id='p2-sa-23-iron-man-attack-v1',
            effects=({"op": 'p2_sa_23_iron_man_attack', _MARKER_FIELD: 1},),
            capability_deps=IRON_MAN_CAPS,
            mechanics=('p2-sa-23-iron-man-modified-flying', 'cr-700-9-modified', 'cr-702-9-flying'),
            reason='Iron Man, Armored Avenger requires granting flying until end of turn to other attacking modified creatures whenever he attacks.',
            exact_text=_IRON_MAN_TEXT,
            node_index=2,
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_23",
    expected_node_count=3,
    require_siblings_exact=True,
    required_capabilities=IRON_MAN_CAPS,
)

_IRON_MONGER_SADISTIC_TYCOON_HANDLER = build_face_handler(
    'Iron Monger, Sadistic Tycoon',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='creature.connives',
            template_id='p2-sa-23-iron-monger-connive-v1',
            effects=({"op": 'p2_sa_23_iron_monger_connive', _MARKER_FIELD: 1},),
            capability_deps=IRON_MONGER_CAPS,
            mechanics=('p2-sa-23-iron-monger-connive-villain-counters', 'cr-122-1a-plus-one-counter', 'cr-701-50-connive'),
            reason='Iron Monger, Sadistic Tycoon requires putting a +1/+1 counter on each Villain you control whenever a creature you control connives.',
            exact_text=_IRON_MONGER_TEXT,
            node_index=1,
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_23",
    expected_node_count=2,
    require_siblings_exact=True,
    required_capabilities=IRON_MONGER_CAPS,
)

_JOCASTA_AUTOMATON_AVENGER_HANDLER = build_face_handler(
    'Jocasta, Automaton Avenger',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='damage.dealt.commander',
            template_id='p2-sa-23-jocasta-commander-damage-v1',
            effects=({"op": 'p2_sa_23_jocasta_commander_damage', _MARKER_FIELD: 1},),
            capability_deps=JOCASTA_DAMAGE_CAPS,
            mechanics=('p2-sa-23-jocasta-commander-combat-damage-counter', 'cr-120-2-damage', 'cr-903-3-commander'),
            reason='Jocasta, Automaton Avenger requires putting a +1/+1 counter on Jocasta whenever your commander deals combat damage to a player.',
            exact_text=_JOCASTA_DAMAGE_TEXT,
            node_index=1,
            preserve_fields=_PRESERVE,
        ),
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='graveyard',
            event='commander.attacks',
            template_id='p2-sa-23-jocasta-commander-attack-v1',
            effects=({"op": 'p2_sa_23_jocasta_commander_attack', _MARKER_FIELD: 1},),
            capability_deps=JOCASTA_ATTACK_CAPS,
            mechanics=('p2-sa-23-jocasta-graveyard-return-tapped-attacking', 'cr-508-4-put-onto-battlefield-attacking', 'cr-603-4-intervening-if', 'cr-903-3-commander'),
            reason='Jocasta, Automaton Avenger requires an intervening-if graveyard trigger to optionally return tapped and attacking when you attack with your commander.',
            exact_text=_JOCASTA_ATTACK_TEXT,
            node_index=2,
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_23",
    expected_node_count=3,
    require_siblings_exact=True,
    required_capabilities=JOCASTA_ALL_CAPS,
)

_KANG_PRIME_HANDLER = build_face_handler(
    'Kang Prime',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='permanent.enter_or_attack',
            template_id='p2-sa-23-kang-prime-suspend-v1',
            effects=({"op": 'p2_sa_23_kang_prime_trigger', _MARKER_FIELD: 1},),
            capability_deps=KANG_PRIME_CAPS,
            mechanics=('p2-sa-23-kang-prime-exile-nonland-suspend', 'cr-406-2-exile', 'cr-702-62a-suspend'),
            reason="Kang Prime requires exiling cards from the top of your library until a nonland card is exiled, placing two time counters on it, and granting suspend if it doesn't already have suspend.",
            exact_text=_KANG_PRIME_TEXT,
            node_index=1,
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_23",
    expected_node_count=2,
    require_siblings_exact=True,
    required_capabilities=KANG_PRIME_CAPS,
)

_KILLMONGER_RUTHLESS_USURPER_HANDLER = build_face_handler(
    'Killmonger, Ruthless Usurper',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='creature.attacks',
            template_id='p2-sa-23-killmonger-attack-v1',
            effects=({"op": 'p2_sa_23_killmonger_attack', _MARKER_FIELD: 1},),
            capability_deps=KILLMONGER_ATTACK_CAPS,
            mechanics=('p2-sa-23-killmonger-attack-pump-defending-artifacts', 'cr-508-5-defending-player', 'cr-611-2c-locked-value'),
            reason='Killmonger, Ruthless Usurper requires granting +1/+0 until end of turn for each artifact defending player controls when he attacks.',
            exact_text=_KILLMONGER_ATTACK_TEXT,
            node_index=1,
            preserve_fields=_PRESERVE,
        ),
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='damage.dealt.self',
            template_id='p2-sa-23-killmonger-combat-damage-v1',
            effects=({"op": 'p2_sa_23_killmonger_combat_damage', _MARKER_FIELD: 1},),
            capability_deps=KILLMONGER_DAMAGE_CAPS,
            mechanics=('p2-sa-23-killmonger-sac-artifact-treasure', 'cr-111-10a-treasure-token', 'cr-701-21a-sacrifice'),
            reason='Killmonger, Ruthless Usurper requires forcing the damaged player to sacrifice an artifact of their choice and creating a Treasure token.',
            exact_text=_KILLMONGER_DAMAGE_TEXT,
            node_index=2,
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_23",
    expected_node_count=3,
    require_siblings_exact=True,
    required_capabilities=KILLMONGER_ALL_CAPS,
)

compile_invisible_woman_faces = _INVISIBLE_WOMAN_HANDLER.compile_fn
compile_iron_man_armored_avenger_faces = _IRON_MAN_ARMORED_AVENGER_HANDLER.compile_fn
compile_iron_monger_sadistic_tycoon_faces = _IRON_MONGER_SADISTIC_TYCOON_HANDLER.compile_fn
compile_jocasta_automaton_avenger_faces = _JOCASTA_AUTOMATON_AVENGER_HANDLER.compile_fn
compile_kang_prime_faces = _KANG_PRIME_HANDLER.compile_fn
compile_killmonger_ruthless_usurper_faces = _KILLMONGER_RUTHLESS_USURPER_HANDLER.compile_fn

P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    _INVISIBLE_WOMAN_HANDLER,
    _IRON_MAN_ARMORED_AVENGER_HANDLER,
    _IRON_MONGER_SADISTIC_TYCOON_HANDLER,
    _JOCASTA_AUTOMATON_AVENGER_HANDLER,
    _KANG_PRIME_HANDLER,
    _KILLMONGER_RUTHLESS_USURPER_HANDLER,
)

__all__ = [
    "INVISIBLE_WOMAN_CAPABILITY",
    "INVISIBLE_WOMAN_CAPS",
    "IRON_MAN_CAPABILITY",
    "IRON_MAN_CAPS",
    "IRON_MONGER_CAPABILITY",
    "IRON_MONGER_CAPS",
    "JOCASTA_ALL_CAPS",
    "JOCASTA_ATTACK_CAPABILITY",
    "JOCASTA_ATTACK_CAPS",
    "JOCASTA_DAMAGE_CAPABILITY",
    "JOCASTA_DAMAGE_CAPS",
    "KANG_PRIME_CAPABILITY",
    "KANG_PRIME_CAPS",
    "KILLMONGER_ALL_CAPS",
    "KILLMONGER_ATTACK_CAPABILITY",
    "KILLMONGER_ATTACK_CAPS",
    "KILLMONGER_DAMAGE_CAPABILITY",
    "KILLMONGER_DAMAGE_CAPS",
    "P2_FACE_HANDLERS",
    "compile_invisible_woman_faces",
    "compile_iron_man_armored_avenger_faces",
    "compile_iron_monger_sadistic_tycoon_faces",
    "compile_jocasta_automaton_avenger_faces",
    "compile_kang_prime_faces",
    "compile_killmonger_ruthless_usurper_faces",
]
