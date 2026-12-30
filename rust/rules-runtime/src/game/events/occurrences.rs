use super::history::{event_kind_at, next_event_id, reserve_event_ids};
use super::subscriptions::{
    AttackSubject, BlockSubject, ObservationWindow, Observer, SelfCombatDamageRecipient,
    SubscriptionContext, UsageLimit, ZoneMember, match_actual_step, match_zone_batch,
    matches_attachment_changed, matches_counter_placed, matches_counter_removed, matches_discard,
    matches_draw, matches_spell_cast_facts, normalize_shipped_entry,
};
use super::{
    DamageSource, DamageTarget, Event, EventError, EventId, EventKind, Trigger, TriggerId,
    TriggerSpec, ZoneDeparture, emit, emit_caused,
};
use crate::game::artifacts::trigger::{AttachmentChangeKind, LifeDirection};
use crate::game::artifacts::{
    AbilityDefinition, AbilityId, AbilityKind, CardDefinition, CardType, Catalog, TriggerEvent,
};
use crate::game::combat::{
    self, AttackAssignment, AttackDeclaration, AttackRecipient, CombatEvent, DeclaredAttack,
    DeclaredBlockPair,
};
use crate::game::layers::{CharacteristicFacts, MatchContext, current_characteristics, matches};
use crate::game::scheduler::{SchedulerEvent, Step, active_player, turn};
use crate::game::state::{AttachmentTarget, ObjectRef, SeatId, State, Zone};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum TriggerContext {
    #[default]
    None,
    Cast {
        spell: ObjectRef,
        caster: SeatId,
    },
    Entry {
        permanent: ObjectRef,
    },
    Attack {
        declaration: EventId,
        member: u32,
        attacker: ObjectRef,
        recipient: AttackRecipient,
    },
    Damage {
        event: EventId,
    },
    BlockPair {
        event: EventId,
        pair: u32,
    },
    CombatHits {
        event: EventId,
        recipient: SeatId,
    },
    Life {
        event: EventId,
    },
    SubscribedZone {
        subject: ObjectRef,
        event: EventId,
    },
    ActualStep {
        event: EventId,
        turn: u64,
        source_owner: SeatId,
    },
    Draw {
        event: EventId,
    },
    Discard {
        event: EventId,
    },
    CounterPlaced {
        event: EventId,
        subject: ObjectRef,
    },
    CounterRemoved {
        event: EventId,
        subject: ObjectRef,
    },
    AttachmentChanged {
        event: EventId,
        attachment: ObjectRef,
    },
    Tap {
        event: EventId,
    },
    Library {
        event: EventId,
    },
    Delayed {
        event: EventId,
    },
}

impl TriggerContext {
    pub fn is_none(&self) -> bool {
        matches!(self, Self::None)
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TriggerReceiptId {
    pub id: TriggerId,
    pub cause: EventId,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub discovery: Option<EventId>,
}

#[derive(Clone, Copy)]
enum Occurrence<'a> {
    Cast(&'a CharacteristicFacts),
    Entry(&'a CharacteristicFacts),
    Attack(&'a DeclaredAttack, u32, usize),
    Damage {
        recipient: SeatId,
        combat: bool,
        target: DamageTarget,
        damage_source: Option<ObjectRef>,
        target_is_creature: bool,
        target_is_planeswalker: bool,
        target_is_battle: bool,
        equipment: &'a [crate::game::attachments::AttachedCombatObserver],
    },
    Life {
        seat: SeatId,
        direction: LifeDirection,
        amount: u32,
    },
    CounterPlaced {
        subject: &'a CharacteristicFacts,
        counter: &'a str,
        amount: u32,
        counter_range: Option<(u32, u32)>,
    },
    CounterRemoved {
        subject: &'a CharacteristicFacts,
        counter: &'a str,
        amount: u32,
        counter_range: Option<(u32, u32)>,
    },
    AttachmentChanged {
        attachment: &'a CharacteristicFacts,
        target_is_player: bool,
        had_previous: bool,
    },
}

impl Occurrence<'_> {
    fn context(self, event: EventId) -> TriggerContext {
        match self {
            Self::Cast(facts) => TriggerContext::Cast {
                spell: facts.reference,
                caster: facts.controller,
            },
            Self::Entry(facts) => TriggerContext::Entry {
                permanent: facts.reference,
            },
            Self::Attack(attack, member, _) => TriggerContext::Attack {
                declaration: event,
                member,
                attacker: attack.facts.reference,
                recipient: attack.recipient,
            },
            Self::Damage { .. } => TriggerContext::Damage { event },
            Self::Life { .. } => TriggerContext::Life { event },
            Self::CounterPlaced { subject, .. } => TriggerContext::CounterPlaced {
                event,
                subject: subject.reference,
            },
            Self::CounterRemoved { subject, .. } => TriggerContext::CounterRemoved {
                event,
                subject: subject.reference,
            },
            Self::AttachmentChanged { attachment, .. } => TriggerContext::AttachmentChanged {
                event,
                attachment: attachment.reference,
            },
        }
    }

    fn matches(self, event: &TriggerEvent, source: ObjectRef, controller: SeatId) -> bool {
        self.matching_subscription(event, source, controller)
            .is_some()
            || self.matches_legacy(event, source, controller)
    }

    fn matches_legacy(self, event: &TriggerEvent, source: ObjectRef, controller: SeatId) -> bool {
        let relative = MatchContext {
            controller,
            source: Some(source),
        };
        match (self, event) {
            (Self::Entry(facts), TriggerEvent::SelfEnteredBattlefield) => facts.reference == source,
            (Self::Cast(facts), TriggerEvent::SelfSpellCast) => facts.reference == source,
            (Self::Attack(attack, _, _), TriggerEvent::SelfAttacked) => {
                attack.facts.reference == source
            }
            (Self::Cast(facts), TriggerEvent::SpellCast { predicate })
            | (Self::Entry(facts), TriggerEvent::EnteredBattlefield { predicate }) => {
                matches(facts, predicate, relative)
            }
            (Self::Attack(attack, _, _), TriggerEvent::Attacked { predicate }) => {
                matches(&attack.facts, predicate, relative)
            }
            (
                Self::Damage {
                    recipient, combat, ..
                },
                TriggerEvent::DamageDealt {
                    recipient: relation,
                    combat: required,
                },
            ) => {
                relation.matches(controller, recipient)
                    && required.is_none_or(|value| value == combat)
            }
            (
                Self::Damage {
                    combat,
                    target: DamageTarget::Object(target),
                    ..
                },
                TriggerEvent::DamageDealtToSelf {
                    combat: required_combat,
                },
            ) => target == source && required_combat.is_none_or(|expected| expected == combat),
            (
                Self::Attack(attack, _, attacker_count),
                TriggerEvent::Battalion,
            ) => attack.facts.reference == source && attacker_count >= 3,
            (Self::Cast(facts), TriggerEvent::Prowess) => {
                facts.controller == controller && !facts.has_type(CardType::Creature)
            }
            (Self::Entry(facts), TriggerEvent::Constellation) => {
                facts.controller == controller && facts.has_type(CardType::Enchantment)
            }
            (
                Self::Life {
                    seat, direction, ..
                },
                TriggerEvent::LifeChanged {
                    recipient,
                    direction: required,
                },
            ) => direction == *required && recipient.matches(controller, seat),
            (
                Self::Life {
                    seat,
                    direction: LifeDirection::Gain,
                    amount,
                },
                TriggerEvent::LifeGained { recipient, minimum },
            ) => recipient.matches(controller, seat) && minimum.is_none_or(|min| amount >= min),
            (
                Self::Life {
                    seat,
                    direction: LifeDirection::Loss,
                    amount,
                },
                TriggerEvent::LifeLost { recipient, minimum },
            ) => recipient.matches(controller, seat) && minimum.is_none_or(|min| amount >= min),
            (
                Self::CounterPlaced {
                    subject,
                    counter,
                    amount,
                    ..
                },
                TriggerEvent::CounterPlaced { kind, predicate },
            ) => {
                amount > 0
                    && kind.is_none_or(|expected| expected.name() == counter)
                    && predicate
                        .as_ref()
                        .is_none_or(|pred| matches(subject, pred, relative))
            }
            (
                Self::CounterPlaced {
                    subject,
                    counter,
                    amount,
                    counter_range,
                },
                TriggerEvent::SagaChapter { chapter },
            ) => {
                subject.reference == source
                    && amount > 0
                    && counter == "lore"
                    && *chapter > 0
                    && counter_range.is_none_or(|(prev, new)| {
                        saga_chapter_reached(counter, prev, new, *chapter)
                    })
            }
            (
                Self::CounterRemoved {
                    subject,
                    counter,
                    amount,
                    counter_range,
                },
                TriggerEvent::CounterRemoved {
                    kind,
                    predicate,
                    last_only,
                },
            ) => {
                amount > 0
                    && (!*last_only
                        || counter_range.is_none_or(|(prev, next)| prev > 0 && next == 0))
                    && kind.is_none_or(|expected| expected.name() == counter)
                    && predicate
                        .as_ref()
                        .is_none_or(|pred| matches(subject, pred, relative))
            }
            // Discard triggers are published/validated via `publish_card_discarded_legacy`
            // and `validate_card_discarded_legacy`, not through `Occurrence`.
            (_, TriggerEvent::SelfCardDiscarded) => false,
            // Delayed boundaries are published/validated via `TriggerContext::Delayed`
            // and `valid_delayed_binding`, not through `Occurrence`.
            (_, TriggerEvent::DelayedBoundary) => false,
            (
                Self::AttachmentChanged {
                    attachment,
                    had_previous,
                    ..
                },
                TriggerEvent::AttachmentChanged { change, predicate },
            ) => {
                let change_ok = match change {
                    AttachmentChangeKind::Any | AttachmentChangeKind::Attached => true,
                    AttachmentChangeKind::Unattached => had_previous,
                };
                change_ok
                    && predicate
                        .as_ref()
                        .is_none_or(|pred| matches(attachment, pred, relative))
            }
            _ => false,
        }
    }

    fn matching_subscription<'e>(
        self,
        event: &'e TriggerEvent,
        source: ObjectRef,
        controller: SeatId,
    ) -> Option<&'e super::Subscription> {
        event
            .subscriptions()
            .iter()
            .find(|subscription| self.matches_subscription(subscription, source, controller))
    }

    fn matches_subscription(
        self,
        subscription: &super::Subscription,
        source: ObjectRef,
        controller: SeatId,
    ) -> bool {
        use super::Timing;
        match (self, &subscription.timing) {
            (Self::Cast(facts), timing @ Timing::SpellCast { .. }) => {
                matches_spell_cast_facts(timing, source, controller, facts)
            }
            (
                Self::Attack(attack, _, _),
                Timing::Attack {
                    subject: AttackSubject::OwnedCommander,
                },
            ) => attack
                .commander
                .is_some_and(|designation| designation.owner == controller),
            (
                Self::Attack(attack, _, _),
                Timing::Attack {
                    subject: AttackSubject::Source,
                },
            ) => attack.facts.reference == source,
            (
                Self::Attack(attack, _, _),
                Timing::Attack {
                    subject: AttackSubject::Controlled,
                },
            ) => attack.facts.controller == controller,
            (
                Self::Attack(attack, _, attacker_count),
                Timing::Attack {
                    subject: AttackSubject::ControlledAlone,
                },
            ) => attacker_count == 1 && attack.facts.controller == controller,
            (
                Self::Attack(attack, _, attacker_count),
                Timing::Attack {
                    subject: AttackSubject::SelfWithMinAttackers { minimum },
                },
            ) => attack.facts.reference == source && attacker_count >= *minimum as usize,
            (
                Self::Attack(attack, _, _),
                Timing::Attack {
                    subject: AttackSubject::EquippedCreature,
                },
            ) => attack.equipment.iter().any(|observer| {
                observer.equipment == source
                    && observer.controller == controller
                    && observer.wearer == attack.facts.reference
            }),
            // State-dependent attack subjects require the committed declaration event
            // and are evaluated by `matches_attack_subject_in_state` in `discover` and
            // `bound_timing_subscription`.
            (
                Self::Attack(..),
                Timing::Attack {
                    subject:
                        AttackSubject::AttachedCreature
                        | AttackSubject::SourceAttackingMostLife
                        | AttackSubject::SourceWithStrongerCoAttacker,
                },
            ) => false,
            (
                Self::Damage {
                    combat: true,
                    target: DamageTarget::Player(_),
                    equipment,
                    ..
                },
                Timing::EquippedCombatDamageToPlayer,
            ) => equipment
                .iter()
                .any(|observer| observer.equipment == source && observer.controller == controller),
            (
                Self::Damage {
                    combat: true,
                    target,
                    damage_source,
                    target_is_planeswalker,
                    target_is_battle,
                    ..
                },
                Timing::SelfCombatDamage {
                    recipient: required_recipient,
                    opponents_only,
                },
            ) => {
                damage_source == Some(source)
                    && match required_recipient {
                        SelfCombatDamageRecipient::Player => {
                            matches!(target, DamageTarget::Player(seat) if !*opponents_only || seat != controller)
                        }
                        SelfCombatDamageRecipient::PlayerOrPlaneswalker => {
                            !*opponents_only
                                && (matches!(target, DamageTarget::Player(_))
                                    || (matches!(target, DamageTarget::Object(_))
                                        && target_is_planeswalker))
                        }
                        SelfCombatDamageRecipient::PlayerOrPlaneswalkerOrBattle => {
                            !*opponents_only
                                && (matches!(target, DamageTarget::Player(_))
                                    || (matches!(target, DamageTarget::Object(_))
                                        && (target_is_planeswalker || target_is_battle)))
                        }
                    }
            }
            (
                Self::Damage {
                    recipient,
                    combat,
                    target,
                    damage_source,
                    target_is_creature,
                    target_is_planeswalker,
                    target_is_battle,
                    ..
                },
                Timing::SelfDamageDealt {
                    recipient: kind,
                    combat: required_combat,
                    opponents_only,
                },
            ) => {
                damage_source == Some(source)
                    && required_combat.is_none_or(|expected| expected == combat)
                    && (!*opponents_only || recipient != controller)
                    && kind.matches(
                        matches!(target, DamageTarget::Player(_)),
                        target_is_creature,
                        target_is_planeswalker,
                        target_is_battle,
                    )
            }
            (
                Self::Damage {
                    combat,
                    target: DamageTarget::Object(target),
                    ..
                },
                Timing::DamageDealtToSelf {
                    combat: required_combat,
                },
            ) => target == source && required_combat.is_none_or(|expected| expected == combat),
            (
                Self::Life {
                    seat, direction, ..
                },
                Timing::Life {
                    recipient,
                    direction: required,
                },
            ) => direction == *required && recipient.matches(controller, seat),
            (
                Self::CounterPlaced {
                    subject,
                    counter,
                    amount,
                    ..
                },
                timing @ Timing::CounterPlaced { .. },
            ) => matches_counter_placed(timing, source, controller, subject, counter, amount),
            (
                Self::CounterRemoved {
                    subject,
                    counter,
                    amount,
                    counter_range,
                },
                timing @ Timing::CounterRemoved { .. },
            ) => {
                let (before, after) = counter_range.unwrap_or((amount, 0));
                matches_counter_removed(timing, source, controller, subject, counter, before, after)
            }
            (
                Self::AttachmentChanged {
                    attachment,
                    target_is_player,
                    ..
                },
                timing @ Timing::AttachmentChanged { .. },
            ) => matches_attachment_changed(
                timing,
                source,
                controller,
                attachment,
                target_is_player,
            ),
            // `Sacrificed` and `LeaveGraveyard` are published/validated via the
            // zone departure window (`publish_zone_windows` / `matches_zone_receipt`),
            // not through `Occurrence`.
            // Emitters follow in follow-up slices:
            // - `TurnedFaceUp`: face-up transition emitter in `events.rs`
            // - `SpellCastOrCopy`: spell-copy / cast publication emitter in `events.rs`
            (
                _,
                Timing::TurnedFaceUp { .. }
                | Timing::Sacrificed { .. }
                | Timing::LeaveGraveyard { .. }
                | Timing::SpellCastOrCopy { .. },
            ) => false,
            _ => false,
        }
    }
}

fn saga_chapter_reached(counter: &str, prev_count: u32, new_count: u32, chapter: u8) -> bool {
    chapter > 0
        && counter == "lore"
        && prev_count < u32::from(chapter)
        && new_count >= u32::from(chapter)
}

fn matches_attack_subject_in_state(
    state: &State,
    declaration: EventId,
    member: u32,
    attacker: ObjectRef,
    source: ObjectRef,
    controller: SeatId,
    subject: AttackSubject,
) -> Result<bool, EventError> {
    if subject == AttackSubject::AttachedCreature {
        let attached_to = state.object(source).ok().and_then(|card| card.attached_to);
        let equipment_match = event_kind(state, declaration)
            .and_then(attack_declaration)
            .and_then(|decl| decl.members.get(member as usize))
            .is_some_and(|row| {
                row.facts.reference == attacker
                    && row.equipment.iter().any(|link| {
                        link.equipment == source
                            && link.controller == controller
                            && link.wearer == attacker
                    })
            });
        return Ok(
            equipment_match
                || matches!(attached_to, Some(AttachmentTarget::Object(target)) if target == attacker),
        );
    }
    if attacker != source {
        return Ok(false);
    }
    match subject {
        AttackSubject::SourceAttackingMostLife => {
            super::combat_observers::defending_player_has_most_life(state, declaration, member)
        }
        AttackSubject::SourceWithStrongerCoAttacker => {
            super::combat_observers::has_stronger_co_attacker(state, declaration, attacker)
        }
        _ => Ok(false),
    }
}

fn state_attack_subscription<'e>(
    state: &State,
    declaration: EventId,
    member: u32,
    attacker: ObjectRef,
    source: ObjectRef,
    controller: SeatId,
    event: &'e TriggerEvent,
) -> Result<Option<&'e super::Subscription>, EventError> {
    for subscription in event.subscriptions() {
        if let super::Timing::Attack {
            subject:
                subject @ (AttackSubject::AttachedCreature
                | AttackSubject::SourceAttackingMostLife
                | AttackSubject::SourceWithStrongerCoAttacker),
        } = subscription.timing
            && matches_attack_subject_in_state(
                state,
                declaration,
                member,
                attacker,
                source,
                controller,
                subject,
            )?
        {
            return Ok(Some(subscription));
        }
    }
    Ok(None)
}

fn is_first_matching_attack_member(
    state: &State,
    declaration: EventId,
    member: u32,
    subscription: &super::Subscription,
    source: ObjectRef,
    controller: SeatId,
) -> bool {
    if subscription.cardinality != super::Cardinality::OneOrMore {
        return true;
    }
    let Some(decl) = event_kind(state, declaration).and_then(attack_declaration) else {
        return false;
    };
    let index = member as usize;
    let total = decl.members.len();
    decl.members.get(index).is_some()
        && decl.members[..index].iter().enumerate().all(|(prior_idx, prior)| {
            !Occurrence::Attack(prior, prior_idx as u32, total)
                .matches_subscription(subscription, source, controller)
        })
}

