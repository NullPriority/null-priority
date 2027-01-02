//! Wave-9 closed land-search and filtered library-search lowering helpers.
//!
//! Covers every shape mined from `np_project_v6_wave5/results.jsonl` and
//! `corpus_enriched_jsonl` that is honestly representable on existing
//! `LibraryInstruction` / `LibrarySelection` / `LandSelector` / `LibraryCardFilter`
//! variants without inventing runtime semantics or adding mirror structs.
//!
//! # Wave-5 mining summary (findings / solo-blocked cards)
//!
//! | Reason bucket | Total / Solo | Recoverable on existing IR |
//! |---|---|---|
//! | `land search subtype selector is outside admitted land types` | 22 / 22 | **22 / 22** (all fetchlands, `Farseek`, `Safewright Quest`, `Spoils of Victory`, `Sprouting Goblin`, `Perilous Forays`, `Sand Scout`) |
//! | `land search selector is unsupported` | 40 / 35 | **37 / 32** (`Prismatic Vista`, `Terramorph`, Panoramas, MH3 Landscapes, Tarkir Monuments, `Into the North`, `Spirit of the Aldergard`, `Koth`, etc.; 3 fail closed: `Fabled Passage` v38, `Stoic Farmer` `conditional_placement`, 1 targeted) |
//! | `#9` `land search selector, split destination, reveal or shuffle timing is unsupported` | 224 / 187 | **154 / 126** (`Squadron Hawk`, `Nature's Rhythm`, `Blighted Woodland`, `Armillary Sphere`, `Ranger's Path`, `Skyshroud Claim`, `Hour of Promise`, `Far Wanderings`, `Summoner's Pact`, `Eye of Ugin`, `Treasure Mage`, `Trophy Mage`, `Brightglass Gearhulk`, `Ramosian Commander`, `Sazh Katzroy`, `Open the Gates`, `Nissa's Triumph`, `Buried Alive`, etc.) |
//! | `#52` `search requires untargeted library search with shuffle_after: true` | 113 / 84 | **0 / 0** (needs new artifact/runtime contracts below) |
//! | `search maximum must be u16` | 20 / 13 | **0 / 0** (needs dynamic `max_count` / `all_eligible` bound) |
//!
//! **Combined recoverable on existing `LibrarySelection::SearchLibrary`:**
//! **213 cards (180 solo-blocked)** with zero new enum variants and zero changes
//! to `effects/private_selection.rs`, `view/library.rs`, `policy/library.rs`, or
//! `effects/admission.rs` (V6 `validate_ordered_leaf` already admits
//! `LibrarySelection::SearchLibrary` for `Spell`, `stack_activation`, and `Triggered`).
//!
//! # Design note: exact missing `LandSelector` / `LibrarySelection` variants & fields
//!
//! `LandSelector` currently only supports single basic subtypes
//! (`Basic | Forest | Plains | Island | Swamp | Mountain | AnyLand`). For V6+,
//! `LibrarySelection::SearchLibrary { filter: LibraryCardFilter, .. }` already
//! expresses `SubtypesAny` and `BasicOrSubtype` directly without touching
//! `LandSelector` (preserving V5 wire compatibility). If a future V5/policy update
//! prefers dedicated typed land selectors, the exact missing variants are:
//!
//! ```text
//! // Optional typed land-selector extensions (NOT needed in V6 because SearchLibrary covers them):
//! //   LandSelector::SubtypesAny(Vec<String>)        // fetchlands, Farseek, Safewright Quest, Sand Scout
//! //   LandSelector::BasicOrSubtype(Vec<String>)     // Panoramas, MH3 Landscapes, Tarkir Monuments
//! //   LandSelector::SnowLand                        // Into the North, Spirit of the Aldergard
//! //
//! // genuinely missing artifact/runtime contracts (cannot be lowered onto existing variants):
//! //   Ordered search allocations now use V6 LibrarySearchDestination and selected ordinals.
//! //   2. LibrarySelection::SearchLibrary { min_count: u16, .. }
//! //      CR 701.19b forbids fail-to-find for unrestricted searches (`selector: {}`, min > 0):
//! //      Entomb, Diabolic Intent, Rune-Scarred Demon, Final Parting, Behold the Beyond (21 cards).
//! //   3. LibrarySearchDestination::LibraryTop | LibraryThird + shuffle_after: bool
//! //      #52 top-of-library tutors: Imperial Seal, Sylvan Tutor, Enlightened Tutor,
//! //      Merrow Harbinger, Dune Mover, Sterling Grove, Long-Term Plans (~42 cards).
//! //   4. Targeted / opponent library search (`searching_player`, `library_player`, non-empty `targets`)
//! //      #52 partner-with (Lore Weaver, 54 cards), Extract, Jester's Cap, Exploding Borders,
//! //      Mwonvuli Acid-Moss, Fertilid, Scheming Symmetry (~65 cards).
//! //   5. LibraryCardFilter extensions for `qualification` / `predicate: "qualified_library_query"`
//! //      (excluded_types, excluded_supertypes: Unmarked Grave, Shield-Wall Sentinel, 10 cards).
//! //   6. Distinct/shared selection constraints (`different_names`, `shared_land_type`: Myriad Landscape)
//! //      and `conditional_placement` (Archdruid's Charm, Stoic Farmer, 4 cards).
//! //   7. Dynamic count bounds (`count.maximum: "all_eligible"` / `bound`: Traverse the Outlands,
//! //      Andromedan Automatons, Sarkhan Unbroken, The World Tree, Iname, Death Aspect, 20 cards).
//! //   8. High op-level schema versions (`op.schema_version > 5`, e.g. Fabled Passage v38, v7/v9/v13/v25 riders).
//! ```
//!
//! # Wiring into `lowering/mod.rs` and `lowering/instructions.rs`
//!
//! Standalone module — do not edit existing files until wiring pass:
//! 1. `lowering/mod.rs`: `pub mod w9_land_search;`
//! 2. `lowering/instructions.rs`: either swap `("search", lower_search)` in
//!    `OPCODE_TABLE` to `("search", super::w9_land_search::lower_search_w9)`, OR
//!    call `return super::w9_land_search::try_lower_search_library_v6(ctx, map, targets);`
//!    in place of the trailing `Err(err("land search selector, split destination, ..."))`
//!    and subtype-rejection arms of `lower_search`.

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use np_lowering_input::context::{card_type_from_name, mana_color_from_symbol};
use np_card_program::artifacts::object_predicate::{MAX_ANY_OF_BRANCHES, ManaValueFilter};
use serde_json::{Map, Value};

use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::Operation;
use np_card_program::artifacts::quantity::AmountExpr;
use np_card_program::artifacts::{
    BasicLandDestination, CardType, LandPlacement, LandSearch, LandSelector, LibraryCardFilter,
    LibraryInstruction, LibrarySearchDestination, LibrarySearchRule, LibrarySelection, ManaColor, TokenDefinition,
};

use np_lowering_input::context::{
    LoweringContext, LoweringResult, as_u16, err, exact_keys, is_spell_source, str_field,
};

use crate::land_filter::{
    ALLOWED_SUPERTYPES, as_u32, filter_uses_announced_x, has_only_allowed_keys,
    is_basic_land_selector, is_single_str_array, lower_library_card_filter,
    parse_card_type_list, parse_nonempty_lower_list, single_str_array,
};

const LIBRARY_SPLIT_EVENTS: &[(&str, &str)] = &[
    ("resolve", "stack"),
    ("activate", "battlefield"),
    ("activate", "hand"),
    ("permanent.enter.self", "battlefield"),
    ("creature.attacks", "battlefield"),
];

/// V6+ admitted `(event, active_zone)` pairs for `LibrarySelection::SearchLibrary`.
/// Matches `effects/admission.rs` (spell, stack_activation, and V5+ triggered abilities)
/// while keeping V4/V5 `LIBRARY_SPLIT_EVENTS` untouched.
const SEARCH_LIBRARY_V6_EVENTS: &[(&str, &str)] = &[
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
    ("permanent.sacrificed.self", "battlefield"),
    ("permanent.turned_face_up", "battlefield"),
    ("creature.exploits.self", "battlefield"),
    ("damage.dealt.self", "battlefield"),
    ("damage.dealt", "battlefield"),
    ("damage.received", "battlefield"),
    ("step.begin", "battlefield"),
    ("saga.chapter.1", "battlefield"),
    ("saga.chapter.2", "battlefield"),
    ("saga.chapter.3", "battlefield"),
    ("saga.chapter.4", "battlefield"),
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

const ALLOWED_SEARCH_OP_KEYS: &[&str] = &[
    "op",
    "zone",
    "count",
    "selector",
    "destination",
    "shuffle_after",
    "shuffle_before_placement",
    "enters_tapped_override",
    "reveal",
    "bound",
    "schema_version",
];

/// Maximum `op.schema_version` admitted for plain `SearchLibrary` lowering.
/// Higher versions (e.g. `Fabled Passage` v38, custom v7/v9/v13/v25 riders) fail closed.
const MAX_PLAIN_SEARCH_OP_SCHEMA_VERSION: u16 = 5;

/// Schema versions whose `count.maximum: "all_eligible"` payload is fully and
/// losslessly represented by `LibrarySelection::SearchLibrary { max_count: u16::MAX, .. }`:
/// - `11`: named cards -> hand revealed (`Andromedan Automatons`, `Battalion Foot Soldier`,
///   `Gathering Throng`, `Legion Conquistador`)
/// - `14`: subtype creature cards -> battlefield (`Nissa Revane`, `Sarkhan Unbroken`,
///   `Sarkhan, Dragonsoul`)
/// - `37`: Spirit cards -> graveyard (`Iname, Death Aspect`)
/// - `60`: subtype cards -> battlefield (`The World Tree`, `Realmbreaker, the Invasion Tree`)
/// - `76`: creature cards -> battlefield (`Bilbo, Birthday Celebrant`)
///
/// Explicitly excluded:
/// - `12` (`Goblin Recruiter`, `Dwarven Recruiter`): requires ordered placement on library top
/// - `23` (`Protean Hulk`): carries `combined_mana_value_maximum`
/// - `86` (`Nissa, Who Shakes the World`): enters tapped missing from corpus JSON
fn is_admitted_all_eligible_schema_version(sv: u16) -> bool {
    matches!(sv, 11 | 14 | 37 | 60 | 76)
}

/// Validated untargeted library search envelope shared by `SearchLibrary` lowering.
#[derive(Clone, Debug)]
pub struct ValidatedSearchEnvelope<'a> {
    pub min_count: u16,
    pub max_count: u16,
    pub max_count_expr: Option<AmountExpr>,
    pub selector: &'a Map<String, Value>,
    pub destination: LibrarySearchDestination,
    pub reveal: bool,
    pub ordered: bool,
    pub exile_free_cast_this_turn: bool,
}

fn require_event_zone_in(
    ctx: &LoweringContext<'_>,
    allowed: &[(&str, &str)],
) -> LoweringResult<()> {
    let ability = ctx
        .current_ability
        .ok_or_else(|| err("instruction lacks its checked source ability"))?;
    if allowed.contains(&(ability.event.as_str(), ability.active_zone.as_str())) {
        Ok(())
    } else {
        Err(err(format!(
            "instruction event/zone ({}, {}) is not admitted",
            ability.event, ability.active_zone
        )))
    }
}

/// Callback type for `triggers::lower_trigger`.
pub type LowerTriggerFn = dyn Fn(
    &LoweringContext<'_>,
    &np_lowering_input::input::AbilityIR,
) -> LoweringResult<Option<np_card_program::artifacts::AbilityKind>>;

/// Callback type for `activations::has_loyalty_x`.
pub type HasLoyaltyXFn = dyn Fn(&np_lowering_input::input::AbilityIR) -> bool;

fn require_v6_search_source(
    ctx: &LoweringContext<'_>,
    lower_trigger: &LowerTriggerFn,
) -> LoweringResult<()> {
    if np_lower_layouts::layouts_extra::has_checked_room_unlock(ctx) {
        return Ok(());
    }
    if let Some(ability) = ctx.current_ability
        && ability.event == "spell.cast" && ability.active_zone == "stack"
    {
        if ctx.schema_version == 6 && ctx.instruction_child_depth == 0
            && ctx.current_instruction_index == Some(0) && ctx.current_mode.is_none()
            && np_lower_triggers::self_cast_land_search(ability)
        {
            return Ok(());
        }
        let expected = serde_json::json!({
            "op":"offer_optional_effect","player":"$controller","effects":[{
                "op":"search","zone":"library","count":{"minimum":1,"maximum":1},
                "selector":{"colorless":true,"mana_value":{"minimum":7},"types":["creature"]},
                "destination":"library_top","reveal":true,"schema_version":2,
                "shuffle_after":false,"shuffle_before_placement":true,
            }]
        });
        if ctx.schema_version != 6 || ctx.instruction_child_depth != 1
            || ctx.current_mode.is_some() || ability.target_schema.is_some()
            || ability.effects != [expected]
            || !ctx.has_capability("library.search.fixed_counted")
            || !ctx.has_capability("effect.choice.optional_fixed")
            || !matches!(lower_trigger(ctx, ability)?,
                Some(np_card_program::artifacts::AbilityKind::Triggered {
                    event: np_card_program::artifacts::TriggerEvent::SelfSpellCast,
                }))
        {
            return Err(err("stack source search requires its exact self-cast and optional colorless search"));
        }
    } else if let Some(ability) = ctx.current_ability
        && ability.event == "permanent.designated_renowned.self"
    {
        if !is_exact_renowned_equipment_search(ctx, ability, lower_trigger)? {
            return Err(err("renowned equipment search requires its exact self receipt and optional search"));
        }
    } else if let Some(ability) = ctx.current_ability
        && ability.event == np_lower_layouts::layouts_extra::EVENT_CLASS_LEVEL_CHANGED_SELF
    {
        if !matches!(np_lower_layouts::layouts_extra::lower_class_level_change_trigger(ctx, ability)?,
            Some(np_card_program::artifacts::AbilityKind::Triggered { .. }))
            || !ctx.has_capability("library.search.fixed_counted")
            || !ctx.has_capability("permanent.class.fixed_lifecycle")
        {
            return Err(err("Class search requires its checked Class level trigger"));
        }
    } else {
        require_event_zone_in(ctx, SEARCH_LIBRARY_V6_EVENTS)?;
    }
    Ok(())
}

fn is_exact_renowned_equipment_search(
    ctx: &LoweringContext<'_>,
    ability: &np_lowering_input::input::AbilityIR,
    lower_trigger: &LowerTriggerFn,
) -> LoweringResult<bool> {
    use np_card_program::artifacts::{AbilityKind, TriggerEvent};
    use np_card_program::event_spec::Timing;
    let expected = serde_json::json!({
        "op":"offer_optional_effect","player":"$controller","effects":[{
            "op":"search","zone":"library","count":{"minimum":1,"maximum":1},
            "selector":{"types":["artifact"],"subtypes_any":["equipment"]},
            "destination":"hand","reveal":true,"shuffle_after":true
        }]
    });
    if ctx.schema_version != 6 || ctx.instruction_child_depth != 1 || ctx.current_mode.is_some()
        || !ability.has_capability("effect.choice.optional_fixed")
        || !ability.has_capability("library.search.fixed_type_to_hand")
        || ability.effects != [expected]
    {
        return Ok(false);
    }
    Ok(matches!(lower_trigger(ctx, ability)?,
        Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) })
            if matches!(subscription.timing, Timing::Renowned { self_only: true })))
}

#[test]
fn renowned_equipment_search_binds_the_receipt_and_revealed_hand_destination() {
    use np_card_program::artifacts::instruction_path::InstructionBranch;
    use np_lowering_input::input::{AbilityIR, CardRecord, CardProgram};
    use serde_json::json;
    let mut ability = AbilityIR {
        event: "permanent.designated_renowned.self".into(), active_zone: "battlefield".into(),
        event_condition: Some(json!({"field":"card","op":"eq","value":"$source.ref"})),
        effects: vec![json!({"effects":[{"count":{"maximum":1,"minimum":1},"destination":"hand","op":"search","reveal":true,"selector":{"subtypes_any":["equipment"],"types":["artifact"]},"shuffle_after":true,"zone":"library"}],"op":"offer_optional_effect","player":"$controller"})],
        capability_dependencies: ["effect.choice.optional_fixed","library.search.fixed_type_to_hand","permanent.designation.renowned","trigger.effect.fixed_event","trigger.event.normalized_permanent_designation","trigger.event.normalized_public_action","trigger.placement.apnap"].map(str::to_owned).to_vec(),
        ..Default::default()
    };
    let record = CardRecord::default();
    let program = CardProgram::default();
    let lower = |ability: &AbilityIR| {
        let mut ctx = LoweringContext::new(&record, &program, 6).for_instruction(0);
        ctx.current_ability = Some(ability);
        let ctx = ctx.with_instruction_child(InstructionBranch::Optional, 0);
        let stub_trigger = |_ctx: &LoweringContext<'_>, _ab: &AbilityIR| {
            np_lower_triggers_core::common::build_subscription(
                np_card_program::event_spec::SourceRoster::Battlefield,
                np_card_program::event_spec::Timing::Renowned { self_only: true },
                false,
                None,
                None,
            )
            .map(Some)
        };
        lower_search_w9(
            &ctx,
            ability.effects[0]["effects"][0].as_object().unwrap(),
            &[],
            &mut vec![],
            &stub_trigger,
            &|_| false,
        )
    };
    assert!(matches!(lower(&ability).unwrap(), Operation::Library {
        instruction: LibraryInstruction::Selection { selection: LibrarySelection::SearchLibrary {
            destination: LibrarySearchDestination::Hand, reveal: true, max_count: 1, ..
        }},
    }));
    ability.effects[0]["effects"][0]["selector"]["subtypes_any"] = json!(["vehicle"]);
    assert!(lower(&ability).is_err());
}

fn require_spell_announced_x(
    ctx: &LoweringContext<'_>,
    has_loyalty_x: &HasLoyaltyXFn,
) -> LoweringResult<()> {
    if ctx.schema_version >= 6 && ctx.current_ability.is_some_and(has_loyalty_x) {
        return Ok(());
    }
    if let Some(ability) = ctx.current_ability
        && ability.event == "activate" && ability.active_zone == "battlefield"
        && ctx.schema_version >= 6 && ability.has_capability("activation.mana_cost.announced_x")
        && ability.has_capability("quantity_expression.declared_effect_amount")
        && ability.has_capability("library.search.fixed_counted")
    {
        let raw = ability.cost_schema.as_ref().and_then(Value::as_object)
            .ok_or_else(|| err("activated search X needs an authenticated cost"))?;
        let cost = np_lower_costs::costs::announced_x::parse_announced_x_activation_cost(ctx.schema_version, raw)?;
        if cost.announced_x_symbols == 1 && cost.tap_source && !cost.untap_source
            && !cost.sacrifice_source && !cost.exile_source && !cost.discard_source
            && cost.life_payment == 0 && cost.energy_payment == 0 && cost.loyalty_delta.is_none()
            && cost.source_counter_removal_cost.is_none() && cost.choices.is_empty()
            && cost.announced_x_minimum.is_none() && cost.activation_limit.is_none()
            && cost.mana.generic == 0 && cost.mana.colored == [0; 6]
        {
            return Ok(());
        }
        return Err(err("activated library search needs exactly one X and a tap"));
    }
    if !is_spell_source(ctx) {
        return Err(err(
            "library search announced-X mana-value filter requires a resolving spell",
        ));
    }
    if !ctx
        .record
        .mana_cost
        .as_deref()
        .is_some_and(|cost| cost.contains("{X}"))
    {
        return Err(err("announced X amount requires an {X} printed mana cost"));
    }
    Ok(())
}

