//! Lower source-bound continuous characteristic abilities into `_np_rules_native::game::artifacts::*`.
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

use _np_rules_native::game::artifacts::token::predefined_token_by_profile;
use _np_rules_native::game::artifacts::{
    AbilityKind, CardType, ManaColor, TokenCreationReplacementRule,
    TokenReplacementController, TokenReplacementEffect, TokenReplacementFilter,
    TokenReplacementQuantity, TokenReplacementSpec,
};

mod common;
mod query;
pub(crate) mod grants;
pub(crate) mod attachment;
mod anthem;
mod declarations;
mod conditionals;
mod graveyard;
pub(crate) mod land_type;
pub(crate) mod printed_keywords;
pub(crate) mod static_effects;

pub use printed_keywords::{
    lower_changeling, lower_power_toughness_definition, lower_printed_combat_keyword_triggers,
    lower_printed_keyword_handlers, lower_printed_protection, lower_printed_qualified_hexproof,
    lower_self_query_characteristic_modifier,
};

use common::{RecipientKind, has_exact_keys, is_attached_source, require_static_shell};
use grants::lower_opponent_keyword_prohibition;
use attachment::{
    HANDLER_ATTACHED_CONTROL, lower_attached_control, lower_attached_like,
    lower_paired_attached_conditional, lower_paired_attached_declaration, lower_qualified_attached,
};
use anthem::{
    lower_anthem, lower_anthem_v1, lower_chosen_anthem, lower_fixed_query_grant,
    lower_fixed_query_granted_ability, lower_public_query_anthem, lower_recipient_quantity_anthem,
    lower_shared_creature_name_anthem, lower_shared_creature_type_anthem,
    lower_source_counter_anthem_v3,
};
use declarations::{
    lower_attached_declaration_component_member, lower_block_capacity_static,
    lower_bound_declaration_rules, lower_bound_declaration_rules_member,
    lower_declaration_fragment_public_state, lower_declaration_requirement_component_members,
};
use conditionals::{
    lower_composite_grant, lower_conditional, lower_conditional_grant_v2, lower_conditional_group,
    lower_public_state_keywords_v7,
};
use static_effects::{
    HANDLER_STATION_SYMBOLS, lower_basic_land_type_add_all_lands, lower_basic_land_type_addition,
    lower_conditional_creature_type_removal, lower_controller_experience, lower_counter_prohibition,
    lower_daybound_nightbound_static, lower_fixed_hand_size_adjustment, lower_fixed_setting,
    lower_legend_rule_exemption, lower_leveler_bands, lower_station_symbols,
    lower_trigger_multiplier, lower_unlimited_hand_size,
};
use land_type::{HANDLER_BASIC_LAND_TYPE_SETTING, lower_basic_land_type_setting};

pub(super) const EVENT_EVALUATE: &str = "characteristics.evaluate";
pub(super) const EVENT_CONTINUOUS: &str = "continuous";
pub(super) const EVENT_TOKEN_CREATE: &str = "token.create";

pub(super) const HANDLER_TOKEN_QUANTITY_V1: &str = "replacement.token.quantity.v1";
pub(super) const HANDLER_TOKEN_GLOBAL_QUANTITY_V1: &str = "replacement.token.global_quantity.v1";
pub(super) const HANDLER_TOKEN_CREATURE_QUANTITY_V1: &str =
    "replacement.token.creature-quantity.v1";
pub(super) const HANDLER_TOKEN_ADDITIONAL_V2: &str = "replacement.token.additional.v2";
pub(super) const HANDLER_TOKEN_ADDITIONAL_V3: &str = "replacement.token.additional.v3";
pub(super) const HANDLER_TOKEN_CREATURE_DEF_V1: &str = "replacement.token.creature-definition.v1";
pub(super) const HANDLER_TOKEN_CHOOSE_CREATURE_DEF_V1: &str =
    "replacement.token.choose_creature_definition.v1";
pub(super) const HANDLER_TOKEN_PREDEFINED_ARTIFACT_SET_V1: &str =
    "replacement.token.predefined-artifact-set.v1";

pub(super) const CAP_TOKEN_QUANTITY: &str = "token.creation.quantity_replacement";
pub(super) const CAP_TOKEN_GLOBAL_QUANTITY: &str = "token.creation.global_quantity_replacement";
pub(super) const CAP_TOKEN_CREATURE_QUANTITY: &str =
    "token.creation.creature_quantity_replacement";
pub(super) const CAP_TOKEN_ADDITIONAL: &str = "token.creation.additional_replacement";
pub(super) const CAP_TOKEN_ADDITIONAL_MATCHING: &str =
    "token.creation.additional_matching_pending_quantity";
pub(super) const CAP_TOKEN_CREATURE_DEF: &str = "token.creation.replace_creature_definition";
pub(super) const CAP_TOKEN_CHOOSE_CREATURE_DEF: &str =
    "token.creation.choose_creature_definition_replacement";
pub(super) const CAP_TOKEN_PREDEFINED_ARTIFACT_SET: &str =
    "token.creation.replace_predefined_artifact_set";

pub(super) const HANDLER_ANTHEM_V1: &str = "continuous.anthem.power_toughness.v1";
pub(super) const HANDLER_ANTHEM: &str = "continuous.anthem.fixed-query.v2";
pub(super) const HANDLER_QUANTIFIED_ANTHEM: &str = "continuous.anthem.live-quantity.v1";
pub(super) const HANDLER_RECIPIENT_ANTHEM: &str = "continuous.anthem.recipient-quantity.v1";
pub(super) const HANDLER_SOURCE_COUNTER_ANTHEM_V3: &str = "continuous.anthem.source-counter-query.v3";
pub(super) const HANDLER_SHARED_CREATURE_TYPE_ANTHEM: &str = "continuous.anthem.shared-creature-type.v1";
pub(super) const HANDLER_SHARED_CREATURE_NAME_ANTHEM: &str = "continuous.anthem.shared-creature-name.v1";
pub(super) const HANDLER_BASIC_LAND_TYPE_ADDITION: &str = "continuous.basic_land_type.fixed-addition.v1";
pub(super) const HANDLER_BASIC_LAND_TYPE_ADD_ALL_LANDS: &str = "continuous.basic_land_type.add_all_lands.v1";
pub(super) const HANDLER_CONTROLLER_EXPERIENCE: &str = "continuous.characteristics.controller-experience.v1";
pub(super) const HANDLER_ATTACHED: &str = "continuous.attached.fixed-characteristics.v1";
pub(super) const HANDLER_QUALIFIED_ATTACHED: &str = "continuous.attached.qualified-characteristics.v1";
pub(super) const HANDLER_PAIRED: &str = "continuous.soulbond.paired-grant.v1";
pub(super) const HANDLER_CONDITIONAL: &str = "continuous.characteristics.fixed-public-state.v1";
pub(super) const HANDLER_CONDITIONAL_V2: &str = "continuous.characteristics.fixed-public-state.v2";
pub(super) const HANDLER_PUBLIC_STATE_KEYWORDS: &str =
    "continuous.characteristics.public-state-keywords.v1";
pub(super) const HANDLER_FIXED_SETTING_V1: &str = "continuous.characteristics.fixed-public-setting.v1";
pub(super) const HANDLER_FIXED_SETTING_V2: &str = "continuous.characteristics.fixed-public-setting.v2";
pub(super) const HANDLER_KEYWORD_GRANT: &str = "continuous.ability.fixed-query-keyword-grant.v1";
pub(super) const HANDLER_COMMANDER_KEYWORD_GRANT: &str = "continuous.ability.commander-keyword-grant.v1";
pub(super) const HANDLER_DISJOINT_NEGATIVE_GRANT: &str =
    "continuous.ability.disjoint-negative-keyword-grant.v1";
pub(super) const HANDLER_OPPONENT_KEYWORD_PROHIBITION: &str =
    "continuous.ability.opponent-keyword-prohibition.v1";
pub(super) const HANDLER_FIXED_QUERY_PROTECTION_GRANT: &str =
    "continuous.ability.fixed-query-protection-grant.v2";
pub(super) const HANDLER_FIXED_QUERY_ABILITY_GRANT: &str = "continuous.ability.fixed-query-grant.v1";
pub(super) const HANDLER_FIXED_QUERY_CHAR_GRANT: &str = "continuous.characteristics.fixed-query-grant.v1";
pub(super) const HANDLER_FIXED_QUERY_CHAR_PROTECTION_GRANT: &str =
    "continuous.characteristics.fixed-query-protection-grant.v2";
