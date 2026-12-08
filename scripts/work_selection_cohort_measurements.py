from __future__ import annotations

from functools import lru_cache, partial
import re
from typing import Any, Mapping, Sequence

from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from quorune.abilities import ActivationConditionKind, parse_activated_abilities
from quorune.activation_condition_model import (
    ACTIVATION_PHASE_CONDITION_CAPABILITY,
    ACTIVATION_PUBLIC_QUERY_CAPABILITY,
)
from quorune.characteristic_evaluation import type_parts
from quorune.creature_power_damage_model import (
    CREATURE_POWER_DAMAGE_MECHANIC,
)
from quorune.commander_pairing import (
    COMMANDER_PAIRING_TEMPLATE_ID,
    PARTNER_WITH_SEARCH_TEMPLATE_ID,
    partner_with_spec_for_material_line,
)
from quorune.compiler.activated_zone_change_costs import (
    fixed_activated_zone_change_cost,
)
from quorune.compiler.activated_mana_nodes import _activated_effect_material
from quorune.compiler.action_permission_templates import (
    static_action_permission_handler,
)
from quorune.compiler.activation_restriction_templates import (
    static_activation_restriction_handler,
)
from quorune.compiler.activation_mana_costs import (
    fixed_complex_activation_mana_cost,
)
from quorune.compiler.attached_granted_ability_nodes import (
    GRANTED_ACTIVATED_ABILITY_KIND,
    GRANTED_MANA_ABILITY_KIND,
    GRANTED_TRIGGERED_ABILITY_KIND,
)
from quorune.compiler.cast_cost_modifier_templates import (
    self_spell_cost_reduction_handler,
    static_fixed_spell_cost_reduction_handler,
)
from quorune.compiler.exile_templates import targeted_exile_effect_template
from quorune.compiler.damage_templates import source_pronoun_damage_effect_template
from quorune.compiler.draw_templates import trigger_ability_word_material_line
from quorune.compiler.fixed_all_damage_prevention import (
    fixed_all_damage_prevention_specs,
)
from quorune.compiler.destruction_templates import destruction_effect_template
from quorune.compiler.optional_effect_templates import (
    fixed_optional_effect_template,
)
from quorune.compiler.optional_payment_templates import (
    FIXED_OPTIONAL_MANA_PAYMENT_MECHANIC,
    fixed_optional_mana_payment_template,
)
from quorune.compiler.modal_templates import FIXED_NONREPEATING_MODAL_MECHANIC
from quorune.compiler.public_zone_move_templates import (
    public_zone_move_effect_template,
)
from quorune.compiler.public_state_queries import fixed_public_state_condition
from quorune.compiler.public_cast_cost_modifiers import (
    public_cast_cost_modifier_template,
    public_cast_cost_modifier_v2_template,
)
from quorune.compiler.static_cast_rule_templates import static_cast_rule_handler
from quorune.compiler.regeneration_templates import (
    fixed_regeneration_effect_template,
)
from quorune.compiler.reanimation_templates import (
    FIXED_TARGET_REANIMATION_MECHANIC,
)
from quorune.compiler.fixed_counter_trigger_nodes import (
    FIXED_TYPED_EVENT_EFFECT_TRIGGER_TEMPLATE_IDS,
    MULTI_EVENT_BINDING_CLOSURE_VARIANTS,
    PUBLIC_ACTION_EVENT_BINDING_CLOSURE_VARIANTS,
    PUBLIC_EVENT_BINDING_CLOSURE_VARIANTS,
    FixedSpellCastCharacteristicQuery,
    fixed_counter_trigger_binding,
    fixed_typed_event_effect_trigger_node,
)
from quorune.cast_lifecycles import HYBRID_WARP_LIFECYCLE_VERSION
from quorune.compiler.fixed_cast_lifecycles import fixed_cast_lifecycle_spec
from quorune.compiler.fixed_entry_return_requirements import (
    fixed_entry_return_requirement_spec,
)
from quorune.compiler.fixed_homogeneous_target_sets import (
    FIXED_HOMOGENEOUS_TARGET_SET_MECHANIC,
)
from quorune.compiler.fixed_source_combat_growth import (
    FIXED_SOURCE_COMBAT_GROWTH_TEMPLATE_IDS,
    SOURCE_ZONE_OBJECT,
    fixed_source_combat_growth_effect_template,
)
from quorune.compiler.fixed_library_selection_templates import (
    fixed_library_selection_effect_template,
)
from quorune.compiler.hand_inspection_templates import (
    FIXED_HAND_INSPECTION_OPERATION,
    fixed_hand_inspection_effect_template,
)
from quorune.rules.temporary_target_interactions import TEMPORARY_TARGET_INTERACTION_CAPABILITY
from quorune.compiler.bound_effect_programs import BOUND_EFFECT_PROGRAM_CAPABILITY
from quorune.compiler.qualified_zone_event_bindings import COUNTER_QUALIFIED_ZONE_CAPABILITY, QUALIFIED_ZONE_CAPABILITY, qualified_public_zone_event_binding_spec
from quorune.card_programs import bind_card_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.semantics import SemanticRegistry
from quorune.compiler.fixed_public_characteristic_sets import (
    fixed_public_characteristic_set_effect_template,
)
from quorune.compiler.untap_step_templates import static_untap_step_handler
from quorune.morph import (
    compile_fixed_mana_face_down_method,
    DISGUISE_CAST_METHOD,
    MEGAMORPH_CAST_METHOD,
)
from quorune.madness import (
    fixed_madness_spec,
    MADNESS_REPLACEMENT_TEMPLATE_ID,
    MADNESS_TRIGGER_TEMPLATE_ID,
)
from quorune.read_ahead import saga_chapter_line
from quorune.compiler.continuous_templates import (
    attached_fixed_characteristics_handler,
    attached_quoted_ability_text,
    fixed_query_quoted_ability_text,
    fixed_power_toughness_anthem_handler,
    fixed_query_characteristic_grant_handler,
    fixed_query_keyword_grant_handler,
    fixed_public_state_characteristics_handler,
)
from quorune.compiler.declaration_nodes import (
    fixed_declaration_fragment_sequence,
    fixed_static_declaration_grant_handler,
)
from quorune.compiler.direct_target import DirectPermanentTargetSpec
from quorune.compiler.query_characteristic_templates import (
    query_power_toughness_definition_handler,
    query_self_characteristics_handler,
)
from quorune.compiler.ir_model import SourceSpan
from quorune.compiler.oracle_source_text import (
    is_nonexecuting_standalone_reminder,
)
from quorune.compiler.token_templates import fixed_token_creation_effect_template
from quorune.oracle_ir import (
    _face_type_context,
    _effect_template,
    _reviewed_atomic_effect_template,
    _reviewed_effect_template,
    _source_self_zone_trigger_match,
    _without_parenthetical_reminder,
)
from scripts.cohort_compilation import (
    cohort_compilation_snapshot,
    compile_cohort_card as compile_oracle_card,
)
from quorune.public_zone_moves import FIXED_OWNER_ZONE_MOVE_CAPABILITY
from quorune.public_alternative_costs import (
    FIXED_PUBLIC_ALTERNATIVE_COST_CAPABILITY,
)
from quorune.query_effect_amount_model import (
    PUBLIC_QUERY_AMOUNT_CAPABILITY,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.library_search_capability_shapes import (
    FIXED_LIBRARY_SEARCH_CAPABILITY_ID,
    FIXED_TYPE_TO_HAND_SEARCH_CAPABILITY_ID,
)
from quorune.targets import TargetGroup
from quorune.semantic_runtime.cast_costs import (
    FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
    SELF_SPELL_COST_REDUCTION_HANDLER_ID,
)
from quorune.work_selection_evidence import (
    COHORT_MEASUREMENT_ALGORITHM_VERSION,
    COHORT_MEASUREMENT_SCHEMA_VERSION,
    WorkSelectionCohortMeasurementError,
)
from quorune.work_selection_common import stable_hash


_PROBE_TOKEN = "fixed-token-creation-existing-owner-v1"
_PROBE_EXILE = "fixed-exile-existing-owner-v1"
_PROBE_OPTIONAL_EFFECT = "fixed-optional-effect-choice-existing-owner-v1"
_PROBE_TYPED_PUBLIC_EVENT_EFFECT_TRIGGER = (
    "typed-public-event-effect-trigger-existing-owner-v1"
)
_PROBE_PUBLIC_EVENT_BINDING_CLOSURE = (
    "public-event-binding-closure-existing-owner-v1"
)
_PROBE_PUBLIC_ACTION_EVENT_BINDING_CLOSURE = (
    "public-action-event-binding-closure-existing-owner-v1"
)
_PROBE_FIXED_MULTI_EVENT_TRIGGER = (
    "fixed-multi-event-trigger-existing-owner-v1"
)
_PROBE_ABILITY_WORD_PUBLIC_EVENT_TRIGGER = (
    "ability-word-public-event-trigger-existing-owner-v1"
)
_PROBE_OPTIONAL_MANA_PAYMENT = (
    "fixed-optional-mana-payment-trigger-existing-owner-v1"
)
_PROBE_REGENERATION = "fixed-regeneration-existing-owner-v1"
_PROBE_SPELL_CAST_CHARACTERISTIC = (
    "fixed-spell-cast-characteristic-trigger-existing-owner-v2"
)
_PROBE_TYPED_SPELL_CAST_FACT_PREDICATE = (
    "typed-spell-cast-fact-predicate-existing-owner-v1"
)
_PROBE_FIXED_HOMOGENEOUS_TARGET_SET = (
    "fixed-homogeneous-target-set-existing-owner-v1"
)
_PROBE_FIXED_LIBRARY_SELECTION = (
    "fixed-library-selection-existing-owner-v1"
)
_PROBE_FIXED_HAND_INSPECTION = (
    "fixed-target-hand-inspection-existing-owner-v1"
)
_PROBE_TEMPORARY_TARGET_INTERACTION = "temporary-target-interaction-closure-existing-owner-v1"
_PROBE_BOUND_EFFECT_PROGRAM = "bound-effect-program-existing-owner-v1"
_PROBE_FIXED_CONTROL_UNTAP = "fixed-control-optional-untap-existing-owner-v1"
_PROBE_ENTRY_DESIGNATIONS = "persistent-entry-designation-existing-owner-v1"
_PROBE_ENTRY_DESIGNATIONS_V2 = "persistent-entry-designation-existing-owner-v2"
_PROBE_CONTROLLER_PROGRAM = "controller-program-composition-existing-owner-v1"
_PROBE_COUNTED_LIBRARY_SEARCH = "fixed-counted-library-search-existing-owner-v1"
_PROBE_TYPED_GRANT_CARRIERS = "typed-layer-six-grant-carriers-existing-owner-v1"
_PROBE_SOURCE_SELF_REFERENCES = "source-self-reference-closure-existing-owner-v1"
_PROBE_SOURCE_MAINTENANCE = "fixed-source-maintenance-existing-owner-v1"
_PROBE_COUNTED_ACTIVATION_COST = "fixed-counted-activation-zone-cost-existing-owner-v1"
_PROBE_KICKED_ENTRY = "fixed-kicked-entry-result-existing-owner-v1"
_PROBE_TARGET_ANNOUNCEMENT = 'fixed-target-announcement-existing-owner-v1'
_PROBE_KICKED_SPELL = 'fixed-kicked-spell-condition-existing-owner-v1'
_PROBE_EVENT_CARD_RETURN = 'fixed-event-card-return-existing-owner-v1'
_PROBE_BATCHED_SUPPORT = 'batched-card-support-existing-owner-v1'
_PROBE_BATCHED_SUPPORT_V2 = 'batched-card-support-current-census-v2'
_PROBE_PERMANENT_PRICE = 'permanent-spell-additional-price-existing-owner-v1'
_PROBE_CAST_CREATURE_TARGET = 'cast-creature-target-existing-owner-v1'
_PROBE_DECLARED_EFFECT_AMOUNT = "declared-effect-amount-existing-owner-v1"
_PROBE_FIXED_ANIMATION = "fixed-resolution-animation-existing-owner-v1"
_PROBE_FIXED_EFFECT_PAYMENT = "fixed-resolution-payment-existing-owner-v1"
_PROBE_STACK_CONTROLLER_PAYMENT = "stack-controller-payment-existing-owner-v1"
_PROBE_LINKED_EXILE_RETURN = "linked-exile-return-existing-owner-v2"
_PROBE_SCALAR_EFFECT_AMOUNT = "typed-scalar-effect-amount-existing-owner-v1"
_PROBE_TOKEN_COPY_RECIPE = "copiable-token-recipes-existing-owner-v1"
_PROBE_TAP_STATE_EVENT = "normalized-tap-state-event-existing-owner-v1"
_PROBE_PUBLIC_COLLECTION_QUANTITY = "public-collection-quantity-existing-owner-v1"
_PROBE_QUALIFIED_ZONE_EVENT = "qualified-zone-event-query-existing-owner-v1"
_PROBE_COUNTER_QUALIFIED_ZONE_EVENT = "counter-qualified-zone-event-existing-owner-v1"
_PROBE_NAMED_COUNTER_DOUBLING = "named-counter-doubling-existing-owner-v1"
_PROBE_PUBLIC_QUANTITY_MANA = "public-quantity-mana-existing-owner-v1"
_PROBE_STATIC_CHARACTERISTIC_SETTING = "static-characteristic-setting-existing-owner-v1"
_PROBE_WHOLE_HAND_DISCARD = "whole-hand-discard-existing-owner-v1"
_PROBE_COUNTER_PLACEMENT_EVENT = "counter-placement-event-existing-owner-v1"
_PROBE_FIXED_CONTROLLED_CHARACTERISTIC = (
    "fixed-controlled-characteristic-effect-existing-owner-v1"
)
_PROBE_FIXED_PUBLIC_CHARACTERISTIC_SET = (
    "fixed-public-characteristic-set-existing-owner-v1"
)
_PROBE_PUBLIC_QUERY_EFFECT_AMOUNT = (
    "public-query-effect-amount-existing-owner-v1"
)
_PROBE_PUBLIC_QUERY_CHARACTERISTIC_MODIFIERS = (
    "public-query-characteristic-modifier-existing-owner-v1"
)
_PROBE_PUBLIC_ACTIVATION_CONDITIONS = (
    "public-activation-condition-existing-owner-v1"
)
_PROBE_COMPLEX_ACTIVATION_MANA = (
    "complex-activation-mana-existing-owner-v1"
)
_PROBE_SHARED_PUBLIC_BATTLEFIELD_QUERY = (
    "shared-public-battlefield-query-existing-owner-v1"
)
_PROBE_FIXED_PUBLIC_STATE_CHARACTERISTIC = (
    "fixed-public-state-characteristic-existing-owner-v1"
)
_PROBE_FIXED_PUBLIC_CONDITION_QUERY = (
    "fixed-public-condition-query-existing-owner-v1"
)
_PROBE_FIXED_STATIC_DECLARATION_COMPOSITION = (
    "fixed-static-declaration-composition-existing-owner-v1"
)
_PROBE_FIXED_TARGETED_RETURN_CLOSURE = (
    "fixed-targeted-return-to-hand-existing-owner-v1"
)
_PROBE_FIXED_OWNER_ZONE_MOVES = (
    "fixed-owner-zone-moves-existing-owner-v1"
)
_PROBE_TYPED_PUBLIC_STATE_CHARACTERISTIC_QUERY = (
    "typed-public-state-characteristic-query-existing-owner-v1"
)
_PROBE_FIXED_BATTLEFIELD_QUERY_CHARACTERISTIC = (
    "fixed-battlefield-query-characteristics-existing-owner-v1"
)
_PROBE_TYPED_QUERY_SELF_CHARACTERISTIC = (
    "typed-query-self-characteristic-existing-owner-v1"
)
_PROBE_QUERY_GATED_SELF_CHARACTERISTIC = (
    "query-gated-self-characteristic-existing-owner-v1"
)
_PROBE_QUERY_POWER_TOUGHNESS_DEFINITION = (
    "query-power-toughness-definition-existing-owner-v1"
)
_PROBE_ATTACHED_CHARACTERISTIC_CLOSURE = (
    "attached-characteristic-closure-existing-owner-v1"
)
_PROBE_FIXED_FACE_DOWN_LIFECYCLE = (
    "fixed-face-down-lifecycle-existing-owner-v1"
)
_PROBE_FIXED_ACTIVATION_ZONE_CHANGE_PREDICATES = (
    "fixed-activation-zone-change-predicates-existing-owner-v2"
)
_PROBE_FIXED_SOURCE_COUNTER_ACTIVATION_COST = (
    "fixed-source-counter-activation-cost-existing-owner-v1"
)
_PROBE_ORDINARY_SAGA_CHAPTER_PROGRAMS = (
    "ordinary-saga-chapter-programs-existing-owner-v1"
)
_PROBE_FIXED_SOURCE_PRONOUN_DAMAGE_TRIGGER = (
    "fixed-source-pronoun-damage-trigger-existing-owner-v1"
)
_PROBE_TRIGGER_ABILITY_WORD_CARRIER = (
    "trigger-ability-word-carrier-existing-owner-v1"
)
_PROBE_SELF_SPELL_COST_REDUCTION = (
    "fixed-self-spell-cost-reduction-existing-owner-v1"
)
_PROBE_FIXED_ALL_DAMAGE_PREVENTION = (
    "fixed-all-damage-prevention-scope-existing-owner-v1"
)
_PROBE_ATTACHED_QUOTED_ABILITY_GRANT = (
    "attached-quoted-ability-grant-existing-owner-v1"
)
_PROBE_ATTACHED_QUOTED_ABILITY_GRANT_V2 = (
    "attached-quoted-ability-grant-existing-owner-v2"
)
_PROBE_SOURCE_COMBAT_GROWTH_TRIGGER = (
    "fixed-source-combat-growth-trigger-existing-owner-v1"
)
_PROBE_PUBLIC_STATIC_CAST_COST_MODIFIER = (
    "public-static-cast-cost-modifier-existing-owner-v1"
)
_PROBE_PUBLIC_CAST_COST_MODIFIER_CLOSURE = (
    "public-cast-cost-modifier-closure-existing-owner-v1"
)
_PROBE_FIXED_CAST_LIFECYCLES = "fixed-cast-lifecycle-existing-owner-v1"
_PROBE_FIXED_CASTING_SURFACE = "fixed-casting-surface-existing-owner-v2"
_PROBE_FIXED_ENTRY_RETURN_REQUIREMENTS = (
    "fixed-entry-return-requirement-existing-owner-v1"
)
_PROBE_FIXED_PUBLIC_NUMERIC_DAMAGE_TARGET = (
    "fixed-public-numeric-damage-target-existing-owner-v1"
)
_PROBE_TYPED_LEVELER_BANDS = "typed-leveler-bands-existing-owner-v1"
_PROBE_ORDINARY_CLASS_LIFECYCLE = (
    "ordinary-class-lifecycle-existing-owner-v1"
)
_PROBE_SPELL_HISTORY_TRANSFORMATIONS = (
    "spell-history-transformations-existing-owner-v1"
)
_PROBE_FIXED_TOKEN_PRODUCTION = "fixed-token-production-existing-owner-v1"
_PROBE_TYPED_QUOTED_ABILITY_GRANT = (
    "typed-quoted-ability-grant-existing-owner-v1"
)
_PROBE_PARTNER_WITH = "partner-with-existing-owner-v1"
_PROBE_FIXED_MANA_MADNESS = "fixed-mana-madness-existing-owner-v1"
_PROBE_FIXED_ATTACHMENT_ACTIONS = (
    "fixed-attachment-actions-existing-owner-v1"
)
_PROBE_FIXED_SUSPEND_LIFECYCLE = (
    "fixed-suspend-lifecycle-existing-owner-v1"
)
_PROBE_FIXED_ZONE_CAST_LIFECYCLES = (
    "fixed-zone-cast-lifecycles-existing-owner-v1"
)
_PROBE_FIXED_SOURCE_CHARACTERISTICS = (
    "fixed-source-characteristics-existing-owner-v1"
)
_PROBE_QUALIFIED_TARGET_CHARACTERISTICS = (
    "qualified-target-characteristics-existing-owner-v1"
)
_PROBE_PUBLIC_OBJECT_MOVEMENT_CLOSURE = (
    "public-object-movement-closure-existing-owner-v1"
)
_PROBE_FIXED_SINGLE_OBJECT_REANIMATION = (
    "fixed-single-object-reanimation-existing-owner-v1"
)
_PROBE_FIXED_CREATURE_POWER_DAMAGE = (
    "fixed-creature-power-damage-existing-owner-v1"
)
_PROBE_FIXED_PUBLIC_DAMAGE_PREDICATES = (
    "fixed-public-damage-predicate-existing-owner-v1"
)
_PROBE_FIXED_PUBLIC_ALTERNATIVE_COSTS = (
    "fixed-public-alternative-cost-existing-owner-v1"
)
_PROBE_FIXED_RESTRICTIVE_LIBRARY_SEARCHES = (
    "fixed-restrictive-library-search-existing-owner-v2"
)
_PROBE_FIXED_CONSTRAINED_MANA = (
    "fixed-constrained-mana-existing-owner-v1"
)
_PROBE_DYNAMIC_SELF_ENTRY_COUNTER = (
    "dynamic-self-entry-counter-existing-owner-v1"
)
_PROBE_FIXED_PUBLIC_DECLARATION_CONDITION = (
    "fixed-public-declaration-condition-existing-owner-v1"
)
_PROBE_STANDALONE_REMINDER_LINES = (
    "standalone-reminder-line-existing-owner-v1"
)
_PROBE_PUBLIC_LIBRARY_ACTION_PERMISSIONS = (
    "public-library-action-permissions-existing-owner-v1"
)
_PROBE_PUBLIC_STATIC_ACTION_LEGALITY = (
    "public-static-action-legality-existing-owner-v1"
)
_PROBE_FIXED_KEYWORD_EVENT_EFFECTS = (
    "fixed-keyword-event-effects-existing-owner-v1"
)
_PROBE_FIXED_COMBAT_ENTRY_KEYWORD_LIFECYCLES = (
    "fixed-combat-entry-keyword-lifecycles-existing-owner-v1"
)
_PROBE_TYPED_WARD_CLOSURE = (
    "typed-ward-cost-and-composition-closure-existing-owner-v2"
)
_PROBE_TYPED_TOKEN_ABILITY_PROGRAMS = (
    "typed-token-ability-programs-existing-owner-v1"
)
_PROBE_PUBLIC_STATIC_CONDITION_CLOSURE = (
    "public-static-condition-closure-existing-owner-v1"
)
_PROBE_PUBLIC_INTERVENING_IF_TRIGGER_CLOSURE = (
    "public-intervening-if-trigger-closure-existing-owner-v1"
)
_CAST_LIFECYCLE_FANOUT_TERMS = (
    "aftermath",
    "blitz",
    "buyback",
    "escape",
    "flashback",
    "foretell",
    "jump-start",
    "madness",
    "mayhem",
    "miracle",
    "overload",
    "plot",
    "rebound",
    "retrace",
    "spectacle",
    "suspend",
)
_CAST_LIFECYCLE_FANOUT = re.compile(
    r"^(?:"
    + "|".join(re.escape(value) for value in _CAST_LIFECYCLE_FANOUT_TERMS)
    + r")(?:\b|[\-\u2013\u2014\ufffd])",
    re.IGNORECASE,
)
_FIXED_TOKEN_PRODUCTION_FAMILIES = frozenset(
    {
        "activated_effect:create-token",
        "activated_effect:unparsed-investigate",
        "effect_clause:create-token",
        "effect_clause:unparsed-investigate-three-times",
        "keyword_dependency:investigate",
    }
)
_FIXED_OWNER_ZONE_MOVE_FAMILIES = frozenset(
    {
        "activated_effect:return",
        "activated_effect:unparsed-put-enchanted-creature",
        "activated_effect:unparsed-put-target-artifact",
        "activated_effect:unparsed-put-target-card",
        "activated_effect:unparsed-put-this-aura",
        "activated_effect:unparsed-put-this-creature",
        "activated_effect:unparsed-shuffle-enchanted-creature",
        "effect_clause:return",
        "effect_clause:unparsed-each-player-returns",
        "effect_clause:unparsed-put-target-artifact",
        "effect_clause:unparsed-put-target-creature",
        "effect_clause:unparsed-put-target-enchantment",
        "effect_clause:unparsed-put-target-face",
        "effect_clause:unparsed-put-target-land",
        "effect_clause:unparsed-put-target-nonland",
        "effect_clause:unparsed-put-target-permanent",
        "reference_binding:linked-result-reference",
    }
)
_CONTINUOUS_LAYER_FAMILY = (
    "continuous_layer:continuous-effect-layers-and-dependencies"
)
_FIXED_MANA_MADNESS_FAMILIES = frozenset(
    {
        _CONTINUOUS_LAYER_FAMILY,
        "effect_clause:unparsed-madness-0",
        "effect_clause:unparsed-madness-1-b",
        "effect_clause:unparsed-madness-1-r",
        "effect_clause:unparsed-madness-1-u",
        "effect_clause:unparsed-madness-2-b",
        "effect_clause:unparsed-madness-3-b",
        "effect_clause:unparsed-madness-3-r",
        "effect_clause:unparsed-madness-3-u",
        "effect_clause:unparsed-madness-b",
        "effect_clause:unparsed-madness-b-r",
        "effect_clause:unparsed-madness-r",
        "effect_clause:unparsed-madness-u",
        "effect_clause:unparsed-madness-w",
    }
)
_ATTACHED_GRANT_HIGH_RISK_CAPABILITY_PAIRS = frozenset(
    {
        tuple(
            sorted(
                (
                    "attachment.equip.fixed_mana",
                    "zone.change.destination_replacement",
                )
            )
        ),
        tuple(sorted(("attachment.equip.fixed_mana", "zone.mill.fixed"))),
        tuple(
            sorted(
                (
                    "target.public.player_or_damageable_permanent",
                    "zone.self_move.activated",
                )
            )
        ),
    }
)
_PUBLIC_EVENT_BINDING_HIGH_RISK_CAPABILITY_PAIRS = frozenset(
    {
        tuple(
            sorted(
                (
                    "attachment.action.fixed_source",
                    "zone.change.destination_replacement",
                )
            )
        ),
        tuple(
            sorted(
                (
                    "attachment.reference.current_or_lki",
                    "zone.mill.fixed",
                )
            )
        ),
    }
)
_PROBE_IDS = {
    _PROBE_ATTACHED_QUOTED_ABILITY_GRANT,
    _PROBE_ATTACHED_QUOTED_ABILITY_GRANT_V2,
    _PROBE_ABILITY_WORD_PUBLIC_EVENT_TRIGGER,
    _PROBE_EXILE,
    _PROBE_FIXED_CONTROLLED_CHARACTERISTIC,
    _PROBE_FIXED_PUBLIC_CHARACTERISTIC_SET,
    _PROBE_PUBLIC_QUERY_EFFECT_AMOUNT,
    _PROBE_PUBLIC_QUERY_CHARACTERISTIC_MODIFIERS,
    _PROBE_FIXED_CAST_LIFECYCLES,
    _PROBE_FIXED_CASTING_SURFACE,
    _PROBE_FIXED_ENTRY_RETURN_REQUIREMENTS,
    _PROBE_FIXED_PUBLIC_NUMERIC_DAMAGE_TARGET,
    _PROBE_TYPED_LEVELER_BANDS,
    _PROBE_ORDINARY_CLASS_LIFECYCLE,
    _PROBE_SPELL_HISTORY_TRANSFORMATIONS,
    _PROBE_FIXED_TOKEN_PRODUCTION,
    _PROBE_TYPED_QUOTED_ABILITY_GRANT,
    _PROBE_PARTNER_WITH,
    _PROBE_FIXED_MANA_MADNESS,
    _PROBE_FIXED_ATTACHMENT_ACTIONS,
    _PROBE_FIXED_SUSPEND_LIFECYCLE,
    _PROBE_FIXED_ZONE_CAST_LIFECYCLES,
    _PROBE_FIXED_SOURCE_CHARACTERISTICS,
    _PROBE_QUALIFIED_TARGET_CHARACTERISTICS,
    _PROBE_PUBLIC_OBJECT_MOVEMENT_CLOSURE,
    _PROBE_FIXED_SINGLE_OBJECT_REANIMATION,
    _PROBE_FIXED_CREATURE_POWER_DAMAGE,
    _PROBE_FIXED_PUBLIC_DAMAGE_PREDICATES,
    _PROBE_FIXED_PUBLIC_ALTERNATIVE_COSTS,
    _PROBE_FIXED_RESTRICTIVE_LIBRARY_SEARCHES,
    _PROBE_FIXED_CONSTRAINED_MANA,
    _PROBE_DYNAMIC_SELF_ENTRY_COUNTER,
    _PROBE_FIXED_PUBLIC_DECLARATION_CONDITION,
    _PROBE_FIXED_BATTLEFIELD_QUERY_CHARACTERISTIC,
    _PROBE_FIXED_PUBLIC_STATE_CHARACTERISTIC,
    _PROBE_FIXED_PUBLIC_CONDITION_QUERY,
    _PROBE_FIXED_STATIC_DECLARATION_COMPOSITION,
    _PROBE_FIXED_TARGETED_RETURN_CLOSURE,
    _PROBE_FIXED_OWNER_ZONE_MOVES,
    _PROBE_TYPED_PUBLIC_STATE_CHARACTERISTIC_QUERY,
    _PROBE_FIXED_SOURCE_PRONOUN_DAMAGE_TRIGGER,
    _PROBE_TYPED_QUERY_SELF_CHARACTERISTIC,
    _PROBE_TYPED_PUBLIC_EVENT_EFFECT_TRIGGER,
    _PROBE_PUBLIC_EVENT_BINDING_CLOSURE,
    _PROBE_PUBLIC_ACTION_EVENT_BINDING_CLOSURE,
    _PROBE_FIXED_MULTI_EVENT_TRIGGER,
    _PROBE_QUERY_GATED_SELF_CHARACTERISTIC,
    _PROBE_QUERY_POWER_TOUGHNESS_DEFINITION,
    _PROBE_ATTACHED_CHARACTERISTIC_CLOSURE,
    _PROBE_FIXED_ACTIVATION_ZONE_CHANGE_PREDICATES,
    _PROBE_FIXED_SOURCE_COUNTER_ACTIVATION_COST,
    _PROBE_FIXED_ALL_DAMAGE_PREVENTION,
    _PROBE_FIXED_FACE_DOWN_LIFECYCLE,
    _PROBE_FIXED_HOMOGENEOUS_TARGET_SET,
    _PROBE_FIXED_LIBRARY_SELECTION,
    _PROBE_FIXED_HAND_INSPECTION,
    _PROBE_TEMPORARY_TARGET_INTERACTION,
    _PROBE_BOUND_EFFECT_PROGRAM,
    _PROBE_FIXED_CONTROL_UNTAP,
    _PROBE_ENTRY_DESIGNATIONS,
    _PROBE_ENTRY_DESIGNATIONS_V2,
    _PROBE_CONTROLLER_PROGRAM,
    _PROBE_COUNTED_LIBRARY_SEARCH,
    _PROBE_TYPED_GRANT_CARRIERS,
    _PROBE_SOURCE_SELF_REFERENCES,
    _PROBE_SOURCE_MAINTENANCE,
    _PROBE_COUNTED_ACTIVATION_COST,
    _PROBE_KICKED_ENTRY,
    _PROBE_TARGET_ANNOUNCEMENT,
    _PROBE_KICKED_SPELL,
    _PROBE_EVENT_CARD_RETURN,
    _PROBE_BATCHED_SUPPORT,
    _PROBE_BATCHED_SUPPORT_V2,
    _PROBE_PERMANENT_PRICE,
    _PROBE_CAST_CREATURE_TARGET,
    _PROBE_DECLARED_EFFECT_AMOUNT,
    _PROBE_FIXED_ANIMATION,
    _PROBE_FIXED_EFFECT_PAYMENT,
    _PROBE_STACK_CONTROLLER_PAYMENT,
    _PROBE_LINKED_EXILE_RETURN,
    _PROBE_SCALAR_EFFECT_AMOUNT,
    _PROBE_TOKEN_COPY_RECIPE,
    _PROBE_TAP_STATE_EVENT,
    _PROBE_PUBLIC_COLLECTION_QUANTITY,
    _PROBE_QUALIFIED_ZONE_EVENT,
    _PROBE_COUNTER_QUALIFIED_ZONE_EVENT,
    _PROBE_NAMED_COUNTER_DOUBLING,
    _PROBE_PUBLIC_QUANTITY_MANA,
    _PROBE_STATIC_CHARACTERISTIC_SETTING,
    _PROBE_WHOLE_HAND_DISCARD,
    _PROBE_COUNTER_PLACEMENT_EVENT,
    _PROBE_OPTIONAL_EFFECT,
    _PROBE_OPTIONAL_MANA_PAYMENT,
    _PROBE_PUBLIC_STATIC_CAST_COST_MODIFIER,
    _PROBE_PUBLIC_CAST_COST_MODIFIER_CLOSURE,
    _PROBE_PUBLIC_ACTIVATION_CONDITIONS,
    _PROBE_COMPLEX_ACTIVATION_MANA,
    _PROBE_SHARED_PUBLIC_BATTLEFIELD_QUERY,
    _PROBE_ORDINARY_SAGA_CHAPTER_PROGRAMS,
    _PROBE_REGENERATION,
    _PROBE_SPELL_CAST_CHARACTERISTIC,
    _PROBE_SELF_SPELL_COST_REDUCTION,
    _PROBE_SOURCE_COMBAT_GROWTH_TRIGGER,
    _PROBE_TOKEN,
    _PROBE_TYPED_SPELL_CAST_FACT_PREDICATE,
    _PROBE_TRIGGER_ABILITY_WORD_CARRIER,
    _PROBE_STANDALONE_REMINDER_LINES,
    _PROBE_PUBLIC_LIBRARY_ACTION_PERMISSIONS,
    _PROBE_PUBLIC_STATIC_ACTION_LEGALITY,
    _PROBE_FIXED_KEYWORD_EVENT_EFFECTS,
    _PROBE_FIXED_COMBAT_ENTRY_KEYWORD_LIFECYCLES,
    _PROBE_TYPED_WARD_CLOSURE,
    _PROBE_TYPED_TOKEN_ABILITY_PROGRAMS,
    _PROBE_PUBLIC_STATIC_CONDITION_CLOSURE,
    _PROBE_PUBLIC_INTERVENING_IF_TRIGGER_CLOSURE,
}

_FIXED_TARGET_SET_COMPOSITION_MECHANICS = {
    "fixed-effect-clause-sequence",
    "fixed-nonrepeating-modal",
    "fixed-optional-effect-choice",
}



def _additional_blocker_counts(cards: Mapping[str, int]) -> tuple[int, int]:
    return (
        sum(count == 1 for count in cards.values()),
        sum(count == 2 for count in cards.values()),
    )


def _cohort_measurement_row(
    bundle_id: str,
    probe_id: str,
    cohort_fingerprint: str,
    *,
    affected_cards: int,
    complete_gain: int,
    blocker_counts: tuple[int, int],
    ability_gain: int,
    residual_reduction: int,
    reaches_floor: bool,
    candidate_accounting: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    one_additional, two_additional = blocker_counts
    row = {
        "measurement_id": "measurement:" + bundle_id.split(":", 1)[-1],
        "bundle_id": bundle_id,
        "probe_id": probe_id,
        "cohort_fingerprint": cohort_fingerprint,
        "affected_commander_cards": affected_cards,
        "complete_card_gain": complete_gain,
        "one_additional_blocker_cards": one_additional,
        "two_additional_blocker_cards": two_additional,
        "exact_ability_gain": ability_gain,
        "material_residual_reduction": residual_reduction,
        "decision": "bounded_executable" if reaches_floor else "retired_below_harvest_floor",
        "grants_gameplay_trust": False,
    }
    if candidate_accounting is not None:
        row["candidate_accounting"] = candidate_accounting
    return row


def _source_line(card_record: Any, ability: Mapping[str, Any]) -> str:
    faces = {
        "front": str(card_record.oracle_text),
        **{
            str(face.get("name") or ""): str(face.get("oracle_text") or "")
            for face in card_record.faces
            if str(face.get("name") or "")
        },
    }
    face_id = str(ability.get("face_id") or "front")
    text = faces.get(face_id, faces["front"])
    lines = text.splitlines()
    line_index = int(ability.get("source_line") or 0) - 1
    return lines[line_index] if 0 <= line_index < len(lines) else text


def _source_face_type_line(
    card_record: Any, ability: Mapping[str, Any]
) -> str:
    face_id = str(ability.get("face_id") or "front")
    if face_id == "front" or not card_record.faces:
        return str(card_record.type_line)
    for face in card_record.faces:
        if str(face.get("name") or "") == face_id:
            return str(face.get("type_line") or card_record.type_line)
    return str(card_record.type_line)


def _matches_query_self_characteristic_probe(
    probe_id: str,
    source: str,
    *,
    source_name: str,
) -> bool:
    """Keep the completed count grammar distinct from its gated extension."""

    if probe_id not in {
        _PROBE_TYPED_QUERY_SELF_CHARACTERISTIC,
        _PROBE_QUERY_GATED_SELF_CHARACTERISTIC,
        _PROBE_QUERY_POWER_TOUGHNESS_DEFINITION,
    }:
        raise WorkSelectionCohortMeasurementError(
            f"Unsupported query-characteristic probe: {probe_id}"
        )
    if probe_id == _PROBE_QUERY_POWER_TOUGHNESS_DEFINITION:
        return (
            query_power_toughness_definition_handler(
                source,
                source_name=source_name,
            )
            is not None
        )
    if query_self_characteristics_handler(source, source_name=source_name) is None:
        return False
    normalized = re.sub(
        r"\s+\([^()]*\)\.?$", "", source.strip()
    ).strip()
    ability_word = re.fullmatch(
        r"[A-Z][A-Za-z0-9' ]{0,80} — (?P<body>.+)",
        normalized,
    )
    if ability_word is not None:
        normalized = ability_word.group("body").strip()
    marker = normalized.casefold().rfind(" as long as ")
    query_gated = normalized.casefold().startswith("as long as ") or (
        marker > 0 and " gets " not in normalized[:marker].casefold()
    )
    return query_gated == (
        probe_id == _PROBE_QUERY_GATED_SELF_CHARACTERISTIC
    )


def _is_typed_public_state_characteristic_compilation(
    compiled: tuple[str, Mapping[str, Any], Any] | None,
) -> bool:
    if compiled is None:
        return False
    template_id, descriptor, _capabilities = compiled
    if template_id == "continuous-fixed-public-state-characteristics-v1":
        condition = descriptor.get("source_condition")
        return bool(
            isinstance(condition, Mapping)
            and condition.get("schema_version") == 2
            and condition.get("kind")
            in {
                "attached_matches_query",
                "query_count_at_least",
                "source_matches_query",
            }
        )
    if template_id not in {
        "continuous-fixed-query-anthem-v2",
        "continuous-fixed-query-characteristic-grant-v1",
        "continuous-fixed-query-keyword-grant-v2",
    }:
        return False
    condition = descriptor.get("condition")
    predicate = (
        condition.get("predicate")
        if isinstance(condition, Mapping)
        else None
    )
    state = (
        predicate.get("state_predicate")
        if isinstance(predicate, Mapping)
        else None
    )
    return bool(
        isinstance(state, Mapping)
        and any(
            state.get(field) is not None
            for field in (
                "attacking",
                "blocking",
                "enchanted",
                "equipped",
                "modified",
                "tapped",
            )
        )
    )


def _matches_typed_public_state_characteristic_query(
    source: str,
    *,
    source_name: str,
) -> bool:
    return any(
        _is_typed_public_state_characteristic_compilation(compiled)
        for compiled in (
            fixed_public_state_characteristics_handler(
                source,
                source_name=source_name,
            ),
            fixed_query_characteristic_grant_handler(source),
            fixed_query_keyword_grant_handler(source),
            fixed_power_toughness_anthem_handler(source),
        )
    )


def _token_instruction_candidates(line: str) -> tuple[str, ...]:
    normalized = " ".join(line.strip().split())
    bodies: list[str] = []
    if normalized.casefold().startswith("create "):
        bodies.append(normalized)
    elif normalized.startswith("• "):
        body = normalized[2:].strip()
        if body.casefold().startswith("create "):
            bodies.append(body)
    elif normalized.startswith("+ ") and " — " in normalized:
        body = normalized.split(" — ", 1)[1].strip()
        if body.casefold().startswith("create "):
            bodies.append(body)
    elif ": " in normalized and not normalized.startswith("{TK}"):
        body = normalized.split(": ", 1)[1].strip()
        if body.casefold().startswith("create "):
            bodies.append(body)
    elif normalized.casefold().startswith(("when ", "whenever ", "at ")):
        marker = normalized.casefold().find(", create ")
        if marker >= 0:
            bodies.append(normalized[marker + 2 :].strip())
    return tuple(dict.fromkeys(bodies))


_FIXED_NUMERIC_TARGET_SOURCE = re.compile(
    r"\btarget [^.]+? with (?:power|toughness|power or toughness|"
    r"total power and toughness) \d+ or (?:less|greater)\b",
    re.IGNORECASE,
)
_FIXED_DAMAGE_HISTORY_TARGET_SOURCE = re.compile(
    r"\btarget creature that (?:was dealt damage|dealt damage(?: to you)?) "
    r"this turn\b",
    re.IGNORECASE,
)


def _matches_fixed_public_numeric_damage_target(source: str) -> bool:
    normalized = " ".join(source.split())
    return bool(
        _FIXED_NUMERIC_TARGET_SOURCE.search(normalized)
        or _FIXED_DAMAGE_HISTORY_TARGET_SOURCE.search(normalized)
    )


def _exile_instruction_candidates(line: str) -> tuple[str, ...]:
    normalized = " ".join(line.strip().split())
    bodies = [normalized]
    if normalized.startswith("• "):
        bodies.append(normalized[2:].strip())
    if ": " in normalized and not normalized.startswith("{TK}"):
        bodies.append(normalized.split(": ", 1)[1].strip())
    if normalized.casefold().startswith(("when ", "whenever ", "at ")):
        marker = normalized.casefold().find(", exile ")
        if marker >= 0:
            bodies.append(normalized[marker + 2 :].strip())
    if " — " in normalized:
        bodies.append(normalized.split(" — ", 1)[1].strip())
    return tuple(dict.fromkeys(bodies))


def _optional_effect_instruction_candidates(line: str) -> tuple[str, ...]:
    normalized = " ".join(line.strip().split())
    candidates = [normalized]
    for candidate in tuple(candidates):
        if candidate.startswith("• "):
            candidates.append(candidate[2:].strip())
        if ": " in candidate and not candidate.startswith("{TK}"):
            candidates.append(candidate.split(": ", 1)[1].strip())
        if " — " in candidate:
            candidates.append(candidate.split(" — ", 1)[1].strip())
    for candidate in tuple(candidates):
        if candidate.casefold().startswith(
            ("when ", "whenever ", "at the beginning of ")
        ) and ", " in candidate:
            candidates.append(candidate.split(", ", 1)[1].strip())
    return tuple(
        dict.fromkeys(
            candidate
            for candidate in candidates
            if candidate.casefold().startswith("you may ")
        )
    )


def _fixed_regeneration_instruction_candidates(line: str) -> tuple[str, ...]:
    normalized = " ".join(
        _without_parenthetical_reminder(line).strip().split()
    )
    candidates = [normalized]
    for candidate in tuple(candidates):
        if candidate.startswith("• "):
            candidates.append(candidate[2:].strip())
        if ": " in candidate and not candidate.startswith("{TK}"):
            candidates.append(candidate.split(": ", 1)[1].strip())
        if " — " in candidate:
            candidates.append(candidate.split(" — ", 1)[1].strip())
    for candidate in tuple(candidates):
        if candidate.casefold().startswith(
            ("when ", "whenever ", "at the beginning of ")
        ) and ", " in candidate:
            candidates.append(candidate.split(", ", 1)[1].strip())
    return tuple(dict.fromkeys(candidates))


def _fixed_library_selection_instruction_candidates(
    line: str,
) -> tuple[str, ...]:
    normalized = " ".join(line.strip().split())
    candidates = [normalized]
    for marker in ("look at the top ", "reveal the top "):
        index = normalized.casefold().find(marker)
        if index >= 0:
            candidates.append(normalized[index:])
    return tuple(dict.fromkeys(candidates))


def _matches_integrated_spell_cast_probe(
    source: str,
    *,
    card_record: Any,
    ability: Mapping[str, Any],
    extended_only: bool,
) -> bool:
    card_name, source_is_permanent, attachment_relation = (
        _source_face_context(card_record, ability)
    )
    binding = fixed_counter_trigger_binding(source, card_name=card_name)
    subject = binding.spell_subject if binding is not None else None
    if (
        subject is None
        or (
            extended_only
            and not subject.extended
        )
        or (
            not extended_only
            and (
                subject.extended
                or not isinstance(
                    subject.characteristic_query,
                    FixedSpellCastCharacteristicQuery,
                )
            )
        )
    ):
        return False
    face_id = str(ability.get("face_id") or "front")
    face = next(
        (
            value
            for value in card_record.faces
            if str(value.get("name") or "") == face_id
        ),
        None,
    )
    type_line = str(
        (face or {}).get("type_line") or card_record.type_line
    )
    card_types, _permanent, _spell, _support, _attachment = (
        _face_type_context(type_line)
    )
    residuals = []
    node = fixed_typed_event_effect_trigger_node(
        node_id="probe:n1",
        line=source,
        material_line=source,
        span=SourceSpan(start=0, end=len(source), line=1),
        card_name=card_name,
        trusted_mechanics=frozenset(),
        capability_registry=_spell_cast_probe_capability_registry(),
        capability_profile="commander_review",
        residuals=residuals,
        effect_template=partial(
            _reviewed_effect_template,
            source_is_permanent=source_is_permanent,
            source_card_types=tuple(sorted(card_types)),
            source_attachment_relation=attachment_relation,
        ),
    )
    return bool(node is not None and node.exact and not residuals)


def _matches_spell_cast_characteristic_probe(
    source: str,
    *,
    card_record: Any,
    ability: Mapping[str, Any],
) -> bool:
    return _matches_integrated_spell_cast_probe(
        source,
        card_record=card_record,
        ability=ability,
        extended_only=False,
    )


def _matches_typed_spell_cast_fact_probe(
    source: str,
    *,
    card_record: Any,
    ability: Mapping[str, Any],
) -> bool:
    return _matches_integrated_spell_cast_probe(
        _without_parenthetical_reminder(source),
        card_record=card_record,
        ability=ability,
        extended_only=True,
    )


def _matches_typed_public_event_effect_trigger_probe(
    source: str,
    *,
    card_record: Any,
    ability: Mapping[str, Any],
) -> bool:
    """Require both the selected event carrier and its integrated typed body."""

    material = _without_parenthetical_reminder(source)
    card_name, _source_is_permanent, _attachment_relation = (
        _source_face_context(card_record, ability)
    )
    binding = fixed_counter_trigger_binding(material, card_name=card_name)
    if (
        binding is None
        or binding.variant in {
            *PUBLIC_EVENT_BINDING_CLOSURE_VARIANTS,
            *PUBLIC_ACTION_EVENT_BINDING_CLOSURE_VARIANTS,
            *MULTI_EVENT_BINDING_CLOSURE_VARIANTS,
        }
        or not (
            binding.public_template_id is not None
            or re.fullmatch(
                r"Whenever (?:an opponent casts a (?:white|blue|black|red|green) "
                r"spell during your turn|you cast an instant spell during your "
                r"main phase), .+",
                material,
                re.IGNORECASE,
            )
        )
    ):
        return False
    return _typed_event_effect_node_is_exact(
        source,
        material=material,
        card_record=card_record,
        ability=ability,
    )


def _typed_event_effect_node_is_exact(
    source: str,
    *,
    material: str,
    card_record: Any,
    ability: Mapping[str, Any],
) -> bool:
    """Require the selected carrier and one integrated exact typed body."""

    card_name, source_is_permanent, attachment_relation = (
        _source_face_context(card_record, ability)
    )
    face_id = str(ability.get("face_id") or "front")
    face = next(
        (
            value
            for value in card_record.faces
            if str(value.get("name") or "") == face_id
        ),
        None,
    )
    type_line = str(
        (face or {}).get("type_line") or card_record.type_line
    )
    card_types, _permanent, _spell, _support, _attachment = (
        _face_type_context(type_line)
    )
    residuals = []
    node = fixed_typed_event_effect_trigger_node(
        node_id="probe:n1",
        line=source,
        material_line=material,
        span=SourceSpan(start=0, end=len(source), line=1),
        card_name=card_name,
        trusted_mechanics=frozenset(),
        capability_registry=_spell_cast_probe_capability_registry(),
        capability_profile="commander_review",
        residuals=residuals,
        effect_template=partial(
            _reviewed_effect_template,
            source_is_permanent=source_is_permanent,
            source_card_types=tuple(sorted(card_types)),
            source_attachment_relation=attachment_relation,
        ),
    )
    return bool(node is not None and node.exact and not residuals)


def _matches_event_binding_variant_probe(
    source: str,
    *,
    card_record: Any,
    ability: Mapping[str, Any],
    variants: frozenset[str],
) -> bool:
    """Match one source-controlled normalized-event grammar cohort."""

    material = _without_parenthetical_reminder(source)
    card_name, _source_is_permanent, _attachment_relation = (
        _source_face_context(card_record, ability)
    )
    binding = fixed_counter_trigger_binding(material, card_name=card_name)
    if (
        binding is None
        or binding.variant not in variants
    ):
        return False
    return _typed_event_effect_node_is_exact(
        source,
        material=material,
        card_record=card_record,
        ability=ability,
    )


def _matches_public_event_binding_closure_probe(
    source: str,
    *,
    card_record: Any,
    ability: Mapping[str, Any],
) -> bool:
    """Match only the bounded post-v200 normalized-event grammar."""

    return _matches_event_binding_variant_probe(
        source,
        card_record=card_record,
        ability=ability,
        variants=PUBLIC_EVENT_BINDING_CLOSURE_VARIANTS,
    )


def _matches_public_action_event_binding_closure_probe(
    source: str,
    *,
    card_record: Any,
    ability: Mapping[str, Any],
) -> bool:
    """Match only the bounded post-v202 public-action event grammar."""

    return _matches_event_binding_variant_probe(
        source,
        card_record=card_record,
        ability=ability,
        variants=PUBLIC_ACTION_EVENT_BINDING_CLOSURE_VARIANTS,
    )


def _matches_fixed_multi_event_trigger_probe(
    source: str,
    *,
    card_record: Any,
    ability: Mapping[str, Any],
) -> bool:
    """Match only the bounded same-zone fixed multi-event grammar."""

    return _matches_event_binding_variant_probe(
        source,
        card_record=card_record,
        ability=ability,
        variants=MULTI_EVENT_BINDING_CLOSURE_VARIANTS,
    )


def _matches_ability_word_public_event_trigger_probe(
    source: str,
    *,
    card_record: Any,
    ability: Mapping[str, Any],
) -> bool:
    material = _without_parenthetical_reminder(source)
    if not re.fullmatch(
        r"(?:Heroic|Magecraft|Constellation|Battalion)\s+[—-]\s+.+",
        material,
        re.IGNORECASE,
    ):
        return False
    return _matches_typed_public_event_effect_trigger_probe(
        trigger_ability_word_material_line(material),
        card_record=card_record,
        ability=ability,
    )


@lru_cache(maxsize=1)
def _spell_cast_probe_capability_registry():
    return load_default_capability_registry()


def _source_face_context(
    card_record: Any,
    ability: Mapping[str, Any],
) -> tuple[str, bool | None, Any]:
    face_id = str(ability.get("face_id") or "front")
    if face_id == "front":
        face_name = str(card_record.name)
        type_line = str(card_record.type_line)
    else:
        face = next(
            (
                value
                for value in card_record.faces
                if str(value.get("name") or "") == face_id
            ),
            None,
        )
        if face is None:
            face_name = str(card_record.name)
            type_line = str(card_record.type_line)
        else:
            face_name = str(face.get("name") or card_record.name)
            type_line = str(face.get("type_line") or card_record.type_line)
    _types, _permanent, _spell, support_source, attachment = (
        _face_type_context(type_line)
    )
    return face_name, support_source, attachment


def _fixed_hand_inspection_instruction_candidates(
    source: str,
    *,
    card_record: Any,
    ability: Mapping[str, Any],
) -> tuple[str, ...]:
    material = _without_parenthetical_reminder(source).strip()
    card_name, _source_is_permanent, _attachment_relation = (
        _source_face_context(card_record, ability)
    )
    candidates = [
        material,
        re.sub(r"^(?:[IVXLCDM]+|[•�])\s*[—-]\s*", "", material),
        trigger_ability_word_material_line(material),
    ]
    binding = fixed_counter_trigger_binding(material, card_name=card_name)
    if binding is not None:
        candidates.append(binding.body)
    candidates.extend(
        material[match.end() :]
        for match in re.finditer(
            r",\s+(?=(?:Target|Look at target)\b)",
            material,
            re.IGNORECASE,
        )
    )
    parsed = parse_activated_abilities(
        card_name=card_name,
        oracle_text=material,
        keywords=getattr(card_record, "keywords", ()),
    )
    candidates.extend(_activated_effect_material(activation) for activation in parsed)
    return tuple(dict.fromkeys(value for value in candidates if value))


def _matches_probe(
    probe_id: str,
    source: str,
    *,
    card_record: Any | None = None,
    ability: Mapping[str, Any] | None = None,
) -> bool:
    if probe_id == _PROBE_CAST_CREATURE_TARGET:
        return bool(re.search(r"cast (?:a spell|an instant or sorcery spell) that targets a creature", source, re.I))
    if probe_id == _PROBE_PERMANENT_PRICE:
        return bool(card_record is not None and card_record.is_permanent_spell
            and re.search(r"^As an additional cost to cast this spell,", source, re.I | re.M))
    if probe_id == _PROBE_BATCHED_SUPPORT:
        return any(_matches_probe(probe, source, card_record=card_record, ability=ability) for probe in (
            _PROBE_SOURCE_MAINTENANCE, _PROBE_COUNTED_ACTIVATION_COST, _PROBE_KICKED_ENTRY,
            _PROBE_TARGET_ANNOUNCEMENT, _PROBE_KICKED_SPELL, _PROBE_EVENT_CARD_RETURN,
        )) or bool(re.search(r"(?:counters?.*?\bX\b|that many.*?counters?|counters?.*?that many)", source, re.I))
    if probe_id in {_PROBE_KICKED_SPELL, _PROBE_EVENT_CARD_RETURN}:
        texts = (source, *(str(face.get('oracle_text') or '') for face in card_record.faces)) if card_record is not None else (source,)
        return any('if this spell was kicked,' in text.casefold() if probe_id == _PROBE_KICKED_SPELL else bool(re.search(r'(?:dies|is put into a graveyard from the battlefield).*?return.*?hand', text, re.I)) for text in texts)
    if probe_id == _PROBE_TARGET_ANNOUNCEMENT:
        texts = (source, *(str(face.get('oracle_text') or '') for face in card_record.faces)) if card_record is not None else (source,)
        return any(re.search(r'becomes the target|cast a spell that targets', text, re.I) for text in texts)
    if probe_id == _PROBE_KICKED_ENTRY:
        texts = (source, *(str(face.get('oracle_text') or '') for face in card_record.faces)) if card_record is not None else (source,)
        return any('enters, if it was kicked,' in text.casefold() for text in texts)
    if probe_id == _PROBE_COUNTED_ACTIVATION_COST:
        texts = (source, *(str(face.get('oracle_text') or '') for face in card_record.faces)) if card_record is not None else (source,)
        return any(re.search(r'\b(?:sacrifice|discard|exile|return) (?:two|three|four|five|six|seven|eight|nine|ten|[2-9]|10)\b', text, re.I) for text in texts)
    if probe_id == _PROBE_SOURCE_MAINTENANCE:
        texts = (source, *(str(face.get('oracle_text') or '') for face in card_record.faces)) if card_record is not None else (source,)
        return any(re.search(r'\b(?:When|At the beginning of)\b.*\bsacrifice\b', text, re.I) for text in texts)
    if probe_id == _PROBE_SOURCE_SELF_REFERENCES:
        if card_record is None:
            raise WorkSelectionCohortMeasurementError("Source-reference measurement requires original card context")
        texts = (source, *(str(face.get("oracle_text") or "") for face in card_record.faces))
        return any(re.search(r"\b(?:When|Whenever)\b|until end of turn", text, re.IGNORECASE) for text in texts)
    if probe_id == _PROBE_TOKEN_COPY_RECIPE:
        texts = (source, *(str(face.get("oracle_text") or "") for face in card_record.faces)) if card_record is not None else (source,)
        return any(re.search(r"create .+?tokens?.+?(?:copy|copies) of|\bpopulate\b", text, re.I) for text in texts)
    if probe_id == _PROBE_PUBLIC_COLLECTION_QUANTITY:
        texts = (source, *(str(face.get("oracle_text") or "") for face in card_record.faces)) if card_record is not None else (source,)
        pattern = r"basic land types? among|card types? among cards|colors? among|mana symbols in the mana costs of|(?:greatest|highest|total) mana value (?:of|among)|(?:one|two|three|four|five|[0-9]+) plus the number of|(?:twice|[0-9]+ times) the number of|the number of .+? plus (?:[0-9]+|the number of)|toughness is equal to that number plus"
        return any(re.search(pattern, text, re.IGNORECASE) for text in texts)
    if probe_id == _PROBE_TAP_STATE_EVENT:
        return bool(re.search(r"becomes (?:tapped|untapped)", source, re.IGNORECASE))
    if probe_id == _PROBE_SCALAR_EFFECT_AMOUNT:
        return any(term in source.casefold() for term in ("that much", "that many", "power", "toughness", "mana value", "where x"))
    if probe_id == _PROBE_LINKED_EXILE_RETURN:
        return bool(re.search(r"\bexile\b.*\breturn\b", source, re.I | re.S))
    if probe_id == _PROBE_STACK_CONTROLLER_PAYMENT:
        return bool(re.search(r"counter target .+? unless .+? pays", source, re.I))
    if probe_id == _PROBE_FIXED_ANIMATION:
        return 'until end of turn' in source.casefold() and any(word in source.casefold() for word in ('become','base power'))
    if probe_id == _PROBE_FIXED_EFFECT_PAYMENT:
        return 'if you do,' in source.casefold() and bool(re.search(r'you may (?:pay|discard|sacrifice) ',source,re.I))
    if probe_id == _PROBE_DECLARED_EFFECT_AMOUNT:
        # This only bounds the cohort. Actual lowering and strict runtime
        # binding below determine whether any card closes.
        return bool(card_record is not None and not card_record.faces
                    and re.search(r"\bX\b", source))
    if probe_id == _PROBE_NAMED_COUNTER_DOUBLING:
        return bool(re.search(r"double the number of [^\n.]+ counters on ",source,re.I))
    if probe_id == _PROBE_PUBLIC_QUANTITY_MANA:
        return bool(re.search(r"Add (?:\{[WUBRGC]\} for each|an amount of \{[WUBRGC]\} equal to|X mana )", source, re.I))
    if probe_id == _PROBE_STATIC_CHARACTERISTIC_SETTING:
        from quorune.compiler.fixed_characteristic_settings import fixed_characteristic_setting_handler
        return any(fixed_characteristic_setting_handler(line) is not None for line in source.splitlines())
    if probe_id == _PROBE_WHOLE_HAND_DISCARD:
        return bool(re.search(r'\bdiscard(?:s)? (?:your|their)(?: entire)? hand',source,re.I))
    if probe_id == _PROBE_COUNTER_PLACEMENT_EVENT:
        from quorune.compiler.counter_placement_event_bindings import counter_placement_event_binding_spec
        return any(counter_placement_event_binding_spec(line,card_name=card_record.name if card_record else None) is not None for line in source.splitlines())
    if probe_id in {_PROBE_QUALIFIED_ZONE_EVENT, _PROBE_COUNTER_QUALIFIED_ZONE_EVENT}:
        if card_record is None:
            raise WorkSelectionCohortMeasurementError("Qualified zone query measurement requires card context")
        for line in source.splitlines():
            binding = qualified_public_zone_event_binding_spec(
                trigger_ability_word_material_line(_without_parenthetical_reminder(line)),
                card_name=str(card_record.name),
            )
            if binding is not None and (
                COUNTER_QUALIFIED_ZONE_CAPABILITY in binding.capabilities
            ) == (probe_id == _PROBE_COUNTER_QUALIFIED_ZONE_EVENT):
                return True
        return False
    if probe_id == _PROBE_BOUND_EFFECT_PROGRAM:
        return (" and " in source.casefold() or ". " in source) and any(
            word in source.casefold() for word in ("target ", "each player", "each opponent", "you ")
        )
    if probe_id in {_PROBE_ENTRY_DESIGNATIONS, _PROBE_ENTRY_DESIGNATIONS_V2}:
        return bool(re.search(r"As [^\n]+ enters, choose a (?:color|creature type)\.", source, re.IGNORECASE))
    if probe_id == _PROBE_FIXED_CONTROL_UNTAP:
        return "gain control" in source.casefold() or "choose not to untap" in source.casefold()
    if probe_id == _PROBE_TEMPORARY_TARGET_INTERACTION:
        return "target " in source.casefold() and "until end of turn" in source.casefold()
    if probe_id == _PROBE_FIXED_HAND_INSPECTION:
        if card_record is None or ability is None:
            raise WorkSelectionCohortMeasurementError(
                "Target-hand inspection measurement requires card context"
            )
        return any(
            fixed_hand_inspection_effect_template(body) is not None
            for body in _fixed_hand_inspection_instruction_candidates(
                source,
                card_record=card_record,
                ability=ability,
            )
        )
    if probe_id == _PROBE_FIXED_COMBAT_ENTRY_KEYWORD_LIFECYCLES:
        material = _without_parenthetical_reminder(source).strip()
        fixed_cost = r"(?:\{(?:\d+|[WUBRGC])\})+"
        return bool(
            re.fullmatch(r"Myriad\.?", material, re.IGNORECASE)
            or re.fullmatch(
                rf"(?:(?:Commander )?Ninjutsu|Sneak|Web-slinging|Encore|Blitz) "
                rf"{fixed_cost}\.?",
                material,
                re.IGNORECASE,
            )
        )
    if probe_id == _PROBE_FIXED_KEYWORD_EVENT_EFFECTS:
        material = _without_parenthetical_reminder(source).strip()
        return bool(
            re.fullmatch(r"Ingest\.?", material, re.IGNORECASE)
            or re.fullmatch(
                r"(?:Afflict|Annihilator|Firebending|Mobilize|Soulshift) "
                r"(?:[1-9]|1\d|20)\.?",
                material,
                re.IGNORECASE,
            )
        )
    if probe_id == _PROBE_PUBLIC_STATIC_ACTION_LEGALITY:
        source_name = (
            _source_face_context(card_record, ability)[0]
            if card_record is not None and ability is not None
            else "Static Action Rule Fixture"
        )
        cast_rule = static_cast_rule_handler(
            source,
            source_name=source_name,
        )
        activation_rule = static_activation_restriction_handler(source)
        return bool(
            cast_rule is not None
            or (
                activation_rule is not None
                and activation_rule[1].get("handler_id")
                == "restriction.activation.fixed-public.v1"
            )
        )
    if probe_id == _PROBE_PUBLIC_LIBRARY_ACTION_PERMISSIONS:
        lowered = static_action_permission_handler(source)
        return bool(
            lowered is not None
            and lowered[1].get("handler_id")
            in {
                "permission.action.library-top-visibility.v1",
                "permission.action.library-top-action.v1",
                "permission.action.additional-land-play.v1",
            }
        )
    if probe_id == _PROBE_STANDALONE_REMINDER_LINES:
        transform = False
        dryad_arbor = False
        if card_record is not None and ability is not None:
            face_type_line = _source_face_type_line(card_record, ability)
            transform = str(getattr(card_record, "layout", "")) == "transform"
            normalized_type = face_type_line.replace("—", " ").casefold()
            dryad_arbor = (
                "land creature" in normalized_type
                and "forest dryad" in normalized_type
            )
        return is_nonexecuting_standalone_reminder(
            source,
            transform=transform,
            dryad_arbor=dryad_arbor,
        )
    if probe_id == _PROBE_FIXED_ATTACHMENT_ACTIONS:
        if card_record is None or ability is None:
            raise WorkSelectionCohortMeasurementError(
                "Fixed attachment-action measurement requires card context"
            )
        material = _without_parenthetical_reminder(source).strip()
        source_name, _source_is_permanent, _attachment_relation = (
            _source_face_context(card_record, ability)
        )
        types, subtypes, _supertypes = type_parts(
            _source_face_type_line(card_record, ability)
        )
        known_keywords = {
            str(value).casefold()
            for value in getattr(card_record, "keywords", ())
        }
        if material.casefold() in {"living weapon", "for mirrodin!"}:
            return material.casefold() in known_keywords
        source_entry = _source_self_zone_trigger_match(
            material,
            card_name=source_name,
        )
        if source_entry is not None:
            return bool(
                source_entry.group("event").casefold() == "enters"
                and source_entry.group("body").casefold()
                == "attach it to target creature you control."
                and "artifact" in types
                and "equipment" in subtypes
            )
        if "equip" in known_keywords and "equipment" in subtypes:
            return bool(
                re.fullmatch(
                    r"Equip (?:creature token|commander|legendary creature|"
                    r"[A-Z][A-Za-z'-]*) (?:\{(?:\d+|[WUBRGC])\})+\.?",
                    material,
                )
                or re.fullmatch(
                    r"Equip \{(?:\d+|[WUBRGC])\}\. "
                    r"Activate only once each turn\.",
                    material,
                    re.IGNORECASE,
                )
            )
        return bool(
            "enchantment" in types
            and "aura" in subtypes
            and re.fullmatch(
                r"(?:\{(?:\d+|[WUBRGC])\})+: Attach this Aura to target "
                r"creature(?: other than enchanted creature)?\.?",
                material,
                re.IGNORECASE,
            )
        )
    if probe_id == _PROBE_FIXED_ALL_DAMAGE_PREVENTION:
        if card_record is None or ability is None:
            raise WorkSelectionCohortMeasurementError(
                "All-damage prevention measurement requires card context"
            )
        return bool(
            _fixed_all_damage_prevention_specs_for_ability(
                source,
                card_record=card_record,
                ability=ability,
            )
        )
    if probe_id == _PROBE_SOURCE_COMBAT_GROWTH_TRIGGER:
        if card_record is None or ability is None:
            raise WorkSelectionCohortMeasurementError(
                "Source combat-growth measurement requires card context"
            )
        card_name, _source_is_permanent, _attachment_relation = (
            _source_face_context(card_record, ability)
        )
        binding = fixed_counter_trigger_binding(
            _without_parenthetical_reminder(source),
            card_name=card_name,
        )
        return bool(
            binding is not None
            and fixed_source_combat_growth_effect_template(
                binding.body,
                event=binding.event.value,
                variant=binding.variant,
            )[0]
            in FIXED_SOURCE_COMBAT_GROWTH_TEMPLATE_IDS
        )
    if probe_id == _PROBE_SELF_SPELL_COST_REDUCTION:
        return self_spell_cost_reduction_handler(source) is not None
    if probe_id == _PROBE_PUBLIC_STATIC_CAST_COST_MODIFIER:
        return public_cast_cost_modifier_template(source) is not None
    if probe_id == _PROBE_PUBLIC_CAST_COST_MODIFIER_CLOSURE:
        return bool(
            self_spell_cost_reduction_handler(source) is not None
            or static_fixed_spell_cost_reduction_handler(source) is not None
            or public_cast_cost_modifier_v2_template(source) is not None
        )
    if probe_id == _PROBE_FIXED_CAST_LIFECYCLES:
        return fixed_cast_lifecycle_spec(source) is not None
    if probe_id == _PROBE_FIXED_CASTING_SURFACE:
        lifecycle = fixed_cast_lifecycle_spec(source)
        return bool(
            (lifecycle is not None and lifecycle.schema_version != HYBRID_WARP_LIFECYCLE_VERSION)
            or public_cast_cost_modifier_template(source) is not None
        )
    if probe_id == _PROBE_FIXED_ENTRY_RETURN_REQUIREMENTS:
        return fixed_entry_return_requirement_spec(source) is not None
    if probe_id == _PROBE_FIXED_PUBLIC_NUMERIC_DAMAGE_TARGET:
        return _matches_fixed_public_numeric_damage_target(source)
    if probe_id == _PROBE_SPELL_HISTORY_TRANSFORMATIONS:
        material = _without_parenthetical_reminder(source).strip()
        return bool(
            re.fullmatch(r"(?:Daybound|Nightbound)\.?", material, re.IGNORECASE)
            or re.fullmatch(
                r"At the beginning of each upkeep, if (?:no spells were cast "
                r"last turn|a player cast two or more spells last turn), "
                r"transform .+?\.?",
                material,
                re.IGNORECASE,
            )
        )
    if probe_id == _PROBE_FIXED_TOKEN_PRODUCTION:
        material = _without_parenthetical_reminder(source).strip()
        if fixed_token_creation_effect_template(material) is not None:
            return True
        if card_record is None:
            return False
        afterlife_parts = tuple(
            part.strip().rstrip(".") for part in material.split(",")
        )
        afterlife_matches = tuple(
            re.fullmatch(
                r"Afterlife (?P<count>[1-9]\d*)",
                part,
                re.IGNORECASE,
            )
            for part in afterlife_parts
        )
        return bool(
            "Afterlife" in getattr(card_record, "keywords", ())
            and afterlife_matches
            and all(
                match is not None
                and int(match.group("count")) <= 20
                for match in afterlife_matches
            )
        )
    if probe_id == _PROBE_TYPED_QUOTED_ABILITY_GRANT:
        if card_record is None:
            return False
        source_name, _source_is_permanent, _attachment_relation = (
            _source_face_context(card_record, ability or {})
        )
        return bool(
            fixed_query_quoted_ability_text(source) is not None
            or attached_quoted_ability_text(
                source,
                source_name=source_name,
            )
            is not None
        )
    if probe_id == _PROBE_PARTNER_WITH:
        return (
            partner_with_spec_for_material_line(
                _without_parenthetical_reminder(source)
            )
            is not None
        )
    if probe_id == _PROBE_FIXED_MANA_MADNESS:
        material = _without_parenthetical_reminder(source)
        return (
            fixed_madness_spec(
                material_line=material,
                oracle_line=source,
                line_index=0,
            )
            is not None
        )
    if probe_id == _PROBE_ORDINARY_SAGA_CHAPTER_PROGRAMS:
        if card_record is None or ability is None:
            raise WorkSelectionCohortMeasurementError(
                "Ordinary Saga chapter measurement requires card context"
            )
        _types, subtypes, _supertypes = type_parts(
            _source_face_type_line(card_record, ability)
        )
        return "saga" in subtypes and saga_chapter_line(source) is not None
    if probe_id == _PROBE_FIXED_ACTIVATION_ZONE_CHANGE_PREDICATES:
        if card_record is None or ability is None:
            raise WorkSelectionCohortMeasurementError(
                "Fixed activation zone-change measurement requires card context"
            )
        source_name, _source_is_permanent, _attachment_relation = (
            _source_face_context(card_record, ability)
        )
        parsed = parse_activated_abilities(
            card_name=source_name,
            oracle_text=source,
            keywords=getattr(card_record, "keywords", ()),
        )
        if len(parsed) != 1:
            return False
        lowered = fixed_activated_zone_change_cost(parsed[0])
        return bool(
            lowered.compiled_cost
            and len(lowered.choices) == 1
            and lowered.choices[0].fixed_zone_change_cost() is not None
        )
    if probe_id == _PROBE_FIXED_SOURCE_COUNTER_ACTIVATION_COST:
        if card_record is None or ability is None:
            raise WorkSelectionCohortMeasurementError(
                "Fixed source-counter activation-cost measurement requires "
                "card context"
            )
        source_name, _source_is_permanent, _attachment_relation = (
            _source_face_context(card_record, ability)
        )
        parsed = parse_activated_abilities(
            card_name=source_name,
            oracle_text=source,
            keywords=getattr(card_record, "keywords", ()),
        )
        return bool(
            len(parsed) == 1
            and parsed[0].compiled_cost
            and parsed[0].source_counter_removal_cost is not None
        )
    if probe_id == _PROBE_TOKEN:
        return any(
            fixed_token_creation_effect_template(body) is not None
            for body in _token_instruction_candidates(source)
        )
    if probe_id == _PROBE_EXILE:
        return any(
            targeted_exile_effect_template(body) is not None
            or public_zone_move_effect_template(body) is not None
            for body in _exile_instruction_candidates(source)
        )
    if probe_id == _PROBE_OPTIONAL_EFFECT:
        if card_record is None or ability is None:
            raise WorkSelectionCohortMeasurementError(
                "Fixed optional-effect measurement requires card context"
            )
        card_name, source_is_permanent, _attachment_relation = (
            _source_face_context(card_record, ability)
        )
        binding = fixed_counter_trigger_binding(
            _without_parenthetical_reminder(source),
            card_name=card_name,
        )
        if (
            binding is None
            or binding.variant in {
                *PUBLIC_EVENT_BINDING_CLOSURE_VARIANTS,
                *PUBLIC_ACTION_EVENT_BINDING_CLOSURE_VARIANTS,
                *MULTI_EVENT_BINDING_CLOSURE_VARIANTS,
            }
        ):
            return False
        compile_effect = partial(
            _reviewed_atomic_effect_template,
            card_name=card_name,
            source_is_permanent=source_is_permanent,
        )
        return any(
            fixed_optional_effect_template(
                body,
                compile_effect=compile_effect,
            )
            is not None
            for body in _optional_effect_instruction_candidates(binding.body)
        )
    if probe_id == _PROBE_TYPED_PUBLIC_EVENT_EFFECT_TRIGGER:
        if card_record is None or ability is None:
            raise WorkSelectionCohortMeasurementError(
                "Typed public-event measurement requires card context"
            )
        return _matches_typed_public_event_effect_trigger_probe(
            source,
            card_record=card_record,
            ability=ability,
        )
    if probe_id == _PROBE_PUBLIC_EVENT_BINDING_CLOSURE:
        if card_record is None or ability is None:
            raise WorkSelectionCohortMeasurementError(
                "Public event-binding closure measurement requires card "
                "context"
            )
        return _matches_public_event_binding_closure_probe(
            source,
            card_record=card_record,
            ability=ability,
        )
    if probe_id == _PROBE_PUBLIC_ACTION_EVENT_BINDING_CLOSURE:
        if card_record is None or ability is None:
            raise WorkSelectionCohortMeasurementError(
                "Public-action event-binding closure measurement requires "
                "card context"
            )
        return _matches_public_action_event_binding_closure_probe(
            source,
            card_record=card_record,
            ability=ability,
        )
    if probe_id == _PROBE_FIXED_MULTI_EVENT_TRIGGER:
        if card_record is None or ability is None:
            raise WorkSelectionCohortMeasurementError(
                "Fixed multi-event trigger measurement requires card context"
            )
        return _matches_fixed_multi_event_trigger_probe(
            source,
            card_record=card_record,
            ability=ability,
        )
    if probe_id == _PROBE_ABILITY_WORD_PUBLIC_EVENT_TRIGGER:
        if card_record is None or ability is None:
            raise WorkSelectionCohortMeasurementError(
                "Ability-word public-event measurement requires card context"
            )
        return _matches_ability_word_public_event_trigger_probe(
            source,
            card_record=card_record,
            ability=ability,
        )
    if probe_id == _PROBE_OPTIONAL_MANA_PAYMENT:
        if card_record is None or ability is None:
            raise WorkSelectionCohortMeasurementError(
                "Fixed optional mana-payment measurement requires card context"
            )
        card_name, source_is_permanent, attachment_relation = (
            _source_face_context(card_record, ability)
        )
        material = _without_parenthetical_reminder(source)
        binding = fixed_counter_trigger_binding(
            material,
            card_name=card_name,
        )
        source_self = _source_self_zone_trigger_match(
            material,
            card_name=card_name,
        )
        body = (
            binding.body
            if binding is not None
            else source_self.group("body")
            if source_self is not None
            else ""
        )
        return bool(
            body
            and fixed_optional_mana_payment_template(
                body,
                compile_effect=partial(
                    _effect_template,
                    card_name=card_name,
                    source_is_permanent=source_is_permanent,
                    source_attachment_relation=attachment_relation,
                ),
            )
            is not None
        )
    if probe_id == _PROBE_REGENERATION:
        if card_record is None or ability is None:
            raise WorkSelectionCohortMeasurementError(
                "Fixed-regeneration measurement requires card context"
            )
        card_name, source_is_permanent, attachment_relation = (
            _source_face_context(card_record, ability)
        )
        return any(
            fixed_regeneration_effect_template(
                body,
                card_name=card_name,
                source_is_permanent=source_is_permanent,
                source_attachment_relation=attachment_relation,
            )
            is not None
            or (
                (template := destruction_effect_template(body)) is not None
                and template.regeneration_prohibited
            )
            for body in _fixed_regeneration_instruction_candidates(source)
        )
    if probe_id == _PROBE_SPELL_CAST_CHARACTERISTIC:
        if card_record is None or ability is None:
            raise WorkSelectionCohortMeasurementError(
                "Spell-cast characteristic measurement requires card context"
            )
        return _matches_spell_cast_characteristic_probe(
            source,
            card_record=card_record,
            ability=ability,
        )
    if probe_id == _PROBE_TYPED_SPELL_CAST_FACT_PREDICATE:
        if card_record is None or ability is None:
            raise WorkSelectionCohortMeasurementError(
                "Typed spell-cast fact measurement requires card context"
            )
        return _matches_typed_spell_cast_fact_probe(
            source,
            card_record=card_record,
            ability=ability,
        )
    if probe_id == _PROBE_FIXED_SOURCE_PRONOUN_DAMAGE_TRIGGER:
        if card_record is None or ability is None:
            raise WorkSelectionCohortMeasurementError(
                "Fixed source-pronoun damage-trigger measurement requires "
                "card context"
            )
        card_name, _source_is_permanent, _attachment_relation = (
            _source_face_context(card_record, ability)
        )
        binding = _source_self_zone_trigger_match(
            _without_parenthetical_reminder(source),
            card_name=card_name,
        )
        return bool(
            binding is not None
            and binding.group("event").casefold() in {"enters", "dies"}
            and source_pronoun_damage_effect_template(binding.group("body"))
            is not None
        )
    if probe_id == _PROBE_FIXED_BATTLEFIELD_QUERY_CHARACTERISTIC:
        return any(
            handler(source) is not None
            for handler in (
                fixed_query_characteristic_grant_handler,
                fixed_query_keyword_grant_handler,
                fixed_power_toughness_anthem_handler,
            )
        )
    if probe_id == _PROBE_ATTACHED_CHARACTERISTIC_CLOSURE:
        if card_record is None or ability is None:
            raise WorkSelectionCohortMeasurementError(
                "Attached-characteristic measurement requires card context"
            )
        source_name, _source_is_permanent, _attachment_relation = (
            _source_face_context(card_record, ability)
        )
        return (
            attached_fixed_characteristics_handler(
                source,
                source_name=source_name,
            )
            is not None
        )
    if probe_id == _PROBE_FIXED_FACE_DOWN_LIFECYCLE:
        material = _without_parenthetical_reminder(source)
        method = compile_fixed_mana_face_down_method(material)
        if method is not None:
            return method.method in {
                DISGUISE_CAST_METHOD,
                MEGAMORPH_CAST_METHOD,
            }
        binding = fixed_counter_trigger_binding(material)
        return bool(
            binding is not None
            and binding.event.value == "permanent.turned_face_up"
            and binding.variant == "source_turned_face_up"
        )
    if probe_id == _PROBE_TYPED_PUBLIC_STATE_CHARACTERISTIC_QUERY:
        if card_record is None or ability is None:
            raise WorkSelectionCohortMeasurementError(
                "Typed public-state characteristic measurement requires card context"
            )
        source_name, _source_is_permanent, _attachment_relation = (
            _source_face_context(card_record, ability)
        )
        return _matches_typed_public_state_characteristic_query(
            source,
            source_name=source_name,
        )
    if probe_id == _PROBE_FIXED_LIBRARY_SELECTION:
        return any(
            fixed_library_selection_effect_template(body) is not None
            for body in _fixed_library_selection_instruction_candidates(
                source
            )
        )
    if probe_id == _PROBE_TRIGGER_ABILITY_WORD_CARRIER:
        material = _without_parenthetical_reminder(source)
        match = re.fullmatch(
            r"[A-Za-z][A-Za-z ']+\s+[—-]\s+(?P<body>.+)",
            material,
        )
        return bool(
            match is not None
            and re.match(
                r"^(?:when|whenever|at the beginning of)\b",
                match.group("body"),
                re.IGNORECASE,
            )
        )
    raise WorkSelectionCohortMeasurementError(
        f"Unknown cohort measurement probe: {probe_id}"
    )


def _public_static_action_legality_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure exact nodes through the shared static action-legality owners."""

    handler_ids = {
        "restriction.activation.fixed-public.v1",
        "rule.cast.limit.once-per-turn.v1",
        "rule.cast.prohibition.fixed-public.v1",
        "rule.cast.timing.fixed-query.v1",
        "rule.stack.uncounterable.fixed-query.v1",
    }
    registry = load_default_capability_registry()
    matched_abilities = 0
    matched_cards: dict[str, int] = {}
    complete_cards = 0
    residual_reduction = 0
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        candidates = [
            ability
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
            and _matches_probe(
                probe_id,
                _source_line(record, ability),
                card_record=record,
                ability=ability,
            )
        ]
        if not candidates:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        nodes = {
            node.node_id: node
            for face in compiled.faces
            for node in face.nodes
        }
        represented = [
            ability
            for ability in candidates
            if (
                (node := nodes.get(str(ability.get("ability_id") or "")))
                is not None
                and node.exact
                and any(
                    descriptor.get("handler_id") in handler_ids
                    for descriptor in node.handlers
                )
            )
        ]
        if not represented:
            continue
        matched_abilities += len(represented)
        residual_reduction += sum(
            max(1, len(ability.get("residuals", ())))
            for ability in represented
        )
        remaining = sum(
            not node.exact
            for face in compiled.faces
            for node in face.nodes
        )
        matched_cards[oracle_id] = remaining
        complete_cards += compiled.status == "exact"
    reaches_floor = (
        complete_cards >= int(coverage["minimum_complete_card_gain"])
        or matched_abilities >= int(coverage["minimum_exact_ability_gain"])
        or residual_reduction
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=complete_cards,
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=matched_abilities,
        residual_reduction=residual_reduction,
        reaches_floor=reaches_floor,
    )


_FIXED_ALL_DAMAGE_PREVENTION_FAMILIES = frozenset(
    {
        "continuous_layer:affected-player-ordering",
        "continuous_layer:continuous-effect-layers-and-dependencies",
        "event_binding:intervening-if-and-reflexive-trigger-grammar",
        "event_binding:normalized-event-binding",
        "replacement:damage-prevention",
        "replacement:replacement-applicability",
        "replacement:self-replacement-and-prevention-ordering",
        "target_or_choice:target-predicate",
    }
)


def _ability_family_ids(ability: Mapping[str, Any]) -> set[str]:
    return {
        str(family_id)
        for residual in ability.get("residuals", ())
        for family_id in residual.get("family_ids", ())
    }


def _fixed_all_damage_prevention_specs_for_ability(
    source: str,
    *,
    card_record: Any,
    ability: Mapping[str, Any],
) -> tuple[Any, ...] | None:
    if not _ability_family_ids(ability).issubset(
        _FIXED_ALL_DAMAGE_PREVENTION_FAMILIES
    ):
        return None
    source_name, _source_is_permanent, _attachment_relation = (
        _source_face_context(card_record, ability)
    )
    kind = str(ability.get("kind") or "")
    material = _without_parenthetical_reminder(source)
    bodies: list[str] = []
    if kind in {"spell_ability", "static_ability"}:
        bodies.append(material)
    elif kind == "activated_ability":
        parsed = parse_activated_abilities(
            card_name=source_name,
            oracle_text=material,
            keywords=getattr(card_record, "keywords", ()),
        )
        if len(parsed) == 1:
            bodies.append(parsed[0].effect_text)
    elif kind == "triggered_ability":
        binding = fixed_counter_trigger_binding(
            material,
            card_name=source_name,
        )
        if binding is not None:
            bodies.append(binding.body)
    expected_duration = (
        "static" if kind == "static_ability" else "until_end_of_turn"
    )
    for body in bodies:
        specs = fixed_all_damage_prevention_specs(
            body,
            card_name=source_name,
        )
        if specs is not None and all(
            spec.duration == expected_duration for spec in specs
        ):
            return specs
    return None


def _fixed_all_damage_prevention_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure the closed static and turn-bound all-prevention grammar."""

    parsed_by_card: dict[str, list[Mapping[str, Any]]] = {}
    prevention_carriers_by_card: dict[str, list[Mapping[str, Any]]] = {}
    cards_by_id: dict[str, Mapping[str, Any]] = {}
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        cards_by_id[oracle_id] = card
        for ability in card.get("abilities", []):
            if ability.get("status") == "exact":
                continue
            source = _source_line(record, ability)
            if "prevent all" in source.casefold() and "damage" in source.casefold():
                prevention_carriers_by_card.setdefault(oracle_id, []).append(ability)
            if _fixed_all_damage_prevention_specs_for_ability(
                source,
                card_record=record,
                ability=ability,
            ) is not None:
                parsed_by_card.setdefault(oracle_id, []).append(ability)

    registry = load_default_capability_registry()
    matched_by_card: dict[str, list[Mapping[str, Any]]] = {}
    compiled_by_card: dict[str, Any] = {}
    for oracle_id, parsed in parsed_by_card.items():
        record = cards_by_oracle_id[oracle_id]
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        represented_lines = {
            node.span.line
            for face in compiled.faces
            for node in face.nodes
            if node.exact
            and (
                any(
                    handler.get("handler_id") == "prevention.damage.all.v1"
                    for handler in node.handlers
                )
                or any(
                    effect.get("op") == "create_damage_prevention_shield"
                    and effect.get("scope") is not None
                    for effect in node.effects
                )
            )
        }
        represented = [
            ability
            for ability in parsed
            if int(ability["source_line"]) in represented_lines
        ]
        if represented:
            matched_by_card[oracle_id] = represented
            compiled_by_card[oracle_id] = compiled

    affected_carriers = sum(len(values) for values in matched_by_card.values())
    complete_cards = 0
    exact_siblings = 0
    remaining_sibling_nodes = 0
    expected_residual_reduction = 0
    one_additional = 0
    two_additional = 0
    unsupported_sibling_cards = 0
    unsupported_grammar_cards: set[str] = set()
    for oracle_id, matched in matched_by_card.items():
        card = cards_by_id[oracle_id]
        compiled = compiled_by_card[oracle_id]
        exact_siblings += sum(
            ability.get("status") == "exact"
            for ability in card.get("abilities", ())
        )
        remaining = [
            node
            for face in compiled.faces
            for node in face.nodes
            if not node.exact
        ]
        base_residuals = sum(
            max(1, len(ability.get("residuals", ())))
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        )
        expected_residual_reduction += max(
            0,
            base_residuals - len(compiled.material_residuals),
        )
        remaining_sibling_nodes += len(remaining)
        one_additional += len(remaining) == 1
        two_additional += len(remaining) == 2
        if compiled.status == "exact":
            complete_cards += 1
        if remaining:
            unsupported_sibling_cards += 1
        if any(
            ability not in matched
            for ability in prevention_carriers_by_card.get(oracle_id, ())
        ):
            unsupported_grammar_cards.add(oracle_id)
    unsupported_grammar_cards.update(
        set(prevention_carriers_by_card) - set(matched_by_card)
    )
    reaches_floor = (
        complete_cards >= int(coverage["minimum_complete_card_gain"])
        or affected_carriers >= int(coverage["minimum_exact_ability_gain"])
        or expected_residual_reduction
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_by_card),
        complete_gain=complete_cards,
        blocker_counts=(one_additional, two_additional),
        ability_gain=affected_carriers,
        residual_reduction=expected_residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": affected_carriers,
            "existing_exact_sibling_nodes": exact_siblings,
            "remaining_residual_sibling_nodes": remaining_sibling_nodes,
            "trusted_program_transitions": complete_cards,
            "unresolved_program_transitions": len(matched_by_card) - complete_cards,
            "expected_oracle_residual_reduction": expected_residual_reduction,
            "expected_card_program_residual_reduction": expected_residual_reduction,
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": unsupported_sibling_cards,
            "cards_excluded_by_unsupported_grammar": len(
                unsupported_grammar_cards
            ),
        },
    )