/// Only allow fallback to `w9_search_library_emit` for schema versions whose
/// semantics are completely captured by the lowered `LibraryCardFilter` and
/// destination. Versions carrying implicit cost-relative mana-value filters
/// (`25`: Birthing Pod/Vannifar/Oswald/Repurposing Bay/Pyre of Heroes,
/// `26`: Eldritch Evolution/Neoform), missing copy-until-EOT ops
/// (`27`: Scion of the Ur-Dragon), random discard ordering (`20`: Gamble),
/// conditional untap (`38`: Fabled Passage), or other unmodeled riders
/// (`12`, `16`, `21`..=`24`, `29`..=`33`, `61`, `64`, `77`..=`79`, `86`, `89`)
/// must fail closed.
///
/// Admitted `17` (`Defense of the Heart`): the sacrifice runs as a separate
/// preceding `self_zone_move` op, so the `search` op itself is a plain
/// untargeted up-to-2 creature search to battlefield with `shuffle_after: true`.
fn fallback_schema_version_is_sound(map: &Map<String, Value>) -> bool {
    match map.get("schema_version") {
        None => true,
        Some(value) => matches!(value.as_u64(), Some(1..=5 | 7 | 13 | 17 | 95)),
    }
}

pub fn has_search_rule(map: &Map<String, Value>) -> bool {
    map.contains_key("different_names") || map.contains_key("conditional_placement")
        || map.get("qualification").is_some_and(|q| q.get("stat_bound").is_some()
            || q.get("alternatives").is_some())
}

fn lower_search_rule(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use LibrarySearchRule::*;
    use serde_json::json;
    if ctx.schema_version < 6 || !targets.is_empty() {
        return Err(err("special library search requires untargeted V6 context"));
    }
    let unsupported = || err("unsupported library search rule");
    let selector = map.get("selector").ok_or_else(unsupported)?;
    let mut expected = json!({
        "op":"search", "zone":"library", "selector":selector,
        "count":{"minimum":1, "maximum":1}, "destination":"hand",
        "reveal":true, "shuffle_after":true
    });
    let rule = if map.contains_key("different_names") {
        expected["different_names"] = json!(true);
        expected["shuffle_before_placement"] = json!(false);
        expected["schema_version"] = json!(2);
        expected["count"]["minimum"] = json!(0);
        if selector == &json!({"types":["creature"]}) {
            require_event_zone_in(ctx, &[("resolve","stack")])?;
            expected["count"]["maximum"] = json!(2);
            DistinctCreatures
        } else if selector == &json!({"subtypes_any":["aura"],"types":["enchantment"]}) {
            require_event_zone_in(ctx, &[("resolve","stack")])?;
            expected["count"]["maximum"] = json!(3);
            expected["instruction"] = json!("Choose up to three Aura cards with different names.");
            DistinctAuras
        } else if selector == &json!({"alternatives":[
            {"supertypes":["basic"],"types":["land"]},{"subtypes_any":["town"],"types":["land"]}
        ]}) {
            require_event_zone_in(ctx, &[("resolve","stack")])?;
            expected["count"]["maximum"] = json!(2);
            expected["schema_version"] = json!(3);
            expected["destination"] = json!("battlefield");
            expected["reveal"] = json!(false);
            expected["enters_tapped_override"] = json!(true);
            DistinctBasicLandsOrTowns
        } else {
            require_event_zone_in(ctx, &[("permanent.enter.self","battlefield")])?;
            let name = selector.get("excluded_name").and_then(Value::as_str).ok_or_else(unsupported)?;
            if selector != &json!({"subtypes_any":["dragon"],"excluded_name":name}) {
                return Err(unsupported());
            }
            expected["count"]["maximum"] = json!(5);
            DistinctDragonsExcept { name: name.to_owned() }
        }
    } else if map.contains_key("conditional_placement") {
        expected["schema_version"] = json!(4);
        expected["shuffle_before_placement"] = json!(false);
        if selector == &json!({"types":["creature"]})
            && map.get("schema_version").and_then(Value::as_u64) == Some(79)
        {
            require_event_zone_in(ctx, &[("resolve", "stack")])?;
            if !ctx.has_capability("library.search.revealed_hand_or_graveyard")
                || !ctx.has_capability("library.search.fixed_counted")
            {
                return Err(unsupported());
            }
            expected["schema_version"] = json!(79);
            expected["conditional_placement"] = json!({"kind":"hand_or_graveyard","enters_tapped":false});
            RevealedCreatureToHandOrGraveyard
        } else if selector == &json!({"types":["land"],"subtypes_any":["plains"]})
            && map.get("schema_version").and_then(Value::as_u64) == Some(61)
        {
            require_event_zone_in(ctx, &[("activate", "battlefield")])?;
            if !ctx.has_capability("library.search.optional_public_placement")
                || !ctx.has_capability("library.search.fixed_counted")
                || !ctx.has_capability("condition.player.opponent_greater_metric")
            {
                return Err(unsupported());
            }
            expected["schema_version"] = json!(61);
            expected["conditional_placement"] = json!({
                "kind":"optional_public_state", "enters_tapped":true,
                "condition":{"kind":"public_fact_at_least","fact":"opponent_has_greater_metric",
                    "fact_parameter":"land_count","amount":1,"counter_name":null,
                    "predicate":null,"quantity":null,"schema_version":4}
            });
            PlainsTappedOrHandIfBehind
        } else if selector == &json!({"types_any":["creature","land"]}) {
            require_event_zone_in(ctx, &[("resolve","stack")])?;
            expected["conditional_placement"] = json!({"kind":"card_type","card_type":"land","enters_tapped":true});
            LandTappedOtherwiseCreatureToHand
        } else if selector == &json!({"types":["artifact"]}) {
            require_event_zone_in(ctx, &[("permanent.enter.self","battlefield")])?;
            expected["conditional_placement"] = json!({"kind":"mana_value_at_most","maximum":2,"enters_tapped":false});
            SmallArtifactToBattlefield
        } else if selector == &json!({"types":["land"],"supertypes":["basic"],"subtypes_any":["plains"]}) {
            require_event_zone_in(ctx, &[("permanent.enter.self","battlefield")])?;
            expected["conditional_placement"] = json!({
                "kind":"public_state", "enters_tapped":true, "condition":{
                    "kind":"public_fact_at_least","fact":"opponent_has_greater_metric","fact_parameter":"land_count",
                    "amount":1,"counter_name":null,"predicate":null,"quantity":null,"schema_version":4
                }
            });
            BasicPlainsTappedIfBehind
        } else {
            return Err(unsupported());
        }
    } else {
        expected["schema_version"] = json!(7);
        expected["selector"] = json!({"predicate":"qualified_library_query"});
        let mut query = json!({
            "colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":[],
            "include_phased_out":false,"keywords_all":[],"known_to_actor":null,"owner":null,
            "subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,
            "types_all":[],"types_any":[],"zones":["library"]
        });
        let qualification = map.get("qualification").ok_or_else(unsupported)?;
        if let Some(bound) = qualification.get("stat_bound") {
            query["types_all"] = json!(["creature"]);
            expected["qualification"] = json!({"query":query,"schema_version":2,"stat_bound":bound});
            if bound == &json!({"characteristic":"power_or_toughness","comparison":"at_least","value":6}) {
                require_event_zone_in(ctx, &[("creature.dies.self","battlefield")])?;
                CreaturePowerOrToughnessAtLeastSix
            } else {
                require_event_zone_in(ctx, &[("permanent.enter.self","battlefield")])?;
                if bound == &json!({"characteristic":"power","comparison":"at_most","value":2}) {
                    CreaturePowerAtMostTwo
                } else if bound == &json!({"characteristic":"toughness","comparison":"at_most","value":2}) {
                    CreatureToughnessAtMostTwo
                } else {
                    return Err(unsupported());
                }
            }
        } else {
            require_event_zone_in(ctx, &[("activate","battlefield")])?;
            expected["qualification"] = json!({
                "schema_version":4,"query":query,"alternatives":[
                    {"has_mana_ability":true,"types_all":["artifact"]},
                    {"supertypes_all":["basic"],"types_all":["land"]}
                ]
            });
            ManaArtifactOrBasicLand
        }
    };
    if expected.as_object() != Some(map) {
        return Err(unsupported());
    }
    let selection = rule.selection();
    selection.validate().map_err(|e| err(e.detail))?;
    Ok(Operation::Library { instruction: LibraryInstruction::Selection { selection } })
}

fn lower_find_before_discard(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use serde_json::json;
    let search = json!({
        "op":"search","zone":"library","destination":"hand","reveal":false,"shuffle_after":false,
        "count":{"minimum":1,"maximum":1},"schema_version":20,"shuffle_before_placement":false,
        "selector":{}
    });
    let discard = json!({"op":"discard_random_cards","actor":"$controller","players":["$controller"],"count":1});
    let shuffle = json!({"op":"shuffle_controller_library","player":"$controller"});
    if ctx.schema_version < 6 || !targets.is_empty() || !is_spell_source(ctx)
        || ctx.current_instruction_index != Some(0) || ctx.has_instruction_children()
        || !["library.search.hand_random_discard_shuffle","library.search.fixed_counted",
            "zone.discard.fixed_random","library.shuffle.fixed_controller"]
            .into_iter().all(|cap| ctx.has_capability(cap))
        || search.as_object() != Some(map)
        || !ctx.current_ability.is_some_and(|ability| ability.effects == [search, discard, shuffle])
    {
        return Err(err("unrestricted search requires its exact following random discard and shuffle"));
    }
    Ok(Operation::Library { instruction: LibraryInstruction::Selection {
        selection: LibrarySearchRule::UnrestrictedFindBeforeRandomDiscard.selection(),
    }})
}

fn lower_publicly_qualified_search(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use LibrarySearchRule::*;
    use serde_json::json;
    if ctx.schema_version < 6 || !targets.is_empty() || !ctx.has_capability("library.search.fixed_counted") {
        return Err(err("publicly qualified search requires an untargeted V6 library instruction"));
    }
    let mut expected = json!({
        "op":"search","zone":"library","destination":"hand","reveal":true,"shuffle_after":true,
        "count":{"minimum":1,"maximum":1},"schema_version":2,"shuffle_before_placement":false,
        "selector":{"mana_value":{"maximum":0}}
    });
    let rule = if ctx.has_capability("library.search.controlled_land_mana_value")
        && ctx.has_capability("quantity_expression.public_query_effect_amount")
    {
        require_event_zone_in(ctx, &[("resolve","stack")])?;
        expected["controlled_land_mana_value_version"] = json!(1);
        ManaValueByControlledLands
    } else if ctx.has_capability("library.search.controller_black_devotion_mana_value")
        && ctx.has_capability("state_query.devotion.current")
    {
        require_event_zone_in(ctx, &[("permanent.enter.self","battlefield")])?;
        expected["controller_black_devotion_mana_value_version"] = json!(1);
        ManaValueByBlackDevotion
    } else if ctx.has_capability("library.search.legendary_creature_shared_color_after_ring")
        && ctx.has_capability("designation.ring.temptation")
        && ctx.current_instruction_index == Some(1)
        && ctx.current_ability.is_some_and(|ability| matches!(ability.effects.as_slice(), [first, second]
            if first == &json!({"op":"tempt_with_the_ring","player":"$controller"})
                && second.as_object() == Some(map)))
    {
        require_event_zone_in(ctx, &[("resolve","stack")])?;
        expected["selector"] = json!({"no_matching_colors":true});
        expected["ring_legendary_color_search_version"] = json!(1);
        ColorSharedWithLegendaryCreature
    } else {
        return Err(err("unsupported source for publicly qualified search"));
    };
    if expected.as_object() != Some(map) {
        return Err(err("publicly qualified search changed its filter, reveal, or shuffle"));
    }
    Ok(Operation::Library { instruction: LibraryInstruction::Selection { selection: rule.selection() } })
}

fn lower_search_cohort(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use LibrarySearchRule::*;
    use serde_json::json;
    if ctx.schema_version < 6 || !targets.is_empty() || !ctx.has_capability("library.search.fixed_counted") {
        return Err(err("search cohort requires its exact untargeted library instruction"));
    }
    let mut expected = json!({
        "op":"search","zone":"library","destination":"battlefield","reveal":false,"shuffle_after":true,
        "count":{"minimum":0,"maximum":2},"schema_version":2,"enters_tapped_override":true,
        "shuffle_before_placement":false
    });
    let rule = if ctx.has_capability("library.search.creature_subset_total_mana_value") {
        require_event_zone_in(ctx, &[("creature.dies.self", "battlefield")])?;
        if !ctx.has_capability("trigger.event.normalized_zone_change") {
            return Err(err("creature cohort requires its self-death occurrence"));
        }
        expected = json!({
            "op":"search","zone":"library","destination":"battlefield","reveal":false,"shuffle_after":true,
            "count":{"minimum":0,"maximum":"all_eligible"},"schema_version":23,
            "combined_mana_value_maximum":6,"selector":{"types_any":["creature"],"mana_value":{"maximum":6}}
        });
        CreatureCohortManaValueAtMostSix
    } else {
        require_event_zone_in(ctx, &[("activate", "battlefield")])?;
        if !ctx.has_capability("activation.source_zone_change.fixed") {
            return Err(err("paired land search requires its paid source departure"));
        }
        if ctx.has_capability("library.search.paired_land_subtypes") {
            expected["paired_land_subtypes"] = json!(true);
            expected["selector"] = json!({"types":["land"],"subtypes_any":["forest","plains"]});
            PairedForestAndPlains
        } else if ctx.has_capability("library.search.two_basic_lands_shared_type") {
            expected["shared_land_type"] = json!(true);
            expected["selector"] = json!({"types":["land"],"supertypes":["basic"]});
            TwoBasicLandsWithSharedType
        } else {
            return Err(err("unsupported library cohort relation"));
        }
    };
    if expected.as_object() != Some(map) {
        return Err(err("search cohort changed its role, aggregate, or timing"));
    }
    Ok(Operation::Library { instruction: LibraryInstruction::Selection { selection: rule.selection() } })
}

fn lower_sacrifice_bound_search(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use LibrarySearchRule::*;
    use serde_json::json;
    if ctx.schema_version < 6 || !targets.is_empty() || !ctx.has_capability("library.search.fixed_counted") {
        return Err(err("sacrifice search requires one untargeted library instruction"));
    }
    let selector = map.get("selector").ok_or_else(|| err("sacrifice search requires a selector"))?;
    let ability = ctx.current_ability.ok_or_else(|| err("sacrifice search requires an authored ability"))?;
    let mut expected = json!({
        "op":"search", "zone":"library", "selector": selector,
        "count":{"minimum":1,"maximum":1}, "destination":"battlefield",
        "reveal":false, "shuffle_after":true, "schema_version":25
    });
    let rule = if ctx.has_capability("library.search.basic_land_after_shuffle_untap") {
        require_event_zone_in(ctx, &[("activate", "battlefield")])?;
        if !ctx.has_capability("activation.source_zone_change.fixed")
            || ability.cost_schema.as_ref().and_then(|cost| cost.get("tap_source")) != Some(&Value::Bool(true))
            || ability.cost_schema.as_ref().and_then(|cost| cost.get("sacrifice_source")) != Some(&Value::Bool(true))
        {
            return Err(err("post-shuffle land untap requires tap-and-sacrifice source payment"));
        }
        expected["selector"] = json!({"types":["land"],"supertypes":["basic"]});
        expected["schema_version"] = json!(38);
        expected["enters_tapped_override"] = json!(true);
        expected["shuffle_before_placement"] = json!(false);
        BasicLandTappedThenUntapIfFour
    } else if is_spell_source(ctx) {
        if !ctx.has_capability("casting.additional_cost.fixed_sacrifice")
            || !ctx.has_capability("quantity_expression.paid_sacrifice_mana_value")
            || !ctx.has_capability("library.search.paid_creature_mana_value_bound")
        {
            return Err(err("paid creature search requires its exact additional spell cost"));
        }
        let template = ability.template_id().unwrap_or_default();
        expected["selector"] = json!({"types":["creature"]});
        expected["schema_version"] = json!(26);
        if template.split('+').any(|part| part == "paid-creature-next-mana-value-entry-counter-v1")
            && ctx.has_capability("counter.producer.effect_entry")
            && ctx.has_capability("counter.placement.quantity_replacement")
        {
            expected["paid_creature_entry_counter"] = json!(true);
            PaidCreatureNextManaValueWithCounter
        } else if template.split('+').any(|part| part == "paid-creature-mana-value-library-search-v1") {
            PaidCreatureManaValueAtMostTwoMore
        } else {
            return Err(err("unsupported paid creature search template"));
        }
    } else {
        require_event_zone_in(ctx, &[("activate", "battlefield")])?;
        if !ctx.has_capability("activation.selected_zone_change.fixed") {
            return Err(err("paid search lacks the selected sacrifice capability"));
        }
        if selector == &json!({"types":["artifact"]})
            && ctx.has_capability("library.search.paid_artifact_mana_value_plus_one")
        {
            PaidArtifactNextManaValue
        } else if ctx.has_capability("library.search.paid_creature_mana_value_plus_one") {
            if selector == &json!({"types":["creature"]}) {
                PaidCreatureNextManaValue { shared_type:false }
            } else if selector == &json!({"types":["creature"],"share_paid_creature_type":true}) {
                PaidCreatureNextManaValue { shared_type:true }
            } else {
                return Err(err("paid creature search has unsupported selector fields"));
            }
        } else {
            return Err(err("paid search does not bind the sacrifice characteristic"));
        }
    };
    if expected.as_object() != Some(map) {
        return Err(err("sacrifice search changed count, destination, or ordering"));
    }
    Ok(Operation::Library { instruction: LibraryInstruction::Selection { selection: rule.selection() } })
}

/// Drop-in handler matching `OPCODE_TABLE`'s `("search", Handler)` signature.
///
/// Preserves every existing V4/V5/V6 `SearchBasicLand` and `LandSelector` fast path
/// first, then lowers remaining V6+ restricted untargeted library searches onto
/// `LibrarySelection::SearchLibrary`.
fn legendary_permanent_power_search_node() -> Value {
    serde_json::json!({
        "op":"search","schema_version":2,"zone":"library","destination":"battlefield",
        "count":{"minimum":1,"maximum":1},"reveal":false,"shuffle_after":true,
        "shuffle_before_placement":false,
        "selector":{"mana_value":{"maximum":0},"supertypes":["legendary"],
            "types_any":["artifact","battle","creature","enchantment","land","planeswalker"]},
        "legendary_permanent_source_power_search":{
            "binding_id":null,"characteristic":"power","coefficient":1,"history_fact":null,
            "kind":"scalar_effect_amount","origin":"source_characteristic","schema_version":1
        }
    })
}

