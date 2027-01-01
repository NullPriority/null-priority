//! Graveyard return lowering handlers and shared graveyard instruction helpers.
//!
//! Extracted verbatim from `w7_inst_graveyard_mill.rs`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::{CardType, ControllerRelation};
use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{
    ChooseGraveyardReturnSpec as NativeChooseGraveyardReturnSpec, GraveyardReturnActor,
    GraveyardReturnDestination, Operation, OptionalPaymentCost, RecipientRef,
};
use _np_rules_native::game::state::Zone;

use crate::lowering::context::{LoweringContext, LoweringResult, err};
use crate::lowering::predicates::lower_object_predicate;
use crate::lowering::instructions::zone_moves::graveyard_return_graveyard_hand_ext::{ChooseGraveyardModifier, ChooseOwnGraveyardReturnSpec, OpponentHandReturnKind, ReturnGraveyardCardRef, ReturnGraveyardFollowup};

/// Decode the pinned untargeted return that follows this resolving spell's surveil.
pub(crate) fn lower_after_surveil_creature_return(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    ctx.require_version(6, "surveil then return a creature")?;
    let ability = ctx.current_ability.ok_or_else(|| err("missing resolving spell"))?;
    if ctx.current_instruction_index != Some(1)
        || ctx.has_instruction_children()
        || ctx.current_mode.is_some()
        || !ctx.is_current_face(ability)
        || !ctx.face.is_some_and(|face| {
            face.oracle_text == "Surveil 3, then return a creature card from your graveyard to the battlefield."
        })
        || !targets.is_empty()
        || !is_surveil_creature_return(ability, map)
    {
        return Err(err("surveil and creature return must be the ordered untargeted spell instructions"));
    }
    Ok(Operation::ChooseGraveyardCardToZone {
        spec: Box::new(NativeChooseGraveyardReturnSpec {
            actor: GraveyardReturnActor::Controller,
            destination: GraveyardReturnDestination::Battlefield,
            types_any: vec![CardType::Creature],
            types_all: vec![],
            alternate_subtype: None,
            excluded_creature_subtype: None,
            mana_value_max: None,
            total_mana_value_max: None,
            max_count: Some(1),
            tapped: false,
            optional: false,
            greatest_power_only: false,
            different_names: false,
            draw_if_none_returned: false,
        }),
    })
}

fn is_surveil_creature_return(
    ability: &crate::lowering::input::AbilityIR,
    map: &Map<String, Value>,
) -> bool {
    use serde_json::json;
    let return_instruction = json!({"op": "p2_b2_32_concoct_reanimate", "p2_b2_32_version": 1});
    ability.event == "resolve"
        && ability.active_zone == "stack"
        && ability.modes.is_empty()
        && ability.target_schema.is_none()
        && ability.template_id() == Some("p2-b2-32-concoct-resolve-v1")
        && [
            "library.surveil.fixed_controller",
            "spell.concoct_surveil_3_and_reanimate_creature",
            "zone.change.destination_replacement",
        ]
        .iter()
        .all(|capability| ability.has_capability(capability))
        && Some(map) == return_instruction.as_object()
        && ability.effects == [
            json!({"op": "surveil", "player": "$controller", "count": 3}),
            return_instruction,
        ]
}

const FACT_GY_INSTANT_AND_SORCERY: &str = "controller_graveyard_has_instant_and_sorcery";

pub(crate) fn require_exact_keys(map: &Map<String, Value>, required: &[&str], op: &str) -> LoweringResult<()> {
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


pub(crate) fn require_str<'a>(map: &'a Map<String, Value>, key: &str, op: &str) -> LoweringResult<&'a str> {
    map.get(key)
        .and_then(Value::as_str)
        .ok_or_else(|| err(format!("`{op}` requires string field `{key}`")))
}


pub(crate) fn require_bool(map: &Map<String, Value>, key: &str, op: &str) -> LoweringResult<bool> {
    map.get(key)
        .and_then(Value::as_bool)
        .ok_or_else(|| err(format!("`{op}` requires boolean field `{key}`")))
}


