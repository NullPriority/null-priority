//! Generic forwarding facades over [`np_rules_actions_targets`],
//! [`np_rules_actions_payment`], and [`np_rules_actions_casting`],
//! parameterized by `C: ActionsHostCallbacks`.
//!
//! Keeps `np-rules-native`'s `game::actions` submodules thin one-line
//! delegations while centralizing host-frame wrapping and cross-crate type
//! conversions in `np-rules-host-actions`.

use crate::{ActionsAdapter, ActionsHostCallbacks};

pub mod targets {
    use super::{ActionsAdapter, ActionsHostCallbacks};
    use np_card_program::artifacts::{AbilityDefinition, TargetRequirement};
    use np_rules_actions_targets::actions::targets::{self as inner, TargetContext};
    use np_rules_state_data::artifacts::Catalog;
    use np_rules_state_data::events::Trigger;
    use np_rules_state_data::state::State;
    use np_rules_state_data::wire::{ChoiceSlot, Error, Selection, Target};

    #[inline]
    pub fn bind_copy_announced_target(
        requirement: &TargetRequirement,
        x: u32,
    ) -> TargetRequirement {
        inner::bind_copy_announced_target(requirement, x)
    }

    #[inline]
    pub fn target_is_legal<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
        context: TargetContext,
        requirement: &TargetRequirement,
        target: &Target,
    ) -> Result<bool, Error> {
        inner::target_is_legal(host, state, catalog, context, requirement, target)
    }

    #[inline]
    pub fn count_legal_targets<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
        context: TargetContext,
        requirement: &TargetRequirement,
    ) -> Result<usize, Error> {
        inner::count_legal_targets(host, state, catalog, context, requirement)
    }

    #[inline]
    pub fn legal_target_candidates<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
        context: TargetContext,
        requirement: &TargetRequirement,
    ) -> Result<Vec<Target>, Error> {
        inner::legal_target_candidates(host, state, catalog, context, requirement)
    }

    #[inline]
    pub fn trigger_target_slots<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
        ability: &AbilityDefinition,
    ) -> Result<Option<Vec<ChoiceSlot>>, Error> {
        inner::trigger_target_slots(host, state, catalog, trigger, ability)
    }

    #[inline]
    pub fn announced_targets<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
        context: TargetContext,
        ability: &AbilityDefinition,
        selection: &Selection,
    ) -> Result<Vec<Target>, Error> {
        inner::announced_targets(host, state, catalog, context, ability, selection)
    }

    #[inline]
    pub fn quoted_x_slots<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        frame_state: &State,
        frame_catalog: &Catalog,
        context: TargetContext,
        requirements: &[TargetRequirement],
        prefix: &Selection,
    ) -> Result<Option<Vec<ChoiceSlot>>, Error> {
        let t_frame = np_rules_actions_targets::host::CharacteristicRead::new(
            frame_state,
            frame_catalog,
            host,
        );
        inner::quoted_x_slots(&t_frame, context, requirements, prefix)
    }
}

pub mod modal_targets {
    use super::{ActionsAdapter, ActionsHostCallbacks};
    use crate::hosts;
    use np_card_program::artifacts::{AbilityDefinition, TargetGroup, TargetRequirement};
    use np_rules_actions_payment::payment::PaymentQuote;
    use np_rules_actions_targets::actions::grouped_targets::{GroupAnnouncement, GroupQuote};
    use np_rules_actions_targets::actions::modal_targets::{self as inner, DeclaredTriggerTargets};
    use np_rules_actions_targets::actions::targets::TargetContext;
    use np_rules_state_data::artifacts::cost::{DeclaredAddon, ModeId};
    use np_rules_state_data::artifacts::Catalog;
    use np_rules_state_data::events::Trigger;
    use np_rules_state_data::state::State;
    use np_rules_state_data::wire::{ChoiceSlot, Error, Selection, Target};

    #[inline]
    pub fn announced_trigger_declaration<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
        ability: &AbilityDefinition,
        selection: &Selection,
    ) -> Result<DeclaredTriggerTargets, Error> {
        inner::announced_trigger_declaration(host, state, catalog, trigger, ability, selection)
    }

    #[inline]
    pub fn announced_reflexive_trigger_declaration<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
        targets: &[TargetRequirement],
        target_groups: &[TargetGroup],
        selection: &Selection,
    ) -> Result<DeclaredTriggerTargets, Error> {
        inner::announced_reflexive_trigger_declaration(
            host,
            state,
            catalog,
            trigger,
            targets,
            target_groups,
            selection,
        )
    }

    #[inline]
    pub fn quote_trigger_targets<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
        ability: &AbilityDefinition,
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error> {
        let q = inner::quote_trigger_targets(host, state, catalog, trigger, ability, prefix)?;
        Ok(PaymentQuote {
            next: q.next,
            can_finish: q.can_finish,
            price: q.price,
            updates: q.updates.into_iter().map(hosts::t_update_to_p).collect(),
        })
    }

    #[inline]
    pub fn quote_reflexive_trigger_targets<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
        targets: &[TargetRequirement],
        target_groups: &[TargetGroup],
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error> {
        let q = inner::quote_reflexive_trigger_targets(
            host,
            state,
            catalog,
            trigger,
            targets,
            target_groups,
            prefix,
        )?;
        Ok(PaymentQuote {
            next: q.next,
            can_finish: q.can_finish,
            price: q.price,
            updates: q.updates.into_iter().map(hosts::t_update_to_p).collect(),
        })
    }

    #[inline]
    pub fn reflexive_trigger_target_slots<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
        targets: &[TargetRequirement],
        target_groups: &[TargetGroup],
    ) -> Result<Option<Vec<ChoiceSlot>>, Error> {
        inner::reflexive_trigger_target_slots(host, state, catalog, trigger, targets, target_groups)
    }

    #[inline]
    pub fn modal_quote<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
        context: TargetContext,
        ability: &AbilityDefinition,
        prefix: &Selection,
    ) -> Result<GroupQuote, Error> {
        inner::modal_quote(host, state, catalog, context, ability, prefix)
    }

    #[inline]
    pub fn modal_quote_with_entwine<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
        context: TargetContext,
        ability: &AbilityDefinition,
        entwine_paid: bool,
        prefix: &Selection,
    ) -> Result<GroupQuote, Error> {
        inner::modal_quote_with_entwine(
            host,
            state,
            catalog,
            context,
            ability,
            entwine_paid,
            prefix,
        )
    }

    #[inline]
    #[allow(clippy::too_many_arguments)]
    pub fn declare_ability_targets_with_entwine<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
        frame_state: &State,
        frame_catalog: &Catalog,
        context: TargetContext,
        ability: &AbilityDefinition,
        addons: &[DeclaredAddon],
        entwine_paid: bool,
        selection: &Selection,
    ) -> Result<(Vec<ModeId>, Vec<Target>, Option<GroupAnnouncement>), Error> {
        let t_frame = np_rules_actions_targets::host::CharacteristicRead::new(
            frame_state,
            frame_catalog,
            host,
        );
        inner::declare_ability_targets_with_entwine(
            state,
            catalog,
            &t_frame,
            context,
            ability,
            addons,
            entwine_paid,
            selection,
        )
    }
}