pub fn lower_legendary_permanent_below_source_power(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let sealed = legendary_permanent_power_search_node();
    if ctx.schema_version != 6 || ctx.current_instruction_index != Some(0)
        || ctx.current_mode.is_some() || ctx.has_instruction_children() || !targets.is_empty()
        || sealed.as_object() != Some(map)
        || !ctx.current_ability.is_some_and(|ability|
            ability.event == "activate" && ability.active_zone == "battlefield"
                && ability.target_schema.is_none() && ability.modes.is_empty()
                && ability.effects.as_slice() == std::slice::from_ref(&sealed))
        || !["library.search.fixed_counted","library.search.legendary_permanent_below_source_power",
            "quantity_expression.scalar_effect_amount"].into_iter().all(|cap| ctx.has_capability(cap))
    {
        return Err(err("legendary permanent search requires its exact activated source-power bound"));
    }
    Ok(Operation::Library { instruction: LibraryInstruction::Selection {
        selection: LibrarySearchRule::LegendaryPermanentBelowSourcePower.selection(),
    }})
}

#[cfg(test)]
#[test]
fn legendary_permanent_power_search_lowers_only_its_exact_pinned_shape() {
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    let node = legendary_permanent_power_search_node();
    let ability = AbilityIR {
        event: "activate".into(), active_zone: "battlefield".into(), face_id: Some("front".into()),
        capability_dependencies: ["library.search.fixed_counted", "library.search.legendary_permanent_below_source_power",
            "quantity_expression.scalar_effect_amount"].into_iter().map(str::to_owned).collect(),
        effects: vec![node], ..AbilityIR::default()
    };
    let record = CardRecord::default();
    let mut program = CardProgram {
        faces: vec![FaceIR { face_id: "front".into(), ..FaceIR::default() }],
        abilities: vec![ability], ..CardProgram::default()
    };
    let lower = |program: &CardProgram| {
        let ability = &program.abilities[0];
        let ctx = LoweringContext::new(&record, program, 6).for_ability(ability).unwrap().for_instruction(0);
        lower_legendary_permanent_below_source_power(&ctx, ability.effects[0].as_object().unwrap(), &[])
    };
    assert!(matches!(lower(&program), Ok(Operation::Library {
        instruction: LibraryInstruction::Selection { selection },
    }) if selection == LibrarySearchRule::LegendaryPermanentBelowSourcePower.selection()));
    program.abilities[0].effects[0]["selector"]["mana_value"]["maximum"] = serde_json::json!(3);
    assert!(lower(&program).is_err());
}

pub fn lower_search_w9(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    lower_trigger: &LowerTriggerFn,
    has_loyalty_x: &HasLoyaltyXFn,
) -> LoweringResult<Operation> {
    if map.get("schema_version").and_then(Value::as_u64) == Some(20)
        && ctx.has_capability("library.search.hand_random_discard_shuffle")
    {
        return lower_find_before_discard(ctx, map, targets);
    }
    if ["controlled_land_mana_value_version", "controller_black_devotion_mana_value_version",
        "ring_legendary_color_search_version"].into_iter().any(|key| map.contains_key(key))
    {
        return lower_publicly_qualified_search(ctx, map, targets);
    }
    if ["paired_land_subtypes","shared_land_type","combined_mana_value_maximum"].into_iter()
        .any(|key| map.contains_key(key))
    {
        return lower_search_cohort(ctx, map, targets);
    }
    if matches!(map.get("schema_version").and_then(Value::as_u64), Some(25 | 26 | 38))
        && [
            "library.search.paid_creature_mana_value_plus_one",
            "library.search.paid_artifact_mana_value_plus_one",
            "library.search.paid_creature_mana_value_bound",
            "library.search.basic_land_after_shuffle_untap",
        ].into_iter().any(|cap| ctx.has_capability(cap))
    {
        return lower_sacrifice_bound_search(ctx, map, targets);
    }
    if has_search_rule(map) {
        return lower_search_rule(ctx, map, targets);
    }
    if map.contains_key("allocation") {
        if !exact_keys(map, &[
            "op", "zone", "count", "selector", "destination", "reveal", "schema_version",
            "shuffle_after", "shuffle_before_placement", "allocation",
        ]) || str_field(map, "op") != Some("search")
            || str_field(map, "destination") != Some("hand")
            || str_field(map, "zone") != Some("library")
            || map["schema_version"].as_u64() != Some(5)
            || map["shuffle_after"].as_bool() != Some(true)
            || map["shuffle_before_placement"].as_bool() != Some(false)
            || !targets.is_empty()
            || !map["count"].as_object().is_some_and(|c| exact_keys(c, &["minimum", "maximum"]))
        {
            return Err(err("unsupported allocation search envelope"));
        }
    }
    if let Some(op) = lower_existing_land_search_fast_path(ctx, map, targets, lower_trigger)? {
        return Ok(op);
    }
    if map.contains_key("allocation") {
        if let Some(op) = try_lower_degenerate_battlefield_allocation(ctx, map, targets, has_loyalty_x)? {
            return Ok(op);
        }
        return lower_ordered_search(ctx, map);
    }
    match try_lower_search_library_v6(ctx, map, targets, lower_trigger, has_loyalty_x) {
        Ok(op) => Ok(op),
        Err(orig_err) => {
            if !fallback_schema_version_is_sound(map) {
                return Err(orig_err);
            }
            match crate::search_search_library_emit::lower_search_library(ctx, map, targets) {
                Ok(Some(op)) => {
                    // Enforce the same runtime soundness invariants as this module:
                    // 1. Announced-{X} mana-value filters require a resolving {X} spell.
                    // 2. Filtered library searches to hand must reveal (CR 701.19b);
                    //    unrestricted searches (e.g. Diabolic Intent) do not.
                    // 3. Share the checked V6 source guard with the primary decoder.
                    if let Operation::Library {
                        instruction:
                            LibraryInstruction::Selection {
                                selection:
                                    LibrarySelection::SearchLibrary {
                                        ref filter,
                                        destination,
                                        reveal,
                                        ..
                                    },
                            },
                    } = op
                    {
                        require_v6_search_source(ctx, lower_trigger)?;
                        if filter_uses_announced_x(filter) {
                            require_spell_announced_x(ctx, has_loyalty_x)?;
                        }
                        if destination == LibrarySearchDestination::Hand
                            && !filter.is_empty()
                            && !reveal
                        {
                            return Err(orig_err);
                        }
                    }
                    Ok(op)
                }
                Ok(None) => {
                    if let Some(op) = try_lower_qualified_keyword_search_v6(ctx, map, targets)? {
                        return Ok(op);
                    }
                    Err(orig_err)
                }
                Err(_) => Err(orig_err),
            }
        }
    }
}

/// Lower V6+ untargeted `qualified_library_query` searches that carry
/// `keywords_all`, `keywords_any`, and/or `type_or_keyword` (e.g.
/// *Shield-Wall Sentinel*, *Mwonvuli Beast Tracker*, *Mystical Teachings*,
/// *Waterlogged Teachings // Inundated Archive*) onto
/// `LibrarySelection::SearchLibrary`.
///
/// Unsupported qualification shapes (`stat_bound`, `has_mana_ability` /
/// `alternatives`, non-library zones, non-neutral extra query keys, etc.)
/// remain fail-closed (`Ok(None)`).
fn try_lower_qualified_keyword_search_v6(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Option<Operation>> {
    const ALLOWED_QUAL_OP_KEYS: &[&str] = &[
        "op",
        "zone",
        "count",
        "selector",
        "qualification",
        "destination",
        "shuffle_after",
        "shuffle_before_placement",
        "enters_tapped_override",
        "reveal",
        "optional",
        "searching_player",
        "schema_version",
    ];
    const ALLOWED_QUALIFICATION_KEYS: &[&str] = &[
        "schema_version",
        "query",
        "mana_value_max",
        "mana_values_any",
        "keywords_all",
        "keywords_any",
        "type_or_keyword",
    ];
    const NEUTRAL_QUERY_KEYS: &[&str] = &[
        "colors_all",
        "commander",
        "controller",
        "exclude_ref",
        "excluded_controllers",
        "excluded_subtypes",
        "include_phased_out",
        "keywords_none",
        "known_to_actor",
        "minimum_color_count",
        "numeric_characteristic",
        "owner",
        "state_predicate",
        "tapped",
        "token",
    ];

    if ctx.schema_version < 6 || !targets.is_empty() {
        return Ok(None);
    }
    if str_field(map, "zone") != Some("library") {
        return Ok(None);
    }
    if has_only_allowed_keys(map, ALLOWED_QUAL_OP_KEYS).is_some() {
        return Ok(None);
    }
    if let Some(opt) = map.get("optional")
        && opt.as_bool() != Some(false)
    {
        return Ok(None);
    }
    if let Some(sp) = map.get("searching_player")
        && sp.as_str() != Some("$controller")
    {
        return Ok(None);
    }
    let Some(selector) = map.get("selector").and_then(Value::as_object) else {
        return Ok(None);
    };
    if selector.len() != 1
        || selector.get("predicate").and_then(Value::as_str) != Some("qualified_library_query")
    {
        return Ok(None);
    }
    let Some(qual) = map.get("qualification").and_then(Value::as_object) else {
        return Ok(None);
    };
    if has_only_allowed_keys(qual, ALLOWED_QUALIFICATION_KEYS).is_some() {
        return Ok(None);
    }
    if let Some(version) = qual.get("schema_version")
        && as_u32(version).is_none()
    {
        return Ok(None);
    }
    let Some(query) = qual.get("query").and_then(Value::as_object) else {
        return Ok(None);
    };
    let Some(count) = map.get("count").and_then(Value::as_object) else {
        return Ok(None);
    };
    let Some(min_count) = count.get("minimum").and_then(as_u16) else {
        return Ok(None);
    };
    let Some(max_count) = count.get("maximum").and_then(as_u16) else {
        return Ok(None);
    };
    if max_count == 0 || min_count > max_count {
        return Ok(None);
    }
    require_event_zone_in(ctx, SEARCH_LIBRARY_V6_EVENTS)?;
    let (destination, reveal) = validate_search_destination(map)?;

    let is_empty_or_null = |v: &Value| matches!(v, Value::Null) || v.as_array().is_some_and(Vec::is_empty);
    let is_neutral = |v: &Value| {
        matches!(v, Value::Null | Value::Bool(false)) || v.as_array().is_some_and(Vec::is_empty)
    };

    let mut filter = LibraryCardFilter::default();
    for (key, entry) in query {
        match key.as_str() {
            "zones" => {
                let Some(zones) = entry.as_array() else {
                    return Ok(None);
                };
                if zones.len() != 1 || zones[0].as_str() != Some("library") {
                    return Ok(None);
                }
            }
            "types_all" => {
                if !is_empty_or_null(entry) {
                    filter.types_all =
                        parse_card_type_list(entry, "search.qualification.query.types_all")?;
                }
            }
            "types_any" => {
                if !is_empty_or_null(entry) {
                    filter.types_any =
                        parse_card_type_list(entry, "search.qualification.query.types_any")?;
                }
            }
            "subtypes_all" => {
                if !is_empty_or_null(entry) {
                    filter.subtypes_all = parse_nonempty_lower_list(
                        entry,
                        "search.qualification.query.subtypes_all",
                    )?;
                }
            }
            "subtypes_any" => {
                if !is_empty_or_null(entry) {
                    filter.subtypes_any = parse_nonempty_lower_list(
                        entry,
                        "search.qualification.query.subtypes_any",
                    )?;
                }
            }
            "supertypes_all" => {
                if !is_empty_or_null(entry) {
                    let supertypes = parse_nonempty_lower_list(
                        entry,
                        "search.qualification.query.supertypes_all",
                    )?;
                    for st in &supertypes {
                        if !ALLOWED_SUPERTYPES.contains(&st.as_str()) {
                            return Err(err(format!(
                                "unsupported library search supertype `{st}`"
                            )));
                        }
                    }
                    filter.supertypes_all = supertypes;
                }
            }
            "excluded_types" => {
                if !is_empty_or_null(entry) {
                    filter.excluded_types =
                        parse_card_type_list(entry, "search.qualification.query.excluded_types")?;
                }
            }
            "excluded_supertypes" => {
                if !is_empty_or_null(entry) {
                    let supertypes = parse_nonempty_lower_list(
                        entry,
                        "search.qualification.query.excluded_supertypes",
                    )?;
                    for st in &supertypes {
                        if !ALLOWED_SUPERTYPES.contains(&st.as_str()) {
                            return Err(err(format!(
                                "unsupported library search excluded supertype `{st}`"
                            )));
                        }
                    }
                    filter.excluded_supertypes = supertypes;
                }
            }
            "keywords_all" => {
                if !is_empty_or_null(entry) {
                    filter.keywords_all = parse_nonempty_lower_list(
                        entry,
                        "search.qualification.query.keywords_all",
                    )?;
                }
            }
            "keywords_any" => {
                if !is_empty_or_null(entry) {
                    filter.keywords_any = parse_nonempty_lower_list(
                        entry,
                        "search.qualification.query.keywords_any",
                    )?;
                }
            }
            "colors_any" => {
                if !is_empty_or_null(entry) {
                    let arr = entry
                        .as_array()
                        .ok_or_else(|| err("search.qualification.query.colors_any must be an array"))?;
                    let mut colors = Vec::with_capacity(arr.len());
                    for raw in arr {
                        let symbol = raw.as_str().ok_or_else(|| {
                            err("search.qualification.query.colors_any entries must be strings")
                        })?;
                        match mana_color_from_symbol(symbol) {
                            Some(color) if color != ManaColor::Colorless => colors.push(color),
                            _ => {
                                return Err(err(format!(
                                    "unsupported library search color `{symbol}`"
                                )));
                            }
                        }
                    }
                    filter.colors_any = colors;
                }
            }
            "colorless" => {
                if !entry.is_null() {
                    filter.colorless = Some(
                        entry
                            .as_bool()
                            .ok_or_else(|| err("search.qualification.query.colorless must be a boolean"))?,
                    );
                }
            }
            other if NEUTRAL_QUERY_KEYS.contains(&other) => {
                if !is_neutral(entry) {
                    return Ok(None);
                }
            }
            _ => return Ok(None),
        }
    }

    if let Some(raw) = qual.get("keywords_all")
        && !is_empty_or_null(raw)
    {
        let parsed = parse_nonempty_lower_list(raw, "search.qualification.keywords_all")?;
        if !filter.keywords_all.is_empty() && filter.keywords_all != parsed {
            return Ok(None);
        }
        filter.keywords_all = parsed;
    }
    if let Some(raw) = qual.get("keywords_any")
        && !is_empty_or_null(raw)
    {
        let parsed = parse_nonempty_lower_list(raw, "search.qualification.keywords_any")?;
        if !filter.keywords_any.is_empty() && filter.keywords_any != parsed {
            return Ok(None);
        }
        filter.keywords_any = parsed;
    }

    let type_or_keyword = match qual.get("type_or_keyword") {
        None | Some(Value::Null) => None,
        Some(raw) => {
            let Some(tok) = raw.as_object() else {
                return Ok(None);
            };
            if !exact_keys(tok, &["type", "keyword"]) {
                return Ok(None);
            }
            let Some(type_name) = str_field(tok, "type") else {
                return Ok(None);
            };
            let Some(card_type) = card_type_from_name(type_name) else {
                return Ok(None);
            };
            let Some(keyword) = str_field(tok, "keyword").map(str::trim) else {
                return Ok(None);
            };
            if keyword.is_empty() {
                return Ok(None);
            }
            Some((card_type, keyword.to_ascii_lowercase()))
        }
    };

    if filter.keywords_all.is_empty()
        && filter.keywords_any.is_empty()
        && type_or_keyword.is_none()
    {
        return Ok(None);
    }

    let mv_max = match qual.get("mana_value_max") {
        None | Some(Value::Null) => None,
        Some(raw) => match as_u32(raw) {
            Some(v) => Some(v),
            None => return Ok(None),
        },
    };
    let mv_any = match qual.get("mana_values_any") {
        None | Some(Value::Null) => Vec::new(),
        Some(raw) => {
            let Some(items) = raw.as_array() else {
                return Ok(None);
            };
            let mut out = Vec::with_capacity(items.len());
            for item in items {
                match as_u32(item) {
                    Some(v) => out.push(v),
                    None => return Ok(None),
                }
            }
            out
        }
    };
    if mv_max.is_some() && !mv_any.is_empty() {
        return Ok(None);
    }
    if type_or_keyword.is_some() && !mv_any.is_empty() {
        return Ok(None);
    }
    if let Some(max) = mv_max {
        filter.mana_value = Some(ManaValueFilter::AtMost(max));
    } else if mv_any.len() == 1 {
        filter.mana_value = Some(ManaValueFilter::Equal(mv_any[0]));
    } else if !mv_any.is_empty() {
        if mv_any.len() > MAX_ANY_OF_BRANCHES {
            return Ok(None);
        }
        filter.any_of = mv_any
            .into_iter()
            .map(|mv| LibraryCardFilter {
                mana_value: Some(ManaValueFilter::Equal(mv)),
                ..Default::default()
            })
            .collect();
    }
    if let Some((card_type, keyword)) = type_or_keyword {
        filter.any_of = vec![
            LibraryCardFilter {
                types_all: vec![card_type],
                ..Default::default()
            },
            LibraryCardFilter {
                keywords_all: vec![keyword],
                ..Default::default()
            },
        ];
    }

    let selection = LibrarySelection::SearchLibrary {
        filter,
        max_count,
        destination,
        reveal,
        max_count_expr: None,
        ordered: false,
        exile_free_cast_this_turn: false,
    };
    selection.validate().map_err(|e| err(e.detail))?;
    Ok(Some(Operation::Library {
        instruction: LibraryInstruction::Selection { selection },
    }))
}

/// Selection order binds each card to a destination. Restricted searches may
/// fail to find. Unrestricted searches must take all available cards up to the cap.
fn lower_ordered_search(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("ordered library search requires V6"));
    }
    require_event_zone_in(ctx, SEARCH_LIBRARY_V6_EVENTS)?;
    let selector = map["selector"].as_object().ok_or_else(|| err("missing split selector"))?;
    let reveal = map["reveal"].as_bool().ok_or_else(|| err("missing split reveal policy"))?;
    let min = as_u16(&map["count"]["minimum"]);
    let max_count = as_u16(&map["count"]["maximum"]).ok_or_else(|| err("invalid split maximum"))?;
    let filter = if selector.is_empty() && min == Some(2) && !reveal {
        LibraryCardFilter::default()
    } else if min == Some(0) && reveal {
        lower_library_card_filter(selector)?.0
    } else {
        return Err(err("invalid split search bounds or reveal policy"));
    };
    let allocation = map["allocation"].as_object().ok_or_else(|| err("missing search allocation"))?;
    if !exact_keys(allocation, &[
        "first_count", "first_destination", "first_tapped", "remainder_destination",
    ]) {
        return Err(err("unexpected allocation fields"));
    }
    let destination = match (
        as_u16(&allocation["first_count"]),
        str_field(allocation, "first_destination"),
        allocation["first_tapped"].as_bool(),
        str_field(allocation, "remainder_destination"),
    ) {
        (Some(1), Some("battlefield"), Some(true), Some("hand")) =>
            LibrarySearchDestination::FirstTappedRestHand,
        (Some(2), Some("battlefield"), Some(true), Some("hand")) =>
            LibrarySearchDestination::FirstTwoTappedRestHand,
        (Some(1), Some("hand"), Some(false), Some("graveyard")) =>
            LibrarySearchDestination::FirstHandRestGraveyard,
        _ => return Err(err("unsupported search allocation")),
    };
    let selection = LibrarySelection::SearchLibrary {
        filter,
        max_count,
        destination,
        reveal,
        max_count_expr: None,
        ordered: true,
        exile_free_cast_this_turn: false,
    };
    selection.validate().map_err(|e| err(e.detail))?;
    Ok(Operation::Library {
        instruction: LibraryInstruction::Selection { selection },
    })
}

