//! Thin adapter forwarding `instructions::zone_moves::*` into
//! `np-lower-inst-zone-removal` and `np-lower-inst-zone-return`.

use np_card_program::artifacts::action_targets::{TargetGroup, TargetRequirement};
use np_card_program::artifacts::instruction::{Operation, PublicZoneSelection};
use np_card_program::artifacts::TokenDefinition;
use np_game_types::object::Zone;
use serde_json::{Map, Value};

use super::super::context::{LoweringContext, LoweringResult};
use super::super::input::AbilityIR;

fn exact_op_helpers<'a>() -> np_lower_inst_zone_removal::exile_gy_exact_ops::ExactOpHelpers<'a> {
    np_lower_inst_zone_removal::exile_gy_exact_ops::ExactOpHelpers {
        require_exact_keys: &|map, expected, op| {
            super::library_hand::top_order::require_exact_keys(map, expected, op)
        },
        require_positive_u32: &|map, key, op| {
            let raw = map
                .get(key)
                .ok_or_else(|| super::super::context::err(format!("`{op}` missing `{key}`")))?;
            let n = raw
                .as_u64()
                .ok_or_else(|| super::super::context::err(format!("`{op}.{key}` must be integer")))?;
            u32::try_from(n)
                .ok()
                .filter(|&v| v > 0)
                .ok_or_else(|| super::super::context::err(format!("`{op}.{key}` must be positive u32")))
        },
        is_cast_x_amount_descriptor: &|val| {
            val.get("kind").and_then(Value::as_str) == Some("announced_x")
        },
    }
}

fn sacrifice_opt_hooks<'a>() -> np_lower_inst_zone_removal::sacrifice_sacrifice_opt::SacrificeOptHooks<'a> {
    use super::super::choose_option::mana_payment_sacrifice_opt as mps;
    np_lower_inst_zone_removal::sacrifice_sacrifice_opt::SacrificeOptHooks {
        expect_exact_keys: &mps::expect_exact_keys,
        expect_obj: &mps::expect_obj,
        require_controller_and_source: &mps::require_controller_and_source,
        validate_predicate_envelope: &mps::validate_predicate_envelope,
        parse_alternative_mana_price: &|sv, map| {
            mps::parse_alternative_mana_price(sv, map)
                .and_then(|v| serde_json::to_value(v).map_err(|e| super::super::context::err(e.to_string())))
        },
        parse_source_attachment_optional_mana: &|sv, map| {
            mps::parse_source_attachment_optional_mana(sv, map)
                .and_then(|v| serde_json::to_value(v).map_err(|e| super::super::context::err(e.to_string())))
        },
        parse_mana_unless_sacrifice_source: &|sv, map| {
            mps::parse_mana_unless_sacrifice_source(sv, map)?.into_operation()
        },
    }
}

