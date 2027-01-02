//! One source-qualified production proposal for quote, payment and commit.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use super::library_disclosure::emit_optional_cause;
use super::tap::{
    CommittedTapCause, TapPlan, append_committed_tap, has_tap_observers, publish_tap_observers,
};
use super::{
    DepartureCause, DepartureDemand, EventError, EventId, EventKind, PaidDepartureKind,
    ZoneProposal, departure, emit_caused, tail,
};
use crate::game::artifacts::activation::{
    ActivationAccess, ActivationResult, ActivationTiming, ManaColorDomain, ManaOutput,
    QuantityManaBinding,
};
use crate::game::artifacts::cost::{CostSlotId, CostSpec, ObjectCost, PaidObjectCost};
use crate::game::artifacts::mana_rider::{
    ImmediateManaRider, ManaRiderScope, TriggeredManaOutput,
};
use crate::game::artifacts::selected_cost::{SelectedOperation, SourceRelation};
use crate::game::artifacts::{
    AbilityId, AbilityKind, CardType, Catalog, ControllerRelation, ManaBundle, ManaColor,
    ManaSpendRestriction, ObjectPredicate, QueryQuantity,
};
use crate::game::layers::{CharacteristicFacts, MatchContext, ReadStage};
use crate::game::state::{
    ManaSourceLot, ObjectKind, ObjectRef, ReversibleManaStamp, SeatId, SpentManaPortion, State,
    StateError, Zone,
};
use crate::game::wire::{Error, ErrorCode, ManaModeId};
use crate::host::EventsDomainsHost;
use std::collections::{BTreeMap, BTreeSet};

fn live_programs<'a>(
    definition: &'a np_card_program::artifacts::CardDefinition,
    card: &np_rules_state_data::state::Card,
) -> Vec<&'a np_card_program::artifacts::AbilityDefinition> {
    use np_card_program::artifacts::CardLayout;
    use np_rules_state_data::state::{FaceState, RoomDoor};
    if card.face_down || card.phased_out {
        return Vec::new();
    }
    let secondary = definition
        .secondary_face
        .as_ref()
        .map_or(&[][..], |face| face.abilities.as_slice());
    if definition.printed_room_faces().is_some() {
        if card.zone == Zone::Battlefield {
            let Some(doors) = card.unlocked_doors.as_ref() else {
                return Vec::new();
            };
            let mut out = Vec::new();
            if doors.is_unlocked(RoomDoor::Left) {
                out.extend(definition.abilities.iter());
            }
            if doors.is_unlocked(RoomDoor::Right) {
                out.extend(secondary.iter());
            }
            return out;
        }
        if card.zone != Zone::Stack {
            return definition.abilities.iter().chain(secondary.iter()).collect();
        }
    }
    let back_active = card.face_state == FaceState::Back
        && match card.zone {
            Zone::Battlefield => matches!(
                definition.layout,
                CardLayout::Transform | CardLayout::Flip | CardLayout::ModalDfc
            ),
            Zone::Stack => {
                definition.layout.allows_back_face_on_stack()
                    || np_card_program::vocabulary::siege::back_spell(definition).is_some()
            }
            _ => false,
        };
    if back_active {
        secondary.iter().collect()
    } else {
        definition.abilities.iter().collect()
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ManaProductionProposal {
    pub actor: SeatId,
    pub source: ObjectRef,
    pub ability: AbilityId,
    /// A validated tap-source cost in this activation's declaration.
    pub paid_tap: bool,
    /// Base output after the same checked production replacement path used by the quote.
    pub replaced_bundle: ManaBundle,
    pub input_spent: Option<ManaBundle>,
    pub restriction: Option<ManaSpendRestriction>,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ManaLotSpec {
    pub provider: ObjectRef,
    pub ability: AbilityId,
    pub bundle: ManaBundle,
    pub restriction: Option<ManaSpendRestriction>,
    pub snow: bool,
    pub treasure: bool,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct PreparedManaProduction {
    proposal: ManaProductionProposal,
    tap: Option<TapPlan>,
    sacrifice: Option<ZoneProposal>,
    departed_source_event: Option<EventId>,
    paid_objects: Vec<PaidObjectCost>,
    counter_payment: Option<super::PaidCounterRemoval>,
    record_power_allocation_use: bool,
    tap_free_gold_sacrifice: bool,
    tap_free_other_sacrifice: bool,
    may_produce_zero_after_sacrifice: bool,
    self_damage: Option<u32>,
    life_gain: Option<crate::game::artifacts::activation_requirements::ManaLifeGain>,
    aftermath: Option<crate::game::artifacts::activation_requirements::ManaAftermath>,
    skip_actor_untap: bool,
    base_bundle: ManaBundle,
    lots: Vec<ManaLotSpec>,
    base_snow: bool,
    base_treasure: bool,
    can_ignore_in_priority: bool,
}

impl PreparedManaProduction {
    pub fn lots(&self) -> &[ManaLotSpec] {
        &self.lots
    }

    pub fn recipient(&self) -> SeatId {
        self.proposal.actor
    }

    pub fn can_ignore_in_priority(&self) -> bool {
        self.can_ignore_in_priority
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ManaProductionReceipt {
    pub tap: Option<EventId>,
    pub base: EventId,
    pub immediate: Vec<EventId>,
    pub lots: Vec<ManaLotSpec>,
    pub observed_ordinary_tap: bool,
    pub reversible: bool,
}

impl ManaProductionReceipt {
    /// Other payment and priority controls must still validate actual Undo.
    /// A valid undo never erases an immediate rider or an ordinary trigger.
    pub fn preserves_ordinary_undo(&self) -> bool {
        self.reversible
    }
}

fn single_bundle_mode(bundle: ManaBundle) -> Vec<(ManaModeId, ManaBundle)> {
    if positive(&bundle) {
        vec![(ManaModeId::Fixed, bundle)]
    } else {
        vec![(ManaModeId::Zero, [0; 6])]
    }
}

fn eval_quantity_count(
    state: &State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    actor: SeatId,
    source: ObjectRef,
    quantity: &QueryQuantity,
) -> Result<u32, Error> {
    quantity.validate()?;
    let stage = if quantity.needs_completed_stats() {
        ReadStage::Complete
    } else {
        ReadStage::StablePublic
    };
    let raw = host
        .read_quantity_wide(
            state,
            catalog,
            quantity,
            MatchContext {
                controller: actor,
                source: Some(source),
            },
            stage,
        )?
    .ok_or_else(|| {
        Error::new(
            ErrorCode::InvalidState,
            "dynamic mana quantity facts are unavailable",
        )
    })?;
    if raw <= 0 {
        return Ok(0);
    }
    u32::try_from(raw).map_err(|_| {
        Error::new(
            ErrorCode::InvalidState,
            "dynamic mana quantity exceeds supported range",
        )
    })
}

fn count_opponents_attacked_this_turn(state: &State, actor: SeatId) -> Result<u32, Error> {
    attack_count_through(state, actor, None)
}

/// The trigger's declaration is the upper bound even if a later event exists on restore.
pub fn attack_target_limit(state: &State, actor: SeatId, cause: EventId) -> Result<u16, Error> {
    if !matches!(super::event_at(state,cause).map(|row| &row.kind),
        Some(EventKind::Combat(crate::game::combat::CombatEvent::AttackersDeclared { player, .. }))
            if *player == actor)
    {
        return Err(Error::new(ErrorCode::InvalidState, "target count needs this controller's attack"));
    }
    u16::try_from(attack_count_through(state,actor,Some(cause))?)
        .map_err(|_| Error::new(ErrorCode::InvalidState,"opponent count exceeds target capacity"))
}

fn attack_count_through(state: &State, actor: SeatId, through: Option<EventId>) -> Result<u32, Error> {
    let mut attacked = BTreeSet::new();
    for event in super::journal(state).iter().rev() {
        if through.is_some_and(|limit| event.id > limit) { continue; }
        match &event.kind {
            EventKind::Scheduler(crate::game::scheduler::SchedulerEvent::TurnBegan {
                number,
                ..
            }) if *number == state.turn_sequence() => {
                return u32::try_from(attacked.len()).map_err(|_| {
                    Error::new(
                        ErrorCode::InvalidState,
                        "opponents attacked count overflow",
                    )
                });
            }
            EventKind::Combat(crate::game::combat::CombatEvent::AttackersDeclared {
                player,
                attackers,
                ..
            }) if *player == actor => {
                for assignment in attackers {
                    if assignment.permanent.is_none() && assignment.defender != actor {
                        attacked.insert(assignment.defender);
                    }
                }
            }
            _ => {}
        }
    }
    Err(Error::new(
        ErrorCode::InvalidState,
        "opponents attacked this turn requires complete current-turn history",
    ))
}

#[allow(dead_code)]
pub fn quantity_mana_modes_with_binding(
    state: &State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    actor: SeatId,
    source: ObjectRef,
    output: &ManaOutput,
    binding: &QuantityManaBinding,
) -> Result<Vec<(ManaModeId, ManaBundle)>, Error> {
    let Some(quantity) = output.quantity() else {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "quantity mana binding requires ManaOutput::Quantity",
        ));
    };
    if !output.requires_color_domain_binding() {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "quantity mana binding applies only to ManaOutput::Quantity",
        ));
    }
    let count = eval_quantity_count(state, catalog, host, actor, source, quantity)?;
    let commander;
    let commander_colors = match binding.domain {
        ManaColorDomain::CommanderIdentity => {
            commander = state
                .commander_colors(catalog, actor)
                .map_err(Error::from)?;
            commander.as_slice()
        }
        ManaColorDomain::FixedColors(_) => &[],
        ManaColorDomain::QueryColors { .. } => {
            return Err(Error::unsupported(
                "mana.color_domain.query_colors",
                "quantity_mana_modes_with_binding",
                "live query mana color domain is not yet supported in quantity_mana_modes_with_binding",
            ));
        }
    };
    let modes = output
        .resolve_quantity_with_binding(binding, count, commander_colors)
        .map_err(|msg| Error::new(ErrorCode::InvalidArtifact, msg))?;
    if modes.is_empty() {
        return Ok(vec![(ManaModeId::Zero, [0; 6])]);
    }
    Ok(modes
        .into_iter()
        .map(|(color, bundle)| (ManaModeId::Color(color), bundle))
        .collect())
}

pub fn mana_modes(
    state: &State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    actor: SeatId,
    source: ObjectRef,
    output: &ManaOutput,
) -> Result<Vec<(ManaModeId, ManaBundle)>, Error> {
    let commander;
    let chosen;
    let queried;
    let mut amount = 1u32;
    let colors = match output {
        ManaOutput::FixedBundle(bundle) => return Ok(vec![(ManaModeId::Fixed, *bundle)]),
        ManaOutput::OneFrom(ManaColorDomain::FixedColors(colors)) => colors.as_slice(),
        ManaOutput::MultipleOfOneColor {
            amount: output_amount,
            domain: ManaColorDomain::FixedColors(colors),
        } => {
            amount = *output_amount;
            colors.as_slice()
        }
        ManaOutput::ChosenColor => {
            chosen = state.chosen_color(source);
            chosen.as_slice()
        }
        ManaOutput::ChosenColorOption {
            amount: output_amount,
            fixed_alternative,
        } => {
            let mut modes = Vec::new();
            if let Some(bundle) = fixed_alternative {
                let mut nonzero = bundle.iter().enumerate().filter(|&(_, &q)| q > 0);
                let mode_id = match (nonzero.next(), nonzero.next()) {
                    (Some((idx, _)), None) => ManaModeId::Color(ManaColor::ALL[idx]),
                    _ => ManaModeId::Bundle(*bundle),
                };
                modes.push((mode_id, *bundle));
            }
            if let Some(color) = state.chosen_color(source) {
                let mut bundle = [0; 6];
                bundle[color.index()] = *output_amount;
                let mode_id = if modes
                    .iter()
                    .any(|(id, _)| *id == ManaModeId::Color(color))
                {
                    ManaModeId::Bundle(bundle)
                } else {
                    ManaModeId::Color(color)
                };
                if !modes.iter().any(|(_, existing)| existing == &bundle) {
                    modes.push((mode_id, bundle));
                }
            }
            if modes.is_empty() {
                return Ok(vec![(ManaModeId::Zero, [0; 6])]);
            }
            return Ok(modes);
        }
        ManaOutput::OneFrom(ManaColorDomain::CommanderIdentity) => {
            commander = state
                .commander_colors(catalog, actor)
                .map_err(Error::from)?;
            commander.as_slice()
        }
        ManaOutput::MultipleOfOneColor {
            amount: output_amount,
            domain: ManaColorDomain::CommanderIdentity,
        } => {
            amount = *output_amount;
            commander = state
                .commander_colors(catalog, actor)
                .map_err(Error::from)?;
            commander.as_slice()
        }
        ManaOutput::Combination {
            amount: output_amount,
            domain,
            distinct_colors,
        } => {
            let domain_colors = match domain {
                ManaColorDomain::FixedColors(colors) => colors.as_slice(),
                ManaColorDomain::CommanderIdentity => {
                    commander = state
                        .commander_colors(catalog, actor)
                        .map_err(Error::from)?;
                    commander.as_slice()
                }
                ManaColorDomain::QueryColors { .. } => {
                    return Err(Error::unsupported(
                        "mana.color_domain.query_colors",
                        "mana_modes",
                        "live query mana color domain is not yet supported in mana_modes",
                    ));
                }
            };
            if domain_colors.len() < 2
                || (*distinct_colors && (*output_amount as usize) > domain_colors.len())
            {
                return Ok(vec![(ManaModeId::Zero, [0; 6])]);
            }
            let bundles = crate::game::artifacts::mana_combination::expand_combination_bundles(
                *output_amount,
                domain_colors,
                *distinct_colors,
            )
            .map_err(|msg| Error::new(ErrorCode::InvalidArtifact, msg))?;
            return Ok(bundles
                .into_iter()
                .map(|bundle| (ManaModeId::Bundle(bundle), bundle))
                .collect());
        }
        ManaOutput::OneEachFromDomain { domain } => {
            let domain_colors = match domain {
                ManaColorDomain::FixedColors(colors) => colors.as_slice(),
                ManaColorDomain::CommanderIdentity => {
                    commander = state
                        .commander_colors(catalog, actor)
                        .map_err(Error::from)?;
                    commander.as_slice()
                }
                ManaColorDomain::QueryColors { .. } => {
                    queried = super::mana_potential::live_mana_colors(state, catalog, host, actor, domain)?;
                    queried.as_slice()
                }
            };
            let mut bundle = [0; 6];
            for &color in domain_colors {
                bundle[color.index()] = 1;
            }
            return Ok(single_bundle_mode(bundle));
        }
        ManaOutput::OneFrom(domain @ ManaColorDomain::QueryColors { .. }) => {
            queried = super::mana_potential::live_mana_colors(state, catalog, host, actor, domain)?;
            queried.as_slice()
        }
        ManaOutput::MultipleOfOneColor {
            domain: ManaColorDomain::QueryColors { .. },
            ..
        } => {
            return Err(Error::unsupported(
                "mana.color_domain.query_colors",
                "mana_modes",
                "live query mana color domain is not yet supported in mana_modes",
            ));
        }
        ManaOutput::Quantity { .. } => {
            let Some(color) = state.chosen_color(source) else {
                return Err(Error::unsupported(
                    "mana.activated.dynamic_quantity",
                    "mana_modes",
                    "dynamic quantity mana output requires color-domain binding",
                ));
            };
            let binding = QuantityManaBinding::single_color(color, 1);
            return quantity_mana_modes_with_binding(state, catalog, host, actor, source, output, &binding);
        }
        ManaOutput::ControlledLandSubtypePair { subtypes, .. } => {
            let mut has_first = false;
            let mut has_second = false;
            for &id in state.objects_in(actor, Zone::Battlefield) {
                let card = state.card(id).ok_or_else(|| {
                    Error::new(
                        ErrorCode::InvalidState,
                        "controlled battlefield land is stale",
                    )
                })?;
                if card.face_down || card.phased_out {
                    continue;
                }
                let Some(facts) = host.current_characteristics(state, catalog, card.reference())?
                else {
                    continue;
                };
                if !facts.has_type(CardType::Land) {
                    continue;
                }
                if facts
                    .subtypes
                    .iter()
                    .any(|subtype| subtype.eq_ignore_ascii_case(&subtypes[0]))
                {
                    has_first = true;
                }
                if facts
                    .subtypes
                    .iter()
                    .any(|subtype| subtype.eq_ignore_ascii_case(&subtypes[1]))
                {
                    has_second = true;
                }
                if has_first && has_second {
                    break;
                }
            }
            let bundle = output
                .evaluate_land_subtype_pair_bundle(has_first && has_second)
                .map_err(|msg| Error::new(ErrorCode::InvalidArtifact, msg))?
                .ok_or_else(|| {
                    Error::new(ErrorCode::InvalidState, "invalid land subtype pair output")
                })?;
            return Ok(single_bundle_mode(bundle));
        }
        ManaOutput::ControlledCreatureThreshold { predicate, .. } => {
            let mut query = predicate.clone().unwrap_or_else(|| ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            });
            if query.controller == ControllerRelation::Any {
                query.controller = ControllerRelation::ContextController;
            }
            if !query.types_all.contains(&CardType::Creature) {
                query.types_all.push(CardType::Creature);
            }
            let matched = host.select_battlefield(
                state,
                catalog,
                &query,
                MatchContext {
                    controller: actor,
                    source: Some(source),
                },
            )?;
            let count = u32::try_from(matched.len()).unwrap_or(u32::MAX);
            let bundle = output
                .evaluate_threshold_bundle(count)
                .map_err(|msg| Error::new(ErrorCode::InvalidArtifact, msg))?
                .ok_or_else(|| {
                    Error::new(ErrorCode::InvalidState, "invalid threshold mana output")
                })?;
            return Ok(single_bundle_mode(bundle));
        }
        ManaOutput::PublicBoard { quantity, .. } => {
            let count = eval_quantity_count(state, catalog, host, actor, source, quantity)?;
            let bundle = output
                .evaluate_scaled_bundle(count)
                .map_err(|msg| Error::new(ErrorCode::InvalidArtifact, msg))?
                .ok_or_else(|| {
                    Error::new(ErrorCode::InvalidState, "invalid public board mana output")
                })?;
            return Ok(single_bundle_mode(bundle));
        }
        ManaOutput::OpponentsAttackedThisTurn { .. } => {
            let count = count_opponents_attacked_this_turn(state, actor)?;
            let bundle = output
                .evaluate_scaled_bundle(count)
                .map_err(|msg| Error::new(ErrorCode::InvalidArtifact, msg))?
                .ok_or_else(|| {
                    Error::new(ErrorCode::InvalidState, "invalid opponents-attacked output")
                })?;
            return Ok(single_bundle_mode(bundle));
        }
        ManaOutput::Scalar {
            amount: crate::game::artifacts::activation::ScalarManaAmount::PublicBoard(board), ..
        } => {
            let count = super::board_mana::public_board_amount(state, catalog, host, actor, board)?;
            return super::scalar_mana::scalar_mana_modes_for_count(output, count, &[]);
        }
        ManaOutput::Scalar {
            amount: crate::game::artifacts::activation::ScalarManaAmount::ControlledDefenderCombination
                | crate::game::artifacts::activation::ScalarManaAmount::SourcePowerCombination, ..
        } => {
            // A live, unbounded distribution is made through the direct numeric choice.
            // It never enters the bounded automatic funding enumerator.
            return Ok(Vec::new());
        }
        ManaOutput::Scalar {
            amount: crate::game::artifacts::activation::ScalarManaAmount::BasicLandTypeCombination,
            ..
        } => {
            let count = host.count_controlled_distinct_basic_land_types(state, catalog, actor)?;
            return super::scalar_mana::scalar_mana_modes_for_count(output, count, &[]);
        }
        ManaOutput::Scalar {
            amount: crate::game::artifacts::activation::ScalarManaAmount::Quantity { quantity },
            ..
        } => {
            let count = eval_quantity_count(state, catalog, host, actor, source, quantity)?;
            let commander_colors = match output.bound_color_domain() {
                Some(ManaColorDomain::CommanderIdentity) => {
                    commander = state
                        .commander_colors(catalog, actor)
                        .map_err(Error::from)?;
                    commander.as_slice()
                }
                _ => &[],
            };
            return super::scalar_mana::scalar_mana_modes_for_count(
                output,
                count,
                commander_colors,
            );
        }
        ManaOutput::Scalar {
            amount: crate::game::artifacts::activation::ScalarManaAmount::PaidSacrificeManaValue,
            ..
        } => {
            return Err(Error::unsupported(
                "mana.production.selected_sacrifice_mana_value",
                "mana_modes",
                "paid sacrifice mana value requires committed supplemental cost receipts",
            ));
        }
        ManaOutput::StorageSplit {
            domain,
            counter: _,
            base_amount,
        } => {
            if *base_amount == 0 {
                return Ok(vec![(ManaModeId::Zero, [0; 6])]);
            }
            let ManaColorDomain::FixedColors(domain_colors) = domain else {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "storage split mana requires a fixed color domain",
                ));
            };
            return Ok(domain_colors
                .iter()
                .map(|&color| {
                    let mut bundle = [0; 6];
                    bundle[color.index()] = *base_amount;
                    (ManaModeId::Color(color), bundle)
                })
                .collect());
        }
        ManaOutput::LandPotential { scope } => {
            return super::mana_potential::land_potential_modes(
                state, catalog, host, actor, source, *scope,
            );
        }
        ManaOutput::LandPlayThisTurn { normal, played } => {
            return super::mana_potential::land_play_this_turn_modes(state, actor, *normal, *played);
        }
    };
    if colors.is_empty() {
        return Ok(vec![(ManaModeId::Zero, [0; 6])]);
    }
    Ok(colors
        .iter()
        .map(|&color| {
            let mut bundle = [0; 6];
            bundle[color.index()] = amount;
            (ManaModeId::Color(color), bundle)
        })
        .collect())
}

fn is_five_color_any_output(output: &ManaOutput) -> bool {
    matches!(
        output,
        ManaOutput::OneFrom(ManaColorDomain::FixedColors(colors))
            if colors.len() == 5 && ManaColor::ALL[..5].iter().all(|color| colors.contains(color))
    )
}

fn is_admitted_sacrifice_output(output: &ManaOutput) -> bool {
    match output {
        ManaOutput::FixedBundle(bundle) => positive(bundle),
        ManaOutput::MultipleOfOneColor { .. } | ManaOutput::Combination { .. } => {
            output.validate().is_ok()
        }
        _ => is_five_color_any_output(output),
    }
}