fn matches_block_subject_row(
    subject: BlockSubject,
    observer: ObjectRef,
    observer_controller: SeatId,
    attached_to: Option<AttachmentTarget>,
    row: &DeclaredBlockPair,
) -> bool {
    match subject {
        BlockSubject::Source => row.blocker == observer,
        BlockSubject::SourceBecomesBlocked => row.attacker == observer,
        BlockSubject::SourceBlocksOrBecomesBlocked => {
            row.blocker == observer || row.attacker == observer
        }
        BlockSubject::Any => true,
        BlockSubject::Controlled => row
            .blocker_facts
            .as_ref()
            .is_some_and(|facts| facts.controller == observer_controller),
        BlockSubject::AttachedCreature => {
            let equipment_match = row.equipment.iter().any(|link| {
                link.equipment == observer
                    && link.controller == observer_controller
                    && (link.wearer == row.blocker || link.wearer == row.attacker)
            });
            equipment_match
                || matches!(
                    attached_to,
                    Some(AttachmentTarget::Object(target))
                        if target == row.blocker || target == row.attacker
                )
        }
    }
}

fn matches_block_pair_attacker(
    attacker_predicate: Option<&crate::game::artifacts::ObjectPredicate>,
    attacker_facts: Option<&CharacteristicFacts>,
    controller: SeatId,
    source: ObjectRef,
) -> bool {
    attacker_predicate.is_none_or(|predicate| {
        let relative = MatchContext {
            controller,
            source: Some(source),
        };
        attacker_facts.is_some_and(|facts| matches(facts, predicate, relative))
    })
}

fn facts_error(error: crate::game::wire::Error) -> EventError {
    EventError::Dependency(error)
}

fn active_programs<'a>(
    read: &crate::game::layers::CharacteristicRead<'a>,
    catalog: &'a Catalog,
    card: &crate::game::state::Card,
) -> Result<Option<(&'a CardDefinition, &'a [AbilityDefinition])>, EventError> {
    if card.face_down || card.phased_out {
        return Ok(None);
    }
    source_programs(read, catalog, card)
}

pub(super) fn source_programs<'a>(
    read: &crate::game::layers::CharacteristicRead<'a>,
    catalog: &'a Catalog,
    card: &crate::game::state::Card,
) -> Result<Option<(&'a CardDefinition, &'a [AbilityDefinition])>, EventError> {
    if catalog.schema_version() >= 6 {
        return Ok(crate::game::layers::active_source_abilities(read, card.reference())
            .map_err(facts_error)?
            .map(|active| (active.registry_owner, active.programs)));
    }
    let definition = catalog.card(&card.definition).ok_or(EventError::Invalid(
        "trigger source has no loaded definition",
    ))?;
    Ok(Some((definition, &definition.abilities)))
}

/// Return a current, exact object acting as a damage source.
pub fn damage_source_for_object(
    state: &State,
    catalog: &Catalog,
    reference: ObjectRef,
) -> Result<Option<DamageSource>, EventError> {
    let Some(facts) = current_characteristics(state, catalog, reference).map_err(facts_error)?
    else {
        return Ok(None);
    };
    let card = state.object(reference)?;
    Ok(Some(DamageSource::from_facts_for_catalog(
        &facts,
        card.commander,
        catalog,
    )))
}

/// Resolve a damage source using its present incarnation or its last
/// authoritative departure. An older occurrence seal remains a fallback
/// for snapshots which predate recording the intervening departure.
pub fn damage_source_for_resolution(
    state: &State,
    catalog: &Catalog,
    reference: ObjectRef,
    sealed: Option<DamageSource>,
) -> Result<Option<DamageSource>, EventError> {
    if sealed.is_some_and(|facts| facts.object != Some(reference)) {
        return Err(EventError::Invalid(
            "damage source seal names a different incarnation",
        ));
    }
    if let Some(current) = damage_source_for_object(state, catalog, reference)? {
        return Ok(Some(current));
    }
    Ok(state.events.departures.damage_source(reference).or(sealed))
}
fn claim_observer_limit(
    state: &mut State,
    limit: Option<UsageLimit>,
    source: Observer,
    ability: &str,
) -> Result<bool, EventError> {
    let Some(limit) = limit else {
        return Ok(true);
    };
    let live = state
        .object(source.source)
        .ok()
        .filter(|live| live.zone == source.zone)
        .map(|live| live.reference());
    let number = turn(state).number;
    state
        .events
        .trigger_usage
        .claim(limit, number, source.source, live, ability)
}

fn discover(
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    occurrence: Occurrence<'_>,
) -> Result<(), EventError> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("events.discover");
    let mut pending = Vec::new();
    {
        let read = crate::game::layers::CharacteristicRead::new(state, catalog);
        for seat in state.live_seats() {
            for &id in state.objects_in(seat, Zone::Battlefield) {
                let card = state
                    .card(id)
                    .ok_or(EventError::Invalid("trigger source roster is stale"))?;
                let Some((definition, programs)) = active_programs(&read, catalog, card)? else {
                    continue;
                };
                let reference = card.reference();
                let observer = Observer {
                    source: reference,
                    owner: card.owner,
                    controller: card.controller,
                    zone: Zone::Battlefield,
                };
                let mut matched = Vec::new();
                for ability in programs {
                    let AbilityKind::Triggered { event: trigger_event } = &ability.kind else {
                        continue;
                    };
                    if let Some(sub) =
                        occurrence.matching_subscription(trigger_event, reference, card.controller)
                    {
                        let first_ok = match occurrence {
                            Occurrence::Attack(_, member, _)
                                if matches!(sub.timing, super::Timing::Attack { .. }) =>
                            {
                                is_first_matching_attack_member(
                                    state,
                                    event,
                                    member,
                                    sub,
                                    reference,
                                    card.controller,
                                )
                            }
                            _ => true,
                        };
                        if first_ok
                            && condition_holds(state, catalog, sub, card.controller, Some(reference))?
                        {
                            matched.push((ability, sub.limit));
                        }
                    } else if catalog.schema_version() >= 6
                        && let Occurrence::Attack(attack, member, _) = occurrence
                        && let Some(sub) = state_attack_subscription(
                            state,
                            event,
                            member,
                            attack.facts.reference,
                            reference,
                            card.controller,
                            trigger_event,
                        )?
                    {
                        if condition_holds(state, catalog, sub, card.controller, Some(reference))? {
                            matched.push((ability, sub.limit));
                        }
                    } else if catalog.schema_version() >= 6
                        && matches!(occurrence, Occurrence::Damage { .. })
                        && let TriggerEvent::DamageDealtFiltered { filter } = trigger_event
                    {
                        if matches_damage_dealt_filtered(
                            state,
                            catalog,
                            event,
                            filter,
                            reference,
                            card.controller,
                        )? {
                            matched.push((ability, None));
                        }
                    } else if (!matches!(
                        trigger_event,
                        TriggerEvent::SelfCardDiscarded
                            | TriggerEvent::SagaChapter { .. }
                            | TriggerEvent::CounterRemoved { .. }
                            | TriggerEvent::DamageDealtFiltered { .. }
                    ) || catalog.schema_version() >= 6)
                        && occurrence.matches_legacy(trigger_event, reference, card.controller)
                    {
                        matched.push((ability, None));
                    }
                }
                if matched.is_empty() {
                    continue;
                }
                let source_damage = damage_source_for_object(state, catalog, reference)?;
                for (ability, limit) in matched {
                    pending.push((
                        TriggerSpec {
                            source: Some(reference),
                            controller: card.controller,
                            card: definition.id.clone(),
                            ability: ability.id.clone(),
                        },
                        source_damage,
                        observer,
                        limit,
                    ));
                }
            }
        }
        if catalog.schema_version() >= 6
            && let Occurrence::Cast(facts) = occurrence
        {
            let spell = state.object(facts.reference)?;
            if spell.zone != Zone::Stack || spell.controller != facts.controller {
                return Err(EventError::Invalid(
                    "cast trigger lacks its exact announced spell",
                ));
            }
            if let Some((definition, programs)) = source_programs(&read, catalog, spell)? {
                let observer = Observer {
                    source: facts.reference,
                    owner: spell.owner,
                    controller: facts.controller,
                    zone: Zone::Stack,
                };
                let mut matched = Vec::new();
                for ability in programs {
                    match &ability.kind {
                        AbilityKind::Triggered {
                            event: TriggerEvent::SelfSpellCast,
                        } => matched.push((ability, None)),
                        AbilityKind::Triggered {
                            event: TriggerEvent::Subscription(subscription),
                        } if matches!(
                            &subscription.timing,
                            super::Timing::SpellCast {
                                subject: super::SubjectRelation::Source,
                                ..
                            }
                        ) && occurrence.matches_subscription(
                            subscription,
                            facts.reference,
                            facts.controller,
                        ) && condition_holds(
                            state,
                            catalog,
                            subscription,
                            facts.controller,
                            Some(facts.reference),
                        )? =>
                        {
                            matched.push((ability, subscription.limit));
                        }
                        _ => {}
                    }
                }
                if !matched.is_empty() {
                    let source_damage =
                        damage_source_for_object(state, catalog, facts.reference)?;
                    for (ability, limit) in matched {
                        pending.push((
                            TriggerSpec {
                                source: Some(facts.reference),
                                controller: facts.controller,
                                card: definition.id.clone(),
                                ability: ability.id.clone(),
                            },
                            source_damage,
                            observer,
                            limit,
                        ));
                    }
                }
            }
        }
    }
    let context = occurrence.context(event);
    let mut admitted = Vec::with_capacity(pending.len());
    for (spec, source_damage, observer, limit) in pending {
        if claim_observer_limit(state, limit, observer, &spec.ability)? {
            admitted.push((spec, context, source_damage));
        }
    }
    enqueue_discoveries(state, event, admitted)
}

/// Read the actual declared and paid X from this resolving cast trigger's occurrence.
pub fn bound_spell_x(state:&State,entry:&crate::game::scheduler::StackEntry)->Result<u32,EventError> {
    let TriggerContext::Cast {spell,caster}=entry.trigger_context else {
        return Err(EventError::Invalid("X result needs its exact cast occurrence"));
    };
    let receipt=entry.trigger_occurrence.ok_or(EventError::Invalid("X result lacks an actual cast trigger receipt"))?;
    if Some(spell)!=entry.object.source || caster!=entry.object.controller {
        return Err(EventError::Invalid("cast X differs from the trigger's own spell source"));
    }
    match event_kind(state,receipt.cause) {
        Some(EventKind::SpellCast {source,seat,announced_x:Some(x),..}) if (*source,*seat)==(spell,caster)=>Ok(*x),
        _=>Err(EventError::Invalid("cast X has no exact committed announcement")),
    }
}

pub fn bound_zone_cohort_count(state:&State,entry:&crate::game::scheduler::StackEntry)->Result<u32,EventError> {
    let TriggerContext::SubscribedZone {subject,event}=entry.trigger_context else {
        return Err(EventError::Invalid("counted result has no bound event cohort"));
    };
    if !entry.trigger_occurrence.is_some_and(|receipt|receipt.cause==event) {
        return Err(EventError::Invalid("counted result is not bound to the original occurrence"));
    }
    match event_kind(state,event) {
        Some(EventKind::ZoneCohort {members}) if members.first().is_some_and(|member|member.subject==subject) =>
            u32::try_from(members.len()).map_err(|_|EventError::Invalid("occurrence count overflow")),
        Some(EventKind::ZoneChanged {to:Some(to),destination:Zone::Battlefield,..}) if *to==subject => Ok(1),
        _=>Err(EventError::Invalid("counted occurrence has no actual arrival membership")),
    }
}

pub(super) fn enqueue_discovery(
    state: &mut State,
    event: EventId,
    spec: TriggerSpec,
    context: TriggerContext,
    source_damage: Option<DamageSource>,
) -> Result<(), EventError> {
    let id = next_event_id(state, "trigger receipt IDs exhausted")?;
    let trigger = state
        .events
        .triggers
        .enqueue_bound(spec, event, context, source_damage, id)?;
    emit_caused(
        state,
        event,
        EventKind::TriggerDiscovered {
            occurrence: trigger,
        },
    )?;
    Ok(())
}

pub(super) fn enqueue_discoveries(
    state: &mut State,
    event: EventId,
    pending: Vec<(TriggerSpec, TriggerContext, Option<DamageSource>)>,
) -> Result<(), EventError> {
    if pending.is_empty() {
        return Ok(());
    }
    state.events.triggers.reserve_ids(pending.len())?;
    reserve_event_ids(state, pending.len(), "trigger receipt IDs exhausted")?;
    for (spec, context, source_damage) in pending {
        enqueue_discovery(state, event, spec, context, source_damage)?;
    }
    Ok(())
}

pub(super) fn publish_timing_subscribers(
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    zones: &[Zone],
    mut resolve: impl FnMut(
        &super::Subscription,
        Observer,
    ) -> Result<Option<TriggerContext>, EventError>,
) -> Result<(), EventError> {
    let mut pending = Vec::new();
    {
        let read = crate::game::layers::CharacteristicRead::new(state, catalog);
        for seat in state.live_seats() {
            for &zone in zones {
                for &id in state.objects_in(seat, zone) {
                    let card = state
                        .card(id)
                        .ok_or(EventError::Invalid("timing roster has a stale member"))?;
                    let Some((definition, programs)) = active_programs(&read, catalog, card)? else {
                        continue;
                    };
                    let observer = Observer {
                        source: card.reference(),
                        owner: card.owner,
                        controller: card.controller,
                        zone,
                    };
                    for ability in programs {
                        let AbilityKind::Triggered {
                            event: TriggerEvent::Subscription(subscription),
                        } = &ability.kind
                        else {
                            continue;
                        };
                        let Some(context) = resolve(subscription, observer)? else {
                            continue;
                        };
                        if !condition_holds(
                            state,
                            catalog,
                            subscription,
                            observer.controller,
                            Some(observer.source),
                        )? {
                            continue;
                        }
                        pending.push((
                            TriggerSpec {
                                source: Some(observer.source),
                                controller: observer.controller,
                                card: definition.id.clone(),
                                ability: ability.id.clone(),
                            },
                            context,
                            damage_source_for_object(state, catalog, observer.source)?,
                            observer,
                            subscription.limit,
                        ));
                    }
                }
            }
        }
    }
    let mut admitted = Vec::with_capacity(pending.len());
    for (spec, context, source_damage, observer, limit) in pending {
        if claim_observer_limit(state, limit, observer, &spec.ability)? {
            admitted.push((spec, context, source_damage));
        }
    }
    enqueue_discoveries(state, event, admitted)
}

/// Use only after the scheduler accepts the actual boundary, including any
/// skip/extra-step rules. Ordinary and delayed abilities reach the same queue.
pub fn publish_step(
    state: &mut State,
    catalog: &Catalog,
    number: u64,
    active: SeatId,
    step: Step,
) -> Result<EventId, EventError> {
    if turn(state).number != number || turn(state).step != step || active_player(state) != active {
        return Err(EventError::Invalid(
            "step event does not match the actual boundary",
        ));
    }
    let event = emit(
        state,
        EventKind::Scheduler(SchedulerEvent::StepBegan { active, step }),
    )?;
    if step == Step::Untap && super::has_event_time(state) && state.player(active)?.in_game {
        commit_untap_phasing(state, catalog, event)?;
    }
    let records_upkeep = catalog.schema_version() >= 5
        && step == Step::Upkeep
        && state.player(active)?.in_game
        && state.rules_profile().state_modes().control_history.records_acquisition_timestamps();
    if records_upkeep {
        super::turn_occurrences::record_upkeep(state, catalog, active, event)?;
    }
    let echo_eligible = if records_upkeep {
        super::turn_occurrences::echo_upkeep_eligible(state, event, active).to_vec()
    } else {
        Vec::new()
    };
    publish_timing_subscribers(
        state,
        catalog,
        event,
        &[Zone::Battlefield, Zone::Graveyard],
        |subscription, observer| {
            if subscription.timing == super::Timing::Echo {
                return Ok((observer.controller == active
                    && echo_eligible.contains(&observer.source))
                .then_some(TriggerContext::ActualStep {
                    event,
                    turn: number,
                    source_owner: observer.owner,
                }));
            }
            Ok(
                match_actual_step(subscription, observer, event, number, active, step)?.map(|_| {
                    TriggerContext::ActualStep {
                        event,
                        turn: number,
                        source_owner: observer.owner,
                    }
                }),
            )
        },
    )?;
    if super::has_event_time(state) {
        super::triggers::advance_delays_at(state, event)?;
        return Ok(event);
    }
    match step {
        Step::Upkeep => super::advance_delays(
            state,
            super::DelayClock::Upkeep {
                turn: number,
                active,
            },
        )?,
        Step::End => super::advance_delays(state, super::DelayClock::EndStep { turn: number })?,
        _ => {}
    }
    Ok(event)
}

/// Publish one actual goad designation from the current effect resolver.
pub fn commit_goad(
    state: &mut State,
    catalog: &Catalog,
    entry: &crate::game::scheduler::StackEntry,
    permanent: ObjectRef,
    rest_of_game: bool,
) -> Result<Option<EventId>, EventError> {
    use crate::game::artifacts::CardType;
    use crate::game::state::GoadDesignation;

    let goader = entry.object.controller;
    let cause = crate::game::effects::cause(entry)
        .filter(|&cause| super::event_at(state, cause).is_some())
        .ok_or(EventError::Invalid("goad requires its originally announced effect"))?;
    if !super::has_event_time(state)
        || crate::game::scheduler::stack(state).last() != Some(entry)
        || !current_characteristics(state, catalog, permanent).map_err(facts_error)?
            .is_some_and(|facts| facts.zone == Zone::Battlefield && facts.has_type(CardType::Creature))
    {
        return Err(EventError::Invalid("goad requires a resolving effect and current creature"));
    }
    let Some(expiry) = state.prepare_goad_designation(permanent, goader, rest_of_game)? else {
        return Ok(None);
    };
    let created = emit_caused(state, cause, EventKind::PermanentGoaded { permanent, goader, expiry })?;
    state.commit_goad_designation(permanent, GoadDesignation { goader, expiry, created })?;
    Ok(Some(created))
}

