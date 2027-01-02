//! Consume committed combat member facts. Never match against a later
//! attachment, a reassigned defender, or changed characteristics at restore.
#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use super::{
    DamageTarget, EventError, EventId, EventKind, Subscription, Timing, Trigger, TriggerContext,
    TriggerSpec,
    history::event_kind_at,
};
use crate::game::artifacts::{AbilityKind, Catalog, TriggerEvent};
use crate::game::combat::{AttackRecipient, CombatEvent, DeclaredAttack, DeclaredBlockPair};
use crate::game::layers::CharacteristicRead;
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::host::EventsDomainsHost;
use std::collections::BTreeSet;

fn observes_attacker(pair: &DeclaredBlockPair, source: ObjectRef, controller: SeatId) -> bool {
    pair.equipment.iter().any(|entry| {
        entry.equipment == source && entry.controller == controller && entry.wearer == pair.attacker
    })
}

/// Called once on the event publishing all simultaneous attacker/blocker edges.
/// One equipped attacker blocked by two creatures generates two occurrences.
pub fn publish_blocks(
    state: &mut State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    event: EventId,
) -> Result<(), EventError> {
    if catalog.schema_version() < 6 {
        return Ok(());
    }
    let mut pending = Vec::new();
    {
        let Some(EventKind::Combat(CombatEvent::BlockingPairs { pairs, .. })) =
            event_kind_at(state, event)
        else {
            return Err(EventError::Invalid(
                "block observers need an actual block-pair event",
            ));
        };
        let _read = CharacteristicRead::new(state, catalog, host);
        for (index, row) in pairs.iter().enumerate() {
            let pair =
                u32::try_from(index).map_err(|_| EventError::Invalid("too many blocking pairs"))?;
            for attachment in row
                .equipment
                .iter()
                .filter(|link| link.wearer == row.attacker)
            {
                let source = attachment.equipment;
                let controller = attachment.controller;
                let card = state.object(source)?;
                if card.controller != controller || card.zone != Zone::Battlefield {
                    return Err(EventError::Invalid(
                        "equipment changed before block publication",
                    ));
                }
                if card.phased_out || card.face_down || !state.player(controller)?.in_game {
                    continue;
                }
                let Some((definition_id, programs)) = host.source_programs(state, catalog, card)? else {
                    continue;
                };
                for ability in programs {
                    if matches!(&ability.kind,
                        AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }
                            if matches!(sub.timing, Timing::EquippedBlockedByCreature))
                    {
                        pending.push((
                            TriggerSpec {
                                source: Some(source),
                                controller,
                                card: definition_id.clone(),
                                ability: ability.id.clone(),
                            },
                            TriggerContext::BlockPair { event, pair },
                            Some(host.damage_source_for_object(state, catalog, source)?),
                        ));
                    }
                }
            }
        }
    }
    host.enqueue_discoveries(state, event, pending)
}

/// The batch trigger watches qualifying creatures, with one occurrence per
/// actual player recipient in a committed combat damage step.
pub fn is_trample_damage_cohort(event: &TriggerEvent) -> bool {
    use crate::game::artifacts::damage_filter::{DamageDealtFilter, DamageRecipientFilter, DamageSourceRelation};
    use crate::game::artifacts::{CardType, Keyword, ObjectPredicate};

    matches!(event, TriggerEvent::DamageDealtFiltered {
        filter, batch: true, limit: None, intervening: None,
    } if *filter == (DamageDealtFilter {
        combat_only: Some(true),
        recipient: DamageRecipientFilter::Player,
        source_relation: DamageSourceRelation::ControlledBySourceController,
        source_predicate: Some(ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            keywords_all: vec![Keyword::Trample],
            ..ObjectPredicate::default()
        }),
        ..DamageDealtFilter::default()
    }))
}

struct PlayerHit<'a> {
    goaded: bool,
    controller: SeatId,
    recipient: SeatId,
    subtypes: &'a [String],
}

