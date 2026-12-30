//! CR 106.4 mana loss and provenance at a phase or step boundary.

use crate::checkpoint_io::{
    declared_true, invalid, is_false, read_member, read_optional_member,
};
use crate::step_mana_contract as contract;
use crate::{
    CheckpointDraft, GameEvent, PreparedCombatEnd, PreparedPriorityPass, PriorityContinuation,
    TurnAdvancePlan, VerifiedCheckpoint, prepare_combat_end,
};
use _quorune_rules_native::mana_search::{COLORS, Pool};
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value, json, value::RawValue};
use std::{
    collections::{BTreeMap, BTreeSet},
    fmt::Write,
    io,
};

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
enum Retention {
    EndOfCombat,
    EndOfTurn,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct ManaLot {
    bundle: BTreeMap<String, i64>,
    snow: bool,
    #[serde(deserialize_with = "crate::turn_schedule::declared_optional")]
    restriction: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    retention: Option<Retention>,
    #[serde(
        default,
        deserialize_with = "declared_true",
        skip_serializing_if = "is_false"
    )]
    treasure: bool,
}

#[derive(Deserialize)]
pub struct StepManaBoundary {
    pub phase: String,
    pub step: String,
    pub turn_sequence: u64,
    pub revision: u64,
    pub event_sequence: u64,
    pub active_player: Option<String>,
    pub turn_order: Vec<String>,
    pub reason: String,
}

#[derive(Serialize)]
pub struct StepManaChange {
    pub players: Vec<(String, Value)>,
    pub events: Vec<GameEvent>,
    pub event_sequence: u64,
}

pub struct PreparedStepBoundary {
    pub mana: StepManaChange,
    pub combat_end: Option<PreparedCombatEnd>,
    pub turn: TurnAdvancePlan,
    checkpoint_hash: String,
    revision: u64,
    opportunity_sequence: u64,
    opportunities: Vec<Value>,
}

impl PreparedStepBoundary {
    /// Apply the pre-entry state to this command's draft. Existing phase and
    /// step labels are retained until the next step owner enters the step.
    pub fn apply(
        &self,
        before: &VerifiedCheckpoint,
        draft: &mut CheckpointDraft<'_>,
    ) -> io::Result<()> {
        if before.state_hash() != self.checkpoint_hash
            || draft.base_state_hash() != self.checkpoint_hash
        {
            return Err(invalid(
                "Turn boundary belongs to a different command checkpoint",
            ));
        }
        let players: BTreeMap<_, _> = self
            .mana
            .players
            .iter()
            .map(|(seat, player)| (seat, player))
            .collect();
        draft.set("players", &players)?;
        draft.set("revision", &self.revision)?;
        draft.set("event_sequence", &self.mana.event_sequence)?;
        draft.set("priority_player", &Value::Null)?;
        draft.set("priority_passes", &Vec::<String>::new())?;
        draft.set("pending_decision", &Value::Null)?;
        draft.set("opportunity_sequence", &self.opportunity_sequence)?;
        for opportunity in &self.opportunities {
            draft.append_opportunity(opportunity)?;
        }
        self.turn.apply_schedule(draft)?;
        // `combat_end.apply` reads `players` back from `draft` so mana-pool
        // emptying staged above is preserved while combat-scoped stats such as
        // `p2_b1_16_overencumbered_no_attacks` are cleared.
        if let Some(combat_end) = &self.combat_end {
            combat_end.apply(before, draft)?;
        }
        Ok(())
    }
}

