//! Closed lowering helpers for Bestow attachment sources, Role token host guards,
//! Licid guards, `granted_activated` / `granted_triggered` continuous fragments,
//! and bound `ability:granted:*` activation catalog identity checks.
//!
//! Targets existing V6 artifact structs only and fails closed on every
//! unrepresented shape (Role-token creation, Licid transform-to-Aura, and
//! unsupported `granted_activated` / `granted_triggered` payment extensions).

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use np_card_program::artifacts::{
    AbilityKind, CardDefinition, CastPermission, GrantedAbility, ManaColor,
};
use serde_json::{Map, Value};

use np_lowering_input::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_nonempty_str, exact_str,
    exact_u64, has_exact_keys, mana_color_from_symbol,
};
use np_lowering_input::input::{AbilityIR, parse_type_line};

const BESTOW_HANDLER_ID: &str = "casting.bestow.fixed-mana.v1";

/// Unsupported payment/extension keys on `granted_activated` fragments that must fail closed.
pub const UNSUPPORTED_GRANTED_ACTIVATED_KEYS: &[&str] = &[
    "activation_grantor",
    "announced_x_symbols",
    "granting_attachment_payment",
    "grant_incarnation",
    "loyalty_delta",
    "source_counter_removal_cost",
];

/// Allowed keys on corpus `granted_activated` v1/v2/v3/v4 objects.
///
/// Corpus v4 uses the exact v2 key set (with non-null `mana_spend_restriction`),
/// so `has_non_trivial_activation_extension` keeps those on `TapActivated`.
const GRANTED_ACTIVATED_ALLOWED_KEYS: &[&str] = &[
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
    // v2/v3 extensions
    "choices",
    "life_payment",
    "mana_spend_restriction",
    "sacrifice_source",
    "untap_source",
    "crew_threshold",
];

/// Exact keys permitted on Phase 1 `granted_triggered` fragments.
const GRANTED_TRIGGERED_EXACT_KEYS: &[&str] = &[
    "ability_id",
    "event",
    "label",
    "schema_version",
    "semantic_key",
];

// ---------------------------------------------------------------------------
// A. Bestow (CR 702.103) — definition/validation attachment source helpers
// ---------------------------------------------------------------------------

/// Returns `true` when `handler` is a valid `casting.bestow.fixed-mana.v1` envelope.
pub fn is_bestow_handler(handler: &Value) -> bool {
    let Some(map) = handler.as_object() else {
        return false;
    };
    if map.get("handler_id").and_then(Value::as_str) != Some(BESTOW_HANDLER_ID)
        || map.get("schema_version").and_then(Value::as_u64) != Some(1)
        || map.get("event").and_then(Value::as_str) != Some("cast.cost")
    {
        return false;
    }
    let Some(bestow) = map.get("bestow").and_then(Value::as_object) else {
        return false;
    };
    bestow.get("schema_version").and_then(Value::as_u64) == Some(1)
        && bestow
            .get("ability_id")
            .and_then(Value::as_str)
            .is_some_and(|s| !s.trim().is_empty())
        && bestow
            .get("cost_text")
            .and_then(Value::as_str)
            .is_some_and(|s| !s.trim().is_empty())
        && bestow.get("mana_cost").is_some_and(Value::is_object)
}

/// Returns `true` when `ctx` is schema-v6+ and its current printed face carries a
/// verified `casting.bestow.fixed-mana.v1` static ability.
pub fn is_bestow_source(ctx: &LoweringContext<'_>) -> bool {
    if ctx.schema_version < 6 || ctx.face.is_none() {
        return false;
    }
    ctx.program.abilities.iter().any(|ability| {
        ctx.is_current_face(ability)
            && !is_role_synthetic_ability(ability)
            && ability.handlers.iter().any(is_bestow_handler)
    })
}

/// Returns `true` when `card` carries a `CastPermission::Bestow` ability under schema-v6+.
pub fn has_bestow_cast_permission(card: &CardDefinition, schema_version: u16) -> bool {
    schema_version >= 6
        && card.abilities.iter().any(|ability| {
            matches!(
                ability.kind,
                AbilityKind::CastPermission {
                    permission: CastPermission::Bestow { .. }
                }
            )
        })
}

