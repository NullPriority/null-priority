//! Library selection, impulse access, hand inspection, discard, connive,
//! explore, kinship, parley, arrival-hand, death-combat-draw, and persistent
//! hand-size instruction lowering extracted from `np-lowering`.
//!
//! Depends only on closed compiler/grammar crates and `np-lower-inst-helpers`.
//! Calls into `np-lower-inst-lib-search` or unextracted `np-lowering` modules
//! are decoupled via small focused callback structs/parameters.
//!
//! Must not depend on `np-rules-native`, `null-priority-game-api`, or `pyo3`.

#![forbid(unsafe_code)]
#![recursion_limit = "256"]

use np_card_program::artifacts::{
    AbilityKind, CardId, CostSpec, Operation, TargetRequirement, TokenDefinition,
};
use np_lowering_input::context::{LoweringContext, LoweringError, LoweringResult};
use np_lowering_input::input::AbilityIR;
use serde_json::{Map, Value};

/// Focused callbacks for token lowering owned by `np-lower-tokens` / `np-lowering`
/// (which require unextracted upward hooks inside `np-lowering`).
#[derive(Clone, Copy)]
pub struct TokenCallbacks {
    pub lower_predefined_treasure_token:
        fn(&LoweringContext<'_>, &mut Vec<TokenDefinition>) -> LoweringResult<CardId>,
    pub lower_fixed_token: fn(&LoweringContext<'_>, &Value) -> LoweringResult<TokenDefinition>,
}

/// Focused callbacks for `np-lower-inst-lib-search` mill lowerers invoked by
/// `library_hand::lower_mill`.
#[derive(Clone, Copy)]
pub struct MillSearchCallbacks {
    pub lower_tap_subject_mill: fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
    ) -> LoweringResult<Operation>,
    pub lower_blocked_defending_mill: fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
    ) -> LoweringResult<Operation>,
    pub lower_enter_or_attack_land_return: fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
    ) -> LoweringResult<Operation>,
    pub lower_enchanted_player_turn_graveyard_mill: fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
    ) -> LoweringResult<Operation>,
    pub lower_mill_fallback: fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
        &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation>,
    /// Adapter over `mill_mill_draw_life::lower_mill_w8` mapping
    /// `MillDrawLifeOutcome::Lowered(op) => Ok(op)` and
    /// `NeedsRuntimeVariant(diag) => Err(err(diag))`.
    pub lower_mill_w8:
        fn(u16, &Map<String, Value>, &[TargetRequirement]) -> LoweringResult<Operation>,
}

/// Focused callbacks for `np-lower-inst-lib-search` search lowerers invoked by
/// `library_hand::lower_search`.
#[derive(Clone, Copy)]
pub struct SearchSearchCallbacks {
    pub lower_legendary_permanent_below_source_power: fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
    ) -> LoweringResult<Operation>,
    pub lower_target_player_top_search: fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
    ) -> LoweringResult<Operation>,
    pub has_search_rule: fn(&Map<String, Value>) -> bool,
    pub lower_search_w9: fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
        &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation>,
    pub lower_search_partition: fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
    ) -> LoweringResult<Operation>,
    pub lower_search_named_exile: fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
    ) -> LoweringResult<Operation>,
    pub try_lower_search_shuffle_targeted: fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
    ) -> LoweringResult<Option<Operation>>,
    pub lower_targeted_sibling_land_search: fn(u32, &Map<String, Value>) -> LoweringResult<Operation>,
    pub lower_partner_with_entry_search:
        fn(u32, &Map<String, Value>, &[TargetRequirement]) -> LoweringResult<Operation>,
    pub is_unmatched_search_ext_err: fn(&LoweringError) -> bool,
    pub is_wrong_search_ext_variant_err: fn(&LoweringError) -> bool,
}

/// Focused callbacks for unextracted `choose_option` and `counters_tokens`
/// lowerers invoked by `library_hand::lower_choose_cards_apnap`.
#[derive(Clone, Copy)]
pub struct ChooseApnapCallbacks {
    pub lower_scoped_sacrifice: fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
    ) -> LoweringResult<Option<Operation>>,
    pub lower_max_permanent_mana_discard: fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
    ) -> LoweringResult<Operation>,
    pub lower_rounded_third_choice: fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
    ) -> LoweringResult<Operation>,
    pub lower_create_token: fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
        &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation>,
    pub lower_any_number_sacrifice_result: fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
        &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation>,
    pub lower_choose_cards_apnap_w7: fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
        &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation>,
    pub lower_choose_cards_apnap_target_info: fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
        &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation>,
    pub lower_created_token_fights: fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
        &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation>,
}

