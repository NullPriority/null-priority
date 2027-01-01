//! Mana spend restrictions, fixed modes, self-damage mana, chosen color, and public quantity mana.

mod board;
pub(crate) mod conditions;
pub(crate) mod conditions_mana_conditions;
pub(crate) mod non_tap;
pub mod non_tap_mana_tap_free;
pub(crate) mod scalar;

use serde_json::{Map, Value, json};
use crate::lowering::context::{LoweringContext, LoweringError, LoweringResult, card_type_from_name, exact_bool, exact_str, exact_u32, is_version_one};
use crate::lowering::costs::checked_mana_vector;
use crate::lowering::input::AbilityIR;
use crate::lowering::predicates::lower_object_predicate_ext;
use crate::lowering::quantities::{lower_counter_kind, lower_public_query};
use _np_rules_native::game::artifacts::action_targets::AffectedSpellController;
use _np_rules_native::game::artifacts::activation::{ManaBundle, ManaColorDomain, ManaOutput, ManaSpendRestriction, checked_mana_bundle_sum};
use _np_rules_native::game::artifacts::mana_combination::infer_combination_output;
use _np_rules_native::game::artifacts::cost::ObjectCost;
use _np_rules_native::game::artifacts::selected_cost::{SelectedOperation, SourceRelation};
use _np_rules_native::game::artifacts::{
    AbilityKind, ActivationAbilityScope, ActivationCostModifier, ActivationSubjectRelation,
    ActivationTargetCondition, ActivationTargetRelation, CardType, ControllerRelation,
    CounterKind, ManaColor, ManaCost,
};
use _np_rules_native::game::state::Zone;

use super::catalog::{CHOSEN_COLOR, CHOSEN_COLOR_CAPABILITY, COLOR_KEYS, CONTROLLED_CREATURE_THRESHOLD_CAPABILITY, CONTROLLED_LAND_SUBTYPE_PAIR_CAPABILITY, FIXED, FIXED_MANA_OUTPUT_CAPABILITY, FIXED_MANA_RESULT_CAPABILITY, FIXED_RESULT, IDENTITY, PUBLIC_QUANTITY, PUBLIC_QUANTITY_MANA_CAPABILITY, RESTRICTED_MANA_CAPABILITY, SourceMeta, handler_id, mana_cost_to_json, mana_is_nonzero, parse_color_bundle, parse_handler_envelope};
use super::selected_costs::{expected_compact_choice, lower_single_selected_choice};

pub(super) fn parse_source_bound_spend_restriction(
    schema_version: u16,
    ability: &AbilityIR,
    meta: &SourceMeta,
    raw: &Value,
) -> LoweringResult<Option<ManaSpendRestriction>> {
    let Some((_, sentence)) = meta.effect_text.split_once(". ") else {
        return Ok(None);
    };
    let restriction = match (raw.as_str(), sentence) {
        (Some("turn_face_up_only"),
            "Spend this mana only to turn permanents face up.")
            if meta.effect_text.starts_with("Add two mana of any one color. ") =>
            ManaSpendRestriction::FaceUpPermanent,
        (Some("face_down_or_turn_creature_up"),
            "Spend this mana only to cast face-down spells or to turn creatures face up.")
            if meta.effect_text.starts_with("Add {R}{G}. ") =>
            ManaSpendRestriction::FaceDownCastOrCreatureFaceUp,
        (Some("equipment_spell_or_equip"),
            "Spend this mana only to cast an Equipment spell or activate an equip ability.")
            if meta.effect_text.starts_with("Add {R}. ") =>
            ManaSpendRestriction::EquipmentSpellOrEquip,
        (Some("colorless_eldrazi_spell_or_ability"),
            "Spend this mana only to cast colorless Eldrazi spells or activate abilities of colorless Eldrazi.")
            if meta.effect_text.starts_with("Add {C}{C}. ") =>
            ManaSpendRestriction::ColorlessEldraziSpellOrAbility,
        (Some("spell_five_or_x"),
            "Spend this mana only to cast spells with mana value 5 or greater or spells with {X} in their mana costs.")
            if meta.effect_text.starts_with("Add {G}{U}. ") =>
            ManaSpendRestriction::SpellManaValueAtLeastFiveOrPrintedX,
        (Some("legendary_spell_uncounterable"),
            "Spend this mana only to cast a legendary spell, and that spell can't be countered.")
            if meta.effect_text.starts_with("Add one mana of any color. ") =>
            ManaSpendRestriction::LegendarySpellUncounterable,
        (Some("mana-restriction-v1|spell.supertypes_any=legendary"),
            "Spend this mana only to cast a legendary spell."
            | "Spend this mana only to cast legendary spells.") => ManaSpendRestriction::LegendarySpell,
        (Some("mana-restriction-v1|spell.types_none=creature"),
            "Spend this mana only to cast a noncreature spell."
            | "Spend this mana only to cast noncreature spells.") =>
            ManaSpendRestriction::SpellTypesNone(vec![CardType::Creature]),
        (Some("colorless_spell_only"),
            "Spend this mana only to cast colorless spells."
            | "Spend this mana only to cast colorless spells. Activate only if you control seven or more lands.") =>
            ManaSpendRestriction::ColorlessSpell,
        (Some("colorless_spell_or_ability"),
            "Spend this mana only to cast a colorless spell or to activate an ability.") =>
            ManaSpendRestriction::AnyOf(vec![ManaSpendRestriction::ColorlessSpell, ManaSpendRestriction::AbilityAny]),
        (Some("graveyard_spell_only"),
            "Spend this mana only to cast a spell from your graveyard.") =>
            ManaSpendRestriction::SpellFromZone(Zone::Graveyard),
        (Some("devoid_spell_only"),
            "Spend this mana only to cast a spell with devoid.") => ManaSpendRestriction::DevoidSpell,
        (Some("nonhand_spell_only"),
            "Spend this mana only to cast a spell from anywhere other than your hand.") =>
            ManaSpendRestriction::SpellNotFromHand,
        (Some("nonowned_spell_only"),
            "Spend this mana only to cast spells you don't own.") => ManaSpendRestriction::SpellOwnedByAnother,
        (Some("prohibit_spell_from_hand"),
            "This mana can't be spent to cast spells from your hand.") => ManaSpendRestriction::ProhibitSpellFromHand,
        (Some("instant_sorcery_or_kicked"),
            "Spend this mana only to cast an instant or sorcery spell or a kicked spell.") =>
            ManaSpendRestriction::AnyOf(vec![
                ManaSpendRestriction::SpellTypesAny(vec![CardType::Instant, CardType::Sorcery]),
                ManaSpendRestriction::KickedSpellOnly,
            ]),
        (Some(raw), sentence) => {
            let Some(subtype) = raw.strip_prefix("mana-restriction-v1|spell.creature_subtypes_any=") else {
                return Ok(None);
            };
            let printed = sentence.strip_prefix("Spend this mana only to cast ")
                .and_then(|s| s.strip_prefix("a ").or_else(|| s.strip_prefix("an ")).or(Some(s)))
                .and_then(|s| s.strip_suffix(" creature spell.").or_else(|| s.strip_suffix(" creature spells.")));
            if !printed.is_some_and(|name| name.eq_ignore_ascii_case(subtype)) {
                return Err(LoweringError::native("restricted creature spell subtype disagrees with its source"));
            }
            let restriction = ManaSpendRestriction::CreatureSpellSubtype(subtype.to_owned());
            restriction.validate().map_err(LoweringError::native)?;
            restriction
        }
        _ => return Ok(None),
    };
    let counter_total_restriction = matches!(restriction, ManaSpendRestriction::SpellTypesNone(_))
        && ability.has_capability(PUBLIC_QUANTITY_MANA_CAPABILITY)
        && ability.has_capability("quantity_expression.public_counter_total");
    if schema_version < 6
        || !(ability.has_capability(RESTRICTED_MANA_CAPABILITY) || counter_total_restriction)
    {
        return Err(LoweringError::native("source-bound spell spending lacks its restricted output authority"));
    }
    Ok(Some(restriction))
}

pub(super) fn is_life_paid_graveyard_mana(meta: &SourceMeta, cost: &_np_rules_native::game::artifacts::ActivationCost) -> bool {
    meta.cost_text == "Pay 1 life"
        && meta.effect_text == "Add {C}. Spend this mana only to cast a spell from your graveyard."
        && !mana_is_nonzero(cost.mana) && cost.life_payment == 1
        && !cost.tap_source && !cost.untap_source && !cost.sacrifice_source
        && !cost.discard_source && !cost.exile_source && cost.energy_payment == 0
        && cost.loyalty_delta.is_none() && cost.crew_power.is_none()
        && cost.selected_cost.is_none() && cost.station.is_none()
}

const SPEND_RULE_V4: &str = "ability.activated.mana.spend-rule.v4";
pub(super) const SELECTED_COST_V3: &str = "ability.activated.mana.selected-cost.v3";
pub(super) const STORAGE_SPLIT: &str = "ability.activated.mana.storage-split.v1";
pub(super) const STORAGE_SPLIT_CAPABILITY: &str = "mana.activated.storage_split";
pub(super) const ANNOUNCED_NAMED_COUNTER_CAPABILITY: &str =
    "activation.source_counter_removal.announced_named";
pub(super) const CHARGE_COUNTER_BONUS_CAPABILITY: &str = "mana.activated.charge_counter_bonus";
pub(super) const TYPED_SPEND_RULES_CAPABILITY: &str = "mana.activated.typed_spend_rules";
pub(super) const CHOSEN_MONOCOLORED_SPELL_CAPABILITY: &str = "mana.spend.chosen_monocolored_spell";
pub(super) const CHOSEN_MONOCOLORED_SPELL_RESTRICTION: &str =
    "mana-spend-rule-v2|chosen_monocolored_spell";
const CHOSEN_COLOR_OUTPUT_KEYS: &[&str] = &[
    "amount",
    "fixed_alternative",
    "kind",
    "restriction",
    "schema_version",
];

/// Parse a `storage_split:<colors>` descriptor tag into a sorted `ManaColorDomain::FixedColors`.
///
/// Accepts strictly non-empty, duplicate-free subsets of `WUBRG` (no colorless `C`).
pub(super) fn parse_storage_split_domain(raw: &str) -> LoweringResult<ManaColorDomain> {
    let symbols = raw.strip_prefix("storage_split:").ok_or_else(|| {
        LoweringError::native(format!(
            "storage split output `{raw}` must start with `storage_split:`"
        ))
    })?;
    if symbols.is_empty() || !symbols.is_ascii() {
        return Err(LoweringError::native(format!(
            "storage split output `{raw}` has an empty or non-ASCII color list"
        )));
    }
    let mut seen = [false; 5];
    for ch in symbols.bytes() {
        let idx = match ch {
            b'W' => 0,
            b'U' => 1,
            b'B' => 2,
            b'R' => 3,
            b'G' => 4,
            _ => {
                return Err(LoweringError::native(format!(
                    "storage split output `{raw}` contains unsupported color symbol `{}`",
                    ch as char
                )));
            }
        };
        if seen[idx] {
            return Err(LoweringError::native(format!(
                "storage split output `{raw}` contains duplicate color symbol `{}`",
                ch as char
            )));
        }
        seen[idx] = true;
    }
    let colors: Vec<ManaColor> = ManaColor::ALL[..5]
        .iter()
        .copied()
        .enumerate()
        .filter_map(|(idx, color)| seen[idx].then_some(color))
        .collect();
    let domain = ManaColorDomain::FixedColors(colors);
    domain.validate().map_err(LoweringError::native)?;
    Ok(domain)
}

/// Returns true when `raw` is a `storage_split:` activated mana catalog entry with a
/// schema-v3 announced named counter removal cost.
pub(super) fn is_storage_split_mana_entry(raw: &Map<String, Value>) -> bool {
    raw.get("dynamic_mana_output")
        .and_then(Value::as_str)
        .is_some_and(|s| s.starts_with("storage_split:"))
        && raw
            .get("source_counter_removal_cost")
            .and_then(Value::as_object)
            .is_some_and(|cost| {
                cost.len() == 3
                    && cost.get("schema_version").and_then(Value::as_u64) == Some(3)
                    && cost.get("amount").and_then(Value::as_u64) == Some(0)
                    && cost.contains_key("counter_name")
            })
}

pub(super) fn has_printed_dragon_storage_restriction(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String,Value>,
    meta: &SourceMeta,
) -> bool {
    let printed = ctx.face.map(|face| face.oracle_text.as_str())
        .filter(|text| !text.is_empty()).unwrap_or(ctx.record.oracle_text.as_str());
    ctx.schema_version >= 6
        && ability.has_capability(STORAGE_SPLIT_CAPABILITY)
        && ability.has_capability(ANNOUNCED_NAMED_COUNTER_CAPABILITY)
        && is_storage_split_mana_entry(raw)
        && raw["dynamic_mana_output"] == "storage_split:WUBRG"
        && raw["source_counter_removal_cost"]["counter_name"] == "storage"
        && raw["mana_spend_restriction"] == "mana-restriction-v1|ability.subtypes_any=dragon|spell.subtypes_any=dragon"
        && meta.cost_text == "{T}, Remove X storage counters from this land"
        && meta.effect_text == "Add X mana in any combination of colors. Spend this mana only to cast Dragon spells or activate abilities of Dragons."
        && printed.lines().nth(meta.line_index as usize).and_then(|line| line.split_once(':'))
            .is_some_and(|(cost,effect)| cost.trim() == meta.cost_text && effect.trim() == meta.effect_text)
}

/// Lower `ability.activated.mana.storage-split.v1` into `ManaOutput::StorageSplit`.
///
/// Covers:
/// - Two-color and five-color storage lands (`base_amount: 0`, removes `X` storage counters,
///   adds `X` mana in any combination of the domain colors).
/// - Single-color mana batteries (`base_amount: 1`, requires `mana.activated.charge_counter_bonus`,
///   removes any number of charge counters, adds `1 + X` mana of the single color).
pub(super) fn lower_storage_split_mana(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    descriptor: &Value,
    raw: &Map<String, Value>,
    meta: &SourceMeta,
    mana: ManaCost,
) -> LoweringResult<ManaOutput> {
    if ctx.schema_version < 6
        || !ability.has_capability(STORAGE_SPLIT_CAPABILITY)
        || !ability.has_capability(ANNOUNCED_NAMED_COUNTER_CAPABILITY)
    {
        return Err(LoweringError::native(
            "storage split mana requires schema-v6 storage_split and announced_named capabilities",
        ));
    }
    if handler_id(descriptor) != Some(STORAGE_SPLIT)
        || descriptor.get("schema_version").and_then(Value::as_u64) != Some(1)
        || descriptor.get("event").and_then(Value::as_str) != Some("activate")
    {
        return Err(LoweringError::native(
            "storage split mana requires ability.activated.mana.storage-split.v1 schema v1",
        ));
    }
    let spec = descriptor
        .get("ability")
        .and_then(Value::as_object)
        .ok_or_else(|| {
            LoweringError::native("storage split mana descriptor missing ability object")
        })?;
    let raw_output = raw
        .get("dynamic_mana_output")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("storage split mana missing dynamic_mana_output"))?;
    let domain = parse_storage_split_domain(raw_output)?;

    let counter_cost = raw
        .get("source_counter_removal_cost")
        .and_then(Value::as_object)
        .ok_or_else(|| {
            LoweringError::native("storage split mana missing source_counter_removal_cost")
        })?;
    if counter_cost.len() != 3
        || counter_cost.get("schema_version").and_then(Value::as_u64) != Some(3)
        || counter_cost.get("amount").and_then(Value::as_u64) != Some(0)
    {
        return Err(LoweringError::native(
            "storage split mana requires schema-v3 announced counter removal cost with amount 0",
        ));
    }
    let counter_name = exact_str(
        counter_cost.get("counter_name").unwrap_or(&Value::Null),
        "source counter_name",
    )?;
    let counter = lower_counter_kind(counter_name, ctx.schema_version)?;
    if !matches!(counter, CounterKind::Storage | CounterKind::Charge) {
        return Err(LoweringError::native(format!(
            "storage split mana supports only storage or charge counters, got {counter_name:?}"
        )));
    }

    let spec_mana = spec
        .get("mana")
        .ok_or_else(|| LoweringError::native("storage split mana descriptor missing mana"))?;
    let spec_mana_cost = checked_mana_vector(spec_mana, true, "storage split mana")?;
    let empty_array = json!([]);
    if spec.get("ability_id").and_then(Value::as_str) != Some(meta.ability_id.as_str())
        || spec.get("line_index").and_then(Value::as_u64) != Some(u64::from(meta.line_index))
        || spec.get("oracle_line").and_then(Value::as_str) != Some(meta.oracle_line.as_str())
        || spec.get("cost_text").and_then(Value::as_str) != Some(meta.cost_text.as_str())
        || spec.get("effect_text").and_then(Value::as_str) != Some(meta.effect_text.as_str())
        || spec.get("dynamic_mana_output") != raw.get("dynamic_mana_output")
        || spec.get("source_counter_removal_cost") != raw.get("source_counter_removal_cost")
        || spec_mana_cost != mana
        || spec.get("tap_source") != raw.get("tap_source")
        || spec.get("sacrifice_source") != raw.get("sacrifice_source")
        || spec.get("life_payment") != raw.get("life_payment")
        || spec.get("mana_spend_restriction").unwrap_or(&Value::Null)
            != raw.get("mana_spend_restriction").unwrap_or(&Value::Null)
        || raw.get("fixed_mana_outputs").unwrap_or(&empty_array) != &empty_array
        || raw.get("color_set_mana_output").unwrap_or(&Value::Null) != &Value::Null
    {
        return Err(LoweringError::native(
            "storage split mana descriptor and activation catalog disagree",
        ));
    }

    if let Some(restriction) = raw.get("mana_spend_restriction").filter(|v| !v.is_null()) {
        parse_mana_spend_restriction(
            ctx.schema_version,
            restriction,
            true,
            ability.has_capability(RESTRICTED_MANA_CAPABILITY)
                || has_printed_dragon_storage_restriction(ctx, ability, raw, meta),
        )?;
    }

    let color_count = match &domain {
        ManaColorDomain::FixedColors(colors) => colors.len(),
        _ => 0,
    };
    let base_amount = if color_count == 1 {
        if !ability.has_capability(CHARGE_COUNTER_BONUS_CAPABILITY)
            || counter != CounterKind::Charge
        {
            return Err(LoweringError::native(
                "single-color storage split requires charge_counter_bonus capability and charge counters",
            ));
        }
        1
    } else {
        0
    };

    let output = ManaOutput::StorageSplit {
        domain,
        counter,
        base_amount,
    };
    output.validate().map_err(LoweringError::native)?;
    Ok(output)
}

const SELECTED_COST_V3_REQUIRED_KEYS: &[&str] = &[
    "ability_id",
    "choices",
    "cost_text",
    "effect_text",
    "life_payment",
    "line_index",
    "mana_cost",
    "modes",
    "oracle_line",
    "sacrifice_source",
    "tap_source",
];

fn parse_card_types_csv(raw: &str, types_csv: &str) -> LoweringResult<Vec<CardType>> {
    if types_csv.is_empty() || types_csv.contains('|') {
        return Err(LoweringError::native(format!(
            "mana spend restriction `{raw}` contains unsupported or composite clauses"
        )));
    }
    let mut types = Vec::new();
    for part in types_csv.split(',') {
        let name = part.trim().to_ascii_lowercase();
        let card_type = card_type_from_name(&name).ok_or_else(|| {
            LoweringError::native(format!(
                "mana spend restriction `{raw}` has unsupported card type `{part}`"
            ))
        })?;
        if !types.contains(&card_type) {
            types.push(card_type);
        }
    }
    if types.is_empty() {
        return Err(LoweringError::native(format!(
            "mana spend restriction `{raw}` is not supported"
        )));
    }
    Ok(types)
}

fn parse_single_mana_spend_clause(raw: &str, clause: &str) -> LoweringResult<ManaSpendRestriction> {
    if clause == "ability.any=*" {
        return Ok(ManaSpendRestriction::AbilityAny);
    }
    if let Some(types_csv) = clause.strip_prefix("ability.types_any=") {
        return Ok(ManaSpendRestriction::AbilityTypesAny(parse_card_types_csv(
            raw, types_csv,
        )?));
    }
    if let Some(types_csv) = clause.strip_prefix("spell.types_any=") {
        return Ok(ManaSpendRestriction::SpellTypesAny(parse_card_types_csv(
            raw, types_csv,
        )?));
    }
    if let Some(subtypes_csv) = clause.strip_prefix("spell.planeswalker_subtypes_any=") {
        return Ok(ManaSpendRestriction::PlaneswalkerSpellSubtypesAny(parse_subtypes_csv(raw, subtypes_csv)?));
    }
    if let Some(subtypes_csv) = clause.strip_prefix("spell.subtypes_any=") {
        return Ok(ManaSpendRestriction::SpellSubtypesAny(parse_subtypes_csv(
            raw,
            subtypes_csv,
        )?));
    }
    if let Some(subtypes_csv) = clause.strip_prefix("ability.subtypes_any=") {
        return Ok(ManaSpendRestriction::AbilitySubtypesAny(parse_subtypes_csv(
            raw,
            subtypes_csv,
        )?));
    }
    Err(LoweringError::native(format!(
        "mana spend restriction `{raw}` is not supported"
    )))
}

fn parse_subtypes_csv(raw: &str, subtypes_csv: &str) -> LoweringResult<Vec<String>> {
    if subtypes_csv.is_empty() || subtypes_csv.contains('|') {
        return Err(LoweringError::native(format!(
            "mana spend restriction `{raw}` contains unsupported or composite clauses"
        )));
    }
    let mut subtypes = Vec::new();
    for part in subtypes_csv.split(',') {
        let name = part.trim().to_ascii_lowercase();
        if name.is_empty() || !name.is_ascii() {
            return Err(LoweringError::native(format!(
                "mana spend restriction `{raw}` has unsupported subtype `{part}`"
            )));
        }
        if !subtypes.contains(&name) {
            subtypes.push(name);
        }
    }
    if subtypes.is_empty() {
        return Err(LoweringError::native(format!(
            "mana spend restriction `{raw}` is not supported"
        )));
    }
    Ok(subtypes)
}

pub(super) fn has_mana_spend_restriction_proof(
    schema_version: u16,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
) -> bool {
    if ability.has_capability(RESTRICTED_MANA_CAPABILITY) {
        return true;
    }
    if schema_version < 6 {
        return false;
    }
    raw.get("dynamic_mana_output")
        .and_then(Value::as_object)
        .is_some_and(|obj| {
            obj.get("kind").and_then(Value::as_str) == Some("public_quantity_mana")
        })
        && ability.has_capability(PUBLIC_QUANTITY_MANA_CAPABILITY)
}

pub(super) fn parse_mana_spend_restriction(
    schema_version: u16,
    value: &Value,
    mana_ability: bool,
    has_capability: bool,
) -> LoweringResult<ManaSpendRestriction> {
    if schema_version < 4 || !mana_ability || !has_capability {
        return Err(LoweringError::native(
            "mana restriction lacks its exact V4 creature-only producer proof",
        ));
    }
    let raw = value
        .as_str()
        .ok_or_else(|| LoweringError::native("mana spend restriction must be a string"))?;
    if raw == "creature_spell_only" {
        return Ok(ManaSpendRestriction::CreatureSpellOnly);
    }
    if schema_version < 6 {
        return Err(LoweringError::native(
            "mana restriction lacks its exact V4 creature-only producer proof",
        ));
    }
    match raw {
        "nonartifact_spell_prohibited" => Ok(ManaSpendRestriction::NonartifactSpellProhibited),
        "mana-restriction-v1|spell.types_none=creature" =>
            Ok(ManaSpendRestriction::SpellTypesNone(vec![CardType::Creature])),
        "creature_four_or_x" => Ok(ManaSpendRestriction::CreatureSpellManaValueAtLeastFourOrPrintedX),
        "commander_spell_only" => Ok(ManaSpendRestriction::OwnCommanderSpell),
        "kicked_spell_only" => Ok(ManaSpendRestriction::KickedSpellOnly),
        "artifact_spell_only" => Ok(ManaSpendRestriction::SpellTypesAny(vec![
            CardType::Artifact,
        ])),
        "artifact_spell_or_ability" => Ok(ManaSpendRestriction::AnyOf(vec![
            ManaSpendRestriction::SpellTypesAny(vec![CardType::Artifact]),
            ManaSpendRestriction::AbilityTypesAny(vec![CardType::Artifact]),
        ])),
        _ => {
            if let Some(clause) = raw.strip_prefix("mana-restriction-v1|") {
                if clause.is_empty() {
                    return Err(LoweringError::native(format!(
                        "mana spend restriction `{raw}` is not supported"
                    )));
                }
                let mut branches = Vec::new();
                for part in clause.split('|') {
                    let parsed = parse_single_mana_spend_clause(raw, part)?;
                    if branches.contains(&parsed) {
                        return Err(LoweringError::native(format!(
                            "mana spend restriction `{raw}` contains duplicate alternatives"
                        )));
                    }
                    branches.push(parsed);
                }
                return match branches.len() {
                    1 => Ok(branches.pop().expect("single branch")),
                    _ => Ok(ManaSpendRestriction::AnyOf(branches)),
                };
            }
            Err(LoweringError::native(format!(
                "mana spend restriction `{raw}` is not supported"
            )))
        }
    }
}

