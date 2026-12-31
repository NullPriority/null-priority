//! W8_HOOKLIST:
//! Additive Wave 8E submodule for `offer_optional_mana_payment (sacrifice source)`
//! lowering, strict typed specs, validation, and schema-v6 gating.
//!
//! Covers all 69 commander-legal corpus nodes mentioning `sacrifice source` in
//! `np_project_v6_wave7_final/results.jsonl` (50 primary `card_issue` cards +
//! 19 secondary findings on multi-ability cards), including *Phantasmal Forces*,
//! *Aura Flux*, *Justice*, *Sunken City*, *Kataki, War's Wage*, *Aboroth*,
//! *Sheltering Ancient*, *Braid of Fire*, *Wall of Shards*, *Jötun Owl Keeper*,
//! *Jötun Grunt*, *Arctic Nishoba*, *Earthen Goo*, *Krovikan Whispers*,
//! *Phyrexian Soulgorger*, *Vexing Sphinx*, *Polar Kraken*, *Static Prison*,
//! and *Springheart Nantuko*.
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, and explicit
//! `schema_version >= 6` gating on every public parser/lowering entrypoint.
//!
//! 1. Module registration in `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    ```ignore
//!    mod w8_inst_sacrifice_opt;
//!    ```
//!
//! 2. Hook site in `rust/rules-runtime/src/game/lowering/instructions.rs`:
//!    Inside `lower_optional_mana_payment_base` (line ~6347, replacing the
//!    unconditional `if map.contains_key("source") { return fail_missing_variant(...); }`
//!    early error):
//!    ```ignore
//!    if map.contains_key("source") {
//!        return match super::w8_inst_sacrifice_opt::lower_source_sacrifice_optional_payment(
//!            ctx.schema_version,
//!            map,
//!            targets,
//!        )? {
//!            super::w8_inst_sacrifice_opt::SourceSacrificeOutcome::Lowered(op) => Ok(op),
//!            super::w8_inst_sacrifice_opt::SourceSacrificeOutcome::NeedsRuntimeVariant(spec) => {
//!                Err(LoweringError::native(spec.missing_variant_diagnostic()))
//!            }
//!        };
//!    }
//!    ```
//!
//! 3. Observed corpus breakdown (69 nodes across 69 unique cards in
//!    `np_project_v6_wave7_final/results.jsonl` + `corpus_enriched_jsonl`):
//!    - Standard mana-payment-unless-sacrifice-source (55 nodes, sv=3):
//!      Lowers directly to existing:
//!      ```ignore
//!      Operation::OfferOptionalManaPayment {
//!          payer: RecipientRef::Controller,
//!          price,
//!          then_body: Vec::new(),
//!          else_body: vec![Operation::SacrificeSource],
//!      }
//!      ```
//!      Note: `Operation::OfferOptionalManaPayment::validate()` already permits
//!      empty `then_body` when `else_body` is non-empty (`artifacts/instruction.rs:1371`).
//!    - `alternative_mana_price` cumulative upkeep (4 nodes, sv=9):
//!      *Jötun Owl Keeper*, *Krovikan Whispers*, *Arctic Nishoba*, *Earthen Goo*
//!    - `cumulative_payment` non-mana upkeep (3 nodes, sv=7):
//!      *Phyrexian Soulgorger* (sacrifice creature), *Vexing Sphinx* (discard card),
//!      *Polar Kraken* (sacrifice land)
//!    - `counter_payment` upkeep (2 nodes, sv=8):
//!      *Aboroth* (`-1/-1` on `source`), *Sheltering Ancient* (`+1/+1` on `opponent_creature`)
//!    - `upkeep_effect_cost` (2 nodes, sv=10):
//!      *Braid of Fire* (`add_mana`, `R`, 1), *Wall of Shards* (`opponent_life_gain`, null, 1)
//!    - `upkeep_graveyard_library_cost` (1 node, sv=11):
//!      *Jötun Grunt* (`unit_size: 2`)
//!    - `energy_cost` upkeep (1 node, sv=63):
//!      *Static Prison* (`energy_cost: 1`)
//!    - `source_attachment` optional mana payment (1 node, sv=18):
//!      *Springheart Nantuko* (`source.kind == "source_attachment"`, `effects` + `declined_effects`)

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringResult, exact_bool, exact_str, exact_u16, exact_u32, err};
use _np_rules_native::game::artifacts::ManaCost;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{Operation, OptionalPaymentCost};
use _np_rules_native::game::artifacts::recipient::RecipientRef;

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

pub const MIN_W8_SCHEMA_VERSION: u16 = 6;
pub const OP_NAME: &str = "offer_optional_mana_payment";
pub const SOURCE_SENTINEL: &str = "$source.zone_object";
pub const CONTROLLER_SENTINEL: &str = "$controller";

const MANA_COLOR_KEYS: [&str; 6] = ["W", "U", "B", "R", "G", "C"];
const MANA_ALL_KEYS: [&str; 7] = ["W", "U", "B", "R", "G", "C", "GENERIC"];

const STANDARD_KEYS: &[&str] = &["op", "payment", "player", "schema_version", "source"];
const PAYMENT_KEYS: &[&str] = &[
    "amount",
    "kind",
    "predicate",
    "requirements",
    "schema_version",
];
const ALT_MANA_OUTER_KEYS: &[&str] = &[
    "alternative_mana_price",
    "op",
    "player",
    "schema_version",
    "source",
];
const ALT_MANA_INNER_KEYS: &[&str] = &["colors", "schema_version"];
const CUMULATIVE_OUTER_KEYS: &[&str] = &[
    "cumulative_payment",
    "op",
    "player",
    "schema_version",
    "source",
];
const CUMULATIVE_INNER_KEYS: &[&str] = &["payment_per_age", "schema_version"];
const COUNTER_OUTER_KEYS: &[&str] = &[
    "counter_payment",
    "op",
    "player",
    "schema_version",
    "source",
];
const COUNTER_INNER_KEYS: &[&str] = &["counter_name", "recipient_scope", "schema_version"];
const UPKEEP_EFFECT_OUTER_KEYS: &[&str] = &[
    "op",
    "player",
    "schema_version",
    "source",
    "upkeep_effect_cost",
];
const UPKEEP_EFFECT_INNER_KEYS: &[&str] = &["color", "kind", "schema_version", "unit_amount"];
const UPKEEP_GY_LIB_OUTER_KEYS: &[&str] = &[
    "op",
    "player",
    "schema_version",
    "source",
    "upkeep_graveyard_library_cost",
];
const UPKEEP_GY_LIB_INNER_KEYS: &[&str] = &["schema_version", "unit_size"];
const ENERGY_OUTER_KEYS: &[&str] = &["energy_cost", "op", "player", "schema_version", "source"];
const SOURCE_ATTACHMENT_OUTER_KEYS: &[&str] = &[
    "cost",
    "declined_effects",
    "effects",
    "op",
    "payment",
    "player",
    "schema_version",
    "source",
];
const SOURCE_ATTACHMENT_INNER_KEYS: &[&str] =
    &["kind", "relation", "required_card_type", "schema_version"];
