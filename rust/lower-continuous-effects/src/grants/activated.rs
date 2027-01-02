//! Strictly parsed granted triggered and activated ability fragments split from
//! `w7_inst_modifiers_pump`.

use serde_json::{Map, Value};

use np_lowering_input::context::{LoweringResult, err, req_field, str_field};

fn require_exact_keys(map: &Map<String, Value>, allowed: &[&str]) -> LoweringResult<()> {
    for key in map.keys() {
        if !allowed.contains(&key.as_str()) {
            return Err(err(format!("unexpected field `{key}`")));
        }
    }
    for key in allowed {
        if !map.contains_key(*key) {
            return Err(err(format!("missing required field `{key}`")));
        }
    }
    Ok(())
}

/// Strictly parsed `granted_triggered` ability fragment from `ability_fragments`.
///
/// Matches the exact corpus shape (`schema_version: 1`, 5 required fields).
/// Runtime lowering remains fail-closed until `Modifier` / `TimedModifier` and
/// `Operation::Modify*` carry `granted_abilities: Vec<GrantedAbility>`.
#[allow(dead_code)]
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct GrantedTriggeredFragment {
    pub ability_id: String,
    pub event: String,
    pub label: String,
    pub schema_version: u64,
    pub semantic_key: String,
}

/// Strictly parsed `granted_activated` ability fragment from `ability_fragments`.
///
/// Matches the exact corpus shapes across schema versions 1, 2, 7, and 10:
/// - v1 (base): `ability_id`, `cost_text`, `effect_text`, `fixed_mana_outputs`,
///   `mana`, `mana_ability`, `schema_version`, `semantic_key`, `sorcery_speed`,
///   `tap_source`
/// - v2: adds `choices`, `life_payment`, `mana_spend_restriction`,
///   `sacrifice_source`, `untap_source`
/// - v7: adds `announced_x_symbols`
/// - v10: adds `activation_grantor`
#[allow(dead_code)]
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct GrantedActivatedFragment {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub fixed_mana_outputs: Vec<Value>,
    pub mana: Map<String, Value>,
    pub mana_ability: bool,
    pub sorcery_speed: bool,
    pub tap_source: bool,
    pub untap_source: bool,
    pub sacrifice_source: bool,
    pub life_payment: u64,
    pub mana_spend_restriction: Option<String>,
    pub choices: Vec<Value>,
    pub announced_x_symbols: Option<u64>,
    pub activation_grantor: Option<String>,
    pub schema_version: u64,
    pub semantic_key: String,
}

#[allow(dead_code)]
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum GrantedAbilityFragment {
    Triggered(GrantedTriggeredFragment),
    Activated(GrantedActivatedFragment),
}

#[allow(dead_code)]
fn req_nonempty_str_field(map: &Map<String, Value>, key: &str) -> LoweringResult<String> {
    let raw = str_field(map, key)
        .ok_or_else(|| err(format!("granted ability fragment field `{key}` must be a string")))?;
    if raw.trim().is_empty() || raw != raw.trim() {
        return Err(err(format!(
            "granted ability fragment field `{key}` must be a trimmed non-empty string"
        )));
    }
    Ok(raw.to_string())
}

#[allow(dead_code)]
fn req_bool_field(map: &Map<String, Value>, key: &str) -> LoweringResult<bool> {
    req_field(map, key)?
        .as_bool()
        .ok_or_else(|| err(format!("granted ability fragment field `{key}` must be a boolean")))
}

#[allow(dead_code)]
fn parse_granted_triggered_fragment(val: &Map<String, Value>) -> LoweringResult<GrantedTriggeredFragment> {
    require_exact_keys(
        val,
        &["ability_id", "event", "label", "schema_version", "semantic_key"],
    )?;
    let schema_version = req_field(val, "schema_version")?
        .as_u64()
        .ok_or_else(|| err("granted_triggered `schema_version` must be an integer"))?;
    if schema_version != 1 {
        return Err(err(format!(
            "unsupported granted_triggered `schema_version`: {schema_version}"
        )));
    }
    Ok(GrantedTriggeredFragment {
        ability_id: req_nonempty_str_field(val, "ability_id")?,
        event: req_nonempty_str_field(val, "event")?,
        label: req_nonempty_str_field(val, "label")?,
        schema_version,
        semantic_key: req_nonempty_str_field(val, "semantic_key")?,
    })
}

