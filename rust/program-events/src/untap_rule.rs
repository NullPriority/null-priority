//! Closed, serde-versioned static untap-step participation rules (CR 502.3).
//!
//! Covers the `participation.untap-step.*.v1` static rule family:
//! - `ProhibitAttached` (`Waterknot`, `Weakstone's Subjugation`)
//! - `ProhibitSource` (`Jasconian Isle`)
//! - `ProhibitQuery` (`Intruder Alarm`, `Meekstone`, `Magnetic Mountain`, `Choke`, `Energy Storm`, `Back to Basics`, `Root Cage`)
//! - `OptionalSource` (`Tawnos's Coffin`)
//! - `AdditionalOtherPlayer` (`Bender's Waterskin`, `Drumbellower`, `Seedborn Muse`, `Ivorytusk Fortress`)
//! - `FixedSelectionLimit` (`Imi Statue`, `Static Orb`, `Winter Orb`)
//! - `Conditional` (`Walking Dream`, `Winter's Rest`)
//! - `ChooseType` (`Storage Matrix`)

use super::{CardType, ObjectPredicate};
use np_game_types::error::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

/// Current schema version for serialized [`UntapStepRule`] descriptors.
pub const UNTAP_STEP_RULE_SCHEMA_VERSION: u16 = 1;

const fn default_schema_version() -> u16 {
    UNTAP_STEP_RULE_SCHEMA_VERSION
}

fn invalid_rule(message: impl Into<String>) -> Error {
    Error::new(ErrorCode::InvalidArtifact, message.into())
}

const fn is_permanent_card_type(card_type: CardType) -> bool {
    !matches!(card_type, CardType::Instant | CardType::Sorcery)
}

/// Which player's untap step an [`UntapStepRule`] participates in.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum UntapTurnRelation {
    /// Applies during the untap step of the affected permanent's controller (CR 502.3).
    #[default]
    SubjectController,
    /// Applies during another player's untap step (e.g. `Seedborn Muse`, `Drumbellower`).
    OtherPlayer,
}

/// Effect class produced by an [`UntapStepRule`].
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum UntapStepEffect {
    /// Prevents matching permanents from untapping during the untap step.
    Prohibit,
    /// Allows the controller to choose whether the source permanent untaps.
    Optional,
    /// Allows matching permanents to untap during another player's untap step.
    Additional,
    /// Limits how many matching permanents untap during the untap step.
    Limit { max: u16 },
    /// Lets the active player choose one card type whose permanents may untap.
    ChooseType,
}

/// Subject permanent(s) governed by an [`UntapStepRule`].
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum UntapSubject {
    /// The rule's own source permanent.
    Source,
    /// The permanent to which the rule's source (Aura/Equipment) is attached.
    AttachedObject {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        filter: Option<ObjectPredicate>,
    },
    /// Permanents matching a closed [`ObjectPredicate`].
    Query { predicate: ObjectPredicate },
}

impl UntapSubject {
    pub fn validate(&self) -> Result<(), Error> {
        match self {
            Self::Source => Ok(()),
            Self::AttachedObject { filter } => {
                if let Some(predicate) = filter {
                    predicate.validate()?;
                }
                Ok(())
            }
            Self::Query { predicate } => predicate.validate(),
        }
    }
}

/// Closed public game-state condition gating [`UntapStepRuleKind::Conditional`].
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum UntapPublicCondition {
    /// True when at least `min_count` matching objects exist (optionally excluding the source).
    MatchingObjectCountAtLeast {
        predicate: ObjectPredicate,
        min_count: u32,
        #[serde(default)]
        exclude_self: bool,
    },
    /// True when at most `max_count` matching objects exist (optionally excluding the source).
    MatchingObjectCountAtMost {
        predicate: ObjectPredicate,
        max_count: u32,
        #[serde(default)]
        exclude_self: bool,
    },
    /// True when the rule's source object satisfies `predicate`.
    SourceMatches { predicate: ObjectPredicate },
    /// True during the attached permanent controller's untap step while they are not monarch.
    SubjectControllerNotMonarch,
}

impl UntapPublicCondition {
    pub fn validate(&self) -> Result<(), Error> {
        match self {
            Self::MatchingObjectCountAtLeast {
                predicate,
                min_count,
                ..
            } => {
                if *min_count == 0 {
                    return Err(invalid_rule(
                        "untap conditional min_count must be at least 1",
                    ));
                }
                predicate.validate()
            }
            Self::MatchingObjectCountAtMost { predicate, .. } => predicate.validate(),
            Self::SourceMatches { predicate } => predicate.validate(),
            Self::SubjectControllerNotMonarch => Ok(()),
        }
    }
}

