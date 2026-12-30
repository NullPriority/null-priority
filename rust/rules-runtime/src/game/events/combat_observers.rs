//! Consume committed combat member facts. Never match against a later
//! attachment, a reassigned defender, or changed characteristics at restore.
use super::{
    DamageTarget, EventError, EventId, EventKind, Subscription, Timing, Trigger, TriggerContext,
    TriggerSpec, damage_source_for_object, event_at,
    occurrences::{enqueue_discovery, source_programs},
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
            event_at(state, event).map(|e| &e.kind)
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
    state.events.triggers.reserve_ids(pending.len())?;
    for (spec, context, damage) in pending {
        enqueue_discovery(state, event, spec, context, damage)?;
    }
    Ok(())
}

struct PlayerHit<'a> {
    controller: SeatId,
    recipient: SeatId,
    subtypes: &'a [String],
}

/// Keep only successfully dealt combat damage to players, after redirection
/// and prevention, from sources that were creatures at the damage boundary.
fn hits(state: &State, event: EventId) -> Result<Vec<PlayerHit<'_>>, EventError> {
    let Some(EventKind::Combat(CombatEvent::DamageCommitted { damage, .. })) =
        event_at(state, event).map(|e| &e.kind)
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
        }) = event_at(state, id).map(|e| &e.kind)
        else {
            return Err(EventError::Invalid(
                "damage step member is not combat damage",
            ));
        };
        if id >= event || *dealt == 0 {
            return Err(EventError::Invalid("invalid committed damage step member"));
        }
        let DamageTarget::Player(recipient) = *target else {
            continue;
        };
        let Some(facts) = combat_source else {
            return Err(EventError::Invalid("missing combat source observation"));
        };
        if facts.creature {
            result.push(PlayerHit {
                controller: source.controller,
                recipient,
                subtypes: &facts.subtypes,
            });
        }
    }
    Ok(result)
}

fn recipients(rows: &[PlayerHit<'_>], controller: SeatId, excluded: &str) -> BTreeSet<SeatId> {
    rows.iter()
        .filter(|row| {
            row.controller == controller
                && !row
                    .subtypes
                    .iter()
                    .any(|name| name.eq_ignore_ascii_case(excluded))
        })
        .map(|row| row.recipient)
        .collect()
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
                for recipient in recipients(&rows, controller, excluded_subtype) {
                    pending.push((
                        TriggerSpec {
                            source: Some(source),
                            controller,
                            card: definition.id.clone(),
                            ability: ability.id.clone(),
                        },
                        TriggerContext::CombatHits { event, recipient },
                        damage_source_for_object(state, catalog, source)?,
                    ));
                }
            }
        }
    }
    state.events.triggers.reserve_ids(pending.len())?;
    for (spec, context, damage) in pending {
        enqueue_discovery(state, event, spec, context, damage)?;
    }
    Ok(())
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
                event_at(state, event).map(|e| &e.kind)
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
                recipients(&hits(state, event)?, trigger.controller, excluded_subtype)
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
    }
}
