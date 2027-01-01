//! Closed, serde-versioned scope filter for Tier 2a `create_damage_prevention_shield`
//! effects (e.g., Safe Passage, Druid's Deliverance, Ethereal Haze, Obscuring Haze,
//! Arachnogenesis, Maze of Ith, Radiant Kavu, Moonmist, Haze Frog, Surge of Salvation).
//!
//! Mirror of the Python `quorune.damage_prevention_scope.DamagePreventionScope`
//! contract, keeping symbolic artifact references (`ScopeObjectRef`) separate from
//! runtime `ObjectRef` identities resolved during `effects::prevention` and evaluated
//! against live Layer 1-7 facts in `events::damage`.

use super::ManaColor;
use np_game_types::error::{Error, ErrorCode};
use np_game_types::identity::ObjectRef;
use np_game_types::identity::SeatId;
use serde::{Deserialize, Serialize};

fn invalid_scope(detail: &'static str) -> Error {
    Error::new(ErrorCode::InvalidArtifact, detail)
}

/// Controller relationship between the shield's controller and a damage source or recipient.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ScopeControllerRelation {
    #[default]
    Any,
    SourceController,
    Opponent,
}

impl ScopeControllerRelation {
    pub const fn is_any(&self) -> bool {
        matches!(self, Self::Any)
    }

    pub const fn matches(self, scope_controller: SeatId, entity_controller: SeatId) -> bool {
        match self {
            Self::Any => true,
            Self::SourceController => entity_controller.0 == scope_controller.0,
            Self::Opponent => entity_controller.0 != scope_controller.0,
        }
    }
}

/// Recipient kind filter for a damage prevention scope.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ScopeTargetKind {
    Player,
    Permanent,
}

/// Symbolic object reference stored in an immutable artifact `DamagePreventionScope`.
///
/// Resolved to a concrete `ObjectRef` (incarnation-pinned) when the shield is registered.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum ScopeObjectRef {
    /// `$source` — the spell/ability source object.
    Source,
    /// `$target.<slot>` — a bound target object at the given target slot index.
    Target { slot: u8 },
}

/// Concrete `ObjectRef` bindings resolved from a scope's symbolic `ScopeObjectRef` fields
/// at shield registration time.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(default, deny_unknown_fields)]
pub struct ResolvedScopeRefs {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub source_ref: Option<ObjectRef>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub target_ref: Option<ObjectRef>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub excluded_source_ref: Option<ObjectRef>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub excluded_target_ref: Option<ObjectRef>,
}

/// Live Layer 1-7 damage event facts supplied to `DamagePreventionScope::matches`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PreventionScopeContext<'a> {
    pub scope_controller: SeatId,
    pub resolved_refs: ResolvedScopeRefs,
    pub source_object: Option<ObjectRef>,
    pub source_controller: SeatId,
    pub source_characteristics: &'a [&'a str],
    pub source_colors: &'a [ManaColor],
    pub source_power: Option<i32>,
    pub target_kind: ScopeTargetKind,
    pub target_object: Option<ObjectRef>,
    pub target_controller: SeatId,
    pub target_characteristics: &'a [&'a str],
    pub target_colors: &'a [ManaColor],
}

/// Closed, canonical Tier 2a damage prevention scope filter.
///
/// Requires artifact schema version 6+. All list fields must be strictly sorted and
/// deduplicated; characteristic tokens must be non-empty lowercase ASCII strings.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(default, deny_unknown_fields)]
pub struct DamagePreventionScope {
    #[serde(skip_serializing_if = "ScopeControllerRelation::is_any")]
    pub source_controller_relation: ScopeControllerRelation,
    #[serde(skip_serializing_if = "ScopeControllerRelation::is_any")]
    pub target_controller_relation: ScopeControllerRelation,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub target_kinds: Vec<ScopeTargetKind>,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub source_characteristics_all: Vec<String>,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub source_characteristics_any: Vec<String>,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub source_characteristics_none: Vec<String>,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub source_colors_any: Vec<ManaColor>,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub source_colors_none: Vec<ManaColor>,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub target_characteristics_all: Vec<String>,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub target_characteristics_any: Vec<String>,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub target_characteristics_none: Vec<String>,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub target_colors_any: Vec<ManaColor>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub source_ref: Option<ScopeObjectRef>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub target_ref: Option<ScopeObjectRef>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub excluded_source_ref: Option<ScopeObjectRef>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub excluded_target_ref: Option<ScopeObjectRef>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub source_power_max: Option<i32>,
}

