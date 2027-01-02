//! Write-side checkpoint projection, `rules-runtime` boundary enforcement,
//! inverse receipt verification, goad state parity checks, and cold-reopen
//! round-trip checks for the `attack` continuation fields.
//!
//! All validations run before mutating `draft` so any error leaves `draft`
//! untouched (rollback-on-error). Core gaps not yet owned by `rules-runtime`
//! return `io::ErrorKind::Unsupported` explicitly from `apply_attack_continuation`.

#[allow(unused_imports)] use _np_rules_native::game::state::{StateExt, StateGoadExt, StatePureExt, StateGoadPureExt };
use std::collections::{BTreeMap, BTreeSet};
use std::io;

use _np_rules_native::game::artifacts::Catalog;
use _np_rules_native::game::combat::{
    self, AttackAssignment, AttackDeclaration, AttackRecipient, CombatEvent,
};
use _np_rules_native::game::state::{ObjectRef, SeatId, State, Zone};
use serde_json::{Map, Value};

use null_priority_record_codec::native_record::admission::read_unique_raw_map;
use null_priority_record_codec::{malformed, unsupported};
use null_priority_record_codec::{CheckpointDraft, VerifiedCheckpoint};

use super::read::{
    AttackContinuationInput, AttackTargetKind, CARDS_KEY, COMBAT_KEY, CardCombatMirror,
    CardGoadWire, GoadExpiryWire, card_wire_id, copy_raw_object_to_value_map,
    read_attack_continuation, validate_attack_read_invariants, validate_characteristic_facts_ref,
};

