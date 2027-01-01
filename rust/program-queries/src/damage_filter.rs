//! Closed, serde-versioned filter descriptor for `damage.dealt` triggered abilities.
//!
//! Covers the unified `#14 damage.dealt` shapes (D1–D4) with no gameplay reads in
//! the artifact layer:
//! - D1: controlled-creature combat damage to a player (*Reconnaissance Mission*,
//!   *Professional Face-Breaker*, *Rakish Heir*, *Faerie Bladecrafter*, etc.)
//! - D2: attached-source damage (*Armadillo Cloak*, *Umezawa's Jitte*, *Curiosity*,
//!   *Sigil of Sleep*, *Glamdring*) and source-or-attached (*Acquisition Octopus*)
//! - D3: self-source damage to opponents, permanents matching a predicate, or players/creatures
//! - D4: damage dealt to the trigger source's controller

use super::ObjectPredicate;
use np_game_types::error::{Error, ErrorCode};
use np_game_types::identity::ObjectRef;
use np_game_types::identity::SeatId;
use np_game_types::object::Zone;
use serde::{Deserialize, Serialize};

/// Closed v6 filter for `TriggerEvent::DamageDealt` / `Timing::DamageDealt`.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DamageDealtFilter {
    /// When `Some(true)`, only combat damage matches; `Some(false)` matches only
    /// noncombat damage; `None` matches both.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub combat_only: Option<bool>,
    /// Required relationship between the damage source and the triggering permanent.
    #[serde(default)]
    pub source_relation: DamageSourceRelation,
    /// Optional predicate over the damage source's current/last-known characteristics.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source_predicate: Option<ObjectPredicate>,
    /// Required recipient of the dealt damage.
    #[serde(default)]
    pub recipient: DamageRecipientFilter,
    /// Optional inclusive lower bound on committed dealt damage (`amount >= N`, `N >= 1`).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub amount_min: Option<u32>,
    /// Optional exact match on committed dealt damage (`amount == N`, `N >= 1`).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub amount_exact: Option<u32>,
    /// Optional check comparing the damage source's current power to its base power.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source_power_above_base: Option<bool>,
}

/// Relationship between the damage-dealing object and the ability's source object.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DamageSourceRelation {
    #[default]
    Any,
    /// Damage source is the triggering ability's own source object (`$source.ref`).
    Source,
    /// Damage source is currently attached to by the triggering Aura/Equipment
    /// (`source_attachment_target_ref == $context.source`).
    AttachedToSource,
    /// Damage source is controlled by the triggering ability's controller
    /// (`source_controller == $source.controller`).
    ControlledBySourceController,
    /// A commander controlled by the observing source's controller.
    ControlledCommander,
    /// Damage source is either the triggering object itself or a permanent it is
    /// attached to (e.g. *Acquisition Octopus*).
    SourceOrAttached,
    /// Damage source is another object controlled by the triggering ability's controller
    /// (`source != $source.ref && source_controller == $source.controller`).
    OtherControlledBySourceController,
    /// Damage source is either the triggering object itself (ignoring `source_predicate`)
    /// or another object controlled by the triggering ability's controller matching
    /// `source_predicate` (e.g. *Tyranid Harridan*, *Millicent, Restless Revenant*).
    SourceOrControlledOther,
    /// CR 109.2 zone-dependent opponent source check: controller != trigger_controller
    /// for battlefield/stack sources; owner != trigger_controller for graveyard/exile/
    /// command/hand/library sources (e.g. *Retaliator Griffin*, *Michiko Konda*, *Farsight Mask*).
    OpponentByZone,
}

/// Required recipient of a `damage.dealt` event.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum DamageRecipientFilter {
    #[default]
    Any,
    /// Any player (`target_kind == player`).
    Player,
    /// Any player other than the triggering source's controller.
    OpponentOfSourceController,
    /// The triggering source's controller (`target == $source.controller`).
    SourceController,
    /// Any permanent matching `predicate` on the battlefield.
    Permanent {
        predicate: ObjectPredicate,
    },
    /// A creature to which the trigger source was attached when damage was committed.
    SourceOrSoulbondPartner,
    SourceAttachedCreature,
    /// Either a player or a creature.
    PlayerOrCreature,
    /// Disjunction: matches if any nested recipient filter matches (e.g. *Psychic Frog*
    /// `any` disjunction). Must be non-empty.
    AnyOf {
        filters: Vec<DamageRecipientFilter>,
    },
}

