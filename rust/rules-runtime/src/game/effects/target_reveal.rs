//! Bind the ordinary zone arrival to its one later library disclosure.

use super::{
    EffectProgress, PendingInstruction, bindings, completed, effect_error, invalid_state, path,
    pending_effect,
};
use crate::game::artifacts::library::LibraryInstruction;
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::{CardType, Catalog, Operation, RecipientRef};
use crate::game::attachments::{
    AuraEntry, AuraEntryChoice, AuraEntryFailure, AuraEntryProgress, prepare_aura_entry,
    resume_aura_entry,
};
use crate::game::events::{self, EventId, LibraryRevealReceipt, ZoneArrival, ZoneProposal};
use crate::game::scheduler::StackEntry;
use crate::game::state::{ObjectRef, SeatId, StackId, State, Zone};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, Target};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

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
    let permanent = definition
        .card_types
        .iter()
        .copied()
        .any(super::zone_results::is_permanent_card_type);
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

pub(super) fn begin_controller_reveal(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    instruction: &LibraryInstruction,
) -> Result<Option<RevealedTop>, Error> {
    let owner = entry.object.controller;
    let Some(receipt) =
        events::reveal_public_library_top_caused(state, owner, super::cause(entry))
            .map_err(|error| effect_error(entry, error))?
    else {
        return Ok(None);
    };
    let destination = controller_reveal_destination(catalog, &receipt, instruction)?;
    let proposal = ZoneProposal::for_object(
        state,
        receipt.object(),
        destination,
        (destination == Zone::Battlefield).then_some(owner),
    )
    .map_err(|error| effect_error(entry, error))?;
    Ok(Some(RevealedTop {
        receipt,
        proposal: Some(proposal),
    }))
}

pub(super) fn reveal_creature_otherwise_may_bottom(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath,
) -> Result<EffectProgress, Error> {
    let owner = entry.object.controller;
    let Some(receipt) = events::reveal_public_library_top_caused(state, owner, super::cause(entry))
        .map_err(|error| effect_error(entry, error))?
    else {
        return Ok(completed(false));
    };
    let instruction = LibraryInstruction::RevealCreatureOtherwiseMayBottom;
    if controller_reveal_destination(catalog, &receipt, &instruction)? == Zone::Library {
        return super::library::offer_keep_or_bottom(state, entry, path, receipt.object());
    }
    let proposal = ZoneProposal::for_object(state, receipt.object(), Zone::Battlefield, Some(owner))
        .map_err(|error| effect_error(entry, error))?;
    prepare_revealed_entry(state, catalog, entry, RevealedTop { receipt, proposal: Some(proposal) })
}

pub(super) fn begin_defending_reveal(
    state: &mut State, catalog: &Catalog, entry: &StackEntry,
) -> Result<Option<RevealedTop>, Error> {
    let Some(defender) = bindings::declared_attack_defending_player(state, entry)? else {
        return Ok(None);
    };
    let Some(receipt) = events::reveal_public_library_top_caused(state, defender, super::cause(entry))
        .map_err(|error| effect_error(entry, error))? else {
        return Ok(None);
    };
    let proposal = if defending_revealed_land(catalog, &receipt)? {
        Some(ZoneProposal::for_object(state, receipt.object(), Zone::Hand, None)
            .map_err(|error| effect_error(entry, error))?)
    } else {
        None
    };
    Ok(Some(RevealedTop { receipt, proposal }))
}

fn defending_revealed_land(catalog: &Catalog, receipt: &LibraryRevealReceipt) -> Result<bool, Error> {
    catalog.card(receipt.card()).map(|definition| definition.has_type(CardType::Land))
        .ok_or_else(|| invalid_state("defender reveal lost its inspected card"))
}

fn validate_reveal_receipt(
    state: &State,
    entry: &StackEntry,
    receipt: &LibraryRevealReceipt,
    owner: SeatId,
    cause: Option<EventId>,
    shuffle_caused: bool,
) -> Result<(), Error> {
    if receipt.owner() != owner
        || events::event_at(state, receipt.event()).and_then(|row| row.cause) != cause
    {
        return Err(invalid_state(
            "held reveal belongs to a different owner or event",
        ));
    }
    if shuffle_caused {
        events::validate_held_public_library_reveal(state, receipt)
            .map_err(|error| effect_error(entry, error))
    } else {
        events::validate_held_public_library_reveal_caused(state, receipt, cause)
            .map_err(|error| effect_error(entry, error))
    }
}