def _attached_quoted_ability_grant_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure only exact inner programs inside accepted attachment shells."""

    legacy_probe = probe_id == _PROBE_ATTACHED_QUOTED_ABILITY_GRANT
    cards_by_id: dict[str, Mapping[str, Any]] = {}
    quote_carriers_by_card: dict[str, list[Mapping[str, Any]]] = {}
    parsed_by_card: dict[str, list[Mapping[str, Any]]] = {}
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        cards_by_id[oracle_id] = card
        for ability in card.get("abilities", []):
            if ability.get("status") == "exact":
                continue
            source = _source_line(record, ability)
            if not legacy_probe:
                source = _without_parenthetical_reminder(source)
            lowered = source.casefold()
            if (
                lowered.startswith(
                    ("enchanted creature ", "equipped creature ")
                )
                and source.count('"') >= 2
            ):
                quote_carriers_by_card.setdefault(oracle_id, []).append(ability)
            if attached_quoted_ability_text(
                source,
                source_name=str(record.name),
            ) is not None:
                parsed_by_card.setdefault(oracle_id, []).append(ability)

    registry = load_default_capability_registry()
    matched_by_card: dict[str, list[Mapping[str, Any]]] = {}
    compiled_by_card: dict[str, Any] = {}
    exact_nodes_by_card: dict[str, int] = {}
    for oracle_id, parsed in parsed_by_card.items():
        record = cards_by_oracle_id[oracle_id]
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        represented: list[Mapping[str, Any]] = []
        exact_node_count = 0
        for ability in parsed:
            face_id = str(ability.get("face_id") or "front")
            source_line = int(ability["source_line"])
            face = next(
                (
                    value
                    for value in compiled.faces
                    if value.face_id == face_id
                ),
                None,
            )
            if face is None:
                continue
            line_nodes = [
                node for node in face.nodes if node.span.line == source_line
            ]
            outer = any(
                node.exact
                and node.template_id
                == "continuous-attached-fixed-characteristics-"
                "granted-ability-v1"
                for node in line_nodes
            )
            inner = [
                node
                for node in line_nodes
                if node.exact and node.kind.startswith("granted_")
            ]
            if outer and len(inner) == 1 and (
                legacy_probe or inner[0].kind in {
                    GRANTED_ACTIVATED_ABILITY_KIND,
                    GRANTED_MANA_ABILITY_KIND,
                    GRANTED_TRIGGERED_ABILITY_KIND,
                }
            ):
                represented.append(ability)
                exact_node_count += 2
        if represented:
            matched_by_card[oracle_id] = represented
            compiled_by_card[oracle_id] = compiled
            exact_nodes_by_card[oracle_id] = exact_node_count

    affected_carriers = sum(len(values) for values in matched_by_card.values())
    exact_node_gain = sum(exact_nodes_by_card.values())
    complete_cards = 0
    exact_siblings = 0
    remaining_sibling_nodes = 0
    expected_residual_reduction = 0
    one_additional = 0
    two_additional = 0
    unsupported_sibling_cards = 0
    newly_applicable_high_risk_pairs: set[tuple[str, str]] = set()
    for oracle_id in matched_by_card:
        card = cards_by_id[oracle_id]
        compiled = compiled_by_card[oracle_id]
        exact_siblings += sum(
            ability.get("status") == "exact"
            for ability in card.get("abilities", ())
        )
        remaining = [
            node
            for face in compiled.faces
            for node in face.nodes
            if not node.exact
        ]
        remaining_sibling_nodes += len(remaining)
        one_additional += len(remaining) == 1
        two_additional += len(remaining) == 2
        unsupported_sibling_cards += bool(remaining)
        base_residuals = sum(
            max(1, len(ability.get("residuals", ())))
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        )
        expected_residual_reduction += max(
            0,
            base_residuals - len(compiled.material_residuals),
        )
        complete_cards += compiled.status == "exact"
        capabilities = {
            capability
            for face in compiled.faces
            for node in face.nodes
            if node.exact
            for capability in node.capability_dependencies
        }
        newly_applicable_high_risk_pairs.update(
            pair
            for pair in _ATTACHED_GRANT_HIGH_RISK_CAPABILITY_PAIRS
            if set(pair).issubset(capabilities)
        )

    unsupported_grammar_cards = set(quote_carriers_by_card) - set(
        matched_by_card
    )
    unsupported_grammar_cards.update(
        oracle_id
        for oracle_id, carriers in quote_carriers_by_card.items()
        if any(
            ability not in matched_by_card.get(oracle_id, ())
            for ability in carriers
        )
    )
    reaches_floor = (
        complete_cards >= int(coverage["minimum_complete_card_gain"])
        or exact_node_gain >= int(coverage["minimum_exact_ability_gain"])
        or expected_residual_reduction
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_by_card),
        complete_gain=complete_cards,
        blocker_counts=(one_additional, two_additional),
        ability_gain=exact_node_gain,
        residual_reduction=expected_residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": affected_carriers,
            "existing_exact_sibling_nodes": exact_siblings,
            "remaining_residual_sibling_nodes": remaining_sibling_nodes,
            "trusted_program_transitions": complete_cards,
            "unresolved_program_transitions": (
                len(matched_by_card) - complete_cards
            ),
            "expected_oracle_residual_reduction": (
                expected_residual_reduction
            ),
            "expected_card_program_residual_reduction": (
                expected_residual_reduction
            ),
            "newly_applicable_high_risk_pairs": len(
                newly_applicable_high_risk_pairs
            ),
            "cards_excluded_by_unsupported_sibling": (
                unsupported_sibling_cards
            ),
            "cards_excluded_by_unsupported_grammar": len(
                unsupported_grammar_cards
            ),
        },
    )


def _source_combat_growth_trigger_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure exact source-self combat growth through integrated owners."""

    cards_by_id: dict[str, Mapping[str, Any]] = {}
    broad_carriers: dict[str, list[Mapping[str, Any]]] = {}
    matched_carriers: dict[str, list[Mapping[str, Any]]] = {}
    broad = re.compile(
        r"^Whenever this creature "
        r"(?:attacks|blocks|becomes blocked|deals combat damage)\b.*"
        r"(?:gets [+-]|counter on (?:it|this creature))",
        re.IGNORECASE,
    )
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        cards_by_id[oracle_id] = card
        for ability in card.get("abilities", []):
            if ability.get("status") == "exact":
                continue
            source = _source_line(record, ability)
            if broad.search(source):
                broad_carriers.setdefault(oracle_id, []).append(ability)
            if _matches_probe(
                probe_id,
                source,
                card_record=record,
                ability=ability,
            ):
                matched_carriers.setdefault(oracle_id, []).append(ability)

    registry = load_default_capability_registry()
    represented_by_card: dict[str, list[Mapping[str, Any]]] = {}
    compiled_by_card: dict[str, Any] = {}
    for oracle_id, carriers in matched_carriers.items():
        compiled = compile_oracle_card(
            cards_by_oracle_id[oracle_id],
            capability_registry=registry,
            capability_profile="commander_review",
        )
        represented: list[Mapping[str, Any]] = []
        for ability in carriers:
            face_id = str(ability.get("face_id") or "front")
            source_line = int(ability["source_line"])
            face = next(
                (value for value in compiled.faces if value.face_id == face_id),
                None,
            )
            if face is None:
                continue
            nodes = [
                node
                for node in face.nodes
                if node.span.line == source_line
                and node.exact
                and len(node.effects) == 1
                and node.effects[0].get("card") == SOURCE_ZONE_OBJECT
                and node.effects[0].get("op")
                in {"modify_stats_until_end_of_turn", "place_counters"}
                and "current_ability_fragment_required" in node.runtime_coverage
            ]
            if len(nodes) == 1:
                represented.append(ability)
        if represented:
            represented_by_card[oracle_id] = represented
            compiled_by_card[oracle_id] = compiled

    affected_carriers = sum(
        len(values) for values in represented_by_card.values()
    )
    complete_cards = 0
    exact_siblings = 0
    remaining_sibling_nodes = 0
    expected_residual_reduction = 0
    one_additional = 0
    two_additional = 0
    unsupported_sibling_cards = 0
    for oracle_id, represented in represented_by_card.items():
        card = cards_by_id[oracle_id]
        compiled = compiled_by_card[oracle_id]
        exact_siblings += sum(
            ability.get("status") == "exact"
            for ability in card.get("abilities", ())
        )
        remaining = [
            node
            for face in compiled.faces
            for node in face.nodes
            if not node.exact
        ]
        remaining_sibling_nodes += len(remaining)
        one_additional += len(remaining) == 1
        two_additional += len(remaining) == 2
        unsupported_sibling_cards += bool(remaining)
        base_residuals = sum(
            max(1, len(ability.get("residuals", ())))
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        )
        expected_residual_reduction += max(
            0,
            base_residuals - len(compiled.material_residuals),
        )
        complete_cards += compiled.status == "exact"
        if len(represented) != len(matched_carriers[oracle_id]):
            raise WorkSelectionCohortMeasurementError(
                "Source combat-growth probe matched a carrier without one "
                "exact integrated node"
            )

    unsupported_grammar_cards = set(broad_carriers) - set(
        represented_by_card
    )
    unsupported_grammar_cards.update(
        oracle_id
        for oracle_id, carriers in broad_carriers.items()
        if any(
            ability not in represented_by_card.get(oracle_id, ())
            for ability in carriers
        )
    )
    reaches_floor = (
        complete_cards >= int(coverage["minimum_complete_card_gain"])
        or affected_carriers >= int(coverage["minimum_exact_ability_gain"])
        or expected_residual_reduction
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(represented_by_card),
        complete_gain=complete_cards,
        blocker_counts=(one_additional, two_additional),
        ability_gain=affected_carriers,
        residual_reduction=expected_residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": affected_carriers,
            "existing_exact_sibling_nodes": exact_siblings,
            "remaining_residual_sibling_nodes": remaining_sibling_nodes,
            "trusted_program_transitions": complete_cards,
            "unresolved_program_transitions": (
                len(represented_by_card) - complete_cards
            ),
            "expected_oracle_residual_reduction": expected_residual_reduction,
            "expected_card_program_residual_reduction": (
                expected_residual_reduction
            ),
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": (
                unsupported_sibling_cards
            ),
            "cards_excluded_by_unsupported_grammar": len(
                unsupported_grammar_cards
            ),
        },
    )