/// Focused callbacks for `np-lower-activations` helpers invoked by
/// `selection::lower_artifact_scaled_library_selection`.
#[derive(Clone, Copy)]
pub struct ActivationCallbacks {
    pub matches_printed_legacy_activation:
        fn(&LoweringContext<'_>, &AbilityIR, &Value, &str) -> bool,
    pub printed_activation_line:
        for<'a> fn(&LoweringContext<'a>, &AbilityIR) -> Option<&'a str>,
}

/// Callback type for `np_lower_triggers::lower_trigger` with caller-bound `TriggerHooks`.
pub type LowerTriggerFn =
    fn(&LoweringContext<'_>, &AbilityIR) -> LoweringResult<Option<AbilityKind>>;

/// Callback type for `np_lower_cost_rules::costs::lower_spell_cost` with caller-bound hooks.
pub type LowerSpellCostFn =
    fn(&LoweringContext<'_>, &AbilityIR) -> LoweringResult<Option<CostSpec>>;

/// Callback type for `lower_instruction_with_derivatives` in `np-lowering`.
pub type LowerInstructionWithDerivativesFn = fn(
    &LoweringContext<'_>,
    &Value,
    &[TargetRequirement],
    &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation>;

/// Callback type for instruction-level fallback handlers taking `(ctx, map, targets, derivatives)`.
pub type LowerOpFallbackFn = fn(
    &LoweringContext<'_>,
    &Map<String, Value>,
    &[TargetRequirement],
    &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation>;

/// Callback type for `top_order::require_library_event_zone`.
pub type RequireLibraryEventZoneFn = fn(&LoweringContext<'_>, &str) -> LoweringResult<()>;

/// Callback type for `top_order::parse_count_or_dynamic_gap`.
pub type ParseCountOrDynamicGapFn =
    fn(&Map<String, Value>, &str, &str) -> LoweringResult<u16>;

/// Callback type for `top_order::require_exact_keys`.
pub type RequireExactKeysWithOpFn =
    fn(&Map<String, Value>, &[&str], &str) -> LoweringResult<()>;

/// Focused helper callbacks from `top_order` used by `selection`.
#[derive(Clone, Copy)]
pub struct TopOrderHelperCallbacks {
    pub require_library_event_zone: RequireLibraryEventZoneFn,
    pub parse_count_or_dynamic_gap: ParseCountOrDynamicGapFn,
    pub require_exact_keys: RequireExactKeysWithOpFn,
}

pub mod library_hand;

pub use library_hand::*;

#[cfg(test)]
pub(crate) mod test_support {
    use super::*;
    use np_card_program::artifacts::ObjectPredicate;
    use np_lowering_input::context::{as_u16, err};

    pub(crate) fn test_treasure_token(
        ctx: &LoweringContext<'_>,
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<CardId> {
        np_lower_tokens::tokens::lower_predefined_treasure_token(ctx, derivatives, &|_, _| false)
    }

    pub(crate) fn test_fixed_token(
        ctx: &LoweringContext<'_>,
        raw: &Value,
    ) -> LoweringResult<TokenDefinition> {
        np_lower_tokens::tokens::lower_fixed_token(
            ctx,
            raw,
            &|_, _| false,
            &|_| Err(err("unused test hook")),
            &|_| Err(err("unused test hook")),
            &|_, _| Ok(None),
            &|_, _, _| Err(err("unused test hook")),
            &|_, _, _, _| Err(err("unused test hook")),
            &|_, _| Ok(None),
            &|_, _, _| Err(err("unused test hook")),
        )
    }

    pub(crate) fn test_token_callbacks() -> TokenCallbacks {
        TokenCallbacks {
            lower_predefined_treasure_token: test_treasure_token,
            lower_fixed_token: test_fixed_token,
        }
    }

    pub(crate) fn test_require_exact_keys(
        map: &Map<String, Value>,
        keys: &[&str],
        op: &str,
    ) -> LoweringResult<()> {
        for key in map.keys() {
            if !keys.contains(&key.as_str()) {
                return Err(err(format!(
                    "`{op}` contains unexpected instruction field `{key}`"
                )));
            }
        }
        for &key in keys {
            if !map.contains_key(key) {
                return Err(err(format!("`{op}` is missing required field `{key}`")));
            }
        }
        Ok(())
    }

    const LIBRARY_EVENTS: &[(&str, &str)] = &[
        ("resolve", "stack"),
        ("activate", "battlefield"),
        ("activate", "hand"),
        ("activate", "graveyard"),
        ("permanent.enter.self", "battlefield"),
        ("permanent.enter", "battlefield"),
        ("creature.enter", "battlefield"),
        ("artifact.enter", "battlefield"),
        ("land.enter", "battlefield"),
        ("creature.attacks", "battlefield"),
        ("creature.blocks", "battlefield"),
        ("creature.becomes_blocked", "battlefield"),
        ("creature.dies.self", "battlefield"),
        ("creature.dies", "battlefield"),
        ("permanent.graveyard.self", "battlefield"),
        ("permanent.graveyard", "battlefield"),
        ("permanent.leave.self", "battlefield"),
        ("permanent.leave", "battlefield"),
        ("permanent.tap", "battlefield"),
        ("permanent.sacrificed", "battlefield"),
        ("permanent.turned_face_up", "battlefield"),
        ("creature.exploits.self", "battlefield"),
        ("damage.dealt.self", "battlefield"),
        ("damage.dealt", "battlefield"),
        ("damage.received", "battlefield"),
        ("combat.damage.received", "battlefield"),
        ("object.became_target", "battlefield"),
        ("step.begin", "battlefield"),
        ("spell.cast", "battlefield"),
        ("spell.cast_or_copy", "battlefield"),
        ("card.drawn", "battlefield"),
        ("card.second_draw", "battlefield"),
        ("card.discarded", "battlefield"),
        ("card.leave_graveyard", "battlefield"),
        ("card.cycled.self", "hand"),
        ("counter.put", "battlefield"),
        ("counter.removed", "battlefield"),
        ("life.gained", "battlefield"),
        ("life.first_gain", "battlefield"),
        ("life.lost", "battlefield"),
    ];

    fn is_saga(event: &str, zone: &str) -> bool {
        zone == "battlefield"
            && event
                .strip_prefix("saga.chapter.")
                .is_some_and(|s| !s.is_empty() && !s.starts_with('0') && s.parse::<u8>().is_ok_and(|n| n > 0))
    }

    pub(crate) fn test_require_library_event_zone(
        ctx: &LoweringContext<'_>,
        op: &str,
    ) -> LoweringResult<()> {
        let ab = ctx
            .current_ability
            .ok_or_else(|| err(format!("`{op}` requires an active ability context")))?;
        if LIBRARY_EVENTS.contains(&(ab.event.as_str(), ab.active_zone.as_str()))
            || is_saga(&ab.event, &ab.active_zone)
            || (op == "mill"
                && ab.has_capability("zone.mill.fixed")
                && np_lower_triggers_core::tap_mana::is_self_tap_transition(ctx.schema_version, ab, false))
            || np_lower_layouts::layouts_extra::has_checked_room_unlock(ctx)
        {
            Ok(())
        } else {
            Err(err(format!(
                "`{op}` event/zone ({}, {}) is not admitted",
                ab.event, ab.active_zone
            )))
        }
    }

    pub(crate) fn test_parse_count_or_dynamic_gap(
        map: &Map<String, Value>,
        op: &str,
        variant: &str,
    ) -> LoweringResult<u16> {
        let raw = map
            .get("count")
            .ok_or_else(|| err(format!("`{op}` is missing required field `count`")))?;
        if raw.is_object() {
            let kind = raw.get("kind").and_then(Value::as_str).unwrap_or("unknown");
            return Err(err(format!(
                "`{op}` dynamic count (`{kind}`) is unrepresented: `{variant}` has a fixed u16 count"
            )));
        }
        if let Some(expr) = raw.as_str().filter(|s| s.starts_with('$')) {
            return Err(err(format!(
                "`{op}` dynamic count (`{expr}`) is unrepresented: `{variant}` has a fixed u16 count"
            )));
        }
        as_u16(raw)
            .filter(|&n| n > 0)
            .ok_or_else(|| err(format!("{op} count must be a positive u16")))
    }

    pub(crate) fn test_top_order_helpers() -> TopOrderHelperCallbacks {
        TopOrderHelperCallbacks {
            require_library_event_zone: test_require_library_event_zone,
            parse_count_or_dynamic_gap: test_parse_count_or_dynamic_gap,
            require_exact_keys: test_require_exact_keys,
        }
    }

    pub(crate) fn test_noop_trigger(
        ctx: &LoweringContext<'_>,
        ab: &AbilityIR,
    ) -> LoweringResult<Option<AbilityKind>> {
        let hooks = np_lower_triggers::TriggerHooks {
            is_departing_creature_token_result: |_, _| false,
            has_source_death_power: |_| false,
            lower_source_death_power_trigger: |_, _| Err(err("noop death power hook")),
            try_lower_die_token_trigger: |_, _| Ok(None),
            lower_first_draw_reveal_trigger: |_, _| Err(err("noop first draw reveal hook")),
            haunt_pair_count: |_, _| 0,
            is_enlist_event: |_| false,
            lower_enlist_trigger: |_, _| Err(err("noop enlist hook")),
            top_library_cast_plan: |_| None,
            damaged_death_reanimation: |_, _| Ok(false),
            is_turned_face_up_creature_growth: |_| false,
            optional_main_phase_land_mana: |_| false,
            matches_tapped_creature_end_step: |_| false,
        };
        np_lower_triggers::lower_trigger(ctx, ab, &hooks)
    }

    pub(crate) fn test_noop_spell_cost(
        _ctx: &LoweringContext<'_>,
        _ab: &AbilityIR,
    ) -> LoweringResult<Option<CostSpec>> {
        Ok(None)
    }

    pub(crate) fn test_helper_hooks() -> np_lower_inst_helpers::InstHelperHooks {
        np_lower_inst_helpers::InstHelperHooks {
            spell_creature_stat: |_, _, _| Ok(None),
            paid_sacrifice_mana_value: |_, _| Ok(None),
            lower_spell_cost: test_noop_spell_cost,
            lower_trigger: test_noop_trigger,
            lower_day_night_toggle: |_, _| Ok(()),
        }
    }

    pub(crate) fn test_noop_fallback(
        _ctx: &LoweringContext<'_>,
        _map: &Map<String, Value>,
        _targets: &[TargetRequirement],
        _derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        Err(err("unused test fallback"))
    }

    pub(crate) fn test_mill_search_callbacks() -> MillSearchCallbacks {
        MillSearchCallbacks {
            lower_tap_subject_mill: |_, _, _| Err(err("unused")),
            lower_blocked_defending_mill: |_, _, _| Err(err("unused")),
            lower_enter_or_attack_land_return: |_, _, _| Err(err("unused")),
            lower_enchanted_player_turn_graveyard_mill: |_, _, _| Err(err("unused")),
            lower_mill_fallback: test_noop_fallback,
            lower_mill_w8: |_, _, _| Err(err("unused")),
        }
    }

    pub(crate) fn test_search_search_callbacks() -> SearchSearchCallbacks {
        SearchSearchCallbacks {
            lower_legendary_permanent_below_source_power: |_, _, _| Err(err("unused")),
            lower_target_player_top_search: |_, _, _| Err(err("unused")),
            has_search_rule: |_| false,
            lower_search_w9: test_noop_fallback,
            lower_search_partition: |_, _, _| Err(err("unused")),
            lower_search_named_exile: |_, _, _| Err(err("unused")),
            try_lower_search_shuffle_targeted: |_, _, _| Ok(None),
            lower_targeted_sibling_land_search: |_, _| Err(err("unused")),
            lower_partner_with_entry_search: |_, _, _| Err(err("unused")),
            is_unmatched_search_ext_err: |e| {
                e.message == "unmatched search ext"
                    || e.message.starts_with("search_library_ext requires schema_version >=")
            },
            is_wrong_search_ext_variant_err: |_| false,
        }
    }

    pub(crate) fn test_choose_apnap_callbacks() -> ChooseApnapCallbacks {
        ChooseApnapCallbacks {
            lower_scoped_sacrifice: |_, _, _| Ok(None),
            lower_max_permanent_mana_discard: |_, _, _| Err(err("unused")),
            lower_rounded_third_choice: |_, _, _| Err(err("unused")),
            lower_create_token: |_, _, _, _| Err(err("unused")),
            lower_any_number_sacrifice_result: test_noop_fallback,
            lower_choose_cards_apnap_w7: test_noop_fallback,
            lower_choose_cards_apnap_target_info: test_noop_fallback,
            lower_created_token_fights: test_noop_fallback,
        }
    }

    pub(crate) fn test_make_ctx_data(
        event: &str,
        zone: &str,
        caps: Vec<&str>,
        effects: Vec<Value>,
    ) -> (np_lowering_input::input::CardRecord, np_lowering_input::input::CardProgram) {
        use np_lowering_input::input::{CardProgram, CardRecord, FaceIR};
        let ability = AbilityIR {
            key: format!("card-1:{event}:front:n1"),
            ability_id: format!("card-1:{event}:front:n1"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: caps.into_iter().map(str::to_string).collect(),
            coverage: vec!["generated_oracle_ir".to_string()],
            effects,
            provenance: serde_json::json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-1".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: if event == "resolve" { "Sorcery" } else { "Creature" }.to_string(),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card-1".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                name: "Test Card".to_string(),
                type_line: record.type_line.clone(),
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        let _ = ObjectPredicate::default();
        (record, program)
    }
}