/// Lower degenerate `allocation` search ops where `first_count >= max_count` and
/// `first_destination == "battlefield"` (so `remainder_destination` is mathematically
/// unreachable), such as `Harrow` and `Dreamscape Artist`.
fn try_lower_degenerate_battlefield_allocation(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    has_loyalty_x: &HasLoyaltyXFn,
) -> LoweringResult<Option<Operation>> {
    if ctx.schema_version < 6 || !targets.is_empty() {
        return Ok(None);
    }
    if str_field(map, "zone") != Some("library")
        || map.get("shuffle_after").and_then(Value::as_bool) != Some(true)
        || map.get("shuffle_before_placement").and_then(Value::as_bool) != Some(false)
    {
        return Ok(None);
    }
    let Some(alloc) = map.get("allocation").and_then(Value::as_object) else {
        return Ok(None);
    };
    if !exact_keys(
        alloc,
        &[
            "first_count",
            "first_destination",
            "first_tapped",
            "remainder_destination",
        ],
    ) {
        return Ok(None);
    }
    let Some(first_count) = as_u16(&alloc["first_count"]) else {
        return Ok(None);
    };
    if str_field(alloc, "first_destination") != Some("battlefield") {
        return Ok(None);
    }
    let Some(first_tapped) = alloc["first_tapped"].as_bool() else {
        return Ok(None);
    };
    let Some(count) = map.get("count").and_then(Value::as_object) else {
        return Ok(None);
    };
    let Some(min_count) = count.get("minimum").and_then(as_u16) else {
        return Ok(None);
    };
    let Some(max_count) = count.get("maximum").and_then(as_u16) else {
        return Ok(None);
    };
    // A basic-land search may fail to find even when the source IR records
    // a fixed requested count. Both bounds lower to the same restricted search.
    if first_count != 2 || max_count != 2 || !matches!(min_count, 0 | 2) || first_tapped
        || str_field(alloc, "remainder_destination") != Some("hand")
        || map["reveal"].as_bool() != Some(false)
        || !map["selector"].as_object().is_some_and(is_basic_land_selector)
    {
        return Ok(None);
    }
    require_event_zone_in(ctx, SEARCH_LIBRARY_V6_EVENTS)?;
    let Some(selector) = map.get("selector").and_then(Value::as_object) else {
        return Ok(None);
    };
    let (filter, uses_announced_x) = lower_library_card_filter(selector)?;
    if uses_announced_x {
        require_spell_announced_x(ctx, has_loyalty_x)?;
    }
    let destination = if first_tapped {
        LibrarySearchDestination::BattlefieldTapped
    } else {
        LibrarySearchDestination::Battlefield
    };
    let selection = LibrarySelection::SearchLibrary {
        filter,
        max_count,
        destination,
        reveal: false,
        max_count_expr: None,
        ordered: false,
        exile_free_cast_this_turn: false,
    };
    selection.validate().map_err(|e| err(e.detail))?;
    Ok(Some(Operation::Library {
        instruction: LibraryInstruction::Selection { selection },
    }))
}

/// Existing closed `SearchBasicLand` and `LandSelector` fast paths from
/// `lowering/instructions.rs::lower_search`, preserved verbatim for V4/V5/V6 parity.
pub fn lower_existing_land_search_fast_path(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    lower_trigger: &LowerTriggerFn,
) -> LoweringResult<Option<Operation>> {
    if ctx.schema_version < 4 {
        return Err(err("search requires schema version 4+"));
    }
    if require_event_zone_in(ctx, LIBRARY_SPLIT_EVENTS).is_err() {
        if ctx.schema_version >= 6
            && targets.is_empty()
            && str_field(map, "zone") == Some("library")
            && require_v6_search_source(ctx, lower_trigger).is_ok()
        {
            return Ok(None);
        }
        return require_event_zone_in(ctx, LIBRARY_SPLIT_EVENTS).map(|()| None);
    }
    if !targets.is_empty()
        || str_field(map, "zone") != Some("library")
        || map.get("shuffle_after").and_then(Value::as_bool) != Some(true)
    {
        // In V6+, untargeted library searches with `shuffle_after: false`
        // (such as `library_top` / `library_third` tutors with
        // `shuffle_before_placement: true`) must fall through to
        // `try_lower_search_library_v6`, which validates shuffle timing per
        // destination and still fails closed otherwise.
        if ctx.schema_version >= 6
            && targets.is_empty()
            && str_field(map, "zone") == Some("library")
        {
            return Ok(None);
        }
        return Err(err(
            "search requires untargeted library search with shuffle_after: true",
        ));
    }
    let count = map
        .get("count")
        .and_then(Value::as_object)
        .ok_or_else(|| err("search count bounds must be an object"))?;
    let min = as_u16(count.get("minimum").unwrap_or(&Value::Null))
        .ok_or_else(|| err("search minimum must be u16"))?;
    let max = match as_u16(count.get("maximum").unwrap_or(&Value::Null)) {
        Some(value) => value,
        None => {
            let max_val = count.get("maximum").unwrap_or(&Value::Null);
            let is_dynamic_candidate = max_val.as_str() == Some("all_eligible")
                || (max_val.is_null()
                    && (map.contains_key("bound")
                        || map.get("schema_version").and_then(as_u16) == Some(78)));
            if ctx.schema_version >= 6
                && is_dynamic_candidate
                && targets.is_empty()
                && str_field(map, "zone") == Some("library")
            {
                return Ok(None);
            }
            return Err(err("search maximum must be u16"));
        }
    };
    let selector = map
        .get("selector")
        .and_then(Value::as_object)
        .ok_or_else(|| err("search selector must be an object"))?;
    let dest = str_field(map, "destination")
        .ok_or_else(|| err("search requires string field `destination`"))?;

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
        return Ok(Some(Operation::Library {
            instruction: LibraryInstruction::SearchBasicLand {
                destination: BasicLandDestination::BattlefieldTapped,
            },
        }));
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
        return Ok(Some(Operation::Library {
            instruction: LibraryInstruction::SearchBasicLand {
                destination: BasicLandDestination::HandRevealed,
            },
        }));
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
                Some("forest") => Some(LandSelector::Forest),
                Some("plains") => Some(LandSelector::Plains),
                Some("island") if ctx.schema_version >= 6 => Some(LandSelector::Island),
                Some("swamp") if ctx.schema_version >= 6 => Some(LandSelector::Swamp),
                Some("mountain") if ctx.schema_version >= 6 => Some(LandSelector::Mountain),
                // Multi-subtype fetchlands / Farseek / Safewright Quest fall through to SearchLibrary in V6+.
                _ => None,
            }
        } else if ctx.schema_version >= 6 && exact_keys(selector, &["types"]) {
            Some(LandSelector::AnyLand)
        } else {
            None
        };

        if let Some(land_selector) = land_selector {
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
                return Ok(Some(Operation::Library {
                    instruction: LibraryInstruction::Selection {
                        selection: LibrarySelection::SearchLand {
                            search: LandSearch {
                                selector: land_selector,
                                placement,
                            },
                        },
                    },
                }));
            }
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
        && map.get("schema_version").and_then(as_u16) == Some(5)
        && let Some(alloc) = map.get("allocation").and_then(Value::as_object)
        && exact_keys(
            alloc,
            &[
                "first_count",
                "first_destination",
                "first_tapped",
                "remainder_destination",
            ],
        )
        && as_u16(&alloc["first_count"]) == Some(1)
        && str_field(alloc, "first_destination") == Some("battlefield")
        && alloc["first_tapped"].as_bool() == Some(true)
        && str_field(alloc, "remainder_destination") == Some("hand")
    {
        return Ok(Some(Operation::Library {
            instruction: LibraryInstruction::Selection {
                selection: LibrarySelection::SearchLand {
                    search: LandSearch {
                        selector: LandSelector::Basic,
                        placement: LandPlacement::FirstTappedSecondToHand,
                    },
                },
            },
        }));
    }

    Ok(None)
}

/// Lower any closed V6+ untargeted restricted library search onto
/// `LibrarySelection::SearchLibrary`.
///
/// Fails closed on:
/// - `schema_version < 6`, unsupported event/zone, or non-empty `targets`
/// - `zone != "library"`, `shuffle_after != true`, or `shuffle_before_placement != false`
/// - unknown op keys (`allocation`, `conditional_placement`, `qualification`,
///   `different_names`, `shared_land_type`, `searching_player`, `library_player`, etc.)
/// - `op.schema_version > 5` (e.g. `Fabled Passage` v38)
/// - unrestricted empty selectors (CR 701.19b forbids fail-to-find without a stated quality)
/// - filtered `hand` searches without explicit `reveal: true`
/// - `graveyard` searches with `reveal: true`
/// - dynamic/non-u16 `count.maximum` (`"all_eligible"`, `null`)
/// - unknown selector keys or unsupported `mana_value` / color / type / depth values
pub fn try_lower_search_library_v6(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    lower_trigger: &LowerTriggerFn,
    has_loyalty_x: &HasLoyaltyXFn,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "land search selector, split destination, reveal or shuffle timing is unsupported",
        ));
    }
    let env = validate_search_op_envelope(ctx, map, targets, lower_trigger)?;
    let (filter, uses_announced_x) = if env.exile_free_cast_this_turn
        && env.selector.len() == 1
        && str_field(env.selector, "predicate") == Some("colorless_nonland")
    {
        (
            LibraryCardFilter {
                colorless: Some(true),
                excluded_types: vec![CardType::Land],
                ..Default::default()
            },
            false,
        )
    } else {
        lower_library_card_filter(env.selector)?
    };
    if uses_announced_x {
        require_spell_announced_x(ctx, has_loyalty_x)?;
    }

    let selection = LibrarySelection::SearchLibrary {
        filter,
        max_count: env.max_count,
        max_count_expr: env.max_count_expr,
        destination: env.destination,
        reveal: env.reveal,
        ordered: env.ordered,
        exile_free_cast_this_turn: env.exile_free_cast_this_turn,
    };
    selection.validate().map_err(|e| err(e.detail))?;

    Ok(Operation::Library {
        instruction: LibraryInstruction::Selection { selection },
    })
}

#[cfg(test)]
#[test]
fn optional_self_cast_search_preserves_its_revealed_colorless_creature_filter() {
    use serde_json::json;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord};
    use np_card_program::artifacts::instruction_path::InstructionBranch;
    use np_card_program::artifacts::object_predicate::ManaValueFilter;

    let node = json!({
        "op":"search","zone":"library","count":{"minimum":1,"maximum":1},
        "selector":{"colorless":true,"mana_value":{"minimum":7},"types":["creature"]},
        "destination":"library_top","reveal":true,"schema_version":2,
        "shuffle_after":false,"shuffle_before_placement":true,
    });
    let mut ability = AbilityIR {
        event: "spell.cast".into(), active_zone: "stack".into(), trust_level: "trusted".into(),
        event_condition: Some(json!({"all":[
            {"field":"controller","op":"eq","value":"$source.controller"},
            {"field":"card","op":"eq","value":"$source.ref"}
        ]})),
        capability_dependencies: [
            "effect.choice.optional_fixed","library.search.fixed_counted","trigger.effect.fixed_event",
            "trigger.event.normalized_spell_cast","trigger.placement.apnap"
        ].into_iter().map(String::from).collect(),
        effects: vec![json!({"op":"offer_optional_effect","player":"$controller","effects":[node]})],
        ..Default::default()
    };
    let record = CardRecord::default();
    let program = CardProgram::default();
    let lower = |ability: &AbilityIR| {
        let mut ctx = LoweringContext::new(&record, &program, 6).for_instruction(0);
        ctx.current_ability = Some(ability);
        let ctx = ctx.with_instruction_child(InstructionBranch::Optional, 0);
        let stub_trigger = |_ctx: &LoweringContext<'_>, _ab: &AbilityIR| {
            Ok(Some(np_card_program::artifacts::AbilityKind::Triggered {
                event: np_card_program::artifacts::TriggerEvent::SelfSpellCast,
            }))
        };
        try_lower_search_library_v6(
            &ctx,
            ability.effects[0]["effects"][0].as_object().unwrap(),
            &[],
            &stub_trigger,
            &|_| false,
        )
    };
    assert!(matches!(lower(&ability).unwrap(), Operation::Library {
        instruction: LibraryInstruction::Selection {
            selection: LibrarySelection::SearchLibrary {
                filter, reveal: true, max_count: 1, destination: LibrarySearchDestination::LibraryTop, ..
            }
        },
    } if filter.colorless == Some(true) && filter.mana_value == Some(ManaValueFilter::AtLeast(7))));
    ability.effects[0]["effects"][0]["selector"]["mana_value"]["minimum"] = json!(6);
    assert!(lower(&ability).is_err());
}

/// Validate the top-level `search` JSON envelope for `LibrarySelection::SearchLibrary`.
pub fn validate_search_op_envelope<'a>(
    ctx: &LoweringContext<'_>,
    map: &'a Map<String, Value>,
    targets: &[TargetRequirement],
    lower_trigger: &LowerTriggerFn,
) -> LoweringResult<ValidatedSearchEnvelope<'a>> {
    require_v6_search_source(ctx, lower_trigger)?;
    if !targets.is_empty() || str_field(map, "zone") != Some("library") {
        return Err(err("search requires untargeted library search"));
    }
    if let Some(bad_key) = has_only_allowed_keys(map, ALLOWED_SEARCH_OP_KEYS) {
        return Err(err(format!(
            "land search op carries unsupported field `{bad_key}`"
        )));
    }
    let count = map
        .get("count")
        .and_then(Value::as_object)
        .ok_or_else(|| err("search count bounds must be an object"))?;
    let min_count = as_u16(count.get("minimum").unwrap_or(&Value::Null))
        .ok_or_else(|| err("search minimum must be u16"))?;
    let op_sv = match map.get("schema_version") {
        None => None,
        Some(sv_val) => {
            Some(as_u16(sv_val).ok_or_else(|| err("search op schema_version must be u16"))?)
        }
    };
    let max_raw = count.get("maximum").unwrap_or(&Value::Null);
    let mut max_count_expr: Option<AmountExpr> = None;
    let mut ordered = false;
    let mut exile_free_cast_this_turn = false;
    let max_count = match as_u16(max_raw) {
        Some(max) => {
            if map.contains_key("bound") {
                return Err(err("search bound requires count.maximum: null"));
            }
            if let Some(sv) = op_sv
                && !(1..=MAX_PLAIN_SEARCH_OP_SCHEMA_VERSION).contains(&sv)
            {
                return Err(err(format!(
                    "search op schema_version {sv} exceeds admitted plain SearchLibrary version"
                )));
            }
            max
        }
        None if max_raw.as_str() == Some("all_eligible") => {
            if map.contains_key("bound") || min_count != 0 {
                return Err(err("search maximum must be u16"));
            }
            if op_sv == Some(12)
                && str_field(map, "destination") == Some("library_top")
                && map.get("reveal").and_then(Value::as_bool) == Some(true)
                && map.get("shuffle_after").and_then(Value::as_bool) == Some(false)
                && map.get("shuffle_before_placement").and_then(Value::as_bool) == Some(true)
            {
                // Dwarven Recruiter / Goblin Recruiter: ordered placement on library top.
                ordered = true;
                u16::MAX
            } else if op_sv.is_some_and(is_admitted_all_eligible_schema_version)
                && map.get("shuffle_after").and_then(Value::as_bool) == Some(true)
            {
                u16::MAX
            } else {
                return Err(err("search maximum must be u16"));
            }
        }
        None if max_raw.is_null() => {
            if min_count != 0 {
                return Err(err("search maximum must be u16"));
            }
            if let Some(bound_val) = map.get("bound") {
                if op_sv != Some(8)
                    || map.get("shuffle_after").and_then(Value::as_bool) != Some(true)
                {
                    return Err(err("search maximum must be u16"));
                }
                let expr =
                    np_lower_queries::quantities::lower_amount(bound_val, ctx.schema_version)
                        .map_err(|e| err(e.to_string()))?;
                max_count_expr = Some(expr);
                u16::MAX
            } else if op_sv == Some(78)
                && str_field(map, "destination") == Some("exile")
                && map.get("reveal").and_then(Value::as_bool) == Some(false)
                && map.get("shuffle_after").and_then(Value::as_bool) == Some(true)
            {
                // Ugin, Eye of the Storms (-11): exile any number of colorless nonland
                // cards, then shuffle; cast them this turn without paying mana costs.
                let selector_obj = map
                    .get("selector")
                    .and_then(Value::as_object)
                    .ok_or_else(|| err("search selector must be an object"))?;
                if selector_obj.len() != 1
                    || str_field(selector_obj, "predicate") != Some("colorless_nonland")
                {
                    return Err(err("search maximum must be u16"));
                }
                exile_free_cast_this_turn = true;
                u16::MAX
            } else {
                return Err(err("search maximum must be u16"));
            }
        }
        None => return Err(err("search maximum must be u16")),
    };
    if max_count == 0 || min_count > max_count {
        return Err(err(format!(
            "search count bounds ({min_count}..={max_count}) are invalid"
        )));
    }

    let selector = map
        .get("selector")
        .and_then(Value::as_object)
        .ok_or_else(|| err("search selector must be an object"))?;

    let (destination, reveal) = validate_search_destination(map)?;

    Ok(ValidatedSearchEnvelope {
        min_count,
        max_count,
        max_count_expr,
        selector,
        destination,
        reveal,
        ordered,
        exile_free_cast_this_turn,
    })
}