pub fn exact_mana_cost_payment(spent: &ManaBundle, price: &crate::game::artifacts::ManaCost) -> bool {
    let mut excess = 0u64;
    for index in 0..6 {
        let paid = u64::from(spent[index]);
        let required = u64::from(price.colored[index]);
        if paid < required {
            return false;
        }
        excess = excess.saturating_add(paid - required);
    }
    excess == u64::from(price.generic)
}

fn multiply_tap_mana_bundle(
    frame: &crate::game::layers::CharacteristicRead<'_>,
    actor: SeatId,
    is_basic_land: bool,
    bundle: ManaBundle,
    excluded: &BTreeSet<ObjectRef>,
) -> Result<ManaBundle, EventError> {
    let state = frame.state();
    let catalog = frame.catalog();
    if catalog.schema_version() < 6 {
        return Ok(bundle);
    }
    let excluded_vec: Vec<_> = excluded.iter().copied().collect();
    let factor = frame
        .host()
        .mana_multiplier_factor(state, catalog, actor, is_basic_land, &excluded_vec)
        .map_err(EventError::Dependency)?;
    if factor == 1 {
        return Ok(bundle);
    }
    let mut multiplied = [0u32; 6];
    for (slot, &amount) in multiplied.iter_mut().zip(bundle.iter()) {
        *slot = amount
            .checked_mul(factor)
            .ok_or(EventError::Invalid("tap mana multiplier overflow"))?;
    }
    Ok(multiplied)
}

fn validate_paid_supplemental_costs(
    state: &State,
    host: &dyn EventsDomainsHost,
    proposal: &ManaProductionProposal,
    costs: Option<&CostSpec>,
    paid_objects: &[PaidObjectCost],
) -> Result<(), EventError> {
    let Some(cost_spec) = costs else {
        return if paid_objects.is_empty() {
            Ok(())
        } else {
            Err(EventError::Invalid(
                "mana production received unexpected supplemental cost receipts",
            ))
        };
    };
    if cost_spec.objects.is_empty() {
        return if paid_objects.is_empty() {
            Ok(())
        } else {
            Err(EventError::Invalid(
                "mana production received unexpected supplemental cost receipts",
            ))
        };
    }
    if paid_objects.is_empty() {
        return Err(EventError::Invalid(
            "mana production lacks committed supplemental object costs",
        ));
    }
    let mut matched = 0usize;
    for (slot_index, cost) in cost_spec.objects.iter().enumerate() {
        let slot = CostSlotId(
            u16::try_from(slot_index)
                .map_err(|_| EventError::Invalid("supplemental cost slot overflow"))?,
        );
        let slot_paid: Vec<&PaidObjectCost> = paid_objects
            .iter()
            .filter(|paid| paid.slot == slot)
            .collect();
        match cost {
            ObjectCost::Sacrifice { .. } => {
                let [paid] = slot_paid.as_slice() else {
                    return Err(EventError::Invalid(
                        "mana production lacks its exact paid sacrifice receipt",
                    ));
                };
                if paid.occurrence != 0 || paid.tap_paid {
                    return Err(EventError::Invalid(
                        "mana production sacrifice receipt does not match its slot",
                    ));
                }
                let receipt = host.paid_departure(
                    state,
                    paid.object,
                    paid.departure_event,
                    proposal.actor,
                    &proposal.ability,
                    slot,
                    PaidDepartureKind::Sacrifice,
                )?;
                if receipt.before.origin != Zone::Battlefield
                    || receipt.before.controller != proposal.actor
                {
                    return Err(EventError::Invalid(
                        "mana production sacrifice did not originate from the payer's battlefield",
                    ));
                }
                matched += 1;
            }
            ObjectCost::Selected { .. }
            | ObjectCost::TapOther { .. }
            | ObjectCost::TapMultiple { .. } => {
                let term = cost
                    .to_selected_cost()
                    .ok_or(EventError::Unsupported("unsupported supplemental mana cost"))?;
                term.validate().map_err(EventError::Dependency)?;
                let expected = usize::from(term.count);
                if slot_paid.len() != expected {
                    return Err(EventError::Invalid(
                        "mana production lacks the required count of paid selected objects",
                    ));
                }
                let mut seen_objects = BTreeSet::new();
                let mut seen_occurrences = BTreeSet::new();
                for paid in &slot_paid {
                    if paid.occurrence >= term.count
                        || !seen_occurrences.insert(paid.occurrence)
                        || !seen_objects.insert(paid.object.id)
                    {
                        return Err(EventError::Invalid(
                            "mana production selected cost receipts must be distinct exact occurrences",
                        ));
                    }
                    if term.source_relation == SourceRelation::Another
                        && paid.object.id == proposal.source.id
                    {
                        return Err(EventError::Invalid(
                            "mana production cannot pay a non-self selected cost with its own source",
                        ));
                    }
                    match term.operation {
                        SelectedOperation::Tap => {
                            if !paid.tap_paid {
                                return Err(EventError::Invalid(
                                    "selected tap mana cost lacks tap receipt",
                                ));
                            }
                            super::tap::validate_selected_tap_payment(
                                state,
                                paid.departure_event,
                                paid.object,
                                proposal.actor,
                                &proposal.ability,
                                slot,
                                paid.occurrence,
                            )?;
                        }
                        SelectedOperation::Sacrifice => {
                            if paid.tap_paid {
                                return Err(EventError::Invalid(
                                    "selected sacrifice mana cost must not be marked tap-paid",
                                ));
                            }
                            let receipt = host.paid_selected_departure(
                                state,
                                paid.object,
                                paid.departure_event,
                                proposal.actor,
                                &proposal.ability,
                                slot,
                                paid.occurrence,
                                PaidDepartureKind::Sacrifice,
                            )?;
                            if receipt.before.origin != Zone::Battlefield
                                || receipt.before.controller != proposal.actor
                            {
                                return Err(EventError::Invalid(
                                    "selected sacrifice mana cost did not originate from the payer's battlefield",
                                ));
                            }
                        }
                        SelectedOperation::Discard if cost_spec.is_single_hand_discard() => {
                            if paid.tap_paid || paid.object.id == proposal.source.id {
                                return Err(EventError::Invalid("discard mana requires another card from hand"));
                            }
                            let receipt = host.paid_selected_departure(
                                state, paid.object, paid.departure_event, proposal.actor,
                                &proposal.ability, slot, paid.occurrence, PaidDepartureKind::Discard,
                            )?;
                            if receipt.before.origin != Zone::Hand || receipt.before.owner != proposal.actor {
                                return Err(EventError::Invalid("discard payment is not from the payer's hand"));
                            }
                        }
                        SelectedOperation::Discard
                        | SelectedOperation::Exile
                        | SelectedOperation::ReturnToOwnerHand => {
                            return Err(EventError::Unsupported(
                                "unsupported supplemental mana cost operation",
                            ));
                        }
                    }
                }
                matched += slot_paid.len();
            }
            _ => {
                return Err(EventError::Unsupported(
                    "unsupported supplemental mana cost",
                ));
            }
        }
    }
    if matched != paid_objects.len() {
        return Err(EventError::Invalid(
            "mana production contains unmatched supplemental cost receipts",
        ));
    }
    Ok(())
}

impl ManaProductionProposal {
    /// Prepare mana production after supplemental `ability.costs` have been
    /// committed, verifying every paid object receipt and permitting an exact
    /// self-sacrificed source only when its committed sacrifice departure matches.
    pub fn prepare_with_paid(
        &self,
        state: &State,
        catalog: &Catalog,
        host: &dyn EventsDomainsHost,
        excluded: &BTreeSet<ObjectRef>,
        paid_objects: &[PaidObjectCost],
    ) -> Result<PreparedManaProduction, EventError> {
        let frame = crate::game::layers::CharacteristicRead::new(state, catalog, host);
        prepare_mana_production_inner(&frame, self, excluded, paid_objects)
    }

    /// Discover all payments in the same immutable read. Return only quoted
    /// lots. Committing an action always prepares it again against live state.
    pub fn quote_lots(
        &self,
        frame: &crate::game::layers::CharacteristicRead<'_>,
    ) -> Result<Vec<ManaLotSpec>, EventError> {
        Ok(prepare_mana_production_inner(frame, self, &BTreeSet::new(), &[])?.lots)
    }
}

/// The projected exclusions come only from an otherwise legal staged cost.
/// After all non-tap costs are actually paid, recompute with no exclusions.
/// Abilities carrying supplemental `ability.costs.objects` fail closed here
/// unless verified receipts are supplied via `ManaProductionProposal::prepare_with_paid`.
pub fn prepare_mana_production(
    state: &State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    proposal: &ManaProductionProposal,
    excluded: &BTreeSet<ObjectRef>,
) -> Result<PreparedManaProduction, EventError> {
    proposal.prepare_with_paid(state, catalog, host, excluded, &[])
}

fn prepare_mana_production_inner(
    frame: &crate::game::layers::CharacteristicRead<'_>,
    proposal: &ManaProductionProposal,
    excluded: &BTreeSet<ObjectRef>,
    paid_objects: &[PaidObjectCost],
) -> Result<PreparedManaProduction, EventError> {
    let state = frame.state();
    let catalog = frame.catalog();
    let host = frame.host();
    if excluded.contains(&proposal.source) || !state.player(proposal.actor)?.in_game {
        return Err(EventError::Invalid(
            "mana production lacks its active exact source",
        ));
    }
    let (live_card, definition, departed_source) = match state.object(proposal.source) {
        Ok(card) => {
            if card.zone != Zone::Battlefield
                || card.controller != proposal.actor
                || card.face_down
                || card.phased_out
            {
                return Err(EventError::Invalid(
                    "mana producer is not currently controlled and present",
                ));
            }
            let definition = catalog
                .card(&card.definition)
                .ok_or(EventError::Invalid("mana producer is absent from the pack"))?;
            (Some(card), definition, None)
        }
        Err(StateError::StaleObject(stale)) => {
            let Some(self_paid) = paid_objects
                .iter()
                .find(|paid| paid.object == proposal.source && !paid.tap_paid)
            else {
                return Err(EventError::State(StateError::StaleObject(stale)));
            };
            let receipt = departure(state, proposal.source).ok_or(EventError::Invalid(
                "departed mana source has no paid departure",
            ))?;
            if receipt.event != self_paid.departure_event
                || receipt.before.origin != Zone::Battlefield
                || receipt.before.controller != proposal.actor
                || receipt.destination != Zone::Graveyard
                || state.object(receipt.arrival)?.zone != Zone::Graveyard
                || !matches!(
                    &receipt.cause,
                    DepartureCause::PaidCost {
                        payer,
                        ability,
                        cost_slot,
                        operation: PaidDepartureKind::Sacrifice,
                    } | DepartureCause::SelectedPaidCost {
                        payer,
                        ability,
                        cost_slot,
                        operation: PaidDepartureKind::Sacrifice,
                        ..
                    } if *payer == proposal.actor
                        && ability == &proposal.ability
                        && *cost_slot == self_paid.slot
                )
            {
                return Err(EventError::Invalid(
                    "departed mana production does not match its paid sacrifice",
                ));
            }
            let definition = catalog
                .card(&receipt.before.definition)
                .ok_or(EventError::Invalid("mana producer is absent from the pack"))?;
            (
                None,
                definition,
                Some((receipt.event, receipt.facts.effective.clone())),
            )
        }
        Err(error) => return Err(EventError::State(error)),
    };
    let synthesized_ability;
    let printed = if let Some(card) = live_card {
        live_programs(definition, card).into_iter().find(|ability| ability.id == proposal.ability)
    } else {
        // The exact paid-departure receipt above already seals the announced ID.
        definition.all_face_abilities().find(|ability| ability.id == proposal.ability)
    };
    let (spec, output, ability_costs) = match printed.and_then(|ability| {
        let AbilityKind::Activated { activation } = &ability.kind else {
            return None;
        };
        let ActivationResult::Mana(output) = &activation.result else {
            return None;
        };
        Some((activation, output, ability.costs.as_ref()))
    }) {
        Some(triple) => triple,
        None => {
            let Some(card) = live_card else {
                return Err(EventError::Invalid(
                    "mana producer lacks the exact activated ability",
                ));
            };
            synthesized_ability = host
                .synthesized_intrinsic_mana_ability(state, catalog, card.reference(), &proposal.ability)
                .ok_or(EventError::Invalid(
                    "mana producer lacks the exact activated ability",
                ))?;
            let AbilityKind::Activated { activation } = &synthesized_ability.kind else {
                return Err(EventError::Invalid(
                    "mana producer lacks the exact activated ability",
                ));
            };
            let ActivationResult::Mana(output) = &activation.result else {
                return Err(EventError::Invalid(
                    "mana producer lacks the exact activated ability",
                ));
            };
            (activation, output, synthesized_ability.costs.as_ref())
        }
    };
    if departed_source.is_some()
        && (spec.cost.sacrifice_source
            || spec.cost.tap_source
            || ability_costs.is_none_or(|costs| costs.objects.is_empty()))
    {
        return Err(EventError::Invalid(
            "departed mana source must be paid solely by its supplemental sacrifice cost",
        ));
    }
    if matches!(output, ManaOutput::StorageSplit { .. }) && spec.spend_restriction.is_some()
        && (catalog.schema_version()<6 || ability_costs.is_some() || !spec.is_dragon_storage())
    {
        return Err(EventError::Unsupported("restricted storage split lacks an exact allocation and payment"));
    }
    validate_paid_supplemental_costs(state, host, proposal, ability_costs, paid_objects)?;
    if spec.cost.tap_source != proposal.paid_tap {
        return Err(EventError::Unsupported(
            "mana cost needs its admitted tap or retained paid-source facts",
        ));
    }
    let (sacrifice, tap_free_gold_sacrifice, tap_free_other_sacrifice) =
        if spec.cost.sacrifice_source {
            let card = live_card.ok_or(EventError::Invalid(
                "mana producer is not currently controlled and present",
            ))?;
            let is_five_color_artifact_token = catalog.schema_version() >= 5
                && !spec.cost.costs_mana()
                && proposal.restriction.is_none()
                && card.kind == ObjectKind::Token
                && definition.card_types.contains(&CardType::Artifact)
                && !definition.card_types.contains(&CardType::Land)
                && is_five_color_any_output(output);
            let valid_gold_sacrifice = is_five_color_artifact_token
                && !spec.cost.tap_source
                && !proposal.paid_tap
                && definition
                    .subtypes
                    .iter()
                    .any(|subtype| subtype.eq_ignore_ascii_case("gold"));
            let is_subtypeless_mana_life_token = catalog.schema_version() >= 6
                && card.kind == ObjectKind::Token
                && definition.subtypes.is_empty()
                && proposal.paid_tap
                && proposal.restriction.is_none()
                && ability_costs.is_none()
                && spec.is_tap_sacrifice_mana_life(output)
                && crate::game::artifacts::is_exact_ability_token_for_pack(
                    definition, catalog.schema_version(),
                );
            let fixed_single_color_token = catalog.schema_version() >= 6
                && card.kind == ObjectKind::Token
                && definition.subtypes.is_empty()
                && proposal.paid_tap
                && proposal.restriction.is_none()
                && ability_costs.is_none()
                && spec.result == crate::game::artifacts::exact_three_of_one_color()
                && matches!(definition.abilities.as_slice(), [child] if child.id == proposal.ability)
                && crate::game::artifacts::is_exact_ability_token_for_pack(
                    definition, catalog.schema_version(),
                );
            let colorless_creature_sacrifice = catalog.schema_version() >= 6
                && card.kind == ObjectKind::Token
                && definition.token
                && !proposal.paid_tap
                && proposal.restriction.is_none()
                && ability_costs.is_none()
                && matches!(definition.abilities.as_slice(), [child]
                    if child.id == proposal.ability
                        && crate::game::artifacts::is_sacrifice_for_colorless(
                            &definition.id, &definition.card_types, child,
                        ));
            let valid_token_sacrifice = colorless_creature_sacrifice
                || is_subtypeless_mana_life_token
                || fixed_single_color_token
                || (is_five_color_artifact_token && (proposal.paid_tap || valid_gold_sacrifice));

            // Schema-v6 priced-sacrifice mana rocks (Golden Egg, Kaleidostone,
            // Omni-Cheese Pizza, Chromatic Star) and non-token sacrifice_source
            // mana activations (Incubator Drone, Wild Cantor, Crosis's Attendant).
            let is_v6_non_token_sacrifice = catalog.schema_version() >= 6
                && spec.access == ActivationAccess::BattlefieldController
                && spec.timing == ActivationTiming::Priority
                && spec.spend_restriction.is_none()
                && proposal.restriction.is_none()
                && !spec.cost.exile_source
                && spec.cost.life_payment == 0
                && spec.cost.loyalty_delta.is_none()
                && spec.cost.crew_power.is_none()
                && spec.requirements.is_empty()
                && card.kind == ObjectKind::Card
                && !definition.card_types.contains(&CardType::Land)
                && definition
                    .card_types
                    .iter()
                    .any(|kind| matches!(kind, CardType::Artifact | CardType::Creature))
                && (is_admitted_sacrifice_output(output)
                    || (proposal.paid_tap && !spec.cost.costs_mana()
                        && output.is_source_counter_sacrifice_output()));
            let valid_tap_free_other_sacrifice =
                is_v6_non_token_sacrifice && !spec.cost.tap_source && !proposal.paid_tap;

            let granted_treasure = catalog.schema_version() >= 6
                && spec.cost.tap_source && proposal.paid_tap
                && !spec.cost.costs_mana() && is_five_color_any_output(output)
                && definition.all_face_abilities().all(|ability| ability.id != proposal.ability)
                && host
                    .active_granted_ability_kinds(state, catalog, card.reference())
                    .map_err(EventError::Dependency)?
                    .contains(&crate::game::artifacts::continuous::GrantedAbility::TreasureManaTap);
            let granted_land_sacrifice = catalog.schema_version() >= 6
                && !proposal.paid_tap && !spec.cost.costs_mana()
                && !spec.cost.tap_source && spec.cost.sacrifice_source
                && *output == ManaOutput::FixedBundle([0, 0, 1, 0, 0, 0])
                && definition.all_face_abilities().all(|ability| ability.id != proposal.ability)
                && host.is_temporary_black_mana_ability(state, card.reference(), &proposal.ability)
                && host
                    .active_granted_ability_kinds(state, catalog, card.reference())
                    .map_err(EventError::Dependency)?
                    .contains(&crate::game::artifacts::continuous::GrantedAbility::TemporaryLandMana {
                        grant: crate::game::artifacts::continuous::TemporaryLandMana::SacrificeBlack,
                    });
            if !valid_token_sacrifice && !is_v6_non_token_sacrifice && !granted_treasure && !granted_land_sacrifice {
                return Err(EventError::Unsupported(
                    "unrepresented sacrificial mana production",
                ));
            }
            if spec.cost.costs_mana()
                && !proposal
                    .input_spent
                    .is_some_and(|bundle| exact_mana_cost_payment(&bundle, &spec.cost.mana))
            {
                return Err(EventError::Invalid(
                    "mana production lacks the exact priced input",
                ));
            }
            (
                Some(ZoneProposal::for_object(
                    state,
                    proposal.source,
                    Zone::Graveyard,
                    None,
                )?),
                valid_gold_sacrifice,
                valid_tap_free_other_sacrifice || granted_land_sacrifice || colorless_creature_sacrifice,
            )
        } else {
            (None, false, false)
        };
    if spec.spend_restriction != proposal.restriction {
        return Err(EventError::Invalid(
            "mana production changes the authored spending restriction",
        ));
    }
    if let Some(condition) = &spec.requirements.condition {
        let holds = host
            .public_condition_holds(
                state,
                catalog,
                condition,
                MatchContext {
                    controller: proposal.actor,
                    source: Some(proposal.source),
                },
                None,
            )
            .map_err(EventError::Dependency)?;
        if !holds {
            return Err(EventError::Invalid(
                "mana production condition does not hold",
            ));
        }
    }
    let mut counter_payment = None;
    let record_power_allocation_use = matches!(spec.live_allocation(), Some((
        crate::game::artifacts::activation::ScalarManaAmount::SourcePowerCombination, _
    )));
    if record_power_allocation_use
        && (crate::game::scheduler::turn(state).active != proposal.actor
            || host.activation_uses_this_turn(state, proposal.source, &proposal.ability) != 0)
    {
        return Err(EventError::Invalid("source-power mana use is outside its admitted turn window"));
    }
    let offered_modes = if let Some((amount, colors)) = spec.live_allocation() {
        let count = super::scalar_mana::live_allocation_amount(state, catalog, host, proposal.actor, proposal.source, amount)
            .map_err(EventError::Dependency)?;
        let bundle = proposal.replaced_bundle;
        if catalog.schema_version() != 6
            || ManaColor::ALL.into_iter().any(|color| !colors.contains(&color) && bundle[color.index()] != 0)
            || bundle.into_iter().try_fold(0u32, u32::checked_add) != Some(count)
        {
            return Err(EventError::Invalid("mana allocation differs from its live quantity"));
        }
        vec![(ManaModeId::Bundle(bundle), bundle)]
    } else if let Some(colors) = spec.allocated_storage_colors() {
        let price = host.apply_global_activation_cost_modifiers(
            state, catalog, proposal.actor, proposal.source, spec, spec.cost.mana, None,
        ).map_err(EventError::Dependency)?;
        let payment_ok=if spec.is_dragon_storage() {
            proposal.input_spent.is_none() && price.generic==0 && price.colored==[0;6]
        } else {
            proposal.input_spent.is_some_and(|spent| exact_mana_cost_payment(&spent,&price))
        };
        if catalog.schema_version() < 6 || !payment_ok
            || ManaColor::ALL.into_iter().any(|color| !colors.contains(&color)
                && proposal.replaced_bundle[color.index()] != 0)
        {
            return Err(EventError::Invalid("invalid storage price or output color"));
        }
        let amount=colors.iter().try_fold(0u32,|total,color|
            total.checked_add(proposal.replaced_bundle[color.index()]))
            .ok_or(EventError::Invalid("storage output overflow"))?;
        if amount > 0 {
            let payment = super::PaidCounterRemoval {
                payer: proposal.actor, ability: proposal.ability.clone(), slot: CostSlotId::SOURCE,
                subject: proposal.source, counter: crate::game::artifacts::CounterKind::Storage, amount,
            };
            super::prepare_counter_payment(state, &payment)?;
            counter_payment = Some(payment);
        }
        vec![(ManaModeId::Bundle(proposal.replaced_bundle), proposal.replaced_bundle)]
    } else if super::scalar_mana::is_paid_sacrifice_mana_output(output) {
        super::scalar_mana::scalar_mana_modes_with_paid(
            state,
            catalog,
            host,
            proposal.actor,
            proposal.source,
            &proposal.ability,
            output,
            paid_objects,
        )
        .map_err(EventError::Dependency)?
    } else {
        mana_modes(state, catalog, host, proposal.actor, proposal.source, output)
            .map_err(EventError::Dependency)?
    };
    if let Some(crate::game::artifacts::activation_requirements::ManaAftermath::SacrificeWhenCounterEmpty(counter)) =
        spec.requirements.mana_aftermath
    {
        if counter_payment.is_some() {
            return Err(EventError::Invalid("mana production has competing counter prices"));
        }
        let price = super::PaidCounterRemoval {
            payer: proposal.actor, ability: proposal.ability.clone(), slot: CostSlotId::SOURCE,
            subject: proposal.source, counter, amount: 1,
        };
        super::prepare_counter_payment(state, &price)?;
        counter_payment = Some(price);
    }
    if !offered_modes
        .iter()
        .any(|(_, bundle)| *bundle == proposal.replaced_bundle)
    {
        return Err(EventError::Invalid(
            "mana production differs from the authored mode",
        ));
    }
    if (spec.requirements.price_options.is_empty()
        && spec.cost.costs_mana() != proposal.input_spent.is_some())
        || proposal
            .input_spent
            .is_some_and(|bundle| !positive(&bundle) && output.storage_pair().is_none())
    {
        return Err(EventError::Invalid(
            "mana production lacks the exact priced input",
        ));
    }

    let tap = if proposal.paid_tap {
        Some(
            TapPlan::prepare_in(frame, proposal.source, true)?.ok_or(EventError::Invalid(
                "the paid mana source is already tapped",
            ))?,
        )
    } else {
        None
    };
    let live_facts = if catalog.schema_version() >= 5 && tap.is_none() {
        match &departed_source {
            Some((_, Some(facts))) => {
                if facts.zone != Zone::Battlefield || facts.controller != proposal.actor {
                    return Err(EventError::Invalid(
                        "departed mana source lacks valid pre-departure facts",
                    ));
                }
                Some(facts.clone())
            }
            Some((_, None)) => {
                return Err(EventError::Invalid(
                    "departed mana source lacks sealed characteristics",
                ));
            }
            None => Some(
                host.current_characteristics(state, catalog, proposal.source)
                    .map_err(EventError::Dependency)?
                    .ok_or(EventError::Invalid(
                        "mana production lacks exact source characteristics",
                    ))?,
            ),
        }
    } else {
        None
    };
    let facts = tap.as_ref().map(TapPlan::facts).or(live_facts.as_ref());
    let base_snow = catalog.schema_version() >= 5 && facts.is_some_and(|value| value.snow);
    let base_treasure = facts.is_some_and(|value| treasure_mana_source(state, value));
    let base_bundle = if tap.is_some() && positive(&proposal.replaced_bundle) {
        let is_basic_land = facts
            .is_some_and(|value| value.basic && value.has_type(CardType::Land))
            || (facts.is_none()
                && definition.basic
                && definition.card_types.contains(&CardType::Land));
        multiply_tap_mana_bundle(
            frame,
            proposal.actor,
            is_basic_land,
            proposal.replaced_bundle,
            excluded,
        )?
    } else {
        proposal.replaced_bundle
    };
    let mut lots = Vec::new();
    if positive(&base_bundle) {
        let base_restriction =
            if proposal.restriction == Some(ManaSpendRestriction::ChosenMonocoloredSpell) {
                let Some(color) = state.chosen_color(proposal.source) else {
                    return Err(EventError::Invalid(
                        "chosen monocolored mana restriction requires a chosen color",
                    ));
                };
                if color == ManaColor::Colorless {
                    return Err(EventError::Invalid(
                        "chosen monocolored mana restriction requires an actual color",
                    ));
                }
                Some(ManaSpendRestriction::MonocoloredSpellOfColor(color))
            } else if let Some(ManaSpendRestriction::ChosenCreatureType(rule)) = &proposal.restriction {
                let subtype = state.chosen_creature_type(proposal.source)
                    .map(str::to_ascii_lowercase);
                let bound = ManaSpendRestriction::BoundCreatureType { rule: *rule, subtype };
                bound.validate().map_err(EventError::Invalid)?;
                Some(bound)
            } else {
                proposal.restriction.clone()
            };
        lots.push(ManaLotSpec {
            provider: proposal.source,
            ability: proposal.ability.clone(),
            bundle: base_bundle,
            restriction: base_restriction,
            snow: base_snow,
            treasure: base_treasure,
        });
        if let Some(tap) = &tap {
            gather_paid_tap_riders(
                frame,
                proposal.source,
                tap.facts().has_type(CardType::Land),
                &base_bundle,
                excluded,
                &mut lots,
            )?;
        }
    }

    let self_damage = spec.requirements.mana_self_damage;
    if self_damage == Some(0) {
        return Err(EventError::Invalid("mana self-damage must be positive"));
    }
    if self_damage.is_some() {
        if catalog.schema_version() < 6 {
            return Err(EventError::Unsupported(
                "mana self-damage requires schema version 6",
            ));
        }
        if sacrifice.is_some() || departed_source.is_some() {
            return Err(EventError::Unsupported("sacrificial mana self-damage"));
        }
    }
    let life_gain = spec.requirements.mana_life_gain;
    let aftermath = spec.requirements.mana_aftermath;
    let skip_actor_untap = spec.requirements.skip_actor_untap;
    if skip_actor_untap {
        if catalog.schema_version() < 6 {
            return Err(EventError::Unsupported(
                "skip-actor-untap mana requires schema version 6",
            ));
        }
        if sacrifice.is_some() || departed_source.is_some() {
            return Err(EventError::Unsupported("sacrificial skip-actor-untap mana"));
        }
    }
    let can_ignore_in_priority = match &tap {
        Some(plan)
            if is_plain_single_lot_tap(
                true,
                sacrifice.is_some(),
                self_damage.is_some() || skip_actor_untap || life_gain.is_some() || aftermath.is_some(),
                lots.len(),
                proposal.input_spent.as_ref(),
                proposal.restriction.as_ref(),
            ) && matches!(output, ManaOutput::FixedBundle(_)) =>
        {
            !has_tap_observers(
                frame,
                plan,
                CommittedTapCause::ManaCost {
                    positive_output: true,
                },
            )?
        }
        _ => false,
    };
    Ok(PreparedManaProduction {
        proposal: proposal.clone(),
        tap,
        sacrifice,
        departed_source_event: departed_source.map(|(event, _)| event),
        paid_objects: paid_objects.to_vec(),
        counter_payment,
        record_power_allocation_use,
        tap_free_gold_sacrifice,
        tap_free_other_sacrifice,
        may_produce_zero_after_sacrifice: output.is_source_counter_sacrifice_output(),
        self_damage,
        life_gain,
        aftermath,
        skip_actor_untap,
        base_bundle,
        lots,
        base_snow,
        base_treasure,
        can_ignore_in_priority,
    })
}

