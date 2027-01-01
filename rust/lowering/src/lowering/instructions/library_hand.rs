//! Library manipulation (scry, surveil, mill, explore, search, impulse, reveal) and hand/discard ops.

pub(crate) mod discard_draw_hand;
pub(crate) mod discard_draw_up_to;
pub(crate) mod discard_lib_impulsive;
pub(crate) mod draw_mill_draw_life;
pub(crate) mod inspection_draw_hand;
pub(crate) mod inspection_hand_inspection;
pub(crate) mod manifest_tokens_transform;
pub(crate) mod mill_mill_draw_life;
pub(crate) mod recycle_graveyard_hand_ext;
pub(crate) mod recycle_gy_exact_ops;
pub(crate) mod search_flow_special;
pub(crate) mod search_search_library_emit;
pub(crate) mod search_search_library_ext;
pub(crate) mod search_shuffle_targeted;
pub(crate) mod selection_hand_inspection;
pub(crate) mod selection_lib_impulsive;
pub(crate) mod top_order_misc_tail;

pub(crate) mod connive;
pub(crate) mod discard;
pub(crate) mod draw;
pub(crate) mod explore;
pub(crate) mod inspection;
pub(crate) mod land_filter;
pub(crate) mod kinship;
pub(crate) mod manifest;
pub(crate) mod mill;
pub(crate) mod recycle;
pub(crate) mod search;
pub(crate) mod selection;
pub(crate) mod top_order;

use serde_json::{Map, Value};
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{Operation, RecipientRef};
use _np_rules_native::game::artifacts::object_predicate::{
    ControllerRelation,
    MAX_ANY_OF_BRANCHES,
    ObjectPredicate,
};
use _np_rules_native::game::artifacts::recipient::OptionalControlled;
use _np_rules_native::game::artifacts::{
    AlternativeDiscardSpec,
    ApnapAction,
    ApnapSelection,
    ApnapZone,
    BasicLandDestination,
    CardType,
    HandSelection,
    ImpulseDuration,
    LandPlacement,
    LandSearch,
    LandSelector,
    LibraryCardFilter,
    LibraryInstruction,
    LibraryRestDestination,
    LibrarySelection,
    MillPlayer,
    TokenDefinition,
};
use _np_rules_native::game::state::Zone;
use super::super::context::{
    LoweringContext,
    LoweringError,
    LoweringResult,
    as_u16,
    err,
    exact_keys,
    is_spell_source,
    req_field,
    str_field,
};
use super::super::predicates::lower_object_predicate_ext;
use super::super::targets::is_creature_target_list;

use super::helpers::*;
use super::control_stack_turns::fail_missing_variant;
use super::counters_tokens::lower_created_token_fights;

pub(super) fn lower_discard_whole_hands_w9_fallback(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match super::super::move_ops::lower_discard_whole_hands(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => discard::lower_discard_whole_hands_w9(
            ctx,
            map,
            targets,
            derivatives,
        )
        .map_err(|_| existing_err),
    }
}

pub(super) fn lower_discard_hands_w9_fallback(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match super::super::move_ops::lower_discard_hands(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => discard::lower_discard_whole_hands_w9(
            ctx,
            map,
            targets,
            derivatives,
        )
        .map_err(|_| existing_err),
    }
}

const LIBRARY_ACTION_EVENTS: &[(&str, &str)] = &[
    ("resolve", "stack"),
    ("activate", "battlefield"),
    ("permanent.enter.self", "battlefield"),
    ("creature.attacks", "battlefield"),
    ("creature.dies.self", "battlefield"),
    ("saga.chapter.1", "battlefield"),
    ("saga.chapter.2", "battlefield"),
    ("saga.chapter.3", "battlefield"),
    ("saga.chapter.4", "battlefield"),
    ("saga.chapter.5", "battlefield"),
    ("saga.chapter.6", "battlefield"),
];

const LIBRARY_SPLIT_EVENTS: &[(&str, &str)] = &[
    ("resolve", "stack"),
    ("activate", "battlefield"),
    ("permanent.enter.self", "battlefield"),
    ("creature.attacks", "battlefield"),
];

pub(super) fn lower_scry(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_scry_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            top_order::lower_scry(ctx, map, targets, derivatives)
                .map_err(|_| existing_err)
        }
    }
}

fn lower_scry_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 {
        return Err(err("scry requires schema version 4+"));
    }
    require_event_zone_or_v6_damage(ctx, &[("resolve", "stack"), ("activate", "battlefield")])?;
    require_exact_keys(map, &["op", "player", "count"])?;
    if str_field(map, "player") != Some("$controller") {
        return Err(err("scry requires `$controller`"));
    }
    let count =
        as_positive_u16(&map["count"]).ok_or_else(|| err("scry count must be a positive u16"))?;
    Ok(Operation::Library {
        instruction: LibraryInstruction::Scry { count },
    })
}

pub(super) fn lower_surveil(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_surveil_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            top_order::lower_surveil(ctx, map, targets, derivatives)
                .map_err(|_| existing_err)
        }
    }
}

fn lower_surveil_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 {
        return Err(err("surveil requires schema version 4+"));
    }
    require_event_zone_or_v6_damage(ctx, LIBRARY_ACTION_EVENTS)?;
    if !ctx.has_capability("library.surveil.fixed_controller") {
        return Err(err(
            "surveil lacks library.surveil.fixed_controller capability",
        ));
    }
    let count = as_positive_u16(req_field(map, "count")?)
        .ok_or_else(|| err("surveil count must be a positive u16"))?;
    if exact_keys(map, &["op", "player", "count"])
        && str_field(map, "player") == Some("$controller")
        && targets.is_empty()
    {
        return Ok(Operation::Library {
            instruction: LibraryInstruction::Surveil { count },
        });
    }
    if exact_keys(map, &["op", "player", "count", "optional"])
        && str_field(map, "player") == Some("$controller")
        && map["optional"].as_bool() == Some(true)
        && targets.is_empty()
    {
        return Ok(Operation::OptionalControlled {
            optional: OptionalControlled {
                actor: RecipientRef::Controller,
                body: vec![Operation::Library {
                    instruction: LibraryInstruction::Surveil { count },
                }],
            },
        });
    }
    Err(err(
        "surveil shape or target binding is outside the closed LibraryInstruction contract",
    ))
}

pub(super) fn lower_mill(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_mill_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            mill::lower_mill(ctx, map, targets, derivatives)
                .map_err(|_| existing_err)
        }
    }
}

fn lower_mill_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 {
        return Err(err("mill requires schema version 4+"));
    }
    require_event_zone_or_v6_damage(ctx, LIBRARY_ACTION_EVENTS)?;
    if !ctx.has_capability("zone.mill.fixed") {
        return Err(err("mill lacks zone.mill.fixed capability"));
    }
    let count_val = req_field(map, "count")?;
    let count = match as_positive_u16(count_val) {
        Some(n) => n,
        None if ctx.schema_version >= 6
            && (count_val.is_object() || count_val.as_str() == Some("$context.amount")) =>
        {
            return match crate::lowering::instructions::library_hand::mill_mill_draw_life::lower_mill_w8(
                ctx.schema_version,
                map,
                targets,
            )? {
                crate::lowering::instructions::library_hand::mill_mill_draw_life::MillDrawLifeOutcome::Lowered(op) => Ok(op),
                crate::lowering::instructions::library_hand::mill_mill_draw_life::MillDrawLifeOutcome::NeedsRuntimeVariant(
                    diag,
                ) => Err(err(diag)),
            };
        }
        None => return Err(err("mill count must be a positive u16")),
    };
    if exact_keys(map, &["op", "player", "count"])
        && str_field(map, "player") == Some("$controller")
        && targets.is_empty()
    {
        return Ok(Operation::Library {
            instruction: LibraryInstruction::Mill {
                count,
                player: MillPlayer::Controller,
            },
        });
    }
    if ctx.schema_version >= 6 {
        if exact_keys(map, &["op", "player", "count"]) {
            if str_field(map, "player") == Some("$target.0") && is_player_target_list(targets) {
                return Ok(Operation::Library {
                    instruction: LibraryInstruction::Mill {
                        count,
                        player: MillPlayer::Target { slot: 0 },
                    },
                });
            }
            if str_field(map, "player") == Some("$target.current_controller.0")
                && is_non_player_target_slot0(targets)
            {
                return Ok(Operation::Library {
                    instruction: LibraryInstruction::Mill {
                        count,
                        player: MillPlayer::TargetCurrentController { slot: 0 },
                    },
                });
            }
            if str_field(map, "player") == Some("$context.defending_player")
                && targets.is_empty()
                && is_mill_attack_trigger(ctx)
            {
                return Ok(Operation::Library {
                    instruction: LibraryInstruction::Mill {
                        count,
                        player: MillPlayer::DefendingPlayer,
                    },
                });
            }
        }
        if exact_keys(map, &["op", "scope", "count"]) && targets.is_empty() {
            let player = match str_field(map, "scope") {
                Some("all_active_players") => MillPlayer::AllActive,
                Some("controller_opponents") => MillPlayer::Opponents,
                _ => {
                    return Err(err(
                        "mill shape or target binding is outside the closed LibraryInstruction contract",
                    ));
                }
            };
            return Ok(Operation::Library {
                instruction: LibraryInstruction::Mill { count, player },
            });
        }
    }
    Err(err(
        "mill shape or target binding is outside the closed LibraryInstruction contract",
    ))
}

fn is_non_player_target_slot0(targets: &[TargetRequirement]) -> bool {
    targets.len() == 1
        && !matches!(
            targets[0],
            TargetRequirement::Player
                | TargetRequirement::OpponentPlayer
                | TargetRequirement::TargetController
        )
}

