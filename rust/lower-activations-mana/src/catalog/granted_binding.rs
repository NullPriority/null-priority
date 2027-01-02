//! Granted-ability catalog binding and outer envelope tests.
//!
//! Runtime matching is performed directly in `crate::catalog_matches` and
//! `super::extract_metadata`; these helpers pin the standalone contract
//! (absent-or-true `requires_complete_card_program`, exact `abN` + key binding).

use serde_json::{Map, Value, json};

use np_lowering_input::context::{LoweringContext, LoweringError, LoweringResult};
use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord, FaceIR};

const CATALOG_HANDLER_ID: &str = "activation.catalog.pinned.v1";
const REQUIRES_COMPLETE_KEY: &str = "requires_complete_card_program";
const ALLOWED_CATALOG_ENVELOPE_KEYS: &[&str] = &[
    "handler_id",
    "schema_version",
    "event",
    "ability",
    REQUIRES_COMPLETE_KEY,
];

fn is_canonical_ab_suffix(suffix: &str) -> bool {
    suffix
        .strip_prefix("ab")
        .is_some_and(|rest| !rest.is_empty() && rest.bytes().all(|b| b.is_ascii_digit()))
}

/// `#31`: Return `true` when a catalog entry with local `ability_id == "abN"` is
/// uniquely bound to the current face's `ability:granted:<face>:...` ability via
/// `builtin_semantic_key == ability.key`.
fn is_bound_granted_catalog_entry(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    suffix: &str,
    builtin_key: Option<&str>,
) -> bool {
    if ctx.schema_version < 6 {
        return false;
    }
    let Some(face) = ctx.face else {
        return false;
    };
    if !ctx.is_current_face(ability) || ability.key.is_empty() || !is_canonical_ab_suffix(suffix) {
        return false;
    }
    let granted_prefix = format!("ability:granted:{}:", face.face_id);
    ability.ability_id.starts_with(&granted_prefix)
        && ability.ability_id.len() > granted_prefix.len()
        && builtin_key == Some(ability.key.as_str())
}

/// `#39`: Validate the outer `activation.catalog.pinned.v1` envelope and report whether
/// it carries optional `"requires_complete_card_program": true`.
///
/// Fails closed on non-objects, unknown outer keys, `false`, or non-boolean values of
/// `requires_complete_card_program`.
fn catalog_envelope_allows_complete_program(catalog: &Value) -> LoweringResult<bool> {
    let map = catalog.as_object().ok_or_else(|| {
        LoweringError::native("activation catalog envelope must be a JSON object")
    })?;
    for key in map.keys() {
        if !ALLOWED_CATALOG_ENVELOPE_KEYS.contains(&key.as_str()) {
            return Err(LoweringError::native(format!(
                "activation catalog envelope retains unexpected outer field {key:?}"
            )));
        }
    }
    match map.get(REQUIRES_COMPLETE_KEY) {
        None => Ok(false),
        Some(Value::Bool(true)) => Ok(true),
        Some(_) => Err(LoweringError::native(
            "activation catalog requires_complete_card_program must be boolean true when present",
        )),
    }
}

/// `#39`: Build the expected outer `activation.catalog.pinned.v1` envelope, echoing
/// `"requires_complete_card_program": true` only when validated by
/// [`catalog_envelope_allows_complete_program`].
fn expected_catalog_envelope(
    catalog: &Value,
    expected_ability: Value,
) -> LoweringResult<Value> {
    let requires_complete = catalog_envelope_allows_complete_program(catalog)?;
    let mut envelope = Map::new();
    envelope.insert("handler_id".into(), json!(CATALOG_HANDLER_ID));
    envelope.insert("schema_version".into(), json!(1));
    envelope.insert("event".into(), json!("activate"));
    envelope.insert("ability".into(), expected_ability);
    if requires_complete {
        envelope.insert(REQUIRES_COMPLETE_KEY.into(), json!(true));
    }
    Ok(Value::Object(envelope))
}

fn test_record_and_program() -> (CardRecord, CardProgram, FaceIR) {
    let face = FaceIR {
        face_id: "front".to_string(),
        name: "Granted Test".to_string(),
        type_line: "Creature — Human".to_string(),
        ..FaceIR::default()
    };
    let record = CardRecord {
        oracle_id: "oracle-test-1".to_string(),
        name: "Granted Test".to_string(),
        layout: "normal".to_string(),
        type_line: "Creature — Human".to_string(),
        faces: vec![face.clone()],
        ..CardRecord::default()
    };
    let program = CardProgram {
        oracle_id: "oracle-test-1".to_string(),
        faces: vec![face.clone()],
        ..CardProgram::default()
    };
    (record, program, face)
}

