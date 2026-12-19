"""P2 face-handler wiring for Stage A ``sa-36`` (6 newest Commander precon cards).

Preserves every already-exact face and node untouched:
- Renegade Bull: ``front:n3`` wired; ``front:n1`` Trample and ``front:n2`` spell-cast pump preserved.
- Rootha, Mastering the Moment: ``front:n1`` wired.
- Spirit of Resilience: ``front:n1`` wired.
- Stensian Sanguinist // Exsanguinate: ``Stensian Sanguinist:n1`` and ``Exsanguinate:n1`` wired.
- Striding Shotcaller // Run the Play: ``Run the Play:n1`` wired; ``Striding Shotcaller`` face already exact (NO handler registered).
- Tanazir Quandrix: ``front:n3`` wired; ``front:n1`` Flying/trample and ``front:n2`` ETB counter doubling preserved."""

from __future__ import annotations

from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler

RENEGADE_BULL_ATTACK_CAPABILITY = (
    "trigger.attack.exile_graveyard_instant_sorcery_copy_free_cast"
)
ROOTHA_COMBAT_TOKEN_CAPABILITY = (
    "trigger.begin_combat.if_cast_instant_sorcery_create_x_elemental"
)
SPIRIT_OF_RESILIENCE_CAPABILITY = (
    "trigger.leave_graveyard.counter_optional_copy_artifact_or_creature"
)
STENSIAN_SANGUINIST_CAPABILITY = (
    "trigger.attack.target_deathtouch_delayed_combat_damage_prepare"
)
EXSANGUINATE_CAPABILITY = (
    "spell.each_opponent_loses_x_life_gain_life_lost"
)
RUN_THE_PLAY_CAPABILITY = (
    "spell.up_to_x_targets_counter_flying_draw"
)
TANAZIR_QUANDRIX_ATTACK_CAPABILITY = (
    "trigger.attack.may_set_other_creatures_base_pt_to_source"
)
RENEGADE_BULL_ATTACK_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            RENEGADE_BULL_ATTACK_CAPABILITY,
            "copy.card.retained_snapshot",
            "target.revalidate_resolution",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
ROOTHA_COMBAT_TOKEN_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            ROOTHA_COMBAT_TOKEN_CAPABILITY,
            "combat.attack.haste",
            "combat.block.flying",
            "quantity_expression.cast_spell_mana_value",
            "trigger.placement.apnap",
        }
    )
)
SPIRIT_OF_RESILIENCE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SPIRIT_OF_RESILIENCE_CAPABILITY,
            "copy.card.retained_snapshot",
            "counter.producer.fixed_effect",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
STENSIAN_SANGUINIST_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            STENSIAN_SANGUINIST_CAPABILITY,
            "card.preparation.source_result",
            "combat.damage.assignment.deathtouch",
            "target.revalidate_resolution",
            "trigger.event.normalized_damage",
            "trigger.placement.apnap",
        }
    )
)
EXSANGUINATE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            EXSANGUINATE_CAPABILITY,
            "life.change.effect",
            "quantity_expression.scalar_effect_amount",
        }
    )
)
RUN_THE_PLAY_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            RUN_THE_PLAY_CAPABILITY,
            "combat.block.flying",
            "counter.producer.fixed_effect",
            "target.revalidate_resolution",
            "zone.draw.library_to_hand",
        }
    )
)
TANAZIR_QUANDRIX_ATTACK_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            TANAZIR_QUANDRIX_ATTACK_CAPABILITY,
            "continuous.resolution.derived_base_power_toughness",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
