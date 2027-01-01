//! W8_HOOKLIST:
//!   In `lowering/mod.rs`:
//!     pub mod w8_source_attachment;
//!   In `lowering/instructions.rs` (when `map.get("card").is_some_and(serde_json::Value::is_object)`):
//!     - `modify_stats_until_end_of_turn` (`lower_target_or_source_modifier`):
//!         if crate::lowering::w8_source_attachment::is_source_attachment_card(map) {
//!             return crate::lowering::w8_source_attachment::lower_source_attachment_card_gap_w8(
//!                 ctx, map, targets, derivatives,
//!             );
//!         }
//!     - `place_counters` (`lower_place_counters`):
//!         if crate::lowering::w8_source_attachment::is_source_attachment_card(map) {
//!             return crate::lowering::w8_source_attachment::lower_source_attachment_card_gap_w8(
//!                 ctx, map, targets, derivatives,
//!             );
//!         }
//!     - `regenerate` (`lower_regenerate`):
//!         if crate::lowering::w8_source_attachment::is_source_attachment_card(map) {
//!             return crate::lowering::w8_source_attachment::lower_source_attachment_card_gap_w8(
//!                 ctx, map, targets, derivatives,
//!             );
//!         }
//!     - `untap` (`lower_untap`):
//!         if crate::lowering::w8_source_attachment::is_source_attachment_card(map) {
//!             return crate::lowering::w8_source_attachment::lower_source_attachment_card_gap_w8(
//!                 ctx, map, targets, derivatives,
//!             );
//!         }
//!     - `tap` (`lower_tap`):
//!         if crate::lowering::w8_source_attachment::is_source_attachment_card(map) {
//!             return crate::lowering::w8_source_attachment::lower_source_attachment_card_gap_w8(
//!                 ctx, map, targets, derivatives,
//!             );
//!         }
//!     - `grant_declaration_restriction_until_end_of_turn` (`lower_declaration_restriction`):
//!         if crate::lowering::w8_source_attachment::is_source_attachment_card(map) {
//!             return crate::lowering::w8_source_attachment::lower_source_attachment_card_gap_w8(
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

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::continuous::RecipientBinding;
use _np_rules_native::game::artifacts::instruction::{
    CounterKind, Operation, SourceAttachmentRelation,
};
use _np_rules_native::game::artifacts::{
    CardType, ManaColor, ObjectPredicate, TokenDefinition,
};
use _np_rules_native::game::combat::declaration_rules::DeclarationRestriction;
use _np_rules_native::game::layers::Modifier;
use _np_rules_native::game::state::Zone;

use crate::lowering::combat_restrictions::lower_declaration_restriction;
use crate::lowering::context::{
    LoweringContext, LoweringResult, exact_i32, exact_str, exact_u16, exact_u32,
    err,};
use crate::lowering::quantities::lower_counter_kind;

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
pub(crate) enum AttachmentRelation {
    EnchantedObject,
    EquippedObject,
}

impl AttachmentRelation {
    /// Converts this validated descriptor relation into the runtime
    /// [`SourceAttachmentRelation`] enum.
    pub(crate) const fn to_source_attachment_relation(self) -> SourceAttachmentRelation {
        match self {
            Self::EnchantedObject => SourceAttachmentRelation::EnchantedObject,
            Self::EquippedObject => SourceAttachmentRelation::EquippedObject,
        }
    }
}

/// Closed permanent-type guard carried by `source_attachment` descriptors
/// on Wave 8/9 attached-object opcodes.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum AttachmentRequiredCardType {
    Creature,
    Land,
    Permanent,
    Planeswalker,
}

impl AttachmentRequiredCardType {
    /// Returns the specific [`CardType`] guard, or `None` for any `Permanent`.
    pub(crate) const fn as_card_type(self) -> Option<CardType> {
        match self {
            Self::Creature => Some(CardType::Creature),
            Self::Land => Some(CardType::Land),
            Self::Permanent => None,
            Self::Planeswalker => Some(CardType::Planeswalker),
        }
    }

    /// Checks whether a candidate permanent having `card_type` satisfies this guard.
    pub(crate) const fn matches_card_type(self, card_type: CardType) -> bool {
        match self {
            Self::Creature => matches!(card_type, CardType::Creature),
            Self::Land => matches!(card_type, CardType::Land),
            Self::Permanent => true,
            Self::Planeswalker => matches!(card_type, CardType::Planeswalker),
        }
    }
}

/// Typed, validated `card: { "kind": "source_attachment", ... }` target descriptor
/// (envelope `schema_version` 1, 2, or 3).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub(crate) struct AttachedEffectTarget {
    pub(crate) relation: AttachmentRelation,
    pub(crate) required_card_type: AttachmentRequiredCardType,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) required_color: Option<ManaColor>,
    pub(crate) envelope_version: u16,
}

