//! Extracted Python bindings for token creation/copying and destruction domains.

use pyo3::prelude::*;

mod borg_assimilation;
mod color_deficiency_destruction_py;
mod combat_enchantment_copy;
mod first_main_named_copy;
mod legendary_live_token;
mod mirran_phyrexian_faction;
mod monarch_upkeep_tokens;
mod python_attachment_reassignment;
mod python_destruction_compiler;
mod python_destruction_intents;
mod python_destruction_sets;
mod python_destruction_shapes;
mod python_monarch_upkeep_tokens;
mod python_opposing_token_copy;
mod python_qualified_destruction;
mod python_temur_sultai_faction;
mod python_token_copy_batches;
mod python_token_copy_compiler;
mod python_token_copy_exceptions;
mod python_token_copy_recipes;
mod python_token_copy_references;
mod python_token_definition_alternatives;
mod python_unique_enchantment_copy;
mod spare_creature_destruction;
mod token_attack_play;
mod token_copy_by_subtype;
mod triggered_creature_token_movement;

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        mirran_phyrexian_faction::native_mirran_phyrexian_family,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        mirran_phyrexian_faction::native_mirran_phyrexian_branch,
        module
    )?)?;
    triggered_creature_token_movement::register(module)?;
    spare_creature_destruction::register(module)?;
    color_deficiency_destruction_py::register(module)?;
    combat_enchantment_copy::register(module)?;
    first_main_named_copy::register(module)?;
    token_attack_play::register(module)?;
    legendary_live_token::register(module)?;
    token_copy_by_subtype::register(module)?;
    borg_assimilation::register(module)?;
    python_temur_sultai_faction::register(module)?;
    module.add_class::<python_unique_enchantment_copy::UniqueEnchantmentCopy>()?;
    module.add_class::<python_attachment_reassignment::AttachmentReassignment>()?;
    module.add_class::<python_token_copy_batches::TokenCopyBatches>()?;
    module.add_class::<python_token_copy_compiler::TokenCopyCompiler>()?;
    module.add_class::<python_token_copy_exceptions::TokenCopyExceptions>()?;
    module.add_class::<python_token_copy_recipes::TokenCopyRecipes>()?;
    module.add_class::<python_token_copy_references::TokenCopyReferences>()?;
    module.add_class::<python_destruction_compiler::DestructionCompiler>()?;
    module.add_class::<python_destruction_intents::DestructionIntents>()?;
    module.add_class::<python_destruction_sets::DestructionSetRuntime>()?;
    module.add_class::<python_destruction_shapes::DestructionShapes>()?;
    module.add_class::<python_qualified_destruction::QualifiedDestruction>()?;
    python_monarch_upkeep_tokens::register(module)?;
    python_token_definition_alternatives::register(module)?;
    python_opposing_token_copy::register(module)?;
    Ok(())
}
