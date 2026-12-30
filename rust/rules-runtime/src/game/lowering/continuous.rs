//! Lower source-bound continuous characteristic abilities into `crate::game::artifacts::*`.
//!
//! Covers anthems, fixed-query keyword/protection/ability grants, public-query and
//! recipient-quantity anthems, public-state conditional modifiers and `EquipGrant`
//! (e.g. `Puresteel Paladin`), attached fixed/quantified/form/color/type/ability/protection
//! modifiers, soulbond paired grants, printed protection, color- and quality-qualified
//! hexproof, Changeling all-creature-types CDAs, CR 711 `leveler-bands-v1`, self-query
//! characteristic modifiers, chosen-color anthems/grants, and unlimited hand size.

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use super::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_i32, exact_str, exact_u32,
    exact_u64, is_version_one, keyword_from_name, mana_color_from_symbol, require_keys,
};
use super::input::{AbilityIR, parse_type_line};
use super::predicates::{lower_object_predicate_ext, normalize_counter_name, parse_card_type};
use super::quantities::{
    lower_counter_kind, lower_modifier_keywords, lower_public_condition_ext, lower_public_query,
};
use crate::game::artifacts::continuous::{
    AttachedFormChange, ContinuousModifier, EquipGrant, GrantedAbility, HexproofQuality,
    LevelerBand, LevelerBands, QualifiedContinuousModifier, RecipientBinding,
    RecipientQuantityKind, RecipientQuantityModifier,
};
use crate::game::artifacts::object_predicate::{
    ControllerRelation, ManaValueFilter, ObjectPredicate,
};
use crate::game::artifacts::protection::ProtectionQuality;
use crate::game::artifacts::quantity::{
    ConditionSubject, PublicCondition, QuantityModifier, QueryDomain, QueryQuantity,
    QueryReduction, is_creature_predicate,
};
use crate::game::artifacts::{AbilityKind, CardType, Keyword, ManaColor};
use crate::game::combat::declaration_rules::DeclarationRestriction;
use crate::game::layers::Modifier;
use crate::game::state::Zone;

const EVENT_EVALUATE: &str = "characteristics.evaluate";
const EVENT_CONTINUOUS: &str = "continuous";

const HANDLER_ANTHEM_V1: &str = "continuous.anthem.power_toughness.v1";
const HANDLER_ANTHEM: &str = "continuous.anthem.fixed-query.v2";
const HANDLER_QUANTIFIED_ANTHEM: &str = "continuous.anthem.live-quantity.v1";
const HANDLER_RECIPIENT_ANTHEM: &str = "continuous.anthem.recipient-quantity.v1";
const HANDLER_ATTACHED: &str = "continuous.attached.fixed-characteristics.v1";
const HANDLER_QUALIFIED_ATTACHED: &str = "continuous.attached.qualified-characteristics.v1";
const HANDLER_PAIRED: &str = "continuous.soulbond.paired-grant.v1";
const HANDLER_CONDITIONAL: &str = "continuous.characteristics.fixed-public-state.v1";
const HANDLER_CONDITIONAL_V2: &str = "continuous.characteristics.fixed-public-state.v2";
const HANDLER_FIXED_SETTING_V1: &str = "continuous.characteristics.fixed-public-setting.v1";
const HANDLER_FIXED_SETTING_V2: &str = "continuous.characteristics.fixed-public-setting.v2";
const HANDLER_KEYWORD_GRANT: &str = "continuous.ability.fixed-query-keyword-grant.v1";
const HANDLER_DISJOINT_NEGATIVE_GRANT: &str =
    "continuous.ability.disjoint-negative-keyword-grant.v1";
const HANDLER_OPPONENT_KEYWORD_PROHIBITION: &str =
    "continuous.ability.opponent-keyword-prohibition.v1";
const HANDLER_FIXED_QUERY_PROTECTION_GRANT: &str =
    "continuous.ability.fixed-query-protection-grant.v2";
const HANDLER_FIXED_QUERY_ABILITY_GRANT: &str = "continuous.ability.fixed-query-grant.v1";
const HANDLER_FIXED_QUERY_CHAR_GRANT: &str = "continuous.characteristics.fixed-query-grant.v1";
const HANDLER_FIXED_QUERY_CHAR_PROTECTION_GRANT: &str =
    "continuous.characteristics.fixed-query-protection-grant.v2";
const HANDLER_CHOSEN_DESIGNATION: &str = "continuous.characteristics.chosen-designation.v1";
const HANDLER_SELF_QUERY_MODIFIER: &str = "ability.static.query-characteristic-modifier.v1";
const HANDLER_LEVELER_BANDS: &str = "continuous.characteristics.leveler-bands.v1";
const HANDLER_COMPONENT_SCOPE: &str = "ability.static.component-scope.v1";
const HANDLER_BOUND_DECLARATION_RULES: &str = "ability.static.bound-declaration-rules.v1";
const HANDLER_DECLARATION_COMPONENT: &str = "ability.static.declaration-restriction-component.v1";
const HANDLER_UNLIMITED_HAND_SIZE: &str = "rule.cleanup.no-maximum-hand-size.v1";
const HANDLER_PRINTED_PROTECTION: &str = "ability.static.protection.v1";
const HANDLER_PRINTED_WARD: &str = "ability.trigger.ward.v1";
const HANDLER_PRINTED_WARD_NONMANA: &str = "ability.trigger.ward.fixed-nonmana.v1";
const HANDLER_PRINTED_WARD_SACRIFICE: &str = "ability.trigger.ward.fixed-sacrifice.v1";
const HANDLER_PRINTED_TOXIC: &str = "ability.static.toxic.v1";
const HANDLER_PRINTED_FLANKING: &str = "ability.trigger.flanking.v1";
const HANDLER_CHANGELING: &str = "ability.static.all-creature-types-characteristic-definition.v1";

const CAP_FIXED_ANTHEM: &str = "continuous.power_toughness.fixed_anthem";
const CAP_QUANTIFIED_ANTHEM: &str = "continuous.power_toughness.live_quantity";
const CAP_RECIPIENT_ANTHEM: &str = "continuous.power_toughness.recipient_quantity";
const CAP_KEYWORD_GRANT: &str = "continuous.ability.fixed_query_keyword_grant";
const CAP_FIXED_QUERY_GRANT: &str = "continuous.ability.fixed_query_grant";
const CAP_CHOSEN_DESIGNATION: &str = "continuous.characteristics.chosen_designation";
const CAP_UNLIMITED_HAND_SIZE: &str = "hand.cleanup.no_maximum";
const CAP_ATTACHED_FIXED: &str = "continuous.attached.fixed_characteristics";
const CAP_QUALIFIED_ATTACHED: &str = "continuous.attached.qualified_characteristics";
const CAP_SOULBOND_GRANT: &str = "continuous.soulbond.paired_grant";
const CAP_SOULBOND_PAIRING: &str = "pairing.soulbond";
const CAP_CONDITIONAL: &str = "continuous.characteristics.fixed_public_state";
const CAP_CONDITIONAL_GRANT: &str = "continuous.ability.fixed_public_state_grant";
const CAP_CONDITIONAL_RECIPIENTS: &str = "continuous.characteristics.conditional_recipients";
const CAP_FIXED_SETTING: &str = "continuous.characteristics.fixed_public_setting";
const CAP_OPPONENT_KEYWORD_PROHIBITION: &str = "continuous.ability.opponent_keyword_prohibition";
const CAP_BOUND_DECLARATION_RULES: &str = "combat.declaration.bound_static_rules";
const CAP_DECLARATION_TYPED: &str = "combat.declaration.typed_components";
const CAP_PROTECTION_DEBT: &str = "protection.typed.debt";
const CAP_HEXPROOF_QUALIFIED: &str = "target.protection.hexproof_qualified";
const CAP_WARD_GENERIC: &str = "trigger.keyword.ward.fixed_generic";
const CAP_WARD_NONMANA: &str = "trigger.keyword.ward.fixed_nonmana";
const CAP_WARD_SACRIFICE: &str = "trigger.keyword.ward.fixed_sacrifice";
const CAP_TOXIC: &str = "damage.result.toxic";
const CAP_FLANKING: &str = "combat.trigger.flanking";
const CAP_QUERY_COUNT_MODIFIER: &str = "continuous.characteristics.query_count_modifier";
const CAP_LEVELER_BANDS: &str = "continuous.characteristics.leveler_bands";
const CAP_CHANGELING: &str = "continuous.characteristics.changeling";

const TEMPLATE_CHANGELING: &str = "changeling-all-creature-types-characteristic-definition-v1";
const TEMPLATE_PRINTED_KEYWORDS: &str = "printed-keyword-list-v1";