impl AttachedEffectTarget {
    /// Validates descriptor invariants and the enclosing lowering `schema_version >= 6` gate.
    pub(crate) fn validate(&self, lowering_schema_version: u16) -> LoweringResult<()> {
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
                let color = self
                    .required_color
                    .ok_or_else(|| err("source_attachment v3 requires `required_color`"))?;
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
    pub(crate) const fn matches_card_type(&self, card_type: CardType) -> bool {
        self.required_card_type.matches_card_type(card_type)
    }

    /// Returns whether a candidate attached permanent's colors satisfy `required_color`.
    pub(crate) fn matches_color(&self, colors: &[ManaColor]) -> bool {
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
pub(crate) enum AttachedOperationSpec {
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
        #[serde(default)]
        unattach_equipment: bool,
    },
    Exile {
        target: AttachedEffectTarget,
    },
    Destroy {
        target: AttachedEffectTarget,
    },
    GrantDeclarationRestriction {
        target: AttachedEffectTarget,
        restriction: DeclarationRestriction,
    },
}

impl AttachedOperationSpec {
    /// Returns the attached-object target descriptor for this operation.
    pub(crate) const fn target(&self) -> &AttachedEffectTarget {
        match self {
            Self::ModifyStats { target, .. }
            | Self::PlaceCounters { target, .. }
            | Self::Regenerate { target }
            | Self::Untap { target }
            | Self::Tap { target, .. }
            | Self::Exile { target }
            | Self::Destroy { target }
            | Self::GrantDeclarationRestriction { target, .. } => target,
        }
    }

    /// Returns the source opcode name corresponding to this spec.
    pub(crate) const fn opcode(&self) -> &'static str {
        match self {
            Self::ModifyStats { .. } => "modify_stats_until_end_of_turn",
            Self::PlaceCounters { .. } => "place_counters",
            Self::Regenerate { .. } => "regenerate",
            Self::Untap { .. } => "untap",
            Self::Tap { .. } => "tap",
            Self::Exile { .. } => "exile_permanent",
            Self::Destroy { .. } => "destroy",
            Self::GrantDeclarationRestriction { .. } => {
                "grant_declaration_restriction_until_end_of_turn"
            }
        }
    }

    /// Returns the runtime `Operation` variant name in `artifacts/instruction.rs`
    /// corresponding to this spec.
    pub(crate) const fn missing_operation_variant(&self) -> &'static str {
        match self {
            Self::ModifyStats { .. } => "Operation::ModifySourceAttachment",
            Self::PlaceCounters { .. } => "Operation::AddCountersToAttached",
            Self::Regenerate { .. } => "Operation::RegenerateSourceAttachment",
            Self::Untap { .. } => "Operation::UntapSourceAttachment",
            Self::Tap { .. } => "Operation::TapSourceAttachment",
            Self::Exile { .. } => "Operation::ExileSourceAttachment",
            Self::Destroy { .. } => "Operation::DestroySourceAttachment",
            Self::GrantDeclarationRestriction { .. } => {
                "Operation::GrantSourceAttachmentDeclarationRestriction"
            }
        }
    }

    /// Validates both the attached target descriptor and the opcode-specific payload.
    pub(crate) fn validate(&self, lowering_schema_version: u16) -> LoweringResult<()> {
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
            | Self::Exile { .. }
            | Self::Destroy { .. }
            | Self::GrantDeclarationRestriction { .. } => {}
        }
        Ok(())
    }
}