pub mod grouped_targets {
    use super::{ActionsAdapter, ActionsHostCallbacks};
    use np_card_program::artifacts::cost::CostSlotId;
    use np_card_program::artifacts::TargetGroup;
    use np_rules_actions_targets::actions::grouped_targets::{self as inner, GroupQuote};
    use np_rules_actions_targets::actions::targets::TargetContext;
    use np_rules_state_data::artifacts::cost::DeclaredAddon;
    use np_rules_state_data::artifacts::Catalog;
    use np_rules_state_data::state::State;
    use np_rules_state_data::wire::{Error, Selection};

    #[inline]
    pub fn addon_target_ceiling<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        frame_state: &State,
        frame_catalog: &Catalog,
        context: TargetContext,
        groups: &[TargetGroup],
        slot: CostSlotId,
    ) -> Result<Option<u32>, Error> {
        let t_frame = np_rules_actions_targets::host::CharacteristicRead::new(
            frame_state,
            frame_catalog,
            host,
        );
        inner::addon_target_ceiling(&t_frame, context, groups, slot)
    }

    #[inline]
    #[allow(clippy::too_many_arguments)]
    pub fn quote_groups<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        frame_state: &State,
        frame_catalog: &Catalog,
        context: TargetContext,
        _x: Option<u32>,
        groups: &[TargetGroup],
        addons: &[DeclaredAddon],
        prefix: &Selection,
    ) -> Result<GroupQuote, Error> {
        let t_frame = np_rules_actions_targets::host::CharacteristicRead::new(
            frame_state,
            frame_catalog,
            host,
        );
        inner::quote_groups(&t_frame, context, None, groups, addons, prefix)
    }
}

pub mod declaration {
    use super::{ActionsAdapter, ActionsHostCallbacks};
    use crate::hosts;
    use np_rules_state_data::artifacts::cost::PrintedSymbolPayment;
    use np_rules_actions_payment::cast_costs::CastQuote;
    use np_rules_actions_payment::funding::{upper_pool, FundingGroup};
    use np_rules_actions_targets::actions::declaration::{self as inner, Terms};
    use np_rules_state_data::artifacts::Catalog;
    use np_rules_state_data::state::{Player, State};
    use np_rules_state_data::wire::Error;

    #[inline]
    #[allow(clippy::too_many_arguments)]
    pub fn addon_bound<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        quote: &CastQuote<'_>,
        player: &Player,
        catalog: &Catalog,
        funding: &[FundingGroup],
        terms: Terms,
        target_ceiling: Option<u32>,
    ) -> Result<u32, Error> {
        let f_refs: Vec<_> = funding.iter().collect();
        let upper = upper_pool(player.mana.map(i64::from), &f_refs)?;
        let upper_generic_capacity = upper
            .into_iter()
            .fold(0i64, |sum, v| sum.saturating_add(v))
            .saturating_add(quote.reduction.max(0));
        let t_funding = np_rules_actions_targets::host::DeclarationFunding {
            upper_generic_capacity,
            available_funding_ids: funding.iter().map(|g| g.source.id).collect(),
        };
        let t_quote = np_rules_actions_targets::actions::declaration::CastQuote {
            ability: quote.ability.as_ref(),
            method: quote.path.method,
            before_reduction: hosts::p_price_to_t(quote.before_reduction),
            price: hosts::p_price_to_t(quote.price),
            reduction: quote.reduction,
            offering_credit: quote.offering.map(|o| o.credit),
            minimum_mana_floor: quote.minimum_mana_floor,
            colored_life_sources: &quote.colored_life_sources,
            printed_symbol: quote.printed_symbol.and_then(|s| match s {
                PrintedSymbolPayment::Mana { color } => Some(color),
                _ => None,
            }),
            funding: &t_funding,
        };
        inner::addon_bound(host, state, &t_quote, player, catalog, terms, target_ceiling)
    }
}

pub mod colored_life {
    use super::{ActionsAdapter, ActionsHostCallbacks};
    use np_rules_state_data::artifacts::Catalog;
    use np_rules_state_data::events::EventError;
    use np_rules_state_data::state::State;

    #[inline]
    pub fn validate_history<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
    ) -> Result<(), EventError> {
        np_rules_actions_payment::colored_life::validate_history(host, state, catalog)
    }
}

pub mod printed_symbol {
    use super::{ActionsAdapter, ActionsHostCallbacks};
    use np_rules_state_data::artifacts::cost::PrintedSymbolPayment;
    use np_card_program::artifacts::AbilityId;
    use np_rules_state_data::artifacts::Catalog;
    use np_rules_state_data::events::{EventError, EventId};
    use np_rules_state_data::state::{ObjectRef, SeatId, State};
    use np_rules_state_data::wire::Error;

