//! Trigger lowering owner extracted from `np-lowering`.
//!
//! Completes extraction of `src/lowering/triggers/` by re-exporting all modules
//! from `np-lower-triggers-core` and `np-lower-triggers-combat` and owning
//! `events`, `steps_and_draw`, `reflexive`, `reflexive_reflexive_opt`,
//! `payments_reflexive_opt`, and the top-level `lower_trigger` dispatcher.
//!
//! Must not depend on `np-rules-native`, `null-priority-game-api`, or `pyo3`.

#![forbid(unsafe_code)]
#![recursion_limit = "256"]

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
pub use np_lower_triggers_core::cycling;
pub mod payments_reflexive_opt;
pub mod reflexive_reflexive_opt;

pub use np_lower_triggers_core::common;
pub use np_lower_triggers_core::graveyard_aura;
pub use np_lower_triggers_core::intervening;
pub use np_lower_triggers_core::predicates;
pub use np_lower_triggers_core::spell_cast;
pub use np_lower_triggers_core::cast_results;
pub use np_lower_triggers_core::tap_mana;
pub use np_lower_triggers_core::entry_and_zone;
pub use entry_and_zone::arrivals::arrival_is_library_self;
pub use np_lower_triggers_combat::combat;
pub mod events;
pub use np_lower_triggers_core::committed_tokens;
pub use np_lower_triggers_core::land_played;
pub mod steps_and_draw;
pub mod reflexive;
pub use np_lower_triggers_core::targeting;
pub use np_lower_triggers_core::tapped_arrival;

use np_card_program::artifacts::{AbilityKind, CardType, DamageSourceRelation, Keyword};
use np_card_program::artifacts::instruction::TopLibraryCast;
use np_card_program::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use np_card_program::artifacts::trigger::{SoulbondRole, TriggerEvent};
use np_game_types::object::Zone;
use serde_json::Value;
use np_lowering_input::context::{LoweringContext, LoweringError, LoweringResult};
use np_lowering_input::input::AbilityIR;

use self::combat::{lower_combat_trigger_extension, lower_legacy_life_or_damage};
use self::common::{condition_opt, conjuncts, controller_conjuncts, eligible_shell, has_modal_body, is_atom, is_self_spell_cast_envelope, json_exact_eq, non_null_opt, parse_live_limit, source_object_clause};
use self::entry_and_zone::{lower_entry_trigger_extension, lower_permanent_graveyard_self, lower_self_card_discarded, lower_self_enter_tapped_subscription, lower_soulbond_timing, lower_zone_subscription, w8_permanent_enter_is_lossless};
use self::events::{lower_v5_timing, lower_v6_event_subscription};
use self::predicates::{PredicateAccumulator, PredicateFields, lower_attack_predicate, lower_bare_attack_predicate, lower_spell_cast_predicate};
pub use self::spell_cast::{self_cast_land_search, self_kicked_cast_land_exile};
use self::spell_cast::{exact_keyword_spell_cast_handler, lower_keyword_spell_cast_trigger, lower_self_spell_cast, lower_spell_cast_observed};
pub use np_lower_triggers_combat::conditional_combat_growth;
use self::steps_and_draw::lower_step_or_draw_subscription;
use self::tap_mana::{check_untap_on_spell_cast, lower_mana_tap_production, lower_tap_subscription};

pub use np_lower_triggers_core::{
    COVERAGE_BATCH, COVERAGE_ENTRANT_ABSENCE, COVERAGE_FRAGMENT, COVERAGE_GRANTED,
    COVERAGE_INTERVENING, COVERAGE_MULTI_EVENT, COVERAGE_PUBLIC_STATE_INTERVENING,
};