#[allow(dead_code)]
fn parse_granted_activated_fragment(val: &Map<String, Value>) -> LoweringResult<GrantedActivatedFragment> {
    const ALLOWED_KEYS: &[&str] = &[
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
        "choices",
        "life_payment",
        "mana_spend_restriction",
        "sacrifice_source",
        "untap_source",
        "announced_x_symbols",
        "activation_grantor",
    ];
    for key in val.keys() {
        if !ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "unexpected granted_activated field `{key}`"
            )));
        }
    }
    let schema_version = req_field(val, "schema_version")?
        .as_u64()
        .ok_or_else(|| err("granted_activated `schema_version` must be an integer"))?;
    if !matches!(schema_version, 1 | 2 | 7 | 10) {
        return Err(err(format!(
            "unsupported granted_activated `schema_version`: {schema_version}"
        )));
    }
    let fixed_mana_outputs = req_field(val, "fixed_mana_outputs")?
        .as_array()
        .cloned()
        .ok_or_else(|| err("granted_activated `fixed_mana_outputs` must be an array"))?;
    let mana = req_field(val, "mana")?
        .as_object()
        .cloned()
        .ok_or_else(|| err("granted_activated `mana` must be an object"))?;
    let untap_source = match val.get("untap_source") {
        Some(v) => v
            .as_bool()
            .ok_or_else(|| err("granted_activated `untap_source` must be a boolean"))?,
        None => false,
    };
    let sacrifice_source = match val.get("sacrifice_source") {
        Some(v) => v
            .as_bool()
            .ok_or_else(|| err("granted_activated `sacrifice_source` must be a boolean"))?,
        None => false,
    };
    let life_payment = match val.get("life_payment") {
        Some(v) => v
            .as_u64()
            .ok_or_else(|| err("granted_activated `life_payment` must be a u64 integer"))?,
        None => 0,
    };
    let mana_spend_restriction = match val.get("mana_spend_restriction") {
        None | Some(Value::Null) => None,
        Some(Value::String(s)) if !s.trim().is_empty() && s == s.trim() => Some(s.clone()),
        Some(_) => {
            return Err(err(
                "granted_activated `mana_spend_restriction` must be null or a trimmed non-empty string",
            ));
        }
    };
    let choices = match val.get("choices") {
        Some(v) => v
            .as_array()
            .cloned()
            .ok_or_else(|| err("granted_activated `choices` must be an array"))?,
        None => Vec::new(),
    };
    let announced_x_symbols = match val.get("announced_x_symbols") {
        None | Some(Value::Null) => None,
        Some(v) => Some(
            v.as_u64()
                .ok_or_else(|| err("granted_activated `announced_x_symbols` must be a u64 integer"))?,
        ),
    };
    let activation_grantor = match val.get("activation_grantor") {
        None | Some(Value::Null) => None,
        Some(Value::String(s)) if !s.trim().is_empty() && s == s.trim() => Some(s.clone()),
        Some(_) => {
            return Err(err(
                "granted_activated `activation_grantor` must be null or a trimmed non-empty string",
            ));
        }
    };
    Ok(GrantedActivatedFragment {
        ability_id: req_nonempty_str_field(val, "ability_id")?,
        cost_text: req_nonempty_str_field(val, "cost_text")?,
        effect_text: req_nonempty_str_field(val, "effect_text")?,
        fixed_mana_outputs,
        mana,
        mana_ability: req_bool_field(val, "mana_ability")?,
        sorcery_speed: req_bool_field(val, "sorcery_speed")?,
        tap_source: req_bool_field(val, "tap_source")?,
        untap_source,
        sacrifice_source,
        life_payment,
        mana_spend_restriction,
        choices,
        announced_x_symbols,
        activation_grantor,
        schema_version,
        semantic_key: req_nonempty_str_field(val, "semantic_key")?,
    })
}

