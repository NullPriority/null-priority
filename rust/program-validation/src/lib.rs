//! Card-program validation, operation schema envelopes, token exactness,
//! source-slot receipts, deck registration, and catalog admission helpers.
//!
//! This crate sits above `np-program-ir`, `np-program-mechanics`,
//! `np-program-admission-ops`, and `np-program-admission`, without depending
//! on `np-card-program`, live game state, execution, policies, or adapters.

#![forbid(unsafe_code)]
#![recursion_limit = "256"]

pub mod operation;
pub mod registration;
pub mod source_slots;
pub mod token;
pub mod validation;

pub use np_program_mechanics::artifacts::{fingerprint, sha256_hex, write_canonical};
pub use operation::{
    OperationValidateExt, is_cast_entry_graveyard_exchange, operation_requires_v4,
    operation_requires_v5, operation_requires_v6, requires_v4_recipient,
    validate_emblem_definition, validate_operation,
};
pub use token::{TokenValidateExt, validate_token_for_pack, validate_token_shape};
pub use validation::{ValidationCatalog, canonical_hex, oracle_id};

#[cfg(test)]
pub(crate) mod test_support;
