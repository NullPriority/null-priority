//! Strict fail-closed decoder for the 15 `attack` continuation fields:
//! - `GameState.combat` (reusing `admission::combat::read::read_combat`)
//! - `CardInstance.attacking`, `CardInstance.blocking`, `CardInstance.battle_protector`
//! - `CombatState.attackers_declared`, `CombatState.blockers_declared`,
//!   `CombatState.had_attacking_creature`, `CombatState.declared_player_attacks`,
//!   `CombatState.attackers`, `CombatState.attack_target_context`,
//!   `CombatState.defending_players`, `CombatState.blocker_cursor`,
//!   `CombatState.blockers`, `CombatState.detached_blocker_ids`,
//!   `CombatState.last_attacks`
//!
//! No `serde_json::Value` catch-alls are used. All objects reject duplicate keys
//! and all integer/boolean/string fields are parsed strictly under `serde_json`'s
//! `arbitrary_precision` feature.

use std::collections::{BTreeMap, BTreeSet};
use std::io;

use serde::{Deserialize, Serialize};
use serde_json::value::RawValue;

use crate::VerifiedCheckpoint;
use crate::native_record::admission::combat::read::{CombatParticipation, read_combat};
use crate::native_record::admission::{
    is_json_null, parse_exact_bool, parse_exact_string, parse_exact_u64, read_unique_raw_map,
};
use crate::native_record_state::{malformed, unsupported};

pub(crate) const COMBAT_KEY: &str = "combat";
pub(crate) const CARDS_KEY: &str = "cards";

/// Closed cast-window fact `{schema_version: 1, players: sorted unique list[str]}`
/// (`declare_attack_cast_model.py:19-38`).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct DeclaredPlayerAttackFact {
    pub(crate) schema_version: u64,
    pub(crate) players: Vec<String>,
}

/// Target kind for frozen attack target context and `last_attacks` rows.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum AttackTargetKind {
    Player,
    Planeswalker,
    Battle,
}

impl AttackTargetKind {
    pub(crate) const fn as_str(self) -> &'static str {
        match self {
            Self::Player => "player",
            Self::Planeswalker => "planeswalker",
            Self::Battle => "battle",
        }
    }

    pub(crate) fn parse_exact(value: &str, path: &str) -> io::Result<Self> {
        match value {
            "player" => Ok(Self::Player),
            "planeswalker" => Ok(Self::Planeswalker),
            "battle" => Ok(Self::Battle),
            _ => Err(malformed(path)),
        }
    }
}

/// Frozen per-attacker declaration target context (`CR 506.4c` / `508.5`).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct AttackTargetContextRow {
    pub(crate) target: String,
    pub(crate) kind: AttackTargetKind,
    pub(crate) defending_player: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) logical_object_id: Option<String>,
}

/// CR 802.2a / 805.10e per-attacker history row.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct LastAttackRow {
    pub(crate) attacker: String,
    pub(crate) target: String,
    pub(crate) kind: AttackTargetKind,
    pub(crate) defending_player: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) logical_object_id: Option<String>,
}

/// Card-level combat mirrors derived from `CardInstance.{attacking,blocking,battle_protector}`.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct CardCombatMirror {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) attacking: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) blocking: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) battle_protector: Option<String>,
}

impl CardCombatMirror {
    pub(crate) fn is_empty(&self) -> bool {
        self.attacking.is_none() && self.blocking.is_none() && self.battle_protector.is_none()
    }
}

/// Complete validated read payload for the 15 `attack` continuation fields.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct AttackContinuationInput {
    pub(crate) participation: Option<CombatParticipation>,
    pub(crate) had_attacking_creature: bool,
    pub(crate) blocker_cursor: u64,
    pub(crate) declared_player_attacks: Option<DeclaredPlayerAttackFact>,
    pub(crate) attack_target_context: BTreeMap<String, AttackTargetContextRow>,
    pub(crate) last_attacks: BTreeMap<String, LastAttackRow>,
    pub(crate) card_combat_mirrors: BTreeMap<String, CardCombatMirror>,
}

