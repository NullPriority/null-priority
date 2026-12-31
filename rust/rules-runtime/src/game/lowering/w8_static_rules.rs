//! W8_HOOKLIST: Wave 8 Batch 2C additive static rules submodule (zero-compile, not yet wired).
//!
//! Target handlers (70 total occurrences / 65 commander-legal in current `corpus_enriched_jsonl`;
//! W8-17 audit tracked 49 commander-legal headline staples):
//! 1. `ability.static.trigger-participation.v2` (28 total / 28 cmd — *Katara, the Fearless*,
//!    *Echoes of Eternity*, *Harmonic Prodigy*, *Ancient Greenwarden*, *Cloud, Midgar Mercenary*,
//!    *Twinflame Travelers*, *Delney, Streetwise Lookout*, *Isshin, Two Heavens as One*,
//!    *Windcrag Siege*, *Gandalf the White*, *Teysa Karlov*, *Yarok, the Desecrated*, etc.)
//! 2. `ability.static.counter-prohibition.v1` (10 total / 10 cmd — *Solemnity*,
//!    *Melira, Sylvok Outcast*, *Blightbeetle*, *Melira's Keepers*, *Tatterkite*,
//!    *Blossombind*, *Fear of Sleep Paralysis*, *Darksteel Angel*)
//! 3. `ability.static.trigger-prohibition.v2` (7 total / 7 cmd — *Elesh Norn, Mother of Machines*,
//!    *Doorkeeper Thrull*, *Hushbringer*, *Torpor Orb*, *Hushwing Gryff*, *Tocatli Honor Guard*,
//!    *Karn, Argent Defender*)
//! 4. `ability.static.legend-rule-exemption.v1` (9 total / 8 cmd — *Mirror Box*,
//!    *Sakashima of a Thousand Faces*, *The Master, Multiplied*, *Cadric, Soul Kindler*,
//!    *Mirror Gallery*, *Council of Reeds*, *Sliver Gravemother*, *Spider-Verse*)
//! 5. `ability.static.all-colors-characteristic-definition.v1` (9 total / 5 cmd —
//!    *Sphinx of the Guildpact*, *Transguild Courier*, *Fallaji Wayfarer*, etc.)
//! 6. `ability.static.fixed-creature-subtypes-definition.v1` (4 total / 4 cmd —
//!    *Veteran Adventurer*, *Burakos, Party Leader*, *Stonework Packbeast*, *Tajuru Paragon*)
//! 7. `ability.trigger.ward.fixed-mana-and-life.v1` (3 total / 3 cmd —
//!    *Gisa, the Hellraiser*, *Ovika, Enigma Goliath*, *Captain Howler, Sea Scourge*)
//!
//! Exact integration hooks:
//! - `rust/rules-runtime/src/game/lowering/mod.rs`:
//!   - Add `pub mod w8_static_rules;` next to the other lowering submodules.
//! - `rust/rules-runtime/src/game/lowering/continuous.rs`:
//!   - Inside `if ability.event == EVENT_CONTINUOUS` (around line 7117, beside
//!     `HANDLER_TRIGGER_MULTIPLIER`), delegate to:
//!     `if let Some(spec) = super::w8_static_rules::try_lower_w8_static_rule(ctx, ability)? { ... }`
//!     covering battlefield static rules AND `active_zone == "all"` CDAs
//!     (`all-colors-characteristic-definition.v1`, `fixed-creature-subtypes-definition.v1`).
//!   - Inside `lower_granted_ability` `"ward"` match (around lines 1168-1208), add arm `5 =>`
//!     for `has_exact_keys(val, &["schema_version", "generic_cost", "life_payment"], ...)`
//!     returning `GrantedAbility::WardGenericAndLife { mana_cost, life }` (mirroring
//!     `WardManaAndLifeSpec`).
//! - `rust/rules-runtime/src/game/artifacts/program.rs` & `artifacts/continuous.rs`:
//!   - Add `AbilityKind` variants (all returning `true` from `requires_v6()`):
//!     - `TriggerParticipationV2 { spec: TriggerParticipationV2Spec }` -> `"trigger_participation_v2"`
//!     - `TriggerProhibitionV2 { spec: TriggerProhibitionV2Spec }` -> `"trigger_prohibition_v2"`
//!     - `CounterProhibition { spec: CounterProhibitionSpec }` -> `"counter_prohibition"`
//!     - `LegendRuleExemption { spec: LegendRuleExemptionSpec }` -> `"legend_rule_exemption"`
//!     - `AllColorsCharacteristicDefinition` -> `"all_colors_characteristic_definition"`
//!     - `FixedCreatureSubtypesDefinition { spec: FixedCreatureSubtypesCdaSpec }` -> `"fixed_creature_subtypes_definition"`
//!     - `WardManaAndLife { spec: WardManaAndLifeSpec }` -> `"ward_mana_and_life"` (or fold into
//!       `GrantedAbility::WardGenericAndLife { mana_cost: u32, life: u32 }` in `artifacts/continuous.rs`
//!       alongside `WardGeneric`, `WardLife`, `WardSacrificePermanent` at lines 273-275).
//! - `rust/rules-runtime/src/game/events/occurrences.rs`:
//!   - Inside `trigger_multiplier_additional_count` (around line 1194), also evaluate
//!     `AbilityKind::TriggerParticipationV2` (returning `+1` per matching active permanent
//!     controlled by `spec.controller` when `catalog.schema_version() >= 6`).
//!   - Before enqueueing in `enqueue_discovery_with_multipliers` (line 1311) and
//!     `enqueue_discoveries_with_multipliers` (line 1341), check active battlefield
//!     `AbilityKind::TriggerProhibitionV2` across ALL players' unphased face-up permanents
//!     (and controller-relative check for `prevent_opponent_permanent_enters`); if prohibited,
//!     skip enqueueing that trigger discovery (CR 603.2 / Torpor Orb / Elesh Norn / Hushbringer).
//! - Downstream runtime hooks (beyond this lowering module):
//!   - Counter placement/removal choke points: enforce `CounterProhibitionSpec` (CR 614.12 / 122.6).
//!   - State-based actions legend rule (CR 704.5j): exempt permanents matching
//!     `LegendRuleExemptionSpec` (`controller` scope for its controller, `global` for all seats).
//!   - Characteristic layers (CR 604.3 / 613.1d–e): apply `AllColorsCharacteristicDefinition`
//!     in all zones (Layer 5: W/U/B/R/G) and `FixedCreatureSubtypesDefinition` in all zones
//!     (Layer 4: adds listed subtypes while preserving existing types/subtypes).
//!
//! Intentionally fails closed on:
//! - `schema_version < 6` for every handler in this module
//! - Non-`"continuous"` outer `ability.event` or `handler.event`
//! - Non-empty `ability.effects`, or any `destination`/`event_condition`/`target_schema`/`cost_schema`/`trigger_limit`
//! - Wrong `active_zone` (`"all"` required for both CDAs; `"battlefield"` required for the other 5)
//! - Missing required capability tags (including extra caps for `attached`, `opponent_removal`, and `Mardu`)
//! - Non-exact handler/fragment/value keys, wrong fragment `kind`, or wrong schema versions
//! - Invalid subtype/counter_name/type/relation/target_kind/scope/ward-payment combinations
//! - Invalid or non-battlefield `legend_rule_exemption` predicates

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{
    LoweringContext, LoweringError, LoweringResult, exact_str, exact_str_list, exact_u32,
    exact_u64, has_exact_keys, require_version_one,
};
use super::input::AbilityIR;
use super::predicates::{lower_object_predicate_ext, normalize_counter_name, parse_card_type};
use crate::game::artifacts::CardType;
use crate::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use crate::game::state::Zone;

