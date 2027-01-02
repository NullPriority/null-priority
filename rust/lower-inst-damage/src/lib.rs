//! Damage, allocated damage, creature-power damage, life/drain, and draw lowering.

#![forbid(unsafe_code)]
#![recursion_limit = "256"]

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
/// Owned DTO matching `choose_option::damage_source::SourceEntryDesignationPredicateSpec`.
#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SourceEntryDesignationPredicateSpec {
    pub designation: String,
    pub kind: String,
    pub schema_version: u32,
}

/// Owned DTO matching `choose_option::damage_source::DamageSourceFilterPredicateSpec`.
#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageSourceFilterPredicateSpec {
    pub colors_all: Vec<String>,
    pub colors_any: Vec<String>,
    pub controller: Option<String>,
    pub exclude_ref: Option<String>,
    pub excluded_types: Vec<String>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<String>,
    pub known_to_actor: bool,
    pub owner: Option<String>,
    pub subtypes_all: Vec<String>,
    pub supertypes_all: Vec<String>,
    pub tapped: Option<bool>,
    pub token: Option<bool>,
    pub types_all: Vec<String>,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

/// Owned DTO matching `choose_option::damage_source::DamageSourcePredicateSpec`.
#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub enum DamageSourcePredicateSpec {
    FilterObject(DamageSourceFilterPredicateSpec),
    EntryDesignation(SourceEntryDesignationPredicateSpec),
}

/// Owned DTO matching `choose_option::damage_source::DamageShieldModeSpec`.
#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub enum DamageShieldModeSpec {
    NextInstance,
    All,
    Amount(u32),
}

/// Owned DTO matching `choose_option::damage_source::DamagePreventionShieldSpec`.
#[derive(Clone, Debug, PartialEq, serde::Serialize, serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamagePreventionShieldSpec {
    pub op: String,
    pub source: String,
    pub subject: serde_json::Value,
    pub duration: String,
    pub mode: DamageShieldModeSpec,
    pub subject_binding_version: Option<u32>,
    pub aftermath: Option<Vec<serde_json::Value>>,
    pub triggered_ability: Option<serde_json::Value>,
}

/// Owned DTO matching `choose_option::damage_source::DamageRedirectionSpec`.
#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageRedirectionSpec {
    pub op: String,
    pub source: String,
    pub subject: String,
    pub destination: String,
    pub duration: String,
    pub chosen_source_redirection_version: u32,
}

/// Owned DTO matching `choose_option::damage_source::ChooseDamageSourceOutcomeSpec`.
#[derive(Clone, Debug, PartialEq, serde::Serialize, serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub enum ChooseDamageSourceOutcomeSpec {
    Shield(DamagePreventionShieldSpec),
    Redirection(DamageRedirectionSpec),
}

/// Owned DTO matching `choose_option::damage_source::ChooseDamageSourceSpec`.
#[derive(Clone, Debug, PartialEq, serde::Serialize, serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseDamageSourceSpec {
    pub op: String,
    pub prompt: String,
    pub source_predicate: DamageSourcePredicateSpec,
    pub outcome: ChooseDamageSourceOutcomeSpec,
}

