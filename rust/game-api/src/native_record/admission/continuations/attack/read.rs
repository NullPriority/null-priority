//! Strict fail-closed decoder for the `attack` continuation fields plus shared
//! object-ref, seat, incarnation, band, and wire-codec helpers reused by
//! `battlefield` and `combat_damage` continuations.
//!
//! Covers:
//! - `GameState.combat` (reusing `admission::combat::read::read_combat`)
//! - `CardInstance.attacking`, `CardInstance.blocking`, `CardInstance.battle_protector`
//! - `CardInstance.goad_designations`
//! - `CombatState.attackers_declared`, `CombatState.blockers_declared`,
//!   `CombatState.had_attacking_creature`, `CombatState.declared_player_attacks`,
//!   `CombatState.attackers`, `CombatState.attack_target_context`,
//!   `CombatState.defending_players`, `CombatState.blocker_cursor`,
//!   `CombatState.blockers`, `CombatState.detached_blocker_ids`,
//!   `CombatState.last_attacks`, `CombatState.attack_bands`
//! - Optional `CombatState.attack_taxes`, `CombatState.exalted_count`,
//!   `CombatState.required_attackers`, and `state.players.<seat>.in_game`
//!   (eliminated defending players)
//!
//! No `serde_json::Value` catch-alls are used on read. All objects reject
//! duplicate keys and all integer/boolean/string fields are parsed strictly
//! under `serde_json`'s `arbitrary_precision` feature.

use std::collections::{BTreeMap, BTreeSet};
use std::io;

use _np_rules_native::game::artifacts::ManaColor;
use _np_rules_native::game::combat::restrictions::AttackTaxScope;
use _np_rules_native::game::combat::{
    AttackedPermanentKind, attack_aim_option_id, parse_attack_aim_option_id,
};
use _np_rules_native::game::layers::CharacteristicFacts;
use _np_rules_native::game::state::{Card, GoadExpiry, ObjectId, ObjectRef, SiegeMode};
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value, value::RawValue};

use crate::VerifiedCheckpoint;
use crate::native_record::admission::combat::read::{
    CombatParticipation, ParticipantIncarnation, VerifiedBand, read_combat,
};
use crate::native_record::admission::{
    is_json_null, parse_exact_bool, parse_exact_string, parse_exact_u64, read_unique_raw_map,
};
use crate::native_record_state::{malformed, unsupported};

pub(crate) const COMBAT_KEY: &str = "combat";
pub(crate) const CARDS_KEY: &str = "cards";
pub(crate) const PLAYERS_KEY: &str = "players";

/// Closed wire representation of `ContinuousObjectIdentity`
/// (`quorune/continuous_effect_values.py`), shared by `attack`, `battlefield`,
/// and `combat_damage` continuations.
#[derive(Clone, Debug, Eq, Ord, PartialEq, PartialOrd)]
pub(crate) struct ContinuousObjectIdentityWire {
    pub(crate) object_id: String,
    pub(crate) logical_object_id: String,
}

/// Closed cast-window fact `{schema_version: 1, players: sorted unique list[str]}`
/// (`declare_attack_cast_model.py:19-38`).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct DeclaredPlayerAttackFact {
    pub(crate) schema_version: u64,
    pub(crate) players: Vec<String>,
}

/// Target kind for frozen attack target context and `last_attacks` rows.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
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

    pub(crate) const fn to_native_permanent_kind(self) -> Option<AttackedPermanentKind> {
        match self {
            Self::Player => None,
            Self::Planeswalker => Some(AttackedPermanentKind::Planeswalker),
            Self::Battle => Some(AttackedPermanentKind::Battle),
        }
    }

    pub(crate) const fn from_native_permanent_kind(kind: AttackedPermanentKind) -> Self {
        match kind {
            AttackedPermanentKind::Planeswalker => Self::Planeswalker,
            AttackedPermanentKind::Battle => Self::Battle,
        }
    }
}

/// Encode a typed permanent attack aim using `rules-runtime`'s canonical
/// dual-role disambiguating option ID (`aim:<id>:<incarnation>:<role>`).
pub(crate) fn encode_attack_target_option_id(
    object: ObjectRef,
    kind: AttackTargetKind,
) -> Option<String> {
    kind.to_native_permanent_kind()
        .map(|native_kind| attack_aim_option_id(object, native_kind))
}

/// Decode a canonical typed dual-role permanent attack aim option ID.
pub(crate) fn decode_attack_target_option_id(option_id: &str) -> Option<(ObjectRef, AttackTargetKind)> {
    parse_attack_aim_option_id(option_id)
        .map(|(object, native_kind)| (object, AttackTargetKind::from_native_permanent_kind(native_kind)))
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

/// Wire mirror of `_np_rules_native::game::combat::restrictions::AttackTaxScope` (CR 508.1h).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum AttackTaxScopeWire {
    PlayerOnly,
    PlaneswalkerOnly,
    PlayerOrPlaneswalker,
    PlayerOrPlaneswalkerOrBattle,
}

impl AttackTaxScopeWire {
    pub(crate) fn parse_exact(value: &str, path: &str) -> io::Result<Self> {
        match value {
            "player_only" => Ok(Self::PlayerOnly),
            "planeswalker_only" => Ok(Self::PlaneswalkerOnly),
            "player_or_planeswalker" => Ok(Self::PlayerOrPlaneswalker),
            "player_or_planeswalker_or_battle" => Ok(Self::PlayerOrPlaneswalkerOrBattle),
            _ => Err(malformed(path)),
        }
    }

