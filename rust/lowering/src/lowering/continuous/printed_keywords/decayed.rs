#![allow(dead_code)]

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::instruction::{CounterKind, Operation};
use _np_rules_native::game::artifacts::instruction_path::visit_instruction_paths;
use _np_rules_native::game::artifacts::recipient::RecipientRef;
use _np_rules_native::game::artifacts::{
    AbilityDefinition, AbilityKind, ActivationAccess, ActivationTiming, CardType,
    LibraryInstruction, ManaColor, TokenDefinition,
};

use crate::lowering::context::{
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
pub(crate) struct DecayedStaticSpec {
    pub(crate) rule_id: &'static str,
    pub(crate) amount: u64,
    pub(crate) cant_block: bool,
    pub(crate) sacrifice_at_end_of_combat_on_attack: bool,
}

impl DecayedStaticSpec {
    pub(crate) const DEFAULT: Self = Self {
        rule_id: "702.147a",
        amount: 1,
        cant_block: true,
        sacrifice_at_end_of_combat_on_attack: true,
    };
}

/// Strictly parse the static `ability.trigger.decayed.v1` handler used by both
/// *Rot-Curse Rakshasa* and decayed *Zombie* tokens.
pub(crate) fn parse_decayed_static_handler(handler: &Value) -> LoweringResult<DecayedStaticSpec> {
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
pub(crate) struct DecayedCounterRenewSpec {
    pub(crate) amount: u64,
    pub(crate) counter: String,
    pub(crate) announced_target_count: bool,
    pub(crate) cards: String,
    pub(crate) source: String,
}

/// Strictly validate the `place_counters_on_targets` payload placing `decayed`
/// counters (*Rot-Curse Rakshasa*), strictly gated to schema version 6+.
/// Graveyard `exile_source` is already supported at `activations.rs:318`.
pub(crate) fn parse_decayed_counter_renew_spec(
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
pub(crate) fn lower_decayed_counter_renew_spec(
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
//   );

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
pub(crate) fn oracle_has_ability_word_label_strict(oracle_text: &str, word: &str) -> bool {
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
pub(crate) fn reconcile_phase6_ability_words(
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
pub(crate) fn reconcile_amass_populate_keywords(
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
                Operation::Populate => has_populate = true,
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
pub(crate) fn reconcile_fabricate_keyword(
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
pub(crate) fn reconcile_endure_keyword(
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
pub(crate) fn reconcile_outlast_keyword(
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
pub(crate) fn reconcile_typecycling_keywords(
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
pub(crate) fn reconcile_unearth_keyword(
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

fn ability_contains_op(ability: &AbilityDefinition, pred: &impl Fn(&Operation) -> bool) -> bool {
    let mut found = false;
    for body in ability.all_instruction_bodies() {
        let _ = visit_instruction_paths(body, |_, op| {
            if pred(op) {
                found = true;
            }
        });
        if found {
            return true;
        }
    }
    false
}

/// Returns `true` when `activation` encodes a closed CR 702.49 hand Ninjutsu stack
/// activation (`HandOwner`, `Priority`, `Stack`, returning another controlled
/// unblocked attacking creature to its owner's hand, with no extra source/resource costs).
fn is_hand_ninjutsu_activation(
    activation: &_np_rules_native::game::artifacts::activation::ActivationSpec,
) -> bool {
    use _np_rules_native::game::artifacts::activation::ActivationResult;
    use _np_rules_native::game::artifacts::activation_requirements::ActivationRequirements;
    use _np_rules_native::game::artifacts::selected_cost::{
        PayerAccess, SelectedCost, SelectedOperation, SourceRelation,
    };
    use _np_rules_native::game::artifacts::{
        CombatStateFilter, ControllerRelation, ObjectPredicate,
    };
    use _np_rules_native::game::state::Zone;

    if activation.access != ActivationAccess::HandOwner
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

/// Reconcile mechanic keywords strictly corroborated by the exact lowered `Operation`
/// or `ActivationUseLimit::ExhaustOnce` on the card (zero false positives).
pub(crate) fn reconcile_verified_op_keywords(
    expected_keywords: &BTreeSet<String>,
    abilities: &[AbilityDefinition],
    actual_keywords: &mut BTreeSet<String>,
) {
    use _np_rules_native::game::artifacts::activation_requirements::ActivationUseLimit;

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
        && abilities
            .iter()
            .any(|a| ability_contains_op(a, &|op| matches!(op, Operation::Goad { .. })))
    {
        actual_keywords.insert("goad".to_string());
    }
    if expected_keywords.contains("manifest")
        && abilities
            .iter()
            .any(|a| ability_contains_op(a, &|op| matches!(op, Operation::ManifestTop)))
    {
        actual_keywords.insert("manifest".to_string());
    }
    if expected_keywords.contains("suspect")
        && abilities.iter().any(|a| {
            ability_contains_op(a, &|op| {
                matches!(
                    op,
                    Operation::Suspect { .. }
                        | Operation::SuspectSource
                        | Operation::SuspectSourceAttachment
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
                        mode: _np_rules_native::game::combat::creature_damage::CreatureDamageMode::Fight,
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
                    Operation::AddSourceCountersAmount { .. } | Operation::AddCountersAmount { .. }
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
    if expected_keywords.contains("transform")
        && abilities
            .iter()
            .any(|a| ability_contains_op(a, &|op| matches!(op, Operation::Transform { .. })))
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
    if expected_keywords.contains("ninjutsu")
        && abilities.iter().any(|a| {
            matches!(
                &a.kind,
                AbilityKind::Activated { activation } if is_hand_ninjutsu_activation(activation)
            ) && ability_contains_op(a, &|op| matches!(op, Operation::NinjutsuEntry))
        })
    {
        actual_keywords.insert("ninjutsu".to_string());
    }
}

/// Unified Phase 6 keyword closure entry point for `lowering/mod.rs`.
pub(crate) fn reconcile_phase6_keywords(
    expected_keywords: &BTreeSet<String>,
    oracle_text: &str,
    is_spell_form: bool,
    abilities: &[AbilityDefinition],
    derivatives: &[TokenDefinition],
    actual_keywords: &mut BTreeSet<String>,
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
    reconcile_verified_op_keywords(expected_keywords, abilities, actual_keywords);
}

/// Reconcile CR 702.128a `embalm` and CR 702.129a `eternalize` strictly from a
/// lowered sorcery-speed own-graveyard `exile_source` activation emitting
/// `Operation::CreateTokenCopy { origin: CopySpecOrigin::Source, copy_exception: Some(..), .. }`
/// with `remove_mana_cost: true`, Zombie subtype, and the exact keyword color
/// (White for embalm; Black 4/4 for eternalize).
pub(crate) fn reconcile_embalm_eternalize_keywords(
    expected_keywords: &BTreeSet<String>,
    abilities: &[AbilityDefinition],
    actual_keywords: &mut BTreeSet<String>,
) {
    use _np_rules_native::game::artifacts::instruction::CopySpecOrigin;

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
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use crate::lowering::triggers::entry_and_zone::death_return::{
        DeathReturnKeywordSpec, build_death_return_trigger_event,
    };
    use _np_rules_native::game::artifacts::ManaCost;
    use _np_rules_native::game::artifacts::quantity::AmountExpr;
    use _np_rules_native::game::state::Zone;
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
        use _np_rules_native::game::artifacts::{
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
        use _np_rules_native::game::artifacts::BasicLandDestination;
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
        );
        assert!(!act_paradigm.contains("paradigm"));
    }


    #[test]
    fn verified_op_keywords_reconcile_suspect_mill_amount_and_fight() {
        use _np_rules_native::game::artifacts::MillPlayer;
        use _np_rules_native::game::artifacts::instruction::PowerDamageParticipantRef;
        use _np_rules_native::game::combat::creature_damage::CreatureDamageMode;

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
            reconcile_verified_op_keywords(&expected, &[make_ab(id, op)], &mut actual);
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
        );
        assert!(!actual_one_sided.contains("fight"));
    }

    #[test]
    fn verified_op_keywords_reconcile_earthbend_and_ninjutsu_fail_closed() {
        use _np_rules_native::game::artifacts::selected_cost::{
            PayerAccess, SelectedCost, SelectedOperation, SourceRelation,
        };
        use _np_rules_native::game::artifacts::{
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
                },
                ModeDefinition {
                    id: ModeId(1),
                    targets: Vec::new(),
                    instructions: vec![Operation::Earthbend {
                        target: 0,
                        amount: AmountExpr::Fixed(3),
                    }],
                    target_groups: Vec::new(),
                },
            ],
            mode_count: Some(1),
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let mut act_eb_modal = BTreeSet::new();
        reconcile_verified_op_keywords(&exp_eb, &[modal_eb], &mut act_eb_modal);
        assert!(act_eb_modal.contains("earthbend"));

        // Unrelated instruction fails closed for `earthbend`.
        let mut act_eb_fail = BTreeSet::new();
        reconcile_verified_op_keywords(
            &exp_eb,
            &[make_spell("eb_bad", Operation::Draw { amount: 1 })],
            &mut act_eb_fail,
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
        );
        assert!(act_nj_ok.contains("ninjutsu"));

        // Missing Ninjutsu activation fails closed even with Operation::NinjutsuEntry.
        let mut act_nj_no_act = BTreeSet::new();
        reconcile_verified_op_keywords(
            &exp_nj,
            &[make_spell("nj_spell", Operation::NinjutsuEntry)],
            &mut act_nj_no_act,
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
            );
            assert!(!act_nj_bad.contains("ninjutsu"));
        }
    }
}
