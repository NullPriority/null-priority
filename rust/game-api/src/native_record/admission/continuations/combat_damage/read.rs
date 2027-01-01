//! Strict fail-closed reader for the 12 `combat_damage` continuation fields on
//! `state.combat` plus CR 510 combat-damage assignment, keyword outcome,
//! trample+deathtouch+indestructible, commander-damage, and face-down privacy
//! validators:
//! 1. `damage_assignments`
//! 2. `damage_sequence_id`
//! 3. `damage_step_index`
//! 4. `damage_step_initialized`
//! 5. `first_strike_step`
//! 6. `ordinary_second_damage_combatants`
//! 7. `no_combat_damage_attackers`
//! 8. `blocking_requirements`
//! 9. `attack_bands`
//! 10. `attack_requirements`
//! 11. `required_attackers`
//! 12. `required_attacker_identities`
//!
//! Reuses shared helpers from `continuations::attack::read` and
//! `admission::combat::read::VerifiedBand`. Zero `serde_json::Value`
//! catch-alls; no parallel game state model.

use std::collections::{BTreeMap, BTreeSet};
use std::io;

#[cfg(test)]
use _np_rules_native::game::combat::DamageOutcomeBreakdown;
use _np_rules_native::game::combat::{CombatDamageTraits, DamageRecipientKind};
use _np_rules_native::game::state::CommanderDesignationId;
use serde_json::value::RawValue;

use crate::VerifiedCheckpoint;
use crate::native_record::admission::combat::read::VerifiedBand;
pub(crate) use crate::native_record::admission::continuations::attack::read::ContinuousObjectIdentityWire;
use crate::native_record::admission::continuations::attack::read::{
    parse_attack_bands, parse_continuous_object_identity, parse_nonempty_string,
    parse_nonempty_string_array, parse_sorted_unique_nonempty_strings, read_raw_array,
    require_exact_keys, validate_attack_bands, validate_sorted_unique_nonempty_list,
};
use crate::native_record::admission::{
    is_json_null, parse_exact_bool, parse_exact_i64, parse_exact_string, parse_exact_u64,
    read_unique_raw_map,
};
use crate::native_record_state::malformed;

/// Closed wire representation of `ResolvedBlockingRequirement` v1 / v2
/// (`quorune/blocking_requirement_model.py`).
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct VerifiedBlockingRequirement {
    pub(crate) schema_version: u64,
    pub(crate) requirement_id: String,
    pub(crate) attacker: ContinuousObjectIdentityWire,
    pub(crate) blocker: Option<ContinuousObjectIdentityWire>,
}

/// Lossless raw JSON object row for one legacy `CombatState.damage_assignments`
/// entry (avoids `serde_json::Value` while preserving exact field JSON).
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct RawDamageAssignmentRow {
    pub(crate) entries: BTreeMap<String, String>,
}

/// Permanent-type flags for CR 120.3c/d/e/h damage outcome resolution
/// (mirrors `rules-runtime/src/game/combat/damage.rs::DamageRecipientKind`).
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub(crate) struct DamageRecipientFlags {
    pub(crate) player: bool,
    pub(crate) creature: bool,
    pub(crate) planeswalker: bool,
    pub(crate) battle: bool,
}

impl DamageRecipientFlags {
    pub(crate) const PLAYER: Self = Self {
        player: true,
        creature: false,
        planeswalker: false,
        battle: false,
    };
    pub(crate) const CREATURE: Self = Self {
        player: false,
        creature: true,
        planeswalker: false,
        battle: false,
    };
    pub(crate) const PLANESWALKER: Self = Self {
        player: false,
        creature: false,
        planeswalker: true,
        battle: false,
    };
    pub(crate) const BATTLE: Self = Self {
        player: false,
        creature: false,
        planeswalker: false,
        battle: true,
    };

    pub(crate) const fn to_native_recipient_kind(self) -> DamageRecipientKind {
        DamageRecipientKind {
            creature: self.creature,
            planeswalker: self.planeswalker,
            battle: self.battle,
        }
    }