pub(crate) fn require_u16_eq(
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


pub(crate) fn require_positive_u32(map: &Map<String, Value>, key: &str, op: &str) -> LoweringResult<u32> {
    let raw = map
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| err(format!("`{op}` requires positive integer field `{key}`")))?;
    if raw == 0 {
        return Err(err(format!("`{op}` field `{key}` must be positive")));
    }
    u32::try_from(raw).map_err(|_| err(format!("`{op}` field `{key}` exceeds u32 range")))
}


pub(crate) fn is_graveyard_target(target: &TargetRequirement) -> bool {
    matches!(
        target,
        TargetRequirement::OwnGraveyard { .. } | TargetRequirement::AnyGraveyard { .. }
    ) || matches!(
        target,
        TargetRequirement::Object { predicate } if predicate.zones == [Zone::Graveyard]
    )
}


pub(crate) fn lower_choose_own_graveyard_return(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "`choose_own_graveyard_return` requires schema version 6+",
        ));
    }
    let parsed = crate::lowering::instructions::zone_moves::graveyard_return_graveyard_hand_ext::parse_choose_own_graveyard_return(map)?;
    let spec = match parsed {
        ChooseOwnGraveyardReturnSpec::OpponentHandReturn { kind, .. } => match kind {
            OpponentHandReturnKind::TargetCreatureCard => {
                if !matches!(
                    targets.first(),
                    Some(TargetRequirement::Player | TargetRequirement::OpponentPlayer)
                ) {
                    return Err(err(
                        "`choose_own_graveyard_return` (`opponent_hand_return=\"target_creature_card\"`) requires a player target at slot 0",
                    ));
                }
                NativeChooseGraveyardReturnSpec {
                    actor: GraveyardReturnActor::BoundTarget { slot: 0 },
                    destination: GraveyardReturnDestination::Hand,
                    types_any: vec![CardType::Creature],
                    types_all: Vec::new(),
                    alternate_subtype: None,
                    excluded_creature_subtype: None,
                    mana_value_max: None,
                    total_mana_value_max: None,
                    max_count: Some(1),
                    tapped: false,
                    optional: false,
                    greatest_power_only: false,
                    different_names: false,
                    draw_if_none_returned: false,
                }
            }
            OpponentHandReturnKind::Opponent => NativeChooseGraveyardReturnSpec {
                actor: GraveyardReturnActor::ChosenOpponent,
                destination: GraveyardReturnDestination::Hand,
                types_any: Vec::new(),
                types_all: Vec::new(),
                alternate_subtype: None,
                excluded_creature_subtype: None,
                mana_value_max: None,
                total_mana_value_max: None,
                max_count: Some(1),
                tapped: false,
                optional: false,
                greatest_power_only: false,
                different_names: false,
                draw_if_none_returned: false,
            },
        },
        ChooseOwnGraveyardReturnSpec::DefenderScopedSelection {
            defender_chosen,
            selection,
            ..
        } => {
            return Err(err(format!(
                "`choose_own_graveyard_return` (defender_scoped, defender_chosen={defender_chosen}, sv={}) is outside the supported graveyard-return slice",
                selection.schema_version
            )));
        }
        ChooseOwnGraveyardReturnSpec::OwnSelection(sel) => match (sel.schema_version, sel.modifier) {
            (1 | 5, ChooseGraveyardModifier::None) => NativeChooseGraveyardReturnSpec {
                actor: GraveyardReturnActor::Controller,
                destination: GraveyardReturnDestination::Hand,
                types_any: sel.types_any,
                types_all: Vec::new(),
                alternate_subtype: None,
                excluded_creature_subtype: None,
                mana_value_max: None,
                total_mana_value_max: None,
                max_count: Some(1),
                tapped: false,
                optional: sel.schema_version == 1
                    && crate::lowering::instructions::library_hand::manifest::has_optional_permanent_return(ctx, map),
                greatest_power_only: false,
                different_names: false,
                draw_if_none_returned: false,
            },
            (2, ChooseGraveyardModifier::None) => NativeChooseGraveyardReturnSpec {
                actor: GraveyardReturnActor::Controller,
                destination: GraveyardReturnDestination::Hand,
                types_any: sel.types_any,
                types_all: Vec::new(),
                alternate_subtype: None,
                excluded_creature_subtype: None,
                mana_value_max: None,
                total_mana_value_max: None,
                max_count: Some(1),
                tapped: false,
                optional: false,
                greatest_power_only: true,
                different_names: false,
                draw_if_none_returned: false,
            },
            (3, ChooseGraveyardModifier::ExcludedCreatureSubtype(excluded)) => {
                NativeChooseGraveyardReturnSpec {
                    actor: GraveyardReturnActor::Controller,
                    destination: GraveyardReturnDestination::Hand,
                    types_any: sel.types_any,
                    types_all: Vec::new(),
                    alternate_subtype: None,
                    excluded_creature_subtype: Some(excluded),
                    mana_value_max: None,
                    total_mana_value_max: None,
                    max_count: Some(1),
                    tapped: false,
                    optional: false,
                    greatest_power_only: false,
                    different_names: false,
                    draw_if_none_returned: false,
                }
            }
            (4, ChooseGraveyardModifier::ManaValueMax(max_mv)) => NativeChooseGraveyardReturnSpec {
                actor: GraveyardReturnActor::Controller,
                destination: GraveyardReturnDestination::Battlefield,
                types_any: sel.types_any,
                types_all: Vec::new(),
                alternate_subtype: None,
                excluded_creature_subtype: None,
                mana_value_max: Some(max_mv),
                total_mana_value_max: None,
                max_count: Some(1),
                tapped: false,
                optional: true,
                greatest_power_only: false,
                different_names: false,
                draw_if_none_returned: false,
            },
            (6, ChooseGraveyardModifier::None) => NativeChooseGraveyardReturnSpec {
                actor: GraveyardReturnActor::Controller,
                destination: GraveyardReturnDestination::Battlefield,
                types_any: sel.types_any,
                types_all: Vec::new(),
                alternate_subtype: None,
                excluded_creature_subtype: None,
                mana_value_max: None,
                total_mana_value_max: None,
                max_count: Some(1),
                tapped: true,
                optional: true,
                greatest_power_only: false,
                different_names: false,
                draw_if_none_returned: false,
            },
            (7, ChooseGraveyardModifier::None) => NativeChooseGraveyardReturnSpec {
                actor: GraveyardReturnActor::Controller,
                destination: GraveyardReturnDestination::Battlefield,
                types_any: sel.types_any,
                types_all: Vec::new(),
                alternate_subtype: None,
                excluded_creature_subtype: None,
                mana_value_max: None,
                total_mana_value_max: None,
                max_count: None,
                tapped: false,
                optional: true,
                greatest_power_only: false,
                different_names: true,
                draw_if_none_returned: false,
            },
            (8, ChooseGraveyardModifier::TotalManaValueMax(budget)) => {
                NativeChooseGraveyardReturnSpec {
                    actor: GraveyardReturnActor::Controller,
                    destination: GraveyardReturnDestination::Battlefield,
                    types_any: sel.types_any,
                    types_all: Vec::new(),
                    alternate_subtype: None,
                    excluded_creature_subtype: None,
                    mana_value_max: None,
                    total_mana_value_max: Some(budget),
                    max_count: Some(2),
                    tapped: false,
                    optional: true,
                    greatest_power_only: false,
                    different_names: false,
                    draw_if_none_returned: false,
                }
            }
            (11, ChooseGraveyardModifier::None) => NativeChooseGraveyardReturnSpec {
                actor: GraveyardReturnActor::Controller,
                destination: GraveyardReturnDestination::Battlefield,
                types_any: sel.types_any,
                types_all: Vec::new(),
                alternate_subtype: None,
                excluded_creature_subtype: None,
                mana_value_max: None,
                total_mana_value_max: None,
                max_count: Some(1),
                tapped: false,
                optional: false,
                greatest_power_only: false,
                different_names: false,
                draw_if_none_returned: false,
            },
            (12, ChooseGraveyardModifier::AlternateSubtype(alt)) => {
                NativeChooseGraveyardReturnSpec {
                    actor: GraveyardReturnActor::Controller,
                    destination: GraveyardReturnDestination::Hand,
                    types_any: sel.types_any,
                    types_all: Vec::new(),
                    alternate_subtype: Some(alt),
                    excluded_creature_subtype: None,
                    mana_value_max: None,
                    total_mana_value_max: None,
                    max_count: Some(1),
                    tapped: false,
                    optional: false,
                    greatest_power_only: false,
                    different_names: false,
                    draw_if_none_returned: true,
                }
            }
            (13, ChooseGraveyardModifier::TotalManaValueMax(budget)) => {
                if !sel.types_any.is_empty() {
                    return Err(err(
                        "`choose_own_graveyard_return` sv=13 expects empty `types_any` for artifact creature selection",
                    ));
                }
                NativeChooseGraveyardReturnSpec {
                    actor: GraveyardReturnActor::Controller,
                    destination: GraveyardReturnDestination::Battlefield,
                    types_any: Vec::new(),
                    types_all: vec![CardType::Artifact, CardType::Creature],
                    alternate_subtype: None,
                    excluded_creature_subtype: None,
                    mana_value_max: None,
                    total_mana_value_max: Some(budget),
                    max_count: None,
                    tapped: false,
                    optional: true,
                    greatest_power_only: false,
                    different_names: false,
                    draw_if_none_returned: false,
                }
            }
            (sv, modifier) => {
                return Err(err(format!(
                    "`choose_own_graveyard_return` (sv={sv}, modifier={modifier:?}) is outside the supported graveyard-return slice"
                )));
            }
        },
    };
    spec.validate()
        .map_err(|e| err(format!("invalid choose_own_graveyard_return spec: {}", e.detail)))?;
    Ok(Operation::ChooseGraveyardCardToZone {
        spec: Box::new(spec),
    })
}

