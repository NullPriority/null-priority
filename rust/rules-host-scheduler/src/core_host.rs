//! Host adapter wiring `np-rules-scheduler-core` through [`SchedulerHostCallbacks`].

use std::collections::BTreeMap;

use np_card_program::artifacts::action_targets::{TargetGroup, TargetGroupId};
use np_card_program::artifacts::attachment::AuraEnchant;
use np_card_program::artifacts::instruction::TopLibraryCast;
use np_card_program::artifacts::quantity::PublicCondition;
use np_card_program::artifacts::{
    AbilityDefinition, CardDefinition, CounterKind, ObjectPredicate, Operation, TargetRequirement,
};
use np_rules_events_core as ev_core;
use np_rules_events_departures::events as ev_dep;
use np_rules_events_domains as ev_dom;
use np_rules_events_occurrences as ev_occ;
use np_rules_events_zones::events as ev_zone;
use np_rules_scheduler_core::host::{
    ActionOutcome, ActiveAbilitiesSnapshot, AuraEntry, AuraEntryFailure, AuraEntryProgress,
    AuraPlacement, AuthorizedLibraryPrompt, AuthorizedPrivatePrompt, BoundModePart,
    BoundedHandCastInfo, ChildRequest, CombatAttackOption, CombatBlockOption, DamageDraft,
    DamageProgress, DamageStageFacts, DeclaredTriggerTargets, DrawMode, DrawProgress,
    DrawReplacementOutcome, DrawResult, DrawWithReplacementResult, EarthbendReturnOutcome,
    EffectProgress, EliminationDeparturePlan, EventScope, FaceUpExileProof,
    HandLimit, LinkedReturnOutcome, MatchContext, OpeningDrawReason, PaymentQuote,
    PendingLandPlay, PreparedAuraAttachment, PreparedWard, PriorityContext, QuoteDomainUpdate,
    ResolvedCounterLeg, SbaCommit, SbaPlan, SbaProgress, SchedulerCoreHost, TombPrompt,
    TriggerProgress, TurnBoundary, WardResolutionOutcome, ZoneDraft, ZoneProgress,
};
use np_rules_scheduler_core::scheduler::execution::Work;
use np_rules_scheduler_flows::entry::EntryFrameExt as _;
use np_rules_scheduler_flows::host::{
    PaymentQuote as FlowPaymentQuote, QuotedSlotDomain as FlowQuotedSlotDomain, Work as FlowWork,
};
use np_rules_scheduler_flows::miracle::{RevealExt as _, TurnRevealExt as _};
use np_rules_scheduler_flows::opening::BottomCohortExt as _;
use np_rules_scheduler_flows::turn_agenda::{
    ScheduledEndCleanupQueueExt as _, TurnAgendaExt as _,
};
use np_rules_scheduler_flows::{
    cascade as fl_cascade, child_cast as fl_child_cast, copied_choices as fl_copied_choices,
    departed_turns as fl_departed_turns, entry as fl_entry, mana_retention as fl_mana_retention,
    miracle as fl_miracle, opening as fl_opening, opening_hand_redraw as fl_opening_hand_redraw,
    phase_insertion as fl_phase_insertion, runestone as fl_runestone, siege as fl_siege,
    suspend as fl_suspend, top_library_cast as fl_top_library_cast, turn as fl_turn,
};
use np_rules_state::{
    GameConfigExt as _, StateCountersExt2 as _, StateExt as _, StateLinksExt as _, StateManaExt as _, StateObjectFormsExt as _,
    StateObjectsExt as _, StatePlayPermissionsExt as _, StateRngExt as _, StateUpkeepClockExt as _, StatePureExt as _, StateLinksPureExt as _, StateManaPureExt as _, StateObjectFormsPureExt as _, StateObjectsPureExt as _, StatePlayPermissionsPureExt as _ };
use np_rules_state_data::actions::land_entry::LandAnnouncement;
use np_rules_state_data::actions::{ResolutionManaRequest, WardPaymentCost, WardPaymentRequest};
use np_rules_state_data::artifacts::action_targets::DeclaredTargetGroup;
use np_rules_state_data::artifacts::cost::{CostDeclaration, PaidCostReceipt};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::combat::{AttackAssignment, BlockAssignment, CombatPrompt};
use np_rules_state_data::effects::EffectContinuation;
use np_rules_state_data::events::{
    CommittedTapCause, DamageContinuation, DamageProposal, DestructionChoice,
    DestructionSelection, Event, EventId, EventKind, ReplacementSelection, Trigger, TriggerId,
    TriggerOrder, TriggerSpec, ZoneArrival, ZoneChoice, ZoneContinuation, ZoneOptions,
    ZoneProposal, ZoneSelection,
};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::sba::{
    CommanderZoneDecision, SbaChoice, SbaContinuation, SbaDestructionContinuation, SbaSelection,
};
use np_rules_state_data::scheduler::child_cast::ChildQuote;
use np_rules_state_data::scheduler::copied_choices::Choices;
use np_rules_state_data::scheduler::entry::EntryFrame;
use np_rules_state_data::scheduler::mana_retention::{BoundaryChoice, Resume as ManaRetentionResume};
use np_rules_state_data::scheduler::miracle::{Reveal as MiracleReveal, TurnReveal};
use np_rules_state_data::scheduler::opening::BottomCohort;
use np_rules_state_data::scheduler::rule_modes::MulliganBottomTiming;
use np_rules_state_data::scheduler::runestone::Window as RunestoneWindow;
use np_rules_state_data::scheduler::siege::Decision as SiegeDefeatDecision;
use np_rules_state_data::scheduler::top_library_cast::Window as TopLibraryCastWindow;
use np_rules_state_data::scheduler::turn_agenda::{
    ScheduledEndCleanupEntry, ScheduledEndCleanupQueue, SkippableBoundary, TurnEntry, TurnEntryId,
};
use np_rules_state_data::scheduler::types::{ProgramRef, SchedulerEvent, StackEntry, Step};
use np_rules_state_data::scheduler::NativeDecisionReceipt;
use np_rules_state_data::state::{
    Card, ExileDesignation, ExileDesignationKind, FaceState, GameResult, LibraryPosition, ModeId,
    ObjectLki, ObjectRef, PermittedPlayPrice, PlayPermissionDuration, SeatId, StackId, State,
    SyntheticTokenForm, Zone,
};
use np_rules_state_data::wire::{ChoiceSlot, Error, Offer, OfferId, Selection, Target};

use crate::{SchedulerAdapter, SchedulerHostCallbacks};

fn validate_unpaid_stack_entry(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    ability: &AbilityDefinition,
    activated_damage: bool,
    cycling: bool,
) -> Result<(), Error> {
    use np_rules_scheduler_core::scheduler::{invalid_state, types::StackKind};

    let is_copy_spell = entry.object.kind == StackKind::Spell
        && entry.object.source.is_some_and(|source| {
            state
                .object(source)
                .is_ok_and(|card| card.kind == np_rules_state_data::state::ObjectKind::Copy)
        });
    let is_copied_stack_item = entry.is_copy
        && entry.action_announcement.is_none()
        && entry.paid_cost.is_none()
        && entry.note.is_none();
    if is_copy_spell || is_copied_stack_item {
        return Ok(());
    }
    if activated_damage
        || cycling
        || ability.costs.is_some()
        || catalog.schema_version() >= 5
            && matches!(
                entry.object.kind,
                StackKind::Spell | StackKind::ActivatedAbility
            )
    {
        return Err(invalid_state(
            "Stack action requires its exact paid-cost receipt",
        ));
    }
    Ok(())
}

fn resolve_priced_paid_ability<C: SchedulerHostCallbacks>(
    cb: &C,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    ability: &AbilityDefinition,
    paid: &PaidCostReceipt,
) -> Result<Option<Box<AbilityDefinition>>, Error> {
    use np_card_program::artifacts::cast_permissions::CastMethod;
    use np_rules_state::CardExt as _;
    use np_rules_scheduler_core::scheduler::{invalid_state, types::StackKind};

    let priced = if paid.declaration.cast_method == CastMethod::Harmonize {
        let definition = catalog
            .card(&entry.object.program.card)
            .ok_or_else(|| invalid_state("Missing Harmonize spell definition"))?;
        Some(cb.actions_harmonize_priced_spell(
            definition,
            ability,
            !paid.objects.is_empty(),
        )?)
    } else if matches!(
        paid.declaration.cast_method,
        CastMethod::WebSlinging
            | CastMethod::GraveyardDiscard
            | CastMethod::GraveyardPaid
            | CastMethod::JumpStart
            | CastMethod::Evoke
            | CastMethod::Offering
            | CastMethod::Sneak
            | CastMethod::AlternativeFixedMana
    ) {
        let definition = catalog
            .card(&entry.object.program.card)
            .ok_or_else(|| invalid_state("Missing paid spell definition"))?;
        Some(cb.actions_cast_permissions_priced_spell(
            definition,
            ability,
            paid.declaration.cast_method,
        )?)
    } else {
        None
    };
    let priced = if entry.object.kind == StackKind::Spell
        && paid.default_destination == Some(Zone::Hand)
    {
        let definition = catalog
            .card(&entry.object.program.card)
            .ok_or_else(|| invalid_state("Missing paid Buyback spell definition"))?;
        let source = entry
            .object
            .source
            .ok_or_else(|| invalid_state("Missing paid Buyback source"))?;
        let face = state.object(source)?.face_state();
        let base = priced.map(|b| *b).unwrap_or_else(|| ability.clone());
        Some(Box::new(cb.actions_buyback_priced_ability(catalog.schema_version(), definition, face, base)?))
    } else {
        priced
    };
    Ok(priced)
}

#[allow(clippy::too_many_arguments)]
fn validate_paid_action_header<C: SchedulerHostCallbacks>(
    cb: &C,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    printed_ability: &AbilityDefinition,
    ability: &AbilityDefinition,
    paid: &PaidCostReceipt,
    action: &Event,
    activated_damage: bool,
    source_cost: Option<(Zone, np_rules_state_data::events::PaidDepartureKind)>,
    cycling: bool,
) -> Result<(), Error> {
    use np_card_program::artifacts::{
        AbilityKind,  cast_permissions::CastMethod, cost::CostSlotId,
    };
    use np_rules_state_data::events::EventKind; use ev_dom::counters::PaidCounterRemoval; use ev_zone::zone::EventKindExt as _;
    use np_rules_scheduler_core::scheduler::{
        continuation::{has_exert_payment, has_source_counter_placement},
        invalid_state,
        types::StackKind,
    };

    if let Some(recipient) = paid.declaration.gift_recipient
        && (recipient == paid.payer
            || state.player(recipient).is_err()
            || entry.object.kind != StackKind::Spell)
    {
        return Err(invalid_state(
            "restored gift promise does not name an opponent of the spell's payer",
        ));
    }
    cb.actions_paid_cost_validate_for(paid, ability.costs.as_ref())?;
    if paid.declaration.resolution_parent.is_some() && entry.object.kind != StackKind::Spell {
        return Err(invalid_state(
            "Resolution cast authority cannot pay an activation",
        ));
    }
    let source = entry
        .object
        .source
        .ok_or_else(|| invalid_state("Paid stack action has no original source binding"))?;
    let source_matches = if entry.object.kind == StackKind::Spell {
        (paid.announced_source.id == source.id
            && paid.announced_source.incarnation.checked_add(1) == Some(source.incarnation))
            || cb.actions_prepared_cast_has_binding(
                state,
                catalog,
                entry,
                paid,
            )
    } else {
        paid.announced_source == source
    };
    if paid.declaration.alternative_option.is_some()
        && (!matches!(ability.kind, AbilityKind::Spell)
            || paid.declaration.cast_method != CastMethod::Printed
            || ability
                .costs
                .as_ref()
                .and_then(|c| cb.actions_supported_sacrifice_or_mana(c))
                .is_none()
            || !matches!(action.kind, EventKind::SpellCast { origin: Zone::Hand, .. }))
    {
        return Err(invalid_state(
            "Alternative cost lacks an admitted hand-cast spell declaration",
        ));
    }
    if let AbilityKind::Activated { activation } = &ability.kind
        && activation.requirements.source_payment
            == Some(
                np_card_program::artifacts::activation_requirements::ActivationSourcePayment::Exert,
            )
        && !has_exert_payment(
            ev_core::journal(state),
            action.id,
            source,
            paid.payer,
            &ability.id,
        )
    {
        return Err(invalid_state(
            "Activated ability lacks its exact exert payment",
        ));
    }
    if let AbilityKind::Activated { activation } = &ability.kind {
        if !matches!(&action.kind, EventKind::AbilityActivated { payer_cost, .. }
            if *payer_cost == paid.declaration.payer_cost)
        {
            return Err(invalid_state("activation payment witness changed"));
        }
        ev_core::validate_payer_cost(
            state,
            catalog,
            action,
            activation.requirements.source_payment,
            activation.requirements.pay_mana_of_source_chosen_color,
        )?;
    } else if paid.declaration.payer_cost.is_some() {
        return Err(invalid_state("activation payment witness on non-activation"));
    }
    if let AbilityKind::Activated { activation } = &ability.kind
        && activation.requirements.source_payment
            == Some(
                np_card_program::artifacts::activation_requirements::ActivationSourcePayment::PlaceMinusOneMinusOne,
            )
        && (paid.source_payment.is_some()
            || !has_source_counter_placement(
                ev_core::journal(state),
                action.id,
                source,
                paid.payer,
            ))
    {
        return Err(invalid_state(
            "Activation lacks the exact source counter placement payment",
        ));
    }
    let colored_life_payments = ev_core::journal(state)
        .iter()
        .filter(|row| row.id < action.id)
        .find_map(|row| match &row.kind {
            EventKind::ColoredLifeReductionPaid {
                spell,
                actor,
                ability,
                payments,
            } if matches!(&action.kind, EventKind::SpellCast { .. })
                && *spell == source
                && *actor == paid.payer
                && *ability == paid.ability =>
            {
                Some(payments.as_slice())
            }
            _ => None,
        })
        .unwrap_or_default();
    if colored_life_payments
        .iter()
        .map(|payment| &payment.authority)
        .ne(&paid.declaration.colored_life_sources)
    {
        return Err(invalid_state(
            "Cast life reduction differs from its retained payment",
        ));
    }
    cb.actions_printed_symbol_validate_receipt(
        state,
        action,
        paid,
        printed_ability.costs.as_ref(),
    )?;
    let (spent, spent_sources) = match &action.kind {
        EventKind::SpellCast {
            spent,
            spent_sources,
            origin,
            targets,
            kicker_paid,
            addons,
            ..
        } => {
            validate_paid_spell_cast_announcement(
                cb,
                state,
                catalog,
                entry,
                printed_ability,
                ability,
                paid,
                action.id,
                source,
                *origin,
                targets,
                *kicker_paid,
                addons,
            )?;
            (spent, spent_sources)
        }
        EventKind::AbilityActivated {
            spent,
            spent_sources,
            ..
        } => (spent, spent_sources),
        _ => {
            return Err(invalid_state(
                "Paid action is missing its announced mana receipt",
            ));
        }
    };
    if !source_matches
        || paid.payer != entry.object.controller
        || paid.ability != ability.id
        || paid.mana_spent != *spent
        || (cb.actions_uses_native_mana_receipts(state) && paid.spent_sources != *spent_sources)
        || activated_damage && paid.source_damage.is_none()
        || cycling && paid.source_payment.is_none()
        || catalog.schema_version() >= 5
            && source_cost.is_some()
            && paid.source_payment.is_none()
    {
        return Err(invalid_state(
            "Stack payment differs from its announce binding",
        ));
    }
    validate_paid_activation_x_and_counter(cb, state, ability, paid, action)?;
    Ok(())
}

#[allow(clippy::too_many_arguments)]
fn validate_paid_spell_cast_announcement<C: SchedulerHostCallbacks>(
    cb: &C,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    printed_ability: &AbilityDefinition,
    ability: &AbilityDefinition,
    paid: &PaidCostReceipt,
    action_id: EventId,
    source: ObjectRef,
    origin: Zone,
    targets: &[Target],
    kicker_paid: bool,
    addons: &[np_rules_state_data::artifacts::cost::DeclaredAddon],
) -> Result<(), Error> {
    use np_rules_state_data::events::EventKind; use ev_zone::zone::EventKindExt as _;
    use np_rules_scheduler_core::scheduler::invalid_state;

    if ability
        .costs
        .as_ref()
        .is_some_and(|cost| cost.per_target_mana.is_some())
        && targets.len() != entry.object.targets.len()
    {
        return Err(invalid_state(
            "Saved targets changed the cast's per-target mana count",
        ));
    }
    if catalog.schema_version() >= 5 && kicker_paid != paid.declaration.kicker_paid {
        return Err(invalid_state(
            "Cast announcement differs from its paid Kicker declaration",
        ));
    }
    if catalog.schema_version() >= 6 && addons != paid.declaration.addons.as_slice() {
        return Err(invalid_state(
            "Cast announcement differs from its paid repeatable addon declaration",
        ));
    }
    if ability
        .costs
        .as_ref()
        .is_some_and(|spec| spec.random_discard == 1)
    {
        ev_dep::departures::validate_random_spell_discard(
            state,
            source,
            paid.payer,
            &paid.ability,
            action_id,
        )?;
    }
    if let Some(amount) = ability.costs.as_ref().and_then(|cost| cost.kicker_life)
        && kicker_paid
    {
        let life = paid
            .activation_price
            .and_then(|price| price.life_payment)
            .filter(|event| *event < action_id)
            .and_then(|event| ev_core::event_at(state, event))
            .ok_or_else(|| invalid_state("Kicker life payment lacks its committed debit"))?;
        if !matches!(life.kind, EventKind::LifeChanged { seat, delta }
                if seat == paid.payer && delta < 0 && delta.unsigned_abs() == amount)
            || !life
                .cause
                .and_then(|id| ev_core::event_at(state, id))
                .is_some_and(|row| {
                    row.id < life.id
                        && row.kind.matches_cast_arrival(
                            origin,
                            paid.announced_source,
                            source,
                        )
                })
        {
            return Err(invalid_state(
                "Kicker debit differs from its source, payer or price",
            ));
        }
    }
    cb.actions_validate_cast_method_receipt(
        state,
        catalog,
        entry,
        printed_ability,
        origin,
    )?;
    Ok(())
}

