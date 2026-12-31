//! W8_HOOKLIST:
//!   In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!     mod w8_scalar_amounts;
//!   In `rust/rules-runtime/src/game/lowering/quantities.rs`:
//!     - Inside `lower_scalar_amount` (currently returns
//!       `LoweringError::native("unsupported scalar amount origin or authority")` at line ~1158):
//!         if crate::lowering::w8_scalar_amounts::is_w8_scalar_amount(map) {
//!             let _spec = crate::lowering::w8_scalar_amounts::lower_w8_scalar_amount(
//!                 raw,
//!                 map,
//!                 schema_version,
//!             )?;
//!             // Wire `W8ScalarAmountSpec` -> `AmountExpr` once `artifacts/quantity.rs`
//!             // and runtime evaluation add the corresponding `BoundAmountRef` / `QueryDomain`
//!             // variants for these 12 closed origins.
//!         }
//!   Downstream `artifacts/quantity.rs` + runtime evaluation follow-ups:
//!     - `CommittedEventAmount` -> event-captured scalar amount (e.g. damage dealt, life lost)
//!     - `TargetCharacteristic` -> target object effective stat / mana value (current or departure)
//!     - `EventObjectCharacteristic` -> triggering event object stat (current or departure)
//!     - `CastManaColorCount` -> distinct mana colors spent to cast the spell (converge)
//!     - `TargetPlayerHandCount` -> target player's current hand size
//!     - `ControllerCommanderCastCount` -> times controller cast their commander from command zone
//!     - `TargetCreaturePower` -> target creature's effective power (v16)
//!     - `ControllerSpeed` -> controller's current speed (Aetherdrift)
//!     - `TargetGraveyardManaValue` -> targeted graveyard card's mana value (v15)
//!     - `SourceCounterKindCount` -> distinct counter kinds on source (v18)
//!     - `SourceTotalCounterCount` -> total number of counters on source (v21)
//!     - `TargetOpponentHandExcess` -> max(0, target opponent hand count - controller hand count) (v22)
//!
//! Wave 8E additive zero-compile submodule for the closed set of 12 unsupported
//! `scalar_effect_amount` origins reported as
//! `"unsupported scalar amount origin or authority"` in `np_project_v6_wave7_final/results.jsonl`.
//!
//! Corpus scope (`np_project_v6_wave7_final/results.jsonl` + `corpus_enriched_jsonl`):
//! - 127 commander-legal cards (138 total `scalar_effect_amount` nodes; 136 unsupported nodes
//!   covered by this module + 2 already-supported `source_characteristic` sv=1 nodes on
//!   *Jyoti, Moag Ancient*).
//! - Breakdown by `(origin, schema_version)`:
//!   * `("committed_event_amount", 1)`: 70 (*Mourning Thrull*, *Marina Vendrell's Grimoire*, *Falcon and Redwing*)
//!   * `("target_characteristic", 1)`: 23 (*Aura Mutation*, *Vendetta*, *Infernal Reckoning*, *Fateful Handoff*, *Divine Offering*)
//!   * `("event_object_characteristic", 1)`: 15 (*South Wind Avatar*, *Wolverine Riders*, *Dying Wish*)
//!   * `("cast_mana_color_count", 6)`: 6 (*Unified Front*, *Painful Truths*, *Brilliant Spectrum*)
//!   * `("target_player_hand_count", 4)`: 6 (*Runeflare Trap*, *Gerrard Capashen*, *Sudden Impact*)
//!   * `("controller_commander_cast_count", 1)`: 4 (*Jyoti, Moag Ancient*, *Jirina Kudro*, *Captain Vargus Wrath*)
//!   * `("target_creature_power", 16)`: 3 (*Wall of Reverence*, *Soul's Grace*, *Soul's Majesty*)
//!   * `("controller_speed", 1)`: 3 (*Momentum Breaker*, *The Speed Demon*)
//!   * `("target_graveyard_mana_value", 15)`: 3 (*Reanimate*, *Phyrexian Delver*, *Razor Hippogriff*)
//!   * `("source_characteristic", 18)`: 1 (*Blitzball Stadium* — distinct counter kinds on source)
//!   * `("source_characteristic", 21)`: 1 (*Twitching Doll* — total counters on source)
//!   * `("target_opponent_hand_excess", 22)`: 1 (*Balance of Power* — opponent hand excess over controller)
//!
//! Zero shortcuts, zero `todo!()`/`unimplemented!()`, zero card-name dispatch,
//! zero silent fallbacks, zero modifications to existing files.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::lowering::context::{
    LoweringError, LoweringResult, exact_i32, exact_str, exact_u32, is_version_one,
    exact_keys as has_exact_keys,};
use crate::lowering::quantities::amount_binding_id;
use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
use _np_rules_native::game::artifacts::quantity::{
    AmountArithmetic, AmountExpr, ObjectRead, PaidObjectCharacteristic, QueryDomain,
    QueryQuantity, QueryReduction, RoundingMode, TurnMetric, ZoneScope,
};

