//! Lower source-bound continuous characteristic abilities into `np_card_program::artifacts::*`.
//!
//! Covers anthems, fixed-query keyword/protection/ability grants, public-query and
//! recipient-quantity anthems, public-state conditional modifiers and `EquipGrant`
//! (e.g. `Puresteel Paladin`), attached fixed/quantified/form/color/type/ability/protection
//! modifiers, soulbond paired grants, printed protection, color- and quality-qualified
//! hexproof, Changeling all-creature-types CDAs, CR 711 `leveler-bands-v1`, self-query
//! characteristic modifiers, chosen-color anthems/grants, and unlimited hand size.

use serde_json::Value;

use super::context::{
    LoweringContext, LoweringError, LoweringResult, allow_keys, card_type_from_name, exact_bool,
    exact_nonempty_str, exact_str, exact_str_list, exact_u32, exact_u64, is_version_one,
    keyword_from_name, mana_color_from_symbol,
};
use super::input::{AbilityIR, parse_type_line};

use np_card_program::artifacts::token::predefined_token_by_profile;
use np_card_program::artifacts::{
    AbilityKind, CardType, ManaColor, TokenCreationReplacementRule,
    TokenReplacementController, TokenReplacementEffect, TokenReplacementFilter,
    TokenReplacementQuantity, TokenReplacementSpec,
};

pub(super) mod common {
    pub use np_lower_continuous_effects::common::*;

    pub fn is_attached_source(
        ctx: &super::super::context::LoweringContext<'_>,
    ) -> super::super::context::LoweringResult<bool> {
        np_lower_continuous_effects::common::is_attached_source(
            ctx,
            &super::super::bestow_granted::is_attached_or_bestow_source,
        )
    }
}
pub(crate) mod public_state_color {
    pub use np_lower_continuous_effects::public_state_color::*;

    pub fn lower(
        ctx: &super::super::context::LoweringContext<'_>,
        parent: &super::super::input::AbilityIR,
        handler: &serde_json::Value,
    ) -> super::super::context::LoweringResult<np_card_program::artifacts::AbilityKind> {
        np_lower_continuous_effects::public_state_color::lower(
            ctx,
            parent,
            handler,
            &super::super::heading_face_oracle_text,
        )
    }

    pub fn bind_activation(
        ctx: &super::super::context::LoweringContext<'_>,
        child: &super::super::input::AbilityIR,
        activation: &mut np_card_program::artifacts::ActivationSpec,
    ) -> super::super::context::LoweringResult<()> {
        np_lower_continuous_effects::public_state_color::bind_activation(
            ctx,
            child,
            activation,
            &super::super::heading_face_oracle_text,
        )
    }
}
pub(super) mod query {
    pub use np_lower_continuous_effects::query::*;

    #[allow(clippy::too_many_arguments)]
    pub fn lower_fixed_query_modifier_with_decl(
        ctx: &super::super::context::LoweringContext<'_>,
        ability: &super::super::input::AbilityIR,
        condition: &serde_json::Value,
        power: i32,
        toughness: i32,
        keywords: Vec<np_card_program::artifacts::Keyword>,
        protection: Vec<np_card_program::artifacts::protection::ProtectionQuality>,
        granted_abilities: Vec<np_card_program::artifacts::GrantedAbility>,
        declaration_rules: Vec<np_card_program::combat_spec::declaration::DeclarationRestriction>,
        recipient_kind: super::common::RecipientKind,
        allow_token: bool,
        extra_condition: Option<np_card_program::artifacts::quantity::PublicCondition>,
    ) -> super::super::context::LoweringResult<np_card_program::artifacts::AbilityKind> {
        np_lower_continuous_effects::query::lower_fixed_query_modifier_with_decl(
            ctx,
            ability,
            condition,
            power,
            toughness,
            keywords,
            protection,
            granted_abilities,
            declaration_rules,
            recipient_kind,
            allow_token,
            extra_condition,
            &super::super::bestow_granted::is_attached_or_bestow_source,
        )
    }

