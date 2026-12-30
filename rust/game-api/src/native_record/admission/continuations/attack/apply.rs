//! Write-side checkpoint projection, `rules-runtime` boundary enforcement,
//! inverse receipt verification, and cold-reopen round-trip checks for the 15
//! saved-game v3 `attack` continuation fields.
//!
//! All validations run before mutating `draft` so any error leaves `draft`
//! untouched (rollback-on-error). Core gaps not yet owned by `rules-runtime`
//! return `io::ErrorKind::Unsupported` explicitly from `apply_attack_continuation`.

use std::collections::{BTreeMap, BTreeSet};
use std::io;

use _quorune_rules_native::game::artifacts::Catalog;
use _quorune_rules_native::game::combat::{
    self, AttackAssignment, AttackDeclaration, AttackRecipient, CombatEvent,
};
use _quorune_rules_native::game::state::{ObjectRef, SeatId, State};
use serde_json::{Map, Value};

use crate::native_record::admission::read_unique_raw_map;
use crate::native_record_state::{malformed, unsupported};
use crate::{CheckpointDraft, VerifiedCheckpoint};

use super::read::{
    AttackContinuationInput, AttackTargetKind, CARDS_KEY, COMBAT_KEY, read_attack_continuation,
    validate_attack_read_invariants,
};

/// Apply `input` onto `draft`, restoring dropped or mutated `attack` fields
/// atomically (validates all invariants before mutating `draft`).
pub(crate) fn apply_to_draft(
    input: &AttackContinuationInput,
    draft: &mut CheckpointDraft<'_>,
) -> io::Result<()> {
    validate_attack_read_invariants(input)?;

    let updated_cards = build_updated_cards(input, draft)?;
    let combat_value = build_combat_value(input, draft)?;

    // All checks succeeded — commit mutations atomically to draft.
    match combat_value {
        None => draft.remove(COMBAT_KEY)?,
        Some(value) => draft.set(COMBAT_KEY, &value)?,
    }
    if let Some(cards) = updated_cards {
        draft.set(CARDS_KEY, &cards)?;
    }
    Ok(())
}

/// Validate `input` against `rules_runtime::game::combat` without constructing
/// a parallel combat state model. Returns `io::ErrorKind::Unsupported`
/// explicitly for every gap listed in `SPEC.md`:
/// - Battle / Planeswalker attack targets (`AttackRecipient` only has `Player`)
/// - `CardInstance.battle_protector`
/// - `CombatState.declared_player_attacks`
/// - `CombatState.detached_blocker_ids`
/// - `CombatState.last_attacks`
/// - Full `defending_players` differing from live attacked defenders, or
///   nonzero `blocker_cursor` not directly representable in `CombatState`.
pub(crate) fn apply_attack_continuation(
    input: &AttackContinuationInput,
    catalog: &Catalog,
    state: &State,
) -> io::Result<()> {
    validate_attack_apply_support(input)?;
    combat::validate_checkpoint(catalog, state).map_err(|_| malformed("state.combat"))?;
    Ok(())
}

/// Validate `input` invariants and explicitly reject `rules-runtime` gaps with
/// `io::ErrorKind::Unsupported` before touching live `State`.
pub(crate) fn validate_attack_apply_support(input: &AttackContinuationInput) -> io::Result<()> {
    validate_attack_read_invariants(input)?;

    if input.declared_player_attacks.is_some() {
        return Err(unsupported("state.combat.declared_player_attacks"));
    }
    if !input.last_attacks.is_empty() {
        return Err(unsupported("state.combat.last_attacks"));
    }
    for (card_id, mirror) in &input.card_combat_mirrors {
        if mirror.battle_protector.is_some() {
            return Err(unsupported(&format!("cards.{card_id}.battle_protector")));
        }
    }
    for (attacker, ctx) in &input.attack_target_context {
        match ctx.kind {
            AttackTargetKind::Player => {}
            AttackTargetKind::Battle | AttackTargetKind::Planeswalker => {
                return Err(unsupported(&format!(
                    "state.combat.attack_target_context.{attacker}.kind"
                )));
            }
        }
    }

    if let Some(participation) = &input.participation {
        // Neutral stock `CombatState` serializes `detached_blocker_ids: []`.
        if participation
            .detached_blocker_ids
            .as_ref()
            .is_some_and(|ids| !ids.is_empty())
        {
            return Err(unsupported("state.combat.detached_blocker_ids"));
        }
        if input.blocker_cursor != 0 {
            return Err(unsupported("state.combat.blocker_cursor"));
        }
        let attacked_targets: BTreeSet<&str> = participation
            .attackers
            .values()
            .map(String::as_str)
            .collect();
        let defending_set: BTreeSet<&str> = participation
            .defending_players
            .iter()
            .map(String::as_str)
            .collect();
        if !defending_set.is_empty() && defending_set != attacked_targets {
            return Err(unsupported("state.combat.defending_players"));
        }
    }

    Ok(())
}

