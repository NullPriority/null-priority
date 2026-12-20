"""P2 face-handler wiring for Stage A ``sa-34`` (6 newest Commander precon cards).

Preserves every already-exact node and face untouched:
- Hateful Eidolon (``front:n2`` wired; ``front:n1`` Lifelink preserved)
- Herald of Amity (``front:n2`` wired; ``front:n1`` Flying and ``front:n3`` attack +X/+X preserved)
- Inspired Skypainter // Maestro's Gift (``Inspired Skypainter:n2`` wired;
  ``Inspired Skypainter:n1`` Flying and ``Maestro's Gift`` face preserved)
- Intermediate Chirography (``front:n4`` and ``front:n6`` wired; reminder, ``front:n2``,
  and Class level activations/scopes preserved)
- Killian, Decisive Mentor (``front:n1`` and ``front:n2`` wired)
- Leitmotif Composer (``front:n2`` and ``front:n3`` wired; ``front:n1`` combat damage draw preserved)"""

from __future__ import annotations

from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler

HATEFUL_EIDOLON_CAPABILITY = "trigger.dies.enchanted_creature_draw_per_controlled_aura"
HERALD_OF_AMITY_CAPABILITY = (
    "trigger.etb.exile_top_eight_may_cast_aura_free_rest_bottom_random"
)
INSPIRED_SKYPAINTER_CAPABILITY = "trigger.etb_and_token_combat_damage.become_prepared"
INTERMEDIATE_CHIROGRAPHY_L2_CAPABILITY = (
    "trigger.first_life_loss_each_turn.put_plus_one_counter_target_creature"
)
INTERMEDIATE_CHIROGRAPHY_L3_CAPABILITY = (
    "trigger.end_step.if_modified_creature_died_create_inkling"
)
KILLIAN_ETB_CAPABILITY = "trigger.enchantment_enters.tap_up_to_one_and_goad"
KILLIAN_ATTACK_CAPABILITY = "trigger.attack.enchanted_by_controlled_aura_draw_card"
LEITMOTIF_CAST_CAPABILITY = (
    "trigger.spell_cast.instant_or_sorcery_mv5_create_self_copy_token"
)
LEITMOTIF_UNBLOCKABLE_CAPABILITY = (
    "activated.creatures_named_self_cant_be_blocked_this_turn"
)
HATEFUL_EIDOLON_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            HATEFUL_EIDOLON_CAPABILITY,
            "attachment.aura.simple_object",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
            "zone.draw.library_to_hand",
        }
    )
)
HERALD_OF_AMITY_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            HERALD_OF_AMITY_CAPABILITY,
            "attachment.aura.simple_object",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
            "zone.impulse_access.declared_count",
        }
    )
)
INSPIRED_SKYPAINTER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            INSPIRED_SKYPAINTER_CAPABILITY,
            "card.preparation.fixed_entry_spell",
            "card.preparation.source_result",
            "trigger.event.normalized_damage",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        }
    )
)
INTERMEDIATE_CHIROGRAPHY_L2_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            INTERMEDIATE_CHIROGRAPHY_L2_CAPABILITY,
            "permanent.class.fixed_lifecycle",
            "trigger.event.normalized_life_loss",
            "trigger.placement.apnap",
        }
    )
)
INTERMEDIATE_CHIROGRAPHY_L3_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            INTERMEDIATE_CHIROGRAPHY_L3_CAPABILITY,
            "combat.block.flying",
            "permanent.class.fixed_lifecycle",
            "token.creation.fixed_definition",
            "trigger.placement.apnap",
        }
    )
)
INTERMEDIATE_CHIROGRAPHY_ALL_CAPS: tuple[str, ...] = tuple(
    sorted(set(INTERMEDIATE_CHIROGRAPHY_L2_CAPS) | set(INTERMEDIATE_CHIROGRAPHY_L3_CAPS))
)
KILLIAN_ETB_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            KILLIAN_ETB_CAPABILITY,
            "combat.goad.fixed_instruction",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        }
    )
)
KILLIAN_ATTACK_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            KILLIAN_ATTACK_CAPABILITY,
            "attachment.aura.simple_object",
            "trigger.placement.apnap",
            "zone.draw.library_to_hand",
        }
    )
)
KILLIAN_ALL_CAPS: tuple[str, ...] = tuple(
    sorted(set(KILLIAN_ETB_CAPS) | set(KILLIAN_ATTACK_CAPS))
)
LEITMOTIF_CAST_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            LEITMOTIF_CAST_CAPABILITY,
            "token.creation.fixed_copy",
            "trigger.event.normalized_spell_cast",
            "trigger.placement.apnap",
        }
    )
)
LEITMOTIF_UNBLOCKABLE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            LEITMOTIF_UNBLOCKABLE_CAPABILITY,
            "continuous.resolution.source_optional_unblockable",
        }
    )
)
LEITMOTIF_ALL_CAPS: tuple[str, ...] = tuple(
    sorted(set(LEITMOTIF_CAST_CAPS) | set(LEITMOTIF_UNBLOCKABLE_CAPS))
)
_MARKER_FIELD = "p2_sa_34_version"
_HATEFUL_EIDOLON_TEXT = (
    "Whenever an enchanted creature dies, draw a card for each Aura you "
    "controlled that was attached to it."
)
_HERALD_OF_AMITY_TEXT = (
    "When this creature enters, exile the top eight cards of your library. "
    "You may cast an Aura spell from among them without paying its mana cost. "
    "Then put the rest on the bottom of your library in a random order."
)
_INSPIRED_SKYPAINTER_TEXT = (
    "When this creature enters and whenever one or more creature tokens you "
    "control deal combat damage to a player, this creature becomes prepared. "
    "(While it's prepared, you may cast a copy of its spell. Doing so unprepares it.)"
)
_INTERMEDIATE_CHIROGRAPHY_L2_TEXT = (
    "Whenever you lose life for the first time each turn, put a +1/+1 counter "
    "on target creature you control."
)
_INTERMEDIATE_CHIROGRAPHY_L3_TEXT = (
    "At the beginning of each end step, if a modified creature died under your "
    "control this turn, create a 2/1 white and black Inkling creature token with "
    "flying. (Equipment, Auras you control, and counters are modifications.)"
)
_KILLIAN_ETB_TEXT = (
    "Whenever an enchantment you control enters, tap up to one target creature "
    "and goad it. (Until your next turn, that creature attacks each combat if "
    "able and attacks a player other than you if able.)"
)
_KILLIAN_ATTACK_TEXT = (
    "Whenever one or more creatures that are enchanted by an Aura you control "
    "attack, draw a card."
)
_LEITMOTIF_CAST_TEXT = (
    "Whenever you cast an instant or sorcery spell with mana value 5 or greater, "
    "create a token that's a copy of this creature."
)
_LEITMOTIF_UNBLOCKABLE_TEXT = (
    "{2}{U}: Creatures named Leitmotif Composer can't be blocked this turn."
)