fn validate_canonical_tokens(values: &[String], detail: &'static str) -> Result<(), Error> {
    for value in values {
        if value.is_empty()
            || value.trim() != value
            || !value
                .bytes()
                .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'_' || b == b'-')
        {
            return Err(invalid_scope(detail));
        }
    }
    if values.windows(2).any(|pair| pair[0] >= pair[1]) {
        return Err(invalid_scope(detail));
    }
    Ok(())
}

fn validate_canonical_colors(colors: &[ManaColor], detail: &'static str) -> Result<(), Error> {
    if colors.contains(&ManaColor::Colorless) {
        return Err(invalid_scope(
            "damage prevention scope color filter must use WUBRG colors only",
        ));
    }
    if colors.windows(2).any(|pair| pair[0] >= pair[1]) {
        return Err(invalid_scope(detail));
    }
    Ok(())
}

fn validate_canonical_target_kinds(kinds: &[ScopeTargetKind]) -> Result<(), Error> {
    if kinds.windows(2).any(|pair| pair[0] >= pair[1]) {
        return Err(invalid_scope(
            "damage prevention scope target_kinds must be strictly sorted and unique",
        ));
    }
    Ok(())
}

fn has_characteristic(actual: &[&str], expected: &str) -> bool {
    actual.iter().any(|item| *item == expected)
}

fn matches_characteristics(
    actual: &[&str],
    all: &[String],
    any: &[String],
    none: &[String],
) -> bool {
    if !all
        .iter()
        .all(|required| has_characteristic(actual, required))
    {
        return false;
    }
    if !any.is_empty()
        && !any
            .iter()
            .any(|candidate| has_characteristic(actual, candidate))
    {
        return false;
    }
    if none
        .iter()
        .any(|excluded| has_characteristic(actual, excluded))
    {
        return false;
    }
    true
}

impl DamagePreventionScope {
    /// Match damage from the resolving ability's exact source incarnation.
    pub fn only_source() -> Self {
        Self {
            source_ref: Some(ScopeObjectRef::Source),
            ..Self::default()
        }
    }

    /// All `DamagePreventionScope` filters require artifact schema version 6+.
    pub const fn requires_v6(&self) -> bool {
        true
    }

    /// Returns `true` when no scope constraint is set (equivalent to unscoped).
    pub fn is_empty(&self) -> bool {
        self.source_controller_relation.is_any()
            && self.target_controller_relation.is_any()
            && self.target_kinds.is_empty()
            && self.source_characteristics_all.is_empty()
            && self.source_characteristics_any.is_empty()
            && self.source_characteristics_none.is_empty()
            && self.source_colors_any.is_empty()
            && self.source_colors_none.is_empty()
            && self.target_characteristics_all.is_empty()
            && self.target_characteristics_any.is_empty()
            && self.target_characteristics_none.is_empty()
            && self.target_colors_any.is_empty()
            && self.source_ref.is_none()
            && self.target_ref.is_none()
            && self.excluded_source_ref.is_none()
            && self.excluded_target_ref.is_none()
            && self.source_power_max.is_none()
    }

    /// Returns the first referenced target slot, if any symbolic ref points at `$target.<slot>`.
    pub fn target_slot(&self) -> Option<usize> {
        [
            self.source_ref,
            self.target_ref,
            self.excluded_source_ref,
            self.excluded_target_ref,
        ]
        .into_iter()
        .flatten()
        .find_map(|reference| match reference {
            ScopeObjectRef::Source => None,
            ScopeObjectRef::Target { slot } => Some(usize::from(slot)),
        })
    }