pub const EVENT_CONTINUOUS: &str = "continuous";

pub const HANDLER_TRIGGER_PARTICIPATION_V2: &str = "ability.static.trigger-participation.v2";
pub const HANDLER_COUNTER_PROHIBITION_V1: &str = "ability.static.counter-prohibition.v1";
pub const HANDLER_TRIGGER_PROHIBITION_V2: &str = "ability.static.trigger-prohibition.v2";
pub const HANDLER_LEGEND_RULE_EXEMPTION_V1: &str = "ability.static.legend-rule-exemption.v1";
pub const HANDLER_ALL_COLORS_CDA_V1: &str =
    "ability.static.all-colors-characteristic-definition.v1";
pub const HANDLER_FIXED_CREATURE_SUBTYPES_CDA_V1: &str =
    "ability.static.fixed-creature-subtypes-definition.v1";
pub const HANDLER_WARD_MANA_AND_LIFE_V1: &str = "ability.trigger.ward.fixed-mana-and-life.v1";

pub const CAP_TRIGGER_PARTICIPATION_V2: &str = "trigger.participation.typed_source_event";
pub const CAP_MARDU_ATTACK_MULTIPLIER: &str = "trigger.participation.mardu_attack_multiplier";
pub const CAP_MARDU_JESKAI_DESIGNATION: &str = "zone.entry.mardu_jeskai_designation";
pub const CAP_COUNTER_PROHIBITION: &str = "counter.placement.prohibition.static";
pub const CAP_COUNTER_REMOVAL_PROHIBITION: &str = "counter.removal.prohibition.static";
pub const CAP_SOURCE_ATTACHMENT_INFO: &str = "object.reference.source_attachment_information";
pub const CAP_TRIGGER_PROHIBITION_V2: &str = "trigger.participation.prohibition";
pub const CAP_LEGEND_RULE_EXEMPTION: &str = "state_based.legend_rule.fixed_exemption";
pub const CAP_ALL_COLORS_CDA: &str = "continuous.characteristics.all_colors_definition";
pub const CAP_FIXED_CREATURE_SUBTYPES_CDA: &str =
    "continuous.characteristics.fixed_creature_subtypes_definition";
pub const CAP_WARD_MANA_AND_LIFE: &str = "trigger.keyword.ward.fixed_mana_and_life";

const HANDLER_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const FRAGMENT_KEYS: &[&str] = &["kind", "value"];
const TRIGGER_V2_BASE_KEYS: &[&str] = &["predicate", "rule", "schema_version", "subtype"];
const TRIGGER_V2_FACTION_KEYS: &[&str] = &[
    "predicate",
    "required_faction",
    "rule",
    "schema_version",
    "subtype",
];
const COUNTER_PROHIBITION_KEYS: &[&str] = &[
    "counter_name",
    "relation",
    "schema_version",
    "target_kind",
    "types_any",
];
const LEGEND_EXEMPTION_KEYS: &[&str] = &["predicate", "schema_version", "scope"];
const LEGEND_PREDICATE_KEYS: &[&str] = &[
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
const ALL_COLORS_CDA_KEYS: &[&str] = &["schema_version"];
const FIXED_SUBTYPES_CDA_KEYS: &[&str] = &["schema_version", "subtypes"];
const WARD_V5_KEYS: &[&str] = &["generic_cost", "life_payment", "schema_version"];

/// Top-level typed sum covering all Wave 8 Batch 2C static rule specs.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", content = "spec", rename_all = "snake_case", deny_unknown_fields)]
pub enum W8StaticRuleSpec {
    TriggerParticipationV2(TriggerParticipationV2Spec),
    CounterProhibition(CounterProhibitionSpec),
    TriggerProhibitionV2(TriggerProhibitionV2Spec),
    LegendRuleExemption(LegendRuleExemptionSpec),
    AllColorsCda(AllColorsCdaSpec),
    FixedCreatureSubtypesCda(FixedCreatureSubtypesCdaSpec),
    WardManaAndLife(WardManaAndLifeSpec),
}

impl W8StaticRuleSpec {
    pub const fn requires_v6(&self) -> bool {
        true
    }

    pub fn validate(&self) -> LoweringResult<()> {
        match self {
            Self::TriggerParticipationV2(spec) => spec.validate(),
            Self::CounterProhibition(spec) => spec.validate(),
            Self::TriggerProhibitionV2(spec) => spec.validate(),
            Self::LegendRuleExemption(spec) => spec.validate(),
            Self::AllColorsCda(spec) => spec.validate(),
            Self::FixedCreatureSubtypesCda(spec) => spec.validate(),
            Self::WardManaAndLife(spec) => spec.validate(),
        }
    }
}

/// Optional faction gate on `ability.static.trigger-participation.v2` (*Windcrag Siege*).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub enum TriggerParticipationFaction {
    #[serde(rename = "Mardu")]
    Mardu,
}

/// All 22 distinct `rule` values emitted for `ability.static.trigger-participation.v2`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TriggerParticipationRuleV2 {
    AnotherSourceSubtype,
    BorrowedPermanentSource,
    CastOrCopyInstantSorcery,
    ColorlessSpellOrAnotherPermanent,
    ControlledCombatDamagePlayer,
    ControlledCreatureAttacks,
    ControlledEnteringLandOrSubtype,
    ControlledPermanentSource,
    CreatureAttacks,
    CreatureDies,
    EnteringSubtype,
    EquippedCreatureSource,
    EquippedSourceOrAttachedEquipment,
    LandEnters,
    LegendaryCreatureSource,
    LegendaryOrArtifactEntersLeaves,
    NinjaCreatureSource,
    PermanentEnters,
    PlayerDrawsCard,
    PowerAtMostTwoCreatureSource,
    ShamanOrAnotherWizard,
    SourceSubtype,
}

impl TriggerParticipationRuleV2 {
    pub const fn requires_subtype(self) -> bool {
        matches!(
            self,
            Self::AnotherSourceSubtype
                | Self::ControlledEnteringLandOrSubtype
                | Self::EnteringSubtype
                | Self::SourceSubtype
        )
    }

    pub fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "another_source_subtype" => Ok(Self::AnotherSourceSubtype),
            "borrowed_permanent_source" => Ok(Self::BorrowedPermanentSource),
            "cast_or_copy_instant_sorcery" => Ok(Self::CastOrCopyInstantSorcery),
            "colorless_spell_or_another_permanent" => Ok(Self::ColorlessSpellOrAnotherPermanent),
            "controlled_combat_damage_player" => Ok(Self::ControlledCombatDamagePlayer),
            "controlled_creature_attacks" => Ok(Self::ControlledCreatureAttacks),
            "controlled_entering_land_or_subtype" => Ok(Self::ControlledEnteringLandOrSubtype),
            "controlled_permanent_source" => Ok(Self::ControlledPermanentSource),
            "creature_attacks" => Ok(Self::CreatureAttacks),
            "creature_dies" => Ok(Self::CreatureDies),
            "entering_subtype" => Ok(Self::EnteringSubtype),
            "equipped_creature_source" => Ok(Self::EquippedCreatureSource),
            "equipped_source_or_attached_equipment" => Ok(Self::EquippedSourceOrAttachedEquipment),
            "land_enters" => Ok(Self::LandEnters),
            "legendary_creature_source" => Ok(Self::LegendaryCreatureSource),
            "legendary_or_artifact_enters_leaves" => Ok(Self::LegendaryOrArtifactEntersLeaves),
            "ninja_creature_source" => Ok(Self::NinjaCreatureSource),
            "permanent_enters" => Ok(Self::PermanentEnters),
            "player_draws_card" => Ok(Self::PlayerDrawsCard),
            "power_at_most_two_creature_source" => Ok(Self::PowerAtMostTwoCreatureSource),
            "shaman_or_another_wizard" => Ok(Self::ShamanOrAnotherWizard),
            "source_subtype" => Ok(Self::SourceSubtype),
            other => Err(LoweringError::native(format!(
                "unsupported trigger-participation.v2 rule {other:?}"
            ))),
        }
    }
}

