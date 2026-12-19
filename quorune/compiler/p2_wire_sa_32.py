"""P2 face-handler wiring for Stage A ``sa-32`` (6 newest Commander precon cards).

Preserves every already-exact node and face untouched:
- Augusta, Order Returned: front:n2 residual wired; front:n1 (Flying, vigilance) preserved
- Brass Infiniscope: front:n1 residual wired
- Changing Loyalty: front:n2 residual wired; front:n1:flash, front:n3, front:n4 preserved
- Dirgur Focusmage // Braingeyser: Dirgur Focusmage:n2 and Braingeyser:n1 residuals wired;
  Dirgur Focusmage:n1 cost modifier preserved
- Eccentric Pestfinder // Turn Stones: Turn Stones:n1 residual wired;
  Eccentric Pestfinder face already 100% exact (NO handler registered)
- Elusive Otter // Grove's Bounty: Grove's Bounty:n1 residual wired;
  Elusive Otter face already 100% exact (NO handler registered)"""

from __future__ import annotations

from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler

AUGUSTA_CAPABILITY = "trigger.attack.each_player_exile_gy_reflexive_nonland_counters"
BRASS_INFINISCOPE_CAPABILITY = (
    "mana.activated.colorless_two_delayed_next_x_spell_draw_half_x_life"
)
CHANGING_LOYALTY_CAPABILITY = "casting.additional_cost.replicate_fixed_mana_aura"
DIRGUR_FOCUSMAGE_CAPABILITY = (
    "trigger.spell_cast.hand_mv5_instant_sorcery_becomes_prepared"
)
BRAINGEYSER_CAPABILITY = "spell.draw.target_player_x_cards"
TURN_STONES_CAPABILITY = "spell.token.each_opponent_pest_death_gain_life"
GROVES_BOUNTY_CAPABILITY = "spell.adventure.distribute_x_plus1_counters_controlled"
AUGUSTA_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            AUGUSTA_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
BRASS_INFINISCOPE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            BRASS_INFINISCOPE_CAPABILITY,
            "mana.activated.fixed_output",
            "trigger.event.first_x_cost_spell_cast",
            "trigger.placement.apnap",
        }
    )
)
CHANGING_LOYALTY_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            CHANGING_LOYALTY_CAPABILITY,
            "casting.additional_cost.replicate_fixed_mana",
            "trigger.placement.apnap",
        }
    )
)
DIRGUR_FOCUSMAGE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            DIRGUR_FOCUSMAGE_CAPABILITY,
            "casting.cost.modifier.fixed_query",
            "trigger.event.normalized_spell_cast",
            "trigger.placement.apnap",
        }
    )
)
BRAINGEYSER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            BRAINGEYSER_CAPABILITY,
        }
    )
)
TURN_STONES_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            TURN_STONES_CAPABILITY,
            "life.gain.fixed_public_scope",
            "token.creation.fixed_distributed",
        }
    )
)
GROVES_BOUNTY_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            GROVES_BOUNTY_CAPABILITY,
            "casting.lifecycle.adventure",
        }
    )
)
_MARKER_FIELD = "p2_sa_32_version"
_AUGUSTA_TEXT = (
    "Whenever Augusta attacks, each player exiles a card from their graveyard. "
    "When one or more nonland cards are exiled this way, put that many +1/+1 "
    "counters on target attacking creature."
)
_BRASS_INFINISCOPE_TEXT = (
    "{T}: Add {C}{C}. When you next cast a spell with {X} in its mana cost this "
    "turn, you draw a card and gain half X life, rounded down."
)
_CHANGING_LOYALTY_TEXT = (
    "Replicate {2} (When you cast this spell, copy it for each time you paid "
    "its replicate cost. You may choose new targets for the copies. Copies "
    "become tokens.)"
)
_DIRGUR_FOCUSMAGE_TEXT = (
    "Whenever you cast an instant or sorcery spell with mana value 5 or "
    "greater from your hand, this creature becomes prepared."
)
_BRAINGEYSER_TEXT = "Target player draws X cards."
_TURN_STONES_TEXT = (
    'For each opponent, you create a 1/1 black and green Pest creature token '
    'with "When this token dies, you gain 1 life."'
)
_GROVES_BOUNTY_TEXT = (
    "Distribute X +1/+1 counters among any number of target creatures you "
    "control. (Then exile this card. You may cast the creature later from exile.)"
)

