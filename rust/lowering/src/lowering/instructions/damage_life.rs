//! Thin adapter forwarding `instructions::damage_life::*` into `np-lower-inst-damage`.

use np_card_program::artifacts::action_targets::{TargetGroup, TargetRequirement};
use np_card_program::artifacts::instruction::Operation;
use np_card_program::artifacts::TokenDefinition;
use serde_json::{Map, Value};

use super::super::context::{LoweringContext, LoweringResult};
use super::super::input::AbilityIR;

fn convert_damage_source_spec(
    spec: np_lower_choose_option::damage_source::ChooseDamageSourceSpec,
) -> np_lower_inst_damage::ChooseDamageSourceSpec {
    use np_lower_choose_option::damage_source as src;
    use np_lower_inst_damage as dst;
    let source_predicate = match spec.source_predicate {
        src::DamageSourcePredicateSpec::FilterObject(f) => {
            dst::DamageSourcePredicateSpec::FilterObject(dst::DamageSourceFilterPredicateSpec {
                colors_all: f.colors_all,
                colors_any: f.colors_any,
                controller: f.controller,
                exclude_ref: f.exclude_ref,
                excluded_types: f.excluded_types,
                include_phased_out: f.include_phased_out,
                keywords_all: f.keywords_all,
                known_to_actor: f.known_to_actor,
                owner: f.owner,
                subtypes_all: f.subtypes_all,
                supertypes_all: f.supertypes_all,
                tapped: f.tapped,
                token: f.token,
                types_all: f.types_all,
                types_any: f.types_any,
                zones: f.zones,
            })
        }
        src::DamageSourcePredicateSpec::EntryDesignation(d) => {
            dst::DamageSourcePredicateSpec::EntryDesignation(
                dst::SourceEntryDesignationPredicateSpec {
                    designation: d.designation,
                    kind: d.kind,
                    schema_version: d.schema_version,
                },
            )
        }
    };
    let outcome = match spec.outcome {
        src::ChooseDamageSourceOutcomeSpec::Shield(s) => {
            let mode = match s.mode {
                src::DamageShieldModeSpec::NextInstance => dst::DamageShieldModeSpec::NextInstance,
                src::DamageShieldModeSpec::All => dst::DamageShieldModeSpec::All,
                src::DamageShieldModeSpec::Amount(n) => dst::DamageShieldModeSpec::Amount(n),
            };
            dst::ChooseDamageSourceOutcomeSpec::Shield(dst::DamagePreventionShieldSpec {
                op: s.op,
                source: s.source,
                subject: s.subject,
                duration: s.duration,
                mode,
                subject_binding_version: s.subject_binding_version,
                aftermath: s.aftermath,
                triggered_ability: s.triggered_ability,
            })
        }
        src::ChooseDamageSourceOutcomeSpec::Redirection(r) => {
            dst::ChooseDamageSourceOutcomeSpec::Redirection(dst::DamageRedirectionSpec {
                op: r.op,
                source: r.source,
                subject: r.subject,
                destination: r.destination,
                duration: r.duration,
                chosen_source_redirection_version: r.chosen_source_redirection_version,
            })
        }
    };
    dst::ChooseDamageSourceSpec {
        op: spec.op,
        prompt: spec.prompt,
        source_predicate,
        outcome,
    }
}

