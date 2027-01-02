//! Continuous characteristic, anthem, declaration, conditional, graveyard, and printed-keyword
//! lowering extracted from `np-lowering`.
//!
//! Completes extraction of `src/lowering/continuous/` out of `np-lowering`. Reuses
//! `np_lower_continuous_effects::*` directly via thin internal adapters and decouples remaining
//! unextracted `np-lowering` calls (`bestow_granted`, `heading_face_oracle_text`, `enlist`,
//! `entry::lower_entry_rules`, and `keyword_dispatch::exact_span`) via [`ContinuousHooks`].

#![forbid(unsafe_code)]
#![recursion_limit = "256"]

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use serde_json::Value;

use np_card_program::artifacts::continuous::GrantedAbility;
use np_card_program::artifacts::token::predefined_token_by_profile;
use np_card_program::artifacts::{
    AbilityDefinition, AbilityKind, CardType, ManaColor, TokenCreationReplacementRule,
    TokenReplacementController, TokenReplacementEffect, TokenReplacementFilter,
    TokenReplacementQuantity, TokenReplacementSpec,
};
use np_lowering_input::context::{
    LoweringContext, LoweringError, LoweringResult, allow_keys, card_type_from_name, exact_bool,
    exact_nonempty_str, exact_str, exact_str_list, exact_u32, exact_u64, is_version_one,
    keyword_from_name, mana_color_from_symbol,
};
use np_lowering_input::input::{AbilityIR, CardRecord, parse_type_line};

pub use np_lower_continuous_effects::{
    attachment, common, conditional_flash, grants, land_type, public_state_color, query,
    static_effects,
};

mod adapters;
pub mod anthem;
pub mod banding;
pub mod conditionals;
pub mod declarations;
pub mod graveyard;
pub mod player_protection;
pub mod printed_keywords;
pub mod saga_read_ahead;

pub use declarations::lower_attack_permission;
pub use printed_keywords::{
    lower_changeling, lower_power_toughness_definition, lower_printed_combat_keyword_triggers,
    lower_printed_keyword_handlers, lower_printed_protection, lower_printed_qualified_hexproof,
    lower_self_query_characteristic_modifier,
};