    pub(crate) const fn to_native_scope(self) -> AttackTaxScope {
        match self {
            Self::PlayerOnly => AttackTaxScope::PlayerOnly,
            Self::PlaneswalkerOnly => AttackTaxScope::PlaneswalkerOnly,
            Self::PlayerOrPlaneswalker => AttackTaxScope::PlayerOrPlaneswalker,
            Self::PlayerOrPlaneswalkerOrBattle => AttackTaxScope::PlayerOrPlaneswalkerOrBattle,
        }
    }

    pub(crate) const fn from_native_scope(scope: AttackTaxScope) -> Self {
        match scope {
            AttackTaxScope::PlayerOnly => Self::PlayerOnly,
            AttackTaxScope::PlaneswalkerOnly => Self::PlaneswalkerOnly,
            AttackTaxScope::PlayerOrPlaneswalker => Self::PlayerOrPlaneswalker,
            AttackTaxScope::PlayerOrPlaneswalkerOrBattle => Self::PlayerOrPlaneswalkerOrBattle,
        }
    }

    pub(crate) const fn covers_target_kind(self, kind: AttackTargetKind) -> bool {
        match self {
            Self::PlayerOnly => matches!(kind, AttackTargetKind::Player),
            Self::PlaneswalkerOnly => matches!(kind, AttackTargetKind::Planeswalker),
            Self::PlayerOrPlaneswalker => {
                matches!(kind, AttackTargetKind::Player | AttackTargetKind::Planeswalker)
            }
            Self::PlayerOrPlaneswalkerOrBattle => true,
        }
    }
}

/// Closed wire record for a declared attack tax obligation (e.g. Ghostly Prison
/// / Propaganda / Sphere of Safety, CR 508.1h).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct AttackTaxRow {
    pub(crate) source: String,
    pub(crate) defender: String,
    pub(crate) mana_generic: u64,
    #[serde(default)]
    pub(crate) paid: bool,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) exempt_attacker_ids: Vec<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) scope: Option<AttackTaxScopeWire>,
}

/// Wire mirror of `_np_rules_native::game::state::GoadExpiry`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub(crate) enum GoadExpiryWire {
    NextTurn { turns_begun: u64 },
    RestOfGame,
}

impl GoadExpiryWire {
    pub(crate) const fn to_native_expiry(self) -> GoadExpiry {
        match self {
            Self::NextTurn { turns_begun } => GoadExpiry::NextTurn { turns_begun },
            Self::RestOfGame => GoadExpiry::RestOfGame,
        }
    }

    pub(crate) const fn from_native_expiry(expiry: GoadExpiry) -> Self {
        match expiry {
            GoadExpiry::NextTurn { turns_begun } => Self::NextTurn { turns_begun },
            GoadExpiry::RestOfGame => Self::RestOfGame,
        }
    }
}

/// Wire mirror of `_np_rules_native::game::state::GoadDesignation`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct CardGoadWire {
    pub(crate) goader: String,
    pub(crate) expiry: GoadExpiryWire,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) created_event: Option<u64>,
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

/// Complete validated read payload for the `attack` continuation fields.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct AttackContinuationInput {
    pub(crate) participation: Option<CombatParticipation>,
    pub(crate) had_attacking_creature: bool,
    pub(crate) blocker_cursor: u64,
    pub(crate) declared_player_attacks: Option<DeclaredPlayerAttackFact>,
    pub(crate) attack_target_context: BTreeMap<String, AttackTargetContextRow>,
    pub(crate) last_attacks: BTreeMap<String, LastAttackRow>,
    pub(crate) card_combat_mirrors: BTreeMap<String, CardCombatMirror>,
    pub(crate) attack_taxes: Vec<AttackTaxRow>,
    pub(crate) card_goads: BTreeMap<String, Vec<CardGoadWire>>,
    pub(crate) eliminated_players: BTreeSet<String>,
    pub(crate) exalted_count: Option<u64>,
    pub(crate) required_attackers: Vec<String>,
}

impl AttackContinuationInput {
    /// Returns `true` when `seat` is recorded as eliminated (`in_game == false`).
    pub(crate) fn is_player_eliminated(&self, seat: &str) -> bool {
        self.eliminated_players.contains(seat)
    }

    /// Defending players retained from declaration who have since left the game.
    pub(crate) fn eliminated_defending_players(&self) -> Vec<&str> {
        let Some(participation) = &self.participation else {
            return Vec::new();
        };
        participation
            .defending_players
            .iter()
            .map(String::as_str)
            .filter(|seat| self.eliminated_players.contains(*seat))
            .collect()
    }

    /// Live attackers whose target (and defending player from frozen context, if
    /// present) are still in the game.
    pub(crate) fn live_active_attackers(&self) -> Vec<(&str, &str)> {
        let Some(participation) = &self.participation else {
            return Vec::new();
        };
        participation
            .attackers
            .iter()
            .filter(|(attacker, target)| {
                if self.eliminated_players.contains(target.as_str()) {
                    return false;
                }
                if let Some(ctx) = self.attack_target_context.get(attacker.as_str())
                    && self.eliminated_players.contains(ctx.defending_player.as_str())
                {
                    return false;
                }
                true
            })
            .map(|(attacker, target)| (attacker.as_str(), target.as_str()))
            .collect()
    }

