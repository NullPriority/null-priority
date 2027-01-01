use super::library_disclosure::{
    emit_optional_cause, require_live_seat, require_optional_cause,
};
use super::occurrences::discover_life;
use super::{DamageSource, EventError, EventId, EventKind, emit, emit_caused};
use crate::game::artifacts::{AbilityKind, ActivationAccess, Catalog};
use crate::game::artifacts::trigger::LifeDirection;
use crate::game::state::{Card, SeatId, State, Zone};
use std::collections::BTreeMap;

fn check_individual_loss_delta(
    amount: u32,
    source: Option<DamageSource>,
    cause: Option<EventId>,
) -> Result<(), EventError> {
    if amount > 0 && (source.is_none() || cause.is_none()) {
        i32::try_from(-i64::from(amount))
            .map_err(|_| EventError::Invalid("individual life loss overflow"))?;
    }
    Ok(())
}

fn stage_life_delta(
    state: &State,
    changes: &mut BTreeMap<SeatId, i64>,
    seat: SeatId,
    delta: i64,
    participant_message: &'static str,
) -> Result<(), EventError> {
    require_live_seat(state, seat, participant_message)?;
    let entry = changes.entry(seat).or_default();
    *entry = entry
        .checked_add(delta)
        .ok_or(EventError::Invalid("life result overflow"))?;
    Ok(())
}

fn commit_life_deltas(
    state: &mut State,
    changes: BTreeMap<SeatId, i64>,
    delta_overflow_message: &'static str,
) -> Result<(), EventError> {
    let commits = changes
        .into_iter()
        .map(|(seat, delta)| {
            let final_value = i64::from(state.player(seat)?.life) + delta;
            i32::try_from(final_value).map_err(|_| EventError::Invalid("life total overflow"))?;
            Ok((
                seat,
                i32::try_from(delta).map_err(|_| EventError::Invalid(delta_overflow_message))?,
            ))
        })
        .collect::<Result<Vec<_>, EventError>>()?;
    for (seat, delta) in commits {
        if delta != 0 {
            state.add_life(seat, delta)?;
        }
    }
    Ok(())
}

/// Apply a fixed life gain once and publish the actual positive result.
pub fn apply_life_gain(
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    amount: u32,
    source: Option<DamageSource>,
) -> Result<(), EventError> {
    if amount == 0 {
        return Ok(());
    }
    require_live_seat(state, seat, "life gain recipient has departed")?;
    let resolved = super::life_replacement::resolve_life_gain(state, catalog, seat, amount)?;
    if resolved.gain > 0 {
        let delta = i32::try_from(resolved.gain)
            .map_err(|_| EventError::Invalid("life gain amount overflow"))?;
        state.add_life(seat, delta)?;
        return publish_gain(state, catalog, seat, resolved.gain, source, None);
    }
    if resolved.loss > 0 {
        let delta = i32::try_from(-i64::from(resolved.loss))
            .map_err(|_| EventError::Invalid("life loss amount overflow"))?;
        state.add_life(seat, delta)?;
        publish_loss_inner(state, catalog, seat, resolved.loss, source, None)?;
    }
    Ok(())
}

pub(super) fn publish_gain(
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    amount: u32,
    source: Option<DamageSource>,
    cause: Option<EventId>,
) -> Result<(), EventError> {
    if amount == 0 {
        return Ok(());
    }
    let event = emit_optional_cause(
        state,
        cause,
        EventKind::LifeGained {
            seat,
            amount,
            source,
        },
    )?;
    discover_life(state, catalog, event, seat, LifeDirection::Gain)?;
    Ok(())
}

pub(super) fn publish_loss(
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    amount: u32,
    source: DamageSource,
    cause: EventId,
) -> Result<(), EventError> {
    publish_loss_inner(state, catalog, seat, amount, Some(source), Some(cause))?;
    Ok(())
}

