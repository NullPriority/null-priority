//! Public, untargeted object choices over a resolving spell or ability.

use crate::game::artifacts::action_targets::TargetGroup;
use crate::game::artifacts::instruction::PublicObjectChoice;
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::recipient::RegenerationPolicy;
use crate::game::artifacts::{AbilityDefinition, AbilityKind, CardType, Catalog, Keyword, Operation, TargetRequirement, TriggerEvent};
use crate::game::events::{self, DestructionCause, DestructionProposal, EventKind, ZoneProposal};
use crate::game::layers::{CharacteristicRead, Modifier};
use crate::game::scheduler::{self, SchedulerEvent, StackEntry};
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, Target};

use super::{EffectProgress, bindings, completed, invalid_artifact, invalid_state};

pub(super) fn is_land_return_or_discard(operation: &Operation) -> bool {
    use crate::game::artifacts::{ApnapAction, ApnapZone, ObjectPredicate, RecipientRef};
    matches!(operation, Operation::ChooseOption { player:RecipientRef::Controller, target:None, options }
        if matches!(options.as_slice(), [discard, land]
            if matches!(land.as_slice(), [Operation::ChoosePublicObject { choice:PublicObjectChoice::ControlledLandToHand }])
                && matches!(discard.as_slice(), [Operation::ChooseCardsApnap { selection }]
                    if selection.players == RecipientRef::Controller && selection.action == ApnapAction::Discard
                        && selection.zone == ApnapZone::Hand && selection.count == 1 && selection.hidden
                        && selection.count_expr.is_none() && selection.minimum.is_none() && selection.alternative_discard.is_none()
                        && selection.predicate == (ObjectPredicate { zones:vec![Zone::Hand], ..Default::default() }))))
}

pub(super) fn allows_land_return_branch(
    ability: &AbilityDefinition, targets: &[TargetRequirement], operation: &Operation,
) -> bool {
    matches!(ability.kind, AbilityKind::Spell) && !ability.has_mode_shape()
        && targets.is_empty() && ability.target_groups.is_empty()
        && matches!(ability.instructions.as_slice(), [Operation::Draw { amount:2 }, choice]
            if is_land_return_or_discard(choice)
                && matches!(choice, Operation::ChooseOption { options, .. }
                    if options.iter().any(|branch| branch.as_slice() == std::slice::from_ref(operation))))
}

pub(super) fn admit(
    catalog: &Catalog, ability: &AbilityDefinition, targets: &[TargetRequirement],
    instructions: &[Operation], groups: &[TargetGroup], choice: PublicObjectChoice,
) -> Result<(), Error> {
    use PublicObjectChoice::*;
    if choice == ControlledLandToHand {
        return if catalog.schema_version() >= 6 && groups.is_empty()
            && allows_land_return_branch(ability, targets, &Operation::ChoosePublicObject { choice })
        {
            Ok(())
        } else {
            Err(invalid_artifact("Untargeted land return needs its drawn-card discard alternative"))
        };
    }
    let exact_frame = match choice {
        ControlledLandToHand => false,
        ControlledCreatureIndestructible => matches!(ability.kind, AbilityKind::Spell)
            && ability.has_mode_shape() && ability.costs.as_ref().is_some_and(|cost| cost.has_mode_mana_prices())
            && targets.is_empty(),
        EquippedCreatureTapState => matches!(&ability.kind, AbilityKind::Activated { activation }
            if activation.access == crate::game::artifacts::ActivationAccess::BattlefieldController
                && matches!(activation.result, crate::game::artifacts::ActivationResult::Stack))
            && !ability.has_mode_shape() && targets.is_empty(),
        OwnedFaceUpArtifactToHand => matches!(&ability.kind, AbilityKind::Activated { activation }
            if activation.cost.loyalty_delta.is_some_and(|delta| delta < 0))
            && !ability.has_mode_shape() && targets.is_empty(),
        GreatestPowerDestroyEachOpponent => matches!(ability.kind,
            AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield })
            && !ability.has_mode_shape() && targets.is_empty(),
        ControllerDamageRedirection => matches!(ability.kind, AbilityKind::Spell)
            && !ability.has_mode_shape() && targets.is_empty(),
        OpponentLoneBlocker => matches!(ability.kind, AbilityKind::Spell)
            && !ability.has_mode_shape() && targets == [TargetRequirement::OpponentPlayer],
        LeastPowerDestroy => targets.is_empty() && !ability.has_mode_shape()
            && matches!(&ability.kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) }
                if subscription.source == events::SourceRoster::Battlefield
                    && subscription.cardinality == events::Cardinality::EachMember
                    && subscription.limit.is_none() && subscription.intervening.is_none()
                    && matches!(&subscription.timing, events::Timing::Step {
                        step: scheduler::Step::Upkeep,
                        player: events::StepPlayer::Controller(crate::game::artifacts::trigger::PlayerRelation::Controller),
                        only_first_postcombat_main: false,
                    })),
        GreatestPowerExileTargetOpponent => matches!(ability.kind,
            AbilityKind::Triggered { event: TriggerEvent::SagaChapter { .. } })
            && !ability.has_mode_shape() && targets == [TargetRequirement::OpponentPlayer],
    };
    if catalog.schema_version() < 6 || !exact_frame || !groups.is_empty()
        || !matches!(instructions, [Operation::ChoosePublicObject { choice: authored }] if *authored == choice)
    {
        return Err(invalid_artifact("Public object choice lost its source or target contract"));
    }
    Ok(())
}