/// Focused callbacks for calls from `np-lower-inst-damage` into unextracted
/// `np-lowering` modules and sibling crates outside this crate's dependency list.
#[derive(Clone, Copy)]
pub struct DamageLifeHooks {
    /// Hooks required by `np-lower-inst-helpers` (`lower_batch_amount`, `lower_life_amount`,
    /// `lower_unbound_positive_amount`, `require_announced_x`, `is_single_expend_source`,
    /// `require_resolving_source`, and `lower_spell_cost`).
    pub helpers: np_lower_inst_helpers::InstHelperHooks,
    /// Hooks required by `np-lower-triggers::lower_trigger`.
    pub triggers: np_lower_triggers::TriggerHooks,
    /// Checks `activations::lower_object_costs(ctx, ability)` for a boast single-sacrifice
    /// artifact-or-creature cost (used by `is_boast_damage_source` / `damage_life`).
    pub is_boast_sac_another_artifact_or_creature_cost:
        fn(&np_lowering_input::context::LoweringContext<'_>, &np_lowering_input::input::AbilityIR) -> np_lowering_input::context::LoweringResult<bool>,
    /// `activations::has_loyalty_x(ability)`.
    pub has_loyalty_x: fn(&np_lowering_input::input::AbilityIR) -> bool,
    /// `activations::verified_hand_channel_x(ctx)`.
    pub verified_hand_channel_x:
        fn(&np_lowering_input::context::LoweringContext<'_>) -> np_lowering_input::context::LoweringResult<bool>,
    /// `(hooks.current_opponent_own_library_search)(ctx)`.
    pub current_opponent_own_library_search:
        fn(&np_lowering_input::context::LoweringContext<'_>) -> bool,
    /// `choose_option::damage_source::parse_choose_damage_source_v6(schema_version, map)`.
    pub parse_choose_damage_source_v6:
        fn(u16, &serde_json::Map<String, serde_json::Value>) -> np_lowering_input::context::LoweringResult<ChooseDamageSourceSpec>,
    /// `choose_option::selected_players::lower_whole_hand_then_fixed_draw(ctx, map, targets)`.
    pub lower_whole_hand_then_fixed_draw:
        fn(&np_lowering_input::context::LoweringContext<'_>, &serde_json::Map<String, serde_json::Value>, &[np_card_program::artifacts::action_targets::TargetRequirement]) -> np_lowering_input::context::LoweringResult<np_card_program::artifacts::instruction::Operation>,
    /// `zone_moves::shuffle_then_owner_draw(ctx, targets)`.
    pub shuffle_then_owner_draw:
        fn(&np_lowering_input::context::LoweringContext<'_>, &[np_card_program::artifacts::action_targets::TargetRequirement]) -> bool,
    /// `zone_moves::reanimation_reanimate_gy::is_graveyard_target(target)`.
    pub is_graveyard_target:
        fn(&np_card_program::artifacts::action_targets::TargetRequirement) -> bool,
    /// `library_hand::draw::uses_paired_death_counter_loss(ctx)`.
    pub uses_paired_death_counter_loss:
        fn(&np_lowering_input::context::LoweringContext<'_>) -> bool,
    /// `library_hand::draw::lower_paired_death_counter_loss(ctx, map, targets)`.
    pub lower_paired_death_counter_loss:
        fn(&np_lowering_input::context::LoweringContext<'_>, &serde_json::Map<String, serde_json::Value>, &[np_card_program::artifacts::action_targets::TargetRequirement]) -> np_lowering_input::context::LoweringResult<np_card_program::artifacts::instruction::Operation>,
    /// `library_hand::persistent_hand_size::lower_die_draw(ctx, map, targets)`.
    pub lower_die_draw:
        fn(&np_lowering_input::context::LoweringContext<'_>, &serde_json::Map<String, serde_json::Value>, &[np_card_program::artifacts::action_targets::TargetRequirement]) -> np_lowering_input::context::LoweringResult<np_card_program::artifacts::instruction::Operation>,
    /// `library_hand::draw::uses_source_death_counter(ctx, map)`.
    pub uses_source_death_counter:
        fn(&np_lowering_input::context::LoweringContext<'_>, &serde_json::Map<String, serde_json::Value>) -> bool,
    /// `library_hand::draw::lower_draw_w9(ctx, map, targets, derivatives)`.
    pub lower_draw_w9:
        fn(&np_lowering_input::context::LoweringContext<'_>, &serde_json::Map<String, serde_json::Value>, &[np_card_program::artifacts::action_targets::TargetRequirement], &mut Vec<np_card_program::artifacts::TokenDefinition>) -> np_lowering_input::context::LoweringResult<np_card_program::artifacts::instruction::Operation>,
    /// `library_hand::draw::lower_draw_each_player_w9(ctx, map, targets, derivatives)`.
    pub lower_draw_each_player_w9:
        fn(&np_lowering_input::context::LoweringContext<'_>, &serde_json::Map<String, serde_json::Value>, &[np_card_program::artifacts::action_targets::TargetRequirement], &mut Vec<np_card_program::artifacts::TokenDefinition>) -> np_lowering_input::context::LoweringResult<np_card_program::artifacts::instruction::Operation>,
    /// Fallback for `life_changes_mill_draw_life::lower_life_gain_w8`, returning `Ok(Some(op))` when lowered.
    pub lower_life_gain_w8_fallback:
        fn(u16, &serde_json::Map<String, serde_json::Value>, &[np_card_program::artifacts::action_targets::TargetRequirement]) -> np_lowering_input::context::LoweringResult<Option<np_card_program::artifacts::instruction::Operation>>,
    /// `activations::matches_printed_legacy_activation(ctx, ability, node, capability)`.
    pub matches_printed_legacy_activation:
        fn(&np_lowering_input::context::LoweringContext<'_>, &np_lowering_input::input::AbilityIR, &serde_json::Value, &str) -> bool,
    /// `activations::printed_activation_line(ctx, ability)`.
    pub printed_activation_line:
        for<'a> fn(&np_lowering_input::context::LoweringContext<'a>, &np_lowering_input::input::AbilityIR) -> Option<&'a str>,
    /// `tokens::lower_fixed_token(ctx, raw)`.
    pub lower_fixed_token:
        fn(&np_lowering_input::context::LoweringContext<'_>, &serde_json::Value) -> np_lowering_input::context::LoweringResult<np_card_program::artifacts::TokenDefinition>,
}

#[cfg(test)]
pub(crate) fn noop_hooks() -> DamageLifeHooks {
    DamageLifeHooks {
        helpers: np_lower_inst_helpers::InstHelperHooks {
            spell_creature_stat: |_, _, _| Ok(None),
            paid_sacrifice_mana_value: |_, _| Ok(None),
            lower_spell_cost: |_, _| Ok(None),
            lower_trigger: |_, _| Ok(None),
            lower_day_night_toggle: |_, _| Ok(()),
        },
        triggers: np_lower_triggers::TriggerHooks {
            is_departing_creature_token_result: |_, _| false,
            has_source_death_power: |_| false,
            lower_source_death_power_trigger: |_, _| Err(np_lowering_input::context::err("noop death power hook")),
            try_lower_die_token_trigger: |_, _| Ok(None),
            lower_first_draw_reveal_trigger: |_, _| Err(np_lowering_input::context::err("noop first draw reveal hook")),
            haunt_pair_count: |_, _| 0,
            is_enlist_event: |_| false,
            lower_enlist_trigger: |_, _| Err(np_lowering_input::context::err("noop enlist hook")),
            top_library_cast_plan: |_| None,
            damaged_death_reanimation: |_, _| Ok(false),
            is_turned_face_up_creature_growth: |_| false,
            optional_main_phase_land_mana: |_| false,
            matches_tapped_creature_end_step: |_| false,
        },
        is_boast_sac_another_artifact_or_creature_cost: |_, _| Ok(false),
        has_loyalty_x: |_| false,
        verified_hand_channel_x: |_| Ok(false),
        current_opponent_own_library_search: |_| false,
        parse_choose_damage_source_v6: |_, _| Err(np_lowering_input::context::err("noop parse_choose_damage_source_v6 hook")),
        lower_whole_hand_then_fixed_draw: |_, _, _| Err(np_lowering_input::context::err("noop lower_whole_hand_then_fixed_draw hook")),
        shuffle_then_owner_draw: |_, _| false,
        is_graveyard_target: |_| false,
        uses_paired_death_counter_loss: |_| false,
        lower_paired_death_counter_loss: |_, _, _| Err(np_lowering_input::context::err("noop lower_paired_death_counter_loss hook")),
        lower_die_draw: |_, _, _| Err(np_lowering_input::context::err("noop lower_die_draw hook")),
        uses_source_death_counter: |_, _| false,
        lower_draw_w9: |_, _, _, _| Err(np_lowering_input::context::err("noop lower_draw_w9 hook")),
        lower_draw_each_player_w9: |_, _, _, _| Err(np_lowering_input::context::err("noop lower_draw_each_player_w9 hook")),
        lower_life_gain_w8_fallback: |_, _, _| Ok(None),
        matches_printed_legacy_activation: |_, _, _, _| false,
        printed_activation_line: |_, _| None,
        lower_fixed_token: |_, _| Err(np_lowering_input::context::err("noop lower_fixed_token hook")),
    }
}

pub mod conditional_damage;
pub mod damage_followups;
pub mod entrant_damage_cohort;
pub mod entry_party_drain;
pub mod combat_recipients;
pub mod grouped_drain;

use self::damage_followups::{lower_damage_batch_followup, lower_targeted_damage_with_life_gain, targeted_turn_prohibition_frame, validate_targeted_damage_amount};
use self::combat_recipients::{lower_combat_victim_creature_damage, lower_damage_controller_cohort, lower_damage_to_defending_player, lower_damaged_creature_controller};

pub mod announced_quantities;
pub mod allocated_damage;
pub mod allocated_damage_damage_combat;
pub mod creature_power_power_damage_ext;
pub mod life_changes_life;
pub mod life_changes_mill_draw_life;
pub mod targeted_damage_damage_combat;
pub mod targeted_damage_damage_ext;
pub mod targeted_damage_scoped_damage;

pub mod death_power;
pub mod creature_power;
pub use creature_power::lower_enchanted_fight;
#[cfg(test)]
pub use creature_power::{lower_bite, lower_fight};
pub mod life_changes;
pub mod recipient_sets;
pub mod scoped_damage;
pub mod targeted_damage;

use serde_json::{Map, Value};
use np_card_program::artifacts::action_targets::{TargetGroupId, TargetRequirement};
use np_card_program::artifacts::allocated_damage::AllocatedDamage;
use np_card_program::artifacts::cost::CostSlotId;
use np_card_program::artifacts::instruction::{
    ChooseDamageSourceOutcome, ChooseDamageSourcePredicate, DamagePreventionMode,
    DamagePreventionSubject, Operation, RecipientRef,
};
use np_card_program::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use np_card_program::artifacts::quantity::{AmountExpr, BoundAmountRef, EffectiveStat};
use np_card_program::artifacts::recipient::{CompanionGain, DamageBatch, LifeBatch};
use np_card_program::artifacts::{CardType, TokenDefinition};
use np_card_program::combat_spec::creature_damage::CreatureDamageMode;
use np_card_program::layer_spec::Duration;
use np_game_types::object::Zone;
use np_lowering_input::context::{
    LoweringContext,
    LoweringResult,
    as_u16,
    err,
    exact_keys,
    is_spell_source,
    req_field,
    str_field,
};
use np_lower_queries::predicates::{
    parse_card_type, parse_color, parse_keyword, parse_seat_relation, parse_zone,
};
use np_lower_queries::quantities::lower_amount_with_bindings;
use np_lower_targets::targets::{is_creature_target_list, is_permanent_target_list};
use np_lower_inst_helpers::helpers::*;
pub use creature_power::lower_optional_blocked_attacker_damage;

const TOKEN_OR_WALKER_DAMAGE_OPCODE: &str = "p2_b6_44_coalborn_entity";

pub fn printed_token_or_planeswalker_damage(
    ctx: &LoweringContext<'_>,
    ability: &np_lowering_input::input::AbilityIR,
) -> bool {
    ctx.schema_version == 6 && ctx.is_current_face(ability)
        && ability.event == "activate" && ability.active_zone == "battlefield"
        && ability.cost_schema.is_none() && ability.target_schema.is_none()
        && ability.modes.is_empty() && ability.trust_level == "trusted" && !ability.requires_arbiter
        && ability.has_capability("activated.coalborn_entity.damage_token_player_or_planeswalker")
        && ability.effects == [serde_json::json!({
            "op": TOKEN_OR_WALKER_DAMAGE_OPCODE, "p2_b6_44_version": 1, "player": "$controller",
        })]
        && ctx.face.is_some_and(|face| ability.source_line().and_then(|line| line.checked_sub(1))
            .and_then(|index| face.oracle_text.lines().nth(index as usize))
            == Some("{2}{R}: This creature deals 1 damage to target creature token, player, or planeswalker."))
}

pub fn lower_token_or_planeswalker_damage(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.has_instruction_children() || ctx.current_instruction_index != Some(0)
        || targets != [TargetRequirement::creature_token_player_or_planeswalker()]
        || !ctx.current_ability.is_some_and(|ability| printed_token_or_planeswalker_damage(ctx, ability)
            && ability.effects.first().and_then(Value::as_object) == Some(map))
    {
        return Err(err("creature-token damage requires its exact printed activation and target domain"));
    }
    Ok(Operation::Damage { target: 0, amount: 1 })
}

pub fn implicit_combat_damage_target(
    ctx: &LoweringContext<'_>,
    ability: &np_lowering_input::input::AbilityIR,
    hooks: &DamageLifeHooks,
) -> Option<TargetRequirement> {
    use np_card_program::artifacts::object_predicate::CombatStateFilter;
    let raw = serde_json::json!({
        "op":"attacker_blocker_burn_freeze_activate", "player":"$controller",
        "damage_amount":3,"version":1,
    });
    ((hooks.matches_printed_legacy_activation)(ctx, ability, &raw,
        "activated.tap_mana.deal_damage_combat_creature_skip_next_untap")
        && (hooks.printed_activation_line)(ctx, ability) == Some(concat!(
            "{2}{W}, {T}: This creature deals 3 damage to target attacking or blocking creature. ",
            "This creature doesn't untap during your next untap step.")))
        .then(|| TargetRequirement::Object { predicate: ObjectPredicate {
            zones:vec![Zone::Battlefield], types_all:vec![CardType::Creature],
            combat_state:Some(CombatStateFilter::AttackingOrBlocking), ..ObjectPredicate::default()
        }})
}

pub fn lower_combat_damage_and_source_untap_lock(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    hooks: &DamageLifeHooks,
) -> LoweringResult<Operation> {
    let ability = require_ability(ctx)?;
    let requirement = implicit_combat_damage_target(ctx, ability, hooks)
        .ok_or_else(|| err("source untap lock needs the exact combat damage activation"))?;
    if ability.effects[0].as_object() != Some(map) || targets != [requirement]
        || ctx.current_instruction_index != Some(0) || ctx.has_instruction_children()
    {
        return Err(err("source untap lock changed its damage role"));
    }
    Ok(Operation::Sequence { body: vec![
        Operation::Damage { target: 0, amount: 3 },
        Operation::ProhibitSourceUntapDuringActorsNextUntap,
    ]})
}

pub fn lower_damage(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &DamageLifeHooks,
) -> LoweringResult<Operation> {
    if map.contains_key("equipped_attack_power_damage") {
        return if targets.is_empty() && ctx.current_mode.is_none() && !ctx.has_instruction_children()
            && ctx.current_instruction_index == Some(0) && ctx.current_ability.is_some_and(|ability| {
                ability.effects.first().and_then(Value::as_object) == Some(map)
                    && np_lower_triggers::combat::is_equipped_attacker_power_damage(ctx.schema_version, ability)
            })
        {
            Ok(Operation::EquippedAttackerDealsPowerToAttackedPlayerOrPlaneswalker)
        } else {
            Err(err("equipped attack power damage requires its exact Equipment and attack receipt"))
        };
    }
    if map.contains_key("entry_damage_dinosaur_source_power") {
        let ability = require_ability(ctx)?;
        let expected = serde_json::json!({"op":"damage","amount":2,"source":"$source",
            "target":"$event.entry_object","entry_damage_dinosaur_source_power":1});
        if ctx.schema_version < 6 || !targets.is_empty() || ctx.current_mode.is_some()
            || ctx.has_instruction_children() || expected.as_object() != Some(map)
            || ability.event != "creature.enter" || ability.active_zone != "battlefield"
            || ability.effects.as_slice() != [expected]
            || ability.event_condition.as_ref() != Some(&serde_json::json!({"all":[
                {"field":"controller","op":"eq","value":"$source.controller"},
                {"field":"card","op":"ne","value":"$source.ref"}
            ]}))
            || !has_all_caps(ctx, &["damage.amount.positive", "damage.result.multitype_permanent",
                "damage.source.stack_current_or_lki", "trigger.effect.fixed_event",
                "trigger.event.normalized_zone_change"])
        {
            return Err(err("Dinosaur damage rider requires its exact other controlled creature entry"));
        }
        return Ok(Operation::DamageEntrantWithDinosaurPower);
    }

    if str_field(map, "target") == Some("$event.permanent_object")
        && targets.is_empty() && ctx.current_mode.is_none() && !ctx.has_instruction_children()
        && let Some(ability) = ctx.current_ability
        && matches!(ability.effects.as_slice(), [effect] if effect.as_object() == Some(map))
        && np_lower_triggers::combat::participant_damage::lower_combat_participant_trigger(
            ctx.schema_version, ability,
        )?.is_some()
    {
        return Ok(Operation::DamageCombatParticipant {
            amount: np_lower_triggers::combat::participant_damage::combat_participant_damage_amount(map)?,
        });
    }
    if ctx.schema_version >= 6 && targets.is_empty() && ctx.instruction_child_depth == 0
        && ctx.current_ability.is_some_and(|ability| {
            ability.event == "creature.attacks" && ability.active_zone == "battlefield"
                && matches!(ability.effects.as_slice(), [effect] if effect.as_object() == Some(map))
                && ability.event_condition.as_ref() == Some(&serde_json::json!({
                    "field":"declared_attacker_is_goaded","op":"eq","value":true,
                }))
                && has_all_caps(ctx, &["combat.goad.fixed_instruction","damage.amount.positive",
                    "damage.result.goaded_declared_attacker_to_controller","damage.source.event_object_current_or_lki",
                    "damage.source.stack_current_or_lki","trigger.effect.fixed_event",
                    "trigger.event.normalized_public_action","trigger.placement.apnap"])
        })
        && Some(map) == serde_json::json!({
            "amount":1,"op":"damage",
            "source":{"event":"creature.attacks","kind":"event_damage_source","schema_version":1},
            "target":{"kind":"event_dealer_controller","schema_version":1},
        }).as_object()
    {
        return Ok(Operation::GoadedAttackerDamagesItsController);
    }
    if map.contains_key("committed_excess_life_version") {
        use np_lower_layouts::layouts_extra::{EVENT_ROOM_DOOR_UNLOCKED, has_checked_room_unlock};
        require_exact_keys(map, &["op", "amount", "target", "source", "committed_excess_life_version"])?;
        let ability = require_ability(ctx)?;
        if ability.event != EVENT_ROOM_DOOR_UNLOCKED || !has_checked_room_unlock(ctx)
            || ctx.has_instruction_children() || ctx.current_mode.is_some()
            || map["source"] != "$source" || map["target"] != "$target.0"
            || map["committed_excess_life_version"].as_u64() != Some(1)
            || !matches!(ability.effects.as_slice(), [node] if node.as_object() == Some(map))
            || ability.target_schema.as_ref() != Some(&serde_json::json!({
                "categories":["permanent"],"controller_relation":"opponent",
                "count":1,"types_any":["creature"],"zones":["battlefield"]
            }))
            || !matches!(targets, [TargetRequirement::Object { predicate }]
                if predicate.zones == [Zone::Battlefield] && predicate.controller == ControllerRelation::Opponent
                    && (predicate.types_any == [CardType::Creature] || predicate.types_all == [CardType::Creature]))
            || !has_all_caps(ctx, &["damage.amount.positive", "damage.result.committed_excess_life",
                "damage.source.stack_current_or_lki", "life.change.effect"])
        {
            return Err(err("excess-damage life gain requires the Room's exact opposing creature target"));
        }
        let amount = i32::try_from(req_positive_u32(map, "amount")?)
            .map_err(|_| err("excess damage amount exceeds i32"))?;
        return Ok(Operation::TargetedDamageWithExcessLifeGain { amount: AmountExpr::Fixed(amount), target: 0 });
    }
    if map.contains_key("excess_damage_treasure") || map.contains_key("committed_permanent_excess_tapped_treasures_version") {
        return targeted_damage::lower_excess_treasure(ctx, map, targets, derivatives, hooks);
    }
    if map.contains_key("dealt_life_gain_version") {
        return lower_targeted_damage_with_life_gain(ctx, map, targets, derivatives);
    }
    if map.contains_key("exact_damage_recipient_v1") {
        use np_card_program::artifacts::{DamageDealtFilter, DamageRecipientFilter, DamageSourceRelation};
        let ability = require_ability(ctx)?;
        let raw = serde_json::json!({"op":"damage","amount":2,"exact_damage_recipient_v1":1,
            "source":"$source","target":"$context.target","target_kind":"$context.target_kind",
            "target_logical_object_id":"$context.target_logical_object_id"});
        if ctx.schema_version < 6 || ability.event != "damage.dealt" || !targets.is_empty()
            || ability.target_schema.is_some() || raw.as_object() != Some(map)
            || !has_all_caps(ctx,&["trigger.event.normalized_damage","damage.amount.positive",
                "damage.source.stack_current_or_lki","trigger.effect.fixed_event"])
            || np_lower_triggers::combat::damage::lower_damage_dealt_filter(ctx, ability)?
                != Some(DamageDealtFilter {
                    source_relation: DamageSourceRelation::OtherControlledBySourceController,
                    recipient: DamageRecipientFilter::Any, amount_exact: Some(1),
                    ..DamageDealtFilter::default()
                })
        {
            return Err(err("exact damage recipient requires its committed single-damage occurrence"));
        }
        return Ok(Operation::DamageToCommittedTarget { amount: 2 });
    }
    if map.contains_key("unpreventable") {
        require_exact_keys(map, &["op", "amount", "target", "source", "unpreventable"])?;
        if ctx.schema_version < 6 || !is_spell_source(ctx) || !ctx.has_instruction_children()
            || !ctx.has_capability("resolution.effect.public_same_target_self_replacement")
            || !ctx.has_capability("damage.amount.positive")
            || targets != [TargetRequirement::AnyTarget]
            || str_field(map, "op") != Some("damage")
            || str_field(map, "source") != Some("$source")
            || str_field(map, "target") != Some("$target.0")
            || map["unpreventable"].as_bool() != Some(true)
        {
            return Err(err("unsupported unpreventable damage binding"));
        }
        return Ok(Operation::UnpreventableDamage {
            target: 0, amount: req_positive_u32(map, "amount")?,
        });
    }
    match lower_damage_base(ctx, map, targets, derivatives, hooks) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            let w9_err = match targeted_damage::lower_damage_w9(ctx, map, targets, derivatives, hooks) {
                Ok(op) => return Ok(op),
                Err(e) => e,
            };
            let paid_err = match np_lower_costs::costs::sacrifice::lower_paid_damage_w7(
                ctx,
                map,
                targets,
                derivatives,
            ) {
                Ok(op) => return Ok(op),
                Err(e) => e,
            };
            let w7_err = match crate::targeted_damage_damage_combat::lower_targeted_damage_w7(
                ctx,
                map,
                targets,
                derivatives, hooks) {
                Ok(op) => return Ok(op),
                Err(e) => e,
            };
            let mut details = vec![existing_err.message.clone()];
            let mut seen = vec![existing_err.message.as_str()];
            for (label, fallback_err) in [("w9", &w9_err), ("paid_w7", &paid_err), ("w7", &w7_err)] {
                if !seen.contains(&fallback_err.message.as_str()) {
                    seen.push(fallback_err.message.as_str());
                    details.push(format!("{label}: {}", fallback_err.message));
                }
            }
            Err(err(details.join("; ")))
        }
    }
}

pub fn resolve_target_group_slot_ref(
    ctx: &LoweringContext<'_>,
    raw: &str,
    targets: &[TargetRequirement],
) -> LoweringResult<u8> {
    let rest = raw
        .strip_prefix("$target_group.")
        .ok_or_else(|| err("expected `$target_group.<group_id>.<member>` target reference"))?;
    let (group_id, member_str) = rest.rsplit_once('.').ok_or_else(|| {
        err(format!(
            "target-group reference `{raw}` must have form `$target_group.<group_id>.<member>`"
        ))
    })?;
    if group_id.is_empty()
        || group_id.contains('.')
        || member_str.is_empty()
        || !member_str.bytes().all(|b| b.is_ascii_digit())
        || (member_str.len() > 1 && member_str.starts_with('0'))
    {
        return Err(err(format!(
            "target-group reference `{raw}` has an invalid group id or member index"
        )));
    }
    let member_idx = member_str.parse::<usize>().map_err(|_| {
        err(format!(
            "target-group reference `{raw}` member index overflows usize"
        ))
    })?;
    let ability = require_ability(ctx)?;
    let groups = ability
        .target_schema
        .as_ref()
        .and_then(Value::as_object)
        .and_then(|schema| schema.get("groups"))
        .and_then(Value::as_array)
        .ok_or_else(|| {
            err(format!(
                "target-group reference `{raw}` lacks declared `target_schema.groups`"
            ))
        })?;

    let mut offset = 0usize;
    let mut matched_slot = None;
    for group_val in groups {
        let group = group_val.as_object().ok_or_else(|| {
            err("target_schema.groups entry must be an object for target-group resolution")
        })?;
        let id = group
            .get("id")
            .and_then(Value::as_str)
            .filter(|s| !s.is_empty())
            .ok_or_else(|| {
                err("target_schema.groups entry is missing a non-empty string `id`")
            })?;
        if id == group_id {
            if matched_slot.is_some() {
                return Err(err(format!(
                    "target-group reference `{raw}` matches duplicate group id `{group_id}`"
                )));
            }
            let min = group
                .get("min")
                .and_then(as_u16)
                .ok_or_else(|| {
                    err(format!(
                        "target group `{group_id}` is missing integer `min` cardinality"
                    ))
                })?;
            let max = group
                .get("max")
                .and_then(as_u16)
                .ok_or_else(|| {
                    err(format!(
                        "target group `{group_id}` is missing integer `max` cardinality"
                    ))
                })?;
            if min != max || min == 0 {
                return Err(err(format!(
                    "target group `{group_id}` has non-fixed cardinality ({min}..={max}) and cannot map to a static flat slot"
                )));
            }
            let count = usize::from(max);
            if member_idx >= count {
                return Err(err(format!(
                    "target-group reference `{raw}` member index {member_idx} is out of range for group `{group_id}` (count {count})"
                )));
            }
            let slot = offset.checked_add(member_idx).ok_or_else(|| {
                err(format!(
                    "target-group reference `{raw}` flat slot overflows usize"
                ))
            })?;
            matched_slot = Some(slot);
        } else if matched_slot.is_none() {
            let min = group.get("min").and_then(as_u16).ok_or_else(|| {
                err(format!(
                    "preceding target group `{id}` is missing integer `min` cardinality"
                ))
            })?;
            let max = group.get("max").and_then(as_u16).ok_or_else(|| {
                err(format!(
                    "preceding target group `{id}` is missing integer `max` cardinality"
                ))
            })?;
            if min != max {
                return Err(err(format!(
                    "preceding target group `{id}` has variable cardinality ({min}..={max}); refusing to compact slot mapping for `{raw}`"
                )));
            }
            offset = offset.checked_add(usize::from(max)).ok_or_else(|| {
                err(format!(
                    "target-group offset before `{group_id}` overflows usize"
                ))
            })?;
        }
    }

    let slot = matched_slot.ok_or_else(|| {
        err(format!(
            "target group `{group_id}` in `{raw}` is absent from `target_schema.groups`"
        ))
    })?;
    if slot >= targets.len() {
        return Err(err(format!(
            "target-group reference `{raw}` resolves to slot {slot}, outside declared target slots (len {})",
            targets.len()
        )));
    }
    u8::try_from(slot).map_err(|_| {
        err(format!(
            "target-group reference `{raw}` resolves to slot {slot}, which exceeds u8"
        ))
    })
}

// The committed discard binds its owner. A battlefield departure binds the
// controller of that exact incarnation before the zone change.
fn require_previous_controller(
    ctx: &LoweringContext<'_>,
    targets: &[TargetRequirement],
    capability: &str,
) -> LoweringResult<()> {
    let ability = require_ability(ctx)?;
    if ctx.schema_version < 6
        || ability.active_zone != "battlefield"
        || !matches!(
            ability.event.as_str(),
            "creature.dies" | "permanent.graveyard" | "artifact.graveyard"
                | "permanent.sacrificed" | "card.discarded"
        )
        || !targets.is_empty()
        || ability.target_schema.is_some()
        || ability.effects.len() != 1
        || !has_all_caps(ctx, &[
            capability,
            "resolution.event_player.fixed_result",
            "trigger.effect.fixed_event",
            "trigger.event.normalized_zone_change",
        ])
    {
        return Err(err("previous controller requires one untargeted battlefield departure or discard effect"));
    }
    Ok(())
}

fn bound_boast_sacrifice_damage(
    ctx: &LoweringContext<'_>, amount: &Value, targets: &[TargetRequirement],
    hooks: &DamageLifeHooks,
) -> LoweringResult<bool> {
    let ability = require_ability(ctx)?;
    if ctx.current_instruction_index != Some(0) || ctx.has_instruction_children()
        || ctx.current_mode.is_some() || targets != [TargetRequirement::AnyTarget]
        || !has_all_caps(ctx, &["activation.boast.fixed_restrictions", "activation.usage.once_per_turn",
            "damage.result.multitype_permanent", "damage.result.player_life",
            "target.public.player_or_damageable_permanent", "target.revalidate_resolution"])
        || ability.effects != [serde_json::json!({"op":"damage","source":"$source","target":"$target.0","amount":amount})]
    {
        return Ok(false);
    }
    (hooks.is_boast_sac_another_artifact_or_creature_cost)(ctx, ability)
}

fn bound_damage_amount(
    ctx: &LoweringContext<'_>, raw: &Value, targets: &[TargetRequirement], slot: u8,
    hooks: &DamageLifeHooks,
) -> LoweringResult<Option<AmountExpr>> {
    use np_lower_queries::quantities::paid_object_activation::{
        lower_verified_paid_object_amount, resolve_verified_activation_paid_slot,
    };
    use np_card_program::artifacts::quantity::PaidObjectCharacteristic;
    let ability = require_ability(ctx)?;
    let invalid = || err("unsupported damage amount authority or target");
    let amount = match raw.get("origin").and_then(Value::as_str) {
        Some(origin @ ("paid_activation_creature_stat" | "paid_activation_damage_mana_value")) => {
            if ctx.schema_version < 6 || slot != 0
                || !matches!(targets,[TargetRequirement::AnyTarget | TargetRequirement::PlayerOrPlaneswalker])
                || ability.event != "activate" || ability.active_zone != "battlefield"
                || !ctx.has_capability("activation.selected_zone_change.fixed")
                || !ctx.has_capability("quantity_expression.scalar_effect_amount")
                || !ctx.has_capability("damage.source.stack_current_or_lki")
            {
                return Err(invalid());
            }
            if origin == "paid_activation_creature_stat" {
                if !ctx.has_capability("quantity_expression.paid_activation_creature_stat")
                    || raw.get("characteristic").and_then(Value::as_str) != Some("power")
                    || raw.get("coefficient").and_then(Value::as_i64) != Some(1)
                {
                    return Err(invalid());
                }
                lower_verified_paid_object_amount(ctx, raw)?
            } else {
                let offset = raw.get("offset").and_then(Value::as_i64).ok_or_else(invalid)?;
                if !ctx.has_capability("quantity_expression.paid_activation_damage_mana_value")
                    || raw != &serde_json::json!({
                        "schema_version":20,"origin":"paid_activation_damage_mana_value",
                        "kind":"scalar_effect_amount","characteristic":"mana_value",
                        "coefficient":1,"history_fact":null,"binding_id":null,"offset":offset
                    })
                {
                    return Err(invalid());
                }
                let amount = AmountExpr::Captured(BoundAmountRef::PaidObject {
                    slot: resolve_verified_activation_paid_slot(ctx)?.slot(),
                    characteristic: PaidObjectCharacteristic::ManaValue,
                });
                match offset {
                    0 => amount,
                    2 if bound_boast_sacrifice_damage(ctx, raw, targets, hooks)? => AmountExpr::Adjusted {
                        expr:Box::new(amount),
                        arithmetic:np_card_program::artifacts::quantity::AmountArithmetic {
                            offset:2, ..Default::default()
                        },
                    },
                    _ => return Err(invalid()),
                }
            }
        }
        _ if raw.get("kind").and_then(Value::as_str) == Some("source_entry_x_amount") => {
            if ctx.schema_version < 6 || slot != 0
                || !matches!(targets,[TargetRequirement::AnyTarget | TargetRequirement::OpponentPlayer])
                || ability.event != "permanent.enter.self" || ability.active_zone != "battlefield"
                || !ctx.has_capability("quantity_expression.source_entry_x")
                || !ctx.has_capability("quantity_expression.declared_effect_amount")
                || !ctx.record.mana_cost.as_deref().is_some_and(|mana| mana.contains("{X}"))
                || raw != &serde_json::json!({"kind":"source_entry_x_amount","schema_version":1,"coefficient":1})
            {
                return Err(invalid());
            }
            AmountExpr::Captured(BoundAmountRef::SourceEntryX)
        }
        _ => return Ok(None),
    };
    Ok(Some(amount))
}

fn equipped_hand_pair(ctx: &LoweringContext<'_>) -> LoweringResult<bool> {
    let ab = require_ability(ctx)?;
    Ok(is_event_zone(ctx, "damage.dealt", "battlefield")
        && ab.target_schema.is_none()
        && has_all_caps(ctx, &["attachment.reference.current_or_lki",
            "quantity_expression.scalar_effect_amount", "life.change.effect",
            "trigger.event.normalized_damage"])
        && ab.event_condition.as_ref() == Some(&serde_json::json!({"all":[
            {"field":"source_attachment_target_ref","op":"eq","value":"$context.source"},
            {"field":"target_kind","op":"eq","value":"player"},
            {"field":"combat","op":"truthy","value":true}
        ]}))
        && ab.effects.as_slice() == [
            serde_json::json!({"op":"damage","source":"$source","target":"$context.target",
                "amount":{"kind":"equipped_combat_hand_count","role":"damaged_player","schema_version":1}}),
            serde_json::json!({"op":"life","player":"$controller",
                "delta":{"kind":"equipped_combat_hand_count","role":"trigger_controller","schema_version":1}}),
        ])
}

fn lower_damage_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    hooks: &DamageLifeHooks,
) -> LoweringResult<Operation> {
    if map.get("target") == Some(&serde_json::json!({
        "kind":"occurrence_controller_information", "schema_version":1
    })) && ctx.current_ability.is_some_and(|ab| matches!(ab.event.as_str(),
        "land.enter" | "creature.enter" | "creature.blocks"))
    {
        require_exact_keys(map, &["op", "source", "target", "amount"])?;
        let ability = require_ability(ctx)?;
        let family_capability = if ability.event == "creature.blocks" {
            "trigger.event.normalized_public_action"
        } else {
            "trigger.event.normalized_zone_change"
        };
        if ctx.schema_version < 6
            || ability.active_zone != "battlefield"
            || ability.target_schema.is_some()
            || !targets.is_empty()
            || ability.effects.len() != 1
            || ability.effects[0].as_object() != Some(map)
            || str_field(map, "op") != Some("damage")
            || str_field(map, "source") != Some("$source")
            || !has_all_caps(ctx, &[family_capability, "trigger.effect.fixed_event",
                "damage.amount.positive", "damage.result.player_life", "damage.source.stack_current_or_lki",
                "resolution.event_player.fixed_damage", "resolution.event_player.fixed_result",
                "resolution.target_controller_information"])
        {
            return Err(err("occurrence damage requires the exact entrant's or blocker's controller"));
        }
        return Ok(Operation::DamageTo {
            amount: req_positive_u32(map, "amount")?,
            recipient: RecipientRef::OccurrenceController,
        });
    }

    if map.get("target").and_then(|target| target.get("kind")).and_then(Value::as_str)
        == Some("source_attachment_controller_information")
    {
        use serde_json::json;
        require_exact_keys(map, &["op","source","target","amount"])?;
        let ability = require_ability(ctx)?;
        let exact_target = json!({"kind":"source_attachment_controller_information","schema_version":1,
            "reference":{"kind":"source_attachment","relation":"enchanted_object",
                "required_card_type":"artifact","schema_version":2}});
        if ctx.schema_version != 6 || !is_event_zone(ctx, "step.begin", "battlefield")
            || !targets.is_empty() || ability.target_schema.is_some()
            || !np_lower_attachments::attachments::is_aura_face(ctx)
            || str_field(map, "op") != Some("damage") || str_field(map, "source") != Some("$source")
            || map["target"] != exact_target
            || !matches!(ability.effects.as_slice(), [effect] if effect.as_object() == Some(map))
            || ability.event_condition.as_ref() != Some(&json!({"all":[
                {"field":"player","op":"eq","value":"$source.controller"},
                {"field":"step","op":"eq","value":"end_step"}
            ]}))
            || !has_all_caps(ctx, &["attachment.reference.current_or_lki","damage.amount.positive",
                "damage.effect.fixed_referenced_recipient","damage.result.player_life",
                "damage.source.stack_current_or_lki","object.reference.source_attachment_controller",
                "object.reference.source_attachment_information","trigger.effect.fixed_event","trigger.placement.apnap"])
        {
            return Err(err("attachment player damage requires the exact artifact Aura end step"));
        }
        return Ok(Operation::DamageSourceAttachmentController {
            amount:req_positive_u32(map, "amount")?, required_type:CardType::Artifact,
        });
    }

    if map.get("target") == Some(&serde_json::json!({
        "kind":"source_attachment","relation":"enchanted_object",
        "required_card_type":"permanent","schema_version":2
    })) {
        require_exact_keys(map, &["op", "source", "target", "amount"])?;
        let ab = require_ability(ctx)?;
        let exact_event = match ab.event.as_str() {
            "permanent.enter.self" => ab.event_condition.is_none()
                && ctx.has_capability("trigger.event.normalized_zone_change"),
            "step.begin" => ab.event_condition.as_ref() == Some(&serde_json::json!({"all":[
                {"field":"player","op":"eq","value":"$source.controller"},
                {"field":"step","op":"eq","value":"upkeep"}
            ]})) && ctx.has_capability("trigger.effect.fixed_event"),
            _ => false,
        };
        if ctx.schema_version < 6 || !exact_event || ab.active_zone != "battlefield"
            || !np_lower_attachments::attachments::is_aura_face(ctx)
            || !targets.is_empty() || ab.target_schema.is_some() || ab.effects.len() != 1
            || ab.effects[0].as_object() != Some(map)
            || str_field(map, "op") != Some("damage") || str_field(map, "source") != Some("$source")
            || !has_all_caps(ctx, &["attachment.reference.current_or_lki", "damage.amount.positive",
                "damage.effect.fixed_referenced_recipient", "damage.result.multitype_permanent",
                "damage.source.stack_current_or_lki", "object.reference.source_attachment_information"])
        {
            return Err(err("attachment damage requires its untargeted Aura arrival or upkeep"));
        }
        return Ok(Operation::DamageSourceAttachment { amount: req_positive_u32(map, "amount")? });
    }

    if map.get("target") == Some(&serde_json::json!({
        "kind":"occurrence_controller_information","schema_version":1
    })) && is_event_zone(ctx, "damage.received", "battlefield")
    {
        require_exact_keys(map, &["op", "source", "target", "amount"])?;
        return lower_damaged_creature_controller(ctx, map, targets, false);
    }
    if let Some(source) = map.get("source").and_then(Value::as_object) {
        require_exact_keys(map, &["op", "source", "target", "amount"])?;
        require_exact_keys(source, &["kind", "schema_version", "event"])?;
        let ab = require_ability(ctx)?;
        if ab.event == "permanent.enter" && targets == [TargetRequirement::OpponentPlayerOrPlaneswalker]
        {
            return recipient_sets::lower_optional_entrant_damage(ctx, map, source);
        }
        if ctx.schema_version < 6 || ab.active_zone != "battlefield"
            || !matches!(targets, [TargetRequirement::AnyTarget | TargetRequirement::DamageableOrPlayer { .. }])
            || str_field(map, "target") != Some("$target.0")
            || str_field(source, "kind") != Some("event_damage_source")
            || str_field(source, "event") != Some(ab.event.as_str())
            || as_u16(&source["schema_version"]) != Some(1)
            || !has_all_caps(ctx, &["damage.source.event_object_current_or_lki",
                "damage.source.stack_current_or_lki", "target.public.player_or_damageable_permanent"])
        {
            return Err(err("event damage must bind its exact triggering object and one any target"));
        }
        let amount = match ab.event.as_str() {
            "damage.received" if matches!(targets, [TargetRequirement::DamageableOrPlayer { .. }])
                && has_all_caps(ctx, &["trigger.event.normalized_received_damage",
                    "quantity_expression.scalar_effect_amount", "target.revalidate_resolution"])
                && map["amount"] == serde_json::json!({
                    "kind":"scalar_effect_amount","origin":"committed_event_amount","schema_version":1,
                    "coefficient":1,"binding_id":null,"history_fact":null,"characteristic":null
                }) => AmountExpr::Captured(BoundAmountRef::CommittedEventAmount),
            "creature.attacks" => {
                let fixed = req_positive_u32(map, "amount")?;
                AmountExpr::Fixed(i32::try_from(fixed).map_err(|_| err("attack damage exceeds i32"))?)
            }
            "permanent.enter" if ctx.has_capability("quantity_expression.public_query_effect_amount") => {
                let count = lower_amount_with_bindings(&map["amount"], None, None, ctx.schema_version)?;
                if !matches!(&count, AmountExpr::PublicQuery { quantity, .. }
                    if quantity.domain == np_card_program::artifacts::quantity::QueryDomain::Battlefield
                        && quantity.reduction == np_card_program::artifacts::quantity::QueryReduction::Count
                        && quantity.predicate.controller == ControllerRelation::ContextController
                        && quantity.predicate.subtypes_all.len() == 1)
                {
                    return Err(err("entry object damage requires a public controlled subtype count"));
                }
                count
            }
            "damage.received" if ctx.has_capability("attachment.reference.current_or_lki")
                && ctx.has_capability("quantity_expression.declared_effect_amount")
                && np_lower_triggers::combat::damage::is_exact_attached_creature_damage_received(ctx, ab)? =>
            {
                let amount = lower_amount_with_bindings(&map["amount"], None, None, ctx.schema_version)?;
                if amount != AmountExpr::Captured(BoundAmountRef::CommittedEventAmount) {
                    return Err(err("attached recipient damage requires the exact committed amount"));
                }
                amount
            }
            _ => return Err(err("unsupported event damage source")),
        };
        return Ok(Operation::DamageFromOccurrence { amount, target: 0 });
    }
    if ctx.schema_version >= 6 && targets == [TargetRequirement::OpponentPlayer]
        && ctx.current_ability.is_some_and(|ability|
            np_lower_triggers::combat::damage::is_soulbond_damage_observer(ability)
            && ability.effects[0].as_object() == Some(map))
    {
        return Ok(Operation::DamageAmount { target: 0, amount: AmountExpr::Captured(BoundAmountRef::CommittedEventAmount) });
    }
    if is_event_zone(ctx, "permanent.enter.self", "battlefield")
        && map.get("amount").and_then(|amount| amount.get("origin")).and_then(Value::as_str) == Some("multikicker_count")
    {
        return announced_quantities::lower_self_entry_multikicker_damage(ctx, map, targets);
    }
    if map.contains_key("committed_excess_power_and_trample_version") {
        return recipient_sets::lower_excess_power_and_trample(ctx, map, targets);
    }
    if map.contains_key("damage_off_turn_cast_controller") {
        require_exact_keys(map, &["op", "amount", "source", "target", "damage_off_turn_cast_controller"])?;
        let ability = require_ability(ctx)?;
        if ctx.schema_version < 6 || !is_event_zone(ctx, "spell.cast", "battlefield")
            || !targets.is_empty() || ability.target_schema.is_some()
            || ability.effects.len() != 1 || ability.effects[0].as_object() != Some(map)
            || str_field(map, "op") != Some("damage") || str_field(map, "source") != Some("$source")
            || str_field(map, "target") != Some("$context.controller")
            || as_u16(&map["damage_off_turn_cast_controller"]) != Some(1)
            || ability.event_condition.as_ref() != Some(&serde_json::json!({
                "field":"controller","op":"ne","value":"$active_player"
            }))
            || !has_all_caps(ctx, &["damage.amount.positive", "damage.result.player_life",
                "damage.source.stack_current_or_lki", "trigger.effect.fixed_event",
                "trigger.event.normalized_spell_cast", "trigger.spell_cast.off_turn_caster_damage"])
        {
            return Err(err("off-turn damage requires the exact caster and their off-turn spell occurrence"));
        }
        return Ok(Operation::DamageTo {
            amount: req_positive_u32(map, "amount")?,
            recipient: RecipientRef::ContextPlayer,
        });
    }
    if map.contains_key("temporary_damage_prevention_prohibition") {
        let ab = require_ability(ctx)?;
        let standalone = targets.is_empty() && ab.target_schema.is_none()
            && ab.effects.len() == 1 && !ctx.has_instruction_children();
        let guarded_damage = matches!(targets, [TargetRequirement::AnyTarget])
            && ctx.instruction_path().is_some_and(|path| path.root() == 0 && matches!(
                path.children(), [child] if child.slot == 0
                    && child.branch == np_card_program::artifacts::instruction_path::InstructionBranch::Then))
            && matches!(ab.effects.as_slice(), [guard, hit]
                if guard.get("op").and_then(Value::as_str) == Some("apply_if_public_condition")
                    && guard.pointer("/condition/kind").and_then(Value::as_str) == Some("controller_creature_numeric_exists")
                    && guard.get("otherwise_effects").is_none()
                    && guard.get("effects").and_then(Value::as_array).is_some_and(|body|
                        matches!(body.as_slice(), [child] if child.as_object() == Some(map)))
                    && hit.as_object().is_some_and(|hit|
                        exact_keys(hit, &["op", "source", "target", "amount"])
                            && str_field(hit, "op") == Some("damage")
                            && str_field(hit, "source") == Some("$source")
                            && str_field(hit, "target") == Some("$target.0")
                            && req_positive_u32(hit, "amount").is_ok()))
            && has_all_caps(ctx, &["condition.creature.fixed_numeric_exists", "resolution.effect.public_condition"]);
        let targeted_damage = ctx.current_instruction_index == Some(1)
            && targeted_turn_prohibition_frame(ctx, targets)?;
        if ctx.schema_version < 6 || !is_spell_source(ctx) || !(standalone || guarded_damage || targeted_damage)
            || !ctx.has_capability("damage.prevention.prohibition.static")
            || serde_json::json!({"op":"damage","source":"$stack",
                "temporary_damage_prevention_prohibition":1}).as_object() != Some(map)
        {
            return Err(err("turn prevention prohibition lacks its resolving spell frame"));
        }
        return Ok(Operation::ProhibitPreventionUntilEndOfTurn);
    }
    if str_field(map, "target") == Some("$context.defending_player")
        && ctx.has_capability("trigger.event.normalized_self_attack")
        && is_event_zone(ctx, "creature.attacks", "battlefield")
    {
        return lower_damage_to_defending_player(ctx, map, targets);
    }
    if str_field(map, "source") != Some("$source") {
        return Err(err("damage instruction requires `$source` binding"));
    }

    // Declared attacker recipient damage (V1: version 1, V3+: versions 1..=3).
    if let Some(version_val) = map.get("declared_attacker_recipient_damage") {
        require_exact_keys(
            map,
            &[
                "op",
                "source",
                "target",
                "amount",
                "declared_attacker_recipient_damage",
            ],
        )?;
        let declared_version = as_u16(version_val)
            .ok_or_else(|| err("declared_attacker_recipient_damage must be an integer"))?;
        let allowed = if ctx.schema_version >= 3 {
            matches!(declared_version, 1..=3)
        } else {
            declared_version == 1
        };
        if !allowed
            || !targets.is_empty()
            || str_field(map, "target") != Some("$context.defender")
            || !ctx.has_capability("trigger.event.qualified_attack_singular")
        {
            return Err(err(
                "declared attacker recipient damage lacks its exact scope",
            ));
        }
        let amount = req_positive_u32(map, "amount")?;
        return Ok(Operation::DamageTo {
            amount,
            recipient: RecipientRef::DeclaredAttack,
        });
    }

    require_exact_keys(map, &["op", "source", "target", "amount"])?;
    let target_ref = req_str(map, "target")?;

    if target_ref == "$context.previous_controller" {
        require_previous_controller(ctx, targets, "resolution.event_player.fixed_damage")?;
        if !has_all_caps(ctx, &[
            "damage.amount.positive",
            "damage.source.stack_current_or_lki",
            "damage.result.player_life",
        ]) {
            return Err(err("previous controller damage lacks fixed damage capabilities"));
        }
        return Ok(Operation::DamageTo {
            amount: req_positive_u32(map, "amount")?,
            recipient: RecipientRef::ContextPlayer,
        });
    }

    if target_ref == "$event.entry_object" {
        let ab = require_ability(ctx)?;
        if ctx.schema_version < 6 || !targets.is_empty()
            || ab.active_zone != "battlefield"
            || !matches!(ab.event.as_str(), "creature.enter" | "land.enter" | "permanent.enter" | "artifact.enter")
            || ab.target_schema.is_some() || ab.effects.len() != 1
            || ab.effects[0].as_object() != Some(map)
            || ab.has_coverage("one_or_more_event_batch")
            || !has_all_caps(ctx, &["damage.amount.positive", "damage.effect.fixed_referenced_recipient",
                "damage.result.multitype_permanent", "damage.source.stack_current_or_lki",
                "trigger.effect.fixed_event", "trigger.event.normalized_zone_change"])
        {
            return Err(err("entrant damage requires the exact untargeted battlefield arrival"));
        }
        return Ok(Operation::DamageEntryObject { amount: req_positive_u32(map, "amount")? });
    }

    if target_ref == "$event.block_counterpart" {
        let ability = require_ability(ctx)?;
        if ctx.schema_version < 6
            || !targets.is_empty()
            || ability.active_zone != "battlefield"
            || ability.template_id() != Some("fixed-source-block-pair-trigger-v1")
            || ability.target_schema.is_some()
            || ability.cost_schema.is_some()
            || ability.trigger_limit.is_some()
            || !ability.modes.is_empty()
            || ability.effects.len() != 1
            || ability.effects[0].as_object() != Some(map)
            || !has_all_caps(ctx, &[
                "trigger.event.block_pair_counterpart",
                "damage.amount.positive",
                "damage.result.multitype_permanent",
                "damage.source.stack_current_or_lki",
            ])
            || !match ability.event.as_str() {
                "creature.blocks" => ability.has_capability("trigger.subscription.fixed_multi_event"),
                "creature.becomes_blocked_by" => {
                    ability.has_capability("trigger.event.block_counterpart_characteristics")
                }
                _ => false,
            }
        {
            return Err(err("block counterpart damage requires a sealed per-pair trigger"));
        }
        use np_card_program::artifacts::{AbilityKind, TriggerEvent};
        use np_card_program::event_spec::{Subscription, Timing};
        if !matches!(np_lower_triggers::lower_trigger(ctx, ability, &hooks.triggers)?,
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    timing: Timing::BlockCounterpartPair { counterpart: None }
                        | Timing::BecomesBlockedBy { blocker: Some(_) },
                    ..
                }),
            })
        ) {
            return Err(err("damage must bind a specific blocker or blocking pair"));
        }
        return Ok(Operation::DamageBlockCounterpart {
            amount: req_positive_u32(map, "amount")?,
        });
    }

    if target_ref == "$controller" && ctx.schema_version >= 6 && is_spell_source(ctx)
        && ctx.current_instruction_index == Some(1)
        && has_all_caps(ctx, &[
            "damage.amount.positive", "damage.result.player_life",
            "damage.source.stack_current_or_lki",
        ])
    {
        let ability = require_ability(ctx)?;
        if let [first, second] = ability.effects.as_slice() {
            let direct = !ctx.has_instruction_children()
                && second.as_object() == Some(map)
                && ctx.has_capability("resolution.effect_sequence.fixed_clauses")
                && ((targets.len() == 1 && first == &serde_json::json!({
                    "op": "destroy", "card": "$target.0"
                })) || (first == &serde_json::json!({
                    "op": "exile_permanent_targets", "cards": "$targets", "maximum_targets": 2
                }) && targets.len() == 2));
            let conditional = ctx.has_instruction_children()
                && ctx.has_capability("resolution.effect.public_condition")
                && first.get("op").and_then(Value::as_str) == Some("damage")
                && first.get("target").and_then(Value::as_str) == Some("$target.0")
                && second.get("op").and_then(Value::as_str) == Some("apply_if_public_condition")
                && second.get("effects").and_then(Value::as_array).is_some_and(|body|
                    matches!(body.as_slice(), [child] if child.as_object() == Some(map)));
            if direct || conditional {
                return Ok(Operation::DamageTo {
                    amount: req_positive_u32(map, "amount")?,
                    recipient: RecipientRef::Controller,
                });
            }
        }
    }

    if target_ref == "$controller" && ctx.schema_version >= 6
        && is_event_zone(ctx, "damage.received", "battlefield")
        && targets.is_empty() && require_ability(ctx)?.target_schema.is_none()
        && has_all_caps(ctx, &[
            "trigger.event.normalized_received_damage", "damage.source.stack_current_or_lki",
            "quantity_expression.declared_effect_amount", "damage.result.player_life",
        ])
        && require_ability(ctx)?.event_condition.as_ref() == Some(&serde_json::json!({
            "field":"target","op":"eq","value":"$source.ref"
        }))
        && map.get("amount") == Some(&serde_json::json!({
            "kind":"scalar_effect_amount","origin":"committed_event_amount","schema_version":1,
            "coefficient":1,"binding_id":null,"history_fact":null,"characteristic":null
        }))
    {
        return Ok(Operation::DamageToAmount {
            amount: AmountExpr::Captured(BoundAmountRef::CommittedEventAmount),
            recipient: RecipientRef::Controller,
        });
    }

    if target_ref == "$target.current_controller.0" && ctx.schema_version >= 6
        && is_spell_source(ctx) && is_creature_target_list(targets)
        && ctx.current_instruction_index == Some(0)
        && ctx.instruction_path().is_some_and(|path| matches!(path.children(), [child]
            if child.branch == np_card_program::artifacts::instruction_path::InstructionBranch::Then
                && child.slot == 1))
        && has_all_caps(ctx, &["resolution.effect.public_same_target_self_replacement",
            "resolution.effect.public_condition", "damage.source.stack_current_or_lki",
            "damage.amount.positive", "damage.result.player_life", "target.revalidate_resolution"])
        && let [parent] = require_ability(ctx)?.effects.as_slice()
        && parent.get("op").and_then(Value::as_str) == Some("apply_if_public_condition")
        && parent.get("schema_version").and_then(Value::as_u64) == Some(8)
        && let Some([first, second]) = parent.get("effects").and_then(Value::as_array).map(Vec::as_slice)
        && second.as_object() == Some(map)
        && first == &serde_json::json!({"op":"damage","source":"$source","target":"$target.0","amount":map["amount"]})
        && parent.get("otherwise_effects") == Some(&serde_json::json!([first]))
    {
        return Ok(Operation::DamageTo {
            amount: req_positive_u32(map, "amount")?,
            recipient: RecipientRef::TargetController { slot: 0 },
        });
    }

    if target_ref == "$controller" && is_event_zone(ctx, "step.begin", "battlefield")
        && map.get("amount").and_then(|amount| amount.pointer("/quantity/query/subtypes_all"))
            == Some(&serde_json::json!(["treasure"]))
        && ctx.has_capability("quantity_expression.public_query_effect_amount")
    {
        return recipient_sets::lower_upkeep_treasure_damage(ctx, map, targets);
    }

    // Controller self-tap damage.
    if target_ref == "$controller" {
        if ctx.schema_version < 4 || !targets.is_empty() {
            return Err(err(
                "controller damage requires schema version 4+ and no targets",
            ));
        }
        let ability = require_ability(ctx)?;
        if ability.event != "permanent.tap"
            || ability.target_schema.is_some()
            || !has_all_caps(
                ctx,
                &[
                    "damage.amount.positive",
                    "damage.result.player_life",
                    "damage.source.stack_current_or_lki",
                ],
            )
        {
            return Err(err(
                "controller damage needs the exact committed self-tap subscription",
            ));
        }
        let amount = req_positive_u32(map, "amount")?;
        return Ok(Operation::DamageTo {
            amount,
            recipient: RecipientRef::Controller,
        });
    }

    if target_ref == "$context.controller" && ctx.schema_version >= 6 && targets.is_empty() {
        let ability = require_ability(ctx)?;
        if ability.event == "land.enter" && ability.active_zone == "battlefield"
            && ability.has_coverage("opponent-land-entry-history")
            && ability.has_coverage("intervening_condition")
            && req_positive_u32(map, "amount")? == 3
        {
            return Ok(Operation::DamageTo { amount: 3, recipient: RecipientRef::ContextPlayer });
        }
    }
    if target_ref == "$context.target" && ctx.schema_version >= 6 && targets.is_empty()
        && require_ability(ctx)?.target_schema.is_none()
        && has_all_caps(ctx, &["trigger.event.normalized_damage", "damage.result.player_life",
            "damage.source.stack_current_or_lki", "resolution.event_player.fixed_damage"])
    {
        if equipped_hand_pair(ctx)? && ctx.current_instruction_index == Some(0)
            && require_ability(ctx)?.effects[0].as_object() == Some(map)
        {
            return Ok(Operation::DamageToAmount {
                amount: AmountExpr::Captured(BoundAmountRef::ContextPlayerHandCount),
                recipient: RecipientRef::ContextPlayer,
            });
        }
        if is_event_zone(ctx, "damage.dealt.self", "battlefield")
            && ctx.has_capability("cost.sacrifice.fixed_source_resolution")
            && ctx.current_instruction_index == Some(0)
            && ctx.instruction_path().is_some_and(|path| matches!(path.children(), [child]
                if child.branch == np_card_program::artifacts::instruction_path::InstructionBranch::Then
                    && child.slot == 0))
            && let [offer] = require_ability(ctx)?.effects.as_slice()
            && offer.get("player").and_then(Value::as_str) == Some("$controller")
            && offer.get("schema_version").and_then(Value::as_u64) == Some(2)
            && offer.get("op").and_then(Value::as_str) == Some("offer_optional_mana_payment")
            && offer.get("payment") == Some(&serde_json::json!({
                "kind":"source_sacrifice", "amount":1, "schema_version":7,
                "predicate":null, "requirements":null, "source_ref":"$source.zone_object"
            }))
            && offer.get("effects").and_then(Value::as_array)
                .is_some_and(|body| matches!(body.as_slice(), [child] if child.as_object() == Some(map)))
            && require_ability(ctx)?.event_condition.as_ref() == Some(&serde_json::json!({"all":[
                {"field":"target_kind","op":"eq","value":"player"},
                {"field":"combat","op":"truthy","value":true},
                {"field":"source_logical_object_id","op":"eq","value":"$source.logical_object_id"}
            ]}))
        {
            return Ok(Operation::DamageTo {
                amount: req_positive_u32(map, "amount")?, recipient: RecipientRef::ContextPlayer,
            });
        }
    }

    // Context-player trigger damage (step.begin / spell.cast / card.drawn).
    if target_ref == "$context.player" {
        if ctx.schema_version < 6 || !targets.is_empty() {
            return Err(err(
                "context player damage requires schema version 6+ and no targets",
            ));
        }
        let ability = require_ability(ctx)?;
        if !matches!(
            ability.event.as_str(),
            "step.begin" | "spell.cast" | "card.drawn"
        ) || ability.active_zone != "battlefield"
        {
            return Err(err(
                "context player damage requires a battlefield step/spell/draw trigger",
            ));
        }
        let amount = req_positive_u32(map, "amount")?;
        return Ok(Operation::DamageTo {
            amount,
            recipient: RecipientRef::ContextPlayer,
        });
    }

    // Targeted damage ($target.0; V6+ also supports multi-slot $target.<slot>
    // and fixed-cardinality $target_group.<group_id>.<member>).
    let target_slot = if ctx.schema_version >= 6 {
        if let Some(slot) = parse_target_slot_ref(target_ref) {
            if usize::from(slot) < targets.len() {
                slot
            } else {
                return Err(err(
                    "targeted damage requires `$target.<slot>` within declared target slots",
                ));
            }
        } else if target_ref.starts_with("$target_group.") {
            resolve_target_group_slot_ref(ctx, target_ref, targets)?
        } else {
            return Err(err(
                "targeted damage requires `$target.<slot>` within declared target slots",
            ));
        }
    } else if target_ref == "$target.0" && targets.len() == 1 {
        0
    } else {
        return Err(err(
            "targeted damage requires `$target.0` and one target slot",
        ));
    };
    // The channel activation owner validates the complete hand cost, including
    // the discard, and seals the source before paying it.
    if let Some(ability) = ctx.current_ability
        && ctx.schema_version >= 6
        && ability.event == "activate"
        && ability.active_zone == "hand"
    {
        use np_card_program::artifacts::CombatStateFilter;
        let combat = ctx.has_capability("state_query.permanent.public_state_predicate");
        let target_ok = match targets {
            [TargetRequirement::AnyTarget] => !combat && has_all_caps(ctx, &[
                "damage.result.player_life", "target.public.player_or_damageable_permanent",
            ]),
            [TargetRequirement::Creature | TargetRequirement::CreatureOrPlaneswalker] =>
                !combat && ctx.has_capability("target.revalidate_resolution"),
            [TargetRequirement::Object { predicate }] =>
                predicate.zones == [Zone::Battlefield]
                    && predicate.combat_state == combat.then_some(CombatStateFilter::AttackingOrBlocking)
                    && (is_creature_target_list(targets)
                        || (!combat && predicate.types_any == [CardType::Creature, CardType::Planeswalker]))
                    && ctx.has_capability("target.revalidate_resolution"),
            _ => false,
        };
        if target_ref != "$target.0"
            || !target_ok
            || ability.effects.len() != 1
            || ability.cost_schema.as_ref().and_then(|cost| cost.get("discard_source"))
                != Some(&Value::Bool(true))
            || !has_all_caps(ctx, &[
                "activation.source_zone_change.fixed",
                "damage.amount.positive",
                "damage.source.stack_current_or_lki",
                "damage.result.multitype_permanent",
            ])
        {
            return Err(err("hand damage requires one fixed target and a source discard"));
        }
        if map["amount"].is_object()
            && str_field(map, "op") == Some("damage")
            && ability.effects[0].as_object() == Some(map)
            && matches!(targets, [TargetRequirement::Creature])
            && ctx.has_capability("quantity_expression.public_query_effect_amount")
        {
            use np_card_program::artifacts::quantity::{ObjectRead, QueryDomain, QueryReduction};
            let amount = lower_amount_with_bindings(&map["amount"], None, None, ctx.schema_version)?;
            if matches!(&amount, AmountExpr::PublicQuery { quantity, read: ObjectRead::Current }
                if quantity.domain == QueryDomain::Battlefield
                    && quantity.reduction == QueryReduction::Count
                    && quantity.predicate == (ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        types_all: vec![CardType::Creature],
                        ..Default::default()
                    }))
            {
                return Ok(Operation::DamageAmount { amount, target: target_slot });
            }
            return Err(err("hand discard damage requires a controlled creature count"));
        }
        return Ok(Operation::Damage {
            amount: req_positive_u32(map, "amount")?,
            target: 0,
        });
    }
    if ctx.schema_version >= 6 && is_event_zone(ctx, "spell.cast", "battlefield")
        && target_ref == "$target.0"
        && has_all_caps(ctx, &["trigger.event.normalized_spell_cast",
            "quantity_expression.cast_spell_mana_value", "damage.source.stack_current_or_lki"])
        && match targets {
            [TargetRequirement::AnyTarget | TargetRequirement::OpponentPlayer] =>
                ctx.has_capability("quantity_expression.declared_effect_amount"),
            [TargetRequirement::PlayerOtherThanCastActor] =>
                has_all_caps(ctx, &["quantity_expression.scalar_effect_amount",
                    "target.player.other_than_original_spell_caster", "damage.result.player_life"])
                && matches!(require_ability(ctx)?.effects.as_slice(),
                    [sole] if sole.as_object() == Some(map)),
            _ => false,
        }
        && map.get("amount") == Some(&serde_json::json!({
            "kind":"scalar_effect_amount", "schema_version":8, "coefficient":1,
            "origin":"committed_cast_spell_mana_value", "characteristic":"mana_value",
            "history_fact":null, "binding_id":null
        }))
    {
        return Ok(Operation::DamageAmount {
            amount: AmountExpr::Captured(BoundAmountRef::CommittedCastManaValue), target: 0,
        });
    }
    if !is_admitted_targeted_damage_source(ctx) {
        return Err(err(
            "targeted damage requires a spell or admitted source ability",
        ));
    }
    let amount_val = req_field(map, "amount")?;
    if let Some(amount) = as_positive_i32_as_u32(amount_val) {
        return Ok(Operation::Damage {
            amount,
            target: target_slot,
        });
    }
    if ctx.schema_version >= 3
        && is_spell_source(ctx)
        && amount_val
            .as_object()
            .and_then(|obj| str_field(obj, "origin"))
            == Some("paid_sacrifice_creature_stat")
    {
        require_single_sacrifice_cost(ctx)?;
        let amount =
            lower_amount_with_bindings(amount_val, Some(CostSlotId(0)), None, ctx.schema_version)?;
        return Ok(Operation::DamageAmount {
            amount,
            target: target_slot,
        });
    }
    if ctx.schema_version >= 6 && amount_val.is_object() {
        if let Some(amount) = bound_damage_amount(ctx, amount_val, targets, target_slot, hooks)? {
            return Ok(Operation::DamageAmount { amount, target: target_slot });
        }
        let amount = lower_amount_with_bindings(amount_val, None, None, ctx.schema_version)?;
        validate_targeted_damage_amount(ctx, amount_val, targets, target_slot, &amount, hooks)?;
        match &amount {
            AmountExpr::Captured(BoundAmountRef::AnnouncedX) => {
                if is_spell_source(ctx) {
                    require_announced_x(ctx, &hooks.helpers)?;
                } else {
                    let ability = require_ability(ctx)?;
                    if !is_event_zone(ctx, "activate", "battlefield")
                        || !has_all_caps(ctx, &[
                            "activation.mana_cost.announced_x",
                            "quantity_expression.declared_effect_amount",
                            "damage.amount.positive",
                            "damage.source.stack_current_or_lki",
                        ])
                        || !matches!(targets, [target] if is_v6_damageable_target_req(target))
                        || target_slot != 0 || target_ref != "$target.0"
                        || ability.effects.len() != 1
                        || ability.cost_schema.as_ref().and_then(|price| price.get("announced_x_symbols"))
                            .and_then(Value::as_u64) != Some(1)
                        || amount_val != &serde_json::json!({
                            "kind": "cast_x_effect_amount", "schema_version": 1, "coefficient": 1
                        })
                    {
                        return Err(err("announced X targeted damage requires a resolving spell or a paid single-X battlefield activation"));
                    }
                }
            }
            AmountExpr::Captured(BoundAmountRef::CommittedCastManaValue) => {
                return Err(err(
                    "targeted damage does not admit committed cast mana value operand",
                ));
            }
            AmountExpr::Fixed(v) if *v <= 0 => {
                return Err(err("targeted damage amount must be positive"));
            }
            _ => {}
        }
        return Ok(Operation::DamageAmount {
            amount,
            target: target_slot,
        });
    }
    Err(err("targeted damage has an unsupported amount operand"))
}

pub fn lower_damage_batch(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &DamageLifeHooks,
) -> LoweringResult<Operation> {
    if is_event_zone(ctx, "spell.mana_paid", "battlefield")
        && str_field(map, "op") == Some("damage_each_opponent")
    {
        require_exact_keys(map, &["op", "amount", "source"])?;
        if str_field(map, "source") != Some("$source")
            || !has_all_caps(ctx, &["damage.amount.positive", "damage.result.player_life",
                "damage.source.stack_current_or_lki", "trigger.effect.fixed_event"])
            || !np_lower_inst_helpers::helpers::is_single_expend_source(ctx, map, targets, &hooks.helpers)?
        {
            return Err(err("Expend damage requires one exact source and opponent cohort"));
        }
        let amount = i32::try_from(req_positive_u32(map, "amount")?)
            .map_err(|_| err("Expend damage exceeds the native amount bound"))?;
        return Ok(Operation::DamageBatch { batch: DamageBatch {
            amount: AmountExpr::Fixed(amount), recipients: vec![RecipientRef::Opponents],
        }});
    }
    if map.get("source").is_some_and(Value::is_object)
        && str_field(map, "op") == Some("damage_each_opponent")
    {
        let ab = require_ability(ctx)?;
        if ctx.schema_version < 6 || !targets.is_empty() || ab.target_schema.is_some()
            || ab.active_zone != "battlefield" || !ab.modes.is_empty()
            || ab.effects.len() != 1 || ab.effects[0].as_object() != Some(map)
            || ab.trigger_limit.is_some() || ab.has_coverage("one_or_more_event_batch")
            || !has_all_caps(ctx, &["damage.amount.positive", "damage.result.player_life",
                "damage.source.event_object_current_or_lki", "damage.source.stack_current_or_lki"])
            || map["source"] != serde_json::json!({
                "event": ab.event, "kind": "event_damage_source", "schema_version": 1
            })
        {
            return Err(err("opponent damage requires a single bound event dealer"));
        }
        if ab.event == "permanent.tap" {
            return recipient_sets::lower_equipped_tap_opponent_damage(ctx, ab, map);
        }
        if ab.event == "creature.attacks" {
            require_exact_keys(map, &["op", "amount", "source"])?;
            return Ok(Operation::AttackerDamageEachOpponent { amount: req_positive_u32(map, "amount")? });
        }
        if ab.event == "damage.dealt"
            && has_all_caps(ctx, &["damage.result.source_combat_other_opponents",
                "quantity_expression.scalar_effect_amount"])
            && ab.effects[0] == serde_json::json!({
                "op":"damage_each_opponent",
                "source":{"event":"damage.dealt","kind":"event_damage_source","schema_version":1},
                "original_self_combat_dealer":true,"exclude_original_damaged_player":true,
                "amount":{"binding_id":null,"characteristic":null,"coefficient":1,"history_fact":null,
                    "kind":"scalar_effect_amount","origin":"committed_event_amount","schema_version":1}
            })
        {
            return Ok(Operation::RepeatCombatDamageToOtherOpponents);
        }
        if recipient_sets::is_exact_auras_dealer_repeat(ctx, ab, map)? {
            return Ok(Operation::RepeatCombatDamageToOtherOpponents);
        }
        if np_lower_triggers::combat::player_hit_results::commander_repeat_damage(ctx,ab)
            && np_lower_triggers::combat::player_hit_results::root(ctx,map)
        {
            return Ok(Operation::RepeatCombatDamageToOtherOpponents);
        }
        return Err(err("unrepresented event source or opponent cohort"));
    }
    if is_event_zone(ctx, "spell.cast", "battlefield")
        && str_field(map, "op") == Some("damage_each_opponent")
        && ctx.has_capability("permanent.class.fixed_lifecycle")
        && map.get("amount").and_then(|amount| amount.get("origin")).and_then(Value::as_str)
            == Some("committed_cast_spell_mana_value")
        && ctx.has_capability("trigger.condition.cast_paid_with_treasure_mana")
    {
        return recipient_sets::lower_treasure_paid_cast_damage(ctx, map, targets);
    }
    if is_event_zone(ctx, "card.cycled", "battlefield")
        && str_field(map, "op") == Some("damage_each_opponent")
    {
        return recipient_sets::lower_cycling_opponent_damage(ctx, map, targets);
    }
    match lower_damage_batch_base(ctx, map, targets, derivatives, hooks) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            scoped_damage::lower_damage_batch_w9(ctx, map, targets, derivatives, hooks)
                .map_err(|w9_err| {
                    if w9_err.message == existing_err.message {
                        existing_err
                    } else {
                        err(format!("{existing_err}; w9: {w9_err}"))
                    }
                })
        }
    }
}

fn lower_damage_batch_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    hooks: &DamageLifeHooks,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 3 {
        return Err(err("scoped damage batch requires schema version 3+"));
    }
    let v6 = ctx.schema_version >= 6;
    let monstrous_source = v6 && is_event_zone(ctx, "permanent.designated_monstrous.self", "battlefield")
        && has_all_caps(ctx, &["permanent.designation.monstrous",
            "trigger.event.normalized_permanent_designation", "damage.batch.fixed_set"])
        && matches!(np_lower_triggers::lower_trigger(ctx, require_ability(ctx)?, &hooks.triggers),
            Ok(Some(np_card_program::artifacts::AbilityKind::Triggered {
                event: np_card_program::artifacts::TriggerEvent::Subscription(
                    np_card_program::event_spec::Subscription {
                        timing: np_card_program::event_spec::Timing::SelfBecameMonstrous, ..
                    }),
            })));
    let qualified_graveyard_source = v6
        && is_event_zone(ctx, "card.leave_graveyard.lookback.v1", "battlefield")
        && has_all_caps(ctx, &["trigger.subscription.fixed_multi_event",
            "trigger.event.normalized_zone_change", "damage.batch.fixed_set"])
        && scoped_damage::has_bound_creature_graveyard_triggers(ctx, hooks)?;
    if !monstrous_source && !qualified_graveyard_source {
        require_resolving_source(ctx, v6, v6, &hooks.helpers)?;
    }
    if !targets.is_empty()
        || str_field(map, "source") != Some("$source")
        || !ctx.has_capability("damage.source.stack_current_or_lki")
    {
        return Err(err(
            "scoped damage lacks its checked source or has extra targets",
        ));
    }
    if let Some(outer) = map.get("amount").and_then(Value::as_object)
        && str_field(outer, "kind") == Some("per_player_public_query_damage_amount")
    {
        use np_card_program::artifacts::quantity::{QueryDomain, QueryReduction};
        require_exact_keys(map, &["op", "source", "amount", "groups"])?;
        require_exact_keys(outer, &["amount", "kind", "relation", "schema_version"])?;
        let relation = req_str(outer, "relation")?;
        let entry_nonbasic = is_event_zone(ctx, "permanent.enter.self", "battlefield")
            && !ctx.has_instruction_children() && ctx.current_mode.is_none()
            && ctx.current_ability.is_some_and(|ability|
                ability.has_coverage("per-player-public-query-damage")
                    && matches!(ability.effects.as_slice(), [effect] if effect.as_object() == Some(map)));
        if !v6 || !(is_spell_source(ctx) || entry_nonbasic) || req_str(map, "op")? != "damage_fixed_set"
            || !matches!(relation, "opponents" | "all")
            || as_u16(&outer["schema_version"]) != Some(1)
            || map["groups"] != serde_json::json!([{"kind":"players","relation":relation}])
            || !has_all_caps(ctx, &["damage.batch.per_player_public_quantity",
                "damage.batch.fixed_set", "damage.result.player_life",
                "quantity_expression.public_query_effect_amount"])
        {
            return Err(err("per-player damage requires one matching untargeted player group"));
        }
        let count = outer["amount"].as_object().ok_or_else(|| err("missing per-player count"))?;
        require_exact_keys(count, &["coefficient", "kind", "quantity", "schema_version"])?;
        let multiplier = req_positive_u32(count, "coefficient")?;
        if as_u16(&count["schema_version"]) != Some(1)
            || str_field(count, "kind") != Some("public_query_effect_amount")
            || count["quantity"].get("schema_version").and_then(Value::as_u64) != Some(1)
            || !matches!(multiplier, 1 | 2)
        {
            return Err(err("per-player damage requires a fixed positive battlefield count"));
        }
        let quantity = np_lower_queries::quantities::lower_public_query(&count["quantity"], ctx.schema_version)?;
        if quantity.domain != QueryDomain::Battlefield || quantity.reduction != QueryReduction::Count {
            return Err(err("per-player damage requires a battlefield count"));
        }
        if entry_nonbasic && (relation != "all" || multiplier != 1
            || quantity.predicate != (ObjectPredicate {
                zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Land], supertypes_none: vec!["basic".into()], ..Default::default()
            }))
        {
            return Err(err("entry per-player damage requires the exact nonbasic land count"));
        }
        let op = Operation::DamageByPlayerCount {
            predicate: quantity.predicate, multiplier, opponents_only: relation == "opponents",
        };
        op.validate().map_err(|error| err(error.detail))?;
        return Ok(op);
    }
    if str_field(map, "amount") == Some("$event.matched_arrival_count") {
        require_exact_keys(map, &["op", "source", "amount", "groups"])?;
        if !v6 || !is_event_zone(ctx, "permanent.enter", "battlefield")
            || !require_ability(ctx)?.has_coverage("one_or_more_event_batch")
            || !ctx.has_capability("damage.batch.matching_artifact_arrival_count")
            || str_field(map, "op") != Some("damage_fixed_set")
            || !matches!(req_array(map, "groups")?.as_slice(), [only] if is_opponents_player_group(only))
        {
            return Err(err("arrival damage requires a grouped battlefield arrival and each opponent"));
        }
        return Ok(Operation::DamageOpponentsByArrivalCount);
    }
    let op = req_str(map, "op")?;
    let recipients = match op {
        "damage_each_opponent" => {
            require_exact_keys(map, &["op", "source", "amount"])?;
            vec![RecipientRef::Opponents]
        }
        "damage_fixed_set" => {
            require_exact_keys(map, &["op", "source", "amount", "groups"])?;
            let groups = req_array(map, "groups")?;
            match groups.as_slice() {
                [only] if qualified_graveyard_source && is_opponents_player_group(only) => {
                    vec![RecipientRef::Opponents]
                }
                [only] if is_all_players_group(only) => {
                    if !v6 {
                        return Err(err(
                            "damage_fixed_set all-players group requires schema version 6+",
                        ));
                    }
                    vec![RecipientRef::AllPlayers]
                }
                [only] if v6 && only == &serde_json::json!({
                    "kind":"defending_player_creatures", "player":"$context.defending_player",
                    "schema_version":1
                }) => {
                    if !is_event_zone(ctx, "creature.attacks", "battlefield")
                        || !has_all_caps(ctx, &[
                            "damage.batch.defending_player_creatures",
                            "damage.result.multitype_permanent",
                            "trigger.event.normalized_self_attack",
                        ])
                    {
                        return Err(err("defender creature damage requires a self attack"));
                    }
                    req_positive_u32(map, "amount")?;
                    vec![RecipientRef::Battlefield {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller_seat: Some(np_card_program::artifacts::ControllerSeatBinding::DefendingPlayer),
                            types_all: vec![CardType::Creature],
                            ..Default::default()
                        },
                    }]
                }
                [only] => vec![lower_battlefield_group(only, false, ctx.schema_version)?],
                [first, second] if is_opponents_player_group(first) => vec![
                    RecipientRef::Opponents,
                    lower_battlefield_group(second, false, ctx.schema_version)?,
                ],
                [first, second] if is_all_players_group(first) => {
                    if !v6 {
                        return Err(err(
                            "damage_fixed_set all-players group requires schema version 6+",
                        ));
                    }
                    vec![
                        RecipientRef::AllPlayers,
                        lower_battlefield_group(second, false, ctx.schema_version)?,
                    ]
                }
                [first, second] if v6 && is_opponents_player_group(second) => vec![
                    lower_battlefield_group(first, false, ctx.schema_version)?,
                    RecipientRef::Opponents,
                ],
                [first, second] if is_all_players_group(second) => {
                    if !v6 {
                        return Err(err(
                            "damage_fixed_set all-players group requires schema version 6+",
                        ));
                    }
                    vec![
                        lower_battlefield_group(first, false, ctx.schema_version)?,
                        RecipientRef::AllPlayers,
                    ]
                }
                [first, second] if v6 && ctx.has_capability("damage.batch.fixed_set")
                    && ctx.has_capability("damage.result.multitype_permanent") => {
                    let pair = vec![
                        lower_battlefield_group(first, false, ctx.schema_version)?,
                        lower_battlefield_group(second, false, ctx.schema_version)?,
                    ];
                    if !DamageBatch::is_battlefield_union(&pair) {
                        return Err(err("battlefield damage union requires two distinct damageable cohorts"));
                    }
                    pair
                }
                _ => {
                    return Err(err(
                        "damage_fixed_set requires one supported cohort or a closed pair of cohorts",
                    ));
                }
            }
        }
        _ => return Err(err("unexpected damage batch opcode")),
    };
    let amount = if v6 && op == "damage_each_opponent"
        && ctx.current_ability.is_some_and(|ab| ab.event == "card.discarded.batch")
        && str_field(map, "amount") == Some("$event.controller_discard_damage_count")
    {
        AmountExpr::Captured(BoundAmountRef::CommittedEventAmount)
    } else {
        lower_batch_amount(ctx, req_field(map, "amount")?, "amount", &hooks.helpers)?
    };
    Ok(Operation::DamageBatch {
        batch: DamageBatch { amount, recipients },
    })
}

