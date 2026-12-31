// W7_HOOKLIST:
// Packet: w7_inst_graveyard_mill (16 items, dist=169) — ZERO-COMPILE exclusive module
// Do NOT edit mod.rs or instructions.rs from this task; wire these hooks in coordinator pass:
//  1. unearth (dist=54, solo=34, ex: Royal Warden) -> lower_unearth [fail-closed: missing Operation::UnearthSource]
//  2. reanimate V4+ resolving/V6 battlefield (dist=18, solo=7, ex: Demonic Gifts) -> lower_reanimate_w7 [EMITS Operation::Reanimate / Operation::ReanimateTargets; W8E-validated fail-closed for followup, $context.card LKI, death_enchantment_return_version, attachment_return, attached_death_reattachment_version]
//  3. recycle_graveyards_into_libraries (dist=17, solo=15, ex: Campfire) -> lower_recycle_graveyards_into_libraries [W8F-validated fail-closed: missing Operation::RecycleGraveyardsIntoLibraries]
//  4. choose_own_graveyard_return (dist=17, solo=12, ex: Incarnation Technique) -> lower_choose_own_graveyard_return [W8F-validated fail-closed: missing Operation::ChooseGraveyardCardToZone]
//  5. cast_targeted_graveyard_spell (dist=16, solo=10, ex: Impulsivity) -> lower_cast_targeted_graveyard_spell [W8F-validated fail-closed: missing Operation::CastTargetedGraveyardSpell]
//  6. choose_option entry_return_payment_version (dist=16, solo=16, ex: Waterspout Djinn) -> lower_entry_return_payment [EMITS Operation::OfferOptionalPayment with empty then_body + SacrificeSource else_body]
//  7. return_random_graveyard_cards (dist=7, solo=7, ex: Charmbreaker Devils) -> lower_return_random_graveyard_cards [W8F-validated fail-closed: missing Operation::ReturnRandomGraveyardCards]
//  8. reanimate_targets V6 resolving/battlefield (dist=4, solo=4, ex: Reveillark) -> lower_reanimate_targets_w7 [EMITS Operation::ReanimateTargets]
//  9. grant_owned_graveyard_turn_play (dist=4, solo=4, ex: Kethis, the Hidden Hand) -> lower_grant_owned_graveyard_turn_play [W8F-validated fail-closed: missing Operation::GrantOwnedGraveyardTurnPlay]
// 10. (permanent.graveyard.self, battlefield) admission (dist=4, solo=1, ex: Hopeful Vigil) -> is_graveyard_self_battlefield_admitted [ALREADY admitted in instructions.rs:6284 + triggers.rs:163/929]
// 11. source-granted Escape (dist=2, solo=0, ex: Underworld Breach) -> validate_source_granted_escape_gap [fail-closed: dynamic printed-cost Escape permission]
// 12. opponent_land_prefix_to_graveyard (dist=2, solo=2, ex: Mirko Vosk, Mind Drinker) -> lower_opponent_land_prefix_to_graveyard [fail-closed: missing LibraryInstruction land-prefix mill]
// 13. controller_graveyard_has_instant_and_sorcery (dist=2, solo=2, ex: Bloodfire Enforcers) -> is_controller_graveyard_has_instant_and_sorcery_fact [ALREADY implemented in quantities.rs:1444]
// 14. choose_objects own_commander_return (dist=2, solo=2, ex: Command Beacon) -> lower_own_commander_return [fail-closed: missing Operation::ReturnOwnCommanderToHand]
// 15. offer_optional_payment scheduled_upkeep_life_return (dist=2, solo=2, ex: Umbilicus) -> lower_scheduled_upkeep_life_return [fail-closed: is_player_recipient omits RecipientRef::ContextPlayer + APNAP return]
// 16. choose_option each_graveyard_return_version (dist=2, solo=2, ex: Extract from Darkness) -> lower_each_graveyard_return [fail-closed: missing Operation::ChooseAnyGraveyardCardToBattlefield]
// 17. return_graveyard_card_to_owner_hand (W8F) -> lower_return_graveyard_card_to_owner_hand_w8 [EMITS Operation::ReturnToHand { target: 0 } on V6+ OwnGraveyard/AnyGraveyard/Object[Graveyard]; fail-closed on LKI, $target_group.*, and subtype followups]
// 18. prepare_graveyard_creature_aura / reanimate_attached_creature_aura (W8E) -> lower_linked_aura_reanimate_w8 [W8E-validated fail-closed: missing linked graveyard aura return variant]

//! Wave 7M standalone lowering handlers for graveyard and mill instructions.
//!
//! Covers all 16 items from `w7_mega/w7_inst_graveyard_mill.json` (`dist=169`)
//! using existing `_np_rules_native::game::artifacts::*` types only. No stub macros,
//! silent fallbacks, no-ops, or card-name dispatch.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::ControllerRelation;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{
    EntryCounterOperand, Operation, OptionalPaymentCost, RecipientRef,
};
use _np_rules_native::game::artifacts::{CardType, TokenDefinition};
use _np_rules_native::game::state::Zone;

use super::context::{LoweringContext, LoweringResult, card_type_from_name, err, is_spell_source};
use super::predicates::lower_object_predicate;
use super::quantities::lower_counter_kind;
use super::w8_graveyard_hand_ext::{
    self, ChooseOwnGraveyardReturnSpec, ReturnGraveyardCardRef, ReturnGraveyardFollowup,
};
use super::w8_reanimate_ext::{self, ReanimateExtSpec};

const CAP_REANIMATE_FIXED_TARGET: &str = "zone.reanimate.fixed_target";
const CAP_REANIMATE_FIXED_TARGET_SET: &str = "zone.reanimate.fixed_target_set";
const CAP_REANIMATE_CONDITIONAL_ENTRY_COUNTERS: &str = "zone.reanimate.conditional_entry_counters";

const FACT_GY_INSTANT_AND_SORCERY: &str = "controller_graveyard_has_instant_and_sorcery";
const GRANTED_ESCAPE_HANDLER_ID: &str = "permission.cast.source-granted-escape.v1";

fn require_exact_keys(map: &Map<String, Value>, required: &[&str], op: &str) -> LoweringResult<()> {
    for key in map.keys() {
        if !required.contains(&key.as_str()) {
            let mut got: Vec<&str> = map.keys().map(String::as_str).collect();
            got.sort_unstable();
            return Err(err(format!(
                "`{op}` has unexpected instruction fields: got {got:?}, expected {required:?}"
            )));
        }
    }
    for &key in required {
        if !map.contains_key(key) {
            return Err(err(format!("`{op}` is missing required field `{key}`")));
        }
    }
    Ok(())
}

fn require_str<'a>(map: &'a Map<String, Value>, key: &str, op: &str) -> LoweringResult<&'a str> {
    map.get(key)
        .and_then(Value::as_str)
        .ok_or_else(|| err(format!("`{op}` requires string field `{key}`")))
}