const ATTACHMENT_MODIFIER_KEYS: &[&str] = &[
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

const QUERY_MODIFIER_V1_KEYS: &[&str] = &[
    "schema_version",
    "quantity",
    "calculation",
    "power",
    "toughness",
    "minimum_count",
    "add_abilities",
];

const QUERY_MODIFIER_V2_KEYS: &[&str] = &[
    "schema_version",
    "quantity",
    "calculation",
    "power",
    "toughness",
    "minimum_count",
    "add_abilities",
    "controller_turn_only",
];

const FIXED_QUERY_TARGET_KEYS: &[&str] = &[
    "kind",
    "target_controller",
    "exclude_source",
    "types_all",
    "predicate",
];

const COUNT_QUERY_KEYS: &[&str] = &[
    "counter_name",
    "exclude_attached_object",
    "exclude_source",
    "query",
    "schema_version",
    "scope",
];

const ALL_PLAY_ZONES: &[Zone] = &[
    Zone::Library,
    Zone::Hand,
    Zone::Battlefield,
    Zone::Graveyard,
    Zone::Exile,
    Zone::Stack,
    Zone::Command,
];

#[derive(Default)]
struct ContinuousQualifiers {
    condition: Option<PublicCondition>,
    quantity: Option<QuantityModifier>,
    exclude_recipient_from_quantity: bool,
    recipient_quantity: Option<RecipientQuantityModifier>,
    protection: Vec<ProtectionQuality>,
    form: Option<AttachedFormChange>,
    form_changes: Vec<AttachedFormChange>,
    hexproof_from: Vec<ManaColor>,
    hexproof_from_qualities: Vec<HexproofQuality>,
    granted_abilities: Vec<GrantedAbility>,
    all_creature_types: bool,
    leveler_bands: Option<LevelerBands>,
}

impl ContinuousQualifiers {
    fn is_empty(&self) -> bool {
        self.condition.is_none()
            && self.quantity.is_none()
            && !self.exclude_recipient_from_quantity
            && self.recipient_quantity.is_none()
            && self.protection.is_empty()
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
enum RecipientKind {
    Battlefield,
    BattlefieldOfChosenColor,
}

fn has_exact_keys<'a>(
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

fn parse_fragment<'a>(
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

fn require_static_shell_in(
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

fn require_static_shell(ability: &AbilityIR, expected_event: &str) -> LoweringResult<()> {
    require_static_shell_in(ability, expected_event, "battlefield")
}

fn require_handler<'a>(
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

fn require_capabilities(ability: &AbilityIR, required: &[&str]) -> LoweringResult<()> {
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

fn source_face_types(ctx: &LoweringContext<'_>) -> LoweringResult<(Vec<String>, Vec<String>)> {
    let face = ctx
        .face
        .ok_or_else(|| LoweringError::native("continuous source requires its verified printed face"))?;
    let (_supertypes, types, subtypes) = parse_type_line(&face.type_line);
    Ok((types, subtypes))
}

fn is_attached_source(ctx: &LoweringContext<'_>) -> LoweringResult<bool> {
    let (card_types, subtypes) = source_face_types(ctx)?;
    let equipment = card_types.iter().any(|t| t == "artifact")
        && subtypes.iter().any(|s| s == "equipment");
    let aura = ctx.schema_version >= 3
        && card_types.iter().any(|t| t == "enchantment")
        && subtypes.iter().any(|s| s == "aura");
    Ok(equipment || aura)
}

fn parse_controller(raw: &str) -> LoweringResult<ControllerRelation> {
    match raw {
        "any" => Ok(ControllerRelation::Any),
        "source_controller" => Ok(ControllerRelation::ContextController),
        "source_opponents" => Ok(ControllerRelation::Opponent),
        "source_owner" => Err(LoweringError::native(
            "source_owner continuous recipient awaits ControllerRelation::Owner",
        )),
        _ => Err(LoweringError::native(
            "unsupported fixed-query continuous recipient",
        )),
    }
}

fn parse_non_colorless_color(symbol: &str, label: &str) -> LoweringResult<ManaColor> {
    let color = mana_color_from_symbol(symbol)
        .ok_or_else(|| LoweringError::native(format!("{label}: unsupported color {symbol:?}")))?;
    if color == ManaColor::Colorless {
        return Err(LoweringError::native(format!(
            "{label}: colorless is not a valid color"
        )));
    }
    Ok(color)
}

fn empty_modifier() -> Modifier {
    Modifier {
        power: 0,
        toughness: 0,
        keywords: Vec::new(),
    }
}

fn bare_creature_predicate() -> ObjectPredicate {
    ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        ..ObjectPredicate::default()
    }
}

fn all_zones_predicate() -> ObjectPredicate {
    ObjectPredicate {
        zones: ALL_PLAY_ZONES.to_vec(),
        ..ObjectPredicate::default()
    }
}

fn source_object_recipient() -> RecipientBinding {
    RecipientBinding::SourceObject {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            ..ObjectPredicate::default()
        },
    }
}

fn build_modifier(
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
        power,
        toughness,
        keywords,
    })
}

fn build_envelope(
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
    let qualified = QualifiedContinuousModifier {
        base,
        condition: qualifiers.condition,
        quantity: qualifiers.quantity,
        exclude_recipient_from_quantity: qualifiers.exclude_recipient_from_quantity,
        recipient_quantity: qualifiers.recipient_quantity,
        protection: qualifiers.protection,
        declaration_rules: Vec::new(),
        form: qualifiers.form,
        form_changes: qualifiers.form_changes,
        hexproof_from: qualifiers.hexproof_from,
        hexproof_from_qualities: qualifiers.hexproof_from_qualities,
        granted_abilities: qualifiers.granted_abilities,
        all_creature_types: qualifiers.all_creature_types,
        leveler_bands: qualifiers.leveler_bands,
    };
    qualified
        .validate(ctx.schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(AbilityKind::QualifiedContinuous {
        modifier: qualified,
    })
}

fn equipped_condition(subject: ConditionSubject) -> PublicCondition {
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

/// Fold a singleton `subtypes_all` into `subtypes_any` when `subtypes_any` is empty,
/// matching `lowering::quantities::lower_quantity_predicate`.
fn fold_singleton_subtypes_all(raw: &Value) -> LoweringResult<Option<Value>> {
    let Some(map) = raw.as_object() else {
        return Ok(None);
    };
    let Some(subtypes_all) = map.get("subtypes_all").and_then(Value::as_array) else {
        return Ok(None);
    };
    if subtypes_all.is_empty() {
        return Ok(None);
    }
    let has_subtypes_any = map
        .get("subtypes_any")
        .and_then(Value::as_array)
        .is_some_and(|values| !values.is_empty());
    if subtypes_all.len() != 1 || has_subtypes_any {
        return Err(LoweringError::native(
            "continuous predicate supports a singleton required subtype or a subtype union",
        ));
    }
    let mut cloned = map.clone();
    cloned.insert("subtypes_any".to_string(), Value::Array(subtypes_all.clone()));
    cloned.insert("subtypes_all".to_string(), Value::Array(Vec::new()));
    Ok(Some(Value::Object(cloned)))
}

fn lower_continuous_query(raw: &Value, schema_version: u16) -> LoweringResult<QueryQuantity> {
    if let Ok(quantity) = lower_public_query(raw, schema_version) {
        return Ok(quantity);
    }
    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native("unsupported public object-count envelope"))?;
    if !COUNT_QUERY_KEYS
        .iter()
        .all(|key| map.contains_key(*key))
        || map.len() != COUNT_QUERY_KEYS.len()
        || !is_version_one(&map["schema_version"])
        || !map["counter_name"].is_null()
        || exact_bool(
            &map["exclude_attached_object"],
            "quantity.exclude_attached_object",
        )
        .ok()
            != Some(false)
        || exact_str(&map["scope"], "quantity.scope").ok() != Some("opponent_zones")
    {
        return lower_public_query(raw, schema_version);
    }
    let exclude_source = exact_bool(&map["exclude_source"], "quantity.exclude_source")?;
    let raw_query = &map["query"];
    let folded = fold_singleton_subtypes_all(raw_query)?;
    let query_ref = folded.as_ref().unwrap_or(raw_query);
    let predicate = lower_object_predicate_ext(
        query_ref,
        Some(&[Zone::Battlefield]),
        Some(ControllerRelation::Opponent),
        Some(exclude_source),
        schema_version,
        false,
        false,
        false,
    )?;
    let quantity = QueryQuantity {
        domain: QueryDomain::Battlefield,
        predicate,
        reduction: QueryReduction::Count,
    };
    quantity
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(quantity)
}

fn lower_conditional_receiver(
    raw: &Value,
    controller: ControllerRelation,
    exclude_source: bool,
    schema_version: u16,
    allow_token: bool,
) -> LoweringResult<(ObjectPredicate, Option<PublicCondition>)> {
    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native("conditional receiver must be a mapping"))?;
    let mut condition = None;
    let mut working = if let Some(state_val) = map.get("state_predicate") {
        if !state_val.is_null() {
            let state = state_val.as_object().ok_or_else(|| {
                LoweringError::native("unrepresented stable attachment condition on recipient")
            })?;
            let is_equipped = state.get("equipped").and_then(Value::as_bool) == Some(true)
                && state.iter().all(|(key, value)| match key.as_str() {
                    "equipped" => true,
                    "entered_this_turn" => value.as_bool() == Some(false),
                    _ => value.is_null(),
                });
            if !is_equipped {
                return Err(LoweringError::native(
                    "unrepresented stable attachment condition on recipient",
                ));
            }
            let mut cloned = map.clone();
            cloned.insert("state_predicate".to_string(), Value::Null);
            condition = Some(equipped_condition(ConditionSubject::Recipient));
            Value::Object(cloned)
        } else {
            raw.clone()
        }
    } else {
        raw.clone()
    };

    if let Some(folded) = fold_singleton_subtypes_all(&working)? {
        working = folded;
    }

    let predicate = lower_object_predicate_ext(
        &working,
        Some(&[Zone::Battlefield]),
        Some(controller),
        Some(exclude_source),
        schema_version,
        allow_token,
        false,
        false,
    )?;
    if predicate.power.is_some() {
        return Err(LoweringError::native(
            "live recipient needs earlier-stage facts",
        ));
    }
    Ok((predicate, condition))
}

fn lower_receivers(
    ctx: &LoweringContext<'_>,
    condition: &Value,
    recipient_kind: RecipientKind,
    allow_token: bool,
    require_creature: bool,
) -> LoweringResult<(RecipientBinding, Option<PublicCondition>)> {
    let map = has_exact_keys(
        condition,
        &["target_controller", "predicate", "exclude_source"],
        "unsupported fixed-query continuous recipient",
    )?;
    let controller = parse_controller(exact_str(&map["target_controller"], "target_controller")?)?;
    let exclude_source = exact_bool(&map["exclude_source"], "exclude_source")?;
    let (predicate, guard) = if ctx.schema_version >= 3 {
        lower_conditional_receiver(
            &map["predicate"],
            controller,
            exclude_source,
            ctx.schema_version,
            allow_token,
        )?
    } else {
        let folded = fold_singleton_subtypes_all(&map["predicate"])?;
        let query_ref = folded.as_ref().unwrap_or(&map["predicate"]);
        let predicate = lower_object_predicate_ext(
            query_ref,
            Some(&[Zone::Battlefield]),
            Some(controller),
            Some(exclude_source),
            ctx.schema_version,
            false,
            false,
            false,
        )?;
        (predicate, None)
    };
    if predicate.power.is_some() || (require_creature && !is_creature_predicate(&predicate)) {
        return Err(LoweringError::native(
            "fixed modifier needs an earlier-stage creature predicate",
        ));
    }
    let binding = match recipient_kind {
        RecipientKind::Battlefield => RecipientBinding::Battlefield { predicate },
        RecipientKind::BattlefieldOfChosenColor => {
            RecipientBinding::BattlefieldOfChosenColor { predicate }
        }
    };
    Ok((binding, guard))
}

#[allow(clippy::too_many_arguments)]
fn lower_fixed_query_modifier(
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
) -> LoweringResult<AbilityKind> {
    let changes_stats = power != 0 || toughness != 0;
    if changes_stats {
        require_capabilities(ability, &[CAP_FIXED_ANTHEM])?;
    }
    let (recipients, guard) =
        lower_receivers(ctx, condition, recipient_kind, allow_token, changes_stats)?;
    if extra_condition.is_some() && guard.is_some() {
        return Err(LoweringError::native(
            "fixed-query modifier carries both a recipient guard and an outer public condition",
        ));
    }
    let effective_condition = extra_condition.or(guard);
    let modifier = build_modifier(power, toughness, keywords, &protection, &granted_abilities)?;
    build_envelope(
        ctx,
        recipients,
        modifier,
        ContinuousQualifiers {
            condition: effective_condition,
            protection,
            granted_abilities,
            ..ContinuousQualifiers::default()
        },
    )
}

fn lower_fixed_query_target(
    target: &Value,
    required_controller: Option<&str>,
    require_exclude_source: Option<bool>,
) -> LoweringResult<Value> {
    let map = has_exact_keys(
        target,
        FIXED_QUERY_TARGET_KEYS,
        "unsupported fixed-query public-state target",
    )?;
    if exact_str(&map["kind"], "target.kind")? != "fixed_query" {
        return Err(LoweringError::native(
            "unsupported fixed-query public-state target",
        ));
    }
    if let Some(expected_ctrl) = required_controller {
        if exact_str(&map["target_controller"], "target.target_controller")? != expected_ctrl {
            return Err(LoweringError::native(
                "conditional fixed-query target lost its required controller scope",
            ));
        }
    }
    if let Some(expected_excl) = require_exclude_source {
        if exact_bool(&map["exclude_source"], "target.exclude_source")? != expected_excl {
            return Err(LoweringError::native(
                "conditional fixed-query target lost its source exclusion",
            ));
        }
    }
    let types_all = map["types_all"].as_array().ok_or_else(|| {
        LoweringError::native("conditional fixed-query target carries unsupported outer types_all")
    })?;
    if !types_all.is_empty() {
        return Err(LoweringError::native(
            "conditional fixed-query target carries unsupported outer types_all",
        ));
    }
    let mut query = Map::new();
    query.insert(
        "target_controller".to_string(),
        map["target_controller"].clone(),
    );
    query.insert("predicate".to_string(), map["predicate"].clone());
    query.insert("exclude_source".to_string(), map["exclude_source"].clone());
    Ok(Value::Object(query))
}

fn lower_protection_quality(fragment: &Value) -> LoweringResult<ProtectionQuality> {
    let value = parse_fragment(
        fragment,
        "protection",
        "unsupported continuous granted ability fragment",
    )?
    .as_object()
    .ok_or_else(|| LoweringError::native("protection fragment value must be an object"))?;

    if value.len() == 3
        && value.contains_key("quality")
        && value.contains_key("quality_kind")
        && value.contains_key("schema_version")
    {
        let version = exact_u64(&value["schema_version"], "protection.schema_version")?;
        let quality_kind = exact_str(&value["quality_kind"], "quality_kind")?;
        if version == 1 && quality_kind == "card_type" {
            return match exact_str(&value["quality"], "protection card_type quality")? {
                "creature" => Ok(ProtectionQuality::Creature),
                "artifact" => Ok(ProtectionQuality::Artifact),
                "instant" => Ok(ProtectionQuality::Instant),
                "sorcery" => Ok(ProtectionQuality::Sorcery),
                "planeswalker" => Ok(ProtectionQuality::Planeswalker),
                other => Err(LoweringError::native(format!(
                    "protection card_type {other:?} is outside ProtectionQuality"
                ))),
            };
        }
        if version == 1 && quality_kind == "color" {
            let raw_color = exact_str(&value["quality"], "protection color quality")?;
            let color = parse_non_colorless_color(raw_color, "protection color")?;
            return Ok(ProtectionQuality::Color(color));
        }
        if matches!(version, 1 | 4) && quality_kind == "player" {
            return Ok(ProtectionQuality::Player);
        }
        if version == 1 && quality_kind == "all_colors" {
            return Ok(ProtectionQuality::AllColors);
        }
    }

    if value.len() == 4
        && value.contains_key("quality")
        && value.contains_key("quality_kind")
        && value.contains_key("schema_version")
        && value.contains_key("source_predicate")
        && value["quality"].is_null()
        && value["quality_kind"].as_str() == Some("predicate")
        && value["schema_version"].as_u64() == Some(2)
    {
        let pred = value["source_predicate"].as_object().ok_or_else(|| {
            LoweringError::native("protection source_predicate must be an object")
        })?;
        let base_empty = pred.len() == 6
            && pred
                .get("excluded_subtypes")
                .and_then(Value::as_array)
                .is_some_and(Vec::is_empty)
            && pred
                .get("subtypes_all")
                .and_then(Value::as_array)
                .is_some_and(Vec::is_empty)
            && pred
                .get("supertypes_all")
                .and_then(Value::as_array)
                .is_some_and(Vec::is_empty)
            && pred
                .get("types_all")
                .and_then(Value::as_array)
                .is_some_and(Vec::is_empty);
        if base_empty && pred.get("minimum_mana_value").is_some_and(Value::is_null) {
            match pred.get("color_count").and_then(Value::as_str) {
                Some("multicolored") => return Ok(ProtectionQuality::Multicolored),
                Some("monocolored") => return Ok(ProtectionQuality::Monocolored),
                Some("all_colors") => return Ok(ProtectionQuality::AllColors),
                _ => {}
            }
        }
        if base_empty && pred.get("color_count").is_some_and(Value::is_null) {
            if let Some(min_mv) = pred
                .get("minimum_mana_value")
                .filter(|v| !v.is_null())
            {
                let minimum = exact_u32(min_mv, "protection.minimum_mana_value")?;
                return Ok(ProtectionQuality::ManaValue(ManaValueFilter::AtLeast(
                    minimum,
                )));
            }
        }
    }

    Err(LoweringError::native(
        "protection quality is outside the fixed native source predicates",
    ))
}

fn lower_granted_ability_fragment(fragment: &Value) -> LoweringResult<GrantedAbility> {
    let map = has_exact_keys(
        fragment,
        &["kind", "value"],
        "unsupported continuous granted ability fragment",
    )?;
    let kind = exact_str(&map["kind"], "fragment.kind")?;
    let val = &map["value"];
    match kind {
        "toxic" => {
            let obj = has_exact_keys(val, &["schema_version", "value"], "toxic fragment")?;
            if !is_version_one(&obj["schema_version"]) {
                return Err(LoweringError::native("unsupported toxic fragment version"));
            }
            let value = exact_u32(&obj["value"], "toxic.value")?;
            let ability = GrantedAbility::Toxic { value };
            ability
                .validate()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            Ok(ability)
        }
        "ward" => {
            let obj = val
                .as_object()
                .ok_or_else(|| LoweringError::native("ward fragment value must be an object"))?;
            let version = exact_u64(
                obj.get("schema_version").unwrap_or(&Value::Null),
                "ward.schema_version",
            )?;
            let ability = match version {
                1 => {
                    let obj =
                        has_exact_keys(val, &["schema_version", "generic_cost"], "ward v1 fragment")?;
                    let mana_cost = exact_u32(&obj["generic_cost"], "ward.generic_cost")?;
                    GrantedAbility::WardGeneric { mana_cost }
                }
                2 => {
                    let obj = has_exact_keys(
                        val,
                        &["schema_version", "generic_cost", "life_payment", "discard_cards"],
                        "ward v2 fragment",
                    )?;
                    if !obj["generic_cost"].is_null()
                        || exact_u64(&obj["discard_cards"], "ward.discard_cards")? != 0
                    {
                        return Err(LoweringError::native("unsupported ward v2 payment shape"));
                    }
                    let life = exact_u32(&obj["life_payment"], "ward.life_payment")?;
                    GrantedAbility::WardLife { life }
                }
                3 => {
                    let obj = has_exact_keys(
                        val,
                        &["schema_version", "sacrifice_scope"],
                        "ward v3 fragment",
                    )?;
                    if exact_str(&obj["sacrifice_scope"], "ward.sacrifice_scope")? != "permanent" {
                        return Err(LoweringError::native(
                            "unsupported ward v3 sacrifice scope",
                        ));
                    }
                    GrantedAbility::WardSacrificePermanent
                }
                _ => {
                    return Err(LoweringError::native(format!(
                        "unsupported ward fragment version {version}"
                    )));
                }
            };
            ability
                .validate()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            Ok(ability)
        }
        "activated_mana" | "mana_ability" => {
            let obj = val
                .as_object()
                .ok_or_else(|| LoweringError::native("granted mana fragment must be an object"))?;
            let raw_colors = obj
                .get("colors")
                .and_then(Value::as_array)
                .ok_or_else(|| LoweringError::native("granted mana fragment requires colors"))?;
            let mut colors = Vec::with_capacity(raw_colors.len());
            for raw in raw_colors {
                let sym = exact_str(raw, "mana.colors[]")?;
                let color = mana_color_from_symbol(sym).ok_or_else(|| {
                    LoweringError::native(format!("unsupported granted mana color {sym:?}"))
                })?;
                if !colors.contains(&color) {
                    colors.push(color);
                }
            }
            let ability = GrantedAbility::ActivatedManaTap { colors };
            ability
                .validate()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            Ok(ability)
        }
        "keyword" | "granted_keyword" => {
            let name = match val {
                Value::String(s) => s.as_str(),
                Value::Object(obj) => exact_str(
                    obj.get("keyword").unwrap_or(&Value::Null),
                    "granted_keyword.keyword",
                )?,
                _ => {
                    return Err(LoweringError::native(
                        "granted keyword fragment must be a string or object",
                    ));
                }
            };
            let kw = keyword_from_name(name).ok_or_else(|| {
                LoweringError::native(format!("unsupported granted keyword {name:?}"))
            })?;
            Ok(GrantedAbility::Keyword(kw))
        }
        "flash" => Ok(GrantedAbility::Flash),
        "tap_activated" | "granted_activated" => {
            let obj = val.as_object().ok_or_else(|| {
                LoweringError::native("granted tap ability fragment must be an object")
            })?;
            let label = exact_str(
                obj.get("label")
                    .or_else(|| obj.get("display_text"))
                    .unwrap_or(&Value::Null),
                "granted_activated.label",
            )?;
            let ability = GrantedAbility::TapActivated {
                label: label.trim().to_string(),
            };
            ability
                .validate()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            Ok(ability)
        }
        other => Err(LoweringError::native(format!(
            "unsupported continuous granted ability fragment kind {other:?}"
        ))),
    }
}

fn is_fragment_marker_label(label: &str) -> bool {
    let lower = label.to_ascii_lowercase();
    lower == "protection"
        || lower == "flash"
        || lower.starts_with("toxic ")
        || lower.starts_with("ward {")
        || lower.starts_with("ward—")
        || lower.starts_with("ward-")
}

fn lower_attached_grants(
    add_abilities: &Value,
    add_ability_fragments: &Value,
    schema_version: u16,
) -> LoweringResult<(Vec<Keyword>, Vec<ProtectionQuality>, Vec<GrantedAbility>)> {
    let keywords_arr = add_abilities.as_array().ok_or_else(|| {
        LoweringError::native("continuous grant requires typed keywords and ability fragments")
    })?;
    let fragments_arr = add_ability_fragments.as_array().ok_or_else(|| {
        LoweringError::native("continuous grant requires typed keywords and ability fragments")
    })?;

    let protection_marker_count = keywords_arr
        .iter()
        .filter(|entry| entry.as_str() == Some("Protection"))
        .count();

    let mut protection = Vec::new();
    let mut granted_abilities = Vec::new();
    let mut has_protection_fragment = false;
    for fragment in fragments_arr {
        if fragment.get("kind").and_then(Value::as_str) == Some("protection") {
            has_protection_fragment = true;
            if schema_version < 4 || protection_marker_count != 1 {
                return Err(LoweringError::native(
                    "continuous protection marker must match a typed V4 grant",
                ));
            }
            let quality = lower_protection_quality(fragment)?;
            if protection.contains(&quality) {
                return Err(LoweringError::native(
                    "continuous grant repeats a protection quality",
                ));
            }
            protection.push(quality);
        } else {
            if schema_version < 6 {
                return Err(LoweringError::native(
                    "non-protection granted ability fragment requires schema-v6",
                ));
            }
            let ability = lower_granted_ability_fragment(fragment)?;
            if !granted_abilities.contains(&ability) {
                granted_abilities.push(ability);
            }
        }
    }
    if protection_marker_count > 0 && !has_protection_fragment {
        return Err(LoweringError::native(
            "continuous protection marker must match a typed V4 grant",
        ));
    }

    let mut plain_keywords = Vec::new();
    for entry in keywords_arr {
        let label = exact_str(entry, "add_abilities[]")?;
        if label.eq_ignore_ascii_case("flash") {
            if schema_version < 6 {
                return Err(LoweringError::native("granted Flash requires schema-v6"));
            }
            if !granted_abilities.contains(&GrantedAbility::Flash) {
                granted_abilities.push(GrantedAbility::Flash);
            }
            continue;
        }
        if is_fragment_marker_label(label) {
            continue;
        }
        plain_keywords.push(entry.clone());
    }

    let keywords = lower_modifier_keywords(&Value::Array(plain_keywords), schema_version)?;
    Ok((keywords, protection, granted_abilities))
}

fn fragment_kinds(fragments: &[Value]) -> Vec<String> {
    let mut kinds: BTreeSet<String> = BTreeSet::new();
    for fragment in fragments {
        if let Some(kind) = fragment.get("kind").and_then(Value::as_str) {
            kinds.insert(kind.to_string());
        }
    }
    kinds.into_iter().collect()
}

fn single_subtype(operand: &Value, expected_op: &str) -> LoweringResult<String> {
    let map = has_exact_keys(
        operand,
        &["field", "op", "values"],
        "attached form needs one explicit creature subtype",
    )?;
    if exact_str(&map["field"], "type_op.field")? != "subtypes"
        || exact_str(&map["op"], "type_op.op")? != expected_op
    {
        return Err(LoweringError::native(
            "attached form needs one explicit creature subtype",
        ));
    }
    let values = map["values"].as_array().ok_or_else(|| {
        LoweringError::native("attached form needs one explicit creature subtype")
    })?;
    if values.len() != 1 {
        return Err(LoweringError::native(
            "attached form needs one explicit creature subtype",
        ));
    }
    let raw = exact_str(&values[0], "attached creature subtype")?;
    if raw.is_empty() || raw != raw.trim() {
        return Err(LoweringError::native("unsupported attached creature subtype"));
    }
    Ok(raw.to_lowercase())
}

fn is_empty_array(value: &Value) -> bool {
    value.as_array().is_some_and(Vec::is_empty)
}

fn require_attachment_defaults(
    modifier: &Map<String, Value>,
    skip: &[&str],
    label: &str,
) -> LoweringResult<()> {
    let check = |key: &str, ok: bool| -> LoweringResult<()> {
        if skip.contains(&key) || ok {
            Ok(())
        } else {
            Err(LoweringError::native(format!("{label} ({key})")))
        }
    };
    check("add_rules_text", is_empty_array(&modifier["add_rules_text"]))?;
    check("base_power", modifier["base_power"].is_null())?;
    check("base_toughness", modifier["base_toughness"].is_null())?;
    check(
        "color_operations",
        is_empty_array(&modifier["color_operations"]),
    )?;
    check("quantity", modifier["quantity"].is_null())?;
    check(
        "quantity_power",
        modifier["quantity_power"].as_i64() == Some(0),
    )?;
    check(
        "quantity_toughness",
        modifier["quantity_toughness"].as_i64() == Some(0),
    )?;
    check(
        "remove_abilities",
        is_empty_array(&modifier["remove_abilities"]),
    )?;
    check(
        "remove_all_abilities",
        modifier["remove_all_abilities"].as_bool() == Some(false),
    )?;
    check(
        "type_operations",
        is_empty_array(&modifier["type_operations"]),
    )?;
    Ok(())
}

fn lower_type_operation(operand: &Value) -> LoweringResult<Vec<AttachedFormChange>> {
    let map = has_exact_keys(
        operand,
        &["field", "op", "values"],
        "unsupported attached type operation",
    )?;
    let field = exact_str(&map["field"], "type_op.field")?;
    let op = exact_str(&map["op"], "type_op.op")?;
    let values = map["values"]
        .as_array()
        .ok_or_else(|| LoweringError::native("attached type_op.values must be an array"))?;
    match (field, op) {
        ("subtypes", "add_all_creature_types" | "all_creature_types") => {
            Ok(vec![AttachedFormChange::AllCreatureTypes])
        }
        ("subtypes", "set_types")
            if values.len() == 1
                && values[0]
                    .as_str()
                    .is_some_and(|s| s.eq_ignore_ascii_case("all_creature_types")) =>
        {
            Ok(vec![AttachedFormChange::AllCreatureTypes])
        }
        ("subtypes", "add_types") => {
            let mut out = Vec::with_capacity(values.len());
            for val in values {
                let raw = exact_str(val, "subtype")?;
                if raw.trim().is_empty() || raw != raw.trim() {
                    return Err(LoweringError::native("unsupported attached creature subtype"));
                }
                out.push(AttachedFormChange::AddCreatureSubtype {
                    subtype: raw.to_lowercase(),
                });
            }
            Ok(out)
        }
        ("card_types", "add_types") => {
            let mut out = Vec::with_capacity(values.len());
            for val in values {
                let card_type = parse_card_type(&exact_str(val, "card_type")?.to_lowercase())?;
                out.push(AttachedFormChange::AddCardType { card_type });
            }
            Ok(out)
        }
        ("card_types", "set_types") => {
            let mut card_types = Vec::with_capacity(values.len());
            for val in values {
                let card_type = parse_card_type(&exact_str(val, "card_type")?.to_lowercase())?;
                if !card_types.contains(&card_type) {
                    card_types.push(card_type);
                }
            }
            Ok(vec![AttachedFormChange::SetCardTypes { card_types }])
        }
        _ => Err(LoweringError::native(format!(
            "unsupported attached type operation ({field}, {op})"
        ))),
    }
}

fn lower_color_operation(operand: &Value) -> LoweringResult<Vec<AttachedFormChange>> {
    let color_op = operand
        .as_object()
        .ok_or_else(|| LoweringError::native("attached form color operation must be an object"))?;
    let op = exact_str(
        color_op.get("op").unwrap_or(&Value::Null),
        "color_op.op",
    )?;
    if op == "remove_all_colors" {
        if let Some(vals) = color_op.get("values") {
            if !vals.as_array().is_some_and(Vec::is_empty) {
                return Err(LoweringError::native(
                    "remove_all_colors cannot carry values",
                ));
            }
        }
        return Ok(vec![AttachedFormChange::SetColors { colors: Vec::new() }]);
    }
    let color_op = has_exact_keys(
        operand,
        &["op", "values"],
        "attached form color operation",
    )?;
    let values = color_op["values"]
        .as_array()
        .ok_or_else(|| LoweringError::native("attached color_op.values must be an array"))?;
    match op {
        "add_colors" => {
            let mut out = Vec::with_capacity(values.len());
            for val in values {
                let sym = exact_str(val, "color_op value")?;
                out.push(AttachedFormChange::AddColor {
                    color: parse_non_colorless_color(sym, "attached color addition")?,
                });
            }
            Ok(out)
        }
        "set_colors" => {
            let mut colors = Vec::with_capacity(values.len());
            for val in values {
                let sym = exact_str(val, "color_op value")?;
                let color = parse_non_colorless_color(sym, "attached color setting")?;
                if !colors.contains(&color) {
                    colors.push(color);
                }
            }
            Ok(vec![AttachedFormChange::SetColors { colors }])
        }
        _ => Err(LoweringError::native(format!(
            "unsupported attached color operation {op:?}"
        ))),
    }
}

fn parse_form_changes_and_grants(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<(
    i32,
    i32,
    Vec<Keyword>,
    Vec<ProtectionQuality>,
    Vec<GrantedAbility>,
    Vec<AttachedFormChange>,
)> {
    let type_ops = map["type_operations"]
        .as_array()
        .ok_or_else(|| LoweringError::native("continuous form requires ordered type_operations"))?;
    let colors = map["color_operations"]
        .as_array()
        .ok_or_else(|| LoweringError::native("continuous form requires ordered color_operations"))?;
    let remove_all = exact_bool(&map["remove_all_abilities"], "remove_all_abilities")?;
    let remove_abilities = map["remove_abilities"]
        .as_array()
        .ok_or_else(|| LoweringError::native("continuous form remove_abilities must be an array"))?;
    let power = exact_i32(&map["power"], "power")?;
    let toughness = exact_i32(&map["toughness"], "toughness")?;

    let mut form_changes = Vec::new();
    for op in type_ops {
        form_changes.extend(lower_type_operation(op)?);
    }
    for op in colors {
        form_changes.extend(lower_color_operation(op)?);
    }
    if remove_all {
        form_changes.push(AttachedFormChange::RemoveAllAbilities);
    }
    if !remove_abilities.is_empty() {
        let mut keywords = Vec::with_capacity(remove_abilities.len());
        for entry in remove_abilities {
            let name = exact_str(entry, "remove_abilities[]")?;
            let kw = keyword_from_name(name).ok_or_else(|| {
                LoweringError::native(format!("unsupported removed keyword {name:?}"))
            })?;
            if !keywords.contains(&kw) {
                keywords.push(kw);
            }
        }
        form_changes.push(AttachedFormChange::RemoveKeywords { keywords });
    }
    match (map["base_power"].is_null(), map["base_toughness"].is_null()) {
        (true, true) => {}
        (false, false) => {
            let base_power = exact_i32(&map["base_power"], "base_power")?;
            let base_toughness = exact_i32(&map["base_toughness"], "base_toughness")?;
            form_changes.push(AttachedFormChange::SetBasePowerToughness {
                base_power,
                base_toughness,
            });
        }
        _ => {
            return Err(LoweringError::native(
                "base P/T override requires both base_power and base_toughness",
            ));
        }
    }
    let (keywords, protection, granted_abilities) = lower_attached_grants(
        &map["add_abilities"],
        &map["add_ability_fragments"],
        schema_version,
    )?;
    Ok((
        power,
        toughness,
        keywords,
        protection,
        granted_abilities,
        form_changes,
    ))
}

fn lower_attached_form(
    ctx: &LoweringContext<'_>,
    recipients: RecipientBinding,
    modifier: &Value,
) -> LoweringResult<AbilityKind> {
    let is_attached = is_attached_source(ctx)?;
    let map = has_exact_keys(
        modifier,
        ATTACHMENT_MODIFIER_KEYS,
        "earlier form needs its exact authored attachment modifier envelope",
    )?;
    if !is_attached || !map["quantity"].is_null() {
        return Err(LoweringError::native(
            "earlier form needs its exact authored attachment modifier envelope",
        ));
    }
    require_attachment_defaults(
        map,
        &[
            "base_power",
            "base_toughness",
            "color_operations",
            "remove_abilities",
            "remove_all_abilities",
            "type_operations",
        ],
        "attached form carries additional unsupported modifier operands",
    )?;
    let type_ops = map["type_operations"]
        .as_array()
        .ok_or_else(|| LoweringError::native("attached form requires its ordered operations"))?;
    let colors = map["color_operations"]
        .as_array()
        .ok_or_else(|| LoweringError::native("attached form requires its ordered operations"))?;
    let remove_all = exact_bool(&map["remove_all_abilities"], "remove_all_abilities")?;
    let remove_abilities = map["remove_abilities"]
        .as_array()
        .ok_or_else(|| LoweringError::native("attached form remove_abilities must be an array"))?;

    // Fast path: single subtype addition with optional stats/keywords/protection.
    if type_ops.len() == 1
        && !remove_all
        && remove_abilities.is_empty()
        && colors.is_empty()
        && map["base_power"].is_null()
        && map["base_toughness"].is_null()
        && type_ops[0].get("field").and_then(Value::as_str) == Some("subtypes")
    {
        let subtype = single_subtype(&type_ops[0], "add_types")?;
        let (keywords, protection, granted_abilities) = lower_attached_grants(
            &map["add_abilities"],
            &map["add_ability_fragments"],
            ctx.schema_version,
        )?;
        let power = exact_i32(&map["power"], "power")?;
        let toughness = exact_i32(&map["toughness"], "toughness")?;
        let built = build_modifier(power, toughness, keywords, &protection, &granted_abilities)?;
        return build_envelope(
            ctx,
            recipients,
            built,
            ContinuousQualifiers {
                protection,
                granted_abilities,
                form: Some(AttachedFormChange::AddCreatureSubtype { subtype }),
                ..ContinuousQualifiers::default()
            },
        );
    }

    // Fast path: canonical creature replacement form (`Creature <Subtype>`, optional color, base P/T, remove all).
    let first_op_ok = type_ops.first().is_some_and(|op| {
        op.as_object().is_some_and(|obj| {
            obj.len() == 3
                && obj.get("field").and_then(Value::as_str) == Some("card_types")
                && obj.get("op").and_then(Value::as_str) == Some("set_types")
                && obj.get("values").and_then(Value::as_array).is_some_and(|vals| {
                    vals.len() == 1 && vals[0].as_str() == Some("Creature")
                })
        })
    });
    let power = exact_i32(&map["power"], "power")?;
    let toughness = exact_i32(&map["toughness"], "toughness")?;
    if type_ops.len() == 2
        && first_op_ok
        && remove_all
        && remove_abilities.is_empty()
        && is_empty_array(&map["add_abilities"])
        && is_empty_array(&map["add_ability_fragments"])
        && power == 0
        && toughness == 0
        && !map["base_power"].is_null()
        && !map["base_toughness"].is_null()
        && colors.len() <= 1
    {
        if let Ok(subtype) = single_subtype(&type_ops[1], "set_types") {
            let base_power = exact_i32(&map["base_power"], "base_power")?;
            let base_toughness = exact_i32(&map["base_toughness"], "base_toughness")?;
            let color = if colors.is_empty() {
                None
            } else {
                let color_op = has_exact_keys(
                    &colors[0],
                    &["op", "values"],
                    "attached form needs at most one supported color setting",
                )?;
                if exact_str(&color_op["op"], "color_op.op")? != "set_colors" {
                    return Err(LoweringError::native(
                        "attached form needs at most one supported color setting",
                    ));
                }
                let values = color_op["values"].as_array().ok_or_else(|| {
                    LoweringError::native("attached form needs at most one supported color setting")
                })?;
                if values.len() != 1 {
                    return Err(LoweringError::native(
                        "attached form needs at most one supported color setting",
                    ));
                }
                let sym = exact_str(&values[0], "color_op value")?;
                Some(parse_non_colorless_color(sym, "attached form color")?)
            };
            return build_envelope(
                ctx,
                recipients,
                empty_modifier(),
                ContinuousQualifiers {
                    form: Some(AttachedFormChange::CreatureForm {
                        subtype,
                        color,
                        base_power,
                        base_toughness,
                    }),
                    ..ContinuousQualifiers::default()
                },
            );
        }
    }

    // Generalized path: ordered multi-op color/type/subtype/ability/base-PT edits.
    let mut form_changes = Vec::new();
    for op in type_ops {
        form_changes.extend(lower_type_operation(op)?);
    }
    for op in colors {
        form_changes.extend(lower_color_operation(op)?);
    }
    if remove_all {
        form_changes.push(AttachedFormChange::RemoveAllAbilities);
    }
    if !remove_abilities.is_empty() {
        let mut keywords = Vec::with_capacity(remove_abilities.len());
        for entry in remove_abilities {
            let name = exact_str(entry, "remove_abilities[]")?;
            let kw = keyword_from_name(name).ok_or_else(|| {
                LoweringError::native(format!("unsupported removed keyword {name:?}"))
            })?;
            if !keywords.contains(&kw) {
                keywords.push(kw);
            }
        }
        form_changes.push(AttachedFormChange::RemoveKeywords { keywords });
    }
    match (map["base_power"].is_null(), map["base_toughness"].is_null()) {
        (true, true) => {}
        (false, false) => {
            let base_power = exact_i32(&map["base_power"], "base_power")?;
            let base_toughness = exact_i32(&map["base_toughness"], "base_toughness")?;
            form_changes.push(AttachedFormChange::SetBasePowerToughness {
                base_power,
                base_toughness,
            });
        }
        _ => {
            return Err(LoweringError::native(
                "attached base P/T override requires both base_power and base_toughness",
            ));
        }
    }
    if form_changes.is_empty() {
        return Err(LoweringError::native(
            "unsupported attached creature replacement form",
        ));
    }
    let (keywords, protection, granted_abilities) = lower_attached_grants(
        &map["add_abilities"],
        &map["add_ability_fragments"],
        ctx.schema_version,
    )?;
    let built = Modifier {
        power,
        toughness,
        keywords,
    };
    build_envelope(
        ctx,
        recipients,
        built,
        ContinuousQualifiers {
            protection,
            granted_abilities,
            form_changes,
            ..ContinuousQualifiers::default()
        },
    )
}

fn lower_quantified_attached(
    ctx: &LoweringContext<'_>,
    recipients: RecipientBinding,
    modifier: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    let raw_qty = &modifier["quantity"];
    if let Some(counter_name) = raw_qty.get("counter_name").filter(|v| !v.is_null()) {
        return Err(LoweringError::native(format!(
            "attached source-counter quantity {counter_name} requires V6 counter-scaled wire lowering"
        )));
    }
    require_attachment_defaults(
        modifier,
        &["quantity", "quantity_power", "quantity_toughness"],
        "quantified attachment carries unrepresented modifier behavior",
    )?;
    if exact_i32(&modifier["power"], "power")? != 0
        || exact_i32(&modifier["toughness"], "toughness")? != 0
        || !is_empty_array(&modifier["add_ability_fragments"])
        || (ctx.schema_version < 4 && !is_empty_array(&modifier["add_abilities"]))
    {
        return Err(LoweringError::native(
            "quantified attachment carries unrepresented modifier behavior",
        ));
    }
    let power_per = exact_i32(&modifier["quantity_power"], "quantity_power")?;
    let toughness_per = exact_i32(&modifier["quantity_toughness"], "quantity_toughness")?;
    if power_per == 0 && toughness_per == 0 {
        return Err(LoweringError::native(
            "quantified attachment carries unrepresented modifier behavior",
        ));
    }
    let quantity = lower_continuous_query(raw_qty, ctx.schema_version)?;
    if quantity.predicate.power.is_some() {
        return Err(LoweringError::native(
            "attached stat modifier would recurse through completed P/T",
        ));
    }
    let keywords = lower_modifier_keywords(&modifier["add_abilities"], ctx.schema_version)?;
    let scaled = QuantityModifier {
        quantity,
        power_per,
        toughness_per,
    };
    build_envelope(
        ctx,
        recipients,
        Modifier {
            power: 0,
            toughness: 0,
            keywords,
        },
        ContinuousQualifiers {
            quantity: Some(scaled),
            ..ContinuousQualifiers::default()
        },
    )
}

#[allow(clippy::too_many_arguments)]
fn lower_attached_like(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Map<String, Value>,
    expected_relation: &str,
    required_caps: &[&str],
    is_soulbond: bool,
    allow_quantity: bool,
    allow_form: bool,
    allow_protection: bool,
) -> LoweringResult<AbilityKind> {
    require_capabilities(ability, required_caps)?;
    let condition = handler["condition"].as_object().ok_or_else(|| {
        LoweringError::native("unsupported recipient relation for attachment/paired grant")
    })?;
    let relation_ok = condition.len() == 2
        && condition.get("relation").and_then(Value::as_str) == Some(expected_relation)
        && condition
            .get("types_all")
            .and_then(Value::as_array)
            .is_some_and(|types| types.len() == 1 && types[0].as_str() == Some("creature"));
    if !relation_ok {
        return Err(LoweringError::native(format!(
            "unsupported recipient relation {expected_relation:?}"
        )));
    }
    let recipients = if is_soulbond {
        RecipientBinding::SoulbondPair {
            predicate: bare_creature_predicate(),
        }
    } else {
        RecipientBinding::AttachedObject {
            predicate: bare_creature_predicate(),
        }
    };

    let modifier_val = &handler["modifier"];
    let modifier = has_exact_keys(
        modifier_val,
        ATTACHMENT_MODIFIER_KEYS,
        "unsupported additional modifier fields for attached/paired grant",
    )?;

    if allow_quantity && ctx.schema_version >= 3 && !modifier["quantity"].is_null() {
        return lower_quantified_attached(ctx, recipients, modifier);
    }
    if allow_form
        && ctx.schema_version >= 6
        && (!is_empty_array(&modifier["type_operations"])
            || !is_empty_array(&modifier["color_operations"])
            || !is_empty_array(&modifier["remove_abilities"])
            || !modifier["base_power"].is_null()
            || !modifier["base_toughness"].is_null()
            || modifier["remove_all_abilities"].as_bool() == Some(true))
    {
        return lower_attached_form(ctx, recipients, modifier_val);
    }
    require_attachment_defaults(
        modifier,
        &[],
        "unsupported additional modifier fields for attached/paired grant",
    )?;

    let (keywords, protection, granted_abilities) = if allow_protection {
        lower_attached_grants(
            &modifier["add_abilities"],
            &modifier["add_ability_fragments"],
            ctx.schema_version,
        )?
    } else {
        if !is_empty_array(&modifier["add_ability_fragments"]) {
            return Err(LoweringError::native(
                "unsupported granted ability fragments for paired grant",
            ));
        }
        (
            lower_modifier_keywords(&modifier["add_abilities"], ctx.schema_version)?,
            Vec::new(),
            Vec::new(),
        )
    };
    let power = exact_i32(&modifier["power"], "power")?;
    let toughness = exact_i32(&modifier["toughness"], "toughness")?;
    let built = build_modifier(power, toughness, keywords, &protection, &granted_abilities)?;
    build_envelope(
        ctx,
        recipients,
        built,
        ContinuousQualifiers {
            protection,
            granted_abilities,
            ..ContinuousQualifiers::default()
        },
    )
}

fn lower_anthem_v1(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<AbilityKind> {
    let map = require_handler(
        handler,
        HANDLER_ANTHEM_V1,
        1,
        EVENT_EVALUATE,
        &["handler_id", "schema_version", "event", "condition", "modifier"],
    )?;
    require_capabilities(ability, &[CAP_FIXED_ANTHEM])?;
    let cond = has_exact_keys(
        &map["condition"],
        &["target_controller", "target_subtypes_all"],
        "unsupported fixed anthem v1 condition",
    )?;
    let controller = parse_controller(exact_str(
        &cond["target_controller"],
        "anthem.target_controller",
    )?)?;
    let raw_subtypes = cond["target_subtypes_all"]
        .as_array()
        .filter(|arr| !arr.is_empty())
        .ok_or_else(|| LoweringError::native("anthem v1 requires non-empty target_subtypes_all"))?;
    let mut subtypes_all = Vec::with_capacity(raw_subtypes.len());
    for item in raw_subtypes {
        let s = exact_str(item, "anthem.target_subtypes_all[]")?.trim().to_lowercase();
        if s.is_empty() {
            return Err(LoweringError::native("anthem v1 subtype cannot be empty"));
        }
        if !subtypes_all.contains(&s) {
            subtypes_all.push(s);
        }
    }
    subtypes_all.sort();
    let mod_map = has_exact_keys(
        &map["modifier"],
        &["power", "toughness"],
        "unsupported fixed anthem v1 modifier",
    )?;
    let power = exact_i32(&mod_map["power"], "anthem.power")?;
    let toughness = exact_i32(&mod_map["toughness"], "anthem.toughness")?;
    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller,
        types_all: vec![CardType::Creature],
        subtypes_all,
        ..ObjectPredicate::default()
    };
    let modifier = build_modifier(power, toughness, Vec::new(), &[], &[])?;
    build_envelope(
        ctx,
        RecipientBinding::Battlefield { predicate },
        modifier,
        ContinuousQualifiers::default(),
    )
}

fn lower_fixed_setting(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
    is_v2: bool,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "fixed public characteristic setting requires schema-v6",
        ));
    }
    let map = if is_v2 {
        require_handler(
            handler,
            HANDLER_FIXED_SETTING_V2,
            2,
            EVENT_EVALUATE,
            &[
                "handler_id",
                "schema_version",
                "event",
                "source_condition",
                "target",
                "modifier",
            ],
        )?
    } else {
        require_handler(
            handler,
            HANDLER_FIXED_SETTING_V1,
            1,
            EVENT_EVALUATE,
            &["handler_id", "schema_version", "event", "target", "modifier"],
        )?
    };
    require_capabilities(ability, &[CAP_FIXED_SETTING])?;
    let condition = if is_v2 {
        Some(lower_public_condition_ext(
            &map["source_condition"],
            ctx.schema_version,
            false,
        )?)
    } else {
        None
    };

    let target = has_exact_keys(
        &map["target"],
        &["kind", "controller", "predicate", "exclude_source"],
        "unsupported fixed public setting target",
    )?;
    let target_kind = exact_str(&target["kind"], "target.kind")?;
    let exclude_source = exact_bool(&target["exclude_source"], "target.exclude_source")?;
    let predicate = match target_kind {
        "source" => {
            if !target["controller"].is_null() || exclude_source {
                return Err(LoweringError::native(
                    "source fixed setting cannot carry controller or exclude_source",
                ));
            }
            bare_creature_predicate()
        }
        "attached" => {
            if !is_attached_source(ctx)? || !target["controller"].is_null() || exclude_source {
                return Err(LoweringError::native(
                    "attached fixed setting requires an attachment source without controller overrides",
                ));
            }
            lower_object_predicate_ext(
                &target["predicate"],
                Some(&[Zone::Battlefield]),
                Some(ControllerRelation::Any),
                Some(false),
                ctx.schema_version,
                true,
                false,
                false,
            )?
        }
        "fixed_query" => {
            let ctrl_raw = exact_str(&target["controller"], "target.controller")?;
            let controller = parse_controller(ctrl_raw)?;
            lower_object_predicate_ext(
                &target["predicate"],
                Some(&[Zone::Battlefield]),
                Some(controller),
                Some(exclude_source),
                ctx.schema_version,
                true,
                false,
                false,
            )?
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported fixed public setting target kind {other:?}"
            )));
        }
    };
    let recipients = match target_kind {
        "source" => RecipientBinding::SourceObject { predicate },
        "attached" => RecipientBinding::AttachedObject { predicate },
        "fixed_query" => RecipientBinding::Battlefield { predicate },
        _ => unreachable!(),
    };

    let mod_map = has_exact_keys(
        &map["modifier"],
        ATTACHMENT_MODIFIER_KEYS,
        "unsupported fixed public setting modifier",
    )?;
    require_attachment_defaults(
        mod_map,
        &[
            "base_power",
            "base_toughness",
            "color_operations",
            "remove_abilities",
            "remove_all_abilities",
            "type_operations",
        ],
        "fixed public setting carries unsupported modifier operand",
    )?;
    let (power, toughness, keywords, protection, granted_abilities, form_changes) =
        parse_form_changes_and_grants(mod_map, ctx.schema_version)?;
    if form_changes.is_empty()
        && power == 0
        && toughness == 0
        && keywords.is_empty()
        && protection.is_empty()
        && granted_abilities.is_empty()
    {
        return Err(LoweringError::native(
            "fixed public setting modifier has no operations",
        ));
    }
    build_envelope(
        ctx,
        recipients,
        Modifier {
            power,
            toughness,
            keywords,
        },
        ContinuousQualifiers {
            condition,
            protection,
            granted_abilities,
            form_changes,
            ..ContinuousQualifiers::default()
        },
    )
}

