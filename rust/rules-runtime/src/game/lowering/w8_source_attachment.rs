//! W8_HOOKLIST:
//!   In `lowering/mod.rs`:
//!     pub mod w8_source_attachment;
//!   In `lowering/instructions.rs` (when `map.get("card").is_some_and(serde_json::Value::is_object)`):
//!     - `modify_stats_until_end_of_turn` (`lower_target_or_source_modifier`):
//!         if super::w8_source_attachment::is_source_attachment_card(map) {
//!             return super::w8_source_attachment::lower_source_attachment_card_gap_w8(
//!                 ctx, map, targets, derivatives,
//!             );
//!         }
//!     - `place_counters` (`lower_place_counters`):
//!         if super::w8_source_attachment::is_source_attachment_card(map) {
//!             return super::w8_source_attachment::lower_source_attachment_card_gap_w8(
//!                 ctx, map, targets, derivatives,
//!             );
//!         }
//!     - `regenerate` (`lower_regenerate`):
//!         if super::w8_source_attachment::is_source_attachment_card(map) {
//!             return super::w8_source_attachment::lower_source_attachment_card_gap_w8(
//!                 ctx, map, targets, derivatives,
//!             );
//!         }
//!     - `untap` (`lower_untap`):
//!         if super::w8_source_attachment::is_source_attachment_card(map) {
//!             return super::w8_source_attachment::lower_source_attachment_card_gap_w8(
//!                 ctx, map, targets, derivatives,
//!             );
//!         }
//!     - `tap` (`lower_tap`):
//!         if super::w8_source_attachment::is_source_attachment_card(map) {
//!             return super::w8_source_attachment::lower_source_attachment_card_gap_w8(
//!                 ctx, map, targets, derivatives,
//!             );
//!         }
//!     - `grant_declaration_restriction_until_end_of_turn` (`lower_declaration_restriction`):
//!         if super::w8_source_attachment::is_source_attachment_card(map) {
//!             return super::w8_source_attachment::lower_source_attachment_card_gap_w8(
//!                 ctx, map, targets, derivatives,
//!             );
//!         }
//!
//! Wave 8 Batch 2C additive submodule for structured `card: { "kind": "source_attachment", ... }`
//! descriptors across the 6 attached-object opcodes (`modify_stats_until_end_of_turn`,
//! `place_counters`, `regenerate`, `untap`, `tap`, `grant_declaration_restriction_until_end_of_turn`).
//!
//! Reuses the W8-18 `parse_source_attachment_ref` design from `w7_inst_flow_special.rs` read-only
//! (without modifying or coupling to private W7 internals) and introduces typed
//! [`AttachedEffectTarget`] and [`AttachedOperationSpec`] IR ready to lower straight into
//! `Operation::*Attached` variants once `artifacts/instruction.rs` adds them.
//!
//! Corpus scope (commander-legal cards in `corpus_with_program_jsonl`):
//! - 126 commander-legal cards (138 instruction occurrences) across the 6 opcodes
//!   (target batch: 94 blocked/staged cards including *Adventuring Gear*, *Keldon Mantle*,
//!   *Waterknot*, *Freed from the Real*, *Ring of Valkas*, *Ring of Xathrid*,
//!   *Sting, the Glinting Dagger*, *Shape of the Wiitigo*, *Tarrian's Soulcleaver*,
//!   *Charmed Sleep*, *Capture Sphere*, *Silken Strength*).
//! - 167 commander-legal cards use `source_attachment` across all opcodes; non-6-opcode
//!   uses (e.g. `destroy` with `required_card_type: "land"` on *Pooling Venom*) remain
//!   outside this closed 6-opcode domain and fail closed.
//!
//! Zero shortcuts, zero `todo!()`/`unimplemented!()`, zero card-name dispatch,
//! zero silent fallbacks. Does NOT modify any existing file.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::game::artifacts::action_targets::TargetRequirement;
use crate::game::artifacts::instruction::{CounterKind, Operation};
use crate::game::artifacts::{CardType, ManaColor, TokenDefinition};
use crate::game::combat::declaration_rules::DeclarationRestriction;
use crate::game::layers::Modifier;

use super::combat_restrictions::lower_declaration_restriction;
use super::context::{
    LoweringContext, LoweringError, LoweringResult, exact_i32, exact_str, exact_u16, exact_u32,
};
use super::quantities::lower_counter_kind;

const SOURCE_ATTACHMENT_KIND: &str = "source_attachment";
const MIN_SOURCE_ATTACHMENT_SCHEMA_VERSION: u16 = 6;

const V1_V2_CARD_KEYS: &[&str] = &["kind", "relation", "required_card_type", "schema_version"];
const V3_CARD_KEYS: &[&str] = &[
    "kind",
    "relation",
    "required_card_type",
    "required_color",
    "schema_version",
];

fn err(message: impl Into<String>) -> LoweringError {
    LoweringError::native(message)
}

fn require_exact_map_keys(
    map: &Map<String, Value>,
    allowed: &[&str],
    label: &str,
) -> LoweringResult<()> {
    for key in map.keys() {
        if !allowed.contains(&key.as_str()) {
            return Err(err(format!("{label} has unexpected field `{key}`")));
        }
    }
    for key in allowed {
        if !map.contains_key(*key) {
            return Err(err(format!("{label} is missing required field `{key}`")));
        }
    }
    Ok(())
}