/// Minimum runtime artifact schema version required for all Wave 8E scalar amount origins.
pub(crate) const MIN_W8_SCALAR_AMOUNT_SCHEMA_VERSION: u16 = 6;

/// Exact required field set on Wave 8E `scalar_effect_amount` descriptors.
const SCALAR_KEYS: &[&str] = &[
    "binding_id",
    "characteristic",
    "coefficient",
    "history_fact",
    "kind",
    "origin",
    "schema_version",
];

fn parse_paid_characteristic(value: &Value) -> LoweringResult<PaidObjectCharacteristic> {
    match exact_str(value, "scalar_amount.characteristic")? {
        "power" => Ok(PaidObjectCharacteristic::Power),
        "toughness" => Ok(PaidObjectCharacteristic::Toughness),
        "mana_value" => Ok(PaidObjectCharacteristic::ManaValue),
        other => Err(LoweringError::native(format!(
            "unsupported scalar amount characteristic `{other}`"
        ))),
    }
}

fn parse_amount_arithmetic(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<Option<AmountArithmetic>> {
    if !map.contains_key("offset")
        && !map.contains_key("divide_round_down")
        && !map.contains_key("divide_round_up")
    {
        let coeff = &map["coefficient"];
        if is_version_one(coeff) {
            return Ok(None);
        }
        let multiplier = exact_i32(coeff, "coefficient")?;
        if schema_version < MIN_W8_SCALAR_AMOUNT_SCHEMA_VERSION {
            return Err(LoweringError::native(
                "amount arithmetic requires schema version 6+",
            ));
        }
        let arithmetic = AmountArithmetic {
            multiplier,
            offset: 0,
            divisor: None,
            rounding: None,
        };
        arithmetic
            .validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(Some(arithmetic));
    }

    let multiplier = match map.get("coefficient") {
        None | Some(Value::Null) => 1,
        Some(v) => exact_i32(v, "coefficient")?,
    };
    let offset = match map.get("offset") {
        None | Some(Value::Null) => 0,
        Some(v) => exact_i32(v, "amount.offset")?,
    };
    let round_down = match map.get("divide_round_down") {
        None | Some(Value::Null) => None,
        Some(v) => Some(exact_u32(v, "amount.divide_round_down")?),
    };
    let round_up = match map.get("divide_round_up") {
        None | Some(Value::Null) => None,
        Some(v) => Some(exact_u32(v, "amount.divide_round_up")?),
    };
    let (divisor, rounding) = match (round_down, round_up) {
        (None, None) => (None, None),
        (Some(d), None) => (Some(d), Some(RoundingMode::Down)),
        (None, Some(d)) => (Some(d), Some(RoundingMode::Up)),
        (Some(_), Some(_)) => {
            return Err(LoweringError::native(
                "amount cannot specify both divide_round_down and divide_round_up",
            ));
        }
    };
    let arithmetic = AmountArithmetic {
        multiplier,
        offset,
        divisor,
        rounding,
    };
    if arithmetic.is_identity() {
        return Ok(None);
    }
    if schema_version < MIN_W8_SCALAR_AMOUNT_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "amount arithmetic requires schema version 6+",
        ));
    }
    arithmetic
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(Some(arithmetic))
}

/// Closed set of Wave 8E `scalar_effect_amount` origins.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum W8ScalarAmountOrigin {
    /// `("committed_event_amount", 1)` — amount committed by the triggering event
    /// (e.g., *Mourning Thrull*, *Marina Vendrell's Grimoire*, *Falcon and Redwing*).
    CommittedEventAmount,

    /// `("target_characteristic", 1)` — target object's power, toughness, or mana value
    /// (e.g., *Aura Mutation*, *Vendetta*, *Infernal Reckoning*).
    TargetCharacteristic {
        characteristic: PaidObjectCharacteristic,
    },

    /// `("event_object_characteristic", 1)` — triggering event object's power, toughness,
    /// or mana value read at current or departure snapshot
    /// (e.g., *South Wind Avatar*, *Wolverine Riders*, *Dying Wish*).
    EventObjectCharacteristic {
        characteristic: PaidObjectCharacteristic,
        read: ObjectRead,
    },

    /// `("cast_mana_color_count", 6)` — distinct colors of mana spent to cast the spell
    /// (e.g., *Unified Front*, *Painful Truths*, *Brilliant Spectrum*).
    CastManaColorCount,

    /// `("target_player_hand_count", 4)` — current hand size of the target player
    /// (e.g., *Runeflare Trap*, *Gerrard Capashen*, *Sudden Impact*).
    TargetPlayerHandCount,

    /// `("controller_commander_cast_count", 1)` — number of times controller has cast
    /// their commander from the command zone this game
    /// (e.g., *Jyoti, Moag Ancient*, *Jirina Kudro*, *Captain Vargus Wrath*).
    ControllerCommanderCastCount,

    /// `("target_creature_power", 16)` — target creature's effective power
    /// (e.g., *Wall of Reverence*, *Soul's Grace*, *Soul's Majesty*).
    TargetCreaturePower,

    /// `("controller_speed", 1)` — controller's current speed value
    /// (e.g., *Momentum Breaker*, *The Speed Demon*).
    ControllerSpeed,

    /// `("target_graveyard_mana_value", 15)` — targeted card in a graveyard's mana value
    /// (e.g., *Reanimate*, *Phyrexian Delver*, *Razor Hippogriff*).
    TargetGraveyardManaValue,

    /// `("source_characteristic", 18)` — number of distinct counter kinds on the source object
    /// (e.g., *Blitzball Stadium*).
    SourceCounterKindCount,

    /// `("source_characteristic", 21)` — total number of counters on the source object
    /// (e.g., *Twitching Doll*).
    SourceTotalCounterCount,

    /// `("target_opponent_hand_excess", 22)` — `max(0, target_opponent_hand - controller_hand)`
    /// (e.g., *Balance of Power*).
    TargetOpponentHandExcess,
}