/// Verify an inverse receipt from `CombatEvent::AttackersDeclared` against
/// declared `AttackAssignment` entries and live `ObjectRef` incarnations.
pub(crate) fn verify_attack_declaration_receipt(
    event: &CombatEvent,
    expected_assignments: &[AttackAssignment],
    expected_incarnations: &BTreeMap<ObjectRef, SeatId>,
) -> io::Result<()> {
    let CombatEvent::AttackersDeclared {
        attackers,
        declaration,
        ..
    } = event
    else {
        return Err(malformed("state.events.combat"));
    };
    if attackers != expected_assignments {
        return Err(malformed("state.events.combat.attackers"));
    }
    for assignment in attackers {
        match expected_incarnations.get(&assignment.attacker) {
            Some(seat) if *seat == assignment.defender => {}
            _ => return Err(malformed("state.events.combat.attackers.incarnation")),
        }
    }
    let Some(AttackDeclaration { members, .. }) = declaration else {
        return Err(malformed("state.events.combat.declaration"));
    };
    if members.len() != attackers.len() {
        return Err(malformed("state.events.combat.declaration.members"));
    }
    for (member, assignment) in members.iter().zip(attackers.iter()) {
        if member.facts.reference != assignment.attacker {
            return Err(malformed("state.events.combat.declaration.attacker"));
        }
        match member.recipient {
            AttackRecipient::Player(seat) => {
                if assignment.permanent.is_some() || seat != assignment.defender {
                    return Err(malformed("state.events.combat.declaration.recipient"));
                }
            }
            AttackRecipient::Object(object) => {
                if assignment.permanent != Some(object.permanent)
                    || object.defending_player != assignment.defender
                {
                    return Err(malformed("state.events.combat.declaration.recipient"));
                }
            }
        }
    }
    Ok(())
}

/// Re-decode all 15 `attack` fields from a cold-reopened checkpoint and confirm
/// exact parity with `expected`.
pub(crate) fn verify_attack_round_trip(
    expected: &AttackContinuationInput,
    reopened: &VerifiedCheckpoint,
) -> io::Result<()> {
    let actual = read_attack_continuation(reopened)?;
    if &actual != expected {
        return Err(malformed("attack"));
    }
    Ok(())
}