/// Read and strictly validate all 15 `attack` continuation fields from a
/// `VerifiedCheckpoint`, reusing `admission::combat::read::read_combat`.
pub(crate) fn read_attack_continuation(
    verified: &VerifiedCheckpoint,
) -> io::Result<AttackContinuationInput> {
    let config_raw = match verified.state_member("config") {
        None => BTreeMap::new(),
        Some(raw) if is_json_null(raw) => return Err(malformed("config")),
        Some(raw) => read_unique_raw_map(raw, "config")?,
    };
    let combat_admission = read_combat(verified, &config_raw, None)?;
    let participation = combat_admission.combat;

    let (
        had_attacking_creature,
        blocker_cursor,
        declared_player_attacks,
        attack_target_context,
        last_attacks,
    ) = match verified.state_member(COMBAT_KEY) {
        None => (false, 0, None, BTreeMap::new(), BTreeMap::new()),
        Some(raw) if is_json_null(raw) => (false, 0, None, BTreeMap::new(), BTreeMap::new()),
        Some(raw) => {
            let map = read_unique_raw_map(raw, "state.combat")?;
            let had = match map.get("had_attacking_creature").map(Box::as_ref) {
                None => false,
                Some(r) => parse_exact_bool(r, "state.combat.had_attacking_creature")?,
            };
            let cursor = match map.get("blocker_cursor").map(Box::as_ref) {
                None => 0,
                Some(r) => parse_exact_u64(r, "state.combat.blocker_cursor")?,
            };
            let declared = match map.get("declared_player_attacks").map(Box::as_ref) {
                None => None,
                Some(r) if is_json_null(r) => None,
                Some(r) => Some(parse_declared_player_attacks(
                    r,
                    "state.combat.declared_player_attacks",
                )?),
            };
            let context = match map.get("attack_target_context").map(Box::as_ref) {
                None => BTreeMap::new(),
                Some(r) => parse_attack_target_context(r, "state.combat.attack_target_context")?,
            };
            let history = match map.get("last_attacks").map(Box::as_ref) {
                None => BTreeMap::new(),
                Some(r) => parse_last_attacks(r, "state.combat.last_attacks")?,
            };
            (had, cursor, declared, context, history)
        }
    };

    let card_combat_mirrors = read_card_combat_mirrors(verified)?;

    let input = AttackContinuationInput {
        participation,
        had_attacking_creature,
        blocker_cursor,
        declared_player_attacks,
        attack_target_context,
        last_attacks,
        card_combat_mirrors,
    };
    validate_attack_read_invariants(&input)?;
    Ok(input)
}

