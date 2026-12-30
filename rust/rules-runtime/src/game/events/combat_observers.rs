//! Consume committed combat member facts. Never match against a later
//! attachment, a reassigned defender, or changed characteristics at restore.
use super::{
    DamageTarget, EventError, EventId, EventKind, Subscription, Timing, Trigger, TriggerContext,
    TriggerSpec, damage_source_for_object,
    history::event_kind_at,
    occurrences::{enqueue_discoveries, source_programs},
};
use crate::game::artifacts::{AbilityKind, Catalog, TriggerEvent};
use crate::game::combat::{CombatEvent, DeclaredBlockPair};
use crate::game::layers::CharacteristicRead;
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use std::collections::BTreeSet;

fn observes_attacker(pair: &DeclaredBlockPair, source: ObjectRef, controller: SeatId) -> bool {
    pair.equipment.iter().any(|entry| {
        entry.equipment == source && entry.controller == controller && entry.wearer == pair.attacker
    })
}

/// Called once on the event publishing all simultaneous attacker/blocker edges.
/// One equipped attacker blocked by two creatures generates two occurrences.
pub(super) fn publish_blocks(
    state: &mut State,
    catalog: &Catalog,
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
        let read = CharacteristicRead::new(state, catalog);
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
                let Some((definition, programs)) = source_programs(&read, catalog, card)? else {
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
                                card: definition.id.clone(),
                                ability: ability.id.clone(),
                            },
                            TriggerContext::BlockPair { event, pair },
                            damage_source_for_object(state, catalog, source)?,
                        ));
                    }
                }
            }
        }
    }
    enqueue_discoveries(state, event, pending)
}

struct PlayerHit<'a> {
    controller: SeatId,
    recipient: SeatId,
    subtypes: &'a [String],
}

struct CommittedHit<'a> {
    event: EventId,
    source: Option<ObjectRef>,
    controller: SeatId,
    target: DamageTarget,
    dealt: u32,
    creature: bool,
    subtypes: &'a [String],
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
            event: id,
            source: source.object,
            controller: source.controller,
            target: *target,
            dealt: *dealt,
            creature: facts.creature,
            subtypes: &facts.subtypes,
        });
    }
    Ok(result)
}

/// Keep only successfully dealt combat damage to players, after redirection
/// and prevention, from sources that were creatures at the damage boundary.
fn hits(state: &State, event: EventId) -> Result<Vec<PlayerHit<'_>>, EventError> {
    Ok(committed_hits(state, event)?
        .into_iter()
        .filter_map(|row| match (row.target, row.creature) {
            (DamageTarget::Player(recipient), true) => Some(PlayerHit {
                controller: row.controller,
                recipient,
                subtypes: row.subtypes,
            }),
            _ => None,
        })
        .collect())
}

#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) struct SourceCombatHit {
    pub event: EventId,
    pub source: ObjectRef,
    pub controller: SeatId,
    pub target: DamageTarget,
    pub dealt: u32,
}

#[allow(dead_code)]
fn matches_source_hit(
    row: &CommittedHit<'_>,
    source: ObjectRef,
    opponents_only: bool,
    include_object_targets: bool,
) -> bool {
    row.source == Some(source)
        && match row.target {
            DamageTarget::Player(recipient) => !opponents_only || recipient != row.controller,
            DamageTarget::Object(_) => include_object_targets,
        }
}