/// Returns `true` when `ctx` is schema-v6+ and its current printed face is a
/// non-Aura Enchantment with the closed `manifest_card` + `manifest_aura_version: 1`
/// ETB trigger (`manifest-top-attach-aura-v1`, e.g. Rageform, Cloudform, Lightform).
pub fn is_manifest_aura_source(ctx: &LoweringContext<'_>) -> bool {
    if ctx.schema_version < 6 {
        return false;
    }
    let Some(face) = ctx.face else {
        return false;
    };
    let (_supertypes, card_types, subtypes) = parse_type_line(&face.type_line);
    let is_enchantment = card_types.iter().any(|t| t == "enchantment");
    let already_aura = subtypes.iter().any(|s| s == "aura");
    if !is_enchantment || already_aura {
        return false;
    }
    ctx.program.abilities.iter().any(|ability| {
        if !ctx.is_current_face(ability)
            || is_role_synthetic_ability(ability)
            || ability.event != "permanent.enter.self"
            || ability.active_zone != "battlefield"
            || ability.effects.len() != 1 || !ability.modes.is_empty()
            || ability.target_schema.is_some()
            || !ability.has_capability("keyword_action.manifest.card")
            || !ability.has_capability("keyword_action.manifest.attach_aura")
        {
            return false;
        }
        let Some(line) = ability.source_line().and_then(|line| line.checked_sub(1))
            .and_then(|line| face.oracle_text.lines().nth(line as usize)) else { return false; };
        if np_lower_cast_perms::cast_permissions::without_parenthetical_reminder(line).trim()
            != "When this enchantment enters, it becomes an Aura with enchant creature. Manifest the top card of your library and attach this enchantment to it."
        {
            return false;
        }
        let Some(effect) = ability.effects[0].as_object() else {
            return false;
        };
        effect.len() == 4
            && effect.get("op").and_then(Value::as_str) == Some("manifest_card")
            && effect.get("mode").and_then(Value::as_str) == Some("top")
            && effect.get("player").and_then(Value::as_str) == Some("$controller")
            && effect.get("manifest_aura_version").and_then(Value::as_u64) == Some(1)
    })
}

/// Replacement helper for `lowering/continuous.rs::is_attached_source`.
///
/// Also accepts a verified triggered Aura conversion with a face-down precommit.
pub fn is_attached_or_bestow_source(ctx: &LoweringContext<'_>) -> LoweringResult<bool> {
    let face = ctx.face.ok_or_else(|| {
        LoweringError::native("continuous source requires its verified printed face")
    })?;
    let (_supertypes, card_types, subtypes) = parse_type_line(&face.type_line);
    let equipment =
        card_types.iter().any(|t| t == "artifact") && subtypes.iter().any(|s| s == "equipment");
    let aura = ctx.schema_version >= 3
        && card_types.iter().any(|t| t == "enchantment")
        && subtypes.iter().any(|s| s == "aura");
    Ok(equipment || aura || is_bestow_source(ctx) || is_manifest_aura_source(ctx))
}

// ---------------------------------------------------------------------------
// B. Role tokens — fail-closed host-ability classification
// ---------------------------------------------------------------------------

/// Synthetic child ability emitted on a non-Aura host card for a created Role token.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum RoleSyntheticKind {
    /// e.g. `static:front:n2:role:1`
    RoleStatic,
    /// e.g. `trigger:front:n2:granted:token:2`
    RoleGrantedTokenTrigger,
}

fn has_numeric_marker_suffix(ability_id: &str, marker: &str) -> bool {
    ability_id
        .rsplit_once(marker)
        .is_some_and(|(_, tail)| !tail.is_empty() && tail.bytes().all(|b| b.is_ascii_digit()))
}

/// Classifies synthetic Role-token child abilities emitted on host cards.
pub fn classify_role_synthetic_ability_id(ability_id: &str) -> Option<RoleSyntheticKind> {
    if has_numeric_marker_suffix(ability_id, ":role:") {
        Some(RoleSyntheticKind::RoleStatic)
    } else if has_numeric_marker_suffix(ability_id, ":granted:token:") {
        Some(RoleSyntheticKind::RoleGrantedTokenTrigger)
    } else {
        None
    }
}

/// Returns `true` when `ability` is a synthetic Role-token child ability on a host card.
pub fn is_role_synthetic_ability(ability: &AbilityIR) -> bool {
    classify_role_synthetic_ability_id(&ability.ability_id).is_some()
}

/// Fail-closed guard for synthetic Role-token abilities on non-Aura hosts.
///
/// Role-token modifiers must lower into the created token definition via a dedicated
/// `create_role_token` opcode (with CR 303.4j uniqueness SBA), never by widening
/// host `is_attached_source` or `has_attachment_form`.
pub fn reject_role_token_host_ability(ability: &AbilityIR) -> LoweringResult<()> {
    match classify_role_synthetic_ability_id(&ability.ability_id) {
        Some(RoleSyntheticKind::RoleStatic) => Err(LoweringError::native(format!(
            "synthetic Role-token static ability {:?} requires Role token-definition lowering (not host attachment form)",
            ability.ability_id
        ))),
        Some(RoleSyntheticKind::RoleGrantedTokenTrigger) => Err(LoweringError::native(format!(
            "synthetic Role-token triggered ability {:?} requires Role token-definition lowering",
            ability.ability_id
        ))),
        None => Ok(()),
    }
}

// ---------------------------------------------------------------------------
// C. Licids — fail-closed classification (upstream-blocked)
// ---------------------------------------------------------------------------