    #[inline]
    pub fn validate_history(state: &State, catalog: &Catalog) -> Result<(), EventError> {
        np_rules_actions_payment::printed_symbol::validate_history(state, catalog)
    }

    #[inline]
    #[allow(clippy::too_many_arguments)]
    pub fn commit<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        spell: ObjectRef,
        ability: &AbilityId,
        arrival: EventId,
        symbol: PrintedSymbolPayment,
    ) -> Result<(), Error> {
        np_rules_actions_payment::printed_symbol::commit(
            host, state, catalog, actor, spell, ability, arrival, symbol,
        )
    }
}

pub mod funding {
    use super::{ActionsAdapter, ActionsHostCallbacks};
    use np_rules_actions_payment::funding::{self as inner, FundingGroup};
    use np_rules_state_data::artifacts::Catalog;
    use np_rules_state_data::state::{Player, State};
    use np_rules_state_data::wire::Error;

    #[inline]
    pub fn discover<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
        player: &Player,
    ) -> Result<Vec<FundingGroup>, Error> {
        inner::discover(host, state, catalog, player)
    }

    #[inline]
    pub fn discover_in<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        frame_state: &State,
        frame_catalog: &Catalog,
        player: &Player,
    ) -> Result<Vec<FundingGroup>, Error> {
        let p_frame = np_rules_actions_payment::layers::CharacteristicRead::new(
            host,
            frame_state,
            frame_catalog,
        );
        inner::discover_in(&p_frame, player)
    }
}

pub mod cast_costs {
    use super::{ActionsAdapter, ActionsHostCallbacks};
    use crate::hosts;
    use np_card_program::artifacts::CardDefinition;
    use np_rules_actions_payment::cast_costs::{self as inner, CastQuote};
    use np_rules_actions_targets::actions::PriorityContext;
    use np_rules_state_data::artifacts::Catalog;
    use np_rules_state_data::scheduler::child_cast::ChildMana;
    use np_rules_state_data::state::{Card, Player, State};
    use np_rules_state_data::wire::{Error, Offer, Target};

    #[inline]
    #[allow(clippy::too_many_arguments)]
    pub fn quotes_for_window<'a, C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &'a Catalog,
        player: &Player,
        context: PriorityContext,
        card: &Card,
        printed: &'a CardDefinition,
        targets: &[Target],
        resolving: Option<ChildMana>,
    ) -> Result<Vec<CastQuote<'a>>, Error> {
        inner::quotes_for_window(
            host,
            state,
            catalog,
            player,
            hosts::rt_prio_to_p(context),
            card,
            printed,
            targets,
            resolving,
        )
    }

    #[inline]
    #[allow(clippy::too_many_arguments)]
    pub fn offered_quote<'a, C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &'a Catalog,
        player: &Player,
        context: PriorityContext,
        card: &Card,
        ability: &str,
        offer: &Offer,
    ) -> Result<Option<CastQuote<'a>>, Error> {
        inner::offered_quote(
            host,
            state,
            catalog,
            player,
            hosts::rt_prio_to_p(context),
            card,
            ability,
            offer,
        )
    }
}

pub mod object_payment {
    use super::{ActionsAdapter, ActionsHostCallbacks};
    use crate::hosts;
    use np_card_program::artifacts::cost::{CostPaymentModifier, CostSlotId, CostSpec};
    use np_card_program::artifacts::{AbilityDefinition, ManaColor};
    use np_rules_actions_payment::object_payment::{
        self as inner, LifeCostOrigin, ModifierPaymentDeclaration,
    };
    use np_rules_actions_targets::actions::declaration::Terms;
    use np_rules_state_data::artifacts::cost::{CostDeclaration, PaidObjectCost};
    use np_rules_state_data::artifacts::Catalog;
    use np_rules_state_data::events::EventId;
    use np_rules_state_data::state::{ObjectRef, SeatId, State};
    use np_rules_state_data::wire::{ChoiceSlot, Error, Selection};