/// Validate cross-field invariants shared between `read` and `apply`.
pub(crate) fn validate_attack_read_invariants(input: &AttackContinuationInput) -> io::Result<()> {
    if let Some(participation) = &input.participation {
        // CR 508.8: had_attacking_creature cannot be true before attackers are declared.
        if !participation.attackers_declared && input.had_attacking_creature {
            return Err(malformed("state.combat.had_attacking_creature"));
        }
        // Live attackers or blockers cannot exist when attackers were never declared.
        if !participation.attackers_declared
            && (!participation.attackers.is_empty() || !participation.blockers.is_empty())
        {
            return Err(malformed("state.combat.attackers_declared"));
        }
        // Blockers cannot be declared before attackers are declared.
        if participation.blockers_declared && !participation.attackers_declared {
            return Err(malformed("state.combat.blockers_declared"));
        }
        // Validate `defending_players` entries are unique and non-empty.
        validate_unique_nonempty_list(
            &participation.defending_players,
            "state.combat.defending_players",
        )?;
        // Validate `detached_blocker_ids` is sorted, unique, and non-empty when present.
        if let Some(detached) = &participation.detached_blocker_ids {
            validate_sorted_unique_nonempty_list(detached, "state.combat.detached_blocker_ids")?;
        }
        // Validate `attackers` keys/values are non-empty.
        for (attacker, target) in &participation.attackers {
            if attacker.is_empty() || target.is_empty() {
                return Err(malformed(&format!("state.combat.attackers.{attacker}")));
            }
        }
        // Validate `blockers` lists contain unique non-empty blocker ids.
        for (attacker, blocker_list) in &participation.blockers {
            if attacker.is_empty() {
                return Err(malformed("state.combat.blockers"));
            }
            validate_unique_nonempty_list(
                blocker_list,
                &format!("state.combat.blockers.{attacker}"),
            )?;
        }
        // Live attacker targets must agree with frozen `attack_target_context` when present.
        for (attacker, target) in &participation.attackers {
            if let Some(ctx) = input.attack_target_context.get(attacker) {
                if ctx.target != *target {
                    return Err(malformed(&format!(
                        "state.combat.attack_target_context.{attacker}.target"
                    )));
                }
            }
        }
        // `blocker_cursor` must stay within `defending_players.len()` when declared.
        if !participation.defending_players.is_empty()
            && input.blocker_cursor > participation.defending_players.len() as u64
        {
            return Err(malformed("state.combat.blocker_cursor"));
        }
    } else if input.had_attacking_creature
        || input.blocker_cursor != 0
        || input.declared_player_attacks.is_some()
        || !input.attack_target_context.is_empty()
        || !input.last_attacks.is_empty()
    {
        return Err(malformed("state.combat"));
    }

    if let Some(fact) = &input.declared_player_attacks {
        if fact.schema_version != 1 {
            return Err(unsupported("state.combat.declared_player_attacks.schema_version"));
        }
        validate_sorted_unique_nonempty_list(
            &fact.players,
            "state.combat.declared_player_attacks.players",
        )?;
    }

    // Validate battle_protector consistency against attack_target_context.
    for (attacker, ctx) in &input.attack_target_context {
        if let Some(target_card) = input.card_combat_mirrors.get(&ctx.target) {
            if let Some(protector) = &target_card.battle_protector {
                if ctx.kind != AttackTargetKind::Battle || ctx.defending_player != *protector {
                    return Err(malformed(&format!(
                        "state.combat.attack_target_context.{attacker}"
                    )));
                }
            } else if ctx.kind == AttackTargetKind::Battle {
                return Err(malformed(&format!(
                    "cards.{}.battle_protector",
                    ctx.target
                )));
            }
        }
    }

    // Validate card-level `attacking` mirror matches live `combat.attackers`.
    for (card_id, mirror) in &input.card_combat_mirrors {
        if let Some(target) = &mirror.attacking {
            let Some(participation) = &input.participation else {
                return Err(malformed(&format!("cards.{card_id}.attacking")));
            };
            match participation.attackers.get(card_id) {
                Some(live_target) if live_target == target => {}
                _ => return Err(malformed(&format!("cards.{card_id}.attacking"))),
            }
        }
        if let Some(attacker_id) = &mirror.blocking {
            let Some(participation) = &input.participation else {
                return Err(malformed(&format!("cards.{card_id}.blocking")));
            };
            let live_match = participation
                .blockers
                .get(attacker_id)
                .is_some_and(|list| list.iter().any(|b| b == card_id));
            let detached_match = participation
                .detached_blocker_ids
                .as_ref()
                .is_some_and(|list| list.iter().any(|b| b == card_id));
            if !live_match && !detached_match {
                return Err(malformed(&format!("cards.{card_id}.blocking")));
            }
        }
    }

    Ok(())
}