/// Typed spec for `ability.static.trigger-participation.v2` (CR 603.2d).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TriggerParticipationV2Spec {
    pub rule: TriggerParticipationRuleV2,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub subtype: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub required_faction: Option<TriggerParticipationFaction>,
}

impl TriggerParticipationV2Spec {
    pub const fn requires_v6(&self) -> bool {
        true
    }

    pub fn validate(&self) -> LoweringResult<()> {
        match (self.rule.requires_subtype(), self.subtype.as_deref()) {
            (true, Some(subtype)) => validate_lowercase_token(subtype, "trigger_participation.subtype")?,
            (true, None) => {
                return Err(LoweringError::native(format!(
                    "trigger-participation.v2 rule {:?} requires a non-empty subtype",
                    self.rule
                )));
            }
            (false, Some(_)) => {
                return Err(LoweringError::native(format!(
                    "trigger-participation.v2 rule {:?} forbids a subtype qualifier",
                    self.rule
                )));
            }
            (false, None) => {}
        }
        if self.required_faction.is_some() && self.rule != TriggerParticipationRuleV2::CreatureAttacks {
            return Err(LoweringError::native(
                "trigger-participation.v2 required_faction is only valid with rule == \"creature_attacks\"",
            ));
        }
        Ok(())
    }
}

/// All 4 distinct `rule` values emitted for `ability.static.trigger-prohibition.v2`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TriggerProhibitionRuleV2 {
    PreventArtifactCreatureEnters,
    PreventCreatureEnters,
    PreventCreatureEntersDies,
    PreventOpponentPermanentEnters,
}

impl TriggerProhibitionRuleV2 {
    pub fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "prevent_artifact_creature_enters" => Ok(Self::PreventArtifactCreatureEnters),
            "prevent_creature_enters" => Ok(Self::PreventCreatureEnters),
            "prevent_creature_enters_dies" => Ok(Self::PreventCreatureEntersDies),
            "prevent_opponent_permanent_enters" => Ok(Self::PreventOpponentPermanentEnters),
            other => Err(LoweringError::native(format!(
                "unsupported trigger-prohibition.v2 rule {other:?}"
            ))),
        }
    }
}

/// Typed spec for `ability.static.trigger-prohibition.v2` (*Torpor Orb*, *Hushbringer*, etc.).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TriggerProhibitionV2Spec {
    pub rule: TriggerProhibitionRuleV2,
}

impl TriggerProhibitionV2Spec {
    pub const fn requires_v6(&self) -> bool {
        true
    }

    pub fn validate(&self) -> LoweringResult<()> {
        Ok(())
    }
}

/// Relation scope for `ability.static.counter-prohibition.v1`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CounterProhibitionRelation {
    Any,
    #[serde(rename = "self")]
    SelfPermanent,
    You,
    Opponent,
    Attached,
    OpponentRemoval,
}

impl CounterProhibitionRelation {
    pub fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "any" => Ok(Self::Any),
            "self" => Ok(Self::SelfPermanent),
            "you" => Ok(Self::You),
            "opponent" => Ok(Self::Opponent),
            "attached" => Ok(Self::Attached),
            "opponent_removal" => Ok(Self::OpponentRemoval),
            other => Err(LoweringError::native(format!(
                "unsupported counter-prohibition relation {other:?}"
            ))),
        }
    }
}

/// Target kind for `ability.static.counter-prohibition.v1`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CounterProhibitionTargetKind {
    Player,
    Permanent,
}

impl CounterProhibitionTargetKind {
    pub fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "player" => Ok(Self::Player),
            "permanent" => Ok(Self::Permanent),
            other => Err(LoweringError::native(format!(
                "unsupported counter-prohibition target_kind {other:?}"
            ))),
        }
    }
}

/// Typed spec for `ability.static.counter-prohibition.v1` (*Solemnity*, *Melira*, *Blightbeetle*, etc.).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CounterProhibitionSpec {
    pub relation: CounterProhibitionRelation,
    pub target_kind: CounterProhibitionTargetKind,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub counter_name: Option<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub types_any: Vec<CardType>,
}

impl CounterProhibitionSpec {
    pub const fn requires_v6(&self) -> bool {
        true
    }

    pub fn validate(&self) -> LoweringResult<()> {
        if let Some(name) = self.counter_name.as_deref() {
            let normalized = normalize_counter_name(name)?;
            if normalized != name {
                return Err(LoweringError::native(format!(
                    "counter-prohibition counter_name must be normalized lowercase, got {name:?}"
                )));
            }
        }
        if self
            .types_any
            .iter()
            .enumerate()
            .any(|(idx, card_type)| self.types_any[..idx].contains(card_type))
        {
            return Err(LoweringError::native(
                "counter-prohibition types_any must contain unique card types",
            ));
        }
        if self
            .types_any
            .iter()
            .any(|t| matches!(t, CardType::Instant | CardType::Sorcery))
        {
            return Err(LoweringError::native(
                "counter-prohibition types_any cannot include non-permanent card types",
            ));
        }
        match self.target_kind {
            CounterProhibitionTargetKind::Player => {
                if !self.types_any.is_empty() {
                    return Err(LoweringError::native(
                        "counter-prohibition targeting players cannot restrict permanent types_any",
                    ));
                }
                if !matches!(
                    self.relation,
                    CounterProhibitionRelation::Any | CounterProhibitionRelation::You
                ) {
                    return Err(LoweringError::native(format!(
                        "counter-prohibition targeting players forbids relation {:?}",
                        self.relation
                    )));
                }
            }
            CounterProhibitionTargetKind::Permanent => {
                if self.relation == CounterProhibitionRelation::SelfPermanent
                    && !self.types_any.is_empty()
                {
                    return Err(LoweringError::native(
                        "counter-prohibition with relation == \"self\" forbids types_any",
                    ));
                }
                if self.relation == CounterProhibitionRelation::OpponentRemoval
                    && self.counter_name.is_none()
                {
                    return Err(LoweringError::native(
                        "counter-prohibition with relation == \"opponent_removal\" requires counter_name",
                    ));
                }
            }
        }
        Ok(())
    }
}

/// Seat scope for `ability.static.legend-rule-exemption.v1` (CR 704.5j).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LegendRuleExemptionScope {
    Controller,
    Global,
}

impl LegendRuleExemptionScope {
    pub fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "controller" => Ok(Self::Controller),
            "global" => Ok(Self::Global),
            other => Err(LoweringError::native(format!(
                "unsupported legend-rule-exemption scope {other:?}"
            ))),
        }
    }
}

/// Typed spec for `ability.static.legend-rule-exemption.v1` (*Mirror Box*, *Mirror Gallery*, etc.).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LegendRuleExemptionSpec {
    pub scope: LegendRuleExemptionScope,
    pub predicate: ObjectPredicate,
}

impl LegendRuleExemptionSpec {
    pub const fn requires_v6(&self) -> bool {
        true
    }

