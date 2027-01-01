//! Targeted and mass destruction (`destroy` / `destroy_all`) lowering specs and admission boundary (split from `w8_inst_destroy_regen.rs`).

#![allow(dead_code)]

use crate::lowering::context::LoweringContext;
use _np_rules_native::game::artifacts::TargetRequirement;
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::instruction::{EventObjectRef, Operation};
use _np_rules_native::game::artifacts::recipient::{
    DestructionBatch, RecipientRef, RegenerationPolicy,
};

use crate::lowering::context::{
    LoweringError, LoweringResult, exact_bool, exact_i32, exact_str, exact_u16, exact_u32,
};

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

pub(crate) const MIN_DESTROY_REGEN_SCHEMA_VERSION: u16 = 6;

pub(crate) const DESTROY_OP: &str = "destroy";
pub(crate) const DESTROY_ALL_OP: &str = "destroy_all";

const SOURCE_ATTACHMENT_KEYS: &[&str] =
    &["kind", "relation", "required_card_type", "schema_version"];
const DESTROY_ALL_FOLLOWUP_KEYS: &[&str] = &["effect", "schema_version", "scope"];

const LIFE_EFFECT_KEYS: &[&str] = &["delta", "op", "player"];
const DRAW_EFFECT_KEYS: &[&str] = &["count", "op", "player", "private"];
const PLACE_COUNTERS_EFFECT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const KIND_EFFECT_KEYS: &[&str] = &["kind"];

// ---------------------------------------------------------------------------
// Strict local validators (zero external panics, zero unknown keys)
// ---------------------------------------------------------------------------

pub(crate) fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_DESTROY_REGEN_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_DESTROY_REGEN_SCHEMA_VERSION}"
        )));
    }
    Ok(())
}

pub(crate) fn check_exact_keys<'a>(
    map: &'a Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<&'a Map<String, Value>> {
    for key in expected {
        if !map.contains_key(*key) {
            return Err(LoweringError::native(format!(
                "{label} is missing required key `{key}`"
            )));
        }
    }
    for key in map.keys() {
        if !expected.contains(&key.as_str()) {
            return Err(LoweringError::native(format!(
                "{label} contains unexpected key `{key}`"
            )));
        }
    }
    Ok(map)
}

fn check_allowed_keys<'a>(
    map: &'a Map<String, Value>,
    required: &[&str],
    optional: &[&str],
    label: &str,
) -> LoweringResult<&'a Map<String, Value>> {
    for key in required {
        if !map.contains_key(*key) {
            return Err(LoweringError::native(format!(
                "{label} is missing required key `{key}`"
            )));
        }
    }
    for key in map.keys() {
        if !required.contains(&key.as_str()) && !optional.contains(&key.as_str()) {
            return Err(LoweringError::native(format!(
                "{label} contains unexpected key `{key}`"
            )));
        }
    }
    Ok(map)
}

fn parse_regeneration_policy(
    map: &Map<String, Value>,
    label: &str,
) -> LoweringResult<RegenerationPolicy> {
    match map.get("regeneration_prohibited") {
        None => Ok(RegenerationPolicy::Allowed),
        Some(value) => {
            if exact_bool(value, &format!("{label}.regeneration_prohibited"))? {
                Ok(RegenerationPolicy::Prohibited)
            } else {
                Err(LoweringError::native(format!(
                    "{label}.regeneration_prohibited must be true when present"
                )))
            }
        }
    }
}