    /// Returns `true` when any live entry in `combat.attackers` still targets
    /// an eliminated defending player (CR 800.4a).
    pub(crate) fn has_eliminated_live_target(&self) -> bool {
        let Some(participation) = &self.participation else {
            return false;
        };
        participation.attackers.iter().any(|(attacker, target)| {
            self.eliminated_players.contains(target.as_str())
                || self
                    .attack_target_context
                    .get(attacker.as_str())
                    .is_some_and(|ctx| self.eliminated_players.contains(ctx.defending_player.as_str()))
        })
    }

    /// CR 702.83a (Exalted): returns `true` iff `attacker_id` is the sole
    /// declared attacking creature.
    pub(crate) fn is_alone_attacker(&self, attacker_id: &str) -> bool {
        let Some(participation) = &self.participation else {
            return false;
        };
        participation.attackers_declared
            && participation.attackers.len() == 1
            && participation.attackers.contains_key(attacker_id)
    }

    /// Returns the distinct permanent object IDs that are targeted under BOTH
    /// `Planeswalker` and `Battle` roles in `attack_target_context`.
    pub(crate) fn dual_role_attack_targets(&self) -> BTreeSet<&str> {
        let mut roles: BTreeMap<&str, (bool, bool)> = BTreeMap::new();
        for ctx in self.attack_target_context.values() {
            let entry = roles.entry(ctx.target.as_str()).or_default();
            match ctx.kind {
                AttackTargetKind::Planeswalker => entry.0 = true,
                AttackTargetKind::Battle => entry.1 = true,
                AttackTargetKind::Player => {}
            }
        }
        roles
            .into_iter()
            .filter_map(|(target, (is_pw, is_battle))| (is_pw && is_battle).then_some(target))
            .collect()
    }
}

/// CR 701.38b: Check whether a single goaded attacker's chosen target satisfies
/// its goad obligations. Mirroring `rules-runtime/src/game/combat/attack_obligations.rs`,
/// attacking a Battle or Planeswalker does NOT satisfy the duty to attack *a player*
/// other than the goader when an ungoaded legal player exists.
pub(crate) fn goad_obligation_satisfied(
    goaders: &[&str],
    target_kind: AttackTargetKind,
    defending_player: &str,
    other_legal_players: &[&str],
) -> bool {
    if goaders.is_empty() {
        return true;
    }
    let has_non_goader_player = other_legal_players
        .iter()
        .any(|player| !goaders.contains(player));
    if !has_non_goader_player {
        return true;
    }
    target_kind == AttackTargetKind::Player && !goaders.contains(&defending_player)
}

/// Validate CR 508.1d required-attacker and CR 701.38b goad attack obligations
/// over a declared attack cohort.
pub(crate) fn evaluate_attack_obligations(
    input: &AttackContinuationInput,
    required_attackers: &[String],
    legal_players: &[String],
) -> io::Result<()> {
    let Some(participation) = &input.participation else {
        if required_attackers.is_empty() {
            return Ok(());
        }
        return Err(malformed("state.combat.required_attackers"));
    };
    if !participation.attackers_declared {
        return Ok(());
    }

    // CR 508.1d: every declared required attacker must actually be attacking.
    for req in required_attackers {
        if !participation.attackers.contains_key(req) {
            return Err(malformed(&format!("state.combat.required_attackers.{req}")));
        }
    }

    let live_players: Vec<&str> = legal_players
        .iter()
        .map(String::as_str)
        .filter(|seat| !input.eliminated_players.contains(*seat))
        .collect();

    // CR 701.38b: every goaded creature that declared an attack must attack a
    // player who didn't goad it whenever such a player is legally attackable.
    for (attacker, goad_rows) in &input.card_goads {
        if goad_rows.is_empty() || !participation.attackers.contains_key(attacker) {
            continue;
        }
        let goaders: Vec<&str> = goad_rows.iter().map(|g| g.goader.as_str()).collect();
        let (target_kind, defending_player) = match input.attack_target_context.get(attacker) {
            Some(ctx) => (ctx.kind, ctx.defending_player.as_str()),
            None => (
                AttackTargetKind::Player,
                participation.attackers[attacker].as_str(),
            ),
        };
        if !goad_obligation_satisfied(&goaders, target_kind, defending_player, &live_players) {
            return Err(malformed(&format!("cards.{attacker}.goad_designations")));
        }
    }

    Ok(())
}

