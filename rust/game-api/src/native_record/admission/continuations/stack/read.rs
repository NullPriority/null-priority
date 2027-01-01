//! Strict read-only admission validator for the `stack` continuation cell
//! (17 legacy fields across `GameState.stack`, `GameState.spell_resolution_name_ledger`,
//! and `StackItem.*`).
//!
//! Reuses `_np_rules_native::game::{scheduler::StackKind, state::Zone}` and
//! `crate::native_record::admission` helpers. No parallel game state model.

use std::collections::{BTreeMap, BTreeSet};
use std::io;

use _np_rules_native::game::artifacts::CastMethod;
use _np_rules_native::game::scheduler::StackKind;
use _np_rules_native::game::state::Zone;
use serde_json::value::RawValue;

use crate::VerifiedCheckpoint;
use crate::native_record::admission::{
    is_json_null, parse_exact_bool, parse_exact_string, parse_exact_u64, read_unique_raw_map,
};
use crate::native_record_state::malformed;

/// Canonical WUBRG order for `StackItem.mana_colors_spent`.
pub(crate) const WUBRG: [char; 5] = ['W', 'U', 'B', 'R', 'G'];

/// Closed set of concrete mana symbols for `StackItem.mana_spent_counts.amounts`.
pub(crate) const MANA_SYMBOLS: [char; 6] = ['W', 'U', 'B', 'R', 'G', 'C'];

/// Reuses `rules-runtime`'s `StackKind` while representing the missing
/// `spell_copy` variant explicitly so `apply.rs` can reject it with `Unsupported`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum StackFrameKind {
    Core(StackKind),
    SpellCopy,
}

impl StackFrameKind {
    pub(crate) fn parse_wire(raw: &str, path: &str) -> io::Result<Self> {
        match raw {
            "spell" => Ok(Self::Core(StackKind::Spell)),
            "spell_copy" => Ok(Self::SpellCopy),
            "activated_ability" => Ok(Self::Core(StackKind::ActivatedAbility)),
            "triggered_ability" => Ok(Self::Core(StackKind::TriggeredAbility)),
            _ => Err(malformed(path)),
        }
    }

    pub(crate) fn as_wire_str(self) -> &'static str {
        match self {
            Self::Core(StackKind::Spell) => "spell",
            Self::SpellCopy => "spell_copy",
            Self::Core(StackKind::ActivatedAbility) => "activated_ability",
            Self::Core(StackKind::TriggeredAbility) => "triggered_ability",
        }
    }

    pub(crate) fn is_spell(self) -> bool {
        matches!(self, Self::Core(StackKind::Spell))
    }
}

/// Validated `history` sub-object inside `spell_resolution_name_ledger`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct ValidatedNameHistory {
    pub(crate) schema_version: u64,
    pub(crate) names_by_controller: BTreeMap<String, Vec<String>>,
}

/// Validated `cast_history` sub-object inside `spell_resolution_name_ledger` v2.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct ValidatedCastHistory {
    pub(crate) schema_version: u64,
    pub(crate) counts_by_caster: BTreeMap<String, BTreeMap<String, u64>>,
}

/// Validated `GameState.spell_resolution_name_ledger` payload.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct ValidatedNameLedger {
    pub(crate) schema_version: u8,
    pub(crate) history: ValidatedNameHistory,
    pub(crate) pending_count: usize,
    pub(crate) cast_history: Option<ValidatedCastHistory>,
    pub(crate) raw_json: String,
}

/// Lossless presence tracking for `spell_resolution_name_ledger`.
/// `Absent` and `Null` never collapse into an empty v1 ledger.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) enum LedgerPresence {
    Absent,
    Null,
    Present(ValidatedNameLedger),
}

/// Validated `StackItem.mana_spent_counts` closed schema.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct ValidatedManaSpentCounts {
    pub(crate) schema_version: u64,
    pub(crate) object_id: String,
    pub(crate) logical_object_id: String,
    pub(crate) amounts: [u32; 6],
}

/// Summary of an announcement target snapshot inside `StackItem.context.target_snapshots`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct TargetSnapshotSummary {
    pub(crate) reference: String,
    pub(crate) category: String,
    pub(crate) object_id: Option<String>,
    pub(crate) zone_change_counter: Option<u32>,
    pub(crate) zone: Option<Zone>,
    pub(crate) stack_id: Option<String>,
}

/// Validated wire view of a single `StackItem` covering the assigned continuation fields.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct ValidatedStackFrame {
    pub(crate) stack_id: String,
    pub(crate) reference: String,
    pub(crate) ordinal: u64,
    pub(crate) kind: StackFrameKind,
    pub(crate) controller: Option<String>,
    pub(crate) label: String,
    pub(crate) card_object_id: Option<String>,
    pub(crate) card_incarnation: Option<u32>,
    pub(crate) targets: Vec<String>,
    pub(crate) modes: Vec<String>,
    pub(crate) x_value: Option<u32>,
    pub(crate) y_value: Option<u32>,
    pub(crate) chosen_face: Option<String>,
    pub(crate) notes: String,
    pub(crate) default_destination: Option<String>,
    pub(crate) visibility: Vec<String>,
    pub(crate) has_context: bool,
    pub(crate) cast_origin: Option<Zone>,
    pub(crate) context_mana_spent_total: Option<u64>,
    pub(crate) target_groups: BTreeMap<String, Vec<String>>,
    pub(crate) target_snapshots: BTreeMap<String, TargetSnapshotSummary>,
    pub(crate) damage_allocations: BTreeMap<String, u32>,
    pub(crate) cost_option: Option<String>,
    pub(crate) cast_method: Option<CastMethod>,
    pub(crate) kicked: bool,
    pub(crate) multikicker_count: u32,
    pub(crate) convoke: bool,
    pub(crate) delve: bool,
    pub(crate) improvise: bool,
    pub(crate) granted_improvise: bool,
    pub(crate) escape_exiled_ids: Vec<String>,
    pub(crate) mana_colors_spent: Vec<char>,
    pub(crate) referred_object_ids: Vec<String>,
    pub(crate) mana_spent_counts: Option<ValidatedManaSpentCounts>,
    pub(crate) raw_json: String,
}