pub(crate) const ZONE_REMOVAL_HOOKS: np_lower_inst_zone_return::ZoneRemovalHooks =
    np_lower_inst_zone_return::ZoneRemovalHooks {
        lower_exile_public_graveyard_targets_gy_exact: |ctx, map, targets, derivatives| {
            np_lower_inst_zone_removal::exile_gy_exact_ops::lower_exile_public_graveyard_targets(
                ctx,
                map,
                targets,
                derivatives,
                &exact_op_helpers(),
                &super::super::tokens::lower_fixed_token,
            )
        },
        lower_exile_public_graveyard_targets_exile_phase:
            np_lower_inst_zone_removal::exile_exile_phase::lower_exile_public_graveyard_targets,
        lower_destroyed_creature_toughness_life:
            np_lower_inst_zone_removal::destruction_destroy_regen::lower_destroyed_creature_toughness_life,
        lower_destroy: destruction::lower_destroy,
        lower_destroy_same_name: |ctx, map, set, targets| {
            np_lower_inst_zone_removal::destruction_conditions::lower_destroy_same_name(
                ctx,
                map,
                set,
                targets,
                &super::permanent_state::parse_regeneration,
            )
        },
        lower_destroy_target_players_permanents: |ctx, map, set, targets| {
            np_lower_inst_zone_removal::destruction_conditions::lower_destroy_target_players_permanents(
                ctx,
                map,
                set,
                targets,
                &super::permanent_state::parse_regeneration,
                &super::super::activations::lower_activation,
            )
        },
        lower_kicked_entry_destruction: |ctx, map, targets| {
            np_lower_inst_zone_removal::destruction_conditions::lower_kicked_entry_destruction(
                ctx,
                map,
                targets,
                &super::permanent_state::parse_regeneration,
            )
        },
        lower_curses_attached_to_controller:
            np_lower_inst_zone_removal::destruction_removal_sac::lower_curses_attached_to_controller,
        lower_destroy_all: destruction::lower_destroy_all,
        lower_destroy_all_source_incarnation:
            np_lower_inst_zone_removal::destruction_removal_sac::lower_destroy_all_source_incarnation,
        lower_bounce_extended:
            np_lower_inst_zone_removal::destruction_removal_sac::lower_bounce_extended,
        lower_exile: exile::lower_exile,
        lower_exile_permanent_v6:
            np_lower_inst_zone_removal::exile_exile_phase::lower_exile_permanent_v6,
        lower_exile_public_graveyard_card_gy_exact: |ctx, map, targets, derivatives| {
            np_lower_inst_zone_removal::exile_gy_exact_ops::lower_exile_public_graveyard_card(
                ctx,
                map,
                targets,
                derivatives,
                &exact_op_helpers(),
            )
        },
        lower_exile_public_graveyard_card_v6:
            np_lower_inst_zone_removal::exile_exile_phase::lower_exile_public_graveyard_card_v6,
        lower_move_public_zone_set_exile: exile::lower_move_public_zone_set,
        lower_linked_exile_return_companion:
            np_lower_inst_zone_removal::exile_exile_phase::lower_linked_exile_return_companion,
        lower_source_sacrifice_reflexive_search:
            np_lower_inst_zone_removal::source_sacrifice::lower_source_sacrifice_reflexive_search,
        lower_source_sacrifice_spirit_group: |ctx, map, targets, derivatives| {
            np_lower_inst_zone_removal::source_sacrifice::lower_source_sacrifice_spirit_group(
                ctx,
                map,
                targets,
                derivatives,
                &super::super::tokens::lower_fixed_token,
            )
        },
        lower_filtered_set_spec: np_lower_inst_zone_removal::exile::lower_filtered_set_spec,
    };

pub(crate) const ZONE_RETURN_HOOKS: np_lower_inst_zone_return::ZoneReturnHooks =
    np_lower_inst_zone_return::ZoneReturnHooks {
        lower_trigger: super::super::triggers::lower_trigger,
        lower_library_action_trigger: super::super::lower_library_action_trigger,
        lower_targets: super::super::targets::lower_targets,
        lower_mode_schema: super::super::targets::lower_mode_schema,
        lower_spell_cost: super::super::costs::lower_spell_cost,
        printed_activation_line: super::super::activations::printed_activation_line,
        verified_fixed_discard_x: super::super::activations::verified_fixed_discard_x,
        graveyard_return_has_fixed_followup:
            super::super::activations::zone_returns::graveyard_return_has_fixed_followup,
        fixed_graveyard_entry_counter:
            super::super::activations::zone_returns::fixed_graveyard_entry_counter,
        lower_equipped_death_return_schedule:
            super::super::delayed_trigger::lower_equipped_death_return_schedule,
        has_optional_permanent_return:
            super::library_hand::manifest::has_optional_permanent_return,
        lower_instruction_with_derivatives: super::lower_instruction_with_derivatives,
        resolution_target_color:
            super::control_stack_turns::counterspell::resolution_target_color,
        parse_regeneration: super::permanent_state::parse_regeneration,
        fail_missing_variant: |op, var| {
            super::control_stack_turns::fail_missing_variant(op, var)
        },
        lower_power_against_hand: super::super::choose_option::zone_set::lower_power_against_hand,
        lower_move_public_zone_set_same_name: |ctx, map, targets, derivatives| {
            super::super::move_ops::lower_move_public_zone_set_same_name(
                ctx, map, targets, derivatives,
            )
        },
        lower_move_public_zone_set_command: |ctx, map, targets, derivatives| {
            super::super::move_ops::lower_move_public_zone_set_command(
                ctx, map, targets, derivatives,
            )
        },
        lower_move_public_zone_set_battlefield_reanimate: |ctx, map, targets, derivatives| {
            super::super::move_ops::lower_move_public_zone_set_battlefield_reanimate(
                ctx, map, targets, derivatives,
            )
        },
        inst_helpers: super::helpers::INST_HELPER_HOOKS,
        removal: ZONE_REMOVAL_HOOKS,
    };

