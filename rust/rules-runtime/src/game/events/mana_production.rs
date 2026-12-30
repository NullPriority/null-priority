//! One source-qualified production proposal for quote, payment and commit.

use super::tap::{
    CommittedTapCause, TapPlan, append_committed_tap, has_tap_observers, publish_tap_observers,
};
use super::{
    DepartureCause, DepartureDemand, EventError, EventId, EventKind, PaidDepartureKind,
    ZoneProposal, emit, emit_caused, move_zone_for_cost, tail,
};
use crate::game::artifacts::activation::{ActivationResult, ManaColorDomain, ManaOutput};
use crate::game::artifacts::cost::CostSlotId;
use crate::game::artifacts::mana_rider::ImmediateManaRider;
use crate::game::artifacts::{
    AbilityId, AbilityKind, CardType, Catalog, ManaBundle, ManaColor, ManaSpendRestriction,
};
use crate::game::attachments::current_object_attachment;
use crate::game::layers::{CharacteristicFacts, current_characteristics};
use crate::game::state::{
    ManaSourceLot, ObjectKind, ObjectRef, ReversibleManaStamp, SeatId, SpentManaPortion, State, Zone,
};
use crate::game::wire::{Error, ManaModeId};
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
            return Err(Error::unsupported(
                "mana.activated.dynamic_quantity",
                "mana_modes",
                "dynamic quantity mana output requires color-domain binding",
            ));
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
        if catalog.schema_version() < 5
            || !proposal.paid_tap
            || spec.cost.costs_mana()
            || proposal.restriction.is_some()
            || card.kind != ObjectKind::Token
            || !definition.card_types.contains(&CardType::Artifact)
            || definition.card_types.contains(&CardType::Land)
            || !matches!(output, ManaOutput::OneFrom(ManaColorDomain::FixedColors(colors))
                if colors.len() == 5 && ManaColor::ALL[..5].iter().all(|color| colors.contains(color)))
        {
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

fn gather_land_riders(
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    excluded: &BTreeSet<ObjectRef>,
    lots: &mut Vec<ManaLotSpec>,
) -> Result<(), EventError> {
    let land = state.object(source)?;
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
        let Some(facts) =
            current_characteristics(state, catalog, provider).map_err(EventError::Dependency)?
        else {
            continue;
        };
        if facts.zone != Zone::Battlefield {
            continue;
        }
        let card = state.object(provider)?;
        let definition = catalog.card(&card.definition).ok_or(EventError::Invalid(
            "attached provider is absent from the pack",
        ))?;
        for ability in &definition.abilities {
            let AbilityKind::ImmediateManaRider { rider } = &ability.kind else {
                continue;
            };
            rider.validate().map_err(EventError::Dependency)?;
            let bundle = match rider {
                ImmediateManaRider::AttachedLand { fixed_bundle } => *fixed_bundle,
                ImmediateManaRider::AttachedChosenColor { subject, amount } => {
                    let Some(land_facts) = current_characteristics(state, catalog, source)
                        .map_err(EventError::Dependency)?
                    else {
                        continue;
                    };
                    let matches_subject = match subject {
                        crate::game::artifacts::mana_rider::ManaRiderSubject::Land => {
                            land_facts.has_type(CardType::Land)
                        }
                        crate::game::artifacts::mana_rider::ManaRiderSubject::Forest => {
                            land_facts.has_type(CardType::Land)
                                && land_facts
                                    .subtypes
                                    .iter()
                                    .any(|subtype| subtype == "forest")
                        }
                    };
                    if !matches_subject {
                        continue;
                    }
                    let Some(color) = state.chosen_color(provider) else {
                        continue;
                    };
                    let mut chosen = [0u32; 6];
                    chosen[color as usize] = *amount;
                    chosen
                }
            };
            lots.push(ManaLotSpec {
                provider,
                ability: ability.id.clone(),
                bundle,
                restriction: None,
                snow: catalog.schema_version() >= 5 && facts.snow,
                treasure: treasure_mana_source(state, &facts),
            });
        }
    }
    Ok(())
}

fn treasure_mana_source(state: &State, facts: &CharacteristicFacts) -> bool {
    crate::game::actions::uses_native_mana_receipts(state) && facts.zone == Zone::Battlefield
        && facts.has_type(CardType::Artifact) && facts.subtypes.iter().any(|kind| kind == "treasure")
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
    let base = if let Some(cause) = sacrifice.or(tap) {
        emit_caused(state, cause, base)?
    } else {
        emit(state, base)?
    };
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
    match cause {
        Some(cause) => emit_caused(state, cause, kind),
        None => emit(state, kind),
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
}
