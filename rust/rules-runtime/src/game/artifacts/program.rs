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
use crate::game::combat::restrictions::BlockerRestriction;
use serde::{Deserialize, Serialize};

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