fn greatest(
    state: &State, catalog: &Catalog, controller: Option<SeatId>, least: bool,
) -> Result<Vec<ObjectRef>, Error> {
    let read = CharacteristicRead::new(state, catalog);
    let mut extreme = None;
    let mut matches = Vec::new();
    for card in state.battlefield().filter(|card| !card.phased_out
        && controller.is_none_or(|controller| card.controller == controller)) {
        let object = card.reference();
        let Some(facts) = read.current(object)? else { continue; };
        let Some(power) = facts.power.filter(|_| facts.has_type(CardType::Creature)) else { continue; };
        if extreme.is_none_or(|value| if least { power < value } else { power > value }) {
            extreme = Some(power);
            matches.clear();
        }
        if extreme == Some(power) {
            matches.push(object);
        }
    }
    Ok(matches)
}

fn cohorts(
    state: &State, catalog: &Catalog, entry: &StackEntry, choice: PublicObjectChoice,
) -> Result<Vec<Vec<ObjectRef>>, Error> {
    use PublicObjectChoice::*;
    let actor = entry.object.controller;
    if !state.player(actor)?.in_game {
        return Ok(Vec::new());
    }
    let groups = match choice {
        GreatestPowerDestroyEachOpponent => scheduler::apnap_order(state).into_iter()
            .filter(|seat| *seat != actor)
            .map(|seat| greatest(state, catalog, Some(seat), false))
            .collect::<Result<Vec<_>, _>>()?,
        GreatestPowerExileTargetOpponent => {
            let Some(Target::Player { seat }) = bindings::current_bound_target(state, entry, 0)? else {
                return Ok(Vec::new());
            };
            let target = Target::Player { seat };
            if !crate::game::actions::target_is_legal(
                state, catalog, bindings::target_context(entry), &TargetRequirement::OpponentPlayer, &target,
            )? {
                return Ok(Vec::new());
            }
            vec![greatest(state, catalog, Some(seat), false)?]
        }
        LeastPowerDestroy => vec![greatest(state, catalog, None, true)?],
        EquippedCreatureTapState | OpponentLoneBlocker =>
            return Err(invalid_state("Choice requires a dedicated player or domain")),
        ControlledCreatureIndestructible | OwnedFaceUpArtifactToHand | ControllerDamageRedirection | ControlledLandToHand => {
            let read = CharacteristicRead::new(state, catalog);
            let mut options = Vec::new();
            for card in state.cards() {
                let exile_return = choice == OwnedFaceUpArtifactToHand;
                let legal = if exile_return {
                    card.zone == Zone::Exile && !card.face_down && card.physical.is_some() && card.owner == actor
                } else {
                    card.zone == Zone::Battlefield && !card.phased_out && card.controller == actor
                };
                let object = card.reference();
                if legal && read.current(object)?.is_some_and(|facts| {
                    if exile_return { facts.has_type(CardType::Artifact) }
                    else if choice == ControlledLandToHand { facts.has_type(CardType::Land) }
                    else { facts.has_type(CardType::Creature)
                        || (choice == ControllerDamageRedirection && facts.has_type(CardType::Planeswalker)) }
                }) {
                    options.push(object);
                }
            }
            vec![options]
        }
    };
    Ok(groups.into_iter().filter(|cohort| !cohort.is_empty()).collect())
}

