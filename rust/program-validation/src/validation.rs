use np_program_mechanics::artifacts::activation_requirements::AttachmentActivation;
use np_program_mechanics::artifacts::continuous::RecipientBinding;
use np_program_mechanics::artifacts::mana_rider::{ImmediateManaRider, ManaRiderSubject};
use np_program_mechanics::artifacts::quantity::counter_requires_v6;
use np_program_mechanics::artifacts::{
    AbilityId, AbilityKind, ActivationResult, ActivationTiming, ArtifactError, CapabilityProfile,
    CardDefinition, CardId, CardType, ControllerRelation, DeckDefinition, EffectiveStat,
    InstructionPath, ManaColor, ManaCost, ModeId, ObjectPredicate, Operation, PackProvenance,
    ProfileReceipt, TargetRequirement, TokenDefinition, TriggerEvent, fingerprint, unique,
};
use crate::registration::RegistrationCatalog;
use crate::token::TokenValidateExt;
use np_program_admission::{AdmissionHost, admit_ability_body};
use np_program_mechanics::artifacts::cast_permissions::CastPermissionCardExt;
use np_program_mechanics::artifacts::cast_watch::SagaCastRiderExt;
use np_program_mechanics::artifacts::entry::{EntryRuleExt, IntrinsicCounterTypeExt};

#[derive(Debug, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AdmissionStage {
    CardDefinition,
    Ability,
    Deck,
}

#[derive(Debug, Serialize)]
pub struct ArtifactIssue {
    pub stage: AdmissionStage,
    pub card: Option<CardId>,
    pub ability: Option<AbilityId>,
    pub deck: Option<String>,
    pub code: ErrorCode,
    pub capability: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub instruction_path: Option<InstructionPath>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub mode: Option<ModeId>,
    pub detail: String,
}

/// Catalog view required by `visit_issues` and deck admission.
pub trait ValidationCatalog: RegistrationCatalog + AdmissionHost {
    fn cards(&self) -> &[CardDefinition];
    fn decks(&self) -> &[DeckDefinition];
    fn registered_decks(&self) -> &[crate::registration::RegisteredDeck];
    fn reanimation_companions(
        &self,
    ) -> &np_program_mechanics::artifacts::reanimation_departure::Companions;
}
use np_game_types::object::Zone;
use np_game_types::error::ErrorCode;
use serde::Serialize;
use serde_json::Value;
use std::collections::{BTreeMap, BTreeSet};

const MAX_GRANTED_EQUIP_MANA_VALUE: u32 = 20;
const MAX_HAND_SIZE_ADJUSTMENT: i64 = 100;
const MAX_TRIGGER_MULTIPLIER_ADDITIONAL: u32 = 16;

pub use np_program_mechanics::artifacts::write_canonical;


pub use np_program_ir::artifacts::{
    opponent_attachment_activation, opponent_attachment_target, ordinary_equip,
    ordinary_equip_for_version, reconfigure_pair,
};

mod ability_checks;
mod card_checks;
mod catalog;
mod face_programs;

pub use ability_checks::{
    CardDefinitionValidateExt, has_manifest_aura_entry, validate_saga_final_chapter,
};
pub use card_checks::{
    canonical_hex, oracle_id, profile_program_fingerprint, proved_disturb_aura_spell,
    reject_v6_wire_fields, validate_card, validate_provenance, verify_profile_receipt,
};
pub use catalog::{
    materialize_tokens, validate_commander_deck, validate_deck, visit_issues,
};

#[cfg(test)]
mod tests_core;
#[cfg(test)]
mod tests_extended;
