//! Battlefield activations use one admission, payment and stack path.

use super::funding::{FundingGroup, FundingStep};
use super::payment::{PaymentPlan, PaymentWindow, Price};
use super::targets::target_slots_in;
use super::{
    ActionOutcome, PaidCostReceipt, PriorityContext, TargetContext, announced_targets,
    choice_values, definition, live_player, reject,
};
use crate::game::artifacts::cost::{CostDeclaration, CostSlotId, PaidObjectCost};
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, ActivationResult, ActivationSpec, ActivationTiming, CardType,
    Catalog, Keyword, ManaBundle, ManaColorDomain, ManaOutput,
};
use crate::game::events::{
    DepartureCause, DepartureDemand, EventKind, PaidDepartureKind, ZoneProposal,
    damage_source_for_object, move_zone, move_zone_for_cost, publish_action_event,
};
use crate::game::layers::{CharacteristicRead, EffectiveCreature, effective_creature};
use crate::game::scheduler::{ProgramRef, StackKind, StackObject, priority_window_clock, turn};
use crate::game::state::{
    Card, ManaSourceLot, ObjectRef, Player, ReversibleManaStamp, SeatId, State, Zone,
};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, ManaModeId, Selection};

pub(super) const OUTPUT_SLOT: &str = "mana_output";

/// Shared control-duration test for attack declarations and tap-symbol costs.
pub(crate) fn creature_can_attack_or_use_tap(
    state: &State,
    actor: SeatId,
    card: &Card,
    creature: &EffectiveCreature,
) -> Result<bool, Error> {
    let player = live_player(state, actor)?;
    Ok(card.controller == actor
        && (card.control_timestamp < player.last_turn_started_at
            || creature.has_keyword(Keyword::Haste)))
}

pub(super) fn available(
    state: &State,
    catalog: &Catalog,
    player: &Player,
    card: &Card,
    spec: &ActivationSpec,
    context: Option<PriorityContext>,
) -> Result<bool, Error> {
    if card.zone != Zone::Battlefield
        || card.controller != player.id
        || card.phased_out
        || card.face_down
        || (spec.cost.tap_source && card.tapped)
        || (spec.timing == ActivationTiming::Sorcery
            && !context.is_some_and(PriorityContext::sorcery_timing))
    {
        return Ok(false);
    }
    if spec.cost.tap_source && definition(catalog, card)?.has_type(CardType::Creature) {
        let creature = effective_creature(state, catalog, card.reference())?.ok_or_else(|| {
            Error::new(ErrorCode::InvalidState, "Missing creature characteristics")
        })?;
        if !creature_can_attack_or_use_tap(state, player.id, card, &creature)? {
            return Ok(false);
        }
    }
    Ok(true)
}