pub(super) fn lower_fixed_modes(modes: &Value) -> LoweringResult<ManaOutput> {
    let list = modes
        .as_array()
        .ok_or_else(|| LoweringError::native("fixed mana provider has no declared output modes"))?;
    if list.is_empty() {
        return Err(LoweringError::native(
            "fixed mana provider has no declared output modes",
        ));
    }
    let mut bundles: Vec<ManaBundle> = Vec::with_capacity(list.len());
    for mode in list {
        let obj = mode.as_object().ok_or_else(|| {
            LoweringError::native("a mana mode carries an unported restriction or result")
        })?;
        if obj.len() != 1 || !obj.contains_key("bundle") {
            return Err(LoweringError::native(
                "a mana mode carries an unported restriction or result",
            ));
        }
        let bundle = parse_color_bundle(&obj["bundle"])?;
        if !bundle.iter().any(|&q| q > 0) || bundles.contains(&bundle) {
            return Err(LoweringError::native(
                "fixed mana modes must be positive and distinct",
            ));
        }
        bundles.push(bundle);
    }
    if bundles.len() == 1 {
        return Ok(ManaOutput::FixedBundle(bundles[0]));
    }
    let single_slot_amount = |bundle: &ManaBundle| -> Option<u32> {
        let mut nonzero = bundle.iter().copied().filter(|&q| q > 0);
        let amount = nonzero.next()?;
        if nonzero.next().is_some() {
            return None;
        }
        Some(amount)
    };
    if let Some(first_amount) = single_slot_amount(&bundles[0]) {
        if bundles
            .iter()
            .all(|bundle| single_slot_amount(bundle) == Some(first_amount))
        {
            let colors: Vec<ManaColor> = ManaColor::ALL
                .into_iter()
                .filter(|color| bundles.iter().any(|bundle| bundle[color.index()] > 0))
                .collect();
            if colors.len() != bundles.len() {
                return Err(LoweringError::native(
                    "alternative multi-unit bundles require a different funding closure",
                ));
            }
            return if first_amount == 1 {
                Ok(ManaOutput::OneFrom(ManaColorDomain::FixedColors(colors)))
            } else {
                Ok(ManaOutput::MultipleOfOneColor {
                    amount: first_amount,
                    domain: ManaColorDomain::FixedColors(colors),
                })
            };
        }
    }
    if let Some((amount, domain, distinct_colors)) = infer_combination_output(&bundles) {
        return Ok(ManaOutput::Combination {
            amount,
            domain,
            distinct_colors,
        });
    }
    Err(LoweringError::native(
        "alternative multi-unit bundles require a different funding closure",
    ))
}

fn mana_self_damage_result(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    descriptor: &Value,
    raw: &Map<String, Value>,
    meta: &SourceMeta,
    mana: ManaCost,
) -> LoweringResult<(ManaOutput, u32)> {
    if ctx.schema_version < 6
        || !ability.has_capability(FIXED_MANA_RESULT_CAPABILITY)
        || !ability.has_capability(FIXED_MANA_OUTPUT_CAPABILITY)
    {
        return Err(LoweringError::native(
            "mana self-damage requires schema-v6 fixed-result v2 authority",
        ));
    }
    let spec = parse_handler_envelope(descriptor, FIXED_RESULT, 2, None, "mana self-damage")?;
    let result = spec
        .get("result")
        .and_then(Value::as_object)
        .ok_or_else(|| {
            LoweringError::native(
                "fixed mana result is outside the admitted damage_controller shape",
            )
        })?;
    if !is_version_one(result.get("schema_version").unwrap_or(&Value::Null))
        || result.get("kind").and_then(Value::as_str) != Some("damage_controller")
    {
        return Err(LoweringError::native(
            "fixed mana result is outside the admitted damage_controller shape",
        ));
    }
    let amount = exact_u32(
        result.get("amount").unwrap_or(&Value::Null),
        "mana self-damage amount",
    )?;
    if amount == 0 {
        return Err(LoweringError::native(
            "fixed mana result damage amount must be positive",
        ));
    }
    let spec_mana = spec
        .get("mana_cost")
        .ok_or_else(|| LoweringError::native("mana self-damage descriptor missing mana_cost"))?;
    let spec_mana_cost = checked_mana_vector(spec_mana, true, "mana self-damage mana_cost")?;
    let empty_array = json!([]);
    if spec.get("tap_source") != Some(&json!(true))
        || spec.get("sacrifice_source") != Some(&json!(false))
        || spec.get("life_payment") != Some(&json!(0))
        || spec.get("spend_restriction").unwrap_or(&Value::Null) != &Value::Null
        || spec.get("choices").unwrap_or(&empty_array) != &empty_array
        || spec.get("activation_conditions").unwrap_or(&empty_array) != &empty_array
        || spec.get("activation_limit").unwrap_or(&Value::Null) != &Value::Null
        || spec
            .get("source_counter_removal_cost")
            .unwrap_or(&Value::Null)
            != &Value::Null
        || spec.get("mana_cost_options").unwrap_or(&empty_array) != &empty_array
        || mana_is_nonzero(spec_mana_cost)
        || mana_is_nonzero(mana)
        || spec_mana_cost != mana
        || raw
            .get("fixed_mana_result")
            .is_some_and(|value| Some(value) != spec.get("result"))
        || raw.get("life_payment") != Some(&json!(0))
        || raw.get("color_set_mana_output") != Some(&Value::Null)
        || raw.get("dynamic_mana_output") != Some(&Value::Null)
        || raw.get("mana_spend_restriction") != Some(&Value::Null)
        || spec.get("ability_id").and_then(Value::as_str) != Some(meta.ability_id.as_str())
        || spec.get("line_index").and_then(Value::as_u64) != Some(u64::from(meta.line_index))
        || spec.get("oracle_line").and_then(Value::as_str) != Some(meta.oracle_line.as_str())
        || spec.get("cost_text").and_then(Value::as_str) != Some(meta.cost_text.as_str())
        || spec.get("effect_text").and_then(Value::as_str) != Some(meta.effect_text.as_str())
        || raw.get("fixed_mana_outputs") != spec.get("modes")
    {
        return Err(LoweringError::native(
            "mana self-damage descriptor and activation catalog disagree",
        ));
    }
    let output = lower_fixed_modes(
        raw.get("fixed_mana_outputs")
            .ok_or_else(|| LoweringError::native("fixed mana provider has no output modes"))?,
    )?;
    Ok((output, amount))
}

/// The condition gates the result, never the activation itself.
pub(super) fn fixed_life_gain(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    descriptor: &Value,
    raw: &Map<String, Value>,
    meta: &SourceMeta,
    mana: ManaCost,
) -> LoweringResult<(ManaOutput, _np_rules_native::game::artifacts::activation_requirements::ManaLifeGain)> {
    use _np_rules_native::game::artifacts::activation_requirements::ManaLifeGain;
    let (version, amount, rider) = match meta.effect_text.as_str() {
        "Add {C}. You gain 1 life." => (3, 1, ManaLifeGain::One),
        "Add {G}{G}. You gain 2 life." => (3, 2, ManaLifeGain::Two),
        "Add {G}. If you control another Mutant, you gain 1 life." =>
            (14, 1, ManaLifeGain::AnotherMutant),
        "Add {G} or {U}. If you control a Nissa planeswalker, you gain 2 life." =>
            (15, 2, ManaLifeGain::NissaPlaneswalker),
        _ => return Err(LoweringError::native("unsupported life-gain mana clause")),
    };
    let result = json!({"kind":"gain_controller_life", "amount":amount, "schema_version":version});
    let modes = raw.get("fixed_mana_outputs")
        .ok_or_else(|| LoweringError::native("life-gain mana requires declared outputs"))?;
    let output = lower_fixed_modes(modes)?;
    let expected = json!({
        "handler_id":FIXED_RESULT, "schema_version":2, "event":"activate",
        "ability":{
            "ability_id":meta.ability_id, "line_index":meta.line_index,
            "cost_text":"{T}", "effect_text":meta.effect_text,
            "oracle_line":meta.oracle_line, "mana_cost":mana_cost_to_json(mana),
            "tap_source":true, "sacrifice_source":false, "life_payment":0,
            "modes":modes, "result":result
        }
    });
    if ctx.schema_version < 6 || mana_is_nonzero(mana) || meta.cost_text != "{T}"
        || ![FIXED_MANA_RESULT_CAPABILITY, FIXED_MANA_OUTPUT_CAPABILITY,
             "mana.activated.fixed_life_gain", "mana.activated.restricted_fixed_output"]
            .iter().all(|cap| ability.has_capability(cap))
        || descriptor != &expected || raw.get("fixed_mana_result") != Some(&result)
        || raw.get("mana_spend_restriction") != Some(&Value::Null)
        || raw.get("dynamic_mana_output") != Some(&Value::Null)
        || raw.get("color_set_mana_output") != Some(&Value::Null)
        || !rider.matches_output(&output)
    {
        return Err(LoweringError::native("fixed life-gain mana and catalog must agree"));
    }
    Ok((output, rider))
}

pub(super) fn lower_fixed_mana_aftermath(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    descriptor: &Value,
    raw: &Map<String, Value>,
    meta: &SourceMeta,
    mana: ManaCost,
) -> LoweringResult<Option<(ManaOutput, _np_rules_native::game::artifacts::activation_requirements::ManaAftermath)>> {
    use _np_rules_native::game::artifacts::activation_requirements::ManaAftermath;
    let Some(raw_result) = raw.get("fixed_mana_result").and_then(Value::as_object) else {
        return Ok(None);
    };
    let kind = raw_result.get("kind").and_then(Value::as_str);
    let (rider, result, cap, clause, counter_price, expected_cost) = match kind {
        Some("place_mana_nest_counter" | "place_mana_stash_counter" | "place_mana_pressure_counter"
             | "place_mana_charge_counter" | "place_mana_point_counter") => {
            let (version, counter, cap, clause) = match kind {
                Some("place_mana_nest_counter") => (9, CounterKind::Nest, "mana.activated.fixed_nest_counter", "Add one mana of any color. Put a nest counter on this creature."),
                Some("place_mana_stash_counter") => (10, CounterKind::Stash, "mana.activated.fixed_stash_counter", "Add {R}. Put a stash counter on this artifact."),
                Some("place_mana_pressure_counter") => (11, CounterKind::Pressure, "mana.activated.fixed_pressure_counter", "Add one mana of any color. Put a pressure counter on this artifact."),
                Some("place_mana_charge_counter") => (12, CounterKind::Charge, "mana.activated.fixed_charge_counter", "Add {R}. Put a charge counter on this artifact."),
                _ => (4, CounterKind::Point, "mana.activated.fixed_point_counter", "Add {C}. Put a point counter on this artifact."),
            };
            (ManaAftermath::PlaceCounter(counter),
                json!({"kind":kind, "schema_version":version, "amount":1, "counter_name":counter.name()}),
                cap, clause.to_owned(), None, "{T}".to_owned())
        }
        Some("lose_life_all") => (
            ManaAftermath::EachPlayerLosesOneLife,
            json!({"kind":"lose_life_all","schema_version":16,"amount":1}),
            "life.change.effect",
            "Add one mana of any color. Each player loses 1 life.".to_owned(),
            None, "{T}".to_owned(),
        ),
        Some("sacrifice_if_no_counters") => {
            let name = raw_result.get("counter_name").and_then(Value::as_str);
            let (counter, produce) = match name {
                Some("mining") => (CounterKind::Mining, "Add one mana of any color.".to_owned()),
                Some("depletion") => {
                    let mana_sentence = meta.effect_text.split_once(". ").map(|(sentence, _)| sentence);
                    if !matches!(mana_sentence, Some("Add {W}{W}" | "Add {U}{U}" | "Add {B}{B}" | "Add {R}{R}" | "Add {G}{G}")) {
                        return Err(LoweringError::native("depletion tap needs a fixed pair of one color"));
                    }
                    (CounterKind::Depletion, format!("{}.", mana_sentence.unwrap()))
                }
                _ => return Err(LoweringError::native("unknown mana depletion counter")),
            };
            let name = counter.name();
            (
                ManaAftermath::SacrificeWhenCounterEmpty(counter),
                json!({"kind":"sacrifice_if_no_counters","schema_version":2,"amount":0,"counter_name":name}),
                "mana.activated.counter_depletion_result",
                format!("{produce} If there are no {name} counters on this land, sacrifice it."),
                Some(json!({"schema_version":1,"amount":1,"counter_name":name})),
                format!("{{T}}, Remove a {name} counter from this land"),
            )
        }
        _ => return Ok(None),
    };
    let modes = raw.get("fixed_mana_outputs")
        .ok_or_else(|| LoweringError::native("mana aftermath lacks its output modes"))?;
    let output = lower_fixed_modes(modes)?;
    let mut expected = json!({
        "handler_id":FIXED_RESULT, "schema_version":2, "event":"activate",
        "ability":{
            "ability_id":meta.ability_id, "line_index":meta.line_index, "cost_text":expected_cost,
            "effect_text":meta.effect_text, "oracle_line":meta.oracle_line,
            "mana_cost":mana_cost_to_json(mana), "tap_source":true, "sacrifice_source":false,
            "life_payment":0, "modes":modes, "result":result,
        },
    });
    if let Some(price) = counter_price.as_ref() {
        expected["ability"]["source_counter_removal_cost"] = price.clone();
    }
    let agrees_on_color = match &rider {
        ManaAftermath::SacrificeWhenCounterEmpty(CounterKind::Depletion) => {
            let symbol = clause.as_bytes()[5];
            let color = match symbol {
                b'W' => ManaColor::White, b'U' => ManaColor::Blue, b'B' => ManaColor::Black,
                b'R' => ManaColor::Red, b'G' => ManaColor::Green,
                _ => return Err(LoweringError::native("unknown depletion color")),
            };
            matches!(&output, ManaOutput::FixedBundle(bundle) if bundle[color.index()] == 2)
        }
        _ => true,
    };
    if ctx.schema_version < 6 || mana_is_nonzero(mana) || meta.cost_text != expected_cost
        || meta.effect_text != clause || descriptor != &expected
        || raw.get("fixed_mana_result") != Some(&result)
        || raw.get("source_counter_removal_cost").filter(|v| !v.is_null()) != counter_price.as_ref()
        || raw.get("mana_spend_restriction") != Some(&Value::Null)
        || raw.get("dynamic_mana_output") != Some(&Value::Null)
        || raw.get("color_set_mana_output") != Some(&Value::Null)
        || ![FIXED_MANA_RESULT_CAPABILITY, FIXED_MANA_OUTPUT_CAPABILITY, RESTRICTED_MANA_CAPABILITY, cap]
            .iter().all(|cap| ability.has_capability(cap))
        || !rider.matches_output(&output) || !agrees_on_color
    {
        return Err(LoweringError::native("mana aftermath differs from the exact source and typed authority"));
    }
    Ok(Some((output, rider)))
}

pub(super) fn is_skip_actor_untap_fixed_result(descriptor: &Value) -> bool {
    descriptor
        .get("handler_id")
        .and_then(Value::as_str)
        == Some(FIXED_RESULT)
        && descriptor
            .get("ability")
            .and_then(Value::as_object)
            .and_then(|body| body.get("result"))
            .and_then(Value::as_object)
            .and_then(|result| result.get("kind"))
            .and_then(Value::as_str)
            == Some("skip_actor_untap")
}

pub(super) fn skip_actor_untap_result(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    descriptor: &Value,
    raw: &Map<String, Value>,
    meta: &SourceMeta,
    mana: ManaCost,
) -> LoweringResult<ManaOutput> {
    if ctx.schema_version < 6
        || !ability.has_capability(FIXED_MANA_RESULT_CAPABILITY)
        || !ability.has_capability(FIXED_MANA_OUTPUT_CAPABILITY)
        || !ability.has_capability("untap.step.exert_player")
    {
        return Err(LoweringError::native(
            "skip-actor-untap mana requires schema-v6 fixed-result v2 authority",
        ));
    }
    let spec = parse_handler_envelope(descriptor, FIXED_RESULT, 2, None, "mana skip-actor-untap")?;
    let result = spec
        .get("result")
        .and_then(Value::as_object)
        .ok_or_else(|| {
            LoweringError::native(
                "fixed mana result is outside the admitted skip_actor_untap shape",
            )
        })?;
    // The fixed-result authority has exactly ten base fields plus the
    // result. Every one is checked below; additional costs are not inert.
    if spec.len() != 11 || result.len() != 3
        || !is_version_one(result.get("schema_version").unwrap_or(&Value::Null))
        || result.get("kind").and_then(Value::as_str) != Some("skip_actor_untap")
        || exact_u32(
            result.get("amount").unwrap_or(&Value::Null),
            "skip-actor-untap amount",
        )? != 0
    {
        return Err(LoweringError::native(
            "fixed mana result is outside the admitted skip_actor_untap shape",
        ));
    }
    let spec_mana = spec
        .get("mana_cost")
        .ok_or_else(|| LoweringError::native("skip-actor-untap descriptor missing mana_cost"))?;
    let spec_mana_cost = checked_mana_vector(spec_mana, true, "skip-actor-untap mana_cost")?;
    let empty_array = json!([]);
    if spec.get("tap_source") != Some(&json!(true))
        || spec.get("sacrifice_source") != Some(&json!(false))
        || spec.get("life_payment") != Some(&json!(0))
        || spec.get("spend_restriction").unwrap_or(&Value::Null) != &Value::Null
        || spec.get("choices").unwrap_or(&empty_array) != &empty_array
        || spec.get("activation_conditions").unwrap_or(&empty_array) != &empty_array
        || spec.get("activation_limit").unwrap_or(&Value::Null) != &Value::Null
        || spec
            .get("source_counter_removal_cost")
            .unwrap_or(&Value::Null)
            != &Value::Null
        || spec.get("mana_cost_options").unwrap_or(&empty_array) != &empty_array
        || mana_is_nonzero(spec_mana_cost)
        || mana_is_nonzero(mana)
        || spec_mana_cost != mana
        || raw.get("fixed_mana_result") != spec.get("result")
        || raw.get("life_payment") != Some(&json!(0))
        || raw.get("color_set_mana_output") != Some(&Value::Null)
        || raw.get("dynamic_mana_output") != Some(&Value::Null)
        || raw.get("mana_spend_restriction") != Some(&Value::Null)
        || spec.get("ability_id").and_then(Value::as_str) != Some(meta.ability_id.as_str())
        || spec.get("line_index").and_then(Value::as_u64) != Some(u64::from(meta.line_index))
        || spec.get("oracle_line").and_then(Value::as_str) != Some(meta.oracle_line.as_str())
        || spec.get("cost_text").and_then(Value::as_str) != Some(meta.cost_text.as_str())
        || spec.get("effect_text").and_then(Value::as_str) != Some(meta.effect_text.as_str())
        || raw.get("fixed_mana_outputs") != spec.get("modes")
    {
        return Err(LoweringError::native(
            "skip-actor-untap descriptor and activation catalog disagree",
        ));
    }
    lower_fixed_modes(
        raw.get("fixed_mana_outputs")
            .ok_or_else(|| LoweringError::native("fixed mana provider has no output modes"))?,
    )
}

#[allow(clippy::too_many_arguments)]
pub(super) fn parse_fixed_typed_spend_restriction(
    schema_version: u16,
    ability: &AbilityIR,
    meta: &SourceMeta,
    raw: &Value,
) -> LoweringResult<ManaSpendRestriction> {
    if schema_version < 6
        || !ability.has_capability(TYPED_SPEND_RULES_CAPABILITY)
        || !ability.has_capability(RESTRICTED_MANA_CAPABILITY)
    {
        return Err(LoweringError::native("typed fixed mana lacks its spending capability"));
    }
    use _np_rules_native::game::artifacts::activation::ChosenCreatureTypeSpend as Rule;
    use _np_rules_native::game::artifacts::activation::CreatureCastManaRider as Rider;
    match (raw.as_str(), meta.effect_text.as_str()) {
        (Some("mana-spend-rule-v2|creature_haste"),
            "Add {C}. If that mana is spent on a creature spell, it gains haste.")
            if ability.has_capability("mana.spend.creature_haste") && meta.cost_text == "{T}, Pay 3 life" =>
            Ok(ManaSpendRestriction::CreatureCastRider(Rider::Haste)),
        (Some("mana-spend-rule-v2|dragon_creature_temporary_haste"),
            "Add {R}. If that mana is spent on a Dragon creature spell, it gains haste until end of turn.")
            if ability.has_capability("mana.spend.creature_haste") && meta.cost_text == "{T}" =>
            Ok(ManaSpendRestriction::CreatureCastRider(Rider::DragonTemporaryHaste)),
        (Some("mana-spend-rule-v2|creature_temporary_haste"),
            "Add {C}{C}. If any of that mana is spent on a creature spell, it gains haste until end of turn.")
            if ability.has_capability("mana.spend.creature_haste")
                && meta.cost_text == "{T}, Sacrifice this creature" =>
            Ok(ManaSpendRestriction::CreatureCastRider(Rider::TemporaryHaste)),
        (Some("mana-spend-rule-v2|creature_entry_counter"),
            "Add one mana of any color. If this mana is spent to cast a creature spell, that creature enters with an additional +1/+1 counter on it.")
            if ability.has_capability("mana.spend.creature_entry_counters") && meta.cost_text == "{T}" =>
            Ok(ManaSpendRestriction::CreatureCastRider(Rider::EntryPlusOneCounter)),
        (Some("mana-spend-rule-v2|instant_or_sorcery_uncounterable"),
            "Add {C}. If that mana is spent on an instant or sorcery spell, that spell can't be countered.") =>
            Ok(ManaSpendRestriction::InstantOrSorceryUncounterable),
        (Some("mana-spend-rule-v2|chosen_creature"),
            "Add one mana of any color. Spend this mana only to cast a creature spell of the chosen type.") =>
            Ok(ManaSpendRestriction::ChosenCreatureType(Rule::CreatureSpell)),
        (Some("mana-spend-rule-v2|chosen_creature_uncounterable"),
            "Add one mana of any color. Spend this mana only to cast a creature spell of the chosen type, and that spell can't be countered.") =>
            Ok(ManaSpendRestriction::ChosenCreatureType(Rule::CreatureSpellUncounterable)),
        (Some("mana-spend-rule-v2|chosen_creature_or_ability"),
            "Add one mana of any color. Spend this mana only to cast a creature spell of the chosen type or activate an ability of a creature source of the chosen type.") =>
            Ok(ManaSpendRestriction::ChosenCreatureType(Rule::CreatureSpellOrAbility)),
        (Some("mana-spend-rule-v2|chosen_subtype_spell_or_ability"),
            "Add one mana of any color. Spend this mana only to cast a spell of the chosen type or activate an ability of a source of the chosen type.")
            if ability.has_capability("mana.activated.chosen_subtype_spending") =>
            Ok(ManaSpendRestriction::ChosenCreatureType(Rule::SpellOrAbility)),
        (Some("mana-spend-rule-v2|chosen_or_legendary_creature"),
            "Add {G}. Spend this mana only to cast a creature spell of the chosen type or a legendary creature spell.") =>
            Ok(ManaSpendRestriction::ChosenCreatureType(Rule::CreatureSpellOrLegendaryCreature)),
        (Some("mana-spend-rule-v2|multicolored_spell"),
            "Add one mana of any color. Spend this mana only to cast a multicolored spell.") =>
            Ok(ManaSpendRestriction::MulticoloredSpell),
        (Some("mana-spend-rule-v2|cast_from_exile"),
            "Add two mana in any combination of colors. Spend this mana only to cast spells from exile.")
            if ability.has_capability("mana.spend.cast_from_exile") =>
            Ok(ManaSpendRestriction::SpellFromZone(Zone::Exile)),
        (Some("mana-spend-rule-v2|creature_spell_or_battlefield_ability"),
            "Add six {G}. Spend this mana only to cast creature spells or activate abilities of creatures.")
            if ability.has_capability("mana.spend.creature_spell_or_battlefield_ability") =>
            Ok(ManaSpendRestriction::AnyOf(vec![
                ManaSpendRestriction::CreatureSpellOnly,
                ManaSpendRestriction::BattlefieldAbilityTypesAny(vec![CardType::Creature]),
            ])),
        _ => Err(LoweringError::native("unsupported typed fixed mana spending clause")),
    }
}

pub(super) fn is_fixed_typed_spend_handler(descriptor: &Value) -> bool {
    handler_id(descriptor) == Some(SPEND_RULE_V4)
}