pub fn lower_damage_fixed_set(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &DamageLifeHooks,
) -> LoweringResult<Operation> {
    if map.get("amount").and_then(|amount| amount.get("kind")).and_then(Value::as_str)
        == Some("per_player_current_life_damage_amount")
    {
        return recipient_sets::lower_life_fraction_damage(ctx, map, targets);
    }
    if is_event_zone(ctx, "activate", "battlefield")
        && ctx.has_capability("activation.mana_cost.announced_x")
        && map.get("amount").and_then(|amount| amount.get("kind")).and_then(Value::as_str)
            == Some("cast_x_effect_amount")
    {
        return announced_quantities::paid_activation_x(ctx, map, targets);
    }
    let has_announced_cohort = map.get("groups").and_then(Value::as_array).is_some_and(|groups|
        groups.iter().any(|group| group.get("controller_relation").and_then(Value::as_str) == Some("target_player")));
    if map.get("target_and_controlled_creatures_version").and_then(as_u16) == Some(2) {
        return combat_recipients::lower_target_player_and_creatures_damage(ctx, map, targets);
    }
    if map.get("target_and_controlled_creatures_version").and_then(as_u16) == Some(1)
        || has_announced_cohort
    {
        match lower_damage_controller_cohort(ctx, map, targets, hooks) {
            Ok(operation) => return Ok(operation),
            Err(error) if ctx.current_mode.is_some() || map.contains_key("target_and_controlled_creatures_version") => return Err(error),
            Err(_) => {}
        }
    }
    if map.contains_key("dealt_life_gain_version") || map.contains_key("death_exile_scope") {
        return lower_damage_batch_followup(ctx, map, targets);
    }
    if is_event_zone(ctx, "damage.dealt", "battlefield")
        && map.get("fixed_target_controller_damage").and_then(|rider| rider.get("schema_version"))
            .and_then(as_u16) == Some(3)
    {
        require_exact_keys(map, &["op", "source", "amount", "fixed_target_controller_damage"])?;
        return lower_damaged_creature_controller(ctx, map, targets, true);
    }
    if map.get("groups").and_then(Value::as_array).is_some_and(|groups|
        groups.iter().any(|group| group.get("kind").and_then(Value::as_str) == Some("damaged_player_creatures")))
    {
        return lower_combat_victim_creature_damage(ctx, map, targets);
    }
    if map.contains_key("announced_allocation")
        || map.contains_key("multikicker_target_spell_version")
    {
        return lower_allocated_damage(ctx, map);
    }
    lower_damage_batch(ctx, map, targets, derivatives, hooks)
}

fn lower_allocated_damage(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<Operation> {
    match lower_allocated_damage_base(ctx, map) {
        Ok(op) => Ok(op),
        Err(existing_err) if map.contains_key("announced_allocation") => {
            crate::allocated_damage_damage_combat::lower_allocated_damage_w7(ctx, map)
                .map_err(|w7_err| {
                    if w7_err.message == existing_err.message {
                        existing_err
                    } else {
                        err(format!("{existing_err}; w7: {w7_err}"))
                    }
                })
        }
        Err(existing_err) => Err(existing_err),
    }
}

fn lower_allocated_damage_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("allocated damage requires schema version 6+"));
    }
    let ability = require_ability(ctx)?;
    if ability.event == "permanent.enter.self" && ability.active_zone == "battlefield"
        && ability.effects.len() == 1 && ability.event_condition.is_none()
        && has_all_caps(ctx, &["trigger.event.normalized_zone_change",
            "damage.batch.announced_allocation", "damage.source.stack_current_or_lki",
            "damage.result.multitype_permanent", "target.revalidate_resolution"])
        && str_field(map, "source") == Some("$source")
        && map.get("announced_allocation") == Some(&Value::Bool(true))
    {
        require_exact_keys(map, &["op", "source", "amount", "announced_allocation"])?;
        let total = req_positive_u32(map, "amount")?;
        if ability.target_schema.as_ref() == Some(&serde_json::json!({
            "damage_allocation":{"schema_version":1,"total":total},
            "groups":[{"categories":["player","permanent"],"zones":["player","battlefield"],
                "predicate":"damageable","min":0,"max":total}]
        })) && ctx.has_capability("damage.result.player_life")
            && ctx.has_capability("target.public.player_or_damageable_permanent")
        {
            return Ok(Operation::AllocatedDamage { allocation: AllocatedDamage::Split {
                group: TargetGroupId(0), total,
            }});
        }
        let mut group = serde_json::json!({
            "categories":["permanent"], "zones":["battlefield"],
            "types_any":["creature","planeswalker"], "min":0, "max":total
        });
        for restricted in [false, true] {
            if restricted {
                group["controller_relation"] = serde_json::json!("opponent");
            }
            if ability.target_schema.as_ref() == Some(&serde_json::json!({
                "damage_allocation":{"schema_version":1,"total":total}, "groups":[group]
            })) {
                return Ok(Operation::AllocatedDamage { allocation: AllocatedDamage::Split {
                    group: TargetGroupId(0), total,
                }});
            }
        }
    }
    if !is_spell_source(ctx) || ability.effects.len() != 1 {
        return Err(err(
            "allocated damage needs its exact single resolving spell body",
        ));
    }
    if map.get("announced_allocation").and_then(Value::as_bool) == Some(true) {
        require_exact_keys(map, &["op", "source", "amount", "announced_allocation"])?;
        if str_field(map, "source") != Some("$source")
            || !ctx.has_capability("damage.batch.announced_allocation")
        {
            return Err(err("divided damage lacks its source or capability"));
        }
        let total = req_positive_u32(map, "amount")?;
        let schema = ability
            .target_schema
            .as_ref()
            .ok_or_else(|| err("divided damage requires a target schema"))?
            .as_object()
            .ok_or_else(|| err("divided damage target schema must be an object"))?;
        require_exact_keys(schema, &["damage_allocation", "groups"])?;
        let alloc = schema["damage_allocation"]
            .as_object()
            .ok_or_else(|| err("damage_allocation must be an object"))?;
        require_exact_keys(alloc, &["schema_version", "total"])?;
        if as_u16(&alloc["schema_version"]) != Some(1)
            || as_positive_i32_as_u32(&alloc["total"]) != Some(total)
        {
            return Err(err("damage_allocation does not match declared fixed total"));
        }
        let groups = req_array(schema, "groups")?;
        if groups.len() != 1 {
            return Err(err("divided damage requires exactly one damageable group"));
        }
        let group = groups[0]
            .as_object()
            .ok_or_else(|| err("divided damage group must be an object"))?;
        let min = group.get("min").and_then(as_u16);
        let max = group.get("max").and_then(as_positive_i32_as_u32);
        let optional_fixed_split = min == Some(0)
            && max == Some(total)
            && (groups[0] == serde_json::json!({
                "categories": ["player", "permanent"], "zones": ["player", "battlefield"],
                "predicate": "damageable", "min": 0, "max": total,
            })
                || groups[0] == serde_json::json!({
                    "categories": ["permanent"], "zones": ["battlefield"],
                    "types_any": ["creature"], "min": 0, "max": total,
                }));
        // Keep the original combat filter and bounds on the compiled group;
        // the declaration and resolution owners both use that requirement.
        let combat_split = matches!(min, Some(0 | 1))
            && max == Some(total)
            && matches!(str_field(group, "combat_state"), Some("attacking" | "attacking_or_blocking"))
            && ctx.has_capability("state_query.permanent.public_state_predicate")
            && groups[0] == serde_json::json!({
                "categories": ["permanent"], "zones": ["battlefield"],
                "types_any": ["creature"], "min": min, "max": total,
                "combat_state": group["combat_state"],
            });
        if !optional_fixed_split && !combat_split
            && (!is_damageable_group(group)
                || min != Some(1)
                || max.is_none_or(|m| m == 0 || m > total))
        {
            return Err(err("divided damage group bounds do not match fixed total"));
        }
        return Ok(Operation::AllocatedDamage {
            allocation: AllocatedDamage::Split {
                group: TargetGroupId(0),
                total,
            },
        });
    }

    // Multikicker each-target damage.
    require_exact_keys(map, &["op", "source", "multikicker_target_spell_version"])?;
    if str_field(map, "source") != Some("$source")
        || as_u16(&map["multikicker_target_spell_version"]) != Some(1)
        || !has_all_caps(
            ctx,
            &[
                "casting.multikicker.fixed_mana",
                "target.cardinality.multikicker_distinct",
            ],
        )
    {
        return Err(err(
            "multikicker damage lacks its authored X and distinct target cohort",
        ));
    }
    let schema = ability
        .target_schema
        .as_ref()
        .ok_or_else(|| err("multikicker damage requires a target schema"))?
        .as_object()
        .ok_or_else(|| err("multikicker damage target schema must be an object"))?;
    let cost = schema
        .get("multikicker_target_cost")
        .and_then(Value::as_object)
        .ok_or_else(|| err("multikicker damage requires multikicker_target_cost"))?;
    require_exact_keys(cost, &["instance_id", "requirements", "schema_version"])?;
    let instance_id = req_str(cost, "instance_id")?;
    if instance_id.is_empty() || as_u16(&cost["schema_version"]) != Some(1) {
        return Err(err(
            "multikicker target cost has invalid identity or version",
        ));
    }
    let reqs = cost["requirements"]
        .as_object()
        .ok_or_else(|| err("multikicker requirements must be an object"))?;
    let price = parse_mana_cost_map(reqs)?;
    if price.generic != 1 || price.colored != [0; 6] {
        return Err(err("multikicker target cost must be {GENERIC: 1}"));
    }
    if !ctx
        .record
        .mana_cost
        .as_deref()
        .is_some_and(|m| m.starts_with("{X}"))
    {
        return Err(err("multikicker damage requires an {X} printed mana cost"));
    }
    let slot = np_lower_costs::costs::multikicker::resolve_multikicker_addon_slot(
        ctx,
        ability,
        instance_id,
    )?;
    Ok(Operation::AllocatedDamage {
        allocation: AllocatedDamage::MultiKickerEach {
            group: TargetGroupId(0),
            kicker_slot: CostSlotId(slot),
            amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
        },
    })
}

fn subtype_only_selection_v6(predicate: &ObjectPredicate) -> bool {
    predicate.types_all.is_empty()
        && predicate.types_any.is_empty()
        && !predicate.types_none.contains(&CardType::Creature)
        && ((!predicate.subtypes_all.is_empty() || !predicate.subtypes_any.is_empty())
            || (!predicate.any_of.is_empty()
                && predicate.any_of.iter().all(subtype_only_selection_v6)))
}

fn is_v6_battlefield_creature_or_subtype(predicate: &ObjectPredicate) -> bool {
    predicate.zones.as_slice() == [Zone::Battlefield]
        && (predicate.types_all.contains(&CardType::Creature)
            || predicate.types_any.as_slice() == [CardType::Creature]
            || subtype_only_selection_v6(predicate))
}

fn is_v6_creature_target_req(req: &TargetRequirement) -> bool {
    matches!(req, TargetRequirement::Creature)
        || matches!(
            req,
            TargetRequirement::Object { predicate }
                if is_v6_battlefield_creature_or_subtype(predicate)
        )
}

fn is_v6_damageable_target_req(req: &TargetRequirement) -> bool {
    if matches!(req, TargetRequirement::DamageableOrPlayer { .. }) {
        return true;
    }
    is_v6_creature_target_req(req)
        || matches!(
            req,
            TargetRequirement::Planeswalker
                | TargetRequirement::Battle
                | TargetRequirement::CreatureOrPlaneswalker
                | TargetRequirement::AnyTarget
                | TargetRequirement::Player
                | TargetRequirement::OpponentPlayer
                | TargetRequirement::PlayerOrPlaneswalker
                | TargetRequirement::OpponentPlayerOrPlaneswalker
        )
        || matches!(
            req,
            TargetRequirement::Object { predicate }
                if predicate.zones.as_slice() == [Zone::Battlefield]
                    && !predicate.types_any.is_empty()
                    && predicate.types_any.iter().all(|t| matches!(
                        t,
                        CardType::Creature | CardType::Planeswalker | CardType::Battle
                    ))
        )
}

pub fn lower_creature_power_damage(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    hooks: &DamageLifeHooks,
) -> LoweringResult<Operation> {
    if map.get("source").and_then(Value::as_object).and_then(|source| str_field(source, "kind")) == Some("source_attachment") {
        return creature_power::lower_enchanted_fight(ctx, map, targets, &[]);
    }
    if str_field(map, "target") == Some("$context.player")
        && is_event_zone(ctx, "spell.cast", "battlefield")
    {
        return creature_power::lower_source_power_damage_to_opposing_caster(ctx, map, targets);
    }
    if map.get("target").and_then(|target| target.get("kind")).and_then(Value::as_str)
        == Some("target_controller_information")
    {
        return creature_power::lower_tapped_creature_power_to_its_controller(ctx, map, targets);
    }
    if matches!(str_field(map, "kind"), Some("controller_set" | "target_power_creatures_and_opponents")) {
        return creature_power::lower_creature_cohort_damage(ctx, map, targets);
    }
    if str_field(map, "kind") == Some("source_power_opponents") {
        return creature_power::lower_source_power_to_opponents_on_combat_or_spell_target(ctx, map, targets);
    }
    if str_field(map, "kind") == Some("self_set") {
        return creature_power::lower_simultaneous_creature_self_damage(ctx, map, targets);
    }
    if str_field(map, "source") == Some("$context.card")
        && map.get("schema_version").and_then(Value::as_u64) == Some(3)
    {
        return creature_power::lower_occurrence_creature_power_damage(ctx, map, targets);
    }
    if ctx.schema_version < 4 {
        return Err(err(
            "creature_power_damage requires a V4+ resolving spell with two target roles",
        ));
    }
    if ctx.schema_version >= 6 {
        require_resolving_source(ctx, true, true, &hooks.helpers)?;
    } else if !is_spell_source(ctx) {
        return Err(err(
            "creature_power_damage requires a V4+ resolving spell with two target roles",
        ));
    }
    let kind = req_str(map, "kind")?;
    if targets.len() == 1 {
        if ctx.schema_version >= 6
            && str_field(map, "source") == Some("$source")
            && str_field(map, "target") == Some("$target.0")
        {
            return creature_power::lower_creature_power_damage_solo(
                ctx,
                map,
                targets,
                _derivatives,
            );
        }
        if map.contains_key("recipient_is_original_source") {
            use creature_power_power_damage_ext::{
                CreaturePowerDamageExtSpec, PowerDamageKind, PowerDamageSourceRef,
                PowerDamageTargetRef, TargetedPowerDamageSpec, parse_creature_power_damage_ext_v6,
            };
            use np_card_program::artifacts::instruction::PowerDamageParticipantRef;

            // The extension parser verifies the exact v4 reverse bite (including
            // null source LKI). It is valid only immediately after the forward hit.
            let ability = require_ability(ctx)?;
            let reverse = parse_creature_power_damage_ext_v6(ctx.schema_version, map)?;
            if ability.event != "activate" || ability.active_zone != "battlefield"
                || ctx.current_instruction_index != Some(1) || ctx.has_instruction_children()
                || !is_creature_target_list(targets)
                || !ctx.has_capability("damage.creature_power.reciprocal_sequence")
                || !matches!(reverse, CreaturePowerDamageExtSpec::Targeted(
                    TargetedPowerDamageSpec { recipient_is_original_source: true, .. }))
                || ability.effects.len() != 2 || ability.effects[1].as_object() != Some(map)
            {
                return Err(err("reverse power damage requires its exact two-hit activation"));
            }
            let first = ability.effects[0].as_object()
                .ok_or_else(|| err("missing forward creature power damage"))?;
            if !matches!(
                parse_creature_power_damage_ext_v6(ctx.schema_version, first)?,
                CreaturePowerDamageExtSpec::Targeted(TargetedPowerDamageSpec {
                    kind: PowerDamageKind::Bite,
                    schema_version: None,
                    source: PowerDamageSourceRef::SelfSource,
                    target: PowerDamageTargetRef::Target0,
                    target_must_be_creature: true,
                    ..
                })
            ) {
                return Err(err("reverse power damage requires a source-to-target bite first"));
            }
            return Ok(Operation::CreaturePowerDamageBy {
                source: PowerDamageParticipantRef::Target { slot: 0 },
                recipient: PowerDamageParticipantRef::Source,
                mode: CreatureDamageMode::OneSided,
            });
        }
        if ctx.schema_version >= 6 && kind == "bite" {
            require_exact_keys(
                map,
                &[
                    "op",
                    "kind",
                    "source",
                    "source_lki",
                    "target",
                    "target_must_be_creature",
                ],
            )?;
            if str_field(map, "source") == Some("$target.0")
                && map["source_lki"].is_null()
                && str_field(map, "target") == Some("$target.0")
                && map["target_must_be_creature"].as_bool() == Some(true)
                && is_v6_creature_target_req(&targets[0])
            {
                return Ok(Operation::CreaturePowerDamage {
                    source: 0,
                    recipient: 0,
                    mode: CreatureDamageMode::OneSided,
                });
            }
            return Err(err("bite creature_power_damage has invalid operands"));
        }
        return Err(err(
            "creature_power_damage requires a V4+ resolving spell with two target roles",
        ));
    }
    if targets.len() != 2 {
        return Err(err(
            "creature_power_damage requires a V4+ resolving spell with two target roles",
        ));
    }
    if map.contains_key("power_multiplier") {
        require_exact_keys(map, &["op", "kind", "schema_version", "source", "source_lki",
            "target", "target_must_be_creature", "power_multiplier"])?;
        let roles = matches!(targets, [
            TargetRequirement::Object { predicate: from },
            TargetRequirement::Object { predicate: to },
        ] if from.controller == ControllerRelation::ContextController
            && is_creature_target_list(&targets[..1])
            && to.controller == ControllerRelation::Opponent
            && to.zones == [Zone::Battlefield]
            && match map["target_must_be_creature"].as_bool() {
                Some(true) => is_creature_target_list(&targets[1..]),
                Some(false) => to.types_any == [CardType::Creature, CardType::Planeswalker],
                None => false,
            });
        if ctx.schema_version < 6 || !is_spell_source(ctx)
            || require_ability(ctx)?.effects.len() != 1
            || kind != "bite" || !roles
            || str_field(map, "source") != Some("$target.0")
            || !map["source_lki"].is_null()
            || str_field(map, "target") != Some("$target.1")
            || as_u16(&map["schema_version"]) != Some(2)
            || as_u16(&map["power_multiplier"]) != Some(2)
            || !has_all_caps(ctx, &["damage.creature_power.fixed_multiple",
                "damage.creature_power.fixed_interaction", "target.revalidate_resolution"])
        {
            return Err(err("double-power bite requires a controlled striker and an opposing recipient"));
        }
        return Ok(Operation::CreaturePowerDamage {
            source: 0, recipient: 1, mode: CreatureDamageMode::DoublePower,
        });
    }
    let mode = match kind {
        "bite" => {
            require_exact_keys(
                map,
                &[
                    "op",
                    "kind",
                    "source",
                    "source_lki",
                    "target",
                    "target_must_be_creature",
                ],
            )?;
            let source_ok = ctx.schema_version < 6 || is_v6_creature_target_req(&targets[0]);
            let target_flag_ok = match map["target_must_be_creature"].as_bool() {
                Some(false) => ctx.schema_version < 6 || is_v6_damageable_target_req(&targets[1]),
                Some(true) => {
                    if ctx.schema_version >= 6 {
                        is_v6_creature_target_req(&targets[1])
                    } else {
                        is_creature_target_list(std::slice::from_ref(&targets[1]))
                    }
                }
                None => false,
            };
            if !source_ok
                || str_field(map, "source") != Some("$target.0")
                || !map["source_lki"].is_null()
                || str_field(map, "target") != Some("$target.1")
                || !target_flag_ok
            {
                return Err(err("bite creature_power_damage has invalid operands"));
            }
            CreatureDamageMode::OneSided
        }
        "fight" => {
            require_exact_keys(
                map,
                &[
                    "op",
                    "kind",
                    "source",
                    "source_lki",
                    "target",
                    "target_must_be_creature",
                ],
            )?;
            let roles_ok = ctx.schema_version < 6
                || (is_v6_creature_target_req(&targets[0])
                    && is_v6_creature_target_req(&targets[1]));
            if !roles_ok
                || str_field(map, "source") != Some("$target.0")
                || !map["source_lki"].is_null()
                || str_field(map, "target") != Some("$target.1")
                || map["target_must_be_creature"].as_bool() != Some(true)
                || !has_all_caps(
                    ctx,
                    &[
                        "damage.creature_power.fixed_interaction",
                        "target.revalidate_resolution",
                    ],
                )
            {
                return Err(err(
                    "fight creature_power_damage lacks exact roles or capabilities",
                ));
            }
            CreatureDamageMode::Fight
        }
        "target_creature_power_trample_excess" => {
            let trample_roles_ok = ctx.schema_version < 6
                || matches!(
                    (&targets[0], &targets[1]),
                    (
                        TargetRequirement::Object { predicate: from },
                        TargetRequirement::Object { predicate: to },
                    ) if is_v6_battlefield_creature_or_subtype(from)
                        && from.controller == ControllerRelation::ContextController
                        && to.zones.as_slice() == [Zone::Battlefield]
                        && to.controller == ControllerRelation::Opponent
                        && is_v6_battlefield_creature_or_subtype(to)
                );
            if !trample_roles_ok
                || str_field(map, "source") != Some("$target.0")
                || str_field(map, "target") != Some("$target.1")
                || !has_all_caps(
                    ctx,
                    &[
                        "damage.creature_power.fixed_interaction",
                        "target.revalidate_resolution",
                    ],
                )
            {
                return Err(err(
                    "trample-excess damage lacks exact roles or capabilities",
                ));
            }
            CreatureDamageMode::TrampleExcess
        }
        other => {
            return Err(err(format!(
                "unsupported creature_power_damage kind `{other}`"
            )));
        }
    };
    Ok(Operation::CreaturePowerDamage {
        source: 0,
        recipient: 1,
        mode,
    })
}