// Direct re-exports from `np-lower-inst-zone-removal`
pub use np_lower_inst_zone_removal::{
    destruction_conditions,
    destruction_destroy_regen,
    exile_reanimate_gy,
    sacrifice_mana,
    source_sacrifice,
};

pub(crate) mod sacrifice {
    use super::*;
    pub use np_lower_inst_zone_removal::sacrifice::{
        lower_edict,
        lower_sacrifice,
        lower_sacrifice_all,
        lower_verse_sacrifice,
        verse_destruction,
    };

    /// Self-entry offers the controller exactly one random discard. The ordinary
    /// source movement executor handles a declined or unpayable offer.
    pub fn lower_entry_random_discard(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        _derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        use np_card_program::artifacts::{RecipientRef, instruction::OptionalPaymentCost};
        use super::super::super::context::err;
        let ability = ctx
            .current_ability
            .ok_or_else(|| err("random discard lacks its entry trigger"))?;
        ctx.require_version(6, "entry random discard")?;
        let expected = serde_json::json!({
            "op":"etb_sacrifice_unless_random_discard",
            "etb_sacrifice_unless_random_discard_version":1,
            "etb_sacrifice_unless_random_discard":{"controller":"$controller","discard_count":1}
        });
        if ability.event != "permanent.enter.self"
            || ability.active_zone != "battlefield"
            || ability.template_id() != Some("etb-sacrifice-unless-random-discard-v1")
            || !targets.is_empty()
            || ability.target_schema.is_some()
            || ability.cost_schema.is_some()
            || ability.event_condition.is_some()
            || ability.trigger_limit.is_some()
            || !ability.handlers.is_empty()
            || !ability.modes.is_empty()
            || map != expected.as_object().unwrap()
            || ability.effects.as_slice() != [expected]
            || ![
                "choice.affected_player.fixed_sacrifice",
                "permanent.sacrifice.fixed_source",
                "trigger.event.normalized_zone_change",
                "trigger.placement.apnap",
                "zone.change.destination_replacement",
                "zone.discard.fixed_random",
            ]
            .iter()
            .all(|cap| ability.has_capability(cap))
        {
            return Err(err("unsupported entry sacrifice unless random discard"));
        }
        Ok(Operation::OfferOptionalPayment {
            payer: RecipientRef::Controller,
            cost: OptionalPaymentCost::DiscardOneAtRandom,
            mandatory: false,
            then_body: vec![],
            else_body: vec![Operation::SacrificeSource],
        })
    }

    pub fn lower_opponent_entry_payment(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        _derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        use np_card_program::artifacts::{
            ApnapAction, ApnapSelection, ApnapZone, ObjectPredicate, RecipientRef,
        };
        use super::super::super::context::err;
        use serde_json::json;
        let ability = ctx
            .current_ability
            .ok_or_else(|| err("missing self-entry trigger"))?;
        ctx.require_version(6, "opponent sacrifice unless paid")?;
        let generic = map
            .get("etb_opponent_sacrifice_unless_pay")
            .and_then(|v| v.get("generic_mana_cost"))
            .and_then(Value::as_u64)
            .filter(|n| matches!(*n, 1..=3))
            .ok_or_else(|| err("unsupported opponent payment amount"))? as u16;
        let expected = json!({
            "op":"etb_opponent_sacrifice_unless_pay","etb_opponent_sacrifice_unless_pay_version":1,
            "etb_opponent_sacrifice_unless_pay":{
                "controller":"$controller","permanent_type":"permanent","generic_mana_cost":generic
            }
        });
        if ability.event != "permanent.enter.self"
            || ability.active_zone != "battlefield"
            || ability.template_id() != Some("etb-opponent-sacrifice-unless-pay-v1")
            || !targets.is_empty()
            || ability.target_schema.is_some()
            || ability.cost_schema.is_some()
            || ability.event_condition.as_ref()
                != Some(&json!({"field":"card","op":"eq","value":"$source.ref"}))
            || ability.trigger_limit.is_some()
            || !ability.handlers.is_empty()
            || !ability.modes.is_empty()
            || map != expected.as_object().unwrap()
            || ability.effects.as_slice() != [expected]
            || ![
                "choice.affected_player.fixed_sacrifice",
                "effect.choice.optional_fixed_mana_payment",
                "trigger.event.normalized_zone_change",
                "trigger.placement.apnap",
                "zone.change.destination_replacement",
            ]
            .iter()
            .all(|cap| ability.has_capability(cap))
        {
            return Err(err("unsupported opponent sacrifice unless paid"));
        }
        Ok(Operation::ChooseCardsApnap {
            selection: ApnapSelection {
                players: RecipientRef::Opponents,
                zone: ApnapZone::Battlefield,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..Default::default()
                },
                count: 1,
                count_expr: None,
                minimum: None,
                alternative_discard: None,
                hidden: false,
                action: ApnapAction::SacrificeUnlessPay { generic },
            },
        })
    }
}

