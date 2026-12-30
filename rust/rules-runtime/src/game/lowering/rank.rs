//! Deterministic gap-ranking and checked-group invariant verification.

use super::CardStatus;
use super::project::{ProjectionSummary, canonical_sha256_hex, compute_summary_sha256};
use serde::Serialize;
use std::collections::{BTreeMap, BTreeSet};

const MAX_SAMPLE_ORACLE_IDS: usize = 10;

/// Aggregated refusal reason ranked across distinct `blocked_native` cards.
#[derive(Clone, Debug, Eq, PartialEq, Serialize)]
pub struct RefusalRankEntry {
    pub reason: String,
    pub distinct_cards: usize,
    pub solo_cards: usize,
    pub sample_oracle_ids: Vec<String>,
}

/// Aggregated ability behavior shape matching `rank_native_gaps` fields.
#[derive(Clone, Debug, Eq, PartialEq, Serialize)]
pub struct BehaviorRankEntry {
    pub event: String,
    pub template: String,
    pub effect_ops: Vec<String>,
    pub handler_ids: Vec<String>,
    pub distinct_cards: usize,
    pub solo_cards: usize,
}

/// Shared capability dependency counts across rejected `blocked_native` cards.
#[derive(Clone, Debug, Eq, PartialEq, Serialize)]
pub struct CapabilityDemandEntry {
    pub capability: String,
    pub strict_rejected_direct: usize,
    pub strict_only_rejection: usize,
}

/// Full gap-ranking report reconciled against `ProjectionSummary`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize)]
pub struct GapRankingReport {
    pub cards_checked: usize,
    pub commander_legal_checked: usize,
    pub lowered: usize,
    pub blocked_native: usize,
    pub blocked_upstream: usize,
    pub single_rejected_ability_cards: usize,
    pub multi_rejected_ability_cards: usize,
    pub card_level_only_blocks: usize,
    pub all_reasons: Vec<RefusalRankEntry>,
    pub solo_reasons: Vec<RefusalRankEntry>,
    pub only_card_level: Vec<RefusalRankEntry>,
    pub behaviors: Vec<BehaviorRankEntry>,
    pub solo_behaviors: Vec<BehaviorRankEntry>,
    pub capabilities: Vec<CapabilityDemandEntry>,
    pub report_sha256: String,
}

#[derive(Clone, Debug, Eq, Ord, PartialEq, PartialOrd)]
struct BehaviorKey {
    event: String,
    template: String,
    effect_ops: Vec<String>,
    handler_ids: Vec<String>,
}

#[derive(Default)]
struct ReasonAccumulator {
    distinct_cards: usize,
    solo_cards: usize,
    sample_oracle_ids: BTreeSet<String>,
}

impl ReasonAccumulator {
    fn record(&mut self, oracle_id: &str, solo: bool) {
        self.distinct_cards += 1;
        if solo {
            self.solo_cards += 1;
        }
        if self.sample_oracle_ids.len() < MAX_SAMPLE_ORACLE_IDS {
            self.sample_oracle_ids.insert(oracle_id.to_owned());
        }
    }

    fn into_entry(self, reason: String) -> RefusalRankEntry {
        RefusalRankEntry {
            reason,
            distinct_cards: self.distinct_cards,
            solo_cards: self.solo_cards,
            sample_oracle_ids: self.sample_oracle_ids.into_iter().collect(),
        }
    }
}

