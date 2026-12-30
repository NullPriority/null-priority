//! Battlefield activations use one admission, payment and stack path.

use super::funding::{FundingGroup, FundingStep};
use super::payment::{PaymentPlan, PaymentWindow, Price};
use super::targets::target_slots_in;
use super::{
    ActionOutcome, PriorityContext, TargetContext, announced_targets, choice_values, definition,
    event_error, live_player, reject,
};
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, ActivationResult, ActivationSpec, ActivationTiming, CardType,
    Catalog, Keyword, ManaBundle, ManaColorDomain, ManaOutput,
};
use crate::game::events::{EventKind, ZoneProposal, move_zone, publish_action_event};
use crate::game::layers::{CharacteristicRead, EffectiveCreature, effective_creature};
use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
use crate::game::state::{Card, ObjectRef, Player, SeatId, State, Zone};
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
                .map_err(crate::game::state_error)?;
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
            match modes.as_slice() {
                [] => Ok(None),
                [_] => Ok(Some(Vec::new())),
                _ => Ok(Some(vec![ChoiceSlot {
                    id: OUTPUT_SLOT.into(),
                    min: 1,
                    max: 1,
                    options: modes
                        .into_iter()
                        .map(|(mode, _)| ChoiceValue::ManaOutput { mode })
                        .collect(),
                }])),
            }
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
            let event = produce(
                state,
                catalog,
                actor,
                FundingStep {
                    source,
                    ability: ability.id.clone(),
                    mode,
                    bundle,
                },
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
            if spec.cost.tap_source {
                state
                    .set_tapped(source, true)
                    .map_err(crate::game::state_error)?;
            }
            let spent = commit_payment(state, catalog, actor, plan)?;
            if spec.cost.sacrifice_source {
                let proposal = ZoneProposal::for_object(state, source, Zone::Graveyard, None)
                    .map_err(event_error)?;
                move_zone(state, catalog, proposal).map_err(event_error)?;
            }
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
            })
        }
    }
}

fn produce(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    selected: FundingStep,
) -> Result<EventKind, Error> {
    state
        .set_tapped(selected.source, true)
        .map_err(crate::game::state_error)?;
    state
        .add_mana(actor, selected.bundle)
        .map_err(crate::game::state_error)?;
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
    })
}

pub(super) fn commit_payment(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    plan: PaymentPlan,
) -> Result<ManaBundle, Error> {
    for step in plan.steps {
        let event = produce(state, catalog, actor, step)?;
        publish_action_event(state, catalog, event).map_err(event_error)?;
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
    state
        .set_mana(actor, plan.remaining)
        .map_err(crate::game::state_error)?;
    Ok(plan.spent)
}