// Direct re-exports from `np-lower-inst-zone-return`
pub use np_lower_inst_zone_return::zone_moves::{
    bounce_bounce_multi,
    bounce_exile_phase,
    context_return,
    context_return_reanimate_ext,
    graveyard_return_graveyard_hand_ext,
    graveyard_return_gy_exact_ops,
    graveyard_return_reanimate_gy,
    has_announced_player_graveyards,
    is_self_entry_spent_graveyard_return,
    lower_announced_player_graveyards,
    lower_battlefield_then_own_graveyard_return,
    lower_death_return_with_counter,
    lower_exile_public_graveyard_card_result,
    lower_optional_target_owner_reanimation,
    lower_reanimate_targets,
    lower_return_graveyard_to_hand,
    lower_self_combat_return_to_hand,
    lower_self_entry_spent_graveyard_return,
    lower_shuffle_into_library,
    lower_small_graveyard_creatures_then_counter,
    lower_target_permanent_shuffle_reveal,
    mixed_exile,
    put_graveyard_targets_in_library,
    reanimation,
    reanimation_reanimate_ext,
    reattachment,
    shuffle_then_owner_draw,
    stack_exile,
    tuck,
    unearth,
    uses_battlefield_then_own_graveyard_return,
    uses_graveyard_reanimation_target_group,
};

pub(crate) mod bounce {
    use super::*;
    pub use np_lower_inst_zone_return::zone_moves::bounce::lower_return_to_hand;

    pub fn lower_return_all(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_zone_return::zone_moves::bounce::lower_return_all(
            ctx,
            map,
            targets,
            derivatives,
            exile::lower_filtered_set_spec,
        )
    }
}

pub(crate) mod graveyard_return {
    use super::*;
    pub use np_lower_inst_zone_return::zone_moves::graveyard_return::{
        lower_after_surveil_creature_return,
        lower_entry_return_payment,
        lower_own_commander_return,
        lower_owned_commander_mana_value,
    };

    pub fn lower_choose_own_graveyard_return(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_zone_return::zone_moves::graveyard_return::lower_choose_own_graveyard_return(
            ctx,
            map,
            targets,
            derivatives,
            super::super::library_hand::manifest::has_optional_permanent_return,
        )
    }
}

pub fn lower_exile_public_graveyard_targets_with_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_zone_return::zone_moves::lower_exile_public_graveyard_targets_with_w7(
        ctx,
        map,
        targets,
        derivatives,
        &ZONE_REMOVAL_HOOKS,
    )
}

pub fn lower_destroy(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_zone_return::zone_moves::lower_destroy(
        ctx,
        map,
        targets,
        derivatives,
        &ZONE_RETURN_HOOKS,
    )
}

pub fn lower_destroy_all(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_zone_return::zone_moves::lower_destroy_all(
        ctx,
        map,
        targets,
        derivatives,
        &ZONE_RETURN_HOOKS,
    )
}

pub fn lower_bounce(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_zone_return::zone_moves::lower_bounce(
        ctx,
        map,
        targets,
        derivatives,
        &ZONE_REMOVAL_HOOKS,
    )
}