/// Focused callbacks for the small set of trigger checks still owned by
/// `np-lowering` (or sibling crates outside `np-lower-triggers`' dependency list).
#[derive(Clone, Copy)]
pub struct TriggerHooks {
    pub is_departing_creature_token_result: fn(&LoweringContext<'_>, &AbilityIR) -> bool,
    pub has_source_death_power: fn(&AbilityIR) -> bool,
    pub lower_source_death_power_trigger:
        fn(&LoweringContext<'_>, &AbilityIR) -> LoweringResult<AbilityKind>,
    pub try_lower_die_token_trigger:
        fn(&LoweringContext<'_>, &AbilityIR) -> LoweringResult<Option<AbilityKind>>,
    pub lower_first_draw_reveal_trigger:
        fn(&LoweringContext<'_>, &AbilityIR) -> LoweringResult<AbilityKind>,
    pub haunt_pair_count: fn(&LoweringContext<'_>, &AbilityIR) -> usize,
    pub is_enlist_event: fn(&str) -> bool,
    pub lower_enlist_trigger:
        fn(&LoweringContext<'_>, &AbilityIR) -> LoweringResult<AbilityKind>,
    pub top_library_cast_plan: fn(&AbilityIR) -> Option<TopLibraryCast>,
    pub damaged_death_reanimation: fn(u16, &AbilityIR) -> LoweringResult<bool>,
    pub is_turned_face_up_creature_growth: fn(&AbilityIR) -> bool,
    pub optional_main_phase_land_mana: fn(&AbilityIR) -> bool,
    pub matches_tapped_creature_end_step: fn(&AbilityIR) -> bool,
}

#[cfg(test)]
pub(crate) fn noop_hooks() -> TriggerHooks {
    TriggerHooks {
        is_departing_creature_token_result: |_, _| false,
        has_source_death_power: |_| false,
        lower_source_death_power_trigger: |_, _| {
            Err(LoweringError::native("noop death power hook"))
        },
        try_lower_die_token_trigger: |_, _| Ok(None),
        lower_first_draw_reveal_trigger: |_, _| {
            Err(LoweringError::native("noop first draw reveal hook"))
        },
        haunt_pair_count: |_, _| 0,
        is_enlist_event: |_| false,
        lower_enlist_trigger: |_, _| Err(LoweringError::native("noop enlist hook")),
        top_library_cast_plan: |_| None,
        damaged_death_reanimation: |_, _| Ok(false),
        is_turned_face_up_creature_growth: |_| false,
        optional_main_phase_land_mana: |_| false,
        matches_tapped_creature_end_step: |_| false,
    }
}

/// Lower a trusted trigger (or tap/mana-rider subscription) envelope into an
/// `AbilityKind`, returning `Ok(None)` when the ability does not match any
/// recognized trigger shape and `Err(_)` for fail-closed malformed envelopes.
pub fn lower_trigger(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    hooks: &TriggerHooks,
) -> LoweringResult<Option<AbilityKind>> {
    let schema_version = ctx.schema_version;
    if let Some(kind) = steps_and_draw::lower_off_turn_draw_result(schema_version, ability)? {
        return Ok(Some(kind));
    }
    if let Some(kind) = committed_tokens::lower(schema_version, ability)? {
        return Ok(Some(kind));
    }
    if schema_version >= 6 && entry_and_zone::death::is_flying_death_mana_return(ability) {
        return Ok(Some(AbilityKind::Triggered { event: TriggerEvent::DiesObserverFiltered {
            source: np_card_program::event_spec::SourceRoster::Battlefield,
            filter: np_card_program::event_spec::death_observers::self_or_controlled_flying(),
            intervening: None,
        } }));
    }

    if (hooks.is_departing_creature_token_result)(ctx, ability) {
        use np_card_program::artifacts::{CardType, ControllerRelation, ObjectPredicate};
        use np_card_program::event_spec::{SourceRoster, SubjectRelation, Timing, ZoneTiming};
        use np_game_types::object::Zone;
        return common::build_subscription(SourceRoster::Battlefield, Timing::Zone {
            transition: ZoneTiming::Leave, subject: SubjectRelation::Any,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                types_any: vec![CardType::Creature], ..ObjectPredicate::default()
            },
            token: Some(true), mana_value_at_most: None, equipped: None,
        }, false, None, None).map(Some);
    }
    if let Some((kind, _)) = entry_and_zone::counters::event_counter_quantity(schema_version, ability) {
        return Ok(Some(kind));
    }
    if let Some((timing, _)) = entry_and_zone::counters::optional_event_result(schema_version, ability) {
        use np_card_program::event_spec::{SourceRoster, UsageLimit};
        return common::build_subscription(
            SourceRoster::Battlefield, timing, false,
            Some(UsageLimit::OncePerTurnOptionalResult), None,
        ).map(Some);
    }
    if (hooks.has_source_death_power)(ability) {
        return (hooks.lower_source_death_power_trigger)(ctx, ability).map(Some);
    }
    if let Some(kind) = (hooks.try_lower_die_token_trigger)(ctx, ability)? {
        return Ok(Some(kind));
    }
    if ability.event == "card.draw.revealed_by_source" {
        return (hooks.lower_first_draw_reveal_trigger)(ctx, ability).map(Some);
    }
    if let Some(kind) = entry_and_zone::counters::lower_self_entry_counter_adjustment(ctx, ability)? {
        return Ok(Some(kind));
    }
    if let Some(kind) = steps_and_draw::lower_opponent_extra_draw_counter(schema_version,ability)? {
        return Ok(Some(kind));
    }
    if let Some(kind) = combat::damage::lower_self_combat_return(schema_version, ability)? {
        return Ok(Some(kind));
    }
    if let Some(kind) = combat::player_hit_results::lower_player_hit_result(ctx,ability) {
        return Ok(Some(kind));
    }
    if let Some(kind) = tapped_arrival::lower(ctx, ability)? {
        return Ok(Some(kind));
    }
    entry_and_zone::require_named_transform_producer(schema_version, ctx.program, ability)?;
    if let Some(kind) = combat::legacy_attack_results::lower_trigger(schema_version, ability)? {
        return Ok(Some(kind));
    }
    if matches!(ability.event.as_str(), "token.created" | "tokens.created") {
        return entry_and_zone::token_creation::lower(schema_version, ability);
    }
    if matches!(ability.event.as_str(), "permanent.designated_renowned" | "permanent.designated_renowned.self") {
        return entry_and_zone::renown::lower(schema_version, ability);
    }

    // Explicit fail-closed diagnostics for trigger events without a dedicated
    // Timing / TriggerEvent variant in the native runtime.
    if ability.event == "ability.nonmana.activated" {
        return lower_permanent_activation(schema_version, ability).map(Some);
    }
    if ability.event == "permanent.graveyard" && ability.active_zone == "exile"
        && ability.has_coverage("identity_pinned_exiled_haunt_link")
    {
        if schema_version < 6
            || condition_opt(ability) != Some(&serde_json::json!({
                "field":"haunted_permanent_departure", "op":"eq", "value":true
            }))
            || non_null_opt(&ability.trigger_limit).is_some()
            || !ability.has_capability("trigger.event.normalized_zone_change")
            || (hooks.haunt_pair_count)(ctx, ability) != 1
        {
            return Err(LoweringError::native("haunt requires the exact linked death occurrence"));
        }
        return Ok(Some(AbilityKind::Triggered { event: TriggerEvent::HauntedPermanentDied }));
    }
    if ability.event == "permanent.graveyard.self" {
        return lower_permanent_graveyard_self(schema_version, ability).map(Some);
    }
    if let Some(chapter_raw) = ability.event.strip_prefix("saga.chapter.") {
        let type_line = ctx
            .face
            .map(|face| face.type_line.as_str())
            .filter(|line| !line.trim().is_empty())
            .unwrap_or(ctx.record.type_line.as_str());
        let (_, types, subtypes) = np_lowering_input::input::parse_type_line(type_line);
        let is_saga =
            types.iter().any(|ty| ty == "enchantment") && subtypes.iter().any(|sub| sub == "saga");
        return np_lower_layouts::saga::lower_saga_chapter(schema_version, chapter_raw, ability, is_saga)
            .map(Some);
    }
    if matches!(
        ability.event.as_str(),
        "permanent.exiled" | "permanent.exiled.self"
    ) {
        return Err(LoweringError::native(format!(
            "{} trigger requires a ZoneTiming::Exiled destination variant on Timing::Zone",
            ability.event
        )));
    }
    if matches!(ability.event.as_str(), "card.cycled" | "card.cycled.self") {
        if let Some(kind) = cycling::lower_cycling_trigger(schema_version, ability)? {
            return Ok(Some(kind));
        }
    }
    if ability.event == "card.discarded.self" {
        return lower_self_card_discarded(schema_version, ability).map(Some);
    }
    if ability.event == "permanent.mutated.self" {
        return entry_and_zone::mutate::lower_self_mutated(ctx, ability);
    }
    if matches!(ability.event.as_str(),
        np_lower_layouts::layouts_extra::EVENT_ROOM_DOOR_UNLOCKED
        | np_lower_layouts::layouts_extra::EVENT_ROOM_FULLY_UNLOCKED)
    {
        return np_lower_layouts::layouts_extra::lower_room_unlock_trigger(ctx, ability);
    }
    if ability.event == np_lower_layouts::layouts_extra::EVENT_CLASS_LEVEL_CHANGED_SELF {
        return np_lower_layouts::layouts_extra::lower_class_level_change_trigger(ctx, ability);
    }
    if ability.event == "dungeon.completed" {
        return events::lower_dungeon_completion(schema_version, ability);
    }
    if ability.event == "permanent.designated_monstrous.self" {
        return lower_self_became_monstrous(schema_version, ability).map(Some);
    }
    if (hooks.is_enlist_event)(&ability.event) {
        return (hooks.lower_enlist_trigger)(ctx, ability).map(Some);
    }
    if ability.event == "permanent.exerted" {
        return lower_permanent_exerted(schema_version, ability).map(Some);
    }
    if matches!(ability.event.as_str(), "card.discarded.batch" | "card.discarded.opponent_effect.self") {
        return events::lower_discard_action(schema_version, ability).map(Some);
    }
    if ability.event == "object.became_target" {
        return targeting::lower_became_target_hook(schema_version, ability);
    }
    if matches!(
        ability.event.as_str(),
        "player.committed_crime" | "crime.committed"
    ) {
        return targeting::lower_committed_crime_hook(schema_version, ability);
    }
    if ability.event == "damage.dealt.self"
        && let Some(kind) = combat::renown::lower_renown_trigger(schema_version, ability)?
    {
        return Ok(Some(kind));
    }
    if ability.event == "card.leave_graveyard" && ability.active_zone == "graveyard" {
        return entry_and_zone::arrivals::lower_graveyard_self_return(schema_version, ability);
    }
    if ability.event == "object.enter_graveyard" {
        return entry_and_zone::arrivals::lower_enter_graveyard_hook(schema_version, ability);
    }
    if matches!(
        ability.event.as_str(),
        "card.enter_graveyard"
            | "card.library_creature_graveyard_arrival.v1"
            | "card.owned_land_graveyard_arrival.v1"
            | "card.library_land_graveyard_arrival.v1"
            | "card.leave_graveyard.lookback.v1"
            | "card_put_into_exile_from_graveyard"
    ) {
        return entry_and_zone::arrivals::lower_graveyard_transition_hook(schema_version, ability);
    }
    if ability.event == "spell.mana_paid" {
        return spell_cast::lower_expend_subscription(schema_version, ability).map(Some);
    }
    if ability.event == "spell.cast.self" || is_self_spell_cast_envelope(ability) {
        return lower_self_spell_cast(schema_version, ability, hooks.top_library_cast_plan).map(Some);
    }
    if let Some((event, _)) = cast_results::lower(schema_version, ability)? {
        return Ok(Some(AbilityKind::Triggered { event }));
    }
    if let Some(kind) = lower_keyword_spell_cast_trigger(schema_version, ability)? {
        return Ok(Some(kind));
    }

    // tap_subscriptions.py (V4+): committed tap/untap, V6 mana.tap.production,
    // and V6 fail-closed untap-self-on-spell-cast hook.
    if let Some(kind) = lower_tap_subscription(schema_version, ability) {
        return Ok(Some(kind));
    }
    if let Some(kind) = lower_mana_tap_production(schema_version, ability)? {
        return Ok(Some(kind));
    }
    check_untap_on_spell_cast(schema_version, ability, hooks.top_library_cast_plan)?;

    if ability.active_zone == "command" {
        if ability.event == "spell.cast" {
            return spell_cast::lower_command_cast(schema_version, ability);
        }
        if ability.event == "creature.attacks" {
            return combat::attack::lower_w8_attack_trigger_or_error(schema_version, ability);
        }
    }
    if ability.active_zone == "command" && ability.event == "step.begin" {
        if schema_version < 6
            || !eligible_shell(ability, &["command"], true, false, false, false, true, true)
            || !ability.modes.is_empty()
            || ability.has_capability("object.emblem.compiled_abilities")
            || !ability.has_capability("trigger.condition.command_source_upkeep_life")
            || !ability.has_coverage(COVERAGE_INTERVENING)
            || !ability.has_coverage(COVERAGE_PUBLIC_STATE_INTERVENING)
        {
            return Ok(None);
        }
        return match steps_and_draw::step_begin::classify_step_begin_w8(ctx, ability) {
            steps_and_draw::step_begin::StepBeginClassification::Lowered(kind) if matches!(&kind, AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } if matches!(&sub.intervening, Some(
                np_card_program::event_spec::InterveningCondition::SourceInZone {
                    zone: np_game_types::object::Zone::Command,
                }
            ))) => Ok(Some(kind)),
            steps_and_draw::step_begin::StepBeginClassification::Rejected(error) => Err(error),
            _ => Ok(None),
        };
    }

    if schema_version >= 6 && ability.event == "counter.removed" && ability.active_zone == "exile"
        && eligible_shell(ability, &["exile"], true, false, false, false, false, false)
    {
        // Only the exact exile/time/self parser may supply the nonbattlefield source.
        return events::lower_counter_removed_subscription(schema_version, ability);
    }

    // triggers.py shell check (do not require current_ability_fragment_required
    // globally; specialized paths such as tap/mana/soulbond/entry extensions
    // enforce their own exact coverage tags).
    let extended = schema_version >= 3;
    let allow_modal = has_modal_body(ability, schema_version);
    if !eligible_shell(
        ability,
        &["battlefield", "graveyard"],
        !allow_modal,
        true,
        true,
        true,
        true,
        false,
    ) {
        return Ok(None);
    }

    if schema_version >= 6
        && ability.has_capability("resolution.event_player.damage_dealer_optional_draw")
        && let Some(event @ TriggerEvent::DamageDealtFiltered {
            batch: false, limit: None, intervening: None, ..
        }) = combat::damage_dies_combat::lower_w8_trig_dies_combat(schema_version, ability)?
        && matches!(&event, TriggerEvent::DamageDealtFiltered { filter, .. }
            if filter.combat_dealer_characteristics().is_some())
    {
        return Ok(Some(AbilityKind::Triggered { event }));
    }

    // V6 entry / soulbond / widened event subscriptions.
    if schema_version >= 6 {
        if ability.event == "creature.dies"
            && condition_opt(ability)
                .and_then(Value::as_object)
                .is_some_and(|map| map.contains_key("event_subscriptions"))
        {
            // The graveyard hook builds per-event subscriptions without a shared guard.
            if ability.has_coverage(COVERAGE_BATCH) || ability.has_coverage(COVERAGE_INTERVENING) {
                return Ok(None);
            }
            return entry_and_zone::arrivals::lower_graveyard_transition_hook(schema_version, ability);
        }
        if let Some(kind) = lower_soulbond_timing(ability)? {
            return Ok(Some(kind));
        }
        if let Some(kind) = lower_entry_trigger_extension(schema_version, ability)? {
            return Ok(Some(kind));
        }
        if let Some(kind) = lower_v6_event_subscription(schema_version, ability, hooks)? {
            return Ok(Some(kind));
        }
    }

    // V5+ combat extensions and V5 fixed timing envelopes.
    if schema_version >= 5 {
        if let Some(kind) = lower_combat_trigger_extension(schema_version, ability)? {
            return Ok(Some(kind));
        }
        let type_line = ctx
            .face
            .map(|face| face.type_line.as_str())
            .filter(|line| !line.trim().is_empty())
            .unwrap_or(ctx.record.type_line.as_str());
        let (_, types, subtypes) = np_lowering_input::input::parse_type_line(type_line);
        let is_equipment = types.iter().any(|ty| ty == "artifact")
            && subtypes.iter().any(|sub| sub == "equipment");
        if let Some(kind) = lower_v5_timing(schema_version, is_equipment, ability)? {
            return Ok(Some(kind));
        }
    }

    let mut damage_received_err = None;
    // V3+ zone, step, draw, life-change, and generic damage subscriptions.
    if extended {
        if ability.event == "game.day_night.changed" {
            return steps_and_draw::lower_day_night_toggle(ctx, ability).map(Some);
        }
        if let Some(kind) = lower_zone_subscription(schema_version, ability)? {
            return Ok(Some(kind));
        }
        if let Some(kind) = lower_step_or_draw_subscription(ctx, ability, hooks)? {
            return Ok(Some(kind));
        }
        if let Some(kind) = lower_legacy_life_or_damage(ability)? {
            return Ok(Some(kind));
        }
    }

    // V6 filtered damage.dealt with exact intervening-if (Farsight Mask / Samut).
    if schema_version >= 6
        && ability.event == "damage.dealt"
        && ability.has_coverage(COVERAGE_INTERVENING)
        && eligible_shell(
            ability,
            &["battlefield"],
            !allow_modal,
            true,
            true,
            true,
            true,
            false,
        )
        && let Some(limit) = parse_live_limit(non_null_opt(&ability.trigger_limit))
    {
        if ability.has_coverage("combat-damage-dealer-entry-this-turn")
            && let Ok(Some((filter, batch))) =
                crate::combat::damage::lower_damage_dealt_filter_allowing_batch(ctx, ability)
        {
            let event = TriggerEvent::DamageDealtFiltered {
                filter,
                batch,
                limit,
                intervening: None,
            };
            if event.is_closed() {
                return Ok(Some(AbilityKind::Triggered { event }));
            }
        }
        if !ability.has_coverage(COVERAGE_BATCH)
            && let Some(cond_obj) = condition_opt(ability).and_then(Value::as_object)
            && cond_obj.len() == 1
            && let Some(items) = cond_obj.get("all").and_then(Value::as_array)
            && items.len() == 2
        {
            let split = intervening::lower_fixed_public_intervening(schema_version, &items[1])
                .map(|ic| (&items[0], ic))
                .or_else(|| {
                    intervening::lower_fixed_public_intervening(schema_version, &items[0])
                        .map(|ic| (&items[1], ic))
                });
            if let Some((damage_cond, ic)) = split
                && let Ok(filter) =
                    crate::combat::damage::lower_damage_dealt_condition(damage_cond)
            {
                let event = TriggerEvent::DamageDealtFiltered {
                    filter,
                    batch: false,
                    limit,
                    intervening: Some(ic),
                };
                if event.is_closed() {
                    return Ok(Some(AbilityKind::Triggered { event }));
                }
            }
        }
    }

    // V6 filtered damage.dealt / damage.received fallback after exact legacy / V5 / V6 combat timings.
    if schema_version >= 6
        && !ability.has_coverage(COVERAGE_INTERVENING)
        && eligible_shell(
            ability,
            &["battlefield"],
            !allow_modal,
            true,
            true,
            true,
            true,
            false,
        )
    {
        if matches!(ability.event.as_str(), "damage.dealt" | "damage.dealt.self")
            && let Some(limit) = parse_live_limit(non_null_opt(&ability.trigger_limit))
            && let Ok(Some((mut filter, batch))) =
                crate::combat::damage::lower_damage_dealt_filter_allowing_batch(ctx, ability)
        {
            let source_ok = if ability.event == "damage.dealt.self" {
                match filter.source_relation {
                    DamageSourceRelation::Any => {
                        filter.source_relation = DamageSourceRelation::Source;
                        true
                    }
                    DamageSourceRelation::Source => true,
                    _ => false,
                }
            } else {
                true
            };
            if source_ok {
                let event = TriggerEvent::DamageDealtFiltered {
                    filter,
                    batch,
                    limit,
                    intervening: None,
                };
                if event.is_closed() {
                    return Ok(Some(AbilityKind::Triggered { event }));
                }
            }
        }
        if ability.event == "damage.received"
            && !ability.has_coverage(COVERAGE_BATCH)
            && let Some(limit) = parse_live_limit(non_null_opt(&ability.trigger_limit))
        {
            match crate::combat::damage::lower_damage_received_filter(
                ctx, ability,
            ) {
                Ok(Some(filter)) => {
                    let event = TriggerEvent::DamageDealtFiltered {
                        filter,
                        batch: false,
                        limit,
                        intervening: None,
                    };
                    if event.is_closed() {
                        return Ok(Some(AbilityKind::Triggered { event }));
                    }
                }
                Ok(None) => {}
                Err(err) => {
                    damage_received_err = Some(err);
                }
            }
        }
        if ability.event == "combat.damage.received"
            && !ability.has_coverage(COVERAGE_BATCH)
            && let Some(limit) = parse_live_limit(non_null_opt(&ability.trigger_limit))
            && let Some(condition) = condition_opt(ability)
            && let Ok(mut filter) = crate::combat::damage::lower_damage_dealt_condition(condition)
            && filter.combat_only != Some(false)
        {
            filter.combat_only = Some(true);
            let event = TriggerEvent::DamageDealtFiltered {
                filter,
                batch: false,
                limit,
                intervening: None,
            };
            if event.is_closed() {
                return Ok(Some(AbilityKind::Triggered { event }));
            }
        }
        if let Some(limit) = parse_live_limit(non_null_opt(&ability.trigger_limit))
            && let Some((filter, batch)) =
                crate::combat::damage::lower_specialized_damage_event(
                    ctx, ability,
                )?
        {
            let event = TriggerEvent::DamageDealtFiltered {
                filter,
                batch,
                limit,
                intervening: None,
            };
            if event.is_closed() {
                return Ok(Some(AbilityKind::Triggered { event }));
            }
        }
    }

    // V6 self-entry tapped/untapped fallback (e.g. Mystic Sanctuary cycle and modal lands).
    if schema_version >= 6
        && let Some(kind) = lower_self_enter_tapped_subscription(schema_version, ability)?
    {
        return Ok(Some(kind));
    }

    if (hooks.damaged_death_reanimation)(schema_version, ability)? {
        let filter = np_card_program::event_spec::death_observers::DiesObserverFilter {
            require_creature: true, source_dealt_damage_this_turn: true, ..Default::default()
        };
        return Ok(Some(AbilityKind::Triggered { event: TriggerEvent::DiesObserverFiltered {
            source: np_card_program::event_spec::SourceRoster::Battlefield, filter, intervening: None,
        } }));
    }
    if schema_version >= 6 && ability.event == "creature.dies"
        && ability.has_capability("zone.return.fixed_controlled_death_battlefield")
        && matches!(ability.effects.as_slice(), [effect] if *effect == serde_json::json!({
            "op":"reanimate","schema_version":9,"source":"$stack",
            "death_battlefield_arrivals":"$context.death_battlefield_arrivals",
        }))
        && let Some(lowered) = entry_and_zone::death::lower_zone_graveyard_observer(ability)?
            .and_then(|observer| observer.to_dies_observer())
    {
        let event = TriggerEvent::DiesObserverFiltered {
            source: lowered.source, filter: lowered.filter, intervening: lowered.intervening,
        };
        if event.is_closed() {
            return Ok(Some(AbilityKind::Triggered { event }));
        }
    }

    // V6 filtered creature.dies observer fallback after exact V3 / V5 / V6 matchers.
    if schema_version >= 6
        && ability.event == "creature.dies"
        && !ability.has_coverage(COVERAGE_BATCH)
        && !ability.has_coverage(COVERAGE_INTERVENING)
        && let Ok(Some(lowered)) = crate::entry_and_zone::death::lower_dies_observer(ability)
    {
        let event = TriggerEvent::DiesObserverFiltered {
            source: lowered.source,
            filter: lowered.filter,
            intervening: lowered.intervening,
        };
        if event.is_closed() {
            return Ok(Some(AbilityKind::Triggered { event }));
        }
    }

    // Wave 7/9 extended creature.dies observer fallback (covers Arnyn, Village Pillagers,
    // Caldaia Guardian, Wilhelt, Hawkeye, Grakmaw, Garna, Buzzard-Wasp Colony,
    // Guardian of the Forgotten, Ondu Knotmaster, Species Specialist, Bridge from Below,
    // and Lurking Skirge; fails closed on all other shapes).
    if schema_version >= 6
        && ability.event == "creature.dies"
        && !ability.has_coverage(COVERAGE_BATCH)
        && let Ok(Some(lowered)) =
            crate::entry_and_zone::death::lower_dies_observer_extended(ability)
    {
        let event = TriggerEvent::DiesObserverFiltered {
            source: lowered.source,
            filter: lowered.filter,
            intervening: lowered.intervening,
        };
        if event.is_closed() {
            return Ok(Some(AbilityKind::Triggered { event }));
        }
    }

    // Wave 6C: battlefield permanent.graveyard attached-permanent observer
    // (Zendikon cycle, Tezzeret's Touch, Viridian Harvest).
    if schema_version >= 6
        && ability.event == "permanent.graveyard"
        && !ability.has_coverage(COVERAGE_BATCH)
        && !ability.has_coverage(COVERAGE_INTERVENING)
        && let Some(event) = entry_and_zone::permanent_graveyard_attached::lower_attached_permanent_graveyard_observer(ability)?
    {
        return Ok(Some(AbilityKind::Triggered { event }));
    }

    // Wave 8 Batch 2C/3 lossless fallbacks (schema v6+):
    // - `w8_trig_zone_target::lower_permanent_enter`: emit `Ready` events only so
    //   existing `is_none()` unit tests (`bad_leave_dest`, `bad_int_tapped`) stay green.
    //   Require `w8_permanent_enter_is_lossless` and `event.is_closed()` because
    //   `w8_trig_zone_target::lower_permanent_enter` can otherwise emit unclosed
    //   `TriggerEvent::Subscriptions`, conflate `controller == $source.owner` with
    //   `owner`, overwrite multiple `mana_value` bounds, or drop `types` on
    //   `creature.attacks` multi-event branches.
    // - `w8_trig_dies_combat::lower_w8_trig_dies_combat`: emit lossless `TriggerEvent`
    //   only; `classify_missing_trigger` stays unforced to preserve `is_none()` tests
    //   (`bad_dies_tapped`, `bad_leave_dest`).
    // - `w8_trig_enter_cast` returns typed `EnterSelfTriggerSpec` / `SpellCastTriggerSpec`
    //   pending new `Timing` / `TriggerEvent` variants, so it is intentionally not lowered
    //   to `AbilityKind` here.
    if schema_version >= 6 {
        if ability.event == "permanent.enter"
            && condition_opt(ability).is_some_and(|c| w8_permanent_enter_is_lossless(ability, c))
        {
            match entry_and_zone::arrivals::lower_permanent_enter(schema_version, ability)? {
                Some(entry_and_zone::arrivals::PermanentEnterOutcome::Ready(event))
                    if event.is_closed() =>
                {
                    return Ok(Some(AbilityKind::Triggered { event }));
                }
                Some(entry_and_zone::arrivals::PermanentEnterOutcome::NeedsRuntimeVariant {
                    diagnostic,
                    ..
                }) => {
                    return Err(LoweringError::native(diagnostic));
                }
                _ => {}
            }
        }
        if let Some(event) =
            crate::combat::damage_dies_combat::lower_w8_trig_dies_combat(schema_version, ability)?
        {
            return Ok(Some(AbilityKind::Triggered { event }));
        }
    }

    // Legacy / base triggered event shapes.
    if let Some(kind) = lower_legacy_trigger(schema_version, extended, allow_modal, ability)? {
        return Ok(Some(kind));
    }

    // V6 filtered spell.cast observer fallback after every existing spell.cast matcher.
    match lower_spell_cast_observed(schema_version, ability)? {
        Some(kind) => Ok(Some(kind)),
        None => match damage_received_err {
            Some(err) => Err(err),
            None => Ok(None),
        },
    }
}

/// Return `Some(false)` for `SoulbondOwnEntry`, `Some(true)` for
/// `SoulbondOtherEntry`, or `None` when `kind` is not a Soulbond entry trigger.
pub fn soulbond_role(kind: &AbilityKind) -> Option<bool> {
    let AbilityKind::Triggered { event } = kind else {
        return None;
    };
    event.soulbond_role().map(|role| match role {
        SoulbondRole::OwnEntry => false,
        SoulbondRole::OtherEntry => true,
    })
}

/// Validate exact v6 stack-zone `storm` / `cascade` keyword trigger envelopes
/// for `lowering/mod.rs` to emit `AbilityOutcome::keyword_only(face_id, vec![kw], vec![])`
/// without deduplicating repeated keyword instances (CR 702.40b / CR 702.85b).
pub fn lower_stack_keyword_trigger(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<Keyword>> {
    if ability.event != "spell.cast"
        || ability.active_zone != "stack"
        || ability.handlers.len() != 1
    {
        return Ok(None);
    }
    let Some(handler_id) = ability.handlers[0]
        .get("handler_id")
        .and_then(Value::as_str)
    else {
        return Ok(None);
    };
    let (keyword_kind, keyword) = match handler_id {
        "ability.trigger.storm.v1" => ("storm", Keyword::Storm),
        "ability.trigger.cascade.v1" => ("cascade", Keyword::Cascade),
        _ => return Ok(None),
    };
    if schema_version < 6 {
        return Err(LoweringError::native(format!(
            "{keyword_kind} stack trigger envelope requires schema-v6"
        )));
    }
    if !exact_keyword_spell_cast_handler(ability, handler_id, keyword_kind)
        || !ability.effects.is_empty()
        || condition_opt(ability).is_some()
        || non_null_opt(&ability.cost_schema).is_some()
        || non_null_opt(&ability.target_schema).is_some()
        || non_null_opt(&ability.trigger_limit).is_some()
        || ability.destination.is_some()
        || ability.has_coverage(COVERAGE_BATCH)
        || ability.has_coverage(COVERAGE_INTERVENING)
    {
        return Err(LoweringError::native(format!(
            "malformed {keyword_kind} stack trigger envelope"
        )));
    }
    Ok(Some(keyword))
}

pub fn lower_legacy_trigger(
    schema_version: u16,
    extended: bool,
    allow_modal: bool,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.active_zone != "battlefield"
        || (non_null_opt(&ability.target_schema).is_some()
            && !allow_modal
            && !matches!(
                ability.event.as_str(),
                "permanent.enter.self"
                    | "creature.attacks"
                    | "creature.attacks.self"
                    | "spell.cast"
                    | "land.enter"
            ))
        || non_null_opt(&ability.trigger_limit).is_some()
        || ability.has_coverage(COVERAGE_BATCH)
        || ability.has_coverage(COVERAGE_INTERVENING)
    {
        return Ok(None);
    }

    let condition = condition_opt(ability);
    if ability.event == "permanent.enter.self"
        && (condition.is_none()
            || condition.is_some_and(|c| json_exact_eq(c, &source_object_clause())))
    {
        return Ok(Some(AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        }));
    }
    if (ability.event == "creature.attacks"
        && condition.is_some_and(|c| json_exact_eq(c, &source_object_clause())))
        || (ability.event == "creature.attacks.self"
            && (condition.is_none()
                || condition.is_some_and(|c| json_exact_eq(c, &source_object_clause()))))
    {
        return Ok(Some(AbilityKind::Triggered {
            event: TriggerEvent::SelfAttacked,
        }));
    }

    if schema_version < 6
        && ability.event == "creature.attacks"
        && conjuncts(condition)
            .iter()
            .any(|c| is_atom(c, "attacker_count", "gte").is_some())
    {
        return Err(LoweringError::native(
            "battalion attacker_count trigger requires a new events::Timing variant",
        ));
    }

    match ability.event.as_str() {
        "land.enter" => {
            let clauses = conjuncts(condition);
            if condition.is_some() && clauses.is_empty() {
                return Ok(None);
            }
            let fields = PredicateFields {
                controller_fields: &["controller"],
                types: "types",
                subtypes: "subtypes",
                colors: "colors",
                keywords: "keywords",
                supertypes: "supertypes",
                power: "power",
                token: "token",
                mana_value: None,
                card_subject: false,
                from_battlefield_noop: false,
                zone_mode: None,
            };
            let mut acc = PredicateAccumulator::new(vec![Zone::Battlefield], None);
            acc.predicate.types_all.push(CardType::Land);
            for clause in clauses {
                if !acc.apply_clause(clause, &fields, schema_version) {
                    return Ok(None);
                }
            }
            if acc.predicate.validate().is_err() {
                return Ok(None);
            }
            Ok(Some(AbilityKind::Triggered {
                event: TriggerEvent::EnteredBattlefield {
                    predicate: acc.predicate,
                },
            }))
        }
        "spell.cast" => Ok(lower_spell_cast_predicate(schema_version, condition).map(
            |predicate| AbilityKind::Triggered {
                event: TriggerEvent::SpellCast { predicate },
            },
        )),
        "creature.attacks" => {
            if extended
                && condition.is_none()
                && ability.template_id() == Some("fixed-typed-effect-public-attack-trigger-v1")
                && ability.has_coverage("fixed-typed-event-effect-trigger")
                && ability.has_coverage("trigger-event-normalized-public-action")
            {
                return Ok(Some(AbilityKind::Triggered {
                    event: TriggerEvent::Attacked {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![CardType::Creature],
                            ..ObjectPredicate::default()
                        },
                    },
                }));
            }
            let Some(clauses) = controller_conjuncts(condition) else {
                // Allow opponent / any controller with qualified attacker characteristics.
                let all_clauses = conjuncts(condition);
                return Ok(lower_attack_predicate(&all_clauses, schema_version)
                    .or_else(|| lower_bare_attack_predicate(&all_clauses, schema_version))
                    .map(|predicate| AbilityKind::Triggered {
                        event: TriggerEvent::Attacked { predicate },
                    }));
            };
            if extended && clauses.is_empty() {
                return Ok(Some(AbilityKind::Triggered {
                    event: TriggerEvent::Attacked {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: ControllerRelation::ContextController,
                            types_all: vec![CardType::Creature],
                            ..ObjectPredicate::default()
                        },
                    },
                }));
            }
            let all_clauses = conjuncts(condition);
            Ok(lower_attack_predicate(&all_clauses, schema_version)
                .or_else(|| lower_bare_attack_predicate(&all_clauses, schema_version))
                .map(|predicate| AbilityKind::Triggered {
                    event: TriggerEvent::Attacked { predicate },
                }))
        }
        _ => Ok(None),
    }
}

fn lower_permanent_activation(
    version: u16,
    ability: &AbilityIR,
) -> LoweringResult<AbilityKind> {
    use np_card_program::artifacts::trigger::PlayerRelation;
    use np_card_program::event_spec::{Cardinality, SourceRoster, Subscription, Timing};
    use serde_json::json;

    let invalid = || LoweringError::native("unsupported public permanent activation trigger");
    if version < 6 || !eligible_shell(ability, &["battlefield"], true, false, false, false, false, true)
        || !ability.modes.is_empty() || ability.has_coverage(COVERAGE_MULTI_EVENT)
        || !ability.has_coverage("trigger-event-normalized-public-action")
        || !["trigger.effect.fixed_event", "trigger.event.normalized_public_action",
            "trigger.placement.apnap"].iter().all(|cap| ability.has_capability(cap))
    {
        return Err(invalid());
    }
    let [effect] = ability.effects.as_slice() else { return Err(invalid()) };
    let condition = ability.event_condition.as_ref().ok_or_else(invalid)?;
    let shape = |op: &str, types: &[&str]| json!({"all":[
        {"field":"player","op":op,"value":"$source.controller"},
        {"field":"source_types","op":"contains_any","value":types}
    ]});
    let (player, types_any) = if condition == &shape("ne", &["artifact","creature","land"])
        && ability.has_capability("trigger.event.opponent_public_permanent_nonmana_activation_damage")
        && matches!(effect["amount"].as_u64(), Some(1 | 2))
        && effect == &json!({"op":"damage","amount":effect["amount"],
            "source":"$source","target":"$context.player"})
    {
        (PlayerRelation::Opponent, vec![CardType::Artifact, CardType::Creature, CardType::Land])
    } else if condition == &shape("ne", &["creature","land"])
        && ability.has_capability("trigger.event.opponent_creature_or_land_nonmana_activation_draw")
        && ability.has_capability("effect.choice.optional_fixed")
        && ability.has_capability("zone.draw.library_to_hand")
        && effect == &json!({"op":"offer_optional_effect","player":"$controller",
            "effects":[{"op":"draw","player":"$controller","private":true,"count":1}]})
    {
        (PlayerRelation::Opponent, vec![CardType::Creature, CardType::Land])
    } else if condition == &shape("eq", &["artifact","creature"])
        && ability.has_capability("trigger.event.artifact_or_creature_nonmana_activation")
        && ability.has_capability("continuous.resolution.fixed_characteristics_until_end_of_turn")
        && effect == &json!({"op":"modify_stats_until_end_of_turn","card":"$source.zone_object",
            "power":1,"toughness":1})
    {
        (PlayerRelation::Controller, vec![CardType::Artifact, CardType::Creature])
    } else {
        return Err(invalid());
    };
    Ok(AbilityKind::Triggered {
        event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::PermanentAbilityActivated { player, types_any },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        }),
    })
}

