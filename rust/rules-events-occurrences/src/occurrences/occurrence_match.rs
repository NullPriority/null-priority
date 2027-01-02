use super::*;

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
pub(super) fn spell_targets_publish(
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

pub(super) fn matches_attack_predicate(host: &dyn EventOccurrencesHost, 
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

    pub(super) fn matches(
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

    pub(super) fn matching_subscription<'e>(
        self,
        host: &dyn EventOccurrencesHost,
        state: Option<&State>,
        catalog: Option<&Catalog>,
        event: &'e TriggerEvent,
        source: ObjectRef,
        controller: SeatId,
    ) -> Option<&'e crate::events::Subscription> {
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
        roster: crate::events::SourceRoster,
    ) -> Option<&'e crate::events::Subscription> {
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
        roster: crate::events::SourceRoster,
    ) -> Option<&'e crate::events::Subscription> {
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
        subscription: &crate::events::Subscription,
        source: ObjectRef,
        controller: SeatId,
    ) -> bool {
        self.matches_subscription_with_state(host, None, None, subscription, source, controller)
    }

    pub fn matches_subscription_with_state(
        self,host: &dyn EventOccurrencesHost,
        state: Option<&State>,
        catalog: Option<&Catalog>,
        subscription: &crate::events::Subscription,
        source: ObjectRef,
        controller: SeatId,
    ) -> bool {
        use crate::events::Timing;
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
pub(super) fn is_first_combat_phase_at_event(state: &State, event_id: EventId) -> bool {
    let mut current_turn: Option<(u64, SeatId)> = None;
    let mut combat_count_for_turn: u32 = 0;
    for row in crate::events::journal(state) {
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
pub(super) fn is_first_source_declared_attack_at_event(
    state: &State,
    event_id: EventId,
    source: ObjectRef,
) -> bool {
    let mut target_turn: Option<u64> = None;
    let mut current_turn: Option<u64> = None;
    let mut found = false;
    for row in crate::events::journal(state) {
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
    for row in crate::events::journal(state) {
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

pub(super) fn has_other_controlled_subtype(host: &dyn EventOccurrencesHost, 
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

pub(super) fn state_attack_subscription<'e>(
    host: &dyn EventOccurrencesHost, state: &State,
    catalog: &Catalog,
    declaration: EventId,
    member: u32,
    attacker: ObjectRef,
    source: ObjectRef,
    controller: SeatId,
    event: &'e TriggerEvent,
) -> Result<Option<&'e crate::events::Subscription>, EventError> {
    for subscription in event.subscriptions() {
        if subscription.source != crate::events::SourceRoster::Battlefield {
            continue;
        }
        if let crate::events::Timing::Attack {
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

pub(super) fn increment_holds(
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
    timing: &crate::events::Timing,
    trigger_source: ObjectRef,
    trigger_controller: SeatId,
) -> Result<bool, EventError> {
    let crate::events::Timing::SpellCast {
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
    timing: &crate::events::Timing,
    trigger_source: ObjectRef,
    trigger_controller: SeatId,
) -> Result<bool, EventError> {
    let crate::events::Timing::SpellCast {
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
        let Some(target_time) = crate::events::event_time(state, event) else {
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
        let count = if let Some(target_time) = crate::events::event_time(state, event) {
            let turn_sequence = target_time.turn_sequence;
            let mut total = 1usize;
            for row in crate::events::journal(state).iter().take_while(|row| row.id < event) {
                if crate::events::event_time(state, row.id)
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
            for row in crate::events::journal(state).iter().take_while(|row| row.id < event) {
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

pub(super) fn state_spell_cast_subscription<'e>(
    state: &State,
    read: &crate::game::layers::CharacteristicRead<'_>,
    event: EventId,
    source: ObjectRef,
    controller: SeatId,
    roster: crate::events::SourceRoster,
    trigger_event: &'e TriggerEvent,
) -> Result<Option<&'e crate::events::Subscription>, EventError> {
    for subscription in trigger_event.subscriptions() {
        if subscription.source == roster
            && matches!(subscription.timing, crate::events::Timing::SpellCast { .. })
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
pub(super) fn step_matches_in_state(host: &dyn EventOccurrencesHost, 
    state: &State,
    read: &crate::game::layers::CharacteristicRead<'_>,
    allow_attached_step: bool,
    subscription: &crate::events::Subscription,
    observer: Observer,
    event: EventId,
    turn: u64,
    active: SeatId,
    actual: Step,
) -> Result<bool, EventError> {
    let crate::events::Timing::Step { step, player, .. } = &subscription.timing else {
        return Ok(false);
    };
    if *step != actual || subscription.source.zone() != observer.zone {
        return Ok(false);
    }
    match *player {
        crate::events::StepPlayer::AttachedPermanentController { required_type } => {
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
        crate::events::StepPlayer::AttachedPlayer => {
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
        crate::events::StepPlayer::ChosenOpponent => {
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

pub(super) fn is_first_matching_attack_member(
    host: &dyn EventOccurrencesHost,
    state: &State,
    catalog: &Catalog,
    declaration: EventId,
    member: u32,
    subscription: &crate::events::Subscription,
    source: ObjectRef,
    controller: SeatId,
) -> bool {
    if subscription.cardinality != crate::events::Cardinality::OneOrMore {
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
pub(super) fn matches_becomes_blocked_subject_row(
    subject: crate::events::BecomesBlockedSubject,
    observer: ObjectRef,
    observer_controller: SeatId,
    attached_to: Option<AttachmentTarget>,
    row: &DeclaredBlockPair,
) -> bool {
    match subject {
        crate::events::BecomesBlockedSubject::Source => row.attacker == observer,
        crate::events::BecomesBlockedSubject::Controlled => row
            .attacker_facts
            .as_ref()
            .is_some_and(|facts| facts.controller == observer_controller),
        crate::events::BecomesBlockedSubject::AttachedCreature => {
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