pub fn lower_madness_paid_return(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_zone_return::zone_moves::lower_madness_paid_return(
        ctx,
        map,
        targets,
        derivatives,
        super::super::targets::lower_targets,
    )
}

pub fn lower_exile(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_zone_return::zone_moves::lower_exile(
        ctx,
        map,
        targets,
        derivatives,
        &ZONE_REMOVAL_HOOKS,
    )
}

pub fn lower_exile_permanent(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_zone_return::zone_moves::lower_exile_permanent(
        ctx,
        map,
        targets,
        derivatives,
        &ZONE_RETURN_HOOKS,
    )
}

pub fn lower_exile_public_graveyard_card(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_zone_return::zone_moves::lower_exile_public_graveyard_card(
        ctx,
        map,
        targets,
        derivatives,
        &ZONE_REMOVAL_HOOKS,
    )
}

pub fn lower_reanimate(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_zone_return::zone_moves::lower_reanimate(
        ctx,
        map,
        targets,
        derivatives,
        &ZONE_RETURN_HOOKS,
    )
}

pub fn lower_self_zone_move(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_zone_return::zone_moves::lower_self_zone_move(
        ctx,
        map,
        targets,
        derivatives,
        &ZONE_RETURN_HOOKS,
    )
}

pub fn lower_move_public_zone_set(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_zone_return::zone_moves::lower_move_public_zone_set(
        ctx,
        map,
        targets,
        derivatives,
        &ZONE_RETURN_HOOKS,
    )
}

pub fn lower_linked_exile_return(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_zone_return::zone_moves::lower_linked_exile_return(
        ctx,
        map,
        targets,
        derivatives,
        &ZONE_RETURN_HOOKS,
    )
}

pub(crate) mod announced_move {
    use super::*;
    pub use np_lower_inst_zone_return::zone_moves::announced_move::{
        has_announced_target_move,
        is_activated_creature_return,
        is_modal_twice_x_graveyard_exile,
    };

    pub fn lower_modal_twice_x_graveyard_exile(
        ctx: &LoweringContext<'_>,
        node: &Value,
        flat: &[TargetRequirement],
        groups: &[TargetGroup],
    ) -> LoweringResult<Operation> {
        np_lower_inst_zone_return::zone_moves::announced_move::lower_modal_twice_x_graveyard_exile(
            ctx,
            node,
            flat,
            groups,
            super::super::super::targets::lower_mode_schema,
            super::super::super::costs::lower_spell_cost,
        )
    }

    pub fn lower(
        ctx: &LoweringContext<'_>,
        node: &Value,
        flat: &[TargetRequirement],
        groups: &[TargetGroup],
    ) -> LoweringResult<Operation> {
        np_lower_inst_zone_return::zone_moves::announced_move::lower(
            ctx,
            node,
            flat,
            groups,
            super::super::super::costs::lower_spell_cost,
            super::super::super::activations::verified_fixed_discard_x,
        )
    }
}

pub(crate) mod conditional {
    use super::*;
    pub use np_lower_inst_zone_removal::conditional::haunt_pair_count;

    pub fn lower_move_if_in_zone(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_zone_removal::conditional::lower_move_if_in_zone(
            ctx,
            map,
            targets,
            derivatives,
            &super::super::super::triggers::lower_trigger,
        )
    }
}

pub(crate) mod destruction {
    use super::*;
    pub use np_lower_inst_zone_removal::destruction::is_all_creature_destroy_clause;

    pub fn lower_destroy(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_zone_removal::destruction::lower_destroy(
            ctx,
            map,
            targets,
            derivatives,
            &super::super::super::tokens::lower_fixed_token,
        )
    }

    pub fn lower_destroy_all(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_zone_removal::destruction::lower_destroy_all(
            ctx,
            map,
            targets,
            derivatives,
            &super::super::super::tokens::lower_fixed_token,
        )
    }
}

pub(crate) mod destruction_removal_sac {
    use super::*;
    pub use np_lower_inst_zone_removal::destruction_removal_sac::{
        is_paid_modal_relic_destruction,
        optional_graveyard_controller_targets,
    };