/// Privacy-bounded projection of a `ValidatedStackFrame` for a specific viewer.
/// Never exposes `notes` or hidden stack entries to unauthorized seats.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct RedactedStackFrame {
    pub(crate) reference: String,
    pub(crate) kind: StackFrameKind,
    pub(crate) label: String,
    pub(crate) targets: Vec<String>,
    pub(crate) notes: Option<String>,
    pub(crate) referred_object_ids: Vec<String>,
}

/// Validated checkpoint view for the `stack` continuation cell.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct StackContinuationInput {
    pub(crate) stack_present: bool,
    pub(crate) stack_raw_json: Option<String>,
    pub(crate) entries: Vec<ValidatedStackFrame>,
    pub(crate) spell_resolution_name_ledger: LedgerPresence,
    pub(crate) ledger_raw_json: Option<String>,
}

/// Enforce the `StackItem.x_value` / `StackItem.y_value` invariant:
/// when `y_value` is present, `x_value` must also be present.
pub(crate) fn validate_xy(x: Option<u32>, y: Option<u32>) -> io::Result<()> {
    if y.is_some() && x.is_none() {
        return Err(malformed("stack.y_value requires stack.x_value"));
    }
    Ok(())
}

/// Map a wire `context.cost_option` string onto `rules-runtime`'s `CastMethod`.
/// `"kicker"` / `"multikicker"` ride on `CastMethod::Printed` and return `Ok(None)`
/// so callers track them strictly via `kicked` / `multikicker_count`.
pub(crate) fn classify_cast_method(
    cost_option: Option<&str>,
    path: &str,
) -> io::Result<Option<CastMethod>> {
    let Some(opt) = cost_option else {
        return Ok(None);
    };
    if opt.is_empty() {
        return Err(malformed(path));
    }
    match opt {
        "normal" | "printed" => Ok(Some(CastMethod::Printed)),
        "overload" => Ok(Some(CastMethod::Overload)),
        "cleave" => Ok(Some(CastMethod::Cleave)),
        "awaken" => Ok(Some(CastMethod::Awaken)),
        "flashback" => Ok(Some(CastMethod::Flashback)),
        "granted_flashback" => Ok(Some(CastMethod::GrantedFlashback)),
        "escape" => Ok(Some(CastMethod::Escape)),
        "evoke" => Ok(Some(CastMethod::Evoke)),
        "bestow" => Ok(Some(CastMethod::Bestow)),
        "madness" => Ok(Some(CastMethod::Madness)),
        "spectacle" => Ok(Some(CastMethod::Spectacle)),
        "foretell" => Ok(Some(CastMethod::Foretell)),
        "plot" => Ok(Some(CastMethod::Plot)),
        "warp" => Ok(Some(CastMethod::Warp)),
        "alternative_fixed_mana" => Ok(Some(CastMethod::AlternativeFixedMana)),
        "web_slinging" => Ok(Some(CastMethod::WebSlinging)),
        "graveyard_discard" => Ok(Some(CastMethod::GraveyardDiscard)),
        "graveyard_paid" => Ok(Some(CastMethod::GraveyardPaid)),
        "jump_start" => Ok(Some(CastMethod::JumpStart)),
        "aftermath" => Ok(Some(CastMethod::Aftermath)),
        "harmonize" => Ok(Some(CastMethod::Harmonize)),
        "offering" => Ok(Some(CastMethod::Offering)),
        "sneak" => Ok(Some(CastMethod::Sneak)),
        "without_mana_cost" => Ok(Some(CastMethod::WithoutManaCost)),
        "kicker" | "multikicker" => Ok(None),
        _ => Err(malformed(path)),
    }
}

/// Validate `StackItem.modes`: every mode ID must be non-empty and unique
/// (order-preserving, supporting modal `mode_count > 1`).
pub(crate) fn validate_modes(modes: &[String]) -> io::Result<Vec<String>> {
    let mut seen = BTreeSet::new();
    for mode in modes {
        if mode.is_empty() {
            return Err(malformed("stack.modes contains empty mode id"));
        }
        if !seen.insert(mode.as_str()) {
            return Err(malformed("stack.modes contains duplicate mode id"));
        }
    }
    Ok(modes.to_vec())
}