/// Commit the exact current untap plan before any actual untapping.
pub fn commit_untap_phasing(
    state: &mut State,
    catalog: &Catalog,
    boundary: EventId,
) -> Result<(), EventError> {
    let active = active_player(state);
    if catalog.schema_version() < 6
        || !matches!(event_kind(state, boundary),
            Some(EventKind::Scheduler(SchedulerEvent::StepBegan { active: owner, step: Step::Untap }))
                if *owner == active)
        || super::event_time(state, boundary) != Some(super::EventTimeStamp::capture(state))
        || !super::events_after(state, boundary).is_empty()
    {
        return Err(EventError::Invalid("phasing requires the current untap boundary"));
    }

    let updates = crate::game::layers::plan_untap_phasing(state, catalog, active)
        .map_err(EventError::Dependency)?;
    if updates.is_empty() {
        return Ok(());
    }
    next_event_id(state, "event ID exhausted")?;
    let phased_in = updates.iter().filter(|row| row.after.is_none()).map(|row| row.object).collect();
    let phased_out = updates.iter().filter(|row| row.after.is_some()).map(|row| row.object).collect();
    state.apply_phase_status_updates(&updates)?;
    emit_caused(state, boundary, EventKind::PermanentPhased { active, phased_in, phased_out })?;
    Ok(())
}

/// Public "draw" never discloses the drawn card. Opening draws and mulligans
/// are recorded without in-game ordinal or associated trigger publication.
pub fn publish_committed_draw(
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    mode: super::DrawMode,
) -> Result<EventId, EventError> {
    publish_committed_draw_with_cause(state, catalog, seat, mode, None)
}

pub(super) fn publish_committed_draw_with_cause(
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    mode: super::DrawMode,
    cause: Option<EventId>,
) -> Result<EventId, EventError> {
    if !state.player(seat)?.in_game {
        return Err(EventError::Invalid("draw recipient is not live"));
    }
    let actual = turn(state);
    let number = actual.number;
    let own_step = actual.step == Step::Draw && active_player(state) == seat;
    if super::has_event_time(state) {
        super::draw_progress::validate_draw_arrival(state, seat, cause)?;
    }
    let facts = if mode == super::DrawMode::DuringPlay {
        Some(state.events.draws.advance(seat, number, own_step)?)
    } else {
        None
    };
    let kind = EventKind::CardDrawn { seat, facts };
    let event = match cause {
        Some(cause) => emit_caused(state, cause, kind)?,
        None => emit(state, kind)?,
    };
    if let Some(facts) = facts {
        publish_timing_subscribers(
            state,
            catalog,
            event,
            &[Zone::Battlefield],
            |subscription, observer| {
                Ok(matches_draw(subscription, observer, seat, facts)
                    .then_some(TriggerContext::Draw { event }))
            },
        )?;
    }
    Ok(event)
}

fn condition_holds(
    state: &State,
    catalog: &Catalog,
    subscription: &super::Subscription,
    controller: SeatId,
    source: Option<ObjectRef>,
) -> Result<bool, EventError> {
    match &subscription.intervening {
        Some(condition) => condition.holds(state, catalog, MatchContext { controller, source }),
        None => Ok(true),
    }
}

/// Check a represented intervening-if against current state at the actual
/// resolution boundary; use the original controller and source binding.
pub fn intervening_condition_holds(
    state: &State,
    catalog: &Catalog,
    entry: &crate::game::scheduler::StackEntry,
) -> Result<bool, EventError> {
    let Some(key) = entry.object.program.ability.as_deref() else {
        return Ok(true);
    };
    let ability = catalog
        .ability(key)
        .ok_or(EventError::Invalid("resolving trigger ability is absent"))?;
    let AbilityKind::Triggered {
        event: TriggerEvent::Subscription(subscription),
    } = &ability.kind
    else {
        return Ok(true);
    };
    if subscription.timing == super::Timing::Echo {
        return Ok(
            matches!(entry.trigger_context, TriggerContext::ActualStep { event, .. }
            if entry.object.source.is_some_and(|source| super::turn_occurrences::echo_upkeep_condition_holds(
                state, event, entry.object.controller, source,
            ))),
        );
    }
    if subscription.intervening == Some(super::InterveningCondition::EntrantNameAbsent) {
        let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
            return Err(EventError::Invalid("entry name check lacks its exact originating event"));
        };
        if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event) {
            return Err(EventError::Invalid("entry name check differs from its actual trigger occurrence"));
        }
        return super::entry_observers::entrant_name_absent(
            state, catalog, entry.object.controller, subject, event, true,
        );
    }
    if subscription.intervening.as_ref().is_some_and(|condition| condition.soulbond_other_entry().is_some()) {
        let Some(source) = entry.object.source else { return Ok(false) };
        let entrant = bound_soulbond_entry(state, entry)?;
        return soulbond_available(state, catalog, source, entry.object.controller, entrant);
    }
    // Persist / Undying (CR 702.79a / CR 702.93a): a source-counter condition
    // on a self-departure trigger is a lookback check already enforced on the
    // live battlefield object in `zone_observers(BeforeDeparture)` and is not
    // re-read against the departed object in its new zone.
    if let super::Timing::Zone {
        transition:
            transition
            @ (super::ZoneTiming::Dies
            | super::ZoneTiming::Leave
            | super::ZoneTiming::PutIntoGraveyard),
        subject: super::SubjectRelation::Source,
        ..
    } = &subscription.timing
        && matches!(
            subscription.intervening.as_ref(),
            Some(
                super::InterveningCondition::SourceCounterAtLeast { .. }
                    | super::InterveningCondition::SourceCounterAbsent { .. }
            )
        )
    {
        let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
            return Err(EventError::Invalid(
                "departure counter condition lacks its exact originating event",
            ));
        };
        if Some(subject) != entry.object.source
            || !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
            || !matches!(
                event_kind(state, event),
                Some(EventKind::ZoneChanged {
                    origin: Zone::Battlefield,
                    destination,
                    from: Some(prior),
                    ..
                }) if *prior == subject
                    && (matches!(transition, super::ZoneTiming::Leave)
                        || *destination == Zone::Graveyard)
            )
        {
            return Err(EventError::Invalid(
                "departure counter condition differs from its actual departure receipt",
            ));
        }
        return Ok(true);
    }
    condition_holds(
        state,
        catalog,
        subscription,
        entry.object.controller,
        entry.object.source,
    )
}

pub fn bound_soulbond_entry(
    state: &State,
    entry: &crate::game::scheduler::StackEntry,
) -> Result<Option<ObjectRef>, EventError> {
    let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
        return Err(EventError::Invalid("soulbond requires an exact committed entry context"));
    };
    let source = entry.object.source.ok_or(EventError::Invalid("soulbond has no exact source"))?;
    if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
        || !matches!(event_kind(state, event), Some(EventKind::ZoneChanged {
            origin, to: Some(entering), destination: Zone::Battlefield, entry: Some(facts), ..
        }) if *origin != Zone::Battlefield && *entering == subject && facts.reference == subject
            && facts.has_type(crate::game::artifacts::CardType::Creature))
    {
        return Err(EventError::Invalid("soulbond differs from its original creature arrival"));
    }
    Ok((subject != source).then_some(subject))
}

fn soulbond_available(
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    controller: SeatId,
    entrant: Option<ObjectRef>,
) -> Result<bool, EventError> {
    let read = crate::game::layers::CharacteristicRead::new(state, catalog);
    crate::game::layers::soulbond_candidates(&read, source, controller, entrant)
        .map(|candidates| !candidates.is_empty())
        .map_err(EventError::Dependency)
}

pub fn publish_soulbond(
    state: &mut State,
    pair: crate::game::layers::SoulbondPair,
    cause: EventId,
) -> Result<EventId, EventError> {
    let first = pair.first.object;
    let second = pair.second.object;
    let rows = super::journal(state);
    if !super::has_event_time(state) || !state.soulbond_pairs().contains(&pair)
        || soulbond_pair_trigger(rows, cause, first, second, pair.controller).is_none()
        || super::events_after(state, cause).iter().any(|row| {
            matches!(row.kind, EventKind::SoulbondPaired { pair: existing, .. } if existing == pair.id)
                || (row.cause == Some(cause) && matches!(row.kind, EventKind::SoulbondPaired { .. }))
        })
    {
        return Err(EventError::Invalid("soulbond publication requires one actual triggered pairing"));
    }
    emit_caused(state, cause, EventKind::SoulbondPaired { first, second, controller: pair.controller, pair: pair.id })
}

fn soulbond_pair_trigger(
    rows: &[Event],
    discovery: EventId,
    first: ObjectRef,
    second: ObjectRef,
    controller: SeatId,
) -> Option<(&Trigger, bool)> {
    let row = super::event_at_rows(rows, discovery)?;
    let EventKind::TriggerDiscovered { occurrence } = &row.kind else { return None };
    let TriggerContext::SubscribedZone { subject, event } = occurrence.context else { return None };
    if first == second || occurrence.source != Some(first) || occurrence.controller != controller
        || occurrence.discovery != Some(discovery) || row.cause != Some(event)
        || occurrence.cause != event || (subject != first && subject != second)
        || !matches!(super::event_at_rows(rows, event)?.kind, EventKind::ZoneChanged {
            origin, destination: Zone::Battlefield, to: Some(object), ..
        } if origin != Zone::Battlefield && object == subject)
    {
        return None;
    }
    Some((occurrence, subject != first))
}

pub(super) fn validate_soulbond_pair_events(rows: &[Event], catalog: &Catalog) -> Result<(), EventError> {
    use crate::game::artifacts::trigger::SoulbondRole;
    let mut pairs = std::collections::BTreeSet::new();
    let mut sources = std::collections::BTreeSet::new();
    for row in rows {
        let EventKind::SoulbondPaired { first, second, controller, pair } = row.kind else { continue };
        let valid = row.cause.is_some_and(|cause| {
            sources.insert(cause) && soulbond_pair_trigger(rows, cause, first, second, controller)
                .is_some_and(|(trigger, other)| {
                    let expected = if other { SoulbondRole::OtherEntry } else { SoulbondRole::OwnEntry };
                    matches!(catalog.ability(&trigger.ability).map(|ability| &ability.kind),
                        Some(AbilityKind::Triggered { event }) if event.soulbond_role() == Some(expected))
                })
        });
        if !valid || pair == 0 || !pairs.insert(pair) {
            return Err(EventError::Invalid("saved soulbond pairing has no exact authorized occurrence"));
        }
    }
    Ok(())
}

fn matches_library_timing(
    subscription: &super::Subscription,
    observer: Observer,
    actor: SeatId,
    owner: SeatId,
    action: super::LibraryActionKind,
) -> bool {
    let super::Timing::Library {
        action: timing,
        player,
    } = &subscription.timing
    else {
        return false;
    };
    timing
        .actor(actor, owner, action)
        .is_some_and(|seat| player.matches(observer.controller, seat))
}

pub(super) fn publish_library_subscribers(
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    result: super::CommittedLibraryAction,
) -> Result<(), EventError> {
    publish_timing_subscribers(
        state,
        catalog,
        event,
        &[Zone::Battlefield],
        |subscription, observer| {
            Ok(matches_library_timing(
                subscription,
                observer,
                result.actor,
                result.library_owner,
                result.kind,
            )
            .then_some(TriggerContext::Library { event }))
        },
    )
}

fn bound_timing_subscription(
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    subscription: &super::Subscription,
    source: ObjectRef,
) -> Result<bool, EventError> {
    let event = trigger.cause;
    if matches!(
        subscription.timing,
        super::Timing::EquippedBlockedByCreature
            | super::Timing::ControlledCombatDamageToPlayer { .. }
    ) {
        return super::combat_observers::matches_receipt(state, trigger, subscription, source);
    }
    if subscription.timing == super::Timing::Echo {
        return Ok(
            matches!(trigger.context, TriggerContext::ActualStep { event: actual, .. }
            if actual == event && super::turn_occurrences::echo_upkeep_qualified(state, event, trigger.controller, source)),
        );
    }
    if let super::Timing::Block { subject } = subscription.timing {
        if subject != BlockSubject::Source && catalog.schema_version() < 6 {
            return Ok(false);
        }
        let TriggerContext::BlockPair { event: bound, pair } = trigger.context else {
            return Ok(false);
        };
        if bound != event {
            return Ok(false);
        }
        let Some(EventKind::Combat(CombatEvent::BlockingPairs { pairs, .. })) =
            event_kind(state, event)
        else {
            return Ok(false);
        };
        let index = pair as usize;
        let attached_to = state.object(source).ok().and_then(|card| card.attached_to);
        return Ok(pairs.get(index).is_some_and(|row| {
            matches_block_subject_row(subject, source, trigger.controller, attached_to, row)
                && pairs[..index].iter().all(|prior| {
                    !matches_block_subject_row(
                        subject,
                        source,
                        trigger.controller,
                        attached_to,
                        prior,
                    )
                })
        }));
    }
    if let super::Timing::BlockPair { attacker } = &subscription.timing {
        if catalog.schema_version() < 6 {
            return Ok(false);
        }
        let TriggerContext::BlockPair { event: bound, pair } = trigger.context else {
            return Ok(false);
        };
        if bound != event {
            return Ok(false);
        }
        let Some(EventKind::Combat(CombatEvent::BlockingPairs { pairs, .. })) =
            event_kind(state, event)
        else {
            return Ok(false);
        };
        return Ok(pairs.get(pair as usize).is_some_and(|row| {
            row.blocker == source
                && matches_block_pair_attacker(
                    attacker.as_ref(),
                    row.attacker_facts.as_ref(),
                    trigger.controller,
                    source,
                )
        }));
    }
    if let super::Timing::Attack {
        subject:
            subject @ (AttackSubject::AttachedCreature
            | AttackSubject::SourceAttackingMostLife
            | AttackSubject::SourceWithStrongerCoAttacker),
    } = subscription.timing
    {
        if catalog.schema_version() < 6 {
            return Ok(false);
        }
        let TriggerContext::Attack {
            declaration,
            member,
            attacker,
            ..
        } = trigger.context
        else {
            return Ok(false);
        };
        if declaration != event {
            return Ok(false);
        }
        return matches_attack_subject_in_state(
            state,
            declaration,
            member,
            attacker,
            source,
            trigger.controller,
            subject,
        );
    }
    // Emitters follow in follow-up slices:
    // - `TurnedFaceUp`: face-up transition emitter in `events.rs`
    // - `SpellCastOrCopy`: spell-copy / cast publication emitter in `events.rs`
    if matches!(
        subscription.timing,
        super::Timing::TurnedFaceUp { .. } | super::Timing::SpellCastOrCopy { .. }
    ) {
        return Ok(false);
    }
    if matches!(
        subscription.timing,
        super::Timing::Sacrificed { .. } | super::Timing::LeaveGraveyard { .. }
    ) && catalog.schema_version() < 6
    {
        return Ok(false);
    }
    if matches!(
        subscription.timing,
        super::Timing::Attack { .. }
            | super::Timing::EquippedCombatDamageToPlayer
            | super::Timing::SelfCombatDamage { .. }
            | super::Timing::SelfDamageDealt { .. }
            | super::Timing::DamageDealtToSelf { .. }
            | super::Timing::SpellCast { .. }
            | super::Timing::Life { .. }
    ) {
        let matched =
            bound_occurrence(state, catalog, event, trigger.context)?.is_some_and(|occurrence| {
                occurrence.matches_subscription(subscription, source, trigger.controller)
            });
        if !matched {
            return Ok(false);
        }
        if matches!(subscription.timing, super::Timing::Attack { .. })
            && let TriggerContext::Attack {
                declaration,
                member,
                ..
            } = trigger.context
        {
            return Ok(is_first_matching_attack_member(
                state,
                declaration,
                member,
                subscription,
                source,
                trigger.controller,
            ));
        }
        return Ok(true);
    }
    if let TriggerContext::Discard { event: bound } = trigger.context {
        if bound != event {
            return Ok(false);
        }
        let Some(EventKind::ZoneChanged {
            origin: Zone::Hand,
            destination: Zone::Graveyard,
            to,
            ..
        }) = event_kind_at(state, event)
        else {
            return Ok(false);
        };
        let Some(owner) = super::event_context::hand_change_owner(state, event)
            .or_else(|| (*to).and_then(|obj| state.object(obj).ok().map(|card| card.owner)))
        else {
            return Ok(false);
        };
        return Ok(matches_discard(
            subscription,
            Observer {
                source,
                owner: trigger.controller,
                controller: trigger.controller,
                zone: subscription.source.zone(),
            },
            owner,
        ));
    }
    if let TriggerContext::CounterPlaced {
        event: bound,
        subject,
    } = trigger.context
    {
        if bound != event {
            return Ok(false);
        }
        let Some(EventKind::CounterPlaced {
            subject: actual,
            counter,
            amount,
        }) = event_kind_at(state, event)
        else {
            return Ok(false);
        };
        if *actual != subject || *amount == 0 {
            return Ok(false);
        }
        let Some(facts) = current_or_departed_facts(state, catalog, subject)? else {
            return Ok(false);
        };
        return Ok(matches_counter_placed(
            &subscription.timing,
            source,
            trigger.controller,
            &facts,
            counter,
            *amount,
        ));
    }
    if let TriggerContext::CounterRemoved {
        event: bound,
        subject,
    } = trigger.context
    {
        if bound != event {
            return Ok(false);
        }
        let Some(EventKind::CounterRemoved {
            subject: actual,
            counter,
            amount,
            ..
        }) = event_kind_at(state, event)
        else {
            return Ok(false);
        };
        if *actual != subject || *amount == 0 {
            return Ok(false);
        }
        let Some(facts) = current_or_departed_facts(state, catalog, subject)? else {
            return Ok(false);
        };
        return Ok(matches_counter_removed(
            &subscription.timing,
            source,
            trigger.controller,
            &facts,
            counter,
            *amount,
            0,
        ));
    }
    if let TriggerContext::AttachmentChanged {
        event: bound,
        attachment,
    } = trigger.context
    {
        if bound != event {
            return Ok(false);
        }
        let target_is_player = match event_kind_at(state, event) {
            Some(EventKind::AttachmentChanged { source: actual, .. }) if *actual == attachment => {
                false
            }
            Some(EventKind::PlayerAttachmentChanged { source: actual, .. })
                if *actual == attachment =>
            {
                true
            }
            _ => return Ok(false),
        };
        let Some(facts) = current_or_departed_facts(state, catalog, attachment)? else {
            return Ok(false);
        };
        return Ok(matches_attachment_changed(
            &subscription.timing,
            source,
            trigger.controller,
            &facts,
            target_is_player,
        ));
    }
    if matches!(trigger.context, TriggerContext::Tap { .. }) {
        return Ok(super::tap::validate_tap_subscription(
            state,
            trigger,
            subscription,
            source,
        ));
    }
    if let TriggerContext::Library { event: bound } = trigger.context {
        return Ok(bound == event
            && matches!(event_kind(state, event),
                Some(EventKind::LibraryAction { actor, owner, action }) if matches_library_timing(
                    subscription,
                    Observer { source, controller: trigger.controller, owner: trigger.controller, zone: Zone::Battlefield },
                    *actor, *owner, *action
                )
            ));
    }
    let zone = subscription.source.zone();
    let observer = |owner| Observer {
        source,
        owner,
        zone,
        controller: trigger.controller,
    };
    if let TriggerContext::SubscribedZone {
        subject,
        event: actual,
    } = trigger.context
    {
        return Ok(actual == event
            && matches_zone_receipt(
                state,
                event,
                subject,
                subscription,
                observer(trigger.controller),
            )?);
    }
    Ok(match (trigger.context, event_kind(state, event)) {
        (
            TriggerContext::ActualStep {
                event: context,
                turn,
                source_owner,
            },
            Some(EventKind::Scheduler(SchedulerEvent::StepBegan { active, step })),
        ) if context == event => match_actual_step(
            subscription,
            observer(source_owner),
            event,
            turn,
            *active,
            *step,
        )?
        .is_some(),
        (
            TriggerContext::Draw { event: context },
            Some(EventKind::CardDrawn {
                seat,
                facts: Some(facts),
            }),
        ) if context == event => {
            matches_draw(subscription, observer(trigger.controller), *seat, *facts)
        }
        _ => false,
    })
}
fn cast_arrival_matches(kind: Option<&EventKind>, source: ObjectRef) -> bool {
    let Some(EventKind::ZoneChanged {
        from, origin, to: Some(arrived), destination: Zone::Stack, ..
    }) = kind else {
        return false;
    };
    *origin != Zone::Stack
        && *arrived == source
        && source.incarnation > 0
        && from.is_none_or(|prior| {
            prior.id == source.id && prior.incarnation.checked_add(1) == Some(source.incarnation)
        })
}

