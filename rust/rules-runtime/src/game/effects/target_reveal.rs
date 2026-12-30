//! Bind the ordinary zone arrival to its one later library disclosure.

use super::{bindings, effect_error, invalid_state, path};
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::{CardType, Catalog, Operation, RecipientRef};
use crate::game::events::{self, EventId, LibraryRevealReceipt, ZoneArrival, ZoneProposal};
use crate::game::scheduler::StackEntry;
use crate::game::state::{SeatId, StackId, State, Zone};
use crate::game::wire::{Error, Target};
use serde::{Deserialize, Serialize};

/// One adjacent result kept on the resolving stack entry. The event journal,
/// not this handle, owns the actual shuffle and original departure facts.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct EffectResultReceipt {
    stack: StackId,
    actor: SeatId,
    authored: InstructionPath,
    result: CompletedEffectResult,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
enum CompletedEffectResult {
    OwnerLibraryShuffle {
        departure: EventId,
        shuffle: EventId,
    },
}

/// Run the mandatory shuffle only when the existing prepared zone transaction
/// has committed. The owner's actual library is shuffled even after redirect.
pub(crate) fn commit_target_shuffle(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    authored: &InstructionPath,
    arrivals: &[ZoneArrival],
) -> Result<EffectResultReceipt, Error> {
    let Operation::ShuffleTargetIntoOwnerLibrary { target } =
        path::operation_at(catalog, entry, authored)?
    else {
        return Err(invalid_state(
            "library shuffle result lost its authored movement",
        ));
    };
    let Some(Target::Object { object }) = entry.object.targets.get(usize::from(*target)) else {
        return Err(invalid_state(
            "library shuffle has no exact announced target",
        ));
    };
    let [arrival] = arrivals else {
        return Err(invalid_state(
            "library shuffle expects one committed departure",
        ));
    };
    let old = bindings::prior_zone_target(state, entry, usize::from(*target))?;
    if old.event != arrival.event || arrival.previous != *object || old.before.object != *object {
        return Err(invalid_state(
            "library shuffle names a different committed departure",
        ));
    }
    let owner = old.before.owner;
    let departure = old.event;
    let shuffle = events::shuffle_library_for_effect(state, owner, Some(departure))
        .map_err(|error| effect_error(entry, error))?;
    Ok(EffectResultReceipt {
        stack: entry.id,
        actor: entry.object.controller,
        authored: authored.clone(),
        result: CompletedEffectResult::OwnerLibraryShuffle { departure, shuffle },
    })
}

fn checked_owner_shuffle(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    authored: &InstructionPath,
    prior: &EffectResultReceipt,
) -> Result<(SeatId, EventId), Error> {
    let Operation::RevealLibraryTopFor {
        recipient: RecipientRef::TargetOwner { slot },
    } = path::operation_at(catalog, entry, authored)?
    else {
        return Err(invalid_state(
            "library reveal has no exact authored target owner",
        ));
    };
    if prior.stack != entry.id
        || prior.actor != entry.object.controller
        || !prior.authored.children().is_empty()
        || !authored.children().is_empty()
        || prior.authored.root().checked_add(1) != Some(authored.root())
    {
        return Err(invalid_state(
            "library reveal names another stack or prior instruction",
        ));
    }
    let CompletedEffectResult::OwnerLibraryShuffle { departure, shuffle } = prior.result;
    let old = bindings::prior_zone_target(state, entry, usize::from(*slot))?;
    if old.event != departure {
        return Err(invalid_state(
            "library reveal names a different target departure",
        ));
    }
    let owner = old.before.owner;
    events::validate_owner_library_shuffle(state, owner, departure, shuffle)
        .map_err(|error| effect_error(entry, error))?;
    Ok((owner, shuffle))
}

