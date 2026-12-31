//! Outcome, upkeep, APNAP, and non-instruction gap handlers split from `w7_inst_life.rs`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::TokenDefinition;

use crate::lowering::context::{LoweringContext, LoweringResult, err};

fn req_str<'a>(map: &'a Map<String, Value>, key: &str, label: &str) -> LoweringResult<&'a str> {
    map.get(key)
        .ok_or_else(|| err(format!("{label} missing required field `{key}`")))?
        .as_str()
        .ok_or_else(|| err(format!("{label}.{key} must be a string")))
}

pub(crate) fn lower_cumulative_upkeep_life_gap_w7(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let op = req_str(map, "op", "cumulative_upkeep_life")?;
    Err(err(format!(
        "unsupported effect instruction opcode `{op}`: requires new `Operation::CumulativeUpkeepLife` variant (5 corpus occ)"
    )))
}

pub(crate) fn lower_choose_cards_apnap_declined_life_loss_gap_w7(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if !map.contains_key("declined_life_loss") {
        return Err(err(
            "choose_cards_apnap_declined_life_loss_gap_w7 called without `declined_life_loss`",
        ));
    }
    Err(err(
        "choose_cards_apnap has unsupported field `declined_life_loss`: requires `ApnapSelection` declined-life-loss variant (10 corpus occ)",
    ))
}

pub(crate) fn lower_lose_game_gap_w7(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let op = req_str(map, "op", "lose_game")?;
    Err(err(format!(
        "unsupported effect instruction opcode `{op}`: requires new `Operation::LoseGame` variant (12 corpus occ)"
    )))
}

/// Returns the canonical gap diagnostic for non-instruction items in `w7_inst_life.json`.
pub(crate) fn classify_w7_inst_life_non_instruction_gap(key: &str) -> Option<&'static str> {
    match key {
        "web-slinging" => Some(
            "lifecycle kind `web-slinging` has no `CastPermission` variant in `artifacts/cast_permissions.rs`",
        ),
        "controller_life_above_starting" => {
            Some("unrepresented turn-history/public-state metric `controller_life_above_starting`")
        }
        "controller_life_at_most" => Some(
            "upkeep intervening condition `controller_life_at_most` requires a new `events::InterveningCondition` variant",
        ),
        "controller_life_at_least" => Some(
            "upkeep intervening condition `controller_life_at_least` requires a new `events::InterveningCondition` variant",
        ),
        "life" => Some("unrepresented public quantity scope `life`"),
        _ => None,
    }
}