impl PreparedPriorityPass {
    /// Prepare the turn boundary after a last pass, including earlier
    /// automatic windows in the same command. Step-entry actions consume
    /// this draft before a receipt or checkpoint can be published.
    pub fn prepare_step_boundary(
        &self,
        before: &VerifiedCheckpoint,
        continuation: &PriorityContinuation,
        retained_colors: &BTreeMap<String, Vec<String>>,
    ) -> io::Result<PreparedStepBoundary> {
        if before.state_hash() != self.base_state_hash || continuation.command_id != self.command_id
        {
            return Err(invalid("The step boundary belongs to a different command"));
        }
        let prior_opportunity_sequence: u64 =
            read_optional_member(before, "opportunity_sequence")?.unwrap_or_default();
        if prior_opportunity_sequence != continuation.starting_opportunity_sequence {
            return Err(invalid(
                "The step boundary has a stale opportunity sequence",
            ));
        }
        let turn = continuation.plan_turn_advance(before)?;
        // Borrowed `&RawValue` map matches `PreparedPriorityPass::player_updates`
        // without allocating owned player strings (`read_member` requires `DeserializeOwned`).
        let players: BTreeMap<String, &RawValue> = before
            .state_member("players")
            .ok_or_else(|| invalid("Checkpoint has no players"))
            .and_then(|raw| serde_json::from_str(raw.get()).map_err(io::Error::other))?;
        let updates = self.player_updates(&players, continuation)?;
        let players: Vec<(String, Value)> = players
            .into_iter()
            .map(|(seat, raw)| {
                let current = updates.get(&seat).map(Box::as_ref).unwrap_or(raw);
                let player = serde_json::from_str(current.get()).map_err(io::Error::other)?;
                Ok((seat, player))
            })
            .collect::<io::Result<_>>()?;
        let turn_order = read_member(before, "turn_order", "Checkpoint has no turn order")?;
        let pass_event = self.last_pass_event(continuation);
        let boundary = StepManaBoundary {
            phase: pass_event.phase.clone(),
            step: pass_event.step.clone(),
            turn_sequence: pass_event.turn,
            revision: pass_event.revision,
            event_sequence: pass_event.id,
            active_player: pass_event.active_player.clone(),
            turn_order,
            reason: "step or phase ended".into(),
        };
        let mana = prepare_step_mana(&boundary, &players, retained_colors)?;
        let combat_end = turn
            .finish_combat
            .then(|| {
                prepare_combat_end(
                    before,
                    &boundary,
                    mana.event_sequence,
                    turn.cancel_combat_grant.as_deref(),
                )
            })
            .transpose()?;
        Ok(PreparedStepBoundary {
            mana,
            combat_end,
            turn,
            checkpoint_hash: before.state_hash().into(),
            revision: self.revision,
            opportunity_sequence: continuation.opportunity_sequence,
            opportunities: continuation
                .windows
                .iter()
                .map(|window| window.opportunity.clone())
                .collect(),
        })
    }
}

/// Prepare new player values and trace events in the source's player order.
/// The retention query supplies colors from current trusted static abilities.
/// Errors leave every supplied player and the event sequence untouched.
pub fn prepare_step_mana(
    boundary: &StepManaBoundary,
    players: &[(String, Value)],
    retained_colors: &BTreeMap<String, Vec<String>>,
) -> io::Result<StepManaChange> {
    let seats: BTreeSet<_> = players.iter().map(|(seat, _)| seat.as_str()).collect();
    if seats.len() != players.len()
        || retained_colors
            .keys()
            .any(|seat| !seats.contains(seat.as_str()))
    {
        return Err(invalid("Step mana names an unknown or repeated player"));
    }
    let mut sequence = boundary.event_sequence;
    let mut updated = Vec::with_capacity(players.len());
    let mut events = Vec::new();
    let visibility = crate::combat_end::event_visibility(&boundary.turn_order);
    for (seat, original) in players {
        let mut player = original.clone();
        let scope = retained_colors
            .get(seat)
            .map(Vec::as_slice)
            .unwrap_or_default();
        let lost = clear_player(boundary, &mut player, scope)?;
        if !lost.is_empty() {
            sequence = crate::combat_end::next_event_id(
                sequence,
                "Mana loss event sequence overflow",
            )?;
            events.push(GameEvent {
                id: sequence,
                revision: boundary.revision,
                turn: boundary.turn_sequence,
                active_player: boundary.active_player.clone(),
                phase: boundary.phase.clone(),
                step: boundary.step.clone(),
                actor: Some(seat.clone()),
                code: "mana.empty".into(),
                summary: format!("{seat}'s mana pool emptied."),
                details: Map::from_iter([
                    ("lost".into(), json!(lost)),
                    ("reason".into(), json!(boundary.reason)),
                ]),
                visibility: visibility.clone(),
                importance: 0,
                changed_objects: Vec::new(),
                changed_players: vec![seat.clone()],
            });
        }
        updated.push((seat.clone(), player));
    }
    Ok(StepManaChange {
        players: updated,
        events,
        event_sequence: sequence,
    })
}

