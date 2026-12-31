//! Wave 7M (`w7_inst_modal_choice`) — strict lowering helpers and explicit
//! fail-closed classifiers for modal / choice / optional-payment / APNAP
//! instruction blockers (`46` items, `dist = 639`).
//!
//! Zero-compile wave: no `todo!()`, no `unimplemented!()`, no no-ops, no
//! card-name dispatch, and no silent clause dropping. Every accepted shape
//! lowers directly to an existing `Operation` variant and passes `validate()`.
//!
//! // W7_HOOKLIST:
//! // Register in `lowering/mod.rs`:
//! //   mod w7_inst_modal_choice;
//! // Hook into `lowering/instructions.rs` (`OPCODE_TABLE` / fallback paths):
//! //   - `choose_cards_apnap` fallback (when `exclude_ref` present or V6 target-independent discard):
//! //       `super::w7_inst_modal_choice::lower_choose_cards_apnap_w7`
//! //   - `choose_option` wrapper/classifier:
//! //       `super::w7_inst_modal_choice::lower_choose_option_w7`
//! //   - `choose_objects` wrapper/classifier:
//! //       `super::w7_inst_modal_choice::lower_choose_objects_w7`
//! //   - `offer_optional_payment` / `offer_optional_mana_payment` fallback (when `source` / `decline` / `reflexive_program` present):
//! //       `super::w7_inst_modal_choice::lower_offer_optional_payment_w7`
//! //   - `apply_if_public_condition` classifier (for `target_binding`, `condition_target`, kicked target):
//! //       `super::w7_inst_modal_choice::lower_apply_if_public_condition_w7`
//! //   - Explicit fail-closed opcode registrations in `OPCODE_TABLE`:
//! //       ("choose_creature_type", super::w7_inst_modal_choice::lower_unsupported_modal_choice_opcode),
//! //       ("choose_target_basic_land_type", super::w7_inst_modal_choice::lower_unsupported_modal_choice_opcode),
//! //       ("choose_permanents_to_keep_by_type", super::w7_inst_modal_choice::lower_unsupported_modal_choice_opcode),
//! //       ("retarget_stack_item", super::w7_inst_modal_choice::lower_unsupported_modal_choice_opcode),
//! //       ("all_player_turn_rule", super::w7_inst_modal_choice::lower_unsupported_modal_choice_opcode),
//! //       ("public_planar_vote", super::w7_inst_modal_choice::lower_unsupported_modal_choice_opcode),
//! //       ("choose_control_recipient", super::w7_inst_modal_choice::lower_unsupported_modal_choice_opcode),
//! //       ("choose_card_name", super::w7_inst_modal_choice::lower_unsupported_modal_choice_opcode),

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{
    Operation, OptionalPaymentCost, RecipientRef,
};
use _np_rules_native::game::artifacts::instruction_path::InstructionBranch;
use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
use _np_rules_native::game::artifacts::{
    ApnapAction, ApnapSelection, ApnapZone, HandSelection, TokenDefinition,
};
use _np_rules_native::game::state::Zone;

use super::context::{LoweringContext, LoweringResult, err, str_field};
use super::instructions::lower_instruction_with_derivatives;
use super::predicates::lower_object_predicate_ext;
use super::quantities::lower_counter_kind;

fn missing_variant(surface: &str, missing: &str) -> LoweringResult<Operation> {
    Err(err(format!(
        "{surface} requires unimplemented runtime variant {missing}"
    )))
}

fn as_positive_u16(value: &Value) -> Option<u16> {
    let raw = value.as_u64()?;
    let n = u16::try_from(raw).ok()?;
    (n > 0).then_some(n)
}

fn is_source_ref(value: &str) -> bool {
    matches!(value, "$source" | "$source.zone_object")
}

// ============================================================================
// 1. choose_cards_apnap (Demonic Taskmaster exclude_ref + Statute of Denial
//    target-independent V6 discard + explicit fail-closed sub-shapes)
// ============================================================================

const APNAP_ALLOWED_KEYS: &[&str] = &[
    "op",
    "actor",
    "players",
    "zone",
    "predicate",
    "count",
    "then",
    "hidden",
    "prompt",
    "target",
    "exclude_ref",
];