def _fixed_entry_return_requirement_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure exact entry-return triggers through event and choice owners."""

    registry = load_default_capability_registry()
    cards_by_id: dict[str, Mapping[str, Any]] = {}
    broad_cards: set[str] = set()
    matched_by_card: dict[str, list[Mapping[str, Any]]] = {}
    represented_by_card: dict[str, list[Mapping[str, Any]]] = {}
    compiled_by_card: dict[str, Any] = {}
    broad = re.compile(
        r"^When .+ enters, (?:sacrifice it unless you )?return .+ owner's hand",
        re.IGNORECASE,
    )
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        cards_by_id[oracle_id] = card
        for ability in card.get("abilities", []):
            if ability.get("status") == "exact":
                continue
            source = _source_line(record, ability)
            if broad.search(source):
                broad_cards.add(oracle_id)
            if _matches_probe(
                probe_id,
                source,
                card_record=record,
                ability=ability,
            ):
                matched_by_card.setdefault(oracle_id, []).append(ability)

    for oracle_id, carriers in matched_by_card.items():
        compiled = compile_oracle_card(
            cards_by_oracle_id[oracle_id],
            capability_registry=registry,
            capability_profile="commander_review",
        )
        represented: list[Mapping[str, Any]] = []
        for ability in carriers:
            face_id = str(ability.get("face_id") or "front")
            source_line = int(ability["source_line"])
            face = next(
                (value for value in compiled.faces if value.face_id == face_id),
                None,
            )
            if face is None:
                continue
            nodes = [
                node
                for node in face.nodes
                if node.span.line == source_line
                and node.exact
                and node.template_id
                == "fixed-typed-effect-entry-return-public-zone-trigger-v1"
                and len(node.effects) == 1
                and node.effects[0].get("op")
                in {"bounce", "choose_cards_apnap", "choose_option"}
                and CURRENT_ABILITY_FRAGMENT_COVERAGE in node.runtime_coverage
                and "choice.controller.fixed_return_owner_hand"
                in node.capability_dependencies
            ]
            if len(nodes) == 1:
                represented.append(ability)
        if represented:
            represented_by_card[oracle_id] = represented
            compiled_by_card[oracle_id] = compiled

    affected_carriers = sum(len(value) for value in represented_by_card.values())
    complete_cards = 0
    exact_siblings = 0
    remaining_siblings = 0
    expected_residual_reduction = 0
    one_additional = 0
    two_additional = 0
    unsupported_sibling_cards = 0
    for oracle_id, represented in represented_by_card.items():
        card = cards_by_id[oracle_id]
        compiled = compiled_by_card[oracle_id]
        exact_siblings += sum(
            ability.get("status") == "exact"
            for ability in card.get("abilities", ())
        )
        remaining = [
            node
            for face in compiled.faces
            for node in face.nodes
            if not node.exact
        ]
        remaining_siblings += len(remaining)
        one_additional += len(remaining) == 1
        two_additional += len(remaining) == 2
        unsupported_sibling_cards += bool(remaining)
        base_residuals = sum(
            max(1, len(ability.get("residuals", ())))
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        )
        expected_residual_reduction += max(
            0, base_residuals - len(compiled.material_residuals)
        )
        complete_cards += compiled.status == "exact"
        if len(represented) != len(matched_by_card[oracle_id]):
            raise WorkSelectionCohortMeasurementError(
                "Entry-return probe matched a carrier without one exact "
                "integrated node"
            )

    reaches_floor = (
        complete_cards >= int(coverage["minimum_complete_card_gain"])
        or affected_carriers >= int(coverage["minimum_exact_ability_gain"])
        or expected_residual_reduction
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(represented_by_card),
        complete_gain=complete_cards,
        blocker_counts=(one_additional, two_additional),
        ability_gain=affected_carriers,
        residual_reduction=expected_residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": affected_carriers,
            "existing_exact_sibling_nodes": exact_siblings,
            "remaining_residual_sibling_nodes": remaining_siblings,
            "trusted_program_transitions": complete_cards,
            "unresolved_program_transitions": len(represented_by_card) - complete_cards,
            "expected_oracle_residual_reduction": expected_residual_reduction,
            "expected_card_program_residual_reduction": expected_residual_reduction,
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": unsupported_sibling_cards,
            "cards_excluded_by_unsupported_grammar": len(
                broad_cards - set(represented_by_card)
            ),
        },
    )


def _self_spell_cost_reduction_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure integrated selected-face self-reduction programs."""

    registry = load_default_capability_registry()
    matched_cards: dict[str, int] = {}
    matched_abilities = 0
    exact_nodes = 0
    complete_cards = 0
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        unresolved = [
            ability
            for ability in card.get("abilities", [])
            if ability.get("status") != "exact"
        ]
        matched = [
            ability
            for ability in unresolved
            if _matches_probe(
                probe_id,
                _source_line(record, ability),
                card_record=record,
                ability=ability,
            )
        ]
        if not matched:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        represented_lines = {
            node.span.line
            for face in compiled.faces
            for node in face.nodes
            if node.exact
            and any(
                handler.get("handler_id")
                == SELF_SPELL_COST_REDUCTION_HANDLER_ID
                for handler in node.handlers
            )
        }
        matched_lines = {int(ability["source_line"]) for ability in matched}
        if not matched_lines <= represented_lines:
            raise WorkSelectionCohortMeasurementError(
                "Self spell-cost probe matched a carrier without an exact "
                f"integrated node on {record.name}"
            )
        matched_cards[oracle_id] = len(unresolved) - len(matched)
        matched_abilities += len(matched)
        exact_nodes += len(matched_lines)
        if compiled.status == "exact":
            complete_cards += 1
    reaches_floor = (
        complete_cards >= int(coverage["minimum_complete_card_gain"])
        or exact_nodes >= int(coverage["minimum_exact_ability_gain"])
        or matched_abilities
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=complete_cards,
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=exact_nodes,
        residual_reduction=matched_abilities,
        reaches_floor=reaches_floor,
    )