/// Fast predicate for `lowering/instructions.rs` hook routing.
///
/// Returns `true` when `map["card"]` is an object with `kind == "source_attachment"`.
pub(crate) fn is_source_attachment_card(map: &Map<String, Value>) -> bool {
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
pub(crate) fn parse_source_attachment_ref(val: &Value) -> LoweringResult<AttachedEffectTarget> {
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
        "land" => AttachmentRequiredCardType::Land,
        "permanent" => AttachmentRequiredCardType::Permanent,
        "planeswalker" => AttachmentRequiredCardType::Planeswalker,
        other => {
            return Err(err(format!(
                "source_attachment has unsupported `required_card_type` `{other}`"
            )));
        }
    };

    let required_color = if envelope_version == 3 {
        let color_str = exact_str(&map["required_color"], "source_attachment.required_color")?;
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
        granted_abilities: Vec::new(),
        power,
        toughness,
        keywords: Vec::new(),
        remove_keywords: Vec::new(),
        protection: Vec::new(),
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
        return Ok(AttachedOperationSpec::Tap {
            target,
            unattach_equipment: true,
        });
    }
    require_exact_map_keys(map, &["op", "card"], "tap")?;
    Ok(AttachedOperationSpec::Tap {
        target,
        unattach_equipment: false,
    })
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
pub(crate) fn lower_source_attachment_spec(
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
        "exile_permanent" => {
            require_exact_map_keys(map, &["op", "card"], "exile_permanent")?;
            AttachedOperationSpec::Exile { target }
        }
        "destroy" => {
            require_exact_map_keys(map, &["op", "card"], "destroy")?;
            AttachedOperationSpec::Destroy { target }
        }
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

/// Lowers a validated [`AttachedOperationSpec`] into its runtime [`Operation`]
/// for the 7 source-attachment variants present in `artifacts/instruction.rs`
/// (`ModifySourceAttachment`, `UntapSourceAttachment`, `RegenerateSourceAttachment`,
/// `TapSourceAttachment`, `ExileSourceAttachment`, `DestroySourceAttachment`,
/// `GrantSourceAttachmentDeclarationRestriction`).
///
/// Color-qualified counter placement preserves the equipped creature guard.

pub(crate) fn lower_source_attachment_operation(spec: &AttachedOperationSpec) -> Option<Operation> {
    if spec.target().required_color.is_some()
        && !matches!(spec, AttachedOperationSpec::PlaceCounters { target, .. }
            if target.relation == AttachmentRelation::EquippedObject
                && target.required_card_type == AttachmentRequiredCardType::Creature)
    {
        return None;
    }
    match spec {
        AttachedOperationSpec::ModifyStats { target, modifier } => {
            Some(Operation::ModifySourceAttachment {
                relation: target.relation.to_source_attachment_relation(),
                modifier: modifier.clone(),
            })
        }
        AttachedOperationSpec::Untap { target } => Some(Operation::UntapSourceAttachment {
            relation: target.relation.to_source_attachment_relation(),
        }),
        AttachedOperationSpec::Regenerate { target } => {
            Some(Operation::RegenerateSourceAttachment {
                relation: target.relation.to_source_attachment_relation(),
            })
        }
        AttachedOperationSpec::Tap {
            target,
            unattach_equipment,
        } => Some(Operation::TapSourceAttachment {
            relation: target.relation.to_source_attachment_relation(),
            unattach_equipment: *unattach_equipment,
        }),
        AttachedOperationSpec::Exile { target } => Some(Operation::ExileSourceAttachment {
            relation: target.relation.to_source_attachment_relation(),
        }),
        AttachedOperationSpec::Destroy { target } => Some(Operation::DestroySourceAttachment {
            relation: target.relation.to_source_attachment_relation(),
            required_card_type: target.required_card_type.as_card_type(),
        }),
        AttachedOperationSpec::GrantDeclarationRestriction {
            target,
            restriction,
        } => Some(Operation::GrantSourceAttachmentDeclarationRestriction {
            relation: target.relation.to_source_attachment_relation(),
            restriction: restriction.clone(),
        }),
        AttachedOperationSpec::PlaceCounters {
            target,
            counter,
            amount,
        } => {
            if *amount == 0 {
                return None;
            }
            Some(Operation::AddCountersToAttached {
                target: target.relation.to_source_attachment_relation(),
                kind: *counter,
                amount: *amount,
                required_color: target.required_color,
            })
        }
    }
}

/// Lowering hook for `lowering/instructions.rs` (and `w7_inst_control_attach` / `w9_bounce_exile_destroy`).
///
/// Validates the full instruction into [`AttachedOperationSpec`] first, lowers
/// `ModifySourceAttachment`, `UntapSourceAttachment`, `RegenerateSourceAttachment`,
/// `TapSourceAttachment`, `ExileSourceAttachment`, `DestroySourceAttachment`,
/// and `GrantSourceAttachmentDeclarationRestriction` losslessly (validated with
/// `op.validate()`), and fails closed with the exact missing `Operation::*Attached`
/// variant diagnostic for the remaining shapes.
pub(crate) fn lower_source_attachment_card_gap_w8(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let spec = lower_source_attachment_spec(ctx, map, targets)?;
    if let Some(op) = lower_source_attachment_operation(&spec) {
        op.validate().map_err(|e| err(e.to_string()))?;
        return Ok(op);
    }
    let target = spec.target();
    if target.required_color.is_some()
        && matches!(
            spec,
            AttachedOperationSpec::ModifyStats { .. }
                | AttachedOperationSpec::PlaceCounters { .. }
                | AttachedOperationSpec::Untap { .. }
                | AttachedOperationSpec::Regenerate { .. }
                | AttachedOperationSpec::Tap { .. }
                | AttachedOperationSpec::Exile { .. }
                | AttachedOperationSpec::Destroy { .. }
                | AttachedOperationSpec::GrantDeclarationRestriction { .. }
        )
    {
        return Err(err(format!(
            "opcode `{}` with `card.kind = source_attachment` (relation={:?}, required_card_type={:?}, required_color={:?}, sv={}) cannot drop `required_color` on {}",
            spec.opcode(),
            target.relation,
            target.required_card_type,
            target.required_color,
            target.envelope_version,
            spec.missing_operation_variant(),
        )));
    }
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
// Continuous `source_attached_object` recipient condition (44 cards, 32 last)
// ---------------------------------------------------------------------------

const SOURCE_ATTACHED_OBJECT_RELATION: &str = "source_attached_object";
const SOURCE_ATTACHED_OBJECT_KEYS: &[&str] = &["relation", "types_all"];

/// Returns `true` when `condition` is an object with `relation == "source_attached_object"`.
pub(crate) fn is_source_attached_object_condition(condition: &Value) -> bool {
    condition
        .as_object()
        .and_then(|map| map.get("relation"))
        .and_then(Value::as_str)
        == Some(SOURCE_ATTACHED_OBJECT_RELATION)
}

fn parse_attached_permanent_type(raw: &str) -> Option<CardType> {
    match raw {
        "creature" => Some(CardType::Creature),
        "land" => Some(CardType::Land),
        "artifact" => Some(CardType::Artifact),
        "enchantment" => Some(CardType::Enchantment),
        "planeswalker" => Some(CardType::Planeswalker),
        "battle" => Some(CardType::Battle),
        _ => None,
    }
}

/// Strictly parses a continuous `condition: { "relation": "source_attached_object", "types_all": [...] }`
/// object into the existing `RecipientBinding::AttachedObject` runtime representation.
///
/// Covers all real corpus shapes across `continuous-attached-fixed-characteristics-granted-ability-v1`
/// (36 cards, 27 last-blocker), `continuous-attached-fixed-characteristics-v1` (7 cards), and
/// `continuous-attached-vehicle-granted-crew-v1` (1 card):
/// - `types_all: ["land"]` (35x)
/// - `types_all: []` (7x, any attached permanent)
/// - `types_all: ["artifact"]` (2x)
/// - `types_all: ["creature"]` (1x)
///
/// Note: `rules-runtime/src/game/artifacts/continuous.rs` currently restricts non-creature
/// `RecipientBinding::AttachedObject` receivers to form changes; see
/// `engine_requests/w8_source_attachment.md` for the minimal runtime gate relaxation.
pub(crate) fn parse_source_attached_object_condition(
    condition: &Value,
) -> LoweringResult<RecipientBinding> {
    let map = condition
        .as_object()
        .ok_or_else(|| err("source_attached_object `condition` must be an object"))?;
    require_exact_map_keys(map, SOURCE_ATTACHED_OBJECT_KEYS, "source_attached_object")?;
    let relation = exact_str(&map["relation"], "source_attached_object.relation")?;
    if relation != SOURCE_ATTACHED_OBJECT_RELATION {
        return Err(err(format!(
            "unsupported recipient relation `{relation}` (expected `source_attached_object`)"
        )));
    }
    let raw_types = map["types_all"]
        .as_array()
        .ok_or_else(|| err("source_attached_object `types_all` must be an array"))?;
    let mut types_all = Vec::with_capacity(raw_types.len());
    for entry in raw_types {
        let type_name = exact_str(entry, "source_attached_object.types_all[]")?;
        let card_type = parse_attached_permanent_type(type_name).ok_or_else(|| {
            err(format!(
                "source_attached_object has unsupported permanent type `{type_name}`"
            ))
        })?;
        if types_all.contains(&card_type) {
            return Err(err(format!(
                "source_attached_object `types_all` contains duplicate type `{type_name}`"
            )));
        }
        types_all.push(card_type);
    }
    Ok(RecipientBinding::AttachedObject {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all,
            ..ObjectPredicate::default()
        },
    })
}

// ---------------------------------------------------------------------------
// Entry attachment (`entry_attachment_version` 1..=3, 16 cards, 15 last)
// ---------------------------------------------------------------------------

const ENTRY_ATTACHMENT_KEYS: &[&str] = &[
    "op",
    "attachment_kind",
    "entry_attachment_version",
    "source",
    "target",
];

/// Attachment card kind carried on `entry_attachment_version` `attach` instructions.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum EntryAttachmentKind {
    Equipment,
    Aura,
}

/// Validated `op: "attach"` instruction carrying `entry_attachment_version` 1, 2, or 3.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub(crate) enum EntryAttachmentSpec {
    /// v1 (13 cards, incl. *Thornbite Staff* & *Ronin Warclub*): attach source Equipment to entering object.
    SourceEquipmentToEntry,
    /// v2 (2 cards, incl. *Sigarda's Aid*): attach entering Equipment to announced `$target.0`.
    EntryEquipmentToTarget { target: u8 },
    /// v3 (1 card, *Shielded by Faith*): attach source Aura to entering object.
    SourceAuraToEntry,
}

