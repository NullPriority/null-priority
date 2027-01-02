use super::*;

pub fn bound_timing_subscription(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    subscription: &crate::events::Subscription,
    source: ObjectRef,
) -> Result<bool, EventError> {
    let event = trigger.cause;
    if subscription.source == crate::events::SourceRoster::Command && catalog.schema_version() < 6 {
        return Ok(false);
    }
    if matches!(
        subscription.timing,
        crate::events::Timing::EquippedBlockedByCreature
            | crate::events::Timing::GoadedCombatDamageToOpponent
            | crate::events::Timing::ControlledCombatDamageToPlayer { .. }
            | crate::events::Timing::SourceReceivesCombatDamage
    ) {
        return host.combat_matches_receipt(state, trigger, subscription, source);
    }
    if matches!(subscription.timing, crate::events::Timing::TokensCreated { .. }) {
        return host.token_observers_matches_receipt(state, catalog, trigger, subscription);
    }
    if matches!(subscription.timing, crate::events::Timing::Renowned { .. }) {
        return Ok(catalog.schema_version() >= 6
            && host.renown_matches_receipt(state, trigger, subscription, source));
    }
    if let crate::events::Timing::LifeGain { scope } = subscription.timing {
        return Ok(catalog.schema_version() >= 6
            && matches!(trigger.context, TriggerContext::Life { event: bound } if bound == event)
            && matches_life_gain(state, event, trigger.controller, scope));
    }
    if let crate::events::Timing::Unblocked { subject } = &subscription.timing {
        let TriggerContext::Attack { declaration, member, attacker, recipient } = trigger.context
        else {
            return Ok(false);
        };
        return Ok(catalog.schema_version() >= 6
            && subscription.source == crate::events::SourceRoster::Battlefield
            && subscription.cardinality == crate::events::Cardinality::EachMember
            && *subject == AttackSubject::Source && source == attacker
            && matches!(event_kind(state, event),
                Some(EventKind::Combat(CombatEvent::AttackersUnblocked {
                    declaration: committed, attackers,
                })) if *committed == declaration && attackers.contains(&attacker))
            && declared_member(state, declaration, member, attacker, recipient));
    }
    if subscription.timing == crate::events::Timing::Echo {
        return Ok(
            matches!(trigger.context, TriggerContext::ActualStep { event: actual, .. }
            if actual == event && crate::events::turn_occurrences::echo_upkeep_qualified(state, event, trigger.controller, source)),
        );
    }
    if let crate::events::Timing::Block { subject } = subscription.timing {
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
    if let crate::events::Timing::BecomesBlocked { subject } = subscription.timing {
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
    if let crate::events::Timing::BecomesBlockedBy { blocker } = &subscription.timing {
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
    if let crate::events::Timing::BlockPair { attacker } = &subscription.timing {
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
    if let crate::events::Timing::BlockCounterpartPair { counterpart } = &subscription.timing {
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
    if matches!(subscription.timing, crate::events::Timing::TurnedFaceUp { .. }) {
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
        crate::events::Timing::SpellCastOrCopy { .. }
            | crate::events::Timing::Cycled
            | crate::events::Timing::CardCycled { .. }
            | crate::events::Timing::SelfExploited
            | crate::events::Timing::SelfBecameMonstrous
            | crate::events::Timing::SelfExerted { .. }
            | crate::events::Timing::SelfEnlisted { .. }
            | crate::events::Timing::LandPlayed { .. }
            | crate::events::Timing::RoomFullyUnlocked { .. }
            | crate::events::Timing::BecameTarget { .. }
            | crate::events::Timing::CommittedCrime { .. }
    ) {
        return Ok(false);
    }
    if matches!(
        subscription.timing,
        crate::events::Timing::Sacrificed { .. } | crate::events::Timing::LeaveGraveyard { .. }
    ) && catalog.schema_version() < 6
    {
        return Ok(false);
    }
    if let crate::events::Timing::Expend { threshold } = subscription.timing {
        return Ok(catalog.schema_version() >= 6 && host.bound_expend(state, event, trigger, threshold));
    }
    if matches!(subscription.timing, crate::events::Timing::SpellCast { .. }) {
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
            if matches!(subscription.timing, crate::events::Timing::SpellCast {
                increment_paid_mana_exceeds_source_size: true, ..
            }) {
                // validate_trigger_receipt already matched the immutable discovery.
                // Responses may have changed the source size since that event.
                return Ok(trigger.controller == caster
                    && subscription.timing == crate::events::Timing::increment_cast()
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
        crate::events::Timing::Attack { .. }
            | crate::events::Timing::EquippedCombatDamageToPlayer
            | crate::events::Timing::SelfCombatDamage { .. }
            | crate::events::Timing::SelfDamageDealt { .. }
            | crate::events::Timing::DamageDealtToSelf { .. }
            | crate::events::Timing::Life { .. }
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
        if matches!(subscription.timing, crate::events::Timing::Attack { .. })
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
        if subscription.cardinality == crate::events::Cardinality::OneOrMore {
            if catalog.schema_version() < 6
                || !matches!(subscription.timing, crate::events::Timing::Discard {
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
        if let crate::events::Timing::CounterPlaced { threshold: Some(threshold), .. } = subscription.timing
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
        if let crate::events::Timing::CounterRemoved { exile_source: true, owner_only, .. } = subscription.timing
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
                    crate::events::Timing::CounterRemoved {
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
                    matches!(action, crate::events::LibraryActionKind::Surveil { .. }) && first_surveil_at(state, event, *actor),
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
                && matches!(subscription.timing, crate::events::Timing::FirstInvestigation)
                && host.investigations_is_first(state, event, *seat)
                && trigger.discovery.is_some_and(|id| matches!(crate::events::event_at(state, id),
                    Some(Event { cause: Some(parent), kind: EventKind::TriggerDiscovered { occurrence }, .. })
                        if *parent == event && occurrence == trigger)),
        (
            TriggerContext::DayNightChanged { event: context },
            Some(EventKind::DayNightChanged { previous: Some(previous), current }),
        ) if context == event => catalog.schema_version() >= 6 && zone == Zone::Battlefield
            && previous != current && matches!(subscription.timing, crate::events::Timing::DayNightChanged),
        (
            TriggerContext::Draw { event: context },
            Some(EventKind::CardDrawn {
                seat,
                facts: Some(facts),
            }),
        ) if context == event => {
            match subscription.timing {
                crate::events::Timing::AttachedPlayerDraw | crate::events::Timing::AttachedOpponentDraw => {
                    // Discovery captured the matching attachment at occurrence time.
                    catalog.schema_version() >= 6 && zone == Zone::Battlefield
                        && (subscription.timing != crate::events::Timing::AttachedOpponentDraw
                            || *seat != trigger.controller)
                        && trigger.discovery.is_some_and(|id| matches!(crate::events::event_at(state, id),
                            Some(Event { cause: Some(parent), kind: EventKind::TriggerDiscovered { occurrence }, .. })
                                if *parent == event && occurrence == trigger))
                }
                crate::events::Timing::ActivePlayerSecondDraw => catalog.schema_version() >= 6
                    && zone == Zone::Battlefield && facts.ordinal == 2
                    && event_active_player(state, event) == Some(*seat),
                crate::events::Timing::OpponentDrawExceptFirstDrawStep => catalog.schema_version() >= 6
                    && zone == Zone::Battlefield && *seat != trigger.controller
                    && host.is_draw_beyond_first_own_step(state, *seat, event),
                crate::events::Timing::OpponentOffTurnDraw => catalog.schema_version() >= 6
                    && zone == Zone::Battlefield && *seat != trigger.controller
                    && event_active_player(state, event).is_some_and(|active| active != *seat),
                _ => host.matches_draw(subscription, observer(trigger.controller), *seat, *facts),
            }
        }
        _ => false,
    })
}
pub(super) fn cast_arrival_matches(kind: Option<&EventKind>, actor: SeatId, source: ObjectRef) -> bool {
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
    time: crate::events::EventTimeStamp,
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
    if !crate::events::has_event_time(state) || !state.player(actor)?.in_game || targets.is_empty()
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
        time: crate::events::EventTimeStamp::capture(state),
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
    let row = crate::events::event_at(state, placement)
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
        || prepared.time != crate::events::EventTimeStamp::capture(state)
        || entry.object.controller != prepared.actor
        || entry.object.program.ability.as_deref() != Some(prepared.ability.as_str())
        || entry.object.targets != prepared.targets
        || crate::events::events_after(state, placement).iter().any(|event| {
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

pub(super) fn later_target_controller(state: &State, announcement: EventId, object: ObjectRef) -> Option<SeatId> {
    // Use the first independent subsequent control/departure boundary for this
    // incarnation. Elimination can return control without a ControlChanged row.
    for row in crate::events::events_after(state, announcement) {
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

    let journal = crate::events::journal(state);
    let mut placements = BTreeMap::new();
    let mut committed = BTreeMap::new();
    let mut prepared_copies = BTreeSet::new();
    for row in journal {
        match row.kind {
            EventKind::Scheduler(SchedulerEvent::SpellPlaced { stack, actor, source }) => {
                let arrival = row.cause.filter(|&cause| {
                    cast_arrival_matches(event_kind(state, cause), actor, source)
                        && crate::events::event_time(state, cause) == crate::events::event_time(state, row.id)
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
        let action = cause.and_then(|event| crate::events::event_at(state, event));
        let Some(crate::events::Event { id: cast, kind: EventKind::SpellCast {
            seat, source: cast_source, ability, targets, origin, spent, ..
        }, .. }) = action else {
            return Err(EventError::Invalid("prepayment placement lacks its exact cast event"));
        };
        let time = crate::events::event_time(state, placed);
        if (*seat, *controller, *cast_source) != (actor, actor, source)
            || placed >= *cast || *cast >= *final_id || time.is_none()
            || crate::events::event_time(state, *cast) != time || crate::events::event_time(state, *final_id) != time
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
            || crate::events::event_time(state, row.id) != time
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
    subscription: &crate::events::Subscription,
    observer: Observer,
    actor: SeatId,
    active: Option<SeatId>,
) -> bool {
    let crate::events::Timing::CommittedCrime { actor: relation, during_controller_turn } =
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
    if catalog.schema_version() < 6 || crate::events::tail(state) != placement {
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

pub(super) fn bound_crime_subscription(host: &dyn EventOccurrencesHost, 
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    subscription: &crate::events::Subscription,
    source: ObjectRef,
) -> bool {
    if catalog.schema_version() < 6
        || !matches!(subscription.timing, crate::events::Timing::CommittedCrime { .. })
        || !trigger.discovery.is_some_and(|id| {
            id > trigger.cause && crate::events::event_time(state, id) == crate::events::event_time(state, trigger.cause)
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
            crate::events::PaidDepartureKind::Discard,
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
            *equipment_attachment = Some(crate::events::ActivationAttachmentSnapshot {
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
        if crate::events::has_event_time(state) {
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

