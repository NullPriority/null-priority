#![allow(dead_code)]

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use np_card_program::artifacts::instruction::{CounterKind, Operation};
use np_card_program::artifacts::instruction_path::visit_instruction_paths;
use np_card_program::artifacts::recipient::RecipientRef;
use np_card_program::artifacts::{
    AbilityDefinition, AbilityKind, ActivationAccess, ActivationTiming, CardType,
    LibraryInstruction, ManaColor, TokenDefinition,
};

use np_lowering_input::context::{
    LoweringContext, LoweringResult, err, exact_keys as has_exact_keys, exact_str, exact_u64,
};

const DECAYED_HANDLER_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const DECAYED_FRAGMENT_KEYS: &[&str] = &["kind", "value"];
const DECAYED_VALUE_KEYS: &[&str] = &["amount", "kind", "schema_version"];

const DECAYED_RENEW_KEYS: &[&str] = &[
    "op",
    "amount",
    "announced_target_count",
    "cards",
    "counter",
    "maximum_targets",
    "schema_version",
    "source",
];

fn require_exact_object_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    if !has_exact_keys(map, expected) {
        return Err(err(format!(
            "{label} has unexpected keys: expected {expected:?}"
        )));
    }
    Ok(())
}

// ===========================================================================
// 5. DECAYED (CR 702.147a) — *Rot-Curse Rakshasa* & *Zombie* token
// ===========================================================================

/// Typed CR 702.147a specification for `ability.trigger.decayed.v1`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct DecayedStaticSpec {
    pub rule_id: &'static str,
    pub amount: u64,
    pub cant_block: bool,
    pub sacrifice_at_end_of_combat_on_attack: bool,
}

impl DecayedStaticSpec {
    pub const DEFAULT: Self = Self {
        rule_id: "702.147a",
        amount: 1,
        cant_block: true,
        sacrifice_at_end_of_combat_on_attack: true,
    };
}

/// Strictly parse the static `ability.trigger.decayed.v1` handler used by both
/// *Rot-Curse Rakshasa* and decayed *Zombie* tokens.
pub fn parse_decayed_static_handler(handler: &Value) -> LoweringResult<DecayedStaticSpec> {
    let map = handler
        .as_object()
        .ok_or_else(|| err("decayed static handler must be a JSON object"))?;
    require_exact_object_keys(map, DECAYED_HANDLER_KEYS, "decayed static handler")?;
    if exact_str(&map["handler_id"], "decayed.handler_id")? != "ability.trigger.decayed.v1"
        || exact_str(&map["event"], "decayed.event")? != "continuous"
        || exact_u64(&map["schema_version"], "decayed.schema_version")? != 1
    {
        return Err(err(
            "decayed static handler requires handler_id `ability.trigger.decayed.v1`, event `continuous`, schema_version 1",
        ));
    }
    let frag = map["fragment"]
        .as_object()
        .ok_or_else(|| err("decayed static handler fragment must be a JSON object"))?;
    require_exact_object_keys(frag, DECAYED_FRAGMENT_KEYS, "decayed.fragment")?;
    if exact_str(&frag["kind"], "decayed.fragment.kind")? != "combat_keyword_trigger" {
        return Err(err(
            "decayed static handler fragment kind must be `combat_keyword_trigger`",
        ));
    }
    let val = frag["value"]
        .as_object()
        .ok_or_else(|| err("decayed static handler fragment value must be a JSON object"))?;
    require_exact_object_keys(val, DECAYED_VALUE_KEYS, "decayed.fragment.value")?;
    let amount = exact_u64(&val["amount"], "decayed.amount")?;
    let kind = exact_str(&val["kind"], "decayed.kind")?;
    let sv = exact_u64(&val["schema_version"], "decayed.value.schema_version")?;
    if amount != 1 || kind != "decayed" || sv != 1 {
        return Err(err(format!(
            "decayed fragment requires amount=1, kind=`decayed`, schema_version=1 (got {amount}, `{kind}`, {sv})"
        )));
    }
    Ok(DecayedStaticSpec::DEFAULT)
}

/// Typed specification for *Rot-Curse Rakshasa*'s Renew activated effect
/// (`announced-x-decayed-counter-targets-v1`).
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct DecayedCounterRenewSpec {
    pub amount: u64,
    pub counter: String,
    pub announced_target_count: bool,
    pub cards: String,
    pub source: String,
}