/// Lower V6 `choose_cards_apnap` extensions expressible on existing
/// `Operation::ChooseCardsApnap` and `Operation::SelectFromHand`:
/// - `exclude_ref: "$source.zone_object" | "$source"` maps strictly onto
///   `ObjectPredicate::exclude_source = true` (closes `Demonic Taskmaster`).
/// - Target-independent V6 controller hand discard (`count` in `1..=2`,
///   `hidden: true`, plain `Zone::Hand` predicate) lowers to
///   `Operation::SelectFromHand { instruction: HandSelection::Discard { count } }`
///   even when `targets` is non-empty (closes `Statute of Denial` shape).
/// - All unsupported player selectors (`$context.defending_player`, `$targets`),
///   actions (`library_top`), clash markers (`entry_clash`), and dynamic counts
///   (`alternative_discard_count`, `public_query_effect_amount`) fail closed.
pub(super) fn lower_choose_cards_apnap_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("w7 choose_cards_apnap requires schema version 6+"));
    }
    if str_field(map, "op") != Some("choose_cards_apnap") {
        return Err(err("expected opcode `choose_cards_apnap`"));
    }

    if map.contains_key("entry_clash") {
        return missing_variant("choose_cards_apnap entry_clash", "Operation::Clash");
    }

    for key in map.keys() {
        if !APNAP_ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "choose_cards_apnap has unsupported field `{key}`"
            )));
        }
    }

    if let Some(actor) = map.get("actor") {
        if actor.as_str() != Some("$controller") {
            return Err(err("choose_cards_apnap requires `$controller` actor"));
        }
    }
    if let Some(prompt) = map.get("prompt") {
        if prompt.as_str().is_none_or(|s| s.trim().is_empty()) {
            return Err(err(
                "choose_cards_apnap `prompt` must be a non-empty string",
            ));
        }
    }

    let zone = match str_field(map, "zone") {
        Some("hand") => ApnapZone::Hand,
        Some("battlefield") => ApnapZone::Battlefield,
        Some("graveyard") => ApnapZone::Graveyard,
        Some("exile") => ApnapZone::Exile,
        other => {
            return Err(err(format!(
                "choose_cards_apnap has unsupported zone {other:?}"
            )));
        }
    };

    let action = match str_field(map, "then") {
        Some("discard") => ApnapAction::Discard,
        Some("sacrifice") => ApnapAction::Sacrifice,
        Some("exile") => ApnapAction::Exile,
        Some("return_to_hand" | "return_owner_hand") => ApnapAction::ReturnToHand,
        Some("library_top") => {
            return missing_variant(
                "choose_cards_apnap `then: \"library_top\"`",
                "ApnapAction::PutOnLibraryTop",
            );
        }
        other => {
            return Err(err(format!(
                "choose_cards_apnap has unsupported action {other:?}"
            )));
        }
    };

    let players_val = map
        .get("players")
        .ok_or_else(|| err("choose_cards_apnap missing required field `players`"))?;
    let players = match players_val {
        Value::String(s) if s == "all" => RecipientRef::AllPlayers,
        Value::String(s) if s == "opponents" || s == "other_players" => RecipientRef::Opponents,
        Value::String(s) if s == "$controller" => RecipientRef::Controller,
        Value::String(s) if s == "$targets" => {
            return missing_variant(
                "choose_cards_apnap `players: \"$targets\"`",
                "RecipientRef::MultiTargetPlayers",
            );
        }
        Value::Array(arr) if arr.len() == 1 => match arr[0].as_str() {
            Some("all") => RecipientRef::AllPlayers,
            Some("opponents" | "other_players") => RecipientRef::Opponents,
            Some("$controller") => RecipientRef::Controller,
            Some("$context.previous_controller") => {
                if ctx.current_ability.map(|a| a.event.as_str()) != Some("creature.dies") {
                    return Err(err(
                        "choose_cards_apnap `$context.previous_controller` requires a `creature.dies` trigger event",
                    ));
                }
                RecipientRef::ContextPlayer
            }
            Some("$context.controller") => {
                let event = ctx.current_ability.map(|a| a.event.as_str()).unwrap_or("");
                if event != "spell.cast" {
                    return missing_variant(
                        &format!("choose_cards_apnap `$context.controller` on `{event}`"),
                        "TriggerContext event player binding in context_player",
                    );
                }
                RecipientRef::ContextPlayer
            }
            Some("$target.0") => {
                if targets.len() != 1 {
                    return Err(err(
                        "targeted choose_cards_apnap requires exactly one target",
                    ));
                }
                if let Some(t) = map.get("target") {
                    if t.as_str() != Some("$target.0") {
                        return Err(err("choose_cards_apnap `target` must match `$target.0`"));
                    }
                }
                RecipientRef::AnnouncedTarget { slot: 0 }
            }
            Some("$context.defending_player") => {
                return missing_variant(
                    "choose_cards_apnap `players: [\"$context.defending_player\"]`",
                    "RecipientRef::DefendingPlayer",
                );
            }
            _ => return Err(err("choose_cards_apnap has unsupported player entry")),
        },
        _ => return Err(err("choose_cards_apnap has unsupported `players` selector")),
    };

    let count_val = map
        .get("count")
        .ok_or_else(|| err("choose_cards_apnap missing required field `count`"))?;
    let count = match as_positive_u16(count_val) {
        Some(n) => n,
        None => {
            if let Some(kind) = count_val
                .as_object()
                .and_then(|obj| obj.get("kind"))
                .and_then(Value::as_str)
            {
                return missing_variant(
                    &format!("choose_cards_apnap count kind `{kind}`"),
                    "ApnapSelection.count: AmountExpr",
                );
            }
            return Err(err("choose_cards_apnap `count` must be a positive u16"));
        }
    };

    let hidden = match map.get("hidden") {
        None => false,
        Some(v) => v
            .as_bool()
            .ok_or_else(|| err("choose_cards_apnap `hidden` must be a boolean"))?,
    };

    let exclude_source = match map.get("exclude_ref") {
        None | Some(Value::Null) => None,
        Some(Value::String(s)) if is_source_ref(s) => Some(true),
        Some(Value::String(other)) => {
            return Err(err(format!(
                "choose_cards_apnap `exclude_ref` `{other}` is unsupported (only `$source` / `$source.zone_object`)"
            )));
        }
        Some(_) => {
            return Err(err(
                "choose_cards_apnap `exclude_ref` must be a string or null",
            ));
        }
    };

    let raw_pred = map
        .get("predicate")
        .ok_or_else(|| err("choose_cards_apnap missing required field `predicate`"))?;
    if let Some(pred_excl) = raw_pred
        .as_object()
        .and_then(|obj| obj.get("exclude_ref"))
        .filter(|v| !v.is_null())
    {
        if exclude_source == Some(true) && pred_excl.as_str().is_some_and(is_source_ref) {
            // Consistent duplicate source exclusion.
        } else {
            return Err(err(
                "choose_cards_apnap predicate has conflicting or unsupported `exclude_ref`",
            ));
        }
    }

    let predicate = lower_object_predicate_ext(
        raw_pred,
        Some(&[zone.as_zone()]),
        None,
        exclude_source,
        ctx.schema_version,
        true,
        true,
        true,
    )?;

    // Target-independent V6 controller hand discard may follow a targeted
    // instruction in the same ability (e.g. Statute of Denial).
    let hand_only = ObjectPredicate {
        zones: vec![Zone::Hand],
        ..ObjectPredicate::default()
    };
    if !targets.is_empty()
        && players == RecipientRef::Controller
        && zone == ApnapZone::Hand
        && action == ApnapAction::Discard
        && hidden
        && exclude_source.is_none()
        && !map.contains_key("target")
        && predicate == hand_only
        && matches!(count, 1 | 2)
    {
        return Ok(Operation::SelectFromHand {
            instruction: HandSelection::Discard { count },
        });
    }

    // Target-independent battlefield sacrifice may share an ability with a
    // separate targeted instruction (e.g. Lord of Tresserhorn, Witch of the Moors).
    let target_independent_battlefield_sac = !map.contains_key("target")
        && matches!(
            players,
            RecipientRef::Controller | RecipientRef::Opponents | RecipientRef::AllPlayers
        )
        && zone == ApnapZone::Battlefield
        && action == ApnapAction::Sacrifice
        && !hidden;
    if players != (RecipientRef::AnnouncedTarget { slot: 0 })
        && !targets.is_empty()
        && !target_independent_battlefield_sac
    {
        return Err(err("untargeted choose_cards_apnap does not accept targets"));
    }

    let selection = ApnapSelection {
        players,
        zone,
        predicate,
        count,
        minimum: None,
        hidden,
        action,
    };
    selection
        .validate()
        .map_err(|_| err("choose_cards_apnap failed ApnapSelection::validate"))?;
    Ok(Operation::ChooseCardsApnap { selection })
}

// ============================================================================
// 2. choose_option & choose_objects strict marker classifiers
// ============================================================================

/// Wrapper around `super::choose_option::lower_choose_option` that reports
/// exact missing runtime variants for known marker subsystems in Wave 7M.
pub(super) fn lower_choose_option_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("venture") {
        return missing_variant("choose_option `venture`", "Operation::VentureIntoDungeon");
    }
    if map.contains_key("take_initiative") {
        return missing_variant(
            "choose_option `take_initiative`",
            "Operation::TakeInitiative",
        );
    }
    if map.contains_key("target_keyword_removal_choice_version") {
        return missing_variant(
            "choose_option `target_keyword_removal_choice_version`",
            "Modifier::remove_keywords",
        );
    }
    if map.contains_key("chosen_card_type_target_protection_version") {
        return missing_variant(
            "choose_option `chosen_card_type_target_protection_version`",
            "Keyword::ProtectionFromCardType",
        );
    }
    if let Some(target_str) = str_field(map, "target") {
        if target_str != "$target.0" {
            return missing_variant(
                &format!("choose_option target `{target_str}`"),
                "Operation::ChooseOption target-group slot binding",
            );
        }
    }
    super::choose_option::lower_choose_option(ctx, map, targets, derivatives)
}