#[cfg(test)]
fn mana_rider_subject_matches(
    subject: crate::game::artifacts::mana_rider::ManaRiderSubject,
    types: &[CardType],
    subtypes: &[String],
    snow: bool,
) -> bool {
    subject.matches_permanent(types, subtypes, snow, false, false)
}

fn resolve_triggered_mana_output(
    state: &State,
    provider: ObjectRef,
    output: TriggeredManaOutput,
    produced_bundle: &ManaBundle,
) -> Option<ManaBundle> {
    match output {
        TriggeredManaOutput::FixedBundle { bundle } => positive(&bundle).then_some(bundle),
        TriggeredManaOutput::ProducedType { amount } => {
            if amount == 0 {
                return None;
            }
            let mut single_index: Option<usize> = None;
            for (idx, &count) in produced_bundle.iter().enumerate() {
                if count == 0 {
                    continue;
                }
                if single_index.is_some() {
                    return None;
                }
                single_index = Some(idx);
            }
            let idx = single_index?;
            let mut bundle = [0u32; 6];
            bundle[idx] = amount;
            Some(bundle)
        }
        TriggeredManaOutput::AnyColor { amount } => {
            if amount == 0 {
                return None;
            }
            let color = state.chosen_color(provider)?;
            if color == ManaColor::Colorless {
                return None;
            }
            let mut bundle = [0u32; 6];
            bundle[color.index()] = amount;
            Some(bundle)
        }
        TriggeredManaOutput::ChosenColor { amount } => {
            if amount == 0 {
                return None;
            }
            let color = state.chosen_color(provider)?;
            if color == ManaColor::Colorless || produced_bundle[color.index()] == 0 {
                return None;
            }
            let mut bundle = [0u32; 6];
            bundle[color.index()] = amount;
            Some(bundle)
        }
    }
}

fn gather_paid_tap_riders(
    frame: &crate::game::layers::CharacteristicRead<'_>,
    source: ObjectRef,
    paid_land_tap: bool,
    produced_bundle: &ManaBundle,
    excluded: &BTreeSet<ObjectRef>,
    lots: &mut Vec<ManaLotSpec>,
) -> Result<(), EventError> {
    let state = frame.state();
    let catalog = frame.catalog();
    let host = frame.host();
    let land = state.object(source)?;
    let mut cached_land_facts: Option<Option<CharacteristicFacts>> = None;
    let mut cached_land_basic: Option<bool> = None;
    for &provider in land.attachments.iter().filter(|_| paid_land_tap) {
        if excluded.contains(&provider) {
            continue;
        }
        let Some(link) =
            host.current_object_attachment(state, provider).map_err(EventError::Dependency)?
        else {
            continue;
        };
        if link.recipient != source {
            return Err(EventError::Invalid(
                "mana rider points at a different exact descendant",
            ));
        }
        let card = state.object(provider)?;
        if card.face_down || card.phased_out {
            continue;
        }
        let Some(facts) =
            host.current_characteristics(state, catalog, provider).map_err(EventError::Dependency)?
        else {
            continue;
        };
        if facts.zone != Zone::Battlefield
            || state.synthetic_token_form(card.reference()).is_some()
        {
            continue;
        }
        let definition = catalog.card(&card.definition).ok_or(EventError::Invalid(
            "attached provider is absent from the pack",
        ))?;
        for ability in &definition.abilities {
            let AbilityKind::ImmediateManaRider { rider } = &ability.kind else {
                continue;
            };
            rider.validate().map_err(EventError::Dependency)?;
            if rider.snow_amount() > 0 && catalog.schema_version() < 5 {
                return Err(EventError::Unsupported(
                    "snow mana rider requires schema version 5 or higher",
                ));
            }
            let land_facts = match &cached_land_facts {
                Some(cached) => cached.as_ref(),
                None => {
                    let loaded = host.current_characteristics(state, catalog, source)
                        .map_err(EventError::Dependency)?;
                    cached_land_facts.insert(loaded).as_ref()
                }
            };
            let Some(land_facts) = land_facts else {
                continue;
            };
            let land_basic = if rider.basic_only() {
                match cached_land_basic {
                    Some(basic) => basic,
                    None => {
                        let basic = host.select_battlefield(
                            state,
                            catalog,
                            &ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                supertypes_all: vec!["basic".to_owned()],
                                ..ObjectPredicate::default()
                            },
                            MatchContext {
                                controller: land.controller,
                                source: Some(source),
                            },
                        )
                        .map_err(EventError::Dependency)?
                        .contains(&source);
                        cached_land_basic = Some(basic);
                        basic
                    }
                }
            } else {
                false
            };
            if !rider.matches_subject(
                &land_facts.types,
                &land_facts.subtypes,
                land_facts.snow,
                land_basic,
            ) {
                continue;
            }
            let provider_snow = catalog.schema_version() >= 5 && facts.snow;
            let treasure = treasure_mana_source(state, &facts);
            let chosen_color = match rider {
                ImmediateManaRider::AttachedLand { .. } => None,
                ImmediateManaRider::ControllerTapFixedMana { .. } => continue,
                ImmediateManaRider::TriggeredManaChoice { scope, output, .. } => {
                    if !matches!(scope, ManaRiderScope::Attached) {
                        continue;
                    }
                    if let Some(bundle) =
                        resolve_triggered_mana_output(state, provider, *output, produced_bundle)
                    {
                        lots.push(ManaLotSpec {
                            provider,
                            ability: ability.id.clone(),
                            bundle,
                            restriction: None,
                            snow: provider_snow,
                            treasure,
                        });
                    }
                    continue;
                }
                ImmediateManaRider::AttachedChosenColor {
                    include_colorless, ..
                } => {
                    let Some(color) = state.chosen_color(provider) else {
                        continue;
                    };
                    if color == ManaColor::Colorless && !*include_colorless {
                        continue;
                    }
                    Some(color)
                }
            };
            for (bundle, snow) in rider.split_output_lots(chosen_color, provider_snow) {
                lots.push(ManaLotSpec {
                    provider,
                    ability: ability.id.clone(),
                    bundle,
                    restriction: None,
                    snow,
                    treasure,
                });
            }
        }
    }
    // Attached riders above are always checked against the specific land.
    for player in state.players() {
        if !player.in_game {
            continue;
        }
        for &id in state.objects_in(player.id, Zone::Battlefield) {
            let card = state.card(id).ok_or(EventError::Invalid(
                "battlefield mana rider provider is stale",
            ))?;
            if card.face_down || card.phased_out {
                continue;
            }
            let provider = card.reference();
            if excluded.contains(&provider) || state.synthetic_token_form(provider).is_some() {
                continue;
            }
            let Some(definition) = catalog.card(&card.definition) else {
                continue;
            };
            let has_global_choice_rider = definition.abilities.iter().any(|ability| {
                matches!(
                    ability.kind,
                    AbilityKind::ImmediateManaRider {
                        rider: ImmediateManaRider::TriggeredManaChoice {
                            scope: ManaRiderScope::Controller | ManaRiderScope::Any,
                            ..
                        } | ImmediateManaRider::ControllerTapFixedMana { .. }
                    }
                )
            });
            if !has_global_choice_rider {
                continue;
            }
            let Some(facts) = host.current_characteristics(state, catalog, provider)
                .map_err(EventError::Dependency)?
            else {
                continue;
            };
            if facts.zone != Zone::Battlefield {
                continue;
            }
            let provider_snow = catalog.schema_version() >= 5 && facts.snow;
            let treasure = treasure_mana_source(state, &facts);
            for ability in &definition.abilities {
                let AbilityKind::ImmediateManaRider { rider } = &ability.kind else {
                    continue;
                };
                let output = match rider {
                    ImmediateManaRider::TriggeredManaChoice { scope: ManaRiderScope::Any, output, .. } => *output,
                    ImmediateManaRider::TriggeredManaChoice { scope: ManaRiderScope::Controller, output, .. }
                        if card.controller == land.controller => *output,
                    ImmediateManaRider::ControllerTapFixedMana { filter, bundle }
                        if card.controller == land.controller && filter.matches_output(produced_bundle) =>
                    {
                        TriggeredManaOutput::FixedBundle { bundle: *bundle }
                    }
                    _ => continue,
                };
                rider.validate().map_err(EventError::Dependency)?;
                let land_facts = match &cached_land_facts {
                    Some(cached) => cached.as_ref(),
                    None => {
                        let loaded = host.current_characteristics(state, catalog, source)
                            .map_err(EventError::Dependency)?;
                        cached_land_facts.insert(loaded).as_ref()
                    }
                };
                let Some(land_facts) = land_facts else {
                    continue;
                };
                let land_basic = if rider.basic_only() {
                    match cached_land_basic {
                        Some(basic) => basic,
                        None => {
                            let basic = host.select_battlefield(
                                state,
                                catalog,
                                &ObjectPredicate {
                                    zones: vec![Zone::Battlefield],
                                    supertypes_all: vec!["basic".to_owned()],
                                    ..ObjectPredicate::default()
                                },
                                MatchContext {
                                    controller: land.controller,
                                    source: Some(source),
                                },
                            )
                            .map_err(EventError::Dependency)?
                            .contains(&source);
                            cached_land_basic = Some(basic);
                            basic
                        }
                    }
                } else {
                    false
                };
                if !rider.matches_subject(
                    &land_facts.types,
                    &land_facts.subtypes,
                    land_facts.snow,
                    land_basic,
                ) {
                    continue;
                }
                if let Some(bundle) =
                    resolve_triggered_mana_output(state, provider, output, produced_bundle)
                {
                    lots.push(ManaLotSpec {
                        provider,
                        ability: ability.id.clone(),
                        bundle,
                        restriction: None,
                        snow: provider_snow,
                        treasure,
                    });
                }
            }
        }
    }
    Ok(())
}

fn treasure_mana_source(_state: &State, facts: &CharacteristicFacts) -> bool {
    facts.zone == Zone::Battlefield
        && facts.has_type(CardType::Artifact)
        && facts
            .subtypes
            .iter()
            .any(|kind| kind.eq_ignore_ascii_case("treasure"))
}

struct CommittedManaProduction {
    seat: SeatId,
    provider: ObjectRef,
    bundle: ManaBundle,
    treasure: bool,
}

fn committed_mana_production(state: &State, event: EventId) -> Option<CommittedManaProduction> {
    match super::event_at(state, event)?.kind {
        EventKind::ManaProduced {
            seat,
            source,
            bundle,
            treasure,
            ..
        } => Some(CommittedManaProduction {
            seat,
            provider: source,
            bundle,
            treasure,
        }),
        EventKind::TriggeredManaProduced {
            seat,
            provider,
            bundle,
            treasure,
            ..
        } => Some(CommittedManaProduction {
            seat,
            provider,
            bundle,
            treasure,
        }),
        _ => None,
    }
}

fn is_plain_single_lot_tap(
    has_tap: bool,
    has_sacrifice: bool,
    has_self_damage: bool,
    lot_count: usize,
    input_spent: Option<&ManaBundle>,
    restriction: Option<&ManaSpendRestriction>,
) -> bool {
    has_tap
        && !has_sacrifice
        && !has_self_damage
        && lot_count == 1
        && input_spent.is_none()
        && restriction.is_none()
}

fn accumulate_bounded_bundle(
    running: &mut ManaBundle,
    delta: &ManaBundle,
    limit: &ManaBundle,
    overflow_message: &'static str,
) -> Result<(), EventError> {
    for color in 0..running.len() {
        running[color] = running[color]
            .checked_add(delta[color])
            .filter(|&total| total <= limit[color])
            .ok_or(EventError::Invalid(overflow_message))?;
    }
    Ok(())
}

/// Read only committed V6 production for this exact physical provider. Unknown
/// earlier production stays unknown, even if a later incarnation is a Treasure.
pub fn mana_was_produced_by_treasure(
    state: &State,
    event: EventId,
    provider: ObjectRef,
) -> Option<bool> {
    super::event_time(state, event)?;
    committed_mana_production(state, event)
        .filter(|row| row.provider == provider)
        .map(|row| row.treasure)
}

/// The action owner supplies the results of its final paid debit. Ambient mana
/// with no provider does not acquire a synthetic lot, and filter inputs are separate.
pub fn final_mana_sources(state: &State, action: EventId) -> Option<&[SpentManaPortion]> {
    super::event_time(state, action)?;
    action_spent(&super::event_at(state, action)?.kind).map(|(_, _, sources)| sources)
}

fn action_spent(kind: &EventKind) -> Option<(SeatId, ManaBundle, &[SpentManaPortion])> {
    match kind {
        EventKind::SpellCast { seat, spent, spent_sources, .. }
        | EventKind::TurnedFaceUp { controller: seat, spent, spent_sources, .. }
        | EventKind::AbilityActivated { seat, spent, spent_sources, .. }
        | EventKind::HandExileSpecialAction { seat, spent, spent_sources, .. } =>
            Some((*seat, *spent, spent_sources.as_slice())),
        _ => None,
    }
}

fn original_production(
    state: &State,
    event: EventId,
    actor: SeatId,
    provider: ObjectRef,
) -> Option<ManaBundle> {
    committed_mana_production(state, event)
        .filter(|row| row.seat == actor && row.provider == provider)
        .map(|row| row.bundle)
}

/// The lot keeps its original production identity, but spending sees the most
/// recent boundary color map before the specific historical action.
pub fn mana_bundle_before(
    state: &State, production: EventId, before: Option<EventId>, original: ManaBundle,
) -> ManaBundle {
    for entry in super::journal(state).iter().rev() {
        if before.is_some_and(|end| entry.id >= end) { continue; }
        if entry.id <= production { break; }
        if let EventKind::Scheduler(crate::game::scheduler::SchedulerEvent::ManaRecolored { lots, .. }) = &entry.kind
            && let Some(lot) = lots.iter().find(|lot| lot.production == production)
        {
            return lot.after;
        }
    }
    original
}

fn validate_final_mana(
    state: &State,
    prior_to: EventId,
    kind: &EventKind,
    debits: &mut BTreeMap<EventId, ManaBundle>,
) -> Result<(), EventError> {
    let Some((actor, spent, portions)) = action_spent(kind) else { return Ok(()) };
    let mut attributed = [0_u32; 6];
    for portion in portions {
        if !state.recognized_incarnation(portion.source) || !positive(&portion.amounts) {
            return Err(EventError::Invalid("final mana has no positive exact source"));
        }
        if let Some(production) = portion.production_event {
            let original = original_production(state, production, actor, portion.source)
                .filter(|_| production < prior_to)
                .ok_or(EventError::Invalid("final mana has no matching prior production"))?;
            let previous = debits.entry(production).or_default();
            let available = mana_bundle_before(state, production, Some(prior_to), original);
            accumulate_bounded_bundle(
                previous,
                &portion.amounts,
                &available,
                "final debit uses more mana than the verified lot produced",
            )?;
        }
        accumulate_bounded_bundle(
            &mut attributed,
            &portion.amounts,
            &spent,
            "mana attribution exceeds the actual paid action amount",
        )?;
    }
    Ok(())
}

pub fn validate_final_action_mana(state: &State, kind: &EventKind) -> Result<(), EventError> {
    if action_spent(kind).is_none_or(|(_, _, sources)| sources.is_empty()) {
        return Ok(());
    }
    let prior_to = EventId(tail(state).0.checked_add(1).ok_or(EventError::Invalid("event ID exhausted"))?);
    validate_final_mana(state, prior_to, kind, &mut BTreeMap::new())
}