// ---------------------------------------------------------------------------
// 5. cast_targeted_graveyard_spell (dist=16, solo=10, ex: Impulsivity)
// ---------------------------------------------------------------------------


pub(crate) fn lower_entry_return_payment(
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


pub(crate) fn lower_return_random_graveyard_cards(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let spec = crate::lowering::instructions::zone_moves::graveyard_return_graveyard_hand_ext::parse_return_random_graveyard_cards(map)?;
    Err(err(format!(
        "`return_random_graveyard_cards` (count={:?}, sv={}, subject={:?}, subtype={:?}) requires missing native artifact variant `Operation::ReturnRandomGraveyardCards`",
        spec.count, spec.schema_version, spec.subject, spec.subtype
    )))
}

// ---------------------------------------------------------------------------
// 8. reanimate_targets V6 resolving spell or admitted battlefield ability
//    (dist=4, solo=4, ex: Reveillark) — EXPRESSIBLE ON EXISTING TYPES!
// ---------------------------------------------------------------------------


pub(crate) fn is_controller_graveyard_has_instant_and_sorcery_fact(fact: &str) -> bool {
    fact == FACT_GY_INSTANT_AND_SORCERY
}

// ---------------------------------------------------------------------------
// 14. choose_objects own_commander_return (dist=2, solo=2, ex: Command Beacon)
// ---------------------------------------------------------------------------


pub(crate) fn lower_own_commander_return(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "`choose_objects` (`own_commander_return`) requires schema version 6+",
        ));
    }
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
    let version = marker
        .get("schema_version")
        .and_then(Value::as_u64)
        .ok_or_else(|| err("`own_commander_return` requires integer field `schema_version`"))?;
    match version {
        1 => Ok(Operation::ReturnOwnCommanderToHand),
        2 => Err(err(
            "`choose_objects` (`own_commander_return` v2) requires unimplemented runtime variant `Operation::PutOwnCommanderOntoBattlefieldDelayedReturn`",
        )),
        other => Err(err(format!(
            "`own_commander_return` requires `schema_version` 1 (got {other})"
        ))),
    }
}