pub(super) const HANDLER_CHOSEN_DESIGNATION: &str = "continuous.characteristics.chosen-designation.v1";
pub(super) const HANDLER_SELF_QUERY_MODIFIER: &str = "ability.static.query-characteristic-modifier.v1";
pub(super) const HANDLER_PT_DEF: &str = "ability.static.query-power-toughness-definition.v1";
pub(super) const HANDLER_CONDITIONAL_TYPE_REMOVAL: &str =
    "continuous.characteristics.conditional-creature-type-removal.v1";
pub(super) const HANDLER_LEVELER_BANDS: &str = "continuous.characteristics.leveler-bands.v1";
pub(super) const HANDLER_COMPONENT_SCOPE: &str = "ability.static.component-scope.v1";
pub(super) const HANDLER_BOUND_DECLARATION_RULES: &str = "ability.static.bound-declaration-rules.v1";
pub(super) const HANDLER_DECLARATION_COMPONENT: &str = "ability.static.declaration-restriction-component.v1";
pub(super) const HANDLER_DECLARATION_REQ_COMPONENT: &str =
    "ability.static.declaration-requirement-component.v1";
pub(super) const HANDLER_BLOCK_CAPACITY_STATIC: &str = "ability.static.block-capacity.v1";
pub(super) const HANDLER_BLOCK_CAPACITY_PUBLIC_STATE: &str = "continuous.block-capacity.public-state.v1";
pub(super) const HANDLER_DEFENDER_PERMISSION_PUBLIC_STATE: &str =
    "continuous.defender-permission.public-state.v1";
pub(super) const HANDLER_COMPOSITE_GRANT: &str = "continuous.characteristics.composite-grant.v1";
pub(super) const HANDLER_UNLIMITED_HAND_SIZE: &str = "rule.cleanup.no-maximum-hand-size.v1";
pub(super) const HANDLER_FIXED_HAND_SIZE_ADJUSTMENT: &str = "rule.cleanup.fixed-hand-size-adjustment.v1";
pub(super) const HANDLER_TRIGGER_MULTIPLIER: &str = "ability.static.trigger-multiplier.v1";
pub(super) const HANDLER_START_YOUR_ENGINES: &str = "ability.static.start-your-engines.v1";
pub(super) const HANDLER_PRINTED_PROTECTION: &str = "ability.static.protection.v1";
pub(super) const HANDLER_PRINTED_WARD: &str = "ability.trigger.ward.v1";
pub(super) const HANDLER_PRINTED_WARD_NONMANA: &str = "ability.trigger.ward.fixed-nonmana.v1";
pub(super) const HANDLER_PRINTED_WARD_SACRIFICE: &str = "ability.trigger.ward.fixed-sacrifice.v1";
pub(super) const HANDLER_PRINTED_TOXIC: &str = "ability.static.toxic.v1";
pub(super) const HANDLER_PRINTED_FLANKING: &str = "ability.trigger.flanking.v1";
pub(super) const HANDLER_PRINTED_EXALTED: &str = "ability.trigger.exalted.v1";
pub(super) const HANDLER_PRINTED_BUSHIDO: &str = "ability.trigger.bushido.v1";
pub(super) const HANDLER_PRINTED_MENTOR: &str = "ability.trigger.mentor.v1";
pub(super) const HANDLER_PRINTED_BATTLE_CRY: &str = "ability.trigger.battle_cry.v1";
pub(super) const HANDLER_PRINTED_MELEE: &str = "ability.trigger.melee.v1";
pub(super) const HANDLER_PRINTED_RAMPAGE: &str = "ability.trigger.rampage.v1";
pub(super) const HANDLER_PRINTED_TRAINING: &str = "ability.trigger.training.v1";
pub(super) const HANDLER_PRINTED_DETHRONE: &str = "ability.trigger.dethrone.v1";
pub(super) const HANDLER_CHANGELING: &str = "ability.static.all-creature-types-characteristic-definition.v1";

pub(super) const CAP_FIXED_ANTHEM: &str = "continuous.power_toughness.fixed_anthem";
pub(super) const CAP_QUANTIFIED_ANTHEM: &str = "continuous.power_toughness.live_quantity";
pub(super) const CAP_RECIPIENT_ANTHEM: &str = "continuous.power_toughness.recipient_quantity";
pub(super) const CAP_SHARED_TYPE_ANTHEM: &str = "continuous.power_toughness.recipient_shared_type";
pub(super) const CAP_SHARED_NAME_ANTHEM: &str = "continuous.power_toughness.recipient_shared_name";
pub(super) const CAP_KEYWORD_GRANT: &str = "continuous.ability.fixed_query_keyword_grant";
pub(super) const CAP_COMMANDER_DESIGNATION: &str = "state_query.commander.permanent_designation";
pub(super) const CAP_FIXED_QUERY_GRANT: &str = "continuous.ability.fixed_query_grant";
pub(super) const CAP_COMPOSITE_GRANT: &str = "continuous.ability.fixed_composite_grant";
pub(super) const CAP_CHOSEN_DESIGNATION: &str = "continuous.characteristics.chosen_designation";
pub(super) const CAP_UNLIMITED_HAND_SIZE: &str = "hand.cleanup.no_maximum";
pub(super) const CAP_FIXED_HAND_SIZE_ADJUSTMENT: &str = "hand.cleanup.fixed_adjustment";
pub(super) const CAP_ATTACHED_FIXED: &str = "continuous.attached.fixed_characteristics";
pub(super) const CAP_QUALIFIED_ATTACHED: &str = "continuous.attached.qualified_characteristics";
pub(super) const CAP_SOULBOND_GRANT: &str = "continuous.soulbond.paired_grant";
pub(super) const CAP_SOULBOND_PAIRING: &str = "pairing.soulbond";
pub(super) const CAP_CONDITIONAL: &str = "continuous.characteristics.fixed_public_state";
pub(super) const CAP_CONDITIONAL_GRANT: &str = "continuous.ability.fixed_public_state_grant";
pub(super) const CAP_CONDITIONAL_RECIPIENTS: &str = "continuous.characteristics.conditional_recipients";
pub(super) const CAP_FIXED_SETTING: &str = "continuous.characteristics.fixed_public_setting";
pub(super) const CAP_OPPONENT_KEYWORD_PROHIBITION: &str = "continuous.ability.opponent_keyword_prohibition";
pub(super) const CAP_BOUND_DECLARATION_RULES: &str = "combat.declaration.bound_static_rules";
pub(super) const CAP_DECLARATION_TYPED: &str = "combat.declaration.typed_components";
pub(super) const CAP_DECLARATION_ALL_BLOCKERS: &str = "combat.requirement.bound_static_all_blockers";
pub(super) const CAP_BLOCK_CAPACITY: &str = "combat.block.capacity";
pub(super) const CAP_DEFENDER_PERMISSION: &str = "combat.attack.defender_permission";
pub(super) const CAP_PROTECTION_DEBT: &str = "protection.typed.debt";
pub(super) const CAP_HEXPROOF_QUALIFIED: &str = "target.protection.hexproof_qualified";
pub(super) const CAP_WARD_GENERIC: &str = "trigger.keyword.ward.fixed_generic";
pub(super) const CAP_WARD_NONMANA: &str = "trigger.keyword.ward.fixed_nonmana";
pub(super) const CAP_WARD_SACRIFICE: &str = "trigger.keyword.ward.fixed_sacrifice";
pub(super) const CAP_TOXIC: &str = "damage.result.toxic";
pub(super) const CAP_FLANKING: &str = "combat.trigger.flanking";
pub(super) const CAP_EXALTED: &str = "combat.trigger.exalted";
pub(super) const CAP_BUSHIDO: &str = "combat.trigger.bushido";
pub(super) const CAP_MENTOR: &str = "counter.producer.mentor";
pub(super) const CAP_BATTLE_CRY: &str = "combat.trigger.battle_cry";
pub(super) const CAP_MELEE: &str = "combat.trigger.melee";
pub(super) const CAP_RAMPAGE: &str = "combat.trigger.rampage";
pub(super) const CAP_TRAINING: &str = "counter.producer.training";
pub(super) const CAP_DETHRONE: &str = "counter.producer.dethrone";
pub(super) const CAP_QUERY_COUNT_MODIFIER: &str = "continuous.characteristics.query_count_modifier";
pub(super) const CAP_PT_DEF: &str = "continuous.characteristics.query_power_toughness_definition";
pub(super) const CAP_CONDITIONAL_TYPE_REMOVAL: &str =
    "continuous.characteristics.conditional_creature_type_removal";