/// Apply `input` onto `draft`, restoring dropped or mutated `attack` fields
/// atomically (validates all invariants before mutating `draft`).
pub fn apply_to_draft(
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
/// explicitly for every gap not directly represented on live `State`.
pub fn apply_attack_continuation(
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
pub fn validate_attack_apply_support(input: &AttackContinuationInput) -> io::Result<()> {
    validate_attack_read_invariants(input)?;

    if input.declared_player_attacks.is_some() {
        return Err(unsupported("state.combat.declared_player_attacks"));
    }
    if !input.last_attacks.is_empty() {
        return Err(unsupported("state.combat.last_attacks"));
    }
    if !input.attack_taxes.is_empty() {
        return Err(unsupported("state.combat.attack_taxes"));
    }
    if !input.card_goads.is_empty() {
        return Err(unsupported("state.cards.goad_designations"));
    }
    if input.exalted_count.is_some() {
        return Err(unsupported("state.combat.exalted_count"));
    }
    if !input.required_attackers.is_empty() {
        return Err(unsupported("state.combat.required_attackers"));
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
        if !participation.bands.is_empty() {
            return Err(unsupported("state.combat.attack_bands"));
        }
        if input.blocker_cursor != 0 {
            return Err(unsupported("state.combat.blocker_cursor"));
        }
        if input.has_eliminated_live_target() {
            return Err(unsupported("state.combat.attackers.eliminated_defender"));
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
/// declared `AttackAssignment` entries (including dual-role `Planeswalker` /
/// `Battle` recipients), `CharacteristicFacts`, and live `ObjectRef` incarnations.
pub fn verify_attack_declaration_receipt(
    event: &CombatEvent,
    expected_assignments: &[AttackAssignment],
    expected_incarnations: &BTreeMap<ObjectRef, SeatId>,
) -> io::Result<()> {
    let CombatEvent::AttackersDeclared {
        player,
        attackers,
        declaration,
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
    let Some(AttackDeclaration { active, members }) = declaration else {
        return Err(malformed("state.events.combat.declaration"));
    };
    if active != player {
        return Err(malformed("state.events.combat.declaration.active"));
    }
    if members.len() != attackers.len() {
        return Err(malformed("state.events.combat.declaration.members"));
    }
    for (member, assignment) in members.iter().zip(attackers.iter()) {
        validate_characteristic_facts_ref(
            &member.facts,
            assignment.attacker,
            "state.events.combat.declaration.attacker",
        )?;
        if member.facts.zone != Zone::Battlefield || member.facts.controller != *player {
            return Err(malformed("state.events.combat.declaration.facts"));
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
                if let Some(incarnation_target) = expected_incarnations.get(&object.permanent.object)
                    && *incarnation_target != object.defending_player
                {
                    return Err(malformed("state.events.combat.declaration.recipient"));
                }
            }
        }
    }
    Ok(())
}

/// Read-only parity check verifying live `Card::goad_designations()` against
/// admitted wire `card_goads`.
pub fn verify_goad_state_parity(
    state: &State,
    card_goads: &BTreeMap<String, Vec<CardGoadWire>>,
) -> io::Result<()> {
    let seat_labels: BTreeMap<SeatId, &str> = state
        .players()
        .iter()
        .map(|p| (p.id, p.label.as_str()))
        .collect();

    for card in state.cards() {
        let oid = card_wire_id(card);
        let actual: Vec<(&str, GoadExpiryWire)> = card
            .goad_designations
            .iter()
            .filter_map(|g| {
                seat_labels
                    .get(&g.goader)
                    .map(|&label| (label, GoadExpiryWire::from_native_expiry(g.expiry)))
            })
            .collect();
        let expected: Vec<(&str, GoadExpiryWire)> = card_goads
            .get(oid)
            .map(|rows| rows.iter().map(|r| (r.goader.as_str(), r.expiry)).collect())
            .unwrap_or_default();
        if actual != expected {
            return Err(malformed(&format!("cards.{oid}.goad_designations")));
        }
    }
    Ok(())
}

/// Read-only parity check verifying live `Card::battle_protector` against
/// admitted wire `card_combat_mirrors`, enforcing `state/objects.rs` live-opponent
/// and non-self invariants.
#[allow(dead_code)]
pub fn verify_battle_protector_state_parity(
    state: &State,
    card_combat_mirrors: &BTreeMap<String, CardCombatMirror>,
) -> io::Result<()> {
    let seat_info: BTreeMap<SeatId, (&str, bool)> = state
        .players()
        .iter()
        .map(|p| (p.id, (p.label.as_str(), p.in_game)))
        .collect();

    for card in state.cards() {
        let oid = card_wire_id(card);
        let actual = match card.battle_protector {
            None => None,
            Some(seat) => {
                let &(label, in_game) = seat_info
                    .get(&seat)
                    .ok_or_else(|| malformed(&format!("cards.{oid}.battle_protector")))?;
                if seat == card.controller || !in_game || card.zone != Zone::Battlefield {
                    return Err(malformed(&format!("cards.{oid}.battle_protector")));
                }
                Some(label)
            }
        };
        let expected = card_combat_mirrors
            .get(oid)
            .and_then(|m| m.battle_protector.as_deref());
        if actual != expected {
            return Err(malformed(&format!("cards.{oid}.battle_protector")));
        }
    }
    Ok(())
}

/// Re-decode all `attack` fields from a cold-reopened checkpoint and confirm
/// exact parity with `expected`.
pub fn verify_attack_round_trip(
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
        Some(raw) => copy_raw_object_to_value_map(raw, "state.combat")?,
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

    if participation.bands.is_empty() {
        obj.remove("attack_bands");
    } else {
        let bands_json: Vec<Value> = participation
            .bands
            .iter()
            .map(|band| {
                let members: Vec<Value> = band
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
            .collect();
        obj.insert("attack_bands".to_owned(), Value::Array(bands_json));
    }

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

    if input.attack_taxes.is_empty() {
        obj.remove("attack_taxes");
    } else {
        obj.insert(
            "attack_taxes".to_owned(),
            serde_json::to_value(&input.attack_taxes)
                .map_err(|_| malformed("state.combat.attack_taxes"))?,
        );
    }

    match input.exalted_count {
        None => {
            obj.remove("exalted_count");
        }
        Some(count) => {
            obj.insert("exalted_count".to_owned(), Value::from(count));
        }
    }

    if input.required_attackers.is_empty() {
        obj.remove("required_attackers");
    } else {
        obj.insert(
            "required_attackers".to_owned(),
            serde_json::to_value(&input.required_attackers)
                .map_err(|_| malformed("state.combat.required_attackers"))?,
        );
    }

    Ok(Some(Value::Object(obj)))
}

fn build_updated_cards(
    input: &AttackContinuationInput,
    draft: &CheckpointDraft<'_>,
) -> io::Result<Option<BTreeMap<String, Value>>> {
    let Some(cards_raw) = draft.state_member(CARDS_KEY) else {
        if input.card_combat_mirrors.is_empty() && input.card_goads.is_empty() {
            return Ok(None);
        }
        return Err(malformed("cards"));
    };
    let cards_map = read_unique_raw_map(cards_raw, "cards")?;

    for card_id in input
        .card_combat_mirrors
        .keys()
        .chain(input.card_goads.keys())
    {
        if !cards_map.contains_key(card_id) {
            return Err(malformed(&format!("cards.{card_id}")));
        }
    }

    let mut updated = BTreeMap::new();
    for (card_id, raw_card) in cards_map {
        let card_path = format!("cards.{card_id}");
        let mut obj = copy_raw_object_to_value_map(raw_card.as_ref(), &card_path)?;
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
        match input.card_goads.get(&card_id) {
            None => {
                obj.remove("goad_designations");
            }
            Some(rows) if rows.is_empty() => {
                obj.remove("goad_designations");
            }
            Some(rows) => {
                obj.insert(
                    "goad_designations".to_owned(),
                    serde_json::to_value(rows)
                        .map_err(|_| malformed(&format!("{card_path}.goad_designations")))?,
                );
            }
        }
        updated.insert(card_id, Value::Object(obj));
    }
    Ok(Some(updated))
}