fn publish_loss_inner(
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    amount: u32,
    source: Option<DamageSource>,
    cause: Option<EventId>,
) -> Result<Option<EventId>, EventError> {
    if amount == 0 {
        return Ok(None);
    }
    let event = if let (Some(source), Some(cause)) = (source, cause) {
        emit_caused(
            state,
            cause,
            EventKind::LifeLost {
                seat,
                amount,
                source,
            },
        )?
    } else {
        let delta = i32::try_from(-i64::from(amount))
            .map_err(|_| EventError::Invalid("individual life loss overflow"))?;
        emit_optional_cause(state, cause, EventKind::LifeChanged { seat, delta })?
    };
    discover_life(state, catalog, event, seat, LifeDirection::Loss)?;
    Ok(Some(event))
}

/// Returns whether `seat` may pay `amount` life under CR 119.4.
/// A player can always pay 0 life while in the game (CR 119.4b).
pub fn can_pay_life(state: &State, seat: SeatId, amount: u32) -> Result<bool, EventError> {
    let payer = state.player(seat)?;
    if !payer.in_game {
        return Ok(false);
    }
    Ok(amount == 0 || i64::from(payer.life) >= i64::from(amount))
}

/// Lose a fixed amount of life (CR 119.3). Unlike life payment, loss of life
/// may drop a player's life total below 0. Emits a life-loss event and triggers
/// life-loss discovery for positive amounts.
pub fn lose_life(
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    amount: u32,
    source: Option<DamageSource>,
    cause: Option<EventId>,
) -> Result<Option<EventId>, EventError> {
    require_optional_cause(state, cause, "life loss has no committed cause")?;
    require_live_seat(state, seat, "life loss recipient has departed")?;
    if amount == 0 {
        return Ok(None);
    }
    let resolved = super::life_replacement::resolve_life_loss(state, catalog, seat, amount, false)?;
    if resolved.gain > 0 {
        let delta = i32::try_from(resolved.gain)
            .map_err(|_| EventError::Invalid("life gain amount overflow"))?;
        let mut changes = BTreeMap::new();
        stage_life_delta(
            state,
            &mut changes,
            seat,
            i64::from(delta),
            "life gain recipient has departed",
        )?;
        commit_life_deltas(state, changes, "life gain amount overflow")?;
        publish_gain(state, catalog, seat, resolved.gain, source, cause)?;
        return Ok(None);
    }
    if resolved.loss == 0 {
        return Ok(None);
    }
    let delta = i32::try_from(-i64::from(resolved.loss))
        .map_err(|_| EventError::Invalid("life loss amount overflow"))?;
    let mut changes = BTreeMap::new();
    stage_life_delta(
        state,
        &mut changes,
        seat,
        i64::from(delta),
        "life loss recipient has departed",
    )?;
    commit_life_deltas(state, changes, "life loss amount overflow")?;
    publish_loss_inner(state, catalog, seat, resolved.loss, source, cause)
}

/// Stage and commit a batch of simultaneous life losses atomically. Life totals
/// may drop below 0 (CR 119.3). Emits one life-loss event per positive loss leg.
pub fn lose_life_batch(
    state: &mut State,
    catalog: &Catalog,
    losses: &[(SeatId, u32)],
    source: Option<DamageSource>,
    cause: Option<EventId>,
) -> Result<Vec<EventId>, EventError> {
    require_optional_cause(state, cause, "life loss batch has no committed cause")?;
    let mut changes = BTreeMap::new();
    for &(seat, amount) in losses {
        check_individual_loss_delta(amount, source, cause)?;
        stage_life_delta(
            state,
            &mut changes,
            seat,
            -i64::from(amount),
            "life loss recipient has departed",
        )?;
    }
    commit_life_deltas(state, changes, "life change overflow")?;
    let mut emitted = Vec::new();
    for &(seat, amount) in losses {
        if let Some(event) = publish_loss_inner(state, catalog, seat, amount, source, cause)? {
            emitted.push(event);
        }
    }
    Ok(emitted)
}

