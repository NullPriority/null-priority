//! W8_HOOKLIST:
//! // 1) src/game/lowering/mod.rs:
//! //    pub mod w8_target_predicates;
//! // 2) src/game/lowering/targets.rs (in `lower_target_requirement`, right before the
//! //    `target domain is outside the admitted independent object groups` fallback error):
//! //    if let Some(spec) = super::w8_target_predicates::try_parse_target_predicate_spec(map)? {
//! //        return Err(super::context::LoweringError::native(
//! //            spec.missing_runtime_diagnostic(),
//! //        ));
//! //    }
//! //    // Once `TargetRequirement` gains the corresponding runtime variants, replace the
//! //    // diagnostic return above with direct lowering from `spec`.
//! // 3) src/game/lowering/targets.rs (for modal branches & target groups, e.g. Drown in the
//! //    Loch, Untimely Malfunction, Dawn Charm, Pain for All):
//! //    call `super::w8_target_predicates::try_parse_target_predicate_spec(branch_or_group_map)?`
//! //    when a modal branch or group fails closed on the admitted independent object groups.
//!
//! Additive Wave 8F zero-compile lowering module for the remaining stack and battlefield
//! target predicates mined from `np_project_v6_wave7_final/results.jsonl` (all **71 findings**
//! failing with `"target domain is outside the admitted independent object groups"`) and
//! cross-referenced against `corpus_enriched_jsonl`:
//!
//! 1. **Announced stack target predicates** (12 findings):
//!    - `single_announced_stack_target` (7 `["spell"]` + 2 `["spell","ability"]` + 1 modal):
//!      *Ricochet Trap*, *Imp's Mischief*, *Divert*, *Misdirection*, *Swerve*, *Shunt*,
//!      *Deflection*, *Willbender*, *Bolt Bend*, *Untimely Malfunction* (mode 2)
//!    - `announced_stack_target` (1 finding): *Wyll's Reversal*
//!    - `spell_targets_only_one_permanent_or_player` (1 finding): *Chef's Kiss*
//!
//! 2. **Dynamic target-controller graveyard mana value bound** (2 modal branches on *Drown in the Loch*):
//!    - `mana_value_at_most_target_controller_graveyard` on `["stack"]`/`["spell"]` (counter mode)
//!      and `["battlefield"]`/`["permanent"]` with `types_any: ["creature"]` (destroy mode)
//!
//! 3. **Mixed stack spell/ability & source predicates** (36 findings):
//!    - `triggered_ability_or_colorless_spell`: *Consign to Memory*
//!    - `ability_or_legendary_spell`: *Tale's End*
//!    - `instant_sorcery_or_triggered_ability`: *Spider-Sense*
//!    - `instant_sorcery_or_activated_triggered_ability`: *Sister of Silence*
//!    - `spell_from_graveyard`: *Laquatus's Disdain*
//!    - `spell_with_printed_mana_cost_x`: *Frontline Medic*
//!    - `creature_spell_power_or_toughness_le_2`: *Stern Scolding*
//!    - Stack-ability predicates (`categories: ["ability"]`, `zones: ["stack"]`), including
//!      `activated_ability`, `triggered_ability`, `activated_or_triggered_ability`,
//!      `activated_artifact_source`, `artifact_ability_source`, `colorless_ability_source`,
//!      `artifact_or_enchantment_ability_source`, `enchantment_ability_source`,
//!      `activated_artifact_creature_enchantment_land_source`,
//!      `different_legendary_noncommander_ability_source`, and unqualified stack abilities
//!      (*Trickbind*, *Tishana's Tidebinder*, *Adric, Mathematical Genius*, *Stifle*, *Defabricate*)
//!    - Targets-of-stack predicates (`*_targets_*_v1`): *Turn Aside*, *Keep Safe*,
//!      *Rebuff the Wicked*, *Hydromorph Gull*, *Hydromorph Guardian*, *Intervene*, *Confound*,
//!      *Ring of Immortals*, *Avoid Fate*, *Vigilant Martyr*, *Diplomatic Escort*,
//!      *Siren Stormtamer*, *Not of This World*, *Hindering Light*, *Dawn Charm*, *Cerulean Drake*,
//!      *Fugitive Droid*, *Mistfolk*, *Outwit*
//!
//! 4. **Player-or-permanent battlefield target predicates** (6 findings):
//!    - `player_or_creature_or_planeswalker`: *Ward of Piety*, *Zhalfirin Crusader*,
//!      *Nicol Bolas, God-Pharaoh* (with `controller_relation: "opponent"`)
//!    - `damageable`: *Wrathful Red Dragon* (`subtypes_none: ["dragon"]`),
//!      *Wrathful Raptors* (`subtypes_none: ["dinosaur"]`), *Pain for All* (`source_exclusion: true`)
//!
//! Zero shortcuts, zero `todo!()`/`unimplemented!()`, zero card-name dispatch,
//! zero silent fallbacks. Does NOT modify any existing file.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult, exact_bool, exact_str, exact_str_list, exact_u32};
use super::predicates::parse_card_type;
use crate::game::artifacts::action_targets::StackAbilityKind;
use crate::game::artifacts::object_predicate::ControllerRelation;
use crate::game::artifacts::CardType;
use crate::game::state::Zone;