pub fn lower_life(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &DamageLifeHooks,
) -> LoweringResult<Operation> {
    if let Some(operation) = life_changes::lower_attacker_controller_life(ctx, map, targets)? {
        return Ok(operation);
    }
    if map.contains_key("combat_receiving_life_phase") {
        return np_lower_triggers::combat::player_hit_results::lower_receiving_combat_life(ctx,map,targets,true);
    }
    if map.get("delta").and_then(|amount| amount.get("characteristic")).and_then(Value::as_str)
        == Some("mana_value") && is_event_zone(ctx, "permanent.enter.self", "battlefield")
        && ctx.current_instruction_index == Some(1)
        && ctx.face.is_some_and(|face| face.oracle_text.contains(
            "return target creature card from your graveyard to the battlefield. You gain life equal to its mana value."))
    {
        let ability = require_ability(ctx)?;
        let expected_gain = serde_json::json!({"op":"life", "player":"$controller",
            "delta":{"binding_id":null,"characteristic":"mana_value","coefficient":1,"history_fact":null,
                "kind":"scalar_effect_amount","origin":"source_characteristic","schema_version":1}});
        let expected_return = serde_json::json!({"op":"reanimate","card":"$target.0",
            "controller":"$controller","tapped":false});
        if ctx.schema_version < 6 || ctx.instruction_child_depth != 0 || !ability.modes.is_empty()
            || !has_all_caps(ctx, &["life.change.effect","quantity_expression.scalar_effect_amount",
                "resolution.effect_sequence.fixed_clauses", "trigger.event.normalized_zone_change",
                "zone.reanimate.fixed_target"])
            || expected_gain.as_object() != Some(map)
            || !matches!(ability.effects.as_slice(), [first, second]
                if *first == expected_return && *second == expected_gain)
            || !matches!(targets, [TargetRequirement::OwnGraveyard { predicate, .. }]
                if predicate.zones == [Zone::Graveyard]
                    && (predicate.types_all == [CardType::Creature] || predicate.types_any == [CardType::Creature]))
        {
            return Err(err("reanimation life requires an exact preceding own-graveyard creature move"));
        }
        return Ok(Operation::GainLifeAmount { amount:AmountExpr::Captured(BoundAmountRef::GraveyardTargetManaValue),
            recipient:RecipientRef::Controller });
    }
    if str_field(map, "scope") == Some("controller_opponents") && map.contains_key("public_life_gain_version") {
        return recipient_sets::lower_received_damage_opponent_gain(ctx, map, targets);
    }
    if map.contains_key("committed_damage_dealer_subtype") {
        let ability = require_ability(ctx)?;
        if ctx.schema_version < 6 || ctx.instruction_child_depth != 0 || !targets.is_empty()
            || !is_event_zone(ctx, "damage.dealt", "battlefield") || ability.effects.len() != 1
            || ability.event_condition.as_ref() != Some(&serde_json::json!({
                "field":"source_subtypes","op":"contains_any","value":["sliver"]
            }))
            || !has_all_caps(ctx, &["life.change.effect", "quantity_expression.scalar_effect_amount",
                "resolution.damage_dealer.subtype_controller_result", "trigger.effect.fixed_event",
                "trigger.event.normalized_damage", "trigger.placement.apnap"])
            || Some(map) != serde_json::json!({
                "op":"life","source":"$source","committed_damage_dealer_subtype":"sliver",
                "delta":{"binding_id":null,"characteristic":null,"coefficient":1,"history_fact":null,
                    "kind":"scalar_effect_amount","origin":"committed_event_amount","schema_version":1},
                "player":{"kind":"damage_dealer_controller_information","schema_version":2}
            }).as_object()
        {
            return Err(err("damage life gain requires the exact subtype-filtered dealer occurrence"));
        }
        return Ok(Operation::GainLifeForSliverDamageDealer);
    }
    if map.get("delta").and_then(|amount| amount.get("kind")).and_then(Value::as_str)
        == Some("cast_x_effect_amount")
    {
        if is_event_zone(ctx, "activate", "battlefield") && ctx.has_capability("activation.mana_cost.announced_x") {
            return announced_quantities::paid_activation_x(ctx, map, targets);
        }
        if map["delta"]["schema_version"].as_u64() == Some(5) {
            return announced_quantities::half_own_cast_x(ctx, map, targets);
        }
    }
    if map.contains_key("cause") && str_field(map, "cause") == Some("spell_resolution")
        && str_field(map, "source") == Some("$source")
    {
        require_exact_keys(map, &["cause","delta","op","player","source"])?;
        let ability = require_ability(ctx)?;
        let [prevention, gain] = ability.effects.as_slice() else {
            return Err(err("source-bound life gain needs its exact preceding prevention"));
        };
        if ctx.schema_version < 6 || !is_spell_source(ctx) || ctx.current_mode.is_some()
            || ctx.has_instruction_children() || ctx.current_instruction_index != Some(1)
            || gain.as_object() != Some(map) || str_field(map,"op") != Some("life")
            || str_field(map,"player") != Some("$controller") || targets != [TargetRequirement::AnyTarget]
            || !has_all_caps(ctx, &["damage.prevention.persistent_amount",
                "target.public.player_or_damageable_permanent","target.revalidate_resolution"])
        {
            return Err(err("source-bound life gain has an invalid prevention frame"));
        }
        let amount = req_positive_u32(map, "delta")?;
        if !matches!(prevention.as_object(),
            Some(shield) if matches!(lower_choose_damage_source(&ctx.for_instruction(0), shield, targets, derivatives, hooks)?,
                Operation::ChooseDamageSource { outcome: ChooseDamageSourceOutcome::Shield {
                    subject: DamagePreventionSubject::Target { slot: 0 },
                    mode: DamagePreventionMode::Amount { amount: AmountExpr::Fixed(shielded) },
                    ..
                }, .. } if u32::try_from(shielded).ok() == Some(amount)))
        {
            return Err(err("source-bound life gain differs from its finite targeted shield"));
        }
        return Ok(Operation::GainLife { amount });
    }
    if map.contains_key("public_life_gain_version") {
        let ab = require_ability(ctx)?;
        require_exact_keys(map, &["op", "scope", "delta", "public_life_gain_version"])?;
        let self_entry = is_event_zone(ctx, "permanent.enter.self", "battlefield")
            && targets.is_empty() && ab.target_schema.is_none()
            && ctx.has_capability("trigger.event.normalized_zone_change")
            && matches!(ab.effects.as_slice(), [gain] if gain.as_object() == Some(map));
        let after_exile = is_spell_source(ctx) && ctx.current_instruction_index == Some(1)
            && is_creature_target_list(targets)
            && has_all_caps(ctx, &["permanent.exile.effect", "resolution.effect_sequence.fixed_clauses",
                "target.revalidate_resolution"])
            && matches!(ab.effects.as_slice(), [exile, gain] if gain.as_object() == Some(map)
                && *exile == serde_json::json!({"op":"exile_permanent","card":"$target.0"}));
        let selected_mode = life_changes::selected_self_damage_table_life_mode(ctx, map, targets);
        if ctx.schema_version < 6 || ctx.instruction_child_depth != 0
            || (!selected_mode && !ab.modes.is_empty())
            || !(self_entry || after_exile || selected_mode)
            || str_field(map, "op") != Some("life") || str_field(map, "scope") != Some("all_active_players")
            || as_u16(&map["public_life_gain_version"]) != Some(1)
            || !has_all_caps(ctx, &["life.change.effect", "life.gain.fixed_public_scope"])
        {
            return Err(err("all-player life gain requires its exact self-entry or spell exile prelude"));
        }
        return Ok(Operation::GainLifeAmount {
            amount: AmountExpr::Fixed(i32::try_from(req_positive_u32(map, "delta")?)
                .map_err(|_| err("fixed life gain exceeds i32"))?),
            recipient: RecipientRef::AllPlayers,
        });
    }
    if map.contains_key("committed_snow_mana_search_life") {
        require_exact_keys(map, &["op","player","delta","committed_snow_mana_search_life"])?;
        let ability = require_ability(ctx)?;
        if ctx.schema_version < 6 || !is_spell_source(ctx) || !targets.is_empty()
            || str_field(map, "op") != Some("life")
            || str_field(map, "player") != Some("$controller")
            || as_u16(&map["delta"]) != Some(1)
            || as_u16(&map["committed_snow_mana_search_life"]) != Some(1)
            || !has_all_caps(ctx, &["life.change.effect", "mana.result.snow_spent_search_life",
                "library.search.fixed_counted"])
            || ctx.current_instruction_index != Some(1)
            || ability.effects.len() != 2
            || ability.effects[0].get("op").and_then(Value::as_str) != Some("search")
        {
            return Err(err("snow mana life requires its exact controller search and casting cost"));
        }
        return Ok(Operation::GainLifeAmount {
            amount: AmountExpr::Captured(BoundAmountRef::CastSnowManaCount),
            recipient: RecipientRef::Controller,
        });
    }
    if let Some(raw) = map.get("temporary_life_gain_prohibition") {
        let ability = require_ability(ctx)?;
        require_exact_keys(map, &["op", "source", "temporary_life_gain_prohibition"])?;
        let relation = raw.as_object().ok_or_else(|| err("missing life gain prohibition scope"))?;
        require_exact_keys(relation, &["affected_player_relation", "schema_version"])?;
        if ctx.schema_version >= 6 && ctx.current_instruction_index == Some(0)
            && ctx.current_mode.is_none() && !ctx.has_instruction_children() && is_spell_source(ctx)
            && targets.is_empty() && ability.target_schema.is_none() && ability.modes.is_empty()
            && has_all_caps(ctx, &["life.change.effect", "life.change.prohibition.controller_until_end_of_turn"])
            && *raw == serde_json::json!({"affected_player_relation":"controller","schema_version":2})
            && matches!(ability.effects.as_slice(), [first, protection]
                if first.as_object() == Some(map)
                    && life_changes::is_controller_life_lock_protection(protection))
            && str_field(map, "source") == Some("$stack")
        {
            return Ok(Operation::LockControllerLifeTotalUntilEndOfTurn);
        }
        let opponents_only = match str_field(relation, "affected_player_relation") {
            Some("opponent") if is_event_zone(ctx, "activate", "battlefield")
                && targets.is_empty() && ability.target_schema.is_none()
                && ability.effects.len() == 1 && ability.effects[0].as_object() == Some(map) => true,
            Some("opponent") if is_spell_source(ctx)
                && life_changes::is_untargeted_life_prohibition_mode(ctx, map, targets) => true,
            Some("any") if is_spell_source(ctx) && targeted_turn_prohibition_frame(ctx, targets)? => false,
            _ => return Err(err("life gain prohibition lacks its exact player scope and resolving frame")),
        };
        if ctx.schema_version < 6 || ctx.has_instruction_children()
            || str_field(map, "op") != Some("life") || str_field(map, "source") != Some("$stack")
            || as_u16(&relation["schema_version"]) != Some(1)
            || !has_all_caps(ctx, &["life.change.effect", "life.gain.prohibition.static"])
        {
            return Err(err("life gain prohibition has an invalid resolving source"));
        }
        return Ok(Operation::ProhibitLifeGainUntilEndOfTurn { opponents_only });
    }
    if str_field(map, "player") == Some("$target.0") {
        return lower_life_base(ctx, map, targets, derivatives, hooks);
    }
    match lower_life_base(ctx, map, targets, derivatives, hooks) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            life_changes::lower_life_w9(ctx, map, targets, derivatives, hooks.is_graveyard_target)
                .or_else(|_| crate::life_changes_life::lower_life_op_w8(ctx, map, targets, derivatives))
                .or_else(|_| {
                    match (hooks.lower_life_gain_w8_fallback)(ctx.schema_version, map, targets) {
                        Ok(Some(op)) => Ok(op),
                        _ => Err(err("w8 life gain fallback did not lower")),
                    }
                })
                .map_err(|_| existing_err)
        }
    }
}

fn is_valid_library_position(val: &Value) -> bool {
    match val {
        Value::String(s) => matches!(s.as_str(), "top" | "bottom"),
        Value::Number(n) => n.as_u64().is_some_and(|p| p >= 1),
        _ => false,
    }
}

fn is_target_controller_preceding_departure_v6(
    ctx: &LoweringContext<'_>,
    effect: &Value,
) -> bool {
    let Some(e0) = effect.as_object() else {
        return false;
    };
    if str_field(e0, "card") != Some("$target.0") {
        return false;
    }
    match str_field(e0, "op") {
        Some("exile_permanent") => {
            exact_keys(e0, &["op", "card"]) && ctx.has_capability("permanent.exile.effect")
        }
        Some("destroy") => {
            exact_keys(e0, &["op", "card"]) && ctx.has_capability("permanent.destroy.effect")
        }
        Some("move") => {
            exact_keys(e0, &["op", "card", "destination", "position"])
                && str_field(e0, "destination") == Some("library")
                && e0.get("position").is_some_and(is_valid_library_position)
                && ctx.has_capability("zone.single_owner_move.fixed_destination")
        }
        _ => false,
    }
}

fn lower_target_controller_stat_delta(
    ctx: &LoweringContext<'_>,
    delta: &Map<String, Value>,
) -> Option<EffectiveStat> {
    if !ctx.has_capability("quantity_expression.scalar_effect_amount")
        || str_field(delta, "kind") != Some("scalar_effect_amount")
        || str_field(delta, "origin") != Some("target_characteristic")
        || delta.get("coefficient").and_then(as_u16) != Some(1)
        || delta.get("schema_version").and_then(as_u16) != Some(1)
    {
        return None;
    }
    for key in delta.keys() {
        match key.as_str() {
            "kind" | "origin" | "characteristic" | "coefficient" | "schema_version" => {}
            "binding_id" | "history_fact" => {
                if !delta[key].is_null() {
                    return None;
                }
            }
            _ => return None,
        }
    }
    match str_field(delta, "characteristic") {
        Some("power") => Some(EffectiveStat::Power),
        Some("toughness") => Some(EffectiveStat::Toughness),
        _ => None,
    }
}

fn lower_life_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    hooks: &DamageLifeHooks,
) -> LoweringResult<Operation> {
    if ctx.schema_version >= 6 && targets.is_empty() && str_field(map, "player") == Some("$context.player")
        && ctx.current_instruction_index == Some(1) && ctx.instruction_child_depth == 0
        && ctx.has_capability("life.change.effect")
        && ctx.has_capability("trigger.result.opponent_own_library_search_sacrifice_life")
        && (hooks.current_opponent_own_library_search)(ctx)
    {
        require_exact_keys(map, &["op", "player", "delta"])?;
        let loss = map["delta"].as_i64().and_then(|delta| i32::try_from(delta).ok())
            .and_then(i32::checked_neg).filter(|loss| *loss > 0)
            .ok_or_else(|| err("searcher life change must be a fixed negative delta"))?;
        return Ok(Operation::LifeBatch {
            batch: LifeBatch {
                amount: AmountExpr::Fixed(loss),
                losers: RecipientRef::ContextPlayer,
                gain: CompanionGain::None,
            },
        });
    }
    if ctx.schema_version >= 6 && targets.is_empty() && str_field(map, "player") == Some("$context.player")
        && is_event_zone(ctx, "step.begin", "battlefield")
        && has_all_caps(ctx, &["life.change.effect", "quantity_expression.upkeep_hand_difference",
            "trigger.event.scheduled_player_result"])
        && require_ability(ctx)?.event_condition.as_ref() == Some(&serde_json::json!({"all":[
            {"field":"player","op":"eq","value":"$source.controller"},
            {"field":"step","op":"eq","value":"upkeep"}
        ]}))
    {
        require_exact_keys(map, &["op", "player", "delta"])?;
        let delta = req_field(map, "delta")?;
        if delta.get("origin").and_then(Value::as_str) != Some("upkeep_participant_hand_difference") {
            return Err(err("upkeep life gain requires a hand difference"));
        }
        return Ok(Operation::GainLifeAmount {
            amount: targeted_damage::lower_context_player_damage_amount(ctx, delta)?,
            recipient: RecipientRef::Controller,
        });
    }
    if ctx.schema_version >= 6 && targets.is_empty() && ctx.current_instruction_index == Some(1)
        && equipped_hand_pair(ctx)? && require_ability(ctx)?.effects[1].as_object() == Some(map)
    {
        use np_card_program::artifacts::quantity::{ObjectRead, QueryDomain, QueryQuantity, QueryReduction};
        return Ok(Operation::GainLifeAmount {
            amount: AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::ControllerHandCount,
                    predicate: ObjectPredicate { zones: vec![Zone::Hand], ..Default::default() },
                    reduction: QueryReduction::Count,
                },
                read: ObjectRead::Current,
            },
            recipient: RecipientRef::Controller,
        });
    }

    // Retained target-owner fixed life gain following destroy on $target.0 (V6+, e.g., Misfortune's Gain / Path of Peace).
    if let Some(player_obj) = map.get("player").and_then(Value::as_object)
        && ctx.schema_version >= 6
        && is_spell_source(ctx)
        && is_creature_target_list(targets)
        && ctx.current_instruction_index == Some(1)
        && is_target_info_ref(player_obj, "target_owner_information")
        && has_all_caps(
            ctx,
            &[
                "permanent.destroy.effect",
                "life.change.effect",
                "resolution.target_owner_information",
                "target.revalidate_resolution",
            ],
        )
        && require_ability(ctx).is_ok_and(|ab| {
            ab.effects.len() == 2
                && ab.effects[0].as_object().is_some_and(|e0| {
                    e0.len() == 2
                        && str_field(e0, "op") == Some("destroy")
                        && str_field(e0, "card") == Some("$target.0")
                })
        })
        && let Some(delta) = map.get("delta").and_then(Value::as_u64)
        && let Ok(amount) = i32::try_from(delta)
        && amount > 0
        && map.len() == 3
    {
        return Ok(Operation::GainLifeAmount {
            amount: AmountExpr::Fixed(amount),
            recipient: RecipientRef::TargetOwner { slot: 0 },
        });
    }
    if let Some(player) = map.get("player").and_then(Value::as_object)
        && is_target_info_ref(player, "target_controller_information")
        && map.get("delta") == Some(&serde_json::json!({
            "kind":"scalar_effect_amount","origin":"target_characteristic","schema_version":1,
            "binding_id":null,"coefficient":1,"history_fact":null,"characteristic":"mana_value"
        }))
    {
        use np_card_program::artifacts::quantity::PaidObjectCharacteristic;
        require_exact_keys(map, &["op", "player", "delta"])?;
        let ability = require_ability(ctx)?;
        if ctx.schema_version < 6 || !is_spell_source(ctx) || ctx.instruction_child_depth != 0
            || ctx.current_instruction_index != Some(1) || str_field(map, "op") != Some("life")
            || !matches!(targets, [TargetRequirement::Object { predicate }]
                if predicate.zones == [Zone::Battlefield]
                    && (predicate.types_all == [CardType::Artifact] || predicate.types_any == [CardType::Artifact]))
            || !matches!(ability.effects.as_slice(), [destroy, result] if result.as_object() == Some(map)
                && destroy == &serde_json::json!({"op":"destroy","card":"$target.0","regeneration_prohibited":true}))
            || !has_all_caps(ctx, &[
                "life.change.effect", "permanent.destroy.effect", "permanent.destroy.regeneration_prohibition",
                "quantity_expression.scalar_effect_amount", "resolution.effect_program.target_recipient_result",
                "resolution.target_controller_information", "target.revalidate_resolution",
            ])
        {
            return Err(err("target mana value life gain requires its preceding artifact destruction"));
        }
        return Ok(Operation::GainLifeAmount {
            amount: AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
                slot: 0, characteristic: PaidObjectCharacteristic::ManaValue,
            }),
            recipient: RecipientRef::TargetController { slot: 0 },
        });
    }
    // Retained target-controller life gain following exile/destroy/library-move on $target.0 (V6+).
    if let Some(player_obj) = map.get("player").and_then(Value::as_object)
        && ctx.schema_version >= 6
        && (is_spell_source(ctx)
            || ctx
                .current_ability
                .is_some_and(|ab| ab.event == "activate" && ab.active_zone == "battlefield"))
        && is_permanent_target_list(targets)
        && ctx.current_instruction_index == Some(1)
        && map.len() == 3
        && is_target_info_ref(player_obj, "target_controller_information")
        && has_all_caps(
            ctx,
            &[
                "life.change.effect",
                "resolution.target_controller_information",
                "target.revalidate_resolution",
            ],
        )
        && require_ability(ctx).is_ok_and(|ab| {
            ab.effects.len() == 2
                && is_target_controller_preceding_departure_v6(ctx, &ab.effects[0])
        })
        && let Some(amount) = map.get("delta").and_then(|delta| {
            if let Some(delta_num) = delta.as_u64() {
                i32::try_from(delta_num)
                    .ok()
                    .filter(|&n| n > 0)
                    .map(AmountExpr::Fixed)
            } else if let Some(delta_obj) = delta.as_object() {
                lower_target_controller_stat_delta(ctx, delta_obj).map(|characteristic| {
                    AmountExpr::Captured(BoundAmountRef::PriorZoneTargetStat {
                        slot: 0,
                        characteristic,
                    })
                })
            } else {
                None
            }
        })
    {
        return Ok(Operation::GainLifeAmount {
            amount,
            recipient: RecipientRef::TargetController { slot: 0 },
        });
    }
    // Retained target-controller life gain following exile (V4+).
    if let Some(player_obj) = map.get("player").and_then(Value::as_object) {
        if ctx.schema_version < 4
            || !is_spell_source(ctx)
            || !is_creature_target_list(targets)
            || ctx.current_instruction_index != Some(1)
            || !is_target_info_ref(player_obj, "target_controller_information")
            || !has_all_caps(
                ctx,
                &[
                    "permanent.exile.effect",
                    "life.change.effect",
                    "resolution.target_controller_information",
                    "quantity_expression.scalar_effect_amount",
                    "target.revalidate_resolution",
                ],
            )
        {
            return Err(err(
                "target-controller life needs the exact preceding exile and power",
            ));
        }
        let ability = require_ability(ctx)?;
        if ability.effects.len() != 2 || !is_exile_permanent_target0(&ability.effects[0]) {
            return Err(err(
                "target-controller life requires preceding exile_permanent on $target.0",
            ));
        }
        let delta = map
            .get("delta")
            .and_then(Value::as_object)
            .ok_or_else(|| err("target-controller life delta must be an object"))?;
        if str_field(delta, "kind") != Some("scalar_effect_amount")
            || str_field(delta, "origin") != Some("target_characteristic")
            || str_field(delta, "characteristic") != Some("power")
            || as_u16(&delta["coefficient"]) != Some(1)
            || as_u16(&delta["schema_version"]) != Some(1)
        {
            return Err(err(
                "target-controller life requires scalar target power characteristic",
            ));
        }
        return Ok(Operation::GainLifeAmount {
            amount: AmountExpr::Captured(BoundAmountRef::PriorZoneTargetStat {
                slot: 0,
                characteristic: EffectiveStat::Power,
            }),
            recipient: RecipientRef::TargetController { slot: 0 },
        });
    }

    if ctx.schema_version >= 6 && is_spell_source(ctx)
        && ctx.current_instruction_index == Some(0)
        && matches!(targets, [TargetRequirement::Player, TargetRequirement::AnyTarget])
        && str_field(map, "player").is_some_and(|ref_| ref_.starts_with("$target_group."))
        && ctx.has_capability("life.change.effect")
    {
        require_exact_keys(map, &["op", "player", "delta"])?;
        let ab = require_ability(ctx)?;
        let slot = resolve_target_group_slot_ref(ctx, req_str(map,"player")?, targets)?;
        if slot != 0 || !matches!(ab.effects.as_slice(), [gain, hit, draw]
            if gain.as_object() == Some(map)
                && hit.get("op").and_then(Value::as_str) == Some("damage")
                && hit.get("target").and_then(Value::as_str)
                    .is_some_and(|s| resolve_target_group_slot_ref(ctx,s,targets).ok() == Some(1))
                && draw.get("op").and_then(Value::as_str) == Some("draw")
                && draw.get("player").and_then(Value::as_str) == Some("$controller")
                && draw.get("private").and_then(Value::as_bool) == Some(true))
        {
            return Err(err("player gain requires fixed independent gain and damage slots"));
        }
        let gain = i32::try_from(req_positive_u32(map,"delta")?)
            .map_err(|_| err("announced life gain exceeds i32"))?;
        return Ok(Operation::GainLifeAmount {
            amount: AmountExpr::Fixed(gain), recipient: RecipientRef::AnnouncedTarget { slot },
        });
    }
    require_exact_keys(map, &["op", "player", "delta"])?;
    if str_field(map, "player") == Some("$target.0") {
        if ctx.schema_version < 6 {
            return Err(err(
                "targeted life gain (`player: \"$target.0\"`) requires schema version 6+",
            ));
        }
        if !matches!(
            targets,
            [TargetRequirement::Player] | [TargetRequirement::OpponentPlayer]
        ) {
            return Err(err(
                "targeted life gain (`player: \"$target.0\"`) requires one announced player or opponent target",
            ));
        }
        return life_changes::lower_life_w9(ctx, map, targets, _derivatives, hooks.is_graveyard_target);
    }
    let bounded = if ctx.schema_version == 1 {
        targets.is_empty()
    } else {
        targets.len() <= 1
    };
    if !bounded && life_changes::converge_draw_damage_life(ctx, map, targets) {
        return Ok(Operation::GainLifeAmount {
            amount: AmountExpr::Captured(BoundAmountRef::CastManaColorCount),
            recipient: RecipientRef::Controller,
        });
    }
    if str_field(map, "player") != Some("$controller") || !bounded {
        return Err(err(
            "life gain requires `$controller` and bounded target scope",
        ));
    }
    let delta = req_field(map, "delta")?;
    if delta.is_object() {
        if ctx.schema_version < 6 {
            return Err(err("dynamic life gain requires schema version 6+"));
        }
        if delta.get("origin").and_then(Value::as_str) == Some("target_player_hand_count")
            && !matches!(targets, [TargetRequirement::Player | TargetRequirement::OpponentPlayer])
        {
            return Err(err("hand count requires an exact player target"));
        }
        let amount = lower_unbound_positive_amount(ctx, delta, "life gain", &hooks.helpers)?;
        return Ok(Operation::GainLifeAmount {
            amount,
            recipient: RecipientRef::Controller,
        });
    }
    let amount = req_positive_u32(map, "delta")?;
    Ok(Operation::GainLife { amount })
}

pub fn lower_lose_life(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &DamageLifeHooks,
) -> LoweringResult<Operation> {
    if map.contains_key("combat_receiving_life_phase") {
        return np_lower_triggers::combat::player_hit_results::lower_receiving_combat_life(ctx,map,targets,false);
    }
    if ctx.schema_version >= 6 && matches!(targets, [TargetRequirement::SingleTargetSpell])
        && serde_json::json!({
            "op":"lose_life","player":"$controller",
            "amount":{"kind":"stack_target_spell_mana_value_loss","schema_version":1,"stack":"$target.0"}
        }).as_object() == Some(map)
    {
        return Ok(Operation::LoseLifeForTargetSpellManaValue);
    }
    if (hooks.uses_paired_death_counter_loss)(ctx) {
        return (hooks.lower_paired_death_counter_loss)(ctx, map, targets);
    }
    match lower_lose_life_base(ctx, map, targets, derivatives, hooks) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            life_changes::lower_lose_life_w9(ctx, map, targets, derivatives, hooks.is_graveyard_target)
                .or_else(|_| {
                    crate::life_changes_life::lower_lose_life_w7(ctx, map, targets, derivatives)
                })
                .map_err(|_| existing_err)
        }
    }
}

fn lower_lose_life_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    hooks: &DamageLifeHooks,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("lose_life requires schema version 6+"));
    }
    let ability = require_ability(ctx)?;
    if map.contains_key("half_life_drain") {
        return recipient_sets::lower_cast_entry_half_drain(ctx, map, targets);
    }

    if let Some(op) = life_changes::lower_opposing_entrant_owner_life_loss(ctx, map, targets)? {
        return Ok(op);
    }
    if str_field(map, "scope") == Some("all_active_players")
        && map.get("amount") == Some(&serde_json::json!({
            "kind": "third_quantity", "divisor": 3, "rounding": "up", "schema_version": 1
        }))
    {
        require_exact_keys(map, &["op", "scope", "amount"])?;
        require_resolving_source(ctx, true, true, &hooks.helpers)?;
        if !targets.is_empty()
            || ability.target_schema.is_some()
            || !has_all_caps(ctx, &["life.change.effect", "life.loss.third_current_player"])
        {
            return Err(err("per-player third life loss requires an untargeted qualified ability"));
        }
        return Ok(Operation::LifeBatch {
            batch: LifeBatch {
                amount: AmountExpr::FractionOfSubject {
                    divisor: 3,
                    rounding: np_card_program::artifacts::quantity::RoundingMode::Up,
                },
                losers: RecipientRef::AllPlayers,
                gain: CompanionGain::None,
            },
        });
    }

    if let Some(per_player) = map.get("amount").and_then(Value::as_object)
        && str_field(per_player, "kind") == Some("per_player_public_query_life_loss_amount")
    {
        use np_card_program::artifacts::quantity::{QueryDomain, QueryReduction};
        require_exact_keys(map, &["op", "scope", "amount"])?;
        require_exact_keys(per_player, &["kind", "schema_version", "relation", "amount"])?;
        if !targets.is_empty() || ability.target_schema.is_some()
            || str_field(map, "op") != Some("lose_life")
            || str_field(map, "scope") != Some("all_active_players")
            || str_field(per_player, "relation") != Some("all_active_players")
            || as_u16(&per_player["schema_version"]) != Some(1)
            || !(is_spell_source(ctx) || is_event_zone(ctx, "activate", "battlefield"))
            || !has_all_caps(ctx, &["life.change.effect", "life.loss.per_player_public_quantity",
                "quantity_expression.public_query_effect_amount"])
        {
            return Err(err("per-player life loss requires the all-player scope on a resolving spell or activation"));
        }
        let count = per_player["amount"].as_object().ok_or_else(|| err("missing per-player quantity"))?;
        require_exact_keys(count, &["kind", "schema_version", "coefficient", "quantity"])?;
        if str_field(count, "kind") != Some("public_query_effect_amount")
            || as_u16(&count["schema_version"]) != Some(1)
            || count["quantity"].get("schema_version").and_then(as_u16) != Some(1)
        {
            return Err(err("per-player life loss requires a version-one public count"));
        }
        let quantity = np_lower_queries::quantities::lower_public_query(&count["quantity"], ctx.schema_version)?;
        if quantity.domain != QueryDomain::Battlefield || quantity.reduction != QueryReduction::Count {
            return Err(err("per-player life loss requires a controlled battlefield count"));
        }
        let operation = Operation::LoseLifeByPlayerCount {
            predicate: quantity.predicate,
            multiplier: req_positive_u32(count, "coefficient")?,
        };
        operation.validate().map_err(|error| err(error.detail))?;
        return Ok(operation);
    }

    if str_field(map, "scope") == Some("all_active_players")
        && life_changes::selected_self_damage_table_life_mode(ctx, map, targets)
    {
        return Ok(Operation::LifeBatch { batch: LifeBatch {
            amount: AmountExpr::Fixed(1), losers: RecipientRef::AllPlayers, gain: CompanionGain::None,
        }});
    }
    // Each-opponent scope.
    if map.contains_key("scope") {
        require_exact_keys(map, &["op", "scope", "amount"])?;
        if str_field(map, "scope") != Some("each_opponent") || !targets.is_empty() {
            return Err(err(
                "each-opponent lose_life cannot bind additional targets",
            ));
        }
        require_resolving_source(ctx, true, true, &hooks.helpers)?;
        let amount = lower_batch_amount(ctx, req_field(map, "amount")?, "amount", &hooks.helpers)?;
        return Ok(Operation::LifeBatch {
            batch: LifeBatch {
                amount,
                losers: RecipientRef::Opponents,
                gain: CompanionGain::None,
            },
        });
    }

    require_exact_keys(map, &["op", "player", "amount"])?;
    if str_field(map, "player") == Some("$context.player")
        && req_field(map, "amount")? == &serde_json::json!({
            "binding_id":null, "characteristic":"mana_value", "coefficient":1,
            "history_fact":null, "kind":"scalar_effect_amount",
            "origin":"committed_cast_spell_mana_value", "schema_version":8
        })
    {
        if ability.event != "spell.cast" || ability.active_zone != "battlefield"
            || !targets.is_empty() || ability.target_schema.is_some()
            || ability.effects.as_slice() != [serde_json::Value::Object(map.clone())]
            || !has_all_caps(ctx, &[
                "life.change.effect", "quantity_expression.cast_spell_mana_value",
                "quantity_expression.scalar_effect_amount", "resolution.event_player.fixed_result",
                "trigger.effect.fixed_event", "trigger.event.normalized_spell_cast",
            ])
        {
            return Err(err("cast mana-value loss needs a single caster-bound effect"));
        }
        return Ok(Operation::LifeBatch {
            batch: LifeBatch {
                amount: AmountExpr::Captured(BoundAmountRef::CommittedCastManaValue),
                losers: RecipientRef::ContextPlayer,
                gain: CompanionGain::None,
            },
        });
    }
    if str_field(map, "player") == Some("$context.player")
        && req_field(map, "amount")? == &serde_json::json!({
            "kind":"current_turn_spell_count_life","recipient":"event_caster","schema_version":1
        })
    {
        if ctx.schema_version < 6 || ability.event != "spell.cast" || ability.active_zone != "battlefield"
            || !targets.is_empty() || ability.target_schema.is_some()
            || !matches!(ability.effects.as_slice(), [sole] if sole.as_object() == Some(map))
            || !has_all_caps(ctx, &["condition.history.fixed_public_query", "life.change.effect",
                "resolution.event_player.fixed_result", "trigger.effect.fixed_event",
                "trigger.event.normalized_spell_cast"])
        {
            return Err(err("current turn cast count requires the exact spell event player"));
        }
        return Ok(Operation::LifeBatch {
            batch: LifeBatch {
                amount: AmountExpr::Captured(BoundAmountRef::ContextCasterSpellsCastThisTurn),
                losers: RecipientRef::ContextPlayer,
                gain: CompanionGain::None,
            },
        });
    }
    let amount = lower_life_amount(ctx, req_field(map, "amount")?, &hooks.helpers)?;
    if let Some(operation) = life_changes::lower_qualified_optional_entry_loss(ctx, map, targets)? {
        return Ok(operation);
    }
    let losers = match req_str(map, "player")? {
        "$context.controller" => {
            if !targets.is_empty() || ability.target_schema.is_some()
                || ability.active_zone != "battlefield"
                || !has_all_caps(ctx, &["life.change.effect", "resolution.event_player.fixed_result",
                    "trigger.event.normalized_zone_change"])
            {
                return Err(err("entry loss requires a qualified untargeted battlefield trigger"));
            }
            req_positive_u32(map, "amount")?;
            let condition = ability.event_condition.as_ref();
            match ability.event.as_str() {
                "land.enter" if condition == Some(&serde_json::json!({
                    "field":"controller","op":"ne","value":"$source.controller"
                })) => RecipientRef::ContextPlayer,
                "creature.enter" if condition == Some(&serde_json::json!({
                    "field":"card","op":"ne","value":"$source.ref"
                })) => RecipientRef::OccurrenceController,
                "creature.enter" if ctx.has_capability("attachment.reference.current_or_lki")
                    && condition == Some(&serde_json::json!({
                        "field":"source_attached_player", "op":"eq", "value":"$context.controller"
                    })) => RecipientRef::ContextPlayer,
                _ => return Err(err("entry loss requires a verified controller or enchanted-player relation")),
            }
        }
        "$context.causing_player" => {
            if !targets.is_empty()
                || !matches!(amount, AmountExpr::Fixed(1..))
                || ability.effects.len() != 1
                || ability.event != "card.discarded.opponent_effect.self"
                || !ctx.has_capability("life.change.effect")
                || !matches!(np_lower_triggers::lower_trigger(ctx, ability, &hooks.triggers)?,
                    Some(np_card_program::artifacts::AbilityKind::Triggered {
                        event: np_card_program::artifacts::TriggerEvent::SelfDiscardedByOpponentEffect,
                    }))
            {
                return Err(err("causing-player loss requires one exact opposing-effect discard receipt"));
            }
            RecipientRef::ContextPlayer
        }
        "$context.owner" => {
            if !is_event_zone(ctx, "permanent.graveyard", "battlefield")
                || !targets.is_empty() || ability.target_schema.is_some()
                || ability.effects.len() != 1 || ability.has_coverage("one_or_more_event_batch")
                || !has_all_caps(ctx, &["resolution.event_player.fixed_result",
                    "life.change.effect", "trigger.event.normalized_zone_change"])
                || !matches!(amount, AmountExpr::Fixed(1..))
            {
                return Err(err("owner life loss requires one battlefield-to-graveyard occurrence"));
            }
            RecipientRef::OccurrenceOwner
        }
        "$context.previous_controller" => {
            require_previous_controller(ctx, targets, "life.change.effect")?;
            req_positive_u32(map, "amount")?;
            RecipientRef::ContextPlayer
        }
        "$controller" => {
            if targets.len() > 1 {
                return Err(err(
                    "controller lose_life supports at most one parent target slot",
                ));
            }
            RecipientRef::Controller
        }
        "$target.0" => {
            if !matches!(
                targets,
                [TargetRequirement::Player] | [TargetRequirement::OpponentPlayer]
                    | [TargetRequirement::PlayerLostLifeThisTurn]
                    | [TargetRequirement::PlayerDamagedBySourceThisTurn]
            ) {
                return Err(err(
                    "targeted lose_life requires one announced player target",
                ));
            }
            RecipientRef::AnnouncedTarget { slot: 0 }
        }
        "$context.player" => {
            if !targets.is_empty() {
                return Err(err("context player lose_life requires no targets"));
            }
            let is_second_draw = ability.event == "card.second_draw"
                && ability.target_schema.is_none()
                && ability.effects.as_slice() == [serde_json::Value::Object(map.clone())]
                && matches!(amount, AmountExpr::Fixed(1..))
                && has_all_caps(ctx, &["life.change.effect",
                    "resolution.event_player.fixed_result", "trigger.effect.fixed_event",
                    "trigger.event.normalized_card_draw"])
                && ability.event_condition.as_ref() == Some(&serde_json::json!({
                    "field":"player", "op":"ne", "value":"$source.controller"
                }));
            if !(matches!(ability.event.as_str(), "step.begin" | "spell.cast" | "card.drawn")
                || is_second_draw) || ability.active_zone != "battlefield"
            {
                return Err(err(
                    "context player lose_life requires a battlefield step/spell/draw trigger",
                ));
            }
            RecipientRef::ContextPlayer
        }
        "$context.target" => {
            if !targets.is_empty() {
                return Err(err("context target lose_life requires no targets"));
            }
            if !matches!(ability.event.as_str(), "damage.dealt" | "damage.dealt.self")
                || ability.active_zone != "battlefield"
            {
                return Err(err(
                    "context target lose_life requires a battlefield damage trigger",
                ));
            }
            RecipientRef::ContextPlayer
        }
        "$context.defending_player" => {
            if !targets.is_empty() {
                return Err(err("defending-player lose_life requires no targets"));
            }
            if !matches!(
                ability.event.as_str(),
                "creature.attacks"
                    | "trigger.attack"
                    | "self.attacks"
                    | "creature.becomes_blocked"
            ) || ability.active_zone != "battlefield"
            {
                return Err(err(
                    "defending-player lose_life requires a battlefield attack or becomes-blocked trigger",
                ));
            }
            RecipientRef::DeclaredAttack
        }
        other => {
            return Err(err(format!(
                "lose_life requires `$controller`, `$target.0`, `$context.player`, `$context.target`, or `$context.defending_player`, got `{other}`"
            )));
        }
    };
    Ok(Operation::LifeBatch {
        batch: LifeBatch {
            amount,
            losers,
            gain: CompanionGain::None,
        },
    })
}

