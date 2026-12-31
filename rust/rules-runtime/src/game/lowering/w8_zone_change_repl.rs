//! W8_HOOKLIST: Wave 8E additive battlefield zone.change replacement submodule (zero-compile, not yet wired).
//!
//! Target findings mined from `np_project_v6_wave7_final/results.jsonl` + `corpus_enriched_jsonl`
//! for `unsupported zone.change envelope (active_zone="battlefield")`:
//! - 74 distinct cards / 75 findings total (56 cards whose top-level `card_issue` is
//!   `unsupported zone.change envelope (active_zone="battlefield")`).
//! - 71 handler-backed abilities across 17 `replacement.zone.*` handler IDs (69 commander-legal,
//!   2 non-commander-legal: *Corpseweaver Prodigy*, *Vigorous Farming*).
//! - 4 handler-less legacy `p2-b*` templates (*Sentry Bot*, *Grave Peril*, *Mystic Barrier*,
//!   *Martyr's Bond*) are intentionally left as `Ok(None)` for separate trigger lowering.
//!
//! Covered handler families (71 total / 69 commander-legal):
//! 1.  `replacement.zone.graveyard-exile.v1` (15 / 14 cmd — *Rest in Peace*, *Leyline of the Void*,
//!     *Anafenza, the Foremost*, *Dryad Militant*, *Gisa, Glorious Resurrector*, *Liesa, Forgotten Archangel*,
//!     *Misery's Shadow*, *Samurai of the Pale Curtain*, *Stone of Erech*, *Vren, the Relentless*,
//!     *Garruk, Veiled Butcher*, *Corpseweaver Prodigy*, *Possessed Skaab*, *Gloomshrieker*, *Wildwood Escort*)
//! 2.  `replacement.zone.external-entry-tapped.v1` (14 / 14 cmd — *Authority of the Consuls*,
//!     *Blind Obedience*, *Dauntless Dismantler*, *False Floor*, *Frozen Aether*, *Imposing Sovereign*,
//!     *Kinjalli's Sunwing*, *Kismet*, *Loxodon Gatekeeper*, *Manglehorn*, *Orb of Dreams*, *Root Maze*,
//!     *Spider-Woman, Stunning Savior*, *Urabrask the Hidden*)
//! 3.  `replacement.zone.external-entry-counter.v1` (13 / 13 cmd — *Arwen, Weaver of Hope*,
//!     *Bloodspore Thrinax*, *Bramblewood Paragon*, *Curator Beastie*, *Deanna Troi, Psychic Counsel*,
//!     *Dragonstorm Globe*, *Grumgully, the Generous*, *Master Biomancer*, *Oath of Gideon*,
//!     *Oona's Blackguard*, *Renata, Called to the Hunt*, *Sage of Fables*, *Slinza, the Spiked Stampede*)
//! 4.  `replacement.zone.external-entry-state.v2` (7 / 7 cmd — *Archelos, Lagoon Mystic* ×2,
//!     *Archon of Emeria*, *Phyrexian Censor*, *Thalia and The Gitrog Monster*,
//!     *Thalia, Heretic Cathar*, *Zhao, the Moon Slayer*)
//! 5.  `replacement.zone.entry-state.v1` (5 / 4 cmd — *Horizon Explorer*, *Spelunking*,
//!     *The Wandering Minstrel*, *Vigorous Farming*, *Warp Speed*)
//! 6.  `replacement.zone.static-source-damage-death-exile.v1` (5 / 5 cmd — *Frostwielder*,
//!     *Incendiary Oracle*, *Kumano's Blessing*, *Kumano's Pupils*, *Kumano, Master Yamabushi*)
//! 7.  `replacement.zone.graveyard-exile-token-trigger.v1` (2 / 2 cmd — *Head of the Hunt*,
//!     *Nemata, Primeval Warden*)
//! 8.  `replacement.zone.graveyard-exile-create-token.v1` (1 / 1 cmd — *Kalitas, Traitor of Ghet*)
//! 9.  `replacement.zone.external-chosen-subtype-entry-counter.v2` (1 / 1 cmd — *Metallic Mimic*)
//! 10. `replacement.zone.external-nontoken-entry-counter.v3` (1 / 1 cmd — *Tromell, Seymour's Butler*)
//! 11. `replacement.zone.external-nontoken-death-count-entry-counter.v4` (1 / 1 cmd — *Gorma, the Gullet*)
//! 12. `replacement.zone.external-subtype-count-entry-counter.v5` (1 / 1 cmd — *Giada, Font of Hope*)
//! 13. `replacement.zone.destination.v1` (1 / 1 cmd — *Dauthi Voidwalker*)
//! 14. `replacement.zone.effect-discard-library-top.v1` (1 / 1 cmd — *Library of Leng*)
//! 15. `replacement.zone.linked-opponent-death-exile-life.v1` (1 / 1 cmd — *The Darkness Crystal*)
//! 16. `replacement.zone.linked-opponent-graveyard-exile.v1` (1 / 1 cmd — *Valgavoth, Terror Eater*)
//! 17. `replacement.zone.noncast-creature-entry-exile.v1` (1 / 1 cmd — *Containment Priest*)
//!
//! Exact integration hooks:
//! - `rust/rules-runtime/src/game/lowering/mod.rs`:
//!   - Add `pub mod w8_zone_change_repl;` alongside the other lowering submodules.
//!   - Inside `if ability.event == "zone.change"` (around line 954, after `entry::lower_entry_rules`
//!     returns `Ok(None)`, or in the fallback branch around line 1293 before returning
//!     `unsupported zone.change envelope`):
//!     `if let Some(spec) = w8_zone_change_repl::try_lower_w8_zone_change_repl(&ctx, ability)? { ... }`
//! - `rust/rules-runtime/src/game/artifacts/program.rs` (or `artifacts/entry.rs`):
//!   - Add `AbilityKind::ZoneChangeReplacementV6 { spec: W8ZoneChangeReplSpec }` (returning `true`
//!     from `requires_v6()`, `native_kind() -> "zone_change_replacement_v6"`).
//! - Downstream runtime hooks (beyond this lowering module):
//!   - Zone-move choke point (`game/zones.rs` / `move_object`): apply `GraveyardExile`,
//!     `GraveyardExileTokenTrigger`, `GraveyardExileCreateToken`, `SourceDamageDeathExile`,
//!     `DestinationReplacement`, `NoncastCreatureEntryExile`, `LinkedOpponentDeathExileLife`,
//!     and `LinkedOpponentGraveyardExile` replacements per CR 614.1 / 616.1.
//!   - Permanent entry choke point: apply `ExternalEntryTapped`, `ExternalEntryStateV2`
//!     (respecting `source_tapped` and `exclude_source`), `EntryState`, and the five
//!     `External*EntryCounter` specs (CR 614.1c / 614.12).
//!   - Discard choke point: apply `EffectDiscardToLibraryTop` (*Library of Leng*) only for
//!     discards caused by effects, not costs (CR 118.12 / 701.8).
//!
//! Intentionally fails closed on:
//! - `schema_version < 6` for every handler in this module
//! - Non-empty `ability.effects`, or any `destination`/`event_condition`/`target_schema`/`cost_schema`/`trigger_limit`
//! - Multiple handlers on a single `zone.change` battlefield ability
//! - Wrong `handler["event"]` (must equal `"zone.change"`) or wrong handler/sub-object `schema_version`
//! - Missing required `capability_dependencies` for each handler family
//! - Non-exact keys on any handler or nested object (`has_exact_keys`)
//! - Unknown scopes, relations, destinations, amount sources, dealer scopes, or card types
//! - Empty `subject_queries` on `external-entry-state.v2` or invalid `ObjectPredicate` payloads
//! - Empty/zero counters on `replacement.zone.destination.v1`
//! - Missing `required_subtype` on `external-subtype-count-entry-counter.v5` (*Giada*)
//! - Non-`"ability-exile:"` `ability_pair` references on linked exile handlers

#![allow(dead_code)]

use std::collections::BTreeMap;

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_nonempty_str, exact_str,
    exact_str_list, exact_u32, exact_u64, has_exact_keys, require_version_one,
};
use super::input::AbilityIR;
use super::predicates::{lower_object_predicate_ext, parse_card_type};
use crate::game::artifacts::CardType;
use crate::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use crate::game::state::Zone;

pub const EVENT_ZONE_CHANGE: &str = "zone.change";
pub const ACTIVE_ZONE_BATTLEFIELD: &str = "battlefield";

pub const HANDLER_GRAVEYARD_EXILE_V1: &str = "replacement.zone.graveyard-exile.v1";
pub const HANDLER_GRAVEYARD_EXILE_TOKEN_TRIGGER_V1: &str =
    "replacement.zone.graveyard-exile-token-trigger.v1";