const ANNOUNCED_STACK_ALLOWED_KEYS: &[&str] = &[
    "categories",
    "count",
    "predicate",
    "source_exclusion",
    "zones",
];

const GRAVEYARD_MV_ALLOWED_KEYS: &[&str] = &[
    "categories",
    "count",
    "effects",
    "mechanics",
    "predicate",
    "source_exclusion",
    "types_any",
    "zones",
];

const STACK_UNION_ALLOWED_KEYS: &[&str] = &[
    "categories",
    "controller_relation",
    "count",
    "predicate",
    "source_exclusion",
    "up_to",
    "zones",
];

const PLAYER_OR_PERMANENT_ALLOWED_KEYS: &[&str] = &[
    "categories",
    "controller_relation",
    "count",
    "id",
    "predicate",
    "source_exclusion",
    "subtypes_none",
    "zones",
];

fn err(message: impl Into<String>) -> LoweringError {
    LoweringError::native(message)
}

fn check_allowed_keys(
    map: &Map<String, Value>,
    allowed: &[&str],
    label: &str,
) -> LoweringResult<()> {
    for key in map.keys() {
        if !allowed.contains(&key.as_str()) {
            return Err(err(format!("{label} has unexpected field `{key}`")));
        }
    }
    Ok(())
}

fn parse_string_vec(
    map: &Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<Vec<String>> {
    let value = map
        .get(key)
        .ok_or_else(|| err(format!("{label} is missing required field `{key}`")))?;
    let items = exact_str_list(value, &format!("{label}.{key}"))?;
    Ok(items.into_iter().map(ToOwned::to_owned).collect())
}

fn parse_optional_bool(
    map: &Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<bool> {
    match map.get(key) {
        None => Ok(false),
        Some(value) => exact_bool(value, &format!("{label}.{key}")),
    }
}

fn parse_controller_relation_strict(
    map: &Map<String, Value>,
    label: &str,
) -> LoweringResult<ControllerRelation> {
    match map.get("controller_relation") {
        None => Ok(ControllerRelation::Any),
        Some(value) => match exact_str(value, &format!("{label}.controller_relation"))? {
            "any" => Ok(ControllerRelation::Any),
            "you" => Ok(ControllerRelation::ContextController),
            "opponent" => Ok(ControllerRelation::Opponent),
            other => Err(err(format!(
                "{label} has unsupported controller_relation `{other}`"
            ))),
        },
    }
}

fn parse_exact_count_or_up_to(
    map: &Map<String, Value>,
    label: &str,
    allow_up_to: bool,
) -> LoweringResult<TargetCardinalitySpec> {
    let has_count = map.contains_key("count");
    let has_up_to = map.contains_key("up_to");
    match (has_count, has_up_to) {
        (true, false) => {
            let count = exact_u32(
                map.get("count").expect("checked contains_key"),
                &format!("{label}.count"),
            )?;
            if count == 0 {
                return Err(err(format!("{label}.count must be positive")));
            }
            Ok(TargetCardinalitySpec::Exact(count))
        }
        (false, true) if allow_up_to => {
            let up_to = exact_u32(
                map.get("up_to").expect("checked contains_key"),
                &format!("{label}.up_to"),
            )?;
            if up_to == 0 {
                return Err(err(format!("{label}.up_to must be positive")));
            }
            Ok(TargetCardinalitySpec::UpTo(up_to))
        }
        (true, true) => Err(err(format!("{label} cannot specify both `count` and `up_to`"))),
        (false, true) => Err(err(format!("{label} does not admit `up_to`"))),
        (false, false) => Err(err(format!("{label} is missing required `count`"))),
    }
}

fn has_domain(zones: &[String], categories: &[String], want_zones: &[&str], want_cats: &[&str]) -> bool {
    zones.len() == want_zones.len()
        && categories.len() == want_cats.len()
        && zones.iter().zip(want_zones).all(|(a, b)| a == b)
        && categories.iter().zip(want_cats).all(|(a, b)| a == b)
}

/// Cardinality of a parsed target predicate spec.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TargetCardinalitySpec {
    Exact(u32),
    UpTo(u32),
}

impl TargetCardinalitySpec {
    pub fn validate(&self) -> Result<(), &'static str> {
        match self {
            Self::Exact(n) | Self::UpTo(n) if *n > 0 => Ok(()),
            _ => Err("target cardinality must be positive"),
        }
    }
}

/// Categories admitted on the stack for retarget/counter/copy predicates.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum StackTargetDomain {
    SpellOnly,
    AbilityOnly,
    SpellOrAbility,
}

/// Exact announced-target stack predicate (*Willbender*, *Ricochet Trap*, *Wyll's Reversal*, *Chef's Kiss*).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AnnouncedStackTargetKind {
    SingleAnnouncedStackTarget,
    AnnouncedStackTarget,
    SpellTargetsOnlyOnePermanentOrPlayer,
}

/// Typed spec for stack objects filtered by their announced target structure.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AnnouncedStackTargetSpec {
    pub domain: StackTargetDomain,
    pub kind: AnnouncedStackTargetKind,
    pub count: u32,
    pub exclude_self: bool,
}

