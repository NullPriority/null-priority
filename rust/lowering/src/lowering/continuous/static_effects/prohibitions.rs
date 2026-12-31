//! Static trigger-prohibition, counter-prohibition, and action-permission rule lowering.
//!
//! Partitioned from `w8_static_rules.rs`.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::lowering::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_str, exact_str_list,
    exact_u32, exact_u64, has_exact_keys, require_version_one,
};
use crate::lowering::input::AbilityIR;
use crate::lowering::predicates::{normalize_counter_name, parse_card_type};
use _np_rules_native::game::artifacts::{AbilityKind, CardType};
use _np_rules_native::game::effects::static_permissions::{
    HandVisibilityScope as RuntimeHandVisibilityScope,
    LibrarySearchPlayerScope as RuntimeLibrarySearchPlayerScope,
    LibrarySearchRuleMode as RuntimeLibrarySearchRuleMode, StaticActionPermission,
    StaticManaSpendingMode as RuntimeStaticManaSpendingMode,
    StaticManaSpendingSpec as RuntimeStaticManaSpendingSpec,
};

use super::trigger_participation::{
    TRIGGER_V2_BASE_KEYS, require_capabilities, require_continuous_handler, require_static_shell_in, require_v6,
};

pub(crate) const EVENT_ACTION_PERMISSION: &str = "action.permission";

pub(crate) const HANDLER_COUNTER_PROHIBITION_V1: &str = "ability.static.counter-prohibition.v1";
pub(crate) const HANDLER_TRIGGER_PROHIBITION_V2: &str = "ability.static.trigger-prohibition.v2";

pub(crate) const HANDLER_HAND_VISIBILITY_V1: &str = "permission.action.hand-visibility.v1";
pub(crate) const HANDLER_LIBRARY_SEARCH_RULE_V1: &str = "permission.action.library-search-rule.v1";
pub(crate) const HANDLER_EQUIP_INSTANT_V1: &str = "permission.action.equip-instant.v1";
pub(crate) const HANDLER_DOUBLE_TAP_MANA_V1: &str = "permission.action.double-tap-mana.v1";
pub(crate) const HANDLER_TRIPLE_TAP_MANA_V1: &str = "permission.action.triple-tap-mana.v1";
pub(crate) const HANDLER_TRIPLE_BASIC_LAND_TAP_MANA_V1: &str =
    "permission.action.triple-basic-land-tap-mana.v1";
pub(crate) const HANDLER_MANA_ANY_COLOR_V1: &str = "permission.action.mana-any-color.v1";
pub(crate) const HANDLER_MANA_ANY_TYPE_CREATURE_V1: &str = "permission.action.mana-any-type-creature.v1";
pub(crate) const HANDLER_MANA_WHITE_AS_RED_V1: &str = "permission.action.mana-white-as-red.v1";

pub(crate) const CAP_COUNTER_PROHIBITION: &str = "counter.placement.prohibition.static";
pub(crate) const CAP_COUNTER_REMOVAL_PROHIBITION: &str = "counter.removal.prohibition.static";
pub(crate) const CAP_SOURCE_ATTACHMENT_INFO: &str = "object.reference.source_attachment_information";
pub(crate) const CAP_TRIGGER_PROHIBITION_V2: &str = "trigger.participation.prohibition";

pub(crate) const CAP_HAND_VISIBILITY_STATIC: &str = "hand.visibility.static";
pub(crate) const CAP_LIBRARY_SEARCH_RESTRICTION_STATIC: &str = "library.search.restriction.static";
pub(crate) const CAP_EQUIP_INSTANT: &str = "activation.permission.equip_instant";
pub(crate) const CAP_MANA_PRODUCTION_TAP_MULTIPLIER: &str = "mana.production.tap_multiplier";
pub(crate) const CAP_MANA_SPENDING_AS_THOUGH: &str = "mana.spending.as_though";

const COUNTER_PROHIBITION_KEYS: &[&str] = &[
    "counter_name",
    "relation",
    "schema_version",
    "target_kind",
    "types_any",
];

const HAND_VISIBILITY_KEYS: &[&str] = &["event", "handler_id", "schema_version", "scope"];
const LIBRARY_SEARCH_HANDLER_KEYS: &[&str] = &[
    "event",
    "handler_id",
    "requires_complete_card_program",
    "rule",
    "schema_version",
];
const LIBRARY_SEARCH_RULE_KEYS: &[&str] = &["mode", "player_scope", "schema_version", "top_count"];
const PERMISSION_HANDLER_KEYS: &[&str] = &["event", "handler_id", "permission", "schema_version"];

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum TriggerProhibitionRuleV2 {
    PreventArtifactCreatureEnters,
    PreventCreatureEnters,
    PreventCreatureEntersDies,
    PreventOpponentPermanentEnters,
}