def _public_cast_cost_modifier_closure_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure the integrated public total-cost modifier closure."""

    registry = load_default_capability_registry()
    matched_cards: dict[str, int] = {}
    matched_abilities = 0
    complete_cards = 0
    exact_siblings = 0
    residual_siblings = 0
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        unresolved = [
            ability
            for ability in card.get("abilities", [])
            if ability.get("status") != "exact"
        ]
        potential = [
            ability
            for ability in unresolved
            if _matches_probe(
                probe_id,
                _source_line(record, ability),
                card_record=record,
                ability=ability,
            )
        ]
        if not potential:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        represented_lines = {
            node.span.line
            for face in compiled.faces
            for node in face.nodes
            if node.exact
            and node.event == "cast.cost.modify"
            and any(
                handler.get("handler_id")
                in {
                    FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
                    SELF_SPELL_COST_REDUCTION_HANDLER_ID,
                }
                for handler in node.handlers
            )
        }
        represented = [
            ability
            for ability in potential
            if int(ability.get("source_line") or 0) in represented_lines
        ]
        if not represented:
            continue
        matched_cards[oracle_id] = len(unresolved) - len(represented)
        matched_abilities += len(represented)
        exact_siblings += sum(
            ability.get("status") == "exact"
            for ability in card.get("abilities", ())
        )
        residual_siblings += sum(
            1
            for face in compiled.faces
            for node in face.nodes
            if not node.exact
        )
        if compiled.status == "exact":
            complete_cards += 1
    reaches_floor = (
        complete_cards >= int(coverage["minimum_complete_card_gain"])
        or matched_abilities >= int(coverage["minimum_exact_ability_gain"])
        or matched_abilities
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=complete_cards,
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=matched_abilities,
        residual_reduction=matched_abilities,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": matched_abilities,
            "existing_exact_sibling_nodes": exact_siblings,
            "remaining_residual_sibling_nodes": residual_siblings,
            "trusted_program_transitions": complete_cards,
            "unresolved_program_transitions": len(matched_cards) - complete_cards,
            "expected_oracle_residual_reduction": matched_abilities,
            "expected_card_program_residual_reduction": matched_abilities,
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": (
                len(matched_cards) - complete_cards
            ),
            "cards_excluded_by_unsupported_grammar": 0,
        },
    )


def _public_event_binding_closure_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure only newly exact bindings in the bounded public-event closure."""

    registry = load_default_capability_registry()
    matched_cards: dict[str, int] = {}
    exact_ability_gain = 0
    complete_cards = 0
    one_additional = 0
    two_additional = 0
    residual_reduction = 0
    existing_exact_siblings = 0
    remaining_residual_siblings = 0
    unsupported_sibling_cards = 0
    unsupported_grammar_cards: set[str] = set()
    newly_applicable_high_risk_pairs: set[tuple[str, str]] = set()
    matcher = {
        _PROBE_PUBLIC_ACTION_EVENT_BINDING_CLOSURE: (
            _matches_public_action_event_binding_closure_probe
        ),
        _PROBE_FIXED_MULTI_EVENT_TRIGGER: (
            _matches_fixed_multi_event_trigger_probe
        ),
    }.get(probe_id, _matches_public_event_binding_closure_probe)
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        potential = [
            ability
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
            and matcher(
                _source_line(record, ability),
                card_record=record,
                ability=ability,
            )
        ]
        if not potential:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        represented_keys = {
            (face.face_id, node.span.line)
            for face in compiled.faces
            for node in face.nodes
            if node.exact
            and node.template_id
            in FIXED_TYPED_EVENT_EFFECT_TRIGGER_TEMPLATE_IDS
            and node.runtime_coverage
            and CURRENT_ABILITY_FRAGMENT_COVERAGE in node.runtime_coverage
        }
        represented = [
            ability
            for ability in potential
            if (
                str(ability.get("face_id") or "front"),
                int(ability.get("source_line") or 0),
            )
            in represented_keys
        ]
        if not represented:
            unsupported_grammar_cards.add(oracle_id)
            continue
        if len(represented) != len(potential):
            unsupported_grammar_cards.add(oracle_id)
        capabilities = {
            capability
            for face in compiled.faces
            for node in face.nodes
            if node.exact
            for capability in node.capability_dependencies
        }
        newly_applicable_high_risk_pairs.update(
            pair
            for pair in _PUBLIC_EVENT_BINDING_HIGH_RISK_CAPABILITY_PAIRS
            if set(pair).issubset(capabilities)
        )
        exact_ability_gain += len(represented)
        matched_cards[oracle_id] = len(represented)
        remaining = [
            node
            for face in compiled.faces
            for node in face.nodes
            if not node.exact
        ]
        existing_exact_siblings += sum(
            ability.get("status") == "exact"
            for ability in card.get("abilities", ())
        )
        remaining_residual_siblings += len(remaining)
        one_additional += len(remaining) == 1
        two_additional += len(remaining) == 2
        if compiled.status == "exact":
            complete_cards += 1
        else:
            unsupported_sibling_cards += 1
        base_residuals = sum(
            max(1, len(ability.get("residuals", ())))
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        )
        residual_reduction += max(
            0,
            base_residuals - len(compiled.material_residuals),
        )
    reaches_floor = (
        complete_cards >= int(coverage["minimum_complete_card_gain"])
        or exact_ability_gain >= int(coverage["minimum_exact_ability_gain"])
        or residual_reduction
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=complete_cards,
        blocker_counts=(one_additional, two_additional),
        ability_gain=exact_ability_gain,
        residual_reduction=residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": exact_ability_gain,
            "existing_exact_sibling_nodes": existing_exact_siblings,
            "remaining_residual_sibling_nodes": remaining_residual_siblings,
            "trusted_program_transitions": complete_cards,
            "unresolved_program_transitions": (
                len(matched_cards) - complete_cards
            ),
            "expected_oracle_residual_reduction": residual_reduction,
            "expected_card_program_residual_reduction": residual_reduction,
            "newly_applicable_high_risk_pairs": len(
                newly_applicable_high_risk_pairs
            ),
            "cards_excluded_by_unsupported_sibling": (
                unsupported_sibling_cards
            ),
            "cards_excluded_by_unsupported_grammar": len(
                unsupported_grammar_cards
            ),
        },
    )


def _trigger_ability_word_carrier_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure trigger carriers that become exact through existing owners."""

    registry = load_default_capability_registry()
    matched_abilities = 0
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        candidates = [
            ability
            for ability in card.get("abilities", [])
            if ability.get("status") != "exact"
            and _matches_probe(
                probe_id,
                _source_line(record, ability),
                card_record=record,
                ability=ability,
            )
        ]
        if not candidates:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        nodes = {
            node.node_id: node
            for face in compiled.faces
            for node in face.nodes
        }
        card_matches = sum(
            node is not None
            and node.exact
            and node.kind == "triggered_ability"
            for ability in candidates
            for node in (nodes.get(str(ability.get("ability_id") or "")),)
        )
        if not card_matches:
            continue
        matched_abilities += card_matches
        matched_cards[oracle_id] = len(
            set(card.get("minimum_known_blocker_set", [])) - member_ids
        )
        if compiled.status == "exact":
            complete_cards.add(oracle_id)
    reaches_floor = (
        len(complete_cards) >= int(coverage["minimum_complete_card_gain"])
        or matched_abilities >= int(coverage["minimum_exact_ability_gain"])
        or matched_abilities
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=matched_abilities,
        residual_reduction=matched_abilities,
        reaches_floor=reaches_floor,
    )


def _fixed_activation_zone_change_predicate_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure only matched activation costs whose compiled node is exact."""

    registry = load_default_capability_registry()
    matched_abilities = 0
    matched_cards: dict[str, int] = {}
    cards_with_unmatched_member_ability: set[str] = set()
    compiled_exact_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        candidates = []
        for ability in card.get("abilities", []):
            if ability.get("status") == "exact":
                continue
            family_ids = {
                str(value)
                for value in ability.get("blockers", {}).get(
                    "canonical_family_ids", []
                )
            }
            if (
                not family_ids.intersection(member_ids)
                or not family_ids <= member_ids
            ):
                continue
            if not _matches_probe(
                probe_id,
                _source_line(record, ability),
                card_record=record,
                ability=ability,
            ):
                cards_with_unmatched_member_ability.add(oracle_id)
                continue
            candidates.append(ability)
        if not candidates:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        nodes = {
            node.node_id: node
            for face in compiled.faces
            for node in face.nodes
        }
        matched_node_ids: set[str] = set()
        for ability in candidates:
            node = nodes.get(str(ability.get("ability_id") or ""))
            if (
                node is not None
                and node.exact
                and node.kind == "activated_ability"
            ):
                matched_node_ids.add(node.node_id)
            else:
                cards_with_unmatched_member_ability.add(oracle_id)
        card_matches = len(matched_node_ids)
        if not card_matches:
            continue
        matched_abilities += card_matches
        matched_cards[oracle_id] = len(
            set(card.get("minimum_known_blocker_set", [])) - member_ids
        )
        if compiled.status == "exact":
            compiled_exact_cards.add(oracle_id)
    complete_cards = sum(
        count == 0
        and oracle_id not in cards_with_unmatched_member_ability
        and oracle_id in compiled_exact_cards
        for oracle_id, count in matched_cards.items()
    )
    reaches_floor = (
        complete_cards >= int(coverage["minimum_complete_card_gain"])
        or matched_abilities >= int(coverage["minimum_exact_ability_gain"])
        or matched_abilities
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=complete_cards,
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=matched_abilities,
        residual_reduction=matched_abilities,
        reaches_floor=reaches_floor,
    )


def _ordinary_saga_chapter_program_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure chapter carriers whose integrated typed node is exact."""

    registry = load_default_capability_registry()
    matched_abilities = 0
    matched_cards: dict[str, int] = {}
    cards_with_unmatched_member_ability: set[str] = set()
    compiled_exact_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        candidates = []
        for ability in card.get("abilities", []):
            if ability.get("status") == "exact":
                continue
            family_ids = {
                str(value)
                for value in ability.get("blockers", {}).get(
                    "canonical_family_ids", []
                )
            }
            if (
                not family_ids.intersection(member_ids)
                or not family_ids <= member_ids
            ):
                continue
            if not _matches_probe(
                probe_id,
                _source_line(record, ability),
                card_record=record,
                ability=ability,
            ):
                cards_with_unmatched_member_ability.add(oracle_id)
                continue
            candidates.append(ability)
        if not candidates:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        nodes = {
            node.node_id: node
            for face in compiled.faces
            for node in face.nodes
        }
        card_matches = 0
        for ability in candidates:
            node = nodes.get(str(ability.get("ability_id") or ""))
            if (
                node is not None
                and node.exact
                and node.kind == "triggered_ability"
                and str(node.event).startswith("saga.chapter.")
            ):
                card_matches += 1
            else:
                cards_with_unmatched_member_ability.add(oracle_id)
        if not card_matches:
            continue
        matched_abilities += card_matches
        matched_cards[oracle_id] = len(
            set(card.get("minimum_known_blocker_set", [])) - member_ids
        )
        if compiled.status == "exact":
            compiled_exact_cards.add(oracle_id)
    complete_cards = sum(
        count == 0
        and oracle_id not in cards_with_unmatched_member_ability
        and oracle_id in compiled_exact_cards
        for oracle_id, count in matched_cards.items()
    )
    reaches_floor = (
        complete_cards >= int(coverage["minimum_complete_card_gain"])
        or matched_abilities >= int(coverage["minimum_exact_ability_gain"])
        or matched_abilities
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=complete_cards,
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=matched_abilities,
        residual_reduction=matched_abilities,
        reaches_floor=reaches_floor,
    )


def _fixed_suspend_lifecycle_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure fixed Suspend plus its one-blocker cast-lifecycle fanout."""

    registry = load_default_capability_registry()
    matched_cards: dict[str, int] = {}
    exact_ability_gain = 0
    complete_cards = 0
    one_additional = 0
    two_additional = 0
    expected_residual_reduction = 0
    existing_exact_sibling_nodes = 0
    remaining_residual_sibling_nodes = 0
    unsupported_sibling_cards = 0
    unsupported_grammar_cards: set[str] = set()
    fanout_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        nonexact_lines = [
            _source_line(record, ability)
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        ]
        if (
            len(card.get("minimum_known_blocker_set", ())) == 1
            and any(_CAST_LIFECYCLE_FANOUT.match(line) for line in nonexact_lines)
        ):
            fanout_cards.add(oracle_id)
        suspend_abilities = [
            ability
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
            and (
                spec := fixed_cast_lifecycle_spec(
                    _source_line(record, ability)
                )
            )
            is not None
            and spec.kind.value == "suspend"
        ]
        if not suspend_abilities:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        represented_lines = {
            node.span.line
            for face in compiled.faces
            for node in face.nodes
            if node.exact
            and node.template_id == "fixed-public-cast-lifecycle-v1"
            and any(
                isinstance(handler.get("lifecycle"), Mapping)
                and handler["lifecycle"].get("kind") == "suspend"
                for handler in node.handlers
            )
        }
        represented = [
            ability
            for ability in suspend_abilities
            if int(ability.get("source_line") or 0) in represented_lines
        ]
        if not represented:
            unsupported_grammar_cards.add(oracle_id)
            continue
        if len(represented) != len(suspend_abilities):
            unsupported_grammar_cards.add(oracle_id)
        exact_ability_gain += len(represented)
        matched_cards[oracle_id] = len(represented)
        remaining = [
            node
            for face in compiled.faces
            for node in face.nodes
            if not node.exact
        ]
        existing_exact_sibling_nodes += sum(
            ability.get("status") == "exact"
            for ability in card.get("abilities", ())
        )
        remaining_residual_sibling_nodes += len(remaining)
        if compiled.status == "exact":
            complete_cards += 1
        else:
            unsupported_sibling_cards += 1
        one_additional += len(remaining) == 1
        two_additional += len(remaining) == 2
        base_residuals = sum(
            max(1, len(ability.get("residuals", ())))
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        )
        expected_residual_reduction += max(
            0,
            base_residuals - len(compiled.material_residuals),
        )
    reaches_floor = (
        complete_cards >= int(coverage["minimum_complete_card_gain"])
        or exact_ability_gain >= int(coverage["minimum_exact_ability_gain"])
        or expected_residual_reduction
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return {
        "measurement_id": "measurement:" + bundle_id.split(":", 1)[-1],
        "bundle_id": bundle_id,
        "probe_id": probe_id,
        "cohort_fingerprint": cohort_fingerprint,
        "affected_commander_cards": len(matched_cards),
        "complete_card_gain": complete_cards,
        "one_additional_blocker_cards": one_additional,
        "two_additional_blocker_cards": two_additional,
        "exact_ability_gain": exact_ability_gain,
        "material_residual_reduction": expected_residual_reduction,
        "decision": (
            "bounded_executable"
            if reaches_floor
            else "retired_below_harvest_floor"
        ),
        "grants_gameplay_trust": False,
        "candidate_accounting": {
            "affected_oracle_carriers": exact_ability_gain,
            "existing_exact_sibling_nodes": existing_exact_sibling_nodes,
            "remaining_residual_sibling_nodes": remaining_residual_sibling_nodes,
            "trusted_program_transitions": complete_cards,
            "unresolved_program_transitions": len(matched_cards) - complete_cards,
            "expected_oracle_residual_reduction": expected_residual_reduction,
            "expected_card_program_residual_reduction": expected_residual_reduction,
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": unsupported_sibling_cards,
            "cards_excluded_by_unsupported_grammar": len(unsupported_grammar_cards),
        },
        "prerequisite_fanout": {
            "downstream_complete_card_gain": len(fanout_cards),
            "family_ids": list(_CAST_LIFECYCLE_FANOUT_TERMS),
            "basis": (
                "Current Commander cards with exactly one minimum-known "
                "blocker and a nonexact printed cast-lifecycle ability line"
            ),
        },
    }


def _fixed_zone_cast_lifecycle_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure one closed five-mechanic zone-cast lifecycle cohort."""

    selected_kinds = {"escape", "foretell", "jump-start", "plot", "rebound"}
    registry = load_default_capability_registry()
    matched_cards: dict[str, int] = {}
    exact_ability_gain = 0
    complete_cards = 0
    one_additional = 0
    two_additional = 0
    expected_residual_reduction = 0
    existing_exact_sibling_nodes = 0
    remaining_residual_sibling_nodes = 0
    unsupported_sibling_cards = 0
    unsupported_grammar_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        lifecycle_abilities = []
        for ability in card.get("abilities", ()):
            if ability.get("status") == "exact":
                continue
            spec = fixed_cast_lifecycle_spec(_source_line(record, ability))
            if spec is not None and spec.kind.value in selected_kinds:
                lifecycle_abilities.append(ability)
        if not lifecycle_abilities:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        nodes = {
            node.node_id: node
            for face in compiled.faces
            for node in face.nodes
        }
        represented = [
            ability
            for ability in lifecycle_abilities
            if (
                (node := nodes.get(str(ability.get("ability_id") or "")))
                is not None
                and node.exact
                and node.template_id == "fixed-public-cast-lifecycle-v1"
            )
        ]
        if not represented:
            unsupported_grammar_cards.add(oracle_id)
            continue
        if len(represented) != len(lifecycle_abilities):
            unsupported_grammar_cards.add(oracle_id)
        exact_ability_gain += len(represented)
        matched_cards[oracle_id] = len(represented)
        remaining = [
            node
            for face in compiled.faces
            for node in face.nodes
            if not node.exact
        ]
        existing_exact_sibling_nodes += sum(
            ability.get("status") == "exact"
            for ability in card.get("abilities", ())
        )
        remaining_residual_sibling_nodes += len(remaining)
        if compiled.status == "exact":
            complete_cards += 1
        else:
            unsupported_sibling_cards += 1
        one_additional += len(remaining) == 1
        two_additional += len(remaining) == 2
        base_residuals = sum(
            max(1, len(ability.get("residuals", ())))
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        )
        expected_residual_reduction += max(
            0,
            base_residuals - len(compiled.material_residuals),
        )
    reaches_floor = (
        complete_cards >= int(coverage["minimum_complete_card_gain"])
        or exact_ability_gain >= int(coverage["minimum_exact_ability_gain"])
        or expected_residual_reduction
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=complete_cards,
        blocker_counts=(one_additional, two_additional),
        ability_gain=exact_ability_gain,
        residual_reduction=expected_residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": exact_ability_gain,
            "existing_exact_sibling_nodes": existing_exact_sibling_nodes,
            "remaining_residual_sibling_nodes": remaining_residual_sibling_nodes,
            "trusted_program_transitions": complete_cards,
            "unresolved_program_transitions": len(matched_cards) - complete_cards,
            "expected_oracle_residual_reduction": expected_residual_reduction,
            "expected_card_program_residual_reduction": expected_residual_reduction,
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": unsupported_sibling_cards,
            "cards_excluded_by_unsupported_grammar": len(unsupported_grammar_cards),
        },
    )


def _fixed_source_characteristic_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure fixed source and newly shared target characteristic effects."""

    return _characteristic_target_measurement(
        frontier=frontier,
        bundle_id=bundle_id,
        probe_id=probe_id,
        cards_by_oracle_id=cards_by_oracle_id,
        coverage=coverage,
        cohort_fingerprint=cohort_fingerprint,
        member_ids=member_ids,
    )


def _characteristic_target_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
    member_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Measure source or qualified-target fixed characteristic effects."""

    registry = load_default_capability_registry()
    template_ids = {
        "fixed-target-characteristics-until-end-of-turn-v1",
        "fixed-target-counter-characteristics-sequence-v1",
    }
    broad_cards: set[str] = set()
    matched_cards: dict[str, int] = {}
    exact_ability_gain = 0
    complete_cards = 0
    one_additional = 0
    two_additional = 0
    residual_reduction = 0
    existing_exact_siblings = 0
    remaining_residual_siblings = 0
    for card in (() if member_ids is not None else frontier.get("cards", [])):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        broad = any(
            "until end of turn" in line.casefold()
            and "target " in line.casefold()
            and any(
                marker in line.casefold()
                for marker in (" gets ", " gains ")
            )
            for line in str(record.oracle_text).splitlines()
        )
        if not broad or card.get("oracle_ir_status") == "exact":
            continue
        broad_cards.add(oracle_id)
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        previous = {
            str(ability.get("ability_id") or ""): ability
            for ability in card.get("abilities", ())
        }
        represented = []
        for face in compiled.faces:
            for node in face.nodes:
                if (
                    not node.exact
                    or node.template_id not in template_ids
                    or previous.get(node.node_id, {}).get("status") == "exact"
                ):
                    continue
                try:
                    target = DirectPermanentTargetSpec.from_target_schema(
                        node.target_schema  # type: ignore[arg-type]
                    )
                except (TypeError, ValueError):
                    continue
                if not (
                    target.uses_compound_characteristics
                    or target.source_exclusion
                ):
                    continue
                represented.append(node)
        if not represented:
            continue
        matched_cards[oracle_id] = len(represented)
        prior_exact = sum(
            ability.get("status") == "exact"
            for ability in card.get("abilities", ())
        )
        compiled_exact = sum(
            node.exact for face in compiled.faces for node in face.nodes
        )
        exact_ability_gain += max(0, compiled_exact - prior_exact)
        remaining = [
            node for face in compiled.faces for node in face.nodes if not node.exact
        ]
        existing_exact_siblings += prior_exact
        remaining_residual_siblings += len(remaining)
        complete_cards += compiled.status == "exact"
        one_additional += len(remaining) == 1
        two_additional += len(remaining) == 2
        base_residuals = sum(
            max(1, len(ability.get("residuals", ())))
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        )
        residual_reduction += max(
            0,
            base_residuals - len(compiled.material_residuals),
        )
    reaches_floor = (
        complete_cards >= int(coverage["minimum_complete_card_gain"])
        or exact_ability_gain >= int(coverage["minimum_exact_ability_gain"])
        or residual_reduction
        >= int(coverage["minimum_material_residual_reduction"])
    )
    qualified_measurement = {
        "measurement_id": "measurement:" + bundle_id.split(":", 1)[-1],
        "bundle_id": bundle_id,
        "probe_id": probe_id,
        "cohort_fingerprint": cohort_fingerprint,
        "affected_commander_cards": len(matched_cards),
        "complete_card_gain": complete_cards,
        "one_additional_blocker_cards": one_additional,
        "two_additional_blocker_cards": two_additional,
        "exact_ability_gain": exact_ability_gain,
        "material_residual_reduction": residual_reduction,
        "decision": (
            "bounded_executable"
            if reaches_floor
            else "retired_below_harvest_floor"
        ),
        "grants_gameplay_trust": False,
        "candidate_accounting": {
            "affected_oracle_carriers": exact_ability_gain,
            "existing_exact_sibling_nodes": existing_exact_siblings,
            "remaining_residual_sibling_nodes": remaining_residual_siblings,
            "trusted_program_transitions": complete_cards,
            "unresolved_program_transitions": (
                len(matched_cards) - complete_cards
            ),
            "expected_oracle_residual_reduction": residual_reduction,
            "expected_card_program_residual_reduction": residual_reduction,
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": (
                len(matched_cards) - complete_cards
            ),
            "cards_excluded_by_unsupported_grammar": len(
                broad_cards - set(matched_cards)
            ),
        },
    }

    if member_ids is None:
        return qualified_measurement

    registry = load_default_capability_registry()
    matched_cards = {}
    exact_ability_gain = 0
    complete_cards = 0
    one_additional = 0
    two_additional = 0
    expected_residual_reduction = 0
    existing_exact_sibling_nodes = 0
    remaining_residual_sibling_nodes = 0
    unsupported_sibling_cards = 0
    unsupported_grammar_cards: set[str] = set()
    template_ids = {
        "fixed-source-characteristics-until-end-of-turn-v1",
        "fixed-target-characteristics-until-end-of-turn-v1",
    }

    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        candidate_abilities = [
            ability
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
            and (
                family_ids := {
                    str(value)
                    for value in ability.get("blockers", {}).get(
                        "canonical_family_ids", ()
                    )
                }
            )
            and family_ids.intersection(member_ids)
            and family_ids <= member_ids
        ]
        if not candidate_abilities:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        nodes = {
            node.node_id: node
            for face in compiled.faces
            for node in face.nodes
        }
        represented = [
            ability
            for ability in candidate_abilities
            if (
                (node := nodes.get(str(ability.get("ability_id") or "")))
                is not None
                and node.exact
                and node.template_id in template_ids
            )
        ]
        if not represented:
            unsupported_grammar_cards.add(oracle_id)
            continue
        if len(represented) != len(candidate_abilities):
            unsupported_grammar_cards.add(oracle_id)
        exact_ability_gain += len(represented)
        matched_cards[oracle_id] = len(represented)
        remaining = [
            node
            for face in compiled.faces
            for node in face.nodes
            if not node.exact
        ]
        existing_exact_sibling_nodes += sum(
            ability.get("status") == "exact"
            for ability in card.get("abilities", ())
        )
        remaining_residual_sibling_nodes += len(remaining)
        if compiled.status == "exact":
            complete_cards += 1
        else:
            unsupported_sibling_cards += 1
        one_additional += len(remaining) == 1
        two_additional += len(remaining) == 2
        base_residuals = sum(
            max(1, len(ability.get("residuals", ())))
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        )
        expected_residual_reduction += max(
            0,
            base_residuals - len(compiled.material_residuals),
        )
    reaches_floor = (
        complete_cards >= int(coverage["minimum_complete_card_gain"])
        or exact_ability_gain >= int(coverage["minimum_exact_ability_gain"])
        or expected_residual_reduction
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=complete_cards,
        blocker_counts=(one_additional, two_additional),
        ability_gain=exact_ability_gain,
        residual_reduction=expected_residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": exact_ability_gain,
            "existing_exact_sibling_nodes": existing_exact_sibling_nodes,
            "remaining_residual_sibling_nodes": remaining_residual_sibling_nodes,
            "trusted_program_transitions": complete_cards,
            "unresolved_program_transitions": len(matched_cards) - complete_cards,
            "expected_oracle_residual_reduction": expected_residual_reduction,
            "expected_card_program_residual_reduction": expected_residual_reduction,
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": unsupported_sibling_cards,
            "cards_excluded_by_unsupported_grammar": len(
                unsupported_grammar_cards
            ),
        },
    )

def _fixed_single_object_reanimation_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure fixed target and untapped source-self reanimation together."""

    def contains_target_reanimation(value: object) -> bool:
        if isinstance(value, Mapping):
            return value.get("op") == "reanimate" or any(
                contains_target_reanimation(child) for child in value.values()
            )
        if isinstance(value, (list, tuple)):
            return any(contains_target_reanimation(child) for child in value)
        return False

    def is_new_reanimation_node(node: Any) -> bool:
        if (
            FIXED_TARGET_REANIMATION_MECHANIC in node.mechanics
            and contains_target_reanimation(node.effects)
        ):
            return True
        return bool(
            node.template_id == "activated-self-zone-move-v1"
            and any(
                isinstance(effect, Mapping)
                and effect.get("op") == "self_zone_move"
                and effect.get("origin") == "graveyard"
                and effect.get("destination") == "battlefield"
                and effect.get("tapped") is False
                and effect.get("source_form") == "card"
                for effect in node.effects
            )
        )

    registry = load_default_capability_registry()
    matched_cards: dict[str, int] = {}
    exact_ability_gain = 0
    complete_cards = 0
    one_additional = 0
    two_additional = 0
    expected_residual_reduction = 0
    existing_exact_sibling_nodes = 0
    remaining_residual_sibling_nodes = 0
    unsupported_sibling_cards = 0
    for card in frontier.get("cards", []):
        if card.get("oracle_ir_status") == "exact":
            continue
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        oracle_text = str(record.oracle_text).casefold()
        if "graveyard" not in oracle_text or "battlefield" not in oracle_text:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        previous_by_id = {
            str(ability.get("ability_id") or ""): ability
            for ability in card.get("abilities", ())
        }
        represented = [
            node
            for face in compiled.faces
            for node in face.nodes
            if node.exact
            and previous_by_id.get(node.node_id, {}).get("status") != "exact"
            and is_new_reanimation_node(node)
        ]
        if not represented:
            continue
        matched_cards[oracle_id] = len(represented)
        exact_ability_gain += len(represented)
        remaining = [
            node
            for face in compiled.faces
            for node in face.nodes
            if not node.exact
        ]
        existing_exact_sibling_nodes += sum(
            ability.get("status") == "exact"
            for ability in card.get("abilities", ())
        )
        remaining_residual_sibling_nodes += len(remaining)
        if compiled.status == "exact":
            complete_cards += 1
        else:
            unsupported_sibling_cards += 1
        one_additional += len(remaining) == 1
        two_additional += len(remaining) == 2
        base_residuals = sum(
            max(1, len(ability.get("residuals", ())))
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        )
        expected_residual_reduction += max(
            0,
            base_residuals - len(compiled.material_residuals),
        )
    reaches_floor = (
        complete_cards >= int(coverage["minimum_complete_card_gain"])
        or exact_ability_gain >= int(coverage["minimum_exact_ability_gain"])
        or expected_residual_reduction
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=complete_cards,
        blocker_counts=(one_additional, two_additional),
        ability_gain=exact_ability_gain,
        residual_reduction=expected_residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": exact_ability_gain,
            "existing_exact_sibling_nodes": existing_exact_sibling_nodes,
            "remaining_residual_sibling_nodes": remaining_residual_sibling_nodes,
            "trusted_program_transitions": complete_cards,
            "unresolved_program_transitions": len(matched_cards) - complete_cards,
            "expected_oracle_residual_reduction": expected_residual_reduction,
            "expected_card_program_residual_reduction": (
                expected_residual_reduction
            ),
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": unsupported_sibling_cards,
            "cards_excluded_by_unsupported_grammar": 0,
        },
    )


