//! Runtime evaluation helpers for `ManaOutput::Scalar` dynamic mana amounts.
//!
//! Covers:
//! - `ScalarManaAmount::Quantity` over a fixed or choose-one color domain
//!   (source characteristics, turn-history metrics, controlled-creature
//!   aggregates including distinct power counts and other-creature maxima).
//! - `ScalarManaAmount::PaidSacrificeManaValue` read from the committed
//!   sacrifice departure receipt's sealed effective mana value (LKI), with a
//!   pre-commit live preview helper for atomic `pool_accepts` checks.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use crate::game::artifacts::activation::{
    ManaBundle, ManaColorDomain, ManaOutput, ScalarManaAmount, checked_scaled_mana_bundle,
};
use crate::game::artifacts::cost::{CostSlotId, ObjectCost, PaidObjectCost};
use crate::game::artifacts::selected_cost::SelectedOperation;
use crate::game::artifacts::{AbilityKind, ActivationResult, Catalog, ManaColor};
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::{Error, ErrorCode, ManaModeId};
use crate::host::EventsDomainsHost;

use super::{EventError, PaidDepartureKind, departure};

/// True when `output` derives its mana amount from a committed sacrifice cost's
/// pre-departure mana value.
pub fn is_paid_sacrifice_mana_output(output: &ManaOutput) -> bool {
    matches!(
        output,
        ManaOutput::Scalar {
            amount: ScalarManaAmount::PaidSacrificeManaValue,
            ..
        }
    )
}

/// Read the ordinary live battlefield, including continuous Defender changes.
pub fn live_allocation_amount(
    state: &State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    actor: SeatId,
    source: ObjectRef,
    amount: &ScalarManaAmount,
) -> Result<u32, Error> {
    if matches!(amount, ScalarManaAmount::SourcePowerCombination) {
        let facts = host
            .current_characteristics(state, catalog, source)?
            .ok_or_else(|| Error::new(ErrorCode::InvalidState, "Missing mana source characteristics"))?;
        return Ok(facts.power.and_then(|power| u32::try_from(power).ok()).unwrap_or(0));
    }
    if !matches!(amount, ScalarManaAmount::ControlledDefenderCombination) {
        return Err(Error::new(ErrorCode::InvalidArtifact, "Unknown live mana quantity"));
    }
    use crate::game::{artifacts::{CardType, ControllerRelation, Keyword, ObjectPredicate}, state::Zone};
    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::ContextController,
        types_all: vec![CardType::Creature],
        keywords_all: vec![Keyword::Defender],
        ..Default::default()
    };
    let objects = host.select_battlefield(state, catalog, &predicate,
        crate::game::layers::MatchContext { controller: actor, source: Some(source) })?;
    u32::try_from(objects.len()).map_err(|_| Error::new(ErrorCode::InvalidState, "Defender count overflows"))
}

/// Resolve a `ManaOutput::Scalar` into offered `(ManaModeId, ManaBundle)` modes
/// for an already-evaluated non-negative `count`.
pub fn scalar_mana_modes_for_count(
    output: &ManaOutput,
    count: u32,
    commander_colors: &[ManaColor],
) -> Result<Vec<(ManaModeId, ManaBundle)>, Error> {
    let ManaOutput::Scalar {
        amount: _,
        domain,
        per_unit,
    } = output
    else {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "scalar mana evaluation requires ManaOutput::Scalar",
        ));
    };
    output
        .validate()
        .map_err(|msg| Error::new(ErrorCode::InvalidArtifact, msg))?;
    if count == 0 {
        return Ok(vec![(ManaModeId::Zero, [0; 6])]);
    }
    let colors = domain
        .resolve_colors(commander_colors)
        .map_err(|msg| Error::new(ErrorCode::InvalidArtifact, msg))?;
    if colors.is_empty() {
        return Ok(vec![(ManaModeId::Zero, [0; 6])]);
    }
    if matches!(output, ManaOutput::Scalar {
        amount: ScalarManaAmount::BasicLandTypeCombination, ..
    }) && count > 1 {
        if count > 5 {
            return Err(Error::new(ErrorCode::InvalidState, "domain exceeds five land types"));
        }
        return crate::game::artifacts::mana_combination::expand_combination_bundles(count, &colors, false)
            .map(|bundles| bundles.into_iter().map(|bundle| (ManaModeId::Bundle(bundle), bundle)).collect())
            .map_err(|msg| Error::new(ErrorCode::InvalidArtifact, msg));
    }
    let mut modes = Vec::with_capacity(colors.len());
    for color in colors {
        let bundle = checked_scaled_mana_bundle(color, count, *per_unit)
            .map_err(|msg| Error::new(ErrorCode::InvalidArtifact, msg))?;
        modes.push((ManaModeId::Color(color), bundle));
    }
    Ok(modes)
}