    pub(crate) fn parse_exact(value: &str, path: &str) -> io::Result<Self> {
        match value {
            "player" => Ok(Self::PLAYER),
            "creature" => Ok(Self::CREATURE),
            "planeswalker" => Ok(Self::PLANESWALKER),
            "battle" => Ok(Self::BATTLE),
            "creature_planeswalker" => Ok(Self {
                player: false,
                creature: true,
                planeswalker: true,
                battle: false,
            }),
            "creature_battle" => Ok(Self {
                player: false,
                creature: true,
                planeswalker: false,
                battle: true,
            }),
            _ => Err(malformed(path)),
        }
    }
}

/// Keyword traits affecting CR 120.3 / 510 / 702 combat damage resolution.
///
/// Mirrors `_np_rules_native::game::combat::CombatDamageTraits`.
/// `Keyword::{Infect, Wither, Toxic}` are now live variants in `artifacts.rs`;
/// `CombatDamageTraits::from_effective` still awaits counter wiring in
/// `events/damage.rs`.
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub(crate) struct DamageSourceTraitsWire {
    pub(crate) deathtouch: bool,
    pub(crate) trample: bool,
    pub(crate) lifelink: bool,
    pub(crate) infect: bool,
    pub(crate) wither: bool,
    pub(crate) toxic: u32,
    pub(crate) commander_designation: Option<String>,
}

impl DamageSourceTraitsWire {
    pub(crate) const fn to_native_traits(
        &self,
        commander: Option<CommanderDesignationId>,
    ) -> CombatDamageTraits {
        CombatDamageTraits {
            deathtouch: self.deathtouch,
            trample: self.trample,
            lifelink: self.lifelink,
            infect: self.infect,
            wither: self.wither,
            toxic: self.toxic,
            commander,
        }
    }
}

/// Rules-accurate breakdown of one combat damage hit (CR 120.3a-h / 702.2 /
/// 702.12 / 702.15 / 702.80 / 702.90 / 702.164 / 903.10a).
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub(crate) struct DamageOutcomeWire {
    pub(crate) life_loss: u32,
    pub(crate) poison_counters: u32,
    pub(crate) marked_damage: u32,
    pub(crate) deathtouch_mark: bool,
    pub(crate) minus_one_counters: u32,
    pub(crate) loyalty_counters_removed: u32,
    pub(crate) defense_counters_removed: u32,
    pub(crate) lifelink_gain: u32,
    pub(crate) commander_damage: Option<(String, u32)>,
    pub(crate) indestructible_prevents_destruction: bool,
}

impl DamageOutcomeWire {
    /// Verify parity against `rules-runtime`'s `DamageOutcomeBreakdown`.
    #[cfg(test)]
    pub(crate) fn matches_native_breakdown(&self, native: &DamageOutcomeBreakdown) -> bool {
        self.life_loss == native.life_loss
            && self.poison_counters == native.poison_counters
            && self.marked_damage == native.marked_damage
            && self.deathtouch_mark == native.deathtouch_mark
            && self.minus_one_counters == native.minus_one_counters
            && self.loyalty_counters_removed == native.loyalty_counters_removed
            && self.defense_counters_removed == native.defense_counters_removed
            && self.lifelink_gain == native.lifelink_gain
            && self.commander_damage.as_ref().map(|(_, amt)| *amt)
                == native.commander_damage.map(|(_, amt)| amt)
    }
}

/// Structured parsed view of a single CR 510 damage assignment row.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct ParsedDamageAssignment {
    pub(crate) source: String,
    pub(crate) target: String,
    pub(crate) amount: u32,
    pub(crate) target_kind: Option<DamageRecipientFlags>,
    pub(crate) source_traits: DamageSourceTraitsWire,
    pub(crate) target_indestructible: bool,
    pub(crate) target_toughness: Option<i32>,
    pub(crate) target_marked_damage: u32,
}

/// Redacted public projection of a damage assignment that conceals hidden
/// characteristics of face-down attackers or blockers (CR 708.2 / 708.9).
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct PublicDamageAssignmentView {
    pub(crate) source: String,
    pub(crate) target: String,
    pub(crate) amount: u32,
    pub(crate) source_concealed: bool,
    pub(crate) target_concealed: bool,
    pub(crate) visible_traits: Option<DamageSourceTraitsWire>,
}