pub(crate) fn lower_owned_commander_mana_value(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "`choose_objects` (`owned_commander_mana_value`) requires schema version 6+",
        ));
    }
    require_exact_keys(
        map,
        &["op", "owned_commander_mana_value", "player"],
        "choose_objects.owned_commander_mana_value",
    )?;
    if !targets.is_empty() {
        return Err(err(
            "`choose_objects` (`owned_commander_mana_value`) must be untargeted",
        ));
    }
    if require_str(map, "player", "choose_objects.owned_commander_mana_value")? != "$controller" {
        return Err(err(
            "`choose_objects` (`owned_commander_mana_value`) requires `player: \"$controller\"`",
        ));
    }
    require_u16_eq(
        map,
        "owned_commander_mana_value",
        1,
        "choose_objects.owned_commander_mana_value",
    )?;
    Ok(Operation::DrawAndLoseLifeByOwnedCommanderManaValue)
}

// ---------------------------------------------------------------------------
// 15. offer_optional_payment scheduled_upkeep_life_return (dist=2, solo=2, ex: Umbilicus)
// ---------------------------------------------------------------------------


pub(crate) fn lower_scheduled_upkeep_life_return(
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


pub(crate) fn lower_return_graveyard_card_to_owner_hand_w8(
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
    let spec = crate::lowering::instructions::zone_moves::graveyard_return_graveyard_hand_ext::parse_return_graveyard_card_to_owner_hand(map)?;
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::cast_permissions::graveyard::{
        GRANTED_ESCAPE_HANDLER_ID, lower_cast_targeted_graveyard_spell,
        lower_grant_owned_graveyard_turn_play, validate_source_granted_escape_gap,
    };
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use crate::lowering::instructions::library_hand::recycle::{
        lower_opponent_land_prefix_to_graveyard, lower_recycle_graveyards_into_libraries,
    };
    use crate::lowering::instructions::zone_moves::reanimation::{
        lower_each_graveyard_return, lower_linked_aura_reanimate_w8, lower_reanimate_w7,
    };
    use crate::lowering::instructions::zone_moves::unearth::{
        is_graveyard_self_battlefield_admitted, lower_unearth,
    };
    use _np_rules_native::game::artifacts::{CardType, ObjectPredicate};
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
    fn surveil_then_creature_return_rejects_order_actor_or_target_changes() {
        let (record, mut program) = make_ctx("resolve", "stack", vec![
            "library.surveil.fixed_controller",
            "spell.concoct_surveil_3_and_reanimate_creature",
            "zone.change.destination_replacement",
        ]);
        let source = &mut program.abilities[0];
        source.provenance["template_id"] = json!("p2-b2-32-concoct-resolve-v1");
        program.faces[0].oracle_text = "Surveil 3, then return a creature card from your graveyard to the battlefield.".into();
        let result = json!({"op": "p2_b2_32_concoct_reanimate", "p2_b2_32_version": 1});
        source.effects = vec![json!({"op": "surveil", "count": 3, "player": "$controller"}), result.clone()];
        let lower = |program: &CardProgram, slot, targets: &[TargetRequirement]| {
            let ctx = LoweringContext::new(&record, program, 6)
                .for_ability(&program.abilities[0]).unwrap().for_instruction(slot);
            crate::lowering::instructions::lower_instruction(&ctx, &result, targets)
        };
        assert!(matches!(lower(&program, 1, &[]).unwrap(),
            Operation::ChooseGraveyardCardToZone { spec }
                if spec.actor == GraveyardReturnActor::Controller
                    && spec.destination == GraveyardReturnDestination::Battlefield
                    && spec.types_any == [CardType::Creature]
                    && spec.max_count == Some(1) && !spec.optional));
        assert!(lower(&program, 0, &[]).is_err());
        assert!(lower(&program, 1, &[own_gy_creature()]).is_err());
        program.abilities[0].effects[0]["player"] = json!("$opponent");
        assert!(lower(&program, 1, &[]).is_err());
        program.abilities[0].effects[0]["player"] = json!("$controller");
        program.abilities[0].effects.reverse();
        assert!(lower(&program, 1, &[]).is_err());
    }

    #[test]
    fn suspected_return_rejects_another_incarnation_binding() {
        use _np_rules_native::game::artifacts::AbilityKind;
        use _np_rules_native::game::artifacts::instruction::ReanimateCreatureRider;
        let (record, mut program) = make_ctx("resolve", "stack", vec![
            "keyword_action.suspect", "target.revalidate_resolution", "zone.reanimate.fixed_target",
        ]);
        let source = &mut program.abilities[0];
        source.provenance["template_id"] = json!("reanimate-and-suspect-v1");
        program.faces[0].oracle_text = concat!(
            "Return target creature card from your graveyard to the battlefield. ",
            "Suspect it. (It has menace and can't block.)",
        ).into();
        let schema = json!({"categories": ["card"], "count": 1, "owner_relation": "you",
            "types_any": ["creature"], "zones": ["graveyard"]});
        source.target_schema = Some(schema.clone());
        source.effects = vec![
            json!({"op": "reanimate", "card": "$target.0", "controller": "$controller", "tapped": false}),
            json!({"op": "suspect_permanent", "card": "$target.0"}),
        ];
        let lower = |program: &CardProgram| {
            let ctx = LoweringContext::new(&record, program, 6)
                .for_ability(&program.abilities[0]).unwrap();
            let targets = crate::lowering::targets::lower_targets(&ctx, &schema).unwrap();
            super::super::reanimation_riders::lower_suspected_return(&ctx, &targets, &[], &AbilityKind::Spell)
        };
        assert_eq!(lower(&program).unwrap(),
            Some(Operation::ReanimateOwnCreatureWithRider { rider: ReanimateCreatureRider::Suspect }));
        program.abilities[0].effects[1]["card"] = json!("$target.1");
        assert!(lower(&program).is_err());
        program.abilities[0].effects[1]["card"] = json!("$target.0");
        program.abilities[0].effects.reverse();
        assert!(lower(&program).is_err());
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

        // sv=11 (Tomb Fortress): mandatory single creature to battlefield.
        let choose_own = json!({
            "op": "choose_own_graveyard_return",
            "player": "$controller",
            "selection": { "schema_version": 11, "types_any": ["creature"] }
        });
        let op = lower_choose_own_graveyard_return(&gy_ctx, as_map(&choose_own), &[], &mut derivs)
            .unwrap();
        assert!(matches!(
            op,
            Operation::ChooseGraveyardCardToZone { ref spec }
                if spec.destination == GraveyardReturnDestination::Battlefield
                    && spec.types_any == vec![CardType::Creature]
                    && spec.max_count == Some(1)
                    && !spec.optional
        ));

        // sv=8 (Lively Dirge): up to two creatures, total MV <= 4, to battlefield.
        let lively = json!({
            "op": "choose_own_graveyard_return",
            "player": "$controller",
            "selection": { "schema_version": 8, "total_mana_value_max": 4, "types_any": ["creature"] }
        });
        let op = lower_choose_own_graveyard_return(&gy_ctx, as_map(&lively), &[], &mut derivs)
            .unwrap();
        assert!(matches!(
            op,
            Operation::ChooseGraveyardCardToZone { ref spec }
                if spec.destination == GraveyardReturnDestination::Battlefield
                    && spec.total_mana_value_max == Some(4)
                    && spec.max_count == Some(2)
                    && spec.optional
        ));

        // sv=13 (Technomancer): any number of artifact creatures, total MV <= 6.
        let tech = json!({
            "op": "choose_own_graveyard_return",
            "player": "$controller",
            "selection": { "schema_version": 13, "total_mana_value_max": 6, "types_any": [] }
        });
        let op = lower_choose_own_graveyard_return(&gy_ctx, as_map(&tech), &[], &mut derivs)
            .unwrap();
        assert!(matches!(
            op,
            Operation::ChooseGraveyardCardToZone { ref spec }
                if spec.destination == GraveyardReturnDestination::Battlefield
                    && spec.types_all == vec![CardType::Artifact, CardType::Creature]
                    && spec.total_mana_value_max == Some(6)
                    && spec.max_count.is_none()
        ));

        // sv=6 (Deeproot Wayfinder): optional land tapped to battlefield.
        let wayfinder = json!({
            "op": "choose_own_graveyard_return",
            "player": "$controller",
            "selection": { "schema_version": 6, "types_any": ["land"] }
        });
        let op = lower_choose_own_graveyard_return(&gy_ctx, as_map(&wayfinder), &[], &mut derivs)
            .unwrap();
        assert!(matches!(
            op,
            Operation::ChooseGraveyardCardToZone { ref spec }
                if spec.destination == GraveyardReturnDestination::Battlefield
                    && spec.tapped
                    && spec.optional
        ));

        // sv=12 (Roots of Wisdom): land or Elf to hand, else draw.
        let roots = json!({
            "op": "choose_own_graveyard_return",
            "player": "$controller",
            "selection": { "alternate_subtype": "elf", "schema_version": 12, "types_any": ["land"] }
        });
        let op = lower_choose_own_graveyard_return(&gy_ctx, as_map(&roots), &[], &mut derivs)
            .unwrap();
        assert!(matches!(
            op,
            Operation::ChooseGraveyardCardToZone { ref spec }
                if spec.destination == GraveyardReturnDestination::Hand
                    && spec.alternate_subtype.as_deref() == Some("elf")
                    && spec.draw_if_none_returned
        ));

        // Obscura Confluence: bound target player returns a creature card to hand.
        let obscura = json!({
            "op": "choose_own_graveyard_return",
            "opponent_hand_return": "target_creature_card",
            "player": "$target.0"
        });
        let op = lower_choose_own_graveyard_return(
            &gy_ctx,
            as_map(&obscura),
            &[TargetRequirement::Player],
            &mut derivs,
        )
        .unwrap();
        assert!(matches!(
            op,
            Operation::ChooseGraveyardCardToZone { ref spec }
                if spec.actor == GraveyardReturnActor::BoundTarget { slot: 0 }
                    && spec.destination == GraveyardReturnDestination::Hand
                    && spec.types_any == vec![CardType::Creature]
        ));

        // Skullwinder: chosen opponent returns any card to hand.
        let skull = json!({
            "op": "choose_own_graveyard_return",
            "opponent_hand_return": "opponent",
            "player": "$controller"
        });
        let op = lower_choose_own_graveyard_return(&gy_ctx, as_map(&skull), &[], &mut derivs)
            .unwrap();
        assert!(matches!(
            op,
            Operation::ChooseGraveyardCardToZone { ref spec }
                if spec.actor == GraveyardReturnActor::ChosenOpponent
                    && spec.destination == GraveyardReturnDestination::Hand
                    && spec.types_any.is_empty()
        ));

        // Unsupported defender-scoped shape still fails closed.
        let defender = json!({
            "op": "choose_own_graveyard_return",
            "player": "$controller",
            "defender": "$context.defending_player",
            "defender_chosen": false,
            "graveyard_owner": "$controller",
            "selection": { "schema_version": 6, "types_any": [] }
        });
        assert!(
            lower_choose_own_graveyard_return(&gy_ctx, as_map(&defender), &[], &mut derivs)
                .is_err()
        );

        let cast_gy = json!({
            "op": "cast_targeted_graveyard_spell",
            "card": "$target.0",
            "exile_on_graveyard": true,
            "owner_relation": "any",
            "player": "$controller"
        });
        let err = lower_cast_targeted_graveyard_spell(&gy_ctx, as_map(&cast_gy), &[], &mut derivs)
            .unwrap_err();
        assert!(err.message.contains("requires exactly 1 target"));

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
        assert_eq!(
            err.message,
            "graveyard turn play needs an exact V6 permission, payment and replacement"
        );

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
        assert_eq!(err.message, "unsupported land-prefix trigger or reveal boundary");

        let cmd_ret = json!({
            "op": "choose_objects",
            "own_commander_return": { "schema_version": 1 },
            "player": "$controller"
        });
        assert_eq!(
            lower_own_commander_return(&gy_ctx, as_map(&cmd_ret), &[], &mut derivs).unwrap(),
            Operation::ReturnOwnCommanderToHand,
        );
        let cmd_ret_v2 = json!({
            "op": "choose_objects",
            "own_commander_return": { "schema_version": 2 },
            "player": "$controller"
        });
        let err = lower_own_commander_return(&gy_ctx, as_map(&cmd_ret_v2), &[], &mut derivs)
            .unwrap_err();
        assert!(err.message.contains("PutOwnCommanderOntoBattlefieldDelayedReturn"));
        assert!(
            lower_own_commander_return(&gy_ctx, as_map(&cmd_ret), &[TargetRequirement::Player], &mut derivs)
                .is_err()
        );

        let cmd_mv = json!({
            "op": "choose_objects",
            "owned_commander_mana_value": 1,
            "player": "$controller"
        });
        assert_eq!(
            lower_owned_commander_mana_value(&gy_ctx, as_map(&cmd_mv), &[], &mut derivs).unwrap(),
            Operation::DrawAndLoseLifeByOwnedCommanderManaValue,
        );
        assert!(
            lower_owned_commander_mana_value(&gy_ctx, as_map(&cmd_mv), &[TargetRequirement::Player], &mut derivs)
                .is_err()
        );
        let cmd_mv_bad = json!({
            "op": "choose_objects",
            "owned_commander_mana_value": 2,
            "player": "$controller"
        });
        assert!(
            lower_owned_commander_mana_value(&gy_ctx, as_map(&cmd_mv_bad), &[], &mut derivs)
                .is_err()
        );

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
