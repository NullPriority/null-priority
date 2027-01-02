//! Thin `np-rules-native` callback wiring for [`np_rules_host_actions`].

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use np_card_program::artifacts::activation::ActivationSpec;
use np_card_program::artifacts::cast_permissions::{
    AlternativeCastCondition, CastMethod, FixedAlternatePayment,
};
use np_card_program::artifacts::cost::{CostPaymentModifier, CostSlotId, CostSpec};
use np_card_program::artifacts::{
    AbilityDefinition, CardDefinition, CardFaceDefinition, CardFaceRef, ManaColor, ManaCost,
};
use np_card_program::permission_spec::static_permissions::StaticManaSpendingMode;
use np_rules_actions_casting::host as ch;
use np_rules_actions_targets::host as th;
use np_rules_host_actions::callbacks::ActionsHostCallbacks;
use np_rules_host_actions::ActionsAdapter;
use np_rules_host_events::EventsAdapter;
use np_rules_state_data::artifacts::cost::{CostDeclaration, PaidCostReceipt, PaidObjectCost};
use np_rules_state_data::artifacts::static_payment::StaticCastPaymentSource;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::events::{Event, EventId};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::scheduler::child_cast::{ChildMana, ChildQuote};
use np_rules_state_data::scheduler::{StackEntry, StackObject};
use np_rules_state_data::state::{Card, FaceState, ManaPool, ObjectRef, SeatId, StackId, State, Zone};
use np_rules_state_data::wire::{Error, Target};

use crate::game::events::host_core::RuntimeEventsCallbacks;
use crate::game::layers::CharacteristicRead;

pub(super) use np_rules_host_actions::hosts::{
    c_buyback_to_p, c_demand_to_rt, c_domain_to_p, c_draft_to_rt, c_group_to_p, c_groups_to_p,
    c_lot_to_p, c_origin_to_p, c_path_to_p, c_plan_to_p, c_price_to_p, c_prio_to_rt,
    c_progress_to_rt, c_quote_to_p, c_route_to_p, c_scope_to_p, c_spend_ctx_to_p, c_step_to_p,
    c_tctx_to_rt, c_terms_to_t, c_update_to_p, p_buyback_to_c, p_buyback_to_t, p_cast_quote_to_c,
    p_cast_quote_to_t, p_domain_to_c, p_domain_to_t, p_group_to_c, p_groups_to_c, p_lot_to_c,
    p_origin_to_c, p_plan_to_c, p_price_to_c, p_price_to_t, p_prio_to_rt, p_quote_to_c,
    p_quote_to_t, p_route_to_c, p_scope_to_c, p_spend_ctx_to_c, p_step_to_c, p_tctx_to_rt,
    p_update_to_c, p_update_to_t, p_ward_to_c, rt_draft_to_c, rt_prio_to_c, rt_prio_to_p,
    rt_progress_to_c, rt_tctx_to_c, rt_tctx_to_p, t_buyback_to_p, t_domain_to_p, t_draft_to_rt,
    t_price_to_p, t_prio_to_rt, t_terms_to_c, t_terms_to_p, t_update_to_p,
};

#[derive(Clone, Copy, Debug, Default)]
pub(crate) struct RuntimeActionsCallbacks;

pub(crate) type RuntimeActionsHost = ActionsAdapter<RuntimeActionsCallbacks>;

#[allow(non_upper_case_globals)]
pub(crate) const RuntimeActionsHost: RuntimeActionsHost =
    ActionsAdapter::new(RuntimeActionsCallbacks);

/// Adapter binding preserving the exact `RuntimeTargetsHost` symbol name.
#[allow(non_upper_case_globals)]
pub(crate) const RuntimeTargetsHost: ActionsAdapter<RuntimeActionsCallbacks> =
    ActionsAdapter::new(RuntimeActionsCallbacks);