/// Closed descriptor variants for static untap-step participation rules.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum UntapStepRuleKind {
    /// An enchanted creature cannot become untapped by effects, steps or costs.
    ProhibitAttachedCreatureAlways,
    /// `participation.untap-step.static.v1` — prohibits untapping the attached permanent.
    ProhibitAttached {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        filter: Option<ObjectPredicate>,
        #[serde(default)]
        source_must_be_untapped: bool,
    },
    /// `participation.untap-step.static.v1` — prohibits untapping the rule's source permanent.
    ProhibitSource {
        #[serde(default)]
        source_must_be_untapped: bool,
    },
    /// `participation.untap-step.static.v1` — prohibits untapping permanents matching `predicate`.
    ProhibitQuery {
        predicate: ObjectPredicate,
        #[serde(default)]
        source_must_be_untapped: bool,
    },
    /// `participation.untap-step.optional-source.v1` — allows choosing not to untap the source.
    OptionalSource {
        #[serde(default)]
        source_must_be_untapped: bool,
    },
    /// `participation.untap-step.static.v1` — grants untapping during another player's untap step.
    AdditionalOtherPlayer {
        subject: UntapSubject,
        #[serde(default)]
        source_must_be_untapped: bool,
    },
    /// `participation.untap-step.fixed-selection-limit.v1` — caps how many matching permanents untap.
    FixedSelectionLimit {
        max: u16,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        predicate: Option<ObjectPredicate>,
        #[serde(default)]
        source_must_be_untapped: bool,
    },
    /// `participation.untap-step.conditional.v1` — prohibits untapping while `condition` holds.
    Conditional {
        subject: UntapSubject,
        condition: UntapPublicCondition,
        #[serde(default)]
        source_must_be_untapped: bool,
    },
    /// `participation.untap-step.choose-type.v1` — active player chooses one permanent type to untap.
    ChooseType {
        choices: Vec<CardType>,
        #[serde(default)]
        source_must_be_untapped: bool,
    },
}

/// Serde-versioned static untap-step participation rule descriptor.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct UntapStepRule {
    #[serde(default = "default_schema_version")]
    pub schema_version: u16,
    pub rule: UntapStepRuleKind,
}

impl UntapStepRule {
    /// Wrap a rule kind using the current [`UNTAP_STEP_RULE_SCHEMA_VERSION`].
    pub const fn new(rule: UntapStepRuleKind) -> Self {
        Self {
            schema_version: UNTAP_STEP_RULE_SCHEMA_VERSION,
            rule,
        }
    }

    /// All static untap-step participation rules require artifact schema v6.
    pub const fn requires_v6(&self) -> bool {
        true
    }