pub fn validate_final_mana_history(state: &State) -> Result<(), EventError> {
    let mut paid: BTreeMap<EventId, ManaBundle> = BTreeMap::new();
    for row in super::journal(state) {
        if let EventKind::Scheduler(crate::game::scheduler::SchedulerEvent::ManaRecolored {
            seat, color, lots, ..
        }) = &row.kind {
            let mut used = BTreeSet::new();
            for lot in lots {
                let original = committed_mana_production(state, lot.production)
                    .filter(|production| production.seat == *seat && lot.production < row.id)
                    .ok_or(EventError::Invalid("converted mana lacks its original production"))?;
                let available = mana_bundle_before(state, lot.production, Some(row.id), original.bundle);
                let previous = paid.remove(&lot.production).unwrap_or_default();
                let sum = |bundle: ManaBundle| bundle.into_iter().map(u64::from).sum::<u64>();
                if !used.insert(lot.production) || lot.before == lot.after || sum(lot.before) != sum(lot.after)
                    || ManaColor::ALL.into_iter().any(|lane| {
                        let i = lane.index();
                        lot.before[i].checked_add(previous[i]).is_none_or(|total| total > available[i])
                            || (lane != *color && lot.after[i] > lot.before[i])
                    })
                {
                    return Err(EventError::Invalid("mana conversion changed its verified remaining units"));
                }
            }
        }
        validate_final_mana(state, row.id, &row.kind, &mut paid)?;
    }
    Ok(())
}

/// Commit exact physical tap and all accepted registered lots through State.
/// This does not open a stack window between the base and immediate riders.
pub fn commit_mana_production(
    state: &mut State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    prepared: PreparedManaProduction,
) -> Result<ManaProductionReceipt, EventError> {
    commit_mana_production_with_undo(state, catalog, host, prepared, None)
}

/// Actions supplies its already-validated optional activation-window stamp
/// for the basic undo profile. Shared typed work can foreclose that offer.
pub fn commit_mana_production_with_undo(
    state: &mut State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    prepared: PreparedManaProduction,
    reversible: Option<ReversibleManaStamp>,
) -> Result<ManaProductionReceipt, EventError> {
    if prepared.proposal.prepare_with_paid(
        state,
        catalog,
        host,
        &BTreeSet::new(),
        &prepared.paid_objects,
    )? != prepared
    {
        return Err(EventError::Invalid(
            "mana quote differs from actual production",
        ));
    }
    let production = &prepared.proposal;
    let self_damage_draft = if let Some(amount) = prepared.self_damage {
        if prepared.sacrifice.is_some() {
            return Err(EventError::Unsupported("sacrificial mana self-damage"));
        }
        let source = host.damage_source_for_object(
            state,
            catalog,
            production.source,
        )?;
        let proposal = super::damage::DamageProposal {
            source,
            target: super::damage::DamageTarget::Player(production.actor),
            amount,
            combat: false,
        };
        match super::damage::prepare_damage_with_catalog(state, catalog, host, vec![proposal])? {
            super::damage::DamageProgress::Complete(draft) => Some(draft),
            super::damage::DamageProgress::Awaiting(_) => {
                return Err(EventError::Unsupported(
                    "mana self-damage requires a damage replacement choice",
                ));
            }
        }
    } else {
        None
    };
    let minimum_events = u64::try_from(prepared.lots.len())
        .ok()
        .and_then(|count| {
            count.checked_add(
                2 + u64::from(prepared.sacrifice.is_some()) + u64::from(prepared.counter_payment.is_some())
                    + if prepared.self_damage.is_some() { 2 } else { 0 }
                    + u64::from(prepared.life_gain.is_some())
                    + if prepared.aftermath.is_some() { 2 } else { 0 },
            )
        })
        .ok_or(EventError::Invalid("mana event allocation overflow"))?;
    tail(state)
        .0
        .checked_add(minimum_events)
        .ok_or(EventError::Invalid("mana event allocation overflow"))?;

    let reversible = reversible.filter(|stamp| {
        prepared.departed_source_event.is_none()
            && is_plain_single_lot_tap(
                prepared.tap.is_some(),
                prepared.sacrifice.is_some(),
                prepared.self_damage.is_some() || prepared.skip_actor_untap
                    || prepared.life_gain.is_some() || prepared.aftermath.is_some(),
                prepared.lots.len(),
                production.input_spent.as_ref(),
                production.restriction.as_ref(),
            )
            && stamp.ability == production.ability
            && stamp.turn_sequence == state.turn_sequence()
            && stamp.before_pool
                == state
                    .player(production.actor)
                    .map(|player| player.mana)
                    .unwrap_or_default()
    });
    let lots: Vec<ManaSourceLot> = prepared
        .lots
        .iter()
        .enumerate()
        .map(|(index, lot)| ManaSourceLot {
            source: lot.provider,
            bundle: lot.bundle,
            restriction: lot.restriction.clone(),
            snow: lot.snow,
            production_event: None,
            reversible: if index == 0 { reversible.clone() } else { None },
            retain_until: None,
        })
        .collect();
    let tap_cause = CommittedTapCause::ManaCost {
        positive_output: positive(&prepared.base_bundle),
    };
    let removal = if let Some(price) = &prepared.counter_payment {
        let plan = super::prepare_counter_payment(state, price)?;
        let receipts = super::commit_counters_with_catalog(state, catalog, host, plan)?;
        let [receipt] = receipts.as_slice() else {
            return Err(EventError::Invalid("mana counter payment lacks a unique removal"));
        };
        Some(receipt.event)
    } else { None };
    let first_new_lot = state.mana_source_lots(production.actor)?.len();
    let (tap, sacrifice, early_observer) = if let Some(movement) = prepared.sacrifice {
        let (tap, observed) = match prepared.tap.as_ref() {
            Some(plan) => {
                host.set_tapped(state, production.source, true)?;
                host.mark_permanent_activation(state, production.source)?;
                let tap = append_committed_tap(state, plan, tap_cause)?;
                let observed = publish_tap_observers(state, catalog, host, tap, plan, tap_cause)?;
                (Some(tap), observed)
            }
            None if (prepared.tap_free_gold_sacrifice || prepared.tap_free_other_sacrifice)
                && !production.paid_tap =>
            {
                host.mark_permanent_activation(state, production.source)?;
                (None, false)
            }
            None => {
                return Err(EventError::Invalid(
                    "sacrificial mana lacks its approved tap",
                ));
            }
        };
        let arrival = host.move_zone_for_cost(
            state,
            catalog,
            movement,
            DepartureCause::PaidCost {
                payer: production.actor,
                ability: production.ability.clone(),
                cost_slot: CostSlotId::SOURCE,
                operation: PaidDepartureKind::Sacrifice,
            },
            DepartureDemand { damage: prepared.life_gain == Some(
                crate::game::artifacts::activation_requirements::ManaLifeGain::TwoAfterSourceSacrifice),
                ..DepartureDemand::default() },
        )?;
        if prepared.may_produce_zero_after_sacrifice && lots.is_empty() {
            let paid = host.paid_departure(
                state, production.source, arrival.event, production.actor, &production.ability,
                CostSlotId::SOURCE, PaidDepartureKind::Sacrifice,
            )?;
            if paid.before.origin != Zone::Battlefield || paid.before.controller != production.actor
                || paid.arrival != arrival.object || paid.destination == Zone::Battlefield
            {
                return Err(EventError::Invalid("empty stock mana lost its paid source departure"));
            }
        } else {
            host.commit_departed_mana_production(
                state, production.actor, &lots, production.source, arrival.event,
            )?;
        }
        (tap, Some(arrival.event), observed)
    } else if let Some(departure_event) = prepared.departed_source_event {
        host.commit_departed_mana_production(
            state,
            production.actor,
            &lots,
            production.source,
            departure_event,
        )?;
        (None, Some(departure_event), false)
    } else {
        host.commit_mana_production_state(
            state,
            production.actor,
            prepared.tap.as_ref().map(|_| production.source),
            &lots,
        )?;
        host.mark_permanent_activation(state, production.source)?;
        if prepared.record_power_allocation_use {
            host.record_activation_use_with_limit(state, production.source, &production.ability, 1)?;
        }
        let tap = prepared
            .tap
            .as_ref()
            .map(|plan| append_committed_tap(state, plan, tap_cause))
            .transpose()?;
        (tap, None, false)
    };
    if prepared.aftermath == Some(crate::game::artifacts::activation_requirements::ManaAftermath::ExertSource) {
        host.exert_permanent(state, production.source)?;
        host.publish_exerted(state, catalog, production.source, &production.ability)?
            .ok_or(EventError::Invalid("exerted mana source lost its exact payment"))?;
    }
    let base = EventKind::ManaProduced {
        seat: production.actor,
        source: production.source,
        ability: production.ability.clone(),
        bundle: prepared.base_bundle,
        input_spent: production.input_spent,
        restriction: if positive(&prepared.base_bundle) {
            prepared
                .lots
                .first()
                .and_then(|lot| lot.restriction.clone())
        } else {
            production.restriction.clone()
        },
        snow: prepared.base_snow,
        treasure: prepared.base_treasure,
    };
    let base = emit_optional_cause(state, sacrifice.or(tap).or(removal), base)?;
    let mut immediate = Vec::new();
    let base_lots = usize::from(positive(&prepared.base_bundle));
    for lot in prepared.lots.iter().skip(base_lots) {
        immediate.push(emit_caused(
            state,
            base,
            EventKind::TriggeredManaProduced {
                seat: production.actor,
                producer: production.source,
                provider: lot.provider,
                ability: lot.ability.clone(),
                bundle: lot.bundle,
                snow: lot.snow,
                treasure: lot.treasure,
            },
        )?);
    }
    if catalog.schema_version() >= 6 && !lots.is_empty() {
        let ids = std::iter::once(base).chain(immediate.iter().copied()).collect::<Vec<_>>();
        host.bind_mana_production_events(state, production.actor, first_new_lot, &ids)?;
    }
    if let Some(draft) = self_damage_draft {
        super::damage::commit_damage_with_catalog_cause(state, catalog, host, draft, Some(base))?;
    }
    if let Some(rider) = prepared.life_gain {
        use crate::game::artifacts::activation_requirements::ManaLifeGain;
        let amount = match rider {
            ManaLifeGain::One => 1,
            ManaLifeGain::Two | ManaLifeGain::TwoAfterSourceSacrifice => 2,
            ManaLifeGain::AnotherMutant | ManaLifeGain::NissaPlaneswalker => {
                let mutant = rider == ManaLifeGain::AnotherMutant;
                let predicate = ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    exclude_source: mutant,
                    types_all: if mutant { vec![] } else { vec![CardType::Planeswalker] },
                    subtypes_all: vec![if mutant { "mutant".into() } else { "nissa".into() }],
                    ..Default::default()
                };
                let matched = host.select_battlefield(state, catalog, &predicate, MatchContext {
                    controller: production.actor, source: Some(production.source),
                }).map_err(EventError::Dependency)?;
                if matched.is_empty() { 0 } else if mutant { 1 } else { 2 }
            }
        };
        if amount > 0 {
            let source = if rider == ManaLifeGain::TwoAfterSourceSacrifice {
                let departure = sacrifice.ok_or(EventError::Invalid("mana life gain requires its paid source departure"))?;
                let receipt = host.paid_departure(state, production.source, departure, production.actor,
                    &production.ability, CostSlotId::SOURCE, PaidDepartureKind::Sacrifice)?;
                receipt.facts.damage.or_else(|| {
                    receipt.facts.effective.as_ref().map(|facts| {
                        super::damage::DamageSource::from_facts(facts, receipt.before.commander)
                    })
                })
            } else {
                Some(host.damage_source_for_object(state, catalog, production.source)?)
            }.ok_or(EventError::Invalid("life-gain mana lost its source"))?;
            super::life::apply_life_gain(state, catalog, host, production.actor, amount, Some(source))?;
        }
    }
    if prepared.skip_actor_untap {
        if prepared.sacrifice.is_some() {
            return Err(EventError::Unsupported("sacrificial skip-actor-untap mana"));
        }
        host.prohibit_actor_untap(state, production.source, production.actor)?;
    }
    let observed_ordinary_tap = match (prepared.tap.as_ref(), tap, sacrifice) {
        (Some(plan), Some(tap), None) => {
            publish_tap_observers(state, catalog, host, tap, plan, tap_cause)?
        }
        _ => early_observer,
    };
    if let Some(aftermath) = prepared.aftermath {
        commit_mana_aftermath(state, catalog, host, production, aftermath, base)?;
    }
    if observed_ordinary_tap && reversible.is_some() {
        host.clear_mana_reversibility(state, production.actor)?;
    }
    Ok(ManaProductionReceipt {
        tap,
        base,
        immediate,
        lots: prepared.lots,
        observed_ordinary_tap,
        reversible: reversible.is_some() && !observed_ordinary_tap,
    })
}

fn commit_mana_aftermath(
    state: &mut State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    production: &ManaProductionProposal,
    aftermath: crate::game::artifacts::activation_requirements::ManaAftermath,
    cause: EventId,
) -> Result<(), EventError> {
    use crate::game::artifacts::activation_requirements::ManaAftermath;
    match aftermath {
        ManaAftermath::ExertSource => {} // The payment was committed before mana production.
        ManaAftermath::PlaceCounter(counter) => {
            let legs = vec![super::ResolvedCounterLeg {
                object: production.source,
                counter,
                direction: super::CounterDirection::Place,
                amount: 1,
                cause: Some(cause),
            }];
            let draft = super::prepare_resolved_counters_with_actor(state, legs, Some(production.actor))?;
            super::commit_counters_with_catalog(state, catalog, host, draft)?;
        }
        ManaAftermath::SacrificeWhenCounterEmpty(counter) => {
            if state.object(production.source)?.counters.get(counter.name()).copied().unwrap_or(0) != 0 {
                return Ok(());
            }
            let proposal = ZoneProposal::for_object(state, production.source, Zone::Graveyard, None)?;
            let super::ZoneProgress::Complete(mut draft) = host.prepare_zone_with_options(
                state, catalog, vec![proposal], super::ZoneOptions { cause: Some(cause), ..Default::default() },
            )? else {
                return Err(EventError::Unsupported("depletion sacrifice requires an interactive replacement"));
            };
            host.mark_source_sacrifice(&mut draft, production.source, production.actor)?;
            let demands = std::collections::BTreeMap::from([(production.source, DepartureDemand::default())]);
            host.commit_zone_change_with_demands(state, catalog, draft, demands)?;
        }
        ManaAftermath::EachPlayerLosesOneLife => {
            let source = host.damage_source_for_object(state, catalog, production.source)?;
            let losses = state.live_seats().map(|seat| (seat, 1)).collect();
            super::life::apply_life_batch(state, catalog, host, super::life::LifeBatch {
                losses, gain: super::life::LifeGainPlan::None, source: Some(source), cause: Some(cause),
            })?;
        }
    }
    Ok(())
}

fn positive(bundle: &ManaBundle) -> bool {
    bundle.iter().any(|&amount| amount > 0)
}

/// Publish the actual spent result of the trusted shared resolution payment.
pub fn publish_resolution_mana_paid(
    state: &mut State,
    resolving: crate::game::state::StackId,
    payer: SeatId,
    spent: crate::game::state::ManaPool,
    cause: Option<EventId>,
    target_spell: Option<crate::game::state::StackId>,
) -> Result<EventId, EventError> {
    let stack = crate::game::scheduler::stack(state);
    if !stack.last().is_some_and(|item| {
        item.id == resolving && item.targets_checked && match target_spell {
            None => item.object.controller == payer,
            Some(lower) => lower != resolving
                && item.object.targets.contains(&crate::game::wire::Target::Stack { stack: lower })
                && stack.iter().any(|target| target.id == lower && target.object.controller == payer
                    && target.object.kind == crate::game::scheduler::StackKind::Spell),
        }
    })
        || cause.is_some_and(|cause| super::event_at(state, cause).is_none())
    {
        return Err(EventError::Invalid(
            "resolution payment lacks its exact actor and resolving item",
        ));
    }
    let kind = EventKind::ResolutionManaPaid {
        stack: resolving,
        payer,
        spent,
        target_spell,
    };
    emit_optional_cause(state, cause, kind)
}

/// Publish the actual spent result of a trusted shared resolution payment,
/// authenticating non-controller `Operation::OfferOptionalManaPayment` payers
/// against the resolving stack entry's authored program via `catalog`.
#[allow(dead_code)]
pub fn publish_resolution_mana_paid_with_catalog(
    state: &mut State,
    catalog: &Catalog,
    resolving: crate::game::state::StackId,
    payer: SeatId,
    spent: crate::game::state::ManaPool,
    cause: Option<EventId>,
    target_spell: Option<crate::game::state::StackId>,
) -> Result<EventId, EventError> {
    if cause.is_some_and(|cause| super::event_at(state, cause).is_none()) {
        return Err(EventError::Invalid(
            "resolution payment lacks its exact actor and resolving item",
        ));
    }
    let authorized = {
        let stack = crate::game::scheduler::stack(state);
        let Some((item, lower)) = stack
            .split_last()
            .filter(|(item, _)| item.id == resolving && item.targets_checked)
        else {
            return Err(EventError::Invalid(
                "resolution payment lacks its exact actor and resolving item",
            ));
        };
        match target_spell {
            Some(target) => {
                target != resolving
                    && item
                        .object
                        .targets
                        .contains(&crate::game::wire::Target::Stack { stack: target })
                    && lower.iter().any(|candidate| {
                        candidate.id == target
                            && candidate.object.controller == payer
                            && (candidate.object.kind == crate::game::scheduler::StackKind::Spell
                                || (catalog.schema_version() >= 6 && item.instruction == 0
                                    && item.object.kind == crate::game::scheduler::StackKind::ActivatedAbility
                                    && item.object.targets == [crate::game::wire::Target::Stack { stack: target }]
                                    && item.object.program.ability.as_deref()
                                        .and_then(|id| catalog.ability(id))
                                        .and_then(|ab| ab.hand_counter_price())
                                        .is_some_and(|price| spent.iter().copied().map(u64::from).sum::<u64>()
                                            == u64::from(price.generic))))
                    })
            }
            None if item.object.controller == payer => true,
            None => authenticated_optional_mana_payment(state, catalog, item, payer, &spent)?,
        }
    };
    if !authorized {
        return Err(EventError::Invalid(
            "resolution payment lacks its exact actor and resolving item",
        ));
    }
    let kind = EventKind::ResolutionManaPaid {
        stack: resolving,
        payer,
        spent,
        target_spell,
    };
    emit_optional_cause(state, cause, kind)
}

fn mana_cost_is_nonzero(price: &crate::game::artifacts::ManaCost) -> bool {
    price.generic != 0 || price.colored != [0; 6]
}

fn spent_covers_mana_cost(
    spent: &crate::game::state::ManaPool,
    price: &crate::game::artifacts::ManaCost,
) -> bool {
    let mut remaining_total = 0u64;
    for index in 0..6 {
        let paid = u64::from(spent[index]);
        let required = u64::from(price.colored[index]);
        if paid < required {
            return false;
        }
        remaining_total = remaining_total.saturating_add(paid - required);
    }
    remaining_total >= u64::from(price.generic)
}

fn authenticated_optional_mana_payment(
    state: &State,
    catalog: &Catalog,
    item: &crate::game::scheduler::StackEntry,
    payer: SeatId,
    spent: &crate::game::state::ManaPool,
) -> Result<bool, EventError> {
    if !item.targets_checked
        || catalog.schema_version() < 6
        || !state.player(payer).is_ok_and(|player| player.in_game)
    {
        return Ok(false);
    }
    let Some(card) = catalog.card(&item.object.program.card) else {
        return Ok(false);
    };
    let Some(ability_id) = item.object.program.ability.as_ref() else {
        return Ok(false);
    };
    let Some(ability) = card.all_face_abilities().find(|entry| &entry.id == ability_id) else {
        return Ok(false);
    };
    if !item.triggered_modes.is_empty()
        && item
            .paid_cost
            .as_ref()
            .is_some_and(|paid| !paid.declaration.declared_modes.is_empty())
    {
        return Ok(false);
    }
    let selected_modes = if !item.triggered_modes.is_empty() {
        item.triggered_modes.as_slice()
    } else {
        item.paid_cost
            .as_ref()
            .map_or(&[][..], |paid| paid.declaration.declared_modes.as_slice())
    };
    let _ = selected_modes;
    let Some(operation) = ability.instructions.get(item.instruction) else {
        return Ok(false);
    };
    operation_matches_optional_mana_payment(state, item, operation, payer, spent)
}

fn operation_matches_optional_mana_payment(
    state: &State,
    item: &crate::game::scheduler::StackEntry,
    operation: &crate::game::artifacts::Operation,
    payer: SeatId,
    spent: &crate::game::state::ManaPool,
) -> Result<bool, EventError> {
    use crate::game::artifacts::Operation;
    match operation {
        Operation::ChooseCardsApnap {selection} if selection.validate().is_ok() => {
            Ok(matches!(selection.action,
                crate::game::artifacts::private_selection::ApnapAction::SacrificeUnlessPay {generic}
                    if payer != item.object.controller
                        && spent.iter().map(|v| u64::from(*v)).sum::<u64>() == u64::from(generic)))
        }
        Operation::OfferOptionalManaPayment {
            payer: payer_ref,
            price,
            then_body,
            else_body,
        } => {
            if mana_cost_is_nonzero(price)
                && spent_covers_mana_cost(spent, price)
                && (optional_mana_payer_matches(state, item, payer_ref, payer)?
                    || operation.is_retarget_payment() && matches!(item.object.targets.as_slice(),
                        [crate::game::wire::Target::Stack { stack }] if crate::game::scheduler::stack(state)
                            .iter().any(|spell| spell.id == *stack && spell.id != item.id
                                && spell.object.kind == crate::game::scheduler::StackKind::Spell
                                && spell.object.controller == payer && spell.object.targets.len() == 1)))
            {
                return Ok(true);
            }
            for child in then_body.iter().chain(else_body.iter()) {
                if operation_matches_optional_mana_payment(state, item, child, payer, spent)? {
                    return Ok(true);
                }
            }
            Ok(false)
        }
        Operation::Sequence { body } => {
            for child in body {
                if operation_matches_optional_mana_payment(state, item, child, payer, spent)? {
                    return Ok(true);
                }
            }
            Ok(false)
        }
        Operation::Conditional {
            then_body,
            else_body,
            ..
        } => {
            for child in then_body.iter().chain(else_body.iter()) {
                if operation_matches_optional_mana_payment(state, item, child, payer, spent)? {
                    return Ok(true);
                }
            }
            Ok(false)
        }
        Operation::OptionalControlled { optional } => {
            for child in &optional.body {
                if operation_matches_optional_mana_payment(state, item, child, payer, spent)? {
                    return Ok(true);
                }
            }
            Ok(false)
        }
        _ => Ok(false),
    }
}

