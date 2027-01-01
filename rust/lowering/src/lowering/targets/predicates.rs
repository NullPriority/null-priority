//! W8_HOOKLIST:
//! // 1) src/game/lowering/mod.rs:
//! //    pub mod w8_target_predicates;
//! // 2) src/game/lowering/targets.rs (in `lower_target_requirement`, right before the
//! //    `target domain is outside the admitted independent object groups` fallback error):
//! //    if let Some(spec) = crate::lowering::targets::predicates::try_parse_target_predicate_spec(map)? {
//! //        return Err(crate::lowering::context::LoweringError::native(
//! //            spec.missing_runtime_diagnostic(),
//! //        ));
//! //    }
//! //    // Once `TargetRequirement` gains the corresponding runtime variants, replace the
//! //    // diagnostic return above with direct lowering from `spec`.
//! // 3) src/game/lowering/targets.rs (for modal branches & target groups, e.g. Drown in the
//! //    Loch, Untimely Malfunction, Dawn Charm, Pain for All):
//! //    call `crate::lowering::targets::predicates::try_parse_target_predicate_spec(branch_or_group_map)?`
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

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::lowering::context::{
    LoweringResult, exact_bool, exact_str, exact_str_list, exact_u32,
    err,};
use crate::lowering::predicates::parse_card_type;
use _np_rules_native::game::artifacts::CardType;
use _np_rules_native::game::artifacts::action_targets::{StackAbilityKind, TargetRequirement};
use _np_rules_native::game::artifacts::object_predicate::{
    ControllerRelation, ControllerSeatBinding, ManaValueFilter, ObjectPredicate, PowerBound, StackItemFilter, TargetPredicateFilter,
};
use _np_rules_native::game::state::Zone;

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

const SOURCE_POWER_ALLOWED_KEYS: &[&str] = &[
    "another",
    "categories",
    "controller_relation",
    "controller_seat",
    "count",
    "max",
    "min",
    "owner_relation",
    "predicate",
    "source_exclusion",
    "subtypes_none",
    "types_any",
    "types_none",
    "zones",
];

const PERMANENT_OR_SUSPENDED_ALLOWED_KEYS: &[&str] = &[
    "categories",
    "controller",
    "count",
    "id",
    "owner",
    "predicate",
    "zones",
];

const PERMANENT_OR_SUSPENDED_MODAL_ALLOWED_KEYS: &[&str] = &[
    "categories",
    "controller",
    "count",
    "effects",
    "id",
    "mechanics",
    "owner",
    "predicate",
    "zones",
];

const SPELL_OR_CREATURE_ALLOWED_KEYS: &[&str] = &[
    "categories",
    "count",
    "id",
    "predicate",
    "source_exclusion",
    "zones",
];

const SPELL_NONLAND_PERMANENT_OR_GRAVEYARD_ALLOWED_KEYS: &[&str] = &[
    "categories",
    "count",
    "id",
    "predicate",
    "source_exclusion",
    "zones",
];

const SOURCE_CHOSEN_ALLOWED_KEYS: &[&str] = &[
    "categories",
    "controller_relation",
    "count",
    "owner_relation",
    "predicate",
    "types_any",
    "zones",
];

const GREATEST_POWER_ALLOWED_KEYS: &[&str] = &[
    "categories",
    "controller_relation",
    "count",
    "predicate",
    "types_any",
    "zones",
];

const LIFE_GAINED_MV_ALLOWED_KEYS: &[&str] = &[
    "categories",
    "count",
    "max",
    "min",
    "owner_relation",
    "predicate",
    "types_any",
    "zones",
];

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

fn parse_optional_bool(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<bool> {
    match map.get(key) {
        None => Ok(false),
        Some(value) => exact_bool(value, &format!("{label}.{key}")),
    }
}

fn parse_controller_relation_strict(
    map: &Map<String, Value>,
    label: &str,
) -> LoweringResult<ControllerRelation> {
    parse_controller_relation_key_strict(map, "controller_relation", label)
}

fn parse_controller_relation_key_strict(
    map: &Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<ControllerRelation> {
    match map.get(key) {
        None => Ok(ControllerRelation::Any),
        Some(value) => match exact_str(value, &format!("{label}.{key}"))? {
            "any" => Ok(ControllerRelation::Any),
            "you" => Ok(ControllerRelation::ContextController),
            "opponent" => Ok(ControllerRelation::Opponent),
            other => Err(err(format!("{label} has unsupported {key} `{other}`"))),
        },
    }
}

fn parse_optional_controller_seat(
    map: &Map<String, Value>,
    label: &str,
) -> LoweringResult<Option<ControllerSeatBinding>> {
    match map.get("controller_seat") {
        None => Ok(None),
        Some(value) => match exact_str(value, &format!("{label}.controller_seat"))? {
            "$context.defending_player" => Ok(Some(ControllerSeatBinding::DefendingPlayer)),
            "$context.target" => Ok(Some(ControllerSeatBinding::TargetPlayer)),
            "$context.player" => Ok(Some(ControllerSeatBinding::ContextPlayer)),
            other => Err(err(format!(
                "{label} has unsupported controller_seat `{other}`"
            ))),
        },
    }
}

fn parse_optional_card_type_vec(
    map: &Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<Vec<CardType>> {
    match map.get(key) {
        None => Ok(Vec::new()),
        Some(value) => {
            let raw_list = exact_str_list(value, &format!("{label}.{key}"))?;
            if raw_list.is_empty() {
                return Err(err(format!("{label}.{key} must be non-empty")));
            }
            raw_list.into_iter().map(parse_card_type).collect()
        }
    }
}

fn parse_optional_string_vec(
    map: &Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<Vec<String>> {
    if !map.contains_key(key) {
        return Ok(Vec::new());
    }
    let list = parse_string_vec(map, key, label)?;
    if list.is_empty() {
        return Err(err(format!("{label}.{key} must be non-empty")));
    }
    Ok(list)
}

fn parse_optional_group_id(map: &Map<String, Value>, label: &str) -> LoweringResult<Option<String>> {
    match map.get("id") {
        None => Ok(None),
        Some(v) => {
            let id = exact_str(v, &format!("{label}.id"))?;
            if id.trim().is_empty() {
                return Err(err(format!("{label}.id must be non-empty")));
            }
            Ok(Some(id.to_owned()))
        }
    }
}

fn parse_exact_count_or_range(
    map: &Map<String, Value>,
    label: &str,
) -> LoweringResult<TargetCardinalitySpec> {
    let has_count = map.contains_key("count");
    let has_min = map.contains_key("min");
    let has_max = map.contains_key("max");
    let has_up_to = map.contains_key("up_to");
    if has_up_to {
        return Err(err(format!("{label} does not admit `up_to`")));
    }
    match (has_count, has_min, has_max) {
        (true, false, false) => {
            let count = exact_u32(
                map.get("count").expect("checked contains_key"),
                &format!("{label}.count"),
            )?;
            if count == 0 {
                return Err(err(format!("{label}.count must be positive")));
            }
            Ok(TargetCardinalitySpec::Exact(count))
        }
        (false, true, true) => {
            let min = exact_u32(
                map.get("min").expect("checked contains_key"),
                &format!("{label}.min"),
            )?;
            let max = exact_u32(
                map.get("max").expect("checked contains_key"),
                &format!("{label}.max"),
            )?;
            if max == 0 || min > max {
                return Err(err(format!(
                    "{label} has invalid min/max range ({min}..={max})"
                )));
            }
            Ok(TargetCardinalitySpec::Range { min, max })
        }
        (true, _, _) => Err(err(format!(
            "{label} cannot combine `count` with `min`/`max`"
        ))),
        (false, true, false) | (false, false, true) => Err(err(format!(
            "{label} must specify both `min` and `max` together"
        ))),
        (false, false, false) => Err(err(format!(
            "{label} is missing required `count` or `min`/`max`"
        ))),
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
        (true, true) => Err(err(format!(
            "{label} cannot specify both `count` and `up_to`"
        ))),
        (false, true) => Err(err(format!("{label} does not admit `up_to`"))),
        (false, false) => Err(err(format!("{label} is missing required `count`"))),
    }
}

fn has_domain(
    zones: &[String],
    categories: &[String],
    want_zones: &[&str],
    want_cats: &[&str],
) -> bool {
    zones.len() == want_zones.len()
        && categories.len() == want_cats.len()
        && zones.iter().zip(want_zones).all(|(a, b)| a == b)
        && categories.iter().zip(want_cats).all(|(a, b)| a == b)
}

/// Cardinality of a parsed target predicate spec.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum TargetCardinalitySpec {
    Exact(u32),
    UpTo(u32),
    Range { min: u32, max: u32 },
}

impl TargetCardinalitySpec {
    pub(crate) fn validate(&self) -> Result<(), &'static str> {
        match self {
            Self::Exact(n) | Self::UpTo(n) if *n > 0 => Ok(()),
            Self::Range { min, max } if *max > 0 && *min <= *max => Ok(()),
            _ => Err("target cardinality must be positive and well-formed"),
        }
    }
}

/// Categories admitted on the stack for retarget/counter/copy predicates.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum StackTargetDomain {
    SpellOnly,
    AbilityOnly,
    SpellOrAbility,
}

/// Exact announced-target stack predicate (*Willbender*, *Ricochet Trap*, *Wyll's Reversal*, *Chef's Kiss*).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum AnnouncedStackTargetKind {
    SingleAnnouncedStackTarget,
    AnnouncedStackTarget,
    SpellTargetsOnlyOnePermanentOrPlayer,
}

/// Typed spec for stack objects filtered by their announced target structure.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct AnnouncedStackTargetSpec {
    pub(crate) domain: StackTargetDomain,
    pub(crate) kind: AnnouncedStackTargetKind,
    pub(crate) count: u32,
    pub(crate) exclude_self: bool,
}

impl AnnouncedStackTargetSpec {
    pub(crate) fn validate(&self) -> Result<(), &'static str> {
        if self.count != 1 {
            return Err("announced stack target predicates require count == 1");
        }
        match (self.domain, self.kind) {
            (StackTargetDomain::AbilityOnly, _) => {
                Err("announced stack target predicates cannot target abilities exclusively")
            }
            (
                StackTargetDomain::SpellOrAbility,
                AnnouncedStackTargetKind::SpellTargetsOnlyOnePermanentOrPlayer,
            ) => Err("spell_targets_only_one_permanent_or_player requires spell-only domain"),
            _ => Ok(()),
        }
    }
}

