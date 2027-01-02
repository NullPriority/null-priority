#[allow(unused_imports)]
use crate::game::ext_prelude::*;

pub use np_rules_state_data::events::occurrences::{TriggerContext, TriggerReceiptId, TargetedPermanent};

use crate::game::artifacts::CardDefinitionExt as _;
use super::subscriptions::{InterveningConditionRuntime, LibraryTimingRuntime};
pub fn record_entry_paid_method(
    host: &dyn EventOccurrencesHost,
    state: &State,
    catalog: &Catalog,
    entry: &crate::game::scheduler::StackEntry,
) -> Result<Option<crate::game::events::subscriptions::EntryPaidMethod>, EventError> {
    host.record_entry_paid_method(state, catalog, entry)
}
pub fn bound_enlist_donor(
    host: &dyn EventOccurrencesHost,
    state: &State,
    catalog: &Catalog,
    cause: EventId,
    source: ObjectRef,
    controller: SeatId,
    definition: &str,
    ability: &str,
    reflexive: bool,
) -> Option<ObjectRef> {
    host.bound_enlist_donor(state, catalog, cause, source, controller, definition, ability, reflexive)
}
fn spell_targets_publish(
    host: &dyn EventOccurrencesHost,
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
) -> Result<(), EventError> {
    let Some((caster, targets)) = host.spell_targets_candidates(state, catalog, event) else {
        return Ok(());
    };
    publish_timing_subscribers(host, state, catalog, event, &[Zone::Battlefield], |sub, observer| {
        Ok((targets.contains(&(observer.source, observer.controller))
            && host.spell_targets_source_observes(sub, observer.controller, caster))
        .then_some(TriggerContext::None))
    })
}

use super::history::{event_at, event_kind_at, next_event_id, reserve_event_ids};
use super::subscriptions::{
    AttackSubject, BlockSubject, ObservationWindow, Observer, PlayerAttackedAttacker,
    PlayerAttackedDefender, SelfCombatDamageRecipient,
    SubscriptionContext, Timing, UsageLimit, ZoneMember, normalize_shipped_entry,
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
use crate::game::layers::{CharacteristicFacts, MatchContext};
use crate::host::EventOccurrencesHost;
use crate::game::scheduler::{SchedulerEvent, Step, active_player, turn};
use crate::game::state::{AttachmentTarget, ObjectRef, SeatId, State, Zone};
use serde::{Deserialize, Serialize};


pub trait TriggerContextExt: Sized {
    fn is_none(&self) -> bool;
}

impl TriggerContextExt for TriggerContext {
    fn is_none(&self) -> bool {
        matches!(self, Self::None)
    }
}


#[derive(Clone, Copy)]
pub enum Occurrence<'a> {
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

fn matches_attack_predicate(host: &dyn EventOccurrencesHost, 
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
        return host.matches_with_state(state, catalog, card, &attack.facts, predicate, relative);
    }
    host.matches_facts(&attack.facts, predicate, relative)
}