fn prepare_reveal_zone_entry(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    receipt: &LibraryRevealReceipt,
    proposal: ZoneProposal,
    tapped: bool,
) -> Result<events::ZoneProgress, Error> {
    let options = events::ZoneOptions {
        cause: Some(receipt.event()),
        enters_tapped: if tapped { vec![receipt.object()] } else { Vec::new() },
        ..events::ZoneOptions::default()
    };
    events::prepare_zone_with_options(state, catalog, vec![proposal], options)
        .map_err(|error| effect_error(entry, error))
}

pub(crate) fn validate_revealed_entry(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    authored: &InstructionPath,
    receipt: &LibraryRevealReceipt,
    continuation: &events::ZoneContinuation,
) -> Result<(), Error> {
    let (owner, cause, destination, shuffle_caused) = match path::operation_at(catalog, entry, authored)? {
        Operation::Library { instruction: LibraryInstruction::RevealDefendingTopLandToHand } => {
            let seat = bindings::declared_attack_defending_player(state, entry)?
                .ok_or_else(|| invalid_state("defending reveal lost its original defending player"))?;
            if !defending_revealed_land(catalog, receipt)? {
                return Err(invalid_state("defending reveal cannot move a nonland card"));
            }
            (seat, super::cause(entry), Zone::Hand, false)
        }

        Operation::Library {
            instruction: instruction @ (LibraryInstruction::RevealLandOrHand
                | LibraryInstruction::RevealCreatureOrGraveyard
                | LibraryInstruction::RevealCreatureOtherwiseMayBottom
                | LibraryInstruction::RevealLandTappedOtherwiseDraw
                | LibraryInstruction::RevealTopToHandLoseManaValue
                | LibraryInstruction::RevealTopToHandLife { .. }),
        } => (
            entry.object.controller,
            super::cause(entry),
            controller_reveal_destination(catalog, receipt, instruction)?,
            false,
        ),
        _ => {
            let prior = entry
                .previous_effect_result
                .as_ref()
                .ok_or_else(|| invalid_state("held reveal lost its committed shuffle"))?;
            let (owner, shuffle) = checked_owner_shuffle(state, catalog, entry, authored, prior)?;
            (owner, Some(shuffle), Zone::Battlefield, true)
        }
    };
    validate_reveal_receipt(state, entry, receipt, owner, cause, shuffle_caused)?;
    let expected = ZoneProposal::for_object(
        state,
        receipt.object(),
        destination,
        (destination == Zone::Battlefield).then_some(owner),
    )
    .map_err(|error| effect_error(entry, error))?;
    let tapped = if matches!(path::operation_at(catalog, entry, authored)?,
        Operation::Library { instruction: LibraryInstruction::RevealLandTappedOtherwiseDraw })
    { vec![receipt.object()] } else { Vec::new() };
    if continuation.proposals() != [expected]
        || continuation.options().enters_tapped != tapped
        || continuation.options().cause != Some(receipt.event())
    {
        return Err(invalid_state(
            "held reveal changed the proposed permanent entry",
        ));
    }
    Ok(())
}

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