    #[allow(clippy::too_many_arguments)]
    pub fn lower_fixed_query_modifier(
        ctx: &super::super::context::LoweringContext<'_>,
        ability: &super::super::input::AbilityIR,
        condition: &serde_json::Value,
        power: i32,
        toughness: i32,
        keywords: Vec<np_card_program::artifacts::Keyword>,
        protection: Vec<np_card_program::artifacts::protection::ProtectionQuality>,
        granted_abilities: Vec<np_card_program::artifacts::GrantedAbility>,
        recipient_kind: super::common::RecipientKind,
        allow_token: bool,
        extra_condition: Option<np_card_program::artifacts::quantity::PublicCondition>,
    ) -> super::super::context::LoweringResult<np_card_program::artifacts::AbilityKind> {
        np_lower_continuous_effects::query::lower_fixed_query_modifier(
            ctx,
            ability,
            condition,
            power,
            toughness,
            keywords,
            protection,
            granted_abilities,
            recipient_kind,
            allow_token,
            extra_condition,
            &super::super::bestow_granted::is_attached_or_bestow_source,
        )
    }
}
pub(crate) mod grants {
    pub use np_lower_continuous_effects::grants::*;

    pub fn lower_granted_ability_fragment(
        fragment: &serde_json::Value,
    ) -> super::super::context::LoweringResult<np_card_program::artifacts::GrantedAbility> {
        np_lower_continuous_effects::grants::lower_granted_ability_fragment(
            fragment,
            &super::super::bestow_granted::lower_granted_activated_fragment,
            &super::super::bestow_granted::lower_granted_triggered_fragment,
        )
    }

    pub mod enchanted_equipment {
        pub use np_lower_continuous_effects::grants::enchanted_equipment::*;

        pub fn lower(
            ctx: &super::super::super::context::LoweringContext<'_>,
            ability: &super::super::super::input::AbilityIR,
        ) -> super::super::super::context::LoweringResult<Option<np_card_program::artifacts::AbilityKind>> {
            np_lower_continuous_effects::grants::enchanted_equipment::lower(
                ctx,
                ability,
                &super::super::lower_continuous,
            )
        }

        pub fn is_bound_child(
            ctx: &super::super::super::context::LoweringContext<'_>,
            child: &super::super::super::input::AbilityIR,
        ) -> bool {
            np_lower_continuous_effects::grants::enchanted_equipment::is_bound_child(
                ctx,
                child,
                &super::super::lower_continuous,
            )
        }
    }
}
pub mod attachment {
    pub use np_lower_continuous_effects::attachment::*;

    pub fn lower_attached_grants(
        add_abilities: &serde_json::Value,
        add_ability_fragments: &serde_json::Value,
        schema_version: u16,
    ) -> super::super::context::LoweringResult<(
        Vec<np_card_program::artifacts::Keyword>,
        Vec<np_card_program::artifacts::protection::ProtectionQuality>,
        Vec<np_card_program::artifacts::GrantedAbility>,
    )> {
        np_lower_continuous_effects::attachment::lower_attached_grants(
            add_abilities,
            add_ability_fragments,
            schema_version,
            &super::declarations::is_fragment_marker_label,
            &super::super::bestow_granted::lower_granted_activated_fragment,
            &super::super::bestow_granted::lower_granted_triggered_fragment,
        )
    }

    pub fn parse_form_changes_and_grants(
        map: &serde_json::Map<String, serde_json::Value>,
        schema_version: u16,
    ) -> super::super::context::LoweringResult<(
        i32,
        i32,
        Vec<np_card_program::artifacts::Keyword>,
        Vec<np_card_program::artifacts::protection::ProtectionQuality>,
        Vec<np_card_program::artifacts::GrantedAbility>,
        Vec<np_card_program::artifacts::continuous::AttachedFormChange>,
    )> {
        np_lower_continuous_effects::attachment::parse_form_changes_and_grants(
            map,
            schema_version,
            &super::declarations::is_fragment_marker_label,
            &super::super::bestow_granted::lower_granted_activated_fragment,
            &super::super::bestow_granted::lower_granted_triggered_fragment,
        )
    }