_PRESERVE = frozenset({'event_condition'})

_HATEFUL_EIDOLON_HANDLER = build_face_handler(
    'Hateful Eidolon',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='creature.dies',
            template_id='p2-sa-34-hateful-eidolon-dies-draw-v1',
            effects=({"op": 'p2_sa_34_hateful_eidolon_dies_draw', _MARKER_FIELD: 1},),
            capability_deps=HATEFUL_EIDOLON_CAPS,
            mechanics=('dies-trigger', 'last-known-information', 'aura-count-draw'),
            reason='Hateful Eidolon requires a dies trigger that draws a card for each Aura you controlled attached to the dying enchanted creature using LKI.',
            exact_text=_HATEFUL_EIDOLON_TEXT,
            node_id='front:n2',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_34",
    require_siblings_exact=False,
    required_capabilities=HATEFUL_EIDOLON_CAPS,
)

_HERALD_OF_AMITY_HANDLER = build_face_handler(
    'Herald of Amity',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='card.enters_battlefield',
            template_id='p2-sa-34-herald-of-amity-etb-v1',
            effects=({"op": 'p2_sa_34_herald_of_amity_etb', _MARKER_FIELD: 1},),
            capability_deps=HERALD_OF_AMITY_CAPS,
            mechanics=('exile-top-n', 'free-cast-aura', 'random-bottom'),
            reason='Herald of Amity requires an ETB trigger that exiles top 8, may cast an Aura without paying its mana cost, and bottoms the rest randomly.',
            exact_text=_HERALD_OF_AMITY_TEXT,
            node_id='front:n2',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_34",
    require_siblings_exact=False,
    required_capabilities=HERALD_OF_AMITY_CAPS,
)

_INSPIRED_SKYPAINTER_HANDLER = build_face_handler(
    'Inspired Skypainter',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='card.enters_or_token_combat_damage_player',
            template_id='p2-sa-34-inspired-skypainter-prepare-v1',
            effects=({"op": 'p2_sa_34_inspired_skypainter_prepare', _MARKER_FIELD: 1},),
            capability_deps=INSPIRED_SKYPAINTER_CAPS,
            mechanics=('prepare', 'token-combat-damage-trigger', 'etb-trigger'),
            reason='Inspired Skypainter requires a combined ETB and creature-token combat damage trigger that makes it prepared.',
            exact_text=_INSPIRED_SKYPAINTER_TEXT,
            node_id='Inspired Skypainter:n2',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_34",
    require_siblings_exact=False,
    required_capabilities=INSPIRED_SKYPAINTER_CAPS,
)

