//! Validate each authored effect once and produce its immutable executable operand.

pub use np_program_admission::{
    AdmissionCatalog, AdmissionFailure, AdmissionHost, AdmittedInstruction, MechanicsCatalog,
    admit_ability_body, cycle_breakers, exact_player_draw_loss_and_counter, invalid_artifact,
    is_attached_creature_damage_binding, is_fixed_discard_x_activation, is_hand_channel_damage_x,
    is_named_hand_cast_win, predicates, preparation, reanimated_forms, result_operands,
    validate_ability_operations,
};

#[cfg(test)]
mod tests;