    pub fn lower_attached_untap_pair(
        ctx: &super::super::context::LoweringContext<'_>,
        ability: &super::super::input::AbilityIR,
    ) -> super::super::context::LoweringResult<(
        np_card_program::artifacts::AbilityKind,
        np_card_program::artifacts::AbilityKind,
    )> {
        np_lower_continuous_effects::attachment::lower_attached_untap_pair(
            ctx,
            ability,
            &super::super::bestow_granted::is_attached_or_bestow_source,
            &super::lower_continuous,
        )
    }

    pub fn lower_type_replacement_grant(
        ctx: &super::super::context::LoweringContext<'_>,
        ability: &super::super::input::AbilityIR,
        handler: &serde_json::Value,
    ) -> super::super::context::LoweringResult<np_card_program::artifacts::AbilityKind> {
        np_lower_continuous_effects::attachment::lower_type_replacement_grant(
            ctx,
            ability,
            handler,
            &super::super::bestow_granted::is_attached_or_bestow_source,
        )
    }

    #[allow(clippy::too_many_arguments)]
    pub fn lower_attached_like(
        ctx: &super::super::context::LoweringContext<'_>,
        ability: &super::super::input::AbilityIR,
        handler: &serde_json::Map<String, serde_json::Value>,
        expected_relation: &str,
        required_caps: &[&str],
        is_soulbond: bool,
        allow_quantity: bool,
        allow_form: bool,
        allow_protection: bool,
    ) -> super::super::context::LoweringResult<np_card_program::artifacts::AbilityKind> {
        np_lower_continuous_effects::attachment::lower_attached_like(
            ctx,
            ability,
            handler,
            expected_relation,
            required_caps,
            is_soulbond,
            allow_quantity,
            allow_form,
            allow_protection,
            &super::super::bestow_granted::is_attached_or_bestow_source,
            &super::declarations::extract_declaration_restriction_fragments,
            &super::declarations::is_fragment_marker_label,
            &super::super::bestow_granted::lower_granted_activated_fragment,
            &super::super::bestow_granted::lower_granted_triggered_fragment,
        )
    }

    pub fn lower_qualified_attached(
        ctx: &super::super::context::LoweringContext<'_>,
        ability: &super::super::input::AbilityIR,
        handler: &serde_json::Value,
    ) -> super::super::context::LoweringResult<np_card_program::artifacts::AbilityKind> {
        np_lower_continuous_effects::attachment::lower_qualified_attached(
            ctx,
            ability,
            handler,
            &super::super::bestow_granted::is_attached_or_bestow_source,
            &super::declarations::is_fragment_marker_label,
            &super::super::bestow_granted::lower_granted_activated_fragment,
            &super::super::bestow_granted::lower_granted_triggered_fragment,
        )
    }

    pub fn lower_paired_attached_conditional(
        ctx: &super::super::context::LoweringContext<'_>,
        ability: &super::super::input::AbilityIR,
    ) -> super::super::context::LoweringResult<np_card_program::artifacts::AbilityKind> {
        np_lower_continuous_effects::attachment::lower_paired_attached_conditional(
            ctx,
            ability,
            &super::super::bestow_granted::is_attached_or_bestow_source,
            &|ctx, ab, h| super::conditionals::lower_conditional(ctx, ab, h, &super::CONTINUOUS_HOOKS),
            &super::declarations::extract_declaration_restriction_fragments,
            &super::declarations::is_fragment_marker_label,
            &super::super::bestow_granted::lower_granted_activated_fragment,
            &super::super::bestow_granted::lower_granted_triggered_fragment,
        )
    }