impl W8ScalarAmountOrigin {
    /// Exact authored JSON `origin` tag.
    pub(crate) const fn origin_name(self) -> &'static str {
        match self {
            Self::CommittedEventAmount => "committed_event_amount",
            Self::TargetCharacteristic { .. } => "target_characteristic",
            Self::EventObjectCharacteristic { .. } => "event_object_characteristic",
            Self::CastManaColorCount => "cast_mana_color_count",
            Self::TargetPlayerHandCount => "target_player_hand_count",
            Self::ControllerCommanderCastCount => "controller_commander_cast_count",
            Self::TargetCreaturePower => "target_creature_power",
            Self::ControllerSpeed => "controller_speed",
            Self::TargetGraveyardManaValue => "target_graveyard_mana_value",
            Self::SourceCounterKindCount | Self::SourceTotalCounterCount => "source_characteristic",
            Self::TargetOpponentHandExcess => "target_opponent_hand_excess",
        }
    }

    /// Exact authored JSON `schema_version` paired with [`Self::origin_name`].
    pub(crate) const fn origin_schema_version(self) -> u32 {
        match self {
            Self::CommittedEventAmount
            | Self::TargetCharacteristic { .. }
            | Self::EventObjectCharacteristic { .. }
            | Self::ControllerCommanderCastCount
            | Self::ControllerSpeed => 1,
            Self::TargetPlayerHandCount => 4,
            Self::CastManaColorCount => 6,
            Self::TargetGraveyardManaValue => 15,
            Self::TargetCreaturePower => 16,
            Self::SourceCounterKindCount => 18,
            Self::SourceTotalCounterCount => 21,
            Self::TargetOpponentHandExcess => 22,
        }
    }

    /// Expected `characteristic` value on the JSON descriptor, if any.
    pub(crate) const fn expected_characteristic(self) -> Option<PaidObjectCharacteristic> {
        match self {
            Self::TargetCharacteristic { characteristic }
            | Self::EventObjectCharacteristic { characteristic, .. } => Some(characteristic),
            Self::TargetCreaturePower => Some(PaidObjectCharacteristic::Power),
            Self::TargetGraveyardManaValue => Some(PaidObjectCharacteristic::ManaValue),
            Self::CommittedEventAmount
            | Self::CastManaColorCount
            | Self::TargetPlayerHandCount
            | Self::ControllerCommanderCastCount
            | Self::ControllerSpeed
            | Self::SourceCounterKindCount
            | Self::SourceTotalCounterCount
            | Self::TargetOpponentHandExcess => None,
        }
    }

    /// Whether the descriptor may carry a non-null `binding_id`.
    pub(crate) const fn allows_binding_id(self) -> bool {
        matches!(
            self,
            Self::EventObjectCharacteristic { .. } | Self::ControllerSpeed
        )
    }

    /// Every Wave 8E scalar amount origin requires runtime schema version 6+.
    pub(crate) const fn requires_v6(self) -> bool {
        true
    }

    /// Whether evaluation requires a bound target object or target player slot.
    pub(crate) const fn requires_target_slot(self) -> bool {
        matches!(
            self,
            Self::TargetCharacteristic { .. }
                | Self::TargetPlayerHandCount
                | Self::TargetCreaturePower
                | Self::TargetGraveyardManaValue
                | Self::TargetOpponentHandExcess
        )
    }

    /// Whether evaluation requires triggering event snapshot state.
    pub(crate) const fn requires_event_context(self) -> bool {
        matches!(
            self,
            Self::CommittedEventAmount | Self::EventObjectCharacteristic { .. }
        )
    }

    /// Whether evaluation reads counters on the source object.
    pub(crate) const fn requires_source_object(self) -> bool {
        matches!(
            self,
            Self::SourceCounterKindCount | Self::SourceTotalCounterCount
        )
    }

    /// Whether evaluation reads cast-time mana payment metadata.
    pub(crate) const fn requires_cast_context(self) -> bool {
        matches!(self, Self::CastManaColorCount)
    }

    /// Validate structural invariants of this origin variant.
    pub(crate) fn validate(self) -> LoweringResult<()> {
        if let Self::EventObjectCharacteristic { read, .. } = self
            && read != ObjectRead::CurrentOrDeparture
        {
            return Err(LoweringError::native(
                "event_object_characteristic must read CurrentOrDeparture",
            ));
        }
        Ok(())
    }
}

