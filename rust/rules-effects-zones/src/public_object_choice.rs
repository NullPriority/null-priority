//! Public, untargeted object choices over a resolving spell or ability.

#[allow(unused_imports)]
use crate::ext_prelude::*;

use crate::compat::{cause, completed, effect_error, invalid_state, EffectProgress};
use crate::host::{CharacteristicRead, EffectsZonesHost};
use np_card_program::artifacts::instruction::PublicObjectChoice;
use np_card_program::artifacts::instruction_path::InstructionPath;
use np_card_program::artifacts::recipient::RegenerationPolicy;
use np_card_program::artifacts::{CardType, Keyword, Operation, TargetRequirement};
use np_card_program::layer_spec::Modifier;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::events::destruction_regeneration::{
    DestructionCause, DestructionProposal,
};
use np_rules_state_data::events::tap::CommittedTapCause;
use np_rules_state_data::events::zone::ZoneProposal;
use np_rules_state_data::events::EventKind;
use np_rules_state_data::scheduler::{SchedulerEvent, StackEntry};
use np_rules_state_data::state::{ObjectRef, SeatId, State, Zone};
use np_rules_state_data::wire::{ChoiceSlot, ChoiceValue, Error, Target};

pub(super) use np_card_program::vocabulary::public_object_choice::{
    admit, allows_land_return_branch, is_land_return_or_discard,
};

