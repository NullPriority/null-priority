//! Saga (CR 714) header, chapter-trigger, multi-chapter expansion, lore-entry,
//! and Read Ahead (CR 702.155 / CR 714.3b) lowering helpers.
//!
//! Aligns with `artifacts/native-1230/gemini-runtime/work/specs/layout-saga-194.md`
//! and `_np_rules_native::game::artifacts::trigger::{TriggerEvent::SagaChapter, validate_saga_final_chapter}`.
//!
//! Covers single-faced schema-v6 `layout == "saga"` permanents (including
//! `Enchantment Creature — Saga` and `Enchantment Land — Urza's Saga`).
//! Read Ahead lowers through `lowering/entry.rs` and
//! `saga::read_ahead::lower_read_ahead_entry_rule` into `EntryRule::ReadAhead`.
//! `validate_saga_layout_header` accepts Read Ahead Sagas only when a valid
//! `replacement.entry.read-ahead.v1` handler is present.

pub(crate) mod chapters;
pub(crate) mod completion;
pub(crate) mod grants;
pub(crate) mod linked_library;
pub(crate) mod read_ahead;

use serde_json::{Value, json};
use std::collections::BTreeSet;

use super::context::{LoweringContext, LoweringError, LoweringResult, exact_json_eq};
use super::input::{AbilityIR, CardProgram, CardRecord};
use _np_rules_native::game::artifacts::entry::{EntryRule, IntrinsicCounterType};
use _np_rules_native::game::artifacts::instruction::CounterKind;
use _np_rules_native::game::artifacts::trigger::{TriggerEvent, validate_saga_final_chapter};
use _np_rules_native::game::artifacts::{AbilityDefinition, AbilityKind, CardType};

pub const SAGA_LAYOUT: &str = "saga";
pub const SAGA_SUBTYPE: &str = "saga";
pub const SAGA_CHAPTER_PREFIX: &str = "saga.chapter.";
pub const SAGA_LORE_COUNTER: &str = "lore";
pub const SAGA_LORE_RULE_ID: &str = "714.3a";
pub const SAGA_LORE_CAPABILITY: &str = "counter.producer.saga_lore";
pub const SAGA_FINAL_CHAPTER_CAPABILITY: &str = "state_based.saga_final_chapter";
pub const SAGA_FINAL_CHAPTER_RESOLVED_EVENT: &str = "saga.final_chapter.resolved";

pub const READ_AHEAD_HANDLER_ID: &str = "replacement.entry.read-ahead.v1";
pub const READ_AHEAD_RULE_ID: &str = "714.3b";
pub const READ_AHEAD_KEYWORD: &str = "read ahead";
pub const READ_AHEAD_COVERAGE: &str = "read_ahead_chapter_choice";

const COVERAGE_BATCH: &str = "one_or_more_event_batch";
const COVERAGE_INTERVENING: &str = "intervening_condition";

fn is_read_ahead_label(value: &str) -> bool {
    let normalized = value.trim().to_ascii_lowercase().replace(['-', '_'], " ");
    normalized == READ_AHEAD_KEYWORD || normalized == "read ahead chapter choice"
}

fn non_null_opt(value: &Option<Value>) -> Option<&Value> {
    value.as_ref().filter(|v| !v.is_null())
}

fn source_object_clause() -> Value {
    json!({"field": "card", "op": "eq", "value": "$source.ref"})
}

/// Return true when printed types and subtypes denote a Saga enchantment.
pub fn is_saga_header(card_types: &[CardType], subtypes: &[String]) -> bool {
    card_types.contains(&CardType::Enchantment)
        && subtypes
            .iter()
            .any(|subtype| subtype.eq_ignore_ascii_case(SAGA_SUBTYPE))
}

/// Return true when a lowered ability is a CR 714.2b Saga chapter trigger.
pub fn is_saga_chapter_ability(ability: &AbilityDefinition) -> bool {
    matches!(
        &ability.kind,
        AbilityKind::Triggered {
            event: TriggerEvent::SagaChapter { .. }
        }
    )
}

/// Return true when a lowered ability is the CR 714.3a intrinsic Saga lore entry rule.
pub fn is_intrinsic_saga_lore_entry(ability: &AbilityDefinition) -> bool {
    matches!(
        &ability.kind,
        AbilityKind::Entry {
            rule: EntryRule::IntrinsicCounter {
                counter: CounterKind::Lore,
                amount: 1,
                required_type: Some(IntrinsicCounterType::Saga),
            }
        }
    )
}

/// Return true if the card record or program carries Read Ahead (CR 702.155).
pub fn has_read_ahead(record: &CardRecord, program: &CardProgram) -> bool {
    if record
        .keywords
        .iter()
        .any(|keyword| is_read_ahead_label(keyword))
    {
        return true;
    }
    if program
        .faces
        .iter()
        .flat_map(|face| face.keywords.iter())
        .any(|keyword| is_read_ahead_label(keyword))
    {
        return true;
    }
    program.abilities.iter().any(|ability| {
        ability.handlers.iter().any(|handler| {
            handler.get("handler_id").and_then(Value::as_str) == Some(READ_AHEAD_HANDLER_ID)
        }) || ability
            .coverage
            .iter()
            .any(|tag| tag == READ_AHEAD_COVERAGE || is_read_ahead_label(tag))
    })
}

/// Reject Read Ahead Sagas fail-closed until full interactive entry-choice wiring
/// lands in `lowering/entry.rs`, `events/zone.rs`, and `events/occurrences.rs`.
pub fn reject_read_ahead(record: &CardRecord, program: &CardProgram) -> LoweringResult<()> {
    if has_read_ahead(record, program) {
        return Err(LoweringError::native(
            "Read Ahead (CR 702.155) requires Slice B entry-choice support",
        ));
    }
    Ok(())
}