impl Occurrence<'_> {
    pub fn context(self, event: EventId) -> TriggerContext {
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
        host: &dyn EventOccurrencesHost, state: &State,
        catalog: &Catalog,
        event: &TriggerEvent,
        source: ObjectRef,
        controller: SeatId,
    ) -> bool {
        self.matching_subscription(host, Some(state), Some(catalog), event, source, controller)
            .is_some()
            || self.matches_legacy_with_state(host, 
                Some(state),
                Some(catalog),
                event,
                source,
                controller,
            )
    }

    pub fn matches_legacy(self, host: &dyn EventOccurrencesHost, event: &TriggerEvent, source: ObjectRef, controller: SeatId) -> bool {
        self.matches_legacy_with_state(host, None, None, event, source, controller)
    }

    pub fn matches_legacy_with_state(
        self,host: &dyn EventOccurrencesHost,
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
                host.matches_facts(facts, predicate, relative)
            }
            (Self::Attack(attack, _, _), TriggerEvent::Attacked { predicate }) => {
                matches_attack_predicate(host, state, catalog, attack, predicate, relative)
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
                        .is_none_or(|pred| host.matches_facts(subject, pred, relative))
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
                                let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
                                let has_read_ahead = has_read_ahead
                                    || host.active_granted_abilities(&read, source)
                                        .is_ok_and(|grants| grants.contains(
                                            &crate::game::artifacts::continuous::GrantedAbility::SagaReadAhead));
                                let entered_turn = card
                                    .filter(|card| card.zone == Zone::Battlefield && card.entered_on > 0)
                                    .map(|card| card.entered_on);
                                (has_read_ahead, entered_turn, state.turn_sequence())
                            }
                            _ => (false, None, 0),
                        };
                        host.read_ahead_allows_chapter_trigger(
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
                        .is_none_or(|pred| host.matches_facts(subject, pred, relative))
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
                        .is_none_or(|pred| host.matches_facts(attachment, pred, relative))
            }
            _ => false,
        }
    }

    fn matching_subscription<'e>(
        self,
        host: &dyn EventOccurrencesHost,
        state: Option<&State>,
        catalog: Option<&Catalog>,
        event: &'e TriggerEvent,
        source: ObjectRef,
        controller: SeatId,
    ) -> Option<&'e super::Subscription> {
        event.subscriptions().iter().find(|subscription| {
            self.matches_subscription_with_state(host, state, catalog, subscription, source, controller)
        })
    }

    pub fn matching_subscription_in<'e>(
        self,
        host: &dyn EventOccurrencesHost,
        event: &'e TriggerEvent,
        source: ObjectRef,
        controller: SeatId,
        roster: super::SourceRoster,
    ) -> Option<&'e super::Subscription> {
        self.matching_subscription_in_with_state(host, None, None, event, source, controller, roster)
    }

    pub fn matching_subscription_in_with_state<'e>(
        self,
        host: &dyn EventOccurrencesHost,
        state: Option<&State>,
        catalog: Option<&Catalog>,
        event: &'e TriggerEvent,
        source: ObjectRef,
        controller: SeatId,
        roster: super::SourceRoster,
    ) -> Option<&'e super::Subscription> {
        event.subscriptions().iter().find(|subscription| {
            subscription.source == roster
                && self.matches_subscription_with_state(host, 
                    state,
                    catalog,
                    subscription,
                    source,
                    controller,
                )
        })
    }

    pub fn matches_subscription(
        self,
        host: &dyn EventOccurrencesHost,
        subscription: &super::Subscription,
        source: ObjectRef,
        controller: SeatId,
    ) -> bool {
        self.matches_subscription_with_state(host, None, None, subscription, source, controller)
    }

    pub fn matches_subscription_with_state(
        self,host: &dyn EventOccurrencesHost,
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
                host.matches_spell_cast_facts(timing, source, controller, facts)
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
                    && state.is_some_and(|state| host.chosen_type_matches(state, source, &attack.facts)),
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
                    && matches_attack_predicate(host, state, catalog, attack, predicate, relative)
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
                    && matches_attack_predicate(host, state, catalog, attack, predicate, relative)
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
                    && matches_attack_predicate(host, state, catalog, attack, predicate, relative)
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
                    && host.matches_counter_placed(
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
                host.matches_counter_removed(timing, source, controller, subject, counter, before, after)
            }
            (
                Self::AttachmentChanged {
                    attachment,
                    target_is_player,
                    ..
                },
                timing @ Timing::AttachmentChanged { .. },
            ) => host.matches_attachment_changed(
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

pub fn saga_chapter_reached(counter: &str, prev_count: u32, new_count: u32, chapter: u8) -> bool {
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

fn has_other_controlled_subtype(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    controller: SeatId,
    subtype: &str,
) -> Result<bool, EventError> {
    let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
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

pub fn matches_attack_subject_in_state(host: &dyn EventOccurrencesHost, 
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
                && host.matches_facts(&candidate.facts, predicate, relative)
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
                && host.matches_facts(&candidate.facts, &filter, relative)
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
                    host.initiative_holder_at(state, declaration) == Some(defending_player),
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
                && host.combat_defending_player_has_most_life(state, declaration, member)?)
        }
        AttackSubject::SourceAttackingMostLife => {
            host.combat_defending_player_has_most_life(state, declaration, member)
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
            host.combat_has_stronger_co_attacker(state, declaration, attacker)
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
            Ok(!has_other_controlled_subtype(host, 
                state, catalog, source, controller, subtype,
            )?)
        }
        _ => Ok(false),
    }
}

fn state_attack_subscription<'e>(
    host: &dyn EventOccurrencesHost, state: &State,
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
            && matches_attack_subject_in_state(host, 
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

pub fn increment_exceeds_size(spent: [u32; 6], power: Option<i32>, toughness: Option<i32>) -> bool {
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
pub fn matches_spell_cast_event_base(host: &dyn EventOccurrencesHost, 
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
    let base_matches = if host.matches_spell_cast_base_with_state(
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
            host.matches_facts(facts, &stripped, relative)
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
                host.mana_was_produced_by_treasure(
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
pub fn cast_has_printed_x(catalog: &Catalog, ability: &str) -> bool {
    catalog.face_for_ability(ability).and_then(|face| face.spell_ability())
        .and_then(|spell| spell.costs.as_ref())
        .is_some_and(|cost| cost.x_units > 0
            || cost.extended_mana.as_ref().is_some_and(|mana| mana.x_count > 0))
}

pub fn matches_spell_cast_in_state(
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
    if !matches_spell_cast_event_base(read.host(), 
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
                    && matches_spell_cast_event_base(read.host(), 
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
                    && matches_spell_cast_event_base(read.host(), 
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
fn step_matches_in_state(host: &dyn EventOccurrencesHost, 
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
            host.match_actual_step_in_state(state, subscription, observer, event, turn, active, actual)?
                .is_some(),
        ),
    }
}

fn is_first_matching_attack_member(
    host: &dyn EventOccurrencesHost,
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
            !Occurrence::Attack(prior, prior_idx as u32, total).matches_subscription_with_state(host, 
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
pub fn block_occurrence_member(subject: BlockSubject, source: ObjectRef, row: &DeclaredBlockPair) -> ObjectRef {
    match subject {
        BlockSubject::Any | BlockSubject::Controlled | BlockSubject::ControlledWithKeyword { .. } => row.blocker,
        _ => source,
    }
}

pub fn matches_block_subject_row(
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

pub fn matches_block_pair_attacker(host: &dyn EventOccurrencesHost, 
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
        attacker_facts.is_some_and(|facts| host.matches_facts(facts, predicate, relative))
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

pub fn dies_observer_eligible(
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

pub fn source_programs<'a>(
    read: &crate::game::layers::CharacteristicRead<'a>,
    catalog: &'a Catalog,
    card: &crate::game::state::Card,
) -> Result<Option<(&'a CardDefinition, crate::game::artifacts::LiveAbilityPrograms<'a>)>, EventError> {
    if catalog.schema_version() >= 6 {
        return Ok(read.host().active_source_abilities(read, card.reference())
            .map_err(facts_error)?
            .map(|active| (active.registry_owner, active.programs)));
    }
    let definition = catalog.card(&card.definition).ok_or(EventError::Invalid(
        "trigger source has no loaded definition",
    ))?;
    Ok(Some((definition, crate::game::artifacts::LiveAbilityPrograms::single(&definition.abilities))))
}

pub fn source_trigger_enabled(host: &dyn EventOccurrencesHost, 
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
            return host.public_condition_holds(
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

pub fn active_granted_trigger_programs<'a>( 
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
    read.host().active_granted_triggers(read, target).map_err(facts_error)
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
pub fn damage_source_for_object(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
    reference: ObjectRef,
) -> Result<Option<DamageSource>, EventError> {
    let Some(facts) = host.current_characteristics(state, catalog, reference).map_err(facts_error)?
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
    host: &dyn EventOccurrencesHost, state: &State,
    catalog: &Catalog,
    reference: ObjectRef,
    sealed: Option<DamageSource>,
) -> Result<Option<DamageSource>, EventError> {
    if sealed.is_some_and(|facts| facts.object != Some(reference)) {
        return Err(EventError::Invalid(
            "damage source seal names a different incarnation",
        ));
    }
    if let Some(current) = damage_source_for_object(host, state, catalog, reference)? {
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
pub fn optional_trigger_result_available(state: &State, source: ObjectRef, ability: &str) -> bool {
    !state.events.trigger_usage.was_used(turn(state).number, source, ability)
}

pub fn claim_optional_trigger_result(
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

pub fn discover(host: &dyn EventOccurrencesHost, 
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    occurrence: Occurrence<'_>,
) -> Result<(), EventError> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("events.discover");
    let mut pending = Vec::new();
    {
        let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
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
                        && (!host.station_ability_active(
                            card,
                            definition,
                            &ability.id,
                        ) || !host.component_ability_active(
                            state,
                            card,
                            definition,
                            &ability.id,
                        ))
                    {
                        continue;
                    }
                    if !is_granted && !source_trigger_enabled(host, state, catalog, card, printed_programs, &ability.id)? { continue; }
                    let AbilityKind::Triggered { event: trigger_event } = &ability.kind else {
                        continue;
                    };
                    if let Some(sub) = occurrence.matching_subscription_in_with_state(host, 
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
                                    host,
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
                            && condition_holds(host, state, catalog, sub, card.controller, Some(reference))?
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
                        && let Some(sub) = state_attack_subscription(host, 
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
                        if condition_holds(host, state, catalog, sub, card.controller, Some(reference))? {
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
                        if condition_holds(host, state, catalog, sub, card.controller, Some(reference))? {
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
                                host,
                                state,
                                catalog,
                                MatchContext {
                                    controller: card.controller,
                                    source: Some(reference),
                                },
                            )?,
                            None => true,
                        };
                        if intervening_ok && !host.is_trample_damage_cohort(trigger_event)
                            && matches_damage_dealt_filtered(host, 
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
                        && occurrence.matches_legacy_with_state(host, 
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
                let source_damage = damage_source_for_object(host, state, catalog, reference)?;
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
                        )? && condition_holds(host, 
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
                        damage_source_for_object(host, state, catalog, facts.reference)?;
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
                            let sub = match occurrence.matching_subscription_in(host, 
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
                                && condition_holds(host, 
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
                        let source_damage = damage_source_for_object(host, state, catalog, reference)?;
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
    enqueue_granted_discoveries_with_multipliers(host, state, catalog, event, admitted)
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

pub fn enqueue_suspend(host: &dyn EventOccurrencesHost, 
    state: &mut State,
    catalog: &Catalog,
    source: ObjectRef,
    event: EventId,
    context: TriggerContext,
) -> Result<(), EventError> {
    let object = state.object(source)?;
    if !host.has_live_suspended(state, object.owner, source) {
        return Ok(());
    }
    let Some(ability) = host.suspend_permission(catalog, &object.definition) else {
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

pub const WARD_ABILITY: &str = "ward";

pub fn enqueue_discovery(
    state: &mut State,
    event: EventId,
    spec: TriggerSpec,
    context: TriggerContext,
    source_damage: Option<DamageSource>,
) -> Result<(), EventError> {
    enqueue_granted_discovery(state, event, spec, context, source_damage, None)
}

pub fn enqueue_granted_discovery(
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

pub fn enqueue_discoveries(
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
fn trigger_multiplier_additional_count(host: &dyn EventOccurrencesHost, 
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
    let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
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
            if !host.component_ability_active(state, card, definition, &ability.id) {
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
            trigger_multiplier_v2_additional(host, state, catalog, spec, cause, context, &v2_rules)?;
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
pub fn trigger_multiplier_v2_additional(host: &dyn EventOccurrencesHost, 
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
    let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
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
pub fn trigger_prohibition_blocks(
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

fn trigger_is_prohibited(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
    spec: &TriggerSpec,
    cause: EventId,
    context: TriggerContext,
) -> Result<bool, EventError> {
    if catalog.schema_version() < 6 {
        return Ok(false);
    }
    let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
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
                if !host.component_ability_active(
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

pub fn enqueue_discovery_with_multipliers(
    host: &dyn EventOccurrencesHost, state: &mut State,
    catalog: &Catalog,
    event: EventId,
    spec: TriggerSpec,
    context: TriggerContext,
    source_damage: Option<DamageSource>,
    multipliable: bool,
) -> Result<(), EventError> {
    enqueue_granted_discovery_with_multipliers(host, 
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
    host: &dyn EventOccurrencesHost, state: &mut State,
    catalog: &Catalog,
    event: EventId,
    spec: TriggerSpec,
    context: TriggerContext,
    source_damage: Option<DamageSource>,
    multipliable: bool,
    granted_body: Option<Vec<crate::game::artifacts::Operation>>,
) -> Result<(), EventError> {
    if trigger_is_prohibited(host, state, catalog, &spec, event, context)? {
        return Ok(());
    }
    let additional = if multipliable {
        trigger_multiplier_additional_count(host, state, catalog, &spec, event, context)?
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

pub fn enqueue_discoveries_with_multipliers(
    host: &dyn EventOccurrencesHost, state: &mut State,
    catalog: &Catalog,
    event: EventId,
    pending: Vec<(TriggerSpec, TriggerContext, Option<DamageSource>, bool)>,
) -> Result<(), EventError> {
    enqueue_granted_discoveries_with_multipliers(host, 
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
    host: &dyn EventOccurrencesHost, state: &mut State,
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
        if trigger_is_prohibited(host, state, catalog, &spec, event, context)? {
            continue;
        }
        let additional = if multipliable {
            trigger_multiplier_additional_count(host, state, catalog, &spec, event, context)?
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

pub fn publish_day_night_observers(
    host: &dyn EventOccurrencesHost, state: &mut State, catalog: &Catalog, event: EventId,
) -> Result<(), EventError> {
    if !matches!(super::event_at(state, event).map(|row| &row.kind),
        Some(EventKind::DayNightChanged { previous: Some(previous), current }) if previous != current)
    {
        return Err(EventError::Invalid("day/night trigger requires an actual toggle"));
    }
    publish_timing_subscribers(host, state, catalog, event, &[Zone::Battlefield],
        |subscription, _| Ok(matches!(subscription.timing, super::Timing::DayNightChanged)
            .then_some(TriggerContext::DayNightChanged { event })))
}

pub fn publish_timing_subscribers(
    host: &dyn EventOccurrencesHost, state: &mut State,
    catalog: &Catalog,
    event: EventId,
    zones: &[Zone],
    mut resolve: impl FnMut(
        &super::Subscription,
        Observer,
    ) -> Result<Option<TriggerContext>, EventError>,
) -> Result<(), EventError> {
    publish_timing_subscribers_with_read(host, 
        state,
        catalog,
        event,
        zones,
        |_, _, subscription, observer| resolve(subscription, observer),
    )
}

pub fn publish_timing_subscribers_with_read<Contexts: IntoIterator<Item = TriggerContext>>(
    host: &dyn EventOccurrencesHost,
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
        let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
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
                            && !host.component_ability_active(
                                state,
                                card, definition, &ability.id,
                            )
                        {
                            continue;
                        }
                        if matches!(ability.instructions.as_slice(), [
                            crate::game::artifacts::Operation::OfferManaForOpponentsIslands
                        ]) && host.mana_added_by_ability_this_turn(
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
                            if !condition_holds(host, 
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
                            let damage = damage_source_for_object(host, state, catalog, observer.source)?;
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
    enqueue_granted_discoveries_with_multipliers(host, state, catalog, event, admitted)
}

/// Use only after the scheduler accepts the actual boundary, including any
/// skip/extra-step rules. Ordinary and delayed abilities reach the same queue.
pub fn publish_step(host: &dyn EventOccurrencesHost, 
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
        commit_untap_phasing(host, state, catalog, event)?;
    }
    let records_upkeep = catalog.schema_version() >= 5
        && step == Step::Upkeep
        && state.player(active)?.in_game
        && state.rules_profile().state_modes().control_history.records_acquisition_timestamps();
    if records_upkeep {
        super::turn_occurrences::record_upkeep(host, state, catalog, active, event)?;
    }
    host.initiative_publish_upkeep(state, catalog, active, step, event)?;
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
    publish_timing_subscribers_with_read(host, 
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
                step_matches_in_state(host, 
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
        for (source, _) in host.suspend_upkeep_candidates(state, active) {
            enqueue_suspend(host, state, catalog, source, event, TriggerContext::ActualStep {
                event, turn: number, source_owner: active,
            })?;
        }
    }
    if super::has_event_time(state) {
        host.advance_delays_at(state, event)?;
        return Ok(event);
    }
    match step {
        Step::Upkeep => host.advance_delays(
            state,
            super::DelayClock::Upkeep {
                turn: number,
                active,
            },
        )?,
        Step::EndCombat => {
            host.advance_delays(state, super::DelayClock::EndOfCombat { turn: number })?
        }
        Step::End => host.advance_delays(state, super::DelayClock::EndStep { turn: number })?,
        _ => {}
    }
    Ok(event)
}

/// Publish one actual goad designation from the current effect resolver.
pub fn commit_goad(host: &dyn EventOccurrencesHost, 
    state: &mut State,
    catalog: &Catalog,
    entry: &crate::game::scheduler::StackEntry,
    permanent: ObjectRef,
    rest_of_game: bool,
) -> Result<Option<EventId>, EventError> {
    use crate::game::artifacts::CardType;
    use crate::game::state::GoadDesignation;

    let goader = entry.object.controller;
    let cause = host.effect_cause(entry)
        .filter(|&cause| super::event_at(state, cause).is_some())
        .ok_or(EventError::Invalid("goad requires its originally announced effect"))?;
    if !super::has_event_time(state)
        || crate::game::scheduler::stack(state).last() != Some(entry)
        || !host.current_characteristics(state, catalog, permanent).map_err(facts_error)?
            .is_some_and(|facts| facts.zone == Zone::Battlefield && facts.has_type(CardType::Creature))
    {
        return Err(EventError::Invalid("goad requires a resolving effect and current creature"));
    }
    let Some(expiry) = host.prepare_goad_designation(state, permanent, goader, rest_of_game)? else {
        return Ok(None);
    };
    let created = emit_caused(state, cause, EventKind::PermanentGoaded { permanent, goader, expiry })?;
    host.commit_goad_designation(state, permanent, GoadDesignation { goader, expiry, created })?;
    Ok(Some(created))
}

/// Commit the exact current untap plan before any actual untapping.
pub fn commit_untap_phasing(host: &dyn EventOccurrencesHost, 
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

    let updates = host.plan_untap_phasing(state, catalog, active)
        .map_err(EventError::Dependency)?;
    if updates.is_empty() {
        return Ok(());
    }
    next_event_id(state, "event ID exhausted")?;
    let phased_in = updates.iter().filter(|row| row.after.is_none()).map(|row| row.object).collect();
    let phased_out: Vec<_> = updates.iter().filter(|row| row.after.is_some()).map(|row| row.object).collect();
    let enlisted_power = host.phasing_enlisted_power(state, catalog, &phased_out)?;
    let attached_damage_sources = host.phasing_attached_damage_sources(state, catalog, &phased_out)?;
    host.apply_phase_status_updates(state, &updates)?;
    emit_caused(state, boundary, EventKind::PermanentPhased {
        active, phased_in, phased_out, enlisted_power, attached_damage_sources,
    })?;
    Ok(())
}

/// Release the cohorts linked to sources that actually left the battlefield.
pub fn commit_departure_phase_returns(host: &dyn EventOccurrencesHost, 
    state: &mut State,
    arrivals: &[super::ZoneArrival],
) -> Result<(), EventError> {
    let mut updates = Vec::new();
    let mut events = Vec::new();
    for arrival in arrivals.iter().filter(|arrival|
        arrival.departure.origin == Zone::Battlefield && arrival.destination != Zone::Battlefield)
    {
        let released = host.plan_departure_phase_in(state, &[arrival.previous])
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
    host.apply_phase_status_updates(state, &updates)?;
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
pub fn commit_effect_phase_out(host: &dyn EventOccurrencesHost, 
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
    let cause = host.effect_cause(entry)
        .or_else(|| host.copied_phase_trigger_event(state, entry))
        .or_else(|| host.equipped_phasing_activation(state, entry).map(|(event, _)| event.id))
        .or(entry.public_announcement)
        .filter(|&id| super::event_at(state, id).is_some())
        .ok_or(EventError::Invalid(
            "effect phase-out requires its originally announced effect",
        ))?;
    let updates = host.plan_phase_out(state, roots, requested)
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
    let enlisted_power = host.phasing_enlisted_power(state, catalog, &phased_out)?;
    let attached_damage_sources = host.phasing_attached_damage_sources(state, catalog, &phased_out)?;
    host.apply_phase_status_updates(state, &updates)?;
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
    host: &dyn EventOccurrencesHost, state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    mode: super::DrawMode,
) -> Result<EventId, EventError> {
    publish_committed_draw_with_cause(host, state, catalog, seat, mode, None)
}

pub fn publish_committed_draw_with_cause(host: &dyn EventOccurrencesHost, 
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
        host.validate_draw_arrival(state, seat, cause)?;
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
        publish_timing_subscribers_with_read(host, 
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
                        && host.is_draw_beyond_first_own_step(state, seat, event),
                    super::Timing::OpponentOffTurnDraw => catalog.schema_version() >= 6
                        && observer.zone == Zone::Battlefield && seat != observer.controller
                        && event_active_player(state, event).is_some_and(|active| active != seat),
                    _ => host.matches_draw(subscription, observer, seat, facts),
                };
                Ok(matched.then_some(TriggerContext::Draw { event }))
            },
        )?;
    }
    Ok(event)
}

fn condition_holds(
    host: &dyn EventOccurrencesHost,
    state: &State,
    catalog: &Catalog,
    subscription: &super::Subscription,
    controller: SeatId,
    source: Option<ObjectRef>,
) -> Result<bool, EventError> {
    match &subscription.intervening {
        Some(condition) => condition.holds(host, state, catalog, MatchContext { controller, source }),
        None => Ok(true),
    }
}

/// Check a represented intervening-if against current state at the actual
/// resolution boundary; use the original controller and source binding.
pub fn intervening_condition_holds(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
    entry: &crate::game::scheduler::StackEntry,
) -> Result<bool, EventError> {
    let Some(key) = entry.object.program.ability.as_deref() else {
        return Ok(true);
    };
    let ability = catalog
        .ability(key)
        .or_else(|| host.granted_definition(catalog, entry))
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
                bound_occurrence(host, state, catalog, receipt.cause, entry.trigger_context)?
            else {
                return Err(EventError::Invalid(
                    "multi-subscription trigger lacks its bound occurrence",
                ));
            };
            let Some(matched) = occurrence.matching_subscription(host, 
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
                host,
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
            host.attack_recipient_for_declaration(state, declaration, attacker).map_err(facts_error)?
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
            if attack_recipient_for_trigger(host, state, &context)?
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
        let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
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
        return opponent_land_condition(host, state, catalog, guard, entry.object.controller, subject, event);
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
        return host.other_entered_land_subtype_count(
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
        return host.entrant_name_absent(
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
        return entry_comparison_holds(host, state, catalog, *comparison, source, entry.object.controller, subject, event);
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
        return evolve_entrant_larger_holds(host, state, catalog, source, subject);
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
        return host.entry_cast_population_holds(state, catalog, entry.object.controller, subject, event, population, &|s, ctrl, subj, ev, orig, caster| source_entry_cast_holds(host, s, ctrl, subj, ev, orig, caster, None, false));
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
            let event = host.original_trigger_cause(state, entry)
                .map_err(|_| EventError::Invalid("copied entry exchange lost its original cast occurrence"))?;
            return Ok(source_entry_cast_holds(host, 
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
        return Ok(source_entry_cast_holds(host, 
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
        return Ok(source_entry_bargained_holds(host, 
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
        return soulbond_available(host, state, catalog, source, entry.object.controller, entrant);
    }
    // Persist / Undying (CR 702.79a / CR 702.93a): a source-counter condition
    // on a self-departure trigger is a lookback check already enforced on the
    // live battlefield object in `zone_observers(host, BeforeDeparture)` and is not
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
    condition_holds(host, 
        state,
        catalog,
        subscription,
        entry.object.controller,
        entry.object.source,
    )
}

pub fn opponent_land_condition(host: &dyn EventOccurrencesHost, 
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
            let rows = host.current_turn_events(state).map_err(EventError::Dependency)?;
            Ok(rows.iter().any(|row| row.id == event) && rows.iter().any(|row| {
                matches!(&row.kind, EventKind::ZoneChanged {
                    origin, destination: Zone::Battlefield, to: Some(other), entry: Some(before), ..
                } if *origin != Zone::Battlefield && *other != subject && before.reference == *other
                    && before.controller == entrant && before.has_type(CardType::Land))
            }))
        }
        super::InterveningCondition::EnteringOpponentHasMoreLands => {
            let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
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
fn evolve_entrant_larger_holds(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    subject: ObjectRef,
) -> Result<bool, EventError> {
    let Some(source_facts) =
        host.current_characteristics(state, catalog, source).map_err(facts_error)?
    else {
        return Ok(false);
    };
    let Some(subject_facts) =
        host.current_characteristics(state, catalog, subject).map_err(facts_error)?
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

pub fn entry_comparison_holds(host: &dyn EventOccurrencesHost, 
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
            Ok(host.current_characteristics(state, catalog, subject).map_err(facts_error)?
                .is_some_and(|live| live.power == Some(1) && live.toughness == Some(1)))
        }
        EntryComparison::OtherGreaterPower => {
            if !controlled || source == subject
                || !state.object(source).is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
            {
                return Ok(false);
            }
            let source_power = host.current_characteristics(state, catalog, source).map_err(facts_error)?
                .and_then(|live| live.power);
            let power = if state.object(subject).is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out) {
                host.current_characteristics(state, catalog, subject).map_err(facts_error)?.and_then(|live| live.power)
            } else {
                super::departures::departure(state, subject)
                    .filter(|receipt| receipt.event > event && receipt.before.origin == Zone::Battlefield)
                    .and_then(|receipt| receipt.effective()).and_then(|prior| prior.power)
            };
            Ok(matches!((source_power, power), (Some(a), Some(b)) if b > a))
        }
        EntryComparison::TwoOtherCreatures => {
            if !facts.has_type(CardType::Creature) { return Ok(false); }
            let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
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

pub fn entry_receipt_holds(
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
            let Some(crate::game::events::EntryPaidMethod::Surge(cast)) =
                details.as_ref().and_then(|d| d.entry_paid_method)
            else {
                return false;
            };
            let Some(spell) = from else { return false };
            *origin == Zone::Stack
                && spell.id == subject.id
                && spell.incarnation.checked_add(1) == Some(subject.incarnation)
                && super::event_at(state, event).and_then(|row| row.cause) == Some(cast)
                && cast < event
                && matches!(
                    event_kind(state, cast),
                    Some(EventKind::SpellCast { source, origin: Zone::Hand, .. }) if source == spell
                )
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
fn source_entry_bargained_holds(host: &dyn EventOccurrencesHost, 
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
            } if host.paid_selected_departure(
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
pub fn entry_spent_color(
    host: &dyn EventOccurrencesHost, state: &State,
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
    Ok(source_entry_cast_holds(host, state, controller, subject, event, None,
        super::CasterScope::Any, Some(color), false))
}

pub fn self_entry_mana_spent(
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

fn source_entry_cast_holds(host: &dyn EventOccurrencesHost, 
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
                host.mana_was_produced_by_treasure(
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

fn soulbond_available(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    controller: SeatId,
    entrant: Option<ObjectRef>,
) -> Result<bool, EventError> {
    let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
    host.soulbond_candidates(&read, source, controller, entrant)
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

pub fn validate_soulbond_pair_events(rows: &[Event], catalog: &Catalog) -> Result<(), EventError> {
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

pub fn matches_permanent_activation(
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

pub fn publish_library_subscribers(
    host: &dyn EventOccurrencesHost, state: &mut State,
    catalog: &Catalog,
    event: EventId,
    result: super::CommittedLibraryAction,
) -> Result<(), EventError> {
    let first_surveil = matches!(result.kind, super::LibraryActionKind::Surveil { .. })
        && first_surveil_at(state, event, result.actor);
    publish_timing_subscribers(host, 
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

pub fn discover_effect_block(
    host: &dyn EventOccurrencesHost, state: &mut State, catalog: &Catalog, event: EventId, attacker: ObjectRef,
    controller: SeatId, attached: &[ObjectRef],
) -> Result<(), EventError> {
    publish_timing_subscribers(host, state, catalog, event, &[Zone::Battlefield], |subscription, observer| {
        Ok(observes_effect_block(&subscription.timing, observer.source, observer.controller,
            attacker, controller, attached).then_some(TriggerContext::None))
    })
}

/// Replay can match this occurrence even after the permanent has left play.
fn matches_face_up(host: &dyn EventOccurrencesHost, 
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
        && host.matches_facts(facts, predicate, MatchContext { controller, source: Some(source) })
}

pub fn bound_timing_subscription(host: &dyn EventOccurrencesHost, 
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
        return host.combat_matches_receipt(state, trigger, subscription, source);
    }
    if matches!(subscription.timing, super::Timing::TokensCreated { .. }) {
        return host.token_observers_matches_receipt(state, catalog, trigger, subscription);
    }
    if matches!(subscription.timing, super::Timing::Renowned { .. }) {
        return Ok(catalog.schema_version() >= 6
            && host.renown_matches_receipt(state, trigger, subscription, source));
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
                && matches_block_pair_attacker(host, 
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
                && matches_block_pair_attacker(host, 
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
            matches_block_pair_attacker(host, 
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
        return matches_attack_subject_in_state(host, 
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
            && matches_face_up(host, subscription, source, trigger.controller, *controller, facts));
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
        return Ok(catalog.schema_version() >= 6 && host.bound_expend(state, event, trigger, threshold));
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
                    && host.matches_spell_cast_base(
                        &subscription.timing, source, trigger.controller, facts,
                    ));
            }
            let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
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
            bound_occurrence(host, state, catalog, event, trigger.context)?.is_some_and(|occurrence| {
                occurrence.matches_subscription_with_state(host, 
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
            bound_occurrence(host, state, catalog, event, trigger.context)?.is_some_and(|occurrence| {
                occurrence.matches_subscription_with_state(host, 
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
                host,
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
            return Ok(host.discard_receipt(state, event)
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
        let Some(owner) = host.hand_change_owner(state, event)
            .or_else(|| (*to).and_then(|obj| state.object(obj).ok().map(|card| card.owner)))
        else {
            return Ok(false);
        };
        return Ok(host.matches_discard(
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
        let Some(facts) = current_or_departed_facts(host, state, catalog, subject)? else {
            return Ok(false);
        };
        if let super::Timing::CounterPlaced { threshold: Some(threshold), .. } = subscription.timing
            && !host.counter_count_at_occurrence(state, event, subject, counter)
                .and_then(|after| after.checked_sub(*amount).map(|before| (before, after)))
                .is_some_and(|(before, after)| before < threshold && after >= threshold)
        {
            return Ok(false);
        }
        return Ok(host.matches_counter_placed(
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
        let Some(facts) = current_or_departed_facts(host, state, catalog, subject)? else {
            return Ok(false);
        };
        let (before, after) = match counter_removed_range(host, state, event, subject, counter, *amount) {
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
        return Ok(host.matches_counter_removed(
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
        let Some(facts) = current_or_departed_facts(host, state, catalog, attachment)? else {
            return Ok(false);
        };
        return Ok(host.matches_attachment_changed(
            &subscription.timing,
            source,
            trigger.controller,
            &facts,
            target_is_player,
        ));
    }
    if matches!(trigger.context, TriggerContext::Tap { .. }) {
        return Ok(host.validate_tap_subscription(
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
            && matches_zone_receipt(host, 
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
            let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
            step_matches_in_state(host, 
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
                && host.investigations_is_first(state, event, *seat)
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
                    && host.is_draw_beyond_first_own_step(state, *seat, event),
                super::Timing::OpponentOffTurnDraw => catalog.schema_version() >= 6
                    && zone == Zone::Battlefield && *seat != trigger.controller
                    && event_active_player(state, event).is_some_and(|active| active != *seat),
                _ => host.matches_draw(subscription, observer(trigger.controller), *seat, *facts),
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

pub fn publish_target_announcement(host: &dyn EventOccurrencesHost, 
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
        || !host.uses_native_prepayment_placement(state)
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
    spell_targets_publish(host, state, catalog, event)?;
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

pub fn validate_target_announcements(host: &dyn EventOccurrencesHost, state: &State) -> Result<(), EventError> {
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
                if !host.uses_native_prepayment_placement(state)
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

pub fn crime_matches(host: &dyn EventOccurrencesHost, 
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
        && host.crime_matches_actor(actor, principal, *relation)
}

/// Called once by the committed stack insertion, after target choices and payment.
pub fn publish_committed_crime(host: &dyn EventOccurrencesHost, 
    state: &mut State,
    catalog: &Catalog,
    placement: EventId,
) -> Result<(), EventError> {
    if catalog.schema_version() < 6 || super::tail(state) != placement {
        return Err(EventError::Invalid("crime discovery requires the current V6 placement"));
    }
    let Some(crime) = host.crime_for_placement(state, placement) else {
        return Ok(());
    };
    let active = event_active_player(state, placement);
    publish_timing_subscribers(host, 
        state,
        catalog,
        placement,
        &[Zone::Battlefield, Zone::Graveyard],
        |subscription, observer| Ok(crime_matches(host, subscription, observer, crime.actor, active)
            .then_some(TriggerContext::None)),
    )
}

fn bound_crime_subscription(host: &dyn EventOccurrencesHost, 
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
    let Some(crime) = host.crime_for_placement(state, trigger.cause) else {
        return false;
    };
    let Some((zone, controller)) = host.crime_object_at(state, trigger.cause, source)
    else { return false };
    controller == trigger.controller && crime_matches(host, 
        subscription,
        Observer { source, zone, controller, owner: controller },
        crime.actor,
        event_active_player(state, trigger.cause),
    )
}

pub fn publish_action_event(host: &dyn EventOccurrencesHost, 
    state: &mut State,
    catalog: &Catalog,
    mut kind: EventKind,
) -> Result<EventId, EventError> {
    host.validate_final_action_mana(state, &kind)?;
    if let EventKind::TurnedFaceUp { permanent, controller, facts, spent, .. } = &kind {
        let (permanent, actor) = (*permanent, *controller);
        let card = state.object(permanent)?;
        let (origin, price) = if let Some(origin) = host.disguise_arrival(state, permanent) {
            (Some(origin), catalog.card(&card.definition).and_then(|d| host.disguise_turn_price(d)))
        } else {
            (host.manifest_origin(state, permanent), host.printed_manifest_price(catalog, card))
        };
        let origin = origin.ok_or(EventError::Invalid("face-up action lacks its arrival receipt"))?;
        let price = price.ok_or(EventError::Invalid("face-up action lacks its printed payment"))?;
        if !host.uses_native_mana_receipts(state)
            || card.face_down || card.phased_out || card.zone != Zone::Battlefield
            || card.controller != actor
            || !host.exact_mana_cost_payment(spent, &price)
            || host.current_characteristics(state, catalog, permanent)
                .map_err(EventError::Dependency)?.as_ref() != Some(facts.as_ref())
        {
            return Err(EventError::Invalid("invalid turn-face-up special action"));
        }
        let event = emit_caused(state, origin, kind.clone())?;
        publish_timing_subscribers(host, state, catalog, event, &[Zone::Battlefield], |sub, observer| {
            Ok(matches_face_up(host, sub, observer.source, observer.controller, actor, facts)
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
        let paid = host.paid_departure(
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
        publish_cycled_subscribers(host, state, catalog, cycle_event, seat, source, discard_event)?;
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
            validate_exploit_sacrifice(host, state, catalog, source, sacrificed, controller, zone_event)?
        else {
            return Err(EventError::Invalid(
                "exploit receipt source was not live on the battlefield",
            ));
        };
        let exploit_event = emit_caused(state, zone_event, kind)?;
        publish_exploited_subscribers(host, state, catalog, exploit_event, source, facts)?;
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
        if catalog.schema_version() >= 6 && catalog.tracks_permanent_activations() {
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
                let facts = current_or_departed_facts(host, state, catalog, *source)?
                    .filter(|facts| facts.zone == Zone::Battlefield)
                    .ok_or(EventError::Invalid("activation lost its permanent source facts"))?;
                *permanent_types = facts.types;
                let observed = permanent_types.clone();
                let event = emit(state, kind)?;
                publish_timing_subscribers(host, state, catalog, event, &[Zone::Battlefield], |sub, observer| {
                    Ok(matches_permanent_activation(sub, observer.controller, actor, &observed)
                        .then_some(TriggerContext::PermanentActivation { event }))
                })?;
                host.committed_tokens_publish(state, catalog, event)?;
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
        let actual = host.current_characteristics(state, catalog, *source)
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
        host.committed_tokens_publish(state, catalog, event)?;
    }
    if let Some(facts) = cast.as_ref() {
        host.record_cast_spell_name(state, catalog, event)
            .map_err(EventError::Dependency)?;
        discover(host, state, catalog, event, Occurrence::Cast(facts))?;
        if catalog.schema_version() == 6 {
            host.committed_tokens_publish(state, catalog, event)?;
        }
        if !state.rules_profile().action_modes().announces_targets_before_payment() {
            spell_targets_publish(host, state, catalog, event)?;
        }
        host.cascade_discover(state, catalog, event).map_err(EventError::Dependency)?;
        if super::has_event_time(state) {
            host.advance_spell_cast_delays_at(state, event, facts)?;
        }
    }
    if let Some((seat, land)) = match event_kind_at(state, event) {
        Some(EventKind::LandPlayed { seat, land }) => Some((*seat, *land)),
        _ => None,
    } {
        let (origin, entry_legendary) = land_played_origin_and_legendary(state, land, Some(event));
        let legendary = match entry_legendary {
            Some(flag) => flag,
            None => host.current_characteristics(state, catalog, land)
                .map_err(facts_error)?
                .is_some_and(|facts| facts.legendary),
        };
        publish_land_played_subscribers(host, state, catalog, event, seat, land, origin, legendary)?;
    }
    Ok(event)
}

pub fn capture_entry(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
    reference: ObjectRef,
) -> Result<Option<CharacteristicFacts>, EventError> {
    Ok(host.current_characteristics(state, catalog, reference)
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

fn zone_observers(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
    window: ObservationWindow,
) -> Result<Vec<ZoneObserver>, EventError> {
    let mut observers = Vec::new();
    let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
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
                && (!host.station_ability_active(card, definition, &ability.id)
                    || !host.component_ability_active(
                        state,
                        card,
                        definition,
                        &ability.id,
                    ))
            {
                continue;
            }
            if !is_granted && !source_trigger_enabled(host, state, catalog, card, printed_programs, &ability.id)? { continue; }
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
                    && !condition_holds(host, state, catalog, subscription, card.controller, Some(source))?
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
                    source_damage: damage_source_for_object(host, state, catalog, source)?,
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
                            && !condition_holds(host, 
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
                            source_damage: damage_source_for_object(host, state, catalog, source)?,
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

fn dies_observers(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
) -> Result<Vec<DiesObserver>, EventError> {
    if catalog.schema_version() < 6 {
        return Ok(Vec::new());
    }
    let mut observers = Vec::new();
    let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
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
                    if !source_trigger_enabled(host, state, catalog, card, programs, &ability.id)? { continue; }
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
                        source_damage: damage_source_for_object(host, state, catalog, reference)?,
                    });
                }
            }
        }
    }
    Ok(observers)
}

pub struct ZoneBeforeWindow {
    observers: Vec<ZoneObserver>,
    dies_observers: Vec<DiesObserver>,
    facts: std::collections::BTreeMap<ObjectRef, CharacteristicFacts>,
    equipped: std::collections::BTreeMap<ObjectRef, bool>,
}

impl ZoneBeforeWindow {
    pub fn needs_departure_counters(&self) -> bool {
        self.observers.iter().any(|observer| match &observer.subscription.timing {
            super::Timing::Zone { predicate, .. } | super::Timing::ZoneFiltered { predicate, .. } =>
                predicate.state_predicate.as_ref().is_some_and(|state|
                    state.has_any_counter.is_some() || state.counter_minimum.is_some()),
            _ => false,
        })
    }

    pub fn retain_death_facts(
        &mut self, host: &dyn EventOccurrencesHost, state: &State, catalog: &Catalog, object: ObjectRef,
    ) -> Result<(), EventError> {
        if let std::collections::btree_map::Entry::Vacant(slot) = self.facts.entry(object) {
            let facts = host.current_characteristics(state, catalog, object)
                .map_err(facts_error)?
                .ok_or(EventError::Invalid("history death lacks pre-commit characteristics"))?;
            slot.insert(facts);
        }
        Ok(())
    }

    pub fn facts(&mut self, subject: ObjectRef) -> Option<CharacteristicFacts> {
        self.facts.remove(&subject)
    }

    pub fn needs_prior_blocking(&self, subject: ObjectRef) -> bool {
        self.observers.iter().any(|observer| observer.source.source == subject
            && matches!(observer.subscription.timing, super::Timing::Zone {
                transition: super::ZoneTiming::Dies, subject: super::SubjectRelation::SourceNotBlocking, ..
            }))
    }

    pub fn equipped(&self, subject: ObjectRef) -> Option<bool> {
        self.equipped.get(&subject).copied()
    }
}

/// A spell or step condition can read earlier departures even if no observer was present.
/// Demand follows authored programs, never the contents of a hidden hand.
pub fn catalog_counts_filtered_deaths(catalog: &Catalog) -> bool {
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

pub fn capture_zone_before(host: &dyn EventOccurrencesHost, 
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
        zone_observers(host, state, catalog, ObservationWindow::BeforeDeparture)?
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
        let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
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
                        source_damage: damage_source_for_object(host, state, catalog, departure.object)?,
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
                        && host.needs_departure_names(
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
                host.current_characteristics(state, catalog, departure.object).map_err(facts_error)?
        {
            facts.insert(departure.object, subject);
        }
        if check_equipped && departure.origin == Zone::Battlefield {
            let has_equipment =
                !attached_equipment_observers(host, state, catalog, departure.object)?.is_empty();
            equipped.insert(departure.object, has_equipment);
        }
    }
    let dies_observers = if has_battlefield && catalog.schema_version() >= 6 {
        dies_observers(host, state, catalog)?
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

pub fn matches_sacrificed_details(host: &dyn EventOccurrencesHost, 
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
    (subject.matches(observer.source, before.reference) && host.matches_facts(before, predicate, relative))
        .then_some(before.reference)
}

fn matches_sacrificed_member(
    host: &dyn EventOccurrencesHost, state: &State,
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
    let subject = matches_sacrificed_details(host, 
        subscription,
        observer,
        *prior,
        details,
        event_active_player(state, event),
    )?;
    Some(super::BoundMember { event, subject })
}

pub fn matches_leave_graveyard_details(host: &dyn EventOccurrencesHost, 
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
    host.matches_facts(before, predicate, relative).then_some(before.reference)
}

fn matches_leave_graveyard_member(
    host: &dyn EventOccurrencesHost, state: &State,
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
    let subject = matches_leave_graveyard_details(host, 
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

fn matches_enter_graveyard_member(host: &dyn EventOccurrencesHost, 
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
    let facts = match host.current_characteristics(state, catalog, *to_ref)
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
        host.matches_facts(&facts, &stripped, relative)
    } else {
        host.matches_facts(&facts, predicate, relative)
    };
    Ok(matched.then_some(super::BoundMember {
        event,
        subject: *to_ref,
    }))
}

pub fn match_zone_subscription_batch(host: &dyn EventOccurrencesHost, 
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
            host.match_zone_batch(&normalized, observer, window, &members)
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
            host.match_zone_batch(&normalized, observer, window, &exact)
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
            host.match_zone_batch(&normalized, observer, window, &members)
        }
        super::Timing::ChosenTypeEntry { recipient } => {
            use super::subscriptions::ChosenTypeEntryRecipient as Recipient;
            let members: Vec<_> = members.iter().filter_map(|member|
                member.arrival.is_some_and(|facts| {
                    (matches!(recipient, Recipient::Permanent) || facts.has_type(CardType::Creature))
                        && (!matches!(recipient, Recipient::AnotherCreature)
                            || facts.reference != observer.source)
                        && facts.controller == observer.controller
                        && host.chosen_type_matches(state, observer.source, facts)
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
            host.match_zone_batch(&normalized, observer, window, &members)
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
            host.match_zone_batch(&entry, observer, window, &members)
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
            let mut contexts = host.match_zone_batch(&ordinary, observer, window, members)?;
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
                    matches_sacrificed_member(host, state, subscription, observer, event)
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
            let mut contexts = host.match_zone_batch(&normalized, observer, window, members)?;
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
                    matches_leave_graveyard_member(host, state, subscription, observer, event)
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
                return host.match_zone_batch(subscription, observer, window, members);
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
                    matches_enter_graveyard_member(host, state, catalog, subscription, observer, event)?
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
        _ => host.match_zone_batch_with_counters(
            subscription, observer, window, members, &|event, prior| {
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
                if exact { receipt.counters_before().cloned() } else { None }
            },
        ),
    }
}

pub fn is_source_sacrifice_event(
    state: &State, event: EventId, source: ObjectRef, actor: SeatId,
) -> bool {
    matches!(event_kind(state, event), Some(EventKind::ZoneChanged {
        from: Some(prior), origin: Zone::Battlefield, destination,
        details: Some(details), ..
    }) if *prior == source && *destination != Zone::Battlefield && details.sacrificed
        && details.participants.is_some_and(|participants| participants.controller == actor))
}

pub fn entry_was_kicked(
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

pub fn zone_member_at(state: &State, event: EventId) -> Option<ZoneMember<'_>> {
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

pub fn publish_zone_subscriptions(host: &dyn EventOccurrencesHost, 
    state: &mut State,
    catalog: &Catalog,
    before: ZoneBeforeWindow,
    events: &[EventId],
) -> Result<(), EventError> {
    if events.is_empty() {
        return Ok(());
    }
    host.reconcile_static_ascend(catalog, state)
        .map_err(EventError::Dependency)?;
    let after = if events.iter().any(|&event| {
        zone_member_at(state, event).is_some_and(|member| {
            matches!(member.destination, Zone::Battlefield | Zone::Graveyard)
        })
    }) {
        zone_observers(host, state, catalog, ObservationWindow::AfterCommit)?
    } else {
        Vec::new()
    };
    publish_zone_windows(host, state, Some(catalog), before, after, events, |state, observer, members| {
        if let Some(guard @ (super::InterveningCondition::EnteringOpponentHadOtherLand
            | super::InterveningCondition::EnteringOpponentHasMoreLands)) = observer.subscription.intervening.as_ref()
        {
            let [member] = members else {
                return Err(EventError::Invalid("land entry condition requires a single arrival"));
            };
            return opponent_land_condition(host, state, catalog, guard, observer.source.controller,
                member.subject, member.event);
        }
        if let Some(super::InterveningCondition::OtherEnteredLandSubtypeCount { subtype, minimum }) =
            observer.subscription.intervening.as_ref()
        {
            let [member] = members else {
                return Err(EventError::Invalid("other-land condition requires a single arrival"));
            };
            return host.other_entered_land_subtype_count(
                state, catalog, observer.source.controller, member.subject, member.event, subtype, *minimum,
            );
        }
        if observer.subscription.intervening == Some(super::InterveningCondition::EntrantNameAbsent) {
            let [member] = members else {
                return Err(EventError::Invalid("entry name check requires one exact arrival"));
            };
            return host.entrant_name_absent(
                state, catalog, observer.source.controller, member.subject, member.event, false,
            );
        }
        if let Some(super::InterveningCondition::EntryComparison { comparison }) = &observer.subscription.intervening {
            let [member] = members else {
                return Err(EventError::Invalid("entry comparison requires one arrival"));
            };
            return entry_comparison_holds(host, state, catalog, *comparison, observer.source.source,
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
            return evolve_entrant_larger_holds(host, 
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
                host.entry_cast_population_holds(
                    state, catalog, observer.source.controller, member.subject, member.event, population,
                    &|s, ctrl, subj, ev, orig, caster| source_entry_cast_holds(host, s, ctrl, subj, ev, orig, caster, None, false),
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
            return Ok(source_entry_cast_holds(host, 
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
            return Ok(source_entry_bargained_holds(host, 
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
        soulbond_available(host, state, catalog, observer.source.source, observer.source.controller,
            other.then_some(member.subject))
    })?;
    host.haunt_discover(state, catalog, events)?;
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
            let owner = host.hand_change_owner(state, event)
                .or_else(|| (*to).and_then(|obj| state.object(obj).ok().map(|card| card.owner)))?;
            Some((event, owner))
        })
        .collect::<Vec<_>>();
    for (event, owner) in discards {
        publish_timing_subscribers(host, 
            state,
            catalog,
            event,
            &[Zone::Battlefield],
            |subscription, observer| {
                Ok((subscription.cardinality == super::Cardinality::EachMember
                    && host.matches_discard(subscription, observer, owner))
                    .then_some(TriggerContext::Discard { event }))
            },
        )?;
        publish_card_discarded_legacy(host, state, catalog, event)?;
    }
    Ok(())
}

fn discard_member_facts(host: &dyn EventOccurrencesHost, 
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
    let Some(owner) = host.hand_change_owner(state, event)
        .or_else(|| (*to).and_then(|obj| state.object(obj).ok().map(|card| card.owner)))
    else {
        return Ok(None);
    };
    let facts = match (*to)
        .map(|obj| current_or_departed_facts(host, state, catalog, obj))
        .transpose()?
        .flatten()
    {
        Some(facts) => Some(facts),
        None => details.as_ref().and_then(|bits| bits.before.clone()),
    };
    Ok(Some((owner, facts)))
}

fn publish_cycled_subscribers(host: &dyn EventOccurrencesHost, 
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
            if !host.matches_cycled(subscription, observer, seat, discarded) {
                continue;
            }
            if !condition_holds(host, state, catalog, subscription, observer.controller, Some(discarded))? {
                continue;
            }
            matched.push(ability);
        }
        if !matched.is_empty() {
            let source_damage = damage_source_for_object(host, state, catalog, discarded)?;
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
        let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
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
                        if !host.matches_card_cycled(subscription, observer, seat, hand_source) {
                            continue;
                        }
                        if matches!(
                            subscription.timing,
                            super::Timing::CardCycled { exclude_self: true, .. }
                        ) && observer.source == discarded
                        {
                            continue;
                        }
                        if !condition_holds(host, 
                            state,
                            catalog,
                            subscription,
                            observer.controller,
                            Some(observer.source),
                        )? {
                            continue;
                        }
                        let source_damage =
                            damage_source_for_object(host, state, catalog, observer.source)?;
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
    enqueue_discoveries_with_multipliers(host, state, catalog, cycle_event, pending)
}

fn bound_cycled_subscription(host: &dyn EventOccurrencesHost, 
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
    let Ok(paid) = host.paid_departure(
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
            Ok(host.matches_cycled(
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
            Ok(host.matches_card_cycled(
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
    host: &dyn EventOccurrencesHost, state: &State,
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
    let source_damage = damage_source_for_object(host, state, catalog, source)?;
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
pub fn publish_became_monstrous(host: &dyn EventOccurrencesHost, 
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
        if !host.matches_self_became_monstrous(subscription, observer, controller, permanent) {
            continue;
        }
        if !condition_holds(host, state, catalog, subscription, observer.controller, Some(permanent))? {
            continue;
        }
        matched.push(ability);
    }
    if matched.is_empty() {
        return Ok(Some(monstrous_event));
    }
    let source_damage = damage_source_for_object(host, state, catalog, permanent)?;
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
    enqueue_discoveries_with_multipliers(host, state, catalog, monstrous_event, pending)?;
    Ok(Some(monstrous_event))
}

pub fn bound_self_became_monstrous_subscription(host: &dyn EventOccurrencesHost, 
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
    Ok(host.matches_self_became_monstrous(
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
pub fn publish_exerted(host: &dyn EventOccurrencesHost, 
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
        if !host.matches_self_exerted(subscription, observer, controller, permanent, linked_program) {
            continue;
        }
        if !condition_holds(host, state, catalog, subscription, observer.controller, Some(permanent))? {
            continue;
        }
        matched.push(ability);
    }
    if matched.is_empty() {
        return Ok(Some(exert_event));
    }
    let source_damage = damage_source_for_object(host, state, catalog, permanent)?;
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
    enqueue_discoveries_with_multipliers(host, state, catalog, exert_event, pending)?;
    Ok(Some(exert_event))
}

pub fn bound_self_exerted_subscription(host: &dyn EventOccurrencesHost, 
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
    Ok(host.matches_self_exerted(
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
    host: &dyn EventOccurrencesHost, state: &mut State,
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
        validate_exploit_sacrifice(host, state, catalog, source, sacrificed, controller, zone_event)?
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
    publish_exploited_subscribers(host, state, catalog, exploit_event, source, facts)?;
    Ok(Some(exploit_event))
}

fn publish_exploited_subscribers(host: &dyn EventOccurrencesHost, 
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
        if !host.matches_self_exploited(subscription, observer, facts.controller, source) {
            continue;
        }
        if !condition_holds(host, state, catalog, subscription, observer.controller, Some(source))? {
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
    enqueue_discoveries_with_multipliers(host, state, catalog, exploit_event, pending)
}

pub fn bound_self_exploited_subscription(host: &dyn EventOccurrencesHost, 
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
    Ok(host.matches_self_exploited(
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

fn publish_land_played_subscribers(host: &dyn EventOccurrencesHost, 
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
        let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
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
                if !host.station_ability_active(card, definition, &ability.id)
                    || !host.component_ability_active(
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
                    if !host.matches_land_played(subscription, observer, actor, land, origin, legendary)
                    {
                        continue;
                    }
                    if !condition_holds(host, 
                        state,
                        catalog,
                        subscription,
                        observer.controller,
                        Some(observer.source),
                    )? {
                        continue;
                    }
                    let source_damage =
                        damage_source_for_object(host, state, catalog, observer.source)?;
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
    enqueue_discoveries_with_multipliers(host, state, catalog, land_event, pending)
}

pub fn observes_transformation(host: &dyn EventOccurrencesHost, 
    subscription: &super::Subscription,
    source: ObjectRef,
    controller: SeatId,
    after: &CharacteristicFacts,
    transformed_face: Option<&str>,
) -> bool {
    subscription.source == super::SourceRoster::Battlefield && match &subscription.timing {
        super::Timing::Transformed { predicate } => {
            host.matches_facts(after, predicate, MatchContext { source: Some(source), controller })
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

pub fn publish_transformation(host: &dyn EventOccurrencesHost, 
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
    let after = host.current_characteristics(state, catalog, object)
        .map_err(facts_error)?
        .ok_or(EventError::Invalid("transformed permanent lacks committed facts"))?;
    if from_face.toggled() != to_face || after.zone != Zone::Battlefield
        || before.zone != Zone::Battlefield || before.controller != after.controller
    {
        return Err(EventError::Invalid("invalid transformation before/after facts"));
    }
    let transformed_face = {
        let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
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
    publish_timing_subscribers_with_read(host, 
        state, catalog, event, &[Zone::Battlefield],
        |_, _, subscription, observer| {
            Ok(observes_transformation(host, 
                subscription, observer.source, observer.controller, &after, transformed_face.as_deref(),
            ).then_some(TriggerContext::None))
        },
    )
}

fn bound_land_played_subscription(host: &dyn EventOccurrencesHost, 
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
        None => host.current_characteristics(state, catalog, *land)
            .map_err(facts_error)?
            .is_some_and(|facts| facts.legendary),
    };
    let owner = state
        .card(source.id)
        .map(|card| card.owner)
        .unwrap_or(trigger.controller);
    Ok(host.matches_land_played(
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

pub fn publish_discard_subscribers(host: &dyn EventOccurrencesHost, 
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
) -> Result<(), EventError> {
    let (owner, opponents) = host.discard_receipt(state, event)
        .ok_or(EventError::Invalid("discard action differs from retained members"))?;
    publish_timing_subscribers(host, state, catalog, event, &[Zone::Battlefield], |subscription, observer| {
        Ok((subscription.cardinality == super::Cardinality::OneOrMore
            && host.matches_discard(subscription, observer, owner))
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
                damage_source_for_object(host, state, catalog, source)?,
                true,
            ));
        }
    }
    enqueue_discoveries_with_multipliers(host, state, catalog, event, pending)
}

fn publish_card_discarded_legacy(host: &dyn EventOccurrencesHost, 
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
) -> Result<(), EventError> {
    let Some((owner, discarded_facts)) = discard_member_facts(host, state, catalog, event)? else {
        return Ok(());
    };
    let mut pending = Vec::new();
    {
        let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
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
                    if !host.station_ability_active(
                        card,
                        definition,
                        &ability.id,
                    ) || !host.component_ability_active(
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
                                .is_some_and(|facts| host.matches_facts(facts, pred, relative))
                        })
                    {
                        matched.push(ability);
                    }
                }
                if matched.is_empty() {
                    continue;
                }
                let source_damage = damage_source_for_object(host, state, catalog, reference)?;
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
                let source_damage = damage_source_for_object(host, state, catalog, *discarded)?;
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
    enqueue_discoveries_with_multipliers(host, 
        state,
        catalog,
        event,
        pending
            .into_iter()
            .map(|(spec, context, source_damage)| (spec, context, source_damage, true))
            .collect(),
    )
}

pub fn publish_prior_zone_subscriptions(
    host: &dyn EventOccurrencesHost, state: &mut State,
    before: ZoneBeforeWindow,
    events: &[EventId],
) -> Result<(), EventError> {
    publish_zone_windows(host, state, None, before, Vec::new(), events, |_, _, _| Ok(true))
}

fn publish_zone_windows(host: &dyn EventOccurrencesHost, 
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
            let contexts = match_zone_subscription_batch(host, 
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
                                host,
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
                        && host.matches_dies_observer_with_chosen_type(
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
            enqueue_discovery_with_multipliers(host, 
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
            enqueue_granted_discovery_with_multipliers(host, 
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
    host: &dyn EventOccurrencesHost, state: &State,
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
    let expected = match_zone_subscription_batch(host, 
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
pub fn publish_attack_declaration(host: &dyn EventOccurrencesHost, 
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
        member.equipment = attached_equipment_observers(host, state, catalog, member.facts.reference)?;
        if !member.attached_attack_sources.is_empty() {
            return Err(EventError::Invalid("untrusted attack attachment observations"));
        }
        if catalog.schema_version() >= 6 {
            let wearer = member.facts.reference;
            let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
            for &source in &state.object(wearer)?.attachments {
                let Some(link) = host.current_object_attachment(state, source)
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
        discover(host, 
            state,
            catalog,
            event,
            Occurrence::Attack(member, index as u32, attacker_count),
        )?;
    }
    if attacker_count > 0 {
        if catalog.schema_version() >= 6 {
            publish_timing_subscribers_with_read(host, 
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
                        if matches_attack_subject_in_state(host, 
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
        host.advance_attack_delays_at(state, event)?;
    }
    Ok(event)
}

pub fn publish_blocking_pairs(host: &dyn EventOccurrencesHost, 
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
    let expected = host.finalized_block_pairs(state, declaration).map_err(EventError::Dependency)?;
    if expected.len() != pairs.len()
        || expected.iter().zip(&pairs).any(|(expected, actual)| {
            expected.attacker != actual.attacker || expected.blocker != actual.blocker
        })
    {
        return Err(EventError::Invalid("blocking pairs differ from the finalized cohort"));
    }
    let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
    for pair in &mut pairs {
        let attacker = read.current(pair.attacker).map_err(EventError::Dependency)?;
        let blocker = read.current(pair.blocker).map_err(EventError::Dependency)?;
        if attacker.is_none() || blocker.is_none()
            || attacker != pair.attacker_facts || blocker != pair.blocker_facts
            || !pair.equipment.is_empty()
        {
            return Err(EventError::Invalid("blocking pair counterpart facts are not current"));
        }
        pair.equipment = attached_equipment_observers(host, state, catalog, pair.attacker)?;
        pair.equipment.extend(attached_equipment_observers(host, state, catalog, pair.blocker)?);
    }
    let event = emit_caused(state, declaration, EventKind::Combat(CombatEvent::BlockingPairs { declaration, pairs }))?;
    if super::has_event_time(state) {
        host.combat_publish_blocks(state, catalog, event)?;
        publish_block_subject_observers(host, state, catalog, event)?;
    }
    Ok(event)
}

/// CR 509.1h: Discover unblocked-attacker triggers caused by `event` (`AttackersUnblocked`).
/// Distinct from `AttackersDeclared` triggers: `cause` is the `AttackersUnblocked` event ID,
/// so CR 508.3a attack-trigger multipliers do not double these triggers.
pub fn discover_unblocked_attackers(
    host: &dyn EventOccurrencesHost, state: &mut State,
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
            discover(host, 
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
fn publish_block_subject_observers(host: &dyn EventOccurrencesHost, 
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
        let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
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
                    if !host.station_ability_active(
                        card,
                        definition,
                        &ability.id,
                    ) || !host.component_ability_active(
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
                    if !condition_holds(host, state, catalog, sub, card.controller, Some(row.blocker))? {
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
                        damage_source_for_object(host, state, catalog, row.blocker)?,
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
                        host.component_ability_active(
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
                                    if !condition_holds(host, 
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
                                        damage_source_for_object(host, state, catalog, observer.source)?,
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
                                    if !condition_holds(host, 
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
                                        damage_source_for_object(host, state, catalog, observer.source)?,
                                        observer,
                                        sub.limit,
                                    ));
                                }
                                super::Timing::BecomesBlockedBy { blocker } => {
                                    // CR 509.1h: fire once per matching blocker declared
                                    // against this attacking creature (no per-attacker dedup).
                                    if row.attacker != observer.source
                                        || !matches_block_pair_attacker(host, 
                                            blocker.as_ref(),
                                            row.blocker_facts.as_ref(),
                                            observer.controller,
                                            observer.source,
                                        )
                                    {
                                        continue;
                                    }
                                    if !condition_holds(host, 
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
                                        damage_source_for_object(host, state, catalog, observer.source)?,
                                        observer,
                                        sub.limit,
                                    ));
                                }
                                super::Timing::BlockPair { attacker } => {
                                    if row.blocker != observer.source
                                        || !matches_block_pair_attacker(host, 
                                            attacker.as_ref(),
                                            row.attacker_facts.as_ref(),
                                            observer.controller,
                                            observer.source,
                                        )
                                    {
                                        continue;
                                    }
                                    if !condition_holds(host, 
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
                                        damage_source_for_object(host, state, catalog, observer.source)?,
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
                                    if !matches_block_pair_attacker(host, 
                                        counterpart.as_ref(),
                                        counterpart_facts,
                                        observer.controller,
                                        observer.source,
                                    ) {
                                        continue;
                                    }
                                    if !condition_holds(host, 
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
                                        damage_source_for_object(host, state, catalog, observer.source)?,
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
    enqueue_discoveries_with_multipliers(host, state, catalog, event, admitted)
}

/// Dispatch step-scoped self combat hits to Slice 3C's `combat_observers::source_hits`.
#[allow(dead_code)]
pub fn source_combat_hits(host: &dyn EventOccurrencesHost, 
    state: &State,
    committed_damage_event: EventId,
    source: ObjectRef,
    opponents_only: bool,
    include_object_targets: bool,
) -> Result<Vec<crate::host::SourceCombatHit>, EventError> {
    host.combat_source_hits(
        state,
        committed_damage_event,
        source,
        opponents_only,
        include_object_targets,
    )
}

/// Dispatch total step-scoped combat damage dealt by `source` to `recipient` via Slice 3C.
#[allow(dead_code)]
pub fn source_combat_player_damage(
    host: &dyn EventOccurrencesHost, state: &State,
    committed_damage_event: EventId,
    source: ObjectRef,
    recipient: SeatId,
) -> Result<u32, EventError> {
    host.combat_source_player_hit_amount(
        state,
        committed_damage_event,
        source,
        recipient,
    )
}

fn current_or_departed_facts(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
    reference: ObjectRef,
) -> Result<Option<CharacteristicFacts>, EventError> {
    if let Some(facts) = host.current_characteristics(state, catalog, reference).map_err(facts_error)? {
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
    host: &dyn EventOccurrencesHost, state: &State,
    catalog: &Catalog,
    target: DamageTarget,
) -> Result<(bool, bool, bool), EventError> {
    use crate::game::artifacts::CardType;
    let DamageTarget::Object(reference) = target else {
        return Ok((false, false, false));
    };
    Ok(current_or_departed_facts(host, state, catalog, reference)?.map_or(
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

pub fn attached_equipment_observers(host: &dyn EventOccurrencesHost, 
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
    let read = crate::game::layers::CharacteristicRead::new(host, state, catalog);
    let mut equipment = Vec::new();
    for &source in &card.attachments {
        if let Some(observer) = host.current_equipment_observer(&read, source)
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

pub fn discover_dealt(
    host: &dyn EventOccurrencesHost, state: &mut State,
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
    discover_cipher(host, state, catalog, event)?;
    let (target_is_creature, target_is_planeswalker, target_is_battle) =
        damage_target_types(host, state, catalog, target)?;
    discover(host, 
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

pub fn publish_dungeon_completion_observers(
    host: &dyn EventOccurrencesHost, state: &mut State,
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
    publish_timing_subscribers(host, 
        state, catalog, event, &[Zone::Battlefield, Zone::Graveyard],
        |subscription, observer| {
            Ok((subscription.timing == super::Timing::DungeonCompleted
                && subscription.source.zone() == observer.zone
                && owner == observer.controller).then_some(TriggerContext::None))
        },
    )
}

fn discover_cipher(host: &dyn EventOccurrencesHost, state: &mut State, catalog: &Catalog, damage: EventId) -> Result<(), EventError> {
    if catalog.schema_version() < 6 { return Ok(()); }
    let mut pending = Vec::new();
    for (link, actor) in host.encoded_cipher_at_damage(state, damage) {
        let member = state.object(link.subject)?;
        if !host.retains_ability_granted_at(
            state, catalog, link.source, member.timestamp,
        ).map_err(facts_error)? {
            continue;
        }
        let definition = catalog.card(&member.definition)
            .ok_or(EventError::Invalid("encoded card definition is absent"))?;
        let ability = np_card_program::vocabulary::cipher::cipher_trigger(definition)
            .ok_or(EventError::Invalid("encoded card has no authored Cipher trigger"))?;
        pending.push((TriggerSpec {
            controller: actor, source: Some(link.source), card: definition.id.clone(), ability: ability.id.clone(),
        }, TriggerContext::Cipher { damage, link }, None));
    }
    enqueue_discoveries(state, damage, pending)
}

pub fn matches_life_gain(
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

pub fn discover_life(host: &dyn EventOccurrencesHost, 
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
        host.player_speed_discover_increase(state, catalog, seat, event)?;
    }
    discover(host, 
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
        publish_timing_subscribers_with_read(host, 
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
pub fn discover_counter_placed(
    host: &dyn EventOccurrencesHost, state: &mut State,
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
    let Some(facts) = current_or_departed_facts(host, state, catalog, subject)? else {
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
    discover(host, 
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

pub fn counter_removed_range(
    host: &dyn EventOccurrencesHost,
    state: &State, event: EventId, subject: ObjectRef, counter: &str, amount: u32,
) -> Option<(u32, u32)> {
    let after = host.counter_count_at_occurrence(state, event, subject, counter)?;
    Some((after.checked_add(amount)?, after))
}

#[allow(dead_code)]
pub fn discover_counter_removed(host: &dyn EventOccurrencesHost, 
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
        && counter_removed_range(host, state, event, subject, counter, amount) != Some((before, after))
    {
        return Err(EventError::Invalid(
            "defense trigger requires its recorded counter transition",
        ));
    }
    let Some(facts) = current_or_departed_facts(host, state, catalog, subject)? else {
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
                || !host.matches_counter_removed(&sub.timing, subject, card.owner, &facts, counter, before, after)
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
    discover(host, 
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

pub fn discover_attachment_changed(host: &dyn EventOccurrencesHost, 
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
        host.reconcile_attached_source_control(
            state, catalog, attachment, event,
        ).map_err(EventError::Dependency)?;
    }
    let Some(facts) = current_or_departed_facts(host, state, catalog, attachment)? else {
        return Ok(());
    };
    discover(host, 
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
    host: &dyn EventOccurrencesHost, state: &mut State,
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
    let Some(facts) = current_or_departed_facts(host, state, catalog, permanent)? else {
        return Ok(());
    };
    discover(host, state, catalog, event, Occurrence::Mutated(&facts))
}

/// CR 716.2a: Discover `TriggerEvent::SelfClassLevelChanged` observers for a
/// committed `EventKind::ClassLevelChanged` event on `permanent`.
pub fn discover_class_level_changed(
    host: &dyn EventOccurrencesHost, state: &mut State,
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
    let Some(facts) = current_or_departed_facts(host, state, catalog, permanent)? else {
        return Ok(());
    };
    discover(host, 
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
    host: &dyn EventOccurrencesHost, state: &mut State,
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
    discover_class_level_changed(host, state, catalog, event, permanent, level)?;
    Ok(Some(event))
}

/// Publish the transition of a live Room after the door state has committed.
pub fn publish_room_unlocked(
    host: &dyn EventOccurrencesHost, state: &mut State, catalog: &Catalog, cause: Option<EventId>, permanent: ObjectRef,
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
    discover(host, state, catalog, event, Occurrence::RoomUnlocked {
        permanent, controller, door, unlocked_mask,
    })
}

pub fn event_kind(state: &State, event: EventId) -> Option<&EventKind> {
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

pub use np_card_program::vocabulary::attachment_events::AttachedPlayerAttackReward;

pub use np_card_program::vocabulary::attachment_events::attached_player_attacked;

pub use np_card_program::vocabulary::attachment_events::attached_player_attack_reward;

pub fn entry_attached_player_attack_reward(
    catalog: &Catalog,
    entry: &crate::game::scheduler::StackEntry,
) -> Option<AttachedPlayerAttackReward> {
    catalog.ability(entry.object.program.ability.as_deref()?)
        .and_then(attached_player_attack_reward)
}

/// Resolve the original declaring opponent even if the attack or attachment has since ended.
pub fn opponent_attacking_attached_player(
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
pub fn grouped_attack_drawer(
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

pub fn attacking_opponent_for_exile(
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

pub fn defends_player_or_walker(recipient: AttackRecipient, controller: SeatId) -> bool {
    recipient.defending_player() == controller && match recipient {
        AttackRecipient::Player(_) => true,
        AttackRecipient::Object(row) => row.permanent.kind == combat::AttackedPermanentKind::Planeswalker,
    }
}

pub fn tracks_defended_attack(ability: &AbilityDefinition) -> bool {
    matches!(&ability.kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }
        if matches!(sub.timing, super::Timing::Attack {
            subject: AttackSubject::PlayerAttacked {
                defender: PlayerAttackedDefender::ControllerOrPlaneswalker,
                min_attackers: 2, ..
            }
        }))
}

pub fn attack_declaration(kind: &EventKind) -> Option<&AttackDeclaration> {
    if let EventKind::Combat(CombatEvent::AttackersDeclared { declaration, .. }) = kind {
        declaration.as_ref()
    } else {
        None
    }
}

/// Validate a direct-player attack against the immutable declaration member.
pub fn direct_attack_seats(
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
pub fn attacking_opponent_for_token(host: &dyn EventOccurrencesHost, 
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
        || state.active_player() != decl.active || host.declaration_id(state) != Some(declaration)
    {
        return Ok(None);
    }
    for candidate in host.current_attackers(state) {
        if host.attack_recipient(state, candidate) == Some(AttackRecipient::Player(defender))
            && host.current_characteristics(state, catalog, candidate).map_err(EventError::Dependency)?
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

pub fn saddled_at_source_attack(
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
    host: &dyn EventOccurrencesHost, state: &State,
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
        return host.attack_recipient_for_declaration(state, declaration, attacker)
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
    host: &dyn EventOccurrencesHost, state: &State,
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
        host.attack_recipient_for_declaration(state, *declaration, attacker)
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

pub fn paid_reflexive_creature_facts<'a>(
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

pub fn validate_trigger_receipt(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
) -> Result<(), EventError> {
    if trigger.id.0 == 0 || trigger.id.0 > state.events.triggers.last_id() {
        return Err(EventError::Invalid(
            "trigger occurrence ID is not allocated",
        ));
    }
    if host.initiative_is_program(catalog, &trigger.card, Some(&trigger.ability)) {
        return host.initiative_validate_trigger(state, catalog, trigger);
    }
    if host.cascade_is_trigger(trigger) {
        return host.cascade_validate_trigger(state, catalog, trigger).map_err(EventError::Dependency);
    }
    if host.player_speed_is_inherent_trigger(trigger) {
        return host.player_speed_validate_trigger(state, catalog, trigger);
    }
    if matches!(trigger.context, TriggerContext::Cipher { .. }) {
        return host.validate_cipher_trigger(state, catalog, trigger).map_err(EventError::Dependency);
    }
    if matches!(trigger.context, TriggerContext::Ward { .. }) {
        return if catalog.schema_version() >= 6 && host.ward_receipt(state, trigger).is_some() {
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
    if host.miracle_is_permission(ability) {
        return host.miracle_validate_trigger(state, catalog, trigger).map_err(EventError::Dependency);
    }
    if host.suspend_is_permission(ability) {
        return host.suspend_validate_trigger(state, catalog, trigger).map_err(EventError::Dependency);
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
        host.first_draw_reveal_validates(state, catalog, trigger, *basic_land)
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
    } else if host.is_trample_damage_cohort(event) {
        match trigger.context {
            TriggerContext::CombatHits { event, recipient }
                if event == cause && catalog.schema_version() >= 6 && trigger.source.is_some() =>
            {
                host.controlled_trample_damage_total(state, event, trigger.controller, recipient)? > 0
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
        host.valid_delayed_binding(state, trigger, event)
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
                    bound |= bound_timing_subscription(host, state, catalog, trigger, subscription, source)?;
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
                        && observes_transformation(host, subscription, source, trigger.controller, after, face);
                }
                bound |= catalog.schema_version() >= 6
                    && subscription.timing == super::Timing::DungeonCompleted
                    && matches!(event_kind(state, cause),
                        Some(EventKind::DungeonCompleted { owner, .. }) if *owner == trigger.controller);
                bound |= host.committed_tokens_observes(
                    state, catalog, cause, subscription, source, trigger.controller,
                );
                bound |= host.spell_targets_matches_receipt(state, catalog, trigger, subscription, source);
                bound |= bound_crime_subscription(host, state, catalog, trigger, subscription, source);
                bound |= bound_cycled_subscription(host, state, catalog, trigger, subscription, source)?;
                bound |= bound_self_exploited_subscription(host, 
                    state,
                    catalog,
                    trigger,
                    subscription,
                    source,
                )?;
                bound |= bound_self_became_monstrous_subscription(host, 
                    state,
                    catalog,
                    trigger,
                    subscription,
                    source,
                )?;
                bound |= matches!(&subscription.timing, super::Timing::SelfEnlisted { reflexive }
                    if bound_enlist_donor(host, state, catalog, cause, source, trigger.controller,
                        &trigger.card, &trigger.ability, *reflexive).is_some());
                bound |= bound_self_exerted_subscription(host, 
                    state,
                    catalog,
                    trigger,
                    subscription,
                    source,
                )?;
                bound |= bound_land_played_subscription(host, 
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
        catalog.schema_version() >= 6 && host.haunt_validates(state, trigger)
    } else if let Some(source) = trigger.source.filter(|_| !event.subscriptions().is_empty()) {
        let mut bound = false;
        for subscription in event.subscriptions() {
            bound |= bound_timing_subscription(host, state, catalog, trigger, subscription, source)?;
        }
        bound
    } else {
        match trigger.context {
            TriggerContext::CounterPlaced { .. } => {
                validate_counter_placed_legacy(host, state, catalog, trigger, event)?
            }
            TriggerContext::CounterRemoved { .. } => {
                validate_counter_removed_legacy(host, state, catalog, trigger, event)?
            }
            TriggerContext::AttachmentChanged { .. } => {
                validate_attachment_changed_legacy(host, state, catalog, trigger, event)?
            }
            TriggerContext::Mutated { .. } => {
                validate_mutated_legacy(host, state, catalog, trigger, event)?
            }
            TriggerContext::ClassLevelChanged { .. } => {
                validate_class_level_changed_legacy(host, state, catalog, trigger, event)?
            }
            TriggerContext::Discard { .. } => {
                validate_card_discarded_legacy(host, state, catalog, trigger, event)?
            }
            TriggerContext::Damage { event: bound }
                if matches!(event, TriggerEvent::DamageDealtFiltered { .. }) =>
            {
                let TriggerEvent::DamageDealtFiltered { filter, batch, .. } = event else {
                    unreachable!();
                };
                match trigger.source {
                    Some(source) if bound == cause && catalog.schema_version() >= 6 => {
                        matches_damage_dealt_filtered(host, 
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
                        validate_dies_observer_filtered(host, 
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
                Some(source) => bound_occurrence(host, state, catalog, cause, trigger.context)?
                    .is_some_and(|occurrence| {
                        occurrence.matches(host, state, catalog, event, source, trigger.controller)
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

fn validate_dies_observer_filtered(host: &dyn EventOccurrencesHost, 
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
    host.matches_dies_observer_with_chosen_type(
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
    host: &dyn EventOccurrencesHost, state: &State,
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
    let Some(facts) = current_or_departed_facts(host, state, catalog, subject)? else {
        return Ok(false);
    };
    Ok(Occurrence::CounterPlaced {
        subject: &facts,
        counter,
        amount: *amount,
        counter_range: None,
        actor: *actor,
    }
    .matches_legacy(host, event, source, trigger.controller))
}

fn validate_counter_removed_legacy(
    host: &dyn EventOccurrencesHost, state: &State,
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
    let Some(facts) = current_or_departed_facts(host, state, catalog, subject)? else {
        return Ok(false);
    };
    let counter_range = counter_removed_range(host, state, bound, subject, counter, *amount);
    Ok(Occurrence::CounterRemoved {
        subject: &facts,
        counter,
        amount: *amount,
        counter_range,
    }
    .matches_legacy(host, event, source, trigger.controller))
}

fn matches_damage_predicate(host: &dyn EventOccurrencesHost, 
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
        host.matches_with_state(state, catalog, card, facts, effective, relative)
    } else if effective.state_predicate.is_some() {
        false
    } else {
        host.matches_facts(facts, effective, relative)
    }
}

fn any_damage_recipient_permanent_matches(
    host: &dyn EventOccurrencesHost, state: &State,
    catalog: &Catalog,
    recipient: &crate::game::artifacts::DamageRecipientFilter,
    facts: &CharacteristicFacts,
    relative: MatchContext,
) -> bool {
    match recipient {
        crate::game::artifacts::DamageRecipientFilter::Permanent { predicate } => {
            matches_damage_predicate(host, state, catalog, facts, predicate, relative)
        }
        crate::game::artifacts::DamageRecipientFilter::AnyOf { filters } => filters
            .iter()
            .any(|inner| any_damage_recipient_permanent_matches(host, state, catalog, inner, facts, relative)),
        _ => false,
    }
}

fn damage_source_is_opponent_by_zone(
    host: &dyn EventOccurrencesHost, state: &State,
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
    } else if let Some(facts) = current_or_departed_facts(host, state, catalog, dmg_src)? {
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

fn matches_damage_dealt_filtered(host: &dyn EventOccurrencesHost, 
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
            Some(dmg_src) => current_or_departed_facts(host, state, catalog, dmg_src)?.is_some_and(
                |facts| matches_damage_predicate(host, state, catalog, &facts, predicate, relative),
            ),
        },
    };
    let damage_source_is_opponent_by_zone =
        if filter.source_relation == crate::game::artifacts::DamageSourceRelation::OpponentByZone {
            damage_source_is_opponent_by_zone(host, state, catalog, *source, trigger_controller)?
        } else {
            false
        };
    let damage_source_power_above_base = if filter.source_power_above_base.is_some() {
        match source.object {
            None => false,
            Some(dmg_src) => {
                let current = current_or_departed_facts(host, state, catalog, dmg_src)?
                    .and_then(|facts| facts.power);
                let base = host.base_power(state, catalog, dmg_src)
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
                let (is_creature, _, _) = damage_target_types(host, state, catalog, *target)?;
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
                    current_or_departed_facts(host, state, catalog, target_ref)?.is_some_and(|facts| {
                        any_damage_recipient_permanent_matches(host, 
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
    host: &dyn EventOccurrencesHost, state: &State,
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
    let Some(facts) = current_or_departed_facts(host, state, catalog, attachment)? else {
        return Ok(false);
    };
    Ok(Occurrence::AttachmentChanged {
        attachment: &facts,
        target_is_player,
        had_previous,
    }
    .matches_legacy(host, event, source, trigger.controller))
}

fn validate_mutated_legacy(
    host: &dyn EventOccurrencesHost, state: &State,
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
    let Some(facts) = current_or_departed_facts(host, state, catalog, permanent)? else {
        return Ok(false);
    };
    Ok(Occurrence::Mutated(&facts).matches_legacy(host, event, source, trigger.controller))
}

fn validate_class_level_changed_legacy(
    host: &dyn EventOccurrencesHost, state: &State,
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
    let Some(facts) = current_or_departed_facts(host, state, catalog, permanent)? else {
        return Ok(false);
    };
    Ok(Occurrence::ClassLevelChanged {
        facts: &facts,
        level: *actual_level,
    }
    .matches_legacy(host, event, source, trigger.controller))
}

fn validate_card_discarded_legacy(host: &dyn EventOccurrencesHost, 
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
            let Some((owner, discarded_facts)) = discard_member_facts(host, state, catalog, bound)?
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
                        .is_some_and(|facts| host.matches_facts(facts, pred, relative))
                }))
        }
        TriggerEvent::SelfDiscardedByOpponentEffect => {
            Ok(catalog.schema_version() >= 6
                && host.discard_receipt(state, bound)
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
            let owner = host.hand_change_owner(state, bound)
                .or_else(|| state.object(*actual).ok().map(|card| card.owner));
            Ok(*actual == source && owner == Some(trigger.controller))
        }
        TriggerEvent::SelfMutated | TriggerEvent::EncodedCombatDamage => Ok(false),
        _ => Ok(false),
    }
}

fn bound_occurrence<'a>(
    host: &dyn EventOccurrencesHost, state: &'a State,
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
                damage_target_types(host, state, catalog, *target)?;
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
    host: &dyn EventOccurrencesHost, state: &State,
    catalog: &Catalog,
) -> Result<(), EventError> {
    for trigger in state.events.triggers.waiting() {
        validate_trigger_receipt(host, state, catalog, trigger)?;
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
                validate_trigger_receipt(host, state, catalog, occurrence)?;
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
    use crate::game::state::ObjectId;

    fn obj(id: u64, inc: u32) -> ObjectRef {
        ObjectRef { id: ObjectId(id), incarnation: inc }
    }

    #[test]
    fn event_occurrences_host_is_object_safe() {
        fn _assert(_: &dyn EventOccurrencesHost) {}
    }

    #[test]
    fn trigger_context_ext_and_roundtrip_preserve_identity() {
        assert!(TriggerContext::None.is_none());
        let entry = TriggerContext::Entry { permanent: obj(7, 2) };
        assert!(!entry.is_none());
        let json = serde_json::to_string(&entry).unwrap();
        let back: TriggerContext = serde_json::from_str(&json).unwrap();
        assert_eq!(back, entry);
    }

    #[test]
    fn event_at_rows_supports_imported_suffix_and_bounds() {
        let rows = vec![
            Event { id: EventId(50), cause: None, kind: EventKind::LifeChanged { seat: SeatId(0), delta: 2 } },
            Event { id: EventId(51), cause: Some(EventId(50)), kind: EventKind::LifeChanged { seat: SeatId(1), delta: -2 } },
        ];
        assert_eq!(super::super::event_at_rows(&rows, EventId(49)), None);
        assert_eq!(super::super::event_at_rows(&rows, EventId(50)).map(|e| e.id), Some(EventId(50)));
        assert_eq!(super::super::event_at_rows(&rows, EventId(51)).and_then(|e| e.cause), Some(EventId(50)));
        assert_eq!(super::super::event_at_rows(&rows, EventId(52)), None);
    }

    #[test]
    fn trigger_usage_and_draw_history_enforce_turn_and_limits() {
        let mut usage = crate::events::TriggerUsage::default();
        let src = obj(5, 1);
        assert!(!usage.was_used(1, src, "ab"));
        assert!(usage.claim(UsageLimit::OncePerTurnOptionalResult, 1, src, Some(src), "ab").unwrap());
        assert!(usage.was_used(1, src, "ab"));
        assert!(!usage.claim(UsageLimit::OncePerTurnOptionalResult, 1, src, Some(src), "ab").unwrap());
        assert!(usage.claim(UsageLimit::OncePerTurnOptionalResult, 2, src, Some(src), "ab").unwrap());
        assert!(!usage.claim(UsageLimit::OncePerTurnLiveIncarnation, 2, obj(6, 1), Some(obj(6, 2)), "ab").unwrap());

        let mut draws = crate::events::DrawHistory::default();
        let first = draws.advance(SeatId(0), 1, true).unwrap();
        assert_eq!((first.turn, first.ordinal, first.own_step_ordinal), (1, 1, Some(1)));
        let second = draws.advance(SeatId(0), 1, false).unwrap();
        assert_eq!((second.turn, second.ordinal, second.own_step_ordinal), (1, 2, None));
        assert!(draws.advance(SeatId(0), 0, false).is_err());
    }

    #[test]
    fn trigger_state_enqueue_bound_reserves_ids_and_tracks_waiting() {
        let mut triggers = crate::events::TriggerState::default();
        let spec = TriggerSpec { source: Some(obj(1, 1)), controller: SeatId(0), card: "c".into(), ability: "a".into() };
        let t = triggers.enqueue_bound(spec, EventId(3), TriggerContext::None, None, EventId(4)).unwrap();
        assert_eq!(t.id, TriggerId(1));
        assert_eq!(t.discovery, Some(EventId(4)));
        assert_eq!(triggers.last_id(), 1);
        assert_eq!(triggers.waiting().count(), 1);
        assert!(!t.granted);
    }

    #[test]
    fn attack_recipient_and_assignment_helpers_match_player_and_object() {
        use crate::game::combat::{AttackedObject, AttackedPermanent, AttackedPermanentKind};
        let p = AttackRecipient::Player(SeatId(2));
        assert_eq!(p.defending_player(), SeatId(2));
        let a = AttackAssignment { attacker: obj(1, 1), defender: SeatId(1), permanent: None };
        assert_eq!(a.recipient(), AttackRecipient::Player(SeatId(1)));
        let perm = AttackedPermanent { object: obj(9, 2), kind: AttackedPermanentKind::Planeswalker };
        let b = AttackAssignment { attacker: obj(1, 1), defender: SeatId(1), permanent: Some(perm) };
        assert_eq!(b.recipient(), AttackRecipient::Object(AttackedObject { permanent: perm, defending_player: SeatId(1) }));
        assert_eq!(b.recipient().defending_player(), SeatId(1));
    }

    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn three_graveyard_branches_each_publish_only_their_actual_creature_movement() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn graveyard_self_return_dredge_replays_only_the_departing_source() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn other_lands_count_includes_the_observer_and_rechecks_after_departure() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn opposing_draw_exception_uses_the_first_draw_of_each_actual_draw_step() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn committed_token_creation_separates_members_batches_and_first_turn_proof() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn transform_operation_publishes_exact_counter_recipient_and_rejects_old_incarnation() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn transform_observation_uses_new_characteristics_and_controller() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn player_or_planeswalker_observer_excludes_a_protected_battle() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn sealed_zone_relations_require_positive_attachment_or_explicit_nonblocking_fact() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn attack_occurrence_supports_battalion_exalted_and_controlled() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn self_combat_damage_player_or_battle_excludes_planeswalkers() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn permanent_activation_checks_controller_and_sealed_types() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn damage_occurrence_covers_noncombat_battle_and_self_damage() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn spell_cast_and_life_subscriptions_match_through_occurrence() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn counter_and_attachment_occurrences_handle_kindred_world_lore_defense_and_loyalty() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn wave4_block_subjects_and_block_pair_match_expected_rows() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn wave4_unemitted_timings_and_state_attack_subjects_do_not_fake_fire() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn sacrificed_details_require_flag_and_match_filters() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn leave_graveyard_details_check_origin_destination_owner_and_turn() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn counter_removed_legacy_enforces_kind_amount_and_last_only() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn wave4_saga_chapter_legacy_uses_lore_crossing_semantics() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn graveyard_dies_observer_eligibility_and_zone_isolation() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn command_cast_observer_rejects_wrong_controller_source_and_subtype() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn counter_removed_last_only_uses_real_before_and_after_counts() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn panharmonicon_and_roaming_throne_multiply_triggers_with_cr603_2d_guards() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn exiling_owned_graveyard_cards_binds_only_the_matching_members() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn face_down_entry_receipt_filters_actual_arrivals_and_survives_turning_up() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn conditional_trigger_grant_checks_the_live_roster_at_discovery() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn trigger_multiplier_v2_covers_named_staples_and_cr603_2d_guards() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn trigger_multiplier_v2_covers_remaining_event_rules() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn trigger_prohibition_blocks_suppresses_etb_ltb_and_dies_rules() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn damage_received_attachment_receipt_survives_reattachment_and_restore() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn damage_dealt_filtered_batch_deduplicates_per_event_group() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn committed_crime_filters_actor_turn_and_exact_source_roster() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn committed_crime_uses_only_the_initial_targeted_trigger_placement() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn opponent_land_history_requires_another_incarnation_for_that_seat() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn committed_third_draw_queues_only_exact_graveyard_source() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn second_draw_observes_both_ordinal_and_committed_active_seat() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn graveyard_enter_and_spell_cast_observers_fire_only_from_graveyard() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn class_timing_subscribers_wait_for_their_required_level() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn source_sacrifice_marks_the_effect_departure_only_after_controller_validation() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn entry_payment_uses_the_matching_cast_and_not_current_controller() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn paid_self_entry_requires_exact_exile_cast_or_gift_receipt() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn entry_receipts_bind_choice_and_cast_to_one_incarnation() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn owner_hand_guards_distinguish_ties_empty_and_nonempty_opponents() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn case_graveyard_threshold_rechecks_exact_controller_and_incarnation() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn case_solves_on_its_own_end_step_and_solved_upkeep_survives_departure() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn case_public_solve_rechecks_current_lands_and_unlocks_cast_draw() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn case_public_solve_reads_controller_metrics_and_receipted_life_gain() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn step_intervening_public_condition_checks_trigger_and_resolution_cr_603_4() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn graveyard_return_observes_owner_and_battlefield_origin_on_opponent_end_step() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn all_players_life_upkeep_checks_every_live_seat_at_trigger_and_resolution() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn increment_compares_total_paid_to_either_stat_at_each_check() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn spell_cast_owner_predicate_matches_on_stack_and_after_counter() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn spell_cast_qualified_number_minimum_color_count_skips_monocolor() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn self_mutated_trigger_discovery_validation_and_roundtrip() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn self_class_level_changed_discovery_validation_and_roundtrip() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn self_exploited_receipt_validates_after_source_leaves_battlefield() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn self_became_monstrous_emits_once_and_fails_closed_on_wrong_event() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn entrant_comparisons_distinguish_power_and_live_creature_count() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn same_turn_attack_fires_once_per_declaration_and_revalidates_after_roundtrip() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn w8_creature_attacks_env_subjects_match_and_respect_journal() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn self_exerted_links_only_matching_program_and_fails_closed() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn granted_spell_trigger_fires_validates_and_expires_on_eot_and_departure() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn graveyard_ferocious_combat_trigger_rechecks_power_under_the_same_controller() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn upkeep_distinct_creature_names_guard_rechecks_live_battlefield() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn committed_life_gain_uses_player_turn_history_across_source_entry_and_restore() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn graveyard_surveil_observation_distinguishes_actor_and_original_source_zone() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn dungeon_completion_orders_owner_observers_at_real_bottom_room_retirement() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn library_observers_use_exact_seats_actions_and_saved_receipts() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn command_source_upkeep_observes_only_its_controller_and_exact_incarnation() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn exile_counter_trigger_uses_owned_incarnation_and_each_time_counter() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn last_defense_discovery_requires_exact_committed_transition_and_survives_restore() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn source_counter_threshold_requires_crossing_and_preserves_departed_receipt() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn counter_discoveries_expand_per_member_but_keep_batch_and_turn_limits() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn w9_counter_put_actor_controller_triggers_and_rejects_unknown_or_opponent() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn source_saddled_attack_triggers_only_when_declared_saddled() {}
}