fn is_mill_attack_trigger(ctx: &LoweringContext<'_>) -> bool {
    ctx.current_ability.is_some_and(|ab| {
        matches!(
            ab.event.as_str(),
            "creature.attacks" | "creature.attacks.self" | "trigger.attack" | "self.attacks"
        )
    })
}

pub(super) fn lower_explore(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_explore_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => explore::lower_explore(ctx, map, targets, derivatives)
            .map_err(|_| existing_err),
    }
}

fn lower_explore_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 {
        return Err(err("explore requires schema version 4+"));
    }
    require_event_zone_or_v6_damage(ctx, LIBRARY_ACTION_EVENTS)?;
    if exact_keys(map, &["op", "player", "card"]) {
        if str_field(map, "player") == Some("$source.controller")
            && str_field(map, "card") == Some("$source")
            && targets.is_empty()
        {
            return Ok(Operation::Library {
                instruction: LibraryInstruction::Explore { target: None },
            });
        }
        if str_field(map, "player") == Some("$target.controller.0")
            && str_field(map, "card") == Some("$target.0")
            && is_creature_target_list(targets)
        {
            return Ok(Operation::Library {
                instruction: LibraryInstruction::Explore { target: Some(0) },
            });
        }
    }
    Err(err(
        "explore shape or target binding is outside the closed LibraryInstruction contract",
    ))
}

pub(super) fn lower_search(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_search_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(_) => match search::lower_search_w9(ctx, map, targets, derivatives) {
            Ok(op) => Ok(op),
            Err(existing_err) => {
                match search_shuffle_targeted::try_lower_search_shuffle_targeted(
                    ctx, map, targets,
                ) {
                    Ok(Some(op)) => return Ok(op),
                    Ok(None) => {}
                    Err(e) => return Err(e),
                }
                let sibling_err = match search_search_library_ext::lower_targeted_sibling_land_search(
                    u32::from(ctx.schema_version),
                    map,
                ) {
                    Ok(op) => return Ok(op),
                    Err(e) => e,
                };
                let partner_err = match search_search_library_ext::lower_partner_with_entry_search(
                    u32::from(ctx.schema_version),
                    map,
                    targets,
                ) {
                    Ok(op) => return Ok(op),
                    Err(e) => e,
                };
                Err(surface_search_ext_error(
                    existing_err,
                    sibling_err,
                    partner_err,
                ))
            }
        },
    }
}

fn surface_search_ext_error(
    existing_err: LoweringError,
    sibling_err: LoweringError,
    partner_err: LoweringError,
) -> LoweringError {
    let is_unmatched = |e: &LoweringError| {
        e.message == search_search_library_ext::UNMATCHED_SEARCH_EXT_ERR
            || e.message.starts_with("search_library_ext requires schema_version >=")
    };
    let is_wrong_variant = |e: &LoweringError| {
        e.message == search_search_library_ext::WRONG_SIBLING_LAND_SEARCH_VARIANT_ERR
            || e.message == search_search_library_ext::WRONG_PARTNER_SEARCH_VARIANT_ERR
    };
    if is_unmatched(&sibling_err) && is_unmatched(&partner_err) {
        return existing_err;
    }
    if !is_wrong_variant(&sibling_err) && !is_unmatched(&sibling_err) {
        return sibling_err;
    }
    if !is_wrong_variant(&partner_err) && !is_unmatched(&partner_err) {
        return partner_err;
    }
    existing_err
}

fn lower_search_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 {
        return Err(err("search requires schema version 4+"));
    }
    require_event_zone_or_v6_damage(ctx, LIBRARY_SPLIT_EVENTS)?;
    if !targets.is_empty()
        || str_field(map, "zone") != Some("library")
        || map.get("shuffle_after").and_then(Value::as_bool) != Some(true)
    {
        return Err(err(
            "search requires untargeted library search with shuffle_after: true",
        ));
    }
    let count = map
        .get("count")
        .and_then(Value::as_object)
        .ok_or_else(|| err("search count bounds must be an object"))?;
    let min = as_u16(&count["minimum"]).ok_or_else(|| err("search minimum must be u16"))?;
    let max = as_u16(&count["maximum"]).ok_or_else(|| err("search maximum must be u16"))?;
    let selector = map
        .get("selector")
        .and_then(Value::as_object)
        .ok_or_else(|| err("search selector must be an object"))?;
    let dest = req_str(map, "destination")?;

    // Single basic land -> battlefield tapped (classic ramp).
    if is_basic_land_selector(selector)
        && min == 1
        && max == 1
        && dest == "battlefield"
        && exact_keys(
            map,
            &[
                "op",
                "count",
                "destination",
                "enters_tapped_override",
                "selector",
                "shuffle_after",
                "zone",
            ],
        )
        && map["enters_tapped_override"].as_bool() == Some(true)
    {
        return Ok(Operation::Library {
            instruction: LibraryInstruction::SearchBasicLand {
                destination: BasicLandDestination::BattlefieldTapped,
            },
        });
    }

    // Single basic land -> hand revealed (e.g. Bushwhack mode 1).
    if ctx.schema_version >= 6
        && is_basic_land_selector(selector)
        && min == 1
        && max == 1
        && dest == "hand"
        && exact_keys(
            map,
            &[
                "op",
                "count",
                "destination",
                "reveal",
                "selector",
                "shuffle_after",
                "zone",
            ],
        )
        && map["reveal"].as_bool() == Some(true)
    {
        return Ok(Operation::Library {
            instruction: LibraryInstruction::SearchBasicLand {
                destination: BasicLandDestination::HandRevealed,
            },
        });
    }

    // Single subtyped or any land search (V5: Forest/Plains -> battlefield;
    // V6: Forest/Plains/Island/Swamp/Mountain/AnyLand -> battlefield, tapped, or hand revealed).
    if ctx.schema_version >= 5
        && min == 1
        && max == 1
        && is_single_str_array(selector.get("types").unwrap_or(&Value::Null), "land")
    {
        let land_selector = if exact_keys(selector, &["types", "subtypes_any"]) {
            match single_str_array(&selector["subtypes_any"]) {
                Some("forest") => LandSelector::Forest,
                Some("plains") => LandSelector::Plains,
                Some("island") if ctx.schema_version >= 6 => LandSelector::Island,
                Some("swamp") if ctx.schema_version >= 6 => LandSelector::Swamp,
                Some("mountain") if ctx.schema_version >= 6 => LandSelector::Mountain,
                _ => {
                    return Err(err(
                        "land search subtype selector is outside admitted land types",
                    ));
                }
            }
        } else if ctx.schema_version >= 6 && exact_keys(selector, &["types"]) {
            LandSelector::AnyLand
        } else {
            return Err(err("land search selector is unsupported"));
        };

        let placement = if dest == "battlefield"
            && exact_keys(
                map,
                &[
                    "op",
                    "zone",
                    "count",
                    "selector",
                    "destination",
                    "shuffle_after",
                ],
            )
            && (ctx.schema_version >= 6
                || matches!(land_selector, LandSelector::Forest | LandSelector::Plains))
        {
            Some(LandPlacement::Battlefield)
        } else if ctx.schema_version >= 6
            && dest == "battlefield"
            && exact_keys(
                map,
                &[
                    "op",
                    "zone",
                    "count",
                    "selector",
                    "destination",
                    "enters_tapped_override",
                    "shuffle_after",
                ],
            )
            && map["enters_tapped_override"].as_bool() == Some(true)
        {
            Some(LandPlacement::BattlefieldTapped)
        } else if ctx.schema_version >= 6
            && dest == "hand"
            && exact_keys(
                map,
                &[
                    "op",
                    "zone",
                    "count",
                    "selector",
                    "destination",
                    "reveal",
                    "shuffle_after",
                ],
            )
            && map["reveal"].as_bool() == Some(true)
        {
            Some(LandPlacement::HandRevealed)
        } else {
            None
        };

        if let Some(placement) = placement {
            return Ok(Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLand {
                        search: LandSearch {
                            selector: land_selector,
                            placement,
                        },
                    },
                },
            });
        }
    }

    // 0..=2 basic lands: first tapped to battlefield, second to hand (V5+).
    if ctx.schema_version >= 5
        && is_basic_land_selector(selector)
        && min == 0
        && max == 2
        && dest == "hand"
        && map.get("reveal").and_then(Value::as_bool) == Some(true)
        && map.get("shuffle_before_placement").and_then(Value::as_bool) == Some(false)
        && as_u16(&map["schema_version"]) == Some(5)
    {
        if let Some(alloc) = map.get("allocation").and_then(Value::as_object) {
            if exact_keys(
                alloc,
                &[
                    "first_count",
                    "first_destination",
                    "first_tapped",
                    "remainder_destination",
                ],
            ) && as_u16(&alloc["first_count"]) == Some(1)
                && str_field(alloc, "first_destination") == Some("battlefield")
                && alloc["first_tapped"].as_bool() == Some(true)
                && str_field(alloc, "remainder_destination") == Some("hand")
            {
                return Ok(Operation::Library {
                    instruction: LibraryInstruction::Selection {
                        selection: LibrarySelection::SearchLand {
                            search: LandSearch {
                                selector: LandSelector::Basic,
                                placement: LandPlacement::FirstTappedSecondToHand,
                            },
                        },
                    },
                });
            }
        }
    }

    Err(err(
        "land search selector, split destination, reveal or shuffle timing is unsupported",
    ))
}

pub(super) fn lower_order_library_top(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_order_library_top_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) if ctx.schema_version >= 6 => {
            top_order::lower_order_library_top(ctx, map, targets, derivatives)
                .map_err(|_| existing_err)
        }
        Err(existing_err) => Err(existing_err),
    }
}