fn lower_qualified_attached(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "qualified attachment characteristics require schema-v6",
        ));
    }
    let map = require_handler(
        handler,
        HANDLER_QUALIFIED_ATTACHED,
        1,
        EVENT_EVALUATE,
        &[
            "handler_id",
            "schema_version",
            "event",
            "receiver_query",
            "modifier",
        ],
    )?;
    if !is_attached_source(ctx)? {
        return Err(LoweringError::native(
            "qualified attachment characteristics require an attachment source",
        ));
    }
    require_capabilities(ability, &[CAP_QUALIFIED_ATTACHED])?;
    let predicate = lower_object_predicate_ext(
        &map["receiver_query"],
        Some(&[Zone::Battlefield]),
        Some(ControllerRelation::Any),
        Some(false),
        ctx.schema_version,
        true,
        false,
        false,
    )?;
    let recipients = RecipientBinding::AttachedObject { predicate };
    let mod_map = has_exact_keys(
        &map["modifier"],
        ATTACHMENT_MODIFIER_KEYS,
        "unsupported qualified attachment modifier",
    )?;
    if !mod_map["quantity"].is_null() {
        return lower_quantified_attached(ctx, recipients, mod_map);
    }
    let (power, toughness, keywords, protection, granted_abilities, form_changes) =
        parse_form_changes_and_grants(mod_map, ctx.schema_version)?;
    let modifier = Modifier {
        power,
        toughness,
        keywords,
    };
    build_envelope(
        ctx,
        recipients,
        modifier,
        ContinuousQualifiers {
            protection,
            granted_abilities,
            form_changes,
            ..ContinuousQualifiers::default()
        },
    )
}