_INTERMEDIATE_CHIROGRAPHY_HANDLER = build_face_handler(
    'Intermediate Chirography',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='player.loses_life',
            template_id='p2-sa-34-intermediate-chirography-l2-v1',
            effects=({"op": 'p2_sa_34_intermediate_chirography_l2', _MARKER_FIELD: 1},),
            capability_deps=INTERMEDIATE_CHIROGRAPHY_L2_CAPS,
            mechanics=('class-level-2', 'first-life-loss-each-turn', 'plus-one-counter'),
            reason='Intermediate Chirography Level 2 requires a once-per-turn first life-loss trigger putting a +1/+1 counter on target creature you control.',
            exact_text=_INTERMEDIATE_CHIROGRAPHY_L2_TEXT,
            node_id='front:n4',
            preserve_fields=_PRESERVE,
        ),
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='step.end',
            template_id='p2-sa-34-intermediate-chirography-l3-v1',
            effects=({"op": 'p2_sa_34_intermediate_chirography_l3', _MARKER_FIELD: 1},),
            capability_deps=INTERMEDIATE_CHIROGRAPHY_L3_CAPS,
            mechanics=('class-level-3', 'intervening-if', 'modified-creature', 'inkling-token'),
            reason='Intermediate Chirography Level 3 requires an end-step intervening-if trigger creating a 2/1 Inkling token if a modified creature died under your control.',
            exact_text=_INTERMEDIATE_CHIROGRAPHY_L3_TEXT,
            node_id='front:n6',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_34",
    require_siblings_exact=False,
    require_all_specs_matched=False,
    required_capabilities=INTERMEDIATE_CHIROGRAPHY_ALL_CAPS,
)

_KILLIAN_DECISIVE_MENTOR_HANDLER = build_face_handler(
    'Killian, Decisive Mentor',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='card.enters_battlefield',
            template_id='p2-sa-34-killian-enchantment-etb-goad-v1',
            effects=({"op": 'p2_sa_34_killian_enchantment_etb_goad', _MARKER_FIELD: 1},),
            capability_deps=KILLIAN_ETB_CAPS,
            mechanics=('enchantment-etb', 'tap-target', 'goad'),
            reason='Killian, Decisive Mentor requires an enchantment-ETB trigger that taps up to one target creature and goads it.',
            exact_text=_KILLIAN_ETB_TEXT,
            node_id='front:n1',
            preserve_fields=_PRESERVE,
        ),
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='creature.attacks',
            template_id='p2-sa-34-killian-aura-attack-draw-v1',
            effects=({"op": 'p2_sa_34_killian_aura_attack_draw', _MARKER_FIELD: 1},),
            capability_deps=KILLIAN_ATTACK_CAPS,
            mechanics=('batch-attack-trigger', 'controlled-aura', 'draw-card'),
            reason='Killian, Decisive Mentor requires a batch attack trigger drawing a card when one or more creatures enchanted by an Aura you control attack.',
            exact_text=_KILLIAN_ATTACK_TEXT,
            node_id='front:n2',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_34",
    require_siblings_exact=False,
    require_all_specs_matched=False,
    required_capabilities=KILLIAN_ALL_CAPS,
)

_LEITMOTIF_COMPOSER_HANDLER = build_face_handler(
    'Leitmotif Composer',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='spell.cast',
            template_id='p2-sa-34-leitmotif-cast-copy-v1',
            effects=({"op": 'p2_sa_34_leitmotif_cast_copy', _MARKER_FIELD: 1},),
            capability_deps=LEITMOTIF_CAST_CAPS,
            mechanics=('spell-cast-trigger', 'mana-value-5-or-greater', 'self-copy-token'),
            reason='Leitmotif Composer requires a cast trigger for instant/sorcery spells with mana value 5+ that creates a token copy of itself.',
            exact_text=_LEITMOTIF_CAST_TEXT,
            node_id='front:n2',
            preserve_fields=_PRESERVE,
        ),
        NodeWireSpec(
            kind='activated_ability',
            active_zone='battlefield',
            event=None,
            template_id='p2-sa-34-leitmotif-named-unblockable-v1',
            effects=({"op": 'p2_sa_34_leitmotif_named_unblockable', _MARKER_FIELD: 1},),
            capability_deps=LEITMOTIF_UNBLOCKABLE_CAPS,
            mechanics=('activated-ability', 'named-creatures', 'unblockable-this-turn'),
            reason='Leitmotif Composer requires an activated ability making creatures named Leitmotif Composer unblockable this turn.',
            exact_text=_LEITMOTIF_UNBLOCKABLE_TEXT,
            node_id='front:n3',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_34",
    require_siblings_exact=False,
    require_all_specs_matched=False,
    required_capabilities=LEITMOTIF_ALL_CAPS,
)

compile_hateful_eidolon_faces = _HATEFUL_EIDOLON_HANDLER.compile_fn
compile_herald_of_amity_faces = _HERALD_OF_AMITY_HANDLER.compile_fn
compile_inspired_skypainter_faces = _INSPIRED_SKYPAINTER_HANDLER.compile_fn
compile_intermediate_chirography_faces = _INTERMEDIATE_CHIROGRAPHY_HANDLER.compile_fn
compile_killian_decisive_mentor_faces = _KILLIAN_DECISIVE_MENTOR_HANDLER.compile_fn
compile_leitmotif_composer_faces = _LEITMOTIF_COMPOSER_HANDLER.compile_fn

P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    _HATEFUL_EIDOLON_HANDLER,
    _HERALD_OF_AMITY_HANDLER,
    _INSPIRED_SKYPAINTER_HANDLER,
    _INTERMEDIATE_CHIROGRAPHY_HANDLER,
    _KILLIAN_DECISIVE_MENTOR_HANDLER,
    _LEITMOTIF_COMPOSER_HANDLER,
)