pub(super) const CAP_LEVELER_BANDS: &str = "continuous.characteristics.leveler_bands";
pub(super) const CAP_CHANGELING: &str = "continuous.characteristics.changeling";
pub(super) const CAP_BASIC_LAND_TYPE_ADDITION: &str = "continuous.basic_land_type.fixed_addition";
pub(super) const CAP_BASIC_LAND_TYPE_CREATURE_ADDITION: &str = "continuous.basic_land_type.creature_addition";
pub(super) const CAP_BASIC_LAND_TYPE_ADD_ALL_LANDS: &str = "continuous.basic_land_type.add_all_lands";
pub(super) const CAP_CONTROLLER_EXPERIENCE: &str = "continuous.characteristics.controller_experience_stats";
pub(super) const CAP_QTY_CONTROLLER_EXPERIENCE: &str = "quantity_expression.controller_experience";

pub(super) const TEMPLATE_CHANGELING: &str = "changeling-all-creature-types-characteristic-definition-v1";
pub(super) const TEMPLATE_PRINTED_KEYWORDS: &str = "printed-keyword-list-v1";

/// Dispatch continuous abilities for both `continuous` (changeling, printed protection,
/// qualified hexproof, self-query modifiers) and `characteristics.evaluate` (anthems,
/// public-query & recipient-quantity anthems, attached, paired, conditional, `EquipGrant`,
/// chosen designation, `leveler-bands-v1`, and unlimited hand size).
pub fn lower_continuous(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event == EVENT_TOKEN_CREATE {
        return lower_token_creation_replacement(ctx, ability).map(Some);
    }
    if ability.event == EVENT_CONTINUOUS {
        if let Some(kind) = lower_changeling(ctx, ability)? {
            return Ok(Some(kind));
        }
        if let Some(kind) = lower_printed_protection(ctx, ability)? {
            return Ok(Some(kind));
        }
        if let Some(kind) = lower_printed_qualified_hexproof(ctx, ability)? {
            return Ok(Some(kind));
        }
        if let Some(kind) = lower_printed_keyword_handlers(ctx, ability)? {
            return Ok(Some(kind));
        }
        if let Some(kind) = lower_self_query_characteristic_modifier(ctx, ability)? {
            return Ok(Some(kind));
        }
        if let Some(kind) = lower_daybound_nightbound_static(ctx, ability)? {
            return Ok(Some(kind));
        }
        if ctx.schema_version >= 6
            && ability.handlers.len() == 1
            && ability.handlers[0]
                .get("handler_id")
                .and_then(Value::as_str)
                == Some(HANDLER_TRIGGER_MULTIPLIER)
            && is_version_one(&ability.handlers[0]["schema_version"])
        {
            return lower_trigger_multiplier(&ability.handlers[0]).map(Some);
        }
        if ctx.schema_version >= 6
            && ability.handlers.len() == 1
            && ability.handlers[0]
                .get("handler_id")
                .and_then(Value::as_str)
                == Some("ability.static.trigger-participation.v2")
        {
            require_static_shell(ability, EVENT_CONTINUOUS)?;
            if !ability
                .capability_dependencies
                .iter()
                .any(|cap| cap == "trigger.participation.typed_source_event")
            {
                return Err(LoweringError::native(
                    "trigger-participation.v2 missing capability trigger.participation.typed_source_event",
                ));
            }
            let rule = crate::lowering::layouts_extra::type_lines::lower_trigger_participation_v2_handler(
                &ability.handlers[0],
                ctx.schema_version,
            )?;
            if rule.required_faction
                == Some(_np_rules_native::game::artifacts::TriggerMultiplierFaction::Mardu)
                && ![
                    "trigger.participation.mardu_attack_multiplier",
                    "zone.entry.mardu_jeskai_designation",
                ]
                .iter()
                .all(|req| ability.capability_dependencies.iter().any(|cap| cap == *req))
            {
                return Err(LoweringError::native(
                    "trigger-participation.v2 Mardu rule missing required faction capabilities",
                ));
            }
            return Ok(Some(AbilityKind::TriggerMultiplierV2 { rule }));
        }
        if ctx.schema_version >= 6
            && ability.handlers.len() == 1
            && ability.handlers[0]
                .get("handler_id")
                .and_then(Value::as_str)
                == Some(static_effects::prohibitions::HANDLER_TRIGGER_PROHIBITION_V2)
        {
            use _np_rules_native::game::artifacts::{
                TriggerProhibitionKind, TriggerProhibitionRule,
            };
            use static_effects::prohibitions::TriggerProhibitionRuleV2;

            let spec = static_effects::prohibitions::lower_trigger_prohibition_v2(ctx, ability)?;
            let kind = match spec.rule {
                TriggerProhibitionRuleV2::PreventArtifactCreatureEnters => {
                    TriggerProhibitionKind::PreventArtifactCreatureEnters
                }
                TriggerProhibitionRuleV2::PreventCreatureEnters => {
                    TriggerProhibitionKind::PreventCreatureEnters
                }
                TriggerProhibitionRuleV2::PreventCreatureEntersDies => {
                    TriggerProhibitionKind::PreventCreatureEntersDies
                }
                TriggerProhibitionRuleV2::PreventOpponentPermanentEnters => {
                    TriggerProhibitionKind::PreventOpponentPermanentEnters
                }
            };
            return Ok(Some(AbilityKind::TriggerProhibition {
                rule: TriggerProhibitionRule { rule: kind },
            }));
        }
        if ctx.schema_version >= 6
            && ability.handlers.len() == 1
            && ability.handlers[0]
                .get("handler_id")
                .and_then(Value::as_str)
                == Some(static_effects::legend::HANDLER_LEGEND_RULE_EXEMPTION_V1)
        {
            return lower_legend_rule_exemption(ctx, ability).map(Some);
        }
        if ctx.schema_version >= 6
            && ability.handlers.len() == 1
            && ability.handlers[0]
                .get("handler_id")
                .and_then(Value::as_str)
                == Some(static_effects::prohibitions::HANDLER_COUNTER_PROHIBITION_V1)
        {
            return lower_counter_prohibition(ctx, ability).map(Some);
        }
        return Ok(None);
    }

    if let Some(kind) =
        static_effects::prohibitions::try_lower_w8_static_action_permission(ctx, ability)?
    {
        return Ok(Some(kind));
    }

    if ability.event != EVENT_EVALUATE {
        return Ok(None);
    }
    if ability.active_zone == "graveyard" {
        return graveyard::lower_graveyard_continuous(ctx, ability).map(Some);
    }
    let emblem_command_static = ability.active_zone == "command"
        && ability.ability_id.contains(":emblem:")
        && ability.has_capability("object.emblem.compiled_abilities")
        && ability.handlers.len() == 1
        && matches!(
            (
                ability.handlers[0].get("handler_id").and_then(Value::as_str),
                ability.handlers[0].get("schema_version").and_then(Value::as_u64),
            ),
            (Some(HANDLER_ANTHEM), Some(2))
                | (Some(HANDLER_FIXED_QUERY_CHAR_GRANT), Some(1))
                | (Some(HANDLER_KEYWORD_GRANT), Some(1))
        );
    if emblem_command_static {
        // CR 114: `layers/modifiers.rs` `StaticSources::collect` already collects live `state.emblems`.
        common::require_static_shell_in(ability, EVENT_EVALUATE, "command")?;
    } else {
        require_static_shell(ability, EVENT_EVALUATE)?;
    }

    if ability.handlers.len() != 1 {
        let ids = ability.handler_ids();
        if ids.iter().any(|id| id == HANDLER_LEVELER_BANDS) {
            return lower_leveler_bands(ctx, ability).map(Some);
        }
        if ids.iter().any(|id| id == HANDLER_STATION_SYMBOLS) {
            return lower_station_symbols(ctx, ability).map(Some);
        }
        if ability.handlers.len() == 2
            && ids[0] == HANDLER_ATTACHED
            && ids[1] == HANDLER_DECLARATION_COMPONENT
        {
            return lower_paired_attached_declaration(ctx, ability).map(Some);
        }
        if ability.handlers.len() == 2
            && ids[0] == HANDLER_ATTACHED
            && ids[1] == HANDLER_CONDITIONAL
        {
            return lower_paired_attached_conditional(ctx, ability).map(Some);
        }
        return lower_conditional_group(ctx, ability).map(Some);
    }

    let handler = &ability.handlers[0];
    let handler_obj = handler
        .as_object()
        .ok_or_else(|| LoweringError::native("unsupported continuous handler envelope"))?;
    if exact_str(
        handler_obj.get("event").unwrap_or(&Value::Null),
        "handler.event",
    )? != EVENT_EVALUATE
    {
        return Err(LoweringError::native(
            "unsupported continuous handler envelope",
        ));
    }
    let version = exact_u64(
        handler_obj.get("schema_version").unwrap_or(&Value::Null),
        "handler.schema_version",
    )?;
    let handler_id = exact_str(
        handler_obj.get("handler_id").unwrap_or(&Value::Null),
        "handler.handler_id",
    )?;

    match (handler_id, version) {
        (HANDLER_CONDITIONAL, 1) if ctx.schema_version >= 3 => {
            lower_conditional(ctx, ability, handler).map(Some)
        }
        (HANDLER_CONDITIONAL_V2, 2) if ctx.schema_version >= 6 => {
            lower_conditional_grant_v2(ctx, ability, handler).map(Some)
        }
        (HANDLER_PUBLIC_STATE_KEYWORDS, 7) if ctx.schema_version >= 6 => {
            lower_public_state_keywords_v7(ctx, ability, handler).map(Some)
        }
        (HANDLER_FIXED_SETTING_V1, 1) => {
            lower_fixed_setting(ctx, ability, handler, false).map(Some)
        }
        (HANDLER_FIXED_SETTING_V2, 2) => lower_fixed_setting(ctx, ability, handler, true).map(Some),
        (HANDLER_QUALIFIED_ATTACHED, 1) => {
            lower_qualified_attached(ctx, ability, handler).map(Some)
        }
        (HANDLER_ATTACHED_CONTROL, 1) => lower_attached_control(ctx, ability, handler).map(Some),
        (static_effects::ascend::HANDLER_ASCEND_V1, 1) if ctx.schema_version >= 6 => {
            let _spec = static_effects::ascend::lower_ascend_v1(ctx, ability, handler)?;
            Ok(Some(AbilityKind::Ascend))
        }
        (HANDLER_START_YOUR_ENGINES, 1) if ctx.schema_version >= 6 => {
            has_exact_keys(
                handler,
                &["event", "handler_id", "schema_version"],
                "unsupported start-your-engines handler envelope",
            )?;
            Ok(Some(AbilityKind::StartYourEngines))
        }
        (HANDLER_OPPONENT_KEYWORD_PROHIBITION, 1) => {
            lower_opponent_keyword_prohibition(ctx, ability, handler).map(Some)
        }
        (HANDLER_BOUND_DECLARATION_RULES, 1) => {
            if ctx.schema_version >= 6
                && handler_obj
                    .get("fragment")
                    .and_then(|f| f.get("value"))
                    .and_then(|v| v.get("scope"))
                    .is_some()
            {
                lower_bound_declaration_rules_member(ctx, ability, handler)
                    .map(|modifier| Some(AbilityKind::QualifiedContinuous { modifier }))
            } else {
                lower_bound_declaration_rules(ctx, ability, handler).map(Some)
            }
        }
        (HANDLER_DECLARATION_COMPONENT, 1) if ctx.schema_version >= 6 => {
            lower_attached_declaration_component_member(ctx, ability, handler)
                .map(|modifier| Some(AbilityKind::QualifiedContinuous { modifier }))
        }
        (HANDLER_DECLARATION_REQ_COMPONENT, 1) if ctx.schema_version >= 6 => {
            let mut members =
                lower_declaration_requirement_component_members(ctx, ability, handler)?;
            if members.len() == 1 {
                Ok(Some(AbilityKind::QualifiedContinuous {
                    modifier: members.pop().expect("len checked"),
                }))
            } else {
                Ok(Some(AbilityKind::QualifiedContinuousGroup {
                    modifiers: members,
                }))
            }
        }
        (HANDLER_COMPOSITE_GRANT, 1) if ctx.schema_version >= 6 => {
            lower_composite_grant(ctx, ability, handler).map(Some)
        }
        (HANDLER_BLOCK_CAPACITY_STATIC, 1) if ctx.schema_version >= 6 => {
            lower_block_capacity_static(ctx, ability, handler).map(Some)
        }
        (HANDLER_BLOCK_CAPACITY_PUBLIC_STATE, 5) if ctx.schema_version >= 6 => {
            lower_declaration_fragment_public_state(
                ctx,
                ability,
                handler,
                HANDLER_BLOCK_CAPACITY_PUBLIC_STATE,
                5,
                CAP_BLOCK_CAPACITY,
                false,
            )
            .map(Some)
        }
        (HANDLER_DEFENDER_PERMISSION_PUBLIC_STATE, 3) if ctx.schema_version >= 6 => {
            lower_declaration_fragment_public_state(
                ctx,
                ability,
                handler,
                HANDLER_DEFENDER_PERMISSION_PUBLIC_STATE,
                3,
                CAP_DEFENDER_PERMISSION,
                true,
            )
            .map(Some)
        }
        (HANDLER_ANTHEM_V1, 1) => lower_anthem_v1(ctx, ability, handler).map(Some),
        (HANDLER_CHOSEN_DESIGNATION, 1) if ctx.schema_version >= 5 => {
            lower_chosen_anthem(ctx, ability, handler).map(Some)
        }
        (HANDLER_UNLIMITED_HAND_SIZE, 1) if ctx.schema_version >= 5 => {
            lower_unlimited_hand_size(ability, handler).map(Some)
        }
        (HANDLER_FIXED_HAND_SIZE_ADJUSTMENT, 1) => {
            lower_fixed_hand_size_adjustment(ability, handler).map(Some)
        }
        (HANDLER_TRIGGER_MULTIPLIER, 1) if ctx.schema_version >= 6 => {
            lower_trigger_multiplier(handler).map(Some)
        }
        (HANDLER_LEVELER_BANDS, 1) => lower_leveler_bands(ctx, ability).map(Some),
        (HANDLER_STATION_SYMBOLS, 1) if ctx.schema_version >= 6 => {
            lower_station_symbols(ctx, ability).map(Some)
        }
        (HANDLER_CONDITIONAL_TYPE_REMOVAL, 1) => {
            lower_conditional_creature_type_removal(ctx, ability, handler).map(Some)
        }
        (HANDLER_SHARED_CREATURE_TYPE_ANTHEM, 1) if ctx.schema_version >= 6 => {
            lower_shared_creature_type_anthem(ctx, ability, handler).map(Some)
        }
        (HANDLER_BASIC_LAND_TYPE_ADDITION, 1) if ctx.schema_version >= 6 => {
            lower_basic_land_type_addition(ctx, ability, handler).map(Some)
        }
        (HANDLER_BASIC_LAND_TYPE_ADD_ALL_LANDS, 1) if ctx.schema_version >= 6 => {
            lower_basic_land_type_add_all_lands(ctx, ability, handler).map(Some)
        }
        (HANDLER_BASIC_LAND_TYPE_SETTING, 1) if ctx.schema_version >= 6 => {
            lower_basic_land_type_setting(ctx, ability, handler).map(Some)
        }
        (HANDLER_CONTROLLER_EXPERIENCE, 1) if ctx.schema_version >= 6 => {
            lower_controller_experience(ctx, ability, handler).map(Some)
        }
        (static_effects::combat_assignment::HANDLER_TOUGHNESS_ASSIGNMENT_V1, 1)
            if ctx.schema_version >= 6 =>
        {
            use _np_rules_native::game::artifacts::{
                ToughnessAssignmentRule, ToughnessAssignmentScope,
            };
            let spec = static_effects::combat_assignment::lower_toughness_assignment_v1(
                ctx, ability, handler,
            )?;
            let scope = match spec.scope {
                static_effects::combat_assignment::ToughnessAssignmentScope::Controller => {
                    ToughnessAssignmentScope::Controller
                }
                static_effects::combat_assignment::ToughnessAssignmentScope::Attached => {
                    ToughnessAssignmentScope::Attached
                }
                static_effects::combat_assignment::ToughnessAssignmentScope::All => {
                    ToughnessAssignmentScope::All
                }
                static_effects::combat_assignment::ToughnessAssignmentScope::SelfPermanent => {
                    ToughnessAssignmentScope::SelfPermanent
                }
            };
            Ok(Some(AbilityKind::ToughnessAssignment {
                rule: ToughnessAssignmentRule {
                    scope,
                    during_controller_turn: spec.during_controller_turn,
                    toughness_greater_than_power: spec.toughness_greater_than_power,
                    predicate: spec.predicate,
                },
            }))
        }
        (static_effects::combat_assignment::HANDLER_AS_UNBLOCKED_ASSIGNMENT_V1, 1)
            if ctx.schema_version >= 6 =>
        {
            static_effects::combat_assignment::lower_as_unblocked_assignment_v1(
                ctx, ability, handler,
            )?;
            Ok(Some(AbilityKind::AssignCombatDamageAsUnblocked))
        }
        (static_effects::exert::HANDLER_EXERT_AS_ATTACKS_V1, 1) if ctx.schema_version >= 6 => {
            let spec = static_effects::exert::lower_exert_as_attacks_v1(ctx, ability, handler)?;
            Ok(Some(AbilityKind::ExertAsAttacks { spec }))
        }
        (attachment::activation::HANDLER_ATTACHED_ACTIVATION_RULE_V1, 1)
            if ctx.schema_version >= 6 =>
        {
            use _np_rules_native::game::artifacts::AttachedActivationScope;
            let spec = attachment::activation::lower_attached_activation_rule_v1(
                ctx, ability, handler,
            )?;
            let scope = match spec.scope {
                attachment::activation::AttachedActivationScope::All => {
                    AttachedActivationScope::All
                }
                attachment::activation::AttachedActivationScope::Nonmana => {
                    AttachedActivationScope::Nonmana
                }
            };
            Ok(Some(AbilityKind::AttachedActivationRule { scope }))
        }
        (attachment::goad::HANDLER_ATTACHED_GOAD_V1, 1) if ctx.schema_version >= 6 => {
            use _np_rules_native::game::artifacts::AttachedGoadSubtype;
            let spec = attachment::goad::lower_attached_goad_v1(ctx, ability, handler)?;
            let source_subtype = match spec.source_subtype {
                attachment::goad::AttachedGoadSubtype::Aura => AttachedGoadSubtype::Aura,
                attachment::goad::AttachedGoadSubtype::Equipment => {
                    AttachedGoadSubtype::Equipment
                }
            };
            Ok(Some(AbilityKind::AttachedGoad { source_subtype }))
        }
        (static_effects::prohibitions_static_ascend_init::HANDLER_TARGET_PROHIBITION_V1, 1)
            if ctx.schema_version >= 6 =>
        {
            use _np_rules_native::game::artifacts::{
                TargetProhibitionAffected, TargetProhibitionControllerRelation,
                TargetProhibitionRestriction, TargetProhibitionRule, TargetProhibitionSourceKind,
            };
            use static_effects::prohibitions_static_ascend_init::{
                TargetProhibitionAffected as SpecAffected,
                TargetProhibitionControllerRelation as SpecRelation,
                TargetProhibitionSourceKind as SpecKind,
                lower_target_prohibition_v1,
            };
            let spec = lower_target_prohibition_v1(ctx, ability, handler)?;
            let restrictions = spec
                .restrictions
                .into_iter()
                .map(|r| TargetProhibitionRestriction {
                    schema_version: r.schema_version,
                    affected: match r.affected {
                        SpecAffected::Source => TargetProhibitionAffected::Source,
                        SpecAffected::AttachedCreature => {
                            TargetProhibitionAffected::AttachedCreature
                        }
                        SpecAffected::GraveyardCards => TargetProhibitionAffected::GraveyardCards,
                        SpecAffected::ControlledCreatures => {
                            TargetProhibitionAffected::ControlledCreatures
                        }
                        SpecAffected::Creatures => TargetProhibitionAffected::Creatures,
                    },
                    controller_relation: match r.controller_relation {
                        SpecRelation::Any => TargetProhibitionControllerRelation::Any,
                        SpecRelation::ActingOpponent => {
                            TargetProhibitionControllerRelation::ActingOpponent
                        }
                        SpecRelation::SourceOpponent => {
                            TargetProhibitionControllerRelation::SourceOpponent
                        }
                    },
                    kinds: r
                        .kinds
                        .into_iter()
                        .map(|k| match k {
                            SpecKind::Ability => TargetProhibitionSourceKind::Ability,
                            SpecKind::Spell => TargetProhibitionSourceKind::Spell,
                        })
                        .collect(),
                    colors_any: r.colors_any,
                    colors_none: r.colors_none,
                    types_all: r.types_all,
                    subtypes_all: r.subtypes_all,
                    excludes_other_auras: r.excludes_other_auras,
                })
                .collect();
            let rule = TargetProhibitionRule { restrictions };
            rule.validate()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            Ok(Some(AbilityKind::TargetProhibition { rule }))
        }
        (
            static_effects::prohibitions_static_ascend_init::HANDLER_CONTROLLER_PLAYER_TARGET_PROTECTION_V1,
            1,
        ) if ctx.schema_version >= 6 => {
            use _np_rules_native::game::artifacts::PlayerTargetProtection;
            use static_effects::prohibitions_static_ascend_init::{
                PlayerProtectionKeyword, lower_controller_player_target_protection_v1,
            };
            let spec = lower_controller_player_target_protection_v1(ctx, ability, handler)?;
            let protection = match spec.keyword {
                PlayerProtectionKeyword::Hexproof => PlayerTargetProtection::Hexproof,
                PlayerProtectionKeyword::Shroud => PlayerTargetProtection::Shroud,
            };
            Ok(Some(AbilityKind::ControllerPlayerTargetProtection {
                protection,
            }))
        }
        _ => {
            let map = has_exact_keys(
                handler,
                &[
                    "handler_id",
                    "schema_version",
                    "event",
                    "condition",
                    "modifier",
                ],
                &format!("unsupported continuous handler envelope for {handler_id} v{version}"),
            )?;
            match (handler_id, version) {
                (HANDLER_ANTHEM, 2) => lower_anthem(
                    ctx,
                    ability,
                    &map["condition"],
                    &map["modifier"],
                    RecipientKind::Battlefield,
                )
                .map(Some),
                (HANDLER_QUANTIFIED_ANTHEM, 1) if ctx.schema_version >= 6 => {
                    lower_public_query_anthem(ctx, ability, map).map(Some)
                }
                (HANDLER_RECIPIENT_ANTHEM, 1) if ctx.schema_version >= 6 => {
                    lower_recipient_quantity_anthem(ctx, ability, map).map(Some)
                }
                (HANDLER_SOURCE_COUNTER_ANTHEM_V3, 3) if ctx.schema_version >= 6 => {
                    lower_source_counter_anthem_v3(ctx, ability, map).map(Some)
                }
                (HANDLER_SHARED_CREATURE_NAME_ANTHEM, 1) if ctx.schema_version >= 6 => {
                    lower_shared_creature_name_anthem(ctx, ability, map).map(Some)
                }
                (HANDLER_ATTACHED, 1) => {
                    if !is_attached_source(ctx)? {
                        super::bestow_granted::reject_role_token_host_ability(ability)?;
                        return Err(LoweringError::native(
                            "unsupported attached characteristic descriptor or attachment form",
                        ));
                    }
                    lower_attached_like(
                        ctx,
                        ability,
                        map,
                        "source_attached_object",
                        &[CAP_ATTACHED_FIXED],
                        false,
                        true,
                        true,
                        true,
                    )
                    .map(Some)
                }
                (HANDLER_PAIRED, 1) => {
                    if ctx.schema_version < 6 {
                        return Err(LoweringError::native(
                            "unsupported paired characteristic grant",
                        ));
                    }
                    lower_attached_like(
                        ctx,
                        ability,
                        map,
                        "source_pair",
                        &[CAP_SOULBOND_GRANT, CAP_SOULBOND_PAIRING],
                        true,
                        false,
                        false,
                        true,
                    )
                    .map(Some)
                }
                (HANDLER_FIXED_QUERY_CHAR_GRANT, 1)
                | (HANDLER_KEYWORD_GRANT, 1)
                | (HANDLER_DISJOINT_NEGATIVE_GRANT, 1)
                    if ctx.schema_version >= 5 =>
                {
                    lower_fixed_query_grant(
                        ctx,
                        ability,
                        map,
                        handler_id,
                        RecipientKind::Battlefield,
                    )
                    .map(Some)
                }
                (HANDLER_COMMANDER_KEYWORD_GRANT, 1) if ctx.schema_version >= 6 => {
                    lower_fixed_query_grant(
                        ctx,
                        ability,
                        map,
                        handler_id,
                        RecipientKind::Battlefield,
                    )
                    .map(Some)
                }
                (HANDLER_FIXED_QUERY_PROTECTION_GRANT, 2)
                | (HANDLER_FIXED_QUERY_CHAR_PROTECTION_GRANT, 2)
                    if ctx.schema_version >= 4 =>
                {
                    lower_fixed_query_grant(
                        ctx,
                        ability,
                        map,
                        handler_id,
                        RecipientKind::Battlefield,
                    )
                    .map(Some)
                }
                (HANDLER_FIXED_QUERY_ABILITY_GRANT, 1) => {
                    lower_fixed_query_granted_ability(ctx, ability, handler).map(Some)
                }
                _ => Err(LoweringError::native(format!(
                    "unsupported continuous handler family or version: {handler_id} v{version}"
                ))),
            }
        }
    }
}