/// Returns `true` when the current printed face carries the `Licid` subtype.
pub fn is_licid_source(ctx: &LoweringContext<'_>) -> bool {
    ctx.face.is_some_and(|face| {
        let (_supertypes, _card_types, subtypes) = parse_type_line(&face.type_line);
        subtypes.iter().any(|s| s.eq_ignore_ascii_case("licid"))
    })
}

/// Fail-closed guard for Licid abilities.
///
/// All 12 Commander-legal Licids are `blocked_upstream` on `ability:catalog:front:ab1`
/// awaiting typed compilation of transform-to-Aura / lose-ability / special-action-end-effect.
pub fn reject_licid_ability(_ctx: &LoweringContext<'_>, ability: &AbilityIR) -> LoweringResult<()> {
    if ability.requires_arbiter || ability.trust_level != "trusted" {
        return Err(LoweringError::upstream(format!(
            "Licid ability {:?} lacks current trusted runtime admission",
            ability.ability_id
        )));
    }
    Err(LoweringError::native(format!(
        "Licid ability {:?} (transform-to-Aura / special-action end effect) is not representable on V6 structs",
        ability.ability_id
    )))
}

// ---------------------------------------------------------------------------
// D.1 `granted_activated` fragment lowering
// ---------------------------------------------------------------------------

fn parse_single_color_mana_outputs(raw: &Value) -> LoweringResult<Option<Vec<ManaColor>>> {
    let Some(items) = raw.as_array() else {
        return Err(LoweringError::native(
            "granted_activated.fixed_mana_outputs must be an array",
        ));
    };
    if items.is_empty() {
        return Ok(None);
    }
    let mut colors = Vec::with_capacity(items.len());
    for (idx, item) in items.iter().enumerate() {
        let Some(entry) = item.as_object() else {
            return Ok(None);
        };
        if entry.len() != 1 {
            return Ok(None);
        }
        let Some((sym, count_val)) = entry.iter().next() else {
            return Ok(None);
        };
        if count_val.as_u64() != Some(1) {
            return Ok(None);
        }
        let color = mana_color_from_symbol(sym).ok_or_else(|| {
            LoweringError::native(format!(
                "unsupported granted_activated.fixed_mana_outputs[{idx}] color {sym:?}"
            ))
        })?;
        if !colors.contains(&color) {
            colors.push(color);
        }
    }
    Ok(Some(colors))
}

fn has_non_trivial_activation_extension(obj: &Map<String, Value>) -> bool {
    let is_present_non_null = |key: &str| obj.get(key).is_some_and(|v| !v.is_null());
    let has_nonempty_choices = obj
        .get("choices")
        .and_then(Value::as_array)
        .is_some_and(|arr| !arr.is_empty());
    let has_true_flag = |key: &str| obj.get(key).and_then(Value::as_bool) == Some(true);

    has_nonempty_choices
        || has_true_flag("sacrifice_source")
        || has_true_flag("untap_source")
        || is_present_non_null("life_payment")
        || is_present_non_null("mana_spend_restriction")
        || is_present_non_null("crew_threshold")
}