const EXPECTED_PREDICATE_KEYS: &[&str] = &[
    "colors_all",
    "colors_any",
    "controller",
    "exclude_ref",
    "excluded_types",
    "include_phased_out",
    "keywords_all",
    "known_to_actor",
    "owner",
    "subtypes_all",
    "supertypes_all",
    "tapped",
    "token",
    "types_all",
    "types_any",
    "zones",
];

// ---------------------------------------------------------------------------
// Strict typed specs (all #[serde(deny_unknown_fields)])
// ---------------------------------------------------------------------------

/// Outcome of inspecting a source-bearing `offer_optional_mana_payment` node.
#[derive(Clone, Debug, PartialEq)]
pub enum SourceSacrificeOutcome {
    /// Directly lowered to existing `Operation::OfferOptionalManaPayment` with
    /// empty `then_body` and `else_body: vec![Operation::SacrificeSource]`.
    Lowered(Operation),
    /// Strictly validated typed spec that requires a dedicated runtime/artifact
    /// variant not yet present in `_np_rules_native::game::artifacts::instruction::Operation`.
    NeedsRuntimeVariant(SourceSacrificeUpkeepSpec),
}

/// Strict typed specification for non-standard `offer_optional_mana_payment`
/// source-sacrifice upkeep variants.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "variant", rename_all = "snake_case", deny_unknown_fields)]
pub enum SourceSacrificeUpkeepSpec {
    AlternativeManaPrice(AlternativeManaPriceSpec),
    CumulativePayment(CumulativePaymentSpec),
    CounterPayment(CounterPaymentSpec),
    UpkeepEffectCost(UpkeepEffectCostSpec),
    UpkeepGraveyardLibraryCost(UpkeepGraveyardLibraryCostSpec),
    EnergyCost(EnergyUpkeepCostSpec),
    SourceAttachmentOptionalMana(SourceAttachmentOptionalManaSpec),
}

impl SourceSacrificeUpkeepSpec {
    /// Validate invariants of the parsed upkeep spec.
    pub fn validate(&self) -> LoweringResult<()> {
        match self {
            Self::AlternativeManaPrice(s) => s.validate(),
            Self::CumulativePayment(s) => s.validate(),
            Self::CounterPayment(s) => s.validate(),
            Self::UpkeepEffectCost(s) => s.validate(),
            Self::UpkeepGraveyardLibraryCost(s) => s.validate(),
            Self::EnergyCost(s) => s.validate(),
            Self::SourceAttachmentOptionalMana(s) => s.validate(),
        }
    }

    /// Fail-closed diagnostic identifying the exact missing native capability.
    pub fn missing_variant_diagnostic(&self) -> String {
        match self {
            Self::AlternativeManaPrice(_) => {
                "offer_optional_mana_payment `alternative_mana_price` (sv=9) requires native cumulative alternative-color mana upkeep variant".to_string()
            }
            Self::CumulativePayment(_) => {
                "offer_optional_mana_payment `cumulative_payment` (sv=7) requires native cumulative non-mana payment-per-age upkeep variant".to_string()
            }
            Self::CounterPayment(_) => {
                "offer_optional_mana_payment `counter_payment` (sv=8) requires native counter-placement upkeep payment variant".to_string()
            }
            Self::UpkeepEffectCost(_) => {
                "offer_optional_mana_payment `upkeep_effect_cost` (sv=10) requires native cumulative effect-cost upkeep variant".to_string()
            }
            Self::UpkeepGraveyardLibraryCost(_) => {
                "offer_optional_mana_payment `upkeep_graveyard_library_cost` (sv=11) requires native cumulative graveyard-to-library upkeep variant".to_string()
            }
            Self::EnergyCost(_) => {
                "offer_optional_mana_payment `energy_cost` (sv=63) requires native energy upkeep payment variant".to_string()
            }
            Self::SourceAttachmentOptionalMana(_) => {
                "offer_optional_mana_payment `source_attachment` (sv=18) requires native attachment-scoped optional mana payment variant".to_string()
            }
        }
    }
}

/// Validated standard mana-payment-unless-sacrifice-source spec (sv=3, 55 nodes).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManaUnlessSacrificeSourceSpec {
    pub schema_version: u16,
    pub player: String,
    pub source: String,
    pub payment_schema_version: u16,
    pub amount: u32,
    pub generic: u16,
    pub colored: [u16; 6],
}

impl ManaUnlessSacrificeSourceSpec {
    pub fn mana_cost(&self) -> ManaCost {
        ManaCost {
            generic: self.generic,
            colored: self.colored,
        }
    }

    pub fn validate(&self) -> LoweringResult<()> {
        if self.schema_version != 3 {
            return Err(err(format!(
                "mana-unless-sacrifice-source requires schema_version 3, got {}",
                self.schema_version
            )));
        }
        if self.player != CONTROLLER_SENTINEL {
            return Err(err(format!(
                "mana-unless-sacrifice-source requires player `{CONTROLLER_SENTINEL}`, got `{}`",
                self.player
            )));
        }
        if self.source != SOURCE_SENTINEL {
            return Err(err(format!(
                "mana-unless-sacrifice-source requires source `{SOURCE_SENTINEL}`, got `{}`",
                self.source
            )));
        }
        if self.payment_schema_version != 2 {
            return Err(err(format!(
                "mana-unless-sacrifice-source requires payment.schema_version 2, got {}",
                self.payment_schema_version
            )));
        }
        if self.amount != 1 {
            return Err(err(format!(
                "mana-unless-sacrifice-source requires payment.amount 1, got {}",
                self.amount
            )));
        }
        if self.generic == 0 && self.colored == [0; 6] {
            return Err(err(
                "mana-unless-sacrifice-source payment requirements must be non-zero",
            ));
        }
        Ok(())
    }