/// Strictly validated Wave 8E `scalar_effect_amount` specification.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct W8ScalarAmountSpec {
    pub(crate) origin: W8ScalarAmountOrigin,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(crate) binding_id: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(crate) arithmetic: Option<AmountArithmetic>,
}

impl W8ScalarAmountSpec {
    /// All Wave 8E scalar amount specs require schema version 6+.
    pub(crate) const fn requires_v6(&self) -> bool {
        self.origin.requires_v6()
    }

    /// Whether this amount applies a non-identity arithmetic transform.
    pub(crate) const fn is_adjusted(&self) -> bool {
        self.arithmetic.is_some()
    }

    /// Validate spec invariants against the target lowering schema version.
    pub(crate) fn validate(&self, schema_version: u16) -> LoweringResult<()> {
        if schema_version < MIN_W8_SCALAR_AMOUNT_SCHEMA_VERSION {
            return Err(LoweringError::native(format!(
                "scalar amount origin `{}` (v{}) requires schema version {}",
                self.origin.origin_name(),
                self.origin.origin_schema_version(),
                MIN_W8_SCALAR_AMOUNT_SCHEMA_VERSION
            )));
        }
        self.origin.validate()?;
        if let Some(binding) = self.binding_id.as_deref() {
            if !self.origin.allows_binding_id() {
                return Err(LoweringError::native(format!(
                    "scalar amount origin `{}` (v{}) does not permit binding_id",
                    self.origin.origin_name(),
                    self.origin.origin_schema_version()
                )));
            }
            if binding.is_empty() || binding.len() > 192 {
                return Err(LoweringError::native(
                    "scalar amount binding_id has invalid length",
                ));
            }
        }
        if let Some(arithmetic) = self.arithmetic {
            if arithmetic.is_identity() {
                return Err(LoweringError::native(
                    "scalar amount arithmetic must be omitted when identity",
                ));
            }
            arithmetic
                .validate()
                .map_err(|err| LoweringError::native(err.to_string()))?;
        }
        Ok(())
    }
}

/// Fast predicate for `lowering/quantities.rs` to identify Wave 8E `(origin, schema_version)` pairs.
pub(crate) fn is_w8_scalar_amount(map: &Map<String, Value>) -> bool {
    if map.get("kind").and_then(Value::as_str) != Some("scalar_effect_amount") {
        return false;
    }
    let Some(origin) = map.get("origin").and_then(Value::as_str) else {
        return false;
    };
    let Some(version) = map
        .get("schema_version")
        .and_then(|v| exact_u32(v, "scalar_amount.schema_version").ok())
    else {
        return false;
    };
    matches!(
        (origin, version),
        ("committed_event_amount", 1)
            | ("target_characteristic", 1)
            | ("event_object_characteristic", 1)
            | ("cast_mana_color_count", 6)
            | ("target_player_hand_count", 4)
            | ("controller_commander_cast_count", 1)
            | ("target_creature_power", 16)
            | ("controller_speed", 1)
            | ("target_graveyard_mana_value", 15)
            | ("source_characteristic", 18)
            | ("source_characteristic", 21)
            | ("target_opponent_hand_excess", 22)
    )
}