/// Pay life under CR 119.4 and publish the corresponding life-loss event
/// (e.g. painlands such as Yavimaya Coast or generic life-payment costs).
pub fn pay_life_with_event(
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    amount: u32,
    source: Option<DamageSource>,
    cause: Option<EventId>,
) -> Result<Option<EventId>, EventError> {
    require_optional_cause(state, cause, "life payment has no committed cause")?;
    check_individual_loss_delta(amount, source, cause)?;
    pay_life(state, seat, amount)?;
    publish_loss_inner(state, catalog, seat, amount, source, cause)
}

#[derive(Clone, Copy, Debug)]
pub enum LifeGainPlan {
    None,
    Fixed { seat: SeatId, amount: u32 },
    ActualLossSum { seat: SeatId },
}

pub struct LifeBatch {
    pub losses: Vec<(SeatId, u32)>,
    pub gain: LifeGainPlan,
    pub source: Option<DamageSource>,
    pub cause: Option<EventId>,
}

/// Stage all affected seats and publish each positive actual change. In the
/// represented profile no admitted rule can replace a life-loss leg. A future
/// replacement owner can supply its actual result before this commit.
pub fn apply_life_batch(
    state: &mut State,
    catalog: &Catalog,
    batch: LifeBatch,
) -> Result<(), EventError> {
    require_optional_cause(state, batch.cause, "life batch has no committed cause")?;
    let mut changes = BTreeMap::new();
    let mut total = 0u32;
    for &(seat, amount) in &batch.losses {
        check_individual_loss_delta(amount, batch.source, batch.cause)?;
        total = total
            .checked_add(amount)
            .ok_or(EventError::Invalid("life loss total overflow"))?;
        stage_life_delta(
            state,
            &mut changes,
            seat,
            -i64::from(amount),
            "life loss recipient has departed",
        )?;
    }
    let gain = match batch.gain {
        LifeGainPlan::None => None,
        LifeGainPlan::Fixed { seat, amount } => Some((seat, amount)),
        LifeGainPlan::ActualLossSum { seat } => Some((seat, total)),
    };
    if let Some((seat, amount)) = gain {
        stage_life_delta(
            state,
            &mut changes,
            seat,
            i64::from(amount),
            "life gain recipient has departed",
        )?;
    }
    commit_life_deltas(state, changes, "life change overflow")?;
    for (seat, amount) in batch.losses {
        publish_loss_inner(state, catalog, seat, amount, batch.source, batch.cause)?;
    }
    if let Some((seat, amount)) = gain {
        publish_gain(state, catalog, seat, amount, batch.source, batch.cause)?;
    }
    Ok(())
}

/// Pay an actual authorized entry cost. Its loss occurrence is discovered
/// while the permanent has yet to enter and normal priority is still held.
pub(super) fn apply_entry_life_payment(
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    amount: u32,
    cause: Option<EventId>,
) -> Result<EventId, EventError> {
    if amount == 0 {
        return Err(EventError::Invalid("cannot pay the actual life cost"));
    }
    pay_life(state, seat, amount)?;
    let event = emit_optional_cause(state, cause, EventKind::EntryLifePaid { seat, amount })?;
    discover_life(state, catalog, event, seat, LifeDirection::Loss)?;
    Ok(event)
}