fn validate_paid_activation_x_and_counter<C: SchedulerHostCallbacks>(
    cb: &C,
    state: &State,
    ability: &AbilityDefinition,
    paid: &PaidCostReceipt,
    action: &Event,
) -> Result<(), Error> {
    use np_card_program::artifacts::{AbilityKind, cost::CostSlotId};
    use np_rules_state_data::events::EventKind; use ev_dom::counters::PaidCounterRemoval;
    use np_rules_scheduler_core::scheduler::invalid_state;

    let authored_loyalty_x = ability.costs.as_ref().is_some_and(|price| price.loyalty_x);
    if let EventKind::AbilityActivated { loyalty_x, .. } = &action.kind
        && (*loyalty_x != paid.declaration.announced_x.filter(|_| authored_loyalty_x)
            || loyalty_x.is_some() != authored_loyalty_x)
    {
        return Err(invalid_state(
            "Loyalty X differs from its committed announcement",
        ));
    }
    if let EventKind::AbilityActivated { channel_x, .. } = &action.kind {
        let authored_channel_x = cb.effects_is_hand_channel_damage_x(ability);
        if *channel_x != paid.declaration.announced_x.filter(|_| authored_channel_x)
            || channel_x.is_some() != authored_channel_x
        {
            return Err(invalid_state(
                "Channel X differs from its committed activation",
            ));
        }
    }
    let counter_cost = match &ability.kind {
        AbilityKind::Activated { activation }
            if ability.costs.as_ref().is_some_and(|c| c.loyalty_x) =>
        {
            let amount = paid
                .declaration
                .announced_x
                .ok_or_else(|| invalid_state("Missing announced loyalty"))?;
            if activation.cost.loyalty_delta != Some(0)
                || activation.requirements.source_counter.is_some()
            {
                return Err(invalid_state("Inconsistent loyalty price"));
            }
            (amount > 0).then_some(
                np_card_program::artifacts::activation_requirements::SourceCounterCost {
                    counter: CounterKind::Loyalty,
                    amount,
                    any_kind: false,
                },
            )
        }
        AbilityKind::Activated { activation } => {
            activation.requirements.source_counter.or_else(|| {
                let delta = activation.cost.loyalty_delta.filter(|delta| *delta < 0)?;
                Some(
                    np_card_program::artifacts::activation_requirements::SourceCounterCost {
                        counter: CounterKind::Loyalty,
                        amount: delta.unsigned_abs(),
                        any_kind: false,
                    },
                )
            })
        }
        _ => None,
    };
    match (counter_cost, paid.counter) {
        (None, None) => {}
        (Some(cost), Some(receipt))
            if (receipt.object, receipt.counter, receipt.amount)
                == (paid.announced_source, cost.counter, cost.amount)
                && receipt.removal < action.id =>
        {
            ev_dom::counters::validate_paid_counter_removal(
                state,
                receipt.removal,
                &PaidCounterRemoval {
                    payer: paid.payer,
                    ability: paid.ability.clone(),
                    slot: CostSlotId::SOURCE,
                    subject: receipt.object,
                    counter: receipt.counter,
                    amount: receipt.amount,
                },
            )?;
        }
        _ => {
            return Err(invalid_state(
                "Stack counter payment differs from its authored price",
            ));
        }
    }
    Ok(())
}

fn validate_paid_objects<C: SchedulerHostCallbacks>(
    cb: &C,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    ability: &AbilityDefinition,
    paid: &PaidCostReceipt,
    action: &Event,
) -> Result<(), Error> {
    use np_rules_scheduler_core::scheduler::invalid_state;

    for choice in &paid.objects {
        if catalog.schema_version() >= 5 && choice.departure_event >= action.id {
            return Err(invalid_state(
                "Paid object departure must precede announcement",
            ));
        }
        validate_paid_object_choice(cb, state, catalog, entry, ability, paid, action.id, choice)?;
    }
    Ok(())
}

fn validate_paid_object_choice<C: SchedulerHostCallbacks>(
    cb: &C,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    ability: &AbilityDefinition,
    paid: &PaidCostReceipt,
    action_id: EventId,
    choice: &np_rules_state_data::artifacts::cost::PaidObjectCost,
) -> Result<(), Error> {
    use np_card_program::artifacts::{
        cast_permissions::CastMethod,
        cost::ObjectCost,
        selected_cost::SourceRelation,
    };
    use ev_dep::departures::DepartureReceiptExt as _; use np_rules_state_data::events::PaidDepartureKind;
    use np_rules_scheduler_core::scheduler::invalid_state;

    let authored = ability
        .costs
        .as_ref()
        .and_then(|cost| cost.object_with_kicker(choice.slot, paid.declaration.kicker_paid));
    let resolved = if matches!(authored, Some(ObjectCost::Alternative { .. })) {
        let (object, _) = ability
            .costs
            .as_ref()
            .and_then(|c| cb.actions_supported_sacrifice_or_mana(c))
            .ok_or_else(|| invalid_state("Unrecognized alternative sacrifice receipt"))?;
        if paid.declaration.alternative_option != Some(0) {
            return Err(invalid_state(
                "Mana alternative cannot have paid object receipts",
            ));
        }
        Some(object)
    } else {
        authored
    };
    let receipt = match resolved {
        None if ability
            .costs
            .as_ref()
            .and_then(|cost| cost.squad_discard_slot())
            == Some(choice.slot) =>
        {
            let receipt = ev_dep::departures::paid_selected_departure(
                state,
                choice.object,
                choice.departure_event,
                paid.payer,
                &paid.ability,
                choice.slot,
                choice.occurrence,
                PaidDepartureKind::Discard,
            )?;
            if choice.tap_paid
                || choice.object.id == paid.announced_source.id
                || receipt.before.origin != Zone::Hand
                || receipt.before.owner != paid.payer
                || receipt.before.discard_actor != Some(paid.payer)
            {
                return Err(invalid_state(
                    "squad discard receipt differs from its original hand occurrence",
                ));
            }
            receipt
        }
        Some(ObjectCost::Discard) => {
            if choice.tap_paid {
                return Err(invalid_state(
                    "Discard cost receipt cannot be a tap payment",
                ));
            }
            ev_dep::departures::paid_departure(
                state,
                choice.object,
                choice.departure_event,
                paid.payer,
                &paid.ability,
                choice.slot,
                PaidDepartureKind::Discard,
            )?
        }
        Some(ObjectCost::Sacrifice { .. }) => {
            if choice.tap_paid {
                return Err(invalid_state(
                    "Sacrifice cost receipt cannot be a tap payment",
                ));
            }
            ev_dep::departures::paid_departure(
                state,
                choice.object,
                choice.departure_event,
                paid.payer,
                &paid.ability,
                choice.slot,
                PaidDepartureKind::Sacrifice,
            )?
        }
        Some(ObjectCost::RemoveCounter {
            source_relation,
            include_suspended_exile,
            ..
        }) => {
            return validate_paid_counter_removal_choice(
                state,
                paid,
                choice,
                *source_relation,
                *include_suspended_exile,
            );
        }
        Some(ObjectCost::RevealCreature { colorless }) => {
            if choice.tap_paid || choice.departure_event >= action_id {
                return Err(invalid_state(
                    "Creature reveal must precede its own cast",
                ));
            }
            ev_core::revealed_payment::verify(state, paid, *choice, *colorless)?;
            return Ok(());
        }
        Some(
            ObjectCost::Blight { amount, .. } | ObjectCost::CounterPlacement { amount, .. },
        ) => {
            if choice.tap_paid {
                return Err(invalid_state(
                    "Counter cost receipt must not be marked tap-paid",
                ));
            }
            match ev_core::event_at(state, choice.departure_event).map(|row| &row.kind) {
                Some(EventKind::CounterPlaced {
                    subject,
                    counter,
                    amount: placed,
                    actor,
                    ..
                }) if *subject == choice.object
                    && *actor == Some(paid.payer)
                    && counter == "-1/-1"
                    && *placed == *amount =>
                {
                    return Ok(());
                }
                _ => {
                    return Err(invalid_state(
                        "Counter cost receipt does not match its committed counter placement",
                    ));
                }
            }
        }
        Some(
            cost @ (ObjectCost::Selected { .. }
            | ObjectCost::TapOther { .. }
            | ObjectCost::TapMultiple { .. }
            | ObjectCost::ExileFromGraveyard { .. }
            | ObjectCost::DiscardMultiple { .. }),
        ) => {
            let Some(receipt) = validate_paid_selected_choice(cb, state, paid, choice, cost)? else {
                return Ok(());
            };
            receipt
        }
        Some(ObjectCost::LifePayment { .. } | ObjectCost::AnnouncedXLife) => {
            return Err(invalid_state(
                "Life payment cost cannot be paid with an object departure",
            ));
        }
        Some(ObjectCost::Alternative { .. }) => {
            return Err(invalid_state(
                "Alternative additional cost continuation is not yet supported",
            ));
        }
        None if paid.declaration.cast_method == CastMethod::Escape => {
            validate_paid_escape_choice(cb, state, catalog, entry, paid, choice)?
        }
        None => {
            return Err(invalid_state(
                "Paid departure does not name a committed price slot",
            ));
        }
    };
    if choice.object == paid.announced_source
        && (receipt.before.definition != entry.object.program.card
            || paid
                .source_damage
                .is_some_and(|damage| receipt.damage_source() != Some(damage)))
    {
        return Err(invalid_state(
            "Paid selection changed its original source facts",
        ));
    }
    Ok(())
}

fn validate_paid_counter_removal_choice(
    state: &State,
    paid: &PaidCostReceipt,
    choice: &np_rules_state_data::artifacts::cost::PaidObjectCost,
    source_relation: np_card_program::artifacts::selected_cost::SourceRelation,
    include_suspended_exile: bool,
) -> Result<(), Error> {
    use np_card_program::artifacts::selected_cost::SourceRelation;
    use np_rules_scheduler_core::scheduler::invalid_state;

    if choice.tap_paid {
        return Err(invalid_state(
            "Counter removal cost receipt must not be marked tap-paid",
        ));
    }
    if source_relation == SourceRelation::Another && choice.object.id == paid.announced_source.id {
        return Err(invalid_state(
            "Counter removal cost cannot pay with the source card itself",
        ));
    }
    let cause = ev_core::CounterPaymentCause {
        payer: paid.payer,
        ability: paid.ability.clone(),
        slot: choice.slot,
    };
    match ev_core::event_at(state, choice.departure_event).map(|row| &row.kind) {
        Some(EventKind::CounterRemoved {
            subject,
            counter,
            amount,
            payment: Some(actual_cause),
            actor: None,
        }) if *subject == choice.object
            && *amount > 0
            && actual_cause == &cause
            && (!include_suspended_exile
                || (*amount == 1 && counter == ev_core::counter_name(CounterKind::Time))) =>
        {
            Ok(())
        }
        _ => Err(invalid_state(
            "Counter removal cost receipt does not match its committed event",
        )),
    }
}

fn validate_paid_selected_choice<'a, C: SchedulerHostCallbacks>(
    cb: &C,
    state: &'a State,
    paid: &PaidCostReceipt,
    choice: &np_rules_state_data::artifacts::cost::PaidObjectCost,
    cost: &np_card_program::artifacts::cost::ObjectCost,
) -> Result<Option<&'a np_rules_state_data::events::departures::DepartureReceipt>, Error> {
    use np_card_program::artifacts::selected_cost::{PayerAccess, SelectedOperation, SourceRelation};
    use np_rules_state_data::events::PaidDepartureKind;
    use np_rules_scheduler_core::scheduler::invalid_state;

    let term = cost
        .to_selected_cost()
        .ok_or_else(|| invalid_state("Object cost could not be normalized to a selected cost"))?;
    term.validate()
        .map_err(|_| invalid_state("Selected cost term is invalid"))?;
    if term.source_relation == SourceRelation::Another
        && choice.object.id == paid.announced_source.id
    {
        return Err(invalid_state(
            "Selected cost cannot pay with the source card itself",
        ));
    }
    let expects_tap = term.operation == SelectedOperation::Tap;
    if choice.tap_paid != expects_tap {
        return Err(invalid_state(
            "Selected cost receipt tap flag differs from its authored operation",
        ));
    }
    if expects_tap {
        ev_dom::tap::validate_selected_tap_payment(
            state,
            choice.departure_event,
            choice.object,
            paid.payer,
            &paid.ability,
            choice.slot,
            choice.occurrence,
        )?;
        return Ok(None);
    }
    let kind = match term.operation {
        SelectedOperation::Sacrifice => PaidDepartureKind::Sacrifice,
        SelectedOperation::Discard => PaidDepartureKind::Discard,
        SelectedOperation::Exile => PaidDepartureKind::Exile,
        SelectedOperation::ReturnToOwnerHand => PaidDepartureKind::ReturnToOwnerHand,
        SelectedOperation::Tap => unreachable!("handled above"),
    };
    let receipt = ev_dep::departures::paid_selected_departure(
        state,
        choice.object,
        choice.departure_event,
        paid.payer,
        &paid.ability,
        choice.slot,
        choice.occurrence,
        kind,
    )?;
    if let Some(history) = term.predicate.as_ref().and_then(|p| p.damage_history)
        && !cb.actions_matches_damage_history_before(
            state,
            choice.object,
            paid.payer,
            history,
            Some(choice.departure_event),
        )
    {
        return Err(invalid_state(
            "Selected payment lacks its prior damage history",
        ));
    }
    if receipt.before.origin != term.access.zone() {
        return Err(invalid_state(
            "Selected cost departure originated outside its authored payer zone",
        ));
    }
    match term.access {
        PayerAccess::ControlledBattlefield if receipt.before.controller != paid.payer => {
            return Err(invalid_state(
                "Selected battlefield payment did not belong to the payer",
            ));
        }
        PayerAccess::OwnHand if receipt.before.owner != paid.payer => {
            return Err(invalid_state(
                "Selected hand payment did not belong to the payer",
            ));
        }
        PayerAccess::OwnGraveyard
            if receipt.before.owner != paid.payer || receipt.before.physical.is_none() =>
        {
            return Err(invalid_state(
                "Selected graveyard payment must be a physical card owned by the payer",
            ));
        }
        _ => {}
    }
    if kind == PaidDepartureKind::Exile && receipt.destination != Zone::Exile {
        return Err(invalid_state(
            "Selected exile payment did not move the card to exile",
        ));
    }
    Ok(Some(receipt))
}

fn validate_paid_escape_choice<'a, C: SchedulerHostCallbacks>(
    _cb: &C,
    state: &'a State,
    catalog: &Catalog,
    entry: &StackEntry,
    paid: &PaidCostReceipt,
    choice: &np_rules_state_data::artifacts::cost::PaidObjectCost,
) -> Result<&'a np_rules_state_data::events::departures::DepartureReceipt, Error> {
    use np_card_program::artifacts::{AbilityKind, cast_permissions::CastPermission};
    use np_rules_state_data::events::PaidDepartureKind;
    use np_rules_scheduler_core::scheduler::invalid_state;

    let escape_term = catalog
        .card(&entry.object.program.card)
        .and_then(|card| {
            card.abilities.iter().find_map(|def| match &def.kind {
                AbilityKind::CastPermission {
                    permission: permission @ CastPermission::Escape { .. },
                } => permission.escape_exile_term(),
                _ => None,
            })
        })
        .filter(|term| term.is_escape_graveyard_exile())
        .ok_or_else(|| {
            invalid_state("Escape departure does not match an authored Escape exile cost")
        })?;
    if choice.tap_paid || choice.object.id == paid.announced_source.id {
        return Err(invalid_state(
            "Escape exile payment must be a distinct non-tap graveyard card",
        ));
    }
    let receipt = ev_dep::departures::paid_selected_departure(
        state,
        choice.object,
        choice.departure_event,
        paid.payer,
        &paid.ability,
        choice.slot,
        choice.occurrence,
        PaidDepartureKind::Exile,
    )?;
    if receipt.before.origin != escape_term.access.zone()
        || receipt.before.owner != paid.payer
        || receipt.before.physical.is_none()
        || receipt.destination != Zone::Exile
    {
        return Err(invalid_state(
            "Escape exile departure did not exile a physical own graveyard card",
        ));
    }
    Ok(receipt)
}