    pub fn lower_paired_attached_declaration(
        ctx: &super::super::context::LoweringContext<'_>,
        ability: &super::super::input::AbilityIR,
    ) -> super::super::context::LoweringResult<np_card_program::artifacts::AbilityKind> {
        np_lower_continuous_effects::attachment::lower_paired_attached_declaration(
            ctx,
            ability,
            &super::super::bestow_granted::is_attached_or_bestow_source,
            &super::declarations::lower_decl_restriction_rules_and_condition,
            &super::declarations::extract_declaration_restriction_fragments,
            &super::declarations::is_fragment_marker_label,
            &super::super::bestow_granted::lower_granted_activated_fragment,
            &super::super::bestow_granted::lower_granted_triggered_fragment,
        )
    }

    pub fn lower_attached_control(
        ctx: &super::super::context::LoweringContext<'_>,
        ability: &super::super::input::AbilityIR,
        handler: &serde_json::Value,
    ) -> super::super::context::LoweringResult<np_card_program::artifacts::AbilityKind> {
        np_lower_continuous_effects::attachment::lower_attached_control(
            ctx,
            ability,
            handler,
            &super::super::bestow_granted::is_attached_or_bestow_source,
        )
    }
}
pub use np_lower_continuous_effects::conditional_flash;
pub(crate) mod land_type {
    pub use np_lower_continuous_effects::land_type::*;

    pub fn lower_basic_land_type_setting(
        ctx: &super::super::context::LoweringContext<'_>,
        ability: &super::super::input::AbilityIR,
        handler: &serde_json::Value,
    ) -> super::super::context::LoweringResult<np_card_program::artifacts::AbilityKind> {
        np_lower_continuous_effects::land_type::lower_basic_land_type_setting(
            ctx,
            ability,
            handler,
            &super::super::bestow_granted::is_attached_or_bestow_source,
        )
    }
}
pub(crate) mod static_effects {
    pub use np_lower_continuous_effects::static_effects::*;

    pub fn lower_aura_count_setting(
        ctx: &super::super::context::LoweringContext<'_>,
        ability: &super::super::input::AbilityIR,
        handler: &serde_json::Value,
    ) -> super::super::context::LoweringResult<np_card_program::artifacts::AbilityKind> {
        np_lower_continuous_effects::static_effects::lower_aura_count_setting(
            ctx,
            ability,
            handler,
            &super::super::bestow_granted::is_attached_or_bestow_source,
            &super::declarations::is_fragment_marker_label,
            &super::super::bestow_granted::lower_granted_activated_fragment,
            &super::super::bestow_granted::lower_granted_triggered_fragment,
        )
    }

    pub fn lower_fixed_setting(
        ctx: &super::super::context::LoweringContext<'_>,
        ability: &super::super::input::AbilityIR,
        handler: &serde_json::Value,
        is_v2: bool,
    ) -> super::super::context::LoweringResult<np_card_program::artifacts::AbilityKind> {
        np_lower_continuous_effects::static_effects::lower_fixed_setting(
            ctx,
            ability,
            handler,
            is_v2,
            &super::super::bestow_granted::is_attached_or_bestow_source,
            &super::declarations::is_fragment_marker_label,
            &super::super::bestow_granted::lower_granted_activated_fragment,
            &super::super::bestow_granted::lower_granted_triggered_fragment,
        )
    }

    pub fn lower_basic_land_type_addition(
        ctx: &super::super::context::LoweringContext<'_>,
        ability: &super::super::input::AbilityIR,
        handler: &serde_json::Value,
    ) -> super::super::context::LoweringResult<np_card_program::artifacts::AbilityKind> {
        np_lower_continuous_effects::static_effects::lower_basic_land_type_addition(
            ctx,
            ability,
            handler,
            &super::super::bestow_granted::is_attached_or_bestow_source,
        )
    }
}

