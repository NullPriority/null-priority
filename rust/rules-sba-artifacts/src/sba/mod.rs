//! State-based pass and mandatory decisions at the scheduler's priority boundary.

pub use self::choices::{
    CONTINUATION_VERSION, CommanderZoneDecision, SbaChoice, SbaChoiceExt, SbaContinuation,
    SbaSelection, validate_prefix,
};
pub use self::pass::{
    PassBasis, PassBasisExt, PassInputs, SbaDestructionContinuation, SbaDestructionContinuationExt,
    SbaPlan, capture, commit as commit_plan, commit_compatible, inputs, plan, resume_destruction as resume_destruction_pass,
    validate_destruction,
};
pub use np_rules_state_data::sba::{SbaEvent, SbaPublicChoice};

pub mod choices;
pub mod pass;

use crate::callbacks::SbaCallbacks;
use np_game_catalog::artifacts::Catalog;
use np_game_catalog::wire::{Error, ErrorCode};
use np_rules_state_data::events::EventKind;
use np_rules_state_data::events::destruction_regeneration::{
    DestructionChoice, DestructionSelection,
};
use np_rules_state_data::state::{SeatId, State, Zone};

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum SbaProgress {
    Stable,
    Awaiting(Box<SbaContinuation>),
    AwaitingDestruction(Box<SbaDestructionContinuation>),
    Ready(SbaPlan),
}

#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct SbaCommit {
    pub state_changed: bool,
    pub performed: bool,
    pub defeated: Vec<SeatId>,
}

pub fn prepare(
    callbacks: &impl SbaCallbacks,
    catalog: &Catalog,
    state: &State,
    apnap: &[SeatId],
) -> Result<SbaProgress, Error> {
    let basis = pass::capture(callbacks, catalog, state, apnap)?;
    if basis.is_stable() {
        return Ok(SbaProgress::Stable);
    }
    progress(callbacks, catalog, state, basis, Vec::new())
}

pub fn choice(continuation: &SbaContinuation) -> &SbaChoice {
    &continuation.pending
}

pub fn validate_continuation(
    callbacks: &impl SbaCallbacks,
    catalog: &Catalog,
    state: &State,
    apnap: &[SeatId],
    continuation: &SbaContinuation,
) -> Result<(), Error> {
    if continuation.version != choices::CONTINUATION_VERSION
        || pass::capture(callbacks, catalog, state, apnap)? != continuation.basis
    {
        return Err(invalid_state("State-based decision facts changed"));
    }
    choices::validate_prefix(&continuation.basis, &continuation.accepted)?;
    if continuation.basis.choices.get(continuation.accepted.len()) != Some(&continuation.pending) {
        return Err(invalid_state(
            "State-based decision does not reproduce its exact choice",
        ));
    }
    Ok(())
}

pub fn resume(
    callbacks: &impl SbaCallbacks,
    catalog: &Catalog,
    state: &mut State,
    apnap: &[SeatId],
    mut continuation: SbaContinuation,
    selection: SbaSelection,
) -> Result<SbaProgress, Error> {
    validate_continuation(callbacks, catalog, state, apnap, &continuation)?;
    if !continuation.pending.accepts(&selection) {
        return Err(Error::new(
            ErrorCode::InvalidSelection,
            "Illegal state-based selection",
        ));
    }
    let actor = continuation.pending.actor();
    if continuation
        .basis
        .choices
        .iter()
        .skip(continuation.accepted.len() + 1)
        .any(|later| later.actor() != actor)
        && let Some(announcement) = public_announcement(state, &continuation.pending, selection)?
    {
        emit(callbacks, state, announcement)?;
    }
    continuation.accepted.push(selection);
    progress(
        callbacks,
        catalog,
        state,
        continuation.basis,
        continuation.accepted,
    )
}