/// Rank native lowering gaps from a `ProjectionSummary` with exact distinct
/// Oracle ID deduplication and deterministic sorting.
pub fn rank_projection(summary: &ProjectionSummary) -> GapRankingReport {
    let mut seen_oracle_ids = BTreeSet::new();
    let mut commander_legal_checked = 0usize;
    let mut lowered = 0usize;
    let mut blocked_native = 0usize;
    let mut blocked_upstream = 0usize;
    let mut single_rejected_ability_cards = 0usize;
    let mut multi_rejected_ability_cards = 0usize;
    let mut card_level_only_blocks = 0usize;

    let mut all_reason_map: BTreeMap<String, ReasonAccumulator> = BTreeMap::new();
    let mut card_level_map: BTreeMap<String, ReasonAccumulator> = BTreeMap::new();
    let mut behavior_map: BTreeMap<BehaviorKey, (usize, usize)> = BTreeMap::new();
    let mut capability_map: BTreeMap<String, (usize, usize)> = BTreeMap::new();

    for card in &summary.cards {
        if !seen_oracle_ids.insert(card.oracle_id.as_str()) {
            continue;
        }
        if card.commander_legal {
            commander_legal_checked += 1;
        }
        match card.status {
            CardStatus::Lowered => {
                lowered += 1;
                continue;
            }
            CardStatus::BlockedUpstream => {
                blocked_upstream += 1;
                continue;
            }
            CardStatus::BlockedNative => {
                blocked_native += 1;
            }
        }

        let rejected: Vec<_> = card
            .findings
            .iter()
            .filter(|finding| finding.status != CardStatus::Lowered)
            .collect();

        let is_single_ability = rejected.len() == 1;
        let is_card_level_only = rejected.is_empty();

        match rejected.len() {
            0 => card_level_only_blocks += 1,
            1 => single_rejected_ability_cards += 1,
            _ => multi_rejected_ability_cards += 1,
        }

        let mut card_reasons = BTreeSet::new();
        let mut card_behaviors = BTreeSet::new();
        let mut card_capabilities = BTreeSet::new();

        if is_card_level_only {
            let mut only_reasons = BTreeSet::new();
            if let Some(issue) = card.card_issue.as_deref().filter(|s| !s.is_empty()) {
                only_reasons.insert(issue.to_owned());
            } else if !card.strict_issues.is_empty() {
                for issue in &card.strict_issues {
                    only_reasons.insert(issue.clone());
                }
            } else {
                only_reasons.insert("unspecified card-level rejection".to_owned());
            }
            let solo_card_level = only_reasons.len() == 1;
            for reason in only_reasons {
                card_level_map
                    .entry(reason.clone())
                    .or_default()
                    .record(&card.oracle_id, solo_card_level);
                card_reasons.insert(reason);
            }
        } else {
            for finding in &rejected {
                let reason = finding
                    .reason
                    .as_deref()
                    .filter(|s| !s.is_empty())
                    .unwrap_or("unspecified native rejection")
                    .to_owned();
                card_reasons.insert(reason);

                let key = BehaviorKey {
                    event: finding.event.clone(),
                    template: finding.template_id.clone().unwrap_or_default(),
                    effect_ops: finding.effect_ops.clone(),
                    handler_ids: finding.handler_ids.clone(),
                };
                card_behaviors.insert(key);

                for capability in &finding.capabilities {
                    card_capabilities.insert(capability.clone());
                }
            }
        }

        for reason in card_reasons {
            all_reason_map
                .entry(reason)
                .or_default()
                .record(&card.oracle_id, is_single_ability);
        }

        for key in card_behaviors {
            let entry = behavior_map.entry(key).or_insert((0, 0));
            entry.0 += 1;
            if is_single_ability {
                entry.1 += 1;
            }
        }

        for capability in card_capabilities {
            let entry = capability_map.entry(capability).or_insert((0, 0));
            entry.0 += 1;
            if is_single_ability {
                entry.1 += 1;
            }
        }
    }

    let mut all_reasons: Vec<RefusalRankEntry> = all_reason_map
        .into_iter()
        .map(|(reason, acc)| acc.into_entry(reason))
        .collect();
    all_reasons.sort_by(|left, right| {
        right
            .distinct_cards
            .cmp(&left.distinct_cards)
            .then_with(|| right.solo_cards.cmp(&left.solo_cards))
            .then_with(|| left.reason.cmp(&right.reason))
    });

    let mut solo_reasons: Vec<RefusalRankEntry> = all_reasons
        .iter()
        .filter(|entry| entry.solo_cards > 0)
        .cloned()
        .collect();
    solo_reasons.sort_by(|left, right| {
        right
            .solo_cards
            .cmp(&left.solo_cards)
            .then_with(|| right.distinct_cards.cmp(&left.distinct_cards))
            .then_with(|| left.reason.cmp(&right.reason))
    });

    let mut only_card_level: Vec<RefusalRankEntry> = card_level_map
        .into_iter()
        .map(|(reason, acc)| acc.into_entry(reason))
        .collect();
    only_card_level.sort_by(|left, right| {
        right
            .distinct_cards
            .cmp(&left.distinct_cards)
            .then_with(|| right.solo_cards.cmp(&left.solo_cards))
            .then_with(|| left.reason.cmp(&right.reason))
    });

    let mut behaviors: Vec<BehaviorRankEntry> = behavior_map
        .into_iter()
        .map(|(key, (distinct_cards, solo_cards))| BehaviorRankEntry {
            event: key.event,
            template: key.template,
            effect_ops: key.effect_ops,
            handler_ids: key.handler_ids,
            distinct_cards,
            solo_cards,
        })
        .collect();
    behaviors.sort_by(|left, right| {
        right
            .distinct_cards
            .cmp(&left.distinct_cards)
            .then_with(|| right.solo_cards.cmp(&left.solo_cards))
            .then_with(|| left.event.cmp(&right.event))
            .then_with(|| left.template.cmp(&right.template))
            .then_with(|| left.effect_ops.cmp(&right.effect_ops))
            .then_with(|| left.handler_ids.cmp(&right.handler_ids))
    });

    let mut solo_behaviors: Vec<BehaviorRankEntry> = behaviors
        .iter()
        .filter(|entry| entry.solo_cards > 0)
        .cloned()
        .collect();
    solo_behaviors.sort_by(|left, right| {
        right
            .solo_cards
            .cmp(&left.solo_cards)
            .then_with(|| right.distinct_cards.cmp(&left.distinct_cards))
            .then_with(|| left.event.cmp(&right.event))
            .then_with(|| left.template.cmp(&right.template))
            .then_with(|| left.effect_ops.cmp(&right.effect_ops))
            .then_with(|| left.handler_ids.cmp(&right.handler_ids))
    });

    let mut capabilities: Vec<CapabilityDemandEntry> = capability_map
        .into_iter()
        .map(
            |(capability, (strict_rejected_direct, strict_only_rejection))| CapabilityDemandEntry {
                capability,
                strict_rejected_direct,
                strict_only_rejection,
            },
        )
        .collect();
    capabilities.sort_by(|left, right| {
        right
            .strict_rejected_direct
            .cmp(&left.strict_rejected_direct)
            .then_with(|| right.strict_only_rejection.cmp(&left.strict_only_rejection))
            .then_with(|| left.capability.cmp(&right.capability))
    });

    let mut report = GapRankingReport {
        cards_checked: seen_oracle_ids.len(),
        commander_legal_checked,
        lowered,
        blocked_native,
        blocked_upstream,
        single_rejected_ability_cards,
        multi_rejected_ability_cards,
        card_level_only_blocks,
        all_reasons,
        solo_reasons,
        only_card_level,
        behaviors,
        solo_behaviors,
        capabilities,
        report_sha256: String::new(),
    };
    report.report_sha256 = compute_report_sha256(&report);
    report
}