/// Strictly parse and validate a Wave 8E `scalar_effect_amount` descriptor.
///
/// Rejects:
/// - `schema_version < 6`
/// - wrong `kind`, missing/extra keys, or non-null `history_fact`
/// - unknown `(origin, schema_version)` pairs
/// - missing or mismatched `characteristic`
/// - `binding_id` on origins that do not authorize bindings
/// - non-`1` coefficient without schema v6+ or invalid arithmetic parameters
pub(crate) fn lower_w8_scalar_amount(
    raw: &Value,
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<W8ScalarAmountSpec> {
    if schema_version < MIN_W8_SCALAR_AMOUNT_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "wave 8E scalar amount origins require schema version 6+",
        ));
    }
    if map.get("kind").and_then(Value::as_str) != Some("scalar_effect_amount") {
        return Err(LoweringError::native(
            "wave 8E scalar amount requires kind `scalar_effect_amount`",
        ));
    }
    if !has_exact_keys(map, SCALAR_KEYS) || !map["history_fact"].is_null() {
        return Err(LoweringError::native(
            "unsupported scalar amount fields or non-null history_fact",
        ));
    }

    let origin_name = exact_str(&map["origin"], "scalar_amount.origin")?;
    let version = exact_u32(&map["schema_version"], "scalar_amount.schema_version")?;
    let binding = amount_binding_id(raw)?.map(str::to_owned);
    let arithmetic = parse_amount_arithmetic(map, schema_version)?;

    let origin = match (origin_name, version) {
        ("committed_event_amount", 1) if map["characteristic"].is_null() && binding.is_none() => {
            W8ScalarAmountOrigin::CommittedEventAmount
        }
        ("target_characteristic", 1) if binding.is_none() => {
            let characteristic = parse_paid_characteristic(&map["characteristic"])?;
            W8ScalarAmountOrigin::TargetCharacteristic { characteristic }
        }
        ("event_object_characteristic", 1) => {
            let characteristic = parse_paid_characteristic(&map["characteristic"])?;
            W8ScalarAmountOrigin::EventObjectCharacteristic {
                characteristic,
                read: ObjectRead::CurrentOrDeparture,
            }
        }
        ("cast_mana_color_count", 6) if map["characteristic"].is_null() && binding.is_none() => {
            W8ScalarAmountOrigin::CastManaColorCount
        }
        ("target_player_hand_count", 4) if map["characteristic"].is_null() && binding.is_none() => {
            W8ScalarAmountOrigin::TargetPlayerHandCount
        }
        ("controller_commander_cast_count", 1)
            if map["characteristic"].is_null() && binding.is_none() =>
        {
            W8ScalarAmountOrigin::ControllerCommanderCastCount
        }
        ("target_creature_power", 16)
            if map["characteristic"].as_str() == Some("power") && binding.is_none() =>
        {
            W8ScalarAmountOrigin::TargetCreaturePower
        }
        ("controller_speed", 1) if map["characteristic"].is_null() => {
            W8ScalarAmountOrigin::ControllerSpeed
        }
        ("target_graveyard_mana_value", 15)
            if map["characteristic"].as_str() == Some("mana_value") && binding.is_none() =>
        {
            W8ScalarAmountOrigin::TargetGraveyardManaValue
        }
        ("source_characteristic", 18) if map["characteristic"].is_null() && binding.is_none() => {
            W8ScalarAmountOrigin::SourceCounterKindCount
        }
        ("source_characteristic", 21) if map["characteristic"].is_null() && binding.is_none() => {
            W8ScalarAmountOrigin::SourceTotalCounterCount
        }
        ("target_opponent_hand_excess", 22)
            if map["characteristic"].is_null() && binding.is_none() =>
        {
            W8ScalarAmountOrigin::TargetOpponentHandExcess
        }
        _ => {
            return Err(LoweringError::native(
                "unsupported scalar amount origin or authority",
            ));
        }
    };

    let spec = W8ScalarAmountSpec {
        origin,
        binding_id: binding,
        arithmetic,
    };
    spec.validate(schema_version)?;
    Ok(spec)
}

/// Public validation helper for downstream lowering passes.
pub(crate) fn validate_w8_scalar_amount_spec(
    spec: &W8ScalarAmountSpec,
    schema_version: u16,
) -> LoweringResult<()> {
    spec.validate(schema_version)
}