impl TriggerProhibitionRuleV2 {
    pub(crate) fn parse(raw: &str) -> LoweringResult<Self> {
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
pub(crate) struct TriggerProhibitionV2Spec {
    pub(crate) rule: TriggerProhibitionRuleV2,
}

impl TriggerProhibitionV2Spec {
    pub(crate) const fn requires_v6(&self) -> bool {
        true
    }

    pub(crate) fn validate(&self) -> LoweringResult<()> {
        Ok(())
    }
}

/// Relation scope for `ability.static.counter-prohibition.v1`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum CounterProhibitionRelation {
    Any,
    #[serde(rename = "self")]
    SelfPermanent,
    You,
    Opponent,
    Attached,
    OpponentRemoval,
}

impl CounterProhibitionRelation {
    pub(crate) fn parse(raw: &str) -> LoweringResult<Self> {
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
pub(crate) enum CounterProhibitionTargetKind {
    Player,
    Permanent,
}

impl CounterProhibitionTargetKind {
    pub(crate) fn parse(raw: &str) -> LoweringResult<Self> {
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
pub(crate) struct CounterProhibitionSpec {
    pub(crate) relation: CounterProhibitionRelation,
    pub(crate) target_kind: CounterProhibitionTargetKind,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) counter_name: Option<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) types_any: Vec<CardType>,
}

impl CounterProhibitionSpec {
    pub(crate) const fn requires_v6(&self) -> bool {
        true
    }

    pub(crate) fn validate(&self) -> LoweringResult<()> {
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

/// Top-level typed sum covering the 5 static `action.permission` rule families.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(
    tag = "kind",
    content = "spec",
    rename_all = "snake_case",
    deny_unknown_fields
)]
pub(crate) enum W8ActionPermissionSpec {
    PublicHandVisibility(PublicHandVisibilitySpec),
    FixedLibrarySearchRule(LibrarySearchRuleSpec),
    ActivateEquipAtInstant(EquipInstantPermissionSpec),
    TapManaMultiplier(TapManaMultiplierSpec),
    StaticManaSpending(StaticManaSpendingSpec),
}

impl W8ActionPermissionSpec {
    pub(crate) const fn requires_v6(&self) -> bool {
        true
    }

    pub(crate) fn validate(&self) -> LoweringResult<()> {
        match self {
            Self::PublicHandVisibility(spec) => spec.validate(),
            Self::FixedLibrarySearchRule(spec) => spec.validate(),
            Self::ActivateEquipAtInstant(spec) => spec.validate(),
            Self::TapManaMultiplier(spec) => spec.validate(),
            Self::StaticManaSpending(spec) => spec.validate(),
        }
    }

    /// Converts a validated Wave 8 action-permission spec into the closed
    /// runtime [`StaticActionPermission`] enum for 1-line Wave 4 hook wiring.
    pub(crate) fn to_static_action_permission(&self) -> LoweringResult<StaticActionPermission> {
        self.validate()?;
        Ok(match *self {
            Self::PublicHandVisibility(spec) => StaticActionPermission::PublicHandVisibility {
                scope: match spec.scope {
                    HandVisibilityScope::AllPlayers => RuntimeHandVisibilityScope::AllPlayers,
                    HandVisibilityScope::SourceOpponents => {
                        RuntimeHandVisibilityScope::SourceOpponents
                    }
                },
            },
            Self::FixedLibrarySearchRule(spec) => {
                StaticActionPermission::FixedLibrarySearchRule {
                    requires_complete_card_program: spec.requires_complete_card_program,
                    mode: match spec.mode {
                        LibrarySearchRuleMode::Prohibit => RuntimeLibrarySearchRuleMode::Prohibit,
                        LibrarySearchRuleMode::ProhibitControllerEffect => {
                            RuntimeLibrarySearchRuleMode::ProhibitControllerEffect
                        }
                        LibrarySearchRuleMode::Top => RuntimeLibrarySearchRuleMode::Top,
                    },
                    player_scope: match spec.player_scope {
                        LibrarySearchPlayerScope::All => RuntimeLibrarySearchPlayerScope::All,
                        LibrarySearchPlayerScope::Opponents => {
                            RuntimeLibrarySearchPlayerScope::Opponents
                        }
                    },
                    top_count: spec.top_count,
                }
            }
            Self::ActivateEquipAtInstant(_) => StaticActionPermission::ActivateEquipAtInstant,
            Self::TapManaMultiplier(spec) => StaticActionPermission::TapManaMultiplier {
                multiplier: spec.multiplier,
                basic_lands_only: spec.basic_lands_only,
            },
            Self::StaticManaSpending(spec) => {
                StaticActionPermission::StaticManaSpending(RuntimeStaticManaSpendingSpec {
                    mode: match spec {
                        StaticManaSpendingSpec::AnyColor => RuntimeStaticManaSpendingMode::AnyColor,
                        StaticManaSpendingSpec::AnyTypeCreature => {
                            RuntimeStaticManaSpendingMode::AnyTypeCreature
                        }
                        StaticManaSpendingSpec::WhiteAsRed => {
                            RuntimeStaticManaSpendingMode::WhiteAsRed
                        }
                    },
                })
            }
        })
    }
}

/// Which players' hands are revealed by `permission.action.hand-visibility.v1`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum HandVisibilityScope {
    AllPlayers,
    SourceOpponents,
}

impl HandVisibilityScope {
    pub(crate) fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "all_players" => Ok(Self::AllPlayers),
            "source_opponents" => Ok(Self::SourceOpponents),
            other => Err(LoweringError::native(format!(
                "unsupported hand-visibility scope {other:?}"
            ))),
        }
    }
}