struct CommittedHit<'a> {
    goaded: bool,
    event: EventId,
    source: Option<ObjectRef>,
    controller: SeatId,
    target: DamageTarget,
    affected: Option<SeatId>,
    dealt: u32,
    creature: bool,
    trample: bool,
    subtypes: &'a [String],
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CommittedDamageFacts {
    pub event: EventId,
    pub source: Option<ObjectRef>,
    pub controller: SeatId,
    pub target: DamageTarget,
    pub affected: Option<SeatId>,
    pub dealt: u32,
    pub combat: bool,
}

/// Read authoritative committed damage facts from one journal event.
/// Returns `None` if `event` is absent, not a damage event, or dealt 0 damage (CR 120.8).
pub fn damage_event_facts(
    state: &State,
    event: EventId,
) -> Option<CommittedDamageFacts> {
    let EventKind::Damage {
        source,
        target,
        dealt,
        combat,
        affected,
        ..
    } = event_kind_at(state, event)?
    else {
        return None;
    };
    (*dealt > 0).then_some(CommittedDamageFacts {
        event,
        source: source.object,
        controller: source.controller,
        target: *target,
        affected: *affected,
        dealt: *dealt,
        combat: *combat,
    })
}

/// Keep all successfully dealt combat damage events after redirection and
/// prevention, preserving source identity, recipient kind, and dealt amount.
fn committed_hits(state: &State, event: EventId) -> Result<Vec<CommittedHit<'_>>, EventError> {
    let Some(EventKind::Combat(CombatEvent::DamageCommitted { damage, .. })) =
        event_kind_at(state, event)
    else {
        return Err(EventError::Invalid("combat observer lost its damage step"));
    };
    let mut result = Vec::new();
    for &id in damage {
        let Some(EventKind::Damage {
            source,
            target,
            dealt,
            combat: true,
            combat_source,
            affected,
            ..
        }) = event_kind_at(state, id)
        else {
            return Err(EventError::Invalid(
                "damage step member is not combat damage",
            ));
        };
        if id >= event || *dealt == 0 {
            return Err(EventError::Invalid("invalid committed damage step member"));
        }
        let Some(facts) = combat_source else {
            return Err(EventError::Invalid("missing combat source observation"));
        };
        result.push(CommittedHit {
            goaded: facts.goaded,
            event: id,
            source: source.object,
            controller: source.controller,
            target: *target,
            affected: *affected,
            dealt: *dealt,
            creature: facts.creature,
            trample: facts.trample,
            subtypes: &facts.subtypes,
        });
    }
    Ok(result)
}

fn trample_player_hits<'a>(
    rows: &'a [CommittedHit<'_>],
    controller: SeatId,
) -> impl Iterator<Item = (SeatId, u32)> + 'a {
    rows.iter().filter_map(move |row| match row.target {
        DamageTarget::Player(recipient) if row.creature && row.trample && row.controller == controller =>
            Some((recipient, row.dealt)),
        _ => None,
    })
}

pub fn controlled_trample_damage_total(
    state: &State,
    event: EventId,
    controller: SeatId,
    recipient: SeatId,
) -> Result<u32, EventError> {
    let rows = committed_hits(state, event)?;
    trample_player_hits(&rows, controller).filter_map(|(seat, amount)|
        (seat == recipient).then_some(amount))
        .try_fold(0u32, |total, amount| total.checked_add(amount)
            .ok_or(EventError::Invalid("committed trample damage exceeds supported amount")))
}

/// Keep only successfully dealt combat damage to players, after redirection
/// and prevention, from sources that were creatures at the damage boundary.
fn hits(state: &State, event: EventId) -> Result<Vec<PlayerHit<'_>>, EventError> {
    Ok(committed_hits(state, event)?
        .into_iter()
        .filter_map(|row| match (row.target, row.creature) {
            (DamageTarget::Player(recipient), true) => Some(PlayerHit {
                goaded: row.goaded,
                controller: row.controller,
                recipient,
                subtypes: row.subtypes,
            }),
            _ => None,
        })
        .collect())
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct SourceCombatHit {
    pub event: EventId,
    pub source: ObjectRef,
    pub controller: SeatId,
    pub target: DamageTarget,
    pub dealt: u32,
}