/// Deduct a life payment from `seat` under CR 119.4. Players cannot pay a
/// positive amount of life they do not have; paying 0 life always succeeds for
/// a living seat (CR 119.4b).
pub fn pay_life(state: &mut State, seat: SeatId, amount: u32) -> Result<(), EventError> {
    let payer = state.player(seat)?;
    if !payer.in_game {
        return Err(EventError::Invalid("cannot pay the actual life cost"));
    }
    if amount == 0 {
        return Ok(());
    }
    let signed = i32::try_from(amount)
        .map_err(|_| EventError::Invalid("life payment amount overflow"))?;
    if payer.life < signed {
        return Err(EventError::Invalid("cannot pay the actual life cost"));
    }
    state.add_life(seat, -signed)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn individual_loss_delta_rejects_unrepresentable_life_changed_before_commit() {
        // LifeChanged carries an i32 delta, so -i32::MIN.unsigned_abs() == i32::MIN
        // is representable while one larger overflows i32.
        let max_life_changed_loss = i32::MIN.unsigned_abs();
        let too_large = max_life_changed_loss + 1;
        assert!(check_individual_loss_delta(too_large, None, None).is_err());
        assert!(check_individual_loss_delta(max_life_changed_loss, None, None).is_ok());
        assert!(check_individual_loss_delta(i32::MAX as u32, None, None).is_ok());
        assert!(check_individual_loss_delta(0, None, None).is_ok());
        let src = DamageSource {
            object: None,
            controller: SeatId(0),
            keywords: super::super::DamageKeywords::default(),
            colors: super::super::SourceColors::default(),
            protection_creature: None,
        };
        // Explicit LifeLost carrier carries u32 directly when both source and cause exist.
        assert!(check_individual_loss_delta(too_large, Some(src), Some(EventId(1))).is_ok());
    }

    fn life_test_fixture(lives: [i32; 3]) -> (Catalog, State) {
        let dummy = crate::game::artifacts::CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: "00000000-0000-0000-0000-000000000001".into(),
            name: "Dummy".into(),
            card_types: vec![crate::game::artifacts::CardType::Artifact],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: Some(crate::game::artifacts::ManaCost {
                generic: 0,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![crate::game::artifacts::fixture_ability(
                "00000000-0000-0000-0000-000000000001:spell",
                crate::game::artifacts::AbilityKind::Spell,
                Vec::new(),
                Vec::new(),
            )],
            source: crate::game::artifacts::fixture_card_provenance(),
            saga_final_chapter: None,
        };
        let catalog = crate::game::artifacts::fixture_catalog(vec![dummy]).unwrap();
        let players = lives
            .into_iter()
            .enumerate()
            .map(|(idx, life)| crate::game::state::FixturePlayer {
                label: format!("P{idx}"),
                life,
            })
            .collect();
        let state = State::from_fixture(
            &catalog,
            crate::game::state::Fixture {
                game_id: "life-batch-test".into(),
                seed: 1,
                first_player: SeatId(0),
                config: crate::game::state::GameConfig::default(),
                players,
                cards: Vec::new(),
            },
        )
        .unwrap();
        (catalog, state)
    }

    #[test]
    fn apply_life_batch_all_players_preserves_order_and_net_zero_events() {
        let (catalog, mut state) = life_test_fixture([40, 40, 40]);
        let cursor = super::super::tail(&state);
        let losses = vec![(SeatId(2), 2), (SeatId(0), 2), (SeatId(1), 2)];
        apply_life_batch(
            &mut state,
            &catalog,
            LifeBatch {
                losses,
                gain: LifeGainPlan::Fixed {
                    seat: SeatId(0),
                    amount: 2,
                },
                source: None,
                cause: None,
            },
        )
        .unwrap();

        assert_eq!(state.player(SeatId(0)).unwrap().life, 40);
        assert_eq!(state.player(SeatId(1)).unwrap().life, 38);
        assert_eq!(state.player(SeatId(2)).unwrap().life, 38);

        let emitted: Vec<(SeatId, i32)> = super::super::events_after(&state, cursor)
            .iter()
            .filter_map(|event| match event.kind {
                EventKind::LifeChanged { seat, delta } => Some((seat, delta)),
                EventKind::LifeGained { seat, amount, .. } => Some((seat, amount as i32)),
                _ => None,
            })
            .collect();
        assert_eq!(
            emitted,
            vec![
                (SeatId(2), -2),
                (SeatId(0), -2),
                (SeatId(1), -2),
                (SeatId(0), 2),
            ]
        );
    }

    #[test]
    fn apply_life_batch_overflow_is_atomic() {
        let (catalog, mut state) = life_test_fixture([40, 40, 40]);
        let cause = emit(
            &mut state,
            EventKind::LifeGained {
                seat: SeatId(0),
                amount: 1,
                source: None,
            },
        )
        .unwrap();
        let src = DamageSource {
            object: None,
            controller: SeatId(0),
            keywords: super::super::DamageKeywords::default(),
            colors: super::super::SourceColors::default(),
            protection_creature: None,
        };
        let err = apply_life_batch(
            &mut state,
            &catalog,
            LifeBatch {
                losses: vec![(SeatId(0), u32::MAX), (SeatId(1), 1)],
                gain: LifeGainPlan::None,
                source: Some(src),
                cause: Some(cause),
            },
        );
        assert!(err.is_err());
        assert_eq!(state.player(SeatId(0)).unwrap().life, 40);
        assert_eq!(state.player(SeatId(1)).unwrap().life, 40);

        let (catalog, mut min_state) = life_test_fixture([i32::MIN + 1, 40, 40]);
        let err = apply_life_batch(
            &mut min_state,
            &catalog,
            LifeBatch {
                losses: vec![(SeatId(1), 2), (SeatId(0), 2)],
                gain: LifeGainPlan::None,
                source: None,
                cause: None,
            },
        );
        assert!(err.is_err());
        assert_eq!(min_state.player(SeatId(0)).unwrap().life, i32::MIN + 1);
        assert_eq!(min_state.player(SeatId(1)).unwrap().life, 40);
    }
}

fn activation_life_source_admitted(
    card: &Card,
    payer: SeatId,
    access: Option<ActivationAccess>,
) -> bool {
    match access {
        None | Some(ActivationAccess::BattlefieldController) => {
            card.controller == payer && card.zone == Zone::Battlefield
        }
        Some(ActivationAccess::GraveyardOwner) => {
            card.owner == payer
                && card.zone == Zone::Graveyard
                && card.physical.is_some()
                && card.known_to.contains(&payer)
                && !card.face_down
        }
        Some(ActivationAccess::ExileOwner) => {
            card.owner == payer
                && card.zone == Zone::Exile
                && card.physical.is_some()
                && card.known_to.contains(&payer)
                && !card.face_down
        }
        Some(ActivationAccess::HandOwner) => {
            card.owner == payer
                && card.zone == Zone::Hand
                && card.physical.is_some()
                && card.known_to.contains(&payer)
                && !card.face_down
        }
        Some(ActivationAccess::HandOrCommandOwner) => {
            card.owner == payer
                && matches!(card.zone, Zone::Hand | Zone::Command)
                && card.physical.is_some()
                && card.known_to.contains(&payer)
                && !card.face_down
        }
        Some(ActivationAccess::CyclingHand | ActivationAccess::OwnGraveyard) => false,
    }
}

pub(crate) fn pay_activation_life(
    state: &mut State,
    catalog: &Catalog,
    payer: SeatId,
    source: crate::game::state::ObjectRef,
    ability: &str,
    amount: u32,
) -> Result<EventId, EventError> {
    let card = state.object(source)?;
    let access = catalog
        .card(&card.definition)
        .and_then(|definition| definition.abilities.iter().find(|item| item.id == ability))
        .map(|item| match &item.kind {
            AbilityKind::Activated { activation } => Some(activation.access),
            _ => None,
        });
    if catalog.schema_version() < 6
        || !matches!(access, Some(mode) if activation_life_source_admitted(card, payer, mode))
    {
        return Err(EventError::Invalid(
            "activation life payment requires its actual current source",
        ));
    }
    if amount == 0 {
        return Err(EventError::Invalid("cannot pay the actual life cost"));
    }
    pay_life(state, payer, amount)?;
    let event = emit(
        state,
        EventKind::ActivationLifePaid {
            seat: payer,
            source,
            ability: ability.to_owned(),
            amount,
        },
    )?;
    discover_life(state, catalog, event, payer, LifeDirection::Loss)?;
    Ok(event)
}