/// Exact prepayment target information retained for the announced action.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct PreparedTargetAnnouncement {
    time: super::EventTimeStamp,
    actor: SeatId,
    source: ObjectRef,
    ability: String,
    targets: Vec<crate::game::wire::Target>,
    permanents: Vec<TargetedPermanent>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TargetedPermanent {
    pub object: ObjectRef,
    pub controller: SeatId,
}

pub fn prepare_target_announcement(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    ability: &str,
    targets: &[crate::game::wire::Target],
) -> Result<PreparedTargetAnnouncement, EventError> {
    use crate::game::wire::Target;
    if !super::has_event_time(state) || !state.player(actor)?.in_game || targets.is_empty()
        || catalog.ability(ability).is_none() || state.object(source).is_err()
    {
        return Err(EventError::Invalid("target announcement lacks its authorized source and selections"));
    }
    let mut seen = std::collections::BTreeSet::new();
    let mut permanents = Vec::new();
    for target in targets {
        let Target::Object { object } = target else { continue };
        let card = state.object(*object)?;
        if card.zone == Zone::Battlefield && !card.phased_out && seen.insert(*object) {
            permanents.push(TargetedPermanent { object: *object, controller: card.controller });
        }
    }
    Ok(PreparedTargetAnnouncement {
        time: super::EventTimeStamp::capture(state),
        actor,
        source,
        ability: ability.to_owned(),
        targets: targets.to_vec(),
        permanents,
    })
}

pub fn publish_target_announcement(
    state: &mut State,
    prepared: PreparedTargetAnnouncement,
    stack: crate::game::state::StackId,
    placement: EventId,
) -> Result<EventId, EventError> {
    use crate::game::scheduler::StackKind;
    let entry = crate::game::scheduler::stack(state).last().filter(|entry| entry.id == stack)
        .ok_or(EventError::Invalid("target announcement lacks its actual active stack item"))?;
    let source = entry.object.source.ok_or(EventError::Invalid("targeted action lacks its exact source"))?;
    let row = super::event_at(state, placement)
        .ok_or(EventError::Invalid("target announcement lacks its actual placement event"))?;
    let actual = matches!(row.kind,
        EventKind::Scheduler(SchedulerEvent::SpellPlaced { stack: placed, actor, source: spell })
            if (placed, actor, spell) == (stack, prepared.actor, source));
    if !actual
        || !crate::game::actions::uses_native_prepayment_placement(state)
        || state.rules_profile().action_modes().target_announcements()
            != crate::game::actions::AnnouncementTiming::BeforePayment
        || entry.object.kind != StackKind::Spell
        || entry.action_announcement.is_some()
        || prepared.source != source
        || !row.cause.is_some_and(|cause| cast_arrival_matches(event_kind(state, cause), source))
        || prepared.time != super::EventTimeStamp::capture(state)
        || entry.object.controller != prepared.actor
        || entry.object.program.ability.as_deref() != Some(prepared.ability.as_str())
        || entry.object.targets != prepared.targets
        || super::events_after(state, placement).iter().any(|event| {
            matches!(event.kind, EventKind::TargetsAnnounced { stack: existing, .. } if existing == stack)
        })
    {
        return Err(EventError::Invalid("target announcement differs from its exact committed declaration"));
    }
    emit_caused(state, placement, EventKind::TargetsAnnounced {
        stack, actor: prepared.actor, source, ability: prepared.ability,
        targets: prepared.targets, permanents: prepared.permanents,
    })
}

fn later_target_controller(state: &State, announcement: EventId, object: ObjectRef) -> Option<SeatId> {
    // Use the first independent subsequent control/departure boundary for this
    // incarnation. Elimination can return control without a ControlChanged row.
    for row in super::events_after(state, announcement) {
        match &row.kind {
            EventKind::ControlChanged { permanent, previous, .. } if *permanent == object => {
                return Some(*previous);
            }
            EventKind::ZoneChanged { from: Some(prior), origin: Zone::Battlefield, details, .. }
                if *prior == object =>
            {
                return details.as_ref()?.participants.map(|roles| roles.controller);
            }
            EventKind::Scheduler(SchedulerEvent::PlayerEliminated { .. }) => return None,
            _ => {}
        }
    }
    state.object(object).ok().filter(|card| card.zone == Zone::Battlefield).map(|card| card.controller)
}

pub(super) fn validate_target_announcements(state: &State) -> Result<(), EventError> {
    use crate::game::wire::Target;
    use std::collections::{BTreeMap, BTreeSet};

    let journal = super::journal(state);
    let mut placements = BTreeMap::new();
    let mut committed = BTreeMap::new();
    for row in journal {
        match row.kind {
            EventKind::Scheduler(SchedulerEvent::SpellPlaced { stack, actor, source }) => {
                let arrival = row.cause.filter(|&cause| {
                    cast_arrival_matches(event_kind(state, cause), source)
                        && super::event_time(state, cause) == super::event_time(state, row.id)
                });
                if !crate::game::actions::uses_native_prepayment_placement(state)
                    || arrival.is_none()
                    || placements.insert(stack, (row.id, actor, source)).is_some()
                {
                    return Err(EventError::Invalid("saved prepayment placement differs from its actual spell arrival"));
                }
            }
            EventKind::Scheduler(SchedulerEvent::StackAdded { stack, controller, .. }) => {
                if committed.insert(stack, (row.id, controller, row.cause)).is_some() {
                    return Err(EventError::Invalid("duplicate saved stack placement"));
                }
            }
            _ => {}
        }
    }
    let mut announced = BTreeMap::new();
    for row in journal {
        if let EventKind::TargetsAnnounced { stack, .. } = row.kind {
            if !placements.contains_key(&stack) || announced.insert(stack, row).is_some() {
                return Err(EventError::Invalid("saved target announcement lacks one prepayment placement"));
            }
        }
    }
    for (stack, (placed, actor, source)) in placements {
        let Some((final_id, controller, cause)) = committed.get(&stack) else {
            return Err(EventError::Invalid("prepayment placement lacks its committed cast"));
        };
        let action = cause.and_then(|event| super::event_at(state, event));
        let Some(super::Event { id: cast, kind: EventKind::SpellCast { seat, source: cast_source, ability, targets, .. }, .. }) = action else {
            return Err(EventError::Invalid("prepayment placement lacks its exact cast event"));
        };
        let time = super::event_time(state, placed);
        if (*seat, *controller, *cast_source) != (actor, actor, source)
            || placed >= *cast || *cast >= *final_id || time.is_none()
            || super::event_time(state, *cast) != time || super::event_time(state, *final_id) != time
        {
            return Err(EventError::Invalid("saved cast changed its prepayment placement"));
        }
        let required = !targets.is_empty() && state.rules_profile().action_modes().target_announcements()
            == crate::game::actions::AnnouncementTiming::BeforePayment;
        let receipt = announced.get(&stack);
        if receipt.is_some() != required {
            return Err(EventError::Invalid("cast target announcement differs from its active timing rule"));
        }
        let Some(row) = receipt else { continue };
        let EventKind::TargetsAnnounced {
            actor: announcer, source: announcement_source, ability: announcement_ability,
            targets: announced_targets, permanents, ..
        } = &row.kind else { unreachable!() };
        let mut members = BTreeSet::new();
        if (*announcer, *announcement_source, announcement_ability, announced_targets)
            != (actor, source, ability, targets)
            || row.cause != Some(placed) || row.id <= placed || row.id >= *cast
            || super::event_time(state, row.id) != time
            || !permanents.iter().all(|target| {
                members.insert(target.object) && state.recognized_incarnation(target.object)
                    && state.player(target.controller).is_ok()
                    && targets.contains(&Target::Object { object: target.object })
                    && later_target_controller(state, row.id, target.object)
                        .is_none_or(|actual| actual == target.controller)
            })
        {
            return Err(EventError::Invalid("saved target announcement differs from its actual action placement"));
        }
    }
    Ok(())
}

pub fn publish_action_event(
    state: &mut State,
    catalog: &Catalog,
    mut kind: EventKind,
) -> Result<EventId, EventError> {
    super::mana_production::validate_final_action_mana(state, &kind)?;
    if let EventKind::Cycled {
        seat,
        source,
        ability,
        discard_event,
    } = &kind
    {
        let paid = super::paid_departure(
            state,
            *source,
            *discard_event,
            *seat,
            ability,
            crate::game::artifacts::cost::CostSlotId::SOURCE,
            super::PaidDepartureKind::Discard,
        )?;
        let source_program = catalog
            .card(&paid.before.definition)
            .and_then(|card| card.abilities.iter().find(|program| program.id == *ability));
        if !matches!(source_program.map(|program| &program.kind),
            Some(AbilityKind::Activated { activation })
                if activation.access == crate::game::artifacts::ActivationAccess::CyclingHand)
        {
            return Err(EventError::Invalid(
                "cycle receipt did not pay the exact ordinary Cycling ability",
            ));
        }
        let parent = *discard_event;
        return emit_caused(state, parent, kind);
    }
    let cast = if let EventKind::SpellCast {
        source,
        seat,
        facts,
        ..
    } = &mut kind
    {
        if facts.is_some() {
            return Err(EventError::Invalid(
                "cast producer supplied untrusted occurrence facts",
            ));
        }
        let actual = current_characteristics(state, catalog, *source)
            .map_err(facts_error)?
            .ok_or(EventError::Invalid(
                "cast occurrence has no committed spell incarnation",
            ))?;
        if actual.zone != Zone::Stack || actual.controller != *seat {
            return Err(EventError::Invalid(
                "cast occurrence does not match the committed spell",
            ));
        }
        *facts = Some(actual.clone());
        Some(actual)
    } else {
        None
    };
    let event = emit(state, kind)?;
    if let Some(facts) = cast.as_ref() {
        crate::game::effects::spell_names::record_cast(state, catalog, event)
            .map_err(EventError::Dependency)?;
        discover(state, catalog, event, Occurrence::Cast(facts))?;
    }
    Ok(event)
}

pub(super) fn capture_entry(
    state: &State,
    catalog: &Catalog,
    reference: ObjectRef,
) -> Result<Option<CharacteristicFacts>, EventError> {
    Ok(current_characteristics(state, catalog, reference)
        .map_err(facts_error)?
        .filter(|facts| facts.zone == Zone::Battlefield))
}

struct ZoneObserver {
    source: Observer,
    card: String,
    ability: String,
    subscription: super::Subscription,
    old_entry_wire: bool,
    source_damage: Option<DamageSource>,
}

fn zone_observers(
    state: &State,
    catalog: &Catalog,
    window: ObservationWindow,
) -> Result<Vec<ZoneObserver>, EventError> {
    let mut observers = Vec::new();
    let read = crate::game::layers::CharacteristicRead::new(state, catalog);
    for card in state.battlefield() {
        if !state.player(card.controller)?.in_game {
            continue;
        }
        let Some((definition, programs)) = active_programs(&read, catalog, card)? else { continue };
        for ability in programs {
            let AbilityKind::Triggered { event } = &ability.kind else {
                continue;
            };
            let legacy = normalize_shipped_entry(event);
            for subscription in
                event
                    .subscriptions()
                    .iter()
                    .chain(legacy.iter())
                    .filter(|subscription| {
                        (matches!(
                            subscription.timing,
                            super::Timing::Zone { .. } | super::Timing::KickedEntry
                        ) || (catalog.schema_version() >= 6
                            && matches!(
                                subscription.timing,
                                super::Timing::Sacrificed { .. }
                                    | super::Timing::LeaveGraveyard { .. }
                            )))
                            && subscription.window() == window
                    })
            {
                let source = card.reference();
                if !subscription.intervening.as_ref().is_some_and(super::InterveningCondition::needs_entry_member)
                    && !condition_holds(state, catalog, subscription, card.controller, Some(source))?
                {
                    continue;
                }
                observers.push(ZoneObserver {
                    source: Observer {
                        source,
                        owner: card.owner,
                        controller: card.controller,
                        zone: card.zone,
                    },
                    card: definition.id.clone(),
                    ability: ability.id.clone(),
                    subscription: subscription.clone(),
                    old_entry_wire: legacy.is_some(),
                    source_damage: damage_source_for_object(state, catalog, source)?,
                });
            }
        }
    }
    Ok(observers)
}

pub(super) struct ZoneBeforeWindow {
    observers: Vec<ZoneObserver>,
    facts: std::collections::BTreeMap<ObjectRef, CharacteristicFacts>,
    equipped: std::collections::BTreeMap<ObjectRef, bool>,
}

impl ZoneBeforeWindow {
    pub(super) fn facts(&mut self, subject: ObjectRef) -> Option<CharacteristicFacts> {
        self.facts.remove(&subject)
    }

    pub(super) fn equipped(&self, subject: ObjectRef) -> Option<bool> {
        self.equipped.get(&subject).copied()
    }
}

pub(super) fn capture_zone_before(
    state: &State,
    catalog: &Catalog,
    departures: &[ZoneDeparture],
) -> Result<ZoneBeforeWindow, EventError> {
    let prior: Vec<_> = departures
        .iter()
        .filter(|departure| {
            departure.origin == Zone::Battlefield || departure.origin == Zone::Graveyard
        })
        .collect();
    let has_battlefield = prior
        .iter()
        .any(|departure| departure.origin == Zone::Battlefield);
    let has_graveyard = prior
        .iter()
        .any(|departure| departure.origin == Zone::Graveyard);
    let observers = if prior.is_empty() {
        Vec::new()
    } else {
        zone_observers(state, catalog, ObservationWindow::BeforeDeparture)?
            .into_iter()
            .filter(|observer| match observer.subscription.timing {
                super::Timing::LeaveGraveyard { .. } => has_graveyard,
                super::Timing::Zone { .. }
                | super::Timing::KickedEntry
                | super::Timing::Sacrificed { .. } => has_battlefield,
                _ => false,
            })
            .collect()
    };
    let has_graveyard_observers = observers.iter().any(|observer| {
        matches!(
            observer.subscription.timing,
            super::Timing::LeaveGraveyard { .. }
        )
    });
    let has_battlefield_observers = observers.iter().any(|observer| {
        !matches!(
            observer.subscription.timing,
            super::Timing::LeaveGraveyard { .. }
        )
    });
    let check_equipped = observers.iter().any(|observer| {
        matches!(
            observer.subscription.timing,
            super::Timing::Zone {
                equipped: Some(_),
                ..
            }
        )
    });
    let mut facts = std::collections::BTreeMap::new();
    let mut equipped = std::collections::BTreeMap::new();
    for departure in prior {
        let needs_facts = match departure.origin {
            Zone::Battlefield => {
                has_battlefield_observers
                    || (super::has_event_time(state)
                        && super::entry_observers::needs_departure_names(
                            state,
                            catalog,
                            departure.object,
                        ))
            }
            Zone::Graveyard => has_graveyard_observers,
            _ => false,
        };
        if needs_facts
            && let Some(subject) =
                current_characteristics(state, catalog, departure.object).map_err(facts_error)?
        {
            facts.insert(departure.object, subject);
        }
        if check_equipped && departure.origin == Zone::Battlefield {
            let has_equipment =
                !attached_equipment_observers(state, catalog, departure.object)?.is_empty();
            equipped.insert(departure.object, has_equipment);
        }
    }
    Ok(ZoneBeforeWindow { observers, facts, equipped })
}

fn event_active_player(state: &State, event: EventId) -> Option<SeatId> {
    if super::has_event_time(state) {
        super::event_time(state, event).and_then(|stamp| stamp.active_player)
    } else {
        (turn(state).number != 0).then_some(active_player(state))
    }
}

fn matches_sacrificed_details(
    subscription: &super::Subscription,
    observer: Observer,
    prior: ObjectRef,
    details: &super::ZoneDetails,
    active: Option<SeatId>,
) -> Option<ObjectRef> {
    let super::Timing::Sacrificed {
        subject,
        predicate,
        previous_controller,
        token,
        during_own_turn,
    } = &subscription.timing
    else {
        return None;
    };
    if subscription.source.zone() != observer.zone
        || subscription.cardinality != super::Cardinality::EachMember
        || *subject == super::SubjectRelation::OwnedCommander
        || !details.sacrificed
    {
        return None;
    }
    let before = details.before.as_ref()?;
    if before.reference != prior
        || before.zone != Zone::Battlefield
        || token.is_some_and(|expected| expected != details.token)
        || !previous_controller.matches(observer.controller, before.controller)
        || (*during_own_turn && active != Some(observer.controller))
    {
        return None;
    }
    let relative = MatchContext {
        controller: observer.controller,
        source: Some(observer.source),
    };
    (subject.matches(observer.source, before.reference) && matches(before, predicate, relative))
        .then_some(before.reference)
}

fn matches_sacrificed_member(
    state: &State,
    subscription: &super::Subscription,
    observer: Observer,
    event: EventId,
) -> Option<super::BoundMember> {
    let EventKind::ZoneChanged {
        from: Some(prior),
        origin: Zone::Battlefield,
        details: Some(details),
        ..
    } = event_kind(state, event)?
    else {
        return None;
    };
    let subject = matches_sacrificed_details(
        subscription,
        observer,
        *prior,
        details,
        event_active_player(state, event),
    )?;
    Some(super::BoundMember { event, subject })
}

