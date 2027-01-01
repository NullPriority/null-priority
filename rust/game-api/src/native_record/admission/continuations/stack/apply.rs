//! Strictly gated write-back, round-trip verification, and target-revalidation
//! boundary checks for the `stack` continuation cell.
//!
//! Refuses any field lacking a `rules-runtime` core owner with
//! `io::ErrorKind::Unsupported` without mutating `CheckpointDraft`.

use std::collections::BTreeMap;
use std::io;

use _np_rules_native::game::artifacts::CastMethod;
use _np_rules_native::game::scheduler::StackKind;
use _np_rules_native::game::state::Zone;
use serde_json::{Value, value::RawValue};

use crate::native_record_state::{malformed, unsupported};
use crate::{CheckpointDraft, VerifiedCheckpoint};

use super::read::{
    LedgerPresence, StackContinuationInput, StackFrameKind, ValidatedStackFrame,
    read_stack_continuation,
};

/// Live target state used by `check_target_revalidation_boundary`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) enum TargetBinding {
    Player {
        label: String,
    },
    Permanent {
        public_ref: String,
        object_id: String,
        zone_change_counter: u32,
        zone: Zone,
    },
    Spell {
        reference: String,
        stack_id: String,
    },
}

/// Outcome of revalidating a stack entry's announcement target snapshots
/// against the live game state.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) enum TargetResolutionOutcome {
    AllLegal,
    PartiallyLegal {
        legal_refs: Vec<String>,
        stale_refs: Vec<String>,
    },
    AllIllegalFizzle {
        stale_refs: Vec<String>,
    },
}

/// Map a `rules-runtime` `StackKind` directly into `StackFrameKind`.
pub(crate) fn from_stack_entry_kind(kind: StackKind) -> StackFrameKind {
    StackFrameKind::Core(kind)
}

/// Verify lossless field preservation across save / cold-reopen without
/// synthesizing defaults (`None` stays absent/null, `spell_resolution_name_ledger: None`
/// never becomes an empty v1 ledger).
pub(crate) fn verify_stack_roundtrip(
    input: &StackContinuationInput,
    reopened: &VerifiedCheckpoint,
    seats: &[String],
) -> io::Result<()> {
    let decoded = read_stack_continuation(reopened, seats)?;
    if decoded.stack_present != input.stack_present
        || decoded.entries != input.entries
        || decoded.spell_resolution_name_ledger != input.spell_resolution_name_ledger
    {
        return Err(malformed(
            "stack continuation changed across save / cold-reopen",
        ));
    }
    Ok(())
}