fn validate_paid_additional_costs<C: SchedulerHostCallbacks>(
    cb: &C,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    ability: &AbilityDefinition,
    paid: &PaidCostReceipt,
    action: &Event,
) -> Result<(), Error> {
    use np_card_program::artifacts::{AbilityKind, CardType, cost::CostSlotId};
    use np_rules_state_data::events::{EventKind, PaidDepartureKind};
    use np_rules_layers::CharacteristicFactsExt as _;
    use np_rules_scheduler_core::scheduler::invalid_state;

    let waterbend = match &ability.kind {
        AbilityKind::Activated { activation } => activation
            .requirements
            .waterbend
            .map(|bound| (bound, activation.cost.tap_source)),
        _ => None,
    };
    let announced_waterbend = match &action.kind {
        EventKind::AbilityActivated { waterbend, .. } => waterbend.as_ref(),
        _ => None,
    };
    if announced_waterbend != paid.declaration.waterbend.as_ref() {
        return Err(invalid_state(
            "Waterbend receipt differs from the announced price or tap events",
        ));
    }
    match (waterbend, &paid.declaration.waterbend) {
        (None, None) => {}
        (Some((bound, reserve_source)), Some(price)) => {
            let spent: u64 = paid.mana_spent.into_iter().map(u64::from).sum();
            if catalog.schema_version() < 6
                || price.taps.len() > usize::from(bound)
                || spent + price.taps.len() as u64 != u64::from(price.adjusted_generic)
            {
                return Err(invalid_state(
                    "Waterbend payment does not cover the locked price",
                ));
            }
            let mut seen = std::collections::BTreeSet::new();
            let mut previous = None;
            for (occurrence, &(object, event)) in price.taps.iter().enumerate() {
                if !seen.insert(object.id)
                    || (reserve_source && object == paid.announced_source)
                    || event >= action.id
                    || previous.is_some_and(|earlier| earlier >= event)
                {
                    return Err(invalid_state(
                        "Invalid Waterbend payment order or subject",
                    ));
                }
                previous = Some(event);
                ev_dom::tap::validate_selected_tap_payment(
                    state,
                    event,
                    object,
                    paid.payer,
                    &paid.ability,
                    CostSlotId::WATERBEND,
                    occurrence as u16,
                )?;
                if !matches!(
                    ev_core::event_at(state, event).map(|record| &record.kind),
                    Some(EventKind::TapChanged { before, .. })
                        if before.has_type(CardType::Artifact)
                            || before.has_type(CardType::Creature)
                ) {
                    return Err(invalid_state(
                        "Waterbend tap lacks eligible prior characteristics",
                    ));
                }
            }
        }
        _ => {
            return Err(invalid_state(
                "Waterbend price and paid declaration disagree",
            ));
        }
    }
    if !paid.declaration.conspire_paid.is_empty() {
        if catalog.schema_version() < 6 {
            return Err(invalid_state(
                "Conspire payment requires schema version 6",
            ));
        }
        let spec = ability
            .costs
            .as_ref()
            .ok_or_else(|| invalid_state("Conspire payment lacks an authored CostSpec"))?;
        let mut occ: u16 = 0;
        for payment in &paid.declaration.conspire_paid {
            if !spec
                .conspire
                .iter()
                .any(|entry| entry.instance_id == payment.instance_id)
            {
                return Err(invalid_state(
                    "Conspire payment names an unauthored instance_id",
                ));
            }
            for &creature in &payment.creatures {
                let matched = ev_core::journal(state).iter().any(|ev| {
                    ev.id < action.id
                        && ev_dom::tap::validate_selected_tap_payment(
                            state,
                            ev.id,
                            creature,
                            paid.payer,
                            &paid.ability,
                            CostSlotId::CONSPIRE_TAP,
                            occ,
                        )
                        .is_ok()
                });
                if !matched {
                    return Err(invalid_state(
                        "Conspire tap payment lacks a matching pre-announcement tap event",
                    ));
                }
                occ = occ.checked_add(1).ok_or_else(|| {
                    invalid_state("Conspire tap payment occurrence overflow")
                })?;
            }
        }
    }
    if let Some(bargain_obj) = paid.declaration.bargain_sacrifice {
        if catalog.schema_version() < 6 {
            return Err(invalid_state(
                "Bargain sacrifice requires schema version 6",
            ));
        }
        if !ability.costs.as_ref().is_some_and(|spec| spec.has_bargain()) {
            return Err(invalid_state(
                "Bargain sacrifice lacks an authored BargainCostSpec",
            ));
        }
        let matched = ev_core::journal(state).iter().any(|ev| {
            ev.id < action.id
                && ev_dep::departures::paid_selected_departure(
                    state,
                    bargain_obj,
                    ev.id,
                    paid.payer,
                    &paid.ability,
                    CostSlotId::BARGAIN_SACRIFICE,
                    0,
                    PaidDepartureKind::Sacrifice,
                )
                .is_ok_and(|receipt| {
                    receipt.before.origin == Zone::Battlefield
                        && receipt.before.controller == paid.payer
                })
        });
        if !matched {
            return Err(invalid_state(
                "Bargain sacrifice lacks a matching pre-announcement sacrifice event",
            ));
        }
    }
    if !paid.declaration.casualty_paid.is_empty() {
        if catalog.schema_version() < 6 {
            return Err(invalid_state(
                "Casualty sacrifice requires schema version 6",
            ));
        }
        let spec = ability
            .costs
            .as_ref()
            .ok_or_else(|| invalid_state("Casualty sacrifice lacks an authored CostSpec"))?;
        for (occ_idx, payment) in paid.declaration.casualty_paid.iter().enumerate() {
            if !spec
                .casualty
                .iter()
                .any(|entry| entry.instance_id == payment.instance_id)
            {
                return Err(invalid_state(
                    "Casualty sacrifice names an unauthored instance_id",
                ));
            }
            let occ = u16::try_from(occ_idx)
                .map_err(|_| invalid_state("Casualty sacrifice occurrence overflow"))?;
            let matched = ev_core::journal(state).iter().any(|ev| {
                ev.id < action.id
                    && ev_dep::departures::paid_selected_departure(
                        state,
                        payment.creature,
                        ev.id,
                        paid.payer,
                        &paid.ability,
                        CostSlotId::CASUALTY_SACRIFICE,
                        occ,
                        PaidDepartureKind::Sacrifice,
                    )
                    .is_ok_and(|receipt| {
                        receipt.before.origin == Zone::Battlefield
                            && receipt.before.controller == paid.payer
                    })
            });
            if !matched {
                return Err(invalid_state(
                    "Casualty sacrifice lacks a matching pre-announcement sacrifice event",
                ));
            }
        }
    }
    let _ = cb.actions_validate_paid_ninjutsu_return(
        state,
        catalog,
        entry,
        ability,
        paid,
        action.id,
    )?;
    cb.actions_validate_paid_splice(
        state,
        catalog,
        entry,
        ability,
        paid,
        action.id,
    )?;
    Ok(())
}

#[allow(clippy::too_many_arguments)]
fn validate_paid_source_payment(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    ability: &AbilityDefinition,
    paid: &PaidCostReceipt,
    action: &Event,
    source_cost: Option<(Zone, np_rules_state_data::events::PaidDepartureKind)>,
    cycling: bool,
) -> Result<(), Error> {
    use np_card_program::artifacts::AbilityKind;
    use ev_dep::departures::DepartureReceiptExt as _; use np_rules_state_data::events::EventKind;
    use np_rules_scheduler_core::scheduler::invalid_state;

    if let Some(payment) = paid.source_payment {
        if catalog.schema_version() >= 5 && payment.departure_event >= action.id {
            return Err(invalid_state(
                "Paid source departure must precede announcement",
            ));
        }
        let (origin, kind) = source_cost.ok_or_else(|| {
            invalid_state("Paid departure does not match an authored source cost")
        })?;
        let receipt = ev_dep::departures::paid_departure(
            state,
            payment.object,
            payment.departure_event,
            paid.payer,
            &paid.ability,
            payment.slot,
            kind,
        )?;
        if receipt.before.origin != origin
            || receipt.before.definition != entry.object.program.card
        {
            return Err(invalid_state("Paid departure changed the source binding"));
        }
        if cycling
            && let AbilityKind::Activated { activation } = &ability.kind
            && activation.cost.life_payment > 0
        {
            let paid_life = ev_core::journal(state)
                .iter()
                .filter(|event| {
                    event.id < payment.departure_event
                        && matches!(&event.kind,
                            EventKind::ActivationLifePaid { seat, source, ability, amount }
                                if *seat == paid.payer
                                    && *source == payment.object
                                    && ability == &paid.ability
                                    && *amount == activation.cost.life_payment)
                })
                .count();
            if paid_life != 1 {
                return Err(invalid_state(
                    "Cycling lacks its exact pre-discard life payment",
                ));
            }
        }
        if paid
            .source_damage
            .is_some_and(|damage| receipt.damage_source() != Some(damage))
        {
            return Err(invalid_state(
                "Paid damage source differs from its pre-cost receipt",
            ));
        }
    }
    Ok(())
}


fn quote_from_flow(quote: FlowPaymentQuote) -> PaymentQuote {
    PaymentQuote {
        next: quote.next,
        can_finish: quote.can_finish,
        price: quote.price,
        updates: quote
            .updates
            .into_iter()
            .map(|u| QuoteDomainUpdate {
                slot: u.slot,
                domain: match u.domain {
                    FlowQuotedSlotDomain::Unchanged => serde_json::json!({ "kind": "unchanged" }),
                    FlowQuotedSlotDomain::Inactive => serde_json::json!({ "kind": "inactive" }),
                    FlowQuotedSlotDomain::Constrained { min, max, options } => {
                        serde_json::json!({
                            "kind": "constrained",
                            "min": min,
                            "max": max,
                            "options": options,
                        })
                    }
                },
            })
            .collect(),
    }
}

fn work_from_flow(work: FlowWork) -> Work {
    match work {
        FlowWork::Issue(seat, kind) => Work::Issue(seat, kind),
        FlowWork::Priority(seat) => Work::Priority(seat),
        FlowWork::OpenRound => Work::OpenRound,
        FlowWork::ContinueOpening => Work::ContinueOpening,
        FlowWork::BeginTurn { fixture } => Work::BeginTurn { fixture },
        FlowWork::Enter(step) => Work::Enter(step),
        FlowWork::Resolve => Work::Resolve,
        FlowWork::DamageAssignments => Work::DamageAssignments,
        FlowWork::Check(after) => Work::Check(after),
        FlowWork::PlaceWaiting { resume, recheck } => Work::PlaceWaiting { resume, recheck },
        FlowWork::PlaceBatch { triggers, resume } => Work::PlaceBatch { triggers, resume },
        FlowWork::Done => Work::Done,
    }
}

fn zone_progress_from_rt(progress: ev_zone::zone::ZoneProgress) -> ZoneProgress {
    match progress {
        ev_zone::zone::ZoneProgress::Complete(draft) => ZoneProgress::Complete(ZoneDraft(Box::new(draft))),
        ev_zone::zone::ZoneProgress::Awaiting(cont) => ZoneProgress::Awaiting(cont),
    }
}

fn downcast_zone_draft(draft: ZoneDraft) -> Result<ev_zone::zone::ZoneDraft, Error> {
    draft
        .0
        .downcast::<ev_zone::zone::ZoneDraft>()
        .map(|b| *b)
        .map_err(|_| np_rules_scheduler_core::scheduler::invalid_state("Invalid opaque ZoneDraft"))
}

fn damage_progress_from_rt(progress: ev_dom::damage::DamageProgress) -> DamageProgress {
    match progress {
        ev_dom::damage::DamageProgress::Complete(draft) => DamageProgress::Complete(DamageDraft(Box::new(draft))),
        ev_dom::damage::DamageProgress::Awaiting(cont) => DamageProgress::Awaiting(cont),
    }
}

fn downcast_damage_draft(draft: DamageDraft) -> Result<ev_dom::damage::DamageDraft, Error> {
    draft
        .0
        .downcast::<ev_dom::damage::DamageDraft>()
        .map(|b| *b)
        .map_err(|_| np_rules_scheduler_core::scheduler::invalid_state("Invalid opaque DamageDraft"))
}

fn draw_result_from_rt(r: ev_dom::draw_progress::DrawResult) -> DrawResult {
    match r {
        ev_dom::draw_progress::DrawResult::Prohibited => DrawResult::Prohibited,
        ev_dom::draw_progress::DrawResult::ExiledForTurn => DrawResult::ExiledForTurn,
        ev_dom::draw_progress::DrawResult::Empty => DrawResult::Empty,
        ev_dom::draw_progress::DrawResult::Drawn { card, event, arrival } => DrawResult::Drawn { card, event, arrival },
        ev_dom::draw_progress::DrawResult::Replaced { arrival } => DrawResult::Replaced { arrival },
    }
}

#[allow(dead_code)] fn rt_aura_placement(p: AuraPlacement) -> np_rules_combat::attachments::AuraPlacement {
    match p {
        AuraPlacement::Spell => np_rules_combat::attachments::AuraPlacement::Spell,
        AuraPlacement::Effect => np_rules_combat::attachments::AuraPlacement::Effect,
    }
}

fn aura_placement_from_rt(p: np_rules_combat::attachments::AuraPlacement) -> AuraPlacement {
    match p {
        np_rules_combat::attachments::AuraPlacement::Spell => AuraPlacement::Spell,
        np_rules_combat::attachments::AuraPlacement::Effect => AuraPlacement::Effect,
    }
}

fn child_request_to_flow(req: ChildRequest) -> fl_child_cast::ChildRequest {
    fl_child_cast::ChildRequest {
        source: req.source,
        origin: req.origin,
        limit: req.limit,
        authority: req.authority,
    }
}

fn turn_boundary_from_flow(b: np_rules_scheduler_flows::turn_agenda::TurnBoundary) -> TurnBoundary {
    match b {
        np_rules_scheduler_flows::turn_agenda::TurnBoundary::Begun(entry) => TurnBoundary::Begun(entry),
        np_rules_scheduler_flows::turn_agenda::TurnBoundary::Skipped { entry, grant } => TurnBoundary::Skipped { entry, grant },
        np_rules_scheduler_flows::turn_agenda::TurnBoundary::Departed(entry) => TurnBoundary::Departed(entry),
    }
}