fn matches_leave_graveyard_details(
    subscription: &super::Subscription,
    observer: Observer,
    prior: ObjectRef,
    destination: Zone,
    details: &super::ZoneDetails,
    card_owner: SeatId,
    active: Option<SeatId>,
) -> Option<ObjectRef> {
    let super::Timing::LeaveGraveyard {
        owner,
        predicate,
        active_player_only,
    } = &subscription.timing
    else {
        return None;
    };
    if subscription.source.zone() != observer.zone
        || !matches!(
            subscription.cardinality,
            super::Cardinality::EachMember | super::Cardinality::OneOrMore
        )
        || destination == Zone::Graveyard
    {
        return None;
    }
    let before = details.before.as_ref()?;
    if before.reference != prior
        || before.zone != Zone::Graveyard
        || !owner.matches(observer.controller, card_owner)
        || (*active_player_only && active != Some(observer.controller))
    {
        return None;
    }
    let relative = MatchContext {
        controller: observer.controller,
        source: Some(observer.source),
    };
    matches(before, predicate, relative).then_some(before.reference)
}

fn matches_leave_graveyard_member(
    state: &State,
    subscription: &super::Subscription,
    observer: Observer,
    event: EventId,
) -> Option<super::BoundMember> {
    let EventKind::ZoneChanged {
        from: Some(prior),
        origin: Zone::Graveyard,
        destination,
        details: Some(details),
        ..
    } = event_kind(state, event)?
    else {
        return None;
    };
    let card_owner = details
        .participants
        .map(|participants| participants.owner)
        .or_else(|| state.retained_object_owner(prior.id))?;
    let subject = matches_leave_graveyard_details(
        subscription,
        observer,
        *prior,
        *destination,
        details,
        card_owner,
        event_active_player(state, event),
    )?;
    Some(super::BoundMember { event, subject })
}

fn match_zone_subscription_batch(
    state: &State,
    subscription: &super::Subscription,
    observer: Observer,
    window: ObservationWindow,
    events: &[EventId],
    members: &[ZoneMember<'_>],
) -> Result<Vec<SubscriptionContext>, EventError> {
    match &subscription.timing {
        super::Timing::Sacrificed { .. } => {
            if window != ObservationWindow::BeforeDeparture {
                return Ok(Vec::new());
            }
            let mut contexts = Vec::new();
            let mut seen = std::collections::BTreeSet::new();
            for &event in events {
                if event.0 == 0 || !seen.insert(event) {
                    return Err(EventError::Invalid(
                        "zone subscription has a missing or repeated committed member",
                    ));
                }
                if let Some(member) =
                    matches_sacrificed_member(state, subscription, observer, event)
                {
                    contexts.push(SubscriptionContext::Zone {
                        members: vec![member],
                    });
                }
            }
            Ok(contexts)
        }
        super::Timing::LeaveGraveyard { .. } => {
            if window != ObservationWindow::BeforeDeparture {
                return Ok(Vec::new());
            }
            let mut matched = Vec::new();
            let mut seen = std::collections::BTreeSet::new();
            for &event in events {
                if event.0 == 0 || !seen.insert(event) {
                    return Err(EventError::Invalid(
                        "zone subscription has a missing or repeated committed member",
                    ));
                }
                if let Some(member) =
                    matches_leave_graveyard_member(state, subscription, observer, event)
                {
                    matched.push(member);
                }
            }
            Ok(match subscription.cardinality {
                super::Cardinality::EachMember => matched
                    .into_iter()
                    .map(|member| SubscriptionContext::Zone {
                        members: vec![member],
                    })
                    .collect(),
                super::Cardinality::OneOrMore if !matched.is_empty() => {
                    vec![SubscriptionContext::Zone { members: matched }]
                }
                super::Cardinality::OneOrMore => Vec::new(),
            })
        }
        _ => match_zone_batch(subscription, observer, window, members),
    }
}

fn zone_member_at(state: &State, event: EventId) -> Option<ZoneMember<'_>> {
    let EventKind::ZoneChanged {
        origin,
        destination,
        entry,
        details,
        from,
        ..
    } = event_kind(state, event)?
    else {
        return None;
    };
    let details = details.as_ref();
    Some(ZoneMember {
        event,
        origin: *origin,
        destination: *destination,
        before: details.and_then(|bits| bits.before.as_ref()),
        arrival: entry.as_ref(),
        token: details.is_some_and(|bits| bits.token),
        mana_value: details.and_then(|bits| bits.mana_value),
        commander_owner: details
            .and_then(|bits| bits.commander.map(|commander| commander.owner)),
        kicked_entry: *origin == Zone::Stack
            && details
                .and_then(|bits| bits.kicked_entry)
                .is_some_and(|cast| {
                    matches!(
                        event_kind(state, cast),
                        Some(EventKind::SpellCast {
                            source,
                            kicker_paid: true,
                            ..
                        }) if *from == Some(*source)
                    )
                }),
        equipped: details.and_then(|bits| bits.equipped),
        active_player: event_active_player(state, event),
        participants: details.and_then(|bits| bits.participants),
        sacrificed: details.is_some_and(|bits| bits.sacrificed),
    })
}

pub(super) fn publish_zone_subscriptions(
    state: &mut State,
    catalog: &Catalog,
    before: ZoneBeforeWindow,
    events: &[EventId],
) -> Result<(), EventError> {
    if events.is_empty() {
        return Ok(());
    }
    let after = if events.iter().any(|&event| {
        zone_member_at(state, event).is_some_and(|member| member.destination == Zone::Battlefield)
    }) {
        zone_observers(state, catalog, ObservationWindow::AfterCommit)?
    } else {
        Vec::new()
    };
    publish_zone_windows(state, before, after, events, |state, observer, members| {
        if observer.subscription.intervening == Some(super::InterveningCondition::EntrantNameAbsent) {
            let [member] = members else {
                return Err(EventError::Invalid("entry name check requires one exact arrival"));
            };
            return super::entry_observers::entrant_name_absent(
                state, catalog, observer.source.controller, member.subject, member.event, false,
            );
        }
        let Some(other) = observer.subscription.intervening.as_ref()
            .and_then(super::InterveningCondition::soulbond_other_entry)
        else {
            return Ok(true);
        };
        let [member] = members else {
            return Err(EventError::Invalid("soulbond requires a single actual entry occurrence"));
        };
        soulbond_available(state, catalog, observer.source.source, observer.source.controller,
            other.then_some(member.subject))
    })?;
    let discards = events
        .iter()
        .copied()
        .filter_map(|event| {
            let Some(EventKind::ZoneChanged {
                origin: Zone::Hand,
                destination: Zone::Graveyard,
                to,
                ..
            }) = event_kind_at(state, event)
            else {
                return None;
            };
            let owner = super::event_context::hand_change_owner(state, event)
                .or_else(|| (*to).and_then(|obj| state.object(obj).ok().map(|card| card.owner)))?;
            Some((event, owner))
        })
        .collect::<Vec<_>>();
    for (event, owner) in discards {
        publish_timing_subscribers(
            state,
            catalog,
            event,
            &[Zone::Battlefield],
            |subscription, observer| {
                Ok(matches_discard(subscription, observer, owner)
                    .then_some(TriggerContext::Discard { event }))
            },
        )?;
        publish_card_discarded_legacy(state, catalog, event)?;
    }
    Ok(())
}

fn discard_member_facts(
    state: &State,
    catalog: &Catalog,
    event: EventId,
) -> Result<Option<(SeatId, Option<CharacteristicFacts>)>, EventError> {
    let Some(EventKind::ZoneChanged {
        origin: Zone::Hand,
        destination: Zone::Graveyard,
        to,
        details,
        ..
    }) = event_kind_at(state, event)
    else {
        return Ok(None);
    };
    let Some(owner) = super::event_context::hand_change_owner(state, event)
        .or_else(|| (*to).and_then(|obj| state.object(obj).ok().map(|card| card.owner)))
    else {
        return Ok(None);
    };
    let facts = match (*to)
        .map(|obj| current_or_departed_facts(state, catalog, obj))
        .transpose()?
        .flatten()
    {
        Some(facts) => Some(facts),
        None => details.as_ref().and_then(|bits| bits.before.clone()),
    };
    Ok(Some((owner, facts)))
}

fn publish_card_discarded_legacy(
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
) -> Result<(), EventError> {
    let Some((owner, discarded_facts)) = discard_member_facts(state, catalog, event)? else {
        return Ok(());
    };
    let mut pending = Vec::new();
    {
        let read = crate::game::layers::CharacteristicRead::new(state, catalog);
        for seat in state.live_seats() {
            for &id in state.objects_in(seat, Zone::Battlefield) {
                let card = state
                    .card(id)
                    .ok_or(EventError::Invalid("discard trigger roster is stale"))?;
                let Some((definition, programs)) = active_programs(&read, catalog, card)? else {
                    continue;
                };
                let reference = card.reference();
                let relative = MatchContext {
                    controller: card.controller,
                    source: Some(reference),
                };
                let mut matched = Vec::new();
                for ability in programs {
                    let AbilityKind::Triggered {
                        event: TriggerEvent::CardDiscarded { player, predicate },
                    } = &ability.kind
                    else {
                        continue;
                    };
                    if player.matches(card.controller, owner)
                        && predicate.as_ref().is_none_or(|pred| {
                            discarded_facts
                                .as_ref()
                                .is_some_and(|facts| matches(facts, pred, relative))
                        })
                    {
                        matched.push(ability);
                    }
                }
                if matched.is_empty() {
                    continue;
                }
                let source_damage = damage_source_for_object(state, catalog, reference)?;
                for ability in matched {
                    pending.push((
                        TriggerSpec {
                            source: Some(reference),
                            controller: card.controller,
                            card: definition.id.clone(),
                            ability: ability.id.clone(),
                        },
                        TriggerContext::Discard { event },
                        source_damage,
                    ));
                }
            }
        }
        if catalog.schema_version() >= 6
            && let Some(EventKind::ZoneChanged {
                origin: Zone::Hand,
                destination: Zone::Graveyard,
                to: Some(discarded),
                ..
            }) = event_kind_at(state, event)
            && let Ok(card) = state.object(*discarded)
            && card.zone == Zone::Graveyard
            && !card.face_down
            && !card.phased_out
            && state.player(card.owner)?.in_game
            && let Some(definition) = catalog.card(&card.definition)
        {
            let mut self_matched = Vec::new();
            for ability in &definition.abilities {
                if matches!(
                    ability.kind,
                    AbilityKind::Triggered {
                        event: TriggerEvent::SelfCardDiscarded
                    }
                ) {
                    self_matched.push(ability);
                }
            }
            if !self_matched.is_empty() {
                let source_damage = damage_source_for_object(state, catalog, *discarded)?;
                for ability in self_matched {
                    pending.push((
                        TriggerSpec {
                            source: Some(*discarded),
                            controller: card.owner,
                            card: definition.id.clone(),
                            ability: ability.id.clone(),
                        },
                        TriggerContext::Discard { event },
                        source_damage,
                    ));
                }
            }
        }
    }
    enqueue_discoveries(state, event, pending)
}

pub(super) fn publish_prior_zone_subscriptions(
    state: &mut State,
    before: ZoneBeforeWindow,
    events: &[EventId],
) -> Result<(), EventError> {
    publish_zone_windows(state, before, Vec::new(), events, |_, _, _| Ok(true))
}

fn publish_zone_windows(
    state: &mut State,
    before: ZoneBeforeWindow,
    after: Vec<ZoneObserver>,
    events: &[EventId],
    mut admit: impl FnMut(&State, &ZoneObserver, &[super::BoundMember]) -> Result<bool, EventError>,
) -> Result<(), EventError> {
    let pending = {
        let members = events
            .iter()
            .map(|&event| {
                let mut member = zone_member_at(state, event).ok_or(EventError::Invalid(
                    "zone cohort has an absent actual member",
                ))?;
                if member.equipped.is_none()
                    && let Some(EventKind::ZoneChanged {
                        from: Some(prior),
                        origin: Zone::Battlefield,
                        ..
                    }) = event_kind(state, event)
                {
                    member.equipped = before.equipped(*prior);
                }
                Ok(member)
            })
            .collect::<Result<Vec<_>, EventError>>()?;
        let mut pending = Vec::new();
        for observer in before.observers.into_iter().chain(after) {
            let contexts = match_zone_subscription_batch(
                state,
                &observer.subscription,
                observer.source,
                observer.subscription.window(),
                events,
                &members,
            )?;
            for context in contexts {
                let SubscriptionContext::Zone { members } = context else {
                    return Err(EventError::Invalid(
                        "zone matcher produced another occurrence kind",
                    ));
                };
                if !admit(state, &observer, &members)? {
                    continue;
                }
                pending.push((
                    observer.source,
                    observer.card.clone(),
                    observer.ability.clone(),
                    observer.subscription.limit,
                    observer.source_damage,
                    observer.old_entry_wire,
                    members,
                ));
            }
        }
        pending
    };
    for (source, card, ability, limit, damage, old_wire, members) in pending {
        if !state.player(source.controller)?.in_game {
            continue;
        }
        if !claim_observer_limit(state, limit, source, &ability)? {
            continue;
        }
        let first = *members
            .first()
            .ok_or(EventError::Invalid("empty matching zone occurrence"))?;
        let (cause, context) = if old_wire {
            (
                first.event,
                TriggerContext::Entry {
                    permanent: first.subject,
                },
            )
        } else {
            let cause = if members.len() > 1 {
                emit_caused(state, first.event, EventKind::ZoneCohort { members })?
            } else {
                first.event
            };
            (
                cause,
                TriggerContext::SubscribedZone {
                    subject: first.subject,
                    event: cause,
                },
            )
        };
        enqueue_discovery(
            state,
            cause,
            TriggerSpec {
                source: Some(source.source),
                controller: source.controller,
                card,
                ability,
            },
            context,
            damage,
        )?;
    }
    Ok(())
}

fn matches_zone_receipt(
    state: &State,
    event: EventId,
    subject: ObjectRef,
    subscription: &super::Subscription,
    observer: Observer,
) -> Result<bool, EventError> {
    let mut members = Vec::new();
    let claimed = match event_kind(state, event) {
        Some(EventKind::ZoneCohort { members: ids }) => {
            for claim in ids {
                members.push(
                    zone_member_at(state, claim.event)
                        .ok_or(EventError::Invalid("zone cohort lost an actual member"))?,
                );
            }
            ids.clone()
        }
        Some(EventKind::ZoneChanged { .. }) => {
            let Some(row) = zone_member_at(state, event) else {
                return Ok(false);
            };
            members.push(row);
            vec![super::BoundMember { event, subject }]
        }
        _ => return Ok(false),
    };
    let event_ids: Vec<EventId> = claimed.iter().map(|claim| claim.event).collect();
    let expected = match_zone_subscription_batch(
        state,
        subscription,
        observer,
        subscription.window(),
        &event_ids,
        &members,
    )?;
    Ok(claimed
        .first()
        .is_some_and(|first| first.subject == subject)
        && expected == vec![SubscriptionContext::Zone { members: claimed }])
}
pub fn publish_attack_declaration(
    state: &mut State,
    catalog: &Catalog,
    mut declaration: AttackDeclaration,
    attackers: Vec<AttackAssignment>,
) -> Result<EventId, EventError> {
    if declaration.members.len() > u32::MAX as usize
        || declaration.members.len() != attackers.len()
        || declaration
            .members
            .iter()
            .zip(&attackers)
            .any(|(member, attack)| {
                member.facts.reference != attack.attacker
                    || member.facts.controller != declaration.active
                    || member.recipient != attack.recipient()
            })
    {
        return Err(EventError::Invalid(
            "attack facts do not match the committed declaration",
        ));
    }
    for member in &mut declaration.members {
        if !member.equipment.is_empty() {
            return Err(EventError::Invalid(
                "attack producer supplied untrusted equipment facts",
            ));
        }
        member.equipment = attached_equipment_observers(state, catalog, member.facts.reference)?;
    }
    let event = emit(
        state,
        EventKind::Combat(CombatEvent::AttackersDeclared {
            player: declaration.active,
            attackers,
            declaration: Some(declaration.clone()),
        }),
    )?;
    let attacker_count = declaration.members.len();
    for (index, member) in declaration.members.iter().enumerate() {
        discover(
            state,
            catalog,
            event,
            Occurrence::Attack(member, index as u32, attacker_count),
        )?;
    }
    Ok(event)
}

pub fn publish_blocking_pairs(
    state: &mut State,
    catalog: &Catalog,
    declaration: EventId,
    mut pairs: Vec<DeclaredBlockPair>,
) -> Result<EventId, EventError> {
    use crate::game::combat::rule_modes::BlockCounterpartFacts;

    if state.rules_profile().combat_modes().block_counterparts != BlockCounterpartFacts::Sealed
        || !matches!(event_kind(state, declaration), Some(EventKind::Combat(CombatEvent::AttackersDeclared { .. })))
    {
        return Err(EventError::Invalid("blocking pairs require an admitted attack declaration"));
    }
    let expected = combat::finalized_block_pairs(state, declaration).map_err(EventError::Dependency)?;
    if expected.len() != pairs.len()
        || expected.iter().zip(&pairs).any(|(expected, actual)| {
            expected.attacker != actual.attacker || expected.blocker != actual.blocker
        })
    {
        return Err(EventError::Invalid("blocking pairs differ from the finalized cohort"));
    }
    let read = crate::game::layers::CharacteristicRead::new(state, catalog);
    for pair in &mut pairs {
        let attacker = read.current(pair.attacker).map_err(EventError::Dependency)?;
        let blocker = read.current(pair.blocker).map_err(EventError::Dependency)?;
        if attacker.is_none() || blocker.is_none()
            || attacker != pair.attacker_facts || blocker != pair.blocker_facts
            || !pair.equipment.is_empty()
        {
            return Err(EventError::Invalid("blocking pair counterpart facts are not current"));
        }
        pair.equipment = attached_equipment_observers(state, catalog, pair.attacker)?;
        pair.equipment.extend(attached_equipment_observers(state, catalog, pair.blocker)?);
    }
    let event = emit_caused(state, declaration, EventKind::Combat(CombatEvent::BlockingPairs { declaration, pairs }))?;
    if super::has_event_time(state) {
        super::combat_observers::publish_blocks(state, catalog, event)?;
        publish_block_subject_observers(state, catalog, event)?;
    }
    Ok(event)
}