fn clear_player(
    boundary: &StepManaBoundary,
    player: &mut Value,
    retained_colors: &[String],
) -> io::Result<BTreeMap<&'static str, i64>> {
    let player = player
        .as_object_mut()
        .ok_or_else(|| invalid("Step mana needs a player object"))?;
    let pool = normalize_pool(player.get("mana_pool"))?;
    let stats = player
        .entry("stats")
        .or_insert_with(|| json!({}))
        .as_object_mut()
        .ok_or_else(|| invalid("Step mana needs player statistics"))?;
    stats.remove(contract::UNDO_KEY);
    let mut preserve = [false; 6];
    for color in retained_colors {
        preserve[index(color)?] = true;
    }
    let preserve_combat = boundary.phase == "combat" && boundary.step != "end_combat";
    let preserve_turn = boundary.phase != "ending" || boundary.step != "cleanup";
    let keeps_current_red =
        stats.get(contract::TURN_RED_KEY).and_then(Value::as_u64) == Some(boundary.turn_sequence);
    let keeps_legacy_red = stats.get(contract::LEGACY_RED_KEY).and_then(Value::as_u64) == Some(1);
    if !keeps_current_red || !preserve_turn {
        stats.remove(contract::TURN_RED_KEY);
    }
    if preserve_turn && (keeps_current_red || keeps_legacy_red) {
        preserve[index("R")?] = true;
    }

    let lots = read_lots(stats, pool)?;
    let mut kept_lots = Vec::new();
    for mut lot in lots {
        let retains = (preserve_combat && lot.retention == Some(Retention::EndOfCombat))
            || (preserve_turn && lot.retention == Some(Retention::EndOfTurn));
        if !retains {
            lot.bundle.retain(|color, _| {
                COLORS
                    .iter()
                    .position(|name| name == color)
                    .is_some_and(|i| preserve[i])
            });
            if lot.bundle.is_empty() {
                continue;
            }
            lot.retention = None;
            lot.validate()?;
        }
        kept_lots.push(lot);
    }
    let mut kept = total_lots(&kept_lots)?;
    for i in 0..pool.len() {
        if kept[i] > pool[i] {
            return Err(invalid(
                "Retained mana provenance exceeds the authoritative pool",
            ));
        }
        if preserve[i] {
            kept[i] = pool[i];
        }
    }
    let lost = COLORS
        .into_iter()
        .zip(pool.into_iter().zip(kept))
        .filter_map(|(color, (before, after))| (before != after).then_some((color, before - after)))
        .collect();
    if kept_lots.is_empty() {
        stats.remove(contract::PROVENANCE_KEY);
    } else {
        stats.insert(contract::PROVENANCE_KEY.into(), json!(kept_lots));
    }
    let restricted = restricted_summary(&kept_lots)?;
    if restricted.is_empty() {
        stats.remove(contract::RESTRICTED_KEY);
    } else {
        let compact: BTreeMap<_, _> = restricted
            .into_iter()
            .map(|(name, pool)| {
                (
                    name,
                    COLORS
                        .into_iter()
                        .zip(pool)
                        .filter(|(_, amount)| *amount > 0)
                        .collect::<BTreeMap<_, _>>(),
                )
            })
            .collect();
        stats.insert(contract::RESTRICTED_KEY.into(), json!(compact));
    }
    player.insert(
        "mana_pool".into(),
        json!(COLORS.into_iter().zip(kept).collect::<BTreeMap<_, _>>()),
    );
    Ok(lost)
}

