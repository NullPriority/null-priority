"""P2 face-handler wiring for Stage A ``sa-30`` (6 newest Commander precon cards).

Preserves every already-exact node untouched:
- ``W'Kabi, Shield of the Nation`` (``front:n2`` wired; ``front:n1`` Vigilance preserved)
- ``War Machine, Avenging Arsenal`` (``front:n2`` wired; ``front:n1`` Flying preserved)
- ``West Coast Expansion`` (``front:n1`` wired)
- ``Willie Lumpkin, Postman`` (``front:n2`` wired; ``front:n1`` unblockable preserved)
- ``Conspicuous Snoop`` (``front:n3`` wired; ``front:n1`` reveal top and ``front:n2`` cast Goblin preserved)
- ``Den of the Bugbear`` (``front:n3`` wired; ``front:n1`` enters-tapped and ``front:n2`` ``{T}: Add {R}`` preserved)"""

from __future__ import annotations

from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler

WKABI_CAPABILITY = "trigger.attack_with_commander.artifact_mv4_rhino_token"
WAR_MACHINE_CAPABILITY = "trigger.attack.modified_creatures_gain_double_strike"
WEST_COAST_EXPANSION_CAPABILITY = "spell.draw_x.if_x_ge_5_free_cast_hero_from_hand"
WILLIE_LUMPKIN_CAPABILITY = (
    "trigger.combat_damage_opponent.draw_and_may_draw_for_attack_lock"
)
CONSPICUOUS_SNOOP_CAPABILITY = (
    "static.library_top_goblin_grants_activated_abilities"
)
DEN_OF_THE_BUGBEAR_CAPABILITY = (
    "activated.animate_land_goblin_attack_token_tapped_attacking"
)
WKABI_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            WKABI_CAPABILITY,
            "combat.damage.assignment.trample",
            "format.commander.designated_construction",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
WAR_MACHINE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            WAR_MACHINE_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
WEST_COAST_EXPANSION_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            WEST_COAST_EXPANSION_CAPABILITY,
            "casting.alternative_cost.conditional_zero_mana",
        }
    )
)
WILLIE_LUMPKIN_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            WILLIE_LUMPKIN_CAPABILITY,
            "actions.restriction.static_player",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
CONSPICUOUS_SNOOP_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            CONSPICUOUS_SNOOP_CAPABILITY,
            "static.library_top.cast_power4_creature_haste_eot",
        }
    )
)
DEN_OF_THE_BUGBEAR_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            DEN_OF_THE_BUGBEAR_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
_MARKER_FIELD = "p2_sa_30_version"
_WKABI_TEXT = (
    "Whenever you attack with your commander, if you control an artifact with "
    "mana value 4 or greater, create a 4/4 green Rhino creature token with trample."
)
_WAR_MACHINE_TEXT = (
    "Whenever War Machine attacks, attacking modified creatures you control gain "
    "double strike until end of turn. (Equipment, Auras you control, and counters "
    "are modifications.)"
)
_WEST_COAST_EXPANSION_TEXT = (
    "Draw X cards. If X is 5 or more, you may cast a Hero spell from your hand "
    "without paying its mana cost."
)
_WILLIE_LUMPKIN_TEXT = (
    "Whenever Willie Lumpkin deals combat damage to an opponent, you draw a card "
    "and that player may draw a card. If they do, that player can't attack you or "
    "permanents you control during their next turn."
)
_CONSPICUOUS_SNOOP_TEXT = (
    "As long as the top card of your library is a Goblin card, this creature has "
    "all activated abilities of that card."
)
_DEN_OF_THE_BUGBEAR_TEXT = (
    '{3}{R}: Until end of turn, this land becomes a 3/2 red Goblin creature with '
    '"Whenever this creature attacks, create a 1/1 red Goblin creature token that\'s '
    'tapped and attacking." It\'s still a land.'
)

_PRESERVE = frozenset({'event_condition'})

_WKABI_HANDLER = build_face_handler(
    "W'Kabi, Shield of the Nation",
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='creature.attacks',
            template_id='p2-sa-30-wkabi-commander-rhino-v1',
            effects=({"op": 'p2_sa_30_wkabi_commander_rhino', _MARKER_FIELD: 1},),
            capability_deps=WKABI_CAPS,
            mechanics=('intervening-if', 'commander-attack', 'token-trample'),
            reason="W'Kabi, Shield of the Nation requires an intervening-if commander attack trigger checking for an artifact with mana value 4 or greater and creating a 4/4 green Rhino creature token with trample.",
            exact_text=_WKABI_TEXT,
            node_id='front:n2',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_30",
    require_siblings_exact=False,
    required_capabilities=WKABI_CAPS,
)

_WAR_MACHINE_HANDLER = build_face_handler(
    'War Machine, Avenging Arsenal',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='creature.attacks',
            template_id='p2-sa-30-war-machine-modified-double-strike-v1',
            effects=({"op": 'p2_sa_30_war_machine_modified_double_strike', _MARKER_FIELD: 1},),
            capability_deps=WAR_MACHINE_CAPS,
            mechanics=('attack-trigger', 'modified-creatures', 'grant-double-strike'),
            reason='War Machine, Avenging Arsenal requires an attack trigger granting double strike until end of turn to attacking modified creatures you control.',
            exact_text=_WAR_MACHINE_TEXT,
            node_id='front:n2',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_30",
    require_siblings_exact=False,
    required_capabilities=WAR_MACHINE_CAPS,
)