/// Strictly validate the `place_counters_on_targets` payload placing `decayed`
/// counters (*Rot-Curse Rakshasa*), strictly gated to schema version 6+.
/// Graveyard `exile_source` is already supported at `activations.rs:318`.
pub fn parse_decayed_counter_renew_spec(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<DecayedCounterRenewSpec> {
    if ctx.schema_version < 6 {
        return Err(err(
            "decayed counter renew placement requires schema version 6+",
        ));
    }
    require_exact_object_keys(map, DECAYED_RENEW_KEYS, "decayed counter renew")?;
    if exact_str(&map["op"], "decayed_renew.op")? != "place_counters_on_targets"
        || exact_u64(&map["schema_version"], "decayed_renew.schema_version")? != 2
        || exact_str(&map["counter"], "decayed_renew.counter")? != "decayed"
        || map["announced_target_count"].as_bool() != Some(true)
        || exact_str(&map["cards"], "decayed_renew.cards")? != "$targets"
        || exact_str(&map["source"], "decayed_renew.source")? != "$source"
    {
        return Err(err(
            "decayed counter renew payload does not match exact v2 `place_counters_on_targets` contract",
        ));
    }
    let amount = exact_u64(&map["amount"], "decayed_renew.amount")?;
    if amount != 1 {
        return Err(err(format!(
            "decayed counter renew requires amount 1, got {amount}"
        )));
    }
    let max_targets = map["maximum_targets"]
        .as_object()
        .ok_or_else(|| err("decayed_renew.maximum_targets must be an object"))?;
    require_exact_object_keys(max_targets, &["kind", "schema_version"], "maximum_targets")?;
    if exact_str(&max_targets["kind"], "maximum_targets.kind")? != "selected_target_count"
        || exact_u64(
            &max_targets["schema_version"],
            "maximum_targets.schema_version",
        )? != 1
    {
        return Err(err(
            "decayed_renew.maximum_targets must be `{ kind: \"selected_target_count\", schema_version: 1 }`",
        ));
    }
    Ok(DecayedCounterRenewSpec {
        amount,
        counter: "decayed".to_string(),
        announced_target_count: true,
        cards: "$targets".to_string(),
        source: "$source".to_string(),
    })
}

/// Validated lowering entrypoint for *Rot-Curse Rakshasa*'s Renew decayed-counter
/// effect (`announced-x-decayed-counter-targets-v1`), strictly gated to schema
/// version 6+ now that `CounterKind::Decayed` is landing via
/// `W6M6A-RT-DecayedInst` + `W6M6A-RT-DecayedCnt` and graveyard `exile_source`
/// is already supported at `activations.rs:318`.
pub fn lower_decayed_counter_renew_spec(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<(DecayedCounterRenewSpec, CounterKind)> {
    let spec = parse_decayed_counter_renew_spec(ctx, map)?;
    Ok((spec, CounterKind::Decayed))
}

// ===========================================================================
// 6. PHASE 6 KEYWORD CLOSURE HELPERS (209 Commander-legal IDs in Phase 2)
// ===========================================================================
//
// All 8 target buckets ALREADY compile their runtime semantics cleanly in
// `lowering` + `rules-runtime`; they fail card-level strict lowering solely
// because `lowering/mod.rs`'s compiled keyword closure check does not yet
// record them:
//   - Ability words (CR 207.2c): `heroic` (37), `rally` (13), `lieutenant` (3)
//   - Keyword actions (CR 701): `amass` (39), `populate` (16)
//   - Keyword abilities (CR 702): `fabricate` (15), `outlast` (8),
//     `basic landcycling` / `landcycling` / `typecycling` + specific cyclings (79)
//   (1 card overlaps: *Cayth, Famed Mechanist* has `fabricate` + `populate`.)
//
// Single-line wire-up in `lowering/mod.rs` (right next to
// `reconcile_persist_undying_keywords`):
//   w8_s01_keywords::reconcile_phase6_keywords(
//       &expected_keywords,
//       &record.oracle_text,
//       header.is_spell_form,
//       &abilities,
//       &derivatives,
//       &mut actual_keywords,
//, |_| false);

/// CR 207.2c nonfunctional ability words targeted by Phase 6 keyword closure.
pub(crate) const PHASE6_ABILITY_WORDS: &[&str] = &[
    "heroic",
    "rally",
    "lieutenant",
    "repartee",
    "paradox",
    "pack tactics",
    "strange new worlds",
    "void",
    "survival",
    "landfall",
];

/// Explicit allowlist of specific typecycling keyword tags (CR 702.29e).
/// Umbrella tags `"typecycling"` and `"landcycling"` are handled separately
/// with strict evidence checks so unrelated cycling variants fail closed.
pub(crate) const PHASE6_SPECIFIC_TYPECYCLING_KEYWORDS: &[&str] = &[
    "basic landcycling",
    "plainscycling",
    "islandcycling",
    "swampcycling",
    "mountaincycling",
    "forestcycling",
    "wizardcycling",
    "halflingcycling",
    "slivercycling",
    "desertcycling",
];

/// Strict CR 207.2c ability-word label check mirroring
/// `lowering/mod.rs::oracle_has_ability_word_label`.
pub fn oracle_has_ability_word_label_strict(oracle_text: &str, word: &str) -> bool {
    oracle_text.lines().any(|line| {
        let trimmed = line.trim_start();
        let Some(rest) = trimmed
            .get(..word.len())
            .filter(|prefix| prefix.eq_ignore_ascii_case(word))
            .and_then(|_| trimmed.get(word.len()..))
        else {
            return false;
        };
        if !rest.starts_with(|c: char| c.is_ascii_whitespace()) {
            return false;
        }
        let mut after = rest.trim_start_matches(|c: char| c.is_ascii_whitespace());
        if let Some(after_digits) = after.strip_prefix(|c: char| c.is_ascii_digit()) {
            let stripped = after_digits.trim_start_matches(|c: char| c.is_ascii_digit());
            if stripped.starts_with(|c: char| c.is_ascii_whitespace()) {
                after = stripped.trim_start_matches(|c: char| c.is_ascii_whitespace());
            } else {
                return false;
            }
        }
        let Some(body) = after
            .strip_prefix('\u{2014}')
            .or_else(|| after.strip_prefix('-'))
        else {
            return false;
        };
        body.starts_with(|c: char| c.is_ascii_whitespace()) && !body.trim().is_empty()
    })
}

/// Reconcile CR 207.2c ability words `heroic`, `rally`, and `lieutenant`
/// only when the printed oracle text carries `<word> — <text>` AND at least
/// one non-spell ability (or the lowered `Spell` for instant/sorcery forms)
/// compiled.
pub fn reconcile_phase6_ability_words(
    expected_keywords: &BTreeSet<String>,
    oracle_text: &str,
    is_spell_form: bool,
    abilities: &[AbilityDefinition],
    actual_keywords: &mut BTreeSet<String>,
) {
    let has_host = abilities.iter().any(|ability| {
        !matches!(ability.kind, AbilityKind::Spell)
            || (is_spell_form && matches!(ability.kind, AbilityKind::Spell))
    });
    if !has_host {
        return;
    }
    for &word in PHASE6_ABILITY_WORDS {
        if expected_keywords.contains(word) && oracle_has_ability_word_label_strict(oracle_text, word)
        {
            actual_keywords.insert(word.to_string());
        }
    }
}

/// Reconcile CR 701.44 `amass` and CR 701.30 `populate` strictly from compiled
/// `Operation::Amass` and `Operation::Populate` nodes in lowered ability bodies.
pub fn reconcile_amass_populate_keywords(
    expected_keywords: &BTreeSet<String>,
    abilities: &[AbilityDefinition],
    actual_keywords: &mut BTreeSet<String>,
) {
    let want_amass = expected_keywords.contains("amass");
    let want_populate = expected_keywords.contains("populate");
    if !want_amass && !want_populate {
        return;
    }
    let mut has_amass = false;
    let mut has_populate = false;
    for ability in abilities {
        for body in ability.all_instruction_bodies() {
            let _ = visit_instruction_paths(body, |_, op| match op {
                Operation::Amass { .. } => has_amass = true,
                Operation::Populate | Operation::PopulateWithHasteAndCleanup => has_populate = true,
                _ => {}
            });
        }
    }
    if want_amass && has_amass {
        actual_keywords.insert("amass".to_string());
    }
    if want_populate && has_populate {
        actual_keywords.insert("populate".to_string());
    }
}

fn is_fabricate_servo_token(token: &TokenDefinition) -> bool {
    token.name == "Servo"
        && token.card_types == [CardType::Artifact, CardType::Creature]
        && token.subtypes == ["Servo"]
        && token.colors.is_empty()
        && token.power == Some(1)
        && token.toughness == Some(1)
}

/// Reconcile CR 702.123a `fabricate` strictly from the exact `lower_fabricate`
/// two-branch `Operation::ChooseOption` shape (`+N` `+1/+1` counters OR `N`
/// 1/1 colorless Servo artifact creature tokens verified in `derivatives`).
pub fn reconcile_fabricate_keyword(
    expected_keywords: &BTreeSet<String>,
    abilities: &[AbilityDefinition],
    derivatives: &[TokenDefinition],
    actual_keywords: &mut BTreeSet<String>,
) {
    if !expected_keywords.contains("fabricate") {
        return;
    }
    let mut has_fabricate = false;
    for ability in abilities {
        for body in ability.all_instruction_bodies() {
            let _ = visit_instruction_paths(body, |_, op| {
                if let Operation::ChooseOption {
                    player: RecipientRef::Controller,
                    options,
                    target: None,
                } = op
                {
                    if options.len() == 2 {
                        if let (
                            [Operation::AddSourceCounters {
                                kind: CounterKind::PlusOnePlusOne,
                                count: counter_count,
                            }],
                            [Operation::CreateToken {
                                token,
                                count: token_count,
                                recipient: None,
                                tapped: false,
                                attacking: false,
                                cleanup: None,
                            }],
                        ) = (options[0].as_slice(), options[1].as_slice())
                        {
                            if *counter_count > 0
                                && token_count == counter_count
                                && derivatives
                                    .iter()
                                    .any(|d| d.id == *token && is_fabricate_servo_token(d))
                            {
                                has_fabricate = true;
                            }
                        }
                    }
                }
            });
        }
    }
    if has_fabricate {
        actual_keywords.insert("fabricate".to_string());
    }
}

fn is_endure_spirit_token(token: &TokenDefinition, amount: u32) -> bool {
    let Ok(pt) = i32::try_from(amount) else {
        return false;
    };
    token.name == "Spirit"
        && token.card_types == [CardType::Creature]
        && !token.legendary
        && token.subtypes == ["Spirit"]
        && token.colors == [ManaColor::White]
        && token.power == Some(pt)
        && token.toughness == Some(pt)
        && token.keywords.is_empty()
        && token.abilities.is_empty()
}

/// Reconcile CR 701.63a `endure` strictly from the exact `lower_endure`
/// two-branch `Operation::ChooseOption` shape (`+N` `+1/+1` counters OR `1`
/// `N/N` white Spirit creature token verified in `derivatives`).
pub fn reconcile_endure_keyword(
    expected_keywords: &BTreeSet<String>,
    abilities: &[AbilityDefinition],
    derivatives: &[TokenDefinition],
    actual_keywords: &mut BTreeSet<String>,
) {
    if !expected_keywords.contains("endure") {
        return;
    }
    let mut has_endure = false;
    for ability in abilities {
        for body in ability.all_instruction_bodies() {
            let _ = visit_instruction_paths(body, |_, op| {
                if let Operation::ChooseOption {
                    player: RecipientRef::Controller,
                    options,
                    target: None,
                } = op
                {
                    if options.len() == 2 {
                        if let (
                            [Operation::AddSourceCounters {
                                kind: CounterKind::PlusOnePlusOne,
                                count: counter_count,
                            }],
                            [Operation::CreateToken {
                                token,
                                count: 1,
                                recipient: None,
                                tapped: false,
                                attacking: false,
                                cleanup: None,
                            }],
                        ) = (options[0].as_slice(), options[1].as_slice())
                        {
                            if *counter_count > 0
                                && derivatives
                                    .iter()
                                    .any(|d| d.id == *token && is_endure_spirit_token(d, *counter_count))
                            {
                                has_endure = true;
                            }
                        }
                    }
                }
            });
        }
    }
    if has_endure {
        actual_keywords.insert("endure".to_string());
    }
}

fn oracle_has_keyword_word(oracle_text: &str, keyword: &str) -> bool {
    let lower = oracle_text.to_ascii_lowercase();
    let needle = keyword.to_ascii_lowercase();
    let mut start = 0;
    while let Some(pos) = lower[start..].find(&needle) {
        let abs = start + pos;
        let end = abs + needle.len();
        let before_ok = abs == 0
            || !lower[..abs]
                .chars()
                .next_back()
                .is_some_and(|c| c.is_ascii_alphanumeric());
        let after_ok = end == lower.len()
            || !lower[end..]
                .chars()
                .next()
                .is_some_and(|c| c.is_ascii_alphanumeric());
        if before_ok && after_ok {
            return true;
        }
        start = abs + needle.len().max(1);
    }
    false
}

/// Reconcile CR 702.107a `outlast` strictly from a lowered sorcery-speed
/// battlefield activated ability with a nonzero mana cost + tap source +
/// single `AddSourceCounters(+1/+1, 1)` instruction, corroborated by oracle text.
pub fn reconcile_outlast_keyword(
    expected_keywords: &BTreeSet<String>,
    oracle_text: &str,
    abilities: &[AbilityDefinition],
    actual_keywords: &mut BTreeSet<String>,
) {
    if !expected_keywords.contains("outlast") || !oracle_has_keyword_word(oracle_text, "outlast") {
        return;
    }
    let has_outlast = abilities.iter().any(|ability| {
        matches!(
            &ability.kind,
            AbilityKind::Activated { activation }
                if activation.access == ActivationAccess::BattlefieldController
                    && activation.timing == ActivationTiming::Sorcery
                    && activation.cost.tap_source
                    && !activation.cost.sacrifice_source
                    && !activation.cost.exile_source
                    && (activation.cost.mana.generic > 0
                        || activation.cost.mana.colored.iter().any(|&c| c > 0))
        ) && matches!(
            ability.instructions.as_slice(),
            [Operation::AddSourceCounters {
                kind: CounterKind::PlusOnePlusOne,
                count: 1,
            }]
        )
    });
    if has_outlast {
        actual_keywords.insert("outlast".to_string());
    }
}

/// Reconcile CR 702.29e `basic landcycling` / `landcycling` / `typecycling` and
/// explicit allowlisted specific typecycling keywords only when a lowered
/// `CyclingHand` activation containing a library search instruction is present
/// AND oracle text corroborates each matched keyword.
pub fn reconcile_typecycling_keywords(
    expected_keywords: &BTreeSet<String>,
    oracle_text: &str,
    abilities: &[AbilityDefinition],
    actual_keywords: &mut BTreeSet<String>,
) {
    let has_typecycling_activation = abilities.iter().any(|ability| {
        matches!(
            &ability.kind,
            AbilityKind::Activated { activation }
                if activation.access == ActivationAccess::CyclingHand
        ) && ability.instructions.iter().any(|op| {
            matches!(
                op,
                Operation::Library {
                    instruction: LibraryInstruction::Selection { .. }
                        | LibraryInstruction::SearchBasicLand { .. }
                        | LibraryInstruction::SearchTargetControllerBasic { .. }
                }
            )
        })
    });
    if !has_typecycling_activation {
        return;
    }
    let mut matched_any = false;
    let mut matched_landcycling = false;
    for &kw in PHASE6_SPECIFIC_TYPECYCLING_KEYWORDS {
        if oracle_has_keyword_word(oracle_text, kw) {
            matched_any = true;
            if matches!(
                kw,
                "basic landcycling"
                    | "plainscycling"
                    | "islandcycling"
                    | "swampcycling"
                    | "mountaincycling"
                    | "forestcycling"
            ) {
                matched_landcycling = true;
            }
            if expected_keywords.contains(kw) {
                actual_keywords.insert(kw.to_string());
            }
        }
    }
    if oracle_has_keyword_word(oracle_text, "landcycling") {
        matched_any = true;
        matched_landcycling = true;
    }
    if matched_landcycling && expected_keywords.contains("landcycling") {
        actual_keywords.insert("landcycling".to_string());
    }
    if matched_any && expected_keywords.contains("typecycling") {
        actual_keywords.insert("typecycling".to_string());
    }
}

/// Reconcile CR 702.84a `unearth` keyword when a lowered `OwnGraveyard`
/// activation carries `Operation::UnearthSource`.
pub fn reconcile_unearth_keyword(
    expected_keywords: &BTreeSet<String>,
    abilities: &[AbilityDefinition],
    actual_keywords: &mut BTreeSet<String>,
) {
    if !expected_keywords.contains("unearth") {
        return;
    }
    let has_unearth = abilities.iter().any(|ability| {
        matches!(&ability.kind, AbilityKind::Activated { .. })
            && matches!(ability.instructions.as_slice(), [Operation::UnearthSource])
    });
    if has_unearth {
        actual_keywords.insert("unearth".to_string());
    }
}

fn body_contains_op(body: &[Operation], pred: &impl Fn(&Operation) -> bool) -> bool {
    let mut found = false;
    let walked = visit_instruction_paths(body, |_, op| {
        // A reflexive trigger starts a separate instruction path at resolution.
        found |= pred(op)
            || matches!(op, Operation::ReflexiveTrigger { body, .. } if body_contains_op(body, pred));
    });
    walked.is_ok() && found
}

fn ability_contains_op(ability: &AbilityDefinition, pred: &impl Fn(&Operation) -> bool) -> bool {
    ability.all_instruction_bodies().any(|body| body_contains_op(body, pred))
}

fn has_trigger_timing<F: Fn(&np_card_program::event_spec::Timing) -> bool>(
    ability: &AbilityDefinition,
    pred: &F,
) -> bool {
    let AbilityKind::Triggered { event } = &ability.kind else {
        return false;
    };
    event.subscriptions().iter().any(|sub| pred(&sub.timing))
}

/// CR 722.1: sorcery-speed battlefield Station activation backed by either
/// native `ActivationCost::station` or the closed `ObjectCost::Selected`
/// tap-another-creature-you-control cost AND `Operation::Station`.
fn is_station_ability(ability: &AbilityDefinition) -> bool {
    use np_card_program::artifacts::cost::ObjectCost;
    use np_card_program::artifacts::selected_cost::{
        PayerAccess, SelectedOperation, SourceRelation,
    };
    use np_card_program::artifacts::ControllerRelation;
    use np_game_types::object::Zone;

    let AbilityKind::Activated { activation } = &ability.kind else {
        return false;
    };
    if activation.access != ActivationAccess::BattlefieldController
        || activation.timing != ActivationTiming::Sorcery
    {
        return false;
    }
    let has_station_cost = activation.cost.station.is_some()
        || ability.costs.as_ref().is_some_and(|cost| {
            cost.x_units == 0
                && cost.kicker.is_none()
                && cost.addons.is_empty()
                && cost.payment_modifiers.is_empty()
                && cost.extended_mana.is_none()
                && matches!(
                    cost.objects.as_slice(),
                    [ObjectCost::Selected { term }]
                        if term.operation == SelectedOperation::Tap
                            && term.access == PayerAccess::ControlledBattlefield
                            && term.source_relation == SourceRelation::Another
                            && term.count == 1
                            && matches!(
                                term.predicate.as_ref(),
                                Some(pred)
                                    if pred.zones == [Zone::Battlefield]
                                        && pred.controller == ControllerRelation::Any
                                        && pred.types_any == [CardType::Creature]
                            )
                )
        });
    has_station_cost && ability_contains_op(ability, &|op| matches!(op, Operation::Station))
}

/// CR 701.39: optional attack-exert static rule paired with its matching
/// companion `Timing::SelfExerted` triggered ability.
fn has_paired_exert_as_attacks(abilities: &[AbilityDefinition]) -> bool {
    use np_card_program::event_spec::Timing;

    abilities.iter().any(|ability| {
        let AbilityKind::ExertAsAttacks { spec } = &ability.kind else {
            return false;
        };
        abilities.iter().any(|other| {
            has_trigger_timing(other, &|timing| {
                matches!(
                    timing,
                    Timing::SelfExerted { linked_program }
                        if linked_program == &spec.result_semantic_key
                )
            })
        })
    })
}

/// CR 702.53a: sorcery-speed hand-discard Transmute activation searching the
/// controller's library for one card matching the discarded source's mana value.
fn is_transmute_ability(ability: &AbilityDefinition) -> bool {
    use np_card_program::artifacts::{LibrarySearchDestination, LibrarySelection};

    let AbilityKind::Activated { activation } = &ability.kind else {
        return false;
    };
    let has_nonzero_mana = activation.cost.mana.generic > 0
        || activation.cost.mana.colored.iter().any(|&c| c > 0);
    if activation.access != ActivationAccess::HandOwner
        || activation.timing != ActivationTiming::Sorcery
        || !activation.cost.discard_source
        || activation.cost.tap_source
        || activation.cost.untap_source
        || activation.cost.sacrifice_source
        || activation.cost.exile_source
        || !has_nonzero_mana
    {
        return false;
    }
    ability_contains_op(ability, &|op| {
        matches!(
            op,
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter,
                        max_count: 1,
                        max_count_expr: None,
                        ordered: false,
                        exile_free_cast_this_turn: false,
                        destination: LibrarySearchDestination::Hand,
                        reveal: true,
                    },
                },
            } if filter.mana_value_equal_discarded_source
        )
    })
}