/// Relationship between the resolving source Aura/Equipment and its attached object.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AttachmentRelation {
    EnchantedObject,
    EquippedObject,
}

/// Closed permanent-type guard carried by `source_attachment` descriptors
/// on the 6 Wave 8 attached-object opcodes.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AttachmentRequiredCardType {
    Creature,
    Permanent,
    Planeswalker,
}

impl AttachmentRequiredCardType {
    /// Returns the specific [`CardType`] guard, or `None` for any `Permanent`.
    pub const fn as_card_type(self) -> Option<CardType> {
        match self {
            Self::Creature => Some(CardType::Creature),
            Self::Permanent => None,
            Self::Planeswalker => Some(CardType::Planeswalker),
        }
    }

    /// Checks whether a candidate permanent having `card_type` satisfies this guard.
    pub const fn matches_card_type(self, card_type: CardType) -> bool {
        match self {
            Self::Creature => matches!(card_type, CardType::Creature),
            Self::Permanent => true,
            Self::Planeswalker => matches!(card_type, CardType::Planeswalker),
        }
    }
}

/// Typed, validated `card: { "kind": "source_attachment", ... }` target descriptor
/// (envelope `schema_version` 1, 2, or 3).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct AttachedEffectTarget {
    pub relation: AttachmentRelation,
    pub required_card_type: AttachmentRequiredCardType,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub required_color: Option<ManaColor>,
    pub envelope_version: u16,
}

impl AttachedEffectTarget {
    /// Validates descriptor invariants and the enclosing lowering `schema_version >= 6` gate.
    pub fn validate(&self, lowering_schema_version: u16) -> LoweringResult<()> {
        if lowering_schema_version < MIN_SOURCE_ATTACHMENT_SCHEMA_VERSION {
            return Err(err(
                "source_attachment `card` instruction requires schema_version >= 6",
            ));
        }
        match self.envelope_version {
            1 | 2 => {
                if self.required_color.is_some() {
                    return Err(err(format!(
                        "source_attachment v{} cannot carry `required_color`",
                        self.envelope_version
                    )));
                }
            }
            3 => {
                let color = self.required_color.ok_or_else(|| {
                    err("source_attachment v3 requires `required_color`")
                })?;
                if color == ManaColor::Colorless {
                    return Err(err(
                        "source_attachment v3 `required_color` must be W, U, B, R, or G",
                    ));
                }
            }
            other => {
                return Err(err(format!(
                    "source_attachment has unsupported `schema_version` {other} (expected 1, 2, or 3)"
                )));
            }
        }
        Ok(())
    }

    /// Returns whether a candidate attached permanent's type matches `required_card_type`.
    pub const fn matches_card_type(&self, card_type: CardType) -> bool {
        self.required_card_type.matches_card_type(card_type)
    }

    /// Returns whether a candidate attached permanent's colors satisfy `required_color`.
    pub fn matches_color(&self, colors: &[ManaColor]) -> bool {
        match self.required_color {
            Some(required) => colors.contains(&required),
            None => true,
        }
    }
}

/// Typed, validated instruction payload targeting the source's attached object across
/// all 6 Wave 8 `source_attachment` opcodes.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "op", rename_all = "snake_case")]
pub enum AttachedOperationSpec {
    ModifyStats {
        target: AttachedEffectTarget,
        modifier: Modifier,
    },
    PlaceCounters {
        target: AttachedEffectTarget,
        counter: CounterKind,
        amount: u32,
    },
    Regenerate {
        target: AttachedEffectTarget,
    },
    Untap {
        target: AttachedEffectTarget,
    },
    Tap {
        target: AttachedEffectTarget,
    },
    GrantDeclarationRestriction {
        target: AttachedEffectTarget,
        restriction: DeclarationRestriction,
    },
}

impl AttachedOperationSpec {
    /// Returns the attached-object target descriptor for this operation.
    pub const fn target(&self) -> &AttachedEffectTarget {
        match self {
            Self::ModifyStats { target, .. }
            | Self::PlaceCounters { target, .. }
            | Self::Regenerate { target }
            | Self::Untap { target }
            | Self::Tap { target }
            | Self::GrantDeclarationRestriction { target, .. } => target,
        }
    }