/// Wrapper around `super::choose_option::lower_controlled_return` that reports
/// exact missing runtime variants for known `choose_objects` marker subsystems.
pub(super) fn lower_choose_objects_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("cast_snapshot") || map.contains_key("ripple") {
        return missing_variant(
            "choose_objects `ripple`/`cast_snapshot`",
            "Operation::Ripple",
        );
    }
    if map.contains_key("returned_permanent_land_payment") || map.contains_key("player") {
        return missing_variant(
            "choose_objects `returned_permanent_land_payment`",
            "Operation::ChainOfVaporCopy",
        );
    }
    if map.contains_key("binding_id") || map.contains_key("linked_death_upkeep_return") {
        return missing_variant(
            "choose_objects `linked_death_upkeep_return`",
            "Operation::ChooseLinkedExiledReturn",
        );
    }
    if map.contains_key("empower_jace") {
        return missing_variant(
            "choose_objects `empower_jace`",
            "Operation::EmpowerPlaneswalkerToken",
        );
    }
    if map.contains_key("landfall_resolution_ordinal") {
        return missing_variant(
            "choose_objects `landfall_resolution_ordinal`",
            "TriggerOrdinal::LandfallOrdinal",
        );
    }
    super::choose_option::lower_controlled_return(ctx, map, targets, derivatives)
}

// ============================================================================
// 3. offer_optional_payment / offer_optional_mana_payment with `source`/`decline`
// ============================================================================

const OPTIONAL_PAYMENT_W7_ALLOWED_KEYS: &[&str] = &[
    "op",
    "player",
    "payment",
    "cost",
    "source",
    "decline",
    "effects",
    "then_body",
    "else_body",
    "else_effects",
    "declined_effects",
    "reflexive_program",
    "schema_version",
    "kind",
    "reason",
    "role",
];

fn source_battlefield_predicate() -> ObjectPredicate {
    ObjectPredicate {
        zones: vec![Zone::Battlefield],
        is_source: true,
        ..ObjectPredicate::default()
    }
}

fn parse_optional_payment_cost_w7(
    payment_map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<OptionalPaymentCost> {
    let kind = str_field(payment_map, "kind")
        .ok_or_else(|| err("offer_optional_payment `payment.kind` must be a string"))?;
    if kind == "mana" {
        return Err(err(
            "offer_optional_payment does not accept `kind: \"mana\"`",
        ));
    }
    if let Some(reqs) = payment_map.get("requirements") {
        if !reqs.is_null() {
            return Err(err(
                "offer_optional_payment non-mana `payment.requirements` must be null",
            ));
        }
    }
    match kind {
        "sacrifice_source" | "source_sacrifice" => Ok(OptionalPaymentCost::SacrificeSource),
        "pay_life" | "life" => {
            let amount = payment_map
                .get("amount")
                .and_then(as_positive_u16)
                .ok_or_else(|| err("offer_optional_payment life `amount` must be positive u16"))?;
            Ok(OptionalPaymentCost::PayLife { amount })
        }
        "energy" | "pay_energy" => {
            let amount = payment_map
                .get("amount")
                .and_then(as_positive_u16)
                .ok_or_else(|| {
                    err("offer_optional_payment energy `amount` must be positive u16")
                })?;
            Ok(OptionalPaymentCost::PayEnergy { amount })
        }
        "remove_source_counter" => {
            let name = str_field(payment_map, "counter")
                .or_else(|| str_field(payment_map, "counter_name"))
                .ok_or_else(|| err("remove_source_counter requires string `counter`"))?;
            let counter = lower_counter_kind(name, schema_version)?;
            let amount = payment_map
                .get("amount")
                .and_then(as_positive_u16)
                .ok_or_else(|| err("remove_source_counter `amount` must be positive u16"))?;
            Ok(OptionalPaymentCost::RemoveSourceCounter { counter, amount })
        }
        "discard"
        | "sacrifice"
        | "exile_from_graveyard"
        | "exile"
        | "tap"
        | "blight"
        | "return_to_owner_hand"
        | "return_owner_hand" => {
            let amount = payment_map
                .get("amount")
                .and_then(as_positive_u16)
                .ok_or_else(|| err("offer_optional_payment `amount` must be positive u16"))?;
            let raw_pred = payment_map
                .get("predicate")
                .ok_or_else(|| err("offer_optional_payment requires `predicate`"))?;
            let zones = if matches!(kind, "exile" | "exile_from_graveyard") {
                let z = raw_pred
                    .as_object()
                    .and_then(|p| p.get("zones"))
                    .and_then(Value::as_array);
                let is_gy = z
                    .map(|arr| arr.len() == 1 && arr[0].as_str() == Some("graveyard"))
                    .unwrap_or(false);
                if !is_gy {
                    return Err(err(
                        "offer_optional_payment `exile` requires predicate.zones == [\"graveyard\"]",
                    ));
                }
                Some(&[Zone::Graveyard][..])
            } else {
                None
            };
            let predicate = lower_object_predicate_ext(
                raw_pred,
                zones,
                None,
                None,
                schema_version,
                true,
                true,
                true,
            )?;
            let cost = match kind {
                "discard" => OptionalPaymentCost::Discard { predicate, amount },
                "sacrifice" => OptionalPaymentCost::Sacrifice { predicate, amount },
                "exile" | "exile_from_graveyard" => {
                    OptionalPaymentCost::ExileFromGraveyard { predicate, amount }
                }
                "tap" => OptionalPaymentCost::Tap { predicate, amount },
                "blight" => OptionalPaymentCost::Blight { predicate, amount },
                "return_to_owner_hand" | "return_owner_hand" => {
                    OptionalPaymentCost::ReturnToOwnerHand { predicate, amount }
                }
                _ => unreachable!(),
            };
            Ok(cost)
        }
        other => Err(err(format!(
            "offer_optional_payment has unsupported payment kind `{other}`"
        ))),
    }
}

/// Lower non-mana `offer_optional_payment` / `offer_optional_mana_payment`
/// extended with `source: "$source.zone_object"` and `decline: "sacrifice" | "tap"`.
///
/// Fails closed when:
/// - `reflexive_program` is malformed, has unknown fields, or carries unsupported target schemas.
/// - `then_body` would be empty without a `reflexive_program` (current
///   `Operation::OfferOptionalPayment::validate()` forbids empty `then_body`,
///   e.g. `Rotting Giant` / `Sangrophage` maintenance).
pub(super) fn lower_offer_optional_payment_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("offer_optional_payment requires schema version 6+"));
    }
    for key in map.keys() {
        if !OPTIONAL_PAYMENT_W7_ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "offer_optional_payment has unsupported field `{key}`"
            )));
        }
    }

    let payer = match str_field(map, "player") {
        Some("$controller") => RecipientRef::Controller,
        Some("$target.current_controller.0") if targets.len() == 1 => {
            RecipientRef::TargetController { slot: 0 }
        }
        Some("$target.0") if targets.len() == 1 => RecipientRef::AnnouncedTarget { slot: 0 },
        other => {
            return Err(err(format!(
                "offer_optional_payment has unsupported player {other:?}"
            )));
        }
    };

    if let Some(source_val) = map.get("source") {
        if !source_val.as_str().is_some_and(is_source_ref) {
            return Err(err(
                "offer_optional_payment `source` must be `$source` or `$source.zone_object`",
            ));
        }
    }

    let payment_obj = map
        .get("payment")
        .or_else(|| map.get("cost"))
        .and_then(Value::as_object)
        .ok_or_else(|| err("offer_optional_payment requires a `payment` or `cost` object"))?;
    if map.contains_key("payment") && map.contains_key("cost") {
        return Err(err(
            "offer_optional_payment accepts at most one of `payment` or `cost`",
        ));
    }
    let cost = parse_optional_payment_cost_w7(payment_obj, ctx.schema_version)?;
    cost.validate()
        .map_err(|e| err(format!("invalid optional payment cost: {}", e.detail)))?;

    let reflexive_op = if let Some(reflexive_val) = map.get("reflexive_program") {
        let reflexive_map = reflexive_val
            .as_object()
            .ok_or_else(|| err("offer_optional_payment `reflexive_program` must be an object"))?;
        Some(parse_reflexive_program_v4(
            ctx,
            reflexive_map,
            targets,
            derivatives,
        )?)
    } else {
        None
    };

    let mut then_body = match (map.get("effects"), map.get("then_body")) {
        (Some(a), None) | (None, Some(a)) => {
            let then_items = a
                .as_array()
                .ok_or_else(|| err("offer_optional_payment body must be an array"))?;
            if then_items.is_empty() && reflexive_op.is_none() {
                return missing_variant(
                    "offer_optional_payment with empty then_body",
                    "Operation::OfferOptionalPayment allowing empty then_body",
                );
            }
            let mut body =
                Vec::with_capacity(then_items.len() + usize::from(reflexive_op.is_some()));
            for (idx, item) in then_items.iter().enumerate() {
                let child_ctx = ctx.with_instruction_child(InstructionBranch::Then, idx);
                body.push(lower_instruction_with_derivatives(
                    &child_ctx,
                    item,
                    targets,
                    derivatives,
                )?);
            }
            body
        }
        (None, None) if reflexive_op.is_some() => Vec::with_capacity(1),
        (None, None) if map.contains_key("source") => {
            return missing_variant(
                "offer_optional_payment source maintenance (empty then_body)",
                "Operation::OfferOptionalPayment allowing empty then_body",
            );
        }
        _ => {
            return Err(err(
                "offer_optional_payment requires exactly one of `effects` or `then_body`",
            ));
        }
    };
    if let Some(op) = reflexive_op {
        then_body.push(op);
    }

    let explicit_else_count = usize::from(map.contains_key("decline"))
        + usize::from(map.contains_key("else_body"))
        + usize::from(map.contains_key("else_effects"))
        + usize::from(map.contains_key("declined_effects"));
    if explicit_else_count > 1 {
        return Err(err(
            "offer_optional_payment accepts at most one decline/else clause",
        ));
    }

    let else_body = if let Some(decline_val) = map.get("decline") {
        if !map
            .get("source")
            .and_then(Value::as_str)
            .is_some_and(is_source_ref)
        {
            return Err(err(
                "offer_optional_payment `decline` requires `source: \"$source.zone_object\"`",
            ));
        }
        match decline_val.as_str() {
            Some("sacrifice") => vec![Operation::SacrificeSource],
            Some("tap") => vec![Operation::SetPublicTapState {
                predicate: source_battlefield_predicate(),
                tapped: true,
                exclude_source: false,
                target_player: None,
            }],
            other => {
                return Err(err(format!(
                    "offer_optional_payment has unsupported `decline` action {other:?}"
                )));
            }
        }
    } else if let Some(else_val) = map
        .get("else_body")
        .or_else(|| map.get("else_effects"))
        .or_else(|| map.get("declined_effects"))
    {
        let items = else_val
            .as_array()
            .ok_or_else(|| err("offer_optional_payment else body must be an array"))?;
        let mut body = Vec::with_capacity(items.len());
        for (idx, item) in items.iter().enumerate() {
            let child_ctx = ctx.with_instruction_child(InstructionBranch::Else, idx);
            body.push(lower_instruction_with_derivatives(
                &child_ctx,
                item,
                targets,
                derivatives,
            )?);
        }
        body
    } else {
        Vec::new()
    };

    let op = Operation::OfferOptionalPayment {
        payer,
        cost,
        mandatory: false,
        then_body,
        else_body,
    };
    op.validate()
        .map_err(|_| err("offer_optional_payment failed Operation::validate"))?;
    Ok(op)
}

