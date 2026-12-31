//! Standalone Wave 9 V6 lowering helpers for library manipulation opcodes.
//!
//! Grounded in `np_project_v6_wave5/results.jsonl` and `corpus_enriched_jsonl`
//! (77 shards). Every helper matches the `OPCODE_TABLE` `Handler` signature in
//! `super::instructions`:
//! ```ignore
//! fn(
//!     &LoweringContext<'_>,
//!     &Map<String, Value>,
//!     &[TargetRequirement],
//!     &mut Vec<TokenDefinition>,
//! ) -> LoweringResult<Operation>
//! ```
//!
//! ## Representable on existing `LibraryInstruction` / `LibrarySelection` variants
//! - `scry` -> [`LibraryInstruction::Scry`] (widens admitted event/zone triggers
//!   beyond `resolve`/`activate`; preserves multi-clause spell targets; fails
//!   closed on dynamic `count`).
//! - `surveil` -> [`LibraryInstruction::Surveil`] / [`Operation::OptionalControlled`]
//!   (widens admitted event/zone triggers and drops spurious `targets.is_empty()`
//!   guard on controller-scoped surveil, unblocking *Deadly Visit* and similar
//!   targeted spells; fails closed on return-version flags and dynamic `count`).
//! - `mill` -> [`LibraryInstruction::Mill`] / [`LibraryInstruction::MillAndFollowup`]
//!   (widens admitted event/zone triggers and drops spurious `targets.is_empty()`
//!   guard on `Controller`, `AllActive`, and `Opponents`, unblocking *Winds of Rebuke*
//!   and multi-clause spells; keeps strict player-target binding for
//!   `MillPlayer::Target { slot: 0 }`; wires schema-v6 `EventRecipient`
//!   (`$context.player`), `TargetCurrentController { slot: 0 }`
//!   (`$target.current_controller.0` with a non-player target at slot 0),
//!   `DefendingPlayer` (`$context.defending_player` on attack triggers), and
//!   `filtered_public_mill_to_hand` (`schema_version: 4`, `$controller`, exact
//!   closed selector set) -> `MillFollowup::FilteredMilledToHand`; fails closed
//!   on other `followup` shapes, dynamic `count`, and `$target_group.*`).
//! - `fixed_library_selection` -> [`LibrarySelection::TopToHand`],
//!   [`LibrarySelection::TopToHandAndRest`],
//!   [`LibrarySelection::TopFilteredToHandAndRest`],
//!   [`LibrarySelection::TopAllMatchingToHandAndRest`],
//!   [`LibrarySelection::TopOptionalSlotsToHandAndRest`],
//!   [`LibrarySelection::TopToHandAndTop`], and
//!   [`LibrarySelection::TopOptionalGraveyard`] (lowers 100/101
//!   `up_to_matching` filtered top-selection rows including `any_of` unions up
//!   to `MAX_ANY_OF_BRANCHES`, `fixed_any` with `remainder_order: "random"`
//!   like *Dovin, Grand Arbiter*, `all_matching` (*Mulch*, *Goblin Ringleader*,
//!   etc.), `optional_slots` (*Benefaction of Rhonas*, *Kaalia, Zenith Seeker*,
//!   etc.), `library_top_then_bottom` / `library_top` (*Telling Time*,
//!   *Diabolic Vision*), and `optional_graveyard` (*Traveling Botanist*,
//!   *Archghoul of Thraben*, *Territory Culler*, *Sarinth Steelseeker*); fails
//!   closed on hideaway/battlefield `selected_destination`, extra side effects,
//!   random graveyard remainder, unsupported `all_matching`
//!   `selected_reveal`/`random_remainder`, and unsupported predicate fields such
//!   as `double_faced_card`).
//! - `fixed_impulse_access` -> [`LibraryInstruction::ExileTopAndPermit`]
//!   (widens admitted event/zone triggers and allows any positive `u16` `count`
//!   with `ThisTurn` / `UntilEndOfNextTurn` / `UntilNextEndStep`, unblocking
//!   *Act on Impulse*, *Inspired Tinkering*, *Escape to the Wilds*, *Chandra,
//!   Fire Artisan*, *Questing Druid*, *Yasmin Khan*, *Haste Magic*, and
//!   *Now THIS Is Aether Racing*; preserves v21 graveyard-free spell shape;
//!   fails closed on dynamic `count`, `$target.0`, and hidden-clause
//!   `schema_version` `9`/`13`/`15`/`18`/`22` (*Urza*, *Glimpse the
//!   Impossible*, *Bonehoard Dracosaur*, *Mind's Desire*, *Tavern Brawler*)).
//! - `order_library_top` -> [`LibrarySelection::OrderTop`] (widens beyond
//!   spell-only index 0 to admitted library action events with `$controller`,
//!   unblocking *Sensei's Divining Top* and ETB/activated reorder effects; fails
//!   closed on `paid_private_top_cycle` and dynamic `announced_top_order`).
//! - `shuffle_controller_library` -> [`LibraryInstruction::Shuffle`] (widens
//!   beyond spell-only index 1 to admitted library action events with
//!   `$controller`, unblocking *Madblind Mountain*; fails closed on targeted
//!   `target_library_shuffle_version` / `$target.0`).
//!
//! ## Fail-closed runtime/variant gaps
//! - `shuffle` (bare opcode, 0 corpus occurrences)
//! - `exile_top` / `exile_top_library_card` (permanent exile without cast
//!   permission, shared turn exile, or custom expiry)
//! - `reveal_until` / `reveal_until_library_selection` (missing
//!   `LibrarySelection::RevealUntil`)
//! - `look_at_top` (0 exact corpus occurrences; only card-specific `look*` ops)

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{Operation, RecipientRef};
use _np_rules_native::game::artifacts::object_predicate::{MAX_ANY_OF_BRANCHES, ObjectPredicate};
use _np_rules_native::game::artifacts::recipient::OptionalControlled;
use _np_rules_native::game::artifacts::{
    CardType, ImpulseDuration, LibraryInstruction, LibraryRestDestination, LibrarySelection,
    MillFollowup, MillPlayer, TokenDefinition,
};
use _np_rules_native::game::state::Zone;

use super::context::{LoweringContext, LoweringResult, err, str_field, as_u16, exact_keys, is_spell_source};
use super::predicates::lower_object_predicate_ext;

const LIBRARY_EVENTS: &[(&str, &str)] = &[
    ("resolve", "stack"),
    ("activate", "battlefield"),
    ("activate", "hand"),
    ("activate", "graveyard"),
    ("permanent.enter.self", "battlefield"),
    ("permanent.enter", "battlefield"),
    ("creature.enter", "battlefield"),
    ("artifact.enter", "battlefield"),
    ("land.enter", "battlefield"),
    ("creature.attacks", "battlefield"),
    ("creature.blocks", "battlefield"),
    ("creature.becomes_blocked", "battlefield"),
    ("creature.dies.self", "battlefield"),
    ("creature.dies", "battlefield"),
    ("permanent.graveyard.self", "battlefield"),
    ("permanent.graveyard", "battlefield"),
    ("permanent.leave.self", "battlefield"),
    ("permanent.leave", "battlefield"),
    ("permanent.tap", "battlefield"),
    ("permanent.sacrificed", "battlefield"),
    ("permanent.turned_face_up", "battlefield"),
    ("creature.exploits.self", "battlefield"),
    ("damage.dealt.self", "battlefield"),
    ("damage.dealt", "battlefield"),
    ("damage.received", "battlefield"),
    ("combat.damage.received", "battlefield"),
    ("object.became_target", "battlefield"),
    ("step.begin", "battlefield"),
    ("spell.cast", "battlefield"),
    ("spell.cast_or_copy", "battlefield"),
    ("card.drawn", "battlefield"),
    ("card.second_draw", "battlefield"),
    ("card.discarded", "battlefield"),
    ("card.leave_graveyard", "battlefield"),
    ("card.cycled.self", "hand"),
    ("counter.put", "battlefield"),
    ("counter.removed", "battlefield"),
    ("life.gained", "battlefield"),
    ("life.first_gain", "battlefield"),
    ("life.lost", "battlefield"),
];

fn is_admitted_saga_chapter_event(event: &str, zone: &str) -> bool {
    if zone != "battlefield" {
        return false;
    }
    let Some(suffix) = event.strip_prefix("saga.chapter.") else {
        return false;
    };
    !suffix.is_empty()
        && !suffix.starts_with('0')
        && suffix.bytes().all(|b| b.is_ascii_digit())
        && suffix.parse::<u8>().is_ok_and(|n| n > 0)
}

const FIXED_LIBRARY_SELECTION_KEYS: &[&str] = &[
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
];

const FIXED_LIBRARY_SELECTION_SV_KEYS: &[&str] = &[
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
    "schema_version",
];

fn as_positive_u16(value: &Value) -> Option<u16> {
    as_u16(value).filter(|&n| n > 0)
}

fn require_exact_keys(map: &Map<String, Value>, keys: &[&str], op: &str) -> LoweringResult<()> {
    for key in map.keys() {
        if !keys.contains(&key.as_str()) {
            return Err(err(format!(
                "`{op}` contains unexpected instruction field `{key}`"
            )));
        }
    }
    for &key in keys {
        if !map.contains_key(key) {
            return Err(err(format!("`{op}` is missing required field `{key}`")));
        }
    }
    Ok(())
}

fn require_ability<'a>(
    ctx: &'a LoweringContext<'_>,
    op: &str,
) -> LoweringResult<&'a super::input::AbilityIR> {
    ctx.current_ability
        .ok_or_else(|| err(format!("`{op}` requires an active ability context")))
}

fn require_library_event_zone(ctx: &LoweringContext<'_>, op: &str) -> LoweringResult<()> {
    let ab = require_ability(ctx, op)?;
    if LIBRARY_EVENTS.contains(&(ab.event.as_str(), ab.active_zone.as_str()))
        || is_admitted_saga_chapter_event(&ab.event, &ab.active_zone)
    {
        Ok(())
    } else {
        Err(err(format!(
            "`{op}` event/zone ({}, {}) is not admitted",
            ab.event, ab.active_zone
        )))
    }
}

fn is_player_target_list(targets: &[TargetRequirement]) -> bool {
    matches!(
        targets.first(),
        Some(TargetRequirement::Player | TargetRequirement::OpponentPlayer)
    )
}

fn is_non_player_target_slot0(targets: &[TargetRequirement]) -> bool {
    matches!(
        targets.first(),
        Some(req)
            if !matches!(
                req,
                TargetRequirement::Player
                    | TargetRequirement::OpponentPlayer
                    | TargetRequirement::TargetController
            )
    )
}

fn is_attack_trigger_event(ctx: &LoweringContext<'_>) -> bool {
    ctx.current_ability.is_some_and(|ab| {
        matches!(
            ab.event.as_str(),
            "creature.attacks" | "trigger.attack" | "self.attacks"
        )
    })
}

fn is_damage_dealt_trigger_event(ctx: &LoweringContext<'_>) -> bool {
    ctx.current_ability
        .is_some_and(|ab| matches!(ab.event.as_str(), "damage.dealt" | "damage.dealt.self"))
}

fn parse_count_or_dynamic_gap(
    map: &Map<String, Value>,
    op: &str,
    variant: &str,
) -> LoweringResult<u16> {
    let raw = map
        .get("count")
        .ok_or_else(|| err(format!("`{op}` is missing required field `count`")))?;
    if raw.is_object() {
        let kind = raw.get("kind").and_then(Value::as_str).unwrap_or("unknown");
        return Err(err(format!(
            "`{op}` dynamic count (`{kind}`) is unrepresented: `{variant}` has a fixed u16 count"
        )));
    }
    if let Some(expr) = raw.as_str().filter(|s| s.starts_with('$')) {
        return Err(err(format!(
            "`{op}` dynamic count (`{expr}`) is unrepresented: `{variant}` has a fixed u16 count"
        )));
    }
    as_positive_u16(raw).ok_or_else(|| err(format!("{op} count must be a positive u16")))
}

fn lower_predicate_group(
    raw_group: &Value,
    schema_version: u16,
    label: &str,
) -> LoweringResult<ObjectPredicate> {
    let group = raw_group
        .as_array()
        .ok_or_else(|| err(format!("fixed_library_selection {label} must be an array")))?;
    if group.is_empty() {
        return Err(err(format!(
            "fixed_library_selection {label} must be non-empty"
        )));
    }
    if group.len() > MAX_ANY_OF_BRANCHES {
        return Err(err(format!(
            "fixed_library_selection {label} length {} exceeds MAX_ANY_OF_BRANCHES ({MAX_ANY_OF_BRANCHES})",
            group.len()
        )));
    }
    let mut branches = Vec::with_capacity(group.len());
    for raw_pred in group {
        let pred = lower_object_predicate_ext(
            raw_pred,
            Some(&[Zone::Library]),
            None,
            None,
            schema_version,
            true,
            true,
            false,
        )?;
        branches.push(pred);
    }
    let predicate = if branches.len() == 1 {
        branches.pop().expect("checked len == 1")
    } else {
        ObjectPredicate {
            zones: vec![Zone::Library],
            any_of: branches,
            ..ObjectPredicate::default()
        }
    };
    predicate
        .validate()
        .map_err(|e| err(format!("invalid filtered library predicate: {e}")))?;
    Ok(predicate)
}