pub(super) fn lower_mana_result(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    descriptor: &Value,
    raw: &Map<String, Value>,
    meta: &SourceMeta,
    mana: ManaCost,
    tap_source: bool,
    sacrifice_source: bool,
    life_payment: u32,
) -> LoweringResult<(ManaOutput, Option<u32>)> {
    let tag = handler_id(descriptor);
    if tag == Some(FIXED_RESULT) {
        if !tap_source || sacrifice_source {
            return Err(LoweringError::native(
                "mana self-damage requires a tap-only non-sacrifice cost",
            ));
        }
        let (output, damage) = mana_self_damage_result(ctx, ability, descriptor, raw, meta, mana)?;
        return Ok((output, Some(damage)));
    }
    let mana_json = mana_cost_to_json(mana);
    let mut body = Map::new();
    body.insert("ability_id".into(), json!(meta.ability_id));
    body.insert("line_index".into(), json!(meta.line_index));
    body.insert("oracle_line".into(), json!(meta.oracle_line));
    body.insert("cost_text".into(), json!(meta.cost_text));
    body.insert("effect_text".into(), json!(meta.effect_text));
    body.insert("mana_cost".into(), mana_json);
    body.insert("tap_source".into(), json!(tap_source));
    body.insert("sacrifice_source".into(), json!(sacrifice_source));
    body.insert("life_payment".into(), json!(life_payment));

    match tag {
        Some(FIXED | SPEND_RULE_V4) => {
            let typed = tag == Some(SPEND_RULE_V4);
            let raw_modes = raw.get("fixed_mana_outputs").ok_or_else(|| {
                LoweringError::native("fixed mana provider has no declared output modes")
            })?;
            let output = lower_fixed_modes(raw_modes)?;
            use _np_rules_native::game::artifacts::activation::ChosenCreatureTypeSpend as Rule;
            let scope = if typed {
                Some(parse_fixed_typed_spend_restriction(ctx.schema_version, ability, meta,
                    raw.get("mana_spend_restriction").unwrap_or(&Value::Null))?)
            } else {
                None
            };
            use _np_rules_native::game::artifacts::activation::CreatureCastManaRider as Rider;
            let matching_output = match scope {
                Some(ManaSpendRestriction::CreatureCastRider(rider)) => !mana_is_nonzero(mana)
                    && tap_source && match rider {
                    Rider::Haste => !sacrifice_source && life_payment == 3
                        && output == ManaOutput::FixedBundle([0,0,0,0,0,1]),
                    Rider::TemporaryHaste => sacrifice_source && life_payment == 0
                        && output == ManaOutput::FixedBundle([0,0,0,0,0,2]),
                    Rider::DragonTemporaryHaste => !sacrifice_source && life_payment == 0
                        && output == ManaOutput::FixedBundle([0,0,0,1,0,0]),
                    Rider::EntryPlusOneCounter => !sacrifice_source && life_payment == 0
                        && matches!(&output, ManaOutput::OneFrom(ManaColorDomain::FixedColors(colors))
                            if colors.as_slice() == &ManaColor::ALL[..5]),
                },
                Some(ManaSpendRestriction::ChosenCreatureType(Rule::CreatureSpellOrLegendaryCreature)) =>
                    matches!(&output, ManaOutput::FixedBundle([0, 0, 0, 0, 1, 0])),
                Some(ManaSpendRestriction::ChosenCreatureType(_)) =>
                    matches!(&output, ManaOutput::OneFrom(ManaColorDomain::FixedColors(colors))
                        if colors.as_slice() == &ManaColor::ALL[..5]),
                Some(ManaSpendRestriction::InstantOrSorceryUncounterable) =>
                    matches!(&output, ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1])),
                _ if raw.get("mana_spend_restriction").and_then(Value::as_str) == Some("turn_face_up_only") =>
                    matches!(&output, ManaOutput::MultipleOfOneColor {
                        amount: 2, domain: ManaColorDomain::FixedColors(colors),
                    } if colors.as_slice() == &ManaColor::ALL[..5]),
                _ if raw.get("mana_spend_restriction").and_then(Value::as_str) == Some("face_down_or_turn_creature_up") =>
                    output == ManaOutput::FixedBundle([0,0,0,1,1,0]),
                _ if raw.get("mana_spend_restriction").and_then(Value::as_str) == Some("equipment_spell_or_equip") =>
                    output == ManaOutput::FixedBundle([0,0,0,1,0,0]),
                _ if raw.get("mana_spend_restriction").and_then(Value::as_str) == Some("colorless_eldrazi_spell_or_ability") =>
                    output == ManaOutput::FixedBundle([0,0,0,0,0,2]),
                _ if raw.get("mana_spend_restriction").and_then(Value::as_str) == Some("spell_five_or_x") =>
                    output == ManaOutput::FixedBundle([0,1,0,0,1,0]),
                _ if raw.get("mana_spend_restriction").and_then(Value::as_str)
                    == Some("legendary_spell_uncounterable") =>
                    matches!(&output, ManaOutput::OneFrom(ManaColorDomain::FixedColors(colors))
                        if colors.as_slice() == &ManaColor::ALL[..5]),
                _ => true,
            };
            if !matching_output {
                return Err(LoweringError::native("fixed mana mode disagrees with the authorized spending clause"));
            }
            let is_sacrifice_admitted = (tap_source || ctx.schema_version >= 6)
                && sacrifice_source
                && (raw.get("mana_spend_restriction").is_none_or(Value::is_null)
                    || typed && matching_output && raw.get("mana_spend_restriction").and_then(Value::as_str)
                        == Some("mana-spend-rule-v2|creature_temporary_haste"))
                && (matches!(
                    &output,
                    ManaOutput::OneFrom(ManaColorDomain::FixedColors(colors))
                        if colors.as_slice() == &ManaColor::ALL[..5]
                ) || matches!(
                    &output,
                    ManaOutput::MultipleOfOneColor {
                        domain: ManaColorDomain::FixedColors(colors),
                        ..
                    } if colors.as_slice() == &ManaColor::ALL[..5]
                ) || matches!(
                    &output,
                    ManaOutput::Combination {
                        domain: ManaColorDomain::FixedColors(colors),
                        ..
                    } if colors.as_slice() == &ManaColor::ALL[..5]
                ) || matches!(&output, ManaOutput::FixedBundle(_)));
            let has_tap_free_source_counter_cost = if ctx.schema_version >= 6
                && !tap_source
                && !sacrifice_source
                && !mana_is_nonzero(mana)
                && life_payment == 0
            {
                match raw
                    .get("source_counter_removal_cost")
                    .filter(|v| !v.is_null())
                {
                    Some(raw_counter) => {
                        super::requirements::source_counter_cost(ctx, ability, raw_counter)?
                            .is_some_and(|cost| !cost.any_kind)
                    }
                    None => false,
                }
            } else {
                false
            };
            let is_tap_free_paid_admitted = ctx.schema_version >= 6
                && !tap_source
                && !sacrifice_source
                && (mana_is_nonzero(mana) || life_payment > 0 || has_tap_free_source_counter_cost)
                && output.validate().is_ok();
            if (!tap_source
                && !(ctx.schema_version >= 6
                    && (is_sacrifice_admitted || is_tap_free_paid_admitted)))
                || (sacrifice_source && !is_sacrifice_admitted)
            {
                return Err(LoweringError::native(
                    "fixed mana output requires tap-only or admitted sacrifice cost",
                ));
            }
            body.insert("modes".into(), raw_modes.clone());
            if let Some(options) = raw
                .get("mana_cost_options")
                .filter(|value| value.as_array().is_some_and(|options| !options.is_empty()))
            {
                // Fixed-output carriers repeat the price options which lower_activation
                // already bound to the cost schema and expanded from the printed cost.
                body.insert("mana_cost_options".into(), options.clone());
            }
            if let Some(restriction) = raw.get("mana_spend_restriction").filter(|v| !v.is_null()) {
                body.insert("spend_restriction".into(), restriction.clone());
            }
            if let Some(counter_cost) = raw
                .get("source_counter_removal_cost")
                .filter(|v| !v.is_null())
            {
                body.insert("source_counter_removal_cost".into(), counter_cost.clone());
            }
            if let Some(energy) = raw
                .get("energy_payment")
                .filter(|v| v.as_u64().is_some_and(|n| n > 0))
            {
                body.insert("energy_payment".into(), energy.clone());
            }
            if let Some(limit) = raw.get("activation_limit").filter(|v| !v.is_null()) {
                body.insert("activation_limit".into(), limit.clone());
            }
            if let Some(conds) = raw
                .get("activation_conditions")
                .filter(|v| v.as_array().is_some_and(|a| !a.is_empty()))
            {
                body.insert("activation_conditions".into(), conds.clone());
            }
            let expected = json!({
                "handler_id": if typed { SPEND_RULE_V4 } else { FIXED },
                "schema_version": if typed { 4 } else { 1 },
                "event": "activate",
                "ability": body,
            });
            if descriptor != &expected
                || raw.get("color_set_mana_output") != Some(&Value::Null)
                || !ability.has_capability(FIXED_MANA_OUTPUT_CAPABILITY)
            {
                return Err(LoweringError::native(
                    "fixed output and activation catalog must agree",
                ));
            }
            Ok((output, None))
        }

        Some("ability.activated.mana.color-set.v1") => {
            use _np_rules_native::game::artifacts::ObjectPredicate;
            use _np_rules_native::game::artifacts::object_predicate::SeatRelation;

            if ctx.schema_version < 6
                || !ability.has_capability("mana.activated.color_set")
                || !tap_source
                || sacrifice_source
                || mana_is_nonzero(mana)
                || life_payment != 0
                || meta.cost_text != "{T}"
                || raw.get("fixed_mana_outputs") != Some(&json!([]))
                || raw.get("dynamic_mana_output") != Some(&Value::Null)
                || raw.get("mana_spend_restriction") != Some(&Value::Null)
            {
                return Err(LoweringError::native("live color mana requires v6 and a plain tap"));
            }
            let mut query = json!({
                "zones":["battlefield"], "controller":null, "owner":null,
                "types_all":[], "types_any":[], "excluded_types":[],
                "supertypes_all":[], "subtypes_all":[], "keywords_all":[],
                "colors_all":[], "colors_any":[], "tapped":null, "token":null,
                "exclude_ref":null, "include_phased_out":false, "known_to_actor":true
            });
            let mut predicate = ObjectPredicate::default();
            let (zone, each) = match meta.effect_text.as_str() {
                "For each color among permanents you control, add one mana of that color." => {
                    (Zone::Battlefield, true)
                }
                "Choose a color of a card in your graveyard. Add one mana of that color." => {
                    (Zone::Graveyard, false)
                }
                "Add one mana of any color among legendary permanents you control." => {
                    predicate.supertypes_all.push("legendary".into());
                    (Zone::Battlefield, false)
                }
                "Add one mana of any color among legendary creatures and planeswalkers you control." => {
                    query["types_any"] = json!(["creature", "planeswalker"]);
                    predicate.types_any = vec![CardType::Creature, CardType::Planeswalker];
                    predicate.supertypes_all.push("legendary".into());
                    (Zone::Battlefield, false)
                }
                "Add one mana of any color among legendary creature cards in your graveyard." => {
                    query["types_all"] = json!(["creature"]);
                    predicate.types_all.push(CardType::Creature);
                    predicate.supertypes_all.push("legendary".into());
                    (Zone::Graveyard, false)
                }
                "Choose a color of a permanent you control. Add one mana of that color." => {
                    (Zone::Battlefield, false)
                }
                _ => return Err(LoweringError::native("unknown live color mana clause")),
            };
            predicate.zones.push(zone);
            query["supertypes_all"] = json!(predicate.supertypes_all);
            let relation = if zone == Zone::Graveyard {
                query["zones"] = json!(["graveyard"]);
                predicate.owner = Some(SeatRelation::ContextController);
                "owner"
            } else {
                predicate.controller = ControllerRelation::ContextController;
                "controller"
            };
            body.insert("query".into(), query);
            body.insert("relation".into(), json!(relation));
            body.insert("selection".into(), json!(if each { "one_each" } else { "choose_one" }));
            let expected = json!({
                "handler_id": "ability.activated.mana.color-set.v1",
                "schema_version": 1, "event": "activate", "ability": body,
            });
            if descriptor != &expected || raw.get("color_set_mana_output") != Some(&expected["ability"]) {
                return Err(LoweringError::native("live color query must match the activation catalog and source"));
            }
            let domain = ManaColorDomain::QueryColors {
                relation: SeatRelation::ContextController,
                predicate,
            };
            let output = if each {
                ManaOutput::OneEachFromDomain { domain }
            } else {
                ManaOutput::OneFrom(domain)
            };
            output.validate().map_err(LoweringError::native)?;
            Ok((output, None))
        }
        Some(IDENTITY) => {
            if !tap_source || sacrifice_source {
                return Err(LoweringError::native(
                    "commander identity mana requires a tap-only non-sacrifice cost",
                ));
            }
            if raw
                .get("mana_spend_restriction")
                .is_some_and(|v| !v.is_null())
            {
                return Err(LoweringError::native(
                    "commander identity has no supported combined spending restriction",
                ));
            }
            body.insert("relation".into(), json!("commander_identity"));
            body.insert("selection".into(), json!("choose_one"));
            body.insert("query".into(), Value::Null);
            let body_value = Value::Object(body);
            let expected = json!({
                "handler_id": IDENTITY,
                "schema_version": 1,
                "event": "activate",
                "ability": body_value,
            });
            if descriptor != &expected
                || raw.get("color_set_mana_output") != Some(&body_value)
                || raw.get("fixed_mana_outputs") != Some(&json!([]))
                || !ability.has_capability("mana.activated.color_set")
                || !ability.has_capability("mana.activated.commander_identity")
            {
                return Err(LoweringError::native(
                    "commander identity and activation catalog must agree",
                ));
            }
            Ok((
                ManaOutput::OneFrom(ManaColorDomain::CommanderIdentity),
                None,
            ))
        }
        Some(SELECTED_COST_V3) => lower_selected_cost_mana_result(
            ctx,
            ability,
            descriptor,
            raw,
            meta,
            mana,
            tap_source,
            sacrifice_source,
            life_payment,
        ),
        _ => Err(LoweringError::native(
            "the mana source has no admitted native output authority",
        )),
    }
}

fn parse_chosen_color_output_spec(
    descriptor: &Value,
) -> LoweringResult<(&Map<String, Value>, &Map<String, Value>, u32)> {
    let spec = parse_handler_envelope(descriptor, CHOSEN_COLOR, 1, None, "chosen-color")?;
    let output = spec
        .get("output")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("chosen-color descriptor missing output"))?;
    if output.len() != CHOSEN_COLOR_OUTPUT_KEYS.len()
        || CHOSEN_COLOR_OUTPUT_KEYS
            .iter()
            .any(|key| !output.contains_key(*key))
    {
        return Err(LoweringError::native(
            "chosen-color output has unexpected or missing keys",
        ));
    }
    if output.get("kind").and_then(Value::as_str) != Some("source_chosen_color_mana") {
        return Err(LoweringError::native(
            "chosen-color output has unsupported kind",
        ));
    }
    let output_version = exact_u32(
        output.get("schema_version").unwrap_or(&Value::Null),
        "chosen-color output schema_version",
    )?;
    if !matches!(output_version, 1 | 2) {
        return Err(LoweringError::native(
            "chosen-color output requires schema_version 1 or 2",
        ));
    }
    Ok((spec, output, output_version))
}

pub(super) fn parse_chosen_color_spend_restriction(
    schema_version: u16,
    ability: &AbilityIR,
    descriptor: &Value,
    value: &Value,
) -> LoweringResult<ManaSpendRestriction> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "restricted chosen-color mana requires schema-v6 authority",
        ));
    }
    if !ability.has_capability(CHOSEN_COLOR_CAPABILITY) {
        return Err(LoweringError::native(
            "chosen-color output has an unsupported stock authority",
        ));
    }
    let (_spec, output, output_version) = parse_chosen_color_output_spec(descriptor)?;
    if output.get("restriction").unwrap_or(&Value::Null) != value {
        return Err(LoweringError::native(
            "chosen-color output restriction and activation catalog disagree",
        ));
    }
    match output_version {
        1 => parse_mana_spend_restriction(schema_version, value, true, true),
        2 => {
            if value.as_str() != Some(CHOSEN_MONOCOLORED_SPELL_RESTRICTION)
                || !ability.has_capability(TYPED_SPEND_RULES_CAPABILITY)
                || !ability.has_capability(CHOSEN_MONOCOLORED_SPELL_CAPABILITY)
            {
                return Err(LoweringError::native(
                    "chosen-color v2 spend restriction lacks exact typed chosen_monocolored_spell authority",
                ));
            }
            Ok(ManaSpendRestriction::ChosenMonocoloredSpell)
        }
        _ => Err(LoweringError::native(
            "chosen-color output requires schema_version 1 or 2",
        )),
    }
}

pub(super) fn source_chosen_color(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    descriptor: &Value,
    raw: &Map<String, Value>,
    meta: &SourceMeta,
    mana: ManaCost,
) -> LoweringResult<ManaOutput> {
    if !ability.has_capability(CHOSEN_COLOR_CAPABILITY) {
        return Err(LoweringError::native(
            "chosen-color output has an unsupported stock authority",
        ));
    }
    let (spec, output, output_version) = parse_chosen_color_output_spec(descriptor)?;
    let output_value = spec.get("output").unwrap_or(&Value::Null);
    let costs = spec
        .get("costs")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("chosen-color descriptor missing costs"))?;
    let cost_mana = costs
        .get("mana_cost")
        .ok_or_else(|| LoweringError::native("chosen-color costs missing mana_cost"))?;
    let cost_mana_parsed = checked_mana_vector(cost_mana, true, "chosen-color mana_cost")?;
    let raw_restriction = raw.get("mana_spend_restriction").unwrap_or(&Value::Null);
    if output_value != raw.get("dynamic_mana_output").unwrap_or(&Value::Null)
        || raw.get("fixed_mana_outputs") != Some(&json!([]))
        || raw.get("color_set_mana_output") != Some(&Value::Null)
        || output.get("restriction").unwrap_or(&Value::Null) != raw_restriction
        || meta.cost_text != "{T}"
        || raw.get("tap_source") != Some(&json!(true))
        || mana_is_nonzero(mana)
        || raw.get("sacrifice_source") != Some(&json!(false))
        || raw.get("life_payment") != Some(&json!(0))
        || cost_mana_parsed != mana
        || costs.get("ability_id").and_then(Value::as_str) != Some(meta.ability_id.as_str())
        || costs.get("line_index").and_then(Value::as_u64) != Some(u64::from(meta.line_index))
        || costs.get("cost_text").and_then(Value::as_str) != Some(meta.cost_text.as_str())
        || costs.get("effect_text").and_then(Value::as_str) != Some(meta.effect_text.as_str())
        || costs.get("oracle_line").and_then(Value::as_str) != Some(meta.oracle_line.as_str())
        || costs.get("tap_source") != Some(&json!(true))
        || costs.get("sacrifice_source") != Some(&json!(false))
        || costs.get("life_payment") != Some(&json!(0))
    {
        return Err(LoweringError::native(
            "chosen-color output falls outside the bound single-unit ordinary tap",
        ));
    }
    let amount = exact_u32(
        output.get("amount").unwrap_or(&Value::Null),
        "chosen-color amount",
    )?;
    if amount == 0 {
        return Err(LoweringError::native(
            "chosen-color mana amount must be positive",
        ));
    }
    let fixed_alternative = match output.get("fixed_alternative").unwrap_or(&Value::Null) {
        Value::Null => None,
        value => {
            let bundle = parse_color_bundle(value)?;
            if checked_mana_bundle_sum(bundle).map_err(LoweringError::native)? == 0 {
                return Err(LoweringError::native(
                    "chosen-color fixed_alternative bundle must be positive",
                ));
            }
            Some(bundle)
        }
    };
    if !raw_restriction.is_null() {
        parse_chosen_color_spend_restriction(
            ctx.schema_version,
            ability,
            descriptor,
            raw_restriction,
        )?;
    } else if output_version == 2 {
        return Err(LoweringError::native(
            "chosen-color v2 output requires chosen_monocolored_spell restriction",
        ));
    }
    if output_version == 1
        && amount == 1
        && fixed_alternative.is_none()
        && raw_restriction.is_null()
    {
        return Ok(ManaOutput::ChosenColor);
    }
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "extended chosen-color mana output requires schema-v6 authority",
        ));
    }
    let out = ManaOutput::ChosenColorOption {
        amount,
        fixed_alternative,
    };
    out.validate().map_err(LoweringError::native)?;
    Ok(out)
}

fn parse_single_fixed_color(output: &Map<String, Value>, label: &str) -> LoweringResult<ManaColor> {
    let selection = output.get("selection").and_then(Value::as_str);
    if selection == Some("combination") {
        return Err(LoweringError::native(format!(
            "{label} selection \"combination\" has no ManaOutput::Combination variant"
        )));
    }
    if selection != Some("fixed") {
        return Err(LoweringError::native(format!(
            "{label} requires fixed single-color selection (ManaOutput has no ColorChoice variant)"
        )));
    }
    let colors = output
        .get("colors")
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{label} missing colors array")))?;
    if colors.len() != 1 {
        return Err(LoweringError::native(format!(
            "{label} requires exactly one output color"
        )));
    }
    let sym = exact_str(&colors[0], "mana output color")?;
    COLOR_KEYS
        .iter()
        .find(|(code, _)| *code == sym)
        .map(|(_, color)| *color)
        .ok_or_else(|| LoweringError::native(format!("{label} has unsupported color {sym:?}")))
}

fn source_power_combination(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    descriptor: &Value,
    meta: &SourceMeta,
    mana: ManaCost,
) -> LoweringResult<Option<ManaOutput>> {
    use _np_rules_native::game::artifacts::activation::ScalarManaAmount;
    let clause = format!(
        "Add X mana in any combination of {{U}} and/or {{R}}, where X is {}'s power. Activate only during your turn and only once each turn.",
        ctx.record.name,
    );
    if meta.effect_text != clause {
        return Ok(None);
    }
    let expected = json!({
        "handler_id":PUBLIC_QUANTITY,"event":"activate","schema_version":1,
        "ability":{
            "costs":{"ability_id":meta.ability_id,"line_index":meta.line_index,
                "cost_text":"{0}","effect_text":clause,"oracle_line":meta.oracle_line,
                "life_payment":0,"tap_source":false,"sacrifice_source":false,
                "activation_conditions":[{"card_type":null,"kind":"controllers_turn","minimum":null}],
                "activation_limit":"once_per_turn",
                "mana_cost":mana_cost_to_json(mana),
                "modes":[{"bundle":{"B":0,"C":0,"G":1,"R":0,"U":0,"W":0}}]},
            "output":{"kind":"public_quantity_mana","schema_version":1,
                "colors":["R","U"],"selection":"combination","restriction":null,
                "amount":{"kind":"scalar_effect_amount","schema_version":1,
                    "binding_id":null,"characteristic":"power","coefficient":1,
                    "history_fact":null,"origin":"source_characteristic"}}
        }
    });
    let label = "Source-power mana combination";
    let oracle = crate::lowering::cast_permissions::verified_front_text(ctx, ability, label)?;
    if descriptor != &expected || mana_is_nonzero(mana)
        || !ability.has_capability("activation.usage.once_per_turn")
        || meta.oracle_line != format!("{{0}}: {clause}")
        || oracle.lines().nth(meta.line_index as usize) != Some(meta.oracle_line.as_str())
    {
        return Err(LoweringError::native(format!("{label} differs from its printed price or timing")));
    }
    Ok(Some(ManaOutput::Scalar {
        amount: ScalarManaAmount::SourcePowerCombination,
        domain: ManaColorDomain::FixedColors(vec![ManaColor::Blue, ManaColor::Red]),
        per_unit: 1,
    }))
}

fn defender_combination(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    descriptor: &Value,
    meta: &SourceMeta,
    mana: ManaCost,
) -> LoweringResult<Option<ManaOutput>> {
    use _np_rules_native::game::artifacts::activation::ScalarManaAmount;
    const CLAUSE: &str = "Add X mana in any combination of colors, where X is the number of creatures you control with defender.";
    if meta.effect_text != CLAUSE {
        return Ok(None);
    }
    let expected = json!({
        "handler_id":PUBLIC_QUANTITY,"event":"activate","schema_version":1,
        "ability":{
            "costs":{"ability_id":meta.ability_id,"line_index":meta.line_index,
                "cost_text":"{T}","effect_text":CLAUSE,"oracle_line":meta.oracle_line,
                "life_payment":0,"tap_source":true,"sacrifice_source":false,
                "mana_cost":mana_cost_to_json(mana),
                "modes":[{"bundle":{"B":0,"C":0,"G":1,"R":0,"U":0,"W":0}}]},
            "output":{"kind":"public_quantity_mana","schema_version":1,
                "colors":["B","G","R","U","W"],"selection":"combination","restriction":null,
                "amount":{"kind":"live_battlefield_quantity","schema_version":1,
                    "controller_relation":"source_controller","exclude_source":false,
                    "query":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,
                        "excluded_types":[],"include_phased_out":false,"keywords_all":["defender"],
                        "known_to_actor":null,"owner":null,"subtypes_all":[],"supertypes_all":[],
                        "tapped":null,"token":null,"types_all":["creature"],"types_any":[],
                        "zones":["battlefield"]}}}
        }
    });
    let label = "Defender mana combination";
    let oracle = crate::lowering::cast_permissions::verified_front_text(ctx, ability, label)?;
    if descriptor != &expected || mana_is_nonzero(mana)
        || !ability.has_capability("quantity_expression.live_battlefield_count")
        || meta.oracle_line != format!("{{T}}: {CLAUSE}")
        || oracle.lines().nth(meta.line_index as usize) != Some(meta.oracle_line.as_str())
    {
        return Err(LoweringError::native(format!("{label} differs from its printed tap and live count")));
    }
    Ok(Some(ManaOutput::Scalar {
        amount: ScalarManaAmount::ControlledDefenderCombination,
        domain: ManaColorDomain::FixedColors(ManaColor::ALL[..5].to_vec()),
        per_unit: 1,
    }))
}