pub(super) fn reveal_land_tapped_or_draw(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<EffectProgress, Error> {
    let owner = entry.object.controller;
    let receipt = events::reveal_public_library_top_caused(state, owner, super::cause(entry))
        .map_err(|error| effect_error(entry, error))?;
    if let Some(receipt) = receipt {
        let definition = catalog.card(receipt.card())
            .ok_or_else(|| invalid_state("revealed card lacks its pinned definition"))?;
        if definition.has_type(CardType::Land) {
            let proposal = ZoneProposal::for_object(state, receipt.object(), Zone::Battlefield, Some(owner))
                .map_err(|error| effect_error(entry, error))?;
            let progress = prepare_reveal_zone_entry(state, catalog, entry, &receipt, proposal, true)?;
            return finish_revealed_entry(state, catalog, entry, receipt, None, progress);
        }
    }
    super::draws::start(state, catalog, entry, owner, 1)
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
    let progress = prepare_reveal_zone_entry(state, catalog, entry, &receipt, proposal, false)?;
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
    let (owner, cause, shuffle_caused) = match path::operation_at(catalog, entry, authored)? {
        Operation::Library {
            instruction: instruction @ (LibraryInstruction::RevealLandOrHand
                | LibraryInstruction::RevealCreatureOrGraveyard
                | LibraryInstruction::RevealCreatureOtherwiseMayBottom),
        } => {
            if controller_reveal_destination(catalog, receipt, instruction)? != Zone::Battlefield {
                return Err(invalid_state("held Aura does not qualify for entry"));
            }
            (entry.object.controller, super::cause(entry), false)
        }
        _ => {
            let prior = entry
                .previous_effect_result
                .as_ref()
                .ok_or_else(|| invalid_state("held Aura has no committed shuffle"))?;
            let (owner, event) = checked_owner_shuffle(state, catalog, entry, authored, prior)?;
            (owner, Some(event), true)
        }
    };
    validate_reveal_receipt(state, entry, receipt, owner, cause, shuffle_caused)?;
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
    let progress = prepare_reveal_zone_entry(state, catalog, entry, &receipt, proposal, false)?;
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
            let reveal_life = match super::next_operation(catalog, entry)? {
                Some(Operation::Library { instruction: instruction @ (LibraryInstruction::RevealTopToHandLoseManaValue
                    | LibraryInstruction::RevealTopToHandLife { .. }) }) => Some(instruction),
                _ => None,
            };
            let reveal_life = if let Some(instruction) = reveal_life {
                let facts = crate::game::layers::current_characteristics(state, catalog, receipt.object())?
                    .ok_or_else(|| invalid_state("life loss lost the revealed library object"))?;
                if facts.zone != Zone::Library || state.object(receipt.object())?.owner != receipt.owner() {
                    return Err(invalid_state("life loss changed the revealed card or owner"));
                }
                Some((instruction, facts.mana_value.unwrap_or(0)))
            } else {
                None
            };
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
            if let Some((instruction, amount)) = reveal_life {
                finish_revealed_life(state, catalog, entry, &receipt, instruction, amount)?;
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

fn finish_revealed_life(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, receipt: &LibraryRevealReceipt,
    instruction: &LibraryInstruction, amount: u32,
) -> Result<(), Error> {
    use crate::game::artifacts::library::RevealedTopLife;
    if amount == 0 { return Ok(()); }
    let owner = receipt.owner();
    let source = bindings::source_facts(state, catalog, entry)?;
    let cause = Some(receipt.event());
    if matches!(instruction, LibraryInstruction::RevealTopToHandLoseManaValue) {
        events::lose_life(state, catalog, owner, amount, source, cause)
            .map_err(|error| effect_error(entry, error))?;
        return Ok(());
    }
    let LibraryInstruction::RevealTopToHandLife { result } = instruction else {
        return Err(invalid_state("revealed card lost its typed life result"));
    };
    if *result == RevealedTopLife::SaddledOpponentsOtherwiseControllerLoses {
        let object = entry.object.source.ok_or_else(|| invalid_state("saddled reveal lacks its source"))?;
        let at_attack = events::occurrences::saddled_at_source_attack(state, &entry.trigger_context, object)
            .map_err(|error| effect_error(entry, error))?;
        let saddled = if state.object(object).is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out) {
            state.is_saddled(object)
        } else {
            at_attack
        };
        let losses = if saddled {
            crate::game::scheduler::apnap_order(state).into_iter()
                .filter(|seat| *seat != owner).map(|seat| (seat, amount)).collect()
        } else {
            vec![(owner, amount)]
        };
        events::apply_life_batch(state, catalog, events::LifeBatch {
            losses, gain: events::LifeGainPlan::None, source, cause,
        }).map_err(|error| effect_error(entry, error))?;
        return Ok(());
    }
    let losses = if *result == RevealedTopLife::ControllerGain {
        Vec::new()
    } else {
        crate::game::scheduler::apnap_order(state).into_iter()
            .filter(|seat| *seat != owner).map(|seat| (seat, amount)).collect()
    };
    let gain = if *result == RevealedTopLife::OpponentsLose {
        events::LifeGainPlan::None
    } else {
        events::LifeGainPlan::Fixed { seat: owner, amount }
    };
    events::apply_life_batch(state, catalog, events::LifeBatch { losses, gain, source, cause })
        .map_err(|error| effect_error(entry, error))?;
    Ok(())
}

fn controller_reveal_destination(
    catalog: &Catalog,
    receipt: &LibraryRevealReceipt,
    instruction: &LibraryInstruction,
) -> Result<Zone, Error> {
    let revealed = catalog
        .card(receipt.card())
        .ok_or_else(|| invalid_state("revealed top has no actual definition"))?;
    if matches!(instruction, LibraryInstruction::RevealLandTappedOtherwiseDraw) {
        return if revealed.has_type(CardType::Land) { Ok(Zone::Battlefield) }
            else { Err(invalid_state("nonland reveal cannot create a tapped entry continuation")) };
    }
    let (required, fallback) = match instruction {
        LibraryInstruction::RevealTopToHandLoseManaValue | LibraryInstruction::RevealTopToHandLife { .. } => return Ok(Zone::Hand),
        LibraryInstruction::RevealLandOrHand => (CardType::Land, Zone::Hand),
        LibraryInstruction::RevealCreatureOrGraveyard => (CardType::Creature, Zone::Graveyard),
        LibraryInstruction::RevealCreatureOtherwiseMayBottom => (CardType::Creature, Zone::Library),
        _ => return Err(invalid_state("unrecognized controller reveal instruction")),
    };
    Ok(if revealed.has_type(required) {
        Zone::Battlefield
    } else {
        fallback
    })
}

/// Grant explicit `revealed_to` visibility on a hidden or face-down object
/// incarnation to the exact live `viewers` without modifying `known_to` or
/// leaking to non-listed seats. Returns the sorted seats newly revealed to.
/// Fails closed for stale, outside, or already-public face-up objects and for
/// unknown or departed viewer seats.
#[allow(dead_code)]
pub(crate) fn reveal_object_to(
    state: &mut State,
    object: ObjectRef,
    viewers: &[SeatId],
) -> Result<Vec<SeatId>, Error> {
    let card = state.object(object)?;
    let is_hidden_or_face_down = matches!(card.zone, Zone::Library | Zone::Hand) || card.face_down;
    if card.zone == Zone::Outside || !is_hidden_or_face_down {
        return Err(invalid_state(
            "explicit reveal tracking requires a hidden or face-down object",
        ));
    }
    let mut validated = BTreeSet::new();
    for &seat in viewers {
        let player = state.player(seat)?;
        if !player.in_game {
            return Err(invalid_state("reveal viewer is not in the game"));
        }
        validated.insert(seat);
    }
    if validated.is_empty() {
        return Ok(Vec::new());
    }
    let card_mut = state.object_mut(object)?;
    let mut added = Vec::new();
    for seat in validated {
        if card_mut.revealed_to.insert(seat) {
            added.push(seat);
        }
    }
    Ok(added)
}

/// Reveal a hidden or face-down object incarnation to every currently live seat
/// in deterministic order. Does not grant visibility to departed seats.
#[allow(dead_code)]
pub(crate) fn reveal_object_to_all_live(
    state: &mut State,
    object: ObjectRef,
) -> Result<Vec<SeatId>, Error> {
    let viewers: Vec<SeatId> = state.live_seats().collect();
    reveal_object_to(state, object, &viewers)
}

/// Privacy-safe query for whether `object` is explicitly revealed to `viewer`.
/// Returns `false` for stale, outside, unknown, or departed viewers.
#[allow(dead_code)]
pub(crate) fn is_revealed_to(state: &State, object: ObjectRef, viewer: SeatId) -> bool {
    if !state.player(viewer).is_ok_and(|player| player.in_game) {
        return false;
    }
    state
        .object(object)
        .is_ok_and(|card| card.zone != Zone::Outside && card.revealed_to.contains(&viewer))
}

/// Return the sorted set of seats currently granted `revealed_to` on `object`.
#[allow(dead_code)]
pub(crate) fn revealed_viewers(state: &State, object: ObjectRef) -> Option<Vec<SeatId>> {
    let card = state.object(object).ok()?;
    if card.zone == Zone::Outside {
        return None;
    }
    Some(card.revealed_to.iter().copied().collect())
}

/// Clear all explicit `revealed_to` grants for an exact non-outside incarnation.
#[allow(dead_code)]
pub(crate) fn clear_revealed_to(state: &mut State, object: ObjectRef) -> Result<(), Error> {
    let card = state.object(object)?;
    if card.zone == Zone::Outside {
        return Err(invalid_state("cannot clear reveals on an outside object"));
    }
    state.object_mut(object)?.revealed_to.clear();
    Ok(())
}