pub use np_lower_continuous::{
    CAP_ATTACHED_FIXED, CAP_BASIC_LAND_TYPE_ADD_ALL_LANDS, CAP_BASIC_LAND_TYPE_ADDITION,
    CAP_BASIC_LAND_TYPE_CREATURE_ADDITION, CAP_BATTLE_CRY, CAP_BLOCK_CAPACITY,
    CAP_BOUND_DECLARATION_RULES, CAP_BUSHIDO, CAP_CHANGELING, CAP_CHOSEN_DESIGNATION,
    CAP_COMMANDER_DESIGNATION, CAP_COMPOSITE_GRANT, CAP_CONDITIONAL, CAP_CONDITIONAL_GRANT,
    CAP_CONDITIONAL_RECIPIENTS, CAP_CONDITIONAL_TYPE_REMOVAL, CAP_CONTROLLER_EXPERIENCE,
    CAP_DECLARATION_ALL_BLOCKERS, CAP_DECLARATION_TYPED, CAP_DEFENDER_PERMISSION, CAP_DETHRONE,
    CAP_EXALTED, CAP_FIXED_ANTHEM, CAP_FIXED_HAND_SIZE_ADJUSTMENT, CAP_FIXED_QUERY_GRANT,
    CAP_FIXED_SETTING, CAP_FLANKING, CAP_HEXPROOF_QUALIFIED, CAP_KEYWORD_GRANT,
    CAP_LEVELER_BANDS, CAP_MELEE, CAP_MENTOR, CAP_OPPONENT_KEYWORD_PROHIBITION, CAP_PROTECTION_DEBT,
    CAP_PT_DEF, CAP_QUANTIFIED_ANTHEM, CAP_QUERY_COUNT_MODIFIER, CAP_RAMPAGE,
    CAP_RECIPIENT_ANTHEM, CAP_SHARED_NAME_ANTHEM, CAP_SHARED_TYPE_ANTHEM, CAP_SOULBOND_GRANT,
    CAP_SOULBOND_PAIRING, CAP_TOKEN_ADDITIONAL, CAP_TOKEN_ADDITIONAL_MATCHING,
    CAP_TOKEN_CHOOSE_CREATURE_DEF, CAP_TOKEN_CREATURE_DEF, CAP_TOKEN_CREATURE_QUANTITY,
    CAP_TOKEN_GLOBAL_QUANTITY, CAP_TOKEN_PREDEFINED_ARTIFACT_SET, CAP_TOKEN_QUANTITY,
    CAP_TOXIC, CAP_TRAINING, CAP_UNLIMITED_HAND_SIZE, CAP_WARD_GENERIC, CAP_WARD_NONMANA,
    CAP_WARD_SACRIFICE, EVENT_CONTINUOUS, EVENT_EVALUATE, EVENT_TOKEN_CREATE, HANDLER_ANTHEM,
    HANDLER_ANTHEM_V1, HANDLER_ATTACHED, HANDLER_BASIC_LAND_TYPE_ADD_ALL_LANDS,
    HANDLER_BASIC_LAND_TYPE_ADDITION, HANDLER_BLOCK_CAPACITY_PUBLIC_STATE,
    HANDLER_BLOCK_CAPACITY_STATIC, HANDLER_BOUND_DECLARATION_RULES, HANDLER_CHANGELING,
    HANDLER_CHOSEN_DESIGNATION, HANDLER_COMMANDER_KEYWORD_GRANT, HANDLER_COMPONENT_SCOPE,
    HANDLER_COMPOSITE_GRANT, HANDLER_CONDITIONAL, HANDLER_CONDITIONAL_TYPE_REMOVAL,
    HANDLER_CONDITIONAL_V2, HANDLER_CONTROLLER_EXPERIENCE, HANDLER_DECLARATION_COMPONENT,
    HANDLER_DECLARATION_REQ_COMPONENT, HANDLER_DEFENDER_PERMISSION_PUBLIC_STATE,
    HANDLER_DISJOINT_NEGATIVE_GRANT, HANDLER_FIXED_HAND_SIZE_ADJUSTMENT,
    HANDLER_FIXED_QUERY_ABILITY_GRANT, HANDLER_FIXED_QUERY_CHAR_GRANT,
    HANDLER_FIXED_QUERY_CHAR_PROTECTION_GRANT, HANDLER_FIXED_QUERY_PROTECTION_GRANT,
    HANDLER_FIXED_SETTING_V1, HANDLER_FIXED_SETTING_V2, HANDLER_KEYWORD_GRANT,
    HANDLER_LEVELER_BANDS, HANDLER_OPPONENT_KEYWORD_PROHIBITION, HANDLER_PAIRED,
    HANDLER_PRINTED_BATTLE_CRY, HANDLER_PRINTED_BUSHIDO, HANDLER_PRINTED_DETHRONE,
    HANDLER_PRINTED_EXALTED, HANDLER_PRINTED_FLANKING, HANDLER_PRINTED_MELEE,
    HANDLER_PRINTED_MENTOR, HANDLER_PRINTED_PROTECTION, HANDLER_PRINTED_RAMPAGE,
    HANDLER_PRINTED_TOXIC, HANDLER_PRINTED_TRAINING, HANDLER_PRINTED_WARD,
    HANDLER_PRINTED_WARD_NONMANA, HANDLER_PRINTED_WARD_SACRIFICE, HANDLER_PT_DEF,
    HANDLER_PUBLIC_STATE_KEYWORDS, HANDLER_QUALIFIED_ATTACHED, HANDLER_QUANTIFIED_ANTHEM,
    HANDLER_RECIPIENT_ANTHEM, HANDLER_SELF_QUERY_MODIFIER, HANDLER_SHARED_CREATURE_NAME_ANTHEM,
    HANDLER_SHARED_CREATURE_TYPE_ANTHEM, HANDLER_SOURCE_COUNTER_ANTHEM_V3,
    HANDLER_START_YOUR_ENGINES, HANDLER_TOKEN_ADDITIONAL_V2, HANDLER_TOKEN_ADDITIONAL_V3,
    HANDLER_TOKEN_CHOOSE_CREATURE_DEF_V1, HANDLER_TOKEN_CREATURE_DEF_V1,
    HANDLER_TOKEN_CREATURE_QUANTITY_V1, HANDLER_TOKEN_GLOBAL_QUANTITY_V1,
    HANDLER_TOKEN_PREDEFINED_ARTIFACT_SET_V1, HANDLER_TOKEN_QUANTITY_V1,
    HANDLER_TRIGGER_MULTIPLIER, HANDLER_UNLIMITED_HAND_SIZE, TEMPLATE_CHANGELING,
    TEMPLATE_PRINTED_KEYWORDS, anthem, banding, conditionals,
    declarations, graveyard, lower_attack_permission, lower_changeling,
    lower_printed_combat_keyword_triggers, lower_printed_protection,
    lower_printed_qualified_hexproof, lower_self_query_characteristic_modifier, player_protection,
    saga_read_ahead,
};