    /// Returns the source opcode name corresponding to this spec.
    pub const fn opcode(&self) -> &'static str {
        match self {
            Self::ModifyStats { .. } => "modify_stats_until_end_of_turn",
            Self::PlaceCounters { .. } => "place_counters",
            Self::Regenerate { .. } => "regenerate",
            Self::Untap { .. } => "untap",
            Self::Tap { .. } => "tap",
            Self::GrantDeclarationRestriction { .. } => {
                "grant_declaration_restriction_until_end_of_turn"
            }
        }
    }

    /// Returns the planned `Operation` variant name in `artifacts/instruction.rs`.
    pub const fn missing_operation_variant(&self) -> &'static str {
        match self {
            Self::ModifyStats { .. } => "Operation::ModifyAttached",
            Self::PlaceCounters { .. } => "Operation::AddCountersToAttached",
            Self::Regenerate { .. } => "Operation::RegenerateAttached",
            Self::Untap { .. } => "Operation::UntapAttached",
            Self::Tap { .. } => "Operation::TapAttached",
            Self::GrantDeclarationRestriction { .. } => {
                "Operation::GrantAttachedDeclarationRestriction"
            }
        }
    }

    /// Validates both the attached target descriptor and the opcode-specific payload.
    pub fn validate(&self, lowering_schema_version: u16) -> LoweringResult<()> {
        self.target().validate(lowering_schema_version)?;
        match self {
            Self::ModifyStats { modifier, .. } => {
                if !modifier.is_valid() {
                    return Err(err(
                        "modify_stats_until_end_of_turn on `source_attachment` must change power or toughness",
                    ));
                }
                if !modifier.keywords.is_empty() {
                    return Err(err(
                        "modify_stats_until_end_of_turn on `source_attachment` cannot grant keywords",
                    ));
                }
            }
            Self::PlaceCounters { amount, .. } => {
                if *amount == 0 {
                    return Err(err(
                        "place_counters on `source_attachment` requires a positive integer `amount`",
                    ));
                }
            }
            Self::Regenerate { .. }
            | Self::Untap { .. }
            | Self::Tap { .. }
            | Self::GrantDeclarationRestriction { .. } => {}
        }
        Ok(())
    }
}

/// Fast predicate for `lowering/instructions.rs` hook routing.
///
/// Returns `true` when `map["card"]` is an object with `kind == "source_attachment"`.
pub fn is_source_attachment_card(map: &Map<String, Value>) -> bool {
    map.get("card")
        .and_then(Value::as_object)
        .and_then(|card| card.get("kind"))
        .and_then(Value::as_str)
        == Some(SOURCE_ATTACHMENT_KIND)
}

fn parse_required_color(raw: &str) -> Option<ManaColor> {
    match raw {
        "W" => Some(ManaColor::White),
        "U" => Some(ManaColor::Blue),
        "B" => Some(ManaColor::Black),
        "R" => Some(ManaColor::Red),
        "G" => Some(ManaColor::Green),
        _ => None,
    }
}

/// Strictly parses and validates a `{ "kind": "source_attachment", ... }` descriptor
/// matching envelope `schema_version` 1, 2, or 3 (mirroring W8-18 `parse_source_attachment_ref`).
pub fn parse_source_attachment_ref(val: &Value) -> LoweringResult<AttachedEffectTarget> {
    let map = val
        .as_object()
        .ok_or_else(|| err("source_attachment `card` must be an object"))?;
    let kind = map
        .get("kind")
        .ok_or_else(|| err("source_attachment requires string `kind`"))?;
    if exact_str(kind, "source_attachment.kind")? != SOURCE_ATTACHMENT_KIND {
        return Err(err(
            "structured `card` descriptor requires `kind: \"source_attachment\"`",
        ));
    }

    let sv_val = map
        .get("schema_version")
        .ok_or_else(|| err("source_attachment requires integer `schema_version`"))?;
    let envelope_version = exact_u16(sv_val, "source_attachment.schema_version")?;
    match envelope_version {
        1 | 2 => require_exact_map_keys(map, V1_V2_CARD_KEYS, "source_attachment")?,
        3 => require_exact_map_keys(map, V3_CARD_KEYS, "source_attachment")?,
        other => {
            return Err(err(format!(
                "source_attachment has unsupported `schema_version` {other} (expected 1, 2, or 3)"
            )));
        }
    }

    let relation = match exact_str(&map["relation"], "source_attachment.relation")? {
        "enchanted_object" => AttachmentRelation::EnchantedObject,
        "equipped_object" => AttachmentRelation::EquippedObject,
        other => {
            return Err(err(format!(
                "source_attachment has unsupported `relation` `{other}`"
            )));
        }
    };

    let required_card_type = match exact_str(
        &map["required_card_type"],
        "source_attachment.required_card_type",
    )? {
        "creature" => AttachmentRequiredCardType::Creature,
        "permanent" => AttachmentRequiredCardType::Permanent,
        "planeswalker" => AttachmentRequiredCardType::Planeswalker,
        other => {
            return Err(err(format!(
                "source_attachment has unsupported `required_card_type` `{other}`"
            )));
        }
    };

    let required_color = if envelope_version == 3 {
        let color_str = exact_str(
            &map["required_color"],
            "source_attachment.required_color",
        )?;
        let color = parse_required_color(color_str).ok_or_else(|| {
            err(format!(
                "source_attachment has invalid `required_color` `{color_str}` (expected W, U, B, R, or G)"
            ))
        })?;
        Some(color)
    } else {
        None
    };

    Ok(AttachedEffectTarget {
        relation,
        required_card_type,
        required_color,
        envelope_version,
    })
}