fn require_bool(map: &Map<String, Value>, key: &str, op: &str) -> LoweringResult<bool> {
    map.get(key)
        .and_then(Value::as_bool)
        .ok_or_else(|| err(format!("`{op}` requires boolean field `{key}`")))
}

fn require_u16_eq(
    map: &Map<String, Value>,
    key: &str,
    expected: u16,
    op: &str,
) -> LoweringResult<()> {
    let raw = map
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| err(format!("`{op}` requires integer field `{key}`")))?;
    if u16::try_from(raw).ok() != Some(expected) {
        return Err(err(format!(
            "`{op}` requires `{key}` == {expected} (got {raw})"
        )));
    }
    Ok(())
}

fn require_positive_u32(map: &Map<String, Value>, key: &str, op: &str) -> LoweringResult<u32> {
    let raw = map
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| err(format!("`{op}` requires positive integer field `{key}`")))?;
    if raw == 0 {
        return Err(err(format!("`{op}` field `{key}` must be positive")));
    }
    u32::try_from(raw).map_err(|_| err(format!("`{op}` field `{key}` exceeds u32 range")))
}

fn parse_card_type(raw: &str, op: &str) -> LoweringResult<CardType> {
    card_type_from_name(raw).ok_or_else(|| err(format!("`{op}` has unsupported card type `{raw}`")))
}

fn is_battlefield_admitted_source(ctx: &LoweringContext<'_>) -> bool {
    ctx.current_ability
        .is_some_and(|ab| ab.active_zone == "battlefield" && ab.event != "resolve")
}

fn is_graveyard_target(target: &TargetRequirement) -> bool {
    matches!(
        target,
        TargetRequirement::OwnGraveyard { .. } | TargetRequirement::AnyGraveyard { .. }
    ) || matches!(
        target,
        TargetRequirement::Object { predicate } if predicate.zones == [Zone::Graveyard]
    )
}

fn is_non_spell_graveyard_target(target: &TargetRequirement) -> bool {
    match target {
        TargetRequirement::OwnGraveyard { .. } | TargetRequirement::AnyGraveyard { .. } => true,
        TargetRequirement::Object { predicate } => {
            predicate.zones == [Zone::Graveyard]
                && !predicate.types_all.contains(&CardType::Instant)
                && !predicate.types_all.contains(&CardType::Sorcery)
                && !predicate.types_any.contains(&CardType::Instant)
                && !predicate.types_any.contains(&CardType::Sorcery)
        }
        _ => false,
    }
}

fn parse_entry_counter(
    raw: &Value,
    schema_version: u16,
    op: &str,
) -> LoweringResult<EntryCounterOperand> {
    let ec = raw
        .as_object()
        .ok_or_else(|| err(format!("`{op}` field `entry_counter` must be an object")))?;
    require_exact_keys(ec, &["amount", "counter_name", "required_entry_type"], op)?;
    let kind = lower_counter_kind(require_str(ec, "counter_name", op)?, schema_version)?;
    let count = require_positive_u32(ec, "amount", op)?;
    let required_type = parse_card_type(require_str(ec, "required_entry_type", op)?, op)?;
    Ok(EntryCounterOperand {
        kind,
        count,
        required_type,
    })
}

// ---------------------------------------------------------------------------
// 1. unearth (dist=54, solo=34, ex: Royal Warden) — 62 corpus occurrences
// ---------------------------------------------------------------------------

pub(super) fn lower_unearth(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["action", "op"], "unearth")?;
    if require_str(map, "action", "unearth")? != "return" {
        return Err(err("`unearth` requires `action: \"return\"`"));
    }
    if ctx.schema_version < 6 {
        return Err(err("`unearth` requires schema version 6+"));
    }
    let ab = ctx
        .current_ability
        .ok_or_else(|| err("`unearth` requires an active ability context"))?;
    if ab.event != "activate" || ab.active_zone != "graveyard" || !targets.is_empty() {
        return Err(err(
            "`unearth` requires an untargeted activated ability in the graveyard",
        ));
    }
    Ok(Operation::UnearthSource)
}

// ---------------------------------------------------------------------------
// 2. reanimate (dist=18, solo=7, ex: Demonic Gifts)
// ---------------------------------------------------------------------------

pub(super) fn lower_reanimate_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("followup") {
        let spec = w8_reanimate_ext::parse_reanimate_followup(map, ctx.schema_version)?;
        return Err(err(format!(
            "`reanimate` with `followup` (sv={}, target={:?}, tapped={}) requires missing native runtime support for delayed departure, haste grant, power boost, top-of-graveyard selection, or entry override (`Operation::Reanimate` / `Operation::ReanimateTargets` only carry target slots, `tapped`, and optional typed `entry_counter`)",
            spec.inner_schema_version, spec.target, spec.tapped
        )));
    }
    if map.contains_key("death_enchantment_return_version") {
        let spec = w8_reanimate_ext::parse_death_enchantment_return(map, ctx.schema_version)?;
        return Err(err(format!(
            "`reanimate` with `death_enchantment_return_version={}` (sv={}, controller={:?}) requires missing return-as-enchantment flag on `Operation::Reanimate`",
            spec.version, spec.inner_schema_version, spec.controller
        )));
    }
    if map.contains_key("expected_zone_change_counter")
        || map.get("card").and_then(Value::as_str) == Some(w8_reanimate_ext::REF_CONTEXT_CARD)
    {
        let spec = w8_reanimate_ext::parse_context_card_lki(map, ctx.schema_version)?;
        return Err(err(format!(
            "`reanimate` with `expected_zone_change_counter` / `$context.card` (sv={}, controller={:?}, entry_counter={:?}, tapped={}, transformed_entry={}) requires missing LKI dies-return variant (`Operation::DeathReturnWithCounter` enforces Persist/Undying's zero-counter departure snapshot precondition and lacks `tapped` and `transformed_entry`)",
            spec.inner_schema_version,
            spec.controller,
            spec.entry_counter,
            spec.tapped,
            spec.transformed_entry
        )));
    }
    if map.contains_key("attachment_return") {
        let spec = w8_reanimate_ext::parse_attachment_return(map, ctx.schema_version)?;
        return Err(err(format!(
            "`reanimate` with `attachment_return` (sv={}, nested_sv={}, scope={:?}, timing={:?}, transformed={}) requires missing attachment-departure graveyard return variant",
            spec.inner_schema_version,
            spec.nested_schema_version,
            spec.graveyard_scope,
            spec.timing,
            spec.transformed
        )));
    }
    if map.contains_key("attached_death_reattachment_version") {
        let spec = w8_reanimate_ext::parse_attached_death_reattachment(map, ctx.schema_version)?;
        return Err(err(format!(
            "`reanimate` with `attached_death_reattachment_version={}` (stage_creature={}) requires missing attached-death reattachment variant",
            spec.version, spec.stage_creature
        )));
    }

    if ctx.schema_version < 4 || targets.len() != 1 {
        return Err(err(
            "reanimate requires a V4+ resolving spell and one target",
        ));
    }
    let spell = is_spell_source(ctx);
    let battlefield_v6 = ctx.schema_version >= 6 && is_battlefield_admitted_source(ctx);
    if !spell && !battlefield_v6 {
        return Err(err(
            "reanimate requires a V4+ resolving spell and one target",
        ));
    }
    if !is_graveyard_target(&targets[0]) {
        return Err(err("reanimate requires a single graveyard target"));
    }
    if matches!(&targets[0], TargetRequirement::Object { .. })
        && !is_non_spell_graveyard_target(&targets[0])
    {
        return Err(err(
            "reanimate with Object graveyard target requires a non-instant/non-sorcery predicate",
        ));
    }

    if let Some(ec_raw) = map.get("entry_counter") {
        if !spell {
            return Err(err(
                "reanimate requires a V4+ resolving spell and one target",
            ));
        }
        require_exact_keys(
            map,
            &[
                "op",
                "card",
                "controller",
                "entry_counter",
                "schema_version",
                "source",
                "tapped",
            ],
            "reanimate",
        )?;
        require_u16_eq(map, "schema_version", 6, "reanimate")?;
        if require_str(map, "card", "reanimate")? != "$target.0"
            || require_str(map, "controller", "reanimate")? != "$controller"
            || require_str(map, "source", "reanimate")? != "$stack"
            || require_bool(map, "tapped", "reanimate")?
            || !ctx.has_capability(CAP_REANIMATE_CONDITIONAL_ENTRY_COUNTERS)
        {
            return Err(err(
                "reanimation entry counter lacks its exact selected result",
            ));
        }
        let entry_counter = parse_entry_counter(ec_raw, ctx.schema_version, "reanimate")?;
        return Ok(Operation::Reanimate {
            target: 0,
            entry_counter: Some(entry_counter),
        });
    }

    require_exact_keys(map, &["op", "card", "controller", "tapped"], "reanimate")?;
    let tapped = require_bool(map, "tapped", "reanimate")?;
    if require_str(map, "card", "reanimate")? != "$target.0"
        || require_str(map, "controller", "reanimate")? != "$controller"
        || !ctx.has_capability(CAP_REANIMATE_FIXED_TARGET)
    {
        return Err(err("reanimate lacks its exact bound target or capability"));
    }

    if !tapped && spell && matches!(targets, [TargetRequirement::OwnGraveyard { .. }]) {
        return Ok(Operation::Reanimate {
            target: 0,
            entry_counter: None,
        });
    }
    if ctx.schema_version < 6 {
        return Err(err("reanimate lacks its exact bound target or capability"));
    }
    Ok(Operation::ReanimateTargets {
        targets: vec![0],
        tapped,
        entry_counter: None,
    })
}

