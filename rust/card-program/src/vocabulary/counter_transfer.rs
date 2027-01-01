//! Immutable counter transfer program contracts.

use crate::artifacts::instruction::Operation;

pub fn chosen_transfer(op:&Operation) -> bool {
    matches!(op, Operation::MoveCounters {
        from:Some(0),to:Some(1),kind:None,count:Some(1),optional:false
    })
}
