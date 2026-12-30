//! Common ordered ability carrier. Each mechanic module owns its own typed payload.

use super::AbilityId;
use super::CommanderPermission;
use super::action_targets::{CastCostModifier, TargetGroup, TargetRequirement};
use super::activation::ActivationSpec;
use super::cast_permissions::CastPermission;
use super::continuous::{
    ContinuousModifier, EquipGrant, QualifiedContinuousModifier, RecipientBinding,
};
use super::cost::{CostSpec, ModeId};
use super::damage_rules::DamageRule;
use super::entry::EntryRule;
use super::instruction::Operation;
use super::mana_rider::ImmediateManaRider;
use super::quantity::DefinedStat;
use super::trigger::TriggerEvent;
use crate::game::combat::BandQuality;
use crate::game::combat::restrictions::{AttackTaxScope, BlockerRestriction};
use crate::game::state::SeatId;
use serde::{Deserialize, Serialize};

/// Player scope for a static hand-size adjustment (`rule.cleanup.fixed-hand-size-adjustment.v1`).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum HandSizeScope {
    Controller,
    Opponents,
}

impl HandSizeScope {
    pub const fn matches_seat(self, controller: SeatId, seat: SeatId) -> bool {
        match self {
            Self::Controller => controller.0 == seat.0,
            Self::Opponents => controller.0 != seat.0,
        }
    }
}

/// Predicate describing which triggered abilities a static trigger multiplier
/// (`ability.static.trigger-multiplier.v1`) causes to trigger additional times (CR 603.2d).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TriggerMultiplierPredicate {
    /// *Roaming Throne*: triggered abilities of another creature you control of the chosen type.
    AnotherCreatureOfChosenType,
    /// *Panharmonicon*: triggered abilities of permanents you control caused by an artifact or creature entering.
    ArtifactOrCreatureEnters,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum AbilityKind {
    Spell,
    OverloadedSpell {
        mana: super::ManaCost,
    },
    CastPermission {
        permission: CastPermission,
    },
    UnlimitedHandSize,
    HandSizeAdjustment {
        delta: i64,
        player_scope: HandSizeScope,
    },
    TriggerMultiplier {
        additional_count: u32,
        exclude_self: bool,
        predicate: TriggerMultiplierPredicate,
    },
    Activated {
        activation: ActivationSpec,
    },
    Triggered {
        event: TriggerEvent,
    },
    Continuous {
        modifier: ContinuousModifier,
    },
    CastCost {
        modifier: CastCostModifier,
    },
    DamageRule {
        rule: DamageRule,
    },
    Entry {
        rule: EntryRule,
    },
    StatDefinition {
        definition: DefinedStat,
    },
    QualifiedContinuous {
        modifier: QualifiedContinuousModifier,
    },
    QualifiedContinuousGroup {
        modifiers: Vec<QualifiedContinuousModifier>,
    },
    EquipGrant {
        grant: EquipGrant,
    },
    GrantedEquip {
        activation: ActivationSpec,
    },
    CommanderPermission {
        permission: CommanderPermission,
    },
    BandsWithOther {
        recipients: RecipientBinding,
        quality: BandQuality,
    },
    UmbraArmor,
    ImmediateManaRider {
        rider: ImmediateManaRider,
    },
    BlockerRestriction {
        restriction: BlockerRestriction,
    },
    AttackTax {
        scope: AttackTaxScope,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        generic_per_attacker: Option<u32>,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        enchantment_count: bool,
    },
    UntapStepRule {
        rule: super::UntapStepRule,
    },
    StaticActionPermission {
        permission: crate::game::effects::w9_static_permissions::StaticActionPermission,
    },
    CastStaticRule {
        rule: crate::game::effects::w9_cast_rules::StaticCastRuleSpec,
    },
}