/// Blocker lethal threshold snapshot for CR 702.19b trample validation.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct BlockerLethalState<'a> {
    pub(crate) object_id: &'a str,
    pub(crate) toughness: i32,
    pub(crate) marked_damage: u32,
    /// Note: Indestructible does NOT increase lethal damage threshold for trample
    /// assignment (CR 702.12b / 702.19b); it only prevents destruction at SBA.
    pub(crate) indestructible: bool,
    pub(crate) assigned_with_deathtouch: bool,
}

/// Validated wire snapshot for the 12 `combat_damage` continuation fields.
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub(crate) struct CombatDamageContinuationInput {
    pub(crate) damage_sequence_id: Option<String>,
    pub(crate) damage_step_index: u64,
    pub(crate) damage_step_initialized: bool,
    pub(crate) first_strike_step: bool,
    pub(crate) ordinary_second_damage_combatants: Vec<String>,
    pub(crate) damage_assignments: Vec<RawDamageAssignmentRow>,
    pub(crate) no_combat_damage_attackers: Vec<String>,
    pub(crate) blocking_requirements: Vec<VerifiedBlockingRequirement>,
    pub(crate) attack_bands: Vec<VerifiedBand>,
    pub(crate) attack_requirements: Vec<ContinuousObjectIdentityWire>,
    pub(crate) required_attackers: Vec<String>,
    pub(crate) required_attacker_identities: Vec<String>,
}

/// Forbidden raw keys that must never appear inside a damage assignment row
/// referencing a face-down concealed combatant (CR 708.2).
const FORBIDDEN_FACE_DOWN_DAMAGE_KEYS: &[&str] = &[
    "card_id",
    "face_up_characteristics",
    "oracle_id",
    "printed_name",
    "underlying_name",
];

/// CR 510.4 / 702.4 / 702.7: Determine whether a combatant deals combat damage
/// in the current damage step.
pub(crate) const fn source_deals_damage_in_step(
    has_first_strike: bool,
    has_double_strike: bool,
    in_ordinary_second: bool,
    step_index: u64,
    first_strike_step: bool,
) -> bool {
    match (step_index, first_strike_step) {
        (0, false) => true,
        (0, true) => has_first_strike || has_double_strike,
        (1, true) => has_double_strike || in_ordinary_second,
        _ => false,
    }
}

/// Creature lethal threshold before prevention and replacement (CR 702.2b / 702.19b).
/// Matches `rules-runtime/src/game/combat/damage.rs::remaining_creature_lethal`.
pub(crate) fn remaining_creature_lethal(toughness: i32, marked: u32, deathtouch: bool) -> u32 {
    let remaining = (toughness.max(0) as u32).saturating_sub(marked);
    if deathtouch {
        remaining.min(1)
    } else {
        remaining
    }
}

/// Compute the exact MTG rules outcome of dealing `amount` damage with `traits`
/// to `recipient` (CR 120.3 / 702.2 / 702.12 / 702.15 / 702.80 / 702.90 /
/// 702.164 / 903.10a).
pub(crate) fn compute_damage_outcome(
    traits: &DamageSourceTraitsWire,
    recipient: DamageRecipientFlags,
    amount: u32,
    target_indestructible: bool,
    combat: bool,
) -> DamageOutcomeWire {
    if amount == 0 {
        return DamageOutcomeWire::default();
    }
    let mut out = DamageOutcomeWire::default();
    if traits.lifelink {
        out.lifelink_gain = amount;
    }
    if recipient.player {
        if traits.infect {
            out.poison_counters = amount;
        } else {
            out.life_loss = amount;
        }
        if combat && traits.toxic > 0 {
            out.poison_counters = out.poison_counters.saturating_add(traits.toxic);
        }
        if combat && let Some(designation) = &traits.commander_designation {
            out.commander_damage = Some((designation.clone(), amount));
        }
    } else {
        if recipient.creature {
            if traits.infect || traits.wither {
                out.minus_one_counters = amount;
            } else {
                out.marked_damage = amount;
                out.deathtouch_mark = traits.deathtouch;
                // Indestructible prevents lethal/deathtouch destruction (CR 702.12b),
                // NOT toughness reduction to <= 0 from -1/-1 counters (CR 704.5f).
                out.indestructible_prevents_destruction = target_indestructible;
            }
        }
        if recipient.planeswalker {
            out.loyalty_counters_removed = amount;
        }
        if recipient.battle {
            out.defense_counters_removed = amount;
        }
    }
    out
}