def _fixed_creature_power_damage_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure only newly exact compiler-owned Fight and bite nodes."""

    registry = load_default_capability_registry()
    matched_cards: dict[str, int] = {}
    exact_ability_gain = 0
    complete_cards = 0
    residual_reduction = 0
    existing_exact_siblings = 0
    remaining_residual_siblings = 0
    one_additional = 0
    two_additional = 0
    for card in frontier.get("cards", []):
        if card.get("oracle_ir_status") == "exact":
            continue
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        oracle_text = str(record.oracle_text).casefold()
        if "fight" not in oracle_text and "damage equal to its power" not in oracle_text:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        previous = {
            str(ability.get("ability_id") or ""): ability
            for ability in card.get("abilities", ())
        }
        represented = [
            node
            for face in compiled.faces
            for node in face.nodes
            if node.exact
            and CREATURE_POWER_DAMAGE_MECHANIC in node.mechanics
            and previous.get(node.node_id, {}).get("status") != "exact"
        ]
        if not represented:
            continue
        matched_cards[oracle_id] = len(represented)
        exact_ability_gain += len(represented)
        remaining = [
            node
            for face in compiled.faces
            for node in face.nodes
            if not node.exact
        ]
        existing_exact_siblings += sum(
            ability.get("status") == "exact"
            for ability in card.get("abilities", ())
        )
        remaining_residual_siblings += len(remaining)
        one_additional += len(remaining) == 1
        two_additional += len(remaining) == 2
        complete_cards += compiled.status == "exact"
        base_residuals = sum(
            max(1, len(ability.get("residuals", ())))
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        )
        residual_reduction += max(
            0,
            base_residuals - len(compiled.material_residuals),
        )
    reaches_floor = (
        complete_cards >= int(coverage["minimum_complete_card_gain"])
        or exact_ability_gain >= int(coverage["minimum_exact_ability_gain"])
        or residual_reduction
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=complete_cards,
        blocker_counts=(one_additional, two_additional),
        ability_gain=exact_ability_gain,
        residual_reduction=residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": exact_ability_gain,
            "existing_exact_sibling_nodes": existing_exact_siblings,
            "remaining_residual_sibling_nodes": remaining_residual_siblings,
            "trusted_program_transitions": complete_cards,
            "unresolved_program_transitions": len(matched_cards) - complete_cards,
            "expected_oracle_residual_reduction": residual_reduction,
            "expected_card_program_residual_reduction": residual_reduction,
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": len(matched_cards) - complete_cards,
            "cards_excluded_by_unsupported_grammar": 0,
        },
    )


def _fixed_public_damage_predicate_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure newly exact fixed damage over public typed predicates."""

    registry = load_default_capability_registry()
    broad_cards: set[str] = set()
    matched_cards: dict[str, int] = {}
    exact_ability_gain = 0
    complete_cards = 0
    residual_reduction = 0
    existing_exact_siblings = 0
    remaining_residual_siblings = 0
    one_additional = 0
    two_additional = 0
    for card in frontier.get("cards", []):
        if card.get("oracle_ir_status") == "exact":
            continue
        blocker_set = {
            str(value) for value in card.get("minimum_known_blocker_set", ())
        }
        if not blocker_set or not blocker_set.issubset(member_ids):
            continue
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        broad_cards.add(oracle_id)
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        previous = {
            str(ability.get("ability_id") or ""): ability
            for ability in card.get("abilities", ())
        }
        compiled_exact = [
            node for face in compiled.faces for node in face.nodes if node.exact
        ]
        represented = [
            node
            for node in compiled_exact
            if previous.get(node.node_id, {}).get("status") != "exact"
        ]
        if not represented:
            continue
        matched_cards[oracle_id] = len(represented)
        existing_exact = sum(
            ability.get("status") == "exact"
            for ability in card.get("abilities", ())
        )
        exact_ability_gain += max(0, len(compiled_exact) - existing_exact)
        remaining = [
            node for face in compiled.faces for node in face.nodes if not node.exact
        ]
        existing_exact_siblings += existing_exact
        remaining_residual_siblings += len(remaining)
        one_additional += len(remaining) == 1
        two_additional += len(remaining) == 2
        complete_cards += compiled.status == "exact"
        base_residuals = sum(
            max(1, len(ability.get("residuals", ())))
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        )
        residual_reduction += max(
            0,
            base_residuals - len(compiled.material_residuals),
        )
    reaches_floor = (
        complete_cards >= int(coverage["minimum_complete_card_gain"])
        or exact_ability_gain >= int(coverage["minimum_exact_ability_gain"])
        or residual_reduction
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=complete_cards,
        blocker_counts=(one_additional, two_additional),
        ability_gain=exact_ability_gain,
        residual_reduction=residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": exact_ability_gain,
            "existing_exact_sibling_nodes": existing_exact_siblings,
            "remaining_residual_sibling_nodes": remaining_residual_siblings,
            "trusted_program_transitions": complete_cards,
            "unresolved_program_transitions": (
                len(matched_cards) - complete_cards
            ),
            "expected_oracle_residual_reduction": residual_reduction,
            "expected_card_program_residual_reduction": residual_reduction,
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": (
                len(matched_cards) - complete_cards
            ),
            "cards_excluded_by_unsupported_grammar": len(
                broad_cards - set(matched_cards)
            ),
        },
    )


def _fixed_public_alternative_cost_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure only newly exact fixed public alternative-cost handlers."""

    registry = load_default_capability_registry()
    matched_cards: dict[str, int] = {}
    exact_ability_gain = 0
    complete_cards = 0
    residual_reduction = 0
    existing_exact_siblings = 0
    remaining_residual_siblings = 0
    one_additional = 0
    two_additional = 0
    for card in frontier.get("cards", []):
        if card.get("oracle_ir_status") == "exact":
            continue
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        oracle_text = str(record.oracle_text).casefold()
        if (
            "rather than pay this spell's mana cost" not in oracle_text
            and not any(
                f"{keyword} " in oracle_text
                for keyword in ("freerunning", "prowl", "spectacle", "surge")
            )
        ):
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        previous = {
            str(ability.get("ability_id") or ""): ability
            for ability in card.get("abilities", ())
        }
        represented = [
            node
            for face in compiled.faces
            for node in face.nodes
            if node.exact
            and FIXED_PUBLIC_ALTERNATIVE_COST_CAPABILITY
            in node.capability_dependencies
            and previous.get(node.node_id, {}).get("status") != "exact"
        ]
        if not represented:
            continue
        matched_cards[oracle_id] = len(represented)
        exact_ability_gain += len(represented)
        remaining = [
            node
            for face in compiled.faces
            for node in face.nodes
            if not node.exact
        ]
        existing_exact_siblings += sum(
            ability.get("status") == "exact"
            for ability in card.get("abilities", ())
        )
        remaining_residual_siblings += len(remaining)
        one_additional += len(remaining) == 1
        two_additional += len(remaining) == 2
        complete_cards += compiled.status == "exact"
        base_residuals = sum(
            max(1, len(ability.get("residuals", ())))
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        )
        residual_reduction += max(
            0,
            base_residuals - len(compiled.material_residuals),
        )
    reaches_floor = (
        complete_cards >= int(coverage["minimum_complete_card_gain"])
        or exact_ability_gain >= int(coverage["minimum_exact_ability_gain"])
        or residual_reduction
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=complete_cards,
        blocker_counts=(one_additional, two_additional),
        ability_gain=exact_ability_gain,
        residual_reduction=residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": exact_ability_gain,
            "existing_exact_sibling_nodes": existing_exact_siblings,
            "remaining_residual_sibling_nodes": remaining_residual_siblings,
            "trusted_program_transitions": complete_cards,
            "unresolved_program_transitions": len(matched_cards) - complete_cards,
            "expected_oracle_residual_reduction": residual_reduction,
            "expected_card_program_residual_reduction": residual_reduction,
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": (
                len(matched_cards) - complete_cards
            ),
            "cards_excluded_by_unsupported_grammar": 0,
        },
    )


def _fixed_restrictive_library_search_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure newly exact searches through the existing hidden-search owner."""

    registry = load_default_capability_registry()
    search_capabilities = {
        FIXED_LIBRARY_SEARCH_CAPABILITY_ID,
        FIXED_TYPE_TO_HAND_SEARCH_CAPABILITY_ID,
    }
    matched_cards: dict[str, int] = {}
    exact_ability_gain = 0
    complete_cards = 0
    residual_reduction = 0
    existing_exact_siblings = 0
    remaining_residual_siblings = 0
    one_additional = 0
    two_additional = 0
    for card in frontier.get("cards", []):
        if card.get("oracle_ir_status") == "exact":
            continue
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        if "search your library" not in str(record.oracle_text).casefold():
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        previous = {
            str(ability.get("ability_id") or ""): ability
            for ability in card.get("abilities", ())
        }
        compiled_exact = [
            node for face in compiled.faces for node in face.nodes if node.exact
        ]
        represented = [
            node
            for node in compiled_exact
            if search_capabilities.intersection(node.capability_dependencies)
            and previous.get(node.node_id, {}).get("status") != "exact"
        ]
        if not represented:
            continue
        matched_cards[oracle_id] = len(represented)
        existing_exact = sum(
            ability.get("status") == "exact"
            for ability in card.get("abilities", ())
        )
        exact_ability_gain += max(0, len(compiled_exact) - existing_exact)
        remaining = [
            node for face in compiled.faces for node in face.nodes if not node.exact
        ]
        existing_exact_siblings += existing_exact
        remaining_residual_siblings += len(remaining)
        one_additional += len(remaining) == 1
        two_additional += len(remaining) == 2
        complete_cards += compiled.status == "exact"
        base_residuals = sum(
            max(1, len(ability.get("residuals", ())))
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        )
        residual_reduction += max(
            0,
            base_residuals - len(compiled.material_residuals),
        )
    reaches_floor = (
        complete_cards >= int(coverage["minimum_complete_card_gain"])
        or exact_ability_gain >= int(coverage["minimum_exact_ability_gain"])
        or residual_reduction
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=complete_cards,
        blocker_counts=(one_additional, two_additional),
        ability_gain=exact_ability_gain,
        residual_reduction=residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": exact_ability_gain,
            "existing_exact_sibling_nodes": existing_exact_siblings,
            "remaining_residual_sibling_nodes": remaining_residual_siblings,
            "trusted_program_transitions": complete_cards,
            "unresolved_program_transitions": (
                len(matched_cards) - complete_cards
            ),
            "expected_oracle_residual_reduction": residual_reduction,
            "expected_card_program_residual_reduction": residual_reduction,
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": (
                len(matched_cards) - complete_cards
            ),
            "cards_excluded_by_unsupported_grammar": 0,
        },
    )


def _fixed_constrained_mana_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure newly exact fixed mana nodes through shared typed constraints."""

    registry = load_default_capability_registry()
    constrained_capabilities = {
        "activation.condition.public_query",
        "activation.usage.once_per_turn",
        "mana.activated.restricted_fixed_output",
    }
    broad_cards: set[str] = set()
    matched_cards: dict[str, int] = {}
    exact_ability_gain = 0
    complete_cards = 0
    residual_reduction = 0
    existing_exact_siblings = 0
    remaining_residual_siblings = 0
    one_additional = 0
    two_additional = 0
    for card in frontier.get("cards", []):
        if card.get("oracle_ir_status") == "exact":
            continue
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        if any(
            member_ids.intersection(
                str(value)
                for value in ability.get("blockers", {}).get(
                    "canonical_family_ids", ()
                )
            )
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        ):
            broad_cards.add(oracle_id)
        else:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        previous = {
            str(ability.get("ability_id") or ""): ability
            for ability in card.get("abilities", ())
        }
        compiled_exact = [
            node for face in compiled.faces for node in face.nodes if node.exact
        ]
        represented = [
            node
            for node in compiled_exact
            if constrained_capabilities.intersection(
                node.capability_dependencies
            )
            and previous.get(node.node_id, {}).get("status") != "exact"
        ]
        if not represented:
            continue
        matched_cards[oracle_id] = len(represented)
        existing_exact = sum(
            ability.get("status") == "exact"
            for ability in card.get("abilities", ())
        )
        exact_ability_gain += max(0, len(compiled_exact) - existing_exact)
        remaining = [
            node for face in compiled.faces for node in face.nodes if not node.exact
        ]
        existing_exact_siblings += existing_exact
        remaining_residual_siblings += len(remaining)
        one_additional += len(remaining) == 1
        two_additional += len(remaining) == 2
        complete_cards += compiled.status == "exact"
        base_residuals = sum(
            max(1, len(ability.get("residuals", ())))
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        )
        residual_reduction += max(
            0,
            base_residuals - len(compiled.material_residuals),
        )
    reaches_floor = (
        complete_cards >= int(coverage["minimum_complete_card_gain"])
        or exact_ability_gain >= int(coverage["minimum_exact_ability_gain"])
        or residual_reduction
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=complete_cards,
        blocker_counts=(one_additional, two_additional),
        ability_gain=exact_ability_gain,
        residual_reduction=residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": exact_ability_gain,
            "existing_exact_sibling_nodes": existing_exact_siblings,
            "remaining_residual_sibling_nodes": remaining_residual_siblings,
            "trusted_program_transitions": complete_cards,
            "unresolved_program_transitions": (
                len(matched_cards) - complete_cards
            ),
            "expected_oracle_residual_reduction": residual_reduction,
            "expected_card_program_residual_reduction": residual_reduction,
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": (
                len(matched_cards) - complete_cards
            ),
            "cards_excluded_by_unsupported_grammar": len(
                broad_cards - set(matched_cards)
            ),
        },
    )


def _dynamic_self_entry_counter_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure newly exact dynamic self-entry counter replacements."""

    registry = load_default_capability_registry()
    capability_id = "counter.producer.dynamic_self_entry"
    broad_cards: set[str] = set()
    matched_cards: dict[str, int] = {}
    exact_ability_gain = 0
    complete_cards = 0
    residual_reduction = 0
    existing_exact_siblings = 0
    remaining_residual_siblings = 0
    one_additional = 0
    two_additional = 0
    for card in frontier.get("cards", []):
        if card.get("oracle_ir_status") == "exact":
            continue
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        candidates = [
            ability
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
            and member_ids.intersection(
                str(value)
                for value in ability.get("blockers", {}).get(
                    "canonical_family_ids", ()
                )
            )
            and " enters with "
            in _source_line(record, ability).casefold()
        ]
        if not candidates:
            continue
        broad_cards.add(oracle_id)
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        previous = {
            str(ability.get("ability_id") or ""): ability
            for ability in card.get("abilities", ())
        }
        compiled_exact = [
            node for face in compiled.faces for node in face.nodes if node.exact
        ]
        represented = [
            node
            for node in compiled_exact
            if capability_id in node.capability_dependencies
            and previous.get(node.node_id, {}).get("status") != "exact"
        ]
        if not represented:
            continue
        matched_cards[oracle_id] = len(represented)
        existing_exact = sum(
            ability.get("status") == "exact"
            for ability in card.get("abilities", ())
        )
        exact_ability_gain += max(0, len(compiled_exact) - existing_exact)
        remaining = [
            node for face in compiled.faces for node in face.nodes if not node.exact
        ]
        existing_exact_siblings += existing_exact
        remaining_residual_siblings += len(remaining)
        one_additional += len(remaining) == 1
        two_additional += len(remaining) == 2
        complete_cards += compiled.status == "exact"
        base_residuals = sum(
            max(1, len(ability.get("residuals", ())))
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        )
        residual_reduction += max(
            0,
            base_residuals - len(compiled.material_residuals),
        )
    reaches_floor = (
        complete_cards >= int(coverage["minimum_complete_card_gain"])
        or exact_ability_gain >= int(coverage["minimum_exact_ability_gain"])
        or residual_reduction
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=complete_cards,
        blocker_counts=(one_additional, two_additional),
        ability_gain=exact_ability_gain,
        residual_reduction=residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": exact_ability_gain,
            "existing_exact_sibling_nodes": existing_exact_siblings,
            "remaining_residual_sibling_nodes": remaining_residual_siblings,
            "trusted_program_transitions": complete_cards,
            "unresolved_program_transitions": (
                len(matched_cards) - complete_cards
            ),
            "expected_oracle_residual_reduction": residual_reduction,
            "expected_card_program_residual_reduction": residual_reduction,
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": (
                len(matched_cards) - complete_cards
            ),
            "cards_excluded_by_unsupported_grammar": len(
                broad_cards - set(matched_cards)
            ),
        },
    )


def _fixed_public_declaration_condition_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure newly exact public conditional declaration programs."""

    registry = load_default_capability_registry()
    broad_cards: set[str] = set()
    matched_cards: dict[str, int] = {}
    exact_ability_gain = 0
    complete_cards = 0
    residual_reduction = 0
    existing_exact_siblings = 0
    remaining_residual_siblings = 0
    one_additional = 0
    two_additional = 0
    for card in frontier.get("cards", []):
        if card.get("oracle_ir_status") == "exact":
            continue
        oracle_id = str(card.get("oracle_id") or "")
        candidates = [
            ability
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
            and member_ids.issubset(
                {
                    str(value)
                    for value in ability.get("blockers", {}).get(
                        "canonical_family_ids", ()
                    )
                }
            )
        ]
        if not candidates:
            continue
        broad_cards.add(oracle_id)
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        nodes = {
            node.node_id: node
            for face in compiled.faces
            for node in face.nodes
        }
        represented = [
            nodes[str(ability.get("ability_id") or "")]
            for ability in candidates
            if str(ability.get("ability_id") or "") in nodes
            and nodes[str(ability.get("ability_id") or "")].exact
            and "combat.declaration.typed_components"
            in nodes[str(ability.get("ability_id") or "")]
            .capability_dependencies
        ]
        if not represented:
            continue
        matched_cards[oracle_id] = len(represented)
        compiled_exact = [
            node for face in compiled.faces for node in face.nodes if node.exact
        ]
        existing_exact = sum(
            ability.get("status") == "exact"
            for ability in card.get("abilities", ())
        )
        exact_ability_gain += max(0, len(compiled_exact) - existing_exact)
        remaining = [
            node for face in compiled.faces for node in face.nodes if not node.exact
        ]
        existing_exact_siblings += existing_exact
        remaining_residual_siblings += len(remaining)
        one_additional += len(remaining) == 1
        two_additional += len(remaining) == 2
        complete_cards += compiled.status == "exact"
        base_residuals = sum(
            max(1, len(ability.get("residuals", ())))
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        )
        residual_reduction += max(
            0,
            base_residuals - len(compiled.material_residuals),
        )
    reaches_floor = (
        complete_cards >= int(coverage["minimum_complete_card_gain"])
        or exact_ability_gain >= int(coverage["minimum_exact_ability_gain"])
        or residual_reduction
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=complete_cards,
        blocker_counts=(one_additional, two_additional),
        ability_gain=exact_ability_gain,
        residual_reduction=residual_reduction,
        reaches_floor=reaches_floor and complete_cards > 0,
        candidate_accounting={
            "affected_oracle_carriers": sum(matched_cards.values()),
            "existing_exact_sibling_nodes": existing_exact_siblings,
            "remaining_residual_sibling_nodes": remaining_residual_siblings,
            "trusted_program_transitions": complete_cards,
            "unresolved_program_transitions": (
                len(matched_cards) - complete_cards
            ),
            "expected_oracle_residual_reduction": residual_reduction,
            "expected_card_program_residual_reduction": residual_reduction,
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": (
                len(matched_cards) - complete_cards
            ),
            "cards_excluded_by_unsupported_grammar": len(
                broad_cards - set(matched_cards)
            ),
        },
    )


def _typed_ward_closure_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure exact Ward closure through current typed runtime owners."""

    registry = load_default_capability_registry()
    ward_capabilities = {
        "trigger.keyword.ward.fixed_generic",
        "trigger.keyword.ward.fixed_nonmana",
    }
    broad_cards: set[str] = set()
    matched_cards: dict[str, int] = {}
    matched_abilities = 0
    matched_residuals = 0
    complete_cards: set[str] = set()
    existing_exact_siblings = 0
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        candidates = tuple(
            ability
            for ability in card.get("abilities", [])
            if ability.get("status") != "exact"
            and re.search(
                r"\bward(?:\s|[—–-])",
                _without_parenthetical_reminder(
                    _source_line(record, ability)
                ),
                re.IGNORECASE,
            )
            is not None
        )
        if not candidates:
            continue
        broad_cards.add(oracle_id)
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        nodes = {
            (face.face_id, node.node_id): node
            for face in compiled.faces
            for node in face.nodes
        }
        matched = tuple(
            ability
            for ability in candidates
            if (
                (
                    node := nodes.get(
                        (
                            str(ability.get("face_id") or "front"),
                            str(ability.get("ability_id") or ""),
                        )
                    )
                )
                is not None
                and node.exact
                and bool(
                    ward_capabilities.intersection(
                        node.capability_dependencies
                    )
                )
            )
        )
        if not matched:
            continue
        matched_abilities += len(matched)
        base_residuals = sum(
            len(ability.get("residuals", ()))
            for ability in card.get("abilities", [])
        )
        matched_residuals += max(
            0, base_residuals - len(compiled.material_residuals)
        )
        remaining = len(compiled.material_residuals)
        matched_cards[oracle_id] = remaining
        existing_exact_siblings += sum(
            ability.get("status") == "exact"
            for ability in card.get("abilities", [])
        )
        if card.get("oracle_ir_status") != "exact" and compiled.status == "exact":
            complete_cards.add(oracle_id)
    reaches_floor = bool(complete_cards) and (
        len(complete_cards) >= int(coverage["minimum_complete_card_gain"])
        or matched_abilities >= int(coverage["minimum_exact_ability_gain"])
        or matched_residuals
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=matched_abilities,
        residual_reduction=matched_residuals,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": matched_abilities,
            "existing_exact_sibling_nodes": existing_exact_siblings,
            "remaining_residual_sibling_nodes": sum(
                matched_cards.values()
            ),
            "trusted_program_transitions": len(complete_cards),
            "unresolved_program_transitions": (
                len(matched_cards) - len(complete_cards)
            ),
            "expected_oracle_residual_reduction": matched_residuals,
            "expected_card_program_residual_reduction": matched_residuals,
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": sum(
                count > 0 for count in matched_cards.values()
            ),
            "cards_excluded_by_unsupported_grammar": len(
                broad_cards - set(matched_cards)
            ),
        },
    )