/// Validate cast-route invariants matching `CostDeclaration::validate_for` and
/// CR alternate-cast origin rules.
pub(crate) fn validate_cast_route_invariants(
    cast_method: Option<CastMethod>,
    cast_origin: Option<Zone>,
    x_value: Option<u32>,
    kicked: bool,
    multikicker_count: u32,
    escape_exiled_ids: &[String],
    targets: &[String],
    damage_allocations: &BTreeMap<String, u32>,
) -> io::Result<()> {
    if multikicker_count > 0 && !kicked {
        return Err(malformed(
            "stack[].context.multikicker_count requires kicked=true",
        ));
    }
    if let Some(method) = cast_method {
        if !method.permits_announced_mana_x() && x_value.is_some_and(|x| x != 0) {
            return Err(malformed(
                "non-printed cast method forbids non-zero stack[].x_value",
            ));
        }
        match (method, cast_origin) {
            (CastMethod::WebSlinging | CastMethod::Offering | CastMethod::Sneak, Some(origin)) if origin != Zone::Hand => {
                return Err(malformed("web_slinging stack item must originate from hand"));
            }
            (CastMethod::Flashback | CastMethod::GrantedFlashback | CastMethod::Escape | CastMethod::GraveyardDiscard | CastMethod::GraveyardPaid | CastMethod::JumpStart | CastMethod::Aftermath | CastMethod::Harmonize, Some(origin))
                if origin != Zone::Graveyard =>
            {
                return Err(malformed(
                    "flashback/escape stack item must originate from graveyard",
                ));
            }
            (
                CastMethod::Madness | CastMethod::Foretell | CastMethod::Plot | CastMethod::Warp,
                Some(origin),
            ) if origin != Zone::Exile => {
                return Err(malformed(
                    "madness/foretell/plot/warp stack item must originate from exile",
                ));
            }
            _ => {}
        }
    }
    if !escape_exiled_ids.is_empty() && cast_method != Some(CastMethod::Escape) {
        return Err(malformed(
            "stack[].context.escape_exiled_ids requires cost_option=escape",
        ));
    }
    if !damage_allocations.is_empty() {
        let target_set: BTreeSet<&str> = targets.iter().map(String::as_str).collect();
        for (target_ref, &amount) in damage_allocations {
            if amount == 0 {
                return Err(malformed(
                    "stack[].context.damage_allocations must be strictly positive",
                ));
            }
            if !target_set.contains(target_ref.as_str()) {
                return Err(malformed(
                    "stack[].context.damage_allocations references undeclared target",
                ));
            }
        }
    }
    Ok(())
}

/// Validate `StackItem.mana_colors_spent`:
/// distinct WUBRG symbols only (no `C`, no duplicates), canonicalized in WUBRG order;
/// must be empty for `spell_copy`.
pub(crate) fn validate_mana_colors_spent(
    colors: &[char],
    kind: StackFrameKind,
) -> io::Result<Vec<char>> {
    if kind == StackFrameKind::SpellCopy && !colors.is_empty() {
        return Err(malformed("stack.mana_colors_spent must be empty for spell_copy"));
    }
    let mut seen = [false; 5];
    let mut prev_rank: Option<usize> = None;
    for &ch in colors {
        let rank = WUBRG
            .iter()
            .position(|&sym| sym == ch)
            .ok_or_else(|| malformed("stack.mana_colors_spent contains non-WUBRG symbol"))?;
        if seen[rank] {
            return Err(malformed("stack.mana_colors_spent contains duplicate color"));
        }
        if let Some(prev) = prev_rank
            && rank < prev
        {
            return Err(malformed("stack.mana_colors_spent is not in canonical WUBRG order"));
        }
        seen[rank] = true;
        prev_rank = Some(rank);
    }
    Ok(colors.to_vec())
}

/// Validate `StackItem.mana_spent_counts` closed schema:
/// `{schema_version: 1, object_id, logical_object_id, amounts: {W,U,B,R,G,C}}`.
/// Rejects `GENERIC`, missing/extra keys, wrong `schema_version`, wrong `object_id`,
/// malformed incarnation suffix, non-spell frames, and mismatches against
/// `mana_colors_spent` or `context.mana_spent_total`.
pub(crate) fn validate_mana_spent_counts(
    raw: Option<&RawValue>,
    kind: StackFrameKind,
    card_object_id: Option<&str>,
    card_incarnation: Option<u32>,
    colors: &[char],
    mana_spent_total: Option<u64>,
) -> io::Result<Option<ValidatedManaSpentCounts>> {
    let Some(raw) = raw else {
        return Ok(None);
    };
    if is_json_null(raw) {
        return Ok(None);
    }
    if !kind.is_spell() {
        return Err(malformed("stack.mana_spent_counts is only valid for kind=spell"));
    }
    let map = read_unique_raw_map(raw, "stack.mana_spent_counts")?;
    for key in map.keys() {
        if !matches!(
            key.as_str(),
            "schema_version" | "object_id" | "logical_object_id" | "amounts"
        ) {
            return Err(malformed("stack.mana_spent_counts has unknown key"));
        }
    }
    if map.len() != 4 {
        return Err(malformed("stack.mana_spent_counts is missing required key"));
    }
    let schema_version = parse_exact_u64(
        map["schema_version"].as_ref(),
        "stack.mana_spent_counts.schema_version",
    )?;
    if schema_version != 1 {
        return Err(malformed("stack.mana_spent_counts.schema_version must be 1"));
    }
    let object_id = parse_exact_string(
        map["object_id"].as_ref(),
        "stack.mana_spent_counts.object_id",
    )?;
    if object_id.is_empty() {
        return Err(malformed("stack.mana_spent_counts.object_id must be nonempty"));
    }
    if let Some(expected_id) = card_object_id
        && object_id != expected_id
    {
        return Err(malformed("stack.mana_spent_counts.object_id mismatch"));
    }
    let logical_object_id = parse_exact_string(
        map["logical_object_id"].as_ref(),
        "stack.mana_spent_counts.logical_object_id",
    )?;
    if let Some(expected_inc) = card_incarnation {
        let expected_logical = format!("{object_id}@{expected_inc}");
        if logical_object_id != expected_logical {
            return Err(malformed("stack.mana_spent_counts.logical_object_id mismatch"));
        }
    } else if let Some((prefix, inc_str)) = logical_object_id.split_once('@') {
        if prefix != object_id
            || inc_str.is_empty()
            || !inc_str.bytes().all(|b| b.is_ascii_digit())
            || (inc_str.len() > 1 && inc_str.starts_with('0'))
        {
            return Err(malformed("stack.mana_spent_counts.logical_object_id invalid incarnation"));
        }
        inc_str
            .parse::<u32>()
            .map_err(|_| malformed("stack.mana_spent_counts.logical_object_id incarnation overflow"))?;
    } else {
        return Err(malformed("stack.mana_spent_counts.logical_object_id must encode object_id@incarnation"));
    }

    let amounts_map = read_unique_raw_map(
        map["amounts"].as_ref(),
        "stack.mana_spent_counts.amounts",
    )?;
    if amounts_map.contains_key("GENERIC") {
        return Err(malformed("stack.mana_spent_counts.amounts forbids GENERIC"));
    }
    if amounts_map.len() != MANA_SYMBOLS.len() {
        return Err(malformed("stack.mana_spent_counts.amounts must contain exactly W,U,B,R,G,C"));
    }
    let mut amounts = [0u32; 6];
    for (idx, sym) in MANA_SYMBOLS.into_iter().enumerate() {
        let key = sym.to_string();
        let raw_amount = amounts_map
            .get(&key)
            .ok_or_else(|| malformed("stack.mana_spent_counts.amounts missing concrete symbol"))?;
        let val = parse_exact_u64(raw_amount.as_ref(), "stack.mana_spent_counts.amounts")?;
        amounts[idx] = u32::try_from(val)
            .map_err(|_| malformed("stack.mana_spent_counts.amounts overflow"))?;
    }
    let total: u64 = amounts.iter().map(|&n| u64::from(n)).sum();
    if let Some(expected_total) = mana_spent_total
        && total != expected_total
    {
        return Err(malformed("stack.mana_spent_counts total disagrees with context.mana_spent_total"));
    }
    let derived_colors: Vec<char> = WUBRG
        .into_iter()
        .enumerate()
        .filter_map(|(idx, sym)| (amounts[idx] > 0).then_some(sym))
        .collect();
    if derived_colors != colors {
        return Err(malformed("stack.mana_spent_counts colored keys disagree with mana_colors_spent"));
    }

    Ok(Some(ValidatedManaSpentCounts {
        schema_version,
        object_id,
        logical_object_id,
        amounts,
    }))
}