/// Validate CR 702.19b trample spillover: if `spill_amount > 0`, every blocker
/// must be assigned at least `remaining_creature_lethal` damage. Indestructible
/// blockers still only require lethal damage before trampling over.
pub(crate) fn validate_trample_assignment(
    blockers: &[BlockerLethalState<'_>],
    spill_amount: u32,
    assigned_by_blocker: &BTreeMap<String, u32>,
) -> io::Result<()> {
    if spill_amount == 0 {
        return Ok(());
    }
    for blocker in blockers {
        let assigned = assigned_by_blocker
            .get(blocker.object_id)
            .copied()
            .unwrap_or(0);
        let lethal = remaining_creature_lethal(
            blocker.toughness,
            blocker.marked_damage,
            blocker.assigned_with_deathtouch,
        );
        if assigned < lethal {
            return Err(malformed(&format!(
                "state.combat.damage_assignments.trample.{}",
                blocker.object_id
            )));
        }
    }
    Ok(())
}

/// Validate a CR 510 damage assignment batch for positive amounts, unique
/// `(source, target)` pairs, and exact power allocation per source.
pub(crate) fn validate_cr510_assignment_batch(
    assignments: &[ParsedDamageAssignment],
    expected_power_by_source: &BTreeMap<String, u32>,
) -> io::Result<()> {
    let mut used_pairs = BTreeSet::new();
    let mut totals = BTreeMap::<&str, u64>::new();
    for (idx, row) in assignments.iter().enumerate() {
        let path = format!("state.combat.damage_assignments[{idx}]");
        if row.source.is_empty() || row.target.is_empty() || row.amount == 0 {
            return Err(malformed(&path));
        }
        if !used_pairs.insert((row.source.as_str(), row.target.as_str())) {
            return Err(malformed(&path));
        }
        *totals.entry(row.source.as_str()).or_default() += u64::from(row.amount);
    }
    for (source, &expected_power) in expected_power_by_source {
        let assigned = totals.get(source.as_str()).copied().unwrap_or(0);
        if assigned != u64::from(expected_power) {
            return Err(malformed(&format!(
                "state.combat.damage_assignments.{source}"
            )));
        }
    }
    Ok(())
}

/// Project a damage assignment for `viewer`, concealing hidden keyword traits
/// on face-down combatants unless `viewer` is authorized via `visible_to`.
pub(crate) fn redact_face_down_damage_row(
    row: &ParsedDamageAssignment,
    concealed_objects: &BTreeSet<String>,
    viewer: Option<&str>,
    visible_to: &BTreeMap<String, BTreeSet<String>>,
) -> PublicDamageAssignmentView {
    let is_hidden = |oid: &str| {
        concealed_objects.contains(oid)
            && !viewer.is_some_and(|seat| {
                visible_to
                    .get(oid)
                    .is_some_and(|seats| seats.contains(seat))
            })
    };
    let source_concealed = is_hidden(&row.source);
    let target_concealed = is_hidden(&row.target);
    PublicDamageAssignmentView {
        source: row.source.clone(),
        target: row.target.clone(),
        amount: row.amount,
        source_concealed,
        target_concealed,
        visible_traits: (!source_concealed).then(|| row.source_traits.clone()),
    }
}

/// Reject raw damage assignment rows that leak secret underlying card identity
/// for any face-down concealed attacker or blocker (CR 708.2).
pub(crate) fn validate_damage_privacy(
    input: &CombatDamageContinuationInput,
    concealed_objects: &BTreeSet<String>,
) -> io::Result<()> {
    for (idx, row) in input.damage_assignments.iter().enumerate() {
        let path = format!("state.combat.damage_assignments[{idx}]");
        let source_hidden = row
            .entries
            .get("source")
            .and_then(|raw| serde_json::from_str::<String>(raw).ok())
            .is_some_and(|id| concealed_objects.contains(&id));
        let target_hidden = row
            .entries
            .get("target")
            .and_then(|raw| serde_json::from_str::<String>(raw).ok())
            .is_some_and(|id| concealed_objects.contains(&id));
        if source_hidden || target_hidden {
            for &forbidden in FORBIDDEN_FACE_DOWN_DAMAGE_KEYS {
                if row.entries.contains_key(forbidden) {
                    return Err(malformed(&format!("{path}.{forbidden}")));
                }
            }
        }
    }
    Ok(())
}

/// Strictly parse structured CR 510 fields out of a [`RawDamageAssignmentRow`]
/// when present. Minimal legacy rows lacking `source`/`target`/`amount` return `Ok(None)`.
pub(crate) fn parse_damage_assignment_row(
    row: &RawDamageAssignmentRow,
    path: &str,
) -> io::Result<Option<ParsedDamageAssignment>> {
    let (Some(src_raw), Some(dst_raw), Some(amt_raw)) = (
        row.entries.get("source"),
        row.entries.get("target"),
        row.entries.get("amount"),
    ) else {
        return Ok(None);
    };
    let source = parse_exact_string(
        RawValue::from_string(src_raw.clone())
            .map_err(|_| malformed(&format!("{path}.source")))?
            .as_ref(),
        &format!("{path}.source"),
    )?;
    let target = parse_exact_string(
        RawValue::from_string(dst_raw.clone())
            .map_err(|_| malformed(&format!("{path}.target")))?
            .as_ref(),
        &format!("{path}.target"),
    )?;
    let amt_u64 = parse_exact_u64(
        RawValue::from_string(amt_raw.clone())
            .map_err(|_| malformed(&format!("{path}.amount")))?
            .as_ref(),
        &format!("{path}.amount"),
    )?;
    let amount = u32::try_from(amt_u64).map_err(|_| malformed(&format!("{path}.amount")))?;
    if source.is_empty() || target.is_empty() {
        return Err(malformed(path));
    }

    let target_kind = match row.entries.get("target_kind") {
        None => None,
        Some(raw_str) => {
            let rv = RawValue::from_string(raw_str.clone())
                .map_err(|_| malformed(&format!("{path}.target_kind")))?;
            if is_json_null(rv.as_ref()) {
                None
            } else {
                let text = parse_nonempty_string(rv.as_ref(), &format!("{path}.target_kind"))?;
                Some(DamageRecipientFlags::parse_exact(
                    &text,
                    &format!("{path}.target_kind"),
                )?)
            }
        }
    };

    let read_bool = |key: &str| -> io::Result<bool> {
        match row.entries.get(key) {
            None => Ok(false),
            Some(raw_str) => {
                let rv = RawValue::from_string(raw_str.clone())
                    .map_err(|_| malformed(&format!("{path}.{key}")))?;
                parse_exact_bool(rv.as_ref(), &format!("{path}.{key}"))
            }
        }
    };

    let toxic = match row.entries.get("toxic") {
        None => 0,
        Some(raw_str) => {
            let rv = RawValue::from_string(raw_str.clone())
                .map_err(|_| malformed(&format!("{path}.toxic")))?;
            let val = parse_exact_u64(rv.as_ref(), &format!("{path}.toxic"))?;
            u32::try_from(val).map_err(|_| malformed(&format!("{path}.toxic")))?
        }
    };

    let commander_designation = match row.entries.get("commander_designation") {
        None => None,
        Some(raw_str) => {
            let rv = RawValue::from_string(raw_str.clone())
                .map_err(|_| malformed(&format!("{path}.commander_designation")))?;
            if is_json_null(rv.as_ref()) {
                None
            } else {
                Some(parse_nonempty_string(
                    rv.as_ref(),
                    &format!("{path}.commander_designation"),
                )?)
            }
        }
    };

    let target_toughness = match row.entries.get("target_toughness") {
        None => None,
        Some(raw_str) => {
            let rv = RawValue::from_string(raw_str.clone())
                .map_err(|_| malformed(&format!("{path}.target_toughness")))?;
            if is_json_null(rv.as_ref()) {
                None
            } else {
                let val = parse_exact_i64(rv.as_ref(), &format!("{path}.target_toughness"))?;
                Some(i32::try_from(val).map_err(|_| malformed(&format!("{path}.target_toughness")))?)
            }
        }
    };

    let target_marked_damage = match row.entries.get("target_marked_damage") {
        None => 0,
        Some(raw_str) => {
            let rv = RawValue::from_string(raw_str.clone())
                .map_err(|_| malformed(&format!("{path}.target_marked_damage")))?;
            let val = parse_exact_u64(rv.as_ref(), &format!("{path}.target_marked_damage"))?;
            u32::try_from(val).map_err(|_| malformed(&format!("{path}.target_marked_damage")))?
        }
    };

    Ok(Some(ParsedDamageAssignment {
        source,
        target,
        amount,
        target_kind,
        source_traits: DamageSourceTraitsWire {
            deathtouch: read_bool("deathtouch")?,
            trample: read_bool("trample")?,
            lifelink: read_bool("lifelink")?,
            infect: read_bool("infect")?,
            wither: read_bool("wither")?,
            toxic,
            commander_designation,
        },
        target_indestructible: read_bool("target_indestructible")?,
        target_toughness,
        target_marked_damage,
    }))
}

/// Read and strictly validate all 12 `combat_damage` continuation fields from
/// `verified.state_member("combat")`.
pub(crate) fn read_combat_damage_continuation(
    verified: &VerifiedCheckpoint,
) -> io::Result<CombatDamageContinuationInput> {
    let Some(combat_raw) = verified.state_member("combat") else {
        return Ok(CombatDamageContinuationInput::default());
    };
    if is_json_null(combat_raw) {
        return Ok(CombatDamageContinuationInput::default());
    }
    let map = read_unique_raw_map(combat_raw, "state.combat")?;

    let damage_sequence_id = match map.get("damage_sequence_id").map(Box::as_ref) {
        None => None,
        Some(raw) if is_json_null(raw) => None,
        Some(raw) => Some(parse_nonempty_string(
            raw,
            "state.combat.damage_sequence_id",
        )?),
    };

    let damage_step_index = match map.get("damage_step_index").map(Box::as_ref) {
        None => 0,
        Some(raw) => parse_exact_u64(raw, "state.combat.damage_step_index")?,
    };

    let damage_step_initialized = match map.get("damage_step_initialized").map(Box::as_ref) {
        None => false,
        Some(raw) => parse_exact_bool(raw, "state.combat.damage_step_initialized")?,
    };

    let first_strike_step = match map.get("first_strike_step").map(Box::as_ref) {
        None => false,
        Some(raw) => parse_exact_bool(raw, "state.combat.first_strike_step")?,
    };

    let ordinary_second_damage_combatants = match map
        .get("ordinary_second_damage_combatants")
        .map(Box::as_ref)
    {
        None => Vec::new(),
        Some(raw) => parse_nonempty_string_array(
            raw,
            "state.combat.ordinary_second_damage_combatants",
        )?,
    };

    let damage_assignments = match map.get("damage_assignments").map(Box::as_ref) {
        None => Vec::new(),
        Some(raw) => parse_damage_assignments(raw, "state.combat.damage_assignments")?,
    };

    let no_combat_damage_attackers = match map.get("no_combat_damage_attackers").map(Box::as_ref) {
        None => Vec::new(),
        Some(raw) => parse_sorted_unique_nonempty_strings(
            raw,
            "state.combat.no_combat_damage_attackers",
        )?,
    };

    let blocking_requirements = match map.get("blocking_requirements").map(Box::as_ref) {
        None => Vec::new(),
        Some(raw) => parse_blocking_requirements(raw, "state.combat.blocking_requirements")?,
    };

    let attack_bands = match map.get("attack_bands").map(Box::as_ref) {
        None => Vec::new(),
        Some(raw) => parse_attack_bands(raw, "state.combat.attack_bands")?,
    };

    let attack_requirements = match map.get("attack_requirements").map(Box::as_ref) {
        None => Vec::new(),
        Some(raw) => parse_attack_requirements(raw, "state.combat.attack_requirements")?,
    };

    let required_attackers = match map.get("required_attackers").map(Box::as_ref) {
        None => Vec::new(),
        Some(raw) => {
            parse_sorted_unique_nonempty_strings(raw, "state.combat.required_attackers")?
        }
    };

    let required_attacker_identities =
        match map.get("required_attacker_identities").map(Box::as_ref) {
            None => Vec::new(),
            Some(raw) => parse_sorted_unique_nonempty_strings(
                raw,
                "state.combat.required_attacker_identities",
            )?,
        };

    let input = CombatDamageContinuationInput {
        damage_sequence_id,
        damage_step_index,
        damage_step_initialized,
        first_strike_step,
        ordinary_second_damage_combatants,
        damage_assignments,
        no_combat_damage_attackers,
        blocking_requirements,
        attack_bands,
        attack_requirements,
        required_attackers,
        required_attacker_identities,
    };
    validate_damage_step_invariants(&input)?;
    Ok(input)
}

/// Validate all cross-field invariants on a `CombatDamageContinuationInput`
/// before restoring or writing a checkpoint.
pub(crate) fn validate_damage_step_invariants(
    input: &CombatDamageContinuationInput,
) -> io::Result<()> {
    if let Some(seq_id) = &input.damage_sequence_id
        && seq_id.is_empty()
    {
        return Err(malformed("state.combat.damage_sequence_id"));
    }

    if input.damage_step_index > 1 {
        return Err(malformed("state.combat.damage_step_index"));
    }

    if !input.damage_step_initialized {
        if input.damage_step_index != 0 {
            return Err(malformed("state.combat.damage_step_index"));
        }
        if input.first_strike_step {
            return Err(malformed("state.combat.first_strike_step"));
        }
        if !input.damage_assignments.is_empty() {
            return Err(malformed("state.combat.damage_assignments"));
        }
        if !input.ordinary_second_damage_combatants.is_empty() {
            return Err(malformed("state.combat.ordinary_second_damage_combatants"));
        }
    } else {
        // Real stock Python `(damage_step_index, first_strike_step)` pairs:
        // - `(0, false)`: initialized ordinary-only step
        // - `(0, true)`: first-strike damage step
        // - `(1, true)`: ordinary damage step following first strike
        match (input.damage_step_index, input.first_strike_step) {
            (0, false) => {
                if !input.ordinary_second_damage_combatants.is_empty() {
                    return Err(malformed("state.combat.ordinary_second_damage_combatants"));
                }
            }
            (0, true) | (1, true) => {}
            _ => return Err(malformed("state.combat.damage_step_index")),
        }
    }

    let mut seen_ordinary = BTreeSet::new();
    for combatant in &input.ordinary_second_damage_combatants {
        if combatant.is_empty() || !seen_ordinary.insert(combatant.as_str()) {
            return Err(malformed("state.combat.ordinary_second_damage_combatants"));
        }
    }

    validate_sorted_unique_nonempty_list(
        &input.no_combat_damage_attackers,
        "state.combat.no_combat_damage_attackers",
    )?;
    validate_sorted_unique_nonempty_list(
        &input.required_attackers,
        "state.combat.required_attackers",
    )?;
    validate_sorted_unique_nonempty_list(
        &input.required_attacker_identities,
        "state.combat.required_attacker_identities",
    )?;
    validate_blocking_requirements(&input.blocking_requirements)?;
    validate_attack_bands(&input.attack_bands, "state.combat.attack_bands")?;
    validate_attack_requirements(&input.attack_requirements)?;

    Ok(())
}

fn parse_damage_assignments(
    raw: &RawValue,
    path: &str,
) -> io::Result<Vec<RawDamageAssignmentRow>> {
    let items = read_raw_array(raw, path)?;
    let mut rows = Vec::with_capacity(items.len());
    for (idx, item) in items.iter().enumerate() {
        let row_path = format!("{path}[{idx}]");
        let map = read_unique_raw_map(item.as_ref(), &row_path)?;
        let entries = map
            .into_iter()
            .map(|(key, val)| (key, val.get().trim().to_owned()))
            .collect();
        rows.push(RawDamageAssignmentRow { entries });
    }
    Ok(rows)
}

fn parse_blocking_requirements(
    raw: &RawValue,
    path: &str,
) -> io::Result<Vec<VerifiedBlockingRequirement>> {
    const CLOSED_KEYS: &[&str] = &["attacker", "blocker", "requirement_id", "schema_version"];
    let items = read_raw_array(raw, path)?;
    let mut out = Vec::with_capacity(items.len());
    let mut seen_ids = BTreeSet::new();

    for (idx, item) in items.iter().enumerate() {
        let item_path = format!("{path}[{idx}]");
        let map = read_unique_raw_map(item.as_ref(), &item_path)?;
        require_exact_keys(&map, CLOSED_KEYS, &item_path)?;

        let schema_version = parse_exact_u64(
            map["schema_version"].as_ref(),
            &format!("{item_path}.schema_version"),
        )?;
        let requirement_id = parse_nonempty_string(
            map["requirement_id"].as_ref(),
            &format!("{item_path}.requirement_id"),
        )?;
        if !seen_ids.insert(requirement_id.clone()) {
            return Err(malformed(&format!("{item_path}.requirement_id")));
        }

        let attacker = parse_continuous_object_identity(
            map["attacker"].as_ref(),
            &format!("{item_path}.attacker"),
        )?;
        let blocker_raw = map["blocker"].as_ref();
        let blocker = if is_json_null(blocker_raw) {
            None
        } else {
            Some(parse_continuous_object_identity(
                blocker_raw,
                &format!("{item_path}.blocker"),
            )?)
        };

        let expected_version = if blocker.is_some() { 1 } else { 2 };
        if schema_version != expected_version {
            return Err(malformed(&format!("{item_path}.schema_version")));
        }
        if blocker
            .as_ref()
            .is_some_and(|b| b.object_id == attacker.object_id)
        {
            return Err(malformed(&format!("{item_path}.blocker.object_id")));
        }

        out.push(VerifiedBlockingRequirement {
            schema_version,
            requirement_id,
            attacker,
            blocker,
        });
    }
    Ok(out)
}

fn parse_attack_requirements(
    raw: &RawValue,
    path: &str,
) -> io::Result<Vec<ContinuousObjectIdentityWire>> {
    let items = read_raw_array(raw, path)?;
    let mut out = Vec::with_capacity(items.len());
    for (idx, item) in items.iter().enumerate() {
        let item_path = format!("{path}[{idx}]");
        out.push(parse_continuous_object_identity(item.as_ref(), &item_path)?);
    }
    if out.windows(2).any(|pair| pair[0] >= pair[1]) {
        return Err(malformed(path));
    }
    Ok(out)
}

fn validate_blocking_requirements(values: &[VerifiedBlockingRequirement]) -> io::Result<()> {
    let mut seen_ids = BTreeSet::new();
    for (idx, req) in values.iter().enumerate() {
        let item_path = format!("state.combat.blocking_requirements[{idx}]");
        if req.requirement_id.is_empty() || !seen_ids.insert(req.requirement_id.as_str()) {
            return Err(malformed(&format!("{item_path}.requirement_id")));
        }
        let expected_version = if req.blocker.is_some() { 1 } else { 2 };
        if req.schema_version != expected_version {
            return Err(malformed(&format!("{item_path}.schema_version")));
        }
        if req.attacker.object_id.is_empty() || req.attacker.logical_object_id.is_empty() {
            return Err(malformed(&format!("{item_path}.attacker")));
        }
        if let Some(blocker) = &req.blocker {
            if blocker.object_id.is_empty() || blocker.logical_object_id.is_empty() {
                return Err(malformed(&format!("{item_path}.blocker")));
            }
            if blocker.object_id == req.attacker.object_id {
                return Err(malformed(&format!("{item_path}.blocker.object_id")));
            }
        }
    }
    Ok(())
}

fn validate_attack_requirements(values: &[ContinuousObjectIdentityWire]) -> io::Result<()> {
    for (idx, req) in values.iter().enumerate() {
        if req.object_id.is_empty() || req.logical_object_id.is_empty() {
            return Err(malformed(&format!(
                "state.combat.attack_requirements[{idx}]"
            )));
        }
    }
    if values.windows(2).any(|pair| pair[0] >= pair[1]) {
        return Err(malformed("state.combat.attack_requirements"));
    }
    Ok(())
}