fn lower_opponent_keyword_prohibition(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "opponent keyword prohibition requires schema-v6",
        ));
    }
    let map = require_handler(
        handler,
        HANDLER_OPPONENT_KEYWORD_PROHIBITION,
        1,
        EVENT_EVALUATE,
        &["handler_id", "schema_version", "event", "keyword"],
    )?;
    require_capabilities(ability, &[CAP_OPPONENT_KEYWORD_PROHIBITION])?;
    let kw_name = exact_str(&map["keyword"], "keyword")?;
    let keyword = keyword_from_name(kw_name).ok_or_else(|| {
        LoweringError::native(format!("unsupported prohibited opponent keyword {kw_name:?}"))
    })?;
    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::Opponent,
        types_all: vec![CardType::Creature],
        ..ObjectPredicate::default()
    };
    build_envelope(
        ctx,
        RecipientBinding::Battlefield { predicate },
        empty_modifier(),
        ContinuousQualifiers {
            form_changes: vec![AttachedFormChange::RemoveKeywords {
                keywords: vec![keyword],
            }],
            ..ContinuousQualifiers::default()
        },
    )
}

fn lower_bound_declaration_rules(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 5 {
        return Err(LoweringError::native(
            "bound declaration rules require schema-v5",
        ));
    }
    if !is_attached_source(ctx)? {
        return Err(LoweringError::native(
            "bound declaration rules require an attachment source",
        ));
    }
    require_capabilities(ability, &[CAP_BOUND_DECLARATION_RULES, CAP_DECLARATION_TYPED])?;
    let map = require_handler(
        handler,
        HANDLER_BOUND_DECLARATION_RULES,
        1,
        EVENT_EVALUATE,
        &["handler_id", "schema_version", "event", "fragment"],
    )?;
    let val = parse_fragment(
        &map["fragment"],
        "bound_static_declaration_rules",
        "unsupported bound declaration rules fragment",
    )?;
    let rules = val
        .get("rules")
        .and_then(Value::as_array)
        .filter(|items| items.len() == 1)
        .ok_or_else(|| {
            LoweringError::native("bound declaration rules require exactly one reviewed child rule")
        })?;
    let clause = rules[0]
        .as_object()
        .ok_or_else(|| LoweringError::native("bound declaration child rule must be an object"))?;
    let subtypes_none = clause
        .get("subject")
        .and_then(|s| s.get("subtypes_none"))
        .and_then(Value::as_array)
        .filter(|items| items.len() == 1)
        .ok_or_else(|| {
            LoweringError::native("bound declaration rule requires one excluded subtype")
        })?;
    let subtype = exact_str(&subtypes_none[0], "subtypes_none[0]")?
        .trim()
        .to_lowercase();
    if subtype.is_empty() {
        return Err(LoweringError::native(
            "bound declaration excluded subtype cannot be empty",
        ));
    }
    let allow = ObjectPredicate {
        subtypes_any: vec![subtype],
        ..bare_creature_predicate()
    };
    let rule = DeclarationRestriction::CantBeBlockedExcept { allow };
    rule.validate(ctx.schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    let qualified = QualifiedContinuousModifier {
        base: ContinuousModifier {
            recipients: RecipientBinding::AttachedObject {
                predicate: bare_creature_predicate(),
            },
            modifier: empty_modifier(),
        },
        condition: None,
        quantity: None,
        exclude_recipient_from_quantity: false,
        recipient_quantity: None,
        protection: Vec::new(),
        declaration_rules: vec![rule],
        form: None,
        form_changes: Vec::new(),
        hexproof_from: Vec::new(),
        hexproof_from_qualities: Vec::new(),
        granted_abilities: Vec::new(),
        all_creature_types: false,
        leveler_bands: None,
    };
    qualified
        .validate(ctx.schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(AbilityKind::QualifiedContinuous {
        modifier: qualified,
    })
}

fn lower_paired_attached_declaration(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 5 || !is_attached_source(ctx)? || ability.handlers.len() != 2 {
        return Err(LoweringError::native(
            "paired attached declaration grant requires two verified handlers on an attachment source",
        ));
    }
    let char_handler = ability.handlers[0].as_object().ok_or_else(|| {
        LoweringError::native("paired attached declaration grant requires object handler")
    })?;
    let decl_map = require_handler(
        &ability.handlers[1],
        HANDLER_DECLARATION_COMPONENT,
        1,
        EVENT_EVALUATE,
        &["handler_id", "schema_version", "event", "fragment"],
    )?;
    let decl_val = parse_fragment(
        &decl_map["fragment"],
        "declaration_restriction",
        "unsupported declaration restriction component",
    )?;
    if decl_val.get("template_id").and_then(Value::as_str) != Some("intrinsic-unblockable-v1") {
        return Err(LoweringError::native(
            "paired attached declaration grant requires intrinsic-unblockable-v1",
        ));
    }
    let attached_kind = lower_attached_like(
        ctx,
        ability,
        char_handler,
        "source_attached_object",
        &[CAP_ATTACHED_FIXED],
        false,
        true,
        true,
        true,
    )?;
    let rule = DeclarationRestriction::CantBeBlocked;
    rule.validate(ctx.schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    let mut qualified = match attached_kind {
        AbilityKind::Continuous { modifier } => QualifiedContinuousModifier {
            base: modifier,
            condition: None,
            quantity: None,
            exclude_recipient_from_quantity: false,
            recipient_quantity: None,
            protection: Vec::new(),
            declaration_rules: Vec::new(),
            form: None,
            form_changes: Vec::new(),
            hexproof_from: Vec::new(),
            hexproof_from_qualities: Vec::new(),
            granted_abilities: Vec::new(),
            all_creature_types: false,
            leveler_bands: None,
        },
        AbilityKind::QualifiedContinuous { modifier } => modifier,
        _ => {
            return Err(LoweringError::native(
                "paired attached declaration component must produce a continuous modifier",
            ));
        }
    };
    qualified.declaration_rules.push(rule);
    qualified
        .validate(ctx.schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(AbilityKind::QualifiedContinuous {
        modifier: qualified,
    })
}

fn lower_anthem(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    condition: &Value,
    modifier: &Value,
    recipient_kind: RecipientKind,
) -> LoweringResult<AbilityKind> {
    let mod_map = has_exact_keys(
        modifier,
        &["power", "toughness"],
        "unsupported fixed-query anthem descriptor",
    )?;
    let power = exact_i32(&mod_map["power"], "anthem.power")?;
    let toughness = exact_i32(&mod_map["toughness"], "anthem.toughness")?;
    lower_fixed_query_modifier(
        ctx,
        ability,
        condition,
        power,
        toughness,
        Vec::new(),
        Vec::new(),
        Vec::new(),
        recipient_kind,
        false,
        None,
    )
}

fn lower_public_query_anthem(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    require_capabilities(ability, &[CAP_FIXED_ANTHEM, CAP_QUANTIFIED_ANTHEM])?;
    let mod_val = &handler["modifier"];
    let mod_map = has_exact_keys(
        mod_val,
        &["power", "toughness", "quantity", "exclude_recipient"],
        "unsupported public-query anthem modifier",
    )?;
    let power_per = exact_i32(&mod_map["power"], "anthem.power")?;
    let toughness_per = exact_i32(&mod_map["toughness"], "anthem.toughness")?;
    let exclude_recipient = exact_bool(&mod_map["exclude_recipient"], "anthem.exclude_recipient")?;
    let quantity = lower_continuous_query(&mod_map["quantity"], ctx.schema_version)?;
    let (recipients, guard) = lower_receivers(
        ctx,
        &handler["condition"],
        RecipientKind::Battlefield,
        true,
        true,
    )?;
    let scaled = QuantityModifier {
        quantity,
        power_per,
        toughness_per,
    };
    build_envelope(
        ctx,
        recipients,
        empty_modifier(),
        ContinuousQualifiers {
            condition: guard,
            quantity: Some(scaled),
            exclude_recipient_from_quantity: exclude_recipient,
            ..ContinuousQualifiers::default()
        },
    )
}

fn lower_recipient_quantity_anthem(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    require_capabilities(ability, &[CAP_FIXED_ANTHEM, CAP_RECIPIENT_ANTHEM])?;
    let mod_map = has_exact_keys(
        &handler["modifier"],
        &["schema_version", "quantity", "power", "toughness"],
        "unsupported recipient-quantity anthem modifier",
    )?;
    if !is_version_one(&mod_map["schema_version"]) {
        return Err(LoweringError::native(
            "recipient-quantity anthem requires schema_version 1",
        ));
    }
    let power_per = exact_i32(&mod_map["power"], "recipient_anthem.power")?;
    let toughness_per = exact_i32(&mod_map["toughness"], "recipient_anthem.toughness")?;
    let qty_val = &mod_map["quantity"];
    let qty_obj = qty_val
        .as_object()
        .ok_or_else(|| LoweringError::native("recipient quantity must be an object"))?;
    let kind_name = exact_str(
        qty_obj.get("kind").unwrap_or(&Value::Null),
        "recipient_quantity.kind",
    )?;
    let maximum = match qty_obj.get("maximum") {
        None | Some(Value::Null) => None,
        Some(v) => Some(exact_u32(v, "recipient_quantity.maximum")?),
    };
    let kind = match kind_name {
        "colors" => RecipientQuantityKind::Colors,
        "creature_types" => RecipientQuantityKind::CreatureTypes,
        "counters" => {
            let raw = exact_str(
                qty_obj.get("counter").unwrap_or(&Value::Null),
                "recipient_quantity.counter",
            )?;
            let counter = normalize_counter_name(raw)?;
            RecipientQuantityKind::Counters { counter }
        }
        "mana_symbols" => {
            let sym = exact_str(
                qty_obj.get("mana_color").unwrap_or(&Value::Null),
                "recipient_quantity.mana_color",
            )?;
            let color = parse_non_colorless_color(sym, "recipient_quantity.mana_color")?;
            RecipientQuantityKind::ManaSymbols { color }
        }
        "shared_creature_types" => {
            let rel = exact_str(
                qty_obj.get("controller_relation").unwrap_or(&Value::Null),
                "recipient_quantity.controller_relation",
            )?;
            RecipientQuantityKind::SharedCreatureTypes {
                controller: parse_controller(rel)?,
            }
        }
        "other_same_name_creatures" => {
            let rel = exact_str(
                qty_obj.get("controller_relation").unwrap_or(&Value::Null),
                "recipient_quantity.controller_relation",
            )?;
            RecipientQuantityKind::OtherSameNameCreatures {
                controller: parse_controller(rel)?,
            }
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported recipient quantity kind {other:?}"
            )));
        }
    };
    let (recipients, guard) = lower_receivers(
        ctx,
        &handler["condition"],
        RecipientKind::Battlefield,
        true,
        true,
    )?;
    build_envelope(
        ctx,
        recipients,
        empty_modifier(),
        ContinuousQualifiers {
            condition: guard,
            recipient_quantity: Some(RecipientQuantityModifier {
                kind,
                maximum,
                power_per,
                toughness_per,
            }),
            ..ContinuousQualifiers::default()
        },
    )
}

fn lower_fixed_query_grant(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Map<String, Value>,
    handler_id: &str,
    recipient_kind: RecipientKind,
) -> LoweringResult<AbilityKind> {
    let modifier = &handler["modifier"];
    let mod_obj = modifier
        .as_object()
        .ok_or_else(|| LoweringError::native("unsupported fixed-query grant modifier"))?;
    let has_fragments = mod_obj.contains_key("add_ability_fragments");
    let has_stats = mod_obj.contains_key("power") || mod_obj.contains_key("toughness");

    if handler_id == HANDLER_FIXED_QUERY_PROTECTION_GRANT
        || handler_id == HANDLER_FIXED_QUERY_CHAR_PROTECTION_GRANT
    {
        if ctx.schema_version < 4 {
            return Err(LoweringError::native(
                "unsupported fixed-query protection grant descriptor",
            ));
        }
        let expected: &[&str] = if handler_id == HANDLER_FIXED_QUERY_PROTECTION_GRANT {
            &["add_abilities", "add_ability_fragments"]
        } else {
            &["add_abilities", "add_ability_fragments", "power", "toughness"]
        };
        let mod_map = has_exact_keys(
            modifier,
            expected,
            "unsupported fixed-query protection grant descriptor",
        )?;
        require_capabilities(ability, &[CAP_KEYWORD_GRANT])?;
        let (keywords, protection, granted_abilities) = lower_attached_grants(
            &mod_map["add_abilities"],
            &mod_map["add_ability_fragments"],
            ctx.schema_version,
        )?;
        let power = if has_stats {
            exact_i32(&mod_map["power"], "grant.power")?
        } else {
            0
        };
        let toughness = if has_stats {
            exact_i32(&mod_map["toughness"], "grant.toughness")?
        } else {
            0
        };
        return lower_fixed_query_modifier(
            ctx,
            ability,
            &handler["condition"],
            power,
            toughness,
            keywords,
            protection,
            granted_abilities,
            recipient_kind,
            true,
            None,
        );
    }

    let keyword_only =
        handler_id == HANDLER_KEYWORD_GRANT || handler_id == HANDLER_DISJOINT_NEGATIVE_GRANT;
    let empty_arr = Value::Array(Vec::new());
    let allowed: &[&str] = if keyword_only {
        &["add_abilities", "add_ability_fragments"]
    } else {
        &["add_abilities", "add_ability_fragments", "power", "toughness"]
    };
    if !mod_obj.keys().all(|k| allowed.contains(&k.as_str()))
        || !mod_obj.contains_key("add_abilities")
    {
        return Err(LoweringError::native(
            "unsupported fixed-query characteristic grant",
        ));
    }
    if !keyword_only && (!mod_obj.contains_key("power") || !mod_obj.contains_key("toughness")) {
        return Err(LoweringError::native(
            "unsupported fixed-query characteristic grant",
        ));
    }
    require_capabilities(ability, &[CAP_KEYWORD_GRANT])?;
    let fragments_val = if has_fragments {
        &mod_obj["add_ability_fragments"]
    } else {
        &empty_arr
    };
    let (keywords, protection, granted_abilities) =
        lower_attached_grants(&mod_obj["add_abilities"], fragments_val, ctx.schema_version)?;
    let power = if keyword_only {
        0
    } else {
        exact_i32(&mod_obj["power"], "grant.power")?
    };
    let toughness = if keyword_only {
        0
    } else {
        exact_i32(&mod_obj["toughness"], "grant.toughness")?
    };
    lower_fixed_query_modifier(
        ctx,
        ability,
        &handler["condition"],
        power,
        toughness,
        keywords,
        protection,
        granted_abilities,
        recipient_kind,
        true,
        None,
    )
}

fn lower_fixed_query_granted_ability(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<AbilityKind> {
    let map = require_handler(
        handler,
        HANDLER_FIXED_QUERY_ABILITY_GRANT,
        1,
        EVENT_EVALUATE,
        &["handler_id", "schema_version", "event", "condition", "modifier"],
    )?;
    require_capabilities(ability, &[CAP_FIXED_QUERY_GRANT])?;
    let modifier = map["modifier"].as_object().ok_or_else(|| {
        LoweringError::native("fixed-query ability grant carries unsupported modifier fields")
    })?;
    if !modifier
        .keys()
        .all(|k| k == "add_abilities" || k == "add_ability_fragments")
    {
        return Err(LoweringError::native(
            "fixed-query ability grant carries unsupported modifier fields",
        ));
    }
    let empty_arr = Value::Array(Vec::new());
    let fragments_val = modifier.get("add_ability_fragments").unwrap_or(&empty_arr);
    let add_abilities = modifier.get("add_abilities").unwrap_or(&empty_arr);
    let (keywords, protection, granted_abilities) =
        lower_attached_grants(add_abilities, fragments_val, ctx.schema_version)?;
    lower_fixed_query_modifier(
        ctx,
        ability,
        &map["condition"],
        0,
        0,
        keywords,
        protection,
        granted_abilities,
        RecipientKind::Battlefield,
        true,
        None,
    )
}

fn lower_chosen_anthem(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<AbilityKind> {
    let map = require_handler(
        handler,
        HANDLER_CHOSEN_DESIGNATION,
        1,
        EVENT_EVALUATE,
        &["handler_id", "schema_version", "event", "designation", "body"],
    )?;
    let designation = exact_str(&map["designation"], "designation")?;
    if designation != "color" {
        return Err(LoweringError::native(format!(
            "unsupported chosen designation scope {designation:?}"
        )));
    }
    require_capabilities(ability, &[CAP_CHOSEN_DESIGNATION])?;
    let body = has_exact_keys(
        &map["body"],
        &["handler_id", "schema_version", "event", "condition", "modifier"],
        "unsupported chosen-designation body envelope",
    )?;
    if exact_str(&body["event"], "body.event")? != EVENT_EVALUATE {
        return Err(LoweringError::native(
            "unsupported chosen-designation body event",
        ));
    }
    let body_id = exact_str(&body["handler_id"], "body.handler_id")?;
    let body_ver = exact_u64(&body["schema_version"], "body.schema_version")?;
    match (body_id, body_ver) {
        (HANDLER_ANTHEM, 2) => lower_anthem(
            ctx,
            ability,
            &body["condition"],
            &body["modifier"],
            RecipientKind::BattlefieldOfChosenColor,
        ),
        (HANDLER_KEYWORD_GRANT, 1)
        | (HANDLER_DISJOINT_NEGATIVE_GRANT, 1)
        | (HANDLER_FIXED_QUERY_PROTECTION_GRANT, 2)
        | (HANDLER_FIXED_QUERY_CHAR_GRANT, 1)
        | (HANDLER_FIXED_QUERY_CHAR_PROTECTION_GRANT, 2) => lower_fixed_query_grant(
            ctx,
            ability,
            body,
            body_id,
            RecipientKind::BattlefieldOfChosenColor,
        ),
        (HANDLER_FIXED_QUERY_ABILITY_GRANT, 1) => {
            require_capabilities(ability, &[CAP_FIXED_QUERY_GRANT])?;
            let modifier = body["modifier"].as_object().ok_or_else(|| {
                LoweringError::native(
                    "chosen fixed-query ability grant carries unsupported modifier fields",
                )
            })?;
            if !modifier
                .keys()
                .all(|k| k == "add_abilities" || k == "add_ability_fragments")
            {
                return Err(LoweringError::native(
                    "chosen fixed-query ability grant carries unsupported modifier fields",
                ));
            }
            let empty_arr = Value::Array(Vec::new());
            let (keywords, protection, granted_abilities) = lower_attached_grants(
                modifier.get("add_abilities").unwrap_or(&empty_arr),
                modifier.get("add_ability_fragments").unwrap_or(&empty_arr),
                ctx.schema_version,
            )?;
            lower_fixed_query_modifier(
                ctx,
                ability,
                &body["condition"],
                0,
                0,
                keywords,
                protection,
                granted_abilities,
                RecipientKind::BattlefieldOfChosenColor,
                true,
                None,
            )
        }
        _ => Err(LoweringError::native(format!(
            "unsupported chosen-designation body handler {body_id} v{body_ver}"
        ))),
    }
}

fn lower_unlimited_hand_size(ability: &AbilityIR, handler: &Value) -> LoweringResult<AbilityKind> {
    let map = has_exact_keys(
        handler,
        &["handler_id", "schema_version", "event", "spec"],
        "unlimited hand size requires its exact continuous source",
    )?;
    let spec = has_exact_keys(
        &map["spec"],
        &["schema_version"],
        "unlimited hand size requires its exact continuous source",
    )?;
    if !is_version_one(&spec["schema_version"]) {
        return Err(LoweringError::native(
            "unlimited hand size requires its exact continuous source",
        ));
    }
    require_capabilities(ability, &[CAP_UNLIMITED_HAND_SIZE])?;
    Ok(AbilityKind::UnlimitedHandSize)
}

fn is_target_shape(target: &Value, expected_kind: &str, expected_types: &[&str]) -> bool {
    target.as_object().is_some_and(|map| {
        map.len() == 5
            && map.get("exclude_source").and_then(Value::as_bool) == Some(false)
            && map.get("kind").and_then(Value::as_str) == Some(expected_kind)
            && map.get("predicate").is_some_and(Value::is_null)
            && map.get("target_controller").is_some_and(Value::is_null)
            && map
                .get("types_all")
                .and_then(Value::as_array)
                .is_some_and(|vals| {
                    vals.len() == expected_types.len()
                        && vals
                            .iter()
                            .zip(expected_types.iter())
                            .all(|(v, exp)| v.as_str() == Some(*exp))
                })
    })
}

fn try_lower_equip_grant(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    target: &Value,
    mod_map: &Map<String, Value>,
    condition_raw: &Value,
) -> LoweringResult<Option<AbilityKind>> {
    if ctx.schema_version < 6 {
        return Ok(None);
    }
    let Some(abilities) = mod_map.get("add_abilities").and_then(Value::as_array) else {
        return Ok(None);
    };
    let grants_equip_zero = abilities.len() == 1
        && abilities[0]
            .as_str()
            .is_some_and(|s| s.eq_ignore_ascii_case("equip {0}"));
    if !grants_equip_zero
        || exact_i32(&mod_map["power"], "modifier.power")? != 0
        || exact_i32(&mod_map["toughness"], "modifier.toughness")? != 0
    {
        return Ok(None);
    }
    let query = lower_fixed_query_target(target, Some("source_controller"), Some(false))?;
    let (recipients, _) = lower_conditional_receiver(
        &query["predicate"],
        ControllerRelation::ContextController,
        false,
        ctx.schema_version,
        false,
    )?;
    let condition = lower_public_condition_ext(condition_raw, ctx.schema_version, false)?;
    let grant = EquipGrant {
        recipients,
        condition,
        ability: format!("{}:equip_zero", ability.key),
    };
    grant
        .validate(ctx.schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(Some(AbilityKind::EquipGrant { grant }))
}

fn lower_conditional_target(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    target: &Value,
    modifier: &Value,
    condition_raw: &Value,
) -> LoweringResult<AbilityKind> {
    let mod_map = has_exact_keys(
        modifier,
        &["add_abilities", "power", "toughness"],
        "unsupported continuous public condition or modifier",
    )?;
    if target.get("kind").and_then(Value::as_str) == Some("fixed_query") {
        if let Some(equip_grant) =
            try_lower_equip_grant(ctx, ability, target, mod_map, condition_raw)?
        {
            return Ok(equip_grant);
        }
    }
    let keywords = lower_modifier_keywords(&mod_map["add_abilities"], ctx.schema_version)?;
    let power = exact_i32(&mod_map["power"], "modifier.power")?;
    let toughness = exact_i32(&mod_map["toughness"], "modifier.toughness")?;

    if is_target_shape(target, "source", &[]) {
        let (types, _subtypes) = source_face_types(ctx)?;
        if !types.iter().any(|t| t == "creature") {
            return Err(LoweringError::native(
                "source-scoped public modifier requires a creature source",
            ));
        }
        let condition = lower_public_condition_ext(condition_raw, ctx.schema_version, false)?;
        let built = build_modifier(power, toughness, keywords, &[], &[])?;
        return build_envelope(
            ctx,
            RecipientBinding::SourceObject {
                predicate: bare_creature_predicate(),
            },
            built,
            ContinuousQualifiers {
                condition: Some(condition),
                ..ContinuousQualifiers::default()
            },
        );
    }

    if ctx.schema_version >= 5 && is_target_shape(target, "attached", &["creature"]) {
        if !is_attached_source(ctx)? {
            return Err(LoweringError::native(
                "recipient-scoped public modifier needs an admitted attachment source",
            ));
        }
        require_capabilities(ability, &[CAP_ATTACHED_FIXED])?;
        let condition = lower_public_condition_ext(condition_raw, ctx.schema_version, true)?;
        let built = build_modifier(power, toughness, keywords, &[], &[])?;
        return build_envelope(
            ctx,
            RecipientBinding::AttachedObject {
                predicate: bare_creature_predicate(),
            },
            built,
            ContinuousQualifiers {
                condition: Some(condition),
                ..ContinuousQualifiers::default()
            },
        );
    }

    if ctx.schema_version >= 6 && target.get("kind").and_then(Value::as_str) == Some("fixed_query") {
        let query = lower_fixed_query_target(target, None, None)?;
        let condition = lower_public_condition_ext(condition_raw, ctx.schema_version, false)?;
        if !keywords.is_empty() {
            require_capabilities(ability, &[CAP_KEYWORD_GRANT])?;
        }
        return lower_fixed_query_modifier(
            ctx,
            ability,
            &query,
            power,
            toughness,
            keywords,
            Vec::new(),
            Vec::new(),
            RecipientKind::Battlefield,
            true,
            Some(condition),
        );
    }

    Err(LoweringError::native("unsupported public-state recipient domain"))
}

fn lower_conditional(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<AbilityKind> {
    let map = has_exact_keys(
        handler,
        &[
            "handler_id",
            "schema_version",
            "event",
            "source_condition",
            "target",
            "modifier",
        ],
        "unsupported continuous public condition or modifier",
    )?;
    require_capabilities(ability, &[CAP_CONDITIONAL])?;
    lower_conditional_target(
        ctx,
        ability,
        &map["target"],
        &map["modifier"],
        &map["source_condition"],
    )
}

fn lower_conditional_grant_v2(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "unsupported conditional granted-ability descriptor",
        ));
    }
    let map = require_handler(
        handler,
        HANDLER_CONDITIONAL_V2,
        2,
        EVENT_EVALUATE,
        &[
            "handler_id",
            "schema_version",
            "event",
            "source_condition",
            "target",
            "modifier",
        ],
    )?;
    require_capabilities(ability, &[CAP_CONDITIONAL_GRANT])?;
    let mod_map = has_exact_keys(
        &map["modifier"],
        &["add_abilities", "add_ability_fragments", "power", "toughness"],
        "conditional granted-ability modifier contains unrepresented fields",
    )?;
    let fragments = mod_map["add_ability_fragments"].as_array().ok_or_else(|| {
        LoweringError::native(
            "conditional granted-ability modifier requires typed ability fragments",
        )
    })?;
    if fragments.is_empty() {
        return Err(LoweringError::native(
            "conditional granted-ability modifier requires typed ability fragments",
        ));
    }
    let power = exact_i32(&mod_map["power"], "power")?;
    let toughness = exact_i32(&mod_map["toughness"], "toughness")?;
    if map["target"].get("kind").and_then(Value::as_str) == Some("fixed_query") {
        if let Some(equip_grant) =
            try_lower_equip_grant(ctx, ability, &map["target"], mod_map, &map["source_condition"])?
        {
            return Ok(equip_grant);
        }
    }
    let condition = lower_public_condition_ext(&map["source_condition"], ctx.schema_version, false)?;
    let query = lower_fixed_query_target(&map["target"], None, None)?;
    let (keywords, protection, granted_abilities) = lower_attached_grants(
        &mod_map["add_abilities"],
        &mod_map["add_ability_fragments"],
        ctx.schema_version,
    )?;
    if protection.is_empty() && granted_abilities.is_empty() && keywords.is_empty() {
        let kinds = fragment_kinds(fragments);
        return Err(LoweringError::native(format!(
            "conditional granted-ability fragments {kinds:?} yielded no supported grant"
        )));
    }
    lower_fixed_query_modifier(
        ctx,
        ability,
        &query,
        power,
        toughness,
        keywords,
        protection,
        granted_abilities,
        RecipientKind::Battlefield,
        true,
        Some(condition),
    )
}

fn lower_conditional_group(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "unsupported continuous source scope or recipient group",
        ));
    }
    if ability.handlers.len() == 2
        && ability.handler_ids().iter().any(|id| id == HANDLER_QUANTIFIED_ANTHEM)
    {
        let mut modifiers = Vec::with_capacity(2);
        for component in &ability.handlers {
            let map = has_exact_keys(
                component,
                &["handler_id", "schema_version", "event", "condition", "modifier"],
                "unsupported handler in quantified anthem group",
            )?;
            let id = exact_str(&map["handler_id"], "handler.handler_id")?;
            let child = if id == HANDLER_QUANTIFIED_ANTHEM {
                lower_public_query_anthem(ctx, ability, map)?
            } else {
                lower_fixed_query_grant(ctx, ability, map, id, RecipientKind::Battlefield)?
            };
            match child {
                AbilityKind::QualifiedContinuous { modifier } => modifiers.push(modifier),
                AbilityKind::Continuous { modifier } => modifiers.push(QualifiedContinuousModifier {
                    base: modifier,
                    condition: None,
                    quantity: None,
                    exclude_recipient_from_quantity: false,
                    recipient_quantity: None,
                    protection: Vec::new(),
                    declaration_rules: Vec::new(),
                    form: None,
                    form_changes: Vec::new(),
                    hexproof_from: Vec::new(),
                    hexproof_from_qualities: Vec::new(),
                    granted_abilities: Vec::new(),
                    all_creature_types: false,
                    leveler_bands: None,
                }),
                _ => {
                    return Err(LoweringError::native(
                        "quantified anthem group member must produce a continuous modifier",
                    ));
                }
            }
        }
        return Ok(AbilityKind::QualifiedContinuousGroup { modifiers });
    }

    require_capabilities(ability, &[CAP_CONDITIONAL_RECIPIENTS])?;
    let mut roles: BTreeSet<String> = BTreeSet::new();
    let mut modifiers: Vec<QualifiedContinuousModifier> = Vec::new();
    for component in &ability.handlers {
        let map = require_handler(
            component,
            HANDLER_CONDITIONAL,
            1,
            EVENT_EVALUATE,
            &[
                "handler_id",
                "schema_version",
                "event",
                "source_condition",
                "target",
                "modifier",
                "recipient",
            ],
        )?;
        let declared = has_exact_keys(
            &map["recipient"],
            &["role", "schema_version"],
            "conditional group does not identify its distinct recipient roles",
        )?;
        if !is_version_one(&declared["schema_version"]) {
            return Err(LoweringError::native(
                "conditional group does not identify its distinct recipient roles",
            ));
        }
        let role = exact_str(&declared["role"], "recipient.role")?;
        if !roles.insert(role.to_string()) {
            return Err(LoweringError::native(
                "conditional group does not identify its distinct recipient roles",
            ));
        }
        let child_kind = match role {
            "source" => {
                require_capabilities(ability, &[CAP_CONDITIONAL])?;
                let target_map = has_exact_keys(
                    &map["target"],
                    FIXED_QUERY_TARGET_KEYS,
                    "conditional group source role does not bind the source",
                )?;
                if exact_str(&target_map["kind"], "target.kind")? != "source" {
                    return Err(LoweringError::native(
                        "conditional group source role does not bind the source",
                    ));
                }
                lower_conditional_target(
                    ctx,
                    ability,
                    &map["target"],
                    &map["modifier"],
                    &map["source_condition"],
                )?
            }
            "other_creatures" => {
                let query = lower_fixed_query_target(
                    &map["target"],
                    Some("source_controller"),
                    Some(true),
                )?;
                let mod_map = has_exact_keys(
                    &map["modifier"],
                    &["add_abilities", "power", "toughness"],
                    "conditional group carries an additional recipient or stat operand",
                )?;
                let keywords =
                    lower_modifier_keywords(&mod_map["add_abilities"], ctx.schema_version)?;
                let power = exact_i32(&mod_map["power"], "modifier.power")?;
                let toughness = exact_i32(&mod_map["toughness"], "modifier.toughness")?;
                let condition =
                    lower_public_condition_ext(&map["source_condition"], ctx.schema_version, false)?;
                lower_fixed_query_modifier(
                    ctx,
                    ability,
                    &query,
                    power,
                    toughness,
                    keywords,
                    Vec::new(),
                    Vec::new(),
                    RecipientKind::Battlefield,
                    false,
                    Some(condition),
                )?
            }
            _ => {
                return Err(LoweringError::native(
                    "unsupported conditional modifier recipient role",
                ));
            }
        };
        match child_kind {
            AbilityKind::QualifiedContinuous { modifier } => modifiers.push(modifier),
            _ => {
                return Err(LoweringError::native(
                    "conditional group member must produce a qualified continuous modifier",
                ));
            }
        }
    }
    if !(roles.len() == 2 && roles.contains("source") && roles.contains("other_creatures")) {
        return Err(LoweringError::native(
            "conditional group needs every declared source and other-creatures component",
        ));
    }
    Ok(AbilityKind::QualifiedContinuousGroup { modifiers })
}

