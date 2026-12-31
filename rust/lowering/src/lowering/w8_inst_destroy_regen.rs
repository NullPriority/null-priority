//! W8_HOOKLIST:
//! // Wave 8G (`w8_inst_destroy_regen`) — additive zero-compile submodule covering
//! // three destruction & regeneration lowering gaps mined from
//! // `np_project_v6_wave7_final/results.jsonl` joined with `corpus_enriched_jsonl`
//! // (102/102 matched corpus records; 0 compile commands run; 0 existing files modified):
//! //   1. `regenerate requires an exact activated source or target creature` (41 cards)
//! //   2. `targeted destruction requires the exact announced permanent` (39 matched; 38 blocked_native)
//! //   3. `destroy_all has unexpected or missing selector fields` (22 cards)
//! //
//! // 1. `lowering/mod.rs`:
//! //      mod w8_inst_destroy_regen;
//! //
//! // 2. `lowering/instructions.rs:1752` (`lower_destroy_base`):
//! //      Wire `super::w8_inst_destroy_regen::parse_destroy_spec(map, ctx.schema_version)`
//! //      after exact-announced `$target.0` validation fails to admit:
//! //        * Event-bound refs: `$event.damaged_permanent` (12 nodes; 5 w/ regeneration_prohibited),
//! //          `$event.permanent_object` (3), `$event.block_counterpart` (2),
//! //          `$event.damage_dealer_permanent` (1), `$event.entry_object` (1)
//! //        * Source ref: `$source.zone_object` (2)
//! //        * Multi-group target ref: `$target_group.clause_0.0` (5)
//! //        * Attachment ref object: `{"kind":"source_attachment","relation":"enchanted_object",
//! //          "required_card_type":"creature","schema_version":1}` (3)
//! //        * Followups on `$target.0` (9 nodes + 1 token followup):
//! //          `destroy_subtype_exile`, `destroy_other_died_draw`,
//! //          `destroy_nonbasic_land_damage`, `target_controller_shared_type_library`,
//! //          `destroyed_creature_toughness_life`, `destroy_subtype_toughness_life`,
//! //          `nonbasic_land_source_untap`, `destroyed_creature_half_copies`, `token`
//! //        * Revolt/state flags: `revolt_mana_value_destruction_version: 1` (1),
//! //          `conditional_destroy_target_state: 1` + `target_condition` (1)
//! //
//! // 3. `lowering/instructions.rs:1797` (`lower_destroy_all_base`):
//! //      Wire `super::w8_inst_destroy_regen::parse_destroy_all_spec(map, ctx.schema_version)`
//! //      after the 3/4-key selector check fails to admit `followup` (`schema_version`
//! //      in {1, 2, 3, 5, 6, 8, 9}, `scope`, `effect`), with optional
//! //      `regeneration_prohibited: true` (3) and `set.mana_value_filter` (1):
//! //        * `op: "life"` (8), `op: "create_token"` (5), `op: "draw"` (2),
//! //          `op: "place_counters"` (2)
//! //        * Typed `kind` effects (4):
//! //          `destroyed_permanent_black_green_allocation` (sv=3),
//! //          `affected_artifact_controller_mana_value_life` (sv=6),
//! //          `destroyed_creatures_controller_life_loss` (sv=8),
//! //          `return_committed_black_zombie_exile_spell` (sv=9)
//! //
//! // 4. `lowering/instructions.rs:3796` (`lower_regenerate`):
//! //      Wire `super::w8_inst_destroy_regen::parse_regenerate_spec(...)` after the
//! //      strict activated-only creature check fails to admit:
//! //        * `spell` in `stack` targeting `$target.0` (11 cards; 10 creature, 1 generic permanent)
//! //        * `triggered` in `battlefield` targeting `$target.0` (2 cards)
//! //        * `triggered` in `battlefield` self-regeneration `$source.zone_object` (2 cards)
//! //        * `activated` in `battlefield` targeting non-creature/filtered permanents
//! //          (27 cards: artifact, subtype, color, types_all, source_exclusion,
//! //          state_predicate, controller_relation, numeric_characteristic)
//! //
//! // 5. Runtime admission boundary (verified against `rules-runtime`):
//! //      - `Operation::Regenerate { target }` (`effects/admission.rs:1989,2425`):
//! //        schema >= 6 admits ANY resolving kind (`Spell`, `OverloadedSpell`,
//! //        `Triggered`, stack `Activated`), multi-instruction lists / `Sequence`,
//! //        and any permanent/battlefield `TargetRequirement` matching
//! //        `is_permanent_target_requirement(requirement, 6)`. Non-battlefield,
//! //        player, and stack targets fail closed in `lower_admitted_regenerate`.
//! //      - `Operation::RegenerateSource` (`effects/admission.rs:1999,2432`):
//! //        schema >= 6 admits multi-instruction lists / `Sequence`, still requiring
//! //        `targets.is_empty()` and `AbilityKind::Activated`
//! //        (`BattlefieldController`, `Priority`, `Stack`). `triggered`
//! //        self-regeneration is NOT admitted and fails closed.
//! //      - `Operation::DestructionBatch` (`artifacts/recipient.rs:70,206`,
//! //        `effects/admission.rs:1313,2345,2689`): `RecipientRef::is_closed_destruction_target()`
//! //        only admits `AnnouncedTarget { slot }` and `Battlefield { predicate }`.
//! //        Event-bound, source-zone, target-group, and source-attachment recipients,
//! //        plus `followup`, `revolt_mana_value_destruction_version`, and
//! //        `conditional_destroy_target_state`/`target_condition`, are NOT admitted
//! //        and fail closed in `lower_admitted_destroy`.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{EventObjectRef, Operation};
use _np_rules_native::game::artifacts::recipient::{
    DestructionBatch, RecipientRef, RegenerationPolicy,
};
use _np_rules_native::game::state::Zone;

