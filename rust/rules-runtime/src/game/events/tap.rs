//! Actual tap and untap receipts. Entering tapped does not use this path.

use super::counters::{commit_counters_with_catalog, prepare_resolved_counters, stun_removal_leg};
use super::occurrences::publish_timing_subscribers;
use super::subscriptions::{Observer, Timing};
use super::{EventError, EventId, EventKind, TriggerContext, emit, tail};
use crate::game::artifacts::{AbilityId, CardType, Catalog, cost::CostSlotId, object_predicate::ObjectPredicate};
use crate::game::layers::{
    CharacteristicFacts, MatchContext, matches,
    predicates::matches_with_state,
};
use crate::game::state::{AttachmentTarget, ObjectRef, SeatId, State, Zone};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum CommittedTapCause {
    Effect,
    Cost,
    Attack,
    Enlist,
    PowerCost { permanent: ObjectRef, saddle: bool, own_main_phase: bool },
    Regeneration { receipt: EventId },
    UntapStep,
    ManaCost { positive_output: bool },
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TapManaScope {
    AnyTap,
    PaidForMana,
    PositivePaidMana,
    ExceptAttackDeclaration,
    CrewPayment,
    CrewOrSaddlePaymentInOwnMain,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SelectedTapPayment {
    pub payer: SeatId,
    pub ability: AbilityId,
    pub slot: CostSlotId,
    pub occurrence: u16,
}

impl TapManaScope {
    pub fn admits(self, cause: CommittedTapCause) -> bool {
        match self {
            Self::AnyTap => true,
            Self::CrewPayment => matches!(cause, CommittedTapCause::PowerCost { saddle: false, .. }),
            Self::CrewOrSaddlePaymentInOwnMain => matches!(cause,
                CommittedTapCause::PowerCost { own_main_phase: true, .. }),
            Self::ExceptAttackDeclaration => !matches!(cause, CommittedTapCause::Attack),
            Self::PaidForMana => matches!(cause, CommittedTapCause::ManaCost { .. }),
            Self::PositivePaidMana => matches!(
                cause,
                CommittedTapCause::ManaCost {
                    positive_output: true
                }
            ),
        }
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct TapPlan {
    subject: std::sync::Arc<CharacteristicFacts>,
    tapped: bool,
}

/// CR 101.2, 122.1d. Read live, reciprocal links before planning an
/// untap or paying {Q}. A prohibited transition never consumes a stun counter.
pub(crate) fn attached_untap_prohibited(
    state: &State,
    catalog: &Catalog,
    object: ObjectRef,
) -> Result<bool, crate::game::wire::Error> {
    use crate::game::artifacts::{AbilityKind, CardType, UntapStepRuleKind};
    use crate::game::layers::{CharacteristicRead, active_source_abilities};
    if catalog.schema_version() < 6 {
        return Ok(false);
    }
    let read = CharacteristicRead::new(state, catalog);
    for &source in &state.object(object)?.attachments {
        let aura = state.object(source)?;
        if aura.zone != Zone::Battlefield || aura.phased_out || aura.face_down
            || aura.attached_to != Some(AttachmentTarget::Object(object))
        {
            continue;
        }
        let Some(active) = active_source_abilities(&read, source)? else { continue };
        for ability in active.programs {
            if let AbilityKind::UntapStepRule { rule } = &ability.kind
                && matches!(rule.rule, UntapStepRuleKind::ProhibitAttachedCreatureAlways)
                && read.ability_available(source, &ability.id)?
            {
                return Ok(read.current(object)?.is_some_and(|facts| facts.has_type(CardType::Creature)));
            }
        }
    }
    Ok(false)
}

impl TapPlan {
    pub fn prepare(
        state: &State,
        catalog: &Catalog,
        reference: ObjectRef,
        tapped: bool,
    ) -> Result<Option<Self>, EventError> {
        Self::prepare_with_face_down(state, catalog, reference, tapped, false)
    }

    fn prepare_with_face_down(
        state: &State, catalog: &Catalog, reference: ObjectRef, tapped: bool, represented_face_down: bool,
    ) -> Result<Option<Self>, EventError> {
        let frame = crate::game::layers::CharacteristicRead::new(state, catalog);
        Self::prepare_scoped(&frame, reference, tapped, represented_face_down)
    }

    pub(super) fn prepare_in(
        frame: &crate::game::layers::CharacteristicRead<'_>,
        reference: ObjectRef,
        tapped: bool,
    ) -> Result<Option<Self>, EventError> {
        Self::prepare_scoped(frame, reference, tapped, false)
    }

    fn prepare_scoped(
        frame: &crate::game::layers::CharacteristicRead<'_>,
        reference: ObjectRef,
        tapped: bool,
        represented_face_down: bool,
    ) -> Result<Option<Self>, EventError> {
        let state = frame.state();
        let catalog = frame.catalog();
        let card = state.object(reference)?;
        if card.zone != Zone::Battlefield || card.phased_out
            || (card.face_down && !(represented_face_down && state.face_down_form(reference).is_some()))
        {
            return Err(EventError::Invalid(
                "tap needs a represented current battlefield object",
            ));
        }
        if card.tapped == tapped
            || (!tapped && attached_untap_prohibited(state, catalog, reference)
                .map_err(EventError::Dependency)?)
        {
            return Ok(None);
        }
        let subject = frame.target_facts(reference)
            .map_err(EventError::Dependency)?
            .ok_or(EventError::Invalid(
                "tap has no exact current characteristics",
            ))?;
        Ok(Some(Self { subject, tapped }))
    }

    pub fn facts(&self) -> &CharacteristicFacts {
        &self.subject
    }
}

/// Called only by the state mutation coordinator that just applied this exact
/// transition. Mana commits the tap and all lots together before calling it.
pub(super) fn append_committed_tap(
    state: &mut State,
    plan: &TapPlan,
    cause: CommittedTapCause,
) -> Result<EventId, EventError> {
    append_tap_with_payment(state,plan,cause,None)
}

fn append_tap_with_payment(
    state:&mut State, plan:&TapPlan, cause:CommittedTapCause, payment:Option<SelectedTapPayment>,
) -> Result<EventId,EventError> {
    let current = state.object(plan.subject.reference)?;
    if current.zone != Zone::Battlefield
        || current.controller != plan.subject.controller
        || current.tapped != plan.tapped
        || current.phased_out
        || (current.face_down && !represented_face_down_cause(cause)
            && !(cause == CommittedTapCause::Cost && payment.is_some()
                && state.face_down_form(plan.subject.reference).is_some()))
        || (!plan.tapped && matches!(cause, CommittedTapCause::ManaCost { .. }))
    {
        return Err(EventError::Invalid(
            "tap receipt differs from the actual transition",
        ));
    }
    let event = EventKind::TapChanged {
        before: plan.facts().clone(),
        tapped: plan.tapped,
        cause,
        payment,
    };
    if let CommittedTapCause::Regeneration { receipt } = cause {
        if !plan.tapped
            || !matches!(super::event_at(state, receipt).map(|row| &row.kind),
                Some(EventKind::RegenerationApplied { subject, .. }) if *subject == plan.subject.reference)
        {
            return Err(EventError::Invalid(
                "regeneration tap lacks its exact committed replacement",
            ));
        }
        super::emit_caused(state, receipt, event)
    } else {
        emit(state, event)
    }
}

pub(crate) fn pay_selected_tap(
    state:&mut State,catalog:&Catalog,object:ObjectRef,payer:SeatId,ability:&str,
    slot:CostSlotId,occurrence:u16,
) -> Result<EventId,EventError> {
    pay_selected_tap_with_cause(state, catalog, object, payer, ability, slot, occurrence, CommittedTapCause::Cost)
}

pub(crate) fn pay_temporary_activation_tap(
    state: &mut State, catalog: &Catalog, object: ObjectRef, payer: SeatId, ability: &str,
) -> Result<EventId, EventError> {
    if !crate::game::effects::temporary_activation::active(
        &crate::game::layers::CharacteristicRead::new(state, catalog), object,
    ).map_err(EventError::Dependency)?.iter().any(|child| child.id == ability) {
        return Err(EventError::Invalid("temporary tap has no live activation grant"));
    }
    let plan = TapPlan::prepare_with_face_down(state, catalog, object, true, true)?
        .filter(|plan| plan.facts().controller == payer)
        .ok_or(EventError::Invalid("temporary tap requires the payer's untapped recipient"))?;
    state.set_tapped(object, true)?;
    let paid = append_tap_with_payment(state, &plan, CommittedTapCause::Cost,
        Some(SelectedTapPayment { payer, ability: ability.into(), slot: CostSlotId::SOURCE, occurrence: 0 }))?;
    publish_tap_observers(state, catalog, paid, &plan, CommittedTapCause::Cost)?;
    Ok(paid)
}

/// The caller already validated the full selected power cohort for the
/// authorized activation and supplies the exact activation source incarnation.
pub(crate) fn pay_power_cost_tap(
    state: &mut State, catalog: &Catalog, object: ObjectRef, payer: SeatId,
    ability: &str, permanent: ObjectRef, saddle: bool, occurrence: u16,
) -> Result<EventId, EventError> {
    let receiver = state.object(permanent)?;
    if object == permanent || receiver.zone != Zone::Battlefield || receiver.controller != payer
        || receiver.phased_out
    {
        return Err(EventError::Invalid("power cost requires the payer's different live permanent"));
    }
    let turn = crate::game::scheduler::turn(state);
    let own_main_phase = turn.active == payer && matches!(turn.step,
        crate::game::scheduler::Step::PrecombatMain | crate::game::scheduler::Step::PostcombatMain);
    let cause = CommittedTapCause::PowerCost { permanent, saddle, own_main_phase };
    pay_selected_tap_with_cause(state, catalog, object, payer, ability, CostSlotId::SOURCE, occurrence, cause)
}

fn pay_selected_tap_with_cause(
    state: &mut State, catalog: &Catalog, object: ObjectRef, payer: SeatId, ability: &str,
    slot: CostSlotId, occurrence: u16, cause: CommittedTapCause,
) -> Result<EventId, EventError> {
    if catalog.schema_version()<6 || ability.is_empty() || !state.player(payer)?.in_game {
        return Err(EventError::Invalid("selected tap requires its actual paid scope"));
    }
    let plan = TapPlan::prepare_with_face_down(state, catalog, object, true, slot == CostSlotId::WATERBEND)?
        .filter(|plan| plan.facts().controller == payer
            && (slot != CostSlotId::WATERBEND || plan.facts().has_type(CardType::Artifact)
                || plan.facts().has_type(CardType::Creature)))
        .ok_or(EventError::Invalid("selected tap requires the payer's exact untapped permanent"))?;
    state.set_tapped(object,true)?;
    let receipt=append_tap_with_payment(state,&plan,cause,Some(SelectedTapPayment{payer,ability:ability.into(),slot,occurrence}))?;
    publish_tap_observers(state,catalog,receipt,&plan,cause)?;
    Ok(receipt)
}

pub(crate) fn validate_selected_tap_payment(
    state:&State,event:EventId,object:ObjectRef,payer:SeatId,ability:&str,slot:CostSlotId,occurrence:u16,
) -> Result<(),EventError> {
    if !matches!(super::event_at(state,event).map(|event|&event.kind),Some(EventKind::TapChanged{
        before,tapped:true,cause:CommittedTapCause::Cost,payment:Some(paid)
    }) if before.reference==object && before.controller==payer
        && (paid.payer,paid.ability.as_str(),paid.slot,paid.occurrence)==(payer,ability,slot,occurrence)) {
        return Err(EventError::Invalid("selected tap differs from the actual paid occurrence"));
    }
    Ok(())
}

fn is_source_attached_object(state: &State, source: ObjectRef, subject: ObjectRef) -> Option<bool> {
    let source_card = state.object(source).ok()?;
    if source_card.zone != Zone::Battlefield {
        return None;
    }
    match source_card.attached_to {
        Some(AttachmentTarget::Object(host)) => Some(subject == host),
        Some(AttachmentTarget::Player(_)) | None => None,
    }
}

fn matches_tap_predicate_with_source_attachment(
    predicate: &ObjectPredicate,
    facts: &CharacteristicFacts,
    context: MatchContext,
    attached: Option<bool>,
) -> bool {
    // Publication and replay do not have a live catalog. The committed tap
    // already stores the effective basic supertype, including for sacrificed lands.
    let mut normalized;
    let predicate = if predicate.supertypes_none.iter().any(|kind| kind == "basic") {
        if facts.basic {
            return false;
        }
        normalized = predicate.clone();
        normalized.supertypes_none.retain(|kind| kind != "basic");
        &normalized
    } else {
        predicate
    };
    if predicate.exclude_attached_object && attached != Some(false) {
        return false;
    }
    if predicate
        .is_source_attached_object
        .is_some_and(|expected| attached != Some(expected))
    {
        return false;
    }
    if predicate.exclude_attached_object || predicate.is_source_attached_object.is_some() {
        let mut stripped = predicate.clone();
        stripped.exclude_attached_object = false;
        stripped.is_source_attached_object = None;
        return matches(facts, &stripped, context);
    }
    matches(facts, predicate, context)
}

fn matches_tap_with_attachment(
    timing: &Timing,
    observer: Observer,
    facts: &CharacteristicFacts,
    tapped: bool,
    cause: CommittedTapCause,
    attached: Option<bool>,
) -> bool {
    let Timing::Tap {
        subject,
        predicate,
        becomes_tapped,
        mana_scope,
    } = timing
    else {
        return false;
    };
    subject.matches(observer.source, facts.reference)
        && *becomes_tapped == tapped
        && mana_scope.admits(cause)
        && matches_tap_predicate_with_source_attachment(
            predicate,
            facts,
            MatchContext {
                controller: observer.controller,
                source: Some(observer.source),
            },
            attached,
        )
}

fn matches_tap(
    state: &State,
    catalog: Option<&Catalog>,
    timing: &Timing,
    observer: Observer,
    facts: &CharacteristicFacts,
    tapped: bool,
    cause: CommittedTapCause,
) -> bool {
    let Timing::Tap {
        subject,
        predicate,
        becomes_tapped,
        mana_scope,
    } = timing
    else {
        return false;
    };
    if !subject.matches(observer.source, facts.reference)
        || *becomes_tapped != tapped
        || !mana_scope.admits(cause)
    {
        return false;
    }
    let context = MatchContext {
        controller: observer.controller,
        source: Some(observer.source),
    };
    if let (Some(catalog), Ok(card)) = (catalog, state.object(facts.reference)) {
        return matches_with_state(state, catalog, card, facts, predicate, context);
    }
    matches_tap_predicate_with_source_attachment(
        predicate,
        facts,
        context,
        is_source_attached_object(state, observer.source, facts.reference),
    )
}

pub(crate) fn is_exact_attachment_damage_subscription(sub: &super::Subscription) -> bool {
    use super::{Cardinality, SourceRoster, SubjectRelation};
    use crate::game::artifacts::{CardType, ObjectPredicate};
    sub.source == SourceRoster::Battlefield && sub.cardinality == Cardinality::EachMember
        && sub.limit.is_none() && sub.intervening.is_none()
        && matches!(&sub.timing, Timing::Tap { subject: SubjectRelation::Any, predicate,
            becomes_tapped: true, mana_scope: TapManaScope::AnyTap,
        } if *predicate == (ObjectPredicate { zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
            is_source_attached_object: Some(true), ..Default::default() }))
}

pub(super) fn has_tap_observers(
    frame: &crate::game::layers::CharacteristicRead<'_>,
    plan: &TapPlan,
    cause: CommittedTapCause,
) -> Result<bool, EventError> {
    if frame.no_tap_subscriptions.get() {
        return Ok(false);
    }
    let mut saw_tap = false;
    let state = frame.state();
    let catalog = frame.catalog();
    use crate::game::artifacts::AbilityKind;
    for seat in state.live_seats() {
        for &id in state.objects_in(seat, Zone::Battlefield) {
            let card = state
                .card(id)
                .ok_or(EventError::Invalid("tap observer is stale"))?;
            if card.face_down || card.phased_out {
                continue;
            }
            let definition = catalog
                .card(&card.definition)
                .ok_or(EventError::Invalid("tap observer has no loaded definition"))?;
            let granted =
                super::occurrences::active_granted_trigger_programs(frame, catalog, card)?;
            let observer = Observer {
                source: card.reference(),
                owner: card.owner,
                controller: card.controller,
                zone: Zone::Battlefield,
            };
            if definition.live_programs(card).iter().chain(granted.iter()).any(|ability| {
                matches!(
                    &ability.kind,
                    AbilityKind::Triggered { event }
                        if event.subscriptions().iter().any(|subscription| {
                            saw_tap |= matches!(&subscription.timing, Timing::Tap { .. });
                            matches_tap(
                                state,
                                Some(catalog),
                                &subscription.timing,
                                observer,
                                &plan.subject,
                                plan.tapped,
                                cause,
                            )
                        })
                )
            }) {
                return Ok(true);
            }
        }
    }
    // A nonmatching observer on this source can still match another.
    // Only a complete, successful scan with no tap timing proves absence.
    if !saw_tap {
        frame.no_tap_subscriptions.set(true);
    }
    Ok(false)
}

pub(super) fn publish_tap_observers(
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    plan: &TapPlan,
    cause: CommittedTapCause,
) -> Result<bool, EventError> {
    let allocated = state.events.triggers.last_id();
    let mut attached_by_source = BTreeMap::new();
    for seat in state.live_seats() {
        for &id in state.objects_in(seat, Zone::Battlefield) {
            if let Some(card) = state.card(id) {
                let source = card.reference();
                if let Some(flag) = is_source_attached_object(state, source, plan.subject.reference)
                {
                    attached_by_source.insert(source, flag);
                }
            }
        }
    }
    let providers: Vec<_> = attached_by_source.iter().filter_map(|(&source, &is_attached)| {
        (plan.tapped && is_attached && plan.subject.has_type(crate::game::artifacts::CardType::Creature)
            && state.object(source).ok().and_then(|card| catalog.card(&card.definition))
                .is_some_and(|card| card.abilities.iter().any(|ability| matches!(ability.instructions.as_slice(),
                    [crate::game::artifacts::Operation::TappedCreatureDamageEachOpponent { .. }]))))
            .then_some(source)
    }).collect();
    if !providers.is_empty() {
        super::emit_caused(state, event, EventKind::EventObjectAttachmentObservers {
            creature: plan.subject.reference, providers,
        })?;
    }
    publish_timing_subscribers(
        state,
        catalog,
        event,
        &[Zone::Battlefield],
        |subscription, observer| {
            Ok(matches_tap_with_attachment(
                &subscription.timing,
                observer,
                &plan.subject,
                plan.tapped,
                cause,
                attached_by_source.get(&observer.source).copied(),
            )
            .then_some(TriggerContext::Tap { event }))
        },
    )?;
    Ok(state.events.triggers.last_id() > allocated)
}

/// For a single accepted non-mana change.
pub fn commit_ordinary_tap(
    state: &mut State,
    catalog: &Catalog,
    object: ObjectRef,
    tapped: bool,
    cause: CommittedTapCause,
) -> Result<Option<EventId>, EventError> {
    Ok(
        commit_ordinary_taps(state, catalog, &[object], tapped, cause)?
            .into_iter()
            .next(),
    )
}

fn represented_face_down_cause(cause: CommittedTapCause) -> bool {
    matches!(cause, CommittedTapCause::Enlist | CommittedTapCause::Attack | CommittedTapCause::UntapStep)
}

/// Stage the complete cohort before writing. All actual transitions are
/// visible to the subscribers, including other members later in this batch.
pub fn commit_ordinary_taps(
    state: &mut State,
    catalog: &Catalog,
    objects: &[ObjectRef],
    tapped: bool,
    cause: CommittedTapCause,
) -> Result<Vec<EventId>, EventError> {
    commit_ordinary_taps_inner(state, catalog, objects, tapped, cause,
        represented_face_down_cause(cause))
}

pub(crate) fn commit_public_tap_state_snapshot(
    state: &mut State,
    catalog: &Catalog,
    objects: &[ObjectRef],
    tapped: bool,
) -> Result<Vec<EventId>, EventError> {
    commit_ordinary_taps_inner(state, catalog, objects, tapped, CommittedTapCause::Effect, true)
}

fn commit_ordinary_taps_inner(
    state: &mut State,
    catalog: &Catalog,
    objects: &[ObjectRef],
    tapped: bool,
    cause: CommittedTapCause,
    represented_face_down: bool,
) -> Result<Vec<EventId>, EventError> {
    match cause {
        CommittedTapCause::ManaCost { .. } => {
            return Err(EventError::Invalid(
                "a mana tap must commit its actual production",
            ));
        }
        CommittedTapCause::PowerCost { .. } => {
            return Err(EventError::Invalid("power cost taps require the committed activation payment"));
        }
        CommittedTapCause::Regeneration { .. } => {
            return Err(EventError::Invalid(
                "regeneration taps commit with destruction",
            ));
        }
        CommittedTapCause::Cost | CommittedTapCause::Attack | CommittedTapCause::Enlist if !tapped => {
            return Err(EventError::Invalid(
                "this occurrence requires an actual tap",
            ));
        }
        CommittedTapCause::UntapStep if tapped => {
            return Err(EventError::Invalid("an untap step cannot tap an object"));
        }
        _ => {}
    }
    let mut seen = BTreeSet::new();
    let mut plans = Vec::new();
    let mut stun_legs = Vec::new();
    for &object in objects {
        if !seen.insert(object) {
            return Err(EventError::Invalid("tap cohort repeats an object"));
        }
        let Some(plan) = TapPlan::prepare_with_face_down(
            state, catalog, object, tapped, represented_face_down,
        )? else {
            continue;
        };
        // CR 122.1d: if a tapped permanent with a stun counter would become
        // untapped, instead remove a stun counter from it.
        if should_replace_untap_with_stun(tapped, state.has_stun_counter(object)) {
            stun_legs.push(stun_removal_leg(object));
        } else {
            plans.push(plan);
        }
    }
    let stun_count = stun_legs.len();
    let prepared_stun = if stun_legs.is_empty() {
        None
    } else {
        Some(prepare_resolved_counters(state, stun_legs)?)
    };
    let expected_events = u64::try_from(plans.len())
        .ok()
        .and_then(|count| count.checked_add(u64::try_from(stun_count).ok()?))
        .ok_or(EventError::Invalid("tap event allocation overflow"))?;
    tail(state)
        .0
        .checked_add(expected_events)
        .ok_or(EventError::Invalid("tap event allocation overflow"))?;
    for plan in &plans {
        state.set_tapped(plan.subject.reference, tapped)?;
    }
    let mut events = if let Some(prepared) = prepared_stun {
        commit_counters_with_catalog(state, catalog, prepared)?
            .into_iter()
            .map(|receipt| receipt.event)
            .collect()
    } else {
        Vec::new()
    };
    let tap_events = plans
        .iter()
        .map(|plan| append_committed_tap(state, plan, cause))
        .collect::<Result<Vec<_>, EventError>>()?;
    for (&event, plan) in tap_events.iter().zip(&plans) {
        publish_tap_observers(state, catalog, event, plan, cause)?;
    }
    events.extend(tap_events);
    Ok(events)
}

/// Snapshots must reproduce the exact tap and an already-admitted source
/// subscription. Liveness can change after nomination; context is immutable.
pub(super) fn validate_tap_subscription(
    state: &State,
    catalog: &Catalog,
    trigger: &super::Trigger,
    subscription: &super::Subscription,
    source: ObjectRef,
) -> bool {
    let TriggerContext::Tap { event } = trigger.context else {
        return false;
    };
    if event != trigger.cause {
        return false;
    }
    let Some(super::Event {
        kind:
            EventKind::TapChanged {
                before,
                tapped,
                cause,
                payment,
            },
        ..
    }) = super::event_at(state, event)
    else {
        return false;
    };
    if let CommittedTapCause::PowerCost { permanent, saddle, own_main_phase } = cause {
        let Some(paid) = payment else { return false; };
        let Some(time) = super::event_time(state, event) else { return false; };
        let actual_main = time.active_player == Some(paid.payer)
            && matches!(time.step, crate::game::scheduler::Step::PrecombatMain
                | crate::game::scheduler::Step::PostcombatMain);
        let exact_cost = catalog.ability(&paid.ability).is_some_and(|ability| {
            matches!(&ability.kind, crate::game::artifacts::AbilityKind::Activated { activation }
                if if *saddle { activation.requirements.saddle_threshold.is_some() }
                   else { activation.cost.crew_power.is_some() })
        });
        let committed_activation = super::events_after(state, event).iter()
            .take_while(|row| super::event_time(state, row.id).is_some_and(|actual| actual.revision == time.revision))
            .any(|row| matches!(&row.kind,
                EventKind::AbilityActivated { seat, source, ability, .. }
                    if *seat == paid.payer && source == permanent && ability == &paid.ability));
        if *permanent == before.reference || !state.recognized_incarnation(*permanent)
            || paid.payer != before.controller || paid.slot != CostSlotId::SOURCE
            || !before.has_type(crate::game::artifacts::CardType::Creature)
            || *own_main_phase != actual_main || !exact_cost || !committed_activation
        {
            return false;
        }
    }
    if is_exact_attachment_damage_subscription(subscription)
        && catalog.ability(&trigger.ability).is_some_and(|ability| matches!(ability.instructions.as_slice(),
            [crate::game::artifacts::Operation::TappedCreatureDamageEachOpponent { .. }]))
    {
        return matches_tap_with_attachment(&subscription.timing,
            Observer { source, owner: trigger.controller, controller: trigger.controller, zone: Zone::Battlefield },
            before, *tapped, *cause,
            Some(super::damage_dealer_attachment_observed(state, event, before.reference, source)));
    }
    matches_tap(
        state,
        None,
        &subscription.timing,
        Observer {
            source,
            owner: trigger.controller,
            controller: trigger.controller,
            zone: Zone::Battlefield,
        },
        before,
        *tapped,
        *cause,
    )
}

fn should_replace_untap_with_stun(becomes_tapped: bool, has_stun_counter: bool) -> bool {
    !becomes_tapped && has_stun_counter
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn stun_counter_only_replaces_untap_transitions() {
        assert!(should_replace_untap_with_stun(false, true));
        assert!(!should_replace_untap_with_stun(false, false));
        assert!(!should_replace_untap_with_stun(true, true));
        assert!(!should_replace_untap_with_stun(true, false));
    }

    #[test]
    fn power_cost_tap_filters_crew_saddle_and_main_phase_without_admitting_ordinary_taps() {
        let permanent = ObjectRef { id: crate::game::state::ObjectId(7), incarnation: 1 };
        for (saddle, own_main_phase) in [(false,false), (false,true), (true,false), (true,true)] {
            let cause = CommittedTapCause::PowerCost { permanent, saddle, own_main_phase };
            assert_eq!(TapManaScope::CrewPayment.admits(cause), !saddle);
            assert_eq!(TapManaScope::CrewOrSaddlePaymentInOwnMain.admits(cause), own_main_phase);
            assert!(TapManaScope::AnyTap.admits(cause));
            assert!(!TapManaScope::PaidForMana.admits(cause));
        }
        for cause in [CommittedTapCause::Cost, CommittedTapCause::Effect, CommittedTapCause::Attack] {
            assert!(!TapManaScope::CrewPayment.admits(cause));
            assert!(!TapManaScope::CrewOrSaddlePaymentInOwnMain.admits(cause));
        }
    }

    #[test]
    fn general_tap_paid_tap_and_positive_paid_tap_are_distinct() {
        use CommittedTapCause::{Effect, ManaCost};
        let zero_paid = ManaCost {
            positive_output: false,
        };
        let positive_paid = ManaCost {
            positive_output: true,
        };
        assert!(!TapManaScope::ExceptAttackDeclaration.admits(CommittedTapCause::Attack));
        assert!(TapManaScope::ExceptAttackDeclaration.admits(Effect));
        assert!(TapManaScope::ExceptAttackDeclaration.admits(CommittedTapCause::Cost));
        assert!(TapManaScope::ExceptAttackDeclaration.admits(zero_paid));
        assert!(TapManaScope::AnyTap.admits(Effect));
        assert!(TapManaScope::AnyTap.admits(zero_paid));
        assert!(!TapManaScope::PaidForMana.admits(Effect));
        assert!(TapManaScope::PaidForMana.admits(zero_paid));
        assert!(!TapManaScope::PositivePaidMana.admits(zero_paid));
        assert!(TapManaScope::PositivePaidMana.admits(positive_paid));
    }
}