    /// Canonical upstream handler identifier for this rule variant.
    pub const fn handler_id(&self) -> &'static str {
        match &self.rule {
            UntapStepRuleKind::ProhibitAttachedCreatureAlways => {
                "ability.static.attached-untap-restraint.v1"
            }
            UntapStepRuleKind::ProhibitAttached { .. }
            | UntapStepRuleKind::ProhibitSource { .. }
            | UntapStepRuleKind::ProhibitQuery { .. }
            | UntapStepRuleKind::AdditionalOtherPlayer { .. } => {
                "participation.untap-step.static.v1"
            }
            UntapStepRuleKind::OptionalSource { .. } => {
                "participation.untap-step.optional-source.v1"
            }
            UntapStepRuleKind::FixedSelectionLimit { .. } => {
                "participation.untap-step.fixed-selection-limit.v1"
            }
            UntapStepRuleKind::Conditional { .. } => "participation.untap-step.conditional.v1",
            UntapStepRuleKind::ChooseType { .. } => "participation.untap-step.choose-type.v1",
        }
    }

    /// Effect class performed during untap-step resolution.
    pub const fn effect(&self) -> UntapStepEffect {
        match &self.rule {
            UntapStepRuleKind::ProhibitAttachedCreatureAlways => UntapStepEffect::Prohibit,
            UntapStepRuleKind::ProhibitAttached { .. }
            | UntapStepRuleKind::ProhibitSource { .. }
            | UntapStepRuleKind::ProhibitQuery { .. }
            | UntapStepRuleKind::Conditional { .. } => UntapStepEffect::Prohibit,
            UntapStepRuleKind::OptionalSource { .. } => UntapStepEffect::Optional,
            UntapStepRuleKind::AdditionalOtherPlayer { .. } => UntapStepEffect::Additional,
            UntapStepRuleKind::FixedSelectionLimit { max, .. } => {
                UntapStepEffect::Limit { max: *max }
            }
            UntapStepRuleKind::ChooseType { .. } => UntapStepEffect::ChooseType,
        }
    }

    /// Turn ownership relation for this rule.
    pub const fn turn_relation(&self) -> UntapTurnRelation {
        match &self.rule {
            UntapStepRuleKind::ProhibitAttachedCreatureAlways => {
                UntapTurnRelation::SubjectController
            }
            UntapStepRuleKind::AdditionalOtherPlayer { .. } => UntapTurnRelation::OtherPlayer,
            UntapStepRuleKind::ProhibitAttached { .. }
            | UntapStepRuleKind::ProhibitSource { .. }
            | UntapStepRuleKind::ProhibitQuery { .. }
            | UntapStepRuleKind::OptionalSource { .. }
            | UntapStepRuleKind::FixedSelectionLimit { .. }
            | UntapStepRuleKind::Conditional { .. }
            | UntapStepRuleKind::ChooseType { .. } => UntapTurnRelation::SubjectController,
        }
    }

    /// Whether the rule's source permanent must be untapped for the rule to apply.
    pub const fn source_must_be_untapped(&self) -> bool {
        match &self.rule {
            UntapStepRuleKind::ProhibitAttachedCreatureAlways => false,
            UntapStepRuleKind::ProhibitAttached {
                source_must_be_untapped,
                ..
            }
            | UntapStepRuleKind::ProhibitSource {
                source_must_be_untapped,
            }
            | UntapStepRuleKind::ProhibitQuery {
                source_must_be_untapped,
                ..
            }
            | UntapStepRuleKind::OptionalSource {
                source_must_be_untapped,
            }
            | UntapStepRuleKind::AdditionalOtherPlayer {
                source_must_be_untapped,
                ..
            }
            | UntapStepRuleKind::FixedSelectionLimit {
                source_must_be_untapped,
                ..
            }
            | UntapStepRuleKind::Conditional {
                source_must_be_untapped,
                ..
            }
            | UntapStepRuleKind::ChooseType {
                source_must_be_untapped,
                ..
            } => *source_must_be_untapped,
        }
    }

    /// Validate schema version and closed variant invariants.
    pub fn validate(&self) -> Result<(), Error> {
        if self.schema_version != UNTAP_STEP_RULE_SCHEMA_VERSION {
            return Err(invalid_rule(format!(
                "unsupported untap step rule schema_version {} (expected {})",
                self.schema_version, UNTAP_STEP_RULE_SCHEMA_VERSION
            )));
        }

        match &self.rule {
            UntapStepRuleKind::ProhibitAttachedCreatureAlways => Ok(()),
            UntapStepRuleKind::ProhibitAttached { filter, .. } => {
                if let Some(predicate) = filter {
                    predicate.validate()?;
                }
                Ok(())
            }
            UntapStepRuleKind::ProhibitSource { .. } | UntapStepRuleKind::OptionalSource { .. } => {
                Ok(())
            }
            UntapStepRuleKind::ProhibitQuery { predicate, .. } => predicate.validate(),
            UntapStepRuleKind::AdditionalOtherPlayer { subject, .. } => subject.validate(),
            UntapStepRuleKind::FixedSelectionLimit { max, predicate, .. } => {
                if *max == 0 {
                    return Err(invalid_rule(
                        "untap fixed selection limit max must be at least 1",
                    ));
                }
                if let Some(pred) = predicate {
                    pred.validate()?;
                }
                Ok(())
            }
            UntapStepRuleKind::Conditional {
                subject,
                condition,
                source_must_be_untapped,
            } => {
                if matches!(subject, UntapSubject::Query { .. }) {
                    return Err(invalid_rule(
                        "conditional untap rule subject must be source or attached_object",
                    ));
                }
                if matches!(condition, UntapPublicCondition::SubjectControllerNotMonarch)
                    && (*source_must_be_untapped
                        || !matches!(subject, UntapSubject::AttachedObject { filter: Some(filter) }
                        if *filter == ObjectPredicate {
                            zones: vec![np_game_types::object::Zone::Battlefield],
                            types_all: vec![super::CardType::Creature],
                            ..ObjectPredicate::default()
                        }))
                {
                    return Err(invalid_rule(
                        "monarch exception requires an attached creature",
                    ));
                }
                subject.validate()?;
                condition.validate()
            }
            UntapStepRuleKind::ChooseType { choices, .. } => {
                if choices.len() < 2 {
                    return Err(invalid_rule(
                        "untap choose_type rule requires at least 2 card types",
                    ));
                }
                for (index, card_type) in choices.iter().enumerate() {
                    if !is_permanent_card_type(*card_type) {
                        return Err(invalid_rule(format!(
                            "untap choose_type choice {card_type:?} is not a permanent card type"
                        )));
                    }
                    if choices[..index].contains(card_type) {
                        return Err(invalid_rule(format!(
                            "duplicate card type {card_type:?} in untap choose_type choices"
                        )));
                    }
                }
                Ok(())
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::ControllerRelation;
    use np_game_types::object::Zone;

    fn creature_predicate() -> ObjectPredicate {
        ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        }
    }

    fn roundtrip(rule: &UntapStepRule) -> UntapStepRule {
        let json = serde_json::to_string(rule).expect("serialize UntapStepRule");
        let parsed: UntapStepRule = serde_json::from_str(&json).expect("deserialize UntapStepRule");
        assert_eq!(&parsed, rule);
        parsed
    }

    #[test]
    fn prohibit_attached_roundtrip_and_validate() {
        let absolute = UntapStepRule::new(UntapStepRuleKind::ProhibitAttachedCreatureAlways);
        assert!(absolute.validate().is_ok());
        assert_eq!(
            absolute.handler_id(),
            "ability.static.attached-untap-restraint.v1"
        );
        roundtrip(&absolute);
        let rule = UntapStepRule::new(UntapStepRuleKind::ProhibitAttached {
            filter: Some(creature_predicate()),
            source_must_be_untapped: false,
        });
        assert!(rule.requires_v6());
        assert_eq!(rule.effect(), UntapStepEffect::Prohibit);
        assert_eq!(rule.turn_relation(), UntapTurnRelation::SubjectController);
        assert_eq!(rule.handler_id(), "participation.untap-step.static.v1");
        assert!(!rule.source_must_be_untapped());
        assert!(rule.validate().is_ok());
        roundtrip(&rule);
    }

    #[test]
    fn prohibit_source_roundtrip_and_validate() {
        let rule = UntapStepRule::new(UntapStepRuleKind::ProhibitSource {
            source_must_be_untapped: false,
        });
        assert!(rule.requires_v6());
        assert_eq!(rule.effect(), UntapStepEffect::Prohibit);
        assert_eq!(rule.turn_relation(), UntapTurnRelation::SubjectController);
        assert!(rule.validate().is_ok());
        roundtrip(&rule);
    }

    #[test]
    fn prohibit_query_roundtrip_and_validate() {
        let rule = UntapStepRule::new(UntapStepRuleKind::ProhibitQuery {
            predicate: creature_predicate(),
            source_must_be_untapped: false,
        });
        assert!(rule.requires_v6());
        assert_eq!(rule.effect(), UntapStepEffect::Prohibit);
        assert_eq!(rule.handler_id(), "participation.untap-step.static.v1");
        assert!(rule.validate().is_ok());
        roundtrip(&rule);
    }

    #[test]
    fn optional_source_roundtrip_and_validate() {
        let rule = UntapStepRule::new(UntapStepRuleKind::OptionalSource {
            source_must_be_untapped: false,
        });
        assert!(rule.requires_v6());
        assert_eq!(rule.effect(), UntapStepEffect::Optional);
        assert_eq!(rule.turn_relation(), UntapTurnRelation::SubjectController);
        assert_eq!(
            rule.handler_id(),
            "participation.untap-step.optional-source.v1"
        );
        assert!(rule.validate().is_ok());
        roundtrip(&rule);
    }

    #[test]
    fn additional_other_player_roundtrip_and_validate() {
        let rule = UntapStepRule::new(UntapStepRuleKind::AdditionalOtherPlayer {
            subject: UntapSubject::Query {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    ..ObjectPredicate::default()
                },
            },
            source_must_be_untapped: false,
        });
        assert!(rule.requires_v6());
        assert_eq!(rule.effect(), UntapStepEffect::Additional);
        assert_eq!(rule.turn_relation(), UntapTurnRelation::OtherPlayer);
        assert_eq!(rule.handler_id(), "participation.untap-step.static.v1");
        assert!(rule.validate().is_ok());
        roundtrip(&rule);
    }

    #[test]
    fn fixed_selection_limit_validates_positive_max() {
        let valid = UntapStepRule::new(UntapStepRuleKind::FixedSelectionLimit {
            max: 2,
            predicate: Some(creature_predicate()),
            source_must_be_untapped: true,
        });
        assert!(valid.requires_v6());
        assert_eq!(valid.effect(), UntapStepEffect::Limit { max: 2 });
        assert!(valid.source_must_be_untapped());
        assert_eq!(
            valid.handler_id(),
            "participation.untap-step.fixed-selection-limit.v1"
        );
        assert!(valid.validate().is_ok());
        roundtrip(&valid);

        let zero = UntapStepRule::new(UntapStepRuleKind::FixedSelectionLimit {
            max: 0,
            predicate: None,
            source_must_be_untapped: false,
        });
        assert!(zero.validate().is_err());
    }

    #[test]
    fn conditional_roundtrip_and_rejects_invalid_shapes() {
        let valid = UntapStepRule::new(UntapStepRuleKind::Conditional {
            subject: UntapSubject::Source,
            condition: UntapPublicCondition::MatchingObjectCountAtLeast {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::Opponent,
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
                min_count: 2,
                exclude_self: false,
            },
            source_must_be_untapped: false,
        });
        assert!(valid.requires_v6());
        assert_eq!(valid.effect(), UntapStepEffect::Prohibit);
        assert_eq!(
            valid.handler_id(),
            "participation.untap-step.conditional.v1"
        );
        assert!(valid.validate().is_ok());
        roundtrip(&valid);

        let bad_subject = UntapStepRule::new(UntapStepRuleKind::Conditional {
            subject: UntapSubject::Query {
                predicate: creature_predicate(),
            },
            condition: UntapPublicCondition::SourceMatches {
                predicate: creature_predicate(),
            },
            source_must_be_untapped: false,
        });
        assert!(bad_subject.validate().is_err());

        let zero_min = UntapStepRule::new(UntapStepRuleKind::Conditional {
            subject: UntapSubject::AttachedObject { filter: None },
            condition: UntapPublicCondition::MatchingObjectCountAtLeast {
                predicate: creature_predicate(),
                min_count: 0,
                exclude_self: true,
            },
            source_must_be_untapped: false,
        });
        assert!(zero_min.validate().is_err());
    }

    #[test]
    fn choose_type_roundtrip_and_validation() {
        let valid = UntapStepRule::new(UntapStepRuleKind::ChooseType {
            choices: vec![CardType::Artifact, CardType::Creature, CardType::Land],
            source_must_be_untapped: true,
        });
        assert!(valid.requires_v6());
        assert_eq!(valid.effect(), UntapStepEffect::ChooseType);
        assert!(valid.source_must_be_untapped());
        assert_eq!(
            valid.handler_id(),
            "participation.untap-step.choose-type.v1"
        );
        assert!(valid.validate().is_ok());
        roundtrip(&valid);

        let too_few = UntapStepRule::new(UntapStepRuleKind::ChooseType {
            choices: vec![CardType::Artifact],
            source_must_be_untapped: false,
        });
        assert!(too_few.validate().is_err());

        let duplicate = UntapStepRule::new(UntapStepRuleKind::ChooseType {
            choices: vec![CardType::Artifact, CardType::Artifact],
            source_must_be_untapped: false,
        });
        assert!(duplicate.validate().is_err());

        let non_permanent = UntapStepRule::new(UntapStepRuleKind::ChooseType {
            choices: vec![CardType::Artifact, CardType::Instant],
            source_must_be_untapped: false,
        });
        assert!(non_permanent.validate().is_err());
    }

    #[test]
    fn rejects_wrong_schema_version_and_unknown_fields() {
        let bad_version = UntapStepRule {
            schema_version: 2,
            rule: UntapStepRuleKind::ProhibitSource {
                source_must_be_untapped: false,
            },
        };
        assert!(bad_version.validate().is_err());

        let unknown_field = serde_json::from_str::<UntapStepRule>(
            r#"{"schema_version":1,"rule":{"kind":"prohibit_source"},"extra":true}"#,
        );
        assert!(unknown_field.is_err());

        // Missing schema_version defaults to UNTAP_STEP_RULE_SCHEMA_VERSION.
        let defaulted =
            serde_json::from_str::<UntapStepRule>(r#"{"rule":{"kind":"prohibit_source"}}"#)
                .expect("default schema_version");
        assert_eq!(defaulted.schema_version, UNTAP_STEP_RULE_SCHEMA_VERSION);
        assert!(defaulted.validate().is_ok());
    }
}