/// Typed spec for `permission.action.hand-visibility.v1` (*Revelation*, *Wandering Eye*, etc.).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct PublicHandVisibilitySpec {
    pub(crate) scope: HandVisibilityScope,
}

impl PublicHandVisibilitySpec {
    pub(crate) const fn requires_v6(&self) -> bool {
        true
    }

    pub(crate) fn validate(&self) -> LoweringResult<()> {
        Ok(())
    }
}

/// Restriction mode for `permission.action.library-search-rule.v1`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum LibrarySearchRuleMode {
    Prohibit,
    ProhibitControllerEffect,
    Top,
}

impl LibrarySearchRuleMode {
    pub(crate) fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "prohibit" => Ok(Self::Prohibit),
            "prohibit_controller_effect" => Ok(Self::ProhibitControllerEffect),
            "top" => Ok(Self::Top),
            other => Err(LoweringError::native(format!(
                "unsupported library-search-rule mode {other:?}"
            ))),
        }
    }
}

/// Player scope for `permission.action.library-search-rule.v1`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum LibrarySearchPlayerScope {
    All,
    Opponents,
}

impl LibrarySearchPlayerScope {
    pub(crate) fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "all" => Ok(Self::All),
            "opponents" => Ok(Self::Opponents),
            other => Err(LoweringError::native(format!(
                "unsupported library-search-rule player_scope {other:?}"
            ))),
        }
    }
}

/// Typed spec for `permission.action.library-search-rule.v1` (*Mindlock Orb*, *Aven Mindcensor*, etc.).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct LibrarySearchRuleSpec {
    pub(crate) requires_complete_card_program: bool,
    pub(crate) mode: LibrarySearchRuleMode,
    pub(crate) player_scope: LibrarySearchPlayerScope,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) top_count: Option<u32>,
}

impl LibrarySearchRuleSpec {
    pub(crate) const fn requires_v6(&self) -> bool {
        true
    }

    pub(crate) fn validate(&self) -> LoweringResult<()> {
        if !self.requires_complete_card_program {
            return Err(LoweringError::native(
                "library-search-rule.v1 requires requires_complete_card_program == true",
            ));
        }
        match self.mode {
            LibrarySearchRuleMode::Prohibit => {
                if self.top_count.is_some() {
                    return Err(LoweringError::native(
                        "library-search-rule.v1 prohibit mode requires top_count == null",
                    ));
                }
            }
            LibrarySearchRuleMode::ProhibitControllerEffect => {
                if self.player_scope != LibrarySearchPlayerScope::Opponents {
                    return Err(LoweringError::native(
                        "library-search-rule.v1 prohibit_controller_effect mode requires player_scope == \"opponents\"",
                    ));
                }
                if self.top_count.is_some() {
                    return Err(LoweringError::native(
                        "library-search-rule.v1 prohibit_controller_effect mode requires top_count == null",
                    ));
                }
            }
            LibrarySearchRuleMode::Top => {
                if self.player_scope != LibrarySearchPlayerScope::Opponents {
                    return Err(LoweringError::native(
                        "library-search-rule.v1 top mode requires player_scope == \"opponents\"",
                    ));
                }
                if !self.top_count.is_some_and(|n| n > 0) {
                    return Err(LoweringError::native(
                        "library-search-rule.v1 top mode requires a positive top_count",
                    ));
                }
            }
        }
        Ok(())
    }
}

/// Typed spec for `permission.action.equip-instant.v1` (*Leonin Shikari*).
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct EquipInstantPermissionSpec {}

impl EquipInstantPermissionSpec {
    pub(crate) const fn requires_v6(&self) -> bool {
        true
    }

    pub(crate) fn validate(&self) -> LoweringResult<()> {
        Ok(())
    }
}

/// Typed spec for `tap-for-mana-production-multiplier-v1` (*Mana Reflection*, *Nyxbloom Ancient*, *Virtue of Strength*).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct TapManaMultiplierSpec {
    pub(crate) multiplier: u32,
    pub(crate) basic_lands_only: bool,
}

impl TapManaMultiplierSpec {
    pub(crate) const fn requires_v6(&self) -> bool {
        true
    }

    pub(crate) fn validate(&self) -> LoweringResult<()> {
        match (self.multiplier, self.basic_lands_only) {
            (2, false) | (3, false) | (3, true) => Ok(()),
            _ => Err(LoweringError::native(format!(
                "unsupported tap-mana multiplier shape ({}, basic_lands_only={})",
                self.multiplier, self.basic_lands_only
            ))),
        }
    }
}

/// Typed spec for `static-mana-spending-v1` (*Chromatic Orrery*, *Vizier of the Menagerie*, *Sunglasses of Urza*).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum StaticManaSpendingSpec {
    AnyColor,
    AnyTypeCreature,
    WhiteAsRed,
}

