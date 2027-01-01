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

/// Inclusive mode cardinality bounds (`min_modes`..=`max_modes`).
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct ModeRange {
    pub(crate) min: usize,
    pub(crate) max: usize,
}

impl ModeRange {
    pub(crate) fn exact(count: usize) -> Result<Self, Error> {
        Self::new(count, count)
    }

    pub(crate) fn new(min: usize, max: usize) -> Result<Self, Error> {
        if min == 0 || min > max {
            return Err(invalid_state(
                "modal cardinality range requires 1 <= min_modes <= max_modes",
            ));
        }
        Ok(Self { min, max })
    }

    pub(crate) fn validate_against(self, available: usize) -> Result<(), Error> {
        self.validate_against_with_repeat(available, false)
    }

    pub(crate) fn validate_against_with_repeat(
        self,
        available: usize,
        allow_repeat: bool,
    ) -> Result<(), Error> {
        if self.min == 0
            || self.min > self.max
            || available == 0
            || (!allow_repeat && self.max > available)
        {
            return Err(invalid_state(
                "modal cardinality range exceeds the available authored modes",
            ));
        }
        Ok(())
    }

    pub(crate) const fn contains(self, count: usize) -> bool {
        count >= self.min && count <= self.max
    }

    /// Inclusive optional mode cardinality bounds allowing zero chosen modes (`0..=max`).
    #[allow(dead_code)]
    pub(crate) const fn optional(max: usize) -> Self {
        Self { min: 0, max }
    }