/// Typed spec for `mana_value_at_most_target_controller_graveyard` (*Drown in the Loch*).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ManaValueAtMostControllerGraveyardSpec {
    pub(crate) zone: Zone,
    pub(crate) is_spell: bool,
    pub(crate) types_any: Vec<CardType>,
    pub(crate) count: u32,
    pub(crate) exclude_self: bool,
}

impl ManaValueAtMostControllerGraveyardSpec {
    pub(crate) fn validate(&self) -> Result<(), &'static str> {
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
            _ => Err(
                "mana_value_at_most_target_controller_graveyard only admits stack spell or battlefield permanent",
            ),
        }
    }
}

/// Closed union of stack spell/ability predicates (including *Consign to Memory*).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum StackPredicateKind {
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
    pub(crate) fn from_wire(raw: &str) -> Option<Self> {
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
            "spell_targets_controlled_permanent_v1" => {
                Some(Self::SpellTargetsControlledPermanentV1)
            }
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
            "stack_targets_controlled_permanent_v1" => {
                Some(Self::StackTargetsControlledPermanentV1)
            }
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

    pub(crate) fn required_domain(self) -> StackTargetDomain {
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

    pub(crate) fn ability_kind(self) -> Option<StackAbilityKind> {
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
pub(crate) struct StackPredicateSpec {
    pub(crate) domain: StackTargetDomain,
    pub(crate) kind: StackPredicateKind,
    pub(crate) ability_kind: Option<StackAbilityKind>,
    pub(crate) controller_relation: ControllerRelation,
    pub(crate) cardinality: TargetCardinalitySpec,
    pub(crate) exclude_self: bool,
}

impl StackPredicateSpec {
    pub(crate) fn validate(&self) -> Result<(), &'static str> {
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
pub(crate) enum PlayerOrPermanentPredicateKind {
    PlayerOrCreatureOrPlaneswalker,
    Damageable,
    DamageableOtherThanSource,
}

/// Typed spec for `player_or_creature_or_planeswalker` and `damageable`
/// (*Ward of Piety*, *Zhalfirin Crusader*, *Nicol Bolas, God-Pharaoh*,
/// *Wrathful Red Dragon*, *Wrathful Raptors*, *Pain for All*).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct PlayerOrPermanentTargetSpec {
    pub(crate) predicate: PlayerOrPermanentPredicateKind,
    pub(crate) controller_relation: ControllerRelation,
    pub(crate) subtypes_none: Vec<String>,
    pub(crate) count: u32,
    pub(crate) exclude_self: bool,
    pub(crate) group_id: Option<String>,
}

impl PlayerOrPermanentTargetSpec {
    pub(crate) fn validate(&self) -> Result<(), &'static str> {
        if self.count != 1 {
            return Err("player-or-permanent target predicates require count == 1");
        }
        if self.controller_relation == ControllerRelation::ContextController {
            return Err(
                "player-or-permanent target predicate does not admit controller_relation `you`",
            );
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

/// Dynamic source-power comparison predicates (`mana_value_at_most_source_power`,
/// `mana_value_less_than_source_power`, `power_greater_than_source`,
/// `power_less_than_source`).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum SourcePowerComparisonKind {
    ManaValueAtMostSourcePower,
    ManaValueLessThanSourcePower,
    PowerGreaterThanSource,
    PowerLessThanSource,
}

impl SourcePowerComparisonKind {
    pub(crate) fn from_wire(raw: &str) -> Option<Self> {
        match raw {
            "mana_value_at_most_source_power" => Some(Self::ManaValueAtMostSourcePower),
            "mana_value_less_than_source_power" => Some(Self::ManaValueLessThanSourcePower),
            "power_greater_than_source" => Some(Self::PowerGreaterThanSource),
            "power_less_than_source" => Some(Self::PowerLessThanSource),
            _ => None,
        }
    }
}

/// Typed spec for source-power comparison target predicates.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct SourcePowerTargetSpec {
    pub(crate) kind: SourcePowerComparisonKind,
    pub(crate) zone: Zone,
    pub(crate) controller_relation: ControllerRelation,
    pub(crate) controller_seat: Option<ControllerSeatBinding>,
    pub(crate) owner_relation: ControllerRelation,
    pub(crate) types_any: Vec<CardType>,
    pub(crate) types_none: Vec<CardType>,
    pub(crate) subtypes_none: Vec<String>,
    pub(crate) another: bool,
    pub(crate) exclude_self: bool,
    pub(crate) cardinality: TargetCardinalitySpec,
}

impl SourcePowerTargetSpec {
    pub(crate) fn validate(&self) -> Result<(), &'static str> {
        self.cardinality.validate()?;
        if matches!(self.cardinality, TargetCardinalitySpec::UpTo(_)) {
            return Err("source-power comparison predicates do not admit up_to");
        }
        if self.controller_seat.is_some() && self.controller_relation != ControllerRelation::Any {
            return Err("source-power comparison cannot combine controller_seat with non-any controller_relation");
        }
        if self.subtypes_none.iter().any(|s| s.trim().is_empty()) {
            return Err("subtypes_none entries must be non-empty");
        }
        match self.kind {
            SourcePowerComparisonKind::ManaValueAtMostSourcePower
            | SourcePowerComparisonKind::ManaValueLessThanSourcePower => {
                if self.zone != Zone::Graveyard {
                    return Err("mana_value_*_source_power requires graveyard zone");
                }
                if self.controller_relation != ControllerRelation::Any {
                    return Err("mana_value_*_source_power does not admit controller_relation");
                }
                if self.controller_seat.is_some() {
                    return Err("mana_value_*_source_power does not admit controller_seat");
                }
            }
            SourcePowerComparisonKind::PowerGreaterThanSource
            | SourcePowerComparisonKind::PowerLessThanSource => {
                if self.zone != Zone::Battlefield {
                    return Err("power_*_than_source requires battlefield zone");
                }
                if self.owner_relation != ControllerRelation::Any {
                    return Err("power_*_than_source does not admit owner_relation");
                }
            }
        }
        Ok(())
    }
}

/// Union target predicates spanning battlefield permanents and suspended cards in exile.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum PermanentOrSuspendedKind {
    PermanentOrSuspendedCard,
    PermanentWithTimeCounterOrSuspendedCard,
    NonlandPermanentOrSuspendedCard,
    ControlledPermanentOrOwnedSuspendedCard,
}

impl PermanentOrSuspendedKind {
    pub(crate) fn from_wire(raw: &str) -> Option<Self> {
        match raw {
            "permanent_or_suspended_card" => Some(Self::PermanentOrSuspendedCard),
            "permanent_with_time_counter_or_suspended_card" => {
                Some(Self::PermanentWithTimeCounterOrSuspendedCard)
            }
            "nonland_permanent_or_suspended_card" => Some(Self::NonlandPermanentOrSuspendedCard),
            "controlled_permanent_or_owned_suspended_card" => {
                Some(Self::ControlledPermanentOrOwnedSuspendedCard)
            }
            _ => None,
        }
    }
}

/// Typed spec for `zones: ["battlefield", "exile"], categories: ["permanent", "card"]`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct PermanentOrSuspendedTargetSpec {
    pub(crate) kind: PermanentOrSuspendedKind,
    pub(crate) controller: ControllerRelation,
    pub(crate) owner: ControllerRelation,
    pub(crate) count: u32,
    pub(crate) group_id: Option<String>,
}

impl PermanentOrSuspendedTargetSpec {
    pub(crate) fn validate(&self) -> Result<(), &'static str> {
        if self.count != 1 {
            return Err("permanent-or-suspended target predicates require count == 1");
        }
        if let Some(id) = &self.group_id {
            if id.trim().is_empty() {
                return Err("target group id must be non-empty");
            }
        }
        Ok(())
    }
}

/// Typed spec for `spell_or_battlefield_creature` (*Unsubstantiate*, *Brutal Expulsion*, *Fatehold Charm*).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct SpellOrBattlefieldCreatureTargetSpec {
    pub(crate) count: u32,
    pub(crate) exclude_self: bool,
    pub(crate) group_id: Option<String>,
}

impl SpellOrBattlefieldCreatureTargetSpec {
    pub(crate) fn validate(&self) -> Result<(), &'static str> {
        if self.count != 1 {
            return Err("spell_or_battlefield_creature requires count == 1");
        }
        if let Some(id) = &self.group_id {
            if id.trim().is_empty() {
                return Err("target group id must be non-empty");
            }
        }
        Ok(())
    }
}

/// Typed spec for `spell_nonland_permanent_or_graveyard_card` (*Endless Detour*).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct SpellNonlandPermanentOrGraveyardCardSpec {
    pub(crate) count: u32,
    pub(crate) exclude_self: bool,
    pub(crate) group_id: Option<String>,
}

impl SpellNonlandPermanentOrGraveyardCardSpec {
    pub(crate) fn validate(&self) -> Result<(), &'static str> {
        if self.count != 1 {
            return Err("spell_nonland_permanent_or_graveyard_card requires count == 1");
        }
        if let Some(id) = &self.group_id {
            if id.trim().is_empty() {
                return Err("target group id must be non-empty");
            }
        }
        Ok(())
    }
}

/// Choice-bound source predicates (`source_chosen_creature_type`, `source_chosen_color`).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum SourceChosenPredicateKind {
    SourceChosenCreatureType,
    SourceChosenColor,
}

impl SourceChosenPredicateKind {
    pub(crate) fn from_wire(raw: &str) -> Option<Self> {
        match raw {
            "source_chosen_creature_type" => Some(Self::SourceChosenCreatureType),
            "source_chosen_color" => Some(Self::SourceChosenColor),
            _ => None,
        }
    }
}

/// Typed spec for `source_chosen_creature_type` and `source_chosen_color`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct SourceChosenTargetSpec {
    pub(crate) kind: SourceChosenPredicateKind,
    pub(crate) zone: Zone,
    pub(crate) controller_relation: ControllerRelation,
    pub(crate) owner_relation: ControllerRelation,
    pub(crate) types_any: Vec<CardType>,
    pub(crate) count: u32,
}