fn lower_attached_modify_stats(
    map: &Map<String, Value>,
    target: AttachedEffectTarget,
) -> LoweringResult<AttachedOperationSpec> {
    require_exact_map_keys(
        map,
        &["op", "card", "power", "toughness"],
        "modify_stats_until_end_of_turn",
    )?;
    let power_val = &map["power"];
    if let Some(obj) = power_val.as_object() {
        let kind = obj.get("kind").and_then(Value::as_str).unwrap_or("unknown");
        return Err(err(format!(
            "modify_stats_until_end_of_turn on `source_attachment` has dynamic `power` kind `{kind}` requiring Operation::ModifyAttachedQuantity"
        )));
    }
    let toughness_val = &map["toughness"];
    if let Some(obj) = toughness_val.as_object() {
        let kind = obj.get("kind").and_then(Value::as_str).unwrap_or("unknown");
        return Err(err(format!(
            "modify_stats_until_end_of_turn on `source_attachment` has dynamic `toughness` kind `{kind}` requiring Operation::ModifyAttachedQuantity"
        )));
    }
    let power = exact_i32(power_val, "modify_stats_until_end_of_turn.power")?;
    let toughness = exact_i32(toughness_val, "modify_stats_until_end_of_turn.toughness")?;
    let modifier = Modifier {
        power,
        toughness,
        keywords: Vec::new(),
    };
    if !modifier.is_valid() {
        return Err(err(
            "modify_stats_until_end_of_turn on `source_attachment` must change power or toughness",
        ));
    }
    Ok(AttachedOperationSpec::ModifyStats { target, modifier })
}

fn lower_attached_place_counters(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    target: AttachedEffectTarget,
) -> LoweringResult<AttachedOperationSpec> {
    require_exact_map_keys(
        map,
        &["op", "card", "counter", "amount", "source"],
        "place_counters",
    )?;
    let source = exact_str(&map["source"], "place_counters.source")?;
    if source != "$source" {
        return Err(err(
            "place_counters on `source_attachment` requires `source: \"$source\"`",
        ));
    }
    let counter_name = exact_str(&map["counter"], "place_counters.counter")?;
    let counter = lower_counter_kind(counter_name, ctx.schema_version)?;

    let amount_val = &map["amount"];
    if let Some(obj) = amount_val.as_object() {
        let kind = obj.get("kind").and_then(Value::as_str).unwrap_or("unknown");
        return Err(err(format!(
            "place_counters on `source_attachment` has dynamic `amount` kind `{kind}` requiring Operation::AddDynamicCountersToAttached"
        )));
    }
    let amount = exact_u32(amount_val, "place_counters.amount")?;
    if amount == 0 {
        return Err(err(
            "place_counters on `source_attachment` requires a positive integer `amount`",
        ));
    }
    Ok(AttachedOperationSpec::PlaceCounters {
        target,
        counter,
        amount,
    })
}

fn lower_attached_tap(
    map: &Map<String, Value>,
    target: AttachedEffectTarget,
) -> LoweringResult<AttachedOperationSpec> {
    if let Some(unattach) = map.get("tap_enchanted_unattach_equipment") {
        require_exact_map_keys(
            map,
            &["op", "card", "tap_enchanted_unattach_equipment"],
            "tap",
        )?;
        let flag = exact_u32(unattach, "tap.tap_enchanted_unattach_equipment")?;
        if flag != 1 {
            return Err(err(
                "tap `tap_enchanted_unattach_equipment` must be integer 1",
            ));
        }
        return Err(err(format!(
            "tap on `source_attachment` (relation={:?}, required_card_type={:?}, sv={}) with `tap_enchanted_unattach_equipment=1` requires missing variant Operation::TapAttachedAndUnattachEquipment",
            target.relation, target.required_card_type, target.envelope_version,
        )));
    }
    require_exact_map_keys(map, &["op", "card"], "tap")?;
    Ok(AttachedOperationSpec::Tap { target })
}

fn lower_attached_declaration_restriction(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    target: AttachedEffectTarget,
) -> LoweringResult<AttachedOperationSpec> {
    require_exact_map_keys(
        map,
        &["op", "card", "restriction"],
        "grant_declaration_restriction_until_end_of_turn",
    )?;
    let raw = &map["restriction"];
    // Handle corpus dict form `{ "kind": "attack_each_combat_this_turn", "schema_version": 3 }`
    // (e.g. Nettling Curse) which `combat_restrictions::lower_declaration_restriction` only
    // accepts in string form.
    let restriction = if let Some(obj) = raw.as_object() {
        if obj.get("kind").and_then(Value::as_str) == Some("attack_each_combat_this_turn") {
            require_exact_map_keys(
                obj,
                &["kind", "schema_version"],
                "grant_declaration_restriction_until_end_of_turn.restriction",
            )?;
            let sv = exact_u16(
                &obj["schema_version"],
                "grant_declaration_restriction_until_end_of_turn.restriction.schema_version",
            )?;
            if sv != 3 {
                return Err(err(format!(
                    "attack_each_combat_this_turn restriction object has unsupported `schema_version` {sv} (expected 3)"
                )));
            }
            DeclarationRestriction::AttackEachCombatIfAble
        } else {
            lower_declaration_restriction(raw, ctx.schema_version)?
        }
    } else {
        lower_declaration_restriction(raw, ctx.schema_version)?
    };

    Ok(AttachedOperationSpec::GrantDeclarationRestriction {
        target,
        restriction,
    })
}