/// Read and strictly validate all `attack` continuation fields from a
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
        attack_taxes,
        exalted_count,
        required_attackers,
    ) = match verified.state_member(COMBAT_KEY) {
        None => (
            false,
            0,
            None,
            BTreeMap::new(),
            BTreeMap::new(),
            Vec::new(),
            None,
            Vec::new(),
        ),
        Some(raw) if is_json_null(raw) => (
            false,
            0,
            None,
            BTreeMap::new(),
            BTreeMap::new(),
            Vec::new(),
            None,
            Vec::new(),
        ),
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
            let taxes = match map.get("attack_taxes").map(Box::as_ref) {
                None => Vec::new(),
                Some(r) if is_json_null(r) => return Err(malformed("state.combat.attack_taxes")),
                Some(r) => parse_attack_taxes(r, "state.combat.attack_taxes")?,
            };
            let exalted = match map.get("exalted_count").map(Box::as_ref) {
                None => None,
                Some(r) if is_json_null(r) => None,
                Some(r) => Some(parse_exact_u64(r, "state.combat.exalted_count")?),
            };
            let required = match map.get("required_attackers").map(Box::as_ref) {
                None => Vec::new(),
                Some(r) => parse_sorted_unique_nonempty_strings(
                    r,
                    "state.combat.required_attackers",
                )?,
            };
            (had, cursor, declared, context, history, taxes, exalted, required)
        }
    };

    let (card_combat_mirrors, card_goads) = read_card_combat_mirrors_and_goads(verified)?;
    let eliminated_players = read_eliminated_players(verified)?;

    let input = AttackContinuationInput {
        participation,
        had_attacking_creature,
        blocker_cursor,
        declared_player_attacks,
        attack_target_context,
        last_attacks,
        card_combat_mirrors,
        attack_taxes,
        card_goads,
        eliminated_players,
        exalted_count,
        required_attackers,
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
        // Live attackers, blockers, or bands cannot exist when attackers were never declared.
        if !participation.attackers_declared
            && (!participation.attackers.is_empty()
                || !participation.blockers.is_empty()
                || !participation.bands.is_empty())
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
        // Validate `attack_bands` invariants (CR 702.22c).
        validate_attack_bands(&participation.bands, "state.combat.attack_bands")?;
        // Validate `attackers` keys/values are non-empty.
        for (attacker, target) in &participation.attackers {
            validate_object_id(attacker, &format!("state.combat.attackers.{attacker}"))?;
            validate_object_id(target, &format!("state.combat.attackers.{attacker}"))?;
        }
        // Validate `blockers` lists contain unique non-empty blocker ids.
        for (attacker, blocker_list) in &participation.blockers {
            validate_object_id(attacker, "state.combat.blockers")?;
            validate_unique_nonempty_list(
                blocker_list,
                &format!("state.combat.blockers.{attacker}"),
            )?;
        }
        // Live attacker targets must agree with frozen `attack_target_context` when present.
        for (attacker, target) in &participation.attackers {
            if let Some(ctx) = input.attack_target_context.get(attacker)
                && ctx.target != *target
            {
                return Err(malformed(&format!(
                    "state.combat.attack_target_context.{attacker}.target"
                )));
            }
        }
        // CR 702.22c: all band members recorded in `attack_target_context` must
        // attack the same target and defending player.
        for (band_idx, band) in participation.bands.iter().enumerate() {
            let mut band_aim: Option<(&str, AttackTargetKind, &str)> = None;
            for member in &band.members {
                if let Some(ctx) = input.attack_target_context.get(&member.object_id) {
                    let current = (
                        ctx.target.as_str(),
                        ctx.kind,
                        ctx.defending_player.as_str(),
                    );
                    if let Some(expected) = band_aim {
                        if current != expected {
                            return Err(malformed(&format!(
                                "state.combat.attack_bands[{band_idx}]"
                            )));
                        }
                    } else {
                        band_aim = Some(current);
                    }
                }
            }
        }
        // `blocker_cursor` must stay within `defending_players.len()` when declared.
        if !participation.defending_players.is_empty()
            && input.blocker_cursor > participation.defending_players.len() as u64
        {
            return Err(malformed("state.combat.blocker_cursor"));
        }
        // CR 702.83a: exalted_count cannot be nonzero before attackers are declared.
        if let Some(exalted) = input.exalted_count
            && exalted > 0
            && (!participation.attackers_declared || !input.had_attacking_creature)
        {
            return Err(malformed("state.combat.exalted_count"));
        }
    } else if input.had_attacking_creature
        || input.blocker_cursor != 0
        || input.declared_player_attacks.is_some()
        || !input.attack_target_context.is_empty()
        || !input.last_attacks.is_empty()
        || !input.attack_taxes.is_empty()
        || input.exalted_count.is_some()
        || !input.required_attackers.is_empty()
    {
        return Err(malformed("state.combat"));
    }

    if let Some(fact) = &input.declared_player_attacks {
        if fact.schema_version != 1 {
            return Err(unsupported(
                "state.combat.declared_player_attacks.schema_version",
            ));
        }
        validate_sorted_unique_nonempty_list(
            &fact.players,
            "state.combat.declared_player_attacks.players",
        )?;
    }

    validate_sorted_unique_nonempty_list(
        &input.required_attackers,
        "state.combat.required_attackers",
    )?;

    // Validate attack target context role consistency (including dual-role PW/Battle).
    for (attacker, ctx) in &input.attack_target_context {
        validate_attack_target_row(
            &ctx.target,
            ctx.kind,
            &ctx.defending_player,
            &input.card_combat_mirrors,
            &format!("state.combat.attack_target_context.{attacker}"),
        )?;
    }

    // Validate `last_attacks` role consistency.
    for (key, row) in &input.last_attacks {
        let row_path = format!("state.combat.last_attacks.{key}");
        validate_object_id(&row.attacker, &format!("{row_path}.attacker"))?;
        validate_attack_target_row(
            &row.target,
            row.kind,
            &row.defending_player,
            &input.card_combat_mirrors,
            &row_path,
        )?;
    }

    // Validate `attack_taxes`.
    for (idx, tax) in input.attack_taxes.iter().enumerate() {
        let tax_path = format!("state.combat.attack_taxes[{idx}]");
        validate_object_id(&tax.source, &format!("{tax_path}.source"))?;
        validate_seat_id(&tax.defender, None, &format!("{tax_path}.defender"))?;
        validate_sorted_unique_nonempty_list(
            &tax.exempt_attacker_ids,
            &format!("{tax_path}.exempt_attacker_ids"),
        )?;
    }

    // Validate `card_goads`: strictly sorted unique `goader` per card (matching state/goad.rs).
    for (card_id, rows) in &input.card_goads {
        let goad_path = format!("cards.{card_id}.goad_designations");
        let mut prev_goader: Option<&str> = None;
        for (idx, row) in rows.iter().enumerate() {
            let entry_path = format!("{goad_path}[{idx}]");
            validate_seat_id(&row.goader, None, &format!("{entry_path}.goader"))?;
            if let Some(prev) = prev_goader
                && row.goader.as_str() <= prev
            {
                return Err(malformed(&format!("{entry_path}.goader")));
            }
            prev_goader = Some(row.goader.as_str());
            if let GoadExpiryWire::NextTurn { turns_begun } = row.expiry
                && turns_begun == 0
            {
                return Err(malformed(&format!("{entry_path}.expiry.turns_begun")));
            }
            if row.created_event == Some(0) {
                return Err(malformed(&format!("{entry_path}.created_event")));
            }
        }
    }

    // Validate card-level `attacking` / `blocking` mirrors match live combat state.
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

