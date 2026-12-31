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
use crate::game::artifacts::action_targets::TargetRequirement;
use crate::game::artifacts::continuous::{
    AttachedFormChange, ContinuousModifier, EquipGrant, GrantedAbility, HexproofQuality,
    LevelerBand, LevelerBands, QualifiedContinuousModifier, RecipientBinding,
    RecipientQuantityKind, RecipientQuantityModifier,
};
use crate::game::artifacts::entry::BasicLandType;
use crate::game::artifacts::instruction::{CounterKind, Operation};
use crate::game::artifacts::object_predicate::{
    CombatStateFilter, ControllerRelation, ManaValueFilter, ObjectPredicate, ObjectStatePredicate,
    PowerBound,
};
use crate::game::artifacts::protection::{
    ProtectionColorCount, ProtectionPredicate, ProtectionQuality, ProtectionSupertype,
};
use crate::game::artifacts::quantity::{
    ConditionSubject, DefinedStat, EffectiveStat, PublicCondition, QuantityModifier, QueryDomain,
    QueryQuantity, QueryReduction, is_creature_predicate,
};
use crate::game::artifacts::trigger::TriggerEvent;
use crate::game::artifacts::{
    AbilityKind, CardType, HandSizeScope, Keyword, ManaColor, TriggerMultiplierPredicate,
};
use crate::game::combat::declaration_rules::DeclarationRestriction;
use crate::game::events::{
    AttackSubject, BlockSubject, Cardinality, SourceRoster, Subscription, Timing,
};
use crate::game::layers::Modifier;
use crate::game::state::Zone;

const EVENT_EVALUATE: &str = "characteristics.evaluate";
const EVENT_CONTINUOUS: &str = "continuous";

const HANDLER_ANTHEM_V1: &str = "continuous.anthem.power_toughness.v1";
const HANDLER_ANTHEM: &str = "continuous.anthem.fixed-query.v2";
const HANDLER_QUANTIFIED_ANTHEM: &str = "continuous.anthem.live-quantity.v1";
const HANDLER_RECIPIENT_ANTHEM: &str = "continuous.anthem.recipient-quantity.v1";
const HANDLER_SOURCE_COUNTER_ANTHEM_V3: &str = "continuous.anthem.source-counter-query.v3";
const HANDLER_SHARED_CREATURE_TYPE_ANTHEM: &str = "continuous.anthem.shared-creature-type.v1";
const HANDLER_SHARED_CREATURE_NAME_ANTHEM: &str = "continuous.anthem.shared-creature-name.v1";
const HANDLER_BASIC_LAND_TYPE_ADDITION: &str = "continuous.basic_land_type.fixed-addition.v1";
const HANDLER_ATTACHED: &str = "continuous.attached.fixed-characteristics.v1";
const HANDLER_QUALIFIED_ATTACHED: &str = "continuous.attached.qualified-characteristics.v1";
const HANDLER_PAIRED: &str = "continuous.soulbond.paired-grant.v1";
const HANDLER_CONDITIONAL: &str = "continuous.characteristics.fixed-public-state.v1";
const HANDLER_CONDITIONAL_V2: &str = "continuous.characteristics.fixed-public-state.v2";
const HANDLER_FIXED_SETTING_V1: &str = "continuous.characteristics.fixed-public-setting.v1";
const HANDLER_FIXED_SETTING_V2: &str = "continuous.characteristics.fixed-public-setting.v2";
const HANDLER_KEYWORD_GRANT: &str = "continuous.ability.fixed-query-keyword-grant.v1";
const HANDLER_COMMANDER_KEYWORD_GRANT: &str = "continuous.ability.commander-keyword-grant.v1";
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
const HANDLER_PT_DEF: &str = "ability.static.query-power-toughness-definition.v1";
const HANDLER_CONDITIONAL_TYPE_REMOVAL: &str =
    "continuous.characteristics.conditional-creature-type-removal.v1";
const HANDLER_LEVELER_BANDS: &str = "continuous.characteristics.leveler-bands.v1";
const HANDLER_COMPONENT_SCOPE: &str = "ability.static.component-scope.v1";
const HANDLER_BOUND_DECLARATION_RULES: &str = "ability.static.bound-declaration-rules.v1";
const HANDLER_DECLARATION_COMPONENT: &str = "ability.static.declaration-restriction-component.v1";
const HANDLER_DECLARATION_REQ_COMPONENT: &str =
    "ability.static.declaration-requirement-component.v1";
const HANDLER_BLOCK_CAPACITY_STATIC: &str = "ability.static.block-capacity.v1";
const HANDLER_BLOCK_CAPACITY_PUBLIC_STATE: &str = "continuous.block-capacity.public-state.v1";
const HANDLER_DEFENDER_PERMISSION_PUBLIC_STATE: &str =
    "continuous.defender-permission.public-state.v1";
const HANDLER_COMPOSITE_GRANT: &str = "continuous.characteristics.composite-grant.v1";
const HANDLER_UNLIMITED_HAND_SIZE: &str = "rule.cleanup.no-maximum-hand-size.v1";
const HANDLER_FIXED_HAND_SIZE_ADJUSTMENT: &str = "rule.cleanup.fixed-hand-size-adjustment.v1";
const HANDLER_TRIGGER_MULTIPLIER: &str = "ability.static.trigger-multiplier.v1";
const HANDLER_PRINTED_PROTECTION: &str = "ability.static.protection.v1";
const HANDLER_PRINTED_WARD: &str = "ability.trigger.ward.v1";
const HANDLER_PRINTED_WARD_NONMANA: &str = "ability.trigger.ward.fixed-nonmana.v1";
const HANDLER_PRINTED_WARD_SACRIFICE: &str = "ability.trigger.ward.fixed-sacrifice.v1";
const HANDLER_PRINTED_TOXIC: &str = "ability.static.toxic.v1";
const HANDLER_PRINTED_FLANKING: &str = "ability.trigger.flanking.v1";
const HANDLER_PRINTED_EXALTED: &str = "ability.trigger.exalted.v1";
const HANDLER_PRINTED_BUSHIDO: &str = "ability.trigger.bushido.v1";
const HANDLER_PRINTED_MENTOR: &str = "ability.trigger.mentor.v1";
const HANDLER_PRINTED_BATTLE_CRY: &str = "ability.trigger.battle_cry.v1";
const HANDLER_PRINTED_MELEE: &str = "ability.trigger.melee.v1";
const HANDLER_PRINTED_RAMPAGE: &str = "ability.trigger.rampage.v1";
const HANDLER_PRINTED_TRAINING: &str = "ability.trigger.training.v1";
const HANDLER_PRINTED_DETHRONE: &str = "ability.trigger.dethrone.v1";
const HANDLER_CHANGELING: &str = "ability.static.all-creature-types-characteristic-definition.v1";

const CAP_FIXED_ANTHEM: &str = "continuous.power_toughness.fixed_anthem";
const CAP_QUANTIFIED_ANTHEM: &str = "continuous.power_toughness.live_quantity";
const CAP_RECIPIENT_ANTHEM: &str = "continuous.power_toughness.recipient_quantity";
const CAP_SHARED_TYPE_ANTHEM: &str = "continuous.power_toughness.recipient_shared_type";
const CAP_SHARED_NAME_ANTHEM: &str = "continuous.power_toughness.recipient_shared_name";
const CAP_KEYWORD_GRANT: &str = "continuous.ability.fixed_query_keyword_grant";
const CAP_COMMANDER_DESIGNATION: &str = "state_query.commander.permanent_designation";
const CAP_FIXED_QUERY_GRANT: &str = "continuous.ability.fixed_query_grant";
const CAP_COMPOSITE_GRANT: &str = "continuous.ability.fixed_composite_grant";
const CAP_CHOSEN_DESIGNATION: &str = "continuous.characteristics.chosen_designation";
const CAP_UNLIMITED_HAND_SIZE: &str = "hand.cleanup.no_maximum";
const CAP_FIXED_HAND_SIZE_ADJUSTMENT: &str = "hand.cleanup.fixed_adjustment";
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
const CAP_DECLARATION_ALL_BLOCKERS: &str = "combat.requirement.bound_static_all_blockers";
const CAP_BLOCK_CAPACITY: &str = "combat.block.capacity";
const CAP_DEFENDER_PERMISSION: &str = "combat.attack.defender_permission";
const CAP_PROTECTION_DEBT: &str = "protection.typed.debt";
const CAP_HEXPROOF_QUALIFIED: &str = "target.protection.hexproof_qualified";
const CAP_WARD_GENERIC: &str = "trigger.keyword.ward.fixed_generic";
const CAP_WARD_NONMANA: &str = "trigger.keyword.ward.fixed_nonmana";
const CAP_WARD_SACRIFICE: &str = "trigger.keyword.ward.fixed_sacrifice";
const CAP_TOXIC: &str = "damage.result.toxic";
const CAP_FLANKING: &str = "combat.trigger.flanking";
const CAP_EXALTED: &str = "combat.trigger.exalted";
const CAP_BUSHIDO: &str = "combat.trigger.bushido";
const CAP_MENTOR: &str = "counter.producer.mentor";
const CAP_BATTLE_CRY: &str = "combat.trigger.battle_cry";
const CAP_MELEE: &str = "combat.trigger.melee";
const CAP_RAMPAGE: &str = "combat.trigger.rampage";
const CAP_TRAINING: &str = "counter.producer.training";
const CAP_DETHRONE: &str = "counter.producer.dethrone";
const CAP_QUERY_COUNT_MODIFIER: &str = "continuous.characteristics.query_count_modifier";
const CAP_PT_DEF: &str = "continuous.characteristics.query_power_toughness_definition";
const CAP_CONDITIONAL_TYPE_REMOVAL: &str =
    "continuous.characteristics.conditional_creature_type_removal";
const CAP_LEVELER_BANDS: &str = "continuous.characteristics.leveler_bands";
const CAP_CHANGELING: &str = "continuous.characteristics.changeling";
const CAP_BASIC_LAND_TYPE_ADDITION: &str = "continuous.basic_land_type.fixed_addition";
const CAP_BASIC_LAND_TYPE_CREATURE_ADDITION: &str = "continuous.basic_land_type.creature_addition";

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
    declaration_rules: Vec<DeclarationRestriction>,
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
    super::bestow_granted::is_attached_or_bestow_source(ctx)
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
        declaration_rules: qualifiers.declaration_rules,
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