    pub fn validate(&self) -> LoweringResult<()> {
        self.predicate
            .validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        if self.predicate.zones.as_slice() != [Zone::Battlefield] {
            return Err(LoweringError::native(
                "legend-rule-exemption predicate must have exact zones == [\"battlefield\"]",
            ));
        }
        if self.predicate.controller != ControllerRelation::Any {
            return Err(LoweringError::native(
                "legend-rule-exemption predicate must leave controller unconstrained (scope carries seat relation)",
            ));
        }
        if self.predicate.is_source {
            return Err(LoweringError::native(
                "legend-rule-exemption predicate cannot exclude source",
            ));
        }
        Ok(())
    }
}

/// Typed spec for `ability.static.all-colors-characteristic-definition.v1` (CR 604.3).
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AllColorsCdaSpec {}

impl AllColorsCdaSpec {
    pub const fn requires_v6(&self) -> bool {
        true
    }

    pub fn validate(&self) -> LoweringResult<()> {
        Ok(())
    }
}

/// Typed spec for `ability.static.fixed-creature-subtypes-definition.v1` (CR 604.3, e.g. Party).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct FixedCreatureSubtypesCdaSpec {
    pub subtypes: Vec<String>,
}

impl FixedCreatureSubtypesCdaSpec {
    pub const fn requires_v6(&self) -> bool {
        true
    }

    pub fn validate(&self) -> LoweringResult<()> {
        if self.subtypes.is_empty() {
            return Err(LoweringError::native(
                "fixed-creature-subtypes-definition requires at least one subtype",
            ));
        }
        for subtype in &self.subtypes {
            validate_lowercase_token(subtype, "fixed_creature_subtypes_definition.subtypes")?;
        }
        if self.subtypes.windows(2).any(|w| w[0] >= w[1]) {
            return Err(LoweringError::native(
                "fixed-creature-subtypes-definition subtypes must be strictly sorted and unique",
            ));
        }
        Ok(())
    }
}

/// Typed spec for `ability.trigger.ward.fixed-mana-and-life.v1` (ward fragment schema_version 5).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct WardManaAndLifeSpec {
    pub generic_cost: u32,
    pub life_payment: u32,
}

impl WardManaAndLifeSpec {
    pub const fn requires_v6(&self) -> bool {
        true
    }

    pub fn validate(&self) -> LoweringResult<()> {
        if self.generic_cost == 0 || self.life_payment == 0 {
            return Err(LoweringError::native(
                "ward fixed-mana-and-life requires both generic_cost and life_payment to be positive",
            ));
        }
        Ok(())
    }
}

fn require_v6(ctx: &LoweringContext<'_>, label: &str) -> LoweringResult<()> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(format!(
            "{label} requires schema-v6 (got v{})",
            ctx.schema_version
        )));
    }
    Ok(())
}

fn require_static_shell_in(
    ability: &AbilityIR,
    expected_zone: &str,
    label: &str,
) -> LoweringResult<()> {
    if ability.event != EVENT_CONTINUOUS
        || ability.active_zone != expected_zone
        || !ability.effects.is_empty()
        || ability.destination.is_some()
        || ability.event_condition.is_some()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.trigger_limit.is_some()
    {
        return Err(LoweringError::native(format!(
            "{label} requires static continuous shell in active_zone == {expected_zone:?} with no extra operands"
        )));
    }
    Ok(())
}

fn require_capabilities(ability: &AbilityIR, required: &[&str], label: &str) -> LoweringResult<()> {
    for cap in required {
        if !ability.has_capability(cap) {
            return Err(LoweringError::native(format!(
                "{label} lacks required capability {cap:?}"
            )));
        }
    }
    Ok(())
}

fn require_continuous_handler<'a>(
    ability: &'a AbilityIR,
    expected_handler_id: &str,
    expected_fragment_kind: &str,
) -> LoweringResult<&'a Value> {
    if ability.handlers.len() != 1 {
        return Err(LoweringError::native(format!(
            "{expected_handler_id} requires exactly one handler"
        )));
    }
    let handler = has_exact_keys(
        &ability.handlers[0],
        HANDLER_KEYS,
        &format!("{expected_handler_id} handler envelope"),
    )?;
    if exact_str(&handler["handler_id"], "handler.handler_id")? != expected_handler_id {
        return Err(LoweringError::native(format!(
            "expected handler_id == {expected_handler_id:?}"
        )));
    }
    require_version_one(&handler["schema_version"], "handler.schema_version")?;
    if exact_str(&handler["event"], "handler.event")? != EVENT_CONTINUOUS {
        return Err(LoweringError::native(format!(
            "{expected_handler_id} requires handler.event == \"continuous\""
        )));
    }
    let fragment = has_exact_keys(
        &handler["fragment"],
        FRAGMENT_KEYS,
        &format!("{expected_handler_id} fragment"),
    )?;
    if exact_str(&fragment["kind"], "fragment.kind")? != expected_fragment_kind {
        return Err(LoweringError::native(format!(
            "{expected_handler_id} requires fragment.kind == {expected_fragment_kind:?}"
        )));
    }
    Ok(&fragment["value"])
}

fn validate_lowercase_token(value: &str, label: &str) -> LoweringResult<()> {
    if value.is_empty()
        || value != value.trim()
        || value.chars().any(|ch| ch.is_ascii_uppercase())
    {
        return Err(LoweringError::native(format!(
            "{label} must be a non-empty trimmed lowercase string, got {value:?}"
        )));
    }
    Ok(())
}

