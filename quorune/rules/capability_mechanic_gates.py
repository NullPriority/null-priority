"""Mechanic names whose capability grants require a validated node shape."""

from __future__ import annotations

from .fixed_rule_action_coverage import FIXED_RULE_ACTION_CAPABILITIES
from .whole_hand_discard_shapes import DISCARD_FAMILY_SHAPE_GATED_MECHANICS
from .reanimation_followup import REANIMATION_FOLLOWUP_MECHANIC
from ..resolution_characteristic_model import FIXED_TARGET_COLOR_MECHANIC
from ..block_capacity_rule_model import REQUIRED_BLOCK_CAPACITY_MECHANIC
from ..fixed_top_exile import FIXED_TOP_EXILE_MECHANIC_CAPABILITIES
from .departing_x_reflexive import (
    MECHANIC as DEPARTURE_X_MECHANIC,
    RED_DEATH_MECHANIC,
)
from .name_stickers import MECHANIC as NAME_STICKER_MECHANIC
from ..resolving_cast_budget_model import MECHANIC as BUDGETED_CAST_MECHANIC
from .entry_permanent_results import ENTRY_PERMANENT_RESULT_MECHANIC
from .target_characteristic_sets import RESOLUTION_STAT_MECHANIC_CAPABILITIES
from .node_capability_shapes import FIXED_SOURCE_CHARACTERISTIC_MECHANIC
from .library_search_capability_shapes import PARTNER_WITH_SEARCH_MECHANIC_ID
from .fixed_effect_clause_shapes import FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC
from ..compiler.optional_effect_templates import FIXED_OPTIONAL_EFFECT_MECHANIC
from ..compiler.optional_payment_templates import FIXED_OPTIONAL_MANA_PAYMENT_MECHANIC
from ..compiler.fixed_library_selection_templates import FIXED_LIBRARY_SELECTION_MECHANIC
from .closed_effect_program_shapes import CLOSED_EFFECT_PROGRAM_MECHANIC
from ..compiler.modal_templates import (
    FIXED_CHOOSE_ONE_MODAL_MECHANIC,
    FIXED_NONREPEATING_MODAL_MECHANIC,
)
from ..compiler.delayed_draw_templates import FIXED_NEXT_TURN_DRAW_MECHANIC
from ..delayed_object_model import DELAYED_OBJECT_MECHANIC
from ..compiler.monarch_templates import MONARCH_MECHANIC
from ..ring_model import RING_MECHANIC
from ..champion_model import CHAMPION_MECHANIC
from ..compiler.event_player_choice_templates import EVENT_PLAYER_CHOICE_MECHANIC
from ..self_zone_move_followups import (
    FIXED_SELF_RETURN_MECHANIC,
    SELF_ZONE_MOVE_SHAPE_GATED_MECHANICS,
)
from ..compiler.impulse_access_templates import IMPULSE_ACCESS_MECHANIC_ID


_CREW_MECHANIC = "crew"
_STATION_MECHANIC = "station"
_ECHO_MECHANIC = "echo"
_EXILE_MECHANIC = "exile"
_FIXED_TARGET_SEQUENCE_MECHANIC = "fixed-target-effect-sequence"
_FIXED_SOURCE_SEQUENCE_MECHANIC = "fixed-source-effect-sequence"
_FIXED_CONTROLLER_SEQUENCE_MECHANIC = "fixed-controller-effect-sequence"
_FIXED_COUNTER_CONTROLLER_SEQUENCE_MECHANIC = (
    "fixed-counter-controller-effect-sequence"
)

