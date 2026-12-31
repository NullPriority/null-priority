"""Mechanic names whose capability grants require a validated node shape."""

from __future__ import annotations

from .library_result_capability_shapes import LIBRARY_RESULT_MECHANICS
from .control_capability_shapes import control_covered_mechanics
from .endure_model import ENDURE_CAPABILITY, ENDURE_MECHANIC
from .blight_model import BLIGHT_CAPABILITY, BLIGHT_MECHANIC
from .opponent_blight import OPPONENT_BLIGHT_CAPABILITY, OPPONENT_BLIGHT_MECHANIC
from ..face_up_effect_model import FACE_UP_EFFECT_CAPABILITY, FACE_UP_EFFECT_MECHANIC
from .prepared_creature_power_damage_shapes import (
    PREPARED_POWER_DAMAGE_CAPABILITY,
    PREPARED_POWER_DAMAGE_MECHANIC,
)
from ..preparation_model import PREPARATION_RESULT_CAPABILITY, PREPARATION_RESULT_MECHANIC
from .reanimation_followup import REANIMATION_FOLLOWUP_CAPABILITY
from .event_player_result_shapes import fixed_event_player_result_covered_mechanics
from .monarch_capability_shapes import MONARCH_DESIGNATION_CAPABILITY
from .library_search_capability_shapes import fixed_library_search_covered_mechanics
from ..compiler.optional_effect_templates import FIXED_OPTIONAL_EFFECT_CAPABILITY
from ..compiler.optional_payment_templates import FIXED_OPTIONAL_MANA_PAYMENT_CAPABILITY
from ..compiler import fixed_entry_return_requirements as _entry
from ..compiler.modal_templates import (
    FIXED_CHOOSE_ONE_MODAL_CAPABILITY,
    FIXED_NONREPEATING_MODAL_CAPABILITY,
)
from ..ring_model import RING_TEMPTATION_CAPABILITY
from ..champion_model import CHAMPION_CAPABILITY
from ..compiler.event_player_choice_templates import (
    EVENT_PLAYER_CHOICE_CAPABILITY,
    SPELL_CASTER_LAND_RETURN_MECHANIC,
)
from ..compiler.impulse_access_templates import IMPULSE_ACCESS_CAPABILITY_ID