fn answers(
    state: &State, entry: &StackEntry, cohorts: &[Vec<ObjectRef>],
) -> Result<Vec<ObjectRef>, Error> {
    let mut selected = Vec::new();
    for row in events::journal(state) {
        let EventKind::Scheduler(SchedulerEvent::PublicCardChosen { actor, stack, object, power }) =
            &row.kind else { continue; };
        if *stack != entry.id { continue; }
        if entry.public_announcement.is_none() || row.cause != entry.public_announcement
            || *actor != entry.object.controller || power.is_some()
            || !cohorts.get(selected.len()).is_some_and(|cohort| cohort.contains(object))
        {
            return Err(invalid_state("Public object choice lost its authenticated cohort or order"));
        }
        selected.push(*object);
    }
    Ok(selected)
}

fn equipped_creature(
    state: &State, catalog: &Catalog, entry: &StackEntry,
) -> Result<Option<ObjectRef>, Error> {
    let Some(source) = bindings::live_battlefield_source(state, entry) else {
        return Ok(None);
    };
    let live = CharacteristicRead::new(state, catalog);
    if !live.current(source)?.is_some_and(|facts| facts.has_type(CardType::Artifact)
        && facts.subtypes.iter().any(|subtype| subtype.eq_ignore_ascii_case("equipment")))
    {
        return Ok(None);
    }
    super::attached_permanent::resolve_attached_permanent(state, catalog, source, &[CardType::Creature], None)
}

pub(super) fn apply_equipped_tap_state(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, answer: &ChoiceValue,
) -> Result<EffectProgress, Error> {
    let ChoiceValue::Option { id } = answer else {
        return Err(invalid_state("Equipped creature choice lost its tap-state option"));
    };
    let tapped = match id.as_str() {
        "tap" => true,
        "untap" => false,
        "decline" => return Ok(completed(false)),
        _ => return Err(invalid_state("Equipped creature choice changed its tap-state option")),
    };
    let Some(creature) = equipped_creature(state, catalog, entry)? else { return Ok(completed(false)); };
    let changed = events::commit_ordinary_tap(state, catalog, creature, tapped, events::CommittedTapCause::Effect)
        .map_err(|error| super::effect_error(entry, error))?.is_some();
    Ok(completed(changed))
}

pub(super) fn slot(
    state: &State, catalog: &Catalog, entry: &StackEntry, choice: PublicObjectChoice,
) -> Result<Option<ChoiceSlot>, Error> {
    if choice == PublicObjectChoice::EquippedCreatureTapState {
        return Ok(equipped_creature(state, catalog, entry)?.map(|_| ChoiceSlot {
            id: "choose_equipped_tap_state".into(), min: 1, max: 1,
            options: ["tap", "untap", "decline"].into_iter()
                .map(|id| ChoiceValue::Option { id: id.into() }).collect(),
        }));
    }
    let groups = cohorts(state, catalog, entry, choice)?;
    let answers = answers(state, entry, &groups)?;
    let Some(domain) = groups.get(answers.len()) else { return Ok(None); };
    Ok(Some(ChoiceSlot {
        id: "choose_public_object".into(),
        min: u16::from(choice != PublicObjectChoice::OwnedFaceUpArtifactToHand),
        max: 1,
        options: domain.iter().map(|&object|
            ChoiceValue::Target { target: Target::Object { object } }).collect(),
    }))
}

