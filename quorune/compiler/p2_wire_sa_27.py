"""P2 face-handler wiring for Stage A ``sa-27`` (6 newest Commander precon cards).

Preserves every already-exact node and card untouched:
- Puppet Master, String Puller (front:n2 residual wired; front:n1 attack/goad preserved)
- Recurring Insight (already 100% exact in oracle_ir; NO handler registered)
- Rescue, Pepper Potts (front:n3 residual wired; front:n1:flash and front:n2 Flying preserved)
- Scarlet Witch, Chaotic Avenger (front:n2 residual wired; front:n1 Flying preserved)
- Shang-Chi and the Ten Rings (front:n2 and front:n3 residuals wired; front:n1 First strike preserved)
- She-Hulk, Wallbreaker (front:n3 residual wired; front:n1 Trample and front:n2 grant preserved)"""

from __future__ import annotations

from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler

PUPPET_MASTER_CAPABILITY = (
    "trigger.combat_damage_opponent.one_or_more_goaded_create_treasure"
)
RESCUE_PEPPER_POTTS_CAPABILITY = (
    "trigger.etb.bounce_up_to_one_other_artifact_or_creature_counter_if_artifact"
)
SCARLET_WITCH_CAPABILITY = (
    "trigger.combat_damage_player.exile_top_two_face_down_cast_hero_or_noncreature_free"
)
SHANG_CHI_DRAW_COUNTER_CAPABILITY = "trigger.draw.put_plus1_counter_on_self"
SHANG_CHI_TENTH_COUNTER_CAPABILITY = "trigger.tenth_plus1_counter.draw_five_gain_five"
SHE_HULK_BLOCKED_CAPABILITY = (
    "trigger.hero_becomes_blocked.plus1_counters_per_blocker"
)
PUPPET_MASTER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            PUPPET_MASTER_CAPABILITY,
            "combat.goad.fixed_instruction",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
RESCUE_PEPPER_POTTS_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            RESCUE_PEPPER_POTTS_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
SCARLET_WITCH_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SCARLET_WITCH_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "zone.exile.linked_library_face_down",
        }
    )
)
SHANG_CHI_DRAW_COUNTER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SHANG_CHI_DRAW_COUNTER_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
SHANG_CHI_TENTH_COUNTER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SHANG_CHI_TENTH_COUNTER_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
SHANG_CHI_ALL_CAPS: tuple[str, ...] = tuple(
    sorted(set(SHANG_CHI_DRAW_COUNTER_CAPS) | set(SHANG_CHI_TENTH_COUNTER_CAPS))
)
SHE_HULK_BLOCKED_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SHE_HULK_BLOCKED_CAPABILITY,
            "combat.damage.assignment.trample",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
_MARKER_FIELD = "p2_sa_27_version"
_PUPPET_MASTER_TEXT = (
    "Whenever one or more goaded creatures deal combat damage to one of your "
    "opponents, create a Treasure token."
)
_RESCUE_TEXT = (
    "When Rescue enters, return up to one other target artifact or creature you "
    "control to its owner's hand. If it was an artifact, put a +1/+1 counter on Rescue."
)
_SCARLET_WITCH_TEXT = (
    "Whenever Scarlet Witch deals combat damage to a player, look at the top two "
    "cards of your library, then exile them face down. Then you may cast a Hero or "
    "noncreature spell from among cards exiled with Scarlet Witch without paying its mana cost."
)
_SHANG_CHI_DRAW_TEXT = (
    "Whenever you draw a card, put a +1/+1 counter on Shang-Chi."
)
_SHANG_CHI_TENTH_TEXT = (
    "When the tenth +1/+1 counter is put on Shang-Chi, you draw five cards and gain 5 life."
)
_SHE_HULK_TEXT = (
    "Whenever a Hero you control becomes blocked, put a +1/+1 counter on that Hero "
    "for each creature blocking it."
)

_PRESERVE = frozenset({'event_condition'})

_PUPPET_MASTER_HANDLER = build_face_handler(
    'Puppet Master, String Puller',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='combat_damage.opponent.goaded_batch',
            template_id='p2-sa-27-puppet-master-goaded-treasure-v1',
            effects=({"op": 'p2_sa_27_puppet_master_goaded_treasure', _MARKER_FIELD: 1},),
            capability_deps=PUPPET_MASTER_CAPS,
            mechanics=('batch-combat-damage-trigger', 'goad', 'treasure-token'),
            reason='Puppet Master, String Puller requires a batch combat-damage trigger creating a Treasure token when one or more goaded creatures deal combat damage to an opponent.',
            exact_text=_PUPPET_MASTER_TEXT,
            node_id='front:n2',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_27",
    require_siblings_exact=False,
    required_capabilities=PUPPET_MASTER_CAPS,
)