    #[inline]
    fn p_frame<'a, C: ActionsHostCallbacks>(
        host: &'a ActionsAdapter<C>,
        frame_state: &'a State,
        frame_catalog: &'a Catalog,
    ) -> np_rules_actions_payment::layers::CharacteristicRead<'a> {
        np_rules_actions_payment::layers::CharacteristicRead::new(host, frame_state, frame_catalog)
    }

    #[inline]
    pub fn offer_slots<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        frame_state: &State,
        frame_catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        spec: &CostSpec,
    ) -> Result<Option<Vec<ChoiceSlot>>, Error> {
        inner::offer_slots(&p_frame(host, frame_state, frame_catalog), actor, source, spec)
    }

    #[inline]
    pub fn offer_kicker_object<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        frame_state: &State,
        frame_catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        cost: &CostSpec,
    ) -> Result<Option<ChoiceSlot>, Error> {
        inner::offer_kicker_object(&p_frame(host, frame_state, frame_catalog), actor, source, cost)
    }

    #[inline]
    pub fn squad_discard_slot<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        frame_state: &State,
        frame_catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        slot: CostSlotId,
    ) -> Result<ChoiceSlot, Error> {
        inner::squad_discard_slot(&p_frame(host, frame_state, frame_catalog), actor, source, slot)
    }

    #[inline]
    #[allow(clippy::too_many_arguments)]
    pub fn declare_modifier_payments<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        frame_state: &State,
        frame_catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        modifiers: &[CostPaymentModifier],
        convoke: Vec<(ObjectRef, Option<ManaColor>)>,
        delve: Vec<ObjectRef>,
        improvise: Vec<ObjectRef>,
    ) -> Result<ModifierPaymentDeclaration, Error> {
        inner::declare_modifier_payments(
            &p_frame(host, frame_state, frame_catalog),
            actor,
            source,
            modifiers,
            convoke,
            delve,
            improvise,
        )
    }

    #[inline]
    #[allow(clippy::too_many_arguments)]
    pub fn declare_with_life_origin<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        frame_state: &State,
        frame_catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        spec: Option<&CostSpec>,
        selection: &Selection,
        terms: Terms,
        origin: LifeCostOrigin<'_>,
    ) -> Result<CostDeclaration, Error> {
        inner::declare_with_life_origin(
            &p_frame(host, frame_state, frame_catalog),
            actor,
            source,
            spec,
            selection,
            hosts::t_terms_to_p(terms),
            origin,
        )
    }

    #[inline]
    #[allow(clippy::too_many_arguments)]
    pub fn commit<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        ability: &AbilityDefinition,
        declaration: &CostDeclaration,
        source_demand: np_rules_actions_payment::events::DepartureDemand,
    ) -> Result<Vec<PaidObjectCost>, Error> {
        inner::commit(host, state, catalog, actor, source, ability, declaration, source_demand)
    }

    #[inline]
    #[allow(clippy::too_many_arguments)]
    pub fn commit_modifier_payments<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        ability_id: &str,
        modifiers: &[CostPaymentModifier],
        delve_slot: CostSlotId,
        plan: &ModifierPaymentDeclaration,
    ) -> Result<Vec<PaidObjectCost>, Error> {
        inner::commit_modifier_payments(
            host,
            state,
            catalog,
            actor,
            source,
            ability_id,
            modifiers,
            delve_slot,
            plan,
        )
    }

    #[inline]
    #[allow(clippy::too_many_arguments)]
    pub fn commit_life_payments<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        ability: &AbilityDefinition,
        declaration: &CostDeclaration,
        cast_arrival: Option<EventId>,
    ) -> Result<Vec<EventId>, Error> {
        inner::commit_life_payments(
            host,
            state,
            catalog,
            actor,
            source,
            ability,
            declaration,
            cast_arrival,
        )
    }

    #[inline]
    pub fn validate_crew_tap<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        frame_state: &State,
        frame_catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        required_power: u32,
        creatures: &[ObjectRef],
    ) -> Result<i64, Error> {
        inner::validate_crew_tap(
            &p_frame(host, frame_state, frame_catalog),
            actor,
            source,
            required_power,
            creatures,
        )
    }

    #[inline]
    pub fn validate_saddle_tap<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        frame_state: &State,
        frame_catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        required_power: u32,
        creatures: &[ObjectRef],
    ) -> Result<i64, Error> {
        inner::validate_saddle_tap(
            &p_frame(host, frame_state, frame_catalog),
            actor,
            source,
            required_power,
            creatures,
        )
    }
}

pub mod resolution_payment {
    use super::{ActionsAdapter, ActionsHostCallbacks};
    use np_rules_actions_payment::payment::PaymentQuote;
    use np_rules_actions_payment::resolution_payment::{
        self as inner, PreparedWard, ResolutionManaRequest, ResolutionPaymentAnswer,
        WardPaymentOffer, WardPaymentRequest, WardResolutionOutcome,
    };
    use np_rules_state_data::artifacts::Catalog;
    use np_rules_state_data::state::{SeatId, State};
    use np_rules_state_data::wire::{ChoiceSlot, Error, Selection, Target};

    #[inline]
    pub fn resolution_mana_slots<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
        request: &ResolutionManaRequest,
    ) -> Result<Vec<ChoiceSlot>, Error> {
        inner::resolution_mana_slots(host, state, catalog, request)
    }

    #[inline]
    pub fn resolution_mana_quote<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
        request: &ResolutionManaRequest,
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error> {
        inner::resolution_mana_quote(host, state, catalog, request, prefix)
    }

    #[inline]
    pub fn commit_resolution_mana<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &mut State,
        catalog: &Catalog,
        request: &ResolutionManaRequest,
        selection: &Selection,
    ) -> Result<ResolutionPaymentAnswer, Error> {
        inner::commit_resolution_mana(host, state, catalog, request, selection)
    }

    #[inline]
    pub fn prepare_ward_triggers<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        targets: &[Target],
    ) -> Result<Vec<PreparedWard>, Error> {
        inner::prepare_ward_triggers(host, state, catalog, actor, targets)
    }

    #[inline]
    pub fn open_ward_payment<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
        request: &WardPaymentRequest,
    ) -> Result<WardPaymentOffer, Error> {
        inner::open_ward_payment(host, state, catalog, request.clone())
    }

    #[inline]
    pub fn quote_ward_payment<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
        request: &WardPaymentRequest,
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error> {
        inner::quote_ward_payment(host, state, catalog, request, prefix)
    }

    #[inline]
    pub fn submit_ward_payment<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &mut State,
        catalog: &Catalog,
        request: &WardPaymentRequest,
        selection: &Selection,
    ) -> Result<WardResolutionOutcome, Error> {
        inner::submit_ward_payment(host, state, catalog, request, selection)
    }
}

pub mod splice {
    use super::{ActionsAdapter, ActionsHostCallbacks};
    use np_card_program::artifacts::CardDefinition;
    use np_rules_actions_payment::splice::{self as inner, DeclaredSplicePlan};
    use np_rules_state_data::artifacts::Catalog;
    use np_rules_state_data::state::{FaceState, ObjectRef, SeatId, State};
    use np_rules_state_data::wire::{Error, Selection};

    #[inline]
    #[allow(clippy::too_many_arguments)]
    pub fn declare_splice<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        frame_state: &State,
        frame_catalog: &Catalog,
        actor: SeatId,
        host_source: ObjectRef,
        host_def: &CardDefinition,
        face: FaceState,
        selection: &Selection,
        complete: bool,
    ) -> Result<DeclaredSplicePlan, Error> {
        let p_frame = np_rules_actions_payment::layers::CharacteristicRead::new(
            host,
            frame_state,
            frame_catalog,
        );
        inner::declare_splice(&p_frame, actor, host_source, host_def, face, selection, complete)
    }

    #[inline]
    #[allow(clippy::too_many_arguments)]
    pub fn commit_splice_costs<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        host_source: ObjectRef,
        ability_id: &str,
        plan: &DeclaredSplicePlan,
    ) -> Result<(), Error> {
        inner::commit_splice_costs(host, state, catalog, actor, host_source, ability_id, plan)
    }
}