fn build_combat_value(
    input: &AttackContinuationInput,
    draft: &CheckpointDraft<'_>,
) -> io::Result<Option<Value>> {
    let Some(participation) = &input.participation else {
        return Ok(None);
    };

    let mut obj = match draft.state_member(COMBAT_KEY) {
        None => Map::new(),
        Some(raw) if raw.get().trim() == "null" => Map::new(),
        Some(raw) => {
            let existing = read_unique_raw_map(raw, "state.combat")?;
            let mut out = Map::new();
            for (k, v) in existing {
                let parsed: Value = serde_json::from_str(v.get())
                    .map_err(|_| malformed(&format!("state.combat.{k}")))?;
                out.insert(k, parsed);
            }
            out
        }
    };

    obj.insert(
        "attackers_declared".to_owned(),
        Value::Bool(participation.attackers_declared),
    );
    obj.insert(
        "blockers_declared".to_owned(),
        Value::Bool(participation.blockers_declared),
    );
    obj.insert(
        "had_attacking_creature".to_owned(),
        Value::Bool(input.had_attacking_creature),
    );
    obj.insert(
        "blocker_cursor".to_owned(),
        Value::from(input.blocker_cursor),
    );
    obj.insert(
        "defending_players".to_owned(),
        serde_json::to_value(&participation.defending_players)
            .map_err(|_| malformed("state.combat.defending_players"))?,
    );
    obj.insert(
        "attackers".to_owned(),
        serde_json::to_value(&participation.attackers)
            .map_err(|_| malformed("state.combat.attackers"))?,
    );
    obj.insert(
        "blockers".to_owned(),
        serde_json::to_value(&participation.blockers)
            .map_err(|_| malformed("state.combat.blockers"))?,
    );
    obj.insert(
        "attack_target_context".to_owned(),
        serde_json::to_value(&input.attack_target_context)
            .map_err(|_| malformed("state.combat.attack_target_context"))?,
    );

    match &participation.detached_blocker_ids {
        None => {
            obj.remove("detached_blocker_ids");
        }
        Some(ids) => {
            obj.insert(
                "detached_blocker_ids".to_owned(),
                serde_json::to_value(ids)
                    .map_err(|_| malformed("state.combat.detached_blocker_ids"))?,
            );
        }
    }

    match &input.declared_player_attacks {
        None => {
            obj.remove("declared_player_attacks");
        }
        Some(fact) => {
            obj.insert(
                "declared_player_attacks".to_owned(),
                serde_json::to_value(fact)
                    .map_err(|_| malformed("state.combat.declared_player_attacks"))?,
            );
        }
    }

    if input.last_attacks.is_empty() {
        obj.remove("last_attacks");
    } else {
        obj.insert(
            "last_attacks".to_owned(),
            serde_json::to_value(&input.last_attacks)
                .map_err(|_| malformed("state.combat.last_attacks"))?,
        );
    }

    Ok(Some(Value::Object(obj)))
}

fn build_updated_cards(
    input: &AttackContinuationInput,
    draft: &CheckpointDraft<'_>,
) -> io::Result<Option<BTreeMap<String, Value>>> {
    let Some(cards_raw) = draft.state_member(CARDS_KEY) else {
        if input.card_combat_mirrors.is_empty() {
            return Ok(None);
        }
        return Err(malformed("cards"));
    };
    let cards_map = read_unique_raw_map(cards_raw, "cards")?;

    for card_id in input.card_combat_mirrors.keys() {
        if !cards_map.contains_key(card_id) {
            return Err(malformed(&format!("cards.{card_id}")));
        }
    }

    let mut updated = BTreeMap::new();
    for (card_id, raw_card) in cards_map {
        let card_path = format!("cards.{card_id}");
        let raw_fields = read_unique_raw_map(raw_card.as_ref(), &card_path)?;
        let mut obj = Map::new();
        for (field, raw_val) in raw_fields {
            let value: Value = serde_json::from_str(raw_val.get())
                .map_err(|_| malformed(&format!("{card_path}.{field}")))?;
            obj.insert(field, value);
        }
        let mirror = input.card_combat_mirrors.get(&card_id);
        match mirror.and_then(|m| m.attacking.as_ref()) {
            None => {
                obj.remove("attacking");
            }
            Some(target) => {
                obj.insert("attacking".to_owned(), Value::String(target.clone()));
            }
        }
        match mirror.and_then(|m| m.blocking.as_ref()) {
            None => {
                obj.remove("blocking");
            }
            Some(attacker) => {
                obj.insert("blocking".to_owned(), Value::String(attacker.clone()));
            }
        }
        match mirror.and_then(|m| m.battle_protector.as_ref()) {
            None => {
                obj.remove("battle_protector");
            }
            Some(protector) => {
                obj.insert(
                    "battle_protector".to_owned(),
                    Value::String(protector.clone()),
                );
            }
        }
        updated.insert(card_id, Value::Object(obj));
    }
    Ok(Some(updated))
}