impl StaticManaSpendingSpec {
    pub(crate) const fn requires_v6(&self) -> bool {
        true
    }

    pub(crate) fn validate(&self) -> LoweringResult<()> {
        Ok(())
    }
}

pub(crate) fn lower_trigger_prohibition_v2(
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
    if exact_u64(
        &value["schema_version"],
        "trigger_prohibition.schema_version",
    )? != 2
    {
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

pub(crate) fn lower_counter_prohibition_v1(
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
    require_version_one(
        &value["schema_version"],
        "counter_prohibition.schema_version",
    )?;
    let relation = CounterProhibitionRelation::parse(exact_str(
        &value["relation"],
        "counter_prohibition.relation",
    )?)?;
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

fn require_action_permission_shell(ability: &AbilityIR, label: &str) -> LoweringResult<()> {
    if ability.event != EVENT_ACTION_PERMISSION
        || ability.active_zone != "battlefield"
        || !ability.effects.is_empty()
        || ability.destination.is_some()
        || ability.event_condition.is_some()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.trigger_limit.is_some()
    {
        return Err(LoweringError::native(format!(
            "{label} requires action.permission shell in active_zone == \"battlefield\" with no extra operands"
        )));
    }
    Ok(())
}

fn require_action_permission_handler<'a>(
    ability: &'a AbilityIR,
    expected_handler_id: &str,
    expected_keys: &[&str],
) -> LoweringResult<&'a Map<String, Value>> {
    if ability.handlers.len() != 1 {
        return Err(LoweringError::native(format!(
            "{expected_handler_id} requires exactly one handler"
        )));
    }
    let handler = has_exact_keys(
        &ability.handlers[0],
        expected_keys,
        &format!("{expected_handler_id} handler envelope"),
    )?;
    if exact_str(&handler["handler_id"], "handler.handler_id")? != expected_handler_id {
        return Err(LoweringError::native(format!(
            "expected handler_id == {expected_handler_id:?}"
        )));
    }
    require_version_one(&handler["schema_version"], "handler.schema_version")?;
    if exact_str(&handler["event"], "handler.event")? != EVENT_ACTION_PERMISSION {
        return Err(LoweringError::native(format!(
            "{expected_handler_id} requires handler.event == \"action.permission\""
        )));
    }
    Ok(handler)
}

/// Lower any of the 5 Wave 8/9 static `action.permission` handlers directly
/// into `AbilityKind::StaticActionPermission`, gated strictly on `schema_version >= 6`.
///
/// Returns `Ok(None)` when the ability is not one of the targeted handler IDs.
pub(crate) fn try_lower_w8_static_action_permission(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let Some(spec) = try_lower_w8_action_permission(ctx, ability)? else {
        return Ok(None);
    };
    Ok(Some(AbilityKind::StaticActionPermission {
        permission: spec.to_static_action_permission()?,
    }))
}

/// Dispatch any of the 5 Wave 8/9 static `action.permission` handlers.
///
/// Returns `Ok(None)` when the ability is not one of the targeted handler IDs.
pub(crate) fn try_lower_w8_action_permission(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<W8ActionPermissionSpec>> {
    if ability.event != EVENT_ACTION_PERMISSION || ability.handlers.len() != 1 {
        return Ok(None);
    }
    let Some(handler_id) = ability.handlers[0]
        .get("handler_id")
        .and_then(Value::as_str)
    else {
        return Ok(None);
    };
    match handler_id {
        HANDLER_HAND_VISIBILITY_V1 => lower_public_hand_visibility_v1(ctx, ability)
            .map(|s| Some(W8ActionPermissionSpec::PublicHandVisibility(s))),
        HANDLER_LIBRARY_SEARCH_RULE_V1 => lower_fixed_library_search_rule_v1(ctx, ability)
            .map(|s| Some(W8ActionPermissionSpec::FixedLibrarySearchRule(s))),
        HANDLER_EQUIP_INSTANT_V1 => lower_equip_instant_v1(ctx, ability)
            .map(|s| Some(W8ActionPermissionSpec::ActivateEquipAtInstant(s))),
        HANDLER_DOUBLE_TAP_MANA_V1
        | HANDLER_TRIPLE_TAP_MANA_V1
        | HANDLER_TRIPLE_BASIC_LAND_TAP_MANA_V1 => lower_tap_mana_multiplier_v1(ctx, ability)
            .map(|s| Some(W8ActionPermissionSpec::TapManaMultiplier(s))),
        HANDLER_MANA_ANY_COLOR_V1
        | HANDLER_MANA_ANY_TYPE_CREATURE_V1
        | HANDLER_MANA_WHITE_AS_RED_V1 => lower_static_mana_spending_v1(ctx, ability)
            .map(|s| Some(W8ActionPermissionSpec::StaticManaSpending(s))),
        _ => Ok(None),
    }
}

pub(crate) fn lower_public_hand_visibility_v1(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<PublicHandVisibilitySpec> {
    require_v6(ctx, HANDLER_HAND_VISIBILITY_V1)?;
    require_action_permission_shell(ability, HANDLER_HAND_VISIBILITY_V1)?;
    require_capabilities(
        ability,
        &[CAP_HAND_VISIBILITY_STATIC],
        HANDLER_HAND_VISIBILITY_V1,
    )?;
    let handler = require_action_permission_handler(
        ability,
        HANDLER_HAND_VISIBILITY_V1,
        HAND_VISIBILITY_KEYS,
    )?;
    let scope =
        HandVisibilityScope::parse(exact_str(&handler["scope"], "hand_visibility.scope")?)?;
    let spec = PublicHandVisibilitySpec { scope };
    spec.validate()?;
    Ok(spec)
}

pub(crate) fn lower_fixed_library_search_rule_v1(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<LibrarySearchRuleSpec> {
    require_v6(ctx, HANDLER_LIBRARY_SEARCH_RULE_V1)?;
    require_action_permission_shell(ability, HANDLER_LIBRARY_SEARCH_RULE_V1)?;
    require_capabilities(
        ability,
        &[CAP_LIBRARY_SEARCH_RESTRICTION_STATIC],
        HANDLER_LIBRARY_SEARCH_RULE_V1,
    )?;
    let handler = require_action_permission_handler(
        ability,
        HANDLER_LIBRARY_SEARCH_RULE_V1,
        LIBRARY_SEARCH_HANDLER_KEYS,
    )?;
    let requires_complete_card_program = exact_bool(
        &handler["requires_complete_card_program"],
        "library_search_rule.requires_complete_card_program",
    )?;
    let rule = has_exact_keys(
        &handler["rule"],
        LIBRARY_SEARCH_RULE_KEYS,
        "library-search-rule.v1 rule",
    )?;
    require_version_one(
        &rule["schema_version"],
        "library_search_rule.rule.schema_version",
    )?;
    let mode = LibrarySearchRuleMode::parse(exact_str(&rule["mode"], "library_search_rule.mode")?)?;
    let player_scope = LibrarySearchPlayerScope::parse(exact_str(
        &rule["player_scope"],
        "library_search_rule.player_scope",
    )?)?;
    let top_count = match &rule["top_count"] {
        Value::Null => None,
        other => Some(exact_u32(other, "library_search_rule.top_count")?),
    };
    let spec = LibrarySearchRuleSpec {
        requires_complete_card_program,
        mode,
        player_scope,
        top_count,
    };
    spec.validate()?;
    Ok(spec)
}

pub(crate) fn lower_equip_instant_v1(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<EquipInstantPermissionSpec> {
    require_v6(ctx, HANDLER_EQUIP_INSTANT_V1)?;
    require_action_permission_shell(ability, HANDLER_EQUIP_INSTANT_V1)?;
    require_capabilities(ability, &[CAP_EQUIP_INSTANT], HANDLER_EQUIP_INSTANT_V1)?;
    let handler = require_action_permission_handler(
        ability,
        HANDLER_EQUIP_INSTANT_V1,
        PERMISSION_HANDLER_KEYS,
    )?;
    if exact_str(&handler["permission"], "equip_instant.permission")?
        != "activate_equip_at_instant_any_turn"
    {
        return Err(LoweringError::native(
            "equip-instant.v1 requires permission == \"activate_equip_at_instant_any_turn\"",
        ));
    }
    let spec = EquipInstantPermissionSpec {};
    spec.validate()?;
    Ok(spec)
}

pub(crate) fn lower_tap_mana_multiplier_v1(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<TapManaMultiplierSpec> {
    let handler_id = ability
        .handlers
        .first()
        .and_then(|h| h.get("handler_id"))
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("tap-mana multiplier requires handler_id"))?;
    require_v6(ctx, handler_id)?;
    require_action_permission_shell(ability, handler_id)?;
    require_capabilities(ability, &[CAP_MANA_PRODUCTION_TAP_MULTIPLIER], handler_id)?;
    let handler =
        require_action_permission_handler(ability, handler_id, PERMISSION_HANDLER_KEYS)?;
    let permission = exact_str(&handler["permission"], "tap_mana_multiplier.permission")?;
    let spec = match (handler_id, permission) {
        (HANDLER_DOUBLE_TAP_MANA_V1, "double_tap_mana") => TapManaMultiplierSpec {
            multiplier: 2,
            basic_lands_only: false,
        },
        (HANDLER_TRIPLE_TAP_MANA_V1, "triple_tap_mana") => TapManaMultiplierSpec {
            multiplier: 3,
            basic_lands_only: false,
        },
        (HANDLER_TRIPLE_BASIC_LAND_TAP_MANA_V1, "triple_basic_land_tap_mana") => {
            TapManaMultiplierSpec {
                multiplier: 3,
                basic_lands_only: true,
            }
        }
        _ => {
            return Err(LoweringError::native(format!(
                "unsupported tap-mana multiplier pair ({handler_id:?}, {permission:?})"
            )));
        }
    };
    spec.validate()?;
    Ok(spec)
}

pub(crate) fn lower_static_mana_spending_v1(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<StaticManaSpendingSpec> {
    let handler_id = ability
        .handlers
        .first()
        .and_then(|h| h.get("handler_id"))
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("static-mana-spending requires handler_id"))?;
    require_v6(ctx, handler_id)?;
    require_action_permission_shell(ability, handler_id)?;
    require_capabilities(ability, &[CAP_MANA_SPENDING_AS_THOUGH], handler_id)?;
    let handler =
        require_action_permission_handler(ability, handler_id, PERMISSION_HANDLER_KEYS)?;
    let permission = exact_str(&handler["permission"], "static_mana_spending.permission")?;
    let spec = match (handler_id, permission) {
        (HANDLER_MANA_ANY_COLOR_V1, "mana_any_color") => StaticManaSpendingSpec::AnyColor,
        (HANDLER_MANA_ANY_TYPE_CREATURE_V1, "mana_any_type_creature") => {
            StaticManaSpendingSpec::AnyTypeCreature
        }
        (HANDLER_MANA_WHITE_AS_RED_V1, "mana_white_as_red") => StaticManaSpendingSpec::WhiteAsRed,
        _ => {
            return Err(LoweringError::native(format!(
                "unsupported static-mana-spending pair ({handler_id:?}, {permission:?})"
            )));
        }
    };
    spec.validate()?;
    Ok(spec)
}


#[cfg(test)]
mod tests {
    use crate::lowering::input::CardRecord;
    use super::*;
    use super::super::trigger_participation::tests::{make_ability, sample_program};
    use serde_json::json;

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
        let spec =
            lower_counter_prohibition_v1(&ctx_v6, &solemnity_perm).expect("Solemnity lowers");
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

        // Melira's Keepers (exact corpus shape)
        let meliras_keepers = make_ability(
            "battlefield",
            &[CAP_COUNTER_PROHIBITION],
            HANDLER_COUNTER_PROHIBITION_V1,
            "counter_prohibition",
            json!({"counter_name": null, "relation": "self", "schema_version": 1, "target_kind": "permanent", "types_any": []}),
        );
        let mk_spec =
            lower_counter_prohibition_v1(&ctx_v6, &meliras_keepers).expect("Melira's Keepers");
        assert_eq!(mk_spec.relation, CounterProhibitionRelation::SelfPermanent);
        assert_eq!(mk_spec.target_kind, CounterProhibitionTargetKind::Permanent);
        assert_eq!(mk_spec.counter_name, None);
        assert!(mk_spec.types_any.is_empty());

        // Blightbeetle (exact corpus shape)
        let blightbeetle = make_ability(
            "battlefield",
            &[CAP_COUNTER_PROHIBITION],
            HANDLER_COUNTER_PROHIBITION_V1,
            "counter_prohibition",
            json!({"counter_name": "+1/+1", "relation": "opponent", "schema_version": 1, "target_kind": "permanent", "types_any": ["creature"]}),
        );
        let bb_spec = lower_counter_prohibition_v1(&ctx_v6, &blightbeetle).expect("Blightbeetle");
        assert_eq!(bb_spec.relation, CounterProhibitionRelation::Opponent);
        assert_eq!(bb_spec.target_kind, CounterProhibitionTargetKind::Permanent);
        assert_eq!(bb_spec.counter_name.as_deref(), Some("+1/+1"));
        assert_eq!(bb_spec.types_any, vec![CardType::Creature]);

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


    fn make_action_permission(capabilities: &[&str], handler: Value) -> AbilityIR {
        AbilityIR {
            event: EVENT_ACTION_PERMISSION.to_string(),
            active_zone: "battlefield".to_string(),
            capability_dependencies: capabilities.iter().map(|s| (*s).to_string()).collect(),
            handlers: vec![handler],
            ..AbilityIR::default()
        }
    }

    #[test]
    fn action_permission_five_families_accept_corpus_shapes_and_reject_adjacent() {
        let record = CardRecord::default();
        let program = sample_program();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        // 1. public-hand-visibility-v1 (Revelation / Wandering Eye / Telepathy)
        for (scope, expected) in [
            ("all_players", HandVisibilityScope::AllPlayers),
            ("source_opponents", HandVisibilityScope::SourceOpponents),
        ] {
            let ab = make_action_permission(
                &[CAP_HAND_VISIBILITY_STATIC],
                json!({
                    "event": "action.permission",
                    "handler_id": HANDLER_HAND_VISIBILITY_V1,
                    "schema_version": 1,
                    "scope": scope
                }),
            );
            let spec = try_lower_w8_action_permission(&ctx_v6, &ab)
                .expect("hand visibility lowers")
                .expect("matched");
            assert_eq!(
                spec,
                W8ActionPermissionSpec::PublicHandVisibility(PublicHandVisibilitySpec {
                    scope: expected
                })
            );
            assert!(try_lower_w8_action_permission(&ctx_v5, &ab).is_err());
        }
        let bad_scope = make_action_permission(
            &[CAP_HAND_VISIBILITY_STATIC],
            json!({
                "event": "action.permission",
                "handler_id": HANDLER_HAND_VISIBILITY_V1,
                "schema_version": 1,
                "scope": "controller"
            }),
        );
        assert!(lower_public_hand_visibility_v1(&ctx_v6, &bad_scope).is_err());

        // 2. fixed-library-search-rule-v1 (Mindlock Orb, Stranglehold, Ashiok, Aven Mindcensor)
        for (mode, player_scope, top_count) in [
            ("prohibit", "all", Value::Null),
            ("prohibit", "opponents", Value::Null),
            ("prohibit_controller_effect", "opponents", Value::Null),
            ("top", "opponents", json!(4)),
        ] {
            let ab = make_action_permission(
                &[CAP_LIBRARY_SEARCH_RESTRICTION_STATIC],
                json!({
                    "event": "action.permission",
                    "handler_id": HANDLER_LIBRARY_SEARCH_RULE_V1,
                    "requires_complete_card_program": true,
                    "rule": {
                        "mode": mode,
                        "player_scope": player_scope,
                        "schema_version": 1,
                        "top_count": top_count
                    },
                    "schema_version": 1
                }),
            );
            let spec = try_lower_w8_action_permission(&ctx_v6, &ab)
                .expect("library search rule lowers")
                .expect("matched");
            let rt: W8ActionPermissionSpec =
                serde_json::from_str(&serde_json::to_string(&spec).expect("ser")).expect("de");
            assert_eq!(rt, spec);
            assert!(lower_fixed_library_search_rule_v1(&ctx_v5, &ab).is_err());
        }
        let bad_top_zero = make_action_permission(
            &[CAP_LIBRARY_SEARCH_RESTRICTION_STATIC],
            json!({
                "event": "action.permission",
                "handler_id": HANDLER_LIBRARY_SEARCH_RULE_V1,
                "requires_complete_card_program": true,
                "rule": {
                    "mode": "top",
                    "player_scope": "opponents",
                    "schema_version": 1,
                    "top_count": 0
                },
                "schema_version": 1
            }),
        );
        assert!(lower_fixed_library_search_rule_v1(&ctx_v6, &bad_top_zero).is_err());
        let bad_incomplete = make_action_permission(
            &[CAP_LIBRARY_SEARCH_RESTRICTION_STATIC],
            json!({
                "event": "action.permission",
                "handler_id": HANDLER_LIBRARY_SEARCH_RULE_V1,
                "requires_complete_card_program": false,
                "rule": {
                    "mode": "prohibit",
                    "player_scope": "all",
                    "schema_version": 1,
                    "top_count": null
                },
                "schema_version": 1
            }),
        );
        assert!(lower_fixed_library_search_rule_v1(&ctx_v6, &bad_incomplete).is_err());

        // 3. activate-equip-at-instant-any-turn-v1 (Leonin Shikari)
        let shikari = make_action_permission(
            &[CAP_EQUIP_INSTANT],
            json!({
                "event": "action.permission",
                "handler_id": HANDLER_EQUIP_INSTANT_V1,
                "permission": "activate_equip_at_instant_any_turn",
                "schema_version": 1
            }),
        );
        assert_eq!(
            try_lower_w8_action_permission(&ctx_v6, &shikari)
                .expect("Leonin Shikari lowers")
                .expect("matched"),
            W8ActionPermissionSpec::ActivateEquipAtInstant(EquipInstantPermissionSpec {})
        );
        assert!(lower_equip_instant_v1(&ctx_v5, &shikari).is_err());

        // 4. tap-for-mana-production-multiplier-v1 (Mana Reflection, Nyxbloom Ancient, Virtue of Strength)
        for (hid, perm, mult, basic_only) in [
            (HANDLER_DOUBLE_TAP_MANA_V1, "double_tap_mana", 2, false),
            (HANDLER_TRIPLE_TAP_MANA_V1, "triple_tap_mana", 3, false),
            (
                HANDLER_TRIPLE_BASIC_LAND_TAP_MANA_V1,
                "triple_basic_land_tap_mana",
                3,
                true,
            ),
        ] {
            let ab = make_action_permission(
                &[CAP_MANA_PRODUCTION_TAP_MULTIPLIER],
                json!({
                    "event": "action.permission",
                    "handler_id": hid,
                    "permission": perm,
                    "schema_version": 1
                }),
            );
            assert_eq!(
                try_lower_w8_action_permission(&ctx_v6, &ab)
                    .expect("tap mana multiplier lowers")
                    .expect("matched"),
                W8ActionPermissionSpec::TapManaMultiplier(TapManaMultiplierSpec {
                    multiplier: mult,
                    basic_lands_only: basic_only,
                })
            );
            assert!(lower_tap_mana_multiplier_v1(&ctx_v5, &ab).is_err());
        }
        let mismatched_mana = make_action_permission(
            &[CAP_MANA_PRODUCTION_TAP_MULTIPLIER],
            json!({
                "event": "action.permission",
                "handler_id": HANDLER_DOUBLE_TAP_MANA_V1,
                "permission": "triple_tap_mana",
                "schema_version": 1
            }),
        );
        assert!(lower_tap_mana_multiplier_v1(&ctx_v6, &mismatched_mana).is_err());

        // 5. static-mana-spending-v1 (Chromatic Orrery, Vizier of the Menagerie, Sunglasses of Urza)
        for (hid, perm, expected) in [
            (
                HANDLER_MANA_ANY_COLOR_V1,
                "mana_any_color",
                StaticManaSpendingSpec::AnyColor,
            ),
            (
                HANDLER_MANA_ANY_TYPE_CREATURE_V1,
                "mana_any_type_creature",
                StaticManaSpendingSpec::AnyTypeCreature,
            ),
            (
                HANDLER_MANA_WHITE_AS_RED_V1,
                "mana_white_as_red",
                StaticManaSpendingSpec::WhiteAsRed,
            ),
        ] {
            let ab = make_action_permission(
                &[CAP_MANA_SPENDING_AS_THOUGH],
                json!({
                    "event": "action.permission",
                    "handler_id": hid,
                    "permission": perm,
                    "schema_version": 1
                }),
            );
            assert_eq!(
                try_lower_w8_action_permission(&ctx_v6, &ab)
                    .expect("static mana spending lowers")
                    .expect("matched"),
                W8ActionPermissionSpec::StaticManaSpending(expected)
            );
            assert!(lower_static_mana_spending_v1(&ctx_v5, &ab).is_err());
        }
        let mismatched_spend = make_action_permission(
            &[CAP_MANA_SPENDING_AS_THOUGH],
            json!({
                "event": "action.permission",
                "handler_id": HANDLER_MANA_ANY_COLOR_V1,
                "permission": "mana_white_as_red",
                "schema_version": 1
            }),
        );
        assert!(lower_static_mana_spending_v1(&ctx_v6, &mismatched_spend).is_err());
    }

    #[test]
    fn to_static_action_permission_converts_all_five_variants() {
        let cases = [
            (
                W8ActionPermissionSpec::PublicHandVisibility(PublicHandVisibilitySpec {
                    scope: HandVisibilityScope::SourceOpponents,
                }),
                StaticActionPermission::PublicHandVisibility {
                    scope: RuntimeHandVisibilityScope::SourceOpponents,
                },
            ),
            (
                W8ActionPermissionSpec::FixedLibrarySearchRule(LibrarySearchRuleSpec {
                    requires_complete_card_program: true,
                    mode: LibrarySearchRuleMode::Top,
                    player_scope: LibrarySearchPlayerScope::Opponents,
                    top_count: Some(4),
                }),
                StaticActionPermission::FixedLibrarySearchRule {
                    requires_complete_card_program: true,
                    mode: RuntimeLibrarySearchRuleMode::Top,
                    player_scope: RuntimeLibrarySearchPlayerScope::Opponents,
                    top_count: Some(4),
                },
            ),
            (
                W8ActionPermissionSpec::ActivateEquipAtInstant(EquipInstantPermissionSpec {}),
                StaticActionPermission::ActivateEquipAtInstant,
            ),
            (
                W8ActionPermissionSpec::TapManaMultiplier(TapManaMultiplierSpec {
                    multiplier: 3,
                    basic_lands_only: true,
                }),
                StaticActionPermission::TapManaMultiplier {
                    multiplier: 3,
                    basic_lands_only: true,
                },
            ),
            (
                W8ActionPermissionSpec::StaticManaSpending(StaticManaSpendingSpec::AnyColor),
                StaticActionPermission::StaticManaSpending(RuntimeStaticManaSpendingSpec {
                    mode: RuntimeStaticManaSpendingMode::AnyColor,
                }),
            ),
        ];
        for (spec, expected) in cases {
            let converted = spec.to_static_action_permission().expect("converts");
            assert_eq!(converted, expected);
            assert!(converted.requires_v6());
        }

        // Invalid specs fail closed before conversion.
        let bad = W8ActionPermissionSpec::TapManaMultiplier(TapManaMultiplierSpec {
            multiplier: 4,
            basic_lands_only: false,
        });
        assert!(bad.to_static_action_permission().is_err());

        // End-to-end helper returns AbilityKind::StaticActionPermission on v6 and rejects v5.
        let record = CardRecord::default();
        let program = sample_program();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let shikari = make_action_permission(
            &[CAP_EQUIP_INSTANT],
            json!({
                "event": "action.permission",
                "handler_id": HANDLER_EQUIP_INSTANT_V1,
                "permission": "activate_equip_at_instant_any_turn",
                "schema_version": 1
            }),
        );
        assert!(matches!(
            try_lower_w8_static_action_permission(&ctx_v6, &shikari)
                .expect("v6 lowers")
                .expect("matched"),
            AbilityKind::StaticActionPermission {
                permission: StaticActionPermission::ActivateEquipAtInstant,
            }
        ));
        assert!(try_lower_w8_static_action_permission(&ctx_v5, &shikari).is_err());
    }
}