fn resolve_commander_colors_for_domain(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    domain: &ManaColorDomain,
) -> Result<Vec<ManaColor>, Error> {
    match domain {
        ManaColorDomain::CommanderIdentity => {
            state.commander_colors(catalog, actor).map_err(Error::from)
        }
        ManaColorDomain::FixedColors(_) => Ok(Vec::new()),
        ManaColorDomain::QueryColors { .. } => Err(Error::unsupported(
            "mana.color_domain.query_colors",
            "scalar_mana",
            "live query mana color domain is not yet supported for scalar mana",
        )),
    }
}

/// Preview the modes produced by `PaidSacrificeManaValue` from a live,
/// not-yet-sacrificed candidate permanent so callers can enforce `pool_accepts`
/// atomically before committing supplemental costs.
pub fn preview_paid_sacrifice_mana_modes(
    state: &State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    actor: SeatId,
    chosen: ObjectRef,
    output: &ManaOutput,
) -> Result<Vec<(ManaModeId, ManaBundle)>, Error> {
    let ManaOutput::Scalar {
        amount: ScalarManaAmount::PaidSacrificeManaValue,
        domain,
        ..
    } = output
    else {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "preview requires ManaOutput::Scalar(PaidSacrificeManaValue)",
        ));
    };
    let card = state.object(chosen).map_err(|_| {
        Error::new(
            ErrorCode::InvalidState,
            "sacrifice mana candidate is no longer on the battlefield",
        )
    })?;
    if card.zone != Zone::Battlefield || card.controller != actor || card.phased_out {
        return Err(Error::new(
            ErrorCode::InvalidState,
            "sacrifice mana candidate must be a live controlled permanent",
        ));
    }
    let mana_value = match host.current_characteristics(state, catalog, chosen)? {
        Some(facts) if facts.mana_value.is_some() => facts.mana_value,
        _ => host.mana_value_of(state, catalog, chosen)?,
    }
    .ok_or_else(|| {
        Error::new(
            ErrorCode::InvalidState,
            "sacrifice mana candidate lacks an available mana value",
        )
    })?;
    let commander_colors = resolve_commander_colors_for_domain(state, catalog, actor, domain)?;
    scalar_mana_modes_for_count(output, mana_value, &commander_colors)
}