/// Extract and validate a single `replacement.entry.read-ahead.v1` handler from a
/// card program as `EntryRule::ReadAhead { chapters }`.
///
/// Returns `Ok(None)` if the program has no Read Ahead handler, and fails closed on
/// duplicate Read Ahead handlers or invalid envelopes / schema versions.
#[allow(dead_code)]
pub fn lower_read_ahead_entry_from_program(
    program: &CardProgram,
    schema_version: u16,
) -> LoweringResult<Option<EntryRule>> {
    let mut found: Option<EntryRule> = None;
    for ability in &program.abilities {
        for handler in &ability.handlers {
            if handler.get("handler_id").and_then(Value::as_str) != Some(READ_AHEAD_HANDLER_ID) {
                continue;
            }
            if found.is_some() {
                return Err(LoweringError::native(
                    "Saga cannot declare duplicate Read Ahead entry handlers",
                ));
            }
            found = Some(read_ahead::lower_read_ahead_entry_rule(
                handler,
                schema_version,
            )?);
        }
    }
    Ok(found)
}

/// Strictly parse and validate a `replacement.entry.read-ahead.v1` handler envelope
/// into its sorted, unique chapter list for Slice B integration.
///
/// Expected exact object keys:
/// `chapter_numbers`, `counter_name`, `event`, `handler_id`, `rule_id`, `schema_version`.
pub fn parse_read_ahead_handler(handler: &Value) -> LoweringResult<Vec<u8>> {
    let Some(obj) = handler.as_object() else {
        return Err(LoweringError::native(
            "Read Ahead handler must be a JSON object",
        ));
    };
    const EXPECTED_KEYS: [&str; 6] = [
        "chapter_numbers",
        "counter_name",
        "event",
        "handler_id",
        "rule_id",
        "schema_version",
    ];
    if obj.len() != EXPECTED_KEYS.len() || !EXPECTED_KEYS.iter().all(|k| obj.contains_key(*k)) {
        return Err(LoweringError::native(
            "Read Ahead handler has unexpected or missing envelope keys",
        ));
    }
    if obj.get("handler_id").and_then(Value::as_str) != Some(READ_AHEAD_HANDLER_ID) {
        return Err(LoweringError::native(
            "Read Ahead handler_id must equal replacement.entry.read-ahead.v1",
        ));
    }
    if obj.get("rule_id").and_then(Value::as_str) != Some(READ_AHEAD_RULE_ID) {
        return Err(LoweringError::native(
            "Read Ahead rule_id must equal 714.3b",
        ));
    }
    if obj.get("event").and_then(Value::as_str) != Some("zone.change") {
        return Err(LoweringError::native(
            "Read Ahead handler event must equal zone.change",
        ));
    }
    if obj.get("counter_name").and_then(Value::as_str) != Some(SAGA_LORE_COUNTER) {
        return Err(LoweringError::native(
            "Read Ahead handler counter_name must equal lore",
        ));
    }
    if obj.get("schema_version").and_then(Value::as_u64) != Some(1) {
        return Err(LoweringError::native(
            "Read Ahead handler schema_version must equal 1",
        ));
    }
    let Some(raw_chapters) = obj.get("chapter_numbers").and_then(Value::as_array) else {
        return Err(LoweringError::native(
            "Read Ahead handler chapter_numbers must be an array",
        ));
    };
    let mut chapters = Vec::with_capacity(raw_chapters.len());
    for entry in raw_chapters {
        let Some(value) = entry.as_u64() else {
            return Err(LoweringError::native(
                "Read Ahead handler chapter_numbers entries must be positive integers",
            ));
        };
        let chapter = u8::try_from(value).map_err(|_| {
            LoweringError::native("Read Ahead handler chapter number out of u8 range")
        })?;
        chapters.push(chapter);
    }
    validate_chapter_numbers(&chapters)?;
    Ok(chapters)
}

/// Return true when an event string is `saga.final_chapter.resolved`.
pub fn is_saga_final_chapter_resolved_event(event: &str) -> bool {
    event == SAGA_FINAL_CHAPTER_RESOLVED_EVENT
}