impl EntryAttachmentSpec {
    /// Returns the envelope `entry_attachment_version` corresponding to this shape.
    pub(crate) const fn version(self) -> u16 {
        match self {
            Self::SourceEquipmentToEntry => 1,
            Self::EntryEquipmentToTarget { .. } => 2,
            Self::SourceAuraToEntry => 3,
        }
    }

    /// Returns the attachment kind (`equipment` or `aura`).
    pub(crate) const fn attachment_kind(self) -> EntryAttachmentKind {
        match self {
            Self::SourceEquipmentToEntry | Self::EntryEquipmentToTarget { .. } => {
                EntryAttachmentKind::Equipment
            }
            Self::SourceAuraToEntry => EntryAttachmentKind::Aura,
        }
    }

    /// Returns the required missing `Operation` variant name in `artifacts/instruction.rs`.
    pub(crate) const fn missing_operation_variant(self) -> &'static str {
        match self {
            Self::SourceEquipmentToEntry | Self::SourceAuraToEntry => {
                "Operation::AttachSourceToEntry"
            }
            Self::EntryEquipmentToTarget { .. } => "Operation::AttachEntryToTarget",
        }
    }
}

/// Fast predicate for `attach` instructions carrying `entry_attachment_version`.
pub(crate) fn is_entry_attachment_instruction(map: &Map<String, Value>) -> bool {
    map.get("op").and_then(Value::as_str) == Some("attach")
        && map.contains_key("entry_attachment_version")
}