_SHAPE_GATED_MECHANICS = frozenset(
    {
        "subtype-tap-attack-result",
        "grouped-library-creature-arrival-return",
        "grouped-library-land-arrival-return",
        "controlled-subtype-combat-player-damage-batch",
        "excess-damage-tapped-treasures",
        'attachment-departure-source-return',
        'attachment-death-return-and-transform',
        'cast-x-library-graveyard-creature-search',
        'entry-x-nonhuman-library-graveyard-search',
        'entry-private-search-play',
        'announced-x-mixed-apnap-payment',
        'loyalty-fixed-discard-apnap-payment',
        'announced-x-created-token-destruction',
        'apnap-counter-payment-attack-truce',
        *SELF_ZONE_MOVE_SHAPE_GATED_MECHANICS,
        'fixed-bounded-hand-free-cast',
        'fixed-event-player-optional-draw',
        'all-named-target-counter-removal',
        'optional-target-all-counter-removal',
        'chosen-counter-removal',
        'fixed-optional-target-characteristic-result',
        'alternative-quality-discard',
        'shared-target-set-result-sequence',
        'fixed-target-entry-counter-reanimation',
        REANIMATION_FOLLOWUP_MECHANIC,
        *FIXED_TOP_EXILE_MECHANIC_CAPABILITIES,
        DEPARTURE_X_MECHANIC,
        RED_DEATH_MECHANIC,
        DEPARTURE_X_MECHANIC,
        NAME_STICKER_MECHANIC,
        BUDGETED_CAST_MECHANIC,
        FIXED_TARGET_COLOR_MECHANIC,
        'fixed-per-player-target-set',
        'fixed-controller-top-order',
        'ordered-graveyard-library-targets',
        'fixed-untargeted-land-untap',
        'fixed-recipient-control',
        'conditional-library-search-placement',
        'sequential-public-conditions',
        'public-player-unique-maximum',
        'fixed-owner-control-restoration',
        'fixed-controller-shuffle',
        'fixed-public-state-trigger',
        'created-token-counter-followup',
        *DISCARD_FAMILY_SHAPE_GATED_MECHANICS,
        'temporary-cast-prohibition',
        'temporary-library-search-prohibition',
        'random-own-graveyard-return',
        'own-graveyard-return-choice',
        'each-graveyard-return-after-mill',
        'commander-learn',
        'paid-entry-copy-offspring',
        'paid-entry-copy-squad',
        'half-current-player-life-loss',
        'half-target-library-draw',
        'third-current-player-life-loss',
        'event-player-fixed-creature-stat-set',
        'half-affected-player-domain-choice',
        'fixed-token-typed-ability-definition',
        'fixed-spree-mode-costs',
        'fixed-tiered-mode-costs',
        'fixed-entwine-mode-costs',
        'sequential-reciprocal-power-damage',
        'conditional-target-power-preparation',
        'ordered-search-destination-allocation',
        'fixed-public-event-set-counter',
        ENTRY_PERMANENT_RESULT_MECHANIC,
        *RESOLUTION_STAT_MECHANIC_CAPABILITIES,
        'ascend',
        "fixed-control-target-players-next-turn",
        "fixed-extra-turn-after-current",
        *FIXED_RULE_ACTION_CAPABILITIES,
        "declared-effect-amount",
        "cr-121-drawing-a-card",
        "cr-119-life",
        "scry",
        "surveil",
        FIXED_LIBRARY_SELECTION_MECHANIC,
        "counter",
        "optional-fixed-counter-event-trigger",
        FIXED_OPTIONAL_EFFECT_MECHANIC,
        FIXED_OPTIONAL_MANA_PAYMENT_MECHANIC,
        "fixed-action-reflexive-trigger",
        "destroy",
        _EXILE_MECHANIC,
        "return-to-owner-hand",
        _FIXED_TARGET_SEQUENCE_MECHANIC,
        _FIXED_SOURCE_SEQUENCE_MECHANIC,
        FIXED_SOURCE_CHARACTERISTIC_MECHANIC, "fixed-temporary-defender-permission", "temporary-as-unblocked-assignment", "temporary-toughness-assignment", "fixed-temporary-block-capacity", REQUIRED_BLOCK_CAPACITY_MECHANIC, "fixed-temporary-keyword-removal",
        _FIXED_CONTROLLER_SEQUENCE_MECHANIC,
        _FIXED_COUNTER_CONTROLLER_SEQUENCE_MECHANIC,
        FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC,
        CLOSED_EFFECT_PROGRAM_MECHANIC, "bound-effect-program",
        FIXED_CHOOSE_ONE_MODAL_MECHANIC,
        FIXED_NONREPEATING_MODAL_MECHANIC,
        FIXED_NEXT_TURN_DRAW_MECHANIC, DELAYED_OBJECT_MECHANIC, "temporary-target-interaction",
        IMPULSE_ACCESS_MECHANIC_ID, PARTNER_WITH_SEARCH_MECHANIC_ID,
        "adapt",
        "monstrosity",
        "bolster",
        _ECHO_MECHANIC,
        _CREW_MECHANIC,
        _STATION_MECHANIC,
        MONARCH_MECHANIC,
        RING_MECHANIC,
        CHAMPION_MECHANIC,
        EVENT_PLAYER_CHOICE_MECHANIC,
        FIXED_SELF_RETURN_MECHANIC,
    }
)