fn validate_attack_target_row(
    target: &str,
    kind: AttackTargetKind,
    defending_player: &str,
    card_mirrors: &BTreeMap<String, CardCombatMirror>,
    path: &str,
) -> io::Result<()> {
    validate_object_id(target, &format!("{path}.target"))?;
    validate_seat_id(defending_player, None, &format!("{path}.defending_player"))?;
    match kind {
        AttackTargetKind::Player => {
            if target != defending_player {
                return Err(malformed(&format!("{path}.defending_player")));
            }
            if card_mirrors
                .get(target)
                .is_some_and(|m| m.battle_protector.is_some())
            {
                return Err(malformed(&format!("{path}.kind")));
            }
        }
        AttackTargetKind::Battle => {
            if target == defending_player {
                return Err(malformed(&format!("{path}.kind")));
            }
            if let Some(target_card) = card_mirrors.get(target) {
                match target_card.battle_protector.as_deref() {
                    Some(protector) if protector == defending_player => {}
                    Some(_) => return Err(malformed(path)),
                    None => {
                        return Err(malformed(&format!("cards.{target}.battle_protector")));
                    }
                }
            }
        }
        AttackTargetKind::Planeswalker => {
            if target == defending_player {
                return Err(malformed(&format!("{path}.kind")));
            }
        }
    }
    Ok(())
}

fn read_eliminated_players(verified: &VerifiedCheckpoint) -> io::Result<BTreeSet<String>> {
    let Some(players_raw) = verified.state_member(PLAYERS_KEY) else {
        return Ok(BTreeSet::new());
    };
    if is_json_null(players_raw) {
        return Err(malformed("players"));
    }
    let players_map = read_unique_raw_map(players_raw, "players")?;
    let mut eliminated = BTreeSet::new();
    for (seat, player_raw) in players_map {
        let player_path = format!("players.{seat}");
        validate_seat_id(&seat, None, &player_path)?;
        let player_map = read_unique_raw_map(player_raw.as_ref(), &player_path)?;
        if let Some(in_game_raw) = player_map.get("in_game").map(Box::as_ref) {
            let in_game = parse_exact_bool(in_game_raw, &format!("{player_path}.in_game"))?;
            if !in_game {
                eliminated.insert(seat);
            }
        }
    }
    Ok(eliminated)
}

fn read_card_combat_mirrors_and_goads(
    verified: &VerifiedCheckpoint,
) -> io::Result<(
    BTreeMap<String, CardCombatMirror>,
    BTreeMap<String, Vec<CardGoadWire>>,
)> {
    let Some(cards_raw) = verified.state_member(CARDS_KEY) else {
        return Ok((BTreeMap::new(), BTreeMap::new()));
    };
    if is_json_null(cards_raw) {
        return Err(malformed("cards"));
    }
    let cards_map = read_unique_raw_map(cards_raw, "cards")?;
    let mut mirrors = BTreeMap::new();
    let mut goads = BTreeMap::new();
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
            mirrors.insert(card_id.clone(), mirror);
        }
        if let Some(goad_raw) = card_map.get("goad_designations").map(Box::as_ref)
            && !is_json_null(goad_raw)
        {
            let rows = parse_card_goads(goad_raw, &format!("{card_path}.goad_designations"))?;
            if !rows.is_empty() {
                goads.insert(card_id, rows);
            }
        }
    }
    Ok((mirrors, goads))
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
        validate_object_id(&attacker, path)?;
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
        let kind_str =
            parse_nonempty_string(row_map["kind"].as_ref(), &format!("{row_path}.kind"))?;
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
        validate_object_id(&key, path)?;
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
        let kind_str =
            parse_nonempty_string(row_map["kind"].as_ref(), &format!("{row_path}.kind"))?;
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

