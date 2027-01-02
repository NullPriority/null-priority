//! Deterministic gap-ranking, solo-template breakdown, regression diffs, and
//! checked-group invariant verification.

use np_lowering::lowering::CardStatus;
use crate::project::{
    ProjectedCardRow, ProjectionSummary, canonical_sha256_hex, compute_summary_sha256,
};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

const MAX_SAMPLE_ORACLE_IDS: usize = 10;
const MAX_TOP_SOLO_TEMPLATES: usize = 25;

/// Aggregated refusal reason ranked across distinct `blocked_native` cards.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub struct RefusalRankEntry {
    pub reason: String,
    pub distinct_cards: usize,
    pub solo_cards: usize,
    #[serde(default)]
    pub shared_cards: usize,
    #[serde(default)]
    pub commander_legal_distinct_cards: usize,
    #[serde(default)]
    pub commander_legal_solo_cards: usize,
    #[serde(default)]
    pub commander_legal_shared_cards: usize,
    #[serde(default)]
    pub upstream_cards: usize,
    #[serde(default)]
    pub commander_legal_upstream_cards: usize,
    pub sample_oracle_ids: Vec<String>,
}

/// Aggregated ability behavior shape matching `rank_native_gaps` fields.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub struct BehaviorRankEntry {
    pub event: String,
    pub template: String,
    pub effect_ops: Vec<String>,
    pub handler_ids: Vec<String>,
    pub distinct_cards: usize,
    pub solo_cards: usize,
    #[serde(default)]
    pub shared_cards: usize,
    #[serde(default)]
    pub commander_legal_distinct_cards: usize,
    #[serde(default)]
    pub commander_legal_solo_cards: usize,
    #[serde(default)]
    pub commander_legal_shared_cards: usize,
}

/// Solo-blocker template breakdown ranked by single-gap card impact.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub struct TemplateRankEntry {
    pub template: String,
    pub distinct_cards: usize,
    pub solo_cards: usize,
    #[serde(default)]
    pub shared_cards: usize,
    pub commander_legal_distinct_cards: usize,
    pub commander_legal_solo_cards: usize,
    #[serde(default)]
    pub commander_legal_shared_cards: usize,
    pub sample_oracle_ids: Vec<String>,
}

/// Card-level-only rejection grouping (cards with zero rejected ability findings).
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub struct CardLevelGroupEntry {
    pub category: String,
    pub distinct_cards: usize,
    pub solo_cards: usize,
    #[serde(default)]
    pub shared_cards: usize,
    #[serde(default)]
    pub commander_legal_distinct_cards: usize,
    #[serde(default)]
    pub commander_legal_solo_cards: usize,
    pub sample_oracle_ids: Vec<String>,
}

/// Partition and rejection-bucket counts for a cohort (`all_cards` or `commander_legal`).
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub struct GroupBreakdown {
    pub cards_checked: usize,
    pub lowered: usize,
    pub blocked_native: usize,
    pub blocked_upstream: usize,
    pub single_rejected_ability_cards: usize,
    pub multi_rejected_ability_cards: usize,
    pub card_level_only_blocks: usize,
    #[serde(default)]
    pub solo_native_cards: usize,
    #[serde(default)]
    pub shared_native_cards: usize,
    #[serde(default)]
    pub upstream_only_cards: usize,
    #[serde(default)]
    pub mixed_native_upstream_cards: usize,
    #[serde(default)]
    pub solo_upstream_cards: usize,
    #[serde(default)]
    pub shared_upstream_cards: usize,
    #[serde(default)]
    pub card_level_upstream_blocks: usize,
    #[serde(default)]
    pub strict_validation_failed: usize,
    pub card_level_groups: Vec<CardLevelGroupEntry>,
}

/// Shared capability dependency counts across rejected `blocked_native` cards.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub struct CapabilityDemandEntry {
    pub capability: String,
    pub strict_rejected_direct: usize,
    pub strict_only_rejection: usize,
    #[serde(default)]
    pub strict_shared_rejection: usize,
    #[serde(default)]
    pub commander_legal_direct: usize,
    #[serde(default)]
    pub commander_legal_only_rejection: usize,
    #[serde(default)]
    pub upstream_direct: usize,
    #[serde(default)]
    pub commander_legal_upstream_direct: usize,
}

/// Full gap-ranking report reconciled against `ProjectionSummary`.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub struct GapRankingReport {
    pub cards_checked: usize,
    pub commander_legal_checked: usize,
    pub lowered: usize,
    pub blocked_native: usize,
    pub blocked_upstream: usize,
    pub single_rejected_ability_cards: usize,
    pub multi_rejected_ability_cards: usize,
    pub card_level_only_blocks: usize,
    #[serde(default)]
    pub mixed_native_upstream_cards: usize,
    pub all_cards: GroupBreakdown,
    pub commander_legal: GroupBreakdown,
    pub all_reasons: Vec<RefusalRankEntry>,
    pub solo_reasons: Vec<RefusalRankEntry>,
    #[serde(default)]
    pub upstream_reasons: Vec<RefusalRankEntry>,
    pub only_card_level: Vec<RefusalRankEntry>,
    pub behaviors: Vec<BehaviorRankEntry>,
    pub solo_behaviors: Vec<BehaviorRankEntry>,
    pub solo_templates: Vec<TemplateRankEntry>,
    pub capabilities: Vec<CapabilityDemandEntry>,
    pub report_sha256: String,
}

/// One card transition reported in a baseline-to-current regression diff.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub struct DiffCardEntry {
    pub oracle_id: String,
    pub name: String,
    pub commander_legal: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub baseline_status: Option<CardStatus>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub current_status: Option<CardStatus>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub reason: Option<String>,
}