fn parse_leveler_band(raw: &Value, schema_version: u16) -> LoweringResult<LevelerBand> {
    let map = has_exact_keys(
        raw,
        &[
            "minimum_level",
            "maximum_level",
            "power",
            "toughness",
            "keywords",
            "semantic_keys",
        ],
        "unsupported leveler band entry",
    )?;
    let minimum_level = exact_u32(&map["minimum_level"], "band.minimum_level")?;
    let maximum_level = match &map["maximum_level"] {
        Value::Null => None,
        v => Some(exact_u32(v, "band.maximum_level")?),
    };
    let power = exact_i32(&map["power"], "band.power")?;
    let toughness = exact_i32(&map["toughness"], "band.toughness")?;
    let keywords = lower_modifier_keywords(&map["keywords"], schema_version)?;
    let raw_keys = map["semantic_keys"]
        .as_array()
        .ok_or_else(|| LoweringError::native("band.semantic_keys must be an array"))?;
    let mut semantic_keys = Vec::with_capacity(raw_keys.len());
    for entry in raw_keys {
        semantic_keys.push(exact_str(entry, "band.semantic_keys[]")?.to_string());
    }
    let band = LevelerBand {
        minimum_level,
        maximum_level,
        power,
        toughness,
        keywords,
        semantic_keys,
    };
    band.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(band)
}