fn read_lots(stats: &Map<String, Value>, pool: Pool) -> io::Result<Vec<ManaLot>> {
    let mut legacy = Vec::new();
    if let Some(value) = stats
        .get(contract::RESTRICTED_KEY)
        .filter(|value| !value.is_null())
    {
        let restricted = value
            .as_object()
            .ok_or_else(|| invalid("Restricted mana must be an object"))?;
        for (restriction, bundle) in restricted {
            if !bundle.is_object() {
                return Err(invalid("Restricted mana bundle must be an object"));
            }
            let normalized = normalize_pool(Some(bundle))?;
            let bundle: BTreeMap<_, _> = COLORS
                .into_iter()
                .map(str::to_owned)
                .zip(normalized)
                .filter(|(_, amount)| *amount > 0)
                .collect();
            if !bundle.is_empty() {
                let lot = ManaLot {
                    bundle,
                    snow: false,
                    restriction: Some(restriction.clone()),
                    retention: None,
                    treasure: false,
                };
                lot.validate()?;
                legacy.push(lot);
            }
        }
    }
    let lots = if let Some(provenance) = stats
        .get(contract::PROVENANCE_KEY)
        .filter(|value| !value.is_null())
    {
        if !provenance
            .as_array()
            .is_some_and(|rows| rows.iter().all(Value::is_object))
        {
            return Err(invalid("Mana provenance must be an array of objects"));
        }
        let lots: Vec<ManaLot> =
            serde_json::from_value(provenance.clone()).map_err(io::Error::other)?;
        for lot in &lots {
            lot.validate()?;
        }
        if restricted_summary(&lots)? != restricted_summary(&legacy)? {
            return Err(invalid("Restricted-mana compatibility summary is stale"));
        }
        lots
    } else {
        legacy
    };
    if total_lots(&lots)?
        .into_iter()
        .zip(pool)
        .any(|(tracked, total)| tracked > total)
    {
        return Err(invalid("Mana provenance exceeds the authoritative pool"));
    }
    Ok(lots)
}

impl ManaLot {
    fn validate(&self) -> io::Result<()> {
        if self.bundle.is_empty()
            || self
                .bundle
                .iter()
                .any(|(color, amount)| *amount <= 0 || index(color).is_err())
        {
            return Err(invalid(
                "Mana provenance lot requires a canonical positive bundle",
            ));
        }
        if let Some(restriction) = &self.restriction {
            validate_restriction(restriction)?;
        }
        if !self.snow && !self.treasure && self.retention.is_none() && self.restriction.is_none() {
            return Err(invalid("Ordinary mana does not need a provenance lot"));
        }
        Ok(())
    }
}

fn validate_restriction(value: &str) -> io::Result<()> {
    if value.is_empty() || value.trim() != value {
        return Err(invalid("Invalid mana lot restriction"));
    }
    for prefix in [contract::SCRY_PREFIX, contract::COUNTER_PREFIX] {
        if let Some(wire) = value.strip_prefix(prefix) {
            let fields: [String; 3] = serde_json::from_str(wire).map_err(io::Error::other)?;
            if fields
                .iter()
                .any(|field| field.is_empty() || field.trim() != field)
                || canonical_ascii(&fields)? != wire
            {
                return Err(invalid("Invalid bound mana source"));
            }
            return Ok(());
        }
    }
    if let Some(wire) = value.strip_prefix(contract::RULE_PREFIX) {
        if let Some((kind, chosen)) = wire.split_once('|') {
            if !contract::BOUND_RULES.contains(&kind)
                || (chosen != "-"
                    && if kind == "chosen_monocolored_spell" {
                        !COLORS[..5].contains(&chosen)
                    } else {
                        contract::CREATURE_SUBTYPES.binary_search(&chosen).is_err()
                    })
            {
                return Err(invalid("Invalid bound mana spending rule"));
            }
        } else if !contract::UNBOUND_RULES.contains(&wire) {
            return Err(invalid(
                "A mana lot requires a represented production-bound choice",
            ));
        }
    }
    Ok(())
}

#[cfg(test)]
mod restriction_tests {
    use super::{contract, validate_restriction};

    #[test]
    fn pinned_creature_types_are_sorted_unique_and_valid_restrictions() {
        let types = contract::CREATURE_SUBTYPES;
        assert_eq!(types.len(), 367);
        assert!(types.windows(2).all(|pair| pair[0] < pair[1]));
        let prefix = format!("{}chosen_creature|", contract::RULE_PREFIX);
        for name in types {
            validate_restriction(&format!("{prefix}{name}")).unwrap();
        }
        for name in ["jem'hadar", "time lord", "el-aurian", "q"] {
            validate_restriction(&format!("{prefix}{name}")).unwrap();
        }
        for name in ["time", "lord", "jem�hadar", "Jem'Hadar", "q|extra", ""] {
            assert!(validate_restriction(&format!("{prefix}{name}")).is_err());
        }
    }

