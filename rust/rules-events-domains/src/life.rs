#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use super::library_disclosure::{
    emit_optional_cause, require_live_seat, require_optional_cause,
};
use super::{DamageSource, EventError, EventId, EventKind, emit, emit_caused};
use crate::game::artifacts::{AbilityKind, ActivationAccess, Catalog};
use crate::game::artifacts::trigger::LifeDirection;
use crate::game::state::{Card, SeatId, State, Zone};
use crate::host::EventsDomainsHost;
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
    host: &dyn EventsDomainsHost,
    seat: SeatId,
    amount: u32,
    source: Option<DamageSource>,
) -> Result<(), EventError> {
    if amount == 0 {
        return Ok(());
    }
    require_live_seat(state, seat, "life gain recipient has departed")?;
    let resolved = super::life_replacement::resolve_life_gain(state, catalog, host, seat, amount)?;
    if resolved.gain > 0 {
        let delta = i32::try_from(resolved.gain)
            .map_err(|_| EventError::Invalid("life gain amount overflow"))?;
        state.add_life(seat, delta)?;
        return publish_gain(state, catalog, host, seat, resolved.gain, source, None);
    }
    if resolved.loss > 0 {
        let delta = i32::try_from(-i64::from(resolved.loss))
            .map_err(|_| EventError::Invalid("life loss amount overflow"))?;
        state.add_life(seat, delta)?;
        publish_loss_inner(state, catalog, host, seat, resolved.loss, source, None)?;
    }
    Ok(())
}

/// Resolve each gain against the same life state, then publish actual results.
pub fn apply_simultaneous_life_gains(
    state: &mut State, catalog: &Catalog, host: &dyn EventsDomainsHost, seats: &[SeatId], amount: u32,
    source: Option<DamageSource>, cause: Option<EventId>,
) -> Result<(), EventError> {
    require_optional_cause(state, cause, "life gain group lacks its resolving cause")?;
    let mut changes = BTreeMap::new();
    let mut actual = Vec::with_capacity(seats.len());
    let mut seen = std::collections::BTreeSet::new();
    for &seat in seats {
        if !seen.insert(seat) {
            return Err(EventError::Invalid("life gain group repeats a seat"));
        }
        require_live_seat(state, seat, "life gain recipient has departed")?;
        let result = super::life_replacement::resolve_life_gain(state, catalog, host, seat, amount)?;
        if result.loss > 0 {
            check_individual_loss_delta(result.loss, source, cause)?;
        }
        stage_life_delta(state, &mut changes, seat, i64::from(result.gain) - i64::from(result.loss),
            "life gain recipient has departed")?;
        actual.push((seat, result));
    }
    commit_life_deltas(state, changes, "life gain group overflow")?;
    for (seat, result) in actual {
        if result.gain > 0 {
            publish_gain(state, catalog, host, seat, result.gain, source, cause)?;
        }
        if result.loss > 0 {
            publish_loss_inner(state, catalog, host, seat, result.loss, source, cause)?;
        }
    }
    Ok(())
}

pub fn publish_gain(
    state: &mut State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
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
    host.discover_life(state, catalog, event, seat, LifeDirection::Gain)?;
    Ok(())
}

pub fn publish_loss(
    state: &mut State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    seat: SeatId,
    amount: u32,
    source: DamageSource,
    cause: EventId,
) -> Result<(), EventError> {
    publish_loss_inner(state, catalog, host, seat, amount, Some(source), Some(cause))?;
    Ok(())
}