    pub fn lower_paid_modal_relic_destruction(
        ctx: &LoweringContext<'_>,
        node: &Value,
        targets: &[TargetRequirement],
        groups: &[TargetGroup],
    ) -> LoweringResult<Operation> {
        np_lower_inst_zone_removal::destruction_removal_sac::lower_paid_modal_relic_destruction(
            ctx,
            node,
            targets,
            groups,
            &super::super::super::targets::lower_mode_schema,
            &super::super::super::costs::lower_spell_cost,
        )
    }

    pub fn lower_destroy_targets(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_zone_removal::destruction_removal_sac::lower_destroy_targets(
            ctx,
            map,
            targets,
            derivatives,
            &|_, _| false,
            &super::super::super::tokens::lower_fixed_token,
        )
    }

    pub fn self_prevention_suspension_price(
        ctx: &LoweringContext<'_>,
        ability: &AbilityIR,
    ) -> Option<u16> {
        np_lower_inst_zone_removal::destruction_removal_sac::self_prevention_suspension_price(
            ctx,
            ability,
            &super::super::super::activations::matches_printed_legacy_activation,
            &super::super::super::activations::printed_activation_line,
        )
    }

    pub fn lower_remove_ability_fragment_guard(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_zone_removal::destruction_removal_sac::lower_remove_ability_fragment_guard(
            ctx,
            map,
            targets,
            derivatives,
            &super::super::super::activations::matches_printed_legacy_activation,
            &super::super::super::activations::printed_activation_line,
            &super::super::super::damage_rules::lower_damage_rule,
        )
    }
}

pub(crate) mod exile {
    use super::*;
    pub use np_lower_inst_zone_removal::exile::{
        lower_exile,
        lower_filtered_set_spec,
        uses_airbend_target_group,
    };

    pub fn lower_airbend_groups(
        ctx: &LoweringContext<'_>,
        effect: &Value,
        targets: &[TargetRequirement],
        groups: &[TargetGroup],
    ) -> LoweringResult<Operation> {
        np_lower_inst_zone_removal::exile::lower_airbend_groups(
            ctx,
            effect,
            targets,
            groups,
            &super::super::super::targets::lower_targets,
        )
    }

    pub fn lower_exile_source_with_attacker(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_zone_removal::exile::lower_exile_source_with_attacker(
            ctx,
            map,
            targets,
            derivatives,
            &super::super::super::targets::lower_targets,
        )
    }

    pub fn lower_exile_public_graveyard_card_for_token(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_zone_removal::exile::lower_exile_public_graveyard_card_for_token(
            ctx,
            map,
            targets,
            derivatives,
            &super::super::super::tokens::lower_fixed_token,
        )
    }

    pub fn lower_exile_all(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_zone_removal::exile::lower_exile_all(
            ctx,
            map,
            targets,
            derivatives,
            &super::super::super::targets::lower_targets,
        )
    }

    pub fn lower_move_public_zone_set(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_zone_removal::exile::lower_move_public_zone_set(
            ctx,
            map,
            targets,
            derivatives,
            &super::mixed_exile::lower,
            &super::super::super::tokens::lower_fixed_token,
        )
    }
}

pub(crate) mod exile_exile_phase {
    pub use np_lower_inst_zone_removal::exile_exile_phase::*;
}

pub(crate) mod exile_gy_exact_ops {
    use super::*;
    pub use np_lower_inst_zone_removal::exile_gy_exact_ops::{
        lower_choose_target_player_graveyard_exile,
        lower_same_graveyard_exile_with_drain,
    };

    pub fn lower_exile_public_graveyard_card(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_zone_removal::exile_gy_exact_ops::lower_exile_public_graveyard_card(
            ctx,
            map,
            targets,
            derivatives,
            &exact_op_helpers(),
        )
    }

    pub fn lower_exile_public_graveyard_targets(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_zone_removal::exile_gy_exact_ops::lower_exile_public_graveyard_targets(
            ctx,
            map,
            targets,
            derivatives,
            &exact_op_helpers(),
            &super::super::super::tokens::lower_fixed_token,
        )
    }
}

pub(crate) mod from_hand {
    use super::*;

    pub fn lower_kicked_conditional_general(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_zone_return::zone_moves::from_hand::lower_kicked_conditional_general(
            ctx,
            map,
            targets,
            derivatives,
            super::super::super::costs::lower_spell_cost,
            super::super::lower_instruction_with_derivatives,
        )
    }
}