fn lower_filtered_predicate_groups(
    raw_groups: &Value,
    schema_version: u16,
) -> LoweringResult<ObjectPredicate> {
    let groups = raw_groups
        .as_array()
        .ok_or_else(|| err("fixed_library_selection predicate_groups must be an array"))?;
    if groups.len() != 1 {
        return Err(err(format!(
            "fixed_library_selection requires exactly 1 predicate group (got {})",
            groups.len()
        )));
    }
    lower_predicate_group(&groups[0], schema_version, "predicate group")
}

fn lower_optional_slot_predicates(
    raw_groups: &Value,
    schema_version: u16,
) -> LoweringResult<Vec<ObjectPredicate>> {
    let groups = raw_groups
        .as_array()
        .ok_or_else(|| err("fixed_library_selection predicate_groups must be an array"))?;
    if groups.is_empty() {
        return Err(err(
            "fixed_library_selection `optional_slots` predicate_groups must be non-empty",
        ));
    }
    let mut slot_predicates = Vec::with_capacity(groups.len());
    for group in groups {
        slot_predicates.push(lower_predicate_group(
            group,
            schema_version,
            "optional_slots predicate group",
        )?);
    }
    Ok(slot_predicates)
}

// ============================================================================
// Closed handlers representable on existing LibraryInstruction / LibrarySelection
// ============================================================================

/// Lower `scry` to [`Operation::Library`] with [`LibraryInstruction::Scry`].
///
/// Admits all standard battlefield/stack library events and preserves
/// multi-clause spell targets (`_targets` is intentionally unrestricted because
/// scry always acts on `$controller`).
pub fn lower_scry(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 {
        return Err(err("scry requires schema version 4+"));
    }
    require_library_event_zone(ctx, "scry")?;
    require_exact_keys(map, &["op", "player", "count"], "scry")?;
    if str_field(map, "player") != Some("$controller") {
        return Err(err("scry requires `$controller`"));
    }
    let count = parse_count_or_dynamic_gap(map, "scry", "LibraryInstruction::Scry")?;
    Ok(Operation::Library {
        instruction: LibraryInstruction::Scry { count },
    })
}