/// Validate `StackItem.referred_object_ids`: nonempty strings, order-preserving unique list.
pub(crate) fn validate_referred_object_ids(values: &[String]) -> io::Result<Vec<String>> {
    let mut seen = BTreeSet::new();
    for id in values {
        if id.is_empty() {
            return Err(malformed("stack.referred_object_ids contains empty id"));
        }
        if !seen.insert(id.as_str()) {
            return Err(malformed("stack.referred_object_ids contains duplicate id"));
        }
    }
    Ok(values.to_vec())
}

/// Validate `GameState.spell_resolution_name_ledger` strictly.
/// - `None` -> `LedgerPresence::Absent`
/// - `null` -> `LedgerPresence::Null`
/// - v1 forbids `cast_history`; v2 requires `cast_history`.
/// - `history.names_by_controller` keys must be known seats and values sorted, distinct, nonempty.
pub(crate) fn validate_spell_resolution_name_ledger(
    raw: Option<&RawValue>,
    seats: &[String],
) -> io::Result<LedgerPresence> {
    let Some(raw) = raw else {
        return Ok(LedgerPresence::Absent);
    };
    if is_json_null(raw) {
        return Ok(LedgerPresence::Null);
    }
    let map = read_unique_raw_map(raw, "spell_resolution_name_ledger")?;
    for key in map.keys() {
        if !matches!(
            key.as_str(),
            "schema_version" | "history" | "pending" | "cast_history"
        ) {
            return Err(malformed("spell_resolution_name_ledger has unknown key"));
        }
    }
    let schema_raw = map
        .get("schema_version")
        .ok_or_else(|| malformed("spell_resolution_name_ledger.schema_version missing"))?;
    let schema_version_u64 =
        parse_exact_u64(schema_raw.as_ref(), "spell_resolution_name_ledger.schema_version")?;
    let schema_version = match schema_version_u64 {
        1 => 1u8,
        2 => 2u8,
        _ => return Err(malformed("spell_resolution_name_ledger.schema_version must be 1 or 2")),
    };
    if schema_version == 1 && map.contains_key("cast_history") {
        return Err(malformed("spell_resolution_name_ledger v1 forbids cast_history"));
    }
    if schema_version == 2 && !map.contains_key("cast_history") {
        return Err(malformed("spell_resolution_name_ledger v2 requires cast_history"));
    }

    let history_raw = map
        .get("history")
        .ok_or_else(|| malformed("spell_resolution_name_ledger.history missing"))?;
    let history = parse_name_history(history_raw.as_ref(), seats)?;

    let pending_raw = map
        .get("pending")
        .ok_or_else(|| malformed("spell_resolution_name_ledger.pending missing"))?;
    let pending_items: Vec<Box<RawValue>> = serde_json::from_str(pending_raw.get())
        .map_err(|_| malformed("spell_resolution_name_ledger.pending must be an array"))?;
    for item in &pending_items {
        let _ = read_unique_raw_map(item.as_ref(), "spell_resolution_name_ledger.pending[]")?;
    }

    let cast_history = if let Some(cast_raw) = map.get("cast_history") {
        Some(parse_cast_history(cast_raw.as_ref(), seats)?)
    } else {
        None
    };

    Ok(LedgerPresence::Present(ValidatedNameLedger {
        schema_version,
        history,
        pending_count: pending_items.len(),
        cast_history,
        raw_json: raw.get().to_owned(),
    }))
}

