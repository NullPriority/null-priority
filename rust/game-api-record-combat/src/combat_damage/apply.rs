//! Write-side draft projection, runtime support gating, privacy-checked
//! draft application, read-only native `State` parity checks (including
//! commander damage tracking), and cold-reopen round-trip verification for the
//! 12 `combat_damage` continuation fields.
//!
//! All checks run before mutating `draft` or `state` (rollback-on-error).
//! Missing `rules-runtime` core features fail closed with `io::ErrorKind::Unsupported`
//! rather than building a parallel game state model.

#[allow(unused_imports)] use _np_rules_native::game::state::{StateExt, StatePureExt};
use std::collections::{BTreeMap, BTreeSet};
use std::io;

use _np_rules_native::game::artifacts::Catalog;
use _np_rules_native::game::combat::{
    damage_stage_facts, in_first_strike_step, public_damage_step,
};
use _np_rules_native::game::state::{CommanderDesignationId, PhysicalCardId, State};
use serde_json::{Map, Value};

use crate::attack::read::copy_raw_object_to_value_map;
use null_priority_record_codec::native_record::admission::is_json_null;
use null_priority_record_codec::{malformed, unsupported};
use null_priority_record_codec::{CheckpointDraft, VerifiedCheckpoint};

use super::read::{
    CombatDamageContinuationInput, ContinuousObjectIdentityWire, VerifiedBlockingRequirement,
    read_combat_damage_continuation, validate_damage_privacy, validate_damage_step_invariants,
};

fn is_stock_cd_sequence_id(seq_id: &str) -> bool {
    let Some(digits) = seq_id.strip_prefix("CD") else {
        return false;
    };
    !digits.is_empty()
        && digits.bytes().all(|b| b.is_ascii_digit())
        && !(digits.len() > 1 && digits.starts_with('0'))
        && digits.parse::<u64>().is_ok_and(|n| n > 0)
}

fn expected_native_damage_step(input: &CombatDamageContinuationInput) -> io::Result<(u8, bool)> {
    if !input.damage_step_initialized {
        return Ok((0, false));
    }
    match (input.damage_step_index, input.first_strike_step) {
        (0, false) => Ok((1, false)),
        (0, true) => Ok((1, true)),
        (1, true) => Ok((2, false)),
        _ => Err(malformed("state.combat")),
    }
}

/// Reject fields that lack a direct `rules-runtime::game::combat` owner.
pub fn check_runtime_support(input: &CombatDamageContinuationInput) -> io::Result<()> {
    if !input.no_combat_damage_attackers.is_empty() {
        return Err(unsupported("state.combat.no_combat_damage_attackers"));
    }
    if !input.blocking_requirements.is_empty() {
        return Err(unsupported("state.combat.blocking_requirements"));
    }
    if !input.attack_bands.is_empty() {
        return Err(unsupported("state.combat.attack_bands"));
    }
    if !input.attack_requirements.is_empty() {
        return Err(unsupported("state.combat.attack_requirements"));
    }
    if !input.required_attacker_identities.is_empty() {
        return Err(unsupported("state.combat.required_attacker_identities"));
    }
    if !input.required_attackers.is_empty() {
        return Err(unsupported("state.combat.required_attackers"));
    }
    if let Some(seq_id) = input.damage_sequence_id.as_deref()
        && !is_stock_cd_sequence_id(seq_id)
    {
        return Err(unsupported("state.combat.damage_sequence_id"));
    }
    if !input.damage_assignments.is_empty() {
        return Err(unsupported("state.combat.damage_assignments"));
    }
    Ok(())
}

/// Validate `input` against the live `rules-runtime` combat damage step state.
///
/// Missing core features return `io::ErrorKind::Unsupported` without mutating
/// `state`.
pub fn apply_combat_damage_continuation(
    input: &CombatDamageContinuationInput,
    catalog: &Catalog,
    state: &mut State,
) -> io::Result<()> {
    let _ = catalog;
    validate_damage_step_invariants(input)?;
    check_runtime_support(input)?;

    let (expected_step, expected_first_strike) = expected_native_damage_step(input)?;
    let (live_step, live_first_strike) = public_damage_step(state);
    debug_assert_eq!(live_first_strike, in_first_strike_step(state));
    if live_step != expected_step || live_first_strike != expected_first_strike {
        return Err(malformed("state.combat"));
    }
    Ok(())
}