fn require_token_replacement_capability(
    ability: &AbilityIR,
    capability: &str,
) -> LoweringResult<()> {
    if !ability
        .capability_dependencies
        .iter()
        .any(|cap| cap == capability)
    {
        return Err(LoweringError::native(format!(
            "token creation replacement missing required capability {capability}"
        )));
    }
    Ok(())
}

fn parse_token_event_controller(value: &Value, label: &str) -> LoweringResult<TokenReplacementController> {
    match exact_str(value, label)? {
        "source_controller" => Ok(TokenReplacementController::SourceController),
        other => Err(LoweringError::native(format!(
            "unsupported token replacement event_controller {other:?}"
        ))),
    }
}

fn parse_token_card_types(value: &Value, label: &str) -> LoweringResult<Vec<CardType>> {
    let raw = exact_str_list(value, label)?;
    let mut out = Vec::with_capacity(raw.len());
    for name in raw {
        let card_type = card_type_from_name(name).ok_or_else(|| {
            LoweringError::native(format!("unsupported token replacement card type {name:?}"))
        })?;
        if out.contains(&card_type) {
            return Err(LoweringError::native(format!(
                "duplicate token replacement card type {name:?}"
            )));
        }
        out.push(card_type);
    }
    Ok(out)
}

fn parse_token_subtypes(value: &Value, label: &str) -> LoweringResult<Vec<String>> {
    let raw = exact_str_list(value, label)?;
    let mut out = Vec::with_capacity(raw.len());
    for name in raw {
        let trimmed = name.trim().to_ascii_lowercase();
        if trimmed.is_empty() || name != trimmed {
            return Err(LoweringError::native(format!(
                "token replacement subtype must be non-empty trimmed lowercase, got {name:?}"
            )));
        }
        if out.contains(&trimmed) {
            return Err(LoweringError::native(format!(
                "duplicate token replacement subtype {name:?}"
            )));
        }
        out.push(trimmed);
    }
    Ok(out)
}