pub(crate) fn validate_previous_result(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<(), Error> {
    let Some(prior) = &entry.previous_effect_result else {
        if matches!(
            super::next_operation(catalog, entry)?,
            Some(Operation::RevealLibraryTopFor { .. })
        ) {
            return Err(invalid_state(
                "library reveal lost its preceding shuffle receipt",
            ));
        }
        return Ok(());
    };
    let authored = InstructionPath::flat(entry.instruction)
        .ok_or_else(|| invalid_state("library reveal has no stable root"))?;
    checked_owner_shuffle(state, catalog, entry, &authored, prior).map(|_| ())
}

pub(crate) struct RevealedTop {
    pub receipt: LibraryRevealReceipt,
    /// A permanent enters via normal entry, including any later legal decision.
    pub proposal: Option<ZoneProposal>,
}

pub(crate) fn begin_top_reveal(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    authored: &InstructionPath,
    prior: &EffectResultReceipt,
) -> Result<Option<RevealedTop>, Error> {
    let (owner, shuffle) = checked_owner_shuffle(state, catalog, entry, authored, prior)?;
    let Some(receipt) = events::reveal_public_library_top(state, owner, shuffle)
        .map_err(|error| effect_error(entry, error))?
    else {
        return Ok(None);
    };
    let definition = catalog
        .card(receipt.card())
        .ok_or_else(|| invalid_state("revealed library member lacks its admitted definition"))?;
    let permanent = definition.card_types.iter().any(|kind| {
        matches!(
            kind,
            CardType::Artifact
                | CardType::Battle
                | CardType::Creature
                | CardType::Enchantment
                | CardType::Land
                | CardType::Planeswalker
        )
    });
    let proposal = if permanent {
        Some(
            ZoneProposal::for_object(state, receipt.object(), Zone::Battlefield, Some(owner))
                .map_err(|error| effect_error(entry, error))?,
        )
    } else {
        None
    };
    Ok(Some(RevealedTop { receipt, proposal }))
}

pub(crate) fn validate_revealed_entry(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    authored: &InstructionPath,
    receipt: &LibraryRevealReceipt,
    continuation: &events::ZoneContinuation,
) -> Result<(), Error> {
    let (owner, cause, destination) = match path::operation_at(catalog, entry, authored)? {
        Operation::Library {
            instruction: crate::game::artifacts::library::LibraryInstruction::RevealLandOrHand,
        } => (
            entry.object.controller,
            super::cause(entry),
            land_or_hand_destination(catalog, receipt)?,
        ),
        _ => {
            let prior = entry
                .previous_effect_result
                .as_ref()
                .ok_or_else(|| invalid_state("held reveal lost its committed shuffle"))?;
            let (owner, shuffle) = checked_owner_shuffle(state, catalog, entry, authored, prior)?;
            (owner, Some(shuffle), Zone::Battlefield)
        }
    };
    if receipt.owner() != owner
        || events::event_at(state, receipt.event()).and_then(|row| row.cause) != cause
    {
        return Err(invalid_state(
            "held reveal belongs to a different owner or event",
        ));
    }
    events::validate_held_public_library_reveal(state, receipt)
        .map_err(|error| effect_error(entry, error))?;
    let expected = ZoneProposal::for_object(
        state,
        receipt.object(),
        destination,
        (destination == Zone::Battlefield).then_some(owner),
    )
    .map_err(|error| effect_error(entry, error))?;
    if continuation.proposals() != [expected]
        || !continuation.options().enters_tapped.is_empty()
        || continuation.options().cause != Some(receipt.event())
    {
        return Err(invalid_state(
            "held reveal changed the proposed permanent entry",
        ));
    }
    Ok(())
}

use super::{EffectProgress, PendingInstruction, completed, pending_effect};
use crate::game::attachments::{
    AuraEntry, AuraEntryChoice, AuraEntryFailure, AuraEntryProgress, prepare_aura_entry,
    resume_aura_entry,
};
use crate::game::wire::{ChoiceSlot, ChoiceValue};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct AuraHost {
    choice: AuraEntryChoice,
    recipient: crate::game::state::ObjectRef,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    approval: Option<crate::game::scheduler::NativeDecisionReceipt>,
}

pub(crate) fn aura_slot(choice: &AuraEntryChoice) -> ChoiceSlot {
    ChoiceSlot {
        id: crate::game::scheduler::replies::SELECTION_CARDS.into(),
        min: 1,
        max: 1,
        options: choice
            .candidates
            .iter()
            .copied()
            .map(|object| ChoiceValue::Target {
                target: Target::Object { object },
            })
            .collect(),
    }
}

fn enchant<'a>(
    catalog: &'a Catalog,
    receipt: &LibraryRevealReceipt,
) -> Result<&'a crate::game::artifacts::AuraEnchant, Error> {
    catalog
        .card(receipt.card())
        .and_then(|definition| definition.aura_enchant.as_ref())
        .ok_or_else(|| invalid_state("revealed Aura has no checked Enchant predicate"))
}

fn aura_choice(
    state: &State,
    catalog: &Catalog,
    receipt: &LibraryRevealReceipt,
) -> Result<AuraEntryProgress, Error> {
    prepare_aura_entry(
        state,
        catalog,
        enchant(catalog, receipt)?,
        receipt.object(),
        receipt.owner(),
        AuraEntry::Unspecified,
    )
}

pub(crate) fn prepare_revealed_entry(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    revealed: RevealedTop,
) -> Result<EffectProgress, Error> {
    let RevealedTop { receipt, proposal } = revealed;
    let Some(proposal) = proposal else {
        return Ok(completed(true));
    };
    if proposal.destination == Zone::Battlefield
        && catalog
            .card(receipt.card())
            .is_some_and(|card| card.aura_enchant.is_some())
    {
        return match aura_choice(state, catalog, &receipt)? {
            AuraEntryProgress::Choose(choice) => Ok(pending_effect(
                entry,
                PendingInstruction::RevealedAura { receipt, choice },
            )),
            AuraEntryProgress::NoEntry(AuraEntryFailure::RemainInOrigin) => Ok(completed(true)),
            _ => Err(invalid_state(
                "unattached library Aura had no authorized placement",
            )),
        };
    }
    let options = events::ZoneOptions {
        cause: Some(receipt.event()),
        ..events::ZoneOptions::default()
    };
    let progress = events::prepare_zone_with_options(state, catalog, vec![proposal], options)
        .map_err(|error| effect_error(entry, error))?;
    finish_revealed_entry(state, catalog, entry, receipt, None, progress)
}

