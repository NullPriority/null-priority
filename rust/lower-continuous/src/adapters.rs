//! Thin internal forwarding adapters from `ContinuousHooks` into `np-lower-continuous-effects`.

use np_card_program::artifacts::continuous::{AttachedFormChange, GrantedAbility};
use np_card_program::artifacts::protection::ProtectionQuality;
use np_card_program::artifacts::quantity::PublicCondition;
use np_card_program::artifacts::{AbilityKind, Keyword};
use np_card_program::combat_spec::declaration::DeclarationRestriction;
use np_lowering_input::context::{LoweringContext, LoweringResult};
use np_lowering_input::input::AbilityIR;
use serde_json::{Map, Value};

use crate::ContinuousHooks;
use crate::common::RecipientKind;

pub(crate) fn is_attached_source(
    ctx: &LoweringContext<'_>,
    hooks: &ContinuousHooks,
) -> LoweringResult<bool> {
    np_lower_continuous_effects::common::is_attached_source(
        ctx,
        &hooks.is_attached_or_bestow_source,
    )
}

pub(crate) fn lower_public_state_color(
    ctx: &LoweringContext<'_>,
    parent: &AbilityIR,
    handler: &Value,
    hooks: &ContinuousHooks,
) -> LoweringResult<AbilityKind> {
    np_lower_continuous_effects::public_state_color::lower(
        ctx,
        parent,
        handler,
        &hooks.heading_face_oracle_text,
    )
}

#[allow(clippy::too_many_arguments)]
pub(crate) fn lower_fixed_query_modifier_with_decl(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    condition: &Value,
    power: i32,
    toughness: i32,
    keywords: Vec<Keyword>,
    protection: Vec<ProtectionQuality>,
    granted_abilities: Vec<GrantedAbility>,
    declaration_rules: Vec<DeclarationRestriction>,
    recipient_kind: RecipientKind,
    allow_token: bool,
    extra_condition: Option<PublicCondition>,
    hooks: &ContinuousHooks,
) -> LoweringResult<AbilityKind> {
    np_lower_continuous_effects::query::lower_fixed_query_modifier_with_decl(
        ctx,
        ability,
        condition,
        power,
        toughness,
        keywords,
        protection,
        granted_abilities,
        declaration_rules,
        recipient_kind,
        allow_token,
        extra_condition,
        &hooks.is_attached_or_bestow_source,
    )
}

#[allow(clippy::too_many_arguments)]
pub(crate) fn lower_fixed_query_modifier(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    condition: &Value,
    power: i32,
    toughness: i32,
    keywords: Vec<Keyword>,
    protection: Vec<ProtectionQuality>,
    granted_abilities: Vec<GrantedAbility>,
    recipient_kind: RecipientKind,
    allow_token: bool,
    extra_condition: Option<PublicCondition>,
    hooks: &ContinuousHooks,
) -> LoweringResult<AbilityKind> {
    np_lower_continuous_effects::query::lower_fixed_query_modifier(
        ctx,
        ability,
        condition,
        power,
        toughness,
        keywords,
        protection,
        granted_abilities,
        recipient_kind,
        allow_token,
        extra_condition,
        &hooks.is_attached_or_bestow_source,
    )
}

pub(crate) fn lower_granted_ability_fragment(
    fragment: &Value,
    hooks: &ContinuousHooks,
) -> LoweringResult<GrantedAbility> {
    np_lower_continuous_effects::grants::lower_granted_ability_fragment(
        fragment,
        &hooks.lower_granted_activated_fragment,
        &hooks.lower_granted_triggered_fragment,
    )
}

pub(crate) fn lower_enchanted_equipment(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    hooks: &ContinuousHooks,
) -> LoweringResult<Option<AbilityKind>> {
    let lc = |c: &LoweringContext<'_>, a: &AbilityIR| crate::lower_continuous(c, a, hooks);
    np_lower_continuous_effects::grants::enchanted_equipment::lower(ctx, ability, &lc)
}

pub(crate) fn lower_attached_grants(
    add_abilities: &Value,
    add_ability_fragments: &Value,
    schema_version: u16,
    hooks: &ContinuousHooks,
) -> LoweringResult<(Vec<Keyword>, Vec<ProtectionQuality>, Vec<GrantedAbility>)> {
    np_lower_continuous_effects::attachment::lower_attached_grants(
        add_abilities,
        add_ability_fragments,
        schema_version,
        &crate::declarations::is_fragment_marker_label,
        &hooks.lower_granted_activated_fragment,
        &hooks.lower_granted_triggered_fragment,
    )
}

pub(crate) fn parse_form_changes_and_grants(
    map: &Map<String, Value>,
    schema_version: u16,
    hooks: &ContinuousHooks,
) -> LoweringResult<(
    i32,
    i32,
    Vec<Keyword>,
    Vec<ProtectionQuality>,
    Vec<GrantedAbility>,
    Vec<AttachedFormChange>,
)> {
    np_lower_continuous_effects::attachment::parse_form_changes_and_grants(
        map,
        schema_version,
        &crate::declarations::is_fragment_marker_label,
        &hooks.lower_granted_activated_fragment,
        &hooks.lower_granted_triggered_fragment,
    )
}