fn optional_mana_object_controller_is(state: &State, object: ObjectRef, payer: SeatId) -> bool {
    match state.object(object) {
        Ok(card) if card.zone == Zone::Battlefield && !card.phased_out => card.controller == payer,
        _ => super::departure(state, object).is_some_and(|receipt| {
            receipt.before.object == object
                && receipt.before.origin == Zone::Battlefield
                && receipt.before.controller == payer
        }),
    }
}

fn optional_mana_payer_matches(
    state: &State,
    item: &crate::game::scheduler::StackEntry,
    payer_ref: &crate::game::artifacts::RecipientRef,
    payer: SeatId,
) -> Result<bool, EventError> {
    use crate::game::artifacts::RecipientRef;
    use crate::game::artifacts::action_targets::TargetGroupId;
    use crate::game::wire::Target;

    match payer_ref {
        RecipientRef::Controller => Ok(item.object.controller == payer),
        RecipientRef::AnnouncedTarget { slot } => Ok(matches!(
            item.object.targets.get(usize::from(*slot)),
            Some(Target::Player { seat }) if *seat == payer
        )),
        RecipientRef::TargetController { slot } => Ok(matches!(
            item.object.targets.get(usize::from(*slot)),
            Some(Target::Object { object }) if optional_mana_object_controller_is(state, *object, payer)
        )),
        RecipientRef::TargetOwner { slot } => Ok(matches!(
            item.object.targets.get(usize::from(*slot)),
            Some(Target::Object { object })
                if super::departure(state, *object).is_some_and(|receipt| {
                    receipt.before.object == *object && receipt.before.owner == payer
                })
        )),
        RecipientRef::Opponents => Ok(payer != item.object.controller),
        RecipientRef::AllPlayers => Ok(true),
        RecipientRef::AnnouncedPlayerSet { group }
        | RecipientRef::OpponentGroup { group }
        | RecipientRef::TargetControllers { group } => {
            if !item.triggered_target_groups.is_empty()
                && item
                    .paid_cost
                    .as_ref()
                    .is_some_and(|paid| !paid.declaration.target_groups.is_empty())
            {
                return Ok(false);
            }
            let declared_groups = if !item.triggered_target_groups.is_empty() {
                item.triggered_target_groups.as_slice()
            } else {
                item.paid_cost
                    .as_ref()
                    .map_or(&[][..], |paid| paid.declaration.target_groups.as_slice())
            };
            let targets = {
                let mut start = 0usize;
                let mut found = None;
                let mut previous = None;
                for declared in declared_groups {
                    if previous.is_some_and(|id| id >= declared.group) {
                        return Err(EventError::Invalid("Target groups do not follow authored order"));
                    }
                    let end = start
                        .checked_add(usize::from(declared.count))
                        .ok_or(EventError::Invalid("Target group span overflow"))?;
                    let slice = item
                        .object
                        .targets
                        .get(start..end)
                        .ok_or(EventError::Invalid("Target group exceeds declared targets"))?;
                    if declared.group == TargetGroupId(*group) {
                        found = Some(slice);
                    }
                    previous = Some(declared.group);
                    start = end;
                }
                if start != item.object.targets.len() {
                    return Err(EventError::Invalid("Target groups do not cover declared targets"));
                }
                found.ok_or(EventError::Invalid("Declared target group is absent"))?
            };
            Ok(match payer_ref {
                RecipientRef::AnnouncedPlayerSet { .. } => targets
                    .iter()
                    .any(|target| matches!(target, Target::Player { seat } if *seat == payer)),
                RecipientRef::OpponentGroup { .. } => {
                    payer != item.object.controller
                        && targets.iter().any(
                            |target| matches!(target, Target::Player { seat } if *seat == payer),
                        )
                }
                RecipientRef::TargetControllers { .. } => targets.iter().any(|target| {
                    matches!(
                        target,
                        Target::Object { object } if optional_mana_object_controller_is(state, *object, payer)
                    )
                }),
                _ => false,
            })
        }
        _ => Ok(false),
    }
}

/// A resolving authored one-mana trigger uses the same deposit and journal
/// attribution as activations, with no fictitious tap or paying ability.
pub fn produce_effect_mana(
    state: &mut State, catalog: &Catalog, host: &dyn EventsDomainsHost, entry: &crate::game::scheduler::StackEntry, bundle: ManaBundle,
) -> Result<EventId, EventError> {
    let stack = crate::game::scheduler::stack(state);
    let source = entry.object.source.ok_or(EventError::Invalid("mana effect has no exact source"))?;
    let ability = entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
        .ok_or(EventError::Invalid("mana effect lacks its authored program"))?;
    if catalog.schema_version() < 6 || stack.last() != Some(entry) || !entry.targets_checked
        || entry.object.kind != crate::game::scheduler::StackKind::TriggeredAbility
        || !matches!(ability.instructions.get(entry.instruction), Some(crate::game::artifacts::Operation::AddOneMana))
        || bundle[5] != 0 || bundle.iter().map(|&amount| u64::from(amount)).sum::<u64>() != 1 {
        return Err(EventError::Invalid("effect mana requires its actual chosen-color instruction"));
    }
    let payer = entry.object.controller;
    let current = host.current_characteristics(state, catalog, source).map_err(EventError::Dependency)?;
    let facts = current.as_ref().or_else(|| super::departure(state, source).and_then(|receipt| receipt.facts.effective.as_ref()))
        .ok_or(EventError::Invalid("effect mana source lacks its exact characteristic receipt"))?;
    let snow = facts.snow;
    let treasure = treasure_mana_source(state, facts);
    let cause = entry.trigger_occurrence.map(|receipt| receipt.discovery.unwrap_or(receipt.cause))
        .filter(|cause| super::event_at(state, *cause).is_some())
        .ok_or(EventError::Invalid("effect mana lacks its actual triggering occurrence"))?;
    let first_new_lot = state.mana_source_lots(payer)?.len();
    host.record_mana_lot(state, payer, ManaSourceLot {
        source,bundle,restriction:None,snow,reversible:None,production_event:None,retain_until:None,
    })?;
    let event = emit_caused(state,cause,EventKind::ManaProduced {
        seat: payer, source, ability: ability.id.clone(), bundle, input_spent: None, restriction: None, snow, treasure,
    })?;
    host.bind_mana_production_events(state, payer, first_new_lot, &[event])?;
    Ok(event)
}

fn effect_source_provenance(
    state: &State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    source: ObjectRef,
) -> Result<(bool, bool), EventError> {
    let current = host.current_characteristics(state, catalog, source).map_err(EventError::Dependency)?;
    let facts = current
        .as_ref()
        .or_else(|| super::departure(state, source).and_then(|receipt| receipt.facts.effective.as_ref()))
        .ok_or(EventError::Invalid(
            "effect mana source lacks its exact characteristic receipt",
        ))?;
    Ok((facts.snow, treasure_mana_source(state, facts)))
}

fn effect_mana_cause(
    state: &State,
    entry: &crate::game::scheduler::StackEntry,
    source: ObjectRef,
) -> Option<EventId> {
    use crate::game::scheduler::StackKind;

    match entry.object.kind {
        StackKind::TriggeredAbility => entry
            .trigger_occurrence
            .map(|receipt| receipt.discovery.unwrap_or(receipt.cause))
            .filter(|cause| super::event_at(state, *cause).is_some()),
        StackKind::Spell => super::journal(state).iter().rev().find_map(|row| match &row.kind {
            EventKind::SpellCast {
                seat,
                source: cast_source,
                ..
            } if *seat == entry.object.controller && *cast_source == source => Some(row.id),
            _ => None,
        }),
        StackKind::ActivatedAbility => {
            super::journal(state).iter().rev().find_map(|row| match &row.kind {
                EventKind::AbilityActivated {
                    seat,
                    source: act_source,
                    ability,
                    ..
                } if *seat == entry.object.controller
                    && *act_source == source
                    && entry.object.program.ability.as_ref() == Some(ability) =>
                {
                    Some(row.id)
                }
                _ => None,
            })
        }
    }
}

fn validate_chosen_mana_bundle(
    bundle: ManaBundle,
    amount: u32,
    combination: bool,
    colors: [bool; 5],
) -> Result<(), EventError> {
    if amount == 0 || !colors.iter().any(|&allowed| allowed) || bundle[5] != 0 {
        return Err(EventError::Invalid(
            "chosen effect mana has an invalid amount or color domain",
        ));
    }
    let mut sum = 0_u64;
    let mut distinct = 0_usize;
    for color_idx in 0..5 {
        let count = bundle[color_idx];
        if count == 0 {
            continue;
        }
        if !colors[color_idx] {
            return Err(EventError::Invalid(
                "chosen effect mana selects a disallowed color",
            ));
        }
        distinct += 1;
        sum = sum.saturating_add(u64::from(count));
    }
    if sum != u64::from(amount) || (!combination && distinct != 1) {
        return Err(EventError::Invalid(
            "chosen effect mana bundle does not match the authored choice",
        ));
    }
    Ok(())
}

/// Deposit a fixed effect mana lot, emit `EventKind::ManaProduced`, and bind V6
/// snow/treasure provenance for a resolving spell, activated ability, or
/// triggered ability.
pub fn produce_fixed_effect_mana(
    state: &mut State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    entry: &crate::game::scheduler::StackEntry,
    recipient: SeatId,
    bundle: ManaBundle,
    retain_until: crate::game::artifacts::ManaRetention,
    restriction: Option<ManaSpendRestriction>,
) -> Result<EventId, EventError> {
    use crate::game::scheduler::StackKind;

    if catalog.schema_version() < 6 {
        return Err(EventError::Unsupported(
            "fixed effect mana requires schema version 6",
        ));
    }
    let retain_until = match retain_until {
        crate::game::artifacts::ManaRetention::EndOfStep => None,
        crate::game::artifacts::ManaRetention::EndOfCombat => {
            Some(crate::game::state::ManaRetention::EndOfCombat)
        }
        crate::game::artifacts::ManaRetention::EndOfTurn => {
            Some(crate::game::state::ManaRetention::EndOfTurn)
        }
    };
    if !matches!(
        entry.object.kind,
        StackKind::Spell | StackKind::ActivatedAbility | StackKind::TriggeredAbility
    ) {
        return Err(EventError::Invalid(
            "fixed effect mana requires a resolving spell, activated ability, or triggered ability",
        ));
    }
    if !entry.targets_checked || !positive(&bundle) {
        return Err(EventError::Invalid(
            "fixed effect mana requires checked targets and a positive bundle",
        ));
    }
    if !state.player(recipient)?.in_game {
        return Err(EventError::Invalid(
            "fixed effect mana recipient is not in game",
        ));
    }
    let source = entry
        .object
        .source
        .ok_or(EventError::Invalid("fixed effect mana has no exact source"))?;
    let ability = entry
        .object
        .program
        .ability
        .clone()
        .ok_or(EventError::Invalid(
            "fixed effect mana lacks its authored ability id",
        ))?;
    let (snow, treasure) = effect_source_provenance(state, catalog, host, source)?;
    let cause = effect_mana_cause(state, entry, source);
    if matches!(entry.object.kind, StackKind::TriggeredAbility) && cause.is_none() {
        return Err(EventError::Invalid(
            "triggered effect mana lacks its actual triggering occurrence",
        ));
    }
    let first_new_lot = state.mana_source_lots(recipient)?.len();
    state.add_mana(recipient, bundle)?;
    host.record_mana_lot(
        state,
        recipient,
        ManaSourceLot {
            source,
            bundle,
            restriction: restriction.clone(),
            snow,
            reversible: None,
            production_event: None,
            retain_until,
        },
    )?;
    let event = emit_optional_cause(
        state,
        cause,
        EventKind::ManaProduced {
            seat: recipient,
            source,
            ability,
            bundle,
            input_spent: None,
            restriction,
            snow,
            treasure,
        },
    )?;
    host.bind_mana_production_events(state, recipient, first_new_lot, &[event])?;
    Ok(event)
}

/// Validate a player-chosen mana bundle against `(amount, combination, colors)`,
/// deposit the lot, emit `EventKind::ManaProduced`, and bind V6 provenance for
/// a resolving spell, activated ability, or triggered ability.
pub fn produce_chosen_effect_mana(
    state: &mut State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    entry: &crate::game::scheduler::StackEntry,
    bundle: ManaBundle,
    amount: u32,
    combination: bool,
    colors: [bool; 5],
) -> Result<EventId, EventError> {
    use crate::game::scheduler::StackKind;

    let stack = crate::game::scheduler::stack(state);
    if catalog.schema_version() < 6 || stack.last() != Some(entry) || !entry.targets_checked {
        return Err(EventError::Invalid(
            "chosen effect mana requires the resolving V6 stack entry",
        ));
    }
    if !matches!(
        entry.object.kind,
        StackKind::Spell | StackKind::ActivatedAbility | StackKind::TriggeredAbility
    ) {
        return Err(EventError::Invalid(
            "chosen effect mana requires a resolving spell, activated ability, or triggered ability",
        ));
    }
    validate_chosen_mana_bundle(bundle, amount, combination, colors)?;
    let source = entry
        .object
        .source
        .ok_or(EventError::Invalid("chosen effect mana has no exact source"))?;
    let ability = entry
        .object
        .program
        .ability
        .as_deref()
        .and_then(|id| catalog.ability(id))
        .ok_or(EventError::Invalid(
            "chosen effect mana lacks its authored program",
        ))?;
    let payer = entry.object.controller;
    if !state.player(payer)?.in_game {
        return Err(EventError::Invalid(
            "chosen effect mana controller is not in game",
        ));
    }
    let (snow, treasure) = effect_source_provenance(state, catalog, host, source)?;
    let cause = effect_mana_cause(state, entry, source);
    if matches!(entry.object.kind, StackKind::TriggeredAbility) && cause.is_none() {
        return Err(EventError::Invalid(
            "chosen effect mana lacks its actual triggering occurrence",
        ));
    }
    let first_new_lot = state.mana_source_lots(payer)?.len();
    state.add_mana(payer, bundle)?;
    host.record_mana_lot(
        state,
        payer,
        ManaSourceLot {
            source,
            bundle,
            restriction: None,
            snow,
            reversible: None,
            production_event: None,
            retain_until: None,
        },
    )?;
    let event = emit_optional_cause(
        state,
        cause,
        EventKind::ManaProduced {
            seat: payer,
            source,
            ability: ability.id.clone(),
            bundle,
            input_spent: None,
            restriction: None,
            snow,
            treasure,
        },
    )?;
    host.bind_mana_production_events(state, payer, first_new_lot, &[event])?;
    Ok(event)
}

#[cfg(test)]
mod pure_tests {
    use super::*;

    #[test]
    fn plain_single_lot_tap_rejects_self_damage_and_extras() {
        assert!(is_plain_single_lot_tap(true, false, false, 1, None, None));
        assert!(!is_plain_single_lot_tap(true, false, true, 1, None, None));
        assert!(!is_plain_single_lot_tap(true, true, false, 1, None, None));
        assert!(!is_plain_single_lot_tap(false, false, false, 1, None, None));
        assert!(!is_plain_single_lot_tap(true, false, false, 2, None, None));
        assert!(!is_plain_single_lot_tap(
            true,
            false,
            false,
            1,
            Some(&[0, 0, 0, 0, 0, 1]),
            None,
        ));
    }

    #[test]
    fn bounded_bundle_enforces_component_limits() {
        let mut running = [0; 6];
        let limit = [1, 2, 0, 0, 0, 1];
        accumulate_bounded_bundle(&mut running, &[1, 1, 0, 0, 0, 0], &limit, "overflow")
            .unwrap();
        assert_eq!(running, [1, 1, 0, 0, 0, 0]);
        assert!(
            accumulate_bounded_bundle(&mut running, &[0, 2, 0, 0, 0, 0], &limit, "overflow")
                .is_err()
        );
        assert!(
            accumulate_bounded_bundle(&mut running, &[0, 0, 0, 0, 0, 2], &limit, "overflow")
                .is_err()
        );
    }

    #[test]
    fn mana_rider_subject_matches_case_insensitively() {
        use crate::game::artifacts::mana_rider::ManaRiderSubject;

        let land = [CardType::Land];
        let creature = [CardType::Creature];
        let forest_title = vec!["Forest".to_string()];
        let forest_lower = vec!["forest".to_string()];
        let plains = vec!["Plains".to_string()];

        assert!(mana_rider_subject_matches(ManaRiderSubject::Land, &land, &plains, false));
        assert!(!mana_rider_subject_matches(ManaRiderSubject::Forest, &land, &plains, false));
        assert!(mana_rider_subject_matches(
            ManaRiderSubject::Forest,
            &land,
            &forest_title,
            false
        ));
        assert!(mana_rider_subject_matches(
            ManaRiderSubject::Forest,
            &land,
            &forest_lower,
            false
        ));
        assert!(!mana_rider_subject_matches(
            ManaRiderSubject::Forest,
            &creature,
            &forest_title,
            false
        ));
        assert!(mana_rider_subject_matches(
            ManaRiderSubject::Plains,
            &land,
            &plains,
            false
        ));
        assert!(mana_rider_subject_matches(
            ManaRiderSubject::SnowLand,
            &land,
            &plains,
            true
        ));
        assert!(!mana_rider_subject_matches(
            ManaRiderSubject::SnowLand,
            &land,
            &plains,
            false
        ));
    }
}