fn is_boast_sac_another_artifact_or_creature_cost(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<bool> {
    use np_card_program::artifacts::{CardType, ObjectPredicate};
    use np_card_program::artifacts::cost::ObjectCost;
    use np_card_program::artifacts::selected_cost::{PayerAccess, SelectedOperation, SourceRelation};
    let Some(spec) = super::super::activations::lower_object_costs(ctx, ability)? else {
        return Ok(false);
    };
    Ok(matches!(
        spec.objects.as_slice(),
        [ObjectCost::Selected { term }]
            if term.operation == SelectedOperation::Sacrifice
                && term.access == PayerAccess::ControlledBattlefield
                && term.source_relation == SourceRelation::Another
                && term.count == 1
                && term.predicate.as_ref().is_some_and(|p| p == &ObjectPredicate {
                    zones: vec![np_game_types::object::Zone::Battlefield],
                    types_any: vec![CardType::Artifact, CardType::Creature],
                    ..Default::default()
                })
    ))
}

fn lower_life_gain_w8_fallback(
    schema_version: u16,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Option<Operation>> {
    match np_lower_inst_damage::life_changes_mill_draw_life::lower_life_gain_w8(
        schema_version,
        map,
        targets,
        |raw, label| life_changes::reject_unrepresented_amount_kind(raw, label),
    ) {
        Ok(np_lower_inst_damage::life_changes_mill_draw_life::LifeGainW8Outcome::Lowered(op)) => {
            Ok(Some(op))
        }
        Ok(
            np_lower_inst_damage::life_changes_mill_draw_life::LifeGainW8Outcome::NeedsRuntimeVariant(
                _,
            ),
        )
        | Err(_) => Ok(None),
    }
}

pub(crate) const DAMAGE_LIFE_HOOKS: np_lower_inst_damage::DamageLifeHooks =
    np_lower_inst_damage::DamageLifeHooks {
        helpers: super::helpers::INST_HELPER_HOOKS,
        triggers: super::super::triggers::TRIGGER_HOOKS,
        is_boast_sac_another_artifact_or_creature_cost,
        has_loyalty_x: super::super::activations::has_loyalty_x,
        verified_hand_channel_x: super::super::activations::verified_hand_channel_x,
        current_opponent_own_library_search: super::super::current_opponent_own_library_search,
        parse_choose_damage_source_v6: |schema_version, map| {
            super::super::choose_option::damage_source::parse_choose_damage_source_v6(
                schema_version,
                map,
            )
            .map(convert_damage_source_spec)
        },
        lower_whole_hand_then_fixed_draw:
            super::super::choose_option::selected_players::lower_whole_hand_then_fixed_draw,
        shuffle_then_owner_draw: super::zone_moves::shuffle_then_owner_draw,
        is_graveyard_target: super::zone_moves::reanimation_reanimate_gy::is_graveyard_target,
        uses_paired_death_counter_loss:
            super::library_hand::draw::uses_paired_death_counter_loss,
        lower_paired_death_counter_loss:
            super::library_hand::draw::lower_paired_death_counter_loss,
        lower_die_draw: super::library_hand::persistent_hand_size::lower_die_draw,
        uses_source_death_counter: super::library_hand::draw::uses_source_death_counter,
        lower_draw_w9: super::library_hand::draw::lower_draw_w9,
        lower_draw_each_player_w9: super::library_hand::draw::lower_draw_each_player_w9,
        lower_life_gain_w8_fallback,
        matches_printed_legacy_activation:
            super::super::activations::matches_printed_legacy_activation,
        printed_activation_line: super::super::activations::printed_activation_line,
        lower_fixed_token: super::super::tokens::lower_fixed_token,
    };

pub use np_lower_inst_damage::{
    allocated_damage,
    allocated_damage_damage_combat,
    announced_quantities,
    conditional_damage,
    creature_power,
    creature_power_power_damage_ext,
    death_power,
    entrant_damage_cohort,
    entry_party_drain,
    grouped_drain,
    life_changes_life,
    life_changes_mill_draw_life,
    lower_draw_reveal_discard_nonland,
    lower_enchanted_fight,
    lower_optional_blocked_attacker_damage,
    lower_token_or_planeswalker_damage,
    printed_token_or_planeswalker_damage,
    resolve_target_group_slot_ref,
    targeted_damage_damage_ext,
    targeted_damage_scoped_damage,
};

pub fn implicit_combat_damage_target(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> Option<TargetRequirement> {
    np_lower_inst_damage::implicit_combat_damage_target(ctx, ability, &DAMAGE_LIFE_HOOKS)
}

pub fn lower_combat_damage_and_source_untap_lock(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_damage::lower_combat_damage_and_source_untap_lock(
        ctx,
        map,
        targets,
        derivatives,
        &DAMAGE_LIFE_HOOKS,
    )
}

pub fn lower_damage(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_damage::lower_damage(ctx, map, targets, derivatives, &DAMAGE_LIFE_HOOKS)
}

pub fn lower_damage_batch(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_damage::lower_damage_batch(ctx, map, targets, derivatives, &DAMAGE_LIFE_HOOKS)
}

pub fn lower_damage_fixed_set(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_damage::lower_damage_fixed_set(
        ctx,
        map,
        targets,
        derivatives,
        &DAMAGE_LIFE_HOOKS,
    )
}

pub fn lower_creature_power_damage(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_damage::lower_creature_power_damage(
        ctx,
        map,
        targets,
        derivatives,
        &DAMAGE_LIFE_HOOKS,
    )
}

pub fn lower_life(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_damage::lower_life(ctx, map, targets, derivatives, &DAMAGE_LIFE_HOOKS)
}

pub fn lower_lose_life(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_damage::lower_lose_life(ctx, map, targets, derivatives, &DAMAGE_LIFE_HOOKS)
}

pub fn lower_life_batch(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_damage::lower_life_batch(ctx, map, targets, derivatives, &DAMAGE_LIFE_HOOKS)
}

pub fn lower_drain_opponent(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_damage::lower_drain_opponent(ctx, map, targets, derivatives, &DAMAGE_LIFE_HOOKS)
}

pub fn lower_draw(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_damage::lower_draw(ctx, map, targets, derivatives, &DAMAGE_LIFE_HOOKS)
}

pub fn lower_draw_each_player(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_damage::lower_draw_each_player(
        ctx,
        map,
        targets,
        derivatives,
        &DAMAGE_LIFE_HOOKS,
    )
}

pub fn lower_choose_damage_source(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_damage::lower_choose_damage_source(
        ctx,
        map,
        targets,
        derivatives,
        &DAMAGE_LIFE_HOOKS,
    )
}

pub(crate) mod life_changes {
    use super::*;
    pub use np_lower_inst_damage::life_changes::reject_unrepresented_amount_kind;

    pub fn lower_dynamic_amount(
        ctx: &LoweringContext<'_>,
        targets: &[TargetRequirement],
        raw: &Value,
        label: &str,
    ) -> LoweringResult<np_card_program::artifacts::quantity::AmountExpr> {
        np_lower_inst_damage::life_changes::lower_dynamic_amount(
            ctx,
            targets,
            raw,
            label,
            super::super::zone_moves::reanimation_reanimate_gy::is_graveyard_target,
        )
    }
}

pub(crate) mod recipient_sets {
    use super::*;
    pub use np_lower_inst_damage::recipient_sets::{
        attacking_creature_drain_target,
        lower_attacking_creature_drain,
    };

    pub fn lower_selected_player_gain(
        ctx: &LoweringContext<'_>,
        effect: &Value,
        targets: &[TargetRequirement],
        groups: &[TargetGroup],
    ) -> LoweringResult<Operation> {
        np_lower_inst_damage::recipient_sets::lower_selected_player_gain(
            ctx,
            effect,
            targets,
            groups,
            &DAMAGE_LIFE_HOOKS,
        )
    }
}

pub(crate) mod scoped_damage {
    use super::*;
    pub use np_lower_inst_damage::scoped_damage::lower_modal_fixed_roles;

    pub fn lower_bounded_spell_x_damage(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        groups: &[TargetGroup],
    ) -> LoweringResult<Operation> {
        np_lower_inst_damage::scoped_damage::lower_bounded_spell_x_damage(
            ctx,
            map,
            targets,
            groups,
            &DAMAGE_LIFE_HOOKS,
        )
    }

    pub fn lower_damage_batch_w9(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_damage::scoped_damage::lower_damage_batch_w9(
            ctx,
            map,
            targets,
            derivatives,
            &DAMAGE_LIFE_HOOKS,
        )
    }
}