_MARKER_FIELD = "p2_sa_36_version"
_RENEGADE_BULL_ATTACK_TEXT = (
    "Whenever this creature attacks, exile up to one target instant or sorcery "
    "card from your graveyard and copy it. You may cast the copy without paying its mana cost."
)
_ROOTHA_COMBAT_TEXT = (
    "At the beginning of combat on your turn, if you've cast an instant or sorcery spell "
    "this turn, create an X/X blue and red Elemental creature token with flying and haste, "
    "where X is the greatest mana value among instant and sorcery spells you've cast this turn."
)
_SPIRIT_OF_RESILIENCE_TEXT = (
    "Whenever one or more cards leave your graveyard, put a +1/+1 counter on this creature, "
    "then you may have this creature become a copy of an artifact or creature card from among "
    "those cards until end of turn."
)
_STENSIAN_SANGUINIST_TEXT = (
    "Whenever you attack, target creature gains deathtouch until end of turn. Whenever that "
    "creature deals combat damage to a player this combat, this creature becomes prepared. "
    "(While it's prepared, you may cast a copy of its spell. Doing so unprepares it.)"
)
_EXSANGUINATE_TEXT = (
    "Each opponent loses X life. You gain life equal to the life lost this way."
)
_RUN_THE_PLAY_TEXT = (
    "Put a +1/+1 counter on each of up to X target creatures. Those creatures gain flying "
    "until end of turn. Draw a card."
)
_TANAZIR_QUANDRIX_ATTACK_TEXT = (
    "Whenever Tanazir Quandrix attacks, you may have the base power and toughness of other "
    "creatures you control become equal to Tanazir Quandrix's power and toughness until end of turn."
)

_PRESERVE = frozenset({'event_condition'})

_RENEGADE_BULL_HANDLER = build_face_handler(
    'Renegade Bull',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='creature.attacks',
            template_id='p2-sa-36-renegade-bull-attack-copy-free-cast-v1',
            effects=({"op": 'p2_sa_36_renegade_bull_attack_copy_free_cast', _MARKER_FIELD: 1},),
            capability_deps=RENEGADE_BULL_ATTACK_CAPS,
            mechanics=('exile-graveyard-copy', 'free-cast', 'cr-707-12-copy-card'),
            reason='Renegade Bull requires an attack trigger that exiles up to one target instant or sorcery card from your graveyard, copies it, and optionally casts the copy without paying its mana cost.',
            exact_text=_RENEGADE_BULL_ATTACK_TEXT,
            node_id='front:n3',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_36",
    require_siblings_exact=False,
    required_capabilities=RENEGADE_BULL_ATTACK_CAPS,
)

_ROOTHA_HANDLER = build_face_handler(
    'Rootha, Mastering the Moment',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='step.begin',
            template_id='p2-sa-36-rootha-combat-elemental-token-v1',
            effects=({"op": 'p2_sa_36_rootha_combat_elemental_token', _MARKER_FIELD: 1},),
            capability_deps=ROOTHA_COMBAT_TOKEN_CAPS,
            mechanics=('intervening-if', 'greatest-mana-value', 'create-x-elemental-token'),
            reason='Rootha, Mastering the Moment requires a beginning-of-combat intervening-if trigger creating an X/X blue and red Elemental token with flying and haste.',
            exact_text=_ROOTHA_COMBAT_TEXT,
            node_id='front:n1',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_36",
    require_siblings_exact=False,
    required_capabilities=ROOTHA_COMBAT_TOKEN_CAPS,
)

_SPIRIT_OF_RESILIENCE_HANDLER = build_face_handler(
    'Spirit of Resilience',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='card.leave_graveyard',
            template_id='p2-sa-36-spirit-of-resilience-leave-gy-copy-v1',
            effects=({"op": 'p2_sa_36_spirit_of_resilience_leave_gy_copy', _MARKER_FIELD: 1},),
            capability_deps=SPIRIT_OF_RESILIENCE_CAPS,
            mechanics=('leave-graveyard-batch', 'plus1-counter', 'optional-copy-until-eot'),
            reason='Spirit of Resilience requires a batched leave-graveyard trigger that adds a +1/+1 counter and optionally copies an artifact or creature card from among those cards until end of turn.',
            exact_text=_SPIRIT_OF_RESILIENCE_TEXT,
            node_id='front:n1',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_36",
    require_siblings_exact=False,
    required_capabilities=SPIRIT_OF_RESILIENCE_CAPS,
)

_STENSIAN_SANGUINIST_HANDLER = build_face_handler(
    'Stensian Sanguinist',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='creature.attacks',
            template_id='p2-sa-36-stensian-sanguinist-attack-prepare-v1',
            effects=({"op": 'p2_sa_36_stensian_sanguinist_attack_prepare', _MARKER_FIELD: 1},),
            capability_deps=STENSIAN_SANGUINIST_CAPS,
            mechanics=('attack-deathtouch', 'delayed-combat-damage-trigger', 'prepare'),
            reason='Stensian Sanguinist requires an attack trigger granting deathtouch until end of turn and creating a delayed combat-damage trigger that prepares it.',
            exact_text=_STENSIAN_SANGUINIST_TEXT,
            node_id='Stensian Sanguinist:n1',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_36",
    require_siblings_exact=False,
    required_capabilities=STENSIAN_SANGUINIST_CAPS,
)