fn granted_ability(cost_schema: Option<Value>, effects: Vec<Value>) -> AbilityIR {
    AbilityIR {
        key: "oracle-test-1:ability:granted:front:ab1:0".to_string(),
        ability_id: "ability:granted:front:ab1:0".to_string(),
        face_id: Some("front".to_string()),
        event: "activate".to_string(),
        active_zone: "battlefield".to_string(),
        effects,
        cost_schema,
        ..AbilityIR::default()
    }
}

// ---- #31: is_bound_granted_catalog_entry ----

#[test]
fn binds_granted_catalog_entry_only_on_exact_ab_n_and_key() {
    let (record, program, face) = test_record_and_program();
    let ctx = LoweringContext::new(&record, &program, 6).with_face(&face);
    let ability = granted_ability(None, vec![]);

    assert!(is_bound_granted_catalog_entry(
        &ctx,
        &ability,
        "ab1",
        Some(ability.key.as_str())
    ));
    assert!(is_bound_granted_catalog_entry(
        &ctx,
        &ability,
        "ab42",
        Some(ability.key.as_str())
    ));

    // Fail-closed rejections:
    assert!(!is_bound_granted_catalog_entry(
        &ctx,
        &ability,
        "ab1",
        Some("other:key")
    ));
    assert!(!is_bound_granted_catalog_entry(&ctx, &ability, "ab1", None));
    assert!(!is_bound_granted_catalog_entry(
        &ctx,
        &ability,
        "ab",
        Some(ability.key.as_str())
    ));
    assert!(!is_bound_granted_catalog_entry(
        &ctx,
        &ability,
        "ab1x",
        Some(ability.key.as_str())
    ));
    assert!(!is_bound_granted_catalog_entry(
        &ctx,
        &ability,
        "equip",
        Some(ability.key.as_str())
    ));

    let ctx_v5 = LoweringContext::new(&record, &program, 5).with_face(&face);
    assert!(!is_bound_granted_catalog_entry(
        &ctx_v5,
        &ability,
        "ab1",
        Some(ability.key.as_str())
    ));

    let mut wrong_face = ability.clone();
    wrong_face.face_id = Some("back".to_string());
    wrong_face.ability_id = "ability:granted:back:ab1:0".to_string();
    assert!(!is_bound_granted_catalog_entry(
        &ctx,
        &wrong_face,
        "ab1",
        Some(wrong_face.key.as_str())
    ));

    let mut non_granted = ability;
    non_granted.ability_id = "ability:ab2".to_string();
    assert!(!is_bound_granted_catalog_entry(
        &ctx,
        &non_granted,
        "ab1",
        Some(non_granted.key.as_str())
    ));
}

// ---- #39: catalog_envelope_allows_complete_program & expected_catalog_envelope ----

#[test]
fn admits_absent_or_true_requires_complete_card_program_and_rejects_others() {
    let base_ability = json!({"ability_id": "ab1"});
    let four_key = json!({
        "handler_id": CATALOG_HANDLER_ID,
        "schema_version": 1,
        "event": "activate",
        "ability": base_ability,
    });
    assert_eq!(
        catalog_envelope_allows_complete_program(&four_key),
        Ok(false)
    );
    assert_eq!(
        expected_catalog_envelope(&four_key, base_ability.clone()).unwrap(),
        four_key
    );

    let five_key_true = json!({
        "handler_id": CATALOG_HANDLER_ID,
        "schema_version": 1,
        "event": "activate",
        "ability": base_ability,
        "requires_complete_card_program": true,
    });
    assert_eq!(
        catalog_envelope_allows_complete_program(&five_key_true),
        Ok(true)
    );
    assert_eq!(
        expected_catalog_envelope(&five_key_true, base_ability.clone()).unwrap(),
        five_key_true
    );

    // Fail-closed rejections:
    for bad in [
        json!({
            "handler_id": CATALOG_HANDLER_ID,
            "schema_version": 1,
            "event": "activate",
            "ability": base_ability,
            "requires_complete_card_program": false,
        }),
        json!({
            "handler_id": CATALOG_HANDLER_ID,
            "schema_version": 1,
            "event": "activate",
            "ability": base_ability,
            "requires_complete_card_program": "true",
        }),
        json!({
            "handler_id": CATALOG_HANDLER_ID,
            "schema_version": 1,
            "event": "activate",
            "ability": base_ability,
            "requires_complete_card_program": 1,
        }),
        json!({
            "handler_id": CATALOG_HANDLER_ID,
            "schema_version": 1,
            "event": "activate",
            "ability": base_ability,
            "requires_complete_card_program": null,
        }),
        json!({
            "handler_id": CATALOG_HANDLER_ID,
            "schema_version": 1,
            "event": "activate",
            "ability": base_ability,
            "unexpected_key": true,
        }),
        json!([]),
    ] {
        assert!(
            catalog_envelope_allows_complete_program(&bad).is_err(),
            "expected rejection for {bad}"
        );
        assert!(
            expected_catalog_envelope(&bad, base_ability.clone()).is_err(),
            "expected rejection for {bad}"
        );
    }
}
