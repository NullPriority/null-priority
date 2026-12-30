//! Locate one authored instruction in a verified printed-order mode selection.

use std::collections::BTreeSet;

use super::invalid_state;
use crate::game::artifacts::Operation;
use crate::game::artifacts::cost::ModeId;
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::wire::Error;

/// This is a borrowed checked action declaration. Effects does not decide
/// which modes were chosen, reorder the result, or reissue a choice.
pub(crate) struct AdmittedModeBody<'a> {
    pub(crate) mode: Option<ModeId>,
    pub(crate) instructions: &'a [Operation],
}

pub(crate) struct AdmittedInstruction<'a> {
    pub(crate) mode: Option<ModeId>,
    pub(crate) path: InstructionPath,
    pub(crate) operation: &'a Operation,
    pub(crate) body: &'a [Operation],
}

pub(crate) fn validate_unique_modes(bodies: &[AdmittedModeBody<'_>]) -> Result<(), Error> {
    let mut seen = BTreeSet::new();
    for body in bodies {
        let Some(mode) = body.mode else {
            if bodies.len() > 1 {
                return Err(invalid_state(
                    "multiple admitted bodies must each carry a distinct mode id",
                ));
            }
            continue;
        };
        if !seen.insert(mode) {
            return Err(invalid_state(
                "admitted bodies contain a duplicate mode id",
            ));
        }
    }
    Ok(())
}

/// Select the exact chosen mode bodies in printed order, failing closed on
/// wrong cardinality, duplicate modes, unknown/out-of-range modes, or
/// out-of-order declarations.
#[allow(dead_code)]
pub(crate) fn select_bodies<'a>(
    all: &[AdmittedModeBody<'a>],
    chosen: &[ModeId],
    expected_count: usize,
) -> Result<Vec<AdmittedModeBody<'a>>, Error> {
    validate_unique_modes(all)?;
    if all.is_empty() {
        return if expected_count == 0 && chosen.is_empty() {
            Ok(Vec::new())
        } else {
            Err(invalid_state(
                "non-modal body cannot satisfy a modal selection",
            ))
        };
    }
    if expected_count == 0 || expected_count > all.len() || chosen.len() != expected_count {
        return Err(invalid_state(
            "chosen mode count does not match the required cardinality",
        ));
    }
    let mut seen = BTreeSet::new();
    for mode in chosen {
        if !seen.insert(*mode) {
            return Err(invalid_state("chosen modes contain a duplicate mode id"));
        }
        if !all.iter().any(|body| body.mode == Some(*mode)) {
            return Err(invalid_state(
                "chosen mode id is outside the available authored modes",
            ));
        }
    }
    let selected: Vec<AdmittedModeBody<'a>> = all
        .iter()
        .filter(|body| body.mode.is_some_and(|mode| seen.contains(&mode)))
        .map(|body| AdmittedModeBody {
            mode: body.mode,
            instructions: body.instructions,
        })
        .collect();
    if !selected
        .iter()
        .filter_map(|body| body.mode)
        .eq(chosen.iter().copied())
    {
        return Err(invalid_state(
            "chosen modes do not preserve distinct printed order",
        ));
    }
    Ok(selected)
}

#[allow(dead_code)]
pub(crate) fn total_instructions(bodies: &[AdmittedModeBody<'_>]) -> Result<usize, Error> {
    bodies.iter().try_fold(0usize, |total, body| {
        total.checked_add(body.instructions.len()).ok_or_else(|| {
            invalid_state("selected mode instruction count overflow")
        })
    })
}

/// Collect matching instructions strictly from the already-selected mode
/// bodies in exact printed order, preserving each mode's local root index.
#[allow(dead_code)]
pub(crate) fn matching_instructions<'body>(
    bodies: &[AdmittedModeBody<'body>],
    mut predicate: impl FnMut(&Operation) -> bool,
) -> Result<Vec<AdmittedInstruction<'body>>, Error> {
    validate_unique_modes(bodies)?;
    let mut matched = Vec::new();
    for body in bodies {
        for (local, operation) in body.instructions.iter().enumerate() {
            if !predicate(operation) {
                continue;
            }
            let path = InstructionPath::flat(local)
                .ok_or_else(|| invalid_state("selected mode instruction is out of bounds"))?;
            matched.push(AdmittedInstruction {
                mode: body.mode,
                path,
                operation,
                body: body.instructions,
            });
        }
    }
    Ok(matched)
}