fn parse_name_history(raw: &RawValue, seats: &[String]) -> io::Result<ValidatedNameHistory> {
    let map = read_unique_raw_map(raw, "spell_resolution_name_ledger.history")?;
    for key in map.keys() {
        if !matches!(key.as_str(), "schema_version" | "names_by_controller") {
            return Err(malformed("spell_resolution_name_ledger.history has unknown key"));
        }
    }
    let schema_version = parse_exact_u64(
        map.get("schema_version")
            .ok_or_else(|| malformed("spell_resolution_name_ledger.history.schema_version missing"))?
            .as_ref(),
        "spell_resolution_name_ledger.history.schema_version",
    )?;
    if schema_version != 1 {
        return Err(malformed("spell_resolution_name_ledger.history.schema_version must be 1"));
    }
    let by_controller_raw = map
        .get("names_by_controller")
        .ok_or_else(|| malformed("spell_resolution_name_ledger.history.names_by_controller missing"))?;
    let by_controller_map = read_unique_raw_map(
        by_controller_raw.as_ref(),
        "spell_resolution_name_ledger.history.names_by_controller",
    )?;
    let mut names_by_controller = BTreeMap::new();
    for (controller, names_raw) in by_controller_map {
        if !seats.contains(&controller) {
            return Err(malformed("spell_resolution_name_ledger.history has unknown controller"));
        }
        let raw_list: Vec<Box<RawValue>> = serde_json::from_str(names_raw.get())
            .map_err(|_| malformed("spell_resolution_name_ledger.history names must be an array"))?;
        let mut names = Vec::with_capacity(raw_list.len());
        let mut prev: Option<String> = None;
        for entry in raw_list {
            let name = parse_exact_string(
                entry.as_ref(),
                "spell_resolution_name_ledger.history.names_by_controller[]",
            )?;
            if name.is_empty() {
                return Err(malformed("spell_resolution_name_ledger.history contains empty name"));
            }
            if let Some(previous) = &prev
                && &name <= previous
            {
                return Err(malformed("spell_resolution_name_ledger.history names must be strictly sorted and distinct"));
            }
            prev = Some(name.clone());
            names.push(name);
        }
        names_by_controller.insert(controller, names);
    }
    Ok(ValidatedNameHistory {
        schema_version,
        names_by_controller,
    })
}

fn parse_cast_history(raw: &RawValue, seats: &[String]) -> io::Result<ValidatedCastHistory> {
    let map = read_unique_raw_map(raw, "spell_resolution_name_ledger.cast_history")?;
    for key in map.keys() {
        if !matches!(key.as_str(), "schema_version" | "counts_by_caster") {
            return Err(malformed("spell_resolution_name_ledger.cast_history has unknown key"));
        }
    }
    let schema_version = parse_exact_u64(
        map.get("schema_version")
            .ok_or_else(|| malformed("spell_resolution_name_ledger.cast_history.schema_version missing"))?
            .as_ref(),
        "spell_resolution_name_ledger.cast_history.schema_version",
    )?;
    if schema_version != 1 {
        return Err(malformed("spell_resolution_name_ledger.cast_history.schema_version must be 1"));
    }
    let by_caster_raw = map
        .get("counts_by_caster")
        .ok_or_else(|| malformed("spell_resolution_name_ledger.cast_history.counts_by_caster missing"))?;
    let by_caster_map = read_unique_raw_map(
        by_caster_raw.as_ref(),
        "spell_resolution_name_ledger.cast_history.counts_by_caster",
    )?;
    let mut counts_by_caster = BTreeMap::new();
    for (caster, counts_raw) in by_caster_map {
        if !seats.contains(&caster) {
            return Err(malformed("spell_resolution_name_ledger.cast_history has unknown caster"));
        }
        let counts_map = read_unique_raw_map(
            counts_raw.as_ref(),
            "spell_resolution_name_ledger.cast_history.counts_by_caster[]",
        )?;
        let mut counts = BTreeMap::new();
        for (name, count_raw) in counts_map {
            if name.is_empty() {
                return Err(malformed("spell_resolution_name_ledger.cast_history contains empty name"));
            }
            let count = parse_exact_u64(
                count_raw.as_ref(),
                "spell_resolution_name_ledger.cast_history count",
            )?;
            counts.insert(name, count);
        }
        counts_by_caster.insert(caster, counts);
    }
    Ok(ValidatedCastHistory {
        schema_version,
        counts_by_caster,
    })
}

/// Read and strictly validate the `stack` continuation cell from a `VerifiedCheckpoint`.
pub(crate) fn read_stack_continuation(
    verified: &VerifiedCheckpoint,
    seats: &[String],
) -> io::Result<StackContinuationInput> {
    let ledger_raw = verified.state_member("spell_resolution_name_ledger");
    let spell_resolution_name_ledger = validate_spell_resolution_name_ledger(ledger_raw, seats)?;
    let ledger_raw_json = ledger_raw.map(|r| r.get().to_owned());

    let Some(stack_raw) = verified.state_member("stack") else {
        return Ok(StackContinuationInput {
            stack_present: false,
            stack_raw_json: None,
            entries: Vec::new(),
            spell_resolution_name_ledger,
            ledger_raw_json,
        });
    };
    if is_json_null(stack_raw) {
        return Err(malformed("stack must be an array, not null"));
    }
    let rows: Vec<Box<RawValue>> =
        serde_json::from_str(stack_raw.get()).map_err(|_| malformed("stack must be an array"))?;

    let cards_map = match verified.state_member("cards") {
        None => None,
        Some(raw) if is_json_null(raw) => {
            return Err(malformed("cards must be an object, not null"));
        }
        Some(raw) => Some(read_unique_raw_map(raw, "cards")?),
    };

    let mut entries = Vec::with_capacity(rows.len());
    let mut seen_stack_ids = BTreeSet::new();
    let mut seen_refs = BTreeSet::new();
    let mut seen_cards = BTreeSet::new();

    for row in rows {
        let frame = parse_stack_frame(row.as_ref(), seats, cards_map.as_ref())?;
        if !seen_stack_ids.insert(frame.stack_id.clone())
            || !seen_refs.insert(frame.reference.clone())
        {
            return Err(malformed("stack contains duplicate stack_id or ref"));
        }
        if frame.kind.is_spell()
            && let Some(card_id) = &frame.card_object_id
            && !seen_cards.insert(card_id.clone())
        {
            return Err(malformed("stack contains duplicate physical card_object_id"));
        }
        entries.push(frame);
    }

    Ok(StackContinuationInput {
        stack_present: true,
        stack_raw_json: Some(stack_raw.get().to_owned()),
        entries,
        spell_resolution_name_ledger,
        ledger_raw_json,
    })
}