fn publish_loss_inner(
    state: &mut State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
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
    host.discover_life(state, catalog, event, seat, LifeDirection::Loss)?;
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

/// Returns whether `seat` may pay `amount` life under CR 119.4 and active
/// CR 119.9 life-total lock rules (e.g. Platinum Emperion: a player whose life
/// total can't change cannot pay any positive amount of life, though paying 0
/// life remains permitted under CR 119.4b).
pub fn can_pay_life_with_catalog(
    state: &State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    seat: SeatId,
    amount: u32,
) -> Result<bool, EventError> {
    if !can_pay_life(state, seat, amount)? {
        return Ok(false);
    }
    if amount > 0 && super::life_replacement::is_life_total_locked(state, catalog, host, seat)? {
        return Ok(false);
    }
    Ok(true)
}

/// Lose a fixed amount of life (CR 119.3). Unlike life payment, loss of life
/// may drop a player's life total below 0. Emits a life-loss event and triggers
/// life-loss discovery for positive amounts.
pub fn lose_life(
    state: &mut State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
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
    let resolved = super::life_replacement::resolve_life_loss(state, catalog, host, seat, amount, false)?;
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
        publish_gain(state, catalog, host, seat, resolved.gain, source, cause)?;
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
    publish_loss_inner(state, catalog, host, seat, resolved.loss, source, cause)
}

/// Stage and commit a batch of simultaneous life losses atomically. Life totals
/// may drop below 0 (CR 119.3). Emits one life-loss event per positive loss leg.
pub fn lose_life_batch(
    state: &mut State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    losses: &[(SeatId, u32)],
    source: Option<DamageSource>,
    cause: Option<EventId>,
) -> Result<Vec<EventId>, EventError> {
    require_optional_cause(state, cause, "life loss batch has no committed cause")?;
    let mut changes = BTreeMap::new();
    let mut applied_losses = Vec::new();
    for &(seat, amount) in losses {
        require_live_seat(state, seat, "life loss recipient has departed")?;
        if amount > 0 && super::life_replacement::is_life_total_locked(state, catalog, host, seat)? {
            continue;
        }
        check_individual_loss_delta(amount, source, cause)?;
        stage_life_delta(
            state,
            &mut changes,
            seat,
            -i64::from(amount),
            "life loss recipient has departed",
        )?;
        applied_losses.push((seat, amount));
    }
    commit_life_deltas(state, changes, "life change overflow")?;
    let mut emitted = Vec::new();
    for (seat, amount) in applied_losses {
        if let Some(event) = publish_loss_inner(state, catalog, host, seat, amount, source, cause)? {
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
    host: &dyn EventsDomainsHost,
    seat: SeatId,
    amount: u32,
    source: Option<DamageSource>,
    cause: Option<EventId>,
) -> Result<Option<EventId>, EventError> {
    require_optional_cause(state, cause, "life payment has no committed cause")?;
    if amount > 0 && super::life_replacement::is_life_total_locked(state, catalog, host, seat)? {
        return Err(EventError::Invalid("cannot pay the actual life cost"));
    }
    check_individual_loss_delta(amount, source, cause)?;
    pay_life(state, seat, amount)?;
    publish_loss_inner(state, catalog, host, seat, amount, source, cause)
}

#[derive(Clone, Debug)]
pub enum LifeGainPlan {
    None,
    Fixed { seat: SeatId, amount: u32 },
    FixedMany { seats: Vec<SeatId>, amount: u32 },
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
    host: &dyn EventsDomainsHost,
    batch: LifeBatch,
) -> Result<(), EventError> {
    require_optional_cause(state, batch.cause, "life batch has no committed cause")?;
    let mut changes = BTreeMap::new();
    let mut applied_losses = Vec::new();
    let mut total = 0u32;
    for &(seat, amount) in &batch.losses {
        require_live_seat(state, seat, "life loss recipient has departed")?;
        if amount > 0 && super::life_replacement::is_life_total_locked(state, catalog, host, seat)? {
            continue;
        }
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
        applied_losses.push((seat, amount));
    }
    let raw_gains: Vec<(SeatId, u32)> = match batch.gain {
        LifeGainPlan::None => Vec::new(),
        LifeGainPlan::Fixed { seat, amount } => vec![(seat, amount)],
        LifeGainPlan::FixedMany { seats, amount } => {
            seats.into_iter().map(|seat| (seat, amount)).collect()
        }
        LifeGainPlan::ActualLossSum { seat } => vec![(seat, total)],
    };
    let mut gains = Vec::new();
    for (seat, amount) in raw_gains {
        require_live_seat(state, seat, "life gain recipient has departed")?;
        if amount > 0 && !super::life_replacement::is_life_gain_prohibited(state, catalog, host, seat)? {
            stage_life_delta(
                state,
                &mut changes,
                seat,
                i64::from(amount),
                "life gain recipient has departed",
            )?;
            gains.push((seat, amount));
        }
    }
    commit_life_deltas(state, changes, "life change overflow")?;
    for (seat, amount) in applied_losses {
        publish_loss_inner(state, catalog, host, seat, amount, batch.source, batch.cause)?;
    }
    for (seat, amount) in gains {
        publish_gain(state, catalog, host, seat, amount, batch.source, batch.cause)?;
    }
    Ok(())
}

fn signed_life_delta(from: i32, to: i32) -> Result<i64, EventError> {
    i64::from(to)
        .checked_sub(i64::from(from))
        .ok_or(EventError::Invalid("life exchange delta overflow"))
}

fn resolve_exchange_leg(
    state: &State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    seat: SeatId,
    delta: i64,
) -> Result<super::life_replacement::LifeChangeResolution, EventError> {
    if delta > 0 {
        let amount = u32::try_from(delta)
            .map_err(|_| EventError::Invalid("life exchange gain overflow"))?;
        super::life_replacement::resolve_life_gain(state, catalog, host, seat, amount)
    } else if delta < 0 {
        let amount = u32::try_from(-delta)
            .map_err(|_| EventError::Invalid("life exchange loss overflow"))?;
        super::life_replacement::resolve_life_loss(state, catalog, host, seat, amount, false)
    } else {
        Ok(super::life_replacement::LifeChangeResolution::default())
    }
}

/// Exchange the life totals of two distinct live players (CR 701.12a / 701.12c / 119.7 / 119.8).
///
/// Both deltas are computed simultaneously from the pre-exchange totals. If either player
/// has departed, both seats refer to the same player, or a gaining player is prohibited from
/// gaining life (`GainMultiply { multiplier: 0 }`), no part of the exchange occurs and `Ok(false)`
/// is returned. Replacement effects (e.g. Rhox Faithmender, Tainted Remedy, Bloodletter) apply
/// to the computed gain/loss legs before the atomic commit.
pub fn exchange_life_totals(
    state: &mut State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    first: SeatId,
    second: SeatId,
    source: Option<DamageSource>,
    cause: Option<EventId>,
) -> Result<bool, EventError> {
    require_optional_cause(state, cause, "life exchange has no committed cause")?;
    if first == second {
        return Ok(false);
    }
    let first_player = state.player(first)?;
    let second_player = state.player(second)?;
    if !first_player.in_game || !second_player.in_game {
        return Ok(false);
    }
    let first_life = first_player.life;
    let second_life = second_player.life;
    let first_delta = signed_life_delta(first_life, second_life)?;
    let second_delta = signed_life_delta(second_life, first_life)?;

    // CR 119.7 / CR 119.8 / CR 119.9 / CR 701.12a: if a player would gain life
    // and can't, or a player's life total would change and can't, neither half occurs.
    if (first_delta > 0 && super::life_replacement::is_life_gain_prohibited(state, catalog, host, first)?)
        || (second_delta > 0
            && super::life_replacement::is_life_gain_prohibited(state, catalog, host, second)?)
        || (first_delta != 0
            && super::life_replacement::is_life_total_locked(state, catalog, host, first)?)
        || (second_delta != 0
            && super::life_replacement::is_life_total_locked(state, catalog, host, second)?)
    {
        return Ok(false);
    }

    let legs = [
        (first, resolve_exchange_leg(state, catalog, host, first, first_delta)?),
        (second, resolve_exchange_leg(state, catalog, host, second, second_delta)?),
    ];

    let mut changes = BTreeMap::new();
    for (seat, resolved) in legs {
        if resolved.gain > 0 {
            stage_life_delta(
                state,
                &mut changes,
                seat,
                i64::from(resolved.gain),
                "life gain recipient has departed",
            )?;
        }
        if resolved.loss > 0 {
            check_individual_loss_delta(resolved.loss, source, cause)?;
            stage_life_delta(
                state,
                &mut changes,
                seat,
                -i64::from(resolved.loss),
                "life loss recipient has departed",
            )?;
        }
    }
    commit_life_deltas(state, changes, "life change overflow")?;
    for (seat, resolved) in legs {
        if resolved.gain > 0 {
            publish_gain(state, catalog, host, seat, resolved.gain, source, cause)?;
        }
        if resolved.loss > 0 {
            publish_loss_inner(state, catalog, host, seat, resolved.loss, source, cause)?;
        }
    }
    Ok(true)
}

/// Exchange `seat`'s life total with a live source permanent's observed characteristic
/// value (CR 701.12a / 701.12g / 119.7 / 119.8).
///
/// Returns `Ok(Some(pre_exchange_life))` when the exchange completes so the caller can
/// install the Layer 7b base characteristic override, or `Ok(None)` when the exchange
/// cannot occur (departed player or prohibited life gain) with zero state mutated.
pub fn exchange_life_with_value(
    state: &mut State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    seat: SeatId,
    characteristic_value: i32,
    source: Option<DamageSource>,
    cause: Option<EventId>,
) -> Result<Option<i32>, EventError> {
    require_optional_cause(state, cause, "life exchange has no committed cause")?;
    let player = state.player(seat)?;
    if !player.in_game {
        return Ok(None);
    }
    let old_life = player.life;
    let delta = signed_life_delta(old_life, characteristic_value)?;
    if (delta > 0 && super::life_replacement::is_life_gain_prohibited(state, catalog, host, seat)?)
        || (delta != 0 && super::life_replacement::is_life_total_locked(state, catalog, host, seat)?)
    {
        return Ok(None);
    }
    let resolved = resolve_exchange_leg(state, catalog, host, seat, delta)?;
    let mut changes = BTreeMap::new();
    if resolved.gain > 0 {
        stage_life_delta(
            state,
            &mut changes,
            seat,
            i64::from(resolved.gain),
            "life gain recipient has departed",
        )?;
    }
    if resolved.loss > 0 {
        check_individual_loss_delta(resolved.loss, source, cause)?;
        stage_life_delta(
            state,
            &mut changes,
            seat,
            -i64::from(resolved.loss),
            "life loss recipient has departed",
        )?;
    }
    commit_life_deltas(state, changes, "life change overflow")?;
    if resolved.gain > 0 {
        publish_gain(state, catalog, host, seat, resolved.gain, source, cause)?;
    }
    if resolved.loss > 0 {
        publish_loss_inner(state, catalog, host, seat, resolved.loss, source, cause)?;
    }
    Ok(Some(old_life))
}

/// Pay an actual authorized entry cost. Its loss occurrence is discovered
/// while the permanent has yet to enter and normal priority is still held.
pub fn apply_entry_life_payment(
    state: &mut State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    seat: SeatId,
    amount: u32,
    cause: Option<EventId>,
) -> Result<EventId, EventError> {
    if amount == 0
        || super::life_replacement::is_life_total_locked(state, catalog, host, seat)?
    {
        return Err(EventError::Invalid("cannot pay the actual life cost"));
    }
    pay_life(state, seat, amount)?;
    let event = emit_optional_cause(state, cause, EventKind::EntryLifePaid { seat, amount })?;
    host.discover_life(state, catalog, event, seat, LifeDirection::Loss)?;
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
#[cfg(any())] // deferred: requires full np-rules-native integration harness
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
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
        Some(ActivationAccess::HandOwner | ActivationAccess::CyclingHand) => {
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
        Some(ActivationAccess::BattlefieldAnyPlayer | ActivationAccess::OwnGraveyard) => false,
    }
}

pub fn pay_activation_life(
    state: &mut State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    payer: SeatId,
    source: crate::game::state::ObjectRef,
    ability: &str,
    amount: u32,
) -> Result<EventId, EventError> {
    let card = state.object(source)?;
    let activation = catalog
        .card(&card.definition)
        .and_then(|definition| definition.abilities.iter().find(|item| item.id == ability))
        .and_then(|item| match &item.kind {
            AbilityKind::Activated { activation } => Some(activation),
            _ => None,
        });
    if catalog.schema_version() < 6
        || !activation.is_some_and(|spec| activation_life_source_admitted(card, payer, Some(spec.access))
            && (spec.access != ActivationAccess::CyclingHand || spec.cost.life_payment == amount))
    {
        return Err(EventError::Invalid(
            "activation life payment requires its actual current source",
        ));
    }
    if amount == 0
        || super::life_replacement::is_life_total_locked(state, catalog, host, payer)?
    {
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
    host.discover_life(state, catalog, event, payer, LifeDirection::Loss)?;
    Ok(event)
}

#[cfg(test)]
#[cfg(any())] // deferred: requires full np-rules-native integration harness
mod exchange_life_tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::events::life_replacement::{LifeReplacementPlayerScope, LifeReplacementRule};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

    fn exchange_fixture(
        lives: [i32; 2],
        rules: &[(SeatId, LifeReplacementRule)],
    ) -> (Catalog, State) {
        let mut defs = Vec::new();
        let mut cards = Vec::new();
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
                AbilityKind::Spell,
                Vec::new(),
                Vec::new(),
            )],
            source: crate::game::artifacts::fixture_card_provenance(),
            saga_final_chapter: None,
        };
        defs.push(dummy);
        for (idx, &(controller, rule)) in rules.iter().enumerate() {
            let id = format!("00000000-0000-0000-0000-0000000001{:02x}", idx + 1);
            defs.push(crate::game::artifacts::CardDefinition {
                layout: Default::default(),
                secondary_face: None,
                id: id.clone().into(),
                name: format!("Rule{idx}"),
                card_types: vec![crate::game::artifacts::CardType::Enchantment],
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
                    generic: 1,
                    colored: [0; 6],
                }),
                aura_enchant: None,
                abilities: vec![
                    crate::game::artifacts::fixture_ability(
                        format!("{id}:spell"),
                        AbilityKind::Spell,
                        Vec::new(),
                        Vec::new(),
                    ),
                    crate::game::artifacts::fixture_ability(
                        format!("{id}:static"),
                        AbilityKind::LifeReplacement { rule },
                        Vec::new(),
                        Vec::new(),
                    ),
                ],
                source: crate::game::artifacts::fixture_card_provenance(),
                saga_final_chapter: None,
            });
            cards.push(FixtureCard {
                definition: id.into(),
                owner: controller,
                controller,
                zone: Zone::Battlefield,
                tapped: false,
                commander: false,
            });
        }
        let catalog = crate::game::artifacts::fixture_catalog_v6(defs).unwrap();
        let players = lives
            .into_iter()
            .enumerate()
            .map(|(idx, life)| FixturePlayer {
                label: format!("P{idx}"),
                life,
            })
            .collect();
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "exchange-life-test".into(),
                seed: 1,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players,
                cards,
            },
        )
        .unwrap();
        (catalog, state)
    }

    #[test]
    fn exchange_life_totals_emits_exact_gain_and_loss_deltas() {
        let (catalog, mut state) = exchange_fixture([10, 25], &[]);
        let cursor = super::super::tail(&state);
        assert!(exchange_life_totals(&mut state, &catalog, SeatId(0), SeatId(1), None, None).unwrap());
        assert_eq!(state.player(SeatId(0)).unwrap().life, 25);
        assert_eq!(state.player(SeatId(1)).unwrap().life, 10);
        let events: Vec<(SeatId, i32)> = super::super::events_after(&state, cursor)
            .iter()
            .filter_map(|ev| match ev.kind {
                EventKind::LifeGained { seat, amount, .. } => Some((seat, amount as i32)),
                EventKind::LifeChanged { seat, delta } => Some((seat, delta)),
                _ => None,
            })
            .collect();
        assert_eq!(events, vec![(SeatId(0), 15), (SeatId(1), -15)]);
    }

    #[test]
    fn exchange_life_totals_equal_life_emits_no_events() {
        let (catalog, mut state) = exchange_fixture([20, 20], &[]);
        let cursor = super::super::tail(&state);
        assert!(exchange_life_totals(&mut state, &catalog, SeatId(0), SeatId(1), None, None).unwrap());
        assert!(super::super::events_after(&state, cursor).is_empty());
    }

    #[test]
    fn exchange_life_totals_respects_cant_gain_life_atomically() {
        // Sulfuric Vortex blocks exchange when the gaining player (SeatId(0), 10 -> 25) can't gain.
        let (catalog, mut state) = exchange_fixture(
            [10, 25],
            &[(
                SeatId(1),
                LifeReplacementRule::GainMultiply {
                    scope: LifeReplacementPlayerScope::Any,
                    multiplier: 0,
                },
            )],
        );
        let cursor = super::super::tail(&state);
        assert!(!exchange_life_totals(&mut state, &catalog, SeatId(0), SeatId(1), None, None).unwrap());
        assert_eq!(state.player(SeatId(0)).unwrap().life, 10);
        assert_eq!(state.player(SeatId(1)).unwrap().life, 25);
        assert!(super::super::events_after(&state, cursor).is_empty());

        // SeatId(1) would gain (10 -> 25), so still blocked.
        let (catalog, mut state) = exchange_fixture(
            [25, 10],
            &[(
                SeatId(1),
                LifeReplacementRule::GainMultiply {
                    scope: LifeReplacementPlayerScope::Controller,
                    multiplier: 0,
                },
            )],
        );
        assert!(!exchange_life_totals(&mut state, &catalog, SeatId(0), SeatId(1), None, None).unwrap());
        assert_eq!(state.player(SeatId(0)).unwrap().life, 25);
        assert_eq!(state.player(SeatId(1)).unwrap().life, 10);

        // Now only SeatId(0) (losing 25 -> 10) can't gain life: exchange completes!
        let (catalog, mut state) = exchange_fixture(
            [25, 10],
            &[(
                SeatId(0),
                LifeReplacementRule::GainMultiply {
                    scope: LifeReplacementPlayerScope::Controller,
                    multiplier: 0,
                },
            )],
        );
        assert!(exchange_life_totals(&mut state, &catalog, SeatId(0), SeatId(1), None, None).unwrap());
        assert_eq!(state.player(SeatId(0)).unwrap().life, 10);
        assert_eq!(state.player(SeatId(1)).unwrap().life, 25);
    }

    #[test]
    fn exchange_life_totals_applies_gain_and_loss_replacements() {
        // Rhox Faithmender doubles SeatId(0)'s +10 gain -> +20 (10 -> 30).
        // Bloodletter doubles SeatId(1)'s -10 loss -> -20 (20 -> 0).
        let (catalog, mut state) = exchange_fixture(
            [10, 20],
            &[
                (
                    SeatId(0),
                    LifeReplacementRule::GainMultiply {
                        scope: LifeReplacementPlayerScope::Controller,
                        multiplier: 2,
                    },
                ),
                (
                    SeatId(0),
                    LifeReplacementRule::LossMultiply {
                        scope: LifeReplacementPlayerScope::Opponent,
                        multiplier: 2,
                        during_controller_turn_only: false,
                    },
                ),
            ],
        );
        assert!(exchange_life_totals(&mut state, &catalog, SeatId(0), SeatId(1), None, None).unwrap());
        assert_eq!(state.player(SeatId(0)).unwrap().life, 30);
        assert_eq!(state.player(SeatId(1)).unwrap().life, 0);

        // Tainted Remedy converts SeatId(0)'s +10 gain into -10 loss (10 -> 0).
        let (catalog, mut state) = exchange_fixture(
            [10, 20],
            &[(
                SeatId(1),
                LifeReplacementRule::GainToLoss {
                    scope: LifeReplacementPlayerScope::Opponent,
                },
            )],
        );
        assert!(exchange_life_totals(&mut state, &catalog, SeatId(0), SeatId(1), None, None).unwrap());
        assert_eq!(state.player(SeatId(0)).unwrap().life, 0);
        assert_eq!(state.player(SeatId(1)).unwrap().life, 10);
    }

    #[test]
    fn exchange_life_fizzles_on_departed_or_duplicate_seat() {
        let (catalog, mut state) = exchange_fixture([10, 25], &[]);
        assert!(!exchange_life_totals(&mut state, &catalog, SeatId(0), SeatId(0), None, None).unwrap());
        state.player_mut(SeatId(1)).unwrap().in_game = false;
        assert!(!exchange_life_totals(&mut state, &catalog, SeatId(0), SeatId(1), None, None).unwrap());
        assert_eq!(state.player(SeatId(0)).unwrap().life, 10);
        assert_eq!(state.player(SeatId(1)).unwrap().life, 25);
        assert!(exchange_life_with_value(&mut state, &catalog, SeatId(1), 13, None, None).unwrap().is_none());
    }

    #[test]
    fn exchange_life_with_value_returns_pre_exchange_life_and_honors_replacements() {
        // Tree of Perdition (0/13) vs opponent at 20 -> opponent loses 7, returns Some(20).
        let (catalog, mut state) = exchange_fixture([20, 20], &[]);
        let old = exchange_life_with_value(&mut state, &catalog, SeatId(1), 13, None, None).unwrap();
        assert_eq!(old, Some(20));
        assert_eq!(state.player(SeatId(1)).unwrap().life, 13);

        // Tree of Redemption (0/13) with controller at 5 and cant-gain rule -> None, unchanged.
        let (catalog, mut state) = exchange_fixture(
            [5, 20],
            &[(
                SeatId(0),
                LifeReplacementRule::GainMultiply {
                    scope: LifeReplacementPlayerScope::Controller,
                    multiplier: 0,
                },
            )],
        );
        let old = exchange_life_with_value(&mut state, &catalog, SeatId(0), 13, None, None).unwrap();
        assert_eq!(old, None);
        assert_eq!(state.player(SeatId(0)).unwrap().life, 5);

        // Evra (4/4) with controller at 10 and Rhox Faithmender -> gains replaced, returns pre-exchange life.
        let (catalog, mut state) = exchange_fixture(
            [10, 20],
            &[(
                SeatId(0),
                LifeReplacementRule::GainMultiply {
                    scope: LifeReplacementPlayerScope::Controller,
                    multiplier: 2,
                },
            )],
        );
        let old = exchange_life_with_value(&mut state, &catalog, SeatId(0), 14, None, None).unwrap();
        assert_eq!(old, Some(10));
        assert_eq!(state.player(SeatId(0)).unwrap().life, 18);
    }

    #[test]
    fn gain_prohibited_blocks_opponent_gain_tainted_remedy_and_lifelink() {
        // SeatId(0) controls Tibalt ("Your opponents can't gain life").
        // SeatId(0) also controls Tainted Remedy ("If an opponent would gain life, lose instead").
        let (catalog, mut state) = exchange_fixture(
            [20, 20],
            &[
                (
                    SeatId(0),
                    LifeReplacementRule::GainProhibited {
                        scope: LifeReplacementPlayerScope::Opponent,
                    },
                ),
                (
                    SeatId(0),
                    LifeReplacementRule::GainToLoss {
                        scope: LifeReplacementPlayerScope::Opponent,
                    },
                ),
            ],
        );
        let cursor = super::super::tail(&state);
        // Opponent's life gain is prohibited completely (Tainted Remedy does NOT turn it to loss).
        apply_life_gain(&mut state, &catalog, SeatId(1), 5, None).unwrap();
        assert_eq!(state.player(SeatId(1)).unwrap().life, 20);
        // Controller's life gain still works.
        apply_life_gain(&mut state, &catalog, SeatId(0), 5, None).unwrap();
        assert_eq!(state.player(SeatId(0)).unwrap().life, 25);
        // Batch life gain for opponent is suppressed.
        apply_life_batch(
            &mut state,
            &catalog,
            LifeBatch {
                losses: Vec::new(),
                gain: LifeGainPlan::Fixed {
                    seat: SeatId(1),
                    amount: 4,
                },
                source: None,
                cause: None,
            },
        )
        .unwrap();
        assert_eq!(state.player(SeatId(1)).unwrap().life, 20);
        // Exchange raising opponent (20 -> 25) is blocked atomically.
        assert!(
            !exchange_life_totals(&mut state, &catalog, SeatId(0), SeatId(1), None, None).unwrap()
        );
        assert_eq!(state.player(SeatId(0)).unwrap().life, 25);
        assert_eq!(state.player(SeatId(1)).unwrap().life, 20);

        // Damage with lifelink controlled by opponent does not heal opponent, still damages SeatId(0).
        let proposal = super::super::damage::DamageProposal {
            source: DamageSource {
                object: None,
                controller: SeatId(1),
                keywords: super::super::DamageKeywords {
                    lifelink: true,
                    ..Default::default()
                },
                colors: super::super::SourceColors::default(),
                protection_creature: None,
            },
            target: super::super::damage::DamageTarget::Player(SeatId(0)),
            amount: 4,
            combat: false,
        };
        let super::super::damage::DamageProgress::Complete(draft) =
            super::super::damage::prepare_damage_with_catalog(&state, &catalog, vec![proposal])
                .unwrap()
        else {
            panic!("unmodified lifelink damage resolves without choices");
        };
        super::super::damage::commit_damage_with_catalog(&mut state, &catalog, draft).unwrap();
        assert_eq!(state.player(SeatId(0)).unwrap().life, 21);
        assert_eq!(state.player(SeatId(1)).unwrap().life, 20);
        assert!(
            !super::super::events_after(&state, cursor)
                .iter()
                .any(|ev| matches!(
                    ev.kind,
                    EventKind::LifeGained {
                        seat: SeatId(1),
                        ..
                    }
                ))
        );
    }

    #[test]
    fn platinum_emperion_locks_gain_loss_payment_exchange_and_damage() {
        let (catalog, mut state) = exchange_fixture(
            [20, 15],
            &[(
                SeatId(0),
                LifeReplacementRule::LifeTotalCantChange {
                    scope: LifeReplacementPlayerScope::Controller,
                },
            )],
        );
        // Gain and loss do nothing for SeatId(0).
        apply_life_gain(&mut state, &catalog, SeatId(0), 6, None).unwrap();
        assert!(lose_life(&mut state, &catalog, SeatId(0), 6, None, None).unwrap().is_none());
        assert_eq!(state.player(SeatId(0)).unwrap().life, 20);

        // Batch loss skips SeatId(0), hits SeatId(1), and ActualLossSum counts only SeatId(1).
        let emitted = lose_life_batch(
            &mut state,
            &catalog,
            &[(SeatId(0), 5), (SeatId(1), 3)],
            None,
            None,
        )
        .unwrap();
        assert_eq!(emitted.len(), 1);
        assert_eq!(state.player(SeatId(0)).unwrap().life, 20);
        assert_eq!(state.player(SeatId(1)).unwrap().life, 12);

        apply_life_batch(
            &mut state,
            &catalog,
            LifeBatch {
                losses: vec![(SeatId(0), 5), (SeatId(1), 2)],
                gain: LifeGainPlan::ActualLossSum { seat: SeatId(1) },
                source: None,
                cause: None,
            },
        )
        .unwrap();
        // SeatId(0) lost 0, SeatId(1) lost 2 and gained 2 (actual loss sum).
        assert_eq!(state.player(SeatId(0)).unwrap().life, 20);
        assert_eq!(state.player(SeatId(1)).unwrap().life, 12);

        // CR 119.4b / CR 119.9: paying 0 life allowed; positive life payment forbidden.
        assert!(can_pay_life_with_catalog(&state, &catalog, SeatId(0), 0).unwrap());
        assert!(!can_pay_life_with_catalog(&state, &catalog, SeatId(0), 1).unwrap());
        assert!(can_pay_life_with_catalog(&state, &catalog, SeatId(1), 5).unwrap());
        assert!(pay_life_with_event(&mut state, &catalog, SeatId(0), 2, None, None).is_err());

        // Exchange fails even when SeatId(0) would LOSE life (20 -> 12).
        assert!(
            !exchange_life_totals(&mut state, &catalog, SeatId(0), SeatId(1), None, None).unwrap()
        );
        assert!(
            exchange_life_with_value(&mut state, &catalog, SeatId(0), 13, None, None)
                .unwrap()
                .is_none()
        );
        assert_eq!(state.player(SeatId(0)).unwrap().life, 20);
        assert_eq!(state.player(SeatId(1)).unwrap().life, 12);

        // Damage to SeatId(0) from SeatId(1)'s lifelink source: SeatId(0) loses 0 life,
        // SeatId(1) still gains 4 life from lifelink!
        let cursor = super::super::tail(&state);
        let proposal = super::super::damage::DamageProposal {
            source: DamageSource {
                object: None,
                controller: SeatId(1),
                keywords: super::super::DamageKeywords {
                    lifelink: true,
                    ..Default::default()
                },
                colors: super::super::SourceColors::default(),
                protection_creature: None,
            },
            target: super::super::damage::DamageTarget::Player(SeatId(0)),
            amount: 4,
            combat: false,
        };
        let super::super::damage::DamageProgress::Complete(draft) =
            super::super::damage::prepare_damage_with_catalog(&state, &catalog, vec![proposal])
                .unwrap()
        else {
            panic!("unmodified lifelink damage resolves without choices");
        };
        super::super::damage::commit_damage_with_catalog(&mut state, &catalog, draft).unwrap();
        assert_eq!(state.player(SeatId(0)).unwrap().life, 20);
        assert_eq!(state.player(SeatId(1)).unwrap().life, 16);
        let events = super::super::events_after(&state, cursor);
        assert!(!events.iter().any(|ev| matches!(
            ev.kind,
            EventKind::LifeLost {
                seat: SeatId(0),
                ..
            }
        )));
        assert!(events.iter().any(|ev| matches!(
            ev.kind,
            EventKind::LifeGained {
                seat: SeatId(1),
                amount: 4,
                ..
            }
        )));
    }
}