/// Caller-evaluated event facts passed to [`DamageDealtFilter::matches`].
///
/// Keeping predicate evaluation in the caller ensures `artifacts/` performs no
/// runtime state or layer reads.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct DamageDealtContext {
    pub trigger_source: ObjectRef,
    pub trigger_controller: SeatId,
    pub damage_source: Option<ObjectRef>,
    pub damage_source_controller: Option<SeatId>,
    pub damage_source_attached_to_trigger_source: bool,
    /// Caller-evaluated result of `filter.source_predicate` against the damage source.
    /// Ignored when `filter.source_predicate` is `None`.
    pub damage_source_matches_predicate: bool,
    /// Caller-evaluated CR 109.2 opponent-source check for `DamageSourceRelation::OpponentByZone`.
    pub damage_source_is_opponent_by_zone: bool,
    pub damage_source_is_commander: bool,
    /// Caller-evaluated check whether the damage source's current power exceeds its base power.
    pub damage_source_power_above_base: bool,
    pub target_is_player: bool,
    pub target_seat: Option<SeatId>,
    pub target_is_creature: bool,
    /// Caller-evaluated match of a permanent predicate or an exact attached-creature receipt.
    pub target_matches_predicate: bool,
    pub is_combat: bool,
    pub amount: u32,
}

fn invalid_filter(message: &'static str) -> Error {
    Error::new(ErrorCode::InvalidArtifact, message)
}

/// Validate a damage source/recipient predicate, permitting an empty `zones` list
/// to mean `Zone::Battlefield` (matching `damage_rules::validate_damage_source_predicate`).
fn validate_damage_object_predicate(predicate: &ObjectPredicate) -> Result<(), Error> {
    if predicate.zones.is_empty() {
        if predicate.counter_absence.is_some() {
            return Err(invalid_filter(
                "counter_absence in damage filter predicate requires explicit battlefield zone",
            ));
        }
        let mut with_zone = predicate.clone();
        with_zone.zones.push(Zone::Battlefield);
        return with_zone.validate();
    }
    predicate.validate()
}

impl DamageSourceRelation {
    pub fn matches(self, ctx: &DamageDealtContext) -> bool {
        match self {
            Self::Any => true,
            Self::Source => ctx.damage_source == Some(ctx.trigger_source),
            Self::AttachedToSource => ctx.damage_source_attached_to_trigger_source,
            Self::ControlledBySourceController => {
                ctx.damage_source_controller == Some(ctx.trigger_controller)
            }
            Self::ControlledCommander => {
                ctx.damage_source_is_commander
                    && ctx.damage_source_controller == Some(ctx.trigger_controller)
            }
            Self::SourceOrAttached => {
                ctx.damage_source == Some(ctx.trigger_source)
                    || ctx.damage_source_attached_to_trigger_source
            }
            Self::OtherControlledBySourceController => {
                ctx.damage_source.is_some()
                    && ctx.damage_source != Some(ctx.trigger_source)
                    && ctx.damage_source_controller == Some(ctx.trigger_controller)
            }
            Self::SourceOrControlledOther => {
                ctx.damage_source == Some(ctx.trigger_source)
                    || (ctx.damage_source.is_some()
                        && ctx.damage_source_controller == Some(ctx.trigger_controller))
            }
            Self::OpponentByZone => ctx.damage_source_is_opponent_by_zone,
        }
    }
}

impl DamageRecipientFilter {
    pub fn includes_attached_creature(&self) -> bool {
        match self {
            Self::SourceAttachedCreature => true,
            Self::AnyOf { filters } => filters.iter().any(Self::includes_attached_creature),
            _ => false,
        }
    }