/// Privacy boundary helper: returns `None` when `viewer` is not in `frame.visibility`
/// and never exposes `notes` outside the explicitly permitted viewers.
pub(crate) fn redact_stack_frame_for_viewer(
    frame: &ValidatedStackFrame,
    viewer: &str,
) -> Option<RedactedStackFrame> {
    if !frame.visibility.iter().any(|seat| seat == viewer) {
        return None;
    }
    Some(RedactedStackFrame {
        reference: frame.reference.clone(),
        kind: frame.kind,
        label: frame.label.clone(),
        targets: frame.targets.clone(),
        notes: (!frame.notes.is_empty()).then(|| frame.notes.clone()),
        referred_object_ids: frame.referred_object_ids.clone(),
    })
}

fn parse_stack_frame(
    raw: &RawValue,
    seats: &[String],
    cards_map: Option<&BTreeMap<String, Box<RawValue>>>,
) -> io::Result<ValidatedStackFrame> {
    let map = read_unique_raw_map(raw, "stack[]")?;

    let stack_id = parse_exact_string(
        map.get("stack_id")
            .ok_or_else(|| malformed("stack[].stack_id missing"))?
            .as_ref(),
        "stack[].stack_id",
    )?;
    if stack_id.is_empty() {
        return Err(malformed("stack[].stack_id must be nonempty"));
    }

    let reference = parse_exact_string(
        map.get("ref")
            .ok_or_else(|| malformed("stack[].ref missing"))?
            .as_ref(),
        "stack[].ref",
    )?;
    let ordinal = parse_stack_ordinal(&reference)?;

    let kind_str = parse_exact_string(
        map.get("kind")
            .ok_or_else(|| malformed("stack[].kind missing"))?
            .as_ref(),
        "stack[].kind",
    )?;
    let kind = StackFrameKind::parse_wire(&kind_str, "stack[].kind")?;

    let controller = match map.get("controller") {
        Some(raw_ctrl) if !is_json_null(raw_ctrl.as_ref()) => {
            let ctrl = parse_exact_string(raw_ctrl.as_ref(), "stack[].controller")?;
            if !seats.contains(&ctrl) {
                return Err(malformed("stack[].controller is not a known seat"));
            }
            Some(ctrl)
        }
        Some(_) => return Err(malformed("stack[].controller must not be null")),
        None => None,
    };

    let label = parse_exact_string(
        map.get("label")
            .ok_or_else(|| malformed("stack[].label missing"))?
            .as_ref(),
        "stack[].label",
    )?;
    if label.is_empty() {
        return Err(malformed("stack[].label must be nonempty"));
    }

    let card_object_id = parse_optional_string(map.get("card_object_id"), "stack[].card_object_id")?;
    let frame_incarnation =
        parse_optional_u32(map.get("card_incarnation"), "stack[].card_incarnation")?;
    let state_incarnation = match (card_object_id.as_deref(), cards_map) {
        (Some(card_id), Some(cards)) => match cards.get(card_id) {
            None => None,
            Some(card_raw) => {
                let card_map = read_unique_raw_map(card_raw.as_ref(), "cards[]")?;
                parse_optional_u32(
                    card_map.get("zone_change_counter"),
                    "cards[].zone_change_counter",
                )?
            }
        },
        _ => None,
    };
    let card_incarnation = match (frame_incarnation, state_incarnation) {
        (Some(frame), Some(state)) if frame != state => {
            return Err(malformed(
                "stack[].card_incarnation disagrees with cards[].zone_change_counter",
            ));
        }
        (Some(frame), _) => Some(frame),
        (None, Some(state)) => Some(state),
        (None, None) => None,
    };
    let targets = parse_string_array(map.get("targets"), "stack[].targets")?;
    let raw_modes = parse_string_array(map.get("modes"), "stack[].modes")?;
    let modes = validate_modes(&raw_modes)?;
    let x_value = parse_optional_u32(map.get("x_value"), "stack[].x_value")?;
    let y_value = parse_optional_u32(map.get("y_value"), "stack[].y_value")?;
    validate_xy(x_value, y_value)?;

    let chosen_face = parse_optional_string(map.get("chosen_face"), "stack[].chosen_face")?;
    let notes = match map.get("notes") {
        None => String::new(),
        Some(raw_notes) => parse_exact_string(raw_notes.as_ref(), "stack[].notes")?,
    };
    let default_destination =
        parse_optional_string(map.get("default_destination"), "stack[].default_destination")?;

    let visibility = parse_string_array(map.get("visibility"), "stack[].visibility")?;
    for seat in &visibility {
        if !seats.contains(seat) {
            return Err(malformed("stack[].visibility contains unknown seat"));
        }
    }
    let vis_unique: BTreeSet<&str> = visibility.iter().map(String::as_str).collect();
    if vis_unique.len() != visibility.len() {
        return Err(malformed("stack[].visibility contains duplicate seat"));
    }

    let mut has_context = false;
    let mut cast_origin = None;
    let mut context_mana_spent_total = None;
    let mut target_groups = BTreeMap::new();
    let mut target_snapshots = BTreeMap::new();
    let mut damage_allocations = BTreeMap::new();
    let mut cost_option = None;
    let mut kicked = false;
    let mut multikicker_count = 0u32;
    let mut convoke = false;
    let mut delve = false;
    let mut improvise = false;
    let mut granted_improvise = false;
    let mut escape_exiled_ids = Vec::new();
    if let Some(ctx_raw) = map.get("context") {
        if is_json_null(ctx_raw.as_ref()) {
            return Err(malformed("stack[].context must be an object, not null"));
        }
        has_context = true;
        let ctx_map = read_unique_raw_map(ctx_raw.as_ref(), "stack[].context")?;
        if let Some(origin_raw) = ctx_map.get("cast_origin")
            && !is_json_null(origin_raw.as_ref())
        {
            let origin_str = parse_exact_string(origin_raw.as_ref(), "stack[].context.cast_origin")?;
            cast_origin = Some(parse_zone_wire(&origin_str)?);
        }
        if let Some(total_raw) = ctx_map.get("mana_spent_total") {
            context_mana_spent_total = Some(parse_exact_u64(
                total_raw.as_ref(),
                "stack[].context.mana_spent_total",
            )?);
        }
        if let Some(tg_raw) = ctx_map.get("target_groups") {
            let tg_map = read_unique_raw_map(tg_raw.as_ref(), "stack[].context.target_groups")?;
            let target_set: BTreeSet<&str> = targets.iter().map(String::as_str).collect();
            for (group_id, refs_raw) in tg_map {
                if group_id.is_empty() {
                    return Err(malformed("stack[].context.target_groups has empty group id"));
                }
                let refs = parse_string_array(Some(&refs_raw), "stack[].context.target_groups[]")?;
                let mut seen_refs = BTreeSet::new();
                for r in &refs {
                    if r.is_empty() || !seen_refs.insert(r.as_str()) {
                        return Err(malformed(
                            "stack[].context.target_groups[] contains empty or duplicate ref",
                        ));
                    }
                    if !target_set.contains(r.as_str()) {
                        return Err(malformed(
                            "stack[].context.target_groups[] references undeclared target",
                        ));
                    }
                }
                target_groups.insert(group_id, refs);
            }
        }
        if let Some(ts_raw) = ctx_map.get("target_snapshots") {
            let ts_map = read_unique_raw_map(ts_raw.as_ref(), "stack[].context.target_snapshots")?;
            for (target_ref, snap_raw) in ts_map {
                let snap = parse_target_snapshot(&target_ref, snap_raw.as_ref())?;
                target_snapshots.insert(target_ref, snap);
            }
        }
        if let Some(alloc_raw) = ctx_map.get("damage_allocations")
            && !is_json_null(alloc_raw.as_ref())
        {
            let alloc_map =
                read_unique_raw_map(alloc_raw.as_ref(), "stack[].context.damage_allocations")?;
            for (target_ref, amount_raw) in alloc_map {
                if target_ref.is_empty() {
                    return Err(malformed(
                        "stack[].context.damage_allocations has empty target ref",
                    ));
                }
                let val = parse_exact_u64(
                    amount_raw.as_ref(),
                    "stack[].context.damage_allocations[]",
                )?;
                let amount = u32::try_from(val)
                    .map_err(|_| malformed("stack[].context.damage_allocations[] overflow"))?;
                damage_allocations.insert(target_ref, amount);
            }
        }
        if let Some(co_raw) = ctx_map.get("cost_option") {
            cost_option = Some(parse_exact_string(
                co_raw.as_ref(),
                "stack[].context.cost_option",
            )?);
        }
        if let Some(kicked_raw) = ctx_map.get("kicked") {
            kicked = parse_exact_bool(kicked_raw.as_ref(), "stack[].context.kicked")?;
        }
        if let Some(mk_raw) = ctx_map.get("multikicker_count")
            && !is_json_null(mk_raw.as_ref())
        {
            let val = parse_exact_u64(mk_raw.as_ref(), "stack[].context.multikicker_count")?;
            multikicker_count = u32::try_from(val)
                .map_err(|_| malformed("stack[].context.multikicker_count overflow"))?;
        }
        if let Some(flag_raw) = ctx_map.get("convoke") {
            convoke = parse_exact_bool(flag_raw.as_ref(), "stack[].context.convoke")?;
        }
        if let Some(flag_raw) = ctx_map.get("delve") {
            delve = parse_exact_bool(flag_raw.as_ref(), "stack[].context.delve")?;
        }
        if let Some(flag_raw) = ctx_map.get("improvise") {
            improvise = parse_exact_bool(flag_raw.as_ref(), "stack[].context.improvise")?;
        }
        if let Some(flag_raw) = ctx_map.get("granted_improvise") {
            granted_improvise =
                parse_exact_bool(flag_raw.as_ref(), "stack[].context.granted_improvise")?;
        }
        if let Some(esc_raw) = ctx_map.get("escape_exiled_ids") {
            let raw_esc =
                parse_string_array(Some(esc_raw), "stack[].context.escape_exiled_ids")?;
            escape_exiled_ids = validate_referred_object_ids(&raw_esc)?;
        }
    }

    let cast_method = classify_cast_method(cost_option.as_deref(), "stack[].context.cost_option")?;
    validate_cast_route_invariants(
        cast_method,
        cast_origin,
        x_value,
        kicked,
        multikicker_count,
        &escape_exiled_ids,
        &targets,
        &damage_allocations,
    )?;

    let raw_colors = parse_char_array(map.get("mana_colors_spent"), "stack[].mana_colors_spent")?;
    let mana_colors_spent = validate_mana_colors_spent(&raw_colors, kind)?;

    let raw_referred =
        parse_string_array(map.get("referred_object_ids"), "stack[].referred_object_ids")?;
    let referred_object_ids = validate_referred_object_ids(&raw_referred)?;

    let mana_spent_counts = validate_mana_spent_counts(
        map.get("mana_spent_counts").map(Box::as_ref),
        kind,
        card_object_id.as_deref(),
        card_incarnation,
        &mana_colors_spent,
        context_mana_spent_total,
    )?;

    Ok(ValidatedStackFrame {
        stack_id,
        reference,
        ordinal,
        kind,
        controller,
        label,
        card_object_id,
        card_incarnation,
        targets,
        modes,
        x_value,
        y_value,
        chosen_face,
        notes,
        default_destination,
        visibility,
        has_context,
        cast_origin,
        context_mana_spent_total,
        target_groups,
        target_snapshots,
        damage_allocations,
        cost_option,
        cast_method,
        kicked,
        multikicker_count,
        convoke,
        delve,
        improvise,
        granted_improvise,
        escape_exiled_ids,
        mana_colors_spent,
        referred_object_ids,
        mana_spent_counts,
        raw_json: raw.get().to_owned(),
    })
}