/// Strictly parses and validates an `entry_attachment_version` `attach` instruction
/// (v1: *Thornbite Staff*/*Ronin Warclub*, v2: *Sigarda's Aid*, v3: *Shielded by Faith*).
///
/// Fails closed with the exact missing variant diagnostic on `targeted_equipment_version`
/// (*Kemba, Kha Enduring* → `Operation::AttachTargetToEntry`).
pub(crate) fn parse_entry_attachment_instruction(
    map: &Map<String, Value>,
) -> LoweringResult<EntryAttachmentSpec> {
    let op = exact_str(
        map.get("op").unwrap_or(&Value::Null),
        "entry_attachment.op",
    )?;
    if op != "attach" {
        return Err(err(format!(
            "entry attachment requires `op: \"attach\"`, got `{op}`"
        )));
    }
    if map.contains_key("targeted_equipment_version") {
        return Err(err(
            "targeted entry attachment requires Operation::AttachTargetToEntry",
        ));
    }
    require_exact_map_keys(map, ENTRY_ATTACHMENT_KEYS, "entry_attachment")?;
    let version = exact_u16(
        &map["entry_attachment_version"],
        "entry_attachment.entry_attachment_version",
    )?;
    let kind = exact_str(&map["attachment_kind"], "entry_attachment.attachment_kind")?;
    let source = exact_str(&map["source"], "entry_attachment.source")?;
    let target = exact_str(&map["target"], "entry_attachment.target")?;

    match (version, kind, source, target) {
        (1, "equipment", "$source.zone_object", "$event.entry_object") => {
            Ok(EntryAttachmentSpec::SourceEquipmentToEntry)
        }
        (2, "equipment", "$event.entry_object", "$target.0") => {
            Ok(EntryAttachmentSpec::EntryEquipmentToTarget { target: 0 })
        }
        (3, "aura", "$source.zone_object", "$event.entry_object") => {
            Ok(EntryAttachmentSpec::SourceAuraToEntry)
        }
        _ => Err(err(format!(
            "unsupported entry_attachment tuple (version={version}, kind={kind:?}, source={source:?}, target={target:?})"
        ))),
    }
}