impl AnnouncedStackTargetSpec {
    pub fn validate(&self) -> Result<(), &'static str> {
        if self.count != 1 {
            return Err("announced stack target predicates require count == 1");
        }
        match (self.domain, self.kind) {
            (StackTargetDomain::AbilityOnly, _) => {
                Err("announced stack target predicates cannot target abilities exclusively")
            }
            (StackTargetDomain::SpellOrAbility, AnnouncedStackTargetKind::SpellTargetsOnlyOnePermanentOrPlayer) => {
                Err("spell_targets_only_one_permanent_or_player requires spell-only domain")
            }
            _ => Ok(()),
        }
    }
}

/// Typed spec for `mana_value_at_most_target_controller_graveyard` (*Drown in the Loch*).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ManaValueAtMostControllerGraveyardSpec {
    pub zone: Zone,
    pub is_spell: bool,
    pub types_any: Vec<CardType>,
    pub count: u32,
    pub exclude_self: bool,
}

impl ManaValueAtMostControllerGraveyardSpec {
    pub fn validate(&self) -> Result<(), &'static str> {
        if self.count != 1 {
            return Err("mana_value_at_most_target_controller_graveyard requires count == 1");
        }
        match (self.zone, self.is_spell) {
            (Zone::Stack, true) => {
                if !self.types_any.is_empty() {
                    return Err("stack spell graveyard-bound target must not specify types_any");
                }
                Ok(())
            }
            (Zone::Battlefield, false) => {
                if self.types_any.is_empty() {
                    return Err("battlefield graveyard-bound target requires non-empty types_any");
                }
                Ok(())
            }
            _ => Err("mana_value_at_most_target_controller_graveyard only admits stack spell or battlefield permanent"),
        }
    }
}

/// Closed union of stack spell/ability predicates (including *Consign to Memory*).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum StackPredicateKind {
    // Mixed spell/ability unions
    TriggeredAbilityOrColorlessSpell,
    AbilityOrLegendarySpell,
    InstantSorceryOrTriggeredAbility,
    InstantSorceryOrActivatedTriggeredAbility,
    // Spell-only characteristic predicates
    SpellFromGraveyard,
    SpellWithPrintedManaCostX,
    CreatureSpellPowerOrToughnessLe2,
    // Pure stack ability predicates
    UnqualifiedAbility,
    ActivatedAbility,
    TriggeredAbility,
    ActivatedOrTriggeredAbility,
    ActivatedArtifactSource,
    ArtifactAbilitySource,
    ColorlessAbilitySource,
    ArtifactOrEnchantmentAbilitySource,
    EnchantmentAbilitySource,
    ActivatedArtifactCreatureEnchantmentLandSource,
    DifferentLegendaryNoncommanderAbilitySource,
    // Stack-targets-of-stack predicates (`*_targets_*_v1`)
    SpellTargetsControlledPermanentV1,
    SpellTargetsControlledCreatureV1,
    SpellTargetsCreatureV1,
    InstantOrAuraTargetsControlledPermanentV1,
    SpellTargetsEnchantmentV1,
    StackTargetsCreatureV1,
    StackTargetsControllerOrControlledCreatureV1,
    StackTargetsControlledPermanentV1,
    SpellTargetsControllerOrControlledPermanentV1,
    SpellTargetsControllerV1,
    SpellTargetsControlledArtifactOrCreatureV1,
    SpellTargetsCurrentAbilitySourceV1,
    SpellTargetsPlayerV1,
}

impl StackPredicateKind {
    pub fn from_wire(raw: &str) -> Option<Self> {
        match raw {
            "triggered_ability_or_colorless_spell" => Some(Self::TriggeredAbilityOrColorlessSpell),
            "ability_or_legendary_spell" => Some(Self::AbilityOrLegendarySpell),
            "instant_sorcery_or_triggered_ability" => Some(Self::InstantSorceryOrTriggeredAbility),
            "instant_sorcery_or_activated_triggered_ability" => {
                Some(Self::InstantSorceryOrActivatedTriggeredAbility)
            }
            "spell_from_graveyard" => Some(Self::SpellFromGraveyard),
            "spell_with_printed_mana_cost_x" => Some(Self::SpellWithPrintedManaCostX),
            "creature_spell_power_or_toughness_le_2" => {
                Some(Self::CreatureSpellPowerOrToughnessLe2)
            }
            "activated_ability" => Some(Self::ActivatedAbility),
            "triggered_ability" => Some(Self::TriggeredAbility),
            "activated_or_triggered_ability" => Some(Self::ActivatedOrTriggeredAbility),
            "activated_artifact_source" => Some(Self::ActivatedArtifactSource),
            "artifact_ability_source" => Some(Self::ArtifactAbilitySource),
            "colorless_ability_source" => Some(Self::ColorlessAbilitySource),
            "artifact_or_enchantment_ability_source" => {
                Some(Self::ArtifactOrEnchantmentAbilitySource)
            }
            "enchantment_ability_source" => Some(Self::EnchantmentAbilitySource),
            "activated_artifact_creature_enchantment_land_source" => {
                Some(Self::ActivatedArtifactCreatureEnchantmentLandSource)
            }
            "different_legendary_noncommander_ability_source" => {
                Some(Self::DifferentLegendaryNoncommanderAbilitySource)
            }
            "spell_targets_controlled_permanent_v1" => Some(Self::SpellTargetsControlledPermanentV1),
            "spell_targets_controlled_creature_v1" => Some(Self::SpellTargetsControlledCreatureV1),
            "spell_targets_creature_v1" => Some(Self::SpellTargetsCreatureV1),
            "instant_or_aura_targets_controlled_permanent_v1" => {
                Some(Self::InstantOrAuraTargetsControlledPermanentV1)
            }
            "spell_targets_enchantment_v1" => Some(Self::SpellTargetsEnchantmentV1),
            "stack_targets_creature_v1" => Some(Self::StackTargetsCreatureV1),
            "stack_targets_controller_or_controlled_creature_v1" => {
                Some(Self::StackTargetsControllerOrControlledCreatureV1)
            }
            "stack_targets_controlled_permanent_v1" => Some(Self::StackTargetsControlledPermanentV1),
            "spell_targets_controller_or_controlled_permanent_v1" => {
                Some(Self::SpellTargetsControllerOrControlledPermanentV1)
            }
            "spell_targets_controller_v1" => Some(Self::SpellTargetsControllerV1),
            "spell_targets_controlled_artifact_or_creature_v1" => {
                Some(Self::SpellTargetsControlledArtifactOrCreatureV1)
            }
            "spell_targets_current_ability_source_v1" => {
                Some(Self::SpellTargetsCurrentAbilitySourceV1)
            }
            "spell_targets_player_v1" => Some(Self::SpellTargetsPlayerV1),
            _ => None,
        }
    }

