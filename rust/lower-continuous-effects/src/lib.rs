//! Extracted continuous-effects lowering crate (`common`, `query`, `public_state_color`,
//! `land_type`, `conditional_flash`, `grants`, `attachment`, `static_effects`).
//!
//! Pure lowering crate extracted from `np-lowering`. Depends only on closed
//! compiler/grammar crates (`np-lowering-input`, `np-lower-queries`,
//! `np-lower-targets`, `np-lower-costs`, `np-lower-layouts`,
//! `np-lower-attachments`, `np-lower-cast-perms`, `np-card-program`,
//! `np-game-types`). Unextracted `np-lowering` hooks (`bestow_granted`,
//! `heading_face_oracle_text`, `declarations`, `conditionals`, and
//! `lower_continuous`) are supplied by the caller via small focused callback
//! parameters.

#![forbid(unsafe_code)]
#![recursion_limit = "256"]

use np_card_program::artifacts::AbilityKind;
use np_card_program::artifacts::continuous::GrantedAbility;
use np_card_program::artifacts::quantity::PublicCondition;
use np_card_program::combat_spec::declaration::DeclarationRestriction;
use np_lowering_input::context::{LoweringContext, LoweringResult};
use np_lowering_input::input::{AbilityIR, CardRecord};
use serde_json::{Map, Value};

pub mod attachment;
pub mod common;
pub mod conditional_flash;
pub mod grants;
pub mod land_type;
pub mod public_state_color;
pub mod query;
pub mod static_effects;

/// Checks whether the source face is an attachment, bestow, or manifest-aura source.
pub type IsAttachedSourceFn<'a> = &'a dyn Fn(&LoweringContext<'_>) -> LoweringResult<bool>;

/// Lowers a `granted_activated` / `tap_activated` or `granted_triggered` ability fragment.
pub type LowerGrantedFragmentFn<'a> = &'a dyn Fn(&Value) -> LoweringResult<GrantedAbility>;

/// Resolves the printed oracle text for a card face heading.
pub type HeadingFaceOracleTextFn<'a> =
    &'a dyn for<'r> Fn(&'r CardRecord, &'r str, &'r str) -> Option<&'r str>;

/// Extracts `declaration_restriction` fragments from `add_ability_fragments`.
pub type ExtractDeclarationFragmentsFn<'a> =
    &'a dyn Fn(&Value, u16) -> LoweringResult<(Vec<DeclarationRestriction>, Value)>;

/// Reports whether a keyword label is a marker backed by an ability fragment.
pub type IsFragmentMarkerLabelFn<'a> = &'a dyn Fn(&str) -> bool;

/// Lowers declaration restriction rules and optional condition from a component payload.
pub type LowerDeclarationRestrictionFn<'a> = &'a dyn Fn(
    &Map<String, Value>,
    u16,
    bool,
) -> LoweringResult<(
    Vec<DeclarationRestriction>,
    Option<PublicCondition>,
)>;

/// Lowers a `continuous.characteristics.fixed-public-state.v1` handler.
pub type LowerConditionalFn<'a> =
    &'a dyn Fn(&LoweringContext<'_>, &AbilityIR, &Value) -> LoweringResult<AbilityKind>;

/// Dispatches a single continuous ability back through the parent `lower_continuous`.
pub type LowerContinuousFn<'a> =
    &'a dyn Fn(&LoweringContext<'_>, &AbilityIR) -> LoweringResult<Option<AbilityKind>>;

pub const EVENT_EVALUATE: &str = "characteristics.evaluate";
pub const EVENT_CONTINUOUS: &str = "continuous";

pub const HANDLER_BASIC_LAND_TYPE_ADD_ALL_LANDS: &str =
    "continuous.basic_land_type.add_all_lands.v1";
pub const HANDLER_CONTROLLER_EXPERIENCE: &str =
    "continuous.characteristics.controller-experience.v1";
pub const HANDLER_ATTACHED: &str = "continuous.attached.fixed-characteristics.v1";
pub const HANDLER_QUALIFIED_ATTACHED: &str =
    "continuous.attached.qualified-characteristics.v1";
pub const HANDLER_CONDITIONAL: &str = "continuous.characteristics.fixed-public-state.v1";
pub const HANDLER_CONDITIONAL_V2: &str = "continuous.characteristics.fixed-public-state.v2";
pub const HANDLER_FIXED_SETTING_V1: &str =
    "continuous.characteristics.fixed-public-setting.v1";
pub const HANDLER_FIXED_SETTING_V2: &str =
    "continuous.characteristics.fixed-public-setting.v2";
pub const HANDLER_OPPONENT_KEYWORD_PROHIBITION: &str =
    "continuous.ability.opponent-keyword-prohibition.v1";
pub const HANDLER_CONDITIONAL_TYPE_REMOVAL: &str =
    "continuous.characteristics.conditional-creature-type-removal.v1";
pub const HANDLER_LEVELER_BANDS: &str = "continuous.characteristics.leveler-bands.v1";
pub const HANDLER_COMPONENT_SCOPE: &str = "ability.static.component-scope.v1";
pub const HANDLER_DECLARATION_COMPONENT: &str =
    "ability.static.declaration-restriction-component.v1";

pub const CAP_FIXED_ANTHEM: &str = "continuous.power_toughness.fixed_anthem";
pub const CAP_FIXED_QUERY_GRANT: &str = "continuous.ability.fixed_query_grant";
pub const CAP_COMPOSITE_GRANT: &str = "continuous.ability.fixed_composite_grant";
pub const CAP_UNLIMITED_HAND_SIZE: &str = "hand.cleanup.no_maximum";
pub const CAP_FIXED_HAND_SIZE_ADJUSTMENT: &str = "hand.cleanup.fixed_adjustment";
pub const CAP_ATTACHED_FIXED: &str = "continuous.attached.fixed_characteristics";
pub const CAP_QUALIFIED_ATTACHED: &str = "continuous.attached.qualified_characteristics";
pub const CAP_FIXED_SETTING: &str = "continuous.characteristics.fixed_public_setting";
pub const CAP_OPPONENT_KEYWORD_PROHIBITION: &str =
    "continuous.ability.opponent_keyword_prohibition";
pub const CAP_DECLARATION_TYPED: &str = "combat.declaration.typed_components";
pub const CAP_DEFENDER_PERMISSION: &str = "combat.attack.defender_permission";
pub const CAP_CONDITIONAL_TYPE_REMOVAL: &str =
    "continuous.characteristics.conditional_creature_type_removal";
pub const CAP_LEVELER_BANDS: &str = "continuous.characteristics.leveler_bands";
pub const CAP_BASIC_LAND_TYPE_ADDITION: &str = "continuous.basic_land_type.fixed_addition";
pub const CAP_BASIC_LAND_TYPE_CREATURE_ADDITION: &str =
    "continuous.basic_land_type.creature_addition";
pub const CAP_BASIC_LAND_TYPE_ADD_ALL_LANDS: &str = "continuous.basic_land_type.add_all_lands";
pub const CAP_CONTROLLER_EXPERIENCE: &str =
    "continuous.characteristics.controller_experience_stats";
pub const CAP_QTY_CONTROLLER_EXPERIENCE: &str = "quantity_expression.controller_experience";
