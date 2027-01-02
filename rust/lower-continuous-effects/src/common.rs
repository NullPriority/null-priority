//! Shared continuous-lowering keysets, qualifier structs, shell guards, and envelope builders.

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use serde_json::{Map, Value};

use np_lowering_input::context::{
    LoweringContext, LoweringError, LoweringResult, exact_str, exact_u64, mana_color_from_symbol,
    require_keys,
};
use np_lowering_input::input::{AbilityIR, parse_type_line};

use np_card_program::artifacts::{AbilityKind, CardType, Keyword, ManaColor};
use np_card_program::artifacts::continuous::{
    AttachedFormChange, ContinuousModifier, GrantedAbility, HexproofQuality, LevelerBands,
    QualifiedContinuousModifier, RecipientBinding, RecipientQuantityModifier,
};
use np_card_program::artifacts::object_predicate::{
    ControllerRelation, ObjectPredicate, SeatRelation,
};
use np_card_program::artifacts::protection::ProtectionQuality;
use np_card_program::artifacts::quantity::{
    ConditionSubject, PublicCondition, QuantityModifier, QueryDomain, QueryQuantity,
    QueryReduction,
};
use np_card_program::combat_spec::declaration::DeclarationRestriction;
use np_card_program::layer_spec::Modifier;
use np_game_types::object::Zone;

pub const ATTACHMENT_MODIFIER_KEYS: &[&str] = &[
    "add_abilities",
    "add_ability_fragments",
    "add_rules_text",
    "base_power",
    "base_toughness",
    "color_operations",
    "power",
    "quantity",
    "quantity_power",
    "quantity_toughness",
    "remove_abilities",
    "remove_all_abilities",
    "toughness",
    "type_operations",
];


pub const QUERY_MODIFIER_V1_KEYS: &[&str] = &[
    "schema_version",
    "quantity",
    "calculation",
    "power",
    "toughness",
    "minimum_count",
    "add_abilities",
];


pub const QUERY_MODIFIER_V2_KEYS: &[&str] = &[
    "schema_version",
    "quantity",
    "calculation",
    "power",
    "toughness",
    "minimum_count",
    "add_abilities",
    "controller_turn_only",
];


pub const FIXED_QUERY_TARGET_KEYS: &[&str] = &[
    "kind",
    "target_controller",
    "exclude_source",
    "types_all",
    "predicate",
];


pub const COUNT_QUERY_KEYS: &[&str] = &[
    "counter_name",
    "exclude_attached_object",
    "exclude_source",
    "query",
    "schema_version",
    "scope",
];


pub const SUM_QUANTITY_KEYS: &[&str] = &[
    "counter_name",
    "exclude_attached_object",
    "exclude_source",
    "mana_colors",
    "multiplier",
    "offset",
    "query",
    "reduction",
    "schema_version",
    "scope",
    "terms",
];


pub const ATTACHED_REDUCTION_KEYS: &[&str] = &[
    "counter_name",
    "exclude_attached_object",
    "exclude_source",
    "mana_colors",
    "multiplier",
    "offset",
    "query",
    "reduction",
    "schema_version",
    "scope",
];


pub const ALL_PLAY_ZONES: &[Zone] = &[
    Zone::Library,
    Zone::Hand,
    Zone::Battlefield,
    Zone::Graveyard,
    Zone::Exile,
    Zone::Stack,
    Zone::Command,
];


#[derive(Default)]
pub struct ContinuousQualifiers {
    pub condition: Option<PublicCondition>,
    pub quantity: Option<QuantityModifier>,
    pub exclude_recipient_from_quantity: bool,
    pub recipient_quantity: Option<RecipientQuantityModifier>,
    pub protection: Vec<ProtectionQuality>,
    pub declaration_rules: Vec<DeclarationRestriction>,
    pub form: Option<AttachedFormChange>,
    pub form_changes: Vec<AttachedFormChange>,
    pub hexproof_from: Vec<ManaColor>,
    pub hexproof_from_qualities: Vec<HexproofQuality>,
    pub granted_abilities: Vec<GrantedAbility>,
    pub all_creature_types: bool,
    pub leveler_bands: Option<LevelerBands>,
}