fn lower_leveler_bands(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native("leveler-bands-v1 requires schema-v6"));
    }
    require_static_shell(ability, EVENT_EVALUATE)?;
    require_capabilities(ability, &[CAP_LEVELER_BANDS])?;

    let mut band_handler: Option<&Map<String, Value>> = None;
    for handler in &ability.handlers {
        let id = handler
            .get("handler_id")
            .and_then(Value::as_str)
            .ok_or_else(|| LoweringError::native("leveler handler missing handler_id"))?;
        match id {
            HANDLER_LEVELER_BANDS => {
                if band_handler.is_some() {
                    return Err(LoweringError::native(
                        "leveler-bands-v1 requires a single band handler descriptor",
                    ));
                }
                band_handler = Some(require_handler(
                    handler,
                    HANDLER_LEVELER_BANDS,
                    1,
                    EVENT_EVALUATE,
                    &["handler_id", "schema_version", "event", "bands"],
                )?);
            }
            HANDLER_COMPONENT_SCOPE => {
                let _ = require_handler(
                    handler,
                    HANDLER_COMPONENT_SCOPE,
                    1,
                    EVENT_EVALUATE,
                    &["handler_id", "schema_version", "event", "fragment"],
                )?;
            }
            other => {
                return Err(LoweringError::native(format!(
                    "unexpected sibling handler {other:?} in leveler-bands-v1"
                )));
            }
        }
    }

    let map = band_handler.ok_or_else(|| {
        LoweringError::native("leveler-bands ability is missing its band handler descriptor")
    })?;
    let bands_arr = map["bands"]
        .as_array()
        .ok_or_else(|| LoweringError::native("leveler-bands bands must be an array"))?;
    if bands_arr.len() != 2 {
        return Err(LoweringError::native(
            "leveler-bands-v1 requires exactly two bands",
        ));
    }
    let lower = parse_leveler_band(&bands_arr[0], ctx.schema_version)?;
    let upper = parse_leveler_band(&bands_arr[1], ctx.schema_version)?;
    let leveler_bands = LevelerBands {
        bands: [lower, upper],
    };
    leveler_bands
        .validate(ctx.schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;

    build_envelope(
        ctx,
        RecipientBinding::SourceObject {
            predicate: bare_creature_predicate(),
        },
        empty_modifier(),
        ContinuousQualifiers {
            leveler_bands: Some(leveler_bands),
            ..ContinuousQualifiers::default()
        },
    )
}

/// Lower `ability.static.all-creature-types-characteristic-definition.v1` (Changeling).
pub fn lower_changeling(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ctx.schema_version < 6 || ability.event != EVENT_CONTINUOUS {
        return Ok(None);
    }
    let has_changeling = ability
        .handlers
        .iter()
        .any(|h| h.get("handler_id").and_then(Value::as_str) == Some(HANDLER_CHANGELING));
    if !has_changeling {
        return Ok(None);
    }
    require_static_shell_in(ability, EVENT_CONTINUOUS, "all")?;
    if ability.template_id() != Some(TEMPLATE_CHANGELING) || ability.handlers.len() != 1 {
        return Err(LoweringError::native(
            "changeling requires its exact all-zone template and single handler",
        ));
    }
    require_capabilities(ability, &[CAP_CHANGELING])?;
    let map = require_handler(
        &ability.handlers[0],
        HANDLER_CHANGELING,
        1,
        EVENT_CONTINUOUS,
        &["event", "fragment", "handler_id", "schema_version"],
    )?;
    let value = parse_fragment(
        &map["fragment"],
        "all_creature_types_characteristic_definition",
        "unsupported changeling characteristic definition fragment",
    )?;
    let inner = has_exact_keys(
        value,
        &["schema_version"],
        "unsupported changeling characteristic definition fragment",
    )?;
    if !is_version_one(&inner["schema_version"]) {
        return Err(LoweringError::native(
            "unsupported changeling characteristic definition schema version",
        ));
    }
    build_envelope(
        ctx,
        RecipientBinding::SourceAllZones {
            predicate: all_zones_predicate(),
        },
        empty_modifier(),
        ContinuousQualifiers {
            all_creature_types: true,
            ..ContinuousQualifiers::default()
        },
    )
    .map(Some)
}

/// Lower `ability.static.protection.v1` on a `continuous` event.
pub fn lower_printed_protection(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ctx.schema_version < 4 || ability.event != EVENT_CONTINUOUS {
        return Ok(None);
    }
    let has_protection = ability
        .handlers
        .iter()
        .any(|h| h.get("handler_id").and_then(Value::as_str) == Some(HANDLER_PRINTED_PROTECTION));
    if !has_protection {
        return Ok(None);
    }
    require_static_shell(ability, EVENT_CONTINUOUS)?;
    require_capabilities(ability, &[CAP_PROTECTION_DEBT])?;
    let mut protection = Vec::new();
    for handler in &ability.handlers {
        let map = require_handler(
            handler,
            HANDLER_PRINTED_PROTECTION,
            1,
            EVENT_CONTINUOUS,
            &["event", "fragment", "handler_id", "schema_version"],
        )?;
        let quality = lower_protection_quality(&map["fragment"])?;
        if protection.contains(&quality) {
            return Err(LoweringError::native(
                "printed protection repeats a protection quality",
            ));
        }
        protection.push(quality);
    }
    build_envelope(
        ctx,
        source_object_recipient(),
        empty_modifier(),
        ContinuousQualifiers {
            protection,
            ..ContinuousQualifiers::default()
        },
    )
    .map(Some)
}

fn parse_hexproof_clause(clause: &str) -> LoweringResult<(Vec<ManaColor>, Vec<HexproofQuality>)> {
    let trimmed = clause.trim().trim_end_matches('.');
    let Some(rest) = trimmed.strip_prefix("hexproof from ") else {
        return Err(LoweringError::native(
            "unsupported or incomplete printed hexproof qualification",
        ));
    };
    let mut colors = Vec::new();
    let mut qualities = Vec::new();
    for part in rest
        .split(" and from ")
        .flat_map(|seg| {
            let trimmed = seg.trim();
            if trimmed.contains(" and ")
                && matches!(
                    trimmed.split_once(" and "),
                    Some((
                        "white" | "blue" | "black" | "red" | "green",
                        "white" | "blue" | "black" | "red" | "green"
                    ))
                )
            {
                let (a, b) = trimmed.split_once(" and ").expect("checked");
                vec![a, b]
            } else {
                vec![trimmed]
            }
        })
    {
        let token = part.trim();
        let color = match token {
            "white" => Some(ManaColor::White),
            "blue" => Some(ManaColor::Blue),
            "black" => Some(ManaColor::Black),
            "red" => Some(ManaColor::Red),
            "green" => Some(ManaColor::Green),
            _ => None,
        };
        if let Some(c) = color {
            if colors.contains(&c) {
                return Err(LoweringError::native("duplicate hexproof color qualification"));
            }
            colors.push(c);
            continue;
        }
        let quality = match token {
            "multicolored" => HexproofQuality::Multicolored,
            "monocolored" => HexproofQuality::Monocolored,
            "colorless" => HexproofQuality::Colorless,
            "artifact" | "artifacts" => HexproofQuality::CardType {
                card_type: CardType::Artifact,
            },
            "creature" | "creatures" => HexproofQuality::CardType {
                card_type: CardType::Creature,
            },
            "enchantment" | "enchantments" => HexproofQuality::CardType {
                card_type: CardType::Enchantment,
            },
            "instant" | "instants" => HexproofQuality::CardType {
                card_type: CardType::Instant,
            },
            "sorcery" | "sorceries" => HexproofQuality::CardType {
                card_type: CardType::Sorcery,
            },
            "planeswalker" | "planeswalkers" => HexproofQuality::CardType {
                card_type: CardType::Planeswalker,
            },
            "land" | "lands" => HexproofQuality::CardType {
                card_type: CardType::Land,
            },
            "battle" | "battles" => HexproofQuality::CardType {
                card_type: CardType::Battle,
            },
            _ => {
                return Err(LoweringError::native(
                    "unsupported or incomplete printed hexproof qualification",
                ));
            }
        };
        if qualities.contains(&quality) {
            return Err(LoweringError::native("duplicate hexproof qualification"));
        }
        qualities.push(quality);
    }
    if colors.is_empty() && qualities.is_empty() {
        return Err(LoweringError::native(
            "unsupported or incomplete printed hexproof qualification",
        ));
    }
    Ok((colors, qualities))
}

/// Lower color- and quality-qualified hexproof (e.g. `Hexproof from white`,
/// `Hexproof from black and from red`, `Hexproof from multicolored`,
/// `Hexproof from artifacts`) from its verified printed span.
pub fn lower_printed_qualified_hexproof(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ctx.schema_version < 6
        || ability.event != EVENT_CONTINUOUS
        || !ability.has_capability(CAP_HEXPROOF_QUALIFIED)
    {
        return Ok(None);
    }
    require_static_shell(ability, EVENT_CONTINUOUS)?;
    if !ability.handlers.is_empty() || ability.template_id() != Some(TEMPLATE_PRINTED_KEYWORDS) {
        return Err(LoweringError::native(
            "qualified hexproof requires its exact battlefield printed source",
        ));
    }
    let face = ctx
        .face
        .ok_or_else(|| LoweringError::native("qualified hexproof requires its verified printed span"))?;
    let span = ability
        .provenance
        .get("source_span")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("qualified hexproof requires its verified printed span"))?;
    let start = span
        .get("start")
        .and_then(Value::as_u64)
        .and_then(|v| usize::try_from(v).ok())
        .ok_or_else(|| LoweringError::native("qualified hexproof requires its verified printed span"))?;
    let end = span
        .get("end")
        .and_then(Value::as_u64)
        .and_then(|v| usize::try_from(v).ok())
        .ok_or_else(|| LoweringError::native("qualified hexproof requires its verified printed span"))?;
    let char_count = face.oracle_text.chars().count();
    if start >= end || end > char_count {
        return Err(LoweringError::native(
            "qualified hexproof requires its verified printed span",
        ));
    }
    let raw_slice: String = face
        .oracle_text
        .chars()
        .skip(start)
        .take(end - start)
        .collect();
    let clause = raw_slice
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .to_lowercase();
    let normalized = clause.trim_end_matches('.');
    let (hexproof_from, hexproof_from_qualities) = parse_hexproof_clause(normalized)?;
    let coverage: BTreeSet<&str> = ability
        .coverage
        .iter()
        .map(String::as_str)
        .filter(|tag| *tag != "generated_oracle_ir" && *tag != "activated_ability")
        .collect();
    if coverage.len() != 1 || (!coverage.contains(clause.as_str()) && !coverage.contains(normalized)) {
        return Err(LoweringError::native(
            "unsupported or incomplete printed hexproof qualification",
        ));
    }
    build_envelope(
        ctx,
        source_object_recipient(),
        empty_modifier(),
        ContinuousQualifiers {
            hexproof_from,
            hexproof_from_qualities,
            ..ContinuousQualifiers::default()
        },
    )
    .map(Some)
}

/// Lower printed `ward`, `toxic`, and `flanking` keyword handlers inside
/// `printed-keyword-list-v1` on a V6 `continuous` battlefield ability,
/// preserving any sibling printed keywords declared in `coverage`.
pub fn lower_printed_keyword_handlers(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ctx.schema_version < 6 || ability.event != EVENT_CONTINUOUS || ability.handlers.is_empty() {
        return Ok(None);
    }
    let has_supported_handler = ability.handlers.iter().any(|handler| {
        matches!(
            handler.get("handler_id").and_then(Value::as_str),
            Some(
                HANDLER_PRINTED_WARD
                    | HANDLER_PRINTED_WARD_NONMANA
                    | HANDLER_PRINTED_WARD_SACRIFICE
                    | HANDLER_PRINTED_TOXIC
                    | HANDLER_PRINTED_FLANKING
            )
        )
    });
    if !has_supported_handler {
        return Ok(None);
    }
    require_static_shell(ability, EVENT_CONTINUOUS)?;
    if ability.template_id() != Some(TEMPLATE_PRINTED_KEYWORDS) {
        return Err(LoweringError::native(
            "printed keyword handler requires printed-keyword-list-v1 template",
        ));
    }

    let mut keywords: Vec<Keyword> = Vec::new();
    let mut granted_abilities: Vec<GrantedAbility> = Vec::new();
    let mut handled_markers: BTreeSet<&'static str> = BTreeSet::new();
    let mut saw_flanking = false;

    for handler in &ability.handlers {
        let handler_id = handler
            .get("handler_id")
            .and_then(Value::as_str)
            .ok_or_else(|| LoweringError::native("printed keyword handler missing handler_id"))?;
        match handler_id {
            HANDLER_PRINTED_WARD
            | HANDLER_PRINTED_WARD_NONMANA
            | HANDLER_PRINTED_WARD_SACRIFICE => {
                let map = require_handler(
                    handler,
                    handler_id,
                    1,
                    EVENT_CONTINUOUS,
                    &["event", "fragment", "handler_id", "schema_version"],
                )?;
                let granted = lower_granted_ability_fragment(&map["fragment"])?;
                match (handler_id, &granted) {
                    (HANDLER_PRINTED_WARD, GrantedAbility::WardGeneric { .. }) => {
                        require_capabilities(ability, &[CAP_WARD_GENERIC])?;
                    }
                    (HANDLER_PRINTED_WARD_NONMANA, GrantedAbility::WardLife { .. }) => {
                        require_capabilities(ability, &[CAP_WARD_NONMANA])?;
                    }
                    (HANDLER_PRINTED_WARD_SACRIFICE, GrantedAbility::WardSacrificePermanent) => {
                        require_capabilities(ability, &[CAP_WARD_SACRIFICE])?;
                    }
                    _ => {
                        return Err(LoweringError::native(format!(
                            "ward fragment does not match declared handler {handler_id}"
                        )));
                    }
                }
                if !granted_abilities.contains(&granted) {
                    granted_abilities.push(granted);
                }
                handled_markers.insert("ward");
            }
            HANDLER_PRINTED_TOXIC => {
                let map = require_handler(
                    handler,
                    HANDLER_PRINTED_TOXIC,
                    1,
                    EVENT_CONTINUOUS,
                    &["event", "fragment", "handler_id", "schema_version"],
                )?;
                require_capabilities(ability, &[CAP_TOXIC])?;
                let granted = lower_granted_ability_fragment(&map["fragment"])?;
                if !matches!(granted, GrantedAbility::Toxic { .. }) {
                    return Err(LoweringError::native(
                        "toxic handler requires a typed toxic fragment",
                    ));
                }
                if !granted_abilities.contains(&granted) {
                    granted_abilities.push(granted);
                }
                handled_markers.insert("toxic");
            }
            HANDLER_PRINTED_FLANKING => {
                if saw_flanking {
                    return Err(LoweringError::native(
                        "multiple flanking keyword handlers await multi-instance source lowering",
                    ));
                }
                saw_flanking = true;
                let map = require_handler(
                    handler,
                    HANDLER_PRINTED_FLANKING,
                    1,
                    EVENT_CONTINUOUS,
                    &["event", "fragment", "handler_id", "schema_version"],
                )?;
                require_capabilities(ability, &[CAP_FLANKING])?;
                let (types, _subtypes) = source_face_types(ctx)?;
                if !types.iter().any(|t| t == "creature") {
                    return Err(LoweringError::native(
                        "flanking keyword handler requires a creature source",
                    ));
                }
                let value = parse_fragment(
                    &map["fragment"],
                    "combat_keyword_trigger",
                    "unsupported flanking keyword fragment",
                )?;
                let obj = has_exact_keys(
                    value,
                    &["amount", "kind", "schema_version"],
                    "unsupported flanking keyword fragment",
                )?;
                if !is_version_one(&obj["schema_version"])
                    || exact_str(&obj["kind"], "combat_keyword_trigger.kind")? != "flanking"
                    || exact_u32(&obj["amount"], "combat_keyword_trigger.amount")? != 1
                {
                    return Err(LoweringError::native(
                        "unsupported flanking keyword trigger parameters",
                    ));
                }
                granted_abilities.push(GrantedAbility::Keyword(Keyword::Flanking));
                handled_markers.insert("flanking");
            }
            other => {
                return Err(LoweringError::native(format!(
                    "unsupported sibling printed keyword handler {other:?}"
                )));
            }
        }
    }

    let mut seen_markers: BTreeSet<String> = BTreeSet::new();
    for tag in &ability.coverage {
        if tag == "generated_oracle_ir"
            || tag == "runtime_static_handler"
            || tag == "activated_ability"
        {
            continue;
        }
        let lower = tag.trim().to_ascii_lowercase();
        if handled_markers.contains(lower.as_str()) {
            seen_markers.insert(lower);
            continue;
        }
        let keyword = keyword_from_name(tag).ok_or_else(|| {
            LoweringError::native(format!(
                "unsupported sibling printed keyword {tag:?}"
            ))
        })?;
        if !keywords.contains(&keyword) {
            keywords.push(keyword);
        }
    }
    for marker in &handled_markers {
        if !seen_markers.contains(*marker) {
            return Err(LoweringError::native(format!(
                "printed keyword handler lacks matching {marker:?} coverage tag"
            )));
        }
    }
    if keywords.is_empty() && granted_abilities.is_empty() {
        return Err(LoweringError::native(
            "printed keyword handler yielded no supported keyword or grant",
        ));
    }

    build_envelope(
        ctx,
        source_object_recipient(),
        Modifier {
            power: 0,
            toughness: 0,
            keywords,
        },
        ContinuousQualifiers {
            granted_abilities,
            ..ContinuousQualifiers::default()
        },
    )
    .map(Some)
}