fn lower_order_library_top_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5 || !is_spell_source(ctx) || !targets.is_empty() {
        return Err(err(
            "order_library_top requires an untargeted V5+ resolving spell",
        ));
    }
    require_exact_keys(map, &["op", "player", "count"])?;
    if str_field(map, "player") != Some("$controller")
        || as_u16(&map["count"]) != Some(3)
        || ctx.current_instruction_index != Some(0)
    {
        return Err(err(
            "order_library_top requires exact count 3 at instruction index 0",
        ));
    }
    Ok(Operation::Library {
        instruction: LibraryInstruction::Selection {
            selection: LibrarySelection::OrderTop { count: 3 },
        },
    })
}

pub(super) fn lower_fixed_library_selection(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_fixed_library_selection_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) if ctx.schema_version >= 6 => {
            selection::lower_fixed_library_selection(
                ctx,
                map,
                targets,
                derivatives,
            )
            .map_err(|_| existing_err)
        }
        Err(existing_err) => Err(existing_err),
    }
}

fn lower_fixed_library_selection_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5 || !targets.is_empty() {
        return Err(err(
            "fixed_library_selection requires an untargeted V5+ resolving spell",
        ));
    }
    if ctx.schema_version >= 6 {
        let ab = require_ability(ctx)?;
        let allowed = LIBRARY_ACTION_EVENTS.contains(&(ab.event.as_str(), ab.active_zone.as_str()))
            || is_v6_damage_trigger(ctx)
            || matches!(
                (ab.event.as_str(), ab.active_zone.as_str()),
                ("step.begin", "battlefield")
            );
        if !allowed {
            return Err(err(
                "fixed_library_selection requires an untargeted V5+ resolving spell",
            ));
        }
    } else if !is_spell_source(ctx) {
        return Err(err(
            "fixed_library_selection requires an untargeted V5+ resolving spell",
        ));
    }
    require_exact_keys(
        map,
        &[
            "op",
            "player",
            "look_count",
            "minimum",
            "maximum",
            "predicate_groups",
            "selection_policy",
            "remainder_destination",
            "remainder_order",
            "public_reveal",
            "selected_reveal",
        ],
    )?;
    let look = as_positive_u16(&map["look_count"])
        .ok_or_else(|| err("fixed_library_selection look_count must be positive u16"))?;
    let min = as_u16(&map["minimum"])
        .ok_or_else(|| err("fixed_library_selection minimum must be u16"))?;
    let max = as_positive_u16(&map["maximum"])
        .ok_or_else(|| err("fixed_library_selection maximum must be positive u16"))?;
    let rest = match str_field(map, "remainder_destination") {
        Some("library_bottom") => LibraryRestDestination::Bottom,
        Some("graveyard") if ctx.schema_version >= 6 => LibraryRestDestination::Graveyard,
        _ => {
            return Err(err(
                "fixed_library_selection has unsupported remainder_destination",
            ));
        }
    };
    if min == 0 {
        if ctx.schema_version < 6 {
            return Err(err(
                "fixed_library_selection minimum 0 requires schema version 6+",
            ));
        }
        if str_field(map, "player") != Some("$controller")
            || max > look
            || str_field(map, "selection_policy") != Some("up_to_matching")
        {
            return Err(err(
                "fixed_library_selection minimum 0 requires `$controller`, max <= look, and `up_to_matching`",
            ));
        }
        let random_remainder = match str_field(map, "remainder_order") {
            Some("chosen") => false,
            Some("random") => true,
            _ => {
                return Err(err(
                    "fixed_library_selection has unsupported remainder_order",
                ));
            }
        };
        let public_reveal = req_bool(map, "public_reveal")?;
        let selected_reveal = req_bool(map, "selected_reveal")?;
        let groups = req_array(map, "predicate_groups")?;
        if groups.len() != 1 {
            return Err(err(
                "fixed_library_selection minimum 0 requires exactly one predicate group",
            ));
        }
        let group = groups[0]
            .as_array()
            .ok_or_else(|| err("fixed_library_selection predicate group must be an array"))?;
        if group.is_empty() || group.len() > MAX_ANY_OF_BRANCHES {
            return Err(err(
                "fixed_library_selection predicate group must have 1..=MAX_ANY_OF_BRANCHES entries",
            ));
        }
        let predicate = if group.len() == 1 {
            lower_object_predicate_ext(
                &group[0],
                Some(&[Zone::Library]),
                None,
                None,
                ctx.schema_version,
                true,
                true,
                false,
            )?
        } else {
            let mut any_of = Vec::with_capacity(group.len());
            for entry in group {
                any_of.push(lower_object_predicate_ext(
                    entry,
                    Some(&[Zone::Library]),
                    None,
                    None,
                    ctx.schema_version,
                    true,
                    true,
                    false,
                )?);
            }
            let pred = ObjectPredicate {
                zones: vec![Zone::Library],
                any_of,
                ..ObjectPredicate::default()
            };
            pred.validate().map_err(|e| err(e.to_string()))?;
            pred
        };
        return Ok(Operation::Library {
            instruction: LibraryInstruction::Selection {
                selection: LibrarySelection::TopFilteredToHandAndRest {
                    look_count: look,
                    minimum: 0,
                    maximum: max,
                    predicate,
                    rest,
                    random_remainder,
                    selected_reveal,
                    public_reveal,
                },
            },
        });
    }
    if str_field(map, "player") != Some("$controller")
        || min != max
        || min > look
        || map["predicate_groups"].as_array().map(Vec::len) != Some(0)
        || str_field(map, "selection_policy") != Some("fixed_any")
        || str_field(map, "remainder_order") != Some("chosen")
        || map["public_reveal"].as_bool() != Some(false)
        || map["selected_reveal"].as_bool() != Some(false)
    {
        return Err(err(
            "fixed_library_selection lacks exact private top-to-hand policy",
        ));
    }
    let selection = if rest == LibraryRestDestination::Bottom
        && min == 1
        && ((ctx.schema_version >= 6 && matches!(look, 2 | 3)) || look == 2)
    {
        LibrarySelection::TopToHand { look }
    } else if ctx.schema_version >= 6 {
        LibrarySelection::TopToHandAndRest {
            look,
            take: min,
            rest,
        }
    } else {
        return Err(err(
            "fixed_library_selection TopToHandAndRest requires schema version 6+",
        ));
    };
    Ok(Operation::Library {
        instruction: LibraryInstruction::Selection { selection },
    })
}

pub(super) fn lower_shuffle_controller_library(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_shuffle_controller_library_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) if ctx.schema_version >= 6 => {
            top_order::lower_shuffle_controller_library(
                ctx,
                map,
                targets,
                derivatives,
            )
            .map_err(|_| existing_err)
        }
        Err(existing_err) => Err(existing_err),
    }
}

fn lower_shuffle_controller_library_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5 || !is_spell_source(ctx) || !targets.is_empty() {
        return Err(err(
            "shuffle_controller_library requires an untargeted V5+ resolving spell",
        ));
    }
    require_exact_keys(map, &["op", "player"])?;
    if str_field(map, "player") != Some("$controller") || ctx.current_instruction_index != Some(1) {
        return Err(err(
            "optional shuffle lost its checked top-order and draw frame",
        ));
    }
    Ok(Operation::Library {
        instruction: LibraryInstruction::Shuffle,
    })
}

pub(super) fn lower_fixed_impulse_access(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_fixed_impulse_access_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) if ctx.schema_version >= 6 => {
            selection::lower_fixed_impulse_access(ctx, map, targets, derivatives)
                .map_err(|_| existing_err)
        }
        Err(existing_err) => Err(existing_err),
    }
}

fn lower_fixed_impulse_access_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5 || !targets.is_empty() {
        return Err(err(
            "fixed_impulse_access requires an untargeted V5+ resolving spell",
        ));
    }
    if ctx.schema_version >= 6 {
        let ab = require_ability(ctx)?;
        let allowed = LIBRARY_ACTION_EVENTS.contains(&(ab.event.as_str(), ab.active_zone.as_str()))
            || is_v6_damage_trigger(ctx)
            || matches!(
                (ab.event.as_str(), ab.active_zone.as_str()),
                ("step.begin", "battlefield")
                    | ("spell.cast", "battlefield")
                    | ("permanent.enter", "battlefield")
                    | ("creature.dies", "battlefield")
            );
        if !allowed {
            return Err(err(
                "fixed_impulse_access requires an untargeted V5+ resolving spell",
            ));
        }
        if str_field(map, "player") != Some("$controller") {
            return Err(err("fixed_impulse_access requires controller player"));
        }
        let count = as_u16(req_field(map, "count")?)
            .ok_or_else(|| err("fixed_impulse_access count must be u16"))?;
        if exact_keys(map, &["op", "player", "count", "duration"]) && matches!(count, 1 | 2) {
            let duration = match str_field(map, "duration") {
                Some("until_end_of_next_turn") => ImpulseDuration::UntilEndOfNextTurn,
                Some("until_end_of_turn") => ImpulseDuration::ThisTurn,
                _ => {
                    return Err(err(
                        "fixed_impulse_access requires until_end_of_turn or until_end_of_next_turn",
                    ));
                }
            };
            return Ok(Operation::Library {
                instruction: LibraryInstruction::ExileTopAndPermit {
                    count,
                    graveyard_free: false,
                    duration,
                },
            });
        }
        if is_spell_source(ctx)
            && exact_keys(
                map,
                &["op", "player", "count", "duration", "schema_version"],
            )
            && count == 3
            && str_field(map, "duration") == Some("until_end_of_next_turn")
            && as_u16(&map["schema_version"]) == Some(21)
            && ctx.has_capability("zone.impulse_access.graveyard_optional_price")
        {
            return Ok(Operation::Library {
                instruction: LibraryInstruction::ExileTopAndPermit {
                    count: 3,
                    graveyard_free: true,
                    duration: ImpulseDuration::UntilEndOfNextTurn,
                },
            });
        }
        return Err(err(
            "fixed_impulse_access has an unsupported count or version",
        ));
    }
    if !is_spell_source(ctx) {
        return Err(err(
            "fixed_impulse_access requires an untargeted V5+ resolving spell",
        ));
    }
    if str_field(map, "player") != Some("$controller")
        || str_field(map, "duration") != Some("until_end_of_next_turn")
    {
        return Err(err(
            "fixed_impulse_access requires controller until_end_of_next_turn",
        ));
    }
    let count = as_u16(req_field(map, "count")?)
        .ok_or_else(|| err("fixed_impulse_access count must be u16"))?;
    if exact_keys(map, &["op", "player", "count", "duration"]) && count == 2 {
        return Ok(Operation::Library {
            instruction: LibraryInstruction::ExileTopAndPermit {
                count: 2,
                graveyard_free: false,
                duration: ImpulseDuration::UntilEndOfNextTurn,
            },
        });
    }
    if exact_keys(
        map,
        &["op", "player", "count", "duration", "schema_version"],
    ) && count == 3
        && as_u16(&map["schema_version"]) == Some(21)
        && ctx.has_capability("zone.impulse_access.graveyard_optional_price")
    {
        return Ok(Operation::Library {
            instruction: LibraryInstruction::ExileTopAndPermit {
                count: 3,
                graveyard_free: true,
                duration: ImpulseDuration::UntilEndOfNextTurn,
            },
        });
    }
    Err(err(
        "fixed_impulse_access has an unsupported count or version",
    ))
}