pub const HANDLER_GRAVEYARD_EXILE_CREATE_TOKEN_V1: &str =
    "replacement.zone.graveyard-exile-create-token.v1";
pub const HANDLER_STATIC_SOURCE_DAMAGE_DEATH_EXILE_V1: &str =
    "replacement.zone.static-source-damage-death-exile.v1";
pub const HANDLER_EXTERNAL_ENTRY_TAPPED_V1: &str = "replacement.zone.external-entry-tapped.v1";
pub const HANDLER_EXTERNAL_ENTRY_STATE_V2: &str = "replacement.zone.external-entry-state.v2";
pub const HANDLER_ENTRY_STATE_V1: &str = "replacement.zone.entry-state.v1";
pub const HANDLER_EXTERNAL_ENTRY_COUNTER_V1: &str = "replacement.zone.external-entry-counter.v1";
pub const HANDLER_EXTERNAL_CHOSEN_SUBTYPE_ENTRY_COUNTER_V2: &str =
    "replacement.zone.external-chosen-subtype-entry-counter.v2";
pub const HANDLER_EXTERNAL_NONTOKEN_ENTRY_COUNTER_V3: &str =
    "replacement.zone.external-nontoken-entry-counter.v3";
pub const HANDLER_EXTERNAL_NONTOKEN_DEATH_COUNT_ENTRY_COUNTER_V4: &str =
    "replacement.zone.external-nontoken-death-count-entry-counter.v4";
pub const HANDLER_EXTERNAL_SUBTYPE_COUNT_ENTRY_COUNTER_V5: &str =
    "replacement.zone.external-subtype-count-entry-counter.v5";
pub const HANDLER_DESTINATION_V1: &str = "replacement.zone.destination.v1";
pub const HANDLER_EFFECT_DISCARD_LIBRARY_TOP_V1: &str =
    "replacement.zone.effect-discard-library-top.v1";
pub const HANDLER_LINKED_OPPONENT_DEATH_EXILE_LIFE_V1: &str =
    "replacement.zone.linked-opponent-death-exile-life.v1";
pub const HANDLER_LINKED_OPPONENT_GRAVEYARD_EXILE_V1: &str =
    "replacement.zone.linked-opponent-graveyard-exile.v1";
pub const HANDLER_NONCAST_CREATURE_ENTRY_EXILE_V1: &str =
    "replacement.zone.noncast-creature-entry-exile.v1";

pub const CAP_DEST_REPLACEMENT: &str = "zone.change.destination_replacement";
pub const CAP_QUALIFIED_GY_EXILE: &str = "zone.change.qualified_graveyard_exile";
pub const CAP_QUALIFIED_EXILE_TOKEN_TRIGGER: &str = "zone.change.qualified_exile_token_trigger";
pub const CAP_TOKEN_CREATION_FIXED: &str = "token.creation.fixed_definition";
pub const CAP_TRIGGER_APNAP: &str = "trigger.placement.apnap";
pub const CAP_TRIGGER_REFLEXIVE_FIXED: &str = "trigger.reflexive.fixed_action_result";
pub const CAP_KALITAS_DIES_ZOMBIE: &str = "replacement.dies.opponent_nontoken_exile_create_zombie";
pub const CAP_SOURCE_DMG_DEATH_HISTORY: &str = "trigger.event.source_damage_death_history";
pub const CAP_STATIC_SOURCE_DMG_DEATH_EXILE: &str =
    "zone.change.static_source_damage_death_exile";
pub const CAP_ENTRY_TAPPED_EXTERNAL: &str = "zone.entry.tapped_state.external_source";
pub const CAP_ENTRY_TAPPED_QUALIFIED_EXTERNAL: &str =
    "zone.entry.tapped_state.qualified_external_source";
pub const CAP_ENTRY_TAPPED_STATE: &str = "zone.entry.tapped_state";
pub const CAP_COUNTER_QTY_REPLACEMENT: &str = "counter.placement.quantity_replacement";
pub const CAP_COUNTER_EXTERNAL_ENTRY: &str = "counter.producer.external_additional_entry";
pub const CAP_COUNTER_CHOSEN_CREATURE_TYPE: &str =
    "counter.producer.external_chosen_creature_type_entry";
pub const CAP_PUBLIC_DESIGNATION: &str = "zone.entry.public_designation";
pub const CAP_COUNTER_NONTOKEN_CREATURE: &str = "counter.producer.external_nontoken_creature_entry";
pub const CAP_COUNTER_NONTOKEN_DEATH_COUNT: &str =
    "counter.producer.external_nontoken_controller_death_entry";
pub const CAP_COUNTER_SUBTYPE_COUNT: &str =
    "counter.producer.external_controlled_subtype_count_entry";
pub const CAP_PUBLIC_STATE_PREDICATE: &str = "state_query.permanent.public_state_predicate";
pub const CAP_EFFECT_DISCARD_LIBRARY_TOP: &str = "zone.discard.optional_effect_to_library_top";
pub const CAP_LIFE_CHANGE_EFFECT: &str = "life.change.effect";
pub const CAP_LINKED_OPP_DEATH_EXILE_LIFE: &str = "zone.change.linked_opponent_death_exile_life";
pub const CAP_LINKED_OPP_GY_EXILE: &str = "zone.change.linked_opponent_graveyard_exile";
pub const CAP_LINKED_EXILE_PAIR: &str = "zone.exile.linked_ability_pair";
pub const CAP_NONCAST_CREATURE_EXILE: &str = "zone.entry.noncast_creature_exile_replacement";

const GY_EXILE_KEYS: &[&str] = &["destination", "event", "handler_id", "schema_version", "subject"];
const GY_EXILE_TOKEN_TRIGGER_KEYS: &[&str] = &[
    "destination",
    "event",
    "handler_id",
    "schema_version",
    "subject",
    "token_consequence",
];
const GY_EXILE_CREATE_TOKEN_KEYS: &[&str] = &[
    "creation",
    "destination",
    "event",
    "handler_id",
    "schema_version",
    "subject",
];
const SUBJECT_SCOPE_KEYS: &[&str] = &["schema_version", "scope"];
const TOKEN_CONSEQUENCE_KEYS: &[&str] = &[
    "effects",
    "kind",
    "mechanic_ids",
    "schema_version",
    "target_schema",
];
const CREATE_TOKEN_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const TOKEN_CHAR_KEYS: &[&str] = &[
    "colors",
    "literal_token_name_version",
    "power",
    "toughness",
    "type_line",
];
const SOURCE_DMG_DEATH_EXILE_KEYS: &[&str] = &[
    "dealer_scope",
    "destination",
    "event",
    "handler_id",
    "schema_version",
];
const EXTERNAL_ENTRY_TAPPED_KEYS: &[&str] = &[
    "event",
    "handler_id",
    "schema_version",
    "source_relation",
    "types_any",
];
const EXTERNAL_ENTRY_STATE_V2_KEYS: &[&str] = &[
    "event",
    "exclude_source",
    "handler_id",
    "schema_version",
    "source_relation",
    "source_tapped",
    "subject_queries",
    "tapped",
];
const ENTRY_STATE_V1_KEYS: &[&str] = &[
    "condition",
    "event",
    "handler_id",
    "instruction",
    "schema_version",
    "source_relation",
    "subject",
];
const ENTRY_STATE_CONDITION_KEYS: &[&str] = &["controlled_basic_types_any", "minimum_opponents"];
const ENTRY_STATE_INSTRUCTION_KEYS: &[&str] = &["optional_life", "tapped"];
const ENTRY_STATE_SUBJECT_KEYS: &[&str] = &["types_all"];
const EXTERNAL_ENTRY_COUNTER_KEYS: &[&str] =
    &["entry_counter", "event", "handler_id", "schema_version"];
const ENTRY_COUNTER_BODY_KEYS: &[&str] = &[
    "add_mutant",
    "amount_source",
    "excluded_subtype",
    "required_subtype",
    "schema_version",
];
const DESTINATION_V1_KEYS: &[&str] = &[
    "condition",
    "counters",
    "destination",
    "event",
    "handler_id",
    "schema_version",
];
const DESTINATION_CONDITION_KEYS: &[&str] = &["destination", "object_kind", "owner_relation"];
const EFFECT_DISCARD_LIBRARY_TOP_KEYS: &[&str] = &["event", "handler_id", "schema_version"];
const LINKED_EXILE_KEYS: &[&str] = &["ability_pair", "event", "handler_id", "schema_version"];
const NONCAST_EXILE_KEYS: &[&str] = &["event", "handler_id", "nontoken_only", "schema_version"];