/// Dispatch `Timing::Block` (deduped per `(ObjectRef, AbilityId)` so Bushido/Rampage
/// fire at most once per combat per creature) and `Timing::BlockPair` (per `(attacker, blocker)`
/// edge) in a committed `BlockingPairs` event (CR 509.3b).
fn publish_block_subject_observers(
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
) -> Result<(), EventError> {
    if catalog.schema_version() < 5 {
        return Ok(());
    }
    let is_v6 = catalog.schema_version() >= 6;
    let mut pending = Vec::new();
    {
        let Some(EventKind::Combat(CombatEvent::BlockingPairs { pairs, .. })) =
            event_kind(state, event)
        else {
            return Err(EventError::Invalid(
                "block observers need an actual block-pair event",
            ));
        };
        let mut seen = std::collections::BTreeSet::<(ObjectRef, AbilityId)>::new();
        let read = crate::game::layers::CharacteristicRead::new(state, catalog);
        if !is_v6 {
            for (index, row) in pairs.iter().enumerate() {
                let pair = u32::try_from(index)
                    .map_err(|_| EventError::Invalid("too many blocking pairs"))?;
                let Ok(card) = state.object(row.blocker) else {
                    continue;
                };
                if card.zone != Zone::Battlefield || !state.player(card.controller)?.in_game {
                    continue;
                }
                let Some((definition, programs)) = active_programs(&read, catalog, card)? else {
                    continue;
                };
                let observer = Observer {
                    source: row.blocker,
                    owner: card.owner,
                    controller: card.controller,
                    zone: Zone::Battlefield,
                };
                for ability in programs {
                    let AbilityKind::Triggered {
                        event: trigger_event,
                    } = &ability.kind
                    else {
                        continue;
                    };
                    let Some(sub) = trigger_event.subscriptions().iter().find(|sub| {
                        matches!(
                            sub.timing,
                            super::Timing::Block {
                                subject: BlockSubject::Source
                            }
                        )
                    }) else {
                        continue;
                    };
                    if !condition_holds(state, catalog, sub, card.controller, Some(row.blocker))? {
                        continue;
                    }
                    if !seen.insert((row.blocker, ability.id.clone())) {
                        continue;
                    }
                    pending.push((
                        TriggerSpec {
                            source: Some(row.blocker),
                            controller: card.controller,
                            card: definition.id.clone(),
                            ability: ability.id.clone(),
                        },
                        TriggerContext::BlockPair { event, pair },
                        damage_source_for_object(state, catalog, row.blocker)?,
                        observer,
                        sub.limit,
                    ));
                }
            }
        } else {
            let mut observers = Vec::new();
            for seat in state.live_seats() {
                for &id in state.objects_in(seat, Zone::Battlefield) {
                    let card = state
                        .card(id)
                        .ok_or(EventError::Invalid("block trigger roster is stale"))?;
                    let Some((definition, programs)) = active_programs(&read, catalog, card)?
                    else {
                        continue;
                    };
                    let has_block_sub = programs.iter().any(|ability| {
                        matches!(
                            &ability.kind,
                            AbilityKind::Triggered { event: trigger_event }
                                if trigger_event.subscriptions().iter().any(|sub| matches!(
                                    sub.timing,
                                    super::Timing::Block { .. } | super::Timing::BlockPair { .. }
                                ))
                        )
                    });
                    if !has_block_sub {
                        continue;
                    }
                    let source = card.reference();
                    observers.push((
                        Observer {
                            source,
                            owner: card.owner,
                            controller: card.controller,
                            zone: Zone::Battlefield,
                        },
                        card.attached_to,
                        definition,
                        programs,
                    ));
                }
            }
            for (index, row) in pairs.iter().enumerate() {
                let pair = u32::try_from(index)
                    .map_err(|_| EventError::Invalid("too many blocking pairs"))?;
                for &(observer, attached_to, definition, programs) in &observers {
                    for ability in programs {
                        let AbilityKind::Triggered {
                            event: trigger_event,
                        } = &ability.kind
                        else {
                            continue;
                        };
                        for sub in trigger_event.subscriptions() {
                            match &sub.timing {
                                super::Timing::Block { subject } => {
                                    if !matches_block_subject_row(
                                        *subject,
                                        observer.source,
                                        observer.controller,
                                        attached_to,
                                        row,
                                    ) {
                                        continue;
                                    }
                                    if !condition_holds(
                                        state,
                                        catalog,
                                        sub,
                                        observer.controller,
                                        Some(observer.source),
                                    )? {
                                        continue;
                                    }
                                    if !seen.insert((observer.source, ability.id.clone())) {
                                        continue;
                                    }
                                    pending.push((
                                        TriggerSpec {
                                            source: Some(observer.source),
                                            controller: observer.controller,
                                            card: definition.id.clone(),
                                            ability: ability.id.clone(),
                                        },
                                        TriggerContext::BlockPair { event, pair },
                                        damage_source_for_object(state, catalog, observer.source)?,
                                        observer,
                                        sub.limit,
                                    ));
                                }
                                super::Timing::BlockPair { attacker } => {
                                    if row.blocker != observer.source
                                        || !matches_block_pair_attacker(
                                            attacker.as_ref(),
                                            row.attacker_facts.as_ref(),
                                            observer.controller,
                                            observer.source,
                                        )
                                    {
                                        continue;
                                    }
                                    if !condition_holds(
                                        state,
                                        catalog,
                                        sub,
                                        observer.controller,
                                        Some(observer.source),
                                    )? {
                                        continue;
                                    }
                                    pending.push((
                                        TriggerSpec {
                                            source: Some(observer.source),
                                            controller: observer.controller,
                                            card: definition.id.clone(),
                                            ability: ability.id.clone(),
                                        },
                                        TriggerContext::BlockPair { event, pair },
                                        damage_source_for_object(state, catalog, observer.source)?,
                                        observer,
                                        sub.limit,
                                    ));
                                }
                                _ => {}
                            }
                        }
                    }
                }
            }
        }
    }
    let mut admitted = Vec::with_capacity(pending.len());
    for (spec, context, source_damage, observer, limit) in pending {
        if claim_observer_limit(state, limit, observer, &spec.ability)? {
            admitted.push((spec, context, source_damage));
        }
    }
    enqueue_discoveries(state, event, admitted)
}

/// Dispatch step-scoped self combat hits to Slice 3C's `combat_observers::source_hits`.
#[allow(dead_code)]
pub(super) fn source_combat_hits(
    state: &State,
    committed_damage_event: EventId,
    source: ObjectRef,
    opponents_only: bool,
    include_object_targets: bool,
) -> Result<Vec<super::combat_observers::SourceCombatHit>, EventError> {
    super::combat_observers::source_hits(
        state,
        committed_damage_event,
        source,
        opponents_only,
        include_object_targets,
    )
}

/// Dispatch total step-scoped combat damage dealt by `source` to `recipient` via Slice 3C.
#[allow(dead_code)]
pub(super) fn source_combat_player_damage(
    state: &State,
    committed_damage_event: EventId,
    source: ObjectRef,
    recipient: SeatId,
) -> Result<u32, EventError> {
    super::combat_observers::source_player_hit_amount(
        state,
        committed_damage_event,
        source,
        recipient,
    )
}

fn current_or_departed_facts(
    state: &State,
    catalog: &Catalog,
    reference: ObjectRef,
) -> Result<Option<CharacteristicFacts>, EventError> {
    if let Some(facts) = current_characteristics(state, catalog, reference).map_err(facts_error)? {
        return Ok(Some(facts));
    }
    Ok(state
        .events
        .departures
        .get(reference)
        .and_then(|receipt| receipt.effective())
        .cloned())
}

fn damage_target_types(
    state: &State,
    catalog: &Catalog,
    target: DamageTarget,
) -> Result<(bool, bool, bool), EventError> {
    use crate::game::artifacts::CardType;
    let DamageTarget::Object(reference) = target else {
        return Ok((false, false, false));
    };
    Ok(current_or_departed_facts(state, catalog, reference)?.map_or(
        (false, false, false),
        |facts| {
            (
                facts.has_type(CardType::Creature),
                facts.has_type(CardType::Planeswalker),
                facts.has_type(CardType::Battle),
            )
        },
    ))
}

pub(super) fn attached_equipment_observers(
    state: &State,
    catalog: &Catalog,
    wearer: ObjectRef,
) -> Result<Vec<crate::game::attachments::AttachedCombatObserver>, EventError> {
    if catalog.schema_version() < 5 {
        return Ok(Vec::new());
    }
    let Ok(card) = state.object(wearer) else {
        return Ok(Vec::new());
    };
    let read = crate::game::layers::CharacteristicRead::new(state, catalog);
    let mut equipment = Vec::new();
    for &source in &card.attachments {
        if let Some(observer) = crate::game::attachments::current_equipment_observer(&read, source)
            .map_err(EventError::Dependency)?
        {
            if observer.wearer != wearer {
                return Err(EventError::Invalid(
                    "committed combat equipment link is not reciprocal",
                ));
            }
            equipment.push(observer);
        }
    }
    Ok(equipment)
}

pub(super) fn discover_dealt(
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    target: DamageTarget,
    combat: bool,
) -> Result<(), EventError> {
    let (damage_source, affected, dealt, equipment) = match event_kind(state, event) {
        Some(EventKind::Damage {
            source,
            affected,
            dealt,
            equipment,
            ..
        }) => (source.object, *affected, *dealt, equipment.clone()),
        _ => {
            return Err(EventError::Invalid(
                "damage trigger lacks actual committed damage",
            ));
        }
    };
    // CR 120.8: 0 damage is not dealt damage.
    if dealt == 0 {
        return Ok(());
    }
    let recipient = match affected {
        Some(seat) => seat,
        None => match target {
            DamageTarget::Player(seat) => seat,
            DamageTarget::Object(reference) => state.object(reference)?.controller,
        },
    };
    let (target_is_creature, target_is_planeswalker, target_is_battle) =
        damage_target_types(state, catalog, target)?;
    discover(
        state,
        catalog,
        event,
        Occurrence::Damage {
            recipient,
            combat,
            target,
            damage_source,
            target_is_creature,
            target_is_planeswalker,
            target_is_battle,
            equipment: &equipment,
        },
    )
}

pub(super) fn discover_life(
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    seat: SeatId,
    direction: LifeDirection,
) -> Result<(), EventError> {
    let amount = match event_kind(state, event) {
        Some(EventKind::LifeGained {
            seat: actual,
            amount,
            ..
        }) if direction == LifeDirection::Gain && *actual == seat && *amount > 0 => *amount,
        Some(
            EventKind::LifeLost {
                seat: actual,
                amount,
                ..
            }
            | EventKind::EntryLifePaid {
                seat: actual,
                amount,
            }
            | EventKind::ActivationLifePaid {
                seat: actual,
                amount,
                ..
            },
        ) if direction == LifeDirection::Loss && *actual == seat && *amount > 0 => *amount,
        Some(EventKind::LifeChanged {
            seat: actual,
            delta,
        }) if direction == LifeDirection::Loss && *actual == seat && *delta < 0 => {
            delta.unsigned_abs()
        }
        _ => {
            return Err(EventError::Invalid(
                "life trigger lacks actual committed life change",
            ));
        }
    };
    discover(
        state,
        catalog,
        event,
        Occurrence::Life {
            seat,
            direction,
            amount,
        },
    )
}

#[allow(dead_code)]
pub(super) fn discover_counter_placed(
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    subject: ObjectRef,
    counter: &str,
    amount: u32,
) -> Result<(), EventError> {
    if amount == 0 {
        return Ok(());
    }
    match event_kind(state, event) {
        Some(EventKind::CounterPlaced {
            subject: actual,
            counter: actual_counter,
            amount: actual_amount,
        }) if *actual == subject
            && actual_counter.as_str() == counter
            && *actual_amount == amount => {}
        _ => {
            return Err(EventError::Invalid(
                "counter trigger lacks actual committed counter placement event",
            ));
        }
    }
    let Some(facts) = current_or_departed_facts(state, catalog, subject)? else {
        return Ok(());
    };
    let new_count = state
        .object(subject)?
        .counters
        .get(counter)
        .copied()
        .unwrap_or(0);
    let prev_count = new_count.saturating_sub(amount);
    discover(
        state,
        catalog,
        event,
        Occurrence::CounterPlaced {
            subject: &facts,
            counter,
            amount,
            counter_range: Some((prev_count, new_count)),
        },
    )
}

#[allow(dead_code)]
pub(super) fn discover_counter_removed(
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    subject: ObjectRef,
    counter: &str,
    amount: u32,
    before: u32,
    after: u32,
) -> Result<(), EventError> {
    if amount == 0 {
        return Ok(());
    }
    if before.checked_sub(amount) != Some(after) {
        return Err(EventError::Invalid(
            "counter removal trigger amounts do not match committed transition",
        ));
    }
    match event_kind(state, event) {
        Some(EventKind::CounterRemoved {
            subject: actual,
            counter: actual_counter,
            amount: actual_amount,
            ..
        }) if *actual == subject
            && actual_counter.as_str() == counter
            && *actual_amount == amount => {}
        _ => {
            return Err(EventError::Invalid(
                "counter trigger lacks actual committed counter removal event",
            ));
        }
    }
    let Some(facts) = current_or_departed_facts(state, catalog, subject)? else {
        return Ok(());
    };
    discover(
        state,
        catalog,
        event,
        Occurrence::CounterRemoved {
            subject: &facts,
            counter,
            amount,
            counter_range: Some((before, after)),
        },
    )
}

pub(crate) fn discover_attachment_changed(
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    attachment: ObjectRef,
    target_is_player: bool,
) -> Result<(), EventError> {
    let had_previous = match event_kind(state, event) {
        Some(EventKind::AttachmentChanged {
            source: actual,
            previous,
            ..
        }) if *actual == attachment && !target_is_player => previous.is_some(),
        Some(EventKind::PlayerAttachmentChanged {
            source: actual,
            previous,
            ..
        }) if *actual == attachment && target_is_player => previous.is_some(),
        _ => {
            return Err(EventError::Invalid(
                "attachment trigger lacks actual committed attachment event",
            ));
        }
    };
    let Some(facts) = current_or_departed_facts(state, catalog, attachment)? else {
        return Ok(());
    };
    discover(
        state,
        catalog,
        event,
        Occurrence::AttachmentChanged {
            attachment: &facts,
            target_is_player,
            had_previous,
        },
    )
}

fn event_kind(state: &State, event: EventId) -> Option<&EventKind> {
    event_kind_at(state, event)
}

fn attack_declaration(kind: &EventKind) -> Option<&AttackDeclaration> {
    if let EventKind::Combat(CombatEvent::AttackersDeclared { declaration, .. }) = kind {
        declaration.as_ref()
    } else {
        None
    }
}

fn declared_member(
    state: &State,
    event: EventId,
    member: u32,
    attacker: ObjectRef,
    recipient: AttackRecipient,
) -> bool {
    matches!(
        event_kind(state, event).and_then(attack_declaration),
        Some(declaration)
            if declaration.members.get(member as usize).is_some_and(|member|
                member.facts.reference == attacker && member.recipient == recipient)
    )
}

pub fn attack_recipient_for_trigger(
    state: &State,
    context: &TriggerContext,
) -> Result<Option<AttackRecipient>, EventError> {
    let TriggerContext::Attack {
        declaration,
        member,
        attacker,
        recipient,
    } = *context
    else {
        return Err(EventError::Invalid(
            "attack result lacks an occurrence binding",
        ));
    };
    if !declared_member(state, declaration, member, attacker, recipient) {
        return Err(EventError::Invalid(
            "attack result does not match the original declaration",
        ));
    }
    if state
        .object(attacker)
        .is_ok_and(|card| card.zone == Zone::Battlefield)
    {
        return combat::attack_recipient_for_declaration(state, declaration, attacker)
            .map_err(facts_error);
    }
    state
        .events
        .departures
        .attack(attacker, declaration)
        .map(|entry| entry.recipient)
        .ok_or(EventError::Invalid(
            "attack result has no saved departure relationship",
        ))
}

pub fn validate_trigger_receipt(
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
) -> Result<(), EventError> {
    if trigger.id.0 == 0 || trigger.id.0 > state.events.triggers.last_id() {
        return Err(EventError::Invalid(
            "trigger occurrence ID is not allocated",
        ));
    }
    let definition = catalog
        .card(&trigger.card)
        .ok_or(EventError::Invalid("trigger definition is absent"))?;
    let ability = definition
        .abilities
        .iter()
        .find(|ability| ability.id == trigger.ability)
        .ok_or(EventError::Invalid(
            "trigger ability does not belong to that card",
        ))?;
    if trigger.source_damage.is_some_and(|source| {
        source.object != trigger.source || source.controller != trigger.controller
    }) {
        return Err(EventError::Invalid("trigger source receipt diverged"));
    }
    let cause = trigger.cause;
    if !trigger.context.is_none() && !trigger.discovery.is_some_and(|id| {
        matches!(super::event_at(state, id),
            Some(Event { cause: Some(parent), kind: EventKind::TriggerDiscovered { occurrence }, .. })
                if *parent == cause && occurrence == trigger)
    }) {
        return Err(EventError::Invalid("trigger discovery receipt does not match this stack occurrence"));
    }
    let AbilityKind::Triggered { event } = &ability.kind else {
        return Err(EventError::Invalid(
            "receipt does not identify a triggered ability",
        ));
    };
    let bound = if let TriggerContext::Delayed { event } = trigger.context {
        super::triggers::valid_delayed_binding(state, trigger, event)
    } else if trigger.context.is_none() {
        trigger.discovery.is_none()
            && event == &TriggerEvent::SelfEnteredBattlefield
            && event_kind(state, cause).is_some()
    } else if let Some(source) = trigger.source.filter(|_| !event.subscriptions().is_empty()) {
        let mut bound = false;
        for subscription in event.subscriptions() {
            bound |= bound_timing_subscription(state, catalog, trigger, subscription, source)?;
        }
        bound
    } else {
        match trigger.context {
            TriggerContext::CounterPlaced { .. } => {
                validate_counter_placed_legacy(state, catalog, trigger, event)?
            }
            TriggerContext::CounterRemoved { .. } => {
                validate_counter_removed_legacy(state, catalog, trigger, event)?
            }
            TriggerContext::AttachmentChanged { .. } => {
                validate_attachment_changed_legacy(state, catalog, trigger, event)?
            }
            TriggerContext::Discard { .. } => {
                validate_card_discarded_legacy(state, catalog, trigger, event)?
            }
            TriggerContext::Damage { event: bound }
                if matches!(event, TriggerEvent::DamageDealtFiltered { .. }) =>
            {
                let TriggerEvent::DamageDealtFiltered { filter } = event else {
                    unreachable!();
                };
                match trigger.source {
                    Some(source) if bound == cause && catalog.schema_version() >= 6 => {
                        matches_damage_dealt_filtered(
                            state,
                            catalog,
                            cause,
                            filter,
                            source,
                            trigger.controller,
                        )?
                    }
                    _ => false,
                }
            }
            _ => match trigger.source {
                Some(source) => bound_occurrence(state, catalog, cause, trigger.context)?
                    .is_some_and(|occurrence| {
                        occurrence.matches(event, source, trigger.controller)
                    }),
                None => false,
            },
        }
    };
    if !bound {
        return Err(EventError::Invalid(
            "trigger context differs from its committed event",
        ));
    }
    Ok(())
}