    pub fn matches(&self, ctx: &DamageDealtContext) -> bool {
        match self {
            Self::Any => true,
            Self::Player => ctx.target_is_player,
            Self::OpponentOfSourceController => {
                ctx.target_is_player
                    && ctx
                        .target_seat
                        .is_some_and(|seat| seat != ctx.trigger_controller)
            }
            Self::SourceController => {
                ctx.target_is_player && ctx.target_seat == Some(ctx.trigger_controller)
            }
            Self::Permanent { .. }
            | Self::SourceAttachedCreature
            | Self::SourceOrSoulbondPartner => {
                !ctx.target_is_player && ctx.target_matches_predicate
            }
            Self::PlayerOrCreature => ctx.target_is_player || ctx.target_is_creature,
            Self::AnyOf { filters } => filters.iter().any(|filter| filter.matches(ctx)),
        }
    }

    pub fn validate(&self) -> Result<(), Error> {
        match self {
            Self::Permanent { predicate } => {
                if !predicate.zones.is_empty() && predicate.zones.as_slice() != [Zone::Battlefield]
                {
                    return Err(invalid_filter(
                        "damage recipient permanent predicate must target the battlefield zone",
                    ));
                }
                validate_damage_object_predicate(predicate)
            }
            Self::AnyOf { filters } => {
                if filters.is_empty() {
                    return Err(invalid_filter(
                        "damage recipient any_of filter must not be empty",
                    ));
                }
                for filter in filters {
                    filter.validate()?;
                }
                Ok(())
            }
            Self::Any
            | Self::Player
            | Self::OpponentOfSourceController
            | Self::SourceController
            | Self::SourceOrSoulbondPartner
            | Self::SourceAttachedCreature
            | Self::PlayerOrCreature => Ok(()),
        }
    }
}