fn lower_self_became_monstrous(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<AbilityKind> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "permanent.designated_monstrous.self trigger requires schema version 6+",
        ));
    }
    if ability.active_zone != "battlefield" {
        return Err(LoweringError::native(
            "permanent.designated_monstrous.self trigger requires battlefield active_zone",
        ));
    }
    if !ability.handlers.is_empty()
        || non_null_opt(&ability.cost_schema).is_some()
        || ability.destination.is_some()
    {
        return Err(LoweringError::native(
            "permanent.designated_monstrous.self trigger rejects handlers, cost_schema, and destination",
        ));
    }
    if !has_modal_body(ability, schema_version) && ability.effects.is_empty() {
        return Err(LoweringError::native(
            "permanent.designated_monstrous.self trigger requires effects or modal body",
        ));
    }
    if ability.has_coverage(COVERAGE_BATCH) {
        return Err(LoweringError::native(
            "permanent.designated_monstrous.self trigger does not accept batch coverage",
        ));
    }
    if ability.has_coverage(COVERAGE_INTERVENING) {
        return Err(LoweringError::native(
            "permanent.designated_monstrous.self trigger does not accept intervening condition coverage",
        ));
    }
    // The committed transition already compares the observer's exact object reference.
    if condition_opt(ability).is_some_and(|clause| !json_exact_eq(clause, &source_object_clause())) {
        return Err(LoweringError::native(
            "permanent.designated_monstrous.self requires card == $source.ref when conditioned",
        ));
    }
    if non_null_opt(&ability.trigger_limit).is_some() {
        return Err(LoweringError::native(
            "permanent.designated_monstrous.self trigger does not accept a trigger_limit",
        ));
    }
    Ok(AbilityKind::Triggered {
        event: TriggerEvent::Subscription(
            np_card_program::event_spec::Subscription {
                source: np_card_program::event_spec::SourceRoster::Battlefield,
                timing: np_card_program::event_spec::Timing::SelfBecameMonstrous,
                cardinality: np_card_program::event_spec::Cardinality::EachMember,
                intervening: None,
                limit: None,
            },
        ),
    })
}