impl SourceChosenTargetSpec {
    pub(crate) fn validate(&self) -> Result<(), &'static str> {
        if self.count != 1 {
            return Err("source-chosen target predicates require count == 1");
        }
        match (self.kind, self.zone) {
            (SourceChosenPredicateKind::SourceChosenCreatureType, Zone::Graveyard) => {
                if self.controller_relation != ControllerRelation::Any {
                    return Err("graveyard source_chosen_creature_type does not admit controller_relation");
                }
                Ok(())
            }
            (SourceChosenPredicateKind::SourceChosenCreatureType, Zone::Battlefield) => {
                if self.owner_relation != ControllerRelation::Any {
                    return Err("battlefield source_chosen_creature_type does not admit owner_relation");
                }
                Ok(())
            }
            (SourceChosenPredicateKind::SourceChosenColor, Zone::Battlefield) => {
                if self.owner_relation != ControllerRelation::Any {
                    return Err("battlefield source_chosen_color does not admit owner_relation");
                }
                Ok(())
            }
            _ => Err("unsupported zone for source-chosen target predicate"),
        }
    }
}

/// Typed spec for `greatest_creature_power` (*Triumph of Gerrard*, *Topple*).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct GreatestCreaturePowerTargetSpec {
    pub(crate) controller_relation: ControllerRelation,
    pub(crate) types_any: Vec<CardType>,
    pub(crate) count: u32,
}

impl GreatestCreaturePowerTargetSpec {
    pub(crate) fn validate(&self) -> Result<(), &'static str> {
        if self.count != 1 {
            return Err("greatest_creature_power requires count == 1");
        }
        Ok(())
    }
}

/// Typed spec for `mana_value_at_most_controller_life_gained_this_turn`
/// (*Celestine, the Living Saint*, *Moseo, Vein's New Dean*).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ManaValueAtMostLifeGainedTargetSpec {
    pub(crate) owner_relation: ControllerRelation,
    pub(crate) types_any: Vec<CardType>,
    pub(crate) cardinality: TargetCardinalitySpec,
}

impl ManaValueAtMostLifeGainedTargetSpec {
    pub(crate) fn validate(&self) -> Result<(), &'static str> {
        self.cardinality.validate()?;
        if matches!(self.cardinality, TargetCardinalitySpec::UpTo(_)) {
            return Err(
                "mana_value_at_most_controller_life_gained_this_turn does not admit up_to",
            );
        }
        Ok(())
    }
}

/// Unified Wave 8F target-predicate spec parsed from corpus JSON.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum W8TargetPredicateSpec {
    AnnouncedStackTarget(AnnouncedStackTargetSpec),
    ManaValueAtMostControllerGraveyard(ManaValueAtMostControllerGraveyardSpec),
    StackPredicate(StackPredicateSpec),
    PlayerOrPermanent(PlayerOrPermanentTargetSpec),
    SourcePowerComparison(SourcePowerTargetSpec),
    PermanentOrSuspended(PermanentOrSuspendedTargetSpec),
    SpellOrBattlefieldCreature(SpellOrBattlefieldCreatureTargetSpec),
    SpellNonlandPermanentOrGraveyardCard(SpellNonlandPermanentOrGraveyardCardSpec),
    SourceChosen(SourceChosenTargetSpec),
    GreatestCreaturePower(GreatestCreaturePowerTargetSpec),
    ManaValueAtMostLifeGained(ManaValueAtMostLifeGainedTargetSpec),
}