/// CR 702.115a: combat-damage-to-a-player self trigger paired with exiling the
/// top card of that player's library.
fn is_ingest_ability(ability: &AbilityDefinition) -> bool {
    use np_card_program::artifacts::MillPlayer;
    use np_card_program::event_spec::{
        DamageRecipientKind, SelfCombatDamageRecipient, Timing,
    };

    let has_timing = has_trigger_timing(ability, &|timing| {
        matches!(
            timing,
            Timing::SelfCombatDamage {
                recipient: SelfCombatDamageRecipient::Player,
                opponents_only: false,
            } | Timing::SelfDamageDealt {
                recipient: DamageRecipientKind::Player,
                combat: Some(true),
                opponents_only: false,
            }
        )
    });
    has_timing
        && ability_contains_op(ability, &|op| {
            matches!(
                op,
                Operation::Library {
                    instruction: LibraryInstruction::ExileTop {
                        count: 1,
                        player: MillPlayer::EventRecipient,
                        face_down: false,
                    },
                }
            )
        })
}

/// CR 702.130a: self becomes-blocked trigger causing the defending player to
/// lose life with no companion life gain.
fn is_afflict_ability(ability: &AbilityDefinition) -> bool {
    use np_card_program::artifacts::recipient::CompanionGain;
    use np_card_program::event_spec::{BecomesBlockedSubject, BlockSubject, Timing};

    let has_timing = has_trigger_timing(ability, &|timing| {
        matches!(
            timing,
            Timing::Block {
                subject: BlockSubject::SourceBecomesBlocked,
            } | Timing::BecomesBlocked {
                subject: BecomesBlockedSubject::Source,
            }
        )
    });
    has_timing
        && ability_contains_op(ability, &|op| {
            matches!(
                op,
                Operation::LifeBatch { batch }
                    if batch.losers == RecipientRef::DeclaredAttack
                        && matches!(batch.gain, CompanionGain::None)
            )
        })
}

/// A CR 702.49 stack activation with the exact access and return payment.
fn is_ninjutsu_keyword_activation(
    activation: &np_card_program::artifacts::activation::ActivationSpec,
    access: ActivationAccess,
) -> bool {
    use np_card_program::artifacts::activation::ActivationResult;
    use np_card_program::artifacts::activation_requirements::ActivationRequirements;
    use np_card_program::artifacts::selected_cost::{
        PayerAccess, SelectedCost, SelectedOperation, SourceRelation,
    };
    use np_card_program::artifacts::{
        CombatStateFilter, ControllerRelation, ObjectPredicate,
    };
    use np_game_types::object::Zone;

    if activation.access != access
        || activation.timing != ActivationTiming::Priority
        || activation.result != ActivationResult::Stack
        || activation.spend_restriction.is_some()
        || activation.requirements != ActivationRequirements::default()
        || activation.cost.tap_source
        || activation.cost.untap_source
        || activation.cost.sacrifice_source
        || activation.cost.exile_source
        || activation.cost.discard_source
        || activation.cost.life_payment > 0
        || activation.cost.energy_payment > 0
        || activation.cost.loyalty_delta.is_some()
        || activation.cost.crew_power.is_some()
        || activation.cost.station.is_some()
    {
        return false;
    }
    let Some(SelectedCost {
        operation: SelectedOperation::ReturnToOwnerHand,
        access: PayerAccess::ControlledBattlefield,
        source_relation: SourceRelation::Another,
        count: 1,
        predicate: Some(predicate),
    }) = &activation.cost.selected_cost
    else {
        return false;
    };
    let expected_predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::Any,
        types_all: vec![CardType::Creature],
        combat_state: Some(CombatStateFilter::UnblockedAttacking),
        ..ObjectPredicate::default()
    };
    predicate == &expected_predicate
}

#[test]
fn exact_keyword_results_distinguish_manifest_doubling_suspect_and_regeneration() {
    use np_card_program::artifacts::instruction::{
        EventPlusOneCounterAmount, ReanimateCreatureRider,
    };
    let actual = |label: &str, op| {
        let host = AbilityDefinition {
            id: "fixture:result".into(), kind: AbilityKind::Spell, targets: vec![],
            instructions: vec![op], costs: None, modes: vec![], mode_count: None,
            min_modes: None, max_modes: None, allow_repeat_modes: false, target_groups: vec![],
        };
        let mut compiled = BTreeSet::new();
        reconcile_verified_op_keywords(&BTreeSet::from([label.into()]), &[host], &mut compiled, |_| false);
        compiled.contains(label)
    };
    assert!(actual("manifest", Operation::ManifestForTargetController { dread: false }));
    assert!(!actual("manifest", Operation::ManifestForTargetController { dread: true }));
    assert!(actual("double", Operation::AddEventPlusOneCounters {
        amount: EventPlusOneCounterAmount::ExistingOnAttachedAttacker,
    }));
    assert!(!actual("double", Operation::AddEventPlusOneCounters {
        amount: EventPlusOneCounterAmount::CombatDamage,
    }));
    assert!(actual("suspect", Operation::ReanimateOwnCreatureWithRider {
        rider: ReanimateCreatureRider::Suspect,
    }));
    assert!(!actual("suspect", Operation::ClearSuspected { predicate: None }));
    assert!(actual("regenerate", Operation::RegenerateControlledCreatures));
    assert!(!actual("regenerate", Operation::Destroy { target: 0 }));
}

fn is_attached_transform_prohibition(ability: &AbilityDefinition) -> bool {
    use np_card_program::artifacts::{ObjectPredicate, RecipientBinding};
    use np_card_program::combat_spec::declaration::DeclarationRestriction;
    use np_game_types::object::Zone;
    let expected = ObjectPredicate {
        zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], ..Default::default()
    };
    matches!(&ability.kind, AbilityKind::QualifiedContinuous { modifier }
        if modifier.condition.is_none()
            && matches!(&modifier.base.recipients, RecipientBinding::AttachedObject { predicate }
                if predicate == &expected)
            && modifier.declaration_rules == [
                DeclarationRestriction::CantAttackOrBlock, DeclarationRestriction::CantTransform,
            ])
}

fn exert_mana_keyword(activation: &np_card_program::artifacts::ActivationSpec) -> bool {
    use np_card_program::artifacts::activation_requirements::ManaAftermath;
    activation.requirements.mana_aftermath == Some(ManaAftermath::ExertSource)
        && activation.validate_for_version(None, 6).is_ok()
}