/// Distinguish live targets, stale/changed `zone_change_counter` or zone
/// (fizzle candidate when all targets are illegal), and role-flipped targets
/// (`malformed` / `unsupported`).
pub(crate) fn check_target_revalidation_boundary(
    frame: &ValidatedStackFrame,
    live_targets: &[TargetBinding],
) -> io::Result<TargetResolutionOutcome> {
    if frame.targets.is_empty() {
        return Ok(TargetResolutionOutcome::AllLegal);
    }
    let mut legal_refs = Vec::new();
    let mut stale_refs = Vec::new();

    for target_ref in &frame.targets {
        let Some(snapshot) = frame.target_snapshots.get(target_ref) else {
            return Err(malformed("stack target lacks announcement snapshot"));
        };
        let live = match snapshot.category.as_str() {
            "player" => live_targets.iter().find(|binding| match binding {
                TargetBinding::Player { label } => label == target_ref,
                TargetBinding::Permanent { public_ref, .. } => public_ref == target_ref,
                TargetBinding::Spell { reference, .. } => reference == target_ref,
            }),
            "permanent" => live_targets.iter().find(|binding| match binding {
                TargetBinding::Permanent {
                    public_ref,
                    object_id,
                    ..
                } => public_ref == target_ref || snapshot.object_id.as_deref() == Some(object_id.as_str()),
                TargetBinding::Player { label } => label == target_ref,
                TargetBinding::Spell { reference, .. } => reference == target_ref,
            }),
            "spell" => live_targets.iter().find(|binding| match binding {
                TargetBinding::Spell { reference, .. } => reference == target_ref,
                TargetBinding::Player { label } => label == target_ref,
                TargetBinding::Permanent { public_ref, .. } => public_ref == target_ref,
            }),
            _ => return Err(malformed("stack target snapshot has unknown category")),
        };

        let Some(live) = live else {
            stale_refs.push(target_ref.clone());
            continue;
        };

        match (snapshot.category.as_str(), live) {
            ("player", TargetBinding::Player { .. }) => {
                legal_refs.push(target_ref.clone());
            }
            (
                "permanent",
                TargetBinding::Permanent {
                    public_ref,
                    object_id,
                    zone_change_counter,
                    zone,
                },
            ) => {
                if snapshot.object_id.as_deref() == Some(object_id.as_str())
                    && snapshot.zone_change_counter == Some(*zone_change_counter)
                    && snapshot.zone == Some(*zone)
                    && public_ref == target_ref
                {
                    legal_refs.push(target_ref.clone());
                } else {
                    stale_refs.push(target_ref.clone());
                }
            }
            ("spell", TargetBinding::Spell { reference, stack_id }) => {
                if reference == target_ref
                    && snapshot.stack_id.as_deref() == Some(stack_id.as_str())
                {
                    legal_refs.push(target_ref.clone());
                } else {
                    stale_refs.push(target_ref.clone());
                }
            }
            _ => {
                return Err(malformed("stack target role flipped between announcement and revalidation"));
            }
        }
    }

    if stale_refs.is_empty() {
        Ok(TargetResolutionOutcome::AllLegal)
    } else if legal_refs.is_empty() {
        Ok(TargetResolutionOutcome::AllIllegalFizzle { stale_refs })
    } else {
        Ok(TargetResolutionOutcome::PartiallyLegal {
            legal_refs,
            stale_refs,
        })
    }
}

/// Validate that divided/allocated damage entries on a stack item sum exactly
/// to `expected_total` and cover every declared target in `frame.targets`.
pub(crate) fn validate_damage_allocations_sum(
    frame: &ValidatedStackFrame,
    expected_total: u32,
) -> io::Result<()> {
    if frame.damage_allocations.is_empty() {
        return Err(malformed("stack[].context.damage_allocations is empty"));
    }
    if frame.damage_allocations.len() != frame.targets.len() {
        return Err(malformed(
            "stack[].context.damage_allocations contains undeclared target",
        ));
    }
    let mut sum = 0u64;
    for target_ref in &frame.targets {
        let Some(&amount) = frame.damage_allocations.get(target_ref) else {
            return Err(malformed(
                "stack[].context.damage_allocations missing declared target",
            ));
        };
        if amount == 0 {
            return Err(malformed(
                "stack[].context.damage_allocations must be strictly positive",
            ));
        }
        sum = sum
            .checked_add(u64::from(amount))
            .ok_or_else(|| malformed("stack[].context.damage_allocations overflow"))?;
    }
    if sum != u64::from(expected_total) {
        return Err(malformed(
            "stack[].context.damage_allocations sum disagrees with total",
        ));
    }
    Ok(())
}

/// Revalidate grouped targets (`context.target_groups`) against live state,
/// returning per-group outcomes and surfacing role flips immediately.
pub(crate) fn check_grouped_target_revalidation(
    frame: &ValidatedStackFrame,
    live_targets: &[TargetBinding],
) -> io::Result<BTreeMap<String, TargetResolutionOutcome>> {
    let mut results = BTreeMap::new();
    for (group_id, group_refs) in &frame.target_groups {
        let mut group_frame = frame.clone();
        group_frame.targets = group_refs.clone();
        let outcome = check_target_revalidation_boundary(&group_frame, live_targets)?;
        results.insert(group_id.clone(), outcome);
    }
    Ok(results)
}