/// Lower `surveil` to [`LibraryInstruction::Surveil`], optionally wrapped in
/// [`Operation::OptionalControlled`] when `optional: true`.
///
/// Does not require `targets.is_empty()` for controller-scoped surveil so
/// targeted spells like *Deadly Visit* ("Destroy target creature. Surveil 2.")
/// lower cleanly.
pub fn lower_surveil(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 {
        return Err(err("surveil requires schema version 4+"));
    }
    require_library_event_zone(ctx, "surveil")?;
    if !ctx.has_capability("library.surveil.fixed_controller") {
        return Err(err(
            "surveil lacks library.surveil.fixed_controller capability",
        ));
    }
    if map.contains_key("surveil_return_version")
        || map.contains_key("surveil_noncreature_nonland_return_version")
    {
        return Err(err(
            "surveil with return-to-hand followup is unrepresented on LibraryInstruction::Surveil",
        ));
    }
    let count = parse_count_or_dynamic_gap(map, "surveil", "LibraryInstruction::Surveil")?;
    if str_field(map, "player") != Some("$controller") {
        return Err(err(
            "surveil shape or target binding is outside the closed LibraryInstruction contract",
        ));
    }
    if exact_keys(map, &["op", "player", "count"]) {
        return Ok(Operation::Library {
            instruction: LibraryInstruction::Surveil { count },
        });
    }
    if exact_keys(map, &["op", "player", "count", "optional"])
        && map.get("optional").and_then(Value::as_bool) == Some(true)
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

fn lower_filtered_milled_selector(selector: &str) -> LoweringResult<ObjectPredicate> {
    let graveyard = vec![Zone::Graveyard];
    let predicate = match selector {
        "permanent" => ObjectPredicate {
            zones: graveyard,
            types_any: vec![
                CardType::Land,
                CardType::Creature,
                CardType::Artifact,
                CardType::Enchantment,
                CardType::Planeswalker,
                CardType::Battle,
            ],
            ..ObjectPredicate::default()
        },
        "artifact" => ObjectPredicate {
            zones: graveyard,
            types_any: vec![CardType::Artifact],
            ..ObjectPredicate::default()
        },
        "creature" => ObjectPredicate {
            zones: graveyard,
            types_any: vec![CardType::Creature],
            ..ObjectPredicate::default()
        },
        "land" => ObjectPredicate {
            zones: graveyard,
            types_any: vec![CardType::Land],
            ..ObjectPredicate::default()
        },
        "creature or land" => ObjectPredicate {
            zones: graveyard,
            types_any: vec![CardType::Creature, CardType::Land],
            ..ObjectPredicate::default()
        },
        "artifact or land" => ObjectPredicate {
            zones: graveyard,
            types_any: vec![CardType::Artifact, CardType::Land],
            ..ObjectPredicate::default()
        },
        "instant or sorcery" => ObjectPredicate {
            zones: graveyard,
            types_any: vec![CardType::Instant, CardType::Sorcery],
            ..ObjectPredicate::default()
        },
        "artifact, creature, or land" => ObjectPredicate {
            zones: graveyard,
            types_any: vec![CardType::Artifact, CardType::Creature, CardType::Land],
            ..ObjectPredicate::default()
        },
        "instant, sorcery, or faerie" => ObjectPredicate {
            zones: graveyard.clone(),
            any_of: vec![
                ObjectPredicate {
                    zones: graveyard.clone(),
                    types_any: vec![CardType::Instant, CardType::Sorcery],
                    ..ObjectPredicate::default()
                },
                ObjectPredicate {
                    zones: graveyard,
                    subtypes_any: vec!["faerie".to_owned()],
                    ..ObjectPredicate::default()
                },
            ],
            ..ObjectPredicate::default()
        },
        "hero or enchantment" => ObjectPredicate {
            zones: graveyard.clone(),
            any_of: vec![
                ObjectPredicate {
                    zones: graveyard.clone(),
                    types_any: vec![CardType::Enchantment],
                    ..ObjectPredicate::default()
                },
                ObjectPredicate {
                    zones: graveyard,
                    subtypes_any: vec!["hero".to_owned()],
                    ..ObjectPredicate::default()
                },
            ],
            ..ObjectPredicate::default()
        },
        "artifact creature or vehicle" => ObjectPredicate {
            zones: graveyard.clone(),
            any_of: vec![
                ObjectPredicate {
                    zones: graveyard.clone(),
                    types_all: vec![CardType::Artifact, CardType::Creature],
                    ..ObjectPredicate::default()
                },
                ObjectPredicate {
                    zones: graveyard,
                    subtypes_any: vec!["vehicle".to_owned()],
                    ..ObjectPredicate::default()
                },
            ],
            ..ObjectPredicate::default()
        },
        other => {
            return Err(err(format!(
                "mill followup `filtered_public_mill_to_hand` selector `{other}` is outside the closed MillFollowup contract"
            )));
        }
    };
    predicate
        .validate()
        .map_err(|e| err(format!("invalid mill followup predicate: {e}")))?;
    Ok(predicate)
}

/// Lower `mill` to [`Operation::Library`] with [`LibraryInstruction::Mill`] or
/// [`LibraryInstruction::MillAndFollowup`].
///
/// Controller-, all-active-, and opponents-scoped mill intentionally do not
/// require `targets.is_empty()` so multi-clause spells like *Winds of Rebuke*
/// ("Return target nonland permanent... Each player mills two cards.") lower
/// cleanly. Only `MillPlayer::Target { slot: 0 }` requires a single player
/// target requirement.
pub fn lower_mill(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 {
        return Err(err("mill requires schema version 4+"));
    }
    require_library_event_zone(ctx, "mill")?;
    if !ctx.has_capability("zone.mill.fixed") {
        return Err(err("mill lacks zone.mill.fixed capability"));
    }
    if map.contains_key("followup") {
        if ctx.schema_version >= 6 {
            if exact_keys(map, &["op", "player", "count", "followup"])
                && str_field(map, "player") == Some("$controller")
            {
                if let (Some(count), Some(followup_map)) = (
                    as_positive_u16(&map["count"]),
                    map["followup"].as_object(),
                ) {
                    if exact_keys(followup_map, &["kind", "schema_version"])
                        && str_field(followup_map, "kind")
                            == Some("choose_up_to_two_creature_or_land_to_hand")
                        && as_u16(&followup_map["schema_version"]) == Some(1)
                    {
                        let predicate = lower_filtered_milled_selector("creature or land")?;
                        let instruction = LibraryInstruction::MillAndFollowup {
                            count,
                            player: MillPlayer::Controller,
                            followup: MillFollowup::FilteredMilledToHand {
                                minimum: 0,
                                maximum: 2,
                                predicate,
                            },
                        };
                        instruction
                            .clone()
                            .validate()
                            .map_err(|e| err(format!("invalid MillAndFollowup instruction: {e}")))?;
                        return Ok(Operation::Library { instruction });
                    }
                }
            }
            let spec = super::w8_inst_mill_draw_life::parse_mill_spec(ctx.schema_version, map)
                .map_err(|e| {
                    err(format!(
                        "mill with `followup` is unrepresented on LibraryInstruction::Mill (missing committed-mill followup variant; v6 spec validation: {e})"
                    ))
                })?;
            if let (
                super::w8_inst_mill_draw_life::MillTargetSpec::Controller,
                super::w8_inst_mill_draw_life::MillCountSpec::Fixed(count),
                Some(followup_spec),
            ) = (spec.target, spec.count, spec.followup)
            {
                let followup = match followup_spec {
                    super::w8_inst_mill_draw_life::MillFollowupSpec::FilteredPublicMillToHand {
                        count: fu_count,
                        minimum,
                        maximum,
                        selector,
                        schema_version: 4,
                    } => {
                        if fu_count != count {
                            return Err(err(format!(
                                "mill followup `filtered_public_mill_to_hand` count ({fu_count}) must match mill count ({count})"
                            )));
                        }
                        let predicate = lower_filtered_milled_selector(&selector)?;
                        Some(MillFollowup::FilteredMilledToHand {
                            minimum,
                            maximum,
                            predicate,
                        })
                    }
                    super::w8_inst_mill_draw_life::MillFollowupSpec::PublicPermanentRecovery {
                        public_permanent_recovery_version: 1,
                    } => Some(MillFollowup::FilteredMilledToHand {
                        minimum: 0,
                        maximum: 1,
                        predicate: lower_filtered_milled_selector("permanent")?,
                    }),
                    super::w8_inst_mill_draw_life::MillFollowupSpec::AttackChooseOneLandToHand {
                        schema_version: 2,
                    } if is_attack_trigger_event(ctx) => Some(MillFollowup::FilteredMilledToHand {
                        minimum: 0,
                        maximum: 1,
                        predicate: lower_filtered_milled_selector("land")?,
                    }),
                    _ => None,
                };
                if let Some(followup) = followup {
                    let instruction = LibraryInstruction::MillAndFollowup {
                        count,
                        player: MillPlayer::Controller,
                        followup,
                    };
                    instruction
                        .clone()
                        .validate()
                        .map_err(|e| err(format!("invalid MillAndFollowup instruction: {e}")))?;
                    return Ok(Operation::Library { instruction });
                }
            }
        }
        return Err(err(
            "mill with `followup` is unrepresented on LibraryInstruction::Mill (missing committed-mill followup variant)",
        ));
    }
    if map.contains_key("players") {
        if ctx.schema_version >= 6 {
            let _ = super::w8_inst_mill_draw_life::parse_mill_spec(ctx.schema_version, map)
                .map_err(|e| {
                    err(format!(
                        "mill with `players` (multi-target `$targets`) is unrepresented: MillPlayer only supports Controller, Target {{ slot: 0 }}, AllActive, and Opponents ({e})"
                    ))
                })?;
        }
        return Err(err(
            "mill with `players` (multi-target `$targets`) is unrepresented: MillPlayer only supports Controller, Target { slot: 0 }, AllActive, and Opponents",
        ));
    }
    if ctx.schema_version >= 6 && map.get("count").is_some_and(Value::is_object) {
        let _ = super::w8_inst_mill_draw_life::parse_mill_spec(ctx.schema_version, map).map_err(
            |e| {
                err(format!(
                    "`mill` dynamic count is unrepresented: `LibraryInstruction::Mill` has a fixed u16 count ({e})"
                ))
            },
        )?;
        let player = if exact_keys(map, &["op", "player", "count"]) {
            match str_field(map, "player") {
                Some("$controller") => Some(MillPlayer::Controller),
                Some("$target.0") if is_player_target_list(targets) => {
                    Some(MillPlayer::Target { slot: 0 })
                }
                Some("$context.player") => Some(MillPlayer::EventRecipient),
                Some("$context.target") if is_damage_dealt_trigger_event(ctx) => {
                    Some(MillPlayer::EventRecipient)
                }
                Some("$target.current_controller.0") if is_non_player_target_slot0(targets) => {
                    Some(MillPlayer::TargetCurrentController { slot: 0 })
                }
                Some("$context.defending_player") if is_attack_trigger_event(ctx) => {
                    Some(MillPlayer::DefendingPlayer)
                }
                _ => None,
            }
        } else if exact_keys(map, &["op", "scope", "count"]) {
            match str_field(map, "scope") {
                Some("all_active_players") => Some(MillPlayer::AllActive),
                Some("controller_opponents") => Some(MillPlayer::Opponents),
                _ => None,
            }
        } else {
            None
        };
        if let Some(player) = player {
            if let Ok(amount) = super::quantities::lower_amount(&map["count"], ctx.schema_version) {
                let instruction = LibraryInstruction::MillAmount { amount, player };
                instruction
                    .clone()
                    .validate()
                    .map_err(|e| err(format!("invalid MillAmount instruction: {e}")))?;
                return Ok(Operation::Library { instruction });
            }
        }
    }
    let count = parse_count_or_dynamic_gap(map, "mill", "LibraryInstruction::Mill")?;
    if exact_keys(map, &["op", "player", "count"]) {
        match str_field(map, "player") {
            Some("$controller") => {
                return Ok(Operation::Library {
                    instruction: LibraryInstruction::Mill {
                        count,
                        player: MillPlayer::Controller,
                    },
                });
            }
            Some("$target.0") if ctx.schema_version >= 6 && is_player_target_list(targets) => {
                return Ok(Operation::Library {
                    instruction: LibraryInstruction::Mill {
                        count,
                        player: MillPlayer::Target { slot: 0 },
                    },
                });
            }
            Some("$context.player") if ctx.schema_version >= 6 => {
                return Ok(Operation::Library {
                    instruction: LibraryInstruction::Mill {
                        count,
                        player: MillPlayer::EventRecipient,
                    },
                });
            }
            Some("$context.target")
                if ctx.schema_version >= 6 && is_damage_dealt_trigger_event(ctx) =>
            {
                return Ok(Operation::Library {
                    instruction: LibraryInstruction::Mill {
                        count,
                        player: MillPlayer::EventRecipient,
                    },
                });
            }
            Some("$target.current_controller.0")
                if ctx.schema_version >= 6 && is_non_player_target_slot0(targets) =>
            {
                return Ok(Operation::Library {
                    instruction: LibraryInstruction::Mill {
                        count,
                        player: MillPlayer::TargetCurrentController { slot: 0 },
                    },
                });
            }
            Some("$context.defending_player")
                if ctx.schema_version >= 6 && is_attack_trigger_event(ctx) =>
            {
                return Ok(Operation::Library {
                    instruction: LibraryInstruction::Mill {
                        count,
                        player: MillPlayer::DefendingPlayer,
                    },
                });
            }
            Some(player) if player.starts_with("$target_group.") => {
                return Err(err(
                    "mill targeting `$target_group.*` is unrepresented: MillPlayer only supports Target { slot: 0 }",
                ));
            }
            _ => {
                if ctx.schema_version >= 6 {
                    let spec =
                        super::w8_inst_mill_draw_life::parse_mill_spec(ctx.schema_version, map)?;
                    return Err(err(format!(
                        "mill target binding (`{:?}`) is outside the closed LibraryInstruction::Mill contract",
                        spec.target
                    )));
                }
                return Err(err(
                    "mill shape or target binding is outside the closed LibraryInstruction contract",
                ));
            }
        }
    }
    if ctx.schema_version >= 6 && exact_keys(map, &["op", "scope", "count"]) {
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
    Err(err(
        "mill shape or target binding is outside the closed LibraryInstruction contract",
    ))
}

/// Lower `fixed_library_selection` using [`LibrarySelection::TopToHand`],
/// [`LibrarySelection::TopToHandAndRest`],
/// [`LibrarySelection::TopFilteredToHandAndRest`],
/// [`LibrarySelection::TopAllMatchingToHandAndRest`],
/// [`LibrarySelection::TopOptionalSlotsToHandAndRest`],
/// [`LibrarySelection::TopToHandAndTop`], or
/// [`LibrarySelection::TopOptionalGraveyard`].
///
/// In schema v6, controller-scoped selection does not require
/// `targets.is_empty()` so targeted multi-clause spells like *Ral's Outburst*,
/// *Prophetic Bolt*, *Creative Outburst*, and *Sarkhan's Dragonfire* lower
/// cleanly. Schema v5 retains the untargeted resolving-spell contract.
pub fn lower_fixed_library_selection(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5 {
        return Err(err(
            "fixed_library_selection requires an untargeted V5+ ability",
        ));
    }
    if ctx.schema_version >= 6 {
        require_library_event_zone(ctx, "fixed_library_selection")?;
    } else if !targets.is_empty() || !is_spell_source(ctx) {
        return Err(err(
            "fixed_library_selection requires an untargeted V5+ resolving spell",
        ));
    }

    // Fail closed with explicit gap messages on known extended corpus fields.
    for (field, reason) in [
        (
            "selected_destination",
            "fixed_library_selection non-hand `selected_destination` (hideaway/battlefield) is unrepresented on LibrarySelection",
        ),
        (
            "mana_value_limit",
            "fixed_library_selection `mana_value_limit` is unrepresented on LibrarySelection",
        ),
        (
            "nonland_source",
            "fixed_library_selection `nonland_source` is unrepresented on LibrarySelection",
        ),
        (
            "life_loss",
            "fixed_library_selection `life_loss` followup is unrepresented on LibrarySelection",
        ),
        (
            "life_gain",
            "fixed_library_selection `life_gain` followup is unrepresented on LibrarySelection",
        ),
        (
            "life_result",
            "fixed_library_selection `life_result` followup is unrepresented on LibrarySelection",
        ),
        (
            "entry_counter",
            "fixed_library_selection `entry_counter` is unrepresented on LibrarySelection",
        ),
        (
            "hand_subtype",
            "fixed_library_selection `hand_subtype` is unrepresented on LibrarySelection",
        ),
    ] {
        if map.contains_key(field) {
            if ctx.schema_version >= 6 {
                let _ =
                    super::w8_lib_impulsive::parse_fixed_library_selection(map, ctx.schema_version)
                        .map_err(|e| err(format!("{reason} (v6 spec validation: {e})")))?;
            }
            return Err(err(reason));
        }
    }

    let has_base_keys = exact_keys(map, FIXED_LIBRARY_SELECTION_KEYS);
    let has_sv_keys = ctx.schema_version >= 6 && exact_keys(map, FIXED_LIBRARY_SELECTION_SV_KEYS);
    if !has_base_keys && !has_sv_keys {
        let key_err =
            require_exact_keys(map, FIXED_LIBRARY_SELECTION_KEYS, "fixed_library_selection")
                .unwrap_err();
        if ctx.schema_version >= 6 {
            let spec =
                super::w8_lib_impulsive::parse_fixed_library_selection(map, ctx.schema_version)?;
            let detail = match spec {
                super::w8_lib_impulsive::FixedLibrarySelectionSpec::Selection(core) => format!(
                    "fixed_library_selection v6 extended shape (schema_version={:?}, policy={:?}, selected_destination={:?}, remainder_destination={:?}) is unrepresented on LibrarySelection",
                    core.schema_version,
                    core.selection_policy,
                    core.selected_destination,
                    core.remainder_destination
                ),
                super::w8_lib_impulsive::FixedLibrarySelectionSpec::TopReveal(top) => format!(
                    "fixed_library_selection top-reveal variant (schema_version={}, player={}) is unrepresented on LibrarySelection",
                    top.schema_version, top.player
                ),
            };
            return Err(err(detail));
        }
        return Err(key_err);
    }
    if has_sv_keys {
        let sv = as_u16(&map["schema_version"]);
        if !matches!(sv, Some(6) | Some(15))
            || str_field(map, "remainder_destination") != Some("optional_graveyard")
        {
            return Err(err(format!(
                "fixed_library_selection schema_version {sv:?} with remainder_destination {:?} is unrepresented on LibrarySelection",
                str_field(map, "remainder_destination")
            )));
        }
    }
    if str_field(map, "player") != Some("$controller") {
        if ctx.schema_version >= 6 {
            let _ =
                super::w8_lib_impulsive::parse_fixed_library_selection(map, ctx.schema_version)?;
        }
        return Err(err(
            "fixed_library_selection requires `$controller` (non-controller player is unrepresented on LibrarySelection)",
        ));
    }

    let look_count = as_positive_u16(&map["look_count"])
        .ok_or_else(|| err("fixed_library_selection look_count must be positive u16"))?;
    let minimum = as_u16(&map["minimum"])
        .ok_or_else(|| err("fixed_library_selection minimum must be u16"))?;
    let maximum = as_positive_u16(&map["maximum"])
        .ok_or_else(|| err("fixed_library_selection maximum must be positive u16"))?;
    if minimum > maximum || maximum > look_count {
        return Err(err(
            "fixed_library_selection bounds must satisfy minimum <= maximum <= look_count",
        ));
    }

    let raw_remainder_dest = str_field(map, "remainder_destination")
        .ok_or_else(|| err("fixed_library_selection requires string `remainder_destination`"))?;

    let random_remainder = match str_field(map, "remainder_order") {
        Some("chosen") => false,
        Some("random") => true,
        Some(other) => {
            return Err(err(format!(
                "fixed_library_selection unsupported remainder_order `{other}`"
            )));
        }
        None => {
            return Err(err(
                "fixed_library_selection requires string `remainder_order`",
            ));
        }
    };

    let public_reveal = map["public_reveal"]
        .as_bool()
        .ok_or_else(|| err("fixed_library_selection public_reveal must be a boolean"))?;
    let selected_reveal = map["selected_reveal"]
        .as_bool()
        .ok_or_else(|| err("fixed_library_selection selected_reveal must be a boolean"))?;

    let policy = str_field(map, "selection_policy")
        .ok_or_else(|| err("fixed_library_selection requires string `selection_policy`"))?;

    let selection = match raw_remainder_dest {
        "optional_graveyard" => {
            if ctx.schema_version < 6 {
                return Err(err(
                    "fixed_library_selection TopOptionalGraveyard requires schema version 6+",
                ));
            }
            if policy != "up_to_matching"
                || minimum != 0
                || maximum != 1
                || random_remainder
                || public_reveal
            {
                return Err(err(
                    "fixed_library_selection `optional_graveyard` shape is outside the closed TopOptionalGraveyard contract",
                ));
            }
            let predicate =
                lower_filtered_predicate_groups(&map["predicate_groups"], ctx.schema_version)?;
            LibrarySelection::TopOptionalGraveyard {
                look_count,
                predicate,
                selected_reveal,
            }
        }
        "library_top_then_bottom" | "library_top" => {
            if ctx.schema_version < 6 {
                return Err(err(
                    "fixed_library_selection TopToHandAndTop requires schema version 6+",
                ));
            }
            if policy != "fixed_any"
                || minimum == 0
                || minimum != maximum
                || map["predicate_groups"].as_array().map(Vec::len) != Some(0)
                || public_reveal
                || selected_reveal
                || random_remainder
            {
                return Err(err(
                    "fixed_library_selection `library_top` / `library_top_then_bottom` shape is outside the closed TopToHandAndTop contract",
                ));
            }
            let take_top = if raw_remainder_dest == "library_top_then_bottom" {
                if look_count != minimum.saturating_add(2) {
                    return Err(err(format!(
                        "fixed_library_selection `library_top_then_bottom` requires look_count == minimum + 2 (got look_count={look_count}, minimum={minimum})"
                    )));
                }
                1
            } else {
                if look_count <= minimum {
                    return Err(err(format!(
                        "fixed_library_selection `library_top` requires look_count > minimum (got look_count={look_count}, minimum={minimum})"
                    )));
                }
                look_count - minimum
            };
            LibrarySelection::TopToHandAndTop {
                look: look_count,
                take_hand: minimum,
                take_top,
                rest: LibraryRestDestination::Bottom,
            }
        }
        _ => {
            let rest = match raw_remainder_dest {
                "library_bottom" => LibraryRestDestination::Bottom,
                "graveyard" if ctx.schema_version >= 6 => LibraryRestDestination::Graveyard,
                other => {
                    if ctx.schema_version >= 6 {
                        let _ = super::w8_lib_impulsive::parse_fixed_library_selection(
                            map,
                            ctx.schema_version,
                        )?;
                    }
                    return Err(err(format!(
                        "fixed_library_selection unsupported remainder_destination `{other}`"
                    )));
                }
            };
            if random_remainder && rest != LibraryRestDestination::Bottom {
                return Err(err(
                    "fixed_library_selection random_remainder is only supported for remainder_destination `library_bottom`",
                ));
            }

            match policy {
                "fixed_any" => {
                    if minimum == 0 {
                        return Err(err(
                            "fixed_library_selection fixed_any minimum must be positive u16",
                        ));
                    }
                    if minimum != maximum
                        || map["predicate_groups"].as_array().map(Vec::len) != Some(0)
                        || public_reveal
                        || selected_reveal
                    {
                        return Err(err(
                            "fixed_library_selection lacks exact private top-to-hand policy",
                        ));
                    }
                    if random_remainder {
                        if ctx.schema_version < 6 {
                            return Err(err(
                                "fixed_library_selection random remainder requires schema version 6+",
                            ));
                        }
                        // Unfiltered TopFilteredToHandAndRest preserves random bottom shuffling.
                        LibrarySelection::TopFilteredToHandAndRest {
                            look_count,
                            minimum,
                            maximum,
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Library],
                                ..ObjectPredicate::default()
                            },
                            rest,
                            random_remainder: true,
                            selected_reveal: false,
                            public_reveal: false,
                        }
                    } else if rest == LibraryRestDestination::Bottom
                        && minimum == 1
                        && ((ctx.schema_version >= 6 && matches!(look_count, 2 | 3))
                            || look_count == 2)
                    {
                        LibrarySelection::TopToHand { look: look_count }
                    } else if ctx.schema_version >= 6 {
                        LibrarySelection::TopToHandAndRest {
                            look: look_count,
                            take: minimum,
                            rest,
                        }
                    } else {
                        return Err(err(
                            "fixed_library_selection TopToHandAndRest requires schema version 6+",
                        ));
                    }
                }
                "up_to_matching" => {
                    if ctx.schema_version < 6 {
                        return Err(err(
                            "fixed_library_selection TopFilteredToHandAndRest requires schema version 6+",
                        ));
                    }
                    let predicate = lower_filtered_predicate_groups(
                        &map["predicate_groups"],
                        ctx.schema_version,
                    )?;
                    LibrarySelection::TopFilteredToHandAndRest {
                        look_count,
                        minimum,
                        maximum,
                        predicate,
                        rest,
                        random_remainder,
                        selected_reveal,
                        public_reveal,
                    }
                }
                "all_matching" => {
                    if ctx.schema_version < 6 {
                        return Err(err(
                            "fixed_library_selection TopAllMatchingToHandAndRest requires schema version 6+",
                        ));
                    }
                    if minimum != 0 || maximum != look_count || random_remainder || selected_reveal
                    {
                        return Err(err(
                            "fixed_library_selection `all_matching` shape is outside the closed TopAllMatchingToHandAndRest contract",
                        ));
                    }
                    let predicate = lower_filtered_predicate_groups(
                        &map["predicate_groups"],
                        ctx.schema_version,
                    )?;
                    LibrarySelection::TopAllMatchingToHandAndRest {
                        look_count,
                        predicate,
                        rest,
                        public_reveal,
                    }
                }
                "optional_slots" => {
                    if ctx.schema_version < 6 {
                        return Err(err(
                            "fixed_library_selection TopOptionalSlotsToHandAndRest requires schema version 6+",
                        ));
                    }
                    if minimum != 0 {
                        return Err(err(
                            "fixed_library_selection `optional_slots` minimum must be 0",
                        ));
                    }
                    let slot_predicates = lower_optional_slot_predicates(
                        &map["predicate_groups"],
                        ctx.schema_version,
                    )?;
                    if slot_predicates.len() != usize::from(maximum) {
                        return Err(err(format!(
                            "fixed_library_selection `optional_slots` slot_predicates length ({}) must equal maximum ({maximum})",
                            slot_predicates.len()
                        )));
                    }
                    LibrarySelection::TopOptionalSlotsToHandAndRest {
                        look_count,
                        slot_predicates,
                        rest,
                        random_remainder,
                        public_reveal,
                        selected_reveal,
                    }
                }
                other => {
                    if ctx.schema_version >= 6 {
                        let _ = super::w8_lib_impulsive::parse_fixed_library_selection(
                            map,
                            ctx.schema_version,
                        )?;
                    }
                    return Err(err(format!(
                        "fixed_library_selection unsupported selection_policy `{other}`"
                    )));
                }
            }
        }
    };

    let op = Operation::Library {
        instruction: LibraryInstruction::Selection { selection },
    };
    op.validate()
        .map_err(|e| err(format!("invalid LibrarySelection: {e}")))?;
    Ok(op)
}