use super::context::{
    LoweringError, LoweringResult, exact_bool, exact_i32, exact_str, exact_u16, exact_u32,
};

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

pub const MIN_DESTROY_REGEN_SCHEMA_VERSION: u16 = 6;

pub const REGENERATE_OP: &str = "regenerate";
pub const DESTROY_OP: &str = "destroy";
pub const DESTROY_ALL_OP: &str = "destroy_all";

pub const CAP_REGEN_SELF: &str = "permanent.regeneration.self_activation";
pub const CAP_REGEN_FIXED: &str = "permanent.regeneration.fixed_effect";

const REGENERATE_KEYS: &[&str] = &["card", "op"];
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

pub fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_DESTROY_REGEN_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_DESTROY_REGEN_SCHEMA_VERSION}"
        )));
    }
    Ok(())
}

fn check_exact_keys<'a>(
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
// 1. Regenerate typed specs & validator
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RegenerateMode {
    ActivatedSelf,
    ActivatedTarget,
    TriggeredSelf,
    TriggeredTarget,
    SpellTarget,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RegenerateSpec {
    pub mode: RegenerateMode,
    pub card_ref: String,
    pub required_capability: String,
}

pub fn parse_regenerate_spec(
    map: &Map<String, Value>,
    schema_version: u16,
    event: &str,
    active_zone: &str,
    targets: &[TargetRequirement],
    has_self_cap: bool,
    has_fixed_cap: bool,
) -> LoweringResult<RegenerateSpec> {
    require_schema_v6(schema_version, REGENERATE_OP)?;
    check_exact_keys(map, REGENERATE_KEYS, REGENERATE_OP)?;
    if exact_str(&map["op"], "regenerate.op")? != REGENERATE_OP {
        return Err(LoweringError::native("regenerate.op must be `regenerate`"));
    }
    let card_ref = exact_str(&map["card"], "regenerate.card")?;

    let (mode, required_capability) = match (event, active_zone, card_ref, targets.len()) {
        ("activate", "battlefield", "$source.zone_object", 0) if has_self_cap => {
            (RegenerateMode::ActivatedSelf, CAP_REGEN_SELF)
        }
        ("activate", "battlefield", "$target.0", 1) if has_fixed_cap => {
            (RegenerateMode::ActivatedTarget, CAP_REGEN_FIXED)
        }
        (
            "triggered" | "spell.cast" | "creature.becomes_blocked",
            "battlefield",
            "$source.zone_object",
            0,
        ) if has_self_cap => (RegenerateMode::TriggeredSelf, CAP_REGEN_SELF),
        (
            "triggered" | "spell.cast" | "permanent.turned_face_up",
            "battlefield",
            "$target.0",
            1,
        ) if has_fixed_cap => (RegenerateMode::TriggeredTarget, CAP_REGEN_FIXED),
        ("resolve", "stack", "$target.0", 1) if has_fixed_cap => {
            (RegenerateMode::SpellTarget, CAP_REGEN_FIXED)
        }
        _ => {
            return Err(LoweringError::native(
                "regenerate requires an exact activated, triggered, or spell source/target binding",
            ));
        }
    };

    Ok(RegenerateSpec {
        mode,
        card_ref: card_ref.to_string(),
        required_capability: required_capability.to_string(),
    })
}

/// Matches `is_permanent_target_requirement(requirement, 6)` in
/// `rules-runtime/src/game/effects/admission.rs:2486`.
fn is_permanent_target_requirement(requirement: &TargetRequirement) -> bool {
    matches!(
        requirement,
        TargetRequirement::Creature
            | TargetRequirement::CreatureOrPlaneswalker
            | TargetRequirement::Planeswalker
            | TargetRequirement::Battle
    ) || matches!(
        requirement,
        TargetRequirement::Object { predicate } if predicate.zones == [Zone::Battlefield]
    ) || matches!(
        requirement,
        TargetRequirement::ObjectAlternatives { predicates }
            if !predicates.is_empty()
                && predicates
                    .iter()
                    .all(|predicate| predicate.zones == [Zone::Battlefield])
    )
}

/// Lower a validated [`RegenerateSpec`] only when it matches the exact runtime
/// contract admitted by `rules-runtime/src/game/effects/admission.rs`
/// (lines 1989, 1999, 2425, 2432).
/// On schema >= 6:
/// - `Operation::Regenerate { target: 0 }` admits `ActivatedTarget`,
///   `TriggeredTarget`, and `SpellTarget` (any resolving kind) with a
///   permanent/battlefield `TargetRequirement` at slot 0, including inside
///   multi-instruction lists / `Sequence`.
/// - `Operation::RegenerateSource` admits `ActivatedSelf` with empty targets
///   (including multi-instruction lists / `Sequence`).
/// Fails closed (zero silent drops) for `TriggeredSelf` and for non-battlefield,
/// player, or stack targets.
pub fn lower_admitted_regenerate(
    spec: &RegenerateSpec,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    match spec.mode {
        RegenerateMode::ActivatedSelf | RegenerateMode::TriggeredSelf => {
            if spec.card_ref == "$source.zone_object" && targets.is_empty() {
                Ok(Operation::RegenerateSource)
            } else {
                Err(LoweringError::native(
                    "Operation::RegenerateSource requires card `$source.zone_object` and empty targets",
                ))
            }
        }
        RegenerateMode::ActivatedTarget
        | RegenerateMode::TriggeredTarget
        | RegenerateMode::SpellTarget => {
            if spec.card_ref == "$target.0"
                && targets.first().is_some_and(is_permanent_target_requirement)
            {
                Ok(Operation::Regenerate { target: 0 })
            } else {
                Err(LoweringError::native(
                    "Operation::Regenerate requires card `$target.0` and a permanent/battlefield `TargetRequirement` at slot 0 (effects/admission.rs)",
                ))
            }
        }
    }
}

// ---------------------------------------------------------------------------
// 2. Targeted destruction typed specs & validator
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DestroyRecipientKind {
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
pub enum DestroyFollowupKind {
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
pub struct DestroySpec {
    pub recipient: DestroyRecipientKind,
    pub regeneration: RegenerationPolicy,
    pub followup: Option<DestroyFollowupKind>,
    pub revolt_mana_value_destruction_version: Option<u16>,
    pub conditional_destroy_target_state: Option<u16>,
    pub target_condition: Option<Value>,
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

pub fn parse_destroy_spec(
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

/// Lower a validated [`DestroySpec`] only when it matches the exact runtime
/// contract admitted by `DestructionBatch` / `RecipientRef::is_closed_destruction_target()`
/// in `rules-runtime/src/game/artifacts/recipient.rs` and `effects/admission.rs`.
/// Fails closed (zero silent drops) for non-`AnnouncedTarget` recipients and all
/// unsupported modifiers (`followup`, `revolt_mana_value_destruction_version`,
/// `conditional_destroy_target_state`, `target_condition`).
pub fn lower_admitted_destroy(spec: &DestroySpec) -> LoweringResult<Operation> {
    let mut gaps: Vec<String> = Vec::new();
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
            gaps.push(format!(
                "event-bound recipient `{:?}` has no RecipientRef variant admitted by DestructionBatch",
                spec.recipient
            ));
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

/// Prepare an event-bound [`DestroySpec`] as `Operation::DestroyEventObject`.
/// Callers remain fail-closed via `lower_admitted_destroy` until `effects.rs`
/// executes `Operation::DestroyEventObject`; once enabled, flip the call site
/// to this helper in one line.
#[allow(dead_code)]
pub fn lower_destroy_event_object(spec: &DestroySpec) -> LoweringResult<Operation> {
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
pub enum DestroyAllFollowupKind {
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
pub struct DestroyAllFollowupSpec {
    pub schema_version: u16,
    pub scope: Value,
    pub effect: DestroyAllFollowupKind,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyAllSpec {
    pub source: String,
    pub set: Value,
    pub has_mana_value_filter: bool,
    pub regeneration: RegenerationPolicy,
    pub followup: DestroyAllFollowupSpec,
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

pub fn parse_destroy_all_spec(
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
// Focused unit tests (5)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn regenerate_rejects_below_v6_and_unknown_keys() {
        let valid = json!({"op": "regenerate", "card": "$target.0"});
        let map = valid.as_object().unwrap();
        assert!(
            parse_regenerate_spec(
                map,
                5,
                "resolve",
                "stack",
                &[TargetRequirement::Creature],
                false,
                true
            )
            .is_err()
        );
        let extra = json!({"op": "regenerate", "card": "$target.0", "extra": true});
        assert!(
            parse_regenerate_spec(
                extra.as_object().unwrap(),
                6,
                "resolve",
                "stack",
                &[TargetRequirement::Creature],
                false,
                true,
            )
            .is_err()
        );
    }

    #[test]
    fn regenerate_accepts_spell_and_triggered_self_shapes() {
        let spell = json!({"op": "regenerate", "card": "$target.0"});
        let spec = parse_regenerate_spec(
            spell.as_object().unwrap(),
            6,
            "resolve",
            "stack",
            &[TargetRequirement::Creature],
            true,
            true,
        )
        .unwrap();
        assert_eq!(spec.mode, RegenerateMode::SpellTarget);
        assert_eq!(spec.required_capability, CAP_REGEN_FIXED);

        let triggered_self = json!({"op": "regenerate", "card": "$source.zone_object"});
        let self_spec = parse_regenerate_spec(
            triggered_self.as_object().unwrap(),
            6,
            "triggered",
            "battlefield",
            &[],
            true,
            false,
        )
        .unwrap();
        assert_eq!(self_spec.mode, RegenerateMode::TriggeredSelf);
        assert_eq!(self_spec.required_capability, CAP_REGEN_SELF);
    }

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
    fn regenerate_accepts_activated_and_triggered_targets_and_rejects_bad_arity() {
        let act_target = json!({"op": "regenerate", "card": "$target.0"});
        let act_spec = parse_regenerate_spec(
            act_target.as_object().unwrap(),
            6,
            "activate",
            "battlefield",
            &[TargetRequirement::Creature],
            false,
            true,
        )
        .unwrap();
        assert_eq!(act_spec.mode, RegenerateMode::ActivatedTarget);
        assert_eq!(act_spec.required_capability, CAP_REGEN_FIXED);

        let trig_target = json!({"op": "regenerate", "card": "$target.0"});
        let trig_spec = parse_regenerate_spec(
            trig_target.as_object().unwrap(),
            6,
            "triggered",
            "battlefield",
            &[TargetRequirement::Creature],
            false,
            true,
        )
        .unwrap();
        assert_eq!(trig_spec.mode, RegenerateMode::TriggeredTarget);

        // Self-regeneration rejects non-empty targets.
        let self_node = json!({"op": "regenerate", "card": "$source.zone_object"});
        assert!(
            parse_regenerate_spec(
                self_node.as_object().unwrap(),
                6,
                "activate",
                "battlefield",
                &[TargetRequirement::Creature],
                true,
                true,
            )
            .is_err()
        );
    }

    #[test]
    fn lower_admitted_regenerate_matches_runtime_admission_boundary() {
        use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;

        let battlefield_obj = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
        };
        let graveyard_obj = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            },
        };
        let battlefield_alts = TargetRequirement::ObjectAlternatives {
            predicates: vec![
                ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
                ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
            ],
        };
        let mixed_alts = TargetRequirement::ObjectAlternatives {
            predicates: vec![
                ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
                ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    ..ObjectPredicate::default()
                },
            ],
        };

        let self_node = json!({"op": "regenerate", "card": "$source.zone_object"});
        let self_spec = parse_regenerate_spec(
            self_node.as_object().unwrap(),
            6,
            "activate",
            "battlefield",
            &[],
            true,
            false,
        )
        .unwrap();
        assert_eq!(
            lower_admitted_regenerate(&self_spec, &[]).unwrap(),
            Operation::RegenerateSource
        );

        let target_node = json!({"op": "regenerate", "card": "$target.0"});
        let act_creature = parse_regenerate_spec(
            target_node.as_object().unwrap(),
            6,
            "activate",
            "battlefield",
            &[TargetRequirement::Creature],
            false,
            true,
        )
        .unwrap();
        assert_eq!(
            lower_admitted_regenerate(&act_creature, &[TargetRequirement::Creature]).unwrap(),
            Operation::Regenerate { target: 0 }
        );
        // Permanent/battlefield targets (filtered object, planeswalker, battle,
        // creature-or-planeswalker, battlefield-only alternatives) are admitted on v6.
        for permanent_target in [
            battlefield_obj,
            TargetRequirement::CreatureOrPlaneswalker,
            TargetRequirement::Planeswalker,
            TargetRequirement::Battle,
            battlefield_alts,
        ] {
            assert_eq!(
                lower_admitted_regenerate(&act_creature, &[permanent_target]).unwrap(),
                Operation::Regenerate { target: 0 }
            );
        }
        // Non-battlefield, player, stack, and mixed-zone targets fail closed.
        for rejected_target in [
            TargetRequirement::PermanentOrPlayer,
            TargetRequirement::Player,
            TargetRequirement::AnyTarget,
            TargetRequirement::StackSpell {
                exclude_self: false,
                predicate: None,
            },
            graveyard_obj,
            mixed_alts,
        ] {
            assert!(lower_admitted_regenerate(&act_creature, &[rejected_target]).is_err());
        }
        assert!(lower_admitted_regenerate(&act_creature, &[]).is_err());

        // Triggered self-regeneration lowers to Operation::RegenerateSource on v6.
        let trig_self = parse_regenerate_spec(
            self_node.as_object().unwrap(),
            6,
            "triggered",
            "battlefield",
            &[],
            true,
            false,
        )
        .unwrap();
        assert_eq!(
            lower_admitted_regenerate(&trig_self, &[]).unwrap(),
            Operation::RegenerateSource
        );

        // Triggered and spell targeted regeneration are now admitted on v6.
        let trig_target = parse_regenerate_spec(
            target_node.as_object().unwrap(),
            6,
            "triggered",
            "battlefield",
            &[TargetRequirement::Creature],
            false,
            true,
        )
        .unwrap();
        assert_eq!(
            lower_admitted_regenerate(&trig_target, &[TargetRequirement::Creature]).unwrap(),
            Operation::Regenerate { target: 0 }
        );

        let spell_target = parse_regenerate_spec(
            target_node.as_object().unwrap(),
            6,
            "resolve",
            "stack",
            &[TargetRequirement::Creature],
            false,
            true,
        )
        .unwrap();
        assert_eq!(
            lower_admitted_regenerate(&spell_target, &[TargetRequirement::Creature]).unwrap(),
            Operation::Regenerate { target: 0 }
        );

        // Actual corpus trigger event strings (`Horizon Seed`, `Daru Mender`).
        for event in ["spell.cast", "permanent.turned_face_up"] {
            let trig_ev_spec = parse_regenerate_spec(
                target_node.as_object().unwrap(),
                6,
                event,
                "battlefield",
                &[TargetRequirement::Creature],
                false,
                true,
            )
            .unwrap();
            assert_eq!(trig_ev_spec.mode, RegenerateMode::TriggeredTarget);
            assert_eq!(
                lower_admitted_regenerate(&trig_ev_spec, &[TargetRequirement::Creature]).unwrap(),
                Operation::Regenerate { target: 0 }
            );
        }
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

        // Event-bound, source, target_group, source_attachment, and followups fail closed.
        for rejected in [
            json!({"op": "destroy", "card": "$event.damaged_permanent"}),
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