fn parse_token_stat(value: &Value, label: &str) -> LoweringResult<i32> {
    let text = exact_nonempty_str(value, label)?;
    text.trim()
        .parse::<i32>()
        .map_err(|_| LoweringError::native(format!("{label} must be a signed integer string")))
}

fn parse_token_replacement_spec(value: &Value, label: &str) -> LoweringResult<TokenReplacementSpec> {
    let map = allow_keys(
        value,
        &[
            "ability_profile",
            "colors",
            "display_text",
            "keywords",
            "literal_token_name_version",
            "name",
            "power",
            "toughness",
            "type_line",
        ],
        label,
    )?;
    let name_ver = map.get("literal_token_name_version").ok_or_else(|| {
        LoweringError::native(format!("{label} missing literal_token_name_version"))
    })?;
    if !is_version_one(name_ver) {
        return Err(LoweringError::native(format!(
            "{label}.literal_token_name_version must be 1"
        )));
    }
    let name = exact_nonempty_str(
        map.get("name")
            .ok_or_else(|| LoweringError::native(format!("{label} missing name")))?,
        &format!("{label}.name"),
    )?
    .trim()
    .to_string();
    let type_line = exact_nonempty_str(
        map.get("type_line")
            .ok_or_else(|| LoweringError::native(format!("{label} missing type_line")))?,
        &format!("{label}.type_line"),
    )?;
    let (supertypes, raw_types, subtypes) = parse_type_line(type_line);
    if !supertypes.is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.type_line does not support supertypes"
        )));
    }
    let mut type_slice = raw_types.as_slice();
    if type_slice.first().map(String::as_str) == Some("token") {
        type_slice = &type_slice[1..];
    }
    if type_slice.is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.type_line must declare at least one card type"
        )));
    }
    let mut card_types = Vec::with_capacity(type_slice.len());
    for raw_type in type_slice {
        let card_type = card_type_from_name(raw_type).ok_or_else(|| {
            LoweringError::native(format!("{label}.type_line unsupported type {raw_type:?}"))
        })?;
        if card_types.contains(&card_type) {
            return Err(LoweringError::native(format!(
                "{label}.type_line duplicate type {raw_type:?}"
            )));
        }
        card_types.push(card_type);
    }

    let ability_profile = match map.get("ability_profile") {
        Some(raw_profile) => {
            let profile = exact_nonempty_str(raw_profile, &format!("{label}.ability_profile"))?;
            let spec = predefined_token_by_profile(profile).ok_or_else(|| {
                LoweringError::native(format!(
                    "{label} unsupported predefined token profile {profile:?}"
                ))
            })?;
            if let Some(display_text) = map.get("display_text")
                && exact_str(display_text, &format!("{label}.display_text"))? != spec.display_text
            {
                return Err(LoweringError::native(format!(
                    "{label}.display_text does not match profile {profile:?}"
                )));
            }
            if map.contains_key("colors")
                || map.contains_key("keywords")
                || map.contains_key("power")
                || map.contains_key("toughness")
            {
                return Err(LoweringError::native(format!(
                    "{label} predefined ability token cannot specify colors, keywords, or stats"
                )));
            }
            Some(profile.to_string())
        }
        None => {
            if map.contains_key("display_text") {
                return Err(LoweringError::native(format!(
                    "{label}.display_text requires ability_profile"
                )));
            }
            None
        }
    };

    let colors = match map.get("colors") {
        Some(raw_colors) => {
            let list = exact_str_list(raw_colors, &format!("{label}.colors"))?;
            let mut out = Vec::with_capacity(list.len());
            for symbol in list {
                let color = mana_color_from_symbol(symbol).ok_or_else(|| {
                    LoweringError::native(format!("{label}.colors unsupported color {symbol:?}"))
                })?;
                if color == ManaColor::Colorless {
                    return Err(LoweringError::native(format!(
                        "{label}.colors cannot contain colorless"
                    )));
                }
                if out.contains(&color) {
                    return Err(LoweringError::native(format!(
                        "{label}.colors duplicate color {symbol:?}"
                    )));
                }
                out.push(color);
            }
            out
        }
        None => Vec::new(),
    };

    let keywords = match map.get("keywords") {
        Some(raw_keywords) => {
            let list = exact_str_list(raw_keywords, &format!("{label}.keywords"))?;
            let mut out = Vec::with_capacity(list.len());
            for kw_name in list {
                let kw = keyword_from_name(kw_name).ok_or_else(|| {
                    LoweringError::native(format!(
                        "{label}.keywords unsupported keyword {kw_name:?}"
                    ))
                })?;
                if out.contains(&kw) {
                    return Err(LoweringError::native(format!(
                        "{label}.keywords duplicate keyword {kw_name:?}"
                    )));
                }
                out.push(kw);
            }
            out
        }
        None => Vec::new(),
    };

    let power = map
        .get("power")
        .map(|val| parse_token_stat(val, &format!("{label}.power")))
        .transpose()?;
    let toughness = map
        .get("toughness")
        .map(|val| parse_token_stat(val, &format!("{label}.toughness")))
        .transpose()?;

    let spec = TokenReplacementSpec {
        name,
        card_types,
        subtypes,
        colors,
        keywords,
        power,
        toughness,
        ability_profile,
    };
    Ok(spec)
}

