mod entry_cast_population;
mod paid_entry_method;
pub(crate) use paid_entry_method::{entered_using_escape, record_entry_paid_method};
mod expend;
mod ward;
mod spell_targets;
mod phasing;
mod enlist;
mod counters;

use self::expend::{bound_expend, cast_mana_paid_since_turn_start, crosses_expend};
pub(crate) use self::expend::publish_spell_mana_paid;
pub(crate) use self::ward::{publish_ward_triggers, ward_receipt};
use self::phasing::{phasing_attached_damage_sources, phasing_enlisted_power};
pub(crate) use self::phasing::{copied_phase_trigger_event, equipped_phasing_activation};
pub(crate) use self::enlist::{bound_enlist_donor, publish_enlisted};
use self::counters::{counter_count_at_occurrence, rewind_counter_count};

use super::history::{event_at, event_kind_at, next_event_id, reserve_event_ids};
use super::subscriptions::{
    AttackSubject, BlockSubject, ObservationWindow, Observer, PlayerAttackedAttacker,
    PlayerAttackedDefender, SelfCombatDamageRecipient,
    SubscriptionContext, Timing, UsageLimit, ZoneMember, match_actual_step_in_state, match_zone_batch,
    matches_attachment_changed, matches_card_cycled, matches_counter_placed,
    matches_counter_removed, matches_cycled,
    matches_discard, matches_draw, matches_land_played, matches_self_became_monstrous,
    matches_self_exerted, matches_self_exploited, matches_spell_cast_facts,
    normalize_shipped_entry,
};
use super::{
    DamageSource, DamageTarget, Event, EventError, EventId, EventKind, Trigger, TriggerId,
    TriggerSpec, ZoneDeparture, emit, emit_caused,
};
use crate::game::artifacts::trigger::{AttachmentChangeKind, LifeDirection};
use crate::game::artifacts::{
    AbilityDefinition, AbilityId, AbilityKind, CardDefinition, CardType, Catalog, TriggerEvent,
    TriggerMultiplierPredicate,
};
use crate::game::combat::{
    self, AttackAssignment, AttackDeclaration, AttackRecipient, CombatEvent, DeclaredAttack,
    DeclaredBlockPair,
};
use crate::game::layers::{
    CharacteristicFacts, MatchContext, current_characteristics, matches,
    predicates::matches_with_state,
};
use crate::game::scheduler::{SchedulerEvent, Step, active_player, turn};
use crate::game::state::{AttachmentTarget, ObjectRef, SeatId, State, Zone};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum TriggerContext {
    DayNightChanged { event: EventId },
    Cascade { event: EventId, ordinal: u16, ceiling: u32 },
    Cipher { damage: EventId, link: crate::game::state::ExileLink },
    #[default]
    None,
    Ward {
        against: crate::game::state::StackId,
        actor: SeatId,
    },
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
    Initiative { beneficiary: SeatId },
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
    Mutated {
        event: EventId,
        permanent: ObjectRef,
    },
    TurnedFaceUp {
        event: EventId,
        permanent: ObjectRef,
    },
    ClassLevelChanged {
        event: EventId,
        permanent: ObjectRef,
    },
    Tap {
        event: EventId,
    },
    PermanentActivation {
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
    Unblocked {
        declaration: EventId,
        attack: &'a DeclaredAttack,
        member: u32,
    },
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
        actor: Option<SeatId>,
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
    Mutated(&'a CharacteristicFacts),
    ClassLevelChanged {
        facts: &'a CharacteristicFacts,
        level: u8,
    },
    RoomUnlocked {
        permanent: ObjectRef,
        controller: SeatId,
        door: crate::game::state::RoomDoor,
        unlocked_mask: u8,
    },
}

fn matches_attack_predicate(
    state: Option<&State>,
    catalog: Option<&Catalog>,
    attack: &DeclaredAttack,
    predicate: &crate::game::artifacts::ObjectPredicate,
    relative: MatchContext,
) -> bool {
    if let (Some(state), Some(catalog)) = (state, catalog)
        && let Ok(card) = state.object(attack.facts.reference)
        && card.zone == Zone::Battlefield
    {
        return matches_with_state(state, catalog, card, &attack.facts, predicate, relative);
    }
    matches(&attack.facts, predicate, relative)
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
            Self::Unblocked {
                declaration,
                attack,
                member,
            } => TriggerContext::Attack {
                declaration,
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
            Self::Mutated(facts) => TriggerContext::Mutated {
                event,
                permanent: facts.reference,
            },
            Self::RoomUnlocked { .. } => TriggerContext::None,
            Self::ClassLevelChanged { facts, .. } => TriggerContext::ClassLevelChanged {
                event,
                permanent: facts.reference,
            },
        }
    }

    fn matches(
        self,
        state: &State,
        catalog: &Catalog,
        event: &TriggerEvent,
        source: ObjectRef,
        controller: SeatId,
    ) -> bool {
        self.matching_subscription(Some(state), Some(catalog), event, source, controller)
            .is_some()
            || self.matches_legacy_with_state(
                Some(state),
                Some(catalog),
                event,
                source,
                controller,
            )
    }

    fn matches_legacy(self, event: &TriggerEvent, source: ObjectRef, controller: SeatId) -> bool {
        self.matches_legacy_with_state(None, None, event, source, controller)
    }

    fn matches_legacy_with_state(
        self,
        state: Option<&State>,
        catalog: Option<&Catalog>,
        event: &TriggerEvent,
        source: ObjectRef,
        controller: SeatId,
    ) -> bool {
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
                matches_attack_predicate(state, catalog, attack, predicate, relative)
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
                    ..
                },
                TriggerEvent::SagaChapter { chapter },
            ) => {
                subject.reference == source
                    && amount > 0
                    && counter == "lore"
                    && *chapter > 0
                    && counter_range.is_none_or(|(prev, new)| {
                        if !saga_chapter_reached(counter, prev, new, *chapter) {
                            return false;
                        }
                        let (has_read_ahead, entered_turn, current_turn) = match (state, catalog) {
                            (Some(state), Some(catalog)) => {
                                let card = state.object(source).ok();
                                let has_read_ahead = card.is_some_and(|card| {
                                    catalog.card(&card.definition).is_some_and(|def| {
                                        def.abilities.iter().any(|ability| {
                                            matches!(
                                                ability.kind,
                                                AbilityKind::Entry {
                                                    rule: crate::game::artifacts::entry::EntryRule::ReadAhead { .. }
                                                }
                                            )
                                        })
                                    })
                                });
                                let read = crate::game::layers::CharacteristicRead::new(state, catalog);
                                let has_read_ahead = has_read_ahead
                                    || crate::game::layers::active_granted_abilities(&read, source)
                                        .is_ok_and(|grants| grants.contains(
                                            &crate::game::artifacts::continuous::GrantedAbility::SagaReadAhead));
                                let entered_turn = card
                                    .filter(|card| card.zone == Zone::Battlefield && card.entered_on > 0)
                                    .map(|card| card.entered_on);
                                (has_read_ahead, entered_turn, state.turn_sequence())
                            }
                            _ => (false, None, 0),
                        };
                        crate::game::scheduler::read_ahead_allows_chapter_trigger(
                            has_read_ahead,
                            entered_turn,
                            current_turn,
                            prev,
                            new,
                            *chapter,
                        )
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
                        || match counter_range {
                            Some((prev, next)) => prev > 0 && next == 0,
                            None => counter != "defense",
                        })
                    && kind.is_none_or(|expected| expected.name() == counter)
                    && predicate
                        .as_ref()
                        .is_none_or(|pred| matches(subject, pred, relative))
            }
            // Discard triggers are published/validated via `publish_card_discarded_legacy`
            // and `validate_card_discarded_legacy`, not through `Occurrence`.
            (_, TriggerEvent::SelfCardDiscarded | TriggerEvent::SelfDiscardedByOpponentEffect) => false,
            (Self::Mutated(facts), TriggerEvent::SelfMutated) => facts.reference == source,
            (
                Self::ClassLevelChanged {
                    facts,
                    level: actual,
                },
                TriggerEvent::SelfClassLevelChanged { level },
            ) => facts.reference == source && actual == *level,
            // Delayed boundaries are published/validated via `TriggerContext::Delayed`
            // and `valid_delayed_binding`, not through `Occurrence`.
            (_, TriggerEvent::DungeonRoom { .. } | TriggerEvent::Initiative { .. }
                | TriggerEvent::DelayedBoundary | TriggerEvent::HauntedPermanentDied) => false,
            (Self::RoomUnlocked { permanent, controller: actor, door: actual, unlocked_mask },
             TriggerEvent::SelfRoomUnlocked { door }) =>
                permanent == source && actor == controller
                    && door.map_or(unlocked_mask == 3, |door| door == actual),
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
        state: Option<&State>,
        catalog: Option<&Catalog>,
        event: &'e TriggerEvent,
        source: ObjectRef,
        controller: SeatId,
    ) -> Option<&'e super::Subscription> {
        event.subscriptions().iter().find(|subscription| {
            self.matches_subscription_with_state(state, catalog, subscription, source, controller)
        })
    }

    fn matching_subscription_in<'e>(
        self,
        event: &'e TriggerEvent,
        source: ObjectRef,
        controller: SeatId,
        roster: super::SourceRoster,
    ) -> Option<&'e super::Subscription> {
        self.matching_subscription_in_with_state(None, None, event, source, controller, roster)
    }

    fn matching_subscription_in_with_state<'e>(
        self,
        state: Option<&State>,
        catalog: Option<&Catalog>,
        event: &'e TriggerEvent,
        source: ObjectRef,
        controller: SeatId,
        roster: super::SourceRoster,
    ) -> Option<&'e super::Subscription> {
        event.subscriptions().iter().find(|subscription| {
            subscription.source == roster
                && self.matches_subscription_with_state(
                    state,
                    catalog,
                    subscription,
                    source,
                    controller,
                )
        })
    }

    #[cfg(test)]
    fn matches_subscription(
        self,
        subscription: &super::Subscription,
        source: ObjectRef,
        controller: SeatId,
    ) -> bool {
        self.matches_subscription_with_state(None, None, subscription, source, controller)
    }

    fn matches_subscription_with_state(
        self,
        state: Option<&State>,
        catalog: Option<&Catalog>,
        subscription: &super::Subscription,
        source: ObjectRef,
        controller: SeatId,
    ) -> bool {
        use super::Timing;
        match (self, &subscription.timing) {
            (Self::Attack(attack, _, _), Timing::Attack { subject: AttackSubject::SourceOrControlledCommander }) =>
                attack.facts.controller == controller && (attack.facts.reference == source
                    || attack.commander.is_some_and(|designation| designation.owner == controller)),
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
                Self::Unblocked { attack, .. },
                Timing::Unblocked {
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
            (
                Self::Attack(attack, _, attacker_count),
                Timing::Attack {
                    subject: AttackSubject::ControlledWithMinAttackers { minimum },
                },
            ) => attack.facts.controller == controller && attacker_count >= usize::from(*minimum),
            (
                Self::Attack(attack, _, attacker_count),
                Timing::Attack {
                    subject: AttackSubject::SourceAttackingAlone,
                },
            ) => attack.facts.reference == source && attacker_count == 1,
            (
                Self::Attack(attack, _, _),
                Timing::Attack {
                    subject: AttackSubject::DefendingPlayerOrPlaneswalker,
                },
            ) => match attack.recipient {
                AttackRecipient::Player(player) => player == controller,
                AttackRecipient::Object(object) => {
                    object.permanent.kind == crate::game::combat::AttackedPermanentKind::Planeswalker
                        && object.defending_player == controller
                }
            },
            (Self::Attack(attack, _, _), Timing::Attack {
                subject: AttackSubject::DirectPlayerAttack { opponent_only, minimum_power, has_counter },
            }) => matches!(attack.recipient, AttackRecipient::Player(seat) if (seat != controller) == *opponent_only)
                && attack.facts.has_type(CardType::Creature)
                && minimum_power.is_none_or(|n| attack.facts.power.is_some_and(|power| power >= n))
                && (!*has_counter || attack.had_counter),
            (Self::Attack(attack, _, _), Timing::Attack {
                subject: AttackSubject::SourceAttackingBattle,
            }) => attack.facts.reference == source
                && matches!(attack.recipient, AttackRecipient::Object(object)
                    if object.permanent.kind == crate::game::combat::AttackedPermanentKind::Battle),
            (
                Self::Attack(attack, _, _),
                Timing::Attack {
                    subject: AttackSubject::DefendingRecipient { opponent_only },
                },
            ) => {
                let defender = attack.recipient.defending_player();
                if *opponent_only {
                    defender != controller
                } else {
                    defender == controller
                }
            }
            (Self::Attack(attack, _, _), Timing::Attack { subject: AttackSubject::ControlledChosenType }) =>
                attack.facts.controller == controller && attack.facts.has_type(CardType::Creature)
                    && state.is_some_and(|state| super::chosen_type::matches(state, source, &attack.facts)),
            (
                Self::Attack(attack, _, _),
                Timing::Attack {
                    subject: AttackSubject::QualifiedControlled { predicate },
                },
            ) => {
                let relative = MatchContext {
                    controller,
                    source: Some(source),
                };
                attack.facts.controller == controller
                    && matches_attack_predicate(state, catalog, attack, predicate, relative)
            }
            (
                Self::Attack(attack, _, _),
                Timing::Attack {
                    subject: AttackSubject::SourceSaddled,
                },
            ) => {
                catalog.is_none_or(|c| c.schema_version() >= 6)
                    && attack.facts.reference == source
                    && attack.saddled
            }
            (
                Self::Attack(attack, _, attacker_count),
                Timing::Attack {
                    subject: AttackSubject::QualifiedControlledAlone { predicate },
                },
            ) => {
                let relative = MatchContext {
                    controller,
                    source: Some(source),
                };
                attacker_count == 1
                    && attack.facts.controller == controller
                    && matches_attack_predicate(state, catalog, attack, predicate, relative)
            }
            (
                Self::Attack(attack, _, _),
                Timing::Attack {
                    subject:
                        AttackSubject::QualifiedBatch {
                            predicate,
                            controller_only,
                        },
                },
            ) => {
                let relative = MatchContext {
                    controller,
                    source: Some(source),
                };
                (!*controller_only || attack.facts.controller == controller)
                    && matches_attack_predicate(state, catalog, attack, predicate, relative)
            }
            // State-dependent attack subjects require the committed declaration event
            // and are evaluated by `matches_attack_subject_in_state` in `discover` and
            // `bound_timing_subscription`.
            (
                Self::Attack(..),
                Timing::Attack {
                    subject:
                        AttackSubject::AttachedCreature
                        | AttackSubject::SourceOrAttachedCreature
                        | AttackSubject::SealedAttachedCreature
                        | AttackSubject::AttachedAttackingAlone
                        | AttackSubject::SourceAttackingMostLife
                        | AttackSubject::SourceFirstAttackAtMostLife
                        | AttackSubject::SourceAttackingOpponentWithMostLife
                        | AttackSubject::SourceWithStrongerCoAttacker
                        | AttackSubject::SourceWithMinTotalPower { .. }
                        | AttackSubject::ControlledFirstCombat { .. }
                        | AttackSubject::AttachedFirstCombat
                        | AttackSubject::SourceFirstDeclaredAttackThisTurn
                        | AttackSubject::AttackingAttachedPlayer
                        | AttackSubject::AttachedWithMinAttackers { .. }
                        | AttackSubject::SelfWithLegendaryCoAttacker
                        | AttackSubject::SourceOrControlledCommanderAlone
                        | AttackSubject::SelfWithoutOtherControlledSubtype { .. }
                        | AttackSubject::TwoLegendaryAttackers | AttackSubject::TwoFlyingAttackers
                | AttackSubject::QualifiedPlayerBatch { .. }
                | AttackSubject::QualifiedDeclaration { .. }
                | AttackSubject::QualifiedPlayerOrPlaneswalker { .. }
                | AttackSubject::OpponentAttackRecipientGroup
                        | AttackSubject::PlayerAttacked { .. }
                        | AttackSubject::PlayerAttacks { .. },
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
                        SelfCombatDamageRecipient::PlayerOrBattle => {
                            !*opponents_only
                                && (matches!(target, DamageTarget::Player(_))
                                    || (matches!(target, DamageTarget::Object(_)) && target_is_battle))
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
                    counter_range,
                    actor,
                },
                timing @ Timing::CounterPlaced { threshold, .. },
            ) => {
                let threshold_ok = threshold.is_none_or(|k| {
                    k > 0
                        && counter_range
                            .is_some_and(|(before, after)| before < k && after >= k)
                });
                threshold_ok
                    && matches_counter_placed(
                        timing, source, controller, subject, counter, amount, actor,
                    )
            }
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
            // `Cycled` is published/validated exclusively from `EventKind::Cycled`
            // (after `ActivationAccess::CyclingHand` paid-departure verification),
            // never through `Occurrence` or `Discard`.
            // Face-up transitions use the exact post-turn receipt in publish_action_event.
            // - `SpellCastOrCopy`: spell-copy / cast publication emitter in `events.rs`
            (
                _,
                Timing::TurnedFaceUp { .. }
                | Timing::Sacrificed { .. }
                | Timing::LeaveGraveyard { .. }
                | Timing::SpellCastOrCopy { .. }
                | Timing::Cycled
                | Timing::CardCycled { .. }
                | Timing::SelfExploited
                | Timing::SelfBecameMonstrous
                | Timing::SelfExerted { .. }
                | Timing::SelfEnlisted { .. }
                | Timing::LandPlayed { .. }
                | Timing::RoomFullyUnlocked { .. }
                | Timing::BecameTarget { .. }
                | Timing::CommittedCrime { .. },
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

/// Returns whether `event_id` occurred during the first combat phase of its
/// turn (`StepBegan { step: Step::BeginningCombat }`), evaluated strictly up to
/// and including `event_id` in the journal so restore/replay remain invariant.
fn is_first_combat_phase_at_event(state: &State, event_id: EventId) -> bool {
    let mut current_turn: Option<(u64, SeatId)> = None;
    let mut combat_count_for_turn: u32 = 0;
    for row in super::journal(state) {
        match row.kind {
            EventKind::Scheduler(SchedulerEvent::TurnBegan { active, number }) => {
                current_turn = Some((number, active));
                combat_count_for_turn = 0;
            }
            EventKind::Scheduler(SchedulerEvent::StepBegan {
                active,
                step: Step::BeginningCombat,
            }) if current_turn.is_some_and(|(_, turn_active)| turn_active == active) => {
                combat_count_for_turn = combat_count_for_turn.saturating_add(1);
            }
            _ => {}
        }
        if row.id == event_id {
            return current_turn.is_some() && combat_count_for_turn == 1;
        }
    }
    false
}

/// Returns whether `source` (exact incarnation `ObjectRef`) was NOT declared as
/// an attacker in any earlier `AttackersDeclared` event during the same turn
/// as `event_id`. Unlike `UsageLimit::OncePerTurnLiveIncarnation`, this does
/// not suppress CR 508.3a trigger multipliers (Isshin, Wulfgar, etc.).
fn is_first_source_declared_attack_at_event(
    state: &State,
    event_id: EventId,
    source: ObjectRef,
) -> bool {
    let mut target_turn: Option<u64> = None;
    let mut current_turn: Option<u64> = None;
    let mut found = false;
    for row in super::journal(state) {
        if let EventKind::Scheduler(SchedulerEvent::TurnBegan { number, .. }) = row.kind {
            current_turn = Some(number);
        }
        if row.id == event_id {
            target_turn = current_turn;
            found = true;
            break;
        }
    }
    let (true, Some(turn_num)) = (found, target_turn) else {
        return false;
    };
    current_turn = None;
    for row in super::journal(state) {
        if row.id == event_id {
            return true;
        }
        match &row.kind {
            EventKind::Scheduler(SchedulerEvent::TurnBegan { number, .. }) => {
                current_turn = Some(*number);
            }
            EventKind::Combat(CombatEvent::AttackersDeclared {
                attackers,
                declaration,
                ..
            }) if current_turn == Some(turn_num) => {
                let seen_in_declaration = declaration
                    .as_ref()
                    .is_some_and(|decl| decl.members.iter().any(|m| m.facts.reference == source))
                    || attackers.iter().any(|a| a.attacker == source);
                if seen_in_declaration {
                    return false;
                }
            }
            _ => {}
        }
    }
    false
}

fn has_other_controlled_subtype(
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    controller: SeatId,
    subtype: &str,
) -> Result<bool, EventError> {
    let read = crate::game::layers::CharacteristicRead::new(state, catalog);
    for card in state.battlefield() {
        if card.reference() == source || card.phased_out || card.face_down {
            continue;
        }
        let Some(facts) = read
            .current(card.reference())
            .map_err(EventError::Dependency)?
        else {
            continue;
        };
        if facts.controller == controller
            && (facts.all_creature_types
                || facts
                    .subtypes
                    .iter()
                    .any(|actual| actual.eq_ignore_ascii_case(subtype)))
        {
            return Ok(true);
        }
    }
    Ok(false)
}

fn matches_attack_subject_in_state(
    state: &State,
    catalog: &Catalog,
    declaration: EventId,
    member: u32,
    attacker: ObjectRef,
    source: ObjectRef,
    controller: SeatId,
    subject: &AttackSubject,
) -> Result<bool, EventError> {
    if matches!(subject, AttackSubject::SourceOrAttachedCreature | AttackSubject::SealedAttachedCreature) {
        return Ok(event_kind(state, declaration)
            .and_then(attack_declaration)
            .and_then(|decl| decl.members.get(member as usize))
            .is_some_and(|row| row.facts.reference == attacker
                && ((source == attacker && *subject == AttackSubject::SourceOrAttachedCreature)
                    || row.attached_attack_sources.contains(&(source, controller)))));
    }
    if matches!(subject, AttackSubject::TwoLegendaryAttackers | AttackSubject::TwoFlyingAttackers) {
        let Some(decl) = event_kind(state, declaration).and_then(attack_declaration) else {
            return Ok(false);
        };
        let mut qualifying = decl.members.iter().enumerate().filter(|(_, attack)| {
            attack.facts.controller == controller && attack.facts.has_type(CardType::Creature)
                && if matches!(subject, AttackSubject::TwoLegendaryAttackers) {
                    attack.facts.legendary
                } else {
                    attack.facts.keywords.contains(&crate::game::artifacts::Keyword::Flying)
                }
        });
        return Ok(qualifying.next().is_some_and(|(index, row)|
            index == member as usize && row.facts.reference == attacker) && qualifying.next().is_some());
    }
    if *subject == AttackSubject::OpponentAttackRecipientGroup {
        let Some(decl) = event_kind(state, declaration).and_then(attack_declaration) else {
            return Ok(false);
        };
        let Some(row) = decl.members.get(member as usize) else {
            return Err(EventError::Invalid("attack member index out of bounds"));
        };
        let recipient = row.recipient;
        return Ok(row.facts.reference == attacker
            && recipient.defending_player() != controller
            && defends_player_or_walker(recipient, recipient.defending_player())
            && row.facts.has_type(CardType::Creature)
            && !decl.members[..member as usize].iter().any(|prior| {
                prior.recipient == recipient && prior.facts.has_type(CardType::Creature)
            }));
    }
    if let AttackSubject::QualifiedDeclaration { predicate, .. }
        | AttackSubject::QualifiedPlayerOrPlaneswalker { predicate } = subject
    {
        let Some(decl) = event_kind(state, declaration).and_then(attack_declaration) else {
            return Ok(false);
        };
        let Some(row) = decl.members.get(member as usize) else {
            return Err(EventError::Invalid("attack member index out of bounds"));
        };
        if decl.active != controller || row.facts.reference != attacker {
            return Ok(false);
        }
        let minimum = match subject {
            AttackSubject::QualifiedDeclaration { minimum, .. } => *minimum,
            AttackSubject::QualifiedPlayerOrPlaneswalker { .. } => {
                if !matches!(row.recipient, AttackRecipient::Player(_)
                    | AttackRecipient::Object(combat::AttackedObject {
                        permanent: combat::AttackedPermanent {
                            kind: combat::AttackedPermanentKind::Planeswalker, ..
                        }, ..
                    }))
                {
                    return Ok(false);
                }
                1
            }
            _ => unreachable!("qualified attack subject"),
        };
        let per_recipient = matches!(subject, AttackSubject::QualifiedPlayerOrPlaneswalker { .. });
        let relative = MatchContext { controller, source: Some(source) };
        let qualifies = |candidate: &DeclaredAttack| {
            candidate.facts.controller == controller
                && (!per_recipient || candidate.recipient == row.recipient)
                && matches(&candidate.facts, predicate, relative)
        };
        return Ok(qualifies(row)
            && !decl.members[..member as usize].iter().any(qualifies)
            && decl.members.iter().filter(|other| qualifies(other)).count() >= minimum as usize);
    }
    if let AttackSubject::QualifiedPlayerBatch { predicate } = subject {
        let Some(decl) = event_kind(state, declaration).and_then(attack_declaration) else {
            return Ok(false);
        };
        let Some(row) = decl.members.get(member as usize) else {
            return Err(EventError::Invalid("attack member index out of bounds"));
        };
        if row.facts.reference != attacker || !matches!(row.recipient, AttackRecipient::Player(_)) {
            return Ok(false);
        }
        let relative = MatchContext { controller, source: Some(source) };
        // Token status is sealed separately from CharacteristicFacts. A missing
        // historical bit cannot establish either a token or a nontoken match.
        let mut filter = predicate.clone();
        let token = filter.token.take();
        let qualifies = |candidate: &DeclaredAttack| {
            candidate.recipient == row.recipient
                && candidate.facts.controller == controller
                && token.is_none_or(|required| candidate.token == Some(required))
                && matches(&candidate.facts, &filter, relative)
        };
        // A nonmatching earlier attacker must not consume this player's trigger.
        return Ok(qualifies(row) && !decl.members[..member as usize].iter().any(qualifies));
    }
    if let AttackSubject::PlayerAttacked {
        attacker: attacker_filter,
        defender: defender_filter,
        min_attackers,
        per_player,
    } = subject
    {
        let Some(decl) = event_kind(state, declaration).and_then(attack_declaration) else {
            return Ok(false);
        };
        let Some(row) = decl.members.get(member as usize) else {
            return Err(EventError::Invalid("attack member index out of bounds"));
        };
        if *defender_filter == PlayerAttackedDefender::ControllerOrPlaneswalker {
            let qualifies = |candidate: &DeclaredAttack| {
                candidate.facts.controller == decl.active && decl.active != controller
                    && defends_player_or_walker(candidate.recipient, controller)
            };
            return Ok(row.facts.reference == attacker
                && qualifies(row)
                && !decl.members[..member as usize].iter().any(qualifies)
                && decl.members.iter().filter(|other| qualifies(other)).count() >= *min_attackers as usize);
        }
        let matches_member = |candidate: &DeclaredAttack| -> bool {
            let AttackRecipient::Player(defending_player) = candidate.recipient else {
                return false;
            };
            let attacker_ok = match attacker_filter {
                PlayerAttackedAttacker::Any => true,
                PlayerAttackedAttacker::Controller => candidate.facts.controller == controller,
                PlayerAttackedAttacker::Opponent => candidate.facts.controller != controller,
            };
            if !attacker_ok {
                return false;
            }
            let defender_ok = match defender_filter {
                PlayerAttackedDefender::ControllerOrPlaneswalker => false,
                PlayerAttackedDefender::AnyPlayer => true,
                PlayerAttackedDefender::InitiativeHolder =>
                    super::initiative::holder_at(state, declaration) == Some(defending_player),
                PlayerAttackedDefender::Controller => defending_player == controller,
                PlayerAttackedDefender::OpponentWithMoreLife
                | PlayerAttackedDefender::Opponent => defending_player != controller,
                PlayerAttackedDefender::AttachedPlayer => matches!(
                    state.object(source).ok().and_then(|card| card.attached_to),
                    Some(AttachmentTarget::Player(attached)) if attached == defending_player
                ),
            };
            if !defender_ok {
                return false;
            }
            let attacking_count = decl
                .members
                .iter()
                .filter(|other| {
                    other.recipient == AttackRecipient::Player(defending_player)
                        && other.facts.controller == candidate.facts.controller
                })
                .count();
            attacking_count >= *min_attackers as usize
        };
        if !matches_member(row) {
            return Ok(false);
        }
        let AttackRecipient::Player(defending_player) = row.recipient else {
            return Ok(false);
        };
        // CR 508.2 / CR 508.3b: fire once per (attacking player, defending player)
        // pair when `per_player` is true, or once per declaration otherwise.
        let prior_duplicate = decl.members[..member as usize].iter().any(|prior| {
            if *per_player {
                prior.recipient == AttackRecipient::Player(defending_player)
                    && prior.facts.controller == row.facts.controller
                    && matches_member(prior)
            } else {
                matches_member(prior)
            }
        });
        return Ok(!prior_duplicate);
    }
    if let AttackSubject::PlayerAttacks {
        attacker: attacker_filter,
        min_attackers,
    } = subject
    {
        let Some(decl) = event_kind(state, declaration).and_then(attack_declaration) else {
            return Ok(false);
        };
        let Some(row) = decl.members.get(member as usize) else {
            return Err(EventError::Invalid("attack member index out of bounds"));
        };
        let matches_member = |candidate: &DeclaredAttack| -> bool {
            let attacker_ok = match attacker_filter {
                PlayerAttackedAttacker::Any => true,
                PlayerAttackedAttacker::Controller => candidate.facts.controller == controller,
                PlayerAttackedAttacker::Opponent => candidate.facts.controller != controller,
            };
            if !attacker_ok {
                return false;
            }
            let attacking_count = decl
                .members
                .iter()
                .filter(|other| other.facts.controller == candidate.facts.controller)
                .count();
            attacking_count >= *min_attackers as usize
        };
        if !matches_member(row) {
            return Ok(false);
        }
        // CR 508.3c / CR 508.3d: fire exactly once per declaration for the
        // attacking player regardless of recipient kind (player/planeswalker/battle).
        let prior_duplicate = decl.members[..member as usize]
            .iter()
            .any(|prior| prior.facts.controller == row.facts.controller && matches_member(prior));
        return Ok(!prior_duplicate);
    }
    if let AttackSubject::ControlledFirstCombat { minimum } = subject {
        let Some(decl) = event_kind(state, declaration).and_then(attack_declaration) else {
            return Ok(false);
        };
        let Some(row) = decl.members.get(member as usize) else {
            return Err(EventError::Invalid("attack member index out of bounds"));
        };
        if row.facts.controller != controller || decl.members.len() < usize::from(*minimum) {
            return Ok(false);
        }
        if !is_first_combat_phase_at_event(state, declaration) {
            return Ok(false);
        }
        // Cardinality::OneOrMore: fire exactly once per declaration for `controller`.
        let prior_duplicate = decl.members[..member as usize]
            .iter()
            .any(|prior| prior.facts.controller == controller);
        return Ok(!prior_duplicate);
    }
    if matches!(subject, AttackSubject::AttackingAttachedPlayer) {
        let Some(decl) = event_kind(state, declaration).and_then(attack_declaration) else {
            return Ok(false);
        };
        let Some(row) = decl.members.get(member as usize) else {
            return Err(EventError::Invalid("attack member index out of bounds"));
        };
        let AttackRecipient::Player(defending_player) = row.recipient else {
            return Ok(false);
        };
        // CR 508.2: fires once per creature attacking enchanted player (no player dedup).
        return Ok(matches!(
            state.object(source).ok().and_then(|card| card.attached_to),
            Some(AttachmentTarget::Player(attached)) if attached == defending_player
        ));
    }
    if matches!(subject, AttackSubject::SourceOrControlledCommanderAlone) {
        let Some(decl) = event_kind(state, declaration).and_then(attack_declaration) else {
            return Ok(false);
        };
        if decl.members.len() != 1 {
            return Ok(false);
        }
        let Some(row) = decl.members.get(member as usize) else {
            return Err(EventError::Invalid("attack member index out of bounds"));
        };
        let is_own_commander = row.facts.controller == controller
            && row
                .commander
                .is_some_and(|designation| designation.owner == controller);
        return Ok(attacker == source || is_own_commander);
    }
    if matches!(
        subject,
        AttackSubject::AttachedCreature
            | AttackSubject::AttachedAttackingAlone
            | AttackSubject::AttachedFirstCombat
            | AttackSubject::AttachedWithMinAttackers { .. }
    ) {
        let decl = event_kind(state, declaration).and_then(attack_declaration);
        if matches!(subject, AttackSubject::AttachedAttackingAlone)
            && !decl.is_some_and(|d| d.members.len() == 1)
        {
            return Ok(false);
        }
        if let AttackSubject::AttachedWithMinAttackers { minimum } = subject
            && !decl.is_some_and(|d| d.members.len() >= usize::from(*minimum))
        {
            return Ok(false);
        }
        if matches!(subject, AttackSubject::AttachedFirstCombat)
            && !is_first_combat_phase_at_event(state, declaration)
        {
            return Ok(false);
        }
        let attached_to = state.object(source).ok().and_then(|card| card.attached_to);
        let equipment_match = decl
            .and_then(|d| d.members.get(member as usize))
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
        AttackSubject::SourceFirstAttackAtMostLife => {
            Ok(is_first_source_declared_attack_at_event(state, declaration, source)
                && super::combat_observers::defending_player_has_most_life(state, declaration, member)?)
        }
        AttackSubject::SourceAttackingMostLife => {
            super::combat_observers::defending_player_has_most_life(state, declaration, member)
        }
        AttackSubject::SourceAttackingOpponentWithMostLife => {
            let Some(decl) = event_kind(state, declaration).and_then(attack_declaration) else {
                return Ok(false);
            };
            let Some(row) = decl.members.get(member as usize) else {
                return Err(EventError::Invalid("attack member index out of bounds"));
            };
            let AttackRecipient::Player(defender) = row.recipient else {
                return Ok(false);
            };
            if defender == controller {
                return Ok(false);
            }
            let defender_player = state.player(defender)?;
            if !defender_player.in_game {
                return Ok(false);
            }
            let mut max_life: Option<i32> = None;
            for seat in state.live_seats() {
                if seat == controller {
                    continue;
                }
                let life = state.player(seat)?.life;
                max_life = Some(max_life.map_or(life, |current| current.max(life)));
            }
            Ok(max_life == Some(defender_player.life))
        }
        AttackSubject::SourceWithStrongerCoAttacker => {
            super::combat_observers::has_stronger_co_attacker(state, declaration, attacker)
        }
        AttackSubject::SourceWithMinTotalPower { minimum } => {
            let Some(decl) = event_kind(state, declaration).and_then(attack_declaration) else {
                return Ok(false);
            };
            if !decl
                .members
                .iter()
                .any(|row| row.facts.reference == attacker)
            {
                return Ok(false);
            }
            let mut total_power = 0i64;
            for row in &decl.members {
                if row.facts.controller != controller {
                    continue;
                }
                let Some(power) = row.facts.power else {
                    return Ok(false);
                };
                total_power = total_power
                    .checked_add(i64::from(power))
                    .ok_or(EventError::Invalid("attack total power overflow"))?;
            }
            Ok(total_power >= i64::from(*minimum))
        }
        AttackSubject::SourceFirstDeclaredAttackThisTurn => {
            Ok(is_first_source_declared_attack_at_event(
                state,
                declaration,
                source,
            ))
        }
        AttackSubject::SelfWithLegendaryCoAttacker => {
            let Some(decl) = event_kind(state, declaration).and_then(attack_declaration) else {
                return Ok(false);
            };
            Ok(decl.members.iter().any(|row| {
                row.facts.reference != source
                    && row.facts.controller == controller
                    && row.facts.legendary
                    && row.facts.has_type(CardType::Creature)
            }))
        }
        AttackSubject::SelfWithoutOtherControlledSubtype { subtype } => {
            Ok(!has_other_controlled_subtype(
                state, catalog, source, controller, subtype,
            )?)
        }
        _ => Ok(false),
    }
}

fn state_attack_subscription<'e>(
    state: &State,
    catalog: &Catalog,
    declaration: EventId,
    member: u32,
    attacker: ObjectRef,
    source: ObjectRef,
    controller: SeatId,
    event: &'e TriggerEvent,
) -> Result<Option<&'e super::Subscription>, EventError> {
    for subscription in event.subscriptions() {
        if subscription.source != super::SourceRoster::Battlefield {
            continue;
        }
        if let super::Timing::Attack {
            subject:
                subject @ (AttackSubject::AttachedCreature
                | AttackSubject::SourceOrAttachedCreature
                | AttackSubject::SealedAttachedCreature
                | AttackSubject::AttachedAttackingAlone
                | AttackSubject::SourceAttackingMostLife
                | AttackSubject::SourceFirstAttackAtMostLife
                | AttackSubject::SourceAttackingOpponentWithMostLife
                | AttackSubject::SourceWithStrongerCoAttacker
                | AttackSubject::SourceWithMinTotalPower { .. }
                | AttackSubject::ControlledFirstCombat { .. }
                | AttackSubject::AttachedFirstCombat
                | AttackSubject::SourceFirstDeclaredAttackThisTurn
                | AttackSubject::AttackingAttachedPlayer
                | AttackSubject::AttachedWithMinAttackers { .. }
                | AttackSubject::SelfWithLegendaryCoAttacker
                | AttackSubject::SourceOrControlledCommanderAlone
                | AttackSubject::SelfWithoutOtherControlledSubtype { .. }
                | AttackSubject::TwoLegendaryAttackers | AttackSubject::TwoFlyingAttackers
                | AttackSubject::QualifiedPlayerBatch { .. }
                | AttackSubject::QualifiedDeclaration { .. }
                | AttackSubject::QualifiedPlayerOrPlaneswalker { .. }
                | AttackSubject::OpponentAttackRecipientGroup
                | AttackSubject::PlayerAttacked { .. }
                | AttackSubject::PlayerAttacks { .. }),
        } = &subscription.timing
            && matches_attack_subject_in_state(
                state,
                catalog,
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

fn increment_exceeds_size(spent: [u32; 6], power: Option<i32>, toughness: Option<i32>) -> bool {
    let paid = spent.into_iter().map(i64::from).sum::<i64>();
    power.is_some_and(|n| paid > i64::from(n)) || toughness.is_some_and(|n| paid > i64::from(n))
}

fn increment_holds(
    read: &crate::game::layers::CharacteristicRead<'_>,
    source: ObjectRef,
    spent: [u32; 6],
) -> Result<bool, EventError> {
    let Some(current) = read.current(source).map_err(facts_error)? else {
        return Ok(false);
    };
    Ok(current.zone == Zone::Battlefield && increment_exceeds_size(spent, current.power, current.toughness))
}

#[allow(clippy::too_many_arguments)]
fn matches_spell_cast_event_base(
    state: &State,
    read: &crate::game::layers::CharacteristicRead<'_>,
    origin: Zone,
    kicker_paid: bool,
    spent: [u32; 6],
    spent_sources: &[crate::game::state::SpentManaPortion],
    targets: &[crate::game::wire::Target],
    facts: &CharacteristicFacts,
    timing: &super::Timing,
    trigger_source: ObjectRef,
    trigger_controller: SeatId,
) -> Result<bool, EventError> {
    let super::Timing::SpellCast {
        subject,
        predicate,
        from_zone,
        exclude_from_zone,
        creature_target_controllers,
        kicked,
        matches_source_chosen_color,
        creature_target_controlled_by_source,
        increment_paid_mana_exceeds_source_size,
        zero_mana_spent,
        no_colored_mana_spent,
        paid_with_treasure_mana,
        matches_source_chosen_creature_type,
        has_adventure,
        min_mana_spent,
        cast_mana_value_matches_source_counter,
        cast_mana_value_exceeds_source_controller_experience,
        opposing_noncreature_cast_below_source_power,
        cast_paid_mana_exceeds_source_power,
        source_attacking_at_controller_cast,
        controller_cast_creature_spell_power_min,
        ..
    } = timing
    else {
        return Ok(false);
    };
    if *increment_paid_mana_exceeds_source_size
        && (facts.controller != trigger_controller || !increment_holds(read, trigger_source, spent)?)
    {
        return Ok(false);
    }
    let base_matches = if super::subscriptions::matches_spell_cast_base_with_state(
        state,
        read.catalog(),
        timing,
        trigger_source,
        trigger_controller,
        facts,
    ) {
        true
    } else if state.object(facts.reference).is_err()
        && let Some(owner_rel) = predicate.owner
        && owner_rel != crate::game::artifacts::object_predicate::SeatRelation::Any
        && subject.matches(trigger_source, facts.reference)
        && let Some(owner) = state.card(facts.reference.id).map(|card| card.owner)
    {
        let owner_ok = match owner_rel {
            crate::game::artifacts::object_predicate::SeatRelation::Any => true,
            crate::game::artifacts::object_predicate::SeatRelation::ContextController => {
                owner == trigger_controller
            }
            crate::game::artifacts::object_predicate::SeatRelation::Opponent => {
                owner != trigger_controller
            }
            crate::game::artifacts::object_predicate::SeatRelation::SourceOwner => state
                .object(trigger_source)
                .is_ok_and(|src| owner == src.owner),
            crate::game::artifacts::object_predicate::SeatRelation::TargetPlayer => false,
        };
        if !owner_ok {
            false
        } else {
            let mut stripped = predicate.clone();
            stripped.owner = None;
            let relative = MatchContext {
                controller: trigger_controller,
                source: Some(trigger_source),
            };
            matches(facts, &stripped, relative)
        }
    } else {
        false
    };
    if !base_matches {
        return Ok(false);
    }
    if let Some(expected) = from_zone
        && origin != *expected
    {
        return Ok(false);
    }
    if let Some(excluded) = exclude_from_zone
        && origin == *excluded
    {
        return Ok(false);
    }
    if *kicked && !kicker_paid {
        return Ok(false);
    }
    if *matches_source_chosen_color
        && !state
            .chosen_color(trigger_source)
            .is_some_and(|c| facts.colors.contains(&c))
    {
        return Ok(false);
    }
    if *matches_source_chosen_creature_type
        && !state.chosen_creature_type(trigger_source).is_some_and(|chosen| {
            facts
                .subtypes
                .iter()
                .any(|subtype| subtype.eq_ignore_ascii_case(chosen))
                || facts.all_creature_types
        })
    {
        return Ok(false);
    }
    if *has_adventure
        && !state
            .card(facts.reference.id)
            .and_then(|card| read.catalog().card(&card.definition))
            .is_some_and(|def| def.layout == crate::game::artifacts::CardLayout::Adventure)
    {
        return Ok(false);
    }
    if let Some(min) = min_mana_spent {
        let total = spent.iter().fold(0u32, |acc, &n| acc.saturating_add(n));
        if total < *min {
            return Ok(false);
        }
    }
    if *source_attacking_at_controller_cast
        && (facts.controller != trigger_controller || !state.combat.is_attacking(trigger_source))
    {
        return Ok(false);
    }
    if *opposing_noncreature_cast_below_source_power {
        if facts.controller == trigger_controller || facts.has_type(CardType::Creature) {
            return Ok(false);
        }
        let Some(mv) = facts.mana_value else {
            return Ok(false);
        };
        let Some(src_power) = read
            .current(trigger_source)
            .map_err(facts_error)?
            .and_then(|f| f.power)
        else {
            return Ok(false);
        };
        if i64::from(mv) >= i64::from(src_power) {
            return Ok(false);
        }
    }
    if *cast_paid_mana_exceeds_source_power {
        if facts.controller != trigger_controller {
            return Ok(false);
        }
        let paid_total = spent.iter().fold(0u32, |acc, &n| acc.saturating_add(n));
        let Some(src_power) = read
            .current(trigger_source)
            .map_err(facts_error)?
            .and_then(|f| f.power)
        else {
            return Ok(false);
        };
        if i64::from(paid_total) <= i64::from(src_power) {
            return Ok(false);
        }
    }
    if *cast_mana_value_exceeds_source_controller_experience {
        let Some(mv) = facts.mana_value else {
            return Ok(false);
        };
        let Ok(exp) = state.player_experience(trigger_controller) else {
            return Ok(false);
        };
        if mv <= exp {
            return Ok(false);
        }
    }
    if let Some(counter_name) = cast_mana_value_matches_source_counter {
        let Some(mv) = facts.mana_value else {
            return Ok(false);
        };
        let Ok(count) = state.counter_count(trigger_source, counter_name) else {
            return Ok(false);
        };
        if mv != count {
            return Ok(false);
        }
    }
    if let Some(min_power) = controller_cast_creature_spell_power_min {
        if facts.controller != trigger_controller
            || !facts.has_type(CardType::Creature)
            || facts
                .power
                .is_none_or(|p| i64::from(p) < i64::from(*min_power))
        {
            return Ok(false);
        }
    }
    if *zero_mana_spent && !spent.iter().all(|&n| n == 0) {
        return Ok(false);
    }
    // ManaColor indices 0..5 are White, Blue, Black, Red, Green; index 5 is Colorless.
    if *no_colored_mana_spent && !spent[..5].iter().all(|&n| n == 0) {
        return Ok(false);
    }
    if *paid_with_treasure_mana {
        let used_treasure = spent_sources.iter().any(|portion| {
            portion.production_event.is_some_and(|prod_event| {
                super::mana_production::mana_was_produced_by_treasure(
                    state,
                    prod_event,
                    portion.source,
                ) == Some(true)
            })
        });
        if !used_treasure {
            return Ok(false);
        }
    }
    if *creature_target_controllers {
        let mut has_creature_target = false;
        for target in targets {
            if let crate::game::wire::Target::Object { object } = target {
                let is_creature = if let Some(target_facts) = read.current(*object).map_err(facts_error)? {
                    target_facts.zone == Zone::Battlefield
                        && target_facts.has_type(CardType::Creature)
                } else {
                    state
                        .events
                        .departures
                        .get(*object)
                        .and_then(|receipt| receipt.effective())
                        .is_some_and(|target_facts| target_facts.has_type(CardType::Creature))
                };
                if is_creature {
                    has_creature_target = true;
                    break;
                }
            }
        }
        if !has_creature_target {
            return Ok(false);
        }
    }
    if *creature_target_controlled_by_source {
        let mut has_controlled_creature_target = false;
        for target in targets {
            if let crate::game::wire::Target::Object { object } = target {
                let is_controlled_creature =
                    if let Some(target_facts) = read.current(*object).map_err(facts_error)? {
                        target_facts.zone == Zone::Battlefield
                            && target_facts.has_type(CardType::Creature)
                            && target_facts.controller == trigger_controller
                    } else {
                        state
                            .events
                            .departures
                            .get(*object)
                            .and_then(|receipt| receipt.effective())
                            .is_some_and(|target_facts| {
                                target_facts.has_type(CardType::Creature)
                                    && target_facts.controller == trigger_controller
                            })
                    };
                if is_controlled_creature {
                    has_controlled_creature_target = true;
                    break;
                }
            }
        }
        if !has_controlled_creature_target {
            return Ok(false);
        }
    }
    Ok(true)
}

/// Inspect the printed face selected by a committed cast. A card's current
/// zone or later face, and whether the chosen value was zero, are irrelevant.
pub(crate) fn cast_has_printed_x(catalog: &Catalog, ability: &str) -> bool {
    catalog.face_for_ability(ability).and_then(|face| face.spell_ability())
        .and_then(|spell| spell.costs.as_ref())
        .is_some_and(|cost| cost.x_units > 0
            || cost.extended_mana.as_ref().is_some_and(|mana| mana.x_count > 0))
}

fn matches_spell_cast_in_state(
    state: &State,
    read: &crate::game::layers::CharacteristicRead<'_>,
    event: EventId,
    timing: &super::Timing,
    trigger_source: ObjectRef,
    trigger_controller: SeatId,
) -> Result<bool, EventError> {
    let super::Timing::SpellCast {
        qualified_spell_cast_number,
        qualified_spell_cast_number_ne,
        caster_x_cost_spell_number,
        has_x_cost,
        own_turn,
        off_turn,
        phases,
        ..
    } = timing
    else {
        return Ok(false);
    };
    let Some(EventKind::SpellCast {
        seat,
        ability,
        origin,
        kicker_paid,
        spent,
        spent_sources,
        targets,
        facts: Some(facts),
        ..
    }) = event_kind_at(state, event)
    else {
        return Ok(false);
    };
    if *has_x_cost && !cast_has_printed_x(read.catalog(), ability) {
        return Ok(false);
    }
    if !matches_spell_cast_event_base(
        state,
        read,
        *origin,
        *kicker_paid,
        *spent,
        spent_sources,
        targets,
        facts,
        timing,
        trigger_source,
        trigger_controller,
    )? {
        return Ok(false);
    }
    if *own_turn || *off_turn || !phases.is_empty() {
        let Some(target_time) = super::event_time(state, event) else {
            return Ok(false);
        };
        if *own_turn || *off_turn {
            let active = target_time
                .active_player
                .unwrap_or_else(|| active_player(state));
            if *own_turn && active != trigger_controller {
                return Ok(false);
            }
            if *off_turn && active == trigger_controller {
                return Ok(false);
            }
        }
        if !phases.is_empty() && !phases.contains(&target_time.phase) {
            return Ok(false);
        }
    }
    if qualified_spell_cast_number.is_some()
        || qualified_spell_cast_number_ne.is_some()
        || caster_x_cost_spell_number.is_some()
    {
        if *qualified_spell_cast_number == Some(0)
            || *qualified_spell_cast_number_ne == Some(0)
            || *caster_x_cost_spell_number == Some(0)
        {
            return Ok(false);
        }
        let count = if let Some(target_time) = super::event_time(state, event) {
            let turn_sequence = target_time.turn_sequence;
            let mut total = 1usize;
            for row in super::journal(state).iter().take_while(|row| row.id < event) {
                if super::event_time(state, row.id)
                    .is_none_or(|ts| ts.turn_sequence != turn_sequence)
                {
                    continue;
                }
                if let EventKind::SpellCast {
                    seat: cast_seat,
                    ability: cast_ability,
                    origin: cast_origin,
                    kicker_paid: cast_kicked,
                    spent: cast_spent,
                    spent_sources: cast_spent_sources,
                    targets: cast_targets,
                    facts: Some(cast_facts),
                    ..
                } = &row.kind
                    && *cast_seat == *seat
                    && (!*has_x_cost || cast_has_printed_x(read.catalog(), cast_ability))
                    && matches_spell_cast_event_base(
                        state,
                        read,
                        *cast_origin,
                        *cast_kicked,
                        *cast_spent,
                        cast_spent_sources,
                        cast_targets,
                        cast_facts,
                        timing,
                        trigger_source,
                        trigger_controller,
                    )?
                {
                    total = total.saturating_add(1);
                }
            }
            total
        } else {
            let mut turn_count = 0usize;
            for row in super::journal(state).iter().take_while(|row| row.id < event) {
                if matches!(
                    row.kind,
                    EventKind::Scheduler(SchedulerEvent::TurnBegan { .. })
                ) {
                    turn_count = 0;
                } else if let EventKind::SpellCast {
                    seat: cast_seat,
                    ability: cast_ability,
                    origin: cast_origin,
                    kicker_paid: cast_kicked,
                    spent: cast_spent,
                    spent_sources: cast_spent_sources,
                    targets: cast_targets,
                    facts: Some(cast_facts),
                    ..
                } = &row.kind
                    && *cast_seat == *seat
                    && (!*has_x_cost || cast_has_printed_x(read.catalog(), cast_ability))
                    && matches_spell_cast_event_base(
                        state,
                        read,
                        *cast_origin,
                        *cast_kicked,
                        *cast_spent,
                        cast_spent_sources,
                        cast_targets,
                        cast_facts,
                        timing,
                        trigger_source,
                        trigger_controller,
                    )?
                {
                    turn_count = turn_count.saturating_add(1);
                }
            }
            turn_count.saturating_add(1)
        };
        let count_u32 = u32::try_from(count).ok();
        if let Some(expected) = qualified_spell_cast_number
            && count_u32 != Some(*expected)
        {
            return Ok(false);
        }
        if let Some(excluded) = qualified_spell_cast_number_ne
            && count_u32 == Some(*excluded)
        {
            return Ok(false);
        }
        if let Some(expected) = caster_x_cost_spell_number
            && count_u32 != Some(*expected)
        {
            return Ok(false);
        }
    }
    Ok(true)
}

fn state_spell_cast_subscription<'e>(
    state: &State,
    read: &crate::game::layers::CharacteristicRead<'_>,
    event: EventId,
    source: ObjectRef,
    controller: SeatId,
    roster: super::SourceRoster,
    trigger_event: &'e TriggerEvent,
) -> Result<Option<&'e super::Subscription>, EventError> {
    for subscription in trigger_event.subscriptions() {
        if subscription.source == roster
            && matches!(subscription.timing, super::Timing::SpellCast { .. })
            && matches_spell_cast_in_state(
                state,
                read,
                event,
                &subscription.timing,
                source,
                controller,
            )?
        {
            return Ok(Some(subscription));
        }
    }
    Ok(None)
}

#[allow(clippy::too_many_arguments)]
fn step_matches_in_state(
    state: &State,
    read: &crate::game::layers::CharacteristicRead<'_>,
    allow_attached_step: bool,
    subscription: &super::Subscription,
    observer: Observer,
    event: EventId,
    turn: u64,
    active: SeatId,
    actual: Step,
) -> Result<bool, EventError> {
    let super::Timing::Step { step, player, .. } = &subscription.timing else {
        return Ok(false);
    };
    if *step != actual || subscription.source.zone() != observer.zone {
        return Ok(false);
    }
    match *player {
        super::StepPlayer::AttachedPermanentController { required_type } => {
            if !allow_attached_step || event.0 == 0 {
                return Ok(false);
            }
            let Ok(source_card) = state.object(observer.source) else {
                return Ok(false);
            };
            let Some(AttachmentTarget::Object(host)) = source_card.attached_to else {
                return Ok(false);
            };
            let Ok(host_card) = state.object(host) else {
                return Ok(false);
            };
            if host_card.zone != Zone::Battlefield
                || host_card.phased_out
                || host_card.controller != active
            {
                return Ok(false);
            }
            if let Some(expected_type) = required_type {
                let Some(facts) = read.current(host).map_err(facts_error)? else {
                    return Ok(false);
                };
                if !facts.has_type(expected_type) {
                    return Ok(false);
                }
            }
            Ok(true)
        }
        super::StepPlayer::AttachedPlayer => {
            if !allow_attached_step || event.0 == 0 {
                return Ok(false);
            }
            let Ok(source_card) = state.object(observer.source) else {
                return Ok(false);
            };
            Ok(source_card.zone == Zone::Battlefield
                && !source_card.phased_out
                && source_card.attached_to == Some(AttachmentTarget::Player(active)))
        }
        super::StepPlayer::ChosenOpponent => {
            if !allow_attached_step || event.0 == 0 {
                return Ok(false);
            }
            let Ok(source_card) = state.object(observer.source) else {
                return Ok(false);
            };
            Ok(source_card.zone == Zone::Battlefield
                && !source_card.phased_out
                && active != observer.controller
                && state.player(active).is_ok_and(|player| player.in_game)
                && state.chosen_opponent(observer.source) == Some(active))
        }
        _ => Ok(
            match_actual_step_in_state(state, subscription, observer, event, turn, active, actual)?
                .is_some(),
        ),
    }
}

fn is_first_matching_attack_member(
    state: &State,
    catalog: &Catalog,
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
            !Occurrence::Attack(prior, prior_idx as u32, total).matches_subscription_with_state(
                Some(state),
                Some(catalog),
                subscription,
                source,
                controller,
            )
        })
}

/// A blocker that blocks multiple creatures has still blocked only once.
/// Source-specific "becomes blocked" triggers remain keyed by the source.
fn block_occurrence_member(subject: BlockSubject, source: ObjectRef, row: &DeclaredBlockPair) -> ObjectRef {
    match subject {
        BlockSubject::Any | BlockSubject::Controlled | BlockSubject::ControlledWithKeyword { .. } => row.blocker,
        _ => source,
    }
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
        BlockSubject::ControlledWithKeyword { keyword } => row
            .blocker_facts
            .as_ref()
            .is_some_and(|facts| {
                facts.controller == observer_controller && facts.has_keyword(keyword)
            }),
        BlockSubject::AttachedBlocker => {
            row.equipment.iter().any(|link| {
                link.equipment == observer
                    && link.controller == observer_controller
                    && link.wearer == row.blocker
            }) || matches!(attached_to, Some(AttachmentTarget::Object(target)) if target == row.blocker)
        }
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

/// Match a `Timing::BecomesBlocked` subscription strictly against the blocked
/// attacker in a `DeclaredBlockPair` (CR 509.1h).
fn matches_becomes_blocked_subject_row(
    subject: super::BecomesBlockedSubject,
    observer: ObjectRef,
    observer_controller: SeatId,
    attached_to: Option<AttachmentTarget>,
    row: &DeclaredBlockPair,
) -> bool {
    match subject {
        super::BecomesBlockedSubject::Source => row.attacker == observer,
        super::BecomesBlockedSubject::Controlled => row
            .attacker_facts
            .as_ref()
            .is_some_and(|facts| facts.controller == observer_controller),
        super::BecomesBlockedSubject::AttachedCreature => {
            let equipment_match = row.equipment.iter().any(|link| {
                link.equipment == observer
                    && link.controller == observer_controller
                    && link.wearer == row.attacker
            });
            equipment_match || matches!(attached_to, Some(AttachmentTarget::Object(target)) if target == row.attacker)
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
) -> Result<Option<(&'a CardDefinition, crate::game::artifacts::LiveAbilityPrograms<'a>)>, EventError> {
    if card.face_down || card.phased_out {
        return Ok(None);
    }
    source_programs(read, catalog, card)
}

/// Resolve trigger source programs for a roster zone that explicitly supports
/// non-battlefield observation (`Zone::Graveyard`, or `Zone::Command` under
/// schema-v6). Battlefield sources still go through `source_programs`
/// (`layers::active_source_abilities`, including ability-loss checks);
/// graveyard and v6 command sources mirror `events::zone`'s lookup and exclude
/// face-down, phased-out, mismatched-zone, and synthetic tokens.
fn observer_programs<'a>(
    state: &State,
    read: &crate::game::layers::CharacteristicRead<'a>,
    catalog: &'a Catalog,
    card: &crate::game::state::Card,
    zone: Zone,
) -> Result<Option<(&'a CardDefinition, crate::game::artifacts::LiveAbilityPrograms<'a>)>, EventError> {
    if card.zone != zone || card.face_down || card.phased_out {
        return Ok(None);
    }
    if zone == Zone::Battlefield {
        return source_programs(read, catalog, card);
    }
    if zone == Zone::Graveyard {
        if catalog.schema_version() >= 6 {
            if state.synthetic_token_form(card.reference()).is_some() {
                return Ok(None);
            }
            return Ok(catalog
                .card(&card.definition)
                .map(|definition| (definition, crate::game::artifacts::LiveAbilityPrograms::single(&definition.abilities))));
        }
        let definition = catalog.card(&card.definition).ok_or(EventError::Invalid(
            "trigger source has no loaded definition",
        ))?;
        return Ok(Some((definition, crate::game::artifacts::LiveAbilityPrograms::single(&definition.abilities))));
    }
    if zone == Zone::Command {
        if catalog.schema_version() < 6 || state.synthetic_token_form(card.reference()).is_some() {
            return Ok(None);
        }
        return Ok(catalog
            .card(&card.definition)
            .map(|definition| (definition, crate::game::artifacts::LiveAbilityPrograms::single(&definition.abilities))));
    }
    Ok(None)
}

fn dies_observer_eligible(
    card_zone: Zone,
    scan_zone: Zone,
    face_down: bool,
    phased_out: bool,
    roster: super::SourceRoster,
    filter: &crate::game::events::death_observers::DiesObserverFilter,
) -> bool {
    if card_zone != scan_zone || face_down || phased_out || roster.zone() != scan_zone {
        return false;
    }
    if scan_zone == Zone::Graveyard
        && matches!(
            filter.subject,
            crate::game::events::death_observers::DiesSubjectFilter::AttachedToSource
                | crate::game::events::death_observers::DiesSubjectFilter::SelfIncarnation
        )
    {
        return false;
    }
    true
}

pub(super) fn source_programs<'a>(
    read: &crate::game::layers::CharacteristicRead<'a>,
    catalog: &'a Catalog,
    card: &crate::game::state::Card,
) -> Result<Option<(&'a CardDefinition, crate::game::artifacts::LiveAbilityPrograms<'a>)>, EventError> {
    if catalog.schema_version() >= 6 {
        return Ok(crate::game::layers::active_source_abilities(read, card.reference())
            .map_err(facts_error)?
            .map(|active| (active.registry_owner, active.programs)));
    }
    let definition = catalog.card(&card.definition).ok_or(EventError::Invalid(
        "trigger source has no loaded definition",
    ))?;
    Ok(Some((definition, crate::game::artifacts::LiveAbilityPrograms::single(&definition.abilities))))
}

fn source_trigger_enabled(
    state: &State,
    catalog: &Catalog,
    card: &crate::game::state::Card,
    programs: crate::game::artifacts::LiveAbilityPrograms<'_>,
    ability_id: &str,
) -> Result<bool, EventError> {
    for program in programs {
        if let AbilityKind::ConditionalTriggerGrant { ability, condition } = &program.kind
            && ability == ability_id
        {
            return crate::game::layers::public_condition_holds(
                state, catalog, condition,
                MatchContext { controller: card.controller, source: Some(card.reference()) },
                Some(card.reference()),
            ).map_err(facts_error);
        }
    }
    Ok(true)
}

fn has_granted_trigger_body(
    granted: &[crate::game::artifacts::continuous::GrantedAbility],
) -> bool {
    granted.iter().any(|ability| {
        matches!(
            ability,
            crate::game::artifacts::continuous::GrantedAbility::Triggered {
                body: Some(_),
                ..
            }
        )
    })
}

fn ability_grants_trigger_body(ability: &AbilityDefinition) -> bool {
    match &ability.kind {
        AbilityKind::Continuous { modifier } => {
            has_granted_trigger_body(&modifier.modifier.granted_abilities)
        }
        AbilityKind::QualifiedContinuous { modifier }
        | AbilityKind::GraveyardContinuous { modifier } => {
            has_granted_trigger_body(&modifier.granted_abilities)
                || has_granted_trigger_body(&modifier.base.modifier.granted_abilities)
        }
        AbilityKind::QualifiedContinuousGroup { modifiers } => modifiers.iter().any(|modifier| {
            has_granted_trigger_body(&modifier.granted_abilities)
                || has_granted_trigger_body(&modifier.base.modifier.granted_abilities)
        }),
        _ => false,
    }
}

pub(super) fn active_granted_trigger_programs<'a>(
    read: &crate::game::layers::CharacteristicRead<'a>,
    catalog: &'a Catalog,
    card: &crate::game::state::Card,
) -> Result<Vec<AbilityDefinition>, EventError> {
    if catalog.schema_version() < 6 || card.face_down || card.phased_out {
        return Ok(Vec::new());
    }
    let state = read.state();
    let target = card.reference();
    let mut may_have_granted_trigger = state
        .continuous_effects
        .iter()
        .any(|effect| effect.grants_trigger_body_to(target));
    // Timed effects above are recipient-specific. Only the absence of
    // battlefield, graveyard and emblem grants is common to this read.
    if !may_have_granted_trigger && read.no_static_trigger_grants.get() {
        return Ok(Vec::new());
    }
    if !may_have_granted_trigger {
        for source in state.battlefield() {
            if let Some((_, programs)) = active_programs(read, catalog, source)?
                && programs.iter().any(ability_grants_trigger_body)
            {
                may_have_granted_trigger = true;
                break;
            }
        }
    }
    if !may_have_granted_trigger {
        'graveyards: for seat in state.live_seats() {
            for &id in state.objects_in(seat, Zone::Graveyard) {
                let Some(source) = state.card(id) else {
                    continue;
                };
                if source.face_down {
                    continue;
                }
                if let Some(def) = catalog.card(&source.definition)
                    && def.abilities.iter().any(|ability| {
                        matches!(&ability.kind, AbilityKind::GraveyardContinuous { .. })
                            && ability_grants_trigger_body(ability)
                    })
                {
                    may_have_granted_trigger = true;
                    break 'graveyards;
                }
            }
        }
    }
    if !may_have_granted_trigger {
        'emblems: for emblem in &state.emblems {
            let Some(emblem_def) = catalog.emblem(&emblem.emblem_id) else {
                continue;
            };
            for ability in &emblem_def.abilities {
                if !emblem.ability_ids.is_empty()
                    && !emblem.ability_ids.iter().any(|id| id == &ability.id)
                {
                    continue;
                }
                if ability_grants_trigger_body(ability) {
                    may_have_granted_trigger = true;
                    break 'emblems;
                }
            }
        }
    }
    if !may_have_granted_trigger {
        read.no_static_trigger_grants.set(true);
        return Ok(Vec::new());
    }
    crate::game::layers::active_granted_triggers(read, target).map_err(facts_error)
}

fn pack_granted_trigger_body(
    def: &AbilityDefinition,
) -> Vec<crate::game::artifacts::Operation> {
    if def.targets.is_empty() && def.target_groups.is_empty() {
        def.instructions.clone()
    } else {
        vec![crate::game::artifacts::Operation::ReflexiveTrigger {
            controller: crate::game::artifacts::RecipientRef::Controller,
            target_schema_present: !def.targets.is_empty(),
            targets: def.targets.clone(),
            target_groups: def.target_groups.clone(),
            body: def.instructions.clone(),
            paid_x_binding: false,
            mechanic_ids: Vec::new(),
        }]
    }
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
    if state.object(reference).is_ok_and(|card| card.phased_out)
        && let Some(source) = super::journal(state).iter().rev().find_map(|row| match &row.kind {
            EventKind::PermanentPhased { phased_out, attached_damage_sources, .. }
                if phased_out.contains(&reference) => Some(
                    attached_damage_sources.iter().find(|source| source.object == Some(reference)).copied()
                ),
            _ => None,
        }).flatten()
    {
        return Ok(Some(source));
    }
    Ok(state.events.departures.damage_source(reference).or(sealed))
}
pub(crate) fn optional_trigger_result_available(state: &State, source: ObjectRef, ability: &str) -> bool {
    !state.events.trigger_usage.was_used(turn(state).number, source, ability)
}

pub(crate) fn claim_optional_trigger_result(
    state: &mut State, source: ObjectRef, ability: &str,
) -> Result<bool, EventError> {
    let number = turn(state).number;
    state.events.trigger_usage.claim(UsageLimit::OncePerTurnOptionalResult, number, source, None, ability)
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
    if limit == UsageLimit::OncePerTurnOptionalResult {
        return Ok(true);
    }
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
                let printed = active_programs(&read, catalog, card)?;
                let granted = active_granted_trigger_programs(&read, catalog, card)?;
                if printed.is_none() && granted.is_empty() {
                    continue;
                }
                let printed_card_id = printed.map(|(definition, _)| definition.id.as_str());
                let printed_programs = printed.map(|(_, programs)| programs)
                    .unwrap_or_else(|| crate::game::artifacts::LiveAbilityPrograms::single(&[]));
                let reference = card.reference();
                let observer = Observer {
                    source: reference,
                    owner: card.owner,
                    controller: card.controller,
                    zone: Zone::Battlefield,
                };
                let mut matched = Vec::new();
                for (ability, is_granted) in printed_programs
                    .iter()
                    .map(|ability| (ability, false))
                    .chain(granted.iter().map(|ability| (ability, true)))
                {
                    if !is_granted
                        && let Some((definition, _)) = printed
                        && (!crate::game::layers::station_ability_active(
                            card,
                            definition,
                            &ability.id,
                        ) || !crate::game::layers::component_ability_active(
                            state,
                            card,
                            definition,
                            &ability.id,
                        ))
                    {
                        continue;
                    }
                    if !is_granted && !source_trigger_enabled(state, catalog, card, printed_programs, &ability.id)? { continue; }
                    let AbilityKind::Triggered { event: trigger_event } = &ability.kind else {
                        continue;
                    };
                    if let Some(sub) = occurrence.matching_subscription_in_with_state(
                        Some(state),
                        Some(catalog),
                        trigger_event,
                        reference,
                        card.controller,
                        super::SourceRoster::Battlefield,
                    )
                    {
                        let first_ok = match occurrence {
                            Occurrence::Attack(_, member, _)
                                if matches!(sub.timing, super::Timing::Attack { .. }) =>
                            {
                                is_first_matching_attack_member(
                                    state,
                                    catalog,
                                    event,
                                    member,
                                    sub,
                                    reference,
                                    card.controller,
                                )
                            }
                            _ => true,
                        };
                        if sub.limit == Some(UsageLimit::OncePerTurnOptionalResult)
                            && let Occurrence::CounterPlaced { subject, counter, actor, .. } = occurrence
                            && !matches!(event_kind(state, event), Some(EventKind::CounterPlaced {
                                was_creature, recipient_controller, ..
                            }) if optional_result_counter_receipt(&sub.timing, reference, card.controller,
                                subject.reference, counter, actor, *was_creature, *recipient_controller))
                        {
                            continue;
                        }
                        if first_ok
                            && condition_holds(state, catalog, sub, card.controller, Some(reference))?
                        {
                            // Expand only this observer, not the event. The receipt carries
                            // the actual post-replacement amount. A live usage limit can
                            // admit at most one discovery for this source and ability.
                            let count = match (occurrence, &sub.timing, sub.limit) {
                                (Occurrence::CounterPlaced { amount, .. },
                                 super::Timing::CounterPlaced { per_counter: true, .. },
                                 None) => usize::try_from(amount).map_err(|_| {
                                    EventError::Invalid("counter trigger count exceeds usize")
                                 })?,
                                _ => 1,
                            };
                            matched.try_reserve(count).map_err(|_| {
                                EventError::Invalid("counter trigger expansion exceeds capacity")
                            })?;
                            for _ in 0..count {
                                matched.push((ability, sub.limit, is_granted));
                            }
                        }
                    } else if catalog.schema_version() >= 6
                        && let Occurrence::Attack(attack, member, _) = occurrence
                        && let Some(sub) = state_attack_subscription(
                            state,
                            catalog,
                            event,
                            member,
                            attack.facts.reference,
                            reference,
                            card.controller,
                            trigger_event,
                        )?
                    {
                        if is_grouped_life_attack(sub)
                            && !opponent_has_more_life(state, card.controller, attack.recipient, true)?
                        {
                            continue;
                        }
                        if condition_holds(state, catalog, sub, card.controller, Some(reference))? {
                            matched.push((ability, sub.limit, is_granted));
                        }
                    } else if catalog.schema_version() >= 6
                        && matches!(occurrence, Occurrence::Cast(_))
                        && let Some(sub) = state_spell_cast_subscription(
                            state,
                            &read,
                            event,
                            reference,
                            card.controller,
                            super::SourceRoster::Battlefield,
                            trigger_event,
                        )?
                    {
                        if condition_holds(state, catalog, sub, card.controller, Some(reference))? {
                            matched.push((ability, sub.limit, is_granted));
                        }
                    } else if catalog.schema_version() >= 6
                        && matches!(occurrence, Occurrence::Damage { .. })
                        && let TriggerEvent::DamageDealtFiltered {
                            filter,
                            batch,
                            limit,
                            intervening,
                        } = trigger_event
                    {
                        let intervening_ok = match intervening {
                            Some(condition) => condition.holds(
                                state,
                                catalog,
                                MatchContext {
                                    controller: card.controller,
                                    source: Some(reference),
                                },
                            )?,
                            None => true,
                        };
                        if intervening_ok && !super::is_trample_damage_cohort(trigger_event)
                            && matches_damage_dealt_filtered(
                                state,
                                catalog,
                                event,
                                filter,
                                reference,
                                card.controller,
                            )?
                            && (!*batch
                                || !damage_batch_already_discovered(
                                    state,
                                    event,
                                    reference,
                                    card.controller,
                                    ability,
                                    None,
                                ))
                        {
                            matched.push((ability, *limit, is_granted));
                        }
                    } else if catalog.schema_version() >= 6
                        && let Occurrence::Cast(facts) = occurrence
                        && matches!(trigger_event, TriggerEvent::ControllerCastTargetingPermanent)
                    {
                        if cast_targeted_a_permanent(state, event, facts.reference, card.controller) {
                            matched.push((ability, None, is_granted));
                        }
                    } else if catalog.schema_version() >= 6
                        && matches!(occurrence, Occurrence::Cast(_))
                        && let TriggerEvent::SpellCastObserved {
                            caster,
                            targets_source,
                            spell_number,
                            spell_number_min,
                            off_turn,
                            caster_not_active_player,
                            caster_is_active_player,
                            own_turn,
                        } = trigger_event
                    {
                        if matches_spell_cast_observed(
                            state,
                            event,
                            *caster,
                            *targets_source,
                            *spell_number,
                            *spell_number_min,
                            *off_turn,
                            *caster_not_active_player,
                            *caster_is_active_player,
                            *own_turn,
                            reference,
                            card.controller,
                        ) {
                            matched.push((ability, None, is_granted));
                        }
                    } else if (!matches!(
                        trigger_event,
                        TriggerEvent::SelfCardDiscarded
                            | TriggerEvent::SelfDiscardedByOpponentEffect
                            | TriggerEvent::SagaChapter { .. }
                            | TriggerEvent::CounterRemoved { .. }
                            | TriggerEvent::DamageDealtFiltered { .. }
                            | TriggerEvent::DiesObserverFiltered { .. }
                            | TriggerEvent::SpellCastObserved { .. }
                            | TriggerEvent::SelfMutated
                            | TriggerEvent::SelfClassLevelChanged { .. }
                            | TriggerEvent::SelfRoomUnlocked { .. }
                    ) || catalog.schema_version() >= 6)
                        && occurrence.matches_legacy_with_state(
                            Some(state),
                            Some(catalog),
                            trigger_event,
                            reference,
                            card.controller,
                        )
                    {
                        matched.push((ability, None, is_granted));
                    }
                }
                if matched.is_empty() {
                    continue;
                }
                let source_damage = damage_source_for_object(state, catalog, reference)?;
                for (ability, limit, is_granted) in matched {
                    let spec_card = if is_granted {
                        card.definition.clone()
                    } else {
                        printed_card_id.unwrap_or(card.definition.as_str()).to_string()
                    };
                    let granted_body = is_granted.then(|| pack_granted_trigger_body(ability));
                    pending.push((
                        TriggerSpec {
                            source: Some(reference),
                            controller: card.controller,
                            card: spec_card,
                            ability: ability.id.clone(),
                        },
                        source_damage,
                        observer,
                        limit,
                        granted_body,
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
            let stack_programs = (!spell.face_down
                && !spell.phased_out
                && state.synthetic_token_form(spell.reference()).is_none())
            .then(|| catalog.card(&spell.definition))
            .flatten()
            .map(|def| (def, def.live_face_abilities(spell)));
            if let Some((definition, programs)) = stack_programs {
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
                        AbilityKind::Triggered { event: TriggerEvent::SelfKickedSpellCast }
                            if self_kicked_spell_cast(state, event, facts.reference, facts.controller) =>
                        {
                            matched.push((ability, None));
                        }
                        AbilityKind::Triggered { event: TriggerEvent::SelfSpellCastAfterPriorCast }
                            if self_cast_after_prior_cast(state, event, facts.reference, facts.controller) =>
                        {
                            matched.push((ability, None));
                        }
                        AbilityKind::Triggered {
                            event: TriggerEvent::Subscription(subscription),
                        } if matches!(
                            &subscription.timing,
                            super::Timing::SpellCast {
                                subject: super::SubjectRelation::Source,
                                ..
                            }
                        ) && matches_spell_cast_in_state(
                            state,
                            &read,
                            event,
                            &subscription.timing,
                            facts.reference,
                            facts.controller,
                        )? && condition_holds(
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
                            None,
                        ));
                    }
                }
            }
        }
        if catalog.schema_version() >= 6 && matches!(occurrence, Occurrence::Cast(_)) {
            for seat in state.live_seats() {
                for (zone, roster) in [
                    (Zone::Command, super::SourceRoster::Command),
                    (Zone::Graveyard, super::SourceRoster::Graveyard),
                ] {
                    for &id in state.objects_in(seat, zone) {
                        let card = state
                            .card(id)
                            .ok_or(EventError::Invalid("trigger source roster is stale"))?;
                        let Some((definition, programs)) =
                            observer_programs(state, &read, catalog, card, zone)?
                        else {
                            continue;
                        };
                        let reference = card.reference();
                        let observer = Observer {
                            source: reference,
                            owner: card.owner,
                            controller: card.controller,
                            zone,
                        };
                        let mut matched = Vec::new();
                        for ability in programs {
                            let AbilityKind::Triggered {
                                event: trigger_event,
                            } = &ability.kind
                            else {
                                continue;
                            };
                            let sub = match occurrence.matching_subscription_in(
                                trigger_event,
                                reference,
                                card.controller,
                                roster,
                            ) {
                                Some(sub) => sub,
                                None => match state_spell_cast_subscription(
                                    state,
                                    &read,
                                    event,
                                    reference,
                                    card.controller,
                                    roster,
                                    trigger_event,
                                )? {
                                    Some(sub) => sub,
                                    None => continue,
                                },
                            };
                            if matches!(sub.timing, super::Timing::SpellCast { .. })
                                && condition_holds(
                                    state,
                                    catalog,
                                    sub,
                                    card.controller,
                                    Some(reference),
                                )?
                            {
                                matched.push((ability, sub.limit));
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
                                None,
                            ));
                        }
                    }
                }
            }
        }
    }
    let context = occurrence.context(event);
    let mut admitted = Vec::with_capacity(pending.len());
    for (spec, source_damage, observer, limit, granted_body) in pending {
        if claim_observer_limit(state, limit, observer, &spec.ability)? {
            admitted.push((spec, context, source_damage, limit.is_none(), granted_body));
        }
    }
    enqueue_granted_discoveries_with_multipliers(state, catalog, event, admitted)
}

fn cast_targeted_a_permanent(
    state: &State, event: EventId, spell: ObjectRef, controller: SeatId,
) -> bool {
    matches!(event_kind_at(state, event), Some(EventKind::SpellCast { seat, source, targets, .. })
        if *seat == controller && *source == spell && targets.iter().any(|target| {
            let crate::game::wire::Target::Object { object } = target else { return false; };
            state.object(*object).is_ok_and(|card| card.zone == Zone::Battlefield)
                || super::departure(state, *object).is_some_and(|departure|
                    departure.before.origin == Zone::Battlefield && departure.event > event)
        }))
}

fn self_kicked_spell_cast(
    state: &State, event: EventId, source: ObjectRef, controller: SeatId,
) -> bool {
    matches!(event_kind_at(state, event), Some(EventKind::SpellCast {
        seat, source: cast_source, kicker_paid: true, ..
    }) if *seat == controller && *cast_source == source)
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
        Some(EventKind::ZoneChanged {from:Some(prior),origin:Zone::Graveyard,destination:Zone::Exile,..})
            if *prior==subject => Ok(1),
        _=>Err(EventError::Invalid("counted occurrence has no actual arrival membership")),
    }
}

pub(super) fn enqueue_suspend(
    state: &mut State,
    catalog: &Catalog,
    source: ObjectRef,
    event: EventId,
    context: TriggerContext,
) -> Result<(), EventError> {
    let object = state.object(source)?;
    if !state.has_live_suspended(object.owner, source) {
        return Ok(());
    }
    let Some(ability) = crate::game::scheduler::suspend::permission(catalog, &object.definition) else {
        return Ok(());
    };
    let spec = TriggerSpec {
        source: Some(source),
        controller: object.owner,
        card: object.definition.clone(),
        ability: ability.id.clone(),
    };
    enqueue_discoveries(state, event, vec![(spec, context, None)])
}

pub(crate) const WARD_ABILITY: &str = "ward";

pub(super) fn enqueue_discovery(
    state: &mut State,
    event: EventId,
    spec: TriggerSpec,
    context: TriggerContext,
    source_damage: Option<DamageSource>,
) -> Result<(), EventError> {
    enqueue_granted_discovery(state, event, spec, context, source_damage, None)
}

pub(super) fn enqueue_granted_discovery(
    state: &mut State,
    event: EventId,
    spec: TriggerSpec,
    context: TriggerContext,
    source_damage: Option<DamageSource>,
    granted_body: Option<Vec<crate::game::artifacts::Operation>>,
) -> Result<(), EventError> {
    let id = next_event_id(state, "trigger receipt IDs exhausted")?;
    let trigger = match granted_body {
        Some(body) => state.events.triggers.enqueue_granted_bound(
            spec,
            event,
            context,
            source_damage,
            id,
            body,
        )?,
        None => state
            .events
            .triggers
            .enqueue_bound(spec, event, context, source_damage, id)?,
    };
    emit_caused(
        state,
        event,
        EventKind::TriggerDiscovered {
            occurrence: trigger,
        },
    )?;
    Ok(())
}

pub(crate) fn enqueue_discoveries(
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

fn enqueue_granted_discoveries(
    state: &mut State,
    event: EventId,
    pending: Vec<(
        TriggerSpec,
        TriggerContext,
        Option<DamageSource>,
        Option<Vec<crate::game::artifacts::Operation>>,
    )>,
) -> Result<(), EventError> {
    if pending.is_empty() {
        return Ok(());
    }
    state.events.triggers.reserve_ids(pending.len())?;
    reserve_event_ids(state, pending.len(), "trigger receipt IDs exhausted")?;
    for (spec, context, source_damage, granted_body) in pending {
        enqueue_granted_discovery(state, event, spec, context, source_damage, granted_body)?;
    }
    Ok(())
}

// CR 603.2d and Panharmonicon ruling 2021-03-19 (row 37381): the entering
// artifact or creature may be controlled by any player; multiplier eligibility
// is governed by the controller of the triggered permanent.
fn event_is_artifact_or_creature_entry(
    state: &State,
    cause: EventId,
    context: TriggerContext,
) -> bool {
    let matches_zone_change = |event: EventId, expected: Option<ObjectRef>| -> bool {
        matches!(
            event_kind_at(state, event),
            Some(EventKind::ZoneChanged {
                origin,
                destination: Zone::Battlefield,
                to: Some(to),
                entry: Some(facts),
                ..
            }) if *origin != Zone::Battlefield
                && expected.is_none_or(|subject| subject == *to)
                && facts.reference == *to
                && (facts.has_type(CardType::Artifact) || facts.has_type(CardType::Creature))
        )
    };
    match context {
        TriggerContext::Entry { permanent } => matches_zone_change(cause, Some(permanent)),
        TriggerContext::SubscribedZone { subject, event } if event == cause => {
            match event_kind_at(state, event) {
                Some(EventKind::ZoneChanged { .. }) => matches_zone_change(event, Some(subject)),
                Some(EventKind::ZoneCohort { members }) => members
                    .iter()
                    .any(|member| matches_zone_change(member.event, Some(member.subject))),
                _ => false,
            }
        }
        _ => false,
    }
}

/// Compute the total additional times a triggered ability triggers under live
/// CR 603.2d static trigger multipliers (`AbilityKind::TriggerMultiplier`).
///
/// Multipliers are additive across all unphased, face-up battlefield permanents
/// controlled by `spec.controller` whose abilities have not been removed
/// (`layers::active_source_abilities`).
fn trigger_multiplier_additional_count(
    state: &State,
    catalog: &Catalog,
    spec: &TriggerSpec,
    cause: EventId,
    context: TriggerContext,
) -> Result<u32, EventError> {
    if catalog.schema_version() < 6 {
        return Ok(0);
    }
    let Some(trigger_source) = spec.source else {
        return Ok(0);
    };
    let source_on_battlefield = state
        .object(trigger_source)
        .ok()
        .is_some_and(|card| card.zone == Zone::Battlefield);
    let read = crate::game::layers::CharacteristicRead::new(state, catalog);
    let mut additional: u32 = 0;
    let mut v2_rules: Vec<(ObjectRef, &crate::game::artifacts::TriggerMultiplierRuleV2)> =
        Vec::new();
    let mut cached_entry_match: Option<bool> = None;
    let mut cached_subject_facts: Option<Option<CharacteristicFacts>> = None;

    for &id in state.objects_in(spec.controller, Zone::Battlefield) {
        let Some(card) = state.card(id) else {
            continue;
        };
        if card.zone != Zone::Battlefield
            || card.controller != spec.controller
            || card.face_down
            || card.phased_out
        {
            continue;
        }
        let mult_ref = card.reference();
        let Some((definition, programs)) = active_programs(&read, catalog, card)? else {
            continue;
        };
        for ability in programs {
            if !crate::game::layers::component_ability_active(state, card, definition, &ability.id) {
                continue;
            }
            let (additional_count, exclude_self, predicate) = match &ability.kind {
                AbilityKind::TriggerMultiplier {
                    additional_count,
                    exclude_self,
                    predicate,
                } => (additional_count, exclude_self, predicate),
                AbilityKind::TriggerMultiplierV2 { rule } => {
                    v2_rules.push((mult_ref, rule));
                    continue;
                }
                _ => continue,
            };
            if *additional_count == 0 || (*exclude_self && trigger_source == mult_ref) {
                continue;
            }
            let applies = match predicate {
                TriggerMultiplierPredicate::ArtifactOrCreatureEnters => {
                    if !source_on_battlefield {
                        false
                    } else {
                        *cached_entry_match.get_or_insert_with(|| {
                            event_is_artifact_or_creature_entry(state, cause, context)
                        })
                    }
                }
                TriggerMultiplierPredicate::AnotherCreatureOfChosenType => {
                    let Some(chosen) = state.chosen_creature_type(mult_ref) else {
                        continue;
                    };
                    let subject_facts = match &cached_subject_facts {
                        Some(cached) => cached.as_ref(),
                        None => {
                            let loaded = if source_on_battlefield {
                                read.current(trigger_source).map_err(facts_error)?
                            } else {
                                state
                                    .events
                                    .departures
                                    .get(trigger_source)
                                    .and_then(|receipt| receipt.effective())
                                    .cloned()
                            };
                            cached_subject_facts = Some(loaded);
                            cached_subject_facts.as_ref().and_then(Option::as_ref)
                        }
                    };
                    subject_facts.is_some_and(|facts| {
                        facts.zone == Zone::Battlefield
                            && facts.controller == spec.controller
                            && facts.has_type(CardType::Creature)
                            && (facts
                                .subtypes
                                .iter()
                                .any(|subtype| subtype.eq_ignore_ascii_case(chosen))
                                || facts.all_creature_types)
                    })
                }
            };
            if applies {
                additional = additional
                    .checked_add(*additional_count)
                    .ok_or(EventError::Invalid("trigger multiplier overflow"))?;
            }
        }
    }
    if !v2_rules.is_empty() {
        let v2_additional =
            trigger_multiplier_v2_additional(state, catalog, spec, cause, context, &v2_rules)?;
        additional = additional
            .checked_add(v2_additional)
            .ok_or(EventError::Invalid("trigger multiplier overflow"))?;
    }
    Ok(additional)
}

#[allow(dead_code)]
fn w8_has_subtype(facts: &CharacteristicFacts, subtype: &str) -> bool {
    facts
        .subtypes
        .iter()
        .any(|existing| existing.eq_ignore_ascii_case(subtype))
        || (facts.all_creature_types && facts.has_type(CardType::Creature))
}

#[allow(dead_code)]
fn w8_is_colorless(facts: &CharacteristicFacts) -> bool {
    !facts
        .colors
        .iter()
        .any(|&color| color != crate::game::artifacts::ManaColor::Colorless)
}

#[allow(dead_code)]
fn w8_event_matches_zone_entry(
    state: &State,
    cause: EventId,
    context: TriggerContext,
    predicate: impl Fn(&CharacteristicFacts) -> bool,
) -> bool {
    let matches_zone_change = |event: EventId, expected: Option<ObjectRef>| -> bool {
        matches!(
            event_kind_at(state, event),
            Some(EventKind::ZoneChanged {
                origin,
                destination: Zone::Battlefield,
                to: Some(to),
                entry: Some(facts),
                ..
            }) if *origin != Zone::Battlefield
                && expected.is_none_or(|subject| subject == *to)
                && facts.reference == *to
                && predicate(facts)
        )
    };
    match context {
        TriggerContext::Entry { permanent } => matches_zone_change(cause, Some(permanent)),
        TriggerContext::SubscribedZone { subject, event } if event == cause => {
            match event_kind_at(state, event) {
                Some(EventKind::ZoneChanged { .. }) => matches_zone_change(event, Some(subject)),
                Some(EventKind::ZoneCohort { members }) => members
                    .iter()
                    .any(|member| matches_zone_change(member.event, Some(member.subject))),
                _ => false,
            }
        }
        _ => match event_kind_at(state, cause) {
            Some(EventKind::ZoneChanged { .. }) => matches_zone_change(cause, None),
            Some(EventKind::ZoneCohort { members }) => members
                .iter()
                .any(|member| matches_zone_change(member.event, Some(member.subject))),
            _ => false,
        },
    }
}

#[allow(dead_code)]
fn w8_event_matches_zone_departure(
    state: &State,
    cause: EventId,
    context: TriggerContext,
    destination_filter: impl Fn(Zone) -> bool,
    predicate: impl Fn(&CharacteristicFacts) -> bool,
) -> bool {
    let matches_zone_change = |event: EventId, expected: Option<ObjectRef>| -> bool {
        match event_kind_at(state, event) {
            Some(EventKind::ZoneChanged {
                from,
                origin: Zone::Battlefield,
                destination,
                details,
                ..
            }) if destination_filter(*destination)
                && expected.is_none_or(|subject| *from == Some(subject)) =>
            {
                let before = details
                    .as_ref()
                    .and_then(|d| d.before.as_ref())
                    .or_else(|| {
                        from.and_then(|obj| state.events.departures.get(obj))
                            .and_then(|receipt| receipt.effective())
                    });
                before.is_some_and(&predicate)
            }
            _ => false,
        }
    };
    match context {
        TriggerContext::SubscribedZone { subject, event } if event == cause => {
            match event_kind_at(state, event) {
                Some(EventKind::ZoneChanged { .. }) => matches_zone_change(event, Some(subject)),
                Some(EventKind::ZoneCohort { members }) => members
                    .iter()
                    .any(|member| matches_zone_change(member.event, Some(member.subject))),
                _ => false,
            }
        }
        _ => match event_kind_at(state, cause) {
            Some(EventKind::ZoneChanged { .. }) => matches_zone_change(cause, None),
            Some(EventKind::ZoneCohort { members }) => members
                .iter()
                .any(|member| matches_zone_change(member.event, Some(member.subject))),
            _ => false,
        },
    }
}

#[allow(dead_code)]
fn w8_event_is_creature_dies(state: &State, cause: EventId, context: TriggerContext) -> bool {
    w8_event_matches_zone_departure(
        state,
        cause,
        context,
        |destination| destination == Zone::Graveyard,
        |facts| facts.has_type(CardType::Creature),
    )
}

#[allow(dead_code)]
fn w8_event_is_creature_attack(
    state: &State,
    cause: EventId,
    context: TriggerContext,
    controller_filter: Option<SeatId>,
) -> bool {
    let matches_member = |member: &DeclaredAttack| -> bool {
        member.facts.has_type(CardType::Creature)
            && controller_filter.is_none_or(|controller| member.facts.controller == controller)
    };
    match context {
        TriggerContext::Attack {
            declaration,
            member,
            ..
        } if declaration == cause => event_kind_at(state, declaration)
            .and_then(attack_declaration)
            .and_then(|decl| decl.members.get(member as usize))
            .is_some_and(matches_member),
        _ => event_kind_at(state, cause)
            .and_then(attack_declaration)
            .is_some_and(|decl| decl.members.iter().any(matches_member)),
    }
}

#[allow(dead_code)]
fn w8_damage_event_is_controlled_combat_damage_player(
    state: &State,
    read: &crate::game::layers::CharacteristicRead<'_>,
    event: EventId,
    controller: SeatId,
) -> Result<bool, EventError> {
    let Some(EventKind::Damage {
        source,
        target: DamageTarget::Player(_),
        dealt,
        combat: true,
        ..
    }) = event_kind_at(state, event)
    else {
        return Ok(false);
    };
    if *dealt == 0 || source.controller != controller {
        return Ok(false);
    }
    if let Some(is_creature) = source.protection_creature {
        return Ok(is_creature);
    }
    let Some(source_ref) = source.object else {
        return Ok(false);
    };
    if let Some(facts) = read.current(source_ref).map_err(facts_error)?
        && facts.zone == Zone::Battlefield
    {
        return Ok(facts.has_type(CardType::Creature));
    }
    Ok(state
        .events
        .departures
        .get(source_ref)
        .and_then(|receipt| receipt.effective())
        .is_some_and(|facts| facts.has_type(CardType::Creature)))
}

#[allow(dead_code)]
fn w8_event_is_controlled_combat_damage_player(
    state: &State,
    read: &crate::game::layers::CharacteristicRead<'_>,
    cause: EventId,
    context: TriggerContext,
    controller: SeatId,
) -> Result<bool, EventError> {
    let event = match context {
        TriggerContext::Damage { event } | TriggerContext::CombatHits { event, .. } => event,
        _ => cause,
    };
    match event_kind_at(state, event) {
        Some(EventKind::Damage { .. }) => {
            w8_damage_event_is_controlled_combat_damage_player(state, read, event, controller)
        }
        Some(EventKind::Combat(CombatEvent::DamageCommitted { damage, .. })) => {
            for &dmg_event in damage {
                if w8_damage_event_is_controlled_combat_damage_player(
                    state, read, dmg_event, controller,
                )? {
                    return Ok(true);
                }
            }
            Ok(false)
        }
        _ => Ok(false),
    }
}

#[allow(dead_code)]
fn w8_event_is_controlled_instant_or_sorcery_cast(
    state: &State,
    read: &crate::game::layers::CharacteristicRead<'_>,
    cause: EventId,
    context: TriggerContext,
    controller: SeatId,
) -> Result<bool, EventError> {
    let (seat, spell_ref, facts) = match event_kind_at(state, cause) {
        Some(EventKind::SpellCast {
            seat,
            source,
            facts,
            ..
        }) => (*seat, *source, facts.as_ref()),
        _ => return Ok(false),
    };
    if seat != controller {
        return Ok(false);
    }
    if let TriggerContext::Cast { spell, caster } = context
        && (spell != spell_ref || caster != seat)
    {
        return Ok(false);
    }
    let is_instant_or_sorcery = |f: &CharacteristicFacts| {
        f.has_type(CardType::Instant) || f.has_type(CardType::Sorcery)
    };
    if let Some(spell_facts) = facts {
        return Ok(is_instant_or_sorcery(spell_facts));
    }
    Ok(read
        .current(spell_ref)
        .map_err(facts_error)?
        .is_some_and(|spell_facts| is_instant_or_sorcery(&spell_facts)))
}

#[allow(dead_code)]
fn w8_event_is_player_draws_card(state: &State, cause: EventId, context: TriggerContext) -> bool {
    let event = match context {
        TriggerContext::Draw { event } => event,
        _ => cause,
    };
    matches!(event_kind_at(state, event), Some(EventKind::CardDrawn { .. }))
}

#[allow(dead_code)]
fn w8_is_active_equipment_attached_to(
    state: &State,
    read: &crate::game::layers::CharacteristicRead<'_>,
    equipment: ObjectRef,
    host: ObjectRef,
) -> Result<bool, EventError> {
    let Ok(card) = state.object(equipment) else {
        return Ok(false);
    };
    if card.zone != Zone::Battlefield
        || card.face_down
        || card.phased_out
        || card.attached_to != Some(AttachmentTarget::Object(host))
    {
        return Ok(false);
    }
    let Some(facts) = read.current(equipment).map_err(facts_error)? else {
        return Ok(false);
    };
    Ok(facts.has_type(CardType::Artifact) && w8_has_subtype(&facts, "equipment"))
}

#[allow(dead_code)]
fn w8_permanent_is_equipped(
    state: &State,
    read: &crate::game::layers::CharacteristicRead<'_>,
    permanent: ObjectRef,
) -> Result<bool, EventError> {
    let Ok(card) = state.object(permanent) else {
        return Ok(false);
    };
    if card.zone != Zone::Battlefield || card.phased_out {
        return Ok(false);
    }
    for &attachment in &card.attachments {
        if w8_is_active_equipment_attached_to(state, read, attachment, permanent)? {
            return Ok(true);
        }
    }
    Ok(false)
}

/// Pure additive CR 603.2d evaluator for `game::artifacts::TriggerMultiplierRuleV2`
/// (`ability.static.trigger-participation.v2`).
///
/// Covers all 22 corpus rules including *Katara, the Fearless* (`SourceSubtype`),
/// *Twinflame Travelers* (`AnotherSourceSubtype`), *Echoes of Eternity*
/// (`ColorlessSpellOrAnotherPermanent`), *Harmonic Prodigy* (`ShamanOrAnotherWizard`),
/// *Ancient Greenwarden* (`LandEnters`), and *Cloud, Midgar Mercenary*
/// (`EquippedSourceOrAttachedEquipment`).
///
/// Note on incomplete upstream event/state hooks:
/// - `CastOrCopyInstantSorcery` (*Veyran*): evaluates `EventKind::SpellCast`; spell-copy
///   events will also match once a dedicated copy `EventKind` is emitted.
/// - `CreatureAttacks` with `required_faction: Some(Mardu)` (*Windcrag Siege*): fails
///   closed until `State` stores a distinct Mardu/Jeskai entry designation.
#[allow(dead_code)]
pub(crate) fn trigger_multiplier_v2_additional(
    state: &State,
    catalog: &Catalog,
    spec: &TriggerSpec,
    cause: EventId,
    context: TriggerContext,
    active_rules: &[(ObjectRef, &crate::game::artifacts::TriggerMultiplierRuleV2)],
) -> Result<u32, EventError> {
    use crate::game::artifacts::{TriggerMultiplierFaction, TriggerMultiplierPredicateV2};

    if catalog.schema_version() < 6 || active_rules.is_empty() {
        return Ok(0);
    }
    let Some(trigger_source) = spec.source else {
        return Ok(0);
    };
    let read = crate::game::layers::CharacteristicRead::new(state, catalog);
    let source_card = state.object(trigger_source).ok();
    let source_is_live_bf = source_card.is_some_and(|card| card.zone == Zone::Battlefield);
    let source_is_live_stack = source_card.is_some_and(|card| card.zone == Zone::Stack);
    let departure = state.events.departures.get(trigger_source);
    let source_facts = if source_is_live_bf || source_is_live_stack {
        read.current(trigger_source).map_err(facts_error)?
    } else {
        departure.and_then(|receipt| receipt.effective()).cloned()
    };
    let Some(source_facts) = source_facts else {
        return Ok(0);
    };
    let source_owner = source_card
        .map(|card| card.owner)
        .or_else(|| departure.map(|receipt| receipt.before.owner));
    let source_was_on_battlefield = source_facts.zone == Zone::Battlefield;
    let source_controlled_permanent =
        source_was_on_battlefield && source_facts.controller == spec.controller;

    let mut additional: u32 = 0;
    let mut cached_any_entry: Option<bool> = None;
    let mut cached_land_entry: Option<bool> = None;
    let mut cached_legendary_or_artifact_etb_ltb: Option<bool> = None;
    let mut cached_creature_dies: Option<bool> = None;
    let mut cached_any_creature_attack: Option<bool> = None;
    let mut cached_controlled_creature_attack: Option<bool> = None;
    let mut cached_controlled_combat_damage_player: Option<bool> = None;
    let mut cached_controlled_instant_sorcery_cast: Option<bool> = None;
    let mut cached_player_draws_card: Option<bool> = None;

    for &(mult_ref, rule_spec) in active_rules {
        let Ok(mult_card) = state.object(mult_ref) else {
            continue;
        };
        if mult_card.zone != Zone::Battlefield
            || mult_card.controller != spec.controller
            || mult_card.face_down
            || mult_card.phased_out
        {
            continue;
        }
        let applies = match rule_spec.rule {
            TriggerMultiplierPredicateV2::AnotherSourceSubtype => {
                source_controlled_permanent
                    && trigger_source != mult_ref
                    && rule_spec
                        .subtype
                        .as_deref()
                        .is_some_and(|sub| w8_has_subtype(&source_facts, sub))
            }
            TriggerMultiplierPredicateV2::BorrowedPermanentSource => {
                source_controlled_permanent
                    && source_owner.is_some_and(|owner| owner != spec.controller)
            }
            TriggerMultiplierPredicateV2::CastOrCopyInstantSorcery => {
                if !source_controlled_permanent {
                    false
                } else {
                    match cached_controlled_instant_sorcery_cast {
                        Some(cached) => cached,
                        None => {
                            let value = w8_event_is_controlled_instant_or_sorcery_cast(
                                state,
                                &read,
                                cause,
                                context,
                                spec.controller,
                            )?;
                            cached_controlled_instant_sorcery_cast = Some(value);
                            value
                        }
                    }
                }
            }
            TriggerMultiplierPredicateV2::ColorlessSpellOrAnotherPermanent => {
                source_facts.controller == spec.controller
                    && w8_is_colorless(&source_facts)
                    && (source_facts.zone == Zone::Stack
                        || (source_facts.zone == Zone::Battlefield && trigger_source != mult_ref))
            }
            TriggerMultiplierPredicateV2::ControlledCombatDamagePlayer => {
                if !source_controlled_permanent {
                    false
                } else {
                    match cached_controlled_combat_damage_player {
                        Some(cached) => cached,
                        None => {
                            let value = w8_event_is_controlled_combat_damage_player(
                                state,
                                &read,
                                cause,
                                context,
                                spec.controller,
                            )?;
                            cached_controlled_combat_damage_player = Some(value);
                            value
                        }
                    }
                }
            }
            TriggerMultiplierPredicateV2::ControlledCreatureAttacks => {
                source_controlled_permanent
                    && *cached_controlled_creature_attack.get_or_insert_with(|| {
                        w8_event_is_creature_attack(state, cause, context, Some(spec.controller))
                    })
            }
            TriggerMultiplierPredicateV2::ControlledEnteringLandOrSubtype => {
                source_controlled_permanent
                    && rule_spec.subtype.as_deref().is_some_and(|sub| {
                        w8_event_matches_zone_entry(state, cause, context, |facts| {
                            facts.controller == spec.controller
                                && (facts.has_type(CardType::Land) || w8_has_subtype(facts, sub))
                        })
                    })
            }
            TriggerMultiplierPredicateV2::ControlledPermanentSource => source_controlled_permanent,
            TriggerMultiplierPredicateV2::CreatureAttacks => {
                if !source_controlled_permanent {
                    false
                } else {
                    let faction_ok = match rule_spec.required_faction {
                        None => true,
                        // Fail closed until `State` stores a distinct Mardu/Jeskai designation
                        // separate from `SiegeMode::{Khans, Dragons}`.
                        Some(TriggerMultiplierFaction::Mardu) => false,
                    };
                    faction_ok
                        && *cached_any_creature_attack.get_or_insert_with(|| {
                            w8_event_is_creature_attack(state, cause, context, None)
                        })
                }
            }
            TriggerMultiplierPredicateV2::CreatureDies => {
                source_controlled_permanent
                    && *cached_creature_dies
                        .get_or_insert_with(|| w8_event_is_creature_dies(state, cause, context))
            }
            TriggerMultiplierPredicateV2::EnteringSubtype => {
                source_controlled_permanent
                    && rule_spec.subtype.as_deref().is_some_and(|sub| {
                        w8_event_matches_zone_entry(state, cause, context, |facts| {
                            facts.controller == spec.controller && w8_has_subtype(facts, sub)
                        })
                    })
            }
            TriggerMultiplierPredicateV2::EquippedCreatureSource => {
                if !source_was_on_battlefield {
                    false
                } else if source_is_live_bf {
                    mult_card.attached_to == Some(AttachmentTarget::Object(trigger_source))
                } else {
                    departure.is_some_and(|receipt| receipt.had_attachment(mult_ref))
                }
            }
            TriggerMultiplierPredicateV2::EquippedSourceOrAttachedEquipment => {
                if !source_was_on_battlefield
                    || !w8_permanent_is_equipped(state, &read, mult_ref)?
                {
                    false
                } else if trigger_source == mult_ref {
                    true
                } else if source_is_live_bf {
                    w8_is_active_equipment_attached_to(state, &read, trigger_source, mult_ref)?
                } else {
                    source_facts.has_type(CardType::Artifact)
                        && w8_has_subtype(&source_facts, "equipment")
                        && departure.is_some_and(|receipt| {
                            receipt.was_attached_to(AttachmentTarget::Object(mult_ref))
                        })
                }
            }
            TriggerMultiplierPredicateV2::LandEnters => {
                source_controlled_permanent
                    && *cached_land_entry.get_or_insert_with(|| {
                        w8_event_matches_zone_entry(state, cause, context, |facts| {
                            facts.has_type(CardType::Land)
                        })
                    })
            }
            TriggerMultiplierPredicateV2::LegendaryCreatureSource => {
                source_controlled_permanent
                    && source_facts.legendary
                    && source_facts.has_type(CardType::Creature)
            }
            TriggerMultiplierPredicateV2::LegendaryOrArtifactEntersLeaves => {
                source_controlled_permanent
                    && *cached_legendary_or_artifact_etb_ltb.get_or_insert_with(|| {
                        let matches_card = |facts: &CharacteristicFacts| {
                            facts.legendary || facts.has_type(CardType::Artifact)
                        };
                        w8_event_matches_zone_entry(state, cause, context, matches_card)
                            || w8_event_matches_zone_departure(
                                state,
                                cause,
                                context,
                                |dest| dest != Zone::Battlefield,
                                matches_card,
                            )
                    })
            }
            TriggerMultiplierPredicateV2::NinjaCreatureSource => {
                source_controlled_permanent
                    && source_facts.has_type(CardType::Creature)
                    && w8_has_subtype(&source_facts, "ninja")
            }
            TriggerMultiplierPredicateV2::PermanentEnters => {
                source_controlled_permanent
                    && *cached_any_entry.get_or_insert_with(|| {
                        w8_event_matches_zone_entry(state, cause, context, |_| true)
                    })
            }
            TriggerMultiplierPredicateV2::PlayerDrawsCard => {
                source_controlled_permanent
                    && *cached_player_draws_card
                        .get_or_insert_with(|| w8_event_is_player_draws_card(state, cause, context))
            }
            TriggerMultiplierPredicateV2::PowerAtMostTwoCreatureSource => {
                source_controlled_permanent
                    && source_facts.has_type(CardType::Creature)
                    && source_facts.power.is_some_and(|power| power <= 2)
            }
            TriggerMultiplierPredicateV2::ShamanOrAnotherWizard => {
                source_controlled_permanent
                    && (w8_has_subtype(&source_facts, "shaman")
                        || (trigger_source != mult_ref && w8_has_subtype(&source_facts, "wizard")))
            }
            TriggerMultiplierPredicateV2::SourceSubtype => {
                source_controlled_permanent
                    && rule_spec
                        .subtype
                        .as_deref()
                        .is_some_and(|sub| w8_has_subtype(&source_facts, sub))
            }
        };
        if applies {
            additional = additional
                .checked_add(1)
                .ok_or(EventError::Invalid("trigger multiplier v2 overflow"))?;
        }
    }
    Ok(additional)
}

/// Pure additive CR 603.2 evaluator for `game::artifacts::TriggerProhibitionRule`
/// (`ability.static.trigger-prohibition.v2`).
///
/// Suppresses matching ETB/LTB/dies triggers for *Torpor Orb*, *Hushwing Gryff*,
/// *Tocatli Honor Guard*, *Doorkeeper Thrull*, *Karn, Argent Defender*, *Hushbringer*,
/// and *Elesh Norn, Mother of Machines*.
#[allow(dead_code)]
pub(crate) fn trigger_prohibition_blocks(
    state: &State,
    catalog: &Catalog,
    spec: &TriggerSpec,
    cause: EventId,
    context: TriggerContext,
    active_rules: &[(ObjectRef, &crate::game::artifacts::TriggerProhibitionRule)],
) -> bool {
    use crate::game::artifacts::TriggerProhibitionKind;

    if catalog.schema_version() < 6 || active_rules.is_empty() {
        return false;
    }
    let source_is_permanent = spec.source.is_some_and(|source| {
        state
            .object(source)
            .ok()
            .is_some_and(|card| card.zone == Zone::Battlefield)
            || state
                .events
                .departures
                .get(source)
                .is_some_and(|receipt| receipt.before.origin == Zone::Battlefield)
    });

    let mut cached_any_permanent_entry: Option<bool> = None;
    let mut cached_creature_entry: Option<bool> = None;
    let mut cached_artifact_or_creature_entry: Option<bool> = None;
    let mut cached_creature_dies: Option<bool> = None;

    for &(prohibitor_ref, rule_spec) in active_rules {
        let Ok(prohibitor) = state.object(prohibitor_ref) else {
            continue;
        };
        if prohibitor.zone != Zone::Battlefield || prohibitor.face_down || prohibitor.phased_out {
            continue;
        }
        let blocked = match rule_spec.rule {
            TriggerProhibitionKind::PreventArtifactCreatureEnters => {
                *cached_artifact_or_creature_entry.get_or_insert_with(|| {
                    w8_event_matches_zone_entry(state, cause, context, |facts| {
                        facts.has_type(CardType::Artifact) || facts.has_type(CardType::Creature)
                    })
                })
            }
            TriggerProhibitionKind::PreventCreatureEnters => {
                *cached_creature_entry.get_or_insert_with(|| {
                    w8_event_matches_zone_entry(state, cause, context, |facts| {
                        facts.has_type(CardType::Creature)
                    })
                })
            }
            TriggerProhibitionKind::PreventCreatureEntersDies => {
                *cached_creature_entry.get_or_insert_with(|| {
                    w8_event_matches_zone_entry(state, cause, context, |facts| {
                        facts.has_type(CardType::Creature)
                    })
                }) || *cached_creature_dies
                    .get_or_insert_with(|| w8_event_is_creature_dies(state, cause, context))
            }
            TriggerProhibitionKind::PreventOpponentPermanentEnters => {
                source_is_permanent
                    && spec.controller != prohibitor.controller
                    && *cached_any_permanent_entry.get_or_insert_with(|| {
                        w8_event_matches_zone_entry(state, cause, context, |_| true)
                    })
            }
        };
        if blocked {
            return true;
        }
    }
    false
}

fn trigger_is_prohibited(
    state: &State,
    catalog: &Catalog,
    spec: &TriggerSpec,
    cause: EventId,
    context: TriggerContext,
) -> Result<bool, EventError> {
    if catalog.schema_version() < 6 {
        return Ok(false);
    }
    let read = crate::game::layers::CharacteristicRead::new(state, catalog);
    let mut active_rules: Vec<(ObjectRef, &crate::game::artifacts::TriggerProhibitionRule)> =
        Vec::new();
    for seat in state.live_seats() {
        for &id in state.objects_in(seat, Zone::Battlefield) {
            let Some(card) = state.card(id) else {
                continue;
            };
            if card.zone != Zone::Battlefield || card.face_down || card.phased_out {
                continue;
            }
            let Some((definition, programs)) = active_programs(&read, catalog, card)? else {
                continue;
            };
            for ability in programs {
                if !crate::game::layers::component_ability_active(
                    state,
                    card,
                    definition,
                    &ability.id,
                ) {
                    continue;
                }
                if let AbilityKind::TriggerProhibition { rule } = &ability.kind {
                    active_rules.push((card.reference(), rule));
                }
            }
        }
    }
    Ok(trigger_prohibition_blocks(
        state,
        catalog,
        spec,
        cause,
        context,
        &active_rules,
    ))
}

pub(crate) fn enqueue_discovery_with_multipliers(
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    spec: TriggerSpec,
    context: TriggerContext,
    source_damage: Option<DamageSource>,
    multipliable: bool,
) -> Result<(), EventError> {
    enqueue_granted_discovery_with_multipliers(
        state,
        catalog,
        event,
        spec,
        context,
        source_damage,
        multipliable,
        None,
    )
}

#[allow(clippy::too_many_arguments)]
fn enqueue_granted_discovery_with_multipliers(
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    spec: TriggerSpec,
    context: TriggerContext,
    source_damage: Option<DamageSource>,
    multipliable: bool,
    granted_body: Option<Vec<crate::game::artifacts::Operation>>,
) -> Result<(), EventError> {
    if trigger_is_prohibited(state, catalog, &spec, event, context)? {
        return Ok(());
    }
    let additional = if multipliable {
        trigger_multiplier_additional_count(state, catalog, &spec, event, context)?
    } else {
        0
    };
    let copies = 1usize
        .checked_add(
            usize::try_from(additional)
                .map_err(|_| EventError::Invalid("trigger multiplier overflow"))?,
        )
        .ok_or(EventError::Invalid("trigger multiplier overflow"))?;
    state.events.triggers.reserve_ids(copies)?;
    reserve_event_ids(state, copies, "trigger receipt IDs exhausted")?;
    for _ in 0..copies {
        enqueue_granted_discovery(
            state,
            event,
            spec.clone(),
            context,
            source_damage,
            granted_body.clone(),
        )?;
    }
    Ok(())
}

fn enqueue_discoveries_with_multipliers(
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    pending: Vec<(TriggerSpec, TriggerContext, Option<DamageSource>, bool)>,
) -> Result<(), EventError> {
    enqueue_granted_discoveries_with_multipliers(
        state,
        catalog,
        event,
        pending
            .into_iter()
            .map(|(spec, context, source_damage, multipliable)| {
                (spec, context, source_damage, multipliable, None)
            })
            .collect(),
    )
}

fn enqueue_granted_discoveries_with_multipliers(
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    pending: Vec<(
        TriggerSpec,
        TriggerContext,
        Option<DamageSource>,
        bool,
        Option<Vec<crate::game::artifacts::Operation>>,
    )>,
) -> Result<(), EventError> {
    if pending.is_empty() {
        return Ok(());
    }
    let mut expanded = Vec::with_capacity(pending.len());
    for (spec, context, source_damage, multipliable, granted_body) in pending {
        if trigger_is_prohibited(state, catalog, &spec, event, context)? {
            continue;
        }
        let additional = if multipliable {
            trigger_multiplier_additional_count(state, catalog, &spec, event, context)?
        } else {
            0
        };
        let copies = 1usize
            .checked_add(
                usize::try_from(additional)
                    .map_err(|_| EventError::Invalid("trigger multiplier overflow"))?,
            )
            .ok_or(EventError::Invalid("trigger multiplier overflow"))?;
        for _ in 0..copies {
            expanded.push((spec.clone(), context, source_damage, granted_body.clone()));
        }
    }
    enqueue_granted_discoveries(state, event, expanded)
}

pub(crate) fn publish_day_night_observers(
    state: &mut State, catalog: &Catalog, event: EventId,
) -> Result<(), EventError> {
    if !matches!(super::event_at(state, event).map(|row| &row.kind),
        Some(EventKind::DayNightChanged { previous: Some(previous), current }) if previous != current)
    {
        return Err(EventError::Invalid("day/night trigger requires an actual toggle"));
    }
    publish_timing_subscribers(state, catalog, event, &[Zone::Battlefield],
        |subscription, _| Ok(matches!(subscription.timing, super::Timing::DayNightChanged)
            .then_some(TriggerContext::DayNightChanged { event })))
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
    publish_timing_subscribers_with_read(
        state,
        catalog,
        event,
        zones,
        |_, _, subscription, observer| resolve(subscription, observer),
    )
}

pub(super) fn publish_timing_subscribers_with_read<Contexts: IntoIterator<Item = TriggerContext>>(
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    zones: &[Zone],
    mut resolve: impl FnMut(
        &State,
        &crate::game::layers::CharacteristicRead<'_>,
        &super::Subscription,
        Observer,
    ) -> Result<Contexts, EventError>,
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
                    let printed = observer_programs(state, &read, catalog, card, zone)?;
                    let granted = if zone == Zone::Battlefield {
                        active_granted_trigger_programs(&read, catalog, card)?
                    } else {
                        Vec::new()
                    };
                    if printed.is_none() && granted.is_empty() {
                        continue;
                    }
                    let printed_card_id = printed.map(|(definition, _)| definition.id.as_str());
                    let printed_programs = printed.map(|(_, programs)| programs)
                    .unwrap_or_else(|| crate::game::artifacts::LiveAbilityPrograms::single(&[]));
                    let observer = Observer {
                        source: card.reference(),
                        owner: card.owner,
                        controller: card.controller,
                        zone,
                    };
                    for (ability, is_granted) in printed_programs
                        .iter()
                        .map(|ability| (ability, false))
                        .chain(granted.iter().map(|ability| (ability, true)))
                    {
                        let AbilityKind::Triggered {
                            event: trigger_event,
                        } = &ability.kind
                        else {
                            continue;
                        };
                        // Class children must be active at discovery, before
                        // testing subscriptions or consuming turn limits.
                        if !is_granted && zone == Zone::Battlefield
                            && let Some((definition, _)) = printed
                            && !crate::game::layers::component_ability_active(
                                state,
                                card, definition, &ability.id,
                            )
                        {
                            continue;
                        }
                        if matches!(ability.instructions.as_slice(), [
                            crate::game::artifacts::Operation::OfferManaForOpponentsIslands
                        ]) && super::mana_added_by_ability_this_turn(
                            state, observer.controller, observer.source, &ability.id,
                        )? {
                            continue;
                        }
                        for subscription in trigger_event.subscriptions() {
                            let mut contexts = resolve(state, &read, subscription, observer)?
                                .into_iter().peekable();
                            if contexts.peek().is_none() {
                                continue;
                            }
                            if !condition_holds(
                                state,
                                catalog,
                                subscription,
                                observer.controller,
                                Some(observer.source),
                            )? {
                                continue;
                            }
                            let spec_card = if is_granted {
                                card.definition.clone()
                            } else {
                                printed_card_id
                                    .unwrap_or(card.definition.as_str())
                                    .to_string()
                            };
                            let granted_body =
                                is_granted.then(|| pack_granted_trigger_body(ability));
                            let spec = TriggerSpec {
                                source: Some(observer.source),
                                controller: observer.controller,
                                card: spec_card,
                                ability: ability.id.clone(),
                            };
                            let damage = damage_source_for_object(state, catalog, observer.source)?;
                            pending.extend(contexts.map(|context| (
                                spec.clone(), context, damage, observer,
                                subscription.limit, granted_body.clone(),
                            )));
                            break;
                        }
                    }
                }
            }
        }
    }
    let mut admitted = Vec::with_capacity(pending.len());
    for (spec, context, source_damage, observer, limit, granted_body) in pending {
        if claim_observer_limit(state, limit, observer, &spec.ability)? {
            admitted.push((spec, context, source_damage, limit.is_none(), granted_body));
        }
    }
    enqueue_granted_discoveries_with_multipliers(state, catalog, event, admitted)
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
    super::initiative::publish_upkeep(state, catalog, active, step, event)?;
    let echo_eligible = if records_upkeep {
        super::turn_occurrences::echo_upkeep_eligible(state, event, active).to_vec()
    } else {
        Vec::new()
    };
    let step_zones: &[Zone] = if catalog.schema_version() >= 6 {
        &[Zone::Battlefield, Zone::Graveyard, Zone::Command]
    } else {
        &[Zone::Battlefield, Zone::Graveyard]
    };
    let allow_attached_step = catalog.schema_version() >= 6;
    publish_timing_subscribers_with_read(
        state,
        catalog,
        event,
        step_zones,
        |state, read, subscription, observer| {
            if subscription.timing == super::Timing::Echo {
                return Ok((observer.zone == Zone::Battlefield
                    && observer.controller == active
                    && echo_eligible.contains(&observer.source))
                .then_some(TriggerContext::ActualStep {
                    event,
                    turn: number,
                    source_owner: observer.owner,
                }));
            }
            Ok(
                step_matches_in_state(
                    state,
                    read,
                    allow_attached_step,
                    subscription,
                    observer,
                    event,
                    number,
                    active,
                    step,
                )?
                .then_some(TriggerContext::ActualStep {
                    event,
                    turn: number,
                    source_owner: observer.owner,
                }),
            )
        },
    )?;
    if step == Step::Upkeep {
        for (source, _) in crate::game::scheduler::suspend::upkeep_candidates(state, active) {
            enqueue_suspend(state, catalog, source, event, TriggerContext::ActualStep {
                event, turn: number, source_owner: active,
            })?;
        }
    }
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
        Step::EndCombat => {
            super::advance_delays(state, super::DelayClock::EndOfCombat { turn: number })?
        }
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
    let phased_out: Vec<_> = updates.iter().filter(|row| row.after.is_some()).map(|row| row.object).collect();
    let enlisted_power = phasing_enlisted_power(state, catalog, &phased_out)?;
    let attached_damage_sources = phasing_attached_damage_sources(state, catalog, &phased_out)?;
    state.apply_phase_status_updates(&updates)?;
    emit_caused(state, boundary, EventKind::PermanentPhased {
        active, phased_in, phased_out, enlisted_power, attached_damage_sources,
    })?;
    Ok(())
}

/// Release the cohorts linked to sources that actually left the battlefield.
pub(super) fn commit_departure_phase_returns(
    state: &mut State,
    arrivals: &[super::ZoneArrival],
) -> Result<(), EventError> {
    let mut updates = Vec::new();
    let mut events = Vec::new();
    for arrival in arrivals.iter().filter(|arrival|
        arrival.departure.origin == Zone::Battlefield && arrival.destination != Zone::Battlefield)
    {
        let released = crate::game::layers::plan_departure_phase_in(state, &[arrival.previous])
            .map_err(EventError::Dependency)?;
        if !released.is_empty() {
            let mut phased_in: Vec<_> = released.iter().map(|row| row.object).collect();
            phased_in.sort_unstable();
            events.push((arrival.event, arrival.departure.controller, phased_in));
            updates.extend(released);
        }
    }
    if events.is_empty() {
        return Ok(());
    }
    if !super::has_event_time(state) {
        return Err(EventError::Invalid("phase hold returns require their exact event time"));
    }
    super::history::reserve_event_ids(state, events.len(), "phase release event ID exhausted")?;
    state.apply_phase_status_updates(&updates)?;
    for (cause, controller, phased_in) in events {
        emit_caused(state, cause, EventKind::PermanentPhased {
            active: controller,
            phased_in,
            phased_out: Vec::new(),
            enlisted_power: Vec::new(),
            attached_damage_sources: Vec::new(),
        })?;
    }
    Ok(())
}

/// Publish one effect-driven phase-out (CR 702.26) from the current effect resolver.
pub fn commit_effect_phase_out(
    state: &mut State,
    catalog: &Catalog,
    entry: &crate::game::scheduler::StackEntry,
    roots: &[ObjectRef],
    requested: crate::game::layers::PhaseReturn,
) -> Result<Option<EventId>, EventError> {
    if catalog.schema_version() < 6
        || !super::has_event_time(state)
        || crate::game::scheduler::stack(state).last() != Some(entry)
    {
        return Err(EventError::Invalid(
            "effect phase-out requires a resolving v6 effect with event time",
        ));
    }
    let cause = crate::game::effects::cause(entry)
        .or_else(|| copied_phase_trigger_event(state, entry))
        .or_else(|| equipped_phasing_activation(state, entry).map(|(event, _)| event.id))
        .or(entry.public_announcement)
        .filter(|&id| super::event_at(state, id).is_some())
        .ok_or(EventError::Invalid(
            "effect phase-out requires its originally announced effect",
        ))?;
    let updates = crate::game::layers::plan_phase_out(state, roots, requested)
        .map_err(EventError::Dependency)?;
    if updates.is_empty() {
        return Ok(None);
    }
    if !updates.iter().all(|row| row.after.is_some()) {
        return Err(EventError::Invalid(
            "effect phase-out plan may only phase permanents out",
        ));
    }
    let mut phased_out: Vec<ObjectRef> = updates.iter().map(|row| row.object).collect();
    phased_out.sort();
    phased_out.dedup();
    next_event_id(state, "event ID exhausted")?;
    let enlisted_power = phasing_enlisted_power(state, catalog, &phased_out)?;
    let attached_damage_sources = phasing_attached_damage_sources(state, catalog, &phased_out)?;
    state.apply_phase_status_updates(&updates)?;
    let id = emit_caused(
        state,
        cause,
        EventKind::PermanentPhased {
            active: entry.object.controller,
            phased_in: Vec::new(),
            phased_out,
            enlisted_power,
            attached_damage_sources,
        },
    )?;
    Ok(Some(id))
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
        let zones: &[Zone] = if catalog.schema_version() >= 6 {
            &[Zone::Battlefield, Zone::Graveyard]
        } else {
            &[Zone::Battlefield]
        };
        publish_timing_subscribers_with_read(
            state, catalog, event, zones,
            |state, _, subscription, observer| {
                let matched = match subscription.timing {
                    super::Timing::AttachedPlayerDraw | super::Timing::AttachedOpponentDraw => {
                        observer.zone == Zone::Battlefield
                            && subscription.source.zone() == observer.zone
                            && (subscription.timing != super::Timing::AttachedOpponentDraw
                                || seat != observer.controller)
                            && state.object(observer.source).is_ok_and(|source|
                                source.attached_to == Some(AttachmentTarget::Player(seat)))
                    }
                    super::Timing::ActivePlayerSecondDraw => observer.zone == Zone::Battlefield
                        && facts.ordinal == 2 && event_active_player(state, event) == Some(seat),
                    super::Timing::OpponentDrawExceptFirstDrawStep => catalog.schema_version() >= 6
                        && observer.zone == Zone::Battlefield && seat != observer.controller
                        && super::draw_progress::is_draw_beyond_first_own_step(state, seat, event),
                    super::Timing::OpponentOffTurnDraw => catalog.schema_version() >= 6
                        && observer.zone == Zone::Battlefield && seat != observer.controller
                        && event_active_player(state, event).is_some_and(|active| active != seat),
                    _ => matches_draw(subscription, observer, seat, facts),
                };
                Ok(matched.then_some(TriggerContext::Draw { event }))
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
        .or_else(|| crate::game::effects::granted_definition(catalog, entry))
        .ok_or(EventError::Invalid("resolving trigger ability is absent"))?;
    let AbilityKind::Triggered { event } = &ability.kind else {
        return Ok(true);
    };
    let subscription = match event {
        TriggerEvent::SelfSpellCastAfterPriorCast => {
            let TriggerContext::Cast { spell, caster } = entry.trigger_context else { return Ok(false) };
            let Some(receipt) = entry.trigger_occurrence else { return Ok(false) };
            return Ok(entry.object.source == Some(spell) && entry.object.controller == caster
                && super::event_time(state, receipt.cause).is_some_and(|time| time.turn_sequence == state.turn_sequence())
                && self_cast_after_prior_cast(state, receipt.cause, spell, caster));
        }
        TriggerEvent::Subscription(subscription) => subscription,
        TriggerEvent::Subscriptions(subscriptions) => {
            if subscriptions
                .iter()
                .all(|sub| sub.intervening.is_none() && sub.timing != super::Timing::Echo)
            {
                return Ok(true);
            }
            let Some(source) = entry.object.source else {
                return Ok(false);
            };
            let Some(receipt) = entry.trigger_occurrence else {
                return Err(EventError::Invalid(
                    "multi-subscription trigger lacks its exact trigger occurrence",
                ));
            };
            let Some(occurrence) =
                bound_occurrence(state, catalog, receipt.cause, entry.trigger_context)?
            else {
                return Err(EventError::Invalid(
                    "multi-subscription trigger lacks its bound occurrence",
                ));
            };
            let Some(matched) = occurrence.matching_subscription(
                Some(state),
                Some(catalog),
                event,
                source,
                entry.object.controller,
            )
            else {
                return Err(EventError::Invalid(
                    "multi-subscription trigger does not match its originating occurrence",
                ));
            };
            matched
        }
        TriggerEvent::DamageDealtFiltered {
            intervening: Some(condition),
            ..
        }
        | TriggerEvent::DiesObserverFiltered {
            intervening: Some(condition),
            ..
        } => {
            let Some(source) = entry.object.source else {
                return Ok(false);
            };
            return condition.holds(
                state,
                catalog,
                MatchContext {
                    controller: entry.object.controller,
                    source: Some(source),
                },
            );
        }
        _ => return Ok(true),
    };
    if matches!(subscription.timing, Timing::Attack {
        subject: AttackSubject::SourceFirstAttackAtMostLife,
    }) {
        let TriggerContext::Attack { declaration, member, attacker, recipient } = entry.trigger_context
            else { return Ok(false) };
        if entry.object.source != Some(attacker) || !declared_member(state, declaration, member, attacker, recipient) {
            return Ok(false);
        }
        let Some(AttackRecipient::Player(defender)) =
            combat::attack_recipient_for_declaration(state, declaration, attacker).map_err(facts_error)?
        else {
            return Ok(false);
        };
        let player = state.player(defender)?;
        return Ok(player.in_game && state.live_seats().all(|seat|
            state.player(seat).is_ok_and(|candidate| candidate.life <= player.life)));
    }
    // Solved text grants an ability while solved. Once that ability has
    // triggered, it resolves independently of the current source.
    if subscription.intervening == Some(super::InterveningCondition::CaseSolved) {
        return Ok(true);
    }
    if is_grouped_life_attack(subscription) {
        let TriggerContext::Attack { recipient, .. } = entry.trigger_context
            else { return Err(EventError::Invalid("grouped attack lost its attacked seat")) };
        return opponent_has_more_life(state, entry.object.controller, recipient, false);
    }
    if tracks_defended_attack(ability) {
        let TriggerContext::Attack { declaration, member, attacker, recipient } = entry.trigger_context
        else { return Err(EventError::Invalid("defended attack lacks its declaration")) };
        if !declared_member(state, declaration, member, attacker, recipient) {
            return Err(EventError::Invalid("defended attack changed its declaration member"));
        }
        let decl = event_kind(state, declaration).and_then(attack_declaration)
            .ok_or(EventError::Invalid("defended attack lost its declaration"))?;
        let mut count = 0;
        for (index, row) in decl.members.iter().enumerate() {
            let context = TriggerContext::Attack {
                declaration,
                member: u32::try_from(index).map_err(|_| EventError::Invalid("attack member overflow"))?,
                attacker: row.facts.reference,
                recipient: row.recipient,
            };
            if attack_recipient_for_trigger(state, &context)?
                .is_some_and(|target| defends_player_or_walker(target, entry.object.controller))
            {
                count += 1;
            }
        }
        return Ok(count >= 2);
    }
    if matches!(subscription.timing, super::Timing::SpellCast {
        increment_paid_mana_exceeds_source_size: true, ..
    }) {
        let (Some(source), Some(receipt), TriggerContext::Cast { spell, caster }) =
            (entry.object.source, entry.trigger_occurrence, entry.trigger_context)
        else {
            return Err(EventError::Invalid("Increment lacks its bound cast"));
        };
        let Some(EventKind::SpellCast { source: actual, seat, spent, facts: Some(facts), .. }) =
            event_kind_at(state, receipt.cause)
        else {
            return Err(EventError::Invalid("Increment lacks its committed payment"));
        };
        if *actual != spell || *seat != caster || caster != entry.object.controller
            || facts.reference != spell || facts.controller != caster
        {
            return Err(EventError::Invalid("Increment cast context differs from receipt"));
        }
        let read = crate::game::layers::CharacteristicRead::new(state, catalog);
        return increment_holds(&read, source, *spent);
    }
    if subscription.timing == super::Timing::Echo {
        return Ok(
            matches!(entry.trigger_context, TriggerContext::ActualStep { event, .. }
            if entry.object.source.is_some_and(|source| super::turn_occurrences::echo_upkeep_condition_holds(
                state, event, entry.object.controller, source,
            ))),
        );
    }
    if let Some(guard @ (super::InterveningCondition::EnteringOpponentHadOtherLand
        | super::InterveningCondition::EnteringOpponentHasMoreLands)) = subscription.intervening.as_ref()
    {
        let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
            return Err(EventError::Invalid("land entry condition lacks its arrival"));
        };
        if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event) {
            return Err(EventError::Invalid("land entry condition changed its occurrence"));
        }
        return opponent_land_condition(state, catalog, guard, entry.object.controller, subject, event);
    }
    if let Some(super::InterveningCondition::OtherEnteredLandSubtypeCount { subtype, minimum }) =
        subscription.intervening.as_ref()
    {
        let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
            return Err(EventError::Invalid("other-land condition lacks its exact arrival"));
        };
        if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event) {
            return Err(EventError::Invalid("other-land condition changed its occurrence"));
        }
        return super::entry_observers::other_entered_land_subtype_count(
            state, catalog, entry.object.controller, subject, event, subtype, *minimum,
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
    if let Some(super::InterveningCondition::EntryComparison { comparison }) = &subscription.intervening {
        let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
            return Err(EventError::Invalid("entry comparison lacks its member"));
        };
        if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event) {
            return Err(EventError::Invalid("entry comparison changed the occurrence"));
        }
        let Some(source) = entry.object.source else { return Ok(false) };
        return entry_comparison_holds(state, catalog, *comparison, source, entry.object.controller, subject, event);
    }
    if subscription.intervening == Some(super::InterveningCondition::EvolveEntrantLarger) {
        let Some(source) = entry.object.source else {
            return Ok(false);
        };
        let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
            return Err(EventError::Invalid(
                "evolve check lacks its exact originating event",
            ));
        };
        if !entry
            .trigger_occurrence
            .is_some_and(|receipt| receipt.cause == event)
        {
            return Err(EventError::Invalid(
                "evolve check differs from its actual trigger occurrence",
            ));
        }
        return evolve_entrant_larger_holds(state, catalog, source, subject);
    }
    if let Some(super::InterveningCondition::SourceEntryCastPopulation { population }) =
        subscription.intervening.as_ref()
    {
        let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
            return Err(EventError::Invalid("entry cast population lacks its originating arrival"));
        };
        if Some(subject) != entry.object.source
            || !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
        {
            return Err(EventError::Invalid("entry cast population differs from the original trigger"));
        }
        return entry_cast_population::holds(state, catalog, entry.object.controller, subject, event, population);
    }
    if let Some(super::InterveningCondition::SourceEntryCast {
        origin,
        caster,
        spent_color,
        paid_treasure,
    }) = subscription.intervening.as_ref()
    {
        if entry.is_copy
            && crate::game::artifacts::Operation::is_cast_entry_graveyard_exchange(&ability.instructions)
        {
            let subject = entry.object.source.ok_or(EventError::Invalid("copied entry exchange lost its source"))?;
            let event = crate::game::scheduler::placement::original_trigger_cause(state, entry)
                .map_err(|_| EventError::Invalid("copied entry exchange lost its original cast occurrence"))?;
            return Ok(source_entry_cast_holds(
                state, entry.object.controller, subject, event, *origin, *caster, *spent_color, *paid_treasure,
            ));
        }
        let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
            return Err(EventError::Invalid(
                "entry cast check lacks its exact originating event",
            ));
        };
        if Some(subject) != entry.object.source
            || !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
        {
            return Err(EventError::Invalid(
                "entry cast check differs from its actual trigger occurrence",
            ));
        }
        return Ok(source_entry_cast_holds(
            state,
            entry.object.controller,
            subject,
            event,
            *origin,
            *caster,
            *spent_color,
            *paid_treasure,
        ));
    }
    if let Some(guard @ (super::InterveningCondition::RavenousEntry
        | super::InterveningCondition::TributeUnpaid
        | super::InterveningCondition::SourceMadnessPaid
        | super::InterveningCondition::SourceEvoked
        | super::InterveningCondition::SourceSurgePaid
        | super::InterveningCondition::SourceGiftPromised)) = subscription.intervening.as_ref()
    {
        let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
            return Err(EventError::Invalid("entry condition lacks its exact arrival"));
        };
        if Some(subject) != entry.object.source
            || !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
        {
            return Err(EventError::Invalid("entry condition differs from the trigger occurrence"));
        }
        return Ok(entry_receipt_holds(state, guard, subject, event));
    }
    if let Some(super::InterveningCondition::SourceEntryDeclaredCastCost { instance_ids }) =
        subscription.intervening.as_ref()
    {
        let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
            return Err(EventError::Invalid(
                "entry declared-cost check lacks its exact originating event",
            ));
        };
        if Some(subject) != entry.object.source
            || !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
        {
            return Err(EventError::Invalid(
                "entry declared-cost check differs from its actual trigger occurrence",
            ));
        }
        return Ok(source_entry_bargained_holds(
            state,
            catalog,
            subject,
            event,
            instance_ids,
        ));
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

fn opponent_land_condition(
    state: &State,
    catalog: &Catalog,
    guard: &super::InterveningCondition,
    controller: SeatId,
    subject: ObjectRef,
    event: EventId,
) -> Result<bool, EventError> {
    let Some(EventKind::ZoneChanged {
        origin, destination: Zone::Battlefield, to: Some(entered), entry: Some(facts), ..
    }) = event_kind(state, event) else {
        return Ok(false);
    };
    let entrant = facts.controller;
    if *origin == Zone::Battlefield || *entered != subject || facts.reference != subject
        || !facts.has_type(CardType::Land) || entrant == controller
        || !state.player(entrant)?.in_game || !state.player(controller)?.in_game
    {
        return Ok(false);
    }
    match guard {
        super::InterveningCondition::EnteringOpponentHadOtherLand => {
            // All committed members of a simultaneous entry count. The first
            // journal row alone cannot establish which land entered first.
            let rows = crate::game::layers::current_turn_events(state).map_err(EventError::Dependency)?;
            Ok(rows.iter().any(|row| row.id == event) && rows.iter().any(|row| {
                matches!(&row.kind, EventKind::ZoneChanged {
                    origin, destination: Zone::Battlefield, to: Some(other), entry: Some(before), ..
                } if *origin != Zone::Battlefield && *other != subject && before.reference == *other
                    && before.controller == entrant && before.has_type(CardType::Land))
            }))
        }
        super::InterveningCondition::EnteringOpponentHasMoreLands => {
            let read = crate::game::layers::CharacteristicRead::new(state, catalog);
            let mut ours = 0usize;
            let mut theirs = 0usize;
            for card in state.battlefield().filter(|card| !card.phased_out) {
                if let Some(facts) = read.current(card.reference()).map_err(EventError::Dependency)?
                    && facts.has_type(CardType::Land)
                {
                    if facts.controller == controller { ours += 1; }
                    if facts.controller == entrant { theirs += 1; }
                }
            }
            Ok(theirs > ours)
        }
        _ => Err(EventError::Invalid("invalid opponent land condition")),
    }
}

/// CR 702.100a: evolve compares live power and toughness of the entering
/// creature against the evolve source (`entrant.power > source.power ||
/// entrant.toughness > source.toughness`).
fn evolve_entrant_larger_holds(
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    subject: ObjectRef,
) -> Result<bool, EventError> {
    let Some(source_facts) =
        current_characteristics(state, catalog, source).map_err(facts_error)?
    else {
        return Ok(false);
    };
    let Some(subject_facts) =
        current_characteristics(state, catalog, subject).map_err(facts_error)?
    else {
        return Ok(false);
    };
    let (Some(sp), Some(st), Some(ep), Some(et)) = (
        source_facts.power,
        source_facts.toughness,
        subject_facts.power,
        subject_facts.toughness,
    ) else {
        return Ok(false);
    };
    Ok(ep > sp || et > st)
}

fn entry_comparison_holds(
    state: &State,
    catalog: &Catalog,
    comparison: super::EntryComparison,
    source: ObjectRef,
    controller: SeatId,
    subject: ObjectRef,
    event: EventId,
) -> Result<bool, EventError> {
    use super::EntryComparison;
    let Some(EventKind::ZoneChanged {
        origin, from, destination: Zone::Battlefield, to: Some(arrived), entry: Some(facts), details, ..
    }) = event_kind(state, event) else { return Ok(false) };
    if *origin == Zone::Battlefield || *arrived != subject || facts.reference != subject {
        return Ok(false);
    }
    let controlled = facts.controller == controller && facts.has_type(CardType::Creature);
    match comparison {
        EntryComparison::ControlledOneOne => {
            if !controlled || !state.object(subject).is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out) {
                return Ok(false);
            }
            Ok(current_characteristics(state, catalog, subject).map_err(facts_error)?
                .is_some_and(|live| live.power == Some(1) && live.toughness == Some(1)))
        }
        EntryComparison::OtherGreaterPower => {
            if !controlled || source == subject
                || !state.object(source).is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
            {
                return Ok(false);
            }
            let source_power = current_characteristics(state, catalog, source).map_err(facts_error)?
                .and_then(|live| live.power);
            let power = if state.object(subject).is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out) {
                current_characteristics(state, catalog, subject).map_err(facts_error)?.and_then(|live| live.power)
            } else {
                super::departures::departure(state, subject)
                    .filter(|receipt| receipt.event > event && receipt.before.origin == Zone::Battlefield)
                    .and_then(|receipt| receipt.effective()).and_then(|prior| prior.power)
            };
            Ok(matches!((source_power, power), (Some(a), Some(b)) if b > a))
        }
        EntryComparison::TwoOtherCreatures => {
            if !facts.has_type(CardType::Creature) { return Ok(false); }
            let read = crate::game::layers::CharacteristicRead::new(state, catalog);
            let mut found = 0;
            for card in state.battlefield().filter(|card| !card.phased_out && card.reference() != subject) {
                if read.current(card.reference()).map_err(facts_error)?.is_some_and(|live| live.has_type(CardType::Creature)) {
                    found += 1;
                    if found >= 2 { return Ok(true); }
                }
            }
            Ok(false)
        }
        EntryComparison::SelfOrControlledHigherToughness => Ok(source == subject ||
            (controlled && matches!((facts.power, facts.toughness), (Some(p), Some(t)) if t > p))),
        EntryComparison::ControlledNontokenNotCastFromOwnHand => {
            if !controlled || details.as_ref().is_none_or(|details| details.token) {
                return Ok(false);
            }
            if *origin != Zone::Stack {
                return Ok(true);
            }
            let Some(spell) = from else { return Ok(false) };
            if spell.id != subject.id || spell.incarnation.checked_add(1) != Some(subject.incarnation) {
                return Ok(false);
            }
            let cast = event_at(state, event).and_then(|row| row.cause)
                .and_then(|cause| event_kind(state, cause));
            Ok(matches!(cast, Some(EventKind::SpellCast { source, seat, origin, .. })
                if source == spell && (*seat != controller || *origin != Zone::Hand)))
        }
        EntryComparison::SelfOrControlledNonhandCast | EntryComparison::OtherUncastNontoken => {
            let cast = if *origin == Zone::Stack {
                let Some(spell) = from else { return Ok(false) };
                if spell.id != subject.id || spell.incarnation.checked_add(1) != Some(subject.incarnation) {
                    return Ok(false);
                }
                super::journal(state).iter().rev().skip_while(|row| row.id >= event)
                    .find_map(|row| match &row.kind {
                        EventKind::SpellCast { source, seat, origin, .. } if source == spell => Some((*seat, *origin)),
                        _ => None,
                    })
            } else { None };
            if comparison == EntryComparison::SelfOrControlledNonhandCast {
                Ok((source == subject || controlled)
                    && cast.is_some_and(|(seat, zone)| seat == controller && zone != Zone::Hand))
            } else {
                // Non-token creatures arriving from the stack require an
                // actual cast receipt. A missing record cannot prove noncast.
                Ok(controlled && source != subject && *origin != Zone::Stack)
            }
        }
    }
}

fn entry_receipt_holds(
    state: &State,
    guard: &super::InterveningCondition,
    subject: ObjectRef,
    event: EventId,
) -> bool {
    let Some(EventKind::ZoneChanged {
        from, origin, to: Some(entered), destination: Zone::Battlefield, details, ..
    }) = event_kind(state, event) else {
        return false;
    };
    if *entered != subject || *origin == Zone::Battlefield {
        return false;
    }
    match guard {
        super::InterveningCondition::SourceSurgePaid => {
            paid_entry_method::entered_using_surge(state, subject, event)
        }
        super::InterveningCondition::SourceEvoked => {
            let Some(spell) = from else { return false };
            if *origin != Zone::Stack || spell.id != subject.id
                || spell.incarnation.checked_add(1) != Some(subject.incarnation)
            {
                return false;
            }
            super::event_at(state, event).and_then(|arrival| arrival.cause)
                .is_some_and(|cast| cast < event && matches!(
                    event_kind(state, cast),
                    Some(EventKind::SpellCast { source, origin: Zone::Hand, evoked: true, .. })
                        if source == spell
                ))
        }
        super::InterveningCondition::SourceMadnessPaid | super::InterveningCondition::SourceGiftPromised => {
            let (Some(spell), Some(details)) = (from, details) else { return false };
            if *origin != Zone::Stack || spell.id != subject.id
                || spell.incarnation.checked_add(1) != Some(subject.incarnation)
            { return false; }
            let madness = *guard == super::InterveningCondition::SourceMadnessPaid;
            let cast = if madness { details.madness_cast } else { details.promised_gift.map(|pair| pair.0) };
            cast.is_some_and(|cast| cast < event && matches!(
                event_kind(state, cast),
                Some(EventKind::SpellCast { source, seat, origin, .. })
                    if source == spell && (if madness { *origin == Zone::Exile }
                        else { details.promised_gift.is_some_and(|(_, recipient)| recipient != *seat) })
            ))
        }
        super::InterveningCondition::TributeUnpaid => {
            details.as_ref().and_then(|d| d.unpaid_tribute_link.as_deref()) == Some("tribute")
        }
        super::InterveningCondition::RavenousEntry if *origin == Zone::Stack => {
            let Some(spell) = from else { return false };
            if spell.id != entered.id || spell.incarnation.checked_add(1) != Some(entered.incarnation) {
                return false;
            }
            super::journal(state).iter().rev().skip_while(|row| row.id >= event)
                .find_map(|row| match &row.kind {
                    EventKind::SpellCast { source, announced_x, .. } if source == spell =>
                        Some(announced_x.is_some_and(|x| x >= 5)),
                    _ => None,
                }).unwrap_or(false)
        }
        _ => false,
    }
}

#[allow(clippy::too_many_arguments)]
fn source_entry_bargained_holds(
    state: &State,
    catalog: &Catalog,
    subject: ObjectRef,
    event: EventId,
    instance_ids: &[String],
) -> bool {
    let Some(EventKind::ZoneChanged {
        from: Some(stack_ref),
        origin: Zone::Stack,
        to: Some(entering),
        destination: Zone::Battlefield,
        ..
    }) = event_kind(state, event)
    else {
        return false;
    };
    if *entering != subject {
        return false;
    }
    let Some((cast_id, cast_seat, cast_ability)) = super::journal(state)
        .iter()
        .rev()
        .skip_while(|row| row.id >= event)
        .find_map(|row| match &row.kind {
            EventKind::SpellCast {
                seat,
                source,
                ability,
                ..
            } if *source == *stack_ref => Some((row.id, *seat, ability.as_str())),
            _ => None,
        })
    else {
        return false;
    };
    let Some(bargain) = catalog
        .ability(cast_ability)
        .and_then(|ab| ab.costs.as_ref())
        .and_then(|spec| spec.bargain.as_ref())
    else {
        return false;
    };
    if !instance_ids.iter().any(|id| id == &bargain.instance_id) {
        return false;
    }
    // Stop at any earlier cast of the same (seat, ability) so a prior bargained
    // cast cannot leak into a later unpaid recast.
    for row in super::journal(state)
        .iter()
        .rev()
        .skip_while(|row| row.id >= cast_id)
    {
        match &row.kind {
            EventKind::SpellCast { seat, ability, .. }
                if *seat == cast_seat && ability.as_str() == cast_ability =>
            {
                break;
            }
            EventKind::ZoneChanged {
                from: Some(sacrificed),
                origin: Zone::Battlefield,
                ..
            } if super::paid_selected_departure(
                state,
                *sacrificed,
                row.id,
                cast_seat,
                cast_ability,
                crate::game::artifacts::cost::CostSlotId::BARGAIN_SACRIFICE,
                0,
                super::PaidDepartureKind::Sacrifice,
            )
            .is_ok_and(|receipt| receipt.before.controller == cast_seat) =>
            {
                return true;
            }
            _ => {}
        }
    }
    false
}

/// Check mana actually spent on this incarnation's cast. The trigger may be
/// controlled by someone other than the caster. A noncast entry spent no mana.
pub(crate) fn entry_spent_color(
    state: &State,
    subject: ObjectRef,
    event: EventId,
    color: crate::game::artifacts::ManaColor,
) -> Result<bool, EventError> {
    let Some(EventKind::ZoneChanged {
        origin, to: Some(entered), destination: Zone::Battlefield, ..
    }) = event_kind(state, event) else {
        return Err(EventError::Invalid("entry payment has no battlefield arrival"));
    };
    if *entered != subject || *origin == Zone::Battlefield {
        return Err(EventError::Invalid("entry payment belongs to a different incarnation"));
    }
    if *origin != Zone::Stack {
        return Ok(false);
    }
    let controller = state.object(subject)?.controller;
    Ok(source_entry_cast_holds(state, controller, subject, event, None,
        super::CasterScope::Any, Some(color), false))
}

pub(crate) fn self_entry_mana_spent(
    state: &State,
    source: ObjectRef,
    arrival: EventId,
) -> Result<u32, EventError> {
    let movement = event_at(state, arrival)
        .ok_or(EventError::Invalid("entry mana amount lost its arrival"))?;
    let EventKind::ZoneChanged {
        origin, destination: Zone::Battlefield, from, to: Some(entered), ..
    } = &movement.kind else {
        return Err(EventError::Invalid("entry mana amount requires a battlefield arrival"));
    };
    if *entered != source || *origin == Zone::Battlefield {
        return Err(EventError::Invalid("entry mana amount changed its source incarnation"));
    }
    if *origin != Zone::Stack {
        return Ok(0);
    }
    let cast = movement.cause.and_then(|cause| event_at(state, cause))
        .filter(|row| row.id < movement.id)
        .ok_or(EventError::Invalid("entry mana amount lacks its source cast"))?;
    let EventKind::SpellCast { source: spell, spent, .. } = &cast.kind else {
        return Err(EventError::Invalid("entry mana amount lacks a committed cast payment"));
    };
    if *from != Some(*spell) || spell.id != source.id
        || spell.incarnation.checked_add(1) != Some(source.incarnation)
    {
        return Err(EventError::Invalid("entry mana amount changed its cast incarnation"));
    }
    spent.iter().try_fold(0u32, |sum, amount| sum.checked_add(*amount)
        .ok_or(EventError::Invalid("entry mana amount overflowed")))
}

fn source_entry_cast_holds(
    state: &State,
    controller: SeatId,
    subject: ObjectRef,
    event: EventId,
    origin: Option<Zone>,
    caster: super::CasterScope,
    spent_color: Option<crate::game::artifacts::ManaColor>,
    paid_treasure: bool,
) -> bool {
    let Some(EventKind::ZoneChanged {
        from: Some(stack_ref),
        origin: Zone::Stack,
        to: Some(entering),
        destination: Zone::Battlefield,
        ..
    }) = event_kind(state, event)
    else {
        return false;
    };
    if *entering != subject {
        return false;
    }
    let Some((cast_controller, cast_origin, spent, spent_sources)) = super::journal(state)
        .iter()
        .rev()
        .skip_while(|row| row.id >= event)
        .find_map(|row| match &row.kind {
            EventKind::SpellCast {
                seat,
                source,
                origin: cast_origin,
                spent,
                spent_sources,
                ..
            } if *source == *stack_ref => {
                Some((*seat, *cast_origin, *spent, spent_sources.as_slice()))
            }
            _ => None,
        })
    else {
        return false;
    };
    if let Some(expected) = origin
        && cast_origin != expected
    {
        return false;
    }
    if !caster.matches(controller, cast_controller) {
        return false;
    }
    if let Some(color) = spent_color
        && spent[color.index()] == 0
    {
        return false;
    }
    if paid_treasure {
        let used_treasure = spent_sources.iter().any(|portion| {
            portion.production_event.is_some_and(|prod_event| {
                super::mana_production::mana_was_produced_by_treasure(
                    state,
                    prod_event,
                    portion.source,
                ) == Some(true)
            })
        });
        if !used_treasure {
            return false;
        }
    }
    true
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

fn matches_permanent_activation(
    subscription: &super::Subscription,
    controller: SeatId,
    actor: SeatId,
    permanent_types: &[CardType],
) -> bool {
    let super::Timing::PermanentAbilityActivated { player, types_any } = &subscription.timing
    else { return false };
    subscription.source == super::SourceRoster::Battlefield
        && player.matches(controller, actor)
        && types_any.iter().any(|kind| permanent_types.contains(kind))
}

fn first_surveil_at(state: &State, event: EventId, actor: SeatId) -> bool {
    !super::journal(state).iter().rev().filter(|row| row.id < event)
        .take_while(|row| !matches!(row.kind, EventKind::Scheduler(SchedulerEvent::TurnBegan { .. })))
        .any(|row| matches!(row.kind, EventKind::LibraryAction {
            actor: prior, action: super::LibraryActionKind::Surveil { .. }, ..
        } if prior == actor))
}

fn matches_library_timing(
    first_surveil: bool,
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
    subscription.source.zone() == observer.zone
        && (*timing != super::LibraryTiming::FirstSurveilPlayer || first_surveil)
        && timing.actor(actor, owner, action).is_some_and(|seat| {
            let subject = if observer.zone == Zone::Graveyard {
                observer.owner
            } else {
                observer.controller
            };
            player.matches(subject, seat)
        })
}

pub(super) fn publish_library_subscribers(
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    result: super::CommittedLibraryAction,
) -> Result<(), EventError> {
    let first_surveil = matches!(result.kind, super::LibraryActionKind::Surveil { .. })
        && first_surveil_at(state, event, result.actor);
    publish_timing_subscribers(
        state,
        catalog,
        event,
        if catalog.schema_version() >= 6 {
            &[Zone::Battlefield, Zone::Graveyard]
        } else {
            &[Zone::Battlefield]
        },
        |subscription, observer| {
            Ok(matches_library_timing(
                first_surveil,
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

fn observes_effect_block(
    timing: &super::Timing, source: ObjectRef, controller: SeatId,
    attacker: ObjectRef, attacking_controller: SeatId, attached: &[ObjectRef],
) -> bool {
    use super::BecomesBlockedSubject;
    match timing {
        super::Timing::Block {
            subject: BlockSubject::SourceBecomesBlocked | BlockSubject::SourceBlocksOrBecomesBlocked,
        } | super::Timing::BecomesBlocked { subject: BecomesBlockedSubject::Source } => attacker == source,
        super::Timing::Block { subject: BlockSubject::AttachedCreature }
        | super::Timing::BecomesBlocked { subject: BecomesBlockedSubject::AttachedCreature } => attached.contains(&source),
        super::Timing::BecomesBlocked { subject: BecomesBlockedSubject::Controlled } => attacking_controller == controller,
        _ => false,
    }
}

pub(crate) fn discover_effect_block(
    state: &mut State, catalog: &Catalog, event: EventId, attacker: ObjectRef,
    controller: SeatId, attached: &[ObjectRef],
) -> Result<(), EventError> {
    publish_timing_subscribers(state, catalog, event, &[Zone::Battlefield], |subscription, observer| {
        Ok(observes_effect_block(&subscription.timing, observer.source, observer.controller,
            attacker, controller, attached).then_some(TriggerContext::None))
    })
}

/// Replay can match this occurrence even after the permanent has left play.
fn matches_face_up(
    subscription: &super::Subscription,
    source: ObjectRef,
    controller: SeatId,
    actor: SeatId,
    facts: &CharacteristicFacts,
) -> bool {
    let super::Timing::TurnedFaceUp { subject, predicate, actor: relation } = &subscription.timing
    else {
        return false;
    };
    subscription.source == super::SourceRoster::Battlefield
        && subscription.cardinality == super::Cardinality::EachMember
        && relation.matches(controller, actor)
        && subject.matches(source, facts.reference)
        && matches(facts, predicate, MatchContext { controller, source: Some(source) })
}

fn bound_timing_subscription(
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    subscription: &super::Subscription,
    source: ObjectRef,
) -> Result<bool, EventError> {
    let event = trigger.cause;
    if subscription.source == super::SourceRoster::Command && catalog.schema_version() < 6 {
        return Ok(false);
    }
    if matches!(
        subscription.timing,
        super::Timing::EquippedBlockedByCreature
            | super::Timing::GoadedCombatDamageToOpponent
            | super::Timing::ControlledCombatDamageToPlayer { .. }
            | super::Timing::SourceReceivesCombatDamage
    ) {
        return super::combat_observers::matches_receipt(state, trigger, subscription, source);
    }
    if matches!(subscription.timing, super::Timing::TokensCreated { .. }) {
        return super::token_observers::matches_receipt(state, catalog, trigger, subscription);
    }
    if matches!(subscription.timing, super::Timing::Renowned { .. }) {
        return Ok(catalog.schema_version() >= 6
            && super::renown::matches_receipt(state, trigger, subscription, source));
    }
    if let super::Timing::LifeGain { scope } = subscription.timing {
        return Ok(catalog.schema_version() >= 6
            && matches!(trigger.context, TriggerContext::Life { event: bound } if bound == event)
            && matches_life_gain(state, event, trigger.controller, scope));
    }
    if let super::Timing::Unblocked { subject } = &subscription.timing {
        let TriggerContext::Attack { declaration, member, attacker, recipient } = trigger.context
        else {
            return Ok(false);
        };
        return Ok(catalog.schema_version() >= 6
            && subscription.source == super::SourceRoster::Battlefield
            && subscription.cardinality == super::Cardinality::EachMember
            && *subject == AttackSubject::Source && source == attacker
            && matches!(event_kind(state, event),
                Some(EventKind::Combat(CombatEvent::AttackersUnblocked {
                    declaration: committed, attackers,
                })) if *committed == declaration && attackers.contains(&attacker))
            && declared_member(state, declaration, member, attacker, recipient));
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
                    block_occurrence_member(subject, source, prior)
                        != block_occurrence_member(subject, source, row)
                        || !matches_block_subject_row(
                            subject,
                            source,
                            trigger.controller,
                            attached_to,
                            prior,
                        )
                })
        }));
    }
    if let super::Timing::BecomesBlocked { subject } = subscription.timing {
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
        let index = pair as usize;
        let attached_to = state.object(source).ok().and_then(|card| card.attached_to);
        return Ok(pairs.get(index).is_some_and(|row| {
            matches_becomes_blocked_subject_row(subject, source, trigger.controller, attached_to, row)
                && pairs[..index].iter().all(|prior| {
                    !(prior.attacker == row.attacker
                        && matches_becomes_blocked_subject_row(
                            subject,
                            source,
                            trigger.controller,
                            attached_to,
                            prior,
                        ))
                })
        }));
    }
    if let super::Timing::BecomesBlockedBy { blocker } = &subscription.timing {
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
            row.attacker == source
                && matches_block_pair_attacker(
                    blocker.as_ref(),
                    row.blocker_facts.as_ref(),
                    trigger.controller,
                    source,
                )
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
    if let super::Timing::BlockCounterpartPair { counterpart } = &subscription.timing {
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
            let counterpart_facts = if row.blocker == source {
                row.attacker_facts.as_ref()
            } else if row.attacker == source {
                row.blocker_facts.as_ref()
            } else {
                return false;
            };
            matches_block_pair_attacker(
                counterpart.as_ref(),
                counterpart_facts,
                trigger.controller,
                source,
            )
        }));
    }
    if let super::Timing::Attack {
        subject:
            subject @ (AttackSubject::AttachedCreature
            | AttackSubject::SourceOrAttachedCreature
            | AttackSubject::SealedAttachedCreature
            | AttackSubject::AttachedAttackingAlone
            | AttackSubject::SourceAttackingMostLife
            | AttackSubject::SourceFirstAttackAtMostLife
            | AttackSubject::SourceAttackingOpponentWithMostLife
            | AttackSubject::SourceWithStrongerCoAttacker
            | AttackSubject::SourceWithMinTotalPower { .. }
            | AttackSubject::ControlledFirstCombat { .. }
            | AttackSubject::AttachedFirstCombat
            | AttackSubject::SourceFirstDeclaredAttackThisTurn
            | AttackSubject::AttackingAttachedPlayer
            | AttackSubject::AttachedWithMinAttackers { .. }
            | AttackSubject::SelfWithLegendaryCoAttacker
            | AttackSubject::SourceOrControlledCommanderAlone
            | AttackSubject::SelfWithoutOtherControlledSubtype { .. }
            | AttackSubject::TwoLegendaryAttackers | AttackSubject::TwoFlyingAttackers
                | AttackSubject::QualifiedPlayerBatch { .. }
                | AttackSubject::QualifiedDeclaration { .. }
                | AttackSubject::QualifiedPlayerOrPlaneswalker { .. }
                | AttackSubject::OpponentAttackRecipientGroup
            | AttackSubject::PlayerAttacked { .. }
            | AttackSubject::PlayerAttacks { .. }),
    } = &subscription.timing
    {
        if catalog.schema_version() < 6 {
            return Ok(false);
        }
        let TriggerContext::Attack {
            declaration,
            member,
            attacker,
            recipient,
        } = trigger.context
        else {
            return Ok(false);
        };
        if declaration != event || !declared_member(state, declaration, member, attacker, recipient) {
            return Ok(false);
        }
        if *subject == AttackSubject::SourceFirstAttackAtMostLife {
            // The discovery authenticated the live life-total comparison. Any
            // later life changes belong only to the resolution check.
            return Ok(source == attacker && matches!(recipient, AttackRecipient::Player(_))
                && is_first_source_declared_attack_at_event(state, declaration, source)
                && trigger.discovery.is_some_and(|id| matches!(event_kind(state, id),
                    Some(EventKind::TriggerDiscovered { occurrence }) if occurrence == trigger)));
        }
        if matches!(subject, AttackSubject::PlayerAttacked {
            defender: PlayerAttackedDefender::AttachedPlayer, attacker: PlayerAttackedAttacker::Any,
            min_attackers: 1, per_player: true,
        }) && catalog.ability(&trigger.ability).is_some_and(|ab|
            attached_player_attack_reward(ab).is_some() || matches!(ab.instructions.as_slice(),
            [crate::game::artifacts::Operation::CreateToken { .. },
                crate::game::artifacts::Operation::CreateAttackingOpponentToken { .. }])
            || matches!(ab.instructions.as_slice(),
                [crate::game::artifacts::Operation::OptionalControlled { optional }]
                    if optional.is_optional_declared_attacker_token()))
        {
            // Discovery checked the reciprocal attachment. Revalidate that exact
            // journal occurrence and first direct attack, not today's attachment.
            return Ok(matches!(recipient, AttackRecipient::Player(_))
                && trigger.discovery.is_some_and(|id| matches!(event_kind(state,id),
                    Some(EventKind::TriggerDiscovered { occurrence }) if occurrence == trigger))
                && event_kind(state, declaration).and_then(attack_declaration).is_some_and(|decl| {
                    decl.members[..member as usize].iter().all(|prior| prior.recipient != recipient)
                }));
        }
        return matches_attack_subject_in_state(
            state,
            catalog,
            declaration,
            member,
            attacker,
            source,
            trigger.controller,
            subject,
        );
    }
    if matches!(subscription.timing, super::Timing::TurnedFaceUp { .. }) {
        let TriggerContext::TurnedFaceUp { event: bound, permanent } = trigger.context else {
            return Ok(false);
        };
        let Some(EventKind::TurnedFaceUp { permanent: actual, controller, facts, .. }) =
            event_kind_at(state, event) else {
            return Ok(false);
        };
        return Ok(catalog.schema_version() >= 6 && bound == event
            && permanent == *actual && permanent == facts.reference
            && matches_face_up(subscription, source, trigger.controller, *controller, facts));
    }
    // `Cycled` is validated exclusively via `bound_cycled_subscription` from
    // `EventKind::Cycled`, never against ordinary `Discard` or other contexts.
    if matches!(
        subscription.timing,
        super::Timing::SpellCastOrCopy { .. }
            | super::Timing::Cycled
            | super::Timing::CardCycled { .. }
            | super::Timing::SelfExploited
            | super::Timing::SelfBecameMonstrous
            | super::Timing::SelfExerted { .. }
            | super::Timing::SelfEnlisted { .. }
            | super::Timing::LandPlayed { .. }
            | super::Timing::RoomFullyUnlocked { .. }
            | super::Timing::BecameTarget { .. }
            | super::Timing::CommittedCrime { .. }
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
    if let super::Timing::Expend { threshold } = subscription.timing {
        return Ok(catalog.schema_version() >= 6 && bound_expend(state, event, trigger, threshold));
    }
    if matches!(subscription.timing, super::Timing::SpellCast { .. }) {
        let TriggerContext::Cast { spell, caster } = trigger.context else {
            return Ok(false);
        };
        if catalog.schema_version() >= 6 {
            let Some(EventKind::SpellCast {
                source: cast_source,
                seat,
                facts: Some(facts),
                ..
            }) = event_kind(state, event)
            else {
                return Ok(false);
            };
            if spell != *cast_source
                || caster != *seat
                || facts.reference != spell
                || facts.controller != caster
            {
                return Ok(false);
            }
            if matches!(subscription.timing, super::Timing::SpellCast {
                increment_paid_mana_exceeds_source_size: true, ..
            }) {
                // validate_trigger_receipt already matched the immutable discovery.
                // Responses may have changed the source size since that event.
                return Ok(trigger.controller == caster
                    && subscription.timing == super::Timing::increment_cast()
                    && super::subscriptions::matches_spell_cast_base(
                        &subscription.timing, source, trigger.controller, facts,
                    ));
            }
            let read = crate::game::layers::CharacteristicRead::new(state, catalog);
            return matches_spell_cast_in_state(
                state,
                &read,
                event,
                &subscription.timing,
                source,
                trigger.controller,
            );
        }
        return Ok(
            bound_occurrence(state, catalog, event, trigger.context)?.is_some_and(|occurrence| {
                occurrence.matches_subscription_with_state(
                    Some(state),
                    Some(catalog),
                    subscription,
                    source,
                    trigger.controller,
                )
            }),
        );
    }
    if matches!(
        subscription.timing,
        super::Timing::Attack { .. }
            | super::Timing::EquippedCombatDamageToPlayer
            | super::Timing::SelfCombatDamage { .. }
            | super::Timing::SelfDamageDealt { .. }
            | super::Timing::DamageDealtToSelf { .. }
            | super::Timing::Life { .. }
    ) {
        let matched =
            bound_occurrence(state, catalog, event, trigger.context)?.is_some_and(|occurrence| {
                occurrence.matches_subscription_with_state(
                    Some(state),
                    Some(catalog),
                    subscription,
                    source,
                    trigger.controller,
                )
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
                catalog,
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
        if subscription.cardinality == super::Cardinality::OneOrMore {
            if catalog.schema_version() < 6
                || !matches!(subscription.timing, super::Timing::Discard {
                    player: crate::game::artifacts::trigger::PlayerRelation::Controller,
                })
                || subscription.validate().is_err()
            {
                return Ok(false);
            }
            return Ok(super::library_disclosure::discard_receipt(state, event)
                .is_some_and(|(owner, _)| owner == trigger.controller));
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
            actor,
            was_creature,
            recipient_controller,
        }) = event_kind_at(state, event)
        else {
            return Ok(false);
        };
        if *actual != subject || *amount == 0 {
            return Ok(false);
        }
        if subscription.limit == Some(UsageLimit::OncePerTurnOptionalResult) {
            return Ok(optional_result_counter_receipt(
                &subscription.timing, source, trigger.controller, subject, counter,
                *actor, *was_creature, *recipient_controller,
            ));
        }
        let Some(facts) = current_or_departed_facts(state, catalog, subject)? else {
            return Ok(false);
        };
        if let super::Timing::CounterPlaced { threshold: Some(threshold), .. } = subscription.timing
            && !counter_count_at_occurrence(state, event, subject, counter)
                .and_then(|after| after.checked_sub(*amount).map(|before| (before, after)))
                .is_some_and(|(before, after)| before < threshold && after >= threshold)
        {
            return Ok(false);
        }
        return Ok(matches_counter_placed(
            &subscription.timing,
            source,
            trigger.controller,
            &facts,
            counter,
            *amount,
            *actor,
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
        if let super::Timing::CounterRemoved { exile_source: true, owner_only, .. } = subscription.timing
            && (source != subject || state.retained_object_owner(subject.id) != Some(trigger.controller)
                || (owner_only && counter_removing_player(state, event) != Some(trigger.controller)))
        {
            return Ok(false);
        }
        let Some(facts) = current_or_departed_facts(state, catalog, subject)? else {
            return Ok(false);
        };
        let (before, after) = match counter_removed_range(state, event, subject, counter, *amount) {
            Some(range) => range,
            None => {
                if matches!(
                    &subscription.timing,
                    super::Timing::CounterRemoved {
                        last_only: true,
                        ..
                    }
                ) {
                    return Ok(false);
                }
                (*amount, 0)
            }
        };
        return Ok(matches_counter_removed(
            &subscription.timing,
            source,
            trigger.controller,
            &facts,
            counter,
            before,
            after,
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
            catalog,
            trigger,
            subscription,
            source,
        ));
    }
    if let TriggerContext::PermanentActivation { event: bound } = trigger.context {
        return Ok(catalog.schema_version() >= 6 && bound == event
            && matches!(event_kind(state, event),
                Some(EventKind::AbilityActivated { seat, permanent_types, .. })
                    if matches_permanent_activation(subscription, trigger.controller, *seat, permanent_types)));
    }
    if let TriggerContext::Library { event: bound } = trigger.context {
        return Ok(bound == event
            && matches!(event_kind(state, event),
                Some(EventKind::LibraryAction { actor, owner, action }) if matches_library_timing(
                    matches!(action, super::LibraryActionKind::Surveil { .. }) && first_surveil_at(state, event, *actor),
                    subscription,
                    Observer {
                        source, controller: trigger.controller, owner: trigger.controller,
                        zone: subscription.source.zone(),
                    },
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
        let source_owner = state
            .object(source)
            .ok()
            .map(|card| card.owner)
            .unwrap_or(trigger.controller);
        return Ok(actual == event
            && matches_zone_receipt(
                state,
                catalog,
                event,
                subject,
                subscription,
                observer(source_owner),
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
        ) if context == event => {
            let read = crate::game::layers::CharacteristicRead::new(state, catalog);
            step_matches_in_state(
                state,
                &read,
                catalog.schema_version() >= 6,
                subscription,
                observer(source_owner),
                event,
                turn,
                *active,
                *step,
            )?
        }
        (TriggerContext::None, Some(EventKind::Investigated { seat })) =>
            catalog.schema_version() == 6 && zone == Zone::Battlefield
                && *seat == trigger.controller
                && matches!(subscription.timing, super::Timing::FirstInvestigation)
                && super::investigations::is_first(state, event, *seat)
                && trigger.discovery.is_some_and(|id| matches!(super::event_at(state, id),
                    Some(Event { cause: Some(parent), kind: EventKind::TriggerDiscovered { occurrence }, .. })
                        if *parent == event && occurrence == trigger)),
        (
            TriggerContext::DayNightChanged { event: context },
            Some(EventKind::DayNightChanged { previous: Some(previous), current }),
        ) if context == event => catalog.schema_version() >= 6 && zone == Zone::Battlefield
            && previous != current && matches!(subscription.timing, super::Timing::DayNightChanged),
        (
            TriggerContext::Draw { event: context },
            Some(EventKind::CardDrawn {
                seat,
                facts: Some(facts),
            }),
        ) if context == event => {
            match subscription.timing {
                super::Timing::AttachedPlayerDraw | super::Timing::AttachedOpponentDraw => {
                    // Discovery captured the matching attachment at occurrence time.
                    catalog.schema_version() >= 6 && zone == Zone::Battlefield
                        && (subscription.timing != super::Timing::AttachedOpponentDraw
                            || *seat != trigger.controller)
                        && trigger.discovery.is_some_and(|id| matches!(super::event_at(state, id),
                            Some(Event { cause: Some(parent), kind: EventKind::TriggerDiscovered { occurrence }, .. })
                                if *parent == event && occurrence == trigger))
                }
                super::Timing::ActivePlayerSecondDraw => catalog.schema_version() >= 6
                    && zone == Zone::Battlefield && facts.ordinal == 2
                    && event_active_player(state, event) == Some(*seat),
                super::Timing::OpponentDrawExceptFirstDrawStep => catalog.schema_version() >= 6
                    && zone == Zone::Battlefield && *seat != trigger.controller
                    && super::draw_progress::is_draw_beyond_first_own_step(state, *seat, event),
                super::Timing::OpponentOffTurnDraw => catalog.schema_version() >= 6
                    && zone == Zone::Battlefield && *seat != trigger.controller
                    && event_active_player(state, event).is_some_and(|active| active != *seat),
                _ => matches_draw(subscription, observer(trigger.controller), *seat, *facts),
            }
        }
        _ => false,
    })
}
fn cast_arrival_matches(kind: Option<&EventKind>, actor: SeatId, source: ObjectRef) -> bool {
    match kind {
        Some(EventKind::ZoneChanged {
            from, origin, to: Some(arrived), destination: Zone::Stack, ..
        }) => *origin != Zone::Stack && *arrived == source && source.incarnation > 0
            && from.is_none_or(|prior| {
                prior.id == source.id && prior.incarnation.checked_add(1) == Some(source.incarnation)
            }),
        Some(EventKind::Scheduler(SchedulerEvent::PreparedCopyMade {
            actor: caster, carrier, source: copy, ..
        })) => *caster == actor && *copy == source && carrier.id != copy.id,
        _ => false,
    }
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
    catalog: &Catalog,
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
        || !row.cause.is_some_and(|cause| {
            let arrival = event_kind(state, cause);
            cast_arrival_matches(arrival, prepared.actor, source)
                && match arrival {
                    Some(EventKind::Scheduler(SchedulerEvent::PreparedCopyMade { ability, carrier, .. })) =>
                        ability == &prepared.ability && state.copied_token_form(source)
                            .is_some_and(|form| form.source == *carrier),
                    _ => true,
                }
        })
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
    let event = emit_caused(state, placement, EventKind::TargetsAnnounced {
        stack, actor: prepared.actor, source, ability: prepared.ability,
        targets: prepared.targets, permanents: prepared.permanents,
    })?;
    spell_targets::publish(state, catalog, event)?;
    Ok(event)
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
    let mut prepared_copies = BTreeSet::new();
    for row in journal {
        match row.kind {
            EventKind::Scheduler(SchedulerEvent::SpellPlaced { stack, actor, source }) => {
                let arrival = row.cause.filter(|&cause| {
                    cast_arrival_matches(event_kind(state, cause), actor, source)
                        && super::event_time(state, cause) == super::event_time(state, row.id)
                });
                let Some(arrival) = arrival else {
                    return Err(EventError::Invalid("saved prepayment placement lacks its spell arrival"));
                };
                if !crate::game::actions::uses_native_prepayment_placement(state)
                    || placements.insert(stack, (row.id, actor, source, arrival)).is_some()
                {
                    return Err(EventError::Invalid("saved prepayment placement differs from its actual spell arrival"));
                }
            }
            EventKind::Scheduler(SchedulerEvent::PreparedCopyMade { .. }) => {
                prepared_copies.insert(row.id);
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
    for (stack, (placed, actor, source, arrival)) in placements {
        let Some((final_id, controller, cause)) = committed.get(&stack) else {
            return Err(EventError::Invalid("prepayment placement lacks its committed cast"));
        };
        let action = cause.and_then(|event| super::event_at(state, event));
        let Some(super::Event { id: cast, kind: EventKind::SpellCast {
            seat, source: cast_source, ability, targets, origin, spent, ..
        }, .. }) = action else {
            return Err(EventError::Invalid("prepayment placement lacks its exact cast event"));
        };
        let time = super::event_time(state, placed);
        if (*seat, *controller, *cast_source) != (actor, actor, source)
            || placed >= *cast || *cast >= *final_id || time.is_none()
            || super::event_time(state, *cast) != time || super::event_time(state, *final_id) != time
        {
            return Err(EventError::Invalid("saved cast changed its prepayment placement"));
        }
        if let Some(EventKind::Scheduler(SchedulerEvent::PreparedCopyMade {
            ability: created, price_total, ..
        })) = event_kind(state, arrival)
        {
            if !prepared_copies.remove(&arrival) || *origin != Zone::Battlefield || ability != created
                || *price_total != spent.iter().copied().map(u64::from).sum::<u64>()
            {
                return Err(EventError::Invalid("saved Prepared copy differs from its paid cast"));
            }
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
    if !prepared_copies.is_empty() {
        return Err(EventError::Invalid("saved Prepared copy lacks its paid placement"));
    }
    Ok(())
}

fn crime_matches(
    subscription: &super::Subscription,
    observer: Observer,
    actor: SeatId,
    active: Option<SeatId>,
) -> bool {
    let super::Timing::CommittedCrime { actor: relation, during_controller_turn } =
        &subscription.timing else { return false };
    let principal = match observer.zone {
        Zone::Battlefield => observer.controller,
        Zone::Graveyard if observer.owner == observer.controller => observer.owner,
        _ => return false,
    };
    subscription.source.zone() == observer.zone
        && (!*during_controller_turn || active == Some(principal))
        && super::history::crime_matches_actor(actor, principal, *relation)
}

/// Called once by the committed stack insertion, after target choices and payment.
pub(crate) fn publish_committed_crime(
    state: &mut State,
    catalog: &Catalog,
    placement: EventId,
) -> Result<(), EventError> {
    if catalog.schema_version() < 6 || super::tail(state) != placement {
        return Err(EventError::Invalid("crime discovery requires the current V6 placement"));
    }
    let Some(crime) = super::history::crime_for_placement(state, placement) else {
        return Ok(());
    };
    let active = event_active_player(state, placement);
    publish_timing_subscribers(
        state,
        catalog,
        placement,
        &[Zone::Battlefield, Zone::Graveyard],
        |subscription, observer| Ok(crime_matches(subscription, observer, crime.actor, active)
            .then_some(TriggerContext::None)),
    )
}

fn bound_crime_subscription(
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    subscription: &super::Subscription,
    source: ObjectRef,
) -> bool {
    if catalog.schema_version() < 6
        || !matches!(subscription.timing, super::Timing::CommittedCrime { .. })
        || !trigger.discovery.is_some_and(|id| {
            id > trigger.cause && super::event_time(state, id) == super::event_time(state, trigger.cause)
        })
    {
        return false;
    }
    let Some(crime) = super::history::crime_for_placement(state, trigger.cause) else {
        return false;
    };
    let Some((zone, controller)) = super::history::crime_object_at(state, trigger.cause, source)
    else { return false };
    controller == trigger.controller && crime_matches(
        subscription,
        Observer { source, zone, controller, owner: controller },
        crime.actor,
        event_active_player(state, trigger.cause),
    )
}

pub fn publish_action_event(
    state: &mut State,
    catalog: &Catalog,
    mut kind: EventKind,
) -> Result<EventId, EventError> {
    super::mana_production::validate_final_action_mana(state, &kind)?;
    if let EventKind::TurnedFaceUp { permanent, controller, facts, spent, .. } = &kind {
        let (permanent, actor) = (*permanent, *controller);
        let card = state.object(permanent)?;
        let (origin, price) = if let Some(origin) = crate::game::actions::disguise::arrival(state, permanent) {
            (Some(origin), catalog.card(&card.definition).and_then(crate::game::actions::disguise::turn_price))
        } else {
            (state.manifest_origin(permanent), State::printed_manifest_price(catalog, card))
        };
        let origin = origin.ok_or(EventError::Invalid("face-up action lacks its arrival receipt"))?;
        let price = price.ok_or(EventError::Invalid("face-up action lacks its printed payment"))?;
        if !crate::game::actions::uses_native_mana_receipts(state)
            || card.face_down || card.phased_out || card.zone != Zone::Battlefield
            || card.controller != actor
            || !super::exact_mana_cost_payment(spent, &price)
            || current_characteristics(state, catalog, permanent)
                .map_err(EventError::Dependency)?.as_ref() != Some(facts.as_ref())
        {
            return Err(EventError::Invalid("invalid turn-face-up special action"));
        }
        let event = emit_caused(state, origin, kind.clone())?;
        publish_timing_subscribers(state, catalog, event, &[Zone::Battlefield], |sub, observer| {
            Ok(matches_face_up(sub, observer.source, observer.controller, actor, facts)
                .then_some(TriggerContext::TurnedFaceUp { event, permanent }))
        })?;
        return Ok(event);
    }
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
        let (seat, source, discard_event) = (*seat, *source, *discard_event);
        let cycle_event = emit_caused(state, discard_event, kind)?;
        publish_cycled_subscribers(state, catalog, cycle_event, seat, source, discard_event)?;
        return Ok(cycle_event);
    }
    if let EventKind::Exploited {
        source,
        sacrificed,
        controller,
        zone_event,
    } = &kind
    {
        let (source, sacrificed, controller, zone_event) =
            (*source, *sacrificed, *controller, *zone_event);
        let Some(facts) =
            validate_exploit_sacrifice(state, catalog, source, sacrificed, controller, zone_event)?
        else {
            return Err(EventError::Invalid(
                "exploit receipt source was not live on the battlefield",
            ));
        };
        let exploit_event = emit_caused(state, zone_event, kind)?;
        publish_exploited_subscribers(state, catalog, exploit_event, source, facts)?;
        return Ok(exploit_event);
    }
    // Nonmana activations reach the stack before the journal announcement.
    // Mana production follows its distinct immediate event path. Never infer
    // source types from a hidden hand or a later object incarnation.
    if let EventKind::AbilityActivated {
        seat, source, ability, targets, permanent_types, equipment_attachment, ..
    } = &mut kind {
        if !permanent_types.is_empty() || equipment_attachment.is_some() {
            return Err(EventError::Invalid("untrusted activation source facts"));
        }
        if catalog.schema_version() >= 6 && catalog.ability(ability).is_some_and(|definition|
            matches!(definition.instructions.as_slice(), [
                crate::game::artifacts::Operation::PhaseOutEquippedCreature,
            ]))
        {
            if !crate::game::scheduler::stack(state).last().is_some_and(|entry| {
                entry.object.source == Some(*source) && entry.object.controller == *seat
                    && entry.object.program.ability.as_ref() == Some(&*ability)
                    && entry.object.targets == *targets
                    && entry.object.kind == crate::game::scheduler::StackKind::ActivatedAbility
                    && !entry.is_copy
            }) {
                return Err(EventError::Invalid("equipped phasing lacks its actual activation"));
            }
            let card = state.object(*source)?;
            if card.zone != Zone::Battlefield || card.phased_out {
                return Err(EventError::Invalid("equipped phasing source is not live"));
            }
            *equipment_attachment = Some(super::ActivationAttachmentSnapshot {
                equipped: match card.attached_to {
                    Some(AttachmentTarget::Object(object)) => Some(object),
                    _ => None,
                },
            });
        }
        if catalog.schema_version() >= 6 && catalog.tracks_permanent_activations {
            let actor = *seat;
            if !crate::game::scheduler::stack(state).last().is_some_and(|entry| {
                entry.object.kind == crate::game::scheduler::StackKind::ActivatedAbility
                    && !entry.is_copy
                    && entry.object.source == Some(*source)
                    && entry.object.controller == actor
                    && entry.object.program.ability.as_ref() == Some(&*ability)
                    && entry.object.targets == *targets
            }) {
                return Err(EventError::Invalid("activation has no matching stack occurrence"));
            }
            let public_source = state.object(*source).is_ok_and(|card| card.zone == Zone::Battlefield)
                || state.events.departures.get(*source)
                    .is_some_and(|receipt| receipt.before.origin == Zone::Battlefield);
            if public_source {
                let facts = current_or_departed_facts(state, catalog, *source)?
                    .filter(|facts| facts.zone == Zone::Battlefield)
                    .ok_or(EventError::Invalid("activation lost its permanent source facts"))?;
                *permanent_types = facts.types;
                let observed = permanent_types.clone();
                let event = emit(state, kind)?;
                publish_timing_subscribers(state, catalog, event, &[Zone::Battlefield], |sub, observer| {
                    Ok(matches_permanent_activation(sub, observer.controller, actor, &observed)
                        .then_some(TriggerContext::PermanentActivation { event }))
                })?;
                super::committed_tokens::publish(state, catalog, event)?;
                return Ok(event);
            }
        }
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
    if catalog.schema_version() == 6 && matches!(event_kind(state, event), Some(EventKind::AbilityActivated { .. })) {
        super::committed_tokens::publish(state, catalog, event)?;
    }
    if let Some(facts) = cast.as_ref() {
        crate::game::effects::spell_names::record_cast(state, catalog, event)
            .map_err(EventError::Dependency)?;
        discover(state, catalog, event, Occurrence::Cast(facts))?;
        if catalog.schema_version() == 6 {
            super::committed_tokens::publish(state, catalog, event)?;
        }
        if !state.rules_profile().action_modes().announces_targets_before_payment() {
            spell_targets::publish(state, catalog, event)?;
        }
        crate::game::scheduler::cascade::discover(state, catalog, event)?;
        if super::has_event_time(state) {
            super::triggers::advance_spell_cast_delays_at(state, event, facts)?;
        }
    }
    if let Some((seat, land)) = match event_kind_at(state, event) {
        Some(EventKind::LandPlayed { seat, land }) => Some((*seat, *land)),
        _ => None,
    } {
        let (origin, entry_legendary) = land_played_origin_and_legendary(state, land, Some(event));
        let legendary = match entry_legendary {
            Some(flag) => flag,
            None => current_characteristics(state, catalog, land)
                .map_err(facts_error)?
                .is_some_and(|facts| facts.legendary),
        };
        publish_land_played_subscribers(state, catalog, event, seat, land, origin, legendary)?;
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
    granted_body: Option<Vec<crate::game::artifacts::Operation>>,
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
        let printed = active_programs(&read, catalog, card)?;
        let granted = active_granted_trigger_programs(&read, catalog, card)?;
        if printed.is_none() && granted.is_empty() {
            continue;
        }
        let printed_card_id = printed.map(|(definition, _)| definition.id.as_str());
        let printed_programs = printed.map(|(_, programs)| programs)
                    .unwrap_or_else(|| crate::game::artifacts::LiveAbilityPrograms::single(&[]));
        for (ability, is_granted) in printed_programs
            .iter()
            .map(|ability| (ability, false))
            .chain(granted.iter().map(|ability| (ability, true)))
        {
            if !is_granted
                && let Some((definition, _)) = printed
                && (!crate::game::layers::station_ability_active(card, definition, &ability.id)
                    || !crate::game::layers::component_ability_active(
                        state,
                        card,
                        definition,
                        &ability.id,
                    ))
            {
                continue;
            }
            if !is_granted && !source_trigger_enabled(state, catalog, card, printed_programs, &ability.id)? { continue; }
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
                            super::Timing::Zone { .. }
                                | super::Timing::ZoneFiltered { .. }
                                | super::Timing::ChosenTypeEntry { .. }
                                | super::Timing::LandEnteredOutsideOwnHand
                                | super::Timing::OwnedAttackingSubtypeDeath { .. }
                                | super::Timing::KickedEntry
                                | super::Timing::FaceDownEntry { .. }
                                | super::Timing::PaidEntryCopyEntry { .. }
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
                if !subscription.intervening.as_ref().is_some_and(|cond| {
                    cond.needs_entry_member()
                        || matches!(
                            cond,
                            super::InterveningCondition::SourceEntryCast { .. }
                                | super::InterveningCondition::SourceEntryDeclaredCastCost { .. }
                        )
                })
                    && !condition_holds(state, catalog, subscription, card.controller, Some(source))?
                {
                    continue;
                }
                let spec_card = if is_granted {
                    card.definition.clone()
                } else {
                    printed_card_id
                        .unwrap_or(card.definition.as_str())
                        .to_string()
                };
                observers.push(ZoneObserver {
                    source: Observer {
                        source,
                        owner: card.owner,
                        controller: card.controller,
                        zone: card.zone,
                    },
                    card: spec_card,
                    ability: ability.id.clone(),
                    subscription: subscription.clone(),
                    old_entry_wire: legacy.is_some(),
                    source_damage: damage_source_for_object(state, catalog, source)?,
                    granted_body: is_granted.then(|| pack_granted_trigger_body(ability)),
                });
            }
        }
    }
    if catalog.schema_version() >= 6 {
        for seat in state.live_seats() {
            for &id in state.objects_in(seat, Zone::Graveyard) {
                let card = state
                    .card(id)
                    .ok_or(EventError::Invalid("zone observer roster is stale"))?;
                if !state.player(card.controller)?.in_game {
                    continue;
                }
                let Some((definition, programs)) =
                    observer_programs(state, &read, catalog, card, Zone::Graveyard)?
                else {
                    continue;
                };
                for ability in programs {
                    let AbilityKind::Triggered { event } = &ability.kind else {
                        continue;
                    };
                    for subscription in event.subscriptions().iter().filter(|subscription| {
                        subscription.window() == window
                            && (subscription.is_graveyard_clue_sacrifice_return()
                                || subscription.source == super::SourceRoster::Graveyard
                            && matches!(
                                subscription.timing,
                                super::Timing::Zone {
                                    transition: super::ZoneTiming::Enter
                                        | super::ZoneTiming::EnterGraveyard,
                                    ..
                                } | super::Timing::ZoneFiltered {
                                    transition: super::ZoneTiming::EnterGraveyard,
                                    ..
                                }
                            ))
                    }) {
                        let source = card.reference();
                        if !subscription.intervening.as_ref().is_some_and(|cond| {
                            cond.needs_entry_member()
                                || matches!(
                                    cond,
                                    super::InterveningCondition::SourceEntryCast { .. }
                                        | super::InterveningCondition::SourceEntryDeclaredCastCost { .. }
                                )
                        })
                            && !condition_holds(
                                state,
                                catalog,
                                subscription,
                                card.controller,
                                Some(source),
                            )?
                        {
                            continue;
                        }
                        observers.push(ZoneObserver {
                            source: Observer {
                                source,
                                owner: card.owner,
                                controller: card.controller,
                                zone: Zone::Graveyard,
                            },
                            card: definition.id.clone(),
                            ability: ability.id.clone(),
                            subscription: subscription.clone(),
                            old_entry_wire: false,
                            source_damage: damage_source_for_object(state, catalog, source)?,
                            granted_body: None,
                        });
                    }
                }
            }
        }
    }
    Ok(observers)
}

struct DiesObserver {
    source: Observer,
    card: String,
    ability: String,
    filter: crate::game::events::death_observers::DiesObserverFilter,
    intervening: Option<super::InterveningCondition>,
    chosen_creature_type: Option<String>,
    source_damage: Option<DamageSource>,
}

fn dies_observers(
    state: &State,
    catalog: &Catalog,
) -> Result<Vec<DiesObserver>, EventError> {
    if catalog.schema_version() < 6 {
        return Ok(Vec::new());
    }
    let mut observers = Vec::new();
    let read = crate::game::layers::CharacteristicRead::new(state, catalog);
    for seat in state.live_seats() {
        for zone in [Zone::Battlefield, Zone::Graveyard] {
            for &id in state.objects_in(seat, zone) {
                let card = state
                    .card(id)
                    .ok_or(EventError::Invalid("dies observer roster is stale"))?;
                if !state.player(card.controller)?.in_game {
                    continue;
                }
                let Some((definition, programs)) =
                    observer_programs(state, &read, catalog, card, zone)?
                else {
                    continue;
                };
                for ability in programs {
                    let AbilityKind::Triggered {
                        event:
                            TriggerEvent::DiesObserverFiltered {
                                source: roster,
                                filter,
                                intervening,
                            },
                    } = &ability.kind
                    else {
                        continue;
                    };
                    if !source_trigger_enabled(state, catalog, card, programs, &ability.id)? { continue; }
                    if !dies_observer_eligible(
                        card.zone,
                        zone,
                        card.face_down,
                        card.phased_out,
                        *roster,
                        filter,
                    ) {
                        continue;
                    }
                    let reference = card.reference();
                    observers.push(DiesObserver {
                        source: Observer {
                            source: reference,
                            owner: card.owner,
                            controller: card.controller,
                            zone,
                        },
                        card: definition.id.clone(),
                        ability: ability.id.clone(),
                        filter: filter.clone(),
                        intervening: intervening.clone(),
                        chosen_creature_type: state
                            .chosen_creature_type(reference)
                            .map(str::to_owned),
                        source_damage: damage_source_for_object(state, catalog, reference)?,
                    });
                }
            }
        }
    }
    Ok(observers)
}

pub(super) struct ZoneBeforeWindow {
    observers: Vec<ZoneObserver>,
    dies_observers: Vec<DiesObserver>,
    facts: std::collections::BTreeMap<ObjectRef, CharacteristicFacts>,
    equipped: std::collections::BTreeMap<ObjectRef, bool>,
}

impl ZoneBeforeWindow {
    pub(super) fn needs_departure_counters(&self) -> bool {
        self.observers.iter().any(|observer| match &observer.subscription.timing {
            super::Timing::Zone { predicate, .. } | super::Timing::ZoneFiltered { predicate, .. } =>
                predicate.state_predicate.as_ref().is_some_and(|state|
                    state.has_any_counter.is_some() || state.counter_minimum.is_some()),
            _ => false,
        })
    }

    pub(super) fn retain_death_facts(
        &mut self, state: &State, catalog: &Catalog, object: ObjectRef,
    ) -> Result<(), EventError> {
        if let std::collections::btree_map::Entry::Vacant(slot) = self.facts.entry(object) {
            let facts = current_characteristics(state, catalog, object)
                .map_err(facts_error)?
                .ok_or(EventError::Invalid("history death lacks pre-commit characteristics"))?;
            slot.insert(facts);
        }
        Ok(())
    }

    pub(super) fn facts(&mut self, subject: ObjectRef) -> Option<CharacteristicFacts> {
        self.facts.remove(&subject)
    }

    pub(super) fn needs_prior_blocking(&self, subject: ObjectRef) -> bool {
        self.observers.iter().any(|observer| observer.source.source == subject
            && matches!(observer.subscription.timing, super::Timing::Zone {
                transition: super::ZoneTiming::Dies, subject: super::SubjectRelation::SourceNotBlocking, ..
            }))
    }

    pub(super) fn equipped(&self, subject: ObjectRef) -> Option<bool> {
        self.equipped.get(&subject).copied()
    }
}

/// A spell or step condition can read earlier departures even if no observer was present.
/// Demand follows authored programs, never the contents of a hidden hand.
pub(super) fn catalog_counts_filtered_deaths(catalog: &Catalog) -> bool {
    use crate::game::artifacts::quantity::{AmountExpr, PublicCondition, QueryDomain, TurnMetric};
    catalog.cards().any(|card| card.abilities.iter()
        .chain(card.secondary_face.iter().flat_map(|face| &face.abilities)).any(|ability| {
        if matches!(&ability.kind, AbilityKind::Triggered { event } if event.subscriptions().iter().any(
            |sub| matches!(sub.intervening, Some(super::InterveningCondition::Public {
                condition: PublicCondition::ControllerGraveyardReceivedPermanentTypeThisTurn { .. },
            }))
        )) {
            return true;
        }
        if matches!(ability.kind, AbilityKind::CastPermission {
            permission: crate::game::artifacts::CastPermission::GraveyardAfterDifferentNameDeath,
        }) {
            return true;
        }
        ability.instructions.iter().any(|operation| {
            if matches!(operation, crate::game::artifacts::Operation::DrawFromResult {
                result: crate::game::artifacts::instruction::DrawResultSource::OtherCreatureDiedThisTurn,
            }) {
                return true;
            }
            operation.amount_operands().any(|mut amount| {
            while let AmountExpr::Adjusted { expr, .. } = amount {
                amount = expr.as_ref();
            }
            matches!(amount, AmountExpr::PublicQuery { quantity, .. }
                if matches!(&quantity.domain, QueryDomain::TurnHistory(
                    TurnMetric::CreaturesDied { .. } |
                    TurnMetric::NontokenCreaturesDied
                    | TurnMetric::NontokenCreaturesDiedIntoOwnGraveyard
                    | TurnMetric::PermanentsOfSubtypeDied { .. }
                )))
            })
        })
    }))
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
    let mut observers = if prior.is_empty() {
        Vec::new()
    } else {
        zone_observers(state, catalog, ObservationWindow::BeforeDeparture)?
            .into_iter()
            .filter(|observer| match observer.subscription.timing {
                super::Timing::LeaveGraveyard { .. } => has_graveyard,
                super::Timing::Zone { .. }
                | super::Timing::ZoneFiltered { .. }
                | super::Timing::KickedEntry
                | super::Timing::PaidEntryCopyEntry { .. }
                | super::Timing::Sacrificed { .. }
                | super::Timing::OwnedAttackingSubtypeDeath { .. } => has_battlefield,
                _ => false,
            })
            .collect()
    };
    if has_graveyard && catalog.schema_version() >= 6 {
        let read = crate::game::layers::CharacteristicRead::new(state, catalog);
        for departure in prior.iter().filter(|departure| departure.origin == Zone::Graveyard) {
            let card = state.object(departure.object)?;
            if !state.player(card.owner)?.in_game {
                continue;
            }
            let Some((definition, programs)) =
                observer_programs(state, &read, catalog, card, Zone::Graveyard)?
            else {
                continue;
            };
            for ability in programs {
                let AbilityKind::Triggered { event } = &ability.kind else {
                    continue;
                };
                for subscription in event.subscriptions().iter().filter(|sub| sub.is_graveyard_self_return()) {
                    observers.push(ZoneObserver {
                        source: Observer {
                            source: departure.object,
                            owner: card.owner,
                            controller: card.owner,
                            zone: Zone::Graveyard,
                        },
                        card: definition.id.clone(),
                        ability: ability.id.clone(),
                        subscription: subscription.clone(),
                        old_entry_wire: false,
                        source_damage: damage_source_for_object(state, catalog, departure.object)?,
                        granted_body: None,
                    });
                }
            }
        }
    }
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
            } | super::Timing::ZoneFiltered {
                equipped: Some(_),
                ..
            }
        )
    });
    let has_exploit_observer = has_battlefield
        && state.live_seats().into_iter().any(|seat| {
            [Zone::Battlefield, Zone::Graveyard, Zone::Exile, Zone::Command]
                .into_iter()
                .any(|zone| {
                    state
                        .objects_in(seat, zone)
                        .iter()
                        .any(|&obj_id| {
                            let Some(card) = state.card(obj_id) else {
                                return false;
                            };
                            catalog.card(&card.definition).is_some_and(|def| {
                                def.abilities.iter().any(|ab| {
                                    matches!(
                                        ab.kind,
                                        AbilityKind::Triggered {
                                            event: TriggerEvent::Subscription(super::Subscription {
                                                timing: super::Timing::SelfExploited,
                                                ..
                                            }),
                                        }
                                    )
                                })
                            })
                        })
                })
        });
    let mut facts = std::collections::BTreeMap::new();
    let mut equipped = std::collections::BTreeMap::new();
    for departure in prior {
        let needs_facts = match departure.origin {
            Zone::Battlefield => {
                has_battlefield_observers
                    || has_exploit_observer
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
    let dies_observers = if has_battlefield && catalog.schema_version() >= 6 {
        dies_observers(state, catalog)?
    } else {
        Vec::new()
    };
    Ok(ZoneBeforeWindow {
        observers,
        dies_observers,
        facts,
        equipped,
    })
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
    if subscription.is_graveyard_clue_sacrifice_return()
        && (state.retained_object_owner(observer.source.id) != Some(observer.controller)
            || (observer.source.incarnation != 0
                && !super::journal(state).iter().take_while(|row| row.id < event).any(|row| {
                    matches!(row.kind, EventKind::ZoneChanged { to: Some(source), destination: Zone::Graveyard, .. }
                        if source == observer.source)
                })))
    {
        return None;
    }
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
        destination: expected_destination,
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
        || expected_destination.is_some_and(|expected| destination != expected)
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

fn matches_enter_graveyard_member(
    state: &State,
    catalog: &Catalog,
    subscription: &super::Subscription,
    observer: Observer,
    event: EventId,
) -> Result<Option<super::BoundMember>, EventError> {
    let (
        subject,
        predicate,
        token,
        from_zone,
        exclude_from_zone,
        to_zones,
        active_player_only,
    ) = match &subscription.timing {
        super::Timing::Zone {
            transition: super::ZoneTiming::EnterGraveyard,
            subject,
            predicate,
            token,
            ..
        } => (*subject, predicate, *token, None, None, &[][..], false),
        super::Timing::ZoneFiltered {
            transition: super::ZoneTiming::EnterGraveyard,
            subject,
            predicate,
            token,
            from_zone,
            exclude_from_zone,
            to_zones,
            active_player_only,
            ..
        } => (
            *subject,
            predicate,
            *token,
            *from_zone,
            *exclude_from_zone,
            to_zones.as_slice(),
            *active_player_only,
        ),
        _ => return Ok(None),
    };
    let Some(EventKind::ZoneChanged {
        origin,
        to: Some(to_ref),
        destination: Zone::Graveyard,
        details: Some(details),
        ..
    }) = event_kind(state, event)
    else {
        return Ok(None);
    };
    if subscription.source.zone() != observer.zone
        || *origin == Zone::Graveyard
        || from_zone.is_some_and(|expected| *origin != expected)
        || exclude_from_zone.is_some_and(|excluded| *origin == excluded)
        || (!to_zones.is_empty() && !to_zones.contains(&Zone::Graveyard))
        || (active_player_only && event_active_player(state, event) != Some(observer.controller))
        || token.is_some_and(|expected| expected != details.token)
        || !subject.matches(observer.source, *to_ref)
    {
        return Ok(None);
    }
    let card_owner = details
        .participants
        .map(|participants| participants.owner)
        .or_else(|| state.retained_object_owner(to_ref.id));
    if let Some(relation) = predicate.owner {
        let Some(actual_owner) = card_owner else {
            return Ok(None);
        };
        if !relation.matches(
            observer.controller,
            Some(observer.owner),
            None,
            actual_owner,
        ) {
            return Ok(None);
        }
    }
    let facts = match current_characteristics(state, catalog, *to_ref)
        .map_err(facts_error)?
        .filter(|facts| facts.reference == *to_ref && facts.zone == Zone::Graveyard)
    {
        Some(facts) => facts,
        None => match state
            .events
            .departures
            .get(*to_ref)
            .and_then(|receipt| receipt.effective())
            .cloned()
        {
            Some(facts) => facts,
            None => return Ok(None),
        },
    };
    let relative = MatchContext {
        controller: observer.controller,
        source: Some(observer.source),
    };
    let matched = if predicate.owner.is_some() {
        let mut stripped = predicate.clone();
        stripped.owner = None;
        matches(&facts, &stripped, relative)
    } else {
        matches(&facts, predicate, relative)
    };
    Ok(matched.then_some(super::BoundMember {
        event,
        subject: *to_ref,
    }))
}

fn match_zone_subscription_batch(
    state: &State,
    catalog: Option<&Catalog>,
    subscription: &super::Subscription,
    observer: Observer,
    window: ObservationWindow,
    events: &[EventId],
    members: &[ZoneMember<'_>],
) -> Result<Vec<SubscriptionContext>, EventError> {
    match &subscription.timing {
        super::Timing::Zone {
            transition: super::ZoneTiming::Enter, subject: super::SubjectRelation::Any,
            predicate, ..
        } if predicate.tapped.is_some() => {
            let mut normalized = subscription.clone();
            let super::Timing::Zone { predicate, .. } = &mut normalized.timing else {
                return Err(EventError::Invalid("tapped entrant lost its declaration"));
            };
            let tapped = predicate.tapped.take();
            let members: Vec<_> = members.iter().filter_map(|member| {
                matches!(event_kind(state, member.event),
                    Some(EventKind::ZoneChanged { details: Some(details), to: Some(object),
                        destination: Zone::Battlefield, .. })
                    if details.entered_tapped == tapped && member.arrival.is_some_and(|facts|
                        facts.reference == *object)
                ).then(|| ZoneMember { ..*member })
            }).collect();
            match_zone_batch(&normalized, observer, window, &members)
        }
        super::Timing::OwnedAttackingSubtypeDeath { subtypes } => {
            let mut exact = Vec::new();
            for member in members {
                if member.origin != Zone::Battlefield || member.destination != Zone::Graveyard
                    || !member.participants.is_some_and(|roles| roles.owner == observer.controller)
                {
                    continue;
                }
                let Some(prior) = member.before else { continue; };
                if !prior.all_creature_types && !subtypes.iter().any(|expected|
                    prior.subtypes.iter().any(|actual| actual.eq_ignore_ascii_case(expected)))
                {
                    continue;
                }
                let attacking = super::departure(state, prior.reference)
                    .filter(|receipt| receipt.event == member.event)
                    .and_then(|receipt| receipt.attacking_before())
                    .ok_or(EventError::Invalid("attacking death lacks its exact departure snapshot"))?;
                if attacking {
                    exact.push(ZoneMember { ..*member });
                }
            }
            let mut normalized = subscription.clone();
            normalized.timing = super::Timing::Zone {
                transition: super::ZoneTiming::PutIntoGraveyard, subject: super::SubjectRelation::Any,
                predicate: crate::game::artifacts::ObjectPredicate {
                    zones: vec![Zone::Battlefield], ..Default::default()
                },
                token: None, mana_value_at_most: None, equipped: None,
            };
            match_zone_batch(&normalized, observer, window, &exact)
        }
        super::Timing::LandEnteredOutsideOwnHand => {
            let members: Vec<_> = members.iter().filter_map(|member|
                member.arrival.is_some_and(|facts| {
                    facts.controller == observer.controller && facts.has_type(CardType::Land)
                        && (member.origin != Zone::Hand
                            || state.retained_object_owner(facts.reference.id)
                                .is_some_and(|owner| owner != observer.controller))
                }).then(|| ZoneMember { ..*member })
            ).collect();
            let mut normalized = subscription.clone();
            normalized.timing = super::Timing::Zone {
                transition: super::ZoneTiming::Enter, subject: super::SubjectRelation::Any,
                predicate: crate::game::artifacts::ObjectPredicate {
                    zones: vec![Zone::Battlefield], ..Default::default()
                },
                token: None, mana_value_at_most: None, equipped: None,
            };
            match_zone_batch(&normalized, observer, window, &members)
        }
        super::Timing::ChosenTypeEntry { recipient } => {
            use super::subscriptions::ChosenTypeEntryRecipient as Recipient;
            let members: Vec<_> = members.iter().filter_map(|member|
                member.arrival.is_some_and(|facts| {
                    (matches!(recipient, Recipient::Permanent) || facts.has_type(CardType::Creature))
                        && (!matches!(recipient, Recipient::AnotherCreature)
                            || facts.reference != observer.source)
                        && facts.controller == observer.controller
                        && super::chosen_type::matches(state, observer.source, facts)
                }).then(|| ZoneMember { ..*member })
            ).collect();
            let mut normalized = subscription.clone();
            normalized.timing = super::Timing::Zone {
                transition: super::ZoneTiming::Enter, subject: super::SubjectRelation::Any,
                predicate: crate::game::artifacts::ObjectPredicate {
                    zones: vec![Zone::Battlefield], ..Default::default()
                },
                token: None, mana_value_at_most: None, equipped: None,
            };
            match_zone_batch(&normalized, observer, window, &members)
        }
        super::Timing::FaceDownEntry { predicate } => {
            let mut entry = subscription.clone();
            entry.timing = super::Timing::Zone {
                transition: super::ZoneTiming::Enter,
                subject: super::SubjectRelation::Any,
                predicate: predicate.clone(),
                token: None,
                mana_value_at_most: None,
                equipped: None,
            };
            let members: Vec<_> = members.iter().filter_map(|member| {
                matches!(event_kind(state, member.event),
                    Some(EventKind::ZoneChanged { details: Some(details), to: Some(object),
                        destination: Zone::Battlefield, .. })
                    if details.entered_face_down && member.arrival.is_some_and(|facts|
                        facts.reference == *object)
                ).then(|| ZoneMember { ..*member })
            }).collect();
            match_zone_batch(&entry, observer, window, &members)
        }
        super::Timing::ZoneFiltered {
            transition: super::ZoneTiming::Leave, predicate, ..
        } if predicate.is_source_attached_object == Some(true) => {
            if subscription.cardinality != super::Cardinality::EachMember {
                return Err(EventError::Unsupported("attached departure requires a per-member trigger"));
            }
            // A live attachment lookup after the move loses the predeparture
            // link. Use the exact receipt both for discovery and replay.
            let mut ordinary = subscription.clone();
            let super::Timing::ZoneFiltered { predicate, .. } = &mut ordinary.timing else {
                return Err(EventError::Invalid("attached departure lost its zone timing"));
            };
            predicate.is_source_attached_object = None;
            let mut contexts = match_zone_batch(&ordinary, observer, window, members)?;
            contexts.retain(|context| {
                let SubscriptionContext::Zone { members } = context else { return false };
                let [member] = members.as_slice() else { return false };
                super::departures::departure(state, member.subject).is_some_and(|receipt| {
                    receipt.event == member.event && receipt.had_attachment(observer.source)
                })
            });
            Ok(contexts)
        }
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
        super::Timing::Zone {
            subject: relation @ (super::SubjectRelation::ControlledByEnchantedPlayer
                | super::SubjectRelation::SourceNotBlocking), ..
        } => {
            subscription.validate()?;
            let mut normalized = subscription.clone();
            let super::Timing::Zone { subject, .. } = &mut normalized.timing else {
                return Err(EventError::Invalid("zone fact lost its subscription"));
            };
            *subject = if *relation == super::SubjectRelation::SourceNotBlocking {
                super::SubjectRelation::Source
            } else {
                super::SubjectRelation::Any
            };
            let mut contexts = match_zone_batch(&normalized, observer, window, members)?;
            contexts.retain(|context| {
                let SubscriptionContext::Zone { members } = context else { return false };
                let [member] = members.as_slice() else { return false };
                let Some(EventKind::ZoneChanged { details: Some(details), .. }) = event_kind(state, member.event)
                    else { return false };
                match relation {
                    super::SubjectRelation::SourceNotBlocking => details.blocking_before == Some(false),
                    super::SubjectRelation::ControlledByEnchantedPlayer =>
                        details.controller_attachments.contains(&observer.source),
                    _ => false,
                }
            });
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
        super::Timing::Zone {
            transition: super::ZoneTiming::EnterGraveyard,
            ..
        }
        | super::Timing::ZoneFiltered {
            transition: super::ZoneTiming::EnterGraveyard,
            ..
        } => {
            if window != ObservationWindow::AfterCommit {
                return Ok(Vec::new());
            }
            let Some(catalog) = catalog else {
                return match_zone_batch(subscription, observer, window, members);
            };
            let mut matched = Vec::new();
            let mut seen = std::collections::BTreeSet::new();
            for &event in events {
                if event.0 == 0 || !seen.insert(event) {
                    return Err(EventError::Invalid(
                        "zone subscription has a missing or repeated committed member",
                    ));
                }
                if let Some(member) =
                    matches_enter_graveyard_member(state, catalog, subscription, observer, event)?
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
        _ => super::subscriptions::match_zone_batch_with_counters(
            subscription, observer, window, members, |event, prior| {
                let receipt = super::departures::departure(state, prior)?;
                // Eliminated owners have one shared cause and separate public
                // ZoneChanged children. All other receipts bind the move itself.
                let exact = if matches!(receipt.cause, super::departures::DepartureCause::EliminatedOwner { .. }) {
                    receipt.destination == Zone::Outside
                        && super::history::event_cause_at(state, event) == Some(receipt.event)
                        && matches!(event_kind(state, event), Some(EventKind::ZoneChanged {
                            from: Some(source), origin: Zone::Battlefield, destination: Zone::Outside, ..
                        }) if *source == prior)
                } else {
                    receipt.event == event
                };
                if exact { receipt.counters_before() } else { None }
            },
        ),
    }
}

pub(crate) fn is_source_sacrifice_event(
    state: &State, event: EventId, source: ObjectRef, actor: SeatId,
) -> bool {
    matches!(event_kind(state, event), Some(EventKind::ZoneChanged {
        from: Some(prior), origin: Zone::Battlefield, destination,
        details: Some(details), ..
    }) if *prior == source && *destination != Zone::Battlefield && details.sacrificed
        && details.participants.is_some_and(|participants| participants.controller == actor))
}

pub(crate) fn entry_was_kicked(
    state: &State,
    source: ObjectRef,
    event: EventId,
) -> Result<bool, EventError> {
    if !matches!(event_kind(state, event), Some(EventKind::ZoneChanged {
        to: Some(entered), destination: Zone::Battlefield, origin, ..
    }) if *entered == source && *origin != Zone::Battlefield)
    {
        return Err(EventError::Invalid("kicked payment belongs to a different entry"));
    }
    Ok(zone_member_at(state, event).is_some_and(|member| member.kicked_entry))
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
        paid_entry_copy: if *origin == Zone::Stack {
            details
                .and_then(|bits| bits.paid_entry_copy.as_ref())
                .filter(|receipt| receipt.count > 0)
        } else {
            None
        },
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
    crate::game::effects::designations::reconcile_static_ascend(catalog, state)
        .map_err(EventError::Dependency)?;
    let after = if events.iter().any(|&event| {
        zone_member_at(state, event).is_some_and(|member| {
            matches!(member.destination, Zone::Battlefield | Zone::Graveyard)
        })
    }) {
        zone_observers(state, catalog, ObservationWindow::AfterCommit)?
    } else {
        Vec::new()
    };
    publish_zone_windows(state, Some(catalog), before, after, events, |state, observer, members| {
        if let Some(guard @ (super::InterveningCondition::EnteringOpponentHadOtherLand
            | super::InterveningCondition::EnteringOpponentHasMoreLands)) = observer.subscription.intervening.as_ref()
        {
            let [member] = members else {
                return Err(EventError::Invalid("land entry condition requires a single arrival"));
            };
            return opponent_land_condition(state, catalog, guard, observer.source.controller,
                member.subject, member.event);
        }
        if let Some(super::InterveningCondition::OtherEnteredLandSubtypeCount { subtype, minimum }) =
            observer.subscription.intervening.as_ref()
        {
            let [member] = members else {
                return Err(EventError::Invalid("other-land condition requires a single arrival"));
            };
            return super::entry_observers::other_entered_land_subtype_count(
                state, catalog, observer.source.controller, member.subject, member.event, subtype, *minimum,
            );
        }
        if observer.subscription.intervening == Some(super::InterveningCondition::EntrantNameAbsent) {
            let [member] = members else {
                return Err(EventError::Invalid("entry name check requires one exact arrival"));
            };
            return super::entry_observers::entrant_name_absent(
                state, catalog, observer.source.controller, member.subject, member.event, false,
            );
        }
        if let Some(super::InterveningCondition::EntryComparison { comparison }) = &observer.subscription.intervening {
            let [member] = members else {
                return Err(EventError::Invalid("entry comparison requires one arrival"));
            };
            return entry_comparison_holds(state, catalog, *comparison, observer.source.source,
                observer.source.controller, member.subject, member.event);
        }
        if observer.subscription.intervening
            == Some(super::InterveningCondition::EvolveEntrantLarger)
        {
            let [member] = members else {
                return Err(EventError::Invalid(
                    "evolve check requires one exact arrival",
                ));
            };
            return evolve_entrant_larger_holds(
                state,
                catalog,
                observer.source.source,
                member.subject,
            );
        }
        if let Some(super::InterveningCondition::SourceEntryCastPopulation { population }) =
            observer.subscription.intervening.as_ref()
        {
            let [member] = members else {
                return Err(EventError::Invalid("entry cast population requires one exact arrival"));
            };
            return if member.subject == observer.source.source {
                entry_cast_population::holds(
                    state, catalog, observer.source.controller, member.subject, member.event, population,
                )
            } else {
                Ok(false)
            };
        }
        if let Some(super::InterveningCondition::SourceEntryCast {
            origin,
            caster,
            spent_color,
            paid_treasure,
        }) = observer.subscription.intervening.as_ref()
        {
            let [member] = members else {
                return Err(EventError::Invalid(
                    "entry cast check requires one exact arrival",
                ));
            };
            if member.subject != observer.source.source {
                return Ok(false);
            }
            return Ok(source_entry_cast_holds(
                state,
                observer.source.controller,
                member.subject,
                member.event,
                *origin,
                *caster,
                *spent_color,
                *paid_treasure,
            ));
        }
        if let Some(guard @ (super::InterveningCondition::RavenousEntry
            | super::InterveningCondition::TributeUnpaid
        | super::InterveningCondition::SourceMadnessPaid
        | super::InterveningCondition::SourceEvoked
        | super::InterveningCondition::SourceSurgePaid
        | super::InterveningCondition::SourceGiftPromised)) = observer.subscription.intervening.as_ref()
        {
            let [member] = members else {
                return Err(EventError::Invalid("entry condition requires a single arrival"));
            };
            return Ok(member.subject == observer.source.source
                && entry_receipt_holds(state, guard, member.subject, member.event));
        }
        if let Some(super::InterveningCondition::SourceEntryDeclaredCastCost { instance_ids }) =
            observer.subscription.intervening.as_ref()
        {
            let [member] = members else {
                return Err(EventError::Invalid(
                    "entry declared-cost check requires one exact arrival",
                ));
            };
            if member.subject != observer.source.source {
                return Ok(false);
            }
            return Ok(source_entry_bargained_holds(
                state,
                catalog,
                member.subject,
                member.event,
                instance_ids,
            ));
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
    super::haunt::discover(state, catalog, events)?;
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
                Ok((subscription.cardinality == super::Cardinality::EachMember
                    && matches_discard(subscription, observer, owner))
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

fn publish_cycled_subscribers(
    state: &mut State,
    catalog: &Catalog,
    cycle_event: EventId,
    seat: SeatId,
    hand_source: ObjectRef,
    discard_event: EventId,
) -> Result<(), EventError> {
    if catalog.schema_version() < 6 {
        return Ok(());
    }
    let Some(EventKind::ZoneChanged {
        origin: Zone::Hand,
        destination: Zone::Graveyard,
        from: Some(from),
        to: Some(discarded),
        ..
    }) = event_kind_at(state, discard_event)
    else {
        return Ok(());
    };
    if *from != hand_source {
        return Ok(());
    }
    let discarded = *discarded;
    let mut pending = Vec::new();
    if let Ok(card) = state.object(discarded)
        && card.zone == Zone::Graveyard
        && !card.face_down
        && !card.phased_out
        && card.owner == seat
        && state.player(card.owner)?.in_game
        && state.synthetic_token_form(card.reference()).is_none()
        && let Some(definition) = catalog.card(&card.definition)
    {
        let observer = Observer {
            source: discarded,
            owner: card.owner,
            controller: card.owner,
            zone: Zone::Graveyard,
        };
        let mut matched = Vec::new();
        for ability in &definition.abilities {
            let AbilityKind::Triggered {
                event: TriggerEvent::Subscription(subscription),
            } = &ability.kind
            else {
                continue;
            };
            if !matches_cycled(subscription, observer, seat, discarded) {
                continue;
            }
            if !condition_holds(state, catalog, subscription, observer.controller, Some(discarded))? {
                continue;
            }
            matched.push(ability);
        }
        if !matched.is_empty() {
            let source_damage = damage_source_for_object(state, catalog, discarded)?;
            pending.extend(matched.into_iter().map(|ability| {
                (
                    TriggerSpec {
                        source: Some(discarded),
                        controller: observer.controller,
                        card: definition.id.clone(),
                        ability: ability.id.clone(),
                    },
                    // Hub wire-up pending: switch to `TriggerContext::Cycled { event: cycle_event }`
                    // once exhaustive matches in `targets.rs`, `batch.rs`, and `bindings.rs` are updated.
                    TriggerContext::None,
                    source_damage,
                    false,
                )
            }));
        }
    }
    {
        let read = crate::game::layers::CharacteristicRead::new(state, catalog);
        for live_seat in state.live_seats() {
            for &id in state.objects_in(live_seat, Zone::Battlefield) {
                let card = state
                    .card(id)
                    .ok_or(EventError::Invalid("timing roster has a stale member"))?;
                let Some((definition, programs)) =
                    observer_programs(state, &read, catalog, card, Zone::Battlefield)?
                else {
                    continue;
                };
                let observer = Observer {
                    source: card.reference(),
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
                    for subscription in trigger_event.subscriptions() {
                        if !matches_card_cycled(subscription, observer, seat, hand_source) {
                            continue;
                        }
                        if matches!(
                            subscription.timing,
                            super::Timing::CardCycled { exclude_self: true, .. }
                        ) && observer.source == discarded
                        {
                            continue;
                        }
                        if !condition_holds(
                            state,
                            catalog,
                            subscription,
                            observer.controller,
                            Some(observer.source),
                        )? {
                            continue;
                        }
                        let source_damage =
                            damage_source_for_object(state, catalog, observer.source)?;
                        pending.push((
                            TriggerSpec {
                                source: Some(observer.source),
                                controller: observer.controller,
                                card: definition.id.clone(),
                                ability: ability.id.clone(),
                            },
                            TriggerContext::None,
                            source_damage,
                            false,
                        ));
                    }
                }
            }
        }
    }
    if pending.is_empty() {
        return Ok(());
    }
    enqueue_discoveries_with_multipliers(state, catalog, cycle_event, pending)
}

fn bound_cycled_subscription(
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    subscription: &super::Subscription,
    source: ObjectRef,
) -> Result<bool, EventError> {
    if catalog.schema_version() < 6
        || !matches!(
            subscription.timing,
            super::Timing::Cycled | super::Timing::CardCycled { .. }
        )
    {
        return Ok(false);
    }
    let Some(EventKind::Cycled {
        seat,
        source: hand_source,
        ability,
        discard_event,
    }) = event_kind_at(state, trigger.cause)
    else {
        return Ok(false);
    };
    let Ok(paid) = super::paid_departure(
        state,
        *hand_source,
        *discard_event,
        *seat,
        ability,
        crate::game::artifacts::cost::CostSlotId::SOURCE,
        super::PaidDepartureKind::Discard,
    ) else {
        return Ok(false);
    };
    let source_program = catalog
        .card(&paid.before.definition)
        .and_then(|card| card.abilities.iter().find(|program| program.id == *ability));
    if !matches!(
        source_program.map(|program| &program.kind),
        Some(AbilityKind::Activated { activation })
            if activation.access == crate::game::artifacts::ActivationAccess::CyclingHand
    ) {
        return Ok(false);
    }
    let Some(EventKind::ZoneChanged {
        origin: Zone::Hand,
        destination: Zone::Graveyard,
        from: Some(from),
        to: Some(discarded),
        ..
    }) = event_kind_at(state, *discard_event)
    else {
        return Ok(false);
    };
    if *from != *hand_source {
        return Ok(false);
    }
    match subscription.timing {
        super::Timing::Cycled => {
            if *discarded != source {
                return Ok(false);
            }
            Ok(matches_cycled(
                subscription,
                Observer {
                    source,
                    owner: trigger.controller,
                    controller: trigger.controller,
                    zone: Zone::Graveyard,
                },
                *seat,
                *discarded,
            ))
        }
        super::Timing::CardCycled { exclude_self, .. } => {
            if exclude_self && source == *discarded {
                return Ok(false);
            }
            Ok(matches_card_cycled(
                subscription,
                Observer {
                    source,
                    owner: trigger.controller,
                    controller: trigger.controller,
                    zone: Zone::Battlefield,
                },
                *seat,
                *hand_source,
            ))
        }
        _ => Ok(false),
    }
}

struct ExploitSourceFacts {
    definition: crate::game::artifacts::CardId,
    owner: SeatId,
    controller: SeatId,
    source_damage: Option<DamageSource>,
}

fn validate_exploit_sacrifice(
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    sacrificed: ObjectRef,
    controller: SeatId,
    zone_event: EventId,
) -> Result<Option<ExploitSourceFacts>, EventError> {
    let Some(EventKind::ZoneChanged {
        from: Some(from),
        origin: Zone::Battlefield,
        destination,
        details: Some(details),
        ..
    }) = event_kind_at(state, zone_event)
    else {
        return Err(EventError::Invalid(
            "exploit receipt does not cite a committed battlefield departure",
        ));
    };
    if *from != sacrificed || *destination == Zone::Battlefield {
        return Err(EventError::Invalid(
            "exploit receipt does not match the sacrificed creature departure",
        ));
    }
    let Some(before) = details.before.as_ref() else {
        return Err(EventError::Invalid(
            "exploit receipt is missing pre-departure creature facts",
        ));
    };
    if before.reference != sacrificed
        || before.zone != Zone::Battlefield
        || before.controller != controller
        || !before.has_type(CardType::Creature)
    {
        return Err(EventError::Invalid(
            "exploit receipt does not cite a sacrificed creature controlled by the actor",
        ));
    }
    if !state.player(controller)?.in_game {
        return Ok(None);
    }
    if source == sacrificed {
        // CR 702.110b/c: sacrificing the exploiting creature itself still
        // triggers its own "When this creature exploits a creature" ability.
        let Some(card) = state.card(sacrificed.id) else {
            return Ok(None);
        };
        let owner = details
            .participants
            .map(|p| p.owner)
            .unwrap_or(card.owner);
        let source_damage = Some(DamageSource::from_facts_for_catalog(
            before,
            details.commander.map(|c| c.designation),
            catalog,
        ));
        return Ok(Some(ExploitSourceFacts {
            definition: card.definition.clone(),
            owner,
            controller: before.controller,
            source_damage,
        }));
    }
    let Ok(card) = state.object(source) else {
        return Ok(None);
    };
    if card.zone != Zone::Battlefield
        || card.phased_out
        || card.face_down
        || card.controller != controller
    {
        return Ok(None);
    }
    let source_damage = damage_source_for_object(state, catalog, source)?;
    Ok(Some(ExploitSourceFacts {
        definition: card.definition.clone(),
        owner: card.owner,
        controller: card.controller,
        source_damage,
    }))
}

/// Emit `EventKind::BecameMonstrous` and enqueue matching
/// `Timing::SelfBecameMonstrous` triggers when a permanent transitions from
/// `!monstrous` to `monstrous` (CR 701.31a).
///
/// Returns `Ok(None)` without emitting when schema version is below 6, when
/// the permanent is not live on the battlefield, when it is not marked
/// monstrous, or when this exact incarnation has already emitted
/// `EventKind::BecameMonstrous`.
pub fn publish_became_monstrous(
    state: &mut State,
    catalog: &Catalog,
    permanent: ObjectRef,
    amount: u32,
) -> Result<Option<EventId>, EventError> {
    if catalog.schema_version() < 6 {
        return Ok(None);
    }
    if !state.is_monstrous(permanent) {
        return Ok(None);
    }
    let already_emitted = super::journal(state).iter().any(|row| {
        matches!(
            row.kind,
            EventKind::BecameMonstrous { permanent: prev, .. } if prev == permanent
        )
    });
    if already_emitted {
        return Ok(None);
    }
    let Ok(card) = state.object(permanent) else {
        return Ok(None);
    };
    if card.zone != Zone::Battlefield || card.phased_out || card.face_down {
        return Ok(None);
    }
    let controller = card.controller;
    let owner = card.owner;
    let definition_id = card.definition.clone();
    let monstrous_event = emit(
        state,
        EventKind::BecameMonstrous {
            permanent,
            controller,
            amount,
        },
    )?;
    let Some(definition) = catalog.card(&definition_id) else {
        return Ok(Some(monstrous_event));
    };
    let observer = Observer {
        source: permanent,
        owner,
        controller,
        zone: Zone::Battlefield,
    };
    let mut matched = Vec::new();
    for ability in &definition.abilities {
        let AbilityKind::Triggered {
            event: TriggerEvent::Subscription(subscription),
        } = &ability.kind
        else {
            continue;
        };
        if !matches_self_became_monstrous(subscription, observer, controller, permanent) {
            continue;
        }
        if !condition_holds(state, catalog, subscription, observer.controller, Some(permanent))? {
            continue;
        }
        matched.push(ability);
    }
    if matched.is_empty() {
        return Ok(Some(monstrous_event));
    }
    let source_damage = damage_source_for_object(state, catalog, permanent)?;
    let pending = matched
        .into_iter()
        .map(|ability| {
            (
                TriggerSpec {
                    source: Some(permanent),
                    controller,
                    card: definition.id.clone(),
                    ability: ability.id.clone(),
                },
                TriggerContext::None,
                source_damage,
                false,
            )
        })
        .collect::<Vec<_>>();
    enqueue_discoveries_with_multipliers(state, catalog, monstrous_event, pending)?;
    Ok(Some(monstrous_event))
}

fn bound_self_became_monstrous_subscription(
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    subscription: &super::Subscription,
    source: ObjectRef,
) -> Result<bool, EventError> {
    if catalog.schema_version() < 6
        || !matches!(subscription.timing, super::Timing::SelfBecameMonstrous)
    {
        return Ok(false);
    }
    let Some(EventKind::BecameMonstrous {
        permanent,
        controller,
        ..
    }) = event_kind_at(state, trigger.cause)
    else {
        return Ok(false);
    };
    if *permanent != source || *controller != trigger.controller {
        return Ok(false);
    }
    let owner = state
        .card(source.id)
        .map(|card| card.owner)
        .unwrap_or(*controller);
    Ok(matches_self_became_monstrous(
        subscription,
        Observer {
            source,
            owner,
            controller: trigger.controller,
            zone: Zone::Battlefield,
        },
        *controller,
        *permanent,
    ))
}

/// Emit `EventKind::PermanentExerted` and enqueue only the matching linked
/// `Timing::SelfExerted` trigger(s) for `permanent` (CR 701.39).
pub fn publish_exerted(
    state: &mut State,
    catalog: &Catalog,
    permanent: ObjectRef,
    linked_program: &str,
) -> Result<Option<EventId>, EventError> {
    if catalog.schema_version() < 6 {
        return Ok(None);
    }
    if linked_program.is_empty() || linked_program != linked_program.trim() {
        return Ok(None);
    }
    let Ok(card) = state.object(permanent) else {
        return Ok(None);
    };
    if card.zone != Zone::Battlefield || card.phased_out || card.face_down {
        return Ok(None);
    }
    let controller = card.controller;
    let owner = card.owner;
    let definition_id = card.definition.clone();
    let exert_event = emit(
        state,
        EventKind::PermanentExerted {
            permanent,
            controller,
            linked_program: linked_program.to_owned(),
        },
    )?;
    let Some(definition) = catalog.card(&definition_id) else {
        return Ok(Some(exert_event));
    };
    let observer = Observer {
        source: permanent,
        owner,
        controller,
        zone: Zone::Battlefield,
    };
    let mut matched = Vec::new();
    for ability in &definition.abilities {
        let AbilityKind::Triggered {
            event: TriggerEvent::Subscription(subscription),
        } = &ability.kind
        else {
            continue;
        };
        if !matches_self_exerted(subscription, observer, controller, permanent, linked_program) {
            continue;
        }
        if !condition_holds(state, catalog, subscription, observer.controller, Some(permanent))? {
            continue;
        }
        matched.push(ability);
    }
    if matched.is_empty() {
        return Ok(Some(exert_event));
    }
    let source_damage = damage_source_for_object(state, catalog, permanent)?;
    let pending = matched
        .into_iter()
        .map(|ability| {
            (
                TriggerSpec {
                    source: Some(permanent),
                    controller,
                    card: definition.id.clone(),
                    ability: ability.id.clone(),
                },
                TriggerContext::None,
                source_damage,
                false,
            )
        })
        .collect::<Vec<_>>();
    enqueue_discoveries_with_multipliers(state, catalog, exert_event, pending)?;
    Ok(Some(exert_event))
}

fn bound_self_exerted_subscription(
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    subscription: &super::Subscription,
    source: ObjectRef,
) -> Result<bool, EventError> {
    if catalog.schema_version() < 6
        || !matches!(subscription.timing, super::Timing::SelfExerted { .. })
    {
        return Ok(false);
    }
    let Some(EventKind::PermanentExerted {
        permanent,
        controller,
        linked_program,
    }) = event_kind_at(state, trigger.cause)
    else {
        return Ok(false);
    };
    if *permanent != source || *controller != trigger.controller {
        return Ok(false);
    }
    let owner = state
        .card(source.id)
        .map(|card| card.owner)
        .unwrap_or(*controller);
    Ok(matches_self_exerted(
        subscription,
        Observer {
            source,
            owner,
            controller: trigger.controller,
            zone: Zone::Battlefield,
        },
        *controller,
        *permanent,
        linked_program,
    ))
}

/// Emit `EventKind::Exploited` and enqueue matching `Timing::SelfExploited`
/// triggers for a committed exploit sacrifice (CR 702.110b/c).
///
/// Returns `Ok(None)` without emitting when schema version is below 6 or when
/// the exploiting source had already left the battlefield (or phased out /
/// turned face down) before resolution.
pub fn publish_exploited(
    state: &mut State,
    catalog: &Catalog,
    source: ObjectRef,
    sacrificed: ObjectRef,
    controller: SeatId,
    zone_event: EventId,
) -> Result<Option<EventId>, EventError> {
    if catalog.schema_version() < 6 {
        return Ok(None);
    }
    let Some(facts) =
        validate_exploit_sacrifice(state, catalog, source, sacrificed, controller, zone_event)?
    else {
        return Ok(None);
    };
    let exploit_event = emit_caused(
        state,
        zone_event,
        EventKind::Exploited {
            source,
            sacrificed,
            controller,
            zone_event,
        },
    )?;
    publish_exploited_subscribers(state, catalog, exploit_event, source, facts)?;
    Ok(Some(exploit_event))
}

fn publish_exploited_subscribers(
    state: &mut State,
    catalog: &Catalog,
    exploit_event: EventId,
    source: ObjectRef,
    facts: ExploitSourceFacts,
) -> Result<(), EventError> {
    if catalog.schema_version() < 6 {
        return Ok(());
    }
    let Some(definition) = catalog.card(&facts.definition) else {
        return Ok(());
    };
    let observer = Observer {
        source,
        owner: facts.owner,
        controller: facts.controller,
        zone: Zone::Battlefield,
    };
    let mut matched = Vec::new();
    for ability in &definition.abilities {
        let AbilityKind::Triggered {
            event: TriggerEvent::Subscription(subscription),
        } = &ability.kind
        else {
            continue;
        };
        if !matches_self_exploited(subscription, observer, facts.controller, source) {
            continue;
        }
        if !condition_holds(state, catalog, subscription, observer.controller, Some(source))? {
            continue;
        }
        matched.push(ability);
    }
    if matched.is_empty() {
        return Ok(());
    }
    let pending = matched
        .into_iter()
        .map(|ability| {
            (
                TriggerSpec {
                    source: Some(source),
                    controller: observer.controller,
                    card: definition.id.clone(),
                    ability: ability.id.clone(),
                },
                TriggerContext::None,
                facts.source_damage,
                false,
            )
        })
        .collect::<Vec<_>>();
    enqueue_discoveries_with_multipliers(state, catalog, exploit_event, pending)
}

fn bound_self_exploited_subscription(
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    subscription: &super::Subscription,
    source: ObjectRef,
) -> Result<bool, EventError> {
    if catalog.schema_version() < 6 || !matches!(subscription.timing, super::Timing::SelfExploited)
    {
        return Ok(false);
    }
    let Some(EventKind::Exploited {
        source: ev_source,
        sacrificed,
        controller,
        zone_event,
    }) = event_kind_at(state, trigger.cause)
    else {
        return Ok(false);
    };
    if *ev_source != source || *controller != trigger.controller {
        return Ok(false);
    }
    let Some(EventKind::ZoneChanged {
        from: Some(from),
        origin: Zone::Battlefield,
        destination,
        details: Some(details),
        ..
    }) = event_kind_at(state, *zone_event)
    else {
        return Ok(false);
    };
    if *from != *sacrificed || *destination == Zone::Battlefield {
        return Ok(false);
    }
    let Some(before) = details.before.as_ref() else {
        return Ok(false);
    };
    if before.reference != *sacrificed
        || before.zone != Zone::Battlefield
        || before.controller != *controller
        || !before.has_type(CardType::Creature)
    {
        return Ok(false);
    }
    let owner = details
        .participants
        .map(|p| p.owner)
        .or_else(|| state.card(source.id).map(|card| card.owner))
        .unwrap_or(*controller);
    Ok(matches_self_exploited(
        subscription,
        Observer {
            source,
            owner,
            controller: trigger.controller,
            zone: Zone::Battlefield,
        },
        *controller,
        *ev_source,
    ))
}

fn land_played_origin_and_legendary(
    state: &State,
    land: ObjectRef,
    before_event: Option<EventId>,
) -> (Zone, Option<bool>) {
    for row in super::journal(state).iter().rev() {
        if before_event.is_some_and(|limit| row.id.0 >= limit.0) {
            continue;
        }
        if let EventKind::ZoneChanged {
            origin,
            destination: Zone::Battlefield,
            to: Some(to),
            entry,
            ..
        } = &row.kind
            && *to == land
        {
            return (*origin, entry.as_ref().map(|facts| facts.legendary));
        }
    }
    (Zone::Hand, None)
}

fn publish_land_played_subscribers(
    state: &mut State,
    catalog: &Catalog,
    land_event: EventId,
    actor: SeatId,
    land: ObjectRef,
    origin: Zone,
    legendary: bool,
) -> Result<(), EventError> {
    if catalog.schema_version() < 6 {
        return Ok(());
    }
    let mut pending = Vec::new();
    {
        let read = crate::game::layers::CharacteristicRead::new(state, catalog);
        for card in state.battlefield() {
            if !state.player(card.controller)?.in_game {
                continue;
            }
            let Some((definition, programs)) = active_programs(&read, catalog, card)? else {
                continue;
            };
            let observer = Observer {
                source: card.reference(),
                owner: card.owner,
                controller: card.controller,
                zone: Zone::Battlefield,
            };
            for ability in programs {
                if !crate::game::layers::station_ability_active(card, definition, &ability.id)
                    || !crate::game::layers::component_ability_active(
                        state,
                        card,
                        definition,
                        &ability.id,
                    )
                {
                    continue;
                }
                let AbilityKind::Triggered { event } = &ability.kind else {
                    continue;
                };
                for subscription in event.subscriptions() {
                    if !matches_land_played(subscription, observer, actor, land, origin, legendary)
                    {
                        continue;
                    }
                    if !condition_holds(
                        state,
                        catalog,
                        subscription,
                        observer.controller,
                        Some(observer.source),
                    )? {
                        continue;
                    }
                    let source_damage =
                        damage_source_for_object(state, catalog, observer.source)?;
                    pending.push((
                        TriggerSpec {
                            source: Some(observer.source),
                            controller: observer.controller,
                            card: definition.id.clone(),
                            ability: ability.id.clone(),
                        },
                        TriggerContext::None,
                        source_damage,
                        false,
                    ));
                }
            }
        }
    }
    if pending.is_empty() {
        return Ok(());
    }
    enqueue_discoveries_with_multipliers(state, catalog, land_event, pending)
}

fn observes_transformation(
    subscription: &super::Subscription,
    source: ObjectRef,
    controller: SeatId,
    after: &CharacteristicFacts,
    transformed_face: Option<&str>,
) -> bool {
    subscription.source == super::SourceRoster::Battlefield && match &subscription.timing {
        super::Timing::Transformed { predicate } => {
            matches(after, predicate, MatchContext { source: Some(source), controller })
        }
        super::Timing::SourceTransformedInto { name } => {
            source == after.reference && controller == after.controller
                && transformed_face == Some(name.as_str())
        }
        _ => false,
    }
}

fn observed_transform_face_programs<'a>(
    definition: &'a CardDefinition,
    face: crate::game::state::FaceState,
    facts: &CharacteristicFacts,
) -> Option<(&'a str, &'a [AbilityDefinition])> {
    let (name, programs) = definition.transform_face_programs(face)?;
    let presented = if face.is_back() { name } else { definition.name.as_str() };
    (facts.name == presented || facts.name == name).then_some((name, programs))
}

pub(crate) fn publish_transformation(
    state: &mut State,
    catalog: &Catalog,
    before: CharacteristicFacts,
    from_face: crate::game::state::FaceState,
    cause: Option<EventId>,
) -> Result<(), EventError> {
    let object = before.reference;
    let to_face = state.face_state(object).ok_or(EventError::Invalid(
        "transformed permanent no longer has its committed incarnation",
    ))?;
    let after = current_characteristics(state, catalog, object)
        .map_err(facts_error)?
        .ok_or(EventError::Invalid("transformed permanent lacks committed facts"))?;
    if from_face.toggled() != to_face || after.zone != Zone::Battlefield
        || before.zone != Zone::Battlefield || before.controller != after.controller
    {
        return Err(EventError::Invalid("invalid transformation before/after facts"));
    }
    let transformed_face = {
        let read = crate::game::layers::CharacteristicRead::new(state, catalog);
        source_programs(&read, catalog, state.object(object)?)?
            .and_then(|(definition, _)| observed_transform_face_programs(definition, to_face, &after))
            .map(|(name, _)| name.to_owned())
    };
    let committed = EventKind::PermanentTransformed {
        before,
        after: after.clone(),
        from_face,
        to_face,
    };
    let event = match cause {
        Some(cause) => emit_caused(state, cause, committed)?,
        None => emit(state, committed)?,
    };
    publish_timing_subscribers_with_read(
        state, catalog, event, &[Zone::Battlefield],
        |_, _, subscription, observer| {
            Ok(observes_transformation(
                subscription, observer.source, observer.controller, &after, transformed_face.as_deref(),
            ).then_some(TriggerContext::None))
        },
    )
}

fn bound_land_played_subscription(
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    subscription: &super::Subscription,
    source: ObjectRef,
) -> Result<bool, EventError> {
    if catalog.schema_version() < 6
        || !matches!(subscription.timing, super::Timing::LandPlayed { .. })
    {
        return Ok(false);
    }
    let Some(EventKind::LandPlayed { seat, land }) = event_kind_at(state, trigger.cause) else {
        return Ok(false);
    };
    let (origin, entry_legendary) =
        land_played_origin_and_legendary(state, *land, Some(trigger.cause));
    let legendary = match entry_legendary {
        Some(flag) => flag,
        None => current_characteristics(state, catalog, *land)
            .map_err(facts_error)?
            .is_some_and(|facts| facts.legendary),
    };
    let owner = state
        .card(source.id)
        .map(|card| card.owner)
        .unwrap_or(trigger.controller);
    Ok(matches_land_played(
        subscription,
        Observer {
            source,
            owner,
            controller: trigger.controller,
            zone: Zone::Battlefield,
        },
        *seat,
        *land,
        origin,
        legendary,
    ))
}

pub(super) fn publish_discard_subscribers(
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
) -> Result<(), EventError> {
    let (owner, opponents) = super::library_disclosure::discard_receipt(state, event)
        .ok_or(EventError::Invalid("discard action differs from retained members"))?;
    publish_timing_subscribers(state, catalog, event, &[Zone::Battlefield], |subscription, observer| {
        Ok((subscription.cardinality == super::Cardinality::OneOrMore
            && matches_discard(subscription, observer, owner))
            .then_some(TriggerContext::Discard { event }))
    })?;
    let mut pending = Vec::new();
    for source in opponents {
        let Ok(card) = state.object(source) else { continue };
        if card.owner != owner || card.face_down || card.phased_out {
            continue;
        }
        let Some(definition) = catalog.card(&card.definition) else { continue };
        for ability in &definition.abilities {
            if !matches!(&ability.kind, AbilityKind::Triggered {
                event: TriggerEvent::SelfDiscardedByOpponentEffect
            }) {
                continue;
            }
            pending.push((
                TriggerSpec {
                    source: Some(source),
                    controller: owner,
                    card: definition.id.clone(),
                    ability: ability.id.clone(),
                },
                TriggerContext::Discard { event },
                damage_source_for_object(state, catalog, source)?,
                true,
            ));
        }
    }
    enqueue_discoveries_with_multipliers(state, catalog, event, pending)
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
                    if !crate::game::layers::station_ability_active(
                        card,
                        definition,
                        &ability.id,
                    ) || !crate::game::layers::component_ability_active(
                        state,
                        card,
                        definition,
                        &ability.id,
                    ) {
                        continue;
                    }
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
    enqueue_discoveries_with_multipliers(
        state,
        catalog,
        event,
        pending
            .into_iter()
            .map(|(spec, context, source_damage)| (spec, context, source_damage, true))
            .collect(),
    )
}

pub(super) fn publish_prior_zone_subscriptions(
    state: &mut State,
    before: ZoneBeforeWindow,
    events: &[EventId],
) -> Result<(), EventError> {
    publish_zone_windows(state, None, before, Vec::new(), events, |_, _, _| Ok(true))
}

fn publish_zone_windows(
    state: &mut State,
    catalog: Option<&Catalog>,
    before: ZoneBeforeWindow,
    after: Vec<ZoneObserver>,
    events: &[EventId],
    mut admit: impl FnMut(&State, &ZoneObserver, &[super::BoundMember]) -> Result<bool, EventError>,
) -> Result<(), EventError> {
    let (pending, dies_pending) = {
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
                catalog,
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
                    observer.granted_body.clone(),
                    members,
                ));
            }
        }
        let mut dies_pending = Vec::new();
        if !before.dies_observers.is_empty() {
            for &event in events {
                let Some(EventKind::ZoneChanged {
                    from: Some(prior),
                    origin: Zone::Battlefield,
                    destination: Zone::Graveyard,
                    ..
                }) = event_kind_at(state, event)
                else {
                    continue;
                };
                let Some(receipt) = super::departures::departure(state, *prior) else {
                    continue;
                };
                if receipt.event != event {
                    continue;
                }
                for observer in &before.dies_observers {
                    let intervening_ok = match &observer.intervening {
                        Some(condition) => match catalog {
                            Some(catalog) => condition.holds(
                                state,
                                catalog,
                                MatchContext {
                                    controller: observer.source.controller,
                                    source: Some(observer.source.source),
                                },
                            )?,
                            None => false,
                        },
                        None => true,
                    };
                    if intervening_ok
                        && crate::game::events::death_observers::matches_dies_observer_with_chosen_type(
                            receipt,
                            observer.source,
                            &observer.filter,
                            receipt.counters_before(),
                            observer.chosen_creature_type.as_deref(),
                        )
                        && observer.filter.matches_damage_history(
                            &state.damage_pairs_this_turn,
                            observer.source.source,
                            *prior,
                        )
                    {
                        dies_pending.push((
                            observer.source,
                            observer.card.clone(),
                            observer.ability.clone(),
                            observer.source_damage,
                            event,
                            *prior,
                        ));
                    }
                }
            }
        }
        (pending, dies_pending)
    };
    for (source, card, ability, damage, cause, subject) in dies_pending {
        if !state.player(source.controller)?.in_game {
            continue;
        }
        if let Some(catalog) = catalog {
            enqueue_discovery_with_multipliers(
                state,
                catalog,
                cause,
                TriggerSpec {
                    source: Some(source.source),
                    controller: source.controller,
                    card,
                    ability,
                },
                TriggerContext::SubscribedZone {
                    subject,
                    event: cause,
                },
                damage,
                true,
            )?;
        } else {
            enqueue_discovery(
                state,
                cause,
                TriggerSpec {
                    source: Some(source.source),
                    controller: source.controller,
                    card,
                    ability,
                },
                TriggerContext::SubscribedZone {
                    subject,
                    event: cause,
                },
                damage,
            )?;
        }
    }
    for (source, card, ability, limit, damage, old_wire, granted_body, members) in pending {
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
        if let Some(catalog) = catalog {
            enqueue_granted_discovery_with_multipliers(
                state,
                catalog,
                cause,
                TriggerSpec {
                    source: Some(source.source),
                    controller: source.controller,
                    card,
                    ability,
                },
                context,
                damage,
                limit.is_none(),
                granted_body,
            )?;
        } else {
            enqueue_granted_discovery(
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
                granted_body,
            )?;
        }
    }
    Ok(())
}

fn matches_zone_receipt(
    state: &State,
    catalog: &Catalog,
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
        Some(catalog),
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
        if member.saddled != state.is_saddled(member.facts.reference) {
            return Err(EventError::Invalid(
                "attack saddled fact does not match the committed permanent state",
            ));
        }
        if member.had_counter {
            return Err(EventError::Invalid("attack producer supplied an untrusted counter fact"));
        }
        if catalog.schema_version() >= 6
            && state.object(member.facts.reference)?.counters.values().any(|&count| count != 0)
            && catalog.cards().any(|card| card.abilities.iter().any(|ability|
                matches!(&ability.kind, AbilityKind::Triggered { event }
                    if event.subscriptions().iter().any(|sub| matches!(sub.timing,
                        super::Timing::Attack { subject: AttackSubject::DirectPlayerAttack { has_counter: true, .. } })))))
        {
            member.had_counter = true;
        }
        if !member.equipment.is_empty() {
            return Err(EventError::Invalid(
                "attack producer supplied untrusted equipment facts",
            ));
        }
        member.equipment = attached_equipment_observers(state, catalog, member.facts.reference)?;
        if !member.attached_attack_sources.is_empty() {
            return Err(EventError::Invalid("untrusted attack attachment observations"));
        }
        if catalog.schema_version() >= 6 {
            let wearer = member.facts.reference;
            let read = crate::game::layers::CharacteristicRead::new(state, catalog);
            for &source in &state.object(wearer)?.attachments {
                let Some(link) = crate::game::attachments::current_object_attachment(state, source)
                    .map_err(EventError::Dependency)? else { continue; };
                if link.recipient != wearer {
                    return Err(EventError::Invalid("attack attachment is not reciprocal"));
                }
                let card = state.object(source)?;
                if let Some((_, programs)) = source_programs(&read, catalog, card)?
                    && programs.iter().any(|ab| matches!(&ab.kind, AbilityKind::Triggered { event }
                        if event.subscriptions().iter().any(|sub| matches!(sub.timing,
                            super::Timing::Attack { subject: AttackSubject::SourceOrAttachedCreature | AttackSubject::SealedAttachedCreature }))))
                {
                    member.attached_attack_sources.push((source, card.controller));
                }
            }
        }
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
    if attacker_count > 0 {
        if catalog.schema_version() >= 6 {
            publish_timing_subscribers_with_read(
                state, catalog, event, &[Zone::Command],
                |state, _, subscription, observer| {
                    let super::Timing::Attack {
                        subject: subject @ AttackSubject::QualifiedDeclaration { .. },
                    } = &subscription.timing else {
                        return Ok(None);
                    };
                    if subscription.source != super::SourceRoster::Command
                        || declaration.active != observer.controller
                    {
                        return Ok(None);
                    }
                    for (index, attack) in declaration.members.iter().enumerate() {
                        let occurrence = Occurrence::Attack(attack, index as u32, attacker_count);
                        if matches_attack_subject_in_state(
                            state, catalog, event, index as u32, attack.facts.reference,
                            observer.source, observer.controller, subject,
                        )? {
                            return Ok(Some(occurrence.context(event)));
                        }
                    }
                    Ok(None)
                },
            )?;
        }
        super::triggers::advance_attack_delays_at(state, event)?;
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

/// CR 509.1h: Discover unblocked-attacker triggers caused by `event` (`AttackersUnblocked`).
/// Distinct from `AttackersDeclared` triggers: `cause` is the `AttackersUnblocked` event ID,
/// so CR 508.3a attack-trigger multipliers do not double these triggers.
pub fn discover_unblocked_attackers(
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    declaration: EventId,
    attackers: &[ObjectRef],
) -> Result<(), EventError> {
    let decl = match event_kind(state, declaration) {
        Some(EventKind::Combat(CombatEvent::AttackersDeclared {
            declaration: Some(decl),
            ..
        })) => decl.clone(),
        _ => return Ok(()),
    };
    for &attacker in attackers {
        if let Some((index, member)) = decl
            .members
            .iter()
            .enumerate()
            .find(|(_, row)| row.facts.reference == attacker)
        {
            discover(
                state,
                catalog,
                event,
                Occurrence::Unblocked {
                    declaration,
                    attack: member,
                    member: index as u32,
                },
            )?;
        }
    }
    Ok(())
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
        let mut seen = std::collections::BTreeSet::<(ObjectRef, AbilityId, ObjectRef)>::new();
        let mut seen_becomes_blocked = std::collections::BTreeSet::<(ObjectRef, AbilityId, ObjectRef)>::new();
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
                    if !crate::game::layers::station_ability_active(
                        card,
                        definition,
                        &ability.id,
                    ) || !crate::game::layers::component_ability_active(
                        state,
                        card,
                        definition,
                        &ability.id,
                    ) {
                        continue;
                    }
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
                    if !seen.insert((row.blocker, ability.id.clone(), row.blocker)) {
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
                        crate::game::layers::component_ability_active(
                            state,
                            card,
                            definition,
                            &ability.id,
                        ) && matches!(
                            &ability.kind,
                            AbilityKind::Triggered { event: trigger_event }
                                if trigger_event.subscriptions().iter().any(|sub| matches!(
                                    sub.timing,
                                    super::Timing::Block { .. }
                                        | super::Timing::BlockPair { .. }
                                        | super::Timing::BlockCounterpartPair { .. }
                                        | super::Timing::BecomesBlocked { .. }
                                        | super::Timing::BecomesBlockedBy { .. }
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
                                    let member = block_occurrence_member(*subject, observer.source, row);
                                    if !seen.insert((observer.source, ability.id.clone(), member)) {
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
                                super::Timing::BecomesBlocked { subject } => {
                                    if !matches_becomes_blocked_subject_row(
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
                                    // CR 509.1h: fire at most once per blocked attacker per combat.
                                    if !seen_becomes_blocked.insert((
                                        observer.source,
                                        ability.id.clone(),
                                        row.attacker,
                                    )) {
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
                                super::Timing::BecomesBlockedBy { blocker } => {
                                    // CR 509.1h: fire once per matching blocker declared
                                    // against this attacking creature (no per-attacker dedup).
                                    if row.attacker != observer.source
                                        || !matches_block_pair_attacker(
                                            blocker.as_ref(),
                                            row.blocker_facts.as_ref(),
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
                                super::Timing::BlockCounterpartPair { counterpart } => {
                                    let counterpart_facts = if row.blocker == observer.source {
                                        row.attacker_facts.as_ref()
                                    } else if row.attacker == observer.source {
                                        row.blocker_facts.as_ref()
                                    } else {
                                        continue;
                                    };
                                    if !matches_block_pair_attacker(
                                        counterpart.as_ref(),
                                        counterpart_facts,
                                        observer.controller,
                                        observer.source,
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
            admitted.push((spec, context, source_damage, limit.is_none()));
        }
    }
    enqueue_discoveries_with_multipliers(state, catalog, event, admitted)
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
    discover_cipher(state, catalog, event)?;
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

pub(crate) fn publish_dungeon_completion_observers(
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
) -> Result<(), EventError> {
    if catalog.schema_version() < 6 {
        return Ok(());
    }
    let Some(EventKind::DungeonCompleted { owner, .. }) = event_kind(state, event) else {
        return Err(EventError::Invalid("completion observers require a retired dungeon receipt"));
    };
    let owner = *owner;
    publish_timing_subscribers(
        state, catalog, event, &[Zone::Battlefield, Zone::Graveyard],
        |subscription, observer| {
            Ok((subscription.timing == super::Timing::DungeonCompleted
                && subscription.source.zone() == observer.zone
                && owner == observer.controller).then_some(TriggerContext::None))
        },
    )
}

fn discover_cipher(state: &mut State, catalog: &Catalog, damage: EventId) -> Result<(), EventError> {
    if catalog.schema_version() < 6 { return Ok(()); }
    let mut pending = Vec::new();
    for (link, actor) in state.encoded_cipher_at_damage(damage) {
        let member = state.object(link.subject)?;
        if !crate::game::layers::retains_ability_granted_at(
            state, catalog, link.source, member.timestamp,
        ).map_err(facts_error)? {
            continue;
        }
        let definition = catalog.card(&member.definition)
            .ok_or(EventError::Invalid("encoded card definition is absent"))?;
        let ability = crate::game::effects::cipher::cipher_trigger(definition)
            .ok_or(EventError::Invalid("encoded card has no authored Cipher trigger"))?;
        pending.push((TriggerSpec {
            controller: actor, source: Some(link.source), card: definition.id.clone(), ability: ability.id.clone(),
        }, TriggerContext::Cipher { damage, link }, None));
    }
    enqueue_discoveries(state, damage, pending)
}

fn matches_life_gain(
    state: &State,
    event: EventId,
    controller: SeatId,
    scope: super::LifeGainScope,
) -> bool {
    use super::LifeGainScope;
    let Some(EventKind::LifeGained { seat, amount, .. }) = event_kind(state, event) else {
        return false;
    };
    if *amount == 0 {
        return false;
    }
    if scope == LifeGainScope::Opponent {
        return *seat != controller;
    }
    let Some(time) = super::event_time(state, event) else { return false };
    if *seat != controller || time.turn_sequence == 0
        || (scope == LifeGainScope::FirstOnControllerTurn && time.active_player != Some(controller))
    {
        return false;
    }
    !super::journal(state).iter().rev().filter(|row| row.id < event)
        .take_while(|row| super::event_time(state, row.id)
            .is_some_and(|row_time| row_time.turn_sequence == time.turn_sequence))
        .any(|row| matches!(row.kind, EventKind::LifeGained { seat, amount, .. }
            if seat == controller && amount > 0))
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
    if direction == LifeDirection::Loss {
        super::player_speed::discover_increase(state, catalog, seat, event)?;
    }
    discover(
        state,
        catalog,
        event,
        Occurrence::Life {
            seat,
            direction,
            amount,
        },
    )?;
    if direction == LifeDirection::Gain && catalog.schema_version() >= 6 {
        publish_timing_subscribers_with_read(
            state, catalog, event, &[Zone::Battlefield, Zone::Graveyard],
            |state, _, subscription, observer| {
                let super::Timing::LifeGain { scope } = subscription.timing else {
                    return Ok(None);
                };
                Ok((subscription.source.zone() == observer.zone
                    && matches_life_gain(state, event, observer.controller, scope))
                    .then_some(TriggerContext::Life { event }))
            },
        )?;
    }
    Ok(())
}

fn optional_result_counter_receipt(
    timing: &Timing,
    source: ObjectRef,
    controller: SeatId,
    subject: ObjectRef,
    counter: &str,
    actor: Option<SeatId>,
    was_creature: Option<bool>,
    recipient_controller: Option<SeatId>,
) -> bool {
    use crate::game::artifacts::ControllerRelation;
    let Timing::CounterPlaced { subject: relation, predicate, .. } = timing else { return false };
    if counter != "+1/+1" || actor != Some(controller) || recipient_controller.is_none() {
        return false;
    }
    match (*relation, predicate.controller) {
        (super::SubjectRelation::Source, ControllerRelation::Any) => source == subject,
        (super::SubjectRelation::Any, ControllerRelation::Any) => was_creature == Some(true),
        (super::SubjectRelation::Any, ControllerRelation::ContextController) =>
            was_creature == Some(true) && recipient_controller == Some(controller),
        _ => false,
    }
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
    let actor = match event_kind(state, event) {
        Some(EventKind::CounterPlaced {
            subject: actual,
            counter: actual_counter,
            amount: actual_amount,
            actor,
            ..
        }) if *actual == subject
            && actual_counter.as_str() == counter
            && *actual_amount == amount =>
        {
            *actor
        }
        _ => {
            return Err(EventError::Invalid(
                "counter trigger lacks actual committed counter placement event",
            ));
        }
    };
    let Some(facts) = current_or_departed_facts(state, catalog, subject)? else {
        return Ok(());
    };
    let mut new_count = state
        .object(subject)?
        .counters
        .get(counter)
        .copied()
        .unwrap_or(0);
    // Rewind any later committed counter deltas for this exact (subject, counter)
    // so batched placements discovered after commit still report each receipt's
    // own `(prev_count, new_count)` range.
    for later in super::events_after(state, event).iter().rev() {
        match &later.kind {
            EventKind::CounterPlaced {
                subject: later_subject,
                counter: later_counter,
                amount: later_amount,
                ..
            } if *later_subject == subject && later_counter.as_str() == counter => {
                new_count = new_count.saturating_sub(*later_amount);
            }
            EventKind::CounterRemoved {
                subject: later_subject,
                counter: later_counter,
                amount: later_amount,
                ..
            } if *later_subject == subject && later_counter.as_str() == counter => {
                new_count = new_count.saturating_add(*later_amount);
            }
            _ => {}
        }
    }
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
            actor,
        },
    )
}

#[cfg(test)]
fn rewind_counter_removed_range<'a>(
    baseline_after: u32, before_departure_id: Option<EventId>,
    later_events: impl DoubleEndedIterator<Item = &'a Event>,
    subject: ObjectRef, counter: &str, amount: u32,
) -> Option<(u32, u32)> {
    let after = rewind_counter_count(baseline_after, before_departure_id, later_events, subject, counter)?;
    Some((after.checked_add(amount)?, after))
}

fn counter_removed_range(
    state: &State, event: EventId, subject: ObjectRef, counter: &str, amount: u32,
) -> Option<(u32, u32)> {
    let after = counter_count_at_occurrence(state, event, subject, counter)?;
    Some((after.checked_add(amount)?, after))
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
    if counter == "defense"
        && counter_removed_range(state, event, subject, counter, amount) != Some((before, after))
    {
        return Err(EventError::Invalid(
            "defense trigger requires its recorded counter transition",
        ));
    }
    let Some(facts) = current_or_departed_facts(state, catalog, subject)? else {
        return Ok(());
    };
    if facts.zone == Zone::Exile {
        if catalog.schema_version() < 6 || counter != "time" {
            return Ok(());
        }
        let card = state.object(subject)?;
        if card.face_down || card.owner != facts.controller {
            return Ok(());
        }
        let Some(definition) = catalog.card(&card.definition) else { return Ok(()) };
        let mut pending = Vec::new();
        for ability in &definition.abilities {
            let AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) } = &ability.kind else {
                continue;
            };
            if sub.source != super::SourceRoster::Exile || !matches!(sub.timing,
                Timing::CounterRemoved { exile_source: true, last_only: false, .. })
                || !matches_counter_removed(&sub.timing, subject, card.owner, &facts, counter, before, after)
                || (matches!(sub.timing, Timing::CounterRemoved { owner_only: true, .. })
                    && counter_removing_player(state, event) != Some(card.owner))
                || sub.intervening.is_some() || sub.limit.is_some()
            {
                continue;
            }
            for _ in 0..amount {
                pending.push((TriggerSpec {
                    source: Some(subject), controller: card.owner,
                    card: definition.id.clone(), ability: ability.id.clone(),
                }, TriggerContext::CounterRemoved { event, subject }, None));
            }
        }
        return enqueue_discoveries(state, event, pending);
    }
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

fn counter_removing_player(state: &State, event: EventId) -> Option<SeatId> {
    match event_kind(state, event)? {
        EventKind::CounterRemoved { payment: Some(payment), actor: None, .. } => Some(payment.payer),
        EventKind::CounterRemoved { payment: None, actor, .. } => *actor,
        _ => None,
    }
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
    if !target_is_player {
        crate::game::effects::gain_control::reconcile_attached_source_control(
            state, catalog, attachment, event,
        ).map_err(EventError::Dependency)?;
    }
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

/// CR 702.140: Discover `TriggerEvent::SelfMutated` observers for a committed
/// `EventKind::Mutated` event on `permanent`.
pub fn discover_mutated(
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    permanent: ObjectRef,
) -> Result<(), EventError> {
    if !matches!(
        event_kind(state, event),
        Some(EventKind::Mutated {
            permanent: actual, ..
        }) if *actual == permanent
    ) {
        return Err(EventError::Invalid(
            "mutate trigger lacks actual committed Mutated event",
        ));
    }
    if catalog.schema_version() < 6 {
        return Ok(());
    }
    let Some(facts) = current_or_departed_facts(state, catalog, permanent)? else {
        return Ok(());
    };
    discover(state, catalog, event, Occurrence::Mutated(&facts))
}

/// CR 716.2a: Discover `TriggerEvent::SelfClassLevelChanged` observers for a
/// committed `EventKind::ClassLevelChanged` event on `permanent`.
pub fn discover_class_level_changed(
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    permanent: ObjectRef,
    level: u8,
) -> Result<(), EventError> {
    if !matches!(
        event_kind(state, event),
        Some(EventKind::ClassLevelChanged {
            permanent: actual,
            level: actual_level,
            ..
        }) if *actual == permanent && *actual_level == level
    ) {
        return Err(EventError::Invalid(
            "class level trigger lacks actual committed ClassLevelChanged event",
        ));
    }
    if catalog.schema_version() < 6 || !matches!(level, 2 | 3) {
        return Ok(());
    }
    let Some(facts) = current_or_departed_facts(state, catalog, permanent)? else {
        return Ok(());
    };
    discover(
        state,
        catalog,
        event,
        Occurrence::ClassLevelChanged {
            facts: &facts,
            level,
        },
    )
}

/// CR 716.2a: Emit `EventKind::ClassLevelChanged` and discover matching
/// `TriggerEvent::SelfClassLevelChanged` triggers when a Class permanent
/// advances to `level` (2 or 3).
///
/// Returns `Ok(None)` without emitting when schema version is below 6, when
/// `level` is not 2 or 3, when the permanent is not live on the battlefield,
/// when its recorded `class_level` does not equal `Some(level)`, or when this
/// exact incarnation has already emitted `EventKind::ClassLevelChanged` for
/// `level`.
pub fn publish_class_level_changed(
    state: &mut State,
    catalog: &Catalog,
    permanent: ObjectRef,
    level: u8,
) -> Result<Option<EventId>, EventError> {
    if catalog.schema_version() < 6 || !matches!(level, 2 | 3) {
        return Ok(None);
    }
    let already_emitted = super::journal(state).iter().any(|row| {
        matches!(
            row.kind,
            EventKind::ClassLevelChanged {
                permanent: prev,
                level: prev_level,
                ..
            } if prev == permanent && prev_level == level
        )
    });
    if already_emitted {
        return Ok(None);
    }
    let Ok(card) = state.object(permanent) else {
        return Ok(None);
    };
    if card.zone != Zone::Battlefield
        || card.phased_out
        || card.face_down
        || card.permanent_statuses().class_level != Some(level)
    {
        return Ok(None);
    }
    let controller = card.controller;
    let event = emit(
        state,
        EventKind::ClassLevelChanged {
            permanent,
            controller,
            level,
        },
    )?;
    discover_class_level_changed(state, catalog, event, permanent, level)?;
    Ok(Some(event))
}

/// Publish the transition of a live Room after the door state has committed.
pub(crate) fn publish_room_unlocked(
    state: &mut State, catalog: &Catalog, cause: Option<EventId>, permanent: ObjectRef,
    door: crate::game::state::RoomDoor, became_fully_unlocked: bool,
) -> Result<(), EventError> {
    let card = state.object(permanent)?;
    let doors = card.unlocked_doors.as_ref()
        .ok_or(EventError::Invalid("Room event lacks its authoritative door state"))?;
    if catalog.schema_version() != 6 || card.zone != Zone::Battlefield || card.face_down
        || card.phased_out || !doors.is_unlocked(door)
        || doors.is_fully_unlocked() != became_fully_unlocked
    {
        return Err(EventError::Invalid("Room event differs from the committed transition"));
    }
    let controller = card.controller;
    let unlocked_mask = doors.unlocked_mask;
    let kind = EventKind::RoomUnlocked { permanent, controller, door, unlocked_mask };
    let event = if let Some(cause) = cause { emit_caused(state, cause, kind)? } else { emit(state, kind)? };
    discover(state, catalog, event, Occurrence::RoomUnlocked {
        permanent, controller, door, unlocked_mask,
    })
}

fn event_kind(state: &State, event: EventId) -> Option<&EventKind> {
    event_kind_at(state, event)
}

fn is_grouped_life_attack(sub: &super::Subscription) -> bool {
    matches!(sub.timing, super::Timing::Attack {
        subject: AttackSubject::PlayerAttacked { defender: PlayerAttackedDefender::OpponentWithMoreLife, .. }
    })
}

fn opponent_has_more_life(
    state: &State, controller: SeatId, recipient: AttackRecipient, declaring: bool,
) -> Result<bool, EventError> {
    let AttackRecipient::Player(defender) = recipient else { return Ok(false) };
    let player = state.player(defender)?;
    if !state.player(controller)?.in_game || (declaring && (!player.in_game || defender == controller)) {
        return Ok(false);
    }
    // Elimination freezes the original defender's final individual life total.
    Ok(state.players().iter().any(|other| other.in_game && other.id != defender
        && other.id != controller && other.life < player.life))
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum AttachedPlayerAttackReward {
    Draw,
    UntapNonland,
    OptionalDiscardDraw,
}

pub(crate) fn attached_player_attacked(sub: &super::Subscription) -> bool {
    sub.source == super::SourceRoster::Battlefield
        && sub.cardinality == super::Cardinality::EachMember
        && sub.intervening.is_none() && sub.limit.is_none()
        && matches!(sub.timing, super::Timing::Attack {
            subject: AttackSubject::PlayerAttacked {
                attacker: PlayerAttackedAttacker::Any,
                defender: PlayerAttackedDefender::AttachedPlayer,
                min_attackers: 1,
                per_player: true,
            },
        })
}

pub(crate) fn attached_player_attack_reward(
    ability: &AbilityDefinition,
) -> Option<AttachedPlayerAttackReward> {
    use crate::game::artifacts::{ObjectPredicate, Operation, RecipientRef};
    if !matches!(&ability.kind, AbilityKind::Triggered {
        event: TriggerEvent::Subscription(sub),
    } if attached_player_attacked(sub))
        || !ability.targets.is_empty() || !ability.target_groups.is_empty()
        || ability.has_mode_shape() || ability.costs.is_some()
    {
        return None;
    }
    match ability.instructions.as_slice() {
        [Operation::Draw { amount: 1 },
            Operation::DrawFor { amount: 1, recipient: RecipientRef::ContextPlayer }] =>
            Some(AttachedPlayerAttackReward::Draw),
        [Operation::OfferOptionalPayment {
            payer: RecipientRef::AttackingPlayer,
            cost: crate::game::artifacts::instruction::OptionalPaymentCost::Discard { predicate, amount: 1 },
            mandatory: false,
            then_body,
            else_body,
        }] if *predicate == ObjectPredicate {
                zones: vec![Zone::Hand],
                known_to_actor: Some(true),
                ..ObjectPredicate::default()
            }
            && then_body.as_slice() == [Operation::DrawFor { amount: 1, recipient: RecipientRef::AttackingPlayer }]
            && else_body.is_empty() => Some(AttachedPlayerAttackReward::OptionalDiscardDraw),
        body if body == Operation::attached_player_attack_untap_body() =>
            Some(AttachedPlayerAttackReward::UntapNonland),
        _ => None,
    }
}

pub(crate) fn entry_attached_player_attack_reward(
    catalog: &Catalog,
    entry: &crate::game::scheduler::StackEntry,
) -> Option<AttachedPlayerAttackReward> {
    catalog.ability(entry.object.program.ability.as_deref()?)
        .and_then(attached_player_attack_reward)
}

/// Resolve the original declaring opponent even if the attack or attachment has since ended.
pub(crate) fn opponent_attacking_attached_player(
    state: &State,
    entry: &crate::game::scheduler::StackEntry,
) -> Result<Option<SeatId>, EventError> {
    let (declaration, attacker, _) = direct_attack_seats(state, entry.trigger_context)?;
    if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == declaration) {
        return Err(EventError::Invalid("attached player attack lost its occurrence"));
    }
    Ok((attacker != entry.object.controller && state.player(attacker)?.in_game).then_some(attacker))
}

/// A grouped attack's draw recipient is the original declaring player,
/// even after the first member stopped attacking.
pub(crate) fn grouped_attack_drawer(
    state: &State, catalog: &Catalog, entry: &crate::game::scheduler::StackEntry,
) -> Result<Option<SeatId>, EventError> {
    let Some(ability) = entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
        else { return Ok(None) };
    if !matches!(&ability.kind, AbilityKind::Triggered {
        event: TriggerEvent::Subscription(sub)
    } if is_grouped_life_attack(sub)) {
        return Ok(None);
    }
    let TriggerContext::Attack { declaration, member, attacker, recipient } = entry.trigger_context
        else { return Err(EventError::Invalid("grouped attack lacks its declaration")) };
    if !declared_member(state, declaration, member, attacker, recipient)
        || !matches!(recipient, AttackRecipient::Player(_))
    {
        return Err(EventError::Invalid("grouped attack changed its original player"));
    }
    let decl = event_kind(state, declaration).and_then(attack_declaration)
        .ok_or(EventError::Invalid("grouped attack declaration is missing"))?;
    Ok(Some(decl.active))
}

pub(crate) fn attacking_opponent_for_exile(
    state: &State, actor: SeatId, discovery: EventId,
) -> Option<SeatId> {
    let EventKind::TriggerDiscovered { occurrence } = event_kind(state, discovery)? else { return None };
    let TriggerContext::Attack { declaration, member, attacker, recipient } = occurrence.context
        else { return None };
    let decl = attack_declaration(event_kind(state, declaration)?)?;
    (occurrence.controller == actor && occurrence.discovery == Some(discovery)
        && occurrence.cause == declaration && decl.active != actor
        && defends_player_or_walker(recipient, actor)
        && declared_member(state, declaration, member, attacker, recipient))
        .then_some(decl.active)
}

fn defends_player_or_walker(recipient: AttackRecipient, controller: SeatId) -> bool {
    recipient.defending_player() == controller && match recipient {
        AttackRecipient::Player(_) => true,
        AttackRecipient::Object(row) => row.permanent.kind == combat::AttackedPermanentKind::Planeswalker,
    }
}

pub(super) fn tracks_defended_attack(ability: &AbilityDefinition) -> bool {
    matches!(&ability.kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }
        if matches!(sub.timing, super::Timing::Attack {
            subject: AttackSubject::PlayerAttacked {
                defender: PlayerAttackedDefender::ControllerOrPlaneswalker,
                min_attackers: 2, ..
            }
        }))
}

fn attack_declaration(kind: &EventKind) -> Option<&AttackDeclaration> {
    if let EventKind::Combat(CombatEvent::AttackersDeclared { declaration, .. }) = kind {
        declaration.as_ref()
    } else {
        None
    }
}

/// Validate a direct-player attack against the immutable declaration member.
pub(crate) fn direct_attack_seats(
    state: &State,
    context: TriggerContext,
) -> Result<(EventId, SeatId, SeatId), EventError> {
    let TriggerContext::Attack {
        declaration, member, attacker, recipient: AttackRecipient::Player(defender),
    } = context else {
        return Err(EventError::Invalid("declared attacker token requires a direct player attack"));
    };
    if !declared_member(state, declaration, member, attacker, AttackRecipient::Player(defender)) {
        return Err(EventError::Invalid("declared attacker token differs from the original attack"));
    }
    let decl = event_kind(state, declaration).and_then(attack_declaration)
        .ok_or(EventError::Invalid("declared attacker token lost the declaration"))?;
    if decl.active == defender {
        return Err(EventError::Invalid("declared attacker cannot attack their own seat"));
    }
    Ok((declaration, decl.active, defender))
}

/// The attacking seat comes from the committed direct-player declaration.
/// At resolution another creature may still be attacking even if the first left.
pub(crate) fn attacking_opponent_for_token(
    state: &State, catalog: &Catalog, controller: SeatId, context: TriggerContext,
) -> Result<Option<SeatId>, EventError> {
    let TriggerContext::Attack { declaration, member, attacker, recipient: AttackRecipient::Player(defender) }
        = context else { return Err(EventError::Invalid("token creation requires a direct player attack")) };
    let decl = event_kind(state, declaration).and_then(attack_declaration)
        .ok_or(EventError::Invalid("attack declaration is missing"))?;
    if !declared_member(state, declaration, member, attacker, AttackRecipient::Player(defender))
        || decl.active == defender
    {
        return Err(EventError::Invalid("attack token has a different declaration"));
    }
    if decl.active == controller || !state.player(decl.active)?.in_game || !state.player(defender)?.in_game
        || state.active_player() != decl.active || combat::declaration_id(state) != Some(declaration)
    {
        return Ok(None);
    }
    for candidate in combat::current_attackers(state) {
        if combat::attack_recipient(state, candidate) == Some(AttackRecipient::Player(defender))
            && current_characteristics(state, catalog, candidate).map_err(EventError::Dependency)?
                .is_some_and(|facts| facts.has_type(CardType::Creature) && facts.controller == decl.active)
        {
            return Ok(Some(decl.active));
        }
    }
    Ok(None)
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

pub(crate) fn saddled_at_source_attack(
    state: &State, context: &TriggerContext, source: ObjectRef,
) -> Result<bool, EventError> {
    let TriggerContext::Attack { declaration, member, attacker, recipient } = *context
    else {
        return Err(EventError::Invalid("saddled result lacks a source attack occurrence"));
    };
    if source != attacker || !declared_member(state, declaration, member, attacker, recipient) {
        return Err(EventError::Invalid("saddled result differs from its declared attacker"));
    }
    event_kind(state, declaration).and_then(attack_declaration)
        .and_then(|decl| decl.members.get(member as usize)).map(|member| member.saddled)
        .ok_or(EventError::Invalid("saddled result lost the declared member"))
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

/// Resolve the live defending player for a `TriggerContext::BlockPair`
/// occurrence (e.g. Afflict / `creature.becomes_blocked`, CR 509.1h / 702.130).
/// Falls back to the saved departure attack relationship if the attacker left
/// the battlefield before the trigger resolved (CR 508.5 / LKI).
pub fn defending_player_for_block_pair_trigger(
    state: &State,
    context: &TriggerContext,
) -> Result<Option<SeatId>, EventError> {
    let TriggerContext::BlockPair { event, pair } = *context else {
        return Err(EventError::Invalid(
            "block-pair defending player lacks a BlockPair occurrence binding",
        ));
    };
    let Some(EventKind::Combat(CombatEvent::BlockingPairs { declaration, pairs })) =
        event_at(state, event).map(|row| &row.kind)
    else {
        return Err(EventError::Invalid(
            "block-pair defending player references a non-BlockingPairs event",
        ));
    };
    let Some(row) = pairs.get(pair as usize) else {
        return Err(EventError::Invalid(
            "block-pair defending player index is out of bounds",
        ));
    };
    let attacker = row.attacker;
    let recipient = if state
        .object(attacker)
        .is_ok_and(|card| card.zone == Zone::Battlefield)
    {
        combat::attack_recipient_for_declaration(state, *declaration, attacker)
            .map_err(facts_error)?
    } else {
        state
            .events
            .departures
            .attack(attacker, *declaration)
            .and_then(|entry| entry.recipient)
    };
    Ok(recipient
        .map(AttackRecipient::defending_player)
        .filter(|seat| state.player(*seat).is_ok_and(|player| player.in_game)))
}

pub(crate) fn paid_reflexive_creature_facts<'a>(
    state: &'a State, cause: EventId, payer: SeatId, source: ObjectRef, ability: &str,
) -> Option<&'a CharacteristicFacts> {
    let paid = event_at(state, cause)?;
    let EventKind::Scheduler(SchedulerEvent::ReflexiveCreatureSacrificed { actor, departure }) = paid.kind
        else { return None };
    if actor != payer || departure.0 >= cause.0 { return None; }
    let EventKind::ZoneChanged { from: Some(object), origin: Zone::Battlefield, .. } =
        event_at(state, departure)?.kind else { return None };
    let parent = event_at(state, paid.cause?)?;
    if !matches!(&parent.kind, EventKind::Scheduler(SchedulerEvent::StackAdded {
        controller, disclosure: Some(disclosure), ..
    }) if *controller == payer && disclosure.source == source && disclosure.program.ability.as_deref() == Some(ability))
        || object == source || parent.id.0 >= departure.0
    {
        return None;
    }
    let receipt = super::departure(state, object)?;
    if receipt.event != departure || receipt.before.controller != payer
        || !matches!(&receipt.cause, super::DepartureCause::PaidCost {
            payer: actor, ability: paid_ability, cost_slot: crate::game::artifacts::cost::CostSlotId(0),
            operation: super::PaidDepartureKind::Sacrifice,
        } if *actor == payer && paid_ability == ability)
    {
        return None;
    }
    receipt.effective().filter(|facts| facts.reference == object && facts.has_type(CardType::Creature))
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
    if super::initiative::is_program(catalog, &trigger.card, Some(&trigger.ability)) {
        return super::initiative::validate_trigger(state, catalog, trigger);
    }
    if crate::game::scheduler::cascade::is_trigger(trigger) {
        return crate::game::scheduler::cascade::validate_trigger(state, catalog, trigger);
    }
    if super::player_speed::is_inherent_trigger(trigger) {
        return super::player_speed::validate_trigger(state, catalog, trigger);
    }
    if matches!(trigger.context, TriggerContext::Cipher { .. }) {
        return crate::game::effects::cipher::validate_trigger(state, catalog, trigger);
    }
    if matches!(trigger.context, TriggerContext::Ward { .. }) {
        return if catalog.schema_version() >= 6 && ward_receipt(state, trigger).is_some() {
            Ok(())
        } else {
            Err(EventError::Invalid("ward trigger lacks its exact targeting occurrence"))
        };
    }
    if trigger.source_damage.is_some_and(|source| {
        source.object != trigger.source || source.controller != trigger.controller
    }) {
        return Err(EventError::Invalid("trigger source receipt diverged"));
    }
    if let Some(EventKind::DungeonEntered { owner, visit, source, .. }) =
        event_kind(state, trigger.cause)
    {
        let Some((card, ability)) = catalog.dungeon_room(visit.room) else {
            return Err(EventError::Invalid("missing dungeon room program"));
        };
        if trigger.controller != *owner
            || trigger.source != Some(*source)
            || trigger.card != card.id
            || trigger.ability != ability.id
            || !trigger.context.is_none()
            || trigger.source_damage.is_some()
            || trigger.granted
            || !trigger.reflexive_body.is_empty()
            || trigger.reflexive_paid_x.is_some()
            || !trigger.discovery.is_some_and(|id| matches!(
                super::event_at(state, id),
                Some(Event { cause: Some(cause), kind: EventKind::TriggerDiscovered { occurrence }, .. })
                    if *cause == trigger.cause && occurrence == trigger
            ))
        {
            return Err(EventError::Invalid("room trigger differs from its committed entry"));
        }
        return Ok(());
    }
    if trigger.granted {
        if trigger.reflexive_body.is_empty() {
            return Err(EventError::Invalid("granted trigger lacks embedded body"));
        }
        if trigger.source.is_none() || event_kind(state, trigger.cause).is_none() {
            return Err(EventError::Invalid("granted trigger lacks source or cause"));
        }
        if (!trigger.context.is_none() || trigger.discovery.is_some())
            && !trigger.discovery.is_some_and(|id| {
                matches!(
                    super::event_at(state, id),
                    Some(Event { cause: Some(parent), kind: EventKind::TriggerDiscovered { occurrence }, .. })
                        if *parent == trigger.cause && occurrence == trigger
                )
            })
        {
            return Err(EventError::Invalid(
                "trigger discovery receipt does not match this stack occurrence",
            ));
        }
        return Ok(());
    }
    let definition = catalog
        .card(&trigger.card)
        .ok_or(EventError::Invalid("trigger definition is absent"))?;
    let ability = definition
        .all_face_abilities()
        .find(|ability| ability.id == trigger.ability)
        .or_else(|| catalog.reanimation_companion(&trigger.card, &trigger.ability))
        .ok_or(EventError::Invalid(
            "trigger ability does not belong to that card",
        ))?;
    if !trigger.reflexive_body.is_empty()
        && let [source_effect] = ability.instructions.as_slice()
        && let Some(reflexive) = source_effect.paid_creature_power_reflexive()
    {
        if trigger.reflexive_body == [reflexive.clone()] && trigger.discovery.is_none()
            && trigger.reflexive_paid_x.is_none() && trigger.context.is_none()
            && trigger.source.is_some_and(|source| paid_reflexive_creature_facts(
                state, trigger.cause, trigger.controller, source, &trigger.ability,
            ).is_some())
        {
            return Ok(());
        }
        return Err(EventError::Invalid("damage reflexive trigger lost its exact creature sacrifice"));
    }
    if !trigger.reflexive_body.is_empty()
        && let [source_effect] = ability.instructions.as_slice()
        && let Some(crate::game::artifacts::Operation::ReflexiveTrigger { body, .. }) =
            source_effect.source_sacrifice_search()
        && (trigger.reflexive_body != body || trigger.discovery.is_some()
            || trigger.reflexive_paid_x.is_some() || !trigger.context.is_none()
            || !trigger.source.is_some_and(|source|
                is_source_sacrifice_event(state, trigger.cause, source, trigger.controller)))
    {
        return Err(EventError::Invalid("land-search reflexive trigger lost its source sacrifice receipt"));
    }
    if !trigger.reflexive_body.is_empty()
        && let [crate::game::artifacts::Operation::OptionalControlled { optional }] =
            ability.instructions.as_slice()
        && let [crate::game::artifacts::Operation::ExileDeathForReflexive { result }] =
            optional.body.as_slice()
    {
        let valid = trigger.reflexive_body == [result.trigger()]
            && trigger.reflexive_paid_x.is_none() && trigger.context.is_none()
            && trigger.discovery.is_none()
            && trigger.source.and_then(|source| super::departure(state, source)).is_some_and(|death| {
                death.left_battlefield_to_graveyard()
                    && trigger.cause.0 > death.event.0
                    && matches!(event_kind(state, trigger.cause),
                        Some(EventKind::ZoneChanged {
                            from: Some(grave), origin: Zone::Graveyard,
                            destination: Zone::Exile, ..
                        }) if *grave == death.arrival)
            });
        if !valid {
            return Err(EventError::Invalid("reflexive trigger lost its exact death and exile"));
        }
    }
    let cause = trigger.cause;
    if !trigger.context.is_none() && !trigger.discovery.is_some_and(|id| {
        matches!(super::event_at(state, id),
            Some(Event { cause: Some(parent), kind: EventKind::TriggerDiscovered { occurrence }, .. })
                if *parent == cause && occurrence == trigger)
    }) {
        return Err(EventError::Invalid("trigger discovery receipt does not match this stack occurrence"));
    }
    if crate::game::scheduler::miracle::is_permission(ability) {
        return crate::game::scheduler::miracle::validate_trigger(state, catalog, trigger);
    }
    if crate::game::scheduler::suspend::is_permission(ability) {
        return crate::game::scheduler::suspend::validate_trigger(state, catalog, trigger);
    }
    let AbilityKind::Triggered { event } = &ability.kind else {
        return Err(EventError::Invalid(
            "receipt does not identify a triggered ability",
        ));
    };
    if matches!(event, TriggerEvent::DungeonRoom { .. } | TriggerEvent::Initiative { .. }) {
        return Err(EventError::Invalid("room trigger requires its entry event"));
    }
    let bound = if let TriggerEvent::FirstDrawRevealed { basic_land } = event {
        super::first_draw_reveal::validates(state, catalog, trigger, *basic_land)
    } else if let TriggerEvent::SelfRoomUnlocked { door } = event {
        trigger.context.is_none() && catalog.schema_version() == 6
            && trigger.discovery.is_some_and(|id| matches!(
                super::event_at(state, id),
                Some(Event { cause: Some(parent), kind: EventKind::TriggerDiscovered { occurrence }, .. })
                    if *parent == cause && occurrence == trigger
            ))
            && matches!(event_kind_at(state, cause), Some(EventKind::RoomUnlocked {
                permanent, controller, door: actual, unlocked_mask,
            }) if trigger.source == Some(*permanent) && trigger.controller == *controller
                && *unlocked_mask <= 3 && *unlocked_mask & actual.bit() != 0
                && door.map_or(*unlocked_mask == 3, |door| door == *actual)
                && definition.printed_room_faces().is_some()
                && (definition.abilities.iter().any(|item| item.id == ability.id)
                    && *unlocked_mask & crate::game::state::RoomDoor::Left.bit() != 0
                    || definition.secondary_face.as_ref().is_some_and(|face|
                        face.abilities.iter().any(|item| item.id == ability.id))
                    && *unlocked_mask & crate::game::state::RoomDoor::Right.bit() != 0))
    } else if super::is_trample_damage_cohort(event) {
        match trigger.context {
            TriggerContext::CombatHits { event, recipient }
                if event == cause && catalog.schema_version() >= 6 && trigger.source.is_some() =>
            {
                super::controlled_trample_damage_total(state, event, trigger.controller, recipient)? > 0
                    && !super::journal(state).iter().any(|row| {
                        matches!(&row.kind, EventKind::TriggerDiscovered { occurrence }
                            if occurrence.id.0 < trigger.id.0 && occurrence.cause == cause
                                && occurrence.context == trigger.context
                                && occurrence.source == trigger.source
                                && occurrence.controller == trigger.controller
                                && occurrence.ability == trigger.ability)
                    })
            }
            _ => false,
        }
    } else if let TriggerContext::Delayed { event } = trigger.context {
        super::triggers::valid_delayed_binding(state, trigger, event)
    } else if trigger.context.is_none() {
        if trigger.discovery.is_none() {
            (event == &TriggerEvent::SelfEnteredBattlefield
                || event.subscriptions().iter().any(|sub| matches!(sub.timing, super::Timing::StateCondition { .. }))
                || !trigger.reflexive_body.is_empty())
                && event_kind(state, cause).is_some()
        } else if !trigger.discovery.is_some_and(|id| {
            matches!(
                super::event_at(state, id),
                Some(Event { cause: Some(parent), kind: EventKind::TriggerDiscovered { occurrence }, .. })
                    if *parent == cause && occurrence == trigger
            )
        }) {
            return Err(EventError::Invalid(
                "trigger discovery receipt does not match this stack occurrence",
            ));
        } else if let Some(source) = trigger.source {
            let mut bound = false;
            for subscription in event.subscriptions() {
                if subscription.timing == super::Timing::FirstInvestigation {
                    bound |= bound_timing_subscription(state, catalog, trigger, subscription, source)?;
                }
                if let Some(EventKind::AttackerBecameBlocked { attacker, controller, attached }) =
                    event_kind(state, cause)
                {
                    bound |= catalog.schema_version() >= 6
                        && subscription.source == super::SourceRoster::Battlefield
                        && observes_effect_block(&subscription.timing, source, trigger.controller,
                            *attacker, *controller, attached);
                }
                if let Some(EventKind::PermanentTransformed { after, to_face, .. }) = event_kind(state, cause) {
                    let face = observed_transform_face_programs(definition, *to_face, after)
                        .filter(|(_, programs)| programs.iter().any(|program| program.id == ability.id))
                        .map(|(name, _)| name);
                    bound |= catalog.schema_version() >= 6
                        && observes_transformation(subscription, source, trigger.controller, after, face);
                }
                bound |= catalog.schema_version() >= 6
                    && subscription.timing == super::Timing::DungeonCompleted
                    && matches!(event_kind(state, cause),
                        Some(EventKind::DungeonCompleted { owner, .. }) if *owner == trigger.controller);
                bound |= super::committed_tokens::observes(
                    state, catalog, cause, subscription, source, trigger.controller,
                );
                bound |= spell_targets::matches_receipt(state, catalog, trigger, subscription, source);
                bound |= bound_crime_subscription(state, catalog, trigger, subscription, source);
                bound |= bound_cycled_subscription(state, catalog, trigger, subscription, source)?;
                bound |= bound_self_exploited_subscription(
                    state,
                    catalog,
                    trigger,
                    subscription,
                    source,
                )?;
                bound |= bound_self_became_monstrous_subscription(
                    state,
                    catalog,
                    trigger,
                    subscription,
                    source,
                )?;
                bound |= matches!(&subscription.timing, super::Timing::SelfEnlisted { reflexive }
                    if bound_enlist_donor(state, catalog, cause, source, trigger.controller,
                        &trigger.card, &trigger.ability, *reflexive).is_some());
                bound |= bound_self_exerted_subscription(
                    state,
                    catalog,
                    trigger,
                    subscription,
                    source,
                )?;
                bound |= bound_land_played_subscription(
                    state,
                    catalog,
                    trigger,
                    subscription,
                    source,
                )?;
            }
            bound
        } else {
            false
        }
    } else if event == &TriggerEvent::HauntedPermanentDied {
        catalog.schema_version() >= 6 && super::haunt::validates(state, trigger)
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
            TriggerContext::Mutated { .. } => {
                validate_mutated_legacy(state, catalog, trigger, event)?
            }
            TriggerContext::ClassLevelChanged { .. } => {
                validate_class_level_changed_legacy(state, catalog, trigger, event)?
            }
            TriggerContext::Discard { .. } => {
                validate_card_discarded_legacy(state, catalog, trigger, event)?
            }
            TriggerContext::Damage { event: bound }
                if matches!(event, TriggerEvent::DamageDealtFiltered { .. }) =>
            {
                let TriggerEvent::DamageDealtFiltered { filter, batch, .. } = event else {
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
                        )? && (!*batch
                            || !damage_batch_already_discovered(
                                state,
                                cause,
                                source,
                                trigger.controller,
                                ability,
                                Some(trigger.id),
                            ))
                    }
                    _ => false,
                }
            }
            TriggerContext::Cast { spell, caster }
                if matches!(event, TriggerEvent::ControllerCastTargetingPermanent) =>
            {
                catalog.schema_version() == 6 && trigger.controller == caster
                    && cast_targeted_a_permanent(state, cause, spell, caster)
            }
            TriggerContext::Cast { spell, caster } if matches!(event, TriggerEvent::SelfKickedSpellCast) => {
                catalog.schema_version() == 6 && trigger.source == Some(spell) && trigger.controller == caster
                    && self_kicked_spell_cast(state, cause, spell, caster)
            }
            TriggerContext::Cast { spell, caster }
                if matches!(event, TriggerEvent::SelfSpellCastAfterPriorCast) =>
            {
                trigger.source == Some(spell) && trigger.controller == caster
                    && catalog.schema_version() == 6 && self_cast_after_prior_cast(state, cause, spell, caster)
            }
            TriggerContext::Cast {
                spell,
                caster: bound_caster,
            } if matches!(event, TriggerEvent::SpellCastObserved { .. }) => {
                let TriggerEvent::SpellCastObserved {
                    caster,
                    targets_source,
                    spell_number,
                    spell_number_min,
                    off_turn,
                    caster_not_active_player,
                    caster_is_active_player,
                    own_turn,
                } = event
                else {
                    unreachable!();
                };
                match trigger.source {
                    Some(source) if catalog.schema_version() >= 6 => {
                        matches!(
                            event_kind_at(state, cause),
                            Some(EventKind::SpellCast {
                                source: actual_spell,
                                seat: actual_caster,
                                facts: Some(facts),
                                ..
                            }) if *actual_spell == spell
                                && *actual_caster == bound_caster
                                && facts.reference == spell
                                && facts.controller == bound_caster
                        ) && matches_spell_cast_observed(
                            state,
                            cause,
                            *caster,
                            *targets_source,
                            *spell_number,
                            *spell_number_min,
                            *off_turn,
                            *caster_not_active_player,
                            *caster_is_active_player,
                            *own_turn,
                            source,
                            trigger.controller,
                        )
                    }
                    _ => false,
                }
            }
            TriggerContext::SubscribedZone {
                subject,
                event: bound,
            } if matches!(event, TriggerEvent::DiesObserverFiltered { .. }) => {
                let TriggerEvent::DiesObserverFiltered {
                    source: roster,
                    filter,
                    ..
                } = event
                else {
                    unreachable!();
                };
                match trigger.source {
                    Some(source) if bound == cause && catalog.schema_version() >= 6 => {
                        validate_dies_observer_filtered(
                            state,
                            source,
                            trigger.controller,
                            roster.zone(),
                            bound,
                            subject,
                            filter,
                        )
                    }
                    _ => false,
                }
            }
            _ => match trigger.source {
                Some(source) => bound_occurrence(state, catalog, cause, trigger.context)?
                    .is_some_and(|occurrence| {
                        occurrence.matches(state, catalog, event, source, trigger.controller)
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

fn validate_dies_observer_filtered(
    state: &State,
    observer_source: ObjectRef,
    observer_controller: SeatId,
    observer_zone: Zone,
    event: EventId,
    subject: ObjectRef,
    filter: &crate::game::events::death_observers::DiesObserverFilter,
) -> bool {
    let Some(EventKind::ZoneChanged {
        from: Some(prior),
        origin: Zone::Battlefield,
        destination: Zone::Graveyard,
        ..
    }) = event_kind_at(state, event)
    else {
        return false;
    };
    if *prior != subject {
        return false;
    }
    let Some(receipt) = super::departures::departure(state, *prior) else {
        return false;
    };
    if receipt.event != event {
        return false;
    }
    let Some(observer_owner) = state
        .object(observer_source)
        .ok()
        .map(|card| card.owner)
        .or_else(|| super::departures::departure(state, observer_source).map(|r| r.before.owner))
        .or_else(|| state.retained_object_owner(observer_source.id))
    else {
        return false;
    };
    let observer = Observer {
        source: observer_source,
        owner: observer_owner,
        controller: observer_controller,
        zone: observer_zone,
    };
    crate::game::events::death_observers::matches_dies_observer_with_chosen_type(
        receipt,
        observer,
        filter,
        receipt.counters_before(),
        state.chosen_creature_type(observer_source),
    ) && filter.matches_damage_history(&state.damage_pairs_this_turn, observer.source, *prior)
}

#[allow(clippy::too_many_arguments)]
fn self_cast_after_prior_cast(
    state: &State, event: EventId, spell: ObjectRef, caster: SeatId,
) -> bool {
    let Some(time) = super::event_time(state, event) else { return false };
    time.turn_sequence != 0 && matches!(event_kind_at(state, event),
        Some(EventKind::SpellCast { source, seat, .. }) if *source == spell && *seat == caster)
        && super::journal(state).iter().rev().filter(|row| row.id < event).any(|row|
            matches!(row.kind, EventKind::SpellCast { seat, .. } if seat == caster)
                && super::event_time(state, row.id).is_some_and(|prior| prior.turn_sequence == time.turn_sequence))
}

fn matches_spell_cast_observed(
    state: &State,
    event: EventId,
    caster: crate::game::artifacts::trigger::PlayerRelation,
    targets_source: bool,
    spell_number: Option<u32>,
    spell_number_min: Option<u32>,
    off_turn: bool,
    caster_not_active_player: bool,
    caster_is_active_player: bool,
    own_turn: bool,
    trigger_source: ObjectRef,
    trigger_controller: SeatId,
) -> bool {
    let Some(EventKind::SpellCast { seat, targets, .. }) = event_kind_at(state, event) else {
        return false;
    };
    if !caster.matches(trigger_controller, *seat) {
        return false;
    }
    if caster_is_active_player && event_active_player(state, event) != Some(*seat) {
        return false;
    }
    if off_turn || own_turn || caster_not_active_player {
        let active = super::event_time(state, event)
            .and_then(|ts| ts.active_player)
            .unwrap_or_else(|| active_player(state));
        if off_turn && active == trigger_controller {
            return false;
        }
        if own_turn && active != trigger_controller {
            return false;
        }
        if caster_not_active_player && active == *seat {
            return false;
        }
    }
    if targets_source
        && !targets.contains(&crate::game::wire::Target::Object {
            object: trigger_source,
        })
    {
        return false;
    }
    if spell_number.is_some() || spell_number_min.is_some() {
        if spell_number == Some(0) || spell_number_min == Some(0) {
            return false;
        }
        let count = if let Some(target_time) = super::event_time(state, event) {
            let turn_sequence = target_time.turn_sequence;
            super::journal(state)
                .iter()
                .take_while(|row| row.id <= event)
                .filter(|row| {
                    matches!(
                        row.kind,
                        EventKind::SpellCast { seat: cast_seat, .. } if cast_seat == *seat
                    ) && super::event_time(state, row.id)
                        .is_some_and(|ts| ts.turn_sequence == turn_sequence)
                })
                .count()
        } else {
            let mut turn_count = 0usize;
            for row in super::journal(state).iter().take_while(|row| row.id <= event) {
                if matches!(
                    row.kind,
                    EventKind::Scheduler(SchedulerEvent::TurnBegan { .. })
                ) {
                    turn_count = 0;
                } else if matches!(
                    row.kind,
                    EventKind::SpellCast { seat: cast_seat, .. } if cast_seat == *seat
                ) {
                    turn_count = turn_count.saturating_add(1);
                }
            }
            turn_count
        };
        let Ok(spell_count) = u32::try_from(count) else {
            return false;
        };
        if let Some(expected) = spell_number
            && spell_count != expected
        {
            return false;
        }
        if let Some(min) = spell_number_min
            && spell_count < min
        {
            return false;
        }
    }
    true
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
        actor,
        ..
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
        actor: *actor,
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
    let counter_range = counter_removed_range(state, bound, subject, counter, *amount);
    Ok(Occurrence::CounterRemoved {
        subject: &facts,
        counter,
        amount: *amount,
        counter_range,
    }
    .matches_legacy(event, source, trigger.controller))
}

fn matches_damage_predicate(
    state: &State,
    catalog: &Catalog,
    facts: &CharacteristicFacts,
    predicate: &crate::game::artifacts::ObjectPredicate,
    relative: MatchContext,
) -> bool {
    let owned;
    let effective = if predicate.zones.is_empty() {
        let mut with_zone = predicate.clone();
        with_zone.zones.push(Zone::Battlefield);
        owned = with_zone;
        &owned
    } else {
        predicate
    };
    if let Some(card) = state
        .card(facts.reference.id)
        .filter(|card| card.reference() == facts.reference)
    {
        crate::game::layers::matches_with_state(state, catalog, card, facts, effective, relative)
    } else if effective.state_predicate.is_some() {
        false
    } else {
        matches(facts, effective, relative)
    }
}

fn any_damage_recipient_permanent_matches(
    state: &State,
    catalog: &Catalog,
    recipient: &crate::game::artifacts::DamageRecipientFilter,
    facts: &CharacteristicFacts,
    relative: MatchContext,
) -> bool {
    match recipient {
        crate::game::artifacts::DamageRecipientFilter::Permanent { predicate } => {
            matches_damage_predicate(state, catalog, facts, predicate, relative)
        }
        crate::game::artifacts::DamageRecipientFilter::AnyOf { filters } => filters
            .iter()
            .any(|inner| any_damage_recipient_permanent_matches(state, catalog, inner, facts, relative)),
        _ => false,
    }
}

fn damage_source_is_opponent_by_zone(
    state: &State,
    catalog: &Catalog,
    damage_source: DamageSource,
    trigger_controller: SeatId,
) -> Result<bool, EventError> {
    let Some(dmg_src) = damage_source.object else {
        return Ok(false);
    };
    let live_card = state
        .card(dmg_src.id)
        .filter(|card| card.reference() == dmg_src);
    let (zone, owner) = if let Some(card) = live_card {
        (card.zone, Some(card.owner))
    } else if let Some(receipt) = super::departure(state, dmg_src) {
        (receipt.before.origin, Some(receipt.before.owner))
    } else if let Some(facts) = current_or_departed_facts(state, catalog, dmg_src)? {
        (facts.zone, state.card(dmg_src.id).map(|card| card.owner))
    } else {
        return Ok(false);
    };
    Ok(match zone {
        Zone::Battlefield | Zone::Stack => damage_source.controller != trigger_controller,
        Zone::Graveyard | Zone::Exile | Zone::Command | Zone::Hand | Zone::Library => {
            owner.is_some_and(|seat| seat != trigger_controller)
        }
        Zone::Outside => false,
    })
}

fn has_damage_recipient_permanent_predicate(
    recipient: &crate::game::artifacts::DamageRecipientFilter,
) -> bool {
    match recipient {
        crate::game::artifacts::DamageRecipientFilter::Permanent { .. } => true,
        crate::game::artifacts::DamageRecipientFilter::AnyOf { filters } => {
            filters.iter().any(has_damage_recipient_permanent_predicate)
        }
        _ => false,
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
        combat_source,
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
    let sealed_dealer_attachment = *filter == crate::game::artifacts::DamageDealtFilter::attached_creature_hits_opponent();
    let damage_source_attached_to_trigger_source = source.object.is_some_and(|dmg_src| {
        if sealed_dealer_attachment {
            return super::damage_dealer_attachment_observed(state, event, dmg_src, trigger_source);
        }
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
    let damage_source_matches_predicate = match (
        &filter.source_predicate, filter.combat_dealer_characteristics(),
    ) {
        _ if sealed_dealer_attachment => source.protection_creature == Some(true),
        (None, _) => true,
        (_, Some((creature, subtype))) => {
            source.object.is_some() && combat_source.as_ref().is_some_and(|facts| {
                (!creature || facts.creature)
                    && subtype.is_none_or(|expected| {
                        (facts.creature && facts.all_creature_types)
                            || facts.subtypes.iter().any(|subtype| subtype.eq_ignore_ascii_case(expected))
                    })
            })
        }
        (Some(predicate), None) => match source.object {
            None => false,
            Some(dmg_src) => current_or_departed_facts(state, catalog, dmg_src)?.is_some_and(
                |facts| matches_damage_predicate(state, catalog, &facts, predicate, relative),
            ),
        },
    };
    let damage_source_is_opponent_by_zone =
        if filter.source_relation == crate::game::artifacts::DamageSourceRelation::OpponentByZone {
            damage_source_is_opponent_by_zone(state, catalog, *source, trigger_controller)?
        } else {
            false
        };
    let damage_source_power_above_base = if filter.source_power_above_base.is_some() {
        match source.object {
            None => false,
            Some(dmg_src) => {
                let current = current_or_departed_facts(state, catalog, dmg_src)?
                    .and_then(|facts| facts.power);
                let base = crate::game::layers::base_power(state, catalog, dmg_src)
                    .map_err(facts_error)?;
                matches!((current, base), (Some(cur), Some(b)) if cur > b)
            }
        }
    } else {
        false
    };
    let (target_is_player, target_seat, target_is_creature, target_matches_predicate) =
        match *target {
            DamageTarget::Player(seat) => (true, Some(seat), false, false),
            DamageTarget::Object(target_ref) => {
                let (is_creature, _, _) = damage_target_types(state, catalog, *target)?;
                let receipt_matches = filter.recipient.includes_attached_creature()
                    && matches!(super::events_after(state, event).first(),
                        Some(Event {
                            cause: Some(cause),
                            kind: EventKind::DamageRecipientAttachments { creature, providers },
                            ..
                        }) if *cause == event && *creature == target_ref && providers.contains(&trigger_source));
                let soulbond = filter.recipient == crate::game::artifacts::DamageRecipientFilter::SourceOrSoulbondPartner
                    && (target_ref == trigger_source || super::events_after(state, event).iter().any(|row| {
                        row.cause == Some(event) && matches!(row.kind, EventKind::DamageRecipientSoulbond { recipient, partner }
                            if recipient == target_ref && partner == trigger_source)
                    }));
                let matches_pred = if receipt_matches || soulbond {
                    true
                } else if has_damage_recipient_permanent_predicate(&filter.recipient) {
                    current_or_departed_facts(state, catalog, target_ref)?.is_some_and(|facts| {
                        any_damage_recipient_permanent_matches(
                            state,
                            catalog,
                            &filter.recipient,
                            &facts,
                            relative,
                        )
                    })
                } else {
                    false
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
        damage_source_is_opponent_by_zone,
        damage_source_is_commander:source.keywords.commander.is_some(),
        damage_source_power_above_base,
        target_is_player,
        target_seat,
        target_is_creature,
        target_matches_predicate,
        is_combat: *combat,
        amount: *dealt,
    };
    Ok(filter.matches(&ctx))
}

/// Returns true if an earlier `EventKind::Damage` event sharing the same
/// causal batch parent already discovered a trigger for this exact observer
/// `(source, controller, ability)`.
fn damage_batch_already_discovered(
    state: &State,
    event: EventId,
    trigger_source: ObjectRef,
    trigger_controller: SeatId,
    ability: &AbilityDefinition,
    exclude_trigger_id: Option<TriggerId>,
) -> bool {
    use crate::game::artifacts::{TargetRequirement, object_predicate::ControllerSeatBinding};

    let Some(damage) = super::event_at(state, event) else { return false };
    let Some(batch_cause) = damage.cause else { return false };
    // An authored "that player controls" target binds a separate trigger to
    // each hit player. Other batch observers still coalesce the entire event.
    let binds_hit_player = ability.targets.iter()
        .chain(ability.target_groups.iter().map(|group| &group.requirement))
        .any(|requirement| matches!(requirement,
            TargetRequirement::Object { predicate }
                if predicate.controller_seat == Some(ControllerSeatBinding::TargetPlayer)));
    let player = match &damage.kind {
        EventKind::Damage { target: DamageTarget::Player(seat), combat: true, .. }
            if binds_hit_player => Some(*seat),
        _ => None,
    };
    for row in super::journal(state).iter().rev() {
        if row.id.0 < batch_cause.0 {
            break;
        }
        let EventKind::TriggerDiscovered { occurrence } = &row.kind else {
            continue;
        };
        if occurrence.source != Some(trigger_source)
            || occurrence.controller != trigger_controller
            || occurrence.ability != ability.id
            || occurrence.cause == event
        {
            continue;
        }
        if exclude_trigger_id.is_some_and(|tid| occurrence.id.0 >= tid.0) {
            continue;
        }
        if matches!(
            super::event_at(state, occurrence.cause),
            Some(Event {
                cause: Some(other_cause),
                kind: EventKind::Damage { dealt, target, .. },
                ..
            }) if *other_cause == batch_cause && *dealt > 0
                && player.is_none_or(|seat| *target == DamageTarget::Player(seat))
        ) {
            return true;
        }
    }
    false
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

fn validate_mutated_legacy(
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    event: &TriggerEvent,
) -> Result<bool, EventError> {
    let Some(source) = trigger.source else {
        return Ok(false);
    };
    let TriggerContext::Mutated {
        event: bound,
        permanent,
    } = trigger.context
    else {
        return Ok(false);
    };
    if bound != trigger.cause || catalog.schema_version() < 6 || permanent != source {
        return Ok(false);
    }
    if !matches!(event, TriggerEvent::SelfMutated) {
        return Ok(false);
    }
    if !matches!(
        event_kind_at(state, bound),
        Some(EventKind::Mutated {
            permanent: actual, ..
        }) if *actual == permanent
    ) {
        return Ok(false);
    }
    let Some(facts) = current_or_departed_facts(state, catalog, permanent)? else {
        return Ok(false);
    };
    Ok(Occurrence::Mutated(&facts).matches_legacy(event, source, trigger.controller))
}

fn validate_class_level_changed_legacy(
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    event: &TriggerEvent,
) -> Result<bool, EventError> {
    let Some(source) = trigger.source else {
        return Ok(false);
    };
    let TriggerContext::ClassLevelChanged {
        event: bound,
        permanent,
    } = trigger.context
    else {
        return Ok(false);
    };
    if bound != trigger.cause || catalog.schema_version() < 6 || permanent != source {
        return Ok(false);
    }
    let TriggerEvent::SelfClassLevelChanged { level } = *event else {
        return Ok(false);
    };
    if !matches!(level, 2 | 3) {
        return Ok(false);
    }
    let Some(EventKind::ClassLevelChanged {
        permanent: actual,
        controller,
        level: actual_level,
    }) = event_kind_at(state, bound)
    else {
        return Ok(false);
    };
    if *actual != permanent || *actual_level != level || *controller != trigger.controller {
        return Ok(false);
    }
    let Some(facts) = current_or_departed_facts(state, catalog, permanent)? else {
        return Ok(false);
    };
    Ok(Occurrence::ClassLevelChanged {
        facts: &facts,
        level: *actual_level,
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
        TriggerEvent::SelfDiscardedByOpponentEffect => {
            Ok(catalog.schema_version() >= 6
                && super::library_disclosure::discard_receipt(state, bound)
                    .is_some_and(|(owner, arrivals)| {
                        owner == trigger.controller && arrivals.contains(&source)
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
        TriggerEvent::SelfMutated | TriggerEvent::EncodedCombatDamage => Ok(false),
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
    let mut observations = std::collections::BTreeSet::new();
    let mut answers = std::collections::BTreeSet::new();
    for row in super::journal(state) {
        match &row.kind {
            EventKind::Scheduler(SchedulerEvent::WardObserved { .. }) => {
                let next = row.id.0.checked_add(1).and_then(|value| event_at(state, EventId(value)));
                let Some(Event { kind: EventKind::TriggerDiscovered { occurrence }, .. }) = next else {
                    return Err(EventError::Invalid("Ward observation lacks its queued discovery"));
                };
                if occurrence.cause != row.id || !observations.insert(occurrence.id) {
                    return Err(EventError::Invalid("Ward observation repeats or changes its trigger"));
                }
                validate_trigger_receipt(state, catalog, occurrence)?;
            }
            EventKind::Scheduler(SchedulerEvent::WardAnswered { ward, against, payer, .. }) => {
                if !answers.insert(*ward) || ward <= against || state.player(*payer).is_err()
                    || !row.cause.and_then(|cause| event_at(state, cause)).is_some_and(|parent| {
                        matches!(parent.kind, EventKind::Scheduler(SchedulerEvent::StackAdded { stack, .. })
                            if stack == *ward)
                    })
                {
                    return Err(EventError::Invalid("Ward answer lacks its unique resolving placement"));
                }
            }
            _ => {}
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::events::subscriptions::match_actual_step;
    use crate::game::artifacts::{CardType, ControllerRelation, ObjectPredicate, Operation};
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
    fn three_graveyard_branches_each_publish_only_their_actual_creature_movement() {
        use crate::game::artifacts::{ObjectPredicate, fixture_ability, fixture_catalog_v6};
        use crate::game::artifacts::quantity::AmountExpr;
        use crate::game::artifacts::recipient::{DamageBatch, RecipientRef};
        use crate::game::artifacts::trigger::PlayerRelation;
        use crate::game::events::{SubjectRelation, ZoneProposal, ZoneTiming, move_zone};

        let a = SeatId(0);
        let b = SeatId(1);
        let source = "00000000-0000-0000-0000-000000000140";
        let other = "00000000-0000-0000-0000-000000000141";
        let creature = |zone| ObjectPredicate {
            zones: vec![zone], types_any: vec![CardType::Creature], ..Default::default()
        };
        let mut observer = w8_base_card(source, "Grave Observer", vec![CardType::Creature],
            vec![], vec![], false, Some(2));
        observer.abilities.push(fixture_ability(format!("{source}:watch"),
            AbilityKind::Triggered { event: TriggerEvent::Subscriptions(vec![
                sub(Timing::LeaveGraveyard {
                    owner: PlayerRelation::Controller, predicate: creature(Zone::Graveyard),
                    active_player_only: false, destination: None,
                }),
                sub(Timing::Zone {
                    transition: ZoneTiming::Dies, subject: SubjectRelation::Other,
                    predicate: creature(Zone::Battlefield),
                    token: None, mana_value_at_most: None, equipped: None,
                }),
                sub(Timing::ZoneFiltered {
                    transition: ZoneTiming::EnterGraveyard, subject: SubjectRelation::Any,
                    predicate: creature(Zone::Graveyard),
                    token: None, mana_value_at_most: None, equipped: None,
                    from_zone: None, exclude_from_zone: Some(Zone::Battlefield),
                    to_zones: vec![], active_player_only: false,
                }),
            ]) }, vec![], vec![Operation::DamageBatch { batch: DamageBatch {
                recipients: vec![RecipientRef::Opponents], amount: AmountExpr::Fixed(1),
            }}],
        ));
        let member = w8_base_card(other, "Grave Member", vec![CardType::Creature],
            vec![], vec![], false, Some(2));
        let catalog = fixture_catalog_v6(vec![observer, member]).unwrap();
        let mut state = w8_state(&catalog, vec![
            (source,a,Zone::Battlefield), (other,a,Zone::Graveyard), (other,b,Zone::Graveyard),
            (other,b,Zone::Battlefield), (other,b,Zone::Hand),
        ]);

        let move_first = |state: &mut State, owner, origin, destination| {
            let object = state.card(state.objects_in(owner, origin)[0]).unwrap().reference();
            let proposal = ZoneProposal::for_object(state, object, destination, None).unwrap();
            move_zone(state, &catalog, proposal).unwrap().event
        };
        move_first(&mut state, b, Zone::Graveyard, Zone::Hand);
        assert!(!has_waiting_triggers(&state));
        let events = [
            move_first(&mut state, a, Zone::Graveyard, Zone::Exile),
            move_first(&mut state, b, Zone::Battlefield, Zone::Graveyard),
            move_first(&mut state, b, Zone::Hand, Zone::Graveyard),
        ];
        let receipts = state.events.triggers.waiting().collect::<Vec<_>>();
        assert_eq!(receipts.iter().map(|trigger| trigger.cause).collect::<Vec<_>>(), events);
        for trigger in receipts {
            validate_trigger_receipt(&state, &catalog, trigger).unwrap();
        }
    }

    #[test]
    fn graveyard_self_return_dredge_replays_only_the_departing_source() {
        use crate::game::artifacts::{fixture_ability, fixture_catalog_v6};
        use crate::game::artifacts::trigger::PlayerRelation;
        use crate::game::events::{DrawReplacementOutcome, ZoneProposal, commit_dredge_draw, move_zone};
        let (owner, opponent) = (SeatId(0), SeatId(1));
        let id = "63000000-0000-0000-0000-000000000230";
        let mut definition = w8_base_card(
            id, "Graveyard return observer", vec![CardType::Creature], vec![], vec![], false, Some(2),
        );
        let subscription = Subscription {
            source: SourceRoster::Graveyard,
            ..sub(Timing::LeaveGraveyard {
                owner: PlayerRelation::Controller,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    is_source: true,
                    ..ObjectPredicate::default()
                },
                active_player_only: false,
                destination: Some(Zone::Hand),
            })
        };
        subscription.validate().unwrap();
        let mut wrong = subscription.clone();
        if let Timing::LeaveGraveyard { predicate, .. } = &mut wrong.timing {
            predicate.is_source = false;
        }
        assert!(wrong.validate().is_err());
        definition.abilities.push(fixture_ability(
            format!("{id}:return"),
            AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) },
            vec![],
            vec![Operation::GainLife { amount: 2 }],
        ));
        let catalog = fixture_catalog_v6(vec![definition]).unwrap();
        let mut state = w8_state(&catalog, vec![
            (id, owner, Zone::Graveyard), (id, owner, Zone::Graveyard),
            (id, opponent, Zone::Graveyard), (id, owner, Zone::Library), (id, owner, Zone::Library),
        ]);
        crate::game::events::enable_event_time(&mut state).unwrap();
        let source = state.card(state.objects_in(owner, Zone::Graveyard)[0]).unwrap().reference();
        let exiled = state.card(state.objects_in(owner, Zone::Graveyard)[1]).unwrap().reference();
        let proposal = ZoneProposal::for_object(&state, exiled, Zone::Exile, None).unwrap();
        let wrong_destination = move_zone(&mut state, &catalog, proposal).unwrap();
        assert!(!has_waiting_triggers(&state));

        let DrawReplacementOutcome::Dredged { returned, .. } =
            commit_dredge_draw(&mut state, &catalog, owner, source, 2, None).unwrap()
        else {
            panic!("dredge must produce the committed return");
        };
        let waiting = state.events.triggers.waiting().collect::<Vec<_>>();
        assert_eq!(waiting.len(), 1);
        let trigger = waiting[0];
        assert_eq!(trigger.source, Some(source));
        assert_eq!(trigger.controller, owner);
        assert_eq!(trigger.cause, returned.event);
        assert!(crate::game::events::event_time(&state, returned.event).is_some());
        assert!(state.object(source).is_err());
        let saved = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        let restored = serde_json::from_slice::<crate::game::state::Snapshot>(&saved)
            .unwrap().restore(&catalog).unwrap();
        validate_waiting_trigger_receipts(&restored, &catalog).unwrap();

        let mut forged = trigger.clone();
        forged.source = Some(exiled);
        forged.cause = wrong_destination.event;
        assert!(validate_trigger_receipt(&restored, &catalog, &forged).is_err());
    }

    #[test]
    fn other_lands_count_includes_the_observer_and_rechecks_after_departure() {
        use crate::game::artifacts::{ControllerRelation, ObjectPredicate, fixture_ability, fixture_catalog_v6};
        use crate::game::events::{ZoneProposal, move_zone};

        let seat = SeatId(0);
        let id = "00000000-0000-0000-0000-000000000142";
        let other = "00000000-0000-0000-0000-000000000143";
        let mut land = w8_base_card(id, "Count observer", vec![CardType::Land],
            vec!["forest"], vec![], false, None);
        land.abilities.push(fixture_ability(format!("{id}:entry"), AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                intervening: Some(super::super::InterveningCondition::OtherEnteredLandSubtypeCount {
                    subtype: "forest".into(), minimum: 5,
                }),
                ..sub(Timing::Zone {
                    transition: super::super::ZoneTiming::Enter,
                    subject: super::super::SubjectRelation::Any,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                        types_all: vec![CardType::Land], subtypes_all: vec!["forest".into()],
                        ..ObjectPredicate::default()
                    },
                    token: None, mana_value_at_most: None, equipped: None,
                })
            }),
        }, vec![], vec![Operation::Draw { amount: 1 }]));
        let regular = w8_base_card(other, "Other Forest", vec![CardType::Land],
            vec!["forest"], vec![], false, None);
        let catalog = fixture_catalog_v6(vec![land, regular]).unwrap();
        let fixture = vec![
            (id, seat, Zone::Battlefield), (other, seat, Zone::Battlefield),
            (other, seat, Zone::Battlefield), (other, seat, Zone::Battlefield),
            (other, seat, Zone::Hand), (other, seat, Zone::Hand),
        ];
        let mut state = w8_state(&catalog, fixture);
        let first = state.card(state.objects_in(seat, Zone::Hand)[0]).unwrap().reference();
        let proposal = ZoneProposal::for_object(&state, first, Zone::Battlefield, Some(seat)).unwrap();
        move_zone(&mut state, &catalog, proposal).unwrap();
        assert!(!has_waiting_triggers(&state));

        let second = state.card(state.objects_in(seat, Zone::Hand)[0]).unwrap().reference();
        let proposal = ZoneProposal::for_object(&state, second, Zone::Battlefield, Some(seat)).unwrap();
        let entered = move_zone(&mut state, &catalog, proposal).unwrap();
        let trigger = state.events.triggers.waiting().next().unwrap().clone();
        assert_eq!(trigger.cause, entered.event);
        validate_trigger_receipt(&state, &catalog, &trigger).unwrap();

        let observes = |state: &State, object| super::super::entry_observers::other_entered_land_subtype_count(
            state, &catalog, seat, object, entered.event, "forest", 5,
        );
        assert!(observes(&state, entered.object).unwrap());
        assert!(observes(&state, first).is_err());
        let source = trigger.source.unwrap();
        let proposal = ZoneProposal::for_object(&state, source, Zone::Graveyard, None).unwrap();
        move_zone(&mut state, &catalog, proposal).unwrap();
        assert!(!observes(&state, entered.object).unwrap());
    }

    #[test]
    fn opposing_draw_exception_uses_the_first_draw_of_each_actual_draw_step() {
        use crate::game::artifacts::{fixture_ability, fixture_catalog_v6};
        use crate::game::events::{DrawMode, DrawProgress, ZoneProgress, commit_draw_one, prepare_draw_one};
        let a = SeatId(0);
        let b = SeatId(1);
        let id = "00000000-0000-0000-0000-000000000133";
        let mut source = w8_base_card(id, "Draw watcher", vec![CardType::Creature],
            vec![], vec![], false, Some(2));
        source.abilities.push(fixture_ability(format!("{id}:draw"), AbilityKind::Triggered {
            event: TriggerEvent::Subscription(sub(Timing::OpponentDrawExceptFirstDrawStep)),
        }, vec![], vec![Operation::Draw { amount: 1 }]));
        let catalog = fixture_catalog_v6(vec![source]).unwrap();
        let mut state = w8_state(&catalog, vec![(id,a,Zone::Battlefield), (id,b,Zone::Library),
            (id,b,Zone::Library), (id,b,Zone::Library), (id,b,Zone::Library), (id,a,Zone::Library)]);
        super::super::enable_event_time(&mut state).unwrap();
        begin_receipted_test_turn(&mut state, a);
        enter_receipted_test_step(&mut state, &catalog, Step::PrecombatMain);
        let draw = |state: &mut State, seat| {
            let DrawProgress::Zone(ZoneProgress::Complete(draft)) =
                prepare_draw_one(state, &catalog, seat, None).unwrap()
                else { panic!("draw needs a library card") };
            commit_draw_one(state, &catalog, seat, DrawMode::DuringPlay, Some(draft)).unwrap();
        };
        draw(&mut state, a);
        assert!(!has_waiting_triggers(&state));
        begin_receipted_test_turn(&mut state, b);
        enter_receipted_test_step(&mut state, &catalog, Step::Draw);
        draw(&mut state, b);
        assert!(!has_waiting_triggers(&state));
        draw(&mut state, b);
        assert_eq!(state.events.triggers.waiting().count(), 1);

        // An extra draw step has a different step occurrence on the same turn.
        enter_receipted_test_step(&mut state, &catalog, Step::Draw);
        draw(&mut state, b);
        assert_eq!(state.events.triggers.waiting().count(), 1);
        enter_receipted_test_step(&mut state, &catalog, Step::PrecombatMain);
        draw(&mut state, b);
        assert_eq!(state.events.triggers.waiting().count(), 2);
        let restored = state.snapshot(catalog.fingerprint()).restore(&catalog).unwrap();
        validate_waiting_trigger_receipts(&restored, &catalog).unwrap();
    }

    #[test]
    fn committed_token_creation_separates_members_batches_and_first_turn_proof() {
        use crate::game::artifacts::{fixture_ability, fixture_catalog_v6};
        use crate::game::events::publish_created_token_entries;
        let seat = SeatId(0);
        let id = "00000000-0000-0000-0000-000000000135";
        let mut card = w8_base_card(id, "Token observer", vec![CardType::Creature],
            vec![], vec![], false, Some(2));
        for (suffix, cardinality, creatures_only, first_this_turn) in [
            ("each", Cardinality::EachMember, false, false),
            ("creature", Cardinality::OneOrMore, true, false),
            ("first", Cardinality::OneOrMore, false, true),
        ] {
            card.abilities.push(fixture_ability(format!("{id}:{suffix}"),
                AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                    cardinality, ..sub(Timing::TokensCreated { creatures_only, first_this_turn })
                }) }, vec![], vec![Operation::Draw { amount: 1 }]));
        }
        let catalog = fixture_catalog_v6(vec![card]).unwrap();
        let mut state = w8_state(&catalog, vec![(id, seat, Zone::Battlefield)]);
        super::super::enable_event_time(&mut state).unwrap();
        crate::game::scheduler::initialize_fixture(&catalog, &mut state).unwrap();
        let source = state.battlefield().next().unwrap().reference();
        let first = state.create_synthetic_incubator_token(&catalog, seat, seat, source).unwrap();
        let second = state.create_synthetic_incubator_token(&catalog, seat, seat, source).unwrap();
        publish_created_token_entries(&mut state, &catalog, seat, &[first, second]).unwrap();
        let count = |state: &State, suffix: &str| state.events.triggers.waiting()
            .filter(|trigger| trigger.ability.ends_with(suffix)).count();
        assert_eq!(count(&state, ":each"), 2);
        assert_eq!(count(&state, ":first"), 1);
        assert_eq!(count(&state, ":creature"), 0);

        let token = state.create_synthetic_army_token(&catalog, seat, seat, source, "zombie".into()).unwrap();
        publish_created_token_entries(&mut state, &catalog, seat, &[token]).unwrap();
        assert_eq!(count(&state, ":each"), 3);
        assert_eq!(count(&state, ":first"), 1);
        assert_eq!(count(&state, ":creature"), 1);
        let found = state.events.triggers.waiting().find(|trigger| trigger.ability.ends_with(":creature")).unwrap();
        assert!(matches!(found.context, TriggerContext::SubscribedZone { subject, .. } if subject == token));
        let restored = state.snapshot(catalog.fingerprint()).restore(&catalog).unwrap();
        validate_waiting_trigger_receipts(&restored, &catalog).unwrap();
        let forged = Trigger { context: TriggerContext::SubscribedZone { subject: first, event: found.cause }, ..found.clone() };
        assert!(validate_trigger_receipt(&restored, &catalog, &forged).is_err());
    }

    #[test]
    fn transform_operation_publishes_exact_counter_recipient_and_rejects_old_incarnation() {
        use crate::game::artifacts::{CounterKind, fixture_ability, fixture_catalog_v6};
        use crate::game::artifacts::instruction::EventCounterBinding;
        use crate::game::scheduler::{ProgramRef, StackEntry, StackKind, StackObject};
        use crate::game::state::{FaceState, StackId};

        let seat = SeatId(0);
        let id = "00000000-0000-0000-0000-000000000146";
        let ability_id = format!("{id}:transformation");
        let mut card = w8_base_card(id, "Conversion Observer", vec![CardType::Creature],
            vec![], vec![], false, Some(2));
        card.abilities.push(fixture_ability(ability_id.clone(), AbilityKind::Triggered {
            event: TriggerEvent::Subscription(sub(Timing::Transformed {
                predicate: crate::game::artifacts::ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: crate::game::artifacts::ControllerRelation::ContextController,
                    subtypes_any: vec!["phyrexian".into()],
                    ..Default::default()
                },
            })),
        }, vec![], vec![Operation::AddEventObjectCounters {
            binding: EventCounterBinding::TransformedObject,
            kind: CounterKind::PlusOnePlusOne,
            count: 1,
        }]));
        let catalog = fixture_catalog_v6(vec![card]).unwrap();
        let mut state = w8_state(&catalog, vec![(id, seat, Zone::Battlefield)]);
        let observer = state.card(state.objects_in(seat, Zone::Battlefield)[0]).unwrap().reference();
        let token = state.create_synthetic_incubator_token(&catalog, seat, seat, observer).unwrap();
        let mut entry = StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            trigger_context: TriggerContext::None,
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
            object: StackObject {
                controller: seat,
                kind: StackKind::ActivatedAbility,
                source: Some(token),
                program: ProgramRef { card: id.into(), ability: None },
                targets: Vec::new(),
            },
            instruction: 0,
            targets_checked: true,
        };
        assert!(!has_waiting_triggers(&state));
        let before_placement = state.clone();
        assert!(crate::game::effects::designations::execute_transform_operation(
            &mut state, &catalog, &entry, None, None,
        ).is_err());
        assert_eq!(state, before_placement);
        emit(&mut state, EventKind::Scheduler(crate::game::scheduler::SchedulerEvent::StackAdded {
            stack: entry.id, controller: seat, disclosure: None,
        })).unwrap();
        crate::game::effects::designations::execute_transform_operation(
            &mut state, &catalog, &entry, None, None,
        ).unwrap();
        let trigger = state.events.triggers.waiting().next().unwrap().clone();
        assert_eq!(trigger.source, Some(observer));
        assert!(matches!(event_kind_at(&state, trigger.cause),
            Some(EventKind::PermanentTransformed { before, after, from_face: FaceState::Front,
                to_face: FaceState::Back }) if before.reference == token && after.reference == token
                && !before.has_type(CardType::Creature) && after.has_type(CardType::Creature)));
        validate_trigger_receipt(&state, &catalog, &trigger).unwrap();
        let already_transformed = state.clone();
        assert!(matches!(
            crate::game::effects::designations::execute_transform_operation(
                &mut state, &catalog, &entry, None, None,
            ).unwrap(),
            crate::game::effects::EffectProgress::Complete(crate::game::effects::InstructionOutcome::Skipped)
        ));
        assert_eq!(state, already_transformed);
        let mut forged = trigger.clone();
        forged.source = Some(token);
        assert!(validate_trigger_receipt(&state, &catalog, &forged).is_err());

        entry.object.kind = StackKind::TriggeredAbility;
        entry.object.source = Some(observer);
        entry.object.program.ability = Some(ability_id);
        entry.trigger_occurrence = Some(TriggerReceiptId {
            id: trigger.id, cause: trigger.cause, discovery: trigger.discovery,
        });
        let stale = state.clone();
        crate::game::effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
        assert_eq!(state.counter_count(token, super::super::counter_name(CounterKind::PlusOnePlusOne)), Ok(1));
        let mut stale = stale;
        stale.move_object(token, Zone::Exile, None).unwrap();
        assert!(matches!(
            crate::game::effects::resolve_next_instruction(&mut stale, &catalog, &entry).unwrap(),
            crate::game::effects::EffectProgress::Complete(crate::game::effects::InstructionOutcome::Skipped)
        ));
    }

    #[test]
    fn transform_observation_uses_new_characteristics_and_controller() {
        let mut after = facts(1, SeatId(0), Zone::Battlefield, vec![CardType::Creature]);
        let controlled_nonhuman = sub(Timing::Transformed {
            predicate: crate::game::artifacts::ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: crate::game::artifacts::ControllerRelation::ContextController,
                types_all: vec![CardType::Creature],
                subtypes_none: vec!["human".into()],
                ..Default::default()
            },
        });
        assert!(observes_transformation(&controlled_nonhuman, obj(5, 1), SeatId(0), &after, None));
        assert!(!observes_transformation(&controlled_nonhuman, obj(5, 1), SeatId(1), &after, None));
        after.subtypes.push("human".into());
        assert!(!observes_transformation(&controlled_nonhuman, obj(5, 1), SeatId(0), &after, None));
    }

    #[test]
    fn player_or_planeswalker_observer_excludes_a_protected_battle() {
        use crate::game::combat::{AttackedObject, AttackedPermanent, AttackedPermanentKind};
        let defender = SeatId(1);
        let filter = sub(Timing::Attack { subject: AttackSubject::DefendingPlayerOrPlaneswalker });
        let object = |kind| AttackRecipient::Object(AttackedObject {
            permanent: AttackedPermanent { object: obj(2, 1), kind },
            defending_player: defender,
        });
        for (recipient, expected) in [
            (AttackRecipient::Player(defender), true),
            (AttackRecipient::Player(SeatId(2)), false),
            (object(AttackedPermanentKind::Planeswalker), true),
            (object(AttackedPermanentKind::Battle), false),
        ] {
            let attack = DeclaredAttack {
                attached_attack_sources: Vec::new(),
                facts: facts(1, SeatId(0), Zone::Battlefield, vec![CardType::Creature]),
                recipient,
                commander: None,
                token: None,
                equipment: Vec::new(),
                had_counter: false,
                saddled: false,
            };
            let player = sub(Timing::Attack { subject: AttackSubject::DirectPlayerAttack {
                opponent_only: false, minimum_power: None, has_counter: false,
            }});
            let battle = sub(Timing::Attack { subject: AttackSubject::SourceAttackingBattle });
            assert_eq!(Occurrence::Attack(&attack, 0, 1).matches_subscription(&player, obj(9, 1), defender),
                recipient == AttackRecipient::Player(defender));
            assert_eq!(Occurrence::Attack(&attack, 0, 1).matches_subscription(&battle, attack.facts.reference, SeatId(0)),
                recipient == object(AttackedPermanentKind::Battle));
            assert!(!Occurrence::Attack(&attack, 0, 1).matches_subscription(&battle, obj(9, 1), defender));
            assert_eq!(Occurrence::Attack(&attack, 0, 1)
                .matches_subscription(&filter, obj(9, 1), defender), expected);
        }
    }

    #[test]
    fn sealed_zone_relations_require_positive_attachment_or_explicit_nonblocking_fact() {
        use crate::game::artifacts::{ManaColor, fixture_catalog_v6};
        use crate::game::events::{SubjectRelation, ZoneDetails, ZoneTiming};
        let id = "00000000-0000-0000-0000-000000000777";
        let def = w8_base_card(id, "Observation fixture", vec![CardType::Creature],
            vec![], vec![ManaColor::Green], false, Some(2));
        let catalog = fixture_catalog_v6(vec![def]).unwrap();
        let controller = SeatId(0);
        let mut state = w8_state(&catalog, vec![(id, controller, Zone::Battlefield)]);
        let prior = facts(1, controller, Zone::Battlefield, vec![CardType::Creature]);
        let observer = Observer {
            source: prior.reference, controller, owner: controller, zone: Zone::Battlefield,
        };
        for (enter, blocking, attached, expected) in [
            (true, None, true, true), (true, None, false, false),
            (false, Some(false), false, true), (false, Some(true), false, false),
            (false, None, false, false),
        ] {
            let arrived = facts(2, SeatId(1), Zone::Battlefield, vec![CardType::Creature]);
            let mut details = ZoneDetails::departure(None, (!enter).then(|| prior.clone()), false, None);
            details.blocking_before = blocking;
            if attached { details.controller_attachments.push(observer.source); }
            let event = emit(&mut state, EventKind::ZoneChanged {
                from: (!enter).then_some(prior.reference),
                origin: if enter { Zone::Hand } else { Zone::Battlefield },
                to: Some(if enter { arrived.reference } else { obj(1, 2) }),
                destination: if enter { Zone::Battlefield } else { Zone::Graveyard },
                entry: enter.then_some(arrived), details: Some(details),
            }).unwrap();
            let subscription = sub(Timing::Zone {
                transition: if enter { ZoneTiming::Enter } else { ZoneTiming::Dies },
                subject: if enter { SubjectRelation::ControlledByEnchantedPlayer } else { SubjectRelation::SourceNotBlocking },
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: if enter { vec![CardType::Creature] } else { vec![] },
                    ..Default::default()
                },
                token: None, mana_value_at_most: None, equipped: None,
            });
            let member = zone_member_at(&state, event).unwrap();
            let matched = match_zone_subscription_batch(&state, Some(&catalog),
                &subscription, observer, subscription.window(), &[event], &[member]).unwrap();
            assert_eq!(!matched.is_empty(), expected);
        }
    }

    #[test]
    fn attack_occurrence_supports_battalion_exalted_and_controlled() {
        let controller = SeatId(0);
        let attacker = DeclaredAttack {
            attached_attack_sources: Vec::new(),
            facts: facts(1, controller, Zone::Battlefield, vec![CardType::Creature]),
            recipient: AttackRecipient::Player(SeatId(1)),
            commander: None,
            token: None,
            equipment: Vec::new(),
            had_counter: false,
            saddled: false,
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
    fn self_combat_damage_player_or_battle_excludes_planeswalkers() {
        let controller = SeatId(0);
        let opponent = SeatId(1);
        let source = obj(1, 1);
        let subscription = sub(Timing::SelfCombatDamage {
            recipient: SelfCombatDamageRecipient::PlayerOrBattle,
            opponents_only: false,
        });
        let occurrence = |target, battle, planeswalker, combat| Occurrence::Damage {
            recipient: opponent,
            combat,
            target,
            damage_source: Some(source),
            target_is_creature: false,
            target_is_planeswalker: planeswalker,
            target_is_battle: battle,
            equipment: &[],
        };
        let object = DamageTarget::Object(obj(5, 1));
        assert!(occurrence(DamageTarget::Player(opponent), false, false, true)
            .matches_subscription(&subscription, source, controller));
        assert!(occurrence(object, true, false, true).matches_subscription(&subscription, source, controller));
        assert!(!occurrence(object, false, true, true).matches_subscription(&subscription, source, controller));
        assert!(!occurrence(object, true, false, false).matches_subscription(&subscription, source, controller));
        assert!(!occurrence(object, true, false, true).matches_subscription(&subscription, obj(2, 1), controller));
    }

    #[test]
    fn permanent_activation_checks_controller_and_sealed_types() {
        let mut sub = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::PermanentAbilityActivated {
                player: crate::game::artifacts::trigger::PlayerRelation::Opponent,
                types_any: vec![CardType::Creature, CardType::Land],
            },
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        };
        assert!(sub.requires_v6() && sub.validate().is_ok());
        assert!(matches_permanent_activation(&sub, SeatId(0), SeatId(1), &[CardType::Land]));
        assert!(!matches_permanent_activation(&sub, SeatId(0), SeatId(0), &[CardType::Creature]));
        assert!(!matches_permanent_activation(&sub, SeatId(0), SeatId(1), &[CardType::Artifact]));
        assert!(!matches_permanent_activation(&sub, SeatId(0), SeatId(1), &[]));
        sub.cardinality = Cardinality::OneOrMore;
        assert!(sub.validate().is_err());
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
            from_zone: None,
            exclude_from_zone: None,
            qualified_spell_cast_number: None,
            creature_target_controllers: false,
            kicked: false,
            matches_source_chosen_color: false,
            creature_target_controlled_by_source: false,
            increment_paid_mana_exceeds_source_size: false,
            zero_mana_spent: false,
            no_colored_mana_spent: false,
            paid_with_treasure_mana: false,
            own_turn: false,
            off_turn: false,
            phases: Vec::new(),
            matches_source_chosen_creature_type: false,
            has_adventure: false,
            min_mana_spent: None,
            qualified_spell_cast_number_ne: None,
            cast_mana_value_matches_source_counter: None,
            cast_mana_value_exceeds_source_controller_experience: false,
            opposing_noncreature_cast_below_source_power: false,
            cast_paid_mana_exceeds_source_power: false,
            source_attacking_at_controller_cast: false,
            controller_cast_creature_spell_power_min: None,
            has_x_cost: false,
            caster_x_cost_spell_number: None,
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
            attached_attack_sources: Vec::new(),
            facts: facts(1, controller, Zone::Battlefield, vec![CardType::Creature]),
            recipient: AttackRecipient::Player(opponent),
            commander: None,
            token: None,
            equipment: Vec::new(),
            had_counter: false,
            saddled: false,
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
                actor: None,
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
            per_counter: false,
            threshold: None,
            actor_controller: false,
        });
        assert!(
            Occurrence::CounterPlaced {
                subject: &kindred_world,
                counter: "lore",
                amount: 1,
                counter_range: Some((0, 1)),
                actor: None,
            }
            .matches_subscription(&lore_sub, obj(99, 1), controller)
        );
        assert!(
            Occurrence::CounterPlaced {
                subject: &battle,
                counter: "defense",
                amount: 4,
                counter_range: Some((0, 4)),
                actor: None,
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
                actor: None,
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

        let another_blocker = DeclaredBlockPair { blocker: obj(6, 1), ..row.clone() };
        let same_blocker = DeclaredBlockPair { attacker: obj(7, 1), ..row.clone() };
        for subject in [BlockSubject::Any, BlockSubject::Controlled] {
            assert_ne!(
                block_occurrence_member(subject, bystander, &row),
                block_occurrence_member(subject, bystander, &another_blocker),
            );
            assert_eq!(
                block_occurrence_member(subject, bystander, &row),
                block_occurrence_member(subject, bystander, &same_blocker),
            );
        }
        assert_eq!(
            block_occurrence_member(BlockSubject::SourceBecomesBlocked, attacker, &row),
            block_occurrence_member(BlockSubject::SourceBecomesBlocked, attacker, &another_blocker),
        );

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
        assert!(!matches_block_subject_row(
            BlockSubject::AttachedBlocker,
            aura,
            controller,
            Some(AttachmentTarget::Object(attacker)),
            &row,
        ));
        assert!(matches_block_subject_row(
            BlockSubject::AttachedBlocker,
            aura,
            controller,
            Some(AttachmentTarget::Object(blocker)),
            &row,
        ));
        assert!(!matches_block_subject_row(
            BlockSubject::AttachedBlocker, equipment, controller, None, &row,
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
            attached_attack_sources: Vec::new(),
            facts: facts(1, controller, Zone::Battlefield, vec![CardType::Creature]),
            recipient: AttackRecipient::Player(opponent),
            commander: None,
            token: None,
            equipment: Vec::new(),
            had_counter: false,
            saddled: false,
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
                destination: None,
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
            destination: None,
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
            actor: None,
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
            actor: None,
        };
        assert!(replay.matches_legacy(&TriggerEvent::SagaChapter { chapter: 1 }, obj(20, 1), controller));
        assert!(!replay.matches_legacy(&TriggerEvent::SagaChapter { chapter: 0 }, obj(20, 1), controller));
    }

    #[test]
    fn graveyard_dies_observer_eligibility_and_zone_isolation() {
        use crate::game::events::death_observers::{
            DiesObserverFilter, DiesOwnerRelation, DiesSubjectFilter, matches_dies_observer,
        };
        use crate::game::events::departures::DepartureReceipt;
        use crate::game::events::subscriptions::StepPlayer;

        let owner_filter = DiesObserverFilter {
            owner: DiesOwnerRelation::SourceOwner,
            ..DiesObserverFilter::default()
        };
        let attached_filter = DiesObserverFilter {
            subject: DiesSubjectFilter::AttachedToSource,
            ..DiesObserverFilter::default()
        };
        let self_inc_filter = DiesObserverFilter {
            subject: DiesSubjectFilter::SelfIncarnation,
            ..DiesObserverFilter::default()
        };

        // Eligible graveyard observer fires from Graveyard.
        assert!(dies_observer_eligible(
            Zone::Graveyard,
            Zone::Graveyard,
            false,
            false,
            SourceRoster::Graveyard,
            &owner_filter,
        ));
        // Battlefield-only observer never leaks into Graveyard (and vice versa).
        assert!(!dies_observer_eligible(
            Zone::Graveyard,
            Zone::Graveyard,
            false,
            false,
            SourceRoster::Battlefield,
            &owner_filter,
        ));
        assert!(!dies_observer_eligible(
            Zone::Battlefield,
            Zone::Battlefield,
            false,
            false,
            SourceRoster::Graveyard,
            &owner_filter,
        ));
        // Zone mismatch, face-down, phased-out, and battlefield-only subjects rejected.
        assert!(!dies_observer_eligible(
            Zone::Hand,
            Zone::Graveyard,
            false,
            false,
            SourceRoster::Graveyard,
            &owner_filter,
        ));
        assert!(!dies_observer_eligible(
            Zone::Graveyard,
            Zone::Graveyard,
            true,
            false,
            SourceRoster::Graveyard,
            &owner_filter,
        ));
        assert!(!dies_observer_eligible(
            Zone::Graveyard,
            Zone::Graveyard,
            false,
            true,
            SourceRoster::Graveyard,
            &owner_filter,
        ));
        assert!(!dies_observer_eligible(
            Zone::Graveyard,
            Zone::Graveyard,
            false,
            false,
            SourceRoster::Graveyard,
            &attached_filter,
        ));
        assert!(!dies_observer_eligible(
            Zone::Graveyard,
            Zone::Graveyard,
            false,
            false,
            SourceRoster::Graveyard,
            &self_inc_filter,
        ));

        // Graveyard observer matches DepartureReceipt with counters_before across serde roundtrip.
        let gy_observer = Observer {
            source: obj(50, 2),
            owner: SeatId(0),
            controller: SeatId(0),
            zone: Zone::Graveyard,
        };
        let dying = obj(20, 1);
        let receipt_json = serde_json::json!({
            "before": {
                "object": dying,
                "origin": "battlefield",
                "definition": "test-creature",
                "owner": 0,
                "controller": 0,
                "physical": 100,
                "commander": null
            },
            "event": 42,
            "destination": "graveyard",
            "arrival": { "id": 20, "incarnation": 2 },
            "cause": { "kind": "move" },
            "facts": {
                "effective": {
                    "reference": dying,
                    "zone": "battlefield",
                    "controller": 0,
                    "name": "Test Creature",
                    "types": ["creature"],
                    "subtypes": [],
                    "legendary": false,
                    "colors": [],
                    "power": 2,
                    "toughness": 2,
                    "keywords": []
                },
                "counters_before": { "+1/+1": 1 }
            }
        });
        let receipt: DepartureReceipt = serde_json::from_value(receipt_json).unwrap();
        let roundtrip: DepartureReceipt =
            serde_json::from_str(&serde_json::to_string(&receipt).unwrap()).unwrap();
        assert_eq!(roundtrip.counters_before().and_then(|m| m.get("+1/+1")), Some(&1));

        let counter_owner_filter = DiesObserverFilter {
            owner: DiesOwnerRelation::SourceOwner,
            required_counter: Some(crate::game::artifacts::CounterKind::PlusOnePlusOne),
            ..DiesObserverFilter::default()
        };
        assert!(matches_dies_observer(
            &roundtrip,
            gy_observer,
            &counter_owner_filter,
            roundtrip.counters_before(),
        ));
        assert!(!matches_dies_observer(
            &roundtrip,
            gy_observer,
            &counter_owner_filter,
            None,
        ));
        let other_owner = Observer {
            owner: SeatId(1),
            controller: SeatId(1),
            ..gy_observer
        };
        assert!(!matches_dies_observer(
            &roundtrip,
            other_owner,
            &counter_owner_filter,
            roundtrip.counters_before(),
        ));

        // Upkeep step subscriptions stay strictly isolated to their declared SourceRoster zone.
        let gy_upkeep = Subscription {
            source: SourceRoster::Graveyard,
            timing: Timing::Step {
                step: Step::Upkeep,
                player: StepPlayer::Owner,
                only_first_postcombat_main: false,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        let bf_upkeep = Subscription {
            source: SourceRoster::Battlefield,
            ..gy_upkeep.clone()
        };
        assert!(
            match_actual_step(&gy_upkeep, gy_observer, EventId(7), 1, SeatId(0), Step::Upkeep)
                .unwrap()
                .is_some()
        );
        assert!(
            match_actual_step(&bf_upkeep, gy_observer, EventId(7), 1, SeatId(0), Step::Upkeep)
                .unwrap()
                .is_none()
        );
        let cmd_observer = Observer {
            zone: Zone::Command,
            ..gy_observer
        };
        let cmd_upkeep = Subscription {
            source: SourceRoster::Command,
            ..gy_upkeep.clone()
        };
        assert!(
            match_actual_step(&cmd_upkeep, cmd_observer, EventId(7), 1, SeatId(0), Step::Upkeep)
                .unwrap()
                .is_some()
        );
        assert!(
            match_actual_step(&cmd_upkeep, gy_observer, EventId(7), 1, SeatId(0), Step::Upkeep)
                .unwrap()
                .is_none()
        );
        assert!(
            match_actual_step(&bf_upkeep, cmd_observer, EventId(7), 1, SeatId(0), Step::Upkeep)
                .unwrap()
                .is_none()
        );
        assert!(
            match_actual_step(&gy_upkeep, cmd_observer, EventId(7), 1, SeatId(0), Step::Upkeep)
                .unwrap()
                .is_none()
        );
        let stack_spell = facts(90, SeatId(0), Zone::Stack, vec![CardType::Creature]);
        let cmd_cast_event = TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Command,
            timing: Timing::SpellCast {
                subject: super::super::SubjectRelation::Any,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Stack],
                    ..Default::default()
                },
                from_zone: None,
                exclude_from_zone: None,
                qualified_spell_cast_number: None,
                creature_target_controllers: false,
                kicked: false,
                matches_source_chosen_color: false,
                creature_target_controlled_by_source: false,
                increment_paid_mana_exceeds_source_size: false,
                zero_mana_spent: false,
                no_colored_mana_spent: false,
                paid_with_treasure_mana: false,
                own_turn: false,
                off_turn: false,
                phases: Vec::new(),
                matches_source_chosen_creature_type: false,
                has_adventure: false,
                min_mana_spent: None,
                qualified_spell_cast_number_ne: None,
                cast_mana_value_matches_source_counter: None,
                cast_mana_value_exceeds_source_controller_experience: false,
                opposing_noncreature_cast_below_source_power: false,
                cast_paid_mana_exceeds_source_power: false,
                source_attacking_at_controller_cast: false,
                controller_cast_creature_spell_power_min: None,
                has_x_cost: false,
                caster_x_cost_spell_number: None,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        });
        assert!(
            Occurrence::Cast(&stack_spell)
                .matching_subscription_in(&cmd_cast_event, obj(50, 2), SeatId(0), SourceRoster::Command)
                .is_some()
        );
        assert!(
            Occurrence::Cast(&stack_spell)
                .matching_subscription_in(&cmd_cast_event, obj(50, 2), SeatId(0), SourceRoster::Battlefield)
                .is_none()
        );
    }

    #[test]
    fn command_cast_observer_rejects_wrong_controller_source_and_subtype() {
        let source = obj(50, 2);
        let seat = SeatId(0);
        let subscription = Subscription {
            source: SourceRoster::Command,
            timing: Timing::other_subtype_spell_by_controller("vampire"),
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(super::super::InterveningCondition::SourceInZone { zone: Zone::Command }),
        };
        subscription.validate().unwrap();
        let event = TriggerEvent::Subscription(subscription);
        let restored: TriggerEvent = serde_json::from_slice(&serde_json::to_vec(&event).unwrap()).unwrap();
        let mut spell = facts(90, seat, Zone::Stack, vec![CardType::Creature]);
        spell.subtypes = vec!["Vampire".into()];
        let matched = |facts: &CharacteristicFacts, roster| {
            Occurrence::Cast(facts).matching_subscription_in(&restored, source, seat, roster).is_some()
        };
        assert!(matched(&spell, SourceRoster::Command));
        assert!(!matched(&spell, SourceRoster::Battlefield));
        spell.controller = SeatId(1);
        assert!(!matched(&spell, SourceRoster::Command));
        spell.controller = seat;
        spell.subtypes.clear();
        assert!(!matched(&spell, SourceRoster::Command));
        spell.subtypes.push("Vampire".into());
        spell.reference = source;
        assert!(!matched(&spell, SourceRoster::Command));
    }

    #[test]
    fn counter_removed_last_only_uses_real_before_and_after_counts() {
        let controller = SeatId(0);
        let subject = obj(31, 1);
        let permanent = facts(31, controller, Zone::Battlefield, vec![CardType::Creature]);
        let vanishing_timing = Timing::CounterRemoved {
            owner_only: false,
            subject: super::super::SubjectRelation::Source,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..Default::default()
            },
            counter: Some("time".into()),
            last_only: true,
            exile_source: false,
        };

        // Direct matches_counter_removed checks: only after == 0 fires for last_only.
        assert!(matches_counter_removed(
            &vanishing_timing,
            subject,
            controller,
            &permanent,
            "time",
            1,
            0,
        ));
        assert!(matches_counter_removed(
            &vanishing_timing,
            subject,
            controller,
            &permanent,
            "time",
            3,
            0,
        ));
        assert!(!matches_counter_removed(
            &vanishing_timing,
            subject,
            controller,
            &permanent,
            "time",
            3,
            2,
        ));

        // Rewind from live baseline recovers each committed event's real (before, after).
        let later_remove = Event {
            id: EventId(11),
            cause: None,
            kind: EventKind::CounterRemoved {
                subject,
                counter: "time".into(),
                amount: 1,
                payment: None, actor: None,
            },
        };
        let later_place = Event {
            id: EventId(12),
            cause: None,
            kind: EventKind::CounterPlaced {
                subject,
                counter: "time".into(),
                amount: 1,
                actor: None,
                was_creature: None,
                recipient_controller: None,
            },
        };
        // Batched removals (10 then 11) with final live count 0:
        // event 10 removed from 2 -> 1 (must NOT fire last_only),
        // event 11 removed from 1 -> 0 (MUST fire last_only).
        let range_first = rewind_counter_removed_range(
            0,
            None,
            std::iter::once(&later_remove),
            subject,
            "time",
            1,
        );
        assert_eq!(range_first, Some((2, 1)));
        assert!(!matches_counter_removed(
            &vanishing_timing,
            subject,
            controller,
            &permanent,
            "time",
            range_first.unwrap().0,
            range_first.unwrap().1,
        ));

        // Removal followed by placement (live count 1) still recovers (1, 0).
        let range_before_place = rewind_counter_removed_range(
            1,
            None,
            std::iter::once(&later_place),
            subject,
            "time",
            1,
        );
        assert_eq!(range_before_place, Some((1, 0)));
        assert!(matches_counter_removed(
            &vanishing_timing,
            subject,
            controller,
            &permanent,
            "time",
            range_before_place.unwrap().0,
            range_before_place.unwrap().1,
        ));

        // Departure baseline ignores events at or after departure event id.
        let post_dep_place = Event {
            id: EventId(15),
            cause: None,
            kind: EventKind::CounterPlaced {
                subject,
                counter: "time".into(),
                amount: 2,
                actor: None,
                was_creature: None,
                recipient_controller: None,
            },
        };
        let range_departed = rewind_counter_removed_range(
            0,
            Some(EventId(15)),
            [&later_remove, &post_dep_place].into_iter(),
            subject,
            "time",
            1,
        );
        assert_eq!(range_departed, Some((2, 1)));
    }

    #[test]
    fn panharmonicon_and_roaming_throne_multiply_triggers_with_cr603_2d_guards() {
        use crate::game::artifacts::continuous::{
            AttachedFormChange, QualifiedContinuousModifier, RecipientBinding,
        };
        use crate::game::artifacts::{
            ActivationAccess, ActivationCost, ActivationResult, ActivationSpec, ActivationTiming,
            CardProvenance, ContinuousModifier, ControllerRelation, ManaCost, Operation,
            TargetRequirement, fixture_catalog_v6,
        };
        use crate::game::layers::Modifier;
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        const A: SeatId = SeatId(0);
        const B: SeatId = SeatId(1);
        const PANHARMONICON: &str = "50000000-0000-0000-0000-000000000001";
        const ROAMING_THRONE: &str = "50000000-0000-0000-0000-000000000002";
        const ETB_WIZARD: &str = "50000000-0000-0000-0000-000000000003";
        const ETB_WATCHER: &str = "50000000-0000-0000-0000-000000000004";
        const ENCHANTMENT_ENTRY: &str = "50000000-0000-0000-0000-000000000005";
        const NON_WIZARD: &str = "50000000-0000-0000-0000-000000000006";
        const HUMBLE_EQUIP: &str = "50000000-0000-0000-0000-000000000007";

        let base_card = |id: &str, name: &str, types: Vec<CardType>, subtypes: Vec<&str>| {
            CardDefinition {
                layout: Default::default(),
                secondary_face: None,
                id: id.into(),
                name: name.into(),
                card_types: types.clone(),
                world: false,
                legendary: false,
                snow: false,
                basic: false,
                token: false,
                subtypes: subtypes.into_iter().map(Into::into).collect(),
                power: types.contains(&CardType::Creature).then_some(2),
                toughness: types.contains(&CardType::Creature).then_some(2),
                keywords: Vec::new(),
                colors: Vec::new(),
                color_identity: Vec::new(),
                mana_cost: Some(ManaCost {
                    generic: 4,
                    colored: [0; 6],
                }),
                aura_enchant: None,
                abilities: vec![AbilityDefinition {
                    id: format!("{id}:fixture:spell"),
                    kind: AbilityKind::Spell,
                    targets: Vec::new(),
                    instructions: Vec::new(),
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                }],
                source: CardProvenance {
                    oracle_source_hash: "a".repeat(64),
                    rulings_source_hash: "b".repeat(64),
                    card_program_fingerprint: "c".repeat(64),
                    commander_legal: true,
                },
                saga_final_chapter: None,
            }
        };

        let mut panharmonicon =
            base_card(PANHARMONICON, "Panharmonicon", vec![CardType::Artifact], vec![]);
        panharmonicon.abilities.push(AbilityDefinition {
            id: format!("{PANHARMONICON}:fixture:mult"),
            kind: AbilityKind::TriggerMultiplier {
                additional_count: 1,
                exclude_self: false,
                predicate: TriggerMultiplierPredicate::ArtifactOrCreatureEnters,
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });

        let mut roaming_throne = base_card(
            ROAMING_THRONE,
            "Roaming Throne",
            vec![CardType::Artifact, CardType::Creature],
            vec!["Golem"],
        );
        roaming_throne.abilities.push(AbilityDefinition {
            id: format!("{ROAMING_THRONE}:fixture:mult"),
            kind: AbilityKind::TriggerMultiplier {
                additional_count: 1,
                exclude_self: true,
                predicate: TriggerMultiplierPredicate::AnotherCreatureOfChosenType,
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        roaming_throne.abilities.push(AbilityDefinition {
            id: format!("{ROAMING_THRONE}:fixture:etb"),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            targets: Vec::new(),
            instructions: vec![Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });

        let mut etb_wizard = base_card(
            ETB_WIZARD,
            "ETB Wizard",
            vec![CardType::Creature],
            vec!["Wizard"],
        );
        etb_wizard.abilities.push(AbilityDefinition {
            id: format!("{ETB_WIZARD}:fixture:etb"),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            targets: Vec::new(),
            instructions: vec![Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });

        let mut etb_watcher = base_card(
            ETB_WATCHER,
            "ETB Watcher",
            vec![CardType::Creature],
            vec!["Wizard"],
        );
        etb_watcher.abilities.push(AbilityDefinition {
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            id: format!("{ETB_WATCHER}:fixture:watch"),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::EnteredBattlefield {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        ..Default::default()
                    },
                },
            },
            targets: Vec::new(),
            instructions: vec![Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            target_groups: Vec::new(),
        });

        let enchantment_entry = base_card(
            ENCHANTMENT_ENTRY,
            "Plain Enchantment",
            vec![CardType::Enchantment],
            vec![],
        );

        let mut non_wizard = base_card(
            NON_WIZARD,
            "ETB Bear",
            vec![CardType::Creature],
            vec!["Bear"],
        );
        non_wizard.abilities.push(AbilityDefinition {
            id: format!("{NON_WIZARD}:fixture:etb"),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            targets: Vec::new(),
            instructions: vec![Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });

        let mut humble_equip = base_card(
            HUMBLE_EQUIP,
            "Humble Equipment",
            vec![CardType::Artifact],
            vec!["equipment"],
        );
        humble_equip.abilities.extend([
            AbilityDefinition {
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                id: format!("{HUMBLE_EQUIP}:fixture:loss"),
                kind: AbilityKind::QualifiedContinuous {
                    modifier: QualifiedContinuousModifier {
                        control_change: None,
                        base: ContinuousModifier {
                            recipients: RecipientBinding::AttachedObject {
                                predicate: ObjectPredicate {
                                    zones: vec![Zone::Battlefield],
                                    types_all: vec![CardType::Artifact],
                                    ..ObjectPredicate::default()
                                },
                            },
                            modifier: Modifier {
                                granted_abilities: Vec::new(),
                                power: 0,
                                toughness: 0,
                                keywords: Vec::new(),
                                remove_keywords: Vec::new(),
                                protection: Vec::new(),
                            },
                        },
                        condition: None,
                        quantity: None,
                        exclude_recipient_from_quantity: false,
                        recipient_quantity: None,
                        protection: Vec::new(),
                        declaration_rules: Vec::new(),
                        form: None,
                        form_changes: vec![
                            AttachedFormChange::AddCardType {
                                card_type: CardType::Creature,
                            },
                            AttachedFormChange::RemoveAllAbilities,
                        ],
                        hexproof_from: Vec::new(),
                        hexproof_from_qualities: Vec::new(),
                        granted_abilities: Vec::new(),
                        all_creature_types: false,
                        leveler_bands: None,
                        station_symbols: None,
                    },
                },
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                target_groups: Vec::new(),
            },
            AbilityDefinition {
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                id: format!("{HUMBLE_EQUIP}:fixture:equip"),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Sorcery,
                        cost: ActivationCost {
                            mana: ManaCost {
                                generic: 1,
                                colored: [0; 6],
                            },
                            tap_source: false,
                            untap_source: false,
                            sacrifice_source: false,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            energy_payment: 0,
                            selected_cost: None,
                            station: None,
                        },
                        result: ActivationResult::Stack,
                        spend_restriction: None,
                        requirements: Default::default(),
                    },
                },
                targets: vec![TargetRequirement::Object {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        types_all: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    },
                }],
                instructions: vec![Operation::AttachSource { target: 0 }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                target_groups: Vec::new(),
            },
        ]);

        // Validation rejects out-of-range additional_count and non-permanent shell.
        let mut zero_mult = panharmonicon.clone();
        zero_mult.abilities[1].kind = AbilityKind::TriggerMultiplier {
            additional_count: 0,
            exclude_self: false,
            predicate: TriggerMultiplierPredicate::ArtifactOrCreatureEnters,
        };
        assert!(fixture_catalog_v6(vec![zero_mult]).is_err());

        let mut huge_mult = panharmonicon.clone();
        huge_mult.abilities[1].kind = AbilityKind::TriggerMultiplier {
            additional_count: 17,
            exclude_self: false,
            predicate: TriggerMultiplierPredicate::ArtifactOrCreatureEnters,
        };
        assert!(fixture_catalog_v6(vec![huge_mult]).is_err());

        let mut instant_mult = base_card("50000000-0000-0000-0000-000000000099", "Bad", vec![CardType::Instant], vec![]);
        instant_mult.abilities[0].instructions = vec![Operation::Draw { amount: 1 }];
        instant_mult.abilities.push(panharmonicon.abilities[1].clone());
        instant_mult.abilities[1].id = "50000000-0000-0000-0000-000000000099:fixture:mult".into();
        assert!(fixture_catalog_v6(vec![instant_mult]).is_err());

        let catalog = fixture_catalog_v6(vec![
            panharmonicon,
            roaming_throne,
            etb_wizard,
            etb_watcher,
            enchantment_entry,
            non_wizard,
            humble_equip,
        ])
        .unwrap();

        let make_state = |cards: Vec<(&str, SeatId, Zone)>| {
            State::from_fixture(
                &catalog,
                Fixture {
                    game_id: "trigger-multiplier-tests".into(),
                    seed: 42,
                    first_player: A,
                    config: GameConfig::default(),
                    players: ["A", "B"]
                        .into_iter()
                        .map(|label| FixturePlayer {
                            label: label.into(),
                            life: 40,
                        })
                        .collect(),
                    cards: cards
                        .into_iter()
                        .map(|(definition, controller, zone)| FixtureCard {
                            definition: definition.into(),
                            owner: controller,
                            controller,
                            zone,
                            tapped: false,
                            commander: false,
                        })
                        .collect(),
                },
            )
            .unwrap()
        };

        let fire_entry = |state: &mut State, entered: ObjectRef, source: ObjectRef, ability: &str| {
            let before = state
                .events
                .triggers
                .waiting()
                .filter(|t| t.source == Some(source) && t.ability == ability)
                .count();
            let entry_facts = current_characteristics(state, &catalog, entered)
                .unwrap()
                .unwrap();
            let event = emit(
                state,
                EventKind::ZoneChanged {
                    from: None,
                    origin: Zone::Hand,
                    to: Some(entered),
                    destination: Zone::Battlefield,
                    entry: Some(entry_facts.clone()),
                    details: None,
                },
            )
            .unwrap();
            discover(state, &catalog, event, Occurrence::Entry(&entry_facts)).unwrap();
            let after = state
                .events
                .triggers
                .waiting()
                .filter(|t| t.source == Some(source) && t.ability == ability)
                .count();
            after - before
        };

        let self_etb_ability = format!("{ETB_WIZARD}:fixture:etb");
        let watcher_ability = format!("{ETB_WATCHER}:fixture:watch");

        // 0 Panharmonicons -> 1x.
        let mut s0 = make_state(vec![(ETB_WIZARD, A, Zone::Battlefield)]);
        let w0 = s0.battlefield().next().unwrap().reference();
        assert_eq!(fire_entry(&mut s0, w0, w0, &self_etb_ability), 1);

        // 1 Panharmonicon -> 2x.
        let mut s1 = make_state(vec![
            (PANHARMONICON, A, Zone::Battlefield),
            (ETB_WIZARD, A, Zone::Battlefield),
        ]);
        let w1 = s1
            .battlefield()
            .find(|c| c.definition == ETB_WIZARD)
            .unwrap()
            .reference();
        assert_eq!(fire_entry(&mut s1, w1, w1, &self_etb_ability), 2);

        // 2 Panharmonicons -> 3x (additive stacking).
        let mut s2 = make_state(vec![
            (PANHARMONICON, A, Zone::Battlefield),
            (PANHARMONICON, A, Zone::Battlefield),
            (ETB_WIZARD, A, Zone::Battlefield),
        ]);
        let w2 = s2
            .battlefield()
            .find(|c| c.definition == ETB_WIZARD)
            .unwrap()
            .reference();
        assert_eq!(fire_entry(&mut s2, w2, w2, &self_etb_ability), 3);

        // ability_loss_at suppresses Panharmonicon -> 1x.
        let mut s_loss = make_state(vec![
            (PANHARMONICON, A, Zone::Battlefield),
            (HUMBLE_EQUIP, A, Zone::Battlefield),
            (ETB_WIZARD, A, Zone::Battlefield),
        ]);
        let p_loss = s_loss
            .battlefield()
            .find(|c| c.definition == PANHARMONICON)
            .unwrap()
            .reference();
        let eq_loss = s_loss
            .battlefield()
            .find(|c| c.definition == HUMBLE_EQUIP)
            .unwrap()
            .reference();
        let w_loss = s_loss
            .battlefield()
            .find(|c| c.definition == ETB_WIZARD)
            .unwrap()
            .reference();
        s_loss.attach_to_object(eq_loss, p_loss).unwrap();
        assert_eq!(fire_entry(&mut s_loss, w_loss, w_loss, &self_etb_ability), 1);

        // Phased-out Panharmonicon does not multiply -> 1x.
        let mut s_phased = make_state(vec![
            (PANHARMONICON, A, Zone::Battlefield),
            (ETB_WIZARD, A, Zone::Battlefield),
        ]);
        let p_phased = s_phased
            .battlefield()
            .find(|c| c.definition == PANHARMONICON)
            .unwrap()
            .reference();
        let w_phased = s_phased
            .battlefield()
            .find(|c| c.definition == ETB_WIZARD)
            .unwrap()
            .reference();
        s_phased.object_mut(p_phased).unwrap().phased_out = true;
        assert_eq!(
            fire_entry(&mut s_phased, w_phased, w_phased, &self_etb_ability),
            1
        );

        // Non-artifact/non-creature enchantment ETB is NOT multiplied -> 1x.
        let mut s_ench = make_state(vec![
            (PANHARMONICON, A, Zone::Battlefield),
            (ETB_WATCHER, A, Zone::Battlefield),
            (ENCHANTMENT_ENTRY, A, Zone::Battlefield),
        ]);
        let watcher_e = s_ench
            .battlefield()
            .find(|c| c.definition == ETB_WATCHER)
            .unwrap()
            .reference();
        let ench = s_ench
            .battlefield()
            .find(|c| c.definition == ENCHANTMENT_ENTRY)
            .unwrap()
            .reference();
        assert_eq!(fire_entry(&mut s_ench, ench, watcher_e, &watcher_ability), 1);

        // CR 603.2d and Panharmonicon ruling 2021-03-19 (row 37381): controller
        // of the triggered permanent matters. The entrant may belong to either seat.
        // Each row emits one entry. Inspect both the watcher and the entrant's
        // own trigger so granting an extra trigger to every player also fails.
        for (multiplier, observer, entrant, watcher_count, self_count) in [
            (A, B, A, 1, 2),
            (A, B, B, 1, 1),
            (A, A, A, 2, 2),
            (A, A, B, 2, 1),
            (B, B, A, 2, 1),
        ] {
            let mut state = make_state(vec![
                (PANHARMONICON, multiplier, Zone::Battlefield),
                (ETB_WATCHER, observer, Zone::Battlefield),
                (ETB_WIZARD, entrant, Zone::Battlefield),
            ]);
            let watcher = state
                .battlefield()
                .find(|card| card.definition == ETB_WATCHER)
                .unwrap()
                .reference();
            let wizard = state
                .battlefield()
                .find(|card| card.definition == ETB_WIZARD)
                .unwrap()
                .reference();
            assert_eq!(state.events.triggers.waiting().count(), 0);
            assert_eq!(
                fire_entry(&mut state, wizard, watcher, &watcher_ability),
                watcher_count,
                "watcher count: multiplier {multiplier:?}, watcher {observer:?}, entrant {entrant:?}"
            );
            let waiting = state.events.triggers.waiting().collect::<Vec<_>>();
            assert_eq!(waiting.len(), watcher_count + self_count);
            let cause = waiting[0].cause;
            for trigger in &waiting {
                assert_eq!(trigger.cause, cause);
                assert_eq!(trigger.context, TriggerContext::Entry { permanent: wizard });
            }
            for (source, controller, ability, expected) in [
                (watcher, observer, &watcher_ability, watcher_count),
                (wizard, entrant, &self_etb_ability, self_count),
            ] {
                assert_eq!(
                    waiting
                        .iter()
                        .filter(|t| {
                            t.source == Some(source)
                                && t.controller == controller
                                && t.ability.as_str() == ability.as_str()
                        })
                        .count(),
                    expected,
                    "wrong source, controller or ability for {ability}"
                );
            }
        }

        // Roaming Throne fails closed without chosen_creature_type -> 1x.
        let mut s_rt_unset = make_state(vec![
            (ROAMING_THRONE, A, Zone::Hand),
            (ETB_WIZARD, A, Zone::Battlefield),
        ]);
        let rt_hand = s_rt_unset
            .objects_in(A, Zone::Hand)
            .first()
            .copied()
            .unwrap();
        let rt_unset = s_rt_unset
            .move_object(s_rt_unset.card(rt_hand).unwrap().reference(), Zone::Battlefield, None)
            .unwrap();
        let w_unset = s_rt_unset
            .battlefield()
            .find(|c| c.definition == ETB_WIZARD)
            .unwrap()
            .reference();
        assert_eq!(
            fire_entry(&mut s_rt_unset, w_unset, w_unset, &self_etb_ability),
            1
        );

        // Roaming Throne with "Wizard" doubles another Wizard (2x), excludes self (1x),
        // and ignores non-Wizard creatures (1x).
        let throne_etb = format!("{ROAMING_THRONE}:fixture:etb");
        let bear_etb = format!("{NON_WIZARD}:fixture:etb");
        s_rt_unset
            .install_entry_creature_type(rt_unset, "Wizard")
            .unwrap();
        assert_eq!(
            fire_entry(&mut s_rt_unset, w_unset, w_unset, &self_etb_ability),
            2
        );
        assert_eq!(
            fire_entry(&mut s_rt_unset, rt_unset, rt_unset, &throne_etb),
            1
        );
        let mut s_rt_bear = make_state(vec![
            (ROAMING_THRONE, A, Zone::Hand),
            (NON_WIZARD, A, Zone::Battlefield),
        ]);
        let rt_bear_hand = s_rt_bear
            .objects_in(A, Zone::Hand)
            .first()
            .copied()
            .unwrap();
        let rt_bear = s_rt_bear
            .move_object(s_rt_bear.card(rt_bear_hand).unwrap().reference(), Zone::Battlefield, None)
            .unwrap();
        s_rt_bear
            .install_entry_creature_type(rt_bear, "Wizard")
            .unwrap();
        let bear = s_rt_bear
            .battlefield()
            .find(|c| c.definition == NON_WIZARD)
            .unwrap()
            .reference();
        assert_eq!(fire_entry(&mut s_rt_bear, bear, bear, &bear_etb), 1);
    }

    fn w8_base_card(
        id: &str,
        name: &str,
        types: Vec<CardType>,
        subtypes: Vec<&str>,
        colors: Vec<crate::game::artifacts::ManaColor>,
        legendary: bool,
        power: Option<i32>,
    ) -> CardDefinition {
        use crate::game::artifacts::{
            ActivationAccess, ActivationCost, ActivationRequirements, ActivationResult,
            ActivationSpec, ActivationTiming, CardProvenance, ManaCost, ManaOutput, Operation,
        };
        let is_land = types.contains(&CardType::Land);
        let is_spell = types.contains(&CardType::Instant) || types.contains(&CardType::Sorcery);
        let abilities = if is_land {
            vec![AbilityDefinition {
                id: format!("{id}:mana"),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Priority,
                        cost: ActivationCost {
                            mana: ManaCost {
                                generic: 0,
                                colored: [0; 6],
                            },
                            tap_source: true,
                            untap_source: false,
                            sacrifice_source: false,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            energy_payment: 0,
                            selected_cost: None,
                            station: None,
                        },
                        result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1])),
                        spend_restriction: None,
                        requirements: ActivationRequirements::default(),
                    },
                },
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }]
        } else {
            vec![AbilityDefinition {
                id: format!("{id}:fixture:spell"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: if is_spell {
                    vec![Operation::Draw { amount: 1 }]
                } else {
                    Vec::new()
                },
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }]
        };
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types: types,
            world: false,
            legendary,
            snow: false,
            basic: false,
            token: false,
            subtypes: subtypes.into_iter().map(Into::into).collect(),
            power,
            toughness: power,
            keywords: Vec::new(),
            color_identity: colors.clone(),
            colors,
            mana_cost: if is_land {
                None
            } else {
                Some(ManaCost {
                    generic: 2,
                    colored: [0; 6],
                })
            },
            aura_enchant: None,
            abilities,
            source: CardProvenance {
                oracle_source_hash: "a".repeat(64),
                rulings_source_hash: "b".repeat(64),
                card_program_fingerprint: "c".repeat(64),
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn w8_state(catalog: &Catalog, cards: Vec<(&str, SeatId, Zone)>) -> State {
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};
        let mut stack_cards = Vec::new();
        let fixture_cards = cards
            .into_iter()
            .map(|(definition, controller, zone)| {
                let fixture_zone = if zone == Zone::Stack {
                    stack_cards.push((definition, controller));
                    Zone::Hand
                } else {
                    zone
                };
                FixtureCard {
                    definition: definition.into(),
                    owner: controller,
                    controller,
                    zone: fixture_zone,
                    tapped: false,
                    commander: false,
                }
            })
            .collect();
        let mut state = State::from_fixture(
            catalog,
            Fixture {
                game_id: "w8-occurrences-tests".into(),
                seed: 7,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: ["A", "B"]
                    .into_iter()
                    .map(|label| FixturePlayer {
                        label: label.into(),
                        life: 40,
                    })
                    .collect(),
                cards: fixture_cards,
            },
        )
        .unwrap();
        for (definition, controller) in stack_cards {
            let reference = state
                .objects_in(controller, Zone::Hand)
                .iter()
                .copied()
                .filter_map(|id| state.card(id))
                .find(|card| card.definition == definition)
                .unwrap()
                .reference();
            state
                .move_object(reference, Zone::Stack, Some(controller))
                .unwrap();
        }
        state
    }

    fn w8_spec(source: ObjectRef, controller: SeatId, card: &str) -> TriggerSpec {
        TriggerSpec {
            source: Some(source),
            controller,
            card: card.into(),
            ability: format!("{card}:fixture:trig"),
        }
    }

    fn w8_emit_entry(state: &mut State, catalog: &Catalog, entered: ObjectRef) -> (EventId, TriggerContext) {
        let entry_facts = current_characteristics(state, catalog, entered)
            .unwrap()
            .unwrap();
        let event = emit(
            state,
            EventKind::ZoneChanged {
                from: None,
                origin: Zone::Hand,
                to: Some(entered),
                destination: Zone::Battlefield,
                entry: Some(entry_facts),
                details: None,
            },
        )
        .unwrap();
        (event, TriggerContext::Entry { permanent: entered })
    }

    fn w8_emit_departure(
        state: &mut State,
        catalog: &Catalog,
        departed: ObjectRef,
        destination: Zone,
    ) -> EventId {
        let before = current_characteristics(state, catalog, departed)
            .unwrap()
            .unwrap();
        emit(
            state,
            EventKind::ZoneChanged {
                from: Some(departed),
                origin: Zone::Battlefield,
                to: None,
                destination,
                entry: None,
                details: Some(super::super::ZoneDetails {
                    chosen_entry_type: None,
                    before: Some(before),
                    token: false,
                    mana_value: Some(2),
                    commander: None,
                    kicked_entry: None,
                    entered_tapped: None,
                    paid_entry_copy: None,
                    unpaid_tribute_link: None,
                    madness_cast: None,
                    entry_paid_method: None,
                    promised_gift: None,
                    equipped: None,
                    blocking_before: None,
                    controller_attachments: Vec::new(),
                    sacrificed: false,
                    milled: false,
                    entered_face_down: false,
                    participants: None,
                }),
            },
        )
        .unwrap()
    }

    #[test]
    fn exiling_owned_graveyard_cards_binds_only_the_matching_members() {
        use crate::game::artifacts::{ObjectPredicate, fixture_ability, fixture_catalog_v6};
        use crate::game::artifacts::trigger::PlayerRelation;
        use crate::game::events::{ZoneProgress, ZoneProposal, prepare_zone_change, commit_zone_change};

        let a = SeatId(0);
        let b = SeatId(1);
        let id = "60000000-0000-0000-0000-000000000091";
        let mut card = w8_base_card(id, "Graveyard Observer", vec![CardType::Creature],
            vec![], vec![], false, Some(2));
        card.abilities.push(fixture_ability(format!("{id}:trigger"), AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                cardinality: Cardinality::OneOrMore,
                ..sub(Timing::LeaveGraveyard {
                    owner: PlayerRelation::Controller, active_player_only: false,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Graveyard], ..ObjectPredicate::default()
                    },
                    destination: Some(Zone::Exile),
                })
            }),
        }, vec![], vec![Operation::CounterSourceByArrivalCount]));
        let catalog = fixture_catalog_v6(vec![card]).unwrap();
        let mut state = w8_state(&catalog, vec![
            (id,a,Zone::Battlefield), (id,a,Zone::Graveyard), (id,a,Zone::Graveyard),
            (id,a,Zone::Graveyard), (id,b,Zone::Graveyard),
        ]);
        let prior = |state: &State, seat, index| {
            state.card(state.objects_in(seat, Zone::Graveyard)[index]).unwrap().reference()
        };
        let first = prior(&state, a, 0);
        let second = prior(&state, a, 1);
        let hand = prior(&state, a, 2);
        let other = prior(&state, b, 0);
        let proposals = [(first,Zone::Exile), (second,Zone::Exile), (hand,Zone::Hand), (other,Zone::Exile)]
            .into_iter().map(|(object, destination)| {
                ZoneProposal::for_object(&state, object, destination, None).unwrap()
            }).collect();
        let ZoneProgress::Complete(draft) = prepare_zone_change(&state, &catalog, proposals).unwrap()
            else { panic!("ordinary moves should require no choice") };
        commit_zone_change(&mut state, &catalog, draft).unwrap();
        let trigger = state.events.triggers.waiting().next().unwrap();
        assert_eq!(state.events.triggers.waiting().count(), 1);
        let Some(EventKind::ZoneCohort { members }) = event_kind_at(&state, trigger.cause)
            else { panic!("expected precise exile membership") };
        assert_eq!(members.iter().map(|row| row.subject).collect::<Vec<_>>(), vec![first, second]);
        validate_trigger_receipt(&state, &catalog, trigger).unwrap();
    }

    #[test]
    fn face_down_entry_receipt_filters_actual_arrivals_and_survives_turning_up() {
        use crate::game::artifacts::{ControllerRelation, ObjectPredicate, fixture_ability, fixture_catalog_v6};
        use crate::game::events::{ZoneProgress, ZoneProposal, prepare_zone_change, commit_zone_change};
        use crate::game::state::FaceDownForm;

        let observer_id = "60000000-0000-0000-0000-000000000088";
        let creature_id = "60000000-0000-0000-0000-000000000089";
        let a = SeatId(0);
        let b = SeatId(1);
        let mut observer = w8_base_card(observer_id, "Entry Observer", vec![CardType::Enchantment],
            vec![], vec![], false, None);
        observer.abilities.push(fixture_ability(format!("{observer_id}:trigger"),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub(Timing::FaceDownEntry {
                    predicate: ObjectPredicate {
                        controller: ControllerRelation::ContextController,
                        types_any: vec![CardType::Creature],
                        zones: vec![Zone::Battlefield],
                        ..ObjectPredicate::default()
                    },
                })),
            }, vec![], vec![Operation::Draw { amount: 1 }],
        ));
        let creature = w8_base_card(creature_id, "Example Creature", vec![CardType::Creature],
            vec![], vec![], false, Some(2));
        let catalog = fixture_catalog_v6(vec![observer, creature]).unwrap();
        let mut state = w8_state(&catalog, vec![
            (observer_id,a,Zone::Battlefield), (creature_id,a,Zone::Hand),
            (creature_id,a,Zone::Library), (creature_id,b,Zone::Library),
        ]);
        super::super::enable_event_time(&mut state).unwrap();
        let ordinary = state.card(state.objects_in(a, Zone::Hand)[0]).unwrap().reference();
        let proposal = ZoneProposal::for_object(&state, ordinary, Zone::Battlefield, Some(a)).unwrap();
        let ZoneProgress::Complete(draft) =
            prepare_zone_change(&state, &catalog, vec![proposal]).unwrap()
        else { panic!("ordinary entry needs no choice") };
        commit_zone_change(&mut state, &catalog, draft).unwrap();
        assert!(!has_waiting_triggers(&state));

        for player in [b, a] {
            let hidden = state.card(state.objects_in(player, Zone::Library)[0]).unwrap().reference();
            super::super::zone::enter_face_down(
                &mut state, &catalog, player, hidden, FaceDownForm::Manifest, None,
            ).unwrap();
            if player == b {
                assert!(!has_waiting_triggers(&state));
            }
        }
        let trigger = state.events.triggers.waiting().next().unwrap().clone();
        assert_eq!(state.events.triggers.waiting().count(), 1);
        let TriggerContext::SubscribedZone { subject, event } = trigger.context
            else { panic!("expected exact arrival receipt") };
        assert!(matches!(event_kind_at(&state, event),
            Some(EventKind::ZoneChanged {
                from: None, origin: Zone::Library, to: Some(to),
                entry: Some(facts), details: Some(details), ..
            }) if *to == subject && facts.reference == subject
                && facts.name != "Example Creature" && details.entered_face_down));
        let saved = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        let mut state = serde_json::from_slice::<crate::game::state::Snapshot>(&saved)
            .unwrap().restore(&catalog).unwrap();
        validate_waiting_trigger_receipts(&state, &catalog).unwrap();
        state.turn_face_down_face_up(&catalog, a, subject, None).unwrap();
        assert!(!state.object(subject).unwrap().face_down);
        validate_trigger_receipt(&state, &catalog, &trigger).unwrap();
    }

    #[test]
    fn conditional_trigger_grant_checks_the_live_roster_at_discovery() {
        use crate::game::artifacts::{fixture_ability, fixture_catalog_v6, ControllerRelation, ObjectPredicate};
        use crate::game::artifacts::quantity::{PublicCondition, ConditionSubject, QueryDomain, QueryQuantity, QueryReduction};
        let source = "60000000-0000-0000-0000-000000000081";
        let other = "60000000-0000-0000-0000-000000000082";
        let a = SeatId(0);
        let b = SeatId(1);
        let grant = fixture_ability(format!("{source}:grant"),
            AbilityKind::ConditionalTriggerGrant {
                ability: format!("{source}:trigger"),
                condition: PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    minimum: 1,
                    quantity: QueryQuantity {
                        domain: QueryDomain::Battlefield, reduction: QueryReduction::Count,
                        predicate: ObjectPredicate {
                            controller: ControllerRelation::ContextController,
                            zones: vec![Zone::Battlefield], subtypes_all:vec!["cleric".into()], ..Default::default()
                        }
                    },
                },
            }, vec![], vec![]);
        let mut provider = w8_base_card(source, "Observer", vec![CardType::Artifact], vec![], vec![], false,None);
        let mut bad = provider.clone();
        bad.abilities.push(grant.clone());
        assert!(fixture_catalog_v6(vec![bad]).is_err());
        let key = format!("{source}:trigger");
        provider.abilities.push(fixture_ability(key.clone(), AbilityKind::Triggered {
            event: TriggerEvent::SpellCast { predicate: ObjectPredicate {
                zones: vec![Zone::Stack], ..Default::default()
            }},
        }, vec![], vec![crate::game::artifacts::Operation::Draw { amount: 1 }]));
        provider.abilities.push(grant);
        let catalog = fixture_catalog_v6(vec![provider,
            w8_base_card(other,"Body",vec![CardType::Creature],vec!["cleric"],vec![],false,Some(1)),
        ]).unwrap();
        let mut state = w8_state(&catalog, vec![(source,a,Zone::Battlefield),(other,b,Zone::Battlefield)]);
        let cleric = state.battlefield().find(|c| c.definition == other).unwrap().reference();
        let enabled = |state: &State| source_trigger_enabled(state,&catalog,
            state.battlefield().find(|c| c.definition == source).unwrap(),
            crate::game::artifacts::LiveAbilityPrograms::single(&catalog.card(source).unwrap().abilities),&key).unwrap();
        assert!(!enabled(&state));
        state.change_control(cleric,a).unwrap();
        assert!(enabled(&state));
        state.object_mut(cleric).unwrap().phased_out = true;
        assert!(!enabled(&state));
    }

    #[test]
    fn trigger_multiplier_v2_covers_named_staples_and_cr603_2d_guards() {
        use crate::game::artifacts::{
            ManaColor, TriggerMultiplierFaction, TriggerMultiplierPredicateV2,
            TriggerMultiplierRuleV2, fixture_catalog, fixture_catalog_v6,
        };

        const A: SeatId = SeatId(0);
        const B: SeatId = SeatId(1);
        const ALLY: &str = "60000000-0000-0000-0000-000000000001";
        const ELEMENTAL: &str = "60000000-0000-0000-0000-000000000002";
        const COLORLESS_PERM: &str = "60000000-0000-0000-0000-000000000003";
        const COLORED_SPELL: &str = "60000000-0000-0000-0000-000000000004";
        const SHAMAN: &str = "60000000-0000-0000-0000-000000000005";
        const WIZARD: &str = "60000000-0000-0000-0000-000000000006";
        const LAND: &str = "60000000-0000-0000-0000-000000000007";
        const CLOUD: &str = "60000000-0000-0000-0000-000000000008";
        const EQUIPMENT: &str = "60000000-0000-0000-0000-000000000009";
        const COLORLESS_SPELL: &str = "60000000-0000-0000-0000-00000000000a";

        let defs = vec![
            w8_base_card(ALLY, "Ally Creature", vec![CardType::Creature], vec!["Ally"], vec![ManaColor::White], false, Some(2)),
            w8_base_card(ELEMENTAL, "Elemental", vec![CardType::Creature], vec!["Elemental"], vec![ManaColor::Red], false, Some(3)),
            w8_base_card(COLORLESS_PERM, "Echoes Permanent", vec![CardType::Enchantment], vec![], vec![], false, None),
            w8_base_card(COLORED_SPELL, "Colored Instant", vec![CardType::Instant], vec![], vec![ManaColor::Blue], false, None),
            w8_base_card(SHAMAN, "Shaman", vec![CardType::Creature], vec!["Shaman"], vec![ManaColor::Red], false, Some(1)),
            w8_base_card(WIZARD, "Wizard", vec![CardType::Creature], vec!["Wizard"], vec![ManaColor::Blue], false, Some(1)),
            w8_base_card(LAND, "Forest", vec![CardType::Land], vec!["Forest"], vec![], false, None),
            w8_base_card(CLOUD, "Cloud", vec![CardType::Creature], vec!["Human", "Soldier"], vec![ManaColor::White], true, Some(2)),
            w8_base_card(EQUIPMENT, "Sword", vec![CardType::Artifact], vec!["Equipment"], vec![], false, None),
            w8_base_card(COLORLESS_SPELL, "Eldrazi Instant", vec![CardType::Instant], vec![], vec![], false, None),
        ];
        let catalog = fixture_catalog_v6(defs.clone()).unwrap();
        let catalog_v3 = fixture_catalog(defs).unwrap();

        let mut state = w8_state(
            &catalog,
            vec![
                (ALLY, A, Zone::Battlefield),
                (ALLY, B, Zone::Battlefield),
                (ELEMENTAL, A, Zone::Battlefield),
                (ELEMENTAL, A, Zone::Battlefield),
                (COLORLESS_PERM, A, Zone::Battlefield),
                (COLORLESS_PERM, A, Zone::Battlefield),
                (COLORLESS_SPELL, A, Zone::Stack),
                (COLORED_SPELL, A, Zone::Stack),
                (SHAMAN, A, Zone::Battlefield),
                (WIZARD, A, Zone::Battlefield),
                (WIZARD, A, Zone::Battlefield),
                (LAND, B, Zone::Battlefield),
                (CLOUD, A, Zone::Battlefield),
                (EQUIPMENT, A, Zone::Battlefield),
            ],
        );

        let ally_a = state.battlefield().find(|c| c.definition == ALLY && c.controller == A).unwrap().reference();
        let ally_b = state.battlefield().find(|c| c.definition == ALLY && c.controller == B).unwrap().reference();
        let elems: Vec<_> = state.battlefield().filter(|c| c.definition == ELEMENTAL).map(|c| c.reference()).collect();
        let (elem_1, elem_2) = (elems[0], elems[1]);
        let echoes: Vec<_> = state.battlefield().filter(|c| c.definition == COLORLESS_PERM).map(|c| c.reference()).collect();
        let (echoes_1, echoes_2) = (echoes[0], echoes[1]);
        let colorless_spell = state
            .cards()
            .find(|card| {
                card.zone == Zone::Stack
                    && card.controller == A
                    && card.definition == COLORLESS_SPELL
            })
            .unwrap()
            .reference();
        let colored_spell = state
            .cards()
            .find(|card| {
                card.zone == Zone::Stack
                    && card.controller == A
                    && card.definition == COLORED_SPELL
            })
            .unwrap()
            .reference();
        let shaman = state.battlefield().find(|c| c.definition == SHAMAN).unwrap().reference();
        let wizards: Vec<_> = state.battlefield().filter(|c| c.definition == WIZARD).map(|c| c.reference()).collect();
        let (wiz_1, wiz_2) = (wizards[0], wizards[1]);
        let opp_land = state.battlefield().find(|c| c.definition == LAND).unwrap().reference();
        let cloud = state.battlefield().find(|c| c.definition == CLOUD).unwrap().reference();
        let equip = state.battlefield().find(|c| c.definition == EQUIPMENT).unwrap().reference();

        let (land_evt, land_ctx) = w8_emit_entry(&mut state, &catalog, opp_land);
        let (ally_evt, ally_ctx) = w8_emit_entry(&mut state, &catalog, ally_a);

        // Katara, the Fearless (SourceSubtype: "ally")
        let katara = TriggerMultiplierRuleV2 {
            rule: TriggerMultiplierPredicateV2::SourceSubtype,
            subtype: Some("ally".into()),
            required_faction: None,
        };
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(ally_a, A, ALLY), ally_evt, ally_ctx, &[(ally_a, &katara)]).unwrap(), 1);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(shaman, A, SHAMAN), ally_evt, ally_ctx, &[(ally_a, &katara)]).unwrap(), 0);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(ally_b, B, ALLY), ally_evt, ally_ctx, &[(ally_a, &katara)]).unwrap(), 0);

        // Twinflame Travelers (AnotherSourceSubtype: "elemental")
        let twinflame = TriggerMultiplierRuleV2 {
            rule: TriggerMultiplierPredicateV2::AnotherSourceSubtype,
            subtype: Some("elemental".into()),
            required_faction: None,
        };
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(elem_1, A, ELEMENTAL), ally_evt, ally_ctx, &[(elem_1, &twinflame)]).unwrap(), 0);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(elem_2, A, ELEMENTAL), ally_evt, ally_ctx, &[(elem_1, &twinflame)]).unwrap(), 1);

        // Echoes of Eternity (ColorlessSpellOrAnotherPermanent)
        let echoes_rule = TriggerMultiplierRuleV2 {
            rule: TriggerMultiplierPredicateV2::ColorlessSpellOrAnotherPermanent,
            subtype: None,
            required_faction: None,
        };
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(echoes_1, A, COLORLESS_PERM), ally_evt, ally_ctx, &[(echoes_1, &echoes_rule)]).unwrap(), 0);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(echoes_2, A, COLORLESS_PERM), ally_evt, ally_ctx, &[(echoes_1, &echoes_rule)]).unwrap(), 1);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(colorless_spell, A, COLORLESS_SPELL), ally_evt, TriggerContext::Cast { spell: colorless_spell, caster: A }, &[(echoes_1, &echoes_rule)]).unwrap(), 1);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(colored_spell, A, COLORED_SPELL), ally_evt, TriggerContext::Cast { spell: colored_spell, caster: A }, &[(echoes_1, &echoes_rule)]).unwrap(), 0);

        // Harmonic Prodigy (ShamanOrAnotherWizard)
        let prodigy = TriggerMultiplierRuleV2 {
            rule: TriggerMultiplierPredicateV2::ShamanOrAnotherWizard,
            subtype: None,
            required_faction: None,
        };
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(shaman, A, SHAMAN), ally_evt, ally_ctx, &[(wiz_1, &prodigy)]).unwrap(), 1);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(wiz_1, A, WIZARD), ally_evt, ally_ctx, &[(wiz_1, &prodigy)]).unwrap(), 0);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(wiz_2, A, WIZARD), ally_evt, ally_ctx, &[(wiz_1, &prodigy)]).unwrap(), 1);

        // Ancient Greenwarden (LandEnters) â€” including opponent's land causing A's permanent trigger.
        let greenwarden = TriggerMultiplierRuleV2 {
            rule: TriggerMultiplierPredicateV2::LandEnters,
            subtype: None,
            required_faction: None,
        };
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(ally_a, A, ALLY), land_evt, land_ctx, &[(echoes_1, &greenwarden)]).unwrap(), 1);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(ally_a, A, ALLY), ally_evt, ally_ctx, &[(echoes_1, &greenwarden)]).unwrap(), 0);

        // Cloud, Midgar Mercenary (EquippedSourceOrAttachedEquipment)
        let cloud_rule = TriggerMultiplierRuleV2 {
            rule: TriggerMultiplierPredicateV2::EquippedSourceOrAttachedEquipment,
            subtype: None,
            required_faction: None,
        };
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(cloud, A, CLOUD), ally_evt, ally_ctx, &[(cloud, &cloud_rule)]).unwrap(), 0);
        state.attach_to_object(equip, cloud).unwrap();
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(cloud, A, CLOUD), ally_evt, ally_ctx, &[(cloud, &cloud_rule)]).unwrap(), 1);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(equip, A, EQUIPMENT), ally_evt, ally_ctx, &[(cloud, &cloud_rule)]).unwrap(), 1);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(ally_a, A, ALLY), ally_evt, ally_ctx, &[(cloud, &cloud_rule)]).unwrap(), 0);

        // Windcrag Siege (Mardu faction gate fails closed until designation exists on State).
        let windcrag = TriggerMultiplierRuleV2 {
            rule: TriggerMultiplierPredicateV2::CreatureAttacks,
            subtype: None,
            required_faction: Some(TriggerMultiplierFaction::Mardu),
        };
        let ally_a_facts = current_characteristics(&state, &catalog, ally_a).unwrap().unwrap();
        let atk_evt = emit(
            &mut state,
            EventKind::Combat(CombatEvent::AttackersDeclared {
                player: A,
                attackers: Vec::new(),
                declaration: Some(AttackDeclaration {
                    active: A,
                    members: vec![DeclaredAttack {
                        attached_attack_sources: Vec::new(),
                        facts: ally_a_facts,
                        recipient: AttackRecipient::Player(B),
                        commander: None,
                        token: None,
                        equipment: Vec::new(),
                        had_counter: false,
                        saddled: false,
                    }],
                }),
            }),
        )
        .unwrap();
        assert_eq!(
            trigger_multiplier_v2_additional(
                &state,
                &catalog,
                &w8_spec(ally_a, A, ALLY),
                atk_evt,
                TriggerContext::Attack {
                    declaration: atk_evt,
                    member: 0,
                    attacker: ally_a,
                    recipient: AttackRecipient::Player(B),
                },
                &[(echoes_1, &windcrag)],
            )
            .unwrap(),
            0
        );

        // Additive stacking + schema v3 gate + phased-out guard.
        assert_eq!(
            trigger_multiplier_v2_additional(
                &state,
                &catalog,
                &w8_spec(ally_a, A, ALLY),
                land_evt,
                land_ctx,
                &[(ally_a, &katara), (echoes_1, &greenwarden)],
            )
            .unwrap(),
            2
        );
        assert_eq!(
            trigger_multiplier_v2_additional(
                &state,
                &catalog_v3,
                &w8_spec(ally_a, A, ALLY),
                land_evt,
                land_ctx,
                &[(ally_a, &katara)],
            )
            .unwrap(),
            0
        );
        state.object_mut(echoes_1).unwrap().phased_out = true;
        assert_eq!(
            trigger_multiplier_v2_additional(
                &state,
                &catalog,
                &w8_spec(ally_a, A, ALLY),
                land_evt,
                land_ctx,
                &[(ally_a, &katara), (echoes_1, &greenwarden)],
            )
            .unwrap(),
            1
        );
    }

    #[test]
    fn trigger_multiplier_v2_covers_remaining_event_rules() {
        use crate::game::artifacts::{
            ManaColor, TriggerMultiplierPredicateV2, TriggerMultiplierRuleV2, fixture_catalog_v6,
        };

        const A: SeatId = SeatId(0);
        const B: SeatId = SeatId(1);
        const LEGEND_CREATURE: &str = "61000000-0000-0000-0000-000000000001";
        const ARTIFACT: &str = "61000000-0000-0000-0000-000000000002";
        const NINJA: &str = "61000000-0000-0000-0000-000000000003";
        const WIZARD: &str = "61000000-0000-0000-0000-000000000004";
        const BIRD: &str = "61000000-0000-0000-0000-000000000005";
        const BIG_BEAR: &str = "61000000-0000-0000-0000-000000000006";
        const SORCERY: &str = "61000000-0000-0000-0000-000000000007";
        const ENCHANTMENT: &str = "61000000-0000-0000-0000-000000000008";

        let catalog = fixture_catalog_v6(vec![
            w8_base_card(LEGEND_CREATURE, "Legend", vec![CardType::Creature], vec!["Human"], vec![ManaColor::White], true, Some(2)),
            w8_base_card(ARTIFACT, "Relic", vec![CardType::Artifact], vec![], vec![], false, None),
            w8_base_card(NINJA, "Ninja", vec![CardType::Creature], vec!["Ninja"], vec![ManaColor::Blue], false, Some(2)),
            w8_base_card(WIZARD, "Wizard", vec![CardType::Creature], vec!["Wizard"], vec![ManaColor::Blue], false, Some(1)),
            w8_base_card(BIRD, "Bird", vec![CardType::Creature], vec!["Bird"], vec![ManaColor::Green], false, Some(1)),
            w8_base_card(BIG_BEAR, "Big Bear", vec![CardType::Creature], vec!["Bear"], vec![ManaColor::Green], false, Some(4)),
            w8_base_card(SORCERY, "Ponder", vec![CardType::Sorcery], vec![], vec![ManaColor::Blue], false, None),
            w8_base_card(ENCHANTMENT, "Plain Enchant", vec![CardType::Enchantment], vec![], vec![ManaColor::White], false, None),
        ])
        .unwrap();

        let mut state = w8_state(
            &catalog,
            vec![
                (LEGEND_CREATURE, A, Zone::Battlefield),
                (ARTIFACT, A, Zone::Battlefield),
                (NINJA, A, Zone::Battlefield),
                (WIZARD, A, Zone::Battlefield),
                (WIZARD, B, Zone::Battlefield),
                (BIRD, A, Zone::Battlefield),
                (BIG_BEAR, B, Zone::Battlefield),
                (SORCERY, A, Zone::Stack),
                (ENCHANTMENT, A, Zone::Battlefield),
            ],
        );

        let legend = state.battlefield().find(|c| c.definition == LEGEND_CREATURE).unwrap().reference();
        let artifact = state.battlefield().find(|c| c.definition == ARTIFACT).unwrap().reference();
        let ninja = state.battlefield().find(|c| c.definition == NINJA).unwrap().reference();
        let wiz_a = state.battlefield().find(|c| c.definition == WIZARD && c.controller == A).unwrap().reference();
        let wiz_b = state.battlefield().find(|c| c.definition == WIZARD && c.controller == B).unwrap().reference();
        let bird = state.battlefield().find(|c| c.definition == BIRD).unwrap().reference();
        let bear_b = state.battlefield().find(|c| c.definition == BIG_BEAR).unwrap().reference();
        let ench = state.battlefield().find(|c| c.definition == ENCHANTMENT).unwrap().reference();
        let sorcery = state
            .cards()
            .find(|card| {
                card.zone == Zone::Stack && card.controller == A && card.definition == SORCERY
            })
            .unwrap()
            .reference();

        let spec_a = w8_spec(ench, A, ENCHANTMENT);
        let mult_rule = |rule, subtype: Option<&str>| TriggerMultiplierRuleV2 {
            rule,
            subtype: subtype.map(Into::into),
            required_faction: None,
        };

        // CreatureDies (Teysa / Drivnod)
        let dies_evt = w8_emit_departure(&mut state, &catalog, bear_b, Zone::Graveyard);
        let ench_dies = w8_emit_departure(&mut state, &catalog, ench, Zone::Graveyard);
        let teysa = mult_rule(TriggerMultiplierPredicateV2::CreatureDies, None);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(legend, A, LEGEND_CREATURE), dies_evt, TriggerContext::None, &[(artifact, &teysa)]).unwrap(), 1);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(legend, A, LEGEND_CREATURE), ench_dies, TriggerContext::None, &[(artifact, &teysa)]).unwrap(), 0);

        // LegendaryOrArtifactEntersLeaves (Gandalf the White)
        let (art_etb, art_ctx) = w8_emit_entry(&mut state, &catalog, artifact);
        let leg_ltb = w8_emit_departure(&mut state, &catalog, legend, Zone::Exile);
        let gandalf = mult_rule(TriggerMultiplierPredicateV2::LegendaryOrArtifactEntersLeaves, None);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &spec_a, art_etb, art_ctx, &[(artifact, &gandalf)]).unwrap(), 1);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &spec_a, leg_ltb, TriggerContext::None, &[(artifact, &gandalf)]).unwrap(), 1);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &spec_a, ench_dies, TriggerContext::None, &[(artifact, &gandalf)]).unwrap(), 0);

        // EnteringSubtype (Naban) & ControlledEnteringLandOrSubtype (Traveling Chocobo)
        let (wiz_a_etb, wiz_a_ctx) = w8_emit_entry(&mut state, &catalog, wiz_a);
        let (wiz_b_etb, wiz_b_ctx) = w8_emit_entry(&mut state, &catalog, wiz_b);
        let (bird_etb, bird_ctx) = w8_emit_entry(&mut state, &catalog, bird);
        let naban = mult_rule(TriggerMultiplierPredicateV2::EnteringSubtype, Some("wizard"));
        let chocobo = mult_rule(TriggerMultiplierPredicateV2::ControlledEnteringLandOrSubtype, Some("bird"));
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &spec_a, wiz_a_etb, wiz_a_ctx, &[(artifact, &naban)]).unwrap(), 1);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &spec_a, wiz_b_etb, wiz_b_ctx, &[(artifact, &naban)]).unwrap(), 0);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &spec_a, bird_etb, bird_ctx, &[(artifact, &chocobo)]).unwrap(), 1);

        // Isshin vs Wulfgar
        let bear_b_facts = current_characteristics(&state, &catalog, bear_b).unwrap().unwrap();
        let opp_atk = emit(
            &mut state,
            EventKind::Combat(CombatEvent::AttackersDeclared {
                player: B,
                attackers: Vec::new(),
                declaration: Some(AttackDeclaration {
                    active: B,
                    members: vec![DeclaredAttack {
                        attached_attack_sources: Vec::new(),
                        facts: bear_b_facts,
                        recipient: AttackRecipient::Player(A),
                        commander: None,
                        token: None,
                        equipment: Vec::new(),
                        had_counter: false,
                        saddled: false,
                    }],
                }),
            }),
        )
        .unwrap();
        let isshin = mult_rule(TriggerMultiplierPredicateV2::CreatureAttacks, None);
        let wulfgar = mult_rule(TriggerMultiplierPredicateV2::ControlledCreatureAttacks, None);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &spec_a, opp_atk, TriggerContext::None, &[(artifact, &isshin)]).unwrap(), 1);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &spec_a, opp_atk, TriggerContext::None, &[(artifact, &wulfgar)]).unwrap(), 0);

        // Felix Five-Boots (ControlledCombatDamagePlayer)
        let dmg_evt = emit(
            &mut state,
            EventKind::Damage {
                source: DamageSource {
                    object: Some(ninja),
                    controller: A,
                    keywords: super::super::DamageKeywords::default(),
                    colors: super::super::SourceColors::default(),
                    protection_creature: Some(true),
                },
                target: DamageTarget::Player(B),
                attempted: 2,
                dealt: 2,
                combat: true,
                assigned_target: None,
                combat_source: None,
                affected: Some(B),
                equipment: Vec::new(),
            },
        )
        .unwrap();
        let felix = mult_rule(TriggerMultiplierPredicateV2::ControlledCombatDamagePlayer, None);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &spec_a, dmg_evt, TriggerContext::Damage { event: dmg_evt }, &[(artifact, &felix)]).unwrap(), 1);

        // Veyran (CastOrCopyInstantSorcery) & Krang (PlayerDrawsCard)
        let sorcery_facts = current_characteristics(&state, &catalog, sorcery).unwrap();
        let cast_evt = emit(
            &mut state,
            EventKind::SpellCast {
                seat: A,
                source: sorcery,
                origin: Zone::Hand,
                ability: format!("{SORCERY}:fixture:spell"),
                targets: Vec::new(),
                spent: [0; 6],
                spent_sources: Vec::new(),
                kicker_paid: false,
                warped: false,
                evoked: false,
                offering: None,
                announced_x: None,
                addons: Vec::new(),
                default_destination: None,
                facts: sorcery_facts,
            },
        )
        .unwrap();
        let veyran = mult_rule(TriggerMultiplierPredicateV2::CastOrCopyInstantSorcery, None);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &spec_a, cast_evt, TriggerContext::Cast { spell: sorcery, caster: A }, &[(artifact, &veyran)]).unwrap(), 1);
        let draw_evt = emit(&mut state, EventKind::CardDrawn { seat: B, facts: None }).unwrap();
        let krang = mult_rule(TriggerMultiplierPredicateV2::PlayerDrawsCard, None);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &spec_a, draw_evt, TriggerContext::Draw { event: draw_evt }, &[(artifact, &krang)]).unwrap(), 1);

        // Annie Joins Up, Delney, Splinter
        let annie = mult_rule(TriggerMultiplierPredicateV2::LegendaryCreatureSource, None);
        let delney = mult_rule(TriggerMultiplierPredicateV2::PowerAtMostTwoCreatureSource, None);
        let splinter = mult_rule(TriggerMultiplierPredicateV2::NinjaCreatureSource, None);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(legend, A, LEGEND_CREATURE), draw_evt, TriggerContext::None, &[(artifact, &annie)]).unwrap(), 1);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(ninja, A, NINJA), draw_evt, TriggerContext::None, &[(artifact, &annie)]).unwrap(), 0);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(ninja, A, NINJA), draw_evt, TriggerContext::None, &[(artifact, &delney), (artifact, &splinter)]).unwrap(), 2);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(legend, A, LEGEND_CREATURE), draw_evt, TriggerContext::None, &[(artifact, &splinter)]).unwrap(), 0);
    }

    #[test]
    fn trigger_prohibition_blocks_suppresses_etb_ltb_and_dies_rules() {
        use crate::game::artifacts::{
            ManaColor, TriggerProhibitionKind, TriggerProhibitionRule, fixture_catalog,
            fixture_catalog_v6,
        };

        const A: SeatId = SeatId(0);
        const B: SeatId = SeatId(1);
        const CREATURE: &str = "62000000-0000-0000-0000-000000000001";
        const ARTIFACT: &str = "62000000-0000-0000-0000-000000000002";
        const ENCHANTMENT: &str = "62000000-0000-0000-0000-000000000003";
        const PROHIBITOR: &str = "62000000-0000-0000-0000-000000000004";
        const STACK_SPELL: &str = "62000000-0000-0000-0000-000000000005";

        let defs = vec![
            w8_base_card(CREATURE, "Creature", vec![CardType::Creature], vec!["Bear"], vec![ManaColor::Green], false, Some(2)),
            w8_base_card(ARTIFACT, "Artifact", vec![CardType::Artifact], vec![], vec![], false, None),
            w8_base_card(ENCHANTMENT, "Enchantment", vec![CardType::Enchantment], vec![], vec![ManaColor::White], false, None),
            w8_base_card(PROHIBITOR, "Prohibitor", vec![CardType::Artifact], vec![], vec![], false, None),
            w8_base_card(STACK_SPELL, "Spell", vec![CardType::Instant], vec![], vec![ManaColor::Blue], false, None),
        ];
        let catalog = fixture_catalog_v6(defs.clone()).unwrap();
        let catalog_v3 = fixture_catalog(defs).unwrap();

        let mut state = w8_state(
            &catalog,
            vec![
                (PROHIBITOR, A, Zone::Battlefield),
                (CREATURE, A, Zone::Battlefield),
                (CREATURE, B, Zone::Battlefield),
                (ARTIFACT, A, Zone::Battlefield),
                (ENCHANTMENT, B, Zone::Battlefield),
                (STACK_SPELL, B, Zone::Stack),
            ],
        );
        let prohibitor = state.battlefield().find(|c| c.definition == PROHIBITOR).unwrap().reference();
        let creature_a = state.battlefield().find(|c| c.definition == CREATURE && c.controller == A).unwrap().reference();
        let creature_b = state.battlefield().find(|c| c.definition == CREATURE && c.controller == B).unwrap().reference();
        let artifact = state.battlefield().find(|c| c.definition == ARTIFACT).unwrap().reference();
        let ench_b = state.battlefield().find(|c| c.definition == ENCHANTMENT).unwrap().reference();
        let spell_b = state
            .cards()
            .find(|card| {
                card.zone == Zone::Stack && card.controller == B && card.definition == STACK_SPELL
            })
            .unwrap()
            .reference();

        let (cr_etb, cr_ctx) = w8_emit_entry(&mut state, &catalog, creature_b);
        let (art_etb, art_ctx) = w8_emit_entry(&mut state, &catalog, artifact);
        let (ench_etb, ench_ctx) = w8_emit_entry(&mut state, &catalog, ench_b);
        let cr_dies = w8_emit_departure(&mut state, &catalog, creature_b, Zone::Graveyard);
        let ench_dies = w8_emit_departure(&mut state, &catalog, ench_b, Zone::Graveyard);

        let torpor_orb = TriggerProhibitionRule { rule: TriggerProhibitionKind::PreventCreatureEnters };
        let doorkeeper = TriggerProhibitionRule { rule: TriggerProhibitionKind::PreventArtifactCreatureEnters };
        let hushbringer = TriggerProhibitionRule { rule: TriggerProhibitionKind::PreventCreatureEntersDies };
        let elesh_norn = TriggerProhibitionRule { rule: TriggerProhibitionKind::PreventOpponentPermanentEnters };

        // Torpor Orb / Hushwing Gryff / Tocatli Honor Guard
        assert!(trigger_prohibition_blocks(&state, &catalog, &w8_spec(creature_a, A, CREATURE), cr_etb, cr_ctx, &[(prohibitor, &torpor_orb)]));
        assert!(!trigger_prohibition_blocks(&state, &catalog, &w8_spec(creature_a, A, CREATURE), art_etb, art_ctx, &[(prohibitor, &torpor_orb)]));
        assert!(!trigger_prohibition_blocks(&state, &catalog, &w8_spec(creature_a, A, CREATURE), cr_dies, TriggerContext::None, &[(prohibitor, &torpor_orb)]));

        // Doorkeeper Thrull / Karn, Argent Defender
        assert!(trigger_prohibition_blocks(&state, &catalog, &w8_spec(creature_a, A, CREATURE), art_etb, art_ctx, &[(prohibitor, &doorkeeper)]));
        assert!(trigger_prohibition_blocks(&state, &catalog, &w8_spec(creature_a, A, CREATURE), cr_etb, cr_ctx, &[(prohibitor, &doorkeeper)]));
        assert!(!trigger_prohibition_blocks(&state, &catalog, &w8_spec(creature_a, A, CREATURE), ench_etb, ench_ctx, &[(prohibitor, &doorkeeper)]));

        // Hushbringer
        assert!(trigger_prohibition_blocks(&state, &catalog, &w8_spec(creature_a, A, CREATURE), cr_etb, cr_ctx, &[(prohibitor, &hushbringer)]));
        assert!(trigger_prohibition_blocks(&state, &catalog, &w8_spec(creature_a, A, CREATURE), cr_dies, TriggerContext::None, &[(prohibitor, &hushbringer)]));
        assert!(!trigger_prohibition_blocks(&state, &catalog, &w8_spec(creature_a, A, CREATURE), ench_dies, TriggerContext::None, &[(prohibitor, &hushbringer)]));

        // Elesh Norn, Mother of Machines
        assert!(trigger_prohibition_blocks(&state, &catalog, &w8_spec(ench_b, B, ENCHANTMENT), ench_etb, ench_ctx, &[(prohibitor, &elesh_norn)]));
        assert!(!trigger_prohibition_blocks(&state, &catalog, &w8_spec(creature_a, A, CREATURE), ench_etb, ench_ctx, &[(prohibitor, &elesh_norn)]));
        assert!(!trigger_prohibition_blocks(&state, &catalog, &w8_spec(spell_b, B, STACK_SPELL), ench_etb, ench_ctx, &[(prohibitor, &elesh_norn)]));
        assert!(!trigger_prohibition_blocks(&state, &catalog, &w8_spec(ench_b, B, ENCHANTMENT), cr_dies, TriggerContext::None, &[(prohibitor, &elesh_norn)]));

        // Schema v3 gate and phased-out guard
        assert!(!trigger_prohibition_blocks(&state, &catalog_v3, &w8_spec(creature_a, A, CREATURE), cr_etb, cr_ctx, &[(prohibitor, &torpor_orb)]));
        state.object_mut(prohibitor).unwrap().phased_out = true;
        assert!(!trigger_prohibition_blocks(&state, &catalog, &w8_spec(creature_a, A, CREATURE), cr_etb, cr_ctx, &[(prohibitor, &torpor_orb)]));
    }

    #[test]
    fn damage_received_attachment_receipt_survives_reattachment_and_restore() {
        use crate::game::artifacts::{
            DamageDealtFilter, DamageRecipientFilter, fixture_ability, fixture_catalog_v6,
        };
        use crate::game::events::{
            DamageProgress, DamageProposal, DamageSource, commit_damage_with_catalog,
            prepare_damage_with_catalog,
        };

        let [alice, bob] = [SeatId(0), SeatId(1)];
        let attachment = "62000000-0000-0000-0000-000000000005";
        let first = "62000000-0000-0000-0000-000000000006";
        let second = "62000000-0000-0000-0000-000000000007";
        let dealer = "62000000-0000-0000-0000-000000000008";
        let mut equipment = w8_base_card(
            attachment, "Attached observer", vec![CardType::Artifact], vec!["Equipment"],
            vec![], false, None,
        );
        equipment.abilities.push(fixture_ability(
            format!("{attachment}:damage_received"),
            AbilityKind::Triggered {
                event: TriggerEvent::DamageDealtFiltered {
                    filter: DamageDealtFilter {
                        recipient: DamageRecipientFilter::SourceAttachedCreature,
                        ..DamageDealtFilter::default()
                    },
                    batch: false, limit: None, intervening: None,
                },
            },
            vec![],
            vec![Operation::DestroyEventObject {
                ref_kind: crate::game::artifacts::instruction::EventObjectRef::DamagedPermanent,
                regeneration: crate::game::artifacts::recipient::RegenerationPolicy::Allowed,
            }],
        ));
        let creature = |id, name| w8_base_card(
            id, name, vec![CardType::Creature], vec![], vec![], false, Some(4),
        );
        let catalog = fixture_catalog_v6(vec![
            equipment, creature(first, "First wearer"), creature(second, "Second wearer"),
            creature(dealer, "Dealer"),
        ]).unwrap();
        let mut state = w8_state(&catalog, vec![
            (attachment, alice, Zone::Battlefield), (first, alice, Zone::Battlefield),
            (second, alice, Zone::Battlefield), (dealer, bob, Zone::Battlefield),
        ]);
        super::super::enable_event_time(&mut state).unwrap();
        let object = |id: &str| state.battlefield().find(|card| card.definition == id).unwrap().reference();
        let [attachment, first, second, dealer] = [object(attachment), object(first), object(second), object(dealer)];
        let damage = |state: &mut State, sender, seat, subject, amount| {
            let DamageProgress::Complete(draft) = prepare_damage_with_catalog(state, &catalog, vec![
                DamageProposal {
                    source: DamageSource {
                        object: Some(sender), controller: seat, keywords: Default::default(),
                        colors: Default::default(), protection_creature: Some(true),
                    },
                    target: DamageTarget::Object(subject), amount, combat: false,
                }
            ]).unwrap() else { panic!("fixture has no damage modifier"); };
            commit_damage_with_catalog(state, &catalog, draft).unwrap();
        };
        state.attach_to_object(attachment, first).unwrap();
        damage(&mut state, first, alice, second, 1);
        assert!(!has_waiting_triggers(&state));
        damage(&mut state, dealer, bob, first, 1);
        let waiting = super::super::triggers::waiting_triggers_for_source(&state, attachment);
        assert_eq!(waiting.len(), 1);
        let cause = waiting[0].cause;
        assert!(matches!(super::event_kind_at(&state, cause),
            Some(EventKind::Damage { source, target: DamageTarget::Object(target), .. })
            if source.object == Some(dealer) && *target == first));

        state.attach_to_object(attachment, second).unwrap();
        damage(&mut state, dealer, bob, first, 1);
        assert_eq!(super::super::triggers::waiting_triggers_for_source(&state, attachment).len(), 1);
        let saved = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        let restored = serde_json::from_slice::<crate::game::state::Snapshot>(&saved)
            .unwrap().restore(&catalog).unwrap();
        validate_waiting_trigger_receipts(&restored, &catalog).unwrap();
        let mut forged = waiting[0].clone();
        forged.cause = EventId(cause.0 + 1);
        assert!(validate_trigger_receipt(&restored, &catalog, &forged).is_err());
    }

    #[test]
    fn damage_dealt_filtered_batch_deduplicates_per_event_group() {
        use crate::game::artifacts::{
            DamageDealtFilter, DamageRecipientFilter, DamageSourceRelation, ManaColor,
            fixture_catalog_v6,
        };

        const A: SeatId = SeatId(0);
        const B: SeatId = SeatId(1);
        const C: SeatId = SeatId(2);
        const OBSERVER_PER_TARGET: &str = "62000000-0000-0000-0000-000000000001";
        const OBSERVER_BATCH: &str = "62000000-0000-0000-0000-000000000002";
        const DEALER: &str = "62000000-0000-0000-0000-000000000003";
        const HIT_PLAYER: &str = "62000000-0000-0000-0000-000000000004";

        let make_observer = |id: &str, name: &str, batch: bool| {
            let mut def = w8_base_card(
                id,
                name,
                vec![CardType::Enchantment],
                vec![],
                vec![ManaColor::Red],
                false,
                None,
            );
            def.abilities.push(AbilityDefinition {
                id: format!("{id}:damage_trigger"),
                kind: AbilityKind::Triggered {
                    event: TriggerEvent::DamageDealtFiltered {
                        filter: DamageDealtFilter {
                            combat_only: None,
                            source_relation: DamageSourceRelation::ControlledBySourceController,
                            source_predicate: None,
                            recipient: DamageRecipientFilter::Player,
                                                    ..DamageDealtFilter::default()
                        },
                        batch,
                        limit: None,
                        intervening: None,
                    },
                },
                targets: Vec::new(),
                instructions: vec![Operation::Draw { amount: 1 }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            });
            def
        };

        use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
        use crate::game::artifacts::object_predicate::{ControllerSeatBinding, ObjectPredicate};
        use crate::game::artifacts::recipient::RegenerationPolicy;

        let mut hit_player = make_observer(HIT_PLAYER, "Per Hit Player", true);
        let ability = hit_player.abilities.last_mut().unwrap();
        ability.target_groups = vec![TargetGroup::new(
            TargetGroupId(0),
            crate::game::artifacts::TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller_seat: Some(ControllerSeatBinding::TargetPlayer),
                    types_any: vec![CardType::Artifact, CardType::Enchantment],
                    ..Default::default()
                },
            },
            TargetCount::up_to(1),
        )];
        ability.instructions = vec![Operation::DestroyTargets {
            targets: vec![],
            regeneration: RegenerationPolicy::Allowed,
            announced_target_count: true,
        }];

        let catalog = fixture_catalog_v6(vec![
            make_observer(OBSERVER_PER_TARGET, "Per Target", false),
            make_observer(OBSERVER_BATCH, "Per Batch", true),
            hit_player,
            w8_base_card(
                DEALER,
                "Dealer",
                vec![CardType::Creature],
                vec!["Wizard"],
                vec![ManaColor::Red],
                false,
                Some(2),
            ),
        ])
        .unwrap();

        let mut state = w8_state(
            &catalog,
            vec![
                (OBSERVER_PER_TARGET, A, Zone::Battlefield),
                (OBSERVER_BATCH, A, Zone::Battlefield),
                (HIT_PLAYER, A, Zone::Battlefield),
                (DEALER, A, Zone::Battlefield),
            ],
        );
        let obs_per = state
            .battlefield()
            .find(|c| c.definition == OBSERVER_PER_TARGET)
            .unwrap()
            .reference();
        let obs_batch = state
            .battlefield()
            .find(|c| c.definition == OBSERVER_BATCH)
            .unwrap()
            .reference();
        let dealer = state
            .battlefield()
            .find(|c| c.definition == DEALER)
            .unwrap()
            .reference();

        let obs_hit_player = state.battlefield().find(|c| c.definition == HIT_PLAYER)
            .unwrap().reference();

        let make_damage = |state: &mut State, cause: EventId, target: DamageTarget| {
            emit_caused(
                state,
                cause,
                EventKind::Damage {
                    source: DamageSource {
                        object: Some(dealer),
                        controller: A,
                        keywords: super::super::DamageKeywords::default(),
                        colors: super::super::SourceColors::default(),
                        protection_creature: Some(true),
                    },
                    target,
                    attempted: 2,
                    dealt: 2,
                    combat: true,
                    assigned_target: None,
                    combat_source: None,
                    affected: Some(match target {
                        DamageTarget::Player(seat) => seat,
                        DamageTarget::Object(obj) => state.object(obj).unwrap().controller,
                    }),
                    equipment: Vec::new(),
                },
            )
            .unwrap()
        };

        // First batch: non-matching creature hit followed by two player hits.
        let batch_1 = emit(&mut state, EventKind::LifeChanged { seat: B, delta: 0 }).unwrap();
        let dmg_creature = make_damage(&mut state, batch_1, DamageTarget::Object(dealer));
        discover_dealt(&mut state, &catalog, dmg_creature, DamageTarget::Object(dealer), true)
            .unwrap();
        let dmg_b = make_damage(&mut state, batch_1, DamageTarget::Player(B));
        discover_dealt(&mut state, &catalog, dmg_b, DamageTarget::Player(B), true).unwrap();
        let dmg_c = make_damage(&mut state, batch_1, DamageTarget::Player(C));
        discover_dealt(&mut state, &catalog, dmg_c, DamageTarget::Player(C), true).unwrap();

        let count_for = |state: &State, source: ObjectRef| {
            state
                .events
                .triggers
                .waiting()
                .filter(|t| t.source == Some(source))
                .count()
        };
        assert_eq!(count_for(&state, obs_per), 2);
        assert_eq!(count_for(&state, obs_batch), 1);
        assert_eq!(count_for(&state, obs_hit_player), 2);

        let same_player = make_damage(&mut state, batch_1, DamageTarget::Player(B));
        discover_dealt(&mut state, &catalog, same_player, DamageTarget::Player(B), true).unwrap();
        assert_eq!(count_for(&state, obs_hit_player), 2);

        // Second separate batch: triggers batch observer again.
        let batch_2 = emit(&mut state, EventKind::LifeChanged { seat: C, delta: 0 }).unwrap();
        let dmg_b2 = make_damage(&mut state, batch_2, DamageTarget::Player(B));
        discover_dealt(&mut state, &catalog, dmg_b2, DamageTarget::Player(B), true).unwrap();

        assert_eq!(count_for(&state, obs_per), 4);
        assert_eq!(count_for(&state, obs_batch), 2);
        assert_eq!(count_for(&state, obs_hit_player), 3);
    }

    #[test]
    fn committed_crime_filters_actor_turn_and_exact_source_roster() {
        use crate::game::artifacts::trigger::PlayerRelation;
        let a = SeatId(0);
        let b = SeatId(1);
        let mut observed = Observer { source: obj(1, 1), controller: a, owner: b, zone: Zone::Battlefield };
        let mut rule = sub(Timing::CommittedCrime {
            actor: PlayerRelation::Controller, during_controller_turn: true,
        });
        assert!(crime_matches(&rule, observed, a, Some(a)));
        assert!(!crime_matches(&rule, observed, a, Some(b)));
        assert!(!crime_matches(&rule, observed, b, Some(a)));
        observed.zone = Zone::Graveyard;
        assert!(!crime_matches(&rule, observed, a, Some(a)));
        rule.source = SourceRoster::Graveyard;
        assert!(!crime_matches(&rule, observed, a, Some(a)));
        observed.controller = b;
        assert!(crime_matches(&rule, observed, b, Some(b)));
    }

    #[test]
    fn committed_crime_uses_only_the_initial_targeted_trigger_placement() {
        use crate::game::artifacts::{ManaColor, fixture_catalog_v6};
        use crate::game::artifacts::trigger::PlayerRelation;
        use crate::game::state::StackId;
        use crate::game::wire::Target;
        use crate::game::events::{self, TriggerProgress};
        const ID: &str = "63000000-0000-0000-0000-000000000105";
        let a = SeatId(0);
        let b = SeatId(1);
        let mut card = w8_base_card(ID, "Observer", vec![CardType::Creature], vec![],
            vec![ManaColor::Black], false, Some(2));
        let mut watcher = card.abilities[0].clone();
        watcher.id = format!("{ID}:crime");
        let mut rule = sub(Timing::CommittedCrime {
            actor: PlayerRelation::Any, during_controller_turn: false,
        });
        rule.limit = Some(UsageLimit::OncePerTurnLiveIncarnation);
        watcher.kind = AbilityKind::Triggered { event: TriggerEvent::Subscription(rule) };
        watcher.instructions = vec![Operation::Draw { amount: 1 }];
        card.abilities.push(watcher);
        let catalog = fixture_catalog_v6(vec![card]).unwrap();
        let mut state = w8_state(&catalog, vec![
            (ID, a, Zone::Battlefield), (ID, b, Zone::Battlefield), (ID, a, Zone::Hand),
        ]);
        events::enable_event_time(&mut state).unwrap();
        state.scheduler.turn.number = 1;
        state.scheduler.turn.step = Step::PrecombatMain;
        let opposing = state.cards().find(|card| card.owner == b).unwrap().reference();
        let cause = emit(&mut state, EventKind::Scheduler(SchedulerEvent::StackAdded {
            stack: StackId(1), controller: a, disclosure: None,
        })).unwrap();
        let place = |state: &mut State, number, targets| {
            let stack = StackId(number);
            emit_caused(state, cause, EventKind::Scheduler(SchedulerEvent::TriggerDeclared {
                stack, controller: a, occurrence: TriggerReceiptId {
                    cause, id: TriggerId(number), discovery: None,
                }, modes: vec![], target_groups: vec![], damage_shares: vec![], targets,
            })).unwrap();
            let id = emit_caused(state, cause, EventKind::Scheduler(SchedulerEvent::StackAdded {
                stack, controller: a, disclosure: None,
            })).unwrap();
            publish_committed_crime(state, &catalog, id).unwrap();
            id
        };
        place(&mut state, 2, vec![Target::Player { seat: a }]);
        assert!(!has_waiting_triggers(&state));
        let first = place(&mut state, 3, vec![Target::Player { seat: b }, Target::Object { object: opposing }]);
        assert!(publish_committed_crime(&mut state, &catalog, first).is_err());
        place(&mut state, 4, vec![Target::Player { seat: b }]);
        assert_eq!(events::history::crime_count_in_turn(&state, 1, Some(a)), 2);
        assert_eq!(events::history::crime_count_in_turn(&state, 1, Some(b)), 0);
        validate_waiting_trigger_receipts(&state, &catalog).unwrap();
        for seat in [a, b] {
            let TriggerProgress::Ready(batch) = events::next_triggers(&mut state, &[a, b]).unwrap()
            else { panic!("one trigger per controller") };
            assert_eq!(batch.len(), 1);
            assert_eq!((batch[0].controller, batch[0].cause), (seat, first));
            let mut forged = batch[0].clone();
            forged.cause = cause;
            assert!(validate_trigger_receipt(&state, &catalog, &forged).is_err());
        }
        assert!(!has_waiting_triggers(&state));
    }

    #[test]
    fn opponent_land_history_requires_another_incarnation_for_that_seat() {
        use crate::game::artifacts::fixture_catalog_v6;
        use crate::game::events::InterveningCondition;
        let id = "00000000-0000-0000-0000-000000000777";
        let def = w8_base_card(id, "Entry land", vec![CardType::Land], vec![], vec![], false, None);
        let catalog = fixture_catalog_v6(vec![def]).unwrap();
        let (a, b) = (SeatId(0), SeatId(1));
        let mut state = w8_state(&catalog, vec![(id, b, Zone::Battlefield), (id, b, Zone::Battlefield),
            (id, a, Zone::Battlefield)]);
        let lands: Vec<_> = state.battlefield().filter(|card| card.controller == b)
            .map(|card| card.reference()).collect();
        let ours = state.battlefield().find(|card| card.controller == a).unwrap().reference();
        let (first, _) = w8_emit_entry(&mut state, &catalog, lands[0]);
        let guard = InterveningCondition::EnteringOpponentHadOtherLand;
        assert!(!opponent_land_condition(&state, &catalog, &guard, a, lands[0], first).unwrap());
        w8_emit_entry(&mut state, &catalog, ours);
        assert!(!opponent_land_condition(&state, &catalog, &guard, a, lands[0], first).unwrap());
        w8_emit_entry(&mut state, &catalog, lands[1]);
        assert!(opponent_land_condition(&state, &catalog, &guard, a, lands[0], first).unwrap());
        assert!(!opponent_land_condition(&state, &catalog, &guard, a, lands[1], first).unwrap());
        assert!(!opponent_land_condition(&state, &catalog, &guard, b, lands[0], first).unwrap());
        let ahead = InterveningCondition::EnteringOpponentHasMoreLands;
        assert!(opponent_land_condition(&state, &catalog, &ahead, a, lands[0], first).unwrap());
        state.move_object(lands[1], Zone::Graveyard, None).unwrap();
        assert!(!opponent_land_condition(&state, &catalog, &ahead, a, lands[0], first).unwrap());
        assert!(opponent_land_condition(&state, &catalog, &guard, a, lands[0], first).unwrap());
    }

    #[test]
    fn committed_third_draw_queues_only_exact_graveyard_source() {
        use crate::game::artifacts::{fixture_ability, fixture_catalog_v6, trigger::PlayerRelation};
        use crate::game::events::{Cardinality, DrawMode, DrawProgress, SourceRoster, Subscription,
            Timing, ZoneProgress, prepare_draw_one, commit_draw_one};
        let owner = SeatId(0);
        let id = "63000000-0000-0000-0000-000000000009";
        let mut def = w8_base_card(id, "Draw observer", vec![CardType::Creature],
            vec![], vec![], false, Some(2));
        def.abilities.push(fixture_ability(format!("{id}:draw"), AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Graveyard,
                timing: Timing::Draw { player: PlayerRelation::Controller, ordinal: Some(3) },
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            }),
        }, vec![], vec![Operation::ReanimateSourceTapped]));
        let catalog = fixture_catalog_v6(vec![def]).unwrap();
        let mut state = w8_state(&catalog, vec![
            (id, owner, Zone::Graveyard), (id, SeatId(1), Zone::Graveyard),
            (id, owner, Zone::Battlefield), (id, owner, Zone::Library),
            (id, owner, Zone::Library), (id, owner, Zone::Library), (id, owner, Zone::Library),
        ]);
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = SeatId(1);
        state.scheduler.turn.step = Step::End;
        let source = state.card(state.objects_in(owner, Zone::Graveyard)[0]).unwrap().reference();
        for ordinal in 1..=4 {
            let DrawProgress::Zone(ZoneProgress::Complete(draft)) =
                prepare_draw_one(&state, &catalog, owner, None).unwrap() else { panic!("draw expected") };
            commit_draw_one(&mut state, &catalog, owner, DrawMode::DuringPlay, Some(draft)).unwrap();
            assert_eq!(state.events.triggers.waiting().count(), usize::from(ordinal >= 3));
        }
        let trigger = state.events.triggers.waiting().next().unwrap();
        assert_eq!(trigger.source, Some(source));
        validate_trigger_receipt(&state, &catalog, trigger).unwrap();
    }

    #[test]
    fn second_draw_observes_both_ordinal_and_committed_active_seat() {
        use crate::game::artifacts::{fixture_ability, fixture_catalog_v6};
        use crate::game::events::{Cardinality, DrawMode, DrawProgress, SourceRoster, Subscription,
            Timing, ZoneProgress, prepare_draw_one, commit_draw_one};
        let (a, b) = (SeatId(0), SeatId(1));
        let id = "63000000-0000-0000-0000-000000000010";
        let mut def = w8_base_card(id, "Draw observer", vec![CardType::Creature],
            vec![], vec![], false, Some(2));
        def.abilities.push(fixture_ability(format!("{id}:draw"), AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield, timing: Timing::ActivePlayerSecondDraw,
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            }),
        }, vec![], vec![Operation::Draw { amount: 1 }]));
        let catalog = fixture_catalog_v6(vec![def]).unwrap();
        let mut cards = vec![(id, a, Zone::Battlefield)];
        cards.extend([a, b].into_iter().flat_map(|seat| [(id, seat, Zone::Library); 3]));
        let mut state = w8_state(&catalog, cards);
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = b;
        state.scheduler.turn.step = Step::End;
        for (seat, expected) in [(a,0), (a,0), (b,0), (b,1), (b,1)] {
            let DrawProgress::Zone(ZoneProgress::Complete(draft)) =
                prepare_draw_one(&state, &catalog, seat, None).unwrap() else { panic!("draw expected") };
            commit_draw_one(&mut state, &catalog, seat, DrawMode::DuringPlay, Some(draft)).unwrap();
            assert_eq!(state.events.triggers.waiting().count(), expected);
        }
        let trigger = state.events.triggers.waiting().next().unwrap();
        assert_eq!(trigger.controller, a);
        validate_trigger_receipt(&state, &catalog, trigger).unwrap();
    }

    #[test]
    fn graveyard_enter_and_spell_cast_observers_fire_only_from_graveyard() {
        use crate::game::artifacts::{ManaColor, fixture_catalog_v6};

        const A: SeatId = SeatId(0);
        const GY_ENTER: &str = "63000000-0000-0000-0000-000000000001";
        const GY_CAST: &str = "63000000-0000-0000-0000-000000000002";
        const CREATURE: &str = "63000000-0000-0000-0000-000000000003";
        const SPELL: &str = "63000000-0000-0000-0000-000000000004";

        let mut enter_def = w8_base_card(
            GY_ENTER,
            "Graveyard Enter Observer",
            vec![CardType::Creature],
            vec![],
            vec![ManaColor::Black],
            false,
            Some(2),
        );
        enter_def.abilities.push(AbilityDefinition {
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            id: format!("{GY_ENTER}:enter"),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::Subscription(super::super::Subscription {
                    source: super::super::SourceRoster::Graveyard,
                    timing: super::super::Timing::Zone {
                        transition: super::super::ZoneTiming::Enter,
                        subject: super::super::SubjectRelation::Other,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![CardType::Creature],
                            ..Default::default()
                        },
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                    },
                    cardinality: super::super::Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            },
            targets: Vec::new(),
            instructions: vec![Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            target_groups: Vec::new(),
        });

        let mut cast_def = w8_base_card(
            GY_CAST,
            "Graveyard SpellCast Observer",
            vec![CardType::Creature],
            vec![],
            vec![ManaColor::Red],
            false,
            Some(2),
        );
        cast_def.abilities.push(AbilityDefinition {
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            id: format!("{GY_CAST}:cast"),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::Subscription(super::super::Subscription {
                    source: super::super::SourceRoster::Graveyard,
                    timing: super::super::Timing::SpellCast {
                        subject: super::super::SubjectRelation::Any,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Stack],
                            ..Default::default()
                        },
                        from_zone: None,
                        exclude_from_zone: None,
                        qualified_spell_cast_number: None,
                        creature_target_controllers: false,
                        kicked: false,
                        matches_source_chosen_color: false,
                        creature_target_controlled_by_source: false,
                        increment_paid_mana_exceeds_source_size: false,
                        zero_mana_spent: false,
                        no_colored_mana_spent: false,
                        paid_with_treasure_mana: false,
                        own_turn: false,
                        off_turn: false,
                        phases: Vec::new(),
                        matches_source_chosen_creature_type: false,
                        has_adventure: false,
                        min_mana_spent: None,
                        qualified_spell_cast_number_ne: None,
                        cast_mana_value_matches_source_counter: None,
                        cast_mana_value_exceeds_source_controller_experience: false,
                        opposing_noncreature_cast_below_source_power: false,
                        cast_paid_mana_exceeds_source_power: false,
                        source_attacking_at_controller_cast: false,
                        controller_cast_creature_spell_power_min: None,
                        has_x_cost: false,
                        caster_x_cost_spell_number: None,
                    },
                    cardinality: super::super::Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            },
            targets: Vec::new(),
            instructions: vec![Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            target_groups: Vec::new(),
        });

        let catalog = fixture_catalog_v6(vec![
            enter_def,
            cast_def,
            w8_base_card(
                CREATURE,
                "Entrant Creature",
                vec![CardType::Creature],
                vec![],
                vec![ManaColor::Green],
                false,
                Some(2),
            ),
            w8_base_card(
                SPELL,
                "Cast Spell",
                vec![CardType::Sorcery],
                vec![],
                vec![ManaColor::Red],
                false,
                None,
            ),
        ])
        .unwrap();

        let mut state = w8_state(
            &catalog,
            vec![
                (GY_ENTER, A, Zone::Graveyard),
                (GY_ENTER, A, Zone::Hand),
                (GY_ENTER, A, Zone::Library),
                (GY_CAST, A, Zone::Graveyard),
                (GY_CAST, A, Zone::Hand),
                (GY_CAST, A, Zone::Library),
                (CREATURE, A, Zone::Battlefield),
                (SPELL, A, Zone::Stack),
            ],
        );

        let ref_in = |state: &State, def: &str, zone: Zone| {
            state
                .cards()
                .find(|card| card.definition == def && card.zone == zone && card.controller == A)
                .unwrap()
                .reference()
        };

        let enter_gy = ref_in(&state, GY_ENTER, Zone::Graveyard);
        let enter_hand = ref_in(&state, GY_ENTER, Zone::Hand);
        let enter_lib = ref_in(&state, GY_ENTER, Zone::Library);
        let cast_gy = ref_in(&state, GY_CAST, Zone::Graveyard);
        let cast_hand = ref_in(&state, GY_CAST, Zone::Hand);
        let cast_lib = ref_in(&state, GY_CAST, Zone::Library);
        let entrant = ref_in(&state, CREATURE, Zone::Battlefield);
        let spell = ref_in(&state, SPELL, Zone::Stack);

        let (entry_evt, _) = w8_emit_entry(&mut state, &catalog, entrant);
        let before = capture_zone_before(&state, &catalog, &[]).unwrap();
        publish_zone_subscriptions(&mut state, &catalog, before, &[entry_evt]).unwrap();

        let spell_facts = current_characteristics(&state, &catalog, spell).unwrap().unwrap();
        let cast_evt = emit(
            &mut state,
            EventKind::SpellCast {
                seat: A,
                source: spell,
                origin: Zone::Hand,
                ability: format!("{SPELL}:fixture:spell"),
                targets: Vec::new(),
                spent: [0; 6],
                spent_sources: Vec::new(),
                kicker_paid: false,
                warped: false,
                evoked: false,
                offering: None,
                announced_x: None,
                addons: Vec::new(),
                default_destination: None,
                facts: Some(spell_facts.clone()),
            },
        )
        .unwrap();
        discover(&mut state, &catalog, cast_evt, Occurrence::Cast(&spell_facts)).unwrap();

        let count_for = |state: &State, source: ObjectRef| {
            state
                .events
                .triggers
                .waiting()
                .filter(|t| t.source == Some(source))
                .count()
        };
        assert_eq!(count_for(&state, enter_gy), 1);
        assert_eq!(count_for(&state, enter_hand), 0);
        assert_eq!(count_for(&state, enter_lib), 0);
        assert_eq!(count_for(&state, cast_gy), 1);
        assert_eq!(count_for(&state, cast_hand), 0);
        assert_eq!(count_for(&state, cast_lib), 0);
    }

    #[test]
    fn class_timing_subscribers_wait_for_their_required_level() {
        use crate::game::artifacts::{fixture_ability, fixture_catalog_v6};
        use crate::game::artifacts::trigger::PlayerRelation;
        use crate::game::events::StepPlayer;
        use crate::game::layers::PermanentStatusChange;
        let id = "00000000-0000-0000-0000-000000000779";
        let seat = SeatId(0);
        let mut class = w8_base_card(
            id, "End step Class", vec![CardType::Enchantment], vec!["class"], vec![], false, None,
        );
        let child = format!("{id}:end");
        class.abilities.push(fixture_ability(
            format!("{id}:scope"), AbilityKind::ClassLevelScope {
                minimum_level: 3, child_ability_ids: vec![child.clone()],
            }, vec![], vec![],
        ));
        class.abilities.push(fixture_ability(
            child, AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub(Timing::Step {
                    step: Step::End, player: StepPlayer::Controller(PlayerRelation::Controller),
                    only_first_postcombat_main: false,
                })),
            }, vec![], vec![Operation::Draw { amount: 1 }],
        ));
        let catalog = fixture_catalog_v6(vec![class]).unwrap();
        for level in 1..=3 {
            let mut state = w8_state(&catalog, vec![(id, seat, Zone::Battlefield)]);
            state.scheduler.turn.number = 1;
            state.scheduler.turn.active = seat;
            state.scheduler.turn.step = Step::End;
            let source = state.battlefield().next().unwrap().reference();
            for next in 2..=level {
                state.commit_permanent_status_change(
                    source, PermanentStatusChange::SetClassLevel {
                        expected: (next > 2).then_some(next - 1), level: next,
                    },
                ).unwrap();
            }
            publish_step(&mut state, &catalog, 1, seat, Step::End).unwrap();
            assert_eq!(state.events.triggers.waiting().count(), usize::from(level == 3));
        }
    }

    #[test]
    fn source_sacrifice_marks_the_effect_departure_only_after_controller_validation() {
        use crate::game::artifacts::{ManaColor, fixture_catalog_v6};
        use crate::game::events::{ZoneProposal, ZoneProgress, prepare_zone_change, commit_zone_change};
        let id = "00000000-0000-0000-0000-000000000777";
        let definition = w8_base_card(id, "Source sacrifice", vec![CardType::Creature],
            vec![], vec![ManaColor::Green], false, Some(2));
        let catalog = fixture_catalog_v6(vec![definition]).unwrap();
        let mut state = w8_state(&catalog, vec![(id, SeatId(0), Zone::Battlefield)]);
        let source = state.battlefield().next().unwrap().reference();
        let proposal = ZoneProposal::for_object(&state, source, Zone::Graveyard, None).unwrap();
        let ZoneProgress::Complete(mut draft) = prepare_zone_change(&state, &catalog, vec![proposal]).unwrap()
            else { panic!("unexpected replacement") };
        assert!(draft.mark_source_sacrifice(source, SeatId(1)).is_err());
        draft.mark_source_sacrifice(source, SeatId(0)).unwrap();
        let arrivals = commit_zone_change(&mut state, &catalog, draft).unwrap();
        assert!(matches!(event_kind(&state, arrivals[0].event),
            Some(EventKind::ZoneChanged { details: Some(details), .. }) if details.sacrificed));
    }

    #[test]
    fn entry_payment_uses_the_matching_cast_and_not_current_controller() {
        use crate::game::artifacts::{ManaColor, fixture_catalog_v6};
        let id = "00000000-0000-0000-0000-000000000777";
        let definition = w8_base_card(id, "Entry payment", vec![CardType::Creature],
            vec![], vec![ManaColor::Green], false, Some(2));
        let catalog = fixture_catalog_v6(vec![definition]).unwrap();
        let mut state = w8_state(&catalog, vec![(id, SeatId(0), Zone::Battlefield)]);
        let entered = state.battlefield().next().unwrap().reference();
        let spell = obj(9, 1);
        let mut spent = [0; 6];
        spent[ManaColor::Blue.index()] = 1;
        emit(&mut state, EventKind::SpellCast {
            seat: SeatId(1), source: spell, origin: Zone::Hand, ability: format!("{id}:spell"),
            targets: Vec::new(), spent, spent_sources: Vec::new(), kicker_paid: false,
            warped: false, evoked: false, offering: None, announced_x: None, addons: Vec::new(), default_destination: None, facts: None,
        }).unwrap();
        let event = emit(&mut state, EventKind::ZoneChanged {
            from: Some(spell), origin: Zone::Stack, to: Some(entered),
            destination: Zone::Battlefield, entry: None, details: None,
        }).unwrap();
        assert!(entry_spent_color(&state, entered, event, ManaColor::Blue).unwrap());
        assert!(!entry_spent_color(&state, entered, event, ManaColor::White).unwrap());
        assert!(entry_spent_color(&state, spell, event, ManaColor::Blue).is_err());
        let (uncast, _) = w8_emit_entry(&mut state, &catalog, entered);
        assert!(!entry_spent_color(&state, entered, uncast, ManaColor::Blue).unwrap());
    }

    #[test]
    fn paid_self_entry_requires_exact_exile_cast_or_gift_receipt() {
        use crate::game::artifacts::{ManaColor, fixture_catalog_v6};
        use crate::game::events::{InterveningCondition, ZoneDetails};
        let id = "00000000-0000-0000-0000-000000000777";
        let def = w8_base_card(id, "Paid entry", vec![CardType::Creature], vec![],
            vec![ManaColor::Green], false, Some(2));
        let catalog = fixture_catalog_v6(vec![def]).unwrap();
        let mut state = w8_state(&catalog, vec![(id, SeatId(0), Zone::Battlefield)]);
        for (i, origin, promised) in [(1, Zone::Exile, None), (3, Zone::Hand, Some(SeatId(1))),
            (5, Zone::Hand, Some(SeatId(0)))] {
            let spell = obj(1, i);
            let entered = obj(1, i+1);
            let cast = emit(&mut state, EventKind::SpellCast {
                seat: SeatId(0), source: spell, origin, ability: format!("{id}:spell"),
                targets: Vec::new(), spent: [0; 6], spent_sources: Vec::new(), kicker_paid: false,
                warped: false, evoked: false, offering: None, announced_x: None, addons: Vec::new(), default_destination: None, facts: None,
            }).unwrap();
            let mut details = ZoneDetails::departure(None, None, false, None);
            assert!(serde_json::to_value(&details).unwrap().get("madness_cast").is_none());
            details.madness_cast = Some(cast);
            details.promised_gift = promised.map(|seat| (cast, seat));
            let event = emit(&mut state, EventKind::ZoneChanged {
                from: Some(spell), origin: Zone::Stack, to: Some(entered), destination: Zone::Battlefield,
                entry: None, details: Some(serde_json::from_value(serde_json::to_value(details).unwrap()).unwrap()),
            }).unwrap();
            assert_eq!(entry_receipt_holds(&state, &InterveningCondition::SourceMadnessPaid, entered, event),
                origin == Zone::Exile);
            assert_eq!(entry_receipt_holds(&state, &InterveningCondition::SourceGiftPromised, entered, event),
                promised == Some(SeatId(1)));
            assert!(!entry_receipt_holds(&state, &InterveningCondition::SourceGiftPromised, spell, event));
        }
    }

    #[test]
    fn entry_receipts_bind_choice_and_cast_to_one_incarnation() {
        use crate::game::artifacts::{ManaColor, fixture_catalog_v6};
        use crate::game::events::{InterveningCondition, ZoneDetails};
        let id = "00000000-0000-0000-0000-000000000777";
        let definition = w8_base_card(
            id, "Entry receipt", vec![CardType::Creature], vec![], vec![ManaColor::Green], false, Some(2),
        );
        let catalog = fixture_catalog_v6(vec![definition]).unwrap();
        let mut state = w8_state(&catalog, vec![(id, SeatId(0), Zone::Battlefield)]);
        for (incarnation, x, link) in [(1, Some(5), None), (3, Some(4), Some("tribute")), (5, None, Some("other"))] {
            let spell = obj(1, incarnation);
            let entered = obj(1, incarnation + 1);
            emit(&mut state, EventKind::SpellCast {
                seat: SeatId(0), source: spell, origin: Zone::Hand, ability: format!("{id}:spell"),
                targets: Vec::new(), spent: [0; 6], spent_sources: Vec::new(), kicker_paid: false,
                warped: false, evoked: false, offering: None, announced_x: x, addons: Vec::new(), default_destination: None, facts: None,
            }).unwrap();
            let mut details = ZoneDetails::departure(None, None, false, None);
            details.unpaid_tribute_link = link.map(str::to_owned);
            let saved = serde_json::to_value(&details).unwrap();
            assert_eq!(saved.get("unpaid_tribute_link").is_some(), link.is_some());
            let details: ZoneDetails = serde_json::from_value(saved).unwrap();
            assert_eq!(details.unpaid_tribute_link.as_deref(), link);
            let event = emit(&mut state, EventKind::ZoneChanged {
                from: Some(spell), origin: Zone::Stack, to: Some(entered), destination: Zone::Battlefield,
                entry: None, details: Some(details),
            }).unwrap();
            assert_eq!(entry_receipt_holds(&state, &InterveningCondition::RavenousEntry, entered, event), x == Some(5));
            assert_eq!(entry_receipt_holds(&state, &InterveningCondition::TributeUnpaid, entered, event), link == Some("tribute"));
            for guard in [InterveningCondition::RavenousEntry, InterveningCondition::TributeUnpaid] {
                assert!(!entry_receipt_holds(&state, &guard, spell, event));
            }
        }
    }

    #[test]
    fn owner_hand_guards_distinguish_ties_empty_and_nonempty_opponents() {
        use crate::game::artifacts::fixture_catalog_v6;
        use crate::game::events::InterveningCondition;
        use crate::game::layers::MatchContext;
        let id = "00000000-0000-0000-0000-000000000778";
        let catalog = fixture_catalog_v6(vec![w8_base_card(
            id, "Guard fixture", vec![CardType::Creature], vec![], vec![], false, Some(2),
        )]).unwrap();
        for (own, other, more, empty) in [
            (0, 0, false, true), (1, 0, true, true),
            (1, 1, false, false), (2, 1, true, false), (1, 2, false, false),
        ] {
            let cards = (0..own).map(|_| (id, SeatId(0), Zone::Hand))
                .chain((0..other).map(|_| (id, SeatId(1), Zone::Hand))).collect();
            let state = w8_state(&catalog, cards);
            let ctx = MatchContext { controller: SeatId(0), source: None };
            assert_eq!(InterveningCondition::ControllerHasMoreCardsThanEachOpponent
                .holds(&state, &catalog, ctx).unwrap(), more);
            assert_eq!(InterveningCondition::AnyOpponentHasEmptyHand
                .holds(&state, &catalog, ctx).unwrap(), empty);
        }
    }

    fn begin_receipted_test_turn(state: &mut State, active: SeatId) -> u64 {
        let number = state.scheduler.turn.number + 1;
        state.scheduler.turn.number = number;
        state.scheduler.turn.active = active;
        state.begin_player_turn(active).unwrap();
        emit(state, EventKind::Scheduler(SchedulerEvent::TurnBegan { active, number })).unwrap();
        number
    }

    fn enter_receipted_test_step(state: &mut State, catalog: &Catalog, step: Step) -> EventId {
        let active = active_player(state);
        let number = turn(state).number;
        state.scheduler.turn.step = step;
        state.scheduler.step_occurrence += 1;
        let occurrence = state.scheduler.step_occurrence;
        if step == Step::Upkeep {
            state.begin_player_upkeep(active, number, occurrence).unwrap();
        }
        publish_step(state, catalog, number, active, step).unwrap()
    }

    #[test]
    fn case_graveyard_threshold_rechecks_exact_controller_and_incarnation() {
        use crate::game::artifacts::{fixture_ability, fixture_catalog_v6};
        use crate::game::artifacts::trigger::PlayerRelation;
        use crate::game::events::{InterveningCondition, StepPlayer, ZoneProposal};
        let owner = SeatId(0);
        let opposite = SeatId(1);
        let id = "00000000-0000-0000-0000-000000000781";
        let mut case = w8_base_card(id, "Graveyard Case fixture", vec![CardType::Enchantment],
            vec!["case"], vec![], false, None);
        let solve_guard = InterveningCondition::ToSolveGraveyardCount { minimum: 15 };
        let mut solve = sub(Timing::Step { step: Step::End,
            player: StepPlayer::Controller(PlayerRelation::Controller), only_first_postcombat_main: false });
        solve.intervening = Some(solve_guard.clone());
        case.abilities.push(fixture_ability(format!("{id}:solve"), AbilityKind::Triggered {
            event: TriggerEvent::Subscription(solve),
        }, vec![], vec![Operation::SolveCase]));
        let mut copy = sub(Timing::case_controller_nonlegendary_creature_cast());
        copy.intervening = Some(InterveningCondition::CaseSolved);
        case.abilities.push(fixture_ability(format!("{id}:copy"), AbilityKind::Triggered {
            event: TriggerEvent::Subscription(copy),
        }, vec![], vec![Operation::CopyStackItem {
            source: crate::game::artifacts::instruction::StackCopySource::EventSpellCopySource,
            target_mode: crate::game::artifacts::instruction::StackCopyTargetMode::RetainTargetsOnly,
        }]));
        let catalog = fixture_catalog_v6(vec![case]).unwrap();
        let mut cards = vec![(id,owner,Zone::Battlefield),(id,owner,Zone::Hand)];
        cards.extend(std::iter::repeat_n((id,owner,Zone::Graveyard),14));
        cards.extend(std::iter::repeat_n((id,opposite,Zone::Graveyard),15));
        let mut state = w8_state(&catalog, cards);
        super::super::enable_event_time(&mut state).unwrap();
        let source = state.battlefield().next().unwrap().reference();
        let hand_id = state.objects_in(owner, Zone::Hand)[0];
        let hand = state.card(hand_id).unwrap().reference();
        begin_receipted_test_turn(&mut state, owner);
        enter_receipted_test_step(&mut state,&catalog,Step::End);
        assert!(!has_waiting_triggers(&state));
        let proposal = ZoneProposal::for_object(&state, hand, Zone::Graveyard, None).unwrap();
        let arrived = super::super::move_zone(&mut state, &catalog, proposal).unwrap();
        begin_receipted_test_turn(&mut state, owner);
        enter_receipted_test_step(&mut state,&catalog,Step::End);
        let waiting = super::super::triggers::waiting_triggers_for_source(&state,source);
        assert_eq!(waiting.len(), 1);
        validate_trigger_receipt(&state,&catalog,&waiting[0]).unwrap();
        let context = MatchContext { controller: owner, source: Some(source) };
        assert!(solve_guard.holds(&state,&catalog,context).unwrap());
        let proposal = ZoneProposal::for_object(&state, arrived.object, Zone::Hand, None).unwrap();
        super::super::move_zone(&mut state,&catalog,proposal).unwrap();
        assert!(!solve_guard.holds(&state,&catalog,context).unwrap());
        let proposal = ZoneProposal::for_object(&state, source, Zone::Hand, None).unwrap();
        super::super::move_zone(&mut state,&catalog,proposal).unwrap();
        assert!(!InterveningCondition::CaseSolved.holds(&state,&catalog,context).unwrap());
    }

    #[test]
    fn case_solves_on_its_own_end_step_and_solved_upkeep_survives_departure() {
        use crate::game::artifacts::{ManaColor, RecipientRef, fixture_ability, fixture_catalog_v6};
        use crate::game::artifacts::trigger::PlayerRelation;
        use crate::game::scheduler::{ProgramRef, StackEntry, StackKind, StackObject};
        use crate::game::state::StackId;
        use crate::game::effects::resolve_next_instruction;
        const A: SeatId = SeatId(0);
        const B: SeatId = SeatId(1);
        const CASE: &str = "00000000-0000-0000-0000-000000000778";
        let ability_id = format!("{CASE}:trigger:front:n1");
        let upkeep_id = format!("{CASE}:trigger:front:n2");
        let mut def = w8_base_card(CASE, "Case fixture", vec![CardType::Enchantment],
            vec!["case"], vec![ManaColor::Red], false, None);
        let trigger = |step, condition| AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Step {
                    step, player: super::super::StepPlayer::Controller(PlayerRelation::Controller),
                    only_first_postcombat_main: false,
                },
                cardinality: Cardinality::EachMember, limit: None, intervening: Some(condition),
            }),
        };
        def.abilities.push(fixture_ability(
            ability_id.clone(), trigger(Step::End, super::super::InterveningCondition::ToSolveEmptyHand),
            vec![], vec![Operation::SolveCase],
        ));
        def.abilities.push(fixture_ability(
            upkeep_id.clone(), trigger(Step::Upkeep, super::super::InterveningCondition::CaseSolved),
            vec![], vec![
                Operation::DiscardHands { players: RecipientRef::Controller, random_count: None },
                Operation::Draw { amount: 2 },
            ],
        ));
        let catalog = fixture_catalog_v6(vec![def]).unwrap();
        let mut state_true = w8_state(&catalog, vec![(CASE, A, Zone::Battlefield), (CASE, A, Zone::Library)]);
        super::super::enable_event_time(&mut state_true).unwrap();
        begin_receipted_test_turn(&mut state_true, A);
        enter_receipted_test_step(&mut state_true, &catalog, Step::PrecombatMain);
        let case_ref = state_true.battlefield().next().unwrap().reference();
        let held = state_true.objects_in(A, Zone::Library)[0];
        let held = state_true.card(held).unwrap().reference();
        begin_receipted_test_turn(&mut state_true, B);
        enter_receipted_test_step(&mut state_true, &catalog, Step::End);
        assert_eq!(state_true.events.triggers.waiting().count(), 0);

        let turn = begin_receipted_test_turn(&mut state_true, A);
        let step_evt = enter_receipted_test_step(&mut state_true, &catalog, Step::End);
        assert_eq!(state_true.events.triggers.waiting().count(), 1);
        let queued = state_true.events.triggers.waiting().next().unwrap().clone();
        validate_trigger_receipt(&state_true, &catalog, &queued).unwrap();
        let mut entry = StackEntry {
            id: StackId(1),
            trigger_context: TriggerContext::ActualStep {
                event: step_evt,
                turn,
                source_owner: A,
            },
            trigger_source_damage: queued.source_damage,
            trigger_occurrence: Some(TriggerReceiptId {
                id: queued.id, cause: queued.cause, discovery: queued.discovery,
            }),
            public_announcement: None,
            paid_cost: None,
            action_announcement: None,
            note: None,
            previous_effect_result: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            ward_payment: None,
            counter_target_snapshot: None,
            is_copy: false,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
            object: StackObject {
                controller: A,
                kind: StackKind::TriggeredAbility,
                source: Some(case_ref),
                program: ProgramRef {
                    card: CASE.to_string(),
                    ability: Some(ability_id),
                },
                targets: Vec::new(),
            },
            instruction: 0,
            targets_checked: true,
        };
        let mut hand_branch = state_true.clone();
        let proposal = super::super::ZoneProposal::for_object(
            &hand_branch, held, Zone::Hand, None,
        ).unwrap();
        super::super::move_zone(&mut hand_branch, &catalog, proposal).unwrap();
        resolve_next_instruction(&mut hand_branch, &catalog, &entry).unwrap();
        assert!(!hand_branch.object(case_ref).unwrap().permanent_statuses().case_solved);
        resolve_next_instruction(&mut state_true, &catalog, &entry).unwrap();
        assert!(state_true.object(case_ref).unwrap().permanent_statuses().case_solved);
        let saved = state_true.snapshot(catalog.fingerprint());
        state_true = saved.restore(&catalog).unwrap();
        assert!(state_true.object(case_ref).unwrap().permanent_statuses().case_solved);

        begin_receipted_test_turn(&mut state_true, B);
        enter_receipted_test_step(&mut state_true, &catalog, Step::End);
        let turn = begin_receipted_test_turn(&mut state_true, A);
        let upkeep = enter_receipted_test_step(&mut state_true, &catalog, Step::Upkeep);
        let queued = state_true.events.triggers.waiting()
            .find(|trigger| trigger.ability == upkeep_id).unwrap().clone();
        validate_trigger_receipt(&state_true, &catalog, &queued).unwrap();
        entry.object.program.ability = Some(upkeep_id);
        entry.trigger_context = TriggerContext::ActualStep { event: upkeep, turn, source_owner: A };
        entry.trigger_source_damage = queued.source_damage;
        entry.trigger_occurrence = Some(TriggerReceiptId {
            id: queued.id, cause: queued.cause, discovery: queued.discovery,
        });
        let proposal = super::super::ZoneProposal::for_object(
            &state_true, case_ref, Zone::Graveyard, None,
        ).unwrap();
        let departed = super::super::move_zone(&mut state_true, &catalog, proposal).unwrap().object;
        assert!(!state_true.object(departed).unwrap().permanent_statuses().case_solved);
        assert!(intervening_condition_holds(&state_true, &catalog, &entry).unwrap());
    }

    #[test]
    fn case_public_solve_rechecks_current_lands_and_unlocks_cast_draw() {
        use crate::game::artifacts::{ManaColor, fixture_ability, fixture_catalog_v6};
        use crate::game::artifacts::trigger::PlayerRelation;
        use crate::game::scheduler::{ProgramRef, StackEntry, StackKind, StackObject};
        use crate::game::state::StackId;
        use crate::game::effects::resolve_next_instruction;
        const A: SeatId = SeatId(0);
        const B: SeatId = SeatId(1);
        const CASE: &str = "00000000-0000-0000-0000-000000000778";
        let ability_id = format!("{CASE}:trigger:front:n1");
        const LAND: &str = "00000000-0000-0000-0000-000000000779";
        const SPELL: &str = "00000000-0000-0000-0000-000000000780";
        use super::super::{CaseSolveCondition, InterveningCondition};
        let draw_id = format!("{CASE}:trigger:front:n2");
        let mut def = w8_base_card(CASE, "Case fixture", vec![CardType::Enchantment],
            vec!["case"], vec![ManaColor::Red], false, None);
        let trigger = |step, condition| AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Step {
                    step, player: super::super::StepPlayer::Controller(PlayerRelation::Controller),
                    only_first_postcombat_main: false,
                },
                cardinality: Cardinality::EachMember, limit: None, intervening: Some(condition),
            }),
        };
        def.abilities.push(fixture_ability(
            ability_id.clone(), trigger(Step::End, InterveningCondition::ToSolveCase {
                condition: CaseSolveCondition::ControlledLands { minimum: 1 },
            }),
            vec![], vec![Operation::SolveCase],
        ));
        def.abilities.push(fixture_ability(
            draw_id.clone(),
            AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::case_controller_instant_or_sorcery_cast(),
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: Some(InterveningCondition::CaseSolved),
            }) },
            vec![], vec![Operation::Draw { amount: 1 }],
        ));
        let land = w8_base_card(LAND, "Land fixture", vec![CardType::Land],
            vec![], vec![], false, None);
        let spell = w8_base_card(SPELL, "Sorcery fixture", vec![CardType::Sorcery],
            vec![], vec![ManaColor::Red], false, None);
        let catalog = fixture_catalog_v6(vec![def, land, spell]).unwrap();
        let mut state_true = w8_state(&catalog, vec![
            (CASE, A, Zone::Battlefield), (CASE, A, Zone::Library),
            (LAND, A, Zone::Battlefield), (LAND, B, Zone::Battlefield),
            (SPELL, A, Zone::Hand), (SPELL, B, Zone::Hand),
        ]);
        super::super::enable_event_time(&mut state_true).unwrap();
        begin_receipted_test_turn(&mut state_true, A);
        enter_receipted_test_step(&mut state_true, &catalog, Step::PrecombatMain);
        let case_ref = state_true.battlefield().find(|card| card.definition == CASE).unwrap().reference();
        let held = state_true.battlefield().find(|card| card.definition == LAND && card.controller == A)
            .unwrap().reference();
        begin_receipted_test_turn(&mut state_true, B);
        enter_receipted_test_step(&mut state_true, &catalog, Step::End);
        assert_eq!(state_true.events.triggers.waiting().count(), 0);

        let turn = begin_receipted_test_turn(&mut state_true, A);
        let step_evt = enter_receipted_test_step(&mut state_true, &catalog, Step::End);
        assert_eq!(state_true.events.triggers.waiting().count(), 1);
        let queued = state_true.events.triggers.waiting().next().unwrap().clone();
        validate_trigger_receipt(&state_true, &catalog, &queued).unwrap();
        let entry = StackEntry {
            id: StackId(1),
            trigger_context: TriggerContext::ActualStep {
                event: step_evt,
                turn,
                source_owner: A,
            },
            trigger_source_damage: queued.source_damage,
            trigger_occurrence: Some(TriggerReceiptId {
                id: queued.id, cause: queued.cause, discovery: queued.discovery,
            }),
            public_announcement: None,
            paid_cost: None,
            action_announcement: None,
            note: None,
            previous_effect_result: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            ward_payment: None,
            counter_target_snapshot: None,
            is_copy: false,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
            object: StackObject {
                controller: A,
                kind: StackKind::TriggeredAbility,
                source: Some(case_ref),
                program: ProgramRef {
                    card: CASE.to_string(),
                    ability: Some(ability_id),
                },
                targets: Vec::new(),
            },
            instruction: 0,
            targets_checked: true,
        };
        let mut hand_branch = state_true.clone();
        let proposal = super::super::ZoneProposal::for_object(
            &hand_branch, held, Zone::Graveyard, None,
        ).unwrap();
        super::super::move_zone(&mut hand_branch, &catalog, proposal).unwrap();
        resolve_next_instruction(&mut hand_branch, &catalog, &entry).unwrap();
        assert!(!hand_branch.object(case_ref).unwrap().permanent_statuses().case_solved);
        resolve_next_instruction(&mut state_true, &catalog, &entry).unwrap();
        assert!(state_true.object(case_ref).unwrap().permanent_statuses().case_solved);
        let saved = state_true.snapshot(catalog.fingerprint());
        state_true = saved.restore(&catalog).unwrap();
        assert!(state_true.object(case_ref).unwrap().permanent_statuses().case_solved);

        let cast = |state: &mut State, seat| {
            let spell = state.cards().find(|card| card.definition == SPELL && card.controller == seat)
                .unwrap().reference();
            let proposal = super::super::ZoneProposal::for_object(state, spell, Zone::Stack, None).unwrap();
            let spell = super::super::move_zone(state, &catalog, proposal).unwrap().object;
            let facts = current_characteristics(state, &catalog, spell).unwrap().unwrap();
            let event = emit(state, EventKind::SpellCast {
                seat, source: spell, origin: Zone::Hand, ability: format!("{SPELL}:fixture:spell"),
                targets: vec![], spent: [0; 6], spent_sources: vec![], kicker_paid: false,
                warped: false, evoked: false, offering: None, announced_x: None, addons: vec![],
                default_destination: None, facts: Some(facts.clone()),
            }).unwrap();
            discover(state, &catalog, event, Occurrence::Cast(&facts)).unwrap();
        };
        let draws = |state: &State| state.events.triggers.waiting()
            .filter(|trigger| trigger.ability == draw_id).count();
        begin_receipted_test_turn(&mut state_true, A);
        enter_receipted_test_step(&mut state_true, &catalog, Step::PrecombatMain);
        begin_receipted_test_turn(&mut hand_branch, A);
        enter_receipted_test_step(&mut hand_branch, &catalog, Step::PrecombatMain);
        cast(&mut hand_branch, A);
        assert_eq!(draws(&hand_branch), 0);
        cast(&mut state_true, B);
        assert_eq!(draws(&state_true), 0);
        cast(&mut state_true, A);
        assert_eq!(draws(&state_true), 1);
        let queued = state_true.events.triggers.waiting()
            .find(|trigger| trigger.ability == draw_id).unwrap().clone();
        validate_trigger_receipt(&state_true, &catalog, &queued).unwrap();
        let mut reward = entry.clone();
        reward.object.program.ability = Some(draw_id.clone());
        reward.trigger_context = queued.context;
        reward.trigger_source_damage = queued.source_damage;
        reward.trigger_occurrence = Some(TriggerReceiptId {
            id: queued.id, cause: queued.cause, discovery: queued.discovery,
        });
        let before = state_true.objects_in(A, Zone::Hand).len();
        resolve_next_instruction(&mut state_true, &catalog, &reward).unwrap();
        assert_eq!(state_true.objects_in(A, Zone::Hand).len(), before + 1);
        let guard = CaseSolveCondition::InstantOrSorcerySpellsCast { minimum: 1 };
        assert!(crate::game::effects::cases::solve_condition_holds(&state_true, &catalog, case_ref, A, guard).unwrap());
        let guard = CaseSolveCondition::InstantOrSorcerySpellsCast { minimum: 2 };
        assert!(!crate::game::effects::cases::solve_condition_holds(&state_true, &catalog, case_ref, A, guard).unwrap());
    }

    #[test]
    fn case_public_solve_reads_controller_metrics_and_receipted_life_gain() {
        use crate::game::artifacts::{ManaColor, fixture_catalog_v6};
        use crate::game::effects::cases::solve_condition_holds;
        use super::super::CaseSolveCondition as Solve;
        const A: SeatId = SeatId(0);
        const B: SeatId = SeatId(1);
        const CASE: &str = "00000000-0000-0000-0000-000000000778";
        const DETECTIVE: &str = "00000000-0000-0000-0000-000000000781";
        let case = w8_base_card(CASE, "Case fixture", vec![CardType::Enchantment],
            vec!["case"], vec![ManaColor::Red], false, None);
        let detective = w8_base_card(DETECTIVE, "Detective fixture",
            vec![CardType::Creature, CardType::Artifact], vec!["detective"],
            vec![ManaColor::Blue], false, Some(4));
        let catalog = fixture_catalog_v6(vec![case, detective]).unwrap();
        let mut state = w8_state(&catalog, vec![
            (CASE, A, Zone::Battlefield), (DETECTIVE, A, Zone::Battlefield),
            (DETECTIVE, B, Zone::Battlefield),
        ]);
        let case_ref = state.battlefield().find(|card| card.definition == CASE).unwrap().reference();
        super::super::enable_event_time(&mut state).unwrap();
        begin_receipted_test_turn(&mut state, A);
        enter_receipted_test_step(&mut state, &catalog, Step::PrecombatMain);
        emit(&mut state, EventKind::LifeChanged { seat: A, delta: 5 }).unwrap();
        emit(&mut state, EventKind::LifeChanged { seat: A, delta: -3 }).unwrap();
        emit(&mut state, EventKind::LifeChanged { seat: B, delta: 3 }).unwrap();
        for (condition, holds) in [
            (Solve::ControlledArtifacts { minimum: 1 }, true),
            (Solve::ControlledArtifacts { minimum: 2 }, false),
            (Solve::ControlledDetectives { minimum: 1 }, true),
            (Solve::ControlledDetectives { minimum: 2 }, false),
            (Solve::ControlledCreaturePower { minimum: 4 }, true),
            (Solve::ControlledCreaturePower { minimum: 5 }, false),
            (Solve::ControlledPermanentColors { minimum: 2 }, true),
            (Solve::ControlledPermanentColors { minimum: 3 }, false),
            (Solve::LifeGained { minimum: 5 }, true),
            (Solve::LifeGained { minimum: 6 }, false),
        ] {
            assert_eq!(solve_condition_holds(&state, &catalog, case_ref, A, condition).unwrap(), holds,
                "{condition:?}");
        }
        begin_receipted_test_turn(&mut state, B);
        enter_receipted_test_step(&mut state, &catalog, Step::PrecombatMain);
        assert!(!solve_condition_holds(&state, &catalog, case_ref, A, Solve::LifeGained { minimum: 1 }).unwrap());
    }

    #[test]
    fn step_intervening_public_condition_checks_trigger_and_resolution_cr_603_4() {
        use crate::game::artifacts::quantity::PublicCondition;
        use crate::game::artifacts::{ManaColor, fixture_catalog_v6};
        use crate::game::scheduler::{ProgramRef, StackEntry, StackKind, StackObject};
        use crate::game::state::StackId;
        const A: SeatId = SeatId(0);

        const OBS: &str = "00000000-0000-0000-0000-000000000777";
        let ability_id = format!("{OBS}:upkeep");
        let mut def = w8_base_card(
            OBS,
            "Step If Observer",
            vec![CardType::Creature],
            vec![],
            vec![ManaColor::White],
            false,
            Some(2),
        );
        def.abilities.push(AbilityDefinition {
            id: ability_id.clone(),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::Subscription(super::super::Subscription {
                    source: super::super::SourceRoster::Battlefield,
                    timing: super::super::Timing::Step {
                        step: Step::End,
                        player: super::super::StepPlayer::Controller(
                            crate::game::artifacts::trigger::PlayerRelation::Controller,
                        ),
                        only_first_postcombat_main: false,
                    },
                    cardinality: super::super::Cardinality::EachMember,
                    limit: None,
                    intervening: Some(super::super::InterveningCondition::Public {
                        condition: PublicCondition::ControllerLifeAtLeast { minimum: 10 },
                    }),
                }),
            },
            targets: Vec::new(),
            instructions: vec![Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        let catalog = fixture_catalog_v6(vec![def]).unwrap();

        let make_state_at_upkeep = |life: i32| {
            let mut state = w8_state(&catalog, vec![(OBS, A, Zone::Battlefield)]);
            state.player_mut(A).unwrap().life = life;
            state.scheduler.turn.number = 1;
            state.scheduler.turn.active = A;
            state.scheduler.turn.step = Step::End;
            state
        };

        // 1. False at trigger time -> must NOT trigger.
        let mut state_false = make_state_at_upkeep(9);
        publish_step(&mut state_false, &catalog, 1, A, Step::End).unwrap();
        assert_eq!(state_false.events.triggers.waiting().count(), 0);

        // 2. True at trigger time AND true at resolution time -> triggers and holds.
        let mut state_true = make_state_at_upkeep(10);
        let obs_ref = state_true
            .cards()
            .find(|card| card.definition == OBS && card.controller == A)
            .unwrap()
            .reference();
        let step_evt = publish_step(&mut state_true, &catalog, 1, A, Step::End).unwrap();
        assert_eq!(state_true.events.triggers.waiting().count(), 1);
        let entry = StackEntry {
            id: StackId(1),
            trigger_context: TriggerContext::ActualStep {
                event: step_evt,
                turn: 1,
                source_owner: A,
            },
            trigger_source_damage: None,
            trigger_occurrence: None,
            public_announcement: None,
            paid_cost: None,
            action_announcement: None,
            note: None,
            previous_effect_result: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            ward_payment: None,
            counter_target_snapshot: None,
            is_copy: false,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
            object: StackObject {
                controller: A,
                kind: StackKind::TriggeredAbility,
                source: Some(obs_ref),
                program: ProgramRef {
                    card: OBS.to_string(),
                    ability: Some(ability_id),
                },
                targets: Vec::new(),
            },
            instruction: 0,
            targets_checked: false,
        };
        assert!(intervening_condition_holds(&state_true, &catalog, &entry).unwrap());

        // 3. True at trigger time, then FALSE before resolution -> must fizzle per CR 603.4.
        state_true.player_mut(A).unwrap().life = 9;
        assert!(!intervening_condition_holds(&state_true, &catalog, &entry).unwrap());
    }

    #[test]
    fn graveyard_return_observes_owner_and_battlefield_origin_on_opponent_end_step() {
        use crate::game::artifacts::quantity::PublicCondition;
        use crate::game::artifacts::recipient::{OptionalControlled, RecipientRef};
        use crate::game::artifacts::trigger::PlayerRelation;
        use crate::game::artifacts::fixture_catalog_v6;
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        const A: SeatId = SeatId(0);
        const B: SeatId = SeatId(1);
        const SOURCE: &str = "00000000-0000-0000-0000-000000000777";
        const ENCHANTMENT: &str = "00000000-0000-0000-0000-000000000778";
        let mut source = w8_base_card(
            SOURCE, "Return observer", vec![CardType::Creature], vec![], vec![], false, Some(2),
        );
        source.abilities.push(AbilityDefinition {
            id: format!("{SOURCE}:end"),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::Subscription(super::super::Subscription {
                    source: super::super::SourceRoster::Graveyard,
                    timing: super::super::Timing::Step {
                        step: Step::End,
                        player: super::super::StepPlayer::Controller(PlayerRelation::Any),
                        only_first_postcombat_main: false,
                    },
                    cardinality: super::super::Cardinality::EachMember, limit: None,
                    intervening: Some(super::super::InterveningCondition::Public {
                        condition: PublicCondition::ControllerGraveyardReceivedPermanentTypeThisTurn {
                            card_type: CardType::Enchantment,
                        },
                    }),
                }),
            },
            targets: vec![],
            instructions: vec![Operation::OptionalControlled {
                optional: OptionalControlled {
                    actor: RecipientRef::Controller, body: vec![Operation::ReturnSourceToHand],
                },
            }],
            costs: None, modes: vec![], mode_count: None, min_modes: None, max_modes: None,
            allow_repeat_modes: false, target_groups: vec![],
        });
        let enchantment = w8_base_card(
            ENCHANTMENT, "Enchantment", vec![CardType::Enchantment], vec![],
            vec![], false, None,
        );
        let catalog = fixture_catalog_v6(vec![source, enchantment]).unwrap();
        for (owner, controller, origin, expected) in [
            (A, B, Zone::Battlefield, 1),
            (B, A, Zone::Battlefield, 0),
            (A, A, Zone::Hand, 0),
        ] {
            let mut state = State::from_fixture(&catalog, Fixture {
                game_id: "owner-graveyard-arrival".into(), seed: 7, first_player: A,
                config: GameConfig::default(),
                players: ["A", "B"].into_iter().map(|label| FixturePlayer {
                    label: label.into(), life: 40,
                }).collect(),
                cards: vec![
                    FixtureCard {
                        definition: SOURCE.into(), owner: A, controller: A, zone: Zone::Graveyard,
                        tapped: false, commander: false,
                    },
                    FixtureCard {
                        definition: ENCHANTMENT.into(), owner, controller, zone: origin,
                        tapped: false, commander: false,
                    },
                ],
            }).unwrap();
            super::super::enable_event_time(&mut state).unwrap();
            begin_receipted_test_turn(&mut state, A);
            enter_receipted_test_step(&mut state, &catalog, Step::PrecombatMain);
            begin_receipted_test_turn(&mut state, B);
            let enchantment = state.cards()
                .find(|card| card.definition == ENCHANTMENT).unwrap().reference();
            let proposal = super::super::ZoneProposal::for_object(
                &state, enchantment, Zone::Graveyard, None,
            ).unwrap();
            let movement = super::super::move_zone(&mut state, &catalog, proposal).unwrap();
            if origin == Zone::Battlefield {
                assert!(matches!(event_kind_at(&state, movement.event), Some(EventKind::ZoneChanged {
                    details: Some(details), ..
                }) if details.committed_owner() == Some(owner)
                    && details.before.as_ref().is_some_and(|facts| {
                        facts.reference == enchantment && facts.has_type(CardType::Enchantment)
                    })));
            }
            enter_receipted_test_step(&mut state, &catalog, Step::End);
            assert_eq!(state.events.triggers.waiting().count(), expected);
        }
    }

    #[test]
    fn all_players_life_upkeep_checks_every_live_seat_at_trigger_and_resolution() {
        use crate::game::artifacts::quantity::PublicCondition;
        use crate::game::artifacts::trigger::PlayerRelation;
        use crate::game::artifacts::fixture_catalog_v6;
        use crate::game::scheduler::{ProgramRef, StackEntry, StackKind, StackObject};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, StackId};

        const A: SeatId = SeatId(0);
        const C: SeatId = SeatId(2);
        const OBS: &str = "00000000-0000-0000-0000-000000000777";
        let ability_id = format!("{OBS}:upkeep");
        let mut def = w8_base_card(
            OBS, "All-player life upkeep observer", vec![CardType::Artifact], vec![],
            vec![], false, None,
        );
        def.abilities.push(AbilityDefinition {
            id: ability_id.clone(),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::Subscription(super::super::Subscription {
                    source: super::super::SourceRoster::Battlefield,
                    timing: super::super::Timing::Step {
                        step: Step::Upkeep,
                        player: super::super::StepPlayer::Controller(PlayerRelation::Controller),
                        only_first_postcombat_main: false,
                    },
                    cardinality: super::super::Cardinality::EachMember,
                    limit: None,
                    intervening: Some(super::super::InterveningCondition::Public {
                        condition: PublicCondition::AllPlayersLifeAtMost { maximum: 10 },
                    }),
                }),
            },
            targets: vec![], instructions: vec![Operation::Transform { target: None }],
            costs: None, modes: vec![], mode_count: None, min_modes: None, max_modes: None,
            allow_repeat_modes: false, target_groups: vec![],
        });
        let catalog = fixture_catalog_v6(vec![def]).unwrap();
        let state = |active, third_life| {
            let mut state = State::from_fixture(&catalog, Fixture {
                game_id: "all-player-life-upkeep".into(), seed: 7, first_player: active,
                config: GameConfig::default(),
                players: [10, 9, third_life].into_iter().enumerate().map(|(i, life)| {
                    FixturePlayer { label: format!("seat-{i}"), life }
                }).collect(),
                cards: vec![FixtureCard {
                    definition: OBS.into(), owner: A, controller: A, zone: Zone::Battlefield,
                    tapped: false, commander: false,
                }],
            }).unwrap();
            super::super::enable_event_time(&mut state).unwrap();
            begin_receipted_test_turn(&mut state, active);
            state
        };

        let mut wrong_turn = state(C, 10);
        enter_receipted_test_step(&mut wrong_turn, &catalog, Step::Upkeep);
        assert_eq!(wrong_turn.events.triggers.waiting().count(), 0);

        let mut above = state(A, 11);
        enter_receipted_test_step(&mut above, &catalog, Step::Upkeep);
        assert_eq!(above.events.triggers.waiting().count(), 0);

        let mut all_in_range = state(A, 10);
        let source = all_in_range.cards().find(|card| card.definition == OBS).unwrap().reference();
        let event = enter_receipted_test_step(&mut all_in_range, &catalog, Step::Upkeep);
        assert_eq!(all_in_range.events.triggers.waiting().count(), 1);
        let entry = StackEntry {
            id: StackId(1),
            trigger_context: TriggerContext::ActualStep { event, turn: 1, source_owner: A },
            trigger_source_damage: None, trigger_occurrence: None, public_announcement: None,
            paid_cost: None, action_announcement: None, note: None, previous_effect_result: None,
            triggered_modes: vec![], triggered_target_groups: vec![], triggered_damage_shares: vec![],
            trigger_declaration: None, ward_payment: None, counter_target_snapshot: None,
            is_copy: false, reflexive_body: vec![], reflexive_paid_x: None,
            object: StackObject {
                controller: A, kind: StackKind::TriggeredAbility, source: Some(source),
                program: ProgramRef { card: OBS.into(), ability: Some(ability_id) },
                targets: vec![],
            },
            instruction: 0, targets_checked: false,
        };
        assert!(intervening_condition_holds(&all_in_range, &catalog, &entry).unwrap());
        super::super::apply_life_gain(&mut all_in_range, &catalog, C, 1, None).unwrap();
        assert!(!intervening_condition_holds(&all_in_range, &catalog, &entry).unwrap());
    }

    #[test]
    fn increment_compares_total_paid_to_either_stat_at_each_check() {
        let spent = [1, 0, 1, 0, 0, 1];
        assert!(increment_exceeds_size(spent, Some(2), Some(5)));
        assert!(increment_exceeds_size(spent, Some(5), Some(2)));
        assert!(!increment_exceeds_size(spent, Some(3), Some(3)));
        assert!(!increment_exceeds_size(spent, Some(4), Some(6)));
        assert!(increment_exceeds_size([0; 6], Some(-1), Some(4)));
        assert!(!increment_exceeds_size([0; 6], Some(0), Some(4)));
        assert!(!increment_exceeds_size(spent, None, None));
    }

    #[test]
    fn spell_cast_owner_predicate_matches_on_stack_and_after_counter() {
        use crate::game::artifacts::object_predicate::{ControllerRelation, SeatRelation};
        use crate::game::artifacts::{ManaColor, fixture_catalog_v6};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        const A: SeatId = SeatId(0);
        const B: SeatId = SeatId(1);
        const OBS: &str = "64000000-0000-0000-0000-000000000001";
        const NONCREATURE: &str = "64000000-0000-0000-0000-000000000002";
        const CREATURE: &str = "64000000-0000-0000-0000-000000000003";

        let catalog = fixture_catalog_v6(vec![
            w8_base_card(
                OBS,
                "Owner Cast Observer",
                vec![CardType::Creature],
                vec![],
                vec![ManaColor::Black],
                false,
                Some(2),
            ),
            w8_base_card(
                NONCREATURE,
                "Noncreature Spell",
                vec![CardType::Sorcery],
                vec![],
                vec![ManaColor::Blue],
                false,
                None,
            ),
            w8_base_card(
                CREATURE,
                "Creature Spell",
                vec![CardType::Creature],
                vec![],
                vec![ManaColor::Green],
                false,
                Some(2),
            ),
        ])
        .unwrap();

        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "spell-cast-owner-tests".into(),
                seed: 11,
                first_player: A,
                config: GameConfig::default(),
                players: ["A", "B"]
                    .into_iter()
                    .map(|label| FixturePlayer {
                        label: label.into(),
                        life: 40,
                    })
                    .collect(),
                cards: vec![
                    FixtureCard {
                        definition: OBS.into(),
                        owner: A,
                        controller: A,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: NONCREATURE.into(),
                        owner: B,
                        controller: B,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: NONCREATURE.into(),
                        owner: A,
                        controller: A,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: CREATURE.into(),
                        owner: B,
                        controller: B,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();

        let observer = state
            .cards()
            .find(|card| card.definition == OBS)
            .unwrap()
            .reference();
        let nonowned_nc_hand = state
            .cards()
            .find(|card| card.definition == NONCREATURE && card.owner == B)
            .unwrap()
            .reference();
        let own_nc_hand = state
            .cards()
            .find(|card| card.definition == NONCREATURE && card.owner == A)
            .unwrap()
            .reference();
        let nonowned_cr_hand = state
            .cards()
            .find(|card| card.definition == CREATURE && card.owner == B)
            .unwrap()
            .reference();

        let nonowned_nc = state
            .move_object(nonowned_nc_hand, Zone::Stack, Some(B))
            .unwrap();
        state.object_mut(nonowned_nc).unwrap().controller = A;
        let own_nc = state
            .move_object(own_nc_hand, Zone::Stack, Some(A))
            .unwrap();
        let nonowned_cr = state
            .move_object(nonowned_cr_hand, Zone::Stack, Some(B))
            .unwrap();
        state.object_mut(nonowned_cr).unwrap().controller = A;

        let nonowned_nc_facts = current_characteristics(&state, &catalog, nonowned_nc)
            .unwrap()
            .unwrap();
        let own_nc_facts = current_characteristics(&state, &catalog, own_nc)
            .unwrap()
            .unwrap();
        let nonowned_cr_facts = current_characteristics(&state, &catalog, nonowned_cr)
            .unwrap()
            .unwrap();

        let timing = super::super::Timing::SpellCast {
            subject: super::super::SubjectRelation::Any,
            predicate: ObjectPredicate {
                zones: vec![Zone::Stack],
                controller: ControllerRelation::ContextController,
                owner: Some(SeatRelation::Opponent),
                types_none: vec![CardType::Creature],
                ..Default::default()
            },
            from_zone: None,
            exclude_from_zone: None,
            qualified_spell_cast_number: None,
            creature_target_controllers: false,
            kicked: false,
            matches_source_chosen_color: false,
            creature_target_controlled_by_source: false,
            increment_paid_mana_exceeds_source_size: false,
            zero_mana_spent: false,
            no_colored_mana_spent: false,
            paid_with_treasure_mana: false,
            own_turn: false,
            off_turn: false,
            phases: Vec::new(),
            matches_source_chosen_creature_type: false,
            has_adventure: false,
            min_mana_spent: None,
            qualified_spell_cast_number_ne: None,
            cast_mana_value_matches_source_counter: None,
            cast_mana_value_exceeds_source_controller_experience: false,
            opposing_noncreature_cast_below_source_power: false,
            cast_paid_mana_exceeds_source_power: false,
            source_attacking_at_controller_cast: false,
            controller_cast_creature_spell_power_min: None,
            has_x_cost: false,
            caster_x_cost_spell_number: None,
        };

        let read = crate::game::layers::CharacteristicRead::new(&state, &catalog);
        assert!(
            matches_spell_cast_event_base(
                &state,
                &read,
                Zone::Exile,
                false,
                [0; 6],
                &[],
                &[],
                &nonowned_nc_facts,
                &timing,
                observer,
                A,
            )
            .unwrap()
        );
        assert!(
            !matches_spell_cast_event_base(
                &state,
                &read,
                Zone::Hand,
                false,
                [0; 6],
                &[],
                &[],
                &own_nc_facts,
                &timing,
                observer,
                A,
            )
            .unwrap()
        );
        assert!(
            !matches_spell_cast_event_base(
                &state,
                &read,
                Zone::Exile,
                false,
                [0; 6],
                &[],
                &[],
                &nonowned_cr_facts,
                &timing,
                observer,
                A,
            )
            .unwrap()
        );

        // The observer is 2/2. Ownership of a spell cast from exile is irrelevant.
        let increment = Timing::increment_cast();
        let qualifies = |controller, spent| {
            matches_spell_cast_event_base(
                &state, &read, Zone::Exile, false, spent, &[], &[],
                &nonowned_nc_facts, &increment, observer, controller,
            ).unwrap()
        };
        assert!(qualifies(A, [1, 1, 1, 0, 0, 0]));
        assert!(!qualifies(A, [1, 1, 0, 0, 0, 0]));
        assert!(!qualifies(B, [1, 1, 1, 0, 0, 0]));

        // Countering the spells moves them off the stack (new ObjectRef);
        // cast-time owner matching must still succeed for the matching spell.
        state
            .move_object(nonowned_nc, Zone::Graveyard, None)
            .unwrap();
        state.move_object(own_nc, Zone::Graveyard, None).unwrap();
        state
            .move_object(nonowned_cr, Zone::Graveyard, None)
            .unwrap();
        assert!(state.object(nonowned_nc).is_err());

        let read = crate::game::layers::CharacteristicRead::new(&state, &catalog);
        assert!(
            matches_spell_cast_event_base(
                &state,
                &read,
                Zone::Exile,
                false,
                [0; 6],
                &[],
                &[],
                &nonowned_nc_facts,
                &timing,
                observer,
                A,
            )
            .unwrap()
        );
        assert!(
            !matches_spell_cast_event_base(
                &state,
                &read,
                Zone::Hand,
                false,
                [0; 6],
                &[],
                &[],
                &own_nc_facts,
                &timing,
                observer,
                A,
            )
            .unwrap()
        );
        assert!(
            !matches_spell_cast_event_base(
                &state,
                &read,
                Zone::Exile,
                false,
                [0; 6],
                &[],
                &[],
                &nonowned_cr_facts,
                &timing,
                observer,
                A,
            )
            .unwrap()
        );
    }

    #[test]
    fn spell_cast_qualified_number_minimum_color_count_skips_monocolor() {
        use crate::game::artifacts::{ManaColor, fixture_catalog_v6};

        const A: SeatId = SeatId(0);
        const OBS: &str = "65000000-0000-0000-0000-000000000001";
        const MONO: &str = "65000000-0000-0000-0000-000000000002";
        const MULTI: &str = "65000000-0000-0000-0000-000000000003";

        let catalog = fixture_catalog_v6(vec![
            w8_base_card(
                OBS,
                "Multicolor Observer",
                vec![CardType::Creature],
                vec![],
                vec![],
                false,
                Some(2),
            ),
            w8_base_card(
                MONO,
                "Monocolor Spell",
                vec![CardType::Sorcery],
                vec![],
                vec![ManaColor::Blue],
                false,
                None,
            ),
            w8_base_card(
                MULTI,
                "Multicolor Spell",
                vec![CardType::Sorcery],
                vec![],
                vec![ManaColor::Blue, ManaColor::Green],
                false,
                None,
            ),
        ])
        .unwrap();

        let mut state = w8_state(
            &catalog,
            vec![
                (OBS, A, Zone::Battlefield),
                (MONO, A, Zone::Stack),
                (MULTI, A, Zone::Stack),
                (MULTI, A, Zone::Stack),
            ],
        );
        let observer = state
            .cards()
            .find(|card| card.definition == OBS)
            .unwrap()
            .reference();
        let mono = state
            .cards()
            .find(|card| card.definition == MONO)
            .unwrap()
            .reference();
        let multis: Vec<ObjectRef> = state
            .cards()
            .filter(|card| card.definition == MULTI)
            .map(|card| card.reference())
            .collect();

        let emit_cast = |state: &mut State, spell: ObjectRef, def: &str| {
            let facts = current_characteristics(state, &catalog, spell)
                .unwrap()
                .unwrap();
            emit(
                state,
                EventKind::SpellCast {
                    seat: A,
                    source: spell,
                    origin: Zone::Hand,
                    ability: format!("{def}:fixture:spell"),
                    targets: Vec::new(),
                    spent: [0; 6],
                    spent_sources: Vec::new(),
                    kicker_paid: false,
                    warped: false,
                    evoked: false,
                    offering: None,
                    announced_x: None,
                    addons: Vec::new(),
                    default_destination: None,
                    facts: Some(facts),
                },
            )
            .unwrap()
        };

        let mono_evt = emit_cast(&mut state, mono, MONO);
        let first_multi_evt = emit_cast(&mut state, multis[0], MULTI);
        let second_multi_evt = emit_cast(&mut state, multis[1], MULTI);

        let timing = super::super::Timing::SpellCast {
            subject: super::super::SubjectRelation::Any,
            predicate: ObjectPredicate {
                zones: vec![Zone::Stack],
                minimum_color_count: Some(2),
                ..Default::default()
            },
            from_zone: None,
            exclude_from_zone: None,
            qualified_spell_cast_number: Some(1),
            creature_target_controllers: false,
            kicked: false,
            matches_source_chosen_color: false,
            creature_target_controlled_by_source: false,
            increment_paid_mana_exceeds_source_size: false,
            zero_mana_spent: false,
            no_colored_mana_spent: false,
            paid_with_treasure_mana: false,
            own_turn: false,
            off_turn: false,
            phases: Vec::new(),
            matches_source_chosen_creature_type: false,
            has_adventure: false,
            min_mana_spent: None,
            qualified_spell_cast_number_ne: None,
            cast_mana_value_matches_source_counter: None,
            cast_mana_value_exceeds_source_controller_experience: false,
            opposing_noncreature_cast_below_source_power: false,
            cast_paid_mana_exceeds_source_power: false,
            source_attacking_at_controller_cast: false,
            controller_cast_creature_spell_power_min: None,
            has_x_cost: false,
            caster_x_cost_spell_number: None,
        };

        let read = crate::game::layers::CharacteristicRead::new(&state, &catalog);
        assert!(
            !matches_spell_cast_in_state(&state, &read, mono_evt, &timing, observer, A).unwrap()
        );
        assert!(
            matches_spell_cast_in_state(&state, &read, first_multi_evt, &timing, observer, A)
                .unwrap()
        );
        assert!(
            !matches_spell_cast_in_state(&state, &read, second_multi_evt, &timing, observer, A)
                .unwrap()
        );
    }
    #[test]
    fn self_mutated_trigger_discovery_validation_and_roundtrip() {
        use crate::game::artifacts::{fixture_catalog, fixture_catalog_v6};

        const A: SeatId = SeatId(0);
        const MUTANT: &str = "66000000-0000-0000-0000-000000000001";
        const OTHER: &str = "66000000-0000-0000-0000-000000000002";

        // TriggerContext::Mutated serde round-trip.
        let ctx = TriggerContext::Mutated {
            event: EventId(7),
            permanent: obj(1, 1),
        };
        let encoded = serde_json::to_value(ctx).expect("serialize TriggerContext::Mutated");
        assert_eq!(encoded["kind"], "mutated");
        let decoded: TriggerContext =
            serde_json::from_value(encoded).expect("deserialize TriggerContext::Mutated");
        assert_eq!(decoded, ctx);

        // Occurrence matching: self matches, other and Entry do not.
        let mutant_facts = facts(1, A, Zone::Battlefield, vec![CardType::Creature]);
        let occ = Occurrence::Mutated(&mutant_facts);
        assert!(occ.matches_legacy(&TriggerEvent::SelfMutated, obj(1, 1), A));
        assert!(!occ.matches_legacy(&TriggerEvent::SelfMutated, obj(2, 1), A));
        assert!(!Occurrence::Entry(&mutant_facts).matches_legacy(
            &TriggerEvent::SelfMutated,
            obj(1, 1),
            A
        ));
        assert_eq!(
            occ.context(EventId(9)),
            TriggerContext::Mutated {
                event: EventId(9),
                permanent: obj(1, 1),
            }
        );

        let mut mutant_card = w8_base_card(
            MUTANT,
            "Vulpikeet Fixture",
            vec![CardType::Creature],
            vec!["Fox", "Bird"],
            vec![crate::game::artifacts::ManaColor::White],
            false,
            Some(2),
        );
        mutant_card.abilities.push(AbilityDefinition {
            id: format!("{MUTANT}:mutate_trigger"),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::SelfMutated,
            },
            targets: Vec::new(),
            instructions: vec![crate::game::artifacts::Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        let other_card = w8_base_card(
            OTHER,
            "Other Creature",
            vec![CardType::Creature],
            vec!["Beast"],
            vec![crate::game::artifacts::ManaColor::Green],
            false,
            Some(2),
        );
        let catalog = fixture_catalog_v6(vec![mutant_card, other_card.clone()]).unwrap();
        let mut state = w8_state(
            &catalog,
            vec![
                (MUTANT, A, Zone::Battlefield),
                (OTHER, A, Zone::Battlefield),
            ],
        );
        let mutant_ref = state
            .cards()
            .find(|card| card.definition == MUTANT)
            .unwrap()
            .reference();
        let other_ref = state
            .cards()
            .find(|card| card.definition == OTHER)
            .unwrap()
            .reference();

        let mutate_evt = emit(
            &mut state,
            EventKind::Mutated {
                permanent: mutant_ref,
                merged_card: OTHER.to_string(),
            },
        )
        .unwrap();

        // Wrong permanent rejected before discovery.
        assert!(discover_mutated(&mut state, &catalog, mutate_evt, other_ref).is_err());

        // Valid discovery creates one validated SelfMutated trigger.
        discover_mutated(&mut state, &catalog, mutate_evt, mutant_ref).unwrap();
        assert_eq!(state.events.triggers.waiting().count(), 1);
        validate_waiting_trigger_receipts(&state, &catalog).unwrap();
        let trigger = state.events.triggers.waiting().next().unwrap().clone();
        assert_eq!(trigger.source, Some(mutant_ref));
        assert_eq!(
            trigger.context,
            TriggerContext::Mutated {
                event: mutate_evt,
                permanent: mutant_ref,
            }
        );

        // Forged receipt targeting another object fails validation.
        let mut forged = trigger.clone();
        forged.source = Some(other_ref);
        assert!(validate_trigger_receipt(&state, &catalog, &forged).is_err());

        let mut forged_ctx = trigger;
        forged_ctx.context = TriggerContext::Mutated {
            event: mutate_evt,
            permanent: other_ref,
        };
        assert!(validate_trigger_receipt(&state, &catalog, &forged_ctx).is_err());

        // Schema < 6 never discovers SelfMutated triggers.
        let v3_catalog = fixture_catalog(vec![other_card]).unwrap();
        let mut v3_state = w8_state(&v3_catalog, vec![(OTHER, A, Zone::Battlefield)]);
        let v3_ref = v3_state
            .cards()
            .find(|card| card.definition == OTHER)
            .unwrap()
            .reference();
        let v3_evt = emit(
            &mut v3_state,
            EventKind::Mutated {
                permanent: v3_ref,
                merged_card: OTHER.to_string(),
            },
        )
        .unwrap();
        discover_mutated(&mut v3_state, &v3_catalog, v3_evt, v3_ref).unwrap();
        assert_eq!(v3_state.events.triggers.waiting().count(), 0);
    }

    #[test]
    fn self_class_level_changed_discovery_validation_and_roundtrip() {
        use crate::game::artifacts::{fixture_catalog, fixture_catalog_v6};

        const A: SeatId = SeatId(0);
        const CLASS_ID: &str = "66000000-0000-0000-0000-000000000101";
        const OTHER_ID: &str = "66000000-0000-0000-0000-000000000102";

        // TriggerContext::ClassLevelChanged serde round-trip.
        let ctx = TriggerContext::ClassLevelChanged {
            event: EventId(12),
            permanent: obj(3, 1),
        };
        let encoded = serde_json::to_value(ctx).expect("serialize TriggerContext::ClassLevelChanged");
        assert_eq!(encoded["kind"], "class_level_changed");
        let decoded: TriggerContext =
            serde_json::from_value(encoded).expect("deserialize TriggerContext::ClassLevelChanged");
        assert_eq!(decoded, ctx);

        // Occurrence matching: self + exact level matches; other object / wrong level / Entry do not.
        let class_facts = facts(1, A, Zone::Battlefield, vec![CardType::Enchantment]);
        let occ = Occurrence::ClassLevelChanged {
            facts: &class_facts,
            level: 2,
        };
        assert!(occ.matches_legacy(&TriggerEvent::SelfClassLevelChanged { level: 2 }, obj(1, 1), A));
        assert!(!occ.matches_legacy(&TriggerEvent::SelfClassLevelChanged { level: 3 }, obj(1, 1), A));
        assert!(!occ.matches_legacy(&TriggerEvent::SelfClassLevelChanged { level: 2 }, obj(2, 1), A));
        assert!(!Occurrence::Entry(&class_facts).matches_legacy(
            &TriggerEvent::SelfClassLevelChanged { level: 2 },
            obj(1, 1),
            A
        ));
        assert_eq!(
            occ.context(EventId(9)),
            TriggerContext::ClassLevelChanged {
                event: EventId(9),
                permanent: obj(1, 1),
            }
        );

        let mut class_card = w8_base_card(
            CLASS_ID,
            "Stormchaser's Talent Fixture",
            vec![CardType::Enchantment],
            vec!["Class"],
            vec![crate::game::artifacts::ManaColor::Blue],
            false,
            None,
        );
        class_card.abilities.push(AbilityDefinition {
            id: format!("{CLASS_ID}:level_2"),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::SelfClassLevelChanged { level: 2 },
            },
            targets: Vec::new(),
            instructions: vec![crate::game::artifacts::Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        class_card.abilities.push(AbilityDefinition {
            id: format!("{CLASS_ID}:level_3"),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::SelfClassLevelChanged { level: 3 },
            },
            targets: Vec::new(),
            instructions: vec![crate::game::artifacts::Operation::Draw { amount: 2 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        let other_card = w8_base_card(
            OTHER_ID,
            "Other Class",
            vec![CardType::Enchantment],
            vec!["Class"],
            vec![crate::game::artifacts::ManaColor::White],
            false,
            None,
        );
        let catalog = fixture_catalog_v6(vec![class_card, other_card.clone()]).unwrap();
        let mut state = w8_state(
            &catalog,
            vec![
                (CLASS_ID, A, Zone::Battlefield),
                (OTHER_ID, A, Zone::Battlefield),
            ],
        );
        let class_ref = state
            .cards()
            .find(|card| card.definition == CLASS_ID)
            .unwrap()
            .reference();
        let other_ref = state
            .cards()
            .find(|card| card.definition == OTHER_ID)
            .unwrap()
            .reference();

        // Not yet level 2 -> does not emit.
        assert!(publish_class_level_changed(&mut state, &catalog, class_ref, 2).unwrap().is_none());

        // Advance to level 2 -> emits and discovers only the level 2 trigger.
        state
            .commit_permanent_status_change(
                class_ref,
                crate::game::layers::PermanentStatusChange::SetClassLevel {
                    expected: None,
                    level: 2,
                },
            )
            .unwrap();
        let lvl2_evt = publish_class_level_changed(&mut state, &catalog, class_ref, 2)
            .unwrap()
            .expect("level 2 transition emits ClassLevelChanged");
        // Duplicate call for same level/incarnation is suppressed.
        assert!(publish_class_level_changed(&mut state, &catalog, class_ref, 2).unwrap().is_none());
        // Wrong permanent/level rejected before discovery.
        assert!(discover_class_level_changed(&mut state, &catalog, lvl2_evt, other_ref, 2).is_err());
        assert!(discover_class_level_changed(&mut state, &catalog, lvl2_evt, class_ref, 3).is_err());

        assert_eq!(state.events.triggers.waiting().count(), 1);
        validate_waiting_trigger_receipts(&state, &catalog).unwrap();
        let trigger = state.events.triggers.waiting().next().unwrap().clone();
        assert_eq!(trigger.source, Some(class_ref));
        assert_eq!(trigger.ability, format!("{CLASS_ID}:level_2"));
        assert_eq!(
            trigger.context,
            TriggerContext::ClassLevelChanged {
                event: lvl2_evt,
                permanent: class_ref,
            }
        );

        // Forged receipts fail validation.
        let mut forged = trigger.clone();
        forged.source = Some(other_ref);
        assert!(validate_trigger_receipt(&state, &catalog, &forged).is_err());

        let mut forged_lvl = trigger;
        forged_lvl.ability = format!("{CLASS_ID}:level_3");
        assert!(validate_trigger_receipt(&state, &catalog, &forged_lvl).is_err());

        // Schema < 6 never emits or discovers ClassLevelChanged triggers.
        let v3_catalog = fixture_catalog(vec![other_card]).unwrap();
        let mut v3_state = w8_state(&v3_catalog, vec![(OTHER_ID, A, Zone::Battlefield)]);
        let v3_ref = v3_state
            .cards()
            .find(|card| card.definition == OTHER_ID)
            .unwrap()
            .reference();
        let v3_evt = emit(
            &mut v3_state,
            EventKind::ClassLevelChanged {
                permanent: v3_ref,
                controller: A,
                level: 2,
            },
        )
        .unwrap();
        discover_class_level_changed(&mut v3_state, &v3_catalog, v3_evt, v3_ref, 2).unwrap();
        assert_eq!(v3_state.events.triggers.waiting().count(), 0);
    }

    #[test]
    fn self_exploited_receipt_validates_after_source_leaves_battlefield() {
        let controller = SeatId(0);
        let exploiter_id = "00000000-0000-0000-0000-000000000099";
        let mut exploiter = w8_base_card(
            exploiter_id,
            "Exploiter",
            vec![CardType::Creature],
            vec![],
            vec![],
            false,
            Some(2),
        );
        exploiter.abilities.push(AbilityDefinition {
            id: format!("{exploiter_id}:on_exploit"),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub(Timing::SelfExploited)),
            },
            targets: vec![],
            instructions: vec![Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![exploiter]).unwrap();
        let mut state = w8_state(&catalog, vec![(exploiter_id, controller, Zone::Battlefield)]);
        let self_ref = state
            .card(state.objects_in(controller, Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let leave =
            super::super::ZoneProposal::for_object(&state, self_ref, Zone::Graveyard, None)
                .unwrap();
        let arrival = super::super::move_zone(&mut state, &catalog, leave).unwrap();
        let exploit_event =
            publish_exploited(&mut state, &catalog, self_ref, self_ref, controller, arrival.event)
                .unwrap()
                .expect("self-sacrifice must emit EventKind::Exploited");
        let trigger = super::super::journal(&state)
            .iter()
            .find_map(|event| match &event.kind {
                EventKind::TriggerDiscovered { occurrence }
                    if event.cause == Some(exploit_event) =>
                {
                    Some(occurrence.clone())
                }
                _ => None,
            })
            .expect("self-exploited trigger discovered");
        let receipt_sub = sub(Timing::SelfExploited);
        assert!(
            bound_self_exploited_subscription(&state, &catalog, &trigger, &receipt_sub, self_ref)
                .unwrap()
        );
        // Never binds to a different source or to Timing::Sacrificed.
        assert!(
            !bound_self_exploited_subscription(
                &state,
                &catalog,
                &trigger,
                &receipt_sub,
                obj(999, 1)
            )
            .unwrap()
        );
        let sac_sub = sub(Timing::Sacrificed {
            subject: super::super::SubjectRelation::Any,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
            previous_controller: crate::game::artifacts::trigger::PlayerRelation::Controller,
            token: None,
            during_own_turn: false,
        });
        assert!(
            !bound_self_exploited_subscription(&state, &catalog, &trigger, &sac_sub, self_ref)
                .unwrap()
        );
    }

    #[test]
    fn self_became_monstrous_emits_once_and_fails_closed_on_wrong_event() {
        let controller = SeatId(0);
        let card_id = "00000000-0000-0000-0000-000000000147";
        let mut creature = w8_base_card(
            card_id,
            "Ember Swallower",
            vec![CardType::Creature],
            vec![],
            vec![],
            false,
            Some(4),
        );
        creature.abilities.push(AbilityDefinition {
            id: format!("{card_id}:on_monstrous"),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub(Timing::SelfBecameMonstrous)),
            },
            targets: vec![],
            instructions: vec![Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![creature]).unwrap();
        let mut state = w8_state(&catalog, vec![(card_id, controller, Zone::Battlefield)]);
        let self_ref = state
            .card(state.objects_in(controller, Zone::Battlefield)[0])
            .unwrap()
            .reference();
        // Not yet monstrous -> does not emit.
        assert!(publish_became_monstrous(&mut state, &catalog, self_ref, 3).unwrap().is_none());
        // Transition !monstrous -> monstrous emits once and discovers trigger.
        state
            .commit_permanent_status_change(
                self_ref,
                crate::game::layers::PermanentStatusChange::BecomeMonstrous(3),
            )
            .unwrap();
        let monstrous_event = publish_became_monstrous(&mut state, &catalog, self_ref, 3)
            .unwrap()
            .expect("first monstrous transition emits EventKind::BecameMonstrous");
        // Calling again on the same already-monstrous incarnation does not emit.
        assert!(publish_became_monstrous(&mut state, &catalog, self_ref, 3).unwrap().is_none());
        let trigger = super::super::journal(&state)
            .iter()
            .find_map(|event| match &event.kind {
                EventKind::TriggerDiscovered { occurrence }
                    if event.cause == Some(monstrous_event) =>
                {
                    Some(occurrence.clone())
                }
                _ => None,
            })
            .expect("self-became-monstrous trigger discovered");
        let receipt_sub = sub(Timing::SelfBecameMonstrous);
        assert!(
            bound_self_became_monstrous_subscription(&state, &catalog, &trigger, &receipt_sub, self_ref)
                .unwrap()
        );
        // Fails closed on wrong source and wrong timing.
        assert!(
            !bound_self_became_monstrous_subscription(
                &state,
                &catalog,
                &trigger,
                &receipt_sub,
                obj(999, 1),
            )
            .unwrap()
        );
        let exploit_sub = sub(Timing::SelfExploited);
        assert!(
            !bound_self_became_monstrous_subscription(
                &state,
                &catalog,
                &trigger,
                &exploit_sub,
                self_ref,
            )
            .unwrap()
        );
    }

    #[test]
    fn entrant_comparisons_distinguish_power_and_live_creature_count() {
        use crate::game::artifacts::{ManaColor, fixture_catalog_v6};
        use super::super::EntryComparison;
        let small = "00000000-0000-0000-0000-000000000777";
        let big = "00000000-0000-0000-0000-000000000778";
        let def = |id, power| w8_base_card(id, "Test creature", vec![CardType::Creature],
            vec![], vec![ManaColor::Green], false, Some(power));
        let catalog = fixture_catalog_v6(vec![def(small, 1), def(big, 3)]).unwrap();
        let a = SeatId(0);
        let mut state = w8_state(&catalog, vec![(small, a, Zone::Battlefield),
            (big, a, Zone::Battlefield), (small, SeatId(1), Zone::Battlefield)]);
        let source = state.battlefield().find(|card| card.controller == a && card.definition == small).unwrap().reference();
        let subject = state.battlefield().find(|card| card.definition == big).unwrap().reference();
        let (event, _) = w8_emit_entry(&mut state, &catalog, subject);
        let check = |state: &State, comparison| entry_comparison_holds(state, &catalog, comparison, source, a, subject, event).unwrap();
        assert!(check(&state, EntryComparison::OtherGreaterPower));
        assert!(!check(&state, EntryComparison::ControlledOneOne));
        assert!(check(&state, EntryComparison::TwoOtherCreatures));
        assert!(check(&state, EntryComparison::OtherUncastNontoken));
        assert!(!check(&state, EntryComparison::SelfOrControlledNonhandCast));
        state.move_object(source, Zone::Graveyard, None).unwrap();
        assert!(!check(&state, EntryComparison::OtherGreaterPower));
        assert!(!check(&state, EntryComparison::TwoOtherCreatures));
    }

    #[test]
    fn same_turn_attack_fires_once_per_declaration_and_revalidates_after_roundtrip() {
        use crate::game::artifacts::{ManaColor, fixture_catalog_v6};
        use crate::game::events;
        let id = "00000000-0000-0000-0000-000000000777";
        let mut def = w8_base_card(id, "Attack watcher", vec![CardType::Creature], vec![],
            vec![ManaColor::White], false, Some(2));
        let ability = format!("{id}:delayed:0");
        def.abilities.push(AbilityDefinition {
            id: ability.clone(), kind: AbilityKind::Triggered { event: TriggerEvent::DelayedBoundary },
            targets: vec![], instructions: vec![Operation::UntapControlledCreaturesOnAttack],
            costs: None, modes: vec![], mode_count: None, min_modes: None, max_modes: None,
            allow_repeat_modes: false, target_groups: vec![],
        });
        let catalog = fixture_catalog_v6(vec![def]).unwrap();
        let a = SeatId(0);
        let mut state = w8_state(&catalog, vec![(id, a, Zone::Battlefield), (id, a, Zone::Battlefield)]);
        events::enable_event_time(&mut state).unwrap();
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = a;
        state.scheduler.turn.step = Step::Opening;
        state.scheduler.step_occurrence = 0;
        emit(&mut state, EventKind::Scheduler(SchedulerEvent::TurnBegan { active:a, number:1 })).unwrap();
        state.scheduler.turn.step = Step::PrecombatMain;
        state.scheduler.step_occurrence = 1;
        let cause = events::publish_step(&mut state, &catalog, 1, a, Step::PrecombatMain).unwrap();
        events::schedule_registered_trigger(
            &mut state, &catalog, events::DelayClock::SameTurnAttack { turn:1, attacker:a },
            TriggerSpec { source:None, controller:a, card:id.into(), ability }, cause,
            events::DelayedRegistration { repetition:events::DelayRepetition::Once,
                expires_turn:Some(1), referred:vec![] },
        ).unwrap();
        state.scheduler.turn.step = Step::DeclareAttackers;
        state.scheduler.step_occurrence += 1;
        events::publish_step(&mut state, &catalog, 1, a, Step::DeclareAttackers).unwrap();
        let fired = |state: &State| events::journal(state).iter()
            .filter(|row| matches!(row.kind, EventKind::DelayedTriggerFired { .. })).count();
        publish_attack_declaration(&mut state, &catalog, AttackDeclaration {active:a,members:vec![]}, vec![]).unwrap();
        assert_eq!(fired(&state), 0);
        let members: Vec<_> = state.battlefield().map(|card| DeclaredAttack {
            had_counter: card.counters.values().any(|count| *count > 0),
            attached_attack_sources: Vec::new(),
            facts: current_characteristics(&state, &catalog, card.reference()).unwrap().unwrap(),
            recipient: AttackRecipient::Player(SeatId(1)), commander:None, token:None, equipment:vec![], saddled:false,
        }).collect();
        let attackers: Vec<_> = members.iter().map(|row| AttackAssignment {
            attacker:row.facts.reference, defender:SeatId(1), permanent:None,
        }).collect();
        for _ in 0..2 {
            publish_attack_declaration(&mut state, &catalog,
                AttackDeclaration {active:a,members:members.clone()}, attackers.clone()).unwrap();
            assert_eq!(fired(&state), 1);
            let reopened: State = serde_json::from_slice(&serde_json::to_vec(&state).unwrap()).unwrap();
            events::triggers::validate_delayed_firings(&reopened).unwrap();
        }
    }

    #[test]
    fn w8_creature_attacks_env_subjects_match_and_respect_journal() {
        use crate::game::artifacts::{ManaColor, fixture_catalog_v6};

        const A: SeatId = SeatId(0);
        const B: SeatId = SeatId(1);
        const SRC: &str = "72000000-0000-0000-0000-000000000001";
        const LEGEND: &str = "72000000-0000-0000-0000-000000000002";
        const DINO: &str = "72000000-0000-0000-0000-000000000003";
        const CURSE: &str = "72000000-0000-0000-0000-000000000004";
        const AURA: &str = "72000000-0000-0000-0000-000000000005";

        let catalog = fixture_catalog_v6(vec![
            w8_base_card(SRC, "Aurelia", vec![CardType::Creature], vec!["Angel"], vec![ManaColor::Red], true, Some(3)),
            w8_base_card(LEGEND, "Merry", vec![CardType::Creature], vec!["Halfling"], vec![ManaColor::White], true, Some(2)),
            w8_base_card(DINO, "Other Dino", vec![CardType::Creature], vec!["Dinosaur"], vec![ManaColor::Green], false, Some(3)),
            w8_base_card(CURSE, "Curse", vec![CardType::Enchantment], vec!["Aura"], vec![ManaColor::Green], false, None),
            w8_base_card(AURA, "Glove", vec![CardType::Artifact], vec!["Equipment"], vec![], false, None),
        ])
        .unwrap();

        let mut state = w8_state(
            &catalog,
            vec![
                (SRC, A, Zone::Battlefield),
                (LEGEND, A, Zone::Battlefield),
                (CURSE, A, Zone::Battlefield),
                (AURA, A, Zone::Battlefield),
            ],
        );

        let src = state.battlefield().find(|c| c.definition == SRC).unwrap().reference();
        let legend = state.battlefield().find(|c| c.definition == LEGEND).unwrap().reference();
        let curse = state.battlefield().find(|c| c.definition == CURSE).unwrap().reference();
        let aura = state.battlefield().find(|c| c.definition == AURA).unwrap().reference();
        state.object_mut(curse).unwrap().attached_to = Some(AttachmentTarget::Player(B));
        state.object_mut(aura).unwrap().attached_to = Some(AttachmentTarget::Object(src));

        let src_facts = current_characteristics(&state, &catalog, src).unwrap().unwrap();
        let legend_facts = current_characteristics(&state, &catalog, legend).unwrap().unwrap();

        // Turn 1, first combat phase
        emit(&mut state, EventKind::Scheduler(SchedulerEvent::TurnBegan { active: A, number: 1 })).unwrap();
        emit(&mut state, EventKind::Scheduler(SchedulerEvent::StepBegan { active: A, step: Step::BeginningCombat })).unwrap();
        let decl1 = emit(
            &mut state,
            EventKind::Combat(CombatEvent::AttackersDeclared {
                player: A,
                attackers: Vec::new(),
                declaration: Some(AttackDeclaration {
                    active: A,
                    members: vec![
                        DeclaredAttack {
                            attached_attack_sources: vec![(aura, A)],
                            facts: src_facts.clone(),
                            recipient: AttackRecipient::Player(B),
                            commander: None,
                            token: None,
                            equipment: Vec::new(),
                            had_counter: false,
                            saddled: false,
                        },
                        DeclaredAttack {
                            attached_attack_sources: Vec::new(),
                            facts: legend_facts.clone(),
                            recipient: AttackRecipient::Player(B),
                            commander: None,
                            token: None,
                            equipment: Vec::new(),
                            had_counter: false,
                            saddled: false,
                        },
                    ],
                }),
            }),
        )
        .unwrap();

        let unblocked = emit(&mut state, EventKind::Combat(CombatEvent::AttackersUnblocked {
            declaration: decl1, attackers: vec![src],
        })).unwrap();
        let unblocked_subscription = sub(Timing::Unblocked { subject: AttackSubject::Source });
        let verify_unblocked = |cause, source, member, attacker, recipient| {
            let occurrence = Trigger {
                id: crate::game::events::TriggerId(1),
                source: Some(source),
                controller: A,
                card: SRC.into(),
                ability: format!("{SRC}:watch"),
                cause,
                context: TriggerContext::Attack {
                    declaration: decl1, member, attacker, recipient,
                },
                source_damage: None,
                discovery: None,
                reflexive_body: Vec::new(),
                reflexive_paid_x: None,
                granted: false,
            };
            bound_timing_subscription(&state, &catalog, &occurrence, &unblocked_subscription, source).unwrap()
        };
        let defender = AttackRecipient::Player(B);
        assert!(verify_unblocked(unblocked, src, 0, src, defender));
        assert!(!verify_unblocked(decl1, src, 0, src, defender));
        assert!(!verify_unblocked(unblocked, legend, 1, legend, defender));
        assert!(!verify_unblocked(unblocked, src, 1, src, defender));
        assert!(!verify_unblocked(unblocked, src, 0, src, AttackRecipient::Player(A)));

        // A matching first member cannot authorize a different attacker or recipient.
        let mut subscription = sub(Timing::Attack {
            subject: AttackSubject::PlayerAttacks {
                attacker: PlayerAttackedAttacker::Any,
                min_attackers: 1,
            },
        });
        subscription.cardinality = Cardinality::OneOrMore;
        subscription.validate().unwrap();
        let verify = |subscription: &crate::game::events::Subscription, attacker, recipient| {
            let trigger = Trigger {
                id: crate::game::events::TriggerId(1),
                source: Some(src),
                controller: A,
                card: SRC.into(),
                ability: format!("{SRC}:watch"),
                cause: decl1,
                context: TriggerContext::Attack {
                    declaration: decl1, member: 0, attacker, recipient,
                },
                source_damage: None,
                discovery: None,
                reflexive_body: Vec::new(),
                reflexive_paid_x: None,
                granted: false,
            };
            bound_timing_subscription(&state, &catalog, &trigger, subscription, src).unwrap()
        };
        assert!(verify(&subscription, src, AttackRecipient::Player(B)));
        assert!(!verify(&subscription, legend, AttackRecipient::Player(B)));
        assert!(!verify(&subscription, src, AttackRecipient::Player(A)));

        let self_or_host = AttackSubject::SourceOrAttachedCreature;
        let host_subscription = sub(Timing::Attack { subject: self_or_host.clone() });
        host_subscription.validate().unwrap();
        assert!(verify(&host_subscription, src, AttackRecipient::Player(B)));
        assert!(!verify(&host_subscription, src, AttackRecipient::Player(A)));
        assert!(!verify(&host_subscription, legend, AttackRecipient::Player(B)));
        let has_trigger = |member, attacker, source, controller| {
            matches_attack_subject_in_state(
                &state, &catalog, decl1, member, attacker, source, controller, &self_or_host,
            ).unwrap()
        };
        assert!(has_trigger(0, src, src, A));
        assert!(has_trigger(0, src, aura, A));
        assert!(!has_trigger(1, legend, aura, A));
        assert!(!has_trigger(0, src, aura, B));
        assert!(!has_trigger(0, legend, aura, A));

        let legendary_pair = AttackSubject::TwoLegendaryAttackers;
        assert!(matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, src, A, &legendary_pair).unwrap());
        assert!(!matches_attack_subject_in_state(&state, &catalog, decl1, 1, legend, src, A, &legendary_pair).unwrap());
        assert!(!matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, src, A,
            &AttackSubject::TwoFlyingAttackers).unwrap());
        let per_player = |subtypes_all: Vec<String>| AttackSubject::QualifiedPlayerBatch {
            predicate: crate::game::artifacts::ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                subtypes_all,
                ..Default::default()
            },
        };
        let any = per_player(vec![]);
        let halfling = per_player(vec!["halfling".to_owned()]);
        let per_player_subscription = sub(Timing::Attack { subject: any.clone() });
        per_player_subscription.validate().unwrap();
        assert!(verify(&per_player_subscription, src, AttackRecipient::Player(B)));
        assert!(!verify(&per_player_subscription, src, AttackRecipient::Player(A)));
        assert!(!verify(&per_player_subscription, legend, AttackRecipient::Player(B)));
        let qualifies = |index, attack, subject: &AttackSubject| {
            matches_attack_subject_in_state(&state, &catalog, decl1, index, attack, src, A, subject).unwrap()
        };
        assert!(qualifies(0, src, &any));
        assert!(!qualifies(1, legend, &any));
        assert!(!qualifies(0, src, &halfling));
        assert!(qualifies(1, legend, &halfling));
        assert!(!qualifies(1, src, &halfling));
        let mut split = event_kind(&state, decl1).and_then(attack_declaration).unwrap().clone();
        split.members[0].token = Some(false);
        split.members[1].token = Some(true);
        split.members[1].recipient = AttackRecipient::Player(SeatId(2));
        let mut split_state = state.clone();
        let split_event = emit(&mut split_state, EventKind::Combat(CombatEvent::AttackersDeclared {
            player: A,
            attackers: Vec::new(),
            declaration: Some(split),
        })).unwrap();
        let nontokens = AttackSubject::QualifiedPlayerBatch {
            predicate: crate::game::artifacts::ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                token: Some(false),
                ..Default::default()
            },
        };
        assert!(matches_attack_subject_in_state(&split_state, &catalog, split_event, 0, src, src, A, &any).unwrap());
        assert!(matches_attack_subject_in_state(&split_state, &catalog, split_event, 1, legend, src, A, &any).unwrap());
        assert!(matches_attack_subject_in_state(&split_state, &catalog, split_event, 0, src, src, A, &nontokens).unwrap());
        assert!(!matches_attack_subject_in_state(&split_state, &catalog, split_event, 1, legend, src, A, &nontokens).unwrap());


        let sealed = crate::game::artifacts::ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            ..Default::default()
        };
        let qualified_recipient = AttackSubject::QualifiedPlayerOrPlaneswalker {
            predicate: crate::game::artifacts::ObjectPredicate {
                power: Some(crate::game::artifacts::object_predicate::PowerBound::AtMost(3)),
                ..sealed.clone()
            },
        };
        let counted_declaration = AttackSubject::QualifiedDeclaration {
            predicate: sealed,
            minimum: 3,
        };
        let mut spread = event_kind(&state, decl1).and_then(attack_declaration).unwrap().clone();
        spread.members[1].recipient = AttackRecipient::Object(combat::AttackedObject {
            permanent: combat::AttackedPermanent {
                object: obj(110, 1),
                kind: combat::AttackedPermanentKind::Planeswalker,
            },
            defending_player: B,
        });
        let mut battle_attacker = spread.members[0].clone();
        battle_attacker.facts.reference = obj(111, 1);
        battle_attacker.recipient = AttackRecipient::Object(combat::AttackedObject {
            permanent: combat::AttackedPermanent {
                object: obj(112, 1),
                kind: combat::AttackedPermanentKind::Battle,
            },
            defending_player: B,
        });
        spread.members.push(battle_attacker);
        let spread_event = emit(&mut split_state, EventKind::Combat(CombatEvent::AttackersDeclared {
            player: A,
            attackers: Vec::new(),
            declaration: Some(spread),
        })).unwrap();
        let at_occurrence = |event, index, attacker, subject| matches_attack_subject_in_state(
            &split_state, &catalog, event, index, attacker, src, A, subject,
        ).unwrap();
        assert!(at_occurrence(spread_event, 0, src, &qualified_recipient));
        assert!(at_occurrence(spread_event, 1, legend, &qualified_recipient));
        assert!(!at_occurrence(spread_event, 2, obj(111, 1), &qualified_recipient));
        assert!(at_occurrence(spread_event, 0, src, &counted_declaration));
        assert!(!at_occurrence(spread_event, 1, legend, &counted_declaration));
        assert!(!at_occurrence(decl1, 0, src, &counted_declaration));

        let grouped = AttackSubject::PlayerAttacked {
            attacker: PlayerAttackedAttacker::Opponent,
            defender: PlayerAttackedDefender::ControllerOrPlaneswalker,
            min_attackers: 2,
            per_player: false,
        };
        assert!(matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, src, B, &grouped).unwrap());
        assert!(!matches_attack_subject_in_state(&state, &catalog, decl1, 1, legend, src, B, &grouped).unwrap());
        assert!(!matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, src, A, &grouped).unwrap());
        let aim = |kind| AttackRecipient::Object(combat::AttackedObject {
            permanent: combat::AttackedPermanent { object: legend, kind },
            defending_player: B,
        });
        assert!(defends_player_or_walker(aim(combat::AttackedPermanentKind::Planeswalker), B));
        assert!(!defends_player_or_walker(aim(combat::AttackedPermanentKind::Battle), B));
        assert!(!defends_player_or_walker(aim(combat::AttackedPermanentKind::Planeswalker), A));

        // Karlach: fires once (member 0), deduplicated on member 1 during combat 1
        assert!(matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, src, A, &AttackSubject::ControlledFirstCombat { minimum: 1 }).unwrap());
        assert!(!matches_attack_subject_in_state(&state, &catalog, decl1, 1, legend, src, A, &AttackSubject::ControlledFirstCombat { minimum: 1 }).unwrap());
        // PlayerAttacks (CR 508.3c/d): fires once per declaration regardless of recipient count/kind.
        assert!(matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, src, A, &AttackSubject::PlayerAttacks { attacker: PlayerAttackedAttacker::Controller, min_attackers: 1 }).unwrap());
        assert!(!matches_attack_subject_in_state(&state, &catalog, decl1, 1, legend, src, A, &AttackSubject::PlayerAttacks { attacker: PlayerAttackedAttacker::Controller, min_attackers: 1 }).unwrap());
        assert!(!matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, src, A, &AttackSubject::PlayerAttacks { attacker: PlayerAttackedAttacker::Opponent, min_attackers: 1 }).unwrap());
        assert!(matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, src, A, &AttackSubject::PlayerAttacks { attacker: PlayerAttackedAttacker::Any, min_attackers: 2 }).unwrap());
        assert!(!matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, src, A, &AttackSubject::PlayerAttacks { attacker: PlayerAttackedAttacker::Any, min_attackers: 3 }).unwrap());
        // Aurelia/Godo: fires on first declared attack this turn
        assert!(matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, src, A, &AttackSubject::SourceFirstDeclaredAttackThisTurn).unwrap());
        // Merry: legendary co-attacker present
        assert!(matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, src, A, &AttackSubject::SelfWithLegendaryCoAttacker).unwrap());
        // Pugnacious Hammerskull: no other Dinosaur controlled
        assert!(matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, src, A, &AttackSubject::SelfWithoutOtherControlledSubtype { subtype: "dinosaur".to_string() }).unwrap());
        // Curse of Predation / Forsaken: fires per creature attacking enchanted player B (no player dedup)
        assert!(matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, curse, A, &AttackSubject::AttackingAttachedPlayer).unwrap());
        assert!(matches_attack_subject_in_state(&state, &catalog, decl1, 1, legend, curse, A, &AttackSubject::AttackingAttachedPlayer).unwrap());
        // Genji Glove / Hexplate Wallbreaker: first combat attached attacker
        assert!(matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, aura, A, &AttackSubject::AttachedFirstCombat).unwrap());
        // Glimmer Lens: attached attacker + co-attacker (2 total)
        assert!(matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, aura, A, &AttackSubject::AttachedWithMinAttackers { minimum: 2 }).unwrap());
        // Ironsoul Enforcer: 2 attackers -> NOT alone
        assert!(!matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, src, A, &AttackSubject::SourceOrControlledCommanderAlone).unwrap());

        // Second combat phase same turn: Karlach, Genji Glove, & Aurelia must NOT fire!
        emit(&mut state, EventKind::Scheduler(SchedulerEvent::StepBegan { active: A, step: Step::BeginningCombat })).unwrap();
        let decl2 = emit(
            &mut state,
            EventKind::Combat(CombatEvent::AttackersDeclared {
                player: A,
                attackers: Vec::new(),
                declaration: Some(AttackDeclaration {
                    active: A,
                    members: vec![DeclaredAttack {
                        attached_attack_sources: Vec::new(),
                        facts: src_facts.clone(),
                        recipient: AttackRecipient::Player(B),
                        commander: None,
                        token: None,
                        equipment: Vec::new(),
                        had_counter: false,
                        saddled: false,
                    }],
                }),
            }),
        )
        .unwrap();
        assert!(!matches_attack_subject_in_state(&state, &catalog, decl2, 0, src, src, A, &AttackSubject::ControlledFirstCombat { minimum: 1 }).unwrap());
        assert!(!matches_attack_subject_in_state(&state, &catalog, decl2, 0, src, aura, A, &AttackSubject::AttachedFirstCombat).unwrap());
        assert!(!matches_attack_subject_in_state(&state, &catalog, decl2, 0, src, aura, A, &AttackSubject::AttachedWithMinAttackers { minimum: 2 }).unwrap());
        assert!(!matches_attack_subject_in_state(&state, &catalog, decl2, 0, src, src, A, &AttackSubject::SourceFirstDeclaredAttackThisTurn).unwrap());
        // Replay-stability: decl1 STILL evaluates true for combat 1 even after combat 2 started!
        assert!(matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, src, A, &AttackSubject::ControlledFirstCombat { minimum: 1 }).unwrap());
        assert!(matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, aura, A, &AttackSubject::AttachedFirstCombat).unwrap());
        assert!(matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, src, A, &AttackSubject::SourceFirstDeclaredAttackThisTurn).unwrap());
        // Ironsoul Enforcer: attacking alone matches.
        assert!(matches_attack_subject_in_state(&state, &catalog, decl2, 0, src, src, A, &AttackSubject::SourceOrControlledCommanderAlone).unwrap());
        // Curse attached to A does NOT match attack on B.
        state.object_mut(curse).unwrap().attached_to = Some(AttachmentTarget::Player(A));
        assert!(!matches_attack_subject_in_state(&state, &catalog, decl2, 0, src, curse, A, &AttackSubject::AttackingAttachedPlayer).unwrap());

        // Add a Dinosaur controlled by A: Pugnacious Hammerskull now fails to match.
        let mut dino_state = w8_state(&catalog, vec![(SRC, A, Zone::Battlefield), (DINO, A, Zone::Battlefield)]);
        let d_src = dino_state.battlefield().find(|c| c.definition == SRC).unwrap().reference();
        let d_src_facts = current_characteristics(&dino_state, &catalog, d_src).unwrap().unwrap();
        let d_decl = emit(
            &mut dino_state,
            EventKind::Combat(CombatEvent::AttackersDeclared {
                player: A,
                attackers: Vec::new(),
                declaration: Some(AttackDeclaration {
                    active: A,
                    members: vec![DeclaredAttack {
                        attached_attack_sources: Vec::new(),
                        facts: d_src_facts,
                        recipient: AttackRecipient::Player(B),
                        commander: None,
                        token: None,
                        equipment: Vec::new(),
                        had_counter: false,
                        saddled: false,
                    }],
                }),
            }),
        )
        .unwrap();
        assert!(!matches_attack_subject_in_state(&dino_state, &catalog, d_decl, 0, d_src, d_src, A, &AttackSubject::SelfWithoutOtherControlledSubtype { subtype: "dinosaur".to_string() }).unwrap());
    }

    #[test]
    fn self_exerted_links_only_matching_program_and_fails_closed() {
        let controller = SeatId(0);
        let card_id = "04dc245b-011f-4207-ab5c-1528037200f5";
        let key_a = format!("{card_id}:trigger:front:n2");
        let key_b = format!("{card_id}:trigger:front:n3");
        let mut creature = w8_base_card(
            card_id,
            "Nef-Crop Entangler",
            vec![CardType::Creature],
            vec![],
            vec![],
            false,
            Some(1),
        );
        creature.abilities.push(AbilityDefinition {
            id: key_a.clone(),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub(Timing::SelfExerted {
                    linked_program: key_a.clone(),
                })),
            },
            targets: vec![],
            instructions: vec![Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        creature.abilities.push(AbilityDefinition {
            id: key_b.clone(),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub(Timing::SelfExerted {
                    linked_program: key_b.clone(),
                })),
            },
            targets: vec![],
            instructions: vec![Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![creature]).unwrap();
        let mut state = w8_state(&catalog, vec![(card_id, controller, Zone::Battlefield)]);
        let self_ref = state
            .card(state.objects_in(controller, Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let exert_event = publish_exerted(&mut state, &catalog, self_ref, &key_a)
            .unwrap()
            .expect("exert emits EventKind::PermanentExerted");
        let discovered: Vec<Trigger> = super::super::journal(&state)
            .iter()
            .filter_map(|event| match &event.kind {
                EventKind::TriggerDiscovered { occurrence }
                    if event.cause == Some(exert_event) =>
                {
                    Some(occurrence.clone())
                }
                _ => None,
            })
            .collect();
        assert_eq!(discovered.len(), 1);
        assert_eq!(discovered[0].ability, key_a);
        let sub_a = sub(Timing::SelfExerted {
            linked_program: key_a,
        });
        let sub_b = sub(Timing::SelfExerted {
            linked_program: key_b,
        });
        assert!(
            bound_self_exerted_subscription(&state, &catalog, &discovered[0], &sub_a, self_ref)
                .unwrap()
        );
        assert!(
            !bound_self_exerted_subscription(&state, &catalog, &discovered[0], &sub_b, self_ref)
                .unwrap()
        );
        assert!(
            !bound_self_exerted_subscription(
                &state,
                &catalog,
                &discovered[0],
                &sub_a,
                obj(999, 1),
            )
            .unwrap()
        );
    }

    #[test]
    fn granted_spell_trigger_fires_validates_and_expires_on_eot_and_departure() {
        use crate::game::artifacts::continuous::GrantedAbility;
        use crate::game::layers::{Modifier, add_until_end_of_turn, expire_end_of_turn, prune_stale_modifiers};

        let controller = SeatId(0);
        let creature_id = "00000000-0000-0000-0000-000000000201";
        let spell_id = "00000000-0000-0000-0000-000000000202";
        let granted_id = "trigger:front:n1:granted";

        let creature = w8_base_card(
            creature_id,
            "Grant Target Bear",
            vec![CardType::Creature],
            vec![],
            vec![],
            false,
            Some(2),
        );
        let embedded_trigger = AbilityDefinition {
            id: granted_id.into(),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub(Timing::DamageDealtToSelf { combat: None })),
            },
            targets: Vec::new(),
            instructions: vec![Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let mut spell = w8_base_card(
            spell_id,
            "Strength of Will Fixture",
            vec![CardType::Instant],
            vec![],
            vec![],
            false,
            None,
        );
        spell.abilities = vec![AbilityDefinition {
            id: format!("{spell_id}:spell:front"),
            kind: AbilityKind::Spell,
            targets: vec![crate::game::artifacts::TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
            }],
            instructions: vec![Operation::ModifyTarget {
                target: 0,
                condition: None,
                modifier: Modifier {
                    power: 0,
                    toughness: 0,
                    keywords: vec![crate::game::artifacts::Keyword::Indestructible],
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                    granted_abilities: vec![GrantedAbility::Triggered {
                        ability_id: granted_id.into(),
                        event: "damage.received".into(),
                        label: "Whenever this creature is dealt damage, draw a card.".into(),
                        body: Some(Box::new(embedded_trigger.clone())),
                    }],
                },
            }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }];
        assert!(
            spell
                .abilities
                .iter()
                .all(|ab| !matches!(ab.kind, AbilityKind::Triggered { .. }))
        );

        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![creature, spell]).unwrap();
        let mut state = w8_state(&catalog, vec![(creature_id, controller, Zone::Battlefield)]);
        let target_ref = state
            .card(state.objects_in(controller, Zone::Battlefield)[0])
            .unwrap()
            .reference();

        let modifier = Modifier {
            power: 0,
            toughness: 0,
            keywords: vec![crate::game::artifacts::Keyword::Indestructible],
            remove_keywords: Vec::new(),
            protection: Vec::new(),
            granted_abilities: vec![GrantedAbility::Triggered {
                ability_id: granted_id.into(),
                event: "damage.received".into(),
                label: "Whenever this creature is dealt damage, draw a card.".into(),
                body: Some(Box::new(embedded_trigger)),
            }],
        };
        add_until_end_of_turn(&mut state, &catalog, target_ref, modifier.clone()).unwrap();

        let dmg_event = emit(
            &mut state,
            EventKind::Damage {
                source: DamageSource {
                    object: None,
                    controller: SeatId(1),
                    keywords: super::super::DamageKeywords::default(),
                    colors: super::super::SourceColors::default(),
                    protection_creature: None,
                },
                target: DamageTarget::Object(target_ref),
                attempted: 2,
                dealt: 2,
                combat: false,
                assigned_target: None,
                combat_source: None,
                affected: Some(controller),
                equipment: Vec::new(),
            },
        )
        .unwrap();
        discover_dealt(&mut state, &catalog, dmg_event, DamageTarget::Object(target_ref), false)
            .unwrap();

        let waiting = super::super::triggers::waiting_triggers_for_source(&state, target_ref);
        assert_eq!(waiting.len(), 1);
        let trig = &waiting[0];
        assert!(trig.granted);
        assert_eq!(trig.source, Some(target_ref));
        assert_eq!(trig.controller, controller);
        assert_eq!(trig.ability, granted_id);
        assert_eq!(trig.reflexive_body, vec![Operation::Draw { amount: 1 }]);
        state.events.triggers.validate_catalog(&catalog).unwrap();
        validate_trigger_receipt(&state, &catalog, trig).unwrap();

        // CR 514.2 cleanup expiration removes the granted trigger.
        expire_end_of_turn(&mut state);
        let dmg_after_eot = emit(
            &mut state,
            EventKind::Damage {
                source: DamageSource {
                    object: None,
                    controller: SeatId(1),
                    keywords: super::super::DamageKeywords::default(),
                    colors: super::super::SourceColors::default(),
                    protection_creature: None,
                },
                target: DamageTarget::Object(target_ref),
                attempted: 1,
                dealt: 1,
                combat: false,
                assigned_target: None,
                combat_source: None,
                affected: Some(controller),
                equipment: Vec::new(),
            },
        )
        .unwrap();
        discover_dealt(
            &mut state,
            &catalog,
            dmg_after_eot,
            DamageTarget::Object(target_ref),
            false,
        )
        .unwrap();
        assert_eq!(
            super::super::triggers::waiting_triggers_for_source(&state, target_ref).len(),
            1
        );

        // CR 611.2 / 400.7 zone departure prunes the timed modifier immediately.
        add_until_end_of_turn(&mut state, &catalog, target_ref, modifier).unwrap();
        assert_eq!(state.continuous_effects.len(), 1);
        state
            .move_object(target_ref, Zone::Graveyard, Some(controller))
            .unwrap();
        assert_eq!(prune_stale_modifiers(&mut state), 1);
        assert!(state.continuous_effects.is_empty());
    }

    #[test]
    fn graveyard_ferocious_combat_trigger_rechecks_power_under_the_same_controller() {
        use crate::game::artifacts::{ManaCost, RecipientRef, fixture_ability, fixture_catalog_v6};
        use crate::game::artifacts::object_predicate::{ControllerRelation, PowerBound};
        use crate::game::artifacts::quantity::{QueryDomain, QueryQuantity, QueryReduction};
        use crate::game::events::{InterveningCondition, SourceRoster, StepPlayer};

        let source_id = "00000000-0000-4000-8000-000000000915";
        let power_id = "00000000-0000-4000-8000-000000000916";
        let you = SeatId(0);
        let other = SeatId(1);
        let mut card = w8_base_card(
            source_id, "Combat return", vec![CardType::Creature], vec![], vec![], false, Some(2),
        );
        let power = w8_base_card(
            power_id, "Large creature", vec![CardType::Creature], vec![], vec![], false, Some(4),
        );
        let mut subscription = sub(Timing::Step {
            step: Step::BeginningCombat, player: StepPlayer::Owner,
            only_first_postcombat_main: false,
        });
        let guard = InterveningCondition::BattlefieldCountAtLeast {
            minimum: 1,
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                    controller: ControllerRelation::ContextController,
                    power: Some(PowerBound::AtLeast(4)),
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::Count,
            },
        };
        subscription.source = SourceRoster::Graveyard;
        subscription.intervening = Some(guard.clone());
        assert!(subscription.is_graveyard_power_combat_step());
        let mut wrong = subscription.clone();
        if let Some(InterveningCondition::BattlefieldCountAtLeast { quantity, .. }) = &mut wrong.intervening {
            quantity.predicate.controller = ControllerRelation::Any;
        }
        assert!(wrong.validate().is_err());
        card.abilities.push(fixture_ability(
            format!("{source_id}:return"),
            AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) },
            vec![],
            vec![Operation::OfferOptionalManaPayment {
                payer: RecipientRef::Controller,
                price: ManaCost { generic: 0, colored: [0, 0, 0, 1, 0, 0] },
                then_body: vec![Operation::ReanimateSourceUntapped],
                else_body: vec![],
            }],
        ));
        let catalog = fixture_catalog_v6(vec![card, power]).unwrap();
        let mut state = w8_state(&catalog, vec![
            (source_id, you, Zone::Graveyard), (power_id, you, Zone::Battlefield),
            (power_id, other, Zone::Battlefield),
        ]);
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = you;
        state.scheduler.turn.step = Step::BeginningCombat;
        super::super::enable_event_time(&mut state).unwrap();
        let source = state.card(state.objects_in(you, Zone::Graveyard)[0]).unwrap().reference();
        let large = state.card(state.objects_in(you, Zone::Battlefield)[0]).unwrap().reference();
        let event = publish_step(&mut state, &catalog, 1, you, Step::BeginningCombat).unwrap();
        let waiting = super::super::triggers::waiting_triggers_for_source(&state, source);
        assert_eq!(waiting.len(), 1);
        assert_eq!(waiting[0].cause, event);
        validate_trigger_receipt(&state, &catalog, &waiting[0]).unwrap();
        let context = MatchContext { controller: you, source: Some(source) };
        assert!(guard.holds(&state, &catalog, context).unwrap());
        state.move_object(large, Zone::Graveyard, Some(you)).unwrap();
        assert!(!guard.holds(&state, &catalog, context).unwrap());
    }

    #[test]
    fn upkeep_distinct_creature_names_guard_rechecks_live_battlefield() {
        use crate::game::artifacts::{fixture_ability, fixture_catalog_v6, Operation};
        use crate::game::artifacts::quantity::{
            ConditionSubject, PublicCondition, QueryDomain, QueryQuantity, QueryReduction,
        };
        use crate::game::artifacts::trigger::PlayerRelation;
        use crate::game::artifacts::RecipientRef;
        use crate::game::events::{InterveningCondition, StepPlayer};
        let player = SeatId(0);
        let opponent = SeatId(1);
        let source_id = "66000000-0000-4000-8000-000000000111";
        let names = [
            ("66000000-0000-4000-8000-000000000112", "First Demon"),
            ("66000000-0000-4000-8000-000000000113", "Second Demon"),
            ("66000000-0000-4000-8000-000000000114", "Third Demon"),
            ("66000000-0000-4000-8000-000000000115", "Fourth Demon"),
        ];
        let mut source = w8_base_card(source_id, "Name Threshold", vec![CardType::Enchantment],
            vec![], vec![], false, None);
        let guard = InterveningCondition::Public {
            condition: PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                quantity: QueryQuantity {
                    domain: QueryDomain::Battlefield,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        subtypes_all: vec!["demon".into()],
                        controller: ControllerRelation::ContextController,
                        ..ObjectPredicate::default()
                    },
                    reduction: QueryReduction::DistinctPublicNames,
                },
                minimum: 4,
            },
        };
        let mut subscription = sub(Timing::Step {
            step: Step::Upkeep,
            player: StepPlayer::Controller(PlayerRelation::Controller),
            only_first_postcombat_main: false,
        });
        subscription.intervening = Some(guard.clone());
        source.abilities.push(fixture_ability(format!("{source_id}:threshold"),
            AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) },
            vec![], vec![Operation::WinGame { recipient: RecipientRef::Controller }]));
        let mut definitions = vec![source];
        definitions.extend(names.map(|(id, name)| w8_base_card(id, name, vec![CardType::Creature],
            vec!["demon"], vec![], false, Some(2))));
        let catalog = fixture_catalog_v6(definitions).unwrap();
        let mut state = w8_state(&catalog, vec![
            (source_id, player, Zone::Battlefield), (names[0].0, player, Zone::Battlefield),
            (names[0].0, player, Zone::Battlefield), (names[1].0, player, Zone::Battlefield),
            (names[2].0, player, Zone::Battlefield), (names[3].0, opponent, Zone::Battlefield),
            (names[3].0, player, Zone::Hand),
        ]);
        super::super::enable_event_time(&mut state).unwrap();
        let source = state.card(state.objects_in(player, Zone::Battlefield)[0]).unwrap().reference();
        let context = MatchContext { controller: player, source: Some(source) };
        assert!(!guard.holds(&state, &catalog, context).unwrap());
        let fourth = state.card(state.objects_in(player, Zone::Hand)[0]).unwrap().reference();
        let fourth = state.move_object(fourth, Zone::Battlefield, Some(player)).unwrap();
        begin_receipted_test_turn(&mut state, player);
        let event = enter_receipted_test_step(&mut state, &catalog, Step::Upkeep);
        let waiting = super::super::triggers::waiting_triggers_for_source(&state, source);
        assert_eq!(waiting.len(), 1);
        assert_eq!(waiting[0].cause, event);
        validate_trigger_receipt(&state, &catalog, &waiting[0]).unwrap();
        state.move_object(fourth, Zone::Graveyard, Some(player)).unwrap();
        assert!(!guard.holds(&state, &catalog, context).unwrap());
    }

    #[test]
    fn committed_life_gain_uses_player_turn_history_across_source_entry_and_restore() {
        use crate::game::artifacts::{fixture_ability, fixture_catalog_v6};
        use crate::game::events::{LifeGainScope, SourceRoster, apply_life_gain, validate_waiting_trigger_receipts};
        let id = "00000000-0000-4000-8000-000000000913";
        let you = SeatId(0);
        let opponent = SeatId(1);
        let mut card = w8_base_card(
            id, "Life gain observer", vec![CardType::Creature], vec![], vec![], false, Some(2),
        );
        for (name, scope, source) in [
            ("first-own-turn", LifeGainScope::FirstOnControllerTurn, SourceRoster::Battlefield),
            ("first", LifeGainScope::FirstForController, SourceRoster::Graveyard),
            ("first-on-battlefield", LifeGainScope::FirstForController, SourceRoster::Battlefield),
            ("opponent", LifeGainScope::Opponent, SourceRoster::Graveyard),
        ] {
            let mut subscription = sub(Timing::LifeGain { scope });
            subscription.source = source;
            card.abilities.push(fixture_ability(
                format!("{id}:{name}"),
                AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) },
                vec![], vec![Operation::Draw { amount: 1 }],
            ));
        }
        let catalog = fixture_catalog_v6(vec![card]).unwrap();
        let mut state = w8_state(&catalog, vec![
            (id, you, Zone::Hand), (id, you, Zone::Graveyard), (id, you, Zone::Battlefield),
        ]);
        super::super::enable_event_time(&mut state).unwrap();
        crate::game::scheduler::initialize_fixture(&catalog, &mut state).unwrap();
        let grave = state.card(state.objects_in(you, Zone::Graveyard)[0]).unwrap().reference();
        let hand = state.card(state.objects_in(you, Zone::Hand)[0]).unwrap().reference();
        let present = state.card(state.objects_in(you, Zone::Battlefield)[0]).unwrap().reference();
        apply_life_gain(&mut state, &catalog, opponent, 1, None).unwrap();
        apply_life_gain(&mut state, &catalog, you, 2, None).unwrap();
        let move_to_battlefield = crate::game::events::ZoneProposal::for_object(
            &state, hand, Zone::Battlefield, Some(you),
        ).unwrap();
        let late = crate::game::events::move_zone(&mut state, &catalog, move_to_battlefield).unwrap().object;
        apply_life_gain(&mut state, &catalog, you, 3, None).unwrap();

        let early = super::super::triggers::waiting_triggers_for_source(&state, present);
        assert_eq!(early.len(), 2);
        assert!(early.iter().any(|trigger| trigger.ability.ends_with(":first-on-battlefield")));
        assert!(super::super::triggers::waiting_triggers_for_source(&state, late).is_empty());
        let grave_receipts = super::super::triggers::waiting_triggers_for_source(&state, grave);
        assert_eq!(grave_receipts.len(), 2);
        assert!(grave_receipts.iter().any(|trigger| trigger.ability.ends_with(":first")));
        assert!(grave_receipts.iter().any(|trigger| trigger.ability.ends_with(":opponent")));
        assert_eq!(state.events.triggers.waiting().count(), 4);

        let saved = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        let restored = serde_json::from_slice::<crate::game::state::Snapshot>(&saved)
            .unwrap().restore(&catalog).unwrap();
        validate_waiting_trigger_receipts(&restored, &catalog).unwrap();
        let first = grave_receipts.iter().find(|trigger| trigger.ability.ends_with(":first")).unwrap();
        assert!(matches_life_gain(&restored, first.cause, you, LifeGainScope::FirstOnControllerTurn));
        let last_gain = super::super::journal(&restored).iter().rev().find(|row|
            matches!(row.kind, EventKind::LifeGained { seat, amount: 3, .. } if seat == you)
        ).unwrap().id;
        assert!(!matches_life_gain(&restored, last_gain, you, LifeGainScope::FirstForController));
    }

    #[test]
    fn graveyard_surveil_observation_distinguishes_actor_and_original_source_zone() {
        use crate::game::artifacts::{fixture_ability, fixture_catalog_v6};
        use crate::game::artifacts::trigger::PlayerRelation;
        use crate::game::events::{
            CommittedLibraryAction, LibraryActionKind, LibraryTiming, SourceRoster,
            publish_library_result, validate_waiting_trigger_receipts,
        };
        let id = "00000000-0000-4000-8000-000000000914";
        let you = SeatId(0);
        let other = SeatId(1);
        let mut card = w8_base_card(
            id, "Surveil observer", vec![CardType::Creature], vec![], vec![], false, Some(2),
        );
        let mut subscription = sub(Timing::Library {
            action: LibraryTiming::SurveilPlayer, player: PlayerRelation::Controller,
        });
        subscription.source = SourceRoster::Graveyard;
        card.abilities.push(fixture_ability(
            format!("{id}:surveil"),
            AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) },
            vec![], vec![Operation::Draw { amount: 1 }],
        ));
        let catalog = fixture_catalog_v6(vec![card]).unwrap();
        let mut state = w8_state(&catalog, vec![(id, you, Zone::Battlefield), (id, you, Zone::Graveyard)]);
        super::super::enable_event_time(&mut state).unwrap();
        let grave = state.card(state.objects_in(you, Zone::Graveyard)[0]).unwrap().reference();
        let publish = |state: &mut State, actor, kind| {
            publish_library_result(state, &catalog, CommittedLibraryAction {
                actor, library_owner: actor, kind, cause: None,
            }).unwrap()
        };
        let surveil = LibraryActionKind::Surveil { requested: 1, looked: 0, graveyard: 0 };
        publish(&mut state, other, surveil);
        publish(&mut state, you, LibraryActionKind::Scry { requested: 1, looked: 0, bottom: 0 });
        assert!(!has_waiting_triggers(&state));
        let event = publish(&mut state, you, surveil);
        assert_eq!(state.events.triggers.waiting().count(), 1);
        let waiting = super::super::triggers::waiting_triggers_for_source(&state, grave);
        assert_eq!(waiting[0].cause, event);
        let saved = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        let restored = serde_json::from_slice::<crate::game::state::Snapshot>(&saved)
            .unwrap().restore(&catalog).unwrap();
        validate_waiting_trigger_receipts(&restored, &catalog).unwrap();
    }

    #[test]
    fn dungeon_completion_orders_owner_observers_at_real_bottom_room_retirement() {
        use crate::game::artifacts::{fixture_ability, fixture_catalog_v6};
        use crate::game::effects::dungeon::{VentureProgress, rooms, tests::pick};
        use crate::game::events::SourceRoster;
        let id = "00000000-0000-4000-8000-000000000923";
        let owner = SeatId(0);
        let other = SeatId(1);
        let mut watcher = w8_base_card(
            id, "Dungeon completion observer", vec![CardType::Creature], vec![], vec![], false, Some(2),
        );
        for (name, source) in [("field", SourceRoster::Battlefield), ("grave", SourceRoster::Graveyard)] {
            let mut subscription = sub(Timing::DungeonCompleted);
            subscription.source = source;
            watcher.abilities.push(fixture_ability(
                format!("{id}:{name}"), AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(subscription),
                }, vec![], vec![Operation::Draw { amount: 1 }],
            ));
        }
        let mut catalog = fixture_catalog_v6(vec![watcher]).unwrap();
        catalog.install_dungeon_test_programs().unwrap();
        let mut state = w8_state(&catalog, vec![
            (id, owner, Zone::Battlefield), (id, owner, Zone::Graveyard), (id, other, Zone::Battlefield),
        ]);
        super::super::enable_event_time(&mut state).unwrap();
        let choose = |state: &mut State, room| {
            let VentureProgress::Pending(request) = rooms::begin(&catalog, state, owner).unwrap()
                else { panic!("expected a normal dungeon choice") };
            rooms::resume(&catalog, state, request, &pick(room), owner).unwrap();
        };
        for room in ["lost_mine:0", "lost_mine:1", "lost_mine:3"] {
            choose(&mut state, room);
        }
        assert!(matches!(rooms::begin(&catalog, &mut state, owner).unwrap(), VentureProgress::Complete(_)));
        assert!(!state.events.triggers.waiting().any(|row| row.card == id));
        choose(&mut state, "tomb:0");
        let waiting: Vec<_> = state.events.triggers.waiting().filter(|row| row.card == id).collect();
        assert_eq!(waiting.len(), 2);
        assert_eq!(waiting[0].cause, waiting[1].cause);
        for row in waiting {
            assert_eq!(row.controller, owner);
            validate_trigger_receipt(&state, &catalog, row).unwrap();
        }
        let snapshot = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        let restored = serde_json::from_slice::<crate::game::state::Snapshot>(&snapshot)
            .unwrap().restore(&catalog).unwrap();
        assert_eq!(restored.events.triggers.waiting().filter(|row| row.card == id).count(), 2);
    }

    #[test]
    fn library_observers_use_exact_seats_actions_and_saved_receipts() {
        use crate::game::artifacts::{fixture_ability, fixture_catalog_v6};
        use crate::game::artifacts::trigger::PlayerRelation;
        use crate::game::events::{
            CommittedLibraryAction, LibraryActionKind, LibraryTiming, publish_library_result,
            validate_waiting_trigger_receipts,
        };

        let id = "00000000-0000-4000-8000-000000000903";
        let mut card = w8_base_card(
            id, "Library observer", vec![CardType::Enchantment], vec![], vec![], false, None,
        );
        let you = SeatId(0);
        let opponent = SeatId(1);
        for (name, action, player, limit) in [
            ("own-search", LibraryTiming::OwnLibrarySearcher, PlayerRelation::Opponent, None),
            ("your-scry", LibraryTiming::ScryPlayer, PlayerRelation::Controller,
                Some(UsageLimit::OncePerTurnLiveIncarnation)),
        ] {
            let mut subscription = sub(Timing::Library { action, player });
            subscription.limit = limit;
            card.abilities.push(fixture_ability(
                format!("{id}:{name}"),
                AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) },
                vec![], vec![Operation::Draw { amount: 1 }],
            ));
        }
        let catalog = fixture_catalog_v6(vec![card]).unwrap();
        let mut state = w8_state(&catalog, vec![(id, you, Zone::Battlefield)]);
        super::super::enable_event_time(&mut state).unwrap();
        let source = state.battlefield().next().unwrap().reference();
        let publish = |state: &mut State, actor, library_owner, kind| {
            publish_library_result(state, &catalog, CommittedLibraryAction {
                actor, library_owner, kind, cause: None,
            }).unwrap()
        };

        let search = LibraryActionKind::Search { searched: true, moved: 0, shuffled: true };
        let skipped = LibraryActionKind::Search { searched: false, moved: 0, shuffled: true };
        publish(&mut state, you, you, search);
        publish(&mut state, opponent, opponent, skipped);
        let wrong_owner = publish(&mut state, opponent, you, search);
        let scry = LibraryActionKind::Scry { requested: 1, looked: 0, bottom: 0 };
        publish(&mut state, opponent, opponent, scry);
        assert!(!has_waiting_triggers(&state));

        let search_cause = publish(&mut state, opponent, opponent, search);
        let scry_cause = publish(&mut state, you, you, scry);
        publish(&mut state, you, you, scry);
        let waiting = super::super::triggers::waiting_triggers_for_source(&state, source);
        assert_eq!(waiting.len(), 2);
        assert_eq!(waiting[0].cause, search_cause);
        assert_eq!(waiting[1].cause, scry_cause);
        let saved = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        let restored = serde_json::from_slice::<crate::game::state::Snapshot>(&saved)
            .unwrap().restore(&catalog).unwrap();
        validate_waiting_trigger_receipts(&restored, &catalog).unwrap();

        let mut forged = waiting[0].clone();
        forged.cause = wrong_owner;
        forged.context = TriggerContext::Library { event: wrong_owner };
        assert!(validate_trigger_receipt(&restored, &catalog, &forged).is_err());
    }

    #[test]
    fn command_source_upkeep_observes_only_its_controller_and_exact_incarnation() {
        use crate::game::artifacts::{fixture_ability, fixture_catalog_v6};
        use crate::game::artifacts::trigger::PlayerRelation;
        use crate::game::events::{
            InterveningCondition, SourceRoster, StepPlayer, validate_waiting_trigger_receipts,
        };
        let id = "00000000-0000-4000-8000-000000000903";
        let mut card = w8_base_card(
            id, "Command upkeep observer", vec![CardType::Creature], vec![], vec![], true, Some(2),
        );
        let owner = SeatId(1);
        let timing = Timing::Step {
            step: Step::Upkeep, player: StepPlayer::Controller(PlayerRelation::Controller),
            only_first_postcombat_main: false,
        };
        let mut subscription = sub(timing);
        subscription.source = SourceRoster::Command;
        let guard = InterveningCondition::SourceInZone { zone: Zone::Command };
        subscription.intervening = Some(guard.clone());
        card.abilities.push(fixture_ability(
            format!("{id}:upkeep"),
            AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) },
            vec![], vec![Operation::Draw { amount: 1 }],
        ));
        let catalog = fixture_catalog_v6(vec![card]).unwrap();
        let mut state = w8_state(&catalog, vec![(id, owner, Zone::Command)]);
        super::super::enable_event_time(&mut state).unwrap();
        let source = state.card(state.objects_in(owner, Zone::Command)[0]).unwrap().reference();
        let begin_upkeep = |state: &mut State, active, number| {
            state.scheduler.turn.number = number;
            state.scheduler.turn.active = active;
            state.begin_player_turn(active).unwrap();
            emit(state, EventKind::Scheduler(SchedulerEvent::TurnBegan { active, number })).unwrap();
            state.scheduler.turn.step = Step::Upkeep;
            state.scheduler.step_occurrence += 1;
            let occurrence = state.scheduler.step_occurrence;
            state.begin_player_upkeep(active, number, occurrence).unwrap();
            publish_step(state, &catalog, number, active, Step::Upkeep).unwrap()
        };
        begin_upkeep(&mut state, SeatId(0), 1);
        assert!(!has_waiting_triggers(&state));

        let cause = begin_upkeep(&mut state, owner, 2);
        let waiting = super::super::triggers::waiting_triggers_for_source(&state, source);
        assert_eq!(waiting.len(), 1);
        assert_eq!(waiting[0].cause, cause);
        let saved = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        let restored = serde_json::from_slice::<crate::game::state::Snapshot>(&saved)
            .unwrap().restore(&catalog).unwrap();
        validate_waiting_trigger_receipts(&restored, &catalog).unwrap();
        let context = MatchContext { controller: owner, source: Some(source) };
        assert!(guard.holds(&restored, &catalog, context).unwrap());
        let mut moved = restored;
        moved.move_object(source, Zone::Hand, Some(owner)).unwrap();
        assert!(!guard.holds(&moved, &catalog, context).unwrap());
    }

    #[test]
    fn exile_counter_trigger_uses_owned_incarnation_and_each_time_counter() {
        use crate::game::artifacts::{fixture_ability, fixture_catalog_v6};
        let id = "00000000-0000-4000-8000-000000000903";
        let owner = SeatId(0);
        let mut card = w8_base_card(id, "Exile removal observer", vec![CardType::Creature],
            vec![], vec![], false, Some(2));
        let mut subscription = sub(Timing::CounterRemoved {
            owner_only: false,
            subject: super::super::SubjectRelation::Source,
            predicate: ObjectPredicate { zones: vec![Zone::Exile], ..Default::default() },
            counter: Some("time".into()), last_only: false, exile_source: true,
        });
        subscription.source = super::super::SourceRoster::Exile;
        card.abilities.push(fixture_ability(format!("{id}:removal"),
            AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) },
            vec![], vec![Operation::Draw { amount: 1 }]));
        let catalog = fixture_catalog_v6(vec![card]).unwrap();
        let mut state = w8_state(&catalog, vec![(id, owner, Zone::Exile)]);
        let subject = state.card(state.objects_in(owner, Zone::Exile)[0]).unwrap().reference();
        let event = emit(&mut state, EventKind::CounterRemoved {
            subject, counter: "time".into(), amount: 2, payment: None, actor: None,
        }).unwrap();
        assert!(discover_counter_removed(&mut state, &catalog, event, subject, "time", 1, 2, 1).is_err());
        assert!(discover_counter_removed(&mut state, &catalog, event, subject, "charge", 2, 2, 0).is_err());
        discover_counter_removed(&mut state, &catalog, event, subject, "time", 2, 2, 0).unwrap();
        let waiting = super::super::triggers::waiting_triggers_for_source(&state, subject);
        assert_eq!(waiting.len(), 2);
        for trigger in waiting {
            assert_eq!((trigger.controller, trigger.cause), (owner, event));
            validate_trigger_receipt(&state, &catalog, &trigger).unwrap();
        }
    }

    #[test]
    fn last_defense_discovery_requires_exact_committed_transition_and_survives_restore() {
        use crate::game::artifacts::{CounterKind, fixture_ability, fixture_catalog_v6};
        use crate::game::events::{
            CounterDirection, ResolvedCounterLeg, ZoneProposal, commit_counters_with_catalog,
            move_zone, prepare_resolved_counters,
        };
        let id = "00000000-0000-4000-8000-000000000903";
        let controller = SeatId(0);
        let protector = SeatId(1);
        let mut battle = w8_base_card(
            id, "Defense observer", vec![CardType::Battle], vec!["Siege"], vec![], false, None,
        );
        let subscription = sub(Timing::CounterRemoved {
            owner_only: false,
            subject: super::super::SubjectRelation::Source,
            predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
            counter: Some("defense".into()),
            last_only: true,
            exile_source: false,
        });
        battle.abilities.push(fixture_ability(
            format!("{id}:removal"),
            AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) },
            vec![],
            vec![Operation::GainLife { amount: 1 }],
        ));
        let catalog = fixture_catalog_v6(vec![battle]).unwrap();
        let mut state = w8_state(&catalog, vec![(id, controller, Zone::Battlefield)]);
        super::super::enable_event_time(&mut state).unwrap();
        let source = state.battlefield().next().unwrap().reference();
        state.set_battle_protector(&catalog, source, protector).unwrap();
        let change = |state: &mut State, direction, amount| {
            let prepared = prepare_resolved_counters(state, vec![ResolvedCounterLeg {
                object: source,
                counter: CounterKind::Defense,
                direction,
                amount,
                cause: None,
            }]).unwrap();
            commit_counters_with_catalog(state, &catalog, prepared).unwrap()[0].event
        };
        change(&mut state, CounterDirection::Place, 2);
        let partial = change(&mut state, CounterDirection::Remove, 1);
        assert!(!has_waiting_triggers(&state));
        assert!(discover_counter_removed(
            &mut state, &catalog, partial, source, "defense", 1, 1, 0,
        ).is_err());
        assert!(!has_waiting_triggers(&state));

        let last = change(&mut state, CounterDirection::Remove, 1);
        let waiting = super::super::triggers::waiting_triggers_for_source(&state, source);
        let [trigger] = waiting.as_slice() else { panic!("one last-defense trigger"); };
        assert_eq!((trigger.controller, trigger.cause), (controller, last));
        assert!(matches!(
            crate::game::sba::prepare(&catalog, &state, &[controller, protector]).unwrap(),
            crate::game::sba::SbaProgress::Stable,
        ));
        change(&mut state, CounterDirection::Place, 1);
        let proposal = ZoneProposal::for_object(&state, source, Zone::Exile, None).unwrap();
        move_zone(&mut state, &catalog, proposal).unwrap();
        assert_eq!(counter_removed_range(&state, partial, source, "defense", 1), Some((2, 1)));
        assert_eq!(counter_removed_range(&state, last, source, "defense", 1), Some((1, 0)));
        let saved = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        let restored = serde_json::from_slice::<crate::game::state::Snapshot>(&saved)
            .unwrap().restore(&catalog).unwrap();
        validate_waiting_trigger_receipts(&restored, &catalog).unwrap();
        let mut forged = trigger.clone();
        forged.cause = partial;
        forged.context = TriggerContext::CounterRemoved { event: partial, subject: source };
        assert!(validate_trigger_receipt(&restored, &catalog, &forged).is_err());
    }

    #[test]
    fn source_counter_threshold_requires_crossing_and_preserves_departed_receipt() {
        use crate::game::artifacts::{CounterKind, fixture_ability, fixture_catalog_v6};
        use crate::game::events::{CounterDirection, ResolvedCounterLeg, ZoneProposal,
            commit_counters_with_catalog, move_zone, prepare_resolved_counters_with_actor};
        let id = "00000000-0000-4000-8000-000000000903";
        let owner = SeatId(0);
        let mut card = w8_base_card(id, "Source threshold", vec![CardType::Creature],
            vec![], vec![], false, Some(2));
        let timing = Timing::CounterPlaced {
            subject: super::super::SubjectRelation::Source,
            predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
            counter: Some("+1/+1".into()), per_counter: false, threshold: Some(10),
            actor_controller: false,
        };
        card.abilities.push(fixture_ability(format!("{id}:threshold"),
            AbilityKind::Triggered { event: TriggerEvent::Subscription(sub(timing)) },
            vec![], vec![Operation::Draw { amount: 5 }, Operation::GainLife { amount: 5 }]));
        let catalog = fixture_catalog_v6(vec![card]).unwrap();
        let mut state = w8_state(&catalog, vec![(id, owner, Zone::Battlefield)]);
        super::super::enable_event_time(&mut state).unwrap();
        let source = state.battlefield().next().unwrap().reference();
        let place = |state: &mut State, amount| {
            let prepared = prepare_resolved_counters_with_actor(state, vec![ResolvedCounterLeg {
                object: source, counter: CounterKind::PlusOnePlusOne,
                direction: CounterDirection::Place, amount, cause: None,
            }], Some(SeatId(1))).unwrap();
            commit_counters_with_catalog(state, &catalog, prepared).unwrap()[0].event
        };
        place(&mut state, 9);
        assert!(!has_waiting_triggers(&state));
        let crossed = place(&mut state, 2);
        place(&mut state, 3);
        let waiting = super::super::triggers::waiting_triggers_for_source(&state, source);
        assert_eq!(waiting.len(), 1);
        assert_eq!(waiting[0].cause, crossed);
        let proposal = ZoneProposal::for_object(&state, source, Zone::Exile, None).unwrap();
        move_zone(&mut state, &catalog, proposal).unwrap();
        assert_eq!(counter_count_at_occurrence(&state, crossed, source, "+1/+1"), Some(11));
        let saved = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        let restored = serde_json::from_slice::<crate::game::state::Snapshot>(&saved)
            .unwrap().restore(&catalog).unwrap();
        validate_waiting_trigger_receipts(&restored, &catalog).unwrap();
    }

    #[test]
    fn counter_discoveries_expand_per_member_but_keep_batch_and_turn_limits() {
        use crate::game::events::{
            CounterDirection, ResolvedCounterLeg, commit_counters_with_catalog,
            prepare_resolved_counters_with_actor, validate_waiting_trigger_receipts,
        };
        let id = "00000000-0000-4000-8000-000000000903";
        let mut card = w8_base_card(
            id, "Placement observer", vec![CardType::Creature], vec![], vec![], false, Some(2),
        );
        for (name, per_counter, limited) in [
            ("single", true, false), ("batch", false, false), ("limited", true, true),
        ] {
            let mut subscription = sub(Timing::CounterPlaced {
                subject: super::super::SubjectRelation::Source,
                predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
                counter: Some("+1/+1".into()), per_counter, threshold: None, actor_controller: true,
            });
            subscription.limit = limited.then_some(UsageLimit::OncePerTurnLiveIncarnation);
            card.abilities.push(crate::game::artifacts::fixture_ability(
                format!("{id}:{name}"),
                AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) },
                vec![], vec![Operation::Draw { amount: 1 }],
            ));
        }
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![card]).unwrap();
        let mut state = w8_state(&catalog, vec![(id, SeatId(0), Zone::Battlefield)]);
        super::super::enable_event_time(&mut state).unwrap();
        let source = state.battlefield().next().unwrap().reference();
        let place = |state: &mut State, actor, amount| {
            let prepared = prepare_resolved_counters_with_actor(state, vec![ResolvedCounterLeg {
                object: source, counter: crate::game::artifacts::CounterKind::PlusOnePlusOne,
                direction: CounterDirection::Place, amount, cause: None,
            }], actor).unwrap();
            commit_counters_with_catalog(state, &catalog, prepared).unwrap()[0].event
        };
        place(&mut state, Some(SeatId(1)), 2);
        place(&mut state, None, 2);
        assert!(!has_waiting_triggers(&state));
        let cause = place(&mut state, Some(SeatId(0)), 3);
        let waiting = super::super::triggers::waiting_triggers_for_source(&state, source);
        assert_eq!(waiting.len(), 5);
        assert!(waiting.iter().all(|trigger| trigger.cause == cause));
        assert_eq!(waiting.iter().filter(|t| t.ability.ends_with(":single")).count(), 3);
        assert!(waiting.windows(2).all(|pair| pair[0].id != pair[1].id
            && pair[0].discovery != pair[1].discovery));
        let saved = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        let mut restored = serde_json::from_slice::<crate::game::state::Snapshot>(&saved)
            .unwrap().restore(&catalog).unwrap();
        validate_waiting_trigger_receipts(&restored, &catalog).unwrap();
        let mut forged = waiting[0].clone();
        forged.cause = EventId(cause.0 + 1);
        assert!(validate_trigger_receipt(&restored, &catalog, &forged).is_err());
        place(&mut restored, Some(SeatId(0)), 2);
        let pending = super::super::triggers::waiting_triggers_for_source(&restored, source);
        assert_eq!(pending.len(), 8);
        assert_eq!(pending.iter().filter(|t| t.ability.ends_with(":limited")).count(), 1);
        assert_eq!(pending.iter().filter(|t| t.ability.ends_with(":batch")).count(), 2);
    }

    #[test]
    fn w9_counter_put_actor_controller_triggers_and_rejects_unknown_or_opponent() {
        use crate::game::events::{
            CounterDirection, ResolvedCounterLeg, commit_counters_with_catalog,
            prepare_resolved_counters, prepare_resolved_counters_with_actor,
        };

        let controller = SeatId(0);
        let opponent = SeatId(1);
        let watcher_id = "00000000-0000-4000-8000-000000000901";
        let creature_id = "00000000-0000-4000-8000-000000000902";

        let mut watcher = w8_base_card(
            watcher_id,
            "Stocking Watcher Fixture",
            vec![CardType::Enchantment],
            vec![],
            vec![],
            false,
            None,
        );
        let trigger_id = format!("{watcher_id}:trigger:front:n1");
        watcher.abilities.push(AbilityDefinition {
            id: trigger_id.clone(),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub(Timing::CounterPlaced {
                    subject: super::super::SubjectRelation::Any,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        types_all: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    },
                    counter: Some("+1/+1".into()),
                    per_counter: false,
                    threshold: None,
                    actor_controller: true,
                })),
            },
            targets: Vec::new(),
            instructions: vec![Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        let creature = w8_base_card(
            creature_id,
            "Counter Host Bear",
            vec![CardType::Creature],
            vec![],
            vec![],
            false,
            Some(2),
        );

        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![watcher, creature]).unwrap();
        let mut state = w8_state(
            &catalog,
            vec![
                (watcher_id, controller, Zone::Battlefield),
                (creature_id, controller, Zone::Battlefield),
            ],
        );
        let watcher_ref = state
            .battlefield()
            .find(|c| c.definition == watcher_id)
            .unwrap()
            .reference();
        let host_ref = state
            .battlefield()
            .find(|c| c.definition == creature_id)
            .unwrap()
            .reference();

        let leg = || {
            vec![ResolvedCounterLeg {
                object: host_ref,
                counter: crate::game::artifacts::CounterKind::PlusOnePlusOne,
                direction: CounterDirection::Place,
                amount: 1,
                cause: None,
            }]
        };

        if !super::super::has_event_time(&state) {
            super::super::enable_event_time(&mut state).unwrap();
        }
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = opponent;
        state.scheduler.turn.step = Step::End;
        let history = |state: &State, actor| {
            super::super::turn_occurrences::put_counter_on_creature_this_turn(state, actor).unwrap()
        };
        // Unknown actor must fail closed.
        let prep_none = prepare_resolved_counters(&state, leg()).unwrap();
        commit_counters_with_catalog(&mut state, &catalog, prep_none).unwrap();
        assert!(super::super::triggers::waiting_triggers_for_source(&state, watcher_ref).is_empty());

        assert!(!history(&state, controller));
        // Opponent placing a counter on controller's creature must not trigger.
        let prep_opp = prepare_resolved_counters_with_actor(&state, leg(), Some(opponent)).unwrap();
        commit_counters_with_catalog(&mut state, &catalog, prep_opp).unwrap();
        assert!(super::super::triggers::waiting_triggers_for_source(&state, watcher_ref).is_empty());

        assert!(history(&state, opponent));
        assert!(!history(&state, controller));
        // Controller placing a counter triggers once and validates against catalog.
        let prep_self =
            prepare_resolved_counters_with_actor(&state, leg(), Some(controller)).unwrap();
        commit_counters_with_catalog(&mut state, &catalog, prep_self).unwrap();
        assert!(history(&state, controller));
        let waiting = super::super::triggers::waiting_triggers_for_source(&state, watcher_ref);
        assert_eq!(waiting.len(), 1);
        assert_eq!(waiting[0].ability, trigger_id);
        validate_trigger_receipt(&state, &catalog, &waiting[0]).unwrap();
    }

    #[test]
    fn source_saddled_attack_triggers_only_when_declared_saddled() {
        let a = SeatId(0);
        let b = SeatId(1);
        let mount_id = "28673657-f05f-4b0a-b80c-939773abdefb";
        let other_id = "00000000-0000-0000-0000-000000000099";
        let trig_id = format!("{mount_id}:trigger:front:n2");
        let saddled_sub = sub(Timing::Attack {
            subject: AttackSubject::SourceSaddled,
        });

        let mut mount_def = w8_base_card(
            mount_id,
            "Gloryheath Lynx",
            vec![CardType::Creature],
            vec!["cat", "mount"],
            vec![crate::game::artifacts::ManaColor::White],
            false,
            Some(2),
        );
        mount_def.abilities.push(AbilityDefinition {
            id: trig_id.clone(),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::Subscription(saddled_sub.clone()),
            },
            targets: Vec::new(),
            instructions: vec![Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        let other_def = w8_base_card(
            other_id,
            "Plain Mount",
            vec![CardType::Creature],
            vec!["mount"],
            vec![],
            false,
            Some(2),
        );

        // Serde omission when false, round-trip when true.
        let sample_unsaddled = DeclaredAttack {
            attached_attack_sources: Vec::new(),
            facts: facts(1, a, Zone::Battlefield, vec![CardType::Creature]),
            recipient: AttackRecipient::Player(b),
            commander: None,
            token: None,
            equipment: Vec::new(),
            had_counter: false,
            saddled: false,
        };
        let unsaddled_json = serde_json::to_value(&sample_unsaddled).unwrap();
        assert!(unsaddled_json.get("saddled").is_none());
        assert_eq!(
            serde_json::from_value::<DeclaredAttack>(unsaddled_json).unwrap(),
            sample_unsaddled
        );
        let mut sample_saddled = sample_unsaddled.clone();
        sample_saddled.saddled = true;
        let saddled_json = serde_json::to_value(&sample_saddled).unwrap();
        assert_eq!(saddled_json.get("saddled"), Some(&serde_json::json!(true)));
        assert_eq!(
            serde_json::from_value::<DeclaredAttack>(saddled_json).unwrap(),
            sample_saddled
        );

        // Occurrence matching: strictly source && saddled.
        assert!(!Occurrence::Attack(&sample_unsaddled, 0, 1).matches_subscription(
            &saddled_sub,
            obj(1, 1),
            a
        ));
        assert!(!Occurrence::Attack(&sample_saddled, 0, 1).matches_subscription(
            &saddled_sub,
            obj(2, 1),
            a
        ));
        assert!(Occurrence::Attack(&sample_saddled, 0, 1).matches_subscription(
            &saddled_sub,
            obj(1, 1),
            a
        ));

        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![mount_def, other_def]).unwrap();
        let mut state = w8_state(
            &catalog,
            vec![
                (mount_id, a, Zone::Battlefield),
                (other_id, a, Zone::Battlefield),
            ],
        );
        let mount = state
            .battlefield()
            .find(|c| c.definition == mount_id)
            .unwrap()
            .reference();
        let other = state
            .battlefield()
            .find(|c| c.definition == other_id)
            .unwrap()
            .reference();
        let mount_facts = current_characteristics(&state, &catalog, mount).unwrap().unwrap();
        let other_facts = current_characteristics(&state, &catalog, other).unwrap().unwrap();

        // Forged saddled: true on an unsaddled permanent fails closed.
        let forged_err = publish_attack_declaration(
            &mut state,
            &catalog,
            AttackDeclaration {
                active: a,
                members: vec![DeclaredAttack {
                    attached_attack_sources: Vec::new(),
                    facts: mount_facts.clone(),
                    recipient: AttackRecipient::Player(b),
                    commander: None,
                    token: None,
                    equipment: Vec::new(),
                    had_counter: false,
                    saddled: true,
                }],
            },
            vec![AttackAssignment {
                attacker: mount,
                defender: b,
                permanent: None,
            }],
        )
        .unwrap_err();
        assert!(forged_err.to_string().contains("saddled"));

        // Attacking while unsaddled discovers zero triggers.
        publish_attack_declaration(
            &mut state,
            &catalog,
            AttackDeclaration {
                active: a,
                members: vec![DeclaredAttack {
                    attached_attack_sources: Vec::new(),
                    facts: mount_facts.clone(),
                    recipient: AttackRecipient::Player(b),
                    commander: None,
                    token: None,
                    equipment: Vec::new(),
                    had_counter: false,
                    saddled: false,
                }],
            },
            vec![AttackAssignment {
                attacker: mount,
                defender: b,
                permanent: None,
            }],
        )
        .unwrap();
        assert!(super::super::triggers::waiting_triggers_for_source(&state, mount).is_empty());

        // Commit BecomeSaddled on mount, then attack alongside unsaddled other.
        state
            .commit_permanent_status_change(
                mount,
                crate::game::layers::PermanentStatusChange::BecomeSaddled,
            )
            .unwrap();
        assert!(state.is_saddled(mount));
        assert!(!state.is_saddled(other));

        publish_attack_declaration(
            &mut state,
            &catalog,
            AttackDeclaration {
                active: a,
                members: vec![
                    DeclaredAttack {
                        attached_attack_sources: Vec::new(),
                        facts: mount_facts,
                        recipient: AttackRecipient::Player(b),
                        commander: None,
                        token: None,
                        equipment: Vec::new(),
                        had_counter: false,
                        saddled: true,
                    },
                    DeclaredAttack {
                        attached_attack_sources: Vec::new(),
                        facts: other_facts,
                        recipient: AttackRecipient::Player(b),
                        commander: None,
                        token: None,
                        equipment: Vec::new(),
                        had_counter: false,
                        saddled: false,
                    },
                ],
            },
            vec![
                AttackAssignment {
                    attacker: mount,
                    defender: b,
                    permanent: None,
                },
                AttackAssignment {
                    attacker: other,
                    defender: b,
                    permanent: None,
                },
            ],
        )
        .unwrap();

        let waiting = super::super::triggers::waiting_triggers_for_source(&state, mount);
        assert_eq!(waiting.len(), 1);
        assert!(super::super::triggers::waiting_triggers_for_source(&state, other).is_empty());
        let trig = waiting[0].clone();
        assert_eq!(trig.ability, trig_id);
        assert_eq!(trig.controller, a);
        state.events.triggers.validate_catalog(&catalog).unwrap();
        validate_trigger_receipt(&state, &catalog, &trig).unwrap();
        assert!(bound_timing_subscription(&state, &catalog, &trig, &saddled_sub, mount).unwrap());
        assert!(!bound_timing_subscription(&state, &catalog, &trig, &saddled_sub, other).unwrap());

        // CR 702.171b: clearing saddled at cleanup or changing control after declaration
        // does not retroactively invalidate the sealed declaration fact.
        state.clear_saddled_at_cleanup();
        assert!(!state.is_saddled(mount));
        state.change_control(mount, b).unwrap();
        assert!(bound_timing_subscription(&state, &catalog, &trig, &saddled_sub, mount).unwrap());
    }
}