/// Adapter binding preserving the exact `RuntimePaymentHost` symbol name.
#[allow(non_upper_case_globals)]
pub(crate) const RuntimePaymentHost: ActionsAdapter<RuntimeActionsCallbacks> =
    ActionsAdapter::new(RuntimeActionsCallbacks);

/// Adapter binding preserving the exact `RuntimeCastingHost` symbol name.
#[allow(non_upper_case_globals)]
pub(crate) const RuntimeCastingHost: ActionsAdapter<RuntimeActionsCallbacks> =
    ActionsAdapter::new(RuntimeActionsCallbacks);

#[inline]
pub(super) fn c_outcome_to_rt(o: np_rules_actions_casting::host::ActionOutcome) -> super::ActionOutcome {
    let provisional_cast = o.provisional_cast.and_then(|p| {
        p.raw
            .and_then(|raw| raw.downcast::<crate::game::scheduler::placement::ProvisionalCast>().ok())
            .and_then(|arc| std::sync::Arc::try_unwrap(arc).ok())
    });
    super::ActionOutcome {
        stack: o.stack,
        provisional_cast,
        events: o.events,
        paid_cost: o.paid_cost,
        pending_land: o.pending_land,
        note: o.note,
        wards: o.wards.into_iter().map(c_ward_to_rt).collect(),
    }
}

#[inline]
fn c_ward_to_rt(w: np_rules_actions_casting::host::PreparedWard) -> crate::game::actions::PreparedWard {
    crate::game::actions::PreparedWard {
        source: w.source,
        controller: w.controller,
        card: w.card,
        cost: w.cost,
    }
}

impl ActionsHostCallbacks for RuntimeActionsCallbacks {
    type StateHost = crate::game::state::runtime_host::RuntimeStateHost;
    type LayerHost = crate::game::layers::runtime_host::RuntimeLayerHost;
    type CombatHost = crate::game::combat::runtime_host::RuntimeCombatHost;
    type EventsCoreHost = EventsAdapter<RuntimeEventsCallbacks>;
    type EventsOccurrencesHost = EventsAdapter<RuntimeEventsCallbacks>;
    type EventsZonesHost = EventsAdapter<RuntimeEventsCallbacks>;
    type EventsDomainsHost = EventsAdapter<RuntimeEventsCallbacks>;
    type ProvisionalCast = crate::game::scheduler::placement::ProvisionalCast;

    #[inline]
    fn state_host(&self) -> &Self::StateHost {
        &crate::game::state::runtime_host::RuntimeStateHost
    }