fn completed_choices(
    state: &State, catalog: &Catalog, entry: &StackEntry, choice: PublicObjectChoice,
) -> Result<Vec<ObjectRef>, Error> {
    let groups = cohorts(state, catalog, entry, choice)?;
    let selected = answers(state, entry, &groups)?;
    if selected.len() != groups.len() || selected.is_empty() {
        return Err(invalid_state("Public object choice did not commit all required roles"));
    }
    Ok(selected)
}

pub(super) fn zone_proposals(
    state: &State, catalog: &Catalog, entry: &StackEntry, choice: PublicObjectChoice,
) -> Result<Vec<ZoneProposal>, Error> {
    let destination = match choice {
        PublicObjectChoice::OwnedFaceUpArtifactToHand | PublicObjectChoice::ControlledLandToHand => Zone::Hand,
        PublicObjectChoice::GreatestPowerExileTargetOpponent => Zone::Exile,
        _ => return Err(invalid_state("Public object choices do not have a zone destination")),
    };
    completed_choices(state, catalog, entry, choice)?.into_iter()
        .map(|object| ZoneProposal::for_object(state, object, destination, None).map_err(Error::from))
        .collect()
}

pub(super) fn destruction_proposals(
    state: &State, catalog: &Catalog, entry: &StackEntry, choice: PublicObjectChoice,
) -> Result<Vec<DestructionProposal>, Error> {
    let regeneration = if choice == PublicObjectChoice::LeastPowerDestroy {
        RegenerationPolicy::Prohibited
    } else { RegenerationPolicy::Allowed };
    Ok(completed_choices(state, catalog, entry, choice)?
        .into_iter().map(|subject| DestructionProposal {
            subject,
            cause: DestructionCause::Effect { event: super::cause(entry) },
            regeneration,
        }).collect())
}

pub(super) fn force_sole_least(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &Operation, path: &InstructionPath,
) -> Result<Option<EffectProgress>, Error> {
    let choice = PublicObjectChoice::LeastPowerDestroy;
    let groups = cohorts(state, catalog, entry, choice)?;
    let [candidates] = groups.as_slice() else { return Ok(None); };
    let [only] = candidates.as_slice() else { return Ok(None); };
    let announcement = entry.public_announcement.ok_or_else(|| invalid_state("least-power choice lost its announcement"))?;
    events::emit_caused(state, announcement, EventKind::Scheduler(SchedulerEvent::PublicCardChosen {
        actor: entry.object.controller, stack: entry.id, object: *only, power: None,
    })).map_err(|error| super::effect_error(entry, error))?;
    apply(state, catalog, entry, operation, choice, *only, path).map(Some)
}

pub(super) fn apply(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, op: &Operation,
    choice: PublicObjectChoice, object: ObjectRef, path: &InstructionPath,
) -> Result<EffectProgress, Error> {
    use PublicObjectChoice::*;
    match choice {
        EquippedCreatureTapState | OpponentLoneBlocker =>
            Err(invalid_state("Choice requires a dedicated player or domain")),
        ControllerDamageRedirection =>
            Ok(completed(super::prevention::redirect_controlled_damage_to(state, entry, object)?)),
        ControlledCreatureIndestructible => {
            let modifier = Modifier { keywords: vec![Keyword::Indestructible], ..Default::default() };
            Ok(completed(super::modifiers::modify_target(state, catalog, entry, object, &modifier, None)?))
        }
        OwnedFaceUpArtifactToHand | ControlledLandToHand | GreatestPowerExileTargetOpponent =>
            super::start_zone_change(state, catalog, entry, op, None, path),
        GreatestPowerDestroyEachOpponent | LeastPowerDestroy => {
            let proposals = destruction_proposals(state, catalog, entry, choice)?;
            let progress = events::prepare_destruction_progress(state, catalog, proposals, Vec::new())
                .map_err(|error| super::effect_error(entry, error))?;
            super::finish_sweep_destruction(state, catalog, entry, path, progress)
        }
    }
}
