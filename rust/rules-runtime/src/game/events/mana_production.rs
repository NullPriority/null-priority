//! One source-qualified production proposal for quote, payment and commit.

use super::library_disclosure::emit_optional_cause;
use super::tap::{
    CommittedTapCause, TapPlan, append_committed_tap, has_tap_observers, publish_tap_observers,
};
use super::{
    DepartureCause, DepartureDemand, EventError, EventId, EventKind, PaidDepartureKind,
    ZoneProposal, emit_caused, move_zone_for_cost, tail,
};
use crate::game::artifacts::activation::{
    ActivationResult, ManaColorDomain, ManaOutput, QuantityManaBinding,
};
use crate::game::artifacts::cost::CostSlotId;
use crate::game::artifacts::mana_rider::ImmediateManaRider;
use crate::game::artifacts::{
    AbilityId, AbilityKind, CardType, Catalog, ControllerRelation, ManaBundle, ManaColor,
    ManaSpendRestriction, ObjectPredicate, QueryQuantity,
};
use crate::game::attachments::current_object_attachment;
use crate::game::layers::{
    CharacteristicFacts, MatchContext, ReadStage, current_characteristics, read_quantity_wide,
    select_battlefield,
};
use crate::game::state::{
    ManaSourceLot, ObjectKind, ObjectRef, ReversibleManaStamp, SeatId, SpentManaPortion, State, Zone,
};
use crate::game::wire::{Error, ErrorCode, ManaModeId};
use std::collections::{BTreeMap, BTreeSet};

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
    self_damage: Option<u32>,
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
    let raw = read_quantity_wide(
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
    let mut attacked = BTreeSet::new();
    for event in super::journal(state).iter().rev() {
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
pub(crate) fn quantity_mana_modes_with_binding(
    state: &State,
    catalog: &Catalog,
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
    let count = eval_quantity_count(state, catalog, actor, source, quantity)?;
    let commander;
    let commander_colors = match binding.domain {
        ManaColorDomain::CommanderIdentity => {
            commander = state
                .commander_colors(catalog, actor)
                .map_err(Error::from)?;
            commander.as_slice()
        }
        ManaColorDomain::FixedColors(_) => &[],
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

pub(crate) fn mana_modes(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    output: &ManaOutput,
) -> Result<Vec<(ManaModeId, ManaBundle)>, Error> {
    let commander;
    let chosen;
    let colors = match output {
        ManaOutput::FixedBundle(bundle) => return Ok(vec![(ManaModeId::Fixed, *bundle)]),
        ManaOutput::OneFrom(ManaColorDomain::FixedColors(colors)) => colors.as_slice(),
        ManaOutput::ChosenColor => {
            chosen = state.chosen_color(source);
            chosen.as_slice()
        }
        ManaOutput::OneFrom(ManaColorDomain::CommanderIdentity) => {
            commander = state
                .commander_colors(catalog, actor)
                .map_err(Error::from)?;
            commander.as_slice()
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
            return quantity_mana_modes_with_binding(state, catalog, actor, source, output, &binding);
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
                let Some(facts) = current_characteristics(state, catalog, card.reference())?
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
            let matched = select_battlefield(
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
            let count = eval_quantity_count(state, catalog, actor, source, quantity)?;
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
    };
    if colors.is_empty() {
        return Ok(vec![(ManaModeId::Zero, [0; 6])]);
    }
    Ok(colors
        .iter()
        .map(|&color| {
            let mut bundle = [0; 6];
            bundle[color.index()] = 1;
            (ManaModeId::Color(color), bundle)
        })
        .collect())
}

/// The projected exclusions come only from an otherwise legal staged cost.
/// After all non-tap costs are actually paid, recompute with no exclusions.
pub fn prepare_mana_production(
    state: &State,
    catalog: &Catalog,
    proposal: &ManaProductionProposal,
    excluded: &BTreeSet<ObjectRef>,
) -> Result<PreparedManaProduction, EventError> {
    if excluded.contains(&proposal.source) || !state.player(proposal.actor)?.in_game {
        return Err(EventError::Invalid(
            "mana production lacks its active exact source",
        ));
    }
    let card = state.object(proposal.source)?;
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
    let (spec, output) = definition
        .abilities
        .iter()
        .find_map(|ability| {
            if ability.id != proposal.ability {
                return None;
            }
            let AbilityKind::Activated { activation } = &ability.kind else {
                return None;
            };
            let ActivationResult::Mana(output) = &activation.result else {
                return None;
            };
            Some((activation, output))
        })
        .ok_or(EventError::Invalid(
            "mana producer lacks the exact activated ability",
        ))?;
    if spec.cost.tap_source != proposal.paid_tap {
        return Err(EventError::Unsupported(
            "mana cost needs its admitted tap or retained paid-source facts",
        ));
    }
    let sacrifice = if spec.cost.sacrifice_source {
        let is_five_color_artifact_token = catalog.schema_version() >= 5
            && !spec.cost.costs_mana()
            && proposal.restriction.is_none()
            && card.kind == ObjectKind::Token
            && definition.card_types.contains(&CardType::Artifact)
            && !definition.card_types.contains(&CardType::Land)
            && matches!(output, ManaOutput::OneFrom(ManaColorDomain::FixedColors(colors))
                if colors.len() == 5 && ManaColor::ALL[..5].iter().all(|color| colors.contains(color)));
        let valid_gold_sacrifice = !spec.cost.tap_source
            && !proposal.paid_tap
            && definition
                .subtypes
                .iter()
                .any(|subtype| subtype.eq_ignore_ascii_case("gold"));
        if !is_five_color_artifact_token || (!proposal.paid_tap && !valid_gold_sacrifice) {
            return Err(EventError::Unsupported(
                "unrepresented sacrificial mana production",
            ));
        }
        Some(ZoneProposal::for_object(
            state,
            proposal.source,
            Zone::Graveyard,
            None,
        )?)
    } else {
        None
    };
    if spec.spend_restriction != proposal.restriction {
        return Err(EventError::Invalid(
            "mana production changes the authored spending restriction",
        ));
    }
    if !mana_modes(state, catalog, proposal.actor, proposal.source, output)
        .map_err(EventError::Dependency)?
        .iter()
        .any(|(_, bundle)| *bundle == proposal.replaced_bundle)
    {
        return Err(EventError::Invalid(
            "mana production differs from the authored mode",
        ));
    }
    if spec.cost.costs_mana() != proposal.input_spent.is_some()
        || proposal
            .input_spent
            .is_some_and(|bundle| !positive(&bundle))
    {
        return Err(EventError::Invalid(
            "mana production lacks the exact priced input",
        ));
    }

    let tap = if proposal.paid_tap {
        Some(
            TapPlan::prepare(state, catalog, proposal.source, true)?.ok_or(EventError::Invalid(
                "the paid mana source is already tapped",
            ))?,
        )
    } else {
        None
    };
    let live_facts = if catalog.schema_version() >= 5 && tap.is_none() {
        Some(current_characteristics(state, catalog, proposal.source)
            .map_err(EventError::Dependency)?
            .ok_or(EventError::Invalid("mana production lacks exact source characteristics"))?)
    } else {
        None
    };
    let facts = tap.as_ref().map(TapPlan::facts).or(live_facts.as_ref());
    let base_snow = catalog.schema_version() >= 5 && facts.is_some_and(|value| value.snow);
    let base_treasure = facts.is_some_and(|value| treasure_mana_source(state, value));
    let mut lots = Vec::new();
    if positive(&proposal.replaced_bundle) {
        lots.push(ManaLotSpec {
            provider: proposal.source,
            ability: proposal.ability.clone(),
            bundle: proposal.replaced_bundle,
            restriction: proposal.restriction.clone(),
            snow: base_snow,
            treasure: base_treasure,
        });
        if tap
            .as_ref()
            .is_some_and(|tap| tap.facts().has_type(CardType::Land))
        {
            gather_land_riders(state, catalog, proposal.source, excluded, &mut lots)?;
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
        if sacrifice.is_some() {
            return Err(EventError::Unsupported("sacrificial mana self-damage"));
        }
    }
    let can_ignore_in_priority = match &tap {
        Some(plan)
            if is_plain_single_lot_tap(
                true,
                sacrifice.is_some(),
                self_damage.is_some(),
                lots.len(),
                proposal.input_spent.as_ref(),
                proposal.restriction.as_ref(),
            ) && matches!(output, ManaOutput::FixedBundle(_)) =>
        {
            !has_tap_observers(
                state,
                catalog,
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
        self_damage,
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

fn gather_land_riders(
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    excluded: &BTreeSet<ObjectRef>,
    lots: &mut Vec<ManaLotSpec>,
) -> Result<(), EventError> {
    let land = state.object(source)?;
    let mut cached_land_facts: Option<Option<CharacteristicFacts>> = None;
    let mut cached_land_basic: Option<bool> = None;
    for &provider in &land.attachments {
        if excluded.contains(&provider) {
            continue;
        }
        let Some(link) =
            current_object_attachment(state, provider).map_err(EventError::Dependency)?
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
            current_characteristics(state, catalog, provider).map_err(EventError::Dependency)?
        else {
            continue;
        };
        if facts.zone != Zone::Battlefield {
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
                    let loaded = current_characteristics(state, catalog, source)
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
                        let basic = select_battlefield(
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
            let chosen_color = match rider {
                ImmediateManaRider::AttachedLand { .. } => None,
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
            let provider_snow = catalog.schema_version() >= 5 && facts.snow;
            let treasure = treasure_mana_source(state, &facts);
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
    Ok(())
}

fn treasure_mana_source(state: &State, facts: &CharacteristicFacts) -> bool {
    crate::game::actions::uses_native_mana_receipts(state)
        && facts.zone == Zone::Battlefield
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
        | EventKind::AbilityActivated { seat, spent, spent_sources, .. } =>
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
            accumulate_bounded_bundle(
                previous,
                &portion.amounts,
                &original,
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

pub(super) fn validate_final_action_mana(state: &State, kind: &EventKind) -> Result<(), EventError> {
    if action_spent(kind).is_none_or(|(_, _, sources)| sources.is_empty()) {
        return Ok(());
    }
    if !crate::game::actions::uses_native_mana_receipts(state) {
        return Err(EventError::Invalid("mana attribution requires current native history"));
    }
    let prior_to = EventId(tail(state).0.checked_add(1).ok_or(EventError::Invalid("event ID exhausted"))?);
    validate_final_mana(state, prior_to, kind, &mut BTreeMap::new())
}

pub(super) fn validate_final_mana_history(state: &State) -> Result<(), EventError> {
    let mut paid = BTreeMap::new();
    for row in super::journal(state) {
        validate_final_mana(state, row.id, &row.kind, &mut paid)?;
    }
    Ok(())
}

/// Commit exact physical tap and all accepted registered lots through State.
/// This does not open a stack window between the base and immediate riders.
pub fn commit_mana_production(
    state: &mut State,
    catalog: &Catalog,
    prepared: PreparedManaProduction,
) -> Result<ManaProductionReceipt, EventError> {
    commit_mana_production_with_undo(state, catalog, prepared, None)
}

/// Actions supplies its already-validated optional activation-window stamp
/// for the basic undo profile. Shared typed work can foreclose that offer.
pub fn commit_mana_production_with_undo(
    state: &mut State,
    catalog: &Catalog,
    prepared: PreparedManaProduction,
    reversible: Option<ReversibleManaStamp>,
) -> Result<ManaProductionReceipt, EventError> {
    if prepare_mana_production(state, catalog, &prepared.proposal, &BTreeSet::new())? != prepared {
        return Err(EventError::Invalid(
            "mana quote differs from actual production",
        ));
    }
    let production = &prepared.proposal;
    let self_damage_draft = if let Some(amount) = prepared.self_damage {
        if prepared.sacrifice.is_some() {
            return Err(EventError::Unsupported("sacrificial mana self-damage"));
        }
        let source = super::occurrences::damage_source_for_object(
            state,
            catalog,
            production.source,
        )?
        .ok_or(EventError::Invalid(
            "mana self-damage lacks its exact source",
        ))?;
        let proposal = super::damage::DamageProposal {
            source,
            target: super::damage::DamageTarget::Player(production.actor),
            amount,
            combat: false,
        };
        match super::damage::prepare_damage_with_catalog(state, catalog, vec![proposal])? {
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
                2 + u64::from(prepared.sacrifice.is_some())
                    + if prepared.self_damage.is_some() { 2 } else { 0 },
            )
        })
        .ok_or(EventError::Invalid("mana event allocation overflow"))?;
    tail(state)
        .0
        .checked_add(minimum_events)
        .ok_or(EventError::Invalid("mana event allocation overflow"))?;

    let reversible = reversible.filter(|stamp| {
        is_plain_single_lot_tap(
            prepared.tap.is_some(),
            prepared.sacrifice.is_some(),
            prepared.self_damage.is_some(),
            prepared.lots.len(),
            production.input_spent.as_ref(),
            production.restriction.as_ref(),
        ) && stamp.ability == production.ability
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
        })
        .collect();
    let tap_cause = CommittedTapCause::ManaCost {
        positive_output: positive(&production.replaced_bundle),
    };
    let first_new_lot = state.mana_source_lots(production.actor)?.len();
    let (tap, sacrifice, early_observer) = if let Some(movement) = prepared.sacrifice {
        let plan = prepared.tap.as_ref().ok_or(EventError::Invalid(
            "sacrificial mana lacks its approved tap",
        ))?;
        state.set_tapped(production.source, true)?;
        state.mark_permanent_activation(production.source)?;
        let tap = append_committed_tap(state, plan, tap_cause)?;
        let observed = publish_tap_observers(state, catalog, tap, plan, tap_cause)?;
        let arrival = move_zone_for_cost(
            state,
            catalog,
            movement,
            DepartureCause::PaidCost {
                payer: production.actor,
                ability: production.ability.clone(),
                cost_slot: CostSlotId::SOURCE,
                operation: PaidDepartureKind::Sacrifice,
            },
            DepartureDemand::default(),
        )?;
        state.commit_departed_mana_production(
            production.actor,
            &lots,
            production.source,
            arrival.event,
        )?;
        (Some(tap), Some(arrival.event), observed)
    } else {
        state.commit_mana_production(
            production.actor,
            prepared.tap.as_ref().map(|_| production.source),
            &lots,
        )?;
        state.mark_permanent_activation(production.source)?;
        let tap = prepared
            .tap
            .as_ref()
            .map(|plan| append_committed_tap(state, plan, tap_cause))
            .transpose()?;
        (tap, None, false)
    };
    let base = EventKind::ManaProduced {
        seat: production.actor,
        source: production.source,
        ability: production.ability.clone(),
        bundle: production.replaced_bundle,
        input_spent: production.input_spent,
        restriction: production.restriction.clone(),
        snow: prepared.base_snow,
        treasure: prepared.base_treasure,
    };
    let base = emit_optional_cause(state, sacrifice.or(tap), base)?;
    let mut immediate = Vec::new();
    let base_lots = usize::from(positive(&production.replaced_bundle));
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
        state.bind_mana_production_events(production.actor, first_new_lot, &ids)?;
    }
    if let Some(draft) = self_damage_draft {
        super::damage::commit_damage_with_catalog_cause(state, catalog, draft, Some(base))?;
    }
    let observed_ordinary_tap = match (prepared.tap.as_ref(), tap, sacrifice) {
        (Some(plan), Some(tap), None) => {
            publish_tap_observers(state, catalog, tap, plan, tap_cause)?
        }
        _ => early_observer,
    };
    if observed_ordinary_tap && reversible.is_some() {
        state.clear_mana_reversibility(production.actor)?;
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

fn positive(bundle: &ManaBundle) -> bool {
    bundle.iter().any(|&amount| amount > 0)
}

/// Publish the actual spent result of the trusted shared resolution payment.
pub(crate) fn publish_resolution_mana_paid(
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
pub(crate) fn publish_resolution_mana_paid_with_catalog(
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
                            && candidate.object.kind == crate::game::scheduler::StackKind::Spell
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
    let Some(ability) = card.abilities.iter().find(|entry| &entry.id == ability_id) else {
        return Ok(false);
    };
    if !item.triggered_modes.is_empty()
        && item
            .paid_cost
            .as_ref()
            .is_some_and(|paid| !paid.declaration.modes().is_empty())
    {
        return Ok(false);
    }
    let selected_modes = if !item.triggered_modes.is_empty() {
        item.triggered_modes.as_slice()
    } else {
        item.paid_cost
            .as_ref()
            .map_or(&[][..], |paid| paid.declaration.modes())
    };
    let bodies = if selected_modes.len() <= 1 && item.triggered_modes.is_empty() {
        vec![
            crate::game::actions::bound_ability_body(ability, item.paid_cost.as_ref())
                .map_err(EventError::Dependency)?,
        ]
    } else {
        crate::game::actions::bound_mode_parts(ability, selected_modes)
            .map_err(EventError::Dependency)?
    };
    let mut cursor = item.instruction;
    let mut root = None;
    for body in &bodies {
        if cursor < body.instructions.len() {
            root = Some(&body.instructions[cursor]);
            break;
        }
        cursor -= body.instructions.len();
    }
    let Some(operation) = root else {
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
        Operation::OfferOptionalManaPayment {
            payer: payer_ref,
            price,
            then_body,
            else_body,
        } => {
            if mana_cost_is_nonzero(price)
                && spent_covers_mana_cost(spent, price)
                && optional_mana_payer_matches(state, item, payer_ref, payer)?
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
            let targets = crate::game::actions::bound_group(
                declared_groups,
                &item.object.targets,
                TargetGroupId(*group),
            )
            .map_err(EventError::Dependency)?;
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
pub(crate) fn produce_effect_mana(
    state: &mut State, catalog: &Catalog, entry: &crate::game::scheduler::StackEntry, bundle: ManaBundle,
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
    let current = current_characteristics(state, catalog, source).map_err(EventError::Dependency)?;
    let facts = current.as_ref().or_else(|| super::departure(state, source).and_then(|receipt| receipt.effective()))
        .ok_or(EventError::Invalid("effect mana source lacks its exact characteristic receipt"))?;
    let snow = facts.snow;
    let treasure = treasure_mana_source(state, facts);
    let cause = entry.trigger_occurrence.map(|receipt| receipt.discovery.unwrap_or(receipt.cause))
        .filter(|cause| super::event_at(state, *cause).is_some())
        .ok_or(EventError::Invalid("effect mana lacks its actual triggering occurrence"))?;
    let first_new_lot = state.mana_source_lots(payer)?.len();
    state.commit_effect_mana_production(payer,entry.id,ManaSourceLot {
        source,bundle,restriction:None,snow,reversible:None,production_event:None,
    })?;
    let event = emit_caused(state,cause,EventKind::ManaProduced {
        seat: payer, source, ability: ability.id.clone(), bundle, input_spent: None, restriction: None, snow, treasure,
    })?;
    state.bind_mana_production_events(payer,first_new_lot,&[event])?;
    Ok(event)
}

#[cfg(test)]
mod tests {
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