fn parse_attack_taxes(raw: &RawValue, path: &str) -> io::Result<Vec<AttackTaxRow>> {
    let items = read_raw_array(raw, path)?;
    let mut out = Vec::with_capacity(items.len());
    for (idx, item) in items.iter().enumerate() {
        let item_path = format!("{path}[{idx}]");
        let map = read_unique_raw_map(item.as_ref(), &item_path)?;
        require_allowed_keys(
            &map,
            &["defender", "mana_generic", "source"],
            &["exempt_attacker_ids", "paid", "scope"],
            &item_path,
        )?;
        let source = parse_nonempty_string(map["source"].as_ref(), &format!("{item_path}.source"))?;
        let defender =
            parse_nonempty_string(map["defender"].as_ref(), &format!("{item_path}.defender"))?;
        let mana_generic =
            parse_exact_u64(map["mana_generic"].as_ref(), &format!("{item_path}.mana_generic"))?;
        let paid = match map.get("paid").map(Box::as_ref) {
            None => false,
            Some(r) => parse_exact_bool(r, &format!("{item_path}.paid"))?,
        };
        let exempt_attacker_ids = match map.get("exempt_attacker_ids").map(Box::as_ref) {
            None => Vec::new(),
            Some(r) => parse_sorted_unique_nonempty_strings(
                r,
                &format!("{item_path}.exempt_attacker_ids"),
            )?,
        };
        let scope = match map.get("scope").map(Box::as_ref) {
            None => None,
            Some(r) => {
                let scope_path = format!("{item_path}.scope");
                let text = parse_nonempty_string(r, &scope_path)?;
                Some(AttackTaxScopeWire::parse_exact(&text, &scope_path)?)
            }
        };
        out.push(AttackTaxRow {
            source,
            defender,
            mana_generic,
            paid,
            exempt_attacker_ids,
            scope,
        });
    }
    Ok(out)
}

fn parse_card_goads(raw: &RawValue, path: &str) -> io::Result<Vec<CardGoadWire>> {
    let items = read_raw_array(raw, path)?;
    let mut out = Vec::with_capacity(items.len());
    for (idx, item) in items.iter().enumerate() {
        let item_path = format!("{path}[{idx}]");
        let map = read_unique_raw_map(item.as_ref(), &item_path)?;
        require_allowed_keys(
            &map,
            &["expiry", "goader"],
            &["created_event"],
            &item_path,
        )?;
        let goader = parse_nonempty_string(map["goader"].as_ref(), &format!("{item_path}.goader"))?;
        let expiry_path = format!("{item_path}.expiry");
        let expiry_map = read_unique_raw_map(map["expiry"].as_ref(), &expiry_path)?;
        let kind = parse_nonempty_string(
            expiry_map
                .get("kind")
                .map(Box::as_ref)
                .ok_or_else(|| malformed(&expiry_path))?,
            &format!("{expiry_path}.kind"),
        )?;
        let expiry = match kind.as_str() {
            "next_turn" => {
                require_exact_keys(&expiry_map, &["kind", "turns_begun"], &expiry_path)?;
                let turns_begun = parse_exact_u64(
                    expiry_map["turns_begun"].as_ref(),
                    &format!("{expiry_path}.turns_begun"),
                )?;
                if turns_begun == 0 {
                    return Err(malformed(&format!("{expiry_path}.turns_begun")));
                }
                GoadExpiryWire::NextTurn { turns_begun }
            }
            "rest_of_game" => {
                require_exact_keys(&expiry_map, &["kind"], &expiry_path)?;
                GoadExpiryWire::RestOfGame
            }
            _ => return Err(malformed(&format!("{expiry_path}.kind"))),
        };
        let created_event = match map.get("created_event").map(Box::as_ref) {
            None => None,
            Some(r) if is_json_null(r) => None,
            Some(r) => {
                let id = parse_exact_u64(r, &format!("{item_path}.created_event"))?;
                if id == 0 {
                    return Err(malformed(&format!("{item_path}.created_event")));
                }
                Some(id)
            }
        };
        out.push(CardGoadWire {
            goader,
            expiry,
            created_event,
        });
    }
    Ok(out)
}

// ---------------------------------------------------------------------------
// Shared object-ref, seat, incarnation, band, CharacteristicFacts, and JSON
// helpers reused across `attack`, `battlefield`, and `combat_damage`.
// ---------------------------------------------------------------------------

pub(crate) fn require_exact_keys(
    map: &BTreeMap<String, Box<RawValue>>,
    expected: &[&str],
    path: &str,
) -> io::Result<()> {
    if map.len() != expected.len() || !expected.iter().all(|k| map.contains_key(*k)) {
        return Err(malformed(path));
    }
    Ok(())
}