    /// Validates canonical sorting, uniqueness, closed color domain, non-negative power bound,
    /// and absence of contradictory identity predicates.
    pub fn validate(&self) -> Result<(), Error> {
        validate_canonical_target_kinds(&self.target_kinds)?;
        validate_canonical_tokens(
            &self.source_characteristics_all,
            "damage prevention scope source_characteristics_all must be canonical lowercase tokens",
        )?;
        validate_canonical_tokens(
            &self.source_characteristics_any,
            "damage prevention scope source_characteristics_any must be canonical lowercase tokens",
        )?;
        validate_canonical_tokens(
            &self.source_characteristics_none,
            "damage prevention scope source_characteristics_none must be canonical lowercase tokens",
        )?;
        validate_canonical_tokens(
            &self.target_characteristics_all,
            "damage prevention scope target_characteristics_all must be canonical lowercase tokens",
        )?;
        validate_canonical_tokens(
            &self.target_characteristics_any,
            "damage prevention scope target_characteristics_any must be canonical lowercase tokens",
        )?;
        validate_canonical_tokens(
            &self.target_characteristics_none,
            "damage prevention scope target_characteristics_none must be canonical lowercase tokens",
        )?;
        validate_canonical_colors(
            &self.source_colors_any,
            "damage prevention scope source_colors_any must be strictly sorted and unique",
        )?;
        validate_canonical_colors(
            &self.source_colors_none,
            "damage prevention scope source_colors_none must be strictly sorted and unique",
        )?;
        validate_canonical_colors(
            &self.target_colors_any,
            "damage prevention scope target_colors_any must be strictly sorted and unique",
        )?;
        if self.source_ref.is_some() && self.excluded_source_ref.is_some() {
            return Err(invalid_scope(
                "damage prevention scope source identity predicates conflict",
            ));
        }
        if self.target_ref.is_some() && self.excluded_target_ref.is_some() {
            return Err(invalid_scope(
                "damage prevention scope target identity predicates conflict",
            ));
        }
        if self.source_power_max.is_some_and(|max| max < 0) {
            return Err(invalid_scope(
                "damage prevention scope source_power_max must be nonnegative",
            ));
        }
        Ok(())
    }

