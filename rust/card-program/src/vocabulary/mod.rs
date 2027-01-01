//! Pure, shared vocabulary and mechanic shape predicates.

pub use np_program_queries::subtypes;
pub mod keywords;

pub use keywords::keywords_unique;
pub use subtypes::{CREATURE_SUBTYPES, is_creature_subtype, is_enchantment_subtype, is_known_creature_subtype, is_land_subtype, is_non_creature_subtype};
pub mod activation;
pub mod optional_result;
pub mod attack_milestone;
pub mod cases;
pub mod result_draws;
pub mod siege;
pub mod zone_results;
pub mod attached_permanent;
pub mod death_returns;
pub mod land_animation;
pub mod move_library;
pub mod reanimation_riders;
pub mod spell_gift;
pub mod token_die;
pub mod turn_result;
pub mod conditional_counter;
pub mod public_object_choice;
pub mod bounded_hand_cast;
pub mod counter_placement;
pub mod death_combat;
pub mod graveyard_flashback;
pub mod ninjutsu;
pub mod attachment_events;
pub mod dungeon;
pub mod counter_transfer;

pub mod game_format;
pub use game_format::GameFormat;
pub mod cipher;
pub mod child_cast;

pub use subtypes::complete_creature_subtype_sequence;