fn lower_token_creation_replacement(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "token.create replacement requires schema-v6",
        ));
    }
    require_static_shell(ability, EVENT_TOKEN_CREATE)?;
    if ability.handlers.len() != 1 {
        return Err(LoweringError::native(
            "token.create replacement requires exactly one handler",
        ));
    }
    let handler = &ability.handlers[0];
    let handler_obj = handler
        .as_object()
        .ok_or_else(|| LoweringError::native("unsupported ability envelope for event \"token.create\""))?;
    if exact_str(
        handler_obj.get("event").unwrap_or(&Value::Null),
        "handler.event",
    )? != EVENT_TOKEN_CREATE
    {
        return Err(LoweringError::native(
            "unsupported ability envelope for event \"token.create\"",
        ));
    }
    let handler_id = exact_str(
        handler_obj.get("handler_id").unwrap_or(&Value::Null),
        "handler.handler_id",
    )?;
    let version = exact_u64(
        handler_obj.get("schema_version").unwrap_or(&Value::Null),
        "handler.schema_version",
    )?;

    let rule = match (handler_id, version) {
        (HANDLER_TOKEN_QUANTITY_V1, 1) => {
            require_token_replacement_capability(ability, CAP_TOKEN_QUANTITY)?;
            let map = has_exact_keys(
                handler,
                &["condition", "event", "handler_id", "multiplier", "schema_version"],
                "unsupported token quantity replacement handler",
            )?;
            let cond = allow_keys(
                &map["condition"],
                &["effect_generated", "event_controller"],
                "token quantity replacement condition",
            )?;
            let controller = parse_token_event_controller(
                cond.get("event_controller").unwrap_or(&Value::Null),
                "condition.event_controller",
            )?;
            let effect_generated = match cond.get("effect_generated") {
                Some(val) => exact_bool(val, "condition.effect_generated")?,
                None => false,
            };
            let multiplier = exact_u32(&map["multiplier"], "multiplier")?;
            TokenCreationReplacementRule {
                filter: TokenReplacementFilter {
                    controller,
                    types_all: Vec::new(),
                    subtypes_all: Vec::new(),
                    effect_generated,
                },
                effect: TokenReplacementEffect::MultiplyQuantity { multiplier },
            }
        }
        (HANDLER_TOKEN_GLOBAL_QUANTITY_V1, 1) => {
            require_token_replacement_capability(ability, CAP_TOKEN_GLOBAL_QUANTITY)?;
            let map = has_exact_keys(
                handler,
                &["condition", "event", "handler_id", "multiplier", "schema_version"],
                "unsupported global token quantity replacement handler",
            )?;
            let cond = allow_keys(
                &map["condition"],
                &[],
                "global token quantity replacement condition",
            )?;
            if !cond.is_empty() {
                return Err(LoweringError::native(
                    "global token quantity replacement condition must be empty",
                ));
            }
            let multiplier = exact_u32(&map["multiplier"], "multiplier")?;
            TokenCreationReplacementRule {
                filter: TokenReplacementFilter {
                    controller: TokenReplacementController::Any,
                    types_all: Vec::new(),
                    subtypes_all: Vec::new(),
                    effect_generated: false,
                },
                effect: TokenReplacementEffect::MultiplyQuantity { multiplier },
            }
        }
        (HANDLER_TOKEN_CREATURE_QUANTITY_V1, 1) => {
            require_token_replacement_capability(ability, CAP_TOKEN_CREATURE_QUANTITY)?;
            let map = has_exact_keys(
                handler,
                &["condition", "event", "handler_id", "multiplier", "schema_version"],
                "unsupported creature token quantity replacement handler",
            )?;
            let cond = has_exact_keys(
                &map["condition"],
                &["created_types", "event_controller"],
                "creature token quantity replacement condition",
            )?;
            let controller =
                parse_token_event_controller(&cond["event_controller"], "condition.event_controller")?;
            let types_all = parse_token_card_types(&cond["created_types"], "condition.created_types")?;
            if types_all.is_empty() {
                return Err(LoweringError::native(
                    "condition.created_types must be non-empty",
                ));
            }
            let multiplier = exact_u32(&map["multiplier"], "multiplier")?;
            TokenCreationReplacementRule {
                filter: TokenReplacementFilter {
                    controller,
                    types_all,
                    subtypes_all: Vec::new(),
                    effect_generated: false,
                },
                effect: TokenReplacementEffect::MultiplyQuantity { multiplier },
            }
        }
        (HANDLER_TOKEN_ADDITIONAL_V2, 2) => {
            require_token_replacement_capability(ability, CAP_TOKEN_ADDITIONAL)?;
            let map = has_exact_keys(
                handler,
                &[
                    "condition",
                    "event",
                    "handler_id",
                    "quantity",
                    "schema_version",
                    "token",
                ],
                "unsupported additional token replacement handler",
            )?;
            let cond = has_exact_keys(
                &map["condition"],
                &["created_subtypes_all", "created_types_all", "event_controller"],
                "additional token replacement condition",
            )?;
            let controller =
                parse_token_event_controller(&cond["event_controller"], "condition.event_controller")?;
            let types_all =
                parse_token_card_types(&cond["created_types_all"], "condition.created_types_all")?;
            let subtypes_all = parse_token_subtypes(
                &cond["created_subtypes_all"],
                "condition.created_subtypes_all",
            )?;
            let quantity = TokenReplacementQuantity::Fixed(exact_u32(&map["quantity"], "quantity")?);
            let token = parse_token_replacement_spec(&map["token"], "handler.token")?;
            TokenCreationReplacementRule {
                filter: TokenReplacementFilter {
                    controller,
                    types_all,
                    subtypes_all,
                    effect_generated: false,
                },
                effect: TokenReplacementEffect::AddTokens { quantity, token },
            }
        }
        (HANDLER_TOKEN_ADDITIONAL_V3, 3) => {
            require_token_replacement_capability(ability, CAP_TOKEN_ADDITIONAL_MATCHING)?;
            let map = has_exact_keys(
                handler,
                &[
                    "condition",
                    "event",
                    "handler_id",
                    "quantity",
                    "schema_version",
                    "token",
                ],
                "unsupported matching additional token replacement handler",
            )?;
            let cond = has_exact_keys(
                &map["condition"],
                &["created_subtypes_all", "created_types_all", "event_controller"],
                "matching additional token replacement condition",
            )?;
            let controller =
                parse_token_event_controller(&cond["event_controller"], "condition.event_controller")?;
            let types_all =
                parse_token_card_types(&cond["created_types_all"], "condition.created_types_all")?;
            let subtypes_all = parse_token_subtypes(
                &cond["created_subtypes_all"],
                "condition.created_subtypes_all",
            )?;
            if exact_str(&map["quantity"], "quantity")? != "match_pending_creation" {
                return Err(LoweringError::native(
                    "replacement.token.additional.v3 requires quantity \"match_pending_creation\"",
                ));
            }
            let token = parse_token_replacement_spec(&map["token"], "handler.token")?;
            TokenCreationReplacementRule {
                filter: TokenReplacementFilter {
                    controller,
                    types_all,
                    subtypes_all,
                    effect_generated: false,
                },
                effect: TokenReplacementEffect::AddTokens {
                    quantity: TokenReplacementQuantity::MatchPendingCreation,
                    token,
                },
            }
        }
        (HANDLER_TOKEN_CREATURE_DEF_V1, 1) => {
            require_token_replacement_capability(ability, CAP_TOKEN_CREATURE_DEF)?;
            let map = has_exact_keys(
                handler,
                &[
                    "condition",
                    "definition",
                    "event",
                    "handler_id",
                    "schema_version",
                ],
                "unsupported creature token definition replacement handler",
            )?;
            let cond = has_exact_keys(
                &map["condition"],
                &["created_types", "event_controller"],
                "creature token definition replacement condition",
            )?;
            let controller =
                parse_token_event_controller(&cond["event_controller"], "condition.event_controller")?;
            let types_all = parse_token_card_types(&cond["created_types"], "condition.created_types")?;
            if types_all.is_empty() {
                return Err(LoweringError::native(
                    "condition.created_types must be non-empty",
                ));
            }
            let definition = parse_token_replacement_spec(&map["definition"], "handler.definition")?;
            TokenCreationReplacementRule {
                filter: TokenReplacementFilter {
                    controller,
                    types_all,
                    subtypes_all: Vec::new(),
                    effect_generated: false,
                },
                effect: TokenReplacementEffect::ReplaceDefinition { definition },
            }
        }
        (HANDLER_TOKEN_CHOOSE_CREATURE_DEF_V1, 1) => {
            require_token_replacement_capability(ability, CAP_TOKEN_CHOOSE_CREATURE_DEF)?;
            let map = has_exact_keys(
                handler,
                &["event", "event_controller", "handler_id", "schema_version"],
                "unsupported choose creature definition token replacement handler",
            )?;
            let controller =
                parse_token_event_controller(&map["event_controller"], "handler.event_controller")?;
            TokenCreationReplacementRule {
                filter: TokenReplacementFilter {
                    controller,
                    types_all: Vec::new(),
                    subtypes_all: Vec::new(),
                    effect_generated: false,
                },
                effect: TokenReplacementEffect::ChooseCreatureDefinition,
            }
        }
        (HANDLER_TOKEN_PREDEFINED_ARTIFACT_SET_V1, 1) => {
            require_token_replacement_capability(ability, CAP_TOKEN_PREDEFINED_ARTIFACT_SET)?;
            let map = has_exact_keys(
                handler,
                &["event", "event_controller", "handler_id", "schema_version"],
                "unsupported predefined artifact set token replacement handler",
            )?;
            let controller =
                parse_token_event_controller(&map["event_controller"], "handler.event_controller")?;
            TokenCreationReplacementRule {
                filter: TokenReplacementFilter {
                    controller,
                    types_all: Vec::new(),
                    subtypes_all: Vec::new(),
                    effect_generated: false,
                },
                effect: TokenReplacementEffect::ReplacePredefinedArtifactSet,
            }
        }
        _ => {
            return Err(LoweringError::native(format!(
                "unsupported token.create replacement handler {handler_id} v{version}"
            )));
        }
    };

    rule.validate()
        .map_err(|error| LoweringError::native(error.to_string()))?;
    Ok(AbilityKind::TokenCreationReplacement { rule })
}