    #[inline]
    fn layer_host(&self) -> &'static Self::LayerHost {
        &crate::game::layers::runtime_host::RuntimeLayerHost
    }

    #[inline]
    fn combat_host(&self) -> &Self::CombatHost {
        &crate::game::combat::runtime_host::RuntimeCombatHost
    }

    #[inline]
    fn events_core_host(&self) -> &Self::EventsCoreHost {
        &crate::game::events::host_core::RuntimeEventsCoreHost
    }

    #[inline]
    fn events_occurrences_host(&self) -> &Self::EventsOccurrencesHost {
        &crate::game::events::host_occurrences::RuntimeEventOccurrencesHost
    }

    #[inline]
    fn events_zones_host(&self) -> &Self::EventsZonesHost {
        &crate::game::events::host_zones::RuntimeEventsZonesHost
    }

    #[inline]
    fn events_domains_host(&self) -> &Self::EventsDomainsHost {
        &crate::game::events::host_domains::RuntimeEventsDomainsHost
    }

    fn is_state_authority(&self, state: &State) -> bool {
        state.rules_profile().edition() == crate::game::rules_profile::RulesEdition::StateAuthority
    }

    fn target_announcements_before_payment(&self, state: &State) -> bool {
        state.rules_profile().action_modes().target_announcements()
            == super::AnnouncementTiming::BeforePayment
    }

    fn blocked_by_target_prohibitions(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        source: Option<ObjectRef>,
        source_stack: Option<StackId>,
        target_card: &Card,
        target_facts: &CharacteristicFacts,
        source_facts: Option<&CharacteristicFacts>,
    ) -> Result<bool, Error> {
        let frame = CharacteristicRead::new(state, catalog);
        crate::game::artifacts::target_prohibition::blocked_by_target_prohibitions(
            state,
            &frame,
            super::TargetContext {
                actor,
                source,
                source_stack,
            },
            target_card,
            target_facts,
            source_facts,
        )
    }

    fn validate_life_payment_receipt(
        &self,
        receipt: &PaidCostReceipt,
        cost: Option<&CostSpec>,
    ) -> Result<u32, Error> {
        receipt.validate_life_payment_receipt(cost)
    }

    fn validate_required_colored_mana(
        &self,
        spent: ManaPool,
        declaration: &CostDeclaration,
        cost: Option<&CostSpec>,
    ) -> Result<(), Error> {
        crate::game::artifacts::cost::validate_required_colored_mana(spent, declaration, cost)
    }

    fn validate_paid_cost_for(
        &self,
        receipt: &PaidCostReceipt,
        cost: Option<&CostSpec>,
    ) -> Result<(), Error> {
        receipt.validate_for(cost)
    }

    fn checked_addon_count(
        &self,
        receipt: &PaidCostReceipt,
        cost: Option<&CostSpec>,
        slot: CostSlotId,
    ) -> Result<u32, Error> {
        receipt.checked_addon_count(cost, slot)
    }

    fn spell_ability<'a>(
        &self,
        definition: &'a CardDefinition,
    ) -> Option<&'a AbilityDefinition> {
        definition.spell_ability()
    }

    fn bound_fixed_alternate<'a>(
        &self,
        definition: &'a CardDefinition,
        spell: &'a AbilityDefinition,
    ) -> Option<(&'a AlternativeCastCondition, &'a FixedAlternatePayment)> {
        crate::game::artifacts::cast_permissions::bound_fixed_alternate(definition, spell)
    }

    fn graveyard_payment<'a>(
        &self,
        definition: &'a CardDefinition,
        spell: &'a AbilityDefinition,
    ) -> Option<(ManaCost, u32, Option<CardFaceDefinition>, Option<ActivationSpec>)> {
        crate::game::artifacts::cast_permissions::graveyard_payment(definition, spell)
            .map(|(mana, amount, _, _)| (mana.unwrap_or(ManaCost { generic: 0, colored: [0; 6] }), amount, None, None))
    }

    fn effects_cause(&self, entry: &StackEntry) -> Option<EventId> {
        crate::game::effects::cause(entry)
    }

    fn effects_payment_modifiers(
        &self,
        state: &State,
        actor: SeatId,
        authored: Option<&CostSpec>,
    ) -> Vec<CostPaymentModifier> {
        crate::game::effects::spell_grants::payment_modifiers(state, actor, authored)
    }

    fn effects_active_static_payment_grants(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        card: &Card,
        face: FaceState,
        method: CastMethod,
    ) -> Result<Vec<StaticCastPaymentSource>, Error> {
        crate::game::effects::static_payment::active_grants(state, catalog, actor, card, face, method)
    }

    fn effects_controller_at_payment(
        &self,
        state: &State,
        at: EventId,
        source: ObjectRef,
    ) -> Option<SeatId> {
        crate::game::effects::static_payment::controller_at_payment(state, at, source)
    }

    fn effects_static_payment_record_paid(
        &self,
        state: &mut State,
        actor: SeatId,
        spell: ObjectRef,
        ability: &str,
        arrival_event: EventId,
        static_payments: &[StaticCastPaymentSource],
        cost: Option<&CostSpec>,
        paid_modifiers: &[PaidObjectCost],
        convoke: &[(ObjectRef, Option<ManaColor>)],
    ) -> Result<(), Error> {
        crate::game::effects::static_payment::record_paid(
            state,
            actor,
            spell,
            ability,
            arrival_event,
            static_payments,
            cost,
            paid_modifiers,
            convoke,
        )
    }

    fn effects_is_hand_channel_damage_x(&self, ability: &AbilityDefinition) -> bool {
        crate::game::effects::admission::is_hand_channel_damage_x(ability)
    }

    fn effects_temporary_activation_def<'a>(
        &self,
        catalog: &'a Catalog,
        ability: &str,
    ) -> Option<&'a AbilityDefinition> {
        crate::game::effects::temporary_activation::definition(catalog, ability)
    }

    fn effects_temporary_activation_active<'a>(
        &self,
        state: &State,
        catalog: &'a Catalog,
        source: ObjectRef,
    ) -> Result<Vec<&'a AbilityDefinition>, Error> {
        crate::game::effects::temporary_activation::active(state, catalog, source)
    }

    fn effects_can_activate_equip_at_instant(
        &self,
        state: &State,
        controller: SeatId,
        permissions: &[ch::StaticPermissionSource],
    ) -> bool {
        let mapped: Vec<_> = permissions
            .iter()
            .map(|p| crate::game::effects::static_permissions::StaticPermissionSource {
                source: p.source,
                controller: p.controller,
                permission: p.permission.clone(),
            })
            .collect();
        crate::game::effects::static_permissions::can_activate_equip_at_instant(
            state, controller, &mapped,
        )
    }

    fn effects_can_play_land_from_own_graveyard(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        permissions: &[ch::StaticPermissionSource],
    ) -> bool {
        let mapped: Vec<_> = permissions
            .iter()
            .map(|p| crate::game::effects::static_permissions::StaticPermissionSource {
                source: p.source,
                controller: p.controller,
                permission: p.permission.clone(),
            })
            .collect();
        crate::game::effects::static_permissions::can_play_land_from_own_graveyard(
            state, catalog, actor, source, &mapped,
        )
    }

    fn effects_can_play_forest_from_own_graveyard(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
    ) -> Result<bool, Error> {
        crate::game::effects::action_permission_rules::can_play_forest_from_own_graveyard(
            state, catalog, actor, source,
        )
    }

    fn effects_has_battlefield_top_library_land_action_permission(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
    ) -> Result<bool, Error> {
        crate::game::effects::action_permission_rules::has_battlefield_top_library_land_action_permission(
            state, catalog, actor,
        )
    }

    fn effects_has_battlefield_top_library_spell_permission(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        face: CardFaceRef<'_>,
    ) -> Result<bool, Error> {
        crate::game::effects::action_permission_rules::has_battlefield_top_library_spell_permission(
            state, catalog, actor, face,
        )
    }

    fn effects_may_play_own_discarded_land(
        &self,
        state: &State,
        printed: &CardDefinition,
        actor: SeatId,
        source: ObjectRef,
    ) -> bool {
        crate::game::effects::static_permissions::may_play_own_discarded_land(
            state, printed, actor, source,
        )
    }

    fn effects_effective_tap_mana_multiplier(
        &self,
        state: &State,
        actor: SeatId,
        is_basic_land: bool,
        permissions: &[ch::StaticPermissionSource],
    ) -> Result<u32, Error> {
        let mapped: Vec<_> = permissions
            .iter()
            .map(|p| crate::game::effects::static_permissions::StaticPermissionSource {
                source: p.source,
                controller: p.controller,
                permission: p.permission.clone(),
            })
            .collect();
        crate::game::effects::static_permissions::effective_tap_mana_multiplier(
            state,
            actor,
            is_basic_land,
            &mapped,
        )
    }

    fn effects_static_mana_spending_modes(
        &self,
        state: &State,
        actor: SeatId,
        permissions: &[ch::StaticPermissionSource],
    ) -> Vec<StaticManaSpendingMode> {
        let mapped: Vec<_> = permissions
            .iter()
            .map(|p| crate::game::effects::static_permissions::StaticPermissionSource {
                source: p.source,
                controller: p.controller,
                permission: p.permission.clone(),
            })
            .collect();
        crate::game::effects::static_permissions::static_mana_spending_modes(
            state, actor, &mapped,
        )
    }

    fn effects_can_activate_controlled_creature_as_haste(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
    ) -> Result<bool, Error> {
        crate::game::effects::action_permission_rules::can_activate_controlled_creature_as_haste(
            state, catalog, actor,
        )
    }

    fn effects_controlled_planeswalker_loyalty_cap(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
    ) -> Result<u32, Error> {
        crate::game::effects::action_permission_rules::controlled_planeswalker_loyalty_cap(
            state, catalog, actor,
        )
    }

    fn effects_source_has_self_loyalty_instant(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
    ) -> Result<bool, Error> {
        crate::game::effects::action_permission_rules::source_has_self_loyalty_instant(
            state, catalog, source,
        )
    }

    fn effects_cast_prohibition(
        &self,
        world: &ch::CastRuleWorld,
        caster: SeatId,
        spell: &ch::SpellQueryView,
        x_value: Option<u32>,
        x_unannounced: bool,
    ) -> Option<ch::CastProhibitionReason> {
        let rt_world = crate::game::effects::cast_permissions::CastRuleWorld {
            rules: world
                .rules
                .iter()
                .map(|r| crate::game::effects::cast_permissions::StaticCastRule {
                    kind: r.kind,
                    player_scope: r.player_scope,
                    spell_queries: r.spell_queries.clone(),
                    condition: r.condition,
                    origin_zones: r.origin_zones.clone(),
                    maximum_per_turn: r.maximum_per_turn,
                    chosen_name: r.chosen_name,
                    affects_abilities: r.affects_abilities,
                    required_enchant_spec: r.required_enchant_spec.clone(),
                    player_restriction: r.player_restriction,
                    linked_exile_names: r.linked_exile_names.clone(),
                    source: r.source,
                    source_controller: r.source_controller,
                    source_tapped: r.source_tapped,
                    source_chosen_name: r.source_chosen_name.clone(),
                    source_attached_player: r.source_attached_player,
                    source_attached_creature: r.source_attached_creature,
                })
                .collect(),
            active_seats: world.active_seats.clone(),
            active_player: world.active_player,
            step: world.step,
            intrinsic_split_second_active: world.intrinsic_split_second_active,
            spell_cast_history: world
                .spell_cast_history
                .iter()
                .map(|e| crate::game::effects::cast_permissions::SpellCastHistoryEvent {
                    actor: e.actor,
                    object: e.object,
                    types: e.types.clone(),
                    mana_value: e.mana_value,
                })
                .collect(),
            attacked_players_this_turn: world.attacked_players_this_turn.clone(),
            sorcery_timing_seats: world.sorcery_timing_seats.clone(),
            land_counts: world.land_counts.clone(),
        };
        let rt_spell = crate::game::effects::cast_permissions::SpellQueryView {
            printed_name: spell.printed_name.clone(),
            announced_face_name: spell.announced_face_name.clone(),
            face_down: spell.face_down,
            types: spell.types.clone(),
            subtypes: spell.subtypes.clone(),
            colors: spell.colors.clone(),
            legendary: spell.legendary,
            origin_zone: spell.origin_zone,
            base_mana_value: spell.base_mana_value,
            mana_value_per_x: spell.mana_value_per_x,
            enchant_spec: spell.enchant_spec.clone(),
            effective_power: spell.effective_power,
            alternate_rules_names: spell.alternate_rules_names.clone(),
        };
        crate::game::effects::cast_permissions::cast_prohibition(
            &rt_world,
            caster,
            &rt_spell,
            x_value,
            x_unannounced,
        )
        .map(|r| match r {
            crate::game::effects::cast_permissions::CastProhibitionReason::SplitSecond => {
                ch::CastProhibitionReason::SplitSecond
            }
            crate::game::effects::cast_permissions::CastProhibitionReason::StaticCastProhibition => {
                ch::CastProhibitionReason::StaticCastProhibition
            }
            crate::game::effects::cast_permissions::CastProhibitionReason::StaticCastLimit => {
                ch::CastProhibitionReason::StaticCastLimit
            }
        })
    }

    fn effects_cast_timing_query(
        &self,
        world: &ch::CastRuleWorld,
        caster: SeatId,
        spell: &ch::SpellQueryView,
    ) -> bool {
        let rt_world = crate::game::effects::cast_permissions::CastRuleWorld {
            rules: world
                .rules
                .iter()
                .map(|r| crate::game::effects::cast_permissions::StaticCastRule {
                    kind: r.kind,
                    player_scope: r.player_scope,
                    spell_queries: r.spell_queries.clone(),
                    condition: r.condition,
                    origin_zones: r.origin_zones.clone(),
                    maximum_per_turn: r.maximum_per_turn,
                    chosen_name: r.chosen_name,
                    affects_abilities: r.affects_abilities,
                    required_enchant_spec: r.required_enchant_spec.clone(),
                    player_restriction: r.player_restriction,
                    linked_exile_names: r.linked_exile_names.clone(),
                    source: r.source,
                    source_controller: r.source_controller,
                    source_tapped: r.source_tapped,
                    source_chosen_name: r.source_chosen_name.clone(),
                    source_attached_player: r.source_attached_player,
                    source_attached_creature: r.source_attached_creature,
                })
                .collect(),
            active_seats: world.active_seats.clone(),
            active_player: world.active_player,
            step: world.step,
            intrinsic_split_second_active: world.intrinsic_split_second_active,
            spell_cast_history: world
                .spell_cast_history
                .iter()
                .map(|e| crate::game::effects::cast_permissions::SpellCastHistoryEvent {
                    actor: e.actor,
                    object: e.object,
                    types: e.types.clone(),
                    mana_value: e.mana_value,
                })
                .collect(),
            attacked_players_this_turn: world.attacked_players_this_turn.clone(),
            sorcery_timing_seats: world.sorcery_timing_seats.clone(),
            land_counts: world.land_counts.clone(),
        };
        let rt_spell = crate::game::effects::cast_permissions::SpellQueryView {
            printed_name: spell.printed_name.clone(),
            announced_face_name: spell.announced_face_name.clone(),
            face_down: spell.face_down,
            types: spell.types.clone(),
            subtypes: spell.subtypes.clone(),
            colors: spell.colors.clone(),
            legendary: spell.legendary,
            origin_zone: spell.origin_zone,
            base_mana_value: spell.base_mana_value,
            mana_value_per_x: spell.mana_value_per_x,
            enchant_spec: spell.enchant_spec.clone(),
            effective_power: spell.effective_power,
            alternate_rules_names: spell.alternate_rules_names.clone(),
        };
        crate::game::effects::cast_permissions::cast_timing_query(&rt_world, caster, &rt_spell)
    }

    fn effects_turn_manifested_face_up(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
    ) -> Result<(), Error> {
        crate::game::effects::manifest::turn_manifested_face_up(state, catalog, actor, source)
            .map_err(Error::from)
    }

    fn scheduler_active_player(&self, state: &State) -> SeatId {
        crate::game::scheduler::active_player(state)
    }

    fn scheduler_announced_x(
        &self,
        catalog: &Catalog,
        state: &State,
        entry: &StackEntry,
    ) -> Option<u32> {
        crate::game::scheduler::copied_choices::announced_x(catalog, state, entry)
    }

    fn scheduler_validate_locked_allocation(
        &self,
        targets: &[Target],
        minimum: usize,
        maximum: usize,
        quantity: th::QuantityRule,
        selected: &[th::AllocatedTarget],
        completeness: th::ReplyCompleteness,
    ) -> Result<th::AllocationProgress, Error> {
        use crate::game::scheduler::locked_allocation as la;
        let q = match quantity {
            th::QuantityRule::Divide { total } => la::QuantityRule::Divide { total },
            th::QuantityRule::PerTarget { amount } => la::QuantityRule::PerTarget { amount },
        };
        let sel: Vec<_> = selected
            .iter()
            .map(|a| la::AllocatedTarget {
                target: a.target.clone(),
                amount: a.amount,
            })
            .collect();
        let comp = match completeness {
            th::ReplyCompleteness::Prefix => {
                crate::game::scheduler::replies::ReplyCompleteness::Prefix
            }
            th::ReplyCompleteness::Complete => {
                crate::game::scheduler::replies::ReplyCompleteness::Complete
            }
        };
        let prog = la::validate_locked_allocation(
            la::IssuedAllocation {
                targets,
                minimum,
                maximum,
                quantity: q,
            },
            &sel,
            comp,
        )?;
        Ok(th::AllocationProgress {
            remaining_amount: prog.remaining_amount,
            remaining_required_targets: prog.remaining_required_targets,
            can_finish: prog.can_finish,
        })
    }

    fn scheduler_priority_window_clock(&self, state: &State) -> ch::WindowTime {
        let clock = crate::game::scheduler::priority_window_clock(state);
        ch::WindowTime {
            turn: state.turn_sequence(),
            priority_epoch: clock.priority_epoch,
        }
    }

    fn scheduler_upkeep_completed(&self, state: &State) -> Option<bool> {
        crate::game::scheduler::turn::upkeep_completed(state)
    }

    fn scheduler_suspend_hand_timing(
        &self,
        catalog: &Catalog,
        state: &State,
        actor: SeatId,
        source: ObjectRef,
    ) -> Result<bool, Error> {
        crate::game::scheduler::suspend::hand_timing(catalog, state, actor, source)
    }

    fn scheduler_suspend_finish_exile(
        &self,
        catalog: &Catalog,
        state: &mut State,
        actor: SeatId,
        exile: ObjectRef,
        event: EventId,
    ) -> Result<(), Error> {
        crate::game::scheduler::suspend::finish_exile(catalog, state, actor, exile, event)
    }

    fn scheduler_suspend_valid_live_count(&self, state: &State, object: ObjectRef) -> bool {
        crate::game::scheduler::suspend::valid_live_count(state, object)
    }

    fn scheduler_validate_child_cast_receipt(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        origin: Zone,
    ) -> Result<(), Error> {
        crate::game::scheduler::child_cast::validate_receipt(state, catalog, entry, origin)
    }

    fn scheduler_begin_cast_placement(
        &self,
        state: &mut State,
        object: StackObject,
        declaration: &CostDeclaration,
        default_destination: Zone,
        arrival_event: EventId,
        child: Option<&ChildQuote>,
    ) -> Result<(Self::ProvisionalCast, StackId, EventId), Error> {
        let provisional = crate::game::scheduler::begin_cast_placement(
            state,
            object,
            declaration,
            default_destination,
            arrival_event,
            child,
        )?;
        let (id, placement) = (provisional.id(), provisional.placement_event());
        Ok((provisional, id, placement))
    }

    fn scheduler_provisional_ids(&self, provisional: &Self::ProvisionalCast) -> (StackId, EventId) {
        (provisional.id(), provisional.placement_event())
    }

    fn scheduler_emit_commander_flashback_locked(
        &self,
        state: &mut State,
        seat: SeatId,
        spell: ObjectRef,
        colored: [u32; 6],
        generic: u64,
    ) -> Result<(), Error> {
        crate::game::events::emit(
            state,
            crate::game::events::EventKind::Scheduler(
                crate::game::scheduler::SchedulerEvent::CommanderFlashbackLocked {
                    seat,
                    spell,
                    colored,
                    generic,
                },
            ),
        )?;
        Ok(())
    }

    fn scheduler_current_turn_events(&self, state: &State) -> Result<Vec<Event>, Error> {
        Ok(crate::game::events::journal(state)
            .iter()
            .rev()
            .take_while(|event| {
                !matches!(
                    event.kind,
                    crate::game::events::EventKind::Scheduler(
                        crate::game::scheduler::SchedulerEvent::TurnBegan { .. }
                    )
                )
            })
            .cloned()
            .collect())
    }

    fn scheduler_child_cipher_creation_event(
        &self,
        child: &ChildQuote,
        catalog: &Catalog,
        state: &State,
    ) -> Result<Option<EventId>, Error> {
        child.cipher_creation_event(catalog, state)
    }

    fn scheduler_child_validate_arrival(
        &self,
        child: &ChildQuote,
        catalog: &Catalog,
        state: &State,
        event: EventId,
        object: ObjectRef,
    ) -> Result<(), Error> {
        child.validate_arrival(catalog, state, event, object)
    }

    fn scheduler_child_parent_id(&self, child: &ChildQuote) -> StackId {
        child.parent_id()
    }

    fn scheduler_child_mana(&self, child: &ChildQuote) -> ChildMana {
        child.mana()
    }

    fn scheduler_child_permits_foreign_exile(&self, mana: ChildMana) -> bool {
        mana.permits_foreign_exile()
    }

    fn events_departure<'a>(
        &self,
        state: &'a State,
        reference: ObjectRef,
    ) -> Option<&'a np_rules_state_data::events::DepartureReceipt> {
        crate::game::events::departure(state, reference)
    }

    fn events_paid_departure<'a>(
        &self,
        state: &'a State,
        reference: ObjectRef,
        event: EventId,
        payer: SeatId,
        ability: &str,
        slot: CostSlotId,
        kind: np_rules_state_data::events::PaidDepartureKind,
    ) -> Result<&'a np_rules_state_data::events::DepartureReceipt, np_rules_state_data::events::EventError> {
        crate::game::events::paid_departure(state, reference, event, payer, ability, slot, kind)
    }

    fn events_paid_selected_departure<'a>(
        &self,
        state: &'a State,
        reference: ObjectRef,
        event: EventId,
        payer: SeatId,
        ability: &str,
        slot: CostSlotId,
        occurrence: u16,
        kind: np_rules_state_data::events::PaidDepartureKind,
    ) -> Result<&'a np_rules_state_data::events::DepartureReceipt, np_rules_state_data::events::EventError> {
        crate::game::events::paid_selected_departure(state, reference, event, payer, ability, slot, occurrence, kind)
    }

    fn events_publish_effect_discard(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        owner: SeatId,
        arrivals: &[np_rules_state_data::events::ZoneArrival],
        cause: Option<EventId>,
    ) -> Result<Option<EventId>, np_rules_state_data::events::EventError> {
        crate::game::events::publish_effect_discard(state, catalog, actor, owner, arrivals, cause)
    }

    fn events_publish_hand_disclosure(
        &self,
        state: &mut State,
        cause: Option<EventId>,
        kind: np_rules_state_data::events::EventKind,
    ) -> Result<EventId, np_rules_state_data::events::EventError> {
        crate::game::events::publish_hand_disclosure(state, cause, kind)
    }

    fn events_publish_library_result(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        library_owner: SeatId,
        kind: np_rules_state_data::events::library_results::LibraryActionKind,
        cause: Option<EventId>,
    ) -> Result<EventId, np_rules_state_data::events::EventError> {
        crate::game::events::publish_library_result(
            state,
            catalog,
            crate::game::events::CommittedLibraryAction {
                actor,
                library_owner,
                kind,
                cause,
            },
        )
    }
}