/// Lower `ability.static.query-characteristic-modifier.v1` on a creature source.
pub fn lower_self_query_characteristic_modifier(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ctx.schema_version < 3 || ability.event != EVENT_CONTINUOUS {
        return Ok(None);
    }
    let has_handler = ability
        .handlers
        .iter()
        .any(|h| h.get("handler_id").and_then(Value::as_str) == Some(HANDLER_SELF_QUERY_MODIFIER));
    if !has_handler {
        return Ok(None);
    }
    require_static_shell(ability, EVENT_CONTINUOUS)?;
    if ability.handlers.len() != 1 {
        return Err(LoweringError::native(
            "self query characteristic modifier requires a single handler",
        ));
    }
    let map = require_handler(
        &ability.handlers[0],
        HANDLER_SELF_QUERY_MODIFIER,
        1,
        EVENT_CONTINUOUS,
        &["event", "fragment", "handler_id", "schema_version"],
    )?;
    require_capabilities(ability, &[CAP_QUERY_COUNT_MODIFIER])?;
    let fragment = parse_fragment(
        &map["fragment"],
        "query_characteristic_modifier",
        "unsupported self query characteristic modifier fragment",
    )?;
    let frag_version = fragment
        .get("schema_version")
        .and_then(Value::as_u64)
        .ok_or_else(|| {
            LoweringError::native(
                "unsupported self query characteristic modifier schema version or fields",
            )
        })?;
    let value = match frag_version {
        1 => has_exact_keys(
            fragment,
            QUERY_MODIFIER_V1_KEYS,
            "unsupported self query characteristic modifier schema version or fields",
        )?,
        2 => {
            let obj = has_exact_keys(
                fragment,
                QUERY_MODIFIER_V2_KEYS,
                "unsupported self query characteristic modifier schema version or fields",
            )?;
            if exact_bool(&obj["controller_turn_only"], "controller_turn_only")? {
                return Err(LoweringError::native(
                    "controller_turn_only self query modifier awaits turn-scoped continuous condition",
                ));
            }
            obj
        }
        _ => {
            return Err(LoweringError::native(
                "unsupported self query characteristic modifier schema version or fields",
            ));
        }
    };
    let (types, _subtypes) = source_face_types(ctx)?;
    if !types.iter().any(|t| t == "creature") {
        return Err(LoweringError::native(
            "self query characteristic modifier requires a creature source",
        ));
    }
    let calculation = exact_str(&value["calculation"], "calculation")?;
    let minimum_count = exact_i32(&value["minimum_count"], "minimum_count")?;
    let power = exact_i32(&value["power"], "power")?;
    let toughness = exact_i32(&value["toughness"], "toughness")?;
    if minimum_count < 0 {
        return Err(LoweringError::native(
            "self query characteristic modifier carries out-of-range numeric operands",
        ));
    }
    let keywords = lower_modifier_keywords(&value["add_abilities"], ctx.schema_version)?;
    let recipients = RecipientBinding::SourceObject {
        predicate: bare_creature_predicate(),
    };

    // Fast path: `source_counter` threshold lowers cleanly to `SourceCounterAtLeast`.
    let raw_qty = &value["quantity"];
    if calculation == "fixed_if_threshold"
        && raw_qty.get("scope").and_then(Value::as_str) == Some("source_counter")
    {
        if minimum_count <= 0 {
            return Err(LoweringError::native(
                "threshold self query modifier requires a positive minimum_count",
            ));
        }
        let counter_name = raw_qty
            .get("counter_name")
            .and_then(Value::as_str)
            .ok_or_else(|| LoweringError::native("source_counter quantity requires counter_name"))?;
        let counter = lower_counter_kind(counter_name, ctx.schema_version)?;
        let condition = PublicCondition::SourceCounterAtLeast {
            counter,
            minimum: u32::try_from(minimum_count).map_err(|_| {
                LoweringError::native("source counter threshold exceeds u32 range")
            })?,
        };
        let built = build_modifier(power, toughness, keywords, &[], &[])?;
        return build_envelope(
            ctx,
            recipients,
            built,
            ContinuousQualifiers {
                condition: Some(condition),
                ..ContinuousQualifiers::default()
            },
        )
        .map(Some);
    }

    let quantity = lower_continuous_query(raw_qty, ctx.schema_version)?;
    if quantity.predicate.power.is_some() {
        return Err(LoweringError::native(
            "self query characteristic modifier cannot recurse through completed P/T",
        ));
    }

    match calculation {
        "fixed_if_threshold" => {
            if minimum_count <= 0 {
                return Err(LoweringError::native(
                    "threshold self query modifier requires a positive minimum_count",
                ));
            }
            let condition = PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                quantity,
                minimum: minimum_count,
            };
            let built = build_modifier(power, toughness, keywords, &[], &[])?;
            build_envelope(
                ctx,
                recipients,
                built,
                ContinuousQualifiers {
                    condition: Some(condition),
                    ..ContinuousQualifiers::default()
                },
            )
            .map(Some)
        }
        "per_matching_object" => {
            if minimum_count != 0 || (power == 0 && toughness == 0) {
                return Err(LoweringError::native(
                    "per-object self query modifier requires zero threshold and nonzero stat delta",
                ));
            }
            let scaled = QuantityModifier {
                quantity,
                power_per: power,
                toughness_per: toughness,
            };
            build_envelope(
                ctx,
                recipients,
                Modifier {
                    power: 0,
                    toughness: 0,
                    keywords,
                },
                ContinuousQualifiers {
                    quantity: Some(scaled),
                    ..ContinuousQualifiers::default()
                },
            )
            .map(Some)
        }
        other => Err(LoweringError::native(format!(
            "unsupported self query characteristic calculation {other:?}"
        ))),
    }
}