fn read_card_combat_mirrors(
    verified: &VerifiedCheckpoint,
) -> io::Result<BTreeMap<String, CardCombatMirror>> {
    let Some(cards_raw) = verified.state_member(CARDS_KEY) else {
        return Ok(BTreeMap::new());
    };
    if is_json_null(cards_raw) {
        return Err(malformed("cards"));
    }
    let cards_map = read_unique_raw_map(cards_raw, "cards")?;
    let mut out = BTreeMap::new();
    for (card_id, card_raw) in cards_map {
        let card_path = format!("cards.{card_id}");
        let card_map = read_unique_raw_map(card_raw.as_ref(), &card_path)?;
        let attacking = read_optional_nonempty_string(
            &card_map,
            "attacking",
            &format!("{card_path}.attacking"),
        )?;
        let blocking = read_optional_nonempty_string(
            &card_map,
            "blocking",
            &format!("{card_path}.blocking"),
        )?;
        let battle_protector = read_optional_nonempty_string(
            &card_map,
            "battle_protector",
            &format!("{card_path}.battle_protector"),
        )?;
        let mirror = CardCombatMirror {
            attacking,
            blocking,
            battle_protector,
        };
        if !mirror.is_empty() {
            out.insert(card_id, mirror);
        }
    }
    Ok(out)
}

fn parse_declared_player_attacks(
    raw: &RawValue,
    path: &str,
) -> io::Result<DeclaredPlayerAttackFact> {
    let map = read_unique_raw_map(raw, path)?;
    require_exact_keys(&map, &["players", "schema_version"], path)?;
    let schema_version = parse_exact_u64(
        map["schema_version"].as_ref(),
        &format!("{path}.schema_version"),
    )?;
    if schema_version != 1 {
        return Err(unsupported(&format!("{path}.schema_version")));
    }
    let players = parse_string_array(map["players"].as_ref(), &format!("{path}.players"))?;
    validate_sorted_unique_nonempty_list(&players, &format!("{path}.players"))?;
    Ok(DeclaredPlayerAttackFact {
        schema_version,
        players,
    })
}

fn parse_attack_target_context(
    raw: &RawValue,
    path: &str,
) -> io::Result<BTreeMap<String, AttackTargetContextRow>> {
    let map = read_unique_raw_map(raw, path)?;
    let mut out = BTreeMap::new();
    for (attacker, row_raw) in map {
        if attacker.is_empty() {
            return Err(malformed(path));
        }
        let row_path = format!("{path}.{attacker}");
        let row_map = read_unique_raw_map(row_raw.as_ref(), &row_path)?;
        require_allowed_keys(
            &row_map,
            &["defending_player", "kind", "target"],
            &["logical_object_id"],
            &row_path,
        )?;
        let target = parse_nonempty_string(
            row_map["target"].as_ref(),
            &format!("{row_path}.target"),
        )?;
        let kind_str = parse_nonempty_string(
            row_map["kind"].as_ref(),
            &format!("{row_path}.kind"),
        )?;
        let kind = AttackTargetKind::parse_exact(&kind_str, &format!("{row_path}.kind"))?;
        let defending_player = parse_nonempty_string(
            row_map["defending_player"].as_ref(),
            &format!("{row_path}.defending_player"),
        )?;
        let logical_object_id = read_optional_nonempty_string(
            &row_map,
            "logical_object_id",
            &format!("{row_path}.logical_object_id"),
        )?;
        out.insert(
            attacker,
            AttackTargetContextRow {
                target,
                kind,
                defending_player,
                logical_object_id,
            },
        );
    }
    Ok(out)
}

