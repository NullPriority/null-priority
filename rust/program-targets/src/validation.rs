//! Canonical structural operand checks shared with composed instructions.

use np_game_types::error::Error;
use np_program_queries::quantity::AmountExpr;

pub use np_game_types::error::invalid_artifact;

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