/// Lowers a `granted_activated` (or `tap_activated`) fragment value onto existing
/// `GrantedAbility::ActivatedManaTap` or `GrantedAbility::TapActivated` variants.
///
/// Accepts corpus `schema_version` 1..=4 (v4 shares v2's exact key set with
/// `mana_spend_restriction` and therefore stays on `TapActivated`).
/// Fails closed on unsupported payment/extension keys (`activation_grantor`,
/// `announced_x_symbols`, `granting_attachment_payment`, `grant_incarnation`,
/// `loyalty_delta`, `source_counter_removal_cost`) and unknown keys.
pub fn lower_granted_activated_fragment(val: &Value) -> LoweringResult<GrantedAbility> {
    let obj = val
        .as_object()
        .ok_or_else(|| LoweringError::native("granted tap ability fragment must be an object"))?;

    for bad_key in UNSUPPORTED_GRANTED_ACTIVATED_KEYS {
        if obj.contains_key(*bad_key) {
            return Err(LoweringError::native(format!(
                "unsupported granted_activated extension key {bad_key:?}"
            )));
        }
    }

    // Legacy explicit label/display_text shape.
    if let Some(raw_label) = obj.get("label").or_else(|| obj.get("display_text")) {
        let label = exact_str(raw_label, "granted_activated.label")?;
        let ability = GrantedAbility::TapActivated {
            label: label.trim().to_string(),
        };
        ability
            .validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(ability);
    }

    // Reject unknown keys on the structured corpus shape.
    for key in obj.keys() {
        if !GRANTED_ACTIVATED_ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(LoweringError::native(format!(
                "granted_activated has unexpected key {key:?}"
            )));
        }
    }

    let version = exact_u64(
        obj.get("schema_version").unwrap_or(&Value::Null),
        "granted_activated.schema_version",
    )?;
    if !(1..=4).contains(&version) {
        return Err(LoweringError::native(format!(
            "unsupported granted_activated schema_version {version}"
        )));
    }

    let _ability_id = exact_nonempty_str(
        obj.get("ability_id").unwrap_or(&Value::Null),
        "granted_activated.ability_id",
    )?;
    let _semantic_key = exact_nonempty_str(
        obj.get("semantic_key").unwrap_or(&Value::Null),
        "granted_activated.semantic_key",
    )?;
    let cost_text = exact_nonempty_str(
        obj.get("cost_text").unwrap_or(&Value::Null),
        "granted_activated.cost_text",
    )?;
    let effect_text = exact_nonempty_str(
        obj.get("effect_text").unwrap_or(&Value::Null),
        "granted_activated.effect_text",
    )?;

    let mana_ability = exact_bool(
        obj.get("mana_ability").unwrap_or(&Value::Null),
        "granted_activated.mana_ability",
    )?;
    let tap_source = exact_bool(
        obj.get("tap_source").unwrap_or(&Value::Null),
        "granted_activated.tap_source",
    )?;

    let ability = if mana_ability
        && tap_source
        && !has_non_trivial_activation_extension(obj)
        && obj.contains_key("fixed_mana_outputs")
    {
        if let Some(colors) = parse_single_color_mana_outputs(&obj["fixed_mana_outputs"])? {
            GrantedAbility::ActivatedManaTap { colors }
        } else {
            GrantedAbility::TapActivated {
                label: format!("{}: {}", cost_text.trim(), effect_text.trim()),
            }
        }
    } else {
        GrantedAbility::TapActivated {
            label: format!("{}: {}", cost_text.trim(), effect_text.trim()),
        }
    };

    ability
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(ability)
}

// ---------------------------------------------------------------------------
// D.2 Activation catalog identity check for `ability:granted:{face_id}:*`
// ---------------------------------------------------------------------------

/// Returns `true` when `raw_catalog` is structurally bound to a granted ability
/// on the current face under schema-v6+:
/// - `ability.ability_id` starts with `ability:granted:{face_id}:`
/// - `raw_catalog["builtin_semantic_key"] == Some(ability.key)`
/// - `raw_catalog["ability_id"]` matches `ab<digits>`
pub fn is_bound_granted_activation_catalog(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw_catalog: &Value,
) -> bool {
    if ctx.schema_version < 6 {
        return false;
    }
    let Some(face) = ctx.face else {
        return false;
    };
    if !ctx.is_current_face(ability)
        || !ability
            .ability_id
            .starts_with(&format!("ability:granted:{}:", face.face_id))
    {
        return false;
    }
    let builtin_key = raw_catalog
        .get("builtin_semantic_key")
        .and_then(Value::as_str);
    if builtin_key != Some(ability.key.as_str()) {
        return false;
    }
    raw_catalog
        .get("ability_id")
        .and_then(Value::as_str)
        .and_then(|s| s.strip_prefix("ab"))
        .is_some_and(|digits| !digits.is_empty() && digits.bytes().all(|b| b.is_ascii_digit()))
}

// ---------------------------------------------------------------------------
// E. `granted_triggered` fragment lowering
// ---------------------------------------------------------------------------