/// Lower `fixed_impulse_access` to [`LibraryInstruction::ExileTopAndPermit`].
///
/// Widens admitted event/zone triggers and allows any positive `u16` `count`
/// for `until_end_of_turn`, `until_end_of_next_turn`, and `until_next_end_step`
/// (*Act on Impulse*, *Inspired Tinkering*, *Escape to the Wilds*, *Chandra,
/// Fire Artisan*, *Questing Druid*, *Yasmin Khan*, *Haste Magic*,
/// *Now THIS Is Aether Racing*), plus the existing v21 graveyard-free spell
/// shape. In schema v6, controller-scoped impulse access does not require
/// `targets.is_empty()` so targeted multi-clause spells like *Blazing
/// Crescendo* and *Mjölnir's Might* lower cleanly. Schema v5 retains the
/// untargeted resolving-spell contract.
pub fn lower_fixed_impulse_access(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5 {
        return Err(err(
            "fixed_impulse_access requires an untargeted V5+ ability",
        ));
    }
    if ctx.schema_version >= 6 {
        require_library_event_zone(ctx, "fixed_impulse_access")?;
    } else if !targets.is_empty() || !is_spell_source(ctx) {
        return Err(err(
            "fixed_impulse_access requires an untargeted V5+ resolving spell",
        ));
    }
    if str_field(map, "player") != Some("$controller") {
        return Err(err(
            "fixed_impulse_access requires controller player (targeted exile-top is unrepresented on LibraryInstruction::ExileTopAndPermit)",
        ));
    }
    let count = parse_count_or_dynamic_gap(
        map,
        "fixed_impulse_access",
        "LibraryInstruction::ExileTopAndPermit",
    )?;
    let duration = match str_field(map, "duration") {
        Some("until_end_of_next_turn") => ImpulseDuration::UntilEndOfNextTurn,
        Some("until_end_of_turn") if ctx.schema_version >= 6 => ImpulseDuration::ThisTurn,
        Some("until_next_end_step") if ctx.schema_version >= 6 => ImpulseDuration::UntilNextEndStep,
        Some("until_next_end_step") => {
            return Err(err(
                "fixed_impulse_access duration `until_next_end_step` requires schema version 6+",
            ));
        }
        _ => {
            return Err(err(
                "fixed_impulse_access requires `until_end_of_turn`, `until_end_of_next_turn`, or `until_next_end_step`",
            ));
        }
    };
    if let Some(version) = map.get("schema_version").and_then(as_u16) {
        let hidden_clause = match version {
            9 => Some("free cast (`without paying its mana cost`, e.g. Urza, Lord High Artificer)"),
            10 => Some(
                "type-restricted free cast (`instant and sorcery spells ... without paying their mana costs`, Ral, Leyline Prodigy)",
            ),
            13 => Some("end-step cleanup and Eldrazi Spawn tokens (Glimpse the Impossible)"),
            15 => Some("conditional Dinosaur/Treasure token creation (Bonehoard Dracosaur)"),
            18 => Some("free cast (`without paying its mana cost`) and Storm (Mind's Desire)"),
            22 => Some("+X/+0 buff equal to exiled card's mana value (Tavern Brawler)"),
            23 => Some(
                "type-restricted cast permission (`If it's a Goblin creature card`, Rundvelt Hordemaster)",
            ),
            _ => None,
        };
        if let Some(reason) = hidden_clause {
            return Err(err(format!(
                "fixed_impulse_access schema_version {version} has hidden clause unrepresented on LibraryInstruction::ExileTopAndPermit: {reason}"
            )));
        }
    }
    if exact_keys(map, &["op", "player", "count", "duration"]) {
        if ctx.schema_version >= 6 {
            let op = Operation::Library {
                instruction: LibraryInstruction::ExileTopAndPermit {
                    count,
                    graveyard_free: false,
                    duration,
                },
            };
            op.validate()
                .map_err(|e| err(format!("invalid ExileTopAndPermit instruction: {e}")))?;
            return Ok(op);
        }
        if count == 2 && duration == ImpulseDuration::UntilEndOfNextTurn {
            return Ok(Operation::Library {
                instruction: LibraryInstruction::ExileTopAndPermit {
                    count: 2,
                    graveyard_free: false,
                    duration,
                },
            });
        }
    }
    if is_spell_source(ctx)
        && exact_keys(
            map,
            &["op", "player", "count", "duration", "schema_version"],
        )
        && count == 3
        && duration == ImpulseDuration::UntilEndOfNextTurn
        && as_u16(&map["schema_version"]) == Some(21)
        && ctx.has_capability("zone.impulse_access.graveyard_optional_price")
    {
        return Ok(Operation::Library {
            instruction: LibraryInstruction::ExileTopAndPermit {
                count: 3,
                graveyard_free: true,
                duration,
            },
        });
    }
    Err(err(
        "fixed_impulse_access has an unsupported count or version",
    ))
}

/// Lower `order_library_top` to [`LibrarySelection::OrderTop`].
///
/// Widens beyond spell-only index 0 to all admitted library events with
/// `$controller` (*Sensei's Divining Top*, ETB/activated reorder effects).
/// In schema v6, controller-scoped reorder does not require `targets.is_empty()`
/// so targeted multi-clause spells like *Discombobulate* lower cleanly.
pub fn lower_order_library_top(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5 {
        return Err(err("order_library_top requires an untargeted V5+ ability"));
    }
    if ctx.schema_version >= 6 {
        require_library_event_zone(ctx, "order_library_top")?;
    } else if !targets.is_empty() || !is_spell_source(ctx) {
        return Err(err(
            "order_library_top requires an untargeted V5+ resolving spell",
        ));
    }
    if map.contains_key("paid_private_top_cycle") {
        return Err(err(
            "order_library_top `paid_private_top_cycle` is unrepresented on LibrarySelection::OrderTop",
        ));
    }
    if map.contains_key("announced_top_order") {
        return Err(err(
            "order_library_top `announced_top_order` dynamic count is unrepresented on LibrarySelection::OrderTop",
        ));
    }
    require_exact_keys(map, &["op", "player", "count"], "order_library_top")?;
    if str_field(map, "player") != Some("$controller") {
        return Err(err("order_library_top requires `$controller`"));
    }
    let count = parse_count_or_dynamic_gap(map, "order_library_top", "LibrarySelection::OrderTop")?;
    if ctx.schema_version < 6 && count != 3 {
        return Err(err(
            "order_library_top count other than 3 requires schema version 6+",
        ));
    }
    Ok(Operation::Library {
        instruction: LibraryInstruction::Selection {
            selection: LibrarySelection::OrderTop { count },
        },
    })
}

/// Lower `shuffle_controller_library` to [`LibraryInstruction::Shuffle`].
///
/// Widens beyond spell-only index 1 to all admitted library events with
/// `$controller` (*Madblind Mountain*, etc.). Fails closed on targeted shuffles.
pub fn lower_shuffle_controller_library(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5 {
        return Err(err("shuffle_controller_library requires schema version 5+"));
    }
    if ctx.schema_version >= 6 {
        require_library_event_zone(ctx, "shuffle_controller_library")?;
    } else if !is_spell_source(ctx) {
        return Err(err(
            "shuffle_controller_library requires an untargeted V5+ resolving spell",
        ));
    }
    if map.contains_key("target_library_shuffle_version")
        || str_field(map, "player") == Some("$target.0")
    {
        return Err(err(
            "targeted library shuffle is unrepresented: LibraryInstruction::Shuffle only shuffles controller's library",
        ));
    }
    if !targets.is_empty() {
        return Err(err("shuffle_controller_library must be untargeted"));
    }
    require_exact_keys(map, &["op", "player"], "shuffle_controller_library")?;
    if str_field(map, "player") != Some("$controller") {
        return Err(err("shuffle_controller_library requires `$controller`"));
    }
    Ok(Operation::Library {
        instruction: LibraryInstruction::Shuffle,
    })
}

// ============================================================================
// Fail-closed gap stubs (no canonical LibraryInstruction / LibrarySelection)
// ============================================================================

/// Fail-closed stub for bare `shuffle` opcode (0 corpus occurrences).
pub fn lower_shuffle(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "opcode `shuffle` has no corpus occurrences; use `shuffle_controller_library` or `shuffle_into_library`",
    ))
}

/// Fail-closed stub for `exile_top` / `exile_top_library_card`.
///
/// In schema v6+, `exile_top_library_card` shapes are strictly validated via
/// [`super::w8_lib_impulsive::parse_exile_top_library_card`] before failing
/// closed on the missing permanent/linked `LibraryInstruction::ExileTop` variant.
pub fn lower_exile_top(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let op = str_field(map, "op").unwrap_or("exile_top");
    if ctx.schema_version >= 6 && op == super::w8_lib_impulsive::OP_EXILE_TOP_LIBRARY_CARD {
        let spec = super::w8_lib_impulsive::parse_exile_top_library_card(map, ctx.schema_version)?;
        let shape = match spec {
            super::w8_lib_impulsive::ExileTopLibraryCardSpec::Plain { .. } => "plain",
            super::w8_lib_impulsive::ExileTopLibraryCardSpec::LinkedExilePlay { .. } => {
                "linked_exile_play"
            }
            super::w8_lib_impulsive::ExileTopLibraryCardSpec::PlayUntilNextExile { .. } => {
                "play_until_next_exile"
            }
            super::w8_lib_impulsive::ExileTopLibraryCardSpec::LinkedColorCastExile { .. } => {
                "linked_color_cast_exile"
            }
            super::w8_lib_impulsive::ExileTopLibraryCardSpec::SharedTurnExile { .. } => {
                "shared_turn_exile"
            }
            super::w8_lib_impulsive::ExileTopLibraryCardSpec::LinkedLandfallPlay { .. } => {
                "linked_landfall_play"
            }
        };
        return Err(err(format!(
            "opcode `{op}` (`{shape}`) is unrepresented: no permanent or linked LibraryInstruction::ExileTop variant without cast permission"
        )));
    }
    Err(err(format!(
        "opcode `{op}` is unrepresented: no permanent LibraryInstruction::ExileTop variant without cast permission"
    )))
}