pub(crate) fn validate_aura_choice(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    authored: &InstructionPath,
    receipt: &LibraryRevealReceipt,
    choice: &AuraEntryChoice,
) -> Result<(), Error> {
    let prior = entry
        .previous_effect_result
        .as_ref()
        .ok_or_else(|| invalid_state("held Aura has no committed shuffle"))?;
    let (owner, event) = checked_owner_shuffle(state, catalog, entry, authored, prior)?;
    if owner != receipt.owner()
        || events::event_at(state, receipt.event()).and_then(|row| row.cause) != Some(event)
    {
        return Err(invalid_state(
            "held Aura has a different library disclosure",
        ));
    }
    events::validate_held_public_library_reveal(state, receipt)
        .map_err(|error| effect_error(entry, error))?;
    if !matches!(aura_choice(state, catalog, receipt)?, AuraEntryProgress::Choose(ref actual) if actual == choice)
    {
        return Err(invalid_state("revealed Aura host choice changed"));
    }
    Ok(())
}

pub(crate) fn validate_aura_host(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    authored: &InstructionPath,
    receipt: &LibraryRevealReceipt,
    host: &AuraHost,
) -> Result<(), Error> {
    validate_aura_choice(state, catalog, entry, authored, receipt, &host.choice)?;
    host.approval
        .as_ref()
        .ok_or_else(|| invalid_state("held Aura has no consumed host choice"))?
        .validate_effect_objects(state, entry, authored, &[host.recipient])?;
    resume_aura_entry(
        state,
        catalog,
        enchant(catalog, receipt)?,
        &host.choice,
        host.recipient,
    )
    .map(|_| ())
}

pub(crate) fn accepted_aura_host(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    receipt: LibraryRevealReceipt,
    choice: AuraEntryChoice,
    recipient: crate::game::state::ObjectRef,
    authored: &InstructionPath,
    grant: crate::game::scheduler::NativeDecisionReceipt,
) -> Result<EffectProgress, Error> {
    resume_aura_entry(
        state,
        catalog,
        enchant(catalog, &receipt)?,
        &choice,
        recipient,
    )?;
    let proposal = ZoneProposal::for_object(
        state,
        receipt.object(),
        Zone::Battlefield,
        Some(receipt.owner()),
    )
    .map_err(|error| effect_error(entry, error))?;
    let options = events::ZoneOptions {
        cause: Some(receipt.event()),
        ..events::ZoneOptions::default()
    };
    let progress = events::prepare_zone_with_options(state, catalog, vec![proposal], options)
        .map_err(|error| effect_error(entry, error))?;
    let approval = if matches!(progress, events::ZoneProgress::Awaiting(_)) {
        Some(grant.seal_effect_objects(state, entry, authored, &[recipient])?)
    } else {
        None
    };
    finish_revealed_entry(
        state,
        catalog,
        entry,
        receipt,
        Some(AuraHost {
            choice,
            recipient,
            approval,
        }),
        progress,
    )
}

pub(crate) fn finish_revealed_entry(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    receipt: LibraryRevealReceipt,
    attachment: Option<AuraHost>,
    progress: events::ZoneProgress,
) -> Result<EffectProgress, Error> {
    match progress {
        events::ZoneProgress::Complete(draft) => {
            if let Some(host) = attachment {
                let spec = enchant(catalog, &receipt)?;
                let prepared =
                    resume_aura_entry(state, catalog, spec, &host.choice, host.recipient)?;
                events::commit_zone_change_attached(state, catalog, draft, spec, prepared)
                    .map_err(|error| effect_error(entry, error))?;
            } else {
                events::commit_zone_change(state, catalog, draft)
                    .map_err(|error| effect_error(entry, error))?;
            }
            Ok(completed(true))
        }
        events::ZoneProgress::Awaiting(continuation) => Ok(pending_effect(
            entry,
            PendingInstruction::RevealedEntry {
                receipt,
                continuation,
                attachment,
            },
        )),
    }
}

fn land_or_hand_destination(
    catalog: &Catalog,
    receipt: &LibraryRevealReceipt,
) -> Result<Zone, Error> {
    let revealed = catalog
        .card(receipt.card())
        .ok_or_else(|| invalid_state("revealed top has no actual definition"))?;
    Ok(if revealed.has_type(CardType::Land) {
        Zone::Battlefield
    } else {
        Zone::Hand
    })
}