    #[test]
    fn fixed_restrictions_do_not_take_a_chosen_type() {
        for kind in [
            "creature_entry_counter",
            "dragon_cast_life_gain",
            "multicolored_spell",
        ] {
            let wire = format!("{}{kind}", contract::RULE_PREFIX);
            validate_restriction(&wire).unwrap();
            assert!(validate_restriction(&format!("{wire}|dragon")).is_err());
        }
    }

    #[test]
    fn mana_pool_drains_completely_including_snow_and_eliminated_seats() {
        let boundary = super::StepManaBoundary {
            phase: "precombat_main".into(),
            step: "main".into(),
            turn_sequence: 4,
            revision: 9,
            event_sequence: 12,
            active_player: Some("A".into()),
            turn_order: vec!["A".into(), "B".into(), "C".into()],
            reason: "step or phase ended".into(),
        };
        let players = vec![
            (
                "A".into(),
                serde_json::json!({
                    "in_game": true,
                    "mana_pool": { "W": 1, "U": 2, "C": 1 },
                    "stats": {
                        "mana_provenance_v1": [
                            { "bundle": { "U": 1, "C": 1 }, "snow": true, "restriction": null }
                        ],
                        "reversible_mana_activations": [{}],
                        "retain_red_through_turn": 3
                    }
                }),
            ),
            (
                "B".into(),
                serde_json::json!({
                    "in_game": false,
                    "mana_pool": { "G": 2 },
                    "stats": {
                        "mana_provenance_v1": [
                            { "bundle": { "G": 1 }, "snow": true, "restriction": null, "treasure": true }
                        ]
                    }
                }),
            ),
            (
                "C".into(),
                serde_json::json!({
                    "in_game": true,
                    "mana_pool": {},
                    "stats": {}
                }),
            ),
        ];
        let change = super::prepare_step_mana(&boundary, &players, &Default::default()).unwrap();
        assert_eq!(change.event_sequence, 14);
        assert_eq!(change.events.len(), 2);
        assert_eq!(change.events[0].actor.as_deref(), Some("A"));
        assert_eq!(change.events[1].actor.as_deref(), Some("B"));
        for (_, player) in &change.players {
            assert_eq!(
                player["mana_pool"],
                serde_json::json!({ "B": 0, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0 })
            );
            assert!(player["stats"].get(contract::PROVENANCE_KEY).is_none());
            assert!(player["stats"].get(contract::RESTRICTED_KEY).is_none());
            assert!(player["stats"].get(contract::UNDO_KEY).is_none());
        }
        assert!(change.players[0].1["stats"].get(contract::TURN_RED_KEY).is_none());
    }