// ---------------------------------------------------------------------------
// Focused unit tests (positive + adjacent reject + pre-v6 gate)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};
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
                    granted_abilities: Vec::new(),
                    power: 2,
                    toughness: 2,
                    keywords: Vec::new(),
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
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
            "Operation::ModifySourceAttachment"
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
            "Operation::RegenerateSourceAttachment"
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
                unattach_equipment: false,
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
            "Operation::UntapSourceAttachment"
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
    fn gap_hook_lowers_implemented_variants_and_reports_remaining_gaps() {
        let (record, program) = make_record_and_program();
        let ab = make_ability("activate", "battlefield");
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ab);
        let mut derivs = Vec::new();

        // Remaining unimplemented variants stay fail-closed with exact diagnostics.
        let gap_cases: &[(Value, &str)] = &[(
            json!({
                "op": "place_counters",
                "amount": 1,
                "counter": "+1/+1",
                "source": "$source",
                "card": { "kind": "source_attachment", "relation": "enchanted_object", "required_card_type": "creature", "required_color": "B", "schema_version": 3 }
            }),
            "Operation::AddCountersToAttached",
        )];

        for (raw, expected_variant) in gap_cases {
            let map = parse_obj(raw.clone());
            let msg = lower_source_attachment_card_gap_w8(&ctx, &map, &[], &mut derivs)
                .unwrap_err()
                .message;
            assert!(
                msg.contains(expected_variant),
                "expected `{expected_variant}` in error `{msg}`"
            );
        }

        // Implemented variants lower losslessly into `Operation::*SourceAttachment*` / `AddCountersToAttached`.
        let colored = parse_obj(json!({
            "op":"place_counters","source":"$source","amount":1,"counter":"+1/+1",
            "card":{"kind":"source_attachment","relation":"equipped_object",
                "required_card_type":"creature","required_color":"W","schema_version":3}
        }));
        assert!(matches!(
            lower_source_attachment_card_gap_w8(&ctx, &colored, &[], &mut derivs).unwrap(),
            Operation::AddCountersToAttached { required_color: Some(ManaColor::White), .. }
        ));
        let place_counters_map = parse_obj(json!({
            "op": "place_counters",
            "amount": 1,
            "counter": "+1/+1",
            "source": "$source",
            "card": { "kind": "source_attachment", "relation": "equipped_object", "required_card_type": "creature", "schema_version": 2 }
        }));
        assert_eq!(
            lower_source_attachment_card_gap_w8(&ctx, &place_counters_map, &[], &mut derivs)
                .unwrap(),
            Operation::AddCountersToAttached {
                target: SourceAttachmentRelation::EquippedObject,
                kind: lower_counter_kind("+1/+1", 6).unwrap(),
                amount: 1,
                required_color: None,
            }
        );

        let modify_map = parse_obj(json!({
            "op": "modify_stats_until_end_of_turn",
            "power": 2,
            "toughness": 2,
            "card": { "kind": "source_attachment", "relation": "equipped_object", "required_card_type": "permanent", "schema_version": 2 }
        }));
        assert_eq!(
            lower_source_attachment_card_gap_w8(&ctx, &modify_map, &[], &mut derivs).unwrap(),
            Operation::ModifySourceAttachment {
                relation: SourceAttachmentRelation::EquippedObject,
                modifier: Modifier {
                    granted_abilities: Vec::new(),
                    power: 2,
                    toughness: 2,
                    keywords: Vec::new(),
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
            }
        );

        let regen_map = parse_obj(json!({
            "op": "regenerate",
            "card": { "kind": "source_attachment", "relation": "enchanted_object", "required_card_type": "creature", "schema_version": 1 }
        }));
        assert_eq!(
            lower_source_attachment_card_gap_w8(&ctx, &regen_map, &[], &mut derivs).unwrap(),
            Operation::RegenerateSourceAttachment {
                relation: SourceAttachmentRelation::EnchantedObject,
            }
        );

        let untap_map = parse_obj(json!({
            "op": "untap",
            "card": { "kind": "source_attachment", "relation": "equipped_object", "required_card_type": "creature", "schema_version": 2 }
        }));
        assert_eq!(
            lower_source_attachment_card_gap_w8(&ctx, &untap_map, &[], &mut derivs).unwrap(),
            Operation::UntapSourceAttachment {
                relation: SourceAttachmentRelation::EquippedObject,
            }
        );

        let restrict_map = parse_obj(json!({
            "op": "grant_declaration_restriction_until_end_of_turn",
            "restriction": { "kind": "attack_each_combat_this_turn", "schema_version": 3 },
            "card": { "kind": "source_attachment", "relation": "enchanted_object", "required_card_type": "creature", "schema_version": 2 }
        }));
        assert_eq!(
            lower_source_attachment_card_gap_w8(&ctx, &restrict_map, &[], &mut derivs).unwrap(),
            Operation::GrantSourceAttachmentDeclarationRestriction {
                relation: SourceAttachmentRelation::EnchantedObject,
                restriction: DeclarationRestriction::AttackEachCombatIfAble,
            }
        );

        let tap_map = parse_obj(json!({
            "op": "tap",
            "card": { "kind": "source_attachment", "relation": "enchanted_object", "required_card_type": "creature", "schema_version": 1 }
        }));
        assert_eq!(
            lower_source_attachment_card_gap_w8(&ctx, &tap_map, &[], &mut derivs).unwrap(),
            Operation::TapSourceAttachment {
                relation: SourceAttachmentRelation::EnchantedObject,
                unattach_equipment: false,
            }
        );

        let tamiyo_map = parse_obj(json!({
            "op": "tap",
            "tap_enchanted_unattach_equipment": 1,
            "card": { "kind": "source_attachment", "relation": "enchanted_object", "required_card_type": "permanent", "schema_version": 1 }
        }));
        assert_eq!(
            lower_source_attachment_card_gap_w8(&ctx, &tamiyo_map, &[], &mut derivs).unwrap(),
            Operation::TapSourceAttachment {
                relation: SourceAttachmentRelation::EnchantedObject,
                unattach_equipment: true,
            }
        );

        let exile_map = parse_obj(json!({
            "op": "exile_permanent",
            "card": { "kind": "source_attachment", "relation": "enchanted_object", "required_card_type": "permanent", "schema_version": 2 }
        }));
        assert_eq!(
            lower_source_attachment_card_gap_w8(&ctx, &exile_map, &[], &mut derivs).unwrap(),
            Operation::ExileSourceAttachment {
                relation: SourceAttachmentRelation::EnchantedObject,
            }
        );

        let destroy_perm = parse_obj(json!({
            "op": "destroy",
            "card": { "kind": "source_attachment", "relation": "enchanted_object", "required_card_type": "permanent", "schema_version": 1 }
        }));
        assert_eq!(
            lower_source_attachment_card_gap_w8(&ctx, &destroy_perm, &[], &mut derivs).unwrap(),
            Operation::DestroySourceAttachment {
                relation: SourceAttachmentRelation::EnchantedObject,
                required_card_type: None,
            }
        );

        let destroy_creature = parse_obj(json!({
            "op": "destroy",
            "card": { "kind": "source_attachment", "relation": "enchanted_object", "required_card_type": "creature", "schema_version": 1 }
        }));
        assert_eq!(
            lower_source_attachment_card_gap_w8(&ctx, &destroy_creature, &[], &mut derivs).unwrap(),
            Operation::DestroySourceAttachment {
                relation: SourceAttachmentRelation::EnchantedObject,
                required_card_type: Some(CardType::Creature),
            }
        );

        let destroy_land = parse_obj(json!({
            "op": "destroy",
            "card": { "kind": "source_attachment", "relation": "enchanted_object", "required_card_type": "land", "schema_version": 1 }
        }));
        assert_eq!(
            lower_source_attachment_card_gap_w8(&ctx, &destroy_land, &[], &mut derivs).unwrap(),
            Operation::DestroySourceAttachment {
                relation: SourceAttachmentRelation::EnchantedObject,
                required_card_type: Some(CardType::Land),
            }
        );

        // v3 `required_color` on the 4 implemented variants fails closed instead of dropping color guard.
        let colored_modify = parse_obj(json!({
            "op": "modify_stats_until_end_of_turn",
            "power": 1,
            "toughness": 1,
            "card": { "kind": "source_attachment", "relation": "equipped_object", "required_card_type": "creature", "required_color": "R", "schema_version": 3 }
        }));
        assert!(
            lower_source_attachment_card_gap_w8(&ctx, &colored_modify, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("cannot drop `required_color`")
        );

        let colored_untap = parse_obj(json!({
            "op": "untap",
            "card": { "kind": "source_attachment", "relation": "equipped_object", "required_card_type": "creature", "required_color": "R", "schema_version": 3 }
        }));
        assert!(
            lower_source_attachment_card_gap_w8(&ctx, &colored_untap, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("cannot drop `required_color`")
        );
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
        // extra key, bad relation, unsupported card type `instant`
        for bad_card in [
            json!({ "kind": "source_attachment", "relation": "equipped_object", "required_card_type": "creature", "schema_version": 3 }),
            json!({ "kind": "source_attachment", "relation": "equipped_object", "required_card_type": "creature", "required_color": "C", "schema_version": 3 }),
            json!({ "kind": "source_attachment", "relation": "equipped_object", "required_card_type": "creature", "required_color": "R", "schema_version": 1 }),
            json!({ "kind": "source_attachment", "relation": "equipped_object", "required_card_type": "creature", "schema_version": 4 }),
            json!({ "kind": "source_attachment", "relation": "enchanted_object", "required_card_type": "creature", "schema_version": 1, "extra": true }),
            json!({ "kind": "source_attachment", "relation": "fortified_object", "required_card_type": "land", "schema_version": 1 }),
            json!({ "kind": "source_attachment", "relation": "enchanted_object", "required_card_type": "instant", "schema_version": 1 }),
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
                    "tap_enchanted_unattach_equipment": 2,
                    "card": { "kind": "source_attachment", "relation": "enchanted_object", "required_card_type": "permanent", "schema_version": 1 }
                }),
                "must be integer 1",
            ),
            (
                json!({
                    "op": "exile_all",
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

        // Unrepresented counter kind fails closed via lower_counter_kind
        let unknown_counter = parse_obj(json!({
            "op": "place_counters",
            "amount": 1,
            "counter": "nonexistent_counter",
            "source": "$source",
            "card": { "kind": "source_attachment", "relation": "enchanted_object", "required_card_type": "creature", "schema_version": 1 }
        }));
        assert!(lower_source_attachment_spec(&ctx_v6, &unknown_counter, &[]).is_err());

        // Bad restriction schema_version on Nettling Curse dict shape
        let bad_nettling = parse_obj(json!({
            "op": "grant_declaration_restriction_until_end_of_turn",
            "restriction": { "kind": "attack_each_combat_this_turn", "schema_version": 2 },
            "card": { "kind": "source_attachment", "relation": "enchanted_object", "required_card_type": "creature", "schema_version": 2 }
        }));
        assert!(lower_source_attachment_spec(&ctx_v6, &bad_nettling, &[]).is_err());
    }

    #[test]
    fn parses_source_attached_object_conditions_and_rejects_malformed() {
        let cases: &[(Value, Vec<CardType>)] = &[
            (
                json!({ "relation": "source_attached_object", "types_all": ["land"] }),
                vec![CardType::Land],
            ),
            (
                json!({ "relation": "source_attached_object", "types_all": [] }),
                vec![],
            ),
            (
                json!({ "relation": "source_attached_object", "types_all": ["artifact"] }),
                vec![CardType::Artifact],
            ),
            (
                json!({ "relation": "source_attached_object", "types_all": ["creature"] }),
                vec![CardType::Creature],
            ),
            (
                json!({ "relation": "source_attached_object", "types_all": ["artifact", "creature"] }),
                vec![CardType::Artifact, CardType::Creature],
            ),
        ];

        for (raw, expected_types) in cases {
            assert!(is_source_attached_object_condition(raw));
            let binding = parse_source_attached_object_condition(raw).unwrap();
            assert_eq!(
                binding,
                RecipientBinding::AttachedObject {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: expected_types.clone(),
                        ..ObjectPredicate::default()
                    },
                }
            );
        }

        assert!(!is_source_attached_object_condition(&json!({
            "relation": "soulbond_partner",
            "types_all": ["creature"]
        })));

        for bad in [
            json!("source_attached_object"),
            json!({ "relation": "source_attached_object" }),
            json!({ "relation": "source_attached_object", "types_all": ["land"], "extra": true }),
            json!({ "relation": "source_attached_object", "types_all": ["instant"] }),
            json!({ "relation": "source_attached_object", "types_all": ["land", "land"] }),
            json!({ "relation": "soulbond_partner", "types_all": ["creature"] }),
        ] {
            assert!(
                parse_source_attached_object_condition(&bad).is_err(),
                "expected rejection for {bad}"
            );
        }
    }

    #[test]
    fn parses_entry_attachment_versions_and_rejects_kemba_and_malformed() {
        // v1: Thornbite Staff / Ronin Warclub
        let thornbite = parse_obj(json!({
            "attachment_kind": "equipment",
            "entry_attachment_version": 1,
            "op": "attach",
            "source": "$source.zone_object",
            "target": "$event.entry_object"
        }));
        assert!(is_entry_attachment_instruction(&thornbite));
        let spec_v1 = parse_entry_attachment_instruction(&thornbite).unwrap();
        assert_eq!(spec_v1, EntryAttachmentSpec::SourceEquipmentToEntry);
        assert_eq!(spec_v1.version(), 1);
        assert_eq!(spec_v1.attachment_kind(), EntryAttachmentKind::Equipment);
        assert_eq!(
            spec_v1.missing_operation_variant(),
            "Operation::AttachSourceToEntry"
        );

        // v2: Sigarda's Aid
        let sigarda = parse_obj(json!({
            "attachment_kind": "equipment",
            "entry_attachment_version": 2,
            "op": "attach",
            "source": "$event.entry_object",
            "target": "$target.0"
        }));
        let spec_v2 = parse_entry_attachment_instruction(&sigarda).unwrap();
        assert_eq!(
            spec_v2,
            EntryAttachmentSpec::EntryEquipmentToTarget { target: 0 }
        );
        assert_eq!(spec_v2.version(), 2);
        assert_eq!(
            spec_v2.missing_operation_variant(),
            "Operation::AttachEntryToTarget"
        );

        // v3: Shielded by Faith
        let shielded = parse_obj(json!({
            "attachment_kind": "aura",
            "entry_attachment_version": 3,
            "op": "attach",
            "source": "$source.zone_object",
            "target": "$event.entry_object"
        }));
        let spec_v3 = parse_entry_attachment_instruction(&shielded).unwrap();
        assert_eq!(spec_v3, EntryAttachmentSpec::SourceAuraToEntry);
        assert_eq!(spec_v3.version(), 3);
        assert_eq!(spec_v3.attachment_kind(), EntryAttachmentKind::Aura);

        // Kemba, Kha Enduring (targeted_equipment_version) fails closed
        let kemba = parse_obj(json!({
            "attachment_kind": "equipment",
            "op": "attach",
            "source": "$target_group.target_0",
            "target": "$event.entry_object",
            "targeted_equipment_version": 1
        }));
        assert!(!is_entry_attachment_instruction(&kemba));
        assert!(
            parse_entry_attachment_instruction(&kemba)
                .unwrap_err()
                .message
                .contains("Operation::AttachTargetToEntry")
        );

        // Malformed / mismatched version tuples reject
        for bad in [
            json!({ "op": "attach", "attachment_kind": "aura", "entry_attachment_version": 1, "source": "$source.zone_object", "target": "$event.entry_object" }),
            json!({ "op": "attach", "attachment_kind": "equipment", "entry_attachment_version": 4, "source": "$source.zone_object", "target": "$event.entry_object" }),
            json!({ "op": "attach", "attachment_kind": "equipment", "entry_attachment_version": 1, "source": "$source.zone_object", "target": "$event.entry_object", "extra": 1 }),
            json!({ "op": "tap", "entry_attachment_version": 1 }),
        ] {
            let map = parse_obj(bad.clone());
            assert!(
                parse_entry_attachment_instruction(&map).is_err(),
                "expected rejection for {bad}"
            );
        }
    }
}