fn greatest(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    controller: Option<SeatId>,
    least: bool,
) -> Result<Vec<ObjectRef>, Error> {
    let read = CharacteristicRead::new(host, state, catalog);
    let mut extreme = None;
    let mut matches = Vec::new();
    for card in state.battlefield().filter(|card| {
        !card.phased_out && controller.is_none_or(|controller| card.controller == controller)
    }) {
        let object = card.reference();
        let Some(facts) = read.current(object)? else {
            continue;
        };
        let Some(power) = facts.power.filter(|_| facts.has_type(CardType::Creature)) else {
            continue;
        };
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
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    choice: PublicObjectChoice,
) -> Result<Vec<Vec<ObjectRef>>, Error> {
    use PublicObjectChoice::*;
    let actor = entry.object.controller;
    if !state.player(actor)?.in_game {
        return Ok(Vec::new());
    }
    let groups = match choice {
        GreatestPowerDestroyEachOpponent => host
            .apnap_order(state)
            .into_iter()
            .filter(|seat| *seat != actor)
            .map(|seat| greatest(host, state, catalog, Some(seat), false))
            .collect::<Result<Vec<_>, _>>()?,
        GreatestPowerExileTargetOpponent => {
            let Some(Target::Player { seat }) = host.bindings_current_bound_target(state, entry, 0)?
            else {
                return Ok(Vec::new());
            };
            let target = Target::Player { seat };
            if !host.target_is_legal(
                state,
                catalog,
                host.bindings_target_context(entry),
                &TargetRequirement::OpponentPlayer,
                &target,
            )? {
                return Ok(Vec::new());
            }
            vec![greatest(host, state, catalog, Some(seat), false)?]
        }
        LeastPowerDestroy => vec![greatest(host, state, catalog, None, true)?],
        EquippedCreatureTapState | OpponentLoneBlocker => {
            return Err(invalid_state(
                "Choice requires a dedicated player or domain",
            ))
        }
        ControlledCreatureIndestructible
        | OwnedFaceUpArtifactToHand
        | ControllerDamageRedirection
        | ControlledLandToHand => {
            let read = CharacteristicRead::new(host, state, catalog);
            let mut options = Vec::new();
            for card in state.cards() {
                let exile_return = choice == OwnedFaceUpArtifactToHand;
                let legal = if exile_return {
                    card.zone == Zone::Exile
                        && !card.face_down
                        && card.physical.is_some()
                        && card.owner == actor
                } else {
                    card.zone == Zone::Battlefield && !card.phased_out && card.controller == actor
                };
                let object = card.reference();
                if legal
                    && read.current(object)?.is_some_and(|facts| {
                        if exile_return {
                            facts.has_type(CardType::Artifact)
                        } else if choice == ControlledLandToHand {
                            facts.has_type(CardType::Land)
                        } else {
                            facts.has_type(CardType::Creature)
                                || (choice == ControllerDamageRedirection
                                    && facts.has_type(CardType::Planeswalker))
                        }
                    })
                {
                    options.push(object);
                }
            }
            vec![options]
        }
    };
    Ok(groups
        .into_iter()
        .filter(|cohort| !cohort.is_empty())
        .collect())
}

fn answers(
    host: &dyn EffectsZonesHost,
    state: &State,
    entry: &StackEntry,
    cohorts: &[Vec<ObjectRef>],
) -> Result<Vec<ObjectRef>, Error> {
    let mut selected = Vec::new();
    for row in host.journal(state) {
        let EventKind::Scheduler(SchedulerEvent::PublicCardChosen {
            actor,
            stack,
            object,
            power,
        }) = &row.kind
        else {
            continue;
        };
        if *stack != entry.id {
            continue;
        }
        if entry.public_announcement.is_none()
            || row.cause != entry.public_announcement
            || *actor != entry.object.controller
            || power.is_some()
            || !cohorts
                .get(selected.len())
                .is_some_and(|cohort| cohort.contains(object))
        {
            return Err(invalid_state(
                "Public object choice lost its authenticated cohort or order",
            ));
        }
        selected.push(*object);
    }
    Ok(selected)
}

fn equipped_creature(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Option<ObjectRef>, Error> {
    let Some(source) = host.bindings_live_battlefield_source(state, entry) else {
        return Ok(None);
    };
    let live = CharacteristicRead::new(host, state, catalog);
    if !live.current(source)?.is_some_and(|facts| {
        facts.has_type(CardType::Artifact)
            && facts
                .subtypes
                .iter()
                .any(|subtype| subtype.eq_ignore_ascii_case("equipment"))
    }) {
        return Ok(None);
    }
    host.attached_permanent_resolve_attached_permanent(
        state,
        catalog,
        source,
        &[CardType::Creature],
        None,
    )
}

pub(super) fn apply_equipped_tap_state(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    answer: &ChoiceValue,
) -> Result<EffectProgress, Error> {
    let ChoiceValue::Option { id } = answer else {
        return Err(invalid_state(
            "Equipped creature choice lost its tap-state option",
        ));
    };
    let tapped = match id.as_str() {
        "tap" => true,
        "untap" => false,
        "decline" => return Ok(completed(false)),
        _ => {
            return Err(invalid_state(
                "Equipped creature choice changed its tap-state option",
            ))
        }
    };
    let Some(creature) = equipped_creature(host, state, catalog, entry)? else {
        return Ok(completed(false));
    };
    let changed = host
        .commit_ordinary_tap(state, catalog, creature, tapped, CommittedTapCause::Effect)
        .map_err(|error| effect_error(entry, error))?
        .is_some();
    Ok(completed(changed))
}

pub fn slot(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    choice: PublicObjectChoice,
) -> Result<Option<ChoiceSlot>, Error> {
    if choice == PublicObjectChoice::EquippedCreatureTapState {
        return Ok(equipped_creature(host, state, catalog, entry)?.map(|_| ChoiceSlot {
            id: "choose_equipped_tap_state".into(),
            min: 1,
            max: 1,
            options: ["tap", "untap", "decline"]
                .into_iter()
                .map(|id| ChoiceValue::Option { id: id.into() })
                .collect(),
        }));
    }
    let groups = cohorts(host, state, catalog, entry, choice)?;
    let answers = answers(host, state, entry, &groups)?;
    let Some(domain) = groups.get(answers.len()) else {
        return Ok(None);
    };
    Ok(Some(ChoiceSlot {
        id: "choose_public_object".into(),
        min: u16::from(choice != PublicObjectChoice::OwnedFaceUpArtifactToHand),
        max: 1,
        options: domain
            .iter()
            .map(|&object| ChoiceValue::Target {
                target: Target::Object { object },
            })
            .collect(),
    }))
}

fn completed_choices(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    choice: PublicObjectChoice,
) -> Result<Vec<ObjectRef>, Error> {
    let groups = cohorts(host, state, catalog, entry, choice)?;
    let selected = answers(host, state, entry, &groups)?;
    if selected.len() != groups.len() || selected.is_empty() {
        return Err(invalid_state(
            "Public object choice did not commit all required roles",
        ));
    }
    Ok(selected)
}

pub fn zone_proposals(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    choice: PublicObjectChoice,
) -> Result<Vec<ZoneProposal>, Error> {
    let destination = match choice {
        PublicObjectChoice::OwnedFaceUpArtifactToHand
        | PublicObjectChoice::ControlledLandToHand => Zone::Hand,
        PublicObjectChoice::GreatestPowerExileTargetOpponent => Zone::Exile,
        _ => {
            return Err(invalid_state(
                "Public object choices do not have a zone destination",
            ))
        }
    };
    completed_choices(host, state, catalog, entry, choice)?
        .into_iter()
        .map(|object| ZoneProposal::for_object(state, object, destination, None).map_err(Error::from))
        .collect()
}

pub fn destruction_proposals(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    choice: PublicObjectChoice,
) -> Result<Vec<DestructionProposal>, Error> {
    let regeneration = if choice == PublicObjectChoice::LeastPowerDestroy {
        RegenerationPolicy::Prohibited
    } else {
        RegenerationPolicy::Allowed
    };
    Ok(completed_choices(host, state, catalog, entry, choice)?
        .into_iter()
        .map(|subject| DestructionProposal {
            subject,
            cause: DestructionCause::Effect {
                event: cause(entry),
            },
            regeneration,
        })
        .collect())
}

pub fn force_sole_least(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
    path: &InstructionPath,
) -> Result<Option<EffectProgress>, Error> {
    let choice = PublicObjectChoice::LeastPowerDestroy;
    let groups = cohorts(host, state, catalog, entry, choice)?;
    let [candidates] = groups.as_slice() else {
        return Ok(None);
    };
    let [only] = candidates.as_slice() else {
        return Ok(None);
    };
    let announcement = entry
        .public_announcement
        .ok_or_else(|| invalid_state("least-power choice lost its announcement"))?;
    host.emit_caused(
        state,
        announcement,
        EventKind::Scheduler(SchedulerEvent::PublicCardChosen {
            actor: entry.object.controller,
            stack: entry.id,
            object: *only,
            power: None,
        }),
    )
    .map_err(|error| effect_error(entry, error))?;
    apply(host, state, catalog, entry, operation, choice, *only, path).map(Some)
}

pub(super) fn apply(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    op: &Operation,
    choice: PublicObjectChoice,
    object: ObjectRef,
    path: &InstructionPath,
) -> Result<EffectProgress, Error> {
    use PublicObjectChoice::*;
    match choice {
        EquippedCreatureTapState | OpponentLoneBlocker => Err(invalid_state(
            "Choice requires a dedicated player or domain",
        )),
        ControllerDamageRedirection => Ok(completed(
            host.prevention_redirect_controlled_damage_to(state, entry, object)?,
        )),
        ControlledCreatureIndestructible => {
            let modifier = Modifier {
                keywords: vec![Keyword::Indestructible],
                ..Default::default()
            };
            Ok(completed(host.modifiers_modify_target(
                state, catalog, entry, object, &modifier, None,
            )?))
        }
        OwnedFaceUpArtifactToHand | ControlledLandToHand | GreatestPowerExileTargetOpponent => {
            host.start_zone_change(state, catalog, entry, op, None, path)
        }
        GreatestPowerDestroyEachOpponent | LeastPowerDestroy => {
            let proposals = destruction_proposals(host, state, catalog, entry, choice)?;
            let progress = host
                .prepare_destruction_progress(state, catalog, proposals, Vec::new())
                .map_err(|error| effect_error(entry, error))?;
            host.finish_sweep_destruction(state, catalog, entry, path, progress)
        }
    }
}