pub(super) fn lower_reveal_land_or_hand(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6
        || !is_event_zone(ctx, "permanent.enter.self", "battlefield")
        || !targets.is_empty()
    {
        return Err(err(
            "reveal_controller_library_top_for_placement requires V6 self-entry trigger",
        ));
    }
    require_exact_keys(
        map,
        &[
            "op",
            "schema_version",
            "player",
            "required_type",
            "entry_optional",
            "fallback",
        ],
    )?;
    if as_u16(&map["schema_version"]) != Some(2)
        || str_field(map, "player") != Some("$controller")
        || str_field(map, "required_type") != Some("land")
        || map["entry_optional"].as_bool() != Some(false)
        || str_field(map, "fallback") != Some("hand")
    {
        return Err(err(
            "reveal_controller_library_top_for_placement has malformed fields",
        ));
    }
    Ok(Operation::Library {
        instruction: LibraryInstruction::RevealLandOrHand,
    })
}

pub(super) fn lower_choose_cards_apnap(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("any_number_sacrifice_result") {
        return super::super::choose_option::apnap_sacrifice::lower_any_number_sacrifice_result(
            ctx,
            map,
            targets,
            derivatives,
        );
    }
    match lower_choose_cards_apnap_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            super::super::choose_option::apnap::lower_choose_cards_apnap_w7(ctx, map, targets, derivatives)
                .or_else(|_| {
                    crate::lowering::choose_option::apnap_draw_hand::lower_choose_cards_apnap_target_info(
                        ctx,
                        map,
                        targets,
                        derivatives,
                    )
                })
                .map_err(|_| existing_err)
        }
    }
}

