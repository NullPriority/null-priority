//! Runtime compatibility paths for immutable authored-program admission.

use np_rules_state_data::artifacts::{AbilityDefinition, Catalog};
use np_rules_state_data::artifacts::ModeDefinition;
use np_rules_state_data::wire::Error;

pub use np_card_program::admission::{
    AdmittedInstruction, AdmissionFailure, is_hand_channel_damage_x,
};
pub use np_card_program::admission::{
    exact_player_draw_loss_and_counter, is_fixed_discard_x_activation, is_named_hand_cast_win,
};
pub use np_card_program::admission::is_attached_creature_damage_binding;

pub fn validate_ability_operations(
    catalog: &Catalog,
    ability: &AbilityDefinition,
) -> Result<(), Error> {
    np_card_program::admission::validate_ability_operations(catalog, ability)
}

pub fn admit_ability_body(
    catalog: &Catalog,
    ability: &AbilityDefinition,
    mode: Option<&ModeDefinition>,
) -> Result<Vec<AdmittedInstruction>, Vec<AdmissionFailure>> {
    np_card_program::admission::admit_ability_body(catalog, ability, mode)
}