pub(crate) mod graveyard_exile_results {
    use super::*;
    pub use np_lower_inst_zone_return::zone_moves::graveyard_exile_results::{
        copies,
        copy_group,
        lower_copies,
        outcome,
        target_group,
    };

    pub fn lower(
        ctx: &LoweringContext<'_>,
        effect: &Value,
        flat: &[TargetRequirement],
        groups: &[TargetGroup],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_zone_return::zone_moves::graveyard_exile_results::lower(
            ctx,
            effect,
            flat,
            groups,
            derivatives,
            super::super::super::tokens::lower_fixed_token,
        )
    }
}

pub(crate) mod graveyard_history {
    use super::*;

    pub fn lower_optional_creatures_to_hand(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_zone_return::zone_moves::graveyard_history::lower_optional_creatures_to_hand(
            ctx,
            map,
            targets,
            derivatives,
            super::super::super::triggers::lower_trigger,
        )
    }
}

pub(crate) mod reanimation_reanimate_gy {
    use super::*;
    pub use np_lower_inst_zone_return::zone_moves::reanimation_reanimate_gy::is_graveyard_target;

    pub fn lower_reanimate(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_zone_return::zone_moves::reanimation_reanimate_gy::lower_reanimate(
            ctx,
            map,
            targets,
            derivatives,
            super::super::super::targets::lower_targets,
        )
    }
}

pub(crate) mod reanimation_riders {
    use super::*;
    pub use np_lower_inst_zone_return::zone_moves::reanimation_riders::is_chosen_type_finality;

    pub fn lower_suspected_return(
        ctx: &LoweringContext<'_>,
        targets: &[TargetRequirement],
        groups: &[TargetGroup],
        kind: &np_card_program::artifacts::AbilityKind,
    ) -> LoweringResult<Option<Operation>> {
        np_lower_inst_zone_return::zone_moves::reanimation_riders::lower_suspected_return(
            ctx,
            targets,
            groups,
            kind,
            super::super::super::targets::lower_targets,
        )
    }

    pub fn lower(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
    ) -> LoweringResult<Operation> {
        np_lower_inst_zone_return::zone_moves::reanimation_riders::lower(
            ctx,
            map,
            targets,
            super::super::super::targets::lower_targets,
        )
    }
}

pub(crate) mod sacrifice_removal_sac {
    use super::*;
    pub use np_lower_inst_zone_removal::sacrifice_removal_sac::{
        lower_affected_sacrifice_alternative,
        lower_upkeep_destroy_least_power_self_sac_guard,
    };

    pub fn lower_offer_optional_source_sacrifice(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_zone_removal::sacrifice_removal_sac::lower_offer_optional_source_sacrifice(
            ctx,
            map,
            targets,
            derivatives,
            &super::super::lower_instruction_with_derivatives,
            &sacrifice_opt_hooks(),
        )
    }

    pub fn lower_kicked_branch_general(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_zone_removal::sacrifice_removal_sac::lower_kicked_branch_general(
            ctx,
            map,
            targets,
            derivatives,
            &super::super::super::costs::lower_spell_cost,
            &super::super::lower_instruction_with_derivatives,
        )
    }
}

pub(crate) mod sacrifice_sacrifice_opt {
    use super::*;
    pub use np_lower_inst_zone_removal::sacrifice_sacrifice_opt::CumulativePaymentKind;

    pub fn parse_cumulative_payment(
        schema_version: u16,
        map: &Map<String, Value>,
    ) -> LoweringResult<np_lower_inst_zone_removal::sacrifice_sacrifice_opt::CumulativePaymentSpec> {
        np_lower_inst_zone_removal::sacrifice_sacrifice_opt::parse_cumulative_payment(
            schema_version,
            map,
            &sacrifice_opt_hooks(),
        )
    }

    pub fn lower_source_sacrifice_optional_payment(
        schema_version: u16,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
    ) -> LoweringResult<np_lower_inst_zone_removal::sacrifice_sacrifice_opt::SourceSacrificeOutcome> {
        np_lower_inst_zone_removal::sacrifice_sacrifice_opt::lower_source_sacrifice_optional_payment(
            schema_version,
            map,
            targets,
            &sacrifice_opt_hooks(),
        )
    }
}