/// Strictly parse non-empty `ability_fragments` when every fragment is either
/// `granted_triggered` or `granted_activated`. Returns `Ok(None)` when any
/// fragment has a different `kind`, or when the array is empty.
#[allow(dead_code)]
pub fn parse_granted_ability_fragments(
    frags: &Value,
) -> LoweringResult<Option<Vec<GrantedAbilityFragment>>> {
    let arr = frags
        .as_array()
        .ok_or_else(|| err("source modifier `ability_fragments` must be an array"))?;
    if arr.is_empty() {
        return Ok(None);
    }
    let mut out = Vec::with_capacity(arr.len());
    for item in arr {
        let Some(obj) = item.as_object() else {
            return Ok(None);
        };
        if obj.len() != 2 {
            return Ok(None);
        }
        let kind = obj.get("kind").and_then(Value::as_str);
        let Some(val) = obj.get("value").and_then(Value::as_object) else {
            return Ok(None);
        };
        match kind {
            Some("granted_triggered") => {
                out.push(GrantedAbilityFragment::Triggered(
                    parse_granted_triggered_fragment(val)?,
                ));
            }
            Some("granted_activated") => {
                out.push(GrantedAbilityFragment::Activated(
                    parse_granted_activated_fragment(val)?,
                ));
            }
            _ => return Ok(None),
        }
    }
    Ok(Some(out))
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn parse_granted_ability_fragments_matches_exact_corpus_shapes_and_rejects_invalid() {
        // Strength of Will (`granted_triggered`, schema_version: 1)
        let trig_frags = json!([{
            "kind": "granted_triggered",
            "value": {
                "ability_id": "trigger:front:n1:granted",
                "event": "damage.received",
                "label": "Whenever this creature is dealt damage, put that many +1/+1 counters on it.",
                "schema_version": 1,
                "semantic_key": "0389b48a-e64c-44fb-8a41-fd571cba237c:trigger:front:n1:granted"
            }
        }]);
        let parsed = parse_granted_ability_fragments(&trig_frags)
            .unwrap()
            .expect("expected Some(Vec)");
        assert_eq!(parsed.len(), 1);
        match &parsed[0] {
            GrantedAbilityFragment::Triggered(t) => {
                assert_eq!(t.ability_id, "trigger:front:n1:granted");
                assert_eq!(t.event, "damage.received");
                assert_eq!(t.schema_version, 1);
            }
            other => panic!("expected Triggered, got {other:?}"),
        }

        // Divergent Growth (`granted_activated`, schema_version: 1, mana ability)
        let act_v1 = json!([{
            "kind": "granted_activated",
            "value": {
                "ability_id": "ability:granted:front:n1",
                "cost_text": "{T}",
                "effect_text": "Add one mana of any color.",
                "fixed_mana_outputs": [{"W": 1}, {"U": 1}, {"B": 1}, {"R": 1}, {"G": 1}],
                "mana": {},
                "mana_ability": true,
                "schema_version": 1,
                "semantic_key": "0123b162-0413-4022-acc0-e5bd061d3fb4:ability:granted:front:n1",
                "sorcery_speed": false,
                "tap_source": true
            }
        }]);
        let parsed_v1 = parse_granted_ability_fragments(&act_v1)
            .unwrap()
            .expect("expected Some(Vec)");
        match &parsed_v1[0] {
            GrantedAbilityFragment::Activated(a) => {
                assert!(a.mana_ability);
                assert!(a.tap_source);
                assert_eq!(a.fixed_mana_outputs.len(), 5);
                assert_eq!(a.schema_version, 1);
            }
            other => panic!("expected Activated, got {other:?}"),
        }

        // Scorn-Blade Berserker (`granted_activated`, schema_version: 2, sacrifice_source)
        let act_v2 = json!([{
            "kind": "granted_activated",
            "value": {
                "ability_id": "ability:granted:front:n2",
                "choices": [],
                "cost_text": "{1}, Sacrifice this creature",
                "effect_text": "Draw a card.",
                "fixed_mana_outputs": [],
                "life_payment": 0,
                "mana": {"GENERIC": 1},
                "mana_ability": false,
                "mana_spend_restriction": null,
                "sacrifice_source": true,
                "schema_version": 2,
                "semantic_key": "93107139-b743-4d62-b0ac-9997202e0562:ability:granted:front:n2",
                "sorcery_speed": false,
                "tap_source": false,
                "untap_source": false
            }
        }]);
        let parsed_v2 = parse_granted_ability_fragments(&act_v2)
            .unwrap()
            .expect("expected Some(Vec)");
        match &parsed_v2[0] {
            GrantedAbilityFragment::Activated(a) => {
                assert!(a.sacrifice_source);
                assert_eq!(a.life_payment, 0);
                assert_eq!(a.mana.get("GENERIC").and_then(Value::as_u64), Some(1));
                assert_eq!(a.schema_version, 2);
            }
            other => panic!("expected Activated, got {other:?}"),
        }

        // Lavaclaw Reaches (`granted_activated`, schema_version: 7, announced_x_symbols)
        let act_v7 = json!([{
            "kind": "granted_activated",
            "value": {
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
            }
        }]);
        let parsed_v7 = parse_granted_ability_fragments(&act_v7)
            .unwrap()
            .expect("expected Some(Vec)");
        match &parsed_v7[0] {
            GrantedAbilityFragment::Activated(a) => {
                assert_eq!(a.announced_x_symbols, Some(1));
                assert_eq!(a.schema_version, 7);
            }
            other => panic!("expected Activated, got {other:?}"),
        }

        // Martyrdom (`granted_activated`, schema_version: 10, activation_grantor)
        let act_v10 = json!([{
            "kind": "granted_activated",
            "value": {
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
            }
        }]);
        let parsed_v10 = parse_granted_ability_fragments(&act_v10)
            .unwrap()
            .expect("expected Some(Vec)");
        match &parsed_v10[0] {
            GrantedAbilityFragment::Activated(a) => {
                assert_eq!(a.activation_grantor.as_deref(), Some("$controller"));
                assert_eq!(a.schema_version, 10);
            }
            other => panic!("expected Activated, got {other:?}"),
        }

        // Empty array and non-granted kinds return Ok(None)
        assert_eq!(parse_granted_ability_fragments(&json!([])).unwrap(), None);
        assert_eq!(
            parse_granted_ability_fragments(&json!([{"kind": "protection", "value": {}}])).unwrap(),
            None
        );

        // Missing required fields / bad schema_version fail closed with Err
        assert!(
            parse_granted_ability_fragments(&json!([{
                "kind": "granted_triggered",
                "value": {}
            }]))
            .is_err()
        );
        assert!(
            parse_granted_ability_fragments(&json!([{
                "kind": "granted_activated",
                "value": {
                    "ability_id": "a",
                    "cost_text": "{T}",
                    "effect_text": "Draw a card.",
                    "fixed_mana_outputs": [],
                    "mana": {},
                    "mana_ability": false,
                    "schema_version": 99,
                    "semantic_key": "s",
                    "sorcery_speed": false,
                    "tap_source": true
                }
            }]))
            .is_err()
        );
    }

}