/// Read-only parity check comparing live `damage_stage_facts(state)` and
/// `Player::commander_damage` totals against expected values.
pub fn verify_combat_damage_state_parity(
    state: &State,
    input: &CombatDamageContinuationInput,
    expected_commander_damage: &BTreeMap<String, BTreeMap<u64, u32>>,
) -> io::Result<()> {
    let (expected_step, expected_first_strike) = expected_native_damage_step(input)?;
    let (live_step, live_first_strike) = public_damage_step(state);
    if live_step != expected_step || live_first_strike != expected_first_strike {
        return Err(malformed("state.combat"));
    }
    if let Some(stage) = damage_stage_facts(state)
        && (stage.index != expected_step || stage.first_strike != expected_first_strike)
    {
        return Err(malformed("state.combat.damage_step_index"));
    }

    for player in state.players() {
        let actual: BTreeMap<u64, u32> = player
            .commander_damage
            .iter()
            .map(|(CommanderDesignationId(PhysicalCardId(id)), &amount)| (*id, amount))
            .collect();
        let expected = expected_commander_damage
            .get(&player.label)
            .cloned()
            .unwrap_or_default();
        if actual != expected {
            return Err(malformed(&format!(
                "state.players.{}.commander_damage",
                player.label
            )));
        }
    }
    Ok(())
}

/// Project all 12 `combat_damage` fields onto `draft.combat`, enforcing face-down
/// privacy rules before mutating `draft`.
pub fn apply_validated_damage_to_draft(
    input: &CombatDamageContinuationInput,
    concealed_objects: &BTreeSet<String>,
    draft: &mut CheckpointDraft<'_>,
) -> io::Result<()> {
    validate_damage_privacy(input, concealed_objects)?;
    apply_to_draft(input, draft)
}