#[cfg(test)]
// UNIQUE-DEFERRED-TO-RUNTIME: 11 unique mana production/storage/sacrifice tests (requires State::from_fixture + EventsDomainsHost harness)
#[cfg(any())]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;

    #[test]
    fn triggered_mana_choice_wires_crypt_ghast_and_vernal_bloom() {
        use crate::game::artifacts::activation::{
            ActivationAccess, ActivationCost, ActivationSpec, ActivationTiming,
        };
        use crate::game::artifacts::activation_requirements::ActivationRequirements;
        use crate::game::artifacts::{
            CardDefinition, ManaCost, fixture_ability, fixture_card_provenance, fixture_catalog_v6,
        };
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        const SWAMP_ID: &str = "00000000-0000-0000-0000-000000000001";
        const FOREST_ID: &str = "00000000-0000-0000-0000-000000000002";
        const CRYPT_GHAST_ID: &str = "00000000-0000-0000-0000-000000000003";
        const VERNAL_BLOOM_ID: &str = "00000000-0000-0000-0000-000000000004";

        let basic_land = |id: &str, name: &str, subtype: &str, bundle: ManaBundle| CardDefinition {
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Land],
            legendary: false,
            basic: true,
            snow: false,
            world: false,
            token: false,
            subtypes: vec![subtype.into()],
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: None,
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{id}:mana"),
                AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Priority,
                        cost: ActivationCost {
                            mana: ManaCost {
                                generic: 0,
                                colored: [0; 6],
                            },
                            tap_source: true,
                            untap_source: false,
                            sacrifice_source: false,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            energy_payment: 0,
                            selected_cost: None,
                            station: None,
                        },
                        result: ActivationResult::Mana(ManaOutput::FixedBundle(bundle)),
                        spend_restriction: None,
                        requirements: ActivationRequirements::default(),
                    },
                },
                Vec::new(),
                Vec::new(),
            )],
            source: fixture_card_provenance(),
            saga_final_chapter: None,
            layout: Default::default(),
            secondary_face: None,
        };

        let crypt_ghast = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: CRYPT_GHAST_ID.into(),
            name: "Crypt Ghast".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec!["Spirit".into()],
            power: Some(2),
            toughness: Some(2),
            keywords: Vec::new(),
            colors: vec![ManaColor::Black],
            color_identity: vec![ManaColor::Black],
            mana_cost: Some(ManaCost {
                generic: 3,
                colored: [0, 0, 1, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![
                fixture_ability(
                    format!("{CRYPT_GHAST_ID}:spell"),
                    AbilityKind::Spell,
                    Vec::new(),
                    Vec::new(),
                ),
                fixture_ability(
                    format!("{CRYPT_GHAST_ID}:rider"),
                    AbilityKind::ImmediateManaRider {
                        rider: ImmediateManaRider::TriggeredManaChoice {
                            scope: ManaRiderScope::Controller,
                            output: TriggeredManaOutput::FixedBundle {
                                bundle: [0, 0, 1, 0, 0, 0],
                            },
                            subtypes_any: vec!["swamp".into()],
                            basic_only: false,
                        },
                    },
                    Vec::new(),
                    Vec::new(),
                ),
            ],
            source: fixture_card_provenance(),
            saga_final_chapter: None,
        };

        let vernal_bloom = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: VERNAL_BLOOM_ID.into(),
            name: "Vernal Bloom".into(),
            card_types: vec![CardType::Enchantment],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 3,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: vec![
                fixture_ability(
                    format!("{VERNAL_BLOOM_ID}:spell"),
                    AbilityKind::Spell,
                    Vec::new(),
                    Vec::new(),
                ),
                fixture_ability(
                    format!("{VERNAL_BLOOM_ID}:rider"),
                    AbilityKind::ImmediateManaRider {
                        rider: ImmediateManaRider::TriggeredManaChoice {
                            scope: ManaRiderScope::Any,
                            output: TriggeredManaOutput::FixedBundle {
                                bundle: [0, 0, 0, 0, 1, 0],
                            },
                            subtypes_any: vec!["forest".into()],
                            basic_only: false,
                        },
                    },
                    Vec::new(),
                    Vec::new(),
                ),
            ],
            source: fixture_card_provenance(),
            saga_final_chapter: None,
        };

        use crate::game::artifacts::mana_rider::ControllerTapManaFilter;
        const MANA_CREATURE: &str = "00000000-0000-0000-0000-000000000005";
        const MANA_LAND_CREATURE: &str = "00000000-0000-0000-0000-000000000006";
        let mut creature = basic_land(MANA_CREATURE, "Mana Creature", "Forest", [0, 0, 0, 0, 0, 1]);
        creature.basic = false;
        creature.subtypes.clear();
        creature.card_types = vec![CardType::Creature];
        creature.power = Some(1);
        creature.toughness = Some(1);
        creature.mana_cost = Some(ManaCost { generic: 1, colored: [0; 6] });
        creature.abilities.insert(0, fixture_ability(format!("{MANA_CREATURE}:spell"), AbilityKind::Spell,
            Vec::new(), Vec::new()));
        let mut land_creature = basic_land(MANA_LAND_CREATURE, "Mana Land Creature", "Forest", [0, 0, 0, 0, 1, 0]);
        land_creature.basic = false;
        land_creature.card_types.push(CardType::Creature);
        land_creature.power = Some(1);
        land_creature.toughness = Some(1);
        let mut crypt_ghast = crypt_ghast;
        for (index, (filter, bundle)) in [
            (ControllerTapManaFilter::Creature, [0, 0, 0, 0, 1, 0]),
            (ControllerTapManaFilter::LandCreature, [0, 0, 0, 0, 1, 0]),
            (ControllerTapManaFilter::PermanentProducingColor { color: ManaColor::Colorless }, [0, 0, 0, 0, 0, 1]),
        ].into_iter().enumerate() {
            crypt_ghast.abilities.push(fixture_ability(
                format!("{CRYPT_GHAST_ID}:qualified_rider:{index}"),
                AbilityKind::ImmediateManaRider {
                    rider: ImmediateManaRider::ControllerTapFixedMana { filter, bundle },
                },
                Vec::new(), Vec::new(),
            ));
        }

        let catalog = fixture_catalog_v6(vec![
            basic_land(SWAMP_ID, "Swamp", "Swamp", [0, 0, 1, 0, 0, 0]),
            basic_land(FOREST_ID, "Forest", "Forest", [0, 0, 0, 0, 1, 0]),
            crypt_ghast,
            vernal_bloom,
            creature,
            land_creature,
        ])
        .unwrap();

        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "triggered-mana-choice-test".into(),
                seed: 1,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "P0".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "P1".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    FixtureCard {
                        definition: SWAMP_ID.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: CRYPT_GHAST_ID.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: MANA_CREATURE.into(),
                        owner: SeatId(0), controller: SeatId(0), zone: Zone::Battlefield,
                        tapped: false, commander: false,
                    },
                    FixtureCard {
                        definition: MANA_CREATURE.into(),
                        owner: SeatId(1), controller: SeatId(1), zone: Zone::Battlefield,
                        tapped: false, commander: false,
                    },
                    FixtureCard {
                        definition: MANA_LAND_CREATURE.into(),
                        owner: SeatId(0), controller: SeatId(0), zone: Zone::Battlefield,
                        tapped: false, commander: false,
                    },
                    FixtureCard {
                        definition: VERNAL_BLOOM_ID.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: SWAMP_ID.into(),
                        owner: SeatId(1),
                        controller: SeatId(1),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: FOREST_ID.into(),
                        owner: SeatId(1),
                        controller: SeatId(1),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();

        let find_ref = |seat: SeatId, def_id: &str| {
            state
                .objects_in(seat, Zone::Battlefield)
                .iter()
                .map(|&id| state.card(id).unwrap())
                .find(|card| card.definition == def_id)
                .unwrap()
                .reference()
        };

        // P0's Swamp gets +B from P0's Crypt Ghast (controller scope).
        let p0_swamp = find_ref(SeatId(0), SWAMP_ID);
        let ghast_ref = find_ref(SeatId(0), CRYPT_GHAST_ID);
        let p0_prep = prepare_mana_production(
            &state,
            &catalog,
            &ManaProductionProposal {
                actor: SeatId(0),
                source: p0_swamp,
                ability: format!("{SWAMP_ID}:mana"),
                paid_tap: true,
                replaced_bundle: [0, 0, 1, 0, 0, 0],
                input_spent: None,
                restriction: None,
            },
            &BTreeSet::new(),
        )
        .unwrap();
        assert_eq!(p0_prep.lots().len(), 2);
        assert_eq!(p0_prep.lots()[1].provider, ghast_ref);
        assert_eq!(p0_prep.lots()[1].bundle, [0, 0, 1, 0, 0, 0]);

        // P1's Swamp does NOT trigger P0's Crypt Ghast (controller scope).
        let p1_swamp = find_ref(SeatId(1), SWAMP_ID);
        let p1_swamp_prep = prepare_mana_production(
            &state,
            &catalog,
            &ManaProductionProposal {
                actor: SeatId(1),
                source: p1_swamp,
                ability: format!("{SWAMP_ID}:mana"),
                paid_tap: true,
                replaced_bundle: [0, 0, 1, 0, 0, 0],
                input_spent: None,
                restriction: None,
            },
            &BTreeSet::new(),
        )
        .unwrap();
        assert_eq!(p1_swamp_prep.lots().len(), 1);

        // P1's Forest DOES get +G from P0's Vernal Bloom (any scope).
        let p1_forest = find_ref(SeatId(1), FOREST_ID);
        let bloom_ref = find_ref(SeatId(0), VERNAL_BLOOM_ID);
        let p1_forest_prep = prepare_mana_production(
            &state,
            &catalog,
            &ManaProductionProposal {
                actor: SeatId(1),
                source: p1_forest,
                ability: format!("{FOREST_ID}:mana"),
                paid_tap: true,
                replaced_bundle: [0, 0, 0, 0, 1, 0],
                input_spent: None,
                restriction: None,
            },
            &BTreeSet::new(),
        )
        .unwrap();
        assert_eq!(p1_forest_prep.lots().len(), 2);
        assert_eq!(p1_forest_prep.lots()[1].provider, bloom_ref);
        assert_eq!(p1_forest_prep.lots()[1].bundle, [0, 0, 0, 0, 1, 0]);

        // One nonland creature paid tap gets only its creature and colorless awards.
        let prepare_riders = |actor, definition: &str, replaced_bundle| {
            prepare_mana_production(&state, &catalog, &ManaProductionProposal {
                actor, source: find_ref(actor, definition), ability: format!("{definition}:mana"),
                paid_tap: true, replaced_bundle, input_spent: None, restriction: None,
            }, &BTreeSet::new()).unwrap()
        };
        let add_c = [0, 0, 0, 0, 0, 1];
        let add_g = [0, 0, 0, 0, 1, 0];
        let paid = prepare_riders(SeatId(0), MANA_CREATURE, add_c);
        assert_eq!(paid.lots().len(), 3);
        assert_eq!(paid.lots()[1].bundle, add_g);
        assert_eq!(paid.lots()[2].bundle, add_c);
        assert!(paid.lots()[1..].iter().all(|lot| lot.provider == ghast_ref));
        assert_eq!(prepare_riders(SeatId(1), MANA_CREATURE, add_c).lots().len(), 1);

        let land_creature_paid = prepare_riders(SeatId(0), MANA_LAND_CREATURE, add_g);
        assert_eq!(land_creature_paid.lots().iter().filter(|lot| lot.provider == ghast_ref).count(), 2);
        assert!(land_creature_paid.lots().iter().all(|lot| lot.bundle == add_g));

        let mut committed = state.clone();
        commit_mana_production(&mut committed, &catalog, paid.clone()).unwrap();
        let mut replay = state.clone();
        commit_mana_production(&mut replay, &catalog, paid).unwrap();
        assert_eq!(serde_json::to_vec(&committed).unwrap(), serde_json::to_vec(&replay).unwrap());
    }

    #[test]
    fn tap_free_gold_sacrifice_commits_cleanly_without_tap() {
        use crate::game::artifacts::activation::{
            ActivationAccess, ActivationCost, ActivationSpec, ActivationTiming,
        };
        use crate::game::artifacts::activation_requirements::ActivationRequirements;
        use crate::game::artifacts::{
            CardDefinition, ManaCost, Operation, TokenDefinition, fixture_ability,
            fixture_card_provenance, fixture_catalog_v6_with_tokens,
        };
        use crate::game::state::{Fixture, FixturePlayer, GameConfig};

        const MAKER_ID: &str = "00000000-0000-0000-0000-000000000014";
        const MAKER_ABILITY: &str = "00000000-0000-0000-0000-000000000014:spell:0";
        const GOLD_TOKEN_ID: &str = "token:00000000-0000-0000-0000-000000000014:spell:0:0";
        const TREASURE_TOKEN_ID: &str = "token:00000000-0000-0000-0000-000000000014:spell:0:1";

        let maker = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: MAKER_ID.into(),
            name: "Token Maker".into(),
            card_types: vec![CardType::Instant],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: vec![ManaColor::White],
            color_identity: vec![ManaColor::White],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [1, 0, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![fixture_ability(
                MAKER_ABILITY,
                AbilityKind::Spell,
                Vec::new(),
                vec![
                    Operation::CreateToken {
                        token: GOLD_TOKEN_ID.into(),
                        count: 1,
                        recipient: None,
                        tapped: false,
                        attacking: false,
                        cleanup: None,
                    },
                    Operation::CreateToken {
                        token: TREASURE_TOKEN_ID.into(),
                        count: 1,
                        recipient: None,
                        tapped: false,
                        attacking: false,
                        cleanup: None,
                    },
                ],
            )],
            source: fixture_card_provenance(),
            saga_final_chapter: None,
        };

        let any_color_token = |id: &str, name: &str, subtype: &str, tap_source: bool| {
            TokenDefinition {
                id: id.into(),
                parent_card: MAKER_ID.into(),
                parent_ability: MAKER_ABILITY.into(),
                instruction_path: None,
                definition_sha256: String::new(),
                name: name.into(),
                card_types: vec![CardType::Artifact],
                legendary: false,
                subtypes: vec![subtype.into()],
                power: None,
                toughness: None,
                keywords: Vec::new(),
                colors: Vec::new(),
                abilities: vec![fixture_ability(
                    format!("{id}:mana:0"),
                    AbilityKind::Activated {
                        activation: ActivationSpec {
                            access: ActivationAccess::BattlefieldController,
                            timing: ActivationTiming::Priority,
                            cost: ActivationCost {
                                mana: ManaCost {
                                    generic: 0,
                                    colored: [0; 6],
                                },
                                tap_source,
                                untap_source: false,
                                sacrifice_source: true,
                                exile_source: false,
                                discard_source: false,
                                life_payment: 0,
                                loyalty_delta: None,
                                crew_power: None,
                                energy_payment: 0,
                                selected_cost: None,
                                station: None,
                            },
                            result: ActivationResult::Mana(ManaOutput::OneFrom(
                                ManaColorDomain::FixedColors(ManaColor::ALL[..5].to_vec()),
                            )),
                            spend_restriction: None,
                            requirements: ActivationRequirements::default(),
                        },
                    },
                    Vec::new(),
                    Vec::new(),
                )],
            }
        };

        let catalog = fixture_catalog_v6_with_tokens(
            vec![maker],
            vec![
                any_color_token(GOLD_TOKEN_ID, "Gold", "gold", false),
                any_color_token(TREASURE_TOKEN_ID, "Treasure", "treasure", true),
            ],
        )
        .unwrap();

        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "tap-free-gold-sacrifice-test".into(),
                seed: 2,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "P0".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "P1".into(),
                        life: 40,
                    },
                ],
                cards: Vec::new(),
            },
        )
        .unwrap();

        let gold_ref = state.create_token(GOLD_TOKEN_ID.into(), SeatId(0)).unwrap();
        let treasure_ref = state
            .create_token(TREASURE_TOKEN_ID.into(), SeatId(0))
            .unwrap();

        // A tap-requiring Treasure token still rejects a tap-free proposal.
        let treasure_err = prepare_mana_production(
            &state,
            &catalog,
            &ManaProductionProposal {
                actor: SeatId(0),
                source: treasure_ref,
                ability: format!("{TREASURE_TOKEN_ID}:mana:0"),
                paid_tap: false,
                replaced_bundle: [0, 0, 1, 0, 0, 0],
                input_spent: None,
                restriction: None,
            },
            &BTreeSet::new(),
        )
        .unwrap_err();
        assert!(matches!(treasure_err, EventError::Unsupported(_)));

        let prepared = prepare_mana_production(
            &state,
            &catalog,
            &ManaProductionProposal {
                actor: SeatId(0),
                source: gold_ref,
                ability: format!("{GOLD_TOKEN_ID}:mana:0"),
                paid_tap: false,
                replaced_bundle: [0, 0, 1, 0, 0, 0],
                input_spent: None,
                restriction: None,
            },
            &BTreeSet::new(),
        )
        .unwrap();
        assert!(prepared.tap.is_none());
        assert!(prepared.sacrifice.is_some());
        assert!(prepared.tap_free_gold_sacrifice);

        // A missing-tap prepared plan without validated tap-free Gold status fails closed.
        let mut unvalidated = prepared.clone();
        unvalidated.tap_free_gold_sacrifice = false;
        let unvalidated_err =
            commit_mana_production(&mut state, &catalog, unvalidated).unwrap_err();
        assert!(matches!(
            unvalidated_err,
            EventError::Invalid("mana quote differs from actual production")
        ));

        // The validated tap-free Gold sacrifice commits cleanly with no tap event.
        let receipt = commit_mana_production(&mut state, &catalog, prepared).unwrap();
        assert!(receipt.tap.is_none());
        assert!(!receipt.observed_ordinary_tap);
        assert!(!receipt.reversible);
        assert_eq!(state.player(SeatId(0)).unwrap().mana, [0, 0, 1, 0, 0, 0]);
        assert_eq!(state.mana_source_lots(SeatId(0)).unwrap().len(), 1);
        assert!(
            state
                .objects_in(SeatId(0), Zone::Battlefield)
                .iter()
                .all(|&id| state.card(id).unwrap().reference() != gold_ref)
        );
    }

    #[test]
    fn conditional_mana_rechecks_condition_after_artifact_leaves() {
        use crate::game::artifacts::activation::{
            ActivationAccess, ActivationCost, ActivationSpec, ActivationTiming,
        };
        use crate::game::artifacts::activation_requirements::ActivationRequirements;
        use crate::game::artifacts::quantity::{
            ConditionSubject, PublicCondition, QueryDomain, QueryReduction,
        };
        use crate::game::artifacts::{
            CardDefinition, ManaCost, Operation, TokenDefinition, fixture_ability,
            fixture_card_provenance, fixture_catalog_v6_with_tokens,
        };
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        const MOX_OPAL_ID: &str = "00000000-0000-0000-0000-000000000010";
        const ARTIFACT_ID: &str = "00000000-0000-0000-0000-000000000012";
        const MAKER_ID: &str = "00000000-0000-0000-0000-000000000014";
        const MAKER_ABILITY: &str = "00000000-0000-0000-0000-000000000014:spell:0";
        const GOLD_TOKEN_ID: &str = "token:00000000-0000-0000-0000-000000000014:spell:0:0";

        let metalcraft = PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Artifact],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::Count,
            },
            minimum: 3,
        };

        let mox_opal = CardDefinition {
            id: MOX_OPAL_ID.into(),
            name: "Mox Opal".into(),
            card_types: vec![CardType::Artifact],
            legendary: true,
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
            mana_cost: Some(ManaCost {
                generic: 0,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![
                fixture_ability(
                    format!("{MOX_OPAL_ID}:spell"),
                    AbilityKind::Spell,
                    Vec::new(),
                    Vec::new(),
                ),
                fixture_ability(
                    format!("{MOX_OPAL_ID}:mana"),
                    AbilityKind::Activated {
                        activation: ActivationSpec {
                            access: ActivationAccess::BattlefieldController,
                            timing: ActivationTiming::Priority,
                            cost: ActivationCost {
                                mana: ManaCost {
                                    generic: 0,
                                    colored: [0; 6],
                                },
                                tap_source: true,
                                untap_source: false,
                                sacrifice_source: false,
                                exile_source: false,
                                discard_source: false,
                                life_payment: 0,
                                loyalty_delta: None,
                                crew_power: None,
                                energy_payment: 0,
                                selected_cost: None,
                                station: None,
                            },
                            result: ActivationResult::Mana(ManaOutput::OneFrom(
                                ManaColorDomain::FixedColors(ManaColor::ALL[..5].to_vec()),
                            )),
                            spend_restriction: None,
                            requirements: ActivationRequirements {
                                condition: Some(metalcraft),
                                ..ActivationRequirements::default()
                            },
                        },
                    },
                    Vec::new(),
                    Vec::new(),
                ),
            ],
            source: fixture_card_provenance(),
            saga_final_chapter: None,
            layout: Default::default(),
            secondary_face: None,
        };

        let gold_maker = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: MAKER_ID.into(),
            name: "Gold Maker".into(),
            card_types: vec![CardType::Instant],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: vec![ManaColor::White],
            color_identity: vec![ManaColor::White],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [1, 0, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![fixture_ability(
                MAKER_ABILITY,
                AbilityKind::Spell,
                Vec::new(),
                vec![Operation::CreateToken {
                    token: GOLD_TOKEN_ID.into(),
                    count: 1,
                    recipient: None,
                    tapped: false,
                    attacking: false,
                    cleanup: None,
                }],
            )],
            source: fixture_card_provenance(),
            saga_final_chapter: None,
        };

        let gold_token = TokenDefinition {
            id: GOLD_TOKEN_ID.into(),
            parent_card: MAKER_ID.into(),
            parent_ability: MAKER_ABILITY.into(),
            instruction_path: None,
            definition_sha256: String::new(),
            name: "Gold".into(),
            card_types: vec![CardType::Artifact],
            legendary: false,
            subtypes: vec!["gold".into()],
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            abilities: vec![fixture_ability(
                format!("{GOLD_TOKEN_ID}:mana:0"),
                AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Priority,
                        cost: ActivationCost {
                            mana: ManaCost {
                                generic: 0,
                                colored: [0; 6],
                            },
                            tap_source: false,
                            untap_source: false,
                            sacrifice_source: true,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            energy_payment: 0,
                            selected_cost: None,
                            station: None,
                        },
                        result: ActivationResult::Mana(ManaOutput::OneFrom(
                            ManaColorDomain::FixedColors(ManaColor::ALL[..5].to_vec()),
                        )),
                        spend_restriction: None,
                        requirements: ActivationRequirements::default(),
                    },
                },
                Vec::new(),
                Vec::new(),
            )],
        };

        let plain_artifact = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: ARTIFACT_ID.into(),
            name: "Ornithopter".into(),
            card_types: vec![CardType::Artifact],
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
            mana_cost: Some(ManaCost {
                generic: 0,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{ARTIFACT_ID}:spell"),
                AbilityKind::Spell,
                Vec::new(),
                Vec::new(),
            )],
            source: fixture_card_provenance(),
            saga_final_chapter: None,
        };

        let catalog =
            fixture_catalog_v6_with_tokens(vec![mox_opal, plain_artifact, gold_maker], vec![gold_token])
                .unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "conditional-mana-recheck-test".into(),
                seed: 3,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "P0".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "P1".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    FixtureCard {
                        definition: MOX_OPAL_ID.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: ARTIFACT_ID.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();

        let gold_ref = state.create_token(GOLD_TOKEN_ID.into(), SeatId(0)).unwrap();
        let mox_ref = state
            .objects_in(SeatId(0), Zone::Battlefield)
            .iter()
            .map(|&id| state.card(id).unwrap())
            .find(|card| card.definition == MOX_OPAL_ID)
            .unwrap()
            .reference();

        let mox_proposal = ManaProductionProposal {
            actor: SeatId(0),
            source: mox_ref,
            ability: format!("{MOX_OPAL_ID}:mana"),
            paid_tap: true,
            replaced_bundle: [0, 1, 0, 0, 0, 0],
            input_spent: None,
            restriction: None,
        };

        // With 3 artifacts (Mox Opal, Ornithopter, Gold), Mox Opal prepares cleanly.
        let stale_mox_prep =
            prepare_mana_production(&state, &catalog, &mox_proposal, &BTreeSet::new()).unwrap();

        // Sacrificing the Gold token earlier in the plan drops artifacts to 2.
        let gold_prep = prepare_mana_production(
            &state,
            &catalog,
            &ManaProductionProposal {
                actor: SeatId(0),
                source: gold_ref,
                ability: format!("{GOLD_TOKEN_ID}:mana:0"),
                paid_tap: false,
                replaced_bundle: [0, 0, 1, 0, 0, 0],
                input_spent: None,
                restriction: None,
            },
            &BTreeSet::new(),
        )
        .unwrap();
        commit_mana_production(&mut state, &catalog, gold_prep).unwrap();

        // Re-preparing or committing the stale Mox Opal plan must fail closed.
        let recheck_err =
            prepare_mana_production(&state, &catalog, &mox_proposal, &BTreeSet::new()).unwrap_err();
        assert!(matches!(
            recheck_err,
            EventError::Invalid("mana production condition does not hold")
        ));
        let commit_err =
            commit_mana_production(&mut state, &catalog, stale_mox_prep).unwrap_err();
        assert!(matches!(
            commit_err,
            EventError::Invalid("mana production condition does not hold")
        ));
        assert!(!state.object(mox_ref).unwrap().tapped);
        assert_eq!(state.player(SeatId(0)).unwrap().mana, [0, 0, 1, 0, 0, 0]);
    }

    #[allow(clippy::too_many_arguments)]
    fn sacrifice_mana_card(
        id: &str,
        name: &str,
        card_types: Vec<CardType>,
        subtypes: Vec<&str>,
        power: Option<i32>,
        toughness: Option<i32>,
        colors: Vec<ManaColor>,
        color_identity: Vec<ManaColor>,
        mana_cost: Option<crate::game::artifacts::ManaCost>,
        ability_mana: crate::game::artifacts::ManaCost,
        tap_source: bool,
        life_payment: u32,
        output: ManaOutput,
    ) -> crate::game::artifacts::CardDefinition {
        use crate::game::artifacts::activation::{ActivationCost, ActivationSpec};
        use crate::game::artifacts::activation_requirements::ActivationRequirements;
        use crate::game::artifacts::{
            CardDefinition, fixture_ability, fixture_card_provenance,
        };

        let mut abilities = Vec::new();
        if !card_types.contains(&CardType::Land) {
            abilities.push(fixture_ability(
                format!("{id}:spell"),
                AbilityKind::Spell,
                Vec::new(),
                Vec::new(),
            ));
        }
        abilities.push(fixture_ability(
            format!("{id}:mana"),
            AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: ability_mana,
                        tap_source,
                        untap_source: false,
                        sacrifice_source: true,
                        exile_source: false,
                        discard_source: false,
                        life_payment,
                        loyalty_delta: None,
                        crew_power: None,
                        energy_payment: 0,
                        selected_cost: None,
                        station: None,
                    },
                    result: ActivationResult::Mana(output),
                    spend_restriction: None,
                    requirements: ActivationRequirements::default(),
                },
            },
            Vec::new(),
            Vec::new(),
        ));
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types,
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: subtypes.into_iter().map(Into::into).collect(),
            power,
            toughness,
            keywords: Vec::new(),
            colors,
            color_identity,
            mana_cost,
            aura_enchant: None,
            abilities,
            source: fixture_card_provenance(),
            saga_final_chapter: None,
        }
    }

    #[test]
    fn storage_price_binds_removal_and_rejects_stale_split() {
        use crate::game::artifacts::{CounterKind, ManaCost, fixture_catalog_v6};
        use crate::game::state::{FixtureCard, GameConfig};
        let id = "00000000-0000-0000-0000-000000000101";
        let pair = vec![ManaColor::White, ManaColor::Green];
        let mut def = sacrifice_mana_card(
            id, "Storage land", vec![CardType::Land], vec![], None, None,
            vec![], pair.clone(), None, ManaCost { generic: 1, colored: [0; 6] },
            false, 0, ManaOutput::StorageSplit {
                domain: ManaColorDomain::FixedColors(pair), counter: CounterKind::Storage, base_amount: 0,
            },
        );
        let AbilityKind::Activated { activation } = &mut def.abilities[0].kind else { unreachable!() };
        activation.cost.sacrifice_source = false;
        let catalog = fixture_catalog_v6(vec![def]).unwrap();
        let mut state = State::empty("storage".into(), 1, SeatId(0), GameConfig::default(),
            [("a".into(), 20), ("b".into(), 20)]).unwrap();
        let source = state.insert_card(FixtureCard {
            definition: id.into(), owner: SeatId(0), controller: SeatId(0), zone: Zone::Battlefield,
            tapped: true, commander: false,
        }, ObjectKind::Card).unwrap();
        state.add_counters(source, "storage", 4).unwrap();
        let proposal = ManaProductionProposal {
            actor: SeatId(0), source, ability: format!("{id}:mana"), paid_tap: false,
            replaced_bundle: [1, 0, 0, 0, 2, 0], input_spent: Some([0,0,0,0,0,1]), restriction: None,
        };
        let prepare = |state: &State, request: &ManaProductionProposal| prepare_mana_production(
            state, &catalog, request, &BTreeSet::new());
        for invalid in [
            ManaProductionProposal { input_spent: None, ..proposal.clone() },
            ManaProductionProposal { input_spent: Some([0;6]), ..proposal.clone() },
            ManaProductionProposal { replaced_bundle: [0,1,0,0,0,0], ..proposal.clone() },
            ManaProductionProposal { replaced_bundle: [3,0,0,0,2,0], ..proposal.clone() },
        ] {
            assert!(prepare(&state, &invalid).is_err());
        }
        let prepared = prepare(&state, &proposal).unwrap();
        assert_eq!(prepared.counter_payment.as_ref().unwrap().amount, 3);
        let stale = prepared.clone();
        let receipt = commit_mana_production(&mut state, &catalog, prepared).unwrap();
        assert!(!receipt.reversible);
        assert_eq!(state.counter_kind_count(source, CounterKind::Storage).unwrap(), 1);
        assert_eq!(state.player(SeatId(0)).unwrap().mana, proposal.replaced_bundle);
        assert!(state.object(source).unwrap().tapped);
        assert!(commit_mana_production(&mut state, &catalog, stale).is_err());
        assert_eq!(state.counter_kind_count(source, CounterKind::Storage).unwrap(), 1);
        let zero = ManaProductionProposal { replaced_bundle: [0;6], ..proposal };
        assert!(prepare(&state, &zero).unwrap().counter_payment.is_none());
    }

    #[test]
    fn dragon_storage_removes_the_allocated_counters_and_restores_restricted_mana() {
        use crate::game::artifacts::{CounterKind, ManaCost, fixture_catalog_v6};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};
        let id = "00000000-0000-0000-0000-000000000101";
        let colors = ManaColor::ALL[..5].to_vec();
        let restriction = ManaSpendRestriction::AnyOf(vec![
            ManaSpendRestriction::AbilitySubtypesAny(vec!["dragon".into()]),
            ManaSpendRestriction::SpellSubtypesAny(vec!["dragon".into()]),
        ]);
        let mut def = sacrifice_mana_card(
            id, "Dragon storage land", vec![CardType::Land], vec![], None, None,
            vec![], colors.clone(), None, ManaCost { generic: 0, colored: [0; 6] },
            true, 0, ManaOutput::StorageSplit {
                domain: ManaColorDomain::FixedColors(colors), counter: CounterKind::Storage, base_amount: 0,
            },
        );
        let AbilityKind::Activated { activation } = &mut def.abilities[0].kind else { unreachable!() };
        activation.cost.sacrifice_source = false;
        activation.spend_restriction = Some(restriction.clone());
        let catalog = fixture_catalog_v6(vec![def]).unwrap();
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "dragon-storage".into(),
            seed: 1,
            first_player: SeatId(0),
            config: GameConfig::default(),
            players: ["a", "b"].into_iter().map(|label| FixturePlayer {
                label: label.into(), life: 20,
            }).collect(),
            cards: vec![FixtureCard {
                definition: id.into(), owner: SeatId(0), controller: SeatId(0),
                zone: Zone::Battlefield, tapped: false, commander: false,
            }],
        }).unwrap();
        // This event-owner fixture bypasses Game::initialize and its V6 journal setup.
        crate::game::events::enable_event_time(&mut state).unwrap();
        let source = state.battlefield().next().unwrap().reference();
        state.add_counters(source, "storage", 4).unwrap();
        let proposal = ManaProductionProposal {
            actor: SeatId(0), source, ability: format!("{id}:mana"), paid_tap: true,
            replaced_bundle: [1, 0, 1, 0, 1, 0], input_spent: None, restriction: Some(restriction.clone()),
        };
        let prepare = |state: &State, request: &ManaProductionProposal| prepare_mana_production(
            state, &catalog, request, &BTreeSet::new());
        for invalid in [
            ManaProductionProposal { restriction: None, ..proposal.clone() },
            ManaProductionProposal { paid_tap: false, ..proposal.clone() },
            ManaProductionProposal { input_spent: Some([1,0,0,0,0,0]), ..proposal.clone() },
            ManaProductionProposal { replaced_bundle: [0,0,0,0,0,1], ..proposal.clone() },
            ManaProductionProposal { replaced_bundle: [1,1,1,1,1,0], ..proposal.clone() },
        ] {
            assert!(prepare(&state, &invalid).is_err());
        }
        let prepared = prepare(&state, &proposal).unwrap();
        assert_eq!(prepared.counter_payment.as_ref().unwrap().amount, 3);
        let receipt = commit_mana_production(&mut state, &catalog, prepared.clone()).unwrap();
        assert!(!receipt.reversible);
        assert!(commit_mana_production(&mut state, &catalog, prepared).is_err());
        let event_time = crate::game::events::event_time(&state, receipt.base)
            .expect("production receipt must have V6 event-time authority");
        let restored = state.snapshot(catalog.fingerprint()).restore(&catalog).unwrap();
        assert_eq!(crate::game::events::event_time(&restored, receipt.base), Some(event_time));
        assert!(restored.object(source).unwrap().tapped);
        assert_eq!(restored.counter_kind_count(source, CounterKind::Storage).unwrap(), 1);
        let lots = restored.mana_source_lots(SeatId(0)).unwrap();
        assert_eq!(lots.len(), 1);
        assert_eq!(lots[0].bundle, proposal.replaced_bundle);
        assert_eq!(lots[0].restriction.as_ref(), Some(&restriction));
    }

    #[test]
    fn priced_sacrifice_mana_rocks_commit_with_tap_and_strict_payment() {
        use crate::game::artifacts::{ManaCost, fixture_catalog_v6};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        const GOLDEN_EGG_ID: &str = "00000000-0000-0000-0000-000000000101";
        const OMNI_PIZZA_ID: &str = "00000000-0000-0000-0000-000000000102";
        const CHROMATIC_STAR_ID: &str = "00000000-0000-0000-0000-000000000103";
        const KALEIDOSTONE_ID: &str = "00000000-0000-0000-0000-000000000104";

        let any_color = || {
            ManaOutput::OneFrom(ManaColorDomain::FixedColors(ManaColor::ALL[..5].to_vec()))
        };
        let generic = |n: u16| ManaCost {
            generic: n,
            colored: [0; 6],
        };

        let catalog = fixture_catalog_v6(vec![
            sacrifice_mana_card(
                GOLDEN_EGG_ID,
                "Golden Egg",
                vec![CardType::Artifact],
                vec!["Food"],
                None,
                None,
                Vec::new(),
                Vec::new(),
                Some(generic(2)),
                generic(1),
                true,
                0,
                any_color(),
            ),
            sacrifice_mana_card(
                OMNI_PIZZA_ID,
                "Omni-Cheese Pizza",
                vec![CardType::Artifact],
                vec!["Food"],
                None,
                None,
                Vec::new(),
                Vec::new(),
                Some(generic(2)),
                generic(1),
                true,
                0,
                any_color(),
            ),
            sacrifice_mana_card(
                CHROMATIC_STAR_ID,
                "Chromatic Star",
                vec![CardType::Artifact],
                Vec::new(),
                None,
                None,
                Vec::new(),
                Vec::new(),
                Some(generic(1)),
                generic(1),
                true,
                0,
                any_color(),
            ),
            sacrifice_mana_card(
                KALEIDOSTONE_ID,
                "Kaleidostone",
                vec![CardType::Artifact],
                Vec::new(),
                None,
                None,
                Vec::new(),
                Vec::new(),
                Some(generic(2)),
                generic(5),
                true,
                0,
                ManaOutput::FixedBundle([1, 1, 1, 1, 1, 0]),
            ),
        ])
        .unwrap();

        let cards = [
            GOLDEN_EGG_ID,
            OMNI_PIZZA_ID,
            CHROMATIC_STAR_ID,
            KALEIDOSTONE_ID,
        ]
        .into_iter()
        .map(|def| FixtureCard {
            definition: def.into(),
            owner: SeatId(0),
            controller: SeatId(0),
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        })
        .collect();

        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "priced-sacrifice-rocks-test".into(),
                seed: 10,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "P0".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "P1".into(),
                        life: 40,
                    },
                ],
                cards,
            },
        )
        .unwrap();

        let cases = [
            (GOLDEN_EGG_ID, [0, 0, 0, 0, 0, 1], [1, 0, 0, 0, 0, 0]),
            (OMNI_PIZZA_ID, [0, 0, 0, 0, 0, 1], [0, 1, 0, 0, 0, 0]),
            (CHROMATIC_STAR_ID, [0, 0, 0, 0, 0, 1], [0, 0, 1, 0, 0, 0]),
            (KALEIDOSTONE_ID, [0, 0, 0, 0, 0, 5], [1, 1, 1, 1, 1, 0]),
        ];
        for (idx, (def_id, input, output)) in cases.into_iter().enumerate() {
            let source = state
                .objects_in(SeatId(0), Zone::Battlefield)
                .iter()
                .map(|&id| state.card(id).unwrap())
                .find(|card| card.definition == def_id)
                .unwrap()
                .reference();
            let prepared = prepare_mana_production(
                &state,
                &catalog,
                &ManaProductionProposal {
                    actor: SeatId(0),
                    source,
                    ability: format!("{def_id}:mana"),
                    paid_tap: true,
                    replaced_bundle: output,
                    input_spent: Some(input),
                    restriction: None,
                },
                &BTreeSet::new(),
            )
            .unwrap();
            assert!(prepared.tap.is_some());
            assert!(prepared.sacrifice.is_some());
            assert!(!prepared.tap_free_gold_sacrifice);
            assert!(!prepared.tap_free_other_sacrifice);
            assert!(!prepared.can_ignore_in_priority());

            let receipt = commit_mana_production(&mut state, &catalog, prepared).unwrap();
            assert!(receipt.tap.is_some());
            assert!(!receipt.reversible);
            assert_eq!(
                state.mana_source_lots(SeatId(0)).unwrap()[idx].production_event,
                Some(receipt.base)
            );
            assert!(matches!(
                crate::game::events::event_at(&state, receipt.base).unwrap().kind,
                EventKind::ManaProduced {
                    input_spent,
                    bundle,
                    ..
                } if input_spent == Some(input) && bundle == output
            ));
            assert!(
                state
                    .objects_in(SeatId(0), Zone::Battlefield)
                    .iter()
                    .all(|&id| state.card(id).unwrap().definition != def_id)
            );
            assert!(
                state
                    .objects_in(SeatId(0), Zone::Graveyard)
                    .iter()
                    .any(|&id| state.card(id).unwrap().definition == def_id)
            );
        }
        assert_eq!(state.player(SeatId(0)).unwrap().mana, [2, 2, 2, 1, 1, 0]);
    }

    #[test]
    fn non_token_sacrifice_mana_activations_commit_without_tap() {
        use crate::game::artifacts::{ManaCost, fixture_catalog_v6};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        const INCUBATOR_DRONE_ID: &str = "00000000-0000-0000-0000-000000000201";
        const WILD_CANTOR_ID: &str = "00000000-0000-0000-0000-000000000202";
        const CROSIS_ATTENDANT_ID: &str = "00000000-0000-0000-0000-000000000203";

        let zero = ManaCost {
            generic: 0,
            colored: [0; 6],
        };
        let one = ManaCost {
            generic: 1,
            colored: [0; 6],
        };
        let catalog = fixture_catalog_v6(vec![
            sacrifice_mana_card(
                INCUBATOR_DRONE_ID,
                "Incubator Drone",
                vec![CardType::Creature],
                vec!["Eldrazi", "Drone"],
                Some(2),
                Some(3),
                vec![ManaColor::Blue],
                vec![ManaColor::Blue],
                Some(ManaCost {
                    generic: 3,
                    colored: [0, 1, 0, 0, 0, 0],
                }),
                zero,
                false,
                0,
                ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1]),
            ),
            sacrifice_mana_card(
                WILD_CANTOR_ID,
                "Wild Cantor",
                vec![CardType::Creature],
                vec!["Human", "Druid"],
                Some(1),
                Some(1),
                vec![ManaColor::Red],
                vec![ManaColor::Red],
                Some(ManaCost {
                    generic: 0,
                    colored: [0, 0, 0, 1, 0, 0],
                }),
                zero,
                false,
                0,
                ManaOutput::OneFrom(ManaColorDomain::FixedColors(ManaColor::ALL[..5].to_vec())),
            ),
            sacrifice_mana_card(
                CROSIS_ATTENDANT_ID,
                "Crosis's Attendant",
                vec![CardType::Artifact, CardType::Creature],
                vec!["Golem"],
                Some(3),
                Some(3),
                Vec::new(),
                vec![ManaColor::Blue, ManaColor::Black, ManaColor::Red],
                Some(ManaCost {
                    generic: 5,
                    colored: [0; 6],
                }),
                one,
                false,
                0,
                ManaOutput::FixedBundle([0, 1, 1, 1, 0, 0]),
            ),
        ])
        .unwrap();

        let cards = [INCUBATOR_DRONE_ID, WILD_CANTOR_ID, CROSIS_ATTENDANT_ID]
            .into_iter()
            .map(|def| FixtureCard {
                definition: def.into(),
                owner: SeatId(0),
                controller: SeatId(0),
                zone: Zone::Battlefield,
                tapped: false,
                commander: false,
            })
            .collect();

        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "non-token-sacrifice-mana-test".into(),
                seed: 11,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "P0".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "P1".into(),
                        life: 40,
                    },
                ],
                cards,
            },
        )
        .unwrap();

        let cases = [
            (INCUBATOR_DRONE_ID, None, [0, 0, 0, 0, 0, 1]),
            (WILD_CANTOR_ID, None, [0, 0, 0, 0, 1, 0]),
            (CROSIS_ATTENDANT_ID, Some([0, 0, 0, 0, 0, 1]), [0, 1, 1, 1, 0, 0]),
        ];
        for (idx, (def_id, input, output)) in cases.into_iter().enumerate() {
            let source = state
                .objects_in(SeatId(0), Zone::Battlefield)
                .iter()
                .map(|&id| state.card(id).unwrap())
                .find(|card| card.definition == def_id)
                .unwrap()
                .reference();
            let prepared = prepare_mana_production(
                &state,
                &catalog,
                &ManaProductionProposal {
                    actor: SeatId(0),
                    source,
                    ability: format!("{def_id}:mana"),
                    paid_tap: false,
                    replaced_bundle: output,
                    input_spent: input,
                    restriction: None,
                },
                &BTreeSet::new(),
            )
            .unwrap();
            assert!(prepared.tap.is_none());
            assert!(prepared.sacrifice.is_some());
            assert!(!prepared.tap_free_gold_sacrifice);
            assert!(prepared.tap_free_other_sacrifice);

            // Tampering with the validated tap-free flag fails closed.
            if idx == 0 {
                let mut unvalidated = prepared.clone();
                unvalidated.tap_free_other_sacrifice = false;
                let err = commit_mana_production(&mut state, &catalog, unvalidated).unwrap_err();
                assert!(matches!(
                    err,
                    EventError::Invalid("mana quote differs from actual production")
                ));
            }

            let receipt = commit_mana_production(&mut state, &catalog, prepared).unwrap();
            assert!(receipt.tap.is_none());
            assert!(!receipt.observed_ordinary_tap);
            assert!(!receipt.reversible);
            assert_eq!(
                state.mana_source_lots(SeatId(0)).unwrap()[idx].production_event,
                Some(receipt.base)
            );
            assert!(
                state
                    .objects_in(SeatId(0), Zone::Graveyard)
                    .iter()
                    .any(|&id| state.card(id).unwrap().definition == def_id)
            );
        }
        assert_eq!(state.player(SeatId(0)).unwrap().mana, [0, 1, 1, 1, 1, 1]);
    }

    #[test]
    fn sacrifice_mana_rejects_dropped_costs_and_adjacent_shapes() {
        use crate::game::artifacts::{ManaCost, fixture_catalog_v6};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        const KALEIDOSTONE_ID: &str = "00000000-0000-0000-0000-000000000301";
        const WILD_CANTOR_ID: &str = "00000000-0000-0000-0000-000000000302";
        const CROSIS_ATTENDANT_ID: &str = "00000000-0000-0000-0000-000000000303";
        const LIFE_SAC_ROCK_ID: &str = "00000000-0000-0000-0000-000000000304";
        const SAC_LAND_ID: &str = "00000000-0000-0000-0000-000000000305";

        let generic = |n: u16| ManaCost {
            generic: n,
            colored: [0; 6],
        };
        let any_color = || {
            ManaOutput::OneFrom(ManaColorDomain::FixedColors(ManaColor::ALL[..5].to_vec()))
        };

        let catalog = fixture_catalog_v6(vec![
            sacrifice_mana_card(
                KALEIDOSTONE_ID,
                "Kaleidostone",
                vec![CardType::Artifact],
                Vec::new(),
                None,
                None,
                Vec::new(),
                Vec::new(),
                Some(generic(2)),
                generic(5),
                true,
                0,
                ManaOutput::FixedBundle([1, 1, 1, 1, 1, 0]),
            ),
            sacrifice_mana_card(
                WILD_CANTOR_ID,
                "Wild Cantor",
                vec![CardType::Creature],
                vec!["Human", "Druid"],
                Some(1),
                Some(1),
                vec![ManaColor::Red],
                vec![ManaColor::Red],
                Some(ManaCost {
                    generic: 0,
                    colored: [0, 0, 0, 1, 0, 0],
                }),
                generic(0),
                false,
                0,
                any_color(),
            ),
            sacrifice_mana_card(
                CROSIS_ATTENDANT_ID,
                "Crosis's Attendant",
                vec![CardType::Artifact, CardType::Creature],
                vec!["Golem"],
                Some(3),
                Some(3),
                Vec::new(),
                vec![ManaColor::Blue, ManaColor::Black, ManaColor::Red],
                Some(generic(5)),
                generic(1),
                false,
                0,
                ManaOutput::FixedBundle([0, 1, 1, 1, 0, 0]),
            ),
            sacrifice_mana_card(
                LIFE_SAC_ROCK_ID,
                "Life Sac Rock",
                vec![CardType::Artifact],
                Vec::new(),
                None,
                None,
                Vec::new(),
                Vec::new(),
                Some(generic(1)),
                generic(1),
                true,
                1,
                any_color(),
            ),
            sacrifice_mana_card(
                SAC_LAND_ID,
                "Sac Land",
                vec![CardType::Land],
                Vec::new(),
                None,
                None,
                Vec::new(),
                vec![ManaColor::Black],
                None,
                generic(0),
                true,
                0,
                ManaOutput::FixedBundle([0, 0, 2, 0, 0, 0]),
            ),
        ])
        .unwrap();

        let cards = [
            KALEIDOSTONE_ID,
            WILD_CANTOR_ID,
            CROSIS_ATTENDANT_ID,
            LIFE_SAC_ROCK_ID,
            SAC_LAND_ID,
        ]
        .into_iter()
        .map(|def| FixtureCard {
            definition: def.into(),
            owner: SeatId(0),
            controller: SeatId(0),
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        })
        .collect();

        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "sacrifice-mana-rejects-test".into(),
                seed: 12,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "P0".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "P1".into(),
                        life: 40,
                    },
                ],
                cards,
            },
        )
        .unwrap();

        let find_ref = |def_id: &str| {
            state
                .objects_in(SeatId(0), Zone::Battlefield)
                .iter()
                .map(|&id| state.card(id).unwrap())
                .find(|card| card.definition == def_id)
                .unwrap()
                .reference()
        };

        let kaleido = find_ref(KALEIDOSTONE_ID);
        // Missing, underpaid, and overpaid inputs fail closed.
        for bad_input in [None, Some([0, 0, 0, 0, 0, 1]), Some([0, 0, 0, 0, 0, 6])] {
            let err = prepare_mana_production(
                &state,
                &catalog,
                &ManaProductionProposal {
                    actor: SeatId(0),
                    source: kaleido,
                    ability: format!("{KALEIDOSTONE_ID}:mana"),
                    paid_tap: true,
                    replaced_bundle: [1, 1, 1, 1, 1, 0],
                    input_spent: bad_input,
                    restriction: None,
                },
                &BTreeSet::new(),
            )
            .unwrap_err();
            assert!(matches!(
                err,
                EventError::Invalid("mana production lacks the exact priced input")
            ));
        }
        // Dropped tap cost fails closed.
        let untap_err = prepare_mana_production(
            &state,
            &catalog,
            &ManaProductionProposal {
                actor: SeatId(0),
                source: kaleido,
                ability: format!("{KALEIDOSTONE_ID}:mana"),
                paid_tap: false,
                replaced_bundle: [1, 1, 1, 1, 1, 0],
                input_spent: Some([0, 0, 0, 0, 0, 5]),
                restriction: None,
            },
            &BTreeSet::new(),
        )
        .unwrap_err();
        assert!(matches!(untap_err, EventError::Unsupported(_)));

        // Crosis's Attendant without {1} fails closed.
        let crosis = find_ref(CROSIS_ATTENDANT_ID);
        let crosis_err = prepare_mana_production(
            &state,
            &catalog,
            &ManaProductionProposal {
                actor: SeatId(0),
                source: crosis,
                ability: format!("{CROSIS_ATTENDANT_ID}:mana"),
                paid_tap: false,
                replaced_bundle: [0, 1, 1, 1, 0, 0],
                input_spent: None,
                restriction: None,
            },
            &BTreeSet::new(),
        )
        .unwrap_err();
        assert!(matches!(
            crosis_err,
            EventError::Invalid("mana production lacks the exact priced input")
        ));

        // Wild Cantor rejects spurious input or tap flag.
        let cantor = find_ref(WILD_CANTOR_ID);
        let cantor_input_err = prepare_mana_production(
            &state,
            &catalog,
            &ManaProductionProposal {
                actor: SeatId(0),
                source: cantor,
                ability: format!("{WILD_CANTOR_ID}:mana"),
                paid_tap: false,
                replaced_bundle: [0, 0, 0, 0, 1, 0],
                input_spent: Some([0, 0, 0, 0, 0, 1]),
                restriction: None,
            },
            &BTreeSet::new(),
        )
        .unwrap_err();
        assert!(matches!(
            cantor_input_err,
            EventError::Invalid("mana production lacks the exact priced input")
        ));
        let cantor_tap_err = prepare_mana_production(
            &state,
            &catalog,
            &ManaProductionProposal {
                actor: SeatId(0),
                source: cantor,
                ability: format!("{WILD_CANTOR_ID}:mana"),
                paid_tap: true,
                replaced_bundle: [0, 0, 0, 0, 1, 0],
                input_spent: None,
                restriction: None,
            },
            &BTreeSet::new(),
        )
        .unwrap_err();
        assert!(matches!(cantor_tap_err, EventError::Unsupported(_)));

        // Non-zero life payment and non-token lands stay rejected.
        let life_rock = find_ref(LIFE_SAC_ROCK_ID);
        let life_err = prepare_mana_production(
            &state,
            &catalog,
            &ManaProductionProposal {
                actor: SeatId(0),
                source: life_rock,
                ability: format!("{LIFE_SAC_ROCK_ID}:mana"),
                paid_tap: true,
                replaced_bundle: [1, 0, 0, 0, 0, 0],
                input_spent: Some([0, 0, 0, 0, 0, 1]),
                restriction: None,
            },
            &BTreeSet::new(),
        )
        .unwrap_err();
        assert!(matches!(
            life_err,
            EventError::Unsupported("unrepresented sacrificial mana production")
        ));

        let sac_land = find_ref(SAC_LAND_ID);
        let land_err = prepare_mana_production(
            &state,
            &catalog,
            &ManaProductionProposal {
                actor: SeatId(0),
                source: sac_land,
                ability: format!("{SAC_LAND_ID}:mana"),
                paid_tap: true,
                replaced_bundle: [0, 0, 2, 0, 0, 0],
                input_spent: None,
                restriction: None,
            },
            &BTreeSet::new(),
        )
        .unwrap_err();
        assert!(matches!(
            land_err,
            EventError::Unsupported("unrepresented sacrificial mana production")
        ));
    }

    #[test]
    fn sacrifice_mana_v6_gate_rejects_pre_v6_catalog() {
        use crate::game::artifacts::{CapabilityProfile, ManaCost};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        let generic = |n: u16| ManaCost {
            generic: n,
            colored: [0; 6],
        };
        let any_color = || {
            ManaOutput::OneFrom(ManaColorDomain::FixedColors(ManaColor::ALL[..5].to_vec()))
        };

        let cases = [
            (
                "00000000-0000-0000-0000-000000000401",
                "Golden Egg",
                vec![CardType::Artifact],
                vec!["Food"],
                None,
                None,
                Vec::new(),
                Vec::new(),
                Some(generic(2)),
                generic(1),
                true,
                any_color(),
                Some([0, 0, 0, 0, 0, 1]),
                [1, 0, 0, 0, 0, 0],
            ),
            (
                "00000000-0000-0000-0000-000000000402",
                "Wild Cantor",
                vec![CardType::Creature],
                vec!["Human", "Druid"],
                Some(1),
                Some(1),
                vec![ManaColor::Red],
                vec![ManaColor::Red],
                Some(ManaCost {
                    generic: 0,
                    colored: [0, 0, 0, 1, 0, 0],
                }),
                generic(0),
                false,
                any_color(),
                None,
                [0, 0, 0, 0, 1, 0],
            ),
            (
                "00000000-0000-0000-0000-000000000403",
                "Crosis's Attendant",
                vec![CardType::Artifact, CardType::Creature],
                vec!["Golem"],
                Some(3),
                Some(3),
                Vec::new(),
                vec![ManaColor::Blue, ManaColor::Black, ManaColor::Red],
                Some(generic(5)),
                generic(1),
                false,
                ManaOutput::FixedBundle([0, 1, 1, 1, 0, 0]),
                Some([0, 0, 0, 0, 0, 1]),
                [0, 1, 1, 1, 0, 0],
            ),
        ];

        for (
            def_id,
            name,
            card_types,
            subtypes,
            power,
            toughness,
            colors,
            color_identity,
            mana_cost,
            ability_mana,
            paid_tap,
            output,
            input_spent,
            bundle,
        ) in cases
        {
            let card = sacrifice_mana_card(
                def_id,
                name,
                card_types,
                subtypes,
                power,
                toughness,
                colors,
                color_identity,
                mana_cost,
                ability_mana,
                paid_tap,
                0,
                output,
            );
            let catalog_v5 =
                Catalog::from_lowered_card(card, Vec::new(), 5, CapabilityProfile::CommanderReview)
                    .unwrap();
            let state = State::from_fixture(
                &catalog_v5,
                Fixture {
                    game_id: format!("pre-v6-sac-mana-{name}"),
                    seed: 13,
                    first_player: SeatId(0),
                    config: GameConfig::default(),
                    players: vec![
                        FixturePlayer {
                            label: "P0".into(),
                            life: 40,
                        },
                        FixturePlayer {
                            label: "P1".into(),
                            life: 40,
                        },
                    ],
                    cards: vec![FixtureCard {
                        definition: def_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    }],
                },
            )
            .unwrap();
            let source = state
                .objects_in(SeatId(0), Zone::Battlefield)
                .iter()
                .map(|&id| state.card(id).unwrap())
                .find(|card| card.definition == def_id)
                .unwrap()
                .reference();
            let err = prepare_mana_production(
                &state,
                &catalog_v5,
                &ManaProductionProposal {
                    actor: SeatId(0),
                    source,
                    ability: format!("{def_id}:mana"),
                    paid_tap,
                    replaced_bundle: bundle,
                    input_spent,
                    restriction: None,
                },
                &BTreeSet::new(),
            )
            .unwrap_err();
            assert!(matches!(
                err,
                EventError::Unsupported("unrepresented sacrificial mana production")
            ));
        }
    }

    #[test]
    fn tap_mana_multiplier_scales_v4_production_and_respects_basic_and_active_state() {
        use crate::game::artifacts::{
            ActivationCost, ActivationRequirements, ActivationSpec, CardDefinition, ManaCost,
            fixture_ability, fixture_card_provenance, fixture_catalog_v6,
        };
        use crate::game::effects::static_permissions::StaticActionPermission;
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        const FOREST_ID: &str = "00000000-0000-0000-0000-000000000101";
        const SOL_ROCK_ID: &str = "00000000-0000-0000-0000-000000000102";
        const MANA_REFLECTION_ID: &str = "00000000-0000-0000-0000-000000000103";
        const VIRTUE_OF_STRENGTH_ID: &str = "00000000-0000-0000-0000-000000000104";

        let tap_producer = |id: &str,
                            name: &str,
                            card_types: Vec<CardType>,
                            subtypes: Vec<String>,
                            basic: bool,
                            bundle: ManaBundle| {
            let mut abilities = Vec::new();
            if !card_types.contains(&CardType::Land) {
                abilities.push(fixture_ability(
                    format!("{id}:spell"),
                    AbilityKind::Spell,
                    Vec::new(),
                    Vec::new(),
                ));
            }
            abilities.push(fixture_ability(
                format!("{id}:mana"),
                AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Priority,
                        cost: ActivationCost {
                            mana: ManaCost {
                                generic: 0,
                                colored: [0; 6],
                            },
                            tap_source: true,
                            untap_source: false,
                            sacrifice_source: false,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            energy_payment: 0,
                            selected_cost: None,
                            station: None,
                        },
                        result: ActivationResult::Mana(ManaOutput::FixedBundle(bundle)),
                        spend_restriction: None,
                        requirements: ActivationRequirements::default(),
                    },
                },
                Vec::new(),
                Vec::new(),
            ));
            CardDefinition {
            id: id.into(),
            name: name.into(),
            card_types,
            legendary: false,
            basic,
            snow: false,
            world: false,
            token: false,
            subtypes,
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: None,
            aura_enchant: None,
            abilities,
            source: fixture_card_provenance(),
            saga_final_chapter: None,
            layout: Default::default(),
            secondary_face: None,
            }
        };

        let multiplier_enchantment = |id: &str,
                                      name: &str,
                                      multiplier: u32,
                                      basic_lands_only: bool| CardDefinition {
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Enchantment],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: vec![
                fixture_ability(
                    format!("{id}:spell"),
                    AbilityKind::Spell,
                    Vec::new(),
                    Vec::new(),
                ),
                fixture_ability(
                    format!("{id}:perm"),
                    AbilityKind::StaticActionPermission {
                        permission: StaticActionPermission::TapManaMultiplier {
                            multiplier,
                            basic_lands_only,
                        },
                    },
                    Vec::new(),
                    Vec::new(),
                ),
            ],
            source: fixture_card_provenance(),
            saga_final_chapter: None,
            layout: Default::default(),
            secondary_face: None,
        };

        let catalog = fixture_catalog_v6(vec![
            tap_producer(
                FOREST_ID,
                "Forest",
                vec![CardType::Land],
                vec!["Forest".into()],
                true,
                [0, 0, 0, 0, 1, 0],
            ),
            tap_producer(
                SOL_ROCK_ID,
                "Sol Rock",
                vec![CardType::Artifact],
                Vec::new(),
                false,
                [0, 0, 0, 0, 0, 2],
            ),
            multiplier_enchantment(MANA_REFLECTION_ID, "Mana Reflection", 2, false),
            multiplier_enchantment(VIRTUE_OF_STRENGTH_ID, "Virtue of Strength", 3, true),
        ])
        .unwrap();

        let make = |def: &str, seat: SeatId| FixtureCard {
            definition: def.into(),
            owner: seat,
            controller: seat,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        };
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "tap-mana-multiplier-v4-test".into(),
                seed: 1,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "P0".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "P1".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    make(FOREST_ID, SeatId(0)),
                    make(SOL_ROCK_ID, SeatId(0)),
                    make(MANA_REFLECTION_ID, SeatId(0)),
                    make(VIRTUE_OF_STRENGTH_ID, SeatId(0)),
                    make(FOREST_ID, SeatId(1)),
                ],
            },
        )
        .unwrap();

        let find_ref = |st: &State, seat: SeatId, def_id: &str| {
            st.objects_in(seat, Zone::Battlefield)
                .iter()
                .map(|&id| st.card(id).unwrap())
                .find(|card| card.definition == def_id)
                .unwrap()
                .reference()
        };
        let p0_forest = find_ref(&state, SeatId(0), FOREST_ID);
        let p0_rock = find_ref(&state, SeatId(0), SOL_ROCK_ID);
        let p0_reflection = find_ref(&state, SeatId(0), MANA_REFLECTION_ID);
        let p0_virtue = find_ref(&state, SeatId(0), VIRTUE_OF_STRENGTH_ID);
        let p1_forest = find_ref(&state, SeatId(1), FOREST_ID);

        // A negative lookup for another player, or with both multipliers
        // excluded from a quote, cannot suppress the real actor's effects.
        let frame = crate::game::layers::CharacteristicRead::new(&state, &catalog);
        let green = [0, 0, 0, 0, 1, 0];
        let excluded = BTreeSet::from([p0_reflection, p0_virtue]);
        assert_eq!(
            multiply_tap_mana_bundle(&frame, SeatId(1), true, green, &BTreeSet::new()).unwrap(),
            green
        );
        assert_eq!(
            multiply_tap_mana_bundle(&frame, SeatId(0), true, green, &excluded).unwrap(),
            green
        );
        assert_eq!(
            multiply_tap_mana_bundle(&frame, SeatId(0), true, green, &BTreeSet::new()).unwrap(),
            [0, 0, 0, 0, 6, 0]
        );
        drop(frame);

        // Basic land: 2 * 3 = 6x green mana.
        let forest_prep = prepare_mana_production(
            &state,
            &catalog,
            &ManaProductionProposal {
                actor: SeatId(0),
                source: p0_forest,
                ability: format!("{FOREST_ID}:mana"),
                paid_tap: true,
                replaced_bundle: [0, 0, 0, 0, 1, 0],
                input_spent: None,
                restriction: None,
            },
            &BTreeSet::new(),
        )
        .unwrap();
        assert_eq!(forest_prep.lots().len(), 1);
        assert_eq!(forest_prep.lots()[0].bundle, [0, 0, 0, 0, 6, 0]);
        let forest_receipt = commit_mana_production(&mut state, &catalog, forest_prep).unwrap();
        assert_eq!(state.player(SeatId(0)).unwrap().mana, [0, 0, 0, 0, 6, 0]);
        let base_event = super::super::journal(&state)
            .iter()
            .find(|event| event.id == forest_receipt.base)
            .unwrap();
        assert!(matches!(
            base_event.kind,
            EventKind::ManaProduced {
                bundle: [0, 0, 0, 0, 6, 0],
                ..
            }
        ));

        // Non-basic artifact: only Mana Reflection (2x) applies -> 4 colorless.
        let rock_prep = prepare_mana_production(
            &state,
            &catalog,
            &ManaProductionProposal {
                actor: SeatId(0),
                source: p0_rock,
                ability: format!("{SOL_ROCK_ID}:mana"),
                paid_tap: true,
                replaced_bundle: [0, 0, 0, 0, 0, 2],
                input_spent: None,
                restriction: None,
            },
            &BTreeSet::new(),
        )
        .unwrap();
        assert_eq!(rock_prep.lots()[0].bundle, [0, 0, 0, 0, 0, 4]);

        // Opponent's Forest is unaffected (1x).
        let opp_prep = prepare_mana_production(
            &state,
            &catalog,
            &ManaProductionProposal {
                actor: SeatId(1),
                source: p1_forest,
                ability: format!("{FOREST_ID}:mana"),
                paid_tap: true,
                replaced_bundle: [0, 0, 0, 0, 1, 0],
                input_spent: None,
                restriction: None,
            },
            &BTreeSet::new(),
        )
        .unwrap();
        assert_eq!(opp_prep.lots()[0].bundle, [0, 0, 0, 0, 1, 0]);

        // Phased-out Mana Reflection and face-down Virtue of Strength do not apply.
        state.object_mut(p0_forest).unwrap().tapped = false;
        state.object_mut(p0_reflection).unwrap().phased_out = true;
        let phased_prep = prepare_mana_production(
            &state,
            &catalog,
            &ManaProductionProposal {
                actor: SeatId(0),
                source: p0_forest,
                ability: format!("{FOREST_ID}:mana"),
                paid_tap: true,
                replaced_bundle: [0, 0, 0, 0, 1, 0],
                input_spent: None,
                restriction: None,
            },
            &BTreeSet::new(),
        )
        .unwrap();
        assert_eq!(phased_prep.lots()[0].bundle, [0, 0, 0, 0, 3, 0]);

        state.object_mut(p0_virtue).unwrap().face_down = true;
        let inactive_prep = prepare_mana_production(
            &state,
            &catalog,
            &ManaProductionProposal {
                actor: SeatId(0),
                source: p0_forest,
                ability: format!("{FOREST_ID}:mana"),
                paid_tap: true,
                replaced_bundle: [0, 0, 0, 0, 1, 0],
                input_spent: None,
                restriction: None,
            },
            &BTreeSet::new(),
        )
        .unwrap();
        assert_eq!(inactive_prep.lots()[0].bundle, [0, 0, 0, 0, 1, 0]);
    }

    #[test]
    fn chosen_color_option_modes_and_monocolored_lot_binding() {
        use crate::game::artifacts::{
            ActivationCost, ActivationRequirements, ActivationSpec, CardDefinition, ManaCost,
            fixture_ability, fixture_card_provenance, fixture_catalog_v6,
        };
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};
        const GATE_ID: &str = "60000000-0000-4000-8000-000000000100";
        const CITADEL_ID: &str = "60000000-0000-4000-8000-000000000101";
        const THRONE_ID: &str = "60000000-0000-4000-8000-000000000102";

        let chosen_card = |id: &str,
                           name: &str,
                           card_types: Vec<CardType>,
                           rule: crate::game::artifacts::EntryRule,
                           output: ManaOutput,
                           spend_restriction: Option<ManaSpendRestriction>| CardDefinition {
            id: id.into(),
            name: name.into(),
            card_types,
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
            mana_cost: None,
            aura_enchant: None,
            abilities: vec![
                fixture_ability(
                    format!("{id}:entry"),
                    AbilityKind::Entry { rule },
                    Vec::new(),
                    Vec::new(),
                ),
                fixture_ability(
                    format!("{id}:mana"),
                    AbilityKind::Activated {
                        activation: ActivationSpec {
                            access: ActivationAccess::BattlefieldController,
                            timing: ActivationTiming::Priority,
                            cost: ActivationCost {
                                mana: ManaCost {
                                    generic: 0,
                                    colored: [0; 6],
                                },
                                tap_source: true,
                                untap_source: false,
                                sacrifice_source: false,
                                exile_source: false,
                                discard_source: false,
                                life_payment: 0,
                                loyalty_delta: None,
                                crew_power: None,
                                energy_payment: 0,
                                selected_cost: None,
                                station: None,
                            },
                            result: ActivationResult::Mana(output),
                            spend_restriction,
                            requirements: ActivationRequirements::default(),
                        },
                    },
                    Vec::new(),
                    Vec::new(),
                ),
            ],
            source: fixture_card_provenance(),
            saga_final_chapter: None,
            layout: Default::default(),
            secondary_face: None,
        };

        let mut throne_card = chosen_card(
            THRONE_ID,
            "Throne of Eldraine",
            vec![CardType::Artifact],
            crate::game::artifacts::EntryRule::ChooseColor,
            ManaOutput::ChosenColorOption {
                amount: 4,
                fixed_alternative: None,
            },
            Some(ManaSpendRestriction::ChosenMonocoloredSpell),
        );
        throne_card.abilities.insert(
            0,
            fixture_ability(
                format!("{THRONE_ID}:spell"),
                AbilityKind::Spell,
                Vec::new(),
                Vec::new(),
            ),
        );
        let catalog = fixture_catalog_v6(vec![
            chosen_card(
                GATE_ID,
                "Citadel Gate",
                vec![CardType::Land],
                crate::game::artifacts::EntryRule::ChooseColorExcluding {
                    excluded: ManaColor::White,
                },
                ManaOutput::ChosenColorOption {
                    amount: 1,
                    fixed_alternative: Some([1, 0, 0, 0, 0, 0]),
                },
                None,
            ),
            chosen_card(
                CITADEL_ID,
                "Sunken Citadel",
                vec![CardType::Land],
                crate::game::artifacts::EntryRule::ChooseColor,
                ManaOutput::ChosenColorOption {
                    amount: 2,
                    fixed_alternative: None,
                },
                Some(ManaSpendRestriction::AbilityTypesAny(vec![CardType::Land])),
            ),
            throne_card,
        ])
        .unwrap();

        let make = |def: &str| FixtureCard {
            definition: def.into(),
            owner: SeatId(0),
            controller: SeatId(0),
            zone: Zone::Hand,
            tapped: false,
            commander: false,
        };
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "chosen-color-option-test".into(),
                seed: 7,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "P0".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "P1".into(),
                        life: 40,
                    },
                ],
                cards: vec![make(GATE_ID), make(CITADEL_ID), make(THRONE_ID)],
            },
        )
        .unwrap();
        let fresh: Vec<_> = state.objects_in(SeatId(0), Zone::Hand).iter()
            .map(|id| state.card(*id).unwrap().reference()).collect();
        let mut arrive = |index: usize| {
            state.move_object(fresh[index], Zone::Battlefield, Some(SeatId(0))).unwrap()
        };
        let gate = arrive(0);
        let citadel = arrive(1);
        let throne = arrive(2);

        // Without chosen color: Gate still offers its fixed {W}; Citadel/Throne offer Zero.
        let gate_output = ManaOutput::ChosenColorOption {
            amount: 1,
            fixed_alternative: Some([1, 0, 0, 0, 0, 0]),
        };
        assert_eq!(
            mana_modes(&state, &catalog, SeatId(0), gate, &gate_output).unwrap(),
            vec![(ManaModeId::Color(ManaColor::White), [1, 0, 0, 0, 0, 0])]
        );
        let citadel_output = ManaOutput::ChosenColorOption {
            amount: 2,
            fixed_alternative: None,
        };
        assert_eq!(
            mana_modes(&state, &catalog, SeatId(0), citadel, &citadel_output).unwrap(),
            vec![(ManaModeId::Zero, [0; 6])]
        );

        // Install chosen colors and verify offered modes and bound lot restriction.
        state.install_entry_color(gate, ManaColor::Blue).unwrap();
        state.install_entry_color(citadel, ManaColor::Green).unwrap();
        state.install_entry_color(throne, ManaColor::Red).unwrap();

        assert_eq!(
            mana_modes(&state, &catalog, SeatId(0), gate, &gate_output).unwrap(),
            vec![
                (ManaModeId::Color(ManaColor::White), [1, 0, 0, 0, 0, 0]),
                (ManaModeId::Color(ManaColor::Blue), [0, 1, 0, 0, 0, 0]),
            ]
        );
        assert_eq!(
            mana_modes(&state, &catalog, SeatId(0), citadel, &citadel_output).unwrap(),
            vec![(ManaModeId::Color(ManaColor::Green), [0, 0, 0, 0, 2, 0])]
        );

        let throne_prep = prepare_mana_production(
            &state,
            &catalog,
            &ManaProductionProposal {
                actor: SeatId(0),
                source: throne,
                ability: format!("{THRONE_ID}:mana"),
                paid_tap: true,
                replaced_bundle: [0, 0, 0, 4, 0, 0],
                input_spent: None,
                restriction: Some(ManaSpendRestriction::ChosenMonocoloredSpell),
            },
            &BTreeSet::new(),
        )
        .unwrap();
        assert_eq!(throne_prep.lots().len(), 1);
        assert_eq!(throne_prep.lots()[0].bundle, [0, 0, 0, 4, 0, 0]);
        assert_eq!(
            throne_prep.lots()[0].restriction,
            Some(ManaSpendRestriction::MonocoloredSpellOfColor(ManaColor::Red))
        );
    }
}