_WEST_COAST_EXPANSION_HANDLER = build_face_handler(
    'West Coast Expansion',
    (
        NodeWireSpec(
            kind='spell_ability',
            active_zone='stack',
            event='resolve',
            template_id='p2-sa-30-west-coast-expansion-v1',
            effects=({"op": 'p2_sa_30_west_coast_expansion', _MARKER_FIELD: 1},),
            capability_deps=WEST_COAST_EXPANSION_CAPS,
            mechanics=('draw-x', 'conditional-free-cast', 'hero-subtype'),
            reason='West Coast Expansion requires a spell drawing X cards and conditionally allowing a Hero spell to be cast from hand without paying its mana cost when X >= 5.',
            exact_text=_WEST_COAST_EXPANSION_TEXT,
            node_id='front:n1',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_30",
    require_siblings_exact=False,
    required_capabilities=WEST_COAST_EXPANSION_CAPS,
)

_WILLIE_LUMPKIN_HANDLER = build_face_handler(
    'Willie Lumpkin, Postman',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='damage.dealt.self',
            template_id='p2-sa-30-willie-lumpkin-draw-lock-v1',
            effects=({"op": 'p2_sa_30_willie_lumpkin_draw_lock', _MARKER_FIELD: 1},),
            capability_deps=WILLIE_LUMPKIN_CAPS,
            mechanics=('combat-damage-trigger', 'optional-opponent-draw', 'attack-restriction'),
            reason='Willie Lumpkin, Postman requires a combat-damage-to-opponent trigger that draws a card, offers the damaged player a draw, and locks them from attacking you or your permanents during their next turn if they draw.',
            exact_text=_WILLIE_LUMPKIN_TEXT,
            node_id='front:n2',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_30",
    require_siblings_exact=False,
    required_capabilities=WILLIE_LUMPKIN_CAPS,
)

_CONSPICUOUS_SNOOP_HANDLER = build_face_handler(
    'Conspicuous Snoop',
    (
        NodeWireSpec(
            kind='static_ability',
            active_zone='battlefield',
            event='continuous',
            template_id='p2-sa-30-conspicuous-snoop-grant-activated-v1',
            effects=({"op": 'p2_sa_30_conspicuous_snoop_grant_activated', _MARKER_FIELD: 1},),
            capability_deps=CONSPICUOUS_SNOOP_CAPS,
            mechanics=('static-library-top', 'grant-activated-abilities', 'cr-613-1f'),
            reason="Conspicuous Snoop requires a continuous static ability granting all activated abilities of a Goblin card on top of its controller's library.",
            exact_text=_CONSPICUOUS_SNOOP_TEXT,
            node_id='front:n3',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_30",
    require_siblings_exact=False,
    required_capabilities=CONSPICUOUS_SNOOP_CAPS,
)

_DEN_OF_THE_BUGBEAR_HANDLER = build_face_handler(
    'Den of the Bugbear',
    (
        NodeWireSpec(
            kind='activated_ability',
            active_zone='battlefield',
            event='activate',
            template_id='p2-sa-30-den-of-the-bugbear-animate-v1',
            effects=({"op": 'p2_sa_30_den_of_the_bugbear_animate', _MARKER_FIELD: 1},),
            capability_deps=DEN_OF_THE_BUGBEAR_CAPS,
            mechanics=('animate-land', 'grant-attack-trigger', 'token-tapped-attacking'),
            reason='Den of the Bugbear requires an activated animation ability turning it into a 3/2 red Goblin creature (still a land) with a stacking attack trigger that creates a 1/1 red Goblin token tapped and attacking.',
            exact_text=_DEN_OF_THE_BUGBEAR_TEXT,
            node_id='front:n3',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_30",
    require_siblings_exact=False,
    required_capabilities=DEN_OF_THE_BUGBEAR_CAPS,
)

compile_wkabi_faces = _WKABI_HANDLER.compile_fn
compile_war_machine_faces = _WAR_MACHINE_HANDLER.compile_fn
compile_west_coast_expansion_faces = _WEST_COAST_EXPANSION_HANDLER.compile_fn
compile_willie_lumpkin_faces = _WILLIE_LUMPKIN_HANDLER.compile_fn
compile_conspicuous_snoop_faces = _CONSPICUOUS_SNOOP_HANDLER.compile_fn
compile_den_of_the_bugbear_faces = _DEN_OF_THE_BUGBEAR_HANDLER.compile_fn

P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    _WKABI_HANDLER,
    _WAR_MACHINE_HANDLER,
    _WEST_COAST_EXPANSION_HANDLER,
    _WILLIE_LUMPKIN_HANDLER,
    _CONSPICUOUS_SNOOP_HANDLER,
    _DEN_OF_THE_BUGBEAR_HANDLER,
)