/// Focused callbacks for the remaining unextracted `np-lowering` (and sibling crate)
/// hooks required by continuous lowering.
#[derive(Clone, Copy)]
pub struct ContinuousHooks {
    pub is_attached_or_bestow_source: fn(&LoweringContext<'_>) -> LoweringResult<bool>,
    pub lower_granted_activated_fragment: fn(&Value) -> LoweringResult<GrantedAbility>,
    pub lower_granted_triggered_fragment: fn(&Value) -> LoweringResult<GrantedAbility>,
    pub reject_role_token_host_ability: fn(&AbilityIR) -> LoweringResult<()>,
    pub heading_face_oracle_text: for<'r> fn(&'r CardRecord, &'r str, &'r str) -> Option<&'r str>,
    pub enlist_is_static_handler: fn(&Value) -> bool,
    pub enlist_lower_static: fn(&LoweringContext<'_>, &AbilityIR) -> LoweringResult<AbilityKind>,
    pub enlist_has_compiled_pair: fn(&[AbilityDefinition]) -> bool,
    pub lower_entry_rules:
        fn(&LoweringContext<'_>, &AbilityIR) -> LoweringResult<Option<Vec<AbilityKind>>>,
    pub exact_span: fn(&AbilityIR, &str, usize) -> bool,
}

#[cfg(test)]
pub(crate) fn test_hooks() -> ContinuousHooks {
    ContinuousHooks {
        is_attached_or_bestow_source: |_| Ok(false),
        lower_granted_activated_fragment: |_| {
            Err(LoweringError::native("test hook: granted activated"))
        },
        lower_granted_triggered_fragment: |_| {
            Err(LoweringError::native("test hook: granted triggered"))
        },
        reject_role_token_host_ability: |_| Ok(()),
        heading_face_oracle_text: |_, _, _| None,
        enlist_is_static_handler: |_| false,
        enlist_lower_static: |_, _| Err(LoweringError::native("test hook: enlist static")),
        enlist_has_compiled_pair: |_| false,
        lower_entry_rules: |_, _| Ok(None),
        exact_span: |_, _, _| false,
    }
}

use common::{RecipientKind, has_exact_keys, require_static_shell};
use grants::lower_opponent_keyword_prohibition;
use attachment::HANDLER_ATTACHED_CONTROL;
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
    HANDLER_STATION_SYMBOLS, lower_basic_land_type_add_all_lands,
    lower_conditional_creature_type_removal, lower_controller_experience, lower_counter_prohibition,
    lower_daybound_nightbound_static, lower_fixed_hand_size_adjustment,
    lower_legend_rule_exemption, lower_leveler_bands, lower_station_symbols,
    lower_trigger_multiplier, lower_unlimited_hand_size,
};
use land_type::HANDLER_BASIC_LAND_TYPE_SETTING;

pub const EVENT_EVALUATE: &str = "characteristics.evaluate";
pub const EVENT_CONTINUOUS: &str = "continuous";
pub const EVENT_TOKEN_CREATE: &str = "token.create";

pub const HANDLER_TOKEN_QUANTITY_V1: &str = "replacement.token.quantity.v1";
pub const HANDLER_TOKEN_GLOBAL_QUANTITY_V1: &str = "replacement.token.global_quantity.v1";
pub const HANDLER_TOKEN_CREATURE_QUANTITY_V1: &str =
    "replacement.token.creature-quantity.v1";
pub const HANDLER_TOKEN_ADDITIONAL_V2: &str = "replacement.token.additional.v2";
pub const HANDLER_TOKEN_ADDITIONAL_V3: &str = "replacement.token.additional.v3";
pub const HANDLER_TOKEN_CREATURE_DEF_V1: &str = "replacement.token.creature-definition.v1";
pub const HANDLER_TOKEN_CHOOSE_CREATURE_DEF_V1: &str =
    "replacement.token.choose_creature_definition.v1";
pub const HANDLER_TOKEN_PREDEFINED_ARTIFACT_SET_V1: &str =
    "replacement.token.predefined-artifact-set.v1";

pub const CAP_TOKEN_QUANTITY: &str = "token.creation.quantity_replacement";
pub const CAP_TOKEN_GLOBAL_QUANTITY: &str = "token.creation.global_quantity_replacement";
pub const CAP_TOKEN_CREATURE_QUANTITY: &str =
    "token.creation.creature_quantity_replacement";
pub const CAP_TOKEN_ADDITIONAL: &str = "token.creation.additional_replacement";
pub const CAP_TOKEN_ADDITIONAL_MATCHING: &str =
    "token.creation.additional_matching_pending_quantity";
pub const CAP_TOKEN_CREATURE_DEF: &str = "token.creation.replace_creature_definition";
pub const CAP_TOKEN_CHOOSE_CREATURE_DEF: &str =
    "token.creation.choose_creature_definition_replacement";
pub const CAP_TOKEN_PREDEFINED_ARTIFACT_SET: &str =
    "token.creation.replace_predefined_artifact_set";

pub const HANDLER_ANTHEM_V1: &str = "continuous.anthem.power_toughness.v1";
pub const HANDLER_ANTHEM: &str = "continuous.anthem.fixed-query.v2";
pub const HANDLER_QUANTIFIED_ANTHEM: &str = "continuous.anthem.live-quantity.v1";
pub const HANDLER_RECIPIENT_ANTHEM: &str = "continuous.anthem.recipient-quantity.v1";
pub const HANDLER_SOURCE_COUNTER_ANTHEM_V3: &str = "continuous.anthem.source-counter-query.v3";
pub const HANDLER_SHARED_CREATURE_TYPE_ANTHEM: &str = "continuous.anthem.shared-creature-type.v1";
pub const HANDLER_SHARED_CREATURE_NAME_ANTHEM: &str = "continuous.anthem.shared-creature-name.v1";
pub const HANDLER_BASIC_LAND_TYPE_ADDITION: &str = "continuous.basic_land_type.fixed-addition.v1";
pub const HANDLER_BASIC_LAND_TYPE_ADD_ALL_LANDS: &str = "continuous.basic_land_type.add_all_lands.v1";
pub const HANDLER_CONTROLLER_EXPERIENCE: &str = "continuous.characteristics.controller-experience.v1";
pub const HANDLER_ATTACHED: &str = "continuous.attached.fixed-characteristics.v1";
pub const HANDLER_QUALIFIED_ATTACHED: &str = "continuous.attached.qualified-characteristics.v1";
pub const HANDLER_PAIRED: &str = "continuous.soulbond.paired-grant.v1";
pub const HANDLER_CONDITIONAL: &str = "continuous.characteristics.fixed-public-state.v1";
pub const HANDLER_CONDITIONAL_V2: &str = "continuous.characteristics.fixed-public-state.v2";
pub const HANDLER_PUBLIC_STATE_KEYWORDS: &str =
    "continuous.characteristics.public-state-keywords.v1";
pub const HANDLER_FIXED_SETTING_V1: &str = "continuous.characteristics.fixed-public-setting.v1";
pub const HANDLER_FIXED_SETTING_V2: &str = "continuous.characteristics.fixed-public-setting.v2";
pub const HANDLER_KEYWORD_GRANT: &str = "continuous.ability.fixed-query-keyword-grant.v1";
pub const HANDLER_COMMANDER_KEYWORD_GRANT: &str = "continuous.ability.commander-keyword-grant.v1";
pub const HANDLER_DISJOINT_NEGATIVE_GRANT: &str =
    "continuous.ability.disjoint-negative-keyword-grant.v1";
pub const HANDLER_OPPONENT_KEYWORD_PROHIBITION: &str =
    "continuous.ability.opponent-keyword-prohibition.v1";
pub const HANDLER_FIXED_QUERY_PROTECTION_GRANT: &str =
    "continuous.ability.fixed-query-protection-grant.v2";
pub const HANDLER_FIXED_QUERY_ABILITY_GRANT: &str = "continuous.ability.fixed-query-grant.v1";
pub const HANDLER_FIXED_QUERY_CHAR_GRANT: &str = "continuous.characteristics.fixed-query-grant.v1";
pub const HANDLER_FIXED_QUERY_CHAR_PROTECTION_GRANT: &str =
    "continuous.characteristics.fixed-query-protection-grant.v2";
pub const HANDLER_CHOSEN_DESIGNATION: &str = "continuous.characteristics.chosen-designation.v1";
pub const HANDLER_SELF_QUERY_MODIFIER: &str = "ability.static.query-characteristic-modifier.v1";
pub const HANDLER_PT_DEF: &str = "ability.static.query-power-toughness-definition.v1";
pub const HANDLER_CONDITIONAL_TYPE_REMOVAL: &str =
    "continuous.characteristics.conditional-creature-type-removal.v1";
pub const HANDLER_LEVELER_BANDS: &str = "continuous.characteristics.leveler-bands.v1";
pub const HANDLER_COMPONENT_SCOPE: &str = "ability.static.component-scope.v1";
pub const HANDLER_BOUND_DECLARATION_RULES: &str = "ability.static.bound-declaration-rules.v1";
pub const HANDLER_DECLARATION_COMPONENT: &str = "ability.static.declaration-restriction-component.v1";
pub const HANDLER_DECLARATION_REQ_COMPONENT: &str =
    "ability.static.declaration-requirement-component.v1";
pub const HANDLER_BLOCK_CAPACITY_STATIC: &str = "ability.static.block-capacity.v1";
pub const HANDLER_BLOCK_CAPACITY_PUBLIC_STATE: &str = "continuous.block-capacity.public-state.v1";
pub const HANDLER_DEFENDER_PERMISSION_PUBLIC_STATE: &str =
    "continuous.defender-permission.public-state.v1";
pub const HANDLER_COMPOSITE_GRANT: &str = "continuous.characteristics.composite-grant.v1";
pub const HANDLER_UNLIMITED_HAND_SIZE: &str = "rule.cleanup.no-maximum-hand-size.v1";
pub const HANDLER_FIXED_HAND_SIZE_ADJUSTMENT: &str = "rule.cleanup.fixed-hand-size-adjustment.v1";
pub const HANDLER_TRIGGER_MULTIPLIER: &str = "ability.static.trigger-multiplier.v1";
pub const HANDLER_START_YOUR_ENGINES: &str = "ability.static.start-your-engines.v1";
pub const HANDLER_PRINTED_PROTECTION: &str = "ability.static.protection.v1";
pub const HANDLER_PRINTED_WARD: &str = "ability.trigger.ward.v1";
pub const HANDLER_PRINTED_WARD_NONMANA: &str = "ability.trigger.ward.fixed-nonmana.v1";
pub const HANDLER_PRINTED_WARD_SACRIFICE: &str = "ability.trigger.ward.fixed-sacrifice.v1";
pub const HANDLER_PRINTED_TOXIC: &str = "ability.static.toxic.v1";
pub const HANDLER_PRINTED_FLANKING: &str = "ability.trigger.flanking.v1";
pub const HANDLER_PRINTED_EXALTED: &str = "ability.trigger.exalted.v1";
pub const HANDLER_PRINTED_BUSHIDO: &str = "ability.trigger.bushido.v1";
pub const HANDLER_PRINTED_MENTOR: &str = "ability.trigger.mentor.v1";
pub const HANDLER_PRINTED_BATTLE_CRY: &str = "ability.trigger.battle_cry.v1";
pub const HANDLER_PRINTED_MELEE: &str = "ability.trigger.melee.v1";
pub const HANDLER_PRINTED_RAMPAGE: &str = "ability.trigger.rampage.v1";
pub const HANDLER_PRINTED_TRAINING: &str = "ability.trigger.training.v1";
pub const HANDLER_PRINTED_DETHRONE: &str = "ability.trigger.dethrone.v1";
pub const HANDLER_CHANGELING: &str = "ability.static.all-creature-types-characteristic-definition.v1";

pub const CAP_FIXED_ANTHEM: &str = "continuous.power_toughness.fixed_anthem";
pub const CAP_QUANTIFIED_ANTHEM: &str = "continuous.power_toughness.live_quantity";
pub const CAP_RECIPIENT_ANTHEM: &str = "continuous.power_toughness.recipient_quantity";
pub const CAP_SHARED_TYPE_ANTHEM: &str = "continuous.power_toughness.recipient_shared_type";
pub const CAP_SHARED_NAME_ANTHEM: &str = "continuous.power_toughness.recipient_shared_name";
pub const CAP_KEYWORD_GRANT: &str = "continuous.ability.fixed_query_keyword_grant";
pub const CAP_COMMANDER_DESIGNATION: &str = "state_query.commander.permanent_designation";
pub const CAP_FIXED_QUERY_GRANT: &str = "continuous.ability.fixed_query_grant";
pub const CAP_COMPOSITE_GRANT: &str = "continuous.ability.fixed_composite_grant";
pub const CAP_CHOSEN_DESIGNATION: &str = "continuous.characteristics.chosen_designation";
pub const CAP_UNLIMITED_HAND_SIZE: &str = "hand.cleanup.no_maximum";
pub const CAP_FIXED_HAND_SIZE_ADJUSTMENT: &str = "hand.cleanup.fixed_adjustment";
pub const CAP_ATTACHED_FIXED: &str = "continuous.attached.fixed_characteristics";
pub const CAP_QUALIFIED_ATTACHED: &str = "continuous.attached.qualified_characteristics";
pub const CAP_SOULBOND_GRANT: &str = "continuous.soulbond.paired_grant";
pub const CAP_SOULBOND_PAIRING: &str = "pairing.soulbond";
pub const CAP_CONDITIONAL: &str = "continuous.characteristics.fixed_public_state";
pub const CAP_CONDITIONAL_GRANT: &str = "continuous.ability.fixed_public_state_grant";
pub const CAP_CONDITIONAL_RECIPIENTS: &str = "continuous.characteristics.conditional_recipients";
pub const CAP_FIXED_SETTING: &str = "continuous.characteristics.fixed_public_setting";
pub const CAP_OPPONENT_KEYWORD_PROHIBITION: &str = "continuous.ability.opponent_keyword_prohibition";
pub const CAP_BOUND_DECLARATION_RULES: &str = "combat.declaration.bound_static_rules";
pub const CAP_DECLARATION_TYPED: &str = "combat.declaration.typed_components";
pub const CAP_DECLARATION_ALL_BLOCKERS: &str = "combat.requirement.bound_static_all_blockers";
pub const CAP_BLOCK_CAPACITY: &str = "combat.block.capacity";
pub const CAP_DEFENDER_PERMISSION: &str = "combat.attack.defender_permission";
pub const CAP_PROTECTION_DEBT: &str = "protection.typed.debt";
pub const CAP_HEXPROOF_QUALIFIED: &str = "target.protection.hexproof_qualified";
pub const CAP_WARD_GENERIC: &str = "trigger.keyword.ward.fixed_generic";
pub const CAP_WARD_NONMANA: &str = "trigger.keyword.ward.fixed_nonmana";
pub const CAP_WARD_SACRIFICE: &str = "trigger.keyword.ward.fixed_sacrifice";
pub const CAP_TOXIC: &str = "damage.result.toxic";
pub const CAP_FLANKING: &str = "combat.trigger.flanking";
pub const CAP_EXALTED: &str = "combat.trigger.exalted";
pub const CAP_BUSHIDO: &str = "combat.trigger.bushido";
pub const CAP_MENTOR: &str = "counter.producer.mentor";
pub const CAP_BATTLE_CRY: &str = "combat.trigger.battle_cry";
pub const CAP_MELEE: &str = "combat.trigger.melee";
pub const CAP_RAMPAGE: &str = "combat.trigger.rampage";
pub const CAP_TRAINING: &str = "counter.producer.training";
pub const CAP_DETHRONE: &str = "counter.producer.dethrone";
pub const CAP_QUERY_COUNT_MODIFIER: &str = "continuous.characteristics.query_count_modifier";
pub const CAP_PT_DEF: &str = "continuous.characteristics.query_power_toughness_definition";
pub const CAP_CONDITIONAL_TYPE_REMOVAL: &str =
    "continuous.characteristics.conditional_creature_type_removal";
pub const CAP_LEVELER_BANDS: &str = "continuous.characteristics.leveler_bands";
pub const CAP_CHANGELING: &str = "continuous.characteristics.changeling";
pub const CAP_BASIC_LAND_TYPE_ADDITION: &str = "continuous.basic_land_type.fixed_addition";
pub const CAP_BASIC_LAND_TYPE_CREATURE_ADDITION: &str = "continuous.basic_land_type.creature_addition";
pub const CAP_BASIC_LAND_TYPE_ADD_ALL_LANDS: &str = "continuous.basic_land_type.add_all_lands";
pub const CAP_CONTROLLER_EXPERIENCE: &str = "continuous.characteristics.controller_experience_stats";
pub const CAP_QTY_CONTROLLER_EXPERIENCE: &str = "quantity_expression.controller_experience";

pub const TEMPLATE_CHANGELING: &str = "changeling-all-creature-types-characteristic-definition-v1";
pub const TEMPLATE_PRINTED_KEYWORDS: &str = "printed-keyword-list-v1";

/// One printed clause protects the controller and separately scoped permanent sets.
pub fn lower_player_and_permanent_hexproof(
    ctx: &LoweringContext<'_>, ability: &AbilityIR,
    hooks: &ContinuousHooks,
) -> LoweringResult<Option<(AbilityKind, Vec<AbilityKind>)>> {
    use np_card_program::artifacts::{ControllerRelation, Keyword, ObjectPredicate, PlayerTargetProtection};
    use np_card_program::artifacts::continuous::RecipientBinding;
    use np_game_types::object::Zone;
    let invalid = || LoweringError::native("unsupported controller and permanent hexproof pair");
    if ability.template_id() == Some("controller-turn-player-and-source-hexproof-v1") {
        use np_card_program::artifacts::quantity::PublicCondition;
        use serde_json::json;
        ctx.require_version(6, "controller's turn hexproof")?;
        require_static_shell(ability, EVENT_EVALUATE)?;
        common::require_capabilities(ability, &[
            "target.player.static_hexproof_shroud", "target.protection.hexproof_permanent",
            "continuous.characteristics.fixed_public_state", CAP_KEYWORD_GRANT,
        ])?;
        let condition = json!({"amount":null,"counter_name":null,"kind":"controller_turn","schema_version":1});
        if ability.handlers.as_slice() != [
            json!({"event":EVENT_EVALUATE,"handler_id":"ability.static.controller-turn-player-hexproof.v1",
                "keyword":"hexproof","schema_version":1,"source_condition":condition.clone()}),
            json!({"event":EVENT_EVALUATE,"handler_id":"continuous.characteristics.fixed-public-state.v1",
                "modifier":{"add_abilities":["Hexproof"],"power":0,"toughness":0},"schema_version":1,
                "source_condition":condition,"target":{"exclude_source":false,"kind":"source",
                    "predicate":null,"target_controller":null,"types_all":[]}}),
        ] {
            return Err(invalid());
        }
        let grant = common::build_envelope(
            ctx,
            common::source_object_recipient(),
            np_card_program::layer_spec::Modifier {
                keywords: vec![Keyword::Hexproof], ..Default::default()
            },
            common::ContinuousQualifiers {
                condition: Some(PublicCondition::ControllerTurn), ..Default::default()
            },
        )?;
        return Ok(Some((
            AbilityKind::ControllerPlayerTargetProtection {
                protection: PlayerTargetProtection::HexproofDuringControllerTurn,
            },
            vec![grant],
        )));
    }
    let base = ObjectPredicate {
        zones: vec![Zone::Battlefield], controller:ControllerRelation::ContextController,
        ..Default::default()
    };
    let expected = match ability.template_id() {
        Some("controller-player-human-hexproof-v1") => vec![ObjectPredicate {
            subtypes_any:vec!["human".into()], ..base
        }],
        Some("controller-player-planeswalker-creature-hexproof-v1") => vec![
            ObjectPredicate {types_all:vec![CardType::Planeswalker], ..base.clone()},
            ObjectPredicate {types_all:vec![CardType::Creature], exclude_source:true, ..base},
        ],
        _ => return Ok(None),
    };
    ctx.require_version(6, "controller and permanent protection")?;
    require_static_shell(ability, EVENT_EVALUATE)?;
    common::require_capabilities(ability, &["target.player.static_hexproof_shroud",
        "target.protection.hexproof_permanent", CAP_KEYWORD_GRANT])?;
    if ability.handlers.len() != expected.len() + 1 {
        return Err(invalid());
    }
    let mut single = ability.clone();
    single.handlers = vec![ability.handlers[0].clone()];
    let Some(player @ AbilityKind::ControllerPlayerTargetProtection {
        protection: PlayerTargetProtection::Hexproof,
    }) = lower_continuous(ctx, &single, hooks)? else { return Err(invalid()) };
    let mut grants = vec![];
    for (handler,predicate) in ability.handlers[1..].iter().zip(expected) {
        if handler["handler_id"] != HANDLER_KEYWORD_GRANT
            || handler["modifier"] != serde_json::json!({"add_abilities":["Hexproof"]})
            || handler["condition"]["target_controller"] != "source_controller"
        {
            return Err(invalid());
        }
        single.handlers = vec![handler.clone()];
        let grant = lower_continuous(ctx, &single, hooks)?.ok_or_else(invalid)?;
        if !matches!(&grant, AbilityKind::Continuous {modifier}
            if matches!(&modifier.recipients, RecipientBinding::Battlefield {predicate:actual} if actual == &predicate)
                && modifier.modifier.keywords == [Keyword::Hexproof])
        {
            return Err(invalid());
        }
        grants.push(grant);
    }
    Ok(Some((player,grants)))
}

pub fn lower_absolute_attached_restraint(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    hooks: &ContinuousHooks,
) -> LoweringResult<(Option<AbilityKind>, AbilityKind)> {
    use np_card_program::artifacts::{UntapStepRule, UntapStepRuleKind};
    use serde_json::json;
    let invalid = || LoweringError::native("unsupported absolute attached untap restraint");
    require_static_shell(ability, EVENT_EVALUATE)?;
    common::require_capabilities(ability, &[
        "untap.permission.attached_static_restraint",
        "untap.step.static_participation",
    ])?;
    let (types, subtypes) = common::source_face_types(ctx)?;
    if ctx.schema_version < 6 || !types.iter().any(|t| t == "enchantment")
        || !subtypes.iter().any(|s| s == "aura")
        || !ability.modes.is_empty()
    {
        return Err(invalid());
    }
    let (last, rest) = ability.handlers.split_last().ok_or_else(invalid)?;
    if last != &json!({
      "event": "characteristics.evaluate",
      "fragment": {
        "kind": "attached_untap_restraint",
        "value": {
          "mode": "all_untaps",
          "schema_version": 1,
          "types_all": [
            "creature"
          ]
        }
      },
      "handler_id": "ability.static.attached-untap-restraint.v1",
      "schema_version": 1
    }) {
        return Err(invalid());
    }
    let primary = match rest {
        [] => None,
        [modifier] if modifier == &json!({
          "event": "characteristics.evaluate",
          "handler_id": "continuous.characteristics.fixed-public-setting.v1",
          "modifier": {
            "add_abilities": [],
            "add_ability_fragments": [],
            "add_rules_text": [],
            "base_power": null,
            "base_toughness": null,
            "color_operations": [],
            "power": 0,
            "quantity": null,
            "quantity_power": 0,
            "quantity_toughness": 0,
            "remove_abilities": [],
            "remove_all_abilities": true,
            "toughness": 0,
            "type_operations": []
          },
          "schema_version": 1,
          "target": {
            "controller": null,
            "exclude_source": false,
            "kind": "attached",
            "predicate": {
              "colors_all": [],
              "colors_any": [],
              "controller": null,
              "exclude_ref": null,
              "excluded_types": [],
              "include_phased_out": false,
              "keywords_all": [],
              "known_to_actor": null,
              "owner": null,
              "subtypes_all": [],
              "supertypes_all": [],
              "tapped": null,
              "token": null,
              "types_all": [
                "creature"
              ],
              "types_any": [],
              "zones": [
                "battlefield"
              ]
            }
          }
        }) => {
            let mut single = ability.clone();
            single.handlers = vec![modifier.clone()];
            Some(lower_continuous(ctx, &single, hooks)?.ok_or_else(invalid)?)
        }
        _ => return Err(invalid()),
    };
    Ok((primary, AbilityKind::UntapStepRule {
        rule: UntapStepRule::new(UntapStepRuleKind::ProhibitAttachedCreatureAlways),
    }))
}

/// Dispatch continuous abilities for both `continuous` (changeling, printed protection,
/// qualified hexproof, self-query modifiers) and `characteristics.evaluate` (anthems,
/// public-query & recipient-quantity anthems, attached, paired, conditional, `EquipGrant`,
/// chosen designation, `leveler-bands-v1`, and unlimited hand size).
pub fn lower_continuous(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    hooks: &ContinuousHooks,
) -> LoweringResult<Option<AbilityKind>> {
    if let Some(definition) = static_effects::characteristic_definition::lower_source_characteristic_definition(ctx, ability)? {
        return Ok(Some(definition));
    }

    if let Some(binding) = np_lower_cost_rules::chosen_entry_type::lower(ctx, ability, false)? {
        return Ok(Some(binding));
    }
    if let [handler] = ability.handlers.as_slice()
        && handler.get("handler_id").and_then(Value::as_str) == Some("rule.player.match-outcome-restriction.v1")
    {
        require_static_shell(ability, EVENT_EVALUATE)?;
        if ctx.schema_version != 6 || !ability.modes.is_empty()
            || !ability.has_capability("rule.player.static_match_outcome_restriction")
        {
            return Err(LoweringError::native("invalid static match outcome restriction"));
        }
        let map = common::require_handler(
            handler, "rule.player.match-outcome-restriction.v1", 1, EVENT_EVALUATE,
            &["handler_id", "schema_version", "event", "kind"],
        )?;
        return match map["kind"].as_str() {
            Some("controller_cannot_lose") => Ok(Some(AbilityKind::ControllerCannotLose)),
            Some("controller_cannot_win") => Ok(Some(AbilityKind::ControllerCannotWin)),
            _ => Err(LoweringError::native("unsupported match outcome restriction")),
        };
    }
    if let Some(kind) = np_lower_cost_rules::costs::lower_first_face_down_creature_reduction(ctx, ability)? {
        return Ok(Some(kind));
    }
    if let Some(kind) = static_effects::nonowner::lower(ctx, ability)? {
        return Ok(Some(kind));
    }
    if let Some(kind) = player_protection::lower(ctx, ability)? {
        return Ok(Some(kind));
    }
    if let Some(kind) = saga_read_ahead::lower(ctx, ability)? {
        return Ok(Some(kind));
    }
    if let Some(kind) = adapters::lower_enchanted_equipment(ctx, ability, hooks)? {
        return Ok(Some(kind));
    }
    for handler in &ability.handlers {
        let grants_assignment = handler.get("modifier")
            .and_then(|m| m.get("add_ability_fragments")).and_then(Value::as_array)
            .is_some_and(|fragments| fragments.iter().any(|f| {
                f.get("kind").and_then(Value::as_str) == Some("as_unblocked_assignment")
            }));
        if grants_assignment && (ctx.schema_version < 6
            || !ability.has_capability("combat.damage.assignment.as_unblocked")
            || !matches!(handler.get("handler_id").and_then(Value::as_str),
                Some("continuous.attached.fixed-characteristics.v1" |
                    "continuous.ability.fixed-query-grant.v1" |
                    "continuous.as-unblocked-assignment.public-state.v1")))
        {
            return Err(LoweringError::native("unsupported as-unblocked grant frame"));
        }
    }
    if ability.handlers.iter().any(hooks.enlist_is_static_handler) {
        return (hooks.enlist_lower_static)(ctx, ability).map(Some);
    }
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
        if let Some(kind) = lower_printed_keyword_handlers(ctx, ability, hooks)? {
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
            let rule = np_lower_layouts::layouts_extra::type_lines::lower_trigger_participation_v2_handler(
                &ability.handlers[0],
                ctx.schema_version,
            )?;
            if rule.required_faction
                == Some(np_card_program::artifacts::TriggerMultiplierFaction::Mardu)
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
            use np_card_program::artifacts::{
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
    if let Some(kind) = conditional_flash::lower_keyword(ctx, ability)? {
        return Ok(Some(kind));
    }
    if ability.active_zone == "graveyard" {
        return graveyard::lower_graveyard_continuous(ctx, ability, hooks).map(Some);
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
        if ids.iter().any(|id| id == anthem::HANDLER_CONDITIONAL_CHOSEN_DESIGNATION) {
            return anthem::lower_split_chosen_designation(ctx, ability, hooks).map(Some);
        }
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
            return adapters::lower_paired_attached_declaration(ctx, ability, hooks).map(Some);
        }
        if ability.handlers.len() == 2
            && ids[0] == HANDLER_ATTACHED
            && ids[1] == HANDLER_CONDITIONAL
        {
            return adapters::lower_paired_attached_conditional(ctx, ability, hooks).map(Some);
        }
        return lower_conditional_group(ctx, ability, hooks).map(Some);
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
        (public_state_color::HANDLER, 1) => adapters::lower_public_state_color(ctx, ability, handler, hooks).map(Some),
        ("continuous.characteristics.linked-player-protection.v1", 1) => {
            use np_card_program::artifacts::continuous::RecipientBinding;
            use np_card_program::artifacts::protection::ProtectionQuality;
            ctx.require_version(6, "chosen player protection")?;
            common::require_handler(handler, handler_id, 1, EVENT_EVALUATE,
                &["schema_version", "event", "handler_id"])?;
            common::require_capabilities(ability, &["protection.typed.debt", "zone.entry.public_designation"])?;
            let (types, _) = common::source_face_types(ctx)?;
            if ability.template_id() != Some("linked-entry-player-protection-v1")
                || !types.iter().any(|kind| kind == "creature")
            {
                return Err(LoweringError::native("unsupported chosen player protection"));
            }
            common::build_envelope(
                ctx, RecipientBinding::SourceObject { predicate: common::bare_creature_predicate() },
                common::empty_modifier(),
                common::ContinuousQualifiers {
                    protection: vec![ProtectionQuality::SourceEntryPlayer],
                    ..Default::default()
                },
            ).map(Some)
        }
        ("continuous.anthem.subtype-goad.v1", 1) =>
            anthem::lower_subtype_goad_anthem(ctx, ability, handler).map(Some),
        (anthem::HANDLER_DRAWN_THIS_TURN, 1) =>
            anthem::lower_drawn_this_turn_anthem(ctx, ability, handler).map(Some),
        ("continuous.attached.source-chosen-color-protection.v1", 1)
        | ("continuous.attached.source-chosen-color-protection.v2", 2) => {
            use np_card_program::artifacts::continuous::RecipientBinding;
            use np_card_program::artifacts::protection::ProtectionQuality;
            ctx.require_version(6, "chosen color Aura protection")?;
            let retains_existing = version == 2;
            let template = if retains_existing {
                common::require_capabilities(ability, &["protection.attachment.source_chosen_color_retention"])?;
                "continuous-attached-source-chosen-color-retention-v2"
            } else {
                common::require_capabilities(ability, &[
                    "protection.attachment.source_aura_exception",
                    "protection.attachment.source_chosen_color",
                ])?;
                "continuous-attached-source-chosen-color-protection-v1"
            };
            let (types, subtypes) = common::source_face_types(ctx)?;
            if ability.template_id() != Some(template)
                || types != ["enchantment"] || subtypes != ["aura"]
                || handler_obj.len() != 4
                || handler_obj.get("subject").and_then(Value::as_str) != Some("source_attached_creature")
            {
                return Err(LoweringError::native("unsupported chosen color Aura protection"));
            }
            common::build_envelope(
                ctx,
                RecipientBinding::AttachedObject { predicate: common::bare_creature_predicate() },
                common::empty_modifier(),
                common::ContinuousQualifiers {
                    protection: vec![if retains_existing {
                        ProtectionQuality::AttachedSourceChosenColorRetainExisting
                    } else {
                        ProtectionQuality::AttachedSourceChosenColor
                    }],
                    ..Default::default()
                },
            ).map(Some)
        }
        ("ability.static.crew-and-saddle-power-bonus.v1", 1) if ctx.schema_version >= 6 => {
            common::require_capabilities(ability, &["activation.saddle.fixed_power_bonus"])?;
            let map = common::require_handler(
                handler, handler_id, 1, EVENT_EVALUATE,
                &["handler_id", "event", "fragment", "schema_version"],
            )?;
            let value = common::parse_fragment(
                &map["fragment"], "crew_power_bonus", "unsupported pilot bonus",
            )?;
            let (types, _) = common::source_face_types(ctx)?;
            if !types.iter().any(|t| t == "creature")
                || value != &serde_json::json!({"schema_version": 2, "amount": 2, "saddle_mounts": true})
            {
                return Err(LoweringError::native("unsupported self crew and saddle bonus"));
            }
            use np_card_program::artifacts::continuous::{GrantedAbility, RecipientBinding};
            common::build_envelope(
                ctx,
                RecipientBinding::SourceObject { predicate: common::bare_creature_predicate() },
                common::empty_modifier(),
                common::ContinuousQualifiers {
                    granted_abilities: vec![GrantedAbility::CrewPowerBonus { amount: 2, saddle_mounts: true }],
                    ..Default::default()
                },
            ).map(Some)
        }
        ("continuous.attached.combat-counterpart-first-strike.v1"
            | "ability.static.enchanted-player-attack.v1"
            | "continuous.characteristics.enchanted-player.v1", 1) => {
            attachment::lower_relationship_grant(ctx, ability, handler, handler_id).map(Some)
        }
        (HANDLER_CONDITIONAL, 1) if ctx.schema_version >= 3 => {
            lower_conditional(ctx, ability, handler, hooks).map(Some)
        }
        (HANDLER_CONDITIONAL_V2, 2) if ctx.schema_version >= 6 => {
            lower_conditional_grant_v2(ctx, ability, handler, hooks).map(Some)
        }
        (HANDLER_PUBLIC_STATE_KEYWORDS, 7) if ctx.schema_version >= 6 => {
            lower_public_state_keywords_v7(ctx, ability, handler, hooks).map(Some)
        }
        ("continuous.characteristics.cross-zone-type-addition.v1"
            | "continuous.characteristics.cross-zone-chosen-creature-type.v1", 1)
            if ctx.schema_version >= 6 =>
        {
            conditionals::lower_cross_zone_addition(ctx, ability, handler, handler_id).map(Some)
        }
        ("continuous.characteristics.controlled-chosen-subtype.v1", 1) if ctx.schema_version >= 6 =>
            static_effects::characteristic_definition::lower_battlefield_chosen_type(ctx, ability, handler).map(Some),
        (HANDLER_FIXED_SETTING_V1, 1) => {
            adapters::lower_fixed_setting(ctx, ability, handler, false, hooks).map(Some)
        }
        ("continuous.characteristics.type-replacement-grant.v2", 2) if ctx.schema_version >= 6 => {
            adapters::lower_type_replacement_grant(ctx, ability, handler, hooks).map(Some)
        }
        ("continuous.ability.combat-counterpart-lifelink.v1", 1) =>
            grants::lower_combat_counterpart_lifelink(ctx, ability, handler).map(Some),
        ("continuous.characteristics.fixed-aura-count-setting.v3", 3) =>
            adapters::lower_aura_count_setting(ctx, ability, handler, hooks).map(Some),
        ("continuous.as-unblocked-assignment.public-state.v1", 4) =>
            conditionals::lower_as_unblocked_attacking_grant(ctx, ability, handler, hooks).map(Some),
        (HANDLER_FIXED_SETTING_V2, 2) => adapters::lower_fixed_setting(ctx, ability, handler, true, hooks).map(Some),
        ("continuous.characteristics.fixed-opponent-base-toughness.v1", 1) =>
            static_effects::lower_opponent_base_toughness(ctx, ability, handler).map(Some),
        ("continuous.characteristics.linked-color-protection.v1", 1) => {
            use np_card_program::artifacts::protection::ProtectionQuality;
            ctx.require_version(6,"source entry color protection")?;
            common::require_capabilities(ability, &[
                "continuous.characteristics.linked_entry_color_protection",
                "protection.typed.debt", "zone.entry.public_designation",
            ])?;
            let (types, _) = common::source_face_types(ctx)?;
            if handler_obj.len() != 3 || !types.iter().any(|ty| ty == "creature")
                || ability.template_id() != Some("linked-entry-color-protection-v1")
                || !ctx.program.abilities.iter().any(|entry| {
                    entry.resolved_face_id() == ability.resolved_face_id()
                        && entry.handlers.as_slice() == [serde_json::json!({
                            "event":"zone.change", "designation":"color", "schema_version":1,
                            "handler_id":"replacement.zone.entry-designation.v1"
                        })] && entry.has_capability("zone.entry.public_designation")
                })
            {
                return Err(LoweringError::native("unbound or malformed source entry color protection"));
            }
            common::build_envelope(ctx, common::source_object_recipient(), common::empty_modifier(),
                common::ContinuousQualifiers {
                    protection: vec![ProtectionQuality::SourceEntryColor], ..Default::default()
                }).map(Some)
        }
        (HANDLER_QUALIFIED_ATTACHED, 1) => {
            adapters::lower_qualified_attached(ctx, ability, handler, hooks).map(Some)
        }
        (HANDLER_ATTACHED_CONTROL, 1) => adapters::lower_attached_control(ctx, ability, handler, hooks).map(Some),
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
        (declarations::LANDWALK_PERMISSION | declarations::BOUNDED_BLOCK, 1) => {
            declarations::lower_block_permission(ctx, ability, handler, handler_id, hooks)
                .map(|modifier| Some(AbilityKind::QualifiedContinuous { modifier }))
        }
        (HANDLER_BOUND_DECLARATION_RULES, 1) => {
            if ctx.schema_version >= 6
                && handler_obj
                    .get("fragment")
                    .and_then(|f| f.get("value"))
                    .and_then(|v| v.get("scope"))
                    .is_some()
            {
                lower_bound_declaration_rules_member(ctx, ability, handler, hooks)
                    .map(|modifier| Some(AbilityKind::QualifiedContinuous { modifier }))
            } else {
                lower_bound_declaration_rules(ctx, ability, handler, hooks).map(Some)
            }
        }
        (HANDLER_DECLARATION_COMPONENT, 1) if ctx.schema_version >= 6 => {
            lower_attached_declaration_component_member(ctx, ability, handler, hooks)
                .map(|modifier| Some(AbilityKind::QualifiedContinuous { modifier }))
        }
        (HANDLER_DECLARATION_REQ_COMPONENT, 1) if ctx.schema_version >= 6 => {
            let mut members =
                lower_declaration_requirement_component_members(ctx, ability, handler, hooks)?;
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
            lower_composite_grant(ctx, ability, handler, hooks).map(Some)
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
            lower_chosen_anthem(ctx, ability, handler, hooks).map(Some)
        }
        (HANDLER_UNLIMITED_HAND_SIZE, 1) if ctx.schema_version >= 5 => {
            lower_unlimited_hand_size(ctx.schema_version, ability, handler).map(Some)
        }
        ("rule.cleanup.fixed-hand-size-setting.v1", 1) => {
            use np_card_program::artifacts::EntryRule;

            if ctx.schema_version < 6 || !ability.modes.is_empty()
                || !ability.has_capability(CAP_FIXED_HAND_SIZE_ADJUSTMENT)
                || !ability.has_coverage("runtime_static_handler")
            {
                return Err(LoweringError::native("unsupported fixed cleanup hand-size scope"));
            }
            let map = common::require_handler(handler, handler_id, 1, EVENT_EVALUATE,
                &["handler_id", "event", "schema_version", "spec"])?;
            if map["spec"] == serde_json::json!({"amount": 2, "schema_version": 1}) {
                return Ok(Some(AbilityKind::FixedHandSize { maximum: 2 }));
            }
            if map["spec"] == serde_json::json!({"amount":20,"schema_version":1}) {
                return Ok(Some(AbilityKind::FixedHandSize { maximum: 20 }));
            }
            if let Some(maximum) = map["spec"]["amount"].as_u64()
                .and_then(|value| u16::try_from(value).ok()).filter(|size| matches!(*size, 8 | 10))
                && map["spec"] == serde_json::json!({"amount":maximum,"schema_version":1})
            {
                let line = ability.source_line().and_then(|line| line.checked_sub(1))
                    .ok_or_else(|| LoweringError::native("fixed hand size lacks the printed source line"))?;
                let text = ctx.face.filter(|face| !face.oracle_text.is_empty())
                    .map_or(ctx.record.oracle_text.as_str(), |face| face.oracle_text.as_str());
                let expected = if maximum == 8 { "Your maximum hand size is eight." }
                    else { "Your maximum hand size is ten." };
                if text.lines().nth(line as usize) != Some(expected) {
                    return Err(LoweringError::native("fixed hand size differs from the printed player rule"));
                }
                return Ok(Some(AbilityKind::FixedHandSize { maximum }));
            }
            let invalid = || LoweringError::native("unsupported linked opponent hand size setting");
            if map["spec"] != serde_json::json!({
                "amount": 4, "player_scope": "linked_opponent", "schema_version": 2
            }) {
                return Err(invalid());
            }
            common::require_capabilities(ability, &["zone.entry.public_designation"])?;
            let mut entries = ctx.program.abilities.iter().filter(|entry| {
                entry.resolved_face_id() == ability.resolved_face_id()
                    && entry.handlers.iter().any(|handler| {
                        handler["handler_id"] == "replacement.zone.linked-entry-opponent.v1"
                    })
            });
            let entry = entries.next().ok_or_else(invalid)?;
            if entries.next().is_some()
                || entry.requires_arbiter || entry.trust_level != "trusted" || !entry.modes.is_empty()
                || !matches!(
                    (hooks.lower_entry_rules)(&ctx.for_ability(entry)?, entry)?.as_deref(),
                    Some([AbilityKind::Entry {
                        rule: EntryRule::ChooseOpponent {
                            changes_entry_controller: false, counter_per_controlled_creature: None,
                        },
                    }])
                )
            {
                return Err(invalid());
            }
            Ok(Some(AbilityKind::LinkedOpponentHandSize { amount: 4 }))
        }
        (HANDLER_FIXED_HAND_SIZE_ADJUSTMENT, 1) => {
            lower_fixed_hand_size_adjustment(ability, handler).map(Some)
        }
        ("ability.static.crew-power-bonus.v1" | "ability.static.crew-toughness-contribution.v1", 1)
            if ctx.schema_version >= 6 =>
        {
            use np_card_program::artifacts::continuous::{GrantedAbility, RecipientBinding};
            let map = common::require_handler(handler, handler_id, 1, EVENT_EVALUATE,
                &["handler_id", "event", "schema_version", "fragment"])?;
            let (types, _) = common::source_face_types(ctx)?;
            if !types.iter().any(|ty| ty == "creature") {
                return Err(LoweringError::native("crew contribution requires a creature source"));
            }
            let grant = if handler_id == "ability.static.crew-power-bonus.v1" {
                common::require_capabilities(ability, &["activation.crew.fixed_power_bonus"])?;
                if map["fragment"] != serde_json::json!({
                    "kind":"crew_power_bonus","value":{"schema_version":1,"amount":2}
                }) {
                    return Err(LoweringError::native("unsupported crew bonus"));
                }
                GrantedAbility::CrewPowerBonus { amount: 2, saddle_mounts: false }
            } else {
                common::require_capabilities(ability, &["activation.crew.toughness_contribution"])?;
                if map["fragment"] != serde_json::json!({
                    "kind":"crew_toughness_contribution","value":{"schema_version":1,"saddle_mounts":false}
                }) {
                    return Err(LoweringError::native("unsupported crew toughness contribution"));
                }
                GrantedAbility::CrewWithToughness
            };
            common::build_envelope(ctx, RecipientBinding::SourceObject {
                predicate: common::bare_creature_predicate()
            }, common::empty_modifier(), common::ContinuousQualifiers {
                granted_abilities: vec![grant], ..Default::default()
            }).map(Some)
        }
        ("continuous.keyword.nontoken-riot-grant.v1" | "continuous.keyword.other-spider-riot-grant.v1", 1)
            if ctx.schema_version >= 6 =>
        {
            use np_card_program::artifacts::{ControllerRelation, Keyword};
            use np_card_program::artifacts::continuous::RecipientBinding;
            common::require_handler(handler, handler_id, 1, EVENT_EVALUATE,
                &["event", "handler_id", "schema_version"])?;
            let mut predicate = common::bare_creature_predicate();
            predicate.controller = ControllerRelation::ContextController;
            let grant = if handler_id == "continuous.keyword.nontoken-riot-grant.v1" {
                predicate.token = Some(false);
                "continuous.ability.nontoken_riot_grant"
            } else {
                predicate.exclude_source = true;
                predicate.subtypes_any = vec!["spider".into()];
                "continuous.ability.other_spider_riot_grant"
            };
            common::require_capabilities(ability, &[grant, "counter.producer.riot", "counter.placement.prohibition.static"])?;
            common::build_envelope(ctx, RecipientBinding::Battlefield { predicate },
                common::build_modifier(0, 0, vec![Keyword::Riot], &[], &[])?,
                Default::default()).map(Some)
        }
        ("continuous.ability.owned-off-battlefield-flash.v1", 1) if ctx.schema_version >= 6 => {
            common::require_handler(handler, handler_id, 1, EVENT_EVALUATE,
                &["event", "handler_id", "schema_version"])?;
            common::require_capabilities(ability, &["continuous.ability.owned_off_battlefield_flash"])?;
            Ok(Some(AbilityKind::OwnedCreatureFlash))
        }
        ("continuous.characteristics.controlled-enchantment-animation.v1", 1) if ctx.schema_version >= 6 => {
            use np_card_program::artifacts::{CardType, ControllerRelation, ObjectPredicate};
            use np_card_program::artifacts::quantity::{ConditionSubject, PublicCondition,
                QueryDomain, QueryQuantity, QueryReduction};
            let m = common::require_handler(handler, handler_id, 1, EVENT_EVALUATE,
                &["event","handler_id","schema_version","source_condition"])?;
            common::require_capabilities(ability, &["continuous.characteristics.controlled_enchantment_animation",
                "continuous.characteristics.fixed_public_setting", CAP_CONDITIONAL])?;
            let expected = PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                minimum: 5,
                quantity: QueryQuantity {
                    domain: QueryDomain::Battlefield,
                    reduction: QueryReduction::Count,
                    predicate: ObjectPredicate {
                        controller:ControllerRelation::ContextController,
                        zones: vec![np_game_types::object::Zone::Battlefield],
                        types_all:vec![CardType::Enchantment], ..Default::default()
                    },
                },
            };
            if conditionals::lower_continuous_public_condition(&m["source_condition"], ctx.schema_version, false)? != expected {
                return Err(LoweringError::native("unsupported enchantment animation threshold"));
            }
            Ok(Some(AbilityKind::ControlledEnchantmentAnimation))
        }
        ("continuous.characteristics.fixed-controlled-aura-recipient-setting.v1", 1)
            if ctx.schema_version >= 6 =>
        {
            use np_card_program::artifacts::{ControllerRelation, Keyword};
            use np_card_program::artifacts::continuous::{RecipientBinding, AttachedFormChange};
            let map = common::require_handler(handler, handler_id, 1, EVENT_EVALUATE,
                &["event","handler_id","schema_version","target","modifier"])?;
            common::require_capabilities(ability, &["continuous.characteristics.fixed_public_setting", "combat.block.flying"])?;
            let target = has_exact_keys(&map["target"], &["kind","controller","predicate","exclude_source"],
                "unsupported controlled Aura recipient")?;
            let mut predicate = common::bare_creature_predicate();
            predicate.controller = ControllerRelation::ContextController;
            predicate.exclude_source = true;
            let (parsed,guard) = query::lower_conditional_receiver(
                &target["predicate"], predicate.controller, true, ctx.schema_version, false)?;
            let m = has_exact_keys(&map["modifier"], common::ATTACHMENT_MODIFIER_KEYS, "controlled Aura setting")?;
            attachment::require_attachment_defaults(m, &["base_power","base_toughness"], "controlled Aura setting")?;
            if target["kind"].as_str() != Some("fixed_query") || target["controller"].as_str() != Some("source_controller")
                || target["exclude_source"].as_bool() != Some(true) || parsed != predicate || guard.is_some()
                || m["base_power"].as_i64() != Some(4) || m["base_toughness"].as_i64() != Some(4)
                || m["power"].as_i64() != Some(0) || m["toughness"].as_i64() != Some(0)
                || m["add_abilities"] != serde_json::json!(["Flying"]) || !attachment::is_empty_array(&m["add_ability_fragments"])
            { return Err(LoweringError::native("unsupported controlled Aura setting")); }
            common::build_envelope(ctx, RecipientBinding::SourceControlledAuraRecipient { predicate },
                common::build_modifier(0,0,vec![Keyword::Flying],&[],&[])?,
                common::ContinuousQualifiers {
                    form_changes: vec![AttachedFormChange::SetBasePowerToughness { base_power: 4, base_toughness: 4 }],
                    ..Default::default()
                }).map(Some)
        }
        ("continuous.characteristics.linked-exile-modifier.v1"
            | "continuous.characteristics.linked-exile-creature.v1", 1) if ctx.schema_version >= 6 =>
        {
            conditionals::lower_linked_exile_form(ctx, ability, handler, handler_id, hooks).map(Some)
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
            lower_shared_creature_type_anthem(ctx, ability, handler, hooks).map(Some)
        }
        (HANDLER_BASIC_LAND_TYPE_ADDITION, 1) if ctx.schema_version >= 6 => {
            adapters::lower_basic_land_type_addition(ctx, ability, handler, hooks).map(Some)
        }
        (HANDLER_BASIC_LAND_TYPE_ADD_ALL_LANDS, 1) if ctx.schema_version >= 6 => {
            lower_basic_land_type_add_all_lands(ctx, ability, handler).map(Some)
        }
        (HANDLER_BASIC_LAND_TYPE_SETTING, 1) if ctx.schema_version >= 6 => {
            adapters::lower_basic_land_type_setting(ctx, ability, handler, hooks).map(Some)
        }
        (HANDLER_CONTROLLER_EXPERIENCE, 1) if ctx.schema_version >= 6 => {
            lower_controller_experience(ctx, ability, handler).map(Some)
        }
        (static_effects::combat_assignment::HANDLER_TOUGHNESS_ASSIGNMENT_V1, 1)
            if ctx.schema_version >= 6 =>
        {
            use np_card_program::artifacts::{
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
            use np_card_program::artifacts::AttachedActivationScope;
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
            use np_card_program::artifacts::AttachedGoadSubtype;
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
            use np_card_program::artifacts::{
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
        ("ability.static.opponent-venture-limit.v1", 1) if ctx.schema_version >= 6 => {
            has_exact_keys(handler, &["event", "handler_id", "schema_version"],
                "opponent venture limit")?;
            if !ability.has_capability("variant.dungeon.venture_restriction")
                || ability.active_zone != "battlefield"
            {
                return Err(LoweringError::native("opponent venture limit requires a battlefield static source"));
            }
            Ok(Some(AbilityKind::OpponentVentureLimit))
        }
        (
            static_effects::prohibitions_static_ascend_init::HANDLER_CONTROLLER_PLAYER_TARGET_PROTECTION_V1,
            1,
        ) if ctx.schema_version >= 6 => {
            use np_card_program::artifacts::PlayerTargetProtection;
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
                    hooks,
                )
                .map(Some),
                (HANDLER_QUANTIFIED_ANTHEM, 1) if ctx.schema_version >= 6 => {
                    lower_public_query_anthem(ctx, ability, map).map(Some)
                }
                (HANDLER_RECIPIENT_ANTHEM, 1) if ctx.schema_version >= 6 => {
                    lower_recipient_quantity_anthem(ctx, ability, map).map(Some)
                }
                ("continuous.anthem.source-counter-total-query.v4", 4) if ctx.schema_version >= 6 => {
                    anthem::lower_source_total_counter_anthem(ctx, ability, map).map(Some)
                }
                (HANDLER_SOURCE_COUNTER_ANTHEM_V3, 3) if ctx.schema_version >= 6 => {
                    lower_source_counter_anthem_v3(ctx, ability, map).map(Some)
                }
                (HANDLER_SHARED_CREATURE_NAME_ANTHEM, 1) if ctx.schema_version >= 6 => {
                    lower_shared_creature_name_anthem(ctx, ability, map).map(Some)
                }
                (HANDLER_ATTACHED, 1) => {
                    if !adapters::is_attached_source(ctx, hooks)? {
                        (hooks.reject_role_token_host_ability)(ability)?;
                        return Err(LoweringError::native(
                            "unsupported attached characteristic descriptor or attachment form",
                        ));
                    }
                    adapters::lower_attached_like(
                        ctx,
                        ability,
                        map,
                        "source_attached_object",
                        &[CAP_ATTACHED_FIXED],
                        false,
                        true,
                        true,
                        true,
                        hooks,
                    )
                    .map(Some)
                }
                (HANDLER_PAIRED, 1) => {
                    if ctx.schema_version < 6 {
                        return Err(LoweringError::native(
                            "unsupported paired characteristic grant",
                        ));
                    }
                    adapters::lower_attached_like(
                        ctx,
                        ability,
                        map,
                        "source_pair",
                        &[CAP_SOULBOND_GRANT, CAP_SOULBOND_PAIRING],
                        true,
                        false,
                        false,
                        true,
                        hooks,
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
                        hooks,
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
                        hooks,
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
                        hooks,
                    )
                    .map(Some)
                }
                ("continuous.ability.counter-placement-keyword-grant.v1", 1) if ctx.schema_version >= 6 => {
                    grants::lower_counter_placement_hexproof(ctx, ability, map).map(Some)
                }
                (HANDLER_FIXED_QUERY_ABILITY_GRANT, 1) => {
                    lower_fixed_query_granted_ability(ctx, ability, handler, hooks).map(Some)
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
    use np_lowering_input::input::{CardProgram, CardRecord};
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
    fn static_match_outcomes_have_exact_scope_and_capability() {
        let (record, program) = test_ctx();
        let ctx = LoweringContext::new(&record, &program, 6);
        for (kind, expected) in [
            ("controller_cannot_lose", AbilityKind::ControllerCannotLose),
            ("controller_cannot_win", AbilityKind::ControllerCannotWin),
        ] {
            let mut ability = make_ability("rule.player.static_match_outcome_restriction", json!({
                "handler_id":"rule.player.match-outcome-restriction.v1",
                "event":EVENT_EVALUATE, "schema_version":1, "kind":kind
            }));
            ability.event = EVENT_EVALUATE.into();
            assert_eq!(lower_continuous(&ctx, &ability, &test_hooks()).unwrap(), Some(expected.clone()));
            let wire = serde_json::to_value(&expected).unwrap();
            assert_eq!(serde_json::from_value::<AbilityKind>(wire).unwrap(), expected);
            assert!(lower_continuous(&LoweringContext::new(&record,&program,5), &ability, &test_hooks()).is_err());
            let mut bad = ability.clone();
            bad.handlers[0]["extra"] = json!(false);
            assert!(lower_continuous(&ctx, &bad, &test_hooks()).is_err());
            ability.capability_dependencies.clear();
            assert!(lower_continuous(&ctx, &ability, &test_hooks()).is_err());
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
            lower_continuous(&ctx_v6, &quantity, &test_hooks()).unwrap(),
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
        assert!(lower_continuous(&ctx_v5, &quantity, &test_hooks()).is_err());

        let mut no_cap = quantity.clone();
        no_cap.capability_dependencies.clear();
        assert!(lower_continuous(&ctx_v6, &no_cap, &test_hooks()).is_err());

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
            lower_continuous(&ctx_v6, &global, &test_hooks()).unwrap(),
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
        assert!(lower_continuous(&ctx_v6, &creature_qty, &test_hooks()).is_ok());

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
        assert!(lower_continuous(&ctx_v6, &additional_food, &test_hooks()).is_ok());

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
        assert!(lower_continuous(&ctx_v6, &chatterfang, &test_hooks()).is_ok());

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
        assert!(lower_continuous(&ctx_v6, &visitation, &test_hooks()).is_ok());

        let jinnie = make_ability(
            CAP_TOKEN_CHOOSE_CREATURE_DEF,
            json!({
                "event": "token.create",
                "handler_id": "replacement.token.choose_creature_definition.v1",
                "schema_version": 1,
                "event_controller": "source_controller"
            }),
        );
        assert!(lower_continuous(&ctx_v6, &jinnie, &test_hooks()).is_ok());

        let manufactor = make_ability(
            CAP_TOKEN_PREDEFINED_ARTIFACT_SET,
            json!({
                "event": "token.create",
                "handler_id": "replacement.token.predefined-artifact-set.v1",
                "schema_version": 1,
                "event_controller": "source_controller"
            }),
        );
        assert!(lower_continuous(&ctx_v6, &manufactor, &test_hooks()).is_ok());
    }
}

#[cfg(test)]
mod player_target_protection_tests {
    use super::*;
    use np_lowering_input::input::{CardProgram, CardRecord};
    use np_card_program::artifacts::PlayerTargetProtection;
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
    fn opponent_venture_limit_requires_exact_handler_and_capability() {
        let (record, program) = test_ctx();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut ability = make_ability("hexproof");
        ability.handlers = vec![json!({
            "event": EVENT_EVALUATE, "schema_version": 1,
            "handler_id": "ability.static.opponent-venture-limit.v1"
        })];
        assert!(lower_continuous(&ctx, &ability, &test_hooks()).is_err());
        ability.capability_dependencies = vec!["variant.dungeon.venture_restriction".into()];
        assert_eq!(lower_continuous(&ctx, &ability, &test_hooks()).unwrap(), Some(AbilityKind::OpponentVentureLimit));
        assert!(lower_continuous(&LoweringContext::new(&record, &program, 5), &ability, &test_hooks()).is_err());
        ability.handlers[0]["count"] = json!(2);
        assert!(lower_continuous(&ctx, &ability, &test_hooks()).is_err());
    }

    #[test]
    fn dispatches_controller_player_target_protection_without_fallback() {
        let (record, program) = test_ctx();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        let hexproof = make_ability("hexproof");
        assert_eq!(
            lower_continuous(&ctx_v6, &hexproof, &test_hooks()).unwrap(),
            Some(AbilityKind::ControllerPlayerTargetProtection {
                protection: PlayerTargetProtection::Hexproof,
            })
        );

        let shroud = make_ability("shroud");
        assert_eq!(
            lower_continuous(&ctx_v6, &shroud, &test_hooks()).unwrap(),
            Some(AbilityKind::ControllerPlayerTargetProtection {
                protection: PlayerTargetProtection::Shroud,
            })
        );

        assert!(lower_continuous(&ctx_v5, &hexproof, &test_hooks()).is_err());
        assert!(lower_continuous(&ctx_v6, &make_ability("ward"), &test_hooks()).is_err());

        let mut no_cap = hexproof;
        no_cap.capability_dependencies.clear();
        assert!(lower_continuous(&ctx_v6, &no_cap, &test_hooks()).is_err());
    }
}