impl<C: SchedulerHostCallbacks> SchedulerCoreHost for SchedulerAdapter<C> {
    fn profile_scope(&self, _name: &'static str) {}

    // --- Actions ---
    fn actions_priority_offers(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        context: PriorityContext,
    ) -> Result<Vec<Offer>, Error> {
        self.0.actions_priority_offers(state, catalog, actor, context)
    }

    fn actions_apply_priority_offer(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: &SeatId,
        context: PriorityContext,
        offer: &Offer,
        selection: &Selection,
    ) -> Result<ActionOutcome, Error> {
        self.0.actions_apply_priority_offer(state, catalog, actor, context, offer, selection)
    }

    fn actions_quote_payment(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: &SeatId,
        context: PriorityContext,
        offer: &Offer,
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error> {
        self.0.actions_quote_payment(state, catalog, actor, context, offer, prefix)
    }

    fn actions_resolution_mana_quote(
        &self,
        state: &State,
        catalog: &Catalog,
        request: &ResolutionManaRequest,
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error> {
        self.0.actions_resolution_mana_quote(state, catalog, request, prefix)
    }

    fn actions_quote_trigger_targets(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
        ability: &AbilityDefinition,
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error> {
        self.0.actions_quote_trigger_targets(state, catalog, trigger, ability, prefix)
    }

    fn actions_quote_reflexive_trigger_targets(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
        targets: &[TargetRequirement],
        groups: &[TargetGroup],
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error> {
        self.0.actions_quote_reflexive_trigger_targets(state, catalog, trigger, targets, groups, prefix)
    }

    fn actions_bound_mode_parts_for_entry<'a>(
        &self,
        ability: &'a AbilityDefinition,
        entry: &StackEntry,
    ) -> Result<Vec<BoundModePart>, Error> {
        self.0.actions_bound_mode_parts_for_entry(ability, entry)
    }

    fn actions_validate_stack_declaration(
        &self,
        catalog: &Catalog,
        entry: &StackEntry,
        ability: &AbilityDefinition,
    ) -> Result<(), Error> {
        self.0.actions_validate_stack_declaration(catalog, entry, ability)
    }

    fn actions_validate_stack_declaration_with_x(
        &self,
        catalog: &Catalog,
        entry: &StackEntry,
        ability: &AbilityDefinition,
        x: Option<u32>,
    ) -> Result<(), Error> {
        self.0.actions_validate_stack_declaration_with_x(catalog, entry, ability, x)
    }

    fn actions_validate_reflexive_stack_declaration(
        &self,
        catalog: &Catalog,
        entry: &StackEntry,
        targets: &[TargetRequirement],
        groups: &[TargetGroup],
    ) -> Result<(), Error> {
        self.0.actions_validate_reflexive_stack_declaration(catalog, entry, targets, groups)
    }

    fn actions_trigger_target_slots(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
        ability: &AbilityDefinition,
    ) -> Result<Option<Vec<ChoiceSlot>>, Error> {
        self.0.actions_trigger_target_slots(state, catalog, trigger, ability)
    }

    fn actions_reflexive_trigger_target_slots(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
        targets: &[TargetRequirement],
        groups: &[TargetGroup],
    ) -> Result<Option<Vec<ChoiceSlot>>, Error> {
        self.0.actions_reflexive_trigger_target_slots(state, catalog, trigger, targets, groups)
    }

    fn actions_announced_trigger_declaration(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
        ability: &AbilityDefinition,
        selection: &Selection,
    ) -> Result<DeclaredTriggerTargets, Error> {
        self.0.actions_announced_trigger_declaration(state, catalog, trigger, ability, selection)
    }

    fn actions_announced_reflexive_trigger_declaration(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
        targets: &[TargetRequirement],
        groups: &[TargetGroup],
        selection: &Selection,
    ) -> Result<DeclaredTriggerTargets, Error> {
        self.0.actions_announced_reflexive_trigger_declaration(state, catalog, trigger, targets, groups, selection)
    }

    fn actions_spell_default_destination(
        &self,
        _state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Zone, Error> {
        self.0.actions_spell_default_destination(catalog, entry)
    }

    fn actions_open_ward_payment(
        &self,
        state: &State,
        catalog: &Catalog,
        request: &WardPaymentRequest,
    ) -> Result<Option<Offer>, Error> {
        self.0.actions_open_ward_payment(state, catalog, request)
    }

    fn actions_submit_ward_payment(
        &self,
        state: &mut State,
        catalog: &Catalog,
        request: &WardPaymentRequest,
        selection: &Selection,
    ) -> Result<WardResolutionOutcome, Error> {
        self.0.actions_submit_ward_payment(state, catalog, request, selection)
    }

    fn actions_prepare_ward_triggers(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        targets: &[Target],
    ) -> Result<Vec<PreparedWard>, Error> {
        self.0.actions_prepare_ward_triggers(state, catalog, actor, targets)
    }

    fn actions_uses_native_prepayment_placement(&self, state: &State) -> bool {
        self.0.actions_uses_native_prepayment_placement(state)
    }

    fn actions_uses_native_mana_receipts(&self, state: &State) -> bool {
        self.0.actions_uses_native_mana_receipts(state)
    }

    fn actions_paid_mana_counter_prohibition(&self, state: &State, entry: &StackEntry) -> bool {
        self.0.actions_paid_mana_counter_prohibition(state, entry)
    }

    fn actions_sealed_counter_prohibition(&self, _state: &State, entry: &StackEntry) -> bool {
        self.0.actions_sealed_counter_prohibition(entry)
    }

    fn actions_can_ignore_ordinary_mana(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        offer: &Offer,
    ) -> Result<bool, Error> {
        self.0.actions_can_ignore_ordinary_mana(state, catalog, actor, offer)
    }

    fn actions_validate_cast_method_receipt(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
    ) -> Result<(), Error> {
        Ok(())
    }

    fn actions_validate_paid_activation_price(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
    ) -> Result<(), Error> {
        Ok(())
    }

    fn actions_validate_paid_ninjutsu_return(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
    ) -> Result<(), Error> {
        Ok(())
    }

    fn actions_validate_paid_splice(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
    ) -> Result<(), Error> {
        Ok(())
    }

    fn actions_validate_printed_symbol_receipt(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
    ) -> Result<(), Error> {
        Ok(())
    }

    fn actions_is_disguised_spell(&self, _state: &State, entry: &StackEntry) -> bool {
        self.0.actions_is_disguised_spell(entry)
    }

    fn actions_disguise_spell_ability(&self, id: &str) -> Option<AbilityDefinition> {
        self.0.actions_disguise_spell_ability(id)
    }

    fn actions_disguise_spell_program(
        &self,
        _catalog: &Catalog,
        _entry: &StackEntry,
    ) -> Option<ProgramRef> {
        None
    }

    fn actions_disguise_reveal_current(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
    ) -> Result<(), Error> {
        Ok(())
    }

    fn actions_disguise_reveal_eliminated(
        &self,
        state: &mut State,
        seats: Option<&[SeatId]>,
    ) -> Result<(), Error> {
        self.0.actions_disguise_reveal_eliminated(state, seats)
    }

    fn actions_graveyard_flashback_expire(&self, state: &mut State) -> Result<(), Error> {
        self.0.actions_graveyard_flashback_expire(state)
    }

    fn actions_graveyard_flashback_disclosed_modes(
        &self,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Vec<ModeId> {
        self.0.actions_graveyard_flashback_disclosed_modes(catalog, entry)
    }

    fn actions_prepared_cast_has_binding(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        paid: &PaidCostReceipt,
    ) -> bool {
        self.0.actions_prepared_cast_has_binding(state, catalog, entry, paid)
    }

    fn actions_validate_paid_action_receipts(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        ability: &AbilityDefinition,
        source_damage: bool,
    ) -> Result<(), Error> {
        use np_rules_state_data::events::PaidDepartureKind;
        use np_rules_scheduler_core::scheduler::{
            continuation::expected_source_cost,
            invalid_state,
            placement::restored_action_matches,
            types::StackKind,
        };

        let announcement = entry
            .action_announcement
            .map(|event| {
                ev_core::event_at(state, event)
                    .filter(|row| restored_action_matches(self, catalog, state, entry, &row.kind))
                    .ok_or_else(|| invalid_state("Stack action lost its committed announcement"))
            })
            .transpose()?;
        if !self.0.actions_has_route_bound_life_price(state, catalog, entry, ability) {
            self.0.actions_validate_paid_activation_price(state, entry, ability)?;
        }
        let activated_damage = entry.object.kind == StackKind::ActivatedAbility && source_damage;
        let source_cost = expected_source_cost(ability)?;
        let cycling = source_cost == Some((Zone::Hand, PaidDepartureKind::Discard));
        let Some(paid) = &entry.paid_cost else {
            return validate_unpaid_stack_entry(
                state,
                catalog,
                entry,
                ability,
                activated_damage,
                cycling,
            );
        };
        let priced = resolve_priced_paid_ability(&self.0, state, catalog, entry, ability, paid)?;
        let effective = priced.as_deref().unwrap_or(ability);
        let action = announcement
            .ok_or_else(|| invalid_state("Paid action is missing its committed announcement"))?;
        validate_paid_action_header(
            &self.0,
            state,
            catalog,
            entry,
            ability,
            effective,
            paid,
            action,
            activated_damage,
            source_cost,
            cycling,
        )?;
        validate_paid_objects(&self.0, state, catalog, entry, effective, paid, action)?;
        validate_paid_additional_costs(&self.0, state, catalog, entry, effective, paid, action)?;
        validate_paid_source_payment(
            state,
            catalog,
            entry,
            effective,
            paid,
            action,
            source_cost,
            cycling,
        )?;
        Ok(())
    }

    fn actions_bound_group(
        &self,
        groups: &[DeclaredTargetGroup],
        targets: &[Target],
        group: TargetGroupId,
    ) -> Result<Vec<Target>, Error> {
        self.0.actions_bound_group(groups, targets, group).map(|s| s.to_vec())
    }

    fn actions_commit_land_play(
        &self,
        state: &mut State,
        catalog: &Catalog,
        context: PriorityContext,
        announcement: &LandAnnouncement,
        draft: ZoneDraft,
    ) -> Result<EventKind, Error> {
        self.0.actions_commit_land_play(state, catalog, context, announcement.clone(), draft)
    }

    fn actions_sneak_resolution_options(
        &self,
        state: &State,
        entry: &StackEntry,
        source: ObjectRef,
    ) -> Result<ZoneOptions, Error> {
        self.0.actions_sneak_resolution_options(state, entry, source)
    }

    fn actions_disguise_spell_program_for_entry(
        &self,
        _catalog: &Catalog,
        _entry: &StackEntry,
    ) -> Option<ProgramRef> {
        None
    }

    fn actions_validate_stack_entry_paid_cost(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        ability: &AbilityDefinition,
    ) -> Result<(), Error> {
        if !self.0.actions_has_route_bound_life_price(state, catalog, entry, ability) {
            self.0.actions_validate_paid_activation_price(state, entry, ability)?;
        }
        Ok(())
    }

    fn actions_validate_ward_payment_request(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _request: &WardPaymentRequest,
        _entry: &StackEntry,
    ) -> Result<(), Error> {
        Ok(())
    }

    // --- Attachments ---
    fn attachments_prepare_aura_entry(
        &self,
        state: &State,
        catalog: &Catalog,
        enchant: &AuraEnchant,
        source: ObjectRef,
        controller: SeatId,
        entry: AuraEntry,
    ) -> Result<AuraEntryProgress, Error> {
        let rt_entry = match entry {
            AuraEntry::SpellTarget(o) => np_rules_combat::attachments::AuraEntry::SpellTarget(o),
            AuraEntry::SpellTargetPlayer(s) => np_rules_combat::attachments::AuraEntry::SpellTargetPlayer(s),
            AuraEntry::EffectRecipient(o) => np_rules_combat::attachments::AuraEntry::EffectRecipient(o),
            AuraEntry::EffectPlayer(s) => np_rules_combat::attachments::AuraEntry::EffectPlayer(s),
            AuraEntry::Unspecified => np_rules_combat::attachments::AuraEntry::Unspecified,
        };
        Ok(
            match np_rules_combat::attachments::prepare_aura_entry(self.0.combat_host(), state, catalog, enchant, source, controller, rt_entry)? {
                np_rules_combat::attachments::AuraEntryProgress::Attach(a) => AuraEntryProgress::Attach(PreparedAuraAttachment {
                    source: a.source,
                    origin: a.origin,
                    controller: a.controller,
                    recipient: a.recipient,
                    placement: aura_placement_from_rt(a.placement),
                }),
                np_rules_combat::attachments::AuraEntryProgress::Choose(c) => AuraEntryProgress::Choose(c),
                np_rules_combat::attachments::AuraEntryProgress::NoEntry(f) => AuraEntryProgress::NoEntry(match f {
                    np_rules_combat::attachments::AuraEntryFailure::RemainInOrigin => AuraEntryFailure::RemainInOrigin,
                    np_rules_combat::attachments::AuraEntryFailure::StackToOwnersGraveyard => {
                        AuraEntryFailure::StackToOwnersGraveyard
                    }
                }),
            },
        )
    }

    fn attachments_bestowed_enchant(
        &self,
        catalog: &Catalog,
        card: &Card,
    ) -> Option<AuraEnchant> {
        np_rules_combat::attachments::bestowed_enchant(catalog, card)
    }

    // --- Combat ---
    fn combat_reconcile_after_departure(
        &self,
        catalog: &Catalog,
        state: &mut State,
    ) -> Result<(), Error> {
        np_rules_combat::combat::reconcile_after_departure(self.0.combat_host(), catalog, state).map_err(Error::from)
    }

    fn combat_damage_stage_facts(&self, state: &State) -> Option<DamageStageFacts> {
        np_rules_combat::combat::damage_stage_facts(state).map(|f| DamageStageFacts { receipt: f.receipt })
    }

    fn combat_in_first_strike_step(&self, state: &State) -> bool {
        np_rules_combat::combat::in_first_strike_step(state)
    }

    fn combat_has_attackers(&self, state: &State) -> bool {
        np_rules_combat::combat::has_attackers(state)
    }

    fn combat_has_second_damage_step(&self, state: &State) -> bool {
        np_rules_combat::combat::has_second_damage_step(state)
    }

    fn combat_defenders(&self, state: &State) -> Vec<SeatId> {
        np_rules_combat::combat::defenders(self.0.combat_host(), state)
    }

    fn combat_begin_with_receipt_and_taxes(
        &self,
        catalog: &Catalog,
        state: &mut State,
        step_event: EventId,
    ) -> Result<(), Error> {
        np_rules_combat::combat::begin_combat_with_receipt_and_taxes(self.0.combat_host(), catalog, state, step_event).map_err(Error::from)
    }

    fn combat_begin_damage_step(&self, catalog: &Catalog, state: &mut State) -> Result<(), Error> {
        np_rules_combat::combat::begin_damage_step(self.0.combat_host(), catalog, state).map_err(Error::from)
    }

    fn combat_end(&self, state: &mut State) -> Result<(), Error> {
        np_rules_combat::combat::end_combat(self.0.combat_host(), state).map_err(Error::from)
    }

    fn combat_automatic_damage(
        &self,
        catalog: &Catalog,
        state: &State,
        actor: SeatId,
    ) -> Result<Option<Vec<np_rules_state_data::combat::damage::DamageAssignment>>, Error> {
        np_rules_combat::combat::automatic_damage(self.0.combat_host(), catalog, state, actor).map_err(Error::from)
    }

    fn combat_pending_damage_actor(&self, state: &State) -> Option<SeatId> {
        np_rules_combat::combat::pending_damage_actor(state)
    }

    fn combat_damage_proposals(
        &self,
        catalog: &Catalog,
        state: &State,
    ) -> Result<Vec<DamageProposal>, Error> {
        np_rules_combat::combat::damage_proposals(self.0.combat_host(), catalog, state).map_err(Error::from)
    }

    fn combat_attacker_offers(
        &self,
        catalog: &Catalog,
        state: &State,
        actor: SeatId,
    ) -> Result<Vec<CombatAttackOption>, Error> {
        np_rules_combat::combat::attacker_offers(self.0.combat_host(), catalog, state, actor)
            .map(|opts| opts.into_iter().map(|o| CombatAttackOption(Box::new(o))).collect())
            .map_err(Error::from)
    }

    fn combat_blocker_offers(
        &self,
        catalog: &Catalog,
        state: &State,
        actor: SeatId,
    ) -> Result<Vec<CombatBlockOption>, Error> {
        np_rules_combat::combat::blocker_offers(self.0.combat_host(), catalog, state, actor)
            .map(|opts| opts.into_iter().map(|o| CombatBlockOption(Box::new(o))).collect())
            .map_err(Error::from)
    }

    fn combat_declare_attackers(
        &self,
        catalog: &Catalog,
        state: &mut State,
        actor: SeatId,
        attackers: &[AttackAssignment],
    ) -> Result<(), Error> {
        np_rules_combat::combat::declare_attackers(self.0.combat_host(), catalog, state, actor, attackers).map_err(Error::from)
    }

    fn combat_declare_blockers(
        &self,
        catalog: &Catalog,
        state: &mut State,
        actor: SeatId,
        blockers: &[BlockAssignment],
    ) -> Result<(), Error> {
        np_rules_combat::combat::declare_blockers(self.0.combat_host(), catalog, state, actor, blockers).map_err(Error::from)
    }

    fn combat_assign_damage(
        &self,
        catalog: &Catalog,
        state: &mut State,
        actor: SeatId,
        assignments: &[np_rules_state_data::combat::damage::DamageAssignment],
    ) -> Result<(), Error> {
        np_rules_combat::combat::assign_damage(self.0.combat_host(), catalog, state, actor, assignments).map_err(Error::from)
    }

    fn combat_offer(
        &self,
        state: &State,
        catalog: &Catalog,
        prompt: &CombatPrompt,
        actor: SeatId,
    ) -> Result<Vec<Offer>, Error> {
        Ok(vec![np_rules_combat::combat::offer(self.0.combat_host(), catalog, state, actor, *prompt)?])
    }

    fn combat_submit(
        &self,
        catalog: &Catalog,
        state: &mut State,
        actor: SeatId,
        prompt: CombatPrompt,
        selection: &Selection,
    ) -> Result<(), Error> {
        np_rules_combat::combat::submit(self.0.combat_host(), catalog, state, actor, prompt, selection).map_err(Error::from)
    }

    fn combat_publish_blocking_outcome(
        &self,
        catalog: &Catalog,
        state: &mut State,
    ) -> Result<(), Error> {
        np_rules_combat::combat::publish_blocking_outcome(self.0.combat_host(), catalog, state).map_err(Error::from)
    }

    fn combat_finish_damage_step_with_receipt(
        &self,
        state: &mut State,
        receipts: Vec<EventId>,
    ) -> Result<Option<EventId>, Error> {
        np_rules_combat::combat::finish_damage_step_with_receipt(self.0.combat_host(), state, receipts).map_err(Error::from)
    }

    fn combat_validate_checkpoint(&self, catalog: &Catalog, state: &State) -> Result<(), Error> {
        np_rules_combat::combat::validate_checkpoint(self.0.combat_host(), catalog, state).map_err(Error::from)
    }

    fn combat_enlist_validate_restored(
        &self,
        catalog: &Catalog,
        state: &State,
    ) -> Result<(), Error> {
        np_rules_combat::combat::enlist::validate_restored(self.0.combat_host(), catalog, state).map_err(Error::from)
    }

    // --- Effects ---
    fn effects_validate_continuation(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        cont: &EffectContinuation,
    ) -> Result<(), Error> {
        self.0.effects_validate_continuation(state, catalog, entry, cont)
    }

    fn effects_continuation_actor(&self, cont: &EffectContinuation) -> SeatId {
        self.0.effects_continuation_actor(cont)
    }

    fn effects_resolve_next_instruction(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<EffectProgress, Error> {
        self.0.effects_resolve_next_instruction(state, catalog, entry)
    }

    fn effects_resume_instruction(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        cont: EffectContinuation,
        selection: &Selection,
        grant: NativeDecisionReceipt,
    ) -> Result<EffectProgress, Error> {
        self.0.effects_resume_instruction(state, catalog, entry, cont, selection, grant)
    }

    fn effects_optional_effect_body<'a>(
        &self,
        catalog: &'a Catalog,
        cont: &EffectContinuation,
        entry: &StackEntry,
    ) -> Option<&'a [Operation]> {
        self.0.effects_optional_effect_body(catalog, cont, entry)
    }

    fn effects_authorized_library_prompt(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        cont: &EffectContinuation,
        viewer: SeatId,
    ) -> Result<Option<AuthorizedLibraryPrompt>, Error> {
        self.0.effects_authorized_library_prompt(state, catalog, entry, cont, viewer)
    }

    fn effects_authorized_private_prompt(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        cont: &EffectContinuation,
        viewer: SeatId,
    ) -> Result<Option<AuthorizedPrivatePrompt>, Error> {
        self.0.effects_authorized_private_prompt(state, catalog, entry, cont, viewer)
    }

    fn effects_tomb_prompt(&self, cont: &EffectContinuation) -> Option<TombPrompt> {
        self.0.effects_tomb_prompt(cont).map(|p| TombPrompt {
            title: p.title,
            prior: p.prior,
        })
    }

    fn effects_held_zone_choice<'a>(&self, cont: &'a EffectContinuation) -> Option<&'a ZoneChoice> {
        self.0.effects_held_zone_choice(cont)
    }

    fn effects_bounded_hand_cast_request(
        &self,
        cont: &EffectContinuation,
    ) -> Option<BoundedHandCastInfo> {
        self.0.effects_bounded_hand_cast_request(cont)
    }

    fn effects_resolution_mana_request(
        &self,
        cont: &EffectContinuation,
    ) -> Option<ResolutionManaRequest> {
        self.0.effects_resolution_mana_request(cont)
    }

    fn effects_pending_child_cast_offers(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        cont: &EffectContinuation,
    ) -> Result<Vec<Offer>, Error> {
        self.0.effects_pending_child_cast_offers(state, catalog, entry, cont)
    }

    fn effects_quote_pending_child_cast(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        cont: &EffectContinuation,
        offer: &Offer,
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error> {
        self.0.effects_quote_pending_child_cast(state, catalog, entry, cont, offer, prefix)
    }

    fn effects_reconcile_linked_exile_departures(
        &self,
        catalog: &Catalog,
        state: &mut State,
        _actor: Option<SeatId>,
    ) -> Result<LinkedReturnOutcome, Error> {
        self.0.effects_reconcile_linked_exile_departures(catalog, state)
    }

    fn effects_reconcile_earthbend_returns(
        &self,
        catalog: &Catalog,
        state: &mut State,
        _actor: Option<SeatId>,
    ) -> Result<EarthbendReturnOutcome, Error> {
        self.0.effects_reconcile_earthbend_returns(catalog, state)
    }

    fn effects_reconcile_static_ascend(
        &self,
        catalog: &Catalog,
        state: &mut State,
    ) -> Result<(), Error> {
        self.0.effects_reconcile_static_ascend(catalog, state)
    }

    fn effects_day_night_advance(
        &self,
        state: &mut State,
        catalog: &Catalog,
        beginning: EventId,
        prior_number: u64,
        prior_active: SeatId,
    ) -> Result<(), Error> {
        self.0.effects_day_night_advance(state, catalog, beginning, prior_number, prior_active)
    }

    fn effects_expire_end_of_turn_control(&self, state: &mut State) -> Result<bool, Error> {
        self.0.effects_expire_end_of_turn_control(state)
    }

    fn effects_untap_turn_attackers(
        &self,
        catalog: &Catalog,
        state: &mut State,
    ) -> Result<(), Error> {
        self.0.effects_untap_turn_attackers(catalog, state)
    }

    fn effects_spell_names_begin_resolution(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        self.0.effects_spell_names_begin_resolution(state, catalog, entry)
    }

    fn effects_spell_names_finish_resolution(
        &self,
        state: &mut State,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        self.0.effects_spell_names_finish_resolution(state, entry)
    }

    fn effects_capture_departing_artifacts(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seats: &[SeatId],
    ) -> Result<BTreeMap<SeatId, u32>, Error> {
        self.0.effects_capture_departing_artifacts(state, catalog, seats)
    }

    fn effects_split_second_granted_active(&self, state: &State, catalog: &Catalog) -> bool {
        self.0.effects_split_second_granted_active(state, catalog)
    }

    fn effects_authorize_stack_counter_target(
        &self,
        state: &State,
        _catalog: &Catalog,
        resolving: &StackEntry,
        target: StackId,
    ) -> Result<(), Error> {
        self.0.effects_authorize_stack_counter_target(state, resolving, target)
    }

    fn effects_authorize_context_stack_counter_target(
        &self,
        state: &State,
        _catalog: &Catalog,
        resolving: &StackEntry,
        target: StackId,
    ) -> Result<(), Error> {
        self.0.effects_authorize_context_stack_counter_target(state, resolving, target)
    }

    fn effects_validate_resolution_targets(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<bool, Error> {
        self.0.effects_validate_resolution_targets(state, catalog, entry)
    }

    fn effects_validate_previous_result(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        self.0.effects_validate_previous_result(state, catalog, entry)
    }

    fn effects_legal_single_change(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        target: Target,
    ) -> Result<bool, Error> {
        self.0.effects_legal_single_change(state, catalog, entry, target)
    }

    fn effects_legal_stack_single_change(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        target: Target,
    ) -> Result<bool, Error> {
        self.0.effects_legal_stack_single_change(state, catalog, entry, target)
    }

    fn effects_reflexive_trigger_parts<'a>(
        &self,
        body: &'a [Operation],
    ) -> (Option<&'a [Operation]>, &'a [TargetRequirement], &'a [TargetGroup]) {
        self.0.effects_reflexive_trigger_parts(body)
    }

    fn effects_validate_replacements(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        replacements: &[Target],
    ) -> Result<Vec<DeclaredTargetGroup>, Error> {
        self.0.effects_validate_replacements(state, catalog, entry, replacements)
    }

    fn effects_temporary_activation_validate_activation(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        let Some(id) = entry.object.program.ability.as_deref() else {
            return Err(np_rules_scheduler_core::scheduler::invalid_state(
                "temporary activation has no ability id",
            ));
        };
        self.0.effects_temporary_activation_validate_activation(state, catalog, entry, id)
    }

    fn effects_temporary_activation_validate_journal(
        &self,
        state: &State,
        catalog: &Catalog,
    ) -> Result<(), Error> {
        self.0.effects_temporary_activation_validate_journal(state, catalog)
    }

    fn effects_temporary_activation_publish_copy(
        &self,
        catalog: &Catalog,
        state: &mut State,
        original: StackId,
        copy: StackId,
    ) -> Result<(), Error> {
        self.0.effects_temporary_activation_publish_copy(catalog, state, original, copy)
    }

    fn effects_temporary_activation_definition(
        &self,
        catalog: &Catalog,
        id: &str,
    ) -> Option<AbilityDefinition> {
        self.0.effects_temporary_activation_definition(catalog, id)
    }

    fn effects_granted_definition(
        &self,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Option<AbilityDefinition> {
        self.0.effects_granted_definition(catalog, entry)
    }

    fn effects_paid_verse_limit(&self, state: &State, entry: &StackEntry) -> Result<u16, Error> {
        self.0.effects_paid_verse_limit(state, entry)
    }

    fn effects_terminal_source_arrival(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Option<ZoneArrival>, Error> {
        self.0.effects_terminal_source_arrival(state, catalog, entry)
    }

    fn effects_uses_trigger_context(&self, ability: &AbilityDefinition) -> bool {
        self.0.effects_uses_trigger_context(ability)
    }

    fn effects_bounded_hand_cast_disclosed_equipped_parent(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        source: ObjectRef,
        cause: Option<EventId>,
    ) -> bool {
        self.0.effects_bounded_hand_cast_disclosed_equipped_parent(state, catalog, entry, source, cause)
    }

    fn effects_cipher_disclosed_origin(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        source: ObjectRef,
    ) -> bool {
        self.0.effects_cipher_disclosed_origin(state, catalog, entry, source)
    }

    fn effects_venture_wizard_is_room(&self, catalog: &Catalog, entry: &StackEntry) -> bool {
        self.0.effects_venture_wizard_is_room(catalog, entry)
    }

    fn effects_venture_wizard_disclosed_copy(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        source: ObjectRef,
    ) -> bool {
        self.0.effects_venture_wizard_disclosed_copy(state, catalog, entry, source)
    }

    fn effects_is_hand_channel_damage_x(&self, ability: &AbilityDefinition) -> bool {
        self.0.effects_is_hand_channel_damage_x(ability)
    }

    // --- Events ---
    fn events_emit(&self, state: &mut State, kind: EventKind) -> Result<EventId, Error> {
        ev_core::emit(state, kind).map_err(Error::from)
    }

    fn events_emit_caused(
        &self,
        state: &mut State,
        cause: EventId,
        kind: EventKind,
    ) -> Result<EventId, Error> {
        ev_core::emit_caused(state, cause, kind).map_err(Error::from)
    }

    fn events_commit_opening_draw(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        reason: OpeningDrawReason,
    ) -> Result<DrawResult, Error> {
        let rt_reason = match reason {
            OpeningDrawReason::OpeningHand => ev_dom::draw_progress::OpeningDrawReason::OpeningHand,
            OpeningDrawReason::Mulligan => ev_dom::draw_progress::OpeningDrawReason::Mulligan,
            OpeningDrawReason::HandExileRedraw(ev) => ev_dom::draw_progress::OpeningDrawReason::HandExileRedraw(ev),
        };
        ev_dom::draw_progress::commit_opening_draw(state, catalog, self.0.events_domains_host(), seat, rt_reason)
            .map(draw_result_from_rt)
            .map_err(Error::from)
    }

    fn events_publish_committed_draw(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        mode: DrawMode,
    ) -> Result<(), Error> {
        let rt_mode = match mode {
            DrawMode::Opening => ev_occ::events::DrawMode::Opening,
            DrawMode::DuringPlay => ev_occ::events::DrawMode::DuringPlay,
        };
        ev_occ::occurrences::publish_committed_draw(self.0.events_occurrences_host(), state, catalog, seat, rt_mode)
            .map(|_| ())
            .map_err(Error::from)
    }

    fn events_publish_step(
        &self,
        state: &mut State,
        catalog: &Catalog,
        number: u64,
        active: SeatId,
        step: Step,
    ) -> Result<EventId, Error> {
        ev_occ::occurrences::publish_step(self.0.events_occurrences_host(), state, catalog, number, active, step).map_err(Error::from)
    }

    fn events_publish_action_event(
        &self,
        state: &mut State,
        catalog: &Catalog,
        event: EventKind,
    ) -> Result<EventId, Error> {
        ev_occ::occurrences::publish_action_event(self.0.events_occurrences_host(), state, catalog, event).map_err(Error::from)
    }

    fn events_capture_elimination_departures(
        &self,
        state: &State,
        catalog: &Catalog,
        seats: &[SeatId],
    ) -> Result<EliminationDeparturePlan, Error> {
        ev_dep::departures::capture_elimination_departures(self.0.events_departures_host(), state, catalog, seats)
            .map(|plan| EliminationDeparturePlan(Box::new(plan)))
            .map_err(Error::from)
    }

    fn events_publish_elimination_departures(
        &self,
        state: &mut State,
        _catalog: &Catalog,
        plan: EliminationDeparturePlan,
        actual: &[(ObjectRef, ObjectRef)],
        eliminated: &[(SeatId, EventId)],
    ) -> Result<(), Error> {
        let plan = plan
            .0
            .downcast::<ev_dep::departures::EliminationDeparturePlan>()
            .map(|b| *b)
            .map_err(|_| {
                np_rules_scheduler_core::scheduler::invalid_state(
                    "Invalid opaque EliminationDeparturePlan",
                )
            })?;
        ev_dep::departures::publish_elimination_departures(self.0.events_departures_host(), state, plan, actual, eliminated).map_err(Error::from)
    }

    fn events_reveal_foretold_cards(
        &self,
        state: &mut State,
        seats: Option<&[SeatId]>,
    ) -> Result<(), Error> {
        ev_core::reveal_foretold_cards(state, seats).map_err(Error::from)
    }

    fn events_initiative_departed(
        &self,
        state: &mut State,
        catalog: &Catalog,
        event: EventId,
        active_before: SeatId,
        next: Option<SeatId>,
    ) -> Result<(), Error> {
        ev_dom::initiative::departed(state, catalog, self.0.events_domains_host(), event, active_before, next).map_err(Error::from)
    }

    fn events_waiting_triggers_for_source<'a>(
        &self,
        state: &'a State,
        source: ObjectRef,
    ) -> Vec<&'a Trigger> {
        use ev_core::TriggerStateExt as _;
        state
            .events
            .triggers
            .waiting()
            .filter(|t| t.source == Some(source))
            .collect()
    }

    fn events_enqueue_state_trigger(
        &self,
        state: &mut State,
        spec: TriggerSpec,
        cause: EventId,
    ) -> Result<bool, Error> {
        ev_core::triggers::enqueue_state_trigger(state, spec, cause).map_err(Error::from)
    }

    fn events_state_condition_holds(
        &self,
        state: &State,
        catalog: &Catalog,
        sub: &np_card_program::event_spec::Subscription,
        ctx: MatchContext,
    ) -> Result<bool, Error> {
        
        self.0.events_state_condition_holds(state, catalog, sub, ctx)
    }

    fn events_validate_paid_counter_removal(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
    ) -> Result<(), Error> {
        Ok(())
    }

    fn events_validate_payer_cost(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
    ) -> Result<(), Error> {
        Ok(())
    }

    fn events_validate_selected_tap_payment(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
    ) -> Result<(), Error> {
        Ok(())
    }

    fn events_validate_random_spell_discard(
        &self,
        state: &State,
        spell: ObjectRef,
        payer: SeatId,
        ability: &str,
        cast: EventId,
    ) -> Result<(), Error> {
        ev_dep::departures::validate_random_spell_discard(state, spell, payer, ability, cast)
            .map_err(Error::from)
    }

    fn events_revealed_payment_verify(
        &self,
        _state: &State,
        _paid: &PaidCostReceipt,
    ) -> Result<(), Error> {
        Ok(())
    }

    fn events_attack_target_limit(
        &self,
        state: &State,
        seat: SeatId,
        cause: EventId,
    ) -> Result<u16, Error> {
        ev_dom::mana_production::attack_target_limit(state, seat, cause)
    }

    fn events_counter_name(&self, counter: &CounterKind) -> String {
        ev_core::counter_name(*counter).to_owned()
    }

    fn events_paid_departure(&self, _state: &State, _event: EventId, _object: ObjectRef) -> bool {
        false
    }

    fn events_paid_selected_departure(
        &self,
        _state: &State,
        _event: EventId,
        _objects: &[ObjectRef],
    ) -> bool {
        false
    }

    fn events_equipped_phasing_activation(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Option<(EventId, ObjectRef)> {
        let (event, obj) = np_rules_events_core::phasing::equipped_phasing_activation(state, entry)?;
        Some((event.id, obj?))
    }

    fn events_publish_committed_crime(
        &self,
        state: &mut State,
        catalog: &Catalog,
        placement: EventId,
    ) -> Result<(), Error> {
        ev_occ::occurrences::publish_committed_crime(self.0.events_occurrences_host(), state, catalog, placement).map_err(Error::from)
    }

    fn events_publish_ward_triggers(
        &self,
        state: &mut State,
        cause: EventId,
        source_stack: StackId,
        controller: SeatId,
        wards: Vec<PreparedWard>,
    ) -> Result<(), Error> {
        let rt_wards = wards
            .into_iter()
            .map(|w| np_rules_events_core::ward::PreparedWard {
                source: w.source,
                controller: w.controller,
                card: w.card,
                cost: w.cost,
            })
            .collect();
        np_rules_events_core::ward::publish_ward_triggers(
            state,
            cause,
            source_stack,
            controller,
            rt_wards,
            ev_occ::occurrences::enqueue_discovery,
        )
            .map_err(Error::from)
    }

    fn events_ward_receipt(&self, state: &State, trigger: &Trigger) -> Option<WardPaymentCost> {
        np_rules_events_core::ward::ward_receipt(state, trigger)
    }

    fn events_initiative_is_authored_take(&self, catalog: &Catalog, id: Option<&str>) -> bool {
        ev_dom::initiative::is_authored_take(catalog, id)
    }

    fn events_publish_attack_declaration(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
    ) -> Result<(), Error> {
        Ok(())
    }

    fn events_publish_combat_damage_observers(
        &self,
        state: &mut State,
        catalog: &Catalog,
        receipt: EventId,
    ) -> Result<(), Error> {
        ev_dom::combat_observers::publish_damage(state, catalog, self.0.events_domains_host(), receipt).map_err(Error::from)
    }

    fn events_publish_effect_discard(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        owner: SeatId,
        arrivals: &[ZoneArrival],
        cause: Option<EventId>,
    ) -> Result<(), Error> {
        ev_dep::library_disclosure::publish_effect_discard(self.0.events_departures_host(), state, catalog, actor, owner, arrivals, cause)
            .map(|_| ())
            .map_err(Error::from)
    }

    fn events_publish_face_up_exile_with_duration(
        &self,
        state: &mut State,
        owner: SeatId,
        arrivals: &[ZoneArrival],
        cause: Option<EventId>,
        price: PermittedPlayPrice,
        duration: PlayPermissionDuration,
    ) -> Result<FaceUpExileProof, Error> {
        let proof = ev_dep::library_disclosure::publish_face_up_exile_with_duration(
            state, owner, arrivals, cause, price, duration,
        )
        .map_err(Error::from)?;
        Ok(FaceUpExileProof {
            arrivals: arrivals.to_vec(),
            raw: Box::new(proof),
        })
    }

    fn events_attached_untap_prohibited(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<bool, Error> {
        ev_dom::tap::attached_untap_prohibited(state, catalog, self.0.events_domains_host(), object).map_err(Error::from)
    }

    fn events_effective_draw_amount(
        &self,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
        amount: u32,
    ) -> Result<u32, Error> {
        ev_dom::draw_progress::effective_draw_amount(state, catalog, self.0.events_domains_host(), seat, amount).map_err(Error::from)
    }

    fn events_prepare_resolved_counters(
        &self,
        state: &mut State,
        legs: Vec<ResolvedCounterLeg>,
        actor: Option<SeatId>,
    ) -> Result<ZoneDraft, Error> {
        let rt_legs = legs
            .into_iter()
            .map(|l| ev_dom::counters::ResolvedCounterLeg {
                object: l.object,
                counter: l.counter,
                direction: match l.direction {
                    np_rules_scheduler_core::host::CounterDirection::Place => {
                        ev_dom::counters::CounterDirection::Place
                    }
                    np_rules_scheduler_core::host::CounterDirection::Remove => {
                        ev_dom::counters::CounterDirection::Remove
                    }
                },
                amount: l.amount,
                cause: l.cause,
            })
            .collect();
        let prepared = ev_dom::counters::prepare_resolved_counters_with_actor(state, rt_legs, actor)?;
        Ok(ZoneDraft(Box::new(prepared)))
    }

    fn events_prepare_draw_one(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        cause: Option<EventId>,
    ) -> Result<DrawProgress, Error> {
        match ev_dom::draw_progress::prepare_draw_one(state, catalog, self.0.events_domains_host(), seat, cause).map_err(Error::from)? {
            ev_dom::draw_progress::DrawProgress::Prohibited => Ok(DrawProgress::Prohibited),
            ev_dom::draw_progress::DrawProgress::Empty => Ok(DrawProgress::Empty),
            ev_dom::draw_progress::DrawProgress::Zone(np_rules_events_domains::events::ZoneProgress::Complete(draft)) => {
                Ok(DrawProgress::Zone(ZoneProgress::Complete(ZoneDraft(Box::new(draft)))))
            }
            ev_dom::draw_progress::DrawProgress::Zone(np_rules_events_domains::events::ZoneProgress::Awaiting(cont)) => {
                Ok(DrawProgress::Zone(ZoneProgress::Awaiting(cont)))
            }
        }
    }

    fn events_commit_draw_with_miracle_window(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        draft: Option<ZoneDraft>,
        cause: Option<EventId>,
    ) -> Result<DrawWithReplacementResult, Error> {
        let dom_draft = draft
            .map(|d| {
                d.0.downcast::<np_rules_events_domains::events::ZoneDraft>()
                    .map(|b| *b)
                    .map_err(|_| {
                        np_rules_scheduler_core::scheduler::invalid_state(
                            "Invalid opaque draw ZoneDraft",
                        )
                    })
            })
            .transpose()?;
        match np_rules_events_domains::draw_progress::commit_draw_with_miracle_window(
            state,
            catalog,
            self.0.events_domains_host(),
            seat,
            dom_draft,
            cause,
        )
        .map_err(Error::from)?
        {
            ev_dom::draw_progress::DrawWithReplacementResult::Draw(r) => {
                Ok(DrawWithReplacementResult::Draw(draw_result_from_rt(r)))
            }
            ev_dom::draw_progress::DrawWithReplacementResult::Replaced(r) => Ok(DrawWithReplacementResult::Replaced(
                match r {
                    ev_dom::draw_progress::DrawReplacementOutcome::WonEmptyLibrary { winner, .. } => {
                        DrawReplacementOutcome::WonEmptyLibrary { winner }
                    }
                    _ => DrawReplacementOutcome::Other,
                },
            )),
        }
    }

    fn events_commit_combat_damage(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: DamageDraft,
    ) -> Result<Vec<EventId>, Error> {
        let draft = downcast_damage_draft(draft)?;
        ev_dom::damage::commit_combat_damage(state, catalog, self.0.events_domains_host(), draft).map_err(Error::from)
    }

    fn events_commit_stack_spell_zone(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        draft: ZoneDraft,
        attachment: Option<(&AuraEnchant, PreparedAuraAttachment)>,
    ) -> Result<ZoneArrival, Error> {
        let draft = downcast_zone_draft(draft)?;
        if let Some((enchant, att)) = attachment {
            let rt_att = np_rules_events_zones::host::PreparedAuraAttachment {
                source: att.source,
                origin: att.origin,
                controller: att.controller,
                recipient: att.recipient,
                placement: match att.placement {
                    AuraPlacement::Spell => np_rules_events_zones::host::AuraPlacement::Spell,
                    AuraPlacement::Effect => np_rules_events_zones::host::AuraPlacement::Effect,
                },
            };
            ev_zone::zone::commit_stack_spell_zone_with_attachment(
                self.0.events_zones_host(),
                state,
                catalog,
                entry,
                draft,
                Some((enchant, rt_att)),
            )
            .map_err(Error::from)?
            .into_iter()
            .next()
            .ok_or_else(|| np_rules_scheduler_core::scheduler::invalid_state("Stack spell zone commit produced no arrival"))
        } else {
            ev_zone::zone::commit_stack_spell_zone(self.0.events_zones_host(), state, catalog, entry, draft)
                .map_err(Error::from)?
                .into_iter()
                .next()
                .ok_or_else(|| np_rules_scheduler_core::scheduler::invalid_state("Stack spell zone commit produced no arrival"))
        }
    }

    fn events_move_stack_spell_zone_positioned(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        proposal: ZoneProposal,
        position: Option<LibraryPosition>,
    ) -> Result<ZoneArrival, Error> {
        ev_zone::zone::move_stack_spell_zone_positioned(self.0.events_zones_host(), state, catalog, entry, proposal, position)
            .map_err(Error::from)
    }

    fn events_move_zones(
        &self,
        state: &mut State,
        catalog: &Catalog,
        proposals: Vec<ZoneProposal>,
    ) -> Result<Vec<ZoneArrival>, Error> {
        ev_zone::zone::move_zones(self.0.events_zones_host(), state, catalog, proposals).map_err(Error::from)
    }

    fn events_commit_zone_change_with_demands(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: ZoneDraft,
        demands: BTreeMap<ObjectRef, bool>,
    ) -> Result<Vec<ZoneArrival>, Error> {
        let draft = downcast_zone_draft(draft)?;
        let rt_demands = demands
            .into_iter()
            .map(|(k, effective)| {
                (
                    k,
                    np_rules_events_zones::data_ext::DepartureDemand {
                        effective,
                        ..Default::default()
                    },
                )
            })
            .collect();
        ev_zone::zone::commit_zone_change_with_demands(self.0.events_zones_host(), state, catalog, draft, rt_demands)
            .map_err(Error::from)
    }

    fn events_prepare_resolved_counters_unused(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _object: ObjectRef,
        _counter: CounterKind,
        _amount: u32,
    ) -> Result<ZoneProgress, Error> {
        Err(np_rules_scheduler_core::scheduler::invalid_state(
            "events_prepare_resolved_counters_unused is unused",
        ))
    }

    fn events_commit_counters(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: ZoneDraft,
    ) -> Result<(), Error> {
        let prepared = draft
            .0
            .downcast::<ev_dom::counters::PreparedCounters>()
            .map(|b| *b)
            .map_err(|_| {
                np_rules_scheduler_core::scheduler::invalid_state("Invalid PreparedCounters")
            })?;
        ev_dom::counters::commit_counters_with_catalog(state, catalog, self.0.events_domains_host(), prepared)
            .map(|_| ())
            .map_err(Error::from)
    }

    fn events_retarget_controller_witness(
        &self,
        state: &State,
        event: EventId,
        object: ObjectRef,
        seat: SeatId,
    ) -> bool {
        ev_core::retarget_controller_witness(state, event, object, seat)
    }

    fn events_prepare_zone_with_options(
        &self,
        state: &mut State,
        catalog: &Catalog,
        proposals: Vec<ZoneProposal>,
        options: ZoneOptions,
    ) -> Result<ZoneProgress, Error> {
        ev_zone::zone::prepare_zone_with_options(self.0.events_zones_host(), state, catalog, proposals, options)
            .map(zone_progress_from_rt)
            .map_err(Error::from)
    }

    fn events_resume_zone_change(
        &self,
        state: &mut State,
        catalog: &Catalog,
        cont: ZoneContinuation,
        answer: ZoneSelection,
    ) -> Result<ZoneProgress, Error> {
        ev_zone::zone::resume_zone_change(self.0.events_zones_host(), state, catalog, cont, answer)
            .map(zone_progress_from_rt)
            .map_err(Error::from)
    }

    fn events_commit_zone_change(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: ZoneDraft,
    ) -> Result<Vec<ZoneArrival>, Error> {
        let draft = downcast_zone_draft(draft)?;
        ev_zone::zone::commit_zone_change(self.0.events_zones_host(), state, catalog, draft).map_err(Error::from)
    }

    fn events_prepare_damage(
        &self,
        state: &mut State,
        catalog: &Catalog,
        proposals: Vec<DamageProposal>,
    ) -> Result<DamageProgress, Error> {
        ev_dom::damage::prepare_damage_with_catalog(state, catalog, self.0.events_domains_host(), proposals)
            .map(damage_progress_from_rt)
            .map_err(Error::from)
    }

    fn events_resume_damage(
        &self,
        state: &mut State,
        catalog: &Catalog,
        cont: DamageContinuation,
        selected: ReplacementSelection,
    ) -> Result<DamageProgress, Error> {
        ev_dom::damage::resume_damage_with_catalog(state, catalog, self.0.events_domains_host(), cont, selected)
            .map(damage_progress_from_rt)
            .map_err(Error::from)
    }

    fn events_commit_damage(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: DamageDraft,
    ) -> Result<Option<EventId>, Error> {
        let draft = downcast_damage_draft(draft)?;
        ev_dom::damage::commit_damage_with_catalog(state, catalog, self.0.events_domains_host(), draft)
            .map(|()| None)
            .map_err(Error::from)
    }

    fn events_next_triggers(
        &self,
        state: &mut State,
        _catalog: &Catalog,
    ) -> Result<TriggerProgress, Error> {
        let apnap = np_rules_scheduler_core::scheduler::apnap_order(state);
        match ev_core::triggers::next_triggers(self.0.events_core_host(), state, &apnap).map_err(Error::from)? {
            ev_core::triggers::TriggerProgress::Ready(t) => Ok(TriggerProgress::Ready(t)),
            ev_core::triggers::TriggerProgress::Awaiting(o) => Ok(TriggerProgress::Awaiting(o)),
        }
    }

    fn events_order_triggers(
        &self,
        state: &mut State,
        _catalog: &Catalog,
        order: TriggerOrder,
        chosen: Vec<TriggerId>,
    ) -> Result<Vec<Trigger>, Error> {
        ev_core::triggers::order_triggers(self.0.events_core_host(), state, &order, &chosen).map_err(Error::from)
    }

    fn events_has_waiting_triggers(&self, state: &State) -> bool {
        ev_core::triggers::has_waiting_triggers(state)
    }

    fn events_intervening_condition_holds(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<bool, Error> {
        ev_occ::occurrences::intervening_condition_holds(self.0.events_occurrences_host(), state, catalog, entry).map_err(Error::from)
    }

    fn events_validate_trigger_order(
        &self,
        state: &State,
        _catalog: &Catalog,
        order: &TriggerOrder,
    ) -> Result<(), Error> {
        ev_core::triggers::validate_trigger_order(self.0.events_core_host(), state, order).map_err(Error::from)
    }

    fn events_validate_trigger_receipt(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
    ) -> Result<(), Error> {
        ev_occ::occurrences::validate_trigger_receipt(self.0.events_occurrences_host(), state, catalog, trigger).map_err(Error::from)
    }

    fn events_validate_waiting_trigger_receipts(
        &self,
        state: &State,
        catalog: &Catalog,
    ) -> Result<(), Error> {
        ev_occ::occurrences::validate_waiting_trigger_receipts(self.0.events_occurrences_host(), state, catalog).map_err(Error::from)
    }

    fn events_validate_damage_continuation(
        &self,
        state: &State,
        catalog: &Catalog,
        cont: &DamageContinuation,
    ) -> Result<(), Error> {
        ev_dom::damage::validate_damage_continuation_with_catalog(state, catalog, self.0.events_domains_host(), cont).map_err(Error::from)
    }

    fn events_expire_damage_modifiers(
        &self,
        state: &mut State,
        turn_number: u64,
    ) -> Result<(), Error> {
        ev_dom::damage::expire_damage_modifiers(state, turn_number);
        Ok(())
    }

    fn events_expire_death_exile_marks(
        &self,
        state: &mut State,
        turn_seq: u64,
    ) -> Result<(), Error> {
        ev_dep::destruction_regeneration::expire_death_exile_marks(&mut state.death_exile_marks, turn_seq);
        Ok(())
    }

    fn events_expire_life_gain_prohibitions(&self, state: &mut State) -> Result<(), Error> {
        ev_dom::life_replacement::expire_life_gain_prohibitions(state);
        Ok(())
    }

    fn events_expire_regeneration_shields(&self, state: &mut State) -> Result<(), Error> {
        ev_dep::destruction_regeneration::expire_regeneration_shields(state);
        Ok(())
    }

    fn events_commit_ordinary_taps(
        &self,
        state: &mut State,
        catalog: &Catalog,
        objects: &[ObjectRef],
        tapped: bool,
        cause: CommittedTapCause,
    ) -> Result<(), Error> {
        ev_dom::tap::commit_ordinary_taps(state, catalog, self.0.events_domains_host(), objects, tapped, cause)
            .map(|_| ())
            .map_err(Error::from)
    }

    fn events_move_stack_spell_zone(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        proposal: ZoneProposal,
    ) -> Result<ZoneArrival, Error> {
        ev_zone::zone::move_stack_spell_zone(self.0.events_zones_host(), state, catalog, entry, proposal).map_err(Error::from)
    }

    fn events_resolve_disguised_spell(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        proposal: ZoneProposal,
    ) -> Result<ZoneArrival, Error> {
        ev_zone::zone::resolve_disguised_spell(self.0.events_zones_host(), state, catalog, entry, proposal).map_err(Error::from)
    }

    fn events_granted_turn_loss_firing(&self, state: &State, entry: &StackEntry) -> bool {
        ev_core::triggers::granted_turn_loss_firing(self.0.events_core_host(), state, entry)
    }

    fn events_initiative_is_program(
        &self,
        catalog: &Catalog,
        card: &str,
        ability: Option<&str>,
    ) -> bool {
        ev_dom::initiative::is_program(catalog, card, ability)
    }

    fn events_initiative_validate_stack(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        ev_dom::initiative::validate_stack(state, catalog, self.0.events_domains_host(), entry).map_err(Error::from)
    }

    fn events_player_speed_is_inherent_program(&self, program: &ProgramRef) -> bool {
        ev_dom::player_speed::is_inherent_program(program)
    }

    fn events_player_speed_is_inherent_trigger(&self, trigger: &Trigger) -> bool {
        ev_dom::player_speed::is_inherent_trigger(trigger)
    }

    fn events_player_speed_resolve_increase(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        ev_dom::player_speed::resolve_increase(state, entry).map_err(Error::from)
    }

    fn events_player_speed_validate_stack(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        ev_dom::player_speed::validate_stack(state, catalog, self.0.events_domains_host(), entry).map_err(Error::from)
    }

    fn events_subscriptions_reconcile(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
    ) -> Result<(), Error> {
        Ok(())
    }

    fn events_event_scope(&self, event: &Event) -> EventScope {
        match ev_core::event_context::event_scope(event) {
            ev_core::event_context::EventScope::Public => EventScope::Public,
            ev_core::event_context::EventScope::Seat(s) => EventScope::Seat(s),
            ev_core::event_context::EventScope::Internal => EventScope::Internal,
        }
    }

    fn events_hand_change_owner(&self, state: &State, event: EventId) -> Option<SeatId> {
        ev_core::event_context::hand_change_owner(state, event)
    }

    // --- Layers ---
    fn layers_current_characteristics(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, Error> {
        np_rules_layers::CharacteristicRead::new(self.0.layer_host(), state, catalog).current(object)
    }

    fn layers_hand_limit(
        &self,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
    ) -> Result<HandLimit, Error> {
        Ok(match np_rules_layers::hand_limit(self.0.layer_host(), state, catalog, seat)? {
            np_rules_layers::HandLimit::Limited(n) => HandLimit::Limited(n),
            np_rules_layers::HandLimit::Unlimited => HandLimit::Unlimited,
        })
    }

    fn layers_public_condition_holds(
        &self,
        state: &State,
        catalog: &Catalog,
        condition: &PublicCondition,
        ctx: MatchContext,
        subject: Option<ObjectRef>,
    ) -> Result<bool, Error> {
        np_rules_layers::public_condition_holds(
            self.0.layer_host(),
            state,
            catalog,
            condition,
            np_rules_layers::MatchContext { controller: ctx.controller, source: ctx.source },
            subject,
        )
    }

    fn layers_matches(
        &self,
        state: &State,
        catalog: &Catalog,
        predicate: &ObjectPredicate,
        object: ObjectRef,
        ctx: MatchContext,
    ) -> Result<bool, Error> {
        let read = np_rules_layers::CharacteristicRead::new(self.0.layer_host(), state, catalog);
        let lctx = np_rules_layers::MatchContext { controller: ctx.controller, source: ctx.source };
        Ok(read.current(object)?.is_some_and(|facts| np_rules_layers::predicates::matches(&facts, predicate, lctx)))
    }

    fn layers_select_battlefield(
        &self,
        state: &State,
        catalog: &Catalog,
        predicate: &ObjectPredicate,
        ctx: MatchContext,
    ) -> Result<Vec<ObjectRef>, Error> {
        np_rules_layers::predicates::select_battlefield(
            self.0.layer_host(),
            state,
            catalog,
            predicate,
            np_rules_layers::MatchContext { controller: ctx.controller, source: ctx.source },
        )
    }

    fn layers_active_source_abilities(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<ActiveAbilitiesSnapshot>, Error> {
        let read = np_rules_layers::CharacteristicRead::new(self.0.layer_host(), state, catalog);
        Ok(np_rules_layers::active_source_abilities(&read, object)?.map(|a| ActiveAbilitiesSnapshot {
            owner_definition_id: a.registry_owner.id.clone(),
            abilities: a.programs.iter().cloned().collect(),
        }))
    }

    fn layers_expire_end_of_combat(&self, state: &mut State) -> Result<(), Error> {
        np_rules_layers::expire_end_of_combat(state);
        Ok(())
    }

    fn layers_expire_end_of_turn(&self, state: &mut State) -> Result<(), Error> {
        np_rules_layers::expire_end_of_turn(state);
        Ok(())
    }

    fn layers_expire_on_recipient_controller_untap(
        &self,
        state: &mut State,
        active: SeatId,
    ) -> Result<(), Error> {
        np_rules_layers::expire_on_recipient_controller_untap(state, active);
        Ok(())
    }

    fn layers_expire_on_turn_advance(&self, state: &mut State) -> Result<(), Error> {
        np_rules_layers::expire_on_turn_advance(state);
        Ok(())
    }

    fn layers_expire_on_upkeep(&self, state: &mut State) -> Result<(), Error> {
        np_rules_layers::expire_on_upkeep(state);
        Ok(())
    }

    fn layers_printed_mana_value_for_face(
        &self,
        card: &CardDefinition,
        face: FaceState,
        zone: Zone,
    ) -> u32 {
        np_rules_layers::printed_mana_value_for_face(card, face, zone)
    }

    // --- SBA ---
    fn sba_prepare(
        &self,
        catalog: &Catalog,
        state: &State,
        apnap: &[SeatId],
    ) -> Result<SbaProgress, Error> {
        self.0.sba_prepare(catalog, state, apnap)
    }

    fn sba_commit(
        &self,
        catalog: &Catalog,
        state: &mut State,
        plan: SbaPlan,
    ) -> Result<SbaCommit, Error> {
        self.0.sba_commit(catalog, state, plan)
    }

    fn sba_choice(
        &self,
        _catalog: &Catalog,
        _state: &State,
        cont: &SbaContinuation,
    ) -> Result<SbaChoice, Error> {
        Ok(self.0.sba_choice(cont))
    }

    fn sba_destruction_choice(
        &self,
        _catalog: &Catalog,
        _state: &State,
        cont: &SbaDestructionContinuation,
    ) -> Result<DestructionChoice, Error> {
        Ok(self.0.sba_destruction_choice(cont))
    }

    fn sba_resume(
        &self,
        catalog: &Catalog,
        state: &mut State,
        apnap: &[SeatId],
        cont: SbaContinuation,
        selection: SbaSelection,
    ) -> Result<SbaProgress, Error> {
        self.0.sba_resume(catalog, state, apnap, cont, selection)
    }

    fn sba_resume_destruction(
        &self,
        catalog: &Catalog,
        state: &mut State,
        apnap: &[SeatId],
        cont: SbaDestructionContinuation,
        selection: DestructionSelection,
    ) -> Result<SbaProgress, Error> {
        self.0.sba_resume_destruction(catalog, state, apnap, cont, selection)
    }

    fn sba_complete_commander_zone(
        &self,
        catalog: &Catalog,
        state: &mut State,
        apnap: &[SeatId],
        decision: CommanderZoneDecision,
        move_to_command: bool,
    ) -> Result<SbaCommit, Error> {
        self.0.sba_complete_commander_zone(catalog, state, apnap, decision, move_to_command)
    }

    fn sba_validate_continuation(
        &self,
        catalog: &Catalog,
        state: &State,
        cont: &SbaContinuation,
    ) -> Result<(), Error> {
        let apnap = np_rules_scheduler_core::scheduler::apnap_order(state);
        self.0.sba_validate_continuation(catalog, state, &apnap, cont)
    }

    fn sba_validate_destruction_continuation(
        &self,
        catalog: &Catalog,
        state: &State,
        cont: &SbaDestructionContinuation,
    ) -> Result<(), Error> {
        let apnap = np_rules_scheduler_core::scheduler::apnap_order(state);
        self.0.sba_validate_destruction_continuation(catalog, state, &apnap, cont)
    }

    // --- State ---
    fn state_advance_revision(&self, state: &mut State) -> Result<u64, Error> {
        state.advance_revision().map_err(Error::from)
    }

    fn state_bottom_hand(
        &self,
        state: &mut State,
        seat: SeatId,
        cards: &[ObjectRef],
    ) -> Result<(), Error> {
        state.bottom_hand(self.0.state_host(), seat, cards).map_err(Error::from)
    }

    fn state_return_hand_to_library(&self, state: &mut State, seat: SeatId) -> Result<(), Error> {
        state.return_hand_to_library(self.0.state_host(), seat).map(|_| ()).map_err(Error::from)
    }

    fn state_shuffle_library(&self, state: &mut State, seat: SeatId) -> Result<(), Error> {
        state.shuffle_library(seat).map_err(Error::from)
    }

    fn state_clear_mana(&self, state: &mut State, seat: SeatId) -> Result<(), Error> {
        state.clear_mana(seat).map_err(Error::from)
    }

    fn state_clear_mana_reversibility(&self, state: &mut State, seat: SeatId) -> Result<(), Error> {
        state.clear_mana_reversibility(seat).map_err(Error::from)
    }

    fn state_begin_player_turn(&self, state: &mut State, active: SeatId) -> Result<(), Error> {
        state
            .begin_player_turn(active)
            .map(|_| ())
            .map_err(Error::from)
    }

    fn state_begin_player_upkeep(
        &self,
        state: &mut State,
        active: SeatId,
        number: u64,
        occurrence: u64,
    ) -> Result<(), Error> {
        state
            .begin_player_upkeep(active, number, occurrence)
            .map(|_| ())
            .map_err(Error::from)
    }

    fn state_expire_play_permissions_after_upkeep(
        &self,
        state: &mut State,
        active: SeatId,
        own_turn: u64,
    ) {
        state.expire_play_permissions_after_upkeep(active, own_turn);
    }

    fn state_expire_play_permissions_at_upkeep(
        &self,
        state: &mut State,
        active: SeatId,
        own_turn: u64,
    ) {
        state.expire_play_permissions_at_upkeep(active, own_turn);
    }

    fn state_expire_play_permissions_at_cleanup(
        &self,
        state: &mut State,
        active: SeatId,
        own_turn: u64,
    ) {
        state.expire_play_permissions_at_cleanup(active, own_turn);
    }

    fn state_consume_next_untap_skip(
        &self,
        state: &mut State,
        object: ObjectRef,
    ) -> Result<bool, Error> {
        state.consume_next_untap_skip(object).map_err(Error::from)
    }

    fn state_retain_and_check_untap_source_locks(
        &self,
        state: &mut State,
        object: ObjectRef,
    ) -> Result<bool, Error> {
        state
            .retain_and_check_untap_source_locks(object)
            .map_err(Error::from)
    }

    fn state_expire_actor_untap(&self, state: &mut State, active: SeatId) -> Vec<ObjectRef> {
        state.expire_actor_untap(active).into_iter().collect()
    }

    fn state_set_tapped(
        &self,
        state: &mut State,
        object: ObjectRef,
        tapped: bool,
    ) -> Result<(), Error> {
        state.set_tapped(self.0.state_host(), object, tapped).map_err(Error::from)
    }

    fn state_end_bestow_on_stack(&self, state: &mut State, source: ObjectRef) -> Result<(), Error> {
        state.end_bestow_on_stack(source).map_err(Error::from)
    }

    fn state_record_ability_resolution(&self, state: &mut State, source: ObjectRef, ability: &str) {
        state.record_ability_resolution(source, ability);
    }

    fn state_next_cast_is_uncounterable(&self, state: &State, entry: &StackEntry) -> bool {
        state.next_cast_is_uncounterable(entry)
    }

    fn state_mark_exile_designation(
        &self,
        state: &mut State,
        owner: SeatId,
        object: ObjectRef,
        kind: ExileDesignationKind,
    ) -> Result<(), Error> {
        state
            .mark_exile_designation(owner, object, kind)
            .map(|_| ())
            .map_err(Error::from)
    }

    fn state_bank_play_permissions(
        &self,
        state: &mut State,
        proof: &FaceUpExileProof,
    ) -> Result<(), Error> {
        let rt_proof = proof
            .raw
            .downcast_ref::<ev_dep::library_disclosure::FaceUpExileProof>()
            .ok_or_else(|| np_rules_scheduler_core::scheduler::invalid_state("Invalid FaceUpExileProof"))?;
        let state_proof = np_rules_state::host::FaceUpExileProof::new(
            rt_proof.event(),
            rt_proof.actor(),
            rt_proof.price(),
            rt_proof.issued_own_turn(),
            rt_proof.duration(),
            rt_proof.issued_turn(),
            rt_proof.arrivals().to_vec(),
        );
        state.bank_play_permissions(self.0.state_host(), &state_proof).map(|_| ()).map_err(Error::from)
    }

    fn state_cleanup_end_of_turn(&self, state: &mut State) -> Result<(), Error> {
        state.clear_damage();
        Ok(())
    }

    fn state_has_stun_counter(&self, state: &State, object: ObjectRef) -> bool {
        state.has_stun_counter(object)
    }

    fn state_synthetic_token_exists(&self, state: &State, object: ObjectRef) -> bool {
        state.synthetic_token_form(object).is_some()
    }

    fn state_exile_designation(
        &self,
        state: &State,
        object: ObjectRef,
    ) -> Option<ExileDesignation> {
        state.exile_designation(object)
    }

    fn state_effective_first_player_draws(&self, state: &State) -> bool {
        state.config().effective_first_player_draws(state.players().len())
    }

    fn state_draw(
        &self,
        state: &mut State,
        seat: SeatId,
        count: usize,
    ) -> Result<Vec<ObjectRef>, Error> {
        state.draw(self.0.state_host(), seat, count).map_err(Error::from)
    }

    fn state_reconcile_soulbond(&self, state: &mut State, catalog: &Catalog) -> Result<(), Error> {
        state.reconcile_soulbond(self.0.state_host(), catalog).map(|_| ()).map_err(Error::from)
    }

    fn state_recognized_incarnation(&self, state: &State, object: ObjectRef) -> bool {
        state.recognized_incarnation(object)
    }

    fn state_object_lki(&self, state: &State, object: ObjectRef) -> Result<ObjectLki, Error> {
        state.object_lki(object).map_err(Error::from)
    }

    fn state_eliminate_player(
        &self,
        state: &mut State,
        seat: SeatId,
        event: EventId,
    ) -> Result<(), Error> {
        let _ = (state, seat, event);
        Ok(())
    }

    fn state_eliminate_many(
        &self,
        state: &mut State,
        seats: &[SeatId],
    ) -> Result<Vec<(ObjectRef, ObjectRef)>, Error> {
        state.eliminate_many(self.0.state_host(), seats).map_err(Error::from)
    }

    fn state_monarch_on_elimination(
        &self,
        state: &mut State,
        seats: &[SeatId],
        next: Option<SeatId>,
    ) -> Result<(), Error> {
        if let Some(previous) = state.designations.monarch {
            if seats.contains(&previous) {
                state.designations.monarch = next;
            }
        }
        Ok(())
    }

    fn state_initiative(&self, state: &State) -> Option<SeatId> {
        state.dungeon_state.as_ref().and_then(|d| d.initiative)
    }

    fn state_set_result(&self, state: &mut State, result: GameResult) {
        state.set_result(result);
    }

    fn state_record_distinct_trigger_mode(
        &self,
        state: &mut State,
        source: ObjectRef,
        ability_id: &str,
        mode: ModeId,
    ) {
        state.record_distinct_trigger_mode(source, ability_id, mode);
    }

    fn state_create_copy_of_object(
        &self,
        state: &mut State,
        catalog: &Catalog,
        owner: SeatId,
        controller: SeatId,
        source: ObjectRef,
        zone: Zone,
        tapped: bool,
        token: Option<SyntheticTokenForm>,
    ) -> Result<ObjectRef, Error> {
        if token.is_some() {
            return Err(np_rules_scheduler_core::scheduler::invalid_state(
                "state_create_copy_of_object does not support synthetic token forms",
            ));
        }
        state.create_copy_of_object(self.0.state_host(), catalog, owner, controller, source, zone, tapped, None).map_err(Error::from)
    }

    fn state_install_bestowed_form(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<(), Error> {
        state
            .install_bestowed_form(catalog, object)
            .map_err(Error::from)
    }

    // --- Scheduler flows (forwarded straight to `np-rules-scheduler-flows`) ---
    fn flow_cascade_is_program(&self, program: &ProgramRef) -> bool {
        fl_cascade::is_program(program)
    }

    fn flow_cascade_is_trigger(&self, trigger: &Trigger) -> bool {
        fl_cascade::is_trigger(trigger)
    }

    fn flow_cascade_decision_offers(
        &self,
        state: &State,
        catalog: &Catalog,
        parent: StackId,
        scan: EventId,
        actor: SeatId,
    ) -> Result<Vec<Offer>, Error> {
        fl_cascade::decision_offers(self, state, catalog, parent, scan, actor)
    }

    fn flow_cascade_resolve(
        &self,
        catalog: &Catalog,
        state: &mut State,
        entry: &StackEntry,
    ) -> Result<Work, Error> {
        fl_cascade::resolve(self, catalog, state, entry).map(work_from_flow)
    }

    fn flow_cascade_respond(
        &self,
        state: &mut State,
        catalog: &Catalog,
        parent: StackId,
        scan: EventId,
        offer: &Offer,
        selection: &Selection,
        grant: &NativeDecisionReceipt,
    ) -> Result<Work, Error> {
        fl_cascade::respond(self, state, catalog, parent, scan, offer, selection, grant)
            .map(work_from_flow)
    }

    fn flow_cascade_payment_quote(
        &self,
        state: &State,
        catalog: &Catalog,
        parent: StackId,
        scan: EventId,
        actor: SeatId,
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error> {
        fl_cascade::payment_quote(self, state, catalog, parent, scan, actor, prefix)
            .map(quote_from_flow)
    }

    fn flow_cascade_validate_history(&self, state: &State, catalog: &Catalog) -> Result<(), Error> {
        fl_cascade::validate_history(self, state, catalog)
    }

    fn flow_cascade_validate_stack(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        fl_cascade::validate_stack(self, state, catalog, entry)
    }

    fn flow_child_cast_accepted(
        &self,
        state: &State,
        entry: &StackEntry,
        grant: &NativeDecisionReceipt,
    ) -> bool {
        fl_child_cast::accepted(state, entry, grant)
    }

    fn flow_copied_choices_to_copy(
        &self,
        catalog: &Catalog,
        state: &State,
        original: &StackEntry,
        controller: SeatId,
        replacements: Option<&[Target]>,
    ) -> Result<Option<(EventId, Choices)>, Error> {
        fl_copied_choices::choices_to_copy(self, catalog, state, original, controller, replacements)
    }

    fn flow_child_cast_is_parent(&self, state: &State, entry: &StackEntry) -> bool {
        fl_child_cast::is_parent(state, entry)
    }

    fn flow_child_cast_is_cipher_child(&self, state: &State, child: &StackEntry) -> bool {
        fl_child_cast::is_cipher_child(state, child)
    }

    fn flow_child_cast_is_closed_cohort_parent(&self, state: &State, parent: &StackEntry) -> bool {
        fl_child_cast::is_closed_cohort_parent(state, parent)
    }

    fn flow_child_quote_permits_placement(
        &self,
        state: &State,
        quote: &ChildQuote,
        object: &np_rules_state_data::scheduler::types::StackObject,
        declaration: &CostDeclaration,
    ) -> bool {
                fl_child_cast::ChildQuoteExt::permits_placement(quote, state, object, declaration)
    }

    fn flow_child_cast_validate_history(
        &self,
        state: &State,
        catalog: &Catalog,
    ) -> Result<(), Error> {
        fl_child_cast::validate_history(self, state, catalog)
    }

    fn flow_child_cast_quote_declared(
        &self,
        state: &State,
        catalog: &Catalog,
        parent: &StackEntry,
        request: ChildRequest,
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error> {
        fl_child_cast::quote_declared(
            self,
            state,
            catalog,
            parent,
            child_request_to_flow(request),
            prefix,
        )
        .map(quote_from_flow)
    }

    fn flow_copied_choices_announced_x(
        &self,
        catalog: &Catalog,
        state: &State,
        entry: &StackEntry,
    ) -> Option<u32> {
        fl_copied_choices::announced_x(self, catalog, state, entry)
    }

    fn flow_copied_choices_recorded_x(&self, state: &State, stack: StackId) -> Option<u32> {
        fl_copied_choices::recorded_x(state, stack)
    }

    fn flow_copied_choices_has_original(&self, state: &State, stack: StackId) -> bool {
        fl_copied_choices::has_original_choices(state, stack)
    }

    fn flow_copied_choices_stored_copy<'a>(
        &self,
        state: &'a State,
        stack: StackId,
    ) -> Option<&'a Event> {
        fl_copied_choices::stored_copy(state, stack)
    }

    fn flow_copied_choices_valid_original(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> bool {
        fl_copied_choices::valid_original(self, state, catalog, entry)
    }

    fn flow_copied_choices_checked<'a>(
        &self,
        catalog: &Catalog,
        state: &'a State,
        entry: &StackEntry,
        arrival: Option<&ZoneArrival>,
    ) -> Option<(EventId, &'a Choices)> {
        fl_copied_choices::checked(self, catalog, state, entry, arrival)
    }

    fn flow_copied_choices_from_paid(
        &self,
        catalog: &Catalog,
        paid: &PaidCostReceipt,
    ) -> Choices {
        use np_rules_scheduler_flows::copied_choices::ChoicesExt as _;
        Choices::from_paid(self, catalog, paid)
    }

    fn flow_departed_turns_retire(
        &self,
        state: &mut State,
        owner: SeatId,
        elimination: EventId,
    ) -> Result<(), Error> {
        fl_departed_turns::retire_on_elimination(self, state, owner, elimination)
    }

    fn flow_departed_turns_visit(
        &self,
        state: &mut State,
        owner: SeatId,
        extra: Option<(TurnEntryId, EventId)>,
        next_normal: Option<SeatId>,
    ) -> Result<(), Error> {
        fl_departed_turns::visit(self, state, owner, extra, next_normal)
    }

    fn flow_entry_decode_zone_choice(
        &self,
        choice: &ZoneChoice,
        reply: &Selection,
    ) -> Result<ZoneSelection, Error> {
        fl_entry::decode_zone_choice(choice, reply)
    }

    fn flow_entry_authorized_prompt<'a>(
        &self,
        frame: &'a EntryFrame,
        catalog: &Catalog,
        state: &'a State,
        viewer: SeatId,
    ) -> Result<Option<(OfferId, &'a ZoneChoice)>, Error> {
        frame.authorized_prompt(self, catalog, state, viewer)
    }

    fn flow_effect_decision_offers(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        cont: &EffectContinuation,
    ) -> Result<Vec<Offer>, Error> {
        if let Some(offers) = self.0.effects_bounded_hand_cast_offers(state, catalog, entry, cont)? {
            return Ok(offers);
        }
        let choices = self.0.effects_choice_slots(state, catalog, entry, cont)?;
        let mut offers = vec![Offer {
            id: OfferId(0),
            action: np_rules_state_data::wire::Action::Choose,
            choices,
        }];
        offers.extend(self.0.effects_pending_child_cast_offers(state, catalog, entry, cont)?);
        Ok(offers)
    }

    fn flow_miracle_reveal_offers(
        &self,
        frame: &MiracleReveal,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
    ) -> Result<Vec<Offer>, Error> {
        Ok(vec![Offer {
            id: OfferId(0),
            action: np_rules_state_data::wire::Action::Choose,
            choices: vec![(*frame).slot(self, state, catalog, actor)?],
        }])
    }

    fn flow_entry_offers(
        &self,
        frame: &EntryFrame,
        catalog: &Catalog,
        state: &State,
        actor: SeatId,
    ) -> Result<Vec<Offer>, Error> {
        frame.validate(self, catalog, state, actor)?;
        Ok(vec![frame.offer()?])
    }

    fn flow_opening_validate_bottom(&self, state: &State, actor: SeatId) -> Result<(), Error> {
        let group = state
            .scheduler
            .opening
            .bottom
            .as_ref()
            .ok_or_else(|| {
                np_rules_scheduler_core::scheduler::invalid_state(
                    "Opening bottom grant has no cohort",
                )
            })?;
        group.validate(state, actor)
    }

    fn flow_mana_retention_begin(
        &self,
        catalog: &Catalog,
        state: &mut State,
        resume: ManaRetentionResume,
    ) -> Result<Work, Error> {
        fl_mana_retention::begin(self, catalog, state, resume).map(work_from_flow)
    }

    fn flow_mana_retention_offers(
        &self,
        catalog: &Catalog,
        state: &State,
        seat: SeatId,
        request: &BoundaryChoice,
    ) -> Result<Vec<Offer>, Error> {
        fl_mana_retention::offers(self, catalog, state, seat, request)
    }

    fn flow_mana_retention_respond(
        &self,
        catalog: &Catalog,
        state: &mut State,
        seat: SeatId,
        request: BoundaryChoice,
        selection: &Selection,
    ) -> Result<Work, Error> {
        fl_mana_retention::respond(self, catalog, state, seat, request, selection)
            .map(work_from_flow)
    }

    fn flow_miracle_is_entry(&self, catalog: &Catalog, entry: &StackEntry) -> bool {
        fl_miracle::is_entry(self, catalog, entry)
    }

    fn flow_miracle_is_permission(&self, ability: &AbilityDefinition) -> bool {
        fl_miracle::is_permission(ability)
    }

    fn flow_miracle_disclosed_origin(
        &self,
        catalog: &Catalog,
        state: &State,
        entry: &StackEntry,
        source: ObjectRef,
    ) -> bool {
        fl_miracle::disclosed_origin(self, catalog, state, entry, source)
    }

    fn flow_miracle_request(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        draw: EventId,
    ) -> Option<MiracleReveal> {
        fl_miracle::request(self, state, catalog, actor, draw)
    }

    fn flow_miracle_cast_offers(
        &self,
        state: &State,
        catalog: &Catalog,
        parent: StackId,
        actor: SeatId,
    ) -> Result<Vec<Offer>, Error> {
        fl_miracle::cast_offers(self, state, catalog, parent, actor)
    }

    fn flow_miracle_resolve(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Work, Error> {
        fl_miracle::resolve(self, state, catalog, entry).map(work_from_flow)
    }

    fn flow_miracle_respond_reveal(
        &self,
        frame: MiracleReveal,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        selection: &Selection,
    ) -> Result<(), Error> {
        let dummy = Offer {
            id: OfferId(0),
            action: np_rules_state_data::wire::Action::Choose,
            choices: Vec::new(),
        };
        frame.respond(self, state, catalog, actor, &dummy, selection)
    }

    fn flow_miracle_cast_respond(
        &self,
        state: &mut State,
        catalog: &Catalog,
        parent: StackId,
        offer: &Offer,
        selection: &Selection,
        grant: &NativeDecisionReceipt,
    ) -> Result<Work, Error> {
        fl_miracle::respond(self, state, catalog, parent, offer, selection, grant)
            .map(work_from_flow)
    }

    fn flow_miracle_quote(
        &self,
        state: &State,
        catalog: &Catalog,
        parent: StackId,
        actor: SeatId,
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error> {
        fl_miracle::quote(self, state, catalog, parent, actor, prefix).map(quote_from_flow)
    }

    fn flow_miracle_validate_stack(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        fl_miracle::validate_stack(self, state, catalog, entry)
    }

    fn flow_opening_validate_round_history(&self, state: &State) -> Result<(), Error> {
        fl_opening::validate_round_history(state)
    }

    fn flow_opening_mulligan_penalty(&self, state: &State, seat: SeatId) -> Result<usize, Error> {
        fl_opening::mulligan_penalty(state, seat)
    }

    fn flow_opening_bottom_timing(&self, state: &State) -> MulliganBottomTiming {
        fl_opening::bottom_timing(state)
    }

    fn flow_opening_validate_objects(
        &self,
        state: &State,
        actor: SeatId,
        chosen: &[ObjectRef],
    ) -> Result<(), Error> {
        fl_opening::validate_objects(state, actor, chosen)
    }

    fn flow_opening_mulligan_reason_slot(
        &self,
        catalog: &Catalog,
        state: &State,
        actor: SeatId,
    ) -> Result<Option<ChoiceSlot>, Error> {
        fl_opening::mulligan_reason_slot(catalog, state, actor)
    }

    fn flow_opening_redraw_commit(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        selection: &Selection,
    ) -> Result<(), Error> {
        fl_opening_hand_redraw::commit(self, state, catalog, actor, selection)
    }

    fn flow_opening_redraw_offer_slot(
        &self,
        catalog: &Catalog,
        state: &State,
        actor: SeatId,
    ) -> Result<Option<ChoiceSlot>, Error> {
        fl_opening_hand_redraw::offer_slot(state, catalog, actor)
    }

    fn flow_opening_redraw_validate_history(
        &self,
        state: &State,
        catalog: &Catalog,
    ) -> Result<(), Error> {
        fl_opening_hand_redraw::validate_history(state, catalog)
    }

    fn flow_phase_in_inserted_beginning(&self, state: &State) -> bool {
        fl_phase_insertion::in_inserted_beginning(state)
    }

    fn flow_phase_should_untap_turn_attackers(&self, state: &State) -> bool {
        fl_phase_insertion::should_untap_turn_attackers_at_beginning_combat(state)
    }

    fn flow_phase_advance_inserted_beginning(
        &self,
        state: &mut State,
        _catalog: &Catalog,
        step: Step,
    ) -> Result<Option<Step>, Error> {
        fl_phase_insertion::advance_inserted_beginning(self, state, step)
    }

    fn flow_phase_advance_inserted_extra_combat(
        &self,
        state: &mut State,
        step: Step,
    ) -> Result<Option<Step>, Error> {
        fl_phase_insertion::advance_inserted_extra_combat(self, state, step)
    }

    fn flow_phase_after_skipped_combat(
        &self,
        state: &mut State,
        player: SeatId,
        number: u64,
    ) -> Result<Step, Error> {
        fl_phase_insertion::after_skipped_combat(&mut state.scheduler.extra_combats, player, number)
    }

    fn flow_phase_clear_extra_combats_at_cleanup(&self, state: &mut State) -> Result<(), Error> {
        fl_phase_insertion::clear_extra_combats_at_cleanup(self, state)
    }

    fn flow_phase_validate_restored_beginning(
        &self,
        catalog: &Catalog,
        state: &State,
    ) -> Result<(), Error> {
        fl_phase_insertion::validate_restored_beginning(catalog, state)
    }

    fn flow_phase_validate_restored_extra_combats(
        &self,
        catalog: &Catalog,
        state: &State,
    ) -> Result<(), Error> {
        fl_phase_insertion::validate_restored_extra_combats(self, catalog, state)
    }

    fn flow_runestone_is_room(&self, catalog: &Catalog, parent: &StackEntry) -> bool {
        fl_runestone::is_room(catalog, parent)
    }

    fn flow_runestone_disclosed_copy(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        source: ObjectRef,
    ) -> bool {
        fl_runestone::disclosed_copy(self, state, catalog, entry, source)
    }

    fn flow_runestone_begin(
        &self,
        state: &mut State,
        catalog: &Catalog,
        parent: &StackEntry,
    ) -> Result<Work, Error> {
        fl_runestone::begin(self, state, catalog, parent).map(work_from_flow)
    }

    fn flow_runestone_offers(
        &self,
        state: &State,
        catalog: &Catalog,
        window: &RunestoneWindow,
        actor: SeatId,
    ) -> Result<Vec<Offer>, Error> {
        fl_runestone::offers(self, state, catalog, window, actor)
    }

    fn flow_runestone_respond(
        &self,
        state: &mut State,
        catalog: &Catalog,
        window: RunestoneWindow,
        offer: &Offer,
        selection: &Selection,
        grant: &NativeDecisionReceipt,
    ) -> Result<Work, Error> {
        fl_runestone::respond(self, state, catalog, window, offer, selection, grant)
            .map(work_from_flow)
    }

    fn flow_runestone_quote_payment(
        &self,
        state: &State,
        catalog: &Catalog,
        window: &RunestoneWindow,
        offer: &Offer,
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error> {
        fl_runestone::quote_payment(self, state, catalog, window, offer, prefix)
            .map(quote_from_flow)
    }

    fn flow_runestone_validate_history(
        &self,
        state: &State,
        catalog: &Catalog,
    ) -> Result<(), Error> {
        fl_runestone::validate_history(self, state, catalog)
    }

    fn flow_siege_is_entry(&self, catalog: &Catalog, entry: &StackEntry) -> bool {
        fl_siege::is_entry(self, catalog, entry)
    }

    fn flow_siege_offers(
        &self,
        state: &State,
        catalog: &Catalog,
        decision: &SiegeDefeatDecision,
        actor: SeatId,
    ) -> Result<Vec<Offer>, Error> {
        fl_siege::offers(self, state, catalog, decision, actor)
    }

    fn flow_siege_resolve(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Work, Error> {
        fl_siege::resolve(self, state, catalog, entry).map(work_from_flow)
    }

    fn flow_siege_respond(
        &self,
        state: &mut State,
        catalog: &Catalog,
        decision: SiegeDefeatDecision,
        offer: &Offer,
        selection: &Selection,
        grant: &NativeDecisionReceipt,
    ) -> Result<Work, Error> {
        fl_siege::respond(self, state, catalog, decision, offer, selection, grant)
            .map(work_from_flow)
    }

    fn flow_siege_payment_quote(
        &self,
        state: &State,
        catalog: &Catalog,
        decision: &SiegeDefeatDecision,
        actor: SeatId,
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error> {
        fl_siege::payment_quote(self, state, catalog, decision, actor, prefix)
            .map(quote_from_flow)
    }

    fn flow_suspend_is_entry(&self, catalog: &Catalog, entry: &StackEntry) -> bool {
        fl_suspend::is_entry(self, catalog, entry)
    }

    fn flow_suspend_is_permission(&self, ability: &AbilityDefinition) -> bool {
        fl_suspend::is_permission(ability)
    }

    fn flow_suspend_decision_offers(
        &self,
        state: &State,
        catalog: &Catalog,
        parent: StackId,
        actor: SeatId,
    ) -> Result<Vec<Offer>, Error> {
        fl_suspend::decision_offers(self, state, catalog, parent, actor)
    }

    fn flow_suspend_resolve(
        &self,
        catalog: &Catalog,
        state: &mut State,
        entry: &StackEntry,
    ) -> Result<Work, Error> {
        fl_suspend::resolve(self, catalog, state, entry).map(work_from_flow)
    }

    fn flow_suspend_respond(
        &self,
        state: &mut State,
        catalog: &Catalog,
        parent: StackId,
        offer: &Offer,
        selection: &Selection,
        grant: &NativeDecisionReceipt,
    ) -> Result<Work, Error> {
        fl_suspend::respond(self, state, catalog, parent, offer, selection, grant)
            .map(work_from_flow)
    }

    fn flow_suspend_payment_quote(
        &self,
        state: &State,
        catalog: &Catalog,
        parent: StackId,
        actor: SeatId,
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error> {
        fl_suspend::payment_quote(self, state, catalog, parent, actor, prefix)
            .map(quote_from_flow)
    }

    fn flow_top_library_plan(
        &self,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Option<TopLibraryCast> {
        fl_top_library_cast::plan(catalog, entry)
    }

    fn flow_top_library_is_ripple(&self, catalog: &Catalog, entry: &StackEntry) -> bool {
        fl_top_library_cast::is_ripple(catalog, entry)
    }

    fn flow_top_library_disclosed_ripple_copy(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        source: ObjectRef,
    ) -> bool {
        fl_top_library_cast::disclosed_ripple_copy(self, state, catalog, entry, source)
    }

    fn flow_top_library_begin(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        plan: TopLibraryCast,
    ) -> Result<Work, Error> {
        fl_top_library_cast::begin(self, state, catalog, entry, plan).map(work_from_flow)
    }

    fn flow_top_library_offers(
        &self,
        state: &State,
        catalog: &Catalog,
        window: &TopLibraryCastWindow,
        actor: SeatId,
    ) -> Result<Vec<Offer>, Error> {
        fl_top_library_cast::offers(self, state, catalog, window, actor)
    }

    fn flow_top_library_respond(
        &self,
        state: &mut State,
        catalog: &Catalog,
        window: TopLibraryCastWindow,
        offer: &Offer,
        selection: &Selection,
        grant: &NativeDecisionReceipt,
    ) -> Result<Work, Error> {
        fl_top_library_cast::respond(self, state, catalog, window, offer, selection, grant)
            .map(work_from_flow)
    }

    fn flow_top_library_quote_payment(
        &self,
        state: &State,
        catalog: &Catalog,
        window: &TopLibraryCastWindow,
        offer: &Offer,
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error> {
        fl_top_library_cast::quote_payment(self, state, catalog, window, offer, prefix)
            .map(quote_from_flow)
    }

    fn flow_top_library_validate_history(
        &self,
        state: &State,
        catalog: &Catalog,
    ) -> Result<(), Error> {
        fl_top_library_cast::validate_history(self, state, catalog)
    }

    fn flow_turn_directed_from(
        &self,
        state: &State,
        anchor: SeatId,
        include_anchor: bool,
    ) -> Vec<SeatId> {
        fl_turn::directed_from(state, anchor, include_anchor)
    }

    fn flow_turn_following_for_holds(&self, state: &State) -> Result<Option<SeatId>, Error> {
        fl_turn::following_turn_for_holds(state)
    }

    fn flow_turn_apply_additional_land_plays(
        &self,
        catalog: &Catalog,
        state: &mut State,
        active: SeatId,
    ) -> Result<u32, Error> {
        fl_turn::apply_additional_land_plays_at_turn_start(self, catalog, state, active)
    }

    fn flow_turn_consume_scheduled_boundary_skip(
        &self,
        state: &mut State,
        player: SeatId,
        boundary: SkippableBoundary,
        turn_number: u64,
    ) -> Result<Option<u64>, Error> {
        fl_turn::consume_scheduled_boundary_skip(state, player, boundary, turn_number)
    }

    fn flow_turn_note_began(&self, state: &mut State, player: SeatId, turn_number: u64) {
        fl_turn::note_turn_began(state, player, turn_number);
    }

    fn flow_turn_validate_restored_agenda(
        &self,
        catalog: &Catalog,
        state: &State,
    ) -> Result<(), Error> {
        fl_turn::validate_restored_agenda(catalog, state)
    }

    fn flow_turn_validate_step_clock(&self, state: &State) -> Result<(), Error> {
        fl_turn::validate_step_clock(state)
    }

    fn flow_turn_drive_boundary(&self, state: &mut State) -> Result<Option<TurnBoundary>, Error> {
        fl_turn::drive_boundary(self, state).map(|o| o.map(turn_boundary_from_flow))
    }

    fn flow_turn_initialize_v6_agenda(&self, state: &mut State) -> Result<(), Error> {
        fl_turn::initialize_v6_agenda(self, state)
    }

    fn flow_turn_record_entry(
        &self,
        state: &mut State,
        kind: SchedulerEvent,
    ) -> Result<EventId, Error> {
        fl_turn::record_turn_entry(self, state, kind)
    }

    fn flow_turn_successor_step(&self, step: Step) -> Option<Step> {
        fl_turn::successor_step(step)
    }

    fn flow_opening_bottom_next_actor(&self, cohort: &BottomCohort) -> Option<SeatId> {
        cohort.next_actor()
    }

    fn flow_opening_bottom_validate(
        &self,
        cohort: &BottomCohort,
        state: &State,
        actor: SeatId,
    ) -> Result<(), Error> {
        cohort.validate(state, actor)
    }

    fn flow_entry_validate(
        &self,
        frame: &EntryFrame,
        catalog: &Catalog,
        state: &State,
        actor: SeatId,
    ) -> Result<(), Error> {
        frame.validate(self, catalog, state, actor)
    }

    fn flow_entry_from_land(
        &self,
        state: &mut State,
        pending: PendingLandPlay,
        grant: NativeDecisionReceipt,
    ) -> Result<EntryFrame, Error> {
        let flow_pending = self.0.actions_pending_land_to_flow(pending)?;
        EntryFrame::from_land(self, state, flow_pending, grant)
    }

    fn flow_miracle_reveal_validate(
        &self,
        frame: &TurnReveal,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
    ) -> Result<(), Error> {
        (*frame).validate(self, state, catalog, actor)
    }

    fn flow_miracle_reveal_respond(
        &self,
        request: &MiracleReveal,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        selection: &Selection,
    ) -> Result<(), Error> {
        let dummy = Offer {
            id: OfferId(0),
            action: np_rules_state_data::wire::Action::Choose,
            choices: Vec::new(),
        };
        (*request).respond(self, state, catalog, actor, &dummy, selection)
    }

    fn flow_turn_peek_next_extra(&self, state: &State) -> Option<TurnEntry> {
        state
            .scheduler
            .turn_agenda
            .as_ref()
            .and_then(|agenda| agenda.peek_next_extra())
            .cloned()
    }

    fn flow_turn_pop_extra_skipped_by_static(&self, state: &mut State) -> Option<TurnEntry> {
        state
            .scheduler
            .turn_agenda
            .as_mut()
            .and_then(|agenda| agenda.pop_extra_skipped_by_static())
    }

    fn flow_turn_drain_due_cleanups(
        &self,
        state: &mut State,
        step: Step,
        number: u64,
        live_seats: &[SeatId],
    ) -> Vec<ScheduledEndCleanupEntry> {
        state
            .scheduler
            .end_cleanups
            .drain_due_for_step(step, number, |seat| live_seats.contains(&seat))
    }

    fn attachments_live_aura_enchant(
        &self,
        _catalog: &Catalog,
        card: &CardDefinition,
        source: &Card,
    ) -> Option<AuraEnchant> {
        use np_rules_combat::data_ext::CardDefinitionExt as _;
        card.live_aura_enchant(source).cloned()
    }

    fn events_single_battlefield_arrival_controller(
        &self,
        draft: &ZoneDraft,
        source: ObjectRef,
        controller: SeatId,
    ) -> bool {
        let Some(rt_draft) = draft.0.downcast_ref::<ev_zone::zone::ZoneDraft>() else {
            return false;
        };
        rt_draft
            .single_battlefield_arrival_controller(source, controller)
            .is_some()
    }

    fn flow_turn_retire_scheduled_cleanups_on_elimination(
        &self,
        queue: &mut ScheduledEndCleanupQueue,
        owner: SeatId,
    ) -> Vec<u64> {
        fl_turn::retire_scheduled_cleanups_on_elimination(queue, owner)
    }
}