fn matches_source_hit(
    row: &CommittedHit<'_>,
    source: ObjectRef,
    opponents_only: bool,
    include_object_targets: bool,
) -> bool {
    row.source == Some(source)
        && match row.target {
            DamageTarget::Player(recipient) => !opponents_only || recipient != row.controller,
            DamageTarget::Object(_) => {
                include_object_targets
                    && (!opponents_only || row.affected.is_some_and(|seat| seat != row.controller))
            }
        }
}

fn filter_source_hits(
    rows: &[CommittedHit<'_>],
    source: ObjectRef,
    opponents_only: bool,
    include_object_targets: bool,
) -> Vec<SourceCombatHit> {
    rows.iter()
        .filter(|row| matches_source_hit(row, source, opponents_only, include_object_targets))
        .map(|row| SourceCombatHit {
            event: row.event,
            source,
            controller: row.controller,
            target: row.target,
            dealt: row.dealt,
        })
        .collect()
}

/// Scope committed combat hits to one source object, optionally keeping object
/// targets (for caller-checked planeswalker/battle recipients) and enforcing
/// `opponents_only` against both player seats and permanent controllers.
pub fn source_hits(
    state: &State,
    event: EventId,
    source: ObjectRef,
    opponents_only: bool,
    include_object_targets: bool,
) -> Result<Vec<SourceCombatHit>, EventError> {
    let rows = committed_hits(state, event)?;
    Ok(filter_source_hits(
        &rows,
        source,
        opponents_only,
        include_object_targets,
    ))
}

/// Received combat amount and the player who attacked in that committed combat.
pub fn received_combat_damage(
    state:&State,event:EventId,source:ObjectRef,
)->Result<(SeatId,u32),EventError>{
    use crate::game::scheduler::SchedulerEvent;
    let row=super::event_at(state,event).ok_or(EventError::Invalid("received combat lacks its damage step"))?;
    let EventKind::Combat(CombatEvent::DamageCommitted{turn,..})=&row.kind else {
        return Err(EventError::Invalid("received combat requires the terminal damage event"));
    };
    let attacker=row.cause.and_then(|cause|event_kind_at(state,cause)).and_then(|kind| match kind {
        EventKind::Combat(CombatEvent::AttackersDeclared {player,..})=>Some(*player),
        _=>None,
    }).or_else(|| super::event_time(state,event).and_then(|stamp|{
        (stamp.turn_sequence==*turn).then_some(stamp.active_player).flatten()
    })).or_else(||super::journal(state).iter().rev().find_map(|prior|match prior.kind {
        EventKind::Scheduler(SchedulerEvent::TurnBegan{active,number}) if prior.id<event && number==*turn=>Some(active),
        _=>None,
    })).ok_or(EventError::Invalid("received combat lacks its attacking player"))?;
    state.player(attacker)?;
    Ok((attacker,damage_dealt_to_target_in_step(state,event,DamageTarget::Object(source))?))
}

/// Positive combat damage to one player by creatures controlled by the trigger controller.
pub fn controlled_player_hit(state:&State,event:EventId,controller:SeatId,recipient:SeatId)->Result<bool,EventError>{
    Ok(hits(state,event)?.iter().any(|hit|hit.controller==controller&&hit.recipient==recipient))
}

/// Total combat damage actually dealt by `source` to `recipient` in one step.
pub fn source_player_hit_amount(
    state: &State,
    event: EventId,
    source: ObjectRef,
    recipient: SeatId,
) -> Result<u32, EventError> {
    let mut total = 0_u32;
    for row in committed_hits(state, event)? {
        if matches_source_hit(&row, source, false, false)
            && row.target == DamageTarget::Player(recipient)
        {
            total = total
                .checked_add(row.dealt)
                .ok_or(EventError::Invalid("combat damage total overflow"))?;
        }
    }
    Ok(total)
}

/// Total combat damage actually dealt by `source` in one damage step.
pub fn total_source_damage_in_step(
    state: &State,
    event: EventId,
    source: ObjectRef,
    opponents_only: bool,
) -> Result<u32, EventError> {
    let mut total = 0_u32;
    for row in committed_hits(state, event)? {
        if matches_source_hit(&row, source, opponents_only, true) {
            total = total
                .checked_add(row.dealt)
                .ok_or(EventError::Invalid("combat damage total overflow"))?;
        }
    }
    Ok(total)
}

/// Total combat damage actually dealt to `target` in one damage step.
pub fn damage_dealt_to_target_in_step(
    state: &State,
    event: EventId,
    target: DamageTarget,
) -> Result<u32, EventError> {
    let mut total = 0_u32;
    for row in committed_hits(state, event)? {
        if row.target == target {
            total = total
                .checked_add(row.dealt)
                .ok_or(EventError::Invalid("combat damage total overflow"))?;
        }
    }
    Ok(total)
}

fn attack_declaration_members(
    state: &State,
    declaration: EventId,
) -> Result<(SeatId, &[DeclaredAttack]), EventError> {
    let Some(EventKind::Combat(CombatEvent::AttackersDeclared {
        player,
        declaration: Some(decl),
        ..
    })) = event_kind_at(state, declaration)
    else {
        return Err(EventError::Invalid(
            "attack observer requires an admitted AttackersDeclared event",
        ));
    };
    Ok((*player, &decl.members))
}

/// Number of creatures declared in `declaration`.
pub fn declared_attack_count(
    state: &State,
    declaration: EventId,
) -> Result<usize, EventError> {
    Ok(attack_declaration_members(state, declaration)?.1.len())
}

/// Creatures declared by `seat` in `declaration`.
pub fn declared_attackers_for_seat(
    state: &State,
    declaration: EventId,
    seat: SeatId,
) -> Result<Vec<ObjectRef>, EventError> {
    let (_, members) = attack_declaration_members(state, declaration)?;
    Ok(members
        .iter()
        .filter(|member| member.facts.controller == seat)
        .map(|member| member.facts.reference)
        .collect())
}

/// CR 702.83a (Exalted): whether `attacker` was the sole creature declared.
pub fn is_solo_attack(
    state: &State,
    declaration: EventId,
    attacker: ObjectRef,
) -> Result<bool, EventError> {
    let (_, members) = attack_declaration_members(state, declaration)?;
    Ok(members.len() == 1 && members[0].facts.reference == attacker)
}

/// Other creatures declared alongside `attacker` (Battle Cry, Battalion, Training).
pub fn other_declared_attackers(
    state: &State,
    declaration: EventId,
    attacker: ObjectRef,
) -> Result<Vec<ObjectRef>, EventError> {
    let (_, members) = attack_declaration_members(state, declaration)?;
    if !members
        .iter()
        .any(|member| member.facts.reference == attacker)
    {
        return Err(EventError::Invalid(
            "attacker is absent from the committed declaration",
        ));
    }
    Ok(members
        .iter()
        .filter(|member| member.facts.reference != attacker)
        .map(|member| member.facts.reference)
        .collect())
}

/// CR 702.121a (Melee): distinct players directly attacked in `declaration`.
pub fn distinct_defending_players_attacked(
    state: &State,
    declaration: EventId,
) -> Result<usize, EventError> {
    let (_, members) = attack_declaration_members(state, declaration)?;
    let players: BTreeSet<SeatId> = members
        .iter()
        .filter_map(|member| match member.recipient {
            AttackRecipient::Player(seat) => Some(seat),
            AttackRecipient::Object(_) => None,
        })
        .collect();
    Ok(players.len())
}

/// CR 702.116a (Myriad): living opponents other than the defending player.
pub fn other_defending_players(
    state: &State,
    declaration: EventId,
    excluded_defender: SeatId,
) -> Result<Vec<SeatId>, EventError> {
    let (active, _) = attack_declaration_members(state, declaration)?;
    Ok(state
        .live_seats()
        .filter(|&seat| seat != active && seat != excluded_defender)
        .collect())
}

/// CR 702.105a (Dethrone): whether `member` directly attacks a living player
/// who has the most life or is tied for the most life among living players.
pub fn defending_player_has_most_life(
    state: &State,
    declaration: EventId,
    member: u32,
) -> Result<bool, EventError> {
    let (_, members) = attack_declaration_members(state, declaration)?;
    let row = members
        .get(member as usize)
        .ok_or(EventError::Invalid("attack member index out of bounds"))?;
    let AttackRecipient::Player(defender) = row.recipient else {
        return Ok(false);
    };
    let defender_player = state.player(defender)?;
    if !defender_player.in_game {
        return Ok(false);
    }
    let mut max_life = i32::MIN;
    for seat in state.live_seats() {
        let life = state.player(seat)?.life;
        if life > max_life {
            max_life = life;
        }
    }
    Ok(defender_player.life == max_life)
}

/// CR 702.149a (Training): whether `attacker` was declared alongside another
/// creature with strictly greater power in `declaration`.
pub fn has_stronger_co_attacker(
    state: &State,
    declaration: EventId,
    attacker: ObjectRef,
) -> Result<bool, EventError> {
    let (_, members) = attack_declaration_members(state, declaration)?;
    let self_member = members
        .iter()
        .find(|member| member.facts.reference == attacker)
        .ok_or(EventError::Invalid(
            "attacker is absent from the committed declaration",
        ))?;
    let Some(self_power) = self_member.facts.power else {
        return Ok(false);
    };
    Ok(members.iter().any(|member| {
        member.facts.reference != attacker
            && member
                .facts
                .power
                .is_some_and(|other_power| other_power > self_power)
    }))
}

fn goaded_opponent_hits(rows: &[PlayerHit<'_>], controller: SeatId) -> BTreeSet<SeatId> {
    rows.iter()
        .filter(|row| row.goaded && row.recipient != controller)
        .map(|row| row.recipient)
        .collect()
}

fn controller_player_hits(
    rows: &[PlayerHit<'_>],
    controller: SeatId,
    excluded_subtype: Option<&str>,
    required_subtype: Option<&str>,
) -> BTreeSet<SeatId> {
    rows.iter()
        .filter(|row| {
            row.controller == controller
                && excluded_subtype.is_none_or(|excluded| {
                    !row.subtypes
                        .iter()
                        .any(|name| name.eq_ignore_ascii_case(excluded))
                })
                && required_subtype.is_none_or(|required| {
                    row.subtypes
                        .iter()
                        .any(|name| name.eq_ignore_ascii_case(required))
                })
        })
        .map(|row| row.recipient)
        .collect()
}

#[cfg(test)]
fn recipients(rows: &[PlayerHit<'_>], controller: SeatId, excluded: &str) -> BTreeSet<SeatId> {
    controller_player_hits(rows, controller, Some(excluded), None)
}

/// The receipt identifies one damage step. First strike and the ordinary step
/// have separate identities. Group by the actual damaged seat within that step.
pub fn publish_damage(
    state: &mut State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    event: EventId,
) -> Result<(), EventError> {
    if catalog.schema_version() < 6 {
        return Ok(());
    }
    super::initiative::publish_combat(state, catalog, host, event)?;
    let mut pending = Vec::new();
    {
        let rows = hits(state, event)?;
        let mut committed = None;
        let _read = CharacteristicRead::new(state, catalog, host);
        for card in state.battlefield() {
            let controller = card.controller;
            if card.phased_out || card.face_down || !state.player(controller)?.in_game {
                continue;
            }
            let Some((definition_id, programs)) = host.source_programs(state, catalog, card)? else {
                continue;
            };
            for ability in programs {
                let AbilityKind::Triggered {
                    event: trigger_event,
                } = &ability.kind
                else {
                    continue;
                };
                let mut received = None;
                if is_trample_damage_cohort(trigger_event) {
                    if committed.is_none() {
                        committed = Some(committed_hits(state, event)?);
                    }
                    received = Some(trample_player_hits(committed.as_deref().unwrap_or_default(), controller)
                        .map(|(recipient, _)| recipient).collect());
                }
                if trigger_event.subscriptions().iter().any(|sub|
                    matches!(sub.timing,Timing::SourceReceivesCombatDamage))
                {
                    let (attacker,amount)=received_combat_damage(state,event,card.reference())?;
                    if amount>0 { received=Some(BTreeSet::from([attacker])); }
                }
                let Some(recipients) = received.or_else(||trigger_event.subscriptions().iter().find_map(|sub| {
                    match &sub.timing {
                        Timing::ControlledCombatDamageToPlayer { excluded_subtype, required_subtype } => {
                            Some(controller_player_hits(
                                &rows, controller, excluded_subtype.as_deref(), required_subtype.as_deref(),
                            ))
                        }
                        Timing::GoadedCombatDamageToOpponent => Some(goaded_opponent_hits(&rows, controller)),
                        _ => None,
                    }
                })) else {
                    continue;
                };
                let source = card.reference();
                let mut damage = None;
                for recipient in recipients {
                    let source_damage = match damage {
                        Some(cached) => cached,
                        None => {
                            let computed = host.damage_source_for_object(state, catalog, source)?;
                            damage = Some(computed);
                            computed
                        }
                    };
                    pending.push((
                        TriggerSpec {
                            source: Some(source),
                            controller,
                            card: definition_id.clone(),
                            ability: ability.id.clone(),
                        },
                        TriggerContext::CombatHits { event, recipient },
                        Some(source_damage),
                    ));
                }
            }
        }
    }
    host.enqueue_discoveries(state, event, pending)
}

pub fn matches_receipt(
    state: &State,
    trigger: &Trigger,
    subscription: &Subscription,
    source: ObjectRef,
) -> Result<bool, EventError> {
    match (&subscription.timing, trigger.context) {
        (Timing::SourceReceivesCombatDamage,TriggerContext::CombatHits {event,recipient})
            if event==trigger.cause =>
        {
            let (attacker,amount)=received_combat_damage(state,event,source)?;
            Ok(attacker==recipient && amount>0)
        }
        (Timing::EquippedBlockedByCreature, TriggerContext::BlockPair { event, pair })
            if event == trigger.cause =>
        {
            let Some(EventKind::Combat(CombatEvent::BlockingPairs { pairs, .. })) =
                event_kind_at(state, event)
            else {
                return Ok(false);
            };
            Ok(pairs
                .get(pair as usize)
                .is_some_and(|row| observes_attacker(row, source, trigger.controller)))
        }
        (Timing::GoadedCombatDamageToOpponent, TriggerContext::CombatHits { event, recipient })
            if event == trigger.cause =>
        {
            Ok(goaded_opponent_hits(&hits(state, event)?, trigger.controller).contains(&recipient))
        }
        (
            Timing::ControlledCombatDamageToPlayer {
                excluded_subtype,
                required_subtype,
            },
            TriggerContext::CombatHits { event, recipient },
        ) if event == trigger.cause => Ok(controller_player_hits(
            &hits(state, event)?,
            trigger.controller,
            excluded_subtype.as_deref(),
            required_subtype.as_deref(),
        )
        .contains(&recipient)),
        _ => Ok(false),
    }
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;

    #[test]
    fn goaded_hits_group_by_damaged_opponent_across_source_controllers() {
        let (a, b, c) = (SeatId(0), SeatId(1), SeatId(2));
        let hit = |controller, recipient, goaded| PlayerHit {
            controller, recipient, goaded, subtypes: &[],
        };
        let rows = [hit(c, b, true), hit(a, b, true), hit(b, a, true), hit(a, c, false)];
        assert_eq!(goaded_opponent_hits(&rows, a), BTreeSet::from([b]));
        assert_eq!(goaded_opponent_hits(&rows, c), BTreeSet::from([a, b]));
        assert!(goaded_opponent_hits(&rows[3..], a).is_empty());
    }

    #[test]
    fn qualifying_damage_is_per_controller_per_recipient_not_per_creature() {
        let (a, b, c) = (SeatId(0), SeatId(1), SeatId(2));
        let excluded = ["Warrior".into(), "Human".into()];
        let included = ["Elf".into()];
        let hit = |controller, recipient| PlayerHit {
            goaded: false,
            controller,
            recipient,
            subtypes: &included,
        };
        let rows = [
            hit(a, b),
            hit(a, b),
            hit(a, c),
            hit(b, c),
            PlayerHit {
                goaded: false,
                controller: b,
                recipient: a,
                subtypes: &excluded,
            },
        ];
        assert_eq!(recipients(&rows, a, "human"), BTreeSet::from([b, c]));
        assert_eq!(recipients(&rows, b, "human"), BTreeSet::from([c]));
        assert!(recipients(&rows, c, "human").is_empty());
        assert_eq!(
            controller_player_hits(&rows, b, None, None),
            BTreeSet::from([a, c]),
        );
        assert_eq!(
            controller_player_hits(&rows, b, None, Some("human")),
            BTreeSet::from([a]),
        );
        assert_eq!(
            controller_player_hits(&rows, a, None, Some("elf")),
            BTreeSet::from([b, c]),
        );
        assert!(controller_player_hits(&rows, a, None, Some("assassin")).is_empty());
    }

    #[test]
    fn source_hits_scope_opponent_and_object_targets() {
        let (a, b) = (SeatId(0), SeatId(1));
        let source = ObjectRef {
            id: crate::game::state::ObjectId(1),
            incarnation: 0,
        };
        let other = ObjectRef {
            id: crate::game::state::ObjectId(2),
            incarnation: 0,
        };
        let walker = ObjectRef {
            id: crate::game::state::ObjectId(3),
            incarnation: 0,
        };
        let empty: [String; 0] = [];
        let rows = [
            CommittedHit {
                goaded: false,
                event: EventId(1),
                trample: false,
                source: Some(source),
                controller: a,
                target: DamageTarget::Player(a),
                affected: Some(a),
                dealt: 2,
                creature: true,
                subtypes: &empty,
            },
            CommittedHit {
                goaded: false,
                event: EventId(2),
                trample: true,
                source: Some(source),
                controller: a,
                target: DamageTarget::Player(b),
                affected: Some(b),
                dealt: 4,
                creature: true,
                subtypes: &empty,
            },
            CommittedHit {
                goaded: false,
                event: EventId(3),
                trample: true,
                source: Some(source),
                controller: a,
                target: DamageTarget::Object(walker),
                affected: Some(b),
                dealt: 3,
                creature: true,
                subtypes: &empty,
            },
            CommittedHit {
                goaded: false,
                event: EventId(4),
                trample: false,
                source: Some(other),
                controller: a,
                target: DamageTarget::Player(b),
                affected: Some(b),
                dealt: 5,
                creature: true,
                subtypes: &empty,
            },
            CommittedHit {
                goaded: false,
                event: EventId(5),
                trample: false,
                source: Some(source),
                controller: a,
                target: DamageTarget::Object(walker),
                affected: Some(a),
                dealt: 1,
                creature: true,
                subtypes: &empty,
            },
        ];

        assert_eq!(trample_player_hits(&rows, a).collect::<Vec<_>>(), vec![(b, 4)]);
        assert_eq!(trample_player_hits(&rows, b).count(), 0);

        let opponents_only = filter_source_hits(&rows, source, true, false);
        assert_eq!(opponents_only.len(), 1);
        assert_eq!(opponents_only[0].event, EventId(2));
        assert_eq!(opponents_only[0].dealt, 4);

        let opponents_with_objects = filter_source_hits(&rows, source, true, true);
        assert_eq!(opponents_with_objects.len(), 2);
        assert_eq!(opponents_with_objects[0].event, EventId(2));
        assert_eq!(opponents_with_objects[1].event, EventId(3));

        let players_and_objects = filter_source_hits(&rows, source, false, true);
        assert_eq!(players_and_objects.len(), 4);
        assert_eq!(players_and_objects[2].target, DamageTarget::Object(walker));
    }
}