// ---------------------------------------------------------------------------
// 3. recycle_graveyards_into_libraries (dist=17, solo=15, ex: Campfire)
// ---------------------------------------------------------------------------

pub(super) fn lower_recycle_graveyards_into_libraries(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if !targets.is_empty() {
        return Err(err(
            "`recycle_graveyards_into_libraries` does not accept target requirements",
        ));
    }
    let spec = w8_graveyard_hand_ext::parse_recycle_graveyards_into_libraries(map)?;
    Err(err(format!(
        "`recycle_graveyards_into_libraries` (v={}, player={:?}, scope={:?}, mode={:?}) requires missing native artifact variant `Operation::RecycleGraveyardsIntoLibraries` (`PublicZoneSelection::Filtered` only allows destinations Hand/Exile/Command, not `Zone::Library`, and cannot return owned commanders)",
        spec.schema_version, spec.player, spec.scope, spec.mode
    )))
}

// ---------------------------------------------------------------------------
// 4. choose_own_graveyard_return (dist=17, solo=12, ex: Incarnation Technique)
// ---------------------------------------------------------------------------

pub(super) fn lower_choose_own_graveyard_return(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let spec = w8_graveyard_hand_ext::parse_choose_own_graveyard_return(map)?;
    let detail = match spec {
        ChooseOwnGraveyardReturnSpec::OwnSelection(sel) => format!(
            "own_selection (sv={}, types_any={:?}, modifier={:?})",
            sel.schema_version, sel.types_any, sel.modifier
        ),
        ChooseOwnGraveyardReturnSpec::OpponentHandReturn { kind, .. } => {
            format!("opponent_hand_return (kind={kind:?})")
        }
        ChooseOwnGraveyardReturnSpec::DefenderScopedSelection {
            defender_chosen,
            selection,
            ..
        } => format!(
            "defender_scoped (defender_chosen={defender_chosen}, sv={}, types_any={:?}, modifier={:?})",
            selection.schema_version, selection.types_any, selection.modifier
        ),
    };
    Err(err(format!(
        "`choose_own_graveyard_return` ({detail}) requires missing native artifact variant `Operation::ChooseGraveyardCardToZone` (untargeted resolution-time graveyard choice)"
    )))
}

// ---------------------------------------------------------------------------
// 5. cast_targeted_graveyard_spell (dist=16, solo=10, ex: Impulsivity)
// ---------------------------------------------------------------------------