/// Exact card-level delta comparing a baseline projection against the current run.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub struct ProjectionDiff {
    pub baseline_sha256: String,
    pub current_sha256: String,
    pub baseline_cards: usize,
    pub current_cards: usize,
    pub baseline_lowered: usize,
    pub current_lowered: usize,
    pub net_delta: isize,
    pub newly_lowered_count: usize,
    pub regressed_count: usize,
    pub still_blocked_count: usize,
    pub added_cards_count: usize,
    pub removed_cards_count: usize,
    pub newly_lowered: Vec<DiffCardEntry>,
    pub regressed: Vec<DiffCardEntry>,
    pub still_blocked: Vec<DiffCardEntry>,
    pub added_cards: Vec<DiffCardEntry>,
    pub removed_cards: Vec<DiffCardEntry>,
    /// Top remaining solo-blocker templates in the current run ranked by `solo_cards`.
    pub top_unblocked_solo_templates: Vec<TemplateRankEntry>,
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
    commander_legal_distinct_cards: usize,
    commander_legal_solo_cards: usize,
    upstream_cards: usize,
    commander_legal_upstream_cards: usize,
    sample_oracle_ids: BTreeSet<String>,
}

impl ReasonAccumulator {
    fn record(&mut self, oracle_id: &str, solo: bool, commander_legal: bool) {
        self.distinct_cards += 1;
        if solo {
            self.solo_cards += 1;
        }
        if commander_legal {
            self.commander_legal_distinct_cards += 1;
            if solo {
                self.commander_legal_solo_cards += 1;
            }
        }
        if self.sample_oracle_ids.len() < MAX_SAMPLE_ORACLE_IDS {
            self.sample_oracle_ids.insert(oracle_id.to_owned());
        }
    }

    fn record_upstream(&mut self, oracle_id: &str, commander_legal: bool) {
        self.upstream_cards += 1;
        if commander_legal {
            self.commander_legal_upstream_cards += 1;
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
            shared_cards: self.distinct_cards.saturating_sub(self.solo_cards),
            commander_legal_distinct_cards: self.commander_legal_distinct_cards,
            commander_legal_solo_cards: self.commander_legal_solo_cards,
            commander_legal_shared_cards: self
                .commander_legal_distinct_cards
                .saturating_sub(self.commander_legal_solo_cards),
            upstream_cards: self.upstream_cards,
            commander_legal_upstream_cards: self.commander_legal_upstream_cards,
            sample_oracle_ids: self.sample_oracle_ids.into_iter().collect(),
        }
    }

    fn into_card_level_group(self, category: String) -> CardLevelGroupEntry {
        CardLevelGroupEntry {
            category,
            distinct_cards: self.distinct_cards,
            solo_cards: self.solo_cards,
            shared_cards: self.distinct_cards.saturating_sub(self.solo_cards),
            commander_legal_distinct_cards: self.commander_legal_distinct_cards,
            commander_legal_solo_cards: self.commander_legal_solo_cards,
            sample_oracle_ids: self.sample_oracle_ids.into_iter().collect(),
        }
    }
}

#[derive(Default)]
struct BehaviorAccumulator {
    distinct_cards: usize,
    solo_cards: usize,
    commander_legal_distinct_cards: usize,
    commander_legal_solo_cards: usize,
}

impl BehaviorAccumulator {
    fn record(&mut self, solo: bool, commander_legal: bool) {
        self.distinct_cards += 1;
        if solo {
            self.solo_cards += 1;
        }
        if commander_legal {
            self.commander_legal_distinct_cards += 1;
            if solo {
                self.commander_legal_solo_cards += 1;
            }
        }
    }

    fn into_entry(self, key: BehaviorKey) -> BehaviorRankEntry {
        BehaviorRankEntry {
            event: key.event,
            template: key.template,
            effect_ops: key.effect_ops,
            handler_ids: key.handler_ids,
            distinct_cards: self.distinct_cards,
            solo_cards: self.solo_cards,
            shared_cards: self.distinct_cards.saturating_sub(self.solo_cards),
            commander_legal_distinct_cards: self.commander_legal_distinct_cards,
            commander_legal_solo_cards: self.commander_legal_solo_cards,
            commander_legal_shared_cards: self
                .commander_legal_distinct_cards
                .saturating_sub(self.commander_legal_solo_cards),
        }
    }
}

#[derive(Default)]
struct CapabilityAccumulator {
    strict_rejected_direct: usize,
    strict_only_rejection: usize,
    commander_legal_direct: usize,
    commander_legal_only_rejection: usize,
    upstream_direct: usize,
    commander_legal_upstream_direct: usize,
}

impl CapabilityAccumulator {
    fn record_native(&mut self, solo: bool, commander_legal: bool) {
        self.strict_rejected_direct += 1;
        if solo {
            self.strict_only_rejection += 1;
        }
        if commander_legal {
            self.commander_legal_direct += 1;
            if solo {
                self.commander_legal_only_rejection += 1;
            }
        }
    }

    fn record_upstream(&mut self, commander_legal: bool) {
        self.upstream_direct += 1;
        if commander_legal {
            self.commander_legal_upstream_direct += 1;
        }
    }

    fn into_entry(self, capability: String) -> CapabilityDemandEntry {
        CapabilityDemandEntry {
            capability,
            strict_rejected_direct: self.strict_rejected_direct,
            strict_only_rejection: self.strict_only_rejection,
            strict_shared_rejection: self
                .strict_rejected_direct
                .saturating_sub(self.strict_only_rejection),
            commander_legal_direct: self.commander_legal_direct,
            commander_legal_only_rejection: self.commander_legal_only_rejection,
            upstream_direct: self.upstream_direct,
            commander_legal_upstream_direct: self.commander_legal_upstream_direct,
        }
    }
}

#[derive(Default)]
struct TemplateAccumulator {
    distinct_cards: usize,
    solo_cards: usize,
    commander_legal_distinct_cards: usize,
    commander_legal_solo_cards: usize,
    sample_oracle_ids: BTreeSet<String>,
}

impl TemplateAccumulator {
    fn record(&mut self, oracle_id: &str, solo: bool, commander_legal: bool) {
        self.distinct_cards += 1;
        if solo {
            self.solo_cards += 1;
        }
        if commander_legal {
            self.commander_legal_distinct_cards += 1;
            if solo {
                self.commander_legal_solo_cards += 1;
            }
        }
        if self.sample_oracle_ids.len() < MAX_SAMPLE_ORACLE_IDS {
            self.sample_oracle_ids.insert(oracle_id.to_owned());
        }
    }