impl ContinuousQualifiers {
    pub fn is_empty(&self) -> bool {
        self.condition.is_none()
            && self.quantity.is_none()
            && !self.exclude_recipient_from_quantity
            && self.recipient_quantity.is_none()
            && self.protection.is_empty()
            && self.declaration_rules.is_empty()
            && self.form.is_none()
            && self.form_changes.is_empty()
            && self.hexproof_from.is_empty()
            && self.hexproof_from_qualities.is_empty()
            && self.granted_abilities.is_empty()
            && !self.all_creature_types
            && self.leveler_bands.is_none()
    }
}


#[derive(Clone, Copy)]
pub enum RecipientKind {
    Battlefield,
    BattlefieldOfChosenColor,
    BattlefieldOfChosenCreatureType,
}


pub fn has_exact_keys<'a>(
    value: &'a Value,
    expected: &[&str],
    label: &str,
) -> LoweringResult<&'a Map<String, Value>> {
    let map = require_keys(value, expected, label)?;
    if map.len() != expected.len() {
        return Err(LoweringError::native(format!(
            "{label} contains unexpected extra fields"
        )));
    }
    Ok(map)
}


pub fn parse_fragment<'a>(
    fragment: &'a Value,
    expected_kind: &str,
    label: &str,
) -> LoweringResult<&'a Value> {
    let map = has_exact_keys(fragment, &["kind", "value"], label)?;
    if exact_str(&map["kind"], "fragment.kind")? != expected_kind {
        return Err(LoweringError::native(label));
    }
    Ok(&map["value"])
}


pub fn require_static_shell_in(
    ability: &AbilityIR,
    expected_event: &str,
    expected_zone: &str,
) -> LoweringResult<()> {
    if ability.event != expected_event
        || ability.active_zone != expected_zone
        || !ability.effects.is_empty()
        || ability.destination.is_some()
        || ability.event_condition.is_some()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.trigger_limit.is_some()
    {
        return Err(LoweringError::native(
            "unsupported continuous source scope or additional semantic operands",
        ));
    }
    Ok(())
}


pub fn require_static_shell(ability: &AbilityIR, expected_event: &str) -> LoweringResult<()> {
    require_static_shell_in(ability, expected_event, "battlefield")
}


pub fn require_handler<'a>(
    handler: &'a Value,
    handler_id: &str,
    schema_version: u64,
    event: &str,
    keys: &[&str],
) -> LoweringResult<&'a Map<String, Value>> {
    let map = has_exact_keys(
        handler,
        keys,
        &format!("unsupported continuous handler envelope for {handler_id}"),
    )?;
    if exact_str(&map["handler_id"], "handler_id")? != handler_id
        || exact_u64(&map["schema_version"], "handler schema_version")? != schema_version
        || exact_str(&map["event"], "handler event")? != event
    {
        return Err(LoweringError::native(format!(
            "unsupported continuous handler envelope for {handler_id}"
        )));
    }
    Ok(map)
}


pub fn require_capabilities(ability: &AbilityIR, required: &[&str]) -> LoweringResult<()> {
    let missing: Vec<&str> = required
        .iter()
        .copied()
        .filter(|cap| !ability.has_capability(cap))
        .collect();
    if !missing.is_empty() {
        return Err(LoweringError::native(format!(
            "continuous descriptor lacks required capabilities: {missing:?}"
        )));
    }
    Ok(())
}


pub fn source_face_types(ctx: &LoweringContext<'_>) -> LoweringResult<(Vec<String>, Vec<String>)> {
    let face = ctx.face.ok_or_else(|| {
        LoweringError::native("continuous source requires its verified printed face")
    })?;
    let (_supertypes, types, subtypes) = parse_type_line(&face.type_line);
    Ok((types, subtypes))
}