fn parse_target_snapshot(key: &str, raw: &RawValue) -> io::Result<TargetSnapshotSummary> {
    let map = read_unique_raw_map(raw, "stack[].context.target_snapshots[]")?;
    let reference = parse_exact_string(
        map.get("ref")
            .ok_or_else(|| malformed("target_snapshot.ref missing"))?
            .as_ref(),
        "target_snapshot.ref",
    )?;
    if reference != key {
        return Err(malformed("target_snapshot.ref disagrees with map key"));
    }
    let category = parse_exact_string(
        map.get("category")
            .ok_or_else(|| malformed("target_snapshot.category missing"))?
            .as_ref(),
        "target_snapshot.category",
    )?;
    if !matches!(category.as_str(), "player" | "permanent" | "spell") {
        return Err(malformed("target_snapshot.category unknown"));
    }
    let object_id = parse_optional_string(map.get("object_id"), "target_snapshot.object_id")?;
    let zone_change_counter =
        parse_optional_u32(map.get("zone_change_counter"), "target_snapshot.zone_change_counter")?;
    let zone = match parse_optional_string(map.get("zone"), "target_snapshot.zone")? {
        None => None,
        Some(z) => Some(parse_zone_wire(&z)?),
    };
    let stack_id = parse_optional_string(map.get("stack_id"), "target_snapshot.stack_id")?;
    Ok(TargetSnapshotSummary {
        reference,
        category,
        object_id,
        zone_change_counter,
        zone,
        stack_id,
    })
}