/// Project all 12 `combat_damage` fields onto `draft.combat`, omitting empty
/// optional fields to match `CombatState.to_dict()`.
///
/// Validates all invariants and existing `draft.combat` JSON before mutating
/// `draft` so any error leaves `draft` unchanged.
pub fn apply_to_draft(
    input: &CombatDamageContinuationInput,
    draft: &mut CheckpointDraft<'_>,
) -> io::Result<()> {
    validate_damage_step_invariants(input)?;

    let existing_combat = draft.state_member("combat");
    let mut obj = match existing_combat {
        None => Map::new(),
        Some(raw) if is_json_null(raw) => {
            if input == &CombatDamageContinuationInput::default() {
                return Ok(());
            }
            Map::new()
        }
        Some(raw) => copy_raw_object_to_value_map(raw, "state.combat")?,
    };

    if existing_combat.is_none() && input == &CombatDamageContinuationInput::default() {
        return Ok(());
    }

    let mut damage_rows = Vec::with_capacity(input.damage_assignments.len());
    for (idx, row) in input.damage_assignments.iter().enumerate() {
        let mut row_map = Map::new();
        for (key, raw_val) in &row.entries {
            let value: Value = serde_json::from_str(raw_val)
                .map_err(|_| malformed(&format!("state.combat.damage_assignments[{idx}].{key}")))?;
            row_map.insert(key.clone(), value);
        }
        damage_rows.push(Value::Object(row_map));
    }
    obj.insert("damage_assignments".to_owned(), Value::Array(damage_rows));

    match &input.damage_sequence_id {
        Some(seq_id) => {
            obj.insert(
                "damage_sequence_id".to_owned(),
                Value::String(seq_id.clone()),
            );
        }
        None => {
            obj.remove("damage_sequence_id");
        }
    }

    obj.insert(
        "damage_step_index".to_owned(),
        Value::from(input.damage_step_index),
    );
    obj.insert(
        "damage_step_initialized".to_owned(),
        Value::Bool(input.damage_step_initialized),
    );
    obj.insert(
        "first_strike_step".to_owned(),
        Value::Bool(input.first_strike_step),
    );
    obj.insert(
        "ordinary_second_damage_combatants".to_owned(),
        Value::Array(
            input
                .ordinary_second_damage_combatants
                .iter()
                .cloned()
                .map(Value::String)
                .collect(),
        ),
    );

    if input.no_combat_damage_attackers.is_empty() {
        obj.remove("no_combat_damage_attackers");
    } else {
        obj.insert(
            "no_combat_damage_attackers".to_owned(),
            Value::Array(
                input
                    .no_combat_damage_attackers
                    .iter()
                    .cloned()
                    .map(Value::String)
                    .collect(),
            ),
        );
    }

    if input.blocking_requirements.is_empty() {
        obj.remove("blocking_requirements");
    } else {
        obj.insert(
            "blocking_requirements".to_owned(),
            Value::Array(
                input
                    .blocking_requirements
                    .iter()
                    .map(blocking_requirement_to_value)
                    .collect(),
            ),
        );
    }

    if input.attack_bands.is_empty() {
        obj.remove("attack_bands");
    } else {
        obj.insert(
            "attack_bands".to_owned(),
            Value::Array(
                input
                    .attack_bands
                    .iter()
                    .map(|band| {
                        let members = band
                            .members
                            .iter()
                            .map(|member| {
                                let mut m = Map::new();
                                m.insert(
                                    "object_id".to_owned(),
                                    Value::String(member.object_id.clone()),
                                );
                                m.insert(
                                    "logical_object_id".to_owned(),
                                    Value::String(member.logical_object_id.clone()),
                                );
                                Value::Object(m)
                            })
                            .collect();
                        let mut b = Map::new();
                        b.insert("members".to_owned(), Value::Array(members));
                        Value::Object(b)
                    })
                    .collect(),
            ),
        );
    }

    if input.attack_requirements.is_empty() {
        obj.remove("attack_requirements");
    } else {
        obj.insert(
            "attack_requirements".to_owned(),
            Value::Array(
                input
                    .attack_requirements
                    .iter()
                    .map(identity_to_value)
                    .collect(),
            ),
        );
    }

    if input.required_attackers.is_empty() {
        obj.remove("required_attackers");
    } else {
        obj.insert(
            "required_attackers".to_owned(),
            Value::Array(
                input
                    .required_attackers
                    .iter()
                    .cloned()
                    .map(Value::String)
                    .collect(),
            ),
        );
    }

    if input.required_attacker_identities.is_empty() {
        obj.remove("required_attacker_identities");
    } else {
        obj.insert(
            "required_attacker_identities".to_owned(),
            Value::Array(
                input
                    .required_attacker_identities
                    .iter()
                    .cloned()
                    .map(Value::String)
                    .collect(),
            ),
        );
    }

    draft.set("combat", &Value::Object(obj))
}

/// Re-read a cold-reopened checkpoint and confirm all 12 `combat_damage` fields
/// match `input` exactly.
pub fn verify_combat_damage_round_trip(
    input: &CombatDamageContinuationInput,
    reopened: &VerifiedCheckpoint,
) -> io::Result<()> {
    let actual = read_combat_damage_continuation(reopened)?;
    if &actual != input {
        return Err(malformed("state.combat"));
    }
    Ok(())
}

fn identity_to_value(identity: &ContinuousObjectIdentityWire) -> Value {
    let mut map = Map::new();
    map.insert(
        "object_id".to_owned(),
        Value::String(identity.object_id.clone()),
    );
    map.insert(
        "logical_object_id".to_owned(),
        Value::String(identity.logical_object_id.clone()),
    );
    Value::Object(map)
}

fn blocking_requirement_to_value(req: &VerifiedBlockingRequirement) -> Value {
    let mut map = Map::new();
    map.insert("schema_version".to_owned(), Value::from(req.schema_version));
    map.insert(
        "requirement_id".to_owned(),
        Value::String(req.requirement_id.clone()),
    );
    map.insert("attacker".to_owned(), identity_to_value(&req.attacker));
    map.insert(
        "blocker".to_owned(),
        match &req.blocker {
            Some(blocker) => identity_to_value(blocker),
            None => Value::Null,
        },
    );
    Value::Object(map)
}