// ---------------------------------------------------------------------------
// Public typed specifications
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub enum W8ZoneChangeReplSpec {
    GraveyardExile(GraveyardExileSpec),
    GraveyardExileTokenTrigger(GraveyardExileTokenTriggerSpec),
    GraveyardExileCreateToken(GraveyardExileCreateTokenSpec),
    SourceDamageDeathExile(SourceDamageDeathExileSpec),
    ExternalEntryTapped(ExternalEntryTappedSpec),
    ExternalEntryStateV2(ExternalEntryStateV2Spec),
    EntryState(EntryStateSpec),
    ExternalEntryCounter(ExternalEntryCounterSpec),
    DestinationReplacement(DestinationReplacementSpec),
    EffectDiscardToLibraryTop,
    LinkedOpponentDeathExileLife(LinkedExilePairSpec),
    LinkedOpponentGraveyardExile(LinkedExilePairSpec),
    NoncastCreatureEntryExile(NoncastCreatureEntryExileSpec),
}

impl W8ZoneChangeReplSpec {
    pub fn requires_v6(&self) -> bool {
        true
    }

    pub fn native_kind(&self) -> &'static str {
        match self {
            Self::GraveyardExile(_) => "graveyard_exile_replacement",
            Self::GraveyardExileTokenTrigger(_) => "graveyard_exile_token_trigger_replacement",
            Self::GraveyardExileCreateToken(_) => "graveyard_exile_create_token_replacement",
            Self::SourceDamageDeathExile(_) => "source_damage_death_exile_replacement",
            Self::ExternalEntryTapped(_) => "external_entry_tapped_replacement",
            Self::ExternalEntryStateV2(_) => "external_entry_state_v2_replacement",
            Self::EntryState(_) => "entry_state_replacement",
            Self::ExternalEntryCounter(_) => "external_entry_counter_replacement",
            Self::DestinationReplacement(_) => "zone_destination_replacement",
            Self::EffectDiscardToLibraryTop => "effect_discard_library_top_replacement",
            Self::LinkedOpponentDeathExileLife(_) => "linked_opponent_death_exile_life_replacement",
            Self::LinkedOpponentGraveyardExile(_) => "linked_opponent_graveyard_exile_replacement",
            Self::NoncastCreatureEntryExile(_) => "noncast_creature_entry_exile_replacement",
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub enum GraveyardExileScope {
    CardOrToken,
    Permanent,
    InstantOrSorceryCard,
    OpponentCard,
    OpponentCreatureCard,
    OpponentControlledCreature,
    OpponentControlledNontokenCreature,
    SourceDies,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct GraveyardExileSpec {
    pub scope: GraveyardExileScope,
    pub destination: Zone,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct TokenCharacteristicsSpec {
    pub colors: Vec<String>,
    pub literal_token_name_version: u32,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct CreateTokenEffectSpec {
    pub name: String,
    pub controller: String,
    pub quantity: u32,
    pub characteristics: TokenCharacteristicsSpec,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct GraveyardExileTokenTriggerSpec {
    pub scope: GraveyardExileScope,
    pub destination: Zone,
    pub effects: Vec<CreateTokenEffectSpec>,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct GraveyardExileCreateTokenSpec {
    pub scope: GraveyardExileScope,
    pub destination: Zone,
    pub creation: CreateTokenEffectSpec,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub enum DamageDealerScope {
    SelfSource,
    EnchantedCreature,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct SourceDamageDeathExileSpec {
    pub dealer_scope: DamageDealerScope,
    pub destination: Zone,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub enum EntrySourceRelation {
    All,
    Opponents,
    Controller,
}

impl EntrySourceRelation {
    fn to_controller_relation(self) -> ControllerRelation {
        match self {
            Self::All => ControllerRelation::Any,
            Self::Opponents => ControllerRelation::Opponent,
            Self::Controller => ControllerRelation::ContextController,
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct ExternalEntryTappedSpec {
    pub source_relation: EntrySourceRelation,
    pub types_any: Vec<CardType>,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct ExternalEntryStateV2Spec {
    pub source_relation: EntrySourceRelation,
    pub source_tapped: Option<bool>,
    pub tapped: bool,
    pub exclude_source: bool,
    pub subject_queries: Vec<ObjectPredicate>,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct EntryStateSpec {
    pub source_relation: EntrySourceRelation,
    pub types_all: Vec<CardType>,
    pub controlled_basic_types_any: Vec<String>,
    pub minimum_opponents: Option<u32>,
    pub tapped: bool,
    pub optional_life: u32,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub enum ExternalEntryCounterVariant {
    StandardV1,
    ChosenSubtypeV2,
    NontokenV3,
    NontokenDeathCountV4,
    SubtypeCountV5,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub enum EntryCounterAmountSource {
    FixedOne,
    FixedTwo,
    FixedOneLoyalty,
    SourcePower,
    SourceToughness,
    SourcePlusOneCounters,
    ControllerCreatureDeathsThisTurn,
    ControlledSubtypeAlreadyPresent,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct ExternalEntryCounterSpec {
    pub variant: ExternalEntryCounterVariant,
    pub body_schema_version: u32,
    pub add_mutant: bool,
    pub amount_source: EntryCounterAmountSource,
    pub required_subtype: Option<String>,
    pub excluded_subtype: Option<String>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub enum DestinationObjectKind {
    Card,
    Permanent,
    Token,
    CardOrToken,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub enum DestinationOwnerRelation {
    Any,
    Controller,
    Opponent,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct DestinationReplacementSpec {
    pub from_destination: Zone,
    pub to_destination: Zone,
    pub object_kind: DestinationObjectKind,
    pub owner_relation: DestinationOwnerRelation,
    pub counters: BTreeMap<String, u32>,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct LinkedExilePairSpec {
    pub ability_pair: String,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct NoncastCreatureEntryExileSpec {
    pub nontoken_only: bool,
}

// ---------------------------------------------------------------------------
// Public entrypoint
// ---------------------------------------------------------------------------

/// Attempts to lower a battlefield `zone.change` replacement handler into a typed spec.
///
/// - Returns `Ok(None)` when the ability is not a battlefield `zone.change` ability,
///   when it has no handlers (legacy `p2-b*` templates), or when its `handler_id` is
///   outside this module's 17 `replacement.zone.*` handlers.
/// - Returns `Err(_)` on `schema_version < 6` or any structural/capability/value violation.
pub fn try_lower_w8_zone_change_repl(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<W8ZoneChangeReplSpec>> {
    if ability.event != EVENT_ZONE_CHANGE || ability.active_zone != ACTIVE_ZONE_BATTLEFIELD {
        return Ok(None);
    }
    if ability.handlers.is_empty() {
        return Ok(None);
    }
    if ability.handlers.len() != 1 {
        let first_id = ability.handlers[0]
            .get("handler_id")
            .and_then(Value::as_str)
            .unwrap_or("<unknown>");
        if is_supported_handler_id(first_id) {
            return Err(LoweringError::native(format!(
                "battlefield zone.change handler {first_id} requires exactly one handler, got {}",
                ability.handlers.len()
            )));
        }
        return Ok(None);
    }

    let handler = ability.handlers[0].as_object().ok_or_else(|| {
        LoweringError::native("battlefield zone.change handler must be a JSON object")
    })?;
    let handler_id = match handler.get("handler_id").and_then(Value::as_str) {
        Some(id) if is_supported_handler_id(id) => id,
        _ => return Ok(None),
    };

    if ctx.schema_version < 6 {
        return Err(LoweringError::native(format!(
            "{handler_id} requires schema-v6"
        )));
    }

    ensure_empty_ability_envelope(ability, handler_id)?;
    let event = handler
        .get("event")
        .ok_or_else(|| LoweringError::native(format!("{handler_id} missing event")))?;
    if exact_str(event, handler_id)? != EVENT_ZONE_CHANGE {
        return Err(LoweringError::native(format!(
            "{handler_id} handler event must be {EVENT_ZONE_CHANGE:?}"
        )));
    }

    let spec = match handler_id {
        HANDLER_GRAVEYARD_EXILE_V1 => {
            W8ZoneChangeReplSpec::GraveyardExile(lower_graveyard_exile_v1(ability, handler)?)
        }
        HANDLER_GRAVEYARD_EXILE_TOKEN_TRIGGER_V1 => {
            W8ZoneChangeReplSpec::GraveyardExileTokenTrigger(lower_gy_exile_token_trigger_v1(
                ability, handler,
            )?)
        }
        HANDLER_GRAVEYARD_EXILE_CREATE_TOKEN_V1 => {
            W8ZoneChangeReplSpec::GraveyardExileCreateToken(lower_gy_exile_create_token_v1(
                ability, handler,
            )?)
        }
        HANDLER_STATIC_SOURCE_DAMAGE_DEATH_EXILE_V1 => {
            W8ZoneChangeReplSpec::SourceDamageDeathExile(lower_source_dmg_death_exile_v1(
                ability, handler,
            )?)
        }
        HANDLER_EXTERNAL_ENTRY_TAPPED_V1 => {
            W8ZoneChangeReplSpec::ExternalEntryTapped(lower_external_entry_tapped_v1(
                ability, handler,
            )?)
        }
        HANDLER_EXTERNAL_ENTRY_STATE_V2 => W8ZoneChangeReplSpec::ExternalEntryStateV2(
            lower_external_entry_state_v2(ctx, ability, handler)?,
        ),
        HANDLER_ENTRY_STATE_V1 => {
            W8ZoneChangeReplSpec::EntryState(lower_entry_state_v1(ability, handler)?)
        }
        HANDLER_EXTERNAL_ENTRY_COUNTER_V1 => {
            W8ZoneChangeReplSpec::ExternalEntryCounter(lower_external_entry_counter(
                ability,
                handler,
                HANDLER_EXTERNAL_ENTRY_COUNTER_V1,
                1,
                ExternalEntryCounterVariant::StandardV1,
                &[CAP_COUNTER_QTY_REPLACEMENT, CAP_COUNTER_EXTERNAL_ENTRY],
            )?)
        }
        HANDLER_EXTERNAL_CHOSEN_SUBTYPE_ENTRY_COUNTER_V2 => {
            W8ZoneChangeReplSpec::ExternalEntryCounter(lower_external_entry_counter(
                ability,
                handler,
                HANDLER_EXTERNAL_CHOSEN_SUBTYPE_ENTRY_COUNTER_V2,
                2,
                ExternalEntryCounterVariant::ChosenSubtypeV2,
                &[
                    CAP_COUNTER_QTY_REPLACEMENT,
                    CAP_COUNTER_EXTERNAL_ENTRY,
                    CAP_COUNTER_CHOSEN_CREATURE_TYPE,
                    CAP_PUBLIC_DESIGNATION,
                ],
            )?)
        }
        HANDLER_EXTERNAL_NONTOKEN_ENTRY_COUNTER_V3 => {
            W8ZoneChangeReplSpec::ExternalEntryCounter(lower_external_entry_counter(
                ability,
                handler,
                HANDLER_EXTERNAL_NONTOKEN_ENTRY_COUNTER_V3,
                3,
                ExternalEntryCounterVariant::NontokenV3,
                &[
                    CAP_COUNTER_QTY_REPLACEMENT,
                    CAP_COUNTER_EXTERNAL_ENTRY,
                    CAP_COUNTER_NONTOKEN_CREATURE,
                ],
            )?)
        }
        HANDLER_EXTERNAL_NONTOKEN_DEATH_COUNT_ENTRY_COUNTER_V4 => {
            let spec = lower_external_entry_counter(
                ability,
                handler,
                HANDLER_EXTERNAL_NONTOKEN_DEATH_COUNT_ENTRY_COUNTER_V4,
                4,
                ExternalEntryCounterVariant::NontokenDeathCountV4,
                &[
                    CAP_COUNTER_QTY_REPLACEMENT,
                    CAP_COUNTER_EXTERNAL_ENTRY,
                    CAP_COUNTER_NONTOKEN_DEATH_COUNT,
                    CAP_COUNTER_NONTOKEN_CREATURE,
                ],
            )?;
            if spec.amount_source != EntryCounterAmountSource::ControllerCreatureDeathsThisTurn {
                return Err(LoweringError::native(
                    "external-nontoken-death-count-entry-counter.v4 requires amount_source=controller_creature_deaths_this_turn",
                ));
            }
            W8ZoneChangeReplSpec::ExternalEntryCounter(spec)
        }
        HANDLER_EXTERNAL_SUBTYPE_COUNT_ENTRY_COUNTER_V5 => {
            let spec = lower_external_entry_counter(
                ability,
                handler,
                HANDLER_EXTERNAL_SUBTYPE_COUNT_ENTRY_COUNTER_V5,
                5,
                ExternalEntryCounterVariant::SubtypeCountV5,
                &[
                    CAP_COUNTER_QTY_REPLACEMENT,
                    CAP_COUNTER_EXTERNAL_ENTRY,
                    CAP_COUNTER_SUBTYPE_COUNT,
                    CAP_PUBLIC_STATE_PREDICATE,
                ],
            )?;
            if spec.amount_source != EntryCounterAmountSource::ControlledSubtypeAlreadyPresent
                || spec.required_subtype.is_none()
            {
                return Err(LoweringError::native(
                    "external-subtype-count-entry-counter.v5 requires amount_source=controlled_subtype_already_present and non-empty required_subtype",
                ));
            }
            W8ZoneChangeReplSpec::ExternalEntryCounter(spec)
        }
        HANDLER_DESTINATION_V1 => {
            W8ZoneChangeReplSpec::DestinationReplacement(lower_destination_v1(ability, handler)?)
        }
        HANDLER_EFFECT_DISCARD_LIBRARY_TOP_V1 => {
            lower_effect_discard_library_top_v1(ability, handler)?;
            W8ZoneChangeReplSpec::EffectDiscardToLibraryTop
        }
        HANDLER_LINKED_OPPONENT_DEATH_EXILE_LIFE_V1 => {
            W8ZoneChangeReplSpec::LinkedOpponentDeathExileLife(lower_linked_exile_pair(
                ability,
                handler,
                HANDLER_LINKED_OPPONENT_DEATH_EXILE_LIFE_V1,
                &[
                    CAP_LIFE_CHANGE_EFFECT,
                    CAP_DEST_REPLACEMENT,
                    CAP_LINKED_OPP_DEATH_EXILE_LIFE,
                    CAP_LINKED_EXILE_PAIR,
                ],
            )?)
        }
        HANDLER_LINKED_OPPONENT_GRAVEYARD_EXILE_V1 => {
            W8ZoneChangeReplSpec::LinkedOpponentGraveyardExile(lower_linked_exile_pair(
                ability,
                handler,
                HANDLER_LINKED_OPPONENT_GRAVEYARD_EXILE_V1,
                &[
                    CAP_DEST_REPLACEMENT,
                    CAP_LINKED_OPP_GY_EXILE,
                    CAP_LINKED_EXILE_PAIR,
                ],
            )?)
        }
        HANDLER_NONCAST_CREATURE_ENTRY_EXILE_V1 => {
            W8ZoneChangeReplSpec::NoncastCreatureEntryExile(lower_noncast_creature_exile_v1(
                ability, handler,
            )?)
        }
        _ => return Ok(None),
    };

    Ok(Some(spec))
}

pub fn is_supported_handler_id(handler_id: &str) -> bool {
    matches!(
        handler_id,
        HANDLER_GRAVEYARD_EXILE_V1
            | HANDLER_GRAVEYARD_EXILE_TOKEN_TRIGGER_V1
            | HANDLER_GRAVEYARD_EXILE_CREATE_TOKEN_V1
            | HANDLER_STATIC_SOURCE_DAMAGE_DEATH_EXILE_V1
            | HANDLER_EXTERNAL_ENTRY_TAPPED_V1
            | HANDLER_EXTERNAL_ENTRY_STATE_V2
            | HANDLER_ENTRY_STATE_V1
            | HANDLER_EXTERNAL_ENTRY_COUNTER_V1
            | HANDLER_EXTERNAL_CHOSEN_SUBTYPE_ENTRY_COUNTER_V2
            | HANDLER_EXTERNAL_NONTOKEN_ENTRY_COUNTER_V3
            | HANDLER_EXTERNAL_NONTOKEN_DEATH_COUNT_ENTRY_COUNTER_V4
            | HANDLER_EXTERNAL_SUBTYPE_COUNT_ENTRY_COUNTER_V5
            | HANDLER_DESTINATION_V1
            | HANDLER_EFFECT_DISCARD_LIBRARY_TOP_V1
            | HANDLER_LINKED_OPPONENT_DEATH_EXILE_LIFE_V1
            | HANDLER_LINKED_OPPONENT_GRAVEYARD_EXILE_V1
            | HANDLER_NONCAST_CREATURE_ENTRY_EXILE_V1
    )
}

// ---------------------------------------------------------------------------
// Per-handler lowerers
// ---------------------------------------------------------------------------

fn lower_graveyard_exile_v1(
    ability: &AbilityIR,
    handler: &Map<String, Value>,
) -> LoweringResult<GraveyardExileSpec> {
    require_capabilities(
        ability,
        HANDLER_GRAVEYARD_EXILE_V1,
        &[CAP_DEST_REPLACEMENT, CAP_QUALIFIED_GY_EXILE],
    )?;
    check_exact_keys(handler, GY_EXILE_KEYS, HANDLER_GRAVEYARD_EXILE_V1)?;
    require_version_one(&handler["schema_version"], HANDLER_GRAVEYARD_EXILE_V1)?;
    let destination = parse_exile_zone(&handler["destination"], HANDLER_GRAVEYARD_EXILE_V1)?;
    let scope = parse_subject_scope(&handler["subject"], HANDLER_GRAVEYARD_EXILE_V1)?;
    Ok(GraveyardExileSpec { scope, destination })
}

fn lower_gy_exile_token_trigger_v1(
    ability: &AbilityIR,
    handler: &Map<String, Value>,
) -> LoweringResult<GraveyardExileTokenTriggerSpec> {
    require_capabilities(
        ability,
        HANDLER_GRAVEYARD_EXILE_TOKEN_TRIGGER_V1,
        &[
            CAP_DEST_REPLACEMENT,
            CAP_QUALIFIED_GY_EXILE,
            CAP_QUALIFIED_EXILE_TOKEN_TRIGGER,
            CAP_TOKEN_CREATION_FIXED,
            CAP_TRIGGER_APNAP,
            CAP_TRIGGER_REFLEXIVE_FIXED,
        ],
    )?;
    check_exact_keys(
        handler,
        GY_EXILE_TOKEN_TRIGGER_KEYS,
        HANDLER_GRAVEYARD_EXILE_TOKEN_TRIGGER_V1,
    )?;
    require_version_one(
        &handler["schema_version"],
        HANDLER_GRAVEYARD_EXILE_TOKEN_TRIGGER_V1,
    )?;
    let destination =
        parse_exile_zone(&handler["destination"], HANDLER_GRAVEYARD_EXILE_TOKEN_TRIGGER_V1)?;
    let scope = parse_subject_scope(&handler["subject"], HANDLER_GRAVEYARD_EXILE_TOKEN_TRIGGER_V1)?;

    let cons = handler["token_consequence"].as_object().ok_or_else(|| {
        LoweringError::native("graveyard-exile-token-trigger.v1 token_consequence must be object")
    })?;
    check_exact_keys(
        cons,
        TOKEN_CONSEQUENCE_KEYS,
        "graveyard-exile-token-trigger.v1 token_consequence",
    )?;
    require_version_one(
        &cons["schema_version"],
        "graveyard-exile-token-trigger.v1 token_consequence",
    )?;
    if exact_str(&cons["kind"], "token_consequence.kind")? != "reflexive_trigger_program" {
        return Err(LoweringError::native(
            "token_consequence.kind must be \"reflexive_trigger_program\"",
        ));
    }
    if !cons["target_schema"].is_null() {
        return Err(LoweringError::native(
            "token_consequence.target_schema must be null",
        ));
    }
    let mechanics = exact_str_list(&cons["mechanic_ids"], "token_consequence.mechanic_ids")?;
    if mechanics != ["cr-111-tokens"] {
        return Err(LoweringError::native(
            "token_consequence.mechanic_ids must be [\"cr-111-tokens\"]",
        ));
    }
    let raw_effects = cons["effects"].as_array().ok_or_else(|| {
        LoweringError::native("token_consequence.effects must be a non-empty array")
    })?;
    if raw_effects.is_empty() {
        return Err(LoweringError::native(
            "token_consequence.effects cannot be empty",
        ));
    }
    let mut effects = Vec::with_capacity(raw_effects.len());
    for eff in raw_effects {
        effects.push(parse_create_token_effect(eff, "token_consequence.effects")?);
    }
    Ok(GraveyardExileTokenTriggerSpec {
        scope,
        destination,
        effects,
    })
}

fn lower_gy_exile_create_token_v1(
    ability: &AbilityIR,
    handler: &Map<String, Value>,
) -> LoweringResult<GraveyardExileCreateTokenSpec> {
    require_capabilities(
        ability,
        HANDLER_GRAVEYARD_EXILE_CREATE_TOKEN_V1,
        &[
            CAP_DEST_REPLACEMENT,
            CAP_QUALIFIED_GY_EXILE,
            CAP_TOKEN_CREATION_FIXED,
            CAP_KALITAS_DIES_ZOMBIE,
        ],
    )?;
    check_exact_keys(
        handler,
        GY_EXILE_CREATE_TOKEN_KEYS,
        HANDLER_GRAVEYARD_EXILE_CREATE_TOKEN_V1,
    )?;
    require_version_one(
        &handler["schema_version"],
        HANDLER_GRAVEYARD_EXILE_CREATE_TOKEN_V1,
    )?;
    let destination =
        parse_exile_zone(&handler["destination"], HANDLER_GRAVEYARD_EXILE_CREATE_TOKEN_V1)?;
    let scope = parse_subject_scope(&handler["subject"], HANDLER_GRAVEYARD_EXILE_CREATE_TOKEN_V1)?;
    let creation = parse_create_token_effect(
        &handler["creation"],
        "graveyard-exile-create-token.v1 creation",
    )?;
    Ok(GraveyardExileCreateTokenSpec {
        scope,
        destination,
        creation,
    })
}

fn lower_source_dmg_death_exile_v1(
    ability: &AbilityIR,
    handler: &Map<String, Value>,
) -> LoweringResult<SourceDamageDeathExileSpec> {
    require_capabilities(
        ability,
        HANDLER_STATIC_SOURCE_DAMAGE_DEATH_EXILE_V1,
        &[
            CAP_SOURCE_DMG_DEATH_HISTORY,
            CAP_DEST_REPLACEMENT,
            CAP_STATIC_SOURCE_DMG_DEATH_EXILE,
        ],
    )?;
    check_exact_keys(
        handler,
        SOURCE_DMG_DEATH_EXILE_KEYS,
        HANDLER_STATIC_SOURCE_DAMAGE_DEATH_EXILE_V1,
    )?;
    require_version_one(
        &handler["schema_version"],
        HANDLER_STATIC_SOURCE_DAMAGE_DEATH_EXILE_V1,
    )?;
    let destination = parse_exile_zone(
        &handler["destination"],
        HANDLER_STATIC_SOURCE_DAMAGE_DEATH_EXILE_V1,
    )?;
    let dealer_scope = match exact_str(
        &handler["dealer_scope"],
        "static-source-damage-death-exile.v1 dealer_scope",
    )? {
        "self" => DamageDealerScope::SelfSource,
        "enchanted_creature" => DamageDealerScope::EnchantedCreature,
        other => {
            return Err(LoweringError::native(format!(
                "unsupported static-source-damage-death-exile.v1 dealer_scope: {other:?}"
            )));
        }
    };
    Ok(SourceDamageDeathExileSpec {
        dealer_scope,
        destination,
    })
}

fn lower_external_entry_tapped_v1(
    ability: &AbilityIR,
    handler: &Map<String, Value>,
) -> LoweringResult<ExternalEntryTappedSpec> {
    require_capabilities(
        ability,
        HANDLER_EXTERNAL_ENTRY_TAPPED_V1,
        &[CAP_ENTRY_TAPPED_EXTERNAL],
    )?;
    check_exact_keys(
        handler,
        EXTERNAL_ENTRY_TAPPED_KEYS,
        HANDLER_EXTERNAL_ENTRY_TAPPED_V1,
    )?;
    require_version_one(&handler["schema_version"], HANDLER_EXTERNAL_ENTRY_TAPPED_V1)?;
    let source_relation = parse_entry_source_relation(
        &handler["source_relation"],
        HANDLER_EXTERNAL_ENTRY_TAPPED_V1,
    )?;
    let raw_types = exact_str_list(&handler["types_any"], "external-entry-tapped.v1 types_any")?;
    let mut types_any = Vec::with_capacity(raw_types.len());
    for raw in raw_types {
        types_any.push(parse_card_type(raw)?);
    }
    Ok(ExternalEntryTappedSpec {
        source_relation,
        types_any,
    })
}

fn lower_external_entry_state_v2(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Map<String, Value>,
) -> LoweringResult<ExternalEntryStateV2Spec> {
    require_capabilities(
        ability,
        HANDLER_EXTERNAL_ENTRY_STATE_V2,
        &[CAP_ENTRY_TAPPED_QUALIFIED_EXTERNAL],
    )?;
    check_exact_keys(
        handler,
        EXTERNAL_ENTRY_STATE_V2_KEYS,
        HANDLER_EXTERNAL_ENTRY_STATE_V2,
    )?;
    if exact_u64(&handler["schema_version"], HANDLER_EXTERNAL_ENTRY_STATE_V2)? != 2 {
        return Err(LoweringError::native(
            "external-entry-state.v2 requires schema_version=2",
        ));
    }
    let source_relation = parse_entry_source_relation(
        &handler["source_relation"],
        HANDLER_EXTERNAL_ENTRY_STATE_V2,
    )?;
    let source_tapped = if handler["source_tapped"].is_null() {
        None
    } else {
        Some(exact_bool(
            &handler["source_tapped"],
            "external-entry-state.v2 source_tapped",
        )?)
    };
    let tapped = exact_bool(&handler["tapped"], "external-entry-state.v2 tapped")?;
    let exclude_source = exact_bool(
        &handler["exclude_source"],
        "external-entry-state.v2 exclude_source",
    )?;
    let raw_queries = handler["subject_queries"].as_array().ok_or_else(|| {
        LoweringError::native("external-entry-state.v2 subject_queries must be an array")
    })?;
    if raw_queries.is_empty() {
        return Err(LoweringError::native(
            "external-entry-state.v2 subject_queries cannot be empty",
        ));
    }
    let mut subject_queries = Vec::with_capacity(raw_queries.len());
    for raw in raw_queries {
        let pred = lower_object_predicate_ext(
            raw,
            Some(&[Zone::Battlefield]),
            Some(source_relation.to_controller_relation()),
            Some(exclude_source),
            ctx.schema_version,
            false,
            false,
            false,
        )?;
        subject_queries.push(pred);
    }
    Ok(ExternalEntryStateV2Spec {
        source_relation,
        source_tapped,
        tapped,
        exclude_source,
        subject_queries,
    })
}

fn lower_entry_state_v1(
    ability: &AbilityIR,
    handler: &Map<String, Value>,
) -> LoweringResult<EntryStateSpec> {
    require_capabilities(ability, HANDLER_ENTRY_STATE_V1, &[CAP_ENTRY_TAPPED_STATE])?;
    check_exact_keys(handler, ENTRY_STATE_V1_KEYS, HANDLER_ENTRY_STATE_V1)?;
    require_version_one(&handler["schema_version"], HANDLER_ENTRY_STATE_V1)?;
    let source_relation =
        parse_entry_source_relation(&handler["source_relation"], HANDLER_ENTRY_STATE_V1)?;

    let cond = handler["condition"].as_object().ok_or_else(|| {
        LoweringError::native("entry-state.v1 condition must be a JSON object")
    })?;
    check_exact_keys(cond, ENTRY_STATE_CONDITION_KEYS, "entry-state.v1 condition")?;
    let controlled_basic_types_any = exact_str_list(
        &cond["controlled_basic_types_any"],
        "entry-state.v1 condition.controlled_basic_types_any",
    )?
    .into_iter()
    .map(str::to_string)
    .collect();
    let minimum_opponents = if cond["minimum_opponents"].is_null() {
        None
    } else {
        Some(exact_u32(
            &cond["minimum_opponents"],
            "entry-state.v1 condition.minimum_opponents",
        )?)
    };

    let inst = handler["instruction"].as_object().ok_or_else(|| {
        LoweringError::native("entry-state.v1 instruction must be a JSON object")
    })?;
    check_exact_keys(
        inst,
        ENTRY_STATE_INSTRUCTION_KEYS,
        "entry-state.v1 instruction",
    )?;
    let tapped = exact_bool(&inst["tapped"], "entry-state.v1 instruction.tapped")?;
    let optional_life = exact_u32(
        &inst["optional_life"],
        "entry-state.v1 instruction.optional_life",
    )?;

    let subj = handler["subject"].as_object().ok_or_else(|| {
        LoweringError::native("entry-state.v1 subject must be a JSON object")
    })?;
    check_exact_keys(subj, ENTRY_STATE_SUBJECT_KEYS, "entry-state.v1 subject")?;
    let raw_types = exact_str_list(&subj["types_all"], "entry-state.v1 subject.types_all")?;
    let mut types_all = Vec::with_capacity(raw_types.len());
    for raw in raw_types {
        types_all.push(parse_card_type(raw)?);
    }

    Ok(EntryStateSpec {
        source_relation,
        types_all,
        controlled_basic_types_any,
        minimum_opponents,
        tapped,
        optional_life,
    })
}

fn lower_external_entry_counter(
    ability: &AbilityIR,
    handler: &Map<String, Value>,
    handler_id: &str,
    expected_version: u64,
    variant: ExternalEntryCounterVariant,
    required_caps: &[&str],
) -> LoweringResult<ExternalEntryCounterSpec> {
    require_capabilities(ability, handler_id, required_caps)?;
    check_exact_keys(handler, EXTERNAL_ENTRY_COUNTER_KEYS, handler_id)?;
    if exact_u64(&handler["schema_version"], handler_id)? != expected_version {
        return Err(LoweringError::native(format!(
            "{handler_id} requires schema_version={expected_version}"
        )));
    }
    let body = handler["entry_counter"].as_object().ok_or_else(|| {
        LoweringError::native(format!("{handler_id} entry_counter must be a JSON object"))
    })?;
    check_exact_keys(body, ENTRY_COUNTER_BODY_KEYS, handler_id)?;
    let body_schema_version = exact_u32(&body["schema_version"], "entry_counter.schema_version")?;
    if !(1..=4).contains(&body_schema_version) {
        return Err(LoweringError::native(format!(
            "{handler_id} unsupported entry_counter.schema_version={body_schema_version}"
        )));
    }
    let add_mutant = exact_bool(&body["add_mutant"], "entry_counter.add_mutant")?;
    let amount_source = match exact_str(&body["amount_source"], "entry_counter.amount_source")? {
        "fixed_one" => EntryCounterAmountSource::FixedOne,
        "fixed_two" => EntryCounterAmountSource::FixedTwo,
        "fixed_one_loyalty" => EntryCounterAmountSource::FixedOneLoyalty,
        "source_power" => EntryCounterAmountSource::SourcePower,
        "source_toughness" => EntryCounterAmountSource::SourceToughness,
        "source_plus_one_counters" => EntryCounterAmountSource::SourcePlusOneCounters,
        "controller_creature_deaths_this_turn" => {
            EntryCounterAmountSource::ControllerCreatureDeathsThisTurn
        }
        "controlled_subtype_already_present" => {
            EntryCounterAmountSource::ControlledSubtypeAlreadyPresent
        }
        other => {
            return Err(LoweringError::native(format!(
                "{handler_id} unsupported entry_counter.amount_source: {other:?}"
            )));
        }
    };
    let required_subtype = parse_optional_nonempty_str(
        &body["required_subtype"],
        "entry_counter.required_subtype",
    )?;
    let excluded_subtype = parse_optional_nonempty_str(
        &body["excluded_subtype"],
        "entry_counter.excluded_subtype",
    )?;
    Ok(ExternalEntryCounterSpec {
        variant,
        body_schema_version,
        add_mutant,
        amount_source,
        required_subtype,
        excluded_subtype,
    })
}

fn lower_destination_v1(
    ability: &AbilityIR,
    handler: &Map<String, Value>,
) -> LoweringResult<DestinationReplacementSpec> {
    require_capabilities(ability, HANDLER_DESTINATION_V1, &[CAP_DEST_REPLACEMENT])?;
    check_exact_keys(handler, DESTINATION_V1_KEYS, HANDLER_DESTINATION_V1)?;
    require_version_one(&handler["schema_version"], HANDLER_DESTINATION_V1)?;

    let to_destination = parse_zone(&handler["destination"], "destination.v1 destination")?;
    let cond = handler["condition"].as_object().ok_or_else(|| {
        LoweringError::native("destination.v1 condition must be a JSON object")
    })?;
    check_exact_keys(cond, DESTINATION_CONDITION_KEYS, "destination.v1 condition")?;
    let from_destination = parse_zone(&cond["destination"], "destination.v1 condition.destination")?;
    let object_kind = match exact_str(&cond["object_kind"], "destination.v1 condition.object_kind")? {
        "card" => DestinationObjectKind::Card,
        "permanent" => DestinationObjectKind::Permanent,
        "token" => DestinationObjectKind::Token,
        "card_or_token" => DestinationObjectKind::CardOrToken,
        other => {
            return Err(LoweringError::native(format!(
                "unsupported destination.v1 object_kind: {other:?}"
            )));
        }
    };
    let owner_relation = match exact_str(
        &cond["owner_relation"],
        "destination.v1 condition.owner_relation",
    )? {
        "any" => DestinationOwnerRelation::Any,
        "controller" => DestinationOwnerRelation::Controller,
        "opponent" => DestinationOwnerRelation::Opponent,
        other => {
            return Err(LoweringError::native(format!(
                "unsupported destination.v1 owner_relation: {other:?}"
            )));
        }
    };

    let raw_counters = handler["counters"].as_object().ok_or_else(|| {
        LoweringError::native("destination.v1 counters must be a JSON object")
    })?;
    let mut counters = BTreeMap::new();
    for (name, count_val) in raw_counters {
        let trimmed = name.trim();
        if trimmed.is_empty() {
            return Err(LoweringError::native(
                "destination.v1 counter name cannot be empty",
            ));
        }
        let count = exact_u32(count_val, "destination.v1 counter count")?;
        if count == 0 {
            return Err(LoweringError::native(
                "destination.v1 counter count must be >= 1",
            ));
        }
        counters.insert(trimmed.to_ascii_lowercase(), count);
    }

    Ok(DestinationReplacementSpec {
        from_destination,
        to_destination,
        object_kind,
        owner_relation,
        counters,
    })
}

fn lower_effect_discard_library_top_v1(
    ability: &AbilityIR,
    handler: &Map<String, Value>,
) -> LoweringResult<()> {
    require_capabilities(
        ability,
        HANDLER_EFFECT_DISCARD_LIBRARY_TOP_V1,
        &[CAP_DEST_REPLACEMENT, CAP_EFFECT_DISCARD_LIBRARY_TOP],
    )?;
    check_exact_keys(
        handler,
        EFFECT_DISCARD_LIBRARY_TOP_KEYS,
        HANDLER_EFFECT_DISCARD_LIBRARY_TOP_V1,
    )?;
    require_version_one(
        &handler["schema_version"],
        HANDLER_EFFECT_DISCARD_LIBRARY_TOP_V1,
    )?;
    Ok(())
}

fn lower_linked_exile_pair(
    ability: &AbilityIR,
    handler: &Map<String, Value>,
    handler_id: &str,
    required_caps: &[&str],
) -> LoweringResult<LinkedExilePairSpec> {
    require_capabilities(ability, handler_id, required_caps)?;
    check_exact_keys(handler, LINKED_EXILE_KEYS, handler_id)?;
    require_version_one(&handler["schema_version"], handler_id)?;
    let ability_pair = exact_nonempty_str(&handler["ability_pair"], handler_id)?;
    if !ability_pair.starts_with("ability-exile:") {
        return Err(LoweringError::native(format!(
            "{handler_id} ability_pair must start with \"ability-exile:\", got {ability_pair:?}"
        )));
    }
    Ok(LinkedExilePairSpec {
        ability_pair: ability_pair.to_string(),
    })
}

fn lower_noncast_creature_exile_v1(
    ability: &AbilityIR,
    handler: &Map<String, Value>,
) -> LoweringResult<NoncastCreatureEntryExileSpec> {
    require_capabilities(
        ability,
        HANDLER_NONCAST_CREATURE_ENTRY_EXILE_V1,
        &[CAP_DEST_REPLACEMENT, CAP_NONCAST_CREATURE_EXILE],
    )?;
    check_exact_keys(
        handler,
        NONCAST_EXILE_KEYS,
        HANDLER_NONCAST_CREATURE_ENTRY_EXILE_V1,
    )?;
    require_version_one(
        &handler["schema_version"],
        HANDLER_NONCAST_CREATURE_ENTRY_EXILE_V1,
    )?;
    let nontoken_only = exact_bool(
        &handler["nontoken_only"],
        "noncast-creature-entry-exile.v1 nontoken_only",
    )?;
    Ok(NoncastCreatureEntryExileSpec { nontoken_only })
}

// ---------------------------------------------------------------------------
// Shared strict validators & parsers
// ---------------------------------------------------------------------------

fn ensure_empty_ability_envelope(ability: &AbilityIR, handler_id: &str) -> LoweringResult<()> {
    if !ability.effects.is_empty()
        || ability.destination.is_some()
        || ability.event_condition.is_some()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.trigger_limit.is_some()
    {
        return Err(LoweringError::native(format!(
            "{handler_id} cannot carry outer effects, destination, event_condition, target_schema, cost_schema, or trigger_limit"
        )));
    }
    Ok(())
}

fn require_capabilities(
    ability: &AbilityIR,
    handler_id: &str,
    required: &[&str],
) -> LoweringResult<()> {
    for cap in required {
        if !ability.has_capability(cap) {
            return Err(LoweringError::native(format!(
                "{handler_id} missing required capability {cap:?}"
            )));
        }
    }
    Ok(())
}

fn check_exact_keys(map: &Map<String, Value>, expected: &[&str], label: &str) -> LoweringResult<()> {
    let val = Value::Object(map.clone());
    has_exact_keys(&val, expected, label)?;
    Ok(())
}

fn parse_exile_zone(value: &Value, label: &str) -> LoweringResult<Zone> {
    let z = parse_zone(value, label)?;
    if z != Zone::Exile {
        return Err(LoweringError::native(format!(
            "{label} destination must be \"exile\", got {z:?}"
        )));
    }
    Ok(z)
}

fn parse_zone(value: &Value, label: &str) -> LoweringResult<Zone> {
    match exact_str(value, label)? {
        "battlefield" => Ok(Zone::Battlefield),
        "graveyard" => Ok(Zone::Graveyard),
        "exile" => Ok(Zone::Exile),
        "hand" => Ok(Zone::Hand),
        "library" => Ok(Zone::Library),
        "command" => Ok(Zone::Command),
        "stack" => Ok(Zone::Stack),
        other => Err(LoweringError::native(format!(
            "{label} unsupported zone: {other:?}"
        ))),
    }
}

fn parse_subject_scope(value: &Value, label: &str) -> LoweringResult<GraveyardExileScope> {
    let subj = value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} subject must be a JSON object")))?;
    check_exact_keys(subj, SUBJECT_SCOPE_KEYS, label)?;
    require_version_one(&subj["schema_version"], label)?;
    match exact_str(&subj["scope"], label)? {
        "card_or_token" => Ok(GraveyardExileScope::CardOrToken),
        "permanent" => Ok(GraveyardExileScope::Permanent),
        "instant_or_sorcery_card" => Ok(GraveyardExileScope::InstantOrSorceryCard),
        "opponent_card" => Ok(GraveyardExileScope::OpponentCard),
        "opponent_creature_card" => Ok(GraveyardExileScope::OpponentCreatureCard),
        "opponent_controlled_creature" => Ok(GraveyardExileScope::OpponentControlledCreature),
        "opponent_controlled_nontoken_creature" => {
            Ok(GraveyardExileScope::OpponentControlledNontokenCreature)
        }
        "source_dies" => Ok(GraveyardExileScope::SourceDies),
        other => Err(LoweringError::native(format!(
            "{label} unsupported subject.scope: {other:?}"
        ))),
    }
}

fn parse_entry_source_relation(value: &Value, label: &str) -> LoweringResult<EntrySourceRelation> {
    match exact_str(value, label)? {
        "all" => Ok(EntrySourceRelation::All),
        "opponents" => Ok(EntrySourceRelation::Opponents),
        "controller" => Ok(EntrySourceRelation::Controller),
        other => Err(LoweringError::native(format!(
            "{label} unsupported source_relation: {other:?}"
        ))),
    }
}

fn parse_create_token_effect(value: &Value, label: &str) -> LoweringResult<CreateTokenEffectSpec> {
    let obj = value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))?;
    check_exact_keys(obj, CREATE_TOKEN_KEYS, label)?;
    if exact_str(&obj["op"], label)? != "create_token" {
        return Err(LoweringError::native(format!(
            "{label} op must be \"create_token\""
        )));
    }
    let name = exact_nonempty_str(&obj["name"], label)?.to_string();
    let controller = exact_nonempty_str(&obj["controller"], label)?.to_string();
    let quantity = exact_u32(&obj["quantity"], label)?;
    if quantity == 0 {
        return Err(LoweringError::native(format!(
            "{label} quantity must be >= 1"
        )));
    }
    let ch = obj["characteristics"]
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} characteristics must be object")))?;
    check_exact_keys(ch, TOKEN_CHAR_KEYS, label)?;
    let colors = exact_str_list(&ch["colors"], label)?
        .into_iter()
        .map(str::to_string)
        .collect();
    let literal_token_name_version = exact_u32(&ch["literal_token_name_version"], label)?;
    if literal_token_name_version != 1 {
        return Err(LoweringError::native(format!(
            "{label} literal_token_name_version must be 1"
        )));
    }
    let power = exact_nonempty_str(&ch["power"], label)?.to_string();
    let toughness = exact_nonempty_str(&ch["toughness"], label)?.to_string();
    let type_line = exact_nonempty_str(&ch["type_line"], label)?.to_string();
    Ok(CreateTokenEffectSpec {
        name,
        controller,
        quantity,
        characteristics: TokenCharacteristicsSpec {
            colors,
            literal_token_name_version,
            power,
            toughness,
            type_line,
        },
    })
}

fn parse_optional_nonempty_str(value: &Value, label: &str) -> LoweringResult<Option<String>> {
    if value.is_null() {
        return Ok(None);
    }
    Ok(Some(exact_nonempty_str(value, label)?.to_string()))
}

// ---------------------------------------------------------------------------
// Focused unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::lowering::input::{CardProgram, CardRecord};
    use serde_json::json;

    fn test_record() -> CardRecord {
        CardRecord::default()
    }

    fn test_program() -> CardProgram {
        CardProgram::default()
    }

    fn mk_ability(handler: Value, caps: &[&str]) -> AbilityIR {
        AbilityIR {
            event: EVENT_ZONE_CHANGE.to_string(),
            active_zone: ACTIVE_ZONE_BATTLEFIELD.to_string(),
            handlers: vec![handler],
            capability_dependencies: caps.iter().map(|c| (*c).to_string()).collect(),
            ..AbilityIR::default()
        }
    }

    #[test]
    fn rest_in_peace_lowers_and_gates_on_v6() {
        let record = test_record();
        let program = test_program();
        let ability = mk_ability(
            json!({
                "handler_id": HANDLER_GRAVEYARD_EXILE_V1,
                "event": "zone.change",
                "schema_version": 1,
                "destination": "exile",
                "subject": {
                    "schema_version": 1,
                    "scope": "card_or_token"
                }
            }),
            &[CAP_DEST_REPLACEMENT, CAP_QUALIFIED_GY_EXILE],
        );

        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        assert!(try_lower_w8_zone_change_repl(&ctx_v5, &ability).is_err());

        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let spec = try_lower_w8_zone_change_repl(&ctx_v6, &ability)
            .expect("v6 should lower")
            .expect("should match");
        assert_eq!(
            spec,
            W8ZoneChangeReplSpec::GraveyardExile(GraveyardExileSpec {
                scope: GraveyardExileScope::CardOrToken,
                destination: Zone::Exile,
            })
        );
    }

    #[test]
    fn head_of_the_hunt_lowers_token_trigger_and_rejects_missing_cap() {
        let record = test_record();
        let program = test_program();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let handler = json!({
            "handler_id": HANDLER_GRAVEYARD_EXILE_TOKEN_TRIGGER_V1,
            "event": "zone.change",
            "schema_version": 1,
            "destination": "exile",
            "subject": {
                "schema_version": 1,
                "scope": "opponent_controlled_creature"
            },
            "token_consequence": {
                "kind": "reflexive_trigger_program",
                "schema_version": 1,
                "mechanic_ids": ["cr-111-tokens"],
                "target_schema": null,
                "effects": [{
                    "op": "create_token",
                    "name": "Wolf Token",
                    "controller": "$controller",
                    "quantity": 1,
                    "characteristics": {
                        "colors": ["G"],
                        "literal_token_name_version": 1,
                        "power": "2",
                        "toughness": "2",
                        "type_line": "Token Creature — Wolf"
                    }
                }]
            }
        });

        let ok_ability = mk_ability(
            handler.clone(),
            &[
                CAP_DEST_REPLACEMENT,
                CAP_QUALIFIED_GY_EXILE,
                CAP_QUALIFIED_EXILE_TOKEN_TRIGGER,
                CAP_TOKEN_CREATION_FIXED,
                CAP_TRIGGER_APNAP,
                CAP_TRIGGER_REFLEXIVE_FIXED,
            ],
        );
        let spec = try_lower_w8_zone_change_repl(&ctx_v6, &ok_ability)
            .expect("should lower")
            .expect("should match");
        match spec {
            W8ZoneChangeReplSpec::GraveyardExileTokenTrigger(s) => {
                assert_eq!(s.scope, GraveyardExileScope::OpponentControlledCreature);
                assert_eq!(s.effects.len(), 1);
                assert_eq!(s.effects[0].name, "Wolf Token");
            }
            other => panic!("unexpected spec: {other:?}"),
        }

        let bad_ability = mk_ability(handler, &[CAP_DEST_REPLACEMENT, CAP_QUALIFIED_GY_EXILE]);
        assert!(try_lower_w8_zone_change_repl(&ctx_v6, &bad_ability).is_err());
    }

    #[test]
    fn spelunking_lowers_entry_state_and_rejects_extra_key() {
        let record = test_record();
        let program = test_program();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ability = mk_ability(
            json!({
                "handler_id": HANDLER_ENTRY_STATE_V1,
                "event": "zone.change",
                "schema_version": 1,
                "source_relation": "controller",
                "subject": { "types_all": ["land"] },
                "condition": {
                    "controlled_basic_types_any": [],
                    "minimum_opponents": null
                },
                "instruction": {
                    "tapped": false,
                    "optional_life": 0
                }
            }),
            &[CAP_ENTRY_TAPPED_STATE],
        );

        let spec = try_lower_w8_zone_change_repl(&ctx_v6, &ability)
            .expect("should lower")
            .expect("should match");
        match spec {
            W8ZoneChangeReplSpec::EntryState(s) => {
                assert_eq!(s.source_relation, EntrySourceRelation::Controller);
                assert_eq!(s.types_all, vec![CardType::Land]);
                assert!(!s.tapped);
                assert_eq!(s.optional_life, 0);
            }
            other => panic!("unexpected spec: {other:?}"),
        }

        let extra_key_ability = mk_ability(
            json!({
                "handler_id": HANDLER_ENTRY_STATE_V1,
                "event": "zone.change",
                "schema_version": 1,
                "source_relation": "controller",
                "subject": { "types_all": ["land"] },
                "condition": {
                    "controlled_basic_types_any": [],
                    "minimum_opponents": null
                },
                "instruction": {
                    "tapped": false,
                    "optional_life": 0
                },
                "extra": true
            }),
            &[CAP_ENTRY_TAPPED_STATE],
        );
        assert!(try_lower_w8_zone_change_repl(&ctx_v6, &extra_key_ability).is_err());
    }

    #[test]
    fn thalia_heretic_cathar_lowers_external_entry_state_v2() {
        let record = test_record();
        let program = test_program();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ability = mk_ability(
            json!({
                "handler_id": HANDLER_EXTERNAL_ENTRY_STATE_V2,
                "event": "zone.change",
                "schema_version": 2,
                "source_relation": "opponents",
                "source_tapped": null,
                "tapped": true,
                "exclude_source": false,
                "subject_queries": [
                    {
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
                        "zones": ["battlefield"]
                    }
                ]
            }),
            &[CAP_ENTRY_TAPPED_QUALIFIED_EXTERNAL],
        );

        let spec = try_lower_w8_zone_change_repl(&ctx_v6, &ability)
            .expect("should lower")
            .expect("should match");
        match spec {
            W8ZoneChangeReplSpec::ExternalEntryStateV2(s) => {
                assert_eq!(s.source_relation, EntrySourceRelation::Opponents);
                assert_eq!(s.source_tapped, None);
                assert!(s.tapped);
                assert!(!s.exclude_source);
                assert_eq!(s.subject_queries.len(), 1);
            }
            other => panic!("unexpected spec: {other:?}"),
        }
    }

    #[test]
    fn giada_and_dauthi_enforce_strict_invariants() {
        let record = test_record();
        let program = test_program();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);

        let giada_bad = mk_ability(
            json!({
                "handler_id": HANDLER_EXTERNAL_SUBTYPE_COUNT_ENTRY_COUNTER_V5,
                "event": "zone.change",
                "schema_version": 5,
                "entry_counter": {
                    "schema_version": 1,
                    "add_mutant": false,
                    "amount_source": "controlled_subtype_already_present",
                    "required_subtype": null,
                    "excluded_subtype": null
                }
            }),
            &[
                CAP_COUNTER_QTY_REPLACEMENT,
                CAP_COUNTER_EXTERNAL_ENTRY,
                CAP_COUNTER_SUBTYPE_COUNT,
                CAP_PUBLIC_STATE_PREDICATE,
            ],
        );
        assert!(try_lower_w8_zone_change_repl(&ctx_v6, &giada_bad).is_err());

        let dauthi_ok = mk_ability(
            json!({
                "handler_id": HANDLER_DESTINATION_V1,
                "event": "zone.change",
                "schema_version": 1,
                "destination": "exile",
                "condition": {
                    "destination": "graveyard",
                    "object_kind": "card",
                    "owner_relation": "opponent"
                },
                "counters": { "void": 1 }
            }),
            &[CAP_DEST_REPLACEMENT],
        );
        let spec = try_lower_w8_zone_change_repl(&ctx_v6, &dauthi_ok)
            .expect("should lower")
            .expect("should match");
        match spec {
            W8ZoneChangeReplSpec::DestinationReplacement(s) => {
                assert_eq!(s.from_destination, Zone::Graveyard);
                assert_eq!(s.to_destination, Zone::Exile);
                assert_eq!(s.counters.get("void"), Some(&1));
            }
            other => panic!("unexpected spec: {other:?}"),
        }
    }
}