    fn into_entry(self, template: String) -> TemplateRankEntry {
        TemplateRankEntry {
            template,
            distinct_cards: self.distinct_cards,
            solo_cards: self.solo_cards,
            shared_cards: self.distinct_cards.saturating_sub(self.solo_cards),
            commander_legal_distinct_cards: self.commander_legal_distinct_cards,
            commander_legal_solo_cards: self.commander_legal_solo_cards,
            commander_legal_shared_cards: self
                .commander_legal_distinct_cards
                .saturating_sub(self.commander_legal_solo_cards),
            sample_oracle_ids: self.sample_oracle_ids.into_iter().collect(),
        }
    }
}

#[derive(Default)]
struct CohortAccumulator {
    cards_checked: usize,
    lowered: usize,
    blocked_native: usize,
    blocked_upstream: usize,
    single_rejected_ability_cards: usize,
    multi_rejected_ability_cards: usize,
    card_level_only_blocks: usize,
    upstream_only_cards: usize,
    mixed_native_upstream_cards: usize,
    solo_upstream_cards: usize,
    shared_upstream_cards: usize,
    card_level_upstream_blocks: usize,
    strict_validation_failed: usize,
    card_level_groups: BTreeMap<String, ReasonAccumulator>,
}

impl CohortAccumulator {
    fn into_breakdown(self) -> GroupBreakdown {
        let mut card_level_groups: Vec<CardLevelGroupEntry> = self
            .card_level_groups
            .into_iter()
            .map(|(category, acc)| acc.into_card_level_group(category))
            .collect();
        card_level_groups.sort_by(|left, right| {
            right
                .distinct_cards
                .cmp(&left.distinct_cards)
                .then_with(|| right.solo_cards.cmp(&left.solo_cards))
                .then_with(|| left.category.cmp(&right.category))
        });
        GroupBreakdown {
            cards_checked: self.cards_checked,
            lowered: self.lowered,
            blocked_native: self.blocked_native,
            blocked_upstream: self.blocked_upstream,
            single_rejected_ability_cards: self.single_rejected_ability_cards,
            multi_rejected_ability_cards: self.multi_rejected_ability_cards,
            card_level_only_blocks: self.card_level_only_blocks,
            solo_native_cards: self.single_rejected_ability_cards,
            shared_native_cards: self.multi_rejected_ability_cards,
            upstream_only_cards: self.upstream_only_cards,
            mixed_native_upstream_cards: self.mixed_native_upstream_cards,
            solo_upstream_cards: self.solo_upstream_cards,
            shared_upstream_cards: self.shared_upstream_cards,
            card_level_upstream_blocks: self.card_level_upstream_blocks,
            strict_validation_failed: self.strict_validation_failed,
            card_level_groups,
        }
    }
}

fn classify_card_level_reason(reason: &str) -> &'static str {
    let lower = reason.to_ascii_lowercase();
    if lower.contains("layout") || lower.contains("face structure") {
        "layout_or_face"
    } else if lower.contains("kindred") || lower.contains("tribal") {
        "card_type_kindred"
    } else if lower.contains("supertype") {
        "supertype"
    } else if lower.contains("mana price") || lower.contains("mana cost") {
        "mana_cost"
    } else if lower.contains("color identity") || lower.contains("mana color") {
        "color_identity"
    } else if lower.contains("planeswalker") || lower.contains("battle") || lower.contains("saga") {
        "card_form_schema"
    } else if lower.contains("residual")
        || lower.contains("arbiter")
        || lower.contains("trust level")
    {
        "residual_or_arbiter"
    } else if lower.contains("card type") {
        "card_type_combination"
    } else if lower.contains("derivative") || lower.contains("token") || lower.contains("serialize")
    {
        "strict_validation"
    } else {
        "other_card_level"
    }
}