pub(super) const CONTINUOUS_HOOKS: np_lower_continuous::ContinuousHooks =
    np_lower_continuous::ContinuousHooks {
        is_attached_or_bestow_source: super::bestow_granted::is_attached_or_bestow_source,
        lower_granted_activated_fragment: super::bestow_granted::lower_granted_activated_fragment,
        lower_granted_triggered_fragment: super::bestow_granted::lower_granted_triggered_fragment,
        reject_role_token_host_ability: super::bestow_granted::reject_role_token_host_ability,
        heading_face_oracle_text: super::heading_face_oracle_text,
        enlist_is_static_handler: super::enlist::is_static_handler,
        enlist_lower_static: super::enlist::lower_static,
        enlist_has_compiled_pair: super::enlist::has_compiled_pair,
        lower_entry_rules: super::entry::lower_entry_rules,
        exact_span: super::keyword_dispatch::exact_span,
    };

pub fn lower_continuous(
    ctx: &super::context::LoweringContext<'_>,
    ability: &super::input::AbilityIR,
) -> super::context::LoweringResult<Option<np_card_program::artifacts::AbilityKind>> {
    np_lower_continuous::lower_continuous(ctx, ability, &CONTINUOUS_HOOKS)
}

pub(crate) fn lower_player_and_permanent_hexproof(
    ctx: &super::context::LoweringContext<'_>,
    ability: &super::input::AbilityIR,
) -> super::context::LoweringResult<
    Option<(
        np_card_program::artifacts::AbilityKind,
        Vec<np_card_program::artifacts::AbilityKind>,
    )>,