    pub fn into_operation(self) -> LoweringResult<Operation> {
        self.validate()?;
        let op = Operation::OfferOptionalManaPayment {
            payer: RecipientRef::Controller,
            price: self.mana_cost(),
            then_body: Vec::new(),
            else_body: vec![Operation::SacrificeSource],
        };
        op.validate().map_err(|e| {
            err(format!(
                "invalid OfferOptionalManaPayment(SacrificeSource) operation: {e}"
            ))
        })?;
        Ok(op)
    }
}

/// Cumulative upkeep with alternative single-color mana choice (sv=9, 4 nodes).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AlternativeManaPriceSpec {
    pub schema_version: u16,
    pub inner_schema_version: u16,
    pub player: String,
    pub source: String,
    pub colors: Vec<String>,
}

impl AlternativeManaPriceSpec {
    pub fn validate(&self) -> LoweringResult<()> {
        if self.schema_version != 9 {
            return Err(err(format!(
                "alternative_mana_price requires schema_version 9, got {}",
                self.schema_version
            )));
        }
        if self.inner_schema_version != 1 {
            return Err(err(format!(
                "alternative_mana_price.schema_version must be 1, got {}",
                self.inner_schema_version
            )));
        }
        require_controller_and_source(&self.player, &self.source, "alternative_mana_price")?;
        if self.colors.is_empty() {
            return Err(err("alternative_mana_price.colors must be non-empty"));
        }
        for (idx, c) in self.colors.iter().enumerate() {
            if !MANA_COLOR_KEYS.contains(&c.as_str()) {
                return Err(err(format!(
                    "alternative_mana_price.colors[{idx}] has invalid color `{c}`"
                )));
            }
            if self.colors[..idx].contains(c) {
                return Err(err(format!(
                    "alternative_mana_price.colors contains duplicate color `{c}`"
                )));
            }
        }
        Ok(())
    }
}

/// Supported non-mana payment kinds inside `cumulative_payment.payment_per_age`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum CumulativePaymentKind {
    Sacrifice,
    Discard,
}

/// Cumulative upkeep with non-mana payment per age counter (sv=7, 3 nodes).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CumulativePaymentSpec {
    pub schema_version: u16,
    pub inner_schema_version: u16,
    pub payment_schema_version: u16,
    pub player: String,
    pub source: String,
    pub kind: CumulativePaymentKind,
    pub amount: u32,
    pub predicate: Value,
}

impl CumulativePaymentSpec {
    pub fn validate(&self) -> LoweringResult<()> {
        if self.schema_version != 7 {
            return Err(err(format!(
                "cumulative_payment requires schema_version 7, got {}",
                self.schema_version
            )));
        }
        if self.inner_schema_version != 1 {
            return Err(err(format!(
                "cumulative_payment.schema_version must be 1, got {}",
                self.inner_schema_version
            )));
        }
        if self.payment_schema_version != 2 {
            return Err(err(format!(
                "cumulative_payment.payment_per_age.schema_version must be 2, got {}",
                self.payment_schema_version
            )));
        }
        require_controller_and_source(&self.player, &self.source, "cumulative_payment")?;
        if self.amount == 0 {
            return Err(err(
                "cumulative_payment.payment_per_age.amount must be positive",
            ));
        }
        validate_predicate_envelope(
            &self.predicate,
            "cumulative_payment.payment_per_age.predicate",
        )
    }
}

/// Recipient scope for `counter_payment` upkeep costs.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum CounterPaymentScope {
    Source,
    OpponentCreature,
}

/// Cumulative upkeep paid by placing counters (sv=8, 2 nodes).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterPaymentSpec {
    pub schema_version: u16,
    pub inner_schema_version: u16,
    pub player: String,
    pub source: String,
    pub counter_name: String,
    pub recipient_scope: CounterPaymentScope,
}

impl CounterPaymentSpec {
    pub fn validate(&self) -> LoweringResult<()> {
        if self.schema_version != 8 {
            return Err(err(format!(
                "counter_payment requires schema_version 8, got {}",
                self.schema_version
            )));
        }
        if self.inner_schema_version != 1 {
            return Err(err(format!(
                "counter_payment.schema_version must be 1, got {}",
                self.inner_schema_version
            )));
        }
        require_controller_and_source(&self.player, &self.source, "counter_payment")?;
        if self.counter_name.trim().is_empty() {
            return Err(err("counter_payment.counter_name must be non-empty"));
        }
        Ok(())
    }
}

/// Supported kinds for `upkeep_effect_cost`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum UpkeepEffectCostKind {
    AddMana,
    OpponentLifeGain,
}

/// Cumulative upkeep paid via an effect such as adding mana or opponent life gain (sv=10, 2 nodes).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UpkeepEffectCostSpec {
    pub schema_version: u16,
    pub inner_schema_version: u16,
    pub player: String,
    pub source: String,
    pub kind: UpkeepEffectCostKind,
    pub color: Option<String>,
    pub unit_amount: u32,
}

impl UpkeepEffectCostSpec {
    pub fn validate(&self) -> LoweringResult<()> {
        if self.schema_version != 10 {
            return Err(err(format!(
                "upkeep_effect_cost requires schema_version 10, got {}",
                self.schema_version
            )));
        }
        if self.inner_schema_version != 1 {
            return Err(err(format!(
                "upkeep_effect_cost.schema_version must be 1, got {}",
                self.inner_schema_version
            )));
        }
        require_controller_and_source(&self.player, &self.source, "upkeep_effect_cost")?;
        if self.unit_amount == 0 {
            return Err(err("upkeep_effect_cost.unit_amount must be positive"));
        }
        match (self.kind, self.color.as_deref()) {
            (UpkeepEffectCostKind::AddMana, Some(c)) if MANA_COLOR_KEYS.contains(&c) => Ok(()),
            (UpkeepEffectCostKind::AddMana, other) => Err(err(format!(
                "upkeep_effect_cost `add_mana` requires valid mana color, got {other:?}"
            ))),
            (UpkeepEffectCostKind::OpponentLifeGain, None) => Ok(()),
            (UpkeepEffectCostKind::OpponentLifeGain, other) => Err(err(format!(
                "upkeep_effect_cost `opponent_life_gain` requires color: null, got {other:?}"
            ))),
        }
    }
}

/// Cumulative upkeep paid by putting cards from graveyard on bottom of library (sv=11, 1 node).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UpkeepGraveyardLibraryCostSpec {
    pub schema_version: u16,
    pub inner_schema_version: u16,
    pub player: String,
    pub source: String,
    pub unit_size: u32,
}