pub(crate) fn require_allowed_keys(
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

pub(crate) fn read_raw_array(raw: &RawValue, path: &str) -> io::Result<Vec<Box<RawValue>>> {
    let text = raw.get().trim();
    if !text.starts_with('[') {
        return Err(malformed(path));
    }
    serde_json::from_str::<Vec<Box<RawValue>>>(text).map_err(|_| malformed(path))
}

pub(crate) fn read_optional_nonempty_string(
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

pub(crate) fn parse_nonempty_string(raw: &RawValue, path: &str) -> io::Result<String> {
    let value = parse_exact_string(raw, path)?;
    if value.is_empty() {
        return Err(malformed(path));
    }
    Ok(value)
}

pub(crate) fn validate_object_id(id: &str, path: &str) -> io::Result<()> {
    if id.is_empty() || id.trim() != id {
        return Err(malformed(path));
    }
    Ok(())
}

pub(crate) fn validate_seat_id(
    seat: &str,
    known_seats: Option<&BTreeSet<String>>,
    path: &str,
) -> io::Result<()> {
    if seat.is_empty() || seat.trim() != seat || seat.starts_with('$') {
        return Err(malformed(path));
    }
    if let Some(seats) = known_seats
        && !seats.contains(seat)
    {
        return Err(malformed(path));
    }
    Ok(())
}

pub(crate) fn parse_object_ref(raw: &RawValue, path: &str) -> io::Result<ObjectRef> {
    let map = read_unique_raw_map(raw, path)?;
    require_exact_keys(&map, &["id", "incarnation"], path)?;
    let id = parse_exact_u64(map["id"].as_ref(), &format!("{path}.id"))?;
    let inc_u64 = parse_exact_u64(map["incarnation"].as_ref(), &format!("{path}.incarnation"))?;
    let incarnation = u32::try_from(inc_u64).map_err(|_| malformed(&format!("{path}.incarnation")))?;
    if incarnation == 0 {
        return Err(malformed(&format!("{path}.incarnation")));
    }
    Ok(ObjectRef {
        id: ObjectId(id),
        incarnation,
    })
}

pub(crate) fn validate_incarnation_match(
    actual: ObjectRef,
    expected: ObjectRef,
    path: &str,
) -> io::Result<()> {
    if actual != expected {
        return Err(malformed(path));
    }
    Ok(())
}

pub(crate) fn card_wire_id(card: &Card) -> &str {
    card.legacy_identity()
        .map_or(card.public_ref.as_str(), |id| id.object_id.as_str())
}

pub(crate) fn object_ref_from_card(card: &Card) -> ObjectRef {
    card.reference()
}

pub(crate) fn validate_characteristic_facts_ref(
    facts: &CharacteristicFacts,
    expected: ObjectRef,
    path: &str,
) -> io::Result<()> {
    validate_incarnation_match(facts.reference, expected, path)
}

pub(crate) fn parse_continuous_object_identity(
    raw: &RawValue,
    path: &str,
) -> io::Result<ContinuousObjectIdentityWire> {
    let map = read_unique_raw_map(raw, path)?;
    require_exact_keys(&map, &["logical_object_id", "object_id"], path)?;
    let object_id = parse_nonempty_string(map["object_id"].as_ref(), &format!("{path}.object_id"))?;
    let logical_object_id = parse_nonempty_string(
        map["logical_object_id"].as_ref(),
        &format!("{path}.logical_object_id"),
    )?;
    Ok(ContinuousObjectIdentityWire {
        object_id,
        logical_object_id,
    })
}

pub(crate) fn parse_string_array(raw: &RawValue, path: &str) -> io::Result<Vec<String>> {
    let items = read_raw_array(raw, path)?;
    let mut out = Vec::with_capacity(items.len());
    for (idx, item) in items.iter().enumerate() {
        out.push(parse_exact_string(item.as_ref(), &format!("{path}[{idx}]"))?);
    }
    Ok(out)
}

pub(crate) fn parse_nonempty_string_array(raw: &RawValue, path: &str) -> io::Result<Vec<String>> {
    let items = read_raw_array(raw, path)?;
    let mut out = Vec::with_capacity(items.len());
    for (idx, item) in items.iter().enumerate() {
        out.push(parse_nonempty_string(item.as_ref(), &format!("{path}[{idx}]"))?);
    }
    Ok(out)
}

pub(crate) fn parse_sorted_unique_nonempty_strings(
    raw: &RawValue,
    path: &str,
) -> io::Result<Vec<String>> {
    let out = parse_nonempty_string_array(raw, path)?;
    validate_sorted_unique_nonempty_list(&out, path)?;
    Ok(out)
}

pub(crate) fn read_unique_string_list(raw: &RawValue, path: &str) -> io::Result<BTreeSet<String>> {
    let items = read_raw_array(raw, path)?;
    let mut out = BTreeSet::new();
    for (idx, item) in items.iter().enumerate() {
        let item_path = format!("{path}[{idx}]");
        let value = parse_exact_string(item.as_ref(), &item_path)?;
        if value.is_empty() || value.trim() != value || !out.insert(value) {
            return Err(malformed(&item_path));
        }
    }
    Ok(out)
}

pub(crate) fn read_unique_seat_list(
    raw: &RawValue,
    path: &str,
    player_seats: &BTreeSet<String>,
) -> io::Result<BTreeSet<String>> {
    let seats = read_unique_string_list(raw, path)?;
    for seat in &seats {
        if !player_seats.contains(seat) {
            return Err(malformed(path));
        }
    }
    Ok(seats)
}

pub(crate) fn validate_unique_nonempty_list(items: &[String], path: &str) -> io::Result<()> {
    let mut seen = BTreeSet::new();
    for item in items {
        if item.is_empty() || !seen.insert(item.as_str()) {
            return Err(malformed(path));
        }
    }
    Ok(())
}

pub(crate) fn validate_sorted_unique_nonempty_list(items: &[String], path: &str) -> io::Result<()> {
    if items.iter().any(String::is_empty) {
        return Err(malformed(path));
    }
    if items.windows(2).any(|pair| pair[0] >= pair[1]) {
        return Err(malformed(path));
    }
    Ok(())
}

/// Strictly validate CR 702.22c attack bands (closed member list, sorted unique
/// members, globally disjoint object IDs, strictly sorted bands).
pub(crate) fn validate_attack_bands(bands: &[VerifiedBand], path: &str) -> io::Result<()> {
    let mut global_members = BTreeSet::new();
    for (idx, band) in bands.iter().enumerate() {
        let members_path = format!("{path}[{idx}].members");
        if band.members.is_empty() {
            return Err(malformed(&members_path));
        }
        let mut band_object_ids = BTreeSet::new();
        for (m_idx, member) in band.members.iter().enumerate() {
            let member_path = format!("{members_path}[{m_idx}]");
            if member.object_id.is_empty()
                || member.logical_object_id.is_empty()
                || !band_object_ids.insert(member.object_id.as_str())
                || !global_members.insert(member.object_id.as_str())
            {
                return Err(malformed(&member_path));
            }
        }
        if band.members.windows(2).any(|pair| pair[0] >= pair[1]) {
            return Err(malformed(&members_path));
        }
    }
    if bands
        .windows(2)
        .any(|pair| pair[0].members >= pair[1].members)
    {
        return Err(malformed(path));
    }
    Ok(())
}

/// Strictly parse `state.combat.attack_bands` matching the closed
/// `quorune/banding_model.py` schema and rejecting unsorted bands or members.
pub(crate) fn parse_attack_bands(raw: &RawValue, path: &str) -> io::Result<Vec<VerifiedBand>> {
    let items = read_raw_array(raw, path)?;
    let mut bands = Vec::with_capacity(items.len());
    for (idx, item) in items.iter().enumerate() {
        let band_path = format!("{path}[{idx}]");
        let band_map = read_unique_raw_map(item.as_ref(), &band_path)?;
        require_exact_keys(&band_map, &["members"], &band_path)?;
        let members_path = format!("{band_path}.members");
        let member_items = read_raw_array(band_map["members"].as_ref(), &members_path)?;
        if member_items.is_empty() {
            return Err(malformed(&members_path));
        }
        let mut members = Vec::with_capacity(member_items.len());
        for (m_idx, member_raw) in member_items.iter().enumerate() {
            let member_path = format!("{members_path}[{m_idx}]");
            let identity = parse_continuous_object_identity(member_raw.as_ref(), &member_path)?;
            members.push(ParticipantIncarnation {
                object_id: identity.object_id,
                logical_object_id: identity.logical_object_id,
            });
        }
        bands.push(VerifiedBand { members });
    }
    validate_attack_bands(&bands, path)?;
    Ok(bands)
}

/// Strictly parse a chosen permanent color (rejects `Colorless` per CR 105.4).
pub(crate) fn parse_wire_mana_color(raw: &RawValue, path: &str) -> io::Result<ManaColor> {
    let name = parse_nonempty_string(raw, path)?;
    match name.to_ascii_lowercase().as_str() {
        "white" | "w" => Ok(ManaColor::White),
        "blue" | "u" => Ok(ManaColor::Blue),
        "black" | "b" => Ok(ManaColor::Black),
        "red" | "r" => Ok(ManaColor::Red),
        "green" | "g" => Ok(ManaColor::Green),
        _ => Err(malformed(path)),
    }
}

/// Canonical lowercase wire string for a chosen `ManaColor`.
pub(crate) const fn mana_color_wire_str(color: ManaColor) -> &'static str {
    match color {
        ManaColor::White => "white",
        ManaColor::Blue => "blue",
        ManaColor::Black => "black",
        ManaColor::Red => "red",
        ManaColor::Green => "green",
        ManaColor::Colorless => "colorless",
    }
}

/// Strictly parse a chosen Siege mode (`khans` / `dragons`).
pub(crate) fn parse_wire_siege_mode(raw: &RawValue, path: &str) -> io::Result<SiegeMode> {
    let mode = parse_nonempty_string(raw, path)?;
    match mode.to_ascii_lowercase().as_str() {
        "khans" => Ok(SiegeMode::Khans),
        "dragons" => Ok(SiegeMode::Dragons),
        _ => Err(malformed(path)),
    }
}

/// Canonical wire string for a `SiegeMode`.
pub(crate) const fn siege_mode_wire_str(mode: SiegeMode) -> &'static str {
    match mode {
        SiegeMode::Khans => "khans",
        SiegeMode::Dragons => "dragons",
    }
}

/// Copy a raw JSON object with unique keys into a mutable `serde_json::Map`.
pub(crate) fn copy_raw_object_to_value_map(
    raw: &RawValue,
    path: &str,
) -> io::Result<Map<String, Value>> {
    let raw_map = read_unique_raw_map(raw, path)?;
    let mut out = Map::with_capacity(raw_map.len());
    for (key, val) in raw_map {
        let parsed: Value =
            serde_json::from_str(val.get()).map_err(|_| malformed(&format!("{path}.{key}")))?;
        out.insert(key, parsed);
    }
    Ok(out)
}