/// Validate `destination`, `enters_tapped_override`, and `reveal` consistency.
pub fn validate_search_destination(
    map: &Map<String, Value>,
) -> LoweringResult<(LibrarySearchDestination, bool)> {
    let dest = str_field(map, "destination")
        .ok_or_else(|| err("search requires string field `destination`"))?;
    let enters_tapped = match map.get("enters_tapped_override") {
        None => None,
        Some(value) => Some(
            value
                .as_bool()
                .ok_or_else(|| err("search enters_tapped_override must be a boolean"))?,
        ),
    };
    let explicit_reveal = match map.get("reveal") {
        None => None,
        Some(value) => Some(
            value
                .as_bool()
                .ok_or_else(|| err("search reveal must be a boolean"))?,
        ),
    };

    match dest {
        "battlefield" => {
            if map.get("shuffle_after").and_then(Value::as_bool) != Some(true) {
                return Err(err(
                    "search requires untargeted library search with shuffle_after: true",
                ));
            }
            if let Some(sbp) = map.get("shuffle_before_placement")
                && sbp.as_bool() != Some(false)
            {
                return Err(err(
                    "land search shuffle_before_placement must be false when present",
                ));
            }
            let destination = match enters_tapped {
                Some(true) => LibrarySearchDestination::BattlefieldTapped,
                Some(false) | None => LibrarySearchDestination::Battlefield,
            };
            Ok((destination, explicit_reveal.unwrap_or(false)))
        }
        "hand" => {
            if map.get("shuffle_after").and_then(Value::as_bool) != Some(true) {
                return Err(err(
                    "search requires untargeted library search with shuffle_after: true",
                ));
            }
            if let Some(sbp) = map.get("shuffle_before_placement")
                && sbp.as_bool() != Some(false)
            {
                return Err(err(
                    "land search shuffle_before_placement must be false when present",
                ));
            }
            if enters_tapped.is_some() {
                return Err(err(
                    "search enters_tapped_override is only valid for battlefield destination",
                ));
            }
            // CR 701.19b: searching a hidden library for a card with a stated quality
            // and putting it into hand requires revealing the chosen card(s).
            if explicit_reveal != Some(true) {
                return Err(err(
                    "filtered library search to hand requires explicit reveal: true",
                ));
            }
            Ok((LibrarySearchDestination::Hand, true))
        }
        "graveyard" => {
            if map.get("shuffle_after").and_then(Value::as_bool) != Some(true) {
                return Err(err(
                    "search requires untargeted library search with shuffle_after: true",
                ));
            }
            if let Some(sbp) = map.get("shuffle_before_placement")
                && sbp.as_bool() != Some(false)
            {
                return Err(err(
                    "land search shuffle_before_placement must be false when present",
                ));
            }
            if enters_tapped.is_some() {
                return Err(err(
                    "search enters_tapped_override is only valid for battlefield destination",
                ));
            }
            if explicit_reveal == Some(true) {
                return Err(err("library search to graveyard does not use reveal: true"));
            }
            Ok((LibrarySearchDestination::Graveyard, false))
        }
        "exile" => {
            if map.get("shuffle_after").and_then(Value::as_bool) != Some(true) {
                return Err(err(
                    "search requires untargeted library search with shuffle_after: true",
                ));
            }
            if let Some(sbp) = map.get("shuffle_before_placement")
                && sbp.as_bool() != Some(false)
            {
                return Err(err(
                    "land search shuffle_before_placement must be false when present",
                ));
            }
            if enters_tapped.is_some() {
                return Err(err(
                    "search enters_tapped_override is only valid for battlefield destination",
                ));
            }
            Ok((LibrarySearchDestination::Exile, explicit_reveal.unwrap_or(false)))
        }
        "library_top" | "library_third" => {
            if enters_tapped.is_some() {
                return Err(err(
                    "search enters_tapped_override is only valid for battlefield destination",
                ));
            }
            if map.get("shuffle_after").and_then(Value::as_bool) != Some(false)
                || map.get("shuffle_before_placement").and_then(Value::as_bool) != Some(true)
            {
                return Err(err(
                    "library top/third search requires shuffle_after: false and shuffle_before_placement: true",
                ));
            }
            let destination = if dest == "library_top" {
                LibrarySearchDestination::LibraryTop
            } else {
                LibrarySearchDestination::LibraryThird
            };
            Ok((destination, explicit_reveal.unwrap_or(false)))
        }
        other => Err(err(format!(
            "unsupported library search destination `{other}`"
        ))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn lower_search_w9(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        super::lower_search_w9(
            ctx,
            map,
            targets,
            derivatives,
            &|_ctx, _ab| Ok(None),
            &|_ab| false,
        )
    }
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    #[test]
    fn revealed_search_placement_keeps_separate_hand_graveyard_and_tapped_land_rules() {
        let base = json!({
            "op":"search","count":{"minimum":1,"maximum":1},"destination":"hand",
            "reveal":true,"shuffle_after":true,"shuffle_before_placement":false,
            "schema_version":79,"selector":{"types":["creature"]},"zone":"library",
            "conditional_placement":{"enters_tapped":false,"kind":"hand_or_graveyard"}
        });
        let run = |event, zone, node: &Value| {
            let (record, mut program) = make_ctx(event, zone, Some("{2}{G}"));
            program.abilities[0].capability_dependencies.extend([
                "library.search.revealed_hand_or_graveyard", "library.search.fixed_counted",
                "library.search.optional_public_placement", "condition.player.opponent_greater_metric",
            ].into_iter().map(str::to_owned));
            let ctx = LoweringContext::new(&record, &program, 6)
                .for_ability(&program.abilities[0]).unwrap();
            lower_search_rule(&ctx, node.as_object().unwrap(), &[])
        };
        assert_eq!(run("resolve", "stack", &base).unwrap(), Operation::Library {
            instruction: LibraryInstruction::Selection {
                selection: LibrarySearchRule::RevealedCreatureToHandOrGraveyard.selection(),
            },
        });
        let mut bad = base.clone();
        bad["reveal"] = json!(false);
        assert!(run("resolve", "stack", &bad).is_err());
        let mut plains = base;
        plains["schema_version"] = json!(61);
        plains["selector"] = json!({"types":["land"],"subtypes_any":["plains"]});
        plains["conditional_placement"] = json!({
            "kind":"optional_public_state","enters_tapped":true,
            "condition":{"kind":"public_fact_at_least","fact":"opponent_has_greater_metric",
                "fact_parameter":"land_count","amount":1,"counter_name":null,
                "predicate":null,"quantity":null,"schema_version":4}
        });
        assert_eq!(run("activate", "battlefield", &plains).unwrap(), Operation::Library {
            instruction: LibraryInstruction::Selection {
                selection: LibrarySearchRule::PlainsTappedOrHandIfBehind.selection(),
            },
        });
        plains["conditional_placement"]["enters_tapped"] = json!(false);
        assert!(run("activate", "battlefield", &plains).is_err());
    }

    fn make_ctx(event: &str, zone: &str, mana_cost: Option<&str>) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("card-1:{event}:front:n1"),
            ability_id: format!("card-1:{event}:front:n1"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            coverage: vec!["generated_oracle_ir".to_string()],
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
                "Land"
            }
            .to_string(),
            mana_cost: mana_cost.map(str::to_string),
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

    fn lower(
        event: &str,
        zone: &str,
        mana_cost: Option<&str>,
        schema_version: u16,
        effect: Value,
        targets: &[TargetRequirement],
    ) -> LoweringResult<Operation> {
        let (record, program) = make_ctx(event, zone, mana_cost);
        let base = LoweringContext::new(&record, &program, schema_version);
        let ctx = base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivatives = Vec::new();
        lower_search_w9(&ctx, effect.as_object().unwrap(), targets, &mut derivatives)
    }

    #[test]
    fn paid_and_post_shuffle_searches_preserve_their_exact_operands() {
        let (record, mut program) = make_ctx("activate", "battlefield", None);
        let ability = &mut program.abilities[0];
        ability.capability_dependencies = [
            "library.search.fixed_counted", "library.search.paid_creature_mana_value_plus_one",
            "activation.selected_zone_change.fixed",
        ].into_iter().map(str::to_owned).collect();
        let ctx = LoweringContext::new(&record, &program, 6).for_ability(&program.abilities[0]).unwrap();
        let mut effect = json!({
            "op":"search", "zone":"library", "selector":{"types":["creature"],"share_paid_creature_type":true},
            "count":{"minimum":1,"maximum":1},"destination":"battlefield","reveal":false,
            "shuffle_after":true,"schema_version":25
        });
        let lower = |effect: &Value| lower_search_w9(&ctx, effect.as_object().unwrap(), &[], &mut Vec::new());
        assert!(matches!(lower(&effect).unwrap(), Operation::Library {
            instruction: LibraryInstruction::Selection { selection }
        } if selection == (LibrarySearchRule::PaidCreatureNextManaValue { shared_type:true }).selection()));
        effect["selector"]["share_paid_creature_type"] = json!(false);
        assert!(lower(&effect).is_err());
        effect["selector"]["share_paid_creature_type"] = json!(true);
        effect["shuffle_after"] = json!(false);
        assert!(lower(&effect).is_err());

        let ability = &mut program.abilities[0];
        ability.capability_dependencies = [
            "library.search.fixed_counted", "library.search.basic_land_after_shuffle_untap",
            "activation.source_zone_change.fixed",
        ].into_iter().map(str::to_owned).collect();
        ability.cost_schema = Some(json!({"sacrifice_source":true,"tap_source":true}));
        let ctx = LoweringContext::new(&record, &program, 6).for_ability(&program.abilities[0]).unwrap();
        let mut effect = json!({
            "op":"search", "zone":"library", "selector":{"types":["land"],"supertypes":["basic"]},
            "count":{"minimum":1,"maximum":1},"destination":"battlefield","reveal":false,
            "enters_tapped_override":true,"shuffle_after":true,"shuffle_before_placement":false,"schema_version":38
        });
        let lower = |effect: &Value| lower_search_w9(&ctx, effect.as_object().unwrap(), &[], &mut Vec::new());
        assert!(matches!(lower(&effect).unwrap(), Operation::Library {
            instruction: LibraryInstruction::Selection { selection }
        } if selection == LibrarySearchRule::BasicLandTappedThenUntapIfFour.selection()));
        effect["shuffle_before_placement"] = json!(true);
        assert!(lower(&effect).is_err());
    }

    #[test]
    fn class_level_trigger_keeps_private_search_and_rejects_mismatched_envelope() {
        let event = np_lower_layouts::layouts_extra::EVENT_CLASS_LEVEL_CHANGED_SELF;
        let search = json!({
            "op": "search", "zone": "library", "count": {"minimum": 1, "maximum": 1},
            "selector": {}, "destination": "hand", "reveal": false,
            "shuffle_after": true, "shuffle_before_placement": false, "schema_version": 2
        });
        let lower = |layout: &str, zone: &str, level: u32, lifecycle: bool, search: &Value| {
            let (mut record, mut program) = make_ctx(event, zone, None);
            record.layout = layout.to_owned();
            let ability = &mut program.abilities[0];
            ability.event_condition = Some(json!({"field": "level", "op": "eq", "value": level}));
            ability.effects = vec![
                search.clone(),
                json!({"op":"discard_random_cards","actor":"$controller","players":["$controller"],"count":1}),
            ];
            ability.capability_dependencies = vec!["library.search.fixed_counted".into()];
            if lifecycle {
                ability.capability_dependencies.push("permanent.class.fixed_lifecycle".into());
            }
            let ctx = LoweringContext::new(&record, &program, 6)
                .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            lower_search_w9(&ctx, search.as_object().unwrap(), &[], &mut vec![])
        };
        assert!(matches!(lower("class", "battlefield", 3, true, &search).unwrap(),
            Operation::Library { instruction: LibraryInstruction::Selection {
                selection: LibrarySelection::SearchLibrary {
                    max_count: 1, destination: LibrarySearchDestination::Hand,
                    reveal: false, ordered: false, ..
                }
            }}
        ));
        assert!(lower("normal", "battlefield", 3, true, &search).is_err());
        assert!(lower("class", "graveyard", 3, true, &search).is_err());
        assert!(lower("class", "battlefield", 1, true, &search).is_err());
        assert!(lower("class", "battlefield", 3, false, &search).is_err());
        let mut filtered_without_reveal = search.clone();
        filtered_without_reveal["selector"] = json!({"types":["creature"]});
        assert!(lower("class", "battlefield", 3, true, &filtered_without_reveal).is_err());
        let mut wrong_order = search;
        wrong_order["shuffle_after"] = json!(false);
        assert!(lower("class", "battlefield", 3, true, &wrong_order).is_err());
    }

    #[test]
    fn activated_search_x_requires_a_paid_tap_symbol_and_matching_filter() {
        let (record, mut program) = make_ctx("activate", "battlefield", None);
        program.abilities[0].capability_dependencies = vec![
            "activation.mana_cost.announced_x".into(), "library.search.fixed_counted".into(),
            "quantity_expression.declared_effect_amount".into(),
        ];
        let price = json!({
            "announced_x_symbols":1, "choices":[], "complex_symbols":[], "discard_source":false,
            "energy_payment":0, "exile_source":false, "life_payment":0, "loyalty_delta":null,
            "mana":{"B":0,"C":0,"G":0,"GENERIC":0,"R":0,"U":0,"W":0},
            "sacrifice_source":false,"source_counter_removal_cost":null, "tap_source":true,
            "text":"{X}, {T}", "uncompiled_costs":[], "untap_source":false
        });
        let node = json!({
            "op":"search", "count":{"minimum":1,"maximum":1}, "zone":"library",
            "destination":"hand", "reveal":true, "schema_version":2, "shuffle_after":true,
            "shuffle_before_placement":false, "selector":{"types":["creature"],
                "mana_value":{"maximum":{"kind":"cast_x_effect_amount","coefficient":1,"schema_version":1}}}
        });
        for tap in [true, false] {
            let mut cost = price.clone();
            cost["tap_source"] = json!(tap);
            program.abilities[0].cost_schema = Some(cost);
            let ctx = LoweringContext::new(&record, &program, 6)
                .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            let actual = lower_search_w9(&ctx, node.as_object().unwrap(), &[], &mut vec![]);
            if tap {
                assert!(matches!(actual.unwrap(), Operation::Library {
                    instruction: LibraryInstruction::Selection {
                        selection: LibrarySelection::SearchLibrary { filter, reveal: true, .. }
                    }
                } if filter.mana_value_at_most_announced_x));
            } else {
                assert!(actual.is_err());
            }
        }
    }

    #[test]
    fn preserves_existing_basic_and_single_subtype_fast_paths() {
        let ramp = json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": { "supertypes": ["basic"], "types": ["land"] },
            "destination": "battlefield",
            "enters_tapped_override": true,
            "shuffle_after": true,
        });
        assert_eq!(
            lower("resolve", "stack", Some("{1}{G}"), 4, ramp, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::SearchBasicLand {
                    destination: BasicLandDestination::BattlefieldTapped,
                },
            }
        );

        let forest = json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": { "types": ["land"], "subtypes_any": ["forest"] },
            "destination": "battlefield",
            "shuffle_after": true,
        });
        assert_eq!(
            lower("activate", "battlefield", None, 5, forest, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLand {
                        search: LandSearch {
                            selector: LandSelector::Forest,
                            placement: LandPlacement::Battlefield,
                        },
                    },
                },
            }
        );

        let split = json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 0, "maximum": 2 },
            "selector": { "supertypes": ["basic"], "types": ["land"] },
            "destination": "hand",
            "reveal": true,
            "shuffle_after": true,
            "shuffle_before_placement": false,
            "schema_version": 5,
            "allocation": {
                "first_count": 1,
                "first_destination": "battlefield",
                "first_tapped": true,
                "remainder_destination": "hand",
            },
        });
        assert_eq!(
            lower("resolve", "stack", Some("{2}{G}"), 5, split, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLand {
                        search: LandSearch {
                            selector: LandSelector::Basic,
                            placement: LandPlacement::FirstTappedSecondToHand,
                        },
                    },
                },
            }
        );
    }

    #[test]
    fn lowers_fetchlands_farseek_and_safewright_quest_in_v6() {
        let misty = json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": { "types": ["land"], "subtypes_any": ["forest", "island"] },
            "destination": "battlefield",
            "shuffle_after": true,
        });
        assert_eq!(
            lower("activate", "battlefield", None, 6, misty.clone(), &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter: LibraryCardFilter {
                            types_all: vec![CardType::Land],
                            subtypes_any: vec!["forest".into(), "island".into()],
                            ..Default::default()
                        },
                        max_count: 1,
                        destination: LibrarySearchDestination::Battlefield,
                        reveal: false,
                        max_count_expr: None,
                        ordered: false,
                        exile_free_cast_this_turn: false,
                    },
                },
            }
        );
        // V5 must still fail closed.
        assert!(lower("activate", "battlefield", None, 5, misty, &[]).is_err());

        let farseek = json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": { "types": ["land"], "subtypes_any": ["island", "mountain", "plains", "swamp"] },
            "destination": "battlefield",
            "enters_tapped_override": true,
            "shuffle_after": true,
        });
        assert!(matches!(
            lower("resolve", "stack", Some("{1}{G}"), 6, farseek, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        destination: LibrarySearchDestination::BattlefieldTapped,
                        reveal: false,
                        max_count: 1,
                        ..
                    },
                },
            }
        ));

        let safewright = json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": { "types": ["land"], "subtypes_any": ["forest", "plains"] },
            "destination": "hand",
            "reveal": true,
            "shuffle_after": true,
        });
        assert!(matches!(
            lower("resolve", "stack", Some("{G/W}"), 6, safewright, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        destination: LibrarySearchDestination::Hand,
                        reveal: true,
                        max_count: 1,
                        ..
                    },
                },
            }
        ));
    }

    #[test]
    fn lowers_basic_or_subtype_untapped_basic_and_snow_land_searches() {
        let panorama = json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": {
                "types": ["land"],
                "supertypes": ["basic"],
                "subtypes_any": ["forest", "island", "plains"],
            },
            "destination": "battlefield",
            "enters_tapped_override": true,
            "shuffle_after": true,
        });
        assert_eq!(
            lower("activate", "battlefield", None, 6, panorama, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter: LibraryCardFilter {
                            types_all: vec![CardType::Land],
                            supertypes_all: vec!["basic".into()],
                            subtypes_any: vec!["forest".into(), "island".into(), "plains".into()],
                            ..Default::default()
                        },
                        max_count: 1,
                        destination: LibrarySearchDestination::BattlefieldTapped,
                        reveal: false,
                        max_count_expr: None,
                        ordered: false,
                        exile_free_cast_this_turn: false,
                    },
                },
            }
        );

        let prismatic_vista = json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": { "types": ["land"], "supertypes": ["basic"] },
            "destination": "battlefield",
            "shuffle_after": true,
        });
        assert!(matches!(
            lower("activate", "battlefield", None, 6, prismatic_vista, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        destination: LibrarySearchDestination::Battlefield,
                        max_count: 1,
                        ..
                    },
                },
            }
        ));

        let into_the_north = json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": { "types": ["land"], "supertypes": ["snow"] },
            "destination": "battlefield",
            "enters_tapped_override": true,
            "shuffle_after": true,
        });
        assert_eq!(
            lower("resolve", "stack", Some("{1}{G}"), 6, into_the_north, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter: LibraryCardFilter {
                            types_all: vec![CardType::Land],
                            supertypes_all: vec!["snow".into()],
                            ..Default::default()
                        },
                        max_count: 1,
                        destination: LibrarySearchDestination::BattlefieldTapped,
                        reveal: false,
                        max_count_expr: None,
                        ordered: false,
                        exile_free_cast_this_turn: false,
                    },
                },
            }
        );
    }

    #[test]
    fn lowers_multi_land_and_general_search_library_shapes() {
        let blighted = json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 0, "maximum": 2 },
            "selector": { "types": ["land"], "supertypes": ["basic"] },
            "destination": "battlefield",
            "enters_tapped_override": true,
            "shuffle_after": true,
        });
        assert!(matches!(
            lower("activate", "battlefield", None, 6, blighted, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        max_count: 2,
                        destination: LibrarySearchDestination::BattlefieldTapped,
                        ..
                    },
                },
            }
        ));

        let squadron_hawk = json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 0, "maximum": 3 },
            "selector": { "names": ["Squadron Hawk"] },
            "destination": "hand",
            "reveal": true,
            "shuffle_after": true,
            "shuffle_before_placement": false,
            "schema_version": 2,
        });
        assert!(matches!(
            lower(
                "permanent.enter.self",
                "battlefield",
                None,
                6,
                squadron_hawk,
                &[]
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        max_count: 3,
                        destination: LibrarySearchDestination::Hand,
                        reveal: true,
                        ..
                    },
                },
            }
        ));

        let summoners_pact = json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": { "colors_any": ["G"], "types": ["creature"] },
            "destination": "hand",
            "reveal": true,
            "shuffle_after": true,
        });
        assert_eq!(
            lower("resolve", "stack", Some("{0}"), 6, summoners_pact, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter: LibraryCardFilter {
                            types_all: vec![CardType::Creature],
                            colors_any: vec![ManaColor::Green],
                            ..Default::default()
                        },
                        max_count: 1,
                        destination: LibrarySearchDestination::Hand,
                        reveal: true,
                        max_count_expr: None,
                        ordered: false,
                        exile_free_cast_this_turn: false,
                    },
                },
            }
        );

        let eye_of_ugin = json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": { "colorless": true, "types": ["creature"] },
            "destination": "hand",
            "reveal": true,
            "shuffle_after": true,
            "shuffle_before_placement": false,
            "schema_version": 2,
        });
        assert!(matches!(
            lower("activate", "battlefield", None, 6, eye_of_ugin, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        destination: LibrarySearchDestination::Hand,
                        reveal: true,
                        ..
                    },
                },
            }
        ));

        let treasure_mage = json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": { "mana_value": { "minimum": 6 }, "types": ["artifact"] },
            "destination": "hand",
            "reveal": true,
            "shuffle_after": true,
            "shuffle_before_placement": false,
            "schema_version": 2,
        });
        assert_eq!(
            lower(
                "permanent.enter.self",
                "battlefield",
                None,
                6,
                treasure_mage,
                &[]
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter: LibraryCardFilter {
                            types_all: vec![CardType::Artifact],
                            mana_value: Some(ManaValueFilter::AtLeast(6)),
                            ..Default::default()
                        },
                        max_count: 1,
                        destination: LibrarySearchDestination::Hand,
                        reveal: true,
                        max_count_expr: None,
                        ordered: false,
                        exile_free_cast_this_turn: false,
                    },
                },
            }
        );

        let sazh = json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": {
                "alternatives": [
                    { "subtypes_any": ["bird"] },
                    { "supertypes": ["basic"], "types": ["land"] },
                ],
            },
            "destination": "hand",
            "reveal": true,
            "shuffle_after": true,
            "shuffle_before_placement": false,
            "schema_version": 3,
        });
        assert_eq!(
            lower("permanent.enter.self", "battlefield", None, 6, sazh, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter: LibraryCardFilter {
                            any_of: vec![
                                LibraryCardFilter {
                                    subtypes_any: vec!["bird".into()],
                                    ..Default::default()
                                },
                                LibraryCardFilter {
                                    types_all: vec![CardType::Land],
                                    supertypes_all: vec!["basic".into()],
                                    ..Default::default()
                                },
                            ],
                            ..Default::default()
                        },
                        max_count: 1,
                        destination: LibrarySearchDestination::Hand,
                        reveal: true,
                        max_count_expr: None,
                        ordered: false,
                        exile_free_cast_this_turn: false,
                    },
                },
            }
        );

        let buried_alive = json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 0, "maximum": 3 },
            "selector": { "types": ["creature"] },
            "destination": "graveyard",
            "reveal": false,
            "shuffle_after": true,
            "shuffle_before_placement": false,
            "schema_version": 2,
        });
        assert!(matches!(
            lower("resolve", "stack", Some("{2}{B}"), 6, buried_alive, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        max_count: 3,
                        destination: LibrarySearchDestination::Graveyard,
                        reveal: false,
                        ..
                    },
                },
            }
        ));
    }

    #[test]
    fn announced_x_filter_requires_spell_with_x_cost() {
        let natures_rhythm = json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": {
                "types": ["creature"],
                "mana_value": {
                    "maximum": {
                        "kind": "cast_x_effect_amount",
                        "coefficient": 1,
                        "schema_version": 1,
                    }
                }
            },
            "destination": "battlefield",
            "reveal": false,
            "shuffle_after": true,
            "shuffle_before_placement": false,
            "schema_version": 2,
        });
        assert!(matches!(
            lower("resolve", "stack", Some("{X}{G}{G}"), 6, natures_rhythm.clone(), &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary { filter, .. },
                },
            } if filter.mana_value_at_most_announced_x && filter_uses_announced_x(&filter)
        ));
        assert!(
            lower(
                "resolve",
                "stack",
                Some("{1}{G}{G}"),
                6,
                natures_rhythm.clone(),
                &[]
            )
            .is_err()
        );
        assert!(
            lower(
                "activate",
                "battlefield",
                Some("{X}{G}"),
                6,
                natures_rhythm,
                &[]
            )
            .is_err()
        );
    }

    #[test]
    fn fails_closed_on_all_unsupported_search_shapes() {
        // shared_land_type (Myriad Landscape).
        let myriad = json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 0, "maximum": 2 },
            "selector": { "types": ["land"], "supertypes": ["basic"] },
            "destination": "battlefield",
            "enters_tapped_override": true,
            "reveal": false,
            "shared_land_type": true,
            "shuffle_after": true,
            "shuffle_before_placement": false,
            "schema_version": 2,
        });
        assert!(lower("activate", "battlefield", None, 6, myriad, &[]).is_err());

        // Split allocation with first_count == 2 (Viewpoint Synchronization).
        let viewpoint = json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 0, "maximum": 3 },
            "selector": { "types": ["land"], "supertypes": ["basic"] },
            "destination": "hand",
            "reveal": true,
            "shuffle_after": true,
            "shuffle_before_placement": false,
            "schema_version": 5,
            "allocation": {
                "first_count": 2,
                "first_destination": "battlefield",
                "first_tapped": true,
                "remainder_destination": "hand",
            },
        });
        assert!(matches!(
            lower("resolve", "stack", Some("{4}{G}"), 6, viewpoint, &[]).unwrap(),
            Operation::Library { instruction: LibraryInstruction::Selection {
                selection: LibrarySelection::SearchLibrary {
                    destination: LibrarySearchDestination::FirstTwoTappedRestHand,
                    max_count: 3, ordered: true, reveal: true, ..
                },
            }}
        ));

        // conditional_placement (Archdruid's Charm).
        let charm = json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": { "types_any": ["creature", "land"] },
            "destination": "hand",
            "reveal": true,
            "conditional_placement": { "card_type": "land", "enters_tapped": true, "kind": "card_type" },
            "shuffle_after": true,
            "shuffle_before_placement": false,
            "schema_version": 4,
        });
        assert!(lower("resolve", "stack", Some("{G}{G}{G}"), 6, charm.clone(), &[]).is_ok());
        let mut bad = charm;
        bad["conditional_placement"]["enters_tapped"] = json!(false);
        assert!(lower("resolve", "stack", Some("{G}{G}{G}"), 6, bad, &[]).is_err());

        // Hand search without explicit reveal: true (Harrow anomaly).
        let hand_no_reveal = json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 0, "maximum": 2 },
            "selector": { "types": ["land"], "supertypes": ["basic"] },
            "destination": "hand",
            "reveal": false,
            "shuffle_after": true,
            "shuffle_before_placement": false,
            "schema_version": 5,
        });
        assert!(lower("resolve", "stack", Some("{2}{G}"), 6, hand_no_reveal, &[]).is_err());

        // library_top requires shuffle_before_placement: true (reject false).
        let top_tutor = json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": { "types": ["creature"] },
            "destination": "library_top",
            "reveal": true,
            "shuffle_after": false,
            "shuffle_before_placement": false,
            "schema_version": 2,
        });
        assert!(lower("resolve", "stack", Some("{G}"), 6, top_tutor, &[]).is_err());

        // library_top with shuffle_after: true must fail closed.
        let top_bad_shuffle = json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": { "types": ["creature"] },
            "destination": "library_top",
            "reveal": true,
            "shuffle_after": true,
            "shuffle_before_placement": true,
            "schema_version": 2,
        });
        assert!(lower("resolve", "stack", Some("{G}"), 6, top_bad_shuffle, &[]).is_err());

        // Non-empty targets (#52 Exploding Borders / Lore Weaver).
        let targeted = json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": { "types": ["land"], "supertypes": ["basic"] },
            "destination": "battlefield",
            "enters_tapped_override": true,
            "shuffle_after": true,
        });
        assert!(
            lower(
                "resolve",
                "stack",
                Some("{2}{R}{G}"),
                6,
                targeted,
                &[TargetRequirement::Player],
            )
            .is_err()
        );

        // Dynamic max_count ("all_eligible").
        let all_eligible = json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 0, "maximum": "all_eligible" },
            "selector": { "names": ["Andromedan Automatons"] },
            "destination": "hand",
            "reveal": true,
            "shuffle_after": true,
            "schema_version": 2,
        });
        assert!(
            lower(
                "permanent.enter.self",
                "battlefield",
                None,
                6,
                all_eligible,
                &[]
            )
            .is_err()
        );

        // Colorless symbol inside colors_any rejected (must use colorless: true).
        let bad_color = json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": { "colors_any": ["C"], "types": ["creature"] },
            "destination": "hand",
            "reveal": true,
            "shuffle_after": true,
        });
        assert!(lower("resolve", "stack", Some("{1}"), 6, bad_color, &[]).is_err());
    }

    #[test]
    fn lowers_library_top_library_third_and_excluded_filters() {
        let enlightened = json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": { "types_any": ["artifact", "enchantment"] },
            "destination": "library_top",
            "reveal": true,
            "shuffle_after": false,
            "shuffle_before_placement": true,
            "schema_version": 2,
        });
        assert_eq!(
            lower("resolve", "stack", Some("{W}"), 6, enlightened, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter: LibraryCardFilter {
                            types_any: vec![CardType::Artifact, CardType::Enchantment],
                            ..Default::default()
                        },
                        max_count: 1,
                        destination: LibrarySearchDestination::LibraryTop,
                        reveal: true,
                        max_count_expr: None,
                        ordered: false,
                        exile_free_cast_this_turn: false,
                    },
                },
            }
        );

        let third_filtered = json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": { "types": ["instant"] },
            "destination": "library_third",
            "reveal": false,
            "shuffle_after": false,
            "shuffle_before_placement": true,
            "schema_version": 2,
        });
        assert_eq!(
            lower("resolve", "stack", Some("{2}{U}"), 6, third_filtered, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter: LibraryCardFilter {
                            types_all: vec![CardType::Instant],
                            ..Default::default()
                        },
                        max_count: 1,
                        destination: LibrarySearchDestination::LibraryThird,
                        reveal: false,
                        max_count_expr: None,
                        ordered: false,
                        exile_free_cast_this_turn: false,
                    },
                },
            }
        );

        let excluded = json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": {
                "excluded_types": ["land"],
                "excluded_supertypes": ["legendary"],
            },
            "destination": "graveyard",
            "reveal": false,
            "shuffle_after": true,
        });
        assert_eq!(
            lower("resolve", "stack", Some("{1}{B}"), 6, excluded, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter: LibraryCardFilter {
                            excluded_types: vec![CardType::Land],
                            excluded_supertypes: vec!["legendary".into()],
                            ..Default::default()
                        },
                        max_count: 1,
                        destination: LibrarySearchDestination::Graveyard,
                        reveal: false,
                        max_count_expr: None,
                        ordered: false,
                        exile_free_cast_this_turn: false,
                    },
                },
            }
        );

        let bad_excluded_st = json!({
            "excluded_supertypes": ["mythic"],
        });
        assert!(lower_library_card_filter(bad_excluded_st.as_object().unwrap()).is_err());
    }

    #[test]
    fn lowers_w9_fallback_13_tutors_and_sv13_nissa_revane() {
        // Enlightened Tutor / Mystical Tutor / Sylvan Tutor / Worldly Tutor (library_top)
        let enlightened = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": { "types_any": ["artifact", "enchantment"] },
            "destination": "library_top", "reveal": true,
            "shuffle_after": false, "shuffle_before_placement": true, "schema_version": 2,
        });
        assert!(matches!(
            lower("resolve", "stack", Some("{W}"), 6, enlightened, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        destination: LibrarySearchDestination::LibraryTop,
                        reveal: true,
                        max_count: 1,
                        ..
                    }
                }
            }
        ));

        // Imperial Seal (unrestricted library_top via w9_search_library_emit fallback)
        let imperial_seal = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": {}, "destination": "library_top", "reveal": false,
            "shuffle_after": false, "shuffle_before_placement": true, "schema_version": 2,
        });
        assert!(matches!(
            lower("resolve", "stack", Some("{B}"), 6, imperial_seal, &[]).unwrap(),
            Operation::Library { instruction: LibraryInstruction::Selection {
                selection: LibrarySelection::SearchLibrary {
                    filter, destination: LibrarySearchDestination::LibraryTop, reveal: false, max_count: 1,
                    ..
                }
            }} if filter.is_empty()
        ));

        // Diabolic Intent (unrestricted hand, reveal: false via fallback)
        let diabolic_intent = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": {}, "destination": "hand", "reveal": false,
            "shuffle_after": true, "shuffle_before_placement": false, "schema_version": 2,
        });
        assert!(matches!(
            lower("resolve", "stack", Some("{1}{B}"), 6, diabolic_intent, &[]).unwrap(),
            Operation::Library { instruction: LibraryInstruction::Selection {
                selection: LibrarySelection::SearchLibrary {
                    filter, destination: LibrarySearchDestination::Hand, reveal: false, max_count: 1,
                    ..
                }
            }} if filter.is_empty()
        ));

        // Entomb (unrestricted graveyard via fallback)
        let entomb = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": {}, "destination": "graveyard", "reveal": false,
            "shuffle_after": true, "shuffle_before_placement": false, "schema_version": 2,
        });
        assert!(matches!(
            lower("resolve", "stack", Some("{B}"), 6, entomb, &[]).unwrap(),
            Operation::Library { instruction: LibraryInstruction::Selection {
                selection: LibrarySelection::SearchLibrary {
                    filter, destination: LibrarySearchDestination::Graveyard, reveal: false, max_count: 1,
                    ..
                }
            }} if filter.is_empty()
        ));

        // Oriq Loremage (schema_version 95, optional: false, searching_player: "$controller")
        let oriq = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": {}, "destination": "graveyard", "optional": false, "reveal": false,
            "schema_version": 95, "searching_player": "$controller", "shuffle_after": true,
        });
        assert!(matches!(
            lower("activate", "battlefield", None, 6, oriq, &[]).unwrap(),
            Operation::Library { instruction: LibraryInstruction::Selection {
                selection: LibrarySelection::SearchLibrary {
                    filter, destination: LibrarySearchDestination::Graveyard, reveal: false, max_count: 1,
                    ..
                }
            }} if filter.is_empty()
        ));

        // Unmarked Grave / Woodland Bellower / Sphinx Summoner / Transit Mage / Shrine Steward
        // (schema_version 7 qualified_library_query via fallback)
        let unmarked = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "destination": "graveyard", "reveal": false, "schema_version": 7,
            "selector": { "predicate": "qualified_library_query" }, "shuffle_after": true,
            "qualification": {
                "mana_value_max": null, "mana_values_any": [], "schema_version": 1,
                "query": { "excluded_supertypes": ["legendary"], "zones": ["library"] }
            }
        });
        assert_eq!(
            lower("resolve", "stack", Some("{1}{B}"), 6, unmarked, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter: LibraryCardFilter {
                            excluded_supertypes: vec!["legendary".into()],
                            ..Default::default()
                        },
                        max_count: 1,
                        destination: LibrarySearchDestination::Graveyard,
                        reveal: false,
                        max_count_expr: None,
                        ordered: false,
                        exile_free_cast_this_turn: false,
                    }
                }
            }
        );

        let transit_mage = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "destination": "hand", "reveal": true, "schema_version": 7,
            "selector": { "predicate": "qualified_library_query" }, "shuffle_after": true,
            "qualification": {
                "mana_value_max": null, "mana_values_any": [4, 5], "schema_version": 1,
                "query": { "types_all": ["artifact"], "zones": ["library"] }
            }
        });
        assert!(matches!(
            lower("permanent.enter.self", "battlefield", None, 6, transit_mage, &[]).unwrap(),
            Operation::Library { instruction: LibraryInstruction::Selection {
                selection: LibrarySelection::SearchLibrary {
                    filter, max_count: 1, destination: LibrarySearchDestination::Hand, reveal: true,
                    ..
                }
            }} if filter.types_all == vec![CardType::Artifact] && filter.any_of.len() == 2
        ));

        // schema_version 13: Nissa Revane (+1), Bogbrew Witch, Whisper Squad
        let nissa = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 0, "maximum": 1 },
            "destination": "battlefield", "schema_version": 13,
            "selector": { "names": ["Nissa's Chosen"] }, "shuffle_after": true,
        });
        assert_eq!(
            lower("activate", "battlefield", None, 6, nissa, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter: LibraryCardFilter {
                            names: vec!["Nissa's Chosen".into()],
                            ..Default::default()
                        },
                        max_count: 1,
                        destination: LibrarySearchDestination::Battlefield,
                        reveal: false,
                        max_count_expr: None,
                        ordered: false,
                        exile_free_cast_this_turn: false,
                    }
                }
            }
        );

        let bogbrew = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 0, "maximum": 1 },
            "destination": "battlefield", "enters_tapped_override": true, "schema_version": 13,
            "selector": { "names": ["Festering Newt", "Bubbling Cauldron"] }, "shuffle_after": true,
        });
        assert_eq!(
            lower("activate", "battlefield", None, 6, bogbrew, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter: LibraryCardFilter {
                            names: vec!["Festering Newt".into(), "Bubbling Cauldron".into()],
                            ..Default::default()
                        },
                        max_count: 1,
                        destination: LibrarySearchDestination::BattlefieldTapped,
                        reveal: false,
                        max_count_expr: None,
                        ordered: false,
                        exile_free_cast_this_turn: false,
                    }
                }
            }
        );
    }

    #[test]
    fn lowers_degenerate_allocation_harrow_and_dreamscape_artist() {
        let harrow = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 0, "maximum": 2 },
            "selector": { "supertypes": ["basic"], "types": ["land"] },
            "destination": "hand", "reveal": false, "schema_version": 5,
            "shuffle_after": true, "shuffle_before_placement": false,
            "allocation": {
                "first_count": 2, "first_destination": "battlefield",
                "first_tapped": false, "remainder_destination": "hand"
            }
        });
        assert_eq!(
            lower("resolve", "stack", Some("{2}{G}"), 6, harrow, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter: LibraryCardFilter {
                            types_all: vec![CardType::Land],
                            supertypes_all: vec!["basic".into()],
                            ..Default::default()
                        },
                        max_count: 2,
                        destination: LibrarySearchDestination::Battlefield,
                        reveal: false,
                        max_count_expr: None,
                        ordered: false,
                        exile_free_cast_this_turn: false,
                    }
                }
            }
        );

        let dreamscape = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 0, "maximum": 2 },
            "selector": { "supertypes": ["basic"], "types": ["land"] },
            "destination": "hand", "reveal": false, "schema_version": 5,
            "shuffle_after": true, "shuffle_before_placement": false,
            "allocation": {
                "first_count": 2, "first_destination": "battlefield",
                "first_tapped": false, "remainder_destination": "hand"
            }
        });
        assert_eq!(
            lower("activate", "battlefield", None, 6, dreamscape, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter: LibraryCardFilter {
                            types_all: vec![CardType::Land],
                            supertypes_all: vec!["basic".into()],
                            ..Default::default()
                        },
                        max_count: 2,
                        destination: LibrarySearchDestination::Battlefield,
                        reveal: false,
                        max_count_expr: None,
                        ordered: false,
                        exile_free_cast_this_turn: false,
                    }
                }
            }
        );
    }

    #[test]
    fn fixed_count_basic_land_allocation_stays_entirely_on_the_battlefield() {
        let node = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 2, "maximum": 2 },
            "selector": { "supertypes": ["basic"], "types": ["land"] },
            "destination": "hand", "reveal": false, "schema_version": 5,
            "shuffle_after": true, "shuffle_before_placement": false,
            "allocation": {
                "first_count": 2, "first_destination": "battlefield",
                "first_tapped": false, "remainder_destination": "hand"
            }
        });
        let lower_search = |node| lower("resolve", "stack", Some("{2}{G}"), 6, node, &[]);
        assert!(matches!(lower_search(node.clone()).unwrap(), Operation::Library {
            instruction: LibraryInstruction::Selection {
                selection: LibrarySelection::SearchLibrary {
                    max_count: 2, destination: LibrarySearchDestination::Battlefield,
                    reveal: false, ordered: false, ..
                },
            },
        }));
        for (pointer, value) in [
            ("/allocation/first_count", json!(1)),
            ("/selector", json!({})),
            ("/count/minimum", json!(3)),
            ("/shuffle_before_placement", json!(true)),
        ] {
            let mut malformed = node.clone();
            *malformed.pointer_mut(pointer).unwrap() = value;
            assert!(lower_search(malformed).is_err(), "{pointer}");
        }
    }

    #[test]
    fn lowers_all_11_fetchlands_on_activate_battlefield() {
        let subtype_fetches = [
            ("Arid Mesa", vec!["mountain", "plains"]),
            ("Bloodstained Mire", vec!["mountain", "swamp"]),
            ("Flooded Strand", vec!["island", "plains"]),
            ("Marsh Flats", vec!["plains", "swamp"]),
            ("Misty Rainforest", vec!["forest", "island"]),
            ("Polluted Delta", vec!["island", "swamp"]),
            ("Scalding Tarn", vec!["island", "mountain"]),
            ("Verdant Catacombs", vec!["forest", "swamp"]),
            ("Windswept Heath", vec!["forest", "plains"]),
            ("Wooded Foothills", vec!["forest", "mountain"]),
        ];
        for (name, subtypes) in subtype_fetches {
            let op = json!({
                "op": "search", "zone": "library",
                "count": { "minimum": 1, "maximum": 1 },
                "selector": { "types": ["land"], "subtypes_any": subtypes },
                "destination": "battlefield", "shuffle_after": true,
            });
            let lowered = lower("activate", "battlefield", None, 6, op, &[]).expect(name);
            assert_eq!(
                lowered,
                Operation::Library {
                    instruction: LibraryInstruction::Selection {
                        selection: LibrarySelection::SearchLibrary {
                            filter: LibraryCardFilter {
                                types_all: vec![CardType::Land],
                                subtypes_any: subtypes.into_iter().map(str::to_string).collect(),
                                ..Default::default()
                            },
                            max_count: 1,
                            destination: LibrarySearchDestination::Battlefield,
                            reveal: false,
                            max_count_expr: None,
                            ordered: false,
                            exile_free_cast_this_turn: false,
                        }
                    }
                },
                "{name}"
            );
        }
        // 11th: Prismatic Vista
        let vista = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": { "types": ["land"], "supertypes": ["basic"] },
            "destination": "battlefield", "shuffle_after": true,
        });
        assert_eq!(
            lower("activate", "battlefield", None, 6, vista, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter: LibraryCardFilter {
                            types_all: vec![CardType::Land],
                            supertypes_all: vec!["basic".into()],
                            ..Default::default()
                        },
                        max_count: 1,
                        destination: LibrarySearchDestination::Battlefield,
                        reveal: false,
                        max_count_expr: None,
                        ordered: false,
                        exile_free_cast_this_turn: false,
                    }
                }
            }
        );
    }

    #[test]
    fn rejects_implicit_schema_version_fallbacks() {
        // sv=25: Birthing Pod / Prime Speaker Vannifar / Oswald Fiddlebender / Repurposing Bay
        // (implicit MV == sacrificed permanent's MV + 1 is NOT in `selector`).
        let pod = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "destination": "battlefield", "reveal": false, "schema_version": 25,
            "selector": { "types": ["creature"] }, "shuffle_after": true,
        });
        assert!(lower("activate", "battlefield", None, 6, pod, &[]).is_err());

        // sv=26: Eldritch Evolution / Neoform (implicit MV bound from sacrificed creature).
        let evolution = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "destination": "battlefield", "reveal": false, "schema_version": 26,
            "selector": { "types": ["creature"] }, "shuffle_after": true,
        });
        assert!(lower("resolve", "stack", Some("{1}{G}{G}"), 6, evolution, &[]).is_err());

        // sv=38: Fabled Passage (implicit untap if you control 4+ lands).
        let fabled_passage = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "destination": "battlefield", "enters_tapped_override": true,
            "reveal": false, "schema_version": 38, "shuffle_after": true,
            "shuffle_before_placement": false,
            "selector": { "supertypes": ["basic"], "types": ["land"] },
        });
        assert!(lower("activate", "battlefield", None, 6, fabled_passage, &[]).is_err());
    }

    #[test]
    fn lowers_v6_search_library_on_widened_triggered_and_graveyard_events() {
        let basic_tapped = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": { "types": ["land"], "supertypes": ["basic"] },
            "destination": "battlefield", "enters_tapped_override": true,
            "shuffle_after": true,
        });
        for (ev, zn) in [
            ("creature.dies.self", "battlefield"),
            ("permanent.enter", "battlefield"),
            ("step.begin", "battlefield"),
            ("damage.dealt.self", "battlefield"),
            ("saga.chapter.1", "battlefield"),
            ("activate", "graveyard"),
        ] {
            assert_eq!(
                lower(ev, zn, None, 6, basic_tapped.clone(), &[]).unwrap(),
                Operation::Library {
                    instruction: LibraryInstruction::Selection {
                        selection: LibrarySelection::SearchLibrary {
                            filter: LibraryCardFilter {
                                types_all: vec![CardType::Land],
                                supertypes_all: vec!["basic".into()],
                                ..Default::default()
                            },
                            max_count: 1,
                            destination: LibrarySearchDestination::BattlefieldTapped,
                            reveal: false,
                            max_count_expr: None,
                            ordered: false,
                            exile_free_cast_this_turn: false,
                        }
                    }
                },
                "({ev}, {zn})"
            );
        }

        // Adjacent reject: V5 must still reject widened events.
        assert!(
            lower(
                "creature.dies.self",
                "battlefield",
                None,
                5,
                basic_tapped.clone(),
                &[]
            )
            .is_err()
        );
        // Adjacent reject: unknown event/zone still fails closed.
        assert!(lower("cast", "exile", None, 6, basic_tapped, &[]).is_err());

        // Adjacent reject: filtered hand search without reveal: true fails closed on widened event.
        let hand_no_reveal = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": { "types": ["land"], "supertypes": ["basic"] },
            "destination": "hand", "reveal": false, "shuffle_after": true,
        });
        assert!(
            lower(
                "permanent.enter",
                "battlefield",
                None,
                6,
                hand_no_reveal,
                &[]
            )
            .is_err()
        );

        // Adjacent reject: announced-{X} filter still requires resolving {X} spell.
        let x_search = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": {
                "types": ["creature"],
                "mana_value": {
                    "maximum": { "kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1 }
                }
            },
            "destination": "battlefield", "shuffle_after": true,
        });
        assert!(
            lower(
                "creature.dies.self",
                "battlefield",
                Some("{X}{G}"),
                6,
                x_search,
                &[]
            )
            .is_err()
        );
    }

    #[test]
    fn lowers_subtypes_all_and_rejects_duplicate_subtypes_keys() {
        let with_all = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": { "types": ["land"], "subtypes_all": ["forest", "island"] },
            "destination": "battlefield", "shuffle_after": true,
        });
        assert_eq!(
            lower("resolve", "stack", Some("{1}{G}"), 6, with_all, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter: LibraryCardFilter {
                            types_all: vec![CardType::Land],
                            subtypes_all: vec!["forest".into(), "island".into()],
                            ..Default::default()
                        },
                        max_count: 1,
                        destination: LibrarySearchDestination::Battlefield,
                        reveal: false,
                        max_count_expr: None,
                        ordered: false,
                        exile_free_cast_this_turn: false,
                    }
                }
            }
        );

        let dup = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": {
                "types": ["land"],
                "subtypes": ["forest"],
                "subtypes_all": ["island"],
            },
            "destination": "battlefield", "shuffle_after": true,
        });
        assert!(lower("resolve", "stack", Some("{1}{G}"), 6, dup, &[]).is_err());
    }

    #[test]
    fn lowers_admitted_all_eligible_searches_and_rejects_unsound_variants() {
        // sv=11: Andromedan Automatons (hand, reveal: true)
        let automatons = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 0, "maximum": "all_eligible" },
            "selector": { "names": ["Andromedan Automatons"] },
            "destination": "hand", "reveal": true, "shuffle_after": true,
            "schema_version": 11,
        });
        assert_eq!(
            lower("permanent.enter.self", "battlefield", None, 6, automatons, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter: LibraryCardFilter {
                            names: vec!["Andromedan Automatons".into()],
                            ..Default::default()
                        },
                        max_count: u16::MAX,
                        max_count_expr: None,
                        ordered: false,
                        exile_free_cast_this_turn: false,
                        destination: LibrarySearchDestination::Hand,
                        reveal: true,
                    }
                }
            }
        );

        // sv=14: Nissa Revane (battlefield)
        let nissa_ult = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 0, "maximum": "all_eligible" },
            "selector": { "subtypes_any": ["elf"], "types_any": ["creature"] },
            "destination": "battlefield", "reveal": false, "shuffle_after": true,
            "schema_version": 14,
        });
        assert_eq!(
            lower("activate", "battlefield", None, 6, nissa_ult, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter: LibraryCardFilter {
                            types_any: vec![CardType::Creature],
                            subtypes_any: vec!["elf".into()],
                            ..Default::default()
                        },
                        max_count: u16::MAX,
                        max_count_expr: None,
                        ordered: false,
                        exile_free_cast_this_turn: false,
                        destination: LibrarySearchDestination::Battlefield,
                        reveal: false,
                    }
                }
            }
        );

        // sv=37: Iname, Death Aspect (graveyard)
        let iname = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 0, "maximum": "all_eligible" },
            "selector": { "subtypes_any": ["spirit"], "types_any": ["creature", "kindred"] },
            "destination": "graveyard", "reveal": false, "shuffle_after": true,
            "schema_version": 37,
        });
        assert_eq!(
            lower("permanent.enter.self", "battlefield", None, 6, iname, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter: LibraryCardFilter {
                            types_any: vec![CardType::Creature, CardType::Kindred],
                            subtypes_any: vec!["spirit".into()],
                            ..Default::default()
                        },
                        max_count: u16::MAX,
                        max_count_expr: None,
                        ordered: false,
                        exile_free_cast_this_turn: false,
                        destination: LibrarySearchDestination::Graveyard,
                        reveal: false,
                    }
                }
            }
        );

        // sv=60: The World Tree (battlefield)
        let world_tree = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 0, "maximum": "all_eligible" },
            "selector": { "subtypes_any": ["god"] },
            "destination": "battlefield", "reveal": false, "shuffle_after": true,
            "schema_version": 60,
        });
        assert_eq!(
            lower("activate", "battlefield", None, 6, world_tree, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter: LibraryCardFilter {
                            subtypes_any: vec!["god".into()],
                            ..Default::default()
                        },
                        max_count: u16::MAX,
                        max_count_expr: None,
                        ordered: false,
                        exile_free_cast_this_turn: false,
                        destination: LibrarySearchDestination::Battlefield,
                        reveal: false,
                    }
                }
            }
        );

        // sv=76: Bilbo, Birthday Celebrant (battlefield)
        let bilbo = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 0, "maximum": "all_eligible" },
            "selector": { "types_any": ["creature"] },
            "destination": "battlefield", "reveal": false, "shuffle_after": true,
            "schema_version": 76,
        });
        assert_eq!(
            lower("activate", "battlefield", None, 6, bilbo, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter: LibraryCardFilter {
                            types_any: vec![CardType::Creature],
                            ..Default::default()
                        },
                        max_count: u16::MAX,
                        max_count_expr: None,
                        ordered: false,
                        exile_free_cast_this_turn: false,
                        destination: LibrarySearchDestination::Battlefield,
                        reveal: false,
                    }
                }
            }
        );

        // Admit sv=12 (Goblin Recruiter / Dwarven Recruiter: ordered library_top placement).
        let goblin_recruiter = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 0, "maximum": "all_eligible" },
            "selector": { "subtypes_any": ["goblin"], "types_any": ["creature", "kindred"] },
            "destination": "library_top", "reveal": true,
            "shuffle_after": false, "shuffle_before_placement": true,
            "schema_version": 12,
        });
        assert!(matches!(
            lower("permanent.enter.self", "battlefield", None, 6, goblin_recruiter, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        max_count: u16::MAX,
                        max_count_expr: None,
                        destination: LibrarySearchDestination::LibraryTop,
                        reveal: true,
                        ordered: true,
                        exile_free_cast_this_turn: false,
                        ..
                    }
                }
            }
        ));

        // Reject sv=86 (Nissa, Who Shakes the World: enters tapped missing in corpus JSON).
        let nissa_who = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 0, "maximum": "all_eligible" },
            "selector": { "subtypes_any": ["forest"], "types_any": ["land"] },
            "destination": "battlefield", "reveal": false, "shuffle_after": true,
            "schema_version": 86,
        });
        assert!(lower("activate", "battlefield", None, 6, nissa_who, &[]).is_err());

        // Reject min > 0 with all_eligible.
        let min_nonzero = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 1, "maximum": "all_eligible" },
            "selector": { "names": ["Andromedan Automatons"] },
            "destination": "hand", "reveal": true, "shuffle_after": true,
            "schema_version": 11,
        });
        assert!(lower("permanent.enter.self", "battlefield", None, 6, min_nonzero, &[]).is_err());
    }

    #[test]
    fn lowers_qualification_keywords_and_keeps_unsupported_fail_closed() {
        // Shield-Wall Sentinel: creature card with defender -> hand, revealed.
        let shield_wall = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 0, "maximum": 1 },
            "destination": "hand", "reveal": true, "schema_version": 7,
            "selector": { "predicate": "qualified_library_query" }, "shuffle_after": true,
            "qualification": {
                "schema_version": 1,
                "query": {
                    "zones": ["library"],
                    "types_all": ["creature"],
                    "keywords_all": ["Defender"]
                }
            }
        });
        assert_eq!(
            lower("permanent.enter.self", "battlefield", None, 6, shield_wall, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter: LibraryCardFilter {
                            types_all: vec![CardType::Creature],
                            keywords_all: vec!["defender".into()],
                            ..Default::default()
                        },
                        max_count: 1,
                        destination: LibrarySearchDestination::Hand,
                        reveal: true,
                        max_count_expr: None,
                        ordered: false,
                        exile_free_cast_this_turn: false,
                    }
                }
            }
        );

        // Mwonvuli Beast Tracker: creature with deathtouch/hexproof/reach/trample -> library_top.
        let beast_tracker = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 0, "maximum": 1 },
            "destination": "library_top", "reveal": true,
            "shuffle_after": false, "shuffle_before_placement": true,
            "schema_version": 7,
            "selector": { "predicate": "qualified_library_query" },
            "qualification": {
                "schema_version": 1,
                "query": {
                    "zones": ["library"],
                    "types_all": ["creature"],
                    "keywords_any": ["deathtouch", "hexproof", "reach", "trample"]
                }
            }
        });
        assert_eq!(
            lower("permanent.enter.self", "battlefield", None, 6, beast_tracker, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter: LibraryCardFilter {
                            types_all: vec![CardType::Creature],
                            keywords_any: vec![
                                "deathtouch".into(),
                                "hexproof".into(),
                                "reach".into(),
                                "trample".into(),
                            ],
                            ..Default::default()
                        },
                        max_count: 1,
                        destination: LibrarySearchDestination::LibraryTop,
                        reveal: true,
                        max_count_expr: None,
                        ordered: false,
                        exile_free_cast_this_turn: false,
                    }
                }
            }
        );

        // Mystical Teachings / Waterlogged Teachings: instant card or card with flash -> hand, revealed.
        let mystical_teachings = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "destination": "hand", "reveal": true, "schema_version": 7,
            "selector": { "predicate": "qualified_library_query" }, "shuffle_after": true,
            "qualification": {
                "schema_version": 3,
                "type_or_keyword": { "keyword": "flash", "type": "instant" },
                "query": { "zones": ["library"] }
            }
        });
        assert_eq!(
            lower("resolve", "stack", Some("{3}{B}"), 6, mystical_teachings, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter: LibraryCardFilter {
                            any_of: vec![
                                LibraryCardFilter {
                                    types_all: vec![CardType::Instant],
                                    ..Default::default()
                                },
                                LibraryCardFilter {
                                    keywords_all: vec!["flash".into()],
                                    ..Default::default()
                                },
                            ],
                            ..Default::default()
                        },
                        max_count: 1,
                        destination: LibrarySearchDestination::Hand,
                        reveal: true,
                        max_count_expr: None,
                        ordered: false,
                        exile_free_cast_this_turn: false,
                    }
                }
            }
        );

        // Unsupported qualification shapes stay fail-closed.
        for qual in [
            json!({
                "schema_version": 2,
                "stat_bound": { "characteristic": "power", "comparison": "at_most", "value": 2 },
                "query": { "zones": ["library"], "types_all": ["creature"], "keywords_all": ["defender"] }
            }),
            json!({
                "schema_version": 4,
                "alternatives": [{ "has_mana_ability": true, "types_all": ["artifact"] }],
                "query": { "zones": ["library"], "keywords_any": ["flying"] }
            }),
            json!({
                "schema_version": 3,
                "type_or_keyword": { "keyword": " ", "type": "instant" },
                "query": { "zones": ["library"] }
            }),
            json!({
                "schema_version": 3,
                "type_or_keyword": { "keyword": "flash", "type": "instant" },
                "mana_values_any": [2, 3],
                "query": { "zones": ["library"] }
            }),
        ] {
            let op = json!({
                "op": "search", "zone": "library",
                "count": { "minimum": 0, "maximum": 1 },
                "destination": "hand", "reveal": true, "schema_version": 7,
                "selector": { "predicate": "qualified_library_query" }, "shuffle_after": true,
                "qualification": qual
            });
            assert!(lower("permanent.enter.self", "battlefield", None, 6, op, &[]).is_err());
        }
    }

    #[test]
    fn lowers_sv17_defense_of_the_heart_and_rejects_unmodeled_riders() {
        // sv=17: Defense of the Heart (sacrifice is a preceding self_zone_move op).
        let defense = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 0, "maximum": 2 },
            "destination": "battlefield", "reveal": false, "schema_version": 17,
            "selector": { "types_any": ["creature"] }, "shuffle_after": true,
        });
        assert_eq!(
            lower("step.begin", "battlefield", None, 6, defense, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter: LibraryCardFilter {
                            types_any: vec![CardType::Creature],
                            ..Default::default()
                        },
                        max_count: 2,
                        destination: LibrarySearchDestination::Battlefield,
                        reveal: false,
                        max_count_expr: None,
                        ordered: false,
                        exile_free_cast_this_turn: false,
                    }
                }
            }
        );

        // sv=27: Scion of the Ur-Dragon (corpus omits copy-until-EOT op).
        let scion = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "destination": "graveyard", "optional": false, "reveal": false,
            "schema_version": 27, "searching_player": "$controller",
            "selector": {
                "subtypes_any": ["dragon"],
                "types_any": ["artifact", "battle", "creature", "enchantment", "land", "planeswalker"],
            },
            "shuffle_after": true,
        });
        assert!(lower("activate", "battlefield", None, 6, scion, &[]).is_err());

        // Urza's Saga: printed_mana_cost_0_or_1 is stricter than mana_value <= 1.
        let urzas_saga = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "destination": "battlefield", "shuffle_after": true,
            "selector": { "predicate": "printed_mana_cost_0_or_1", "types": ["artifact"] },
        });
        assert!(lower("saga.chapter.3", "battlefield", None, 6, urzas_saga, &[]).is_err());

        // Krosan Verge: paired_land_subtypes requires one Forest + one Plains.
        let krosan_verge = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 0, "maximum": 2 },
            "destination": "battlefield", "enters_tapped_override": true,
            "paired_land_subtypes": true, "reveal": false, "schema_version": 2,
            "selector": { "subtypes_any": ["forest", "plains"], "types": ["land"] },
            "shuffle_after": true, "shuffle_before_placement": false,
        });
        assert!(lower("activate", "battlefield", None, 6, krosan_verge, &[]).is_err());

        // Claim Jumper: sv=89 repeated_plains_search_slot with shuffle_after: false.
        let claim_jumper = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "destination": "battlefield", "enters_tapped_override": true,
            "repeated_plains_search_slot": 1, "reveal": false, "schema_version": 89,
            "selector": { "subtypes_any": ["plains"], "types": ["land"] },
            "shuffle_after": false, "shuffle_before_placement": false,
        });
        assert!(lower("permanent.enter.self", "battlefield", None, 6, claim_jumper, &[]).is_err());
    }

    #[test]
    fn lowers_w9_dynamic_search_bounds_and_ugin_exile_free_cast() {
        // Point the Way (sv=8, controller_speed bound).
        let point_the_way = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 0, "maximum": null },
            "bound": {
                "binding_id": null, "characteristic": null, "coefficient": 1,
                "history_fact": null, "kind": "scalar_effect_amount",
                "origin": "controller_speed", "schema_version": 1
            },
            "destination": "battlefield", "enters_tapped_override": true,
            "reveal": false, "schema_version": 8,
            "selector": { "supertypes": ["basic"], "types": ["land"] },
            "shuffle_after": true, "shuffle_before_placement": false,
        });
        assert!(matches!(
            lower("activate", "battlefield", None, 6, point_the_way, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        max_count: u16::MAX,
                        max_count_expr: Some(_),
                        destination: LibrarySearchDestination::BattlefieldTapped,
                        reveal: false,
                        ordered: false,
                        exile_free_cast_this_turn: false,
                        ..
                    }
                }
            }
        ));

        // Traverse the Outlands (sv=8, greatest power aggregate v1).
        let traverse = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 0, "maximum": null },
            "bound": {
                "aggregate": {
                    "characteristic": "power", "controller_relation": "source_controller",
                    "query": { "types_all": ["creature"], "zones": ["battlefield"] },
                    "reduction": "maximum", "schema_version": 1
                },
                "binding_id": null, "characteristic": null, "coefficient": 1,
                "history_fact": null, "kind": "scalar_effect_amount",
                "origin": "public_characteristic_aggregate", "schema_version": 3
            },
            "destination": "battlefield", "enters_tapped_override": true,
            "reveal": false, "schema_version": 8,
            "selector": { "supertypes": ["basic"], "types": ["land"] },
            "shuffle_after": true, "shuffle_before_placement": false,
        });
        assert!(lower("resolve", "stack", Some("{4}{G}"), 6, traverse, &[]).is_ok());

        // Celebrate the Harvest (sv=8, distinct_count aggregate v2).
        let celebrate = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 0, "maximum": null },
            "bound": {
                "aggregate": {
                    "characteristic": "power", "controller_relation": "source_controller",
                    "query": { "types_all": ["creature"], "zones": ["battlefield"] },
                    "reduction": "distinct_count", "schema_version": 2
                },
                "binding_id": null, "characteristic": null, "coefficient": 1,
                "history_fact": null, "kind": "scalar_effect_amount",
                "origin": "public_characteristic_aggregate", "schema_version": 3
            },
            "destination": "battlefield", "enters_tapped_override": true,
            "reveal": false, "schema_version": 8,
            "selector": { "supertypes": ["basic"], "types": ["land"] },
            "shuffle_after": true, "shuffle_before_placement": false,
        });
        assert!(lower("resolve", "stack", Some("{3}{G}"), 6, celebrate, &[]).is_ok());

        // Ugin, Eye of the Storms (-11, sv=78, colorless_nonland exile free-cast this turn).
        let ugin = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 0, "maximum": null },
            "destination": "exile", "reveal": false, "schema_version": 78,
            "selector": { "predicate": "colorless_nonland" },
            "shuffle_after": true,
        });
        assert!(matches!(
            lower("activate", "battlefield", None, 6, ugin, &[]).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        ref filter,
                        max_count: u16::MAX,
                        max_count_expr: None,
                        destination: LibrarySearchDestination::Exile,
                        reveal: false,
                        ordered: false,
                        exile_free_cast_this_turn: true,
                    }
                }
            } if filter.colorless == Some(true) && filter.excluded_types == vec![CardType::Land]
        ));

        // Reject sv=78 with unexpected selector or bound with non-null maximum.
        let bad_ugin = json!({
            "op": "search", "zone": "library",
            "count": { "minimum": 0, "maximum": null },
            "destination": "exile", "reveal": false, "schema_version": 78,
            "selector": { "predicate": "other" },
            "shuffle_after": true,
        });
        assert!(lower("activate", "battlefield", None, 6, bad_ugin, &[]).is_err());
    }

    #[test]
    fn ordered_search_checks_split_bounds_reveal_and_selector() {
        let basic = json!({"types":["land"],"supertypes":["basic"]});
        let forest = json!({"types":["land"],"subtypes_any":["forest"]});
        let basic_forest = json!({"types":["land"],"subtypes_any":["forest"],"supertypes":["basic"]});
        for (selector, max, to_hand) in [
            (basic.clone(), 2, true),
            (json!({"types":["creature"]}), 2, true),
            (json!({}), 2, true),
            (forest, 2, false),
            (basic_forest.clone(), 2, false),
            (basic_forest, 3, false),
            (json!({"alternatives":[basic,{"types":["land"],"subtypes_any":["gate"]}]}), 2, false),
        ] {
            let reveal = selector != json!({});
            let node = json!({
                "op":"search", "zone":"library", "selector":selector,
                "count":{"minimum":if reveal {0} else {2}, "maximum":max},
                "destination":"hand", "reveal":reveal, "shuffle_after":true,
                "shuffle_before_placement":false, "schema_version":5,
                "allocation":{
                    "first_count":1, "first_destination":if to_hand {"hand"} else {"battlefield"},
                    "first_tapped":!to_hand, "remainder_destination":if to_hand {"graveyard"} else {"hand"}
                }
            });
            let check = |value| lower("resolve", "stack", None, 6, value, &[]);
            let Operation::Library { instruction: LibraryInstruction::Selection {
                selection: LibrarySelection::SearchLibrary {
                    destination, ordered: true, reveal: shown, max_count, ..
                },
            }} = check(node.clone()).unwrap() else { panic!("expected ordered search") };
            assert_eq!(shown, reveal);
            assert_eq!(max_count, max);
            assert_eq!(destination, if to_hand {
                LibrarySearchDestination::FirstHandRestGraveyard
            } else {
                LibrarySearchDestination::FirstTappedRestHand
            });
            assert!(lower("resolve", "stack", None, 5, node.clone(), &[]).is_err());
            for (pointer, value) in [
                ("/reveal", json!(!reveal)),
                ("/allocation/first_count", json!(0)),
                ("/allocation/first_tapped", json!(to_hand)),
                ("/count/maximum", json!(4)),
                ("/shuffle_after", json!(false)),
            ] {
                let mut bad = node.clone();
                *bad.pointer_mut(pointer).unwrap() = value;
                assert!(check(bad).is_err(), "{pointer}");
            }
            let mut bad = node.clone();
            bad["allocation"]["ignored"] = json!(true);
            assert!(check(bad).is_err());
            let mut bad = node;
            bad["conditional_placement"] = json!({});
            assert!(check(bad).is_err());
        }
    }

    #[test]
    fn restricted_library_search_preserves_queries_and_refuses_extra_fields() {
        for (event, zone, node) in [
            ("resolve", "stack", json!({
              "conditional_placement": {
                "card_type": "land",
                "enters_tapped": true,
                "kind": "card_type"
              },
              "count": {
                "maximum": 1,
                "minimum": 1
              },
              "destination": "hand",
              "op": "search",
              "reveal": true,
              "schema_version": 4,
              "selector": {
                "types_any": [
                  "creature",
                  "land"
                ]
              },
              "shuffle_after": true,
              "shuffle_before_placement": false,
              "zone": "library"
            })),
            ("permanent.enter.self", "battlefield", json!({
              "conditional_placement": {
                "condition": {
                  "amount": 1,
                  "counter_name": null,
                  "fact": "opponent_has_greater_metric",
                  "fact_parameter": "land_count",
                  "kind": "public_fact_at_least",
                  "predicate": null,
                  "quantity": null,
                  "schema_version": 4
                },
                "enters_tapped": true,
                "kind": "public_state"
              },
              "count": {
                "maximum": 1,
                "minimum": 1
              },
              "destination": "hand",
              "op": "search",
              "reveal": true,
              "schema_version": 4,
              "selector": {
                "subtypes_any": [
                  "plains"
                ],
                "supertypes": [
                  "basic"
                ],
                "types": [
                  "land"
                ]
              },
              "shuffle_after": true,
              "shuffle_before_placement": false,
              "zone": "library"
            })),
            ("permanent.enter.self", "battlefield", json!({
              "conditional_placement": {
                "enters_tapped": false,
                "kind": "mana_value_at_most",
                "maximum": 2
              },
              "count": {
                "maximum": 1,
                "minimum": 1
              },
              "destination": "hand",
              "op": "search",
              "reveal": true,
              "schema_version": 4,
              "selector": {
                "types": [
                  "artifact"
                ]
              },
              "shuffle_after": true,
              "shuffle_before_placement": false,
              "zone": "library"
            })),
            ("resolve", "stack", json!({
              "count": {
                "maximum": 2,
                "minimum": 0
              },
              "destination": "battlefield",
              "different_names": true,
              "enters_tapped_override": true,
              "op": "search",
              "reveal": false,
              "schema_version": 3,
              "selector": {
                "alternatives": [
                  {
                    "supertypes": [
                      "basic"
                    ],
                    "types": [
                      "land"
                    ]
                  },
                  {
                    "subtypes_any": [
                      "town"
                    ],
                    "types": [
                      "land"
                    ]
                  }
                ]
              },
              "shuffle_after": true,
              "shuffle_before_placement": false,
              "zone": "library"
            })),
            ("resolve", "stack", json!({
              "count": {
                "maximum": 3,
                "minimum": 0
              },
              "destination": "hand",
              "different_names": true,
              "instruction": "Choose up to three Aura cards with different names.",
              "op": "search",
              "reveal": true,
              "schema_version": 2,
              "selector": {
                "subtypes_any": [
                  "aura"
                ],
                "types": [
                  "enchantment"
                ]
              },
              "shuffle_after": true,
              "shuffle_before_placement": false,
              "zone": "library"
            })),
            ("resolve", "stack", json!({
              "count": {
                "maximum": 2,
                "minimum": 0
              },
              "destination": "hand",
              "different_names": true,
              "op": "search",
              "reveal": true,
              "schema_version": 2,
              "selector": {
                "types": [
                  "creature"
                ]
              },
              "shuffle_after": true,
              "shuffle_before_placement": false,
              "zone": "library"
            })),
            ("permanent.enter.self", "battlefield", json!({
              "count": {
                "maximum": 5,
                "minimum": 0
              },
              "destination": "hand",
              "different_names": true,
              "op": "search",
              "reveal": true,
              "schema_version": 2,
              "selector": {
                "excluded_name": "Excluded",
                "subtypes_any": [
                  "dragon"
                ]
              },
              "shuffle_after": true,
              "shuffle_before_placement": false,
              "zone": "library"
            })),
            ("activate", "battlefield", json!({
              "count": {
                "maximum": 1,
                "minimum": 1
              },
              "destination": "hand",
              "op": "search",
              "qualification": {
                "alternatives": [
                  {
                    "has_mana_ability": true,
                    "types_all": [
                      "artifact"
                    ]
                  },
                  {
                    "supertypes_all": [
                      "basic"
                    ],
                    "types_all": [
                      "land"
                    ]
                  }
                ],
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
                  "types_all": [],
                  "types_any": [],
                  "zones": [
                    "library"
                  ]
                },
                "schema_version": 4
              },
              "reveal": true,
              "schema_version": 7,
              "selector": {
                "predicate": "qualified_library_query"
              },
              "shuffle_after": true,
              "zone": "library"
            })),
            ("permanent.enter.self", "battlefield", json!({
              "count": {
                "maximum": 1,
                "minimum": 1
              },
              "destination": "hand",
              "op": "search",
              "qualification": {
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
                  "types_all": [
                    "creature"
                  ],
                  "types_any": [],
                  "zones": [
                    "library"
                  ]
                },
                "schema_version": 2,
                "stat_bound": {
                  "characteristic": "power",
                  "comparison": "at_most",
                  "value": 2
                }
              },
              "reveal": true,
              "schema_version": 7,
              "selector": {
                "predicate": "qualified_library_query"
              },
              "shuffle_after": true,
              "zone": "library"
            })),
            ("creature.dies.self", "battlefield", json!({
              "count": {
                "maximum": 1,
                "minimum": 1
              },
              "destination": "hand",
              "op": "search",
              "qualification": {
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
                  "types_all": [
                    "creature"
                  ],
                  "types_any": [],
                  "zones": [
                    "library"
                  ]
                },
                "schema_version": 2,
                "stat_bound": {
                  "characteristic": "power_or_toughness",
                  "comparison": "at_least",
                  "value": 6
                }
              },
              "reveal": true,
              "schema_version": 7,
              "selector": {
                "predicate": "qualified_library_query"
              },
              "shuffle_after": true,
              "zone": "library"
            })),
            ("permanent.enter.self", "battlefield", json!({
              "count": {
                "maximum": 1,
                "minimum": 1
              },
              "destination": "hand",
              "op": "search",
              "qualification": {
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
                  "types_all": [
                    "creature"
                  ],
                  "types_any": [],
                  "zones": [
                    "library"
                  ]
                },
                "schema_version": 2,
                "stat_bound": {
                  "characteristic": "toughness",
                  "comparison": "at_most",
                  "value": 2
                }
              },
              "reveal": true,
              "schema_version": 7,
              "selector": {
                "predicate": "qualified_library_query"
              },
              "shuffle_after": true,
              "zone": "library"
            })),
        ] {
            let check = |value| lower(event, zone, None, 6, value, &[]);
            let Operation::Library { instruction: LibraryInstruction::Selection { selection } } =
                check(node.clone()).unwrap() else { panic!("expected library selection") };
            selection.validate().unwrap();
            assert!(matches!(selection, LibrarySelection::SearchLibrary {
                filter: LibraryCardFilter { search_rule: Some(_), .. }, ..
            }));
            assert!(lower(event, zone, None, 5, node.clone(), &[]).is_err());
            let mut bad = node.clone();
            bad["selector"]["extra"] = json!(true);
            assert!(check(bad).is_err());
            let mut bad = node.clone();
            bad["count"]["maximum"] = json!(9);
            assert!(check(bad).is_err());
            let mut bad = node;
            if bad.get("qualification").is_some() {
                bad["qualification"]["query"]["token"] = json!(true);
            } else if bad.get("conditional_placement").is_some() {
                bad["conditional_placement"]["extra"] = json!(true);
            } else {
                bad["different_names"] = json!(false);
            }
            assert!(check(bad).is_err());
        }
    }
}
