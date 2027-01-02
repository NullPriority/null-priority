//! Source attribution for ordinary native mana and its exact reversible producer.

use np_card_program::artifacts::ManaSpendRestriction;
use np_game_types::{
    card::ManaColor,
    identity::{AbilityId, EventId, ObjectRef},
    turn::Step,
};
use serde::{Deserialize, Serialize};

use crate::core::{ManaPool, StateError};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ReversibleManaStamp {
    pub ability: AbilityId,
    pub turn_sequence: u64,
    pub step: Step,
    pub priority_epoch: u64,
    pub before_pool: ManaPool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub previous_activation_turn: Option<u64>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ManaRetention {
    EndOfCombat,
    EndOfTurn,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ManaClearBoundary {
    StepEnd,
    EndOfCombat,
    Cleanup,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ManaSourceLot {
    pub source: ObjectRef,
    pub bundle: ManaPool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub snow: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub production_event: Option<EventId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub restriction: Option<ManaSpendRestriction>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub reversible: Option<ReversibleManaStamp>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub retain_until: Option<ManaRetention>,
}

/// The actual portion taken from a tracked lot by a single final mana debit.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SpentManaPortion {
    pub source: ObjectRef,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub production_event: Option<EventId>,
    pub amounts: ManaPool,
}

/// Breakdown of attributed restricted mana by spend restriction tier.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RestrictedManaTiers {
    #[serde(default, skip_serializing_if = "is_empty_mana_pool")]
    pub creature_only: ManaPool,
    #[serde(default, skip_serializing_if = "is_empty_mana_pool")]
    pub nonartifact_prohibited: ManaPool,
    #[serde(default, skip_serializing_if = "is_empty_mana_pool")]
    pub spell_types_any: ManaPool,
    #[serde(default, skip_serializing_if = "is_empty_mana_pool")]
    pub any_of: ManaPool,
}

fn is_empty_mana_pool(pool: &ManaPool) -> bool {
    *pool == ManaPool::default()
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ManaConversionLot {
    pub production: EventId,
    pub before: ManaPool,
    pub after: ManaPool,
}

pub fn checked_add_mana_pool(
    mut base: ManaPool,
    delta: ManaPool,
    error: StateError,
) -> Result<ManaPool, StateError> {
    for (amount, more) in base.iter_mut().zip(delta) {
        *amount = amount.checked_add(more).ok_or_else(|| error.clone())?;
    }
    Ok(base)
}

pub fn mana_after_production(
    mut balance: ManaPool,
    additions: &[ManaSourceLot],
) -> Result<ManaPool, StateError> {
    for lot in additions {
        if lot.bundle == ManaPool::default() || lot.production_event.is_some() {
            return Err(StateError::InvalidMutation(
                "mana production requires a new nonzero unbound lot",
            ));
        }
        balance = checked_add_mana_pool(balance, lot.bundle, StateError::Limit("mana pool"))?;
    }
    Ok(balance)
}

/// Remove source attribution from the exact eligible tier in production order.
/// Unattributed ordinary mana has no lot to trim.
pub fn trim_lots(
    lots: &mut [ManaSourceLot],
    portions: &mut [ManaPool],
    mut spent: ManaPool,
    restricted: bool,
    snow: bool,
    permits: &dyn Fn(&ManaSpendRestriction) -> bool,
) {
    for (index, lot) in lots.iter_mut().enumerate().filter(|(_, lot)| {
        lot.restriction.is_some() == restricted
            && lot.restriction.as_ref().is_none_or(permits)
            && (!snow || (lot.snow && lot.production_event.is_some()))
    }) {
        let mut taken = ManaPool::default();
        for ((amount, remaining), units) in lot.bundle.iter_mut().zip(&mut spent).zip(&mut taken) {
            *units = (*amount).min(*remaining);
            *amount -= *units;
            *remaining -= *units;
        }
        if taken != ManaPool::default() {
            lot.reversible = None;
            if let Some(portion) = portions.get_mut(index) {
                for (paid, more) in portion.iter_mut().zip(taken) {
                    *paid += more;
                }
            }
        }
    }
}

pub fn restricted_mana_total(tiers: RestrictedManaTiers) -> Result<ManaPool, StateError> {
    let total = checked_add_mana_pool(
        tiers.creature_only,
        tiers.nonartifact_prohibited,
        StateError::InvalidSnapshot("restricted mana total overflow"),
    )?;
    let total = checked_add_mana_pool(
        total,
        tiers.spell_types_any,
        StateError::InvalidSnapshot("restricted mana total overflow"),
    )?;
    checked_add_mana_pool(
        total,
        tiers.any_of,
        StateError::InvalidSnapshot("restricted mana total overflow"),
    )
}

pub fn lot_retained_at(lot: &ManaSourceLot, boundary: ManaClearBoundary) -> bool {
    match (lot.retain_until, boundary) {
        (
            Some(ManaRetention::EndOfTurn),
            ManaClearBoundary::StepEnd | ManaClearBoundary::EndOfCombat,
        ) => true,
        (Some(ManaRetention::EndOfCombat), ManaClearBoundary::StepEnd) => true,
        _ => false,
    }
}

pub fn clear_mana_lots_with_rules(
    mana: &mut ManaPool,
    mana_lots: &mut Vec<ManaSourceLot>,
    boundary: ManaClearBoundary,
    keep: [bool; 6],
) -> Result<(), StateError> {
    if !keep.iter().any(|&retain| retain) {
        return clear_mana_lots_at_boundary(mana, mana_lots, boundary);
    }
    check_total(*mana, mana_lots.iter())?;
    let mut retained = [0_u32; 6];
    for lot in mana_lots.iter_mut() {
        lot.reversible = None;
        if lot_retained_at(lot, boundary) {
            retained = checked_add_mana_pool(
                retained,
                lot.bundle,
                StateError::InvalidSnapshot("retained mana total overflow"),
            )?;
        } else {
            // A static rule can preserve mana past its own retention window.
            lot.retain_until = None;
            for (amount, retain) in lot.bundle.iter_mut().zip(keep) {
                if !retain {
                    *amount = 0;
                }
            }
        }
    }
    mana_lots.retain(|lot| lot.bundle != [0; 6]);
    // Some ordinary mana carries no attribution. Preserve its actual balance
    // for retained colors, without adding attributed lots a second time.
    for (i, retain) in keep.into_iter().enumerate() {
        if !retain {
            mana[i] = retained[i];
        }
    }
    Ok(())
}

pub fn clear_mana_lots_at_boundary(
    mana: &mut ManaPool,
    mana_lots: &mut Vec<ManaSourceLot>,
    boundary: ManaClearBoundary,
) -> Result<(), StateError> {
    let mut retained_pool = ManaPool::default();
    for lot in mana_lots
        .iter()
        .filter(|lot| lot_retained_at(lot, boundary))
    {
        retained_pool = checked_add_mana_pool(
            retained_pool,
            lot.bundle,
            StateError::InvalidSnapshot("retained mana total overflow"),
        )?;
    }
    mana_lots.retain(|lot| lot_retained_at(lot, boundary));
    for lot in mana_lots.iter_mut() {
        lot.reversible = None;
    }
    *mana = retained_pool;
    Ok(())
}

pub fn recolor_mana(
    bundle: &mut ManaPool,
    keep: [bool; 6],
    color: ManaColor,
) -> Result<(), StateError> {
    let mut moved = 0u32;
    for (value, keep) in bundle.iter_mut().zip(keep) {
        if !keep {
            moved = moved
                .checked_add(std::mem::take(value))
                .ok_or(StateError::Limit("converted mana pool"))?;
        }
    }
    let output = &mut bundle[color.index()];
    *output = output
        .checked_add(moved)
        .ok_or(StateError::Limit("converted mana pool"))?;
    Ok(())
}

pub fn check_total<'a>(
    pool: ManaPool,
    lots: impl IntoIterator<Item = &'a ManaSourceLot>,
) -> Result<(), StateError> {
    unattributed_mana(pool, lots).map(|_| ())
}

pub fn unattributed_mana<'a>(
    pool: ManaPool,
    lots: impl IntoIterator<Item = &'a ManaSourceLot>,
) -> Result<ManaPool, StateError> {
    let mut remaining = pool;
    for lot in lots {
        for (left, amount) in remaining.iter_mut().zip(lot.bundle) {
            *left = left.checked_sub(amount).ok_or(StateError::InvalidSnapshot(
                "mana attribution exceeds the resource pool",
            ))?;
        }
    }
    Ok(remaining)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::core::ObjectId;

    fn test_lot(id: u64, bundle: ManaPool, retain_until: Option<ManaRetention>) -> ManaSourceLot {
        ManaSourceLot {
            source: ObjectRef {
                id: ObjectId(id),
                incarnation: 0,
            },
            bundle,
            snow: false,
            production_event: None,
            restriction: None,
            reversible: None,
            retain_until,
        }
    }

    #[test]
    fn restricted_mana_tiers_default_and_skip_empty_nonartifact_prohibited() {
        let empty = RestrictedManaTiers::default();
        let json = serde_json::to_string(&empty).expect("serialize empty tiers");
        assert_eq!(json, "{}");

        let from_legacy: RestrictedManaTiers =
            serde_json::from_str("{}").expect("deserialize legacy empty tiers");
        assert_eq!(from_legacy, empty);
        assert_eq!(from_legacy.nonartifact_prohibited, ManaPool::default());

        let populated = RestrictedManaTiers {
            creature_only: [0, 0, 0, 0, 1, 0],
            nonartifact_prohibited: [0, 0, 0, 0, 0, 2],
            spell_types_any: [0; 6],
            any_of: [0; 6],
        };
        let populated_json =
            serde_json::to_string(&populated).expect("serialize populated tiers");
        assert!(populated_json.contains("nonartifact_prohibited"));
        let round_trip: RestrictedManaTiers =
            serde_json::from_str(&populated_json).expect("deserialize populated tiers");
        assert_eq!(round_trip, populated);
    }

    #[test]
    fn mana_source_lot_retain_until_is_v6_backward_compatible() {
        let unretained = test_lot(1, [0, 0, 0, 1, 0, 0], None);
        let json = serde_json::to_string(&unretained).expect("serialize unretained lot");
        assert!(!json.contains("retain_until"));

        let legacy: ManaSourceLot =
            serde_json::from_str(&json).expect("deserialize legacy lot without retain_until");
        assert_eq!(legacy.retain_until, None);

        for retention in [ManaRetention::EndOfCombat, ManaRetention::EndOfTurn] {
            let lot = test_lot(2, [0, 0, 0, 2, 0, 0], Some(retention));
            let encoded = serde_json::to_string(&lot).expect("serialize retained lot");
            assert!(encoded.contains("retain_until"));
            let decoded: ManaSourceLot =
                serde_json::from_str(&encoded).expect("deserialize retained lot");
            assert_eq!(decoded, lot);
        }
    }

    #[test]
    fn static_retention_preserves_partial_lots_and_expires_with_source() {
        let mut mana = [2, 1, 0, 5, 0, 1];
        let mut lots = vec![
            test_lot(1, [2, 0, 0, 3, 0, 0], None),
            test_lot(2, [0, 1, 0, 1, 0, 0], Some(ManaRetention::EndOfTurn)),
        ];
        let red = [false, false, false, true, false, false];
        clear_mana_lots_with_rules(&mut mana, &mut lots, ManaClearBoundary::StepEnd, [true; 6])
            .unwrap();
        assert_eq!(mana, [2, 1, 0, 5, 0, 1]);
        clear_mana_lots_with_rules(&mut mana, &mut lots, ManaClearBoundary::EndOfCombat, red)
            .unwrap();
        assert_eq!(mana, [0, 1, 0, 5, 0, 0]);
        assert_eq!(lots[0].bundle, [0, 0, 0, 3, 0, 0]);
        assert_eq!(lots[1].retain_until, Some(ManaRetention::EndOfTurn));
        clear_mana_lots_with_rules(&mut mana, &mut lots, ManaClearBoundary::Cleanup, red).unwrap();
        assert_eq!(mana, [0, 0, 0, 5, 0, 0]);
        assert_eq!(lots[1].bundle, [0, 0, 0, 1, 0, 0]);
        assert_eq!(lots[1].retain_until, None);
        clear_mana_lots_with_rules(&mut mana, &mut lots, ManaClearBoundary::StepEnd, [false; 6])
            .unwrap();
        assert_eq!(mana, [0; 6]);
        assert!(lots.is_empty());
    }

    #[test]
    fn clear_mana_lots_at_boundary_respects_retention_windows() {
        let plain = [1, 0, 0, 0, 0, 0];
        let combat = [0, 0, 0, 2, 0, 0];
        let turn = [0, 0, 3, 0, 0, 0];

        let mut mana = [1, 0, 3, 2, 0, 0];
        let mut lots = vec![
            test_lot(1, plain, None),
            test_lot(2, combat, Some(ManaRetention::EndOfCombat)),
            test_lot(3, turn, Some(ManaRetention::EndOfTurn)),
        ];

        clear_mana_lots_at_boundary(&mut mana, &mut lots, ManaClearBoundary::StepEnd)
            .expect("step end clears only unretained mana");
        assert_eq!(mana, [0, 0, 3, 2, 0, 0]);
        assert_eq!(lots.len(), 2);
        assert_eq!(lots[0].retain_until, Some(ManaRetention::EndOfCombat));
        assert_eq!(lots[1].retain_until, Some(ManaRetention::EndOfTurn));

        clear_mana_lots_at_boundary(&mut mana, &mut lots, ManaClearBoundary::EndOfCombat)
            .expect("end of combat clears combat-retained mana");
        assert_eq!(mana, [0, 0, 3, 0, 0, 0]);
        assert_eq!(lots.len(), 1);
        assert_eq!(lots[0].retain_until, Some(ManaRetention::EndOfTurn));

        clear_mana_lots_at_boundary(&mut mana, &mut lots, ManaClearBoundary::Cleanup)
            .expect("cleanup clears all remaining mana");
        assert_eq!(mana, ManaPool::default());
        assert!(lots.is_empty());
    }

    #[test]
    fn trim_lots_debits_any_of_restricted_lot_without_orphan_attribution() {
        use np_game_types::card::CardType;
        let union = ManaSpendRestriction::AnyOf(vec![
            ManaSpendRestriction::SpellTypesAny(vec![CardType::Artifact]),
            ManaSpendRestriction::AbilityTypesAny(vec![CardType::Artifact]),
        ]);
        let mut lots = vec![ManaSourceLot {
            source: ObjectRef {
                id: ObjectId(7),
                incarnation: 0,
            },
            bundle: [0, 0, 0, 0, 0, 2],
            snow: false,
            production_event: None,
            restriction: Some(union),
            reversible: None,
            retain_until: None,
        }];
        let mut portions = vec![ManaPool::default()];
        trim_lots(
            &mut lots,
            &mut portions,
            [0, 0, 0, 0, 0, 2],
            true,
            false,
            &|_| true,
        );
        assert_eq!(lots[0].bundle, ManaPool::default());
        assert_eq!(portions[0], [0, 0, 0, 0, 0, 2]);
        assert!(check_total(ManaPool::default(), &lots).is_ok());
    }
}