_EXSANGUINATE_HANDLER = build_face_handler(
    'Exsanguinate',
    (
        NodeWireSpec(
            kind='spell_ability',
            active_zone='stack',
            event='resolve',
            template_id='p2-sa-36-exsanguinate-x-drain-v1',
            effects=({"op": 'p2_sa_36_exsanguinate_x_drain', _MARKER_FIELD: 1},),
            capability_deps=EXSANGUINATE_CAPS,
            mechanics=('x-spell', 'each-opponent-lose-life', 'gain-life-lost'),
            reason='Exsanguinate requires a spell effect causing each opponent to lose X life and its controller to gain life equal to the total life lost this way.',
            exact_text=_EXSANGUINATE_TEXT,
            node_id='Exsanguinate:n1',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_36",
    require_siblings_exact=False,
    required_capabilities=EXSANGUINATE_CAPS,
)

_RUN_THE_PLAY_HANDLER = build_face_handler(
    'Run the Play',
    (
        NodeWireSpec(
            kind='spell_ability',
            active_zone='stack',
            event='resolve',
            template_id='p2-sa-36-run-the-play-up-to-x-v1',
            effects=({"op": 'p2_sa_36_run_the_play_up_to_x', _MARKER_FIELD: 1},),
            capability_deps=RUN_THE_PLAY_CAPS,
            mechanics=('up-to-x-targets', 'plus1-counter', 'grant-flying-eot', 'draw-one'),
            reason='Run the Play requires a spell effect putting a +1/+1 counter on each of up to X target creatures, granting them flying until end of turn, and drawing a card.',
            exact_text=_RUN_THE_PLAY_TEXT,
            node_id='Run the Play:n1',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_36",
    require_siblings_exact=False,
    required_capabilities=RUN_THE_PLAY_CAPS,
)

_TANAZIR_QUANDRIX_HANDLER = build_face_handler(
    'Tanazir Quandrix',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='creature.attacks',
            template_id='p2-sa-36-tanazir-attack-base-pt-v1',
            effects=({"op": 'p2_sa_36_tanazir_attack_base_pt', _MARKER_FIELD: 1},),
            capability_deps=TANAZIR_QUANDRIX_ATTACK_CAPS,
            mechanics=('attack-trigger', 'layer-7b-base-pt', 'snapshot-actual-pt'),
            reason='Tanazir Quandrix requires an attack trigger that optionally sets the base power and toughness of other controlled creatures to its current power and toughness until end of turn.',
            exact_text=_TANAZIR_QUANDRIX_ATTACK_TEXT,
            node_id='front:n3',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_36",
    require_siblings_exact=False,
    required_capabilities=TANAZIR_QUANDRIX_ATTACK_CAPS,
)

compile_renegade_bull_faces = _RENEGADE_BULL_HANDLER.compile_fn
compile_rootha_faces = _ROOTHA_HANDLER.compile_fn
compile_spirit_of_resilience_faces = _SPIRIT_OF_RESILIENCE_HANDLER.compile_fn
compile_stensian_sanguinist_faces = _STENSIAN_SANGUINIST_HANDLER.compile_fn
compile_exsanguinate_faces = _EXSANGUINATE_HANDLER.compile_fn
compile_run_the_play_faces = _RUN_THE_PLAY_HANDLER.compile_fn
compile_tanazir_quandrix_faces = _TANAZIR_QUANDRIX_HANDLER.compile_fn

P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    _RENEGADE_BULL_HANDLER,
    _ROOTHA_HANDLER,
    _SPIRIT_OF_RESILIENCE_HANDLER,
    _STENSIAN_SANGUINIST_HANDLER,
    _EXSANGUINATE_HANDLER,
    _RUN_THE_PLAY_HANDLER,
    _TANAZIR_QUANDRIX_HANDLER,
)