def _typed_token_ability_program_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure explicit token abilities closed by current typed child owners."""

    registry = load_default_capability_registry()
    capability_id = "token.creation.typed_ability_definition"
    broad_cards: set[str] = set()
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    exact_ability_gain = 0
    residual_reduction = 0
    existing_exact_siblings = 0
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        candidates = tuple(
            ability
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
            and (
                material := _without_parenthetical_reminder(
                    _source_line(record, ability)
                )
            ).count('"') in {2, 4}
            and re.search(r"\bcreate\b", material, re.IGNORECASE)
            is not None
            and re.search(r"\btokens?\b", material, re.IGNORECASE)
            is not None
            and material.casefold().find("create") < material.find('"')
        )
        if not candidates:
            continue
        broad_cards.add(oracle_id)
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        nodes = {
            (face.face_id, node.node_id): node
            for face in compiled.faces
            for node in face.nodes
        }
        matched = tuple(
            ability
            for ability in candidates
            if (
                (
                    node := nodes.get(
                        (
                            str(ability.get("face_id") or "front"),
                            str(ability.get("ability_id") or ""),
                        )
                    )
                )
                is not None
                and node.exact
                and capability_id in node.capability_dependencies
            )
        )
        if not matched:
            continue
        previous_exact = int(card.get("exact_ability_count") or 0)
        current_exact = sum(
            int(node.exact)
            for face in compiled.faces
            for node in face.nodes
        )
        gain = max(0, current_exact - previous_exact)
        if not gain:
            continue
        previous_residuals = sum(
            len(ability.get("residuals", ()))
            for ability in card.get("abilities", ())
        )
        reduced = max(
            0, previous_residuals - len(compiled.material_residuals)
        )
        remaining = len(compiled.material_residuals)
        matched_cards[oracle_id] = remaining
        exact_ability_gain += gain
        residual_reduction += reduced
        existing_exact_siblings += previous_exact
        if card.get("oracle_ir_status") != "exact" and compiled.status == "exact":
            complete_cards.add(oracle_id)
    reaches_floor = bool(complete_cards) and (
        len(complete_cards) >= int(coverage["minimum_complete_card_gain"])
        or exact_ability_gain >= int(coverage["minimum_exact_ability_gain"])
        or residual_reduction
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=exact_ability_gain,
        residual_reduction=residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": len(matched_cards),
            "existing_exact_sibling_nodes": existing_exact_siblings,
            "remaining_residual_sibling_nodes": sum(matched_cards.values()),
            "trusted_program_transitions": len(complete_cards),
            "unresolved_program_transitions": (
                len(matched_cards) - len(complete_cards)
            ),
            "expected_oracle_residual_reduction": residual_reduction,
            "expected_card_program_residual_reduction": residual_reduction,
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": sum(
                count > 0 for count in matched_cards.values()
            ),
            "cards_excluded_by_unsupported_grammar": len(
                broad_cards - set(matched_cards)
            ),
        },
    )


def _measurement(
    *,
    frontier: Mapping[str, Any],
    bundle: Mapping[str, Any],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
    database: Any | None = None,
) -> dict[str, Any]:
    bundle_id = str(bundle["bundle_id"])
    probe_id = str(bundle["measurement_probe_id"])
    if probe_id not in _PROBE_IDS:
        raise WorkSelectionCohortMeasurementError(
            f"Unknown cohort measurement probe: {probe_id}"
        )
    if probe_id == _PROBE_BATCHED_SUPPORT_V2:
        from scripts.batched_support_measurement import current_census_delivery_measurement
        return current_census_delivery_measurement(
            frontier=frontier, bundle_id=bundle_id, probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id, coverage=coverage,
            cohort_fingerprint=cohort_fingerprint, database=database,
        )
    if probe_id == _PROBE_TYPED_GRANT_CARRIERS:
        from scripts.typed_grant_carrier_measurement import typed_grant_carrier_measurement
        return typed_grant_carrier_measurement(
            frontier=frontier, bundle_id=bundle_id, probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id, coverage=coverage,
            cohort_fingerprint=cohort_fingerprint, database=database,
        )
    if probe_id == _PROBE_COUNTED_LIBRARY_SEARCH:
        from scripts.counted_library_search_measurement import counted_library_search_measurement
        return counted_library_search_measurement(
            frontier=frontier, bundle_id=bundle_id, probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id, coverage=coverage,
            cohort_fingerprint=cohort_fingerprint, database=database,
        )
    if probe_id == _PROBE_CONTROLLER_PROGRAM:
        from scripts.controller_program_measurement import controller_program_measurement
        return controller_program_measurement(
            frontier=frontier, bundle_id=bundle_id, probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id, coverage=coverage,
            cohort_fingerprint=cohort_fingerprint, database=database,
        )
    if probe_id in {_PROBE_BOUND_EFFECT_PROGRAM, _PROBE_FIXED_CONTROL_UNTAP, _PROBE_ENTRY_DESIGNATIONS, _PROBE_ENTRY_DESIGNATIONS_V2, _PROBE_QUALIFIED_ZONE_EVENT, _PROBE_COUNTER_QUALIFIED_ZONE_EVENT, _PROBE_NAMED_COUNTER_DOUBLING, _PROBE_PUBLIC_QUANTITY_MANA, _PROBE_STATIC_CHARACTERISTIC_SETTING, _PROBE_WHOLE_HAND_DISCARD, _PROBE_COUNTER_PLACEMENT_EVENT,
                    _PROBE_DECLARED_EFFECT_AMOUNT, _PROBE_FIXED_ANIMATION, _PROBE_FIXED_EFFECT_PAYMENT, _PROBE_STACK_CONTROLLER_PAYMENT, _PROBE_LINKED_EXILE_RETURN, _PROBE_SCALAR_EFFECT_AMOUNT, _PROBE_TOKEN_COPY_RECIPE, _PROBE_TAP_STATE_EVENT, _PROBE_PUBLIC_COLLECTION_QUANTITY, _PROBE_SOURCE_SELF_REFERENCES, _PROBE_SOURCE_MAINTENANCE, _PROBE_COUNTED_ACTIVATION_COST, _PROBE_KICKED_ENTRY, _PROBE_TARGET_ANNOUNCEMENT, _PROBE_KICKED_SPELL, _PROBE_EVENT_CARD_RETURN, _PROBE_BATCHED_SUPPORT, _PROBE_PERMANENT_PRICE, _PROBE_CAST_CREATURE_TARGET}:
        return _bound_effect_program_measurement(
            frontier=frontier, bundle_id=bundle_id, probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id, coverage=coverage,
            cohort_fingerprint=cohort_fingerprint, database=database,
        )
    if probe_id == _PROBE_TYPED_TOKEN_ABILITY_PROGRAMS:
        return _typed_token_ability_program_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_PUBLIC_STATIC_CONDITION_CLOSURE:
        return _public_static_condition_closure_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_PUBLIC_INTERVENING_IF_TRIGGER_CLOSURE:
        return _public_intervening_if_trigger_closure_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_TYPED_WARD_CLOSURE:
        return _typed_ward_closure_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_SUSPEND_LIFECYCLE:
        return _fixed_suspend_lifecycle_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_ZONE_CAST_LIFECYCLES:
        return _fixed_zone_cast_lifecycle_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_SOURCE_CHARACTERISTICS:
        return _fixed_source_characteristic_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids={str(value) for value in bundle["member_family_ids"]},
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_QUALIFIED_TARGET_CHARACTERISTICS:
        return _characteristic_target_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_PUBLIC_OBJECT_MOVEMENT_CLOSURE:
        return _public_object_movement_closure_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_SINGLE_OBJECT_REANIMATION:
        return _fixed_single_object_reanimation_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_CREATURE_POWER_DAMAGE:
        return _fixed_creature_power_damage_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_PUBLIC_DAMAGE_PREDICATES:
        return _fixed_public_damage_predicate_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids={str(value) for value in bundle["member_family_ids"]},
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_PUBLIC_ALTERNATIVE_COSTS:
        return _fixed_public_alternative_cost_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_RESTRICTIVE_LIBRARY_SEARCHES:
        return _fixed_restrictive_library_search_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_CONSTRAINED_MANA:
        return _fixed_constrained_mana_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids={str(value) for value in bundle["member_family_ids"]},
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_DYNAMIC_SELF_ENTRY_COUNTER:
        return _dynamic_self_entry_counter_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids={str(value) for value in bundle["member_family_ids"]},
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_PUBLIC_DECLARATION_CONDITION:
        return _fixed_public_declaration_condition_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids={str(value) for value in bundle["member_family_ids"]},
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_ALL_DAMAGE_PREVENTION:
        return _fixed_all_damage_prevention_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id in (
        _PROBE_ATTACHED_QUOTED_ABILITY_GRANT,
        _PROBE_ATTACHED_QUOTED_ABILITY_GRANT_V2,
    ):
        return _attached_quoted_ability_grant_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_SOURCE_COMBAT_GROWTH_TRIGGER:
        return _source_combat_growth_trigger_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_ENTRY_RETURN_REQUIREMENTS:
        return _fixed_entry_return_requirement_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_CASTING_SURFACE:
        return _fixed_casting_surface_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_PUBLIC_NUMERIC_DAMAGE_TARGET:
        return _fixed_public_numeric_damage_target_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_TYPED_LEVELER_BANDS:
        return _typed_leveler_band_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_ORDINARY_CLASS_LIFECYCLE:
        return _ordinary_class_lifecycle_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_SPELL_HISTORY_TRANSFORMATIONS:
        return _spell_history_transformation_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_TOKEN_PRODUCTION:
        return _fixed_token_production_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_TYPED_QUOTED_ABILITY_GRANT:
        return _typed_quoted_ability_grant_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_PARTNER_WITH:
        return _partner_with_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_MANA_MADNESS:
        return _fixed_mana_madness_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_PUBLIC_CAST_COST_MODIFIER_CLOSURE:
        return _public_cast_cost_modifier_closure_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_PUBLIC_STATIC_ACTION_LEGALITY:
        return _public_static_action_legality_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids={str(value) for value in bundle["member_family_ids"]},
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id in {
        _PROBE_PUBLIC_EVENT_BINDING_CLOSURE,
        _PROBE_PUBLIC_ACTION_EVENT_BINDING_CLOSURE,
        _PROBE_FIXED_MULTI_EVENT_TRIGGER,
    }:
        return _public_event_binding_closure_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_SELF_SPELL_COST_REDUCTION:
        return _self_spell_cost_reduction_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    member_ids = {str(value) for value in bundle["member_family_ids"]}
    if probe_id == _PROBE_FIXED_HOMOGENEOUS_TARGET_SET:
        return _fixed_homogeneous_target_set_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_LIBRARY_SELECTION:
        return _fixed_library_selection_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_HAND_INSPECTION:
        return _fixed_hand_inspection_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_TEMPORARY_TARGET_INTERACTION:
        return _temporary_target_interaction_measurement(
            frontier=frontier, bundle_id=bundle_id, probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id, coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_TRIGGER_ABILITY_WORD_CARRIER:
        return _trigger_ability_word_carrier_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_BATTLEFIELD_QUERY_CHARACTERISTIC:
        return _fixed_battlefield_query_characteristic_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_ATTACHED_CHARACTERISTIC_CLOSURE:
        return _attached_characteristic_closure_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_FACE_DOWN_LIFECYCLE:
        return _fixed_face_down_lifecycle_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_CONTROLLED_CHARACTERISTIC:
        return _fixed_controlled_characteristic_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_PUBLIC_CHARACTERISTIC_SET:
        return _fixed_public_characteristic_set_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_PUBLIC_QUERY_EFFECT_AMOUNT:
        return _public_query_effect_amount_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_PUBLIC_QUERY_CHARACTERISTIC_MODIFIERS:
        return _public_query_characteristic_modifier_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_PUBLIC_ACTIVATION_CONDITIONS:
        return _public_activation_condition_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_COMPLEX_ACTIVATION_MANA:
        return _complex_activation_mana_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_SHARED_PUBLIC_BATTLEFIELD_QUERY:
        return _shared_public_battlefield_query_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_STATIC_DECLARATION_COMPOSITION:
        return _fixed_static_declaration_composition_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_TARGETED_RETURN_CLOSURE:
        return _fixed_targeted_return_closure_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_OWNER_ZONE_MOVES:
        return _fixed_owner_zone_move_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id in {
        _PROBE_FIXED_PUBLIC_STATE_CHARACTERISTIC,
        _PROBE_FIXED_PUBLIC_CONDITION_QUERY,
    }:
        return _fixed_public_state_characteristic_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_TYPED_PUBLIC_STATE_CHARACTERISTIC_QUERY:
        return _typed_public_state_characteristic_query_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id in {
        _PROBE_TYPED_QUERY_SELF_CHARACTERISTIC,
        _PROBE_QUERY_GATED_SELF_CHARACTERISTIC,
        _PROBE_QUERY_POWER_TOUGHNESS_DEFINITION,
    }:
        return _typed_query_self_characteristic_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_SOURCE_PRONOUN_DAMAGE_TRIGGER:
        return _fixed_source_pronoun_damage_trigger_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_OPTIONAL_MANA_PAYMENT:
        return _fixed_optional_mana_payment_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_ACTIVATION_ZONE_CHANGE_PREDICATES:
        return _fixed_activation_zone_change_predicate_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_ORDINARY_SAGA_CHAPTER_PROGRAMS:
        return _ordinary_saga_chapter_program_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    matched_abilities = 0
    matched_cards: dict[str, int] = {}
    cards_with_unmatched_member_ability: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        for ability in card.get("abilities", []):
            family_ids = {
                str(value)
                for value in ability.get("blockers", {}).get(
                    "canonical_family_ids", []
                )
            }
            if (
                not family_ids.intersection(member_ids)
                or not family_ids <= member_ids
            ):
                continue
            if not _matches_probe(
                probe_id,
                _source_line(record, ability),
                card_record=record,
                ability=ability,
            ):
                cards_with_unmatched_member_ability.add(oracle_id)
                continue
            matched_abilities += 1
            matched_cards[oracle_id] = len(
                set(card.get("minimum_known_blocker_set", [])) - member_ids
            )
    complete_cards = sum(
        count == 0 and oracle_id not in cards_with_unmatched_member_ability
        for oracle_id, count in matched_cards.items()
    )
    exact_ability_gain = (
        0
        if probe_id == _PROBE_STANDALONE_REMINDER_LINES
        else matched_abilities
    )
    reaches_floor = (
        complete_cards >= int(coverage["minimum_complete_card_gain"])
        or matched_abilities >= int(coverage["minimum_exact_ability_gain"])
        or matched_abilities
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=complete_cards,
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=exact_ability_gain,
        residual_reduction=matched_abilities,
        reaches_floor=reaches_floor,
    )


def _fixed_casting_surface_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure the integrated fixed public modifier and lifecycle surface."""

    registry = load_default_capability_registry()
    matched_cards: dict[str, int] = {}
    matched_abilities = 0
    complete_cards = 0
    one_additional = 0
    two_additional = 0
    expected_residual_reduction = 0
    existing_exact_sibling_nodes = 0
    remaining_residual_sibling_nodes = 0
    unsupported_sibling_cards = 0
    unsupported_grammar_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        potential = []
        for ability in card.get("abilities", []):
            if ability.get("status") == "exact":
                continue
            source = _source_line(record, ability)
            if _matches_probe(probe_id, source):
                potential.append(ability)
        if not potential:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        represented_lines: set[int] = set()
        for face in compiled.faces:
            for node in face.nodes:
                if not node.exact:
                    continue
                if node.template_id == "public-fixed-spell-cost-modifier-v1":
                    represented_lines.add(node.span.line)
                elif any(
                    descriptor.get("handler_id")
                    == "casting.lifecycle.fixed-public.v1"
                    for descriptor in node.handlers
                ):
                    represented_lines.add(node.span.line)
        represented = [
            ability
            for ability in potential
            if int(ability.get("source_line") or 0) in represented_lines
        ]
        if not represented:
            unsupported_grammar_cards.add(oracle_id)
            continue
        if len(represented) != len(potential):
            unsupported_grammar_cards.add(oracle_id)
        matched = len(represented)
        matched_abilities += matched
        matched_cards[oracle_id] = matched
        remaining_nodes = [
            node
            for face in compiled.faces
            for node in face.nodes
            if not node.exact
        ]
        existing_exact_sibling_nodes += sum(
            ability.get("status") == "exact"
            for ability in card.get("abilities", ())
        )
        remaining_residual_sibling_nodes += len(remaining_nodes)
        if compiled.status == "exact":
            complete_cards += 1
        else:
            unsupported_sibling_cards += 1
        one_additional += len(remaining_nodes) == 1
        two_additional += len(remaining_nodes) == 2
        base_residuals = sum(
            max(1, len(ability.get("residuals", ())))
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        )
        expected_residual_reduction += max(
            0,
            base_residuals - len(compiled.material_residuals),
        )
    reaches_floor = (
        complete_cards >= int(coverage["minimum_complete_card_gain"])
        or matched_abilities >= int(coverage["minimum_exact_ability_gain"])
        or expected_residual_reduction
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=complete_cards,
        blocker_counts=(one_additional, two_additional),
        ability_gain=matched_abilities,
        residual_reduction=expected_residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": matched_abilities,
            "existing_exact_sibling_nodes": existing_exact_sibling_nodes,
            "remaining_residual_sibling_nodes": (
                remaining_residual_sibling_nodes
            ),
            "trusted_program_transitions": complete_cards,
            "unresolved_program_transitions": (
                len(matched_cards) - complete_cards
            ),
            "expected_oracle_residual_reduction": (
                expected_residual_reduction
            ),
            "expected_card_program_residual_reduction": (
                expected_residual_reduction
            ),
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": (
                unsupported_sibling_cards
            ),
            "cards_excluded_by_unsupported_grammar": len(
                unsupported_grammar_cards
            ),
        },
    )


def _target_group_mappings(
    target_schema: Mapping[str, Any] | None,
) -> tuple[Mapping[str, Any], ...]:
    if not isinstance(target_schema, Mapping):
        return ()
    modes = target_schema.get("modes")
    if isinstance(modes, Mapping):
        groups: list[Mapping[str, Any]] = []
        for definition in modes.values():
            if not isinstance(definition, Mapping):
                continue
            nested = definition.get("groups")
            if isinstance(nested, list):
                groups.extend(
                    value for value in nested if isinstance(value, Mapping)
                )
                continue
            groups.append(
                {
                    key: value
                    for key, value in definition.items()
                    if key not in {"effects", "mechanics"}
                }
            )
        return tuple(groups)
    groups = target_schema.get("groups")
    if isinstance(groups, list):
        return tuple(value for value in groups if isinstance(value, Mapping))
    return (target_schema,)


def _node_has_fixed_public_numeric_damage_target(node: Any) -> bool:
    for mapping in _target_group_mappings(node.target_schema):
        try:
            group = TargetGroup.from_mapping(mapping)
        except (TypeError, ValueError):
            continue
        if (
            group.numeric_characteristic is not None
            or group.damage_history is not None
        ):
            return True
    return False


def _fixed_public_numeric_damage_target_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure fixed numeric and positive-damage direct-target closure."""

    registry = load_default_capability_registry()
    matched_cards: dict[str, int] = {}
    complete_cards = 0
    exact_ability_gain = 0
    expected_residual_reduction = 0
    existing_exact_sibling_nodes = 0
    remaining_residual_sibling_nodes = 0
    unsupported_sibling_cards = 0
    unsupported_grammar_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        potential = [
            ability
            for ability in card.get("abilities", [])
            if ability.get("status") != "exact"
            and _matches_probe(
                probe_id,
                _source_line(record, ability),
                card_record=record,
                ability=ability,
            )
        ]
        if not potential:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        if not any(
            node.exact and _node_has_fixed_public_numeric_damage_target(node)
            for face in compiled.faces
            for node in face.nodes
        ):
            unsupported_grammar_cards.add(oracle_id)
            continue
        current_exact = sum(
            node.exact for face in compiled.faces for node in face.nodes
        )
        base_exact = int(card.get("exact_ability_count", 0))
        exact_delta = max(0, current_exact - base_exact)
        base_residuals = sum(
            max(1, len(ability.get("residuals", ())))
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        )
        current_residuals = len(compiled.material_residuals)
        residual_delta = max(0, base_residuals - current_residuals)
        if not (exact_delta or residual_delta):
            continue
        remaining = [
            node
            for face in compiled.faces
            for node in face.nodes
            if not node.exact
        ]
        matched_cards[oracle_id] = len(remaining)
        existing_exact_sibling_nodes += base_exact
        exact_ability_gain += exact_delta
        expected_residual_reduction += residual_delta
        remaining_residual_sibling_nodes += len(remaining)
        if compiled.status == "exact":
            complete_cards += 1
        else:
            unsupported_sibling_cards += 1
    reaches_floor = (
        complete_cards >= int(coverage["minimum_complete_card_gain"])
        or exact_ability_gain >= int(coverage["minimum_exact_ability_gain"])
        or expected_residual_reduction
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=complete_cards,
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=exact_ability_gain,
        residual_reduction=expected_residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": exact_ability_gain,
            "existing_exact_sibling_nodes": existing_exact_sibling_nodes,
            "remaining_residual_sibling_nodes": (
                remaining_residual_sibling_nodes
            ),
            "trusted_program_transitions": complete_cards,
            "unresolved_program_transitions": (
                len(matched_cards) - complete_cards
            ),
            "expected_oracle_residual_reduction": (
                expected_residual_reduction
            ),
            "expected_card_program_residual_reduction": (
                expected_residual_reduction
            ),
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": (
                unsupported_sibling_cards
            ),
            "cards_excluded_by_unsupported_grammar": len(
                unsupported_grammar_cards
            ),
        },
    )


def _typed_leveler_band_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure two-striation creature Levelers through the typed layer owner."""

    registry = load_default_capability_registry()
    matched_cards: dict[str, int] = {}
    complete_cards = 0
    exact_ability_gain = 0
    expected_residual_reduction = 0
    existing_exact_sibling_nodes = 0
    remaining_residual_sibling_nodes = 0
    unsupported_sibling_cards = 0
    unsupported_grammar_cards: set[str] = set()
    band_row = re.compile(
        r"^(?:LEVEL\s+[1-9]\d*(?:[-\u2013\u2014][1-9]\d*|\+)|\d+/\d+)$",
        re.IGNORECASE,
    )
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        if record.layout != "leveler" or not record.is_creature:
            continue
        potential = [
            ability
            for ability in card.get("abilities", [])
            if ability.get("status") != "exact"
            and band_row.fullmatch(_source_line(record, ability)) is not None
        ]
        if not potential:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        band_nodes = [
            node
            for face in compiled.faces
            for node in face.nodes
            if node.exact
            and node.template_id
            in {"leveler-bands-v1", "leveler-band-range-v1"}
        ]
        if len(band_nodes) != 2:
            unsupported_grammar_cards.add(oracle_id)
            continue
        current_exact = sum(
            node.exact for face in compiled.faces for node in face.nodes
        )
        base_exact = int(card.get("exact_ability_count", 0))
        exact_delta = max(0, current_exact - base_exact)
        base_residuals = sum(
            max(1, len(ability.get("residuals", ())))
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        )
        residual_delta = max(
            0, base_residuals - len(compiled.material_residuals)
        )
        if not (exact_delta or residual_delta):
            continue
        remaining = [
            node
            for face in compiled.faces
            for node in face.nodes
            if not node.exact
        ]
        matched_cards[oracle_id] = len(remaining)
        existing_exact_sibling_nodes += base_exact
        exact_ability_gain += exact_delta
        expected_residual_reduction += residual_delta
        remaining_residual_sibling_nodes += len(remaining)
        if compiled.status == "exact":
            complete_cards += 1
        else:
            unsupported_sibling_cards += 1
    reaches_floor = (
        complete_cards >= int(coverage["minimum_complete_card_gain"])
        or exact_ability_gain >= int(coverage["minimum_exact_ability_gain"])
        or expected_residual_reduction
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=complete_cards,
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=exact_ability_gain,
        residual_reduction=expected_residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": exact_ability_gain,
            "existing_exact_sibling_nodes": existing_exact_sibling_nodes,
            "remaining_residual_sibling_nodes": (
                remaining_residual_sibling_nodes
            ),
            "trusted_program_transitions": complete_cards,
            "unresolved_program_transitions": (
                len(matched_cards) - complete_cards
            ),
            "expected_oracle_residual_reduction": (
                expected_residual_reduction
            ),
            "expected_card_program_residual_reduction": (
                expected_residual_reduction
            ),
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": (
                unsupported_sibling_cards
            ),
            "cards_excluded_by_unsupported_grammar": len(
                unsupported_grammar_cards
            ),
        },
    )


def _ordinary_class_lifecycle_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure ordinary fixed-mana Class lifecycles and residual children."""

    registry = load_default_capability_registry()
    matched_cards: dict[str, int] = {}
    complete_cards = 0
    exact_ability_gain = 0
    expected_residual_reduction = 0
    existing_exact_sibling_nodes = 0
    remaining_residual_sibling_nodes = 0
    unsupported_sibling_cards = 0
    unsupported_grammar_cards: set[str] = set()
    structural_line = re.compile(
        r"^(?:\(Gain the next level as a sorcery to add its ability\.\)|"
        r"(?:\{(?:0|[1-9]\d*|[WUBRGC])\})+: Level [23])$",
        re.IGNORECASE,
    )
    lifecycle_templates = {
        "class-lifecycle-reminder-v1",
        "class-level-activation-v1",
        "class-level-static-scope-v1",
    }
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        if record.layout != "class" or "class" not in record.type_line.casefold():
            continue
        potential = [
            ability
            for ability in card.get("abilities", [])
            if ability.get("status") != "exact"
            and structural_line.fullmatch(_source_line(record, ability))
            is not None
        ]
        if len(potential) != 3:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        lifecycle_nodes = [
            node
            for face in compiled.faces
            for node in face.nodes
            if node.exact and node.template_id in lifecycle_templates
        ]
        if len(lifecycle_nodes) != 5:
            unsupported_grammar_cards.add(oracle_id)
            continue
        current_exact = sum(
            node.exact for face in compiled.faces for node in face.nodes
        )
        base_exact = int(card.get("exact_ability_count", 0))
        exact_delta = max(0, current_exact - base_exact)
        base_residuals = sum(
            max(1, len(ability.get("residuals", ())))
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        )
        residual_delta = max(
            0, base_residuals - len(compiled.material_residuals)
        )
        if not (exact_delta or residual_delta):
            continue
        remaining = [
            node
            for face in compiled.faces
            for node in face.nodes
            if not node.exact
        ]
        matched_cards[oracle_id] = len(remaining)
        existing_exact_sibling_nodes += base_exact
        exact_ability_gain += exact_delta
        expected_residual_reduction += residual_delta
        remaining_residual_sibling_nodes += len(remaining)
        if compiled.status == "exact":
            complete_cards += 1
        else:
            unsupported_sibling_cards += 1
    reaches_floor = (
        complete_cards >= int(coverage["minimum_complete_card_gain"])
        or exact_ability_gain >= int(coverage["minimum_exact_ability_gain"])
        or expected_residual_reduction
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=complete_cards,
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=exact_ability_gain,
        residual_reduction=expected_residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": exact_ability_gain,
            "existing_exact_sibling_nodes": existing_exact_sibling_nodes,
            "remaining_residual_sibling_nodes": (
                remaining_residual_sibling_nodes
            ),
            "trusted_program_transitions": complete_cards,
            "unresolved_program_transitions": (
                len(matched_cards) - complete_cards
            ),
            "expected_oracle_residual_reduction": expected_residual_reduction,
            "expected_card_program_residual_reduction": (
                expected_residual_reduction
            ),
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": (
                unsupported_sibling_cards
            ),
            "cards_excluded_by_unsupported_grammar": len(
                unsupported_grammar_cards
            ),
        },
    )


def _spell_history_transformation_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure paired bound keywords and exact legacy upkeep transforms."""

    registry = load_default_capability_registry()
    templates = {
        "daybound-static-v1",
        "nightbound-static-v1",
        "previous-turn-no-spells-self-transform-v1",
        "previous-turn-player-two-spells-self-transform-v1",
    }
    matched_cards: dict[str, int] = {}
    complete_cards = 0
    exact_ability_gain = 0
    expected_residual_reduction = 0
    existing_exact_sibling_nodes = 0
    remaining_residual_sibling_nodes = 0
    unsupported_sibling_cards = 0
    unsupported_grammar_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        potential = [
            ability
            for ability in card.get("abilities", [])
            if ability.get("status") != "exact"
            and _matches_probe(
                probe_id,
                _source_line(record, ability),
                card_record=record,
                ability=ability,
            )
        ]
        if not potential:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        candidate_nodes = [
            node
            for face in compiled.faces
            for node in face.nodes
            if node.exact and node.template_id in templates
        ]
        if len(candidate_nodes) != len(potential):
            unsupported_grammar_cards.add(oracle_id)
            continue
        remaining = [
            node
            for face in compiled.faces
            for node in face.nodes
            if not node.exact
        ]
        matched_cards[oracle_id] = len(remaining)
        gain = len(candidate_nodes)
        exact_ability_gain += gain
        expected_residual_reduction += gain
        existing_exact_sibling_nodes += int(card.get("exact_ability_count", 0))
        remaining_residual_sibling_nodes += len(remaining)
        if compiled.status == "exact":
            complete_cards += 1
        else:
            unsupported_sibling_cards += 1
    reaches_floor = (
        complete_cards >= int(coverage["minimum_complete_card_gain"])
        or exact_ability_gain >= int(coverage["minimum_exact_ability_gain"])
        or expected_residual_reduction
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=complete_cards,
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=exact_ability_gain,
        residual_reduction=expected_residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": exact_ability_gain,
            "existing_exact_sibling_nodes": existing_exact_sibling_nodes,
            "remaining_residual_sibling_nodes": (
                remaining_residual_sibling_nodes
            ),
            "trusted_program_transitions": complete_cards,
            "unresolved_program_transitions": (
                len(matched_cards) - complete_cards
            ),
            "expected_oracle_residual_reduction": (
                expected_residual_reduction
            ),
            "expected_card_program_residual_reduction": (
                expected_residual_reduction
            ),
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": (
                unsupported_sibling_cards
            ),
            "cards_excluded_by_unsupported_grammar": len(
                unsupported_grammar_cards
            ),
        },
    )


def _fixed_token_production_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure exact gains from the bounded fixed token-production grammar."""

    registry = load_default_capability_registry()
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    exact_ability_gain = 0
    expected_residual_reduction = 0
    existing_exact_sibling_nodes = 0
    remaining_residual_sibling_nodes = 0
    unsupported_sibling_cards = 0
    unsupported_grammar_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        blockers = {
            str(value) for value in card.get("minimum_known_blocker_set", ())
        }
        if not (
            blockers.intersection(_FIXED_TOKEN_PRODUCTION_FAMILIES)
            or (
                _CONTINUOUS_LAYER_FAMILY in blockers
                and "Afterlife" in getattr(record, "keywords", ())
            )
        ):
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        previous_exact = int(card.get("exact_ability_count") or 0)
        current_exact = sum(
            int(node.exact)
            for face in compiled.faces
            for node in face.nodes
        )
        ability_gain = max(0, current_exact - previous_exact)
        if not ability_gain:
            unsupported_grammar_cards.add(oracle_id)
            continue
        previous_residuals = sum(
            len(ability.get("residuals", ()))
            for ability in card.get("abilities", ())
        )
        residual_reduction = max(
            0,
            previous_residuals - len(compiled.material_residuals),
        )
        remaining = len(compiled.material_residuals)
        matched_cards[oracle_id] = remaining
        exact_ability_gain += ability_gain
        expected_residual_reduction += residual_reduction
        existing_exact_sibling_nodes += previous_exact
        remaining_residual_sibling_nodes += remaining
        if (
            card.get("oracle_ir_status") != "exact"
            and compiled.status == "exact"
        ):
            complete_cards.add(oracle_id)
        else:
            unsupported_sibling_cards += 1
    reaches_floor = (
        len(complete_cards) >= int(coverage["minimum_complete_card_gain"])
        or exact_ability_gain >= int(coverage["minimum_exact_ability_gain"])
        or expected_residual_reduction
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=exact_ability_gain,
        residual_reduction=expected_residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": exact_ability_gain,
            "existing_exact_sibling_nodes": existing_exact_sibling_nodes,
            "remaining_residual_sibling_nodes": (
                remaining_residual_sibling_nodes
            ),
            "trusted_program_transitions": len(complete_cards),
            "unresolved_program_transitions": (
                len(matched_cards) - len(complete_cards)
            ),
            "expected_oracle_residual_reduction": (
                expected_residual_reduction
            ),
            "expected_card_program_residual_reduction": (
                expected_residual_reduction
            ),
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": (
                unsupported_sibling_cards
            ),
            "cards_excluded_by_unsupported_grammar": len(
                unsupported_grammar_cards
            ),
        },
    )


def _typed_quoted_ability_grant_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure exact typed inner programs behind attached or queried grants."""

    registry = load_default_capability_registry()
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    affected_carriers = 0
    exact_ability_gain = 0
    expected_residual_reduction = 0
    existing_exact_sibling_nodes = 0
    remaining_residual_sibling_nodes = 0
    unsupported_sibling_cards = 0
    unsupported_grammar_cards: set[str] = set()
    template_ids = {
        "continuous-attached-fixed-characteristics-granted-ability-v1",
        "continuous-fixed-query-granted-ability-v1",
    }
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        candidates = [
            ability
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
            and _CONTINUOUS_LAYER_FAMILY
            in {
                str(value)
                for value in ability.get("blockers", {}).get(
                    "canonical_family_ids", ()
                )
            }
            and _matches_probe(
                probe_id,
                _source_line(record, ability),
                card_record=record,
                ability=ability,
            )
        ]
        if not candidates:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        represented = 0
        for ability in candidates:
            face_id = str(ability.get("face_id") or "front")
            source_line = int(ability.get("source_line") or 0)
            face = next(
                (value for value in compiled.faces if value.face_id == face_id),
                None,
            )
            if face is None:
                continue
            outer = [
                node
                for node in face.nodes
                if node.span.line == source_line
                and node.exact
                and node.template_id in template_ids
            ]
            inner = [
                node
                for node in face.nodes
                if node.span.line == source_line
                and node.exact
                and node.kind.startswith("granted_")
            ]
            if len(outer) == 1 and len(inner) == 1:
                represented += 1
        if not represented:
            unsupported_grammar_cards.add(oracle_id)
            continue
        if represented != len(candidates):
            unsupported_grammar_cards.add(oracle_id)
        previous_residuals = sum(
            len(ability.get("residuals", ()))
            for ability in card.get("abilities", ())
        )
        residual_reduction = max(
            0,
            previous_residuals - len(compiled.material_residuals),
        )
        remaining = len(compiled.material_residuals)
        matched_cards[oracle_id] = remaining
        affected_carriers += represented
        exact_ability_gain += represented * 2
        expected_residual_reduction += residual_reduction
        existing_exact_sibling_nodes += int(card.get("exact_ability_count", 0))
        remaining_residual_sibling_nodes += remaining
        if (
            card.get("oracle_ir_status") != "exact"
            and compiled.status == "exact"
        ):
            complete_cards.add(oracle_id)
        else:
            unsupported_sibling_cards += 1
    reaches_floor = (
        len(complete_cards) >= int(coverage["minimum_complete_card_gain"])
        or exact_ability_gain >= int(coverage["minimum_exact_ability_gain"])
        or expected_residual_reduction
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=exact_ability_gain,
        residual_reduction=expected_residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": affected_carriers,
            "existing_exact_sibling_nodes": existing_exact_sibling_nodes,
            "remaining_residual_sibling_nodes": (
                remaining_residual_sibling_nodes
            ),
            "trusted_program_transitions": len(complete_cards),
            "unresolved_program_transitions": (
                len(matched_cards) - len(complete_cards)
            ),
            "expected_oracle_residual_reduction": (
                expected_residual_reduction
            ),
            "expected_card_program_residual_reduction": (
                expected_residual_reduction
            ),
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": (
                unsupported_sibling_cards
            ),
            "cards_excluded_by_unsupported_grammar": len(
                unsupported_grammar_cards
            ),
        },
    )


def _partner_with_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure the indivisible setup-and-entry Partner with production."""

    registry = load_default_capability_registry()
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    affected_carriers = 0
    exact_ability_gain = 0
    expected_residual_reduction = 0
    existing_exact_sibling_nodes = 0
    remaining_residual_sibling_nodes = 0
    unsupported_sibling_cards = 0
    unsupported_grammar_cards: set[str] = set()
    template_ids = {
        COMMANDER_PAIRING_TEMPLATE_ID,
        PARTNER_WITH_SEARCH_TEMPLATE_ID,
    }
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        candidates = [
            ability
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
            and _CONTINUOUS_LAYER_FAMILY
            in {
                str(value)
                for value in ability.get("blockers", {}).get(
                    "canonical_family_ids", ()
                )
            }
            and _matches_probe(
                probe_id,
                _source_line(record, ability),
                card_record=record,
                ability=ability,
            )
        ]
        if not candidates:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        represented = 0
        for ability in candidates:
            face_id = str(ability.get("face_id") or "front")
            source_line = int(ability.get("source_line") or 0)
            face = next(
                (
                    value
                    for value in compiled.faces
                    if value.face_id == face_id
                ),
                None,
            )
            nodes = (
                [
                    node
                    for node in face.nodes
                    if node.span.line == source_line
                    and node.exact
                    and node.template_id in template_ids
                ]
                if face is not None
                else []
            )
            if (
                len(nodes) == 2
                and {node.template_id for node in nodes} == template_ids
            ):
                represented += 1
        if not represented:
            unsupported_grammar_cards.add(oracle_id)
            continue
        if represented != len(candidates):
            unsupported_grammar_cards.add(oracle_id)
        previous_residuals = sum(
            max(1, len(ability.get("residuals", ())))
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        )
        residual_reduction = max(
            0,
            previous_residuals - len(compiled.material_residuals),
        )
        remaining = len(compiled.material_residuals)
        matched_cards[oracle_id] = remaining
        affected_carriers += represented
        exact_ability_gain += represented * 2
        expected_residual_reduction += residual_reduction
        existing_exact_sibling_nodes += int(card.get("exact_ability_count", 0))
        remaining_residual_sibling_nodes += remaining
        if card.get("oracle_ir_status") != "exact" and compiled.status == "exact":
            complete_cards.add(oracle_id)
        else:
            unsupported_sibling_cards += 1
    reaches_floor = (
        len(complete_cards) >= int(coverage["minimum_complete_card_gain"])
        or exact_ability_gain >= int(coverage["minimum_exact_ability_gain"])
        or expected_residual_reduction
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=exact_ability_gain,
        residual_reduction=expected_residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": affected_carriers,
            "existing_exact_sibling_nodes": existing_exact_sibling_nodes,
            "remaining_residual_sibling_nodes": (
                remaining_residual_sibling_nodes
            ),
            "trusted_program_transitions": len(complete_cards),
            "unresolved_program_transitions": (
                len(matched_cards) - len(complete_cards)
            ),
            "expected_oracle_residual_reduction": (
                expected_residual_reduction
            ),
            "expected_card_program_residual_reduction": (
                expected_residual_reduction
            ),
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": (
                unsupported_sibling_cards
            ),
            "cards_excluded_by_unsupported_grammar": len(
                unsupported_grammar_cards
            ),
        },
    )


def _fixed_mana_madness_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure the two-ability fixed-mana Madness lifecycle."""

    registry = load_default_capability_registry()
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    affected_carriers = 0
    exact_ability_gain = 0
    expected_residual_reduction = 0
    existing_exact_sibling_nodes = 0
    remaining_residual_sibling_nodes = 0
    unsupported_sibling_cards = 0
    unsupported_grammar_cards: set[str] = set()
    templates = {
        MADNESS_REPLACEMENT_TEMPLATE_ID,
        MADNESS_TRIGGER_TEMPLATE_ID,
    }
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        residual_abilities = [
            ability
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        ]
        madness_abilities = [
            ability
            for ability in residual_abilities
            if _source_line(record, ability).strip().casefold().startswith(
                "madness"
            )
        ]
        candidates = [
            ability
            for ability in madness_abilities
            if _FIXED_MANA_MADNESS_FAMILIES.intersection(
                {
                str(value)
                for value in ability.get("blockers", {}).get(
                    "canonical_family_ids", ()
                )
                }
            )
            and _matches_probe(
                probe_id,
                _source_line(record, ability),
                card_record=record,
                ability=ability,
            )
        ]
        if madness_abilities and not candidates:
            unsupported_grammar_cards.add(oracle_id)
        if not candidates:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        represented = 0
        for ability in candidates:
            face_id = str(ability.get("face_id") or "front")
            source_line = int(ability.get("source_line") or 0)
            face = next(
                (
                    value
                    for value in compiled.faces
                    if value.face_id == face_id
                ),
                None,
            )
            nodes = (
                [
                    node
                    for node in face.nodes
                    if node.span.line == source_line
                    and node.exact
                    and node.template_id in templates
                ]
                if face is not None
                else []
            )
            if len(nodes) == 2 and {node.template_id for node in nodes} == templates:
                represented += 1
        if not represented:
            unsupported_grammar_cards.add(oracle_id)
            continue
        if represented != len(candidates):
            unsupported_grammar_cards.add(oracle_id)
        previous_residuals = sum(
            max(1, len(ability.get("residuals", ())))
            for ability in residual_abilities
        )
        residual_reduction = max(
            0,
            previous_residuals - len(compiled.material_residuals),
        )
        remaining = len(compiled.material_residuals)
        matched_cards[oracle_id] = remaining
        affected_carriers += represented
        exact_ability_gain += represented * 2
        expected_residual_reduction += residual_reduction
        existing_exact_sibling_nodes += int(card.get("exact_ability_count", 0))
        remaining_residual_sibling_nodes += remaining
        if card.get("oracle_ir_status") != "exact" and compiled.status == "exact":
            complete_cards.add(oracle_id)
        else:
            unsupported_sibling_cards += 1
    reaches_floor = (
        len(complete_cards) >= int(coverage["minimum_complete_card_gain"])
        or exact_ability_gain >= int(coverage["minimum_exact_ability_gain"])
        or expected_residual_reduction
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=exact_ability_gain,
        residual_reduction=expected_residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": affected_carriers,
            "existing_exact_sibling_nodes": existing_exact_sibling_nodes,
            "remaining_residual_sibling_nodes": (
                remaining_residual_sibling_nodes
            ),
            "trusted_program_transitions": len(complete_cards),
            "unresolved_program_transitions": (
                len(matched_cards) - len(complete_cards)
            ),
            "expected_oracle_residual_reduction": expected_residual_reduction,
            "expected_card_program_residual_reduction": (
                expected_residual_reduction
            ),
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": unsupported_sibling_cards,
            "cards_excluded_by_unsupported_grammar": len(
                unsupported_grammar_cards
            ),
        },
    )


