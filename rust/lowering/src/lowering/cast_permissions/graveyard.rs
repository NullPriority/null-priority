//! Graveyard casting permission lowering handlers.
//!
//! Extracted verbatim from `w7_inst_graveyard_mill.rs`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;

use crate::lowering::context::{LoweringContext, LoweringResult, err};
use crate::lowering::instructions::zone_moves::graveyard_return::{
    require_exact_keys, require_positive_u32, require_str, require_u16_eq,
};
// [refactor] split from w8_graveyard_hand_ext

pub(crate) const GRANTED_ESCAPE_HANDLER_ID: &str = "permission.cast.source-granted-escape.v1";

pub(crate) fn lower_cast_targeted_graveyard_spell(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let spec = crate::lowering::cast_permissions::graveyard_graveyard_hand_ext::parse_cast_targeted_graveyard_spell(map)?;
    Err(err(format!(
        "`cast_targeted_graveyard_spell` (has_target_card={}, owner_relation={:?}, exile_on_graveyard={}, modifier={:?}) requires missing native artifact variant `Operation::CastTargetedGraveyardSpell` (resolution-time free cast from graveyard with optional exile replacement)",
        spec.has_target_card, spec.owner_relation, spec.exile_on_graveyard, spec.modifier
    )))
}

// ---------------------------------------------------------------------------
// 6. choose_option entry_return_payment_version (dist=16, solo=16, ex: Waterspout Djinn)
// ---------------------------------------------------------------------------

/// Lowers all 16 real `entry_return_payment_version: 1` corpus shapes
/// (Waterspout Djinn, Faerie Impostor, Quickling, Darigaaz's Caldera, etc.)
/// onto:
/// `Operation::OfferOptionalPayment { payer: Controller, cost: OptionalPaymentCost::ReturnToOwnerHand { predicate, amount }, then_body: vec![], else_body: vec![Operation::SacrificeSource] }`.
///
/// Both `Operation::validate()` (`artifacts/instruction.rs:1461`) and
/// `effects::optional_payment` permit empty `then_body` when `else_body` is non-empty.

pub(crate) fn lower_grant_owned_graveyard_turn_play(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if !targets.is_empty() {
        return Err(err("`grant_owned_graveyard_turn_play` must be untargeted"));
    }
    let spec = crate::lowering::cast_permissions::graveyard_graveyard_hand_ext::parse_grant_owned_graveyard_turn_play(map)?;
    Err(err(format!(
        "`grant_owned_graveyard_turn_play` (sv={}) requires missing native artifact variant `Operation::GrantOwnedGraveyardTurnPlay` (turn-scoped play-from-graveyard permission)",
        spec.schema_version
    )))
}

// ---------------------------------------------------------------------------
// 10. (permanent.graveyard.self, battlefield) admission (dist=4, solo=1, ex: Hopeful Vigil)
// ---------------------------------------------------------------------------

/// Already admitted in `lowering/instructions.rs:6284` and `lowering/triggers.rs:163/929`.

pub(crate) fn validate_source_granted_escape_gap(
    handler: &Map<String, Value>,
) -> LoweringResult<()> {
    require_exact_keys(
        handler,
        &[
            "event",
            "exile_other_cards",
            "handler_id",
            "requires_complete_card_program",
            "schema_version",
        ],
        "source_granted_escape",
    )?;
    if require_str(handler, "handler_id", "source_granted_escape")? != GRANTED_ESCAPE_HANDLER_ID {
        return Err(err(
            "source_granted_escape requires handler_id `permission.cast.source-granted-escape.v1`",
        ));
    }
    let _exile = require_positive_u32(handler, "exile_other_cards", "source_granted_escape")?;
    require_u16_eq(handler, "schema_version", 1, "source_granted_escape")?;
    Err(err(
        "Source-granted Escape requires dynamic printed-cost Escape permission support",
    ))
}

// ---------------------------------------------------------------------------
// 12. opponent_land_prefix_to_graveyard (dist=2, solo=2, ex: Mirko Vosk, Mind Drinker)
// ---------------------------------------------------------------------------