fn validate_counter_placed_legacy(
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    event: &TriggerEvent,
) -> Result<bool, EventError> {
    let Some(source) = trigger.source else {
        return Ok(false);
    };
    let TriggerContext::CounterPlaced {
        event: bound,
        subject,
    } = trigger.context
    else {
        return Ok(false);
    };
    if bound != trigger.cause {
        return Ok(false);
    }
    let Some(EventKind::CounterPlaced {
        subject: actual,
        counter,
        amount,
    }) = event_kind_at(state, bound)
    else {
        return Ok(false);
    };
    if *actual != subject || *amount == 0 {
        return Ok(false);
    }
    if matches!(event, TriggerEvent::SagaChapter { .. }) && catalog.schema_version() < 6 {
        return Ok(false);
    }
    let Some(facts) = current_or_departed_facts(state, catalog, subject)? else {
        return Ok(false);
    };
    Ok(Occurrence::CounterPlaced {
        subject: &facts,
        counter,
        amount: *amount,
        counter_range: None,
    }
    .matches_legacy(event, source, trigger.controller))
}

fn validate_counter_removed_legacy(
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    event: &TriggerEvent,
) -> Result<bool, EventError> {
    let Some(source) = trigger.source else {
        return Ok(false);
    };
    let TriggerContext::CounterRemoved {
        event: bound,
        subject,
    } = trigger.context
    else {
        return Ok(false);
    };
    if bound != trigger.cause {
        return Ok(false);
    }
    let Some(EventKind::CounterRemoved {
        subject: actual,
        counter,
        amount,
        ..
    }) = event_kind_at(state, bound)
    else {
        return Ok(false);
    };
    if *actual != subject || *amount == 0 {
        return Ok(false);
    }
    if catalog.schema_version() < 6 {
        return Ok(false);
    }
    let Some(facts) = current_or_departed_facts(state, catalog, subject)? else {
        return Ok(false);
    };
    Ok(Occurrence::CounterRemoved {
        subject: &facts,
        counter,
        amount: *amount,
        counter_range: None,
    }
    .matches_legacy(event, source, trigger.controller))
}

fn matches_damage_predicate(
    facts: &CharacteristicFacts,
    predicate: &crate::game::artifacts::ObjectPredicate,
    relative: MatchContext,
) -> bool {
    if predicate.zones.is_empty() {
        let mut with_zone = predicate.clone();
        with_zone.zones.push(Zone::Battlefield);
        matches(facts, &with_zone, relative)
    } else {
        matches(facts, predicate, relative)
    }
}

fn matches_damage_dealt_filtered(
    state: &State,
    catalog: &Catalog,
    event: EventId,
    filter: &crate::game::artifacts::DamageDealtFilter,
    trigger_source: ObjectRef,
    trigger_controller: SeatId,
) -> Result<bool, EventError> {
    let Some(EventKind::Damage {
        source,
        target,
        dealt,
        combat,
        equipment,
        ..
    }) = event_kind_at(state, event)
    else {
        return Ok(false);
    };
    if *dealt == 0 {
        return Ok(false);
    }
    let relative = MatchContext {
        controller: trigger_controller,
        source: Some(trigger_source),
    };
    let damage_source_attached_to_trigger_source = source.object.is_some_and(|dmg_src| {
        equipment.iter().any(|link| {
            link.equipment == trigger_source
                && link.controller == trigger_controller
                && link.wearer == dmg_src
        }) || state
            .object(trigger_source)
            .ok()
            .and_then(|card| card.attached_to)
            == Some(AttachmentTarget::Object(dmg_src))
    });
    let damage_source_matches_predicate = match &filter.source_predicate {
        None => true,
        Some(predicate) => match source.object {
            None => false,
            Some(dmg_src) => current_or_departed_facts(state, catalog, dmg_src)?
                .is_some_and(|facts| matches_damage_predicate(&facts, predicate, relative)),
        },
    };
    let (target_is_player, target_seat, target_is_creature, target_matches_predicate) =
        match *target {
            DamageTarget::Player(seat) => (true, Some(seat), false, false),
            DamageTarget::Object(target_ref) => {
                let (is_creature, _, _) = damage_target_types(state, catalog, *target)?;
                let matches_pred = match &filter.recipient {
                    crate::game::artifacts::DamageRecipientFilter::Permanent { predicate } => {
                        current_or_departed_facts(state, catalog, target_ref)?.is_some_and(
                            |facts| matches_damage_predicate(&facts, predicate, relative),
                        )
                    }
                    _ => false,
                };
                (false, None, is_creature, matches_pred)
            }
        };
    let ctx = crate::game::artifacts::DamageDealtContext {
        trigger_source,
        trigger_controller,
        damage_source: source.object,
        damage_source_controller: Some(source.controller),
        damage_source_attached_to_trigger_source,
        damage_source_matches_predicate,
        target_is_player,
        target_seat,
        target_is_creature,
        target_matches_predicate,
        is_combat: *combat,
        amount: *dealt,
    };
    Ok(filter.matches(&ctx))
}

fn validate_attachment_changed_legacy(
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    event: &TriggerEvent,
) -> Result<bool, EventError> {
    let Some(source) = trigger.source else {
        return Ok(false);
    };
    let TriggerContext::AttachmentChanged {
        event: bound,
        attachment,
    } = trigger.context
    else {
        return Ok(false);
    };
    if bound != trigger.cause {
        return Ok(false);
    }
    let (target_is_player, had_previous) = match event_kind_at(state, bound) {
        Some(EventKind::AttachmentChanged {
            source: actual,
            previous,
            ..
        }) if *actual == attachment => (false, previous.is_some()),
        Some(EventKind::PlayerAttachmentChanged {
            source: actual,
            previous,
            ..
        }) if *actual == attachment => (true, previous.is_some()),
        _ => return Ok(false),
    };
    let Some(facts) = current_or_departed_facts(state, catalog, attachment)? else {
        return Ok(false);
    };
    Ok(Occurrence::AttachmentChanged {
        attachment: &facts,
        target_is_player,
        had_previous,
    }
    .matches_legacy(event, source, trigger.controller))
}

fn validate_card_discarded_legacy(
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    event: &TriggerEvent,
) -> Result<bool, EventError> {
    let Some(source) = trigger.source else {
        return Ok(false);
    };
    let TriggerContext::Discard { event: bound } = trigger.context else {
        return Ok(false);
    };
    if bound != trigger.cause {
        return Ok(false);
    }
    match event {
        TriggerEvent::CardDiscarded { player, predicate } => {
            let Some((owner, discarded_facts)) = discard_member_facts(state, catalog, bound)?
            else {
                return Ok(false);
            };
            let relative = MatchContext {
                controller: trigger.controller,
                source: Some(source),
            };
            Ok(player.matches(trigger.controller, owner)
                && predicate.as_ref().is_none_or(|pred| {
                    discarded_facts
                        .as_ref()
                        .is_some_and(|facts| matches(facts, pred, relative))
                }))
        }
        TriggerEvent::SelfCardDiscarded => {
            if catalog.schema_version() < 6 {
                return Ok(false);
            }
            let Some(EventKind::ZoneChanged {
                origin: Zone::Hand,
                destination: Zone::Graveyard,
                to: Some(actual),
                ..
            }) = event_kind_at(state, bound)
            else {
                return Ok(false);
            };
            let owner = super::event_context::hand_change_owner(state, bound)
                .or_else(|| state.object(*actual).ok().map(|card| card.owner));
            Ok(*actual == source && owner == Some(trigger.controller))
        }
        _ => Ok(false),
    }
}

fn bound_occurrence<'a>(
    state: &'a State,
    catalog: &Catalog,
    cause: EventId,
    context: TriggerContext,
) -> Result<Option<Occurrence<'a>>, EventError> {
    let Some(kind) = event_kind(state, cause) else {
        return Ok(None);
    };
    Ok(match (context, kind) {
        (
            TriggerContext::Entry { permanent },
            EventKind::ZoneChanged {
                to: Some(to),
                destination: Zone::Battlefield,
                entry: Some(facts),
                ..
            },
        ) if permanent == *to && permanent == facts.reference => Some(Occurrence::Entry(facts)),
        (
            TriggerContext::Cast { spell, caster },
            EventKind::SpellCast {
                source,
                seat,
                facts: Some(facts),
                ..
            },
        ) if spell == *source
            && caster == *seat
            && facts.reference == spell
            && facts.controller == caster =>
        {
            Some(Occurrence::Cast(facts))
        }
        (
            TriggerContext::Attack {
                declaration,
                member,
                attacker,
                recipient,
            },
            kind,
        ) if declaration == cause => attack_declaration(kind).and_then(|decl| {
            let members = &decl.members;
            let row = members.get(member as usize)?;
            (attacker == row.facts.reference && recipient == row.recipient)
                .then_some(Occurrence::Attack(row, member, members.len()))
        }),
        (
            TriggerContext::Damage { event },
            EventKind::Damage {
                source,
                dealt,
                combat,
                affected: Some(recipient),
                target,
                equipment,
                ..
            },
        ) if event == cause && *dealt > 0 => {
            let (target_is_creature, target_is_planeswalker, target_is_battle) =
                damage_target_types(state, catalog, *target)?;
            Some(Occurrence::Damage {
                recipient: *recipient,
                combat: *combat,
                target: *target,
                damage_source: source.object,
                target_is_creature,
                target_is_planeswalker,
                target_is_battle,
                equipment,
            })
        }
        (TriggerContext::Life { event }, EventKind::LifeGained { seat, amount, .. })
            if event == cause && *amount > 0 =>
        {
            Some(Occurrence::Life {
                seat: *seat,
                direction: LifeDirection::Gain,
                amount: *amount,
            })
        }
        (
            TriggerContext::Life { event },
            EventKind::LifeLost { seat, amount, .. }
            | EventKind::EntryLifePaid { seat, amount }
            | EventKind::ActivationLifePaid { seat, amount, .. },
        ) if event == cause && *amount > 0 => Some(Occurrence::Life {
            seat: *seat,
            direction: LifeDirection::Loss,
            amount: *amount,
        }),
        (TriggerContext::Life { event }, EventKind::LifeChanged { seat, delta })
            if event == cause && *delta < 0 =>
        {
            Some(Occurrence::Life {
                seat: *seat,
                direction: LifeDirection::Loss,
                amount: delta.unsigned_abs(),
            })
        }
        _ => None,
    })
}

pub fn has_waiting_triggers(state: &State) -> bool {
    super::triggers::has_waiting_triggers(state)
}