from .fixed_rule_action_coverage import FIXED_RULE_ACTION_CAPABILITIES
from .whole_hand_discard_shapes import DISCARD_FAMILY_SHAPE_GATED_MECHANICS
from .reanimation_followup import REANIMATION_FOLLOWUP_MECHANIC
from ..resolution_characteristic_model import FIXED_TARGET_COLOR_MECHANIC
from ..block_capacity_rule_model import REQUIRED_BLOCK_CAPACITY_MECHANIC
from ..fixed_top_exile import FIXED_TOP_EXILE_MECHANIC_CAPABILITIES
from .departing_x_reflexive import (
    COUNTER_MECHANIC as PAID_COUNTER_MECHANIC,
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

CLOSED_CARD_MECHANIC_DEPENDENCIES = {
    "filtered-damage-recipient": (
        "trigger.effect.destroy_filtered_damage_recipient", "trigger.event.damage_permanent_recipient",
        "trigger.event.normalized_damage", "permanent.destroy.effect",
    ),
    "cr-701-30-clash": (
        "trigger.attack.marvo_clash_and_win_free_cast", "trigger.event.normalized_public_action",
        "trigger.effect.fixed_event", "trigger.placement.apnap",
    ),
    "saga-treasure-threshold-sacrifice-dragon": ("saga.result.treasure_threshold_sacrifice_dragon",),
    "reveal-until-shrine-optional-entry-shuffle": ("library.reveal_until.optional_shrine_entry_shuffle",),
    "reveal-until-opponent-creatures-goad-control": ("library.reveal_until.opponent_count_creature_goad_control",),
    "vivid-reveal-until-permanents-entry-bottom": ("library.reveal_until.vivid_permanent_entry_bottom",),
    "target-or-controller-turn-life-repeat": ("life.result.target_or_controller_actual_turn_change",),
    "optional-hand-nonland-plot-three": ("casting.lifecycle.optional_hand_plot_mana_value_three",),
    "target-controller-three-distinct-pirate-damage": ("target.controller.distinct_pirate_combat_damage_three",),
    "dragon-attack-batch-draw-permanent-entry": ("trigger.attack_batch.dragon_draw_and_permanent_hand_entry",),
    "optional-death-saga-return": ("choice.modal.source_death_saga_return_optional",),
    "damage-mixed-target-discard-sacrifice": ("resolution.damage.target_player_or_planeswalker_discard_sacrifice",),
    "target-player-graveyard-selected-shuffle": ("library.shuffle.target_player_selected_graveyard_cards",),
    "attached-attacker-opponent-pump-or-controller-loss": ("trigger.attached_creature.attack_opponent_or_controller_loss",),
    "mixed-target-life-discard-damage-counters": ("activation.resolution.mixed_target_life_discard_damage_counters",),
    "fixed-red-green-mana-artifact-token": ("token.creation.red_green_mana_artifact",),
    "cast-x-nonland-entry": ("library.reveal.announced_permanent_set", "library.shuffle.fixed_controller"),
    "cast-x-creature-reveal-partition": ("library.reveal_until.cast_x_creature_graveyard",),
    "owned-legendary-graveyard-turn-play": ("casting.permission.owned_legendary_graveyard_until_cleanup",),
    "loot-spell-discard-opponent-life": ("activation.resolution.loot_spell_discard_life",),
    "targeted-graveyard-source-sacrifice-cast-permission": ("casting.permission.targeted_graveyard_source_sacrifice",),
    "counter-wizard-paid-mana-next-main": ("stack.counter.wizard_paid_mana_next_main",),
    "bounded-instant-sorcery-stack-copy": ("stack.copy.instant_sorcery_mana_value_four",),
    "announced-x-damage-and-player-draw": ("resolution.spell.announced_x_damage_and_player_draw",),
    "mixed-owner-library-position": ("zone.move.mixed_public_owner_library_position",),
    "other-creature-death-or-exile": ("trigger.event.other_controlled_creature_death_or_exile",),
    "source-power-death-or-exile": ("trigger.event.self_power_death_or_exile_destroy",),
    "cadet-then-controlled-creatures-haste": ("resolution.effect.cadet_then_controlled_haste",),
    "optional-hand-or-graveyard-land-entry": ("zone.move.optional_hand_or_graveyard_land",),
    "target-token-squirrel-doubled": ("token.copy.target_squirrel_doubled",),
    "target-token-copies-by-current-spell-casts": ("token.creation.cast_history.copy_batch",),
    "opponent-artifact-enchantment-or-tapped-creature-exile": ("target.permanent.opponent_artifact_enchantment_tapped_creature",),
    "opponents-with-power-four-creature-treasure": ("token.creation.opponents_with_power_four_creature",),
    "combat-recipient-creature-goad": ("combat.goad.combat_damage_recipient_creatures",),
    "self-or-equipped-combat-recipient-goad": ("combat.goad.self_or_equipped_combat_recipient",),
    "greater-source-power-exile-color-protection": ("zone.exile.greater_source_power_legendary_color_protection",),
    "countered-death-optional-land-entry": ("zone.battlefield.countered_death_optional_land_entry",),
    "upkeep-dungeon-creature-untap": ("permanent.untap.opponent_upkeep_dungeon",),
    "controller-power-above-base-counters": ("counter.producer.controller_power_above_base",),
    "life-gained-target-reanimation": ("zone.reanimate.own_creature_mana_value_at_most_turn_life_gained",),
    "exile-distributed-copies": ("permanent.exile.distributed_other_player_copies",),
    "scoped-committed-controller-mill": ("zone.mill.play_committed_public_cards_this_turn",),
    "affected-player-sacrifice-alternative": ("effect.choice.affected_player_sacrifice_alternative",),
    "announced-graveyard-set-animated-entry": ("zone.reanimate.announced_prospective_animation",),
    "cast-other-player-mana-value-damage": ("target.player.other_than_original_spell_caster",),
    "controlled-cat-combat-player-destroy": ("trigger.event.controlled_cat_combat_player_destroy",),
    "source-aura-graveyard-attached-return-set": ("zone.reanimate.attached_owned_graveyard_set",),
    "unique-enchantment-copy-aura-followup": ("token.creation.unique_enchantment_copy_aura_followup",),
}

_SHAPE_GATED_MECHANICS = frozenset(
    {
        *CLOSED_CARD_MECHANIC_DEPENDENCIES,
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
        PAID_COUNTER_MECHANIC,
        DEPARTURE_X_MECHANIC,
        NAME_STICKER_MECHANIC,
        BUDGETED_CAST_MECHANIC,
        FIXED_TARGET_COLOR_MECHANIC,
        'fixed-per-player-target-set',
        'fixed-controller-top-order',
        'ordered-graveyard-library-targets',
        'scheduled-paid-creature-untap',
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
        "temporary-opponent-keyword-prohibition",
        FIXED_SOURCE_CHARACTERISTIC_MECHANIC, "fixed-temporary-defender-permission", "temporary-as-unblocked-assignment", "temporary-toughness-assignment", "fixed-temporary-block-capacity", REQUIRED_BLOCK_CAPACITY_MECHANIC, "fixed-temporary-keyword-removal",
        _FIXED_CONTROLLER_SEQUENCE_MECHANIC,
        _FIXED_COUNTER_CONTROLLER_SEQUENCE_MECHANIC,
        FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC,
        "fixed-destruction-then-committed-convoke-connive",
        "fixed-destruction-creatures-missing-a-color",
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


def _shape_gated_covered_mechanics(supplied: set[str]) -> set[str]:
    from .special_node_shapes import special_node_covered_mechanics
    from .recruit import CAPABILITY as recruit_capability, MECHANIC as recruit_mechanic
    from .target_library_shuffle import shuffle_covered_mechanics
    from ..damage_death_exile_model import DAMAGE_DEATH_EXILE_CAPABILITY, DAMAGE_DEATH_EXILE_MECHANIC
    from ..resolution_conditions import CAST_FACT_CONDITION_MECHANICS
    from .destruction_result_model import DESTRUCTION_RESULT_CAPABILITY, DESTRUCTION_RESULT_MECHANIC
    from .public_exile_result_model import PUBLIC_EXILE_RESULT_CAPABILITY, PUBLIC_EXILE_RESULT_MECHANIC
    from .affected_library_search_batch import EXILE_LAND_SEARCH_CAPABILITY, EXILE_LAND_SEARCH_MECHANIC
    from .revealed_library_top import REVEAL_TOP_CAPABILITY, REVEAL_TOP_MECHANIC
    from ..event_card_return import DEATH_LAND_EXILE_CAPABILITY, DEATH_LAND_EXILE_MECHANIC

    mapping = {
        DAMAGE_DEATH_EXILE_CAPABILITY: DAMAGE_DEATH_EXILE_MECHANIC,
        recruit_capability: recruit_mechanic,
        DEATH_LAND_EXILE_CAPABILITY: DEATH_LAND_EXILE_MECHANIC,
        DESTRUCTION_RESULT_CAPABILITY: DESTRUCTION_RESULT_MECHANIC,
        PUBLIC_EXILE_RESULT_CAPABILITY: PUBLIC_EXILE_RESULT_MECHANIC,
        EXILE_LAND_SEARCH_CAPABILITY: EXILE_LAND_SEARCH_MECHANIC,
        REVEAL_TOP_CAPABILITY: REVEAL_TOP_MECHANIC,
        "zone.mill.required_land_from_current_owned_graveyard": "scoped-committed-controller-mill",
        "zone.mill.required_creature_from_current_owned_graveyard": "scoped-committed-controller-mill",
        'resolution.target_set.ordered_results':'shared-target-set-result-sequence',
        'zone.reanimate.entry_counters':'fixed-target-entry-counter-reanimation',
        'zone.reanimate.conditional_entry_counters':'conditional-target-entry-counter-reanimation',
        REANIMATION_FOLLOWUP_CAPABILITY: REANIMATION_FOLLOWUP_MECHANIC,
        'target.set.one_per_player':'fixed-per-player-target-set',
        FACE_UP_EFFECT_CAPABILITY: FACE_UP_EFFECT_MECHANIC,
        PREPARED_POWER_DAMAGE_CAPABILITY: PREPARED_POWER_DAMAGE_MECHANIC,
        'damage.creature_power.reciprocal_sequence': 'sequential-reciprocal-power-damage',
        'resolution.effect_program.conditional_target_preparation': 'conditional-target-power-preparation',
        'resolution.effect.current_target_self_replacement': 'current-target-self-replacement',
        PREPARATION_RESULT_CAPABILITY: PREPARATION_RESULT_MECHANIC,
        'card.return.opponent_graveyard_to_owner_hand': 'opposing-graveyard-return-then-targeted-result',
        'permanent.untap.fixed_land_choice':'fixed-untargeted-land-untap',
        'trigger.state.fixed_public_condition':'fixed-public-state-trigger',
        FIXED_OPTIONAL_EFFECT_CAPABILITY: FIXED_OPTIONAL_EFFECT_MECHANIC,
        FIXED_OPTIONAL_MANA_PAYMENT_CAPABILITY: FIXED_OPTIONAL_MANA_PAYMENT_MECHANIC,
        "trigger.source.fixed_maintenance": "fixed-source-maintenance",
        "trigger.entry.fixed_kicked_result": "fixed-kicked-entry-trigger",
        'counter.producer.tribute_entry': 'tribute',
        'trigger.event.normalized_target_announcement': 'trigger-event-normalized-target-announcement',
        'trigger.event.normalized_counter_placement': 'trigger-event-normalized-counter-placement',
        **CAST_FACT_CONDITION_MECHANICS,
        'resolution.target_controller_information': 'fixed-target-controller-information',
        'resolution.target_owner_information': 'fixed-target-owner-information',
        'resolution.effect_program.target_recipient_result': 'fixed-target-recipient-result',
        'trigger.keyword.provoke.fixed': 'provoke',
        'choice.controller.bounded_return_owner_hand': 'bounded-controlled-return',
        'zone.return.fixed_event_card': 'fixed-event-card-return',
        'zone.return.fixed_event_battlefield': 'fixed-event-battlefield-return',
        'zone.return.attachment_departure_source': 'attachment-departure-source-return',
        'zone.return.attachment_death_and_transform': 'attachment-death-return-and-transform',
        IMPULSE_ACCESS_CAPABILITY_ID: IMPULSE_ACCESS_MECHANIC_ID,
        "library.select.fixed_controller": FIXED_LIBRARY_SELECTION_MECHANIC,
        MONARCH_DESIGNATION_CAPABILITY: MONARCH_MECHANIC,
        RING_TEMPTATION_CAPABILITY: RING_MECHANIC,
        CHAMPION_CAPABILITY: CHAMPION_MECHANIC,
        ENDURE_CAPABILITY: ENDURE_MECHANIC,
        BLIGHT_CAPABILITY: BLIGHT_MECHANIC,
        OPPONENT_BLIGHT_CAPABILITY: OPPONENT_BLIGHT_MECHANIC,
        EVENT_PLAYER_CHOICE_CAPABILITY: EVENT_PLAYER_CHOICE_MECHANIC,
        "permanent.return.owner_hand": FIXED_SELF_RETURN_MECHANIC,
        "continuous.resolution.temporary_target_interactions": "temporary-target-interaction",
        "continuous.resolution.chosen_land_count_target_modifier": "chosen-land-count-target-modifier",
        "continuous.resolution.chosen_color_target_grants": "chosen-color-temporary-target-grants",
        "continuous.ability.opponent_keyword_prohibition": "temporary-opponent-keyword-prohibition",
        "continuous.resolution.source_keyword_choice": "temporary-source-keyword-choice",
        "continuous.resolution.attached_stat_choice": "temporary-attached-stat-choice",
        'damage.batch.fixed_target_and_controller': 'fixed-target-controller-damage',
        "continuous.resolution.source_protection_choice": "temporary-source-protection-choice",
        "continuous.resolution.source_fixed_protection": "temporary-source-fixed-protection",
        "resolution.effect_program.bound_references": "bound-effect-program",
        "counter.removal.all_named_target_effect": "all-named-target-counter-removal",
        "counter.removal.optional_target_all_effect": "optional-target-all-counter-removal",
        "life.gain.fixed_public_scope": "fixed-public-life-gain",
        "hand.reveal.colored_count_result": "colored-hand-reveal-results",
        "casting.fact.fixed_alternative_paid": "paid-alternative-cast-results",
    }
    covered: set[str] = set()
    from .paid_upkeep_untap import MECHANIC as paid_untap, REQUIREMENTS as untap_price
    if set(untap_price) <= supplied:
        covered.add(paid_untap)
    if "trigger.event.controlled_cat_combat_player_destroy" in supplied:
        covered.add("controlled-subtype-combat-player-damage-batch")
    if "continuous.resolution.target_vehicle_animation" in supplied:
        covered.update({"fixed-targeted-vehicle-animation", "cr-115-targets", "cr-611-continuous-effects"})
    if "token.creation.fixed_vehicle_crew" in supplied:
        covered.update({"fixed-vehicle-token", "cr-111-tokens"})
    if "resolution.target_controller.sacrifice_artifact_creature_search" in supplied:
        covered.update({"target-artifact-creature-controller-sacrifice", "cr-701-sacrifice"})
    return covered | {
        mechanic
        for capability, mechanic in mapping.items()
        if capability in supplied
    } | fixed_library_search_covered_mechanics(supplied) | control_covered_mechanics(supplied) | fixed_event_player_result_covered_mechanics(supplied) | shuffle_covered_mechanics(supplied) | special_node_covered_mechanics(supplied) | {
        mechanic for capability, mechanic in LIBRARY_RESULT_MECHANICS.items() if capability in supplied
    }


def _fixed_modal_covered_mechanics(supplied: set[str]) -> set[str]:
    mapping = {
        FIXED_CHOOSE_ONE_MODAL_CAPABILITY: FIXED_CHOOSE_ONE_MODAL_MECHANIC,
        FIXED_NONREPEATING_MODAL_CAPABILITY: FIXED_NONREPEATING_MODAL_MECHANIC,
    }
    return {mechanic for capability, mechanic in mapping.items() if capability in supplied}


def _return_to_hand_covered_mechanics(supplied: set[str]) -> set[str]:
    covered: set[str] = set()
    if supplied.intersection(
        {
            "card.return.own_graveyard_to_owner_hand",
            "permanent.return.owner_hand",
        }
    ):
        covered.add("return-to-owner-hand")
    if _entry.FIXED_ENTRY_RETURN_CAPABILITY in supplied:
        covered.update(
            {_entry.FIXED_ENTRY_RETURN_MECHANIC, "return-to-owner-hand", SPELL_CASTER_LAND_RETURN_MECHANIC, "upkeep-participant-creature-return"}
        )
    return covered



def additional_cost_covered_mechanics(supplied: set[str]) -> set[str]:
    from .tap_additional_cost import PAYMENT_COMPOSITION_CAPABILITY, PAYMENT_COMPOSITION_MECHANIC

    covered: set[str] = set()
    if "casting.additional_cost.fixed_counter_placement" in supplied:
        covered.update({"cr-601-casting-spells", "cr-122-counters"})
    if "casting.additional_cost.fixed_sacrifice" in supplied:
        covered.add("cr-601-casting-spells")
    if PAYMENT_COMPOSITION_CAPABILITY in supplied:covered.add(PAYMENT_COMPOSITION_MECHANIC)
    from ..waterbend import WATERBEND_COMPOSITION_CAPABILITY,WATERBEND_COMPOSITION_MECHANIC
    if WATERBEND_COMPOSITION_CAPABILITY in supplied:covered.add(WATERBEND_COMPOSITION_MECHANIC)
    if supplied.intersection(
        {
            "casting.additional_cost.fixed_alternative",
            "casting.additional_cost.fixed_life_payment",
            "casting.additional_cost.fixed_tap",
            "cost.waterbend.fixed",
        }
    ):
        covered.add("cr-601-casting-spells")
    if supplied.intersection(
        {
            "casting.additional_cost.zone_change.fixed_discard",
            "casting.additional_cost.zone_change.fixed_exile",
            "casting.additional_cost.zone_change.fixed_return_to_owner_hand",
        }
    ):
        covered.add("cr-601-casting-spells")
    return covered