/// Dispatch any Wave 8 Batch 2C handler on a single-handler `event == "continuous"` ability.
///
/// Returns `Ok(None)` when the ability is not one of the 7 target handler IDs.
pub(super) fn try_lower_w8_static_rule(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<W8StaticRuleSpec>> {
    if ability.event != EVENT_CONTINUOUS || ability.handlers.len() != 1 {
        return Ok(None);
    }
    let Some(handler_id) = ability.handlers[0]
        .get("handler_id")
        .and_then(Value::as_str)
    else {
        return Ok(None);
    };
    match handler_id {
        HANDLER_TRIGGER_PARTICIPATION_V2 => {
            lower_trigger_participation_v2(ctx, ability).map(|s| Some(W8StaticRuleSpec::TriggerParticipationV2(s)))
        }
        HANDLER_COUNTER_PROHIBITION_V1 => {
            lower_counter_prohibition_v1(ctx, ability).map(|s| Some(W8StaticRuleSpec::CounterProhibition(s)))
        }
        HANDLER_TRIGGER_PROHIBITION_V2 => {
            lower_trigger_prohibition_v2(ctx, ability).map(|s| Some(W8StaticRuleSpec::TriggerProhibitionV2(s)))
        }
        HANDLER_LEGEND_RULE_EXEMPTION_V1 => {
            lower_legend_rule_exemption_v1(ctx, ability).map(|s| Some(W8StaticRuleSpec::LegendRuleExemption(s)))
        }
        HANDLER_ALL_COLORS_CDA_V1 => {
            lower_all_colors_cda_v1(ctx, ability).map(|s| Some(W8StaticRuleSpec::AllColorsCda(s)))
        }
        HANDLER_FIXED_CREATURE_SUBTYPES_CDA_V1 => lower_fixed_creature_subtypes_cda_v1(ctx, ability)
            .map(|s| Some(W8StaticRuleSpec::FixedCreatureSubtypesCda(s))),
        HANDLER_WARD_MANA_AND_LIFE_V1 => {
            lower_ward_mana_and_life_v1(ctx, ability).map(|s| Some(W8StaticRuleSpec::WardManaAndLife(s)))
        }
        _ => Ok(None),
    }
}

pub(super) fn lower_trigger_participation_v2(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<TriggerParticipationV2Spec> {
    require_v6(ctx, HANDLER_TRIGGER_PARTICIPATION_V2)?;
    require_static_shell_in(ability, "battlefield", HANDLER_TRIGGER_PARTICIPATION_V2)?;
    require_capabilities(
        ability,
        &[CAP_TRIGGER_PARTICIPATION_V2],
        HANDLER_TRIGGER_PARTICIPATION_V2,
    )?;
    let raw_value = require_continuous_handler(
        ability,
        HANDLER_TRIGGER_PARTICIPATION_V2,
        "trigger_multiplier",
    )?;
    let value: &Map<String, Value> = if raw_value
        .as_object()
        .is_some_and(|m| m.contains_key("required_faction"))
    {
        has_exact_keys(
            raw_value,
            TRIGGER_V2_FACTION_KEYS,
            "trigger-participation.v2 faction value",
        )?
    } else {
        has_exact_keys(
            raw_value,
            TRIGGER_V2_BASE_KEYS,
            "trigger-participation.v2 value",
        )?
    };
    if exact_u64(&value["schema_version"], "trigger_participation.schema_version")? != 2 {
        return Err(LoweringError::native(
            "trigger-participation.v2 requires value.schema_version == 2",
        ));
    }
    if exact_str(&value["predicate"], "trigger_participation.predicate")? != "typed_source_event" {
        return Err(LoweringError::native(
            "trigger-participation.v2 requires value.predicate == \"typed_source_event\"",
        ));
    }
    let rule = TriggerParticipationRuleV2::parse(exact_str(
        &value["rule"],
        "trigger_participation.rule",
    )?)?;
    let subtype = match &value["subtype"] {
        Value::Null => None,
        other => Some(exact_str(other, "trigger_participation.subtype")?.to_string()),
    };
    let required_faction = match value.get("required_faction") {
        None => None,
        Some(raw_faction) => match exact_str(raw_faction, "trigger_participation.required_faction")? {
            "Mardu" => {
                require_capabilities(
                    ability,
                    &[CAP_MARDU_ATTACK_MULTIPLIER, CAP_MARDU_JESKAI_DESIGNATION],
                    HANDLER_TRIGGER_PARTICIPATION_V2,
                )?;
                Some(TriggerParticipationFaction::Mardu)
            }
            other => {
                return Err(LoweringError::native(format!(
                    "unsupported trigger-participation.v2 required_faction {other:?}"
                )));
            }
        },
    };
    let spec = TriggerParticipationV2Spec {
        rule,
        subtype,
        required_faction,
    };
    spec.validate()?;
    Ok(spec)
}

pub(super) fn lower_trigger_prohibition_v2(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<TriggerProhibitionV2Spec> {
    require_v6(ctx, HANDLER_TRIGGER_PROHIBITION_V2)?;
    require_static_shell_in(ability, "battlefield", HANDLER_TRIGGER_PROHIBITION_V2)?;
    require_capabilities(
        ability,
        &[CAP_TRIGGER_PROHIBITION_V2],
        HANDLER_TRIGGER_PROHIBITION_V2,
    )?;
    let raw_value = require_continuous_handler(
        ability,
        HANDLER_TRIGGER_PROHIBITION_V2,
        "trigger_multiplier",
    )?;
    let value = has_exact_keys(
        raw_value,
        TRIGGER_V2_BASE_KEYS,
        "trigger-prohibition.v2 value",
    )?;
    if exact_u64(&value["schema_version"], "trigger_prohibition.schema_version")? != 2 {
        return Err(LoweringError::native(
            "trigger-prohibition.v2 requires value.schema_version == 2",
        ));
    }
    if exact_str(&value["predicate"], "trigger_prohibition.predicate")? != "typed_source_event" {
        return Err(LoweringError::native(
            "trigger-prohibition.v2 requires value.predicate == \"typed_source_event\"",
        ));
    }
    if !value["subtype"].is_null() {
        return Err(LoweringError::native(
            "trigger-prohibition.v2 requires value.subtype == null",
        ));
    }
    let rule =
        TriggerProhibitionRuleV2::parse(exact_str(&value["rule"], "trigger_prohibition.rule")?)?;
    let spec = TriggerProhibitionV2Spec { rule };
    spec.validate()?;
    Ok(spec)
}

pub(super) fn lower_counter_prohibition_v1(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<CounterProhibitionSpec> {
    require_v6(ctx, HANDLER_COUNTER_PROHIBITION_V1)?;
    require_static_shell_in(ability, "battlefield", HANDLER_COUNTER_PROHIBITION_V1)?;
    require_capabilities(
        ability,
        &[CAP_COUNTER_PROHIBITION],
        HANDLER_COUNTER_PROHIBITION_V1,
    )?;
    let raw_value = require_continuous_handler(
        ability,
        HANDLER_COUNTER_PROHIBITION_V1,
        "counter_prohibition",
    )?;
    let value = has_exact_keys(
        raw_value,
        COUNTER_PROHIBITION_KEYS,
        "counter-prohibition.v1 value",
    )?;
    require_version_one(&value["schema_version"], "counter_prohibition.schema_version")?;
    let relation =
        CounterProhibitionRelation::parse(exact_str(&value["relation"], "counter_prohibition.relation")?)?;
    let target_kind = CounterProhibitionTargetKind::parse(exact_str(
        &value["target_kind"],
        "counter_prohibition.target_kind",
    )?)?;
    match relation {
        CounterProhibitionRelation::Attached => {
            require_capabilities(
                ability,
                &[CAP_SOURCE_ATTACHMENT_INFO],
                HANDLER_COUNTER_PROHIBITION_V1,
            )?;
        }
        CounterProhibitionRelation::OpponentRemoval => {
            require_capabilities(
                ability,
                &[CAP_COUNTER_REMOVAL_PROHIBITION],
                HANDLER_COUNTER_PROHIBITION_V1,
            )?;
        }
        _ => {}
    }
    let counter_name = match &value["counter_name"] {
        Value::Null => None,
        other => Some(normalize_counter_name(exact_str(
            other,
            "counter_prohibition.counter_name",
        )?)?),
    };
    let raw_types = exact_str_list(&value["types_any"], "counter_prohibition.types_any")?;
    let mut types_any = Vec::with_capacity(raw_types.len());
    for raw in raw_types {
        types_any.push(parse_card_type(raw)?);
    }
    let spec = CounterProhibitionSpec {
        relation,
        target_kind,
        counter_name,
        types_any,
    };
    spec.validate()?;
    Ok(spec)
}

pub(super) fn lower_legend_rule_exemption_v1(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<LegendRuleExemptionSpec> {
    require_v6(ctx, HANDLER_LEGEND_RULE_EXEMPTION_V1)?;
    require_static_shell_in(ability, "battlefield", HANDLER_LEGEND_RULE_EXEMPTION_V1)?;
    require_capabilities(
        ability,
        &[CAP_LEGEND_RULE_EXEMPTION],
        HANDLER_LEGEND_RULE_EXEMPTION_V1,
    )?;
    let raw_value = require_continuous_handler(
        ability,
        HANDLER_LEGEND_RULE_EXEMPTION_V1,
        "legend_rule_exemption",
    )?;
    let value = has_exact_keys(
        raw_value,
        LEGEND_EXEMPTION_KEYS,
        "legend-rule-exemption.v1 value",
    )?;
    require_version_one(
        &value["schema_version"],
        "legend_rule_exemption.schema_version",
    )?;
    let scope =
        LegendRuleExemptionScope::parse(exact_str(&value["scope"], "legend_rule_exemption.scope")?)?;
    // Verify exact 16-key corpus predicate envelope before delegating to the shared lowerer.
    let _ = has_exact_keys(
        &value["predicate"],
        LEGEND_PREDICATE_KEYS,
        "legend-rule-exemption.v1 predicate",
    )?;
    let predicate = lower_object_predicate_ext(
        &value["predicate"],
        Some(&[Zone::Battlefield]),
        Some(ControllerRelation::Any),
        Some(false),
        ctx.schema_version,
        true,
        true,
        false,
    )?;
    let spec = LegendRuleExemptionSpec { scope, predicate };
    spec.validate()?;
    Ok(spec)
}

pub(super) fn lower_all_colors_cda_v1(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<AllColorsCdaSpec> {
    require_v6(ctx, HANDLER_ALL_COLORS_CDA_V1)?;
    require_static_shell_in(ability, "all", HANDLER_ALL_COLORS_CDA_V1)?;
    require_capabilities(ability, &[CAP_ALL_COLORS_CDA], HANDLER_ALL_COLORS_CDA_V1)?;
    let raw_value = require_continuous_handler(
        ability,
        HANDLER_ALL_COLORS_CDA_V1,
        "all_colors_characteristic_definition",
    )?;
    let value = has_exact_keys(
        raw_value,
        ALL_COLORS_CDA_KEYS,
        "all-colors-characteristic-definition.v1 value",
    )?;
    require_version_one(&value["schema_version"], "all_colors_cda.schema_version")?;
    let spec = AllColorsCdaSpec {};
    spec.validate()?;
    Ok(spec)
}

pub(super) fn lower_fixed_creature_subtypes_cda_v1(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<FixedCreatureSubtypesCdaSpec> {
    require_v6(ctx, HANDLER_FIXED_CREATURE_SUBTYPES_CDA_V1)?;
    require_static_shell_in(ability, "all", HANDLER_FIXED_CREATURE_SUBTYPES_CDA_V1)?;
    require_capabilities(
        ability,
        &[CAP_FIXED_CREATURE_SUBTYPES_CDA],
        HANDLER_FIXED_CREATURE_SUBTYPES_CDA_V1,
    )?;
    let raw_value = require_continuous_handler(
        ability,
        HANDLER_FIXED_CREATURE_SUBTYPES_CDA_V1,
        "fixed_creature_subtypes_definition",
    )?;
    let value = has_exact_keys(
        raw_value,
        FIXED_SUBTYPES_CDA_KEYS,
        "fixed-creature-subtypes-definition.v1 value",
    )?;
    require_version_one(
        &value["schema_version"],
        "fixed_creature_subtypes_definition.schema_version",
    )?;
    let subtypes = exact_str_list(
        &value["subtypes"],
        "fixed_creature_subtypes_definition.subtypes",
    )?
    .into_iter()
    .map(str::to_string)
    .collect();
    let spec = FixedCreatureSubtypesCdaSpec { subtypes };
    spec.validate()?;
    Ok(spec)
}

pub(super) fn lower_ward_mana_and_life_v1(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<WardManaAndLifeSpec> {
    require_v6(ctx, HANDLER_WARD_MANA_AND_LIFE_V1)?;
    require_static_shell_in(ability, "battlefield", HANDLER_WARD_MANA_AND_LIFE_V1)?;
    require_capabilities(
        ability,
        &[CAP_WARD_MANA_AND_LIFE],
        HANDLER_WARD_MANA_AND_LIFE_V1,
    )?;
    let raw_value = require_continuous_handler(ability, HANDLER_WARD_MANA_AND_LIFE_V1, "ward")?;
    let value = has_exact_keys(
        raw_value,
        WARD_V5_KEYS,
        "ward fixed-mana-and-life v5 value",
    )?;
    if exact_u64(&value["schema_version"], "ward.schema_version")? != 5 {
        return Err(LoweringError::native(
            "ward fixed-mana-and-life requires value.schema_version == 5",
        ));
    }
    let generic_cost = exact_u32(&value["generic_cost"], "ward.generic_cost")?;
    let life_payment = exact_u32(&value["life_payment"], "ward.life_payment")?;
    let spec = WardManaAndLifeSpec {
        generic_cost,
        life_payment,
    };
    spec.validate()?;
    Ok(spec)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::lowering::input::{CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn sample_program() -> CardProgram {
        CardProgram {
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                ..FaceIR::default()
            }],
            ..CardProgram::default()
        }
    }

    fn make_ability(
        active_zone: &str,
        capabilities: &[&str],
        handler_id: &str,
        fragment_kind: &str,
        value: Value,
    ) -> AbilityIR {
        AbilityIR {
            event: EVENT_CONTINUOUS.to_string(),
            active_zone: active_zone.to_string(),
            capability_dependencies: capabilities.iter().map(|s| (*s).to_string()).collect(),
            handlers: vec![json!({
                "event": "continuous",
                "fragment": {
                    "kind": fragment_kind,
                    "value": value
                },
                "handler_id": handler_id,
                "schema_version": 1
            })],
            ..AbilityIR::default()
        }
    }

    fn legend_predicate(types_all: Value, subtypes_all: Value, token: Value) -> Value {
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
            "token": token,
            "types_all": types_all,
            "types_any": [],
            "zones": ["battlefield"]
        })
    }

    #[test]
    fn trigger_participation_v2_accepts_corpus_shapes_and_gates_v6() {
        let record = CardRecord::default();
        let program = sample_program();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        // Katara, the Fearless
        let katara = make_ability(
            "battlefield",
            &[CAP_TRIGGER_PARTICIPATION_V2],
            HANDLER_TRIGGER_PARTICIPATION_V2,
            "trigger_multiplier",
            json!({
                "predicate": "typed_source_event",
                "rule": "source_subtype",
                "schema_version": 2,
                "subtype": "ally"
            }),
        );
        let spec = try_lower_w8_static_rule(&ctx_v6, &katara)
            .expect("Katara lowers")
            .expect("matched");
        assert_eq!(
            spec,
            W8StaticRuleSpec::TriggerParticipationV2(TriggerParticipationV2Spec {
                rule: TriggerParticipationRuleV2::SourceSubtype,
                subtype: Some("ally".to_string()),
                required_faction: None,
            })
        );
        let roundtrip: W8StaticRuleSpec =
            serde_json::from_str(&serde_json::to_string(&spec).expect("serialize"))
                .expect("deserialize");
        assert_eq!(roundtrip, spec);
        assert!(lower_trigger_participation_v2(&ctx_v5, &katara).is_err());

        // Echoes of Eternity / Ancient Greenwarden / Cloud, Midgar Mercenary / Twinflame Travelers
        for (rule, subtype) in [
            ("colorless_spell_or_another_permanent", Value::Null),
            ("shaman_or_another_wizard", Value::Null),
            ("land_enters", Value::Null),
            ("equipped_source_or_attached_equipment", Value::Null),
            ("another_source_subtype", json!("elemental")),
        ] {
            let ab = make_ability(
                "battlefield",
                &[CAP_TRIGGER_PARTICIPATION_V2],
                HANDLER_TRIGGER_PARTICIPATION_V2,
                "trigger_multiplier",
                json!({
                    "predicate": "typed_source_event",
                    "rule": rule,
                    "schema_version": 2,
                    "subtype": subtype
                }),
            );
            assert!(try_lower_w8_static_rule(&ctx_v6, &ab).expect("ok").is_some());
        }

        // Windcrag Siege (required_faction: "Mardu")
        let windcrag = make_ability(
            "battlefield",
            &[
                CAP_TRIGGER_PARTICIPATION_V2,
                CAP_MARDU_ATTACK_MULTIPLIER,
                CAP_MARDU_JESKAI_DESIGNATION,
            ],
            HANDLER_TRIGGER_PARTICIPATION_V2,
            "trigger_multiplier",
            json!({
                "predicate": "typed_source_event",
                "required_faction": "Mardu",
                "rule": "creature_attacks",
                "schema_version": 2,
                "subtype": null
            }),
        );
        assert!(matches!(
            lower_trigger_participation_v2(&ctx_v6, &windcrag).expect("Windcrag lowers"),
            TriggerParticipationV2Spec {
                rule: TriggerParticipationRuleV2::CreatureAttacks,
                subtype: None,
                required_faction: Some(TriggerParticipationFaction::Mardu),
            }
        ));

        // Adjacent rejects: missing subtype, unexpected subtype, wrong schema_version, unknown rule
        let missing_sub = make_ability(
            "battlefield",
            &[CAP_TRIGGER_PARTICIPATION_V2],
            HANDLER_TRIGGER_PARTICIPATION_V2,
            "trigger_multiplier",
            json!({"predicate": "typed_source_event", "rule": "source_subtype", "schema_version": 2, "subtype": null}),
        );
        assert!(lower_trigger_participation_v2(&ctx_v6, &missing_sub).is_err());

        let extra_sub = make_ability(
            "battlefield",
            &[CAP_TRIGGER_PARTICIPATION_V2],
            HANDLER_TRIGGER_PARTICIPATION_V2,
            "trigger_multiplier",
            json!({"predicate": "typed_source_event", "rule": "land_enters", "schema_version": 2, "subtype": "forest"}),
        );
        assert!(lower_trigger_participation_v2(&ctx_v6, &extra_sub).is_err());

        let bad_faction_rule = make_ability(
            "battlefield",
            &[
                CAP_TRIGGER_PARTICIPATION_V2,
                CAP_MARDU_ATTACK_MULTIPLIER,
                CAP_MARDU_JESKAI_DESIGNATION,
            ],
            HANDLER_TRIGGER_PARTICIPATION_V2,
            "trigger_multiplier",
            json!({"predicate": "typed_source_event", "required_faction": "Mardu", "rule": "land_enters", "schema_version": 2, "subtype": null}),
        );
        assert!(lower_trigger_participation_v2(&ctx_v6, &bad_faction_rule).is_err());

        let bad_json = r#"{"rule":"land_enters","bogus":true}"#;
        assert!(serde_json::from_str::<TriggerParticipationV2Spec>(bad_json).is_err());
    }

    #[test]
    fn counter_prohibition_v1_accepts_corpus_shapes_and_rejects_adjacent() {
        let record = CardRecord::default();
        let program = sample_program();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        // Solemnity (permanent + player), Melira, Blightbeetle, Tatterkite, Blossombind, Fear of Sleep Paralysis
        let solemnity_perm = make_ability(
            "battlefield",
            &[CAP_COUNTER_PROHIBITION],
            HANDLER_COUNTER_PROHIBITION_V1,
            "counter_prohibition",
            json!({
                "counter_name": null,
                "relation": "any",
                "schema_version": 1,
                "target_kind": "permanent",
                "types_any": ["artifact", "creature", "enchantment", "land"]
            }),
        );
        let spec = lower_counter_prohibition_v1(&ctx_v6, &solemnity_perm).expect("Solemnity lowers");
        assert_eq!(
            spec.types_any,
            vec![
                CardType::Artifact,
                CardType::Creature,
                CardType::Enchantment,
                CardType::Land
            ]
        );
        assert!(lower_counter_prohibition_v1(&ctx_v5, &solemnity_perm).is_err());

        let tatterkite = make_ability(
            "battlefield",
            &[CAP_COUNTER_PROHIBITION],
            HANDLER_COUNTER_PROHIBITION_V1,
            "counter_prohibition",
            json!({"counter_name": null, "relation": "self", "schema_version": 1, "target_kind": "permanent", "types_any": []}),
        );
        let tatter_spec = lower_counter_prohibition_v1(&ctx_v6, &tatterkite).expect("Tatterkite");
        let rt: CounterProhibitionSpec =
            serde_json::from_str(&serde_json::to_string(&tatter_spec).expect("ser")).expect("de");
        assert_eq!(rt.relation, CounterProhibitionRelation::SelfPermanent);

        let blossombind = make_ability(
            "battlefield",
            &[CAP_COUNTER_PROHIBITION, CAP_SOURCE_ATTACHMENT_INFO],
            HANDLER_COUNTER_PROHIBITION_V1,
            "counter_prohibition",
            json!({"counter_name": null, "relation": "attached", "schema_version": 1, "target_kind": "permanent", "types_any": ["creature"]}),
        );
        assert!(lower_counter_prohibition_v1(&ctx_v6, &blossombind).is_ok());

        let fear = make_ability(
            "battlefield",
            &[CAP_COUNTER_PROHIBITION, CAP_COUNTER_REMOVAL_PROHIBITION],
            HANDLER_COUNTER_PROHIBITION_V1,
            "counter_prohibition",
            json!({"counter_name": "stun", "relation": "opponent_removal", "schema_version": 1, "target_kind": "permanent", "types_any": []}),
        );
        assert!(lower_counter_prohibition_v1(&ctx_v6, &fear).is_ok());

        // Adjacent rejects: player with types_any, missing extra cap on attached, self with types_any, non-permanent type
        let bad_player_types = make_ability(
            "battlefield",
            &[CAP_COUNTER_PROHIBITION],
            HANDLER_COUNTER_PROHIBITION_V1,
            "counter_prohibition",
            json!({"counter_name": null, "relation": "any", "schema_version": 1, "target_kind": "player", "types_any": ["creature"]}),
        );
        assert!(lower_counter_prohibition_v1(&ctx_v6, &bad_player_types).is_err());

        let bad_attached_cap = make_ability(
            "battlefield",
            &[CAP_COUNTER_PROHIBITION],
            HANDLER_COUNTER_PROHIBITION_V1,
            "counter_prohibition",
            json!({"counter_name": null, "relation": "attached", "schema_version": 1, "target_kind": "permanent", "types_any": ["creature"]}),
        );
        assert!(lower_counter_prohibition_v1(&ctx_v6, &bad_attached_cap).is_err());

        let bad_removal_null = make_ability(
            "battlefield",
            &[CAP_COUNTER_PROHIBITION, CAP_COUNTER_REMOVAL_PROHIBITION],
            HANDLER_COUNTER_PROHIBITION_V1,
            "counter_prohibition",
            json!({"counter_name": null, "relation": "opponent_removal", "schema_version": 1, "target_kind": "permanent", "types_any": []}),
        );
        assert!(lower_counter_prohibition_v1(&ctx_v6, &bad_removal_null).is_err());

        let bad_instant = make_ability(
            "battlefield",
            &[CAP_COUNTER_PROHIBITION],
            HANDLER_COUNTER_PROHIBITION_V1,
            "counter_prohibition",
            json!({"counter_name": null, "relation": "any", "schema_version": 1, "target_kind": "permanent", "types_any": ["instant"]}),
        );
        assert!(lower_counter_prohibition_v1(&ctx_v6, &bad_instant).is_err());
    }

    #[test]
    fn trigger_prohibition_v2_accepts_all_four_rules_and_gates_v6() {
        let record = CardRecord::default();
        let program = sample_program();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        for rule in [
            "prevent_artifact_creature_enters",
            "prevent_creature_enters",
            "prevent_creature_enters_dies",
            "prevent_opponent_permanent_enters",
        ] {
            let ab = make_ability(
                "battlefield",
                &[CAP_TRIGGER_PROHIBITION_V2],
                HANDLER_TRIGGER_PROHIBITION_V2,
                "trigger_multiplier",
                json!({
                    "predicate": "typed_source_event",
                    "rule": rule,
                    "schema_version": 2,
                    "subtype": null
                }),
            );
            assert!(lower_trigger_prohibition_v2(&ctx_v6, &ab).is_ok());
            assert!(lower_trigger_prohibition_v2(&ctx_v5, &ab).is_err());
        }

        let bad_sub = make_ability(
            "battlefield",
            &[CAP_TRIGGER_PROHIBITION_V2],
            HANDLER_TRIGGER_PROHIBITION_V2,
            "trigger_multiplier",
            json!({"predicate": "typed_source_event", "rule": "prevent_creature_enters", "schema_version": 2, "subtype": "goblin"}),
        );
        assert!(lower_trigger_prohibition_v2(&ctx_v6, &bad_sub).is_err());
    }

    #[test]
    fn legend_rule_exemption_v1_accepts_corpus_shapes_and_rejects_adjacent() {
        let record = CardRecord::default();
        let program = sample_program();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        // Mirror Gallery (global) & The Master, Multiplied (controller, token creature)
        let mirror_gallery = make_ability(
            "battlefield",
            &[CAP_LEGEND_RULE_EXEMPTION],
            HANDLER_LEGEND_RULE_EXEMPTION_V1,
            "legend_rule_exemption",
            json!({
                "predicate": legend_predicate(json!([]), json!([]), Value::Null),
                "schema_version": 1,
                "scope": "global"
            }),
        );
        let mg = lower_legend_rule_exemption_v1(&ctx_v6, &mirror_gallery).expect("Mirror Gallery");
        assert_eq!(mg.scope, LegendRuleExemptionScope::Global);
        assert!(lower_legend_rule_exemption_v1(&ctx_v5, &mirror_gallery).is_err());

        let master = make_ability(
            "battlefield",
            &[CAP_LEGEND_RULE_EXEMPTION],
            HANDLER_LEGEND_RULE_EXEMPTION_V1,
            "legend_rule_exemption",
            json!({
                "predicate": legend_predicate(json!(["creature"]), json!([]), json!(true)),
                "schema_version": 1,
                "scope": "controller"
            }),
        );
        let mm = lower_legend_rule_exemption_v1(&ctx_v6, &master).expect("The Master, Multiplied");
        assert_eq!(mm.predicate.token, Some(true));
        assert_eq!(mm.predicate.types_all, vec![CardType::Creature]);

        // Adjacent rejects: unknown scope, extra key, non-battlefield zone
        let bad_scope = make_ability(
            "battlefield",
            &[CAP_LEGEND_RULE_EXEMPTION],
            HANDLER_LEGEND_RULE_EXEMPTION_V1,
            "legend_rule_exemption",
            json!({"predicate": legend_predicate(json!([]), json!([]), Value::Null), "schema_version": 1, "scope": "opponents"}),
        );
        assert!(lower_legend_rule_exemption_v1(&ctx_v6, &bad_scope).is_err());

        let mut bad_pred = legend_predicate(json!([]), json!([]), Value::Null);
        bad_pred["zones"] = json!(["graveyard"]);
        let bad_zone = make_ability(
            "battlefield",
            &[CAP_LEGEND_RULE_EXEMPTION],
            HANDLER_LEGEND_RULE_EXEMPTION_V1,
            "legend_rule_exemption",
            json!({"predicate": bad_pred, "schema_version": 1, "scope": "controller"}),
        );
        assert!(lower_legend_rule_exemption_v1(&ctx_v6, &bad_zone).is_err());
    }

    #[test]
    fn cdas_and_ward_v5_accept_corpus_shapes_and_reject_adjacent() {
        let record = CardRecord::default();
        let program = sample_program();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        // Sphinx of the Guildpact / Transguild Courier
        let all_colors = make_ability(
            "all",
            &[CAP_ALL_COLORS_CDA],
            HANDLER_ALL_COLORS_CDA_V1,
            "all_colors_characteristic_definition",
            json!({"schema_version": 1}),
        );
        assert!(lower_all_colors_cda_v1(&ctx_v6, &all_colors).is_ok());
        assert!(lower_all_colors_cda_v1(&ctx_v5, &all_colors).is_err());
        let bad_colors_zone = make_ability(
            "battlefield",
            &[CAP_ALL_COLORS_CDA],
            HANDLER_ALL_COLORS_CDA_V1,
            "all_colors_characteristic_definition",
            json!({"schema_version": 1}),
        );
        assert!(lower_all_colors_cda_v1(&ctx_v6, &bad_colors_zone).is_err());

        // Veteran Adventurer
        let party = make_ability(
            "all",
            &[CAP_FIXED_CREATURE_SUBTYPES_CDA],
            HANDLER_FIXED_CREATURE_SUBTYPES_CDA_V1,
            "fixed_creature_subtypes_definition",
            json!({"schema_version": 1, "subtypes": ["cleric", "rogue", "warrior", "wizard"]}),
        );
        let party_spec = lower_fixed_creature_subtypes_cda_v1(&ctx_v6, &party).expect("Party CDA");
        assert_eq!(party_spec.subtypes.len(), 4);
        assert!(lower_fixed_creature_subtypes_cda_v1(&ctx_v5, &party).is_err());
        let unsorted_party = make_ability(
            "all",
            &[CAP_FIXED_CREATURE_SUBTYPES_CDA],
            HANDLER_FIXED_CREATURE_SUBTYPES_CDA_V1,
            "fixed_creature_subtypes_definition",
            json!({"schema_version": 1, "subtypes": ["wizard", "cleric"]}),
        );
        assert!(lower_fixed_creature_subtypes_cda_v1(&ctx_v6, &unsorted_party).is_err());

        // Gisa, the Hellraiser / Ovika, Enigma Goliath
        let gisa_ward = make_ability(
            "battlefield",
            &[CAP_WARD_MANA_AND_LIFE],
            HANDLER_WARD_MANA_AND_LIFE_V1,
            "ward",
            json!({"generic_cost": 2, "life_payment": 2, "schema_version": 5}),
        );
        assert_eq!(
            lower_ward_mana_and_life_v1(&ctx_v6, &gisa_ward).expect("Gisa ward"),
            WardManaAndLifeSpec {
                generic_cost: 2,
                life_payment: 2
            }
        );
        assert!(lower_ward_mana_and_life_v1(&ctx_v5, &gisa_ward).is_err());

        let zero_ward = make_ability(
            "battlefield",
            &[CAP_WARD_MANA_AND_LIFE],
            HANDLER_WARD_MANA_AND_LIFE_V1,
            "ward",
            json!({"generic_cost": 0, "life_payment": 2, "schema_version": 5}),
        );
        assert!(lower_ward_mana_and_life_v1(&ctx_v6, &zero_ward).is_err());

        let wrong_ver = make_ability(
            "battlefield",
            &[CAP_WARD_MANA_AND_LIFE],
            HANDLER_WARD_MANA_AND_LIFE_V1,
            "ward",
            json!({"generic_cost": 3, "life_payment": 3, "schema_version": 2}),
        );
        assert!(lower_ward_mana_and_life_v1(&ctx_v6, &wrong_ver).is_err());
    }
}