/// Fail closed with an explicit diagnostic for `saga.final_chapter.resolved`
/// (e.g. *Narci, Fable Singer*, *Tom Bombadil*), which requires a dedicated
/// `TriggerEvent::SagaFinalChapterResolved` variant not yet present in `artifacts/trigger.rs`.
pub fn lower_saga_final_chapter_resolved(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<AbilityKind> {
    if !is_saga_final_chapter_resolved_event(&ability.event) {
        return Err(LoweringError::native(format!(
            "expected {SAGA_FINAL_CHAPTER_RESOLVED_EVENT:?} event, got {:?}",
            ability.event
        )));
    }
    if schema_version < 6 {
        return Err(LoweringError::native(
            "saga.final_chapter.resolved requires schema-v6",
        ));
    }
    if ability.active_zone != "battlefield" {
        return Err(LoweringError::native(format!(
            "saga.final_chapter.resolved requires active_zone \"battlefield\", got {:?}",
            ability.active_zone
        )));
    }
    Err(LoweringError::native(
        "saga.final_chapter.resolved requires missing TriggerEvent::SagaFinalChapterResolved variant",
    ))
}

/// Validate a single-faced `layout == "saga"` header under schema-v6.
///
/// Double-faced Sagas (`layout == "transform"`) remain owned by the transform layout track
/// and are intentionally excluded here.
pub fn validate_saga_layout_header(
    record: &CardRecord,
    program: &CardProgram,
    schema_version: u16,
    card_types: &[CardType],
    subtypes: &[String],
) -> LoweringResult<()> {
    if record.layout != SAGA_LAYOUT {
        return Err(LoweringError::native(format!(
            "expected Saga layout {:?}, got {:?}",
            SAGA_LAYOUT, record.layout
        )));
    }
    if schema_version < 6 {
        return Err(LoweringError::native("layout \"saga\" requires schema-v6"));
    }
    if !record.faces.is_empty() || program.faces.len() != 1 || program.faces[0].face_id != "front" {
        return Err(LoweringError::native(format!(
            "unsupported printed card layout or face structure ({:?})",
            record.layout
        )));
    }
    if !card_types.contains(&CardType::Enchantment) {
        return Err(LoweringError::native(
            "Saga requires schema-v6 with Enchantment card type",
        ));
    }
    if !subtypes
        .iter()
        .any(|subtype| subtype.eq_ignore_ascii_case(SAGA_SUBTYPE))
    {
        return Err(LoweringError::native(
            "layout \"saga\" requires the \"saga\" subtype",
        ));
    }
    if has_read_ahead(record, program)
        && lower_read_ahead_entry_from_program(program, schema_version)?.is_none()
    {
        return Err(LoweringError::native(
            "Read Ahead (CR 702.155) requires a valid replacement.entry.read-ahead.v1 handler",
        ));
    }
    Ok(())
}

/// Strictly parse a `saga.chapter.<N>` event name into a positive `u8` chapter number.
///
/// Rejects malformed combined events (e.g. `saga.chapter.1_2`), zero, leading zeroes,
/// non-ASCII/non-digit suffixes, and values outside `1..=u8::MAX`.
pub fn parse_saga_chapter_event(event: &str) -> LoweringResult<u8> {
    let chapter_raw = event.strip_prefix(SAGA_CHAPTER_PREFIX).ok_or_else(|| {
        LoweringError::native(format!(
            "expected {SAGA_CHAPTER_PREFIX}<N> event, got {event:?}"
        ))
    })?;
    parse_chapter_suffix(chapter_raw, event)
}

/// Strictly parse a single (`saga.chapter.1`) or underscore-combined
/// (`saga.chapter.1_2`) chapter event into unique, positive, strictly ascending `u8`
/// chapter numbers.
///
/// Kept separate from [`parse_saga_chapter_event`] because [`lower_saga_chapter`]
/// lowers to a single `TriggerEvent::SagaChapter`.
pub fn parse_combined_saga_chapter_event(event: &str) -> LoweringResult<Vec<u8>> {
    let chapter_raw = event.strip_prefix(SAGA_CHAPTER_PREFIX).ok_or_else(|| {
        LoweringError::native(format!(
            "expected {SAGA_CHAPTER_PREFIX}<N> event, got {event:?}"
        ))
    })?;
    if chapter_raw.is_empty() {
        return Err(LoweringError::native(format!(
            "malformed Saga chapter event {event:?}"
        )));
    }
    let mut chapters = Vec::new();
    for segment in chapter_raw.split('_') {
        chapters.push(parse_chapter_suffix(segment, event)?);
    }
    validate_chapter_numbers(&chapters)?;
    Ok(chapters)
}

fn parse_chapter_suffix(chapter_raw: &str, event: &str) -> LoweringResult<u8> {
    if chapter_raw.is_empty()
        || !chapter_raw.bytes().all(|b| b.is_ascii_digit())
        || chapter_raw.starts_with('0')
    {
        return Err(LoweringError::native(format!(
            "malformed Saga chapter event {event:?}"
        )));
    }
    let chapter = chapter_raw
        .parse::<u8>()
        .map_err(|_| LoweringError::native(format!("malformed Saga chapter event {event:?}")))?;
    if chapter == 0 {
        return Err(LoweringError::native(format!(
            "malformed Saga chapter event {event:?}"
        )));
    }
    Ok(chapter)
}

/// Lower a `saga.chapter.<N>` ability IR into `TriggerEvent::SagaChapter { chapter }`.
///
/// Enforces:
/// - `is_saga == true` (non-Sagas fail closed)
/// - `schema_version >= 6`
/// - strict positive integer suffix (rejecting `saga.chapter.1_2`, `0`, leading zeroes)
/// - closed trigger shell on `battlefield` with non-empty effects and no handler, cost,
///   destination, trigger limit, batch, or intervening modifier
/// - optional `event_condition` restricted to exact `{"field":"card","op":"eq","value":"$source.ref"}`
pub fn lower_saga_chapter(
    schema_version: u16,
    chapter_raw: &str,
    ability: &AbilityIR,
    is_saga: bool,
) -> LoweringResult<AbilityKind> {
    let chapter = parse_chapter_suffix(chapter_raw, &ability.event)?;
    if schema_version < 6 {
        return Err(LoweringError::native(
            "Saga chapter trigger (TriggerEvent::SagaChapter) requires schema-v6",
        ));
    }
    if !is_saga {
        return Err(LoweringError::native(format!(
            "Saga chapter trigger {:?} requires a Saga enchantment card",
            ability.event
        )));
    }
    let valid_shell = ability.active_zone == "battlefield"
        && ability.handlers.is_empty()
        && non_null_opt(&ability.cost_schema).is_none()
        && ability.destination.is_none()
        && !ability.effects.is_empty()
        && non_null_opt(&ability.trigger_limit).is_none()
        && !ability.has_coverage(COVERAGE_BATCH)
        && !ability.has_coverage(COVERAGE_INTERVENING);
    if !valid_shell {
        return Err(LoweringError::native(format!(
            "Saga chapter trigger {:?} carries unsupported zone, handler, cost, limit, batch, or intervening modifiers",
            ability.event
        )));
    }
    let valid_cond = match non_null_opt(&ability.event_condition) {
        None => true,
        Some(cond) => exact_json_eq(cond, &source_object_clause()),
    };
    if !valid_cond {
        return Err(LoweringError::native(format!(
            "Saga chapter trigger {:?} requires no condition or exact card == $source.ref",
            ability.event
        )));
    }
    Ok(AbilityKind::Triggered {
        event: TriggerEvent::SagaChapter { chapter },
    })
}

/// Convenience wrapper for `lowering/triggers.rs`: returns `Ok(None)` when `ability.event`
/// does not carry the `saga.chapter.` prefix.
pub fn lower_saga_chapter_ability(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    is_saga: bool,
) -> LoweringResult<Option<AbilityKind>> {
    let Some(chapter_raw) = ability.event.strip_prefix(SAGA_CHAPTER_PREFIX) else {
        return Ok(None);
    };
    lower_saga_chapter(ctx.schema_version, chapter_raw, ability, is_saga).map(Some)
}

/// Validate a non-empty list of unique, positive, strictly ascending chapter numbers
/// (matching `quorune/saga_lifecycle.py::CurrentChapters`).
pub fn validate_chapter_numbers(chapters: &[u8]) -> LoweringResult<()> {
    if chapters.is_empty() {
        return Err(LoweringError::native(
            "multi-chapter Saga ability requires at least one chapter number",
        ));
    }
    let mut prev: Option<u8> = None;
    for &chapter in chapters {
        if chapter == 0 {
            return Err(LoweringError::native(
                "Saga chapter numbers must be positive (>= 1)",
            ));
        }
        if let Some(previous) = prev {
            if chapter <= previous {
                return Err(LoweringError::native(
                    "Saga chapter numbers must be unique and strictly ascending",
                ));
            }
        }
        prev = Some(chapter);
    }
    Ok(())
}

/// Expand a multi-chapter ability (e.g. `[1, 2]` for "I, II — ...") into separate
/// `TriggerEvent::SagaChapter` abilities mirroring the compiler convention
/// (`<id>` for the first chapter, `<id>:chapter:<N>` for subsequent chapters).
pub fn expand_multi_chapter_ability(
    base: &AbilityDefinition,
    chapters: &[u8],
) -> LoweringResult<Vec<AbilityDefinition>> {
    if !is_saga_chapter_ability(base) {
        return Err(LoweringError::native(
            "multi-chapter expansion requires a TriggerEvent::SagaChapter ability",
        ));
    }
    validate_chapter_numbers(chapters)?;
    let mut expanded = Vec::with_capacity(chapters.len());
    for (index, &chapter) in chapters.iter().enumerate() {
        let mut ability = base.clone();
        if index > 0 {
            ability.id = format!("{}:chapter:{chapter}", base.id);
        }
        ability.kind = AbilityKind::Triggered {
            event: TriggerEvent::SagaChapter { chapter },
        };
        expanded.push(ability);
    }
    Ok(expanded)
}

/// Compute the final chapter number (`max(chapter)`) across lowered `SagaChapter` abilities.
///
/// Returns `Ok(None)` when a Saga has zero chapter trigger abilities (e.g. *Summon: Magus Sisters*),
/// and rejects `chapter == 0` fail-closed.
pub fn saga_final_chapter(abilities: &[AbilityDefinition]) -> LoweringResult<Option<u32>> {
    let mut max_chapter: Option<u32> = None;
    for ability in abilities {
        if let AbilityKind::Triggered {
            event: TriggerEvent::SagaChapter { chapter },
        } = &ability.kind
        {
            if *chapter == 0 {
                return Err(LoweringError::native(
                    "Saga chapter trigger must have chapter >= 1",
                ));
            }
            let ch = u32::from(*chapter);
            max_chapter = Some(max_chapter.map_or(ch, |current| current.max(ch)));
        }
    }
    Ok(max_chapter)
}

/// Verify CR 714.3a intrinsic lore entry consistency for a lowered card's abilities.
///
/// - A Saga under schema-v6 must carry an intrinsic `CounterKind::Lore`, `amount == 1`,
///   `required_type == Some(IntrinsicCounterType::Saga)` entry rule.
/// - A non-Saga card may never carry a Saga intrinsic lore entry rule.
pub fn validate_saga_lore_entry(
    is_saga: bool,
    abilities: &[AbilityDefinition],
    schema_version: u16,
) -> LoweringResult<()> {
    let saga_entries = abilities
        .iter()
        .filter(|ability| {
            matches!(
                &ability.kind,
                AbilityKind::Entry {
                    rule: EntryRule::IntrinsicCounter {
                        required_type: Some(IntrinsicCounterType::Saga),
                        ..
                    }
                }
            )
        })
        .collect::<Vec<_>>();

    if !is_saga {
        if !saga_entries.is_empty() {
            return Err(LoweringError::native(
                "non-Saga card cannot declare a Saga intrinsic lore entry counter",
            ));
        }
        return Ok(());
    }

    if schema_version < 6 {
        return Err(LoweringError::native(
            "Saga intrinsic lore entry counter requires schema-v6",
        ));
    }
    if saga_entries.is_empty() {
        return Err(LoweringError::native(
            "Saga requires intrinsic 1-lore entry counter (CR 714.3a)",
        ));
    }
    if saga_entries.len() > 1 {
        return Err(LoweringError::native(
            "Saga cannot declare duplicate intrinsic lore entry counters",
        ));
    }
    if !is_intrinsic_saga_lore_entry(saga_entries[0]) {
        return Err(LoweringError::native(
            "Saga intrinsic lore entry counter must equal 1 lore counter (CR 714.3a)",
        ));
    }
    Ok(())
}

/// A Read Ahead entry plan replaces the intrinsic lore amount. A capture
/// carrying that rule alone still needs the ordinary Saga lore baseline.
pub(super) fn ensure_read_ahead_lore(abilities: &mut Vec<AbilityDefinition>) {
    if abilities.iter().any(is_intrinsic_saga_lore_entry) {
        return;
    }
    let Some(entry) = abilities.iter().find(|ab| matches!(&ab.kind,
        AbilityKind::Entry { rule: EntryRule::ReadAhead { .. } })) else { return };
    let mut lore = entry.clone();
    lore.id = format!("{}:intrinsic-lore", entry.id);
    lore.kind = AbilityKind::Entry { rule: EntryRule::IntrinsicCounter {
        counter: CounterKind::Lore, amount: 1, required_type: Some(IntrinsicCounterType::Saga),
    }};
    abilities.push(lore);
}

/// A Read Ahead choice must cover exactly the authored chapter numbers.
pub(super) fn has_complete_read_ahead(abilities: &[AbilityDefinition]) -> bool {
    let mut choices = abilities.iter().filter_map(|ability| match &ability.kind {
        AbilityKind::Entry { rule: EntryRule::ReadAhead { chapters } } => Some(chapters),
        _ => None,
    });
    let Some(chapters) = choices.next() else { return false };
    let authored: BTreeSet<u8> = abilities.iter().filter_map(|ability| match &ability.kind {
        AbilityKind::Triggered { event: TriggerEvent::SagaChapter { chapter } } => Some(*chapter),
        _ => None,
    }).collect();
    choices.next().is_none()
        && !chapters.is_empty()
        && chapters.iter().copied().eq(authored)
        && chapters.iter().enumerate().all(|(index, chapter)| usize::from(*chapter) == index + 1)
        && validate_saga_lore_entry(true, abilities, 6).is_ok()
}

/// Validate a lowered card's Saga invariants and return its computed `saga_final_chapter`.
///
/// Checks:
/// - intrinsic lore entry rule presence/exclusivity (CR 714.3a)
/// - no `TriggerEvent::SagaChapter` triggers on non-Sagas
/// - `artifacts::trigger::validate_saga_final_chapter` agreement under schema-v6
pub fn validate_saga_definition(
    is_saga: bool,
    abilities: &[AbilityDefinition],
    schema_version: u16,
) -> LoweringResult<Option<u32>> {
    validate_saga_lore_entry(is_saga, abilities, schema_version)?;
    let chapters: BTreeSet<u32> = abilities
        .iter()
        .filter_map(|ability| match &ability.kind {
            AbilityKind::Triggered {
                event: TriggerEvent::SagaChapter { chapter },
            } => Some(u32::from(*chapter)),
            _ => None,
        })
        .collect();

    if !is_saga {
        if !chapters.is_empty() {
            return Err(LoweringError::native(
                "non-Saga card cannot declare TriggerEvent::SagaChapter abilities",
            ));
        }
        return Ok(None);
    }

    let final_chapter = saga_final_chapter(abilities)?;
    validate_saga_final_chapter(true, final_chapter, schema_version)
        .map_err(LoweringError::native)?;
    Ok(final_chapter)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::FaceIR;

    fn saga_record(name: &str, type_line: &str, keywords: &[&str]) -> CardRecord {
        CardRecord {
            oracle_id: "00000000-0000-0000-0000-000000000001".into(),
            name: name.into(),
            layout: "saga".into(),
            type_line: type_line.into(),
            mana_cost: Some("{3}{B}{B}".into()),
            colors: vec!["B".into()],
            color_identity: vec!["B".into()],
            keywords: keywords.iter().map(|k| (*k).to_string()).collect(),
            commander_legal: true,
            ..CardRecord::default()
        }
    }

    fn single_front_program(abilities: Vec<AbilityIR>, face_keywords: &[&str]) -> CardProgram {
        CardProgram {
            oracle_id: "00000000-0000-0000-0000-000000000001".into(),
            trust_level: "trusted".into(),
            faces: vec![FaceIR {
                face_id: "front".into(),
                name: "Test Saga".into(),
                type_line: "Enchantment — Saga".into(),
                keywords: face_keywords.iter().map(|k| (*k).to_string()).collect(),
                ..FaceIR::default()
            }],
            abilities,
            ..CardProgram::default()
        }
    }

    fn chapter_ir(key: &str, event: &str, condition: Option<Value>) -> AbilityIR {
        AbilityIR {
            key: key.into(),
            ability_id: key.into(),
            face_id: Some("front".into()),
            event: event.into(),
            active_zone: "battlefield".into(),
            trust_level: "trusted".into(),
            coverage: vec![
                "generated_oracle_ir".into(),
                "triggered_ability".into(),
                "current_ability_fragment_required".into(),
                "saga_chapter_dispatch".into(),
            ],
            capability_dependencies: vec![SAGA_LORE_CAPABILITY.into()],
            effects: vec![json!({"op": "draw", "amount": 1})],
            event_condition: condition,
            ..AbilityIR::default()
        }
    }

    fn lore_entry_def() -> AbilityDefinition {
        AbilityDefinition {
            id: "static:front:intrinsic-entry-lore".into(),
            kind: AbilityKind::Entry {
                rule: EntryRule::IntrinsicCounter {
                    counter: CounterKind::Lore,
                    amount: 1,
                    required_type: Some(IntrinsicCounterType::Saga),
                },
            },
            targets: vec![],
            instructions: vec![],
            costs: None,
            modes: vec![],
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: vec![],
        }
    }

    fn chapter_def(id: &str, chapter: u8) -> AbilityDefinition {
        AbilityDefinition {
            id: id.into(),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::SagaChapter { chapter },
            },
            targets: vec![],
            instructions: vec![],
            costs: None,
            modes: vec![],
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: vec![],
        }
    }

    #[test]
    fn read_ahead_closure_requires_exact_chapter_coverage_and_lore() {
        let mut read = lore_entry_def();
        read.kind = AbilityKind::Entry { rule: EntryRule::ReadAhead { chapters: vec![1, 2, 3] } };
        let mut abilities = vec![lore_entry_def(), read.clone(), chapter_def("I", 1), chapter_def("II", 2)];
        assert!(!has_complete_read_ahead(&abilities));
        abilities.push(chapter_def("III", 3));
        assert!(has_complete_read_ahead(&abilities));
        assert!(!has_complete_read_ahead(&abilities[1..]));
        let mut implicit = abilities[1..].to_vec();
        ensure_read_ahead_lore(&mut implicit);
        ensure_read_ahead_lore(&mut implicit);
        assert!(has_complete_read_ahead(&implicit));
        abilities.push(read);
        assert!(!has_complete_read_ahead(&abilities));
    }

    #[test]
    fn standard_three_chapter_saga_lowers_and_computes_final_chapter() {
        let record = saga_record("The Eldest Reborn", "Enchantment — Saga", &[]);
        let irs = vec![
            chapter_ir("trigger:front:n2", "saga.chapter.1", None),
            chapter_ir(
                "trigger:front:n3",
                "saga.chapter.2",
                Some(source_object_clause()),
            ),
            chapter_ir("trigger:front:n4", "saga.chapter.3", None),
        ];
        let program = single_front_program(irs.clone(), &[]);
        let types = vec![CardType::Enchantment];
        let subtypes = vec!["saga".to_string()];

        assert!(is_saga_header(&types, &subtypes));
        assert!(validate_saga_layout_header(&record, &program, 6, &types, &subtypes).is_ok());
        assert!(validate_saga_layout_header(&record, &program, 5, &types, &subtypes).is_err());

        // Compound Saga card forms (creature-Saga, land-Saga) also pass header check under v6.
        assert!(
            validate_saga_layout_header(
                &record,
                &program,
                6,
                &[CardType::Enchantment, CardType::Creature],
                &subtypes,
            )
            .is_ok()
        );
        assert!(
            validate_saga_layout_header(
                &record,
                &program,
                6,
                &[CardType::Enchantment, CardType::Land],
                &["saga".to_string(), "urza's".to_string()],
            )
            .is_ok()
        );

        let ctx = LoweringContext::new(&record, &program, 6);
        let mut abilities = vec![lore_entry_def()];
        for (idx, ir) in irs.iter().enumerate() {
            let kind = lower_saga_chapter_ability(&ctx, ir, true)
                .unwrap()
                .expect("expected SagaChapter ability kind");
            let expected_ch = (idx + 1) as u8;
            assert_eq!(
                kind,
                AbilityKind::Triggered {
                    event: TriggerEvent::SagaChapter {
                        chapter: expected_ch
                    }
                }
            );
            abilities.push(AbilityDefinition {
                id: ir.ability_id.clone(),
                kind,
                targets: vec![],
                instructions: vec![],
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: vec![],
            });
        }

        // Non-chapter event returns Ok(None).
        let other = AbilityIR {
            event: "permanent.enter".into(),
            ..chapter_ir("trigger:front:other", "permanent.enter", None)
        };
        assert_eq!(
            lower_saga_chapter_ability(&ctx, &other, true).unwrap(),
            None
        );

        assert_eq!(saga_final_chapter(&abilities).unwrap(), Some(3));
        assert_eq!(
            validate_saga_definition(true, &abilities, 6).unwrap(),
            Some(3)
        );
        assert!(validate_saga_definition(true, &abilities, 5).is_err());

        // Zero-chapter Saga (e.g. Summon: Magus Sisters) yields None (never sacrificed by CR 704.5s).
        let zero_chapters = vec![lore_entry_def()];
        assert_eq!(saga_final_chapter(&zero_chapters).unwrap(), None);
        assert_eq!(
            validate_saga_definition(true, &zero_chapters, 6).unwrap(),
            None
        );
    }

    #[test]
    fn multi_chapter_ability_expands_and_rejects_malformed_combined_event() {
        let base = chapter_def("trigger:front:n2", 1);
        let mut expanded = expand_multi_chapter_ability(&base, &[1, 2]).unwrap();
        assert_eq!(expanded.len(), 2);
        assert_eq!(expanded[0].id, "trigger:front:n2");
        assert_eq!(
            expanded[0].kind,
            AbilityKind::Triggered {
                event: TriggerEvent::SagaChapter { chapter: 1 }
            }
        );
        assert_eq!(expanded[1].id, "trigger:front:n2:chapter:2");
        assert_eq!(
            expanded[1].kind,
            AbilityKind::Triggered {
                event: TriggerEvent::SagaChapter { chapter: 2 }
            }
        );

        let mut abilities = vec![lore_entry_def()];
        abilities.append(&mut expanded);
        assert_eq!(saga_final_chapter(&abilities).unwrap(), Some(2));
        abilities.push(chapter_def("trigger:front:n3", 3));
        assert_eq!(
            validate_saga_definition(true, &abilities, 6).unwrap(),
            Some(3)
        );

        // Invalid chapter lists fail closed.
        assert!(expand_multi_chapter_ability(&base, &[]).is_err());
        assert!(expand_multi_chapter_ability(&base, &[0, 1]).is_err());
        assert!(expand_multi_chapter_ability(&base, &[2, 2]).is_err());
        assert!(expand_multi_chapter_ability(&base, &[2, 1]).is_err());
        assert!(expand_multi_chapter_ability(&lore_entry_def(), &[1, 2]).is_err());

        // Malformed combined event (e.g. Death in Heaven's saga.chapter.1_2) fails closed.
        let malformed = chapter_ir("trigger:front:n2", "saga.chapter.1_2", None);
        assert!(parse_saga_chapter_event("saga.chapter.1_2").is_err());
        assert!(parse_saga_chapter_event("saga.chapter.0").is_err());
        assert!(parse_saga_chapter_event("saga.chapter.01").is_err());
        assert!(parse_saga_chapter_event("saga.chapter.abc").is_err());
        assert!(parse_saga_chapter_event("saga.chapter.").is_err());
        assert!(parse_saga_chapter_event("saga.chapter.256").is_err());
        assert!(lower_saga_chapter(6, "1_2", &malformed, true).is_err());
    }

    #[test]
    fn read_ahead_is_rejected_fail_closed_in_slice_a() {
        let types = vec![CardType::Enchantment];
        let subtypes = vec!["saga".to_string()];

        // 1. Printed keyword on CardRecord.
        let record_kw = saga_record(
            "Urza Assembles the Titans",
            "Enchantment — Saga",
            &["Read Ahead"],
        );
        let program_plain = single_front_program(vec![], &[]);
        assert!(has_read_ahead(&record_kw, &program_plain));
        assert!(
            validate_saga_layout_header(&record_kw, &program_plain, 6, &types, &subtypes)
                .unwrap_err()
                .message
                .contains("Read Ahead")
        );

        // 2. Face keyword on CardProgram.
        let record_plain = saga_record("The Phasing of Zhalfir", "Enchantment — Saga", &[]);
        let program_face_kw = single_front_program(vec![], &["read ahead"]);
        assert!(has_read_ahead(&record_plain, &program_face_kw));
        assert!(reject_read_ahead(&record_plain, &program_face_kw).is_err());

        // 3. Handler replacement.entry.read-ahead.v1 (exact corpus shape).
        let read_ahead_ability = AbilityIR {
            key: "static:front:n1".into(),
            ability_id: "static:front:n1".into(),
            face_id: Some("front".into()),
            event: "zone.change".into(),
            active_zone: "all".into(),
            coverage: vec![
                "generated_oracle_ir".into(),
                "runtime_static_handler".into(),
                READ_AHEAD_COVERAGE.into(),
                "replacement_aware_lore_entry".into(),
                "read ahead".into(),
            ],
            handlers: vec![json!({
                "chapter_numbers": [1, 2, 3],
                "counter_name": "lore",
                "event": "zone.change",
                "handler_id": READ_AHEAD_HANDLER_ID,
                "rule_id": "714.3b",
                "schema_version": 1
            })],
            ..AbilityIR::default()
        };
        let program_handler = single_front_program(vec![read_ahead_ability], &[]);
        assert!(has_read_ahead(&record_plain, &program_handler));
        assert!(
            validate_saga_layout_header(&record_plain, &program_handler, 6, &types, &subtypes)
                .is_ok()
        );

        // 4. Coverage tag alone without handler/keyword.
        let coverage_only = AbilityIR {
            coverage: vec![READ_AHEAD_COVERAGE.into()],
            ..AbilityIR::default()
        };
        let program_cov = single_front_program(vec![coverage_only], &[]);
        assert!(has_read_ahead(&record_plain, &program_cov));
        assert!(reject_read_ahead(&record_plain, &program_cov).is_err());
    }

    #[test]
    fn non_saga_and_invalid_envelopes_are_rejected() {
        let record = saga_record("Not A Saga", "Enchantment", &[]);
        let program = single_front_program(vec![], &[]);

        // Non-Saga header checks.
        assert!(!is_saga_header(&[CardType::Enchantment], &[]));
        assert!(!is_saga_header(&[CardType::Artifact], &["saga".into()]));
        assert!(
            validate_saga_layout_header(&record, &program, 6, &[CardType::Enchantment], &[])
                .is_err()
        );
        assert!(
            validate_saga_layout_header(
                &record,
                &program,
                6,
                &[CardType::Artifact],
                &["saga".into()],
            )
            .is_err()
        );

        // Wrong layout or multi-face structure.
        let mut transform_record = record.clone();
        transform_record.layout = "transform".into();
        assert!(
            validate_saga_layout_header(
                &transform_record,
                &program,
                6,
                &[CardType::Enchantment],
                &["saga".into()],
            )
            .is_err()
        );
        let mut dfc_saga = record.clone();
        dfc_saga.faces.push(FaceIR {
            face_id: "back".into(),
            ..FaceIR::default()
        });
        assert!(
            validate_saga_layout_header(
                &dfc_saga,
                &program,
                6,
                &[CardType::Enchantment],
                &["saga".into()],
            )
            .is_err()
        );

        // Chapter trigger rejected on non-Saga.
        let ch1 = chapter_ir("trigger:front:n2", "saga.chapter.1", None);
        assert!(lower_saga_chapter(6, "1", &ch1, false).is_err());

        // Invalid shell / modifiers on Saga chapter trigger.
        let mut wrong_zone = ch1.clone();
        wrong_zone.active_zone = "graveyard".into();
        assert!(lower_saga_chapter(6, "1", &wrong_zone, true).is_err());

        let mut bad_cond = ch1.clone();
        bad_cond.event_condition =
            Some(json!({"field": "controller", "op": "eq", "value": "$source.controller"}));
        assert!(lower_saga_chapter(6, "1", &bad_cond, true).is_err());

        let mut empty_effects = ch1.clone();
        empty_effects.effects.clear();
        assert!(lower_saga_chapter(6, "1", &empty_effects, true).is_err());

        let mut with_handler = ch1.clone();
        with_handler.handlers.push(json!({"handler_id": "x"}));
        assert!(lower_saga_chapter(6, "1", &with_handler, true).is_err());

        let mut with_batch = ch1.clone();
        with_batch.coverage.push(COVERAGE_BATCH.into());
        assert!(lower_saga_chapter(6, "1", &with_batch, true).is_err());

        // Definition checks reject non-Saga carrying Saga rules and Saga missing/bad lore entry.
        assert!(validate_saga_definition(false, &[lore_entry_def()], 6).is_err());
        assert!(validate_saga_definition(false, &[chapter_def("c1", 1)], 6).is_err());
        assert_eq!(validate_saga_definition(false, &[], 6).unwrap(), None);

        assert!(validate_saga_definition(true, &[chapter_def("c1", 1)], 6).is_err());
        let bad_amount = AbilityDefinition {
            kind: AbilityKind::Entry {
                rule: EntryRule::IntrinsicCounter {
                    counter: CounterKind::Lore,
                    amount: 2,
                    required_type: Some(IntrinsicCounterType::Saga),
                },
            },
            ..lore_entry_def()
        };
        assert!(validate_saga_definition(true, &[bad_amount, chapter_def("c1", 1)], 6).is_err());
        assert!(validate_saga_definition(true, &[lore_entry_def(), lore_entry_def()], 6).is_err());
        assert!(
            validate_saga_definition(true, &[lore_entry_def(), chapter_def("c0", 0)], 6).is_err()
        );
    }

    #[test]
    fn parse_read_ahead_handler_validates_exact_corpus_envelope() {
        let valid = json!({
            "chapter_numbers": [1, 2, 3],
            "counter_name": "lore",
            "event": "zone.change",
            "handler_id": READ_AHEAD_HANDLER_ID,
            "rule_id": "714.3b",
            "schema_version": 1
        });
        assert_eq!(parse_read_ahead_handler(&valid).unwrap(), vec![1, 2, 3]);

        // Non-object rejected.
        assert!(parse_read_ahead_handler(&json!("bad")).is_err());

        // Missing or extra key rejected.
        let mut missing_rule = valid.clone();
        missing_rule.as_object_mut().unwrap().remove("rule_id");
        assert!(parse_read_ahead_handler(&missing_rule).is_err());

        let mut extra_key = valid.clone();
        extra_key
            .as_object_mut()
            .unwrap()
            .insert("extra".into(), json!(true));
        assert!(parse_read_ahead_handler(&extra_key).is_err());

        // Wrong field values rejected.
        for (key, bad_val) in [
            ("handler_id", json!("replacement.entry.other.v1")),
            ("rule_id", json!("714.3a")),
            ("event", json!("permanent.enter")),
            ("counter_name", json!("+1/+1")),
            ("schema_version", json!(2)),
            ("chapter_numbers", json!([])),
            ("chapter_numbers", json!([0, 1])),
            ("chapter_numbers", json!([2, 1])),
            ("chapter_numbers", json!([1, 1])),
            ("chapter_numbers", json!([1, 256])),
            ("chapter_numbers", json!(["1"])),
        ] {
            let mut bad = valid.clone();
            bad.as_object_mut().unwrap().insert(key.into(), bad_val);
            assert!(
                parse_read_ahead_handler(&bad).is_err(),
                "expected error for invalid {key}"
            );
        }
    }

    #[test]
    fn parse_combined_saga_chapter_event_handles_single_and_combined() {
        assert_eq!(
            parse_combined_saga_chapter_event("saga.chapter.1").unwrap(),
            vec![1]
        );
        assert_eq!(
            parse_combined_saga_chapter_event("saga.chapter.1_2").unwrap(),
            vec![1, 2]
        );
        assert_eq!(
            parse_combined_saga_chapter_event("saga.chapter.1_2_3").unwrap(),
            vec![1, 2, 3]
        );
        assert!(parse_combined_saga_chapter_event("saga.chapter.").is_err());
        assert!(parse_combined_saga_chapter_event("saga.chapter.1_").is_err());
        assert!(parse_combined_saga_chapter_event("saga.chapter._1").is_err());
        assert!(parse_combined_saga_chapter_event("saga.chapter.0_1").is_err());
        assert!(parse_combined_saga_chapter_event("saga.chapter.01_2").is_err());
        assert!(parse_combined_saga_chapter_event("saga.chapter.2_1").is_err());
        assert!(parse_combined_saga_chapter_event("saga.chapter.1_1").is_err());
        assert!(parse_combined_saga_chapter_event("permanent.enter").is_err());
    }

    #[test]
    fn saga_final_chapter_resolved_fails_closed_with_missing_variant() {
        assert!(is_saga_final_chapter_resolved_event(
            SAGA_FINAL_CHAPTER_RESOLVED_EVENT
        ));
        assert!(!is_saga_final_chapter_resolved_event("saga.chapter.3"));

        let ir = chapter_ir("trigger:front:n3", SAGA_FINAL_CHAPTER_RESOLVED_EVENT, None);
        let err = lower_saga_final_chapter_resolved(6, &ir).unwrap_err();
        assert!(
            err.message
                .contains("TriggerEvent::SagaFinalChapterResolved"),
            "unexpected error: {}",
            err.message
        );
        assert!(lower_saga_final_chapter_resolved(5, &ir).is_err());

        let mut wrong_zone = ir.clone();
        wrong_zone.active_zone = "graveyard".into();
        assert!(lower_saga_final_chapter_resolved(6, &wrong_zone).is_err());

        let wrong_event = chapter_ir("trigger:front:n1", "saga.chapter.1", None);
        assert!(lower_saga_final_chapter_resolved(6, &wrong_event).is_err());

        // Exact corpus shape for Narci, Fable Singer and Tom Bombadil carries
        // controller == $source.controller event_condition and still fails closed
        // on the missing TriggerEvent::SagaFinalChapterResolved variant.
        let corpus_ir = chapter_ir(
            "trigger:front:n3",
            SAGA_FINAL_CHAPTER_RESOLVED_EVENT,
            Some(json!({"field": "controller", "op": "eq", "value": "$source.controller"})),
        );
        let corpus_err = lower_saga_final_chapter_resolved(6, &corpus_ir).unwrap_err();
        assert!(
            corpus_err
                .message
                .contains("TriggerEvent::SagaFinalChapterResolved"),
            "unexpected error: {}",
            corpus_err.message
        );
    }

    #[test]
    fn high_chapter_sagas_up_to_six_lower_and_reject_adjacent_invalid() {
        let mut abilities = vec![lore_entry_def()];
        for ch in 1u8..=6u8 {
            let ev = format!("saga.chapter.{ch}");
            let ir = chapter_ir(&format!("trigger:front:n{}", ch + 1), &ev, None);
            let kind = lower_saga_chapter(6, &ch.to_string(), &ir, true).unwrap();
            assert_eq!(
                kind,
                AbilityKind::Triggered {
                    event: TriggerEvent::SagaChapter { chapter: ch }
                }
            );
            abilities.push(AbilityDefinition {
                id: ir.ability_id,
                kind,
                targets: vec![],
                instructions: vec![],
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: vec![],
            });
        }
        assert_eq!(saga_final_chapter(&abilities).unwrap(), Some(6));
        assert_eq!(
            validate_saga_definition(true, &abilities, 6).unwrap(),
            Some(6)
        );

        // Adjacent rejects on chapter 6 boundary / schema / zone / non-Saga.
        let ch6 = chapter_ir("trigger:front:n7", "saga.chapter.6", None);
        assert!(lower_saga_chapter(5, "6", &ch6, true).is_err());
        assert!(lower_saga_chapter(6, "6", &ch6, false).is_err());
        let mut bad_zone = ch6.clone();
        bad_zone.active_zone = "stack".into();
        assert!(lower_saga_chapter(6, "6", &bad_zone, true).is_err());
        assert!(parse_saga_chapter_event("saga.chapter.06").is_err());
        assert!(parse_saga_chapter_event("saga.chapter.256").is_err());
        assert!(validate_saga_definition(true, &abilities, 5).is_err());
    }

    #[test]
    fn lower_read_ahead_entry_from_program_validates_and_rejects_duplicates() {
        let plain = single_front_program(vec![], &[]);
        assert_eq!(lower_read_ahead_entry_from_program(&plain, 6).unwrap(), None);

        let handler = json!({
            "chapter_numbers": [1, 2, 3],
            "counter_name": "lore",
            "event": "zone.change",
            "handler_id": READ_AHEAD_HANDLER_ID,
            "rule_id": "714.3b",
            "schema_version": 1
        });
        let ability = AbilityIR {
            key: "static:front:n1".into(),
            ability_id: "static:front:n1".into(),
            face_id: Some("front".into()),
            event: "zone.change".into(),
            active_zone: "all".into(),
            handlers: vec![handler.clone()],
            ..AbilityIR::default()
        };
        let valid_program = single_front_program(vec![ability.clone()], &[]);
        assert_eq!(
            lower_read_ahead_entry_from_program(&valid_program, 6).unwrap(),
            Some(EntryRule::ReadAhead {
                chapters: vec![1, 2, 3],
            })
        );
        assert!(lower_read_ahead_entry_from_program(&valid_program, 5).is_err());

        let dup_program = single_front_program(vec![ability.clone(), ability], &[]);
        assert!(lower_read_ahead_entry_from_program(&dup_program, 6).is_err());
    }
}