pub fn is_attached_source(
    ctx: &LoweringContext<'_>,
    is_attached_source_fn: crate::IsAttachedSourceFn<'_>,
) -> LoweringResult<bool> {
    is_attached_source_fn(ctx)
}

#[cfg(test)]
pub(crate) fn test_is_attached_source(ctx: &LoweringContext<'_>) -> LoweringResult<bool> {
    let face = ctx.face.ok_or_else(|| {
        LoweringError::native("continuous source requires its verified printed face")
    })?;
    let (_supertypes, card_types, subtypes) = parse_type_line(&face.type_line);
    let equipment =
        card_types.iter().any(|t| t == "artifact") && subtypes.iter().any(|s| s == "equipment");
    let aura = ctx.schema_version >= 3
        && card_types.iter().any(|t| t == "enchantment")
        && subtypes.iter().any(|s| s == "aura");
    Ok(equipment || aura)
}


/// Parse a continuous wire controller/owner selector.
///
/// CR 108.3 / CR 109.5: `quorune/compiler/continuous_templates.py:307` emits
/// `"source_owner"` in the `controller` / `target_controller` slot for
/// `"Commanders you own"`. `"you"` is the source's controller, so it binds
/// `owner = Some(SeatRelation::ContextController)` with `controller = ControllerRelation::Any`
/// (NOT `ControllerRelation::ContextController` and NOT `SeatRelation::SourceOwner`).
pub fn parse_controller_or_owner(
    raw: &str,
) -> LoweringResult<(ControllerRelation, Option<SeatRelation>)> {
    match raw {
        "any" => Ok((ControllerRelation::Any, None)),
        "source_controller" => Ok((ControllerRelation::ContextController, None)),
        "source_opponents" => Ok((ControllerRelation::Opponent, None)),
        "source_owner" => Ok((ControllerRelation::Any, Some(SeatRelation::ContextController))),
        _ => Err(LoweringError::native(
            "unsupported fixed-query continuous recipient",
        )),
    }
}

pub fn parse_controller(raw: &str) -> LoweringResult<ControllerRelation> {
    match parse_controller_or_owner(raw)? {
        (controller, None) => Ok(controller),
        (_, Some(_)) => Err(LoweringError::native(
            "source_owner selector requires an ObjectPredicate::owner binding",
        )),
    }
}


pub fn parse_non_colorless_color(symbol: &str, label: &str) -> LoweringResult<ManaColor> {
    let color = mana_color_from_symbol(symbol)
        .ok_or_else(|| LoweringError::native(format!("{label}: unsupported color {symbol:?}")))?;
    if color == ManaColor::Colorless {
        return Err(LoweringError::native(format!(
            "{label}: colorless is not a valid color"
        )));
    }
    Ok(color)
}


pub fn empty_modifier() -> Modifier {
    Modifier {
        granted_abilities: Vec::new(),
        power: 0,
        toughness: 0,
        keywords: Vec::new(),
        remove_keywords: Vec::new(),
        protection: Vec::new(),
    }
}


pub fn bare_creature_predicate() -> ObjectPredicate {
    ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        ..ObjectPredicate::default()
    }
}


pub fn all_zones_predicate() -> ObjectPredicate {
    ObjectPredicate {
        zones: ALL_PLAY_ZONES.to_vec(),
        ..ObjectPredicate::default()
    }
}


pub fn source_object_recipient() -> RecipientBinding {
    RecipientBinding::SourceObject {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            ..ObjectPredicate::default()
        },
    }
}