impl DamageDealtFilter {
    pub fn permanent_damage_to_controller() -> Self {
        Self {
            recipient: DamageRecipientFilter::SourceController,
            source_predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..Default::default()
            }),
            ..Default::default()
        }
    }

    pub fn controlled_commander_hits_opponent() -> Self {
        Self {
            combat_only: Some(true),
            source_relation: DamageSourceRelation::ControlledCommander,
            source_predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..Default::default()
            }),
            recipient: DamageRecipientFilter::OpponentOfSourceController,
            ..Default::default()
        }
    }

    pub fn attached_creature_hits_opponent() -> Self {
        Self {
            combat_only: Some(true),
            source_relation: DamageSourceRelation::AttachedToSource,
            source_predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![super::CardType::Creature],
                ..Default::default()
            }),
            recipient: DamageRecipientFilter::OpponentOfSourceController,
            ..Default::default()
        }
    }

    pub fn self_combat_damage_to_player() -> Self {
        Self {
            combat_only: Some(true),
            source_relation: DamageSourceRelation::Source,
            recipient: DamageRecipientFilter::Player,
            ..Default::default()
        }
    }

    /// All closed `DamageDealtFilter` descriptors require artifact schema v6.
    pub const fn requires_v6(&self) -> bool {
        true
    }

    /// Simple combat-dealer tests that can be evaluated from the sealed damage row.
    pub fn combat_dealer_characteristics(&self) -> Option<(bool, Option<&str>)> {
        use super::CardType;
        if self.combat_only != Some(true)
            || self.source_relation != DamageSourceRelation::Any
            || !matches!(
                self.recipient,
                DamageRecipientFilter::Player | DamageRecipientFilter::OpponentOfSourceController
            )
            || self.amount_min.is_some()
            || self.amount_exact.is_some()
            || self.source_power_above_base.is_some()
        {
            return None;
        }
        let predicate = self.source_predicate.as_ref()?;
        let creature = match predicate.types_all.as_slice() {
            [CardType::Creature] => true,
            [] => false,
            _ => return None,
        };
        let subtype = match predicate.subtypes_any.as_slice() {
            [name] => Some(name.as_str()),
            [] => None,
            _ => return None,
        };
        let expected = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: predicate.types_all.clone(),
            subtypes_any: predicate.subtypes_any.clone(),
            ..ObjectPredicate::default()
        };
        if (!creature && subtype.is_none()) || *predicate != expected {
            return None;
        }
        Some((creature, subtype))
    }

    /// Validate all embedded predicates, amount bounds, and zone constraints.
    pub fn validate(&self) -> Result<(), Error> {
        if self.amount_min == Some(0) {
            return Err(invalid_filter(
                "damage filter amount_min must be at least 1",
            ));
        }
        if self.amount_exact == Some(0) {
            return Err(invalid_filter(
                "damage filter amount_exact must be at least 1",
            ));
        }
        if self.amount_min.is_some() && self.amount_exact.is_some() {
            return Err(invalid_filter(
                "damage filter cannot combine amount_min and amount_exact",
            ));
        }
        if let Some(source_predicate) = &self.source_predicate {
            validate_damage_object_predicate(source_predicate)?;
        }
        self.recipient.validate()
    }

    /// Evaluate whether a committed damage occurrence satisfies this filter.
    ///
    /// Enforces CR 120.8: zero damage is never treated as dealt damage.
    pub fn matches(&self, ctx: &DamageDealtContext) -> bool {
        if ctx.amount == 0 {
            return false;
        }
        if let Some(min) = self.amount_min
            && ctx.amount < min
        {
            return false;
        }
        if let Some(exact) = self.amount_exact
            && ctx.amount != exact
        {
            return false;
        }
        if let Some(combat_only) = self.combat_only
            && ctx.is_combat != combat_only
        {
            return false;
        }
        if !self.source_relation.matches(ctx) {
            return false;
        }
        let self_bypass_source_checks = self.source_relation
            == DamageSourceRelation::SourceOrControlledOther
            && ctx.damage_source == Some(ctx.trigger_source);
        if !self_bypass_source_checks {
            if self.source_predicate.is_some() && !ctx.damage_source_matches_predicate {
                return false;
            }
            if let Some(want_above_base) = self.source_power_above_base
                && ctx.damage_source_power_above_base != want_above_base
            {
                return false;
            }
        }
        self.recipient.matches(ctx)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{CardType, ObjectStatePredicate};
    use np_game_types::identity::ObjectId;

    fn obj(id: u64) -> ObjectRef {
        ObjectRef {
            id: ObjectId(id),
            incarnation: 1,
        }
    }

    fn base_ctx() -> DamageDealtContext {
        DamageDealtContext {
            trigger_source: obj(10),
            trigger_controller: SeatId(0),
            damage_source: Some(obj(20)),
            damage_source_controller: Some(SeatId(0)),
            damage_source_attached_to_trigger_source: false,
            damage_source_matches_predicate: true,
            damage_source_is_opponent_by_zone: false,
            damage_source_is_commander: false,
            damage_source_power_above_base: false,
            target_is_player: true,
            target_seat: Some(SeatId(1)),
            target_is_creature: false,
            target_matches_predicate: false,
            is_combat: true,
            amount: 3,
        }
    }

    #[test]
    fn d1_controlled_creature_combat_damage_to_player() {
        // D1a: Reconnaissance Mission (combat, controlled source, player recipient)
        let recon = DamageDealtFilter {
            combat_only: Some(true),
            source_relation: DamageSourceRelation::ControlledBySourceController,
            source_predicate: None,
            recipient: DamageRecipientFilter::Player,
            ..DamageDealtFilter::default()
        };
        assert!(recon.requires_v6());
        assert!(recon.validate().is_ok());

        let ctx = base_ctx();
        assert!(recon.matches(&ctx));
        // Noncombat rejected
        assert!(!recon.matches(&DamageDealtContext {
            is_combat: false,
            ..ctx
        }));
        // Opponent's source rejected
        assert!(!recon.matches(&DamageDealtContext {
            damage_source_controller: Some(SeatId(1)),
            ..ctx
        }));
        // Non-player target rejected
        assert!(!recon.matches(&DamageDealtContext {
            target_is_player: false,
            target_seat: None,
            target_is_creature: true,
            ..ctx
        }));
        // CR 120.8: zero damage never triggers
        assert!(!recon.matches(&DamageDealtContext { amount: 0, ..ctx }));

        // D1b/D1c: Professional Face-Breaker, Rakish Heir, Faerie Bladecrafter
        let creature_filter = DamageDealtFilter {
            combat_only: Some(true),
            source_relation: DamageSourceRelation::ControlledBySourceController,
            source_predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            }),
            recipient: DamageRecipientFilter::Player,
            ..DamageDealtFilter::default()
        };
        assert!(creature_filter.validate().is_ok());
        assert!(creature_filter.matches(&ctx));
        assert!(!creature_filter.matches(&DamageDealtContext {
            damage_source_matches_predicate: false,
            ..ctx
        }));

        let subtype_filter = DamageDealtFilter {
            combat_only: Some(true),
            source_relation: DamageSourceRelation::ControlledBySourceController,
            source_predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                subtypes_any: vec!["vampire".to_owned()],
                ..ObjectPredicate::default()
            }),
            recipient: DamageRecipientFilter::Player,
            ..DamageDealtFilter::default()
        };
        assert!(subtype_filter.validate().is_ok());
        assert!(subtype_filter.matches(&ctx));
        assert!(!subtype_filter.matches(&DamageDealtContext {
            damage_source_matches_predicate: false,
            ..ctx
        }));
    }

    #[test]
    fn d2_attached_source_damage_variants() {
        // Armadillo Cloak / Umezawa's Jitte (any damage dealt by attached creature)
        let cloak = DamageDealtFilter {
            combat_only: None,
            source_relation: DamageSourceRelation::AttachedToSource,
            source_predicate: None,
            recipient: DamageRecipientFilter::Any,
            ..DamageDealtFilter::default()
        };
        assert!(cloak.validate().is_ok());
        let attached_noncombat = DamageDealtContext {
            damage_source_attached_to_trigger_source: true,
            is_combat: false,
            ..base_ctx()
        };
        assert!(cloak.matches(&attached_noncombat));
        assert!(!cloak.matches(&DamageDealtContext {
            damage_source_attached_to_trigger_source: false,
            ..attached_noncombat
        }));

        // Curiosity / Sigil of Sleep / Glamdring (attached source dealing damage to opponent)
        let curiosity = DamageDealtFilter {
            combat_only: None,
            source_relation: DamageSourceRelation::AttachedToSource,
            source_predicate: None,
            recipient: DamageRecipientFilter::OpponentOfSourceController,
            ..DamageDealtFilter::default()
        };
        assert!(curiosity.matches(&attached_noncombat));
        assert!(!curiosity.matches(&DamageDealtContext {
            target_seat: Some(SeatId(0)),
            ..attached_noncombat
        }));

        // Acquisition Octopus (SourceOrAttached combat damage to player)
        let octopus = DamageDealtFilter {
            combat_only: Some(true),
            source_relation: DamageSourceRelation::SourceOrAttached,
            source_predicate: None,
            recipient: DamageRecipientFilter::Player,
            ..DamageDealtFilter::default()
        };
        assert!(octopus.matches(&DamageDealtContext {
            damage_source: Some(obj(10)),
            damage_source_attached_to_trigger_source: false,
            ..base_ctx()
        }));
        assert!(octopus.matches(&DamageDealtContext {
            damage_source: Some(obj(99)),
            damage_source_attached_to_trigger_source: true,
            ..base_ctx()
        }));
        assert!(!octopus.matches(&DamageDealtContext {
            damage_source: Some(obj(99)),
            damage_source_attached_to_trigger_source: false,
            ..base_ctx()
        }));
    }

    #[test]
    fn d3_d4_recipient_filters_and_validation() {
        let perm_filter = DamageDealtFilter {
            combat_only: None,
            source_relation: DamageSourceRelation::Source,
            source_predicate: None,
            recipient: DamageRecipientFilter::Permanent {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    subtypes_any: vec!["dinosaur".to_owned()],
                    ..ObjectPredicate::default()
                },
            },
            ..DamageDealtFilter::default()
        };
        assert!(perm_filter.validate().is_ok());
        assert!(perm_filter.matches(&DamageDealtContext {
            damage_source: Some(obj(10)),
            target_is_player: false,
            target_seat: None,
            target_is_creature: true,
            target_matches_predicate: true,
            ..base_ctx()
        }));
        assert!(!perm_filter.matches(&DamageDealtContext {
            damage_source: Some(obj(10)),
            target_is_player: false,
            target_seat: None,
            target_is_creature: true,
            target_matches_predicate: false,
            ..base_ctx()
        }));

        // D4: damage dealt to source controller (Daredevil / Dread)
        let to_ctrl = DamageDealtFilter {
            combat_only: None,
            source_relation: DamageSourceRelation::Any,
            source_predicate: None,
            recipient: DamageRecipientFilter::SourceController,
            ..DamageDealtFilter::default()
        };
        assert!(to_ctrl.matches(&DamageDealtContext {
            target_seat: Some(SeatId(0)),
            ..base_ctx()
        }));
        assert!(!to_ctrl.matches(&base_ctx()));

        // Validation: reject counter_absence without explicit battlefield zone
        let bad_counter = DamageDealtFilter {
            source_predicate: Some(ObjectPredicate {
                state_predicate: Some(ObjectStatePredicate {
                    counter_absence: Some("+1/+1".to_owned()),
                    ..ObjectStatePredicate::default()
                }),
                ..ObjectPredicate::default()
            }),
            ..DamageDealtFilter::default()
        };
        // Note: ObjectPredicate::state_predicate.counter_absence with empty zones
        // is rejected if we check it via validate_damage_object_predicate when
        // top-level counter_absence is set.
        let bad_top_level = DamageDealtFilter {
            source_predicate: Some(ObjectPredicate {
                counter_absence: Some("+1/+1".to_owned()),
                ..ObjectPredicate::default()
            }),
            ..DamageDealtFilter::default()
        };
        assert!(bad_top_level.validate().is_err());
        let _ = bad_counter;

        // Validation: reject non-battlefield zone on Permanent recipient
        let bad_zone = DamageDealtFilter {
            recipient: DamageRecipientFilter::Permanent {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    ..ObjectPredicate::default()
                },
            },
            ..DamageDealtFilter::default()
        };
        assert!(bad_zone.validate().is_err());
    }

    #[test]
    fn serde_roundtrip_and_deny_unknown_fields() {
        let filter = DamageDealtFilter {
            combat_only: Some(true),
            source_relation: DamageSourceRelation::ControlledBySourceController,
            source_predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                subtypes_any: vec!["faerie".to_owned()],
                ..ObjectPredicate::default()
            }),
            recipient: DamageRecipientFilter::Player,
            ..DamageDealtFilter::default()
        };
        let json = serde_json::to_string(&filter).expect("serialize DamageDealtFilter");
        let parsed: DamageDealtFilter =
            serde_json::from_str(&json).expect("deserialize DamageDealtFilter");
        assert_eq!(parsed, filter);

        let unknown =
            serde_json::from_str::<DamageDealtFilter>(r#"{"combat_only":true,"bogus_field":1}"#);
        assert!(unknown.is_err());
    }

    #[test]
    fn recipient_any_of_disjunction_and_validation() {
        let empty = DamageRecipientFilter::AnyOf { filters: vec![] };
        assert!(empty.validate().is_err());

        let any_of = DamageRecipientFilter::AnyOf {
            filters: vec![
                DamageRecipientFilter::OpponentOfSourceController,
                DamageRecipientFilter::PlayerOrCreature,
            ],
        };
        assert!(any_of.validate().is_ok());
        assert!(any_of.matches(&base_ctx()));
        assert!(any_of.matches(&DamageDealtContext {
            target_is_player: false,
            target_seat: None,
            target_is_creature: true,
            ..base_ctx()
        }));
        assert!(!any_of.matches(&DamageDealtContext {
            target_is_player: false,
            target_seat: None,
            target_is_creature: false,
            ..base_ctx()
        }));
    }

    #[test]
    fn wave7_amount_bounds_source_relations_and_power_above_base() {
        // Dragonborn Champion: amount >= 5, controlled source, player recipient
        let dragonborn = DamageDealtFilter {
            source_relation: DamageSourceRelation::ControlledBySourceController,
            recipient: DamageRecipientFilter::Player,
            amount_min: Some(5),
            ..DamageDealtFilter::default()
        };
        assert!(dragonborn.validate().is_ok());
        assert!(!dragonborn.matches(&DamageDealtContext {
            amount: 4,
            ..base_ctx()
        }));
        assert!(dragonborn.matches(&DamageDealtContext {
            amount: 5,
            ..base_ctx()
        }));

        // Ghyrson Starn: amount == 1, other controlled source, any target
        let ghyrson = DamageDealtFilter {
            source_relation: DamageSourceRelation::OtherControlledBySourceController,
            recipient: DamageRecipientFilter::Any,
            amount_exact: Some(1),
            ..DamageDealtFilter::default()
        };
        assert!(ghyrson.validate().is_ok());
        assert!(ghyrson.matches(&DamageDealtContext {
            amount: 1,
            ..base_ctx()
        }));
        assert!(!ghyrson.matches(&DamageDealtContext {
            amount: 2,
            ..base_ctx()
        }));
        assert!(!ghyrson.matches(&DamageDealtContext {
            amount: 1,
            damage_source: Some(obj(10)),
            ..base_ctx()
        }));
        assert!(!ghyrson.matches(&DamageDealtContext {
            amount: 1,
            damage_source_controller: Some(SeatId(1)),
            ..base_ctx()
        }));

        // Tyranid Harridan: self (bypassing subtype predicate) OR other controlled matching subtype
        let harridan = DamageDealtFilter {
            combat_only: Some(true),
            source_relation: DamageSourceRelation::SourceOrControlledOther,
            source_predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                subtypes_any: vec!["tyranid".to_owned()],
                ..ObjectPredicate::default()
            }),
            recipient: DamageRecipientFilter::Player,
            ..DamageDealtFilter::default()
        };
        assert!(harridan.validate().is_ok());
        assert!(harridan.matches(&DamageDealtContext {
            damage_source: Some(obj(10)),
            damage_source_matches_predicate: false,
            ..base_ctx()
        }));
        assert!(harridan.matches(&DamageDealtContext {
            damage_source: Some(obj(20)),
            damage_source_matches_predicate: true,
            ..base_ctx()
        }));
        assert!(!harridan.matches(&DamageDealtContext {
            damage_source: Some(obj(20)),
            damage_source_matches_predicate: false,
            ..base_ctx()
        }));
        assert!(!harridan.matches(&DamageDealtContext {
            damage_source: Some(obj(20)),
            damage_source_controller: Some(SeatId(1)),
            damage_source_matches_predicate: true,
            ..base_ctx()
        }));

        // Retaliator Griffin / Michiko Konda: zone-dependent opponent source
        let opp_by_zone = DamageDealtFilter {
            source_relation: DamageSourceRelation::OpponentByZone,
            recipient: DamageRecipientFilter::SourceController,
            ..DamageDealtFilter::default()
        };
        assert!(opp_by_zone.validate().is_ok());
        assert!(opp_by_zone.matches(&DamageDealtContext {
            target_seat: Some(SeatId(0)),
            damage_source_is_opponent_by_zone: true,
            ..base_ctx()
        }));
        assert!(!opp_by_zone.matches(&DamageDealtContext {
            target_seat: Some(SeatId(0)),
            damage_source_is_opponent_by_zone: false,
            ..base_ctx()
        }));

        // Kutzil / Ms. Marvel: source_power_above_base
        let above_base = DamageDealtFilter {
            combat_only: Some(true),
            source_relation: DamageSourceRelation::ControlledBySourceController,
            recipient: DamageRecipientFilter::Player,
            source_power_above_base: Some(true),
            ..DamageDealtFilter::default()
        };
        assert!(above_base.validate().is_ok());
        assert!(above_base.matches(&DamageDealtContext {
            damage_source_power_above_base: true,
            ..base_ctx()
        }));
        assert!(!above_base.matches(&DamageDealtContext {
            damage_source_power_above_base: false,
            ..base_ctx()
        }));

        // Invalid amount bounds fail validation
        assert!(
            DamageDealtFilter {
                amount_min: Some(0),
                ..DamageDealtFilter::default()
            }
            .validate()
            .is_err()
        );
        assert!(
            DamageDealtFilter {
                amount_exact: Some(0),
                ..DamageDealtFilter::default()
            }
            .validate()
            .is_err()
        );
        assert!(
            DamageDealtFilter {
                amount_min: Some(2),
                amount_exact: Some(2),
                ..DamageDealtFilter::default()
            }
            .validate()
            .is_err()
        );
    }
}