    /// Evaluates this scope against live Layer 1-7 source/target facts and resolved
    /// incarnation-pinned `ObjectRef` bindings.
    pub fn matches(&self, ctx: &PreventionScopeContext<'_>) -> bool {
        if !self
            .source_controller_relation
            .matches(ctx.scope_controller, ctx.source_controller)
        {
            return false;
        }
        if !self
            .target_controller_relation
            .matches(ctx.scope_controller, ctx.target_controller)
        {
            return false;
        }
        if !self.target_kinds.is_empty() && !self.target_kinds.contains(&ctx.target_kind) {
            return false;
        }
        if self.source_ref.is_some()
            && (ctx.resolved_refs.source_ref.is_none()
                || ctx.source_object != ctx.resolved_refs.source_ref)
        {
            return false;
        }
        if self.excluded_source_ref.is_some()
            && ctx.resolved_refs.excluded_source_ref.is_some()
            && ctx.source_object == ctx.resolved_refs.excluded_source_ref
        {
            return false;
        }
        if self.target_ref.is_some()
            && (ctx.resolved_refs.target_ref.is_none()
                || ctx.target_object != ctx.resolved_refs.target_ref)
        {
            return false;
        }
        if self.excluded_target_ref.is_some()
            && ctx.resolved_refs.excluded_target_ref.is_some()
            && ctx.target_object == ctx.resolved_refs.excluded_target_ref
        {
            return false;
        }
        if !matches_characteristics(
            ctx.source_characteristics,
            &self.source_characteristics_all,
            &self.source_characteristics_any,
            &self.source_characteristics_none,
        ) {
            return false;
        }
        if !matches_characteristics(
            ctx.target_characteristics,
            &self.target_characteristics_all,
            &self.target_characteristics_any,
            &self.target_characteristics_none,
        ) {
            return false;
        }
        if !self.source_colors_any.is_empty()
            && !self
                .source_colors_any
                .iter()
                .any(|color| ctx.source_colors.contains(color))
        {
            return false;
        }
        if self
            .source_colors_none
            .iter()
            .any(|color| ctx.source_colors.contains(color))
        {
            return false;
        }
        if !self.target_colors_any.is_empty()
            && !self
                .target_colors_any
                .iter()
                .any(|color| ctx.target_colors.contains(color))
        {
            return false;
        }
        if let Some(max_power) = self.source_power_max {
            let Some(power) = ctx.source_power else {
                return false;
            };
            if power > max_power {
                return false;
            }
        }
        true
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_game_types::identity::ObjectId;

    const CASTER: SeatId = SeatId(0);
    const OPPONENT: SeatId = SeatId(1);
    const OBJ_A: ObjectRef = ObjectRef {
        id: ObjectId(10),
        incarnation: 1,
    };
    const OBJ_B: ObjectRef = ObjectRef {
        id: ObjectId(20),
        incarnation: 1,
    };

    fn base_ctx<'a>(
        source_characteristics: &'a [&'a str],
        source_colors: &'a [ManaColor],
        target_characteristics: &'a [&'a str],
        target_colors: &'a [ManaColor],
    ) -> PreventionScopeContext<'a> {
        PreventionScopeContext {
            scope_controller: CASTER,
            resolved_refs: ResolvedScopeRefs::default(),
            source_object: Some(OBJ_A),
            source_controller: OPPONENT,
            source_characteristics,
            source_colors,
            source_power: Some(3),
            target_kind: ScopeTargetKind::Permanent,
            target_object: Some(OBJ_B),
            target_controller: CASTER,
            target_characteristics,
            target_colors,
        }
    }

    #[test]
    fn default_scope_is_empty_valid_and_requires_v6() {
        let scope = DamagePreventionScope::default();
        assert!(scope.is_empty());
        assert!(scope.requires_v6());
        assert_eq!(scope.target_slot(), None);
        assert!(scope.validate().is_ok());

        let json = serde_json::to_string(&scope).unwrap();
        assert_eq!(json, "{}");
        let roundtrip: DamagePreventionScope = serde_json::from_str(&json).unwrap();
        assert_eq!(roundtrip, scope);
    }

    #[test]
    fn safe_passage_and_druids_deliverance_match() {
        let safe_passage_creatures = DamagePreventionScope {
            target_controller_relation: ScopeControllerRelation::SourceController,
            target_kinds: vec![ScopeTargetKind::Permanent],
            target_characteristics_all: vec!["creature".into()],
            ..DamagePreventionScope::default()
        };
        assert!(safe_passage_creatures.validate().is_ok());

        let own_creature = base_ctx(&["creature"], &[], &["creature"], &[]);
        assert!(safe_passage_creatures.matches(&own_creature));

        let mut opp_creature = own_creature;
        opp_creature.target_controller = OPPONENT;
        assert!(!safe_passage_creatures.matches(&opp_creature));

        let mut own_player = own_creature;
        own_player.target_kind = ScopeTargetKind::Player;
        own_player.target_object = None;
        own_player.target_characteristics = &[];
        assert!(!safe_passage_creatures.matches(&own_player));

        let druids_deliverance = DamagePreventionScope {
            target_controller_relation: ScopeControllerRelation::SourceController,
            target_kinds: vec![ScopeTargetKind::Player],
            ..DamagePreventionScope::default()
        };
        assert!(druids_deliverance.validate().is_ok());
        assert!(druids_deliverance.matches(&own_player));
        assert!(!druids_deliverance.matches(&own_creature));
    }

    #[test]
    fn obscuring_haze_arachnogenesis_and_moonmist_match() {
        let obscuring_haze = DamagePreventionScope {
            source_controller_relation: ScopeControllerRelation::Opponent,
            source_characteristics_all: vec!["creature".into()],
            ..DamagePreventionScope::default()
        };
        assert!(obscuring_haze.validate().is_ok());
        let opp_spider = base_ctx(&["creature", "spider"], &[ManaColor::Green], &[], &[]);
        assert!(obscuring_haze.matches(&opp_spider));
        let mut own_spider = opp_spider;
        own_spider.source_controller = CASTER;
        assert!(!obscuring_haze.matches(&own_spider));

        let arachnogenesis = DamagePreventionScope {
            source_characteristics_all: vec!["creature".into()],
            source_characteristics_none: vec!["spider".into()],
            ..DamagePreventionScope::default()
        };
        assert!(arachnogenesis.validate().is_ok());
        assert!(!arachnogenesis.matches(&opp_spider));
        let opp_goblin = base_ctx(&["creature", "goblin"], &[ManaColor::Red], &[], &[]);
        assert!(arachnogenesis.matches(&opp_goblin));

        let moonmist = DamagePreventionScope {
            source_characteristics_all: vec!["creature".into()],
            source_characteristics_none: vec!["werewolf".into(), "wolf".into()],
            ..DamagePreventionScope::default()
        };
        assert!(moonmist.validate().is_ok());
        let opp_wolf = base_ctx(&["creature", "wolf"], &[ManaColor::Green], &[], &[]);
        assert!(!moonmist.matches(&opp_wolf));
        assert!(moonmist.matches(&opp_goblin));
    }

    #[test]
    fn radiant_kavu_and_surge_of_salvation_color_filters() {
        let radiant_kavu = DamagePreventionScope {
            source_characteristics_all: vec!["creature".into()],
            source_colors_any: vec![ManaColor::Blue, ManaColor::Black],
            ..DamagePreventionScope::default()
        };
        assert!(radiant_kavu.validate().is_ok());
        let blue_creature = base_ctx(&["creature"], &[ManaColor::Blue], &[], &[]);
        let red_creature = base_ctx(&["creature"], &[ManaColor::Red], &[], &[]);
        assert!(radiant_kavu.matches(&blue_creature));
        assert!(!radiant_kavu.matches(&red_creature));

        let surge = DamagePreventionScope {
            source_colors_any: vec![ManaColor::Black, ManaColor::Red],
            target_controller_relation: ScopeControllerRelation::SourceController,
            target_kinds: vec![ScopeTargetKind::Permanent],
            target_characteristics_all: vec!["creature".into()],
            ..DamagePreventionScope::default()
        };
        assert!(surge.validate().is_ok());
        let br_to_own_creature = base_ctx(&["creature"], &[ManaColor::Red], &["creature"], &[]);
        assert!(surge.matches(&br_to_own_creature));
        let g_to_own_creature = base_ctx(&["creature"], &[ManaColor::Green], &["creature"], &[]);
        assert!(!surge.matches(&g_to_own_creature));
    }

    #[test]
    fn maze_of_ith_and_haze_frog_identity_refs() {
        let maze_as_source = DamagePreventionScope {
            source_ref: Some(ScopeObjectRef::Target { slot: 0 }),
            ..DamagePreventionScope::default()
        };
        assert!(maze_as_source.validate().is_ok());
        assert_eq!(maze_as_source.target_slot(), Some(0));

        let mut ctx = base_ctx(&["creature"], &[], &["creature"], &[]);
        ctx.resolved_refs.source_ref = Some(OBJ_A);
        assert!(maze_as_source.matches(&ctx));
        ctx.source_object = Some(OBJ_B);
        assert!(!maze_as_source.matches(&ctx));

        // Incarnation mismatch must fail closed (CR 400.7c).
        ctx.source_object = Some(ObjectRef {
            id: OBJ_A.id,
            incarnation: OBJ_A.incarnation + 1,
        });
        assert!(!maze_as_source.matches(&ctx));

        let haze_frog = DamagePreventionScope {
            excluded_source_ref: Some(ScopeObjectRef::Source),
            source_characteristics_all: vec!["creature".into()],
            ..DamagePreventionScope::default()
        };
        assert!(haze_frog.validate().is_ok());
        let mut frog_ctx = base_ctx(&["creature"], &[ManaColor::Green], &[], &[]);
        frog_ctx.resolved_refs.excluded_source_ref = Some(OBJ_A);
        assert!(!haze_frog.matches(&frog_ctx));
        frog_ctx.source_object = Some(OBJ_B);
        assert!(haze_frog.matches(&frog_ctx));
    }

    #[test]
    fn source_power_max_and_validation_rejections() {
        let power_capped = DamagePreventionScope {
            source_characteristics_all: vec!["creature".into()],
            source_power_max: Some(3),
            ..DamagePreventionScope::default()
        };
        assert!(power_capped.validate().is_ok());
        let mut ctx = base_ctx(&["creature"], &[], &[], &[]);
        assert!(power_capped.matches(&ctx));
        ctx.source_power = Some(4);
        assert!(!power_capped.matches(&ctx));
        ctx.source_power = None;
        assert!(!power_capped.matches(&ctx));

        assert!(
            DamagePreventionScope {
                source_ref: Some(ScopeObjectRef::Source),
                excluded_source_ref: Some(ScopeObjectRef::Target { slot: 0 }),
                ..DamagePreventionScope::default()
            }
            .validate()
            .is_err()
        );
        assert!(
            DamagePreventionScope {
                target_ref: Some(ScopeObjectRef::Source),
                excluded_target_ref: Some(ScopeObjectRef::Source),
                ..DamagePreventionScope::default()
            }
            .validate()
            .is_err()
        );
        assert!(
            DamagePreventionScope {
                source_colors_any: vec![ManaColor::Colorless],
                ..DamagePreventionScope::default()
            }
            .validate()
            .is_err()
        );
        assert!(
            DamagePreventionScope {
                source_colors_any: vec![ManaColor::Red, ManaColor::White],
                ..DamagePreventionScope::default()
            }
            .validate()
            .is_err()
        );
        assert!(
            DamagePreventionScope {
                source_characteristics_all: vec!["wolf".into(), "creature".into()],
                ..DamagePreventionScope::default()
            }
            .validate()
            .is_err()
        );
        assert!(
            DamagePreventionScope {
                source_characteristics_all: vec!["Creature".into()],
                ..DamagePreventionScope::default()
            }
            .validate()
            .is_err()
        );
        assert!(
            DamagePreventionScope {
                target_kinds: vec![ScopeTargetKind::Permanent, ScopeTargetKind::Player],
                ..DamagePreventionScope::default()
            }
            .validate()
            .is_err()
        );
        assert!(
            DamagePreventionScope {
                source_power_max: Some(-1),
                ..DamagePreventionScope::default()
            }
            .validate()
            .is_err()
        );
    }

    #[test]
    fn serde_rejects_unknown_fields_and_roundtrips() {
        let scope = DamagePreventionScope {
            source_controller_relation: ScopeControllerRelation::Opponent,
            target_controller_relation: ScopeControllerRelation::SourceController,
            target_kinds: vec![ScopeTargetKind::Player, ScopeTargetKind::Permanent],
            source_characteristics_all: vec!["creature".into()],
            source_characteristics_none: vec!["spider".into()],
            source_colors_any: vec![ManaColor::Black, ManaColor::Red],
            source_ref: Some(ScopeObjectRef::Target { slot: 0 }),
            source_power_max: Some(2),
            ..DamagePreventionScope::default()
        };
        let json = serde_json::to_value(&scope).unwrap();
        let decoded: DamagePreventionScope = serde_json::from_value(json).unwrap();
        assert_eq!(decoded, scope);

        let unknown = serde_json::json!({"unexpected_key": true});
        assert!(serde_json::from_value::<DamagePreventionScope>(unknown).is_err());
    }
}