impl UpkeepGraveyardLibraryCostSpec {
    pub fn validate(&self) -> LoweringResult<()> {
        if self.schema_version != 11 {
            return Err(err(format!(
                "upkeep_graveyard_library_cost requires schema_version 11, got {}",
                self.schema_version
            )));
        }
        if self.inner_schema_version != 1 {
            return Err(err(format!(
                "upkeep_graveyard_library_cost.schema_version must be 1, got {}",
                self.inner_schema_version
            )));
        }
        require_controller_and_source(&self.player, &self.source, "upkeep_graveyard_library_cost")?;
        if self.unit_size == 0 {
            return Err(err(
                "upkeep_graveyard_library_cost.unit_size must be positive",
            ));
        }
        Ok(())
    }
}

/// Upkeep paid with energy counters or sacrifice source (sv=63, 1 node).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EnergyUpkeepCostSpec {
    pub schema_version: u16,
    pub player: String,
    pub source: String,
    pub energy_cost: u32,
}

impl EnergyUpkeepCostSpec {
    pub fn validate(&self) -> LoweringResult<()> {
        if self.schema_version != 63 {
            return Err(err(format!(
                "energy_cost upkeep requires schema_version 63, got {}",
                self.schema_version
            )));
        }
        require_controller_and_source(&self.player, &self.source, "energy_cost upkeep")?;
        if self.energy_cost == 0 {
            return Err(err("energy_cost upkeep must be positive"));
        }
        Ok(())
    }

    pub fn into_operation(self) -> LoweringResult<Operation> {
        self.validate()?;
        let amount = u16::try_from(self.energy_cost)
            .map_err(|_| err(format!("energy_cost {} exceeds u16::MAX", self.energy_cost)))?;
        let op = Operation::OfferOptionalPayment {
            payer: RecipientRef::Controller,
            cost: OptionalPaymentCost::PayEnergy { amount },
            then_body: Vec::new(),
            else_body: vec![Operation::SacrificeSource],
            mandatory: false,
        };
        op.validate().map_err(|e| {
            err(format!(
                "invalid OfferOptionalPayment(PayEnergy, SacrificeSource) operation: {e}"
            ))
        })?;
        Ok(op)
    }
}

/// Source-attachment optional mana payment with `effects` and `declined_effects` (sv=18, 1 node).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SourceAttachmentOptionalManaSpec {
    pub schema_version: u16,
    pub player: String,
    pub source_relation: String,
    pub source_required_card_type: String,
    pub source_schema_version: u16,
    pub generic: u16,
    pub colored: [u16; 6],
    pub effects: Vec<Value>,
    pub declined_effects: Vec<Value>,
}

impl SourceAttachmentOptionalManaSpec {
    pub fn validate(&self) -> LoweringResult<()> {
        if self.schema_version != 18 {
            return Err(err(format!(
                "source_attachment optional mana payment requires schema_version 18, got {}",
                self.schema_version
            )));
        }
        if self.player != CONTROLLER_SENTINEL {
            return Err(err(format!(
                "source_attachment optional mana payment requires player `{CONTROLLER_SENTINEL}`, got `{}`",
                self.player
            )));
        }
        if self.source_schema_version != 2 {
            return Err(err(format!(
                "source_attachment.schema_version must be 2, got {}",
                self.source_schema_version
            )));
        }
        if self.source_relation != "enchanted_object" {
            return Err(err(format!(
                "source_attachment.relation must be `enchanted_object`, got `{}`",
                self.source_relation
            )));
        }
        if self.source_required_card_type.trim().is_empty() {
            return Err(err(
                "source_attachment.required_card_type must be non-empty",
            ));
        }
        if self.generic == 0 && self.colored == [0; 6] {
            return Err(err(
                "source_attachment optional mana payment cost must be non-zero",
            ));
        }
        if self.effects.is_empty() {
            return Err(err(
                "source_attachment optional mana payment requires non-empty `effects`",
            ));
        }
        if self.declined_effects.is_empty() {
            return Err(err(
                "source_attachment optional mana payment requires non-empty `declined_effects`",
            ));
        }
        Ok(())
    }
}

// ---------------------------------------------------------------------------
// Shared strict JSON validation helpers
// ---------------------------------------------------------------------------

use super::context::require_v6_version as require_v6;

fn expect_obj<'a>(value: &'a Value, label: &str) -> LoweringResult<&'a Map<String, Value>> {
    value
        .as_object()
        .ok_or_else(|| err(format!("{label} must be a JSON object")))
}

fn expect_exact_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    if map.len() != expected.len() || !expected.iter().all(|k| map.contains_key(*k)) {
        return Err(err(format!(
            "{label} requires exact keys {expected:?}, got {:?}",
            map.keys().collect::<Vec<_>>()
        )));
    }
    Ok(())
}

fn require_controller_and_source(player: &str, source: &str, label: &str) -> LoweringResult<()> {
    if player != CONTROLLER_SENTINEL {
        return Err(err(format!(
            "{label} requires player `{CONTROLLER_SENTINEL}`, got `{player}`"
        )));
    }
    if source != SOURCE_SENTINEL {
        return Err(err(format!(
            "{label} requires source `{SOURCE_SENTINEL}`, got `{source}`"
        )));
    }
    Ok(())
}

fn parse_mana_cost_strict(map: &Map<String, Value>, label: &str) -> LoweringResult<ManaCost> {
    expect_exact_keys(map, &MANA_ALL_KEYS, label)?;
    let generic = exact_u16(&map["GENERIC"], &format!("{label}.GENERIC"))?;
    let mut colored = [0u16; 6];
    for (idx, key) in MANA_COLOR_KEYS.iter().enumerate() {
        colored[idx] = exact_u16(&map[*key], &format!("{label}.{key}"))?;
    }
    Ok(ManaCost { generic, colored })
}