fn lower_permanent_exerted(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<AbilityKind> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "permanent.exerted trigger requires schema version 6+",
        ));
    }
    if ability.active_zone != "battlefield" {
        return Err(LoweringError::native(
            "permanent.exerted trigger requires battlefield active_zone",
        ));
    }
    if !ability.handlers.is_empty()
        || non_null_opt(&ability.cost_schema).is_some()
        || ability.destination.is_some()
    {
        return Err(LoweringError::native(
            "permanent.exerted trigger rejects handlers, cost_schema, and destination",
        ));
    }
    if !has_modal_body(ability, schema_version) && ability.effects.is_empty() {
        return Err(LoweringError::native(
            "permanent.exerted trigger requires effects or modal body",
        ));
    }
    if ability.has_coverage(COVERAGE_BATCH) {
        return Err(LoweringError::native(
            "permanent.exerted trigger does not accept batch coverage",
        ));
    }
    if ability.has_coverage(COVERAGE_INTERVENING) {
        return Err(LoweringError::native(
            "permanent.exerted trigger does not accept intervening condition coverage",
        ));
    }
    if non_null_opt(&ability.trigger_limit).is_some() {
        return Err(LoweringError::native(
            "permanent.exerted trigger does not accept a trigger_limit",
        ));
    }
    for cap in [
        "combat.attack.exert",
        "untap.step.exert_player",
        "trigger.placement.apnap",
    ] {
        if !ability.capability_dependencies.iter().any(|c| c == cap) {
            return Err(LoweringError::native(format!(
                "permanent.exerted trigger requires capability {cap:?}"
            )));
        }
    }
    let cond = condition_opt(ability)
        .and_then(Value::as_object)
        .ok_or_else(|| {
            LoweringError::native("permanent.exerted trigger requires an event_condition object")
        })?;
    if cond.len() != 1 {
        return Err(LoweringError::native(
            "permanent.exerted event_condition must have exactly key `all`",
        ));
    }
    let clauses = cond
        .get("all")
        .and_then(Value::as_array)
        .filter(|items| items.len() == 2)
        .ok_or_else(|| {
            LoweringError::native(
                "permanent.exerted event_condition.all must contain exactly 2 clauses",
            )
        })?;
    let expected_card = serde_json::json!({
        "field": "card",
        "op": "eq",
        "value": "$source.ref",
    });
    if !json_exact_eq(&clauses[0], &expected_card) {
        return Err(LoweringError::native(
            "permanent.exerted event_condition.all[0] must bind card == $source.ref",
        ));
    }
    let link = clauses[1].as_object().ok_or_else(|| {
        LoweringError::native("permanent.exerted event_condition.all[1] must be an object")
    })?;
    if link.len() != 3
        || link.get("field").and_then(Value::as_str) != Some("linked_exert_program")
        || link.get("op").and_then(Value::as_str) != Some("eq")
    {
        return Err(LoweringError::native(
            "permanent.exerted event_condition.all[1] must bind linked_exert_program eq <key>",
        ));
    }
    let linked_program = link
        .get("value")
        .and_then(Value::as_str)
        .filter(|s| !s.is_empty() && *s == s.trim())
        .ok_or_else(|| {
            LoweringError::native(
                "permanent.exerted linked_exert_program must be a non-empty trimmed string",
            )
        })?;
    if linked_program != ability.key {
        return Err(LoweringError::native(
            "permanent.exerted linked_exert_program must match the trigger semantic key",
        ));
    }
    Ok(AbilityKind::Triggered {
        event: TriggerEvent::Subscription(
            np_card_program::event_spec::Subscription {
                source: np_card_program::event_spec::SourceRoster::Battlefield,
                timing: np_card_program::event_spec::Timing::SelfExerted {
                    linked_program: linked_program.to_owned(),
                },
                cardinality: np_card_program::event_spec::Cardinality::EachMember,
                intervening: None,
                limit: None,
            },
        ),
    })
}