pub mod activation {
    use super::{ActionsAdapter, ActionsHostCallbacks};
    use crate::actions::{c_outcome_to_typed, ActionOutcome};
    use crate::hosts;
    use np_card_program::artifacts::activation::ActivationSpec;
    use np_card_program::artifacts::{AbilityDefinition, AbilityId};
    use np_rules_actions_casting::activation::{self as inner, CommittedManaPayment};
    use np_rules_actions_payment::funding::FundingGroup;
    use np_rules_actions_payment::payment::{PaymentPlan, PaymentQuote};
    use np_rules_actions_targets::actions::PriorityContext;
    use np_rules_state_data::artifacts::Catalog;
    use np_rules_state_data::state::{Card, ObjectRef, Player, SeatId, State};
    use np_rules_state_data::wire::{ChoiceSlot, Error, Offer, Selection};

    #[inline]
    fn c_frame<'a, C: ActionsHostCallbacks>(
        host: &'a ActionsAdapter<C>,
        frame_state: &'a State,
        frame_catalog: &'a Catalog,
    ) -> np_rules_actions_casting::host::CharacteristicRead<'a> {
        np_rules_actions_casting::host::CharacteristicRead::with_host(
            frame_state,
            frame_catalog,
            host,
        )
    }

    #[inline]
    pub fn synthesized_intrinsic_mana_abilities<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        frame_state: &State,
        frame_catalog: &Catalog,
        card: &Card,
    ) -> Result<Vec<AbilityDefinition>, Error> {
        inner::synthesized_intrinsic_mana_abilities(
            host,
            &c_frame(host, frame_state, frame_catalog),
            card,
        )
    }

    #[inline]
    pub fn synthesized_intrinsic_mana_ability<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        frame_state: &State,
        frame_catalog: &Catalog,
        card: &Card,
        ability_id: &str,
    ) -> Result<Option<AbilityDefinition>, Error> {
        inner::synthesized_intrinsic_mana_ability(
            host,
            &c_frame(host, frame_state, frame_catalog),
            card,
            ability_id,
        )
    }

    #[inline]
    pub fn undo_source<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
    ) -> Result<Option<ObjectRef>, Error> {
        inner::undo_source(host, state, catalog, actor)
    }

    #[inline]
    pub fn undo<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
    ) -> Result<ActionOutcome<C::ProvisionalCast>, Error> {
        inner::undo(host, state, catalog, actor, source).map(c_outcome_to_typed::<C>)
    }

    #[inline]
    #[allow(clippy::too_many_arguments)]
    pub fn available<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
        player: &Player,
        card: &Card,
        spec: &ActivationSpec,
        ability: &AbilityId,
        context: Option<PriorityContext>,
    ) -> Result<bool, Error> {
        inner::available(
            host,
            state,
            catalog,
            player,
            card,
            spec,
            ability,
            context.map(hosts::rt_prio_to_c),
        )
    }

    #[inline]
    #[allow(clippy::too_many_arguments)]
    pub fn offer_choices<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        frame_state: &State,
        frame_catalog: &Catalog,
        player: &Player,
        context: PriorityContext,
        card: &Card,
        ability: &AbilityDefinition,
        funding: &[FundingGroup],
    ) -> Result<Option<Vec<ChoiceSlot>>, Error> {
        let cf = hosts::p_groups_to_c(funding);
        inner::offer_choices(
            host,
            &c_frame(host, frame_state, frame_catalog),
            player,
            hosts::rt_prio_to_c(context),
            card,
            ability,
            &cf,
        )
    }

    #[inline]
    #[allow(clippy::too_many_arguments)]
    pub fn activate<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        context: PriorityContext,
        source: ObjectRef,
        ability: &AbilityId,
        selection: &Selection,
    ) -> Result<ActionOutcome<C::ProvisionalCast>, Error> {
        inner::activate(
            host,
            state,
            catalog,
            actor,
            hosts::rt_prio_to_c(context),
            source,
            ability,
            selection,
        )
        .map(c_outcome_to_typed::<C>)
    }

    #[inline]
    pub fn commit_payment_with_receipt<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        plan: PaymentPlan,
    ) -> Result<CommittedManaPayment, Error> {
        inner::commit_payment_with_receipt(host, state, catalog, actor, hosts::p_plan_to_c(plan))
    }

    #[inline]
    #[allow(clippy::too_many_arguments)]
    pub fn quote_stack_payment<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        player: &Player,
        catalog: &Catalog,
        card: &Card,
        spec: &ActivationSpec,
        funding: &[FundingGroup],
        offer: &Offer,
        prefix: &Selection,
        required: Vec<ChoiceSlot>,
        complete: bool,
    ) -> Result<PaymentQuote, Error> {
        let cf = hosts::p_groups_to_c(funding);
        inner::quote_stack_payment(
            host, state, player, catalog, card, spec, &cf, offer, prefix, required, complete,
        )
        .map(hosts::c_quote_to_p)
    }
}

pub mod cast_offers {
    use super::{ActionsAdapter, ActionsHostCallbacks};
    use crate::hosts;
    use np_card_program::artifacts::CardDefinition;
    use np_rules_actions_payment::funding::FundingGroup;
    use np_rules_actions_targets::actions::PriorityContext;
    use np_rules_state_data::artifacts::Catalog;
    use np_rules_state_data::scheduler::child_cast::ChildMana;
    use np_rules_state_data::state::{Card, Player, State};
    use np_rules_state_data::wire::{Error, Offer};