impl AbilityKind {
    /// Canonical snake_case wire tag matching `#[serde(rename_all = "snake_case")]`.
    pub const fn kind_name(&self) -> &'static str {
        match self {
            Self::Spell => "spell",
            Self::OverloadedSpell { .. } => "overloaded_spell",
            Self::CastPermission { .. } => "cast_permission",
            Self::UnlimitedHandSize => "unlimited_hand_size",
            Self::HandSizeAdjustment { .. } => "hand_size_adjustment",
            Self::TriggerMultiplier { .. } => "trigger_multiplier",
            Self::Activated { .. } => "activated",
            Self::Triggered { .. } => "triggered",
            Self::Continuous { .. } => "continuous",
            Self::CastCost { .. } => "cast_cost",
            Self::DamageRule { .. } => "damage_rule",
            Self::Entry { .. } => "entry",
            Self::StatDefinition { .. } => "stat_definition",
            Self::QualifiedContinuous { .. } => "qualified_continuous",
            Self::QualifiedContinuousGroup { .. } => "qualified_continuous_group",
            Self::EquipGrant { .. } => "equip_grant",
            Self::GrantedEquip { .. } => "granted_equip",
            Self::CommanderPermission { .. } => "commander_permission",
            Self::BandsWithOther { .. } => "bands_with_other",
            Self::UmbraArmor => "umbra_armor",
            Self::ImmediateManaRider { .. } => "immediate_mana_rider",
            Self::BlockerRestriction { .. } => "blocker_restriction",
            Self::AttackTax { .. } => "attack_tax",
            Self::UntapStepRule { .. } => "untap_step_rule",
            Self::StaticActionPermission { .. } => "static_action_permission",
            Self::CastStaticRule { .. } => "cast_static_rule",
        }
    }

    pub const fn requires_v6(&self) -> bool {
        matches!(
            self,
            Self::QualifiedContinuousGroup { .. }
                | Self::EquipGrant { .. }
                | Self::GrantedEquip { .. }
                | Self::CommanderPermission { .. }
                | Self::BandsWithOther { .. }
                | Self::UmbraArmor
                | Self::AttackTax { .. }
                | Self::UntapStepRule { .. }
                | Self::StaticActionPermission { .. }
                | Self::CastStaticRule { .. }
                | Self::HandSizeAdjustment { .. }
                | Self::TriggerMultiplier { .. }
        )
    }

    pub const fn is_spell(&self) -> bool {
        matches!(self, Self::Spell | Self::OverloadedSpell { .. })
    }

    pub const fn is_continuous(&self) -> bool {
        matches!(
            self,
            Self::Continuous { .. }
                | Self::QualifiedContinuous { .. }
                | Self::QualifiedContinuousGroup { .. }
        )
    }

    pub const fn is_combat_ability(&self) -> bool {
        matches!(
            self,
            Self::BandsWithOther { .. }
                | Self::BlockerRestriction { .. }
                | Self::AttackTax { .. }
        )
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ModeDefinition {
    pub id: ModeId,
    pub targets: Vec<TargetRequirement>,
    pub instructions: Vec<Operation>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub target_groups: Vec<TargetGroup>,
}

impl ModeDefinition {
    pub fn has_valid_id(&self, index: usize) -> bool {
        usize::from(self.id.0) == index
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityDefinition {
    pub id: AbilityId,
    pub kind: AbilityKind,
    pub targets: Vec<TargetRequirement>,
    pub instructions: Vec<Operation>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub costs: Option<CostSpec>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub modes: Vec<ModeDefinition>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub mode_count: Option<u16>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub target_groups: Vec<TargetGroup>,
}

impl AbilityDefinition {
    pub fn has_mode_shape(&self) -> bool {
        !self.modes.is_empty() || self.mode_count.is_some()
    }

    /// Effective inclusive `(min, max)` mode count implied by `mode_count` and `modes`.
    pub fn effective_mode_bounds(&self) -> Option<(u16, u16)> {
        if let Some(count) = self.mode_count {
            return Some((count, count));
        }
        (!self.modes.is_empty()).then_some((1, 1))
    }

    pub fn has_static_shell(&self) -> bool {
        self.targets.is_empty() && self.instructions.is_empty()
    }

    pub fn has_empty_body(&self) -> bool {
        self.instructions.is_empty() && self.modes.is_empty()
    }

    pub fn has_no_extras(&self) -> bool {
        self.has_static_shell() && self.costs.is_none() && self.modes.is_empty()
    }

    pub fn has_valid_id_prefix(&self, card_id: &str) -> bool {
        self.id.strip_prefix(card_id).is_some_and(|suffix| {
            suffix.starts_with(':') && suffix.len() > 1 && !suffix.contains(char::is_control)
        })
    }

    pub fn all_target_groups(&self) -> impl Iterator<Item = &TargetGroup> {
        self.target_groups
            .iter()
            .chain(self.modes.iter().flat_map(|mode| mode.target_groups.iter()))
    }

    pub fn all_targets(&self) -> impl Iterator<Item = &TargetRequirement> {
        self.targets
            .iter()
            .chain(self.modes.iter().flat_map(|mode| mode.targets.iter()))
            .chain(self.all_target_groups().map(|group| &group.requirement))
    }

    pub fn all_instruction_bodies(&self) -> impl Iterator<Item = &[Operation]> {
        std::iter::once(self.instructions.as_slice())
            .chain(self.modes.iter().map(|mode| mode.instructions.as_slice()))
    }
}