fn parse_zone_wire(zone: &str) -> io::Result<Zone> {
    serde_json::from_value(serde_json::Value::String(zone.to_owned()))
        .map_err(|_| malformed("target_snapshot.zone unknown"))
}

fn parse_stack_ordinal(reference: &str) -> io::Result<u64> {
    let digits = reference
        .strip_prefix('S')
        .ok_or_else(|| malformed("stack[].ref must start with 'S'"))?;
    if digits.is_empty() || !digits.bytes().all(|b| b.is_ascii_digit()) {
        return Err(malformed("stack[].ref must be canonical S<ordinal>"));
    }
    let ordinal: u64 = digits
        .parse()
        .map_err(|_| malformed("stack[].ref ordinal overflow"))?;
    if ordinal == 0 || reference != format!("S{ordinal}") {
        return Err(malformed("stack[].ref must be canonical non-zero S<ordinal>"));
    }
    Ok(ordinal)
}

fn parse_optional_string(raw: Option<&Box<RawValue>>, path: &str) -> io::Result<Option<String>> {
    match raw {
        None => Ok(None),
        Some(r) if is_json_null(r.as_ref()) => Ok(None),
        Some(r) => parse_exact_string(r.as_ref(), path).map(Some),
    }
}

fn parse_optional_u32(raw: Option<&Box<RawValue>>, path: &str) -> io::Result<Option<u32>> {
    match raw {
        None => Ok(None),
        Some(r) if is_json_null(r.as_ref()) => Ok(None),
        Some(r) => {
            let v = parse_exact_u64(r.as_ref(), path)?;
            u32::try_from(v).map(Some).map_err(|_| malformed(path))
        }
    }
}

fn parse_string_array(raw: Option<&Box<RawValue>>, path: &str) -> io::Result<Vec<String>> {
    let Some(raw) = raw else {
        return Ok(Vec::new());
    };
    if is_json_null(raw.as_ref()) {
        return Err(malformed(path));
    }
    let items: Vec<Box<RawValue>> =
        serde_json::from_str(raw.get()).map_err(|_| malformed(path))?;
    let mut out = Vec::with_capacity(items.len());
    for item in items {
        out.push(parse_exact_string(item.as_ref(), path)?);
    }
    Ok(out)
}

fn parse_char_array(raw: Option<&Box<RawValue>>, path: &str) -> io::Result<Vec<char>> {
    let strings = parse_string_array(raw, path)?;
    let mut out = Vec::with_capacity(strings.len());
    for s in strings {
        let mut chars = s.chars();
        let ch = chars.next().ok_or_else(|| malformed(path))?;
        if chars.next().is_some() {
            return Err(malformed(path));
        }
        out.push(ch);
    }
    Ok(out)
}