    #[inline]
    #[allow(clippy::too_many_arguments)]
    pub fn append_cast_offers<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
        player: &Player,
        context: PriorityContext,
        card: &Card,
        printed: &CardDefinition,
        frame_state: &State,
        frame_catalog: &Catalog,
        funding: &[FundingGroup],
        resolution: Option<ChildMana>,
        offers: &mut Vec<Offer>,
    ) -> Result<(), Error> {
        let cf = np_rules_actions_casting::host::CharacteristicRead::with_host(
            frame_state,
            frame_catalog,
            host,
        );
        let c_funding = hosts::p_groups_to_c(funding);
        np_rules_actions_casting::cast_offers::append_cast_offers(
            host,
            state,
            catalog,
            player,
            hosts::rt_prio_to_c(context),
            card,
            printed,
            &cf,
            &c_funding,
            resolution,
            offers,
        )
    }
}

pub mod cast_paths {
    use super::{ActionsAdapter, ActionsHostCallbacks};
    use crate::hosts;
    use np_card_program::artifacts::{AbilityDefinition, CardDefinition};
    use np_rules_actions_casting::cast_paths as inner;
    use np_rules_actions_targets::actions::PriorityContext;
    use np_rules_state_data::artifacts::Catalog;
    use np_rules_state_data::scheduler::StackEntry;
    use np_rules_state_data::state::{Card, SeatId, State, Zone};
    use np_rules_state_data::wire::Error;

    #[inline]
    pub fn validate_cast_method_receipt<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        ability: &AbilityDefinition,
        origin: Zone,
    ) -> Result<(), Error> {
        inner::validate_cast_method_receipt(host, state, catalog, entry, ability, origin)
    }

    #[inline]
    #[allow(clippy::too_many_arguments)]
    pub fn suspend_hand_opportunity<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        context: PriorityContext,
        card: &Card,
        definition: &CardDefinition,
    ) -> Result<bool, Error> {
        inner::suspend_hand_opportunity(
            host,
            state,
            catalog,
            actor,
            hosts::rt_prio_to_c(context),
            card,
            definition,
        )
    }
}

pub mod child_cast {
    use super::{ActionsAdapter, ActionsHostCallbacks};
    use crate::actions::{c_outcome_to_typed, ActionOutcome};
    use crate::hosts;
    use np_rules_actions_casting::child_cast::{self as inner, Proposal};
    use np_rules_actions_targets::actions::PriorityContext;
    use np_rules_state_data::artifacts::Catalog;
    use np_rules_state_data::scheduler::child_cast::{ChildMana, ChildQuote};
    use np_rules_state_data::state::{ObjectRef, SeatId, State};
    use np_rules_state_data::wire::{Error, Offer};

    #[inline]
    #[allow(clippy::too_many_arguments)]
    pub fn propose<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        context: PriorityContext,
        limit: u32,
    ) -> Result<Option<Proposal>, Error> {
        inner::propose(host, state, catalog, actor, source, hosts::rt_prio_to_c(context), limit)
    }

    #[inline]
    #[allow(clippy::too_many_arguments)]
    pub fn declared_offer<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        context: PriorityContext,
        limit: u32,
        mana: ChildMana,
    ) -> Result<Option<Offer>, Error> {
        inner::declared_offer(
            host,
            state,
            catalog,
            actor,
            source,
            hosts::rt_prio_to_c(context),
            limit,
            mana,
        )
    }

    #[inline]
    #[allow(clippy::too_many_arguments)]
    pub fn commit<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        context: PriorityContext,
        proposal: &Proposal,
        child: &ChildQuote,
    ) -> Result<ActionOutcome<C::ProvisionalCast>, Error> {
        inner::commit(
            host,
            state,
            catalog,
            actor,
            hosts::rt_prio_to_c(context),
            proposal,
            child,
        )
        .map(c_outcome_to_typed::<C>)
    }
}

pub mod disguise {
    use super::{ActionsAdapter, ActionsHostCallbacks};
    use np_rules_actions_casting::disguise as inner;
    use np_rules_state_data::artifacts::Catalog;
    use np_rules_state_data::events::EventId;
    use np_rules_state_data::layers::CharacteristicFacts;
    use np_rules_state_data::state::{ManaPool, ObjectRef, SeatId, State, StateError};
    use np_rules_state_data::wire::Error;

    #[inline]
    #[allow(clippy::too_many_arguments)]
    pub fn validate_turn_receipt<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
        event: EventId,
        permanent: ObjectRef,
        controller: SeatId,
        facts: &CharacteristicFacts,
        spent: &ManaPool,
    ) -> bool {
        inner::validate_turn_receipt(host, state, catalog, event, permanent, controller, facts, spent)
    }

    #[inline]
    pub fn reveal_current<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &mut State,
        seats: Option<&[SeatId]>,
    ) -> Result<(), Error> {
        inner::reveal_current(host, state, seats)
    }

    #[inline]
    pub fn validate_reveals<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
    ) -> Result<(), StateError> {
        inner::validate_reveals(host, state, catalog)
    }
}

pub mod exile_for_later {
    use super::{ActionsAdapter, ActionsHostCallbacks};
    use crate::actions::{c_outcome_to_typed, ActionOutcome};
    use crate::hosts;
    use np_card_program::artifacts::CardDefinition;
    use np_rules_actions_casting::exile_for_later as inner;
    use np_rules_actions_payment::funding::FundingGroup;
    use np_rules_actions_payment::payment::PaymentQuote;
    use np_rules_actions_targets::actions::PriorityContext;
    use np_rules_state_data::artifacts::Catalog;
    use np_rules_state_data::state::{Card, ObjectRef, Player, SeatId, State, StateError};
    use np_rules_state_data::wire::{Error, ExileForLaterKind, Offer, Selection};