#[allow(dead_code)]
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
/// targets (for caller-checked planeswalker recipients) or excluding self hits.
#[allow(dead_code)]
pub(super) fn source_hits(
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

/// Total combat damage actually dealt by `source` to `recipient` in one step.
#[allow(dead_code)]
pub(super) fn source_player_hit_amount(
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

fn controller_player_hits(
    rows: &[PlayerHit<'_>],
    controller: SeatId,
    excluded_subtype: Option<&str>,
) -> BTreeSet<SeatId> {
    rows.iter()
        .filter(|row| {
            row.controller == controller
                && excluded_subtype.is_none_or(|excluded| {
                    !row.subtypes
                        .iter()
                        .any(|name| name.eq_ignore_ascii_case(excluded))
                })
        })
        .map(|row| row.recipient)
        .collect()
}

#[cfg(test)]
fn recipients(rows: &[PlayerHit<'_>], controller: SeatId, excluded: &str) -> BTreeSet<SeatId> {
    controller_player_hits(rows, controller, Some(excluded))
}

/// The receipt identifies one damage step. First strike and the ordinary step
/// have separate identities. Group by the actual damaged seat within that step.
pub fn publish_damage(
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
) -> Result<(), EventError> {
    if catalog.schema_version() < 6 {
        return Ok(());
    }
    let mut pending = Vec::new();
    {
        let rows = hits(state, event)?;
        if rows.is_empty() {
            return Ok(());
        }
        let read = CharacteristicRead::new(state, catalog);
        for card in state.battlefield() {
            let controller = card.controller;
            if card.phased_out || card.face_down || !state.player(controller)?.in_game {
                continue;
            }
            let Some((definition, programs)) = source_programs(&read, catalog, card)? else {
                continue;
            };
            for ability in programs {
                let AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(sub),
                } = &ability.kind
                else {
                    continue;
                };
                let Timing::ControlledCombatDamageToPlayer { excluded_subtype } = &sub.timing
                else {
                    continue;
                };
                let source = card.reference();
                let mut damage = None;
                for recipient in
                    controller_player_hits(&rows, controller, excluded_subtype.as_deref())
                {
                    let source_damage = match damage {
                        Some(cached) => cached,
                        None => {
                            let computed = damage_source_for_object(state, catalog, source)?;
                            damage = Some(computed);
                            computed
                        }
                    };
                    pending.push((
                        TriggerSpec {
                            source: Some(source),
                            controller,
                            card: definition.id.clone(),
                            ability: ability.id.clone(),
                        },
                        TriggerContext::CombatHits { event, recipient },
                        source_damage,
                    ));
                }
            }
        }
    }
    enqueue_discoveries(state, event, pending)
}

pub(super) fn matches_receipt(
    state: &State,
    trigger: &Trigger,
    subscription: &Subscription,
    source: ObjectRef,
) -> Result<bool, EventError> {
    match (&subscription.timing, trigger.context) {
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
        (
            Timing::ControlledCombatDamageToPlayer { excluded_subtype },
            TriggerContext::CombatHits { event, recipient },
        ) if event == trigger.cause => {
            Ok(
                controller_player_hits(&hits(state, event)?, trigger.controller, excluded_subtype.as_deref())
                    .contains(&recipient),
            )
        }
        _ => Ok(false),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn qualifying_damage_is_per_controller_per_recipient_not_per_creature() {
        let (a, b, c) = (SeatId(0), SeatId(1), SeatId(2));
        let excluded = ["Warrior".into(), "Human".into()];
        let included = ["Elf".into()];
        let hit = |controller, recipient| PlayerHit {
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
                controller: b,
                recipient: a,
                subtypes: &excluded,
            },
        ];
        assert_eq!(recipients(&rows, a, "human"), BTreeSet::from([b, c]));
        assert_eq!(recipients(&rows, b, "human"), BTreeSet::from([c]));
        assert!(recipients(&rows, c, "human").is_empty());
        assert_eq!(
            controller_player_hits(&rows, b, None),
            BTreeSet::from([a, c]),
        );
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
                event: EventId(1),
                source: Some(source),
                controller: a,
                target: DamageTarget::Player(a),
                dealt: 2,
                creature: true,
                subtypes: &empty,
            },
            CommittedHit {
                event: EventId(2),
                source: Some(source),
                controller: a,
                target: DamageTarget::Player(b),
                dealt: 4,
                creature: true,
                subtypes: &empty,
            },
            CommittedHit {
                event: EventId(3),
                source: Some(source),
                controller: a,
                target: DamageTarget::Object(walker),
                dealt: 3,
                creature: true,
                subtypes: &empty,
            },
            CommittedHit {
                event: EventId(4),
                source: Some(other),
                controller: a,
                target: DamageTarget::Player(b),
                dealt: 5,
                creature: true,
                subtypes: &empty,
            },
        ];

        let opponents_only = filter_source_hits(&rows, source, true, false);
        assert_eq!(opponents_only.len(), 1);
        assert_eq!(opponents_only[0].event, EventId(2));
        assert_eq!(opponents_only[0].dealt, 4);

        let players_and_objects = filter_source_hits(&rows, source, false, true);
        assert_eq!(players_and_objects.len(), 3);
        assert_eq!(players_and_objects[2].target, DamageTarget::Object(walker));
    }
}
