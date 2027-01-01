//! Canonical structural operand checks shared with composed instructions.

use np_game_types::error::{Error, ErrorCode};
use np_program_queries::quantity::AmountExpr;

pub fn invalid_artifact(detail: &'static str) -> Error {
    Error::new(ErrorCode::InvalidArtifact, detail)
}

pub fn validate_positive_amount_expr(
    amount: &AmountExpr,
    detail: &'static str,
) -> Result<(), Error> {
    amount.validate()?;
    if matches!(amount, AmountExpr::Fixed(value) if *value <= 0) {
        return Err(invalid_artifact(detail));
    }
    Ok(())
}