> {
    np_lower_continuous::lower_player_and_permanent_hexproof(ctx, ability, &CONTINUOUS_HOOKS)
}

pub(crate) fn lower_absolute_attached_restraint(
    ctx: &super::context::LoweringContext<'_>,
    ability: &super::input::AbilityIR,
) -> super::context::LoweringResult<(
    Option<np_card_program::artifacts::AbilityKind>,
    np_card_program::artifacts::AbilityKind,
)> {
    np_lower_continuous::lower_absolute_attached_restraint(ctx, ability, &CONTINUOUS_HOOKS)
}

pub fn lower_printed_keyword_handlers(
    ctx: &super::context::LoweringContext<'_>,
    ability: &super::input::AbilityIR,
) -> super::context::LoweringResult<Option<np_card_program::artifacts::AbilityKind>> {
    np_lower_continuous::lower_printed_keyword_handlers(ctx, ability, &CONTINUOUS_HOOKS)
}

pub fn lower_power_toughness_definition(
    ctx: &super::context::LoweringContext<'_>,
    ability: &super::input::AbilityIR,
) -> super::context::LoweringResult<Option<Vec<(String, np_card_program::artifacts::AbilityKind)>>> {
    np_lower_continuous::lower_power_toughness_definition(ctx, ability, &CONTINUOUS_HOOKS)
}

pub mod printed_keywords {
    pub use np_lower_continuous::printed_keywords::{
        lower_changeling, lower_power_toughness_definition, lower_printed_combat_keyword_triggers,
        lower_printed_protection, lower_printed_qualified_hexproof,
        lower_self_query_characteristic_modifier,
    };

    pub fn lower_printed_keyword_handlers(
        ctx: &super::super::context::LoweringContext<'_>,
        ability: &super::super::input::AbilityIR,
    ) -> super::super::context::LoweringResult<Option<np_card_program::artifacts::AbilityKind>> {
        np_lower_continuous::printed_keywords::lower_printed_keyword_handlers(
            ctx,
            ability,
            &super::CONTINUOUS_HOOKS,
        )
    }

    pub fn lower_printed_toxic_sibling(
        ctx: &super::super::context::LoweringContext<'_>,
        ability: &super::super::input::AbilityIR,
        compiled_siblings: &[np_card_program::artifacts::Keyword],
    ) -> super::super::context::LoweringResult<Option<np_card_program::artifacts::AbilityKind>> {
        np_lower_continuous::printed_keywords::lower_printed_toxic_sibling(
            ctx,
            ability,
            compiled_siblings,
            &super::CONTINUOUS_HOOKS,
        )
    }

    pub mod decayed {
        pub use np_lower_continuous::printed_keywords::decayed::*;

        pub fn reconcile_phase6_keywords(
            expected_keywords: &std::collections::BTreeSet<String>,
            oracle_text: &str,
            is_spell: bool,
            abilities: &[np_card_program::artifacts::AbilityDefinition],
            derivatives: &[np_card_program::artifacts::TokenDefinition],
            actual_keywords: &mut std::collections::BTreeSet<String>,
        ) {
            np_lower_continuous::printed_keywords::decayed::reconcile_phase6_keywords(
                expected_keywords,
                oracle_text,
                is_spell,
                abilities,
                derivatives,
                actual_keywords,
                super::super::super::enlist::has_compiled_pair,
            );
        }

        pub fn reconcile_verified_op_keywords(
            expected_keywords: &std::collections::BTreeSet<String>,
            abilities: &[np_card_program::artifacts::AbilityDefinition],
            actual_keywords: &mut std::collections::BTreeSet<String>,
        ) {
            np_lower_continuous::printed_keywords::decayed::reconcile_verified_op_keywords(
                expected_keywords,
                abilities,
                actual_keywords,
                super::super::super::enlist::has_compiled_pair,
            );
        }
    }
}

#[cfg(test)]
mod tests;