// ---------------------------------------------------------------------------
// 2. Targeted destruction typed specs & validator
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum DestroyRecipientKind {
    AnnouncedTarget {
        slot: u8,
    },
    TargetGroupClause {
        group_id: String,
        slot: u8,
    },
    EventDamagedPermanent,
    EventPermanentObject,
    EventBlockCounterpart,
    EventDamageDealerPermanent,
    EventEntryObject,
    SourceZoneObject,
    SourceAttachment {
        relation: String,
        required_card_type: String,
    },
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum DestroyFollowupKind {
    DestroySubtypeExile { subtype: String },
    DestroyOtherDiedDraw,
    DestroyNonbasicLandDamage { amount: u32 },
    TargetControllerSharedTypeLibrary,
    DestroyedCreatureToughnessLife,
    DestroySubtypeToughnessLife { subtype: String },
    NonbasicLandSourceUntap,
    DestroyedCreatureHalfCopies,
    CreateToken { token: Value },
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct DestroySpec {
    pub(crate) recipient: DestroyRecipientKind,
    pub(crate) regeneration: RegenerationPolicy,
    pub(crate) followup: Option<DestroyFollowupKind>,
    pub(crate) revolt_mana_value_destruction_version: Option<u16>,
    pub(crate) conditional_destroy_target_state: Option<u16>,
    pub(crate) target_condition: Option<Value>,
}

fn parse_target_group_ref(raw: &str) -> LoweringResult<DestroyRecipientKind> {
    let rest = raw
        .strip_prefix("$target_group.")
        .ok_or_else(|| LoweringError::native("invalid target_group reference"))?;
    let (group_id, slot_str) = rest
        .rsplit_once('.')
        .ok_or_else(|| LoweringError::native("target_group reference missing slot"))?;
    if group_id.is_empty() {
        return Err(LoweringError::native("target_group id must be non-empty"));
    }
    let slot = slot_str
        .parse::<u8>()
        .map_err(|_| LoweringError::native("target_group slot must be a valid u8"))?;
    Ok(DestroyRecipientKind::TargetGroupClause {
        group_id: group_id.to_string(),
        slot,
    })
}

fn parse_source_attachment(value: &Value) -> LoweringResult<DestroyRecipientKind> {
    let map = value.as_object().ok_or_else(|| {
        LoweringError::native("destroy.card object must be a source_attachment spec")
    })?;
    check_exact_keys(
        map,
        SOURCE_ATTACHMENT_KEYS,
        "destroy.card.source_attachment",
    )?;
    if exact_str(&map["kind"], "destroy.card.kind")? != "source_attachment" {
        return Err(LoweringError::native(
            "destroy.card.kind must be `source_attachment`",
        ));
    }
    if exact_u16(&map["schema_version"], "destroy.card.schema_version")? != 1 {
        return Err(LoweringError::native(
            "destroy.card.schema_version must be 1",
        ));
    }
    let relation = exact_str(&map["relation"], "destroy.card.relation")?;
    if relation != "enchanted_object" {
        return Err(LoweringError::native(
            "unsupported source_attachment relation",
        ));
    }
    let required_card_type = exact_str(
        &map["required_card_type"],
        "destroy.card.required_card_type",
    )?;
    if required_card_type.is_empty() {
        return Err(LoweringError::native(
            "source_attachment required_card_type must be non-empty",
        ));
    }
    Ok(DestroyRecipientKind::SourceAttachment {
        relation: relation.to_string(),
        required_card_type: required_card_type.to_string(),
    })
}

fn parse_destroy_followup(value: &Value) -> LoweringResult<DestroyFollowupKind> {
    let map = value
        .as_object()
        .ok_or_else(|| LoweringError::native("destroy.followup must be an object"))?;
    if !map.contains_key("schema_version") {
        return Err(LoweringError::native(
            "destroy.followup missing `schema_version`",
        ));
    }
    if exact_u16(&map["schema_version"], "destroy.followup.schema_version")? != 1 {
        return Err(LoweringError::native(
            "destroy.followup.schema_version must be 1",
        ));
    }
    if map.contains_key("token") {
        check_exact_keys(map, &["schema_version", "token"], "destroy.followup.token")?;
        if !map["token"].is_object() {
            return Err(LoweringError::native(
                "destroy.followup.token must be an object",
            ));
        }
        return Ok(DestroyFollowupKind::CreateToken {
            token: map["token"].clone(),
        });
    }
    let kind = exact_str(
        map.get("kind")
            .ok_or_else(|| LoweringError::native("destroy.followup missing `kind`"))?,
        "destroy.followup.kind",
    )?;
    match kind {
        "destroy_subtype_exile" => {
            check_exact_keys(
                map,
                &["kind", "schema_version", "subtype"],
                "destroy.followup",
            )?;
            let subtype = exact_str(&map["subtype"], "destroy.followup.subtype")?;
            if subtype.is_empty() {
                return Err(LoweringError::native(
                    "destroy.followup.subtype must be non-empty",
                ));
            }
            Ok(DestroyFollowupKind::DestroySubtypeExile {
                subtype: subtype.to_string(),
            })
        }
        "destroy_subtype_toughness_life" => {
            check_exact_keys(
                map,
                &["kind", "schema_version", "subtype"],
                "destroy.followup",
            )?;
            let subtype = exact_str(&map["subtype"], "destroy.followup.subtype")?;
            if subtype.is_empty() {
                return Err(LoweringError::native(
                    "destroy.followup.subtype must be non-empty",
                ));
            }
            Ok(DestroyFollowupKind::DestroySubtypeToughnessLife {
                subtype: subtype.to_string(),
            })
        }
        "destroy_nonbasic_land_damage" => {
            check_exact_keys(
                map,
                &["amount", "kind", "schema_version"],
                "destroy.followup",
            )?;
            let amount = exact_u32(&map["amount"], "destroy.followup.amount")?;
            Ok(DestroyFollowupKind::DestroyNonbasicLandDamage { amount })
        }
        "destroy_other_died_draw" => {
            check_exact_keys(map, &["kind", "schema_version"], "destroy.followup")?;
            Ok(DestroyFollowupKind::DestroyOtherDiedDraw)
        }
        "target_controller_shared_type_library" => {
            check_exact_keys(map, &["kind", "schema_version"], "destroy.followup")?;
            Ok(DestroyFollowupKind::TargetControllerSharedTypeLibrary)
        }
        "destroyed_creature_toughness_life" => {
            check_exact_keys(map, &["kind", "schema_version"], "destroy.followup")?;
            Ok(DestroyFollowupKind::DestroyedCreatureToughnessLife)
        }
        "nonbasic_land_source_untap" => {
            check_exact_keys(map, &["kind", "schema_version"], "destroy.followup")?;
            Ok(DestroyFollowupKind::NonbasicLandSourceUntap)
        }
        "destroyed_creature_half_copies" => {
            check_exact_keys(map, &["kind", "schema_version"], "destroy.followup")?;
            Ok(DestroyFollowupKind::DestroyedCreatureHalfCopies)
        }
        other => Err(LoweringError::native(format!(
            "unsupported destroy.followup.kind `{other}`"
        ))),
    }
}

pub(crate) fn parse_destroy_spec(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<DestroySpec> {
    require_schema_v6(schema_version, DESTROY_OP)?;
    check_allowed_keys(
        map,
        &["op", "card"],
        &[
            "regeneration_prohibited",
            "followup",
            "revolt_mana_value_destruction_version",
            "conditional_destroy_target_state",
            "target_condition",
        ],
        DESTROY_OP,
    )?;
    if exact_str(&map["op"], "destroy.op")? != DESTROY_OP {
        return Err(LoweringError::native("destroy.op must be `destroy`"));
    }

    let recipient = match &map["card"] {
        Value::String(s) => match s.as_str() {
            "$target.0" => DestroyRecipientKind::AnnouncedTarget { slot: 0 },
            "$event.damaged_permanent" => DestroyRecipientKind::EventDamagedPermanent,
            "$event.permanent_object" => DestroyRecipientKind::EventPermanentObject,
            "$event.block_counterpart" => DestroyRecipientKind::EventBlockCounterpart,
            "$event.damage_dealer_permanent" => DestroyRecipientKind::EventDamageDealerPermanent,
            "$event.entry_object" => DestroyRecipientKind::EventEntryObject,
            "$source.zone_object" => DestroyRecipientKind::SourceZoneObject,
            raw if raw.starts_with("$target_group.") => parse_target_group_ref(raw)?,
            _ => {
                return Err(LoweringError::native(
                    "destroy.card does not match an admitted recipient binding",
                ));
            }
        },
        other @ Value::Object(_) => parse_source_attachment(other)?,
        _ => {
            return Err(LoweringError::native(
                "destroy.card must be a string reference or source_attachment object",
            ));
        }
    };

    let regeneration = parse_regeneration_policy(map, DESTROY_OP)?;
    let followup = match map.get("followup") {
        None => None,
        Some(v) => Some(parse_destroy_followup(v)?),
    };
    let revolt_mana_value_destruction_version =
        match map.get("revolt_mana_value_destruction_version") {
            None => None,
            Some(v) => {
                let ver = exact_u16(v, "destroy.revolt_mana_value_destruction_version")?;
                if ver != 1 {
                    return Err(LoweringError::native(
                        "destroy.revolt_mana_value_destruction_version must be 1",
                    ));
                }
                Some(ver)
            }
        };
    let conditional_destroy_target_state = match map.get("conditional_destroy_target_state") {
        None => None,
        Some(v) => {
            let ver = exact_u16(v, "destroy.conditional_destroy_target_state")?;
            if ver != 1 {
                return Err(LoweringError::native(
                    "destroy.conditional_destroy_target_state must be 1",
                ));
            }
            Some(ver)
        }
    };
    let target_condition = match (
        conditional_destroy_target_state,
        map.get("target_condition"),
    ) {
        (Some(_), Some(cond)) if cond.is_object() => Some(cond.clone()),
        (Some(_), _) => {
            return Err(LoweringError::native(
                "conditional_destroy_target_state requires an object `target_condition`",
            ));
        }
        (None, Some(_)) => {
            return Err(LoweringError::native(
                "destroy.target_condition requires `conditional_destroy_target_state`",
            ));
        }
        (None, None) => None,
    };

    Ok(DestroySpec {
        recipient,
        regeneration,
        followup,
        revolt_mana_value_destruction_version,
        conditional_destroy_target_state,
        target_condition,
    })
}

/// Lower a validated [`DestroySpec`] to its admitted runtime `Operation`:
/// - `AnnouncedTarget` without modifiers -> `Operation::DestructionBatch`
/// - Event-bound recipients without modifiers -> `Operation::DestroyEventObject`
/// Fails closed (zero silent drops) for non-admitted recipients (`target_group`,
/// `$source.zone_object`, `source_attachment`) and all unsupported modifiers
/// (`followup`, `revolt_mana_value_destruction_version`,
/// `conditional_destroy_target_state`, `target_condition`).
pub(crate) fn lower_admitted_destroy(spec: &DestroySpec) -> LoweringResult<Operation> {
    let mut gaps: Vec<String> = Vec::new();
    let mut is_event_bound = false;
    let slot = match &spec.recipient {
        DestroyRecipientKind::AnnouncedTarget { slot } => Some(*slot),
        DestroyRecipientKind::TargetGroupClause { group_id, slot } => {
            gaps.push(format!(
                "target-group binding `$target_group.{group_id}.{slot}` has no RecipientRef variant admitted by DestructionBatch"
            ));
            None
        }
        DestroyRecipientKind::EventDamagedPermanent
        | DestroyRecipientKind::EventPermanentObject
        | DestroyRecipientKind::EventBlockCounterpart
        | DestroyRecipientKind::EventDamageDealerPermanent
        | DestroyRecipientKind::EventEntryObject => {
            is_event_bound = true;
            None
        }
        DestroyRecipientKind::SourceZoneObject => {
            gaps.push(
                "source self-destruction `$source.zone_object` has no RecipientRef variant admitted by DestructionBatch"
                    .to_string(),
            );
            None
        }
        DestroyRecipientKind::SourceAttachment {
            relation,
            required_card_type,
        } => {
            gaps.push(format!(
                "source_attachment recipient (`{relation}`, `{required_card_type}`) has no RecipientRef variant admitted by DestructionBatch"
            ));
            None
        }
    };
    if let Some(followup) = &spec.followup {
        gaps.push(format!(
            "destroy followup `{:?}` has no Operation::DestructionBatch followup field",
            followup
        ));
    }
    if spec.revolt_mana_value_destruction_version.is_some() {
        gaps.push(
            "`revolt_mana_value_destruction_version` has no Operation::DestructionBatch contract"
                .to_string(),
        );
    }
    if spec.conditional_destroy_target_state.is_some() {
        gaps.push(
            "`conditional_destroy_target_state` has no Operation::DestructionBatch contract"
                .to_string(),
        );
    }
    if spec.target_condition.is_some() {
        gaps.push(
            "`target_condition` has no Operation::DestructionBatch contract".to_string(),
        );
    }
    if !gaps.is_empty() {
        return Err(LoweringError::native(format!(
            "destroy spec cannot lower to Operation::DestructionBatch: {}",
            gaps.join("; ")
        )));
    }
    if is_event_bound {
        return lower_destroy_event_object(spec);
    }
    let Some(slot) = slot else {
        return Err(LoweringError::native(
            "destroy spec lacks an admitted AnnouncedTarget slot",
        ));
    };
    Ok(Operation::DestructionBatch {
        batch: DestructionBatch {
            recipients: RecipientRef::AnnouncedTarget { slot },
            regeneration: spec.regeneration,
        },
    })
}

/// Lower an event-bound [`DestroySpec`] to `Operation::DestroyEventObject`.
pub(crate) fn lower_destroy_event_object(spec: &DestroySpec) -> LoweringResult<Operation> {
    let ref_kind = match spec.recipient {
        DestroyRecipientKind::EventDamagedPermanent => EventObjectRef::DamagedPermanent,
        DestroyRecipientKind::EventPermanentObject => EventObjectRef::PermanentObject,
        DestroyRecipientKind::EventBlockCounterpart => EventObjectRef::BlockCounterpart,
        DestroyRecipientKind::EventDamageDealerPermanent => EventObjectRef::DamageDealerPermanent,
        DestroyRecipientKind::EventEntryObject => EventObjectRef::EntryObject,
        _ => {
            return Err(LoweringError::native(
                "Operation::DestroyEventObject requires an event-bound recipient",
            ));
        }
    };
    if spec.followup.is_some()
        || spec.revolt_mana_value_destruction_version.is_some()
        || spec.conditional_destroy_target_state.is_some()
        || spec.target_condition.is_some()
    {
        return Err(LoweringError::native(
            "Operation::DestroyEventObject does not admit followup or conditional destroy modifiers",
        ));
    }
    Ok(Operation::DestroyEventObject {
        ref_kind,
        regeneration: spec.regeneration,
    })
}

// ---------------------------------------------------------------------------
// 3. Mass destruction (`destroy_all`) typed specs & validator
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum DestroyAllFollowupKind {
    LifeDelta {
        delta: i32,
        player: String,
    },
    Draw {
        count: u32,
        player: String,
        private: bool,
    },
    PlaceCounters {
        amount: u32,
        card: String,
        counter: String,
        source: String,
    },
    CreateToken {
        token: Value,
    },
    DestroyedPermanentBlackGreenAllocation,
    ReturnCommittedBlackZombieExileSpell,
    DestroyedCreaturesControllerLifeLoss,
    AffectedArtifactControllerManaValueLife,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct DestroyAllFollowupSpec {
    pub(crate) schema_version: u16,
    pub(crate) scope: Value,
    pub(crate) effect: DestroyAllFollowupKind,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct DestroyAllSpec {
    pub(crate) source: String,
    pub(crate) set: Value,
    pub(crate) has_mana_value_filter: bool,
    pub(crate) regeneration: RegenerationPolicy,
    pub(crate) followup: DestroyAllFollowupSpec,
}

fn parse_destroy_all_followup(value: &Value) -> LoweringResult<DestroyAllFollowupSpec> {
    let map = value
        .as_object()
        .ok_or_else(|| LoweringError::native("destroy_all.followup must be an object"))?;
    check_exact_keys(map, DESTROY_ALL_FOLLOWUP_KEYS, "destroy_all.followup")?;
    let schema_version = exact_u16(
        &map["schema_version"],
        "destroy_all.followup.schema_version",
    )?;
    if !matches!(schema_version, 1 | 2 | 3 | 5 | 6 | 8 | 9) {
        return Err(LoweringError::native(format!(
            "unsupported destroy_all.followup.schema_version {schema_version}"
        )));
    }
    if !map["scope"].is_object() {
        return Err(LoweringError::native(
            "destroy_all.followup.scope must be an object",
        ));
    }
    let eff_map = map["effect"]
        .as_object()
        .ok_or_else(|| LoweringError::native("destroy_all.followup.effect must be an object"))?;

    let effect = if let Some(op_val) = eff_map.get("op") {
        match exact_str(op_val, "destroy_all.followup.effect.op")? {
            "life" => {
                check_exact_keys(
                    eff_map,
                    LIFE_EFFECT_KEYS,
                    "destroy_all.followup.effect.life",
                )?;
                DestroyAllFollowupKind::LifeDelta {
                    delta: exact_i32(&eff_map["delta"], "destroy_all.followup.effect.delta")?,
                    player: exact_str(&eff_map["player"], "destroy_all.followup.effect.player")?
                        .to_string(),
                }
            }
            "draw" => {
                check_exact_keys(
                    eff_map,
                    DRAW_EFFECT_KEYS,
                    "destroy_all.followup.effect.draw",
                )?;
                DestroyAllFollowupKind::Draw {
                    count: exact_u32(&eff_map["count"], "destroy_all.followup.effect.count")?,
                    player: exact_str(&eff_map["player"], "destroy_all.followup.effect.player")?
                        .to_string(),
                    private: exact_bool(
                        &eff_map["private"],
                        "destroy_all.followup.effect.private",
                    )?,
                }
            }
            "place_counters" => {
                check_exact_keys(
                    eff_map,
                    PLACE_COUNTERS_EFFECT_KEYS,
                    "destroy_all.followup.effect.place_counters",
                )?;
                DestroyAllFollowupKind::PlaceCounters {
                    amount: exact_u32(&eff_map["amount"], "destroy_all.followup.effect.amount")?,
                    card: exact_str(&eff_map["card"], "destroy_all.followup.effect.card")?
                        .to_string(),
                    counter: exact_str(&eff_map["counter"], "destroy_all.followup.effect.counter")?
                        .to_string(),
                    source: exact_str(&eff_map["source"], "destroy_all.followup.effect.source")?
                        .to_string(),
                }
            }
            "create_token" => DestroyAllFollowupKind::CreateToken {
                token: map["effect"].clone(),
            },
            other => {
                return Err(LoweringError::native(format!(
                    "unsupported destroy_all.followup.effect.op `{other}`"
                )));
            }
        }
    } else if eff_map.contains_key("kind") {
        check_exact_keys(
            eff_map,
            KIND_EFFECT_KEYS,
            "destroy_all.followup.effect.kind",
        )?;
        match exact_str(&eff_map["kind"], "destroy_all.followup.effect.kind")? {
            "destroyed_permanent_black_green_allocation" if schema_version == 3 => {
                DestroyAllFollowupKind::DestroyedPermanentBlackGreenAllocation
            }
            "affected_artifact_controller_mana_value_life" if schema_version == 6 => {
                DestroyAllFollowupKind::AffectedArtifactControllerManaValueLife
            }
            "destroyed_creatures_controller_life_loss" if schema_version == 8 => {
                DestroyAllFollowupKind::DestroyedCreaturesControllerLifeLoss
            }
            "return_committed_black_zombie_exile_spell" if schema_version == 9 => {
                DestroyAllFollowupKind::ReturnCommittedBlackZombieExileSpell
            }
            other => {
                return Err(LoweringError::native(format!(
                    "unsupported destroy_all.followup.effect.kind `{other}` for schema_version {schema_version}"
                )));
            }
        }
    } else {
        return Err(LoweringError::native(
            "destroy_all.followup.effect must specify `op` or `kind`",
        ));
    };

    Ok(DestroyAllFollowupSpec {
        schema_version,
        scope: map["scope"].clone(),
        effect,
    })
}

pub(crate) fn parse_destroy_all_spec(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<DestroyAllSpec> {
    require_schema_v6(schema_version, DESTROY_ALL_OP)?;
    check_allowed_keys(
        map,
        &["op", "source", "set", "followup"],
        &["regeneration_prohibited"],
        DESTROY_ALL_OP,
    )?;
    if exact_str(&map["op"], "destroy_all.op")? != DESTROY_ALL_OP {
        return Err(LoweringError::native(
            "destroy_all.op must be `destroy_all`",
        ));
    }
    let source = exact_str(&map["source"], "destroy_all.source")?;
    if source != "$source" {
        return Err(LoweringError::native(
            "destroy_all.source must be `$source`",
        ));
    }
    let set_obj = map["set"]
        .as_object()
        .ok_or_else(|| LoweringError::native("destroy_all.set must be an object"))?;
    let has_mana_value_filter = set_obj.contains_key("mana_value_filter");
    let regeneration = parse_regeneration_policy(map, DESTROY_ALL_OP)?;
    let followup = parse_destroy_all_followup(&map["followup"])?;

    Ok(DestroyAllSpec {
        source: source.to_string(),
        set: map["set"].clone(),
        has_mana_value_filter,
        regeneration,
        followup,
    })
}

// ---------------------------------------------------------------------------
// Focused unit tests (6)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn destroy_accepts_event_bound_attachment_and_followup_shapes() {
        let event_node = json!({
            "op": "destroy",
            "card": "$event.damaged_permanent",
            "regeneration_prohibited": true
        });
        let spec = parse_destroy_spec(event_node.as_object().unwrap(), 6).unwrap();
        assert_eq!(spec.recipient, DestroyRecipientKind::EventDamagedPermanent);
        assert_eq!(spec.regeneration, RegenerationPolicy::Prohibited);

        let attachment_node = json!({
            "op": "destroy",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "creature",
                "schema_version": 1
            }
        });
        let att_spec = parse_destroy_spec(attachment_node.as_object().unwrap(), 6).unwrap();
        assert_eq!(
            att_spec.recipient,
            DestroyRecipientKind::SourceAttachment {
                relation: "enchanted_object".to_string(),
                required_card_type: "creature".to_string(),
            }
        );

        let followup_node = json!({
            "op": "destroy",
            "card": "$target.0",
            "followup": {
                "kind": "destroy_subtype_exile",
                "schema_version": 1,
                "subtype": "demon"
            }
        });
        let fu_spec = parse_destroy_spec(followup_node.as_object().unwrap(), 6).unwrap();
        assert_eq!(
            fu_spec.followup,
            Some(DestroyFollowupKind::DestroySubtypeExile {
                subtype: "demon".to_string(),
            })
        );
    }

    #[test]
    fn destroy_rejects_unknown_keys_and_invalid_followup() {
        let unknown = json!({"op": "destroy", "card": "$target.0", "bogus": 1});
        assert!(parse_destroy_spec(unknown.as_object().unwrap(), 6).is_err());

        let bad_followup = json!({
            "op": "destroy",
            "card": "$target.0",
            "followup": {"kind": "unknown_followup", "schema_version": 1}
        });
        assert!(parse_destroy_spec(bad_followup.as_object().unwrap(), 6).is_err());

        let missing_cond = json!({
            "op": "destroy",
            "card": "$target.0",
            "conditional_destroy_target_state": 1
        });
        assert!(parse_destroy_spec(missing_cond.as_object().unwrap(), 6).is_err());
    }

    #[test]
    fn destroy_all_accepts_followup_variants_and_rejects_missing_scope() {
        let life_node = json!({
            "op": "destroy_all",
            "source": "$source",
            "set": {"controller_relation": "any", "exclude_source": false, "query": {}},
            "followup": {
                "schema_version": 1,
                "scope": {"controller_relation": "any"},
                "effect": {"op": "life", "delta": 2, "player": "$controller"}
            }
        });
        let spec = parse_destroy_all_spec(life_node.as_object().unwrap(), 6).unwrap();
        assert!(!spec.has_mana_value_filter);
        assert_eq!(
            spec.followup.effect,
            DestroyAllFollowupKind::LifeDelta {
                delta: 2,
                player: "$controller".to_string(),
            }
        );

        let kind_node = json!({
            "op": "destroy_all",
            "source": "$source",
            "set": {"mana_value_filter": {"comparison": "at_most", "value": 2}, "query": {}},
            "followup": {
                "schema_version": 3,
                "scope": {"controller_relation": "any"},
                "effect": {"kind": "destroyed_permanent_black_green_allocation"}
            }
        });
        let k_spec = parse_destroy_all_spec(kind_node.as_object().unwrap(), 6).unwrap();
        assert!(k_spec.has_mana_value_filter);
        assert_eq!(
            k_spec.followup.effect,
            DestroyAllFollowupKind::DestroyedPermanentBlackGreenAllocation
        );

        let missing_scope = json!({
            "op": "destroy_all",
            "source": "$source",
            "set": {"query": {}},
            "followup": {
                "schema_version": 1,
                "effect": {"op": "life", "delta": 1, "player": "$controller"}
            }
        });
        assert!(parse_destroy_all_spec(missing_scope.as_object().unwrap(), 6).is_err());
    }

    #[test]
    fn destroy_accepts_target_group_ids_and_rejects_empty_subtype() {
        let tg = json!({"op": "destroy", "card": "$target_group.target_0.0"});
        let spec = parse_destroy_spec(tg.as_object().unwrap(), 6).unwrap();
        assert_eq!(
            spec.recipient,
            DestroyRecipientKind::TargetGroupClause {
                group_id: "target_0".to_string(),
                slot: 0,
            }
        );

        let att_land = json!({
            "op": "destroy",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "land",
                "schema_version": 1
            }
        });
        let att_spec = parse_destroy_spec(att_land.as_object().unwrap(), 6).unwrap();
        assert_eq!(
            att_spec.recipient,
            DestroyRecipientKind::SourceAttachment {
                relation: "enchanted_object".to_string(),
                required_card_type: "land".to_string(),
            }
        );

        let empty_subtype = json!({
            "op": "destroy",
            "card": "$target.0",
            "followup": {
                "kind": "destroy_subtype_exile",
                "schema_version": 1,
                "subtype": ""
            }
        });
        assert!(parse_destroy_spec(empty_subtype.as_object().unwrap(), 6).is_err());

        let empty_tough_subtype = json!({
            "op": "destroy",
            "card": "$target.0",
            "followup": {
                "kind": "destroy_subtype_toughness_life",
                "schema_version": 1,
                "subtype": ""
            }
        });
        assert!(parse_destroy_spec(empty_tough_subtype.as_object().unwrap(), 6).is_err());
    }

    #[test]
    fn lower_admitted_destroy_matches_runtime_destruction_batch_boundary() {
        let plain = json!({"op": "destroy", "card": "$target.0"});
        let plain_spec = parse_destroy_spec(plain.as_object().unwrap(), 6).unwrap();
        assert_eq!(
            lower_admitted_destroy(&plain_spec).unwrap(),
            Operation::DestructionBatch {
                batch: DestructionBatch {
                    recipients: RecipientRef::AnnouncedTarget { slot: 0 },
                    regeneration: RegenerationPolicy::Allowed,
                },
            }
        );

        let no_regen = json!({
            "op": "destroy",
            "card": "$target.0",
            "regeneration_prohibited": true
        });
        let no_regen_spec = parse_destroy_spec(no_regen.as_object().unwrap(), 6).unwrap();
        assert_eq!(
            lower_admitted_destroy(&no_regen_spec).unwrap(),
            Operation::DestructionBatch {
                batch: DestructionBatch {
                    recipients: RecipientRef::AnnouncedTarget { slot: 0 },
                    regeneration: RegenerationPolicy::Prohibited,
                },
            }
        );

        // Event-bound recipients without modifiers lower to Operation::DestroyEventObject.
        let event_bound = json!({"op": "destroy", "card": "$event.damaged_permanent"});
        let event_bound_spec = parse_destroy_spec(event_bound.as_object().unwrap(), 6).unwrap();
        assert_eq!(
            lower_admitted_destroy(&event_bound_spec).unwrap(),
            Operation::DestroyEventObject {
                ref_kind: EventObjectRef::DamagedPermanent,
                regeneration: RegenerationPolicy::Allowed,
            }
        );

        // Source, target_group, source_attachment, and followups/modifiers fail closed.
        for rejected in [
            json!({
                "op": "destroy",
                "card": "$event.damaged_permanent",
                "followup": {
                    "kind": "destroy_other_died_draw",
                    "schema_version": 1
                }
            }),
            json!({"op": "destroy", "card": "$source.zone_object"}),
            json!({"op": "destroy", "card": "$target_group.clause_0.0"}),
            json!({
                "op": "destroy",
                "card": {
                    "kind": "source_attachment",
                    "relation": "enchanted_object",
                    "required_card_type": "creature",
                    "schema_version": 1
                }
            }),
            json!({
                "op": "destroy",
                "card": "$target.0",
                "followup": {
                    "kind": "destroy_other_died_draw",
                    "schema_version": 1
                }
            }),
            json!({
                "op": "destroy",
                "card": "$target.0",
                "revolt_mana_value_destruction_version": 1
            }),
            json!({
                "op": "destroy",
                "card": "$target.0",
                "conditional_destroy_target_state": 1,
                "target_condition": {"tapped": true}
            }),
        ] {
            let spec = parse_destroy_spec(rejected.as_object().unwrap(), 6).unwrap();
            assert!(lower_admitted_destroy(&spec).is_err());
        }
    }

    #[test]
    fn lower_destroy_event_object_maps_event_refs_and_rejects_modifiers() {
        for (card_ref, expected) in [
            ("$event.damaged_permanent", EventObjectRef::DamagedPermanent),
            ("$event.permanent_object", EventObjectRef::PermanentObject),
            ("$event.block_counterpart", EventObjectRef::BlockCounterpart),
            (
                "$event.damage_dealer_permanent",
                EventObjectRef::DamageDealerPermanent,
            ),
            ("$event.entry_object", EventObjectRef::EntryObject),
        ] {
            let node = json!({
                "op": "destroy",
                "card": card_ref,
                "regeneration_prohibited": true
            });
            let spec = parse_destroy_spec(node.as_object().unwrap(), 6).unwrap();
            assert_eq!(
                lower_destroy_event_object(&spec).unwrap(),
                Operation::DestroyEventObject {
                    ref_kind: expected,
                    regeneration: RegenerationPolicy::Prohibited,
                }
            );
        }

        let non_event = json!({"op": "destroy", "card": "$target.0"});
        let non_event_spec = parse_destroy_spec(non_event.as_object().unwrap(), 6).unwrap();
        assert!(lower_destroy_event_object(&non_event_spec).is_err());

        let with_followup = json!({
            "op": "destroy",
            "card": "$event.damaged_permanent",
            "followup": {
                "kind": "destroy_other_died_draw",
                "schema_version": 1
            }
        });
        let with_followup_spec =
            parse_destroy_spec(with_followup.as_object().unwrap(), 6).unwrap();
        assert!(lower_destroy_event_object(&with_followup_spec).is_err());
    }
}


pub(crate) fn optional_destroy_player_mill_shape(effects: &[Value]) -> bool {
    matches!(effects, [destroy, mill] if destroy["op"] == "destroy_targets"
        && destroy["cards"] == "$target_group.clause_0" && mill["op"] == "mill"
        && mill["player"] == "$target_group.clause_1.0")
}

pub(crate) fn lower_optional_destroy_player_mill(
    ctx: &LoweringContext<'_>, effect: &Value, targets: &[TargetRequirement],
    groups: &[_np_rules_native::game::artifacts::action_targets::TargetGroup],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::{
        optional_destroy_player_mill_body, optional_destroy_player_mill_groups,
    };
    let fail = || crate::lowering::context::err("entry destruction and mill require separate optional creature and required player groups");
    let ability = ctx.current_ability.ok_or_else(fail)?;
    let [destroy, mill] = ability.effects.as_slice() else { return Err(fail()); };
    let count = mill.get("count").and_then(Value::as_u64)
        .and_then(|n| u16::try_from(n).ok()).filter(|n| *n > 0).ok_or_else(fail)?;
    let names = ability.target_schema.as_ref().and_then(|schema| schema["groups"].as_array())
        .ok_or_else(fail)?;
    if ctx.schema_version != 6 || ctx.has_instruction_children()
        || ability.event != "permanent.enter.self" || ability.active_zone != "battlefield"
        || !ability.modes.is_empty() || !optional_destroy_player_mill_groups(targets, groups)
        || names.len() != 2 || names[0]["id"] != "clause_0" || names[1]["id"] != "clause_1"
        || *destroy != serde_json::json!({
            "cards":"$target_group.clause_0","maximum_targets":1,"op":"destroy_targets",
        })
        || *mill != serde_json::json!({"count":count,"op":"mill","player":"$target_group.clause_1.0"})
        || !["permanent.destroy.effect","zone.mill.fixed","target.revalidate_resolution",
            "resolution.effect_program.closed_components"].iter().all(|cap| ctx.has_capability(cap))
    {
        return Err(fail());
    }
    let index = ctx.current_instruction_index.ok_or_else(fail)?;
    if ability.effects.get(index) != Some(effect) { return Err(fail()); }
    optional_destroy_player_mill_body(count).get(index).cloned().ok_or_else(fail)
}

pub(super) fn lower_destroyed_creature_toughness_life(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::instruction::DestroyAllFollowup;
    use _np_rules_native::game::artifacts::recipient::{DestructionBatch, RecipientRef, RegenerationPolicy};
    use _np_rules_native::game::artifacts::{CardType, ObjectPredicate};
    use _np_rules_native::game::state::Zone;
    let effect = serde_json::json!({
        "op":"destroy","card":"$target.0","followup":{"kind":"destroyed_creature_toughness_life","schema_version":1},
    });
    let scope = ObjectPredicate {
        zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature], ..Default::default()
    };
    if ctx.schema_version != 6 || effect.as_object() != Some(map)
        || !ctx.current_ability.is_some_and(|ability| ability.event == "permanent.enter.self"
            && ability.active_zone == "battlefield" && ability.modes.is_empty()
            && ability.effects == [serde_json::json!({
                "op":"offer_optional_effect","player":"$controller","effects":[effect],
            })])
        || !matches!(targets, [TargetRequirement::Object { predicate }]
            if *predicate == (ObjectPredicate { exclude_source: true, ..scope.clone() }))
        || !["effect.choice.optional_fixed","permanent.destroy.effect","permanent.destroy.result_quantity",
            "life.change.effect","target.revalidate_resolution"]
            .iter().all(|cap| ctx.has_capability(cap))
    {
        return Err(crate::lowering::context::err("destruction toughness requires its optional self-entry destruction of another creature"));
    }
    Ok(Operation::DestroyAllWithFollowup {
        batch: DestructionBatch {
            recipients: RecipientRef::AnnouncedTarget { slot: 0 }, regeneration: RegenerationPolicy::Allowed,
        },
        scope,
        followup: DestroyAllFollowup::GainLifeEqualToDestroyedCreatureToughness,
    })
}

/// The normal destruction batch and its separate subtype-qualified life result.
pub(in crate::lowering) fn lower_destroy_then_subtype_life(
    ctx: &LoweringContext<'_>, node: &Value, targets: &[TargetRequirement],
) -> LoweringResult<Option<[Operation; 2]>> {
    use _np_rules_native::game::artifacts::recipient::{DestructionBatch, RecipientRef, RegenerationPolicy};
    let Some(followup) = node.get("followup") else { return Ok(None); };
    if followup["kind"] != "destroy_subtype_toughness_life" {
        return Ok(None);
    }
    let exact = serde_json::json!({"op":"destroy","card":"$target.0","followup":{
        "kind":"destroy_subtype_toughness_life","schema_version":1,"subtype":"human"
    }});
    let valid_target = matches!(targets, [TargetRequirement::Creature])
        || matches!(targets, [TargetRequirement::Object { predicate }]
            if predicate.zones == [_np_rules_native::game::state::Zone::Battlefield]
                && predicate.types_any == [_np_rules_native::game::artifacts::CardType::Creature]);
    if ctx.schema_version < 6 || !crate::lowering::context::is_spell_source(ctx) || !valid_target
        || ctx.current_mode.is_some() || ctx.has_instruction_children() || ctx.current_instruction_index != Some(0)
        || *node != exact || !ctx.current_ability.is_some_and(|ability| ability.effects == [exact])
        || !["permanent.destroy.effect","permanent.destroy.result_quantity","life.change.effect","target.revalidate_resolution"]
            .iter().all(|cap| ctx.has_capability(cap))
    {
        return Err(crate::lowering::context::err("subtype destruction result requires the exact creature spell"));
    }
    Ok(Some([
        Operation::DestructionBatch { batch: DestructionBatch {
            recipients: RecipientRef::AnnouncedTarget { slot:0 }, regeneration: RegenerationPolicy::Allowed,
        }},
        Operation::GainLifeFromDestroyTargetSubtype { subtype: "human".into() },
    ]))
}


pub(in crate::lowering) fn lower_destroy_then_event_result(
    ctx: &LoweringContext<'_>, node: &Value, targets: &[TargetRequirement],
) -> LoweringResult<Option<[Operation; 2]>> {
    use _np_rules_native::game::artifacts::{
        CardType, ObjectPredicate, instruction::DrawResultSource,
        recipient::{DestructionBatch, RecipientRef, RegenerationPolicy},
    };
    use _np_rules_native::game::state::Zone;
    use serde_json::json;
    let bad = || crate::lowering::context::err("destruction followup needs the exact spell and target role");
    let Some(followup) = node.get("followup") else { return Ok(None); };
    let (expected, result, caps, target_matches) = match followup["kind"].as_str() {
        Some("destroy_other_died_draw") => (
            json!({"kind":"destroy_other_died_draw","schema_version":1}),
            Operation::DrawFromResult { result:DrawResultSource::OtherCreatureDiedThisTurn },
            &["zone.draw.library_to_hand"][..],
            targets == [TargetRequirement::Creature] || matches!(targets,[TargetRequirement::Object { predicate }]
                if *predicate == (ObjectPredicate {zones:vec![Zone::Battlefield],
                    types_any:vec![CardType::Creature],..Default::default()})),
        ),
        Some("destroy_nonbasic_land_damage") => (
            json!({"amount":2,"kind":"destroy_nonbasic_land_damage","schema_version":1}),
            Operation::DamageNonbasicDestroyTargetController { amount:2 },
            &["damage.amount.positive","damage.result.player_life","damage.source.stack_current_or_lki"][..],
            targets == [TargetRequirement::Object { predicate:ObjectPredicate {
                zones:vec![Zone::Battlefield],types_any:vec![CardType::Land],subtypes_none:vec!["swamp".into()],
                ..Default::default()
            }}],
        ),
        _ => return Ok(None),
    };
    if ctx.schema_version < 6 || !crate::lowering::context::is_spell_source(ctx)
        || ctx.has_instruction_children() || ctx.current_mode.is_some() || ctx.current_instruction_index != Some(0)
        || !target_matches || *node != json!({"card":"$target.0","op":"destroy","followup":expected})
        || !ctx.current_ability.is_some_and(|ability| ability.effects.as_slice()==std::slice::from_ref(node))
        || !caps.iter().chain(["permanent.destroy.effect","permanent.destroy.result_quantity","target.revalidate_resolution"].iter())
            .all(|cap|ctx.has_capability(cap))
    {
        return Err(bad());
    }
    Ok(Some([
        Operation::DestructionBatch { batch:DestructionBatch {
            recipients:RecipientRef::AnnouncedTarget {slot:0},regeneration:RegenerationPolicy::Allowed,
        }},result,
    ]))
}