#[cfg(test)]
mod diag_surface_tests {
    use super::*;
    use np_lowering_input::input::{CardProgram, CardRecord};
    use serde_json::json;

    fn run_lower(schema_version: u16, ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, schema_version);
        lower_trigger(&ctx, ability, &noop_hooks())
    }

    #[test]
    fn damage_received_surfaces_filter_err() {
        let ability = AbilityIR {
            key: "front:n1".to_string(),
            ability_id: "n1".to_string(),
            event: "damage.received".to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            coverage: vec![COVERAGE_FRAGMENT.to_string()],
            event_condition: Some(json!({
                "field": "source_attachment_target_ref",
                "op": "eq",
                "value": "$context.card"
            })),
            effects: vec![json!({"op": "draw", "player": "$source.controller", "count": 1})],
            ..AbilityIR::default()
        };
        assert!(run_lower(6, &ability).is_err());
    }

    #[test]
    fn first_x_cost_cast_branch_keeps_its_separate_source_entry() {
        let mut ability = AbilityIR {
            event: "permanent.enter".into(), active_zone: "battlefield".into(),
            trust_level: "trusted".into(),
            coverage: vec![COVERAGE_FRAGMENT.into(), COVERAGE_MULTI_EVENT.into()],
            capability_dependencies: vec!["trigger.event.first_x_cost_spell_cast".into()],
            effects: vec![json!({"op":"draw","count":1,"player":"$controller","private":true})],
            event_condition: Some(json!({"event_subscriptions":[
                {"event":"permanent.enter","condition":{"field":"card","op":"eq","value":"$source.ref"}},
                {"event":"spell.cast","condition":{"all":[
                    {"field":"controller","op":"eq","value":"$source.controller"},
                    {"field":"has_x_cost","op":"truthy","value":true},
                    {"field":"caster_x_cost_spell_number","op":"eq","value":1}
                ]}}
            ]})),
            ..AbilityIR::default()
        };
        assert!(matches!(run_lower(6, &ability).unwrap(),
            Some(AbilityKind::Triggered { event: TriggerEvent::Subscriptions(subscriptions) })
                if subscriptions.len() == 2 && matches!(subscriptions[1].timing,
                    np_card_program::event_spec::Timing::SpellCast {
                        has_x_cost: true, caster_x_cost_spell_number: Some(1), ..
                    })
        ));
        ability.event_condition.as_mut().unwrap()["event_subscriptions"][1]["condition"]["all"][2]["value"] = json!(0);
        assert!(!matches!(run_lower(6, &ability), Ok(Some(_))));
    }

    #[test]
    fn permanent_entry_expend_branch_requires_paid_crossing_and_capability() {
        let mut ability = AbilityIR {
            key: "front:n1".to_string(),
            ability_id: "n1".to_string(),
            event: "permanent.enter".to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            coverage: vec![
                COVERAGE_FRAGMENT.to_string(),
                COVERAGE_MULTI_EVENT.to_string(),
            ],
            event_condition: Some(json!({
                "event_subscriptions": [
                    {"event": "permanent.enter", "condition": {"field": "card", "op": "eq", "value": "$source.ref"}},
                    {"event": "spell.mana_paid", "condition": {"all": [
                        {"field": "player", "op": "eq", "value": "$source.controller"},
                        {"field": "mana_before", "op": "lt", "value": 4},
                        {"field": "mana_after", "op": "gte", "value": 4},
                    ]}},
                ]
            })),
            effects: vec![json!({"op": "place_counters", "amount": 1, "card": "$source.zone_object", "counter": "stash", "source": "$source"})],
            ..AbilityIR::default()
        };
        let err = run_lower(6, &ability).unwrap_err();
        assert!(err.to_string().contains("spell.mana_paid"));

        ability.capability_dependencies.push("trigger.event.expend".into());
        assert!(matches!(run_lower(6, &ability).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscriptions(subscriptions),
            }) if subscriptions.len() == 2
                && matches!(subscriptions[1].timing, np_card_program::event_spec::Timing::Expend { threshold: 4 })
        ));
        ability.event_condition.as_mut().unwrap()["event_subscriptions"][1]["condition"]["all"][2]["value"] =
            json!(5);
        assert!(!matches!(run_lower(6, &ability), Ok(Some(_))));
    }

    #[test]
    fn permanent_exerted_lowers_linked_v6_trigger_and_fails_closed() {
        let key = "04dc245b-011f-4207-ab5c-1528037200f5:trigger:front:n2";
        let make = |linked: &str| AbilityIR {
            key: key.to_owned(),
            ability_id: "trigger:front:n2".to_owned(),
            event: "permanent.exerted".to_owned(),
            active_zone: "battlefield".to_owned(),
            trust_level: "trusted".to_owned(),
            coverage: vec![COVERAGE_FRAGMENT.to_owned()],
            capability_dependencies: vec![
                "combat.attack.exert".to_owned(),
                "untap.step.exert_player".to_owned(),
                "trigger.placement.apnap".to_owned(),
            ],
            event_condition: Some(json!({
                "all": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"field": "linked_exert_program", "op": "eq", "value": linked},
                ]
            })),
            effects: vec![json!({"op": "draw", "player": "$controller", "count": 1, "private": true})],
            ..AbilityIR::default()
        };
        let valid = make(key);
        let lowered = run_lower(6, &valid).unwrap().expect("should lower");
        assert_eq!(
            lowered,
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(
                    np_card_program::event_spec::Subscription {
                        source: np_card_program::event_spec::SourceRoster::Battlefield,
                        timing: np_card_program::event_spec::Timing::SelfExerted {
                            linked_program: key.to_owned(),
                        },
                        cardinality: np_card_program::event_spec::Cardinality::EachMember,
                        intervening: None,
                        limit: None,
                    }
                ),
            }
        );
        assert!(run_lower(5, &valid).is_err());
        assert!(run_lower(6, &make("other:trigger:front:n1")).is_err());
        let mut missing_cap = valid.clone();
        missing_cap.capability_dependencies.pop();
        assert!(run_lower(6, &missing_cap).is_err());
        let mut wrong_zone = valid;
        wrong_zone.active_zone = "graveyard".to_owned();
        assert!(run_lower(6, &wrong_zone).is_err());
    }
}