impl W8TargetPredicateSpec {
    pub(crate) fn validate(&self) -> Result<(), &'static str> {
        match self {
            Self::AnnouncedStackTarget(spec) => spec.validate(),
            Self::ManaValueAtMostControllerGraveyard(spec) => spec.validate(),
            Self::StackPredicate(spec) => spec.validate(),
            Self::PlayerOrPermanent(spec) => spec.validate(),
            Self::SourcePowerComparison(spec) => spec.validate(),
            Self::PermanentOrSuspended(spec) => spec.validate(),
            Self::SpellOrBattlefieldCreature(spec) => spec.validate(),
            Self::SpellNonlandPermanentOrGraveyardCard(spec) => spec.validate(),
            Self::SourceChosen(spec) => spec.validate(),
            Self::GreatestCreaturePower(spec) => spec.validate(),
            Self::ManaValueAtMostLifeGained(spec) => spec.validate(),
        }
    }

    /// Explicit fail-closed diagnostic naming the exact missing runtime target variant.
    pub(crate) fn missing_runtime_diagnostic(&self) -> String {
        match self {
            Self::AnnouncedStackTarget(spec) => format!(
                "w8_target_predicates: missing runtime TargetRequirement variant for announced stack target {:?} (domain={:?}, count={}, exclude_self={})",
                spec.kind, spec.domain, spec.count, spec.exclude_self
            ),
            Self::ManaValueAtMostControllerGraveyard(spec) => format!(
                "w8_target_predicates: mana_value_at_most_target_controller_graveyard requires retained copied announced X for stack spells (zone={:?}, is_spell={}, types_any={:?}, exclude_self={})",
                spec.zone, spec.is_spell, spec.types_any, spec.exclude_self
            ),
            Self::StackPredicate(spec) => format!(
                "w8_target_predicates: missing runtime TargetRequirement variant for stack predicate {:?} (domain={:?}, ability_kind={:?}, controller={:?}, exclude_self={})",
                spec.kind,
                spec.domain,
                spec.ability_kind,
                spec.controller_relation,
                spec.exclude_self
            ),
            Self::PlayerOrPermanent(spec) => format!(
                "w8_target_predicates: missing runtime TargetRequirement variant for player-or-permanent predicate {:?} (controller={:?}, subtypes_none={:?}, exclude_self={})",
                spec.predicate, spec.controller_relation, spec.subtypes_none, spec.exclude_self
            ),
            Self::SourcePowerComparison(spec) => format!(
                "w8_target_predicates: missing AST variant for source-stat compare {:?} (zone={:?}, controller={:?}, controller_seat={:?}, owner={:?}, cardinality={:?}); gap: PowerBound lacks GreaterThanSource/LessThanSource, PredicateMatchContext lacks defending_player (ManaValueFilter::AtMostSourcePower/LessThanSourcePower implemented for Exact(1) graveyard targets)",
                spec.kind, spec.zone, spec.controller_relation, spec.controller_seat, spec.owner_relation, spec.cardinality
            ),
            Self::PermanentOrSuspended(spec) => format!(
                "w8_target_predicates: missing AST variant for multi-zone suspended predicate {:?} (controller={:?}, owner={:?}, count={}); gap: action_targets::TargetRequirement::ObjectAlternatives enforces exact [Zone::Battlefield] per branch, and object_predicate::ObjectPredicate/ObjectStatePredicate lacks suspended: Option<bool> (CR 702.62)",
                spec.kind, spec.controller, spec.owner, spec.count
            ),
            Self::SpellOrBattlefieldCreature(spec) => format!(
                "w8_target_predicates: missing runtime TargetRequirement variant for spell_or_battlefield_creature (count={}, exclude_self={})",
                spec.count, spec.exclude_self
            ),
            Self::SpellNonlandPermanentOrGraveyardCard(spec) => format!(
                "w8_target_predicates: missing runtime TargetRequirement variant for spell_nonland_permanent_or_graveyard_card (count={}, exclude_self={})",
                spec.count, spec.exclude_self
            ),
            Self::SourceChosen(spec) => format!(
                "w8_target_predicates: missing AST variant for source-chosen characteristic predicate {:?} (zone={:?}, controller={:?}, owner={:?}); gap: object_predicate::ObjectPredicate lacks matches_source_chosen_creature_type/matches_source_chosen_color, and PredicateSubject/PredicateMatchContext lack source chosen-type/chosen-color state",
                spec.kind, spec.zone, spec.controller_relation, spec.owner_relation
            ),
            Self::GreatestCreaturePower(spec) => format!(
                "w8_target_predicates: missing runtime TargetRequirement variant for greatest_creature_power (controller={:?}, types_any={:?}, count={})",
                spec.controller_relation, spec.types_any, spec.count
            ),
            Self::ManaValueAtMostLifeGained(spec) => format!(
                "w8_target_predicates: missing runtime TargetRequirement variant for mana_value_at_most_controller_life_gained_this_turn (owner={:?}, types_any={:?}, cardinality={:?})",
                spec.owner_relation, spec.types_any, spec.cardinality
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
pub(crate) fn try_parse_target_predicate_spec(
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
                TargetCardinalitySpec::UpTo(_) | TargetCardinalitySpec::Range { .. } => {
                    return Err(err(format!("{pred} does not admit up_to or range")));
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
            TargetCardinalitySpec::UpTo(_) | TargetCardinalitySpec::Range { .. } => {
                return Err(err(format!("{label} does not admit up_to or range")));
            }
        };
        let exclude_self = parse_optional_bool(map, "source_exclusion", label)?;
        let types_any = match map.get("types_any") {
            None => Vec::new(),
            Some(v) => {
                let raw_list = exact_str_list(
                    v,
                    "mana_value_at_most_target_controller_graveyard.types_any",
                )?;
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
            "damageable_other_than_source" => {
                Some(PlayerOrPermanentPredicateKind::DamageableOtherThanSource)
            }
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
                TargetCardinalitySpec::UpTo(_) | TargetCardinalitySpec::Range { .. } => {
                    return Err(err(format!("{pred} does not admit up_to or range")));
                }
            };
            let controller_relation = parse_controller_relation_strict(map, pred)?;
            let exclude_self = parse_optional_bool(map, "source_exclusion", pred)?
                || predicate == PlayerOrPermanentPredicateKind::DamageableOtherThanSource;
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

    // 3b) Source-power comparison predicates (graveyard card or battlefield permanent)
    if let Some(pred) = predicate_raw {
        if let Some(kind) = SourcePowerComparisonKind::from_wire(pred) {
            check_allowed_keys(map, SOURCE_POWER_ALLOWED_KEYS, pred)?;
            let zone = match kind {
                SourcePowerComparisonKind::ManaValueAtMostSourcePower
                | SourcePowerComparisonKind::ManaValueLessThanSourcePower => {
                    if !has_domain(&zones, &categories, &["graveyard"], &["card"]) {
                        return Err(err(format!(
                            "target predicate `{pred}` requires zones=[graveyard] and categories=[card]"
                        )));
                    }
                    Zone::Graveyard
                }
                SourcePowerComparisonKind::PowerGreaterThanSource
                | SourcePowerComparisonKind::PowerLessThanSource => {
                    if !has_domain(&zones, &categories, &["battlefield"], &["permanent"]) {
                        return Err(err(format!(
                            "target predicate `{pred}` requires zones=[battlefield] and categories=[permanent]"
                        )));
                    }
                    Zone::Battlefield
                }
            };
            let cardinality = parse_exact_count_or_range(map, pred)?;
            let controller_relation = parse_controller_relation_strict(map, pred)?;
            let controller_seat = parse_optional_controller_seat(map, pred)?;
            let owner_relation =
                parse_controller_relation_key_strict(map, "owner_relation", pred)?;
            let types_any = parse_optional_card_type_vec(map, "types_any", pred)?;
            let types_none = parse_optional_card_type_vec(map, "types_none", pred)?;
            let subtypes_none = parse_optional_string_vec(map, "subtypes_none", pred)?;
            let another = parse_optional_bool(map, "another", pred)?;
            let exclude_self = parse_optional_bool(map, "source_exclusion", pred)?;
            let spec = SourcePowerTargetSpec {
                kind,
                zone,
                controller_relation,
                controller_seat,
                owner_relation,
                types_any,
                types_none,
                subtypes_none,
                another,
                exclude_self,
                cardinality,
            };
            spec.validate().map_err(err)?;
            return Ok(Some(W8TargetPredicateSpec::SourcePowerComparison(spec)));
        }
    }

    // 3c) Permanent-or-suspended-card union predicates (battlefield + exile)
    if let Some(pred) = predicate_raw {
        if let Some(kind) = PermanentOrSuspendedKind::from_wire(pred) {
            if !has_domain(
                &zones,
                &categories,
                &["battlefield", "exile"],
                &["permanent", "card"],
            ) {
                return Err(err(format!(
                    "target predicate `{pred}` requires zones=[battlefield,exile] and categories=[permanent,card]"
                )));
            }
            let allowed: &[&str] = if map.contains_key("effects") || map.contains_key("mechanics") {
                PERMANENT_OR_SUSPENDED_MODAL_ALLOWED_KEYS
            } else {
                PERMANENT_OR_SUSPENDED_ALLOWED_KEYS
            };
            check_allowed_keys(map, allowed, pred)?;
            let count = match parse_exact_count_or_up_to(map, pred, false)? {
                TargetCardinalitySpec::Exact(n) => n,
                _ => return Err(err(format!("{pred} requires exact count"))),
            };
            let controller = parse_controller_relation_key_strict(map, "controller", pred)?;
            let owner = parse_controller_relation_key_strict(map, "owner", pred)?;
            let group_id = parse_optional_group_id(map, pred)?;
            let spec = PermanentOrSuspendedTargetSpec {
                kind,
                controller,
                owner,
                count,
                group_id,
            };
            spec.validate().map_err(err)?;
            return Ok(Some(W8TargetPredicateSpec::PermanentOrSuspended(spec)));
        }
    }

    // 3d) spell_or_battlefield_creature (stack spell + battlefield creature)
    if predicate_raw == Some("spell_or_battlefield_creature") {
        let label = "spell_or_battlefield_creature";
        if !has_domain(
            &zones,
            &categories,
            &["stack", "battlefield"],
            &["spell", "permanent"],
        ) {
            return Err(err(format!(
                "{label} requires zones=[stack,battlefield] and categories=[spell,permanent]"
            )));
        }
        check_allowed_keys(map, SPELL_OR_CREATURE_ALLOWED_KEYS, label)?;
        let count = match parse_exact_count_or_up_to(map, label, false)? {
            TargetCardinalitySpec::Exact(n) => n,
            _ => return Err(err(format!("{label} requires exact count"))),
        };
        let exclude_self = parse_optional_bool(map, "source_exclusion", label)?;
        let group_id = parse_optional_group_id(map, label)?;
        let spec = SpellOrBattlefieldCreatureTargetSpec {
            count,
            exclude_self,
            group_id,
        };
        spec.validate().map_err(err)?;
        return Ok(Some(W8TargetPredicateSpec::SpellOrBattlefieldCreature(
            spec,
        )));
    }

    // 3d2) spell_nonland_permanent_or_graveyard_card (stack spell + battlefield nonland permanent + graveyard card)
    if predicate_raw == Some("spell_nonland_permanent_or_graveyard_card") {
        let label = "spell_nonland_permanent_or_graveyard_card";
        if !has_domain(
            &zones,
            &categories,
            &["stack", "battlefield", "graveyard"],
            &["spell", "permanent", "card"],
        ) {
            return Err(err(format!(
                "{label} requires zones=[stack,battlefield,graveyard] and categories=[spell,permanent,card]"
            )));
        }
        check_allowed_keys(map, SPELL_NONLAND_PERMANENT_OR_GRAVEYARD_ALLOWED_KEYS, label)?;
        let count = match parse_exact_count_or_up_to(map, label, false)? {
            TargetCardinalitySpec::Exact(n) => n,
            _ => return Err(err(format!("{label} requires exact count"))),
        };
        let exclude_self = parse_optional_bool(map, "source_exclusion", label)?;
        let group_id = parse_optional_group_id(map, label)?;
        let spec = SpellNonlandPermanentOrGraveyardCardSpec {
            count,
            exclude_self,
            group_id,
        };
        spec.validate().map_err(err)?;
        return Ok(Some(
            W8TargetPredicateSpec::SpellNonlandPermanentOrGraveyardCard(spec),
        ));
    }

    // 3e) source_chosen_creature_type / source_chosen_color
    if let Some(pred) = predicate_raw {
        if let Some(kind) = SourceChosenPredicateKind::from_wire(pred) {
            let zone = if has_domain(&zones, &categories, &["graveyard"], &["card"]) {
                Zone::Graveyard
            } else if has_domain(&zones, &categories, &["battlefield"], &["permanent"]) {
                Zone::Battlefield
            } else {
                return Err(err(format!(
                    "target predicate `{pred}` requires graveyard card or battlefield permanent domain"
                )));
            };
            check_allowed_keys(map, SOURCE_CHOSEN_ALLOWED_KEYS, pred)?;
            let count = match parse_exact_count_or_up_to(map, pred, false)? {
                TargetCardinalitySpec::Exact(n) => n,
                _ => return Err(err(format!("{pred} requires exact count"))),
            };
            let controller_relation = parse_controller_relation_strict(map, pred)?;
            let owner_relation =
                parse_controller_relation_key_strict(map, "owner_relation", pred)?;
            let types_any = parse_optional_card_type_vec(map, "types_any", pred)?;
            let spec = SourceChosenTargetSpec {
                kind,
                zone,
                controller_relation,
                owner_relation,
                types_any,
                count,
            };
            spec.validate().map_err(err)?;
            return Ok(Some(W8TargetPredicateSpec::SourceChosen(spec)));
        }
    }

    // 3f) greatest_creature_power
    if predicate_raw == Some("greatest_creature_power") {
        let label = "greatest_creature_power";
        if !has_domain(&zones, &categories, &["battlefield"], &["permanent"]) {
            return Err(err(format!(
                "{label} requires zones=[battlefield] and categories=[permanent]"
            )));
        }
        check_allowed_keys(map, GREATEST_POWER_ALLOWED_KEYS, label)?;
        let count = match parse_exact_count_or_up_to(map, label, false)? {
            TargetCardinalitySpec::Exact(n) => n,
            _ => return Err(err(format!("{label} requires exact count"))),
        };
        let controller_relation = parse_controller_relation_strict(map, label)?;
        let types_any = parse_optional_card_type_vec(map, "types_any", label)?;
        let spec = GreatestCreaturePowerTargetSpec {
            controller_relation,
            types_any,
            count,
        };
        spec.validate().map_err(err)?;
        return Ok(Some(W8TargetPredicateSpec::GreatestCreaturePower(spec)));
    }

    // 3g) mana_value_at_most_controller_life_gained_this_turn
    if predicate_raw == Some("mana_value_at_most_controller_life_gained_this_turn") {
        let label = "mana_value_at_most_controller_life_gained_this_turn";
        if !has_domain(&zones, &categories, &["graveyard"], &["card"]) {
            return Err(err(format!(
                "{label} requires zones=[graveyard] and categories=[card]"
            )));
        }
        check_allowed_keys(map, LIFE_GAINED_MV_ALLOWED_KEYS, label)?;
        let cardinality = parse_exact_count_or_range(map, label)?;
        let owner_relation = parse_controller_relation_key_strict(map, "owner_relation", label)?;
        let types_any = parse_optional_card_type_vec(map, "types_any", label)?;
        let spec = ManaValueAtMostLifeGainedTargetSpec {
            owner_relation,
            types_any,
            cardinality,
        };
        spec.validate().map_err(err)?;
        return Ok(Some(W8TargetPredicateSpec::ManaValueAtMostLifeGained(
            spec,
        )));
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

/// Lower any `W8TargetPredicateSpec` that is already strictly representable in
/// `np-rules-native`'s `TargetRequirement` / `ObjectPredicate` model.
///
/// - Returns `Ok(Some(req))` for pure `StackAbility` predicates with `Exact(1)`
///   cardinality (including `DifferentLegendaryNoncommanderAbilitySource`,
///   verified against `game/actions/targets.rs:4145-4175`).
/// - Returns `Ok(None)` for predicates that require new runtime variants or
///   non-unit `TargetCount` wrappers (e.g., `up_to`).
/// - Returns `Err(_)` if the spec fails validation.
fn stack_item_requirement(
    domain: StackTargetDomain,
    exclude_self: bool,
    filter: StackItemFilter,
) -> LoweringResult<TargetRequirement> {
    let predicate = Some(ObjectPredicate {
        zones: vec![Zone::Stack],
        target_predicate: Some(TargetPredicateFilter::StackItem(filter)),
        ..ObjectPredicate::default()
    });
    let requirement = match domain {
        StackTargetDomain::SpellOnly => TargetRequirement::StackSpell { exclude_self, predicate },
        StackTargetDomain::SpellOrAbility => TargetRequirement::StackSpellOrAbility { exclude_self, predicate },
        StackTargetDomain::AbilityOnly => return Err(err("stack item filter cannot target only abilities")),
    };
    requirement.validate().map_err(err)?;
    Ok(requirement)
}

pub(crate) fn try_lower_target_predicate_native(
    spec: &W8TargetPredicateSpec,
) -> LoweringResult<Option<TargetRequirement>> {
    spec.validate().map_err(err)?;

    match spec {
        W8TargetPredicateSpec::AnnouncedStackTarget(AnnouncedStackTargetSpec {
            domain: StackTargetDomain::SpellOnly,
            kind: AnnouncedStackTargetKind::SingleAnnouncedStackTarget,
            count: 1,
            exclude_self: false,
        }) => return Ok(Some(TargetRequirement::SingleTargetSpell)),
        W8TargetPredicateSpec::AnnouncedStackTarget(announced) => {
            let filter = match announced.kind {
                AnnouncedStackTargetKind::SingleAnnouncedStackTarget => StackItemFilter::SingleTarget,
                AnnouncedStackTargetKind::AnnouncedStackTarget => StackItemFilter::HasTarget,
                AnnouncedStackTargetKind::SpellTargetsOnlyOnePermanentOrPlayer =>
                    StackItemFilter::SinglePermanentOrPlayer,
            };
            return stack_item_requirement(announced.domain, announced.exclude_self, filter).map(Some);
        }
        W8TargetPredicateSpec::SpellOrBattlefieldCreature(multi) => {
            let predicate = ObjectPredicate {
                zones: vec![Zone::Stack, Zone::Battlefield],
                exclude_source: multi.exclude_self,
                any_of: vec![
                    ObjectPredicate {
                        zones: vec![Zone::Stack],
                        ..ObjectPredicate::default()
                    },
                    ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_any: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    },
                ],
                ..ObjectPredicate::default()
            };
            predicate
                .validate()
                .map_err(|_| err("invalid spell_or_battlefield_creature predicate"))?;
            let req = TargetRequirement::Object { predicate };
            req.validate().map_err(err)?;
            return Ok(Some(req));
        }
        W8TargetPredicateSpec::SpellNonlandPermanentOrGraveyardCard(multi) => {
            let predicate = ObjectPredicate {
                zones: vec![Zone::Stack, Zone::Battlefield, Zone::Graveyard],
                exclude_source: multi.exclude_self,
                any_of: vec![
                    ObjectPredicate {
                        zones: vec![Zone::Stack],
                        ..ObjectPredicate::default()
                    },
                    ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_none: vec![CardType::Land],
                        ..ObjectPredicate::default()
                    },
                    ObjectPredicate {
                        zones: vec![Zone::Graveyard],
                        ..ObjectPredicate::default()
                    },
                ],
                ..ObjectPredicate::default()
            };
            predicate
                .validate()
                .map_err(|_| err("invalid spell_nonland_permanent_or_graveyard_card predicate"))?;
            let req = TargetRequirement::Object { predicate };
            req.validate().map_err(err)?;
            return Ok(Some(req));
        }
        W8TargetPredicateSpec::ManaValueAtMostControllerGraveyard(bound) => {
            if bound.is_spell {
                // A copied X spell has no cast payment receipt. Wait for the
                // copy owner to supply its exact, independently sealed X.
                return Ok(None);
            }
            let requirement = TargetRequirement::Object { predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: bound.types_any.clone(),
                exclude_source: bound.exclude_self,
                target_predicate: Some(TargetPredicateFilter::ManaValueAtMostControllerGraveyard),
                ..ObjectPredicate::default()
            }};
            requirement.validate().map_err(err)?;
            return Ok(Some(requirement));
        }
        W8TargetPredicateSpec::PermanentOrSuspended(spec)
            if spec.controller == ControllerRelation::Any && spec.owner == ControllerRelation::Any =>
        {
            use _np_rules_native::game::artifacts::action_targets::SuspendedBattlefieldBranch as Branch;
            let battlefield = match spec.kind {
                PermanentOrSuspendedKind::PermanentOrSuspendedCard => Branch::AnyPermanent,
                PermanentOrSuspendedKind::PermanentWithTimeCounterOrSuspendedCard => Branch::PermanentWithTimeCounter,
                PermanentOrSuspendedKind::NonlandPermanentOrSuspendedCard => Branch::NonlandPermanent,
                PermanentOrSuspendedKind::ControlledPermanentOrOwnedSuspendedCard => Branch::ControlledPermanentOrOwnedSuspended,
            };
            return Ok(Some(TargetRequirement::PermanentOrSuspended { battlefield }));
        }
        W8TargetPredicateSpec::PlayerOrPermanent(spec) if spec.group_id.is_none() => {
            let mut types_any = vec![CardType::Creature, CardType::Planeswalker];
            if spec.predicate != PlayerOrPermanentPredicateKind::PlayerOrCreatureOrPlaneswalker {
                types_any.push(CardType::Battle);
            }
            let requirement = TargetRequirement::DamageableOrPlayer {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_any,
                    controller: spec.controller_relation, exclude_source: spec.exclude_self,
                    subtypes_none: spec.subtypes_none.clone(), ..Default::default()
                },
            };
            requirement.validate().map_err(err)?;
            return Ok(Some(requirement));
        }
        W8TargetPredicateSpec::GreatestCreaturePower(spec)
            if spec.types_any == [CardType::Creature]
                && matches!(spec.controller_relation, ControllerRelation::Any | ControllerRelation::ContextController) =>
        {
            let requirement = TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_any: spec.types_any.clone(),
                    controller: spec.controller_relation,
                    target_predicate: Some(TargetPredicateFilter::GreatestCreaturePower),
                    ..ObjectPredicate::default()
                },
            };
            requirement.validate().map_err(err)?;
            return Ok(Some(requirement));
        }
        W8TargetPredicateSpec::ManaValueAtMostLifeGained(spec)
            if spec.types_any == [CardType::Creature]
                && spec.owner_relation == ControllerRelation::ContextController
                && matches!(spec.cardinality, TargetCardinalitySpec::Exact(1)
                    | TargetCardinalitySpec::Range { min: 0, max: 1 }) =>
        {
            let requirement = TargetRequirement::OwnGraveyard {
                maximum_mana_value: None,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard], types_any: spec.types_any.clone(),
                    target_predicate: Some(TargetPredicateFilter::ManaValueAtMostControllerLifeGained),
                    ..ObjectPredicate::default()
                },
            };
            requirement.validate().map_err(err)?;
            return Ok(Some(requirement));
        }
        W8TargetPredicateSpec::SourcePowerComparison(src_spec) => {
            if !matches!(src_spec.cardinality, TargetCardinalitySpec::Exact(1)
                | TargetCardinalitySpec::Range { min: 0, max: 1 })
                || src_spec.controller_seat.is_some()
            {
                return Ok(None);
            }
            let mana_value = match src_spec.kind {
                SourcePowerComparisonKind::ManaValueAtMostSourcePower => {
                    ManaValueFilter::AtMostSourcePower
                }
                SourcePowerComparisonKind::ManaValueLessThanSourcePower => {
                    ManaValueFilter::LessThanSourcePower
                }
                SourcePowerComparisonKind::PowerGreaterThanSource
                | SourcePowerComparisonKind::PowerLessThanSource => {
                    let power = if src_spec.kind == SourcePowerComparisonKind::PowerGreaterThanSource {
                        PowerBound::GreaterThanSource
                    } else {
                        PowerBound::LessThanSource
                    };
                    let requirement = TargetRequirement::Object { predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_any: src_spec.types_any.clone(),
                        types_none: src_spec.types_none.clone(),
                        subtypes_none: src_spec.subtypes_none.clone(),
                        controller: src_spec.controller_relation,
                        exclude_source: src_spec.exclude_self || src_spec.another,
                        power: Some(power),
                        ..ObjectPredicate::default()
                    }};
                    requirement.validate().map_err(err)?;
                    return Ok(Some(requirement));
                }
            };
            let predicate = ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_any: src_spec.types_any.clone(),
                types_none: src_spec.types_none.clone(),
                subtypes_none: src_spec.subtypes_none.clone(),
                mana_value: Some(mana_value),
                exclude_source: src_spec.exclude_self || src_spec.another,
                ..ObjectPredicate::default()
            };
            predicate
                .validate()
                .map_err(|_| err("invalid mana_value_*_source_power predicate"))?;
            let req = match src_spec.owner_relation {
                ControllerRelation::ContextController => TargetRequirement::OwnGraveyard {
                    predicate,
                    maximum_mana_value: None,
                },
                ControllerRelation::Any => TargetRequirement::AnyGraveyard {
                    predicate,
                    maximum_mana_value: None,
                },
                ControllerRelation::Opponent => {
                    return Ok(None);
                }
            };
            req.validate().map_err(err)?;
            return Ok(Some(req));
        }
        W8TargetPredicateSpec::StackPredicate(_) => {}
        _ => return Ok(None),
    }

    let W8TargetPredicateSpec::StackPredicate(stack_spec) = spec else {
        return Ok(None);
    };
    if stack_spec.cardinality != TargetCardinalitySpec::Exact(1) {
        return Ok(None);
    }
    if stack_spec.domain != StackTargetDomain::AbilityOnly {
        use StackPredicateKind::*;
        let filter = match stack_spec.kind {
            TriggeredAbilityOrColorlessSpell => StackItemFilter::ColorlessOrTriggered,
            AbilityOrLegendarySpell => StackItemFilter::LegendaryOrAbility,
            InstantSorceryOrTriggeredAbility => StackItemFilter::InstantOrSorceryOrTriggered,
            InstantSorceryOrActivatedTriggeredAbility => StackItemFilter::InstantOrSorceryOrAbility,
            SpellFromGraveyard => StackItemFilter::CastFromGraveyard,
            SpellWithPrintedManaCostX => StackItemFilter::PrintedManaCostHasX,
            CreatureSpellPowerOrToughnessLe2 => StackItemFilter::CreaturePowerOrToughnessAtMostTwo,
            SpellTargetsControlledPermanentV1 | StackTargetsControlledPermanentV1 =>
                StackItemFilter::TargetsControlledPermanent,
            SpellTargetsControlledCreatureV1 => StackItemFilter::TargetsControlledCreature,
            SpellTargetsCreatureV1 | StackTargetsCreatureV1 => StackItemFilter::TargetsCreature,
            InstantOrAuraTargetsControlledPermanentV1 =>
                StackItemFilter::InstantOrAuraTargetsControlledPermanent,
            SpellTargetsEnchantmentV1 => StackItemFilter::TargetsEnchantment,
            StackTargetsControllerOrControlledCreatureV1 => StackItemFilter::TargetsActorOrControlledCreature,
            SpellTargetsControllerOrControlledPermanentV1 => StackItemFilter::TargetsActorOrControlledPermanent,
            SpellTargetsControllerV1 => StackItemFilter::TargetsActor,
            SpellTargetsControlledArtifactOrCreatureV1 => StackItemFilter::TargetsControlledArtifactOrCreature,
            SpellTargetsCurrentAbilitySourceV1 => StackItemFilter::TargetsSource,
            SpellTargetsPlayerV1 => StackItemFilter::TargetsPlayer,
            _ => return Ok(None),
        };
        return stack_item_requirement(stack_spec.domain, stack_spec.exclude_self, filter).map(Some);
    }

    let kind = stack_spec
        .ability_kind
        .ok_or_else(|| err("stack ability predicate missing ability_kind"))?;

    let mut types_any: Vec<CardType> = Vec::new();
    let mut colorless: Option<bool> = None;
    let mut legendary: Option<bool> = None;
    let mut commander: Option<bool> = None;

    match stack_spec.kind {
        StackPredicateKind::UnqualifiedAbility
        | StackPredicateKind::ActivatedAbility
        | StackPredicateKind::TriggeredAbility
        | StackPredicateKind::ActivatedOrTriggeredAbility => {}
        StackPredicateKind::ActivatedArtifactSource
        | StackPredicateKind::ArtifactAbilitySource => {
            types_any.push(CardType::Artifact);
        }
        StackPredicateKind::ColorlessAbilitySource => {
            colorless = Some(true);
        }
        StackPredicateKind::ArtifactOrEnchantmentAbilitySource => {
            types_any.extend([CardType::Artifact, CardType::Enchantment]);
        }
        StackPredicateKind::EnchantmentAbilitySource => {
            types_any.push(CardType::Enchantment);
        }
        StackPredicateKind::ActivatedArtifactCreatureEnchantmentLandSource => {
            types_any.extend([
                CardType::Land,
                CardType::Creature,
                CardType::Artifact,
                CardType::Enchantment,
            ]);
        }
        StackPredicateKind::DifferentLegendaryNoncommanderAbilitySource => {
            legendary = Some(true);
            commander = Some(false);
        }
        _ => return Ok(None),
    }

    let has_source_predicate = stack_spec.controller_relation != ControllerRelation::Any
        || stack_spec.exclude_self
        || !types_any.is_empty()
        || colorless.is_some()
        || legendary.is_some()
        || commander.is_some();

    let source_predicate = if has_source_predicate {
        let pred = ObjectPredicate {
            zones: vec![Zone::Stack],
            controller: stack_spec.controller_relation,
            types_any,
            colorless,
            legendary,
            commander,
            exclude_source: stack_spec.exclude_self,
            ..ObjectPredicate::default()
        };
        pred.validate()
            .map_err(|_| err("invalid stack ability source predicate"))?;
        Some(pred)
    } else {
        None
    };

    Ok(Some(TargetRequirement::StackAbility {
        kind,
        source_predicate,
    }))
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

    #[test]
    fn lowers_the_peregrine_dynamo_to_stack_ability_source_predicate() {
        let dynamo = as_map(json!({
            "categories": ["ability"],
            "controller_relation": "you",
            "count": 1,
            "predicate": "different_legendary_noncommander_ability_source",
            "source_exclusion": true,
            "zones": ["stack"]
        }));
        let spec = try_parse_target_predicate_spec(&dynamo)
            .expect("valid")
            .expect("matched");
        let req = try_lower_target_predicate_native(&spec)
            .expect("lowering succeeds")
            .expect("representable natively");
        assert_eq!(
            req,
            TargetRequirement::StackAbility {
                kind: StackAbilityKind::Any,
                source_predicate: Some(ObjectPredicate {
                    zones: vec![Zone::Stack],
                    controller: ControllerRelation::ContextController,
                    legendary: Some(true),
                    commander: Some(false),
                    exclude_source: true,
                    ..ObjectPredicate::default()
                }),
            }
        );
    }

    #[test]
    fn parses_black_panther_damageable_other_than_source() {
        let panther = as_map(json!({
            "categories": ["player", "permanent"],
            "count": 1,
            "predicate": "damageable_other_than_source",
            "zones": ["player", "battlefield"]
        }));
        let spec = try_parse_target_predicate_spec(&panther)
            .expect("valid")
            .expect("matched");
        assert_eq!(
            spec,
            W8TargetPredicateSpec::PlayerOrPermanent(PlayerOrPermanentTargetSpec {
                predicate: PlayerOrPermanentPredicateKind::DamageableOtherThanSource,
                controller_relation: ControllerRelation::Any,
                subtypes_none: Vec::new(),
                count: 1,
                exclude_self: true,
                group_id: None,
            })
        );
        assert!(matches!(try_lower_target_predicate_native(&spec).unwrap(),
            Some(TargetRequirement::DamageableOrPlayer { predicate })
                if predicate.exclude_source
                    && predicate.types_any == [CardType::Creature, CardType::Planeswalker, CardType::Battle]));
    }

    #[test]
    fn single_announced_spell_must_not_fall_back_to_unrestricted_stack_spell() {
        let mut input = as_map(json!({
            "zones": ["stack"], "categories": ["spell"],
            "predicate": "single_announced_stack_target", "count": 1
        }));
        let spec = try_parse_target_predicate_spec(&input).unwrap().unwrap();
        assert!(matches!(&spec,
            W8TargetPredicateSpec::AnnouncedStackTarget(AnnouncedStackTargetSpec {
                domain: StackTargetDomain::SpellOnly,
                kind: AnnouncedStackTargetKind::SingleAnnouncedStackTarget,
                count: 1, exclude_self: false,
            })
        ));
        assert_eq!(try_lower_target_predicate_native(&spec).unwrap(),
            Some(TargetRequirement::SingleTargetSpell));
        input.insert("count".into(), json!(2));
        assert!(try_parse_target_predicate_spec(&input).is_err());
        input.insert("count".into(), json!(1));
        input.insert("categories".into(), json!(["ability"]));
        assert!(try_parse_target_predicate_spec(&input).is_err());
    }

    #[test]
    fn returns_none_for_missing_runtime_target_variants() {
        let drown_mode_1 = as_map(json!({
            "categories": ["spell"],
            "count": 1,
            "effects": [{"op": "counter_stack_target", "stack": "$target.0"}],
            "mechanics": ["counter", "cr-115-targets", "target-controller-graveyard-mana-value"],
            "predicate": "mana_value_at_most_target_controller_graveyard",
            "source_exclusion": true,
            "zones": ["stack"]
        }));
        let spec = try_parse_target_predicate_spec(&drown_mode_1)
            .expect("valid")
            .expect("matched");
        assert!(try_lower_target_predicate_native(&spec).unwrap().is_none());
        let mut wrong_domain = drown_mode_1;
        wrong_domain.insert("categories".into(), json!(["spell", "ability"]));
        assert!(try_parse_target_predicate_spec(&wrong_domain).is_err());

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
        assert!(matches!(try_lower_target_predicate_native(&spec).unwrap(),
            Some(TargetRequirement::StackSpellOrAbility { exclude_self: true, predicate: Some(p) })
                if p.target_predicate == Some(TargetPredicateFilter::StackItem(
                    StackItemFilter::ColorlessOrTriggered))));

        let tidebinder_up_to = as_map(json!({
            "categories": ["ability"],
            "source_exclusion": true,
            "up_to": 1,
            "zones": ["stack"]
        }));
        let spec = try_parse_target_predicate_spec(&tidebinder_up_to)
            .expect("valid")
            .expect("matched");
        assert!(
            try_lower_target_predicate_native(&spec)
                .expect("ok")
                .is_none()
        );
    }

    #[test]
    fn parses_source_power_comparison_predicates() {
        let alesha = as_map(json!({
            "categories": ["card"],
            "count": 1,
            "owner_relation": "you",
            "predicate": "mana_value_at_most_source_power",
            "types_any": ["creature"],
            "zones": ["graveyard"]
        }));
        let spec = try_parse_target_predicate_spec(&alesha)
            .expect("valid")
            .expect("matched");
        assert_eq!(
            spec,
            W8TargetPredicateSpec::SourcePowerComparison(SourcePowerTargetSpec {
                kind: SourcePowerComparisonKind::ManaValueAtMostSourcePower,
                zone: Zone::Graveyard,
                controller_relation: ControllerRelation::Any,
                controller_seat: None,
                owner_relation: ControllerRelation::ContextController,
                types_any: vec![CardType::Creature],
                types_none: Vec::new(),
                subtypes_none: Vec::new(),
                another: false,
                exclude_self: false,
                cardinality: TargetCardinalitySpec::Exact(1),
            })
        );
        let lowered = try_lower_target_predicate_native(&spec)
            .expect("ok")
            .expect("Alesha lowers natively to OwnGraveyard + AtMostSourcePower");
        assert!(matches!(
            lowered,
            TargetRequirement::OwnGraveyard {
                ref predicate,
                maximum_mana_value: None,
            } if predicate.mana_value == Some(ManaValueFilter::AtMostSourcePower)
                && predicate.zones == vec![Zone::Graveyard]
                && predicate.types_any == vec![CardType::Creature]
        ));

        let carmen = as_map(json!({
            "categories": ["card"],
            "max": 1,
            "min": 0,
            "owner_relation": "you",
            "predicate": "mana_value_at_most_source_power",
            "types_any": ["artifact", "battle", "creature", "enchantment", "land", "planeswalker"],
            "zones": ["graveyard"]
        }));
        let spec = try_parse_target_predicate_spec(&carmen)
            .expect("valid")
            .expect("matched");
        assert!(matches!(
            spec,
            W8TargetPredicateSpec::SourcePowerComparison(SourcePowerTargetSpec {
                cardinality: TargetCardinalitySpec::Range { min: 0, max: 1 },
                ..
            })
        ));

        let panda = as_map(json!({
            "another": true,
            "categories": ["card"],
            "count": 1,
            "owner_relation": "you",
            "predicate": "mana_value_at_most_source_power",
            "subtypes_none": ["bear"],
            "types_any": ["creature"],
            "zones": ["graveyard"]
        }));
        let spec = try_parse_target_predicate_spec(&panda)
            .expect("valid")
            .expect("matched");
        assert!(matches!(
            spec,
            W8TargetPredicateSpec::SourcePowerComparison(SourcePowerTargetSpec {
                another: true,
                subtypes_none,
                ..
            }) if subtypes_none == vec!["bear".to_owned()]
        ));

        let scalelord = as_map(json!({
            "categories": ["card"],
            "count": 1,
            "owner_relation": "you",
            "predicate": "mana_value_at_most_source_power",
            "types_any": ["artifact", "battle", "creature", "enchantment", "planeswalker"],
            "types_none": ["land"],
            "zones": ["graveyard"]
        }));
        let spec = try_parse_target_predicate_spec(&scalelord)
            .expect("valid")
            .expect("matched");
        assert!(matches!(
            spec,
            W8TargetPredicateSpec::SourcePowerComparison(SourcePowerTargetSpec {
                types_none,
                ..
            }) if types_none == vec![CardType::Land]
        ));

        let narset = as_map(json!({
            "categories": ["card"],
            "count": 1,
            "owner_relation": "any",
            "predicate": "mana_value_less_than_source_power",
            "types_none": ["creature", "land"],
            "zones": ["graveyard"]
        }));
        let spec = try_parse_target_predicate_spec(&narset)
            .expect("valid")
            .expect("matched");
        assert!(matches!(
            spec,
            W8TargetPredicateSpec::SourcePowerComparison(SourcePowerTargetSpec {
                kind: SourcePowerComparisonKind::ManaValueLessThanSourcePower,
                zone: Zone::Graveyard,
                ..
            })
        ));
        let lowered_narset = try_lower_target_predicate_native(&spec)
            .expect("ok")
            .expect("Narset lowers natively to AnyGraveyard + LessThanSourcePower");
        assert!(matches!(
            lowered_narset,
            TargetRequirement::AnyGraveyard {
                ref predicate,
                maximum_mana_value: None,
            } if predicate.mana_value == Some(ManaValueFilter::LessThanSourcePower)
                && predicate.zones == vec![Zone::Graveyard]
                && predicate.types_none == vec![CardType::Creature, CardType::Land]
        ));

        let eowyn = as_map(json!({
            "categories": ["permanent"],
            "controller_relation": "opponent",
            "count": 1,
            "predicate": "power_greater_than_source",
            "types_any": ["creature"],
            "zones": ["battlefield"]
        }));
        let spec = try_parse_target_predicate_spec(&eowyn)
            .expect("valid")
            .expect("matched");
        assert_eq!(
            spec,
            W8TargetPredicateSpec::SourcePowerComparison(SourcePowerTargetSpec {
                kind: SourcePowerComparisonKind::PowerGreaterThanSource,
                zone: Zone::Battlefield,
                controller_relation: ControllerRelation::Opponent,
                controller_seat: None,
                owner_relation: ControllerRelation::Any,
                types_any: vec![CardType::Creature],
                types_none: Vec::new(),
                subtypes_none: Vec::new(),
                another: false,
                exclude_self: false,
                cardinality: TargetCardinalitySpec::Exact(1),
            })
        );
        assert!(matches!(try_lower_target_predicate_native(&spec).unwrap(),
            Some(TargetRequirement::Object { predicate })
                if predicate.controller == ControllerRelation::Opponent
                    && predicate.power == Some(PowerBound::GreaterThanSource)));

        let auron = as_map(json!({
            "categories": ["permanent"],
            "controller_seat": "$context.defending_player",
            "count": 1,
            "predicate": "power_less_than_source",
            "types_any": ["creature"],
            "zones": ["battlefield"]
        }));
        let spec = try_parse_target_predicate_spec(&auron)
            .expect("valid")
            .expect("matched");
        assert_eq!(
            spec,
            W8TargetPredicateSpec::SourcePowerComparison(SourcePowerTargetSpec {
                kind: SourcePowerComparisonKind::PowerLessThanSource,
                zone: Zone::Battlefield,
                controller_relation: ControllerRelation::Any,
                controller_seat: Some(ControllerSeatBinding::DefendingPlayer),
                owner_relation: ControllerRelation::Any,
                types_any: vec![CardType::Creature],
                types_none: Vec::new(),
                subtypes_none: Vec::new(),
                another: false,
                exclude_self: false,
                cardinality: TargetCardinalitySpec::Exact(1),
            })
        );
        assert!(try_lower_target_predicate_native(&spec).expect("ok").is_none());
        assert!(spec.missing_runtime_diagnostic().contains("defending_player"));
    }

    #[test]
    fn parses_permanent_or_suspended_union_predicates() {
        use _np_rules_native::game::artifacts::action_targets::SuspendedBattlefieldBranch as Branch;

        let clockspinning = as_map(json!({
            "categories": ["permanent", "card"],
            "controller": "any",
            "count": 1,
            "owner": "any",
            "predicate": "permanent_or_suspended_card",
            "zones": ["battlefield", "exile"]
        }));
        let spec = try_parse_target_predicate_spec(&clockspinning)
            .expect("valid")
            .expect("matched");
        assert_eq!(
            spec,
            W8TargetPredicateSpec::PermanentOrSuspended(PermanentOrSuspendedTargetSpec {
                kind: PermanentOrSuspendedKind::PermanentOrSuspendedCard,
                controller: ControllerRelation::Any,
                owner: ControllerRelation::Any,
                count: 1,
                group_id: None,
            })
        );
        assert_eq!(
            try_lower_target_predicate_native(&spec).unwrap(),
            Some(TargetRequirement::PermanentOrSuspended { battlefield: Branch::AnyPermanent }),
        );
        let mut multiple = clockspinning.clone();
        multiple.insert("count".into(), json!(2));
        assert!(try_parse_target_predicate_spec(&multiple).is_err());

        let timecrafting = as_map(json!({
            "categories": ["permanent", "card"],
            "count": 1,
            "effects": [{"amount": 2, "card": "$target.0", "direction": "add", "op": "adjust_time_counters"}],
            "mechanics": ["adjust-time-counters", "cr-115-targets", "cr-702-62-suspend"],
            "predicate": "permanent_with_time_counter_or_suspended_card",
            "zones": ["battlefield", "exile"]
        }));
        let spec = try_parse_target_predicate_spec(&timecrafting)
            .expect("valid")
            .expect("matched");
        assert!(matches!(
            spec,
            W8TargetPredicateSpec::PermanentOrSuspended(PermanentOrSuspendedTargetSpec {
                kind: PermanentOrSuspendedKind::PermanentWithTimeCounterOrSuspendedCard,
                ..
            })
        ));
        assert_eq!(
            try_lower_target_predicate_native(&spec).unwrap(),
            Some(TargetRequirement::PermanentOrSuspended {
                battlefield: Branch::PermanentWithTimeCounter,
            }),
        );

        let diffusion = as_map(json!({
            "categories": ["permanent", "card"],
            "controller": "any",
            "count": 1,
            "owner": "any",
            "predicate": "nonland_permanent_or_suspended_card",
            "zones": ["battlefield", "exile"]
        }));
        let spec = try_parse_target_predicate_spec(&diffusion)
            .expect("valid")
            .expect("matched");
        assert!(matches!(
            spec,
            W8TargetPredicateSpec::PermanentOrSuspended(PermanentOrSuspendedTargetSpec {
                kind: PermanentOrSuspendedKind::NonlandPermanentOrSuspendedCard,
                ..
            })
        ));
        assert_eq!(
            try_lower_target_predicate_native(&spec).unwrap(),
            Some(TargetRequirement::PermanentOrSuspended { battlefield: Branch::NonlandPermanent }),
        );

        let timebug = as_map(json!({
            "categories": ["permanent", "card"],
            "controller": "any",
            "count": 1,
            "owner": "any",
            "predicate": "controlled_permanent_or_owned_suspended_card",
            "zones": ["battlefield", "exile"]
        }));
        let spec = try_parse_target_predicate_spec(&timebug)
            .expect("valid")
            .expect("matched");
        assert!(matches!(
            spec,
            W8TargetPredicateSpec::PermanentOrSuspended(PermanentOrSuspendedTargetSpec {
                kind: PermanentOrSuspendedKind::ControlledPermanentOrOwnedSuspendedCard,
                ..
            })
        ));
        assert_eq!(try_lower_target_predicate_native(&spec).unwrap(),
            Some(TargetRequirement::PermanentOrSuspended {
                battlefield:Branch::ControlledPermanentOrOwnedSuspended,
            }));
    }

    #[test]
    fn parses_mixed_chosen_greatest_power_and_life_gained_predicates() {
        let unsubstantiate = as_map(json!({
            "categories": ["spell", "permanent"],
            "count": 1,
            "predicate": "spell_or_battlefield_creature",
            "source_exclusion": true,
            "zones": ["stack", "battlefield"]
        }));
        let spec = try_parse_target_predicate_spec(&unsubstantiate)
            .expect("valid")
            .expect("matched");
        assert_eq!(
            spec,
            W8TargetPredicateSpec::SpellOrBattlefieldCreature(
                SpellOrBattlefieldCreatureTargetSpec {
                    count: 1,
                    exclude_self: true,
                    group_id: None,
                }
            )
        );
        assert_eq!(
            try_lower_target_predicate_native(&spec)
                .expect("lowering succeeds")
                .expect("representable natively"),
            TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Stack, Zone::Battlefield],
                    exclude_source: true,
                    any_of: vec![
                        ObjectPredicate {
                            zones: vec![Zone::Stack],
                            ..ObjectPredicate::default()
                        },
                        ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_any: vec![CardType::Creature],
                            ..ObjectPredicate::default()
                        },
                    ],
                    ..ObjectPredicate::default()
                },
            }
        );

        let endless_detour = as_map(json!({
            "categories": ["spell", "permanent", "card"],
            "count": 1,
            "predicate": "spell_nonland_permanent_or_graveyard_card",
            "source_exclusion": true,
            "zones": ["stack", "battlefield", "graveyard"]
        }));
        let spec = try_parse_target_predicate_spec(&endless_detour)
            .expect("valid")
            .expect("matched");
        assert_eq!(
            spec,
            W8TargetPredicateSpec::SpellNonlandPermanentOrGraveyardCard(
                SpellNonlandPermanentOrGraveyardCardSpec {
                    count: 1,
                    exclude_self: true,
                    group_id: None,
                }
            )
        );
        assert_eq!(
            try_lower_target_predicate_native(&spec)
                .expect("lowering succeeds")
                .expect("representable natively"),
            TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Stack, Zone::Battlefield, Zone::Graveyard],
                    exclude_source: true,
                    any_of: vec![
                        ObjectPredicate {
                            zones: vec![Zone::Stack],
                            ..ObjectPredicate::default()
                        },
                        ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_none: vec![CardType::Land],
                            ..ObjectPredicate::default()
                        },
                        ObjectPredicate {
                            zones: vec![Zone::Graveyard],
                            ..ObjectPredicate::default()
                        },
                    ],
                    ..ObjectPredicate::default()
                },
            }
        );

        let brutal = as_map(json!({
            "categories": ["spell", "permanent"],
            "count": 1,
            "id": "mode_1_target_1",
            "predicate": "spell_or_battlefield_creature",
            "source_exclusion": true,
            "zones": ["stack", "battlefield"]
        }));
        let spec = try_parse_target_predicate_spec(&brutal)
            .expect("valid")
            .expect("matched");
        assert!(matches!(
            spec,
            W8TargetPredicateSpec::SpellOrBattlefieldCreature(
                SpellOrBattlefieldCreatureTargetSpec {
                    group_id: Some(id),
                    ..
                }
            ) if id == "mode_1_target_1"
        ));

        let from_the_rubble = as_map(json!({
            "categories": ["card"],
            "count": 1,
            "owner_relation": "you",
            "predicate": "source_chosen_creature_type",
            "types_any": ["creature"],
            "zones": ["graveyard"]
        }));
        let spec = try_parse_target_predicate_spec(&from_the_rubble)
            .expect("valid")
            .expect("matched");
        assert_eq!(
            spec,
            W8TargetPredicateSpec::SourceChosen(SourceChosenTargetSpec {
                kind: SourceChosenPredicateKind::SourceChosenCreatureType,
                zone: Zone::Graveyard,
                controller_relation: ControllerRelation::Any,
                owner_relation: ControllerRelation::ContextController,
                types_any: vec![CardType::Creature],
                count: 1,
            })
        );

        let kindred_boon = as_map(json!({
            "categories": ["permanent"],
            "controller_relation": "you",
            "count": 1,
            "predicate": "source_chosen_creature_type",
            "types_any": ["creature"],
            "zones": ["battlefield"]
        }));
        assert!(matches!(
            try_parse_target_predicate_spec(&kindred_boon)
                .expect("valid")
                .expect("matched"),
            W8TargetPredicateSpec::SourceChosen(SourceChosenTargetSpec {
                kind: SourceChosenPredicateKind::SourceChosenCreatureType,
                zone: Zone::Battlefield,
                controller_relation: ControllerRelation::ContextController,
                ..
            })
        ));

        let pentarch = as_map(json!({
            "categories": ["permanent"],
            "count": 1,
            "predicate": "source_chosen_color",
            "zones": ["battlefield"]
        }));
        assert_eq!(
            try_parse_target_predicate_spec(&pentarch)
                .expect("valid")
                .expect("matched"),
            W8TargetPredicateSpec::SourceChosen(SourceChosenTargetSpec {
                kind: SourceChosenPredicateKind::SourceChosenColor,
                zone: Zone::Battlefield,
                controller_relation: ControllerRelation::Any,
                owner_relation: ControllerRelation::Any,
                types_any: Vec::new(),
                count: 1,
            })
        );

        let topple = as_map(json!({
            "categories": ["permanent"],
            "count": 1,
            "predicate": "greatest_creature_power",
            "types_any": ["creature"],
            "zones": ["battlefield"]
        }));
        assert_eq!(
            try_parse_target_predicate_spec(&topple)
                .expect("valid")
                .expect("matched"),
            W8TargetPredicateSpec::GreatestCreaturePower(GreatestCreaturePowerTargetSpec {
                controller_relation: ControllerRelation::Any,
                types_any: vec![CardType::Creature],
                count: 1,
            })
        );

        let celestine = as_map(json!({
            "categories": ["card"],
            "count": 1,
            "owner_relation": "you",
            "predicate": "mana_value_at_most_controller_life_gained_this_turn",
            "types_any": ["creature"],
            "zones": ["graveyard"]
        }));
        assert_eq!(
            try_parse_target_predicate_spec(&celestine)
                .expect("valid")
                .expect("matched"),
            W8TargetPredicateSpec::ManaValueAtMostLifeGained(
                ManaValueAtMostLifeGainedTargetSpec {
                    owner_relation: ControllerRelation::ContextController,
                    types_any: vec![CardType::Creature],
                    cardinality: TargetCardinalitySpec::Exact(1),
                }
            )
        );

        let moseo = as_map(json!({
            "categories": ["card"],
            "max": 1,
            "min": 0,
            "owner_relation": "you",
            "predicate": "mana_value_at_most_controller_life_gained_this_turn",
            "types_any": ["creature"],
            "zones": ["graveyard"]
        }));
        assert!(matches!(
            try_parse_target_predicate_spec(&moseo)
                .expect("valid")
                .expect("matched"),
            W8TargetPredicateSpec::ManaValueAtMostLifeGained(
                ManaValueAtMostLifeGainedTargetSpec {
                    cardinality: TargetCardinalitySpec::Range { min: 0, max: 1 },
                    ..
                }
            )
        ));
    }

    #[test]
    fn comparison_target_bounds_keep_the_printed_population_and_owner() {
        let mut power = as_map(json!({
            "categories": ["permanent"], "controller_relation": "you", "count": 1,
            "predicate": "greatest_creature_power", "types_any": ["creature"],
            "zones": ["battlefield"]
        }));
        let lower = |raw: &serde_json::Map<String, serde_json::Value>| try_lower_target_predicate_native(&try_parse_target_predicate_spec(raw).unwrap().unwrap()).unwrap();
        assert!(matches!(lower(&power), Some(TargetRequirement::Object { predicate })
            if predicate.controller == ControllerRelation::ContextController
                && predicate.target_predicate == Some(TargetPredicateFilter::GreatestCreaturePower)));
        power.insert("types_any".into(), json!(["artifact"]));
        assert!(lower(&power).is_none());

        let mut life = as_map(json!({
            "categories": ["card"], "min": 0, "max": 1, "owner_relation": "you",
            "predicate": "mana_value_at_most_controller_life_gained_this_turn",
            "types_any": ["creature"], "zones": ["graveyard"]
        }));
        assert!(matches!(lower(&life), Some(TargetRequirement::OwnGraveyard { predicate, .. })
            if predicate.target_predicate == Some(TargetPredicateFilter::ManaValueAtMostControllerLifeGained)));
        life.insert("owner_relation".into(), json!("any"));
        assert!(lower(&life).is_none());
    }

    #[test]
    fn rejects_malformed_w6m4_target_predicates() {
        let bad_power_zone = as_map(json!({
            "categories": ["permanent"],
            "count": 1,
            "predicate": "mana_value_at_most_source_power",
            "zones": ["battlefield"]
        }));
        assert!(try_parse_target_predicate_spec(&bad_power_zone).is_err());

        let half_range = as_map(json!({
            "categories": ["card"],
            "min": 0,
            "predicate": "mana_value_at_most_controller_life_gained_this_turn",
            "zones": ["graveyard"]
        }));
        assert!(try_parse_target_predicate_spec(&half_range).is_err());

        let bad_suspended_domain = as_map(json!({
            "categories": ["card"],
            "count": 1,
            "predicate": "permanent_or_suspended_card",
            "zones": ["exile"]
        }));
        assert!(try_parse_target_predicate_spec(&bad_suspended_domain).is_err());

        let bad_spell_or_creature_key = as_map(json!({
            "categories": ["spell", "permanent"],
            "count": 1,
            "extra": true,
            "predicate": "spell_or_battlefield_creature",
            "zones": ["stack", "battlefield"]
        }));
        assert!(try_parse_target_predicate_spec(&bad_spell_or_creature_key).is_err());

        let bad_chosen_color_zone = as_map(json!({
            "categories": ["card"],
            "count": 1,
            "predicate": "source_chosen_color",
            "zones": ["graveyard"]
        }));
        assert!(try_parse_target_predicate_spec(&bad_chosen_color_zone).is_err());

        let conflicting_seat = as_map(json!({
            "categories": ["permanent"],
            "controller_relation": "opponent",
            "controller_seat": "$context.defending_player",
            "count": 1,
            "predicate": "power_less_than_source",
            "zones": ["battlefield"]
        }));
        assert!(try_parse_target_predicate_spec(&conflicting_seat).is_err());

        let bad_seat_value = as_map(json!({
            "categories": ["permanent"],
            "controller_seat": "$context.unknown",
            "count": 1,
            "predicate": "power_less_than_source",
            "zones": ["battlefield"]
        }));
        assert!(try_parse_target_predicate_spec(&bad_seat_value).is_err());

        let bad_endless_domain = as_map(json!({
            "categories": ["spell", "permanent"],
            "count": 1,
            "predicate": "spell_nonland_permanent_or_graveyard_card",
            "zones": ["stack", "battlefield"]
        }));
        assert!(try_parse_target_predicate_spec(&bad_endless_domain).is_err());
    }

    #[test]
    fn missing_runtime_diagnostics_report_exact_ast_gaps() {
        let suspended = as_map(json!({
            "categories": ["permanent", "card"],
            "count": 1,
            "predicate": "permanent_or_suspended_card",
            "zones": ["battlefield", "exile"]
        }));
        let spec = try_parse_target_predicate_spec(&suspended)
            .expect("valid")
            .expect("matched");
        assert_eq!(try_lower_target_predicate_native(&spec).unwrap(),
            Some(TargetRequirement::PermanentOrSuspended {
                battlefield: _np_rules_native::game::artifacts::action_targets::SuspendedBattlefieldBranch::AnyPermanent
            }));

        let chosen = as_map(json!({
            "categories": ["permanent"],
            "count": 1,
            "predicate": "source_chosen_color",
            "zones": ["battlefield"]
        }));
        let spec = try_parse_target_predicate_spec(&chosen)
            .expect("valid")
            .expect("matched");
        assert!(try_lower_target_predicate_native(&spec).expect("ok").is_none());
        let diag = spec.missing_runtime_diagnostic();
        assert!(diag.contains("matches_source_chosen_color"));
    }
}