fn public_announcement(
    state: &State,
    prompt: &SbaChoice,
    response: SbaSelection,
) -> Result<Option<SbaEvent>, Error> {
    if let (
        SbaChoice::BattleProtector {
            controller, object, ..
        },
        SbaSelection::BattleProtector { protector },
    ) = (prompt, response)
    {
        let card = state.object(*object)?;
        return Ok(
            (card.zone == Zone::Battlefield && !card.phased_out && !card.face_down).then(|| {
                SbaEvent::BattleProtectorAnnounced {
                    actor: *controller,
                    public_ref: card.public_ref.clone(),
                    protector,
                }
            }),
        );
    }
    let (object, selection) = match (prompt, response) {
        (SbaChoice::Legend { .. }, SbaSelection::KeepLegend { object }) => {
            (object, SbaPublicChoice::KeepLegend)
        }
        (SbaChoice::Commander(request), SbaSelection::CommanderZone { move_to_command }) => {
            let selection = if move_to_command {
                SbaPublicChoice::MoveCommander
            } else {
                SbaPublicChoice::LeaveCommander
            };
            (request.object, selection)
        }
        _ => {
            return Err(invalid_state(
                "State-based announcement has an invalid choice shape",
            ));
        }
    };
    let card = state.object(object)?;
    if card.face_down
        || card.phased_out
        || !matches!(card.zone, Zone::Battlefield | Zone::Graveyard | Zone::Exile)
    {
        return Ok(None);
    }
    Ok(Some(SbaEvent::ChoiceAnnounced {
        actor: prompt.actor(),
        public_ref: card.public_ref.clone(),
        selection,
    }))
}

fn progress(
    callbacks: &impl SbaCallbacks,
    catalog: &Catalog,
    state: &State,
    basis: pass::PassBasis,
    accepted: Vec<SbaSelection>,
) -> Result<SbaProgress, Error> {
    if let Some(pending) = basis.choices.get(accepted.len()).cloned() {
        return Ok(SbaProgress::Awaiting(Box::new(SbaContinuation {
            version: choices::CONTINUATION_VERSION,
            basis,
            accepted,
            pending,
        })));
    }
    pass::plan(callbacks, catalog, state, basis, accepted)
}

pub fn destruction_choice(continuation: &SbaDestructionContinuation) -> &DestructionChoice {
    continuation.choice()
}

pub fn validate_destruction_continuation(
    callbacks: &impl SbaCallbacks,
    catalog: &Catalog,
    state: &State,
    apnap: &[SeatId],
    continuation: &SbaDestructionContinuation,
) -> Result<(), Error> {
    pass::validate_destruction(callbacks, catalog, state, apnap, continuation).map(|_| ())
}

pub fn resume_destruction(
    callbacks: &impl SbaCallbacks,
    catalog: &Catalog,
    state: &State,
    apnap: &[SeatId],
    continuation: SbaDestructionContinuation,
    selection: DestructionSelection,
) -> Result<SbaProgress, Error> {
    pass::resume_destruction(callbacks, catalog, state, apnap, continuation, selection)
}

pub fn commit(
    callbacks: &impl SbaCallbacks,
    catalog: &Catalog,
    state: &mut State,
    plan: SbaPlan,
) -> Result<SbaCommit, Error> {
    pass::commit(callbacks, catalog, state, plan)
}

/// Compatibility for the v1 native pending commander decision. The original
/// valid response still enters the same pass and canonical zone writer.
pub fn complete_commander_zone(
    callbacks: &impl SbaCallbacks,
    catalog: &Catalog,
    state: &mut State,
    apnap: &[SeatId],
    request: CommanderZoneDecision,
    move_to_command: bool,
) -> Result<SbaCommit, Error> {
    let mut basis = pass::capture(callbacks, catalog, state, apnap)?;
    if basis.choices.first() != Some(&SbaChoice::Commander(request)) {
        return Err(Error::new(
            ErrorCode::InvalidSelection,
            "The commander-zone choice has expired",
        ));
    }
    // Old checkpoints exposed one commander prompt at a time.
    basis.choices.truncate(1);
    let SbaProgress::Ready(plan) = pass::plan(
        callbacks,
        catalog,
        state,
        basis,
        vec![SbaSelection::CommanderZone { move_to_command }],
    )?
    else {
        return Err(invalid_state(
            "Legacy commander pass unexpectedly needs a replacement choice",
        ));
    };
    pass::commit_compatible(callbacks, catalog, state, plan)
}

pub(crate) fn emit(
    callbacks: &impl SbaCallbacks,
    state: &mut State,
    event: SbaEvent,
) -> Result<(), Error> {
    callbacks.emit(state, EventKind::StateBased(event))
}

pub(crate) fn invalid_state(detail: impl Into<String>) -> Error {
    Error::new(ErrorCode::InvalidState, detail)
}

pub(crate) fn unsupported(detail: impl Into<String>) -> Error {
    Error::new(ErrorCode::UnsupportedCapability, detail)
}