pub(super) fn lower_cast_targeted_graveyard_spell(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let spec = w8_graveyard_hand_ext::parse_cast_targeted_graveyard_spell(map)?;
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
pub(super) fn lower_entry_return_payment(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "`choose_option` (`entry_return_payment_version`) requires schema version 6+",
        ));
    }
    if !targets.is_empty() {
        return Err(err(
            "`choose_option` (`entry_return_payment_version`) must be untargeted",
        ));
    }
    require_exact_keys(
        map,
        &[
            "entry_return_payment_version",
            "op",
            "options",
            "player",
            "prompt",
            "then_by_choice",
        ],
        "choose_option.entry_return_payment_version",
    )?;
    require_u16_eq(
        map,
        "entry_return_payment_version",
        1,
        "choose_option.entry_return_payment_version",
    )?;
    if require_str(map, "player", "choose_option.entry_return_payment_version")? != "$controller" {
        return Err(err(
            "`choose_option` (`entry_return_payment_version`) requires `player: \"$controller\"`",
        ));
    }
    let then_by_choice = map
        .get("then_by_choice")
        .and_then(Value::as_object)
        .ok_or_else(|| {
            err("`choose_option` (`entry_return_payment_version`) requires object `then_by_choice`")
        })?;
    require_exact_keys(
        then_by_choice,
        &["return", "sacrifice"],
        "choose_option.entry_return_payment_version.then_by_choice",
    )?;
    let ret_branch = then_by_choice
        .get("return")
        .and_then(Value::as_array)
        .filter(|arr| arr.len() == 1)
        .and_then(|arr| arr[0].as_object())
        .ok_or_else(|| {
            err("`entry_return_payment_version` requires single `choose_cards_apnap` node in `return` branch")
        })?;
    if require_str(ret_branch, "op", "entry_return_payment_version.return")? != "choose_cards_apnap"
        || require_str(ret_branch, "then", "entry_return_payment_version.return")?
            != "return_owner_hand"
        || require_str(ret_branch, "zone", "entry_return_payment_version.return")? != "battlefield"
        || require_str(ret_branch, "actor", "entry_return_payment_version.return")? != "$controller"
        || !require_bool(
            ret_branch,
            "require_full_count",
            "entry_return_payment_version.return",
        )?
    {
        return Err(err(
            "`entry_return_payment_version` `return` branch does not match the strict `return_owner_hand` contract",
        ));
    }
    let amount = u16::try_from(require_positive_u32(
        ret_branch,
        "count",
        "entry_return_payment_version.return",
    )?)
    .map_err(|_| err("`entry_return_payment_version` count exceeds u16"))?;
    let exclude_source = match ret_branch.get("exclude_ref") {
        None | Some(Value::Null) => false,
        Some(Value::String(s)) if s == "$source.zone_object" => true,
        Some(_) => {
            return Err(err(
                "`entry_return_payment_version` only supports `exclude_ref: \"$source.zone_object\"`",
            ));
        }
    };
    let pred_raw = ret_branch.get("predicate").ok_or_else(|| {
        err("`entry_return_payment_version` `return` branch requires `predicate`")
    })?;
    let sac_branch = then_by_choice
        .get("sacrifice")
        .and_then(Value::as_array)
        .filter(|arr| arr.len() == 1)
        .and_then(|arr| arr[0].as_object())
        .ok_or_else(|| {
            err("`entry_return_payment_version` requires single `sacrifice_if_present` node in `sacrifice` branch")
        })?;
    if require_str(sac_branch, "op", "entry_return_payment_version.sacrifice")?
        != "sacrifice_if_present"
        || require_str(sac_branch, "card", "entry_return_payment_version.sacrifice")?
            != "$source.zone_object"
    {
        return Err(err(
            "`entry_return_payment_version` `sacrifice` branch must be `sacrifice_if_present` on `$source.zone_object`",
        ));
    }
    let predicate = lower_object_predicate(
        pred_raw,
        &[Zone::Battlefield],
        ControllerRelation::ContextController,
        exclude_source,
        ctx.schema_version,
        true,
        false,
    )?;
    Ok(Operation::OfferOptionalPayment {
        payer: RecipientRef::Controller,
        cost: OptionalPaymentCost::ReturnToOwnerHand { predicate, amount },
        mandatory: false,
        then_body: Vec::new(),
        else_body: vec![Operation::SacrificeSource],
    })
}

// ---------------------------------------------------------------------------
// 7. return_random_graveyard_cards (dist=7, solo=7, ex: Charmbreaker Devils)
// ---------------------------------------------------------------------------

pub(super) fn lower_return_random_graveyard_cards(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let spec = w8_graveyard_hand_ext::parse_return_random_graveyard_cards(map)?;
    Err(err(format!(
        "`return_random_graveyard_cards` (count={:?}, sv={}, subject={:?}, subtype={:?}) requires missing native artifact variant `Operation::ReturnRandomGraveyardCards`",
        spec.count, spec.schema_version, spec.subject, spec.subtype
    )))
}

// ---------------------------------------------------------------------------
// 8. reanimate_targets V6 resolving spell or admitted battlefield ability
//    (dist=4, solo=4, ex: Reveillark) — EXPRESSIBLE ON EXISTING TYPES!
// ---------------------------------------------------------------------------

pub(super) fn lower_reanimate_targets_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("reanimate_targets requires a V6 resolving source"));
    }
    if !is_spell_source(ctx) && !is_battlefield_admitted_source(ctx) {
        return Err(err(
            "reanimate_targets requires a V6 resolving spell or admitted battlefield ability",
        ));
    }
    if map.contains_key("entry_counter") {
        require_exact_keys(
            map,
            &[
                "op",
                "cards",
                "maximum_targets",
                "schema_version",
                "battlefield_controller",
                "battlefield_tapped",
                "entry_counter",
            ],
            "reanimate_targets",
        )?;
    } else {
        require_exact_keys(
            map,
            &[
                "op",
                "cards",
                "maximum_targets",
                "schema_version",
                "battlefield_controller",
                "battlefield_tapped",
            ],
            "reanimate_targets",
        )?;
    }
    let max_targets = map
        .get("maximum_targets")
        .and_then(Value::as_u64)
        .and_then(|v| u16::try_from(v).ok())
        .ok_or_else(|| err("reanimate_targets maximum_targets must be u16"))?;
    let tapped = require_bool(map, "battlefield_tapped", "reanimate_targets")?;
    require_u16_eq(map, "schema_version", 1, "reanimate_targets")?;
    if require_str(map, "cards", "reanimate_targets")? != "$targets"
        || !(2..=6).contains(&max_targets)
        || !ctx.has_capability(CAP_REANIMATE_FIXED_TARGET_SET)
        || targets.is_empty()
        || targets.len() > usize::from(max_targets)
    {
        return Err(err(
            "reanimate_targets lacks its exact resolving source, targets, or capability",
        ));
    }
    if !targets.iter().all(is_graveyard_target) {
        return Err(err(
            "reanimate_targets requires every target to be a graveyard card target",
        ));
    }
    match require_str(map, "battlefield_controller", "reanimate_targets")? {
        "actor" => {}
        "owner" => {
            return Err(err(
                "reanimate_targets with `battlefield_controller: owner` requires a controller field on Operation::ReanimateTargets",
            ));
        }
        other => {
            return Err(err(format!(
                "reanimate_targets has invalid `battlefield_controller`: `{other}`"
            )));
        }
    }
    let entry_counter = match map.get("entry_counter") {
        None => None,
        Some(raw) => Some(parse_entry_counter(
            raw,
            ctx.schema_version,
            "reanimate_targets",
        )?),
    };
    let target_slots = (0..targets.len() as u8).collect();
    Ok(Operation::ReanimateTargets {
        targets: target_slots,
        tapped,
        entry_counter,
    })
}

// ---------------------------------------------------------------------------
// 9. grant_owned_graveyard_turn_play (dist=4, solo=4, ex: Kethis, the Hidden Hand)
// ---------------------------------------------------------------------------

pub(super) fn lower_grant_owned_graveyard_turn_play(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if !targets.is_empty() {
        return Err(err("`grant_owned_graveyard_turn_play` must be untargeted"));
    }
    let spec = w8_graveyard_hand_ext::parse_grant_owned_graveyard_turn_play(map)?;
    Err(err(format!(
        "`grant_owned_graveyard_turn_play` (sv={}) requires missing native artifact variant `Operation::GrantOwnedGraveyardTurnPlay` (turn-scoped play-from-graveyard permission)",
        spec.schema_version
    )))
}

// ---------------------------------------------------------------------------
// 10. (permanent.graveyard.self, battlefield) admission (dist=4, solo=1, ex: Hopeful Vigil)
// ---------------------------------------------------------------------------