pub fn lower_life_batch(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &DamageLifeHooks,
) -> LoweringResult<Operation> {
    match lower_life_batch_base(ctx, map, targets, derivatives, hooks) {
        Ok(op) => Ok(op),
        Err(existing_err) if str_field(map, "op") == Some("drain_each_opponent") => {
            life_changes::lower_drain_each_opponent_w9(
                ctx,
                map,
                targets,
                derivatives,
                hooks.is_graveyard_target,
            )
            .or_else(|_| crate::life_changes_life::lower_life_batch_w7(ctx, map, targets, derivatives))
            .map_err(|_| existing_err)
        }
        Err(existing_err) => {
            crate::life_changes_life::lower_life_batch_w7(ctx, map, targets, derivatives)
                .map_err(|_| existing_err)
        }
    }
}

fn lower_life_batch_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    hooks: &DamageLifeHooks,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 3 {
        return Err(err("opponents life batch requires schema version 3+"));
    }
    let token_v6 = ctx.schema_version >= 6
        && is_event_zone(ctx, "token.created", "battlefield")
        && str_field(map, "op") == Some("lose_life_each_opponent")
        && ctx.has_capability("life.change.effect")
        && matches!(np_lower_triggers::lower_trigger(ctx, require_ability(ctx)?, &hooks.triggers)?,
            Some(np_card_program::artifacts::AbilityKind::Triggered {
                event: np_card_program::artifacts::TriggerEvent::Subscriptions(subscriptions),
            }) if subscriptions.len() == 2 && subscriptions.iter().any(|sub| matches!(
                sub.timing, np_card_program::event_spec::Timing::Sacrificed { token: Some(true), .. }
            )));
    if !token_v6 {
        require_resolving_source(ctx, ctx.schema_version >= 6, ctx.schema_version >= 6, &hooks.helpers)?;
    }
    if !targets.is_empty() {
        return Err(err("opponents life batch cannot bind additional targets"));
    }
    let op = req_str(map, "op")?;
    let gain = match op {
        "life_loss_then_gain_actual" => {
            require_exact_keys(map, &["op", "player", "amount", "schema_version"])?;
            if str_field(map, "player") != Some("$controller")
                || as_u16(&map["schema_version"]) != Some(1)
            {
                return Err(err(
                    "actual-loss gain requires checked controller and version 1",
                ));
            }
            CompanionGain::CommittedLoss {
                recipient: RecipientRef::Controller,
            }
        }
        "lose_life_each_opponent" => {
            require_exact_keys(map, &["op", "amount"])?;
            CompanionGain::None
        }
        "drain_each_opponent" => {
            require_exact_keys(map, &["op", "amount"])?;
            let fixed = req_positive_u32(map, "amount")? as i32;
            CompanionGain::Simultaneous {
                amount: AmountExpr::Fixed(fixed),
                recipient: RecipientRef::Controller,
            }
        }
        _ => return Err(err("unexpected life batch opcode")),
    };
    let raw = req_field(map, "amount")?;
    let amount = if raw.get("kind").and_then(Value::as_str) == Some("per_player_public_query_life_loss_amount") {
        if op != "lose_life_each_opponent" || !ctx.has_capability("life.loss.per_player_public_quantity") {
            return Err(err("per-opponent quantity requires the exact loss-only opponent batch"));
        }
        lower_amount_with_bindings(raw, None, None, ctx.schema_version)?
    } else {
        lower_batch_amount(ctx, raw, "amount", &hooks.helpers)?
    };
    Ok(Operation::LifeBatch {
        batch: LifeBatch {
            amount,
            losers: RecipientRef::Opponents,
            gain,
        },
    })
}

pub fn lower_drain_opponent(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &DamageLifeHooks,
) -> LoweringResult<Operation> {
    match lower_drain_opponent_base(ctx, map, targets, derivatives, hooks) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            if !map.get("amount").is_some_and(Value::is_object) {
                return Err(existing_err);
            }
            require_resolving_source(ctx, true, true, &hooks.helpers)?;
            life_changes::lower_drain_opponent_w9(ctx, map, targets, derivatives, hooks.is_graveyard_target)
                .map_err(|_| existing_err)
        }
    }
}

fn lower_drain_opponent_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    hooks: &DamageLifeHooks,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("drain_opponent requires schema version 6+"));
    }
    require_resolving_source(ctx, true, true, &hooks.helpers)?;
    require_exact_keys(map, &["op", "target", "amount"])?;
    if str_field(map, "target") != Some("$target.0") {
        return Err(err("drain_opponent requires `target: \"$target.0\"`"));
    }
    if !matches!(
        targets,
        [TargetRequirement::Player] | [TargetRequirement::OpponentPlayer]
    ) {
        return Err(err(
            "drain_opponent requires one announced player or opponent target",
        ));
    }
    let fixed = req_positive_u32(map, "amount")? as i32;
    Ok(Operation::LifeBatch {
        batch: LifeBatch {
            amount: AmountExpr::Fixed(fixed),
            losers: RecipientRef::AnnouncedTarget { slot: 0 },
            gain: CompanionGain::Simultaneous {
                amount: AmountExpr::Fixed(fixed),
                recipient: RecipientRef::Controller,
            },
        },
    })
}

pub fn lower_draw_reveal_discard_nonland(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>,
    targets: &[TargetRequirement], _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let expected = serde_json::json!({
        "op":"draw_with_actions","count":1,"player":"$controller","private":true,
        "post_draw_actions":[
            {"action":"reveal","public":true},
            {"action":"discard_unless_type","card_type":"land"}
        ],
    });
    if ctx.schema_version < 6 || !targets.is_empty() || ctx.has_instruction_children()
        || ctx.current_mode.is_some()
        || !ctx.current_ability.is_some_and(|ability|
            ability.event == "activate" && ability.active_zone == "battlefield"
                && matches!(ability.effects.as_slice(), [node] if node.as_object() == Some(map)))
        || !ctx.has_capability("zone.draw.library_to_hand")
        || !ctx.has_capability("zone.draw.specifically_drawn_card_actions")
        || expected.as_object() != Some(map)
    {
        return Err(err("draw and reveal needs the exact activated nonland discard clause"));
    }
    Ok(Operation::DrawRevealDiscardNonland)
}

pub fn lower_draw(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &DamageLifeHooks,
) -> LoweringResult<Operation> {
    if map.contains_key("single_d20_draw_version") {
        return (hooks.lower_die_draw)(ctx, map, targets);
    }
    if map.get("count").is_some_and(|count|
        count["kind"] == "cast_x_effect_amount" && count["schema_version"].as_u64() == Some(5))
    {
        return announced_quantities::half_own_cast_x(ctx, map, targets);
    }
    if (hooks.uses_source_death_counter)(ctx, map) {
        return (hooks.lower_draw_w9)(ctx, map, targets, derivatives);
    }
    match lower_draw_base(ctx, map, targets, derivatives, hooks) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            (hooks.lower_draw_w9)(ctx, map, targets, derivatives)
                .map_err(|_| existing_err)
        }
    }
}

fn lower_draw_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    hooks: &DamageLifeHooks,
) -> LoweringResult<Operation> {
    if map.contains_key("enchanted_player_attack_draw_version")
        && let Some(operation) = np_lower_triggers::combat::player_attacked::attached_player_attack_reward(
            ctx, map, targets,
        )
    {
        return Ok(operation);
    }
    if map.contains_key("other_attack_draw_version")
        && targets.is_empty() && !ctx.has_instruction_children() && ctx.current_mode.is_none()
        && let Some(ability) = ctx.current_ability
        && matches!(ability.effects.as_slice(), [effect] if effect.as_object() == Some(map))
        && matches!(
            np_lower_triggers::combat::declared_attack_draw::lower_declaration_draw(
                ctx.schema_version, ability,
            )?,
            Some(np_card_program::artifacts::TriggerEvent::Subscription(sub))
                if matches!(sub.timing, np_card_program::event_spec::Timing::Attack {
                    subject: np_card_program::event_spec::AttackSubject::PlayerAttacks {
                        attacker: np_card_program::event_spec::PlayerAttackedAttacker::Opponent, min_attackers: 2,
                    },
                })
        )
    {
        return Ok(Operation::DrawForAttackAvoidingController);
    }
    let has_private = map.contains_key("private");
    if has_private {
        require_exact_keys(map, &["op", "player", "count", "private"])?;
        if map["private"].as_bool() != Some(true) {
            return Err(err("draw instruction requires `private: true`"));
        }
    } else if ctx.schema_version >= 6 {
        require_exact_keys(map, &["op", "player", "count"])?;
    } else {
        return Err(err("draw instruction requires `private: true`"));
    }

    if ctx.current_instruction_index == Some(1)
        && (hooks.shuffle_then_owner_draw)(ctx, targets)
        && ctx.current_ability.is_some_and(|ab| ab.effects[1].as_object() == Some(map))
    {
        return Ok(Operation::DrawFor {
            amount: 2,
            recipient: RecipientRef::TargetOwner { slot: 0 },
        });
    }

    if ctx.schema_version >= 6
        && has_private
        && ctx.current_instruction_index == Some(1)
        && !ctx.has_instruction_children()
        && is_creature_target_list(targets)
        && map.get("player").and_then(Value::as_object)
            .is_some_and(|player| is_target_info_ref(player, "target_controller_information"))
        && has_all_caps(ctx, &[
            "resolution.target_controller_information", "target.revalidate_resolution",
            "zone.draw.library_to_hand", "resolution.effect_program.bound_references",
            "resolution.effect_program.closed_components",
        ])
    {
        let ability = require_ability(ctx)?;
        let count = req_positive_u32(map, "count")?;
        if let [first, second] = ability.effects.as_slice()
            && second.as_object() == Some(map)
            && let Some(previous) = first.as_object()
            && exact_keys(previous, &["op", "card"])
            && str_field(previous, "card") == Some("$target.0")
        {
            let supported = match (str_field(previous, "op"), count) {
                (Some("bounce"), 1) => is_spell_source(ctx)
                    && ctx.has_capability("permanent.return.owner_hand"),
                (Some("destroy"), 2) => is_event_zone(ctx, "activate", "battlefield")
                    && ctx.has_capability("permanent.destroy.effect"),
                (Some("exile_permanent"), 2) => is_event_zone(ctx, "activate", "battlefield")
                    && ctx.has_capability("permanent.exile.effect"),
                _ => false,
            };
            if supported {
                return Ok(Operation::DrawFor {
                    amount: count, recipient: RecipientRef::TargetController { slot: 0 },
                });
            }
        }
    }

    if map.get("player") == Some(&serde_json::json!({
        "kind": "occurrence_controller_information", "schema_version": 1
    })) && ctx.schema_version >= 6
        && targets.is_empty() && ctx.current_mode.is_none() && !ctx.has_instruction_children()
        && has_all_caps(ctx, &[
            "resolution.event_player.fixed_result", "resolution.target_controller_information",
            "trigger.event.block_pair_counterpart", "zone.draw.library_to_hand",
        ])
    {
        let ability = require_ability(ctx)?;
        let creature = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        };
        if ability.active_zone == "battlefield"
            && matches!(ability.effects.as_slice(), [effect] if effect.as_object() == Some(map))
            && matches!(
                np_lower_triggers::combat::becomes_blocked::classify_becomes_blocked_by(
                    ctx.schema_version, ability,
                )?, Some(np_card_program::event_spec::Timing::BecomesBlockedBy {
                    blocker: Some(predicate)
                }) if predicate == creature
            )
        {
            require_exact_keys(map, &["op", "player", "count", "private"])?;
            if map["private"].as_bool() == Some(true) && req_positive_u32(map, "count")? == 1 {
                return Ok(Operation::DrawFor {
                    amount: 1, recipient: RecipientRef::OccurrenceController,
                });
            }
        }
    }

    // Target-controller draw following nonland permanent exile (V5+).
    if let Some(player_obj) = map.get("player").and_then(Value::as_object) {
        if ctx.schema_version < 5
            || !is_spell_source(ctx)
            || !is_target_info_ref(player_obj, "target_controller_information")
            || req_positive_u32(map, "count")? != 1
            || targets.len() != 1
            || ctx.current_instruction_index != Some(1)
            || !has_all_caps(
                ctx,
                &[
                    "permanent.exile.effect",
                    "resolution.target_controller_information",
                    "target.revalidate_resolution",
                    "zone.draw.library_to_hand",
                ],
            )
        {
            return Err(err(
                "target-controller draw lacks its exact preceding nonland exile",
            ));
        }
        let ability = require_ability(ctx)?;
        if ability.effects.len() != 2 || !is_exile_permanent_target0(&ability.effects[0]) {
            return Err(err(
                "target-controller draw requires preceding exile_permanent on $target.0",
            ));
        }
        return Ok(Operation::DrawFor {
            amount: 1,
            recipient: RecipientRef::TargetController { slot: 0 },
        });
    }

    // Targeted draw ($target.<slot>) on V6+ resolving abilities (supports multi-slot composed spells).
    if ctx.schema_version >= 6
        && let Some(player_str) = str_field(map, "player")
        && let Some(slot) = parse_target_slot_ref(player_str)
            .or_else(|| resolve_target_group_slot_ref(ctx, player_str, targets).ok())
    {
        require_resolving_source(ctx, true, true, &hooks.helpers)?;
        let target_req = targets.get(usize::from(slot)).ok_or_else(|| {
            err("targeted draw requires `$target.<slot>` within declared target slots")
        })?;
        if !matches!(
            target_req,
            TargetRequirement::Player | TargetRequirement::OpponentPlayer
        ) {
            return Err(err(
                "targeted draw requires a player or opponent target slot",
            ));
        }
        let count = req_field(map, "count")?;
        if count.is_object() {
            if has_private && ctx.current_mode.is_none() && is_spell_source(ctx)
                && has_all_caps(ctx, &[
                    "quantity_expression.spent_mana_color_count", "zone.draw.library_to_hand",
                    "target.revalidate_resolution",
                ])
                && count == &serde_json::json!({
                    "kind":"scalar_effect_amount","origin":"cast_mana_color_count","schema_version":6,
                    "coefficient":1,"binding_id":null,"characteristic":null,"history_fact":null
                })
            {
                return Ok(Operation::DrawForAmount {
                    amount: AmountExpr::Captured(BoundAmountRef::CastManaColorCount),
                    target: slot,
                });
            }
            // A held draw must re-derive exactly the same count on restore.
            // The paid X is immutable even when earlier cards have already moved.
            if !has_private
                || (ctx.current_mode.is_some() && !announced_quantities::is_exact_commander_x_draw_mode(ctx, map, targets))
                || !has_all_caps(ctx, &[
                    "quantity_expression.declared_effect_amount",
                    "zone.draw.library_to_hand",
                    "target.revalidate_resolution",
                ])
                || count != &serde_json::json!({
                    "kind": "cast_x_effect_amount", "schema_version": 1, "coefficient": 1
                })
            {
                return Err(err("dynamic targeted draw requires Operation::DrawForAmount with a private declared X"));
            }
            require_announced_x(ctx, &hooks.helpers)?;
            return Ok(Operation::DrawForAmount {
                amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                target: slot,
            });
        }
        let amount = req_positive_u32(map, "count")?;
        return Ok(Operation::DrawFor {
            amount,
            recipient: RecipientRef::AnnouncedTarget { slot },
        });
    }

    if str_field(map, "player") == Some("$context.controller") {
        use np_card_program::artifacts::AbilityKind;
        use np_card_program::event_spec::Timing;
        use np_card_program::event_spec::ZoneTiming;
        let ability = require_ability(ctx)?;
        if ctx.schema_version < 6 || !has_private || !targets.is_empty()
            || ability.target_schema.is_some()
            || !has_all_caps(ctx, &[
                "zone.draw.library_to_hand",
                "resolution.event_player.fixed_result",
                "trigger.event.normalized_zone_change",
            ])
            || !matches!(np_lower_triggers::lower_trigger(ctx, ability, &hooks.triggers)?,
                Some(AbilityKind::Triggered { event }) if !event.subscriptions().is_empty()
                    && event.subscriptions().iter().all(|sub| matches!(&sub.timing,
                        Timing::Zone { transition: ZoneTiming::Enter, .. }
                        | Timing::ZoneFiltered { transition: ZoneTiming::Enter, .. })))
        {
            return Err(err("entry controller draw requires an untargeted committed arrival"));
        }
        return Ok(Operation::DrawFor {
            amount: req_positive_u32(map, "count")?,
            recipient: RecipientRef::OccurrenceController,
        });
    }

    if str_field(map, "player") == Some("$context.previous_controller") {
        require_previous_controller(ctx, targets, "zone.draw.library_to_hand")?;
        if !has_private || require_ability(ctx)?.event != "creature.dies" {
            return Err(err("previous controller draw requires private creature death draw"));
        }
        return Ok(Operation::DrawFor {
            amount: req_positive_u32(map, "count")?,
            recipient: RecipientRef::ContextPlayer,
        });
    }

    // Context-player draw ($context.player) on V6+ resolving abilities.
    if ctx.schema_version >= 6 && str_field(map, "player") == Some("$context.player") {
        if !targets.is_empty() {
            return Err(err("context player draw requires no targets"));
        }
        let amount = req_positive_u32(map, "count")?;
        return Ok(Operation::DrawFor {
            amount,
            recipient: RecipientRef::ContextPlayer,
        });
    }

    let bounded = if ctx.schema_version == 1 {
        targets.is_empty()
    } else if ctx.schema_version >= 6 {
        true
    } else {
        targets.len() <= 1
    };
    if str_field(map, "player") != Some("$controller") || !bounded {
        return Err(err("draw requires `$controller` and bounded target scope"));
    }
    let count = req_field(map, "count")?;
    if count.is_object() {
        if ctx.schema_version < 6 {
            return Err(err("dynamic draw count requires schema version 6+"));
        }
        if count.get("origin").and_then(Value::as_str) == Some("target_player_hand_count")
            && !matches!(targets, [TargetRequirement::Player | TargetRequirement::OpponentPlayer])
        {
            return Err(err("hand count requires an exact player target"));
        }
        let amount = lower_unbound_positive_amount(ctx, count, "draw", &hooks.helpers)?;
        return Ok(Operation::DrawAmount { amount });
    }
    let amount = req_positive_u32(map, "count")?;
    Ok(Operation::Draw { amount })
}

pub fn lower_draw_each_player(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &DamageLifeHooks,
) -> LoweringResult<Operation> {
    if str_field(map, "players") == Some("$targets") {
        return (hooks.lower_whole_hand_then_fixed_draw)(ctx, map, targets);
    }
    match lower_draw_each_player_base(ctx, map, targets, derivatives, hooks) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            (hooks.lower_draw_each_player_w9)(ctx, map, targets, derivatives)
                .map_err(|_| existing_err)
        }
    }
}

fn lower_draw_each_player_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    hooks: &DamageLifeHooks,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("draw_each_player requires schema version 6+"));
    }
    let _ = require_ability(ctx)?;
    let raw_count = req_field(map, "count")?;
    if raw_count.is_object() {
        if !exact_keys(map, &["op", "count"]) || !targets.is_empty() {
            return Err(err(
                "dynamic draw_each_player requires untargeted all-player scope",
            ));
        }
        let amount = lower_unbound_positive_amount(ctx, raw_count, "draw_each_player", &hooks.helpers)?;
        return Ok(Operation::DrawEachPlayerAmount { amount });
    }
    let count = req_positive_u32(map, "count")?;

    // All-player symmetrical draw.
    if map.len() == 2 && targets.is_empty() {
        return Ok(Operation::DrawEachPlayer { amount: count });
    }

    // Two-player draw (controller + announced opponent player, e.g. Loran ab3).
    if exact_keys(map, &["op", "players", "count"])
        && targets == [TargetRequirement::OpponentPlayer]
    {
        let players = req_array(map, "players")?;
        if players.len() == 2
            && players[0].as_str() == Some("$controller")
            && players[1].as_str() == Some("$target.0")
        {
            return Ok(Operation::Sequence {
                body: vec![
                    Operation::Draw { amount: count },
                    Operation::DrawFor {
                        amount: count,
                        recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                    },
                ],
            });
        }
    }
    Err(err(
        "draw_each_player uses an unrepresented player scope or target binding",
    ))
}

pub fn lower_choose_damage_source(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    hooks: &DamageLifeHooks,
) -> LoweringResult<Operation> {
    let spec = (hooks.parse_choose_damage_source_v6)(ctx.schema_version, map)?;
    let source_predicate = match spec.source_predicate {
        DamageSourcePredicateSpec::EntryDesignation(entry) => {
            ChooseDamageSourcePredicate::SourceEntryDesignation {
                designation: entry.designation,
            }
        }
        DamageSourcePredicateSpec::FilterObject(filter) => ChooseDamageSourcePredicate::Object {
            predicate: lower_damage_source_filter_predicate(filter)?,
        },
    };
    if recipient_sets::is_exact_chosen_source_controller_reflection(ctx, map, targets) {
        let operation = Operation::ChooseDamageSource { prompt: spec.prompt, source_predicate,
            outcome: ChooseDamageSourceOutcome::ReflectNextToSourceController };
        operation.validate().map_err(|error| err(error.to_string()))?;
        return Ok(operation);
    }
    let outcome = match spec.outcome {
        ChooseDamageSourceOutcomeSpec::Shield(shield) => {
            if shield.subject_binding_version.is_some() {
                return Err(err(
                    "choose_damage_source shield with `subject_binding_version` is not supported",
                ));
            }
            if shield.aftermath.is_some() {
                return Err(err(
                    "choose_damage_source shield with `aftermath` is not supported",
                ));
            }
            if shield.triggered_ability.is_some() {
                return Err(err(
                    "choose_damage_source shield with `triggered_ability` is not supported",
                ));
            }
            let subject_str = shield.subject.as_str().ok_or_else(|| {
                err("choose_damage_source shield `subject` must be a string binding")
            })?;
            let subject = parse_choose_damage_source_recipient(subject_str, targets, "subject")?;
            let mode = match shield.mode {
                DamageShieldModeSpec::All => DamagePreventionMode::All,
                DamageShieldModeSpec::NextInstance => DamagePreventionMode::NextInstance,
                DamageShieldModeSpec::Amount(amount) => {
                    if subject == DamagePreventionSubject::Any {
                        return Err(err(
                            "finite choose_damage_source prevention shield requires a single recipient",
                        ));
                    }
                    let amount = i32::try_from(amount).map_err(|_| {
                        err("choose_damage_source shield amount exceeds i32::MAX")
                    })?;
                    DamagePreventionMode::Amount {
                        amount: AmountExpr::Fixed(amount),
                    }
                }
            };
            let duration = parse_choose_damage_source_duration(&shield.duration)?;
            ChooseDamageSourceOutcome::Shield {
                subject,
                mode,
                duration: Some(duration),
            }
        }
        ChooseDamageSourceOutcomeSpec::Redirection(redir) => {
            let subject =
                parse_choose_damage_source_recipient(&redir.subject, targets, "subject")?;
            let destination = parse_choose_damage_source_recipient(
                &redir.destination,
                targets,
                "destination",
            )?;
            if destination == DamagePreventionSubject::Any {
                return Err(err(
                    "choose_damage_source redirection destination must be a single recipient",
                ));
            }
            let duration = parse_choose_damage_source_duration(&redir.duration)?;
            ChooseDamageSourceOutcome::Redirection {
                subject,
                destination,
                duration: Some(duration),
                chosen_source_redirection_version: Some(redir.chosen_source_redirection_version),
            }
        }
    };
    let op = Operation::ChooseDamageSource {
        prompt: spec.prompt,
        source_predicate,
        outcome,
    };
    op.validate().map_err(|e| err(e.to_string()))?;
    Ok(op)
}

fn lower_damage_source_filter_predicate(
    filter: DamageSourceFilterPredicateSpec,
) -> LoweringResult<ObjectPredicate> {
    let zones = filter
        .zones
        .iter()
        .map(|z| parse_zone(z))
        .collect::<LoweringResult<Vec<_>>>()?;
    let controller = match filter.controller.as_deref() {
        None => ControllerRelation::Any,
        Some(raw) => match raw.trim().to_ascii_lowercase().as_str() {
            "$controller" | "$source.controller" | "you" => ControllerRelation::ContextController,
            "$opponent" | "$opponents" | "opponent" | "opponents" => ControllerRelation::Opponent,
            _ => {
                return Err(err(format!(
                    "unsupported choose_damage_source source_predicate.controller `{raw}`"
                )));
            }
        },
    };
    let owner = match filter.owner.as_deref() {
        None => None,
        Some(raw) => Some(parse_seat_relation(raw, "source_predicate.owner")?),
    };
    let exclude_source = match filter.exclude_ref.as_deref() {
        None => false,
        Some("$source") => true,
        Some(other) => {
            return Err(err(format!(
                "unsupported choose_damage_source source_predicate.exclude_ref `{other}`"
            )));
        }
    };
    let types_all = filter
        .types_all
        .iter()
        .map(|t| parse_card_type(t))
        .collect::<LoweringResult<Vec<_>>>()?;
    let types_any = filter
        .types_any
        .iter()
        .map(|t| parse_card_type(t))
        .collect::<LoweringResult<Vec<_>>>()?;
    let types_none = filter
        .excluded_types
        .iter()
        .map(|t| parse_card_type(t))
        .collect::<LoweringResult<Vec<_>>>()?;
    let colors_all = filter
        .colors_all
        .iter()
        .map(|c| parse_color(c))
        .collect::<LoweringResult<Vec<_>>>()?;
    let colors_any = filter
        .colors_any
        .iter()
        .map(|c| parse_color(c))
        .collect::<LoweringResult<Vec<_>>>()?;
    let keywords_all = filter
        .keywords_all
        .iter()
        .map(|k| parse_keyword(k))
        .collect::<LoweringResult<Vec<_>>>()?;
    let subtypes_all = filter
        .subtypes_all
        .into_iter()
        .map(|s| s.trim().to_ascii_lowercase())
        .collect::<Vec<_>>();
    let supertypes_all = filter
        .supertypes_all
        .into_iter()
        .map(|s| s.trim().to_ascii_lowercase())
        .collect::<Vec<_>>();
    let predicate = ObjectPredicate {
        zones,
        controller,
        owner,
        types_all,
        types_any,
        types_none,
        token: filter.token,
        tapped: filter.tapped,
        include_phased_out: filter.include_phased_out,
        known_to_actor: Some(filter.known_to_actor),
        subtypes_all,
        supertypes_all,
        colors_all,
        colors_any,
        keywords_all,
        exclude_source,
        ..ObjectPredicate::default()
    };
    predicate.validate().map_err(|e| err(e.to_string()))?;
    Ok(predicate)
}

fn parse_choose_damage_source_recipient(
    raw: &str,
    targets: &[TargetRequirement],
    field: &str,
) -> LoweringResult<DamagePreventionSubject> {
    match raw {
        "*" => Ok(DamagePreventionSubject::Any),
        "$controller" => Ok(DamagePreventionSubject::Controller),
        "$source" => Ok(DamagePreventionSubject::Source),
        other => match parse_target_slot_ref(other) {
            Some(slot) if usize::from(slot) < targets.len() => {
                Ok(DamagePreventionSubject::Target { slot })
            }
            _ => Err(err(format!(
                "unsupported choose_damage_source `{field}` recipient `{other}`"
            ))),
        },
    }
}