#[cfg(test)]
mod token_replacement_tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord};
    use serde_json::json;

    fn test_ctx() -> (CardRecord, CardProgram) {
        let record = CardRecord {
            oracle_id: "00000000-0000-0000-0000-000000000001".to_string(),
            name: "Test Token Replacement".to_string(),
            type_line: "Creature — Wizard".to_string(),
            mana_cost: Some("{2}{U}".to_string()),
            colors: vec!["U".to_string()],
            color_identity: vec!["U".to_string()],
            power: Some("2".to_string()),
            toughness: Some("2".to_string()),
            layout: "normal".to_string(),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: record.oracle_id.clone(),
            ..Default::default()
        };
        (record, program)
    }

    fn make_ability(capability: &str, handler: Value) -> AbilityIR {
        AbilityIR {
            key: "static:front:n1".to_string(),
            ability_id: "static:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: EVENT_TOKEN_CREATE.to_string(),
            active_zone: "battlefield".to_string(),
            capability_dependencies: vec![capability.to_string()],
            handlers: vec![handler],
            ..Default::default()
        }
    }

    #[test]
    fn lowers_all_token_creation_replacement_families_and_rejects_v5_or_missing_cap() {
        let (record, program) = test_ctx();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        let quantity = make_ability(
            CAP_TOKEN_QUANTITY,
            json!({
                "event": "token.create",
                "handler_id": "replacement.token.quantity.v1",
                "schema_version": 1,
                "multiplier": 2,
                "condition": { "event_controller": "source_controller", "effect_generated": true }
            }),
        );
        assert!(matches!(
            lower_continuous(&ctx_v6, &quantity).unwrap(),
            Some(AbilityKind::TokenCreationReplacement {
                rule: TokenCreationReplacementRule {
                    filter: TokenReplacementFilter {
                        controller: TokenReplacementController::SourceController,
                        effect_generated: true,
                        ..
                    },
                    effect: TokenReplacementEffect::MultiplyQuantity { multiplier: 2 },
                }
            })
        ));
        assert!(lower_continuous(&ctx_v5, &quantity).is_err());

        let mut no_cap = quantity.clone();
        no_cap.capability_dependencies.clear();
        assert!(lower_continuous(&ctx_v6, &no_cap).is_err());

        let global = make_ability(
            CAP_TOKEN_GLOBAL_QUANTITY,
            json!({
                "event": "token.create",
                "handler_id": "replacement.token.global_quantity.v1",
                "schema_version": 1,
                "multiplier": 2,
                "condition": {}
            }),
        );
        assert!(matches!(
            lower_continuous(&ctx_v6, &global).unwrap(),
            Some(AbilityKind::TokenCreationReplacement {
                rule: TokenCreationReplacementRule {
                    filter: TokenReplacementFilter {
                        controller: TokenReplacementController::Any,
                        ..
                    },
                    effect: TokenReplacementEffect::MultiplyQuantity { multiplier: 2 },
                }
            })
        ));

        let creature_qty = make_ability(
            CAP_TOKEN_CREATURE_QUANTITY,
            json!({
                "event": "token.create",
                "handler_id": "replacement.token.creature-quantity.v1",
                "schema_version": 1,
                "multiplier": 3,
                "condition": { "event_controller": "source_controller", "created_types": ["creature"] }
            }),
        );
        assert!(lower_continuous(&ctx_v6, &creature_qty).is_ok());

        let additional_food = make_ability(
            CAP_TOKEN_ADDITIONAL,
            json!({
                "event": "token.create",
                "handler_id": "replacement.token.additional.v2",
                "schema_version": 2,
                "quantity": 1,
                "condition": {
                    "event_controller": "source_controller",
                    "created_types_all": [],
                    "created_subtypes_all": []
                },
                "token": {
                    "ability_profile": "two_tap_sac_gain_three_life_v1",
                    "display_text": "{2}, {T}, Sacrifice this token: You gain 3 life.",
                    "literal_token_name_version": 1,
                    "name": "Food Token",
                    "type_line": "Token Artifact \u{2014} Food"
                }
            }),
        );
        assert!(lower_continuous(&ctx_v6, &additional_food).is_ok());

        let chatterfang = make_ability(
            CAP_TOKEN_ADDITIONAL_MATCHING,
            json!({
                "event": "token.create",
                "handler_id": "replacement.token.additional.v3",
                "schema_version": 3,
                "quantity": "match_pending_creation",
                "condition": {
                    "event_controller": "source_controller",
                    "created_types_all": [],
                    "created_subtypes_all": []
                },
                "token": {
                    "colors": ["G"],
                    "literal_token_name_version": 1,
                    "name": "Squirrel Token",
                    "power": "1",
                    "toughness": "1",
                    "type_line": "Token Creature \u{2014} Squirrel"
                }
            }),
        );
        assert!(lower_continuous(&ctx_v6, &chatterfang).is_ok());

        let visitation = make_ability(
            CAP_TOKEN_CREATURE_DEF,
            json!({
                "event": "token.create",
                "handler_id": "replacement.token.creature-definition.v1",
                "schema_version": 1,
                "condition": { "event_controller": "source_controller", "created_types": ["creature"] },
                "definition": {
                    "colors": ["W"],
                    "keywords": ["Flying", "Vigilance"],
                    "literal_token_name_version": 1,
                    "name": "Angel Token",
                    "power": "4",
                    "toughness": "4",
                    "type_line": "Token Creature \u{2014} Angel"
                }
            }),
        );
        assert!(lower_continuous(&ctx_v6, &visitation).is_ok());

        let jinnie = make_ability(
            CAP_TOKEN_CHOOSE_CREATURE_DEF,
            json!({
                "event": "token.create",
                "handler_id": "replacement.token.choose_creature_definition.v1",
                "schema_version": 1,
                "event_controller": "source_controller"
            }),
        );
        assert!(lower_continuous(&ctx_v6, &jinnie).is_ok());

        let manufactor = make_ability(
            CAP_TOKEN_PREDEFINED_ARTIFACT_SET,
            json!({
                "event": "token.create",
                "handler_id": "replacement.token.predefined-artifact-set.v1",
                "schema_version": 1,
                "event_controller": "source_controller"
            }),
        );
        assert!(lower_continuous(&ctx_v6, &manufactor).is_ok());
    }
}