def _fixed_battlefield_query_characteristic_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure exact static query characteristics through integrated owners."""

    registry = load_default_capability_registry()
    handler_ids = {
        "continuous.anthem.fixed-query.v2",
        "continuous.ability.fixed-query-keyword-grant.v1",
        "continuous.characteristics.fixed-query-grant.v1",
    }
    matched_abilities = 0
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        candidates = []
        for ability in card.get("abilities", []):
            family_ids = {
                str(value)
                for value in ability.get("blockers", {}).get(
                    "canonical_family_ids", []
                )
            }
            if (
                ability.get("status") == "exact"
                or not family_ids
                or not family_ids.intersection(member_ids)
                or not family_ids <= member_ids
                or not _matches_probe(
                    probe_id,
                    _source_line(record, ability),
                    card_record=record,
                    ability=ability,
                )
            ):
                continue
            candidates.append(ability)
        if not candidates:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        nodes = {
            node.node_id: node
            for face in compiled.faces
            for node in face.nodes
        }
        card_matches = sum(
            node is not None
            and node.exact
            and any(
                descriptor.get("handler_id") in handler_ids
                for descriptor in node.handlers
            )
            for ability in candidates
            for node in (nodes.get(str(ability.get("ability_id") or "")),)
        )
        if not card_matches:
            continue
        matched_abilities += card_matches
        matched_cards[oracle_id] = len(
            set(card.get("minimum_known_blocker_set", [])) - member_ids
        )
        if compiled.status == "exact":
            complete_cards.add(oracle_id)
    reaches_floor = (
        len(complete_cards) >= int(coverage["minimum_complete_card_gain"])
        or matched_abilities >= int(coverage["minimum_exact_ability_gain"])
        or matched_abilities
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=matched_abilities,
        residual_reduction=matched_abilities,
        reaches_floor=reaches_floor,
    )


def _attached_characteristic_closure_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure attached characteristics through the integrated compiler."""

    registry = load_default_capability_registry()
    matched_abilities = 0
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        candidates = []
        for ability in card.get("abilities", []):
            family_ids = {
                str(value)
                for value in ability.get("blockers", {}).get(
                    "canonical_family_ids", []
                )
            }
            if (
                ability.get("status") == "exact"
                or not family_ids
                or not family_ids.intersection(member_ids)
                or not family_ids <= member_ids
                or not _matches_probe(
                    probe_id,
                    _source_line(record, ability),
                    card_record=record,
                    ability=ability,
                )
            ):
                continue
            candidates.append(ability)
        if not candidates:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        nodes = {
            node.node_id: node
            for face in compiled.faces
            for node in face.nodes
        }
        card_matches = sum(
            node is not None
            and node.exact
            and any(
                descriptor.get("handler_id")
                == "continuous.attached.fixed-characteristics.v1"
                for descriptor in node.handlers
            )
            for ability in candidates
            for node in (nodes.get(str(ability.get("ability_id") or "")),)
        )
        if not card_matches:
            continue
        matched_abilities += card_matches
        matched_cards[oracle_id] = len(
            set(card.get("minimum_known_blocker_set", [])) - member_ids
        )
        if compiled.status == "exact":
            complete_cards.add(oracle_id)
    reaches_floor = (
        len(complete_cards) >= int(coverage["minimum_complete_card_gain"])
        or matched_abilities >= int(coverage["minimum_exact_ability_gain"])
        or matched_abilities
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=matched_abilities,
        residual_reduction=matched_abilities,
        reaches_floor=reaches_floor,
    )


def _fixed_face_down_lifecycle_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure fixed methods and source face-up triggers as one lifecycle."""

    registry = load_default_capability_registry()
    matched_abilities = 0
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        candidates = []
        for ability in card.get("abilities", []):
            family_ids = {
                str(value)
                for value in ability.get("blockers", {}).get(
                    "canonical_family_ids", []
                )
            }
            if (
                ability.get("status") == "exact"
                or not family_ids
                or not family_ids.intersection(member_ids)
                or not family_ids <= member_ids
                or not _matches_probe(
                    probe_id,
                    _source_line(record, ability),
                    card_record=record,
                    ability=ability,
                )
            ):
                continue
            candidates.append(ability)
        if not candidates:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        nodes = {
            node.node_id: node
            for face in compiled.faces
            for node in face.nodes
        }
        card_matches = sum(
            node is not None
            and node.exact
            and (
                str(node.template_id or "").startswith(
                    ("disguise-fixed-mana-", "megamorph-fixed-mana-")
                )
                or (
                    node.event == "permanent.turned_face_up"
                    and node.event_condition
                    == {
                        "field": "card",
                        "op": "eq",
                        "value": "$source.ref",
                    }
                )
            )
            for ability in candidates
            for node in (nodes.get(str(ability.get("ability_id") or "")),)
        )
        if not card_matches:
            continue
        matched_abilities += card_matches
        matched_cards[oracle_id] = len(
            set(card.get("minimum_known_blocker_set", [])) - member_ids
        )
        if compiled.status == "exact":
            complete_cards.add(oracle_id)
    reaches_floor = (
        len(complete_cards) >= int(coverage["minimum_complete_card_gain"])
        or matched_abilities >= int(coverage["minimum_exact_ability_gain"])
        or matched_abilities
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=matched_abilities,
        residual_reduction=matched_abilities,
        reaches_floor=reaches_floor,
    )


def _fixed_source_pronoun_damage_trigger_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure exact source-self damage triggers through the integrated owner."""

    registry = load_default_capability_registry()
    matched_abilities = 0
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        candidates = []
        for ability in card.get("abilities", []):
            family_ids = {
                str(value)
                for value in ability.get("blockers", {}).get(
                    "canonical_family_ids", []
                )
            }
            if (
                ability.get("status") == "exact"
                or not family_ids
                or not family_ids.intersection(member_ids)
                or not family_ids <= member_ids
            ):
                continue
            candidates.append(ability)
        if not candidates:
            continue
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        candidates = [
            ability for ability in candidates
            if _matches_probe(
                probe_id, _source_line(record, ability),
                card_record=record, ability=ability,
            )
        ]
        if not candidates:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        nodes = {
            node.node_id: node
            for face in compiled.faces
            for node in face.nodes
        }
        card_matches = 0
        for ability in candidates:
            source = _source_line(record, ability)
            node = nodes.get(str(ability.get("ability_id") or ""))
            if (
                node is None
                or not node.exact
                or node.event
                not in {"permanent.enter.self", "creature.dies.self"}
                or not _matches_probe(
                    probe_id,
                    source,
                    card_record=record,
                    ability=ability,
                )
            ):
                continue
            card_matches += 1
        if not card_matches:
            continue
        matched_abilities += card_matches
        matched_cards[oracle_id] = len(
            set(card.get("minimum_known_blocker_set", [])) - member_ids
        )
        if compiled.status == "exact":
            complete_cards.add(oracle_id)
    reaches_floor = (
        len(complete_cards) >= int(coverage["minimum_complete_card_gain"])
        or matched_abilities >= int(coverage["minimum_exact_ability_gain"])
        or matched_abilities
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=matched_abilities,
        residual_reduction=matched_abilities,
        reaches_floor=reaches_floor,
    )


def _fixed_optional_mana_payment_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure fixed payment triggers through the integrated typed owners."""

    registry = load_default_capability_registry()
    matched_abilities = 0
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        candidates = []
        for ability in card.get("abilities", []):
            family_ids = {
                str(value)
                for value in ability.get("blockers", {}).get(
                    "canonical_family_ids", []
                )
            }
            if (
                ability.get("status") == "exact"
                or not family_ids
                or not family_ids.intersection(member_ids)
                or not family_ids <= member_ids
                or not _matches_probe(
                    probe_id,
                    _source_line(record, ability),
                    card_record=record,
                    ability=ability,
                )
            ):
                continue
            candidates.append(ability)
        if not candidates:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        nodes = {
            node.node_id: node
            for face in compiled.faces
            for node in face.nodes
        }
        card_matches = sum(
            node is not None
            and node.exact
            and FIXED_OPTIONAL_MANA_PAYMENT_MECHANIC in node.mechanics
            for ability in candidates
            for node in (nodes.get(str(ability.get("ability_id") or "")),)
        )
        if not card_matches:
            continue
        matched_abilities += card_matches
        matched_cards[oracle_id] = len(
            set(card.get("minimum_known_blocker_set", [])) - member_ids
        )
        if compiled.status == "exact":
            complete_cards.add(oracle_id)
    reaches_floor = (
        len(complete_cards) >= int(coverage["minimum_complete_card_gain"])
        or matched_abilities >= int(coverage["minimum_exact_ability_gain"])
        or matched_abilities
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=matched_abilities,
        residual_reduction=matched_abilities,
        reaches_floor=reaches_floor,
    )


def _target_group_maximum(node: Any) -> int:
    schema = node.target_schema
    if not isinstance(schema, Mapping):
        return 0
    for field in ("count", "max", "up_to"):
        value = schema.get(field)
        if type(value) is int:
            return value
    return 0


def _contains_fixed_library_selection(value: Any) -> bool:
    if isinstance(value, Mapping):
        if value.get("op") == "fixed_library_selection":
            return True
        return any(
            _contains_fixed_library_selection(child)
            for child in value.values()
        )
    if isinstance(value, (list, tuple)):
        return any(
            _contains_fixed_library_selection(child) for child in value
        )
    return False


def _fixed_library_selection_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure complete promotions through the integrated partition owner."""

    registry = load_default_capability_registry()
    matched_abilities = 0
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        candidates = [
            ability
            for ability in card.get("abilities", [])
            if ability.get("status") != "exact"
            and _matches_probe(
                probe_id,
                _source_line(record, ability),
                card_record=record,
                ability=ability,
            )
        ]
        if not candidates:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        nodes = {
            node.node_id: node
            for face in compiled.faces
            for node in face.nodes
        }
        card_matches = sum(
            node is not None
            and node.exact
            and _contains_fixed_library_selection(node.to_dict())
            for ability in candidates
            for node in (nodes.get(str(ability.get("ability_id") or "")),)
        )
        if not card_matches:
            continue
        matched_abilities += card_matches
        matched_cards[oracle_id] = len(
            set(card.get("minimum_known_blocker_set", [])) - member_ids
        )
        if compiled.status == "exact":
            complete_cards.add(oracle_id)
    reaches_floor = (
        len(complete_cards) >= int(coverage["minimum_complete_card_gain"])
        or matched_abilities >= int(coverage["minimum_exact_ability_gain"])
        or matched_abilities
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=matched_abilities,
        residual_reduction=matched_abilities,
        reaches_floor=reaches_floor,
    )


def _contains_fixed_hand_inspection(value: Any) -> bool:
    if isinstance(value, Mapping):
        return bool(
            value.get("op") == FIXED_HAND_INSPECTION_OPERATION
            or any(
                _contains_fixed_hand_inspection(child)
                for child in value.values()
            )
        )
    if isinstance(value, (list, tuple)):
        return any(_contains_fixed_hand_inspection(child) for child in value)
    return False


def _fixed_hand_inspection_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure exact promotions through the integrated hidden-hand owner."""

    registry = load_default_capability_registry()
    matched_abilities = 0
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    residual_reduction = 0
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        candidates = [
            ability
            for ability in card.get("abilities", [])
            if ability.get("status") != "exact"
            and _matches_probe(
                probe_id,
                _source_line(record, ability),
                card_record=record,
                ability=ability,
            )
        ]
        if not candidates:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        represented = 0
        for ability in candidates:
            face_id = str(ability.get("face_id") or "front")
            source_line = int(ability.get("source_line") or 0)
            face = next(
                (
                    value
                    for value in compiled.faces
                    if value.face_id == face_id
                ),
                None,
            )
            if face is not None and any(
                node.exact
                and node.span.line == source_line
                and _contains_fixed_hand_inspection(node.to_dict())
                for node in face.nodes
            ):
                represented += 1
        if not represented:
            continue
        matched_abilities += represented
        matched_cards[oracle_id] = len(
            set(card.get("minimum_known_blocker_set", [])) - member_ids
        )
        base_residuals = sum(
            max(1, len(ability.get("residuals", ())))
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        )
        residual_reduction += max(
            0, base_residuals - len(compiled.material_residuals)
        )
        if compiled.status == "exact":
            complete_cards.add(oracle_id)
    reaches_floor = (
        len(complete_cards) >= int(coverage["minimum_complete_card_gain"])
        or matched_abilities >= int(coverage["minimum_exact_ability_gain"])
        or residual_reduction
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=matched_abilities,
        residual_reduction=residual_reduction,
        reaches_floor=reaches_floor,
    )


def _bound_effect_program_measurement(
    *, frontier, bundle_id, probe_id, cards_by_oracle_id, coverage,
    cohort_fingerprint, database,
) -> dict[str, Any]:
    """Measure exact promotions and real whole-program capability closure."""

    if database is None:
        raise WorkSelectionCohortMeasurementError("Capability-closed harvest measurement requires the pinned database")
    registry = load_default_capability_registry()
    capability = {
        _PROBE_QUALIFIED_ZONE_EVENT: QUALIFIED_ZONE_CAPABILITY,
        _PROBE_COUNTER_QUALIFIED_ZONE_EVENT: COUNTER_QUALIFIED_ZONE_CAPABILITY,
        _PROBE_NAMED_COUNTER_DOUBLING: "counter.producer.named_doubling",
        _PROBE_PUBLIC_QUANTITY_MANA: "mana.production.public_quantity",
        _PROBE_STATIC_CHARACTERISTIC_SETTING: "continuous.characteristics.fixed_public_setting",
        _PROBE_WHOLE_HAND_DISCARD: "zone.discard.whole_hand",
        _PROBE_COUNTER_PLACEMENT_EVENT: "trigger.event.normalized_counter_placement",
        _PROBE_BOUND_EFFECT_PROGRAM: BOUND_EFFECT_PROGRAM_CAPABILITY,
        _PROBE_FIXED_CONTROL_UNTAP: "continuous.control.fixed_resolution",
        _PROBE_ENTRY_DESIGNATIONS: "zone.entry.public_designation",
        _PROBE_ENTRY_DESIGNATIONS_V2: "zone.entry.public_designation",
        _PROBE_DECLARED_EFFECT_AMOUNT: "quantity_expression.declared_effect_amount",
        _PROBE_FIXED_ANIMATION: "continuous.resolution.fixed_source_characteristics_until_end_of_turn",
        _PROBE_FIXED_EFFECT_PAYMENT: "effect.choice.optional_fixed_mana_payment",
        _PROBE_STACK_CONTROLLER_PAYMENT: "stack.counter.controller_payment",
        _PROBE_LINKED_EXILE_RETURN: "zone.linked_exile_return.fixed",
        _PROBE_SCALAR_EFFECT_AMOUNT: "quantity_expression.scalar_effect_amount",
        _PROBE_TOKEN_COPY_RECIPE: "token.creation.fixed_copy",
        _PROBE_TAP_STATE_EVENT: "trigger.event.normalized_public_action",
        _PROBE_PUBLIC_COLLECTION_QUANTITY: None,
        _PROBE_SOURCE_SELF_REFERENCES: None,
        _PROBE_SOURCE_MAINTENANCE: 'trigger.source.fixed_maintenance',
        _PROBE_COUNTED_ACTIVATION_COST: 'activation.selected_zone_change.fixed',
        _PROBE_KICKED_ENTRY: 'trigger.entry.fixed_kicked_result',
        _PROBE_TARGET_ANNOUNCEMENT: 'trigger.event.normalized_target_announcement',
        _PROBE_KICKED_SPELL: 'resolution.effect.fixed_cast_fact',
        _PROBE_EVENT_CARD_RETURN: 'zone.return.fixed_event_card',
        _PROBE_BATCHED_SUPPORT: None,
        _PROBE_PERMANENT_PRICE: None,
        _PROBE_CAST_CREATURE_TARGET: "trigger.event.spell_cast_creature_target",
    }[probe_id]
    capabilities = {capability} if capability is not None else {
        "continuous.characteristics.query_count_modifier",
        "quantity_expression.public_query_effect_amount",
        "continuous.characteristics.query_power_toughness_definition",
    }
    if probe_id == _PROBE_PERMANENT_PRICE:
        capabilities = {
            'casting.additional_cost.fixed_counter_placement', 'casting.additional_cost.fixed_sacrifice',
            'casting.additional_cost.fixed_alternative', 'casting.additional_cost.fixed_life_payment',
            'casting.additional_cost.zone_change.fixed_discard', 'casting.additional_cost.zone_change.fixed_exile',
            'casting.additional_cost.zone_change.fixed_return_to_owner_hand',
        }
    if probe_id == _PROBE_BATCHED_SUPPORT:
        capabilities = {
            'trigger.source.fixed_maintenance', 'activation.selected_zone_change.fixed',
            'trigger.entry.fixed_kicked_result', 'trigger.event.normalized_target_announcement',
            'resolution.effect.fixed_cast_fact', 'zone.return.fixed_event_card',
            'quantity_expression.declared_effect_amount', 'quantity_expression.scalar_effect_amount',
        }
    if probe_id == _PROBE_SOURCE_SELF_REFERENCES:
        capabilities = {
            "trigger.event.normalized_self_attack", "trigger.effect.fixed_event",
            "trigger.event.normalized_public_action", "trigger.event.normalized_damage",
            "trigger.event.normalized_zone_change", "counter.producer.fixed_event_trigger",
            "continuous.resolution.fixed_source_characteristics_until_end_of_turn",
        }
    if probe_id == _PROBE_FIXED_CONTROL_UNTAP:
        capabilities.add("untap.step.optional_source")
    if probe_id in {_PROBE_ENTRY_DESIGNATIONS, _PROBE_ENTRY_DESIGNATIONS_V2}:
        capabilities.add("continuous.characteristics.chosen_designation")
    abilities = residuals = 0
    remaining: dict[str, int] = {}
    complete: set[str] = set()
    semantic_registry: SemanticRegistry | None = None
    for card in frontier.get("cards", ()):
        if card.get("oracle_ir_status") == "exact":
            continue
        oracle_id = str(card["oracle_id"])
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(f"Missing pinned card {oracle_id}")
        if not _matches_probe(probe_id, record.oracle_text, card_record=record):
            continue
        compiled = compile_oracle_card(record, capability_registry=registry,
                                       capability_profile="commander_review")
        previous = {(str(a.get("face_id") or "front"), str(a.get("ability_id") or "")): a
                    for a in card.get("abilities", ())}
        promoted = {
            (face.face_id, node.node_id) for face in compiled.faces for node in face.nodes
            if node.exact and capabilities.intersection(node.capability_dependencies)
            and previous.get((face.face_id, node.node_id), {}).get("status") != "exact"
        }
        if not promoted:
            continue
        abilities += (
            sum(node.exact for face in compiled.faces for node in face.nodes)
            - sum(ability.get("status") == "exact" for ability in previous.values())
            if probe_id in {_PROBE_LINKED_EXILE_RETURN, _PROBE_SCALAR_EFFECT_AMOUNT, _PROBE_TOKEN_COPY_RECIPE} else len(promoted)
        )
        residuals += sum(len(a.get("residuals", ())) for identity, a in previous.items() if identity in promoted)
        remaining[oracle_id] = sum(a.get("status") != "exact" and identity not in promoted
                                  for identity, a in previous.items())
        if compiled.status == "exact":
            if semantic_registry is None:
                semantic_registry = SemanticRegistry()
            program = compile_best_available_card_program(
                database, record, semantic_registry=semantic_registry,
                capability_registry=registry, capability_profile="commander_review",
            )
            if bind_card_program_runtime(program, capability_registry=registry,
                                         profile="commander_review")["strict_capability_ready"]:
                complete.add(oracle_id)
    reaches_floor = bool(complete) and (
        len(complete) >= int(coverage["minimum_complete_card_gain"])
        or abilities >= int(coverage["minimum_exact_ability_gain"])
        or residuals >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(remaining),
        complete_gain=len(complete),
        blocker_counts=_additional_blocker_counts(remaining),
        ability_gain=abilities,
        residual_reduction=residuals,
        reaches_floor=reaches_floor,
    )


def _temporary_target_interaction_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Count current exact nodes, never lexical matches or old hand counts."""

    registry = load_default_capability_registry()
    abilities = residuals = 0
    remaining_by_card: dict[str, int] = {}
    complete: set[str] = set()
    for card in frontier.get("cards", ()):
        if card.get("oracle_ir_status") == "exact":
            continue
        oracle_id = str(card["oracle_id"])
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(f"Missing pinned card {oracle_id}")
        if "target " not in record.oracle_text.casefold() or "until end of turn" not in record.oracle_text.casefold():
            continue
        compiled = compile_oracle_card(record, capability_registry=registry,
                                       capability_profile="commander_review")
        previous = {(str(a.get("face_id") or "front"), str(a.get("ability_id") or "")): a
                    for a in card.get("abilities", ())}
        promoted = {
            (face.face_id, node.node_id) for face in compiled.faces for node in face.nodes
            if node.exact and TEMPORARY_TARGET_INTERACTION_CAPABILITY in node.capability_dependencies
            and previous.get((face.face_id, node.node_id), {}).get("status") != "exact"
        }
        if not promoted:
            continue
        abilities += len(promoted)
        residuals += sum(len(a.get("residuals", ())) for identity, a in previous.items() if identity in promoted)
        remaining_by_card[oracle_id] = sum(
            a.get("status") != "exact" and identity not in promoted for identity, a in previous.items()
        )
        if compiled.status == "exact":
            complete.add(oracle_id)
    reaches_floor = (
        len(complete) >= int(coverage["minimum_complete_card_gain"])
        or abilities >= int(coverage["minimum_exact_ability_gain"])
        or residuals >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(remaining_by_card),
        complete_gain=len(complete),
        blocker_counts=_additional_blocker_counts(remaining_by_card),
        ability_gain=abilities,
        residual_reduction=residuals,
        reaches_floor=reaches_floor,
    )


def _fixed_homogeneous_target_set_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure only direct plural target-set promotions through the full owner."""

    registry = load_default_capability_registry()
    matched_abilities = 0
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        candidates = []
        for ability in card.get("abilities", []):
            family_ids = {
                str(value)
                for value in ability.get("blockers", {}).get(
                    "canonical_family_ids", []
                )
            }
            if (
                ability.get("status") == "exact"
                or not family_ids
                or not family_ids.intersection(member_ids)
                or not family_ids <= member_ids
            ):
                continue
            candidates.append(ability)
        if not candidates:
            continue
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        # Every admitted production contains this plural-target phrase after
        # whitespace normalization, including activated and triggered bodies.
        if not re.search(
            r"\b(?:two|three|four|five|six)(?: other)? target\b",
            " ".join(" ".join((record.oracle_text, *(str(face.get("oracle_text") or "")
                                               for face in record.faces))).split()),
            re.IGNORECASE,
        ):
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        nodes = {
            node.node_id: node
            for face in compiled.faces
            for node in face.nodes
        }
        card_matches = 0
        for ability in candidates:
            node = nodes.get(str(ability.get("ability_id") or ""))
            mechanics = set(node.mechanics) if node is not None else set()
            if (
                node is None
                or not node.exact
                or FIXED_HOMOGENEOUS_TARGET_SET_MECHANIC not in mechanics
                or mechanics.intersection(_FIXED_TARGET_SET_COMPOSITION_MECHANICS)
                or _target_group_maximum(node) < 2
            ):
                continue
            card_matches += 1
        if not card_matches:
            continue
        matched_abilities += card_matches
        matched_cards[oracle_id] = len(
            set(card.get("minimum_known_blocker_set", [])) - member_ids
        )
        if compiled.status == "exact":
            complete_cards.add(oracle_id)
    reaches_floor = (
        len(complete_cards) >= int(coverage["minimum_complete_card_gain"])
        or matched_abilities >= int(coverage["minimum_exact_ability_gain"])
        or matched_abilities
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=matched_abilities,
        residual_reduction=matched_abilities,
        reaches_floor=reaches_floor,
    )


def _could_be_fixed_controlled_characteristic(source: str) -> bool:
    normalized = " ".join(source.casefold().split())
    return (
        "until end of turn" in normalized
        and "you control" in normalized
        and any(
            marker in normalized
            for marker in (" gain ", " get ", " have ")
        )
    )


def _contains_fixed_controlled_characteristic_effect(value: Any) -> bool:
    if isinstance(value, Mapping):
        if (
            value.get("op")
            == "modify_all_matching_permanents_until_end_of_turn"
            and isinstance(value.get("keywords"), list)
            and bool(value["keywords"])
            and type(value.get("power")) is int
            and type(value.get("toughness")) is int
        ):
            return True
        return any(
            _contains_fixed_controlled_characteristic_effect(child)
            for child in value.values()
        )
    if isinstance(value, (list, tuple)):
        return any(
            _contains_fixed_controlled_characteristic_effect(child)
            for child in value
        )
    return False


def _fixed_controlled_characteristic_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure integrated fixed controlled characteristic promotions."""

    registry = load_default_capability_registry()
    matched_abilities = 0
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        candidates = [
            ability
            for ability in card.get("abilities", [])
            if ability.get("status") != "exact"
            and _could_be_fixed_controlled_characteristic(
                _source_line(record, ability)
            )
        ]
        if not candidates:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        nodes = {
            node.node_id: node
            for face in compiled.faces
            for node in face.nodes
        }
        card_matches = sum(
            node is not None
            and node.exact
            and _contains_fixed_controlled_characteristic_effect(
                node.to_dict()
            )
            for ability in candidates
            for node in (nodes.get(str(ability.get("ability_id") or "")),)
        )
        if not card_matches:
            continue
        matched_abilities += card_matches
        matched_cards[oracle_id] = len(
            set(card.get("minimum_known_blocker_set", [])) - member_ids
        )
        if compiled.status == "exact":
            complete_cards.add(oracle_id)
    reaches_floor = (
        len(complete_cards) >= int(coverage["minimum_complete_card_gain"])
        or matched_abilities >= int(coverage["minimum_exact_ability_gain"])
        or matched_abilities
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=matched_abilities,
        residual_reduction=matched_abilities,
        reaches_floor=reaches_floor,
    )


_FIXED_PUBLIC_CHARACTERISTIC_SCOPE = re.compile(
    r"(?:All creatures|Creatures your opponents control|"
    r"Creatures target player controls|Attacking creatures(?: you control)?|"
    r"Blocking creatures(?: you control)?|Other attacking creatures|"
    r"Each other attacking creature) (?:get|gets|gain|gains) .+ "
    r"until end of turn\.?(?:\s*\([^)]*\))?$",
    re.IGNORECASE,
)


def _contains_fixed_public_characteristic_effect(value: Any) -> bool:
    if isinstance(value, Mapping):
        if (
            value.get("op")
            == "modify_all_matching_permanents_until_end_of_turn"
            and type(value.get("power")) is int
            and type(value.get("toughness")) is int
            and isinstance(value.get("predicate"), Mapping)
        ):
            return True
        return any(
            _contains_fixed_public_characteristic_effect(child)
            for child in value.values()
        )
    if isinstance(value, (list, tuple)):
        return any(
            _contains_fixed_public_characteristic_effect(child)
            for child in value
        )
    return False


def _fixed_public_characteristic_set_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure exact public creature-set modifiers through the shared owner."""

    registry = load_default_capability_registry()
    matched_abilities = 0
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        candidates = [
            ability
            for ability in card.get("abilities", [])
            if ability.get("status") != "exact"
            and _FIXED_PUBLIC_CHARACTERISTIC_SCOPE.search(
                _without_parenthetical_reminder(_source_line(record, ability))
            )
        ]
        if not candidates:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        nodes = {
            node.node_id: node
            for face in compiled.faces
            for node in face.nodes
        }
        card_matches = sum(
            node is not None
            and node.exact
            and _contains_fixed_public_characteristic_effect(node.to_dict())
            for ability in candidates
            for node in (nodes.get(str(ability.get("ability_id") or "")),)
        )
        if not card_matches:
            continue
        matched_abilities += card_matches
        matched_cards[oracle_id] = len(
            set(card.get("minimum_known_blocker_set", [])) - member_ids
        )
        if compiled.status == "exact":
            complete_cards.add(oracle_id)
    reaches_floor = (
        len(complete_cards) >= int(coverage["minimum_complete_card_gain"])
        or matched_abilities >= int(coverage["minimum_exact_ability_gain"])
        or matched_abilities
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=matched_abilities,
        residual_reduction=matched_abilities,
        reaches_floor=reaches_floor,
    )


_PUBLIC_QUERY_EFFECT_AMOUNT_LINE = re.compile(
    r"(?:\b(?:gain|gains|lose|loses) (?:life equal to|"
    r"(?:[1-9]\d*|one|two|three|four|five) life for each)|"
    r"\bdeals (?:damage .* equal to the number of|"
    r"(?:[1-9]\d*|one|two|three|four|five) damage .* for each)|"
    r"\bDraw (?:a card for each|cards equal to the number of)|"
    r"\bCreate X .+ tokens?, where X is the number of)",
    re.IGNORECASE,
)
_PUBLIC_QUERY_CHARACTERISTIC_LINE = re.compile(
    r"\bgets [+-](?:X|\d+)/[+-](?:X|\d+).*"
    r"(?:where X is|for each)",
    re.IGNORECASE,
)


def _contains_public_query_effect_amount(value: Any) -> bool:
    if isinstance(value, Mapping):
        if value.get("kind") == "public_query_effect_amount":
            return True
        return any(
            _contains_public_query_effect_amount(child)
            for child in value.values()
        )
    if isinstance(value, (list, tuple)):
        return any(
            _contains_public_query_effect_amount(child) for child in value
        )
    return False


def _public_query_effect_amount_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure standalone query-derived amounts through existing effect owners."""

    registry = load_default_capability_registry()
    matched_abilities = 0
    matched_residuals = 0
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        candidates = [
            ability
            for ability in card.get("abilities", [])
            if ability.get("status") != "exact"
            and _PUBLIC_QUERY_EFFECT_AMOUNT_LINE.search(
                _without_parenthetical_reminder(_source_line(record, ability))
            )
        ]
        if not candidates:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        nodes = {
            (face.face_id, node.node_id): node
            for face in compiled.faces
            for node in face.nodes
        }
        matched_ids = {
            (
                str(ability.get("face_id") or "front"),
                str(ability.get("ability_id") or ""),
            )
            for ability in candidates
            if (
                (
                    node := nodes.get(
                        (
                            str(ability.get("face_id") or "front"),
                            str(ability.get("ability_id") or ""),
                        )
                    )
                )
                is not None
                and node.exact
                and _contains_public_query_effect_amount(node.to_dict())
            )
        }
        if not matched_ids:
            continue
        matched_abilities += len(matched_ids)
        matched_residuals += sum(
            len(ability.get("residuals", ()))
            for ability in candidates
            if (
                str(ability.get("face_id") or "front"),
                str(ability.get("ability_id") or ""),
            )
            in matched_ids
        )
        remaining = sum(
            ability.get("status") != "exact"
            and (
                str(ability.get("face_id") or "front"),
                str(ability.get("ability_id") or ""),
            )
            not in matched_ids
            for ability in card.get("abilities", [])
        )
        matched_cards[oracle_id] = remaining
        if compiled.status == "exact":
            complete_cards.add(oracle_id)
    reaches_floor = (
        len(complete_cards) >= int(coverage["minimum_complete_card_gain"])
        or matched_abilities >= int(coverage["minimum_exact_ability_gain"])
        or matched_residuals
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=matched_abilities,
        residual_reduction=matched_residuals,
        reaches_floor=reaches_floor,
    )