/// Rank native lowering gaps from a `ProjectionSummary` with exact distinct
/// Oracle ID deduplication, `commander_legal` vs all-cards separation,
/// card-level-only grouping, solo-blocker template breakdown, and deterministic sorting.
pub fn rank_projection(summary: &ProjectionSummary) -> GapRankingReport {
    let mut seen_oracle_ids = BTreeSet::new();
    let mut all_cohort = CohortAccumulator::default();
    let mut legal_cohort = CohortAccumulator::default();

    let mut all_reason_map: BTreeMap<String, ReasonAccumulator> = BTreeMap::new();
    let mut upstream_reason_map: BTreeMap<String, ReasonAccumulator> = BTreeMap::new();
    let mut card_level_map: BTreeMap<String, ReasonAccumulator> = BTreeMap::new();
    let mut behavior_map: BTreeMap<BehaviorKey, BehaviorAccumulator> = BTreeMap::new();
    let mut template_map: BTreeMap<String, TemplateAccumulator> = BTreeMap::new();
    let mut capability_map: BTreeMap<String, CapabilityAccumulator> = BTreeMap::new();

    for card in &summary.cards {
        if !seen_oracle_ids.insert(card.oracle_id.as_str()) {
            continue;
        }
        all_cohort.cards_checked += 1;
        if card.commander_legal {
            legal_cohort.cards_checked += 1;
        }
        if !card.strict_issues.is_empty() {
            all_cohort.strict_validation_failed += 1;
            if card.commander_legal {
                legal_cohort.strict_validation_failed += 1;
            }
        }
        match card.status {
            CardStatus::Lowered => {
                all_cohort.lowered += 1;
                if card.commander_legal {
                    legal_cohort.lowered += 1;
                }
                continue;
            }
            CardStatus::BlockedUpstream => {
                all_cohort.blocked_upstream += 1;
                if card.commander_legal {
                    legal_cohort.blocked_upstream += 1;
                }
                let native_rejected = card
                    .findings
                    .iter()
                    .filter(|finding| finding.status == CardStatus::BlockedNative)
                    .count();
                let upstream_findings: Vec<_> = card
                    .findings
                    .iter()
                    .filter(|finding| finding.status == CardStatus::BlockedUpstream)
                    .collect();
                if native_rejected > 0 {
                    all_cohort.mixed_native_upstream_cards += 1;
                    if card.commander_legal {
                        legal_cohort.mixed_native_upstream_cards += 1;
                    }
                } else {
                    all_cohort.upstream_only_cards += 1;
                    if card.commander_legal {
                        legal_cohort.upstream_only_cards += 1;
                    }
                    match upstream_findings.len() {
                        0 => {
                            all_cohort.card_level_upstream_blocks += 1;
                            if card.commander_legal {
                                legal_cohort.card_level_upstream_blocks += 1;
                            }
                        }
                        1 => {
                            all_cohort.solo_upstream_cards += 1;
                            if card.commander_legal {
                                legal_cohort.solo_upstream_cards += 1;
                            }
                        }
                        _ => {
                            all_cohort.shared_upstream_cards += 1;
                            if card.commander_legal {
                                legal_cohort.shared_upstream_cards += 1;
                            }
                        }
                    }
                }
                let mut up_reasons = BTreeSet::new();
                let mut up_capabilities = BTreeSet::new();
                if upstream_findings.is_empty() {
                    let reason = card
                        .card_issue
                        .as_deref()
                        .filter(|s| !s.is_empty())
                        .unwrap_or("unspecified upstream rejection")
                        .to_owned();
                    up_reasons.insert(reason);
                } else {
                    for finding in &upstream_findings {
                        let reason = finding
                            .reason
                            .as_deref()
                            .filter(|s| !s.is_empty())
                            .unwrap_or("unspecified upstream rejection")
                            .to_owned();
                        up_reasons.insert(reason);
                        for capability in &finding.capabilities {
                            up_capabilities.insert(capability.clone());
                        }
                    }
                }
                for reason in up_reasons {
                    upstream_reason_map
                        .entry(reason)
                        .or_default()
                        .record_upstream(&card.oracle_id, card.commander_legal);
                }
                for capability in up_capabilities {
                    capability_map
                        .entry(capability)
                        .or_default()
                        .record_upstream(card.commander_legal);
                }
                continue;
            }
            CardStatus::BlockedNative => {
                all_cohort.blocked_native += 1;
                if card.commander_legal {
                    legal_cohort.blocked_native += 1;
                }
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
            0 => {
                all_cohort.card_level_only_blocks += 1;
                if card.commander_legal {
                    legal_cohort.card_level_only_blocks += 1;
                }
            }
            1 => {
                all_cohort.single_rejected_ability_cards += 1;
                if card.commander_legal {
                    legal_cohort.single_rejected_ability_cards += 1;
                }
            }
            _ => {
                all_cohort.multi_rejected_ability_cards += 1;
                if card.commander_legal {
                    legal_cohort.multi_rejected_ability_cards += 1;
                }
            }
        }

        let mut card_reasons = BTreeSet::new();
        let mut card_behaviors = BTreeSet::new();
        let mut card_templates = BTreeSet::new();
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
            let mut card_categories = BTreeSet::new();
            for reason in only_reasons {
                let category = if !card.strict_issues.is_empty()
                    && card.card_issue.as_deref() == card.strict_issues.first().map(String::as_str)
                {
                    "strict_validation"
                } else {
                    classify_card_level_reason(&reason)
                };
                card_categories.insert(category.to_owned());
                card_level_map.entry(reason.clone()).or_default().record(
                    &card.oracle_id,
                    solo_card_level,
                    card.commander_legal,
                );
                card_reasons.insert(reason);
            }
            let solo_category = card_categories.len() == 1;
            for category in card_categories {
                all_cohort
                    .card_level_groups
                    .entry(category.clone())
                    .or_default()
                    .record(&card.oracle_id, solo_category, card.commander_legal);
                if card.commander_legal {
                    legal_cohort
                        .card_level_groups
                        .entry(category)
                        .or_default()
                        .record(&card.oracle_id, solo_category, true);
                }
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

                let template = finding.template_id.clone().unwrap_or_default();
                card_templates.insert(template.clone());

                let key = BehaviorKey {
                    event: finding.event.clone(),
                    template,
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
            all_reason_map.entry(reason).or_default().record(
                &card.oracle_id,
                is_single_ability,
                card.commander_legal,
            );
        }

        for template in card_templates {
            template_map.entry(template).or_default().record(
                &card.oracle_id,
                is_single_ability,
                card.commander_legal,
            );
        }

        for key in card_behaviors {
            behavior_map
                .entry(key)
                .or_default()
                .record(is_single_ability, card.commander_legal);
        }

        for capability in card_capabilities {
            capability_map
                .entry(capability)
                .or_default()
                .record_native(is_single_ability, card.commander_legal);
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

    let mut upstream_reasons: Vec<RefusalRankEntry> = upstream_reason_map
        .into_iter()
        .map(|(reason, acc)| acc.into_entry(reason))
        .collect();
    upstream_reasons.sort_by(|left, right| {
        right
            .upstream_cards
            .cmp(&left.upstream_cards)
            .then_with(|| {
                right
                    .commander_legal_upstream_cards
                    .cmp(&left.commander_legal_upstream_cards)
            })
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
        .map(|(key, acc)| acc.into_entry(key))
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

    let mut solo_templates: Vec<TemplateRankEntry> = template_map
        .into_iter()
        .filter(|(_, acc)| acc.solo_cards > 0)
        .map(|(template, acc)| acc.into_entry(template))
        .collect();
    solo_templates.sort_by(|left, right| {
        right
            .solo_cards
            .cmp(&left.solo_cards)
            .then_with(|| right.distinct_cards.cmp(&left.distinct_cards))
            .then_with(|| {
                right
                    .commander_legal_solo_cards
                    .cmp(&left.commander_legal_solo_cards)
            })
            .then_with(|| left.template.cmp(&right.template))
    });

    let mut capabilities: Vec<CapabilityDemandEntry> = capability_map
        .into_iter()
        .map(|(capability, acc)| acc.into_entry(capability))
        .collect();
    capabilities.sort_by(|left, right| {
        right
            .strict_rejected_direct
            .cmp(&left.strict_rejected_direct)
            .then_with(|| right.strict_only_rejection.cmp(&left.strict_only_rejection))
            .then_with(|| right.upstream_direct.cmp(&left.upstream_direct))
            .then_with(|| left.capability.cmp(&right.capability))
    });

    let all_cards = all_cohort.into_breakdown();
    let commander_legal = legal_cohort.into_breakdown();

    let mut report = GapRankingReport {
        cards_checked: all_cards.cards_checked,
        commander_legal_checked: commander_legal.cards_checked,
        lowered: all_cards.lowered,
        blocked_native: all_cards.blocked_native,
        blocked_upstream: all_cards.blocked_upstream,
        single_rejected_ability_cards: all_cards.single_rejected_ability_cards,
        multi_rejected_ability_cards: all_cards.multi_rejected_ability_cards,
        card_level_only_blocks: all_cards.card_level_only_blocks,
        mixed_native_upstream_cards: all_cards.mixed_native_upstream_cards,
        all_cards,
        commander_legal,
        all_reasons,
        solo_reasons,
        upstream_reasons,
        only_card_level,
        behaviors,
        solo_behaviors,
        solo_templates,
        capabilities,
        report_sha256: String::new(),
    };
    report.report_sha256 = compute_report_sha256(&report);
    report
}

/// Compare a baseline `ProjectionSummary` against the current run without silently
/// dropping any added, removed, newly lowered, regressed, or still-blocked card.
pub fn diff_summaries(
    baseline: &ProjectionSummary,
    current: &ProjectionSummary,
    current_report: &GapRankingReport,
) -> Result<ProjectionDiff, String> {
    let mut base_map: BTreeMap<&str, &ProjectedCardRow> = BTreeMap::new();
    for card in &baseline.cards {
        if base_map.insert(card.oracle_id.as_str(), card).is_some() {
            return Err(format!(
                "duplicate oracle_id in baseline projection: {}",
                card.oracle_id
            ));
        }
    }

    let mut curr_map: BTreeMap<&str, &ProjectedCardRow> = BTreeMap::new();
    for card in &current.cards {
        if curr_map.insert(card.oracle_id.as_str(), card).is_some() {
            return Err(format!(
                "duplicate oracle_id in current projection: {}",
                card.oracle_id
            ));
        }
    }

    let all_ids: BTreeSet<&str> = base_map
        .keys()
        .copied()
        .chain(curr_map.keys().copied())
        .collect();

    let mut newly_lowered = Vec::new();
    let mut regressed = Vec::new();
    let mut still_blocked = Vec::new();
    let mut added_cards = Vec::new();
    let mut removed_cards = Vec::new();
    let mut baseline_lowered = 0usize;
    let mut current_lowered = 0usize;

    for id in all_ids {
        match (base_map.get(id).copied(), curr_map.get(id).copied()) {
            (Some(base), Some(curr)) => {
                if base.status == CardStatus::Lowered {
                    baseline_lowered += 1;
                }
                if curr.status == CardStatus::Lowered {
                    current_lowered += 1;
                }
                match (base.status, curr.status) {
                    (CardStatus::Lowered, CardStatus::Lowered) => {}
                    (_, CardStatus::Lowered) => newly_lowered.push(DiffCardEntry {
                        oracle_id: curr.oracle_id.clone(),
                        name: curr.name.clone(),
                        commander_legal: curr.commander_legal,
                        baseline_status: Some(base.status),
                        current_status: Some(curr.status),
                        reason: base.card_issue.clone(),
                    }),
                    (CardStatus::Lowered, _) => regressed.push(DiffCardEntry {
                        oracle_id: curr.oracle_id.clone(),
                        name: curr.name.clone(),
                        commander_legal: curr.commander_legal,
                        baseline_status: Some(base.status),
                        current_status: Some(curr.status),
                        reason: curr.card_issue.clone(),
                    }),
                    (_, _) => still_blocked.push(DiffCardEntry {
                        oracle_id: curr.oracle_id.clone(),
                        name: curr.name.clone(),
                        commander_legal: curr.commander_legal,
                        baseline_status: Some(base.status),
                        current_status: Some(curr.status),
                        reason: curr.card_issue.clone(),
                    }),
                }
            }
            (None, Some(curr)) => {
                if curr.status == CardStatus::Lowered {
                    current_lowered += 1;
                }
                added_cards.push(DiffCardEntry {
                    oracle_id: curr.oracle_id.clone(),
                    name: curr.name.clone(),
                    commander_legal: curr.commander_legal,
                    baseline_status: None,
                    current_status: Some(curr.status),
                    reason: curr.card_issue.clone(),
                });
            }
            (Some(base), None) => {
                if base.status == CardStatus::Lowered {
                    baseline_lowered += 1;
                }
                removed_cards.push(DiffCardEntry {
                    oracle_id: base.oracle_id.clone(),
                    name: base.name.clone(),
                    commander_legal: base.commander_legal,
                    baseline_status: Some(base.status),
                    current_status: None,
                    reason: base.card_issue.clone(),
                });
            }
            (None, None) => unreachable!("id came from base_map union curr_map"),
        }
    }

    let top_unblocked_solo_templates = current_report
        .solo_templates
        .iter()
        .take(MAX_TOP_SOLO_TEMPLATES)
        .cloned()
        .collect();

    Ok(ProjectionDiff {
        baseline_sha256: baseline.sha256.clone(),
        current_sha256: current.sha256.clone(),
        baseline_cards: base_map.len(),
        current_cards: curr_map.len(),
        baseline_lowered,
        current_lowered,
        net_delta: current_lowered as isize - baseline_lowered as isize,
        newly_lowered_count: newly_lowered.len(),
        regressed_count: regressed.len(),
        still_blocked_count: still_blocked.len(),
        added_cards_count: added_cards.len(),
        removed_cards_count: removed_cards.len(),
        newly_lowered,
        regressed,
        still_blocked,
        added_cards,
        removed_cards,
        top_unblocked_solo_templates,
    })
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
    let mut legal_lowered = 0usize;
    let mut legal_blocked_native = 0usize;
    let mut legal_blocked_upstream = 0usize;
    let mut legal_single = 0usize;
    let mut legal_multi = 0usize;
    let mut legal_card_level = 0usize;
    let mut strict_validation_failed = 0usize;

    for card in &summary.cards {
        if !seen_oracle_ids.insert(card.oracle_id.as_str()) {
            return Err(format!(
                "duplicate oracle_id in projection: {}",
                card.oracle_id
            ));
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
                if card.commander_legal {
                    legal_lowered += 1;
                }
            }
            CardStatus::BlockedNative => {
                blocked_native += 1;
                if card.commander_legal {
                    legal_blocked_native += 1;
                    let rejected_count = card
                        .findings
                        .iter()
                        .filter(|finding| finding.status != CardStatus::Lowered)
                        .count();
                    match rejected_count {
                        0 => legal_card_level += 1,
                        1 => legal_single += 1,
                        _ => legal_multi += 1,
                    }
                }
            }
            CardStatus::BlockedUpstream => {
                blocked_upstream += 1;
                if card.commander_legal {
                    legal_blocked_upstream += 1;
                }
            }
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
    if report.all_cards.cards_checked != report.cards_checked
        || report.all_cards.lowered != report.lowered
        || report.all_cards.blocked_native != report.blocked_native
        || report.all_cards.blocked_upstream != report.blocked_upstream
        || report.all_cards.single_rejected_ability_cards != report.single_rejected_ability_cards
        || report.all_cards.multi_rejected_ability_cards != report.multi_rejected_ability_cards
        || report.all_cards.card_level_only_blocks != report.card_level_only_blocks
    {
        return Err("report.all_cards breakdown disagrees with top-level report counts".to_owned());
    }
    if report.commander_legal.cards_checked != commander_legal
        || report.commander_legal.lowered != legal_lowered
        || report.commander_legal.blocked_native != legal_blocked_native
        || report.commander_legal.blocked_upstream != legal_blocked_upstream
        || report.commander_legal.single_rejected_ability_cards != legal_single
        || report.commander_legal.multi_rejected_ability_cards != legal_multi
        || report.commander_legal.card_level_only_blocks != legal_card_level
    {
        return Err(
            "report.commander_legal breakdown disagrees with projected card rows".to_owned(),
        );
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
    if report.commander_legal.lowered
        + report.commander_legal.blocked_native
        + report.commander_legal.blocked_upstream
        != report.commander_legal.cards_checked
    {
        return Err(format!(
            "commander_legal partition invariant failed: {} + {} + {} != {}",
            report.commander_legal.lowered,
            report.commander_legal.blocked_native,
            report.commander_legal.blocked_upstream,
            report.commander_legal.cards_checked
        ));
    }
    if report.commander_legal.single_rejected_ability_cards
        + report.commander_legal.multi_rejected_ability_cards
        + report.commander_legal.card_level_only_blocks
        != report.commander_legal.blocked_native
    {
        return Err(format!(
            "commander_legal blocked_native invariant failed: {} + {} + {} != {}",
            report.commander_legal.single_rejected_ability_cards,
            report.commander_legal.multi_rejected_ability_cards,
            report.commander_legal.card_level_only_blocks,
            report.commander_legal.blocked_native
        ));
    }
    if report.commander_legal.cards_checked > report.all_cards.cards_checked
        || report.commander_legal.lowered > report.all_cards.lowered
        || report.commander_legal.blocked_native > report.all_cards.blocked_native
        || report.commander_legal.blocked_upstream > report.all_cards.blocked_upstream
    {
        return Err("commander_legal counts exceed all_cards counts".to_owned());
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
                entry.event,
                entry.template,
                entry.distinct_cards,
                entry.solo_cards,
                report.blocked_native
            ));
        }
    }

    for entry in &report.solo_templates {
        if entry.solo_cards == 0
            || entry.distinct_cards > report.blocked_native
            || entry.solo_cards > entry.distinct_cards
            || entry.commander_legal_distinct_cards > entry.distinct_cards
            || entry.commander_legal_solo_cards > entry.solo_cards
            || entry.commander_legal_solo_cards > entry.commander_legal_distinct_cards
            || entry.commander_legal_distinct_cards > report.commander_legal.blocked_native
        {
            return Err(format!(
                "invalid solo_template counts for {:?}: distinct={}, solo={}, legal_distinct={}, legal_solo={}",
                entry.template,
                entry.distinct_cards,
                entry.solo_cards,
                entry.commander_legal_distinct_cards,
                entry.commander_legal_solo_cards
            ));
        }
    }

    for (label, cohort) in [
        ("all_cards", &report.all_cards),
        ("commander_legal", &report.commander_legal),
    ] {
        if cohort.solo_native_cards != cohort.single_rejected_ability_cards
            || cohort.shared_native_cards != cohort.multi_rejected_ability_cards
        {
            return Err(format!(
                "{label} native solo/shared counts disagree with single/multi ability counts"
            ));
        }
        if cohort.upstream_only_cards + cohort.mixed_native_upstream_cards
            != cohort.blocked_upstream
        {
            return Err(format!(
                "{label} upstream partition invariant failed: {} + {} != {}",
                cohort.upstream_only_cards,
                cohort.mixed_native_upstream_cards,
                cohort.blocked_upstream
            ));
        }
        if cohort.solo_upstream_cards
            + cohort.shared_upstream_cards
            + cohort.card_level_upstream_blocks
            != cohort.upstream_only_cards
        {
            return Err(format!(
                "{label} upstream_only invariant failed: {} + {} + {} != {}",
                cohort.solo_upstream_cards,
                cohort.shared_upstream_cards,
                cohort.card_level_upstream_blocks,
                cohort.upstream_only_cards
            ));
        }
        for group in &cohort.card_level_groups {
            if group.distinct_cards > cohort.card_level_only_blocks
                || group.solo_cards > group.distinct_cards
                || group.solo_cards + group.shared_cards != group.distinct_cards
                || group.commander_legal_solo_cards > group.commander_legal_distinct_cards
                || group.commander_legal_distinct_cards > group.distinct_cards
            {
                return Err(format!(
                    "invalid {label} card-level group {:?}: distinct={}, solo={}, shared={}, card_level_only={}",
                    group.category,
                    group.distinct_cards,
                    group.solo_cards,
                    group.shared_cards,
                    cohort.card_level_only_blocks
                ));
            }
        }
    }

    if report.mixed_native_upstream_cards != report.all_cards.mixed_native_upstream_cards {
        return Err(
            "report.mixed_native_upstream_cards disagrees with all_cards breakdown".to_owned(),
        );
    }

    for entry in &report.upstream_reasons {
        if entry.distinct_cards != 0
            || entry.solo_cards != 0
            || entry.shared_cards != 0
            || entry.upstream_cards > report.blocked_upstream
            || entry.commander_legal_upstream_cards > entry.upstream_cards
            || entry.commander_legal_upstream_cards > report.commander_legal.blocked_upstream
        {
            return Err(format!(
                "invalid upstream_reason counts for {:?}: upstream={}, legal_upstream={}, blocked_upstream={}",
                entry.reason,
                entry.upstream_cards,
                entry.commander_legal_upstream_cards,
                report.blocked_upstream
            ));
        }
    }

    for entry in report
        .all_reasons
        .iter()
        .chain(&report.solo_reasons)
        .chain(&report.only_card_level)
    {
        if entry.solo_cards + entry.shared_cards != entry.distinct_cards
            || entry.commander_legal_solo_cards + entry.commander_legal_shared_cards
                != entry.commander_legal_distinct_cards
            || entry.commander_legal_distinct_cards > entry.distinct_cards
            || entry.commander_legal_solo_cards > entry.solo_cards
        {
            return Err(format!("invalid reason breakdown for {:?}", entry.reason));
        }
    }

    for entry in report.behaviors.iter().chain(&report.solo_behaviors) {
        if entry.solo_cards + entry.shared_cards != entry.distinct_cards
            || entry.commander_legal_solo_cards + entry.commander_legal_shared_cards
                != entry.commander_legal_distinct_cards
            || entry.commander_legal_distinct_cards > entry.distinct_cards
            || entry.commander_legal_solo_cards > entry.solo_cards
        {
            return Err(format!(
                "invalid behavior breakdown for ({}, {})",
                entry.event, entry.template
            ));
        }
    }

    for entry in &report.solo_templates {
        if entry.solo_cards + entry.shared_cards != entry.distinct_cards
            || entry.commander_legal_solo_cards + entry.commander_legal_shared_cards
                != entry.commander_legal_distinct_cards
        {
            return Err(format!(
                "invalid solo_template shared counts for {:?}",
                entry.template
            ));
        }
    }

    for entry in &report.capabilities {
        if entry.strict_rejected_direct > report.blocked_native
            || entry.strict_only_rejection > entry.strict_rejected_direct
            || entry.strict_only_rejection + entry.strict_shared_rejection
                != entry.strict_rejected_direct
            || entry.commander_legal_only_rejection > entry.commander_legal_direct
            || entry.commander_legal_direct > entry.strict_rejected_direct
            || entry.upstream_direct > report.blocked_upstream
            || entry.commander_legal_upstream_direct > entry.upstream_direct
        {
            return Err(format!(
                "invalid capability counts for {:?}: direct={}, only={}, shared={}, upstream={}, blocked_native={}",
                entry.capability,
                entry.strict_rejected_direct,
                entry.strict_only_rejection,
                entry.strict_shared_rejection,
                entry.upstream_direct,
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

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering::lowering::AbilityFinding;
    use crate::project::{ProjectedCardRow, classify_blocker};

    fn finding(status: CardStatus, template: Option<&str>, reason: Option<&str>) -> AbilityFinding {
        AbilityFinding {
            key: "ab:0".to_owned(),
            ability_id: "ab:0".to_owned(),
            face_id: Some("front".to_owned()),
            line: Some(1),
            event: "resolve".to_owned(),
            active_zone: "stack".to_owned(),
            template_id: template.map(str::to_owned),
            capabilities: vec!["cap.a".to_owned()],
            effect_ops: vec!["draw".to_owned()],
            handler_ids: vec!["h1".to_owned()],
            status,
            native_kind: None,
            native_ops: Vec::new(),
            keywords: Vec::new(),
            qualified_keyword_tags: Vec::new(),
            nonfunctional_ability_word: None,
            reason: reason.map(str::to_owned),
        }
    }

    fn row(
        oracle_id: &str,
        commander_legal: bool,
        status: CardStatus,
        card_issue: Option<&str>,
        findings: Vec<AbilityFinding>,
    ) -> ProjectedCardRow {
        let rejected_native_count = findings
            .iter()
            .filter(|finding| finding.status == CardStatus::BlockedNative)
            .count();
        let rejected_upstream_count = findings
            .iter()
            .filter(|finding| finding.status == CardStatus::BlockedUpstream)
            .count();
        let (card_level_only, blocker_class) =
            classify_blocker(status, rejected_native_count, rejected_upstream_count);
        ProjectedCardRow {
            oracle_id: oracle_id.to_owned(),
            name: format!("Card {oracle_id}"),
            commander_legal,
            status,
            card_issue: card_issue.map(str::to_owned),
            findings,
            strict_issues: Vec::new(),
            definition_sha256: (status == CardStatus::Lowered).then(|| "abc".to_owned()),
            sticker_sheet: None,
            derivative_count: 0,
            rejected_native_count,
            rejected_upstream_count,
            card_level_only,
            blocker_class,
        }
    }

    fn make_summary(mut cards: Vec<ProjectedCardRow>) -> ProjectionSummary {
        cards.sort_by(|a, b| a.oracle_id.cmp(&b.oracle_id));
        let lowered = cards
            .iter()
            .filter(|c| c.status == CardStatus::Lowered)
            .count();
        let blocked_native = cards
            .iter()
            .filter(|c| c.status == CardStatus::BlockedNative)
            .count();
        let blocked_upstream = cards
            .iter()
            .filter(|c| c.status == CardStatus::BlockedUpstream)
            .count();
        let mut summary = ProjectionSummary {
            schema_version: 6,
            profile: "commander_review".to_owned(),
            cards_total: cards.len(),
            lowered,
            blocked_native,
            blocked_upstream,
            strict_validation_failed: 0,
            sha256: String::new(),
            cards,
        };
        summary.sha256 = compute_summary_sha256(&summary);
        summary
    }

    #[test]
    fn ranks_solo_templates_card_level_groups_and_commander_legal_separation() {
        let summary = make_summary(vec![
            row("001", true, CardStatus::Lowered, None, vec![]),
            row(
                "002",
                true,
                CardStatus::BlockedNative,
                Some("missing template"),
                vec![finding(
                    CardStatus::BlockedNative,
                    Some("tpl-solo"),
                    Some("unsupported draw"),
                )],
            ),
            row(
                "003",
                false,
                CardStatus::BlockedNative,
                Some("missing template"),
                vec![finding(
                    CardStatus::BlockedNative,
                    Some("tpl-solo"),
                    Some("unsupported draw"),
                )],
            ),
            row(
                "004",
                true,
                CardStatus::BlockedNative,
                Some("unsupported printed card layout or face structure (\"transform\")"),
                vec![],
            ),
            row(
                "005",
                false,
                CardStatus::BlockedUpstream,
                Some("requires arbiter"),
                vec![],
            ),
        ]);

        let report = rank_projection(&summary);
        verify_checked_groups(&summary, &report).expect("checked groups must pass");

        assert_eq!(report.all_cards.cards_checked, 5);
        assert_eq!(report.commander_legal.cards_checked, 3);
        assert_eq!(report.commander_legal.lowered, 1);
        assert_eq!(report.commander_legal.blocked_native, 2);
        assert_eq!(report.commander_legal.single_rejected_ability_cards, 1);
        assert_eq!(report.commander_legal.card_level_only_blocks, 1);
        assert_eq!(report.all_cards.card_level_groups.len(), 1);
        assert_eq!(
            report.all_cards.card_level_groups[0].category,
            "layout_or_face"
        );

        assert_eq!(report.solo_templates.len(), 1);
        let tpl = &report.solo_templates[0];
        assert_eq!(tpl.template, "tpl-solo");
        assert_eq!(tpl.distinct_cards, 2);
        assert_eq!(tpl.solo_cards, 2);
        assert_eq!(tpl.shared_cards, 0);
        assert_eq!(tpl.commander_legal_distinct_cards, 1);
        assert_eq!(tpl.commander_legal_solo_cards, 1);
        assert_eq!(tpl.commander_legal_shared_cards, 0);
        assert_eq!(report.all_cards.solo_native_cards, 2);
        assert_eq!(report.commander_legal.solo_native_cards, 1);
        assert_eq!(report.all_cards.shared_native_cards, 0);
        assert_eq!(report.all_cards.upstream_only_cards, 1);
        assert_eq!(report.all_cards.card_level_upstream_blocks, 1);
        assert_eq!(report.all_cards.mixed_native_upstream_cards, 0);
        assert_eq!(report.upstream_reasons.len(), 1);
        assert_eq!(report.upstream_reasons[0].upstream_cards, 1);
        assert_eq!(report.capabilities[0].commander_legal_direct, 1);
        assert_eq!(report.capabilities[0].commander_legal_only_rejection, 1);
    }

    #[test]
    fn verify_checked_groups_rejects_tampered_counts_and_hashes() {
        let summary = make_summary(vec![row("001", true, CardStatus::Lowered, None, vec![])]);
        let report = rank_projection(&summary);
        verify_checked_groups(&summary, &report).unwrap();

        let mut bad_report = report.clone();
        bad_report.lowered = 0;
        assert!(verify_checked_groups(&summary, &bad_report).is_err());

        let mut bad_summary = summary.clone();
        bad_summary.sha256 = "0".repeat(64);
        assert!(verify_checked_groups(&bad_summary, &report).is_err());
    }

    #[test]
    fn diff_summaries_tracks_every_transition_without_silent_drops() {
        let baseline = make_summary(vec![
            row("001", true, CardStatus::Lowered, None, vec![]),
            row(
                "002",
                true,
                CardStatus::BlockedNative,
                Some("old gap"),
                vec![finding(
                    CardStatus::BlockedNative,
                    Some("tpl-a"),
                    Some("old gap"),
                )],
            ),
            row(
                "003",
                false,
                CardStatus::BlockedNative,
                Some("still gap"),
                vec![finding(
                    CardStatus::BlockedNative,
                    Some("tpl-b"),
                    Some("still gap"),
                )],
            ),
            row("004", true, CardStatus::Lowered, None, vec![]),
        ]);
        let current = make_summary(vec![
            row(
                "001",
                true,
                CardStatus::BlockedNative,
                Some("regressed gap"),
                vec![finding(
                    CardStatus::BlockedNative,
                    Some("tpl-reg"),
                    Some("regressed gap"),
                )],
            ),
            row("002", true, CardStatus::Lowered, None, vec![]),
            row(
                "003",
                false,
                CardStatus::BlockedNative,
                Some("still gap"),
                vec![finding(
                    CardStatus::BlockedNative,
                    Some("tpl-b"),
                    Some("still gap"),
                )],
            ),
            row("005", true, CardStatus::Lowered, None, vec![]),
        ]);

        let current_report = rank_projection(&current);
        verify_checked_groups(&current, &current_report).unwrap();
        let diff = diff_summaries(&baseline, &current, &current_report).unwrap();

        assert_eq!(diff.baseline_cards, 4);
        assert_eq!(diff.current_cards, 4);
        assert_eq!(diff.baseline_lowered, 2);
        assert_eq!(diff.current_lowered, 2);
        assert_eq!(diff.net_delta, 0);
        assert_eq!(diff.newly_lowered_count, 1);
        assert_eq!(diff.newly_lowered[0].oracle_id, "002");
        assert_eq!(diff.regressed_count, 1);
        assert_eq!(diff.regressed[0].oracle_id, "001");
        assert_eq!(diff.still_blocked_count, 1);
        assert_eq!(diff.still_blocked[0].oracle_id, "003");
        assert_eq!(diff.added_cards_count, 1);
        assert_eq!(diff.added_cards[0].oracle_id, "005");
        assert_eq!(diff.removed_cards_count, 1);
        assert_eq!(diff.removed_cards[0].oracle_id, "004");
        assert_eq!(diff.top_unblocked_solo_templates.len(), 2);
    }

    #[test]
    fn diff_summaries_rejects_duplicate_oracle_ids() {
        let mut baseline = make_summary(vec![row("001", true, CardStatus::Lowered, None, vec![])]);
        baseline
            .cards
            .push(row("001", true, CardStatus::Lowered, None, vec![]));
        let current = make_summary(vec![row("001", true, CardStatus::Lowered, None, vec![])]);
        let report = rank_projection(&current);
        assert!(diff_summaries(&baseline, &current, &report).is_err());
    }
}