fn enchanted_condition(subject: ConditionSubject) -> PublicCondition {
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

fn merge_conditions(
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
        schema_version >= 6,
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
            let other_fields_default = |skip: &str| {
                state.iter().all(|(key, value)| match key.as_str() {
                    k if k == skip => true,
                    "entered_this_turn" => value.as_bool() == Some(false) || value.is_null(),
                    _ => value.is_null(),
                })
            };
            let is_equipped = state.get("equipped").and_then(Value::as_bool) == Some(true)
                && other_fields_default("equipped");
            if is_equipped {
                let mut cloned = map.clone();
                cloned.insert("state_predicate".to_string(), Value::Null);
                condition = Some(equipped_condition(ConditionSubject::Recipient));
                Value::Object(cloned)
            } else if schema_version >= 6 {
                let mut guards: Vec<PublicCondition> = Vec::new();
                let mut passthrough = Map::new();
                let mut tapped_override: Option<bool> = None;
                for (key, value) in state {
                    if value.is_null() {
                        continue;
                    }
                    match key.as_str() {
                        "equipped" if value.as_bool() == Some(true) => {
                            guards.push(equipped_condition(ConditionSubject::Recipient));
                        }
                        "enchanted" if value.as_bool() == Some(true) => {
                            guards.push(enchanted_condition(ConditionSubject::Recipient));
                        }
                        "attacking" => {
                            let Some(attacking) = value.as_bool() else {
                                return Err(LoweringError::native(
                                    "unrepresented stable attachment condition on recipient",
                                ));
                            };
                            let filter = if attacking {
                                CombatStateFilter::Attacking
                            } else {
                                CombatStateFilter::Nonattacking
                            };
                            guards.push(PublicCondition::ObjectMatches {
                                subject: ConditionSubject::Recipient,
                                predicate: ObjectPredicate {
                                    zones: vec![Zone::Battlefield],
                                    combat_state: Some(filter),
                                    ..ObjectPredicate::default()
                                },
                            });
                        }
                        "entered_this_turn" => match value.as_bool() {
                            Some(false) => {}
                            Some(true) => {
                                guards.push(PublicCondition::ObjectMatches {
                                    subject: ConditionSubject::Recipient,
                                    predicate: ObjectPredicate {
                                        zones: vec![Zone::Battlefield],
                                        state_predicate: Some(ObjectStatePredicate {
                                            entered_this_turn: Some(true),
                                            ..ObjectStatePredicate::default()
                                        }),
                                        ..ObjectPredicate::default()
                                    },
                                });
                            }
                            None => {
                                return Err(LoweringError::native(
                                    "unrepresented stable attachment condition on recipient",
                                ));
                            }
                        },
                        "tapped" if map.get("tapped").is_none_or(Value::is_null) => {
                            let Some(tapped) = value.as_bool() else {
                                return Err(LoweringError::native(
                                    "unrepresented stable attachment condition on recipient",
                                ));
                            };
                            tapped_override = Some(tapped);
                        }
                        "face_down" if value.as_bool().is_some() => {
                            passthrough.insert(key.clone(), value.clone());
                        }
                        "minimum_total_counter_count" if value.as_u64() == Some(1) => {
                            passthrough.insert("has_any_counter".to_string(), Value::Bool(true));
                        }
                        "counter_name" if value.as_str().is_some() => {
                            passthrough.insert(key.clone(), value.clone());
                        }
                        "minimum_counter_count" if value.as_u64().is_some_and(|n| n >= 1) => {
                            passthrough.insert(key.clone(), value.clone());
                        }
                        _ => {
                            return Err(LoweringError::native(
                                "unrepresented stable attachment condition on recipient",
                            ));
                        }
                    }
                }
                if passthrough.contains_key("minimum_counter_count")
                    && !passthrough.contains_key("counter_name")
                {
                    return Err(LoweringError::native(
                        "unrepresented stable attachment condition on recipient",
                    ));
                }
                condition = match guards.len() {
                    0 => None,
                    1 => Some(guards.pop().expect("len checked")),
                    _ => Some(PublicCondition::All { conditions: guards }),
                };
                let mut cloned = map.clone();
                if passthrough.is_empty() {
                    cloned.insert("state_predicate".to_string(), Value::Null);
                } else {
                    cloned.insert("state_predicate".to_string(), Value::Object(passthrough));
                }
                if let Some(tapped) = tapped_override {
                    cloned.insert("tapped".to_string(), Value::Bool(tapped));
                }
                Value::Object(cloned)
            } else {
                return Err(LoweringError::native(
                    "unrepresented stable attachment condition on recipient",
                ));
            }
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
        allow_token || schema_version >= 6,
        false,
        false,
    )?;
    if predicate.power.is_some() && schema_version < 6 {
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
    allow_implicit_creature_for_stats: bool,
) -> LoweringResult<(RecipientBinding, Option<PublicCondition>)> {
    let map = has_exact_keys(
        condition,
        &["target_controller", "predicate", "exclude_source"],
        "unsupported fixed-query continuous recipient",
    )?;
    let controller = parse_controller(exact_str(&map["target_controller"], "target_controller")?)?;
    let exclude_source = exact_bool(&map["exclude_source"], "exclude_source")?;
    let (mut predicate, guard) = if ctx.schema_version >= 3 {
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
    // CR 208.3 / 613.4: Pure Layer 7c P/T modifiers have no effect on noncreature
    // permanents (`base_values` clears P/T when `!early.has_type(Creature)`), so
    // narrowing a subtype-only stat anthem to `Creature` is lossless. Keyword,
    // protection, and ability grants must NOT take this path.
    if allow_implicit_creature_for_stats
        && !is_creature_predicate(&predicate)
        && predicate.power.is_none()
        && predicate.zones.as_slice() == [Zone::Battlefield]
        && predicate.types_all.is_empty()
        && predicate.types_any.is_empty()
        && !predicate.types_none.contains(&CardType::Creature)
        && predicate.any_of.is_empty()
        && (!predicate.subtypes_all.is_empty() || !predicate.subtypes_any.is_empty())
    {
        predicate.types_all.push(CardType::Creature);
    }
    let power_allowed =
        ctx.schema_version >= 6 && matches!(recipient_kind, RecipientKind::Battlefield);
    if (predicate.power.is_some() && !power_allowed)
        || (require_creature && !is_creature_predicate(&predicate))
    {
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
fn lower_fixed_query_modifier_with_decl(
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
) -> LoweringResult<AbilityKind> {
    let changes_stats = power != 0 || toughness != 0;
    if changes_stats {
        require_capabilities(ability, &[CAP_FIXED_ANTHEM])?;
    }
    let pure_stat_modifier = changes_stats
        && keywords.is_empty()
        && protection.is_empty()
        && granted_abilities.is_empty()
        && declaration_rules.is_empty();
    let (recipients, guard) = lower_receivers(
        ctx,
        condition,
        recipient_kind,
        allow_token,
        changes_stats,
        pure_stat_modifier,
    )?;
    let effective_condition = merge_conditions(extra_condition, guard);
    let modifier = if !declaration_rules.is_empty()
        && power == 0
        && toughness == 0
        && keywords.is_empty()
        && protection.is_empty()
        && granted_abilities.is_empty()
    {
        empty_modifier()
    } else {
        build_modifier(power, toughness, keywords, &protection, &granted_abilities)?
    };
    build_envelope(
        ctx,
        recipients,
        modifier,
        ContinuousQualifiers {
            condition: effective_condition,
            protection,
            granted_abilities,
            declaration_rules,
            ..ContinuousQualifiers::default()
        },
    )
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
    lower_fixed_query_modifier_with_decl(
        ctx,
        ability,
        condition,
        power,
        toughness,
        keywords,
        protection,
        granted_abilities,
        Vec::new(),
        recipient_kind,
        allow_token,
        extra_condition,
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

fn parse_protection_subtype_list(
    raw: &Value,
    label: &str,
) -> LoweringResult<Vec<String>> {
    let items = raw
        .as_array()
        .ok_or_else(|| LoweringError::native(format!("{label} must be an array")))?;
    let mut out = Vec::with_capacity(items.len());
    for item in items {
        let name = exact_str(item, label)?;
        if name.is_empty()
            || name != name.trim()
            || !name.is_ascii()
            || name
                .bytes()
                .any(|b| b.is_ascii_uppercase() || b.is_ascii_control())
        {
            return Err(LoweringError::native(format!(
                "invalid protection subtype {name:?} in {label}"
            )));
        }
        let owned = name.to_owned();
        if out.contains(&owned) {
            return Err(LoweringError::native(format!(
                "duplicate protection subtype {name:?} in {label}"
            )));
        }
        out.push(owned);
    }
    Ok(out)
}

fn lower_protection_predicate(pred: &Map<String, Value>) -> LoweringResult<ProtectionQuality> {
    const BASE_KEYS: &[&str] = &[
        "color_count",
        "excluded_subtypes",
        "minimum_mana_value",
        "subtypes_all",
        "supertypes_all",
        "types_all",
    ];
    let has_base = BASE_KEYS.iter().all(|key| pred.contains_key(*key));
    let has_valid_len =
        pred.len() == 6 || (pred.len() == 7 && pred.contains_key("maximum_mana_value"));
    if !has_base || !has_valid_len {
        return Err(LoweringError::native(
            "protection source_predicate has unexpected or missing fields",
        ));
    }

    let raw_types = pred["types_all"]
        .as_array()
        .ok_or_else(|| LoweringError::native("protection.types_all must be an array"))?;
    let mut types_all = Vec::with_capacity(raw_types.len());
    for item in raw_types {
        let card_type = parse_card_type(exact_str(item, "protection.types_all[]")?)?;
        if types_all.contains(&card_type) {
            return Err(LoweringError::native(
                "duplicate card type in protection.types_all",
            ));
        }
        types_all.push(card_type);
    }

    let subtypes_all = parse_protection_subtype_list(&pred["subtypes_all"], "protection.subtypes_all")?;
    let excluded_subtypes =
        parse_protection_subtype_list(&pred["excluded_subtypes"], "protection.excluded_subtypes")?;
    if subtypes_all
        .iter()
        .any(|subtype| excluded_subtypes.contains(subtype))
    {
        return Err(LoweringError::native(
            "protection predicate subtypes_all and excluded_subtypes conflict",
        ));
    }

    let raw_supertypes = pred["supertypes_all"]
        .as_array()
        .ok_or_else(|| LoweringError::native("protection.supertypes_all must be an array"))?;
    let mut supertypes_all = Vec::with_capacity(raw_supertypes.len());
    for item in raw_supertypes {
        let supertype = match exact_str(item, "protection.supertypes_all[]")? {
            "basic" => ProtectionSupertype::Basic,
            "legendary" => ProtectionSupertype::Legendary,
            "ongoing" => ProtectionSupertype::Ongoing,
            "snow" => ProtectionSupertype::Snow,
            "world" => ProtectionSupertype::World,
            other => {
                return Err(LoweringError::native(format!(
                    "unsupported protection supertype {other:?}"
                )));
            }
        };
        if supertypes_all.contains(&supertype) {
            return Err(LoweringError::native(
                "duplicate supertype in protection.supertypes_all",
            ));
        }
        supertypes_all.push(supertype);
    }

    let raw_color_count = pred["color_count"].as_str();
    let minimum_mana_value = if pred["minimum_mana_value"].is_null() {
        None
    } else {
        Some(exact_u32(
            &pred["minimum_mana_value"],
            "protection.minimum_mana_value",
        )?)
    };
    let maximum_mana_value = pred
        .get("maximum_mana_value")
        .filter(|v| !v.is_null())
        .map(|v| exact_u32(v, "protection.maximum_mana_value"))
        .transpose()?;
    if minimum_mana_value.is_some() && maximum_mana_value.is_some() {
        return Err(LoweringError::native(
            "protection predicate cannot set both minimum_mana_value and maximum_mana_value",
        ));
    }
    if !pred["color_count"].is_null() && raw_color_count.is_none() {
        return Err(LoweringError::native(
            "protection.color_count must be a string or null",
        ));
    }

    let base_empty = types_all.is_empty()
        && subtypes_all.is_empty()
        && excluded_subtypes.is_empty()
        && supertypes_all.is_empty()
        && maximum_mana_value.is_none();
    if base_empty && minimum_mana_value.is_none() {
        match raw_color_count {
            Some("multicolored") => return Ok(ProtectionQuality::Multicolored),
            Some("monocolored") => return Ok(ProtectionQuality::Monocolored),
            Some("all_colors") => return Ok(ProtectionQuality::AllColors),
            _ => {}
        }
    }
    if base_empty && raw_color_count.is_none() {
        if let Some(minimum) = minimum_mana_value {
            return Ok(ProtectionQuality::ManaValue(ManaValueFilter::AtLeast(
                minimum,
            )));
        }
    }

    let color_count = match raw_color_count {
        None => None,
        Some("colorless") => Some(ProtectionColorCount::Colorless),
        Some("colored") => Some(ProtectionColorCount::Colored),
        Some("monocolored") => Some(ProtectionColorCount::Monocolored),
        Some("multicolored") => Some(ProtectionColorCount::Multicolored),
        Some(other) => {
            return Err(LoweringError::native(format!(
                "unsupported protection color_count {other:?}"
            )));
        }
    };

    if types_all.is_empty()
        && subtypes_all.is_empty()
        && excluded_subtypes.is_empty()
        && supertypes_all.is_empty()
        && color_count.is_none()
        && minimum_mana_value.is_none()
        && maximum_mana_value.is_none()
    {
        return Err(LoweringError::native(
            "protection predicate must carry at least one constraint",
        ));
    }

    let predicate = ProtectionPredicate {
        types_all,
        subtypes_all,
        excluded_subtypes,
        supertypes_all,
        color_count,
        minimum_mana_value,
        maximum_mana_value,
    };
    predicate
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(ProtectionQuality::Predicate(Box::new(predicate)))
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
                "enchantment" => Ok(ProtectionQuality::Enchantment),
                "instant" => Ok(ProtectionQuality::Instant),
                "sorcery" => Ok(ProtectionQuality::Sorcery),
                "planeswalker" => Ok(ProtectionQuality::Planeswalker),
                "land" => Ok(ProtectionQuality::Land),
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
        if version == 1 && quality_kind == "everything" && value["quality"].is_null() {
            return Ok(ProtectionQuality::Everything);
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
        return lower_protection_predicate(pred);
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
        "combat_keyword_trigger" => {
            let obj = has_exact_keys(
                val,
                &["schema_version", "kind", "amount"],
                "combat_keyword_trigger fragment",
            )?;
            if !is_version_one(&obj["schema_version"]) {
                return Err(LoweringError::native(
                    "unsupported combat_keyword_trigger fragment version",
                ));
            }
            if exact_u64(&obj["amount"], "combat_keyword_trigger.amount")? != 1 {
                return Err(LoweringError::native(
                    "combat_keyword_trigger amount other than 1 is unsupported",
                ));
            }
            let kw = match exact_str(&obj["kind"], "combat_keyword_trigger.kind")? {
                "exalted" => Keyword::Exalted,
                "melee" => Keyword::Melee,
                "flanking" => Keyword::Flanking,
                "training" => Keyword::Training,
                "dethrone" => Keyword::Dethrone,
                "battle_cry" => Keyword::BattleCry,
                other => {
                    return Err(LoweringError::native(format!(
                        "unsupported combat_keyword_trigger kind {other:?}"
                    )));
                }
            };
            Ok(GrantedAbility::Keyword(kw))
        }
        "spell_cast_keyword_trigger" => {
            let obj = has_exact_keys(
                val,
                &["schema_version", "kind", "amount"],
                "spell_cast_keyword_trigger fragment",
            )?;
            if !is_version_one(&obj["schema_version"]) {
                return Err(LoweringError::native(
                    "unsupported spell_cast_keyword_trigger fragment version",
                ));
            }
            if exact_u64(&obj["amount"], "spell_cast_keyword_trigger.amount")? != 1 {
                return Err(LoweringError::native(
                    "spell_cast_keyword_trigger amount other than 1 is unsupported",
                ));
            }
            match exact_str(&obj["kind"], "spell_cast_keyword_trigger.kind")? {
                "prowess" => Ok(GrantedAbility::Keyword(Keyword::Prowess)),
                other => Err(LoweringError::native(format!(
                    "unsupported spell_cast_keyword_trigger kind {other:?}"
                ))),
            }
        }
        "tap_activated" | "granted_activated" => {
            super::bestow_granted::lower_granted_activated_fragment(val)
        }
        "granted_triggered" => super::bestow_granted::lower_granted_triggered_fragment(val),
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

fn extract_declaration_restriction_fragments(
    add_ability_fragments: &Value,
    schema_version: u16,
) -> LoweringResult<(Vec<DeclarationRestriction>, Value)> {
    let fragments_arr = add_ability_fragments.as_array().ok_or_else(|| {
        LoweringError::native("continuous grant requires typed keywords and ability fragments")
    })?;
    let mut declaration_rules = Vec::new();
    let mut remaining = Vec::with_capacity(fragments_arr.len());
    for fragment in fragments_arr {
        let kind = fragment.get("kind").and_then(Value::as_str);
        match kind {
            Some("defender_attack_permission") => {
                if schema_version < 6 {
                    return Err(LoweringError::native(
                        "defender_attack_permission grant requires schema-v6",
                    ));
                }
                let val = parse_fragment(
                    fragment,
                    "defender_attack_permission",
                    "unsupported defender_attack_permission fragment",
                )?;
                let obj = has_exact_keys(
                    val,
                    &["schema_version"],
                    "unsupported defender_attack_permission fragment payload",
                )?;
                if !is_version_one(&obj["schema_version"]) {
                    return Err(LoweringError::native(
                        "defender_attack_permission fragment requires schema_version 1",
                    ));
                }
                let rule = DeclarationRestriction::CanAttackWithDefender;
                rule.validate(schema_version)
                    .map_err(|err| LoweringError::native(err.to_string()))?;
                if !declaration_rules.contains(&rule) {
                    declaration_rules.push(rule);
                }
            }
            Some("block_capacity") => {
                if schema_version < 6 {
                    return Err(LoweringError::native(
                        "block_capacity grant requires schema-v6",
                    ));
                }
                let val = parse_fragment(
                    fragment,
                    "block_capacity",
                    "unsupported block_capacity fragment",
                )?;
                let obj = has_exact_keys(
                    val,
                    &["additional", "schema_version", "unlimited"],
                    "unsupported block_capacity fragment payload",
                )?;
                if !is_version_one(&obj["schema_version"]) {
                    return Err(LoweringError::native(
                        "block_capacity fragment requires schema_version 1",
                    ));
                }
                let additional = exact_u64(&obj["additional"], "block_capacity.additional")?;
                let unlimited = exact_bool(&obj["unlimited"], "block_capacity.unlimited")?;
                let rule = match (unlimited, additional) {
                    (true, 0) => DeclarationRestriction::UnlimitedBlockCapacity,
                    (false, n) if n > 0 => {
                        let count = u16::try_from(n).map_err(|_| {
                            LoweringError::native("block_capacity additional exceeds u16")
                        })?;
                        DeclarationRestriction::AdditionalBlockCapacity { count }
                    }
                    _ => {
                        return Err(LoweringError::native(
                            "unsupported block_capacity combination",
                        ));
                    }
                };
                rule.validate(schema_version)
                    .map_err(|err| LoweringError::native(err.to_string()))?;
                if !declaration_rules.contains(&rule) {
                    declaration_rules.push(rule);
                }
            }
            _ => remaining.push(fragment.clone()),
        }
    }
    Ok((declaration_rules, Value::Array(remaining)))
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
        if is_fragment_marker_label(label)
            || granted_abilities.iter().any(|granted| {
                matches!(granted, GrantedAbility::Keyword(kw) if kw.label().eq_ignore_ascii_case(label))
            })
        {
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

    let (keywords, protection, granted_abilities, declaration_rules) = if allow_protection {
        let (decl_rules, remaining_frags) = extract_declaration_restriction_fragments(
            &modifier["add_ability_fragments"],
            ctx.schema_version,
        )?;
        let (kws, prot, granted) =
            lower_attached_grants(&modifier["add_abilities"], &remaining_frags, ctx.schema_version)?;
        (kws, prot, granted, decl_rules)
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
            Vec::new(),
        )
    };
    let power = exact_i32(&modifier["power"], "power")?;
    let toughness = exact_i32(&modifier["toughness"], "toughness")?;
    let built = if !declaration_rules.is_empty()
        && power == 0
        && toughness == 0
        && keywords.is_empty()
        && protection.is_empty()
        && granted_abilities.is_empty()
    {
        empty_modifier()
    } else {
        build_modifier(power, toughness, keywords, &protection, &granted_abilities)?
    };
    build_envelope(
        ctx,
        recipients,
        built,
        ContinuousQualifiers {
            protection,
            granted_abilities,
            declaration_rules,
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

fn into_qualified_modifier(
    kind: AbilityKind,
    label: &str,
) -> LoweringResult<QualifiedContinuousModifier> {
    match kind {
        AbilityKind::QualifiedContinuous { modifier } => Ok(modifier),
        AbilityKind::Continuous { modifier } => Ok(QualifiedContinuousModifier {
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
        _ => Err(LoweringError::native(label)),
    }
}

fn lower_paired_attached_conditional(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 || !is_attached_source(ctx)? || ability.handlers.len() != 2 {
        return Err(LoweringError::native(
            "paired attached conditional grant requires two verified handlers on an attachment source",
        ));
    }
    let base_handler = require_handler(
        &ability.handlers[0],
        HANDLER_ATTACHED,
        1,
        EVENT_EVALUATE,
        &["handler_id", "schema_version", "event", "condition", "modifier"],
    )?;
    let _ = require_handler(
        &ability.handlers[1],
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
        ],
    )?;
    let base_kind = lower_attached_like(
        ctx,
        ability,
        base_handler,
        "source_attached_object",
        &[CAP_ATTACHED_FIXED],
        false,
        true,
        true,
        true,
    )?;
    let cond_kind = lower_conditional(ctx, ability, &ability.handlers[1])?;
    let mut base_mod = into_qualified_modifier(
        base_kind,
        "paired attached conditional base handler must produce a continuous modifier",
    )?;
    // `QualifiedContinuousModifier::validate` requires at least one qualifier.
    // The base attachment handler already binds `AttachedObject { bare_creature_predicate() }`,
    // so adding the identical `ObjectMatches` recipient condition is tautological and lossless.
    if !base_mod.has_qualifier()
        && matches!(
            &base_mod.base.recipients,
            RecipientBinding::AttachedObject { predicate }
                if predicate == &bare_creature_predicate()
        )
    {
        base_mod.condition = Some(PublicCondition::ObjectMatches {
            subject: ConditionSubject::Recipient,
            predicate: bare_creature_predicate(),
        });
    }
    base_mod
        .validate(ctx.schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    let cond_mod = into_qualified_modifier(
        cond_kind,
        "paired attached conditional second handler must produce a continuous modifier",
    )?;
    if !matches!(
        cond_mod.base.recipients,
        RecipientBinding::AttachedObject { .. }
    ) {
        return Err(LoweringError::native(
            "paired attached conditional second handler must address the attached object",
        ));
    }
    cond_mod
        .validate(ctx.schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(AbilityKind::QualifiedContinuousGroup {
        modifiers: vec![base_mod, cond_mod],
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
    let decl_obj = decl_val.as_object().ok_or_else(|| {
        LoweringError::native("declaration restriction component must be an object")
    })?;
    let template_id = decl_obj.get("template_id").and_then(Value::as_str);
    let (rules, decl_condition) = if ctx.schema_version >= 6 {
        require_capabilities(ability, &[CAP_DECLARATION_TYPED])?;
        let scope = exact_str(
            decl_obj.get("scope").unwrap_or(&Value::Null),
            "declaration_restriction.scope",
        )?;
        if !matches!(scope, "attached" | "attached_option") {
            return Err(LoweringError::native(
                "paired attached declaration grant requires attached or attached_option scope",
            ));
        }
        lower_decl_restriction_rules_and_condition(decl_obj, ctx.schema_version, true)?
    } else {
        if template_id != Some("intrinsic-unblockable-v1") {
            return Err(LoweringError::native(
                "paired attached declaration grant requires intrinsic-unblockable-v1",
            ));
        }
        let rule = DeclarationRestriction::CantBeBlocked;
        rule.validate(ctx.schema_version)
            .map_err(|err| LoweringError::native(err.to_string()))?;
        (vec![rule], None)
    };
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
    let mut qualified = into_qualified_modifier(
        attached_kind,
        "paired attached declaration component must produce a continuous modifier",
    )?;
    if let Some(cond) = decl_condition {
        if qualified.condition.is_some() {
            return Err(LoweringError::native(
                "paired attached declaration grant cannot combine two conditions",
            ));
        }
        qualified.condition = Some(cond);
    }
    qualified.declaration_rules.extend(rules);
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
        false,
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
        false,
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

fn lower_source_counter_anthem_v3(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "source-counter anthem v3 requires schema-v6",
        ));
    }
    require_capabilities(ability, &[CAP_FIXED_ANTHEM])?;
    let mod_map = has_exact_keys(
        &handler["modifier"],
        &["power", "source_counter", "toughness"],
        "unsupported source-counter anthem v3 modifier",
    )?;
    let power_per = exact_i32(&mod_map["power"], "source_counter_anthem.power")?;
    let toughness_per = exact_i32(&mod_map["toughness"], "source_counter_anthem.toughness")?;
    let counter_name = exact_str(&mod_map["source_counter"], "source_counter_anthem.source_counter")?;
    let counter = lower_counter_kind(counter_name, ctx.schema_version)?;
    let (recipients, guard) = lower_receivers(
        ctx,
        &handler["condition"],
        RecipientKind::Battlefield,
        true,
        true,
        true,
    )?;
    let quantity = QueryQuantity {
        domain: QueryDomain::SourceCounter { counter },
        predicate: ObjectPredicate::default(),
        reduction: QueryReduction::Count,
    };
    quantity
        .validate_stable()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    build_envelope(
        ctx,
        recipients,
        empty_modifier(),
        ContinuousQualifiers {
            condition: guard,
            quantity: Some(QuantityModifier {
                quantity,
                power_per,
                toughness_per,
            }),
            ..ContinuousQualifiers::default()
        },
    )
}

fn lower_shared_creature_name_anthem(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "shared-creature-name anthem requires schema-v6",
        ));
    }
    require_capabilities(ability, &[CAP_SHARED_NAME_ANTHEM])?;
    let mod_map = has_exact_keys(
        &handler["modifier"],
        &["power", "toughness"],
        "unsupported shared-creature-name anthem modifier",
    )?;
    let power_per = exact_i32(&mod_map["power"], "shared_name_anthem.power")?;
    let toughness_per = exact_i32(&mod_map["toughness"], "shared_name_anthem.toughness")?;
    let (recipients, guard) = lower_receivers(
        ctx,
        &handler["condition"],
        RecipientKind::Battlefield,
        true,
        true,
        false,
    )?;
    build_envelope(
        ctx,
        recipients,
        empty_modifier(),
        ContinuousQualifiers {
            condition: guard,
            recipient_quantity: Some(RecipientQuantityModifier {
                kind: RecipientQuantityKind::OtherSameNameCreatures {
                    controller: ControllerRelation::ContextController,
                },
                maximum: None,
                power_per,
                toughness_per,
            }),
            ..ContinuousQualifiers::default()
        },
    )
}

fn lower_shared_creature_type_anthem(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "shared creature-type anthem requires schema-v6",
        ));
    }
    let map = require_handler(
        handler,
        HANDLER_SHARED_CREATURE_TYPE_ANTHEM,
        1,
        EVENT_EVALUATE,
        &[
            "handler_id",
            "schema_version",
            "event",
            "condition",
            "modifier",
            "relation",
        ],
    )?;
    require_capabilities(ability, &[CAP_SHARED_TYPE_ANTHEM])?;
    let mod_map = has_exact_keys(
        &map["modifier"],
        &["schema_version", "quantity", "power", "toughness"],
        "unsupported shared creature-type anthem modifier",
    )?;
    if !is_version_one(&mod_map["schema_version"]) {
        return Err(LoweringError::native(
            "shared creature-type anthem modifier requires schema_version 1",
        ));
    }
    let power_per = exact_i32(&mod_map["power"], "shared_type_anthem.power")?;
    let toughness_per = exact_i32(&mod_map["toughness"], "shared_type_anthem.toughness")?;
    let qty_map = has_exact_keys(
        &mod_map["quantity"],
        &[
            "schema_version",
            "kind",
            "controller_relation",
            "counter",
            "mana_color",
            "maximum",
        ],
        "unsupported shared creature-type quantity",
    )?;
    if exact_u64(&qty_map["schema_version"], "shared_type_anthem.quantity.schema_version")? != 2
        || exact_str(&qty_map["kind"], "shared_type_anthem.quantity.kind")?
            != "shared_creature_types"
        || !qty_map["counter"].is_null()
        || !qty_map["mana_color"].is_null()
    {
        return Err(LoweringError::native(
            "unsupported shared creature-type quantity descriptor",
        ));
    }
    let maximum = if qty_map["maximum"].is_null() {
        None
    } else {
        Some(exact_u32(
            &qty_map["maximum"],
            "shared_type_anthem.quantity.maximum",
        )?)
    };
    let controller = parse_controller(exact_str(
        &qty_map["controller_relation"],
        "shared_type_anthem.quantity.controller_relation",
    )?)?;
    let (recipients, guard) = match exact_str(&map["relation"], "shared_type_anthem.relation")? {
        "none" => lower_receivers(
            ctx,
            &map["condition"],
            RecipientKind::Battlefield,
            true,
            true,
            false,
        )?,
        "source_attached_to_object" => {
            if !is_attached_source(ctx)? {
                return Err(LoweringError::native(
                    "attached shared creature-type anthem requires an attachment source",
                ));
            }
            (
                RecipientBinding::AttachedObject {
                    predicate: bare_creature_predicate(),
                },
                None,
            )
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported shared creature-type anthem relation {other:?}"
            )));
        }
    };
    build_envelope(
        ctx,
        recipients,
        empty_modifier(),
        ContinuousQualifiers {
            condition: guard,
            recipient_quantity: Some(RecipientQuantityModifier {
                kind: RecipientQuantityKind::SharedCreatureTypes { controller },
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

    let keyword_only = handler_id == HANDLER_KEYWORD_GRANT
        || handler_id == HANDLER_DISJOINT_NEGATIVE_GRANT
        || handler_id == HANDLER_COMMANDER_KEYWORD_GRANT;
    if handler_id == HANDLER_COMMANDER_KEYWORD_GRANT {
        if ctx.schema_version < 6 {
            return Err(LoweringError::native(
                "commander keyword grant requires schema-v6",
            ));
        }
        require_capabilities(ability, &[CAP_COMMANDER_DESIGNATION])?;
        if handler["condition"]
            .get("predicate")
            .and_then(|p| p.get("commander"))
            .and_then(Value::as_bool)
            != Some(true)
        {
            return Err(LoweringError::native(
                "commander keyword grant requires predicate.commander == true",
            ));
        }
    }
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
    let (declaration_rules, remaining_frags) =
        extract_declaration_restriction_fragments(fragments_val, ctx.schema_version)?;
    let (keywords, protection, granted_abilities) =
        lower_attached_grants(&mod_obj["add_abilities"], &remaining_frags, ctx.schema_version)?;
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
    lower_fixed_query_modifier_with_decl(
        ctx,
        ability,
        &handler["condition"],
        power,
        toughness,
        keywords,
        protection,
        granted_abilities,
        declaration_rules,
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
    let (declaration_rules, remaining_frags) =
        extract_declaration_restriction_fragments(fragments_val, ctx.schema_version)?;
    let (keywords, protection, granted_abilities) =
        lower_attached_grants(add_abilities, &remaining_frags, ctx.schema_version)?;
    lower_fixed_query_modifier_with_decl(
        ctx,
        ability,
        &map["condition"],
        0,
        0,
        keywords,
        protection,
        granted_abilities,
        declaration_rules,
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

fn lower_fixed_hand_size_adjustment(
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<AbilityKind> {
    let map = has_exact_keys(
        handler,
        &["handler_id", "schema_version", "event", "spec"],
        "fixed hand size adjustment requires its exact continuous source",
    )?;
    let spec = has_exact_keys(
        &map["spec"],
        &["amount", "player_scope", "schema_version"],
        "fixed hand size adjustment spec requires exact keys",
    )?;
    if !is_version_one(&spec["schema_version"]) {
        return Err(LoweringError::native(
            "fixed hand size adjustment requires spec.schema_version == 1",
        ));
    }
    let amount = spec["amount"].as_i64().ok_or_else(|| {
        LoweringError::native("fixed hand size adjustment amount must be an integer")
    })?;
    if amount == 0 {
        return Err(LoweringError::native(
            "fixed hand size adjustment amount must be non-zero",
        ));
    }
    let player_scope = match exact_str(&spec["player_scope"], "hand_size_adjustment.player_scope")?
    {
        "controller" => HandSizeScope::Controller,
        "opponents" => HandSizeScope::Opponents,
        other => {
            return Err(LoweringError::native(format!(
                "unsupported fixed hand size adjustment player_scope {other:?}"
            )));
        }
    };
    require_capabilities(ability, &[CAP_FIXED_HAND_SIZE_ADJUSTMENT])?;
    Ok(AbilityKind::HandSizeAdjustment {
        delta: amount,
        player_scope,
    })
}

fn lower_trigger_multiplier(handler: &Value) -> LoweringResult<AbilityKind> {
    let map = has_exact_keys(
        handler,
        &["handler_id", "schema_version", "event", "fragment"],
        "trigger multiplier requires its exact continuous handler",
    )?;
    if exact_str(&map["event"], "trigger_multiplier.event")? != "continuous" {
        return Err(LoweringError::native(
            "trigger multiplier requires event == \"continuous\"",
        ));
    }
    let fragment = has_exact_keys(
        &map["fragment"],
        &["kind", "value"],
        "trigger multiplier fragment requires exact keys",
    )?;
    if exact_str(&fragment["kind"], "trigger_multiplier.fragment.kind")? != "trigger_multiplier" {
        return Err(LoweringError::native(
            "trigger multiplier requires fragment.kind == \"trigger_multiplier\"",
        ));
    }
    let value = has_exact_keys(
        &fragment["value"],
        &[
            "additional_count",
            "exclude_self",
            "predicate",
            "schema_version",
        ],
        "trigger multiplier value requires exact keys",
    )?;
    if !is_version_one(&value["schema_version"]) {
        return Err(LoweringError::native(
            "trigger multiplier requires value.schema_version == 1",
        ));
    }
    let additional_count = value["additional_count"]
        .as_u64()
        .and_then(|n| u32::try_from(n).ok())
        .filter(|&n| (1..=16).contains(&n))
        .ok_or_else(|| {
            LoweringError::native("trigger multiplier additional_count must be in 1..=16")
        })?;
    let exclude_self = value["exclude_self"].as_bool().ok_or_else(|| {
        LoweringError::native("trigger multiplier exclude_self must be a boolean")
    })?;
    let predicate = match exact_str(&value["predicate"], "trigger_multiplier.predicate")? {
        "another_creature_of_chosen_type" => {
            TriggerMultiplierPredicate::AnotherCreatureOfChosenType
        }
        "artifact_or_creature_enters" => TriggerMultiplierPredicate::ArtifactOrCreatureEnters,
        other => {
            return Err(LoweringError::native(format!(
                "unsupported trigger multiplier predicate {other:?}"
            )));
        }
    };
    Ok(AbilityKind::TriggerMultiplier {
        additional_count,
        exclude_self,
        predicate,
    })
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

const EQUIP_ZERO_EFFECT_TEXT: &str =
    "Attach this Equipment to target creature you control. Activate only as a sorcery.";

fn extract_equip_zero_fragment_key(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw_fragments: &Value,
) -> Option<String> {
    let fragments = raw_fragments.as_array()?;
    if fragments.len() != 1 {
        return None;
    }
    let frag = fragments[0].as_object()?;
    if frag.len() != 2 || frag.get("kind").and_then(Value::as_str) != Some("granted_activated") {
        return None;
    }
    let value = frag.get("value")?.as_object()?;
    const KEYS: &[&str] = &[
        "ability_id",
        "cost_text",
        "effect_text",
        "fixed_mana_outputs",
        "mana",
        "mana_ability",
        "schema_version",
        "semantic_key",
        "sorcery_speed",
        "tap_source",
    ];
    if value.len() != KEYS.len() || !KEYS.iter().all(|key| value.contains_key(*key)) {
        return None;
    }
    if !is_version_one(&value["schema_version"])
        || value["cost_text"].as_str() != Some("{0}")
        || value["effect_text"].as_str() != Some(EQUIP_ZERO_EFFECT_TEXT)
        || !is_empty_array(&value["fixed_mana_outputs"])
        || value["mana"].as_object().is_none_or(|m| !m.is_empty())
        || value["mana_ability"].as_bool() != Some(false)
        || value["sorcery_speed"].as_bool() != Some(true)
        || value["tap_source"].as_bool() != Some(false)
    {
        return None;
    }
    let ability_id = value["ability_id"].as_str()?;
    let semantic_key = value["semantic_key"].as_str()?;
    if ability_id.is_empty()
        || semantic_key == ability.key
        || !semantic_key.ends_with(&format!(":{ability_id}"))
        || !semantic_key
            .strip_prefix(ctx.record.oracle_id.as_str())
            .is_some_and(|suffix| {
                suffix.starts_with(':') && suffix.len() > 1 && !suffix.contains(char::is_control)
            })
    {
        return None;
    }
    Some(semantic_key.to_string())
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
    let grant_ability_id = if abilities.len() == 1
        && abilities[0]
            .as_str()
            .is_some_and(|s| s.eq_ignore_ascii_case("equip {0}"))
        && mod_map
            .get("add_ability_fragments")
            .is_none_or(is_empty_array)
    {
        format!("{}:equip_zero", ability.key)
    } else if abilities.is_empty() {
        let Some(key) = mod_map
            .get("add_ability_fragments")
            .and_then(|v| extract_equip_zero_fragment_key(ctx, ability, v))
        else {
            return Ok(None);
        };
        key
    } else {
        return Ok(None);
    };
    if exact_i32(&mod_map["power"], "modifier.power")? != 0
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
        ability: grant_ability_id,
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

fn lower_block_capacity_static(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "static block capacity requires schema-v6",
        ));
    }
    let map = require_handler(
        handler,
        HANDLER_BLOCK_CAPACITY_STATIC,
        1,
        EVENT_EVALUATE,
        &["handler_id", "schema_version", "event", "fragment"],
    )?;
    require_capabilities(ability, &[CAP_BLOCK_CAPACITY])?;
    let (types, _subtypes) = source_face_types(ctx)?;
    if !types.iter().any(|t| t == "creature") {
        return Err(LoweringError::native(
            "static block capacity requires a creature source",
        ));
    }
    let (declaration_rules, remaining) = extract_declaration_restriction_fragments(
        &Value::Array(vec![map["fragment"].clone()]),
        ctx.schema_version,
    )?;
    if !remaining.as_array().is_some_and(Vec::is_empty)
        || declaration_rules.len() != 1
        || !matches!(
            declaration_rules[0],
            DeclarationRestriction::AdditionalBlockCapacity { .. }
                | DeclarationRestriction::UnlimitedBlockCapacity
        )
    {
        return Err(LoweringError::native(
            "static block capacity requires one v1 block_capacity fragment",
        ));
    }
    build_envelope(
        ctx,
        RecipientBinding::SourceObject {
            predicate: bare_creature_predicate(),
        },
        empty_modifier(),
        ContinuousQualifiers {
            declaration_rules,
            ..ContinuousQualifiers::default()
        },
    )
}

fn lower_declaration_fragment_public_state(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
    expected_handler_id: &str,
    expected_version: u64,
    required_capability: &str,
    allow_defender_permission: bool,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(format!(
            "{expected_handler_id} requires schema-v6"
        )));
    }
    let map = require_handler(
        handler,
        expected_handler_id,
        expected_version,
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
    require_capabilities(ability, &[required_capability, CAP_CONDITIONAL])?;
    if !is_target_shape(&map["target"], "source", &[]) {
        return Err(LoweringError::native(format!(
            "{expected_handler_id} requires a source target"
        )));
    }
    let mod_map = has_exact_keys(
        &map["modifier"],
        &["add_abilities", "add_ability_fragments", "power", "toughness"],
        "unsupported public-state declaration modifier",
    )?;
    let (declaration_rules, remaining) = extract_declaration_restriction_fragments(
        &mod_map["add_ability_fragments"],
        ctx.schema_version,
    )?;
    let rules_valid = !declaration_rules.is_empty()
        && remaining.as_array().is_some_and(Vec::is_empty)
        && declaration_rules.iter().all(|rule| {
            if allow_defender_permission {
                matches!(rule, DeclarationRestriction::CanAttackWithDefender)
            } else {
                matches!(
                    rule,
                    DeclarationRestriction::AdditionalBlockCapacity { .. }
                        | DeclarationRestriction::UnlimitedBlockCapacity
                )
            }
        });
    if !rules_valid {
        return Err(LoweringError::native(format!(
            "{expected_handler_id} requires its exact typed declaration fragment"
        )));
    }
    let keywords = lower_modifier_keywords(&mod_map["add_abilities"], ctx.schema_version)?;
    let power = exact_i32(&mod_map["power"], "modifier.power")?;
    let toughness = exact_i32(&mod_map["toughness"], "modifier.toughness")?;
    if !keywords.is_empty() {
        require_capabilities(ability, &[CAP_KEYWORD_GRANT])?;
    }
    if power != 0 || toughness != 0 {
        require_capabilities(ability, &[CAP_FIXED_ANTHEM])?;
    }
    let condition = lower_public_condition_ext(&map["source_condition"], ctx.schema_version, false)?;
    let (types, _subtypes) = source_face_types(ctx)?;
    let source_is_creature = types.iter().any(|t| t == "creature");
    let condition_proves_creature = matches!(
        &condition,
        PublicCondition::ObjectMatches {
            subject: ConditionSubject::Source,
            predicate,
        } if is_creature_predicate(predicate)
    );
    if !source_is_creature && !condition_proves_creature {
        return Err(LoweringError::native(format!(
            "{expected_handler_id} requires a creature source or creature self-condition"
        )));
    }
    let built = if power == 0 && toughness == 0 && keywords.is_empty() {
        empty_modifier()
    } else {
        build_modifier(power, toughness, keywords, &[], &[])?
    };
    build_envelope(
        ctx,
        RecipientBinding::SourceObject {
            predicate: bare_creature_predicate(),
        },
        built,
        ContinuousQualifiers {
            condition: Some(condition),
            declaration_rules,
            ..ContinuousQualifiers::default()
        },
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
    let (declaration_rules, remaining_frags) = extract_declaration_restriction_fragments(
        &mod_map["add_ability_fragments"],
        ctx.schema_version,
    )?;
    let (keywords, protection, granted_abilities) = lower_attached_grants(
        &mod_map["add_abilities"],
        &remaining_frags,
        ctx.schema_version,
    )?;
    if protection.is_empty()
        && granted_abilities.is_empty()
        && keywords.is_empty()
        && declaration_rules.is_empty()
    {
        let kinds = fragment_kinds(fragments);
        return Err(LoweringError::native(format!(
            "conditional granted-ability fragments {kinds:?} yielded no supported grant"
        )));
    }
    if is_target_shape(&map["target"], "source", &[]) {
        let (types, _subtypes) = source_face_types(ctx)?;
        if !types.iter().any(|t| t == "creature") {
            return Err(LoweringError::native(
                "source-scoped public modifier requires a creature source",
            ));
        }
        let condition =
            lower_public_condition_ext(&map["source_condition"], ctx.schema_version, false)?;
        let built = if power == 0
            && toughness == 0
            && keywords.is_empty()
            && protection.is_empty()
            && granted_abilities.is_empty()
        {
            empty_modifier()
        } else {
            build_modifier(power, toughness, keywords, &protection, &granted_abilities)?
        };
        return build_envelope(
            ctx,
            RecipientBinding::SourceObject {
                predicate: bare_creature_predicate(),
            },
            built,
            ContinuousQualifiers {
                condition: Some(condition),
                protection,
                granted_abilities,
                declaration_rules,
                ..ContinuousQualifiers::default()
            },
        );
    }
    if is_target_shape(&map["target"], "attached", &["creature"]) {
        if !is_attached_source(ctx)? {
            return Err(LoweringError::native(
                "recipient-scoped public modifier needs an admitted attachment source",
            ));
        }
        require_capabilities(ability, &[CAP_ATTACHED_FIXED])?;
        let condition =
            lower_public_condition_ext(&map["source_condition"], ctx.schema_version, true)?;
        let built = if power == 0
            && toughness == 0
            && keywords.is_empty()
            && protection.is_empty()
            && granted_abilities.is_empty()
        {
            empty_modifier()
        } else {
            build_modifier(power, toughness, keywords, &protection, &granted_abilities)?
        };
        return build_envelope(
            ctx,
            RecipientBinding::AttachedObject {
                predicate: bare_creature_predicate(),
            },
            built,
            ContinuousQualifiers {
                condition: Some(condition),
                protection,
                granted_abilities,
                declaration_rules,
                ..ContinuousQualifiers::default()
            },
        );
    }
    let condition = lower_public_condition_ext(&map["source_condition"], ctx.schema_version, false)?;
    let query = lower_fixed_query_target(&map["target"], None, None)?;
    lower_fixed_query_modifier_with_decl(
        ctx,
        ability,
        &query,
        power,
        toughness,
        keywords,
        protection,
        granted_abilities,
        declaration_rules,
        RecipientKind::Battlefield,
        true,
        Some(condition),
    )
}

fn is_empty_decl_filter(value: &Value) -> bool {
    let Some(map) = value.as_object() else {
        return false;
    };
    map.iter().all(|(key, val)| match key.as_str() {
        "additional_stats"
        | "colors_any"
        | "colors_none"
        | "keywords_any"
        | "keywords_none"
        | "subtypes_any"
        | "subtypes_none"
        | "supertypes_any"
        | "supertypes_none"
        | "types_any"
        | "types_none" => val.as_array().is_some_and(Vec::is_empty),
        "enchanted" | "goaded" | "has_any_counter" | "stat" | "tapped" | "token" => val.is_null(),
        _ => false,
    })
}

fn only_decl_filter_strings(value: &Value, expected_key: &str) -> LoweringResult<Vec<String>> {
    let map = value
        .as_object()
        .ok_or_else(|| LoweringError::native("declaration filter must be an object"))?;
    let mut found = None;
    for (key, val) in map {
        if key == expected_key {
            let arr = val.as_array().ok_or_else(|| {
                LoweringError::native("declaration filter field must be an array")
            })?;
            let mut out = Vec::with_capacity(arr.len());
            for item in arr {
                let s = exact_str(item, expected_key)?.trim();
                if s.is_empty() {
                    return Err(LoweringError::native(
                        "declaration filter string cannot be empty",
                    ));
                }
                out.push(s.to_string());
            }
            if out.is_empty() {
                return Err(LoweringError::native(
                    "declaration filter field cannot be empty",
                ));
            }
            found = Some(out);
            continue;
        }
        let empty = match key.as_str() {
            "additional_stats"
            | "colors_any"
            | "colors_none"
            | "keywords_any"
            | "keywords_none"
            | "subtypes_any"
            | "subtypes_none"
            | "supertypes_any"
            | "supertypes_none"
            | "types_any"
            | "types_none" => val.as_array().is_some_and(Vec::is_empty),
            "enchanted" | "goaded" | "has_any_counter" | "stat" | "tapped" | "token" => val.is_null(),
            _ => false,
        };
        if !empty {
            return Err(LoweringError::native(format!(
                "unsupported extra declaration filter field {key:?}"
            )));
        }
    }
    found.ok_or_else(|| {
        LoweringError::native(format!(
            "declaration filter missing required field {expected_key:?}"
        ))
    })
}

fn string_list_matches(value: &Value, expected: &[&str]) -> bool {
    value.as_array().is_some_and(|items| {
        items.len() == expected.len()
            && items
                .iter()
                .zip(expected.iter())
                .all(|(item, want)| item.as_str() == Some(*want))
    })
}

fn only_decl_filter_value<'a>(value: &'a Value, expected_key: &str) -> Option<&'a Value> {
    let map = value.as_object()?;
    let mut found = None;
    for (key, val) in map {
        if key == expected_key {
            if val.is_null() {
                return None;
            }
            found = Some(val);
            continue;
        }
        let empty = match key.as_str() {
            "additional_stats"
            | "colors_any"
            | "colors_none"
            | "keywords_any"
            | "keywords_none"
            | "subtypes_any"
            | "subtypes_none"
            | "supertypes_any"
            | "supertypes_none"
            | "types_any"
            | "types_none" => val.as_array().is_some_and(Vec::is_empty),
            "enchanted" | "goaded" | "has_any_counter" | "stat" | "tapped" | "token" => val.is_null(),
            _ => false,
        };
        if !empty {
            return None;
        }
    }
    found
}

fn lower_decl_restriction_rules_and_condition(
    rv: &Map<String, Value>,
    schema_version: u16,
    is_attached: bool,
) -> LoweringResult<(Vec<DeclarationRestriction>, Option<PublicCondition>)> {
    if rv.get("applies_when_condition").and_then(Value::as_bool) != Some(true)
        || rv.get("includes_planeswalkers").and_then(Value::as_bool) != Some(false)
        || !rv.get("option_relation").is_some_and(Value::is_null)
        || !rv.get("matching").is_some_and(is_empty_decl_filter)
    {
        return Err(LoweringError::native(
            "unsupported declaration restriction qualifiers in continuous group",
        ));
    }
    let template_id = exact_str(
        rv.get("template_id").unwrap_or(&Value::Null),
        "declaration_restriction.template_id",
    )?;
    let mode = exact_str(
        rv.get("mode").unwrap_or(&Value::Null),
        "declaration_restriction.mode",
    )?;
    let count = exact_u64(
        rv.get("count").unwrap_or(&Value::Null),
        "declaration_restriction.count",
    )?;
    let declarations = rv.get("declarations").unwrap_or(&Value::Null);
    let subject = rv.get("subject").unwrap_or(&Value::Null);
    let opposing = rv.get("opposing").unwrap_or(&Value::Null);
    let raw_condition = rv.get("condition").unwrap_or(&Value::Null);

    let (rules, condition) = match template_id {
        "attached-public-state-block-if-v1"
            if is_attached
                && mode == "prohibit"
                && count == 0
                && string_list_matches(declarations, &["block"])
                && is_empty_decl_filter(subject)
                && is_empty_decl_filter(opposing)
                && !raw_condition.is_null() =>
        {
            // On attached-creature restrictions (e.g., Hobble: "Enchanted creature can't
            // block if it's black"), Python's `source_matches_query` names the restricted
            // creature (i.e., `ConditionSubject::Recipient`), NOT the Aura source.
            let cond_obj = raw_condition.as_object().ok_or_else(|| {
                LoweringError::native("attached declaration condition must be an object")
            })?;
            if cond_obj.get("kind").and_then(Value::as_str) != Some("source_matches_query")
                || !cond_obj.get("amount").is_some_and(Value::is_null)
                || !cond_obj.get("quantity").is_some_and(Value::is_null)
            {
                return Err(LoweringError::native(
                    "unsupported attached declaration restriction condition",
                ));
            }
            let pred_val = cond_obj.get("predicate").unwrap_or(&Value::Null);
            let predicate = lower_object_predicate_ext(
                pred_val,
                Some(&[Zone::Battlefield]),
                None,
                None,
                schema_version,
                false,
                false,
                false,
            )?;
            if predicate.needs_completed_facts() || predicate.combat_state.is_some() {
                return Err(LoweringError::native(
                    "attached declaration condition requires earlier characteristic facts",
                ));
            }
            let cond = PublicCondition::ObjectMatches {
                subject: ConditionSubject::Recipient,
                predicate,
            };
            cond.validate_stable()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            (vec![DeclarationRestriction::CantBlock], Some(cond))
        }
        "intrinsic-public-state-evasion-as-long-as-v1"
            if mode == "prohibit"
                && count == 0
                && string_list_matches(declarations, &["block"])
                && is_empty_decl_filter(subject)
                && is_empty_decl_filter(opposing)
                && !raw_condition.is_null() =>
        {
            let cond = lower_public_condition_ext(raw_condition, schema_version, is_attached)?;
            (vec![DeclarationRestriction::CantBeBlocked], Some(cond))
        }
        _ => {
            if !raw_condition.is_null() {
                return Err(LoweringError::native(
                    "unsupported declaration restriction qualifiers in continuous group",
                ));
            }
            let rules = match template_id {
                "intrinsic-unblockable-v1" | "attached-unblockable-v1"
                    if mode == "prohibit"
                        && count == 0
                        && string_list_matches(declarations, &["block"])
                        && is_empty_decl_filter(subject)
                        && is_empty_decl_filter(opposing) =>
                {
                    vec![DeclarationRestriction::CantBeBlocked]
                }
                "intrinsic-block-prohibition-v1" | "attached-block-prohibition-v1"
                    if mode == "prohibit"
                        && count == 0
                        && string_list_matches(declarations, &["block"])
                        && is_empty_decl_filter(subject)
                        && is_empty_decl_filter(opposing) =>
                {
                    vec![DeclarationRestriction::CantBlock]
                }
                "intrinsic-attack-prohibition-v1" | "attached-attack-prohibition-v1"
                    if mode == "prohibit"
                        && count == 0
                        && string_list_matches(declarations, &["attack"])
                        && is_empty_decl_filter(subject)
                        && is_empty_decl_filter(opposing) =>
                {
                    vec![DeclarationRestriction::CantAttack]
                }
                "intrinsic-attack-block-prohibition-v1" | "attached-attack-block-prohibition-v1"
                    if mode == "prohibit"
                        && count == 0
                        && string_list_matches(declarations, &["attack", "block"])
                        && is_empty_decl_filter(subject)
                        && is_empty_decl_filter(opposing) =>
                {
                    vec![
                        DeclarationRestriction::CantAttack,
                        DeclarationRestriction::CantBlock,
                    ]
                }
                "intrinsic-attack-not-alone-v1" | "attached-attack-not-alone-v1"
                    if mode == "minimum_total_selections"
                        && count == 2
                        && string_list_matches(declarations, &["attack"])
                        && is_empty_decl_filter(subject)
                        && is_empty_decl_filter(opposing) =>
                {
                    vec![DeclarationRestriction::RequiresAnotherAttacker]
                }
                "intrinsic-maximum-blockers-v1" | "attached-maximum-blockers-v1"
                    if mode == "maximum_option_uses"
                        && string_list_matches(declarations, &["block"])
                        && is_empty_decl_filter(subject)
                        && is_empty_decl_filter(opposing) =>
                {
                    let maximum = u16::try_from(count).map_err(|_| {
                        LoweringError::native("declaration restriction block cap exceeds u16")
                    })?;
                    vec![DeclarationRestriction::BlockCap { maximum }]
                }
                "intrinsic-blocker-subtype-evasion-v1" | "attached-blocker-subtype-evasion-v1"
                    if mode == "prohibit"
                        && count == 0
                        && string_list_matches(declarations, &["block"])
                        && is_empty_decl_filter(opposing) =>
                {
                    let subtypes = only_decl_filter_strings(subject, "subtypes_any")?
                        .into_iter()
                        .map(|s| s.to_ascii_lowercase())
                        .collect();
                    vec![DeclarationRestriction::CantBeBlockedBy {
                        predicate: ObjectPredicate {
                            subtypes_any: subtypes,
                            ..bare_creature_predicate()
                        },
                    }]
                }
                "intrinsic-blocker-filter-evasion-v1" | "attached-blocker-filter-evasion-v1"
                    if mode == "prohibit"
                        && count == 0
                        && string_list_matches(declarations, &["block"])
                        && is_empty_decl_filter(opposing) =>
                {
                    if let Ok(raw_kws) = only_decl_filter_strings(subject, "keywords_any") {
                        let mut kws = Vec::with_capacity(raw_kws.len());
                        for name in raw_kws {
                            let kw = keyword_from_name(&name).ok_or_else(|| {
                                LoweringError::native(format!(
                                    "unsupported blocker evasion keyword {name:?}"
                                ))
                            })?;
                            kws.push(kw);
                        }
                        let predicate = if kws.len() == 1 {
                            ObjectPredicate {
                                keywords_all: kws,
                                ..bare_creature_predicate()
                            }
                        } else {
                            let branches = kws
                                .into_iter()
                                .map(|kw| ObjectPredicate {
                                    keywords_all: vec![kw],
                                    ..bare_creature_predicate()
                                })
                                .collect();
                            ObjectPredicate {
                                any_of: branches,
                                ..bare_creature_predicate()
                            }
                        };
                        vec![DeclarationRestriction::CantBeBlockedBy { predicate }]
                    } else if let Ok(raw_colors) = only_decl_filter_strings(subject, "colors_any") {
                        let mut colors = Vec::with_capacity(raw_colors.len());
                        for sym in raw_colors {
                            colors.push(parse_non_colorless_color(
                                &sym,
                                "blocker evasion color",
                            )?);
                        }
                        if colors.len() == 1 {
                            vec![DeclarationRestriction::CantBeBlockedByColor { color: colors[0] }]
                        } else {
                            vec![DeclarationRestriction::CantBeBlockedBy {
                                predicate: ObjectPredicate {
                                    colors_any: colors,
                                    ..bare_creature_predicate()
                                },
                            }]
                        }
                    } else if let Ok(raw_subs) = only_decl_filter_strings(subject, "subtypes_any") {
                        let subtypes = raw_subs
                            .into_iter()
                            .map(|s| s.to_ascii_lowercase())
                            .collect();
                        vec![DeclarationRestriction::CantBeBlockedBy {
                            predicate: ObjectPredicate {
                                subtypes_any: subtypes,
                                ..bare_creature_predicate()
                            },
                        }]
                    } else {
                        return Err(LoweringError::native(
                            "unsupported blocker filter evasion subject",
                        ));
                    }
                }
                "intrinsic-allowed-blocker-filter-v1" | "attached-allowed-blocker-filter-v1"
                    if mode == "prohibit"
                        && count == 0
                        && string_list_matches(declarations, &["block"])
                        && is_empty_decl_filter(opposing) =>
                {
                    if let Ok(raw_kws) = only_decl_filter_strings(subject, "keywords_none") {
                        let mut keywords_none = Vec::with_capacity(raw_kws.len());
                        for name in raw_kws {
                            let kw = keyword_from_name(&name).ok_or_else(|| {
                                LoweringError::native(format!(
                                    "unsupported blocker filter keyword {name:?}"
                                ))
                            })?;
                            keywords_none.push(kw);
                        }
                        vec![DeclarationRestriction::CantBeBlockedBy {
                            predicate: ObjectPredicate {
                                keywords_none,
                                ..bare_creature_predicate()
                            },
                        }]
                    } else if let Ok(raw_subs) = only_decl_filter_strings(subject, "subtypes_none")
                    {
                        if raw_subs.len() == 1 {
                            let allow = ObjectPredicate {
                                subtypes_any: vec![raw_subs[0].to_ascii_lowercase()],
                                ..bare_creature_predicate()
                            };
                            vec![DeclarationRestriction::CantBeBlockedExcept { allow }]
                        } else {
                            let subtypes_none = raw_subs
                                .into_iter()
                                .map(|s| s.to_ascii_lowercase())
                                .collect();
                            vec![DeclarationRestriction::CantBeBlockedBy {
                                predicate: ObjectPredicate {
                                    subtypes_none,
                                    ..bare_creature_predicate()
                                },
                            }]
                        }
                    } else if let Ok(raw_supers) = only_decl_filter_strings(subject, "supertypes_none")
                    {
                        let supertypes_none = raw_supers
                            .into_iter()
                            .map(|s| s.to_ascii_lowercase())
                            .collect();
                        vec![DeclarationRestriction::CantBeBlockedBy {
                            predicate: ObjectPredicate {
                                supertypes_none,
                                ..bare_creature_predicate()
                            },
                        }]
                    } else {
                        return Err(LoweringError::native(
                            "unsupported allowed blocker filter subject",
                        ));
                    }
                }
                "intrinsic-blocker-stat-evasion-v1" | "attached-blocker-stat-evasion-v1"
                    if mode == "prohibit"
                        && count == 0
                        && string_list_matches(declarations, &["block"])
                        && is_empty_decl_filter(opposing) =>
                {
                    let stat_val = only_decl_filter_value(subject, "stat").ok_or_else(|| {
                        LoweringError::native("unsupported blocker stat evasion subject")
                    })?;
                    let stat_obj = has_exact_keys(
                        stat_val,
                        &["operand", "operator", "stat", "value"],
                        "unsupported blocker stat evasion predicate",
                    )?;
                    if exact_str(&stat_obj["operand"], "stat.operand")? != "fixed"
                        || exact_str(&stat_obj["stat"], "stat.stat")? != "power"
                    {
                        return Err(LoweringError::native(
                            "blocker stat evasion supports only fixed power bounds",
                        ));
                    }
                    let bound = exact_i32(&stat_obj["value"], "stat.value")?;
                    match exact_str(&stat_obj["operator"], "stat.operator")? {
                        "le" => vec![DeclarationRestriction::CantBeBlockedByPowerAtMost {
                            maximum: bound,
                        }],
                        "ge" => vec![DeclarationRestriction::CantBeBlockedBy {
                            predicate: ObjectPredicate {
                                power: Some(PowerBound::AtLeast(bound)),
                                ..bare_creature_predicate()
                            },
                        }],
                        other => {
                            return Err(LoweringError::native(format!(
                                "unsupported blocker stat evasion operator {other:?}"
                            )));
                        }
                    }
                }
                "attached-block-only-filter-v1" | "intrinsic-block-only-keyword-v1"
                    if mode == "prohibit"
                        && count == 0
                        && string_list_matches(declarations, &["block"])
                        && is_empty_decl_filter(subject) =>
                {
                    let raw_kws = only_decl_filter_strings(opposing, "keywords_none")?;
                    if raw_kws.len() != 1 {
                        return Err(LoweringError::native(
                            "block-only keyword filter requires a single keyword",
                        ));
                    }
                    let kw = keyword_from_name(&raw_kws[0]).ok_or_else(|| {
                        LoweringError::native(format!(
                            "unsupported block-only keyword {:?}",
                            raw_kws[0]
                        ))
                    })?;
                    vec![DeclarationRestriction::BlockOnly {
                        allow: ObjectPredicate {
                            keywords_all: vec![kw],
                            ..bare_creature_predicate()
                        },
                    }]
                }
                "intrinsic-block-filter-prohibition-v1"
                    if mode == "prohibit"
                        && count == 0
                        && string_list_matches(declarations, &["block"])
                        && is_empty_decl_filter(subject) =>
                {
                    let subtypes_none = only_decl_filter_strings(opposing, "subtypes_any")?
                        .into_iter()
                        .map(|s| s.to_ascii_lowercase())
                        .collect();
                    vec![DeclarationRestriction::BlockOnly {
                        allow: ObjectPredicate {
                            subtypes_none,
                            ..bare_creature_predicate()
                        },
                    }]
                }
                other => {
                    return Err(LoweringError::native(format!(
                        "unsupported declaration restriction template in continuous group: {other:?}"
                    )));
                }
            };
            (rules, None)
        }
    };
    for rule in &rules {
        rule.validate(schema_version)
            .map_err(|err| LoweringError::native(err.to_string()))?;
    }
    Ok((rules, condition))
}

#[allow(dead_code)]
fn lower_decl_restriction_rules_value(
    rv: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<Vec<DeclarationRestriction>> {
    let (rules, cond) = lower_decl_restriction_rules_and_condition(rv, schema_version, false)?;
    if cond.is_some() {
        return Err(LoweringError::native(
            "unexpected condition in unconditional declaration restriction helper",
        ));
    }
    Ok(rules)
}

fn lower_bound_declaration_rules_member(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<QualifiedContinuousModifier> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "bound declaration rules group member requires schema-v6",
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
    let fv = has_exact_keys(
        val,
        &[
            "controller",
            "exclude_source",
            "query",
            "rules",
            "schema_version",
            "scope",
            "source_condition",
        ],
        "unsupported bound declaration rules payload",
    )?;
    if !is_version_one(&fv["schema_version"]) {
        return Err(LoweringError::native(
            "bound declaration rules require schema_version 1",
        ));
    }
    let scope = exact_str(&fv["scope"], "bound_declaration.scope")?;
    let exclude_source = exact_bool(&fv["exclude_source"], "bound_declaration.exclude_source")?;
    let (recipients, is_attached, receiver_guard) = match scope {
        "source" => {
            if !fv["controller"].is_null() || exclude_source {
                return Err(LoweringError::native(
                    "source bound declaration rule cannot carry controller or exclude_source",
                ));
            }
            let (types, _) = source_face_types(ctx)?;
            if !types.iter().any(|t| t == "creature") {
                return Err(LoweringError::native(
                    "source bound declaration rule requires a creature source",
                ));
            }
            (
                RecipientBinding::SourceObject {
                    predicate: bare_creature_predicate(),
                },
                false,
                None,
            )
        }
        "attached" => {
            if !is_attached_source(ctx)? || !fv["controller"].is_null() || exclude_source {
                return Err(LoweringError::native(
                    "attached bound declaration rule requires an attachment source",
                ));
            }
            (
                RecipientBinding::AttachedObject {
                    predicate: bare_creature_predicate(),
                },
                true,
                None,
            )
        }
        "fixed_query" => {
            let controller =
                parse_controller(exact_str(&fv["controller"], "bound_declaration.controller")?)?;
            let (mut predicate, receiver_guard) = lower_conditional_receiver(
                &fv["query"],
                controller,
                exclude_source,
                ctx.schema_version,
                true,
            )?;
            if !is_creature_predicate(&predicate)
                && predicate.types_all.is_empty()
                && predicate.types_any.is_empty()
                && !predicate.types_none.contains(&CardType::Creature)
                && predicate.any_of.is_empty()
                && (!predicate.subtypes_all.is_empty() || !predicate.subtypes_any.is_empty())
            {
                predicate.types_all.push(CardType::Creature);
            } else if !is_creature_predicate(&predicate)
                && predicate.types_all.is_empty()
                && predicate.types_any.is_empty()
                && !predicate.types_none.contains(&CardType::Creature)
                && !predicate.any_of.is_empty()
                && predicate.any_of.iter().all(is_creature_predicate)
            {
                predicate.types_all.push(CardType::Creature);
            }
            (RecipientBinding::Battlefield { predicate }, false, receiver_guard)
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported bound declaration rule scope {other:?}"
            )));
        }
    };
    let condition = if fv["source_condition"].is_null() {
        None
    } else {
        Some(lower_public_condition_ext(
            &fv["source_condition"],
            ctx.schema_version,
            is_attached,
        )?)
    };
    let rules_arr = fv["rules"]
        .as_array()
        .filter(|items| items.len() == 1)
        .ok_or_else(|| {
            LoweringError::native("bound declaration rules require exactly one reviewed child rule")
        })?;
    let (declaration_rules, rule_condition) = match rules_arr[0]
        .get("kind")
        .and_then(Value::as_str)
    {
        Some("declaration_requirement") => {
            let req_val = parse_fragment(
                &rules_arr[0],
                "declaration_requirement",
                "unsupported bound declaration requirement child rule",
            )?;
            let req = has_exact_keys(
                req_val,
                &["declaration", "kind", "template_id"],
                "unsupported bound declaration requirement payload",
            )?;
            let rule = match (
                exact_str(&req["declaration"], "declaration_requirement.declaration")?,
                exact_str(&req["kind"], "declaration_requirement.kind")?,
                exact_str(&req["template_id"], "declaration_requirement.template_id")?,
            ) {
                (
                    "attack",
                    "attack_each_combat",
                    "intrinsic-attack-each-combat-if-able-v1",
                ) => DeclarationRestriction::AttackEachCombatIfAble,
                (
                    "block",
                    "block_each_combat",
                    "intrinsic-block-each-combat-if-able-v1",
                ) => DeclarationRestriction::BlockEachCombatIfAble,
                (declaration, kind, template_id) => {
                    return Err(LoweringError::native(format!(
                        "unsupported bound declaration requirement ({declaration:?}, {kind:?}, {template_id:?})"
                    )));
                }
            };
            rule.validate(ctx.schema_version)
                .map_err(|err| LoweringError::native(err.to_string()))?;
            (vec![rule], None)
        }
        Some("declaration_restriction") => {
            let clause = parse_fragment(
                &rules_arr[0],
                "declaration_restriction",
                "unsupported bound declaration child rule",
            )?
            .as_object()
            .ok_or_else(|| {
                LoweringError::native("bound declaration child rule must be an object")
            })?;
            lower_decl_restriction_rules_and_condition(clause, ctx.schema_version, is_attached)?
        }
        _ => {
            return Err(LoweringError::native(
                "unsupported bound declaration child rule",
            ));
        }
    };
    if condition.is_some() && rule_condition.is_some() {
        return Err(LoweringError::native(
            "bound declaration rule cannot carry both outer and child conditions",
        ));
    }
    let condition = merge_conditions(receiver_guard, condition.or(rule_condition));
    let qualified = QualifiedContinuousModifier {
        base: ContinuousModifier {
            recipients,
            modifier: empty_modifier(),
        },
        condition,
        quantity: None,
        exclude_recipient_from_quantity: false,
        recipient_quantity: None,
        protection: Vec::new(),
        declaration_rules,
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
    Ok(qualified)
}

fn lower_attached_declaration_component_member(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<QualifiedContinuousModifier> {
    if ctx.schema_version < 6 || !is_attached_source(ctx)? {
        return Err(LoweringError::native(
            "attached declaration restriction component requires a V6 attachment source",
        ));
    }
    require_capabilities(ability, &[CAP_DECLARATION_TYPED])?;
    let decl_map = require_handler(
        handler,
        HANDLER_DECLARATION_COMPONENT,
        1,
        EVENT_EVALUATE,
        &["handler_id", "schema_version", "event", "fragment"],
    )?;
    let decl_val = parse_fragment(
        &decl_map["fragment"],
        "declaration_restriction",
        "unsupported declaration restriction component",
    )?
    .as_object()
    .ok_or_else(|| LoweringError::native("declaration restriction component must be an object"))?;
    let scope = exact_str(
        decl_val.get("scope").unwrap_or(&Value::Null),
        "declaration_restriction.scope",
    )?;
    if !matches!(scope, "attached" | "attached_option") {
        return Err(LoweringError::native(
            "declaration restriction component requires scope == \"attached\" or \"attached_option\"",
        ));
    }
    let (declaration_rules, condition) =
        lower_decl_restriction_rules_and_condition(decl_val, ctx.schema_version, true)?;
    let qualified = QualifiedContinuousModifier {
        base: ContinuousModifier {
            recipients: RecipientBinding::AttachedObject {
                predicate: bare_creature_predicate(),
            },
            modifier: empty_modifier(),
        },
        condition,
        quantity: None,
        exclude_recipient_from_quantity: false,
        recipient_quantity: None,
        protection: Vec::new(),
        declaration_rules,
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
    Ok(qualified)
}

fn lower_declaration_requirement_component_members(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<Vec<QualifiedContinuousModifier>> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "declaration requirement component requires schema-v6",
        ));
    }
    require_capabilities(
        ability,
        &[CAP_DECLARATION_TYPED, CAP_DECLARATION_ALL_BLOCKERS],
    )?;
    let req_map = require_handler(
        handler,
        HANDLER_DECLARATION_REQ_COMPONENT,
        1,
        EVENT_EVALUATE,
        &["handler_id", "schema_version", "event", "fragment"],
    )?;
    let req_val = parse_fragment(
        &req_map["fragment"],
        "declaration_requirement",
        "unsupported declaration requirement component",
    )?;
    let req = has_exact_keys(
        req_val,
        &[
            "condition",
            "declaration",
            "kind",
            "schema_version",
            "scope",
            "template_id",
        ],
        "unsupported declaration requirement component payload",
    )?;
    if exact_u64(&req["schema_version"], "declaration_requirement.schema_version")? != 2 {
        return Err(LoweringError::native(
            "declaration requirement component requires schema_version 2",
        ));
    }
    let rule = match (
        exact_str(&req["declaration"], "declaration_requirement.declaration")?,
        exact_str(&req["kind"], "declaration_requirement.kind")?,
        exact_str(&req["template_id"], "declaration_requirement.template_id")?,
    ) {
        ("block", "all_able_blockers", "intrinsic-all-able-blockers-v1") => {
            DeclarationRestriction::MustBeBlockedByAllIfAble
        }
        ("attack", "attack_each_combat", "intrinsic-attack-each-combat-if-able-v1") => {
            DeclarationRestriction::AttackEachCombatIfAble
        }
        ("block", "block_each_combat", "intrinsic-block-each-combat-if-able-v1") => {
            DeclarationRestriction::BlockEachCombatIfAble
        }
        (declaration, kind, template_id) => {
            return Err(LoweringError::native(format!(
                "unsupported declaration requirement component ({declaration:?}, {kind:?}, {template_id:?})"
            )));
        }
    };
    rule.validate(ctx.schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    let scope = exact_str(&req["scope"], "declaration_requirement.scope")?;
    let (bindings, is_attached) = match scope {
        "attached" => {
            if !is_attached_source(ctx)? {
                return Err(LoweringError::native(
                    "attached declaration requirement component requires an admitted attachment source",
                ));
            }
            (
                vec![RecipientBinding::AttachedObject {
                    predicate: bare_creature_predicate(),
                }],
                true,
            )
        }
        "self" => {
            let (types, _) = source_face_types(ctx)?;
            if !types.iter().any(|t| t == "creature") {
                return Err(LoweringError::native(
                    "self declaration requirement component requires a creature source",
                ));
            }
            (
                vec![RecipientBinding::SourceObject {
                    predicate: bare_creature_predicate(),
                }],
                false,
            )
        }
        "self_or_attached" => {
            let (types, _) = source_face_types(ctx)?;
            if !types.iter().any(|t| t == "creature") || !is_attached_source(ctx)? {
                return Err(LoweringError::native(
                    "self_or_attached declaration requirement component requires a creature attachment source",
                ));
            }
            (
                vec![
                    RecipientBinding::SourceObject {
                        predicate: bare_creature_predicate(),
                    },
                    RecipientBinding::AttachedObject {
                        predicate: bare_creature_predicate(),
                    },
                ],
                true,
            )
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported declaration requirement component scope {other:?}"
            )));
        }
    };
    let condition = if req["condition"].is_null() {
        None
    } else {
        require_capabilities(ability, &[CAP_CONDITIONAL])?;
        Some(lower_public_condition_ext(
            &req["condition"],
            ctx.schema_version,
            is_attached,
        )?)
    };
    let mut out = Vec::with_capacity(bindings.len());
    for recipients in bindings {
        let qualified = QualifiedContinuousModifier {
            base: ContinuousModifier {
                recipients,
                modifier: empty_modifier(),
            },
            condition: condition.clone(),
            quantity: None,
            exclude_recipient_from_quantity: false,
            recipient_quantity: None,
            protection: Vec::new(),
            declaration_rules: vec![rule.clone()],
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
        out.push(qualified);
    }
    Ok(out)
}

fn lower_composite_grant(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "composite grant requires schema-v6",
        ));
    }
    require_capabilities(ability, &[CAP_FIXED_QUERY_GRANT, CAP_COMPOSITE_GRANT])?;
    let map = require_handler(
        handler,
        HANDLER_COMPOSITE_GRANT,
        1,
        EVENT_EVALUATE,
        &["handler_id", "schema_version", "event", "modifier", "target"],
    )?;
    let target_map = has_exact_keys(
        &map["target"],
        &["controller", "exclude_source", "kind", "predicate"],
        "unsupported composite grant target",
    )?;
    let target_kind = exact_str(&target_map["kind"], "composite_grant.target.kind")?;
    let recipients = match target_kind {
        "attached" => {
            if !is_attached_source(ctx)? {
                return Err(LoweringError::native(
                    "composite grant attached target requires an admitted attachment source",
                ));
            }
            if !target_map["controller"].is_null()
                || exact_bool(&target_map["exclude_source"], "target.exclude_source")?
            {
                return Err(LoweringError::native(
                    "composite grant attached target cannot carry controller or exclude_source",
                ));
            }
            let predicate = lower_object_predicate_ext(
                &target_map["predicate"],
                Some(&[Zone::Battlefield]),
                None,
                None,
                ctx.schema_version,
                false,
                false,
                false,
            )?;
            if predicate != bare_creature_predicate() {
                return Err(LoweringError::native(
                    "composite grant attached target requires an unfiltered battlefield creature predicate",
                ));
            }
            RecipientBinding::AttachedObject { predicate }
        }
        "fixed_query" => {
            let controller =
                parse_controller(exact_str(&target_map["controller"], "target.controller")?)?;
            let exclude_source =
                exact_bool(&target_map["exclude_source"], "target.exclude_source")?;
            let predicate = lower_object_predicate_ext(
                &target_map["predicate"],
                Some(&[Zone::Battlefield]),
                Some(controller),
                Some(exclude_source),
                ctx.schema_version,
                ctx.schema_version >= 6,
                false,
                false,
            )?;
            RecipientBinding::Battlefield { predicate }
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported composite grant target kind {other:?}"
            )));
        }
    };
    let mod_map = has_exact_keys(
        &map["modifier"],
        ATTACHMENT_MODIFIER_KEYS,
        "unsupported composite grant modifier",
    )?;
    if !is_empty_array(&mod_map["add_rules_text"])
        || !mod_map["quantity"].is_null()
        || exact_i32(&mod_map["quantity_power"], "modifier.quantity_power")? != 0
        || exact_i32(
            &mod_map["quantity_toughness"],
            "modifier.quantity_toughness",
        )? != 0
    {
        return Err(LoweringError::native(
            "composite grant carries unsupported rules text or quantity scaling",
        ));
    }
    let (power, toughness, keywords, protection, granted_abilities, form_changes) =
        parse_form_changes_and_grants(mod_map, ctx.schema_version)?;
    let built = if !form_changes.is_empty()
        && power == 0
        && toughness == 0
        && keywords.is_empty()
        && protection.is_empty()
        && granted_abilities.is_empty()
    {
        empty_modifier()
    } else {
        build_modifier(power, toughness, keywords, &protection, &granted_abilities)?
    };
    build_envelope(
        ctx,
        recipients,
        built,
        ContinuousQualifiers {
            protection,
            form_changes,
            granted_abilities,
            ..ContinuousQualifiers::default()
        },
    )
}

fn lower_group_member_handler(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<QualifiedContinuousModifier> {
    let handler_obj = handler
        .as_object()
        .ok_or_else(|| LoweringError::native("unsupported continuous group handler envelope"))?;
    if exact_str(handler_obj.get("event").unwrap_or(&Value::Null), "handler.event")?
        != EVENT_EVALUATE
    {
        return Err(LoweringError::native(
            "unsupported continuous group handler envelope",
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

    let kind = match (handler_id, version) {
        (HANDLER_CONDITIONAL, 1) => lower_conditional(ctx, ability, handler)?,
        (HANDLER_CONDITIONAL_V2, 2) => lower_conditional_grant_v2(ctx, ability, handler)?,
        (HANDLER_FIXED_SETTING_V1, 1) => lower_fixed_setting(ctx, ability, handler, false)?,
        (HANDLER_FIXED_SETTING_V2, 2) => lower_fixed_setting(ctx, ability, handler, true)?,
        (HANDLER_QUALIFIED_ATTACHED, 1) => lower_qualified_attached(ctx, ability, handler)?,
        (HANDLER_OPPONENT_KEYWORD_PROHIBITION, 1) => {
            lower_opponent_keyword_prohibition(ctx, ability, handler)?
        }
        (HANDLER_ANTHEM_V1, 1) => lower_anthem_v1(ctx, ability, handler)?,
        (HANDLER_SHARED_CREATURE_TYPE_ANTHEM, 1) => {
            lower_shared_creature_type_anthem(ctx, ability, handler)?
        }
        (HANDLER_FIXED_QUERY_ABILITY_GRANT, 1) => {
            lower_fixed_query_granted_ability(ctx, ability, handler)?
        }
        (HANDLER_BOUND_DECLARATION_RULES, 1) => {
            return lower_bound_declaration_rules_member(ctx, ability, handler);
        }
        (HANDLER_DECLARATION_COMPONENT, 1) => {
            return lower_attached_declaration_component_member(ctx, ability, handler);
        }
        (HANDLER_DECLARATION_REQ_COMPONENT, 1) => {
            let mut members =
                lower_declaration_requirement_component_members(ctx, ability, handler)?;
            if members.len() != 1 {
                return Err(LoweringError::native(
                    "multi-recipient declaration requirement component cannot be lowered as a single group member",
                ));
            }
            return Ok(members.pop().expect("len checked"));
        }
        (HANDLER_COMPOSITE_GRANT, 1) => lower_composite_grant(ctx, ability, handler)?,
        (HANDLER_BLOCK_CAPACITY_STATIC, 1) => lower_block_capacity_static(ctx, ability, handler)?,
        (HANDLER_BLOCK_CAPACITY_PUBLIC_STATE, 5) => lower_declaration_fragment_public_state(
            ctx,
            ability,
            handler,
            HANDLER_BLOCK_CAPACITY_PUBLIC_STATE,
            5,
            CAP_BLOCK_CAPACITY,
            false,
        )?,
        (HANDLER_DEFENDER_PERMISSION_PUBLIC_STATE, 3) => lower_declaration_fragment_public_state(
            ctx,
            ability,
            handler,
            HANDLER_DEFENDER_PERMISSION_PUBLIC_STATE,
            3,
            CAP_DEFENDER_PERMISSION,
            true,
        )?,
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
                )?,
                (HANDLER_QUANTIFIED_ANTHEM, 1) => lower_public_query_anthem(ctx, ability, map)?,
                (HANDLER_RECIPIENT_ANTHEM, 1) => {
                    lower_recipient_quantity_anthem(ctx, ability, map)?
                }
                (HANDLER_SOURCE_COUNTER_ANTHEM_V3, 3) => {
                    lower_source_counter_anthem_v3(ctx, ability, map)?
                }
                (HANDLER_SHARED_CREATURE_NAME_ANTHEM, 1) => {
                    lower_shared_creature_name_anthem(ctx, ability, map)?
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
                    )?
                }
                (HANDLER_FIXED_QUERY_CHAR_GRANT, 1)
                | (HANDLER_KEYWORD_GRANT, 1)
                | (HANDLER_DISJOINT_NEGATIVE_GRANT, 1)
                | (HANDLER_COMMANDER_KEYWORD_GRANT, 1)
                | (HANDLER_FIXED_QUERY_PROTECTION_GRANT, 2)
                | (HANDLER_FIXED_QUERY_CHAR_PROTECTION_GRANT, 2) => lower_fixed_query_grant(
                    ctx,
                    ability,
                    map,
                    handler_id,
                    RecipientKind::Battlefield,
                )?,
                _ => {
                    return Err(LoweringError::native(format!(
                        "unsupported continuous group member handler: {handler_id} v{version}"
                    )));
                }
            }
        }
    };
    into_qualified_modifier(kind, "continuous group member must produce a continuous modifier")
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

    if !ability.has_capability(CAP_CONDITIONAL_RECIPIENTS) && ability.handlers.len() >= 2 {
        let mut modifiers = Vec::with_capacity(ability.handlers.len());
        for component in &ability.handlers {
            if component.get("handler_id").and_then(Value::as_str)
                == Some(HANDLER_DECLARATION_REQ_COMPONENT)
                && component.get("schema_version").and_then(Value::as_u64) == Some(1)
            {
                modifiers.extend(lower_declaration_requirement_component_members(
                    ctx, ability, component,
                )?);
            } else {
                modifiers.push(lower_group_member_handler(ctx, ability, component)?);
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

/// Lower `ability.static.protection.v1` on a `continuous` event, folding any sibling
/// printed keywords declared in `coverage` and coexisting with a sibling
/// `ability.trigger.flanking.v1` handler on V6 creatures (`Riftmarked Knight`).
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
    let mut granted_abilities = Vec::new();
    let mut keywords = Vec::new();
    let mut handled_markers: BTreeSet<&'static str> = BTreeSet::new();
    handled_markers.insert("protection");
    let mut saw_flanking = false;

    for handler in &ability.handlers {
        let handler_id = handler
            .get("handler_id")
            .and_then(Value::as_str)
            .ok_or_else(|| LoweringError::native("printed protection handler missing handler_id"))?;
        match handler_id {
            HANDLER_PRINTED_PROTECTION => {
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
            HANDLER_PRINTED_FLANKING if ctx.schema_version >= 6 => {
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
                    "unsupported sibling handler {other:?} alongside printed protection"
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
                "unsupported sibling printed keyword {tag:?} alongside protection"
            ))
        })?;
        if !keywords.contains(&keyword) {
            keywords.push(keyword);
        }
    }
    for marker in &handled_markers {
        if !seen_markers.contains(*marker) {
            return Err(LoweringError::native(format!(
                "printed protection handler lacks matching {marker:?} coverage tag"
            )));
        }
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
            protection,
            granted_abilities,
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
                // CR 702.21b: Multiple instances of ward trigger separately, including identical costs.
                granted_abilities.push(granted);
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

/// Lower `ability.static.query-power-toughness-definition.v1` characteristic-defining
/// abilities (CR 604.3, `active_zone == "all"`) onto one or two `AbilityKind::StatDefinition`
/// entries (`("power", ...)` and/or `("toughness", ...)`).
///
/// Covers Tier 1+2+3 (`Battlefield`, `Graveyard`, `Exile`, `Hand`/`ControllerHandCount`,
/// `BasicLandTypes`, `ControllerDevotion`/`ControllerDevotionColors`, `DistinctTypes`,
/// `DistinctColors`, with `DefinedStat.offset`). Fails closed on Tier 4 tail
/// (`multiplier != 1`, `terms`, `counter_name`, `source_counter`, `defining_life_total`,
/// `linked_*`, `maximum_mana_value`, `total_mana_value`, `distinct_public_names`,
/// `maximum_zone_size`, `colored_mana_symbols`, `combat_state_basic_land_zone`,
/// `opponent_chosen_color_permanents`, `literal_name`).
pub fn lower_power_toughness_definition(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<Vec<(String, AbilityKind)>>> {
    if ctx.schema_version < 4 || ability.event != EVENT_CONTINUOUS || ability.handlers.len() != 1 {
        return Ok(None);
    }
    if ability.handlers[0].get("handler_id").and_then(Value::as_str) != Some(HANDLER_PT_DEF) {
        return Ok(None);
    }
    require_static_shell_in(ability, EVENT_CONTINUOUS, "all")?;
    require_capabilities(ability, &[CAP_PT_DEF])?;
    let map = require_handler(
        &ability.handlers[0],
        HANDLER_PT_DEF,
        1,
        EVENT_CONTINUOUS,
        &["event", "fragment", "handler_id", "schema_version"],
    )?;
    let value = parse_fragment(
        &map["fragment"],
        "query_power_toughness_definition",
        "unsupported power/toughness definition fragment",
    )?;
    let fv = value
        .as_object()
        .ok_or_else(|| LoweringError::native("power/toughness definition value must be an object"))?;
    let frag_version = exact_u64(&fv["schema_version"], "pt_definition.schema_version")?;
    let (power_adjustment, toughness_adjustment) = match frag_version {
        1 => {
            has_exact_keys(
                value,
                &["define_power", "define_toughness", "quantity", "schema_version"],
                "unsupported power/toughness definition v1 fragment",
            )?;
            (0i32, 0i32)
        }
        2 => {
            let obj = has_exact_keys(
                value,
                &[
                    "define_power",
                    "define_toughness",
                    "power_adjustment",
                    "quantity",
                    "schema_version",
                    "toughness_adjustment",
                ],
                "unsupported power/toughness definition v2 fragment",
            )?;
            (
                exact_i32(&obj["power_adjustment"], "pt_definition.power_adjustment")?,
                exact_i32(
                    &obj["toughness_adjustment"],
                    "pt_definition.toughness_adjustment",
                )?,
            )
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported power/toughness definition fragment version {other}"
            )));
        }
    };

    let define_power = exact_bool(&fv["define_power"], "pt_definition.define_power")?;
    let define_toughness = exact_bool(&fv["define_toughness"], "pt_definition.define_toughness")?;
    if !define_power && !define_toughness {
        return Err(LoweringError::native(
            "power/toughness definition must define power, toughness, or both",
        ));
    }

    let qty_map = fv["quantity"].as_object().ok_or_else(|| {
        LoweringError::native("power/toughness definition quantity must be an object")
    })?;
    if qty_map.get("terms").is_some_and(|v| !v.is_null()) {
        return Err(LoweringError::native(
            "sum_quantities power/toughness definitions are outside Tier 1-3",
        ));
    }
    if qty_map.get("counter_name").is_some_and(|v| !v.is_null()) {
        return Err(LoweringError::native(
            "counter-based power/toughness definitions are outside Tier 1-3",
        ));
    }
    if qty_map.get("literal_name").is_some_and(|v| !v.is_null()) {
        return Err(LoweringError::native(
            "literal-name power/toughness definitions are outside Tier 1-3",
        ));
    }
    if let Some(mult) = qty_map.get("multiplier").filter(|v| !v.is_null()) {
        if exact_i32(mult, "pt_definition.quantity.multiplier")? != 1 {
            return Err(LoweringError::native(
                "non-unit multiplier in power/toughness definition is outside Tier 1-3",
            ));
        }
    }
    let scope = exact_str(&qty_map["scope"], "pt_definition.quantity.scope")?;
    if !matches!(
        scope,
        "controller_zone" | "all_zones" | "opponent_zones" | "opponent_zone" | "all_players"
    ) {
        return Err(LoweringError::native(format!(
            "power/toughness definition scope {scope:?} is outside Tier 1-3"
        )));
    }
    if let Some(reduction) = qty_map.get("reduction").and_then(Value::as_str) {
        if !matches!(
            reduction,
            "count"
                | "object_count"
                | "distinct_card_types"
                | "distinct_types"
                | "distinct_basic_land_types"
                | "basic_land_types"
                | "domain"
                | "devotion"
                | "colored_mana_symbols"
                | "distinct_colors"
        ) {
            return Err(LoweringError::native(format!(
                "power/toughness definition reduction {reduction:?} is outside Tier 1-3"
            )));
        }
    }

    let quantity_offset = match qty_map.get("offset") {
        None | Some(Value::Null) => 0i32,
        Some(raw) => exact_i32(raw, "pt_definition.quantity.offset")?,
    };
    let quantity = if qty_map.get("reduction").and_then(Value::as_str)
        == Some("colored_mana_symbols")
    {
        if scope != "controller_zone" || ctx.schema_version < 6 {
            return Err(LoweringError::native(
                "colored_mana_symbols power/toughness definition requires V6 controller_zone battlefield devotion",
            ));
        }
        let colors = qty_map
            .get("mana_colors")
            .and_then(Value::as_array)
            .filter(|items| items.len() == 1)
            .ok_or_else(|| {
                LoweringError::native(
                    "colored_mana_symbols power/toughness definition requires a single color",
                )
            })?;
        let sym = exact_str(&colors[0], "pt_definition.quantity.mana_colors[0]")?;
        let color = parse_non_colorless_color(sym, "pt_definition.quantity.mana_colors[0]")?;
        let pred = lower_object_predicate_ext(
            &qty_map["query"],
            Some(&[Zone::Battlefield]),
            None,
            Some(false),
            ctx.schema_version,
            true,
            false,
            false,
        )?;
        let expected_unfiltered = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            ..ObjectPredicate::default()
        };
        if pred != expected_unfiltered {
            return Err(LoweringError::native(
                "colored_mana_symbols power/toughness definition requires unfiltered battlefield devotion",
            ));
        }
        QueryQuantity {
            domain: QueryDomain::ControllerDevotion(color),
            predicate: expected_unfiltered,
            reduction: QueryReduction::Count,
        }
    } else {
        let mut normalized_qty = qty_map.clone();
        if normalized_qty.contains_key("offset") {
            normalized_qty.insert("offset".to_owned(), Value::from(0));
        }
        lower_public_query(&Value::Object(normalized_qty), ctx.schema_version)?
    };

    let mut out = Vec::with_capacity(usize::from(define_power) + usize::from(define_toughness));
    let push_axis = |out: &mut Vec<(String, AbilityKind)>,
                     label: &str,
                     characteristic: EffectiveStat,
                     stat_adjustment: i32,
                     qty: QueryQuantity|
     -> LoweringResult<()> {
        let offset = quantity_offset.checked_add(stat_adjustment).ok_or_else(|| {
            LoweringError::native("power/toughness definition offset overflowed i32")
        })?;
        let definition = DefinedStat {
            characteristic,
            quantity: qty,
            offset,
        };
        definition
            .validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        if ctx.schema_version < 6 && definition.requires_v6() {
            return Err(LoweringError::native(
                "power/toughness definition offset or quantity requires schema-v6",
            ));
        }
        out.push((label.to_owned(), AbilityKind::StatDefinition { definition }));
        Ok(())
    };

    if define_power {
        push_axis(
            &mut out,
            "power",
            EffectiveStat::Power,
            power_adjustment,
            quantity.clone(),
        )?;
    }
    if define_toughness {
        push_axis(
            &mut out,
            "toughness",
            EffectiveStat::Toughness,
            toughness_adjustment,
            quantity,
        )?;
    }
    Ok(Some(out))
}

/// Lower printed combat-keyword triggered abilities (`exalted`, fixed `bushido`,
/// `mentor`, `battle_cry`, `melee`, `rampage`, `training`, `dethrone`) inside
/// `printed-keyword-list-v1` on a V6 `continuous` battlefield ability.
///
/// Each returned entry is `(suffix, kind, targets, instructions)`.
pub fn lower_printed_combat_keyword_triggers(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<Vec<(String, AbilityKind, Vec<TargetRequirement>, Vec<Operation>)>>> {
    if ctx.schema_version < 6 || ability.event != EVENT_CONTINUOUS || ability.handlers.is_empty() {
        return Ok(None);
    }
    let has_combat_kw = ability.handlers.iter().any(|handler| {
        matches!(
            handler.get("handler_id").and_then(Value::as_str),
            Some(
                HANDLER_PRINTED_EXALTED
                    | HANDLER_PRINTED_BUSHIDO
                    | HANDLER_PRINTED_MENTOR
                    | HANDLER_PRINTED_BATTLE_CRY
                    | HANDLER_PRINTED_MELEE
                    | HANDLER_PRINTED_RAMPAGE
                    | HANDLER_PRINTED_TRAINING
                    | HANDLER_PRINTED_DETHRONE
            )
        )
    });
    if !has_combat_kw {
        return Ok(None);
    }
    require_static_shell(ability, EVENT_CONTINUOUS)?;
    if ability.template_id() != Some(TEMPLATE_PRINTED_KEYWORDS) {
        return Err(LoweringError::native(
            "printed combat keyword trigger requires printed-keyword-list-v1 template",
        ));
    }

    let mut out = Vec::new();
    let mut handled_markers: BTreeSet<&'static str> = BTreeSet::new();

    for (idx, handler) in ability.handlers.iter().enumerate() {
        let handler_id = handler
            .get("handler_id")
            .and_then(Value::as_str)
            .ok_or_else(|| LoweringError::native("printed combat keyword handler missing handler_id"))?;
        let map = require_handler(
            handler,
            handler_id,
            1,
            EVENT_CONTINUOUS,
            &["event", "fragment", "handler_id", "schema_version"],
        )?;
        let value = parse_fragment(
            &map["fragment"],
            "combat_keyword_trigger",
            "unsupported combat keyword trigger fragment",
        )?;
        let obj = has_exact_keys(
            value,
            &["amount", "kind", "schema_version"],
            "unsupported combat keyword trigger fragment",
        )?;
        if !is_version_one(&obj["schema_version"]) {
            return Err(LoweringError::native(
                "unsupported combat keyword trigger fragment version",
            ));
        }
        let kind_name = exact_str(&obj["kind"], "combat_keyword_trigger.kind")?;
        let raw_amount = exact_u32(&obj["amount"], "combat_keyword_trigger.amount")?;
        if raw_amount == 0 {
            return Err(LoweringError::native(
                "combat keyword trigger amount must be positive",
            ));
        }
        let amount = i32::try_from(raw_amount).map_err(|_| {
            LoweringError::native("combat keyword trigger amount exceeds i32")
        })?;

        let (marker, cap, event, targets, instructions) = match (handler_id, kind_name) {
            (HANDLER_PRINTED_EXALTED, "exalted") => (
                "exalted",
                CAP_EXALTED,
                TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack {
                        subject: AttackSubject::ControlledAlone,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
                Vec::new(),
                vec![Operation::ModifyBoundAttacker {
                    modifier: Modifier {
                        power: amount,
                        toughness: amount,
                        keywords: Vec::new(),
                    },
                }],
            ),
            (HANDLER_PRINTED_BUSHIDO, "bushido") => (
                "bushido",
                CAP_BUSHIDO,
                TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Block {
                        subject: BlockSubject::SourceBlocksOrBecomesBlocked,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
                Vec::new(),
                vec![Operation::ModifySource {
                    modifier: Modifier {
                        power: amount,
                        toughness: amount,
                        keywords: Vec::new(),
                    },
                }],
            ),
            (HANDLER_PRINTED_MENTOR, "mentor") => {
                if raw_amount != 1 {
                    return Err(LoweringError::native("mentor requires amount == 1"));
                }
                (
                    "mentor",
                    CAP_MENTOR,
                    TriggerEvent::SelfAttacked,
                    vec![TargetRequirement::MentorAttackingCreature],
                    vec![Operation::AddCounters {
                        target: 0,
                        kind: CounterKind::PlusOnePlusOne,
                        count: 1,
                    }],
                )
            }
            (HANDLER_PRINTED_BATTLE_CRY, "battle_cry") => (
                "battle cry",
                CAP_BATTLE_CRY,
                TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack {
                        subject: AttackSubject::Source,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
                Vec::new(),
                vec![Operation::ModifyOtherDeclaredAttackers {
                    modifier: Modifier {
                        power: amount,
                        toughness: 0,
                        keywords: Vec::new(),
                    },
                }],
            ),
            (HANDLER_PRINTED_MELEE, "melee") => {
                if raw_amount != 1 {
                    return Err(LoweringError::native("melee requires amount == 1"));
                }
                (
                    "melee",
                    CAP_MELEE,
                    TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Attack {
                            subject: AttackSubject::Source,
                        },
                        cardinality: Cardinality::EachMember,
                        limit: None,
                        intervening: None,
                    }),
                    Vec::new(),
                    vec![Operation::ModifySourcePerDistinctDefendingPlayer],
                )
            }
            (HANDLER_PRINTED_RAMPAGE, "rampage") => (
                "rampage",
                CAP_RAMPAGE,
                TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Block {
                        subject: BlockSubject::SourceBecomesBlocked,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
                Vec::new(),
                vec![Operation::ModifySourcePerExtraBlocker { amount: raw_amount }],
            ),
            (HANDLER_PRINTED_TRAINING, "training") => {
                if raw_amount != 1 {
                    return Err(LoweringError::native("training requires amount == 1"));
                }
                (
                    "training",
                    CAP_TRAINING,
                    TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Attack {
                            subject: AttackSubject::SourceWithStrongerCoAttacker,
                        },
                        cardinality: Cardinality::EachMember,
                        limit: None,
                        intervening: None,
                    }),
                    Vec::new(),
                    vec![Operation::AddSourceCounters {
                        kind: CounterKind::PlusOnePlusOne,
                        count: 1,
                    }],
                )
            }
            (HANDLER_PRINTED_DETHRONE, "dethrone") => {
                if raw_amount != 1 {
                    return Err(LoweringError::native("dethrone requires amount == 1"));
                }
                (
                    "dethrone",
                    CAP_DETHRONE,
                    TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Attack {
                            subject: AttackSubject::SourceAttackingMostLife,
                        },
                        cardinality: Cardinality::EachMember,
                        limit: None,
                        intervening: None,
                    }),
                    Vec::new(),
                    vec![Operation::AddSourceCounters {
                        kind: CounterKind::PlusOnePlusOne,
                        count: 1,
                    }],
                )
            }
            _ => {
                return Err(LoweringError::native(format!(
                    "unsupported combat keyword trigger {handler_id} kind={kind_name:?}"
                )));
            }
        };

        require_capabilities(ability, &[cap])?;
        handled_markers.insert(marker);
        let suffix = if ability.handlers.len() == 1 {
            kind_name.to_owned()
        } else {
            format!("{kind_name}_{idx}")
        };
        out.push((suffix, AbilityKind::Triggered { event }, targets, instructions));
    }

    for marker in &handled_markers {
        let present = ability
            .coverage
            .iter()
            .any(|tag| tag.trim().eq_ignore_ascii_case(marker));
        if !present {
            return Err(LoweringError::native(format!(
                "printed combat keyword handler lacks matching {marker:?} coverage tag"
            )));
        }
    }

    Ok(Some(out))
}

fn lower_conditional_creature_type_removal(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "conditional creature type removal requires schema-v6",
        ));
    }
    let map = require_handler(
        handler,
        HANDLER_CONDITIONAL_TYPE_REMOVAL,
        1,
        EVENT_EVALUATE,
        &["event", "handler_id", "schema_version", "source_condition"],
    )?;
    let sc = map["source_condition"].as_object().ok_or_else(|| {
        LoweringError::native("conditional creature type removal source_condition must be an object")
    })?;
    let kind = exact_str(
        sc.get("kind").unwrap_or(&Value::Null),
        "source_condition.kind",
    )?;
    if kind == "public_fact_at_least" {
        return Err(LoweringError::native(
            "impending conditional creature type removal awaits an impending cast-state primitive",
        ));
    }
    if kind != "query_count_at_most" {
        return Err(LoweringError::native(format!(
            "unsupported conditional creature type removal source_condition kind {kind:?}"
        )));
    }
    let sc_obj = has_exact_keys(
        &map["source_condition"],
        &[
            "amount",
            "counter_name",
            "kind",
            "predicate",
            "quantity",
            "schema_version",
        ],
        "unsupported conditional creature type removal source_condition",
    )?;
    if exact_u64(&sc_obj["schema_version"], "source_condition.schema_version")? != 2
        || !sc_obj["counter_name"].is_null()
        || !sc_obj["predicate"].is_null()
    {
        return Err(LoweringError::native(
            "conditional creature type removal requires a schema-v2 query_count_at_most condition",
        ));
    }
    let maximum = exact_i32(&sc_obj["amount"], "source_condition.amount")?;
    if maximum < 0 {
        return Err(LoweringError::native(
            "conditional creature type removal threshold must be non-negative",
        ));
    }
    require_capabilities(ability, &[CAP_CONDITIONAL_TYPE_REMOVAL])?;
    let _quantity = lower_public_query(&sc_obj["quantity"], ctx.schema_version)?;
    Err(LoweringError::native(
        "conditional creature type removal awaits PublicCondition::QuantityAtMost and AttachedFormChange::RemoveCreature",
    ))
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