fn lower_choose_cards_apnap_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    // Ezuri's Predation: created_token_fights payload is encoded on choose_cards_apnap.
    if map.contains_key("created_token_fights") {
        return lower_created_token_fights(ctx, map, targets, derivatives);
    }
    if ctx.schema_version < 5 {
        return Err(err("choose_cards_apnap requires schema version 5+"));
    }

    // Still-unsupported sub-shapes fail closed with exact missing variant names.
    match (str_field(map, "zone"), str_field(map, "then")) {
        (Some("library"), Some("hand" | "battlefield" | "top" | "tutor")) => {
            return fail_missing_variant(
                "choose_cards_apnap tutor",
                "LibrarySelection::TutorPredicate",
            );
        }
        (Some("hand"), Some("reveal" | "inspect" | "view")) => {
            return fail_missing_variant(
                "choose_cards_apnap hand inspection",
                "Operation::InspectHand",
            );
        }
        _ => {}
    }

    // V6 discard-all shorthand for controller's hand.
    if ctx.schema_version >= 6
        && str_field(map, "zone") == Some("hand")
        && str_field(map, "then") == Some("discard_all")
    {
        if !targets.is_empty() {
            return Err(err("choose_cards_apnap discard_all requires no targets"));
        }
        let is_controller = match map.get("players") {
            Some(Value::String(s)) => s == "$controller",
            Some(Value::Array(arr)) => arr.len() == 1 && arr[0].as_str() == Some("$controller"),
            _ => false,
        };
        if !is_controller {
            return Err(err("choose_cards_apnap discard_all requires `$controller`"));
        }
        return Ok(Operation::SelectFromHand {
            instruction: HandSelection::DiscardAll,
        });
    }

    // Preserve the V5 closed private one-player controller hand discard fast path.
    // On schema v6+, this closed target-independent controller discard may also
    // follow a targeted instruction in the same ability (e.g. Statute of Denial).
    if (targets.is_empty() || ctx.schema_version >= 6)
        && !(ctx.schema_version >= 6 && map.get("count").is_some_and(Value::is_object))
        && exact_keys(
            map,
            &[
                "actor",
                "count",
                "hidden",
                "op",
                "players",
                "predicate",
                "prompt",
                "then",
                "zone",
            ],
        )
        && str_field(map, "actor") == Some("$controller")
        && str_field(map, "zone") == Some("hand")
        && map["hidden"].as_bool() == Some(true)
        && str_field(map, "then") == Some("discard")
        && map["prompt"].is_string()
        && map["players"]
            .as_array()
            .is_some_and(|p| p.len() == 1 && p[0].as_str() == Some("$controller"))
    {
        let count = as_u16(&map["count"]).ok_or_else(|| err("discard count must be u16"))?;
        let predicate = lower_object_predicate_ext(
            &map["predicate"],
            None,
            None,
            None,
            ctx.schema_version,
            false,
            false,
            false,
        )?;
        let hand_only = ObjectPredicate {
            zones: vec![Zone::Hand],
            ..ObjectPredicate::default()
        };
        if predicate == hand_only && matches!(count, 1 | 2) {
            return Ok(Operation::SelectFromHand {
                instruction: HandSelection::Discard { count },
            });
        }
    }

    // General V6 lowering to Operation::ChooseCardsApnap.
    if ctx.schema_version < 6 {
        return Err(err("general choose_cards_apnap requires schema version 6+"));
    }
    const ALLOWED_KEYS: &[&str] = &[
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
    ];
    for key in map.keys() {
        if !ALLOWED_KEYS.contains(&key.as_str()) {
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
        other => {
            return Err(err(format!(
                "choose_cards_apnap has unsupported action {other:?}"
            )));
        }
    };
    let players = match req_field(map, "players")? {
        Value::String(s) if s == "all" => RecipientRef::AllPlayers,
        Value::String(s) if s == "opponents" => RecipientRef::Opponents,
        Value::String(s) if s == "$controller" => RecipientRef::Controller,
        Value::String(s) if s == "$context.target" => {
            let ab = require_ability(ctx)?;
            if matches!(ab.event.as_str(), "resolve" | "activate") {
                return Err(err(
                    "choose_cards_apnap `$context.target` requires a triggered occurrence context",
                ));
            }
            if let Some(t) = map.get("target") {
                if t.as_str() != Some("$context.target") {
                    return Err(err(
                        "choose_cards_apnap `target` must match `$context.target`",
                    ));
                }
            }
            RecipientRef::ContextPlayer
        }
        Value::String(s) if s == "$context.defending_player" => {
            let ab = require_ability(ctx)?;
            if !matches!(ab.event.as_str(), "creature.attacks" | "creature.attacks.self") {
                return Err(err(
                    "choose_cards_apnap `$context.defending_player` requires an attack trigger event",
                ));
            }
            if let Some(t) = map.get("target") {
                if t.as_str() != Some("$context.defending_player") {
                    return Err(err(
                        "choose_cards_apnap `target` must match `$context.defending_player`",
                    ));
                }
            }
            RecipientRef::DeclaredAttack
        }
        other @ Value::String(s) => {
            let ab = require_ability(ctx)?;
            let recipient = crate::lowering::layouts_extra::type_lines::resolve_apnap_player_entry_lossless(
                other,
                &ab.event,
                ctx.schema_version,
            )?;
            if recipient == (RecipientRef::TargetController { slot: 0 }) && targets.len() != 1 {
                return Err(err(
                    "target-controller choose_cards_apnap requires exactly one target",
                ));
            }
            if let Some(t) = map.get("target") {
                if t.as_str() != Some(s.as_str()) {
                    return Err(err(format!(
                        "choose_cards_apnap `target` must match `{s}`"
                    )));
                }
            }
            recipient
        }
        Value::Array(arr) if arr.len() == 1 => match arr[0].as_str() {
            Some("all") => RecipientRef::AllPlayers,
            Some("opponents") => RecipientRef::Opponents,
            Some("$controller") => RecipientRef::Controller,
            Some("$context.target") => {
                let ab = require_ability(ctx)?;
                if matches!(ab.event.as_str(), "resolve" | "activate") {
                    return Err(err(
                        "choose_cards_apnap `$context.target` requires a triggered occurrence context",
                    ));
                }
                if let Some(t) = map.get("target") {
                    if t.as_str() != Some("$context.target") {
                        return Err(err(
                            "choose_cards_apnap `target` must match `$context.target`",
                        ));
                    }
                }
                RecipientRef::ContextPlayer
            }
            Some("$context.defending_player") => {
                let ab = require_ability(ctx)?;
                if !matches!(ab.event.as_str(), "creature.attacks" | "creature.attacks.self") {
                    return Err(err(
                        "choose_cards_apnap `$context.defending_player` requires an attack trigger event",
                    ));
                }
                if let Some(t) = map.get("target") {
                    if t.as_str() != Some("$context.defending_player") {
                        return Err(err(
                            "choose_cards_apnap `target` must match `$context.defending_player`",
                        ));
                    }
                }
                RecipientRef::DeclaredAttack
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
            other => {
                let ab = require_ability(ctx)?;
                let recipient = crate::lowering::layouts_extra::type_lines::resolve_apnap_player_entry_lossless(
                    &arr[0],
                    &ab.event,
                    ctx.schema_version,
                )?;
                if recipient == (RecipientRef::TargetController { slot: 0 }) && targets.len() != 1 {
                    return Err(err(
                        "target-controller choose_cards_apnap requires exactly one target",
                    ));
                }
                if let (Some(t), Some(entry_str)) = (map.get("target"), other) {
                    if t.as_str() != Some(entry_str) {
                        return Err(err(format!(
                            "choose_cards_apnap `target` must match `{entry_str}`"
                        )));
                    }
                }
                recipient
            }
        },
        _ => return Err(err("choose_cards_apnap has unsupported `players` selector")),
    };
    if !matches!(
        players,
        RecipientRef::AnnouncedTarget { slot: 0 } | RecipientRef::TargetController { slot: 0 }
    ) && !targets.is_empty()
    {
        return Err(err("untargeted choose_cards_apnap does not accept targets"));
    }
    let hidden = match map.get("hidden") {
        None => false,
        Some(v) => v
            .as_bool()
            .ok_or_else(|| err("choose_cards_apnap `hidden` must be a boolean"))?,
    };
    let (count, count_expr, alternative_discard) = {
        let count_val = req_field(map, "count")?;
        if count_val.is_object() {
            match count_val.get("kind").and_then(Value::as_str) {
                Some("half_quantity") => {
                    let expr =
                        crate::lowering::quantities::lower_amount(count_val, ctx.schema_version)?;
                    (1u16, Some(expr), None)
                }
                Some("alternative_discard_count") => {
                    let alt = lower_alternative_discard_count(
                        count_val,
                        zone,
                        action,
                        hidden,
                        ctx.schema_version,
                    )?;
                    (1u16, None, Some(alt))
                }
                _ => {
                    let expr = crate::lowering::quantities::paid_object_activation::lower_verified_paid_object_amount(
                        ctx, count_val,
                    )?;
                    if !crate::lowering::quantities::paid_object_activation::contains_paid_object_binding(&expr) {
                        return Err(err(
                            "choose_cards_apnap dynamic `count` supports only verified paid-object bindings, half_quantity, or alternative_discard_count",
                        ));
                    }
                    (1u16, Some(expr), None)
                }
            }
        } else {
            let fixed = as_positive_u16(count_val)
                .ok_or_else(|| err("choose_cards_apnap `count` must be a positive u16"))?;
            (fixed, None, None)
        }
    };
    let predicate = lower_object_predicate_ext(
        req_field(map, "predicate")?,
        Some(&[zone.as_zone()]),
        None,
        None,
        ctx.schema_version,
        true,
        true,
        true,
    )?;
    let selection = ApnapSelection {
        players,
        zone,
        predicate,
        count,
        count_expr,
        alternative_discard,
        minimum: None,
        hidden,
        action,
    };
    selection
        .validate()
        .map_err(|_| err("choose_cards_apnap failed ApnapSelection::validate"))?;
    Ok(Operation::ChooseCardsApnap { selection })
}

fn lower_alternative_discard_count(
    value: &Value,
    zone: ApnapZone,
    action: ApnapAction,
    hidden: bool,
    schema_version: u16,
) -> LoweringResult<AlternativeDiscardSpec> {
    if schema_version < 6 {
        return Err(err(
            "alternative_discard_count requires schema version 6+",
        ));
    }
    if zone != ApnapZone::Hand || action != ApnapAction::Discard || !hidden {
        return Err(err(
            "alternative_discard_count requires hidden hand discard",
        ));
    }
    let map = value
        .as_object()
        .ok_or_else(|| err("alternative_discard_count must be an object"))?;
    if !exact_keys(
        map,
        &["fallback_count", "kind", "qualifying_queries", "schema_version"],
    ) {
        return Err(err(
            "alternative_discard_count has missing or unexpected fields",
        ));
    }
    if as_u16(&map["schema_version"]) != Some(1) {
        return Err(err("alternative_discard_count requires schema_version 1"));
    }
    let fallback_count = as_positive_u16(&map["fallback_count"]).ok_or_else(|| {
        err("alternative_discard_count `fallback_count` must be a positive u16")
    })?;
    let raw_queries = map["qualifying_queries"]
        .as_array()
        .filter(|items| !items.is_empty())
        .ok_or_else(|| {
            err("alternative_discard_count requires non-empty `qualifying_queries`")
        })?;
    let mut qualifying_queries = Vec::with_capacity(raw_queries.len());
    for raw in raw_queries {
        qualifying_queries.push(lower_object_predicate_ext(
            raw,
            Some(&[Zone::Hand]),
            None,
            None,
            schema_version,
            true,
            true,
            true,
        )?);
    }
    let spec = AlternativeDiscardSpec {
        fallback_count,
        qualifying_queries,
    };
    spec.validate()
        .map_err(|_| err("alternative_discard_count failed validation"))?;
    Ok(spec)
}

pub(super) fn lower_discard_all(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 || !targets.is_empty() {
        return Err(err("discard_all requires V6 and no targets"));
    }
    require_event_zone_or_v6_damage(ctx, LIBRARY_SPLIT_EVENTS)?;
    require_exact_keys(map, &["op", "player"])?;
    if str_field(map, "player") != Some("$controller") {
        return Err(err("discard_all requires `$controller`"));
    }
    Ok(Operation::SelectFromHand {
        instruction: HandSelection::DiscardAll,
    })
}

pub(super) fn lower_put_card_from_hand(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_put_card_from_hand_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) if !targets.is_empty() => {
            crate::lowering::instructions::zone_moves::from_hand::lower_put_card_from_hand_targeted(
                ctx,
                map,
                targets,
                derivatives,
            )
            .map_err(|_| existing_err)
        }
        Err(existing_err) => Err(existing_err),
    }
}

fn object_predicate_to_library_card_filter(
    predicate: &ObjectPredicate,
) -> LoweringResult<LibraryCardFilter> {
    let ObjectPredicate {
        zones,
        controller,
        controller_seat,
        owner,
        excluded_controllers,
        types_all,
        types_any,
        types_none,
        kindred,
        token,
        commander,
        tapped,
        combat_state,
        include_phased_out,
        known_to_actor,
        controlled_by_nonowner,
        subtypes_all,
        subtypes_any,
        subtypes_none,
        supertypes_all,
        supertypes_none,
        colors_all,
        colors_any,
        colors_none,
        colorless,
        minimum_color_count,
        keywords_all,
        keywords_none,
        legendary,
        power,
        toughness,
        equal_power_toughness,
        mana_value,
        counter_absence,
        state_predicate,
        any_of,
        exclude_source,
        is_source,
        exclude_attached_object,
        is_source_attached_object,
        damage_history,
        literal_name,
        target_predicate,
    } = predicate;

    if zones != &[Zone::Hand] {
        return Err(err(
            "put_card_from_hand requires a Zone::Hand query",
        ));
    }
    if *controller != ControllerRelation::Any {
        return Err(err(
            "put_card_from_hand does not support controller relation filters",
        ));
    }
    if controller_seat.is_some()
        || owner.is_some()
        || !excluded_controllers.is_empty()
        || !kindred.is_empty()
        || token.is_some()
        || commander.is_some()
        || tapped.is_some()
        || combat_state.is_some()
        || *include_phased_out
        || known_to_actor.is_some()
        || *controlled_by_nonowner
        || !subtypes_none.is_empty()
        || !colors_all.is_empty()
        || !colors_none.is_empty()
        || minimum_color_count.is_some()
        || !keywords_none.is_empty()
        || legendary.is_some()
        || power.is_some()
        || toughness.is_some()
        || *equal_power_toughness
        || counter_absence.is_some()
        || state_predicate.is_some()
        || *exclude_source
        || *is_source
        || *exclude_attached_object
        || is_source_attached_object.is_some()
        || damage_history.is_some()
        || target_predicate.is_some()
    {
        return Err(err(
            "put_card_from_hand predicate uses a field not representable by LibraryCardFilter",
        ));
    }

    let mut lowered_any_of = Vec::with_capacity(any_of.len());
    for branch in any_of {
        lowered_any_of.push(object_predicate_to_library_card_filter(branch)?);
    }

    let names = literal_name
        .iter()
        .cloned()
        .collect::<Vec<_>>();

    Ok(LibraryCardFilter {
        types_all: types_all.clone(),
        types_any: types_any.clone(),
        subtypes_all: subtypes_all.clone(),
        subtypes_any: subtypes_any.clone(),
        supertypes_all: supertypes_all.clone(),
        colors_any: colors_any.clone(),
        colorless: *colorless,
        names,
        mana_value: mana_value.clone(),
        mana_value_at_most_announced_x: false,
        mana_value_equal_discarded_source: false,
        any_of: lowered_any_of,
        excluded_types: types_none.clone(),
        excluded_supertypes: supertypes_none.clone(),
        keywords_all: keywords_all
            .iter()
            .map(|keyword| keyword.label().to_lowercase())
            .collect(),
        keywords_any: Vec::new(),
    })
}