/// Reconcile mechanic keywords strictly corroborated by the exact lowered `Operation`
/// or `ActivationUseLimit::ExhaustOnce` on the card (zero false positives).
pub fn reconcile_verified_op_keywords(
    expected_keywords: &BTreeSet<String>,
    abilities: &[AbilityDefinition],
    actual_keywords: &mut BTreeSet<String>,
    enlist_has_compiled_pair: fn(&[AbilityDefinition]) -> bool,
) {
    use np_card_program::artifacts::activation_requirements::ActivationUseLimit;
    use np_card_program::artifacts::quantity::{AmountExpr, QueryDomain, QueryReduction};

    if expected_keywords.contains("exhaust")
        && abilities.iter().any(|a| {
            matches!(
                &a.kind,
                AbilityKind::Activated { activation }
                    if activation.requirements.limit == Some(ActivationUseLimit::ExhaustOnce)
                        || activation
                            .requirements
                            .extra_limits
                            .contains(&ActivationUseLimit::ExhaustOnce)
            )
        })
    {
        actual_keywords.insert("exhaust".to_string());
    }
    if expected_keywords.contains("detain")
        && abilities
            .iter()
            .any(|a| ability_contains_op(a, &|op| matches!(op, Operation::Detain { .. })))
    {
        actual_keywords.insert("detain".to_string());
    }
    if expected_keywords.contains("goad")
        && abilities.iter().any(|a| {
            matches!(a.kind, AbilityKind::AttachedGoad { .. })
                || ability_contains_op(a, &|op| {
                    matches!(
                        op,
                        Operation::Goad { .. } | Operation::GoadCreatures { .. }
                            | Operation::ScheduleExtraCombat {
                                plan: np_card_program::artifacts::instruction::ExtraCombatPlan {
                                    rider: np_card_program::artifacts::instruction::ExtraCombatRider::GoadAttackingCreatures,
                                    ..
                                },
                            }
                    )
                })
        })
    {
        actual_keywords.insert("goad".to_string());
    }
    // Manifest dread needs a face-down arrival and the paid face-up
    // special action. A top-two selection alone proves neither.
    // Attaching the source after the selection does not establish either proof.
    if expected_keywords.contains("manifest")
        && abilities
            .iter()
            .any(|ability| ability_contains_op(ability, &|op| matches!(
                op,
                Operation::ManifestTop
                    | Operation::ManifestTopWithCounters { .. }
                    | Operation::ManifestTopTwo
                    | Operation::ManifestHand
                    | Operation::ManifestTopAttachSourceAsAura
                    | Operation::ManifestForTargetController { dread: false }
            )))
    {
        actual_keywords.insert("manifest".to_string());
    }
    if expected_keywords.contains("cloak") && abilities.iter().any(|ab| ability_contains_op(ab,
        &|op| matches!(op,Operation::CloakTop | Operation::CloakTopFiveChooseTwo)))
    {
        actual_keywords.insert("cloak".into());
    }
    if expected_keywords.contains("suspect")
        && abilities.iter().any(|a| {
            ability_contains_op(a, &|op| {
                matches!(
                    op,
                    Operation::Suspect { .. }
                        | Operation::SuspectSource
                        | Operation::SuspectSourceAttachment
                        | Operation::ReanimateOwnCreatureWithRider {
                            rider: np_card_program::artifacts::instruction::ReanimateCreatureRider::Suspect,
                        }
                )
            })
        })
    {
        actual_keywords.insert("suspect".to_string());
    }
    if expected_keywords.contains("fight")
        && abilities.iter().any(|a| {
            ability_contains_op(a, &|op| {
                matches!(
                    op,
                    Operation::CreaturePowerDamageBy {
                        mode: np_card_program::combat_spec::creature_damage::CreatureDamageMode::Fight,
                        ..
                    }
                )
            })
        })
    {
        actual_keywords.insert("fight".to_string());
    }
    if expected_keywords.contains("backup")
        && abilities.iter().any(|a| {
            matches!(a.kind, AbilityKind::Triggered { .. })
                && ability_contains_op(a, &|op| matches!(op, Operation::AddCounters { kind: CounterKind::PlusOnePlusOne, .. }))
                && ability_contains_op(a, &|op| matches!(op, Operation::ModifyTarget { .. }))
        })
    {
        actual_keywords.insert("backup".to_string());
    }
    if expected_keywords.contains("double")
        && abilities.iter().any(|a| {
            ability_contains_op(a, &|op| {
                matches!(
                    op,
                    Operation::AddSourceCountersAmount {
                        kind,
                        amount: AmountExpr::PublicQuery { quantity, .. },
                    } if matches!(&quantity.domain, QueryDomain::SourceCounter { counter } if counter == kind)
                        && quantity.reduction == QueryReduction::Count
                ) || matches!(
                    op,
                    Operation::MultiplyStats { factor: 2, .. }
                        | Operation::DoubleCountersOnTargets { .. }
                        | Operation::AddEventPlusOneCounters {
                            amount: np_card_program::artifacts::instruction::EventPlusOneCounterAmount::ExistingOnAttachedAttacker,
                        }
                        | Operation::SetLifeTotal {
                            value: np_card_program::artifacts::instruction::SetLifeTotalValue::TwiceCurrent,
                            ..
                        }
                )
            })
        })
    {
        actual_keywords.insert("double".to_string());
    }
    if expected_keywords.contains("partner with")
        && abilities
            .iter()
            .any(|a| ability_contains_op(a, &|op| matches!(op, Operation::SearchTargetNamedLibrary { .. })))
    {
        actual_keywords.insert("partner with".to_string());
        if expected_keywords.contains("partner") {
            actual_keywords.insert("partner".to_string());
        }
    }
    // Attachment-departure reanimation still returns UnsupportedCapability
    // at execution. Its transformed flag alone cannot attest the keyword.
    if expected_keywords.contains("transform")
        && abilities.iter().any(|a| {
            is_attached_transform_prohibition(a) || ability_contains_op(a, &|op| {
                matches!(
                    op,
                    Operation::Transform { .. }
                        | Operation::ReturnLinkedExiled {
                            transformed: true,
                            ..
                        }
                )
            })
        })
    {
        actual_keywords.insert("transform".to_string());
    }
    if expected_keywords.contains("connive")
        && abilities
            .iter()
            .any(|a| ability_contains_op(a, &|op| matches!(op, Operation::Connive { .. })))
    {
        actual_keywords.insert("connive".to_string());
    }
    if expected_keywords.contains("mill") && abilities.iter().any(|ab| matches!(
        &ab.kind, AbilityKind::Activated { activation }
            if activation.requirements.source_payment == Some(
                np_card_program::artifacts::activation_requirements::ActivationSourcePayment::MillOne)
    )) {
        actual_keywords.insert("mill".into());
    }
    if expected_keywords.contains("mill")
        && abilities.iter().any(|a| {
            ability_contains_op(a, &|op| {
                matches!(
                    op,
                    Operation::Library {
                        instruction: LibraryInstruction::Mill { count, .. }
                            | LibraryInstruction::MillAndFollowup { count, .. },
                    } if *count > 0
                ) || matches!(
                    op,
                    Operation::Library {
                        instruction: LibraryInstruction::MillAmount { .. }
                            | LibraryInstruction::MillAmountAndFollowup { .. },
                    }
                )
            })
        })
    {
        actual_keywords.insert("mill".to_string());
    }
    if expected_keywords.contains("regenerate")
        && abilities.iter().any(|a| {
            ability_contains_op(a, &|op| {
                matches!(
                    op,
                    Operation::Regenerate { .. }
                        | Operation::RegenerateSource
                        | Operation::RegenerateSourceAttachment { .. }
                        | Operation::RegenerateControlledCreatures
                )
            })
        })
    {
        actual_keywords.insert("regenerate".to_string());
    }
    if expected_keywords.contains("earthbend")
        && abilities
            .iter()
            .any(|a| ability_contains_op(a, &|op| matches!(op, Operation::Earthbend { .. })))
    {
        actual_keywords.insert("earthbend".to_string());
    }
    for (label, access) in [
        ("ninjutsu", ActivationAccess::HandOwner),
        ("commander ninjutsu", ActivationAccess::HandOrCommandOwner),
    ] {
        if expected_keywords.contains(label) && abilities.iter().any(|a| {
            matches!(&a.kind, AbilityKind::Activated { activation }
                if is_ninjutsu_keyword_activation(activation, access))
                && a.instructions == [Operation::NinjutsuEntry]
                && a.targets.is_empty() && a.target_groups.is_empty() && a.modes.is_empty()
        }) {
            actual_keywords.insert(label.to_string());
        }
    }
    if expected_keywords.contains("station") && abilities.iter().any(is_station_ability) {
        actual_keywords.insert("station".to_string());
        for ability in abilities {
            let AbilityKind::QualifiedContinuous { modifier } = &ability.kind else { continue };
            let Some(station) = &modifier.station_symbols else { continue };
            for keyword in station.symbols.iter().flat_map(|symbol| &symbol.keywords) {
                let label = keyword.label().to_ascii_lowercase();
                if expected_keywords.contains(&label) {
                    actual_keywords.insert(label);
                }
            }
        }
    }
    // Venture still lacks complete room admission. Discover has an immediate
    // child-cast route on the exact terminal parent accepted by native admission.
    if expected_keywords.contains("discover")
        && abilities.iter().any(|ability| ability.instructions.len().checked_sub(1)
            .is_some_and(|index| ability.is_terminal_discover(index)))
    {
        actual_keywords.insert("discover".to_owned());
    }
    if expected_keywords.contains("waterbend")
        && abilities.iter().any(|ability| matches!(
            &ability.kind, AbilityKind::Activated { activation }
                if activation.requirements.waterbend.is_some()
        ))
    {
        actual_keywords.insert("waterbend".to_owned());
    }
    if expected_keywords.contains("enlist") && enlist_has_compiled_pair(abilities) {
        actual_keywords.insert("enlist".to_owned());
    }
    if expected_keywords.contains("exert")
        && (has_paired_exert_as_attacks(abilities)
            || abilities.iter().any(|ability| matches!(
                &ability.kind,
                AbilityKind::Activated { activation }
                    if activation.requirements.source_payment == Some(
                        np_card_program::artifacts::activation_requirements::ActivationSourcePayment::Exert
                    ) || exert_mana_keyword(activation)
            )))
    {
        actual_keywords.insert("exert".to_string());
    }
    if expected_keywords.contains("transmute") && abilities.iter().any(is_transmute_ability) {
        actual_keywords.insert("transmute".to_string());
    }
    if expected_keywords.contains("ingest") && abilities.iter().any(is_ingest_ability) {
        actual_keywords.insert("ingest".to_string());
    }
    if expected_keywords.contains("afflict") && abilities.iter().any(is_afflict_ability) {
        actual_keywords.insert("afflict".to_string());
    }
}

/// Unified Phase 6 keyword closure entry point for `lowering/mod.rs`.
pub fn reconcile_phase6_keywords(
    expected_keywords: &BTreeSet<String>,
    oracle_text: &str,
    is_spell_form: bool,
    abilities: &[AbilityDefinition],
    derivatives: &[TokenDefinition],
    actual_keywords: &mut BTreeSet<String>,
    enlist_has_compiled_pair: fn(&[AbilityDefinition]) -> bool,
) {
    reconcile_phase6_ability_words(
        expected_keywords,
        oracle_text,
        is_spell_form,
        abilities,
        actual_keywords,
    );
    reconcile_amass_populate_keywords(expected_keywords, abilities, actual_keywords);
    reconcile_fabricate_keyword(expected_keywords, abilities, derivatives, actual_keywords);
    reconcile_endure_keyword(expected_keywords, abilities, derivatives, actual_keywords);
    // `paradigm` remains strictly fail-closed here: `lowering/mod.rs` only lowers
    // `destination: "exile"` to `Operation::MoveSourceToOwnerZone { destination: Zone::Exile, position: None }`
    // (shared with non-paradigm self-exile spells) and does not yet lower
    // `casting.lifecycle.paradigm.v1` / `first-resolution-recurring-copy-v1` into
    // compiled recurring-copy IR in `AbilityDefinition` / `Operation`.
    reconcile_outlast_keyword(expected_keywords, oracle_text, abilities, actual_keywords);
    reconcile_typecycling_keywords(expected_keywords, oracle_text, abilities, actual_keywords);
    reconcile_unearth_keyword(expected_keywords, abilities, actual_keywords);
    reconcile_embalm_eternalize_keywords(expected_keywords, abilities, actual_keywords);
    reconcile_verified_op_keywords(expected_keywords, abilities, actual_keywords, enlist_has_compiled_pair);
    reconcile_equipment_manifest_keywords(expected_keywords, oracle_text, abilities, actual_keywords);
    reconcile_controller_turn_jump(expected_keywords, oracle_text, abilities, actual_keywords);
}

fn reconcile_equipment_manifest_keywords(
    expected: &BTreeSet<String>, oracle_text: &str, abilities: &[AbilityDefinition], actual: &mut BTreeSet<String>,
) {
    use np_card_program::artifacts::TriggerEvent;
    const CLAUSE: &str = "When this Equipment enters, manifest dread, then attach this Equipment to that creature.";
    if expected.contains("manifest dread")
        && oracle_text.lines().any(|line| line == CLAUSE || line.strip_prefix(CLAUSE)
            .is_some_and(|suffix| suffix.starts_with(" (Look at the top two cards of your library.")))
        && abilities.iter().any(|ability|
            matches!(ability.kind, AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield })
                && ability.targets.is_empty() && ability.target_groups.is_empty()
                && !ability.has_mode_shape() && ability.costs.is_none()
                && ability.instructions == [Operation::ManifestDreadAttachSource])
    {
        actual.insert("manifest dread".into());
        if expected.contains("manifest") {
            actual.insert("manifest".into());
        }
    }
}

#[test]
fn attached_manifest_and_jump_keyword_reconciliation_require_executable_source_shapes() {
    use serde_json::{from_value, json};
    use np_card_program::artifacts::TriggerEvent;

    let mut ability: AbilityDefinition = from_value(json!({
        "id": "fixture:trigger", "kind": {"kind": "spell"}, "targets": [], "instructions": []
    })).unwrap();
    let expected = BTreeSet::from(["manifest".into(), "manifest dread".into()]);
    let oracle = "When this Equipment enters, manifest dread, then attach this Equipment to that creature.";
    ability.instructions = vec![Operation::ManifestDreadAttachSource];
    let mut actual = BTreeSet::new();
    reconcile_equipment_manifest_keywords(&expected, oracle, &[ability.clone()], &mut actual);
    assert!(actual.is_empty());
    ability.kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
    reconcile_equipment_manifest_keywords(&expected, oracle, &[ability.clone()], &mut actual);
    assert_eq!(actual, expected);

    let expected = BTreeSet::from(["jump".into()]);
    let oracle = "Jump — During your turn, This Creature has flying.";
    let modifier = from_value(json!({
        "base": {
            "recipients": {"kind": "source_object", "predicate": {"zones": ["battlefield"]}},
            "modifier": {"power": 0, "toughness": 0, "keywords": ["flying"]}
        },
        "condition": {"kind": "controller_turn"}
    })).unwrap();
    ability.instructions.clear();
    ability.kind = AbilityKind::QualifiedContinuous { modifier };
    actual.clear();
    reconcile_controller_turn_jump(&expected, oracle, &[ability.clone()], &mut actual);
    assert_eq!(actual, expected);
    let AbilityKind::QualifiedContinuous { modifier } = &mut ability.kind else { unreachable!() };
    modifier.condition = None;
    actual.clear();
    reconcile_controller_turn_jump(&expected, oracle, &[ability], &mut actual);
    assert!(actual.is_empty());
}

fn reconcile_controller_turn_jump(
    expected: &BTreeSet<String>, oracle_text: &str, abilities: &[AbilityDefinition], actual: &mut BTreeSet<String>,
) {
    use np_card_program::artifacts::{Keyword, RecipientBinding};
    use np_card_program::artifacts::quantity::PublicCondition;
    if expected.contains("jump")
        && oracle_text.lines().any(|line| line.starts_with("Jump — During your turn, ")
            && line.ends_with(" has flying."))
        && abilities.iter().any(|ability| matches!(&ability.kind, AbilityKind::QualifiedContinuous { modifier }
            if modifier.condition == Some(PublicCondition::ControllerTurn)
                && matches!(modifier.base.recipients, RecipientBinding::SourceObject { .. })
                && modifier.base.modifier == (np_card_program::layer_spec::Modifier {
                    keywords: vec![Keyword::Flying], ..Default::default()
                })))
    {
        actual.insert("jump".into());
    }
}