/// Already admitted in `lowering/instructions.rs:6284` and `lowering/triggers.rs:163/929`.
pub(super) fn is_graveyard_self_battlefield_admitted(ctx: &LoweringContext<'_>) -> bool {
    ctx.schema_version >= 6
        && ctx.current_ability.is_some_and(|ab| {
            ab.event == "permanent.graveyard.self" && ab.active_zone == "battlefield"
        })
}

// ---------------------------------------------------------------------------
// 11. Source-granted Escape (dist=2, solo=0, ex: Underworld Breach)
// ---------------------------------------------------------------------------

pub(super) fn validate_source_granted_escape_gap(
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

pub(super) fn lower_opponent_land_prefix_to_graveyard(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let sv = map
        .get("schema_version")
        .and_then(Value::as_u64)
        .ok_or_else(|| {
            err("`opponent_land_prefix_to_graveyard` requires integer `schema_version`")
        })?;
    match sv {
        1 => {
            require_exact_keys(
                map,
                &["controller", "op", "schema_version"],
                "opponent_land_prefix_to_graveyard",
            )?;
        }
        2 => {
            require_exact_keys(
                map,
                &[
                    "controller",
                    "land_count",
                    "op",
                    "schema_version",
                    "target_player",
                ],
                "opponent_land_prefix_to_graveyard",
            )?;
            let _n = require_positive_u32(map, "land_count", "opponent_land_prefix_to_graveyard")?;
            let _tp = require_str(map, "target_player", "opponent_land_prefix_to_graveyard")?;
        }
        _ => {
            return Err(err(format!(
                "`opponent_land_prefix_to_graveyard` has unsupported `schema_version`: {sv}"
            )));
        }
    }
    if require_str(map, "controller", "opponent_land_prefix_to_graveyard")? != "$controller" {
        return Err(err(
            "`opponent_land_prefix_to_graveyard` requires `controller: \"$controller\"`",
        ));
    }
    Err(err(
        "`opponent_land_prefix_to_graveyard` requires missing `LibraryInstruction` variant for reveal-until-N-lands-then-graveyard",
    ))
}

// ---------------------------------------------------------------------------
// 13. controller_graveyard_has_instant_and_sorcery (dist=2, solo=2, ex: Bloodfire Enforcers)
// ---------------------------------------------------------------------------

/// Already implemented in `lowering/quantities.rs:1444`.
pub(super) fn is_controller_graveyard_has_instant_and_sorcery_fact(fact: &str) -> bool {
    fact == FACT_GY_INSTANT_AND_SORCERY
}

// ---------------------------------------------------------------------------
// 14. choose_objects own_commander_return (dist=2, solo=2, ex: Command Beacon)
// ---------------------------------------------------------------------------

pub(super) fn lower_own_commander_return(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(
        map,
        &["op", "own_commander_return", "player"],
        "choose_objects.own_commander_return",
    )?;
    if !targets.is_empty() {
        return Err(err(
            "`choose_objects` (`own_commander_return`) must be untargeted",
        ));
    }
    if require_str(map, "player", "choose_objects.own_commander_return")? != "$controller" {
        return Err(err(
            "`choose_objects` (`own_commander_return`) requires `player: \"$controller\"`",
        ));
    }
    let marker = map
        .get("own_commander_return")
        .and_then(Value::as_object)
        .ok_or_else(|| err("`own_commander_return` must be an object"))?;
    require_exact_keys(marker, &["schema_version"], "own_commander_return")?;
    require_u16_eq(marker, "schema_version", 1, "own_commander_return")?;
    Err(err(
        "`choose_objects` (`own_commander_return`) requires missing native artifact variant `Operation::ReturnOwnCommanderToHand`",
    ))
}

// ---------------------------------------------------------------------------
// 15. offer_optional_payment scheduled_upkeep_life_return (dist=2, solo=2, ex: Umbilicus)
// ---------------------------------------------------------------------------

pub(super) fn lower_scheduled_upkeep_life_return(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(
        map,
        &[
            "declined_effects",
            "effects",
            "op",
            "payment",
            "player",
            "scheduled_upkeep_life_return",
            "schema_version",
        ],
        "offer_optional_mana_payment.scheduled_upkeep_life_return",
    )?;
    if !targets.is_empty() {
        return Err(err("`scheduled_upkeep_life_return` must be untargeted"));
    }
    require_u16_eq(
        map,
        "scheduled_upkeep_life_return",
        1,
        "scheduled_upkeep_life_return",
    )?;
    require_u16_eq(map, "schema_version", 2, "scheduled_upkeep_life_return")?;
    if require_str(map, "player", "scheduled_upkeep_life_return")? != "$context.player" {
        return Err(err(
            "`scheduled_upkeep_life_return` requires `player: \"$context.player\"`",
        ));
    }
    Err(err(
        "`offer_optional_payment` (`scheduled_upkeep_life_return`) fails closed because `artifacts/instruction.rs::is_player_recipient` omits `RecipientRef::ContextPlayer` (so `OfferOptionalPayment` validation rejects it) and APNAP permanent return is missing",
    ))
}

// ---------------------------------------------------------------------------
// 16. choose_option each_graveyard_return_version (dist=2, solo=2, ex: Extract from Darkness)
// ---------------------------------------------------------------------------

pub(super) fn lower_each_graveyard_return(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(
        map,
        &["each_graveyard_return_version", "op", "player"],
        "choose_option.each_graveyard_return_version",
    )?;
    if !targets.is_empty() {
        return Err(err(
            "`choose_option` (`each_graveyard_return_version`) must be untargeted",
        ));
    }
    require_u16_eq(
        map,
        "each_graveyard_return_version",
        2,
        "choose_option.each_graveyard_return_version",
    )?;
    if require_str(map, "player", "choose_option.each_graveyard_return_version")? != "$controller" {
        return Err(err(
            "`choose_option` (`each_graveyard_return_version`) requires `player: \"$controller\"`",
        ));
    }
    Err(err(
        "`choose_option` (`each_graveyard_return_version`) requires missing native artifact variant `Operation::ChooseAnyGraveyardCardToBattlefield`",
    ))
}

// ---------------------------------------------------------------------------
// 17. return_graveyard_card_to_owner_hand (W8F strict parser + V6 ReturnToHand)
// ---------------------------------------------------------------------------

/// Lowers strictly lossless schema-v6 `return_graveyard_card_to_owner_hand`
/// shapes onto `Operation::ReturnToHand { target: 0 }`, matching
/// `effects/admission.rs` (`OwnGraveyard`, `AnyGraveyard`, and
/// `Object { zones: [Graveyard] }` at v6+). Fails closed on LKI
/// (`$context.card` + `expected_zone_change_counter`), `$target_group.*`, and
/// subtype followups (`graveyard_return_subtype_draw`, `subtype_gy_return_power_life`).
pub(super) fn lower_return_graveyard_card_to_owner_hand_w8(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(format!(
            "`return_graveyard_card_to_owner_hand` (w8) requires schema version 6+ (got v{})",
            ctx.schema_version
        )));
    }
    let spec = w8_graveyard_hand_ext::parse_return_graveyard_card_to_owner_hand(map)?;
    match spec.followup {
        ReturnGraveyardFollowup::None => {}
        ReturnGraveyardFollowup::SubtypeDraw {
            schema_version,
            subtype,
        } => {
            return Err(err(format!(
                "`return_graveyard_card_to_owner_hand` with `graveyard_return_subtype_draw` (sv={schema_version}, subtype={subtype:?}) requires missing conditional subtype-draw followup on `Operation::ReturnToHand`"
            )));
        }
        ReturnGraveyardFollowup::SubtypePowerLife {
            schema_version,
            subtype,
        } => {
            return Err(err(format!(
                "`return_graveyard_card_to_owner_hand` with `subtype_gy_return_power_life` (sv={schema_version}, subtype={subtype:?}) requires missing power life-gain followup on `Operation::ReturnToHand`"
            )));
        }
    }
    match spec.card {
        ReturnGraveyardCardRef::ContextCardLki {
            expected_zone_change_counter,
        } => Err(err(format!(
            "`return_graveyard_card_to_owner_hand` with `$context.card` / `expected_zone_change_counter`={expected_zone_change_counter:?} requires missing context-card LKI binding on `Operation::ReturnToHand`"
        ))),
        ReturnGraveyardCardRef::TargetGroup { group, slot } => Err(err(format!(
            "`return_graveyard_card_to_owner_hand` with `$target_group.{group}.{slot}` requires missing target-group-to-slot binding"
        ))),
        ReturnGraveyardCardRef::Target0 => match targets {
            [target] if is_graveyard_target(target) => Ok(Operation::ReturnToHand { target: 0 }),
            _ => Err(err(
                "`return_graveyard_card_to_owner_hand` requires exactly one graveyard target slot",
            )),
        },
    }
}

