//! Immutable, source-pinned card programs and checked compiler admission.
//!
//! This crate owns authored descriptors, normalization and admission. It does
//! not depend on a live game, its executor, policies or application adapters.
//! Runtime construction consumes verified pack authority; inspection models
//! support diagnostics without granting authority to start a game.

#![forbid(unsafe_code)]
#![recursion_limit = "256"]

pub mod artifacts;
pub mod admission;
pub use np_program_events::event_spec;
pub use np_program_ir::combat_spec;
pub use np_program_ir::layer_spec;
pub use np_program_permissions::permission_spec;
pub use np_program_mechanics::vocabulary;
pub use np_program_validation::{
    OperationValidateExt, TokenValidateExt, ValidationCatalog, canonical_hex,
    is_cast_entry_graveyard_exchange, operation_requires_v4, operation_requires_v5,
    operation_requires_v6, oracle_id, registration, requires_v4_recipient, source_slots,
    validate_emblem_definition, validate_operation, validate_token_for_pack,
    validate_token_shape, validation,
};

// Shared test fixtures use the same canonical crate path in both owners.
#[cfg(test)]
extern crate self as np_card_program;
