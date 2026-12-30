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