_RESCUE_PEPPER_POTTS_HANDLER = build_face_handler(
    'Rescue, Pepper Potts',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='permanent.enter.self',
            template_id='p2-sa-27-rescue-etb-bounce-counter-v1',
            effects=({"op": 'p2_sa_27_rescue_etb_bounce_counter', _MARKER_FIELD: 1},),
            capability_deps=RESCUE_PEPPER_POTTS_CAPS,
            mechanics=('etb-trigger', 'up-to-one-target', 'bounce-and-conditional-counter'),
            reason="Rescue, Pepper Potts requires an ETB trigger returning up to one other target artifact or creature you control to its owner's hand, adding a +1/+1 counter if it was an artifact.",
            exact_text=_RESCUE_TEXT,
            node_id='front:n3',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_27",
    require_siblings_exact=False,
    required_capabilities=RESCUE_PEPPER_POTTS_CAPS,
)

_SCARLET_WITCH_HANDLER = build_face_handler(
    'Scarlet Witch, Chaotic Avenger',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='damage.dealt.self',
            template_id='p2-sa-27-scarlet-witch-exile-free-cast-v1',
            effects=({"op": 'p2_sa_27_scarlet_witch_exile_free_cast', _MARKER_FIELD: 1},),
            capability_deps=SCARLET_WITCH_CAPS,
            mechanics=('combat-damage-trigger', 'linked-face-down-exile', 'free-cast'),
            reason='Scarlet Witch, Chaotic Avenger requires a combat-damage trigger that exiles the top two cards face down and allows casting a Hero or noncreature spell from among linked exiled cards without paying its mana cost.',
            exact_text=_SCARLET_WITCH_TEXT,
            node_id='front:n2',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_27",
    require_siblings_exact=False,
    required_capabilities=SCARLET_WITCH_CAPS,
)

_SHANG_CHI_HANDLER = build_face_handler(
    'Shang-Chi and the Ten Rings',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='card.drawn',
            template_id='p2-sa-27-shang-chi-draw-counter-v1',
            effects=({"op": 'p2_sa_27_shang_chi_draw_counter', _MARKER_FIELD: 1},),
            capability_deps=SHANG_CHI_DRAW_COUNTER_CAPS,
            mechanics=('card-draw-trigger', 'plus1-counter-self'),
            reason='Shang-Chi and the Ten Rings requires a draw trigger that puts a +1/+1 counter on itself whenever its controller draws a card.',
            exact_text=_SHANG_CHI_DRAW_TEXT,
            node_id='front:n2',
            preserve_fields=_PRESERVE,
        ),
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='counter.tenth_plus1_added',
            template_id='p2-sa-27-shang-chi-tenth-counter-v1',
            effects=({"op": 'p2_sa_27_shang_chi_tenth_counter', _MARKER_FIELD: 1},),
            capability_deps=SHANG_CHI_TENTH_COUNTER_CAPS,
            mechanics=('counter-threshold-trigger', 'draw-five', 'gain-five-life'),
            reason='Shang-Chi and the Ten Rings requires a trigger when the tenth +1/+1 counter is put on it to draw five cards and gain 5 life.',
            exact_text=_SHANG_CHI_TENTH_TEXT,
            node_id='front:n3',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_27",
    require_siblings_exact=False,
    require_all_specs_matched=False,
    required_capabilities=SHANG_CHI_ALL_CAPS,
)

_SHE_HULK_HANDLER = build_face_handler(
    'She-Hulk, Wallbreaker',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='creature.becomes_blocked.hero',
            template_id='p2-sa-27-she-hulk-hero-blocked-counters-v1',
            effects=({"op": 'p2_sa_27_she_hulk_hero_blocked_counters', _MARKER_FIELD: 1},),
            capability_deps=SHE_HULK_BLOCKED_CAPS,
            mechanics=('becomes-blocked-trigger', 'hero-tribal', 'counters-per-blocker'),
            reason='She-Hulk, Wallbreaker requires a trigger whenever a Hero you control becomes blocked to put a +1/+1 counter on that Hero for each blocking creature.',
            exact_text=_SHE_HULK_TEXT,
            node_id='front:n3',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_27",
    require_siblings_exact=False,
    required_capabilities=SHE_HULK_BLOCKED_CAPS,
)

compile_puppet_master_faces = _PUPPET_MASTER_HANDLER.compile_fn
compile_rescue_pepper_potts_faces = _RESCUE_PEPPER_POTTS_HANDLER.compile_fn
compile_scarlet_witch_faces = _SCARLET_WITCH_HANDLER.compile_fn
compile_shang_chi_faces = _SHANG_CHI_HANDLER.compile_fn
compile_she_hulk_faces = _SHE_HULK_HANDLER.compile_fn

P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    _PUPPET_MASTER_HANDLER,
    _RESCUE_PEPPER_POTTS_HANDLER,
    _SCARLET_WITCH_HANDLER,
    _SHANG_CHI_HANDLER,
    _SHE_HULK_HANDLER,
)