/// Fail-closed stub for `reveal_until` / `reveal_until_library_selection`.
///
/// In schema v6+, `reveal_until_library_selection` shapes are strictly
/// validated via [`super::w8_lib_impulsive::parse_reveal_until_library_selection`]
/// before failing closed on the missing `LibrarySelection::RevealUntil` variant.
pub fn lower_reveal_until(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let op = str_field(map, "op").unwrap_or("reveal_until");
    if ctx.schema_version >= 6 && op == super::w8_lib_impulsive::OP_REVEAL_UNTIL_LIBRARY_SELECTION {
        let spec =
            super::w8_lib_impulsive::parse_reveal_until_library_selection(map, ctx.schema_version)?;
        let shape = match spec {
            super::w8_lib_impulsive::RevealUntilLibrarySelectionSpec::Standard { .. } => "standard",
            super::w8_lib_impulsive::RevealUntilLibrarySelectionSpec::ExileCount { .. } => {
                "exile_count"
            }
            super::w8_lib_impulsive::RevealUntilLibrarySelectionSpec::Bare { .. } => "bare",
            super::w8_lib_impulsive::RevealUntilLibrarySelectionSpec::GroupedAssimilation {
                ..
            } => "grouped_assimilation",
        };
        return Err(err(format!(
            "opcode `{op}` (`{shape}`) is unrepresented: missing LibrarySelection::RevealUntil variant"
        )));
    }
    Err(err(format!(
        "opcode `{op}` is unrepresented: missing LibrarySelection::RevealUntil variant"
    )))
}

/// Fail-closed schema-v6 validator for `variable_library_selection`.
pub fn lower_variable_library_selection(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let spec = super::w8_lib_impulsive::parse_variable_library_selection(map, ctx.schema_version)?;
    Err(err(format!(
        "opcode `variable_library_selection` (`{}` / {:?}) is unrepresented: LibrarySelection only supports fixed u16 look counts",
        spec.look_count.kind, spec.selection_policy
    )))
}

/// Fail-closed schema-v6 validator for `discard_hands_then_draw`.
pub fn lower_discard_hands_then_draw(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let spec = super::w8_lib_impulsive::parse_discard_hands_then_draw(map, ctx.schema_version)?;
    let variant = match spec {
        super::w8_lib_impulsive::DiscardHandsThenDrawSpec::Standard { .. } => "standard",
        super::w8_lib_impulsive::DiscardHandsThenDrawSpec::PromptedCount { .. } => "prompted_count",
    };
    Err(err(format!(
        "opcode `discard_hands_then_draw` (`{variant}`) is unrepresented: Operation::DiscardHands only discards without drawing"
    )))
}

/// Fail-closed schema-v6 validator for `exile_fixed_library_tops_and_cast`.
pub fn lower_exile_fixed_library_tops_and_cast(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let spec =
        super::w8_lib_impulsive::parse_exile_fixed_library_tops_and_cast(map, ctx.schema_version)?;
    Err(err(format!(
        "opcode `exile_fixed_library_tops_and_cast` (scope `{}`) is unrepresented: LibraryInstruction::ExileTopAndPermit permits all exiled cards rather than chosen/linked/multi-library subsets",
        spec.scope
    )))
}

/// Fail-closed schema-v6 validator for `choose_owner_library_position`.
pub fn lower_choose_owner_library_position(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let spec =
        super::w8_lib_impulsive::parse_choose_owner_library_position(map, ctx.schema_version)?;
    Err(err(format!(
        "opcode `choose_owner_library_position` (card `{}`, owner index {}) is unrepresented: Operation::MoveToOwnerLibrary requires a fixed LibraryPosition",
        spec.card, spec.player.index
    )))
}

/// Fail-closed schema-v6 validator for `discover`.
pub fn lower_discover(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let spec = super::w8_lib_impulsive::parse_discover(map, ctx.schema_version)?;
    Err(err(format!(
        "opcode `discover` (schema_version {}) is unrepresented: no Operation::Discover or LibraryInstruction::Discover variant exists",
        spec.schema_version
    )))
}

/// Fail-closed stub for `look_at_top` (0 exact corpus occurrences).
pub fn lower_look_at_top(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "opcode `look_at_top` is unrepresented: only LibrarySelection::OrderTop and TopFilteredToHandAndRest exist",
    ))
}