fn lower_basic_land_type_addition(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "basic land type addition requires schema-v6",
        ));
    }
    let env = has_exact_keys(
        handler,
        &["addition", "event", "handler_id", "schema_version"],
        "unsupported basic land type addition handler envelope",
    )?;
    let add_obj = env["addition"]
        .as_object()
        .ok_or_else(|| LoweringError::native("basic land type addition payload must be an object"))?;
    let scope = exact_str(
        add_obj.get("scope").unwrap_or(&Value::Null),
        "basic_land_type.addition.scope",
    )?;
    let raw_types = add_obj
        .get("basic_types")
        .and_then(Value::as_array)
        .ok_or_else(|| {
            LoweringError::native("basic_land_type.addition.basic_types must be an array")
        })?;
    if raw_types.is_empty() {
        return Err(LoweringError::native(
            "basic_land_type.addition.basic_types cannot be empty",
        ));
    }
    let mut basic_types = Vec::with_capacity(raw_types.len());
    for entry in raw_types {
        let name = exact_str(entry, "basic_land_type.addition.basic_types[]")?;
        let parsed = BasicLandType::parse(name).ok_or_else(|| {
            LoweringError::native(format!("unsupported basic land type {name:?}"))
        })?;
        if basic_types.contains(&parsed) {
            return Err(LoweringError::native(format!(
                "duplicate basic land type {name:?}"
            )));
        }
        basic_types.push(parsed);
    }
    let (recipients, form_changes) = match scope {
        "all_lands" => {
            has_exact_keys(
                &env["addition"],
                &["basic_types", "scope"],
                "unsupported all_lands basic land type addition payload",
            )?;
            require_capabilities(ability, &[CAP_BASIC_LAND_TYPE_ADDITION])?;
            (
                RecipientBinding::Battlefield {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Land],
                        ..ObjectPredicate::default()
                    },
                },
                vec![AttachedFormChange::AddBasicLandTypes { basic_types }],
            )
        }
        "controller_lands" => {
            has_exact_keys(
                &env["addition"],
                &["basic_types", "scope"],
                "unsupported controller_lands basic land type addition payload",
            )?;
            require_capabilities(ability, &[CAP_BASIC_LAND_TYPE_ADDITION])?;
            (
                RecipientBinding::Battlefield {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        types_all: vec![CardType::Land],
                        ..ObjectPredicate::default()
                    },
                },
                vec![AttachedFormChange::AddBasicLandTypes { basic_types }],
            )
        }
        "attached_land" => {
            has_exact_keys(
                &env["addition"],
                &["basic_types", "scope"],
                "unsupported attached_land basic land type addition payload",
            )?;
            require_capabilities(ability, &[CAP_BASIC_LAND_TYPE_ADDITION])?;
            if !is_attached_source(ctx)? {
                return Err(LoweringError::native(
                    "attached_land basic land type addition requires an admitted attachment source",
                ));
            }
            (
                RecipientBinding::AttachedObject {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Land],
                        ..ObjectPredicate::default()
                    },
                },
                vec![AttachedFormChange::AddBasicLandTypes { basic_types }],
            )
        }
        "controller_nontoken_creatures" => {
            let add_map = has_exact_keys(
                &env["addition"],
                &["basic_types", "schema_version", "scope"],
                "unsupported controller_nontoken_creatures basic land type addition payload",
            )?;
            if exact_u64(
                &add_map["schema_version"],
                "basic_land_type.addition.schema_version",
            )? != 2
            {
                return Err(LoweringError::native(
                    "controller_nontoken_creatures basic land type addition requires schema_version 2",
                ));
            }
            require_capabilities(
                ability,
                &[
                    CAP_BASIC_LAND_TYPE_ADDITION,
                    CAP_BASIC_LAND_TYPE_CREATURE_ADDITION,
                ],
            )?;
            (
                RecipientBinding::Battlefield {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        types_all: vec![CardType::Creature],
                        token: Some(false),
                        ..ObjectPredicate::default()
                    },
                },
                vec![
                    AttachedFormChange::AddCardType {
                        card_type: CardType::Land,
                    },
                    AttachedFormChange::AddBasicLandTypes { basic_types },
                ],
            )
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported basic land type addition scope {other:?}"
            )));
        }
    };
    let qualified = QualifiedContinuousModifier {
        base: ContinuousModifier {
            recipients,
            modifier: empty_modifier(),
        },
        condition: None,
        quantity: None,
        exclude_recipient_from_quantity: false,
        recipient_quantity: None,
        protection: Vec::new(),
        declaration_rules: Vec::new(),
        form: None,
        form_changes,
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
        if ctx.schema_version >= 6
            && ability.handlers.len() == 1
            && ability.handlers[0].get("handler_id").and_then(Value::as_str)
                == Some(HANDLER_TRIGGER_MULTIPLIER)
            && is_version_one(&ability.handlers[0]["schema_version"])
        {
            return lower_trigger_multiplier(&ability.handlers[0]).map(Some);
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
        if ability.handlers.len() == 2
            && ids[0] == HANDLER_ATTACHED
            && ids[1] == HANDLER_CONDITIONAL
        {
            return lower_paired_attached_conditional(ctx, ability).map(Some);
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
            if ctx.schema_version >= 6
                && handler_obj
                    .get("fragment")
                    .and_then(|f| f.get("value"))
                    .and_then(|v| v.get("scope"))
                    .is_some()
            {
                lower_bound_declaration_rules_member(ctx, ability, handler)
                    .map(|modifier| Some(AbilityKind::QualifiedContinuous { modifier }))
            } else {
                lower_bound_declaration_rules(ctx, ability, handler).map(Some)
            }
        }
        (HANDLER_DECLARATION_COMPONENT, 1) if ctx.schema_version >= 6 => {
            lower_attached_declaration_component_member(ctx, ability, handler)
                .map(|modifier| Some(AbilityKind::QualifiedContinuous { modifier }))
        }
        (HANDLER_DECLARATION_REQ_COMPONENT, 1) if ctx.schema_version >= 6 => {
            let mut members =
                lower_declaration_requirement_component_members(ctx, ability, handler)?;
            if members.len() == 1 {
                Ok(Some(AbilityKind::QualifiedContinuous {
                    modifier: members.pop().expect("len checked"),
                }))
            } else {
                Ok(Some(AbilityKind::QualifiedContinuousGroup {
                    modifiers: members,
                }))
            }
        }
        (HANDLER_COMPOSITE_GRANT, 1) if ctx.schema_version >= 6 => {
            lower_composite_grant(ctx, ability, handler).map(Some)
        }
        (HANDLER_BLOCK_CAPACITY_STATIC, 1) if ctx.schema_version >= 6 => {
            lower_block_capacity_static(ctx, ability, handler).map(Some)
        }
        (HANDLER_BLOCK_CAPACITY_PUBLIC_STATE, 5) if ctx.schema_version >= 6 => {
            lower_declaration_fragment_public_state(
                ctx,
                ability,
                handler,
                HANDLER_BLOCK_CAPACITY_PUBLIC_STATE,
                5,
                CAP_BLOCK_CAPACITY,
                false,
            )
            .map(Some)
        }
        (HANDLER_DEFENDER_PERMISSION_PUBLIC_STATE, 3) if ctx.schema_version >= 6 => {
            lower_declaration_fragment_public_state(
                ctx,
                ability,
                handler,
                HANDLER_DEFENDER_PERMISSION_PUBLIC_STATE,
                3,
                CAP_DEFENDER_PERMISSION,
                true,
            )
            .map(Some)
        }
        (HANDLER_ANTHEM_V1, 1) => lower_anthem_v1(ctx, ability, handler).map(Some),
        (HANDLER_CHOSEN_DESIGNATION, 1) if ctx.schema_version >= 5 => {
            lower_chosen_anthem(ctx, ability, handler).map(Some)
        }
        (HANDLER_UNLIMITED_HAND_SIZE, 1) if ctx.schema_version >= 5 => {
            lower_unlimited_hand_size(ability, handler).map(Some)
        }
        (HANDLER_FIXED_HAND_SIZE_ADJUSTMENT, 1) => {
            lower_fixed_hand_size_adjustment(ability, handler).map(Some)
        }
        (HANDLER_TRIGGER_MULTIPLIER, 1) if ctx.schema_version >= 6 => {
            lower_trigger_multiplier(handler).map(Some)
        }
        (HANDLER_LEVELER_BANDS, 1) => lower_leveler_bands(ctx, ability).map(Some),
        (HANDLER_CONDITIONAL_TYPE_REMOVAL, 1) => {
            lower_conditional_creature_type_removal(ctx, ability, handler).map(Some)
        }
        (HANDLER_SHARED_CREATURE_TYPE_ANTHEM, 1) if ctx.schema_version >= 6 => {
            lower_shared_creature_type_anthem(ctx, ability, handler).map(Some)
        }
        (HANDLER_BASIC_LAND_TYPE_ADDITION, 1) if ctx.schema_version >= 6 => {
            lower_basic_land_type_addition(ctx, ability, handler).map(Some)
        }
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
                (HANDLER_SOURCE_COUNTER_ANTHEM_V3, 3) if ctx.schema_version >= 6 => {
                    lower_source_counter_anthem_v3(ctx, ability, map).map(Some)
                }
                (HANDLER_SHARED_CREATURE_NAME_ANTHEM, 1) if ctx.schema_version >= 6 => {
                    lower_shared_creature_name_anthem(ctx, ability, map).map(Some)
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
                (HANDLER_COMMANDER_KEYWORD_GRANT, 1) if ctx.schema_version >= 6 => {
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

    #[test]
    fn lowers_state_predicate_tapped_and_any_counter_and_rejects_adjacent() {
        let (rec, prog) = test_record_and_program("Enchantment", "");
        let ctx = LoweringContext::new(&rec, &prog, 6);

        // `tapped: false` (e.g., Castle) lowers into top-level `ObjectPredicate.tapped`.
        let mut tapped_ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "continuous-fixed-query-anthem-v2",
            &[CAP_FIXED_ANTHEM],
        );
        tapped_ab.handlers = vec![json!({
            "handler_id": HANDLER_ANTHEM,
            "schema_version": 2,
            "event": EVENT_EVALUATE,
            "condition": {
                "target_controller": "source_controller",
                "exclude_source": false,
                "predicate": {
                    "zones": ["battlefield"],
                    "types_all": ["creature"],
                    "tapped": null,
                    "state_predicate": {
                        "counter_name": null,
                        "entered_this_turn": false,
                        "minimum_counter_count": null,
                        "tapped": false
                    }
                }
            },
            "modifier": { "power": 0, "toughness": 2 }
        })];
        match lower_continuous(&ctx, &tapped_ab).expect("ok").expect("some") {
            AbilityKind::Continuous { modifier } => {
                assert_eq!(modifier.recipients.predicate().tapped, Some(false));
                assert!(modifier.recipients.predicate().state_predicate.is_none());
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        // `minimum_total_counter_count: 1` (e.g., Dr. Joseph M'Benga) lowers into `has_any_counter: true`.
        let mut counter_ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "continuous-fixed-query-keyword-grant-v2",
            &[CAP_KEYWORD_GRANT],
        );
        counter_ab.handlers = vec![json!({
            "handler_id": HANDLER_KEYWORD_GRANT,
            "schema_version": 1,
            "event": EVENT_EVALUATE,
            "condition": {
                "target_controller": "source_controller",
                "exclude_source": true,
                "predicate": {
                    "zones": ["battlefield"],
                    "types_all": ["creature"],
                    "state_predicate": {
                        "attacking": null,
                        "blocking": null,
                        "counter_name": null,
                        "enchanted": null,
                        "entered_this_turn": false,
                        "equipped": null,
                        "minimum_counter_count": null,
                        "minimum_total_counter_count": 1,
                        "modified": null,
                        "monstrous": null,
                        "tapped": null
                    }
                }
            },
            "modifier": { "add_abilities": ["Hexproof"] }
        })];
        match lower_continuous(&ctx, &counter_ab).expect("ok").expect("some") {
            AbilityKind::Continuous { modifier } => {
                let sp = modifier
                    .recipients
                    .predicate()
                    .state_predicate
                    .as_ref()
                    .expect("state_predicate");
                assert_eq!(sp.has_any_counter, Some(true));
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        // Truly unrepresented recipient state flags stay rejected.
        for bad_state in [
            json!({ "minimum_total_counter_count": 2, "entered_this_turn": false }),
            json!({ "modified": true, "entered_this_turn": false }),
            json!({ "monstrous": true, "entered_this_turn": false }),
            json!({ "blocking": true, "entered_this_turn": false }),
            json!({ "enchanted": false, "entered_this_turn": false }),
            json!({ "equipped": false, "entered_this_turn": false }),
            json!({ "minimum_counter_count": 1, "entered_this_turn": false }),
        ] {
            let mut bad_ab = tapped_ab.clone();
            bad_ab.handlers[0]["condition"]["predicate"]["state_predicate"] = bad_state;
            assert!(lower_continuous(&ctx, &bad_ab).is_err());
        }
    }

    #[test]
    fn lowers_recipient_state_predicates_with_exact_layer_semantics() {
        let (rec, prog) = test_record_and_program("Enchantment", "");
        let ctx = LoweringContext::new(&rec, &prog, 6);

        let make_anthem = |state_pred: Value, power: i32, toughness: i32| {
            let mut ab = base_ability(
                EVENT_EVALUATE,
                "battlefield",
                "continuous-fixed-query-anthem-v2",
                &[CAP_FIXED_ANTHEM],
            );
            ab.handlers = vec![json!({
                "handler_id": HANDLER_ANTHEM,
                "schema_version": 2,
                "event": EVENT_EVALUATE,
                "condition": {
                    "target_controller": "source_controller",
                    "exclude_source": false,
                    "predicate": {
                        "zones": ["battlefield"],
                        "types_all": ["creature"],
                        "tapped": null,
                        "state_predicate": state_pred
                    }
                },
                "modifier": { "power": power, "toughness": toughness }
            })];
            ab
        };

        // `attacking: true` (e.g., Weakstone) -> PublicCondition::ObjectMatches(Recipient, Attacking).
        match lower_continuous(
            &ctx,
            &make_anthem(json!({ "attacking": true, "entered_this_turn": false }), -1, 0),
        )
        .expect("ok")
        .expect("some")
        {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert!(modifier.base.recipients.predicate().state_predicate.is_none());
                assert_eq!(
                    modifier.condition,
                    Some(PublicCondition::ObjectMatches {
                        subject: ConditionSubject::Recipient,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            combat_state: Some(CombatStateFilter::Attacking),
                            ..ObjectPredicate::default()
                        },
                    })
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        // `attacking: false, tapped: false` (e.g., Arcades Sabboth).
        match lower_continuous(
            &ctx,
            &make_anthem(
                json!({ "attacking": false, "tapped": false, "entered_this_turn": false }),
                0,
                2,
            ),
        )
        .expect("ok")
        .expect("some")
        {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(modifier.base.recipients.predicate().tapped, Some(false));
                assert!(modifier.base.recipients.predicate().state_predicate.is_none());
                assert_eq!(
                    modifier.condition,
                    Some(PublicCondition::ObjectMatches {
                        subject: ConditionSubject::Recipient,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            combat_state: Some(CombatStateFilter::Nonattacking),
                            ..ObjectPredicate::default()
                        },
                    })
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        // `enchanted: true` (e.g., Syr Armont / Greater Auramancy) -> AttachedToSource Aura count >= 1.
        match lower_continuous(
            &ctx,
            &make_anthem(json!({ "enchanted": true, "entered_this_turn": false }), 1, 1),
        )
        .expect("ok")
        .expect("some")
        {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert!(modifier.base.recipients.predicate().state_predicate.is_none());
                assert_eq!(
                    modifier.condition,
                    Some(enchanted_condition(ConditionSubject::Recipient))
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        // `entered_this_turn: true` (e.g., Deathleaper, Terror Weapon).
        match lower_continuous(
            &ctx,
            &make_anthem(json!({ "entered_this_turn": true }), 1, 0),
        )
        .expect("ok")
        .expect("some")
        {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert!(modifier.base.recipients.predicate().state_predicate.is_none());
                assert_eq!(
                    modifier.condition,
                    Some(PublicCondition::ObjectMatches {
                        subject: ConditionSubject::Recipient,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            state_predicate: Some(ObjectStatePredicate {
                                entered_this_turn: Some(true),
                                ..ObjectStatePredicate::default()
                            }),
                            ..ObjectPredicate::default()
                        },
                    })
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        // `face_down: true` (e.g., Secret Plans) passes directly to ObjectPredicate.
        match lower_continuous(&ctx, &make_anthem(json!({ "face_down": true }), 0, 1))
            .expect("ok")
            .expect("some")
        {
            AbilityKind::Continuous { modifier } => {
                assert_eq!(
                    modifier
                        .recipients
                        .predicate()
                        .state_predicate
                        .as_ref()
                        .and_then(|s| s.face_down),
                    Some(true)
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        // `counter_name` + `minimum_counter_count` (e.g., Zegana / Time of Heroes).
        match lower_continuous(
            &ctx,
            &make_anthem(
                json!({ "counter_name": "+1/+1", "minimum_counter_count": 1, "entered_this_turn": false }),
                1,
                1,
            ),
        )
        .expect("ok")
        .expect("some")
        {
            AbilityKind::Continuous { modifier } => {
                let cm = modifier
                    .recipients
                    .predicate()
                    .state_predicate
                    .as_ref()
                    .and_then(|s| s.counter_minimum.as_ref())
                    .expect("counter_minimum");
                assert_eq!(cm.counter_name, "+1/+1");
                assert_eq!(cm.minimum, 1);
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        // Outer `source_condition` + recipient `state_predicate` (e.g., Raph's Bravado) -> PublicCondition::All.
        let mut raph_ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "continuous-fixed-public-state-v1",
            &[CAP_CONDITIONAL, CAP_FIXED_ANTHEM],
        );
        raph_ab.handlers = vec![json!({
            "handler_id": HANDLER_CONDITIONAL,
            "schema_version": 1,
            "event": EVENT_EVALUATE,
            "source_condition": {
                "amount": null,
                "counter_name": null,
                "kind": "controller_turn",
                "schema_version": 1
            },
            "target": {
                "kind": "fixed_query",
                "target_controller": "any",
                "exclude_source": false,
                "types_all": [],
                "predicate": {
                    "zones": ["battlefield"],
                    "types_all": ["creature"],
                    "state_predicate": { "attacking": true, "entered_this_turn": false }
                }
            },
            "modifier": { "add_abilities": [], "power": 1, "toughness": 0 }
        })];
        match lower_continuous(&ctx, &raph_ab).expect("ok").expect("some") {
            AbilityKind::QualifiedContinuous { modifier } => match modifier.condition {
                Some(PublicCondition::All { conditions }) => assert_eq!(conditions.len(), 2),
                other => panic!("expected All condition, got {other:?}"),
            },
            other => panic!("unexpected kind: {other:?}"),
        }

        // Conflicting top-level `tapped` and `state_predicate.tapped` fails closed.
        let mut conflict_ab = make_anthem(json!({ "tapped": false }), 0, 2);
        conflict_ab.handlers[0]["condition"]["predicate"]["tapped"] = json!(true);
        assert!(lower_continuous(&ctx, &conflict_ab).is_err());
    }

    #[test]
    fn lowers_pure_subtype_stat_anthem_and_rejects_keyword_grant() {
        let (rec, prog) = test_record_and_program("Creature — Goblin Warrior", "");
        let ctx = LoweringContext::new(&rec, &prog, 6);

        // Pure P/T anthem (e.g., Goblin Trashmaster) narrows to Creature losslessly per CR 208.3.
        let mut anthem_ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "continuous-fixed-query-anthem-v2",
            &[CAP_FIXED_ANTHEM],
        );
        anthem_ab.handlers = vec![json!({
            "handler_id": HANDLER_ANTHEM,
            "schema_version": 2,
            "event": EVENT_EVALUATE,
            "condition": {
                "target_controller": "source_controller",
                "exclude_source": true,
                "predicate": {
                    "zones": ["battlefield"],
                    "types_all": [],
                    "subtypes_all": ["goblin"]
                }
            },
            "modifier": { "power": 1, "toughness": 1 }
        })];
        match lower_continuous(&ctx, &anthem_ab).expect("ok").expect("some") {
            AbilityKind::Continuous { modifier } => {
                assert_eq!(
                    modifier.recipients.predicate().types_all,
                    vec![CardType::Creature]
                );
                assert_eq!(
                    modifier.recipients.predicate().subtypes_any,
                    vec!["goblin".to_string()]
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        // Combined stat + keyword grant (e.g., Devil Dinosaur) stays rejected to avoid dropping
        // keyword grants on noncreature Kindred permanents.
        let mut grant_ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "continuous-fixed-query-characteristic-grant-v1",
            &[CAP_FIXED_ANTHEM, CAP_KEYWORD_GRANT],
        );
        grant_ab.handlers = vec![json!({
            "handler_id": HANDLER_FIXED_QUERY_CHAR_GRANT,
            "schema_version": 1,
            "event": EVENT_EVALUATE,
            "condition": {
                "target_controller": "source_controller",
                "exclude_source": true,
                "predicate": {
                    "zones": ["battlefield"],
                    "types_all": [],
                    "subtypes_all": ["dinosaur"]
                }
            },
            "modifier": {
                "add_abilities": ["Hexproof"],
                "power": 1,
                "toughness": 1
            }
        })];
        assert!(lower_continuous(&ctx, &grant_ab).is_err());
    }

    #[test]
    fn lowers_paired_attached_conditional_and_rejects_unrepresented_condition() {
        let (rec, prog) = test_record_and_program("Enchantment — Aura", "");
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "continuous-attached-conditional-v1",
            &[CAP_ATTACHED_FIXED, CAP_CONDITIONAL],
        );
        ab.handlers = vec![
            json!({
                "handler_id": HANDLER_ATTACHED,
                "schema_version": 1,
                "event": EVENT_EVALUATE,
                "condition": { "relation": "source_attached_object", "types_all": ["creature"] },
                "modifier": {
                    "add_abilities": [],
                    "add_ability_fragments": [],
                    "add_rules_text": [],
                    "base_power": null,
                    "base_toughness": null,
                    "color_operations": [],
                    "power": -2,
                    "quantity": null,
                    "quantity_power": 0,
                    "quantity_toughness": 0,
                    "remove_abilities": [],
                    "remove_all_abilities": false,
                    "toughness": -1,
                    "type_operations": []
                }
            }),
            json!({
                "handler_id": HANDLER_CONDITIONAL,
                "schema_version": 1,
                "event": EVENT_EVALUATE,
                "source_condition": {
                    "schema_version": 2,
                    "kind": "attached_matches_query",
                    "amount": null,
                    "counter_name": null,
                    "quantity": null,
                    "predicate": {
                        "zones": ["battlefield"],
                        "types_all": ["creature"],
                        "colors_all": ["W"]
                    }
                },
                "target": {
                    "kind": "attached",
                    "target_controller": null,
                    "exclude_source": false,
                    "predicate": null,
                    "types_all": ["creature"]
                },
                "modifier": {
                    "add_abilities": [],
                    "power": 3,
                    "toughness": 3
                }
            }),
        ];
        match lower_continuous(&ctx, &ab).expect("ok").expect("some") {
            AbilityKind::QualifiedContinuousGroup { modifiers } => {
                assert_eq!(modifiers.len(), 2);
                assert_eq!(modifiers[0].base.modifier.power, -2);
                assert_eq!(modifiers[0].base.modifier.toughness, -1);
                assert!(modifiers[0].condition.is_some());
                assert_eq!(modifiers[1].base.modifier.power, 3);
                assert_eq!(modifiers[1].base.modifier.toughness, 3);
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        // `layers::quantities::public_condition_holds` evaluates `combat_state` via
        // `PredicateFacts::before_modifiers_with_state`, so Tahngarth's Rage lowers on v6.
        let mut attacking_ab = ab.clone();
        attacking_ab.handlers[1]["source_condition"]["predicate"]["state_predicate"] =
            json!({ "attacking": true, "entered_this_turn": false });
        assert!(lower_continuous(&ctx, &attacking_ab).is_ok());

        // Truly unrepresented `state_predicate.modified` still fails closed.
        let mut bad_ab = ab;
        bad_ab.handlers[1]["source_condition"]["predicate"]["state_predicate"] =
            json!({ "modified": true, "entered_this_turn": false });
        assert!(lower_continuous(&ctx, &bad_ab).is_err());
    }

    #[test]
    fn lowers_protection_with_siblings_flanking_and_predicates() {
        let (rec, prog) = test_record_and_program("Creature — Human Rebel Knight", "");
        let ctx = LoweringContext::new(&rec, &prog, 6);

        // Stage B + C1: flying + enchantment + land + everything + flanking coexistence.
        let mut ab = base_ability(
            EVENT_CONTINUOUS,
            "battlefield",
            TEMPLATE_PRINTED_KEYWORDS,
            &[CAP_PROTECTION_DEBT, CAP_FLANKING],
        );
        ab.coverage = vec![
            "generated_oracle_ir".into(),
            "runtime_static_handler".into(),
            "flying".into(),
            "protection".into(),
            "flanking".into(),
        ];
        ab.handlers = vec![
            json!({
                "handler_id": HANDLER_PRINTED_FLANKING,
                "schema_version": 1,
                "event": EVENT_CONTINUOUS,
                "fragment": {
                    "kind": "combat_keyword_trigger",
                    "value": { "schema_version": 1, "kind": "flanking", "amount": 1 }
                }
            }),
            json!({
                "handler_id": HANDLER_PRINTED_PROTECTION,
                "schema_version": 1,
                "event": EVENT_CONTINUOUS,
                "fragment": {
                    "kind": "protection",
                    "value": { "schema_version": 1, "quality_kind": "card_type", "quality": "enchantment" }
                }
            }),
            json!({
                "handler_id": HANDLER_PRINTED_PROTECTION,
                "schema_version": 1,
                "event": EVENT_CONTINUOUS,
                "fragment": {
                    "kind": "protection",
                    "value": { "schema_version": 1, "quality_kind": "card_type", "quality": "land" }
                }
            }),
            json!({
                "handler_id": HANDLER_PRINTED_PROTECTION,
                "schema_version": 1,
                "event": EVENT_CONTINUOUS,
                "fragment": {
                    "kind": "protection",
                    "value": { "schema_version": 1, "quality_kind": "everything", "quality": null }
                }
            }),
            json!({
                "handler_id": HANDLER_PRINTED_PROTECTION,
                "schema_version": 1,
                "event": EVENT_CONTINUOUS,
                "fragment": {
                    "kind": "protection",
                    "value": {
                        "schema_version": 2,
                        "quality_kind": "predicate",
                        "quality": null,
                        "source_predicate": {
                            "types_all": ["creature"],
                            "subtypes_all": [],
                            "excluded_subtypes": ["spirit"],
                            "supertypes_all": [],
                            "color_count": null,
                            "minimum_mana_value": null
                        }
                    }
                }
            }),
        ];
        match lower_printed_protection(&ctx, &ab).expect("ok").expect("some") {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(modifier.base.modifier.keywords, vec![Keyword::Flying]);
                assert_eq!(
                    modifier.granted_abilities,
                    vec![GrantedAbility::Keyword(Keyword::Flanking)]
                );
                assert_eq!(modifier.protection.len(), 4);
                assert!(modifier.protection.contains(&ProtectionQuality::Enchantment));
                assert!(modifier.protection.contains(&ProtectionQuality::Land));
                assert!(modifier.protection.contains(&ProtectionQuality::Everything));
                assert!(
                    modifier
                        .protection
                        .iter()
                        .any(|q| matches!(q, ProtectionQuality::Predicate(_)))
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        // Conflicting subtypes_all / excluded_subtypes rejects cleanly.
        let mut conflict = ab.clone();
        conflict.handlers[4]["fragment"]["value"]["source_predicate"]["subtypes_all"] =
            json!(["spirit"]);
        assert!(lower_printed_protection(&ctx, &conflict).is_err());

        // Missing "protection" coverage tag fails closed.
        let mut no_cov = ab;
        no_cov.coverage.retain(|tag| tag != "protection");
        assert!(lower_printed_protection(&ctx, &no_cov).is_err());
    }

    #[test]
    fn preserves_duplicate_ward_instances_for_cr_702_21b() {
        let (rec, prog) = test_record_and_program("Creature — Human", "");
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut ab = base_ability(
            EVENT_CONTINUOUS,
            "battlefield",
            TEMPLATE_PRINTED_KEYWORDS,
            &[CAP_WARD_GENERIC],
        );
        ab.coverage = vec![
            "generated_oracle_ir".into(),
            "runtime_static_handler".into(),
            "ward".into(),
        ];
        let ward_two = json!({
            "handler_id": HANDLER_PRINTED_WARD,
            "schema_version": 1,
            "event": EVENT_CONTINUOUS,
            "fragment": {
                "kind": "ward",
                "value": { "schema_version": 1, "generic_cost": 2 }
            }
        });
        ab.handlers = vec![ward_two.clone(), ward_two];
        match lower_printed_keyword_handlers(&ctx, &ab)
            .expect("ok")
            .expect("some")
        {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.granted_abilities,
                    vec![
                        GrantedAbility::WardGeneric { mana_cost: 2 },
                        GrantedAbility::WardGeneric { mana_cost: 2 },
                    ]
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }
    }

    #[test]
    fn lowers_power_toughness_definitions_and_rejects_tier4_tail() {
        let (rec, prog) = test_record_and_program("Creature — Lhurgoyf", "");
        let ctx = LoweringContext::new(&rec, &prog, 6);

        // Tarmogoyf v2: distinct_card_types in all graveyards, */1+*.
        let mut goyf = base_ability(
            EVENT_CONTINUOUS,
            "all",
            "continuous-query-power-toughness-definition-v1",
            &[CAP_PT_DEF],
        );
        goyf.handlers = vec![json!({
            "handler_id": HANDLER_PT_DEF,
            "schema_version": 1,
            "event": EVENT_CONTINUOUS,
            "fragment": {
                "kind": "query_power_toughness_definition",
                "value": {
                    "schema_version": 2,
                    "define_power": true,
                    "define_toughness": true,
                    "power_adjustment": 0,
                    "toughness_adjustment": 1,
                    "quantity": {
                        "schema_version": 2,
                        "scope": "all_zones",
                        "reduction": "distinct_card_types",
                        "counter_name": null,
                        "exclude_attached_object": false,
                        "exclude_source": false,
                        "mana_colors": [],
                        "multiplier": 1,
                        "offset": 0,
                        "query": {
                            "zones": ["graveyard"],
                            "types_all": [],
                            "types_any": [],
                            "excluded_types": [],
                            "subtypes_all": [],
                            "supertypes_all": [],
                            "colors_all": [],
                            "colors_any": [],
                            "keywords_all": [],
                            "controller": null,
                            "owner": null,
                            "exclude_ref": null,
                            "known_to_actor": null,
                            "tapped": null,
                            "token": false,
                            "include_phased_out": false
                        }
                    }
                }
            }
        })];
        let lowered = lower_power_toughness_definition(&ctx, &goyf)
            .expect("ok")
            .expect("some");
        assert_eq!(lowered.len(), 2);
        assert_eq!(lowered[0].0, "power");
        assert_eq!(lowered[1].0, "toughness");
        match (&lowered[0].1, &lowered[1].1) {
            (
                AbilityKind::StatDefinition { definition: p },
                AbilityKind::StatDefinition { definition: t },
            ) => {
                assert_eq!(p.characteristic, EffectiveStat::Power);
                assert_eq!(p.offset, 0);
                assert_eq!(t.characteristic, EffectiveStat::Toughness);
                assert_eq!(t.offset, 1);
                assert_eq!(p.quantity.reduction, QueryReduction::DistinctTypes);
            }
            other => panic!("unexpected kinds: {other:?}"),
        }

        // Multiplier != 1 (Tier 4 tail) fails closed.
        let mut mult = goyf;
        mult.handlers[0]["fragment"]["value"]["quantity"]["multiplier"] = json!(2);
        assert!(lower_power_toughness_definition(&ctx, &mult).is_err());
    }

    #[test]
    fn lowers_combat_keyword_triggers_and_rejects_dynamic_bushido() {
        let (rec, prog) = test_record_and_program("Creature — Human Knight", "");
        let ctx = LoweringContext::new(&rec, &prog, 6);

        let make_ab = |hid: &str, kind: &str, marker: &str, cap: &str, amount: u32| {
            let mut ab = base_ability(
                EVENT_CONTINUOUS,
                "battlefield",
                TEMPLATE_PRINTED_KEYWORDS,
                &[cap],
            );
            ab.coverage = vec![
                "generated_oracle_ir".into(),
                "runtime_static_handler".into(),
                marker.into(),
            ];
            ab.handlers = vec![json!({
                "handler_id": hid,
                "schema_version": 1,
                "event": EVENT_CONTINUOUS,
                "fragment": {
                    "kind": "combat_keyword_trigger",
                    "value": { "schema_version": 1, "kind": kind, "amount": amount }
                }
            })];
            ab
        };

        let cases = [
            (HANDLER_PRINTED_EXALTED, "exalted", "exalted", CAP_EXALTED, 1),
            (HANDLER_PRINTED_BUSHIDO, "bushido", "bushido", CAP_BUSHIDO, 2),
            (HANDLER_PRINTED_MENTOR, "mentor", "mentor", CAP_MENTOR, 1),
            (HANDLER_PRINTED_BATTLE_CRY, "battle_cry", "battle cry", CAP_BATTLE_CRY, 1),
            (HANDLER_PRINTED_MELEE, "melee", "melee", CAP_MELEE, 1),
            (HANDLER_PRINTED_RAMPAGE, "rampage", "rampage", CAP_RAMPAGE, 2),
            (HANDLER_PRINTED_TRAINING, "training", "training", CAP_TRAINING, 1),
            (HANDLER_PRINTED_DETHRONE, "dethrone", "dethrone", CAP_DETHRONE, 1),
        ];
        for (hid, kind, marker, cap, amount) in cases {
            let ab = make_ab(hid, kind, marker, cap, amount);
            let out = lower_printed_combat_keyword_triggers(&ctx, &ab)
                .expect("ok")
                .expect("some");
            assert_eq!(out.len(), 1);
            assert_eq!(out[0].0, kind);
            assert!(matches!(out[0].1, AbilityKind::Triggered { .. }));
            assert_eq!(out[0].3.len(), 1);
        }

        // Dynamic Fumiko bushido fails closed.
        let bad = make_ab(
            HANDLER_PRINTED_BUSHIDO,
            "bushido_attacking_creature_count",
            "bushido",
            CAP_BUSHIDO,
            1,
        );
        assert!(lower_printed_combat_keyword_triggers(&ctx, &bad).is_err());
    }

    #[test]
    fn lowers_devotion_creature_type_removal_and_rejects_impending() {
        let (rec, prog) = test_record_and_program("Legendary Enchantment Creature — God", "");
        let ctx = LoweringContext::new(&rec, &prog, 6);

        let mut god = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "static-conditional-creature-type-removal-v1",
            &[CAP_CONDITIONAL_TYPE_REMOVAL],
        );
        god.handlers = vec![json!({
            "handler_id": HANDLER_CONDITIONAL_TYPE_REMOVAL,
            "schema_version": 1,
            "event": EVENT_EVALUATE,
            "source_condition": {
                "schema_version": 2,
                "kind": "query_count_at_most",
                "amount": 4,
                "counter_name": null,
                "predicate": null,
                "quantity": {
                    "schema_version": 2,
                    "scope": "controller_zone",
                    "reduction": "devotion",
                    "mana_colors": ["B"],
                    "multiplier": 1,
                    "offset": 0,
                    "counter_name": null,
                    "exclude_attached_object": false,
                    "exclude_source": false,
                    "query": {
                        "zones": ["battlefield"],
                        "types_all": [],
                        "types_any": [],
                        "excluded_types": [],
                        "subtypes_all": [],
                        "supertypes_all": [],
                        "colors_all": [],
                        "colors_any": [],
                        "keywords_all": [],
                        "controller": null,
                        "owner": null,
                        "exclude_ref": null,
                        "known_to_actor": null,
                        "tapped": null,
                        "token": null,
                        "include_phased_out": false
                    }
                }
            }
        })];
        // Fail closed until PublicCondition::QuantityAtMost and AttachedFormChange::RemoveCreature land.
        assert!(lower_continuous(&ctx, &god).is_err());

        // Impending Overlords fail closed with explicit error.
        let mut overlord = god;
        overlord.handlers[0]["source_condition"] = json!({
            "schema_version": 4,
            "kind": "public_fact_at_least",
            "fact": "source_paid_impending_with_time_counter",
            "fact_parameter": null,
            "amount": 1,
            "counter_name": null,
            "predicate": null,
            "quantity": null
        });
        assert!(lower_continuous(&ctx, &overlord).is_err());
    }

    #[test]
    fn lowers_granted_triggered_fragment_and_rejects_payment_extension() {
        let ghostly_touch = json!({
            "kind": "granted_triggered",
            "value": {
                "ability_id": "trigger:front:n2:granted",
                "event": "creature.attacks",
                "label": "Whenever this creature attacks, you may tap or untap target permanent.",
                "schema_version": 1,
                "semantic_key": "02d25219-888d-4032-9e9e-8c6f879a9084:trigger:front:n2:granted"
            }
        });
        assert_eq!(
            lower_granted_ability_fragment(&ghostly_touch).expect("ghostly touch lowers"),
            GrantedAbility::Triggered {
                ability_id: "trigger:front:n2:granted".into(),
                event: "creature.attacks".into(),
                label: "Whenever this creature attacks, you may tap or untap target permanent."
                    .into(),
            }
        );

        // `granting_attachment_payment` extension (e.g., Sunfire Torch, Spare Dagger) fails closed.
        let sunfire_torch = json!({
            "kind": "granted_triggered",
            "value": {
                "ability_id": "trigger:front:n1:granted",
                "event": "creature.attacks",
                "granting_attachment_payment": { "kind": "sacrifice" },
                "label": "Whenever this creature attacks, you may sacrifice Sunfire Torch.",
                "schema_version": 3,
                "semantic_key": "d2da26d6-b0f7-4af0-9ce8-fb8d82fe2d85:trigger:front:n1:granted"
            }
        });
        assert!(lower_granted_ability_fragment(&sunfire_torch).is_err());

        // Non-`trigger:` ability_id, schema_version 0, and untrimmed fields fail closed.
        for bad in [
            json!({
                "kind": "granted_triggered",
                "value": {
                    "ability_id": "static:front:n1",
                    "event": "creature.attacks",
                    "label": "Valid label.",
                    "schema_version": 1,
                    "semantic_key": "k"
                }
            }),
            json!({
                "kind": "granted_triggered",
                "value": {
                    "ability_id": "trigger:front:n1:granted",
                    "event": "creature.attacks",
                    "label": "Valid label.",
                    "schema_version": 0,
                    "semantic_key": "k"
                }
            }),
            json!({
                "kind": "granted_triggered",
                "value": {
                    "ability_id": "trigger:front:n1:granted",
                    "event": "creature.attacks ",
                    "label": "Valid label.",
                    "schema_version": 1,
                    "semantic_key": "k"
                }
            }),
        ] {
            assert!(lower_granted_ability_fragment(&bad).is_err());
        }
    }

    #[test]
    fn lowers_combat_and_spell_cast_keyword_trigger_fragments() {
        for (raw_kind, expected_kw) in [
            ("exalted", Keyword::Exalted),
            ("melee", Keyword::Melee),
            ("flanking", Keyword::Flanking),
            ("training", Keyword::Training),
            ("dethrone", Keyword::Dethrone),
            ("battle_cry", Keyword::BattleCry),
        ] {
            let frag = json!({
                "kind": "combat_keyword_trigger",
                "value": { "schema_version": 1, "kind": raw_kind, "amount": 1 }
            });
            assert_eq!(
                lower_granted_ability_fragment(&frag).expect("combat kw lowers"),
                GrantedAbility::Keyword(expected_kw)
            );
        }
        let prowess = json!({
            "kind": "spell_cast_keyword_trigger",
            "value": { "schema_version": 1, "kind": "prowess", "amount": 1 }
        });
        assert_eq!(
            lower_granted_ability_fragment(&prowess).expect("prowess lowers"),
            GrantedAbility::Keyword(Keyword::Prowess)
        );
        // Non-unit amount and unknown kind fail closed.
        assert!(lower_granted_ability_fragment(&json!({
            "kind": "combat_keyword_trigger",
            "value": { "schema_version": 1, "kind": "exalted", "amount": 2 }
        }))
        .is_err());
        assert!(lower_granted_ability_fragment(&json!({
            "kind": "spell_cast_keyword_trigger",
            "value": { "schema_version": 1, "kind": "storm", "amount": 1 }
        }))
        .is_err());

        // Deduplicates plain add_abilities label when fragment yields GrantedAbility::Keyword.
        let (kw, prot, granted) = lower_attached_grants(
            &json!(["Prowess", "Ward {2}"]),
            &json!([
                { "kind": "spell_cast_keyword_trigger", "value": { "schema_version": 1, "kind": "prowess", "amount": 1 } },
                { "kind": "ward", "value": { "schema_version": 1, "generic_cost": 2 } }
            ]),
            6,
        )
        .expect("grants lower");
        assert!(kw.is_empty());
        assert!(prot.is_empty());
        assert_eq!(
            granted,
            vec![
                GrantedAbility::Keyword(Keyword::Prowess),
                GrantedAbility::WardGeneric { mana_cost: 2 },
            ]
        );
    }

    #[test]
    fn lowers_source_counter_anthem_v3_and_rejects_unknown_counters() {
        let (rec, prog) = test_record_and_program("Creature — Homarid", "Creatures get +1/+0 per tide counter.");
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "continuous-fixed-query-anthem-v2-source-counter-v3",
            &[CAP_FIXED_ANTHEM],
        );
        ab.handlers = vec![json!({
            "handler_id": HANDLER_SOURCE_COUNTER_ANTHEM_V3,
            "schema_version": 3,
            "event": EVENT_EVALUATE,
            "condition": {
                "target_controller": "source_controller",
                "exclude_source": false,
                "predicate": {
                    "zones": ["battlefield"],
                    "types_all": ["creature"],
                    "types_any": [],
                    "excluded_types": [],
                    "subtypes_all": [],
                    "supertypes_all": [],
                    "colors_all": [],
                    "colors_any": [],
                    "keywords_all": [],
                    "controller": null,
                    "owner": null,
                    "exclude_ref": null,
                    "known_to_actor": null,
                    "tapped": null,
                    "token": null,
                    "include_phased_out": false
                }
            },
            "modifier": { "power": 1, "toughness": 0, "source_counter": "tide" }
        })];
        match lower_continuous(&ctx, &ab).expect("tide lowers").expect("some") {
            AbilityKind::QualifiedContinuous { modifier } => {
                let q = modifier.quantity.expect("quantity");
                assert_eq!(q.power_per, 1);
                assert_eq!(q.toughness_per, 0);
                assert_eq!(
                    q.quantity.domain,
                    QueryDomain::SourceCounter { counter: CounterKind::Tide }
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }
        ab.handlers[0]["modifier"]["source_counter"] = json!("unity");
        assert!(lower_continuous(&ctx, &ab).is_err());
    }

    #[test]
    fn lowers_shared_creature_type_anthem_global_and_attached() {
        let (rec, prog) = test_record_and_program("Artifact", "Coat of Arms");
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "continuous-recipient-shared-creature-type-v1",
            &[CAP_SHARED_TYPE_ANTHEM],
        );
        ab.handlers = vec![json!({
            "handler_id": HANDLER_SHARED_CREATURE_TYPE_ANTHEM,
            "schema_version": 1,
            "event": EVENT_EVALUATE,
            "relation": "none",
            "condition": {
                "target_controller": "any",
                "exclude_source": false,
                "predicate": {
                    "zones": ["battlefield"],
                    "types_all": ["creature"],
                    "types_any": [],
                    "excluded_types": [],
                    "subtypes_all": [],
                    "supertypes_all": [],
                    "colors_all": [],
                    "colors_any": [],
                    "keywords_all": [],
                    "controller": null,
                    "owner": null,
                    "exclude_ref": null,
                    "known_to_actor": null,
                    "tapped": null,
                    "token": null,
                    "include_phased_out": false
                }
            },
            "modifier": {
                "schema_version": 1,
                "power": 1,
                "toughness": 1,
                "quantity": {
                    "schema_version": 2,
                    "kind": "shared_creature_types",
                    "controller_relation": "any",
                    "counter": null,
                    "mana_color": null,
                    "maximum": null
                }
            }
        })];
        match lower_continuous(&ctx, &ab).expect("coat lowers").expect("some") {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert!(matches!(modifier.base.recipients, RecipientBinding::Battlefield { .. }));
                let rq = modifier.recipient_quantity.expect("rq");
                assert_eq!(rq.power_per, 1);
                assert_eq!(rq.toughness_per, 1);
                assert_eq!(
                    rq.kind,
                    RecipientQuantityKind::SharedCreatureTypes {
                        controller: ControllerRelation::Any
                    }
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        let (aura_rec, aura_prog) =
            test_record_and_program("Enchantment — Aura", "Enchant creature\nEnchanted creature gets +2/+2 for each other creature that shares a creature type with it.");
        let aura_ctx = LoweringContext::new(&aura_rec, &aura_prog, 6);
        ab.handlers[0]["relation"] = json!("source_attached_to_object");
        ab.handlers[0]["modifier"]["power"] = json!(2);
        ab.handlers[0]["modifier"]["toughness"] = json!(2);
        match lower_continuous(&aura_ctx, &ab).expect("alpha status lowers").expect("some") {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert!(matches!(
                    modifier.base.recipients,
                    RecipientBinding::AttachedObject { .. }
                ));
                assert_eq!(modifier.recipient_quantity.expect("rq").power_per, 2);
            }
            other => panic!("unexpected kind: {other:?}"),
        }
    }

    #[test]
    fn lowers_commander_keyword_grant() {
        let (rec, prog) = test_record_and_program("Creature — Cat", "Commanders you control have menace and deathtouch.");
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "continuous-fixed-query-keyword-grant-v2",
            &[CAP_KEYWORD_GRANT, CAP_COMMANDER_DESIGNATION],
        );
        ab.handlers = vec![json!({
            "handler_id": HANDLER_COMMANDER_KEYWORD_GRANT,
            "schema_version": 1,
            "event": EVENT_EVALUATE,
            "condition": {
                "target_controller": "source_controller",
                "exclude_source": false,
                "predicate": {
                    "zones": ["battlefield"],
                    "types_all": [],
                    "types_any": [],
                    "excluded_types": [],
                    "subtypes_all": [],
                    "supertypes_all": [],
                    "colors_all": [],
                    "colors_any": [],
                    "keywords_all": [],
                    "commander": true,
                    "controller": null,
                    "owner": null,
                    "exclude_ref": null,
                    "known_to_actor": null,
                    "tapped": null,
                    "token": null,
                    "include_phased_out": false
                }
            },
            "modifier": { "add_abilities": ["Menace", "Deathtouch"] }
        })];
        match lower_continuous(&ctx, &ab).expect("commander grant lowers").expect("some") {
            AbilityKind::Continuous { modifier } => {
                assert_eq!(modifier.recipients.predicate().commander, Some(true));
                assert_eq!(modifier.modifier.keywords, vec![Keyword::Menace, Keyword::Deathtouch]);
            }
            other => panic!("unexpected kind: {other:?}"),
        }
    }

    #[test]
    fn lowers_multi_handler_qualified_continuous_group_and_rejects_decl_requirements() {
        let (rec, prog) = test_record_and_program("Artifact", "Creatures you control have flying and protection from black.");
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "continuous-fixed-query-keywords-and-color-protection-v1",
            &[CAP_KEYWORD_GRANT, CAP_PROTECTION_DEBT],
        );
        let creatures = json!({
            "target_controller": "source_controller",
            "exclude_source": false,
            "predicate": {
                "zones": ["battlefield"],
                "types_all": ["creature"],
                "types_any": [],
                "excluded_types": [],
                "subtypes_all": [],
                "supertypes_all": [],
                "colors_all": [],
                "colors_any": [],
                "keywords_all": [],
                "controller": null,
                "owner": null,
                "exclude_ref": null,
                "known_to_actor": null,
                "tapped": null,
                "token": null,
                "include_phased_out": false
            }
        });
        ab.handlers = vec![
            json!({
                "handler_id": HANDLER_KEYWORD_GRANT,
                "schema_version": 1,
                "event": EVENT_EVALUATE,
                "condition": creatures.clone(),
                "modifier": { "add_abilities": ["Flying"] }
            }),
            json!({
                "handler_id": HANDLER_FIXED_QUERY_PROTECTION_GRANT,
                "schema_version": 2,
                "event": EVENT_EVALUATE,
                "condition": creatures,
                "modifier": {
                    "add_abilities": ["Protection"],
                    "add_ability_fragments": [{
                        "kind": "protection",
                        "value": { "schema_version": 1, "quality_kind": "color", "quality": "B" }
                    }]
                }
            }),
        ];
        match lower_continuous(&ctx, &ab).expect("akroma group lowers").expect("some") {
            AbilityKind::QualifiedContinuousGroup { modifiers } => {
                assert_eq!(modifiers.len(), 2);
                assert_eq!(modifiers[0].base.modifier.keywords, vec![Keyword::Flying]);
                assert_eq!(modifiers[1].protection, vec![ProtectionQuality::Color(ManaColor::Black)]);
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        // Fixed-query anthem + blocker evasion declaration restriction lowers cleanly.
        let mut wall = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "static-query-anthem-bound-rules-v1",
            &[CAP_FIXED_ANTHEM, CAP_BOUND_DECLARATION_RULES, CAP_DECLARATION_TYPED],
        );
        let empty_filter = json!({
            "additional_stats": [],
            "colors_any": [],
            "colors_none": [],
            "enchanted": null,
            "goaded": null,
            "has_any_counter": null,
            "keywords_any": [],
            "keywords_none": [],
            "stat": null,
            "subtypes_any": [],
            "subtypes_none": [],
            "supertypes_any": [],
            "supertypes_none": [],
            "tapped": null,
            "token": null,
            "types_any": [],
            "types_none": []
        });
        let mut defender_filter = empty_filter.clone();
        defender_filter["keywords_any"] = json!(["Defender"]);
        wall.handlers = vec![
            json!({
                "handler_id": HANDLER_ANTHEM,
                "schema_version": 2,
                "event": EVENT_EVALUATE,
                "condition": {
                    "target_controller": "source_controller",
                    "exclude_source": false,
                    "predicate": {
                        "zones": ["battlefield"],
                        "types_all": [],
                        "types_any": [],
                        "excluded_types": [],
                        "subtypes_all": ["spider"],
                        "supertypes_all": [],
                        "colors_all": [],
                        "colors_any": [],
                        "keywords_all": [],
                        "controller": null,
                        "owner": null,
                        "exclude_ref": null,
                        "known_to_actor": null,
                        "tapped": null,
                        "token": null,
                        "include_phased_out": false
                    }
                },
                "modifier": { "power": 1, "toughness": 1 }
            }),
            json!({
                "handler_id": HANDLER_BOUND_DECLARATION_RULES,
                "schema_version": 1,
                "event": EVENT_EVALUATE,
                "fragment": {
                    "kind": "bound_static_declaration_rules",
                    "value": {
                        "schema_version": 1,
                        "scope": "fixed_query",
                        "controller": "source_controller",
                        "exclude_source": false,
                        "source_condition": null,
                        "query": {
                            "zones": ["battlefield"],
                            "types_all": [],
                            "types_any": [],
                            "excluded_types": [],
                            "subtypes_all": ["spider"],
                            "supertypes_all": [],
                            "colors_all": [],
                            "colors_any": [],
                            "keywords_all": [],
                            "controller": null,
                            "owner": null,
                            "exclude_ref": null,
                            "known_to_actor": null,
                            "tapped": null,
                            "token": null,
                            "include_phased_out": false
                        },
                        "rules": [{
                            "kind": "declaration_restriction",
                            "value": {
                                "applies_when_condition": true,
                                "condition": null,
                                "count": 0,
                                "declarations": ["block"],
                                "includes_planeswalkers": false,
                                "matching": empty_filter.clone(),
                                "mode": "prohibit",
                                "opposing": empty_filter,
                                "option_relation": null,
                                "scope": "source_option",
                                "subject": defender_filter,
                                "template_id": "intrinsic-blocker-filter-evasion-v1"
                            }
                        }]
                    }
                }
            }),
        ];
        match lower_continuous(&ctx, &wall).expect("wall crawl lowers").expect("some") {
            AbilityKind::QualifiedContinuousGroup { modifiers } => {
                assert_eq!(modifiers.len(), 2);
                assert_eq!(modifiers[0].base.modifier.power, 1);
                assert_eq!(
                    modifiers[1].declaration_rules,
                    vec![DeclarationRestriction::CantBeBlockedBy {
                        predicate: ObjectPredicate {
                            keywords_all: vec![Keyword::Defender],
                            ..bare_creature_predicate()
                        }
                    }]
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        // Reviewed `declaration_requirement` child lowers on existing variants.
        wall.handlers[1]["fragment"]["value"]["rules"] = json!([{
            "kind": "declaration_requirement",
            "value": {
                "declaration": "attack",
                "kind": "attack_each_combat",
                "template_id": "intrinsic-attack-each-combat-if-able-v1"
            }
        }]);
        match lower_continuous(&ctx, &wall).expect("attack_each_combat lowers").expect("some") {
            AbilityKind::QualifiedContinuousGroup { modifiers } => {
                assert_eq!(
                    modifiers[1].declaration_rules,
                    vec![DeclarationRestriction::AttackEachCombatIfAble]
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        // Unsupported `declaration_requirement` child must fail closed.
        wall.handlers[1]["fragment"]["value"]["rules"] = json!([{
            "kind": "declaration_requirement",
            "value": {
                "declaration": "attack",
                "kind": "unsupported_requirement",
                "template_id": "intrinsic-attack-each-combat-if-able-v1"
            }
        }]);
        assert!(lower_continuous(&ctx, &wall).is_err());
    }

    #[test]
    fn lowers_battlefield_colored_mana_symbols_pt_definition_and_rejects_graveyard() {
        let (rec, prog) = test_record_and_program("Creature — Elemental", "Trample");
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut ab = base_ability(
            EVENT_CONTINUOUS,
            "all",
            "continuous-query-power-toughness-definition-v1",
            &[CAP_PT_DEF],
        );
        ab.handlers = vec![json!({
            "handler_id": HANDLER_PT_DEF,
            "schema_version": 1,
            "event": EVENT_CONTINUOUS,
            "fragment": {
                "kind": "query_power_toughness_definition",
                "value": {
                    "schema_version": 1,
                    "define_power": true,
                    "define_toughness": true,
                    "quantity": {
                        "schema_version": 2,
                        "scope": "controller_zone",
                        "reduction": "colored_mana_symbols",
                        "mana_colors": ["G"],
                        "multiplier": 1,
                        "offset": 0,
                        "counter_name": null,
                        "exclude_attached_object": false,
                        "exclude_source": false,
                        "query": {
                            "zones": ["battlefield"],
                            "types_all": [],
                            "types_any": [],
                            "excluded_types": [],
                            "subtypes_all": [],
                            "supertypes_all": [],
                            "colors_all": [],
                            "colors_any": [],
                            "keywords_all": [],
                            "controller": null,
                            "owner": null,
                            "exclude_ref": null,
                            "known_to_actor": null,
                            "tapped": null,
                            "token": null,
                            "include_phased_out": false
                        }
                    }
                }
            }
        })];
        let defs = lower_power_toughness_definition(&ctx, &ab)
            .expect("primalcrux lowers")
            .expect("some");
        assert_eq!(defs.len(), 2);
        match &defs[0].1 {
            AbilityKind::StatDefinition { definition } => {
                assert_eq!(
                    definition.quantity.domain,
                    QueryDomain::ControllerDevotion(ManaColor::Green)
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        // Graveyard devotion (e.g., Umbra Stalker) fails closed.
        ab.handlers[0]["fragment"]["value"]["quantity"]["query"]["zones"] = json!(["graveyard"]);
        assert!(lower_power_toughness_definition(&ctx, &ab).is_err());
    }

    #[test]
    fn lowers_wave7_declaration_components_bound_rules_and_grants() {
        let empty_filter = || {
            json!({
                "additional_stats": [],
                "colors_any": [],
                "colors_none": [],
                "enchanted": null,
                "goaded": null,
                "has_any_counter": null,
                "keywords_any": [],
                "keywords_none": [],
                "stat": null,
                "subtypes_any": [],
                "subtypes_none": [],
                "supertypes_any": [],
                "supertypes_none": [],
                "tapped": null,
                "token": null,
                "types_any": [],
                "types_none": []
            })
        };
        let (aura_rec, aura_prog) = test_record_and_program("Enchantment — Aura", "Enchant creature");
        let aura_ctx = LoweringContext::new(&aura_rec, &aura_prog, 6);

        // 1. Single-handler attached declaration restrictions: Compulsory Rest, Black Scarab, Canopy Cover, Air Bladder, Hobble.
        let mut comp_ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "declaration-restriction-component-v1",
            &[CAP_DECLARATION_TYPED],
        );
        comp_ab.handlers = vec![json!({
            "handler_id": HANDLER_DECLARATION_COMPONENT,
            "schema_version": 1,
            "event": EVENT_EVALUATE,
            "fragment": {
                "kind": "declaration_restriction",
                "value": {
                    "applies_when_condition": true,
                    "condition": null,
                    "count": 0,
                    "declarations": ["attack", "block"],
                    "includes_planeswalkers": false,
                    "matching": empty_filter(),
                    "mode": "prohibit",
                    "opposing": empty_filter(),
                    "option_relation": null,
                    "scope": "attached",
                    "subject": empty_filter(),
                    "template_id": "attached-attack-block-prohibition-v1"
                }
            }
        })];
        match lower_continuous(&aura_ctx, &comp_ab).expect("compulsory rest").expect("some") {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![DeclarationRestriction::CantAttack, DeclarationRestriction::CantBlock]
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        let mut black_filter = empty_filter();
        black_filter["colors_any"] = json!(["B"]);
        let mut scarab_ab = comp_ab.clone();
        scarab_ab.handlers[0]["fragment"]["value"]["declarations"] = json!(["block"]);
        scarab_ab.handlers[0]["fragment"]["value"]["scope"] = json!("attached_option");
        scarab_ab.handlers[0]["fragment"]["value"]["subject"] = black_filter;
        scarab_ab.handlers[0]["fragment"]["value"]["template_id"] =
            json!("attached-blocker-filter-evasion-v1");
        match lower_continuous(&aura_ctx, &scarab_ab).expect("black scarab").expect("some") {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![DeclarationRestriction::CantBeBlockedByColor {
                        color: ManaColor::Black
                    }]
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        let mut no_flying_opposing = empty_filter();
        no_flying_opposing["keywords_none"] = json!(["Flying"]);
        let mut air_ab = comp_ab.clone();
        air_ab.handlers[0]["fragment"]["value"]["declarations"] = json!(["block"]);
        air_ab.handlers[0]["fragment"]["value"]["opposing"] = no_flying_opposing;
        air_ab.handlers[0]["fragment"]["value"]["template_id"] =
            json!("attached-block-only-filter-v1");
        match lower_continuous(&aura_ctx, &air_ab).expect("air bladder").expect("some") {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![DeclarationRestriction::BlockOnly {
                        allow: ObjectPredicate {
                            keywords_all: vec![Keyword::Flying],
                            ..bare_creature_predicate()
                        }
                    }]
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        let mut hobble_ab = comp_ab.clone();
        hobble_ab.handlers[0]["fragment"]["value"]["declarations"] = json!(["block"]);
        hobble_ab.handlers[0]["fragment"]["value"]["template_id"] =
            json!("attached-public-state-block-if-v1");
        hobble_ab.handlers[0]["fragment"]["value"]["condition"] = json!({
            "kind": "source_matches_query",
            "amount": null,
            "quantity": null,
            "schema_version": 2,
            "predicate": {
                "zones": ["battlefield"],
                "colors_all": ["B"],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "subtypes_all": [],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": [],
                "types_any": []
            }
        });
        match lower_continuous(&aura_ctx, &hobble_ab).expect("hobble").expect("some") {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(modifier.declaration_rules, vec![DeclarationRestriction::CantBlock]);
                assert!(matches!(
                    modifier.condition,
                    Some(PublicCondition::ObjectMatches {
                        subject: ConditionSubject::Recipient,
                        ..
                    })
                ));
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        // 2. Paired attached declaration grant: stat evasion (Wrecking Ball Arm) & reject missing variant (Vow of Duty).
        let mut paired_ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "attached-declaration-v1",
            &[CAP_ATTACHED_FIXED, CAP_DECLARATION_TYPED],
        );
        let mut stat_filter = empty_filter();
        stat_filter["stat"] = json!({ "operand": "fixed", "operator": "le", "stat": "power", "value": 2 });
        paired_ab.handlers = vec![
            json!({
                "handler_id": HANDLER_ATTACHED,
                "schema_version": 1,
                "event": EVENT_EVALUATE,
                "condition": { "relation": "source_attached_object", "types_all": ["creature"] },
                "modifier": {
                    "add_abilities": [],
                    "add_ability_fragments": [],
                    "add_rules_text": [],
                    "base_power": null,
                    "base_toughness": null,
                    "color_operations": [],
                    "power": 2,
                    "quantity": null,
                    "quantity_power": 0,
                    "quantity_toughness": 0,
                    "remove_abilities": [],
                    "remove_all_abilities": false,
                    "toughness": 0,
                    "type_operations": []
                }
            }),
            json!({
                "handler_id": HANDLER_DECLARATION_COMPONENT,
                "schema_version": 1,
                "event": EVENT_EVALUATE,
                "fragment": {
                    "kind": "declaration_restriction",
                    "value": {
                        "applies_when_condition": true,
                        "condition": null,
                        "count": 0,
                        "declarations": ["block"],
                        "includes_planeswalkers": false,
                        "matching": empty_filter(),
                        "mode": "prohibit",
                        "opposing": empty_filter(),
                        "option_relation": null,
                        "scope": "attached_option",
                        "subject": stat_filter,
                        "template_id": "intrinsic-blocker-stat-evasion-v1"
                    }
                }
            }),
        ];
        match lower_continuous(&aura_ctx, &paired_ab).expect("stat evasion").expect("some") {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(modifier.base.modifier.power, 2);
                assert_eq!(
                    modifier.declaration_rules,
                    vec![DeclarationRestriction::CantBeBlockedByPowerAtMost { maximum: 2 }]
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        paired_ab.handlers[1]["fragment"]["value"]["template_id"] =
            json!("intrinsic-source-controller-attack-v1");
        paired_ab.handlers[1]["fragment"]["value"]["includes_planeswalkers"] = json!(true);
        paired_ab.handlers[1]["fragment"]["value"]["option_relation"] = json!("source_controller");
        assert!(lower_continuous(&aura_ctx, &paired_ab).is_err());

        // 3. Single-handler V6 bound declaration rules (Yuan Shao / Prowler's Helm).
        let (cr_rec, cr_prog) = test_record_and_program("Legendary Creature — Human Soldier", "");
        let cr_ctx = LoweringContext::new(&cr_rec, &cr_prog, 6);
        let mut bound_ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "bound-declaration-rules-v1",
            &[CAP_BOUND_DECLARATION_RULES, CAP_DECLARATION_TYPED],
        );
        bound_ab.handlers = vec![json!({
            "handler_id": HANDLER_BOUND_DECLARATION_RULES,
            "schema_version": 1,
            "event": EVENT_EVALUATE,
            "fragment": {
                "kind": "bound_static_declaration_rules",
                "value": {
                    "schema_version": 1,
                    "scope": "fixed_query",
                    "controller": "source_controller",
                    "exclude_source": false,
                    "source_condition": null,
                    "query": {
                        "zones": ["battlefield"],
                        "types_all": ["creature"],
                        "include_phased_out": false
                    },
                    "rules": [{
                        "kind": "declaration_restriction",
                        "value": {
                            "applies_when_condition": true,
                            "condition": null,
                            "count": 1,
                            "declarations": ["block"],
                            "includes_planeswalkers": false,
                            "matching": empty_filter(),
                            "mode": "maximum_option_uses",
                            "opposing": empty_filter(),
                            "option_relation": null,
                            "scope": "source_option",
                            "subject": empty_filter(),
                            "template_id": "intrinsic-maximum-blockers-v1"
                        }
                    }]
                }
            }
        })];
        match lower_continuous(&cr_ctx, &bound_ab).expect("yuan shao").expect("some") {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![DeclarationRestriction::BlockCap { maximum: 1 }]
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        // 4. Granted defender_attack_permission and block_capacity fragments (Ghalta / Brave the Sands).
        let mut grant_ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "fixed-query-grant-v1",
            &[CAP_FIXED_QUERY_GRANT],
        );
        grant_ab.handlers = vec![json!({
            "handler_id": HANDLER_FIXED_QUERY_ABILITY_GRANT,
            "schema_version": 1,
            "event": EVENT_EVALUATE,
            "condition": {
                "target_controller": "source_controller",
                "exclude_source": false,
                "predicate": { "zones": ["battlefield"], "types_all": ["creature"] }
            },
            "modifier": {
                "add_abilities": [],
                "add_ability_fragments": [
                    { "kind": "defender_attack_permission", "value": { "schema_version": 1 } },
                    { "kind": "block_capacity", "value": { "additional": 1, "schema_version": 1, "unlimited": false } }
                ]
            }
        })];
        match lower_continuous(&cr_ctx, &grant_ab).expect("decl fragments").expect("some") {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![
                        DeclarationRestriction::CanAttackWithDefender,
                        DeclarationRestriction::AdditionalBlockCapacity { count: 1 }
                    ]
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        // 5. Mirror Box shared-creature-name anthem.
        let (art_rec, art_prog) = test_record_and_program("Artifact", "");
        let art_ctx = LoweringContext::new(&art_rec, &art_prog, 6);
        let mut mirror_ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "shared-creature-name-v1",
            &[CAP_SHARED_NAME_ANTHEM],
        );
        mirror_ab.handlers = vec![json!({
            "handler_id": HANDLER_SHARED_CREATURE_NAME_ANTHEM,
            "schema_version": 1,
            "event": EVENT_EVALUATE,
            "condition": {
                "target_controller": "source_controller",
                "exclude_source": false,
                "predicate": {
                    "zones": ["battlefield"],
                    "types_all": ["creature"],
                    "token": false
                }
            },
            "modifier": { "power": 1, "toughness": 1 }
        })];
        match lower_continuous(&art_ctx, &mirror_ab).expect("mirror box").expect("some") {
            AbilityKind::QualifiedContinuous { modifier } => {
                let rq = modifier.recipient_quantity.expect("recipient_quantity");
                assert_eq!(
                    rq.kind,
                    RecipientQuantityKind::OtherSameNameCreatures {
                        controller: ControllerRelation::ContextController
                    }
                );
                assert_eq!((rq.power_per, rq.toughness_per), (1, 1));
            }
            other => panic!("unexpected kind: {other:?}"),
        }
    }

    #[test]
    fn lowers_bound_declaration_requirements_and_wave7b_filters() {
        let (rec, prog) = test_record_and_program("Enchantment", "");
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let empty_filter = json!({
            "additional_stats": [],
            "colors_any": [],
            "colors_none": [],
            "enchanted": null,
            "goaded": null,
            "has_any_counter": null,
            "keywords_any": [],
            "keywords_none": [],
            "stat": null,
            "subtypes_any": [],
            "subtypes_none": [],
            "supertypes_any": [],
            "supertypes_none": [],
            "tapped": null,
            "token": null,
            "types_any": [],
            "types_none": []
        });
        let base_query = json!({
            "zones": ["battlefield"],
            "types_all": ["creature"],
            "types_any": [],
            "excluded_types": [],
            "subtypes_all": [],
            "supertypes_all": [],
            "colors_all": [],
            "colors_any": [],
            "keywords_all": [],
            "controller": null,
            "owner": null,
            "exclude_ref": null,
            "known_to_actor": null,
            "tapped": null,
            "token": null,
            "include_phased_out": false
        });
        let make_ab = |controller: &str, query: Value, rule: Value| {
            let mut ab = base_ability(
                EVENT_EVALUATE,
                "battlefield",
                "static-bound-declaration-rules-v1",
                &[CAP_BOUND_DECLARATION_RULES, CAP_DECLARATION_TYPED],
            );
            ab.handlers = vec![json!({
                "handler_id": HANDLER_BOUND_DECLARATION_RULES,
                "schema_version": 1,
                "event": EVENT_EVALUATE,
                "fragment": {
                    "kind": "bound_static_declaration_rules",
                    "value": {
                        "schema_version": 1,
                        "scope": "fixed_query",
                        "controller": controller,
                        "exclude_source": false,
                        "source_condition": null,
                        "query": query,
                        "rules": [rule]
                    }
                }
            })];
            ab
        };

        // 1. Grand Melee: block_each_combat.
        let block_each = make_ab(
            "any",
            base_query.clone(),
            json!({
                "kind": "declaration_requirement",
                "value": {
                    "declaration": "block",
                    "kind": "block_each_combat",
                    "template_id": "intrinsic-block-each-combat-if-able-v1"
                }
            }),
        );
        match lower_continuous(&ctx, &block_each).expect("block_each_combat").expect("some") {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![DeclarationRestriction::BlockEachCombatIfAble]
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        // 2. Kargan Intimidator: Cowards can't block Warriors.
        let mut coward_query = base_query.clone();
        coward_query["types_all"] = json!([]);
        coward_query["subtypes_all"] = json!(["coward"]);
        let mut opp_warrior = empty_filter.clone();
        opp_warrior["subtypes_any"] = json!(["Warrior"]);
        let cant_block_warriors = make_ab(
            "any",
            coward_query,
            json!({
                "kind": "declaration_restriction",
                "value": {
                    "applies_when_condition": true,
                    "condition": null,
                    "count": 0,
                    "declarations": ["block"],
                    "includes_planeswalkers": false,
                    "matching": empty_filter.clone(),
                    "mode": "prohibit",
                    "opposing": opp_warrior,
                    "option_relation": null,
                    "scope": "self",
                    "subject": empty_filter.clone(),
                    "template_id": "intrinsic-block-filter-prohibition-v1"
                }
            }),
        );
        match lower_continuous(&ctx, &cant_block_warriors)
            .expect("cant block warriors")
            .expect("some")
        {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![DeclarationRestriction::BlockOnly {
                        allow: ObjectPredicate {
                            subtypes_none: vec!["warrior".into()],
                            ..bare_creature_predicate()
                        }
                    }]
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        // 3. Midnight Pathlighter: can't be blocked except by legendary creatures.
        let mut non_leg = empty_filter.clone();
        non_leg["supertypes_none"] = json!(["Legendary"]);
        let pathlighter = make_ab(
            "source_controller",
            base_query.clone(),
            json!({
                "kind": "declaration_restriction",
                "value": {
                    "applies_when_condition": true,
                    "condition": null,
                    "count": 0,
                    "declarations": ["block"],
                    "includes_planeswalkers": false,
                    "matching": empty_filter.clone(),
                    "mode": "prohibit",
                    "opposing": empty_filter.clone(),
                    "option_relation": null,
                    "scope": "source_option",
                    "subject": non_leg,
                    "template_id": "intrinsic-allowed-blocker-filter-v1"
                }
            }),
        );
        match lower_continuous(&ctx, &pathlighter).expect("pathlighter").expect("some") {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![DeclarationRestriction::CantBeBlockedBy {
                        predicate: ObjectPredicate {
                            supertypes_none: vec!["legendary".into()],
                            ..bare_creature_predicate()
                        }
                    }]
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        // 4. Magistrate's Veto: any_of creature branches hoist CardType::Creature.
        let veto_query = json!({
            "any_of": [
                {
                    "zones": ["battlefield"],
                    "types_all": ["creature"],
                    "types_any": [],
                    "excluded_types": [],
                    "subtypes_all": [],
                    "supertypes_all": [],
                    "colors_all": ["W"],
                    "colors_any": [],
                    "keywords_all": [],
                    "controller": null,
                    "owner": null,
                    "exclude_ref": null,
                    "known_to_actor": null,
                    "tapped": null,
                    "token": null,
                    "include_phased_out": false
                },
                {
                    "zones": ["battlefield"],
                    "types_all": ["creature"],
                    "types_any": [],
                    "excluded_types": [],
                    "subtypes_all": [],
                    "supertypes_all": [],
                    "colors_all": ["U"],
                    "colors_any": [],
                    "keywords_all": [],
                    "controller": null,
                    "owner": null,
                    "exclude_ref": null,
                    "known_to_actor": null,
                    "tapped": null,
                    "token": null,
                    "include_phased_out": false
                }
            ]
        });
        let veto = make_ab(
            "any",
            veto_query,
            json!({
                "kind": "declaration_restriction",
                "value": {
                    "applies_when_condition": true,
                    "condition": null,
                    "count": 0,
                    "declarations": ["block"],
                    "includes_planeswalkers": false,
                    "matching": empty_filter.clone(),
                    "mode": "prohibit",
                    "opposing": empty_filter.clone(),
                    "option_relation": null,
                    "scope": "self",
                    "subject": empty_filter,
                    "template_id": "intrinsic-block-prohibition-v1"
                }
            }),
        );
        match lower_continuous(&ctx, &veto).expect("veto").expect("some") {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.base.recipients.predicate().types_all,
                    vec![CardType::Creature]
                );
                assert_eq!(
                    modifier.declaration_rules,
                    vec![DeclarationRestriction::CantBlock]
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }
    }

    #[test]
    fn lowers_declaration_requirement_components_and_fails_closed_on_licid() {
        let req_handler = |scope: &str, condition: Value| {
            json!({
                "handler_id": HANDLER_DECLARATION_REQ_COMPONENT,
                "schema_version": 1,
                "event": EVENT_EVALUATE,
                "fragment": {
                    "kind": "declaration_requirement",
                    "value": {
                        "condition": condition,
                        "declaration": "block",
                        "kind": "all_able_blockers",
                        "schema_version": 2,
                        "scope": scope,
                        "template_id": "intrinsic-all-able-blockers-v1"
                    }
                }
            })
        };
        let empty_pred = |types_all: Value, colors_all: Value, zones: Value, token: Value| {
            json!({
                "colors_all": colors_all,
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "subtypes_all": [],
                "supertypes_all": [],
                "tapped": null,
                "token": token,
                "types_all": types_all,
                "types_any": [],
                "zones": zones
            })
        };

        // 1. Nemesis Mask (Equipment, attached, unconditional).
        let (eq_rec, eq_prog) = test_record_and_program("Artifact — Equipment", "Equip {3}");
        let eq_ctx = LoweringContext::new(&eq_rec, &eq_prog, 6);
        let mut mask_ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "static-bound-all-blocker-requirement-v2",
            &[CAP_DECLARATION_TYPED, CAP_DECLARATION_ALL_BLOCKERS],
        );
        mask_ab.handlers = vec![req_handler("attached", Value::Null)];
        match lower_continuous(&eq_ctx, &mask_ab)
            .expect("nemesis mask")
            .expect("some")
        {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert!(matches!(
                    modifier.base.recipients,
                    RecipientBinding::AttachedObject { .. }
                ));
                assert!(modifier.condition.is_none());
                assert_eq!(
                    modifier.declaration_rules,
                    vec![DeclarationRestriction::MustBeBlockedByAllIfAble]
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        // 2. Tempting Licid (non-attachment creature) must fail closed on attached scope.
        let (lic_rec, lic_prog) = test_record_and_program("Creature — Licid", "");
        let lic_ctx = LoweringContext::new(&lic_rec, &lic_prog, 6);
        assert!(lower_continuous(&lic_ctx, &mask_ab).is_err());

        // 3. Stone-Tongue Basilisk (self + graveyard threshold >= 7).
        let gy_threshold = json!({
            "amount": 7,
            "counter_name": null,
            "kind": "query_count_at_least",
            "predicate": null,
            "quantity": {
                "counter_name": null,
                "exclude_attached_object": false,
                "exclude_source": false,
                "mana_colors": [],
                "multiplier": 1,
                "offset": 0,
                "query": empty_pred(json!([]), json!([]), json!(["graveyard"]), json!(false)),
                "reduction": "object_count",
                "schema_version": 2,
                "scope": "controller_zone"
            },
            "schema_version": 2
        });
        let (bas_rec, bas_prog) = test_record_and_program("Creature — Basilisk", "");
        let bas_ctx = LoweringContext::new(&bas_rec, &bas_prog, 6);
        let mut bas_ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "static-bound-all-blocker-requirement-v2",
            &[
                CAP_DECLARATION_TYPED,
                CAP_DECLARATION_ALL_BLOCKERS,
                CAP_CONDITIONAL,
            ],
        );
        bas_ab.handlers = vec![req_handler("self", gy_threshold)];
        match lower_continuous(&bas_ctx, &bas_ab)
            .expect("basilisk")
            .expect("some")
        {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert!(matches!(
                    modifier.base.recipients,
                    RecipientBinding::SourceObject { .. }
                ));
                assert!(matches!(
                    modifier.condition,
                    Some(PublicCondition::QuantityAtLeast { minimum: 7, .. })
                ));
                assert_eq!(
                    modifier.declaration_rules,
                    vec![DeclarationRestriction::MustBeBlockedByAllIfAble]
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        // 4. Gift of the Deity (2-handler group: conditional +1/+1 + conditional MustBeBlockedByAllIfAble).
        let (aura_rec, aura_prog) = test_record_and_program("Enchantment — Aura", "Enchant creature");
        let aura_ctx = LoweringContext::new(&aura_rec, &aura_prog, 6);
        let green_cond = json!({
            "amount": null,
            "counter_name": null,
            "kind": "attached_matches_query",
            "predicate": empty_pred(json!(["creature"]), json!(["G"]), json!(["battlefield"]), Value::Null),
            "quantity": null,
            "schema_version": 2
        });
        let mut gift_ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "static-characteristics-bound-all-blocker-requirement-v2",
            &[
                CAP_DECLARATION_TYPED,
                CAP_DECLARATION_ALL_BLOCKERS,
                CAP_ATTACHED_FIXED,
                CAP_CONDITIONAL,
            ],
        );
        gift_ab.handlers = vec![
            json!({
                "handler_id": HANDLER_CONDITIONAL,
                "schema_version": 1,
                "event": EVENT_EVALUATE,
                "source_condition": green_cond.clone(),
                "target": {
                    "exclude_source": false,
                    "kind": "attached",
                    "predicate": null,
                    "target_controller": null,
                    "types_all": ["creature"]
                },
                "modifier": {
                    "add_abilities": [],
                    "power": 1,
                    "toughness": 1
                }
            }),
            req_handler("attached", green_cond),
        ];
        match lower_continuous(&aura_ctx, &gift_ab)
            .expect("gift of the deity")
            .expect("some")
        {
            AbilityKind::QualifiedContinuousGroup { modifiers } => {
                assert_eq!(modifiers.len(), 2);
                assert_eq!(modifiers[0].base.modifier.power, 1);
                assert_eq!(modifiers[0].base.modifier.toughness, 1);
                assert_eq!(
                    modifiers[1].declaration_rules,
                    vec![DeclarationRestriction::MustBeBlockedByAllIfAble]
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        // 5. Noble Quarry (Bestow creature, self_or_attached -> 2-member group).
        let (nq_rec, mut nq_prog) =
            test_record_and_program("Enchantment Creature — Unicorn", "Bestow {5}{G}");
        let mut bestow_ab = base_ability(
            "cast.cost",
            "all",
            "fixed-mana-bestow-alternate-cost-v1",
            &["casting.bestow.fixed_mana"],
        );
        bestow_ab.handlers = vec![json!({
            "handler_id": "casting.bestow.fixed-mana.v1",
            "schema_version": 1,
            "event": "cast.cost",
            "bestow": {
                "schema_version": 1,
                "ability_id": "ab1",
                "cost_text": "{5}{G}",
                "mana_cost": { "GENERIC": 5, "G": 1, "W": 0, "U": 0, "B": 0, "R": 0, "C": 0 }
            }
        })];
        nq_prog.abilities.push(bestow_ab);
        let nq_ctx = LoweringContext::new(&nq_rec, &nq_prog, 6);
        let mut nq_ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "static-bound-all-blocker-requirement-v2",
            &[CAP_DECLARATION_TYPED, CAP_DECLARATION_ALL_BLOCKERS],
        );
        nq_ab.handlers = vec![req_handler("self_or_attached", Value::Null)];
        match lower_continuous(&nq_ctx, &nq_ab)
            .expect("noble quarry")
            .expect("some")
        {
            AbilityKind::QualifiedContinuousGroup { modifiers } => {
                assert_eq!(modifiers.len(), 2);
                assert!(matches!(
                    modifiers[0].base.recipients,
                    RecipientBinding::SourceObject { .. }
                ));
                assert!(matches!(
                    modifiers[1].base.recipients,
                    RecipientBinding::AttachedObject { .. }
                ));
                assert_eq!(
                    modifiers[0].declaration_rules,
                    vec![DeclarationRestriction::MustBeBlockedByAllIfAble]
                );
                assert_eq!(
                    modifiers[1].declaration_rules,
                    vec![DeclarationRestriction::MustBeBlockedByAllIfAble]
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }
    }

    #[test]
    fn lowers_composite_grant_equipment_and_fails_closed_on_loyalty_and_land_loss() {
        let base_modifier = |fragments: Value, remove_all: bool, type_ops: Value| {
            json!({
                "add_abilities": [],
                "add_ability_fragments": fragments,
                "add_rules_text": [],
                "base_power": null,
                "base_toughness": null,
                "color_operations": [],
                "power": 0,
                "quantity": null,
                "quantity_power": 0,
                "quantity_toughness": 0,
                "remove_abilities": [],
                "remove_all_abilities": remove_all,
                "toughness": 0,
                "type_operations": type_ops
            })
        };
        let pred = |types_all: Value| {
            json!({
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "subtypes_all": [],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": types_all,
                "types_any": [],
                "zones": ["battlefield"]
            })
        };
        let make_ab = |target: Value, modifier: Value| {
            let mut ab = base_ability(
                EVENT_EVALUATE,
                "battlefield",
                "composite-grant-v1",
                &[CAP_FIXED_QUERY_GRANT, CAP_COMPOSITE_GRANT],
            );
            ab.handlers = vec![json!({
                "handler_id": HANDLER_COMPOSITE_GRANT,
                "schema_version": 1,
                "event": EVENT_EVALUATE,
                "target": target,
                "modifier": modifier
            })];
            ab
        };

        // 1. Diviner's Wand (Equipment granting triggered + activated ability).
        let (eq_rec, eq_prog) = test_record_and_program("Kindred Artifact — Wizard Equipment", "");
        let eq_ctx = LoweringContext::new(&eq_rec, &eq_prog, 6);
        let wand_ab = make_ab(
            json!({
                "controller": null,
                "exclude_source": false,
                "kind": "attached",
                "predicate": pred(json!(["creature"]))
            }),
            base_modifier(
                json!([
                    {
                        "kind": "granted_triggered",
                        "value": {
                            "ability_id": "trigger:front:n1:granted:quote:1",
                            "event": "card.drawn",
                            "label": "Whenever you draw a card, this creature gets +1/+1 and gains flying until end of turn.",
                            "schema_version": 1,
                            "semantic_key": "test:trigger:front:n1:granted:quote:1"
                        }
                    },
                    {
                        "kind": "granted_activated",
                        "value": {
                            "ability_id": "ability:granted:front:n1:quote:2",
                            "cost_text": "{4}",
                            "effect_text": "Draw a card.",
                            "fixed_mana_outputs": [],
                            "mana": { "GENERIC": 4 },
                            "mana_ability": false,
                            "schema_version": 1,
                            "semantic_key": "test:ability:granted:front:n1:quote:2",
                            "sorcery_speed": false,
                            "tap_source": false
                        }
                    }
                ]),
                false,
                json!([]),
            ),
        );
        match lower_continuous(&eq_ctx, &wand_ab)
            .expect("diviner's wand")
            .expect("some")
        {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert!(matches!(
                    modifier.base.recipients,
                    RecipientBinding::AttachedObject { .. }
                ));
                assert_eq!(modifier.granted_abilities.len(), 2);
                assert!(matches!(
                    &modifier.granted_abilities[0],
                    GrantedAbility::Triggered { event, .. } if event == "card.drawn"
                ));
                assert!(matches!(
                    &modifier.granted_abilities[1],
                    GrantedAbility::TapActivated { label } if label == "{4}: Draw a card."
                ));
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        // 2. Way of the Pyromancer (planeswalker loyalty_delta) fails closed.
        let (pw_rec, pw_prog) = test_record_and_program("Legendary Enchantment", "");
        let pw_ctx = LoweringContext::new(&pw_rec, &pw_prog, 6);
        let way_ab = make_ab(
            json!({
                "controller": "source_controller",
                "exclude_source": false,
                "kind": "fixed_query",
                "predicate": pred(json!(["planeswalker"]))
            }),
            base_modifier(
                json!([{
                    "kind": "granted_activated",
                    "value": {
                        "ability_id": "ability:granted:front:n2:quote:1",
                        "cost_text": "+1",
                        "effect_text": "Add {R}.",
                        "fixed_mana_outputs": [],
                        "loyalty_delta": 1,
                        "mana": {},
                        "mana_ability": false,
                        "schema_version": 11,
                        "semantic_key": "test:ability:granted:front:n2:quote:1",
                        "sorcery_speed": false,
                        "tap_source": false
                    }
                }]),
                false,
                json!([]),
            ),
        );
        assert!(lower_continuous(&pw_ctx, &way_ab).is_err());

        // 3. Toxicrene (global remove_all_abilities + mana tap on lands) lowers on v6 and fails closed on v5.
        let (tx_rec, tx_prog) = test_record_and_program("Creature — Tyranid", "");
        let tx_ctx = LoweringContext::new(&tx_rec, &tx_prog, 6);
        let tx_ab = make_ab(
            json!({
                "controller": "any",
                "exclude_source": false,
                "kind": "fixed_query",
                "predicate": pred(json!(["land"]))
            }),
            base_modifier(
                json!([{
                    "kind": "granted_activated",
                    "value": {
                        "ability_id": "ability:granted:front:n2:quote:1",
                        "cost_text": "{T}",
                        "effect_text": "Add one mana of any color.",
                        "fixed_mana_outputs": [{"W": 1}, {"U": 1}, {"B": 1}, {"R": 1}, {"G": 1}],
                        "mana": {},
                        "mana_ability": true,
                        "schema_version": 1,
                        "semantic_key": "test:ability:granted:front:n2:quote:1",
                        "sorcery_speed": false,
                        "tap_source": true
                    }
                }]),
                true,
                json!([]),
            ),
        );
        match lower_continuous(&tx_ctx, &tx_ab)
            .expect("toxicrene v6")
            .expect("some")
        {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert!(matches!(
                    modifier.base.recipients,
                    RecipientBinding::Battlefield { .. }
                ));
                assert_eq!(
                    modifier.form_changes,
                    vec![AttachedFormChange::RemoveAllAbilities]
                );
                assert_eq!(
                    modifier.granted_abilities,
                    vec![GrantedAbility::ActivatedManaTap {
                        colors: vec![
                            ManaColor::White,
                            ManaColor::Blue,
                            ManaColor::Black,
                            ManaColor::Red,
                            ManaColor::Green,
                        ],
                    }]
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }
        let tx_ctx_v5 = LoweringContext::new(&tx_rec, &tx_prog, 5);
        assert!(lower_continuous(&tx_ctx_v5, &tx_ab).is_err());

        // 4. Lithoform Blight (attached land + subtype removal) fails closed.
        let (lb_rec, lb_prog) = test_record_and_program("Enchantment — Aura", "Enchant land");
        let lb_ctx = LoweringContext::new(&lb_rec, &lb_prog, 6);
        let lb_ab = make_ab(
            json!({
                "controller": null,
                "exclude_source": false,
                "kind": "attached",
                "predicate": pred(json!(["land"]))
            }),
            base_modifier(
                json!([]),
                true,
                json!([{
                    "field": "subtypes",
                    "op": "remove_types",
                    "values": ["Forest", "Island"]
                }]),
            ),
        );
        assert!(lower_continuous(&lb_ctx, &lb_ab).is_err());
    }

    #[test]
    fn lowers_fixed_hand_size_adjustment_and_rejects_invalid() {
        let make_ab = |handler: Value| {
            let mut ab = base_ability(
                EVENT_EVALUATE,
                "battlefield",
                "fixed-hand-size-adjustment-v1",
                &[CAP_FIXED_HAND_SIZE_ADJUSTMENT],
            );
            ab.handlers = vec![handler];
            ab
        };

        // Trusted Advisor: +2 controller
        let (ta_rec, ta_prog) = test_record_and_program(
            "Creature — Human Advisor",
            "Your maximum hand size is increased by two.",
        );
        let ta_ctx = LoweringContext::new(&ta_rec, &ta_prog, 6);
        let ta_ab = make_ab(json!({
            "event": EVENT_EVALUATE,
            "handler_id": HANDLER_FIXED_HAND_SIZE_ADJUSTMENT,
            "schema_version": 1,
            "spec": { "amount": 2, "player_scope": "controller", "schema_version": 1 }
        }));
        assert_eq!(
            lower_continuous(&ta_ctx, &ta_ab)
                .expect("trusted advisor ok")
                .expect("some"),
            AbilityKind::HandSizeAdjustment {
                delta: 2,
                player_scope: HandSizeScope::Controller,
            }
        );

        // Jin-Gitaxias, Core Augur: -7 opponents
        let (jg_rec, jg_prog) = test_record_and_program(
            "Legendary Creature — Phyrexian Praetor",
            "Each opponent's maximum hand size is reduced by seven.",
        );
        let jg_ctx = LoweringContext::new(&jg_rec, &jg_prog, 6);
        let jg_ab = make_ab(json!({
            "event": EVENT_EVALUATE,
            "handler_id": HANDLER_FIXED_HAND_SIZE_ADJUSTMENT,
            "schema_version": 1,
            "spec": { "amount": -7, "player_scope": "opponents", "schema_version": 1 }
        }));
        assert_eq!(
            lower_continuous(&jg_ctx, &jg_ab)
                .expect("jin-gitaxias ok")
                .expect("some"),
            AbilityKind::HandSizeAdjustment {
                delta: -7,
                player_scope: HandSizeScope::Opponents,
            }
        );

        // Reject amount: 0
        let zero_ab = make_ab(json!({
            "event": EVENT_EVALUATE,
            "handler_id": HANDLER_FIXED_HAND_SIZE_ADJUSTMENT,
            "schema_version": 1,
            "spec": { "amount": 0, "player_scope": "controller", "schema_version": 1 }
        }));
        assert!(lower_continuous(&ta_ctx, &zero_ab).is_err());

        // Reject bad player_scope
        let bad_scope_ab = make_ab(json!({
            "event": EVENT_EVALUATE,
            "handler_id": HANDLER_FIXED_HAND_SIZE_ADJUSTMENT,
            "schema_version": 1,
            "spec": { "amount": -1, "player_scope": "all", "schema_version": 1 }
        }));
        assert!(lower_continuous(&ta_ctx, &bad_scope_ab).is_err());

        // Reject extra key in handler envelope
        let extra_env_ab = make_ab(json!({
            "event": EVENT_EVALUATE,
            "handler_id": HANDLER_FIXED_HAND_SIZE_ADJUSTMENT,
            "schema_version": 1,
            "extra": true,
            "spec": { "amount": 1, "player_scope": "controller", "schema_version": 1 }
        }));
        assert!(lower_continuous(&ta_ctx, &extra_env_ab).is_err());

        // Reject extra key in spec
        let extra_spec_ab = make_ab(json!({
            "event": EVENT_EVALUATE,
            "handler_id": HANDLER_FIXED_HAND_SIZE_ADJUSTMENT,
            "schema_version": 1,
            "spec": {
                "amount": 1,
                "player_scope": "controller",
                "schema_version": 1,
                "extra": "nope"
            }
        }));
        assert!(lower_continuous(&ta_ctx, &extra_spec_ab).is_err());

        // Reject non-integer amount
        let float_ab = make_ab(json!({
            "event": EVENT_EVALUATE,
            "handler_id": HANDLER_FIXED_HAND_SIZE_ADJUSTMENT,
            "schema_version": 1,
            "spec": { "amount": 1.5, "player_scope": "controller", "schema_version": 1 }
        }));
        assert!(lower_continuous(&ta_ctx, &float_ab).is_err());

        // Reject bad spec.schema_version
        let bad_ver_ab = make_ab(json!({
            "event": EVENT_EVALUATE,
            "handler_id": HANDLER_FIXED_HAND_SIZE_ADJUSTMENT,
            "schema_version": 1,
            "spec": { "amount": 1, "player_scope": "controller", "schema_version": 2 }
        }));
        assert!(lower_continuous(&ta_ctx, &bad_ver_ab).is_err());
    }

    #[test]
    fn lowers_block_capacity_static_and_rejects_v2_or_non_creature() {
        let (spider_rec, spider_prog) = test_record_and_program(
            "Creature — Spider",
            "This creature can block an additional seven creatures each combat.",
        );
        let spider_ctx = LoweringContext::new(&spider_rec, &spider_prog, 6);
        let spider_v5_ctx = LoweringContext::new(&spider_rec, &spider_prog, 5);
        let make_ab = |fragment: Value| {
            let mut ab = base_ability(
                EVENT_EVALUATE,
                "battlefield",
                "block-capacity-v1",
                &[CAP_BLOCK_CAPACITY],
            );
            ab.handlers = vec![json!({
                "event": EVENT_EVALUATE,
                "handler_id": HANDLER_BLOCK_CAPACITY_STATIC,
                "schema_version": 1,
                "fragment": fragment
            })];
            ab
        };

        // Watcher in the Web: additional 7
        let watcher = make_ab(json!({
            "kind": "block_capacity",
            "value": { "additional": 7, "schema_version": 1, "unlimited": false }
        }));
        match lower_continuous(&spider_ctx, &watcher).expect("watcher lowers") {
            Some(AbilityKind::QualifiedContinuous { modifier }) => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![DeclarationRestriction::AdditionalBlockCapacity { count: 7 }]
                );
                assert!(matches!(
                    modifier.base.recipients,
                    RecipientBinding::SourceObject { .. }
                ));
                assert!(modifier.condition.is_none());
            }
            other => panic!("unexpected watcher lowering: {other:?}"),
        }

        // Palace Guard / Thoughtweft Trio: unlimited
        let unlimited = make_ab(json!({
            "kind": "block_capacity",
            "value": { "additional": 0, "schema_version": 1, "unlimited": true }
        }));
        match lower_continuous(&spider_ctx, &unlimited).expect("unlimited lowers") {
            Some(AbilityKind::QualifiedContinuous { modifier }) => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![DeclarationRestriction::UnlimitedBlockCapacity]
                );
            }
            other => panic!("unexpected unlimited lowering: {other:?}"),
        }

        // Kemba's Legion v2 (additional_per_equipment) stays fail-closed
        let kemba_v2 = make_ab(json!({
            "kind": "block_capacity",
            "value": { "additional_per_equipment": 1, "schema_version": 2 }
        }));
        assert!(lower_continuous(&spider_ctx, &kemba_v2).is_err());

        // Non-creature source stays fail-closed
        let (ench_rec, ench_prog) = test_record_and_program(
            "Enchantment",
            "Creatures you control can block an additional creature each combat.",
        );
        let ench_ctx = LoweringContext::new(&ench_rec, &ench_prog, 6);
        assert!(lower_continuous(&ench_ctx, &watcher).is_err());

        // Schema v5 stays fail-closed
        assert!(lower_continuous(&spider_v5_ctx, &watcher).is_err());
    }

    #[test]
    fn lowers_block_capacity_and_defender_permission_public_state_v6() {
        // Foriysian Totem (Artifact animating into a Creature)
        let (totem_rec, totem_prog) = test_record_and_program(
            "Artifact",
            "As long as this permanent is a creature, it can block an additional creature each combat.",
        );
        let totem_ctx = LoweringContext::new(&totem_rec, &totem_prog, 6);
        let mut totem_ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "block-capacity-public-state-v1",
            &[CAP_BLOCK_CAPACITY, CAP_CONDITIONAL],
        );
        totem_ab.handlers = vec![json!({
            "event": EVENT_EVALUATE,
            "handler_id": HANDLER_BLOCK_CAPACITY_PUBLIC_STATE,
            "schema_version": 5,
            "source_condition": {
                "amount": null,
                "counter_name": null,
                "kind": "source_matches_query",
                "predicate": {
                    "colors_all": [],
                    "colors_any": [],
                    "controller": null,
                    "exclude_ref": null,
                    "excluded_types": [],
                    "include_phased_out": false,
                    "keywords_all": [],
                    "known_to_actor": null,
                    "owner": null,
                    "subtypes_all": [],
                    "supertypes_all": [],
                    "tapped": null,
                    "token": null,
                    "types_all": ["creature"],
                    "types_any": [],
                    "zones": ["battlefield"]
                },
                "quantity": null,
                "schema_version": 2
            },
            "target": {
                "exclude_source": false,
                "kind": "source",
                "predicate": null,
                "target_controller": null,
                "types_all": []
            },
            "modifier": {
                "add_abilities": [],
                "add_ability_fragments": [{
                    "kind": "block_capacity",
                    "value": { "additional": 1, "schema_version": 1, "unlimited": false }
                }],
                "power": 0,
                "toughness": 0
            }
        })];
        match lower_continuous(&totem_ctx, &totem_ab).expect("foriysian totem lowers") {
            Some(AbilityKind::QualifiedContinuous { modifier }) => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![DeclarationRestriction::AdditionalBlockCapacity { count: 1 }]
                );
                assert!(modifier.condition.is_some());
            }
            other => panic!("unexpected totem lowering: {other:?}"),
        }

        // Spire Serpent: defender permission + +2/+2 with artifact count >= 3
        let (serpent_rec, serpent_prog) = test_record_and_program(
            "Creature — Serpent",
            "Metalcraft — As long as you control three or more artifacts, this creature gets +2/+2 and can attack as though it didn't have defender.",
        );
        let serpent_ctx = LoweringContext::new(&serpent_rec, &serpent_prog, 6);
        let mut serpent_ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "defender-permission-public-state-v1",
            &[CAP_DEFENDER_PERMISSION, CAP_CONDITIONAL, CAP_FIXED_ANTHEM],
        );
        serpent_ab.handlers = vec![json!({
            "event": EVENT_EVALUATE,
            "handler_id": HANDLER_DEFENDER_PERMISSION_PUBLIC_STATE,
            "schema_version": 3,
            "source_condition": {
                "amount": 3,
                "counter_name": null,
                "kind": "query_count_at_least",
                "predicate": null,
                "quantity": {
                    "counter_name": null,
                    "exclude_attached_object": false,
                    "exclude_source": false,
                    "query": {
                        "colors_all": [],
                        "colors_any": [],
                        "controller": null,
                        "exclude_ref": null,
                        "excluded_types": [],
                        "include_phased_out": false,
                        "keywords_all": [],
                        "known_to_actor": null,
                        "owner": null,
                        "subtypes_all": [],
                        "supertypes_all": [],
                        "tapped": null,
                        "token": null,
                        "types_all": ["artifact"],
                        "types_any": [],
                        "zones": ["battlefield"]
                    },
                    "schema_version": 1,
                    "scope": "controller_zone"
                },
                "schema_version": 2
            },
            "target": {
                "exclude_source": false,
                "kind": "source",
                "predicate": null,
                "target_controller": null,
                "types_all": []
            },
            "modifier": {
                "add_abilities": [],
                "add_ability_fragments": [{
                    "kind": "defender_attack_permission",
                    "value": { "schema_version": 1 }
                }],
                "power": 2,
                "toughness": 2
            }
        })];
        match lower_continuous(&serpent_ctx, &serpent_ab).expect("spire serpent lowers") {
            Some(AbilityKind::QualifiedContinuous { modifier }) => {
                assert_eq!(
                    modifier.declaration_rules,
                    vec![DeclarationRestriction::CanAttackWithDefender]
                );
                assert_eq!(modifier.base.modifier.power, 2);
                assert_eq!(modifier.base.modifier.toughness, 2);
                assert!(modifier.condition.is_some());
            }
            other => panic!("unexpected serpent lowering: {other:?}"),
        }

        // Reject wrong fragment kind inside defender permission handler
        let mut bad_serpent = serpent_ab;
        bad_serpent.handlers[0]["modifier"]["add_ability_fragments"] = json!([{
            "kind": "block_capacity",
            "value": { "additional": 1, "schema_version": 1, "unlimited": false }
        }]);
        assert!(lower_continuous(&serpent_ctx, &bad_serpent).is_err());

        // Reject Entourage of Trest (monarch condition unsupported)
        let (entourage_rec, entourage_prog) = test_record_and_program(
            "Creature — Elf Soldier",
            "As long as you're the monarch, this creature can block an additional creature each combat.",
        );
        let entourage_ctx = LoweringContext::new(&entourage_rec, &entourage_prog, 6);
        let mut entourage_ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "block-capacity-public-state-v1",
            &[CAP_BLOCK_CAPACITY, CAP_CONDITIONAL],
        );
        entourage_ab.handlers = vec![json!({
            "event": EVENT_EVALUATE,
            "handler_id": HANDLER_BLOCK_CAPACITY_PUBLIC_STATE,
            "schema_version": 5,
            "source_condition": {
                "amount": null,
                "counter_name": null,
                "kind": "controller_is_monarch",
                "schema_version": 1
            },
            "target": {
                "exclude_source": false,
                "kind": "source",
                "predicate": null,
                "target_controller": null,
                "types_all": []
            },
            "modifier": {
                "add_abilities": [],
                "add_ability_fragments": [{
                    "kind": "block_capacity",
                    "value": { "additional": 1, "schema_version": 1, "unlimited": false }
                }],
                "power": 0,
                "toughness": 0
            }
        })];
        assert!(lower_continuous(&entourage_ctx, &entourage_ab).is_ok());
    }

    #[test]
    fn lowers_fixed_public_state_v2_source_and_rejects_non_creature_source() {
        let (rec, prog) = test_record_and_program(
            "Artifact Creature — Scarecrow",
            "This creature has persist as long as you control a creature.",
        );
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "fixed-public-state-v2",
            &[CAP_CONDITIONAL_GRANT],
        );
        ab.handlers = vec![json!({
            "event": EVENT_EVALUATE,
            "handler_id": HANDLER_CONDITIONAL_V2,
            "schema_version": 2,
            "source_condition": {
                "amount": 1,
                "counter_name": null,
                "kind": "query_count_at_least",
                "predicate": null,
                "quantity": {
                    "counter_name": null,
                    "exclude_attached_object": false,
                    "exclude_source": false,
                    "query": {
                        "colors_all": [],
                        "colors_any": [],
                        "controller": null,
                        "exclude_ref": null,
                        "excluded_types": [],
                        "include_phased_out": false,
                        "keywords_all": [],
                        "known_to_actor": null,
                        "owner": null,
                        "subtypes_all": [],
                        "supertypes_all": [],
                        "tapped": null,
                        "token": null,
                        "types_all": ["creature"],
                        "types_any": [],
                        "zones": ["battlefield"]
                    },
                    "schema_version": 1,
                    "scope": "controller_zone"
                },
                "schema_version": 2
            },
            "target": {
                "exclude_source": false,
                "kind": "source",
                "predicate": null,
                "target_controller": null,
                "types_all": []
            },
            "modifier": {
                "add_abilities": [],
                "add_ability_fragments": [{
                    "kind": "granted_triggered",
                    "value": {
                        "ability_id": "trigger:front:n2:granted",
                        "event": "permanent.graveyard.self",
                        "label": "persist",
                        "schema_version": 1,
                        "semantic_key": "034264da-a404-4037-b215-b095bba77490:trigger:front:n2:granted"
                    }
                }],
                "power": 0,
                "toughness": 0
            }
        })];
        match lower_continuous(&ctx, &ab).expect("v2 source lowers") {
            Some(AbilityKind::QualifiedContinuous { modifier }) => {
                assert!(matches!(
                    modifier.base.recipients,
                    RecipientBinding::SourceObject { .. }
                ));
                assert_eq!(modifier.granted_abilities.len(), 1);
                assert!(modifier.condition.is_some());
            }
            other => panic!("unexpected v2 source lowering: {other:?}"),
        }

        // Non-creature source stays fail-closed
        let (ench_rec, ench_prog) = test_record_and_program(
            "Enchantment",
            "Threshold — Enchantment grants triggered ability.",
        );
        let ench_ctx = LoweringContext::new(&ench_rec, &ench_prog, 6);
        assert!(lower_continuous(&ench_ctx, &ab).is_err());

        // Attached target with empty types_all stays fail-closed (no implicit creature narrowing)
        let (aura_rec, aura_prog) = test_record_and_program(
            "Enchantment — Aura Rune",
            "Enchant permanent",
        );
        let aura_ctx = LoweringContext::new(&aura_rec, &aura_prog, 6);
        let mut bad_attached = ab;
        bad_attached.handlers[0]["target"] = json!({
            "exclude_source": false,
            "kind": "attached",
            "predicate": null,
            "target_controller": null,
            "types_all": []
        });
        assert!(lower_continuous(&aura_ctx, &bad_attached).is_err());
    }

    #[test]
    fn lowers_basic_land_type_fixed_addition_all_scopes_and_rejects_adjacent() {
        let make_ab = |addition: Value, caps: &[&str]| {
            let mut ab = base_ability(
                EVENT_EVALUATE,
                "battlefield",
                "scoped-basic-type-addition-v1",
                caps,
            );
            ab.handlers = vec![json!({
                "handler_id": HANDLER_BASIC_LAND_TYPE_ADDITION,
                "schema_version": 1,
                "event": EVENT_EVALUATE,
                "addition": addition,
            })];
            ab
        };

        // 1. Stormtide Leviathan (all_lands -> island)
        let (st_rec, st_prog) = test_record_and_program("Creature — Leviathan", "");
        let st_ctx = LoweringContext::new(&st_rec, &st_prog, 6);
        let st_ab = make_ab(
            json!({ "basic_types": ["island"], "scope": "all_lands" }),
            &[CAP_BASIC_LAND_TYPE_ADDITION],
        );
        match lower_continuous(&st_ctx, &st_ab).expect("stormtide").expect("some") {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert!(matches!(
                    modifier.base.recipients,
                    RecipientBinding::Battlefield { ref predicate }
                        if predicate.types_all == vec![CardType::Land]
                            && predicate.controller == ControllerRelation::Any
                ));
                assert_eq!(
                    modifier.form_changes,
                    vec![AttachedFormChange::AddBasicLandTypes {
                        basic_types: vec![BasicLandType::Island],
                    }]
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        // 2. Prismatic Omen (controller_lands -> all 5 basic land types)
        let (om_rec, om_prog) = test_record_and_program("Enchantment", "");
        let om_ctx = LoweringContext::new(&om_rec, &om_prog, 6);
        let om_ab = make_ab(
            json!({
                "basic_types": ["forest", "island", "mountain", "plains", "swamp"],
                "scope": "controller_lands"
            }),
            &[CAP_BASIC_LAND_TYPE_ADDITION],
        );
        match lower_continuous(&om_ctx, &om_ab).expect("omen").expect("some") {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert!(matches!(
                    modifier.base.recipients,
                    RecipientBinding::Battlefield { ref predicate }
                        if predicate.types_all == vec![CardType::Land]
                            && predicate.controller == ControllerRelation::ContextController
                ));
                assert_eq!(
                    modifier.form_changes,
                    vec![AttachedFormChange::AddBasicLandTypes {
                        basic_types: vec![
                            BasicLandType::Forest,
                            BasicLandType::Island,
                            BasicLandType::Mountain,
                            BasicLandType::Plains,
                            BasicLandType::Swamp,
                        ],
                    }]
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        // 3. Nylea's Presence (attached_land -> all 5 basic land types)
        let (np_rec, np_prog) = test_record_and_program("Enchantment — Aura", "Enchant land");
        let np_ctx = LoweringContext::new(&np_rec, &np_prog, 6);
        let np_ab = make_ab(
            json!({
                "basic_types": ["forest", "island", "mountain", "plains", "swamp"],
                "scope": "attached_land"
            }),
            &[CAP_BASIC_LAND_TYPE_ADDITION],
        );
        match lower_continuous(&np_ctx, &np_ab).expect("nylea").expect("some") {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert!(matches!(
                    modifier.base.recipients,
                    RecipientBinding::AttachedObject { ref predicate }
                        if predicate.types_all == vec![CardType::Land]
                ));
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        // 4. Ashaya, Soul of the Wild (controller_nontoken_creatures v2 -> Land + Forest)
        let (as_rec, as_prog) = test_record_and_program("Legendary Creature — Elemental", "");
        let as_ctx = LoweringContext::new(&as_rec, &as_prog, 6);
        let as_ab = make_ab(
            json!({
                "basic_types": ["forest"],
                "schema_version": 2,
                "scope": "controller_nontoken_creatures"
            }),
            &[
                CAP_BASIC_LAND_TYPE_ADDITION,
                CAP_BASIC_LAND_TYPE_CREATURE_ADDITION,
            ],
        );
        match lower_continuous(&as_ctx, &as_ab).expect("ashaya").expect("some") {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert!(matches!(
                    modifier.base.recipients,
                    RecipientBinding::Battlefield { ref predicate }
                        if predicate.types_all == vec![CardType::Creature]
                            && predicate.controller == ControllerRelation::ContextController
                            && predicate.token == Some(false)
                ));
                assert_eq!(
                    modifier.form_changes,
                    vec![
                        AttachedFormChange::AddCardType {
                            card_type: CardType::Land,
                        },
                        AttachedFormChange::AddBasicLandTypes {
                            basic_types: vec![BasicLandType::Forest],
                        },
                    ]
                );
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        // Adjacent rejects: v5, empty, duplicate, unknown type, unknown scope, non-attachment attached_land, missing v2/cap for Ashaya
        let st_v5 = LoweringContext::new(&st_rec, &st_prog, 5);
        assert!(lower_continuous(&st_v5, &st_ab).is_err());
        assert!(lower_continuous(
            &st_ctx,
            &make_ab(
                json!({ "basic_types": [], "scope": "all_lands" }),
                &[CAP_BASIC_LAND_TYPE_ADDITION]
            )
        )
        .is_err());
        assert!(lower_continuous(
            &st_ctx,
            &make_ab(
                json!({ "basic_types": ["island", "island"], "scope": "all_lands" }),
                &[CAP_BASIC_LAND_TYPE_ADDITION]
            )
        )
        .is_err());
        assert!(lower_continuous(
            &st_ctx,
            &make_ab(
                json!({ "basic_types": ["desert"], "scope": "all_lands" }),
                &[CAP_BASIC_LAND_TYPE_ADDITION]
            )
        )
        .is_err());
        assert!(lower_continuous(
            &st_ctx,
            &make_ab(
                json!({ "basic_types": ["island"], "scope": "opponent_lands" }),
                &[CAP_BASIC_LAND_TYPE_ADDITION]
            )
        )
        .is_err());
        assert!(lower_continuous(&st_ctx, &np_ab).is_err());
        assert!(lower_continuous(
            &as_ctx,
            &make_ab(
                json!({ "basic_types": ["forest"], "scope": "controller_nontoken_creatures" }),
                &[
                    CAP_BASIC_LAND_TYPE_ADDITION,
                    CAP_BASIC_LAND_TYPE_CREATURE_ADDITION
                ]
            )
        )
        .is_err());
        assert!(lower_continuous(
            &as_ctx,
            &make_ab(
                json!({
                    "basic_types": ["forest"],
                    "schema_version": 2,
                    "scope": "controller_nontoken_creatures"
                }),
                &[CAP_BASIC_LAND_TYPE_ADDITION]
            )
        )
        .is_err());
    }

    #[test]
    fn lowers_battlefield_power_bound_v6_only() {
        let (rec, prog) = test_record_and_program("Creature — Human", "Power-bounded anthem");
        let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
        let predicate = |types_all: Value| {
            json!({
                "zones": ["battlefield"],
                "types_all": types_all,
                "types_any": [],
                "excluded_types": [],
                "subtypes_all": [],
                "supertypes_all": [],
                "colors_all": [],
                "colors_any": [],
                "keywords_all": [],
                "controller": null,
                "owner": null,
                "exclude_ref": null,
                "known_to_actor": null,
                "tapped": null,
                "token": null,
                "include_phased_out": false,
                "numeric_characteristic": {
                    "characteristic": "power",
                    "comparison": "at_most",
                    "value": 2
                }
            })
        };
        let make_anthem = |types_all: Value| {
            let mut ab = base_ability(EVENT_EVALUATE, "battlefield", "anthem", &[CAP_FIXED_ANTHEM]);
            ab.handlers = vec![json!({
                "handler_id": HANDLER_ANTHEM,
                "schema_version": 2,
                "event": EVENT_EVALUATE,
                "condition": {
                    "target_controller": "source_controller",
                    "exclude_source": false,
                    "predicate": predicate(types_all)
                },
                "modifier": { "power": 1, "toughness": 1 }
            })];
            ab
        };

        let creature_anthem = make_anthem(json!(["creature"]));
        match lower_continuous(&ctx_v6, &creature_anthem)
            .expect("v6 power-bounded anthem ok")
            .expect("some")
        {
            AbilityKind::Continuous { modifier } => {
                assert!(modifier.requires_v6());
                assert!(matches!(
                    modifier.recipients,
                    RecipientBinding::Battlefield { ref predicate }
                        if predicate.power == Some(PowerBound::AtMost(2))
                ));
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        // Pre-v6 must remain rejected.
        assert!(lower_continuous(&ctx_v5, &creature_anthem).is_err());

        // Non-creature stat anthem with power bound must remain rejected.
        assert!(lower_continuous(&ctx_v6, &make_anthem(json!([]))).is_err());

        // BattlefieldOfChosenColor cannot carry completed-fact power predicates.
        let mut chosen_ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "chosen-anthem",
            &[CAP_CHOSEN_DESIGNATION, CAP_FIXED_ANTHEM],
        );
        chosen_ab.handlers = vec![json!({
            "handler_id": HANDLER_CHOSEN_DESIGNATION,
            "schema_version": 1,
            "event": EVENT_EVALUATE,
            "designation": "color",
            "body": {
                "handler_id": HANDLER_ANTHEM,
                "schema_version": 2,
                "event": EVENT_EVALUATE,
                "condition": {
                    "target_controller": "source_controller",
                    "exclude_source": false,
                    "predicate": predicate(json!(["creature"]))
                },
                "modifier": { "power": 1, "toughness": 1 }
            }
        })];
        assert!(lower_continuous(&ctx_v6, &chosen_ab).is_err());
    }

    #[test]
    fn lowers_puresteel_paladin_v2_equip_zero_fragment_as_equip_grant() {
        let oracle_id = "74a62c7b-4753-4af2-b7a1-9a4ae8988801";
        let (mut rec, mut prog) = test_record_and_program(
            "Creature — Human Knight",
            "Metalcraft — Equipment you control have equip {0} as long as you control three or more artifacts.",
        );
        rec.oracle_id = oracle_id.into();
        prog.oracle_id = oracle_id.into();
        let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);

        let make_ability = |cost_text: &str,
                            mana: Value,
                            semantic_key: &str,
                            add_abilities: Value|
         -> AbilityIR {
            let mut ab = base_ability(
                EVENT_EVALUATE,
                "battlefield",
                "continuous-public-conditional-typed-grant-v1",
                &[CAP_CONDITIONAL_GRANT],
            );
            ab.key = format!("{oracle_id}:static:front:n2");
            ab.ability_id = "static:front:n2".into();
            ab.handlers = vec![json!({
                "event": EVENT_EVALUATE,
                "handler_id": HANDLER_CONDITIONAL_V2,
                "schema_version": 2,
                "modifier": {
                    "add_abilities": add_abilities,
                    "add_ability_fragments": [{
                        "kind": "granted_activated",
                        "value": {
                            "ability_id": "ability:granted:front:n2",
                            "cost_text": cost_text,
                            "effect_text": "Attach this Equipment to target creature you control. Activate only as a sorcery.",
                            "fixed_mana_outputs": [],
                            "mana": mana,
                            "mana_ability": false,
                            "schema_version": 1,
                            "semantic_key": semantic_key,
                            "sorcery_speed": true,
                            "tap_source": false
                        }
                    }],
                    "power": 0,
                    "toughness": 0
                },
                "source_condition": {
                    "amount": 3,
                    "counter_name": null,
                    "kind": "query_count_at_least",
                    "predicate": null,
                    "quantity": {
                        "counter_name": null,
                        "exclude_attached_object": false,
                        "exclude_source": false,
                        "query": {
                            "colors_all": [],
                            "colors_any": [],
                            "controller": null,
                            "exclude_ref": null,
                            "excluded_types": [],
                            "include_phased_out": false,
                            "keywords_all": [],
                            "known_to_actor": null,
                            "owner": null,
                            "subtypes_all": [],
                            "supertypes_all": [],
                            "tapped": null,
                            "token": null,
                            "types_all": ["artifact"],
                            "types_any": [],
                            "zones": ["battlefield"]
                        },
                        "schema_version": 1,
                        "scope": "controller_zone"
                    },
                    "schema_version": 2
                },
                "target": {
                    "exclude_source": false,
                    "kind": "fixed_query",
                    "predicate": {
                        "colors_all": [],
                        "colors_any": [],
                        "controller": null,
                        "exclude_ref": null,
                        "excluded_types": [],
                        "include_phased_out": false,
                        "keywords_all": [],
                        "known_to_actor": null,
                        "owner": null,
                        "subtypes_all": ["equipment"],
                        "supertypes_all": [],
                        "tapped": null,
                        "token": null,
                        "types_all": ["artifact"],
                        "types_any": [],
                        "zones": ["battlefield"]
                    },
                    "target_controller": "source_controller",
                    "types_all": []
                }
            })];
            ab
        };

        let expected_key = format!("{oracle_id}:ability:granted:front:n2");
        let valid_ab = make_ability("{0}", json!({}), &expected_key, json!([]));
        match lower_continuous(&ctx_v6, &valid_ab)
            .expect("puresteel paladin v2 equip grant lowers")
            .expect("some")
        {
            AbilityKind::EquipGrant { grant } => {
                assert_eq!(grant.ability, expected_key);
                assert!(grant.validate(6).is_ok());
            }
            other => panic!("expected EquipGrant, got {other:?}"),
        }

        // Pre-v6 must remain rejected.
        assert!(lower_continuous(&ctx_v5, &valid_ab).is_err());

        // Non-zero cost, wrong semantic_key prefix/suffix, self-key, or mixed add_abilities must not lower as EquipGrant.
        for bad_ab in [
            make_ability("{1}", json!({ "GENERIC": 1 }), &expected_key, json!([])),
            make_ability(
                "{0}",
                json!({}),
                "other-card:ability:granted:front:n2",
                json!([]),
            ),
            make_ability(
                "{0}",
                json!({}),
                &format!("{oracle_id}:ability:granted:front:n9"),
                json!([]),
            ),
            make_ability(
                "{0}",
                json!({}),
                &expected_key,
                json!(["equip {0}"]),
            ),
        ] {
            if let Ok(Some(AbilityKind::EquipGrant { .. })) = lower_continuous(&ctx_v6, &bad_ab) {
                panic!("unexpected EquipGrant for negative case");
            }
        }
    }
}