/// Dispatch continuous abilities for both `continuous` (changeling, printed protection,
/// qualified hexproof, self-query modifiers) and `characteristics.evaluate` (anthems,
/// public-query & recipient-quantity anthems, attached, paired, conditional, `EquipGrant`,
/// chosen designation, `leveler-bands-v1`, and unlimited hand size).
pub fn lower_continuous(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event == EVENT_CONTINUOUS {
        if let Some(kind) = lower_changeling(ctx, ability)? {
            return Ok(Some(kind));
        }
        if let Some(kind) = lower_printed_protection(ctx, ability)? {
            return Ok(Some(kind));
        }
        if let Some(kind) = lower_printed_qualified_hexproof(ctx, ability)? {
            return Ok(Some(kind));
        }
        if let Some(kind) = lower_printed_keyword_handlers(ctx, ability)? {
            return Ok(Some(kind));
        }
        if let Some(kind) = lower_self_query_characteristic_modifier(ctx, ability)? {
            return Ok(Some(kind));
        }
        return Ok(None);
    }

    if ability.event != EVENT_EVALUATE {
        return Ok(None);
    }
    require_static_shell(ability, EVENT_EVALUATE)?;

    if ability.handlers.len() != 1 {
        let ids = ability.handler_ids();
        if ids.iter().any(|id| id == HANDLER_LEVELER_BANDS) {
            return lower_leveler_bands(ctx, ability).map(Some);
        }
        if ability.handlers.len() == 2
            && ids[0] == HANDLER_ATTACHED
            && ids[1] == HANDLER_DECLARATION_COMPONENT
        {
            return lower_paired_attached_declaration(ctx, ability).map(Some);
        }
        return lower_conditional_group(ctx, ability).map(Some);
    }

    let handler = &ability.handlers[0];
    let handler_obj = handler
        .as_object()
        .ok_or_else(|| LoweringError::native("unsupported continuous handler envelope"))?;
    if exact_str(handler_obj.get("event").unwrap_or(&Value::Null), "handler.event")?
        != EVENT_EVALUATE
    {
        return Err(LoweringError::native(
            "unsupported continuous handler envelope",
        ));
    }
    let version = exact_u64(
        handler_obj.get("schema_version").unwrap_or(&Value::Null),
        "handler.schema_version",
    )?;
    let handler_id = exact_str(
        handler_obj.get("handler_id").unwrap_or(&Value::Null),
        "handler.handler_id",
    )?;

    match (handler_id, version) {
        (HANDLER_CONDITIONAL, 1) if ctx.schema_version >= 3 => {
            lower_conditional(ctx, ability, handler).map(Some)
        }
        (HANDLER_CONDITIONAL_V2, 2) if ctx.schema_version >= 6 => {
            lower_conditional_grant_v2(ctx, ability, handler).map(Some)
        }
        (HANDLER_FIXED_SETTING_V1, 1) => lower_fixed_setting(ctx, ability, handler, false).map(Some),
        (HANDLER_FIXED_SETTING_V2, 2) => lower_fixed_setting(ctx, ability, handler, true).map(Some),
        (HANDLER_QUALIFIED_ATTACHED, 1) => {
            lower_qualified_attached(ctx, ability, handler).map(Some)
        }
        (HANDLER_OPPONENT_KEYWORD_PROHIBITION, 1) => {
            lower_opponent_keyword_prohibition(ctx, ability, handler).map(Some)
        }
        (HANDLER_BOUND_DECLARATION_RULES, 1) => {
            lower_bound_declaration_rules(ctx, ability, handler).map(Some)
        }
        (HANDLER_ANTHEM_V1, 1) => lower_anthem_v1(ctx, ability, handler).map(Some),
        (HANDLER_CHOSEN_DESIGNATION, 1) if ctx.schema_version >= 5 => {
            lower_chosen_anthem(ctx, ability, handler).map(Some)
        }
        (HANDLER_UNLIMITED_HAND_SIZE, 1) if ctx.schema_version >= 5 => {
            lower_unlimited_hand_size(ability, handler).map(Some)
        }
        (HANDLER_LEVELER_BANDS, 1) => lower_leveler_bands(ctx, ability).map(Some),
        _ => {
            let map = has_exact_keys(
                handler,
                &["handler_id", "schema_version", "event", "condition", "modifier"],
                &format!("unsupported continuous handler envelope for {handler_id} v{version}"),
            )?;
            match (handler_id, version) {
                (HANDLER_ANTHEM, 2) => lower_anthem(
                    ctx,
                    ability,
                    &map["condition"],
                    &map["modifier"],
                    RecipientKind::Battlefield,
                )
                .map(Some),
                (HANDLER_QUANTIFIED_ANTHEM, 1) if ctx.schema_version >= 6 => {
                    lower_public_query_anthem(ctx, ability, map).map(Some)
                }
                (HANDLER_RECIPIENT_ANTHEM, 1) if ctx.schema_version >= 6 => {
                    lower_recipient_quantity_anthem(ctx, ability, map).map(Some)
                }
                (HANDLER_ATTACHED, 1) => {
                    if !is_attached_source(ctx)? {
                        return Err(LoweringError::native(
                            "unsupported attached characteristic descriptor or attachment form",
                        ));
                    }
                    lower_attached_like(
                        ctx,
                        ability,
                        map,
                        "source_attached_object",
                        &[CAP_ATTACHED_FIXED],
                        false,
                        true,
                        true,
                        true,
                    )
                    .map(Some)
                }
                (HANDLER_PAIRED, 1) => {
                    if ctx.schema_version < 6 {
                        return Err(LoweringError::native(
                            "unsupported paired characteristic grant",
                        ));
                    }
                    lower_attached_like(
                        ctx,
                        ability,
                        map,
                        "source_pair",
                        &[CAP_SOULBOND_GRANT, CAP_SOULBOND_PAIRING],
                        true,
                        false,
                        false,
                        false,
                    )
                    .map(Some)
                }
                (HANDLER_FIXED_QUERY_CHAR_GRANT, 1)
                | (HANDLER_KEYWORD_GRANT, 1)
                | (HANDLER_DISJOINT_NEGATIVE_GRANT, 1)
                    if ctx.schema_version >= 5 =>
                {
                    lower_fixed_query_grant(
                        ctx,
                        ability,
                        map,
                        handler_id,
                        RecipientKind::Battlefield,
                    )
                    .map(Some)
                }
                (HANDLER_FIXED_QUERY_PROTECTION_GRANT, 2)
                | (HANDLER_FIXED_QUERY_CHAR_PROTECTION_GRANT, 2)
                    if ctx.schema_version >= 4 =>
                {
                    lower_fixed_query_grant(
                        ctx,
                        ability,
                        map,
                        handler_id,
                        RecipientKind::Battlefield,
                    )
                    .map(Some)
                }
                (HANDLER_FIXED_QUERY_ABILITY_GRANT, 1) => {
                    lower_fixed_query_granted_ability(ctx, ability, handler).map(Some)
                }
                _ => Err(LoweringError::native(format!(
                    "unsupported continuous handler family or version: {handler_id} v{version}"
                ))),
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::lowering::input::{CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn test_record_and_program(type_line: &str, oracle_text: &str) -> (CardRecord, CardProgram) {
        let record = CardRecord {
            oracle_id: "test-card".into(),
            name: "Test Card".into(),
            layout: "normal".into(),
            type_line: type_line.into(),
            oracle_text: oracle_text.into(),
            ..CardRecord::default()
        };
        let program = CardProgram {
            oracle_id: "test-card".into(),
            faces: vec![FaceIR {
                face_id: "front".into(),
                name: "Test Card".into(),
                type_line: type_line.into(),
                oracle_text: oracle_text.into(),
                ..FaceIR::default()
            }],
            ..CardProgram::default()
        };
        (record, program)
    }

    fn base_ability(event: &str, active_zone: &str, template_id: &str, caps: &[&str]) -> AbilityIR {
        AbilityIR {
            key: "ab1".into(),
            ability_id: "ab1".into(),
            event: event.into(),
            active_zone: active_zone.into(),
            capability_dependencies: caps.iter().map(|c| (*c).to_string()).collect(),
            provenance: json!({ "template_id": template_id }),
            ..AbilityIR::default()
        }
    }

    #[test]
    fn lowers_changeling_cda() {
        let (rec, prog) = test_record_and_program("Creature — Shapeshifter", "Changeling");
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut ab = base_ability(EVENT_CONTINUOUS, "all", TEMPLATE_CHANGELING, &[CAP_CHANGELING]);
        ab.handlers = vec![json!({
            "handler_id": HANDLER_CHANGELING,
            "schema_version": 1,
            "event": EVENT_CONTINUOUS,
            "fragment": {
                "kind": "all_creature_types_characteristic_definition",
                "value": { "schema_version": 1 }
            }
        })];
        let kind = lower_continuous(&ctx, &ab).expect("lower ok").expect("some");
        match kind {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert!(modifier.all_creature_types);
                assert!(matches!(
                    modifier.base.recipients,
                    RecipientBinding::SourceAllZones { .. }
                ));
            }
            other => panic!("unexpected kind: {other:?}"),
        }
    }

    #[test]
    fn lowers_leveler_bands() {
        let (rec, prog) = test_record_and_program("Creature — Human", "Level up {1}");
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "leveler-bands-v1",
            &[CAP_LEVELER_BANDS],
        );
        ab.handlers = vec![json!({
            "handler_id": HANDLER_LEVELER_BANDS,
            "schema_version": 1,
            "event": EVENT_EVALUATE,
            "bands": [
                {
                    "minimum_level": 1,
                    "maximum_level": 2,
                    "power": 3,
                    "toughness": 3,
                    "keywords": ["Flying"],
                    "semantic_keys": ["k:a"]
                },
                {
                    "minimum_level": 3,
                    "maximum_level": null,
                    "power": 5,
                    "toughness": 5,
                    "keywords": ["Flying", "Trample"],
                    "semantic_keys": ["k:b"]
                }
            ]
        })];
        let kind = lower_continuous(&ctx, &ab).expect("lower ok").expect("some");
        match kind {
            AbilityKind::QualifiedContinuous { modifier } => {
                let bands = modifier.leveler_bands.expect("bands");
                assert_eq!(bands.active_band(1).map(|b| b.power), Some(3));
                assert_eq!(bands.active_band(3).map(|b| b.toughness), Some(5));
            }
            other => panic!("unexpected kind: {other:?}"),
        }
    }

    #[test]
    fn lowers_recipient_quantity_anthem() {
        let (rec, prog) = test_record_and_program("Enchantment", "");
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "continuous-recipient-quantity-anthem-v1",
            &[CAP_FIXED_ANTHEM, CAP_RECIPIENT_ANTHEM],
        );
        ab.handlers = vec![json!({
            "handler_id": HANDLER_RECIPIENT_ANTHEM,
            "schema_version": 1,
            "event": EVENT_EVALUATE,
            "condition": {
                "target_controller": "source_controller",
                "predicate": {
                    "zones": ["battlefield"],
                    "types_all": ["creature"],
                    "subtypes_all": ["elf"]
                },
                "exclude_source": false
            },
            "modifier": {
                "schema_version": 1,
                "quantity": {
                    "schema_version": 1,
                    "kind": "colors",
                    "counter": null,
                    "mana_color": null,
                    "maximum": 5
                },
                "power": 1,
                "toughness": 1
            }
        })];
        let kind = lower_continuous(&ctx, &ab).expect("lower ok").expect("some");
        match kind {
            AbilityKind::QualifiedContinuous { modifier } => {
                let rq = modifier.recipient_quantity.expect("recipient_quantity");
                assert_eq!(rq.kind, RecipientQuantityKind::Colors);
                assert_eq!(rq.maximum, Some(5));
            }
            other => panic!("unexpected kind: {other:?}"),
        }
    }

    #[test]
    fn lowers_public_query_anthem_with_opponent_scope() {
        let (rec, prog) = test_record_and_program("Creature — Spirit", "");
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "continuous-public-query-anthem-v1",
            &[CAP_FIXED_ANTHEM, CAP_QUANTIFIED_ANTHEM],
        );
        ab.handlers = vec![json!({
            "handler_id": HANDLER_QUANTIFIED_ANTHEM,
            "schema_version": 1,
            "event": EVENT_EVALUATE,
            "condition": {
                "target_controller": "source_controller",
                "predicate": {
                    "zones": ["battlefield"],
                    "types_all": ["creature"]
                },
                "exclude_source": false
            },
            "modifier": {
                "power": 1,
                "toughness": 0,
                "exclude_recipient": false,
                "quantity": {
                    "schema_version": 1,
                    "scope": "opponent_zones",
                    "counter_name": null,
                    "exclude_source": false,
                    "exclude_attached_object": false,
                    "query": {
                        "zones": ["battlefield"],
                        "types_all": ["artifact"]
                    }
                }
            }
        })];
        let kind = lower_continuous(&ctx, &ab).expect("lower ok").expect("some");
        match kind {
            AbilityKind::QualifiedContinuous { modifier } => {
                let qty = modifier.quantity.expect("quantity");
                assert_eq!(qty.quantity.predicate.controller, ControllerRelation::Opponent);
                assert_eq!(qty.power_per, 1);
            }
            other => panic!("unexpected kind: {other:?}"),
        }
    }

    #[test]
    fn lowers_noncreature_keyword_and_ward_grant() {
        let (rec, prog) = test_record_and_program("Artifact", "");
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "continuous-fixed-query-keyword-grant-v2",
            &[CAP_KEYWORD_GRANT],
        );
        ab.handlers = vec![json!({
            "handler_id": HANDLER_KEYWORD_GRANT,
            "schema_version": 1,
            "event": EVENT_EVALUATE,
            "condition": {
                "target_controller": "source_controller",
                "predicate": {
                    "zones": ["battlefield"],
                    "types_all": ["artifact"]
                },
                "exclude_source": false
            },
            "modifier": {
                "add_abilities": ["Indestructible", "Ward {2}"],
                "add_ability_fragments": [
                    {
                        "kind": "ward",
                        "value": { "schema_version": 1, "generic_cost": 2 }
                    }
                ]
            }
        })];
        let kind = lower_continuous(&ctx, &ab).expect("lower ok").expect("some");
        match kind {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(modifier.base.modifier.keywords, vec![Keyword::Indestructible]);
                assert_eq!(
                    modifier.granted_abilities,
                    vec![GrantedAbility::WardGeneric { mana_cost: 2 }]
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }
    }

    #[test]
    fn lowers_quality_and_compound_hexproof() {
        let (rec, prog) = test_record_and_program(
            "Creature — Knight",
            "Hexproof from black and from red",
        );
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut ab = base_ability(
            EVENT_CONTINUOUS,
            "battlefield",
            TEMPLATE_PRINTED_KEYWORDS,
            &[CAP_HEXPROOF_QUALIFIED],
        );
        ab.coverage = vec!["hexproof from black and from red".into()];
        ab.provenance = json!({
            "template_id": TEMPLATE_PRINTED_KEYWORDS,
            "source_span": { "start": 0, "end": 32 }
        });
        let kind = lower_continuous(&ctx, &ab).expect("lower ok").expect("some");
        match kind {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(modifier.hexproof_from, vec![ManaColor::Black, ManaColor::Red]);
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        let (rec2, prog2) =
            test_record_and_program("Creature — Beast", "Hexproof from multicolored");
        let ctx2 = LoweringContext::new(&rec2, &prog2, 6);
        let mut ab2 = base_ability(
            EVENT_CONTINUOUS,
            "battlefield",
            TEMPLATE_PRINTED_KEYWORDS,
            &[CAP_HEXPROOF_QUALIFIED],
        );
        ab2.coverage = vec!["hexproof from multicolored".into()];
        ab2.provenance = json!({
            "template_id": TEMPLATE_PRINTED_KEYWORDS,
            "source_span": { "start": 0, "end": 26 }
        });
        let kind2 = lower_continuous(&ctx2, &ab2).expect("lower ok").expect("some");
        match kind2 {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.hexproof_from_qualities,
                    vec![HexproofQuality::Multicolored]
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }
    }

    #[test]
    fn lowers_fixed_setting_and_opponent_keyword_prohibition() {
        let (rec, prog) = test_record_and_program("Enchantment", "");
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "opponent-keyword-prohibition-v1",
            &[CAP_OPPONENT_KEYWORD_PROHIBITION],
        );
        ab.handlers = vec![json!({
            "handler_id": HANDLER_OPPONENT_KEYWORD_PROHIBITION,
            "schema_version": 1,
            "event": EVENT_EVALUATE,
            "keyword": "hexproof"
        })];
        match lower_continuous(&ctx, &ab).expect("ok").expect("some") {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.form_changes,
                    vec![AttachedFormChange::RemoveKeywords {
                        keywords: vec![Keyword::Hexproof]
                    }]
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        let mut setting_ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "fixed-public-setting-v1",
            &[CAP_FIXED_SETTING],
        );
        setting_ab.handlers = vec![json!({
            "handler_id": HANDLER_FIXED_SETTING_V1,
            "schema_version": 1,
            "event": EVENT_EVALUATE,
            "target": {
                "kind": "fixed_query",
                "controller": "any",
                "exclude_source": false,
                "predicate": {
                    "zones": ["battlefield"],
                    "types_all": ["creature"]
                }
            },
            "modifier": {
                "add_abilities": [],
                "add_ability_fragments": [],
                "add_rules_text": [],
                "base_power": 1,
                "base_toughness": 1,
                "color_operations": [{ "op": "remove_all_colors", "values": [] }],
                "power": 0,
                "quantity": null,
                "quantity_power": 0,
                "quantity_toughness": 0,
                "remove_abilities": [],
                "remove_all_abilities": true,
                "toughness": 0,
                "type_operations": [{ "field": "subtypes", "op": "add_all_creature_types", "values": [] }]
            }
        })];
        match lower_continuous(&ctx, &setting_ab).expect("ok").expect("some") {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert!(modifier
                    .form_changes
                    .contains(&AttachedFormChange::AllCreatureTypes));
                assert!(modifier
                    .form_changes
                    .contains(&AttachedFormChange::SetColors { colors: vec![] }));
                assert!(modifier
                    .form_changes
                    .contains(&AttachedFormChange::RemoveAllAbilities));
            }
            other => panic!("unexpected kind: {other:?}"),
        }
    }

    #[test]
    fn lowers_printed_ward_generic_with_sibling_keyword() {
        let (rec, prog) = test_record_and_program("Creature — Tyranid", "Flying, ward {4}");
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut ab = base_ability(
            EVENT_CONTINUOUS,
            "battlefield",
            TEMPLATE_PRINTED_KEYWORDS,
            &["combat.block.flying", CAP_WARD_GENERIC],
        );
        ab.coverage = vec![
            "generated_oracle_ir".into(),
            "runtime_static_handler".into(),
            "flying".into(),
            "ward".into(),
        ];
        ab.handlers = vec![json!({
            "event": EVENT_CONTINUOUS,
            "handler_id": HANDLER_PRINTED_WARD,
            "schema_version": 1,
            "fragment": {
                "kind": "ward",
                "value": { "schema_version": 1, "generic_cost": 4 }
            }
        })];
        match lower_continuous(&ctx, &ab).expect("lower ok").expect("some") {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert!(matches!(
                    modifier.base.recipients,
                    RecipientBinding::SourceObject { .. }
                ));
                assert_eq!(modifier.base.modifier.keywords, vec![Keyword::Flying]);
                assert_eq!(
                    modifier.granted_abilities,
                    vec![GrantedAbility::WardGeneric { mana_cost: 4 }]
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        // Schema v5 does not admit V6 ward granted abilities.
        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
        assert!(lower_continuous(&ctx_v5, &ab).expect("ok").is_none());

        // Zero ward cost fails closed.
        let mut zero_ab = ab.clone();
        zero_ab.handlers = vec![json!({
            "event": EVENT_CONTINUOUS,
            "handler_id": HANDLER_PRINTED_WARD,
            "schema_version": 1,
            "fragment": {
                "kind": "ward",
                "value": { "schema_version": 1, "generic_cost": 0 }
            }
        })];
        assert!(lower_continuous(&ctx, &zero_ab).is_err());

        // Compound ward v13 (mana + discard) fails closed.
        let mut compound_ab = ab.clone();
        compound_ab.capability_dependencies = vec![CAP_WARD_NONMANA.into()];
        compound_ab.handlers = vec![json!({
            "event": EVENT_CONTINUOUS,
            "handler_id": HANDLER_PRINTED_WARD,
            "schema_version": 1,
            "fragment": {
                "kind": "ward",
                "value": { "schema_version": 13, "generic_cost": 2, "discard_cards": 1 }
            }
        })];
        assert!(lower_continuous(&ctx, &compound_ab).is_err());

        // Mismatched capability fails closed.
        let mut bad_cap = ab;
        bad_cap.capability_dependencies = vec![CAP_WARD_NONMANA.into()];
        assert!(lower_continuous(&ctx, &bad_cap).is_err());
    }

    #[test]
    fn lowers_printed_ward_life_and_sacrifice_and_rejects_discard() {
        let (rec, prog) = test_record_and_program("Creature — Lizard Warlock", "Menace, ward—Pay 3 life.");
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut ab = base_ability(
            EVENT_CONTINUOUS,
            "battlefield",
            TEMPLATE_PRINTED_KEYWORDS,
            &["combat.block.menace", CAP_WARD_NONMANA],
        );
        ab.coverage = vec![
            "generated_oracle_ir".into(),
            "runtime_static_handler".into(),
            "menace".into(),
            "ward".into(),
        ];
        ab.handlers = vec![json!({
            "event": EVENT_CONTINUOUS,
            "handler_id": HANDLER_PRINTED_WARD_NONMANA,
            "schema_version": 1,
            "fragment": {
                "kind": "ward",
                "value": {
                    "schema_version": 2,
                    "generic_cost": null,
                    "life_payment": 3,
                    "discard_cards": 0
                }
            }
        })];
        match lower_continuous(&ctx, &ab).expect("lower ok").expect("some") {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(modifier.base.modifier.keywords, vec![Keyword::Menace]);
                assert_eq!(
                    modifier.granted_abilities,
                    vec![GrantedAbility::WardLife { life: 3 }]
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        // Discard-card ward v2 is not representable in GrantedAbility yet.
        let mut discard_ab = ab.clone();
        discard_ab.handlers = vec![json!({
            "event": EVENT_CONTINUOUS,
            "handler_id": HANDLER_PRINTED_WARD_NONMANA,
            "schema_version": 1,
            "fragment": {
                "kind": "ward",
                "value": {
                    "schema_version": 2,
                    "generic_cost": null,
                    "life_payment": null,
                    "discard_cards": 1
                }
            }
        })];
        assert!(lower_continuous(&ctx, &discard_ab).is_err());

        // Sacrifice-a-permanent ward v3 lowers cleanly, while non-single scopes fail closed.
        let mut sac_ab = base_ability(
            EVENT_CONTINUOUS,
            "battlefield",
            TEMPLATE_PRINTED_KEYWORDS,
            &[CAP_WARD_SACRIFICE],
        );
        sac_ab.coverage = vec!["generated_oracle_ir".into(), "ward".into()];
        sac_ab.handlers = vec![json!({
            "event": EVENT_CONTINUOUS,
            "handler_id": HANDLER_PRINTED_WARD_SACRIFICE,
            "schema_version": 1,
            "fragment": {
                "kind": "ward",
                "value": {
                    "schema_version": 3,
                    "sacrifice_scope": "permanent"
                }
            }
        })];
        match lower_continuous(&ctx, &sac_ab).expect("lower ok").expect("some") {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.granted_abilities,
                    vec![GrantedAbility::WardSacrificePermanent]
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        sac_ab.handlers = vec![json!({
            "event": EVENT_CONTINUOUS,
            "handler_id": HANDLER_PRINTED_WARD_SACRIFICE,
            "schema_version": 1,
            "fragment": {
                "kind": "ward",
                "value": {
                    "schema_version": 3,
                    "sacrifice_scope": "two_permanents"
                }
            }
        })];
        assert!(lower_continuous(&ctx, &sac_ab).is_err());
    }

    #[test]
    fn lowers_printed_toxic_including_vehicle_and_rejects_invalid() {
        let (rec, prog) = test_record_and_program("Artifact — Vehicle", "Toxic 2");
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut ab = base_ability(
            EVENT_CONTINUOUS,
            "battlefield",
            TEMPLATE_PRINTED_KEYWORDS,
            &[CAP_TOXIC],
        );
        ab.coverage = vec![
            "generated_oracle_ir".into(),
            "runtime_static_handler".into(),
            "toxic".into(),
        ];
        ab.handlers = vec![json!({
            "event": EVENT_CONTINUOUS,
            "handler_id": HANDLER_PRINTED_TOXIC,
            "schema_version": 1,
            "fragment": {
                "kind": "toxic",
                "value": { "schema_version": 1, "value": 2 }
            }
        })];
        match lower_continuous(&ctx, &ab).expect("lower ok").expect("some") {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.granted_abilities,
                    vec![GrantedAbility::Toxic { value: 2 }]
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        // Zero toxic value fails closed.
        let mut zero_ab = ab.clone();
        zero_ab.handlers = vec![json!({
            "event": EVENT_CONTINUOUS,
            "handler_id": HANDLER_PRINTED_TOXIC,
            "schema_version": 1,
            "fragment": {
                "kind": "toxic",
                "value": { "schema_version": 1, "value": 0 }
            }
        })];
        assert!(lower_continuous(&ctx, &zero_ab).is_err());

        // Missing matching coverage marker fails closed.
        let mut missing_cov = ab;
        missing_cov.coverage = vec!["generated_oracle_ir".into()];
        assert!(lower_continuous(&ctx, &missing_cov).is_err());
    }

    #[test]
    fn lowers_printed_flanking_and_rejects_invalid_shapes() {
        let (rec, prog) = test_record_and_program("Creature — Human Knight", "Flying, flanking");
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut ab = base_ability(
            EVENT_CONTINUOUS,
            "battlefield",
            TEMPLATE_PRINTED_KEYWORDS,
            &["combat.block.flying", CAP_FLANKING],
        );
        ab.coverage = vec![
            "generated_oracle_ir".into(),
            "runtime_static_handler".into(),
            "flying".into(),
            "flanking".into(),
        ];
        ab.handlers = vec![json!({
            "event": EVENT_CONTINUOUS,
            "handler_id": HANDLER_PRINTED_FLANKING,
            "schema_version": 1,
            "fragment": {
                "kind": "combat_keyword_trigger",
                "value": { "schema_version": 1, "kind": "flanking", "amount": 1 }
            }
        })];
        match lower_continuous(&ctx, &ab).expect("lower ok").expect("some") {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(modifier.base.modifier.keywords, vec![Keyword::Flying]);
                assert_eq!(
                    modifier.granted_abilities,
                    vec![GrantedAbility::Keyword(Keyword::Flanking)]
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        // Non-creature source rejects flanking.
        let (art_rec, art_prog) = test_record_and_program("Artifact", "Flanking");
        let art_ctx = LoweringContext::new(&art_rec, &art_prog, 6);
        assert!(lower_continuous(&art_ctx, &ab).is_err());

        // Non-unit flanking amount fails closed.
        let mut bad_amount = ab.clone();
        bad_amount.handlers = vec![json!({
            "event": EVENT_CONTINUOUS,
            "handler_id": HANDLER_PRINTED_FLANKING,
            "schema_version": 1,
            "fragment": {
                "kind": "combat_keyword_trigger",
                "value": { "schema_version": 1, "kind": "flanking", "amount": 2 }
            }
        })];
        assert!(lower_continuous(&ctx, &bad_amount).is_err());

        // Unknown sibling handler fails closed.
        let mut mixed = ab.clone();
        mixed.handlers.push(json!({
            "event": EVENT_CONTINUOUS,
            "handler_id": "ability.trigger.bushido.v1",
            "schema_version": 1,
            "fragment": {
                "kind": "combat_keyword_trigger",
                "value": { "schema_version": 1, "kind": "bushido", "amount": 2 }
            }
        }));
        assert!(lower_continuous(&ctx, &mixed).is_err());
    }
}