    #[inline]
    pub fn validate_hand_special_exiles<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
    ) -> Result<(), StateError> {
        inner::validate_hand_special_exiles(host, state, catalog)
    }

    #[inline]
    #[allow(clippy::too_many_arguments)]
    pub fn add_offers<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
        player: &Player,
        context: PriorityContext,
        card: &Card,
        printed: &CardDefinition,
        funding: &[FundingGroup],
        offers: &mut Vec<Offer>,
    ) -> Result<(), Error> {
        let cf = hosts::p_groups_to_c(funding);
        inner::add_offers(
            host,
            state,
            catalog,
            player,
            hosts::rt_prio_to_c(context),
            card,
            printed,
            &cf,
            offers,
        )
    }

    #[inline]
    #[allow(clippy::too_many_arguments)]
    pub fn quote<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
        player: &Player,
        context: PriorityContext,
        source: ObjectRef,
        designation: ExileForLaterKind,
        offer: &Offer,
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error> {
        inner::quote(
            host,
            state,
            catalog,
            player,
            hosts::rt_prio_to_c(context),
            source,
            designation,
            offer,
            prefix,
        )
        .map(hosts::c_quote_to_p)
    }

    #[inline]
    #[allow(clippy::too_many_arguments)]
    pub fn commit<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        context: PriorityContext,
        source: ObjectRef,
        designation: ExileForLaterKind,
        selection: &Selection,
    ) -> Result<ActionOutcome<C::ProvisionalCast>, Error> {
        inner::commit(
            host,
            state,
            catalog,
            actor,
            hosts::rt_prio_to_c(context),
            source,
            designation,
            selection,
        )
        .map(c_outcome_to_typed::<C>)
    }
}

pub mod fixed_alternate {
    use super::{ActionsAdapter, ActionsHostCallbacks};
    use crate::hosts;
    use np_card_program::artifacts::cast_permissions::{
        AlternativeCastCondition, FixedAlternatePayment,
    };
    use np_card_program::artifacts::CardDefinition;
    use np_rules_actions_casting::fixed_alternate as inner;
    use np_rules_actions_payment::cast_costs::CastQuote;
    use np_rules_state_data::artifacts::Catalog;
    use np_rules_state_data::layers::CharacteristicFacts;
    use np_rules_state_data::state::{SeatId, State};
    use np_rules_state_data::wire::Error;

    #[inline]
    pub fn quote_payment<'a>(
        printed: &'a CardDefinition,
        quote: &CastQuote<'_>,
    ) -> Option<&'a FixedAlternatePayment> {
        let cq = hosts::p_cast_quote_to_c(quote.clone(), printed);
        inner::quote_payment(printed, &cq)
    }

    #[inline]
    pub fn prepare_land<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        condition: &AlternativeCastCondition,
    ) -> Result<Option<CharacteristicFacts>, Error> {
        inner::prepare_land(host, state, catalog, actor, condition)
    }
}

pub mod graveyard_flashback {
    use super::{ActionsAdapter, ActionsHostCallbacks};
    use np_rules_actions_casting::graveyard_flashback as inner;
    use np_rules_state_data::artifacts::Catalog;
    use np_rules_state_data::events::EventError;
    use np_rules_state_data::scheduler::StackEntry;
    use np_rules_state_data::state::{ObjectRef, State};
    use np_rules_state_data::wire::Error;

    #[inline]
    pub fn validate_history<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
    ) -> Result<(), EventError> {
        inner::validate_history(host, state, catalog)
    }

    #[inline]
    pub fn publish<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        chosen: Option<ObjectRef>,
    ) -> Result<bool, Error> {
        inner::publish(host, state, catalog, entry, chosen)
    }

    #[inline]
    pub fn expire<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &mut State,
    ) -> Result<(), Error> {
        inner::expire(host, state)
    }
}

pub mod harmonize {
    use np_rules_actions_payment::funding::FundingGroup;
    use std::borrow::Cow;

    #[inline]
    pub fn funding_for<'a>(
        groups: &'a [FundingGroup],
        choice: Option<np_rules_actions_payment::host::HarmonizeChoice>,
    ) -> Cow<'a, [FundingGroup]> {
        let Some(chosen) = choice else {
            return Cow::Borrowed(groups);
        };
        Cow::Owned(
            groups
                .iter()
                .filter(|g| g.source.id != chosen.subject.id)
                .cloned()
                .collect(),
        )
    }
}

pub mod land_entry {
    use super::{ActionsAdapter, ActionsHostCallbacks};
    use crate::hosts;
    use np_card_program::artifacts::CardDefinition;
    use np_rules_actions_casting::land_entry::{self as inner, LandAnnouncement};
    use np_rules_actions_targets::actions::PriorityContext;
    use np_rules_events_zones::events::zone::{ZoneDraft, ZoneProgress};
    use np_rules_state_data::artifacts::Catalog;
    use np_rules_state_data::events::EventKind;
    use np_rules_state_data::state::{Card, ObjectRef, Player, SeatId, State};
    use np_rules_state_data::wire::Error;

    #[inline]
    pub fn prepare_land_play<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        context: PriorityContext,
        source: ObjectRef,
    ) -> Result<(LandAnnouncement, ZoneProgress), Error> {
        let (ann, prog) = inner::prepare_land_play(
            host,
            state,
            catalog,
            actor,
            hosts::rt_prio_to_c(context),
            source,
        )?;
        Ok((ann, hosts::c_progress_to_rt(prog)?))
    }

    #[inline]
    pub fn commit_land_play<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &mut State,
        catalog: &Catalog,
        context: PriorityContext,
        announcement: LandAnnouncement,
        ready: ZoneDraft,
    ) -> Result<EventKind, Error> {
        inner::commit_land_play(
            host,
            state,
            catalog,
            hosts::rt_prio_to_c(context),
            announcement,
            hosts::rt_draft_to_c(ready),
        )
    }

    #[inline]
    pub fn eligible_land_play_with_catalog<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
        player: &Player,
        context: PriorityContext,
        card: &Card,
        printed: &CardDefinition,
    ) -> Result<Option<LandAnnouncement>, Error> {
        inner::eligible_land_play_with_catalog(
            host,
            state,
            catalog,
            player,
            hosts::rt_prio_to_c(context),
            card,
            printed,
        )
    }
}