fn validate_predicate_envelope(value: &Value, label: &str) -> LoweringResult<()> {
    let map = expect_obj(value, label)?;
    expect_exact_keys(map, EXPECTED_PREDICATE_KEYS, label)?;
    let _ = exact_bool(
        &map["include_phased_out"],
        &format!("{label}.include_phased_out"),
    )?;
    for key in [
        "colors_all",
        "colors_any",
        "excluded_types",
        "keywords_all",
        "subtypes_all",
        "supertypes_all",
        "types_all",
        "types_any",
        "zones",
    ] {
        let arr = map[key]
            .as_array()
            .ok_or_else(|| err(format!("{label}.{key} must be a JSON array")))?;
        for (i, item) in arr.iter().enumerate() {
            let _ = exact_str(item, &format!("{label}.{key}[{i}]"))?;
        }
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// Public strict entrypoints (schema_version >= 6 gated)
// ---------------------------------------------------------------------------

/// Inspect and lower or strictly parse a source-bearing
/// `offer_optional_mana_payment` instruction.
///
/// Rejects `schema_version < 6` and any non-empty `targets` slice.
pub fn lower_source_sacrifice_optional_payment(
    ctx_schema_version: u16,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<SourceSacrificeOutcome> {
    require_v6(
        ctx_schema_version,
        "offer_optional_mana_payment (sacrifice source)",
    )?;
    if !targets.is_empty() {
        return Err(err(
            "offer_optional_mana_payment (sacrifice source) does not accept targets",
        ));
    }
    let op_name = exact_str(
        map.get("op")
            .ok_or_else(|| err("offer_optional_mana_payment missing `op`"))?,
        "offer_optional_mana_payment.op",
    )?;
    if op_name != OP_NAME {
        return Err(err(format!("expected op `{OP_NAME}`, got `{op_name}`")));
    }

    if map.contains_key("alternative_mana_price") {
        let spec = parse_alternative_mana_price(ctx_schema_version, map)?;
        return Ok(SourceSacrificeOutcome::NeedsRuntimeVariant(
            SourceSacrificeUpkeepSpec::AlternativeManaPrice(spec),
        ));
    }
    if map.contains_key("cumulative_payment") {
        let spec = parse_cumulative_payment(ctx_schema_version, map)?;
        return Ok(SourceSacrificeOutcome::NeedsRuntimeVariant(
            SourceSacrificeUpkeepSpec::CumulativePayment(spec),
        ));
    }
    if map.contains_key("counter_payment") {
        let spec = parse_counter_payment(ctx_schema_version, map)?;
        return Ok(SourceSacrificeOutcome::NeedsRuntimeVariant(
            SourceSacrificeUpkeepSpec::CounterPayment(spec),
        ));
    }
    if map.contains_key("upkeep_effect_cost") {
        let spec = parse_upkeep_effect_cost(ctx_schema_version, map)?;
        return Ok(SourceSacrificeOutcome::NeedsRuntimeVariant(
            SourceSacrificeUpkeepSpec::UpkeepEffectCost(spec),
        ));
    }
    if map.contains_key("upkeep_graveyard_library_cost") {
        let spec = parse_upkeep_graveyard_library_cost(ctx_schema_version, map)?;
        return Ok(SourceSacrificeOutcome::NeedsRuntimeVariant(
            SourceSacrificeUpkeepSpec::UpkeepGraveyardLibraryCost(spec),
        ));
    }
    if map.contains_key("energy_cost") {
        let spec = parse_energy_upkeep_cost(ctx_schema_version, map)?;
        return Ok(SourceSacrificeOutcome::Lowered(spec.into_operation()?));
    }
    if matches!(map.get("source"), Some(Value::Object(_))) {
        let spec = parse_source_attachment_optional_mana(ctx_schema_version, map)?;
        return Ok(SourceSacrificeOutcome::NeedsRuntimeVariant(
            SourceSacrificeUpkeepSpec::SourceAttachmentOptionalMana(spec),
        ));
    }

    let spec = parse_mana_unless_sacrifice_source(ctx_schema_version, map)?;
    Ok(SourceSacrificeOutcome::Lowered(spec.into_operation()?))
}

/// Strictly parse the standard 5-key mana-payment-unless-sacrifice-source shape (55 nodes).
pub fn parse_mana_unless_sacrifice_source(
    ctx_schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<ManaUnlessSacrificeSourceSpec> {
    require_v6(ctx_schema_version, "mana_unless_sacrifice_source")?;
    expect_exact_keys(map, STANDARD_KEYS, "mana_unless_sacrifice_source")?;
    if exact_str(&map["op"], "mana_unless_sacrifice_source.op")? != OP_NAME {
        return Err(err(format!("expected op `{OP_NAME}`")));
    }
    let schema_version = exact_u16(
        &map["schema_version"],
        "mana_unless_sacrifice_source.schema_version",
    )?;
    let player = exact_str(&map["player"], "mana_unless_sacrifice_source.player")?.to_string();
    let source = exact_str(&map["source"], "mana_unless_sacrifice_source.source")?.to_string();
    let payment = expect_obj(&map["payment"], "mana_unless_sacrifice_source.payment")?;
    expect_exact_keys(
        payment,
        PAYMENT_KEYS,
        "mana_unless_sacrifice_source.payment",
    )?;
    let payment_schema_version = exact_u16(
        &payment["schema_version"],
        "mana_unless_sacrifice_source.payment.schema_version",
    )?;
    if exact_str(
        &payment["kind"],
        "mana_unless_sacrifice_source.payment.kind",
    )? != "mana"
    {
        return Err(err(
            "mana_unless_sacrifice_source requires payment.kind `mana`",
        ));
    }
    if !payment["predicate"].is_null() {
        return Err(err(
            "mana_unless_sacrifice_source requires payment.predicate to be null",
        ));
    }
    let amount = exact_u32(
        &payment["amount"],
        "mana_unless_sacrifice_source.payment.amount",
    )?;
    let reqs = expect_obj(
        &payment["requirements"],
        "mana_unless_sacrifice_source.payment.requirements",
    )?;
    let price = parse_mana_cost_strict(reqs, "mana_unless_sacrifice_source.payment.requirements")?;
    let spec = ManaUnlessSacrificeSourceSpec {
        schema_version,
        player,
        source,
        payment_schema_version,
        amount,
        generic: price.generic,
        colored: price.colored,
    };
    spec.validate()?;
    Ok(spec)
}

pub fn parse_alternative_mana_price(
    ctx_schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<AlternativeManaPriceSpec> {
    require_v6(ctx_schema_version, "alternative_mana_price")?;
    expect_exact_keys(map, ALT_MANA_OUTER_KEYS, "alternative_mana_price")?;
    let schema_version = exact_u16(
        &map["schema_version"],
        "alternative_mana_price.schema_version",
    )?;
    let player = exact_str(&map["player"], "alternative_mana_price.player")?.to_string();
    let source = exact_str(&map["source"], "alternative_mana_price.source")?.to_string();
    let inner = expect_obj(
        &map["alternative_mana_price"],
        "alternative_mana_price.alternative_mana_price",
    )?;
    expect_exact_keys(
        inner,
        ALT_MANA_INNER_KEYS,
        "alternative_mana_price.alternative_mana_price",
    )?;
    let inner_schema_version = exact_u16(
        &inner["schema_version"],
        "alternative_mana_price.alternative_mana_price.schema_version",
    )?;
    let colors_arr = inner["colors"]
        .as_array()
        .ok_or_else(|| err("alternative_mana_price.colors must be an array"))?;
    let mut colors = Vec::with_capacity(colors_arr.len());
    for (i, item) in colors_arr.iter().enumerate() {
        colors.push(exact_str(item, &format!("alternative_mana_price.colors[{i}]"))?.to_string());
    }
    let spec = AlternativeManaPriceSpec {
        schema_version,
        inner_schema_version,
        player,
        source,
        colors,
    };
    spec.validate()?;
    Ok(spec)
}

pub fn parse_cumulative_payment(
    ctx_schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<CumulativePaymentSpec> {
    require_v6(ctx_schema_version, "cumulative_payment")?;
    expect_exact_keys(map, CUMULATIVE_OUTER_KEYS, "cumulative_payment")?;
    let schema_version = exact_u16(&map["schema_version"], "cumulative_payment.schema_version")?;
    let player = exact_str(&map["player"], "cumulative_payment.player")?.to_string();
    let source = exact_str(&map["source"], "cumulative_payment.source")?.to_string();
    let inner = expect_obj(
        &map["cumulative_payment"],
        "cumulative_payment.cumulative_payment",
    )?;
    expect_exact_keys(
        inner,
        CUMULATIVE_INNER_KEYS,
        "cumulative_payment.cumulative_payment",
    )?;
    let inner_schema_version = exact_u16(
        &inner["schema_version"],
        "cumulative_payment.cumulative_payment.schema_version",
    )?;
    let pay = expect_obj(
        &inner["payment_per_age"],
        "cumulative_payment.payment_per_age",
    )?;
    expect_exact_keys(pay, PAYMENT_KEYS, "cumulative_payment.payment_per_age")?;
    let payment_schema_version = exact_u16(
        &pay["schema_version"],
        "cumulative_payment.payment_per_age.schema_version",
    )?;
    if !pay["requirements"].is_null() {
        return Err(err(
            "cumulative_payment.payment_per_age.requirements must be null",
        ));
    }
    let kind = match exact_str(&pay["kind"], "cumulative_payment.payment_per_age.kind")? {
        "sacrifice" => CumulativePaymentKind::Sacrifice,
        "discard" => CumulativePaymentKind::Discard,
        other => {
            return Err(err(format!(
                "cumulative_payment.payment_per_age.kind unsupported: `{other}`"
            )));
        }
    };
    let amount = exact_u32(&pay["amount"], "cumulative_payment.payment_per_age.amount")?;
    let predicate = pay["predicate"].clone();
    let spec = CumulativePaymentSpec {
        schema_version,
        inner_schema_version,
        payment_schema_version,
        player,
        source,
        kind,
        amount,
        predicate,
    };
    spec.validate()?;
    Ok(spec)
}

pub fn parse_counter_payment(
    ctx_schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<CounterPaymentSpec> {
    require_v6(ctx_schema_version, "counter_payment")?;
    expect_exact_keys(map, COUNTER_OUTER_KEYS, "counter_payment")?;
    let schema_version = exact_u16(&map["schema_version"], "counter_payment.schema_version")?;
    let player = exact_str(&map["player"], "counter_payment.player")?.to_string();
    let source = exact_str(&map["source"], "counter_payment.source")?.to_string();
    let inner = expect_obj(&map["counter_payment"], "counter_payment.counter_payment")?;
    expect_exact_keys(inner, COUNTER_INNER_KEYS, "counter_payment.counter_payment")?;
    let inner_schema_version = exact_u16(
        &inner["schema_version"],
        "counter_payment.counter_payment.schema_version",
    )?;
    let counter_name =
        exact_str(&inner["counter_name"], "counter_payment.counter_name")?.to_string();
    let recipient_scope =
        match exact_str(&inner["recipient_scope"], "counter_payment.recipient_scope")? {
            "source" => CounterPaymentScope::Source,
            "opponent_creature" => CounterPaymentScope::OpponentCreature,
            other => {
                return Err(err(format!(
                    "counter_payment.recipient_scope unsupported: `{other}`"
                )));
            }
        };
    let spec = CounterPaymentSpec {
        schema_version,
        inner_schema_version,
        player,
        source,
        counter_name,
        recipient_scope,
    };
    spec.validate()?;
    Ok(spec)
}

pub fn parse_upkeep_effect_cost(
    ctx_schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<UpkeepEffectCostSpec> {
    require_v6(ctx_schema_version, "upkeep_effect_cost")?;
    expect_exact_keys(map, UPKEEP_EFFECT_OUTER_KEYS, "upkeep_effect_cost")?;
    let schema_version = exact_u16(&map["schema_version"], "upkeep_effect_cost.schema_version")?;
    let player = exact_str(&map["player"], "upkeep_effect_cost.player")?.to_string();
    let source = exact_str(&map["source"], "upkeep_effect_cost.source")?.to_string();
    let inner = expect_obj(
        &map["upkeep_effect_cost"],
        "upkeep_effect_cost.upkeep_effect_cost",
    )?;
    expect_exact_keys(
        inner,
        UPKEEP_EFFECT_INNER_KEYS,
        "upkeep_effect_cost.upkeep_effect_cost",
    )?;
    let inner_schema_version = exact_u16(
        &inner["schema_version"],
        "upkeep_effect_cost.upkeep_effect_cost.schema_version",
    )?;
    let kind = match exact_str(&inner["kind"], "upkeep_effect_cost.kind")? {
        "add_mana" => UpkeepEffectCostKind::AddMana,
        "opponent_life_gain" => UpkeepEffectCostKind::OpponentLifeGain,
        other => {
            return Err(err(format!(
                "upkeep_effect_cost.kind unsupported: `{other}`"
            )));
        }
    };
    let color = if inner["color"].is_null() {
        None
    } else {
        Some(exact_str(&inner["color"], "upkeep_effect_cost.color")?.to_string())
    };
    let unit_amount = exact_u32(&inner["unit_amount"], "upkeep_effect_cost.unit_amount")?;
    let spec = UpkeepEffectCostSpec {
        schema_version,
        inner_schema_version,
        player,
        source,
        kind,
        color,
        unit_amount,
    };
    spec.validate()?;
    Ok(spec)
}

pub fn parse_upkeep_graveyard_library_cost(
    ctx_schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<UpkeepGraveyardLibraryCostSpec> {
    require_v6(ctx_schema_version, "upkeep_graveyard_library_cost")?;
    expect_exact_keys(
        map,
        UPKEEP_GY_LIB_OUTER_KEYS,
        "upkeep_graveyard_library_cost",
    )?;
    let schema_version = exact_u16(
        &map["schema_version"],
        "upkeep_graveyard_library_cost.schema_version",
    )?;
    let player = exact_str(&map["player"], "upkeep_graveyard_library_cost.player")?.to_string();
    let source = exact_str(&map["source"], "upkeep_graveyard_library_cost.source")?.to_string();
    let inner = expect_obj(
        &map["upkeep_graveyard_library_cost"],
        "upkeep_graveyard_library_cost.upkeep_graveyard_library_cost",
    )?;
    expect_exact_keys(
        inner,
        UPKEEP_GY_LIB_INNER_KEYS,
        "upkeep_graveyard_library_cost.upkeep_graveyard_library_cost",
    )?;
    let inner_schema_version = exact_u16(
        &inner["schema_version"],
        "upkeep_graveyard_library_cost.upkeep_graveyard_library_cost.schema_version",
    )?;
    let unit_size = exact_u32(
        &inner["unit_size"],
        "upkeep_graveyard_library_cost.unit_size",
    )?;
    let spec = UpkeepGraveyardLibraryCostSpec {
        schema_version,
        inner_schema_version,
        player,
        source,
        unit_size,
    };
    spec.validate()?;
    Ok(spec)
}

pub fn parse_energy_upkeep_cost(
    ctx_schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<EnergyUpkeepCostSpec> {
    require_v6(ctx_schema_version, "energy_cost upkeep")?;
    expect_exact_keys(map, ENERGY_OUTER_KEYS, "energy_cost upkeep")?;
    let schema_version = exact_u16(&map["schema_version"], "energy_cost upkeep.schema_version")?;
    let player = exact_str(&map["player"], "energy_cost upkeep.player")?.to_string();
    let source = exact_str(&map["source"], "energy_cost upkeep.source")?.to_string();
    let energy_cost = exact_u32(&map["energy_cost"], "energy_cost upkeep.energy_cost")?;
    let spec = EnergyUpkeepCostSpec {
        schema_version,
        player,
        source,
        energy_cost,
    };
    spec.validate()?;
    Ok(spec)
}

pub fn parse_source_attachment_optional_mana(
    ctx_schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<SourceAttachmentOptionalManaSpec> {
    require_v6(
        ctx_schema_version,
        "source_attachment optional mana payment",
    )?;
    expect_exact_keys(
        map,
        SOURCE_ATTACHMENT_OUTER_KEYS,
        "source_attachment optional mana payment",
    )?;
    let schema_version = exact_u16(
        &map["schema_version"],
        "source_attachment optional mana payment.schema_version",
    )?;
    let player = exact_str(
        &map["player"],
        "source_attachment optional mana payment.player",
    )?
    .to_string();
    let src_obj = expect_obj(
        &map["source"],
        "source_attachment optional mana payment.source",
    )?;
    expect_exact_keys(
        src_obj,
        SOURCE_ATTACHMENT_INNER_KEYS,
        "source_attachment optional mana payment.source",
    )?;
    if exact_str(&src_obj["kind"], "source_attachment.kind")? != "source_attachment" {
        return Err(err("source.kind must be `source_attachment`"));
    }
    let source_relation =
        exact_str(&src_obj["relation"], "source_attachment.relation")?.to_string();
    let source_required_card_type = exact_str(
        &src_obj["required_card_type"],
        "source_attachment.required_card_type",
    )?
    .to_string();
    let source_schema_version = exact_u16(
        &src_obj["schema_version"],
        "source_attachment.schema_version",
    )?;

    let cost_map = expect_obj(&map["cost"], "source_attachment optional mana payment.cost")?;
    let cost_price =
        parse_mana_cost_strict(cost_map, "source_attachment optional mana payment.cost")?;
    let pay = expect_obj(
        &map["payment"],
        "source_attachment optional mana payment.payment",
    )?;
    expect_exact_keys(
        pay,
        PAYMENT_KEYS,
        "source_attachment optional mana payment.payment",
    )?;
    if exact_u16(&pay["schema_version"], "payment.schema_version")? != 2
        || exact_str(&pay["kind"], "payment.kind")? != "mana"
        || exact_u32(&pay["amount"], "payment.amount")? != 1
        || !pay["predicate"].is_null()
    {
        return Err(err(
            "source_attachment optional mana payment requires v2 mana payment with amount 1 and null predicate",
        ));
    }
    let reqs = expect_obj(&pay["requirements"], "payment.requirements")?;
    let pay_price = parse_mana_cost_strict(reqs, "payment.requirements")?;
    if cost_price != pay_price {
        return Err(err(
            "source_attachment optional mana payment `cost` does not match `payment.requirements`",
        ));
    }
    let effects = map["effects"]
        .as_array()
        .ok_or_else(|| err("source_attachment optional mana payment `effects` must be an array"))?
        .clone();
    let declined_effects = map["declined_effects"]
        .as_array()
        .ok_or_else(|| {
            err("source_attachment optional mana payment `declined_effects` must be an array")
        })?
        .clone();

    let spec = SourceAttachmentOptionalManaSpec {
        schema_version,
        player,
        source_relation,
        source_required_card_type,
        source_schema_version,
        generic: cost_price.generic,
        colored: cost_price.colored,
        effects,
        declined_effects,
    };
    spec.validate()?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Focused unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn as_map(v: Value) -> Map<String, Value> {
        v.as_object().expect("object").clone()
    }

    #[test]
    fn standard_mana_unless_sacrifice_source_lowers_phantasmal_and_aura_flux() {
        let phantasmal = as_map(json!({
            "op": "offer_optional_mana_payment",
            "payment": {
                "amount": 1,
                "kind": "mana",
                "predicate": null,
                "requirements": { "B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 1, "W": 0 },
                "schema_version": 2
            },
            "player": "$controller",
            "schema_version": 3,
            "source": "$source.zone_object"
        }));
        match lower_source_sacrifice_optional_payment(6, &phantasmal, &[]).expect("lowers") {
            SourceSacrificeOutcome::Lowered(Operation::OfferOptionalManaPayment {
                payer,
                price,
                then_body,
                else_body,
            }) => {
                assert_eq!(payer, RecipientRef::Controller);
                assert_eq!(price.generic, 0);
                assert_eq!(price.colored, [0, 1, 0, 0, 0, 0]);
                assert!(then_body.is_empty());
                assert_eq!(else_body, vec![Operation::SacrificeSource]);
            }
            other => panic!("unexpected outcome: {other:?}"),
        }

        let aura_flux = as_map(json!({
            "op": "offer_optional_mana_payment",
            "payment": {
                "amount": 1,
                "kind": "mana",
                "predicate": null,
                "requirements": { "B": 0, "C": 0, "G": 0, "GENERIC": 2, "R": 0, "U": 0, "W": 0 },
                "schema_version": 2
            },
            "player": "$controller",
            "schema_version": 3,
            "source": "$source.zone_object"
        }));
        assert!(matches!(
            lower_source_sacrifice_optional_payment(6, &aura_flux, &[]).expect("lowers"),
            SourceSacrificeOutcome::Lowered(Operation::OfferOptionalManaPayment {
                price: ManaCost {
                    generic: 2,
                    colored: [0, 0, 0, 0, 0, 0]
                },
                ..
            })
        ));
    }

    #[test]
    fn schema_v6_gate_and_target_rejection_fail_closed() {
        let valid = as_map(json!({
            "op": "offer_optional_mana_payment",
            "payment": {
                "amount": 1,
                "kind": "mana",
                "predicate": null,
                "requirements": { "B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0 },
                "schema_version": 2
            },
            "player": "$controller",
            "schema_version": 3,
            "source": "$source.zone_object"
        }));
        assert!(lower_source_sacrifice_optional_payment(5, &valid, &[]).is_err());
        assert!(
            lower_source_sacrifice_optional_payment(6, &valid, &[TargetRequirement::Player])
                .is_err()
        );
    }

    #[test]
    fn rejects_zero_mana_cost_and_extra_keys() {
        let zero = as_map(json!({
            "op": "offer_optional_mana_payment",
            "payment": {
                "amount": 1,
                "kind": "mana",
                "predicate": null,
                "requirements": { "B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0 },
                "schema_version": 2
            },
            "player": "$controller",
            "schema_version": 3,
            "source": "$source.zone_object"
        }));
        assert!(parse_mana_unless_sacrifice_source(6, &zero).is_err());

        let extra_key = as_map(json!({
            "op": "offer_optional_mana_payment",
            "payment": {
                "amount": 1,
                "kind": "mana",
                "predicate": null,
                "requirements": { "B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0 },
                "schema_version": 2
            },
            "player": "$controller",
            "schema_version": 3,
            "source": "$source.zone_object",
            "extra": true
        }));
        assert!(parse_mana_unless_sacrifice_source(6, &extra_key).is_err());
    }

    #[test]
    fn non_standard_upkeep_variants_parse_into_typed_specs() {
        let alt = as_map(json!({
            "alternative_mana_price": { "colors": ["W", "U"], "schema_version": 1 },
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 9,
            "source": "$source.zone_object"
        }));
        assert!(matches!(
            lower_source_sacrifice_optional_payment(6, &alt, &[]).expect("alt"),
            SourceSacrificeOutcome::NeedsRuntimeVariant(
                SourceSacrificeUpkeepSpec::AlternativeManaPrice(_)
            )
        ));

        let counter = as_map(json!({
            "counter_payment": { "counter_name": "-1/-1", "recipient_scope": "source", "schema_version": 1 },
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 8,
            "source": "$source.zone_object"
        }));
        assert!(matches!(
            lower_source_sacrifice_optional_payment(6, &counter, &[]).expect("counter"),
            SourceSacrificeOutcome::NeedsRuntimeVariant(SourceSacrificeUpkeepSpec::CounterPayment(
                _
            ))
        ));

        let effect = as_map(json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 10,
            "source": "$source.zone_object",
            "upkeep_effect_cost": { "color": "R", "kind": "add_mana", "schema_version": 1, "unit_amount": 1 }
        }));
        assert!(matches!(
            lower_source_sacrifice_optional_payment(6, &effect, &[]).expect("effect"),
            SourceSacrificeOutcome::NeedsRuntimeVariant(
                SourceSacrificeUpkeepSpec::UpkeepEffectCost(_)
            )
        ));

        let gy_lib = as_map(json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 11,
            "source": "$source.zone_object",
            "upkeep_graveyard_library_cost": { "schema_version": 1, "unit_size": 2 }
        }));
        assert!(matches!(
            lower_source_sacrifice_optional_payment(6, &gy_lib, &[]).expect("gy_lib"),
            SourceSacrificeOutcome::NeedsRuntimeVariant(
                SourceSacrificeUpkeepSpec::UpkeepGraveyardLibraryCost(_)
            )
        ));

        let energy = as_map(json!({
            "energy_cost": 1,
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 63,
            "source": "$source.zone_object"
        }));
        match lower_source_sacrifice_optional_payment(6, &energy, &[]).expect("energy") {
            SourceSacrificeOutcome::Lowered(Operation::OfferOptionalPayment {
                payer,
                cost,
                then_body,
                else_body,
                mandatory,
            }) => {
                assert_eq!(payer, RecipientRef::Controller);
                assert_eq!(cost, OptionalPaymentCost::PayEnergy { amount: 1 });
                assert!(then_body.is_empty());
                assert_eq!(else_body, vec![Operation::SacrificeSource]);
                assert!(!mandatory);
            }
            other => panic!("unexpected energy outcome: {other:?}"),
        }
    }

    #[test]
    fn cumulative_payment_and_invalid_upkeep_effect_color_validated() {
        let cum = as_map(json!({
            "cumulative_payment": {
                "payment_per_age": {
                    "amount": 1,
                    "kind": "sacrifice",
                    "predicate": {
                        "colors_all": [],
                        "colors_any": [],
                        "controller": "$controller",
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
                    },
                    "requirements": null,
                    "schema_version": 2
                },
                "schema_version": 1
            },
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 7,
            "source": "$source.zone_object"
        }));
        assert!(matches!(
            lower_source_sacrifice_optional_payment(6, &cum, &[]).expect("cum"),
            SourceSacrificeOutcome::NeedsRuntimeVariant(
                SourceSacrificeUpkeepSpec::CumulativePayment(_)
            )
        ));

        let bad_effect = as_map(json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 10,
            "source": "$source.zone_object",
            "upkeep_effect_cost": { "color": "R", "kind": "opponent_life_gain", "schema_version": 1, "unit_amount": 1 }
        }));
        assert!(parse_upkeep_effect_cost(6, &bad_effect).is_err());
    }
}