#[cfg(test)]
#[test]
fn captured_live_mana_distributions_require_exact_amount_domain_and_timing() {
    use crate::lowering::input::{CardProgram, CardRecord, FaceIR};
    use _np_rules_native::game::artifacts::activation::ScalarManaAmount;
    let cases: [(&str, &str, &str, &[&str], &str, ScalarManaAmount); 2] = [
        (
            r##"Axebane Guardian"##,
            r##"Defender
{T}: Add X mana in any combination of colors, where X is the number of creatures you control with defender."##,
            "69b7f3e84c03e68b60587233e7af8e8b4ae830e90682b1cf4128301540ac3e9f",
            &["mana.production.public_quantity", "quantity_expression.live_battlefield_count"],
            r##"{"ability":{"costs":{"ability_id":"ab2","cost_text":"{T}","effect_text":"Add X mana in any combination of colors, where X is the number of creatures you control with defender.","life_payment":0,"line_index":1,"mana_cost":{"B":0,"C":0,"G":0,"GENERIC":0,"R":0,"U":0,"W":0},"modes":[{"bundle":{"B":0,"C":0,"G":1,"R":0,"U":0,"W":0}}],"oracle_line":"{T}: Add X mana in any combination of colors, where X is the number of creatures you control with defender.","sacrifice_source":false,"tap_source":true},"output":{"amount":{"controller_relation":"source_controller","exclude_source":false,"kind":"live_battlefield_quantity","query":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":[],"include_phased_out":false,"keywords_all":["defender"],"known_to_actor":null,"owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,"types_all":["creature"],"types_any":[],"zones":["battlefield"]},"schema_version":1},"colors":["B","G","R","U","W"],"kind":"public_quantity_mana","restriction":null,"schema_version":1,"selection":"combination"}},"event":"activate","handler_id":"ability.activated.mana.public-quantity.v1","schema_version":1}"##,
            ScalarManaAmount::ControlledDefenderCombination,
        ),
        (
            r##"Vivi Ornitier"##,
            r##"{0}: Add X mana in any combination of {U} and/or {R}, where X is Vivi Ornitier's power. Activate only during your turn and only once each turn.
Whenever you cast a noncreature spell, put a +1/+1 counter on Vivi Ornitier and it deals 1 damage to each opponent."##,
            "2a79571481aad073382453b0b37562880f3eded9b0c782dcc96183f42627e133",
            &["activation.usage.once_per_turn", "mana.production.public_quantity"],
            r##"{"ability":{"costs":{"ability_id":"ab1","activation_conditions":[{"card_type":null,"kind":"controllers_turn","minimum":null}],"activation_limit":"once_per_turn","cost_text":"{0}","effect_text":"Add X mana in any combination of {U} and/or {R}, where X is Vivi Ornitier's power. Activate only during your turn and only once each turn.","life_payment":0,"line_index":0,"mana_cost":{"B":0,"C":0,"G":0,"GENERIC":0,"R":0,"U":0,"W":0},"modes":[{"bundle":{"B":0,"C":0,"G":1,"R":0,"U":0,"W":0}}],"oracle_line":"{0}: Add X mana in any combination of {U} and/or {R}, where X is Vivi Ornitier's power. Activate only during your turn and only once each turn.","sacrifice_source":false,"tap_source":false},"output":{"amount":{"binding_id":null,"characteristic":"power","coefficient":1,"history_fact":null,"kind":"scalar_effect_amount","origin":"source_characteristic","schema_version":1},"colors":["R","U"],"kind":"public_quantity_mana","restriction":null,"schema_version":1,"selection":"combination"}},"event":"activate","handler_id":"ability.activated.mana.public-quantity.v1","schema_version":1}"##,
            ScalarManaAmount::SourcePowerCombination,
        ),
    ];
    for (name, printed, pin, capabilities, authority, amount) in cases {
        let descriptor: Value = serde_json::from_str(authority).unwrap();
        let costs = &descriptor["ability"]["costs"];
        let meta = SourceMeta {
            ability_id: costs["ability_id"].as_str().unwrap().into(),
            line_index: u32::try_from(costs["line_index"].as_u64().unwrap()).unwrap(),
            oracle_line: costs["oracle_line"].as_str().unwrap().into(),
            cost_text: costs["cost_text"].as_str().unwrap().into(),
            effect_text: costs["effect_text"].as_str().unwrap().into(),
        };
        let record = CardRecord {
            oracle_id: "capture".into(), name: name.into(), layout: "normal".into(),
            oracle_text: printed.into(), ..Default::default()
        };
        let program = CardProgram {
            oracle_id: record.oracle_id.clone(), oracle_source_hash: pin.into(),
            faces: vec![FaceIR { face_id: "front".into(), oracle_text_hash: Some(pin.into()), ..Default::default() }],
            abilities: vec![AbilityIR {
                face_id: Some("front".into()),
                capability_dependencies: capabilities.iter().map(|cap| (*cap).into()).collect(),
                ..Default::default()
            }],
            ..Default::default()
        };
        let ability = &program.abilities[0];
        let ctx = LoweringContext::new(&record, &program, 6).for_ability(ability).unwrap();
        let check = |handler: &Value| {
            let raw = json!({
                "dynamic_mana_output":handler["ability"]["output"], "fixed_mana_outputs":[],
                "color_set_mana_output":null, "mana_spend_restriction":null,
                "tap_source":costs["tap_source"],"sacrifice_source":false,"life_payment":0
            });
            public_quantity_mana(&ctx, ability, handler, raw.as_object().unwrap(), &meta, super::catalog::zero_mana())
        };
        assert!(matches!(check(&descriptor).unwrap(), ManaOutput::Scalar { amount: actual, .. } if actual == amount));
        let mut wrong = descriptor.clone();
        wrong["ability"]["output"]["colors"] = json!(["R","W"]);
        assert!(check(&wrong).is_err());
        wrong = descriptor.clone();
        wrong["ability"]["costs"]["activation_limit"] = json!("twice_per_turn");
        assert!(check(&wrong).is_err());
    }
}

pub(super) fn public_quantity_mana(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    descriptor: &Value,
    raw: &Map<String, Value>,
    meta: &SourceMeta,
    mana: ManaCost,
) -> LoweringResult<ManaOutput> {
    if ctx.schema_version < 6 || !ability.has_capability(PUBLIC_QUANTITY_MANA_CAPABILITY) {
        return Err(LoweringError::native(
            "dynamic mana quantity requires schema-v6 public-quantity v1 authority",
        ));
    }
    let spec =
        parse_handler_envelope(descriptor, PUBLIC_QUANTITY, 1, None, "public-quantity mana")?;
    let costs = spec
        .get("costs")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("public-quantity mana descriptor missing costs"))?;
    let output = spec
        .get("output")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("public-quantity mana descriptor missing output"))?;
    let cost_mana = costs
        .get("mana_cost")
        .ok_or_else(|| LoweringError::native("public-quantity costs missing mana_cost"))?;
    let cost_mana_parsed = checked_mana_vector(cost_mana, true, "public-quantity mana_cost")?;
    if spec.get("output") != raw.get("dynamic_mana_output")
        || raw.get("fixed_mana_outputs") != Some(&json!([]))
        || raw.get("color_set_mana_output") != Some(&Value::Null)
        || raw.get("mana_spend_restriction").unwrap_or(&Value::Null)
            != output.get("restriction").unwrap_or(&Value::Null)
        || costs.get("ability_id").and_then(Value::as_str) != Some(meta.ability_id.as_str())
        || costs.get("line_index").and_then(Value::as_u64) != Some(u64::from(meta.line_index))
        || costs.get("oracle_line").and_then(Value::as_str) != Some(meta.oracle_line.as_str())
        || costs.get("cost_text").and_then(Value::as_str) != Some(meta.cost_text.as_str())
        || costs.get("effect_text").and_then(Value::as_str) != Some(meta.effect_text.as_str())
        || cost_mana_parsed != mana
        || costs.get("tap_source") != raw.get("tap_source")
        || costs.get("sacrifice_source") != raw.get("sacrifice_source")
        || costs.get("life_payment") != raw.get("life_payment")
    {
        return Err(LoweringError::native(
            "dynamic mana quantity descriptor and activation catalog disagree",
        ));
    }

    if let Some(restriction) = output.get("restriction").filter(|v| !v.is_null())
        && parse_source_bound_spend_restriction(ctx.schema_version, ability, meta, restriction)?.is_none()
    {
        parse_mana_spend_restriction(
            ctx.schema_version,
            restriction,
            true,
            ability.has_capability(RESTRICTED_MANA_CAPABILITY)
                || ability.has_capability(PUBLIC_QUANTITY_MANA_CAPABILITY),
        )?;
    }
    if output.get("selection").and_then(Value::as_str) == Some("combination") {
        use _np_rules_native::game::artifacts::activation::ScalarManaAmount;
        if let Some(output) = source_power_combination(ctx, ability, descriptor, meta, mana)? {
            return Ok(output);
        }
        if let Some(output) = defender_combination(ctx, ability, descriptor, meta, mana)? {
            return Ok(output);
        }
        // Basic land type combinations are inherently bounded by the five types.
        let expected = json!({
            "handler_id":PUBLIC_QUANTITY, "event":"activate", "schema_version":1,
            "ability": {
                "costs": {
                    "ability_id":meta.ability_id,"line_index":meta.line_index,
                    "cost_text":"{T}","oracle_line":meta.oracle_line,
                    "effect_text":"Add X mana in any combination of colors, where X is the number of basic land types among lands you control.",
                    "mana_cost":mana_cost_to_json(mana),"tap_source":true,
                    "sacrifice_source":false,"life_payment":0,
                    "modes":[{"bundle":{"B":0,"C":0,"G":1,"R":0,"U":0,"W":0}}]
                },
                "output":{
                    "kind":"public_quantity_mana","schema_version":1,
                    "colors":["B","G","R","U","W"],"selection":"combination","restriction":null,
                    "amount":{
                        "schema_version":2,"scope":"controller_zone","counter_name":null,
                        "exclude_attached_object":false,"exclude_source":false,"mana_colors":[],
                        "multiplier":1,"offset":0,"reduction":"distinct_basic_land_types",
                        "query":{
                            "colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,
                            "excluded_types":[],"include_phased_out":false,"keywords_all":[],
                            "known_to_actor":null,"owner":null,"subtypes_all":[],"supertypes_all":[],
                            "tapped":null,"token":null,"types_all":["land"],
                            "types_any":[],"zones":["battlefield"]
                        }
                    }
                }
            }
        });
        if descriptor != &expected || mana_is_nonzero(mana) {
            return Err(LoweringError::native("dynamic mana selection requires exact basic-land domain"));
        }
        return Ok(ManaOutput::Scalar {
            amount: ScalarManaAmount::BasicLandTypeCombination,
            domain: ManaColorDomain::FixedColors(ManaColor::ALL[..5].to_vec()),
            per_unit: 1,
        });
    }

    let amount = output
        .get("amount")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("dynamic mana quantity missing amount object"))?;
    if let Some(output) = board::source_counter_sacrifice_quantity(descriptor, meta, mana) {
        output.validate().map_err(LoweringError::native)?;
        return Ok(output);
    }
    let mana_output = match amount.get("kind").and_then(Value::as_str) {
        Some("opponents_attacked_this_turn")
            if output.get("selection").and_then(Value::as_str) == Some("choose_one")
                && output.get("colors") == Some(&json!(["B","G","R","U","W"])) =>
        {
            use _np_rules_native::game::artifacts::activation::ScalarManaAmount;
            use _np_rules_native::game::artifacts::quantity::{QueryDomain, QueryQuantity, QueryReduction, TurnMetric};
            let expected = json!({"kind":"public_quantity_mana","schema_version":1,
                "selection":"choose_one","restriction":null,"colors":["B","G","R","U","W"],
                "amount":{"kind":"opponents_attacked_this_turn","schema_version":1}});
            if expected.as_object() != Some(output)
                || !ability.has_capability("quantity_expression.opponents_attacked_this_turn")
                || mana_is_nonzero(mana) || meta.cost_text != "{T}"
                || raw.get("tap_source") != Some(&json!(true))
                || raw.get("sacrifice_source") != Some(&json!(false))
                || raw.get("life_payment") != Some(&json!(0))
                || meta.effect_text != "Choose a color. Add an amount of mana of that color equal to the number of opponents you attacked this turn."
            {
                return Err(LoweringError::native("chosen-color attack-history mana differs from its exact producer"));
            }
            ManaOutput::Scalar {
                amount: ScalarManaAmount::Quantity { quantity: QueryQuantity {
                    domain: QueryDomain::TurnHistory(TurnMetric::OpponentsAttacked),
                    predicate: Default::default(), reduction: QueryReduction::Count,
                }},
                domain: ManaColorDomain::FixedColors(ManaColor::ALL[..5].to_vec()),
                per_unit: 1,
            }
        }
        Some("controlled_land_subtype_pair_mana") => {
            if !ability.has_capability(CONTROLLED_LAND_SUBTYPE_PAIR_CAPABILITY) {
                return Err(LoweringError::native(
                    "controlled_land_subtype_pair_mana lacks capability proof",
                ));
            }
            let raw_subtypes = amount
                .get("land_subtypes")
                .and_then(Value::as_array)
                .ok_or_else(|| {
                    LoweringError::native(
                        "controlled_land_subtype_pair_mana missing land_subtypes array",
                    )
                })?;
            if raw_subtypes.len() != 2 {
                return Err(LoweringError::native(
                    "controlled_land_subtype_pair_mana requires exactly two land subtypes",
                ));
            }
            let s0 = exact_str(&raw_subtypes[0], "land_subtypes[0]")?.to_ascii_lowercase();
            let s1 = exact_str(&raw_subtypes[1], "land_subtypes[1]")?.to_ascii_lowercase();
            let enhanced = exact_u32(
                amount.get("enhanced_amount").unwrap_or(&Value::Null),
                "enhanced_amount",
            )?;
            let color = parse_single_fixed_color(output, "controlled_land_subtype_pair_mana")?;
            let mut bundle = [0u32; 6];
            bundle[color.index()] = enhanced;
            ManaOutput::ControlledLandSubtypePair {
                subtypes: [s0, s1],
                output: bundle,
            }
        }
        Some("controlled_creature_threshold_mana") => {
            if !ability.has_capability(CONTROLLED_CREATURE_THRESHOLD_CAPABILITY) {
                return Err(LoweringError::native(
                    "controlled_creature_threshold_mana lacks capability proof",
                ));
            }
            let minimum_count = exact_u32(
                amount.get("minimum_creatures").unwrap_or(&Value::Null),
                "minimum_creatures",
            )?;
            let bundle = if let Some(raw_bundle) = amount.get("output").filter(|v| !v.is_null()) {
                parse_color_bundle(raw_bundle)?
            } else if let Some(raw_enhanced) =
                amount.get("enhanced_amount").filter(|v| !v.is_null())
            {
                let color = parse_single_fixed_color(output, "controlled_creature_threshold_mana")?;
                let enhanced = exact_u32(raw_enhanced, "enhanced_amount")?;
                let mut out = [0u32; 6];
                out[color.index()] = enhanced;
                out
            } else if board::is_four_creature_green_threshold(descriptor, meta, mana) {
                [0, 0, 0, 0, 2, 0]
            } else {
                return Err(LoweringError::native(
                    "controlled_creature_threshold_mana missing explicit output bundle or enhanced_amount",
                ));
            };
            let predicate = match amount.get("predicate").filter(|v| !v.is_null()) {
                None => None,
                Some(raw_pred) => Some(lower_object_predicate_ext(
                    raw_pred,
                    Some(&[Zone::Battlefield]),
                    Some(ControllerRelation::ContextController),
                    Some(false),
                    ctx.schema_version,
                    true,
                    false,
                    false,
                )?),
            };
            ManaOutput::ControlledCreatureThreshold {
                minimum_count,
                output: bundle,
                predicate,
            }
        }
        Some("public_board_mana") if output.get("schema_version").and_then(Value::as_u64) == Some(16) =>
            board::lower_public_board_mana(ability, descriptor, meta, mana)?,
        Some("public_board_mana") => {
            let query_value = amount
                .get("quantity")
                .or_else(|| amount.get("query"))
                .ok_or_else(|| {
                    LoweringError::native(
                        "public_board_mana {fact, names} lacks a QueryQuantity representation for ManaOutput::PublicBoard",
                    )
                })?;
            let quantity = lower_public_query(query_value, ctx.schema_version)?;
            let color = parse_single_fixed_color(output, "public_board_mana")?;
            let per_unit = match amount.get("per_unit").filter(|v| !v.is_null()) {
                None => 1,
                Some(val) => exact_u32(val, "public_board_mana.per_unit")?,
            };
            ManaOutput::PublicBoard {
                quantity,
                color,
                per_unit,
            }
        }
        Some("opponents_attacked_this_turn") => {
            let color = parse_single_fixed_color(output, "opponents_attacked_this_turn")?;
            let per_opponent = match amount.get("per_opponent").filter(|v| !v.is_null()) {
                None => 1,
                Some(val) => exact_u32(val, "opponents_attacked_this_turn.per_opponent")?,
            };
            ManaOutput::OpponentsAttackedThisTurn {
                color,
                per_opponent,
            }
        }
        Some("public_query_effect_amount") => {
            let query_value = amount.get("quantity").ok_or_else(|| {
                LoweringError::native("public_query_effect_amount dynamic mana missing quantity")
            })?;
            let quantity = lower_public_query(query_value, ctx.schema_version)?;
            ManaOutput::Quantity { quantity }
        }
        Some("scalar_effect_amount") => {
            scalar::lower_scalar_mana_output(ctx, ability, output, amount, costs)?
        }
        _ if spec["output"]["amount"] == json!({
            "scope":"source_counter","counter_name":null,"exclude_attached_object":false,
            "exclude_source":false,"mana_colors":[],"multiplier":1,"offset":0,
            "query":null,"reduction":"total_counters","schema_version":2,
        }) && ability.has_capability("quantity_expression.public_counter_total") => {
            use _np_rules_native::game::artifacts::activation::ScalarManaAmount;
            use _np_rules_native::game::artifacts::quantity::{QueryDomain, QueryQuantity, QueryReduction};
            let color = parse_single_fixed_color(output, "source total counter mana")?;
            let Some(symbol) = output["colors"].get(0).and_then(Value::as_str) else {
                return Err(LoweringError::native("source counter mana lacks its printed output color"));
            };
            if output.len() != 6 || output["schema_version"] != 1 || output["kind"] != "public_quantity_mana"
                || !meta.effect_text.starts_with(&format!("Add {{{symbol}}} for each counter on "))
            {
                return Err(LoweringError::native("source counter mana differs from its printed output"));
            }
            ManaOutput::Scalar {
                amount: ScalarManaAmount::Quantity { quantity: QueryQuantity {
                    domain:QueryDomain::SourceTotalCounters,
                    predicate:Default::default(), reduction:QueryReduction::Count,
                }},
                domain:ManaColorDomain::FixedColors(vec![color]), per_unit:1,
            }
        }
        _ if amount.get("scope").and_then(Value::as_str) == Some("source_counter")
            && amount.get("counter_name").and_then(Value::as_str) == Some("time") =>
        {
            use _np_rules_native::game::artifacts::activation::ScalarManaAmount;
            let expected = json!({"kind":"public_quantity_mana","schema_version":1,
                "selection":"fixed","restriction":null,"colors":["C"],
                "amount":{"scope":"source_counter","counter_name":"time","schema_version":1,
                    "exclude_attached_object":false,"exclude_source":false,"query":null}});
            if expected.as_object() != Some(output) || meta.cost_text != "{T}"
                || meta.effect_text != "Add an amount of {C} equal to the number of time counters on this artifact."
                || mana_is_nonzero(mana) || raw.get("tap_source") != Some(&json!(true))
                || raw.get("sacrifice_source") != Some(&json!(false))
                || raw.get("life_payment") != Some(&json!(0))
            {
                return Err(LoweringError::native("time-counter mana differs from its printed producer"));
            }
            ManaOutput::Scalar {
                amount: ScalarManaAmount::Quantity {
                    quantity: lower_public_query(&expected["amount"], ctx.schema_version)?,
                },
                domain: ManaColorDomain::FixedColors(vec![ManaColor::Colorless]),
                per_unit: 1,
            }
        }
        _ if amount.contains_key("query") => {
            let quantity = lower_public_query(
                output.get("amount").expect("checked Some"),
                ctx.schema_version,
            )?;
            ManaOutput::Quantity { quantity }
        }
        other => {
            let kind = other.unwrap_or("unknown");
            return Err(LoweringError::native(format!(
                "dynamic mana amount {kind:?} has no QueryQuantity representation in artifacts::ManaOutput"
            )));
        }
    };
    mana_output.validate().map_err(LoweringError::native)?;
    Ok(mana_output)
}

/// Strictly parsed `ability.activated.mana.selected-cost.v3` payload bound to
/// an activated mana ability's descriptor and selected object cost.
#[derive(Clone, Debug, PartialEq)]
pub(super) struct ParsedSelectedCostMana {
    pub(super) mana_cost: ManaCost,
    pub(super) tap_source: bool,
    pub(super) sacrifice_source: bool,
    pub(super) life_payment: u32,
    pub(super) choices: Vec<ObjectCost>,
    pub(super) output: ManaOutput,
    pub(super) spend_restriction: Option<ManaSpendRestriction>,
}

/// Rejects any selected cost outside tap/sacrifice or any non-excluding selected
/// payment that could reuse the physical source already tapped or sacrificed by
/// the base activation cost.
fn check_selected_cost_payment_reuse(
    tap_source: bool,
    sacrifice_source: bool,
    choices: &[ObjectCost],
) -> LoweringResult<()> {
    for choice in choices {
        match choice {
            ObjectCost::TapOther { .. } => {}
            ObjectCost::TapMultiple { .. } => {
                if tap_source {
                    return Err(LoweringError::native(
                        "selected-cost mana cannot combine tap_source with a non-excluding tap-multiple cost",
                    ));
                }
            }
            ObjectCost::Sacrifice { .. } => {
                if sacrifice_source {
                    return Err(LoweringError::native(
                        "selected-cost mana cannot combine sacrifice_source with a non-excluding sacrifice cost",
                    ));
                }
            }
            ObjectCost::Selected { term } => match term.operation {
                SelectedOperation::Tap => {
                    if tap_source && term.source_relation != SourceRelation::Another {
                        return Err(LoweringError::native(
                            "selected-cost mana cannot reuse the tapped source as its selected tap payment",
                        ));
                    }
                }
                SelectedOperation::Sacrifice => {
                    if sacrifice_source && term.source_relation != SourceRelation::Another {
                        return Err(LoweringError::native(
                            "selected-cost mana cannot reuse the sacrificed source as its selected sacrifice payment",
                        ));
                    }
                }
                SelectedOperation::Discard if choices.len() == 1 && term.is_discard()
                    && term.count == 1 && term.source_relation == SourceRelation::Eligible => {}
                SelectedOperation::Discard
                | SelectedOperation::Exile
                | SelectedOperation::ReturnToOwnerHand => {
                    return Err(LoweringError::native(
                        "selected-cost mana only admits tap or sacrifice selected payments",
                    ));
                }
            },
            _ => {
                return Err(LoweringError::native(
                    "selected-cost mana only admits tap or sacrifice selected payments",
                ));
            }
        }
    }
    Ok(())
}

fn reject_unported_selected_cost_mana_riders(
    ability: &AbilityIR,
    raw: &Map<String, Value>,
) -> LoweringResult<()> {
    if raw.get("mana_ability") != Some(&json!(true))
        || raw.get("sorcery_speed") != Some(&json!(false))
        || !ability.effects.is_empty()
        || ability.target_schema.is_some()
        || raw.get("color_set_mana_output") != Some(&Value::Null)
        || raw.get("dynamic_mana_output") != Some(&Value::Null)
        || raw
            .get("fixed_mana_result")
            .is_some_and(|v| !v.is_null())
        || raw
            .get("source_counter_removal_cost")
            .is_some_and(|v| !v.is_null())
        || raw
            .get("energy_payment")
            .is_some_and(|v| v.as_u64().is_some_and(|n| n > 0))
        || raw.get("activation_limit").is_some_and(|v| !v.is_null())
        || raw
            .get("activation_conditions")
            .is_some_and(|v| v.as_array().is_some_and(|a| !a.is_empty()))
        || raw
            .get("mana_cost_options")
            .is_some_and(|v| v.as_array().is_some_and(|a| !a.is_empty()))
        || raw.get("exile_source").is_some_and(|v| v != &json!(false))
        || raw.get("discard_source").is_some_and(|v| v != &json!(false))
        || raw.get("untap_source").is_some_and(|v| v != &json!(false))
        || raw.get("loyalty_delta").is_some_and(|v| !v.is_null())
        || raw.get("crew_threshold").is_some_and(|v| !v.is_null())
        || raw
            .get("uncompiled_costs")
            .is_some_and(|v| v.as_array().is_some_and(|a| !a.is_empty()))
    {
        return Err(LoweringError::native(
            "selected-cost mana carries an unported timing, target, effect, or payment rider",
        ));
    }
    Ok(())
}