/// Return a deterministic list of stack continuation features currently gated
/// pending full `StackEntry` / `CostDeclaration` runtime restoration wiring.
pub(crate) fn classify_unsupported_stack_features(
    input: &StackContinuationInput,
    seats: &[String],
) -> Vec<&'static str> {
    let mut reasons = Vec::new();
    if let LedgerPresence::Present(ledger) = &input.spell_resolution_name_ledger
        && ledger.pending_count > 0
    {
        reasons.push("spell_resolution_name_ledger.pending");
    }
    for frame in &input.entries {
        if frame.kind == StackFrameKind::SpellCopy {
            reasons.push("spell_copy");
        }
        if frame.modes.len() > 1 {
            reasons.push("multi_mode");
        }
        if frame.y_value.is_some() {
            reasons.push("y_value");
        }
        if frame.chosen_face.is_some() {
            reasons.push("chosen_face");
        }
        if frame
            .default_destination
            .as_deref()
            .is_some_and(|dest| dest != "graveyard")
        {
            reasons.push("non_graveyard_destination");
        }
        if !frame.referred_object_ids.is_empty() {
            reasons.push("referred_object_ids");
        }
        if !frame.notes.is_empty() {
            reasons.push("non_empty_notes");
        }
        if frame.visibility != seats {
            reasons.push("restricted_visibility");
        }
        if frame.multikicker_count > 0 {
            reasons.push("multikicker");
        } else if frame.kicked {
            reasons.push("kicked");
        }
        if frame.convoke || frame.delve || frame.improvise || frame.granted_improvise {
            reasons.push("payment_keyword");
        }
        if !frame.escape_exiled_ids.is_empty() {
            reasons.push("escape_exiled_ids");
        }
        if !frame.damage_allocations.is_empty() {
            reasons.push("damage_allocations");
        }
        if let Some(method) = frame.cast_method
            && method != CastMethod::Printed
        {
            reasons.push(match method {
                CastMethod::Overload => "overload",
                CastMethod::Cleave => "cleave",
                CastMethod::Awaken => "awaken",
                CastMethod::Flashback => "flashback",
                CastMethod::GrantedFlashback => "granted_flashback",
                CastMethod::Escape => "escape",
                CastMethod::Evoke => "evoke",
                CastMethod::Bestow => "bestow",
                CastMethod::Madness => "madness",
                CastMethod::Spectacle => "spectacle",
                CastMethod::Foretell => "foretell",
                CastMethod::Plot => "plot",
                CastMethod::Disguise => "disguise",
                CastMethod::Warp => "warp",
                CastMethod::AlternativeFixedMana => "alternative_fixed_mana",
                CastMethod::WebSlinging => "web_slinging",
                CastMethod::GraveyardDiscard => "graveyard_discard",
                CastMethod::GraveyardPaid => "graveyard_paid",
                CastMethod::JumpStart => "jump_start",
                CastMethod::Aftermath => "aftermath",
                CastMethod::Harmonize => "harmonize",
                CastMethod::Offering => "offering",
                CastMethod::Sneak => "sneak",
                CastMethod::WithoutManaCost => "without_mana_cost",
                CastMethod::LibraryTopLife => "library_top_life",
                CastMethod::Printed => unreachable!(),
            });
        }
    }
    reasons
}