pub fn validate_waiting_trigger_receipts(
    state: &State,
    catalog: &Catalog,
) -> Result<(), EventError> {
    for trigger in state.events.triggers.waiting() {
        validate_trigger_receipt(state, catalog, trigger)?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{CardType, ControllerRelation, ObjectPredicate};
    use crate::game::events::subscriptions::{
        AttackSubject, Cardinality, DamageRecipientKind, SourceRoster, Subscription, Timing,
    };
    use crate::game::state::ObjectId;

    fn obj(id: u64, incarnation: u32) -> ObjectRef {
        ObjectRef {
            id: ObjectId(id),
            incarnation,
        }
    }

    fn facts(id: u64, controller: SeatId, zone: Zone, types: Vec<CardType>) -> CharacteristicFacts {
        CharacteristicFacts {
            reference: obj(id, 1),
            zone,
            controller,
            name: "fixture".into(),
            types,
            subtypes: Vec::new(),
            all_creature_types: false,
            basic: false,
            legendary: false,
            colors: Vec::new(),
            power: Some(2),
            toughness: Some(2),
            keywords: Vec::new(),
            protection: Vec::new(),
            declaration_rules: Vec::new(),
            band_qualities: Vec::new(),
            snow: false,
            world: false,
            hexproof_from: Vec::new(),
            hexproof_from_qualities: Vec::new(),
            toxic_value: 0,
            mana_value: Some(2),
        }
    }

    fn sub(timing: Timing) -> Subscription {
        Subscription {
            source: SourceRoster::Battlefield,
            timing,
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        }
    }

    #[test]
    fn attack_occurrence_supports_battalion_exalted_and_controlled() {
        let controller = SeatId(0);
        let attacker = DeclaredAttack {
            facts: facts(1, controller, Zone::Battlefield, vec![CardType::Creature]),
            recipient: AttackRecipient::Player(SeatId(1)),
            commander: None,
            token: None,
            equipment: Vec::new(),
        };
        let battalion = sub(Timing::Attack {
            subject: AttackSubject::SelfWithMinAttackers { minimum: 3 },
        });
        let exalted = sub(Timing::Attack {
            subject: AttackSubject::ControlledAlone,
        });
        let controlled = sub(Timing::Attack {
            subject: AttackSubject::Controlled,
        });

        let solo = Occurrence::Attack(&attacker, 0, 1);
        assert!(solo.matches_subscription(&exalted, obj(9, 1), controller));
        assert!(!solo.matches_subscription(&exalted, obj(9, 1), SeatId(1)));
        assert!(!solo.matches_subscription(&battalion, obj(1, 1), controller));
        assert!(solo.matches_subscription(&controlled, obj(9, 1), controller));

        let trio = Occurrence::Attack(&attacker, 0, 3);
        assert!(!trio.matches_subscription(&exalted, obj(9, 1), controller));
        assert!(trio.matches_subscription(&battalion, obj(1, 1), controller));
        assert!(!trio.matches_subscription(&battalion, obj(2, 1), controller));
        assert!(trio.matches_subscription(&controlled, obj(9, 1), controller));
    }

    #[test]
    fn damage_occurrence_covers_noncombat_battle_and_self_damage() {
        let controller = SeatId(0);
        let opponent = SeatId(1);
        let battle_dmg = Occurrence::Damage {
            recipient: opponent,
            combat: false,
            target: DamageTarget::Object(obj(5, 1)),
            damage_source: Some(obj(1, 1)),
            target_is_creature: false,
            target_is_planeswalker: false,
            target_is_battle: true,
            equipment: &[],
        };
        let self_battle = sub(Timing::SelfDamageDealt {
            recipient: DamageRecipientKind::PlayerOrPlaneswalkerOrBattle,
            combat: Some(false),
            opponents_only: true,
        });
        let combat_only = sub(Timing::SelfCombatDamage {
            recipient: SelfCombatDamageRecipient::PlayerOrPlaneswalkerOrBattle,
            opponents_only: false,
        });
        let to_self_any = sub(Timing::DamageDealtToSelf { combat: None });
        let to_self_combat = sub(Timing::DamageDealtToSelf { combat: Some(true) });

        assert!(battle_dmg.matches_subscription(&self_battle, obj(1, 1), controller));
        assert!(!battle_dmg.matches_subscription(&self_battle, obj(1, 1), opponent));
        assert!(!battle_dmg.matches_subscription(&combat_only, obj(1, 1), controller));
        assert!(battle_dmg.matches_subscription(&to_self_any, obj(5, 1), opponent));
        assert!(!battle_dmg.matches_subscription(&to_self_any, obj(6, 1), opponent));
        assert!(!battle_dmg.matches_subscription(&to_self_combat, obj(5, 1), opponent));

        let combat_battle = Occurrence::Damage {
            recipient: opponent,
            combat: true,
            target: DamageTarget::Object(obj(5, 1)),
            damage_source: Some(obj(1, 1)),
            target_is_creature: false,
            target_is_planeswalker: false,
            target_is_battle: true,
            equipment: &[],
        };
        assert!(combat_battle.matches_subscription(&combat_only, obj(1, 1), controller));
        assert!(combat_battle.matches_subscription(&to_self_combat, obj(5, 1), opponent));
    }

    #[test]
    fn spell_cast_and_life_subscriptions_match_through_occurrence() {
        let controller = SeatId(0);
        let opponent = SeatId(1);
        let spell = facts(7, opponent, Zone::Stack, vec![CardType::Sorcery]);
        let opp_noncreature = sub(Timing::SpellCast {
            subject: super::super::SubjectRelation::Any,
            predicate: ObjectPredicate {
                zones: vec![Zone::Stack],
                controller: ControllerRelation::Opponent,
                types_none: vec![CardType::Creature],
                ..Default::default()
            },
        });
        let cast_occ = Occurrence::Cast(&spell);
        assert!(cast_occ.matches_subscription(&opp_noncreature, obj(1, 1), controller));
        assert!(!cast_occ.matches_subscription(&opp_noncreature, obj(1, 1), opponent));

        let gain_sub = sub(Timing::Life {
            recipient: crate::game::artifacts::trigger::PlayerRelation::Controller,
            direction: LifeDirection::Gain,
        });
        let gain_occ = Occurrence::Life {
            seat: controller,
            direction: LifeDirection::Gain,
            amount: 3,
        };
        let loss_occ = Occurrence::Life {
            seat: controller,
            direction: LifeDirection::Loss,
            amount: 1,
        };
        assert!(gain_occ.matches_subscription(&gain_sub, obj(1, 1), controller));
        assert!(!loss_occ.matches_subscription(&gain_sub, obj(1, 1), controller));
        assert!(!gain_occ.matches_subscription(&gain_sub, obj(1, 1), opponent));

        let gained_min = TriggerEvent::LifeGained {
            recipient: crate::game::artifacts::trigger::PlayerRelation::Controller,
            minimum: Some(3),
        };
        assert!(gain_occ.matches_legacy(&gained_min, obj(1, 1), controller));
        assert!(!gain_occ.matches_legacy(&gained_min, obj(1, 1), opponent));
        let lost_min = TriggerEvent::LifeLost {
            recipient: crate::game::artifacts::trigger::PlayerRelation::Controller,
            minimum: Some(2),
        };
        assert!(!loss_occ.matches_legacy(&lost_min, obj(1, 1), controller));

        let enchantment = facts(8, controller, Zone::Battlefield, vec![CardType::Enchantment]);
        assert!(Occurrence::Entry(&enchantment).matches_legacy(
            &TriggerEvent::Constellation,
            obj(1, 1),
            controller,
        ));
        assert!(!Occurrence::Entry(&enchantment).matches_legacy(
            &TriggerEvent::Constellation,
            obj(1, 1),
            opponent,
        ));
        assert!(Occurrence::Cast(&spell).matches_legacy(
            &TriggerEvent::Prowess,
            obj(1, 1),
            opponent,
        ));
        assert!(!Occurrence::Cast(&spell).matches_legacy(
            &TriggerEvent::Prowess,
            obj(1, 1),
            controller,
        ));
        let creature_attacker = DeclaredAttack {
            facts: facts(1, controller, Zone::Battlefield, vec![CardType::Creature]),
            recipient: AttackRecipient::Player(opponent),
            commander: None,
            token: None,
            equipment: Vec::new(),
        };
        assert!(Occurrence::Attack(&creature_attacker, 0, 3).matches_legacy(
            &TriggerEvent::Battalion,
            obj(1, 1),
            controller,
        ));
        assert!(!Occurrence::Attack(&creature_attacker, 0, 2).matches_legacy(
            &TriggerEvent::Battalion,
            obj(1, 1),
            controller,
        ));
        assert!(
            Occurrence::CounterPlaced {
                subject: &enchantment,
                counter: "lore",
                amount: 1,
                counter_range: Some((0, 1)),
            }
            .matches_legacy(
                &TriggerEvent::CounterPlaced {
                    kind: Some(crate::game::artifacts::CounterKind::Lore),
                    predicate: None,
                },
                obj(8, 1),
                controller,
            )
        );
        assert!(
            !Occurrence::AttachmentChanged {
                attachment: &enchantment,
                target_is_player: false,
                had_previous: false,
            }
            .matches_legacy(
                &TriggerEvent::AttachmentChanged {
                    change: AttachmentChangeKind::Unattached,
                    predicate: None,
                },
                obj(8, 1),
                controller,
            )
        );
        assert!(
            Occurrence::AttachmentChanged {
                attachment: &enchantment,
                target_is_player: false,
                had_previous: true,
            }
            .matches_legacy(
                &TriggerEvent::AttachmentChanged {
                    change: AttachmentChangeKind::Unattached,
                    predicate: None,
                },
                obj(8, 1),
                controller,
            )
        );
        let self_dmg = Occurrence::Damage {
            recipient: controller,
            combat: true,
            target: DamageTarget::Object(obj(1, 1)),
            damage_source: Some(obj(9, 1)),
            target_is_creature: true,
            target_is_planeswalker: false,
            target_is_battle: false,
            equipment: &[],
        };
        assert!(self_dmg.matches_legacy(
            &TriggerEvent::DamageDealtToSelf { combat: Some(true) },
            obj(1, 1),
            controller,
        ));
        assert!(!self_dmg.matches_legacy(
            &TriggerEvent::DamageDealtToSelf { combat: Some(false) },
            obj(1, 1),
            controller,
        ));
    }

    #[test]
    fn counter_and_attachment_occurrences_handle_kindred_world_lore_defense_and_loyalty() {
        let controller = SeatId(0);
        let mut kindred_world = facts(
            12,
            controller,
            Zone::Battlefield,
            vec![CardType::Kindred, CardType::Enchantment],
        );
        kindred_world.world = true;
        let kindred_pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Kindred],
            ..Default::default()
        };

        let battle = facts(13, controller, Zone::Battlefield, vec![CardType::Battle]);
        let pw = facts(
            14,
            controller,
            Zone::Battlefield,
            vec![CardType::Planeswalker],
        );

        let lore_sub = sub(Timing::CounterPlaced {
            subject: super::super::SubjectRelation::Any,
            predicate: kindred_pred.clone(),
            counter: Some("lore".into()),
        });
        assert!(
            Occurrence::CounterPlaced {
                subject: &kindred_world,
                counter: "lore",
                amount: 1,
                counter_range: Some((0, 1)),
            }
            .matches_subscription(&lore_sub, obj(99, 1), controller)
        );
        assert!(
            Occurrence::CounterPlaced {
                subject: &battle,
                counter: "defense",
                amount: 4,
                counter_range: Some((0, 4)),
            }
            .matches_legacy(
                &TriggerEvent::CounterPlaced {
                    kind: Some(crate::game::artifacts::CounterKind::Defense),
                    predicate: None,
                },
                obj(13, 1),
                controller,
            )
        );
        assert!(
            Occurrence::CounterPlaced {
                subject: &pw,
                counter: "loyalty",
                amount: 3,
                counter_range: Some((0, 3)),
            }
            .matches_legacy(
                &TriggerEvent::CounterPlaced {
                    kind: Some(crate::game::artifacts::CounterKind::Loyalty),
                    predicate: None,
                },
                obj(14, 1),
                controller,
            )
        );

        let perm_attach_sub = sub(Timing::AttachmentChanged {
            subject: super::super::SubjectRelation::Any,
            predicate: kindred_pred.clone(),
            target_kind: super::super::subscriptions::AttachmentTargetKind::Permanent,
        });
        let player_attach_sub = sub(Timing::AttachmentChanged {
            subject: super::super::SubjectRelation::Any,
            predicate: kindred_pred,
            target_kind: super::super::subscriptions::AttachmentTargetKind::Player,
        });
        assert!(
            Occurrence::AttachmentChanged {
                attachment: &kindred_world,
                target_is_player: false,
                had_previous: true,
            }
            .matches_subscription(&perm_attach_sub, obj(99, 1), controller)
        );
        assert!(
            !Occurrence::AttachmentChanged {
                attachment: &kindred_world,
                target_is_player: true,
                had_previous: false,
            }
            .matches_subscription(&perm_attach_sub, obj(99, 1), controller)
        );
        assert!(
            Occurrence::AttachmentChanged {
                attachment: &kindred_world,
                target_is_player: true,
                had_previous: false,
            }
            .matches_subscription(&player_attach_sub, obj(99, 1), controller)
        );
    }

    #[test]
    fn wave4_block_subjects_and_block_pair_match_expected_rows() {
        let controller = SeatId(0);
        let opponent = SeatId(1);
        let attacker = obj(1, 1);
        let blocker = obj(2, 1);
        let aura = obj(3, 1);
        let equipment = obj(4, 1);
        let bystander = obj(5, 1);

        let mut flyer_facts = facts(1, opponent, Zone::Battlefield, vec![CardType::Creature]);
        flyer_facts
            .keywords
            .push(crate::game::artifacts::Keyword::Flying);
        let blocker_facts = facts(2, controller, Zone::Battlefield, vec![CardType::Creature]);

        let row = DeclaredBlockPair {
            attacker,
            blocker,
            attacker_facts: Some(flyer_facts),
            blocker_facts: Some(blocker_facts),
            equipment: vec![crate::game::attachments::AttachedCombatObserver {
                equipment,
                controller,
                wearer: attacker,
                timestamp: 1,
            }],
        };

        assert!(matches_block_subject_row(
            BlockSubject::Source,
            blocker,
            controller,
            None,
            &row,
        ));
        assert!(!matches_block_subject_row(
            BlockSubject::Source,
            attacker,
            opponent,
            None,
            &row,
        ));
        assert!(matches_block_subject_row(
            BlockSubject::SourceBecomesBlocked,
            attacker,
            opponent,
            None,
            &row,
        ));
        assert!(!matches_block_subject_row(
            BlockSubject::SourceBecomesBlocked,
            blocker,
            controller,
            None,
            &row,
        ));
        assert!(matches_block_subject_row(
            BlockSubject::SourceBlocksOrBecomesBlocked,
            attacker,
            opponent,
            None,
            &row,
        ));
        assert!(matches_block_subject_row(
            BlockSubject::SourceBlocksOrBecomesBlocked,
            blocker,
            controller,
            None,
            &row,
        ));
        assert!(!matches_block_subject_row(
            BlockSubject::SourceBlocksOrBecomesBlocked,
            bystander,
            controller,
            None,
            &row,
        ));
        assert!(matches_block_subject_row(
            BlockSubject::Any,
            bystander,
            controller,
            None,
            &row,
        ));
        assert!(matches_block_subject_row(
            BlockSubject::Controlled,
            bystander,
            controller,
            None,
            &row,
        ));
        assert!(!matches_block_subject_row(
            BlockSubject::Controlled,
            bystander,
            opponent,
            None,
            &row,
        ));
        assert!(matches_block_subject_row(
            BlockSubject::AttachedCreature,
            aura,
            controller,
            Some(AttachmentTarget::Object(blocker)),
            &row,
        ));
        assert!(matches_block_subject_row(
            BlockSubject::AttachedCreature,
            equipment,
            controller,
            None,
            &row,
        ));
        assert!(!matches_block_subject_row(
            BlockSubject::AttachedCreature,
            aura,
            controller,
            Some(AttachmentTarget::Object(bystander)),
            &row,
        ));

        let flying_pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            keywords_all: vec![crate::game::artifacts::Keyword::Flying],
            ..Default::default()
        };
        let reach_pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            keywords_all: vec![crate::game::artifacts::Keyword::Reach],
            ..Default::default()
        };
        assert!(matches_block_pair_attacker(
            None,
            row.attacker_facts.as_ref(),
            controller,
            blocker,
        ));
        assert!(matches_block_pair_attacker(
            Some(&flying_pred),
            row.attacker_facts.as_ref(),
            controller,
            blocker,
        ));
        assert!(!matches_block_pair_attacker(
            Some(&reach_pred),
            row.attacker_facts.as_ref(),
            controller,
            blocker,
        ));
    }

    #[test]
    fn wave4_unemitted_timings_and_state_attack_subjects_do_not_fake_fire() {
        let controller = SeatId(0);
        let opponent = SeatId(1);
        let attacker = DeclaredAttack {
            facts: facts(1, controller, Zone::Battlefield, vec![CardType::Creature]),
            recipient: AttackRecipient::Player(opponent),
            commander: None,
            token: None,
            equipment: Vec::new(),
        };
        let attack_occ = Occurrence::Attack(&attacker, 0, 2);

        assert!(!attack_occ.matches_subscription(
            &sub(Timing::Attack {
                subject: AttackSubject::SourceAttackingMostLife,
            }),
            obj(1, 1),
            controller,
        ));
        assert!(!attack_occ.matches_subscription(
            &sub(Timing::Attack {
                subject: AttackSubject::SourceWithStrongerCoAttacker,
            }),
            obj(1, 1),
            controller,
        ));

        let spell = facts(7, controller, Zone::Stack, vec![CardType::Instant]);
        let cast_occ = Occurrence::Cast(&spell);
        let bf_pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            ..Default::default()
        };
        let gy_pred = ObjectPredicate {
            zones: vec![Zone::Graveyard],
            ..Default::default()
        };
        let stack_pred = ObjectPredicate {
            zones: vec![Zone::Stack],
            ..Default::default()
        };
        assert!(!cast_occ.matches_subscription(
            &sub(Timing::TurnedFaceUp {
                subject: super::super::SubjectRelation::Any,
                predicate: bf_pred.clone(),
                actor: crate::game::artifacts::trigger::PlayerRelation::Any,
            }),
            obj(1, 1),
            controller,
        ));
        assert!(!cast_occ.matches_subscription(
            &sub(Timing::Sacrificed {
                subject: super::super::SubjectRelation::Any,
                predicate: bf_pred,
                previous_controller: crate::game::artifacts::trigger::PlayerRelation::Any,
                token: None,
                during_own_turn: false,
            }),
            obj(1, 1),
            controller,
        ));
        assert!(!cast_occ.matches_subscription(
            &sub(Timing::LeaveGraveyard {
                owner: crate::game::artifacts::trigger::PlayerRelation::Controller,
                predicate: gy_pred,
                active_player_only: false,
            }),
            obj(1, 1),
            controller,
        ));
        assert!(!cast_occ.matches_subscription(
            &sub(Timing::SpellCastOrCopy {
                subject: super::super::SubjectRelation::Any,
                predicate: stack_pred,
                copies_only: false,
            }),
            obj(1, 1),
            controller,
        ));
        assert!(!cast_occ.matches_legacy(
            &TriggerEvent::SelfCardDiscarded,
            obj(7, 1),
            controller,
        ));
        assert!(!cast_occ.matches_legacy(
            &TriggerEvent::DelayedBoundary,
            obj(7, 1),
            controller,
        ));
    }

    #[test]
    fn sacrificed_details_require_flag_and_match_filters() {
        let controller = SeatId(0);
        let opponent = SeatId(1);
        let bf_pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_any: vec![CardType::Creature],
            ..Default::default()
        };
        let observer = Observer {
            source: obj(1, 1),
            owner: controller,
            controller,
            zone: Zone::Battlefield,
        };
        let sac_sub = sub(Timing::Sacrificed {
            subject: super::super::SubjectRelation::Other,
            predicate: bf_pred,
            previous_controller: crate::game::artifacts::trigger::PlayerRelation::Controller,
            token: Some(false),
            during_own_turn: true,
        });
        let creature = facts(2, controller, Zone::Battlefield, vec![CardType::Creature]);
        let mut details = super::super::ZoneDetails::departure(None, Some(creature.clone()), false, None);
        assert_eq!(
            matches_sacrificed_details(&sac_sub, observer, obj(2, 1), &details, Some(controller)),
            None
        );

        details.sacrificed = true;
        assert_eq!(
            matches_sacrificed_details(&sac_sub, observer, obj(2, 1), &details, Some(controller)),
            Some(obj(2, 1))
        );
        assert_eq!(
            matches_sacrificed_details(&sac_sub, observer, obj(2, 1), &details, Some(opponent)),
            None
        );
        assert_eq!(
            matches_sacrificed_details(&sac_sub, observer, obj(9, 1), &details, Some(controller)),
            None
        );
        details.token = true;
        assert_eq!(
            matches_sacrificed_details(&sac_sub, observer, obj(2, 1), &details, Some(controller)),
            None
        );
        details.token = false;
        let self_observer = Observer {
            source: obj(2, 1),
            ..observer
        };
        assert_eq!(
            matches_sacrificed_details(&sac_sub, self_observer, obj(2, 1), &details, Some(controller)),
            None
        );
        let opp_creature = facts(2, opponent, Zone::Battlefield, vec![CardType::Creature]);
        details.before = Some(opp_creature);
        assert_eq!(
            matches_sacrificed_details(&sac_sub, observer, obj(2, 1), &details, Some(controller)),
            None
        );
    }

    #[test]
    fn leave_graveyard_details_check_origin_destination_owner_and_turn() {
        let controller = SeatId(0);
        let opponent = SeatId(1);
        let gy_pred = ObjectPredicate {
            zones: vec![Zone::Graveyard],
            types_any: vec![CardType::Creature],
            ..Default::default()
        };
        let observer = Observer {
            source: obj(1, 1),
            owner: controller,
            controller,
            zone: Zone::Battlefield,
        };
        let leave_sub = sub(Timing::LeaveGraveyard {
            owner: crate::game::artifacts::trigger::PlayerRelation::Controller,
            predicate: gy_pred,
            active_player_only: true,
        });
        let gy_card = facts(3, controller, Zone::Graveyard, vec![CardType::Creature]);
        let details = super::super::ZoneDetails::departure(None, Some(gy_card), false, None);

        assert_eq!(
            matches_leave_graveyard_details(
                &leave_sub,
                observer,
                obj(3, 1),
                Zone::Exile,
                &details,
                controller,
                Some(controller),
            ),
            Some(obj(3, 1))
        );
        assert_eq!(
            matches_leave_graveyard_details(
                &leave_sub,
                observer,
                obj(3, 1),
                Zone::Graveyard,
                &details,
                controller,
                Some(controller),
            ),
            None
        );
        assert_eq!(
            matches_leave_graveyard_details(
                &leave_sub,
                observer,
                obj(3, 1),
                Zone::Exile,
                &details,
                opponent,
                Some(controller),
            ),
            None
        );
        assert_eq!(
            matches_leave_graveyard_details(
                &leave_sub,
                observer,
                obj(3, 1),
                Zone::Exile,
                &details,
                controller,
                Some(opponent),
            ),
            None
        );
        let wrong_zone_details = super::super::ZoneDetails::departure(
            None,
            Some(facts(3, controller, Zone::Battlefield, vec![CardType::Creature])),
            false,
            None,
        );
        assert_eq!(
            matches_leave_graveyard_details(
                &leave_sub,
                observer,
                obj(3, 1),
                Zone::Exile,
                &wrong_zone_details,
                controller,
                Some(controller),
            ),
            None
        );
    }

    #[test]
    fn counter_removed_legacy_enforces_kind_amount_and_last_only() {
        let controller = SeatId(0);
        let permanent = facts(12, controller, Zone::Battlefield, vec![CardType::Creature]);
        let vanishing = TriggerEvent::CounterRemoved {
            kind: Some(crate::game::artifacts::CounterKind::Time),
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..Default::default()
            }),
            last_only: true,
        };
        let last_time = Occurrence::CounterRemoved {
            subject: &permanent,
            counter: "time",
            amount: 1,
            counter_range: Some((1, 0)),
        };
        let non_last_time = Occurrence::CounterRemoved {
            subject: &permanent,
            counter: "time",
            amount: 1,
            counter_range: Some((2, 1)),
        };
        let wrong_kind = Occurrence::CounterRemoved {
            subject: &permanent,
            counter: "+1/+1",
            amount: 1,
            counter_range: Some((1, 0)),
        };
        let zero_removed = Occurrence::CounterRemoved {
            subject: &permanent,
            counter: "time",
            amount: 0,
            counter_range: Some((1, 1)),
        };
        let replay = Occurrence::CounterRemoved {
            subject: &permanent,
            counter: "time",
            amount: 1,
            counter_range: None,
        };

        assert_eq!(
            last_time.context(EventId(42)),
            TriggerContext::CounterRemoved {
                event: EventId(42),
                subject: obj(12, 1),
            }
        );
        assert!(last_time.matches_legacy(&vanishing, obj(12, 1), controller));
        assert!(!non_last_time.matches_legacy(&vanishing, obj(12, 1), controller));
        assert!(!wrong_kind.matches_legacy(&vanishing, obj(12, 1), controller));
        assert!(!zero_removed.matches_legacy(&vanishing, obj(12, 1), controller));
        assert!(replay.matches_legacy(&vanishing, obj(12, 1), controller));
    }

    #[test]
    fn wave4_saga_chapter_legacy_uses_lore_crossing_semantics() {
        let controller = SeatId(0);
        let saga = facts(20, controller, Zone::Battlefield, vec![CardType::Enchantment]);

        assert!(saga_chapter_reached("lore", 0, 1, 1));
        assert!(saga_chapter_reached("lore", 1, 3, 2));
        assert!(saga_chapter_reached("lore", 1, 3, 3));
        assert!(!saga_chapter_reached("lore", 2, 3, 2));
        assert!(!saga_chapter_reached("lore", 0, 1, 2));
        assert!(!saga_chapter_reached("+1/+1", 0, 1, 1));
        assert!(!saga_chapter_reached("lore", 0, 1, 0));

        let jump = Occurrence::CounterPlaced {
            subject: &saga,
            counter: "lore",
            amount: 2,
            counter_range: Some((1, 3)),
        };
        assert!(!jump.matches_legacy(&TriggerEvent::SagaChapter { chapter: 1 }, obj(20, 1), controller));
        assert!(jump.matches_legacy(&TriggerEvent::SagaChapter { chapter: 2 }, obj(20, 1), controller));
        assert!(jump.matches_legacy(&TriggerEvent::SagaChapter { chapter: 3 }, obj(20, 1), controller));
        assert!(!jump.matches_legacy(&TriggerEvent::SagaChapter { chapter: 2 }, obj(21, 1), controller));

        let replay = Occurrence::CounterPlaced {
            subject: &saga,
            counter: "lore",
            amount: 1,
            counter_range: None,
        };
        assert!(replay.matches_legacy(&TriggerEvent::SagaChapter { chapter: 1 }, obj(20, 1), controller));
        assert!(!replay.matches_legacy(&TriggerEvent::SagaChapter { chapter: 0 }, obj(20, 1), controller));
    }
}
