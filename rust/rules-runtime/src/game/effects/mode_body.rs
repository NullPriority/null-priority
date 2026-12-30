//! Locate one authored instruction in a verified printed-order mode selection.

use crate::game::artifacts::Operation;
use crate::game::artifacts::cost::ModeId;
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::wire::{Error, ErrorCode};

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

pub(crate) fn at<'body>(
    bodies: &[AdmittedModeBody<'body>],
    stack_instruction: usize,
) -> Result<Option<AdmittedInstruction<'body>>, Error> {
    let mut root = stack_instruction;
    for body in bodies {
        if let Some(operation) = body.instructions.get(root) {
            let path = InstructionPath::flat(root).ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidState,
                    "selected mode instruction is out of bounds",
                )
            })?;
            return Ok(Some(AdmittedInstruction {
                mode: body.mode,
                path,
                operation,
                body: body.instructions,
            }));
        }
        root -= body.instructions.len();
    }
    if root == 0 {
        Ok(None)
    } else {
        Err(Error::new(
            ErrorCode::InvalidState,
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
}