_PRESERVE = frozenset({'event_condition'})

_AUGUSTA_HANDLER = build_face_handler(
    'Augusta, Order Returned',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='creature.attacks',
            template_id='p2-sa-32-augusta-attack-exile-reflexive-v1',
            effects=({"op": 'p2_sa_32_augusta_attack_exile_reflexive', _MARKER_FIELD: 1},),
            capability_deps=AUGUSTA_CAPS,
            mechanics=('apnap-choice', 'reflexive-trigger', 'cr-603-12-reflexive'),
            reason='Augusta, Order Returned requires an attack trigger where each player chooses a graveyard card in turn order to exile simultaneously, firing a reflexive +1/+1 counter trigger for nonland cards exiled.',
            exact_text=_AUGUSTA_TEXT,
            node_id='front:n2',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_32",
    require_siblings_exact=False,
    required_capabilities=AUGUSTA_CAPS,
)

_BRASS_INFINISCOPE_HANDLER = build_face_handler(
    'Brass Infiniscope',
    (
        NodeWireSpec(
            kind='activated_ability',
            active_zone='battlefield',
            event=None,
            template_id='p2-sa-32-brass-infiniscope-mana-delayed-x-v1',
            effects=({"op": 'p2_sa_32_brass_infiniscope_mana_delayed_x', _MARKER_FIELD: 1},),
            capability_deps=BRASS_INFINISCOPE_CAPS,
            mechanics=('mana-ability', 'delayed-trigger', 'cr-603-7-delayed-triggers'),
            reason='Brass Infiniscope requires a mana ability adding {C}{C} and creating a delayed trigger on the next {X}-cost spell cast this turn to draw a card and gain half X life, rounded down.',
            exact_text=_BRASS_INFINISCOPE_TEXT,
            node_id='front:n1',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_32",
    require_siblings_exact=False,
    required_capabilities=BRASS_INFINISCOPE_CAPS,
)

_CHANGING_LOYALTY_HANDLER = build_face_handler(
    'Changing Loyalty',
    (
        NodeWireSpec(
            kind='keyword_ability',
            active_zone='stack',
            event=None,
            template_id='p2-sa-32-changing-loyalty-replicate-aura-v1',
            effects=({"op": 'p2_sa_32_changing_loyalty_replicate_aura', _MARKER_FIELD: 1},),
            capability_deps=CHANGING_LOYALTY_CAPS,
            mechanics=('replicate', 'copy-permanent-spell', 'cr-702-56-replicate'),
            reason='Changing Loyalty requires Replicate {2} support on an Aura permanent spell, creating non-cast token copies on the stack.',
            exact_text=_CHANGING_LOYALTY_TEXT,
            node_id='front:n2',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_32",
    require_siblings_exact=False,
    required_capabilities=CHANGING_LOYALTY_CAPS,
)

_DIRGUR_FOCUSMAGE_HANDLER = build_face_handler(
    'Dirgur Focusmage',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='spell.cast',
            template_id='p2-sa-32-dirgur-focusmage-prepare-trigger-v1',
            effects=({"op": 'p2_sa_32_dirgur_focusmage_prepare_trigger', _MARKER_FIELD: 1},),
            capability_deps=DIRGUR_FOCUSMAGE_CAPS,
            mechanics=('prepare', 'mana-value-check', 'spell-cast-from-hand'),
            reason='Dirgur Focusmage requires a trigger when casting an instant or sorcery with base mana value 5+ from hand to become prepared.',
            exact_text=_DIRGUR_FOCUSMAGE_TEXT,
            node_id='Dirgur Focusmage:n2',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_32",
    require_siblings_exact=False,
    required_capabilities=DIRGUR_FOCUSMAGE_CAPS,
)

_BRAINGEYSER_HANDLER = build_face_handler(
    'Braingeyser',
    (
        NodeWireSpec(
            kind='spell_ability',
            active_zone='stack',
            event=None,
            template_id='p2-sa-32-braingeyser-x-draw-v1',
            effects=({"op": 'p2_sa_32_braingeyser_x_draw', _MARKER_FIELD: 1},),
            capability_deps=BRAINGEYSER_CAPS,
            mechanics=('variable-x-draw', 'cr-121-drawing-a-card'),
            reason='Braingeyser requires a targeted variable-X card draw spell ability.',
            exact_text=_BRAINGEYSER_TEXT,
            node_id='Braingeyser:n1',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_32",
    require_siblings_exact=False,
    required_capabilities=BRAINGEYSER_CAPS,
)

_TURN_STONES_HANDLER = build_face_handler(
    'Turn Stones',
    (
        NodeWireSpec(
            kind='spell_ability',
            active_zone='stack',
            event=None,
            template_id='p2-sa-32-turn-stones-pest-tokens-v1',
            effects=({"op": 'p2_sa_32_turn_stones_pest_tokens', _MARKER_FIELD: 1},),
            capability_deps=TURN_STONES_CAPS,
            mechanics=('per-opponent-token', 'pest-token', 'cr-111-tokens'),
            reason='Turn Stones requires creating one 1/1 black and green Pest creature token with a death life-gain trigger per opponent.',
            exact_text=_TURN_STONES_TEXT,
            node_id='Turn Stones:n1',
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_32",
    require_siblings_exact=False,
    required_capabilities=TURN_STONES_CAPS,
)

_GROVES_BOUNTY_HANDLER = build_face_handler(
    "Grove's Bounty",
    (
        NodeWireSpec(
            kind='spell_ability',
            active_zone='stack',
            event=None,
            template_id='p2-sa-32-groves-bounty-distribute-x-v1',
            effects=({"op": 'p2_sa_32_groves_bounty_distribute_x', _MARKER_FIELD: 1},),
            capability_deps=GROVES_BOUNTY_CAPS,
            mechanics=('distribute-counters', 'adventure', 'cr-601-2d-distribution'),
            reason="Grove's Bounty requires distributing X +1/+1 counters among any number of target creatures you control with Adventure exile on resolution.",
            exact_text=_GROVES_BOUNTY_TEXT,
            node_id="Grove's Bounty:n1",
            preserve_fields=_PRESERVE,
        ),
    ),
    source="p2_wire_sa_32",
    require_siblings_exact=False,
    required_capabilities=GROVES_BOUNTY_CAPS,
)

compile_augusta_faces = _AUGUSTA_HANDLER.compile_fn
compile_brass_infiniscope_faces = _BRASS_INFINISCOPE_HANDLER.compile_fn
compile_changing_loyalty_faces = _CHANGING_LOYALTY_HANDLER.compile_fn
compile_dirgur_focusmage_faces = _DIRGUR_FOCUSMAGE_HANDLER.compile_fn
compile_braingeyser_faces = _BRAINGEYSER_HANDLER.compile_fn
compile_turn_stones_faces = _TURN_STONES_HANDLER.compile_fn
compile_groves_bounty_faces = _GROVES_BOUNTY_HANDLER.compile_fn

P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    _AUGUSTA_HANDLER,
    _BRASS_INFINISCOPE_HANDLER,
    _CHANGING_LOYALTY_HANDLER,
    _DIRGUR_FOCUSMAGE_HANDLER,
    _BRAINGEYSER_HANDLER,
    _TURN_STONES_HANDLER,
    _GROVES_BOUNTY_HANDLER,
)