    #[test]
    fn snow_provenance_persists_only_for_retained_colors_and_scopes() {
        let mut retained = std::collections::BTreeMap::new();
        retained.insert("A".into(), vec!["U".into()]);
        let players = vec![(
            "A".into(),
            serde_json::json!({
                "in_game": true,
                "mana_pool": { "U": 2, "B": 1, "R": 1 },
                "stats": {
                    "mana_provenance_v1": [
                        { "bundle": { "U": 1, "B": 1 }, "snow": true, "restriction": null },
                        { "bundle": { "R": 1 }, "snow": true, "restriction": null, "retention": "end_of_combat" }
                    ]
                }
            }),
        )];

        // Inside combat (before end_combat): U retained by static effect, R retained by end_of_combat, B drained.
        let mid_combat = super::StepManaBoundary {
            phase: "combat".into(),
            step: "combat_damage".into(),
            turn_sequence: 6,
            revision: 10,
            event_sequence: 20,
            active_player: Some("A".into()),
            turn_order: vec!["A".into()],
            reason: "step or phase ended".into(),
        };
        let after_mid = super::prepare_step_mana(&mid_combat, &players, &retained).unwrap();
        assert_eq!(
            after_mid.players[0].1["mana_pool"],
            serde_json::json!({ "B": 0, "C": 0, "G": 0, "R": 1, "U": 2, "W": 0 })
        );
        assert_eq!(
            after_mid.players[0].1["stats"][contract::PROVENANCE_KEY],
            serde_json::json!([
                { "bundle": { "U": 1 }, "snow": true, "restriction": null },
                { "bundle": { "R": 1 }, "snow": true, "restriction": null, "retention": "end_of_combat" }
            ])
        );

        // Exiting combat (end_combat): end_of_combat snow R expires and drains; static snow U survives.
        let end_combat = super::StepManaBoundary {
            step: "end_combat".into(),
            ..mid_combat
        };
        let after_end = super::prepare_step_mana(&end_combat, &players, &retained).unwrap();
        assert_eq!(
            after_end.players[0].1["mana_pool"],
            serde_json::json!({ "B": 0, "C": 0, "G": 0, "R": 0, "U": 2, "W": 0 })
        );
        assert_eq!(
            after_end.players[0].1["stats"][contract::PROVENANCE_KEY],
            serde_json::json!([
                { "bundle": { "U": 1 }, "snow": true, "restriction": null }
            ])
        );

        // Unrestricted expired retention lot must fail closed when color is still preserved (pinned parity contract).
        let bad_players = vec![(
            "A".into(),
            serde_json::json!({
                "in_game": true,
                "mana_pool": { "U": 1 },
                "stats": {
                    "mana_provenance_v1": [
                        { "bundle": { "U": 1 }, "snow": false, "restriction": null, "retention": "end_of_combat" }
                    ]
                }
            }),
        )];
        assert!(super::prepare_step_mana(&end_combat, &bad_players, &retained).is_err());
    }
}

fn canonical_ascii(fields: &[String; 3]) -> io::Result<String> {
    let mut encoded = String::new();
    for ch in serde_json::to_string(fields)
        .map_err(io::Error::other)?
        .chars()
    {
        if ch < '\u{7f}' {
            encoded.push(ch);
        } else {
            for code in ch.encode_utf16(&mut [0; 2]) {
                write!(&mut encoded, "\\u{code:04x}").expect("writing a string cannot fail");
            }
        }
    }
    Ok(encoded)
}

pub(crate) fn normalize_pool(raw: Option<&Value>) -> io::Result<Pool> {
    let mut pool = [0; 6];
    if let Some(value) = raw.filter(|value| !value.is_null()) {
        let bundle = value
            .as_object()
            .ok_or_else(|| invalid("Mana pool must be an object"))?;
        for (key, value) in bundle {
            let color = index(&key.to_ascii_uppercase())?;
            let amount = value
                .as_i64()
                .or_else(|| value.as_str().and_then(|text| text.trim().parse().ok()))
                .ok_or_else(|| invalid("Invalid mana pool amount"))?;
            if amount < 0 {
                return Err(invalid("Mana pool amount must be nonnegative"));
            }
            add(&mut pool[color], amount)?;
        }
    }
    Ok(pool)
}

fn restricted_summary(lots: &[ManaLot]) -> io::Result<BTreeMap<&str, Pool>> {
    let mut total = BTreeMap::new();
    for lot in lots {
        if let Some(key) = lot.restriction.as_deref() {
            accumulate(total.entry(key).or_insert([0; 6]), lot)?;
        }
    }
    Ok(total)
}

fn total_lots(lots: &[ManaLot]) -> io::Result<Pool> {
    let mut total = [0; 6];
    for lot in lots {
        accumulate(&mut total, lot)?;
    }
    Ok(total)
}

fn accumulate(pool: &mut Pool, lot: &ManaLot) -> io::Result<()> {
    for (color, &amount) in &lot.bundle {
        add(&mut pool[index(color)?], amount)?;
    }
    Ok(())
}

fn index(color: &str) -> io::Result<usize> {
    COLORS
        .iter()
        .position(|name| *name == color)
        .ok_or_else(|| invalid("Unknown mana color"))
}

fn add(target: &mut i64, amount: i64) -> io::Result<()> {
    *target = target
        .checked_add(amount)
        .ok_or_else(|| invalid("Mana amount overflow"))?;
    Ok(())
}