pub mod library_top_life {
    use super::{ActionsAdapter, ActionsHostCallbacks};
    use np_rules_actions_casting::library_top_life::{self as inner, Authorization};
    use np_rules_state_data::artifacts::Catalog;
    use np_rules_state_data::state::{FaceState, ObjectRef, SeatId, State};
    use np_rules_state_data::wire::Error;

    #[inline]
    pub fn authorize<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        face: FaceState,
    ) -> Result<Authorization, Error> {
        inner::authorize(host, state, catalog, actor, source, face)
    }

    #[inline]
    pub fn pay<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        authorized: Authorization,
    ) -> Result<(), Error> {
        inner::pay(host, state, catalog, actor, authorized)
    }
}

pub mod ninjutsu {
    use super::{ActionsAdapter, ActionsHostCallbacks};
    use np_card_program::artifacts::AbilityDefinition;
    use np_rules_actions_payment::host::PaidUnblockedDeparture;
    use np_rules_actions_payment::ninjutsu as inner;
    use np_rules_state_data::artifacts::cost::PaidCostReceipt;
    use np_rules_state_data::artifacts::Catalog;
    use np_rules_state_data::events::EventId;
    use np_rules_state_data::scheduler::StackEntry;
    use np_rules_state_data::state::State;
    use np_rules_state_data::wire::Error;

    #[inline]
    #[allow(clippy::too_many_arguments)]
    pub fn validate_paid_ninjutsu_return<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        ability: &AbilityDefinition,
        paid: &PaidCostReceipt,
        action_id: EventId,
    ) -> Result<Option<PaidUnblockedDeparture>, Error> {
        inner::validate_paid_ninjutsu_return(host, state, catalog, entry, ability, paid, action_id)
    }

    #[inline]
    pub fn execute_ninjutsu_entry<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<bool, Error> {
        inner::execute_ninjutsu_entry(host, state, catalog, entry)
    }
}

pub mod prepared_cast {
    use super::{ActionsAdapter, ActionsHostCallbacks};
    use np_card_program::artifacts::ManaColor;
    use np_rules_actions_casting::prepared_cast as inner;
    use np_rules_state_data::artifacts::Catalog;
    use np_rules_state_data::events::EventId;
    use np_rules_state_data::state::{ObjectRef, SeatId, State};
    use np_rules_state_data::wire::Error;

    #[inline]
    pub fn target_preview<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
    ) -> Result<(State, ObjectRef), Error> {
        inner::target_preview(host, state, catalog, actor, source)
    }

    #[inline]
    #[allow(clippy::too_many_arguments)]
    pub fn make_stack_copy<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        ability_id: &str,
        price_total: u64,
        hybrid: Option<ManaColor>,
        fixed: [u32; 6],
    ) -> Result<(ObjectRef, EventId), Error> {
        inner::make_stack_copy(
            host,
            state,
            catalog,
            actor,
            source,
            ability_id,
            price_total,
            hybrid,
            fixed,
        )
    }
}

pub mod rooms {
    use super::{ActionsAdapter, ActionsHostCallbacks};
    use crate::actions::ActionOutcome;
    use crate::hosts;
    use np_rules_actions_payment::funding::FundingGroup;
    use np_rules_actions_payment::payment::PaymentQuote;
    use np_rules_actions_payment::rooms as inner;
    use np_rules_actions_targets::actions::PriorityContext;
    use np_rules_state_data::artifacts::Catalog;
    use np_rules_state_data::state::{ObjectRef, Player, RoomDoor, SeatId, State};
    use np_rules_state_data::wire::{Error, Offer, Selection};

    #[inline]
    #[allow(clippy::too_many_arguments)]
    pub fn append_offers<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
        player: &Player,
        context: PriorityContext,
        funding: &[FundingGroup],
        offers: &mut Vec<Offer>,
    ) -> Result<(), Error> {
        inner::append_offers(
            host,
            state,
            catalog,
            player,
            hosts::rt_prio_to_p(context),
            funding,
            offers,
        )
    }

    #[inline]
    #[allow(clippy::too_many_arguments)]
    pub fn quote<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        catalog: &Catalog,
        player: &Player,
        context: PriorityContext,
        source: ObjectRef,
        door: RoomDoor,
        offer: &Offer,
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error> {
        inner::quote(
            host,
            state,
            catalog,
            player,
            hosts::rt_prio_to_p(context),
            source,
            door,
            offer,
            prefix,
        )
    }

    #[inline]
    #[allow(clippy::too_many_arguments)]
    pub fn unlock<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        context: PriorityContext,
        source: ObjectRef,
        door: RoomDoor,
        selection: &Selection,
    ) -> Result<ActionOutcome<C::ProvisionalCast>, Error> {
        inner::unlock(
            host,
            state,
            catalog,
            actor,
            hosts::rt_prio_to_p(context),
            source,
            door,
            selection,
        )
        .map(|()| ActionOutcome {
            stack: None,
            provisional_cast: None,
            events: Vec::new(),
            paid_cost: None,
            pending_land: None,
            note: None,
            wards: Vec::new(),
        })
    }
}

pub mod sneak {
    use super::{ActionsAdapter, ActionsHostCallbacks};
    use np_rules_actions_casting::host::PaidUnblockedDeparture;
    use np_rules_state_data::scheduler::StackEntry;
    use np_rules_state_data::state::State;
    use np_rules_state_data::wire::Error;

    #[inline]
    pub fn proof<C: ActionsHostCallbacks>(
        host: &ActionsAdapter<C>,
        state: &State,
        entry: &StackEntry,
    ) -> Result<Option<PaidUnblockedDeparture>, Error> {
        np_rules_actions_casting::sneak::proof(host, state, entry)
    }
}