// ---------------------------------------------------------------------------
// 18. Linked graveyard aura reanimation ops (W8E strict parser, fail-closed)
// ---------------------------------------------------------------------------

/// Strictly validates schema-v6 `prepare_graveyard_creature_aura` and
/// `reanimate_attached_creature_aura` via `w8_reanimate_ext` and fails closed
/// because no native linked-graveyard-aura return `Operation` variant exists.
#[allow(dead_code)]
pub(super) fn lower_linked_aura_reanimate_w8(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let spec = w8_reanimate_ext::parse_linked_aura_reanimate_op(map, ctx.schema_version)?;
    match spec {
        ReanimateExtSpec::PrepareGraveyardCreatureAura(_) => Err(err(
            "`prepare_graveyard_creature_aura` requires missing native linked graveyard aura preparation variant",
        )),
        ReanimateExtSpec::ReanimateAttachedCreatureAura(aura_spec) => Err(err(format!(
            "`reanimate_attached_creature_aura` ({:?}) requires missing native linked graveyard aura return variant",
            aura_spec.kind
        ))),
        other => Err(err(format!(
            "unexpected linked aura reanimate spec: {other:?}"
        ))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use _np_rules_native::game::artifacts::ObjectPredicate;
    use serde_json::json;

    fn make_ctx(event: &str, zone: &str, caps: Vec<&str>) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("card-1:{event}:front:n1"),
            ability_id: format!("card-1:{event}:front:n1"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: caps.into_iter().map(str::to_string).collect(),
            coverage: vec!["generated_oracle_ir".to_string()],
            effects: vec![],
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-1".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: if event == "resolve" {
                "Sorcery"
            } else {
                "Creature"
            }
            .to_string(),
            mana_cost: Some("{1}{B}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card-1".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                type_line: record.type_line.clone(),
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    fn as_map(v: &Value) -> &Map<String, Value> {
        v.as_object().expect("test JSON must be an object")
    }

    fn own_gy_creature() -> TargetRequirement {
        TargetRequirement::OwnGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            maximum_mana_value: None,
        }
    }

    fn any_gy_creature() -> TargetRequirement {
        TargetRequirement::AnyGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            maximum_mana_value: None,
        }
    }

    #[test]
    fn reanimate_accepts_spell_and_v6_battlefield_rejects_dies_return_context() {
        let (rec, prog) = make_ctx("resolve", "stack", vec![CAP_REANIMATE_FIXED_TARGET]);
        let ctx = LoweringContext::new(&rec, &prog, 6)
            .for_ability(&prog.abilities[0])
            .unwrap();
        let mut derivs = Vec::new();
        let ok = json!({
            "op": "reanimate",
            "card": "$target.0",
            "controller": "$controller",
            "tapped": false
        });
        assert_eq!(
            lower_reanimate_w7(&ctx, as_map(&ok), &[own_gy_creature()], &mut derivs).unwrap(),
            Operation::Reanimate {
                target: 0,
                entry_counter: None,
            }
        );

        let (bf_rec, bf_prog) = make_ctx(
            "permanent.enter.self",
            "battlefield",
            vec![CAP_REANIMATE_FIXED_TARGET],
        );
        let bf_ctx = LoweringContext::new(&bf_rec, &bf_prog, 6)
            .for_ability(&bf_prog.abilities[0])
            .unwrap();
        assert_eq!(
            lower_reanimate_w7(&bf_ctx, as_map(&ok), &[any_gy_creature()], &mut derivs).unwrap(),
            Operation::ReanimateTargets {
                targets: vec![0],
                tapped: false,
                entry_counter: None,
            }
        );

        let dies_return = json!({
            "op": "reanimate",
            "card": "$context.card",
            "controller": "$context.owner",
            "entry_counter": null,
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "schema_version": 2,
            "source": "$stack",
            "tapped": false
        });
        let err = lower_reanimate_w7(&bf_ctx, as_map(&dies_return), &[], &mut derivs).unwrap_err();
        assert!(err.message.contains("expected_zone_change_counter"));
    }

    #[test]
    fn reanimate_targets_accepts_v6_battlefield_and_rejects_owner_controller() {
        let (rec, prog) = make_ctx(
            "permanent.leave.self",
            "battlefield",
            vec![CAP_REANIMATE_FIXED_TARGET_SET],
        );
        let ctx = LoweringContext::new(&rec, &prog, 6)
            .for_ability(&prog.abilities[0])
            .unwrap();
        let mut derivs = Vec::new();
        let ok = json!({
            "op": "reanimate_targets",
            "cards": "$targets",
            "maximum_targets": 2,
            "schema_version": 1,
            "battlefield_controller": "actor",
            "battlefield_tapped": false
        });
        assert_eq!(
            lower_reanimate_targets_w7(
                &ctx,
                as_map(&ok),
                &[own_gy_creature(), own_gy_creature()],
                &mut derivs
            )
            .unwrap(),
            Operation::ReanimateTargets {
                targets: vec![0, 1],
                tapped: false,
                entry_counter: None,
            }
        );

        let bad_owner = json!({
            "op": "reanimate_targets",
            "cards": "$targets",
            "maximum_targets": 2,
            "schema_version": 1,
            "battlefield_controller": "owner",
            "battlefield_tapped": false
        });
        let err =
            lower_reanimate_targets_w7(&ctx, as_map(&bad_owner), &[own_gy_creature()], &mut derivs)
                .unwrap_err();
        assert!(err.message.contains("battlefield_controller: owner"));

        let v5_ctx = LoweringContext::new(&rec, &prog, 5)
            .for_ability(&prog.abilities[0])
            .unwrap();
        assert!(
            lower_reanimate_targets_w7(&v5_ctx, as_map(&ok), &[own_gy_creature()], &mut derivs)
                .is_err()
        );
    }

    #[test]
    fn fail_closed_opcodes_validate_exact_shape_and_reject_adjacent() {
        let (gy_rec, gy_prog) = make_ctx("activate", "graveyard", vec![]);
        let gy_ctx = LoweringContext::new(&gy_rec, &gy_prog, 6)
            .for_ability(&gy_prog.abilities[0])
            .unwrap();
        let mut derivs = Vec::new();

        let unearth_ok = json!({ "op": "unearth", "action": "return" });
        assert_eq!(
            lower_unearth(&gy_ctx, as_map(&unearth_ok), &[], &mut derivs).unwrap(),
            Operation::UnearthSource
        );
        let unearth_bad = json!({ "op": "unearth", "action": "exile" });
        let err = lower_unearth(&gy_ctx, as_map(&unearth_bad), &[], &mut derivs).unwrap_err();
        assert!(err.message.contains("action"));

        let recycle = json!({
            "op": "recycle_graveyards_into_libraries",
            "player": "$controller",
            "recycling": { "return_owned_commanders": true, "schema_version": 7, "scope": "controller" }
        });
        let err =
            lower_recycle_graveyards_into_libraries(&gy_ctx, as_map(&recycle), &[], &mut derivs)
                .unwrap_err();
        assert!(err.message.contains("RecycleGraveyardsIntoLibraries"));

        let choose_own = json!({
            "op": "choose_own_graveyard_return",
            "player": "$controller",
            "selection": { "schema_version": 11, "types_any": ["creature"] }
        });
        let err = lower_choose_own_graveyard_return(&gy_ctx, as_map(&choose_own), &[], &mut derivs)
            .unwrap_err();
        assert!(err.message.contains("ChooseGraveyardCardToZone"));

        let cast_gy = json!({
            "op": "cast_targeted_graveyard_spell",
            "card": "$target.0",
            "exile_on_graveyard": true,
            "owner_relation": "any",
            "player": "$controller"
        });
        let err = lower_cast_targeted_graveyard_spell(&gy_ctx, as_map(&cast_gy), &[], &mut derivs)
            .unwrap_err();
        assert!(err.message.contains("CastTargetedGraveyardSpell"));

        let rand_ret = json!({
            "op": "return_random_graveyard_cards",
            "actor": "$controller",
            "count": 1,
            "selection": { "schema_version": 1, "subject": "instant or sorcery card", "subtype": null }
        });
        let err = lower_return_random_graveyard_cards(&gy_ctx, as_map(&rand_ret), &[], &mut derivs)
            .unwrap_err();
        assert!(err.message.contains("ReturnRandomGraveyardCards"));

        let grant_play = json!({
            "op": "grant_owned_graveyard_turn_play",
            "player": "$controller",
            "schema_version": 4
        });
        let err =
            lower_grant_owned_graveyard_turn_play(&gy_ctx, as_map(&grant_play), &[], &mut derivs)
                .unwrap_err();
        assert!(err.message.contains("GrantOwnedGraveyardTurnPlay"));

        let land_prefix = json!({
            "op": "opponent_land_prefix_to_graveyard",
            "controller": "$controller",
            "land_count": 4,
            "schema_version": 2,
            "target_player": "$context.target"
        });
        let err = lower_opponent_land_prefix_to_graveyard(
            &gy_ctx,
            as_map(&land_prefix),
            &[],
            &mut derivs,
        )
        .unwrap_err();
        assert!(err.message.contains("LibraryInstruction"));

        let cmd_ret = json!({
            "op": "choose_objects",
            "own_commander_return": { "schema_version": 1 },
            "player": "$controller"
        });
        let err =
            lower_own_commander_return(&gy_ctx, as_map(&cmd_ret), &[], &mut derivs).unwrap_err();
        assert!(err.message.contains("ReturnOwnCommanderToHand"));

        let each_gy = json!({
            "op": "choose_option",
            "each_graveyard_return_version": 2,
            "player": "$controller"
        });
        let err =
            lower_each_graveyard_return(&gy_ctx, as_map(&each_gy), &[], &mut derivs).unwrap_err();
        assert!(err.message.contains("ChooseAnyGraveyardCardToBattlefield"));
    }

    #[test]
    fn entry_return_payment_and_existing_admissions() {
        let (bf_rec, bf_prog) = make_ctx("permanent.enter.self", "battlefield", vec![]);
        let bf_ctx = LoweringContext::new(&bf_rec, &bf_prog, 6)
            .for_ability(&bf_prog.abilities[0])
            .unwrap();
        let mut derivs = Vec::new();
        let djinn = json!({
            "entry_return_payment_version": 1,
            "op": "choose_option",
            "options": [
                { "id": "return", "label": "Return permanent(s)" },
                { "id": "sacrifice", "label": "Sacrifice this permanent" }
            ],
            "player": "$controller",
            "prompt": "Return the required permanent(s) or sacrifice this permanent?",
            "then_by_choice": {
                "return": [{
                    "actor": "$controller",
                    "count": 1,
                    "fallback_effects": [{ "card": "$source.zone_object", "op": "sacrifice_if_present" }],
                    "op": "choose_cards_apnap",
                    "players": ["$controller"],
                    "predicate": {
                        "colors_all": [],
                        "colors_any": [],
                        "controller": null,
                        "exclude_ref": null,
                        "excluded_types": [],
                        "include_phased_out": false,
                        "keywords_all": [],
                        "known_to_actor": null,
                        "owner": null,
                        "subtypes_all": ["island"],
                        "supertypes_all": [],
                        "tapped": false,
                        "token": null,
                        "types_all": ["land"],
                        "types_any": [],
                        "zones": ["battlefield"]
                    },
                    "prompt": "Choose the required permanent(s) to return.",
                    "require_full_count": true,
                    "then": "return_owner_hand",
                    "zone": "battlefield"
                }],
                "sacrifice": [{ "card": "$source.zone_object", "op": "sacrifice_if_present" }]
            }
        });
        let op = lower_entry_return_payment(&bf_ctx, as_map(&djinn), &[], &mut derivs).unwrap();
        assert!(op.validate().is_ok());
        assert!(matches!(
            op,
            Operation::OfferOptionalPayment {
                payer: RecipientRef::Controller,
                cost: OptionalPaymentCost::ReturnToOwnerHand { amount: 1, .. },
                mandatory: false,
                then_body,
                else_body,
            } if then_body.is_empty() && else_body == vec![Operation::SacrificeSource]
        ));

        let (gy_rec, gy_prog) = make_ctx("permanent.graveyard.self", "battlefield", vec![]);
        let gy_ctx = LoweringContext::new(&gy_rec, &gy_prog, 6)
            .for_ability(&gy_prog.abilities[0])
            .unwrap();
        assert!(is_graveyard_self_battlefield_admitted(&gy_ctx));
        assert!(!is_graveyard_self_battlefield_admitted(&bf_ctx));
        assert!(is_controller_graveyard_has_instant_and_sorcery_fact(
            "controller_graveyard_has_instant_and_sorcery"
        ));
        assert!(!is_controller_graveyard_has_instant_and_sorcery_fact(
            "other_fact"
        ));

        let esc = json!({
            "event": "cast.cost",
            "exile_other_cards": 3,
            "handler_id": GRANTED_ESCAPE_HANDLER_ID,
            "requires_complete_card_program": true,
            "schema_version": 1
        });
        assert!(
            validate_source_granted_escape_gap(as_map(&esc))
                .unwrap_err()
                .message
                .contains("Escape")
        );
    }

    #[test]
    fn w8_reanimate_and_graveyard_hand_wiring() {
        let (rec, prog) = make_ctx("resolve", "stack", vec![]);
        let ctx = LoweringContext::new(&rec, &prog, 6)
            .for_ability(&prog.abilities[0])
            .unwrap();
        let v5_ctx = LoweringContext::new(&rec, &prog, 5)
            .for_ability(&prog.abilities[0])
            .unwrap();
        let mut derivs = Vec::new();

        // W8F: strictly lossless V6 return_graveyard_card_to_owner_hand -> ReturnToHand.
        let ret_plain = json!({
            "op": "return_graveyard_card_to_owner_hand",
            "card": "$target.0"
        });
        assert_eq!(
            lower_return_graveyard_card_to_owner_hand_w8(
                &ctx,
                as_map(&ret_plain),
                &[any_gy_creature()],
                &mut derivs
            )
            .unwrap(),
            Operation::ReturnToHand { target: 0 }
        );
        let ret_v3 = json!({
            "op": "return_graveyard_card_to_owner_hand",
            "card": "$target.0",
            "schema_version": 3
        });
        assert_eq!(
            lower_return_graveyard_card_to_owner_hand_w8(
                &ctx,
                as_map(&ret_v3),
                &[own_gy_creature()],
                &mut derivs
            )
            .unwrap(),
            Operation::ReturnToHand { target: 0 }
        );
        assert!(
            lower_return_graveyard_card_to_owner_hand_w8(
                &v5_ctx,
                as_map(&ret_plain),
                &[own_gy_creature()],
                &mut derivs
            )
            .is_err()
        );

        // W8F fail-closed shapes for return_graveyard_card_to_owner_hand.
        let ret_draw = json!({
            "op": "return_graveyard_card_to_owner_hand",
            "card": "$target.0",
            "graveyard_return_subtype_draw": { "schema_version": 115, "subtype": "zombie" }
        });
        assert!(
            lower_return_graveyard_card_to_owner_hand_w8(
                &ctx,
                as_map(&ret_draw),
                &[own_gy_creature()],
                &mut derivs
            )
            .unwrap_err()
            .message
            .contains("graveyard_return_subtype_draw")
        );

        // W8E: reanimate followup, death enchantment, attachment_return, reattachment, LKI.
        let followup = json!({
            "card": "$target.0",
            "controller": "$controller",
            "followup": {
                "departure": "exile",
                "end_step": "controllers_next",
                "haste_duration": "zone_object",
                "power_boost": 0
            },
            "op": "reanimate",
            "schema_version": 4,
            "tapped": false
        });
        assert!(
            lower_reanimate_w7(&ctx, as_map(&followup), &[any_gy_creature()], &mut derivs)
                .unwrap_err()
                .message
                .contains("followup")
        );
        assert!(
            lower_reanimate_w7(
                &v5_ctx,
                as_map(&followup),
                &[any_gy_creature()],
                &mut derivs
            )
            .is_err()
        );

        let lki_counter = json!({
            "card": "$context.card",
            "controller": "$context.owner",
            "entry_counter": "+1/+1",
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "op": "reanimate",
            "schema_version": 2,
            "source": "$stack",
            "tapped": true
        });
        assert!(
            lower_reanimate_w7(&ctx, as_map(&lki_counter), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("DeathReturnWithCounter")
        );

        let enduring = json!({
            "card": "$context.card",
            "controller": "$context.owner",
            "death_enchantment_return_version": 1,
            "entry_counter": null,
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "op": "reanimate",
            "schema_version": 2,
            "source": "$stack",
            "tapped": false
        });
        assert!(
            lower_reanimate_w7(&ctx, as_map(&enduring), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("death_enchantment_return_version")
        );

        let attach_ret = json!({
            "attachment_return": {
                "graveyard_scope": "any",
                "schema_version": 2,
                "timing": "immediate",
                "transformed": false
            },
            "op": "reanimate",
            "phase": "start",
            "schema_version": 7,
            "source": "$attachment_departure.source"
        });
        assert!(
            lower_reanimate_w7(&ctx, as_map(&attach_ret), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("attachment_return")
        );

        let gift = json!({
            "arrivals": "$context.death_battlefield_arrivals",
            "attached_death_reattachment_version": 1,
            "aura": "$context.attachment_departure_source",
            "op": "reanimate",
            "stage": "creature"
        });
        assert!(
            lower_reanimate_w7(&ctx, as_map(&gift), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("attached_death_reattachment_version")
        );

        let linked = json!({
            "aura": "$source",
            "aura_incarnation": "$context.card_object_identity",
            "card": "$target.0",
            "linked_enchantment_entry_version": 1,
            "op": "reanimate_attached_creature_aura"
        });
        assert!(
            lower_linked_aura_reanimate_w8(&ctx, as_map(&linked), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("reanimate_attached_creature_aura")
        );
        assert!(
            lower_linked_aura_reanimate_w8(&v5_ctx, as_map(&linked), &[], &mut derivs).is_err()
        );

        // W8F strict rejection of invalid recycle player/scope & conflicting cast modifiers.
        let bad_recycle = json!({
            "op": "recycle_graveyards_into_libraries",
            "player": "$controller",
            "recycling": { "random_bottom": true, "schema_version": 4, "scope": "target_player" }
        });
        assert!(
            lower_recycle_graveyards_into_libraries(&ctx, as_map(&bad_recycle), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("requires $target.0/target_player")
        );
        let conflict_cast = json!({
            "card": "$target.0",
            "exile_on_graveyard": true,
            "mana_value_maximum": 2,
            "op": "cast_targeted_graveyard_spell",
            "owner_relation": "you",
            "per_opponent_cast": true,
            "player": "$controller"
        });
        assert!(
            lower_cast_targeted_graveyard_spell(&ctx, as_map(&conflict_cast), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("at most one modifier")
        );
    }
}
