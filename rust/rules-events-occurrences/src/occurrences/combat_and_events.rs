use super::*;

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
                        crate::events::Timing::Attack { subject: AttackSubject::DirectPlayerAttack { has_counter: true, .. } })))))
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
                            crate::events::Timing::Attack { subject: AttackSubject::SourceOrAttachedCreature | AttackSubject::SealedAttachedCreature }))))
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
                    let crate::events::Timing::Attack {
                        subject: subject @ AttackSubject::QualifiedDeclaration { .. },
                    } = &subscription.timing else {
                        return Ok(None);
                    };
                    if subscription.source != crate::events::SourceRoster::Command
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
    if crate::events::has_event_time(state) {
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
pub(super) fn publish_block_subject_observers(host: &dyn EventOccurrencesHost, 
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
                            crate::events::Timing::Block {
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
                                    crate::events::Timing::Block { .. }
                                        | crate::events::Timing::BlockPair { .. }
                                        | crate::events::Timing::BlockCounterpartPair { .. }
                                        | crate::events::Timing::BecomesBlocked { .. }
                                        | crate::events::Timing::BecomesBlockedBy { .. }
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
                                crate::events::Timing::Block { subject } => {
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
                                crate::events::Timing::BecomesBlocked { subject } => {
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
                                crate::events::Timing::BecomesBlockedBy { blocker } => {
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
                                crate::events::Timing::BlockPair { attacker } => {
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
                                crate::events::Timing::BlockCounterpartPair { counterpart } => {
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

pub(super) fn current_or_departed_facts(host: &dyn EventOccurrencesHost, 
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

pub(super) fn damage_target_types(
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
            Ok((subscription.timing == crate::events::Timing::DungeonCompleted
                && subscription.source.zone() == observer.zone
                && owner == observer.controller).then_some(TriggerContext::None))
        },
    )
}

pub(super) fn discover_cipher(host: &dyn EventOccurrencesHost, state: &mut State, catalog: &Catalog, damage: EventId) -> Result<(), EventError> {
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
    scope: crate::events::LifeGainScope,
) -> bool {
    use crate::events::LifeGainScope;
    let Some(EventKind::LifeGained { seat, amount, .. }) = event_kind(state, event) else {
        return false;
    };
    if *amount == 0 {
        return false;
    }
    if scope == LifeGainScope::Opponent {
        return *seat != controller;
    }
    let Some(time) = crate::events::event_time(state, event) else { return false };
    if *seat != controller || time.turn_sequence == 0
        || (scope == LifeGainScope::FirstOnControllerTurn && time.active_player != Some(controller))
    {
        return false;
    }
    !crate::events::journal(state).iter().rev().filter(|row| row.id < event)
        .take_while(|row| crate::events::event_time(state, row.id)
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
                let crate::events::Timing::LifeGain { scope } = subscription.timing else {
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

pub(super) fn optional_result_counter_receipt(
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
        (crate::events::SubjectRelation::Source, ControllerRelation::Any) => source == subject,
        (crate::events::SubjectRelation::Any, ControllerRelation::Any) => was_creature == Some(true),
        (crate::events::SubjectRelation::Any, ControllerRelation::ContextController) =>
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
    for later in crate::events::events_after(state, event).iter().rev() {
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
            if sub.source != crate::events::SourceRoster::Exile || !matches!(sub.timing,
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

pub(super) fn counter_removing_player(state: &State, event: EventId) -> Option<SeatId> {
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
    let already_emitted = crate::events::journal(state).iter().any(|row| {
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

pub(super) fn is_grouped_life_attack(sub: &crate::events::Subscription) -> bool {
    matches!(sub.timing, crate::events::Timing::Attack {
        subject: AttackSubject::PlayerAttacked { defender: PlayerAttackedDefender::OpponentWithMoreLife, .. }
    })
}

pub(super) fn opponent_has_more_life(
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
        if matches!(sub.timing, crate::events::Timing::Attack {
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

pub(super) fn declared_member(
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
    let receipt = crate::events::departure(state, object)?;
    if receipt.event != departure || receipt.before.controller != payer
        || !matches!(&receipt.cause, crate::events::DepartureCause::PaidCost {
            payer: actor, ability: paid_ability, cost_slot: crate::game::artifacts::cost::CostSlotId(0),
            operation: crate::events::PaidDepartureKind::Sacrifice,
        } if *actor == payer && paid_ability == ability)
    {
        return None;
    }
    receipt.effective().filter(|facts| facts.reference == object && facts.has_type(CardType::Creature))
}