// ============================================================================
// Unit tests
// ============================================================================

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use _np_rules_native::game::artifacts::CardType;
    use serde_json::json;

    fn make_ctx_data(
        event: &str,
        zone: &str,
        caps: Vec<&str>,
        effects: Vec<Value>,
    ) -> (CardRecord, CardProgram) {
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
            effects,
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

    #[test]
    fn scry_widens_events_and_rejects_dynamic_count() {
        let eff = json!({ "op": "scry", "player": "$controller", "count": 1 });
        let (rec, prog) = make_ctx_data(
            "permanent.enter.self",
            "battlefield",
            vec!["library.scry.fixed_controller"],
            vec![eff.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();
        assert_eq!(
            lower_scry(&ctx, eff.as_object().unwrap(), &[], &mut derivs).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Scry { count: 1 },
            }
        );

        let dyn_eff = json!({
            "op": "scry",
            "player": "$controller",
            "count": { "kind": "public_query_effect_amount" }
        });
        assert!(
            lower_scry(&ctx, dyn_eff.as_object().unwrap(), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("dynamic count")
        );
    }

    #[test]
    fn surveil_allows_targeted_multi_clause_spells_and_optional_flag() {
        let eff = json!({ "op": "surveil", "player": "$controller", "count": 2 });
        let (rec, prog) = make_ctx_data(
            "resolve",
            "stack",
            vec!["library.surveil.fixed_controller"],
            vec![eff.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();
        assert_eq!(
            lower_surveil(
                &ctx,
                eff.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut derivs,
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Surveil { count: 2 },
            }
        );

        let opt = json!({ "op": "surveil", "player": "$controller", "count": 1, "optional": true });
        assert_eq!(
            lower_surveil(&ctx, opt.as_object().unwrap(), &[], &mut derivs).unwrap(),
            Operation::OptionalControlled {
                optional: OptionalControlled {
                    actor: RecipientRef::Controller,
                    body: vec![Operation::Library {
                        instruction: LibraryInstruction::Surveil { count: 1 },
                    }],
                },
            }
        );

        let ret = json!({
            "op": "surveil",
            "player": "$controller",
            "count": 4,
            "surveil_return_version": 1
        });
        assert!(lower_surveil(&ctx, ret.as_object().unwrap(), &[], &mut derivs).is_err());
    }

    #[test]
    fn mill_allows_targeted_spell_with_all_active_scope_and_rejects_followup() {
        let eff = json!({ "op": "mill", "scope": "all_active_players", "count": 2 });
        let (rec, prog) = make_ctx_data(
            "resolve",
            "stack",
            vec!["zone.mill.fixed"],
            vec![eff.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();
        assert_eq!(
            lower_mill(
                &ctx,
                eff.as_object().unwrap(),
                &[TargetRequirement::Player],
                &mut derivs,
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Mill {
                    count: 2,
                    player: MillPlayer::AllActive,
                },
            }
        );

        let target_mill = json!({ "op": "mill", "player": "$target.0", "count": 3 });
        assert_eq!(
            lower_mill(
                &ctx,
                target_mill.as_object().unwrap(),
                &[TargetRequirement::Player],
                &mut derivs,
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Mill {
                    count: 3,
                    player: MillPlayer::Target { slot: 0 },
                },
            }
        );
        assert!(lower_mill(&ctx, target_mill.as_object().unwrap(), &[], &mut derivs).is_err());

        let followup = json!({
            "op": "mill",
            "player": "$controller",
            "count": 1,
            "followup": { "kind": "play_committed_public_milled_cards_this_turn" }
        });
        assert!(
            lower_mill(&ctx, followup.as_object().unwrap(), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("followup")
        );
    }

    #[test]
    fn mill_lowers_filtered_public_mill_to_hand_and_rejects_extra_fields() {
        let perm = json!({
            "op": "mill",
            "player": "$controller",
            "count": 4,
            "followup": {
                "kind": "filtered_public_mill_to_hand",
                "count": 4,
                "minimum": 0,
                "maximum": 1,
                "selector": "permanent",
                "schema_version": 4
            }
        });
        let (rec, prog) = make_ctx_data(
            "resolve",
            "stack",
            vec!["zone.mill.fixed"],
            vec![perm.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();
        assert_eq!(
            lower_mill(&ctx, perm.as_object().unwrap(), &[], &mut derivs).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::MillAndFollowup {
                    count: 4,
                    player: MillPlayer::Controller,
                    followup: MillFollowup::FilteredMilledToHand {
                        minimum: 0,
                        maximum: 1,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Graveyard],
                            types_any: vec![
                                CardType::Land,
                                CardType::Creature,
                                CardType::Artifact,
                                CardType::Enchantment,
                                CardType::Planeswalker,
                                CardType::Battle,
                            ],
                            ..ObjectPredicate::default()
                        },
                    },
                },
            }
        );

        for (count, min, max, selector) in [
            (4, 1, 1, "instant, sorcery, or faerie"),
            (3, 0, 1, "artifact creature or vehicle"),
            (4, 0, 1, "hero or enchantment"),
            (4, 0, 2, "land"),
        ] {
            let eff = json!({
                "op": "mill",
                "player": "$controller",
                "count": count,
                "followup": {
                    "kind": "filtered_public_mill_to_hand",
                    "count": count,
                    "minimum": min,
                    "maximum": max,
                    "selector": selector,
                    "schema_version": 4
                }
            });
            assert!(lower_mill(&ctx, eff.as_object().unwrap(), &[], &mut derivs).is_ok());
        }

        // Reject mismatched count, unknown selector, and extra fields.
        for bad in [
            json!({
                "op": "mill",
                "player": "$controller",
                "count": 4,
                "followup": {
                    "kind": "filtered_public_mill_to_hand",
                    "count": 3,
                    "minimum": 0,
                    "maximum": 1,
                    "selector": "permanent",
                    "schema_version": 4
                }
            }),
            json!({
                "op": "mill",
                "player": "$controller",
                "count": 4,
                "followup": {
                    "kind": "filtered_public_mill_to_hand",
                    "count": 4,
                    "minimum": 0,
                    "maximum": 1,
                    "selector": "legendary creature",
                    "schema_version": 4
                }
            }),
            json!({
                "op": "mill",
                "player": "$controller",
                "count": 4,
                "followup": {
                    "kind": "filtered_public_mill_to_hand",
                    "count": 4,
                    "minimum": 0,
                    "maximum": 1,
                    "selector": "permanent",
                    "schema_version": 4,
                    "destination": "battlefield"
                }
            }),
        ] {
            assert!(lower_mill(&ctx, bad.as_object().unwrap(), &[], &mut derivs).is_err());
        }
    }

    #[test]
    fn fixed_library_selection_lowers_up_to_matching_single_and_any_of() {
        let single = json!({
            "op": "fixed_library_selection",
            "player": "$controller",
            "look_count": 5,
            "minimum": 0,
            "maximum": 1,
            "predicate_groups": [[{
                "zones": ["library"],
                "types_any": ["creature"],
                "types_all": [],
                "excluded_types": [],
                "subtypes_all": [],
                "supertypes_all": [],
                "colors_all": [],
                "colors_any": [],
                "keywords_all": [],
                "controller": null,
                "owner": null,
                "token": null,
                "tapped": null,
                "include_phased_out": false,
                "known_to_actor": null,
                "exclude_ref": null
            }]],
            "selection_policy": "up_to_matching",
            "remainder_destination": "library_bottom",
            "remainder_order": "random",
            "public_reveal": false,
            "selected_reveal": true
        });
        let (rec, prog) = make_ctx_data(
            "permanent.enter.self",
            "battlefield",
            vec!["library.select.fixed_controller"],
            vec![single.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();
        match lower_fixed_library_selection(&ctx, single.as_object().unwrap(), &[], &mut derivs)
            .unwrap()
        {
            Operation::Library {
                instruction:
                    LibraryInstruction::Selection {
                        selection:
                            LibrarySelection::TopFilteredToHandAndRest {
                                look_count,
                                minimum,
                                maximum,
                                predicate,
                                rest,
                                random_remainder,
                                selected_reveal,
                                public_reveal,
                            },
                    },
            } => {
                assert_eq!((look_count, minimum, maximum), (5, 0, 1));
                assert_eq!(predicate.zones, vec![Zone::Library]);
                assert_eq!(predicate.types_any, vec![CardType::Creature]);
                assert!(predicate.any_of.is_empty());
                assert_eq!(rest, LibraryRestDestination::Bottom);
                assert!(random_remainder);
                assert!(selected_reveal);
                assert!(!public_reveal);
            }
            other => panic!("unexpected operation: {other:?}"),
        }

        // Union predicate group -> ObjectPredicate::any_of
        let mut union = single.clone();
        union["predicate_groups"] = json!([[
            { "zones": ["library"], "subtypes_any": ["elf"] },
            { "zones": ["library"], "subtypes_any": ["warrior"] }
        ]]);
        match lower_fixed_library_selection(&ctx, union.as_object().unwrap(), &[], &mut derivs)
            .unwrap()
        {
            Operation::Library {
                instruction:
                    LibraryInstruction::Selection {
                        selection: LibrarySelection::TopFilteredToHandAndRest { predicate, .. },
                    },
            } => {
                assert_eq!(predicate.zones, vec![Zone::Library]);
                assert_eq!(predicate.any_of.len(), 2);
            }
            other => panic!("unexpected operation: {other:?}"),
        }

        // Fixed random bottom (Dovin, Grand Arbiter shape)
        let dovin = json!({
            "op": "fixed_library_selection",
            "player": "$controller",
            "look_count": 10,
            "minimum": 3,
            "maximum": 3,
            "predicate_groups": [],
            "selection_policy": "fixed_any",
            "remainder_destination": "library_bottom",
            "remainder_order": "random",
            "public_reveal": false,
            "selected_reveal": false
        });
        assert!(matches!(
            lower_fixed_library_selection(&ctx, dovin.as_object().unwrap(), &[], &mut derivs)
                .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::TopFilteredToHandAndRest {
                        look_count: 10,
                        minimum: 3,
                        maximum: 3,
                        random_remainder: true,
                        ..
                    },
                },
            }
        ));

        // Wire all_matching (TopAllMatchingToHandAndRest) and optional_slots (TopOptionalSlotsToHandAndRest);
        // keep hideaway selected_destination failing closed.
        let mut all_matching = single.clone();
        all_matching["selection_policy"] = json!("all_matching");
        all_matching["maximum"] = json!(5);
        all_matching["remainder_order"] = json!("chosen");
        all_matching["selected_reveal"] = json!(false);
        all_matching["public_reveal"] = json!(true);
        assert!(matches!(
            lower_fixed_library_selection(
                &ctx,
                all_matching.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::TopAllMatchingToHandAndRest {
                        look_count: 5,
                        rest: LibraryRestDestination::Bottom,
                        public_reveal: true,
                        ..
                    },
                },
            }
        ));

        let mut optional_slots = single.clone();
        optional_slots["selection_policy"] = json!("optional_slots");
        optional_slots["minimum"] = json!(0);
        optional_slots["maximum"] = json!(2);
        optional_slots["predicate_groups"] = json!([
            [{ "zones": ["library"], "types_any": ["creature"] }],
            [{ "zones": ["library"], "types_any": ["land"] }]
        ]);
        assert!(matches!(
            lower_fixed_library_selection(
                &ctx,
                optional_slots.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::TopOptionalSlotsToHandAndRest {
                        look_count: 5,
                        rest: LibraryRestDestination::Bottom,
                        random_remainder: true,
                        selected_reveal: true,
                        public_reveal: false,
                        ref slot_predicates,
                    },
                },
            } if slot_predicates.len() == 2
        ));

        let mut hideaway = single;
        hideaway["selected_destination"] = json!("exile_face_down_hideaway");
        assert!(
            lower_fixed_library_selection(&ctx, hideaway.as_object().unwrap(), &[], &mut derivs)
                .is_err()
        );
    }

    #[test]
    fn impulse_order_shuffle_and_gap_stubs() {
        let act = json!({
            "op": "fixed_impulse_access",
            "player": "$controller",
            "count": 3,
            "duration": "until_end_of_turn"
        });
        let (rec, prog) = make_ctx_data(
            "resolve",
            "stack",
            vec!["zone.impulse_access.fixed"],
            vec![act.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();
        assert_eq!(
            lower_fixed_impulse_access(&ctx, act.as_object().unwrap(), &[], &mut derivs).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::ExileTopAndPermit {
                    count: 3,
                    graveyard_free: false,
                    duration: ImpulseDuration::ThisTurn,
                },
            }
        );

        let next_end = json!({
            "op": "fixed_impulse_access",
            "player": "$controller",
            "count": 2,
            "duration": "until_next_end_step"
        });
        assert_eq!(
            lower_fixed_impulse_access(&ctx, next_end.as_object().unwrap(), &[], &mut derivs)
                .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::ExileTopAndPermit {
                    count: 2,
                    graveyard_free: false,
                    duration: ImpulseDuration::UntilNextEndStep,
                },
            }
        );

        // Order top & shuffle on activated ability
        let (act_rec, act_prog) = make_ctx_data("activate", "battlefield", vec![], vec![]);
        let act_base = LoweringContext::new(&act_rec, &act_prog, 6);
        let act_ctx = act_base
            .for_ability(&act_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let order = json!({ "op": "order_library_top", "player": "$controller", "count": 3 });
        assert_eq!(
            lower_order_library_top(&act_ctx, order.as_object().unwrap(), &[], &mut derivs)
                .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::OrderTop { count: 3 },
                },
            }
        );
        let shuf = json!({ "op": "shuffle_controller_library", "player": "$controller" });
        assert_eq!(
            lower_shuffle_controller_library(&act_ctx, shuf.as_object().unwrap(), &[], &mut derivs)
                .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Shuffle,
            }
        );
        let target_shuf = json!({
            "op": "shuffle_controller_library",
            "player": "$target.0",
            "target_library_shuffle_version": 1
        });
        assert!(
            lower_shuffle_controller_library(
                &act_ctx,
                target_shuf.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .is_err()
        );

        // Fail-closed gap stubs
        let empty = Map::new();
        assert!(lower_shuffle(&act_ctx, &empty, &[], &mut derivs).is_err());
        assert!(lower_exile_top(&act_ctx, &empty, &[], &mut derivs).is_err());
        assert!(lower_reveal_until(&act_ctx, &empty, &[], &mut derivs).is_err());
        assert!(lower_look_at_top(&act_ctx, &empty, &[], &mut derivs).is_err());
    }

    #[test]
    fn saga_chapter_and_extended_events_admit_library_ops_and_reject_malformed_chapters() {
        let scry_eff = json!({ "op": "scry", "player": "$controller", "count": 2 });
        let mut derivs = Vec::new();
        for event in [
            "saga.chapter.1",
            "saga.chapter.2",
            "artifact.enter",
            "card.discarded",
            "permanent.graveyard.self",
        ] {
            let (rec, prog) = make_ctx_data(
                event,
                "battlefield",
                vec!["library.scry.fixed_controller"],
                vec![scry_eff.clone()],
            );
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base
                .for_ability(&prog.abilities[0])
                .unwrap()
                .for_instruction(0);
            assert_eq!(
                lower_scry(&ctx, scry_eff.as_object().unwrap(), &[], &mut derivs).unwrap(),
                Operation::Library {
                    instruction: LibraryInstruction::Scry { count: 2 },
                },
                "expected event {event} to be admitted"
            );
        }

        for bad_event in ["saga.chapter.1_2", "saga.chapter.0", "saga.chapter.01"] {
            let (rec, prog) = make_ctx_data(
                bad_event,
                "battlefield",
                vec!["library.scry.fixed_controller"],
                vec![scry_eff.clone()],
            );
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base
                .for_ability(&prog.abilities[0])
                .unwrap()
                .for_instruction(0);
            assert!(
                lower_scry(&ctx, scry_eff.as_object().unwrap(), &[], &mut derivs).is_err(),
                "expected malformed event {bad_event} to be rejected"
            );
        }
    }

    #[test]
    fn fixed_impulse_access_allows_counts_above_three_in_v6() {
        let escape = json!({
            "op": "fixed_impulse_access",
            "player": "$controller",
            "count": 5,
            "duration": "until_end_of_next_turn"
        });
        let (rec, prog) = make_ctx_data(
            "resolve",
            "stack",
            vec!["zone.impulse_access.fixed"],
            vec![escape.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();
        assert_eq!(
            lower_fixed_impulse_access(&ctx, escape.as_object().unwrap(), &[], &mut derivs)
                .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::ExileTopAndPermit {
                    count: 5,
                    graveyard_free: false,
                    duration: ImpulseDuration::UntilEndOfNextTurn,
                },
            }
        );

        let chandra = json!({
            "op": "fixed_impulse_access",
            "player": "$controller",
            "count": 7,
            "duration": "until_end_of_turn"
        });
        let (act_rec, act_prog) = make_ctx_data(
            "activate",
            "battlefield",
            vec!["zone.impulse_access.fixed"],
            vec![chandra.clone()],
        );
        let act_base = LoweringContext::new(&act_rec, &act_prog, 6);
        let act_ctx = act_base
            .for_ability(&act_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert_eq!(
            lower_fixed_impulse_access(&act_ctx, chandra.as_object().unwrap(), &[], &mut derivs)
                .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::ExileTopAndPermit {
                    count: 7,
                    graveyard_free: false,
                    duration: ImpulseDuration::ThisTurn,
                },
            }
        );
    }

    #[test]
    fn v6_controller_library_ops_allow_targeted_multi_clause_spells() {
        let mut derivs = Vec::new();

        // Ral's Outburst shape: targeted damage spell + controller fixed_library_selection
        let rals = json!({
            "op": "fixed_library_selection",
            "player": "$controller",
            "look_count": 2,
            "minimum": 1,
            "maximum": 1,
            "predicate_groups": [],
            "selection_policy": "fixed_any",
            "remainder_destination": "graveyard",
            "remainder_order": "chosen",
            "public_reveal": false,
            "selected_reveal": false
        });
        let (rec, prog) = make_ctx_data(
            "resolve",
            "stack",
            vec!["library.select.fixed_controller"],
            vec![rals.clone()],
        );
        let v6_base = LoweringContext::new(&rec, &prog, 6);
        let v6_ctx = v6_base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert_eq!(
            lower_fixed_library_selection(
                &v6_ctx,
                rals.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut derivs,
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::TopToHandAndRest {
                        look: 2,
                        take: 1,
                        rest: LibraryRestDestination::Graveyard,
                    },
                },
            }
        );
        let v5_base = LoweringContext::new(&rec, &prog, 5);
        let v5_ctx = v5_base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_fixed_library_selection(
                &v5_ctx,
                rals.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut derivs,
            )
            .is_err()
        );

        // Blazing Crescendo shape: targeted creature spell + controller impulse access
        let crescendo = json!({
            "op": "fixed_impulse_access",
            "player": "$controller",
            "count": 1,
            "duration": "until_end_of_next_turn"
        });
        assert_eq!(
            lower_fixed_impulse_access(
                &v6_ctx,
                crescendo.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut derivs,
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::ExileTopAndPermit {
                    count: 1,
                    graveyard_free: false,
                    duration: ImpulseDuration::UntilEndOfNextTurn,
                },
            }
        );
        assert!(
            lower_fixed_impulse_access(
                &v5_ctx,
                crescendo.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut derivs,
            )
            .is_err()
        );

        // Discombobulate shape: targeted counterspell + controller order_library_top
        let discomb = json!({
            "op": "order_library_top",
            "player": "$controller",
            "count": 4
        });
        assert_eq!(
            lower_order_library_top(
                &v6_ctx,
                discomb.as_object().unwrap(),
                &[TargetRequirement::Player],
                &mut derivs,
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::OrderTop { count: 4 },
                },
            }
        );
        assert!(
            lower_order_library_top(
                &v5_ctx,
                discomb.as_object().unwrap(),
                &[TargetRequirement::Player],
                &mut derivs,
            )
            .is_err()
        );
    }

    #[test]
    fn wave7b_admitted_hand_graveyard_and_trigger_events() {
        let mut derivs = Vec::new();
        let waker = json!({
            "op": "fixed_library_selection",
            "player": "$controller",
            "look_count": 2,
            "minimum": 1,
            "maximum": 1,
            "predicate_groups": [],
            "selection_policy": "fixed_any",
            "remainder_destination": "graveyard",
            "remainder_order": "chosen",
            "public_reveal": false,
            "selected_reveal": false
        });
        for (event, zone) in [
            ("activate", "hand"),
            ("activate", "graveyard"),
            ("permanent.graveyard", "battlefield"),
            ("creature.becomes_blocked", "battlefield"),
            ("life.lost", "battlefield"),
            ("card.cycled.self", "hand"),
        ] {
            let (rec, prog) = make_ctx_data(
                event,
                zone,
                vec!["library.select.fixed_controller"],
                vec![waker.clone()],
            );
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base
                .for_ability(&prog.abilities[0])
                .unwrap()
                .for_instruction(0);
            assert!(
                lower_fixed_library_selection(&ctx, waker.as_object().unwrap(), &[], &mut derivs)
                    .is_ok(),
                "expected ({event}, {zone}) to be admitted"
            );
        }
    }

    #[test]
    fn wave7o_saga_chapters_mill_players_and_impulse_hidden_clauses() {
        let mut derivs = Vec::new();

        // 1. Saga chapters 1..=5 on battlefield admit mill/scry/surveil/impulse/selection
        //    (Tymaret Calls the Dead I & II mill 3; chapter III dynamic scry X fails closed).
        let mill3 = json!({ "op": "mill", "player": "$controller", "count": 3 });
        for event in [
            "saga.chapter.1",
            "saga.chapter.2",
            "saga.chapter.3",
            "saga.chapter.4",
            "saga.chapter.5",
        ] {
            let (rec, prog) = make_ctx_data(
                event,
                "battlefield",
                vec!["zone.mill.fixed"],
                vec![mill3.clone()],
            );
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base
                .for_ability(&prog.abilities[0])
                .unwrap()
                .for_instruction(0);
            assert_eq!(
                lower_mill(&ctx, mill3.as_object().unwrap(), &[], &mut derivs).unwrap(),
                Operation::Library {
                    instruction: LibraryInstruction::Mill {
                        count: 3,
                        player: MillPlayer::Controller,
                    },
                },
                "expected {event} to admit mill 3"
            );
        }
        let dyn_scry = json!({
            "op": "scry",
            "player": "$controller",
            "count": { "kind": "public_query_effect_amount" }
        });
        let (srec, sprog) = make_ctx_data(
            "saga.chapter.3",
            "battlefield",
            vec!["library.scry.fixed_controller"],
            vec![dyn_scry.clone()],
        );
        let sbase = LoweringContext::new(&srec, &sprog, 6);
        let sctx = sbase
            .for_ability(&sprog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_scry(&sctx, dyn_scry.as_object().unwrap(), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("dynamic count")
        );

        // 2. mill `players: "$targets"` (Court of Cunning, Tinybones Joins Up, Riverchurn Monument, Singularity Rupture) fails closed explicitly.
        let multi_mill = json!({ "op": "mill", "players": "$targets", "count": 2 });
        let (mrec, mprog) = make_ctx_data(
            "step.begin",
            "battlefield",
            vec!["zone.mill.fixed"],
            vec![multi_mill.clone()],
        );
        let mbase = LoweringContext::new(&mrec, &mprog, 6);
        let mctx = mbase
            .for_ability(&mprog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_mill(
                &mctx,
                multi_mill.as_object().unwrap(),
                &[TargetRequirement::Player],
                &mut derivs,
            )
            .unwrap_err()
            .message
            .contains("players")
        );

        // 3. fixed_impulse_access schema_version 9/13/15/18/22 all fail closed on hidden clauses.
        for (sv, count, expected_substr) in [
            (9, 1, "Urza"),
            (13, 3, "Glimpse the Impossible"),
            (15, 2, "Bonehoard Dracosaur"),
            (18, 1, "Mind's Desire"),
            (22, 1, "Tavern Brawler"),
        ] {
            let eff = json!({
                "op": "fixed_impulse_access",
                "player": "$controller",
                "count": count,
                "duration": "until_end_of_turn",
                "schema_version": sv
            });
            let (irec, iprog) = make_ctx_data(
                "resolve",
                "stack",
                vec!["zone.impulse_access.fixed"],
                vec![eff.clone()],
            );
            let ibase = LoweringContext::new(&irec, &iprog, 6);
            let ictx = ibase
                .for_ability(&iprog.abilities[0])
                .unwrap()
                .for_instruction(0);
            let msg = lower_fixed_impulse_access(&ictx, eff.as_object().unwrap(), &[], &mut derivs)
                .unwrap_err()
                .message;
            assert!(
                msg.contains("hidden clause") && msg.contains(expected_substr),
                "unexpected error for schema_version {sv}: {msg}"
            );
        }
    }

    #[test]
    fn wave7r_counter_and_leave_graveyard_events_and_impulse_sv_10_23() {
        let mut derivs = Vec::new();

        // 1. Accept: counter.put (The Powerful Dragon shape) -> ExileTopAndPermit ThisTurn.
        let impulse1 = json!({
            "op": "fixed_impulse_access",
            "player": "$controller",
            "count": 1,
            "duration": "until_end_of_turn"
        });
        let (prec, pprog) = make_ctx_data(
            "counter.put",
            "battlefield",
            vec!["zone.impulse_access.fixed"],
            vec![impulse1.clone()],
        );
        let pbase = LoweringContext::new(&prec, &pprog, 6);
        let pctx = pbase
            .for_ability(&pprog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert_eq!(
            lower_fixed_impulse_access(&pctx, impulse1.as_object().unwrap(), &[], &mut derivs)
                .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::ExileTopAndPermit {
                    count: 1,
                    graveyard_free: false,
                    duration: ImpulseDuration::ThisTurn,
                },
            }
        );

        // 2. Accept: counter.removed (Regenerations Restored) and card.leave_graveyard (Stonebound Mentor) -> Scry 1.
        let scry1 = json!({ "op": "scry", "player": "$controller", "count": 1 });
        for event in ["counter.removed", "card.leave_graveyard"] {
            let (rec, prog) = make_ctx_data(
                event,
                "battlefield",
                vec!["library.scry.fixed_controller"],
                vec![scry1.clone()],
            );
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base
                .for_ability(&prog.abilities[0])
                .unwrap()
                .for_instruction(0);
            assert_eq!(
                lower_scry(&ctx, scry1.as_object().unwrap(), &[], &mut derivs).unwrap(),
                Operation::Library {
                    instruction: LibraryInstruction::Scry { count: 1 },
                },
                "expected ({event}, battlefield) to admit scry 1"
            );
        }

        // 3. Adjacent reject: exile-zone counter.removed and unadmitted trigger events.
        for (event, zone) in [
            ("counter.removed", "exile"),
            ("permanent.untap", "battlefield"),
            ("card.discarded.batch", "battlefield"),
        ] {
            let (rec, prog) = make_ctx_data(
                event,
                zone,
                vec!["library.scry.fixed_controller"],
                vec![scry1.clone()],
            );
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base
                .for_ability(&prog.abilities[0])
                .unwrap()
                .for_instruction(0);
            assert!(
                lower_scry(&ctx, scry1.as_object().unwrap(), &[], &mut derivs).is_err(),
                "expected ({event}, {zone}) to be rejected"
            );
        }

        // 4. Fail closed: fixed_impulse_access schema_version 10 (Ral, Leyline Prodigy) & 23 (Rundvelt Hordemaster).
        for (sv, count, duration, expected_substr) in [
            (10, 8, "until_end_of_turn", "Ral, Leyline Prodigy"),
            (23, 1, "until_end_of_next_turn", "Rundvelt Hordemaster"),
        ] {
            let eff = json!({
                "op": "fixed_impulse_access",
                "player": "$controller",
                "count": count,
                "duration": duration,
                "schema_version": sv
            });
            let (irec, iprog) = make_ctx_data(
                "resolve",
                "stack",
                vec!["zone.impulse_access.fixed"],
                vec![eff.clone()],
            );
            let ibase = LoweringContext::new(&irec, &iprog, 6);
            let ictx = ibase
                .for_ability(&iprog.abilities[0])
                .unwrap()
                .for_instruction(0);
            let msg = lower_fixed_impulse_access(&ictx, eff.as_object().unwrap(), &[], &mut derivs)
                .unwrap_err()
                .message;
            assert!(
                msg.contains("hidden clause") && msg.contains(expected_substr),
                "unexpected error for schema_version {sv}: {msg}"
            );
        }
    }

    #[test]
    fn wave8m_v6_wired_validators_fail_closed_with_exact_diagnostics() {
        let mut derivs = Vec::new();
        let (rec, prog) = make_ctx_data(
            "resolve",
            "stack",
            vec!["zone.mill.fixed", "library.select.fixed_controller"],
            vec![],
        );
        let v6_base = LoweringContext::new(&rec, &prog, 6);
        let v6_ctx = v6_base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let v5_base = LoweringContext::new(&rec, &prog, 5);
        let v5_ctx = v5_base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);

        let exile_top = json!({
            "op": "exile_top_library_card",
            "player": "$context.target",
            "linked_exile_play": {
                "schema_version": 1,
                "binding_id": "ability-exile:cd3bdabc61de178c12ef4f06",
                "mode": "combat_damage_player_top"
            }
        });
        assert!(
            lower_exile_top(&v6_ctx, exile_top.as_object().unwrap(), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("linked_exile_play")
        );

        let reveal_until = json!({
            "op": "reveal_until_library_selection",
            "schema_version": 1,
            "player": "$controller",
            "predicate_groups": [[{"types_any": ["land"]}]],
            "selection": "matching",
            "stop_count": 1,
            "selected_destination": "hand",
            "entry_tapped": false,
            "remainder_destination": "library_bottom",
            "remainder_order": "random"
        });
        assert!(
            lower_reveal_until(&v6_ctx, reveal_until.as_object().unwrap(), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("standard")
        );

        let var_sel = json!({
            "op": "variable_library_selection",
            "schema_version": 1,
            "player": "$controller",
            "look_count": { "kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1 },
            "minimum": 0,
            "maximum": "all_looked",
            "predicate_groups": [],
            "public_reveal": false,
            "selected_reveal": false,
            "selection_policy": "up_to_any",
            "remainder_destination": "library_bottom",
            "remainder_order": "random"
        });
        assert!(
            lower_variable_library_selection(
                &v5_ctx,
                var_sel.as_object().unwrap(),
                &[],
                &mut derivs
            )
            .is_err()
        );
        assert!(
            lower_variable_library_selection(
                &v6_ctx,
                var_sel.as_object().unwrap(),
                &[],
                &mut derivs
            )
            .unwrap_err()
            .message
            .contains("cast_x_effect_amount")
        );

        let wheel = json!({
            "op": "discard_hands_then_draw",
            "schema_version": 1,
            "actor": "$controller",
            "players": "all",
            "reduction": "greatest",
            "offset": 0
        });
        assert!(
            lower_discard_hands_then_draw(&v6_ctx, wheel.as_object().unwrap(), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("DiscardHands")
        );

        let chosen_imp = json!({
            "op": "exile_fixed_library_tops_and_cast",
            "schema_version": 2,
            "player": "$controller",
            "scope": "controller_chosen_impulse",
            "count": 2,
            "duration": "until_end_of_next_turn"
        });
        assert!(
            lower_exile_fixed_library_tops_and_cast(
                &v6_ctx,
                chosen_imp.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .unwrap_err()
            .message
            .contains("controller_chosen_impulse")
        );

        let lib_pos = json!({
            "op": "choose_owner_library_position",
            "schema_version": 1,
            "card": "$target.0",
            "player": {
                "schema_version": 1,
                "kind": "target_owner_information",
                "index": 0
            }
        });
        assert!(
            lower_choose_owner_library_position(
                &v6_ctx,
                lib_pos.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .unwrap_err()
            .message
            .contains("MoveToOwnerLibrary")
        );

        let disc = json!({
            "op": "discover",
            "schema_version": 1,
            "player": "$controller",
            "amount": 4
        });
        assert!(
            lower_discover(&v6_ctx, disc.as_object().unwrap(), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("discover")
        );

        let curr_ctrl_mill = json!({
            "op": "mill",
            "player": "$target.current_controller.0",
            "count": 3
        });
        assert!(
            lower_mill(
                &v6_ctx,
                curr_ctrl_mill.as_object().unwrap(),
                &[],
                &mut derivs
            )
            .unwrap_err()
            .message
            .contains("TargetCurrentController0")
        );
    }

    #[test]
    fn widened_damage_received_became_target_and_mill_target_slot0() {
        let mut derivs = Vec::new();
        let mill3 = json!({ "op": "mill", "player": "$controller", "count": 3 });
        for event in [
            "damage.received",
            "combat.damage.received",
            "object.became_target",
        ] {
            let (rec, prog) = make_ctx_data(
                event,
                "battlefield",
                vec!["zone.mill.fixed"],
                vec![mill3.clone()],
            );
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base
                .for_ability(&prog.abilities[0])
                .unwrap()
                .for_instruction(0);
            assert_eq!(
                lower_mill(&ctx, mill3.as_object().unwrap(), &[], &mut derivs).unwrap(),
                Operation::Library {
                    instruction: LibraryInstruction::Mill {
                        count: 3,
                        player: MillPlayer::Controller,
                    },
                },
                "expected ({event}, battlefield) to admit mill 3"
            );
        }

        // Targeted mill matches effects/admission.rs: slot 0 must be Player | OpponentPlayer
        // (allows multi-target spells, rejects TargetController).
        let target_mill = json!({ "op": "mill", "player": "$target.0", "count": 2 });
        let (rec, prog) = make_ctx_data(
            "resolve",
            "stack",
            vec!["zone.mill.fixed"],
            vec![target_mill.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert_eq!(
            lower_mill(
                &ctx,
                target_mill.as_object().unwrap(),
                &[TargetRequirement::OpponentPlayer, TargetRequirement::Creature],
                &mut derivs,
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Mill {
                    count: 2,
                    player: MillPlayer::Target { slot: 0 },
                },
            }
        );
        assert!(
            lower_mill(
                &ctx,
                target_mill.as_object().unwrap(),
                &[TargetRequirement::TargetController],
                &mut derivs,
            )
            .is_err()
        );
    }

    #[test]
    fn v6_mill_event_recipient_target_current_controller_and_defending_player() {
        let mut derivs = Vec::new();

        // EventRecipient ($context.player): e.g. Sword of Body and Mind, Shriekgeist, Merfolk Windrobber
        let event_mill = json!({ "op": "mill", "player": "$context.player", "count": 2 });
        let (rec, prog) = make_ctx_data(
            "damage.dealt.self",
            "battlefield",
            vec!["zone.mill.fixed"],
            vec![event_mill.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert_eq!(
            lower_mill(&ctx, event_mill.as_object().unwrap(), &[], &mut derivs).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Mill {
                    count: 2,
                    player: MillPlayer::EventRecipient,
                },
            }
        );

        // TargetCurrentController { slot: 0 } ($target.current_controller.0):
        // e.g. Countermand, Didn't Say Please, Psychic Strike, Thought Collapse
        let tcc_mill =
            json!({ "op": "mill", "player": "$target.current_controller.0", "count": 4 });
        let (rec, prog) = make_ctx_data(
            "resolve",
            "stack",
            vec!["zone.mill.fixed"],
            vec![tcc_mill.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert_eq!(
            lower_mill(
                &ctx,
                tcc_mill.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut derivs,
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Mill {
                    count: 4,
                    player: MillPlayer::TargetCurrentController { slot: 0 },
                },
            }
        );
        // Reject player target and empty targets for TargetCurrentController
        assert!(
            lower_mill(
                &ctx,
                tcc_mill.as_object().unwrap(),
                &[TargetRequirement::Player],
                &mut derivs,
            )
            .is_err()
        );
        assert!(lower_mill(&ctx, tcc_mill.as_object().unwrap(), &[], &mut derivs).is_err());

        // DefendingPlayer ($context.defending_player): e.g. Nemesis of Reason
        let def_mill = json!({ "op": "mill", "player": "$context.defending_player", "count": 10 });
        let (rec, prog) = make_ctx_data(
            "creature.attacks",
            "battlefield",
            vec!["zone.mill.fixed"],
            vec![def_mill.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert_eq!(
            lower_mill(&ctx, def_mill.as_object().unwrap(), &[], &mut derivs).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Mill {
                    count: 10,
                    player: MillPlayer::DefendingPlayer,
                },
            }
        );
        // Reject non-attack event for DefendingPlayer
        let (rec_bad, prog_bad) = make_ctx_data(
            "resolve",
            "stack",
            vec!["zone.mill.fixed"],
            vec![def_mill.clone()],
        );
        let base_bad = LoweringContext::new(&rec_bad, &prog_bad, 6);
        let ctx_bad = base_bad
            .for_ability(&prog_bad.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(lower_mill(&ctx_bad, def_mill.as_object().unwrap(), &[], &mut derivs).is_err());
    }

    #[test]
    fn v6_mill_lossless_followups_and_dynamic_context_amount_gap() {
        let mut derivs = Vec::new();

        // Smuggler's Surprise: choose_up_to_two_creature_or_land_to_hand
        let smugglers = json!({
            "op": "mill",
            "player": "$controller",
            "count": 4,
            "followup": {
                "kind": "choose_up_to_two_creature_or_land_to_hand",
                "schema_version": 1
            }
        });
        let (rec, prog) = make_ctx_data(
            "resolve",
            "stack",
            vec!["zone.mill.fixed"],
            vec![smugglers.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert_eq!(
            lower_mill(&ctx, smugglers.as_object().unwrap(), &[], &mut derivs).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::MillAndFollowup {
                    count: 4,
                    player: MillPlayer::Controller,
                    followup: MillFollowup::FilteredMilledToHand {
                        minimum: 0,
                        maximum: 2,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Graveyard],
                            types_any: vec![CardType::Creature, CardType::Land],
                            ..ObjectPredicate::default()
                        },
                    },
                },
            }
        );

        // Bristlebud Farmer: public_permanent_recovery_version: 1
        let bristle = json!({
            "op": "mill",
            "player": "$controller",
            "count": 3,
            "followup": { "public_permanent_recovery_version": 1 }
        });
        assert_eq!(
            lower_mill(&ctx, bristle.as_object().unwrap(), &[], &mut derivs).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::MillAndFollowup {
                    count: 3,
                    player: MillPlayer::Controller,
                    followup: MillFollowup::FilteredMilledToHand {
                        minimum: 0,
                        maximum: 1,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Graveyard],
                            types_any: vec![
                                CardType::Land,
                                CardType::Creature,
                                CardType::Artifact,
                                CardType::Enchantment,
                                CardType::Planeswalker,
                                CardType::Battle,
                            ],
                            ..ObjectPredicate::default()
                        },
                    },
                },
            }
        );

        // Six: attack_choose_one_land_to_hand (accepted on creature.attacks, rejected on resolve)
        let six = json!({
            "op": "mill",
            "player": "$controller",
            "count": 3,
            "followup": { "kind": "attack_choose_one_land_to_hand", "schema_version": 2 }
        });
        assert!(lower_mill(&ctx, six.as_object().unwrap(), &[], &mut derivs).is_err());
        let (arec, aprog) = make_ctx_data(
            "creature.attacks",
            "battlefield",
            vec!["zone.mill.fixed"],
            vec![six.clone()],
        );
        let abase = LoweringContext::new(&arec, &aprog, 6);
        let actx = abase
            .for_ability(&aprog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert_eq!(
            lower_mill(&actx, six.as_object().unwrap(), &[], &mut derivs).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::MillAndFollowup {
                    count: 3,
                    player: MillPlayer::Controller,
                    followup: MillFollowup::FilteredMilledToHand {
                        minimum: 0,
                        maximum: 1,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Graveyard],
                            types_any: vec![CardType::Land],
                            ..ObjectPredicate::default()
                        },
                    },
                },
            }
        );

        // Dynamic "$context.amount" string fails closed with dynamic count diagnostic.
        let dyn_str = json!({
            "op": "mill",
            "player": "$controller",
            "count": "$context.amount"
        });
        assert!(
            lower_mill(&ctx, dyn_str.as_object().unwrap(), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("dynamic count")
        );
    }

    #[test]
    fn wave3b_library_selection_variants_and_until_next_end_step() {
        let mut derivs = Vec::new();
        let (rec, prog) = make_ctx_data(
            "resolve",
            "stack",
            vec!["library.select.fixed_controller", "zone.impulse_access.fixed"],
            vec![],
        );
        let v6_base = LoweringContext::new(&rec, &prog, 6);
        let v6_ctx = v6_base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let v5_base = LoweringContext::new(&rec, &prog, 5);
        let v5_ctx = v5_base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);

        // 1. TopAllMatchingToHandAndRest: Mulch (graveyard) & Goblin Ringleader (bottom)
        let mulch = json!({
            "op": "fixed_library_selection",
            "player": "$controller",
            "look_count": 4,
            "minimum": 0,
            "maximum": 4,
            "predicate_groups": [[{"types_any": ["land"], "zones": ["library"]}]],
            "selection_policy": "all_matching",
            "remainder_destination": "graveyard",
            "remainder_order": "chosen",
            "public_reveal": true,
            "selected_reveal": false
        });
        assert_eq!(
            lower_fixed_library_selection(&v6_ctx, mulch.as_object().unwrap(), &[], &mut derivs)
                .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::TopAllMatchingToHandAndRest {
                        look_count: 4,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Library],
                            types_any: vec![CardType::Land],
                            ..ObjectPredicate::default()
                        },
                        rest: LibraryRestDestination::Graveyard,
                        public_reveal: true,
                    },
                },
            }
        );
        // Reject unsupported selected_reveal: true and random_remainder: true on all_matching.
        let mut bad_all_reveal = mulch.clone();
        bad_all_reveal["selected_reveal"] = json!(true);
        assert!(
            lower_fixed_library_selection(
                &v6_ctx,
                bad_all_reveal.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .is_err()
        );
        let mut bad_all_random = mulch.clone();
        bad_all_random["remainder_destination"] = json!("library_bottom");
        bad_all_random["remainder_order"] = json!("random");
        assert!(
            lower_fixed_library_selection(
                &v6_ctx,
                bad_all_random.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .is_err()
        );

        // 2. TopOptionalSlotsToHandAndRest: Benefaction of Rhonas & Kaalia, Zenith Seeker
        let benefaction = json!({
            "op": "fixed_library_selection",
            "player": "$controller",
            "look_count": 5,
            "minimum": 0,
            "maximum": 2,
            "predicate_groups": [
                [{"types_any": ["creature"], "zones": ["library"]}],
                [{"types_any": ["enchantment"], "zones": ["library"]}]
            ],
            "selection_policy": "optional_slots",
            "remainder_destination": "graveyard",
            "remainder_order": "chosen",
            "public_reveal": true,
            "selected_reveal": false
        });
        assert!(matches!(
            lower_fixed_library_selection(
                &v6_ctx,
                benefaction.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::TopOptionalSlotsToHandAndRest {
                        look_count: 5,
                        rest: LibraryRestDestination::Graveyard,
                        random_remainder: false,
                        public_reveal: true,
                        selected_reveal: false,
                        ref slot_predicates,
                    },
                },
            } if slot_predicates.len() == 2
        ));
        let mut bad_slots = benefaction.clone();
        bad_slots["maximum"] = json!(3);
        assert!(
            lower_fixed_library_selection(
                &v6_ctx,
                bad_slots.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .is_err()
        );

        // 3. TopToHandAndTop: Telling Time & Diabolic Vision
        let telling_time = json!({
            "op": "fixed_library_selection",
            "player": "$controller",
            "look_count": 3,
            "minimum": 1,
            "maximum": 1,
            "predicate_groups": [],
            "selection_policy": "fixed_any",
            "remainder_destination": "library_top_then_bottom",
            "remainder_order": "chosen",
            "public_reveal": false,
            "selected_reveal": false
        });
        assert_eq!(
            lower_fixed_library_selection(
                &v6_ctx,
                telling_time.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::TopToHandAndTop {
                        look: 3,
                        take_hand: 1,
                        take_top: 1,
                        rest: LibraryRestDestination::Bottom,
                    },
                },
            }
        );
        let diabolic_vision = json!({
            "op": "fixed_library_selection",
            "player": "$controller",
            "look_count": 5,
            "minimum": 1,
            "maximum": 1,
            "predicate_groups": [],
            "selection_policy": "fixed_any",
            "remainder_destination": "library_top",
            "remainder_order": "chosen",
            "public_reveal": false,
            "selected_reveal": false
        });
        assert_eq!(
            lower_fixed_library_selection(
                &v6_ctx,
                diabolic_vision.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::TopToHandAndTop {
                        look: 5,
                        take_hand: 1,
                        take_top: 4,
                        rest: LibraryRestDestination::Bottom,
                    },
                },
            }
        );
        let mut bad_ttb = telling_time.clone();
        bad_ttb["look_count"] = json!(4);
        assert!(
            lower_fixed_library_selection(&v6_ctx, bad_ttb.as_object().unwrap(), &[], &mut derivs)
                .is_err()
        );

        // 4. TopOptionalGraveyard: Traveling Botanist (sv=15) & Gathering Stone (sv=6)
        let botanist = json!({
            "op": "fixed_library_selection",
            "player": "$controller",
            "look_count": 1,
            "minimum": 0,
            "maximum": 1,
            "predicate_groups": [[{"types_all": ["land"], "zones": ["library"]}]],
            "selection_policy": "up_to_matching",
            "remainder_destination": "optional_graveyard",
            "remainder_order": "chosen",
            "public_reveal": false,
            "selected_reveal": true,
            "schema_version": 15
        });
        assert_eq!(
            lower_fixed_library_selection(&v6_ctx, botanist.as_object().unwrap(), &[], &mut derivs)
                .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::TopOptionalGraveyard {
                        look_count: 1,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Library],
                            types_all: vec![CardType::Land],
                            ..ObjectPredicate::default()
                        },
                        selected_reveal: true,
                    },
                },
            }
        );
        let mut bad_opt_gy = botanist.clone();
        bad_opt_gy["public_reveal"] = json!(true);
        assert!(
            lower_fixed_library_selection(
                &v6_ctx,
                bad_opt_gy.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .is_err()
        );
        let mut bad_opt_gy_sv = botanist.clone();
        bad_opt_gy_sv["schema_version"] = json!(99);
        assert!(
            lower_fixed_library_selection(
                &v6_ctx,
                bad_opt_gy_sv.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .is_err()
        );

        // 5. ImpulseDuration::UntilNextEndStep rejected on v5, accepted on v6.
        let questing = json!({
            "op": "fixed_impulse_access",
            "player": "$controller",
            "count": 2,
            "duration": "until_next_end_step"
        });
        assert!(
            lower_fixed_impulse_access(&v5_ctx, questing.as_object().unwrap(), &[], &mut derivs)
                .is_err()
        );
        assert_eq!(
            lower_fixed_impulse_access(&v6_ctx, questing.as_object().unwrap(), &[], &mut derivs)
                .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::ExileTopAndPermit {
                    count: 2,
                    graveyard_free: false,
                    duration: ImpulseDuration::UntilNextEndStep,
                },
            }
        );
    }

    #[test]
    fn lower_mill_routes_schema_v6_dynamic_counts_to_mill_amount() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec!["zone.mill.fixed"], vec![]);
        let v5_base = LoweringContext::new(&rec, &prog, 5);
        let v5_ctx = v5_base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let v6_base = LoweringContext::new(&rec, &prog, 6);
        let v6_ctx = v6_base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        let target_x = json!({
            "op": "mill",
            "player": "$target.0",
            "count": { "kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1 }
        });
        assert!(
            lower_mill(
                &v5_ctx,
                target_x.as_object().unwrap(),
                &[TargetRequirement::Player],
                &mut derivs,
            )
            .is_err()
        );
        let lowered_target_x = lower_mill(
            &v6_ctx,
            target_x.as_object().unwrap(),
            &[TargetRequirement::Player],
            &mut derivs,
        )
        .expect("v6 cast_x mill targeting player lowers to MillAmount");
        assert!(matches!(
            lowered_target_x,
            Operation::Library {
                instruction: LibraryInstruction::MillAmount {
                    player: MillPlayer::Target { slot: 0 },
                    ..
                },
            }
        ));

        let all_x = json!({
            "op": "mill",
            "scope": "all_active_players",
            "count": { "kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1 }
        });
        let lowered_all_x = lower_mill(&v6_ctx, all_x.as_object().unwrap(), &[], &mut derivs)
            .expect("v6 cast_x mill all_active_players lowers to MillAmount");
        assert!(matches!(
            lowered_all_x,
            Operation::Library {
                instruction: LibraryInstruction::MillAmount {
                    player: MillPlayer::AllActive,
                    ..
                },
            }
        ));

        let half = json!({
            "op": "mill",
            "player": "$target.0",
            "count": { "kind": "half_quantity", "divisor": 2, "rounding": "up", "schema_version": 1 }
        });
        assert!(
            lower_mill(
                &v6_ctx,
                half.as_object().unwrap(),
                &[TargetRequirement::Player],
                &mut derivs,
            )
            .is_err()
        );
    }
}