const REFLEXIVE_PROGRAM_V4_ALLOWED_KEYS: &[&str] = &[
    "kind",
    "schema_version",
    "controller",
    "effects",
    "body",
    "target_schema",
    "targets",
    "target_schema_present",
    "paid_x_binding",
    "mechanic_ids",
    "payment_kind",
];

const REFLEXIVE_PAYMENT_KINDS: &[&str] = &[
    "mana",
    "sacrifice",
    "sacrifice_source",
    "source_sacrifice",
    "discard",
    "pay_life",
    "life",
    "energy",
    "pay_energy",
    "tap",
    "exile",
    "exile_from_graveyard",
    "blight",
    "remove_source_counter",
    "return_to_owner_hand",
    "return_owner_hand",
];

/// Strict parser for v4 `reflexive_program` payloads (CR 603.12)
/// targeting `Operation::ReflexiveTrigger`.
pub(super) fn parse_reflexive_program_v4(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("reflexive_program requires schema version 6+"));
    }
    for key in map.keys() {
        if !REFLEXIVE_PROGRAM_V4_ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "reflexive_program has unsupported field `{key}`"
            )));
        }
    }
    if let Some(kind_val) = map.get("kind") {
        if kind_val.as_str() != Some("reflexive_trigger_program") {
            return Err(err(
                "reflexive_program `kind` must be `\"reflexive_trigger_program\"`",
            ));
        }
    }
    if let Some(ver_val) = map.get("schema_version") {
        let Some(ver) = ver_val.as_u64() else {
            return Err(err(
                "reflexive_program `schema_version` must be a positive integer",
            ));
        };
        if !(1..=4).contains(&ver) {
            return Err(err(format!(
                "reflexive_program `schema_version` {ver} is unsupported (expected 1..=4)"
            )));
        }
    }
    if let Some(pk_val) = map.get("payment_kind") {
        let Some(pk) = pk_val.as_str() else {
            return Err(err("reflexive_program `payment_kind` must be a string"));
        };
        if !REFLEXIVE_PAYMENT_KINDS.contains(&pk) {
            return Err(err(format!(
                "reflexive_program has unsupported `payment_kind` `{pk}`"
            )));
        }
    }

    let controller = match map.get("controller") {
        None => RecipientRef::Controller,
        Some(v) => match v.as_str() {
            Some("$controller") => RecipientRef::Controller,
            Some("$target.current_controller.0") if targets.len() == 1 => {
                RecipientRef::TargetController { slot: 0 }
            }
            Some("$target.0") if targets.len() == 1 => RecipientRef::AnnouncedTarget { slot: 0 },
            other => {
                return Err(err(format!(
                    "reflexive_program has unsupported `controller` {other:?}"
                )));
            }
        },
    };

    let target_schema_present = match map.get("target_schema_present") {
        None => false,
        Some(v) => v
            .as_bool()
            .ok_or_else(|| err("reflexive_program `target_schema_present` must be a boolean"))?,
    };
    if let Some(ts) = map.get("target_schema") {
        if !ts.is_null() {
            return Err(err(
                "reflexive_program non-null `target_schema` is not yet representable on Operation::ReflexiveTrigger",
            ));
        }
    }
    if let Some(t) = map.get("targets") {
        if !t.is_null() && !t.as_array().is_some_and(Vec::is_empty) {
            return Err(err(
                "reflexive_program non-empty `targets` is not yet representable on Operation::ReflexiveTrigger",
            ));
        }
    }

    let paid_x_binding = match map.get("paid_x_binding") {
        None => false,
        Some(v) => v
            .as_bool()
            .ok_or_else(|| err("reflexive_program `paid_x_binding` must be a boolean"))?,
    };

    let mechanic_ids = match map.get("mechanic_ids") {
        None => Vec::new(),
        Some(v) => {
            let items = v
                .as_array()
                .ok_or_else(|| err("reflexive_program `mechanic_ids` must be an array"))?;
            let mut ids = Vec::with_capacity(items.len());
            for item in items {
                let Some(s) = item.as_str() else {
                    return Err(err(
                        "reflexive_program `mechanic_ids` entries must be strings",
                    ));
                };
                if s.is_empty() || s.trim() != s {
                    return Err(err(
                        "reflexive_program `mechanic_ids` entries must be non-empty and trimmed",
                    ));
                }
                if ids.iter().any(|existing: &String| existing == s) {
                    return Err(err(format!(
                        "reflexive_program `mechanic_ids` contains duplicate `{s}`"
                    )));
                }
                ids.push(s.to_string());
            }
            ids
        }
    };

    let body_items = match (map.get("effects"), map.get("body")) {
        (Some(a), None) | (None, Some(a)) => a
            .as_array()
            .ok_or_else(|| err("reflexive_program body must be an array"))?,
        _ => {
            return Err(err(
                "reflexive_program requires exactly one of `effects` or `body`",
            ));
        }
    };
    if body_items.is_empty() {
        return Err(err("reflexive_program requires a non-empty `effects`/`body`"));
    }

    let mut body = Vec::with_capacity(body_items.len());
    for (idx, item) in body_items.iter().enumerate() {
        let child_ctx = ctx.with_instruction_child(InstructionBranch::Then, idx);
        body.push(lower_instruction_with_derivatives(
            &child_ctx,
            item,
            targets,
            derivatives,
        )?);
    }

    let op = Operation::ReflexiveTrigger {
        controller,
        target_schema_present,
        body,
        paid_x_binding,
        mechanic_ids,
    };
    op.validate()
        .map_err(|_| err("reflexive_program failed Operation::validate"))?;
    Ok(op)
}