pub(super) fn mana_modes(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    output: &ManaOutput,
) -> Result<Vec<(ManaModeId, ManaBundle)>, Error> {
    let commander;
    let colors = match output {
        ManaOutput::FixedBundle(bundle) => return Ok(vec![(ManaModeId::Fixed, *bundle)]),
        ManaOutput::OneFrom(ManaColorDomain::FixedColors(colors)) => colors.as_slice(),
        ManaOutput::OneFrom(ManaColorDomain::CommanderIdentity) => {
            commander = state
                .commander_colors(catalog, actor)
                .map_err(Error::from)?;
            commander.as_slice()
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

fn read_mana_mode(
    player: &Player,
    modes: &[(ManaModeId, ManaBundle)],
    selection: &Selection,
) -> Result<(ManaModeId, ManaBundle), Error> {
    let choices = choice_values(selection, OUTPUT_SLOT);
    let selected = match (modes, choices) {
        ([only], []) => Some(*only),
        (_, [ChoiceValue::ManaOutput { mode }]) => modes
            .iter()
            .find(|(candidate, _)| candidate == mode)
            .copied(),
        _ => None,
    };
    selected
        .filter(|(_, bundle)| pool_accepts(player, *bundle))
        .ok_or_else(|| Error::new(ErrorCode::InvalidSelection, "Select an offered mana output"))
}

fn pool_accepts(player: &Player, bundle: ManaBundle) -> bool {
    player
        .mana
        .into_iter()
        .zip(bundle)
        .all(|(previous, added)| previous.checked_add(added).is_some())
}

pub(super) fn window<'a>(
    player: &Player,
    catalog: &Catalog,
    card: &Card,
    spec: &ActivationSpec,
    discovered: &'a [FundingGroup],
) -> Result<PaymentWindow<'a>, Error> {
    PaymentWindow::new(
        player.mana,
        Price::new(&spec.cost.mana, 0),
        discovered,
        spec.cost.reserves_source().then_some(card.reference()),
        catalog.schema_version() == 1,
    )
}

pub(super) fn offer_choices(
    frame: &CharacteristicRead<'_>,
    player: &Player,
    context: PriorityContext,
    card: &Card,
    ability: &AbilityDefinition,
    discovered: &[FundingGroup],
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    let state = frame.state();
    let catalog = frame.catalog();
    let AbilityKind::Activated { activation: spec } = &ability.kind else {
        return Ok(None);
    };
    if !available(state, catalog, player, card, spec, Some(context))? {
        return Ok(None);
    }
    match &spec.result {
        ActivationResult::Mana(output) => {
            let mut modes = mana_modes(state, catalog, player.id, output)?;
            modes.retain(|(_, bundle)| pool_accepts(player, *bundle));
            if modes.is_empty() {
                return Ok(None);
            }
            let mut choices = Vec::new();
            if modes.len() > 1 {
                choices.push(ChoiceSlot {
                    id: OUTPUT_SLOT.into(),
                    min: 1,
                    max: 1,
                    options: modes
                        .into_iter()
                        .map(|(mode, _)| ChoiceValue::ManaOutput { mode })
                        .collect(),
                });
            }
            if spec.cost.costs_mana() {
                let payment = window(player, catalog, card, spec, discovered)?;
                if !payment.payable() {
                    return Ok(None);
                }
                choices.extend(payment.slots()?);
            }
            Ok(Some(choices))
        }
        ActivationResult::Stack => {
            let payment = window(player, catalog, card, spec, discovered)?;
            if !payment.payable() {
                return Ok(None);
            }
            let context = TargetContext::announcing(player.id, card.reference());
            let Some(mut choices) = target_slots_in(frame, context, ability)? else {
                return Ok(None);
            };
            choices.extend(payment.slots()?);
            Ok(Some(choices))
        }
    }
}

pub(super) fn activate(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    context: PriorityContext,
    source: ObjectRef,
    ability_id: &str,
    selection: &Selection,
) -> Result<ActionOutcome, Error> {
    let player = live_player(state, actor)?;
    let card = state
        .object(source)
        .map_err(|_| reject("Activation source is stale"))?;
    let definition = definition(catalog, card)?;
    let ability = definition
        .abilities
        .iter()
        .find(|ability| ability.id == ability_id)
        .ok_or_else(|| reject("The activation no longer belongs to the source"))?;
    let AbilityKind::Activated { activation: spec } = &ability.kind else {
        return Err(reject("The selected ability cannot be activated"));
    };
    if !available(state, catalog, player, card, spec, Some(context))? {
        return Err(reject("The selected ability is no longer usable"));
    }
    match &spec.result {
        ActivationResult::Mana(output) => {
            let mut modes = mana_modes(state, catalog, actor, output)?;
            modes.retain(|(_, bundle)| pool_accepts(player, *bundle));
            let (mode, bundle) = read_mana_mode(player, &modes, selection)?;
            let paid_input = if spec.cost.costs_mana() {
                let funding = super::funding::discover(state, catalog, player)?;
                let plan = window(player, catalog, card, spec, &funding)?.plan(selection)?;
                Some(commit_payment(state, catalog, actor, plan)?)
            } else {
                None
            };
            let event = produce(
                state,
                catalog,
                actor,
                FundingStep {
                    source,
                    ability: ability.id.clone(),
                    mode,
                    input: None,
                    bundle,
                },
                paid_input,
                true,
            )?;
            Ok(ActionOutcome::complete(event))
        }
        ActivationResult::Stack => {
            let targets = announced_targets(
                state,
                catalog,
                TargetContext::announcing(actor, source),
                ability,
                selection,
            )?;
            let funding = super::funding::discover(state, catalog, player)?;
            let plan = window(player, catalog, card, spec, &funding)?.plan(selection)?;
            state.clear_mana_reversibility(actor).map_err(Error::from)?;
            if spec.cost.tap_source {
                state.set_tapped(source, true).map_err(Error::from)?;
            }
            let spent = commit_payment(state, catalog, actor, plan)?;
            let source_damage = if ability
                .instructions
                .iter()
                .any(|operation| operation.uses_damage_source())
            {
                Some(
                    damage_source_for_object(state, catalog, source)
                        .map_err(Error::from)?
                        .ok_or_else(|| {
                            Error::new(
                                ErrorCode::InvalidState,
                                "Activated damage source has no exact live witness",
                            )
                        })?,
                )
            } else {
                None
            };
            if catalog.schema_version() >= 3 {
                state
                    .mark_permanent_activation(source)
                    .map_err(Error::from)?;
            }
            let mut source_payment = None;
            if spec.cost.sacrifice_source {
                let proposal = ZoneProposal::for_object(state, source, Zone::Graveyard, None)
                    .map_err(Error::from)?;
                if catalog.schema_version() >= 3 {
                    let arrival = move_zone_for_cost(
                        state,
                        catalog,
                        proposal,
                        DepartureCause::PaidCost {
                            payer: actor,
                            ability: ability.id.clone(),
                            cost_slot: CostSlotId::SOURCE,
                            operation: PaidDepartureKind::Sacrifice,
                        },
                        DepartureDemand {
                            damage: source_damage.is_some(),
                            ..DepartureDemand::default()
                        },
                    )
                    .map_err(Error::from)?;
                    source_payment = Some(PaidObjectCost {
                        slot: CostSlotId::SOURCE,
                        object: source,
                        departure_event: arrival.event,
                    });
                } else {
                    move_zone(state, catalog, proposal).map_err(Error::from)?;
                }
            }
            let paid_cost = (catalog.schema_version() >= 3 || source_damage.is_some()).then(|| {
                PaidCostReceipt {
                    payer: actor,
                    announced_source: source,
                    ability: ability.id.clone(),
                    declaration: CostDeclaration::default(),
                    mana_spent: spent,
                    objects: Vec::new(),
                    source_damage,
                    source_payment,
                }
            });
            Ok(ActionOutcome {
                stack: Some(StackObject {
                    controller: actor,
                    kind: StackKind::ActivatedAbility,
                    source: Some(source),
                    program: ProgramRef {
                        card: definition.id.clone(),
                        ability: Some(ability.id.clone()),
                    },
                    targets: targets.clone(),
                }),
                events: vec![EventKind::AbilityActivated {
                    seat: actor,
                    source,
                    ability: ability.id.clone(),
                    targets,
                    spent,
                }],
                paid_cost,
            })
        }
    }
}

fn basic_fixed_mana(
    catalog: &Catalog,
    card: &Card,
    ability: &str,
    bundle: ManaBundle,
) -> Result<bool, Error> {
    let printed = definition(catalog, card)?;
    if !printed.basic
        || !printed.has_type(CardType::Land)
        || card.zone != Zone::Battlefield
        || card.face_down
        || card.phased_out
        || card.attached_to.is_some()
        || !card.attachments.is_empty()
        || bundle.into_iter().map(u64::from).sum::<u64>() != 1
    {
        return Ok(false);
    }
    let [candidate] = printed.abilities.as_slice() else {
        return Ok(false);
    };
    Ok(candidate.id == ability
        && matches!(
            &candidate.kind,
            AbilityKind::Activated { activation }
                if activation.timing == ActivationTiming::Priority
                    && activation.cost.tap_source
                    && !activation.cost.sacrifice_source
                    && !activation.cost.costs_mana()
                    && matches!(&activation.result, ActivationResult::Mana(ManaOutput::FixedBundle(produced))
                        if *produced == bundle)
        ))
}

pub(super) fn undo_source(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
) -> Result<Option<ObjectRef>, Error> {
    Ok(latest_reversible(state, catalog, actor)?.map(|(lot, _)| lot.source))
}

fn latest_reversible<'a>(
    state: &'a State,
    catalog: &Catalog,
    actor: SeatId,
) -> Result<Option<(&'a ManaSourceLot, &'a ReversibleManaStamp)>, Error> {
    let Some(lot) = state.mana_source_lots(actor).map_err(Error::from)?.last() else {
        return Ok(None);
    };
    let Some(stamp) = &lot.reversible else {
        return Ok(None);
    };
    let clock = priority_window_clock(state);
    let Ok(card) = state.object(lot.source) else {
        return Ok(None);
    };
    let pool = live_player(state, actor)?.mana;
    if stamp.turn_sequence != clock.turn.turn_sequence
        || stamp.step != turn(state).step
        || stamp.priority_epoch != clock.priority_epoch
        || card.controller != actor
        || !card.tapped
        || card.last_activation_turn != Some(stamp.turn_sequence)
        || (0..6).any(|color| {
            pool[color].checked_sub(lot.bundle[color]) != Some(stamp.before_pool[color])
        })
        || !basic_fixed_mana(catalog, card, &stamp.ability, lot.bundle)?
    {
        return Ok(None);
    }
    Ok(Some((lot, stamp)))
}

