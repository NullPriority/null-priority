//! Lower source-bound combat declaration restrictions and temporary blocker
//! predicates into `np_card_program::combat_spec::{restrictions, declaration_rules}` and
//! `AbilityKind::QualifiedContinuous`.

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
pub mod attack_payments;
pub mod blocker_choice;
pub mod declaration_restrictions_global;


mod conditional_restrictions;
mod entry_points;
mod evasion_and_block;
mod shared;

use serde_json::Value;
use np_lowering_input::context::{LoweringContext, LoweringError, LoweringResult};
use np_card_program::artifacts::continuous::RecipientBinding;
use np_card_program::artifacts::object_predicate::{ControllerRelation, ObjectPredicate, PowerBound};
use np_card_program::artifacts::{AbilityKind, CardType, Keyword, Operation, TargetRequirement};
use np_card_program::combat_spec::declaration::DeclarationRestriction;
use np_game_types::object::Zone;

#[allow(unused_imports)]
use self::conditional_restrictions::*;
#[allow(unused_imports)]
use self::entry_points::*;
#[allow(unused_imports)]
use self::evasion_and_block::*;
#[allow(unused_imports)]
use self::shared::*;

pub use self::entry_points::{
    lower_attack_tax_spec, lower_combat_restriction, lower_declaration_restriction,
    lower_temporary_toughness_assignment, try_lower_ignore_defender_permission,
};
pub use self::evasion_and_block::lower_token_declaration_limit;

#[cfg(test)]
mod tests;