    pub fn required_domain(self) -> StackTargetDomain {
        match self {
            Self::TriggeredAbilityOrColorlessSpell
            | Self::AbilityOrLegendarySpell
            | Self::InstantSorceryOrTriggeredAbility
            | Self::InstantSorceryOrActivatedTriggeredAbility
            | Self::StackTargetsCreatureV1
            | Self::StackTargetsControllerOrControlledCreatureV1
            | Self::StackTargetsControlledPermanentV1 => StackTargetDomain::SpellOrAbility,
            Self::SpellFromGraveyard
            | Self::SpellWithPrintedManaCostX
            | Self::CreatureSpellPowerOrToughnessLe2
            | Self::SpellTargetsControlledPermanentV1
            | Self::SpellTargetsControlledCreatureV1
            | Self::SpellTargetsCreatureV1
            | Self::InstantOrAuraTargetsControlledPermanentV1
            | Self::SpellTargetsEnchantmentV1
            | Self::SpellTargetsControllerOrControlledPermanentV1
            | Self::SpellTargetsControllerV1
            | Self::SpellTargetsControlledArtifactOrCreatureV1
            | Self::SpellTargetsCurrentAbilitySourceV1
            | Self::SpellTargetsPlayerV1 => StackTargetDomain::SpellOnly,
            Self::UnqualifiedAbility
            | Self::ActivatedAbility
            | Self::TriggeredAbility
            | Self::ActivatedOrTriggeredAbility
            | Self::ActivatedArtifactSource
            | Self::ArtifactAbilitySource
            | Self::ColorlessAbilitySource
            | Self::ArtifactOrEnchantmentAbilitySource
            | Self::EnchantmentAbilitySource
            | Self::ActivatedArtifactCreatureEnchantmentLandSource
            | Self::DifferentLegendaryNoncommanderAbilitySource => StackTargetDomain::AbilityOnly,
        }
    }

    pub fn ability_kind(self) -> Option<StackAbilityKind> {
        match self {
            Self::ActivatedAbility
            | Self::ActivatedArtifactSource
            | Self::ActivatedArtifactCreatureEnchantmentLandSource => {
                Some(StackAbilityKind::Activated)
            }
            Self::TriggeredAbility => Some(StackAbilityKind::Triggered),
            Self::UnqualifiedAbility
            | Self::ActivatedOrTriggeredAbility
            | Self::ArtifactAbilitySource
            | Self::ColorlessAbilitySource
            | Self::ArtifactOrEnchantmentAbilitySource
            | Self::EnchantmentAbilitySource
            | Self::DifferentLegendaryNoncommanderAbilitySource => Some(StackAbilityKind::Any),
            _ => None,
        }
    }
}

/// Typed spec for stack spell/ability union & characteristic predicates.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct StackPredicateSpec {
    pub domain: StackTargetDomain,
    pub kind: StackPredicateKind,
    pub ability_kind: Option<StackAbilityKind>,
    pub controller_relation: ControllerRelation,
    pub cardinality: TargetCardinalitySpec,
    pub exclude_self: bool,
}

impl StackPredicateSpec {
    pub fn validate(&self) -> Result<(), &'static str> {
        self.cardinality.validate()?;
        if self.domain != self.kind.required_domain() {
            return Err("stack predicate domain does not match predicate kind");
        }
        if self.ability_kind != self.kind.ability_kind() {
            return Err("stack predicate ability_kind does not match predicate kind");
        }
        if self.controller_relation != ControllerRelation::Any
            && self.domain != StackTargetDomain::AbilityOnly
        {
            return Err("controller_relation is only admitted on stack ability predicates");
        }
        Ok(())
    }
}

/// Predicate selector for `zones: ["player", "battlefield"], categories: ["player", "permanent"]`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PlayerOrPermanentPredicateKind {
    PlayerOrCreatureOrPlaneswalker,
    Damageable,
}