pub(crate) fn lower_type_replacement_grant(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
    hooks: &ContinuousHooks,
) -> LoweringResult<AbilityKind> {
    np_lower_continuous_effects::attachment::lower_type_replacement_grant(
        ctx,
        ability,
        handler,
        &hooks.is_attached_or_bestow_source,
    )
}

#[allow(clippy::too_many_arguments)]
pub(crate) fn lower_attached_like(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Map<String, Value>,
    expected_relation: &str,
    required_caps: &[&str],
    is_soulbond: bool,
    allow_quantity: bool,
    allow_form: bool,
    allow_protection: bool,
    hooks: &ContinuousHooks,
) -> LoweringResult<AbilityKind> {
    np_lower_continuous_effects::attachment::lower_attached_like(
        ctx,
        ability,
        handler,
        expected_relation,
        required_caps,
        is_soulbond,
        allow_quantity,
        allow_form,
        allow_protection,
        &hooks.is_attached_or_bestow_source,
        &crate::declarations::extract_declaration_restriction_fragments,
        &crate::declarations::is_fragment_marker_label,
        &hooks.lower_granted_activated_fragment,
        &hooks.lower_granted_triggered_fragment,
    )
}

pub(crate) fn lower_qualified_attached(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
    hooks: &ContinuousHooks,
) -> LoweringResult<AbilityKind> {
    np_lower_continuous_effects::attachment::lower_qualified_attached(
        ctx,
        ability,
        handler,
        &hooks.is_attached_or_bestow_source,
        &crate::declarations::is_fragment_marker_label,
        &hooks.lower_granted_activated_fragment,
        &hooks.lower_granted_triggered_fragment,
    )
}

pub(crate) fn lower_paired_attached_conditional(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    hooks: &ContinuousHooks,
) -> LoweringResult<AbilityKind> {
    let lc = |c: &LoweringContext<'_>, a: &AbilityIR, h: &Value| {
        crate::conditionals::lower_conditional(c, a, h, hooks)
    };
    np_lower_continuous_effects::attachment::lower_paired_attached_conditional(
        ctx,
        ability,
        &hooks.is_attached_or_bestow_source,
        &lc,
        &crate::declarations::extract_declaration_restriction_fragments,
        &crate::declarations::is_fragment_marker_label,
        &hooks.lower_granted_activated_fragment,
        &hooks.lower_granted_triggered_fragment,
    )
}

pub(crate) fn lower_paired_attached_declaration(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    hooks: &ContinuousHooks,
) -> LoweringResult<AbilityKind> {
    let ld = |m: &Map<String, Value>, v: u16, allow_empty: bool| {
        crate::declarations::lower_decl_restriction_rules_and_condition(m, v, allow_empty)
    };
    np_lower_continuous_effects::attachment::lower_paired_attached_declaration(
        ctx,
        ability,
        &hooks.is_attached_or_bestow_source,
        &ld,
        &crate::declarations::extract_declaration_restriction_fragments,
        &crate::declarations::is_fragment_marker_label,
        &hooks.lower_granted_activated_fragment,
        &hooks.lower_granted_triggered_fragment,
    )
}

pub(crate) fn lower_attached_control(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
    hooks: &ContinuousHooks,
) -> LoweringResult<AbilityKind> {
    np_lower_continuous_effects::attachment::lower_attached_control(
        ctx,
        ability,
        handler,
        &hooks.is_attached_or_bestow_source,
    )
}

pub(crate) fn lower_basic_land_type_setting(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
    hooks: &ContinuousHooks,
) -> LoweringResult<AbilityKind> {
    np_lower_continuous_effects::land_type::lower_basic_land_type_setting(
        ctx,
        ability,
        handler,
        &hooks.is_attached_or_bestow_source,
    )
}

pub(crate) fn lower_aura_count_setting(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
    hooks: &ContinuousHooks,
) -> LoweringResult<AbilityKind> {
    np_lower_continuous_effects::static_effects::lower_aura_count_setting(
        ctx,
        ability,
        handler,
        &hooks.is_attached_or_bestow_source,
        &crate::declarations::is_fragment_marker_label,
        &hooks.lower_granted_activated_fragment,
        &hooks.lower_granted_triggered_fragment,
    )
}

pub(crate) fn lower_fixed_setting(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
    is_v2: bool,
    hooks: &ContinuousHooks,
) -> LoweringResult<AbilityKind> {
    np_lower_continuous_effects::static_effects::lower_fixed_setting(
        ctx,
        ability,
        handler,
        is_v2,
        &hooks.is_attached_or_bestow_source,
        &crate::declarations::is_fragment_marker_label,
        &hooks.lower_granted_activated_fragment,
        &hooks.lower_granted_triggered_fragment,
    )
}

pub(crate) fn lower_basic_land_type_addition(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
    hooks: &ContinuousHooks,
) -> LoweringResult<AbilityKind> {
    np_lower_continuous_effects::static_effects::lower_basic_land_type_addition(
        ctx,
        ability,
        handler,
        &hooks.is_attached_or_bestow_source,
    )
}