    /// Validate an optional zero-min range against the available authored modes.
    #[allow(dead_code)]
    pub(crate) fn validate_optional_against(self, available: usize) -> Result<(), Error> {
        if self.min > self.max || self.max > available {
            return Err(invalid_state(
                "optional modal cardinality range exceeds the available authored modes",
            ));
        }
        Ok(())
    }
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

/// Select the exact chosen mode bodies in printed order within `range`,
/// failing closed on out-of-range cardinality, duplicate modes, unknown modes,
/// or out-of-order declarations.
pub(crate) fn select_bodies_in_range<'a>(
    all: &[AdmittedModeBody<'a>],
    chosen: &[ModeId],
    range: ModeRange,
) -> Result<Vec<AdmittedModeBody<'a>>, Error> {
    validate_unique_modes(all)?;
    if all.is_empty() {
        return Err(invalid_state(
            "non-modal body cannot satisfy a modal selection",
        ));
    }
    range.validate_against(all.len())?;
    if !range.contains(chosen.len()) {
        return Err(invalid_state(
            "chosen mode count is outside the required min_modes/max_modes range",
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

/// Select the exact chosen mode bodies in printed order for an optional
/// zero-min modal range, returning `Ok(Vec::new())` when `chosen` is empty
/// and `range.min == 0`. When `legal_mode_counts` is present, `chosen.len()`
/// must be a member of that discrete whitelist.
#[allow(dead_code)]
pub(crate) fn select_optional_bodies_in_range<'a>(
    all: &[AdmittedModeBody<'a>],
    chosen: &[ModeId],
    range: ModeRange,
    legal_mode_counts: Option<&[u16]>,
) -> Result<Vec<AdmittedModeBody<'a>>, Error> {
    validate_unique_modes(all)?;
    range.validate_optional_against(all.len())?;
    if let Some(allowed) = legal_mode_counts {
        let count = u16::try_from(chosen.len()).map_err(|_| {
            invalid_state("chosen mode count exceeds legal_mode_counts representation")
        })?;
        if !allowed.contains(&count) {
            return Err(invalid_state(
                "chosen mode count is not listed in legal_mode_counts",
            ));
        }
    }
    if !range.contains(chosen.len()) {
        return Err(invalid_state(
            "chosen mode count is outside the required min_modes/max_modes range",
        ));
    }
    if chosen.is_empty() {
        return Ok(Vec::new());
    }
    if all.is_empty() {
        return Err(invalid_state(
            "non-modal body cannot satisfy a modal selection",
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

/// Select chosen mode bodies for an ability specifying either an inclusive
/// `(min_modes, max_modes)` range or an exact `mode_count`.
#[allow(dead_code)]
pub(crate) fn select_bodies_for_ability<'a>(
    all: &[AdmittedModeBody<'a>],
    chosen: &[ModeId],
    min_modes: Option<u16>,
    max_modes: Option<u16>,
    exact_count: Option<u16>,
) -> Result<Vec<AdmittedModeBody<'a>>, Error> {
    let range = match (min_modes, max_modes, exact_count) {
        (Some(min), Some(max), None) => ModeRange::new(usize::from(min), usize::from(max))?,
        (Some(min), Some(max), Some(exact)) => {
            if min != exact || max != exact {
                return Err(invalid_state(
                    "conflicting min_modes/max_modes and exact mode_count bounds",
                ));
            }
            ModeRange::exact(usize::from(exact))?
        }
        (None, None, Some(exact)) => ModeRange::exact(usize::from(exact))?,
        (None, None, None) => {
            if all.is_empty() && chosen.is_empty() {
                return Ok(Vec::new());
            }
            ModeRange::exact(1)?
        }
        (Some(_), None, _) | (None, Some(_), _) => {
            return Err(invalid_state(
                "incomplete min_modes/max_modes specification",
            ));
        }
    };
    select_bodies_in_range(all, chosen, range)
}

/// Select chosen mode bodies in range, preserving chosen order and allowing
/// repeated `ModeId`s (and `max > available`) when `allow_repeat` is true.
pub(crate) fn select_bodies_in_range_with_repeat<'a>(
    all: &[AdmittedModeBody<'a>],
    chosen: &[ModeId],
    range: ModeRange,
    allow_repeat: bool,
) -> Result<Vec<AdmittedModeBody<'a>>, Error> {
    if !allow_repeat {
        return select_bodies_in_range(all, chosen, range);
    }
    validate_unique_modes(all)?;
    if all.is_empty() {
        return Err(invalid_state(
            "non-modal body cannot satisfy a modal selection",
        ));
    }
    range.validate_against_with_repeat(all.len(), true)?;
    if !range.contains(chosen.len()) {
        return Err(invalid_state(
            "chosen mode count is outside the required min_modes/max_modes range",
        ));
    }
    chosen
        .iter()
        .map(|mode| {
            all.iter()
                .find(|body| body.mode == Some(*mode))
                .map(|body| AdmittedModeBody {
                    mode: body.mode,
                    instructions: body.instructions,
                })
                .ok_or_else(|| {
                    invalid_state("chosen mode id is outside the available authored modes")
                })
        })
        .collect()
}

/// Select chosen mode bodies for an ability specifying `(min_modes, max_modes)`,
/// exact `mode_count`, and optional `allow_repeat_modes`.
pub(crate) fn select_bodies_for_ability_with_repeat<'a>(
    all: &[AdmittedModeBody<'a>],
    chosen: &[ModeId],
    min_modes: Option<u16>,
    max_modes: Option<u16>,
    exact_count: Option<u16>,
    allow_repeat: bool,
) -> Result<Vec<AdmittedModeBody<'a>>, Error> {
    let range = match (min_modes, max_modes, exact_count) {
        (Some(min), Some(max), None) => ModeRange::new(usize::from(min), usize::from(max))?,
        (Some(min), Some(max), Some(exact)) => {
            if min != exact || max != exact {
                return Err(invalid_state(
                    "conflicting min_modes/max_modes and exact mode_count bounds",
                ));
            }
            ModeRange::exact(usize::from(exact))?
        }
        (None, None, Some(exact)) => ModeRange::exact(usize::from(exact))?,
        (None, None, None) => {
            if all.is_empty() && chosen.is_empty() {
                return Ok(Vec::new());
            }
            ModeRange::exact(1)?
        }
        (Some(_), None, _) | (None, Some(_), _) => {
            return Err(invalid_state(
                "incomplete min_modes/max_modes specification",
            ));
        }
    };
    select_bodies_in_range_with_repeat(all, chosen, range, allow_repeat)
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
    if all.is_empty() {
        return if expected_count == 0 && chosen.is_empty() {
            Ok(Vec::new())
        } else {
            Err(invalid_state(
                "non-modal body cannot satisfy a modal selection",
            ))
        };
    }
    select_bodies_in_range(all, chosen, ModeRange::exact(expected_count)?)
}

#[allow(dead_code)]
pub(crate) fn total_instructions(bodies: &[AdmittedModeBody<'_>]) -> Result<usize, Error> {
    bodies.iter().try_fold(0usize, |total, body| {
        total
            .checked_add(body.instructions.len())
            .ok_or_else(|| invalid_state("selected mode instruction count overflow"))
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

/// Resolve `stack_instruction` across a printed-order multi-mode selection
/// validated against `range`.
#[allow(dead_code)]
pub(crate) fn at_in_range<'body>(
    all: &[AdmittedModeBody<'body>],
    chosen: &[ModeId],
    range: ModeRange,
    stack_instruction: usize,
) -> Result<Option<AdmittedInstruction<'body>>, Error> {
    let selected = select_bodies_in_range(all, chosen, range)?;
    at(&selected, stack_instruction)
}

pub(crate) fn at<'body>(
    bodies: &[AdmittedModeBody<'body>],
    stack_instruction: usize,
) -> Result<Option<AdmittedInstruction<'body>>, Error> {
    validate_unique_modes(bodies)?;
    at_checked_occurrence(bodies, stack_instruction)
}

/// The action declaration already checked the complete, printed-order repeated roster.
pub(super) fn at_checked_occurrence<'body>(
    bodies: &[AdmittedModeBody<'body>], stack_instruction: usize,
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
        assert!(at(&dup, 0).is_err());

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

    #[test]
    fn select_bodies_in_range_and_ability_bounds_enforce_min_max_order() {
        let m0 = [Operation::Draw { amount: 1 }];
        let m1 = [Operation::GainLife { amount: 2 }];
        let m2 = [Operation::Draw { amount: 3 }];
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
        ];
        let range = ModeRange::new(1, 2).unwrap();
        assert_eq!(select_bodies_in_range(&all, &[ModeId(2)], range).unwrap().len(), 1);
        assert_eq!(
            select_bodies_in_range(&all, &[ModeId(0), ModeId(2)], range)
                .unwrap()
                .len(),
            2
        );
        assert!(select_bodies_in_range(&all, &[], range).is_err());
        assert!(select_bodies_in_range(&all, &[ModeId(0), ModeId(1), ModeId(2)], range).is_err());
        assert!(select_bodies_in_range(&all, &[ModeId(2), ModeId(0)], range).is_err());
        assert!(ModeRange::new(0, 2).is_err());
        assert!(ModeRange::new(3, 2).is_err());
        assert!(select_bodies_in_range(&all, &[ModeId(0)], ModeRange::new(1, 4).unwrap()).is_err());

        let picked = select_bodies_for_ability(&all, &[ModeId(0), ModeId(2)], Some(1), Some(2), None)
            .unwrap();
        assert_eq!(picked.len(), 2);
        assert!(
            select_bodies_for_ability(&all, &[ModeId(0)], Some(1), Some(2), Some(2)).is_err()
        );
        assert!(select_bodies_for_ability(&all, &[ModeId(0)], Some(1), None, None).is_err());
        assert!(select_bodies_for_ability(&all, &[ModeId(0)], None, Some(2), None).is_err());

        let second = at_in_range(&all, &[ModeId(0), ModeId(2)], range, 1)
            .unwrap()
            .unwrap();
        assert_eq!(second.mode, Some(ModeId(2)));
        assert_eq!(second.operation, &Operation::Draw { amount: 3 });
    }

    #[test]
    fn select_optional_bodies_in_range_allows_zero_and_enforces_legal_mode_counts() {
        let m0 = [Operation::Draw { amount: 1 }];
        let m1 = [Operation::GainLife { amount: 2 }];
        let m2 = [Operation::Draw { amount: 3 }];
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
        ];

        let optional = ModeRange::optional(2);
        assert!(select_optional_bodies_in_range(&all, &[], optional, None)
            .unwrap()
            .is_empty());
        assert_eq!(
            select_optional_bodies_in_range(&all, &[ModeId(1)], optional, None)
                .unwrap()
                .len(),
            1
        );
        assert_eq!(
            select_optional_bodies_in_range(&all, &[ModeId(0), ModeId(2)], optional, None)
                .unwrap()
                .len(),
            2
        );
        assert!(
            select_optional_bodies_in_range(&all, &[ModeId(0), ModeId(1), ModeId(2)], optional, None)
                .is_err()
        );
        assert!(select_optional_bodies_in_range(&all, &[ModeId(2), ModeId(0)], optional, None).is_err());
        assert!(select_optional_bodies_in_range(&all, &[ModeId(0), ModeId(0)], optional, None).is_err());
        assert!(select_optional_bodies_in_range(&all, &[ModeId(4)], optional, None).is_err());

        let legal_pair = [0u16, 2u16];
        assert!(select_optional_bodies_in_range(&all, &[], optional, Some(&legal_pair))
            .unwrap()
            .is_empty());
        assert!(select_optional_bodies_in_range(
            &all,
            &[ModeId(1)],
            optional,
            Some(&legal_pair)
        )
        .is_err());
        assert_eq!(
            select_optional_bodies_in_range(
                &all,
                &[ModeId(0), ModeId(2)],
                optional,
                Some(&legal_pair)
            )
            .unwrap()
            .len(),
            2
        );
        assert!(select_optional_bodies_in_range(
            &all,
            &[],
            optional,
            Some(&[1u16, 2u16])
        )
        .is_err());
        assert!(select_optional_bodies_in_range(&[], &[], ModeRange::optional(0), Some(&legal_pair))
            .unwrap()
            .is_empty());
        assert!(select_optional_bodies_in_range(&all, &[], ModeRange::new(1, 2).unwrap(), None).is_err());
    }

    #[test]
    fn select_bodies_for_ability_with_repeat_handles_variable_and_repeat_bounds() {
        let m0 = [Operation::Draw { amount: 1 }];
        let m1 = [Operation::GainLife { amount: 2 }];
        let m2 = [Operation::Draw { amount: 3 }];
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
        ];

        // Black Market Connections (1..=3 distinct).
        let bmc_all =
            select_bodies_for_ability_with_repeat(&all, &[ModeId(0), ModeId(1), ModeId(2)], Some(1), Some(3), None, false)
                .unwrap();
        assert_eq!(bmc_all.len(), 3);
        assert!(select_bodies_for_ability_with_repeat(&all, &[ModeId(0), ModeId(0)], Some(1), Some(3), None, false).is_err());

        // Flash Thompson (1..=2 distinct).
        let flash =
            select_bodies_for_ability_with_repeat(&all[..2], &[ModeId(1)], Some(1), Some(2), None, false)
                .unwrap();
        assert_eq!(flash[0].mode, Some(ModeId(1)));
        assert!(select_bodies_for_ability_with_repeat(&all[..2], &[ModeId(0), ModeId(1)], Some(1), Some(2), Some(2), false).is_err());

        // Repeatable modes (1..=3 over 2 available) preserve chosen order.
        let rep = select_bodies_for_ability_with_repeat(
            &all[..2],
            &[ModeId(1), ModeId(0), ModeId(1)],
            Some(1),
            Some(3),
            None,
            true,
        )
        .unwrap();
        assert_eq!(
            rep.iter().map(|b| b.mode).collect::<Vec<_>>(),
            vec![Some(ModeId(1)), Some(ModeId(0)), Some(ModeId(1))]
        );
        assert!(select_bodies_for_ability_with_repeat(
            &all[..2],
            &[ModeId(0), ModeId(0), ModeId(0), ModeId(0)],
            Some(1),
            Some(3),
            None,
            true,
        )
        .is_err());
        assert!(select_bodies_for_ability_with_repeat(
            &all[..2],
            &[ModeId(2)],
            Some(1),
            Some(3),
            None,
            true,
        )
        .is_err());
    }
}