/// Parses and validates a `source_attachment` instruction across all 6 Wave 8 opcodes
/// into a typed [`AttachedOperationSpec`].
pub fn lower_source_attachment_spec(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<AttachedOperationSpec> {
    if ctx.schema_version < MIN_SOURCE_ATTACHMENT_SCHEMA_VERSION {
        return Err(err(
            "source_attachment `card` instruction requires schema_version >= 6",
        ));
    }
    if !targets.is_empty() {
        return Err(err(
            "source_attachment `card` instruction cannot bind additional announced targets",
        ));
    }
    let op_val = map
        .get("op")
        .ok_or_else(|| err("instruction requires string `op`"))?;
    let op = exact_str(op_val, "instruction.op")?;
    let card = map
        .get("card")
        .ok_or_else(|| err("source_attachment handler requires field `card`"))?;
    let target = parse_source_attachment_ref(card)?;
    target.validate(ctx.schema_version)?;

    let spec = match op {
        "modify_stats_until_end_of_turn" => lower_attached_modify_stats(map, target)?,
        "place_counters" => lower_attached_place_counters(ctx, map, target)?,
        "regenerate" => {
            require_exact_map_keys(map, &["op", "card"], "regenerate")?;
            AttachedOperationSpec::Regenerate { target }
        }
        "untap" => {
            require_exact_map_keys(map, &["op", "card"], "untap")?;
            AttachedOperationSpec::Untap { target }
        }
        "tap" => lower_attached_tap(map, target)?,
        "grant_declaration_restriction_until_end_of_turn" => {
            lower_attached_declaration_restriction(ctx, map, target)?
        }
        other => {
            return Err(err(format!(
                "source_attachment `card` is not supported on opcode `{other}`"
            )));
        }
    };
    spec.validate(ctx.schema_version)?;
    Ok(spec)
}

/// Fail-closed lowering hook for `lowering/instructions.rs`.
///
/// Validates the full instruction into [`AttachedOperationSpec`] first, then returns
/// the exact missing `Operation::*Attached` variant diagnostic until
/// `artifacts/instruction.rs` defines those variants.
pub fn lower_source_attachment_card_gap_w8(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let spec = lower_source_attachment_spec(ctx, map, targets)?;
    let target = spec.target();
    Err(err(format!(
        "opcode `{}` with `card.kind = source_attachment` (relation={:?}, required_card_type={:?}, required_color={:?}, sv={}) requires new {} variant in `artifacts/instruction.rs`",
        spec.opcode(),
        target.relation,
        target.required_card_type,
        target.required_color,
        target.envelope_version,
        spec.missing_operation_variant(),
    )))
}

// ---------------------------------------------------------------------------
// Focused unit tests (positive + adjacent reject + pre-v6 gate)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::lowering::input::{AbilityIR, CardProgram, CardRecord};
    use serde_json::json;

    fn parse_obj(value: Value) -> Map<String, Value> {
        value.as_object().expect("json object").clone()
    }

    fn make_ability(event: &str, active_zone: &str) -> AbilityIR {
        serde_json::from_value(json!({
            "ability_id": "ab1",
            "key": "test:ab1",
            "event": event,
            "active_zone": active_zone,
            "coverage": [],
            "capability_dependencies": [],
            "effects": []
        }))
        .expect("minimal AbilityIR")
    }

    fn make_record_and_program() -> (CardRecord, CardProgram) {
        let record: CardRecord = serde_json::from_value(json!({
            "oracle_id": "00000000-0000-0000-0000-000000000000",
            "name": "Synthetic Source Attachment Card",
            "faces": []
        }))
        .expect("minimal CardRecord");
        let program: CardProgram = serde_json::from_value(json!({
            "faces": [{
                "face_id": "front",
                "name": "Synthetic Source Attachment Card",
                "type_line": "Enchantment — Aura"
            }],
            "abilities": []
        }))
        .expect("minimal CardProgram");
        (record, program)
    }

    #[test]
    fn parses_all_six_opcodes_and_v1_v2_v3_envelopes() {
        let (record, program) = make_record_and_program();
        let ab = make_ability("activate", "battlefield");
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ab);

        // 1. modify_stats_until_end_of_turn — Adventuring Gear (equipped_object, permanent, v2)
        let adventuring_gear = parse_obj(json!({
            "op": "modify_stats_until_end_of_turn",
            "power": 2,
            "toughness": 2,
            "card": {
                "kind": "source_attachment",
                "relation": "equipped_object",
                "required_card_type": "permanent",
                "schema_version": 2
            }
        }));
        assert!(is_source_attachment_card(&adventuring_gear));
        assert_eq!(
            lower_source_attachment_spec(&ctx, &adventuring_gear, &[]).unwrap(),
            AttachedOperationSpec::ModifyStats {
                target: AttachedEffectTarget {
                    relation: AttachmentRelation::EquippedObject,
                    required_card_type: AttachmentRequiredCardType::Permanent,
                    required_color: None,
                    envelope_version: 2,
                },
                modifier: Modifier {
                    power: 2,
                    toughness: 2,
                    keywords: Vec::new(),
                },
            }
        );

        // 2. modify_stats_until_end_of_turn — Keldon Mantle pump (+1/+0, enchanted_object, permanent, v2)
        let keldon_pump = parse_obj(json!({
            "op": "modify_stats_until_end_of_turn",
            "power": 1,
            "toughness": 0,
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "permanent",
                "schema_version": 2
            }
        }));
        assert_eq!(
            lower_source_attachment_spec(&ctx, &keldon_pump, &[])
                .unwrap()
                .missing_operation_variant(),
            "Operation::ModifyAttached"
        );

        // 3. regenerate — Keldon Mantle & Ring of Xathrid (v1)
        let keldon_regen = parse_obj(json!({
            "op": "regenerate",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "creature",
                "schema_version": 1
            }
        }));
        assert_eq!(
            lower_source_attachment_spec(&ctx, &keldon_regen, &[]).unwrap(),
            AttachedOperationSpec::Regenerate {
                target: AttachedEffectTarget {
                    relation: AttachmentRelation::EnchantedObject,
                    required_card_type: AttachmentRequiredCardType::Creature,
                    required_color: None,
                    envelope_version: 1,
                },
            }
        );

        let ring_xathrid_regen = parse_obj(json!({
            "op": "regenerate",
            "card": {
                "kind": "source_attachment",
                "relation": "equipped_object",
                "required_card_type": "creature",
                "schema_version": 1
            }
        }));
        assert_eq!(
            lower_source_attachment_spec(&ctx, &ring_xathrid_regen, &[])
                .unwrap()
                .missing_operation_variant(),
            "Operation::RegenerateAttached"
        );

        // 4. place_counters — Ring of Valkas (v3, required_color: "R"), Shape of the Wiitigo (v1),
        //    Tarrian's Soulcleaver (v1), Vivien's Talent (planeswalker + loyalty)
        let ring_valkas = parse_obj(json!({
            "op": "place_counters",
            "amount": 1,
            "counter": "+1/+1",
            "source": "$source",
            "card": {
                "kind": "source_attachment",
                "relation": "equipped_object",
                "required_card_type": "creature",
                "required_color": "R",
                "schema_version": 3
            }
        }));
        let spec_rv = lower_source_attachment_spec(&ctx, &ring_valkas, &[]).unwrap();
        assert_eq!(
            spec_rv,
            AttachedOperationSpec::PlaceCounters {
                target: AttachedEffectTarget {
                    relation: AttachmentRelation::EquippedObject,
                    required_card_type: AttachmentRequiredCardType::Creature,
                    required_color: Some(ManaColor::Red),
                    envelope_version: 3,
                },
                counter: CounterKind::PlusOnePlusOne,
                amount: 1,
            }
        );
        assert!(spec_rv.target().matches_color(&[ManaColor::Red]));
        assert!(!spec_rv.target().matches_color(&[ManaColor::Blue]));

        let shape_wiitigo = parse_obj(json!({
            "op": "place_counters",
            "amount": 6,
            "counter": "+1/+1",
            "source": "$source",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "creature",
                "schema_version": 1
            }
        }));
        assert_eq!(
            lower_source_attachment_spec(&ctx, &shape_wiitigo, &[]).unwrap(),
            AttachedOperationSpec::PlaceCounters {
                target: AttachedEffectTarget {
                    relation: AttachmentRelation::EnchantedObject,
                    required_card_type: AttachmentRequiredCardType::Creature,
                    required_color: None,
                    envelope_version: 1,
                },
                counter: CounterKind::PlusOnePlusOne,
                amount: 6,
            }
        );

        let soulcleaver = parse_obj(json!({
            "op": "place_counters",
            "amount": 1,
            "counter": "+1/+1",
            "source": "$source",
            "card": {
                "kind": "source_attachment",
                "relation": "equipped_object",
                "required_card_type": "creature",
                "schema_version": 1
            }
        }));
        assert!(lower_source_attachment_spec(&ctx, &soulcleaver, &[]).is_ok());

        let vivien_talent = parse_obj(json!({
            "op": "place_counters",
            "amount": 1,
            "counter": "loyalty",
            "source": "$source",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "planeswalker",
                "schema_version": 1
            }
        }));
        let spec_vt = lower_source_attachment_spec(&ctx, &vivien_talent, &[]).unwrap();
        assert_eq!(
            spec_vt.target().required_card_type.as_card_type(),
            Some(CardType::Planeswalker)
        );
        assert!(spec_vt.target().matches_card_type(CardType::Planeswalker));
        assert!(!spec_vt.target().matches_card_type(CardType::Creature));

        // 5. tap — Waterknot / Charmed Sleep / Capture Sphere (v1)
        let waterknot = parse_obj(json!({
            "op": "tap",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "creature",
                "schema_version": 1
            }
        }));
        assert_eq!(
            lower_source_attachment_spec(&ctx, &waterknot, &[]).unwrap(),
            AttachedOperationSpec::Tap {
                target: AttachedEffectTarget {
                    relation: AttachmentRelation::EnchantedObject,
                    required_card_type: AttachmentRequiredCardType::Creature,
                    required_color: None,
                    envelope_version: 1,
                },
            }
        );

        // 6. untap — Freed from the Real (v1 creature), Silken Strength (v1 permanent),
        //    Sting, the Glinting Dagger (v2 equipped creature)
        let freed = parse_obj(json!({
            "op": "untap",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "creature",
                "schema_version": 1
            }
        }));
        assert_eq!(
            lower_source_attachment_spec(&ctx, &freed, &[])
                .unwrap()
                .missing_operation_variant(),
            "Operation::UntapAttached"
        );

        let silken = parse_obj(json!({
            "op": "untap",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "permanent",
                "schema_version": 1
            }
        }));
        assert!(lower_source_attachment_spec(&ctx, &silken, &[]).is_ok());

        let sting = parse_obj(json!({
            "op": "untap",
            "card": {
                "kind": "source_attachment",
                "relation": "equipped_object",
                "required_card_type": "creature",
                "schema_version": 2
            }
        }));
        assert_eq!(
            lower_source_attachment_spec(&ctx, &sting, &[]).unwrap(),
            AttachedOperationSpec::Untap {
                target: AttachedEffectTarget {
                    relation: AttachmentRelation::EquippedObject,
                    required_card_type: AttachmentRequiredCardType::Creature,
                    required_color: None,
                    envelope_version: 2,
                },
            }
        );

        // 7. grant_declaration_restriction_until_end_of_turn — Nettling Curse (v2 + dict v3)
        let nettling = parse_obj(json!({
            "op": "grant_declaration_restriction_until_end_of_turn",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "creature",
                "schema_version": 2
            },
            "restriction": {
                "kind": "attack_each_combat_this_turn",
                "schema_version": 3
            }
        }));
        assert_eq!(
            lower_source_attachment_spec(&ctx, &nettling, &[]).unwrap(),
            AttachedOperationSpec::GrantDeclarationRestriction {
                target: AttachedEffectTarget {
                    relation: AttachmentRelation::EnchantedObject,
                    required_card_type: AttachmentRequiredCardType::Creature,
                    required_color: None,
                    envelope_version: 2,
                },
                restriction: DeclarationRestriction::AttackEachCombatIfAble,
            }
        );
    }

    #[test]
    fn gap_hook_reports_exact_missing_operation_variants() {
        let (record, program) = make_record_and_program();
        let ab = make_ability("activate", "battlefield");
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ab);
        let mut derivs = Vec::new();

        let cases: &[(Value, &str)] = &[
            (
                json!({
                    "op": "modify_stats_until_end_of_turn",
                    "power": 2,
                    "toughness": 2,
                    "card": { "kind": "source_attachment", "relation": "equipped_object", "required_card_type": "permanent", "schema_version": 2 }
                }),
                "Operation::ModifyAttached",
            ),
            (
                json!({
                    "op": "place_counters",
                    "amount": 1,
                    "counter": "+1/+1",
                    "source": "$source",
                    "card": { "kind": "source_attachment", "relation": "equipped_object", "required_card_type": "creature", "required_color": "B", "schema_version": 3 }
                }),
                "Operation::AddCountersToAttached",
            ),
            (
                json!({
                    "op": "regenerate",
                    "card": { "kind": "source_attachment", "relation": "enchanted_object", "required_card_type": "creature", "schema_version": 1 }
                }),
                "Operation::RegenerateAttached",
            ),
            (
                json!({
                    "op": "untap",
                    "card": { "kind": "source_attachment", "relation": "equipped_object", "required_card_type": "creature", "schema_version": 2 }
                }),
                "Operation::UntapAttached",
            ),
            (
                json!({
                    "op": "tap",
                    "card": { "kind": "source_attachment", "relation": "enchanted_object", "required_card_type": "creature", "schema_version": 1 }
                }),
                "Operation::TapAttached",
            ),
            (
                json!({
                    "op": "grant_declaration_restriction_until_end_of_turn",
                    "restriction": { "kind": "attack_each_combat_this_turn", "schema_version": 3 },
                    "card": { "kind": "source_attachment", "relation": "enchanted_object", "required_card_type": "creature", "schema_version": 2 }
                }),
                "Operation::GrantAttachedDeclarationRestriction",
            ),
        ];

        for (raw, expected_variant) in cases {
            let map = parse_obj(raw.clone());
            let msg = lower_source_attachment_card_gap_w8(&ctx, &map, &[], &mut derivs)
                .unwrap_err()
                .message;
            assert!(
                msg.contains(expected_variant),
                "expected `{expected_variant}` in error `{msg}`"
            );
        }
    }

    #[test]
    fn rejects_adjacent_malformed_shapes_and_pre_v6_contexts() {
        let (record, program) = make_record_and_program();
        let ab = make_ability("activate", "battlefield");
        let mut ctx_v6 = LoweringContext::new(&record, &program, 6);
        ctx_v6.current_ability = Some(&ab);
        let mut ctx_v5 = LoweringContext::new(&record, &program, 5);
        ctx_v5.current_ability = Some(&ab);
        let mut derivs = Vec::new();

        let waterknot = parse_obj(json!({
            "op": "tap",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "creature",
                "schema_version": 1
            }
        }));

        // Pre-v6 gate
        assert!(
            lower_source_attachment_spec(&ctx_v5, &waterknot, &[])
                .unwrap_err()
                .message
                .contains("schema_version >= 6")
        );
        assert!(
            lower_source_attachment_card_gap_w8(&ctx_v5, &waterknot, &[], &mut derivs).is_err()
        );

        // Additional announced target rejected
        assert!(
            lower_source_attachment_spec(&ctx_v6, &waterknot, &[TargetRequirement::Creature])
                .is_err()
        );

        // Predicate helper rejects plain string card binding
        assert!(!is_source_attachment_card(&parse_obj(json!({
            "op": "tap",
            "card": "$target.0"
        }))));

        // Descriptor envelope rejects: v3 missing color, v3 colorless, v1 with color, v4,
        // extra key, bad relation, non-6-opcode card type `land`
        for bad_card in [
            json!({ "kind": "source_attachment", "relation": "equipped_object", "required_card_type": "creature", "schema_version": 3 }),
            json!({ "kind": "source_attachment", "relation": "equipped_object", "required_card_type": "creature", "required_color": "C", "schema_version": 3 }),
            json!({ "kind": "source_attachment", "relation": "equipped_object", "required_card_type": "creature", "required_color": "R", "schema_version": 1 }),
            json!({ "kind": "source_attachment", "relation": "equipped_object", "required_card_type": "creature", "schema_version": 4 }),
            json!({ "kind": "source_attachment", "relation": "enchanted_object", "required_card_type": "creature", "schema_version": 1, "extra": true }),
            json!({ "kind": "source_attachment", "relation": "fortified_object", "required_card_type": "land", "schema_version": 1 }),
            json!({ "kind": "source_attachment", "relation": "enchanted_object", "required_card_type": "land", "schema_version": 1 }),
        ] {
            assert!(
                parse_source_attachment_ref(&bad_card).is_err(),
                "expected rejection for {bad_card}"
            );
        }

        // Dynamic power (Demonspine Whip), zero stat delta, dynamic counter amount (Hydra's Growth),
        // wrong source binding, zero amount, tap_enchanted_unattach_equipment (Tamiyo's Compleation),
        // unsupported opcode (destroy)
        let adjacent_ops: &[(Value, &str)] = &[
            (
                json!({
                    "op": "modify_stats_until_end_of_turn",
                    "power": { "coefficient": 1, "kind": "cast_x_effect_amount", "schema_version": 1 },
                    "toughness": 0,
                    "card": { "kind": "source_attachment", "relation": "equipped_object", "required_card_type": "permanent", "schema_version": 2 }
                }),
                "Operation::ModifyAttachedQuantity",
            ),
            (
                json!({
                    "op": "modify_stats_until_end_of_turn",
                    "power": 0,
                    "toughness": 0,
                    "card": { "kind": "source_attachment", "relation": "equipped_object", "required_card_type": "permanent", "schema_version": 2 }
                }),
                "must change power or toughness",
            ),
            (
                json!({
                    "op": "place_counters",
                    "amount": { "kind": "existing_named_counter_count", "schema_version": 1 },
                    "counter": "+1/+1",
                    "source": "$source",
                    "card": { "kind": "source_attachment", "relation": "enchanted_object", "required_card_type": "creature", "schema_version": 1 }
                }),
                "Operation::AddDynamicCountersToAttached",
            ),
            (
                json!({
                    "op": "place_counters",
                    "amount": 1,
                    "counter": "+1/+1",
                    "source": "$target.0",
                    "card": { "kind": "source_attachment", "relation": "enchanted_object", "required_card_type": "creature", "schema_version": 1 }
                }),
                "$source",
            ),
            (
                json!({
                    "op": "place_counters",
                    "amount": 0,
                    "counter": "+1/+1",
                    "source": "$source",
                    "card": { "kind": "source_attachment", "relation": "enchanted_object", "required_card_type": "creature", "schema_version": 1 }
                }),
                "positive integer",
            ),
            (
                json!({
                    "op": "tap",
                    "tap_enchanted_unattach_equipment": 1,
                    "card": { "kind": "source_attachment", "relation": "enchanted_object", "required_card_type": "permanent", "schema_version": 1 }
                }),
                "Operation::TapAttachedAndUnattachEquipment",
            ),
            (
                json!({
                    "op": "destroy",
                    "card": { "kind": "source_attachment", "relation": "enchanted_object", "required_card_type": "creature", "schema_version": 1 }
                }),
                "not supported on opcode",
            ),
        ];

        for (raw, expected_substr) in adjacent_ops {
            let map = parse_obj(raw.clone());
            let msg = lower_source_attachment_spec(&ctx_v6, &map, &[])
                .unwrap_err()
                .message;
            assert!(
                msg.contains(expected_substr),
                "expected `{expected_substr}` in error `{msg}` for {raw}"
            );
        }

        // Unrepresented counter kind (-0/-1, Takklemaggot / Essence Flare) fails closed via lower_counter_kind
        let neg01 = parse_obj(json!({
            "op": "place_counters",
            "amount": 1,
            "counter": "-0/-1",
            "source": "$source",
            "card": { "kind": "source_attachment", "relation": "enchanted_object", "required_card_type": "creature", "schema_version": 1 }
        }));
        assert!(lower_source_attachment_spec(&ctx_v6, &neg01, &[]).is_err());

        // Bad restriction schema_version on Nettling Curse dict shape
        let bad_nettling = parse_obj(json!({
            "op": "grant_declaration_restriction_until_end_of_turn",
            "restriction": { "kind": "attack_each_combat_this_turn", "schema_version": 2 },
            "card": { "kind": "source_attachment", "relation": "enchanted_object", "required_card_type": "creature", "schema_version": 2 }
        }));
        assert!(lower_source_attachment_spec(&ctx_v6, &bad_nettling, &[]).is_err());
    }
}