def _contains_public_query_characteristic_modifier(value: Any) -> bool:
    if isinstance(value, Mapping):
        if value.get("op") == "modify_stats_until_end_of_turn":
            return any(
                isinstance(value.get(field), Mapping)
                and value[field].get("kind") == "public_query_effect_amount"
                for field in ("power", "toughness")
            )
        return any(
            _contains_public_query_characteristic_modifier(child)
            for child in value.values()
        )
    return isinstance(value, (list, tuple)) and any(
        _contains_public_query_characteristic_modifier(child)
        for child in value
    )


def _public_query_characteristic_modifier_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure query-scaled layer-7c results through existing typed owners."""

    registry = load_default_capability_registry()
    matched_abilities = 0
    matched_residuals = 0
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        if not _PUBLIC_QUERY_CHARACTERISTIC_LINE.search(
            str(record.oracle_text or "")
        ):
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        previous = {
            (
                str(ability.get("face_id") or "front"),
                str(ability.get("ability_id") or ""),
            ): ability
            for ability in card.get("abilities", ())
        }
        matched_ids: set[tuple[str, str]] = set()
        for face in compiled.faces:
            for node in face.nodes:
                source_node_id = node.node_id
                if (
                    (face.face_id, source_node_id) not in previous
                    and source_node_id.endswith(":granted")
                ):
                    source_node_id = source_node_id.removesuffix(":granted")
                source_identity = (face.face_id, source_node_id)
                if (
                    node.exact
                    and previous.get(source_identity, {}).get("status")
                    != "exact"
                    and PUBLIC_QUERY_AMOUNT_CAPABILITY
                    in node.capability_dependencies
                    and "continuous.resolution.fixed_characteristics_until_end_of_turn"
                    in node.capability_dependencies
                    and (
                        _contains_public_query_characteristic_modifier(
                            node.effects
                        )
                        or _contains_public_query_characteristic_modifier(
                            node.target_schema
                        )
                    )
                ):
                    matched_ids.add(source_identity)
        if not matched_ids:
            continue
        matched_abilities += len(matched_ids)
        matched_residuals += sum(
            len(ability.get("residuals", ()))
            for ability in card.get("abilities", ())
            if (
                str(ability.get("face_id") or "front"),
                str(ability.get("ability_id") or ""),
            )
            in matched_ids
        )
        remaining = sum(
            ability.get("status") != "exact"
            and (
                str(ability.get("face_id") or "front"),
                str(ability.get("ability_id") or ""),
            )
            not in matched_ids
            for ability in card.get("abilities", ())
        )
        matched_cards[oracle_id] = remaining
        if compiled.status == "exact":
            complete_cards.add(oracle_id)
    reaches_floor = (
        len(complete_cards) >= int(coverage["minimum_complete_card_gain"])
        or matched_abilities >= int(coverage["minimum_exact_ability_gain"])
        or matched_residuals
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=matched_abilities,
        residual_reduction=matched_residuals,
        reaches_floor=reaches_floor,
    )


def _public_activation_condition_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure typed phase and public-query activation restrictions."""

    registry = load_default_capability_registry()
    new_kinds = {
        ActivationConditionKind.CONTROLLERS_UPKEEP,
        ActivationConditionKind.CONTROLLERS_TURN_BEFORE_ATTACKERS,
        ActivationConditionKind.PUBLIC_QUERY_COUNT,
    }
    new_capabilities = {
        ACTIVATION_PHASE_CONDITION_CAPABILITY,
        ACTIVATION_PUBLIC_QUERY_CAPABILITY,
    }
    matched_abilities = 0
    matched_residuals = 0
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        candidates = []
        for ability in card.get("abilities", []):
            if ability.get("status") == "exact":
                continue
            source_name = _source_face_context(record, ability)[0]
            parsed = parse_activated_abilities(
                card_name=source_name,
                oracle_text=_source_line(record, ability),
                keywords=record.keywords,
            )
            if any(
                condition.kind in new_kinds
                for activated in parsed
                for condition in activated.activation_conditions
            ):
                candidates.append(ability)
        if not candidates:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        nodes = {
            (face.face_id, node.node_id): node
            for face in compiled.faces
            for node in face.nodes
        }
        matched_ids = {
            (
                str(ability.get("face_id") or "front"),
                str(ability.get("ability_id") or ""),
            )
            for ability in candidates
            if (
                (
                    node := nodes.get(
                        (
                            str(ability.get("face_id") or "front"),
                            str(ability.get("ability_id") or ""),
                        )
                    )
                )
                is not None
                and node.exact
                and new_capabilities.intersection(node.capability_dependencies)
            )
        }
        if not matched_ids:
            continue
        matched_abilities += len(matched_ids)
        matched_residuals += sum(
            len(ability.get("residuals", ()))
            for ability in candidates
            if (
                str(ability.get("face_id") or "front"),
                str(ability.get("ability_id") or ""),
            )
            in matched_ids
        )
        remaining = sum(
            ability.get("status") != "exact"
            and (
                str(ability.get("face_id") or "front"),
                str(ability.get("ability_id") or ""),
            )
            not in matched_ids
            for ability in card.get("abilities", [])
        )
        matched_cards[oracle_id] = remaining
        if compiled.status == "exact":
            complete_cards.add(oracle_id)
    reaches_floor = (
        len(complete_cards) >= int(coverage["minimum_complete_card_gain"])
        or matched_abilities >= int(coverage["minimum_exact_ability_gain"])
        or matched_residuals
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=matched_abilities,
        residual_reduction=matched_residuals,
        reaches_floor=reaches_floor,
    )


def _complex_activation_mana_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure fixed hybrid, Phyrexian, and snow activation costs."""

    registry = load_default_capability_registry()
    capability = "activation.mana_cost.fixed_complex"
    matched_abilities = 0
    matched_residuals = 0
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    broad_complex_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        candidates = []
        for ability in card.get("abilities", []):
            if ability.get("status") == "exact":
                continue
            source_name = _source_face_context(record, ability)[0]
            parsed = parse_activated_abilities(
                card_name=source_name,
                oracle_text=_source_line(record, ability),
                keywords=record.keywords,
            )
            if any(value.complex_symbols for value in parsed):
                broad_complex_cards.add(oracle_id)
            represented = tuple(
                fixed_complex_activation_mana_cost(value)
                for value in parsed
            )
            if any(value.mana_cost_options for value in represented):
                candidates.append(ability)
        if not candidates:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        nodes = {
            (face.face_id, node.node_id): node
            for face in compiled.faces
            for node in face.nodes
        }
        matched_ids = {
            (
                str(ability.get("face_id") or "front"),
                str(ability.get("ability_id") or ""),
            )
            for ability in candidates
            if (
                (
                    node := nodes.get(
                        (
                            str(ability.get("face_id") or "front"),
                            str(ability.get("ability_id") or ""),
                        )
                    )
                )
                is not None
                and node.exact
                and capability in node.capability_dependencies
            )
        }
        if not matched_ids:
            continue
        matched_abilities += len(matched_ids)
        base_residuals = sum(
            len(ability.get("residuals", ()))
            for ability in card.get("abilities", [])
        )
        matched_residuals += max(
            0,
            base_residuals - len(compiled.material_residuals),
        )
        remaining = sum(
            ability.get("status") != "exact"
            and (
                str(ability.get("face_id") or "front"),
                str(ability.get("ability_id") or ""),
            )
            not in matched_ids
            for ability in card.get("abilities", [])
        )
        matched_cards[oracle_id] = remaining
        if compiled.status == "exact":
            complete_cards.add(oracle_id)
    reaches_floor = (
        len(complete_cards) >= int(coverage["minimum_complete_card_gain"])
        or matched_abilities >= int(coverage["minimum_exact_ability_gain"])
        or matched_residuals
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=matched_abilities,
        residual_reduction=matched_residuals,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": matched_abilities,
            "existing_exact_sibling_nodes": sum(
                ability.get("status") == "exact"
                for card in frontier.get("cards", [])
                if str(card.get("oracle_id") or "") in matched_cards
                for ability in card.get("abilities", [])
            ),
            "remaining_residual_sibling_nodes": sum(
                matched_cards.values()
            ),
            "trusted_program_transitions": len(complete_cards),
            "unresolved_program_transitions": (
                len(matched_cards) - len(complete_cards)
            ),
            "expected_oracle_residual_reduction": matched_residuals,
            "expected_card_program_residual_reduction": matched_residuals,
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": sum(
                count > 0 for count in matched_cards.values()
            ),
            "cards_excluded_by_unsupported_grammar": len(
                broad_complex_cards - set(matched_cards)
            ),
        },
    )


def _public_static_condition_closure_candidate(
    *,
    record: Any,
    ability: Mapping[str, Any],
) -> bool:
    source_name, _source_is_permanent, _attachment = _source_face_context(
        record, ability
    )
    line = _source_line(record, ability)
    represented = fixed_public_state_characteristics_handler(
        line,
        source_name=source_name,
    )
    if represented is None:
        return False
    condition = represented[1]["source_condition"]
    if condition["schema_version"] == 3:
        return True
    normalized = " ".join(line.casefold().split())
    return any(
        re.search(pattern, normalized) is not None
        for pattern in (
            r"you control (?:a|an) [a-z][a-z'-]* planeswalker",
            r"(?:a|an) [a-z][a-z'/-]* card is in your graveyard",
            r"there (?:are|is|'s) no cards? in your graveyard",
            r"two or more equipment are attached to it",
            r"any player controls (?:a|an) (?:black|blue|green|red|white) permanent",
            r"a creature has a [a-z0-9+/-]+ counter on it",
        )
    )


def _fixed_public_state_characteristic_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure exact promotions through the integrated conditional owner."""

    registry = load_default_capability_registry()
    matched_abilities = 0
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        candidates = []
        for ability in card.get("abilities", []):
            if ability.get("status") == "exact":
                continue
            source_name, _source_is_permanent, _attachment = (
                _source_face_context(record, ability)
            )
            represented = fixed_public_state_characteristics_handler(
                _source_line(record, ability),
                source_name=source_name,
            )
            if represented is not None and not (
                _public_static_condition_closure_candidate(
                    record=record,
                    ability=ability,
                )
            ):
                candidates.append(ability)
        if not candidates:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        nodes = {
            node.node_id: node
            for face in compiled.faces
            for node in face.nodes
        }
        card_matches = sum(
            node is not None
            and node.exact
            and node.template_id
            == "continuous-fixed-public-state-characteristics-v1"
            for ability in candidates
            for node in (nodes.get(str(ability.get("ability_id") or "")),)
        )
        if not card_matches:
            continue
        matched_abilities += card_matches
        matched_cards[oracle_id] = len(
            set(card.get("minimum_known_blocker_set", [])) - member_ids
        )
        if compiled.status == "exact":
            complete_cards.add(oracle_id)
    reaches_floor = (
        len(complete_cards) >= int(coverage["minimum_complete_card_gain"])
        or matched_abilities >= int(coverage["minimum_exact_ability_gain"])
        or matched_abilities
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=matched_abilities,
        residual_reduction=matched_abilities,
        reaches_floor=reaches_floor,
    )


def _public_static_condition_closure_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure schema-v3 public facts and cycle-safe query conditions."""

    registry = load_default_capability_registry()
    capability_id = "continuous.characteristics.fixed_public_state"
    broad_cards: set[str] = set()
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    exact_ability_gain = 0
    residual_reduction = 0
    existing_exact_siblings = 0
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        candidates = []
        for ability in card.get("abilities", ()):
            if ability.get("status") == "exact":
                continue
            if _public_static_condition_closure_candidate(
                record=record,
                ability=ability,
            ):
                candidates.append(ability)
        if not candidates:
            continue
        broad_cards.add(oracle_id)
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        nodes = {
            (face.face_id, node.node_id): node
            for face in compiled.faces
            for node in face.nodes
        }
        matched = tuple(
            ability
            for ability in candidates
            if (
                (
                    node := nodes.get(
                        (
                            str(ability.get("face_id") or "front"),
                            str(ability.get("ability_id") or ""),
                        )
                    )
                )
                is not None
                and node.exact
                and capability_id in node.capability_dependencies
            )
        )
        if not matched:
            continue
        previous_exact = int(card.get("exact_ability_count") or 0)
        current_exact = sum(
            int(node.exact)
            for face in compiled.faces
            for node in face.nodes
        )
        gain = max(0, current_exact - previous_exact)
        previous_residuals = sum(
            len(ability.get("residuals", ()))
            for ability in card.get("abilities", ())
        )
        reduced = max(
            0, previous_residuals - len(compiled.material_residuals)
        )
        if not (gain or reduced):
            continue
        matched_cards[oracle_id] = len(compiled.material_residuals)
        exact_ability_gain += gain
        residual_reduction += reduced
        existing_exact_siblings += previous_exact
        if card.get("oracle_ir_status") != "exact" and compiled.status == "exact":
            complete_cards.add(oracle_id)
    reaches_floor = bool(complete_cards) and (
        len(complete_cards) >= int(coverage["minimum_complete_card_gain"])
        or exact_ability_gain >= int(coverage["minimum_exact_ability_gain"])
        or residual_reduction
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=exact_ability_gain,
        residual_reduction=residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": len(matched_cards),
            "existing_exact_sibling_nodes": existing_exact_siblings,
            "remaining_residual_sibling_nodes": sum(matched_cards.values()),
            "trusted_program_transitions": len(complete_cards),
            "unresolved_program_transitions": (
                len(matched_cards) - len(complete_cards)
            ),
            "expected_oracle_residual_reduction": residual_reduction,
            "expected_card_program_residual_reduction": residual_reduction,
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": sum(
                count > 0 for count in matched_cards.values()
            ),
            "cards_excluded_by_unsupported_grammar": len(
                broad_cards - set(matched_cards)
            ),
        },
    )


def _public_intervening_if_trigger_candidate(
    *,
    record: Any,
    ability: Mapping[str, Any],
) -> bool:
    source_name, _source_is_permanent, _attachment = _source_face_context(
        record, ability
    )
    material = trigger_ability_word_material_line(
        _without_parenthetical_reminder(_source_line(record, ability))
    )
    match = re.fullmatch(
        r"(?P<prefix>.+?), if (?P<condition>[^,]+), (?P<body>.+)",
        material,
        re.IGNORECASE,
    )
    return bool(
        match is not None
        and fixed_public_state_condition(
            match.group("condition"),
            source_name=source_name,
        )
        is not None
    )


def _public_intervening_if_trigger_closure_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure closed public conditions composed with exact event bodies."""

    registry = load_default_capability_registry()
    capability_id = "trigger.condition.fixed_public_state"
    broad_cards: set[str] = set()
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    exact_ability_gain = 0
    residual_reduction = 0
    existing_exact_siblings = 0
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        candidates = tuple(
            ability
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
            and _public_intervening_if_trigger_candidate(
                record=record,
                ability=ability,
            )
        )
        if not candidates:
            continue
        broad_cards.add(oracle_id)
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        nodes = {
            (face.face_id, node.node_id): node
            for face in compiled.faces
            for node in face.nodes
        }
        matched = tuple(
            ability
            for ability in candidates
            if (
                (
                    node := nodes.get(
                        (
                            str(ability.get("face_id") or "front"),
                            str(ability.get("ability_id") or ""),
                        )
                    )
                )
                is not None
                and node.exact
                and capability_id in node.capability_dependencies
            )
        )
        if not matched:
            continue
        previous_exact = int(card.get("exact_ability_count") or 0)
        current_exact = sum(
            int(node.exact)
            for face in compiled.faces
            for node in face.nodes
        )
        gain = max(0, current_exact - previous_exact)
        previous_residuals = sum(
            len(ability.get("residuals", ()))
            for ability in card.get("abilities", ())
        )
        reduced = max(
            0, previous_residuals - len(compiled.material_residuals)
        )
        if not (gain or reduced):
            continue
        matched_cards[oracle_id] = len(compiled.material_residuals)
        exact_ability_gain += gain
        residual_reduction += reduced
        existing_exact_siblings += previous_exact
        if card.get("oracle_ir_status") != "exact" and compiled.status == "exact":
            complete_cards.add(oracle_id)
    reaches_floor = bool(complete_cards) and (
        len(complete_cards) >= int(coverage["minimum_complete_card_gain"])
        or exact_ability_gain >= int(coverage["minimum_exact_ability_gain"])
        or residual_reduction
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=exact_ability_gain,
        residual_reduction=residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": len(matched_cards),
            "existing_exact_sibling_nodes": existing_exact_siblings,
            "remaining_residual_sibling_nodes": sum(matched_cards.values()),
            "trusted_program_transitions": len(complete_cards),
            "unresolved_program_transitions": (
                len(matched_cards) - len(complete_cards)
            ),
            "expected_oracle_residual_reduction": residual_reduction,
            "expected_card_program_residual_reduction": residual_reduction,
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": sum(
                count > 0 for count in matched_cards.values()
            ),
            "cards_excluded_by_unsupported_grammar": max(
                0,
                len(broad_cards) - len(matched_cards),
            ),
        },
    )


def _fixed_static_declaration_composition_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure exact static declaration composition after integration."""

    registry = load_default_capability_registry()
    template_ids = {
        "continuous-attached-characteristics-declaration-grant-v1",
        "continuous-attached-declaration-grant-v1",
        "continuous-fixed-query-declaration-grant-v1",
        "continuous-fixed-query-keywords-declaration-grant-v1",
        "intrinsic-compound-declaration-fragments-v1",
    }
    matched_abilities = 0
    matched_residuals = 0
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        candidates = []
        for ability in card.get("abilities", []):
            if ability.get("status") == "exact":
                continue
            source_name, _source_is_permanent, _attachment = (
                _source_face_context(record, ability)
            )
            line = _source_line(record, ability)
            if (
                fixed_static_declaration_grant_handler(
                    line,
                    source_name=source_name,
                )
                is not None
                or len(
                    fixed_declaration_fragment_sequence(
                        line,
                        card_name=source_name,
                    )
                )
                > 1
            ):
                candidates.append(ability)
        if not candidates:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        nodes = {
            node.node_id: node
            for face in compiled.faces
            for node in face.nodes
        }
        matched = tuple(
            ability
            for ability in candidates
            if (
                (node := nodes.get(str(ability.get("ability_id") or "")))
                is not None
                and node.exact
                and node.template_id in template_ids
            )
        )
        if not matched:
            continue
        matched_abilities += len(matched)
        matched_residuals += sum(
            len(ability.get("residuals", ())) for ability in matched
        )
        matched_cards[oracle_id] = len(
            set(card.get("minimum_known_blocker_set", [])) - member_ids
        )
        if card.get("oracle_ir_status") != "exact" and compiled.status == "exact":
            complete_cards.add(oracle_id)
    reaches_floor = (
        len(complete_cards) >= int(coverage["minimum_complete_card_gain"])
        or matched_abilities >= int(coverage["minimum_exact_ability_gain"])
        or matched_residuals
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=matched_abilities,
        residual_reduction=matched_residuals,
        reaches_floor=reaches_floor,
    )


def _is_fixed_targeted_return_candidate(text: str) -> bool:
    normalized = " ".join(text.casefold().split())
    return "return " in normalized and "target " in normalized and bool(
        re.search(
            r"to (?:its|their) owner['’]s hand\b",
            normalized,
        )
        or re.search(
            r"card from your graveyard to your hand\b",
            normalized,
        )
    )


def _fixed_targeted_return_closure_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure integrated expanded target predicates on existing return owners."""

    registry = load_default_capability_registry()
    return_capabilities = {
        "card.return.own_graveyard_to_owner_hand",
        "permanent.return.owner_hand",
    }
    matched_abilities = 0
    matched_residuals = 0
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        candidates = tuple(
            ability
            for ability in card.get("abilities", [])
            if ability.get("status") != "exact"
            and _is_fixed_targeted_return_candidate(
                _source_line(record, ability)
            )
        )
        if not candidates:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        nodes = {
            node.node_id: node
            for face in compiled.faces
            for node in face.nodes
        }
        matched = tuple(
            ability
            for ability in candidates
            if (
                (node := nodes.get(str(ability.get("ability_id") or "")))
                is not None
                and node.exact
                and return_capabilities.intersection(
                    node.capability_dependencies
                )
            )
        )
        if not matched:
            continue
        matched_abilities += len(matched)
        matched_residuals += sum(
            len(ability.get("residuals", ())) for ability in matched
        )
        matched_cards[oracle_id] = len(
            set(card.get("minimum_known_blocker_set", [])) - member_ids
        )
        if card.get("oracle_ir_status") != "exact" and compiled.status == "exact":
            complete_cards.add(oracle_id)
    reaches_floor = (
        len(complete_cards) >= int(coverage["minimum_complete_card_gain"])
        or matched_abilities >= int(coverage["minimum_exact_ability_gain"])
        or matched_residuals
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=matched_abilities,
        residual_reduction=matched_residuals,
        reaches_floor=reaches_floor,
    )


def _is_fixed_owner_zone_move_candidate(text: str) -> bool:
    normalized = " ".join(text.casefold().split())
    return bool(
        re.search(r"\b(?:put|return|returns|shuffle)\b", normalized)
        and re.search(r"\bowner['’]s\b", normalized)
    )


def _fixed_owner_zone_move_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure exact owner-destination moves through existing runtime owners."""

    registry = load_default_capability_registry()
    exact_ability_gain = 0
    expected_residual_reduction = 0
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        blockers = {
            str(value) for value in card.get("minimum_known_blocker_set", ())
        }
        source_candidate = any(
            ability.get("status") != "exact"
            and _is_fixed_owner_zone_move_candidate(_source_line(record, ability))
            for ability in card.get("abilities", ())
        )
        if not (
            source_candidate
            or blockers.intersection(_FIXED_OWNER_ZONE_MOVE_FAMILIES)
        ):
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        represented = sum(
            node.exact
            and FIXED_OWNER_ZONE_MOVE_CAPABILITY
            in node.capability_dependencies
            for face in compiled.faces
            for node in face.nodes
        )
        previous_exact = int(card.get("exact_ability_count") or 0)
        current_exact = sum(
            int(node.exact)
            for face in compiled.faces
            for node in face.nodes
        )
        ability_gain = max(0, current_exact - previous_exact)
        previous_residuals = sum(
            len(ability.get("residuals", ()))
            for ability in card.get("abilities", ())
        )
        residual_reduction = max(
            0,
            previous_residuals - len(compiled.material_residuals),
        )
        if not represented or not (ability_gain or residual_reduction):
            continue
        matched_cards[oracle_id] = len(
            blockers - member_ids
        )
        exact_ability_gain += ability_gain
        expected_residual_reduction += residual_reduction
        if card.get("oracle_ir_status") != "exact" and compiled.status == "exact":
            complete_cards.add(oracle_id)
    reaches_floor = (
        len(complete_cards) >= int(coverage["minimum_complete_card_gain"])
        or exact_ability_gain >= int(coverage["minimum_exact_ability_gain"])
        or expected_residual_reduction
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=exact_ability_gain,
        residual_reduction=expected_residual_reduction,
        reaches_floor=reaches_floor,
    )


def _is_public_object_movement_candidate(text: str) -> bool:
    normalized = " ".join(text.casefold().split())
    return bool(
        (
            " from your hand onto the battlefield" in normalized
            and "put " in normalized
        )
        or re.search(
            r"\b(?:return|put|exile)\b.*\b(?:all|each)\b",
            normalized,
        )
        or (
            "target player's graveyard" in normalized
            and "exile" in normalized
        )
        or re.search(
            r"\b(?:tap|untap)\b.*\b(?:all|each)\b",
            normalized,
        )
    )


def _public_object_movement_closure_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure exact fixed public movement through the shared object owners."""

    registry = load_default_capability_registry()
    capability_ids = {
        "permanent.tap_state.fixed_set",
        "zone.move.fixed_private_hand_choice",
        "zone.move.fixed_public_set",
    }
    broad_cards: set[str] = set()
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    exact_ability_gain = 0
    residual_reduction = 0
    existing_exact_siblings = 0
    for card in frontier.get("cards", ()):
        if card.get("oracle_ir_status") == "exact":
            continue
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        if not _is_public_object_movement_candidate(
            str(record.oracle_text or "")
        ):
            continue
        broad_cards.add(oracle_id)
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        previous = {
            (
                str(ability.get("face_id") or "front"),
                str(ability.get("ability_id") or ""),
            ): ability
            for ability in card.get("abilities", ())
        }
        represented = tuple(
            node
            for face in compiled.faces
            for node in face.nodes
            if node.exact
            and previous.get((face.face_id, node.node_id), {}).get("status")
            != "exact"
            and capability_ids.intersection(node.capability_dependencies)
        )
        if not represented:
            continue
        previous_exact = int(card.get("exact_ability_count") or 0)
        current_exact = sum(
            int(node.exact)
            for face in compiled.faces
            for node in face.nodes
        )
        gain = max(0, current_exact - previous_exact)
        previous_residuals = sum(
            len(ability.get("residuals", ()))
            for ability in card.get("abilities", ())
        )
        reduced = max(
            0,
            previous_residuals - len(compiled.material_residuals),
        )
        if not (gain or reduced):
            continue
        remaining = sum(
            not node.exact
            for face in compiled.faces
            for node in face.nodes
        )
        matched_cards[oracle_id] = remaining
        exact_ability_gain += gain
        residual_reduction += reduced
        existing_exact_siblings += previous_exact
        if compiled.status == "exact":
            complete_cards.add(oracle_id)
    reaches_floor = bool(matched_cards) and (
        len(complete_cards) >= int(coverage["minimum_complete_card_gain"])
        or exact_ability_gain >= int(coverage["minimum_exact_ability_gain"])
        or residual_reduction
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=exact_ability_gain,
        residual_reduction=residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": exact_ability_gain,
            "existing_exact_sibling_nodes": existing_exact_siblings,
            "remaining_residual_sibling_nodes": sum(
                matched_cards.values()
            ),
            "trusted_program_transitions": len(complete_cards),
            "unresolved_program_transitions": (
                len(matched_cards) - len(complete_cards)
            ),
            "expected_oracle_residual_reduction": residual_reduction,
            "expected_card_program_residual_reduction": residual_reduction,
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": sum(
                count > 0 for count in matched_cards.values()
            ),
            "cards_excluded_by_unsupported_grammar": len(
                broad_cards - set(matched_cards)
            ),
        },
    )


def _shared_public_battlefield_query_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure one shared public-set query across its typed consumers."""

    registry = load_default_capability_registry()
    template_ids = {
        "continuous-fixed-public-state-characteristics-v1",
        "continuous-fixed-query-anthem-v2",
        "continuous-fixed-query-characteristic-grant-v1",
        "continuous-fixed-query-granted-ability-v1",
        "continuous-fixed-query-keyword-grant-v2",
        "modify-controlled-fixed-characteristics-eot-v2",
        "modify-public-creature-set-fixed-characteristics-eot-v1",
        "untap-step-additional-other-player-fixed-query-v1",
        "untap-step-prohibit-fixed-query-v1",
    }
    matched_abilities = 0
    matched_residuals = 0
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        candidates = []
        for ability in card.get("abilities", []):
            if ability.get("status") == "exact":
                continue
            source = _source_line(record, ability)
            source_name, _source_is_permanent, _attachment = (
                _source_face_context(record, ability)
            )
            represented = (
                fixed_query_characteristic_grant_handler(source)
                or fixed_power_toughness_anthem_handler(source)
                or fixed_query_keyword_grant_handler(source)
                or fixed_public_characteristic_set_effect_template(source)
                or static_untap_step_handler(
                    source,
                    source_name=source_name,
                )
                or fixed_query_quoted_ability_text(source)
                or fixed_public_state_characteristics_handler(
                    source,
                    source_name=source_name,
                )
            )
            if represented is not None:
                candidates.append(ability)
        if not candidates:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        nodes = {
            (face.face_id, node.node_id): node
            for face in compiled.faces
            for node in face.nodes
        }
        matched = tuple(
            ability
            for ability in candidates
            if (
                (
                    node := nodes.get(
                        (
                            str(ability.get("face_id") or "front"),
                            str(ability.get("ability_id") or ""),
                        )
                    )
                )
                is not None
                and node.exact
                and node.template_id in template_ids
            )
        )
        if not matched:
            continue
        matched_abilities += len(matched)
        matched_residuals += sum(
            len(ability.get("residuals", ())) for ability in matched
        )
        matched_cards[oracle_id] = len(compiled.material_residuals)
        if card.get("oracle_ir_status") != "exact" and compiled.status == "exact":
            complete_cards.add(oracle_id)
    reaches_floor = (
        len(complete_cards) >= int(coverage["minimum_complete_card_gain"])
        or matched_abilities >= int(coverage["minimum_exact_ability_gain"])
        or matched_residuals
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=matched_abilities,
        residual_reduction=matched_residuals,
        reaches_floor=reaches_floor,
    )


def _typed_public_state_characteristic_query_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure one shared public-state/query characteristic boundary."""

    registry = load_default_capability_registry()
    matched_abilities = 0
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        candidates = [
            ability
            for ability in card.get("abilities", [])
            if ability.get("status") != "exact"
            and _matches_probe(
                probe_id,
                _source_line(record, ability),
                card_record=record,
                ability=ability,
            )
        ]
        if not candidates:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        nodes = {
            node.node_id: node
            for face in compiled.faces
            for node in face.nodes
        }
        card_matches = sum(
            node is not None
            and node.exact
            and node.template_id
            in {
                "continuous-fixed-public-state-characteristics-v1",
                "continuous-fixed-query-anthem-v2",
                "continuous-fixed-query-characteristic-grant-v1",
                "continuous-fixed-query-keyword-grant-v2",
            }
            for ability in candidates
            for node in (nodes.get(str(ability.get("ability_id") or "")),)
        )
        if not card_matches:
            continue
        matched_abilities += card_matches
        matched_cards[oracle_id] = len(
            set(card.get("minimum_known_blocker_set", [])) - member_ids
        )
        if compiled.status == "exact":
            complete_cards.add(oracle_id)
    reaches_floor = (
        len(complete_cards) >= int(coverage["minimum_complete_card_gain"])
        or matched_abilities >= int(coverage["minimum_exact_ability_gain"])
        or matched_abilities
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=matched_abilities,
        residual_reduction=matched_abilities,
        reaches_floor=reaches_floor,
    )


def _typed_query_self_characteristic_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure exact promotions through the typed layer-5 query owner."""

    registry = load_default_capability_registry()
    matched_abilities = 0
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(
                f"Cohort measurement lacks pinned card {oracle_id}"
            )
        candidates = []
        for ability in card.get("abilities", []):
            if ability.get("status") == "exact":
                continue
            source_name, _source_is_permanent, _attachment = (
                _source_face_context(record, ability)
            )
            if _matches_query_self_characteristic_probe(
                probe_id,
                _source_line(record, ability),
                source_name=source_name,
            ):
                candidates.append(ability)
        if not candidates:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        nodes = {
            node.node_id: node
            for face in compiled.faces
            for node in face.nodes
        }
        expected_template_id = (
            "continuous-query-power-toughness-definition-v1"
            if probe_id == _PROBE_QUERY_POWER_TOUGHNESS_DEFINITION
            else "continuous-self-query-characteristics-v1"
        )
        card_matches = sum(
            node is not None
            and node.exact
            and node.template_id == expected_template_id
            for ability in candidates
            for node in (nodes.get(str(ability.get("ability_id") or "")),)
        )
        if not card_matches:
            continue
        matched_abilities += card_matches
        matched_cards[oracle_id] = len(
            set(card.get("minimum_known_blocker_set", [])) - member_ids
        )
        if compiled.status == "exact":
            complete_cards.add(oracle_id)
    reaches_floor = (
        len(complete_cards) >= int(coverage["minimum_complete_card_gain"])
        or matched_abilities >= int(coverage["minimum_exact_ability_gain"])
        or matched_abilities
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=matched_abilities,
        residual_reduction=matched_abilities,
        reaches_floor=reaches_floor,
    )


@cohort_compilation_snapshot()
def build_work_selection_cohort_measurements(
    *,
    frontier: Mapping[str, Any],
    bundle_policies: Sequence[Mapping[str, Any]],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprints: Mapping[str, str],
    transition_measurements: Sequence[Mapping[str, Any]] = (),
    database: Any | None = None,
) -> dict[str, Any]:
    measurements = [
        _measurement(
            frontier=frontier,
            bundle=bundle,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprints[str(bundle["bundle_id"])],
            database=database,
        )
        for bundle in bundle_policies
        if bundle.get("measurement_probe_id") is not None
    ]
    snapshot = frontier.get("card_data_snapshot")
    oracle_source = (
        str(snapshot.get("oracle_source_sha256") or "")
        if isinstance(snapshot, Mapping)
        else ""
    )
    payload = {
        "schema_version": COHORT_MEASUREMENT_SCHEMA_VERSION,
        "algorithm_version": COHORT_MEASUREMENT_ALGORITHM_VERSION,
        "frontier_fingerprint": str(frontier.get("fingerprint") or ""),
        "oracle_source_sha256": oracle_source,
        "measurements": measurements,
        "transition_measurements": [
            dict(value) for value in transition_measurements
        ],
    }
    payload["fingerprint"] = stable_hash(payload)
    return payload


__all__ = ["build_work_selection_cohort_measurements"]