/// Typed spec for `player_or_creature_or_planeswalker` and `damageable`
/// (*Ward of Piety*, *Zhalfirin Crusader*, *Nicol Bolas, God-Pharaoh*,
/// *Wrathful Red Dragon*, *Wrathful Raptors*, *Pain for All*).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PlayerOrPermanentTargetSpec {
    pub predicate: PlayerOrPermanentPredicateKind,
    pub controller_relation: ControllerRelation,
    pub subtypes_none: Vec<String>,
    pub count: u32,
    pub exclude_self: bool,
    pub group_id: Option<String>,
}

impl PlayerOrPermanentTargetSpec {
    pub fn validate(&self) -> Result<(), &'static str> {
        if self.count != 1 {
            return Err("player-or-permanent target predicates require count == 1");
        }
        if self.controller_relation == ControllerRelation::ContextController {
            return Err("player-or-permanent target predicate does not admit controller_relation `you`");
        }
        if self.subtypes_none.iter().any(|s| s.trim().is_empty()) {
            return Err("subtypes_none entries must be non-empty");
        }
        if self.predicate == PlayerOrPermanentPredicateKind::PlayerOrCreatureOrPlaneswalker
            && !self.subtypes_none.is_empty()
        {
            return Err("player_or_creature_or_planeswalker does not admit subtypes_none");
        }
        if let Some(id) = &self.group_id {
            if id.trim().is_empty() {
                return Err("target group id must be non-empty");
            }
        }
        Ok(())
    }
}

/// Unified Wave 8F target-predicate spec parsed from corpus JSON.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum W8TargetPredicateSpec {
    AnnouncedStackTarget(AnnouncedStackTargetSpec),
    ManaValueAtMostControllerGraveyard(ManaValueAtMostControllerGraveyardSpec),
    StackPredicate(StackPredicateSpec),
    PlayerOrPermanent(PlayerOrPermanentTargetSpec),
}

impl W8TargetPredicateSpec {
    pub fn validate(&self) -> Result<(), &'static str> {
        match self {
            Self::AnnouncedStackTarget(spec) => spec.validate(),
            Self::ManaValueAtMostControllerGraveyard(spec) => spec.validate(),
            Self::StackPredicate(spec) => spec.validate(),
            Self::PlayerOrPermanent(spec) => spec.validate(),
        }
    }

    /// Explicit fail-closed diagnostic naming the exact missing runtime target variant.
    pub fn missing_runtime_diagnostic(&self) -> String {
        match self {
            Self::AnnouncedStackTarget(spec) => format!(
                "w8_target_predicates: missing runtime TargetRequirement variant for announced stack target {:?} (domain={:?}, count={}, exclude_self={})",
                spec.kind, spec.domain, spec.count, spec.exclude_self
            ),
            Self::ManaValueAtMostControllerGraveyard(spec) => format!(
                "w8_target_predicates: missing runtime TargetRequirement variant for mana_value_at_most_target_controller_graveyard (zone={:?}, is_spell={}, types_any={:?}, exclude_self={})",
                spec.zone, spec.is_spell, spec.types_any, spec.exclude_self
            ),
            Self::StackPredicate(spec) => format!(
                "w8_target_predicates: missing runtime TargetRequirement variant for stack predicate {:?} (domain={:?}, ability_kind={:?}, controller={:?}, exclude_self={})",
                spec.kind, spec.domain, spec.ability_kind, spec.controller_relation, spec.exclude_self
            ),
            Self::PlayerOrPermanent(spec) => format!(
                "w8_target_predicates: missing runtime TargetRequirement variant for player-or-permanent predicate {:?} (controller={:?}, subtypes_none={:?}, exclude_self={})",
                spec.predicate, spec.controller_relation, spec.subtypes_none, spec.exclude_self
            ),
        }
    }
}