/// Lowers a Phase 1 `granted_triggered` fragment value into `GrantedAbility::Triggered`.
///
/// Enforces exact keys `["ability_id", "event", "label", "schema_version", "semantic_key"]`
/// so extensions like `granting_attachment_payment` fail closed.
pub fn lower_granted_triggered_fragment(val: &Value) -> LoweringResult<GrantedAbility> {
    if val["schema_version"].as_u64() == Some(3)
        && val["event"].as_str() == Some("creature.attacks")
        && val["granting_attachment_payment"] == serde_json::json!({"kind":"sacrifice"})
    {
        return Err(LoweringError::native(
            "granted attack sacrifice requires a bound granting attachment incarnation",
        ));
    }
    let obj = has_exact_keys(val, GRANTED_TRIGGERED_EXACT_KEYS, "granted_triggered")?;
    let version = exact_u64(&obj["schema_version"], "granted_triggered.schema_version")?;
    if version < 1 {
        return Err(LoweringError::native(format!(
            "unsupported granted_triggered schema_version {version}"
        )));
    }
    let ability_id = exact_nonempty_str(&obj["ability_id"], "granted_triggered.ability_id")?;
    let event = exact_nonempty_str(&obj["event"], "granted_triggered.event")?;
    let label = exact_nonempty_str(&obj["label"], "granted_triggered.label")?;
    let semantic_key = exact_nonempty_str(&obj["semantic_key"], "granted_triggered.semantic_key")?;

    if ability_id != ability_id.trim()
        || event != event.trim()
        || label != label.trim()
        || semantic_key != semantic_key.trim()
    {
        return Err(LoweringError::native(
            "granted_triggered string fields must be canonically trimmed",
        ));
    }
    if !ability_id.starts_with("trigger:") {
        return Err(LoweringError::native(format!(
            "granted_triggered.ability_id {ability_id:?} must start with \"trigger:\""
        )));
    }

    let ability = GrantedAbility::Triggered {
        ability_id: ability_id.to_string(),
        event: event.to_string(),
        label: label.to_string(),
        body: None,
    };
    ability
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(ability)
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_ctx<'a>(
        record: &'a CardRecord,
        program: &'a CardProgram,
        schema_version: u16,
    ) -> LoweringContext<'a> {
        LoweringContext::new(record, program, schema_version)
    }

    fn bestow_ability() -> AbilityIR {
        AbilityIR {
            key: "leafcrown:static:front:n1".into(),
            ability_id: "static:front:n1".into(),
            face_id: Some("front".into()),
            event: "cast.cost".into(),
            active_zone: "hand".into(),
            handlers: vec![json!({
                "handler_id": "casting.bestow.fixed-mana.v1",
                "schema_version": 1,
                "event": "cast.cost",
                "bestow": {
                    "ability_id": "ab1",
                    "cost_text": "{3}{G}",
                    "mana_cost": { "GENERIC": 3, "G": 1 },
                    "schema_version": 1
                }
            })],
            ..Default::default()
        }
    }

    fn single_face_program(
        oracle_id: &str,
        type_line: &str,
        abilities: Vec<AbilityIR>,
    ) -> (CardRecord, CardProgram) {
        let record = CardRecord {
            oracle_id: oracle_id.into(),
            name: "Test Card".into(),
            type_line: type_line.into(),
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: oracle_id.into(),
            faces: vec![FaceIR {
                face_id: "front".into(),
                name: "Test Card".into(),
                type_line: type_line.into(),
                ..Default::default()
            }],
            abilities,
            ..Default::default()
        };
        (record, program)
    }

    #[test]
    fn manifest_trigger_does_not_authorize_an_attached_grant() {
        let entry = AbilityIR {
            ability_id: "trigger:front:n1".into(),
            face_id: Some("front".into()),
            event: "permanent.enter.self".into(),
            active_zone: "battlefield".into(),
            effects: vec![json!({
                "op": "manifest_card", "mode": "top", "player": "$controller",
                "manifest_aura_version": 1
            })],
            ..Default::default()
        };
        let (record, program) = single_face_program("form", "Enchantment", vec![entry]);
        let ctx = make_ctx(&record, &program, 6);
        assert!(!is_manifest_aura_source(&ctx));
        assert!(!is_attached_or_bestow_source(&ctx).unwrap());
        let (record, program) = single_face_program("aura", "Enchantment — Aura", vec![]);
        assert!(is_attached_or_bestow_source(&make_ctx(&record, &program, 6)).unwrap());
    }

    #[test]
    fn bestow_source_accepted_on_v6_and_rejected_on_v5_and_plain_creature() {
        let (record, program) = single_face_program(
            "leafcrown",
            "Enchantment Creature — Nymph Dryad",
            vec![bestow_ability()],
        );
        let ctx_v6 = make_ctx(&record, &program, 6);
        assert!(is_bestow_source(&ctx_v6));
        assert!(is_attached_or_bestow_source(&ctx_v6).unwrap());

        let ctx_v5 = make_ctx(&record, &program, 5);
        assert!(!is_bestow_source(&ctx_v5));
        assert!(!is_attached_or_bestow_source(&ctx_v5).unwrap());

        let (plain_rec, plain_prog) = single_face_program("grizzly", "Creature — Bear", vec![]);
        let plain_ctx = make_ctx(&plain_rec, &plain_prog, 6);
        assert!(!is_bestow_source(&plain_ctx));
        assert!(!is_attached_or_bestow_source(&plain_ctx).unwrap());
    }

    #[test]
    fn role_synthetic_abilities_classified_and_rejected_fail_closed() {
        let role_static = AbilityIR {
            ability_id: "static:front:n2:role:1".into(),
            ..Default::default()
        };
        let role_trigger = AbilityIR {
            ability_id: "trigger:front:n2:granted:token:2".into(),
            ..Default::default()
        };
        let ordinary = AbilityIR {
            ability_id: "static:front:n1".into(),
            ..Default::default()
        };

        assert_eq!(
            classify_role_synthetic_ability_id(&role_static.ability_id),
            Some(RoleSyntheticKind::RoleStatic)
        );
        assert_eq!(
            classify_role_synthetic_ability_id(&role_trigger.ability_id),
            Some(RoleSyntheticKind::RoleGrantedTokenTrigger)
        );
        assert_eq!(
            classify_role_synthetic_ability_id(&ordinary.ability_id),
            None
        );

        assert!(reject_role_token_host_ability(&role_static).is_err());
        assert!(reject_role_token_host_ability(&role_trigger).is_err());
        assert!(reject_role_token_host_ability(&ordinary).is_ok());

        // Role host with a synthetic :role: ability must not become an attached source.
        let (rec, prog) = single_face_program("witchs-mark", "Sorcery", vec![role_static]);
        let ctx = make_ctx(&rec, &prog, 6);
        assert!(!is_attached_or_bestow_source(&ctx).unwrap());
    }

    #[test]
    fn licid_abilities_fail_closed_preserving_upstream_status() {
        let upstream_ab = AbilityIR {
            ability_id: "ability:catalog:front:ab1".into(),
            trust_level: "untrusted".into(),
            requires_arbiter: true,
            ..Default::default()
        };
        let native_ab = AbilityIR {
            ability_id: "static:front:n2".into(),
            trust_level: "trusted".into(),
            requires_arbiter: false,
            ..Default::default()
        };
        let (rec, prog) = single_face_program(
            "quickening-licid",
            "Creature — Licid",
            vec![upstream_ab.clone(), native_ab.clone()],
        );
        let ctx = make_ctx(&rec, &prog, 6);
        assert!(is_licid_source(&ctx));

        let err_up = reject_licid_ability(&ctx, &upstream_ab).unwrap_err();
        assert!(err_up.upstream);
        let err_nat = reject_licid_ability(&ctx, &native_ab).unwrap_err();
        assert!(!err_nat.upstream);
    }

    #[test]
    fn granted_activated_lowers_cryptolith_jaheira_and_kotori_shapes() {
        let cryptolith = json!({
            "ability_id": "ability:granted:front:n1",
            "cost_text": "{T}",
            "effect_text": "Add one mana of any color.",
            "fixed_mana_outputs": [{"W": 1}, {"U": 1}, {"B": 1}, {"R": 1}, {"G": 1}],
            "mana": {},
            "mana_ability": true,
            "schema_version": 1,
            "semantic_key": "043f869d:ability:granted:front:n1",
            "sorcery_speed": false,
            "tap_source": true
        });
        assert_eq!(
            lower_granted_activated_fragment(&cryptolith).unwrap(),
            GrantedAbility::ActivatedManaTap {
                colors: vec![
                    ManaColor::White,
                    ManaColor::Blue,
                    ManaColor::Black,
                    ManaColor::Red,
                    ManaColor::Green,
                ]
            }
        );

        let jaheira = json!({
            "ability_id": "ability:granted:front:n1",
            "cost_text": "{T}",
            "effect_text": "Add {G}.",
            "fixed_mana_outputs": [{"G": 1}],
            "mana": {},
            "mana_ability": true,
            "schema_version": 1,
            "semantic_key": "jaheira:ability:granted:front:n1",
            "sorcery_speed": false,
            "tap_source": true
        });
        assert_eq!(
            lower_granted_activated_fragment(&jaheira).unwrap(),
            GrantedAbility::ActivatedManaTap {
                colors: vec![ManaColor::Green]
            }
        );

        let kotori = json!({
            "ability_id": "ability:granted:front:n1",
            "cost_text": "Crew 2",
            "crew_threshold": 2,
            "effect_text": "This Vehicle becomes an artifact creature until end of turn.",
            "fixed_mana_outputs": [],
            "mana": {},
            "mana_ability": false,
            "schema_version": 3,
            "semantic_key": "kotori:ability:granted:front:n1",
            "sorcery_speed": false,
            "tap_source": false
        });
        assert_eq!(
            lower_granted_activated_fragment(&kotori).unwrap(),
            GrantedAbility::TapActivated {
                label: "Crew 2: This Vehicle becomes an artifact creature until end of turn."
                    .into()
            }
        );

        // Legacy explicit label form stays supported.
        let legacy = json!({ "label": "{T}: Draw a card." });
        assert_eq!(
            lower_granted_activated_fragment(&legacy).unwrap(),
            GrantedAbility::TapActivated {
                label: "{T}: Draw a card.".into()
            }
        );
    }

    #[test]
    fn granted_activated_rejects_unsupported_payment_extensions() {
        for bad_key in UNSUPPORTED_GRANTED_ACTIVATED_KEYS {
            let mut val = json!({
                "ability_id": "ability:granted:front:n1",
                "cost_text": "{T}",
                "effect_text": "Do something.",
                "fixed_mana_outputs": [],
                "mana": {},
                "mana_ability": false,
                "schema_version": 1,
                "semantic_key": "x:ability:granted:front:n1",
                "sorcery_speed": false,
                "tap_source": true
            });
            val.as_object_mut()
                .unwrap()
                .insert((*bad_key).to_string(), json!(true));
            let err = lower_granted_activated_fragment(&val).unwrap_err();
            assert!(
                err.message.contains(bad_key),
                "expected error mentioning {bad_key}, got: {}",
                err.message
            );
        }
    }

    #[test]
    fn bound_granted_activation_catalog_requires_exact_semantic_key_and_ab_suffix() {
        let ab = AbilityIR {
            key: "043f869d:ability:granted:front:n1".into(),
            ability_id: "ability:granted:front:n1".into(),
            face_id: Some("front".into()),
            ..Default::default()
        };
        let (rec, prog) = single_face_program("043f869d", "Enchantment", vec![ab.clone()]);
        let ctx = make_ctx(&rec, &prog, 6);

        let good_catalog = json!({
            "ability_id": "ab1",
            "builtin_semantic_key": "043f869d:ability:granted:front:n1"
        });
        assert!(is_bound_granted_activation_catalog(
            &ctx,
            &ab,
            &good_catalog
        ));

        let wrong_key = json!({
            "ability_id": "ab1",
            "builtin_semantic_key": "other:ability:granted:front:n1"
        });
        assert!(!is_bound_granted_activation_catalog(&ctx, &ab, &wrong_key));

        let bad_suffix = json!({
            "ability_id": "not_ab",
            "builtin_semantic_key": "043f869d:ability:granted:front:n1"
        });
        assert!(!is_bound_granted_activation_catalog(&ctx, &ab, &bad_suffix));

        let ctx_v5 = make_ctx(&rec, &prog, 5);
        assert!(!is_bound_granted_activation_catalog(
            &ctx_v5,
            &ab,
            &good_catalog
        ));
    }

    #[test]
    fn granted_triggered_lowers_staggering_insight_and_rejects_sunfire_torch() {
        let staggering = json!({
            "ability_id": "trigger:front:n2:granted",
            "event": "damage.dealt.self",
            "label": "Whenever this creature deals combat damage to a player, draw a card.",
            "schema_version": 1,
            "semantic_key": "09071f5f-c9cb-43a9-b41d-faf6caf3beff:trigger:front:n2:granted"
        });
        assert_eq!(
            lower_granted_triggered_fragment(&staggering).unwrap(),
            GrantedAbility::Triggered {
                ability_id: "trigger:front:n2:granted".into(),
                event: "damage.dealt.self".into(),
                label: "Whenever this creature deals combat damage to a player, draw a card."
                    .into(),
                body: None,
            }
        );

        let sunfire_torch = json!({
            "ability_id": "trigger:front:n2:granted",
            "event": "damage.dealt.self",
            "granting_attachment_payment": { "cost": "{1}{R}" },
            "label": "Whenever...",
            "schema_version": 1,
            "semantic_key": "sunfire:trigger:front:n2:granted"
        });
        assert!(lower_granted_triggered_fragment(&sunfire_torch).is_err());
        let mut attachment_sacrifice = sunfire_torch;
        attachment_sacrifice["event"] = json!("creature.attacks");
        attachment_sacrifice["schema_version"] = json!(3);
        attachment_sacrifice["granting_attachment_payment"] = json!({"kind":"sacrifice"});
        assert!(lower_granted_triggered_fragment(&attachment_sacrifice).unwrap_err().to_string()
            .contains("bound granting attachment incarnation"));
        attachment_sacrifice["granting_attachment_payment"]["kind"] = json!("discard");
        assert!(lower_granted_triggered_fragment(&attachment_sacrifice).unwrap_err().to_string()
            .contains("unexpected key"));

        let non_trigger_id = json!({
            "ability_id": "static:front:n2",
            "event": "damage.dealt.self",
            "label": "Whenever...",
            "schema_version": 1,
            "semantic_key": "bad:static:front:n2"
        });
        assert!(lower_granted_triggered_fragment(&non_trigger_id).is_err());
    }

    #[test]
    fn granted_activated_v4_with_spend_restriction_stays_tap_activated() {
        let clement = json!({
            "ability_id": "ability:granted:front:n3",
            "choices": [],
            "cost_text": "{T}",
            "effect_text": "Add {G} or {U}. Spend this mana only to cast a creature spell.",
            "fixed_mana_outputs": [{"G": 1}, {"U": 1}],
            "life_payment": 0,
            "mana": {},
            "mana_ability": true,
            "mana_spend_restriction": "creature_spell_only",
            "sacrifice_source": false,
            "schema_version": 4,
            "semantic_key": "57ce5ebd-cfac-4bb9-b010-04d0c285be27:ability:granted:front:n3",
            "sorcery_speed": false,
            "tap_source": true,
            "untap_source": false
        });
        assert_eq!(
            lower_granted_activated_fragment(&clement).unwrap(),
            GrantedAbility::TapActivated {
                label: "{T}: Add {G} or {U}. Spend this mana only to cast a creature spell.".into()
            }
        );

        let sorcerer_class = json!({
            "ability_id": "ability:granted:front:n4",
            "choices": [],
            "cost_text": "{T}",
            "effect_text": "Add {U} or {R}. Spend this mana only to cast an instant or sorcery spell or to gain a Class level.",
            "fixed_mana_outputs": [{"U": 1}, {"R": 1}],
            "life_payment": 0,
            "mana": {},
            "mana_ability": true,
            "mana_spend_restriction": "mana-restriction-v1|class_level.any=*|spell.types_any=instant,sorcery",
            "sacrifice_source": false,
            "schema_version": 4,
            "semantic_key": "19ba0f2d-4de3-49a0-be7d-da0aa220cd8a:ability:granted:front:n4",
            "sorcery_speed": false,
            "tap_source": true,
            "untap_source": false
        });
        assert!(matches!(
            lower_granted_activated_fragment(&sorcerer_class).unwrap(),
            GrantedAbility::TapActivated { .. }
        ));

        let unknown_v = json!({
            "ability_id": "ability:granted:front:n1",
            "cost_text": "{T}",
            "effect_text": "Do something.",
            "fixed_mana_outputs": [],
            "mana": {},
            "mana_ability": false,
            "schema_version": 99,
            "semantic_key": "x:ability:granted:front:n1",
            "sorcery_speed": false,
            "tap_source": true
        });
        assert!(lower_granted_activated_fragment(&unknown_v).is_err());
    }

    #[test]
    fn granted_activated_rejects_v7_x_symbols_and_v10_activation_grantor() {
        let lavaclaw = json!({
            "ability_id": "ability:granted:front:n3",
            "announced_x_symbols": 1,
            "cost_text": "{X}",
            "effect_text": "This creature gets +X/+0 until end of turn.",
            "fixed_mana_outputs": [],
            "mana": {},
            "mana_ability": false,
            "schema_version": 7,
            "semantic_key": "340de307-982a-4b26-9dc0-99113dc766cd:ability:granted:front:n3",
            "sorcery_speed": false,
            "tap_source": false
        });
        let err_x = lower_granted_activated_fragment(&lavaclaw).unwrap_err();
        assert!(err_x.message.contains("announced_x_symbols"));

        let martyrdom = json!({
            "ability_id": "ability:granted:front:n1",
            "activation_grantor": "$controller",
            "cost_text": "{0}",
            "effect_text": "The next 1 damage that would be dealt to target creature, planeswalker, or player this turn is dealt to this creature instead.",
            "fixed_mana_outputs": [],
            "mana": {},
            "mana_ability": false,
            "schema_version": 10,
            "semantic_key": "f6a6da20-52c8-4921-9884-29d3a3051b0d:ability:granted:front:n1",
            "sorcery_speed": false,
            "tap_source": false
        });
        let err_g = lower_granted_activated_fragment(&martyrdom).unwrap_err();
        assert!(err_g.message.contains("activation_grantor"));
    }

    #[test]
    fn granted_triggered_accepts_v4_and_v5_exact_key_shapes() {
        let dionus = json!({
            "ability_id": "trigger:front:n1:granted",
            "event": "permanent.tap",
            "label": "Whenever this creature becomes tapped during your turn, untap it and put a +1/+1 counter on it. This ability triggers only once each turn.",
            "schema_version": 4,
            "semantic_key": "dionus:trigger:front:n1:granted"
        });
        assert_eq!(
            lower_granted_triggered_fragment(&dionus).unwrap(),
            GrantedAbility::Triggered {
                ability_id: "trigger:front:n1:granted".into(),
                event: "permanent.tap".into(),
                label: "Whenever this creature becomes tapped during your turn, untap it and put a +1/+1 counter on it. This ability triggers only once each turn.".into(),
                body: None,
            }
        );

        let animal_friend = json!({
            "ability_id": "trigger:front:n2:granted",
            "event": "creature.attacks",
            "label": "Whenever this creature attacks, create a 1/1 green Squirrel creature token. Put a +1/+1 counter on that token for each Aura and Equipment attached to this creature other than Animal Friend.",
            "schema_version": 5,
            "semantic_key": "animal-friend:trigger:front:n2:granted"
        });
        assert!(matches!(
            lower_granted_triggered_fragment(&animal_friend).unwrap(),
            GrantedAbility::Triggered { .. }
        ));
    }

    #[test]
    fn bestow_handler_rejects_variable_mana_bestow_v2() {
        let nyxborn_hydra = json!({
            "handler_id": "casting.bestow.variable-mana.v1",
            "schema_version": 2,
            "event": "cast.cost",
            "requires_complete_card_program": true,
            "bestow": {
                "ability_id": "ab1",
                "cost_text": "{X}{G}{G}",
                "mana_cost": { "GENERIC": 0, "G": 2 },
                "schema_version": 2,
                "x_symbols": 1
            }
        });
        assert!(!is_bestow_handler(&nyxborn_hydra));
    }
}