#[allow(clippy::too_many_arguments)]
fn lower_selected_cost_mana_result(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    descriptor: &Value,
    raw: &Map<String, Value>,
    meta: &SourceMeta,
    mana: ManaCost,
    tap_source: bool,
    sacrifice_source: bool,
    life_payment: u32,
) -> LoweringResult<(ManaOutput, Option<u32>)> {
    if !ability.has_capability(FIXED_MANA_OUTPUT_CAPABILITY) {
        return Err(LoweringError::native(
            "selected-cost mana lacks fixed-output capability proof",
        ));
    }
    let parsed = parse_selected_cost_mana_v3(ctx.schema_version, ability, descriptor, meta)?;
    let spec = descriptor
        .get("ability")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("selected-cost mana descriptor missing ability body"))?;
    reject_unported_selected_cost_mana_riders(ability, raw)?;
    if parsed.mana_cost != mana
        || parsed.tap_source != tap_source
        || parsed.sacrifice_source != sacrifice_source
        || parsed.life_payment != life_payment
        || raw.get("choices") != spec.get("choices")
        || raw.get("fixed_mana_outputs") != spec.get("modes")
        || raw.get("mana_spend_restriction").unwrap_or(&Value::Null)
            != spec.get("spend_restriction").unwrap_or(&Value::Null)
    {
        return Err(LoweringError::native(
            "selected-cost mana descriptor and activation catalog disagree",
        ));
    }
    if let (Some(raw_choices), Some(schema_choices)) = (
        spec.get("choices").and_then(Value::as_array),
        ability
            .cost_schema
            .as_ref()
            .and_then(|schema| schema.get("choices")),
    ) {
        let mut compacts = Vec::with_capacity(raw_choices.len());
        for entry in raw_choices {
            let choice = entry.as_object().ok_or_else(|| {
                LoweringError::native("selected-cost mana v3 choice entry must be an object")
            })?;
            compacts.push(expected_compact_choice(choice));
        }
        if schema_choices != &Value::Array(compacts) {
            return Err(LoweringError::native(
                "selected-cost mana choices differ from the bound cost_schema",
            ));
        }
    }
    if let Some(restriction) = parsed.spend_restriction.as_ref() {
        restriction.validate().map_err(LoweringError::native)?;
    }
    check_selected_cost_payment_reuse(tap_source, sacrifice_source, &parsed.choices)?;
    Ok((parsed.output, None))
}

/// Parses and validates a closed `ability.activated.mana.selected-cost.v3`
/// handler envelope against the bound source metadata and capability proofs.
pub(super) fn parse_selected_cost_mana_v3(
    schema_version: u16,
    ability: &AbilityIR,
    descriptor: &Value,
    meta: &SourceMeta,
) -> LoweringResult<ParsedSelectedCostMana> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "selected-cost mana v3 requires schema-v6",
        ));
    }
    let spec = parse_handler_envelope(descriptor, SELECTED_COST_V3, 3, None, "selected-cost mana")?;
    let has_spend_restriction = spec.contains_key("spend_restriction");
    let expected_len = SELECTED_COST_V3_REQUIRED_KEYS.len() + usize::from(has_spend_restriction);
    if spec.len() != expected_len
        || !SELECTED_COST_V3_REQUIRED_KEYS
            .iter()
            .all(|key| spec.contains_key(*key))
    {
        return Err(LoweringError::native(
            "selected-cost mana v3 ability body has unexpected or missing keys",
        ));
    }
    if spec["ability_id"].as_str() != Some(meta.ability_id.as_str())
        || spec["line_index"].as_u64() != Some(u64::from(meta.line_index))
        || spec["oracle_line"].as_str() != Some(meta.oracle_line.as_str())
        || spec["cost_text"].as_str() != Some(meta.cost_text.as_str())
        || spec["effect_text"].as_str() != Some(meta.effect_text.as_str())
    {
        return Err(LoweringError::native(
            "selected-cost mana v3 descriptor and activation catalog disagree",
        ));
    }
    let mana_cost = checked_mana_vector(&spec["mana_cost"], true, "selected-cost mana_cost")?;
    let tap_source = exact_bool(&spec["tap_source"], "selected-cost tap_source")?;
    let sacrifice_source = exact_bool(&spec["sacrifice_source"], "selected-cost sacrifice_source")?;
    let life_payment = exact_u32(&spec["life_payment"], "selected-cost life_payment")?;
    let raw_choices = spec["choices"].as_array().ok_or_else(|| {
        LoweringError::native("selected-cost mana v3 choices must be an array")
    })?;
    if raw_choices.is_empty() {
        return Err(LoweringError::native(
            "selected-cost mana v3 requires at least one selected cost choice",
        ));
    }
    let mut choices = Vec::with_capacity(raw_choices.len());
    for entry in raw_choices {
        let choice = entry.as_object().ok_or_else(|| {
            LoweringError::native("selected-cost mana v3 choice entry must be an object")
        })?;
        let (_, object_cost) = lower_single_selected_choice(ability, choice, schema_version)?;
        choices.push(object_cost);
    }
    let output = lower_fixed_modes(&spec["modes"])?;
    output.validate().map_err(LoweringError::native)?;
    let spend_restriction = match spec.get("spend_restriction").filter(|v| !v.is_null()) {
        None => None,
        Some(restriction) => Some(parse_mana_spend_restriction(
            schema_version,
            restriction,
            true,
            ability.has_capability(RESTRICTED_MANA_CAPABILITY),
        )?),
    };
    Ok(ParsedSelectedCostMana {
        mana_cost,
        tap_source,
        sacrifice_source,
        life_payment,
        choices,
        output,
        spend_restriction,
    })
}

const ACTIVATION_COST_FIXED_V1: &str = "modification.activation-cost.fixed-generic.v1";
const ACTIVATION_COST_TARGETED_V2: &str = "modification.activation-cost.targeted-generic.v2";
const ACTIVATION_COST_PUBLIC_QUANTITY_V3: &str = "modification.activation-cost.public-quantity.v3";

fn parse_activation_ability_scope(raw: &str) -> Option<ActivationAbilityScope> {
    match raw {
        "all" => Some(ActivationAbilityScope::All),
        "equip" => Some(ActivationAbilityScope::Equip),
        "nonmana" => Some(ActivationAbilityScope::Nonmana),
        "cycling" => Some(ActivationAbilityScope::Cycling),
        "ninjutsu" => Some(ActivationAbilityScope::Ninjutsu),
        "boast" => Some(ActivationAbilityScope::Boast),
        "room_unlock" => Some(ActivationAbilityScope::RoomUnlock),
        _ => None,
    }
}

fn parse_activation_controller_relation(raw: &str) -> Option<AffectedSpellController> {
    match raw {
        "source_controller" => Some(AffectedSpellController::SourceController),
        "source_opponents" => Some(AffectedSpellController::Opponents),
        "any" => Some(AffectedSpellController::AllPlayers),
        _ => None,
    }
}

fn parse_activation_subject_relation(raw: &str) -> Option<ActivationSubjectRelation> {
    match raw {
        "any" => Some(ActivationSubjectRelation::Any),
        "query" => Some(ActivationSubjectRelation::Query),
        "other_equipment" => Some(ActivationSubjectRelation::OtherEquipment),
        "enchanted_object" => Some(ActivationSubjectRelation::EnchantedObject),
        _ => None,
    }
}

fn parse_activation_target_relation(raw: &str) -> Option<ActivationTargetRelation> {
    match raw {
        "source" => Some(ActivationTargetRelation::Source),
        "attached" => Some(ActivationTargetRelation::Attached),
        "query" => Some(ActivationTargetRelation::Query),
        _ => None,
    }
}

fn modifier_is_fixed_boast_count(
    ability: &AbilityIR,
    scope: ActivationAbilityScope,
    handler: &Value,
    modifier: &Map<String, Value>,
    multiplier: &Value,
) -> bool {
    let Some([query]) = multiplier.get("queries").and_then(Value::as_array).map(Vec::as_slice) else {
        return false;
    };
    scope == ActivationAbilityScope::Boast
        && ability.has_capability("activation.boast.fixed_restrictions")
        && ability.has_capability("activation.mana_cost.public_quantity")
        && ability.handlers.len() == 1
        && ability.cost_schema.is_none() && ability.event_condition.is_none()
        && ability.destination.is_none() && ability.trigger_limit.is_none() && ability.modes.is_empty()
        && handler.as_object().is_some_and(|fields| fields.len() == 4)
        && handler["event"] == "activation.mana_cost.modify"
        && modifier.len() == 8
        && modifier["predicate"]["zones"] == json!([])
        && query.as_object().is_some_and(|fields| fields.len() == 3)
        && query["scope"] == "controller_zone" && query["schema_version"] == 1
        && query["query"]["zones"] == json!(["battlefield"])
        && multiplier == &json!({
            "color":null, "counter_name":null, "kind":"object_count", "maximum":null, "minimum":null,
            "queries":[query], "require_all":false, "schema_version":2, "turn_fact":null,
        })
}

/// Lower static `activation.mana_cost.modify` envelopes (`fixed-generic.v1`,
/// `targeted-generic.v2`, and `public-quantity.v3` source-power reductions).
///
/// Scopes without a dedicated runtime tag fail closed.
pub(super) fn lower_activation_cost_modifier(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ctx.schema_version < 6 || ability.active_zone != "battlefield"
        || !ability.effects.is_empty() || ability.target_schema.is_some()
    {
        return Ok(None);
    }
    if ability.event == "activation.cost.modify" {
        let expected=json!({
            "event":"activation.cost.modify","handler_id":"modification.activation.loyalty-cost.v1",
            "schema_version":1,"affected_controller":"opponent",
            "adjustment_kind":"generic_mana_increase","amount":1,
        });
        if ability.handlers != [expected]
            || !ability.has_capability("activation.loyalty_cost.modifier_detection")
            || ability.event_condition.is_some() || ability.cost_schema.is_some()
            || ability.destination.is_some() || ability.trigger_limit.is_some() || !ability.modes.is_empty()
        {
            return Ok(None);
        }
        let modifier = ActivationCostModifier {
            ability_scope:ActivationAbilityScope::Loyalty, affected_controller:AffectedSpellController::Opponents,
            subject_relation:ActivationSubjectRelation::Query,
            predicate:_np_rules_native::game::artifacts::ObjectPredicate {
                zones:vec![Zone::Battlefield],types_all:vec![CardType::Planeswalker],..Default::default()
            },
            generic_increase:1,generic_reduction:0,minimum_mana:0,source_is_provider:false,
            target_condition:None,scale_by_source_power:false,scale_by_controlled_count:None,
        };
        modifier.validate().map_err(LoweringError::native)?;
        return Ok(Some(AbilityKind::ActivationCost { modifier }));
    }
    if ability.event != "activation.mana_cost.modify" {
        return Ok(None);
    }
    let Some(handler_row) = ability.handlers.iter().find(|row| {
        matches!(
            row.get("handler_id").and_then(Value::as_str),
            Some(
                ACTIVATION_COST_FIXED_V1
                    | ACTIVATION_COST_TARGETED_V2
                    | ACTIVATION_COST_PUBLIC_QUANTITY_V3
            )
        )
    }) else {
        return Ok(None);
    };
    let Some(handler) = handler_row.get("handler_id").and_then(Value::as_str) else {
        return Ok(None);
    };
    let expected_version = match handler {
        ACTIVATION_COST_FIXED_V1 => 1u64,
        ACTIVATION_COST_TARGETED_V2 => 2u64,
        ACTIVATION_COST_PUBLIC_QUANTITY_V3 => 3u64,
        _ => return Ok(None),
    };
    if handler_row.get("schema_version").and_then(Value::as_u64) != Some(expected_version) {
        return Ok(None);
    }
    let Some(mod_map) = handler_row.get("modifier").and_then(Value::as_object) else {
        return Ok(None);
    };
    if mod_map.get("schema_version").and_then(Value::as_u64) != Some(expected_version) {
        return Ok(None);
    }
    let Some(ability_scope) = mod_map
        .get("ability_scope")
        .and_then(Value::as_str)
        .and_then(parse_activation_ability_scope)
    else {
        return Ok(None);
    };
    if ability_scope == ActivationAbilityScope::RoomUnlock
        && (handler != ACTIVATION_COST_FIXED_V1 || ability.handlers.len() != 1
            || !ability.has_capability("activation.mana_cost.static_generic")
            || ability.cost_schema.is_some() || ability.event_condition.is_some()
            || ability.destination.is_some() || ability.trigger_limit.is_some() || !ability.modes.is_empty()
            || handler_row.as_object().is_none_or(|fields| fields.len() != 4)
            || handler_row["event"] != "activation.mana_cost.modify"
            || mod_map.len() != 7)
    {
        return Ok(None);
    }
    let Some(affected_controller) = mod_map
        .get("controller_relation")
        .and_then(Value::as_str)
        .and_then(parse_activation_controller_relation)
    else {
        return Ok(None);
    };
    let Some(subject_relation) = mod_map
        .get("subject_relation")
        .and_then(Value::as_str)
        .and_then(parse_activation_subject_relation)
    else {
        return Ok(None);
    };
    let Some(adj) = mod_map.get("generic_adjustment").and_then(Value::as_i64) else {
        return Ok(None);
    };
    if adj == 0 {
        return Ok(None);
    }
    let (generic_reduction, generic_increase) = if adj < 0 {
        let Ok(amount) = u16::try_from(adj.unsigned_abs()) else {
            return Ok(None);
        };
        (amount, 0u16)
    } else {
        let Ok(amount) = u16::try_from(adj) else {
            return Ok(None);
        };
        (0u16, amount)
    };
    let Some(min_raw) = mod_map.get("minimum_mana").and_then(Value::as_u64) else {
        return Ok(None);
    };
    let Ok(minimum_mana) = u16::try_from(min_raw) else {
        return Ok(None);
    };
    let Some(pred_value) = mod_map.get("predicate") else {
        return Ok(None);
    };
    let predicate = lower_object_predicate_ext(
        pred_value,
        Some(&[Zone::Battlefield]),
        None,
        None,
        ctx.schema_version,
        true,
        false,
        false,
    )?;

    if ability_scope == ActivationAbilityScope::Ninjutsu
        && (handler != ACTIVATION_COST_FIXED_V1
            || !ability.has_capability("activation.mana_cost.static_generic")
            || ability.handlers.len() != 1
            || ability.cost_schema.is_some() || ability.event_condition.is_some()
            || ability.destination.is_some() || ability.trigger_limit.is_some() || !ability.modes.is_empty()
            || handler_row.as_object().is_none_or(|row| row.len() != 4)
            || handler_row["event"] != "activation.mana_cost.modify"
            || mod_map.len() != 7
            || pred_value.get("zones") != Some(&json!([])))
    {
        return Ok(None);
    }
    let (source_is_provider, target_condition) = if handler == ACTIVATION_COST_TARGETED_V2 {
        let Some(sip) = mod_map.get("source_is_provider").and_then(Value::as_bool) else {
            return Ok(None);
        };
        let Some(tc_map) = mod_map.get("target_condition").and_then(Value::as_object) else {
            return Ok(None);
        };
        let Some(relation) = tc_map
            .get("relation")
            .and_then(Value::as_str)
            .and_then(parse_activation_target_relation)
        else {
            return Ok(None);
        };
        let Some(tc_ctrl) = tc_map
            .get("controller_relation")
            .and_then(Value::as_str)
            .and_then(parse_activation_controller_relation)
        else {
            return Ok(None);
        };
        let Some(tc_pred_value) = tc_map.get("predicate") else {
            return Ok(None);
        };
        let tc_pred = lower_object_predicate_ext(
            tc_pred_value,
            Some(&[Zone::Battlefield]),
            None,
            None,
            ctx.schema_version,
            true,
            false,
            false,
        )?;
        (
            sip,
            Some(ActivationTargetCondition {
                relation,
                controller_relation: tc_ctrl,
                predicate: tc_pred,
            }),
        )
    } else {
        (false, None)
    };

    let mut scale_by_controlled_count = None;
    let mut scale_by_source_power = false;
    if handler == ACTIVATION_COST_PUBLIC_QUANTITY_V3 {
        let Some(multiplier) = mod_map.get("multiplier") else {
            return Ok(None);
        };
        if modifier_is_fixed_boast_count(ability, ability_scope, handler_row, mod_map, multiplier) {
            let query = &multiplier["queries"][0]["query"];
            scale_by_controlled_count = Some(lower_object_predicate_ext(
                query, Some(&[Zone::Battlefield]), Some(ControllerRelation::ContextController),
                Some(false), ctx.schema_version, false, false, false,
            )?);
        } else if multiplier.get("kind").and_then(Value::as_str) == Some("source_power")
            && generic_increase == 0 && ability_scope != ActivationAbilityScope::Boast
        {
            scale_by_source_power = true;
        } else {
            return Ok(None);
        }
    }
    if ability_scope == ActivationAbilityScope::Boast && scale_by_controlled_count.is_none() {
        return Ok(None);
    }

    let modifier = ActivationCostModifier {
        ability_scope,
        affected_controller,
        subject_relation,
        predicate,
        generic_reduction,
        generic_increase,
        minimum_mana,
        source_is_provider,
        target_condition,
        scale_by_source_power,
        scale_by_controlled_count,
    };
    modifier.validate().map_err(LoweringError::native)?;
    Ok(Some(AbilityKind::ActivationCost { modifier }))
}

#[cfg(test)]
mod selected_cost_v3_tests {
    use super::*;
    use _np_rules_native::game::artifacts::selected_cost::{
        PayerAccess, SelectedCost, SelectedOperation, SourceRelation,
    };

    fn test_ability(caps: &[&str]) -> AbilityIR {
        AbilityIR {
            key: "test:ability:ab1".to_string(),
            ability_id: "ability:ab1".to_string(),
            face_id: Some("front".to_string()),
            event: "activate".to_string(),
            active_zone: "battlefield".to_string(),
            destination: None,
            trust_level: "strict".to_string(),
            requires_arbiter: false,
            coverage: Vec::new(),
            capability_dependencies: caps.iter().map(|s| (*s).to_string()).collect(),
            effects: Vec::new(),
            modes: Vec::new(),
            handlers: Vec::new(),
            target_schema: None,
            cost_schema: None,
            event_condition: None,
            trigger_limit: None,
            provenance: json!({}),
        }
    }


    #[test]
    fn live_color_mana_binds_zone_selection_and_source() {
        let record = crate::lowering::input::CardRecord::default();
        let program = crate::lowering::input::CardProgram::default();
        let prices = ManaCost { generic: 0, colored: [0; 6] };
        let ability = test_ability(&["mana.activated.color_set"]);
        for (effect, zone, types_all, types_any, selection) in [
            ("For each color among permanents you control, add one mana of that color.", "battlefield", json!([]), json!([]), "one_each"),
            ("Choose a color of a card in your graveyard. Add one mana of that color.", "graveyard", json!([]), json!([]), "choose_one"),
            ("Add one mana of any color among legendary creatures and planeswalkers you control.", "battlefield", json!([]), json!(["creature", "planeswalker"]), "choose_one"),
            ("Add one mana of any color among legendary permanents you control.", "battlefield", json!([]), json!([]), "choose_one"),
            ("Add one mana of any color among legendary creature cards in your graveyard.", "graveyard", json!(["creature"]), json!([]), "choose_one"),
            ("Choose a color of a permanent you control. Add one mana of that color.", "battlefield", json!([]), json!([]), "choose_one"),
        ] {
            let meta = test_meta("{T}", effect, &format!("{{T}}: {effect}"));
            let query = json!({
                "zones":[zone], "controller":null, "owner":null, "types_all":types_all,
                "types_any":types_any, "excluded_types":[], "subtypes_all":[],
                "supertypes_all": if effect.contains("legendary") { json!(["legendary"]) } else { json!([]) },
                "colors_all":[], "colors_any":[], "keywords_all":[], "known_to_actor":true,
                "exclude_ref":null, "include_phased_out":false, "tapped":null, "token":null
            });
            let desc = json!({
                "handler_id":"ability.activated.mana.color-set.v1", "event":"activate", "schema_version":1,
                "ability": {
                    "ability_id":"ab1", "line_index":0, "oracle_line":meta.oracle_line,
                    "cost_text":"{T}", "life_payment":0, "tap_source":true, "sacrifice_source":false,
                    "effect_text":effect, "mana_cost":zero_mana_json(), "selection":selection,
                    "relation": if zone=="graveyard" { "owner" } else { "controller" }, "query":query
                }
            });
            let raw = json!({"fixed_mana_outputs":[], "dynamic_mana_output":null,
                "mana_spend_restriction":null, "color_set_mana_output":desc["ability"]});
            let run = |version, a: &AbilityIR, descriptor: &Value, catalog: &Value| {
                lower_mana_result(&LoweringContext::new(&record, &program, version), a,
                    descriptor, catalog.as_object().unwrap(), &meta, prices, true, false, 0)
            };
            let (out, damage) = run(6, &ability, &desc, &raw).unwrap();
            assert_eq!(damage, None);
            assert_eq!(matches!(out, ManaOutput::OneEachFromDomain { .. }), selection == "one_each");
            assert!(run(5, &ability, &desc, &raw).is_err());
            assert!(run(6, &test_ability(&[]), &desc, &raw).is_err());
            let mut bad = desc.clone();
            bad["ability"]["query"]["include_phased_out"] = json!(true);
            let mut changed = raw.clone();
            changed["color_set_mana_output"] = bad["ability"].clone();
            assert!(run(6, &ability, &bad, &changed).is_err());
            assert!(run(6, &ability, &desc, &changed).is_err());
            changed = raw.clone();
            changed["mana_spend_restriction"] = json!("creature_spell");
            assert!(run(6, &ability, &desc, &changed).is_err());
        }
    }