/// Parse any Wave 8F target predicate shape from a raw target map (direct target,
/// modal branch, or target group).
///
/// - Returns `Ok(None)` when the map does not use any Wave 8F domain/predicate.
/// - Returns `Ok(Some(spec))` after strict key + domain + invariant validation.
/// - Returns `Err(_)` immediately if a recognized Wave 8F predicate is malformed.
pub fn try_parse_target_predicate_spec(
    map: &Map<String, Value>,
) -> LoweringResult<Option<W8TargetPredicateSpec>> {
    let zones = match map.get("zones") {
        Some(v) => exact_str_list(v, "target.zones")?
            .into_iter()
            .map(ToOwned::to_owned)
            .collect::<Vec<_>>(),
        None => return Ok(None),
    };
    let categories = match map.get("categories") {
        Some(v) => exact_str_list(v, "target.categories")?
            .into_iter()
            .map(ToOwned::to_owned)
            .collect::<Vec<_>>(),
        None => return Ok(None),
    };
    let predicate_raw = match map.get("predicate") {
        None => None,
        Some(v) => Some(exact_str(v, "target.predicate")?),
    };

    // 1) Announced stack target predicates (direct + Untimely Malfunction mode 2)
    if let Some(pred) = predicate_raw {
        let kind = match pred {
            "single_announced_stack_target" => {
                Some(AnnouncedStackTargetKind::SingleAnnouncedStackTarget)
            }
            "announced_stack_target" => Some(AnnouncedStackTargetKind::AnnouncedStackTarget),
            "spell_targets_only_one_permanent_or_player" => {
                Some(AnnouncedStackTargetKind::SpellTargetsOnlyOnePermanentOrPlayer)
            }
            _ => None,
        };
        if let Some(kind) = kind {
            let domain = if has_domain(&zones, &categories, &["stack"], &["spell"]) {
                StackTargetDomain::SpellOnly
            } else if has_domain(&zones, &categories, &["stack"], &["spell", "ability"]) {
                StackTargetDomain::SpellOrAbility
            } else {
                return Err(err(format!(
                    "target predicate `{pred}` requires stack spell or spell+ability domain"
                )));
            };
            // Allow modal `effects`/`mechanics` only when present on modal branches.
            let allowed: &[&str] = if map.contains_key("effects") || map.contains_key("mechanics") {
                &[
                    "categories",
                    "count",
                    "effects",
                    "mechanics",
                    "predicate",
                    "source_exclusion",
                    "zones",
                ]
            } else {
                ANNOUNCED_STACK_ALLOWED_KEYS
            };
            check_allowed_keys(map, allowed, pred)?;
            let count = match parse_exact_count_or_up_to(map, pred, false)? {
                TargetCardinalitySpec::Exact(n) => n,
                TargetCardinalitySpec::UpTo(_) => {
                    return Err(err(format!("{pred} does not admit up_to")));
                }
            };
            let exclude_self = parse_optional_bool(map, "source_exclusion", pred)?;
            let spec = AnnouncedStackTargetSpec {
                domain,
                kind,
                count,
                exclude_self,
            };
            spec.validate().map_err(err)?;
            return Ok(Some(W8TargetPredicateSpec::AnnouncedStackTarget(spec)));
        }
    }

    // 2) mana_value_at_most_target_controller_graveyard (Drown in the Loch)
    if predicate_raw == Some("mana_value_at_most_target_controller_graveyard") {
        let label = "mana_value_at_most_target_controller_graveyard";
        check_allowed_keys(map, GRAVEYARD_MV_ALLOWED_KEYS, label)?;
        let (zone, is_spell) = if has_domain(&zones, &categories, &["stack"], &["spell"]) {
            (Zone::Stack, true)
        } else if has_domain(&zones, &categories, &["battlefield"], &["permanent"]) {
            (Zone::Battlefield, false)
        } else {
            return Err(err(format!(
                "{label} only admits stack spell or battlefield permanent domains"
            )));
        };
        let count = match parse_exact_count_or_up_to(map, label, false)? {
            TargetCardinalitySpec::Exact(n) => n,
            TargetCardinalitySpec::UpTo(_) => {
                return Err(err(format!("{label} does not admit up_to")));
            }
        };
        let exclude_self = parse_optional_bool(map, "source_exclusion", label)?;
        let types_any = match map.get("types_any") {
            None => Vec::new(),
            Some(v) => {
                let raw_list = exact_str_list(v, "mana_value_at_most_target_controller_graveyard.types_any")?;
                raw_list
                    .into_iter()
                    .map(parse_card_type)
                    .collect::<LoweringResult<Vec<_>>>()?
            }
        };
        let spec = ManaValueAtMostControllerGraveyardSpec {
            zone,
            is_spell,
            types_any,
            count,
            exclude_self,
        };
        spec.validate().map_err(err)?;
        return Ok(Some(
            W8TargetPredicateSpec::ManaValueAtMostControllerGraveyard(spec),
        ));
    }

    // 3) Player-or-permanent battlefield target predicates
    if let Some(pred) = predicate_raw {
        let kind = match pred {
            "player_or_creature_or_planeswalker" => {
                Some(PlayerOrPermanentPredicateKind::PlayerOrCreatureOrPlaneswalker)
            }
            "damageable" => Some(PlayerOrPermanentPredicateKind::Damageable),
            _ => None,
        };
        if let Some(predicate) = kind {
            if !has_domain(
                &zones,
                &categories,
                &["player", "battlefield"],
                &["player", "permanent"],
            ) {
                return Err(err(format!(
                    "target predicate `{pred}` requires zones=[player,battlefield] and categories=[player,permanent]"
                )));
            }
            check_allowed_keys(map, PLAYER_OR_PERMANENT_ALLOWED_KEYS, pred)?;
            let count = match parse_exact_count_or_up_to(map, pred, false)? {
                TargetCardinalitySpec::Exact(n) => n,
                TargetCardinalitySpec::UpTo(_) => {
                    return Err(err(format!("{pred} does not admit up_to")));
                }
            };
            let controller_relation = parse_controller_relation_strict(map, pred)?;
            let exclude_self = parse_optional_bool(map, "source_exclusion", pred)?;
            let subtypes_none = if map.contains_key("subtypes_none") {
                let list = parse_string_vec(map, "subtypes_none", pred)?;
                if list.is_empty() {
                    return Err(err(format!("{pred}.subtypes_none must be non-empty")));
                }
                list
            } else {
                Vec::new()
            };
            let group_id = match map.get("id") {
                None => None,
                Some(v) => Some(exact_str(v, &format!("{pred}.id"))?.to_owned()),
            };
            let spec = PlayerOrPermanentTargetSpec {
                predicate,
                controller_relation,
                subtypes_none,
                count,
                exclude_self,
                group_id,
            };
            spec.validate().map_err(err)?;
            return Ok(Some(W8TargetPredicateSpec::PlayerOrPermanent(spec)));
        }
    }

    // 4) Stack spell/ability union & characteristic predicates (including unqualified stack ability)
    if let Some(pred) = predicate_raw {
        if let Some(kind) = StackPredicateKind::from_wire(pred) {
            let domain = if has_domain(&zones, &categories, &["stack"], &["spell"]) {
                StackTargetDomain::SpellOnly
            } else if has_domain(&zones, &categories, &["stack"], &["ability"]) {
                StackTargetDomain::AbilityOnly
            } else if has_domain(&zones, &categories, &["stack"], &["spell", "ability"]) {
                StackTargetDomain::SpellOrAbility
            } else {
                return Err(err(format!(
                    "stack predicate `{pred}` requires a stack domain"
                )));
            };
            let allowed: &[&str] = if map.contains_key("effects") || map.contains_key("mechanics") {
                &[
                    "categories",
                    "controller_relation",
                    "count",
                    "effects",
                    "mechanics",
                    "predicate",
                    "source_exclusion",
                    "up_to",
                    "zones",
                ]
            } else {
                STACK_UNION_ALLOWED_KEYS
            };
            check_allowed_keys(map, allowed, pred)?;
            let cardinality = parse_exact_count_or_up_to(map, pred, true)?;
            let controller_relation = parse_controller_relation_strict(map, pred)?;
            let exclude_self = parse_optional_bool(map, "source_exclusion", pred)?;
            let spec = StackPredicateSpec {
                domain,
                kind,
                ability_kind: kind.ability_kind(),
                controller_relation,
                cardinality,
                exclude_self,
            };
            spec.validate().map_err(err)?;
            return Ok(Some(W8TargetPredicateSpec::StackPredicate(spec)));
        }
    } else if has_domain(&zones, &categories, &["stack"], &["ability"]) {
        let label = "stack_ability";
        let allowed: &[&str] = if map.contains_key("effects") || map.contains_key("mechanics") {
            &[
                "categories",
                "controller_relation",
                "count",
                "effects",
                "mechanics",
                "source_exclusion",
                "up_to",
                "zones",
            ]
        } else {
            STACK_UNION_ALLOWED_KEYS
        };
        check_allowed_keys(map, allowed, label)?;
        let cardinality = parse_exact_count_or_up_to(map, label, true)?;
        let controller_relation = parse_controller_relation_strict(map, label)?;
        let exclude_self = parse_optional_bool(map, "source_exclusion", label)?;
        let spec = StackPredicateSpec {
            domain: StackTargetDomain::AbilityOnly,
            kind: StackPredicateKind::UnqualifiedAbility,
            ability_kind: Some(StackAbilityKind::Any),
            controller_relation,
            cardinality,
            exclude_self,
        };
        spec.validate().map_err(err)?;
        return Ok(Some(W8TargetPredicateSpec::StackPredicate(spec)));
    }

    Ok(None)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn as_map(value: Value) -> Map<String, Value> {
        match value {
            Value::Object(map) => map,
            _ => panic!("expected JSON object"),
        }
    }

    #[test]
    fn parses_single_announced_stack_target_willbender_and_ricochet_trap() {
        let willbender = as_map(json!({
            "categories": ["spell", "ability"],
            "count": 1,
            "predicate": "single_announced_stack_target",
            "zones": ["stack"]
        }));
        let spec = try_parse_target_predicate_spec(&willbender)
            .expect("valid")
            .expect("matched");
        assert_eq!(
            spec,
            W8TargetPredicateSpec::AnnouncedStackTarget(AnnouncedStackTargetSpec {
                domain: StackTargetDomain::SpellOrAbility,
                kind: AnnouncedStackTargetKind::SingleAnnouncedStackTarget,
                count: 1,
                exclude_self: false,
            })
        );

        let ricochet = as_map(json!({
            "categories": ["spell"],
            "count": 1,
            "predicate": "single_announced_stack_target",
            "zones": ["stack"]
        }));
        let spec = try_parse_target_predicate_spec(&ricochet)
            .expect("valid")
            .expect("matched");
        assert!(matches!(
            spec,
            W8TargetPredicateSpec::AnnouncedStackTarget(AnnouncedStackTargetSpec {
                domain: StackTargetDomain::SpellOnly,
                kind: AnnouncedStackTargetKind::SingleAnnouncedStackTarget,
                ..
            })
        ));
    }

    #[test]
    fn parses_drown_in_the_loch_both_modes() {
        let mode_1 = as_map(json!({
            "categories": ["spell"],
            "count": 1,
            "effects": [{"op": "counter_stack_target", "stack": "$target.0"}],
            "mechanics": ["counter", "cr-115-targets", "target-controller-graveyard-mana-value"],
            "predicate": "mana_value_at_most_target_controller_graveyard",
            "source_exclusion": true,
            "zones": ["stack"]
        }));
        let spec_1 = try_parse_target_predicate_spec(&mode_1)
            .expect("valid")
            .expect("matched");
        assert_eq!(
            spec_1,
            W8TargetPredicateSpec::ManaValueAtMostControllerGraveyard(
                ManaValueAtMostControllerGraveyardSpec {
                    zone: Zone::Stack,
                    is_spell: true,
                    types_any: Vec::new(),
                    count: 1,
                    exclude_self: true,
                }
            )
        );

        let mode_2 = as_map(json!({
            "categories": ["permanent"],
            "count": 1,
            "effects": [{"card": "$target.0", "op": "destroy"}],
            "mechanics": ["destroy", "cr-115-targets", "target-controller-graveyard-mana-value"],
            "predicate": "mana_value_at_most_target_controller_graveyard",
            "types_any": ["creature"],
            "zones": ["battlefield"]
        }));
        let spec_2 = try_parse_target_predicate_spec(&mode_2)
            .expect("valid")
            .expect("matched");
        assert_eq!(
            spec_2,
            W8TargetPredicateSpec::ManaValueAtMostControllerGraveyard(
                ManaValueAtMostControllerGraveyardSpec {
                    zone: Zone::Battlefield,
                    is_spell: false,
                    types_any: vec![CardType::Creature],
                    count: 1,
                    exclude_self: false,
                }
            )
        );
    }

    #[test]
    fn parses_consign_to_memory_and_sibling_stack_predicates() {
        let consign = as_map(json!({
            "categories": ["spell", "ability"],
            "count": 1,
            "predicate": "triggered_ability_or_colorless_spell",
            "source_exclusion": true,
            "zones": ["stack"]
        }));
        let spec = try_parse_target_predicate_spec(&consign)
            .expect("valid")
            .expect("matched");
        assert_eq!(
            spec,
            W8TargetPredicateSpec::StackPredicate(StackPredicateSpec {
                domain: StackTargetDomain::SpellOrAbility,
                kind: StackPredicateKind::TriggeredAbilityOrColorlessSpell,
                ability_kind: None,
                controller_relation: ControllerRelation::Any,
                cardinality: TargetCardinalitySpec::Exact(1),
                exclude_self: true,
            })
        );

        let tidebinder = as_map(json!({
            "categories": ["ability"],
            "source_exclusion": true,
            "up_to": 1,
            "zones": ["stack"]
        }));
        let spec = try_parse_target_predicate_spec(&tidebinder)
            .expect("valid")
            .expect("matched");
        assert_eq!(
            spec,
            W8TargetPredicateSpec::StackPredicate(StackPredicateSpec {
                domain: StackTargetDomain::AbilityOnly,
                kind: StackPredicateKind::UnqualifiedAbility,
                ability_kind: Some(StackAbilityKind::Any),
                controller_relation: ControllerRelation::Any,
                cardinality: TargetCardinalitySpec::UpTo(1),
                exclude_self: true,
            })
        );
    }

    #[test]
    fn parses_ward_of_piety_nicol_bolas_and_wrathful_red_dragon() {
        let ward = as_map(json!({
            "categories": ["player", "permanent"],
            "count": 1,
            "predicate": "player_or_creature_or_planeswalker",
            "zones": ["player", "battlefield"]
        }));
        assert_eq!(
            try_parse_target_predicate_spec(&ward)
                .expect("valid")
                .expect("matched"),
            W8TargetPredicateSpec::PlayerOrPermanent(PlayerOrPermanentTargetSpec {
                predicate: PlayerOrPermanentPredicateKind::PlayerOrCreatureOrPlaneswalker,
                controller_relation: ControllerRelation::Any,
                subtypes_none: Vec::new(),
                count: 1,
                exclude_self: false,
                group_id: None,
            })
        );

        let dragon = as_map(json!({
            "categories": ["player", "permanent"],
            "count": 1,
            "predicate": "damageable",
            "subtypes_none": ["dragon"],
            "zones": ["player", "battlefield"]
        }));
        assert_eq!(
            try_parse_target_predicate_spec(&dragon)
                .expect("valid")
                .expect("matched"),
            W8TargetPredicateSpec::PlayerOrPermanent(PlayerOrPermanentTargetSpec {
                predicate: PlayerOrPermanentPredicateKind::Damageable,
                controller_relation: ControllerRelation::Any,
                subtypes_none: vec!["dragon".to_owned()],
                count: 1,
                exclude_self: false,
                group_id: None,
            })
        );
    }

    #[test]
    fn rejects_invalid_domains_unknown_keys_and_zero_counts() {
        let bad_key = as_map(json!({
            "categories": ["spell"],
            "count": 1,
            "extra": true,
            "predicate": "single_announced_stack_target",
            "zones": ["stack"]
        }));
        assert!(try_parse_target_predicate_spec(&bad_key).is_err());

        let zero_count = as_map(json!({
            "categories": ["player", "permanent"],
            "count": 0,
            "predicate": "damageable",
            "zones": ["player", "battlefield"]
        }));
        assert!(try_parse_target_predicate_spec(&zero_count).is_err());

        let bad_subtype_on_ward = as_map(json!({
            "categories": ["player", "permanent"],
            "count": 1,
            "predicate": "player_or_creature_or_planeswalker",
            "subtypes_none": ["dragon"],
            "zones": ["player", "battlefield"]
        }));
        assert!(try_parse_target_predicate_spec(&bad_subtype_on_ward).is_err());

        let bad_graveyard_domain = as_map(json!({
            "categories": ["card"],
            "count": 1,
            "predicate": "mana_value_at_most_target_controller_graveyard",
            "zones": ["graveyard"]
        }));
        assert!(try_parse_target_predicate_spec(&bad_graveyard_domain).is_err());
    }
}