pub(crate) fn at<'body>(
    bodies: &[AdmittedModeBody<'body>],
    stack_instruction: usize,
) -> Result<Option<AdmittedInstruction<'body>>, Error> {
    let mut root = stack_instruction;
    for body in bodies {
        if let Some(operation) = body.instructions.get(root) {
            let path = InstructionPath::flat(root)
                .ok_or_else(|| invalid_state("selected mode instruction is out of bounds"))?;
            return Ok(Some(AdmittedInstruction {
                mode: body.mode,
                path,
                operation,
                body: body.instructions,
            }));
        }
        root = root.checked_sub(body.instructions.len()).ok_or_else(|| {
            invalid_state("resolving cursor underflow while walking selected mode bodies")
        })?;
    }
    if root == 0 {
        Ok(None)
    } else {
        Err(invalid_state(
            "resolving cursor lies beyond the selected authored bodies",
        ))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn adjacent_selected_modes_keep_their_own_local_root_and_exact_order() {
        let first = [Operation::Draw { amount: 1 }];
        let later = [
            Operation::GainLife { amount: 2 },
            Operation::Draw { amount: 3 },
        ];
        let bodies = [
            AdmittedModeBody {
                mode: Some(ModeId(0)),
                instructions: &first,
            },
            AdmittedModeBody {
                mode: Some(ModeId(3)),
                instructions: &later,
            },
        ];
        let selected = at(&bodies, 1).unwrap().unwrap();
        assert_eq!(selected.mode, Some(ModeId(3)));
        assert_eq!(selected.path.root(), 0);
        assert_eq!(selected.operation, &Operation::GainLife { amount: 2 });
        assert!(at(&bodies, 3).unwrap().is_none());
        assert!(at(&bodies, 4).is_err());
    }

    #[test]
    fn select_bodies_enforces_exact_cardinality_uniqueness_range_and_order() {
        let m0 = [Operation::Draw { amount: 1 }];
        let m1 = [Operation::GainLife { amount: 2 }];
        let m2 = [Operation::Draw { amount: 3 }];
        let m3 = [Operation::GainLife { amount: 4 }];
        let all = [
            AdmittedModeBody {
                mode: Some(ModeId(0)),
                instructions: &m0,
            },
            AdmittedModeBody {
                mode: Some(ModeId(1)),
                instructions: &m1,
            },
            AdmittedModeBody {
                mode: Some(ModeId(2)),
                instructions: &m2,
            },
            AdmittedModeBody {
                mode: Some(ModeId(3)),
                instructions: &m3,
            },
        ];
        let picked = select_bodies(&all, &[ModeId(1), ModeId(3)], 2).unwrap();
        assert_eq!(total_instructions(&picked).unwrap(), 2);
        assert_eq!(picked[0].mode, Some(ModeId(1)));
        assert_eq!(picked[1].mode, Some(ModeId(3)));

        assert!(select_bodies(&all, &[ModeId(1)], 2).is_err());
        assert!(select_bodies(&all, &[ModeId(0), ModeId(1), ModeId(2)], 2).is_err());
        assert!(select_bodies(&all, &[ModeId(1), ModeId(1)], 2).is_err());
        assert!(select_bodies(&all, &[ModeId(1), ModeId(4)], 2).is_err());
        assert!(select_bodies(&all, &[ModeId(3), ModeId(1)], 2).is_err());
        assert!(select_bodies(&all, &[], 0).is_err());
        assert!(select_bodies(&all, &[ModeId(0)], 5).is_err());

        let dup = [
            AdmittedModeBody {
                mode: Some(ModeId(0)),
                instructions: &m0,
            },
            AdmittedModeBody {
                mode: Some(ModeId(0)),
                instructions: &m1,
            },
        ];
        assert!(select_bodies(&dup, &[ModeId(0)], 1).is_err());

        let draws = matching_instructions(&picked, |op| matches!(op, Operation::Draw { .. })).unwrap();
        assert!(draws.is_empty());
        let gains =
            matching_instructions(&picked, |op| matches!(op, Operation::GainLife { .. })).unwrap();
        assert_eq!(gains.len(), 2);
        assert_eq!(gains[0].mode, Some(ModeId(1)));
        assert_eq!(gains[0].path.root(), 0);
        assert_eq!(gains[1].mode, Some(ModeId(3)));
        assert_eq!(gains[1].path.root(), 0);
    }
}