/// Self-verifying `checked_groups` invariant check reconciling `summary` and `report`.
pub fn verify_checked_groups(
    summary: &ProjectionSummary,
    report: &GapRankingReport,
) -> Result<(), String> {
    let mut seen_oracle_ids = BTreeSet::new();
    let mut lowered = 0usize;
    let mut blocked_native = 0usize;
    let mut blocked_upstream = 0usize;
    let mut commander_legal = 0usize;
    let mut strict_validation_failed = 0usize;

    for card in &summary.cards {
        if !seen_oracle_ids.insert(card.oracle_id.as_str()) {
            return Err(format!("duplicate oracle_id in projection: {}", card.oracle_id));
        }
        if card.commander_legal {
            commander_legal += 1;
        }
        if !card.strict_issues.is_empty() {
            strict_validation_failed += 1;
        }
        match card.status {
            CardStatus::Lowered => {
                if !card.strict_issues.is_empty()
                    || card.card_issue.is_some()
                    || card
                        .findings
                        .iter()
                        .any(|finding| finding.status != CardStatus::Lowered)
                {
                    return Err(format!(
                        "lowered card {} retains unresolved issues or non-lowered findings",
                        card.oracle_id
                    ));
                }
                lowered += 1;
            }
            CardStatus::BlockedNative => blocked_native += 1,
            CardStatus::BlockedUpstream => blocked_upstream += 1,
        }
    }

    if summary.cards.len() != summary.cards_total {
        return Err(format!(
            "summary.cards.len() ({}) != summary.cards_total ({})",
            summary.cards.len(),
            summary.cards_total
        ));
    }
    if summary.cards_total != report.cards_checked {
        return Err(format!(
            "summary.cards_total ({}) != report.cards_checked ({})",
            summary.cards_total, report.cards_checked
        ));
    }
    if summary.lowered != lowered
        || summary.blocked_native != blocked_native
        || summary.blocked_upstream != blocked_upstream
        || summary.strict_validation_failed != strict_validation_failed
    {
        return Err("summary counts disagree with projected card rows".to_owned());
    }
    if report.lowered != lowered
        || report.blocked_native != blocked_native
        || report.blocked_upstream != blocked_upstream
        || report.commander_legal_checked != commander_legal
    {
        return Err("report counts disagree with projected card rows".to_owned());
    }
    if report.lowered + report.blocked_native + report.blocked_upstream != report.cards_checked {
        return Err(format!(
            "partition invariant failed: {} + {} + {} != {}",
            report.lowered, report.blocked_native, report.blocked_upstream, report.cards_checked
        ));
    }
    if report.single_rejected_ability_cards
        + report.multi_rejected_ability_cards
        + report.card_level_only_blocks
        != report.blocked_native
    {
        return Err(format!(
            "blocked_native invariant failed: {} + {} + {} != {}",
            report.single_rejected_ability_cards,
            report.multi_rejected_ability_cards,
            report.card_level_only_blocks,
            report.blocked_native
        ));
    }

    for entry in report
        .all_reasons
        .iter()
        .chain(&report.solo_reasons)
        .chain(&report.only_card_level)
    {
        if entry.distinct_cards > report.blocked_native || entry.solo_cards > entry.distinct_cards {
            return Err(format!(
                "invalid reason counts for {:?}: distinct={}, solo={}, blocked_native={}",
                entry.reason, entry.distinct_cards, entry.solo_cards, report.blocked_native
            ));
        }
    }

    for entry in report.behaviors.iter().chain(&report.solo_behaviors) {
        if entry.distinct_cards > report.blocked_native || entry.solo_cards > entry.distinct_cards {
            return Err(format!(
                "invalid behavior counts for ({}, {}): distinct={}, solo={}, blocked_native={}",
                entry.event, entry.template, entry.distinct_cards, entry.solo_cards, report.blocked_native
            ));
        }
    }

    for entry in &report.capabilities {
        if entry.strict_rejected_direct > report.blocked_native
            || entry.strict_only_rejection > entry.strict_rejected_direct
        {
            return Err(format!(
                "invalid capability counts for {:?}: direct={}, only={}, blocked_native={}",
                entry.capability,
                entry.strict_rejected_direct,
                entry.strict_only_rejection,
                report.blocked_native
            ));
        }
    }

    let expected_summary_sha = compute_summary_sha256(summary);
    if summary.sha256 != expected_summary_sha {
        return Err(format!(
            "summary sha256 mismatch: expected {expected_summary_sha}, got {}",
            summary.sha256
        ));
    }

    let expected_report_sha = compute_report_sha256(report);
    if report.report_sha256 != expected_report_sha {
        return Err(format!(
            "report sha256 mismatch: expected {expected_report_sha}, got {}",
            report.report_sha256
        ));
    }

    Ok(())
}

fn compute_report_sha256(report: &GapRankingReport) -> String {
    let mut payload =
        serde_json::to_value(report).expect("GapRankingReport serializes cleanly to JSON");
    if let Some(object) = payload.as_object_mut() {
        object.remove("report_sha256");
    }
    canonical_sha256_hex(&payload)
}