    #[test]
    fn fixed_mana_aftermath_requires_both_exact_counter_price_and_output() {
        use _np_rules_native::game::artifacts::activation_requirements::ManaAftermath;
        let record = crate::lowering::input::CardRecord::default();
        let program = crate::lowering::input::CardProgram::default();
        let prices = ManaCost { generic: 0, colored: [0; 6] };
        let cost = "{T}, Remove a depletion counter from this land";
        let effect = "Add {B}{B}. If there are no depletion counters on this land, sacrifice it.";
        let meta = test_meta(cost, effect, &format!("{cost}: {effect}"));
        let result = json!({"kind":"sacrifice_if_no_counters","schema_version":2,"amount":0,"counter_name":"depletion"});
        let price = json!({"schema_version":1,"amount":1,"counter_name":"depletion"});
        let modes = json!([{"bundle":{"W":0,"U":0,"B":2,"R":0,"G":0,"C":0}}]);
        let mut handler = json!({
            "handler_id":FIXED_RESULT, "schema_version":2, "event":"activate",
            "ability":{"ability_id":"ab1","line_index":0,"oracle_line":meta.oracle_line,
                "cost_text":cost,"effect_text":effect,"mana_cost":zero_mana_json(),
                "tap_source":true,"sacrifice_source":false,"life_payment":0,
                "modes":modes,"result":result,"source_counter_removal_cost":price},
        });
        let mut raw = json!({"fixed_mana_outputs":modes,"fixed_mana_result":result,
            "source_counter_removal_cost":price,"mana_spend_restriction":null,
            "dynamic_mana_output":null,"color_set_mana_output":null});
        let ability = test_ability(&[FIXED_MANA_RESULT_CAPABILITY, FIXED_MANA_OUTPUT_CAPABILITY,
            RESTRICTED_MANA_CAPABILITY, "mana.activated.counter_depletion_result"]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let lower = |catalog: &Value, descriptor: &Value| lower_fixed_mana_aftermath(
            &ctx, &ability, descriptor, catalog.as_object().unwrap(), &meta, prices,
        );
        assert_eq!(lower(&raw, &handler).unwrap(), Some((
            ManaOutput::FixedBundle([0,0,2,0,0,0]),
            ManaAftermath::SacrificeWhenCounterEmpty(CounterKind::Depletion),
        )));
        let bad_price = json!({"schema_version":1,"amount":2,"counter_name":"depletion"});
        handler["ability"]["source_counter_removal_cost"] = bad_price.clone();
        raw["source_counter_removal_cost"] = bad_price;
        assert!(lower(&raw, &handler).is_err());
        handler["ability"]["source_counter_removal_cost"] = price.clone();
        raw["source_counter_removal_cost"] = price;
        let wrong_color = json!([{"bundle":{"W":0,"U":2,"B":0,"R":0,"G":0,"C":0}}]);
        handler["ability"]["modes"] = wrong_color.clone();
        raw["fixed_mana_outputs"] = wrong_color;
        assert!(lower(&raw, &handler).is_err());
    }

    #[test]
    fn mana_life_gain_requires_exact_modes_and_result() {
        let record = crate::lowering::input::CardRecord::default();
        let program = crate::lowering::input::CardProgram::default();
        let full = test_ability(&[FIXED_MANA_RESULT_CAPABILITY, FIXED_MANA_OUTPUT_CAPABILITY,
            "mana.activated.fixed_life_gain", "mana.activated.restricted_fixed_output"]);
        for (text, modes, version, amount) in [
            ("Add {C}. You gain 1 life.", json!([{"bundle": {"B": 0, "C": 1, "G": 0, "R": 0, "U": 0, "W": 0}}]), 3, 1),
            ("Add {G}{G}. You gain 2 life.", json!([{"bundle": {"B": 0, "C": 0, "G": 2, "R": 0, "U": 0, "W": 0}}]), 3, 2),
            ("Add {G} or {U}. If you control a Nissa planeswalker, you gain 2 life.", json!([{"bundle": {"B": 0, "C": 0, "G": 1, "R": 0, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 1, "W": 0}}]), 15, 2),
            ("Add {G}. If you control another Mutant, you gain 1 life.", json!([{"bundle": {"B": 0, "C": 0, "G": 1, "R": 0, "U": 0, "W": 0}}]), 14, 1),
        ] {
            let mana = ManaCost { generic: 0, colored: [0; 6] };
            let meta = test_meta("{T}", text, &format!("{{T}}: {text}"));
            let result = json!({"kind":"gain_controller_life","schema_version":version,"amount":amount});
            let mut raw = json!({"fixed_mana_outputs":modes, "fixed_mana_result":result,
                "dynamic_mana_output":null, "color_set_mana_output":null, "mana_spend_restriction":null});
            let mut desc = json!({"event":"activate","handler_id":FIXED_RESULT,"schema_version":2,
                "ability":{"ability_id":"ab1","line_index":0,"cost_text":"{T}","effect_text":text,
                "oracle_line":meta.oracle_line, "tap_source":true, "sacrifice_source":false,
                "mana_cost":zero_mana_json(),"life_payment":0,"modes":modes,"result":result}});
            let run = |v, a: &AbilityIR, d: &Value, r: &Value| {
                fixed_life_gain(&LoweringContext::new(&record, &program, v), a, d,
                    r.as_object().unwrap(), &meta, mana)
            };
            assert!(run(6, &full, &desc, &raw).is_ok());
            assert!(run(5, &full, &desc, &raw).is_err());
            assert!(run(6, &test_ability(&[]), &desc, &raw).is_err());
            raw["fixed_mana_result"]["amount"] = json!(9);
            assert!(run(6, &full, &desc, &raw).is_err());
            desc["ability"]["result"]["amount"] = json!(9);
            assert!(run(6, &full, &desc, &raw).is_err());
        }
    }

    fn zero_mana_json() -> Value {
        json!({"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0})
    }

    fn wubrg_modes() -> Value {
        json!([
            {"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 0, "W": 1}},
            {"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 1, "W": 0}},
            {"bundle": {"B": 1, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}},
            {"bundle": {"B": 0, "C": 0, "G": 0, "R": 1, "U": 0, "W": 0}},
            {"bundle": {"B": 0, "C": 0, "G": 1, "R": 0, "U": 0, "W": 0}},
        ])
    }

    fn test_meta(cost_text: &str, effect_text: &str, oracle_line: &str) -> SourceMeta {
        SourceMeta {
            ability_id: "ab1".to_string(),
            line_index: 0,
            oracle_line: oracle_line.to_string(),
            cost_text: cost_text.to_string(),
            effect_text: effect_text.to_string(),
        }
    }

    #[test]
    fn parses_phyrexian_altar_sacrifice_one() {
        let ability = test_ability(&[
            "activation.selected_tap.fixed",
            "activation.selected_zone_change.fixed",
            "mana.activated.fixed_output",
        ]);
        let meta = test_meta(
            "Sacrifice a creature",
            "Add one mana of any color.",
            "Sacrifice a creature: Add one mana of any color.",
        );
        let descriptor = json!({
            "handler_id": SELECTED_COST_V3,
            "schema_version": 3,
            "event": "activate",
            "ability": {
                "ability_id": "ab1",
                "line_index": 0,
                "oracle_line": meta.oracle_line,
                "cost_text": meta.cost_text,
                "effect_text": meta.effect_text,
                "mana_cost": zero_mana_json(),
                "tap_source": false,
                "sacrifice_source": false,
                "life_payment": 0,
                "choices": [{
                    "another": false,
                    "card_type": null,
                    "count": 1,
                    "kind": "sacrifice_one",
                    "predicate": {
                        "colors_all": [],
                        "colors_any": [],
                        "controller": "$actor",
                        "exclude_ref": null,
                        "excluded_types": [],
                        "include_phased_out": false,
                        "keywords_all": [],
                        "known_to_actor": true,
                        "owner": null,
                        "subtypes_all": [],
                        "supertypes_all": [],
                        "tapped": null,
                        "token": null,
                        "types_all": [],
                        "types_any": ["creature"],
                        "zones": ["battlefield"],
                    },
                    "zone": "battlefield",
                }],
                "modes": wubrg_modes(),
            }
        });
        let parsed = parse_selected_cost_mana_v3(6, &ability, &descriptor, &meta)
            .expect("Phyrexian Altar selected-cost v3 should parse");
        assert!(!parsed.tap_source);
        assert!(!parsed.sacrifice_source);
        assert_eq!(parsed.life_payment, 0);
        assert_eq!(parsed.spend_restriction, None);
        assert_eq!(
            parsed.output,
            ManaOutput::OneFrom(ManaColorDomain::FixedColors(ManaColor::ALL[..5].to_vec()))
        );
        assert_eq!(parsed.choices.len(), 1);
        assert!(matches!(
            &parsed.choices[0],
            ObjectCost::Selected {
                term: SelectedCost {
                    operation: SelectedOperation::Sacrifice,
                    access: PayerAccess::ControlledBattlefield,
                    source_relation: SourceRelation::Eligible,
                    count: 1,
                    ..
                }
            }
        ));
    }

    #[test]
    fn parses_heritage_druid_tap_three() {
        let ability = test_ability(&["activation.selected_tap.fixed"]);
        let meta = test_meta(
            "Tap three untapped Elves you control",
            "Add {G}{G}{G}.",
            "Tap three untapped Elves you control: Add {G}{G}{G}.",
        );
        let descriptor = json!({
            "handler_id": SELECTED_COST_V3,
            "schema_version": 3,
            "event": "activate",
            "ability": {
                "ability_id": "ab1",
                "line_index": 0,
                "oracle_line": meta.oracle_line,
                "cost_text": meta.cost_text,
                "effect_text": meta.effect_text,
                "mana_cost": zero_mana_json(),
                "tap_source": false,
                "sacrifice_source": false,
                "life_payment": 0,
                "choices": [{
                    "another": false,
                    "card_type": null,
                    "count": 3,
                    "kind": "tap",
                    "predicate": {
                        "colors_all": [],
                        "colors_any": [],
                        "controller": "$actor",
                        "exclude_ref": null,
                        "excluded_types": [],
                        "include_phased_out": false,
                        "keywords_all": [],
                        "known_to_actor": true,
                        "owner": null,
                        "subtypes_all": ["elf"],
                        "supertypes_all": [],
                        "tapped": false,
                        "token": null,
                        "types_all": [],
                        "types_any": [],
                        "zones": ["battlefield"],
                    },
                    "zone": "battlefield",
                }],
                "modes": [{"bundle": {"B": 0, "C": 0, "G": 3, "R": 0, "U": 0, "W": 0}}],
            }
        });
        let parsed = parse_selected_cost_mana_v3(6, &ability, &descriptor, &meta)
            .expect("Heritage Druid selected-cost v3 should parse");
        assert_eq!(parsed.output, ManaOutput::FixedBundle([0, 0, 0, 0, 3, 0]));
        assert!(matches!(
            &parsed.choices[0],
            ObjectCost::Selected {
                term: SelectedCost {
                    operation: SelectedOperation::Tap,
                    count: 3,
                    ..
                }
            }
        ));
    }

    #[test]
    fn parses_master_of_dark_rites_with_subtype_restriction() {
        let ability = test_ability(&[
            "activation.selected_zone_change.fixed",
            RESTRICTED_MANA_CAPABILITY,
        ]);
        let meta = test_meta(
            "Sacrifice another creature",
            "Add {B}{B}{B}. Spend this mana only to cast Vampire, Demon, or Cleric spells.",
            "Sacrifice another creature: Add {B}{B}{B}. Spend this mana only to cast Vampire, Demon, or Cleric spells.",
        );
        let descriptor = json!({
            "handler_id": SELECTED_COST_V3,
            "schema_version": 3,
            "event": "activate",
            "ability": {
                "ability_id": "ab1",
                "line_index": 0,
                "oracle_line": meta.oracle_line,
                "cost_text": meta.cost_text,
                "effect_text": meta.effect_text,
                "mana_cost": zero_mana_json(),
                "tap_source": false,
                "sacrifice_source": false,
                "life_payment": 0,
                "spend_restriction": "mana-restriction-v1|spell.subtypes_any=cleric,demon,vampire",
                "choices": [{
                    "another": true,
                    "card_type": null,
                    "count": 1,
                    "kind": "sacrifice_one",
                    "predicate": {
                        "colors_all": [],
                        "colors_any": [],
                        "controller": "$actor",
                        "exclude_ref": null,
                        "excluded_types": [],
                        "include_phased_out": false,
                        "keywords_all": [],
                        "known_to_actor": true,
                        "owner": null,
                        "subtypes_all": [],
                        "supertypes_all": [],
                        "tapped": null,
                        "token": null,
                        "types_all": [],
                        "types_any": ["creature"],
                        "zones": ["battlefield"],
                    },
                    "zone": "battlefield",
                }],
                "modes": [{"bundle": {"B": 3, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}],
            }
        });
        let parsed = parse_selected_cost_mana_v3(6, &ability, &descriptor, &meta)
            .expect("Master of Dark Rites selected-cost v3 should parse");
        assert_eq!(
            parsed.spend_restriction,
            Some(ManaSpendRestriction::SpellSubtypesAny(vec![
                "cleric".to_string(),
                "demon".to_string(),
                "vampire".to_string(),
            ]))
        );
        assert!(matches!(
            &parsed.choices[0],
            ObjectCost::Selected {
                term: SelectedCost {
                    operation: SelectedOperation::Sacrifice,
                    source_relation: SourceRelation::Another,
                    count: 1,
                    ..
                }
            }
        ));
    }

    #[test]
    fn rejects_unsupported_restriction_and_unknown_key() {
        let ability = test_ability(&[
            "activation.selected_tap.fixed",
            RESTRICTED_MANA_CAPABILITY,
        ]);
        let meta = test_meta(
            "Tap an untapped blue creature you control",
            "Add {C}{C}. Spend this mana only to cast artifact spells or activate abilities of artifacts.",
            "Tap an untapped blue creature you control: Add {C}{C}. Spend this mana only to cast artifact spells or activate abilities of artifacts.",
        );
        let grand_architect = json!({
            "handler_id": SELECTED_COST_V3,
            "schema_version": 3,
            "event": "activate",
            "ability": {
                "ability_id": "ab1",
                "line_index": 0,
                "oracle_line": meta.oracle_line,
                "cost_text": meta.cost_text,
                "effect_text": meta.effect_text,
                "mana_cost": zero_mana_json(),
                "tap_source": false,
                "sacrifice_source": false,
                "life_payment": 0,
                "spend_restriction": "artifact_spell_or_ability",
                "choices": [{
                    "another": false,
                    "card_type": null,
                    "count": 1,
                    "kind": "tap",
                    "predicate": {
                        "colors_all": [],
                        "colors_any": ["U"],
                        "controller": "$actor",
                        "exclude_ref": null,
                        "excluded_types": [],
                        "include_phased_out": false,
                        "keywords_all": [],
                        "known_to_actor": true,
                        "owner": null,
                        "subtypes_all": [],
                        "supertypes_all": [],
                        "tapped": false,
                        "token": null,
                        "types_all": ["creature"],
                        "types_any": [],
                        "zones": ["battlefield"],
                    },
                    "zone": "battlefield",
                }],
                "modes": [{"bundle": {"B": 0, "C": 2, "G": 0, "R": 0, "U": 0, "W": 0}}],
            }
        });
        // Grand Architect's "artifact_spell_or_ability" union is now supported via SpendUnion.
        assert!(parse_selected_cost_mana_v3(6, &ability, &grand_architect, &meta).is_ok());

        let mut unsupported_restriction = grand_architect.clone();
        unsupported_restriction["ability"]["spend_restriction"] =
            json!("unsupported_bogus_restriction");
        assert!(
            parse_selected_cost_mana_v3(6, &ability, &unsupported_restriction, &meta).is_err()
        );

        let mut with_extra = grand_architect;
        with_extra["ability"]["extra_field"] = json!(true);
        assert!(parse_selected_cost_mana_v3(6, &ability, &with_extra, &meta).is_err());
    }

    #[test]
    fn rejects_empty_choices_and_combination_modes() {
        let ability = test_ability(&["activation.selected_zone_change.fixed"]);
        let meta = test_meta(
            "{T}, Sacrifice a Forest",
            "Add three mana in any combination of {R} and/or {G}.",
            "{T}, Sacrifice a Forest: Add three mana in any combination of {R} and/or {G}.",
        );
        let combo = json!({
            "handler_id": SELECTED_COST_V3,
            "schema_version": 3,
            "event": "activate",
            "ability": {
                "ability_id": "ab1",
                "line_index": 0,
                "oracle_line": meta.oracle_line,
                "cost_text": meta.cost_text,
                "effect_text": meta.effect_text,
                "mana_cost": zero_mana_json(),
                "tap_source": true,
                "sacrifice_source": false,
                "life_payment": 0,
                "choices": [{
                    "another": false,
                    "card_type": null,
                    "count": 1,
                    "kind": "sacrifice_one",
                    "predicate": {
                        "colors_all": [],
                        "colors_any": [],
                        "controller": "$actor",
                        "exclude_ref": null,
                        "excluded_types": [],
                        "include_phased_out": false,
                        "keywords_all": [],
                        "known_to_actor": true,
                        "owner": null,
                        "subtypes_all": ["forest"],
                        "supertypes_all": [],
                        "tapped": null,
                        "token": null,
                        "types_all": [],
                        "types_any": [],
                        "zones": ["battlefield"],
                    },
                    "zone": "battlefield",
                }],
                "modes": [
                    {"bundle": {"B": 0, "C": 0, "G": 0, "R": 3, "U": 0, "W": 0}},
                    {"bundle": {"B": 0, "C": 0, "G": 1, "R": 2, "U": 0, "W": 0}},
                    {"bundle": {"B": 0, "C": 0, "G": 2, "R": 1, "U": 0, "W": 0}},
                    {"bundle": {"B": 0, "C": 0, "G": 3, "R": 0, "U": 0, "W": 0}},
                ],
            }
        });
        assert!(matches!(
            parse_selected_cost_mana_v3(6, &ability, &combo, &meta).unwrap().output,
            ManaOutput::Combination { amount: 3, .. }
        ));

        let mut empty_choices = combo;
        empty_choices["ability"]["choices"] = json!([]);
        empty_choices["ability"]["modes"] = json!([
            {"bundle": {"B": 0, "C": 0, "G": 3, "R": 0, "U": 0, "W": 0}}
        ]);
        assert!(parse_selected_cost_mana_v3(6, &ability, &empty_choices, &meta).is_err());
    }

    #[test]
    fn parses_relic_of_legends_tap_schema_version_3() {
        let ability = test_ability(&["activation.selected_tap.fixed"]);
        let meta = test_meta(
            "Tap an untapped legendary creature you control",
            "Add one mana of any color.",
            "Tap an untapped legendary creature you control: Add one mana of any color.",
        );
        let descriptor = json!({
            "handler_id": SELECTED_COST_V3,
            "schema_version": 3,
            "event": "activate",
            "ability": {
                "ability_id": "ab2",
                "line_index": 1,
                "oracle_line": meta.oracle_line,
                "cost_text": meta.cost_text,
                "effect_text": meta.effect_text,
                "mana_cost": zero_mana_json(),
                "tap_source": false,
                "sacrifice_source": false,
                "life_payment": 0,
                "choices": [{
                    "another": false,
                    "card_type": null,
                    "count": 1,
                    "kind": "tap",
                    "predicate": {
                        "colors_all": [],
                        "colors_any": [],
                        "controller": "$actor",
                        "exclude_ref": null,
                        "excluded_types": [],
                        "include_phased_out": false,
                        "keywords_all": [],
                        "known_to_actor": true,
                        "owner": null,
                        "subtypes_all": [],
                        "supertypes_all": ["legendary"],
                        "tapped": false,
                        "token": null,
                        "types_all": ["creature"],
                        "types_any": [],
                        "zones": ["battlefield"],
                    },
                    "tap_schema_version": 3,
                    "zone": "battlefield",
                }],
                "modes": wubrg_modes(),
            }
        });
        let meta_ab2 = SourceMeta {
            ability_id: "ab2".to_string(),
            line_index: 1,
            oracle_line: meta.oracle_line,
            cost_text: meta.cost_text,
            effect_text: meta.effect_text,
        };
        let parsed = parse_selected_cost_mana_v3(6, &ability, &descriptor, &meta_ab2)
            .expect("Relic of Legends selected-cost v3 should parse");
        assert_eq!(
            parsed.output,
            ManaOutput::OneFrom(ManaColorDomain::FixedColors(ManaColor::ALL[..5].to_vec()))
        );
        assert!(matches!(
            &parsed.choices[0],
            ObjectCost::Selected {
                term: SelectedCost {
                    operation: SelectedOperation::Tap,
                    access: PayerAccess::ControlledBattlefield,
                    source_relation: SourceRelation::Eligible,
                    count: 1,
                    ..
                }
            }
        ));
    }

    #[test]
    fn parses_skirge_familiar_discard_one() {
        let ability = test_ability(&["activation.selected_zone_change.fixed"]);
        let meta = test_meta(
            "Discard a card",
            "Add {B}.",
            "Discard a card: Add {B}.",
        );
        let descriptor = json!({
            "handler_id": SELECTED_COST_V3,
            "schema_version": 3,
            "event": "activate",
            "ability": {
                "ability_id": "ab1",
                "line_index": 0,
                "oracle_line": meta.oracle_line,
                "cost_text": meta.cost_text,
                "effect_text": meta.effect_text,
                "mana_cost": zero_mana_json(),
                "tap_source": false,
                "sacrifice_source": false,
                "life_payment": 0,
                "choices": [{
                    "another": false,
                    "card_type": null,
                    "count": 1,
                    "kind": "discard_one",
                    "predicate": {
                        "colors_all": [],
                        "colors_any": [],
                        "controller": null,
                        "exclude_ref": null,
                        "excluded_types": [],
                        "include_phased_out": false,
                        "keywords_all": [],
                        "known_to_actor": true,
                        "owner": "$actor",
                        "subtypes_all": [],
                        "supertypes_all": [],
                        "tapped": null,
                        "token": null,
                        "types_all": [],
                        "types_any": [],
                        "zones": ["hand"],
                    },
                    "zone": "hand",
                }],
                "modes": [{"bundle": {"B": 1, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}],
            }
        });
        let parsed = parse_selected_cost_mana_v3(6, &ability, &descriptor, &meta)
            .expect("Skirge Familiar selected-cost v3 should parse");
        assert_eq!(parsed.output, ManaOutput::FixedBundle([0, 0, 1, 0, 0, 0]));
        assert!(matches!(
            &parsed.choices[0],
            ObjectCost::Selected {
                term: SelectedCost {
                    operation: SelectedOperation::Discard,
                    access: PayerAccess::OwnHand,
                    source_relation: SourceRelation::Eligible,
                    count: 1,
                    ..
                }
            }
        ));
    }

    fn base_selected_mana_raw(
        meta: &SourceMeta,
        mana_json: &Value,
        tap_source: bool,
        sacrifice_source: bool,
        choices: &Value,
        modes: &Value,
        spend_restriction: Value,
    ) -> Map<String, Value> {
        json!({
            "ability_id": meta.ability_id,
            "line_index": meta.line_index,
            "oracle_line": meta.oracle_line,
            "cost_text": meta.cost_text,
            "effect_text": meta.effect_text,
            "mana": mana_json,
            "tap_source": tap_source,
            "sacrifice_source": sacrifice_source,
            "mana_ability": true,
            "sorcery_speed": false,
            "life_payment": 0,
            "energy_payment": 0,
            "exile_source": false,
            "discard_source": false,
            "untap_source": false,
            "loyalty_delta": null,
            "crew_threshold": null,
            "choices": choices,
            "fixed_mana_outputs": modes,
            "color_set_mana_output": null,
            "dynamic_mana_output": null,
            "mana_spend_restriction": spend_restriction,
            "source_counter_removal_cost": null,
            "activation_limit": null,
            "activation_conditions": [],
            "mana_cost_options": [],
            "uncompiled_costs": [],
        })
        .as_object()
        .expect("object")
        .clone()
    }

    fn selected_mana_descriptor(
        meta: &SourceMeta,
        mana_json: &Value,
        tap_source: bool,
        sacrifice_source: bool,
        choices: &Value,
        modes: &Value,
        spend_restriction: Option<Value>,
    ) -> Value {
        let mut body = json!({
            "ability_id": meta.ability_id,
            "line_index": meta.line_index,
            "oracle_line": meta.oracle_line,
            "cost_text": meta.cost_text,
            "effect_text": meta.effect_text,
            "mana_cost": mana_json,
            "tap_source": tap_source,
            "sacrifice_source": sacrifice_source,
            "life_payment": 0,
            "choices": choices,
            "modes": modes,
        });
        if let Some(restriction) = spend_restriction {
            body["spend_restriction"] = restriction;
        }
        json!({
            "handler_id": SELECTED_COST_V3,
            "schema_version": 3,
            "event": "activate",
            "ability": body,
        })
    }

    fn creature_predicate(tapped: Option<bool>, exclude_source: bool, types_all: bool) -> Value {
        json!({
            "colors_all": [],
            "colors_any": [],
            "controller": "$actor",
            "exclude_ref": if exclude_source { json!("$source") } else { Value::Null },
            "excluded_types": [],
            "include_phased_out": false,
            "keywords_all": [],
            "known_to_actor": true,
            "owner": null,
            "subtypes_all": [],
            "supertypes_all": [],
            "tapped": tapped,
            "token": null,
            "types_all": if types_all { json!(["creature"]) } else { json!([]) },
            "types_any": if types_all { json!([]) } else { json!(["creature"]) },
            "zones": ["battlefield"],
        })
    }

    fn call_lower_selected(
        schema_version: u16,
        ability: &AbilityIR,
        descriptor: &Value,
        raw: &Map<String, Value>,
        meta: &SourceMeta,
        mana: ManaCost,
        tap_source: bool,
        sacrifice_source: bool,
    ) -> LoweringResult<(ManaOutput, Option<u32>)> {
        let record = crate::lowering::input::CardRecord::default();
        let program = crate::lowering::input::CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, schema_version);
        lower_mana_result(
            &ctx,
            ability,
            descriptor,
            raw,
            meta,
            mana,
            tap_source,
            sacrifice_source,
            0,
        )
    }

    #[test]
    fn lowers_selected_sacrifice_tap_priced_and_restricted_mana() {
        let caps = [
            "activation.selected_tap.fixed",
            "activation.selected_zone_change.fixed",
            FIXED_MANA_OUTPUT_CAPABILITY,
            RESTRICTED_MANA_CAPABILITY,
        ];
        let ability = test_ability(&caps);
        let zero = ManaCost {
            generic: 0,
            colored: [0; 6],
        };
        let zero_json = zero_mana_json();

        // 1. Selected sacrifice + tap (Phyrexian Tower shape).
        let tower_meta = test_meta(
            "{T}, Sacrifice a creature",
            "Add {B}{B}.",
            "{T}, Sacrifice a creature: Add {B}{B}.",
        );
        let tower_choices = json!([{
            "another": false,
            "card_type": null,
            "count": 1,
            "kind": "sacrifice_one",
            "predicate": creature_predicate(None, false, false),
            "zone": "battlefield",
        }]);
        let tower_modes = json!([{"bundle": {"B": 2, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}]);
        let tower_desc = selected_mana_descriptor(
            &tower_meta,
            &zero_json,
            true,
            false,
            &tower_choices,
            &tower_modes,
            None,
        );
        let tower_raw = base_selected_mana_raw(
            &tower_meta,
            &zero_json,
            true,
            false,
            &tower_choices,
            &tower_modes,
            Value::Null,
        );
        assert_eq!(
            call_lower_selected(6, &ability, &tower_desc, &tower_raw, &tower_meta, zero, true, false)
                .expect("Phyrexian Tower selected-cost mana should lower"),
            (ManaOutput::FixedBundle([0, 0, 2, 0, 0, 0]), None)
        );
        // Schema v5 stays fail-closed.
        assert!(
            call_lower_selected(5, &ability, &tower_desc, &tower_raw, &tower_meta, zero, true, false)
                .is_err()
        );

        // 2. Selected other-creature tap + tap (Springleaf Drum / Loam Dryad shape).
        let drum_meta = test_meta(
            "{T}, Tap an untapped creature you control",
            "Add one mana of any color.",
            "{T}, Tap an untapped creature you control: Add one mana of any color.",
        );
        let drum_choices = json!([{
            "another": true,
            "card_type": null,
            "count": 1,
            "kind": "tap",
            "predicate": creature_predicate(Some(false), true, true),
            "zone": "battlefield",
        }]);
        let drum_modes = wubrg_modes();
        let drum_desc = selected_mana_descriptor(
            &drum_meta,
            &zero_json,
            true,
            false,
            &drum_choices,
            &drum_modes,
            None,
        );
        let drum_raw = base_selected_mana_raw(
            &drum_meta,
            &zero_json,
            true,
            false,
            &drum_choices,
            &drum_modes,
            Value::Null,
        );
        assert_eq!(
            call_lower_selected(6, &ability, &drum_desc, &drum_raw, &drum_meta, zero, true, false)
                .expect("Springleaf Drum selected-cost mana should lower"),
            (
                ManaOutput::OneFrom(ManaColorDomain::FixedColors(ManaColor::ALL[..5].to_vec())),
                None
            )
        );

        // 3. Priced mana + selected sacrifice + tap (Transmogrant Altar shape).
        let altar_meta = test_meta(
            "{B}, {T}, Sacrifice a creature",
            "Add {C}{C}{C}.",
            "{B}, {T}, Sacrifice a creature: Add {C}{C}{C}.",
        );
        let altar_mana = ManaCost {
            generic: 0,
            colored: [0, 0, 1, 0, 0, 0],
        };
        let altar_mana_json = mana_cost_to_json(altar_mana);
        let altar_modes = json!([{"bundle": {"B": 0, "C": 3, "G": 0, "R": 0, "U": 0, "W": 0}}]);
        let altar_desc = selected_mana_descriptor(
            &altar_meta,
            &altar_mana_json,
            true,
            false,
            &tower_choices,
            &altar_modes,
            None,
        );
        let altar_raw = base_selected_mana_raw(
            &altar_meta,
            &altar_mana_json,
            true,
            false,
            &tower_choices,
            &altar_modes,
            Value::Null,
        );
        assert_eq!(
            call_lower_selected(
                6,
                &ability,
                &altar_desc,
                &altar_raw,
                &altar_meta,
                altar_mana,
                true,
                false,
            )
            .expect("Transmogrant Altar selected-cost mana should lower"),
            (ManaOutput::FixedBundle([0, 0, 0, 0, 0, 3]), None)
        );

        // 4. Spend-restricted selected sacrifice + tap (Master of Dark Rites shape).
        let dark_meta = test_meta(
            "{T}, Sacrifice another creature",
            "Add {B}{B}{B}. Spend this mana only to cast Vampire, Cleric, and/or Demon spells.",
            "{T}, Sacrifice another creature: Add {B}{B}{B}. Spend this mana only to cast Vampire, Cleric, and/or Demon spells.",
        );
        let dark_choices = json!([{
            "another": true,
            "card_type": null,
            "count": 1,
            "kind": "sacrifice_one",
            "predicate": creature_predicate(None, false, false),
            "zone": "battlefield",
        }]);
        let dark_modes = json!([{"bundle": {"B": 3, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}]);
        let restriction = json!("mana-restriction-v1|spell.subtypes_any=cleric,demon,vampire");
        let dark_desc = selected_mana_descriptor(
            &dark_meta,
            &zero_json,
            true,
            false,
            &dark_choices,
            &dark_modes,
            Some(restriction.clone()),
        );
        let dark_raw = base_selected_mana_raw(
            &dark_meta,
            &zero_json,
            true,
            false,
            &dark_choices,
            &dark_modes,
            restriction,
        );
        assert_eq!(
            call_lower_selected(6, &ability, &dark_desc, &dark_raw, &dark_meta, zero, true, false)
                .expect("Master of Dark Rites selected-cost mana should lower"),
            (ManaOutput::FixedBundle([0, 0, 3, 0, 0, 0]), None)
        );
    }

    #[test]
    fn rejects_spend_restriction_tampering_and_missing_capability() {
        let zero = ManaCost {
            generic: 0,
            colored: [0; 6],
        };
        let zero_json = zero_mana_json();
        let meta = test_meta(
            "{T}, Sacrifice another creature",
            "Add {B}{B}{B}. Spend this mana only to cast Vampire, Cleric, and/or Demon spells.",
            "{T}, Sacrifice another creature: Add {B}{B}{B}. Spend this mana only to cast Vampire, Cleric, and/or Demon spells.",
        );
        let choices = json!([{
            "another": true,
            "card_type": null,
            "count": 1,
            "kind": "sacrifice_one",
            "predicate": creature_predicate(None, false, false),
            "zone": "battlefield",
        }]);
        let modes = json!([{"bundle": {"B": 3, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}]);
        let restriction = json!("mana-restriction-v1|spell.subtypes_any=cleric,demon,vampire");
        let desc = selected_mana_descriptor(
            &meta,
            &zero_json,
            true,
            false,
            &choices,
            &modes,
            Some(restriction.clone()),
        );
        let ability = test_ability(&[
            "activation.selected_zone_change.fixed",
            FIXED_MANA_OUTPUT_CAPABILITY,
            RESTRICTED_MANA_CAPABILITY,
        ]);

        // Erasing spend_restriction on the catalog must fail closed.
        let stripped_raw =
            base_selected_mana_raw(&meta, &zero_json, true, false, &choices, &modes, Value::Null);
        assert!(
            call_lower_selected(6, &ability, &desc, &stripped_raw, &meta, zero, true, false)
                .is_err()
        );

        // Missing RESTRICTED_MANA_CAPABILITY must fail closed.
        let no_restr_cap = test_ability(&[
            "activation.selected_zone_change.fixed",
            FIXED_MANA_OUTPUT_CAPABILITY,
        ]);
        let matching_raw =
            base_selected_mana_raw(&meta, &zero_json, true, false, &choices, &modes, restriction.clone());
        assert!(
            call_lower_selected(6, &no_restr_cap, &desc, &matching_raw, &meta, zero, true, false)
                .is_err()
        );

        // Missing FIXED_MANA_OUTPUT_CAPABILITY must fail closed.
        let no_fixed_cap = test_ability(&[
            "activation.selected_zone_change.fixed",
            RESTRICTED_MANA_CAPABILITY,
        ]);
        assert!(
            call_lower_selected(6, &no_fixed_cap, &desc, &matching_raw, &meta, zero, true, false)
                .is_err()
        );
    }

    #[test]
    fn rejects_selected_cost_payment_reuse_and_malformed_neighbors() {
        let caps = [
            "activation.selected_tap.fixed",
            "activation.selected_zone_change.fixed",
            FIXED_MANA_OUTPUT_CAPABILITY,
            RESTRICTED_MANA_CAPABILITY,
        ];
        let ability = test_ability(&caps);
        let zero = ManaCost {
            generic: 0,
            colored: [0; 6],
        };
        let zero_json = zero_mana_json();

        // 1. tap_source=true with non-excluding selected tap risks reusing the source.
        let reuse_tap_meta = test_meta(
            "{T}, Tap an untapped creature you control",
            "Add one mana of any color.",
            "{T}, Tap an untapped creature you control: Add one mana of any color.",
        );
        let reuse_tap_choices = json!([{
            "another": false,
            "card_type": null,
            "count": 1,
            "kind": "tap",
            "predicate": creature_predicate(Some(false), false, true),
            "zone": "battlefield",
        }]);
        let modes = wubrg_modes();
        let reuse_tap_desc = selected_mana_descriptor(
            &reuse_tap_meta,
            &zero_json,
            true,
            false,
            &reuse_tap_choices,
            &modes,
            None,
        );
        let reuse_tap_raw = base_selected_mana_raw(
            &reuse_tap_meta,
            &zero_json,
            true,
            false,
            &reuse_tap_choices,
            &modes,
            Value::Null,
        );
        assert!(call_lower_selected(
            6,
            &ability,
            &reuse_tap_desc,
            &reuse_tap_raw,
            &reuse_tap_meta,
            zero,
            true,
            false,
        )
        .is_err());

        // 2. sacrifice_source=true with non-excluding selected sacrifice risks reusing the source.
        let reuse_sac_meta = test_meta(
            "Sacrifice this permanent, Sacrifice a creature",
            "Add {B}{B}.",
            "Sacrifice this permanent, Sacrifice a creature: Add {B}{B}.",
        );
        let reuse_sac_choices = json!([{
            "another": false,
            "card_type": null,
            "count": 1,
            "kind": "sacrifice_one",
            "predicate": creature_predicate(None, false, false),
            "zone": "battlefield",
        }]);
        let sac_modes = json!([{"bundle": {"B": 2, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}]);
        let reuse_sac_desc = selected_mana_descriptor(
            &reuse_sac_meta,
            &zero_json,
            false,
            true,
            &reuse_sac_choices,
            &sac_modes,
            None,
        );
        let reuse_sac_raw = base_selected_mana_raw(
            &reuse_sac_meta,
            &zero_json,
            false,
            true,
            &reuse_sac_choices,
            &sac_modes,
            Value::Null,
        );
        assert!(call_lower_selected(
            6,
            &ability,
            &reuse_sac_desc,
            &reuse_sac_raw,
            &reuse_sac_meta,
            zero,
            false,
            true,
        )
        .is_err());

        // 3. A selected hand discard has a distinct receipt from source sacrifice.
        let discard_meta = test_meta("Discard a card", "Add {B}.", "Discard a card: Add {B}.");
        let discard_choices = json!([{
            "another": false,
            "card_type": null,
            "count": 1,
            "kind": "discard_one",
            "predicate": {
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": true,
                "owner": "$actor",
                "subtypes_all": [],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": [],
                "types_any": [],
                "zones": ["hand"],
            },
            "zone": "hand",
        }]);
        let discard_modes = json!([{"bundle": {"B": 1, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}]);
        let discard_desc = selected_mana_descriptor(
            &discard_meta,
            &zero_json,
            false,
            false,
            &discard_choices,
            &discard_modes,
            None,
        );
        let discard_raw = base_selected_mana_raw(
            &discard_meta,
            &zero_json,
            false,
            false,
            &discard_choices,
            &discard_modes,
            Value::Null,
        );
        assert!(call_lower_selected(
            6,
            &ability,
            &discard_desc,
            &discard_raw,
            &discard_meta,
            zero,
            false,
            false,
        )
        .is_ok());
        let mut wrong = discard_desc.clone();
        wrong["ability"]["choices"][0]["predicate"]["owner"] = json!("opponent");
        assert!(call_lower_selected(
            6, &ability, &wrong, &discard_raw, &discard_meta, zero, false, false,
        ).is_err());

        // 4. Extra rider on catalog (activation_limit, energy_payment, or non-empty effects) fails closed.
        let ok_meta = test_meta(
            "{T}, Sacrifice a creature",
            "Add {B}{B}.",
            "{T}, Sacrifice a creature: Add {B}{B}.",
        );
        let ok_desc = selected_mana_descriptor(
            &ok_meta,
            &zero_json,
            true,
            false,
            &reuse_sac_choices,
            &sac_modes,
            None,
        );
        let mut with_limit = base_selected_mana_raw(
            &ok_meta,
            &zero_json,
            true,
            false,
            &reuse_sac_choices,
            &sac_modes,
            Value::Null,
        );
        with_limit.insert("activation_limit".into(), json!("once_per_turn"));
        assert!(
            call_lower_selected(6, &ability, &ok_desc, &with_limit, &ok_meta, zero, true, false)
                .is_err()
        );

        let mut with_effect = test_ability(&caps);
        with_effect.effects.push(json!({"op": "draw", "count": 1}));
        let ok_raw = base_selected_mana_raw(
            &ok_meta,
            &zero_json,
            true,
            false,
            &reuse_sac_choices,
            &sac_modes,
            Value::Null,
        );
        assert!(
            call_lower_selected(6, &with_effect, &ok_desc, &ok_raw, &ok_meta, zero, true, false)
                .is_err()
        );

        // 5. Mismatched cost_schema.choices fails closed.
        let mut bad_cost_schema = test_ability(&caps);
        bad_cost_schema.cost_schema = Some(json!({"choices": []}));
        assert!(call_lower_selected(
            6,
            &bad_cost_schema,
            &ok_desc,
            &ok_raw,
            &ok_meta,
            zero,
            true,
            false,
        )
        .is_err());

        // 6. Mismatched modes between catalog and descriptor fails closed.
        let mut bad_modes_raw = ok_raw;
        bad_modes_raw.insert(
            "fixed_mana_outputs".into(),
            json!([{"bundle": {"B": 3, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}]),
        );
        assert!(call_lower_selected(
            6,
            &ability,
            &ok_desc,
            &bad_modes_raw,
            &ok_meta,
            zero,
            true,
            false,
        )
        .is_err());
    }

    #[test]
    fn activation_cost_modifier_lowers_v1_v2_v3_and_fails_closed_on_untagged_scopes() {
        let empty_pred = json!({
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
            "types_all": [],
            "types_any": [],
            "zones": []
        });
        let record = crate::lowering::input::CardRecord::default();
        let program = crate::lowering::input::CardProgram::default();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let make_ab = |handler: Value| AbilityIR {
            key: "k:static:front:n1".into(),
            event: "activation.mana_cost.modify".into(),
            active_zone: "battlefield".into(),
            effects: vec![],
            handlers: vec![handler],
            target_schema: None,
            ..test_ability(&[])
        };

        // v2 Dwarven Mauler: equip targeting source reduces generic by 2.
        let v2 = make_ab(json!({
            "event": "activation.mana_cost.modify",
            "handler_id": ACTIVATION_COST_TARGETED_V2,
            "schema_version": 2,
            "modifier": {
                "ability_scope": "equip",
                "controller_relation": "source_controller",
                "generic_adjustment": -2,
                "minimum_mana": 0,
                "predicate": empty_pred,
                "schema_version": 2,
                "source_is_provider": false,
                "subject_relation": "any",
                "target_condition": {
                    "controller_relation": "any",
                    "predicate": empty_pred,
                    "relation": "source"
                }
            }
        }));
        let Some(AbilityKind::ActivationCost { modifier: m2 }) =
            lower_activation_cost_modifier(&ctx_v6, &v2).expect("v2 lowers")
        else {
            panic!("expected ActivationCost");
        };
        assert_eq!(m2.ability_scope, ActivationAbilityScope::Equip);
        assert_eq!(m2.generic_reduction, 2);
        assert_eq!(m2.generic_increase, 0);
        assert_eq!(
            m2.target_condition.as_ref().map(|tc| tc.relation),
            Some(ActivationTargetRelation::Source)
        );

        // v1 Training Grounds: creature abilities cost 2 less, floor 1.
        let v1 = make_ab(json!({
            "event": "activation.mana_cost.modify",
            "handler_id": ACTIVATION_COST_FIXED_V1,
            "schema_version": 1,
            "modifier": {
                "ability_scope": "all",
                "controller_relation": "source_controller",
                "generic_adjustment": -2,
                "minimum_mana": 1,
                "predicate": empty_pred,
                "schema_version": 1,
                "subject_relation": "query"
            }
        }));
        let Some(AbilityKind::ActivationCost { modifier: m1 }) =
            lower_activation_cost_modifier(&ctx_v6, &v1).expect("v1 lowers")
        else {
            panic!("expected ActivationCost");
        };
        assert_eq!(m1.minimum_mana, 1);

        // v3 Agatha: source_power scaling.
        let v3 = make_ab(json!({
            "event": "activation.mana_cost.modify",
            "handler_id": ACTIVATION_COST_PUBLIC_QUANTITY_V3,
            "schema_version": 3,
            "modifier": {
                "ability_scope": "all",
                "controller_relation": "source_controller",
                "generic_adjustment": -1,
                "minimum_mana": 1,
                "multiplier": { "kind": "source_power" },
                "predicate": empty_pred,
                "schema_version": 3,
                "subject_relation": "query"
            }
        }));
        let Some(AbilityKind::ActivationCost { modifier: m3 }) =
            lower_activation_cost_modifier(&ctx_v6, &v3).expect("v3 lowers")
        else {
            panic!("expected ActivationCost");
        };
        assert!(m3.scale_by_source_power);

        // Untagged scopes and unproven Ninjutsu fail closed.
        for scope in ["boast", "ninjutsu", "room_unlock"] {
            let ab = make_ab(json!({
                "event": "activation.mana_cost.modify",
                "handler_id": ACTIVATION_COST_FIXED_V1,
                "schema_version": 1,
                "modifier": {
                    "ability_scope": scope,
                    "controller_relation": "source_controller",
                    "generic_adjustment": -1,
                    "minimum_mana": 0,
                    "predicate": empty_pred,
                    "schema_version": 1,
                    "subject_relation": "any"
                }
            }));
            assert!(
                lower_activation_cost_modifier(&ctx_v6, &ab)
                    .expect("no error")
                    .is_none(),
                "scope {scope} must fail closed"
            );
            if scope == "ninjutsu" {
                let mut bound = ab;
                bound.capability_dependencies.push("activation.mana_cost.static_generic".into());
                let Some(AbilityKind::ActivationCost { modifier }) =
                    lower_activation_cost_modifier(&ctx_v6, &bound).unwrap()
                else { panic!("expected the Ninjutsu reduction"); };
                assert_eq!(modifier.ability_scope, ActivationAbilityScope::Ninjutsu);
                bound.handlers[0]["modifier"]["controller_relation"] = json!("any");
                assert!(lower_activation_cost_modifier(&ctx_v6, &bound).is_err());
            }
        }
    }

    #[test]
    fn boast_discount_binds_the_exact_controlled_dragon_count() {
        use crate::lowering::input::{CardProgram, CardRecord};
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut ability = AbilityIR {
            event:"activation.mana_cost.modify".into(), active_zone:"battlefield".into(),
            capability_dependencies:vec![
                "activation.boast.fixed_restrictions".into(), "activation.mana_cost.public_quantity".into(),
            ],
            handlers:vec![json!({
                "event":"activation.mana_cost.modify", "handler_id":ACTIVATION_COST_PUBLIC_QUANTITY_V3,
                "schema_version":3,
                "modifier":{"ability_scope":"boast","controller_relation":"source_controller",
                    "generic_adjustment":-1,"minimum_mana":0,"schema_version":3,"subject_relation":"any",
                    "predicate":{"zones":[]},
                    "multiplier":{"color":null,"counter_name":null,"kind":"object_count","maximum":null,
                        "minimum":null,"queries":[{"query":{"subtypes_all":["dragon"],"zones":["battlefield"]},
                            "schema_version":1,"scope":"controller_zone"}],"require_all":false,
                        "schema_version":2,"turn_fact":null},
                }
            })],
            ..Default::default()
        };
        let Some(AbilityKind::ActivationCost { modifier }) =
            lower_activation_cost_modifier(&ctx, &ability).unwrap()
        else { panic!("expected controlled Dragon count"); };
        assert_eq!(modifier.ability_scope, ActivationAbilityScope::Boast);
        assert_eq!(modifier.scale_by_controlled_count.unwrap().subtypes_all, ["dragon"]);
        ability.handlers[0]["modifier"]["multiplier"]["queries"][0]["query"]["subtypes_all"] = json!(["goblin"]);
        assert!(lower_activation_cost_modifier(&ctx, &ability).is_err());
        ability.handlers[0]["modifier"]["multiplier"]["queries"][0]["query"]["subtypes_all"] = json!(["dragon"]);
        ability.handlers[0]["modifier"]["multiplier"]["maximum"] = json!(1);
        assert!(lower_activation_cost_modifier(&ctx, &ability).unwrap().is_none());
    }

    #[test]
    fn public_counter_mana_binds_its_noncreature_spend_clause() {
        let restriction = json!("mana-restriction-v1|spell.types_none=creature");
        let mut meta = SourceMeta {
            ability_id: "ab1".into(), line_index:0, oracle_line:String::new(), cost_text:"{T}".into(),
            effect_text:"Add {U} for each counter on this creature. Spend this mana only to cast noncreature spells.".into(),
        };
        let mut ability = AbilityIR::default();
        ability.capability_dependencies.push(PUBLIC_QUANTITY_MANA_CAPABILITY.into());
        assert!(parse_source_bound_spend_restriction(6, &ability, &meta, &restriction).is_err());
        ability.capability_dependencies.push("quantity_expression.public_counter_total".into());
        let expected = ManaSpendRestriction::SpellTypesNone(vec![CardType::Creature]);
        assert_eq!(parse_source_bound_spend_restriction(6, &ability, &meta, &restriction).unwrap(), Some(expected));
        meta.effect_text = meta.effect_text.replace("noncreature", "creature");
        assert!(parse_source_bound_spend_restriction(6, &ability, &meta, &restriction).unwrap().is_none());
    }

    #[test]
    fn total_counter_mana_uses_the_exact_source_and_printed_color() {
        use crate::lowering::input::{CardProgram, CardRecord};
        use _np_rules_native::game::artifacts::activation::ScalarManaAmount;
        use _np_rules_native::game::artifacts::quantity::{QueryDomain, QueryQuantity};
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mana = super::super::catalog::zero_mana();
        let meta = SourceMeta {
            ability_id:"ab1".into(), line_index:0, cost_text:"{T}".into(),
            oracle_line:"{T}: Add {U} for each counter on this creature. Spend this mana only to cast noncreature spells.".into(),
            effect_text:"Add {U} for each counter on this creature. Spend this mana only to cast noncreature spells.".into(),
        };
        let ability = AbilityIR { capability_dependencies:vec![PUBLIC_QUANTITY_MANA_CAPABILITY.into(),
            "quantity_expression.public_counter_total".into()], ..Default::default() };
        let restriction = json!("mana-restriction-v1|spell.types_none=creature");
        let output = json!({
            "amount":{"scope":"source_counter","counter_name":null,"exclude_attached_object":false,
                "exclude_source":false,"mana_colors":[],"multiplier":1,"offset":0,"query":null,
                "reduction":"total_counters","schema_version":2},
            "colors":["U"],"kind":"public_quantity_mana","restriction":restriction,
            "schema_version":1,"selection":"fixed",
        });
        let lower = |output: Value| {
            let raw = json!({"dynamic_mana_output":output,"fixed_mana_outputs":[],
                "color_set_mana_output":null,"mana_spend_restriction":restriction,
                "tap_source":true,"sacrifice_source":false,"life_payment":0});
            let descriptor = json!({
                "handler_id":PUBLIC_QUANTITY,"event":"activate","schema_version":1,
                "ability":{"costs":{"ability_id":"ab1","line_index":0,"oracle_line":meta.oracle_line,
                    "cost_text":meta.cost_text,"effect_text":meta.effect_text,"mana_cost":mana_cost_to_json(mana),
                    "tap_source":true,"sacrifice_source":false,"life_payment":0},"output":output}
            });
            public_quantity_mana(&ctx,&ability,&descriptor,raw.as_object().unwrap(),&meta,mana)
        };
        assert!(matches!(lower(output.clone()).unwrap(), ManaOutput::Scalar {
            amount:ScalarManaAmount::Quantity {quantity:QueryQuantity {domain:QueryDomain::SourceTotalCounters,..}},
            domain:ManaColorDomain::FixedColors(colors), per_unit:1
        } if colors == [ManaColor::Blue]));
        let mut wrong=output.clone();
        wrong["colors"]=json!(["R"]);
        assert!(lower(wrong).is_err());
        let mut wrong=output;
        wrong["amount"]["multiplier"]=json!(2);
        assert!(lower(wrong).is_err());
    }

    #[test]
    fn attack_history_mana_offers_one_real_color_and_uses_the_declared_turn_metric() {
        use crate::lowering::input::{CardProgram, CardRecord};
        use _np_rules_native::game::artifacts::activation::ScalarManaAmount;
        use _np_rules_native::game::artifacts::quantity::{QueryDomain,TurnMetric};
        let (record, program)=(CardRecord::default(), CardProgram::default());
        let ctx=LoweringContext::new(&record,&program,6);
        let mut ability=AbilityIR::default();
        ability.capability_dependencies=[PUBLIC_QUANTITY_MANA_CAPABILITY,"quantity_expression.opponents_attacked_this_turn"]
            .map(str::to_owned).to_vec();
        let text="Choose a color. Add an amount of mana of that color equal to the number of opponents you attacked this turn.";
        let meta=SourceMeta { ability_id:"ab1".into(),line_index:0,cost_text:"{T}".into(),
            effect_text:text.into(),oracle_line:format!("{{T}}: {text}") };
        let zero=ManaCost {generic:0,colored:[0;6]};
        let mut output=json!({"kind":"public_quantity_mana","schema_version":1,"selection":"choose_one",
            "restriction":null,"colors":["B","G","R","U","W"],
            "amount":{"kind":"opponents_attacked_this_turn","schema_version":1}});
        let lower=|output:&Value| {
            let descriptor=json!({"handler_id":PUBLIC_QUANTITY,"event":"activate","schema_version":1,
                "ability":{"output":output,"costs":{"ability_id":meta.ability_id,
                    "line_index":meta.line_index,"cost_text":meta.cost_text,"effect_text":meta.effect_text,
                    "oracle_line":meta.oracle_line,"mana_cost":mana_cost_to_json(zero),
                    "tap_source":true,"sacrifice_source":false,"life_payment":0,
                    "modes":[{"bundle":{"B":0,"C":0,"G":0,"R":0,"U":0,"W":1}}]}}});
            let raw=json!({"dynamic_mana_output":output,"fixed_mana_outputs":[],"color_set_mana_output":null,
                "mana_spend_restriction":null,"tap_source":true,"sacrifice_source":false,"life_payment":0});
            public_quantity_mana(&ctx,&ability,&descriptor,raw.as_object().unwrap(),&meta,zero)
        };
        assert!(matches!(lower(&output).unwrap(),ManaOutput::Scalar {
            amount:ScalarManaAmount::Quantity {quantity},
            domain:ManaColorDomain::FixedColors(colors),per_unit:1,
        } if quantity.domain == QueryDomain::TurnHistory(TurnMetric::OpponentsAttacked)
            && colors.as_slice()==&ManaColor::ALL[..5]));
        output["amount"]["schema_version"]=json!(2);
        assert!(lower(&output).is_err());
    }

    #[test]
    fn mana_cast_riders_lower_only_the_exact_printed_consequences_and_producer_costs() {
        use _np_rules_native::game::artifacts::activation::CreatureCastManaRider as Rider;
        for (key, cost, text, capability, expected) in [
            ("creature_haste", "{T}, Pay 3 life",
                "Add {C}. If that mana is spent on a creature spell, it gains haste.",
                "mana.spend.creature_haste", Rider::Haste),
            ("dragon_creature_temporary_haste", "{T}",
                "Add {R}. If that mana is spent on a Dragon creature spell, it gains haste until end of turn.",
                "mana.spend.creature_haste", Rider::DragonTemporaryHaste),
            ("creature_temporary_haste", "{T}, Sacrifice this creature",
                "Add {C}{C}. If any of that mana is spent on a creature spell, it gains haste until end of turn.",
                "mana.spend.creature_haste", Rider::TemporaryHaste),
            ("creature_entry_counter", "{T}",
                "Add one mana of any color. If this mana is spent to cast a creature spell, that creature enters with an additional +1/+1 counter on it.",
                "mana.spend.creature_entry_counters", Rider::EntryPlusOneCounter),
        ] {
            let mut ability = AbilityIR::default();
            ability.capability_dependencies = [RESTRICTED_MANA_CAPABILITY, TYPED_SPEND_RULES_CAPABILITY, capability]
                .map(str::to_owned).to_vec();
            let mut meta = SourceMeta { ability_id: "ab1".into(), line_index: 0, oracle_line: String::new(),
                cost_text:cost.into(), effect_text:text.into() };
            let tag = json!(format!("mana-spend-rule-v2|{key}"));
            assert_eq!(parse_fixed_typed_spend_restriction(6, &ability, &meta, &tag).unwrap(),
                ManaSpendRestriction::CreatureCastRider(expected));
            meta.cost_text.push_str(", Pay 1 life");
            assert!(parse_fixed_typed_spend_restriction(6, &ability, &meta, &tag).is_err());
            meta.cost_text = cost.into();
            ability.capability_dependencies.pop();
            assert!(parse_fixed_typed_spend_restriction(6, &ability, &meta, &tag).is_err());
        }
    }

    #[test]
    fn source_bound_spend_rule_rejects_changed_clause_and_missing_authority() {
        let mut meta = SourceMeta {
            ability_id: "ab1".into(), line_index: 0, oracle_line: String::new(),
            cost_text: "{T}".into(),
            effect_text: "Add {G}. Spend this mana only to cast an Elf creature spell.".into(),
        };
        let mut ability = AbilityIR::default();
        let subtype = json!("mana-restriction-v1|spell.creature_subtypes_any=elf");
        assert!(parse_source_bound_spend_restriction(6, &ability, &meta, &subtype).is_err());
        ability.capability_dependencies = vec![RESTRICTED_MANA_CAPABILITY.into()];
        assert_eq!(parse_source_bound_spend_restriction(6, &ability, &meta, &subtype).unwrap(),
            Some(ManaSpendRestriction::CreatureSpellSubtype("elf".into())));
        assert!(parse_source_bound_spend_restriction(6, &ability, &meta,
            &json!("mana-restriction-v1|spell.creature_subtypes_any=dragon")).is_err());
        let multicolor = json!("mana-spend-rule-v2|multicolored_spell");
        meta.effect_text = "Add one mana of any color. Spend this mana only to cast a multicolored spell.".into();
        assert!(parse_fixed_typed_spend_restriction(6, &ability, &meta, &multicolor).is_err());
        ability.capability_dependencies.push(TYPED_SPEND_RULES_CAPABILITY.into());
        assert_eq!(parse_fixed_typed_spend_restriction(6, &ability, &meta, &multicolor).unwrap(),
            ManaSpendRestriction::MulticoloredSpell);
        meta.effect_text.push_str(" Draw a card.");
        assert!(parse_fixed_typed_spend_restriction(6, &ability, &meta, &multicolor).is_err());
    }

    #[test]
    fn parse_mana_spend_restriction_lowers_artifact_spell_or_ability() {
        let parsed = parse_mana_spend_restriction(
            6,
            &json!("artifact_spell_or_ability"),
            true,
            true,
        )
        .expect("artifact_spell_or_ability should lower");
        assert_eq!(
            parsed,
            ManaSpendRestriction::AnyOf(vec![
                ManaSpendRestriction::SpellTypesAny(vec![CardType::Artifact]),
                ManaSpendRestriction::AbilityTypesAny(vec![CardType::Artifact]),
            ])
        );
        assert!(parsed.validate().is_ok());

        // Pre-v6 schema must still reject.
        assert!(
            parse_mana_spend_restriction(5, &json!("artifact_spell_or_ability"), true, true)
                .is_err()
        );

        let subtype_union = parse_mana_spend_restriction(
            6,
            &json!("mana-restriction-v1|ability.subtypes_any=alien,time_lord|spell.subtypes_any=alien,time_lord"),
            true,
            true,
        )
        .expect("subtype union should lower");
        assert_eq!(
            subtype_union,
            ManaSpendRestriction::AnyOf(vec![
                ManaSpendRestriction::AbilitySubtypesAny(vec![
                    "alien".to_string(),
                    "time_lord".to_string(),
                ]),
                ManaSpendRestriction::SpellSubtypesAny(vec![
                    "alien".to_string(),
                    "time_lord".to_string(),
                ]),
            ])
        );
        assert!(subtype_union.validate().is_ok());
    }

    #[test]
    fn parse_storage_split_domain_accepts_pairs_wubrg_and_single_colors_and_rejects_bad_inputs() {
        assert_eq!(
            parse_storage_split_domain("storage_split:GW").expect("GW"),
            ManaColorDomain::FixedColors(vec![ManaColor::White, ManaColor::Green])
        );
        assert_eq!(
            parse_storage_split_domain("storage_split:UB").expect("UB"),
            ManaColorDomain::FixedColors(vec![ManaColor::Blue, ManaColor::Black])
        );
        assert_eq!(
            parse_storage_split_domain("storage_split:WU").expect("WU"),
            ManaColorDomain::FixedColors(vec![ManaColor::White, ManaColor::Blue])
        );
        assert_eq!(
            parse_storage_split_domain("storage_split:BR").expect("BR"),
            ManaColorDomain::FixedColors(vec![ManaColor::Black, ManaColor::Red])
        );
        assert_eq!(
            parse_storage_split_domain("storage_split:RG").expect("RG"),
            ManaColorDomain::FixedColors(vec![ManaColor::Red, ManaColor::Green])
        );
        assert_eq!(
            parse_storage_split_domain("storage_split:WUBRG").expect("WUBRG"),
            ManaColorDomain::FixedColors(ManaColor::ALL[..5].to_vec())
        );
        assert_eq!(
            parse_storage_split_domain("storage_split:U").expect("U"),
            ManaColorDomain::FixedColors(vec![ManaColor::Blue])
        );

        assert!(parse_storage_split_domain("storage_split:").is_err());
        assert!(parse_storage_split_domain("storage_split:C").is_err());
        assert!(parse_storage_split_domain("storage_split:GG").is_err());
        assert!(parse_storage_split_domain("storage_split:WX").is_err());
        assert!(parse_storage_split_domain("other:GW").is_err());
    }

    #[test]
    fn lower_storage_split_mana_handles_storage_lands_crucible_batteries_and_rejects_invalid() {
        let record = crate::lowering::input::CardRecord::default();
        let program = crate::lowering::input::CardProgram::default();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        let make_ability = |caps: &[&str]| AbilityIR {
            key: "k:ab3".into(),
            event: "activate".into(),
            capability_dependencies: caps.iter().map(|s| (*s).to_string()).collect(),
            ..Default::default()
        };

        let make_entry = |output: &str,
                          counter_name: &str,
                          amount: u32,
                          mana_generic: u16,
                          tap_source: bool,
                          restriction: Value| {
            let meta = SourceMeta {
                ability_id: "ab3".into(),
                line_index: 2,
                oracle_line: "oracle".into(),
                cost_text: "cost".into(),
                effect_text: "effect".into(),
            };
            let mana = ManaCost {
                generic: mana_generic,
                colored: [0; 6],
            };
            let mut raw = Map::new();
            raw.insert("ability_id".into(), json!("ab3"));
            raw.insert("line_index".into(), json!(2));
            raw.insert("oracle_line".into(), json!("oracle"));
            raw.insert("cost_text".into(), json!("cost"));
            raw.insert("effect_text".into(), json!("effect"));
            raw.insert("dynamic_mana_output".into(), json!(output));
            raw.insert(
                "source_counter_removal_cost".into(),
                json!({"amount": amount, "counter_name": counter_name, "schema_version": 3}),
            );
            raw.insert(
                "mana".into(),
                json!({"B": 0, "C": 0, "G": 0, "GENERIC": mana_generic, "R": 0, "U": 0, "W": 0}),
            );
            raw.insert("tap_source".into(), json!(tap_source));
            raw.insert("sacrifice_source".into(), json!(false));
            raw.insert("life_payment".into(), json!(0));
            raw.insert("mana_spend_restriction".into(), restriction.clone());
            raw.insert("fixed_mana_outputs".into(), json!([]));
            raw.insert("color_set_mana_output".into(), Value::Null);
            let desc = json!({
                "handler_id": STORAGE_SPLIT,
                "schema_version": 1,
                "event": "activate",
                "ability": Value::Object(raw.clone()),
            });
            (meta, mana, raw, desc)
        };

        // Positive: two-color storage land (Saltcrusted Steppe shape).
        let (meta, mana, raw, desc) = make_entry("storage_split:GW", "storage", 0, 1, false, Value::Null);
        let ab_storage = make_ability(&[STORAGE_SPLIT_CAPABILITY, ANNOUNCED_NAMED_COUNTER_CAPABILITY]);
        let out = lower_storage_split_mana(&ctx_v6, &ab_storage, &desc, &raw, &meta, mana)
            .expect("storage land should lower");
        assert_eq!(
            out,
            ManaOutput::StorageSplit {
                domain: ManaColorDomain::FixedColors(vec![ManaColor::White, ManaColor::Green]),
                counter: CounterKind::Storage,
                base_amount: 0,
            }
        );

        // Positive: restricted five-color storage land (Crucible of the Spirit Dragon shape).
        let (meta, mana, raw, desc) = make_entry(
            "storage_split:WUBRG",
            "storage",
            0,
            0,
            true,
            json!("mana-restriction-v1|ability.subtypes_any=dragon|spell.subtypes_any=dragon"),
        );
        let ab_crucible = make_ability(&[
            STORAGE_SPLIT_CAPABILITY,
            ANNOUNCED_NAMED_COUNTER_CAPABILITY,
            RESTRICTED_MANA_CAPABILITY,
        ]);
        let out = lower_storage_split_mana(&ctx_v6, &ab_crucible, &desc, &raw, &meta, mana)
            .expect("restricted 5c storage land should lower");
        assert_eq!(
            out,
            ManaOutput::StorageSplit {
                domain: ManaColorDomain::FixedColors(ManaColor::ALL[..5].to_vec()),
                counter: CounterKind::Storage,
                base_amount: 0,
            }
        );

        // The output descriptor cannot establish independent restricted-spend authority.
        assert!(has_mana_spend_restriction_proof(6, &ab_crucible, &raw));
        assert!(!has_mana_spend_restriction_proof(6, &ab_storage, &raw));
        assert!(!has_mana_spend_restriction_proof(5, &ab_storage, &raw));
        assert!(lower_storage_split_mana(&ctx_v6, &ab_storage, &desc, &raw, &meta, mana).is_err());

        // Positive: single-color mana battery (Blue Mana Battery shape, base_amount = 1).
        let (meta, mana, raw, desc) = make_entry("storage_split:U", "charge", 0, 0, true, Value::Null);
        let ab_battery = make_ability(&[
            STORAGE_SPLIT_CAPABILITY,
            ANNOUNCED_NAMED_COUNTER_CAPABILITY,
            CHARGE_COUNTER_BONUS_CAPABILITY,
        ]);
        let out = lower_storage_split_mana(&ctx_v6, &ab_battery, &desc, &raw, &meta, mana)
            .expect("mana battery should lower");
        assert_eq!(
            out,
            ManaOutput::StorageSplit {
                domain: ManaColorDomain::FixedColors(vec![ManaColor::Blue]),
                counter: CounterKind::Charge,
                base_amount: 1,
            }
        );

        // Negative: pre-v6 schema fails closed.
        assert!(lower_storage_split_mana(&ctx_v5, &ab_storage, &desc, &raw, &meta, mana).is_err());

        // Negative: single-color without charge_counter_bonus fails closed.
        assert!(lower_storage_split_mana(&ctx_v6, &ab_storage, &desc, &raw, &meta, mana).is_err());

        // Negative: missing capability fails closed.
        let ab_missing = make_ability(&[STORAGE_SPLIT_CAPABILITY]);
        assert!(lower_storage_split_mana(&ctx_v6, &ab_missing, &desc, &raw, &meta, mana).is_err());

        // Negative: non-zero amount in schema-v3 announced counter cost fails closed.
        let (meta, mana, raw, desc) = make_entry("storage_split:GW", "storage", 1, 1, false, Value::Null);
        assert!(lower_storage_split_mana(&ctx_v6, &ab_storage, &desc, &raw, &meta, mana).is_err());

        // Negative: descriptor/catalog mismatch fails closed.
        let (meta, mana, mut bad_raw, desc) = make_entry("storage_split:GW", "storage", 0, 1, false, Value::Null);
        bad_raw.insert("tap_source".into(), json!(true));
        assert!(lower_storage_split_mana(&ctx_v6, &ab_storage, &desc, &bad_raw, &meta, mana).is_err());
    }

    #[test]
    fn source_chosen_color_lowers_gates_citadel_throne_and_fails_closed() {
        let record = crate::lowering::input::CardRecord::default();
        let program = crate::lowering::input::CardProgram::default();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let zero = ManaCost {
            generic: 0,
            colored: [0; 6],
        };
        let make_ability = |caps: &[&str]| AbilityIR {
            key: "k:ab".into(),
            event: "activate".into(),
            capability_dependencies: caps.iter().map(|s| (*s).to_string()).collect(),
            ..Default::default()
        };
        let make_entry = |output_sv: u32,
                          amount: u32,
                          fixed_alt: Value,
                          restriction: Value,
                          cost_text: &str| {
            let output = json!({
                "kind": "source_chosen_color_mana",
                "schema_version": output_sv,
                "amount": amount,
                "fixed_alternative": fixed_alt,
                "restriction": restriction,
            });
            let meta = SourceMeta {
                ability_id: "ab3".into(),
                line_index: 2,
                oracle_line: format!("{cost_text}: Add mana."),
                cost_text: cost_text.into(),
                effect_text: "Add mana.".into(),
            };
            let mut raw = Map::new();
            raw.insert("dynamic_mana_output".into(), output.clone());
            raw.insert("fixed_mana_outputs".into(), json!([]));
            raw.insert("color_set_mana_output".into(), Value::Null);
            raw.insert("mana_spend_restriction".into(), restriction);
            raw.insert("tap_source".into(), json!(true));
            raw.insert("sacrifice_source".into(), json!(false));
            raw.insert("life_payment".into(), json!(0));
            let desc = json!({
                "handler_id": CHOSEN_COLOR,
                "schema_version": 1,
                "event": "activate",
                "ability": {
                    "costs": {
                        "ability_id": meta.ability_id,
                        "line_index": meta.line_index,
                        "cost_text": meta.cost_text,
                        "effect_text": meta.effect_text,
                        "oracle_line": meta.oracle_line,
                        "mana_cost": mana_cost_to_json(zero),
                        "tap_source": true,
                        "sacrifice_source": false,
                        "life_payment": 0,
                        "modes": [{"bundle": {"B": 0, "C": 0, "G": 1, "R": 0, "U": 0, "W": 0}}],
                    },
                    "output": output,
                },
            });
            (meta, raw, desc)
        };

        let ab_basic = make_ability(&[CHOSEN_COLOR_CAPABILITY]);
        let ab_throne = make_ability(&[
            CHOSEN_COLOR_CAPABILITY,
            TYPED_SPEND_RULES_CAPABILITY,
            CHOSEN_MONOCOLORED_SPELL_CAPABILITY,
        ]);

        // Ordinary v5/v6 single-unit chosen-color tap (Sunken Citadel ab2).
        let (meta, raw, desc) = make_entry(1, 1, Value::Null, Value::Null, "{T}");
        assert_eq!(
            source_chosen_color(&ctx_v5, &ab_basic, &desc, &raw, &meta, zero).unwrap(),
            ManaOutput::ChosenColor
        );
        assert_eq!(
            source_chosen_color(&ctx_v6, &ab_basic, &desc, &raw, &meta, zero).unwrap(),
            ManaOutput::ChosenColor
        );

        // Gate / Thriving land (Citadel Gate shape): {T}: Add {W} or one mana of chosen color.
        let (meta, raw, desc) = make_entry(
            1,
            1,
            json!({"B": 0, "C": 0, "G": 0, "R": 0, "U": 0, "W": 1}),
            Value::Null,
            "{T}",
        );
        assert_eq!(
            source_chosen_color(&ctx_v6, &ab_basic, &desc, &raw, &meta, zero).unwrap(),
            ManaOutput::ChosenColorOption {
                amount: 1,
                fixed_alternative: Some([1, 0, 0, 0, 0, 0]),
            }
        );
        assert!(source_chosen_color(&ctx_v5, &ab_basic, &desc, &raw, &meta, zero).is_err());

        // Sunken Citadel ab3: two mana of chosen color restricted to land abilities.
        let (meta, raw, desc) = make_entry(
            1,
            2,
            Value::Null,
            json!("mana-restriction-v1|ability.types_any=land"),
            "{T}",
        );
        assert_eq!(
            source_chosen_color(&ctx_v6, &ab_basic, &desc, &raw, &meta, zero).unwrap(),
            ManaOutput::ChosenColorOption {
                amount: 2,
                fixed_alternative: None,
            }
        );
        assert_eq!(
            parse_chosen_color_spend_restriction(
                6,
                &ab_basic,
                &desc,
                &json!("mana-restriction-v1|ability.types_any=land"),
            )
            .unwrap(),
            ManaSpendRestriction::AbilityTypesAny(vec![CardType::Land])
        );

        // Throne of Eldraine ab2: four mana of chosen color restricted to monocolored spells.
        let (meta, raw, desc) = make_entry(
            2,
            4,
            Value::Null,
            json!(CHOSEN_MONOCOLORED_SPELL_RESTRICTION),
            "{T}",
        );
        assert_eq!(
            source_chosen_color(&ctx_v6, &ab_throne, &desc, &raw, &meta, zero).unwrap(),
            ManaOutput::ChosenColorOption {
                amount: 4,
                fixed_alternative: None,
            }
        );
        assert_eq!(
            parse_chosen_color_spend_restriction(
                6,
                &ab_throne,
                &desc,
                &json!(CHOSEN_MONOCOLORED_SPELL_RESTRICTION),
            )
            .unwrap(),
            ManaSpendRestriction::ChosenMonocoloredSpell
        );
        // Fails closed without typed_spend_rules / chosen_monocolored_spell capabilities.
        assert!(source_chosen_color(&ctx_v6, &ab_basic, &desc, &raw, &meta, zero).is_err());
        // Fails closed on v1 envelope smuggling v2 restriction.
        let (meta_smug, raw_smug, desc_smug) = make_entry(
            1,
            4,
            Value::Null,
            json!(CHOSEN_MONOCOLORED_SPELL_RESTRICTION),
            "{T}",
        );
        assert!(
            source_chosen_color(&ctx_v6, &ab_throne, &desc_smug, &raw_smug, &meta_smug, zero)
                .is_err()
        );
        // Fails closed on v2 envelope without restriction.
        let (meta_norestr, raw_norestr, desc_norestr) =
            make_entry(2, 4, Value::Null, Value::Null, "{T}");
        assert!(
            source_chosen_color(
                &ctx_v6,
                &ab_throne,
                &desc_norestr,
                &raw_norestr,
                &meta_norestr,
                zero
            )
            .is_err()
        );
        // Fails closed on zero amount and empty fixed alternative.
        let (meta_zero, raw_zero, desc_zero) =
            make_entry(1, 0, Value::Null, Value::Null, "{T}");
        assert!(
            source_chosen_color(&ctx_v6, &ab_basic, &desc_zero, &raw_zero, &meta_zero, zero)
                .is_err()
        );
        let (meta_empty, raw_empty, desc_empty) = make_entry(
            1,
            1,
            json!({"B": 0, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}),
            Value::Null,
            "{T}",
        );
        assert!(
            source_chosen_color(&ctx_v6, &ab_basic, &desc_empty, &raw_empty, &meta_empty, zero)
                .is_err()
        );
        // Fails closed on non-{T} cost text.
        let (meta_bad_cost, raw_bad_cost, desc_bad_cost) =
            make_entry(1, 1, Value::Null, Value::Null, "{1}, {T}");
        assert!(
            source_chosen_color(
                &ctx_v6,
                &ab_basic,
                &desc_bad_cost,
                &raw_bad_cost,
                &meta_bad_cost,
                zero
            )
            .is_err()
        );
    }
}

pub(super) const EXERT_MANA_SOURCE: &str = "ability.activated.mana.exert-source.v7";

pub(super) fn lower_exert_mana_source(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    descriptor: &Value,
    raw: &Map<String,Value>,
    meta: &SourceMeta,
    mana: ManaCost,
) -> LoweringResult<(ManaOutput, _np_rules_native::game::artifacts::activation_requirements::ManaAftermath)> {
    use _np_rules_native::game::artifacts::activation_requirements::ManaAftermath;
    let result=json!({"kind":"exert_mana_source","schema_version":5,"amount":0});
    let restriction="mana-spend-rule-v2|creature_temporary_haste";
    let modes=json!([{"bundle":{"B":0,"C":0,"G":0,"R":2,"U":0,"W":0}}]);
    let expected=json!({"handler_id":EXERT_MANA_SOURCE,"schema_version":7,"event":"activate",
        "ability":{"ability_id":meta.ability_id,"line_index":meta.line_index,"cost_text":meta.cost_text,
            "oracle_line":meta.oracle_line,"effect_text":meta.effect_text,"mana_cost":mana_cost_to_json(mana),
            "tap_source":true,"sacrifice_source":false,"life_payment":0,"spend_restriction":restriction,
            "modes":modes,"result":result}});
    if ctx.schema_version < 6 || descriptor != &expected
        || raw.get("fixed_mana_result") != Some(&result)
        || raw.get("fixed_mana_outputs") != Some(&modes)
        || raw.get("mana_spend_restriction").and_then(Value::as_str) != Some(restriction)
        || raw.get("tap_source") != Some(&json!(true))
        || raw.get("sacrifice_source") != Some(&json!(false))
        || raw.get("life_payment") != Some(&json!(0))
        || meta.cost_text != "{R}, {T}, Exert this land"
        || meta.effect_text != "Add {R}{R}. If any of that mana is spent on a creature spell, it gains haste until end of turn."
        || mana != (ManaCost {generic:0,colored:[0,0,0,1,0,0]})
        || !["mana.activated.exert_source","mana.spend.creature_haste","untap.step.exert_player",
            FIXED_MANA_OUTPUT_CAPABILITY,RESTRICTED_MANA_CAPABILITY,TYPED_SPEND_RULES_CAPABILITY]
            .into_iter().all(|cap| ability.has_capability(cap))
    {
        return Err(LoweringError::native("exert mana requires its exact declared red price, tap and exert payment"));
    }
    Ok((ManaOutput::FixedBundle([0,0,0,2,0,0]),ManaAftermath::ExertSource))
}

#[cfg(test)]
mod exert_mana_tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord};

    #[test]
    fn exert_mana_preserves_the_paid_red_input_and_exact_source_cost() {
        use _np_rules_native::game::artifacts::activation_requirements::ManaAftermath;
        let record=CardRecord::default();
        let program=CardProgram::default();
        let ctx=LoweringContext::new(&record,&program,6);
        let mut ability=AbilityIR::default();
        ability.capability_dependencies=["mana.activated.exert_source","mana.spend.creature_haste","untap.step.exert_player",
            FIXED_MANA_OUTPUT_CAPABILITY,RESTRICTED_MANA_CAPABILITY,TYPED_SPEND_RULES_CAPABILITY]
            .map(str::to_owned).to_vec();
        let cost="{R}, {T}, Exert this land";
        let effect="Add {R}{R}. If any of that mana is spent on a creature spell, it gains haste until end of turn.";
        let meta=SourceMeta { ability_id:"ab1".into(),line_index:0,cost_text:cost.into(),effect_text:effect.into(),
            oracle_line:format!("{cost}: {effect}") };
        let price=ManaCost {generic:0,colored:[0,0,0,1,0,0]};
        let modes=json!([{"bundle":{"B":0,"C":0,"G":0,"R":2,"U":0,"W":0}}]);
        let result=json!({"kind":"exert_mana_source","schema_version":5,"amount":0});
        let restriction="mana-spend-rule-v2|creature_temporary_haste";
        let descriptor=json!({"event":"activate","handler_id":EXERT_MANA_SOURCE,"schema_version":7,
            "ability":{"ability_id":meta.ability_id,"line_index":0,"cost_text":cost,"effect_text":effect,
                "oracle_line":meta.oracle_line,"mana_cost":mana_cost_to_json(price),"tap_source":true,
                "sacrifice_source":false,"life_payment":0,"modes":modes,"spend_restriction":restriction,"result":result}});
        let raw=json!({"fixed_mana_result":result,"fixed_mana_outputs":modes,"mana_spend_restriction":restriction,
            "tap_source":true,"sacrifice_source":false,"life_payment":0});
        let lower=|raw:&Value| lower_exert_mana_source(&ctx,&ability,&descriptor,raw.as_object().unwrap(),&meta,price);
        assert_eq!(lower(&raw).unwrap(),(ManaOutput::FixedBundle([0,0,0,2,0,0]),ManaAftermath::ExertSource));
        let mut wrong=raw;
        wrong["tap_source"]=json!(false);
        assert!(lower(&wrong).is_err());
    }
}