/// Lower non-`scalar_effect_amount` descriptors that have an exact, lossless
/// mapping onto existing `AmountExpr` / `QueryQuantity` variants.
///
/// Audited against `phase6_wave6_mega_1_clean/full/results.jsonl` (50 solo
/// `card_issue == "unrepresented effect amount descriptor"` cards joined with
/// `corpus_enriched_jsonl`):
/// - Lossless (existing `AmountExpr` + `QueryQuantity`):
///   * `("controller_instant_sorcery_cast_count_plus_one", 1)` (*Rionya, Fire Dancer*)
///     -> `AmountExpr::Adjusted { expr: PublicQuery(TurnHistory(InstantOrSorcerySpellsCast { scope: Controller })), arithmetic: +1 }`
/// - Blocked on missing artifact/runtime variants (NOT mapped lossily):
///   * `target_player_public_query_amount` sv=1 (10 nodes) & sv=3 (2 nodes)
///     (*Theft of Dreams*, *Corpse Augur*, etc.) — nested `public_query_effect_amount` sv=1
///     uses `scope: "controller_zone"` relative to `target_index: 0`, not spell controller.
///     Needs `ZoneScope::TargetPlayer { slot: u8 }` or `BoundAmountRef::TargetPlayerPublicQuery`.
///   * `half_quantity` sv=1 (9 nodes, *Quietus Spike*, *Infernal Contract*) — no `expr` field;
///     implicitly halves recipient life rounded up. Needs `RecipientLife`/`PlayerLife` leaf.
///   * `source_entry_x_amount` sv=1 (10 nodes) & sv=2 (1 node, *The Meathook Massacre*,
///     *The Goose Mother*, etc.) — reads permanent's remembered entry X on triggered abilities;
///     cannot reuse `BoundAmountRef::AnnouncedX` (reads `paid_spell_declaration`).
///     Needs `BoundAmountRef::SourceEntryX`.
///   * `current_controller_life_effect_amount` sv=1 (3 nodes) — needs `ControllerLife` leaf.
///   * `devoured_entry_creatures_amount` sv=1 (3 nodes) — needs `DevouredCount` (optional subtype).
///   * `per_player_public_query_life_loss_amount` sv=2..=5 (5 nodes) — needs per-player scope.
///   * `cast_x_effect_amount` sv=5 (2 nodes, *Hydroid Krasis*) — triggered ability entry/cast X.
///   * `current_turn_spell_count_life` sv=1 with `recipient: "event_caster"` (*Rug of Smothering*).
///   * `damaged_player_artifact_treasures` sv=1 (*Hoard Hauler*), `combat_d20_token_count_version`
///     v1/v2 (3 cards), `nonhand_spells_cast_this_turn` sv=1 (*Surge of Brilliance*),
///     `opponents_with_more_lands_version` v1 (*Priest of the Blessed Graf*).
pub(crate) fn lower_lossless_w8_amount_descriptor(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<Option<AmountExpr>> {
    let Some(kind) = map.get("kind").and_then(Value::as_str) else {
        return Ok(None);
    };
    match kind {
        "controller_instant_sorcery_cast_count_plus_one" => {
            if schema_version < MIN_W8_SCALAR_AMOUNT_SCHEMA_VERSION {
                return Err(LoweringError::native(
                    "controller_instant_sorcery_cast_count_plus_one requires schema version 6+",
                ));
            }
            if !has_exact_keys(map, &["kind", "schema_version"])
                || !is_version_one(&map["schema_version"])
            {
                return Err(LoweringError::native(
                    "unsupported controller_instant_sorcery_cast_count_plus_one fields",
                ));
            }
            let quantity = QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::InstantOrSorcerySpellsCast {
                    scope: ZoneScope::Controller,
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            };
            quantity
                .validate()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            let expr = AmountExpr::Adjusted {
                expr: Box::new(AmountExpr::PublicQuery {
                    quantity,
                    read: ObjectRead::Current,
                }),
                arithmetic: AmountArithmetic {
                    multiplier: 1,
                    offset: 1,
                    divisor: None,
                    rounding: None,
                },
            };
            expr.validate()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            Ok(Some(expr))
        }
        _ => Ok(None),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn lower(value: Value, schema_version: u16) -> LoweringResult<W8ScalarAmountSpec> {
        let map = value
            .as_object()
            .expect("test descriptor must be JSON object");
        lower_w8_scalar_amount(&value, map, schema_version)
    }

    #[test]
    fn lowers_event_commander_source_and_hand_excess_origins() {
        let committed = lower(
            json!({
                "kind": "scalar_effect_amount",
                "origin": "committed_event_amount",
                "schema_version": 1,
                "characteristic": null,
                "coefficient": 1,
                "binding_id": null,
                "history_fact": null
            }),
            6,
        )
        .expect("committed_event_amount should lower");
        assert_eq!(committed.origin, W8ScalarAmountOrigin::CommittedEventAmount);
        assert!(committed.origin.requires_event_context());
        assert!(!committed.origin.requires_target_slot());

        let commander = lower(
            json!({
                "kind": "scalar_effect_amount",
                "origin": "controller_commander_cast_count",
                "schema_version": 1,
                "characteristic": null,
                "coefficient": 1,
                "binding_id": null,
                "history_fact": null
            }),
            6,
        )
        .expect("controller_commander_cast_count should lower");
        assert_eq!(
            commander.origin,
            W8ScalarAmountOrigin::ControllerCommanderCastCount
        );
        assert_eq!(commander.origin.origin_schema_version(), 1);

        let counter_kinds = lower(
            json!({
                "kind": "scalar_effect_amount",
                "origin": "source_characteristic",
                "schema_version": 18,
                "characteristic": null,
                "coefficient": 1,
                "binding_id": null,
                "history_fact": null
            }),
            6,
        )
        .expect("source_characteristic v18 should lower");
        assert_eq!(
            counter_kinds.origin,
            W8ScalarAmountOrigin::SourceCounterKindCount
        );
        assert!(counter_kinds.origin.requires_source_object());

        let total_counters = lower(
            json!({
                "kind": "scalar_effect_amount",
                "origin": "source_characteristic",
                "schema_version": 21,
                "characteristic": null,
                "coefficient": 1,
                "binding_id": null,
                "history_fact": null
            }),
            6,
        )
        .expect("source_characteristic v21 should lower");
        assert_eq!(
            total_counters.origin,
            W8ScalarAmountOrigin::SourceTotalCounterCount
        );
        assert!(total_counters.origin.requires_source_object());

        let hand_excess = lower(
            json!({
                "kind": "scalar_effect_amount",
                "origin": "target_opponent_hand_excess",
                "schema_version": 22,
                "characteristic": null,
                "coefficient": 1,
                "binding_id": null,
                "history_fact": null
            }),
            6,
        )
        .expect("target_opponent_hand_excess v22 should lower");
        assert_eq!(
            hand_excess.origin,
            W8ScalarAmountOrigin::TargetOpponentHandExcess
        );
        assert!(hand_excess.origin.requires_target_slot());
    }

    #[test]
    fn lowers_target_and_event_object_characteristic_variants() {
        let target_mv = lower(
            json!({
                "kind": "scalar_effect_amount",
                "origin": "target_characteristic",
                "schema_version": 1,
                "characteristic": "mana_value",
                "coefficient": 1,
                "binding_id": null,
                "history_fact": null
            }),
            6,
        )
        .expect("target_characteristic mana_value should lower");
        assert_eq!(
            target_mv.origin,
            W8ScalarAmountOrigin::TargetCharacteristic {
                characteristic: PaidObjectCharacteristic::ManaValue,
            }
        );

        let event_power_bound = lower(
            json!({
                "kind": "scalar_effect_amount",
                "origin": "event_object_characteristic",
                "schema_version": 1,
                "characteristic": "power",
                "coefficient": 1,
                "binding_id": "front:front:n2:scalar:x:b88da0500fec08ad954f9b19",
                "history_fact": null
            }),
            6,
        )
        .expect("bound event_object_characteristic should lower");
        assert_eq!(
            event_power_bound.origin,
            W8ScalarAmountOrigin::EventObjectCharacteristic {
                characteristic: PaidObjectCharacteristic::Power,
                read: ObjectRead::CurrentOrDeparture,
            }
        );
        assert_eq!(
            event_power_bound.binding_id.as_deref(),
            Some("front:front:n2:scalar:x:b88da0500fec08ad954f9b19")
        );

        let target_power = lower(
            json!({
                "kind": "scalar_effect_amount",
                "origin": "target_creature_power",
                "schema_version": 16,
                "characteristic": "power",
                "coefficient": 1,
                "binding_id": null,
                "history_fact": null
            }),
            6,
        )
        .expect("target_creature_power v16 should lower");
        assert_eq!(
            target_power.origin,
            W8ScalarAmountOrigin::TargetCreaturePower
        );

        let target_gy_mv = lower(
            json!({
                "kind": "scalar_effect_amount",
                "origin": "target_graveyard_mana_value",
                "schema_version": 15,
                "characteristic": "mana_value",
                "coefficient": 1,
                "binding_id": null,
                "history_fact": null
            }),
            6,
        )
        .expect("target_graveyard_mana_value v15 should lower");
        assert_eq!(
            target_gy_mv.origin,
            W8ScalarAmountOrigin::TargetGraveyardManaValue
        );
    }

    #[test]
    fn lowers_cast_colors_hand_count_and_controller_speed() {
        let colors = lower(
            json!({
                "kind": "scalar_effect_amount",
                "origin": "cast_mana_color_count",
                "schema_version": 6,
                "characteristic": null,
                "coefficient": 1,
                "binding_id": null,
                "history_fact": null
            }),
            6,
        )
        .expect("cast_mana_color_count v6 should lower");
        assert_eq!(colors.origin, W8ScalarAmountOrigin::CastManaColorCount);
        assert!(colors.origin.requires_cast_context());

        let hand = lower(
            json!({
                "kind": "scalar_effect_amount",
                "origin": "target_player_hand_count",
                "schema_version": 4,
                "characteristic": null,
                "coefficient": 1,
                "binding_id": null,
                "history_fact": null
            }),
            6,
        )
        .expect("target_player_hand_count v4 should lower");
        assert_eq!(hand.origin, W8ScalarAmountOrigin::TargetPlayerHandCount);
        assert!(hand.origin.requires_target_slot());

        let speed_bound = lower(
            json!({
                "kind": "scalar_effect_amount",
                "origin": "controller_speed",
                "schema_version": 1,
                "characteristic": null,
                "coefficient": 1,
                "binding_id": "front:front:n3:scalar:x:541614b36c57f9b9f48e99e5",
                "history_fact": null
            }),
            6,
        )
        .expect("bound controller_speed should lower");
        assert_eq!(speed_bound.origin, W8ScalarAmountOrigin::ControllerSpeed);
        assert!(speed_bound.binding_id.is_some());
    }

    #[test]
    fn rejects_schema_version_below_six() {
        let payload = json!({
            "kind": "scalar_effect_amount",
            "origin": "committed_event_amount",
            "schema_version": 1,
            "characteristic": null,
            "coefficient": 1,
            "binding_id": null,
            "history_fact": null
        });
        assert!(lower(payload, 5).is_err());

        let spec = W8ScalarAmountSpec {
            origin: W8ScalarAmountOrigin::TargetGraveyardManaValue,
            binding_id: None,
            arithmetic: None,
        };
        assert!(validate_w8_scalar_amount_spec(&spec, 5).is_err());
        assert!(validate_w8_scalar_amount_spec(&spec, 6).is_ok());
    }

    #[test]
    fn rejects_invalid_fields_bindings_characteristics_and_unknown_origins() {
        // Non-null history_fact
        assert!(
            lower(
                json!({
                    "kind": "scalar_effect_amount",
                    "origin": "committed_event_amount",
                    "schema_version": 1,
                    "characteristic": null,
                    "coefficient": 1,
                    "binding_id": null,
                    "history_fact": "creatures_died"
                }),
                6,
            )
            .is_err()
        );

        // Forbidden binding_id on target_characteristic
        assert!(
            lower(
                json!({
                    "kind": "scalar_effect_amount",
                    "origin": "target_characteristic",
                    "schema_version": 1,
                    "characteristic": "toughness",
                    "coefficient": 1,
                    "binding_id": "unexpected:binding",
                    "history_fact": null
                }),
                6,
            )
            .is_err()
        );

        // Mismatched characteristic on target_creature_power v16
        assert!(
            lower(
                json!({
                    "kind": "scalar_effect_amount",
                    "origin": "target_creature_power",
                    "schema_version": 16,
                    "characteristic": "toughness",
                    "coefficient": 1,
                    "binding_id": null,
                    "history_fact": null
                }),
                6,
            )
            .is_err()
        );

        // Mismatched characteristic on target_graveyard_mana_value v15
        assert!(
            lower(
                json!({
                    "kind": "scalar_effect_amount",
                    "origin": "target_graveyard_mana_value",
                    "schema_version": 15,
                    "characteristic": "power",
                    "coefficient": 1,
                    "binding_id": null,
                    "history_fact": null
                }),
                6,
            )
            .is_err()
        );

        // Unknown (origin, schema_version)
        let unknown = json!({
            "kind": "scalar_effect_amount",
            "origin": "committed_event_amount",
            "schema_version": 99,
            "characteristic": null,
            "coefficient": 1,
            "binding_id": null,
            "history_fact": null
        });
        assert!(!is_w8_scalar_amount(unknown.as_object().unwrap()));
        assert!(lower(unknown, 6).is_err());

        // Identity arithmetic rejected by validate_w8_scalar_amount_spec
        let identity_spec = W8ScalarAmountSpec {
            origin: W8ScalarAmountOrigin::CommittedEventAmount,
            binding_id: None,
            arithmetic: Some(AmountArithmetic::default()),
        };
        assert!(validate_w8_scalar_amount_spec(&identity_spec, 6).is_err());
    }

    #[test]
    fn lowers_controller_instant_sorcery_cast_count_plus_one_losslessly() {
        let payload = json!({
            "kind": "controller_instant_sorcery_cast_count_plus_one",
            "schema_version": 1
        });
        let map = payload.as_object().expect("descriptor must be JSON object");

        let expr = lower_lossless_w8_amount_descriptor(map, 6)
            .expect("valid v6 descriptor should lower")
            .expect("should produce AmountExpr");
        assert_eq!(
            expr,
            AmountExpr::Adjusted {
                expr: Box::new(AmountExpr::PublicQuery {
                    quantity: QueryQuantity {
                        domain: QueryDomain::TurnHistory(TurnMetric::InstantOrSorcerySpellsCast {
                            scope: ZoneScope::Controller,
                        }),
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    read: ObjectRead::Current,
                }),
                arithmetic: AmountArithmetic {
                    multiplier: 1,
                    offset: 1,
                    divisor: None,
                    rounding: None,
                },
            }
        );

        assert!(lower_lossless_w8_amount_descriptor(map, 5).is_err());

        let extra_keys = json!({
            "kind": "controller_instant_sorcery_cast_count_plus_one",
            "schema_version": 1,
            "extra": true
        });
        assert!(
            lower_lossless_w8_amount_descriptor(extra_keys.as_object().unwrap(), 6).is_err()
        );

        // Non-lossless descriptors must return Ok(None) rather than approximating.
        for unrepresented in [
            json!({
                "kind": "half_quantity",
                "divisor": 2,
                "rounding": "up",
                "schema_version": 1
            }),
            json!({
                "kind": "source_entry_x_amount",
                "coefficient": -1,
                "schema_version": 1
            }),
            json!({
                "kind": "target_player_public_query_amount",
                "schema_version": 1,
                "target_index": 0,
                "amount": {
                    "kind": "public_query_effect_amount",
                    "schema_version": 1,
                    "coefficient": 1,
                    "quantity": {}
                }
            }),
        ] {
            assert_eq!(
                lower_lossless_w8_amount_descriptor(unrepresented.as_object().unwrap(), 6)
                    .expect("unrepresented descriptor should not error"),
                None
            );
        }
    }
}