fn parse_last_attacks(raw: &RawValue, path: &str) -> io::Result<BTreeMap<String, LastAttackRow>> {
    let map = read_unique_raw_map(raw, path)?;
    let mut out = BTreeMap::new();
    for (key, row_raw) in map {
        if key.is_empty() {
            return Err(malformed(path));
        }
        let row_path = format!("{path}.{key}");
        let row_map = read_unique_raw_map(row_raw.as_ref(), &row_path)?;
        require_allowed_keys(
            &row_map,
            &["attacker", "defending_player", "kind", "target"],
            &["logical_object_id"],
            &row_path,
        )?;
        let attacker = parse_nonempty_string(
            row_map["attacker"].as_ref(),
            &format!("{row_path}.attacker"),
        )?;
        let target = parse_nonempty_string(
            row_map["target"].as_ref(),
            &format!("{row_path}.target"),
        )?;
        let kind_str = parse_nonempty_string(
            row_map["kind"].as_ref(),
            &format!("{row_path}.kind"),
        )?;
        let kind = AttackTargetKind::parse_exact(&kind_str, &format!("{row_path}.kind"))?;
        let defending_player = parse_nonempty_string(
            row_map["defending_player"].as_ref(),
            &format!("{row_path}.defending_player"),
        )?;
        let logical_object_id = read_optional_nonempty_string(
            &row_map,
            "logical_object_id",
            &format!("{row_path}.logical_object_id"),
        )?;
        out.insert(
            key,
            LastAttackRow {
                attacker,
                target,
                kind,
                defending_player,
                logical_object_id,
            },
        );
    }
    Ok(out)
}

fn require_exact_keys(
    map: &BTreeMap<String, Box<RawValue>>,
    expected: &[&str],
    path: &str,
) -> io::Result<()> {
    if map.len() != expected.len() || !expected.iter().all(|k| map.contains_key(*k)) {
        return Err(malformed(path));
    }
    Ok(())
}

fn require_allowed_keys(
    map: &BTreeMap<String, Box<RawValue>>,
    required: &[&str],
    optional: &[&str],
    path: &str,
) -> io::Result<()> {
    if !required.iter().all(|k| map.contains_key(*k)) {
        return Err(malformed(path));
    }
    for key in map.keys() {
        if !required.contains(&key.as_str()) && !optional.contains(&key.as_str()) {
            return Err(malformed(&format!("{path}.{key}")));
        }
    }
    Ok(())
}

fn read_optional_nonempty_string(
    map: &BTreeMap<String, Box<RawValue>>,
    key: &str,
    path: &str,
) -> io::Result<Option<String>> {
    match map.get(key).map(Box::as_ref) {
        None => Ok(None),
        Some(raw) if is_json_null(raw) => Ok(None),
        Some(raw) => parse_nonempty_string(raw, path).map(Some),
    }
}

fn parse_nonempty_string(raw: &RawValue, path: &str) -> io::Result<String> {
    let value = parse_exact_string(raw, path)?;
    if value.is_empty() {
        return Err(malformed(path));
    }
    Ok(value)
}

fn parse_string_array(raw: &RawValue, path: &str) -> io::Result<Vec<String>> {
    let text = raw.get().trim();
    if !text.starts_with('[') {
        return Err(malformed(path));
    }
    let items: Vec<Box<RawValue>> = serde_json::from_str(text).map_err(|_| malformed(path))?;
    let mut out = Vec::with_capacity(items.len());
    for (idx, item) in items.iter().enumerate() {
        out.push(parse_exact_string(item.as_ref(), &format!("{path}[{idx}]"))?);
    }
    Ok(out)
}

fn validate_unique_nonempty_list(items: &[String], path: &str) -> io::Result<()> {
    let mut seen = BTreeSet::new();
    for item in items {
        if item.is_empty() || !seen.insert(item.as_str()) {
            return Err(malformed(path));
        }
    }
    Ok(())
}

fn validate_sorted_unique_nonempty_list(items: &[String], path: &str) -> io::Result<()> {
    let mut prev: Option<&str> = None;
    for item in items {
        if item.is_empty() {
            return Err(malformed(path));
        }
        if let Some(p) = prev {
            if item.as_str() <= p {
                return Err(malformed(path));
            }
        }
        prev = Some(item.as_str());
    }
    Ok(())
}