/// Reconcile CR 702.128a `embalm` and CR 702.129a `eternalize` strictly from a
/// lowered sorcery-speed own-graveyard `exile_source` activation emitting
/// `Operation::CreateTokenCopy { origin: CopySpecOrigin::Source, copy_exception: Some(..), .. }`
/// with `remove_mana_cost: true`, Zombie subtype, and the exact keyword color
/// (White for embalm; Black 4/4 for eternalize).
pub fn reconcile_embalm_eternalize_keywords(
    expected_keywords: &BTreeSet<String>,
    abilities: &[AbilityDefinition],
    actual_keywords: &mut BTreeSet<String>,
) {
    use np_card_program::artifacts::instruction::CopySpecOrigin;

    let want_embalm = expected_keywords.contains("embalm");
    let want_eternalize = expected_keywords.contains("eternalize");
    if !want_embalm && !want_eternalize {
        return;
    }

    for ability in abilities {
        let AbilityKind::Activated { activation } = &ability.kind else {
            continue;
        };
        if !matches!(
            activation.access,
            ActivationAccess::OwnGraveyard | ActivationAccess::GraveyardOwner
        ) || activation.timing != ActivationTiming::Sorcery
            || !activation.cost.exile_source
        {
            continue;
        }
        let has_zombie_source_copy = |is_eternalize: bool| {
            ability_contains_op(ability, &|op| {
                let Operation::CreateTokenCopy {
                    origin: CopySpecOrigin::Source,
                    copy_exception: Some(exc),
                    ..
                } = op
                else {
                    return false;
                };
                if !exc.remove_mana_cost {
                    return false;
                }
                let has_zombie = exc
                    .add_subtypes
                    .iter()
                    .any(|s| s.eq_ignore_ascii_case("zombie"));
                if !has_zombie {
                    return false;
                }
                if is_eternalize {
                    exc.set_colors.as_deref() == Some(&[ManaColor::Black])
                        && exc.power == Some(4)
                        && exc.toughness == Some(4)
                } else {
                    exc.set_colors.as_deref() == Some(&[ManaColor::White])
                        && exc.power.is_none()
                        && exc.toughness.is_none()
                }
            })
        };
        if want_embalm && has_zombie_source_copy(false) {
            actual_keywords.insert("embalm".to_string());
        }
        if want_eternalize && has_zombie_source_copy(true) {
            actual_keywords.insert("eternalize".to_string());
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    #[derive(Clone, Copy)]
    struct DeathReturnKeywordSpec { entry_counter: CounterKind }
    impl DeathReturnKeywordSpec {
        const PERSIST: Self = Self { entry_counter: CounterKind::MinusOneMinusOne };
        const UNDYING: Self = Self { entry_counter: CounterKind::PlusOnePlusOne };
    }
    fn build_death_return_trigger_event(spec: DeathReturnKeywordSpec) -> np_card_program::artifacts::trigger::TriggerEvent {
        use np_card_program::artifacts::object_predicate::ObjectPredicate;
        use np_card_program::artifacts::trigger::TriggerEvent;
        use np_card_program::event_spec::{Cardinality, InterveningCondition, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
        TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::PutIntoGraveyard,
                subject: SubjectRelation::Source,
                predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..ObjectPredicate::default() },
                token: None, mana_value_at_most: None, equipped: None,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::SourceCounterAbsent { counter: spec.entry_counter.name().to_string() }),
        })
    }
    use np_card_program::artifacts::ManaCost;
    use np_card_program::artifacts::quantity::AmountExpr;
    use np_game_types::object::Zone;
    use serde_json::json;

    const COVERAGE_FRAGMENT: &str = "current_ability_fragment_required";

    fn make_ctx_data(event: &str, zone: &str, effects: Vec<Value>) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: "w8-s01:ab1".to_string(),
            ability_id: "w8-s01:ab1".to_string(),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: None,
            trust_level: "trusted".to_string(),
            coverage: vec![
                "generated_oracle_ir".to_string(),
                COVERAGE_FRAGMENT.to_string(),
            ],
            effects,
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "w8-s01".to_string(),
            name: "Test S01 Card".to_string(),
            layout: "normal".to_string(),
            type_line: "Creature — Test".to_string(),
            mana_cost: Some("{2}{B}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "w8-s01".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                type_line: record.type_line.clone(),
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    fn as_map(v: &Value) -> &Map<String, Value> {
        v.as_object().expect("test payload must be object")
    }


    #[test]
    fn decayed_static_and_renew_specs_validate_and_fail_closed() {
        let handler = json!({
            "event": "continuous",
            "fragment": {
                "kind": "combat_keyword_trigger",
                "value": { "amount": 1, "kind": "decayed", "schema_version": 1 },
            },
            "handler_id": "ability.trigger.decayed.v1",
            "schema_version": 1,
        });
        assert_eq!(
            parse_decayed_static_handler(&handler).unwrap(),
            DecayedStaticSpec::DEFAULT
        );

        let renew = json!({
            "op": "place_counters_on_targets",
            "amount": 1,
            "announced_target_count": true,
            "cards": "$targets",
            "counter": "decayed",
            "maximum_targets": { "kind": "selected_target_count", "schema_version": 1 },
            "schema_version": 2,
            "source": "$source",
        });
        let (rec, prog) = make_ctx_data("activate", "graveyard", vec![renew.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(parse_decayed_counter_renew_spec(&ctx, as_map(&renew)).is_ok());
        let (spec, counter) = lower_decayed_counter_renew_spec(&ctx, as_map(&renew)).unwrap();
        assert_eq!(spec.counter, "decayed");
        assert_eq!(counter, CounterKind::Decayed);

        // Strictly v6-gated: schema version 5 must be rejected.
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(lower_decayed_counter_renew_spec(&ctx_v5, as_map(&renew)).is_err());
    }


    #[test]
    fn phase6_ability_words_and_actions_reconcile_strictly() {
        let triggered = AbilityDefinition {
            id: "ab1".to_string(),
            kind: AbilityKind::Triggered {
                event: build_death_return_trigger_event(DeathReturnKeywordSpec::PERSIST),
            },
            targets: Vec::new(),
            instructions: vec![Operation::Amass {
                amount: AmountExpr::Fixed(2),
                subtype: "Zombie".to_string(),
            }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let expected: BTreeSet<String> = ["heroic", "rally", "lieutenant", "amass", "populate"]
            .into_iter()
            .map(String::from)
            .collect();
        let mut actual = BTreeSet::new();
        let oracle = "Heroic — Whenever you cast a spell that targets this creature, amass Zombies 2.\nRally — Whenever an Ally enters.\nLieutenant — As long as you control your commander, this creature gets +2/+2.";
        reconcile_phase6_keywords(
            &expected,
            oracle,
            false,
            &[triggered],
            &[],
            &mut actual,
            |_| false,
        );
        assert!(actual.contains("heroic"));
        assert!(actual.contains("rally"));
        assert!(actual.contains("lieutenant"));
        assert!(actual.contains("amass"));
        assert!(!actual.contains("populate"));

        // Populate matches only when Operation::Populate is present.
        let spell = AbilityDefinition {
            id: "spell:front".to_string(),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: vec![Operation::Populate],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let mut actual_pop = BTreeSet::new();
        reconcile_amass_populate_keywords(&expected, &[spell], &mut actual_pop);
        assert!(actual_pop.contains("populate"));
        assert!(!actual_pop.contains("amass"));
    }


    #[test]
    fn phase6_fabricate_outlast_and_typecycling_reconcile_strictly() {
        let servo_id = "token:v4:servo".to_string();
        let servo = TokenDefinition {
            id: servo_id.clone(),
            parent_card: "card".to_string(),
            parent_ability: "ab".to_string(),
            instruction_path: None,
            definition_sha256: "0".repeat(64),
            name: "Servo".to_string(),
            card_types: vec![CardType::Artifact, CardType::Creature],
            legendary: false,
            subtypes: vec!["Servo".to_string()],
            colors: Vec::new(),
            power: Some(1),
            toughness: Some(1),
            keywords: Vec::new(),
            abilities: Vec::new(),
        };
        let fab_ab = AbilityDefinition {
            id: "fab".to_string(),
            kind: AbilityKind::Triggered {
                event: build_death_return_trigger_event(DeathReturnKeywordSpec::UNDYING),
            },
            targets: Vec::new(),
            instructions: vec![Operation::ChooseOption {
                player: RecipientRef::Controller,
                options: vec![
                    vec![Operation::AddSourceCounters {
                        kind: CounterKind::PlusOnePlusOne,
                        count: 1,
                    }],
                    vec![Operation::CreateToken {
                        token: servo_id,
                        count: 1,
                        recipient: None,
                        tapped: false,
                        attacking: false,
                        cleanup: None,
                    }],
                ],
                target: None,
            }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let exp_fab: BTreeSet<String> = ["fabricate".to_string()].into_iter().collect();
        let mut act_fab = BTreeSet::new();
        reconcile_fabricate_keyword(&exp_fab, &[fab_ab.clone()], &[servo], &mut act_fab);
        assert!(act_fab.contains("fabricate"));
        // Missing Servo derivative fails closed.
        let mut act_fab_fail = BTreeSet::new();
        reconcile_fabricate_keyword(&exp_fab, &[fab_ab], &[], &mut act_fab_fail);
        assert!(!act_fab_fail.contains("fabricate"));

        // Outlast positive + non-sorcery reject.
        use np_card_program::artifacts::{
            ActivationCost, ActivationRequirements, ActivationResult, ActivationSpec,
        };
        let outlast_ab = AbilityDefinition {
            id: "outlast".to_string(),
            kind: AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Sorcery,
                    cost: ActivationCost {
                        mana: ManaCost {
                            generic: 1,
                            colored: [0; 6],
                        },
                        tap_source: true,
                        untap_source: false,
                        sacrifice_source: false,
                        exile_source: false,
                        discard_source: false,
                        life_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                        energy_payment: 0,
                        selected_cost: None,
                        station: None,
                    },
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: ActivationRequirements::default(),
                },
            },
            targets: Vec::new(),
            instructions: vec![Operation::AddSourceCounters {
                kind: CounterKind::PlusOnePlusOne,
                count: 1,
            }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let exp_out: BTreeSet<String> = ["outlast".to_string()].into_iter().collect();
        let mut act_out = BTreeSet::new();
        reconcile_outlast_keyword(
            &exp_out,
            "Outlast {1} ({1}, {T}: Put a +1/+1 counter on this creature. Outlast only as a sorcery.)",
            &[outlast_ab],
            &mut act_out,
        );
        assert!(act_out.contains("outlast"));

        // Typecycling positive for basic landcycling + umbrella tags.
        use np_card_program::artifacts::BasicLandDestination;
        let tc_ab = AbilityDefinition {
            id: "tc".to_string(),
            kind: AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::CyclingHand,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: ManaCost {
                            generic: 2,
                            colored: [0; 6],
                        },
                        tap_source: false,
                        untap_source: false,
                        sacrifice_source: false,
                        exile_source: false,
                        discard_source: false,
                        life_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                        energy_payment: 0,
                        selected_cost: None,
                        station: None,
                    },
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: ActivationRequirements::default(),
                },
            },
            targets: Vec::new(),
            instructions: vec![Operation::Library {
                instruction: LibraryInstruction::SearchBasicLand {
                    destination: BasicLandDestination::HandRevealed,
                },
            }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let exp_tc: BTreeSet<String> = ["basic landcycling", "landcycling", "typecycling"]
            .into_iter()
            .map(String::from)
            .collect();
        let mut act_tc = BTreeSet::new();
        reconcile_typecycling_keywords(
            &exp_tc,
            "Basic landcycling {2}",
            &[tc_ab],
            &mut act_tc,
        );
        assert_eq!(act_tc, exp_tc);
    }


    #[test]
    fn phase6_endure_reconciles_strictly_and_paradigm_stays_fail_closed() {
        let spirit = TokenDefinition {
            id: "token:v4:endure-spirit".to_string(),
            parent_card: "card-1".to_string(),
            parent_ability: "card-1:trigger:front:n1".to_string(),
            instruction_path: None,
            definition_sha256: "0".repeat(64),
            name: "Spirit".to_string(),
            card_types: vec![CardType::Creature],
            legendary: false,
            subtypes: vec!["Spirit".to_string()],
            colors: vec![ManaColor::White],
            power: Some(2),
            toughness: Some(2),
            keywords: Vec::new(),
            abilities: Vec::new(),
        };
        let endure_ab = AbilityDefinition {
            id: "endure".to_string(),
            kind: AbilityKind::Triggered {
                event: build_death_return_trigger_event(DeathReturnKeywordSpec::UNDYING),
            },
            targets: Vec::new(),
            instructions: vec![Operation::ChooseOption {
                player: RecipientRef::Controller,
                options: vec![
                    vec![Operation::AddSourceCounters {
                        kind: CounterKind::PlusOnePlusOne,
                        count: 2,
                    }],
                    vec![Operation::CreateToken {
                        token: spirit.id.clone(),
                        count: 1,
                        recipient: None,
                        tapped: false,
                        attacking: false,
                        cleanup: None,
                    }],
                ],
                target: None,
            }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let exp_endure: BTreeSet<String> = ["endure".to_string()].into_iter().collect();

        // Exact N/N white Spirit derivative + +N counter branch passes.
        let mut act_ok = BTreeSet::new();
        reconcile_endure_keyword(&exp_endure, &[endure_ab.clone()], &[spirit.clone()], &mut act_ok);
        assert!(act_ok.contains("endure"));

        // Missing derivative fails closed.
        let mut act_missing = BTreeSet::new();
        reconcile_endure_keyword(&exp_endure, &[endure_ab.clone()], &[], &mut act_missing);
        assert!(!act_missing.contains("endure"));

        // Wrong Spirit P/T fails closed.
        let mut wrong_pt = spirit.clone();
        wrong_pt.power = Some(1);
        wrong_pt.toughness = Some(1);
        let mut act_wrong_pt = BTreeSet::new();
        reconcile_endure_keyword(&exp_endure, &[endure_ab.clone()], &[wrong_pt], &mut act_wrong_pt);
        assert!(!act_wrong_pt.contains("endure"));

        // Wrong Spirit color fails closed.
        let mut wrong_color = spirit;
        wrong_color.colors = Vec::new();
        let mut act_wrong_color = BTreeSet::new();
        reconcile_endure_keyword(&exp_endure, &[endure_ab], &[wrong_color], &mut act_wrong_color);
        assert!(!act_wrong_color.contains("endure"));

        // Paradigm MUST NOT reconcile from bare self-exile + oracle text.
        let exile_spell = AbilityDefinition {
            id: "card-p:spell:front".to_string(),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: vec![Operation::MoveSourceToOwnerZone {
                destination: Zone::Exile,
                position: None,
            }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let exp_paradigm: BTreeSet<String> = ["paradigm".to_string()].into_iter().collect();
        let mut act_paradigm = BTreeSet::new();
        reconcile_phase6_keywords(
            &exp_paradigm,
            "Paradigm (Then exile this spell.)",
            true,
            &[exile_spell],
            &[],
            &mut act_paradigm,
            |_| false,
        );
        assert!(!act_paradigm.contains("paradigm"));
    }


    #[test]
    fn verified_op_keywords_reconcile_suspect_mill_amount_and_fight() {
        use np_card_program::artifacts::MillPlayer;
        use np_card_program::artifacts::instruction::PowerDamageParticipantRef;
        use np_card_program::combat_spec::creature_damage::CreatureDamageMode;

        let make_ab = |id: &str, op: Operation| AbilityDefinition {
            id: id.to_string(),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: vec![op],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };

        let expected: BTreeSet<String> = ["suspect", "mill", "fight"]
            .into_iter()
            .map(String::from)
            .collect();

        // SuspectSource & SuspectSourceAttachment reconcile `suspect`.
        for (id, op) in [
            ("s1", Operation::SuspectSource),
            ("s2", Operation::SuspectSourceAttachment),
        ] {
            let mut actual = BTreeSet::new();
            reconcile_verified_op_keywords(&expected, &[make_ab(id, op)], &mut actual, |_| false);
            assert!(actual.contains("suspect"));
        }

        // MillAmount reconciles `mill`.
        let mut actual_mill = BTreeSet::new();
        reconcile_verified_op_keywords(
            &expected,
            &[make_ab(
                "m1",
                Operation::Library {
                    instruction: LibraryInstruction::MillAmount {
                        amount: AmountExpr::Fixed(3),
                        player: MillPlayer::Controller,
                    },
                },
            )],
            &mut actual_mill,
            |_| false,
        );
        assert!(actual_mill.contains("mill"));

        // CreaturePowerDamageBy::Fight reconciles `fight`; OneSided fails closed.
        let mut actual_fight = BTreeSet::new();
        reconcile_verified_op_keywords(
            &expected,
            &[make_ab(
                "f1",
                Operation::CreaturePowerDamageBy {
                    source: PowerDamageParticipantRef::Source,
                    recipient: PowerDamageParticipantRef::Target { slot: 0 },
                    mode: CreatureDamageMode::Fight,
                },
            )],
            &mut actual_fight,
            |_| false,
        );
        assert!(actual_fight.contains("fight"));

        let mut actual_one_sided = BTreeSet::new();
        reconcile_verified_op_keywords(
            &expected,
            &[make_ab(
                "f2",
                Operation::CreaturePowerDamageBy {
                    source: PowerDamageParticipantRef::Source,
                    recipient: PowerDamageParticipantRef::Target { slot: 0 },
                    mode: CreatureDamageMode::OneSided,
                },
            )],
            &mut actual_one_sided,
            |_| false,
        );
        assert!(!actual_one_sided.contains("fight"));
    }

    #[test]
    fn verified_op_keywords_reconcile_earthbend_and_ninjutsu_fail_closed() {
        use np_card_program::artifacts::selected_cost::{
            PayerAccess, SelectedCost, SelectedOperation, SourceRelation,
        };
        use np_card_program::artifacts::{
            ActivationCost, ActivationRequirements, ActivationResult, ActivationSpec,
            CombatStateFilter, ControllerRelation, ModeDefinition, ModeId, ObjectPredicate,
        };

        let make_spell = |id: &str, op: Operation| AbilityDefinition {
            id: id.to_string(),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: vec![op],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };

        let exp_eb: BTreeSet<String> = ["earthbend".to_string()].into_iter().collect();

        // Direct Operation::Earthbend reconciles `earthbend`.
        let mut act_eb = BTreeSet::new();
        reconcile_verified_op_keywords(
            &exp_eb,
            &[make_spell(
                "eb1",
                Operation::Earthbend {
                    target: 0,
                    amount: AmountExpr::Fixed(2),
                },
            )],
            &mut act_eb,
            |_| false,
        );
        assert!(act_eb.contains("earthbend"));

        // Modal branch containing Operation::Earthbend also reconciles `earthbend`.
        let modal_eb = AbilityDefinition {
            id: "eb_modal".to_string(),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: vec![
                ModeDefinition {
                    id: ModeId(0),
                    targets: Vec::new(),
                    instructions: vec![Operation::Draw { amount: 1 }],
                    target_groups: Vec::new(),
                    distinct_this_turn: false,
                },
                ModeDefinition {
                    id: ModeId(1),
                    targets: Vec::new(),
                    instructions: vec![Operation::Earthbend {
                        target: 0,
                        amount: AmountExpr::Fixed(3),
                    }],
                    target_groups: Vec::new(),
                    distinct_this_turn: false,
                },
            ],
            mode_count: Some(1),
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let mut act_eb_modal = BTreeSet::new();
        reconcile_verified_op_keywords(&exp_eb, &[modal_eb], &mut act_eb_modal, |_| false);
        assert!(act_eb_modal.contains("earthbend"));

        // Unrelated instruction fails closed for `earthbend`.
        let mut act_eb_fail = BTreeSet::new();
        reconcile_verified_op_keywords(
            &exp_eb,
            &[make_spell("eb_bad", Operation::Draw { amount: 1 })],
            &mut act_eb_fail,
            |_| false,
        );
        assert!(!act_eb_fail.contains("earthbend"));

        // Unrequested `earthbend` is not inserted.
        let mut act_eb_unreq = BTreeSet::new();
        reconcile_verified_op_keywords(
            &BTreeSet::new(),
            &[make_spell(
                "eb_unreq",
                Operation::Earthbend {
                    target: 0,
                    amount: AmountExpr::Fixed(2),
                },
            )],
            &mut act_eb_unreq,
            |_| false,
        );
        assert!(!act_eb_unreq.contains("earthbend"));

        let make_ninjutsu_activation = |access: ActivationAccess,
                                        tap_source: bool,
                                        combat_state: Option<CombatStateFilter>| {
            ActivationSpec {
                access,
                timing: ActivationTiming::Priority,
                cost: ActivationCost {
                    mana: ManaCost {
                        generic: 1,
                        colored: [0; 6],
                    },
                    tap_source,
                    untap_source: false,
                    sacrifice_source: false,
                    exile_source: false,
                    discard_source: false,
                    life_payment: 0,
                    loyalty_delta: None,
                    crew_power: None,
                    energy_payment: 0,
                    selected_cost: Some(SelectedCost {
                        operation: SelectedOperation::ReturnToOwnerHand,
                        access: PayerAccess::ControlledBattlefield,
                        source_relation: SourceRelation::Another,
                        count: 1,
                        predicate: Some(ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: ControllerRelation::Any,
                            types_all: vec![CardType::Creature],
                            combat_state,
                            ..ObjectPredicate::default()
                        }),
                    }),
                    station: None,
                },
                result: ActivationResult::Stack,
                spend_restriction: None,
                requirements: ActivationRequirements::default(),
            }
        };
        let make_nj_ab = |activation: ActivationSpec, op: Operation| AbilityDefinition {
            id: "nj".to_string(),
            kind: AbilityKind::Activated { activation },
            targets: Vec::new(),
            instructions: vec![op],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };

        let exp_nj: BTreeSet<String> = ["ninjutsu".to_string()].into_iter().collect();

        // Valid hand Ninjutsu activation + Operation::NinjutsuEntry reconciles `ninjutsu`.
        let mut act_nj_ok = BTreeSet::new();
        reconcile_verified_op_keywords(
            &exp_nj,
            &[make_nj_ab(
                make_ninjutsu_activation(
                    ActivationAccess::HandOwner,
                    false,
                    Some(CombatStateFilter::UnblockedAttacking),
                ),
                Operation::NinjutsuEntry,
            )],
            &mut act_nj_ok,
            |_| false,
        );
        assert!(act_nj_ok.contains("ninjutsu"));

        let expected_commander: BTreeSet<String> = ["commander ninjutsu".to_string()].into_iter().collect();
        let mut closure = BTreeSet::new();
        let hand = make_nj_ab(make_ninjutsu_activation(
            ActivationAccess::HandOwner, false, Some(CombatStateFilter::UnblockedAttacking),
        ), Operation::NinjutsuEntry);
        reconcile_verified_op_keywords(&expected_commander, &[hand], &mut closure, |_| false);
        assert!(closure.is_empty());
        let command = make_nj_ab(make_ninjutsu_activation(
            ActivationAccess::HandOrCommandOwner, false, Some(CombatStateFilter::UnblockedAttacking),
        ), Operation::NinjutsuEntry);
        reconcile_verified_op_keywords(&expected_commander, &[command], &mut closure, |_| false);
        assert_eq!(closure, expected_commander);

        // Missing Ninjutsu activation fails closed even with Operation::NinjutsuEntry.
        let mut act_nj_no_act = BTreeSet::new();
        reconcile_verified_op_keywords(
            &exp_nj,
            &[make_spell("nj_spell", Operation::NinjutsuEntry)],
            &mut act_nj_no_act,
            |_| false,
        );
        assert!(!act_nj_no_act.contains("ninjutsu"));

        // Missing Operation::NinjutsuEntry fails closed even with Ninjutsu activation.
        let mut act_nj_no_op = BTreeSet::new();
        reconcile_verified_op_keywords(
            &exp_nj,
            &[make_nj_ab(
                make_ninjutsu_activation(
                    ActivationAccess::HandOwner,
                    false,
                    Some(CombatStateFilter::UnblockedAttacking),
                ),
                Operation::Draw { amount: 1 },
            )],
            &mut act_nj_no_op,
            |_| false,
        );
        assert!(!act_nj_no_op.contains("ninjutsu"));

        // Commander Ninjutsu access, extra tap cost, and missing UnblockedAttacking fail closed.
        for bad_act in [
            make_ninjutsu_activation(
                ActivationAccess::HandOrCommandOwner,
                false,
                Some(CombatStateFilter::UnblockedAttacking),
            ),
            make_ninjutsu_activation(
                ActivationAccess::HandOwner,
                true,
                Some(CombatStateFilter::UnblockedAttacking),
            ),
            make_ninjutsu_activation(ActivationAccess::HandOwner, false, None),
        ] {
            let mut act_nj_bad = BTreeSet::new();
            reconcile_verified_op_keywords(
                &exp_nj,
                &[make_nj_ab(bad_act, Operation::NinjutsuEntry)],
                &mut act_nj_bad,
                |_| false,
            );
            assert!(!act_nj_bad.contains("ninjutsu"));
        }
    }

    #[test]
    fn reconciles_station_double_transform_venture_discover_and_fails_closed() {
        use np_card_program::artifacts::cost::ObjectCost;
        use np_card_program::artifacts::instruction::{
            AttachmentReturnGraveyardScope, AttachmentReturnTiming, LinkedReturnDestination, MultipliedStat,
            MultiplyStatsTarget, SetLifeTotalValue,
        };
        use np_card_program::artifacts::selected_cost::{
            PayerAccess, SelectedCost, SelectedOperation, SourceRelation,
        };
        use np_card_program::artifacts::{
            ActivationCost, ActivationRequirements, ActivationResult, ActivationSpec,
            ControllerRelation, CostSpec, ModeDefinition, ModeId,
            ObjectPredicate,
        };
        use np_game_types::object::ExileLinkLifetime;

        let make_spell = |id: &str, ops: Vec<Operation>| AbilityDefinition {
            id: id.to_string(),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: ops,
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };

        // --- station (42) ---
        let station_cost_spec = |op: SelectedOperation, rel: SourceRelation| CostSpec {
            objects: vec![ObjectCost::Selected {
                term: SelectedCost {
                    operation: op,
                    access: PayerAccess::ControlledBattlefield,
                    source_relation: rel,
                    count: 1,
                    predicate: Some(ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::Any,
                        types_any: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    }),
                },
            }],
            ..CostSpec::default()
        };
        let make_station_ab = |timing: ActivationTiming, costs: Option<CostSpec>, op: Operation| {
            AbilityDefinition {
                id: "station".to_string(),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing,
                        cost: ActivationCost {
                            mana: ManaCost {
                                generic: 0,
                                colored: [0; 6],
                            },
                            tap_source: false,
                            untap_source: false,
                            sacrifice_source: false,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            energy_payment: 0,
                            selected_cost: None,
                            station: None,
                        },
                        result: ActivationResult::Stack,
                        spend_restriction: None,
                        requirements: ActivationRequirements::default(),
                    },
                },
                targets: Vec::new(),
                instructions: vec![op],
                costs,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }
        };
        let exp_station: BTreeSet<String> = ["station".to_string()].into_iter().collect();
        let mut act = BTreeSet::new();
        reconcile_verified_op_keywords(
            &exp_station,
            &[make_station_ab(
                ActivationTiming::Sorcery,
                Some(station_cost_spec(
                    SelectedOperation::Tap,
                    SourceRelation::Another,
                )),
                Operation::Station,
            )],
            &mut act,
            |_| false,
        );
        assert!(act.contains("station"));

        // Instant timing, wrong cost op, wrong relation, or missing Operation::Station fail closed.
        for bad_station in [
            make_station_ab(
                ActivationTiming::Priority,
                Some(station_cost_spec(
                    SelectedOperation::Tap,
                    SourceRelation::Another,
                )),
                Operation::Station,
            ),
            make_station_ab(
                ActivationTiming::Sorcery,
                Some(station_cost_spec(
                    SelectedOperation::Sacrifice,
                    SourceRelation::Another,
                )),
                Operation::Station,
            ),
            make_station_ab(
                ActivationTiming::Sorcery,
                None,
                Operation::Station,
            ),
            make_station_ab(
                ActivationTiming::Sorcery,
                Some(station_cost_spec(
                    SelectedOperation::Tap,
                    SourceRelation::Another,
                )),
                Operation::Draw { amount: 1 },
            ),
        ] {
            let mut bad_act = BTreeSet::new();
            reconcile_verified_op_keywords(&exp_station, &[bad_station], &mut bad_act, |_| false);
            assert!(!bad_act.contains("station"));
        }

        // --- double (MultiplyStats factor=2, DoubleCountersOnTargets in ReflexiveTrigger, SetLifeTotal TwiceCurrent) ---
        let exp_double: BTreeSet<String> = ["double".to_string()].into_iter().collect();
        for ok_op in [
            Operation::MultiplyStats {
                target: MultiplyStatsTarget::Target { slot: 0 },
                stat: MultipliedStat::Power,
                factor: 2,
                keywords: Vec::new(),
            },
            Operation::OfferOptionalManaPayment {
                payer: RecipientRef::Controller,
                price: ManaCost {
                    generic: 1,
                    colored: [0; 6],
                },
                then_body: vec![Operation::ReflexiveTrigger {
                    controller: RecipientRef::Controller,
                    target_schema_present: true,
                    targets: Vec::new(),
                    target_groups: Vec::new(),
                    body: vec![Operation::DoubleCountersOnTargets {
                        targets: vec![0],
                        kind: None,
                        announced_target_count: true,
                    }],
                    paid_x_binding: false,
                    mechanic_ids: Vec::new(),
                }],
                else_body: Vec::new(),
            },
            Operation::SetLifeTotal {
                recipient: RecipientRef::Controller,
                value: SetLifeTotalValue::TwiceCurrent,
            },
        ] {
            let mut ok_act = BTreeSet::new();
            reconcile_verified_op_keywords(&exp_double, &[make_spell("d_ok", vec![ok_op])], &mut ok_act, |_| false);
            assert!(ok_act.contains("double"));
        }
        // Factor 3 (triple) and fixed SetLifeTotal must NOT reconcile "double".
        for bad_op in [
            Operation::MultiplyStats {
                target: MultiplyStatsTarget::Target { slot: 0 },
                stat: MultipliedStat::PowerAndToughness,
                factor: 3,
                keywords: Vec::new(),
            },
            Operation::SetLifeTotal {
                recipient: RecipientRef::Controller,
                value: SetLifeTotalValue::Fixed(20),
            },
            Operation::AddCountersAmount {
                target: 0,
                kind: CounterKind::PlusOnePlusOne,
                amount: AmountExpr::Fixed(2),
            },
            Operation::AddSourceCountersAmount {
                kind: CounterKind::PlusOnePlusOne,
                amount: AmountExpr::Fixed(2),
            },
            Operation::Draw { amount: 2 },
        ] {
            let mut bad_act = BTreeSet::new();
            reconcile_verified_op_keywords(
                &exp_double,
                &[make_spell("d_bad", vec![bad_op])],
                &mut bad_act,
                |_| false,
            );
            assert!(!bad_act.contains("double"));
        }

        // Only executable transformed returns provide transform evidence.
        let exp_tr: BTreeSet<String> = ["transform".to_string()].into_iter().collect();
        let ok_op = Operation::ReturnLinkedExiled {
            lifetime: ExileLinkLifetime::LinkedSourceEffect,
            destination: LinkedReturnDestination::BattlefieldController,
            tapped: false,
            delayed_next_end_step: false,
            entry_counters: Vec::new(),
            transformed: true,
        };
        let mut ok_act = BTreeSet::new();
        reconcile_verified_op_keywords(&exp_tr, &[make_spell("tr_ok", vec![ok_op])], &mut ok_act, |_| false);
        assert!(ok_act.contains("transform"));
        for bad_op in [
            Operation::ReanimateAttachmentDeparture {
                graveyard_scope: AttachmentReturnGraveyardScope::Any,
                timing: AttachmentReturnTiming::Immediate,
                transformed: true,
            },
            Operation::ReturnLinkedExiled {
                lifetime: ExileLinkLifetime::LinkedSourceEffect,
                destination: LinkedReturnDestination::BattlefieldController,
                tapped: false,
                delayed_next_end_step: false,
                entry_counters: Vec::new(),
                transformed: false,
            },
            Operation::ReanimateAttachmentDeparture {
                graveyard_scope: AttachmentReturnGraveyardScope::Any,
                timing: AttachmentReturnTiming::Immediate,
                transformed: false,
            },
        ] {
            let mut bad_act = BTreeSet::new();
            reconcile_verified_op_keywords(
                &exp_tr,
                &[make_spell("tr_bad", vec![bad_op])],
                &mut bad_act,
                |_| false,
            );
            assert!(!bad_act.contains("transform"));
        }

        // --- venture into the dungeon (direct and inside modal branch) ---
        let exp_venture: BTreeSet<String> =
            ["venture into the dungeon".to_string()].into_iter().collect();
        let modal_venture = AbilityDefinition {
            id: "v_modal".to_string(),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: vec![ModeDefinition {
                id: ModeId(0),
                targets: Vec::new(),
                instructions: vec![Operation::VentureIntoDungeon],
                target_groups: Vec::new(),
                distinct_this_turn: false,
            }],
            mode_count: Some(1),
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let mut act_v = BTreeSet::new();
        reconcile_verified_op_keywords(&exp_venture, &[modal_venture], &mut act_v, |_| false);
        assert!(!act_v.contains("venture into the dungeon"));
        let mut direct = BTreeSet::new();
        reconcile_verified_op_keywords(
            &exp_venture,
            &[make_spell("venture", vec![Operation::VentureIntoDungeon])],
            &mut direct,
            |_| false,
        );
        assert!(!direct.contains("venture into the dungeon"));
        let mut bad_v = BTreeSet::new();
        reconcile_verified_op_keywords(
            &exp_venture,
            &[make_spell("v_bad", vec![Operation::Draw { amount: 1 }])],
            &mut bad_v,
            |_| false,
        );
        assert!(!bad_v.contains("venture into the dungeon"));

        // --- discover (Discover and ShuffleTargetIntoLibraryThenOwnerDiscovers) ---
        let exp_disc: BTreeSet<String> = ["discover".to_string()].into_iter().collect();
        let op = Operation::Discover { amount: AmountExpr::Fixed(4), tapped_treasure_difference: None };
        let mut actual = BTreeSet::new();
        reconcile_verified_op_keywords(
            &exp_disc, &[make_spell("discover", vec![op.clone()])], &mut actual,
            |_| false,
        );
        assert!(actual.contains("discover"));
        for partial in [
            vec![op, Operation::Draw { amount: 1 }],
            vec![Operation::ShuffleTargetIntoLibraryThenOwnerDiscovers { target: 0 }],
        ] {
            let mut actual = BTreeSet::new();
            reconcile_verified_op_keywords(
                &exp_disc, &[make_spell("discover", partial)], &mut actual,
                |_| false,
            );
            assert!(!actual.contains("discover"));
        }
        let mut bad_disc = BTreeSet::new();
        reconcile_verified_op_keywords(
            &exp_disc,
            &[make_spell("disc_bad", vec![Operation::Draw { amount: 1 }])],
            &mut bad_disc,
            |_| false,
        );
        assert!(!bad_disc.contains("discover"));
    }

    #[test]
    fn reconciles_exert_manifest_dread_goad_transmute_ingest_afflict_mill_reflexive() {
        use np_card_program::artifacts::instruction::{
            ExtraCombatPhaseMode, ExtraCombatPlan, ExtraCombatRider, ExtraCombatUntapScope,
        };
        use np_card_program::artifacts::recipient::{CompanionGain, LifeBatch};
        use np_card_program::artifacts::{
            ActivationCost, ActivationRequirements, ActivationResult, ActivationSpec,
            AttachedGoadSubtype, ExertAsAttacksSpec, LibraryCardFilter, LibrarySearchDestination,
            LibrarySelection, MillPlayer, TriggerEvent,
        };
        use np_card_program::event_spec::{
            BecomesBlockedSubject, BlockSubject, Cardinality, DamageRecipientKind,
            SelfCombatDamageRecipient, SourceRoster, Subscription, Timing,
        };

        let sub_trig = |id: &str, timing: Timing, ops: Vec<Operation>| AbilityDefinition {
            id: id.to_string(),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing,
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            },
            targets: Vec::new(),
            instructions: ops,
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };

        // --- exert (paired ExertAsAttacks + matching SelfExerted) ---
        let exp_exert: BTreeSet<String> = ["exert".to_string()].into_iter().collect();
        let exert_static = AbilityDefinition {
            id: "ex_s".to_string(),
            kind: AbilityKind::ExertAsAttacks {
                spec: ExertAsAttacksSpec {
                    result_semantic_key: "card:trigger:front:n1".to_string(),
                    requires_unexerted_this_turn: false,
                },
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let exert_trig = sub_trig(
            "ex_t",
            Timing::SelfExerted {
                linked_program: "card:trigger:front:n1".to_string(),
            },
            vec![Operation::Draw { amount: 1 }],
        );
        let mut act_ex = BTreeSet::new();
        reconcile_verified_op_keywords(
            &exp_exert,
            &[exert_static.clone(), exert_trig],
            &mut act_ex,
            |_| false,
        );
        assert!(act_ex.contains("exert"));

        // Unpaired ExertAsAttacks or mismatched linked_program fail closed.
        let mut bad_ex1 = BTreeSet::new();
        reconcile_verified_op_keywords(&exp_exert, &[exert_static.clone()], &mut bad_ex1, |_| false);
        assert!(!bad_ex1.contains("exert"));
        let mut bad_ex2 = BTreeSet::new();
        reconcile_verified_op_keywords(
            &exp_exert,
            &[
                exert_static,
                sub_trig(
                    "ex_t_bad",
                    Timing::SelfExerted {
                        linked_program: "other:trigger:front:n9".to_string(),
                    },
                    vec![Operation::Draw { amount: 1 }],
                ),
            ],
            &mut bad_ex2,
            |_| false,
        );
        assert!(!bad_ex2.contains("exert"));

        // --- manifest dread vs bare manifest ---
        let dread_ab = AbilityDefinition {
            id: "md".to_string(),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: vec![Operation::ManifestDread],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let exp_both: BTreeSet<String> = ["manifest", "manifest dread"]
            .into_iter()
            .map(String::from)
            .collect();
        let mut act_both = BTreeSet::new();
        reconcile_verified_op_keywords(&exp_both, &[dread_ab.clone()], &mut act_both, |_| false);
        assert!(act_both.is_empty());
        let mut attached_dread = dread_ab.clone();
        attached_dread.instructions = vec![Operation::ManifestDreadAttachSource];
        let mut attached_keywords = BTreeSet::new();
        reconcile_verified_op_keywords(&exp_both, &[attached_dread], &mut attached_keywords, |_| false);
        assert!(attached_keywords.is_empty());

        // Bare {"manifest"} without "manifest dread" MUST fail closed on ManifestDread.
        let exp_manifest_only: BTreeSet<String> = ["manifest".to_string()].into_iter().collect();
        let mut act_manifest_only = BTreeSet::new();
        reconcile_verified_op_keywords(
            &exp_manifest_only,
            &[dread_ab],
            &mut act_manifest_only,
            |_| false,
        );
        assert!(!act_manifest_only.contains("manifest"));

        // --- goad (AttachedGoad and ScheduleExtraCombat::GoadAttackingCreatures) ---
        let exp_goad: BTreeSet<String> = ["goad".to_string()].into_iter().collect();
        let attached_goad = AbilityDefinition {
            id: "ag".to_string(),
            kind: AbilityKind::AttachedGoad {
                source_subtype: AttachedGoadSubtype::Aura,
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let mut act_goad1 = BTreeSet::new();
        reconcile_verified_op_keywords(&exp_goad, &[attached_goad], &mut act_goad1, |_| false);
        assert!(act_goad1.contains("goad"));

        let bait = AbilityDefinition {
            id: "bait".to_string(),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: vec![Operation::ScheduleExtraCombat {
                plan: ExtraCombatPlan {
                    untap: ExtraCombatUntapScope::AttackingCreatures,
                    phase_mode: ExtraCombatPhaseMode::OneCombatAfterCurrent,
                    rider: ExtraCombatRider::GoadAttackingCreatures,
                },
            }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let mut act_goad2 = BTreeSet::new();
        reconcile_verified_op_keywords(&exp_goad, &[bait], &mut act_goad2, |_| false);
        assert!(act_goad2.contains("goad"));

        let non_goad_combat = AbilityDefinition {
            id: "ngc".to_string(),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: vec![Operation::ScheduleExtraCombat {
                plan: ExtraCombatPlan {
                    untap: ExtraCombatUntapScope::ControlledCreatures,
                    phase_mode: ExtraCombatPhaseMode::OneCombatAfterCurrent,
                    rider: ExtraCombatRider::None,
                },
            }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let mut bad_goad = BTreeSet::new();
        reconcile_verified_op_keywords(&exp_goad, &[non_goad_combat], &mut bad_goad, |_| false);
        assert!(!bad_goad.contains("goad"));

        // --- transmute ---
        let make_transmute = |discard_source: bool, mv_eq: bool| AbilityDefinition {
            id: "tm".to_string(),
            kind: AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::HandOwner,
                    timing: ActivationTiming::Sorcery,
                    cost: ActivationCost {
                        mana: ManaCost {
                            generic: 1,
                            colored: [0, 2, 0, 0, 0, 0],
                        },
                        tap_source: false,
                        untap_source: false,
                        sacrifice_source: false,
                        exile_source: false,
                        discard_source,
                        life_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                        energy_payment: 0,
                        selected_cost: None,
                        station: None,
                    },
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: ActivationRequirements::default(),
                },
            },
            targets: Vec::new(),
            instructions: vec![Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter: LibraryCardFilter {
                            mana_value_equal_discarded_source: mv_eq,
                            ..LibraryCardFilter::default()
                        },
                        max_count: 1,
                        max_count_expr: None,
                        ordered: false,
                        exile_free_cast_this_turn: false,
                        destination: LibrarySearchDestination::Hand,
                        reveal: true,
                    },
                },
            }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let exp_tm: BTreeSet<String> = ["transmute".to_string()].into_iter().collect();
        let mut act_tm = BTreeSet::new();
        reconcile_verified_op_keywords(&exp_tm, &[make_transmute(true, true)], &mut act_tm, |_| false);
        assert!(act_tm.contains("transmute"));
        for (disc, mv_eq) in [(false, true), (true, false)] {
            let mut bad_tm = BTreeSet::new();
            reconcile_verified_op_keywords(&exp_tm, &[make_transmute(disc, mv_eq)], &mut bad_tm, |_| false);
            assert!(!bad_tm.contains("transmute"));
        }

        // --- ingest ---
        let exp_ing: BTreeSet<String> = ["ingest".to_string()].into_iter().collect();
        let exile_top = |player: MillPlayer| Operation::Library {
            instruction: LibraryInstruction::ExileTop {
                count: 1,
                player,
                face_down: false,
            },
        };
        for timing in [
            Timing::SelfCombatDamage {
                recipient: SelfCombatDamageRecipient::Player,
                opponents_only: false,
            },
            Timing::SelfDamageDealt {
                recipient: DamageRecipientKind::Player,
                combat: Some(true),
                opponents_only: false,
            },
        ] {
            let mut ok_ing = BTreeSet::new();
            reconcile_verified_op_keywords(
                &exp_ing,
                &[sub_trig("ing_ok", timing, vec![exile_top(MillPlayer::EventRecipient)])],
                &mut ok_ing,
                |_| false,
            );
            assert!(ok_ing.contains("ingest"));
        }
        // Non-combat damage or controller exile fails closed.
        for bad_ing_ab in [
            sub_trig(
                "ing_bad1",
                Timing::SelfDamageDealt {
                    recipient: DamageRecipientKind::Player,
                    combat: Some(false),
                    opponents_only: false,
                },
                vec![exile_top(MillPlayer::EventRecipient)],
            ),
            sub_trig(
                "ing_bad2",
                Timing::SelfCombatDamage {
                    recipient: SelfCombatDamageRecipient::Player,
                    opponents_only: false,
                },
                vec![exile_top(MillPlayer::Controller)],
            ),
        ] {
            let mut bad_ing = BTreeSet::new();
            reconcile_verified_op_keywords(&exp_ing, &[bad_ing_ab], &mut bad_ing, |_| false);
            assert!(!bad_ing.contains("ingest"));
        }

        // --- afflict ---
        let exp_aff: BTreeSet<String> = ["afflict".to_string()].into_iter().collect();
        let loss_op = |losers: RecipientRef| Operation::LifeBatch {
            batch: LifeBatch {
                amount: AmountExpr::Fixed(2),
                losers,
                gain: CompanionGain::None,
            },
        };
        for timing in [
            Timing::Block {
                subject: BlockSubject::SourceBecomesBlocked,
            },
            Timing::BecomesBlocked {
                subject: BecomesBlockedSubject::Source,
            },
        ] {
            let mut ok_aff = BTreeSet::new();
            reconcile_verified_op_keywords(
                &exp_aff,
                &[sub_trig("aff_ok", timing, vec![loss_op(RecipientRef::DeclaredAttack)])],
                &mut ok_aff,
                |_| false,
            );
            assert!(ok_aff.contains("afflict"));
        }
        let mut bad_aff = BTreeSet::new();
        reconcile_verified_op_keywords(
            &exp_aff,
            &[sub_trig(
                "aff_bad",
                Timing::BecomesBlocked {
                    subject: BecomesBlockedSubject::Controlled,
                },
                vec![loss_op(RecipientRef::DeclaredAttack)],
            )],
            &mut bad_aff,
            |_| false,
        );
        assert!(!bad_aff.contains("afflict"));

        // --- mill inside ReflexiveTrigger (Go-Shintai of Lost Wisdom) ---
        let exp_mill: BTreeSet<String> = ["mill".to_string()].into_iter().collect();
        let reflexive_mill = AbilityDefinition {
            id: "rm".to_string(),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: vec![Operation::OfferOptionalManaPayment {
                payer: RecipientRef::Controller,
                price: ManaCost {
                    generic: 1,
                    colored: [0; 6],
                },
                then_body: vec![Operation::ReflexiveTrigger {
                    controller: RecipientRef::Controller,
                    target_schema_present: true,
                    targets: Vec::new(),
                    target_groups: Vec::new(),
                    body: vec![Operation::Library {
                        instruction: LibraryInstruction::MillAmount {
                            amount: AmountExpr::Fixed(3),
                            player: MillPlayer::Target { slot: 0 },
                        },
                    }],
                    paid_x_binding: false,
                    mechanic_ids: Vec::new(),
                }],
                else_body: Vec::new(),
            }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let mut act_rm = BTreeSet::new();
        reconcile_verified_op_keywords(&exp_mill, &[reflexive_mill], &mut act_rm, |_| false);
        assert!(act_rm.contains("mill"));

        // --- toxic & fight remain strictly fail-closed without lowered keyword/op ---
        let exp_tf: BTreeSet<String> = ["toxic", "fight"]
            .into_iter()
            .map(String::from)
            .collect();
        let mut act_tf = BTreeSet::new();
        reconcile_verified_op_keywords(
            &exp_tf,
            &[sub_trig(
                "noop",
                Timing::Block {
                    subject: BlockSubject::SourceBecomesBlocked,
                },
                vec![Operation::Draw { amount: 1 }],
            )],
            &mut act_tf,
            |_| false,
        );
        assert!(act_tf.is_empty());
    }
}