#[cfg(test)]
mod player_target_protection_tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord};
    use _np_rules_native::game::artifacts::PlayerTargetProtection;
    use serde_json::json;
    use static_effects::prohibitions_static_ascend_init::{
        CAP_PLAYER_STATIC_HEXPROOF_SHROUD, HANDLER_CONTROLLER_PLAYER_TARGET_PROTECTION_V1,
    };

    fn test_ctx() -> (CardRecord, CardProgram) {
        let record = CardRecord {
            oracle_id: "00000000-0000-0000-0000-000000000074".to_string(),
            name: "Leyline of Sanctity".to_string(),
            type_line: "Enchantment".to_string(),
            mana_cost: Some("{2}{W}{W}".to_string()),
            colors: vec!["W".to_string()],
            color_identity: vec!["W".to_string()],
            layout: "normal".to_string(),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: record.oracle_id.clone(),
            ..Default::default()
        };
        (record, program)
    }

    fn make_ability(keyword: &str) -> AbilityIR {
        AbilityIR {
            key: "static:front:n1".to_string(),
            ability_id: "static:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: EVENT_EVALUATE.to_string(),
            active_zone: "battlefield".to_string(),
            capability_dependencies: vec![CAP_PLAYER_STATIC_HEXPROOF_SHROUD.to_string()],
            handlers: vec![json!({
                "event": EVENT_EVALUATE,
                "handler_id": HANDLER_CONTROLLER_PLAYER_TARGET_PROTECTION_V1,
                "keyword": keyword,
                "schema_version": 1
            })],
            ..Default::default()
        }
    }

    #[test]
    fn dispatches_controller_player_target_protection_without_fallback() {
        let (record, program) = test_ctx();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        let hexproof = make_ability("hexproof");
        assert_eq!(
            lower_continuous(&ctx_v6, &hexproof).unwrap(),
            Some(AbilityKind::ControllerPlayerTargetProtection {
                protection: PlayerTargetProtection::Hexproof,
            })
        );

        let shroud = make_ability("shroud");
        assert_eq!(
            lower_continuous(&ctx_v6, &shroud).unwrap(),
            Some(AbilityKind::ControllerPlayerTargetProtection {
                protection: PlayerTargetProtection::Shroud,
            })
        );

        assert!(lower_continuous(&ctx_v5, &hexproof).is_err());
        assert!(lower_continuous(&ctx_v6, &make_ability("ward")).is_err());

        let mut no_cap = hexproof;
        no_cap.capability_dependencies.clear();
        assert!(lower_continuous(&ctx_v6, &no_cap).is_err());
    }
}

#[cfg(test)]
mod tests;