pub fn build_modifier(
    power: i32,
    toughness: i32,
    keywords: Vec<Keyword>,
    protection: &[ProtectionQuality],
    granted_abilities: &[GrantedAbility],
) -> LoweringResult<Modifier> {
    if power == 0
        && toughness == 0
        && keywords.is_empty()
        && protection.is_empty()
        && granted_abilities.is_empty()
    {
        return Err(LoweringError::native(
            "continuous modifier requires a fixed nonempty stat, keyword, or ability change",
        ));
    }
    Ok(Modifier {
        granted_abilities: Vec::new(),
        power,
        toughness,
        keywords,
        remove_keywords: Vec::new(),
        protection: Vec::new(),
    })
}


pub fn qualified_from_parts(
    base: ContinuousModifier,
    qualifiers: ContinuousQualifiers,
) -> QualifiedContinuousModifier {
    QualifiedContinuousModifier {
        base,
        condition: qualifiers.condition,
        quantity: qualifiers.quantity,
        exclude_recipient_from_quantity: qualifiers.exclude_recipient_from_quantity,
        recipient_quantity: qualifiers.recipient_quantity,
        protection: qualifiers.protection,
        declaration_rules: qualifiers.declaration_rules,
        form: qualifiers.form,
        form_changes: qualifiers.form_changes,
        hexproof_from: qualifiers.hexproof_from,
        hexproof_from_qualities: qualifiers.hexproof_from_qualities,
        granted_abilities: qualifiers.granted_abilities,
        all_creature_types: qualifiers.all_creature_types,
        leveler_bands: qualifiers.leveler_bands,
        control_change: None,
        station_symbols: None,
    }
}


pub fn build_envelope(
    ctx: &LoweringContext<'_>,
    recipients: RecipientBinding,
    modifier: Modifier,
    qualifiers: ContinuousQualifiers,
) -> LoweringResult<AbilityKind> {
    let base = ContinuousModifier {
        recipients,
        modifier,
    };
    if qualifiers.is_empty() {
        base.validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(AbilityKind::Continuous { modifier: base });
    }
    let qualified = qualified_from_parts(base, qualifiers);
    qualified
        .validate(ctx.schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(AbilityKind::QualifiedContinuous {
        modifier: qualified,
    })
}


pub fn equipped_condition(subject: ConditionSubject) -> PublicCondition {
    PublicCondition::QuantityAtLeast {
        subject,
        quantity: QueryQuantity {
            domain: QueryDomain::AttachedToSource,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Artifact],
                subtypes_any: vec!["equipment".to_string()],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::Count,
        },
        minimum: 1,
    }
}


pub fn enchanted_condition(subject: ConditionSubject) -> PublicCondition {
    PublicCondition::QuantityAtLeast {
        subject,
        quantity: QueryQuantity {
            domain: QueryDomain::AttachedToSource,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Enchantment],
                subtypes_any: vec!["aura".to_string()],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::Count,
        },
        minimum: 1,
    }
}


pub fn merge_conditions(
    first: Option<PublicCondition>,
    second: Option<PublicCondition>,
) -> Option<PublicCondition> {
    match (first, second) {
        (Some(a), Some(b)) => Some(PublicCondition::All {
            conditions: vec![a, b],
        }),
        (Some(a), None) | (None, Some(a)) => Some(a),
        (None, None) => None,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn p19_source_owner_binds_owner_context_controller_not_controller() {
        let (controller, owner) = parse_controller_or_owner("source_owner").expect("source_owner");
        assert_eq!(controller, ControllerRelation::Any);
        assert_eq!(owner, Some(SeatRelation::ContextController));

        // Variants without an ObjectPredicate::owner field must remain fail-closed.
        assert!(parse_controller("source_owner").is_err());

        // Sanity check existing bindings unchanged.
        assert_eq!(
            parse_controller_or_owner("source_controller").expect("source_controller"),
            (ControllerRelation::ContextController, None)
        );
        assert_eq!(
            parse_controller_or_owner("source_opponents").expect("source_opponents"),
            (ControllerRelation::Opponent, None)
        );
        assert_eq!(
            parse_controller_or_owner("any").expect("any"),
            (ControllerRelation::Any, None)
        );
    }
}