// ============================================================================
// 4. apply_if_public_condition & unsupported opcodes fail-closed classifiers
// ============================================================================

/// Explicit fail-closed classifier for `apply_if_public_condition` extensions
/// not yet representable on `EffectCondition::PublicCondition`.
pub(super) fn lower_apply_if_public_condition_w7(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("target_binding") {
        return missing_variant(
            "apply_if_public_condition `target_binding`",
            "EffectCondition::TargetBindingCondition",
        );
    }
    if map.contains_key("condition_target") {
        return missing_variant(
            "apply_if_public_condition `condition_target`",
            "EffectCondition::ConditionTargetPredicate",
        );
    }
    Err(err(
        "apply_if_public_condition unsupported sub-shape in w7_inst_modal_choice",
    ))
}

/// Explicit fail-closed handler for unsupported Wave 7M opcodes with exact
/// missing runtime variant diagnostics.
pub(super) fn lower_unsupported_modal_choice_opcode(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match str_field(map, "op") {
        Some("choose_creature_type") => super::w8_inst_emblems_choice::lower_choose_creature_type(
            ctx,
            map,
            targets,
            derivatives,
        ),
        Some("choose_target_basic_land_type") => missing_variant(
            "choose_target_basic_land_type",
            "Operation::ChooseBasicLandType",
        ),
        Some("choose_permanents_to_keep_by_type") => missing_variant(
            "choose_permanents_to_keep_by_type",
            "Operation::ChoosePermanentsToKeepByType",
        ),
        Some("retarget_stack_item") => {
            missing_variant("retarget_stack_item", "Operation::RetargetStackItem")
        }
        Some("all_player_turn_rule") => {
            missing_variant("all_player_turn_rule", "Operation::ApplyAllPlayerTurnRule")
        }
        Some("public_planar_vote") => {
            missing_variant("public_planar_vote", "Operation::PublicPlanarVote")
        }
        Some("choose_control_recipient") => missing_variant(
            "choose_control_recipient",
            "Operation::ChooseControlRecipient",
        ),
        Some("choose_card_name") => {
            missing_variant("choose_card_name", "Operation::ChooseCardName")
        }
        other => Err(err(format!(
            "unsupported modal/choice instruction opcode {other:?}"
        ))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use _np_rules_native::game::artifacts::CardType;
    use serde_json::json;

    fn make_ctx_data(event: &str, zone: &str, caps: Vec<&str>) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("w7:{event}:front:n1"),
            ability_id: format!("w7:{event}:front:n1"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: caps.into_iter().map(str::to_string).collect(),
            coverage: vec!["generated_oracle_ir".to_string()],
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "w7-card-1".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: if event == "resolve" {
                "Instant"
            } else {
                "Creature"
            }
            .to_string(),
            mana_cost: Some("{1}{B}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "w7-card-1".to_string(),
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

    fn as_map(value: &Value) -> &Map<String, Value> {
        value.as_object().expect("fixture must be JSON object")
    }

    #[test]
    fn lowers_choose_cards_apnap_exclude_source_ref() {
        let (record, program) = make_ctx_data("upkeep", "battlefield", vec![]);
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let mut derivatives = Vec::new();
        let inst = json!({
            "op": "choose_cards_apnap",
            "actor": "$controller",
            "players": ["$controller"],
            "zone": "battlefield",
            "count": 1,
            "exclude_ref": "$source.zone_object",
            "then": "sacrifice",
            "prompt": "Choose a creature other than this creature to sacrifice.",
            "predicate": {
                "zones": ["battlefield"],
                "types_all": ["creature"],
                "exclude_ref": null
            }
        });
        let op = lower_choose_cards_apnap_w7(&ctx, as_map(&inst), &[], &mut derivatives).unwrap();
        assert_eq!(
            op,
            Operation::ChooseCardsApnap {
                selection: ApnapSelection {
                    players: RecipientRef::Controller,
                    zone: ApnapZone::Battlefield,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        exclude_source: true,
                        ..ObjectPredicate::default()
                    },
                    count: 1,
                    minimum: None,
                    hidden: false,
                    action: ApnapAction::Sacrifice,
                }
            }
        );
    }

    #[test]
    fn rejects_invalid_choose_cards_apnap_variants() {
        let (record, program) = make_ctx_data("attack", "battlefield", vec![]);
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let mut derivatives = Vec::new();

        // Unsupported non-source exclude_ref.
        let bad_excl = json!({
            "op": "choose_cards_apnap",
            "players": ["$controller"],
            "zone": "battlefield",
            "count": 1,
            "exclude_ref": "$target.0",
            "then": "sacrifice",
            "predicate": { "zones": ["battlefield"], "types_all": ["creature"] }
        });
        assert!(
            lower_choose_cards_apnap_w7(&ctx, as_map(&bad_excl), &[], &mut derivatives).is_err()
        );

        // Defending player selector fails closed.
        let defending = json!({
            "op": "choose_cards_apnap",
            "players": ["$context.defending_player"],
            "zone": "battlefield",
            "count": 1,
            "then": "sacrifice",
            "predicate": { "zones": ["battlefield"], "types_all": ["artifact"] }
        });
        let err_msg = lower_choose_cards_apnap_w7(&ctx, as_map(&defending), &[], &mut derivatives)
            .unwrap_err()
            .message;
        assert!(err_msg.contains("DefendingPlayer"));

        // library_top fails closed.
        let lib_top = json!({
            "op": "choose_cards_apnap",
            "players": ["$controller"],
            "zone": "hand",
            "count": 1,
            "then": "library_top",
            "predicate": { "zones": ["hand"] }
        });
        assert!(
            lower_choose_cards_apnap_w7(&ctx, as_map(&lib_top), &[], &mut derivatives).is_err()
        );

        // entry_clash fails closed.
        let clash = json!({
            "op": "choose_cards_apnap",
            "entry_clash": 1,
            "if_win": "source_counter",
            "player": "$controller"
        });
        assert!(lower_choose_cards_apnap_w7(&ctx, as_map(&clash), &[], &mut derivatives).is_err());

        // Dynamic count fails closed.
        let dyn_count = json!({
            "op": "choose_cards_apnap",
            "players": ["$controller"],
            "zone": "hand",
            "count": { "kind": "alternative_discard_count", "fallback_count": 2 },
            "hidden": true,
            "then": "discard",
            "predicate": { "zones": ["hand"] }
        });
        assert!(
            lower_choose_cards_apnap_w7(&ctx, as_map(&dyn_count), &[], &mut derivatives).is_err()
        );
    }

    #[test]
    fn lowers_statute_style_target_independent_hand_discard_and_rejects_adjacent() {
        let (record, program) = make_ctx_data("resolve", "stack", vec![]);
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let targets = [TargetRequirement::StackSpell {
            exclude_self: true,
            predicate: None,
        }];
        let mut derivatives = Vec::new();

        let accept = json!({
            "op": "choose_cards_apnap",
            "actor": "$controller",
            "players": ["$controller"],
            "zone": "hand",
            "count": 1,
            "hidden": true,
            "then": "discard",
            "prompt": "Choose a card to discard.",
            "predicate": { "zones": ["hand"] }
        });
        assert_eq!(
            lower_choose_cards_apnap_w7(&ctx, as_map(&accept), &targets, &mut derivatives).unwrap(),
            Operation::SelectFromHand {
                instruction: HandSelection::Discard { count: 1 }
            }
        );

        let reject_count = json!({
            "op": "choose_cards_apnap",
            "actor": "$controller",
            "players": ["$controller"],
            "zone": "hand",
            "count": 3,
            "hidden": true,
            "then": "discard",
            "prompt": "Choose 3 cards to discard.",
            "predicate": { "zones": ["hand"] }
        });
        assert!(
            lower_choose_cards_apnap_w7(&ctx, as_map(&reject_count), &targets, &mut derivatives)
                .is_err()
        );
    }

    #[test]
    fn lowers_other_players_context_players_and_target_independent_battlefield_sacrifice() {
        let mut derivatives = Vec::new();

        // other_players -> Opponents (Grave Pact / Shattergang Brothers shape in FFA Commander).
        let (record, program) = make_ctx_data("creature.dies", "battlefield", vec![]);
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let grave_pact = json!({
            "op": "choose_cards_apnap",
            "actor": "$controller",
            "players": "other_players",
            "zone": "battlefield",
            "count": 1,
            "then": "sacrifice",
            "prompt": "Choose the required permanent(s) to sacrifice.",
            "predicate": { "zones": ["battlefield"], "types_all": ["creature"] }
        });
        assert_eq!(
            lower_choose_cards_apnap_w7(&ctx, as_map(&grave_pact), &[], &mut derivatives).unwrap(),
            Operation::ChooseCardsApnap {
                selection: ApnapSelection {
                    players: RecipientRef::Opponents,
                    zone: ApnapZone::Battlefield,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    },
                    count: 1,
                    minimum: None,
                    hidden: false,
                    action: ApnapAction::Sacrifice,
                }
            }
        );

        // $context.previous_controller on creature.dies -> ContextPlayer (Burning Sands shape).
        let prev_ctrl = json!({
            "op": "choose_cards_apnap",
            "actor": "$controller",
            "players": ["$context.previous_controller"],
            "zone": "battlefield",
            "count": 1,
            "then": "sacrifice",
            "prompt": "Choose the required permanent(s) to sacrifice.",
            "predicate": { "zones": ["battlefield"], "types_all": ["land"] }
        });
        assert_eq!(
            lower_choose_cards_apnap_w7(&ctx, as_map(&prev_ctrl), &[], &mut derivatives).unwrap(),
            Operation::ChooseCardsApnap {
                selection: ApnapSelection {
                    players: RecipientRef::ContextPlayer,
                    zone: ApnapZone::Battlefield,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Land],
                        ..ObjectPredicate::default()
                    },
                    count: 1,
                    minimum: None,
                    hidden: false,
                    action: ApnapAction::Sacrifice,
                }
            }
        );

        // $context.previous_controller rejected on non-dies event.
        let (enter_rec, enter_prog) = make_ctx_data("creature.enter", "battlefield", vec![]);
        let enter_ctx = LoweringContext::new(&enter_rec, &enter_prog, 6)
            .for_ability(&enter_prog.abilities[0])
            .unwrap();
        assert!(
            lower_choose_cards_apnap_w7(&enter_ctx, as_map(&prev_ctrl), &[], &mut derivatives)
                .is_err()
        );

        // $context.controller on spell.cast -> ContextPlayer (Oppression shape).
        let (cast_rec, cast_prog) = make_ctx_data("spell.cast", "battlefield", vec![]);
        let cast_ctx = LoweringContext::new(&cast_rec, &cast_prog, 6)
            .for_ability(&cast_prog.abilities[0])
            .unwrap();
        let oppression = json!({
            "op": "choose_cards_apnap",
            "actor": "$controller",
            "players": ["$context.controller"],
            "zone": "hand",
            "count": 1,
            "hidden": true,
            "then": "discard",
            "prompt": "Choose the required card(s) to discard.",
            "predicate": { "zones": ["hand"] }
        });
        assert_eq!(
            lower_choose_cards_apnap_w7(&cast_ctx, as_map(&oppression), &[], &mut derivatives)
                .unwrap(),
            Operation::ChooseCardsApnap {
                selection: ApnapSelection {
                    players: RecipientRef::ContextPlayer,
                    zone: ApnapZone::Hand,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Hand],
                        ..ObjectPredicate::default()
                    },
                    count: 1,
                    minimum: None,
                    hidden: true,
                    action: ApnapAction::Discard,
                }
            }
        );

        // $context.controller fails closed on creature.enter (Tainted Aether shape).
        let tainted = json!({
            "op": "choose_cards_apnap",
            "actor": "$controller",
            "players": ["$context.controller"],
            "zone": "battlefield",
            "count": 1,
            "then": "sacrifice",
            "prompt": "Choose the required permanent(s) to sacrifice.",
            "predicate": { "zones": ["battlefield"], "types_any": ["creature", "land"] }
        });
        assert!(
            lower_choose_cards_apnap_w7(&enter_ctx, as_map(&tainted), &[], &mut derivatives)
                .is_err()
        );

        // Target-independent battlefield sacrifice with sibling target (Lord of Tresserhorn).
        let targets = [TargetRequirement::OpponentPlayer];
        let lord = json!({
            "op": "choose_cards_apnap",
            "actor": "$controller",
            "players": ["$controller"],
            "zone": "battlefield",
            "count": 2,
            "then": "sacrifice",
            "prompt": "Choose the required permanent(s) to sacrifice.",
            "predicate": { "zones": ["battlefield"], "types_all": ["creature"] }
        });
        assert_eq!(
            lower_choose_cards_apnap_w7(&enter_ctx, as_map(&lord), &targets, &mut derivatives)
                .unwrap(),
            Operation::ChooseCardsApnap {
                selection: ApnapSelection {
                    players: RecipientRef::Controller,
                    zone: ApnapZone::Battlefield,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    },
                    count: 2,
                    minimum: None,
                    hidden: false,
                    action: ApnapAction::Sacrifice,
                }
            }
        );
    }

    #[test]
    fn lowers_optional_payment_with_source_decline_and_rejects_empty_then_or_reflexive() {
        let (record, program) = make_ctx_data("upkeep", "battlefield", vec![]);
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let mut derivatives = Vec::new();

        let accept_sac = json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "source": "$source.zone_object",
            "decline": "sacrifice",
            "payment": { "kind": "life", "amount": 2, "predicate": null, "requirements": null, "schema_version": 2 },
            "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
            "schema_version": 3
        });
        assert_eq!(
            lower_offer_optional_payment_w7(&ctx, as_map(&accept_sac), &[], &mut derivatives)
                .unwrap(),
            Operation::OfferOptionalPayment {
                payer: RecipientRef::Controller,
                cost: OptionalPaymentCost::PayLife { amount: 2 },
                mandatory: false,
                then_body: vec![Operation::Draw { amount: 1 }],
                else_body: vec![Operation::SacrificeSource],
            }
        );

        let accept_tap = json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "source": "$source.zone_object",
            "decline": "tap",
            "payment": { "kind": "life", "amount": 2, "predicate": null, "requirements": null, "schema_version": 2 },
            "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
            "schema_version": 3
        });
        assert_eq!(
            lower_offer_optional_payment_w7(&ctx, as_map(&accept_tap), &[], &mut derivatives)
                .unwrap(),
            Operation::OfferOptionalPayment {
                payer: RecipientRef::Controller,
                cost: OptionalPaymentCost::PayLife { amount: 2 },
                mandatory: false,
                then_body: vec![Operation::Draw { amount: 1 }],
                else_body: vec![Operation::SetPublicTapState {
                    predicate: source_battlefield_predicate(),
                    tapped: true,
                    exclude_source: false,
                    target_player: None,
                }],
            }
        );

        // Empty then_body (Rotting Giant / Sangrophage) fails closed cleanly.
        let empty_then = json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "source": "$source.zone_object",
            "decline": "tap",
            "payment": { "kind": "life", "amount": 2, "predicate": null, "requirements": null, "schema_version": 2 },
            "schema_version": 3
        });
        assert!(
            lower_offer_optional_payment_w7(&ctx, as_map(&empty_then), &[], &mut derivatives)
                .is_err()
        );

        // Empty reflexive_program fails closed cleanly.
        let reflexive = json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "payment": { "kind": "life", "amount": 2 },
            "reflexive_program": { "kind": "reflexive_trigger_program", "effects": [] }
        });
        let msg = lower_offer_optional_payment_w7(&ctx, as_map(&reflexive), &[], &mut derivatives)
            .unwrap_err()
            .message;
        assert!(msg.contains("reflexive_program"), "got {msg}");
    }

    #[test]
    fn classifiers_fail_closed_with_exact_missing_variants() {
        let (record, program) = make_ctx_data("upkeep", "battlefield", vec![]);
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let mut derivatives = Vec::new();

        for (payload, expected_substr) in [
            (
                json!({"op": "choose_option", "venture": {}}),
                "VentureIntoDungeon",
            ),
            (
                json!({"op": "choose_option", "take_initiative": {}}),
                "TakeInitiative",
            ),
            (
                json!({"op": "choose_option", "target_keyword_removal_choice_version": 1}),
                "remove_keywords",
            ),
            (
                json!({"op": "choose_option", "chosen_card_type_target_protection_version": 1}),
                "ProtectionFromCardType",
            ),
            (
                json!({"op": "choose_option", "target": "$target_group.clause_0.0"}),
                "target-group",
            ),
        ] {
            let msg = lower_choose_option_w7(&ctx, as_map(&payload), &[], &mut derivatives)
                .unwrap_err()
                .message;
            assert!(msg.contains(expected_substr), "got {msg}");
        }

        for (payload, expected_substr) in [
            (
                json!({"op": "choose_objects", "cast_snapshot": "$context.ripple_cast_snapshot"}),
                "Ripple",
            ),
            (
                json!({"op": "choose_objects", "returned_permanent_land_payment": 1}),
                "ChainOfVaporCopy",
            ),
            (
                json!({"op": "choose_objects", "binding_id": "x"}),
                "ChooseLinkedExiledReturn",
            ),
            (
                json!({"op": "choose_objects", "empower_jace": {}}),
                "EmpowerPlaneswalkerToken",
            ),
            (
                json!({"op": "choose_objects", "landfall_resolution_ordinal": 1}),
                "LandfallOrdinal",
            ),
        ] {
            let msg = lower_choose_objects_w7(&ctx, as_map(&payload), &[], &mut derivatives)
                .unwrap_err()
                .message;
            assert!(msg.contains(expected_substr), "got {msg}");
        }

        for opcode in [
            "choose_creature_type",
            "choose_target_basic_land_type",
            "choose_permanents_to_keep_by_type",
            "retarget_stack_item",
            "all_player_turn_rule",
            "public_planar_vote",
            "choose_control_recipient",
            "choose_card_name",
        ] {
            let payload = json!({"op": opcode});
            assert!(
                lower_unsupported_modal_choice_opcode(
                    &ctx,
                    as_map(&payload),
                    &[],
                    &mut derivatives
                )
                .is_err()
            );
        }

        for payload in [
            json!({"op": "apply_if_public_condition", "target_binding": "x"}),
            json!({"op": "apply_if_public_condition", "condition_target": "$target.0"}),
        ] {
            assert!(
                lower_apply_if_public_condition_w7(&ctx, as_map(&payload), &[], &mut derivatives)
                    .is_err()
            );
        }
    }

    #[test]
    fn parses_reflexive_program_v4_corpus_shapes_and_fails_closed() {
        let (record, program) = make_ctx_data("creature.enter", "battlefield", vec![]);
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let mut derivatives = Vec::new();

        // Corpus shapes: mana, sacrifice, discard.
        for payment_kind in ["mana", "sacrifice", "discard"] {
            let payload = json!({
                "kind": "reflexive_trigger_program",
                "schema_version": 4,
                "payment_kind": payment_kind,
                "controller": "$controller",
                "paid_x_binding": payment_kind == "mana",
                "mechanic_ids": ["reflexive_trigger"],
                "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }]
            });
            assert_eq!(
                parse_reflexive_program_v4(&ctx, as_map(&payload), &[], &mut derivatives).unwrap(),
                Operation::ReflexiveTrigger {
                    controller: RecipientRef::Controller,
                    target_schema_present: false,
                    body: vec![Operation::Draw { amount: 1 }],
                    paid_x_binding: payment_kind == "mana",
                    mechanic_ids: vec!["reflexive_trigger".to_string()],
                }
            );
        }

        // Empty body fails closed.
        let empty = json!({
            "kind": "reflexive_trigger_program",
            "effects": []
        });
        assert!(parse_reflexive_program_v4(&ctx, as_map(&empty), &[], &mut derivatives).is_err());

        // Unknown field fails closed.
        let unknown = json!({
            "kind": "reflexive_trigger_program",
            "extra_field": true,
            "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }]
        });
        assert!(parse_reflexive_program_v4(&ctx, as_map(&unknown), &[], &mut derivatives).is_err());

        // Non-null target_schema fails closed.
        let with_targets = json!({
            "kind": "reflexive_trigger_program",
            "target_schema": { "slot": 0 },
            "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }]
        });
        assert!(
            parse_reflexive_program_v4(&ctx, as_map(&with_targets), &[], &mut derivatives).is_err()
        );

        // Duplicate mechanic_ids fails closed.
        let dup_mech = json!({
            "kind": "reflexive_trigger_program",
            "mechanic_ids": ["a", "a"],
            "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }]
        });
        assert!(parse_reflexive_program_v4(&ctx, as_map(&dup_mech), &[], &mut derivatives).is_err());

        // Unsupported controller fails closed.
        let bad_ctrl = json!({
            "kind": "reflexive_trigger_program",
            "controller": "$context.defending_player",
            "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }]
        });
        assert!(parse_reflexive_program_v4(&ctx, as_map(&bad_ctrl), &[], &mut derivatives).is_err());
    }

    #[test]
    fn lowers_offer_optional_payment_reflexive_program_and_fails_closed() {
        let (record, program) = make_ctx_data("creature.enter", "battlefield", vec![]);
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let mut derivatives = Vec::new();

        // Valid reflexive_program alone emits Operation::ReflexiveTrigger in then_body; else_body stays empty.
        let reflexive_only = json!({
            "op": "offer_optional_payment",
            "player": "$controller",
            "payment": { "kind": "life", "amount": 2 },
            "reflexive_program": {
                "kind": "reflexive_trigger_program",
                "schema_version": 4,
                "payment_kind": "life",
                "controller": "$controller",
                "paid_x_binding": false,
                "mechanic_ids": ["reflexive_trigger"],
                "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }]
            }
        });
        assert_eq!(
            lower_offer_optional_payment_w7(&ctx, as_map(&reflexive_only), &[], &mut derivatives)
                .unwrap(),
            Operation::OfferOptionalPayment {
                payer: RecipientRef::Controller,
                cost: OptionalPaymentCost::PayLife { amount: 2 },
                mandatory: false,
                then_body: vec![Operation::ReflexiveTrigger {
                    controller: RecipientRef::Controller,
                    target_schema_present: false,
                    body: vec![Operation::Draw { amount: 1 }],
                    paid_x_binding: false,
                    mechanic_ids: vec!["reflexive_trigger".to_string()],
                }],
                else_body: vec![],
            }
        );

        // Valid reflexive_program alongside effects & decline appends ReflexiveTrigger inside then_body only.
        let reflexive_with_effects = json!({
            "op": "offer_optional_payment",
            "player": "$controller",
            "source": "$source.zone_object",
            "decline": "sacrifice",
            "payment": { "kind": "life", "amount": 1 },
            "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
            "reflexive_program": {
                "kind": "reflexive_trigger_program",
                "schema_version": 4,
                "payment_kind": "life",
                "controller": "$controller",
                "paid_x_binding": true,
                "effects": [{ "op": "draw", "player": "$controller", "count": 2, "private": true }]
            }
        });
        assert_eq!(
            lower_offer_optional_payment_w7(
                &ctx,
                as_map(&reflexive_with_effects),
                &[],
                &mut derivatives
            )
            .unwrap(),
            Operation::OfferOptionalPayment {
                payer: RecipientRef::Controller,
                cost: OptionalPaymentCost::PayLife { amount: 1 },
                mandatory: false,
                then_body: vec![
                    Operation::Draw { amount: 1 },
                    Operation::ReflexiveTrigger {
                        controller: RecipientRef::Controller,
                        target_schema_present: false,
                        body: vec![Operation::Draw { amount: 2 }],
                        paid_x_binding: true,
                        mechanic_ids: vec![],
                    },
                ],
                else_body: vec![Operation::SacrificeSource],
            }
        );

        // Pre-v6 context is rejected.
        let ctx_v5 = LoweringContext::new(&record, &program, 5)
            .for_ability(&program.abilities[0])
            .unwrap();
        assert!(
            lower_offer_optional_payment_w7(
                &ctx_v5,
                as_map(&reflexive_only),
                &[],
                &mut derivatives
            )
            .is_err()
        );

        // Malformed reflexive_program payloads fail closed.
        for bad in [
            json!({
                "op": "offer_optional_payment",
                "player": "$controller",
                "payment": { "kind": "life", "amount": 2 },
                "reflexive_program": "not_an_object"
            }),
            json!({
                "op": "offer_optional_payment",
                "player": "$controller",
                "payment": { "kind": "life", "amount": 2 },
                "reflexive_program": {
                    "kind": "reflexive_trigger_program",
                    "unknown_field": 1,
                    "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }]
                }
            }),
            json!({
                "op": "offer_optional_payment",
                "player": "$controller",
                "payment": { "kind": "life", "amount": 2 },
                "reflexive_program": {
                    "kind": "reflexive_trigger_program",
                    "target_schema": { "slot": 0 },
                    "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }]
                }
            }),
        ] {
            assert!(
                lower_offer_optional_payment_w7(&ctx, as_map(&bad), &[], &mut derivatives).is_err()
            );
        }
    }
}