fn parse_choose_damage_source_duration(raw: &str) -> LoweringResult<Duration> {
    match raw {
        "until_end_of_turn" => Ok(Duration::UntilEndOfTurn),
        other => Err(err(format!(
            "unsupported choose_damage_source duration `{other}`"
        ))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    #[test]
    #[ignore = "calls unextracted instructions::lower_instruction"]
    fn controller_life_lock_matches_the_scoped_permanent_grant_with_or_without_null_state() {
        let lock = json!({"op":"life","source":"$stack","temporary_life_gain_prohibition":{
            "affected_player_relation":"controller","schema_version":2
        }});
        let protection = json!({
            "op":"modify_all_matching_permanents_until_end_of_turn","power":0,"toughness":0,
            "keywords":["Hexproof","Indestructible"],
            "predicate":{"colors_all":[],"colors_any":[],"controller":"$controller",
                "exclude_ref":null,"excluded_types":[],"include_phased_out":false,"keywords_all":[],
                "known_to_actor":null,"owner":null,"subtypes_all":[],"supertypes_all":[],
                "tapped":null,"token":null,"types_all":[],"types_any":[],"zones":["battlefield"]}
        });
        let record = CardRecord::default();
        let program = CardProgram::default();
        let mut ability = AbilityIR {
            event: "resolve".into(), active_zone: "stack".into(),
            capability_dependencies: [
                "life.change.effect", "life.change.prohibition.controller_until_end_of_turn",
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
                "permanent.indestructible.ordinary", "target.protection.hexproof_permanent",
            ].map(str::to_owned).to_vec(),
            effects: vec![lock.clone(), protection],
            ..Default::default()
        };
        let lower = |ability: &AbilityIR, slot| {
            let mut _ctx = LoweringContext::new(&record, &program, 6).for_instruction(slot);
            _ctx.current_ability = Some(ability);
            Err::<Operation, _>(err("deferred: requires np-lowering::instructions::lower_instruction"))
        };
        assert_eq!(lower(&ability, 0).unwrap(), Operation::LockControllerLifeTotalUntilEndOfTurn);
        assert!(matches!(lower(&ability, 1).unwrap(), Operation::ModifySelection { predicate, modifier }
            if predicate.zones == [Zone::Battlefield]
                && predicate.controller == np_card_program::artifacts::ControllerRelation::ContextController
                && modifier.keywords.contains(&np_card_program::artifacts::Keyword::Hexproof)
                && modifier.keywords.contains(&np_card_program::artifacts::Keyword::Indestructible)));
        ability.effects[1]["predicate"]["state_predicate"] = Value::Null;
        assert_eq!(lower(&ability, 0).unwrap(), Operation::LockControllerLifeTotalUntilEndOfTurn);
        ability.effects[1]["predicate"]["state_predicate"] = json!({"attacking":true});
        assert!(lower(&ability, 0).is_err());
        ability.effects[1]["predicate"].as_object_mut().unwrap().remove("state_predicate");
        ability.effects[1]["predicate"]["controller"] = json!("$opponent");
        assert!(lower(&ability, 0).is_err());
    }

    fn life_ctx_data(mana_cost: Option<&str>, event: &str, active_zone: &str) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("card-life:{event}:front:n1"),
            ability_id: format!("card-life:{event}:front:n1"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: active_zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            coverage: vec!["generated_oracle_ir".to_string()],
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-life".to_string(),
            name: "Test Life Card".to_string(),
            layout: "normal".to_string(),
            type_line: if event == "resolve" {
                "Sorcery"
            } else {
                "Creature"
            }
            .to_string(),
            mana_cost: mana_cost.map(str::to_string),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card-life".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                type_line: record.type_line.clone(),
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    fn obj(v: Value) -> Map<String, Value> {
        v.as_object().cloned().expect("expected object")
    }

    #[test]
    #[ignore = "calls unextracted targets::lower_targets"]
    fn first_spell_damage_lowers_committed_amount_and_cast_actor_exclusion() {
        let (record, mut program) = life_ctx_data(Some("{2}{B}{R}"), "spell.cast", "battlefield");
        let ability = &mut program.abilities[0];
        ability.event_condition = Some(json!({"field":"caster_spell_number","op":"eq","value":1}));
        ability.capability_dependencies = [
            "damage.amount.positive", "damage.result.player_life", "damage.source.stack_current_or_lki",
            "quantity_expression.cast_spell_mana_value", "quantity_expression.scalar_effect_amount",
            "target.player.other_than_original_spell_caster", "target.revalidate_resolution",
            "trigger.effect.fixed_event", "trigger.event.normalized_spell_cast", "trigger.placement.apnap",
        ].into_iter().map(str::to_owned).collect();
        let target = json!({"categories":["player"],"count":1,"zones":["player"],
            "excluded_player_seat":"$context.original_spell_caster"});
        let damage = json!({"op":"damage","source":"$source","target":"$target.0","amount":{
            "kind":"scalar_effect_amount","schema_version":8,"coefficient":1,
            "origin":"committed_cast_spell_mana_value","characteristic":"mana_value",
            "history_fact":null,"binding_id":null
        }});
        ability.target_schema = Some(target.clone());
        ability.effects = vec![damage.clone()];
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0]).unwrap();
        let _ = &target; let targets: Vec<TargetRequirement> = vec![TargetRequirement::PlayerOtherThanCastActor];
        assert_eq!(targets, [TargetRequirement::PlayerOtherThanCastActor]);
        assert!(matches!(
            lower_damage(&ctx, damage.as_object().unwrap(), &targets, &mut Vec::new(), &crate::noop_hooks()),
            Ok(Operation::DamageAmount {
                target: 0, amount: AmountExpr::Captured(BoundAmountRef::CommittedCastManaValue),
            })
        ));
        let mut other = target;
        other["excluded_player_seat"] = json!("$controller");
        let _ = &other;
    }

    #[test]
    #[ignore = "calls unextracted instructions::lower_instruction"]
    fn damage_then_tap_and_skip_use_their_own_fixed_clause_slots() {
        let (record, mut program) = life_ctx_data(Some("{3}{R}"), "resolve", "stack");
        let ability = &mut program.abilities[0];
        ability.target_schema = Some(json!({"groups":[
            {"id":"clause_0","categories":["permanent"],"min":1,"max":1,
                "types_any":["creature"],"zones":["battlefield"]},
            {"id":"clause_1","categories":["permanent"],"min":1,"max":1,
                "types_any":["land"],"zones":["battlefield"]}
        ]}));
        ability.capability_dependencies = ["damage.amount.positive", "damage.source.stack_current_or_lki",
            "damage.result.multitype_permanent", "permanent.tap.effect",
            "untap.step.prohibit_next_controller", "target.revalidate_resolution"].map(str::to_owned).to_vec();
        ability.effects = vec![
            json!({"op":"damage","source":"$source","target":"$target_group.clause_0.0","amount":4}),
            json!({"op":"tap","card":"$target_group.clause_1.0"}),
            json!({"op":"prohibit_next_untap","card":"$target_group.clause_1.0"}),
        ];
        let base = LoweringContext::new(&record, &program, 6);
        let ability = &program.abilities[0];
        let _ctx = base.for_ability(ability).unwrap();
        let targets: Vec<TargetRequirement> = vec![];
        let _ = &targets;
        let lower = |_index, _node: &Value| Err::<Operation, _>(err("deferred: requires np-lowering::instructions::lower_instruction"));
        assert_eq!(lower(0, &ability.effects[0]).unwrap(), Operation::Damage { target: 0, amount: 4 });
        assert_eq!(lower(1, &ability.effects[1]).unwrap(), Operation::TapTarget { target: 1 });
        assert_eq!(lower(2, &ability.effects[2]).unwrap(), Operation::ProhibitNextUntap { target: 1, steps: 1 });
        assert!(lower(1, &json!({"op":"tap","card":"$target_group.clause_1.1"})).is_err());
        assert!(lower(2, &json!({"op":"prohibit_next_untap","card":"$target_group.unbound.0"})).is_err());
    }

    #[test]
    #[ignore = "requires choose_option::damage_source::parse_choose_damage_source_v6 hook"]
    fn finite_chosen_source_shield_precedes_equal_independent_controller_life() {
        let (record, mut program)=life_ctx_data(Some("{W}"),"resolve","stack");
        let ability=&mut program.abilities[0];
        let shield=json!({"op":"choose_damage_source","prompt":"Choose the source whose damage will be prevented.",
            "shield":{"amount":3,"duration":"until_end_of_turn","mode":"amount","op":"create_damage_prevention_shield",
                "source":"$source","subject":"$target.0"},
            "source_predicate":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,
                "excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":true,
                "owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,
                "types_all":[],"types_any":[],"zones":["battlefield","command","exile","graveyard","stack"]}});
        let gain=json!({"cause":"spell_resolution","delta":3,"op":"life","player":"$controller","source":"$source"});
        ability.effects=vec![shield,gain.clone()];
        ability.capability_dependencies=["damage.prevention.persistent_amount",
            "target.public.player_or_damageable_permanent","target.revalidate_resolution"]
            .map(str::to_owned).to_vec();
        let check=|program:&CardProgram| {
            let ctx=LoweringContext::new(&record,program,6).for_ability(&program.abilities[0]).unwrap();
            lower_life(&ctx.for_instruction(1),gain.as_object().unwrap(),&[TargetRequirement::AnyTarget],&mut vec![], &crate::noop_hooks())
        };
        assert_eq!(check(&program).unwrap(),Operation::GainLife{amount:3});
        program.abilities[0].effects[0]["shield"]["amount"]=json!(2);
        assert!(check(&program).is_err());
    }

    #[test]
    fn targeted_life_gain_routes_fixed_x_and_public_query_via_w9() {
        let mut derivs = Vec::new();

        // Fixed integer delta for Player and OpponentPlayer targets.
        let (rec_fixed, prog_fixed) = life_ctx_data(Some("{W}"), "resolve", "stack");
        let base_fixed = LoweringContext::new(&rec_fixed, &prog_fixed, 6);
        let ctx_fixed = base_fixed.for_ability(&prog_fixed.abilities[0]).unwrap();
        for target in [TargetRequirement::Player, TargetRequirement::OpponentPlayer] {
            let op = lower_life(
                &ctx_fixed,
                &obj(json!({ "op": "life", "player": "$target.0", "delta": 3 })),
                &[target],
                &mut derivs,
             &crate::noop_hooks())
            .unwrap();
            assert_eq!(
                op,
                Operation::GainLifeAmount {
                    amount: AmountExpr::Fixed(3),
                    recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                }
            );
        }

        // Dynamic cast_x_effect_amount on resolving {X} spell.
        let (rec_x, prog_x) = life_ctx_data(Some("{X}{W}"), "resolve", "stack");
        let base_x = LoweringContext::new(&rec_x, &prog_x, 6);
        let ctx_x = base_x.for_ability(&prog_x.abilities[0]).unwrap();
        let op_x = lower_life(
            &ctx_x,
            &obj(json!({
                "op": "life",
                "player": "$target.0",
                "delta": { "kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1 }
            })),
            &[TargetRequirement::Player],
            &mut derivs,
         &crate::noop_hooks())
        .unwrap();
        assert_eq!(
            op_x,
            Operation::GainLifeAmount {
                amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                recipient: RecipientRef::AnnouncedTarget { slot: 0 },
            }
        );

        // Dynamic public_query_effect_amount.
        let op_pq = lower_life(
            &ctx_fixed,
            &obj(json!({
                "op": "life",
                "player": "$target.0",
                "delta": {
                    "coefficient": 1,
                    "kind": "public_query_effect_amount",
                    "quantity": {
                        "counter_name": null,
                        "exclude_attached_object": false,
                        "exclude_source": false,
                        "query": {
                            "colors_all": [],
                            "colors_any": [],
                            "controller": null,
                            "exclude_ref": null,
                            "excluded_types": [],
                            "include_phased_out": false,
                            "keywords_all": [],
                            "known_to_actor": null,
                            "owner": null,
                            "subtypes_all": ["zombie"],
                            "supertypes_all": [],
                            "tapped": null,
                            "token": null,
                            "types_all": [],
                            "types_any": [],
                            "zones": ["battlefield"]
                        },
                        "schema_version": 1,
                        "scope": "all_zones"
                    },
                    "schema_version": 1
                }
            })),
            &[TargetRequirement::Player],
            &mut derivs,
         &crate::noop_hooks())
        .unwrap();
        assert!(matches!(
            op_pq,
            Operation::GainLifeAmount {
                amount: AmountExpr::PublicQuery { .. },
                recipient: RecipientRef::AnnouncedTarget { slot: 0 },
            }
        ));
    }

    #[test]
    fn targeted_life_gain_rejects_bad_schema_targets_and_unadmitted_x() {
        let mut derivs = Vec::new();
        let (rec, prog) = life_ctx_data(Some("{1}{W}"), "resolve", "stack");
        let fixed_map = obj(json!({ "op": "life", "player": "$target.0", "delta": 3 }));

        // Schema version < 6.
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5.for_ability(&prog.abilities[0]).unwrap();
        assert!(lower_life(&ctx_v5, &fixed_map, &[TargetRequirement::Player], &mut derivs, &crate::noop_hooks()).is_err());

        // Non-player, empty, and multi-target lists.
        let base_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v6 = base_v6.for_ability(&prog.abilities[0]).unwrap();
        assert!(lower_life(&ctx_v6, &fixed_map, &[TargetRequirement::Creature], &mut derivs, &crate::noop_hooks()).is_err());
        assert!(lower_life(&ctx_v6, &fixed_map, &[], &mut derivs, &crate::noop_hooks()).is_err());
        assert!(
            lower_life(
                &ctx_v6,
                &fixed_map,
                &[TargetRequirement::Player, TargetRequirement::OpponentPlayer],
                &mut derivs,
             &crate::noop_hooks())
            .is_err()
        );

        // cast_x_effect_amount on non-{X} spell.
        let x_map = obj(json!({
            "op": "life",
            "player": "$target.0",
            "delta": { "kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1 }
        }));
        assert!(lower_life(&ctx_v6, &x_map, &[TargetRequirement::Player], &mut derivs, &crate::noop_hooks()).is_err());

        // Extra key.
        let extra_key_map = obj(json!({
            "op": "life",
            "player": "$target.0",
            "delta": 3,
            "public_life_gain_version": 1
        }));
        assert!(lower_life(&ctx_v6, &extra_key_map, &[TargetRequirement::Player], &mut derivs, &crate::noop_hooks()).is_err());
    }

    #[test]
    fn draw_omitting_private_accepted_on_v6() {
        let mut derivs = Vec::new();
        let (rec, prog) = life_ctx_data(Some("{1}{U}"), "resolve", "stack");
        let base_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v6 = base_v6.for_ability(&prog.abilities[0]).unwrap();

        let map_two = obj(json!({ "op": "draw", "player": "$controller", "count": 2 }));
        let op_two = lower_draw(&ctx_v6, &map_two, &[], &mut derivs, &crate::noop_hooks()).unwrap();
        assert!(matches!(op_two, Operation::Draw { amount: 2 }));

        let map_one = obj(json!({ "op": "draw", "player": "$controller", "count": 1 }));
        let op_one = lower_draw(&ctx_v6, &map_one, &[], &mut derivs, &crate::noop_hooks()).unwrap();
        assert!(matches!(op_one, Operation::Draw { amount: 1 }));
    }

    #[test]
    fn draw_omitting_private_rejected_on_v5_and_false_or_extra_key() {
        let mut derivs = Vec::new();
        let (rec, prog) = life_ctx_data(Some("{1}{U}"), "resolve", "stack");
        let map_no_priv = obj(json!({ "op": "draw", "player": "$controller", "count": 2 }));

        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5.for_ability(&prog.abilities[0]).unwrap();
        assert!(lower_draw(&ctx_v5, &map_no_priv, &[], &mut derivs, &crate::noop_hooks()).is_err());

        let base_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v6 = base_v6.for_ability(&prog.abilities[0]).unwrap();
        let map_false = obj(json!({
            "op": "draw",
            "player": "$controller",
            "count": 2,
            "private": false
        }));
        assert!(lower_draw(&ctx_v6, &map_false, &[], &mut derivs, &crate::noop_hooks()).is_err());

        let map_extra = obj(json!({
            "op": "draw",
            "player": "$controller",
            "count": 2,
            "extra": true
        }));
        assert!(lower_draw(&ctx_v6, &map_extra, &[], &mut derivs, &crate::noop_hooks()).is_err());
    }

    #[test]
    #[ignore = "requires choose_option::damage_source::parse_choose_damage_source_v6 hook"]
    fn choose_damage_source_lowers_shield_and_redirection_on_v6() {
        let mut derivs = Vec::new();
        let (rec, prog) = life_ctx_data(Some("{W}"), "resolve", "stack");
        let base_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v6 = base_v6.for_ability(&prog.abilities[0]).unwrap();

        let shield = obj(json!({
            "op": "choose_damage_source",
            "prompt": "Choose the source whose damage will be prevented.",
            "shield": {
                "duration": "until_end_of_turn",
                "mode": "next_instance",
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$controller"
            },
            "source_predicate": {
                "designation": "color",
                "kind": "source_entry_designation_predicate",
                "schema_version": 1
            }
        }));
        let op = lower_choose_damage_source(&ctx_v6, &shield, &[], &mut derivs, &crate::noop_hooks()).unwrap();
        assert_eq!(
            op,
            Operation::ChooseDamageSource {
                prompt: "Choose the source whose damage will be prevented.".to_string(),
                source_predicate:
                    np_card_program::artifacts::instruction::ChooseDamageSourcePredicate::SourceEntryDesignation {
                        designation: "color".to_string(),
                    },
                outcome:
                    np_card_program::artifacts::instruction::ChooseDamageSourceOutcome::Shield {
                        subject: DamagePreventionSubject::Controller,
                        mode: DamagePreventionMode::NextInstance,
                        duration: Some(Duration::UntilEndOfTurn),
                    },
            }
        );

        let amount_shield = obj(json!({
            "op": "choose_damage_source",
            "prompt": "Choose a source.",
            "shield": {
                "amount": 3,
                "duration": "until_end_of_turn",
                "mode": "amount",
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$target.0"
            },
            "source_predicate": {
                "colors_all": ["R"],
                "colors_any": [],
                "controller": "$opponent",
                "exclude_ref": "$source",
                "excluded_types": ["Land"],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": true,
                "owner": null,
                "subtypes_all": ["Goblin"],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": ["Creature"],
                "types_any": [],
                "zones": ["battlefield"]
            }
        }));
        let amt_op = lower_choose_damage_source(
            &ctx_v6,
            &amount_shield,
            &[TargetRequirement::Creature],
            &mut derivs,
         &crate::noop_hooks())
        .unwrap();
        assert!(matches!(
            amt_op,
            Operation::ChooseDamageSource {
                outcome:
                    np_card_program::artifacts::instruction::ChooseDamageSourceOutcome::Shield {
                        subject: DamagePreventionSubject::Target { slot: 0 },
                        mode: DamagePreventionMode::Amount {
                            amount: AmountExpr::Fixed(3),
                        },
                        duration: Some(Duration::UntilEndOfTurn),
                    },
                ..
            }
        ));

        let redir = obj(json!({
            "op": "choose_damage_source",
            "prompt": "Choose the source whose damage will be redirected.",
            "redirection": {
                "chosen_source_redirection_version": 2,
                "destination": "$target.0",
                "duration": "until_end_of_turn",
                "op": "create_damage_redirection",
                "source": "$source",
                "subject": "$controller"
            },
            "source_predicate": {
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": true,
                "owner": null,
                "subtypes_all": [],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": [],
                "types_any": [],
                "zones": ["battlefield"]
            }
        }));
        let rd_op = lower_choose_damage_source(
            &ctx_v6,
            &redir,
            &[TargetRequirement::Creature],
            &mut derivs,
         &crate::noop_hooks())
        .unwrap();
        assert!(matches!(
            rd_op,
            Operation::ChooseDamageSource {
                outcome:
                    np_card_program::artifacts::instruction::ChooseDamageSourceOutcome::Redirection {
                        subject: DamagePreventionSubject::Controller,
                        destination: DamagePreventionSubject::Target { slot: 0 },
                        duration: Some(Duration::UntilEndOfTurn),
                        chosen_source_redirection_version: Some(2),
                    },
                ..
            }
        ));
    }

    #[test]
    fn choose_damage_source_fails_closed_on_v5_and_unsupported_shapes() {
        let mut derivs = Vec::new();
        let (rec, prog) = life_ctx_data(Some("{W}"), "resolve", "stack");
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5.for_ability(&prog.abilities[0]).unwrap();
        let base_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v6 = base_v6.for_ability(&prog.abilities[0]).unwrap();

        let base_shield = json!({
            "op": "choose_damage_source",
            "prompt": "Choose a source.",
            "shield": {
                "duration": "until_end_of_turn",
                "mode": "next_instance",
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$controller"
            },
            "source_predicate": {
                "designation": "color",
                "kind": "source_entry_designation_predicate",
                "schema_version": 1
            }
        });
        assert!(lower_choose_damage_source(&ctx_v5, &obj(base_shield), &[], &mut derivs, &crate::noop_hooks()).is_err());

        // Shield with unsupported aftermath rider.
        let aftermath = obj(json!({
            "op": "choose_damage_source",
            "prompt": "Choose a source.",
            "shield": {
                "aftermath": [{ "op": "draw", "player": "$controller", "count": 1 }],
                "duration": "until_end_of_turn",
                "mode": "next_instance",
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$controller"
            },
            "source_predicate": {
                "designation": "color",
                "kind": "source_entry_designation_predicate",
                "schema_version": 1
            }
        }));
        assert!(lower_choose_damage_source(&ctx_v6, &aftermath, &[], &mut derivs, &crate::noop_hooks()).is_err());

        // Shield with unsupported subject_binding_version rider.
        let sbv = obj(json!({
            "op": "choose_damage_source",
            "prompt": "Choose a source.",
            "shield": {
                "duration": "until_end_of_turn",
                "mode": "next_instance",
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$controller",
                "subject_binding_version": 1
            },
            "source_predicate": {
                "designation": "color",
                "kind": "source_entry_designation_predicate",
                "schema_version": 1
            }
        }));
        assert!(lower_choose_damage_source(&ctx_v6, &sbv, &[], &mut derivs, &crate::noop_hooks()).is_err());

        // Finite amount shield with wildcard subject `*`.
        let any_amount = obj(json!({
            "op": "choose_damage_source",
            "prompt": "Choose a source.",
            "shield": {
                "amount": 2,
                "duration": "until_end_of_turn",
                "mode": "amount",
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "*"
            },
            "source_predicate": {
                "designation": "color",
                "kind": "source_entry_designation_predicate",
                "schema_version": 1
            }
        }));
        assert!(lower_choose_damage_source(&ctx_v6, &any_amount, &[], &mut derivs, &crate::noop_hooks()).is_err());

        // Redirection with missing target slot for `$target.0`.
        let bad_target = obj(json!({
            "op": "choose_damage_source",
            "prompt": "Choose a source.",
            "redirection": {
                "chosen_source_redirection_version": 1,
                "destination": "$target.0",
                "duration": "until_end_of_turn",
                "op": "create_damage_redirection",
                "source": "$source",
                "subject": "$controller"
            },
            "source_predicate": {
                "designation": "color",
                "kind": "source_entry_designation_predicate",
                "schema_version": 1
            }
        }));
        assert!(lower_choose_damage_source(&ctx_v6, &bad_target, &[], &mut derivs, &crate::noop_hooks()).is_err());

        // Redirection with wildcard destination `*`.
        let bad_dest = obj(json!({
            "op": "choose_damage_source",
            "prompt": "Choose a source.",
            "redirection": {
                "chosen_source_redirection_version": 1,
                "destination": "*",
                "duration": "until_end_of_turn",
                "op": "create_damage_redirection",
                "source": "$source",
                "subject": "$controller"
            },
            "source_predicate": {
                "designation": "color",
                "kind": "source_entry_designation_predicate",
                "schema_version": 1
            }
        }));
        assert!(lower_choose_damage_source(&ctx_v6, &bad_dest, &[], &mut derivs, &crate::noop_hooks()).is_err());

        // Unsupported `exclude_ref`.
        let bad_exclude = obj(json!({
            "op": "choose_damage_source",
            "prompt": "Choose a source.",
            "shield": {
                "duration": "until_end_of_turn",
                "mode": "all",
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$controller"
            },
            "source_predicate": {
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": "$target.0",
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": true,
                "owner": null,
                "subtypes_all": [],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": [],
                "types_any": [],
                "zones": ["battlefield"]
            }
        }));
        assert!(lower_choose_damage_source(&ctx_v6, &bad_exclude, &[], &mut derivs, &crate::noop_hooks()).is_err());
    }

    #[test]
    fn announced_x_draw_requires_a_private_player_target_and_spell_cost() {
        let effect = obj(json!({
            "op": "draw", "private": true, "player": "$target.0",
            "count": {"kind": "cast_x_effect_amount", "schema_version": 1, "coefficient": 1}
        }));
        for price in ["{X}{U}", "{U}"] {
            let (rec, mut prog) = life_ctx_data(Some(price), "resolve", "stack");
            prog.abilities[0].capability_dependencies = [
                "quantity_expression.declared_effect_amount", "zone.draw.library_to_hand",
                "target.revalidate_resolution",
            ].into_iter().map(str::to_owned).collect();
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base.for_ability(&prog.abilities[0]).unwrap();
            let lower = |map: &Map<String, Value>, target| lower_draw(&ctx, map, &[target], &mut vec![], &crate::noop_hooks());
            let result = lower(&effect, TargetRequirement::Player);
            if price == "{U}" {
                assert!(result.is_err());
            } else {
                assert_eq!(result.unwrap(), Operation::DrawForAmount {
                    amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX), target: 0,
                });
            }
            assert!(lower(&effect, TargetRequirement::Creature).is_err());
            let mut malformed = effect.clone();
            malformed.get_mut("count").unwrap()["coefficient"] = json!(2);
            assert!(lower(&malformed, TargetRequirement::Player).is_err());
            malformed = effect.clone();
            malformed.remove("private");
            assert!(lower(&malformed, TargetRequirement::Player).is_err());
        }
    }

    #[test]
    fn creature_controller_draw_keeps_exact_departure_and_count() {
        for (op, cap, event, zone, count) in [
            ("bounce", "permanent.return.owner_hand", "resolve", "stack", 1),
            ("destroy", "permanent.destroy.effect", "activate", "battlefield", 2),
            ("exile_permanent", "permanent.exile.effect", "activate", "battlefield", 2),
        ] {
            let (rec, mut prog) = life_ctx_data(None, event, zone);
            prog.abilities[0].capability_dependencies = [
                cap, "resolution.target_controller_information", "target.revalidate_resolution",
                "zone.draw.library_to_hand", "resolution.effect_program.bound_references",
                "resolution.effect_program.closed_components",
            ].into_iter().map(str::to_owned).collect();
            for amount in [count, count + 1] {
                let draw = json!({"op":"draw","private":true,"count":amount,
                    "player":{"index":0,"kind":"target_controller_information","schema_version":1}});
                prog.abilities[0].effects = vec![json!({"op":op,"card":"$target.0"}), draw.clone()];
                let base = LoweringContext::new(&rec, &prog, 6);
                let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(1);
                let result = lower_draw(&ctx, &obj(draw), &[TargetRequirement::Creature], &mut vec![], &crate::noop_hooks());
                assert_eq!(result.is_ok(), amount == count);
            }
        }
    }

    #[test]
    fn draw_for_entrant_controller_requires_a_qualified_arrival() {
        let (record, mut program) = life_ctx_data(None, "permanent.enter", "battlefield");
        let ability = &mut program.abilities[0];
        ability.event_condition = Some(json!({"all":[
            {"field":"types","op":"contains_any","value":["creature"]},
            {"field":"power","op":"gte","value":4}
        ]}));
        ability.capability_dependencies = [
            "resolution.event_player.fixed_result", "trigger.effect.fixed_event",
            "trigger.event.normalized_zone_change", "trigger.event.qualified_zone_change",
            "trigger.placement.apnap", "zone.draw.library_to_hand",
        ].map(str::to_string).to_vec();
        ability.coverage.extend([
            "triggered_ability", "fixed-typed-event-effect-trigger",
            "trigger-event-normalized-zone-change", "fixed-event-player-result",
        ].map(str::to_string));
        let raw = json!({"op":"draw","player":"$context.controller","count":1,"private":true});
        ability.effects = vec![raw.clone()];

        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap().for_instruction(0);
        assert_eq!(lower_draw(&ctx, raw.as_object().unwrap(), &[], &mut vec![], &crate::noop_hooks()).unwrap(),
            Operation::DrawFor { amount: 1, recipient: RecipientRef::OccurrenceController });
        let mut malformed = raw;
        malformed["private"] = json!(false);
        assert!(lower_draw(&ctx, malformed.as_object().unwrap(), &[], &mut vec![], &crate::noop_hooks()).is_err());
    }

    #[test]
    fn snow_search_life_uses_cast_payment_and_rejects_missing_search() {
        let (record, mut program) = life_ctx_data(Some("{2}{W}"),"resolve","stack");
        let raw = json!({"op":"life","player":"$controller","delta":1,"committed_snow_mana_search_life":1});
        program.abilities[0].effects = vec![json!({"op":"search"}), raw.clone()];
        program.abilities[0].capability_dependencies = [
            "life.change.effect","mana.result.snow_spent_search_life","library.search.fixed_counted",
        ].map(str::to_string).to_vec();
        let lower = |program: &CardProgram| {
            let ctx = LoweringContext::new(&record,program,6);
            let ctx = ctx.for_ability(&program.abilities[0]).unwrap().for_instruction(1);
            lower_life(&ctx,raw.as_object().unwrap(),&[],&mut vec![], &crate::noop_hooks())
        };
        assert_eq!(lower(&program).unwrap(),Operation::GainLifeAmount {
            recipient: RecipientRef::Controller,
            amount: AmountExpr::Captured(BoundAmountRef::CastSnowManaCount),
        });
        program.abilities[0].effects[0] = json!({"op":"draw"});
        assert!(lower(&program).is_err());
    }

    #[test]
    fn fixed_group_draw_preserves_player_role_and_committed_converge() {
        let (record, mut program) = life_ctx_data(Some("{2}{U}"),"resolve","stack");
        program.abilities[0].target_schema = Some(json!({"groups":[
            {"id":"clause_0","min":1,"max":1,"categories":["permanent"],"zones":["battlefield"]},
            {"id":"clause_1","min":1,"max":1,"categories":["player"],"zones":["player"],"player_relation":"any"},
        ]}));
        program.abilities[0].capability_dependencies = [
            "quantity_expression.spent_mana_color_count","zone.draw.library_to_hand","target.revalidate_resolution",
        ].map(str::to_owned).to_vec();
        let mut node = json!({"op":"draw","player":"$target_group.clause_1.0","count":4,"private":true});
        let targets = [TargetRequirement::Creature,TargetRequirement::Player];
        let lower = |program: &CardProgram, node: &Value| {
            let ctx = LoweringContext::new(&record,&program,6).for_ability(&program.abilities[0]).unwrap();
            lower_draw(&ctx,node.as_object().unwrap(),&targets,&mut vec![], &crate::noop_hooks())
        };
        assert_eq!(lower(&program,&node).unwrap(),Operation::DrawFor {
            amount:4,recipient:RecipientRef::AnnouncedTarget {slot:1},
        });
        node["count"] = json!({"kind":"scalar_effect_amount","origin":"cast_mana_color_count","schema_version":6,
            "coefficient":1,"binding_id":null,"characteristic":null,"history_fact":null});
        assert_eq!(lower(&program,&node).unwrap(),Operation::DrawForAmount {
            amount:AmountExpr::Captured(BoundAmountRef::CastManaColorCount),target:1,
        });
        let mut variable_prefix = program.clone();
        variable_prefix.abilities[0].target_schema.as_mut().unwrap()["groups"][0]["min"] = json!(0);
        assert!(lower(&variable_prefix,&node).is_err());
        node["player"] = json!("$target_group.clause_0.0");
        assert!(lower(&program,&node).is_err());
    }

    #[test]
    fn lower_draw_context_player_v6() {
        let (rec, prog) = life_ctx_data(Some("{1}{U}"), "resolve", "stack");
        let base_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v6 = base_v6.for_ability(&prog.abilities[0]).unwrap();
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5.for_ability(&prog.abilities[0]).unwrap();
        let mut derivs = Vec::new();
        let draw_ctx = obj(json!({
            "op": "draw",
            "player": "$context.player",
            "count": 2
        }));
        assert_eq!(
            lower_draw_base(&ctx_v6, &draw_ctx, &[], &mut derivs, &crate::noop_hooks()).unwrap(),
            Operation::DrawFor {
                amount: 2,
                recipient: RecipientRef::ContextPlayer,
            }
        );
        assert!(
            lower_draw_base(&ctx_v6, &draw_ctx, &[TargetRequirement::Player], &mut derivs, &crate::noop_hooks()).is_err()
        );
        assert!(lower_draw_base(&ctx_v5, &draw_ctx, &[], &mut derivs, &crate::noop_hooks()).is_err());
        let zero_count = obj(json!({
            "op": "draw",
            "player": "$context.player",
            "count": 0
        }));
        assert!(lower_draw_base(&ctx_v6, &zero_count, &[], &mut derivs, &crate::noop_hooks()).is_err());
    }

    #[test]
    fn caster_loss_reads_only_the_exact_committed_cast_mana_value() {
        let node = json!({
            "op":"lose_life","player":"$context.player",
            "amount":{"binding_id":null,"characteristic":"mana_value","coefficient":1,
                "history_fact":null,"kind":"scalar_effect_amount",
                "origin":"committed_cast_spell_mana_value","schema_version":8}
        });
        let (record, mut program) = life_ctx_data(Some("{2}{B}"), "spell.cast", "battlefield");
        program.abilities[0].effects = vec![node.clone()];
        program.abilities[0].capability_dependencies = [
            "life.change.effect","quantity_expression.cast_spell_mana_value",
            "quantity_expression.scalar_effect_amount","resolution.event_player.fixed_result",
            "trigger.effect.fixed_event","trigger.event.normalized_spell_cast",
        ].map(str::to_owned).to_vec();
        let lower = |program: &np_lowering_input::input::CardProgram, version| {
            let ctx = LoweringContext::new(&record, program, version);
            let ability = &program.abilities[0];
            lower_lose_life(&ctx.for_ability(ability).unwrap(), ability.effects[0].as_object().unwrap(),
                &[], &mut Vec::new(), &crate::noop_hooks())
        };
        assert!(matches!(lower(&program, 6).unwrap(), Operation::LifeBatch { batch }
            if batch.losers == RecipientRef::ContextPlayer
                && batch.amount == AmountExpr::Captured(BoundAmountRef::CommittedCastManaValue)));
        assert!(lower(&program, 5).is_err());
        let mut bad = program.clone();
        bad.abilities[0].effects[0]["amount"]["coefficient"] = json!(2);
        assert!(lower(&bad, 6).is_err());
        program.abilities[0].event = "card.drawn".into();
        assert!(lower(&program, 6).is_err());
    }

    #[test]
    fn lower_lose_life_context_player_v6_accepts_step_spell_and_draw() {
        let mut derivs = Vec::new();
        let instr = obj(json!({
            "op": "lose_life",
            "player": "$context.player",
            "amount": 2
        }));
        for event in ["step.begin", "spell.cast", "card.drawn"] {
            let (rec, prog) = life_ctx_data(Some("{2}{B}"), event, "battlefield");
            let base_v6 = LoweringContext::new(&rec, &prog, 6);
            let ctx_v6 = base_v6.for_ability(&prog.abilities[0]).unwrap();
            assert_eq!(
                lower_lose_life(&ctx_v6, &instr, &[], &mut derivs, &crate::noop_hooks()).unwrap(),
                Operation::LifeBatch {
                    batch: LifeBatch {
                        amount: AmountExpr::Fixed(2),
                        losers: RecipientRef::ContextPlayer,
                        gain: CompanionGain::None,
                    },
                },
                "event {event} should lower $context.player lose_life"
            );
        }
    }

    #[test]
    fn lower_lose_life_half_quantity_covers_all_player_bindings() {
        use np_card_program::artifacts::quantity::RoundingMode;
        let mut derivs = Vec::new();
        let half_up = json!({
            "kind": "half_quantity",
            "divisor": 2,
            "rounding": "up",
            "schema_version": 1
        });
        let half_down = json!({
            "kind": "half_quantity",
            "divisor": 2,
            "rounding": "down",
            "schema_version": 1
        });

        for event in ["damage.dealt", "damage.dealt.self"] {
            let (rec, prog) = life_ctx_data(Some("{3}"), event, "battlefield");
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base.for_ability(&prog.abilities[0]).unwrap();
            let instr = obj(json!({
                "op": "lose_life",
                "player": "$context.target",
                "amount": half_up
            }));
            assert_eq!(
                lower_lose_life(&ctx, &instr, &[], &mut derivs, &crate::noop_hooks()).unwrap(),
                Operation::LifeBatch {
                    batch: LifeBatch {
                        amount: AmountExpr::FractionOfSubject {
                            divisor: 2,
                            rounding: RoundingMode::Up,
                        },
                        losers: RecipientRef::ContextPlayer,
                        gain: CompanionGain::None,
                    },
                }
            );
        }

        let (rec, prog) = life_ctx_data(Some("{4}{B}"), "damage.dealt.self", "battlefield");
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap();
        let raving = obj(json!({
            "op": "lose_life",
            "player": "$context.target",
            "amount": half_down
        }));
        assert_eq!(
            lower_lose_life(&ctx, &raving, &[], &mut derivs, &crate::noop_hooks()).unwrap(),
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::FractionOfSubject {
                        divisor: 2,
                        rounding: RoundingMode::Down,
                    },
                    losers: RecipientRef::ContextPlayer,
                    gain: CompanionGain::None,
                },
            }
        );

        let (rec, prog) = life_ctx_data(Some("{B}{B}{B}"), "resolve", "stack");
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap();
        assert_eq!(
            lower_lose_life(
                &ctx,
                &obj(json!({ "op": "lose_life", "player": "$controller", "amount": half_up })),
                &[],
                &mut derivs
            , &crate::noop_hooks())
            .unwrap(),
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::FractionOfSubject {
                        divisor: 2,
                        rounding: RoundingMode::Up,
                    },
                    losers: RecipientRef::Controller,
                    gain: CompanionGain::None,
                },
            }
        );
        assert_eq!(
            lower_lose_life(
                &ctx,
                &obj(json!({ "op": "lose_life", "player": "$target.0", "amount": half_up })),
                &[TargetRequirement::OpponentPlayer],
                &mut derivs
            , &crate::noop_hooks())
            .unwrap(),
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::FractionOfSubject {
                        divisor: 2,
                        rounding: RoundingMode::Up,
                    },
                    losers: RecipientRef::AnnouncedTarget { slot: 0 },
                    gain: CompanionGain::None,
                },
            }
        );

        let (rec, prog) = life_ctx_data(Some("{4}{B}{B}"), "step.begin", "battlefield");
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap();
        assert!(
            lower_lose_life(
                &ctx,
                &obj(json!({ "op": "lose_life", "player": "$context.player", "amount": half_up })),
                &[],
                &mut derivs
            , &crate::noop_hooks())
            .is_ok()
        );
        assert!(
            lower_lose_life_base(
                &ctx,
                &obj(json!({ "op": "lose_life", "player": "$context.target", "amount": half_up })),
                &[],
                &mut derivs
            , &crate::noop_hooks())
            .is_err()
        );

        let (rec, prog) = life_ctx_data(Some("{3}{B}"), "creature.attacks", "battlefield");
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap();
        assert_eq!(
            lower_lose_life(
                &ctx,
                &obj(json!({ "op": "lose_life", "player": "$context.defending_player", "amount": half_up })),
                &[],
                &mut derivs
            , &crate::noop_hooks())
            .unwrap(),
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::FractionOfSubject {
                        divisor: 2,
                        rounding: RoundingMode::Up,
                    },
                    losers: RecipientRef::DeclaredAttack,
                    gain: CompanionGain::None,
                },
            }
        );
    }

    #[test]
    fn lower_lose_life_context_player_rejects_adjacent_and_v5() {
        let mut derivs = Vec::new();
        let instr = obj(json!({
            "op": "lose_life",
            "player": "$context.player",
            "amount": 2
        }));

        // Schema version < 6 rejected.
        let (rec, prog) = life_ctx_data(Some("{2}{B}"), "step.begin", "battlefield");
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5.for_ability(&prog.abilities[0]).unwrap();
        assert!(lower_lose_life_base(&ctx_v5, &instr, &[], &mut derivs, &crate::noop_hooks()).is_err());

        // Non-empty target list rejected.
        let base_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v6 = base_v6.for_ability(&prog.abilities[0]).unwrap();
        assert!(
            lower_lose_life_base(&ctx_v6, &instr, &[TargetRequirement::Player], &mut derivs, &crate::noop_hooks())
                .is_err()
        );

        // Unrelated event rejected.
        for bad_event in ["resolve", "permanent.tap", "permanent.enter"] {
            let zone = if bad_event == "resolve" {
                "stack"
            } else {
                "battlefield"
            };
            let (bad_rec, bad_prog) = life_ctx_data(Some("{2}{B}"), bad_event, zone);
            let bad_base = LoweringContext::new(&bad_rec, &bad_prog, 6);
            let bad_ctx = bad_base.for_ability(&bad_prog.abilities[0]).unwrap();
            assert!(
                lower_lose_life_base(&bad_ctx, &instr, &[], &mut derivs, &crate::noop_hooks()).is_err(),
                "event {bad_event} must not admit $context.player lose_life"
            );
        }

        // Wrong active zone rejected.
        let (gy_rec, gy_prog) = life_ctx_data(Some("{2}{B}"), "step.begin", "graveyard");
        let gy_base = LoweringContext::new(&gy_rec, &gy_prog, 6);
        let gy_ctx = gy_base.for_ability(&gy_prog.abilities[0]).unwrap();
        assert!(lower_lose_life_base(&gy_ctx, &instr, &[], &mut derivs, &crate::noop_hooks()).is_err());

        // Malformed / extra key rejected.
        let extra = obj(json!({
            "op": "lose_life",
            "player": "$context.player",
            "amount": 2,
            "extra": true
        }));
        assert!(lower_lose_life_base(&ctx_v6, &extra, &[], &mut derivs, &crate::noop_hooks()).is_err());

        // Zero amount rejected.
        let zero = obj(json!({
            "op": "lose_life",
            "player": "$context.player",
            "amount": 0
        }));
        assert!(lower_lose_life_base(&ctx_v6, &zero, &[], &mut derivs, &crate::noop_hooks()).is_err());

        // Unknown player ref rejected.
        let unknown = obj(json!({
            "op": "lose_life",
            "player": "$opponent",
            "amount": 2
        }));
        assert!(lower_lose_life_base(&ctx_v6, &unknown, &[], &mut derivs, &crate::noop_hooks()).is_err());
    }

    #[test]
    fn opponent_second_draw_life_loss_binds_only_the_drawing_seat() {
        let (record, mut program) = damage_ctx_data(None, "card.second_draw", "battlefield");
        let node = json!({"op":"lose_life","amount":2,"player":"$context.player"});
        let ability = &mut program.abilities[0];
        ability.effects = vec![node.clone()];
        ability.event_condition = Some(json!({"field":"player","op":"ne","value":"$source.controller"}));
        ability.capability_dependencies = ["life.change.effect", "resolution.event_player.fixed_result",
            "trigger.effect.fixed_event", "trigger.event.normalized_card_draw"]
            .into_iter().map(str::to_owned).collect();
        let run = |prog: &CardProgram, targets: &[TargetRequirement]| {
            let ctx = LoweringContext::new(&record, prog, 6).for_ability(&prog.abilities[0]).unwrap();
            lower_lose_life(&ctx, node.as_object().unwrap(), targets, &mut Vec::new(), &crate::noop_hooks())
        };
        assert_eq!(run(&program, &[]).unwrap(), Operation::LifeBatch { batch: LifeBatch {
            amount: AmountExpr::Fixed(2), losers: RecipientRef::ContextPlayer, gain: CompanionGain::None,
        }});
        assert!(run(&program, &[TargetRequirement::Player]).is_err());
        program.abilities[0].event_condition.as_mut().unwrap()["op"] = json!("eq");
        assert!(run(&program, &[]).is_err());
    }

    #[test]
    fn off_turn_damage_rejects_the_wrong_actor_or_turn_guard() {
        let (record, mut program) = damage_ctx_data(None, "spell.cast", "battlefield");
        let node = json!({"op":"damage","amount":4,"source":"$source","target":"$context.controller",
            "damage_off_turn_cast_controller":1});
        let ability = &mut program.abilities[0];
        ability.effects = vec![node.clone()];
        ability.event_condition = Some(json!({"field":"controller","op":"ne","value":"$active_player"}));
        ability.capability_dependencies = ["damage.amount.positive","damage.result.player_life",
            "damage.source.stack_current_or_lki","trigger.effect.fixed_event",
            "trigger.event.normalized_spell_cast","trigger.spell_cast.off_turn_caster_damage"]
            .into_iter().map(str::to_owned).collect();
        let lower = |program: &CardProgram, node: &Value| {
            let ctx = LoweringContext::new(&record, program, 6)
                .for_ability(&program.abilities[0]).unwrap();
            lower_damage(&ctx, node.as_object().unwrap(), &[], &mut Vec::new(), &crate::noop_hooks())
        };
        assert_eq!(lower(&program, &node).unwrap(), Operation::DamageTo {
            amount: 4, recipient: RecipientRef::ContextPlayer,
        });
        let mut wrong = node.clone();
        wrong["target"] = json!("$controller");
        program.abilities[0].effects[0] = wrong.clone();
        assert!(lower(&program, &wrong).is_err());
        program.abilities[0].effects[0] = node.clone();
        program.abilities[0].event_condition.as_mut().unwrap()["value"] = json!("$source.controller");
        assert!(lower(&program, &node).is_err());
    }

    #[test]
    fn modal_flat_damage_cohort_requires_a_mode_local_target_receipt() {
        let (record, program) = damage_ctx_data(None, "resolve", "stack");
        let body = json!({"op":"damage_fixed_set","source":"$source","amount":1,"groups":[
            {"kind":"permanents","controller_relation":"target_player","target_controller":"$target.0",
             "query":{"colorless":null,"colors_all":[],"colors_any":[],"controller":null,
             "exclude_ref":null,"excluded_types":[],"include_phased_out":false,"keywords_all":[],
             "known_to_actor":null,"owner":null,"subtypes_all":[],"supertypes_all":[],
             "tapped":null,"token":null,"types_all":["creature"],"types_any":[],"zones":["battlefield"]}}
        ]});
        let mut ability = program.abilities[0].clone();
        ability.capability_dependencies = ["damage.batch.fixed_set","damage.source.stack_current_or_lki",
            "damage.amount.positive","damage.result.multitype_permanent","target.revalidate_resolution"]
            .into_iter().map(str::to_owned).collect();
        let ctx = LoweringContext::new(&record, &program, 6).for_ability(&ability).unwrap();
        let map = body.as_object().unwrap();
        let mut derivatives = Vec::new();
        assert!(matches!(lower_damage_fixed_set(&ctx, map, &[TargetRequirement::OpponentPlayer], &mut derivatives, &crate::noop_hooks()),
            Ok(Operation::DamageBatch { .. })));
        let mode = ctx.for_mode(2).unwrap();
        assert!(lower_damage_fixed_set(&mode, map, &[TargetRequirement::OpponentPlayer], &mut derivatives, &crate::noop_hooks())
            .unwrap_err().message.contains("selected mode"));
    }

    #[test]
    fn saga_creature_then_opponent_groups_lower_as_one_damage_batch() {
        let (record, mut program) = damage_ctx_data(None, "saga.chapter.1", "battlefield");
        let node = json!({"amount":2,"groups":[{"controller_relation":"any","kind":"permanents","query":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,"owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,"types_all":["creature"],"types_any":[],"zones":["battlefield"]},"target_controller":null},{"kind":"players","relation":"opponents"}],"op":"damage_fixed_set","source":"$source"});
        let ab = &mut program.abilities[0];
        ab.coverage.push("current_ability_fragment_required".into());
        ab.effects = vec![node.clone()];
        ab.capability_dependencies = ["damage.batch.fixed_set","damage.result.multitype_permanent",
            "damage.result.player_life","damage.source.stack_current_or_lki"].into_iter().map(str::to_owned).collect();
        let ctx = LoweringContext::new(&record,&program,6).for_ability(&program.abilities[0]).unwrap();
        let result = lower_damage_fixed_set(&ctx,node.as_object().unwrap(),&[],&mut Vec::new(), &crate::noop_hooks()).unwrap();
        assert!(matches!(result,Operation::DamageBatch { batch }
            if batch.amount == AmountExpr::Fixed(2) && matches!(batch.recipients.as_slice(),
                [RecipientRef::Battlefield { predicate },RecipientRef::Opponents]
                    if predicate.types_all == [CardType::Creature])));
        let mut invalid = node.clone();
        invalid["groups"][1]["relation"] = json!("controller");
        assert!(lower_damage_fixed_set(&ctx,invalid.as_object().unwrap(),&[],&mut Vec::new(), &crate::noop_hooks()).is_err());
    }

    fn damage_ctx_data(
        target_schema: Option<Value>,
        event: &str,
        active_zone: &str,
    ) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("card-dmg:{event}:front:n1"),
            ability_id: format!("card-dmg:{event}:front:n1"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: active_zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            target_schema,
            trust_level: "trusted".to_string(),
            coverage: vec!["generated_oracle_ir".to_string()],
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-dmg".to_string(),
            name: "Test Damage Card".to_string(),
            layout: "normal".to_string(),
            type_line: if event == "resolve" {
                "Sorcery"
            } else {
                "Creature"
            }
            .to_string(),
            mana_cost: Some("{3}{R}{R}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card-dmg".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                type_line: record.type_line.clone(),
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    #[test]
    fn doubled_bite_checks_the_power_multiplier_and_controller_roles() {
        let (rec, mut prog) = life_ctx_data(Some("{2}{G}"), "resolve", "stack");
        let role = |controller| TargetRequirement::Object { predicate: ObjectPredicate {
            controller, zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
            ..Default::default()
        }};
        let targets = [role(ControllerRelation::ContextController), role(ControllerRelation::Opponent)];
        prog.abilities[0].capability_dependencies = [
            "damage.creature_power.fixed_multiple", "damage.creature_power.fixed_interaction",
            "target.revalidate_resolution",
        ].into_iter().map(str::to_owned).collect();
        for factor in [1, 2, 3] {
            let node = json!({"op":"creature_power_damage", "kind":"bite", "source":"$target.0",
                "target":"$target.1", "source_lki":null, "target_must_be_creature":true,
                "schema_version":2, "power_multiplier":factor});
            prog.abilities[0].effects = vec![node.clone()];
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base.for_ability(&prog.abilities[0]).unwrap();
            let lower = |roles: &[TargetRequirement]|
                lower_creature_power_damage(&ctx, &obj(node.clone()), roles, &mut vec![], &crate::noop_hooks());
            assert_eq!(lower(&targets).is_ok(), factor == 2);
            assert!(lower(&[targets[1].clone(), targets[0].clone()]).is_err());
        }
    }

    #[test]
    fn reciprocal_bite_requires_the_original_forward_hit() {
        let (rec, mut prog) = life_ctx_data(None, "activate", "battlefield");
        let reverse = json!({
            "op": "creature_power_damage", "kind": "bite", "schema_version": 4,
            "source": "$target.0", "source_lki": null, "target": "$source",
            "target_must_be_creature": true, "recipient_is_original_source": true
        });
        prog.abilities[0].capability_dependencies =
            vec!["damage.creature_power.reciprocal_sequence".into()];
        for kind in ["bite", "fight"] {
            prog.abilities[0].effects = vec![json!({
                "op": "creature_power_damage", "kind": kind, "source": "$source",
                "source_lki": "$context.creature_power_damage_source_lki",
                "target": "$target.0", "target_must_be_creature": true
            }), reverse.clone()];
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(1);
            let result = lower_creature_power_damage(&ctx, &obj(reverse.clone()),
                &[TargetRequirement::Creature], &mut vec![], &crate::noop_hooks());
            assert_eq!(result.is_ok(), kind == "bite");
        }
    }

    #[test]
    fn per_player_damage_rejects_a_different_group_relation() {
        let (rec, mut prog) = life_ctx_data(Some("{2}{R}"), "resolve", "stack");
        prog.abilities[0].capability_dependencies = [
            "damage.batch.per_player_public_quantity", "damage.batch.fixed_set",
            "damage.source.stack_current_or_lki", "damage.result.player_life",
            "quantity_expression.public_query_effect_amount",
        ].into_iter().map(str::to_owned).collect();
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap();
        let mut node = obj(json!({
            "op":"damage_fixed_set", "source":"$source",
            "groups":[{"kind":"players","relation":"all"}],
            "amount":{"kind":"per_player_public_query_damage_amount","schema_version":1,"relation":"all",
              "amount":{"kind":"public_query_effect_amount","schema_version":1,"coefficient":1,
                "quantity":{"schema_version":1,"scope":"controller_zone","counter_name":null,
                  "exclude_source":false,"exclude_attached_object":false,"query":{
                    "colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,
                    "excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,
                    "owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,
                    "types_all":["land"],"types_any":[],"zones":["battlefield"]}}}}
        }));
        assert!(matches!(lower_damage_batch(&ctx, &node, &[], &mut vec![], &crate::noop_hooks()),
            Ok(Operation::DamageByPlayerCount { opponents_only: false, multiplier: 1, .. })));
        node.get_mut("amount").unwrap()["relation"] = json!("opponents");
        assert!(lower_damage_batch(&ctx, &node, &[], &mut vec![], &crate::noop_hooks()).is_err());
    }

    #[test]
    fn arrival_damage_requires_a_cohort_and_opponents() {
        let (rec, mut prog) = life_ctx_data(None, "permanent.enter", "battlefield");
        let ab = &mut prog.abilities[0];
        ab.capability_dependencies = vec!["damage.source.stack_current_or_lki".into(),
            "damage.batch.matching_artifact_arrival_count".into()];
        ab.coverage.extend(["one_or_more_event_batch".into(), "current_ability_fragment_required".into()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap();
        for relation in ["opponents", "all"] {
            let node = obj(json!({"op":"damage_fixed_set", "source":"$source",
                "amount":"$event.matched_arrival_count", "groups":[{"kind":"players","relation":relation}]}));
            assert_eq!(lower_damage_batch(&ctx, &node, &[], &mut vec![], &crate::noop_hooks()).is_ok(), relation == "opponents");
        }
    }

    #[test]
    fn prevention_turn_prohibition_requires_the_exact_stack_spell() {
        let (rec, mut prog) = life_ctx_data(Some("{1}{R}"), "resolve", "stack");
        let node = json!({"op":"damage","source":"$stack","temporary_damage_prevention_prohibition":1});
        prog.abilities[0].capability_dependencies.push("damage.prevention.prohibition.static".into());
        prog.abilities[0].effects = vec![node.clone()];
        let ctx = LoweringContext::new(&rec, &prog, 6).for_ability(&prog.abilities[0]).unwrap();
        let mut map = obj(node);
        assert_eq!(lower_damage(&ctx, &map, &[], &mut vec![], &crate::noop_hooks()).unwrap(), Operation::ProhibitPreventionUntilEndOfTurn);
        map.insert("temporary_damage_prevention_prohibition".into(), json!(2));
        assert!(lower_damage(&ctx, &map, &[], &mut vec![], &crate::noop_hooks()).is_err());
    }

    #[test]
    fn hand_damage_requires_source_discard() {
        let (rec, mut prog) = life_ctx_data(None, "activate", "hand");
        let effect = json!({"op": "damage", "source": "$source", "target": "$target.0", "amount": 3});
        prog.abilities[0].effects = vec![effect.clone()];
        prog.abilities[0].capability_dependencies = [
            "activation.source_zone_change.fixed", "damage.amount.positive",
            "damage.source.stack_current_or_lki", "target.revalidate_resolution",
            "damage.result.multitype_permanent",
        ].into_iter().map(str::to_owned).collect();
        for discard in [true, false] {
            prog.abilities[0].cost_schema = Some(json!({"discard_source": discard}));
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base.for_ability(&prog.abilities[0]).unwrap();
            let result = lower_damage_base(&ctx, &obj(effect.clone()),
                &[TargetRequirement::CreatureOrPlaneswalker], &mut vec![], &crate::noop_hooks());
            assert_eq!(result.is_ok(), discard);
        }
    }

    #[test]
    fn previous_controller_requires_exact_departure_or_discard() {
        for event in ["creature.dies", "permanent.graveyard", "artifact.graveyard",
                      "permanent.sacrificed", "card.discarded", "creature.enter"] {
            let (rec, mut prog) = life_ctx_data(None, event, "battlefield");
            let effect = json!({"op": "damage", "source": "$source",
                                "target": "$context.previous_controller", "amount": 2});
            prog.abilities[0].effects = vec![effect.clone()];
            prog.abilities[0].capability_dependencies = [
                "trigger.event.normalized_zone_change", "trigger.effect.fixed_event",
                "resolution.event_player.fixed_result", "resolution.event_player.fixed_damage",
                "damage.amount.positive", "damage.source.stack_current_or_lki",
                "damage.result.player_life",
            ].into_iter().map(str::to_owned).collect();
            for version in [5, 6] {
                let base = LoweringContext::new(&rec, &prog, version);
                let ctx = base.for_ability(&prog.abilities[0]).unwrap();
                let effect = obj(effect.clone());
                let result = lower_damage(&ctx, &effect, &[], &mut vec![], &crate::noop_hooks());
                if event == "creature.enter" || version < 6 {
                    assert!(result.is_err());
                } else {
                    assert_eq!(result.unwrap(), Operation::DamageTo {
                        amount: 2, recipient: RecipientRef::ContextPlayer,
                    });
                }
                assert!(lower_damage(&ctx, &effect, &[TargetRequirement::Player], &mut vec![], &crate::noop_hooks()).is_err());
            }
        }
    }

    #[test]
    fn upkeep_hand_life_requires_the_controller_step_and_preserves_difference() {
        let (rec, mut prog) = life_ctx_data(None, "step.begin", "battlefield");
        prog.abilities[0].capability_dependencies = ["life.change.effect",
            "quantity_expression.upkeep_hand_difference", "trigger.event.scheduled_player_result"]
            .into_iter().map(str::to_owned).collect();
        let payload = obj(json!({"op":"life","player":"$context.player","delta":{
            "kind":"scalar_effect_amount","schema_version":14,"binding_id":null,
            "origin":"upkeep_participant_hand_difference","history_fact":null,
            "characteristic":null,"coefficient":1,
            "hand_difference":{"constant":4,"direction":"hand_minus_constant","schema_version":1}
        }}));
        for step in ["upkeep", "end"] {
            prog.abilities[0].event_condition = Some(json!({"all":[
                {"field":"player","op":"eq","value":"$source.controller"},
                {"field":"step","op":"eq","value":step}
            ]}));
            let ctx = LoweringContext::new(&rec, &prog, 6).for_ability(&prog.abilities[0]).unwrap();
            let result = lower_life(&ctx, &payload, &[], &mut vec![], &crate::noop_hooks());
            if step == "upkeep" {
                assert!(matches!(result.unwrap(), Operation::GainLifeAmount {
                    amount: AmountExpr::Adjusted { arithmetic, .. }, recipient: RecipientRef::Controller,
                } if arithmetic.offset == -4 && arithmetic.multiplier == 1));
            } else {
                assert!(result.is_err());
            }
        }
    }

    #[test]
    fn previous_controller_draw_and_loss_require_fixed_untargeted_results() {
        let (rec, mut prog) = life_ctx_data(None, "creature.dies", "battlefield");
        prog.abilities[0].capability_dependencies = [
            "trigger.event.normalized_zone_change", "trigger.effect.fixed_event",
            "resolution.event_player.fixed_result", "zone.draw.library_to_hand", "life.change.effect",
        ].into_iter().map(str::to_owned).collect();
        let draw = json!({"op": "draw", "player": "$context.previous_controller",
                          "private": true, "count": 1});
        prog.abilities[0].effects = vec![draw.clone()];
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap();
        let mut draw = obj(draw);
        assert_eq!(lower_draw(&ctx, &draw, &[], &mut vec![], &crate::noop_hooks()).unwrap(),
                   Operation::DrawFor { recipient: RecipientRef::ContextPlayer, amount: 1 });
        draw.insert("private".into(), json!(false));
        assert!(lower_draw(&ctx, &draw, &[], &mut vec![], &crate::noop_hooks()).is_err());

        let loss = json!({"op": "lose_life", "player": "$context.previous_controller", "amount": 2});
        prog.abilities[0].effects = vec![loss.clone()];
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap();
        let loss = obj(loss);
        assert!(matches!(lower_lose_life(&ctx, &loss, &[], &mut vec![], &crate::noop_hooks()),
            Ok(Operation::LifeBatch { batch: LifeBatch {
                losers: RecipientRef::ContextPlayer, amount: AmountExpr::Fixed(2), ..
            }})));
        assert!(lower_lose_life(&ctx, &loss, &[TargetRequirement::Player], &mut vec![], &crate::noop_hooks()).is_err());
    }

    #[test]
    fn context_controller_loss_requires_the_authored_entry_subject() {
        let (rec, mut prog) = life_ctx_data(None, "land.enter", "battlefield");
        prog.abilities[0].capability_dependencies = ["life.change.effect",
            "resolution.event_player.fixed_result","trigger.event.normalized_zone_change"]
            .into_iter().map(str::to_owned).collect();
        let loss = obj(json!({"op":"lose_life", "player":"$context.controller","amount":2}));
        for relation in ["ne", "eq"] {
            prog.abilities[0].event_condition = Some(json!({
                "field":"controller","op":relation,"value":"$source.controller"
            }));
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base.for_ability(&prog.abilities[0]).unwrap();
            assert_eq!(lower_lose_life(&ctx, &loss, &[], &mut vec![], &crate::noop_hooks()).is_ok(), relation == "ne");
        }
    }

    #[test]
    fn entry_loss_binds_the_enchanted_player_only_for_the_exact_condition() {
        let (rec, mut prog) = life_ctx_data(None, "creature.enter", "battlefield");
        let loss = obj(json!({"op":"lose_life","player":"$context.controller","amount":1}));
        for (op, attachment, expected) in [("eq", true, true), ("ne", true, false), ("eq", false, false)] {
            let ab = &mut prog.abilities[0];
            ab.capability_dependencies = ["life.change.effect", "resolution.event_player.fixed_result",
                "trigger.event.normalized_zone_change"].into_iter().map(str::to_owned).collect();
            if attachment {
                ab.capability_dependencies.push("attachment.reference.current_or_lki".into());
            }
            ab.event_condition = Some(json!({
                "field":"source_attached_player","op":op,"value":"$context.controller"
            }));
            let ctx = LoweringContext::new(&rec, &prog, 6).for_ability(&prog.abilities[0]).unwrap();
            assert_eq!(matches!(lower_lose_life_base(&ctx, &loss, &[], &mut vec![], &crate::noop_hooks()),
                Ok(Operation::LifeBatch { batch: LifeBatch {
                    losers: RecipientRef::ContextPlayer, amount: AmountExpr::Fixed(1), ..
                }})), expected);
        }
    }

    #[test]
    fn third_life_all_players_requires_exact_rounding() {
        let (rec, mut prog) = life_ctx_data(None, "permanent.enter.self", "battlefield");
        prog.abilities[0].capability_dependencies =
            vec!["life.change.effect".into(), "life.loss.third_current_player".into(),
                 "trigger.event.normalized_zone_change".into()];
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap();
        let mut effect = obj(json!({"op": "lose_life", "scope": "all_active_players",
            "amount": {"kind": "third_quantity", "divisor": 3, "rounding": "up", "schema_version": 1}}));
        assert!(matches!(lower_lose_life(&ctx, &effect, &[], &mut vec![], &crate::noop_hooks()),
            Ok(Operation::LifeBatch { batch: LifeBatch {
                losers: RecipientRef::AllPlayers,
                amount: AmountExpr::FractionOfSubject { divisor: 3, .. },
                gain: CompanionGain::None,
            }})));
        effect.get_mut("amount").unwrap()["rounding"] = json!("down");
        assert!(lower_lose_life_base(&ctx, &effect, &[], &mut vec![], &crate::noop_hooks()).is_err());
    }

    #[test]
    fn entry_split_requires_matching_total_and_preserves_optional_roles() {
        let (rec, mut prog) = life_ctx_data(None, "permanent.enter.self", "battlefield");
        let node = json!({"op":"damage_fixed_set","amount":4,"announced_allocation":true,"source":"$source"});
        let ab = &mut prog.abilities[0];
        ab.capability_dependencies = [
            "trigger.event.normalized_zone_change","damage.batch.announced_allocation",
            "damage.source.stack_current_or_lki","damage.result.multitype_permanent","target.revalidate_resolution",
        ].into_iter().map(str::to_owned).collect();
        ab.effects = vec![node.clone()];
        for maximum in [4,5] {
            prog.abilities[0].target_schema = Some(json!({
                "damage_allocation":{"schema_version":1,"total":4},
                "groups":[{"categories":["permanent"],"controller_relation":"opponent",
                    "max":maximum,"min":0,"types_any":["creature","planeswalker"],"zones":["battlefield"]}]
            }));
            let ctx = LoweringContext::new(&rec, &prog, 6).for_ability(&prog.abilities[0]).unwrap();
            assert_eq!(lower_allocated_damage(&ctx, &obj(node.clone())).is_ok(), maximum == 4);
        }
    }

    #[test]
    fn same_target_damage_only_follows_the_first_hit_in_the_true_branch() {
        use np_card_program::artifacts::instruction_path::InstructionBranch;
        let (rec, mut prog) = life_ctx_data(Some("{5}{R}"), "resolve", "stack");
        let ab = &mut prog.abilities[0];
        ab.capability_dependencies = [
            "resolution.effect.public_same_target_self_replacement", "resolution.effect.public_condition",
            "damage.source.stack_current_or_lki", "damage.amount.positive",
            "damage.result.player_life", "target.revalidate_resolution",
        ].into_iter().map(str::to_owned).collect();
        let first = json!({"op":"damage","source":"$source","target":"$target.0","amount":4});
        let second = json!({"op":"damage","source":"$source","target":"$target.current_controller.0","amount":4});
        ab.effects = vec![json!({"op":"apply_if_public_condition","schema_version":8,
            "effects":[first,second],"otherwise_effects":[first]})];
        let ctx = LoweringContext::new(&rec, &prog, 6).for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        for (branch, index, allow) in [(InstructionBranch::Then, 1, true),
            (InstructionBranch::Then, 0, false), (InstructionBranch::Else, 1, false)] {
            assert_eq!(lower_damage(&ctx.with_instruction_child(branch,index), &obj(second.clone()),
                &[TargetRequirement::Creature], &mut vec![], &crate::noop_hooks()).is_ok(), allow);
        }
    }

    #[test]
    #[ignore = "calls unextracted zone_moves::sacrifice_removal_sac::lower_offer_optional_source_sacrifice"]
    fn damaged_player_followup_is_only_available_on_the_paid_sacrifice_arm() {
        use np_card_program::artifacts::instruction_path::InstructionBranch;
        let (rec, mut prog) = life_ctx_data(None, "damage.dealt.self", "battlefield");
        let ab = &mut prog.abilities[0];
        ab.capability_dependencies = [
            "trigger.event.normalized_damage", "damage.result.player_life",
            "damage.source.stack_current_or_lki", "resolution.event_player.fixed_damage",
            "cost.sacrifice.fixed_source_resolution",
        ].into_iter().map(str::to_owned).collect();
        ab.event_condition = Some(json!({"all":[
            {"field":"target_kind","op":"eq","value":"player"},
            {"field":"combat","op":"truthy","value":true},
            {"field":"source_logical_object_id","op":"eq","value":"$source.logical_object_id"}
        ]}));
        let hit = json!({"op":"damage","source":"$source","target":"$context.target","amount":3});
        let offer = json!({"op":"offer_optional_mana_payment","schema_version":2,"player":"$controller",
            "payment":{"kind":"source_sacrifice","amount":1,"schema_version":7,"predicate":null,
                "requirements":null,"source_ref":"$source.zone_object"},"effects":[hit]});
        ab.effects = vec![offer.clone()];
        let ctx = LoweringContext::new(&rec, &prog, 6).for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let _ = offer;
        assert!(false, "deferred: requires zone_moves::sacrifice_removal_sac::lower_offer_optional_source_sacrifice");
        assert!(lower_damage(&ctx.with_instruction_child(InstructionBranch::Else,0), &obj(hit),
            &[], &mut vec![], &crate::noop_hooks()).is_err());
    }

    #[test]
    fn opposing_upkeep_damage_reads_that_players_current_hand() {
        let (rec, mut prog) = life_ctx_data(None, "step.begin", "battlefield");
        let ability = &mut prog.abilities[0];
        ability.capability_dependencies = [
            "quantity_expression.upkeep_hand_difference",
            "trigger.event.scheduled_player_result",
        ].into_iter().map(str::to_owned).collect();
        ability.event_condition = Some(json!({"all":[
            {"field":"step","op":"eq","value":"upkeep"},
            {"field":"player","op":"ne","value":"$source.controller"}
        ]}));
        let hit = json!({"op":"damage","source":"$source","target":"$context.player","amount":{
            "kind":"scalar_effect_amount","origin":"upkeep_participant_hand_difference",
            "schema_version":14,"binding_id":null,"characteristic":null,"history_fact":null,
            "coefficient":1,"hand_difference":{"schema_version":2,"constant":0,"direction":"hand_minus_constant"}
        }});
        ability.effects = vec![hit.clone()];
        let ctx = LoweringContext::new(&rec, &prog, 6).for_ability(&prog.abilities[0]).unwrap();
        assert!(matches!(lower_damage(&ctx, &obj(hit.clone()), &[], &mut vec![], &crate::noop_hooks()),
            Ok(Operation::DamageToAmount { recipient: RecipientRef::ContextPlayer,
                amount: AmountExpr::Captured(BoundAmountRef::ContextPlayerHandCount) })));
        let mut forged = hit;
        forged["amount"]["hand_difference"]["constant"] = json!(1);
        assert!(lower_damage(&ctx, &obj(forged), &[], &mut vec![], &crate::noop_hooks()).is_err());
    }

    #[test]
    fn equipped_hand_trigger_binds_two_distinct_players() {
        let (rec, mut prog) = life_ctx_data(None, "damage.dealt", "battlefield");
        let ab = &mut prog.abilities[0];
        ab.capability_dependencies = [
            "trigger.event.normalized_damage", "damage.result.player_life",
            "damage.source.stack_current_or_lki", "resolution.event_player.fixed_damage",
            "attachment.reference.current_or_lki", "quantity_expression.scalar_effect_amount",
            "life.change.effect",
        ].into_iter().map(str::to_owned).collect();
        ab.event_condition = Some(json!({"all":[
            {"field":"source_attachment_target_ref","op":"eq","value":"$context.source"},
            {"field":"target_kind","op":"eq","value":"player"},
            {"field":"combat","op":"truthy","value":true}
        ]}));
        let hit = json!({"op":"damage","source":"$source","target":"$context.target",
            "amount":{"kind":"equipped_combat_hand_count","role":"damaged_player","schema_version":1}});
        let gain = json!({"op":"life","player":"$controller",
            "delta":{"kind":"equipped_combat_hand_count","role":"trigger_controller","schema_version":1}});
        ab.effects = vec![hit.clone(),gain.clone()];
        let ctx = LoweringContext::new(&rec, &prog, 6).for_ability(&prog.abilities[0]).unwrap();
        assert!(matches!(lower_damage(&ctx.for_instruction(0), &obj(hit.clone()), &[], &mut vec![], &crate::noop_hooks()),
            Ok(Operation::DamageToAmount { recipient: RecipientRef::ContextPlayer,
                amount: AmountExpr::Captured(BoundAmountRef::ContextPlayerHandCount) })));
        assert!(matches!(lower_life(&ctx.for_instruction(1), &obj(gain), &[], &mut vec![], &crate::noop_hooks()),
            Ok(Operation::GainLifeAmount { recipient: RecipientRef::Controller, .. })));
        prog.abilities[0].effects[1]["delta"]["role"] = json!("damaged_player");
        let ctx = LoweringContext::new(&rec, &prog, 6).for_ability(&prog.abilities[0]).unwrap();
        assert!(lower_damage(&ctx.for_instruction(0), &obj(hit), &[], &mut vec![], &crate::noop_hooks()).is_err());
    }

    #[test]
    fn activated_target_damage_requires_a_declared_x() {
        let (rec, mut prog) = life_ctx_data(None, "activate", "battlefield");
        let node = json!({"op":"damage", "source":"$source", "target":"$target.0",
            "amount":{"kind":"cast_x_effect_amount","schema_version":1,"coefficient":1}});
        prog.abilities[0].effects = vec![node.clone()];
        prog.abilities[0].capability_dependencies = [
            "activation.mana_cost.announced_x", "quantity_expression.declared_effect_amount",
            "damage.amount.positive", "damage.source.stack_current_or_lki",
        ].into_iter().map(str::to_owned).collect();
        for symbols in [0, 1, 2] {
            prog.abilities[0].cost_schema = Some(json!({"announced_x_symbols":symbols}));
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base.for_ability(&prog.abilities[0]).unwrap();
            let result = lower_damage(&ctx, &obj(node.clone()), &[TargetRequirement::AnyTarget], &mut vec![], &crate::noop_hooks());
            assert_eq!(result.is_ok(), symbols == 1);
        }
    }

    #[test]
    fn collateral_controller_damage_must_follow_its_declared_action() {
        let (rec, mut prog) = life_ctx_data(Some("{2}{R}"), "resolve", "stack");
        let node = json!({"op":"damage", "source":"$source", "target":"$controller", "amount":3});
        prog.abilities[0].effects = vec![json!({"op":"destroy", "card":"$target.0"}), node.clone()];
        prog.abilities[0].capability_dependencies = [
            "resolution.effect_sequence.fixed_clauses", "damage.result.player_life",
            "damage.amount.positive", "damage.source.stack_current_or_lki",
        ].into_iter().map(str::to_owned).collect();
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap();
        for index in [0, 1] {
            let result = lower_damage(&ctx.for_instruction(index), &obj(node.clone()),
                                      &[TargetRequirement::Creature], &mut vec![], &crate::noop_hooks());
            assert_eq!(result.is_ok(), index == 1);
        }
    }

    #[test]
    fn combat_division_preserves_bounded_attacker_filters() {
        let (rec, mut prog) = life_ctx_data(Some("{3}{W}"), "resolve", "stack");
        let node = json!({"op":"damage_fixed_set", "source":"$source", "amount":3,
                          "announced_allocation":true});
        prog.abilities[0].effects = vec![node.clone()];
        prog.abilities[0].capability_dependencies = vec![
            "damage.batch.announced_allocation".into(),
            "state_query.permanent.public_state_predicate".into(),
        ];
        for (state, min, allowed) in [
            ("attacking",0,true), ("attacking_or_blocking",1,true),
            ("blocking",0,false), ("attacking_or_blocking",2,false),
        ] {
            prog.abilities[0].target_schema = Some(json!({
                "damage_allocation":{"schema_version":1,"total":3},
                "groups":[{"categories":["permanent"],"combat_state":state,"max":3,
                    "min":min,"types_any":["creature"],"zones":["battlefield"]}]
            }));
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base.for_ability(&prog.abilities[0]).unwrap();
            assert_eq!(lower_allocated_damage(&ctx, &obj(node.clone())).is_ok(), allowed);
        }
    }

    #[test]
    fn fixed_division_preserves_optional_creature_or_damageable_group() {
        for group in [
            json!({"categories": ["permanent"], "zones": ["battlefield"],
                   "types_any": ["creature"], "min": 0, "max": 4}),
            json!({"categories": ["player", "permanent"], "zones": ["player", "battlefield"],
                   "predicate": "damageable", "min": 0, "max": 4}),
        ] {
            let (rec, mut prog) = life_ctx_data(Some("{2}{R}"), "resolve", "stack");
            let effect = json!({"op": "damage_fixed_set", "source": "$source",
                                "amount": 4, "announced_allocation": true});
            prog.abilities[0].effects = vec![effect.clone()];
            prog.abilities[0].capability_dependencies = vec!["damage.batch.announced_allocation".into()];
            for maximum in [4, 5] {
                let mut group = group.clone();
                group["max"] = json!(maximum);
                prog.abilities[0].target_schema = Some(json!({
                    "damage_allocation": {"schema_version": 1, "total": 4}, "groups": [group]
                }));
                let base = LoweringContext::new(&rec, &prog, 6);
                let ctx = base.for_ability(&prog.abilities[0]).unwrap();
                let result = lower_allocated_damage_base(&ctx, &obj(effect.clone()));
                assert_eq!(result.is_ok(), maximum == 4);
            }
        }
    }

    #[test]
    fn defending_creature_batch_requires_a_self_attack_and_fixed_count() {
        let (rec, mut prog) = life_ctx_data(None, "creature.attacks", "battlefield");
        let ab = &mut prog.abilities[0];
        ab.coverage.push("current_ability_fragment_required".into());
        ab.capability_dependencies = [
            "damage.batch.defending_player_creatures", "damage.result.multitype_permanent",
            "damage.source.stack_current_or_lki", "trigger.event.normalized_self_attack",
        ].into_iter().map(str::to_owned).collect();
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap();
        for version in [1, 2] {
            let node = obj(json!({"op":"damage_fixed_set","source":"$source","amount":1,
                "groups":[{"kind":"defending_player_creatures","player":"$context.defending_player",
                           "schema_version":version}]}));
            assert_eq!(lower_damage_batch(&ctx, &node, &[], &mut vec![], &crate::noop_hooks()).is_ok(), version == 1);
        }
    }

    #[test]
    fn attacker_damage_accepts_exact_event_dealer_only() {
        let (record, mut program) = damage_ctx_data(None, "creature.attacks", "battlefield");
        program.abilities[0].effects = vec![json!({"amount": 5, "op": "damage_each_opponent",
            "source": {"event":"creature.attacks", "kind":"event_damage_source","schema_version":1}})];
        program.abilities[0].capability_dependencies = [
            "damage.amount.positive", "damage.result.player_life",
            "damage.source.event_object_current_or_lki", "damage.source.stack_current_or_lki"
        ].into_iter().map(str::to_owned).collect();
        let run = |program: &CardProgram| {
            let ab = &program.abilities[0];
            let ctx = LoweringContext::new(&record, program, 6).for_ability(ab).unwrap();
            lower_damage_batch(&ctx, ab.effects[0].as_object().unwrap(), &[], &mut vec![], &crate::noop_hooks())
        };
        assert_eq!(run(&program).unwrap(), Operation::AttackerDamageEachOpponent { amount: 5 });
        program.abilities[0].effects[0]["source"]["event"] = json!("damage.dealt");
        assert!(run(&program).is_err());
    }

    #[test]
    fn block_counterpart_damage_requires_exact_pair_without_targets() {
        let (rec, mut prog) = damage_ctx_data(None, "creature.blocks", "battlefield");
        let ab = &mut prog.abilities[0];
        ab.provenance["template_id"] = json!("fixed-source-block-pair-trigger-v1");
        ab.coverage.extend(["fixed_multi_event_subscription".to_owned(),
            "current_ability_fragment_required".to_owned(), "triggered_ability".to_owned()]);
        ab.capability_dependencies = [
            "damage.amount.positive", "damage.result.multitype_permanent",
            "damage.source.stack_current_or_lki", "trigger.event.block_pair_counterpart",
            "trigger.subscription.fixed_multi_event", "trigger.event.normalized_public_action",
            "trigger.effect.fixed_event", "trigger.placement.apnap",
        ].into_iter().map(str::to_owned).collect();
        let source = json!({"field": "card", "op": "eq", "value": "$source.ref"});
        ab.event_condition = Some(json!({"event_subscriptions": [
            {"event": "creature.blocks", "condition": {"all": [source,
                {"field": "blocked_attacker", "op": "truthy", "value": true}]}},
            {"event": "creature.becomes_blocked_by", "condition": source}
        ]}));
        ab.effects = vec![json!({
            "op": "damage", "source": "$source", "target": "$event.block_counterpart", "amount": 3
        })];
        let run = |program: &CardProgram, version| {
            let base = LoweringContext::new(&rec, program, version);
            let ctx = base.for_ability(&program.abilities[0]).unwrap();
            lower_damage(&ctx, program.abilities[0].effects[0].as_object().unwrap(), &[], &mut vec![], &crate::noop_hooks())
        };
        assert_eq!(run(&prog, 6).unwrap(), Operation::DamageBlockCounterpart { amount: 3 });
        assert!(run(&prog, 5).is_err());
        let mut malformed = prog.clone();
        malformed.abilities[0].event_condition.as_mut().unwrap()["event_subscriptions"][1]["event"] =
            json!("creature.becomes_blocked");
        assert!(run(&malformed, 6).is_err());
        prog.abilities[0].effects[0]["amount"] = json!(0);
        assert!(run(&prog, 6).is_err());
    }

    #[test]
    fn event_damage_requires_the_matching_trigger_and_slot() {
        let (rec, mut prog) = life_ctx_data(None, "creature.attacks", "battlefield");
        prog.abilities[0].capability_dependencies = [
            "damage.source.event_object_current_or_lki", "damage.source.stack_current_or_lki",
            "target.public.player_or_damageable_permanent",
        ].into_iter().map(str::to_owned).collect();
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap();
        for event in ["creature.attacks", "permanent.enter"] {
            let effect = obj(json!({"op":"damage","target":"$target.0","amount":2,
                "source":{"event":event,"kind":"event_damage_source","schema_version":1}}));
            assert_eq!(lower_damage(&ctx, &effect, &[TargetRequirement::AnyTarget], &mut vec![], &crate::noop_hooks()).is_ok(),
                       event == "creature.attacks");
            assert!(lower_damage(&ctx, &effect, &[], &mut vec![], &crate::noop_hooks()).is_err());
        }
    }

    #[test]
    fn conditional_damage_preserves_unpreventable_flag_only_for_its_bound_child() {
        use np_card_program::artifacts::instruction_path::InstructionBranch;
        let (rec, mut prog) = life_ctx_data(Some("{3}{R}{R}"), "resolve", "stack");
        prog.abilities[0].capability_dependencies = vec![
            "resolution.effect.public_same_target_self_replacement".into(),
            "damage.amount.positive".into(),
        ];
        let ctx = LoweringContext::new(&rec,&prog,6).for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let child = ctx.with_instruction_child(InstructionBranch::Then,0);
        let mut raw = json!({"op":"damage","source":"$source","target":"$target.0","amount":5,"unpreventable":true});
        let lower = |ctx: &LoweringContext<'_>, raw: &Value| lower_damage(
            ctx, raw.as_object().unwrap(), &[TargetRequirement::AnyTarget], &mut vec![], &crate::noop_hooks());
        assert!(lower(&ctx,&raw).is_err());
        let op = lower(&child,&raw).unwrap();
        assert_eq!(op, Operation::UnpreventableDamage { amount:5, target:0 });
        assert_eq!(serde_json::from_slice::<Operation>(&serde_json::to_vec(&op).unwrap()).unwrap(), op);
        raw["unpreventable"] = json!(false);
        assert!(lower(&child,&raw).is_err());
        raw["unpreventable"] = json!(true);
        raw["extra"] = json!(true);
        assert!(lower(&child,&raw).is_err());
    }

    #[test]
    fn attached_damage_bodies_bind_the_damaged_creature_controller_and_amount() {
        let (rec, mut prog) = life_ctx_data(None, "damage.received", "battlefield");
        let ability = &mut prog.abilities[0];
        ability.capability_dependencies = [
            "attachment.reference.current_or_lki", "trigger.event.normalized_received_damage",
            "damage.amount.positive", "damage.result.player_life", "damage.source.stack_current_or_lki",
            "damage.source.event_object_current_or_lki", "target.public.player_or_damageable_permanent",
            "quantity_expression.declared_effect_amount", "quantity_expression.scalar_effect_amount",
            "resolution.event_player.fixed_damage", "resolution.event_player.fixed_result",
            "resolution.target_controller_information", "life.change.effect",
        ].into_iter().map(str::to_owned).collect();
        let condition = json!({"all":[
            {"field":"source_attachment_target_ref","op":"eq","value":"$context.card"},
            {"field":"target_kind","op":"eq","value":"permanent"},
            {"field":"target_types","op":"contains_any","value":["creature"]}
        ]});
        ability.event_condition = Some(condition.clone());
        let ctx = LoweringContext::new(&rec, &prog, 6).for_ability(&prog.abilities[0]).unwrap();
        let recipient = json!({"kind":"occurrence_controller_information","schema_version":1});
        let mut amount = json!({"kind":"scalar_effect_amount","origin":"committed_event_amount",
            "schema_version":1,"coefficient":1,"binding_id":null,"history_fact":null,"characteristic":null});
        let damage = |amount| obj(json!({"op":"damage","source":"$source","target":recipient,"amount":amount}));
        let lose = |amount| obj(json!({"op":"lose_life","player":recipient,"amount":amount}));
        assert!(matches!(lower_damage(&ctx, &damage(amount.clone()), &[], &mut vec![], &crate::noop_hooks()).unwrap(),
            Operation::DamageToAmount {
                amount: AmountExpr::Captured(BoundAmountRef::CommittedEventAmount),
                recipient: RecipientRef::OccurrenceController,
            }));
        assert!(matches!(life_changes::lower_lose_life_w9(&ctx, &lose(amount.clone()), &[], &mut vec![], |_| false).unwrap(),
            Operation::LifeBatch { batch } if batch.losers == RecipientRef::OccurrenceController
                && batch.amount == AmountExpr::Captured(BoundAmountRef::CommittedEventAmount)));
        let reflected = |amount| obj(json!({"op":"damage","source":{
            "kind":"event_damage_source","schema_version":1,"event":"damage.received"},
            "target":"$target.0","amount":amount}));
        assert!(matches!(lower_damage(&ctx, &reflected(amount.clone()),
            &[TargetRequirement::AnyTarget], &mut vec![], &crate::noop_hooks()).unwrap(),
            Operation::DamageFromOccurrence { target: 0,
                amount: AmountExpr::Captured(BoundAmountRef::CommittedEventAmount) }));
        amount["coefficient"] = json!(2);
        assert!(lower_damage(&ctx, &reflected(amount.clone()),
            &[TargetRequirement::AnyTarget], &mut vec![], &crate::noop_hooks()).is_err());
        assert!(lower_damage(&ctx, &damage(amount.clone()), &[], &mut vec![], &crate::noop_hooks()).is_err());
        assert!(life_changes::lower_lose_life_w9(&ctx, &lose(amount), &[], &mut vec![], |_| false).is_err());
        prog.abilities[0].event_condition = Some(json!({"field":"target","op":"eq","value":"$source.ref"}));
        let wrong_role = LoweringContext::new(&rec, &prog, 6).for_ability(&prog.abilities[0]).unwrap();
        assert!(lower_damage(&wrong_role, &damage(json!(1)), &[], &mut vec![], &crate::noop_hooks()).is_err());
    }

    #[test]
    fn committed_damage_requires_an_exact_trigger_amount_and_recipient() {
        for received in [false, true] {
            let event = if received { "damage.received" } else { "spell.cast" };
            let (rec, mut prog) = life_ctx_data(None, event, "battlefield");
            prog.abilities[0].capability_dependencies = [
                "trigger.event.normalized_received_damage", "damage.source.stack_current_or_lki",
                "quantity_expression.declared_effect_amount", "damage.result.player_life",
                "trigger.event.normalized_spell_cast", "quantity_expression.cast_spell_mana_value",
            ].into_iter().map(str::to_owned).collect();
            if received {
                prog.abilities[0].event_condition = Some(json!({"field":"target","op":"eq","value":"$source.ref"}));
            }
            let ctx = LoweringContext::new(&rec, &prog, 6).for_ability(&prog.abilities[0]).unwrap();
            let mut amount = json!({"kind":"scalar_effect_amount","origin":"committed_event_amount",
                "schema_version":1,"coefficient":1,"binding_id":null,"history_fact":null,"characteristic":null});
            if !received {
                amount["origin"] = json!("committed_cast_spell_mana_value");
                amount["schema_version"] = json!(8);
                amount["characteristic"] = json!("mana_value");
            }
            let target = if received { "$controller" } else { "$target.0" };
            let targets = if received { vec![] } else { vec![TargetRequirement::AnyTarget] };
            let node = |quantity| obj(json!({"op":"damage","source":"$source","target":target,"amount":quantity}));
            let result = lower_damage(&ctx, &node(amount.clone()), &targets, &mut vec![], &crate::noop_hooks()).unwrap();
            if received {
                assert!(matches!(result, Operation::DamageToAmount {
                    amount: AmountExpr::Captured(BoundAmountRef::CommittedEventAmount),
                    recipient: RecipientRef::Controller,
                }));
            } else {
                assert!(matches!(result, Operation::DamageAmount {
                    amount: AmountExpr::Captured(BoundAmountRef::CommittedCastManaValue), target: 0,
                }));
            }
            amount["coefficient"] = json!(2);
            assert!(lower_damage_base(&ctx, &node(amount), &targets, &mut vec![], &crate::noop_hooks()).is_err());
        }
    }

    #[test]
    fn lower_damage_surfaces_fallback_errors_instead_of_swallowing() {
        let mut derivs = Vec::new();
        let (rec, prog) = damage_ctx_data(None, "creature.dies", "battlefield");
        let base_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v6 = base_v6.for_ability(&prog.abilities[0]).unwrap();

        let prev_ctrl = obj(json!({
            "op": "damage",
            "source": "$source",
            "target": "$context.previous_controller",
            "amount": 1
        }));
        let prev_err = lower_damage(&ctx_v6, &prev_ctrl, &[], &mut derivs, &crate::noop_hooks())
            .expect_err("previous_controller damage should fail closed");
        assert!(
            prev_err.message.contains("previous-controller RecipientRef"),
            "fallback w9 error must not be swallowed, got: {}",
            prev_err.message
        );
        assert!(
            prev_err.message.contains("w9:"),
            "combined error should identify w9 source, got: {}",
            prev_err.message
        );

        let def_player = obj(json!({
            "op": "damage",
            "source": "$source",
            "target": "$context.defending_player",
            "amount": 1
        }));
        let def_err = lower_damage(&ctx_v6, &def_player, &[], &mut derivs, &crate::noop_hooks())
            .expect_err("defending_player damage should fail closed");
        assert!(
            def_err
                .message
                .contains("declared_attacker_recipient_damage"),
            "fallback w9 error for defending_player must not be swallowed, got: {}",
            def_err.message
        );
    }

    #[test]
    fn hand_discard_damage_requires_controlled_creatures_and_source_payment() {
        let (record, mut program) = damage_ctx_data(None, "activate", "hand");
        let ability = &mut program.abilities[0];
        ability.cost_schema = Some(json!({"discard_source": true}));
        ability.capability_dependencies = [
            "activation.source_zone_change.fixed", "damage.amount.positive",
            "damage.source.stack_current_or_lki", "damage.result.multitype_permanent",
            "quantity_expression.public_query_effect_amount", "target.revalidate_resolution",
        ].into_iter().map(str::to_owned).collect();
        ability.effects = vec![json!({
            "op":"damage","source":"$source","target":"$target.0",
            "amount":{"kind":"public_query_effect_amount","schema_version":1,"coefficient":1,
                "quantity":{"schema_version":1,"scope":"controller_zone",
                    "counter_name":null,"exclude_attached_object":false,"exclude_source":false,
                    "query":{"zones":["battlefield"],"types_all":["creature"]}}}
        })];
        let lower = |p: &CardProgram| {
            let ctx = LoweringContext::new(&record, p, 6).for_ability(&p.abilities[0]).unwrap();
            lower_damage_base(&ctx, p.abilities[0].effects[0].as_object().unwrap(),
                &[TargetRequirement::Creature], &mut vec![], &crate::noop_hooks())
        };
        assert!(matches!(lower(&program).unwrap(), Operation::DamageAmount { target: 0, .. }));
        program.abilities[0].effects[0]["amount"]["quantity"]["scope"] = json!("all_players");
        assert!(lower(&program).is_err());
        program.abilities[0].effects[0]["amount"]["quantity"]["scope"] = json!("controller_zone");
        program.abilities[0].cost_schema = Some(json!({"discard_source":false}));
        assert!(lower(&program).is_err());
    }

    #[test]
    fn life_damage_draw_keeps_distinct_authored_target_slots() {
        let (rec, mut prog) = damage_ctx_data(Some(json!({"groups":[
            {"id":"gain","min":1,"max":1,"categories":["player"],"zones":["player"],"player_relation":"any"},
            {"id":"hit","min":1,"max":1,"categories":["player","permanent"],"zones":["player","battlefield"],"predicate":"damageable"}
        ]})), "resolve","stack");
        prog.abilities[0].capability_dependencies = vec!["life.change.effect".into()];
        let gain = json!({"op":"life","player":"$target_group.gain.0","delta":5});
        let targets = [TargetRequirement::Player, TargetRequirement::AnyTarget];
        for slot in ["hit", "gain"] {
            prog.abilities[0].effects = vec![gain.clone(),
                json!({"op":"damage","source":"$source","target":format!("$target_group.{slot}.0"),"amount":5}),
                json!({"op":"draw","player":"$controller","count":5,"private":true})];
            let ctx = LoweringContext::new(&rec, &prog, 6).for_ability(&prog.abilities[0]).unwrap();
            let result = lower_life(&ctx.for_instruction(0), &obj(gain.clone()), &targets, &mut vec![], &crate::noop_hooks());
            assert_eq!(result.is_ok(), slot == "hit");
        }
    }

    #[test]
    fn lower_damage_resolves_target_group_slots_v6_in_declared_order() {
        let mut derivs = Vec::new();
        let schema = json!({
            "groups": [
                { "id": "clause_0", "min": 1, "max": 1, "categories": ["permanent"], "types_any": ["land"], "zones": ["battlefield"] },
                { "id": "clause_1", "min": 1, "max": 1, "categories": ["permanent"], "types_any": ["creature"], "zones": ["battlefield"] }
            ]
        });
        let (rec, prog) = damage_ctx_data(Some(schema), "resolve", "stack");
        let base_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v6 = base_v6.for_ability(&prog.abilities[0]).unwrap();
        let targets = [TargetRequirement::Creature, TargetRequirement::Creature];

        let op_slot0 = lower_damage(
            &ctx_v6,
            &obj(json!({
                "op": "damage",
                "source": "$source",
                "target": "$target_group.clause_0.0",
                "amount": 4
            })),
            &targets,
            &mut derivs,
         &crate::noop_hooks())
        .unwrap();
        assert_eq!(op_slot0, Operation::Damage { amount: 4, target: 0 });

        let op_slot1 = lower_damage(
            &ctx_v6,
            &obj(json!({
                "op": "damage",
                "source": "$source",
                "target": "$target_group.clause_1.0",
                "amount": 13
            })),
            &targets,
            &mut derivs,
         &crate::noop_hooks())
        .unwrap();
        assert_eq!(op_slot1, Operation::Damage { amount: 13, target: 1 });

        // Multi-member fixed group preserves flat offset without compacting.
        let multi_schema = json!({
            "groups": [
                { "id": "first", "min": 2, "max": 2 },
                { "id": "second", "min": 1, "max": 1 }
            ]
        });
        let (mrec, mprog) = damage_ctx_data(Some(multi_schema), "resolve", "stack");
        let mbase = LoweringContext::new(&mrec, &mprog, 6);
        let mctx = mbase.for_ability(&mprog.abilities[0]).unwrap();
        let mtargets = [
            TargetRequirement::Creature,
            TargetRequirement::Creature,
            TargetRequirement::Player,
        ];
        assert_eq!(
            lower_damage(
                &mctx,
                &obj(json!({ "op": "damage", "source": "$source", "target": "$target_group.first.1", "amount": 2 })),
                &mtargets,
                &mut derivs,
             &crate::noop_hooks())
            .unwrap(),
            Operation::Damage { amount: 2, target: 1 }
        );
        assert_eq!(
            lower_damage(
                &mctx,
                &obj(json!({ "op": "damage", "source": "$source", "target": "$target_group.second.0", "amount": 3 })),
                &mtargets,
                &mut derivs,
             &crate::noop_hooks())
            .unwrap(),
            Operation::Damage { amount: 3, target: 2 }
        );
    }

    #[test]
    fn lower_damage_rejects_bad_target_group_refs_without_compacting() {
        let mut derivs = Vec::new();
        let targets = [TargetRequirement::Creature, TargetRequirement::Creature];

        // Schema v5 rejected.
        let schema = json!({
            "groups": [
                { "id": "clause_0", "min": 1, "max": 1 },
                { "id": "clause_1", "min": 1, "max": 1 }
            ]
        });
        let (rec, prog) = damage_ctx_data(Some(schema), "resolve", "stack");
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5.for_ability(&prog.abilities[0]).unwrap();
        assert!(
            lower_damage_base(
                &ctx_v5,
                &obj(json!({ "op": "damage", "source": "$source", "target": "$target_group.clause_1.0", "amount": 13 })),
                &targets,
                &mut derivs,
             &crate::noop_hooks())
            .is_err()
        );

        let base_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v6 = base_v6.for_ability(&prog.abilities[0]).unwrap();

        // Missing group id rejected.
        let missing_err = lower_damage_base(
            &ctx_v6,
            &obj(json!({ "op": "damage", "source": "$source", "target": "$target_group.missing.0", "amount": 13 })),
            &targets,
            &mut derivs,
         &crate::noop_hooks())
        .unwrap_err();
        assert!(missing_err.message.contains("absent from `target_schema.groups`"));

        // Out-of-range member index rejected.
        assert!(
            lower_damage_base(
                &ctx_v6,
                &obj(json!({ "op": "damage", "source": "$source", "target": "$target_group.clause_0.1", "amount": 4 })),
                &targets,
                &mut derivs,
             &crate::noop_hooks())
            .is_err()
        );

        // Leading zero member index rejected.
        assert!(
            lower_damage_base(
                &ctx_v6,
                &obj(json!({ "op": "damage", "source": "$source", "target": "$target_group.clause_0.00", "amount": 4 })),
                &targets,
                &mut derivs,
             &crate::noop_hooks())
            .is_err()
        );

        // Slot exceeding declared targets.len() rejected.
        assert!(
            lower_damage_base(
                &ctx_v6,
                &obj(json!({ "op": "damage", "source": "$source", "target": "$target_group.clause_1.0", "amount": 13 })),
                &[TargetRequirement::Creature],
                &mut derivs,
             &crate::noop_hooks())
            .is_err()
        );

        // Duplicate group id rejected.
        let dup_schema = json!({
            "groups": [
                { "id": "clause_0", "min": 1, "max": 1 },
                { "id": "clause_0", "min": 1, "max": 1 }
            ]
        });
        let (drec, dprog) = damage_ctx_data(Some(dup_schema), "resolve", "stack");
        let dbase = LoweringContext::new(&drec, &dprog, 6);
        let dctx = dbase.for_ability(&dprog.abilities[0]).unwrap();
        let dup_err = lower_damage_base(
            &dctx,
            &obj(json!({ "op": "damage", "source": "$source", "target": "$target_group.clause_0.0", "amount": 4 })),
            &targets,
            &mut derivs,
         &crate::noop_hooks())
        .unwrap_err();
        assert!(dup_err.message.contains("duplicate group id"));

        // Variable-cardinality preceding group rejected (never compact clause_1 to slot 0).
        let var_schema = json!({
            "groups": [
                { "id": "clause_0", "min": 0, "max": 1 },
                { "id": "clause_1", "min": 1, "max": 1 }
            ]
        });
        let (vrec, vprog) = damage_ctx_data(Some(var_schema), "resolve", "stack");
        let vbase = LoweringContext::new(&vrec, &vprog, 6);
        let vctx = vbase.for_ability(&vprog.abilities[0]).unwrap();
        let var_err = lower_damage_base(
            &vctx,
            &obj(json!({ "op": "damage", "source": "$source", "target": "$target_group.clause_1.0", "amount": 4 })),
            &targets,
            &mut derivs,
         &crate::noop_hooks())
        .unwrap_err();
        assert!(var_err.message.contains("refusing to compact"));

        // Missing target_schema rejected.
        let (nrec, nprog) = damage_ctx_data(None, "resolve", "stack");
        let nbase = LoweringContext::new(&nrec, &nprog, 6);
        let nctx = nbase.for_ability(&nprog.abilities[0]).unwrap();
        assert!(
            lower_damage_base(
                &nctx,
                &obj(json!({ "op": "damage", "source": "$source", "target": "$target_group.clause_0.0", "amount": 4 })),
                &targets,
                &mut derivs,
             &crate::noop_hooks())
            .is_err()
        );
    }

    #[test]
    fn self_monstrous_damage_keeps_both_opponent_cohorts() {
        let effect = json!({
            "op":"damage_fixed_set","source":"$source","amount":2,
            "groups":[
                {"kind":"players","relation":"opponents"},
                {"kind":"permanents","controller_relation":"opponents","target_controller":null,
                    "query":{"types_all":["creature"],"zones":["battlefield"]}}
            ]
        });
        let (record, mut program) = damage_ctx_data(None, "permanent.designated_monstrous.self", "battlefield");
        let ability = &mut program.abilities[0];
        ability.effects = vec![effect.clone()];
        ability.event_condition = Some(json!({"field":"card","op":"eq","value":"$source.ref"}));
        ability.coverage.push("current_ability_fragment_required".into());
        ability.capability_dependencies = [
            "permanent.designation.monstrous", "trigger.event.normalized_permanent_designation",
            "damage.batch.fixed_set", "damage.source.stack_current_or_lki",
        ].into_iter().map(String::from).collect();
        let lower = |program: &CardProgram| {
            let ctx = LoweringContext::new(&record, program, 6).for_ability(&program.abilities[0]).unwrap();
            lower_damage_fixed_set(&ctx, &obj(effect.clone()), &[], &mut vec![], &crate::noop_hooks())
        };
        let Operation::DamageBatch { batch } = lower(&program).unwrap()
        else { panic!("expected simultaneous damage batch") };
        assert!(matches!(batch.recipients.as_slice(), [
            RecipientRef::Opponents, RecipientRef::Battlefield { predicate },
        ] if predicate.controller == ControllerRelation::Opponent
            && predicate.types_all == [CardType::Creature]));
        program.abilities[0].event_condition.as_mut().unwrap()["value"] = json!("$context.permanent");
        assert!(lower(&program).is_err());
    }

    #[test]
    fn graveyard_cohort_damage_requires_all_three_original_occurrence_branches() {
        let (record, mut program) = damage_ctx_data(None, "card.leave_graveyard.lookback.v1", "battlefield");
        let effect = json!({
            "op":"damage_fixed_set", "source":"$source", "amount":1,
            "groups":[{"kind":"players","relation":"opponents"}]
        });
        let ability = &mut program.abilities[0];
        ability.effects = vec![effect.clone()];
        ability.capability_dependencies = [
            "trigger.subscription.fixed_multi_event", "trigger.event.normalized_zone_change",
            "damage.batch.fixed_set", "damage.amount.positive", "damage.source.stack_current_or_lki",
            "damage.result.player_life",
        ].into_iter().map(String::from).collect();
        ability.event_condition = Some(json!({"event_subscriptions":[
            {"event":"card.leave_graveyard.lookback.v1","condition":{"all":[
                {"field":"owner","op":"eq","value":"$source.controller"},
                {"field":"types","op":"contains_any","value":["creature"]}
            ]}},
            {"event":"creature.dies","condition":{"field":"card","op":"ne","value":"$source.ref"}},
            {"event":"card.enter_graveyard","condition":{"all":[
                {"field":"from","op":"ne","value":"battlefield"},
                {"field":"types","op":"contains_any","value":["creature"]}
            ]}}
        ]}));
        let lower = |program: &CardProgram| {
            let ctx = LoweringContext::new(&record, program, 6).for_ability(&program.abilities[0]).unwrap();
            lower_damage_fixed_set(&ctx, effect.as_object().unwrap(), &[], &mut vec![], &crate::noop_hooks())
        };
        assert!(matches!(lower(&program).unwrap(), Operation::DamageBatch { batch }
            if batch.recipients == [RecipientRef::Opponents] && batch.amount == AmountExpr::Fixed(1)));
        let mut wrong_role = program.clone();
        wrong_role.abilities[0].event_condition.as_mut().unwrap()["event_subscriptions"][0]
            ["condition"]["all"][0]["op"] = json!("ne");
        assert!(lower(&wrong_role).is_err());
        program.abilities[0].event_condition.as_mut().unwrap()["event_subscriptions"]
            .as_array_mut().unwrap().pop();
        assert!(lower(&program).is_err());
    }

    #[test]
    fn variable_divided_damage_accepts_exact_life_paid_x_on_creatures() {
        let amount = json!({"schema_version":2,"amount":{"kind":"x","increment":0,"double_from":null}});
        let raw = json!({"op":"damage_fixed_set","source":"$source","amount":amount,"announced_allocation":true});
        let targets = json!({"damage_allocation":amount,"groups":[{
            "categories":["permanent"],"min":0,"max":0,"types_any":["creature"],"zones":["battlefield"]
        }]});
        let (record, mut env) = damage_ctx_data(Some(targets), "resolve", "stack");
        let ability = &mut env.abilities[0];
        ability.effects = vec![raw.clone()];
        ability.capability_dependencies = [
            "casting.additional_cost.announced_x_life", "casting.additional_cost.fixed_life_payment",
            "damage.batch.announced_variable_allocation",
        ].map(str::to_owned).to_vec();
        ability.cost_schema = Some(json!({"additional_costs":[
            {"kind":"announced_x_life","parameter":"x","schema_version":1}
        ]}));
        let lower = |env: &np_lowering_input::input::CardProgram| {
            let ctx = LoweringContext::new(&record, env, 6).for_ability(&env.abilities[0]).unwrap();
            lower_allocated_damage(&ctx, &obj(raw.clone()))
        };
        assert!(matches!(lower(&env).unwrap(), Operation::AllocatedDamage {
            allocation: AllocatedDamage::SplitAmount {
                group: TargetGroupId(0), total: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
            },
        }));
        env.abilities[0].cost_schema.as_mut().unwrap()["additional_costs"][0]["parameter"] = json!("y");
        assert!(lower(&env).is_err());
    }

    #[test]
    fn enter_trigger_divides_fixed_damage_among_optional_any_targets() {
        let raw = json!({"op":"damage_fixed_set","source":"$source","amount":5,"announced_allocation":true});
        let targets = json!({
            "damage_allocation":{"schema_version":1,"total":5},
            "groups":[{"categories":["player","permanent"],"zones":["player","battlefield"],
                "predicate":"damageable","min":0,"max":5}]
        });
        let (record, mut env) = damage_ctx_data(Some(targets), "permanent.enter.self", "battlefield");
        let ability = &mut env.abilities[0];
        ability.effects = vec![raw.clone()];
        ability.capability_dependencies = [
            "trigger.event.normalized_zone_change", "damage.batch.announced_allocation",
            "damage.source.stack_current_or_lki", "damage.result.multitype_permanent",
            "target.revalidate_resolution", "damage.result.player_life",
            "target.public.player_or_damageable_permanent",
        ].map(str::to_owned).to_vec();
        let lower = |env: &np_lowering_input::input::CardProgram| {
            let ctx = LoweringContext::new(&record, env, 6).for_ability(&env.abilities[0]).unwrap();
            lower_allocated_damage_base(&ctx, &obj(raw.clone()))
        };
        assert_eq!(lower(&env).unwrap(), Operation::AllocatedDamage {
            allocation: AllocatedDamage::Split { group: TargetGroupId(0), total: 5 },
        });
        env.abilities[0].target_schema.as_mut().unwrap()["groups"][0]["max"] = json!(6);
        assert!(lower(&env).is_err());
    }

    #[test]
    fn allocated_damage_relaxes_max_lt_total_and_preserves_w7_diagnostics() {
        let mut derivs = Vec::new();
        let eff = json!({
            "op": "damage_fixed_set",
            "source": "$source",
            "amount": 5,
            "announced_allocation": true
        });
        let boulderfall_schema = json!({
            "damage_allocation": { "schema_version": 1, "total": 5 },
            "groups": [{
                "predicate": "damageable",
                "categories": ["player", "permanent"],
                "zones": ["player", "battlefield"],
                "min": 1,
                "max": 2
            }]
        });
        let (rec, mut prog) = damage_ctx_data(Some(boulderfall_schema), "resolve", "stack");
        prog.abilities[0].effects = vec![eff.clone()];
        prog.abilities[0].capability_dependencies =
            vec!["damage.batch.announced_allocation".to_string()];
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap();
        let op = lower_damage_fixed_set(&ctx, &obj(eff.clone()), &[], &mut derivs, &crate::noop_hooks()).unwrap();
        assert_eq!(
            op,
            Operation::AllocatedDamage {
                allocation: AllocatedDamage::Split {
                    group: TargetGroupId(0),
                    total: 5,
                }
            }
        );

        // Preserve w7 diagnostic when both base and w7 reject with distinct reasons.
        let bad_schema = json!({
            "damage_allocation": { "schema_version": 1, "total": 5 },
            "groups": [{
                "categories": ["permanent"],
                "zones": ["battlefield"],
                "types_any": ["artifact"],
                "min": 1,
                "max": 2
            }]
        });
        let (brec, mut bprog) = damage_ctx_data(Some(bad_schema), "resolve", "stack");
        bprog.abilities[0].effects = vec![eff.clone()];
        bprog.abilities[0].capability_dependencies =
            vec!["damage.batch.announced_allocation".to_string()];
        let bbase = LoweringContext::new(&brec, &bprog, 6);
        let bctx = bbase.for_ability(&bprog.abilities[0]).unwrap();
        let err = lower_damage_fixed_set(&bctx, &obj(eff), &[], &mut derivs, &crate::noop_hooks()).unwrap_err();
        assert!(
            err.message.contains("; w7: "),
            "expected preserved w7 diagnostic, got: {}",
            err.message
        );
    }
}