/// Gate every field lacking a Codex `rules-runtime` core owner with
/// `io::ErrorKind::Unsupported` before any draft mutation occurs.
pub(crate) fn validate_apply_gates(
    input: &StackContinuationInput,
    seats: &[String],
) -> io::Result<()> {
    if let LedgerPresence::Present(ledger) = &input.spell_resolution_name_ledger
        && ledger.pending_count > 0
    {
        return Err(unsupported(
            "spell_resolution_name_ledger.pending requires Codex core owner",
        ));
    }

    for frame in &input.entries {
        if frame.kind == StackFrameKind::SpellCopy {
            return Err(unsupported("StackKind::SpellCopy is not yet in rules-runtime"));
        }
        if frame.modes.len() > 1 {
            return Err(unsupported(
                "multi-mode StackItem.modes is not yet in rules-runtime CostDeclaration",
            ));
        }
        if frame.y_value.is_some() {
            return Err(unsupported(
                "StackItem.y_value (announced_y) is not yet in rules-runtime CostDeclaration",
            ));
        }
        if frame.chosen_face.is_some() {
            return Err(unsupported(
                "StackItem.chosen_face is not yet in rules-runtime StackEntry",
            ));
        }
        if let Some(dest) = &frame.default_destination
            && dest != "graveyard"
        {
            return Err(unsupported(
                "non-graveyard StackItem.default_destination is not yet in rules-runtime",
            ));
        }
        if !frame.referred_object_ids.is_empty() {
            return Err(unsupported(
                "StackItem.referred_object_ids is not yet in rules-runtime StackEntry",
            ));
        }
        if !frame.notes.is_empty() {
            return Err(unsupported(
                "non-empty StackItem.notes is not yet in rules-runtime StackEntry",
            ));
        }
        if frame.visibility != seats {
            return Err(unsupported(
                "restricted StackItem.visibility is not yet in rules-runtime StackEntry",
            ));
        }
        if frame.convoke || frame.delve || frame.improvise || frame.granted_improvise {
            return Err(unsupported(
                "convoke/delve/improvise payment continuation is not yet supported on StackEntry",
            ));
        }
        if !frame.damage_allocations.is_empty() {
            return Err(unsupported(
                "allocated target damage continuation is not yet supported on StackEntry",
            ));
        }
        if !frame.escape_exiled_ids.is_empty() {
            return Err(unsupported(
                "escape exiled-card cost continuation is not yet supported on StackEntry",
            ));
        }
        if frame.multikicker_count > 0
            || frame.kicked
            || frame
                .cost_option
                .as_deref()
                .is_some_and(|opt| opt != "normal" && opt != "printed")
            || frame
                .cast_method
                .is_some_and(|method| method != CastMethod::Printed)
        {
            return Err(unsupported(
                "ward/optional/alternate cast payment continuation is not yet supported on StackEntry",
            ));
        }
    }

    Ok(())
}

/// Strictly gated write-back onto `CheckpointDraft`.
/// Runs all gates before mutating `draft`, guaranteeing rollback-on-error
/// (draft `state_hash` remains byte-identical if any error is returned).
pub(crate) fn apply_stack_continuation(
    draft: &mut CheckpointDraft<'_>,
    input: &StackContinuationInput,
    seats: &[String],
) -> io::Result<()> {
    validate_apply_gates(input, seats)?;

    let prev_stack = draft.state_member("stack").map(ToOwned::to_owned);
    let prev_ledger = draft
        .state_member("spell_resolution_name_ledger")
        .map(ToOwned::to_owned);

    let write_result = (|| -> io::Result<()> {
        if input.stack_present {
            let raw = input
                .stack_raw_json
                .as_deref()
                .ok_or_else(|| malformed("stack raw JSON missing for present stack"))?;
            let raw_value = RawValue::from_string(raw.to_owned())
                .map_err(|_| malformed("stack raw JSON is invalid"))?;
            draft.set("stack", &raw_value)?;
        } else {
            draft.remove("stack")?;
        }

        match &input.spell_resolution_name_ledger {
            LedgerPresence::Absent => draft.remove("spell_resolution_name_ledger")?,
            LedgerPresence::Null => draft.set("spell_resolution_name_ledger", &Value::Null)?,
            LedgerPresence::Present(ledger) => {
                let raw_value = RawValue::from_string(ledger.raw_json.clone())
                    .map_err(|_| malformed("spell_resolution_name_ledger raw JSON invalid"))?;
                draft.set("spell_resolution_name_ledger", &raw_value)?;
            }
        }
        Ok(())
    })();

    if let Err(err) = write_result {
        match prev_stack {
            Some(prev) => {
                let _ = draft.set("stack", &prev);
            }
            None => {
                let _ = draft.remove("stack");
            }
        }
        match prev_ledger {
            Some(prev) => {
                let _ = draft.set("spell_resolution_name_ledger", &prev);
            }
            None => {
                let _ = draft.remove("spell_resolution_name_ledger");
            }
        }
        return Err(err);
    }

    Ok(())
}