/// Evaluate `ManaOutput::Scalar(PaidSacrificeManaValue)` from the committed
/// supplemental sacrifice departure receipt (sealed LKI effective mana value).
pub fn scalar_mana_modes_with_paid(
    state: &State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    actor: SeatId,
    source: ObjectRef,
    ability_id: &str,
    output: &ManaOutput,
    paid_objects: &[PaidObjectCost],
) -> Result<Vec<(ManaModeId, ManaBundle)>, Error> {
    let ManaOutput::Scalar {
        amount: ScalarManaAmount::PaidSacrificeManaValue,
        domain,
        ..
    } = output
    else {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "paid sacrifice mana evaluation requires PaidSacrificeManaValue",
        ));
    };
    let definition_id = match state.object(source) {
        Ok(card) => card.definition.clone(),
        Err(_) => departure(state, source)
            .map(|receipt| receipt.before.definition.clone())
            .ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidState,
                    "paid sacrifice mana source definition is unavailable",
                )
            })?,
    };
    let definition = catalog.card(&definition_id).ok_or_else(|| {
        Error::new(
            ErrorCode::InvalidState,
            "paid sacrifice mana source is absent from catalog",
        )
    })?;
    let ability = definition
        .abilities
        .iter()
        .find(|ab| ab.id == ability_id)
        .ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidState,
                "paid sacrifice mana ability is absent from source definition",
            )
        })?;
    if !matches!(
        &ability.kind,
        AbilityKind::Activated { activation }
            if matches!(&activation.result, ActivationResult::Mana(_))
    ) {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "paid sacrifice mana ability must be an activated mana ability",
        ));
    }
    let cost_spec = ability.costs.as_ref().ok_or_else(|| {
        Error::new(
            ErrorCode::InvalidArtifact,
            "paid sacrifice mana ability lacks supplemental sacrifice cost",
        )
    })?;
    let mut sacrifice_slots = Vec::new();
    for (index, cost) in cost_spec.objects.iter().enumerate() {
        let is_sac = matches!(cost, ObjectCost::Sacrifice { .. })
            || matches!(
                cost,
                ObjectCost::Selected { term }
                    if term.operation == SelectedOperation::Sacrifice && term.count == 1
            );
        if is_sac {
            let slot = CostSlotId(u16::try_from(index).map_err(|_| {
                Error::new(ErrorCode::InvalidArtifact, "supplemental cost slot overflow")
            })?);
            let is_selected = matches!(cost, ObjectCost::Selected { .. });
            sacrifice_slots.push((slot, is_selected));
        }
    }
    let [(slot, is_selected)] = sacrifice_slots.as_slice() else {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "paid sacrifice mana requires exactly one single-object sacrifice cost slot",
        ));
    };
    let matched: Vec<&PaidObjectCost> = paid_objects
        .iter()
        .filter(|paid| paid.slot == *slot)
        .collect();
    let [paid] = matched.as_slice() else {
        return Err(Error::new(
            ErrorCode::InvalidState,
            "paid sacrifice mana lacks its exact committed sacrifice receipt",
        ));
    };
    if paid.tap_paid {
        return Err(Error::new(
            ErrorCode::InvalidState,
            "paid sacrifice mana receipt must not be marked tap-paid",
        ));
    }
    let receipt = if *is_selected {
        host.paid_selected_departure(
            state,
            paid.object,
            paid.departure_event,
            actor,
            ability_id,
            *slot,
            paid.occurrence,
            PaidDepartureKind::Sacrifice,
        )
    } else {
        host.paid_departure(
            state,
            paid.object,
            paid.departure_event,
            actor,
            ability_id,
            *slot,
            PaidDepartureKind::Sacrifice,
        )
    }
    .map_err(|err| match err {
        EventError::Unsupported(msg) => Error::new(ErrorCode::UnsupportedCapability, msg),
        _ => Error::new(ErrorCode::InvalidState, "invalid paid sacrifice receipt"),
    })?;
    if receipt.before.origin != Zone::Battlefield || receipt.before.controller != actor {
        return Err(Error::new(
            ErrorCode::InvalidState,
            "paid sacrifice mana object did not originate from the payer's battlefield",
        ));
    }
    let mana_value = match receipt.facts.effective.as_ref().and_then(|facts| facts.mana_value) {
        Some(mv) => Some(mv),
        None => host.mana_value_of(state, catalog, paid.object)?,
    }
    .ok_or_else(|| {
        Error::new(
            ErrorCode::InvalidState,
            "paid sacrifice mana lacks its pre-sacrifice mana value",
        )
    })?;
    let commander_colors = resolve_commander_colors_for_domain(state, catalog, actor, domain)?;
    scalar_mana_modes_for_count(output, mana_value, &commander_colors)
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::artifacts::quantity::{
        EffectiveStat, QueryDomain, QueryQuantity, QueryReduction, TurnMetric, ZoneScope,
    };
    use crate::game::artifacts::{CardType, ControllerRelation, ObjectPredicate};

    fn wubrg_domain() -> ManaColorDomain {
        ManaColorDomain::FixedColors(ManaColor::ALL[..5].to_vec())
    }

    #[test]
    fn domain_mana_combinations_expand_exactly_and_reject_wrong_domains() {
        let output = ManaOutput::Scalar {
            amount: ScalarManaAmount::BasicLandTypeCombination,
            domain: wubrg_domain(), per_unit: 1,
        };
        for (n, expected) in [(0,1), (1,5), (2,15), (3,35), (4,70), (5,126)] {
            let modes = scalar_mana_modes_for_count(&output, n, &[]).unwrap();
            assert_eq!(modes.len(), expected);
            let mut distinct = std::collections::BTreeSet::new();
            for (_, bundle) in modes {
                assert_eq!(bundle.iter().sum::<u32>(), n);
                assert_eq!(bundle[5], 0);
                assert!(distinct.insert(bundle));
            }
        }
        assert!(scalar_mana_modes_for_count(&output, 6, &[]).is_err());
        for (domain, per_unit) in [(ManaColorDomain::CommanderIdentity, 1), (wubrg_domain(), 2)] {
            assert!(ManaOutput::Scalar {
                amount: ScalarManaAmount::BasicLandTypeCombination,
                domain, per_unit,
            }.validate().is_err());
        }
    }

    #[test]
    fn scalar_fixed_single_color_scales_and_handles_zero() {
        let output = ManaOutput::Scalar {
            amount: ScalarManaAmount::Quantity {
                quantity: QueryQuantity {
                    domain: QueryDomain::SourceStat {
                        characteristic: EffectiveStat::Power,
                    },
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
            },
            domain: ManaColorDomain::FixedColors(vec![ManaColor::Green]),
            per_unit: 1,
        };
        assert!(!is_paid_sacrifice_mana_output(&output));
        assert_eq!(
            scalar_mana_modes_for_count(&output, 0, &[]).expect("zero count"),
            vec![(ManaModeId::Zero, [0; 6])]
        );
        assert_eq!(
            scalar_mana_modes_for_count(&output, 4, &[]).expect("power 4"),
            vec![(ManaModeId::Color(ManaColor::Green), [0, 0, 0, 0, 4, 0])]
        );
    }

    #[test]
    fn scalar_colorless_turn_history_and_choose_one_wubrg_modes() {
        let kydele = ManaOutput::Scalar {
            amount: ScalarManaAmount::Quantity {
                quantity: QueryQuantity {
                    domain: QueryDomain::TurnHistory(TurnMetric::CardsDrawn {
                        scope: ZoneScope::Controller,
                    }),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
            },
            domain: ManaColorDomain::FixedColors(vec![ManaColor::Colorless]),
            per_unit: 1,
        };
        assert_eq!(
            scalar_mana_modes_for_count(&kydele, 3, &[]).expect("3 drawn"),
            vec![(ManaModeId::Color(ManaColor::Colorless), [0, 0, 0, 0, 0, 3])]
        );

        let alchemist = ManaOutput::Scalar {
            amount: ScalarManaAmount::Quantity {
                quantity: QueryQuantity {
                    domain: QueryDomain::TurnHistory(TurnMetric::LifeGained {
                        scope: ZoneScope::Controller,
                    }),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
            },
            domain: wubrg_domain(),
            per_unit: 2,
        };
        assert_eq!(
            scalar_mana_modes_for_count(&alchemist, 0, &[]).expect("0 life gained"),
            vec![(ManaModeId::Zero, [0; 6])]
        );
        let modes = scalar_mana_modes_for_count(&alchemist, 3, &[]).expect("3 life gained * 2");
        assert_eq!(modes.len(), 5);
        assert_eq!(modes[0], (ManaModeId::Color(ManaColor::White), [6, 0, 0, 0, 0, 0]));
        assert_eq!(modes[1], (ManaModeId::Color(ManaColor::Blue), [0, 6, 0, 0, 0, 0]));
        assert_eq!(modes[2], (ManaModeId::Color(ManaColor::Black), [0, 0, 6, 0, 0, 0]));
        assert_eq!(modes[3], (ManaModeId::Color(ManaColor::Red), [0, 0, 0, 6, 0, 0]));
        assert_eq!(modes[4], (ManaModeId::Color(ManaColor::Green), [0, 0, 0, 0, 6, 0]));
    }

    #[test]
    fn scalar_distinct_power_and_other_toughness_outputs_validate_and_roundtrip() {
        let selvala = ManaOutput::Scalar {
            amount: ScalarManaAmount::Quantity {
                quantity: QueryQuantity {
                    domain: QueryDomain::Battlefield,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        types_all: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    },
                    reduction: QueryReduction::Distinct(EffectiveStat::Power),
                },
            },
            domain: wubrg_domain(),
            per_unit: 1,
        };
        assert!(selvala.validate().is_ok());
        assert!(selvala.requires_v6());
        assert!(!selvala.requires_color_domain_binding());
        assert!(selvala.quantity().is_some());
        let json = serde_json::to_string(&selvala).expect("serialize selvala");
        assert_eq!(serde_json::from_str::<ManaOutput>(&json).expect("deserialize"), selvala);

        let arbor = ManaOutput::Scalar {
            amount: ScalarManaAmount::Quantity {
                quantity: QueryQuantity {
                    domain: QueryDomain::Battlefield,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        exclude_source: true,
                        types_all: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    },
                    reduction: QueryReduction::Maximum(EffectiveStat::Toughness),
                },
            },
            domain: wubrg_domain(),
            per_unit: 1,
        };
        assert!(arbor.validate().is_ok());
        assert_eq!(arbor.per_unit(), Some(1));
    }

    #[test]
    fn scalar_paid_sacrifice_flag_and_validation_reject_bad_outputs() {
        let szeras = ManaOutput::Scalar {
            amount: ScalarManaAmount::PaidSacrificeManaValue,
            domain: ManaColorDomain::FixedColors(vec![ManaColor::Black]),
            per_unit: 1,
        };
        assert!(is_paid_sacrifice_mana_output(&szeras));
        assert!(szeras.validate().is_ok());
        assert!(szeras.quantity().is_none());
        assert_eq!(
            scalar_mana_modes_for_count(&szeras, 5, &[]).expect("mv 5"),
            vec![(ManaModeId::Color(ManaColor::Black), [0, 0, 5, 0, 0, 0])]
        );

        let zero_mult = ManaOutput::Scalar {
            amount: ScalarManaAmount::PaidSacrificeManaValue,
            domain: ManaColorDomain::FixedColors(vec![ManaColor::Black]),
            per_unit: 0,
        };
        assert!(zero_mult.validate().is_err());
        assert!(scalar_mana_modes_for_count(&zero_mult, 2, &[]).is_err());

        let overflow = ManaOutput::Scalar {
            amount: ScalarManaAmount::PaidSacrificeManaValue,
            domain: ManaColorDomain::FixedColors(vec![ManaColor::Black]),
            per_unit: 2,
        };
        assert!(scalar_mana_modes_for_count(&overflow, u32::MAX, &[]).is_err());

        let non_scalar = ManaOutput::FixedBundle([0, 0, 1, 0, 0, 0]);
        assert!(!is_paid_sacrifice_mana_output(&non_scalar));
        assert!(scalar_mana_modes_for_count(&non_scalar, 1, &[]).is_err());
    }
}