pub(super) fn undo(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
) -> Result<ActionOutcome, Error> {
    let Some((lot, stamp)) = latest_reversible(state, catalog, actor)? else {
        return Err(reject("There is no valid latest reversible mana source"));
    };
    if lot.source != source {
        return Err(reject(
            "Only the latest reversible mana source can be undone",
        ));
    }
    let stamp = stamp.clone();
    let bundle = state
        .undo_reversible_mana(actor, source, &stamp)
        .map_err(Error::from)?;
    Ok(ActionOutcome::complete(EventKind::ManaUndone {
        seat: actor,
        source,
        ability: stamp.ability,
        bundle,
    }))
}

fn produce(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    selected: FundingStep,
    paid_input: Option<ManaBundle>,
    direct: bool,
) -> Result<EventKind, Error> {
    let input_spent = if let Some(color) = selected.input {
        debug_assert!(paid_input.is_none());
        let mut pool = live_player(state, actor)?.mana;
        pool[color.index()] = pool[color.index()].checked_sub(1).ok_or_else(|| {
            reject("The planned mana input is absent before this source activates")
        })?;
        state.set_mana(actor, pool).map_err(Error::from)?;
        let mut spent = [0; 6];
        spent[color.index()] = 1;
        Some(spent)
    } else {
        paid_input
    };
    let reversible = if direct && input_spent.is_none() && catalog.schema_version() >= 3 {
        let card = state.object(selected.source).map_err(Error::from)?;
        if basic_fixed_mana(catalog, card, &selected.ability, selected.bundle)? {
            let clock = priority_window_clock(state);
            Some(ReversibleManaStamp {
                ability: selected.ability.clone(),
                turn_sequence: clock.turn.turn_sequence,
                step: turn(state).step,
                priority_epoch: clock.priority_epoch,
                before_pool: live_player(state, actor)?.mana,
                previous_activation_turn: card.last_activation_turn,
            })
        } else {
            None
        }
    } else {
        None
    };
    if reversible.is_none() {
        state.clear_mana_reversibility(actor).map_err(Error::from)?;
    }
    state
        .set_tapped(selected.source, true)
        .map_err(Error::from)?;
    state
        .add_mana(actor, selected.bundle)
        .map_err(Error::from)?;
    if catalog.schema_version() >= 3 {
        state
            .mark_permanent_activation(selected.source)
            .map_err(Error::from)?;
        if selected.bundle != [0; 6] {
            state
                .record_mana_lot(
                    actor,
                    ManaSourceLot {
                        source: selected.source,
                        bundle: selected.bundle,
                        reversible,
                    },
                )
                .map_err(Error::from)?;
        }
    }
    if catalog.schema_version() == 1 {
        let color = crate::game::artifacts::ManaColor::ALL
            .into_iter()
            .find(|&color| selected.bundle[color.index()] == 1)
            .ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidState,
                    "Historical mana output lost its fixed color",
                )
            })?;
        return Ok(EventKind::ManaAdded {
            seat: actor,
            source: selected.source,
            ability: selected.ability,
            color,
            amount: 1,
        });
    }
    Ok(EventKind::ManaProduced {
        seat: actor,
        source: selected.source,
        ability: selected.ability,
        bundle: selected.bundle,
        input_spent,
    })
}

pub(super) fn commit_payment(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    plan: PaymentPlan,
) -> Result<ManaBundle, Error> {
    for step in plan.steps {
        let event = produce(state, catalog, actor, step, None, false)?;
        publish_action_event(state, catalog, event).map_err(Error::from)?;
    }
    let pool = live_player(state, actor)?.mana;
    if !(0..6)
        .all(|color| pool[color].checked_sub(plan.spent[color]) == Some(plan.remaining[color]))
    {
        return Err(Error::new(
            ErrorCode::InvalidState,
            "Quoted balance differs from committed funding",
        ));
    }
    state.set_mana(actor, plan.remaining).map_err(Error::from)?;
    Ok(plan.spent)
}