fn lower_put_card_from_hand_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5 || !targets.is_empty() {
        return Err(err("put_card_from_hand requires V5+ and no targets"));
    }
    let allowed = if ctx.schema_version >= 6 {
        &[
            ("resolve", "stack"),
            ("permanent.enter.self", "battlefield"),
            ("permanent.enter", "battlefield"),
            ("creature.attacks", "battlefield"),
            ("land.played", "battlefield"),
            ("land.enter", "battlefield"),
            ("spell.cast", "battlefield"),
            ("step.begin", "battlefield"),
            ("card.second_draw", "battlefield"),
            ("activate", "battlefield"),
        ][..]
    } else {
        &[("resolve", "stack")][..]
    };
    require_event_zone_or_v6_damage(ctx, allowed)?;
    if ctx.schema_version >= 6 && str_field(map, "destination") == Some("library_top") {
        require_exact_keys(map, &["op", "player", "destination", "count"])?;
        if str_field(map, "player") != Some("$controller") {
            return Err(err("put_card_from_hand library_top requires `$controller`"));
        }
        let count = as_positive_u16(&map["count"])
            .ok_or_else(|| err("put_card_from_hand library_top count must be positive u16"))?;
        return Ok(Operation::SelectFromHand {
            instruction: HandSelection::PutCardToLibraryTop { count },
        });
    }
    require_exact_keys(map, &["op", "player", "query", "tapped"])?;
    let tapped = req_bool(map, "tapped")?;
    if tapped && ctx.schema_version < 6 {
        return Err(err(
            "put_card_from_hand with `tapped: true` requires schema version 6+",
        ));
    }
    let predicate = lower_object_predicate_ext(
        &map["query"],
        None,
        None,
        None,
        ctx.schema_version,
        false,
        false,
        ctx.schema_version >= 6,
    )?;
    if str_field(map, "player") != Some("$controller") {
        return Err(err(
            "put_card_from_hand requires controller's hand land query",
        ));
    }
    let hand_land = ObjectPredicate {
        zones: vec![Zone::Hand],
        types_all: vec![CardType::Land],
        ..ObjectPredicate::default()
    };
    if predicate == hand_land {
        return Ok(Operation::SelectFromHand {
            instruction: if tapped {
                HandSelection::PutLandTapped
            } else {
                HandSelection::PutLand
            },
        });
    }
    if ctx.schema_version < 6 {
        return Err(err(
            "put_card_from_hand requires controller's hand land query",
        ));
    }
    let filter = object_predicate_to_library_card_filter(&predicate)?;
    filter.validate().map_err(|e| err(e.to_string()))?;
    Ok(Operation::SelectFromHand {
        instruction: HandSelection::PutCard { filter, tapped },
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_mill_ctx_data(event: &str, active_zone: &str) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("mill-card:{event}:front:n1"),
            ability_id: format!("mill-card:{event}:front:n1"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: active_zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec!["zone.mill.fixed".to_string()],
            coverage: vec!["generated_oracle_ir".to_string()],
            effects: vec![],
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let type_line = if event == "resolve" {
            "Sorcery"
        } else {
            "Creature"
        }
        .to_string();
        let record = CardRecord {
            oracle_id: "mill-card".to_string(),
            name: "Mill Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: type_line.clone(),
            mana_cost: Some("{1}{U}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "mill-card".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                type_line,
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    #[test]
    fn lower_mill_base_lowers_fixed_defending_player_and_target_current_controller() {
        let (atk_rec, atk_prog) = make_mill_ctx_data("creature.attacks", "battlefield");
        let atk_base = LoweringContext::new(&atk_rec, &atk_prog, 6);
        let atk_ctx = atk_base
            .for_ability(&atk_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let atk_json = json!({
            "op": "mill",
            "player": "$context.defending_player",
            "count": 3
        });
        let mut derivs = Vec::new();
        assert_eq!(
            lower_mill_base(&atk_ctx, atk_json.as_object().unwrap(), &[], &mut derivs).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Mill {
                    count: 3,
                    player: MillPlayer::DefendingPlayer,
                },
            }
        );

        let (res_rec, res_prog) = make_mill_ctx_data("resolve", "stack");
        let res_base = LoweringContext::new(&res_rec, &res_prog, 6);
        let res_ctx = res_base
            .for_ability(&res_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        // Non-attack event rejects defending_player in lower_mill_base.
        assert!(lower_mill_base(&res_ctx, atk_json.as_object().unwrap(), &[], &mut derivs).is_err());

        // Fixed target.current_controller.0 lowers for non-player target at slot 0.
        let tc_json = json!({
            "op": "mill",
            "player": "$target.current_controller.0",
            "count": 2
        });
        assert_eq!(
            lower_mill_base(
                &res_ctx,
                tc_json.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut derivs,
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Mill {
                    count: 2,
                    player: MillPlayer::TargetCurrentController { slot: 0 },
                },
            }
        );
        // Player target is rejected for target.current_controller.0.
        assert!(
            lower_mill_base(
                &res_ctx,
                tc_json.as_object().unwrap(),
                &[TargetRequirement::Player],
                &mut derivs,
            )
            .is_err()
        );
    }

    #[test]
    fn lower_mill_base_routes_dynamic_counts_into_w8_inst_mill_draw_life() {
        let (rec, prog) = make_mill_ctx_data("resolve", "stack");
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let half_down = json!({
            "op": "mill",
            "player": "$target.0",
            "count": { "kind": "half_quantity", "divisor": 2, "rounding": "down", "schema_version": 1 }
        });
        let mut half_derivs = Vec::new();
        assert_eq!(
            lower_mill_base(
                &ctx,
                half_down.as_object().unwrap(),
                &[TargetRequirement::Player],
                &mut half_derivs,
            )
            .expect("half_quantity mill lowers"),
            Operation::Library {
                instruction: LibraryInstruction::MillAmount {
                    amount: _np_rules_native::game::artifacts::quantity::AmountExpr::FractionOfSubject {
                        divisor: 2,
                        rounding: _np_rules_native::game::artifacts::quantity::RoundingMode::Down,
                    },
                    player: MillPlayer::Target { slot: 0 },
                },
            }
        );

        let life_count = json!({
            "op": "mill",
            "player": "$target.0",
            "count": { "kind": "current_controller_life_effect_amount", "coefficient": 1, "schema_version": 1 }
        });
        let mut life_derivs = Vec::new();
        assert_eq!(
            lower_mill_base(
                &ctx,
                life_count.as_object().unwrap(),
                &[TargetRequirement::Player],
                &mut life_derivs,
            )
            .expect("current_controller_life_effect_amount mill lowers"),
            Operation::Library {
                instruction: LibraryInstruction::MillAmount {
                    amount: _np_rules_native::game::artifacts::quantity::AmountExpr::PublicQuery {
                        quantity: _np_rules_native::game::artifacts::quantity::QueryQuantity {
                            domain: _np_rules_native::game::artifacts::quantity::QueryDomain::ControllerLifeTotal,
                            predicate: _np_rules_native::game::artifacts::object_predicate::ObjectPredicate::default(),
                            reduction: _np_rules_native::game::artifacts::quantity::QueryReduction::Count,
                        },
                        read: _np_rules_native::game::artifacts::quantity::ObjectRead::Current,
                    },
                    player: MillPlayer::Target { slot: 0 },
                },
            }
        );

        let dynamic_counts = [
            json!({ "kind": "scalar_effect_amount", "origin": "source_characteristic", "characteristic": "power", "coefficient": 1, "schema_version": 1 }),
            json!({ "kind": "public_query_effect_amount", "coefficient": 1, "quantity": { "kind": "count" }, "schema_version": 1 }),
            json!("$context.amount"),
        ];
        for count in dynamic_counts {
            let map = json!({
                "op": "mill",
                "player": "$target.0",
                "count": count
            });
            let mut derivs = Vec::new();
            let err_msg = lower_mill_base(
                &ctx,
                map.as_object().unwrap(),
                &[TargetRequirement::Player],
                &mut derivs,
            )
            .unwrap_err()
            .to_string();
            assert!(
                err_msg.contains("mill amount lowering failed")
                    || err_msg.contains("requires LibraryInstruction::Mill dynamic/followup extension"),
                "unexpected error for dynamic count {count}: {err_msg}"
            );
        }

        // cast_x_effect_amount lowers directly via w8_inst_mill_draw_life into MillAmount.
        let cast_x = json!({
            "op": "mill",
            "player": "$target.0",
            "count": { "kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1 }
        });
        let mut derivs = Vec::new();
        let lowered = lower_mill_base(
            &ctx,
            cast_x.as_object().unwrap(),
            &[TargetRequirement::Player],
            &mut derivs,
        )
        .expect("cast_x_effect_amount mill lowers");
        assert!(matches!(
            lowered,
            Operation::Library {
                instruction: LibraryInstruction::MillAmount { .. }
            }
        ));

        // Malformed dynamic count fails closed via w8 parser rather than generic u16 error.
        let bad_dyn = json!({
            "op": "mill",
            "player": "$controller",
            "count": { "kind": "unknown_dynamic_kind", "schema_version": 1 }
        });
        let mut derivs = Vec::new();
        let bad_msg = lower_mill_base(&ctx, bad_dyn.as_object().unwrap(), &[], &mut derivs)
            .unwrap_err()
            .to_string();
        assert!(
            bad_msg.contains("unsupported mill.count.kind"),
            "unexpected error for malformed dynamic count: {bad_msg}"
        );

        // Zero count still returns the existing positive-u16 error.
        let zero = json!({
            "op": "mill",
            "player": "$controller",
            "count": 0
        });
        let zero_msg = lower_mill_base(&ctx, zero.as_object().unwrap(), &[], &mut derivs)
            .unwrap_err()
            .to_string();
        assert!(zero_msg.contains("mill count must be a positive u16"));

        // Schema v5 does not route dynamic counts into w8 (v6+ gated).
        let v5_base = LoweringContext::new(&rec, &prog, 5);
        let v5_ctx = v5_base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let v5_dyn = json!({
            "op": "mill",
            "player": "$controller",
            "count": { "kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1 }
        });
        let v5_msg = lower_mill_base(&v5_ctx, v5_dyn.as_object().unwrap(), &[], &mut derivs)
            .unwrap_err()
            .to_string();
        assert!(v5_msg.contains("mill count must be a positive u16"));
    }

    #[test]
    fn lower_put_card_from_hand_base_admits_v6_battlefield_triggers() {
        let hand_land_query = json!({
            "colors_all": [],
            "colors_any": [],
            "controller": null,
            "exclude_ref": null,
            "excluded_types": [],
            "include_phased_out": false,
            "keywords_all": [],
            "known_to_actor": null,
            "owner": null,
            "subtypes_all": [],
            "supertypes_all": [],
            "tapped": null,
            "token": null,
            "types_all": ["land"],
            "types_any": [],
            "zones": ["hand"]
        });

        for event in [
            "permanent.enter",
            "creature.attacks",
            "land.played",
            "land.enter",
            "spell.cast",
            "step.begin",
            "card.second_draw",
        ] {
            let (rec, prog) = make_mill_ctx_data(event, "battlefield");
            let v6_base = LoweringContext::new(&rec, &prog, 6);
            let v6_ctx = v6_base
                .for_ability(&prog.abilities[0])
                .unwrap()
                .for_instruction(0);

            for (tapped, expected) in [
                (false, HandSelection::PutLand),
                (true, HandSelection::PutLandTapped),
            ] {
                let node = json!({
                    "op": "put_card_from_hand",
                    "player": "$controller",
                    "query": hand_land_query,
                    "tapped": tapped
                });
                let mut derivs = Vec::new();
                assert_eq!(
                    lower_put_card_from_hand_base(
                        &v6_ctx,
                        node.as_object().unwrap(),
                        &[],
                        &mut derivs,
                    )
                    .unwrap(),
                    Operation::SelectFromHand {
                        instruction: expected
                    },
                    "event {event} tapped={tapped} should lower"
                );
            }

            // Schema v5 remains gated to resolve@stack.
            let v5_base = LoweringContext::new(&rec, &prog, 5);
            let v5_ctx = v5_base
                .for_ability(&prog.abilities[0])
                .unwrap()
                .for_instruction(0);
            let node = json!({
                "op": "put_card_from_hand",
                "player": "$controller",
                "query": hand_land_query,
                "tapped": false
            });
            let mut derivs = Vec::new();
            assert!(
                lower_put_card_from_hand_base(
                    &v5_ctx,
                    node.as_object().unwrap(),
                    &[],
                    &mut derivs,
                )
                .is_err(),
                "event {event} must stay rejected under schema v5"
            );
        }

        // Non-land queries and followup shapes remain fail-closed under v6.
        let (rec, prog) = make_mill_ctx_data("step.begin", "battlefield");
        let v6_base = LoweringContext::new(&rec, &prog, 6);
        let v6_ctx = v6_base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();
        let creature_node = json!({
            "op": "put_card_from_hand",
            "player": "$controller",
            "query": {
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "subtypes_all": [],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": ["creature"],
                "types_any": [],
                "zones": ["hand"]
            },
            "tapped": false
        });
        assert_eq!(
            lower_put_card_from_hand_base(
                &v6_ctx,
                creature_node.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .unwrap(),
            Operation::SelectFromHand {
                instruction: HandSelection::PutCard {
                    filter: LibraryCardFilter {
                        types_all: vec![CardType::Creature],
                        ..LibraryCardFilter::default()
                    },
                    tapped: false,
                },
            }
        );
        let followup_node = json!({
            "op": "put_card_from_hand",
            "player": "$controller",
            "query": hand_land_query,
            "tapped": true,
            "followup": { "kind": "draw_and_repeat" }
        });
        assert!(
            lower_put_card_from_hand_base(
                &v6_ctx,
                followup_node.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .is_err()
        );
    }

    #[test]
    fn lower_put_card_from_hand_base_lowers_put_card_filters_and_keeps_land_fast_path() {
        let mut derivs = Vec::new();
        let hand_query = |types_all: Value, subtypes_all: Value| {
            json!({
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "subtypes_all": subtypes_all,
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": types_all,
                "types_any": [],
                "zones": ["hand"]
            })
        };

        // Stoneforge Mystic: equipment card from hand onto battlefield.
        let (sf_rec, sf_prog) = make_mill_ctx_data("activate", "battlefield");
        let sf_base = LoweringContext::new(&sf_rec, &sf_prog, 6);
        let sf_ctx = sf_base
            .for_ability(&sf_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let stoneforge = json!({
            "op": "put_card_from_hand",
            "player": "$controller",
            "query": hand_query(json!(["artifact"]), json!(["equipment"])),
            "tapped": false
        });
        assert_eq!(
            lower_put_card_from_hand_base(
                &sf_ctx,
                stoneforge.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .unwrap(),
            Operation::SelectFromHand {
                instruction: HandSelection::PutCard {
                    filter: LibraryCardFilter {
                        types_all: vec![CardType::Artifact],
                        subtypes_all: vec!["equipment".to_string()],
                        ..LibraryCardFilter::default()
                    },
                    tapped: false,
                },
            }
        );

        // Elvish Piper: creature card from hand onto battlefield.
        let piper = json!({
            "op": "put_card_from_hand",
            "player": "$controller",
            "query": hand_query(json!(["creature"]), json!([])),
            "tapped": false
        });
        assert_eq!(
            lower_put_card_from_hand_base(
                &sf_ctx,
                piper.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .unwrap(),
            Operation::SelectFromHand {
                instruction: HandSelection::PutCard {
                    filter: LibraryCardFilter {
                        types_all: vec![CardType::Creature],
                        ..LibraryCardFilter::default()
                    },
                    tapped: false,
                },
            }
        );

        // Elvish Pioneer: land card from hand onto battlefield tapped (preserves PutLandTapped).
        let (ep_rec, ep_prog) = make_mill_ctx_data("permanent.enter.self", "battlefield");
        let ep_base = LoweringContext::new(&ep_rec, &ep_prog, 6);
        let ep_ctx = ep_base
            .for_ability(&ep_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let pioneer = json!({
            "op": "put_card_from_hand",
            "player": "$controller",
            "query": hand_query(json!(["land"]), json!([])),
            "tapped": true
        });
        assert_eq!(
            lower_put_card_from_hand_base(
                &ep_ctx,
                pioneer.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .unwrap(),
            Operation::SelectFromHand {
                instruction: HandSelection::PutLandTapped,
            }
        );

        // Goblin Lackey: permanent_subtype_hand_query lowers into PutCard.
        let (gl_rec, gl_prog) = make_mill_ctx_data("creature.attacks", "battlefield");
        let gl_base = LoweringContext::new(&gl_rec, &gl_prog, 6);
        let gl_ctx = gl_base
            .for_ability(&gl_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let lackey = json!({
            "op": "put_card_from_hand",
            "player": "$controller",
            "query": {
                "kind": "permanent_subtype_hand_query",
                "schema_version": 1,
                "subtype": "goblin"
            },
            "tapped": false
        });
        assert_eq!(
            lower_put_card_from_hand_base(
                &gl_ctx,
                lackey.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .unwrap(),
            Operation::SelectFromHand {
                instruction: HandSelection::PutCard {
                    filter: LibraryCardFilter {
                        types_any: vec![
                            CardType::Land,
                            CardType::Creature,
                            CardType::Artifact,
                            CardType::Enchantment,
                            CardType::Planeswalker,
                            CardType::Battle,
                        ],
                        subtypes_any: vec!["goblin".to_string()],
                        ..LibraryCardFilter::default()
                    },
                    tapped: false,
                },
            }
        );
    }

    #[test]
    fn lower_search_surfaces_search_ext_errors_without_masking_unmatched() {
        let (rec, prog) = make_mill_ctx_data("resolve", "stack");
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let mut derivs = Vec::new();

        // Sibling land search with unsupported subtype surfaces the real ext error.
        let bad_sibling = json!({
            "count": {"minimum": 1, "maximum": 1},
            "destination": "battlefield",
            "enters_tapped_override": true,
            "op": "search",
            "selector": {"subtypes_any": ["gate"], "types": ["land"]},
            "shuffle_after": true,
            "zone": "library"
        });
        let sibling_err = lower_search(
            &ctx,
            bad_sibling.as_object().unwrap(),
            &[TargetRequirement::Player],
            &mut derivs,
        )
        .unwrap_err();
        assert_eq!(
            sibling_err.message,
            "targeted-sibling land search subtype \"gate\" is outside admitted LandSelector variants"
        );

        // Partner-with entry search with wrong/missing target surfaces the real ext error.
        let bad_partner = json!({
            "count": {"minimum": 0, "maximum": 1},
            "destination": "hand",
            "op": "search",
            "optional": true,
            "searching_player": "$target.0",
            "selector": {"names": ["Ley Weaver"]},
            "shuffle_after": true,
            "zone": "library"
        });
        let partner_err = lower_search(
            &ctx,
            bad_partner.as_object().unwrap(),
            &[],
            &mut derivs,
        )
        .unwrap_err();
        assert_eq!(
            partner_err.message,
            "partner-with entry search requires one player or opponent target and one exact card name"
        );

        // Unmatched shape preserves lower_search_w9's error.
        let unmatched = json!({
            "op": "search",
            "zone": "graveyard",
            "shuffle_after": false
        });
        let unmatched_err = lower_search(
            &ctx,
            unmatched.as_object().unwrap(),
            &[],
            &mut derivs,
        )
        .unwrap_err();
        assert_eq!(
            unmatched_err.message,
            "search requires untargeted library search with shuffle_after: true"
        );

        // Direct selector check: partner-with wrong-variant error does not mask sibling error.
        let chosen = surface_search_ext_error(
            LoweringError::native("w9 err"),
            LoweringError::native("sibling detail"),
            LoweringError::native(search_search_library_ext::WRONG_PARTNER_SEARCH_VARIANT_ERR),
        );
        assert_eq!(chosen.message, "sibling detail");
    }

    #[test]
    fn lower_choose_cards_apnap_lowers_alternative_discard_and_felothar_shapes() {
        use _np_rules_native::game::artifacts::Keyword;
        use _np_rules_native::game::artifacts::cost::CostSlotId;
        use _np_rules_native::game::artifacts::quantity::{
            AmountExpr, BoundAmountRef, PaidObjectCharacteristic,
        };

        let (record, program) = make_mill_ctx_data("permanent.enter.self", "battlefield");
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let mut derivs = Vec::new();
        let hand_pred = json!({
            "colors_all": [],
            "colors_any": [],
            "controller": null,
            "exclude_ref": null,
            "excluded_types": [],
            "include_phased_out": false,
            "keywords_all": [],
            "known_to_actor": null,
            "owner": null,
            "subtypes_all": [],
            "supertypes_all": [],
            "tapped": null,
            "token": null,
            "types_all": [],
            "types_any": [],
            "zones": ["hand"]
        });

        // Steamcore Scholar shape: instant OR sorcery OR creature with flying.
        let scholar = json!({
            "actor": "$controller",
            "count": {
                "fallback_count": 2,
                "kind": "alternative_discard_count",
                "qualifying_queries": [
                    { "types_any": ["instant"], "token": false, "zones": ["hand"] },
                    { "types_any": ["sorcery"], "token": false, "zones": ["hand"] },
                    { "keywords_all": ["flying"], "types_any": ["creature"], "token": false, "zones": ["hand"] }
                ],
                "schema_version": 1
            },
            "hidden": true,
            "op": "choose_cards_apnap",
            "players": ["$controller"],
            "predicate": hand_pred,
            "prompt": "Choose the required card(s) to discard.",
            "then": "discard",
            "zone": "hand"
        });
        let Operation::ChooseCardsApnap { selection } = lower_choose_cards_apnap(
            &ctx,
            scholar.as_object().unwrap(),
            &[],
            &mut derivs,
        )
        .expect("Steamcore Scholar alternative discard lowers") else {
            panic!("expected ChooseCardsApnap");
        };
        let alt = selection.alternative_discard.expect("alternative_discard set");
        assert_eq!(alt.fallback_count, 2);
        assert_eq!(alt.qualifying_queries.len(), 3);
        assert_eq!(alt.qualifying_queries[2].keywords_all, vec![Keyword::Flying]);
        assert_eq!(alt.qualifying_queries[2].token, Some(false));

        for hidden in [json!(false), json!("true")] {
            let mut bad = scholar.clone();
            bad["hidden"] = hidden;
            assert!(
                lower_choose_cards_apnap(&ctx, bad.as_object().unwrap(), &[], &mut derivs).is_err()
            );
        }

        // Arm-Mounted Anchor shape: subtype pirate with nullable/empty fields.
        let anchor = json!({
            "actor": "$controller",
            "count": {
                "fallback_count": 2,
                "kind": "alternative_discard_count",
                "qualifying_queries": [{
                    "colorless": null,
                    "colors_all": [],
                    "colors_any": [],
                    "controller": null,
                    "exclude_ref": null,
                    "excluded_subtypes": [],
                    "excluded_types": [],
                    "include_phased_out": false,
                    "keywords_all": [],
                    "known_to_actor": null,
                    "owner": null,
                    "state_predicate": null,
                    "subtypes_all": [],
                    "subtypes_any": ["pirate"],
                    "supertypes_all": [],
                    "tapped": null,
                    "token": false,
                    "types_all": [],
                    "types_any": [],
                    "zones": ["hand"]
                }],
                "schema_version": 1
            },
            "hidden": true,
            "op": "choose_cards_apnap",
            "players": ["$controller"],
            "predicate": hand_pred,
            "prompt": "Choose the required card(s) to discard.",
            "then": "discard",
            "zone": "hand"
        });
        let Operation::ChooseCardsApnap { selection: anchor_sel } = lower_choose_cards_apnap(
            &ctx,
            anchor.as_object().unwrap(),
            &[],
            &mut derivs,
        )
        .expect("Arm-Mounted Anchor alternative discard lowers") else {
            panic!("expected ChooseCardsApnap");
        };
        assert_eq!(
            anchor_sel.alternative_discard.unwrap().qualifying_queries[0].subtypes_any,
            vec!["pirate".to_string()]
        );

        // Thirst for Discovery shape: basic land.
        let discovery = json!({
            "actor": "$controller",
            "count": {
                "fallback_count": 2,
                "kind": "alternative_discard_count",
                "qualifying_queries": [{
                    "supertypes_all": ["basic"],
                    "types_any": ["land"],
                    "token": false,
                    "zones": ["hand"]
                }],
                "schema_version": 1
            },
            "hidden": true,
            "op": "choose_cards_apnap",
            "players": ["$controller"],
            "predicate": hand_pred,
            "prompt": "Choose the required card(s) to discard.",
            "then": "discard",
            "zone": "hand"
        });
        let Operation::ChooseCardsApnap { selection: disc_sel } = lower_choose_cards_apnap(
            &ctx,
            discovery.as_object().unwrap(),
            &[],
            &mut derivs,
        )
        .expect("Thirst for Discovery alternative discard lowers") else {
            panic!("expected ChooseCardsApnap");
        };
        assert_eq!(
            disc_sel.alternative_discard.unwrap().qualifying_queries[0].supertypes_all,
            vec!["basic".to_string()]
        );

        // Schema v5 rejects alternative_discard_count.
        let ctx_v5 = LoweringContext::new(&record, &program, 5)
            .for_ability(&program.abilities[0])
            .unwrap();
        assert!(lower_choose_cards_apnap(
            &ctx_v5,
            scholar.as_object().unwrap(),
            &[],
            &mut derivs,
        )
        .is_err());

        // Malformed alternative_discard_count fails closed.
        for bad_count in [
            json!({
                "fallback_count": 2,
                "kind": "alternative_discard_count",
                "qualifying_queries": [{ "types_any": ["artifact"], "zones": ["hand"] }],
                "schema_version": 2
            }),
            json!({
                "fallback_count": 0,
                "kind": "alternative_discard_count",
                "qualifying_queries": [{ "types_any": ["artifact"], "zones": ["hand"] }],
                "schema_version": 1
            }),
            json!({
                "fallback_count": 2,
                "kind": "alternative_discard_count",
                "qualifying_queries": [],
                "schema_version": 1
            }),
            json!({
                "fallback_count": 2,
                "kind": "alternative_discard_count",
                "qualifying_queries": [{ "types_any": ["artifact"], "zones": ["hand"] }],
                "schema_version": 1,
                "extra": true
            }),
        ] {
            let mut bad = scholar.clone();
            bad["count"] = bad_count;
            assert!(lower_choose_cards_apnap(&ctx, bad.as_object().unwrap(), &[], &mut derivs).is_err());
        }

        // Felothar the Steadfast shape: dynamic paid_activation_creature_stat falls
        // through the V5 closed fast path on schema v6+.
        let mut act_program = program.clone();
        act_program.abilities[0].event = "activate".to_string();
        act_program.abilities[0].cost_schema = Some(json!({
            "choices": [{
                "k": "sacrifice_one",
                "n": 1,
                "other": 1,
                "q": {
                    "controller": "$actor",
                    "types_any": ["creature"],
                    "zones": ["battlefield"]
                },
                "z": "battlefield"
            }]
        }));
        let act_ctx = LoweringContext::new(&record, &act_program, 6)
            .for_ability(&act_program.abilities[0])
            .unwrap();
        let felothar = json!({
            "actor": "$controller",
            "count": {
                "binding_id": null,
                "characteristic": "power",
                "coefficient": 1,
                "history_fact": null,
                "kind": "scalar_effect_amount",
                "origin": "paid_activation_creature_stat",
                "schema_version": 13
            },
            "hidden": true,
            "op": "choose_cards_apnap",
            "players": ["$controller"],
            "predicate": hand_pred,
            "prompt": "Choose the required card(s) to discard.",
            "then": "discard",
            "zone": "hand"
        });
        let Operation::ChooseCardsApnap { selection: fel_sel } = lower_choose_cards_apnap(
            &act_ctx,
            felothar.as_object().unwrap(),
            &[],
            &mut derivs,
        )
        .expect("Felothar dynamic discard count lowers on v6") else {
            panic!("expected ChooseCardsApnap");
        };
        assert!(fel_sel.alternative_discard.is_none());
        assert_eq!(fel_sel.count, 1);
        assert_eq!(
            fel_sel.count_expr,
            Some(AmountExpr::Captured(BoundAmountRef::PaidObject {
                slot: CostSlotId(0),
                characteristic: PaidObjectCharacteristic::Power,
            }))
        );
    }
}
