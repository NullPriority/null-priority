//! Shared chooser ordering. Domain owners supply only actually applicable
//! typed rule applications for the current rewritten tree. Domain mutation
//! reducers are not repeated here.

use super::{EventError, EventId, ModifierId};
use crate::game::artifacts::{
    AbilityId, CardType, Keyword, ManaColor, TokenCreationReplacementRule,
    TokenReplacementController, TokenReplacementEffect, TokenReplacementFilter,
    TokenReplacementQuantity, TokenReplacementSpec,
};
use crate::game::state::{ObjectRef, SeatId};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

pub(super) fn require_nonzero_event(
    event: EventId,
    message: &'static str,
) -> Result<(), EventError> {
    if event.0 == 0 {
        return Err(EventError::Invalid(message));
    }
    Ok(())
}

pub(super) fn apnap_ranks(
    apnap: &[SeatId],
    duplicate_message: &'static str,
) -> Result<BTreeMap<SeatId, usize>, EventError> {
    let ranks: BTreeMap<_, _> = apnap
        .iter()
        .copied()
        .enumerate()
        .map(|(index, seat)| (seat, index))
        .collect();
    if ranks.len() != apnap.len() {
        return Err(EventError::Invalid(duplicate_message));
    }
    Ok(ranks)
}

#[derive(Clone, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(deny_unknown_fields)]
pub struct EventPath {
    pub root: EventId,
    pub members: Vec<u16>,
}

impl EventPath {
    fn contains(&self, child: &Self) -> bool {
        self.root == child.root
            && self.members.len() < child.members.len()
            && child.members.starts_with(&self.members)
    }
}

/// CR 616 classes are ordered within an event, before the affected entity
/// selects between rules of the first available class.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ReplacementClass {
    SelfReplacement,
    EntersControl,
    EntersCopy,
    EntersBackFace,
    Other,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum IntrinsicRule {
    CommanderDestination,
}

#[derive(Clone, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum RuleOccurrence {
    Artifact {
        provider: ObjectRef,
        ability: AbilityId,
    },
    Modifier {
        id: ModifierId,
    },
    Receipt {
        event: EventId,
    },
    Intrinsic {
        subject: ObjectRef,
        rule: IntrinsicRule,
    },
}

#[derive(Clone, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Application {
    pub event: EventPath,
    pub rule: RuleOccurrence,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Candidate {
    pub application: Application,
    pub affected: SeatId,
    pub class: ReplacementClass,
    pub optional: bool,
    /// Same value only when these event members compete for one finite use.
    pub shared_use: Option<RuleOccurrence>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ReplacementChoice {
    Apply,
    Decline,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Selection {
    pub actor: SeatId,
    pub application: Application,
    pub choice: ReplacementChoice,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ReplacementOffer {
    pub actor: SeatId,
    /// When two roots or members can compete for a shared use, both appear
    /// with their own still-applicable choices. This is not a preselected row.
    pub choices: Vec<Selection>,
}

impl ReplacementOffer {
    pub fn forced(&self) -> Option<&Selection> {
        let [selection] = self.choices.as_slice() else {
            return None;
        };
        (selection.choice == ReplacementChoice::Apply).then_some(selection)
    }

    pub fn accepts(&self, selection: &Selection) -> bool {
        self.actor == selection.actor && self.choices.contains(selection)
    }
}

/// Accepted decisions are a typed replay prefix. A continuation retains this
/// sequence alongside its own immutable proposals, and re-derives every
/// current offer against the exact staged state before further work.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(transparent)]
pub struct AcceptedReplacementChoices(Vec<Selection>);

impl AcceptedReplacementChoices {
    pub fn selections(&self) -> &[Selection] {
        &self.0
    }

    pub fn applied(&self) -> Result<BTreeSet<Application>, EventError> {
        let mut applied = BTreeSet::new();
        for selected in &self.0 {
            require_nonzero_event(
                selected.application.event.root,
                "replacement history contains a zero event ID",
            )?;
            if !applied.insert(selected.application.clone()) {
                return Err(EventError::Invalid(
                    "replacement history repeats an exact application",
                ));
            }
        }
        Ok(applied)
    }

    /// `offer` is the actual re-derived current domain offer. The reply
    /// cannot supply or replace it.
    pub fn accept(
        &mut self,
        offer: &ReplacementOffer,
        selected: Selection,
    ) -> Result<(), EventError> {
        if !offer.accepts(&selected) || self.applied()?.contains(&selected.application) {
            return Err(EventError::Invalid(
                "replacement answer is stale or belongs to another actor",
            ));
        }
        self.0.push(selected);
        Ok(())
    }
}
/// Keep only the next chooser, exact event paths, and current choices.
/// After a checked apply/decline, the domain rewrites its current payload and
/// recomputes this function; active targets and APNAP are never frozen from
/// the hypothetical pre-redirect candidate.
pub fn next_offer(
    candidates: impl IntoIterator<Item = Candidate>,
    apnap: &[SeatId],
    applied: &BTreeSet<Application>,
) -> Result<Option<ReplacementOffer>, EventError> {
    let ranks = apnap_ranks(apnap, "replacement APNAP order repeats a seat")?;
    let mut unique = BTreeSet::new();
    let mut by_event = BTreeMap::<EventPath, Vec<Candidate>>::new();
    for candidate in candidates {
        require_nonzero_event(
            candidate.application.event.root,
            "replacement has no live affected event or seat",
        )?;
        if !ranks.contains_key(&candidate.affected) {
            return Err(EventError::Invalid(
                "replacement has no live affected event or seat",
            ));
        }
        if applied.contains(&candidate.application) {
            continue;
        }
        if !unique.insert(candidate.application.clone()) {
            return Err(EventError::Invalid(
                "replacement repeats an applicable rule occurrence",
            ));
        }
        by_event
            .entry(candidate.application.event.clone())
            .or_default()
            .push(candidate);
    }

    let paths: Vec<_> = by_event.keys().cloned().collect();
    by_event.retain(|event, _| !paths.iter().any(|parent| parent.contains(event)));
    for candidates in by_event.values_mut() {
        let Some(first) = candidates.first() else {
            continue;
        };
        let actor = first.affected;
        if candidates
            .iter()
            .any(|candidate| candidate.affected != actor)
        {
            return Err(EventError::Invalid(
                "one rewritten event has conflicting affected seats",
            ));
        }
        let earliest = candidates
            .iter()
            .map(|candidate| candidate.class)
            .min()
            .unwrap_or(ReplacementClass::Other);
        candidates.retain(|candidate| candidate.class == earliest);
        candidates.sort_by(|left, right| left.application.rule.cmp(&right.application.rule));
    }

    let Some((first_path, first)) = by_event
        .iter()
        .min_by_key(|(path, rules)| (ranks[&rules[0].affected], *path))
    else {
        return Ok(None);
    };
    let actor = first[0].affected;
    let resources: BTreeSet<_> = first
        .iter()
        .filter_map(|candidate| candidate.shared_use.as_ref())
        .collect();
    let mut choices = Vec::new();
    for (path, rules) in &by_event {
        if path != first_path
            && (rules[0].affected != actor
                || !rules.iter().any(|candidate| {
                    candidate
                        .shared_use
                        .as_ref()
                        .is_some_and(|use_id| resources.contains(use_id))
                }))
        {
            continue;
        }
        for rule in rules {
            choices.push(Selection {
                actor,
                application: rule.application.clone(),
                choice: ReplacementChoice::Apply,
            });
            if rule.optional {
                choices.push(Selection {
                    actor,
                    application: rule.application.clone(),
                    choice: ReplacementChoice::Decline,
                });
            }
        }
    }
    Ok(Some(ReplacementOffer { actor, choices }))
}

/// Typed resume tags for all `replacement.order` continuations.
/// Mirrors `quorune/replacement/replay.py` so APNAP and CR 616.1 ordering
/// stay uniform across every blocked resume shape with fail-closed validation.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ReplacementResumeKind {
    CombatDamage,
    CombatTokenAftermath,
    ConditionalReturn,
    DrawDiscardOrMill,
    DrawDredgeMill,
    DrawLibraryChoiceMove,
    FaceUpCopy,
    LandEntry,
    ManaPayment,
    OpeningHandEntry,
    PriorityActionCost,
    ResolvingEntry,
    ScheduledDrawResult,
    Semantic,
    SemanticCounterCompletion,
    SemanticIntentCompletion,
    SemanticPreparation,
    SpecialDiscard,
    StateBasedDestruction,
    StateBasedZoneChange,
    TokenCreation,
    TurnBoundarySkip,
    TurnCounterAction,
    TurnStartSkip,
}

impl ReplacementResumeKind {
    pub const ALL: [Self; 24] = [
        Self::CombatDamage,
        Self::CombatTokenAftermath,
        Self::ConditionalReturn,
        Self::DrawDiscardOrMill,
        Self::DrawDredgeMill,
        Self::DrawLibraryChoiceMove,
        Self::FaceUpCopy,
        Self::LandEntry,
        Self::ManaPayment,
        Self::OpeningHandEntry,
        Self::PriorityActionCost,
        Self::ResolvingEntry,
        Self::ScheduledDrawResult,
        Self::Semantic,
        Self::SemanticCounterCompletion,
        Self::SemanticIntentCompletion,
        Self::SemanticPreparation,
        Self::SpecialDiscard,
        Self::StateBasedDestruction,
        Self::StateBasedZoneChange,
        Self::TokenCreation,
        Self::TurnBoundarySkip,
        Self::TurnCounterAction,
        Self::TurnStartSkip,
    ];

    pub fn tag(self) -> &'static str {
        match self {
            Self::CombatDamage => "combat_damage",
            Self::CombatTokenAftermath => "combat_token_aftermath",
            Self::ConditionalReturn => "conditional_return",
            Self::DrawDiscardOrMill => "draw_discard_or_mill",
            Self::DrawDredgeMill => "draw_dredge_mill",
            Self::DrawLibraryChoiceMove => "draw_library_choice_move",
            Self::FaceUpCopy => "face_up_copy",
            Self::LandEntry => "land_entry",
            Self::ManaPayment => "mana_payment",
            Self::OpeningHandEntry => "opening_hand_entry",
            Self::PriorityActionCost => "priority_action_cost",
            Self::ResolvingEntry => "resolving_entry",
            Self::ScheduledDrawResult => "scheduled_draw_result",
            Self::Semantic => "semantic",
            Self::SemanticCounterCompletion => "semantic_counter_completion",
            Self::SemanticIntentCompletion => "semantic_intent_completion",
            Self::SemanticPreparation => "semantic_preparation",
            Self::SpecialDiscard => "special_discard",
            Self::StateBasedDestruction => "state_based_destruction",
            Self::StateBasedZoneChange => "state_based_zone_change",
            Self::TokenCreation => "token_creation",
            Self::TurnBoundarySkip => "turn_boundary_skip",
            Self::TurnCounterAction => "turn_counter_action",
            Self::TurnStartSkip => "turn_start_skip",
        }
    }

    pub fn from_tag(tag: &str) -> Result<Self, EventError> {
        Self::ALL
            .into_iter()
            .find(|kind| kind.tag() == tag)
            .ok_or(EventError::Unsupported(
                "unknown replacement.order resume tag",
            ))
    }

    pub fn is_draw_resume(self) -> bool {
        matches!(
            self,
            Self::DrawDiscardOrMill
                | Self::DrawDredgeMill
                | Self::DrawLibraryChoiceMove
                | Self::ScheduledDrawResult
        )
    }

    pub fn is_turn_skip_resume(self) -> bool {
        matches!(self, Self::TurnBoundarySkip | Self::TurnStartSkip)
    }

    pub fn is_entry_resume(self) -> bool {
        matches!(
            self,
            Self::CombatTokenAftermath
                | Self::ConditionalReturn
                | Self::FaceUpCopy
                | Self::LandEntry
                | Self::OpeningHandEntry
                | Self::ResolvingEntry
                | Self::Semantic
                | Self::SemanticIntentCompletion
                | Self::SemanticPreparation
                | Self::StateBasedZoneChange
        )
    }

    pub fn is_semantic_resume(self) -> bool {
        matches!(
            self,
            Self::Semantic
                | Self::SemanticCounterCompletion
                | Self::SemanticIntentCompletion
                | Self::SemanticPreparation
        )
    }

    pub fn is_state_based_resume(self) -> bool {
        matches!(
            self,
            Self::StateBasedDestruction | Self::StateBasedZoneChange
        )
    }

    pub fn is_damage_resume(self) -> bool {
        matches!(self, Self::CombatDamage | Self::CombatTokenAftermath)
    }

    pub fn allows_damage_proposal_ids(self) -> bool {
        matches!(
            self,
            Self::Semantic | Self::CombatDamage | Self::ManaPayment
        )
    }

    pub fn allows_completed_choice(self) -> bool {
        matches!(
            self,
            Self::SemanticIntentCompletion | Self::ConditionalReturn
        )
    }

    /// CR 616 classes allowed for this resume kind. Entry-specific classes
    /// (`EntersControl`, `EntersCopy`, `EntersBackFace`) are rejected on
    /// non-entry events so ordering never silently falls back.
    pub fn allowed_classes(self) -> &'static [ReplacementClass] {
        const ENTRY_CLASSES: &[ReplacementClass] = &[
            ReplacementClass::SelfReplacement,
            ReplacementClass::EntersControl,
            ReplacementClass::EntersCopy,
            ReplacementClass::EntersBackFace,
            ReplacementClass::Other,
        ];
        const GENERAL_CLASSES: &[ReplacementClass] = &[
            ReplacementClass::SelfReplacement,
            ReplacementClass::Other,
        ];
        if self.is_entry_resume() {
            ENTRY_CLASSES
        } else {
            GENERAL_CLASSES
        }
    }
}

/// Persisted header tying a suspended `replacement.order` continuation to its
/// exact resume kind, root event, current chooser, and accepted replay prefix.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementResumeTarget {
    pub kind: ReplacementResumeKind,
    pub root_event: EventId,
    pub actor: SeatId,
    pub accepted: AcceptedReplacementChoices,
}

impl ReplacementResumeTarget {
    pub fn new(
        kind: ReplacementResumeKind,
        root_event: EventId,
        actor: SeatId,
    ) -> Result<Self, EventError> {
        require_nonzero_event(
            root_event,
            "replacement resume target requires a real root event",
        )?;
        Ok(Self {
            kind,
            root_event,
            actor,
            accepted: AcceptedReplacementChoices::default(),
        })
    }

    pub fn validate_against_candidates(
        &self,
        candidates: &[Candidate],
        apnap: &[SeatId],
    ) -> Result<Option<ReplacementOffer>, EventError> {
        validate_resume_candidates(self.kind, self.root_event, candidates)?;
        for selected in self.accepted.selections() {
            if selected.application.event.root != self.root_event {
                return Err(EventError::Invalid(
                    "replacement resume history belongs to another root event",
                ));
            }
        }
        let applied = self.accepted.applied()?;
        let offer = next_offer(candidates.iter().cloned(), apnap, &applied)?;
        if let Some(current) = &offer
            && current.actor != self.actor
        {
            return Err(EventError::Invalid(
                "replacement resume actor differs from current APNAP chooser",
            ));
        }
        Ok(offer)
    }

    pub fn validate_selection(&self, selection: &Selection) -> Result<(), EventError> {
        if selection.actor != self.actor
            || selection.application.event.root != self.root_event
        {
            return Err(EventError::Invalid(
                "replacement resume selection belongs to another root event or actor",
            ));
        }
        Ok(())
    }

    pub fn accept_and_advance(
        &mut self,
        offer: &ReplacementOffer,
        selected: Selection,
    ) -> Result<(), EventError> {
        if offer.actor != self.actor {
            return Err(EventError::Invalid(
                "replacement resume selection belongs to another root event or actor",
            ));
        }
        self.validate_selection(&selected)?;
        self.accepted.accept(offer, selected)
    }
}

/// Orders distinct applicable events by affected-player APNAP order (CR 616.1),
/// breaking ties by exact `EventPath`. Rejects conflicting affected seats on
/// the same rewritten event.
pub fn order_affected_events(
    candidates: impl IntoIterator<Item = Candidate>,
    apnap: &[SeatId],
) -> Result<Vec<EventPath>, EventError> {
    let ranks = apnap_ranks(apnap, "replacement APNAP order repeats a seat")?;
    let mut actors = BTreeMap::<EventPath, SeatId>::new();
    for candidate in candidates {
        require_nonzero_event(
            candidate.application.event.root,
            "replacement has no live affected event or seat",
        )?;
        if !ranks.contains_key(&candidate.affected) {
            return Err(EventError::Invalid(
                "replacement has no live affected event or seat",
            ));
        }
        if let Some(&prior) = actors.get(&candidate.application.event)
            && prior != candidate.affected
        {
            return Err(EventError::Invalid(
                "one rewritten event has conflicting affected seats",
            ));
        }
        actors.insert(candidate.application.event, candidate.affected);
    }
    let mut ordered: Vec<_> = actors.into_iter().collect();
    ordered.sort_by(|(left_path, left_actor), (right_path, right_actor)| {
        (ranks[left_actor], left_path).cmp(&(ranks[right_actor], right_path))
    });
    Ok(ordered.into_iter().map(|(path, _)| path).collect())
}

/// Rejects candidates targeting a different root event or using a CR 616 class
/// disallowed for `kind`.
pub fn validate_resume_candidates(
    kind: ReplacementResumeKind,
    root_event: EventId,
    candidates: &[Candidate],
) -> Result<(), EventError> {
    require_nonzero_event(root_event, "replacement resume requires a real root event")?;
    let allowed = kind.allowed_classes();
    for candidate in candidates {
        if candidate.application.event.root != root_event {
            return Err(EventError::Invalid(
                "replacement resume candidate belongs to another root event",
            ));
        }
        if !allowed.contains(&candidate.class) {
            return Err(EventError::Invalid(
                "replacement resume candidate uses a disallowed CR 616 class",
            ));
        }
    }
    Ok(())
}

/// Computes the next APNAP / CR 616 offer after enforcing resume-kind
/// invariants on every candidate.
pub fn next_offer_for_resume(
    kind: ReplacementResumeKind,
    root_event: EventId,
    candidates: impl IntoIterator<Item = Candidate>,
    apnap: &[SeatId],
    applied: &BTreeSet<Application>,
) -> Result<Option<ReplacementOffer>, EventError> {
    let collected: Vec<_> = candidates.into_iter().collect();
    validate_resume_candidates(kind, root_event, &collected)?;
    next_offer(collected, apnap, applied)
}

/// Identifies whether a token-batch entry still carries an original caller
/// descriptor or a descriptor introduced/replaced by a CR 614 token replacement.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum TokenDescriptor {
    Original(usize),
    Replaced(TokenReplacementSpec),
}

/// One proposed group of identical tokens sharing a recipient controller inside
/// a single CR 614 token-creation event.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct TokenBatchEntry {
    pub controller: SeatId,
    pub descriptor: TokenDescriptor,
    pub count: u32,
    pub card_types: Vec<CardType>,
    pub subtypes: Vec<String>,
}

/// Active battlefield static token-creation replacement rule with source provenance.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct TokenReplacementRuleRef {
    pub provider: ObjectRef,
    pub provider_controller: SeatId,
    pub ability: AbilityId,
    pub rule: TokenCreationReplacementRule,
}

/// Player selection for `TokenReplacementEffect::ChooseCreatureDefinition`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TokenCreatureChoice {
    Cat,
    Dog,
}

/// Outcome of applying CR 614 / 616 token-creation replacements to a batch.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum TokenBatchOutcome {
    Applied {
        entries: Vec<TokenBatchEntry>,
        applied: BTreeSet<Application>,
    },
    NeedsCreatureChoice {
        offer: ReplacementOffer,
        entries: Vec<TokenBatchEntry>,
        applied: BTreeSet<Application>,
    },
}

fn predefined_artifact_token_spec(subtype: &str) -> Result<TokenReplacementSpec, EventError> {
    let spec = crate::game::artifacts::token::predefined_ability_token_by_subtype(subtype)
        .ok_or(EventError::Invalid(
            "unknown predefined artifact token subtype",
        ))?;
    let mut chars = spec.subtype.chars();
    let name = match chars.next() {
        Some(first) => format!("{}{} Token", first.to_ascii_uppercase(), chars.as_str()),
        None => {
            return Err(EventError::Invalid(
                "predefined artifact token subtype is empty",
            ));
        }
    };
    Ok(TokenReplacementSpec {
        name,
        card_types: spec.card_types.to_vec(),
        subtypes: vec![spec.subtype.to_string()],
        colors: Vec::new(),
        keywords: Vec::new(),
        power: None,
        toughness: None,
        ability_profile: Some(spec.profile.to_string()),
    })
}

pub fn creature_choice_token_spec(choice: TokenCreatureChoice) -> TokenReplacementSpec {
    match choice {
        TokenCreatureChoice::Cat => TokenReplacementSpec {
            name: "Cat Token".to_string(),
            card_types: vec![CardType::Creature],
            subtypes: vec!["cat".to_string()],
            colors: vec![ManaColor::Green],
            keywords: vec![Keyword::Haste],
            power: Some(2),
            toughness: Some(2),
            ability_profile: None,
        },
        TokenCreatureChoice::Dog => TokenReplacementSpec {
            name: "Dog Token".to_string(),
            card_types: vec![CardType::Creature],
            subtypes: vec!["dog".to_string()],
            colors: vec![ManaColor::Green],
            keywords: vec![Keyword::Vigilance],
            power: Some(3),
            toughness: Some(1),
            ability_profile: None,
        },
    }
}

fn entry_matches_token_filter(entry: &TokenBatchEntry, filter: &TokenReplacementFilter) -> bool {
    filter
        .types_all
        .iter()
        .all(|required| entry.card_types.contains(required))
        && filter.subtypes_all.iter().all(|required| {
            entry
                .subtypes
                .iter()
                .any(|sub| sub.eq_ignore_ascii_case(required))
        })
}

fn is_predefined_clue_food_treasure(entry: &TokenBatchEntry) -> bool {
    entry.card_types.contains(&CardType::Artifact)
        && entry.subtypes.iter().any(|sub| {
            sub.eq_ignore_ascii_case("clue")
                || sub.eq_ignore_ascii_case("food")
                || sub.eq_ignore_ascii_case("treasure")
        })
}

fn rule_applies_to_seat(
    rule_ref: &TokenReplacementRuleRef,
    is_effect: bool,
    seat: SeatId,
    entries: &[TokenBatchEntry],
) -> bool {
    if rule_ref.rule.filter.effect_generated && !is_effect {
        return false;
    }
    if rule_ref.rule.filter.controller == TokenReplacementController::SourceController
        && rule_ref.provider_controller != seat
    {
        return false;
    }
    let require_cft = matches!(
        rule_ref.rule.effect,
        TokenReplacementEffect::ReplacePredefinedArtifactSet
    );
    entries.iter().any(|entry| {
        entry.count > 0
            && entry.controller == seat
            && entry_matches_token_filter(entry, &rule_ref.rule.filter)
            && (!require_cft || is_predefined_clue_food_treasure(entry))
    })
}

/// Apply active token-creation replacement effects to a proposed batch in CR
/// 614 / 616.1 order. Each `(event_path, provider, ability)` occurrence is
/// recorded in `applied` so a replacement never reapplies to its own output.
pub fn apply_token_creation_replacements(
    root_event: EventId,
    is_effect: bool,
    initial_entries: Vec<TokenBatchEntry>,
    rules: &[TokenReplacementRuleRef],
    apnap: &[SeatId],
    prior_applied: &BTreeSet<Application>,
    creature_choices: &BTreeMap<Application, Option<TokenCreatureChoice>>,
) -> Result<TokenBatchOutcome, EventError> {
    require_nonzero_event(
        root_event,
        "token creation replacement requires a real root event",
    )?;
    let ranks = apnap_ranks(apnap, "replacement APNAP order repeats a seat")?;
    let mut entries: Vec<TokenBatchEntry> = initial_entries
        .into_iter()
        .filter(|entry| entry.count > 0)
        .collect();
    let mut applied = prior_applied.clone();
    if entries.is_empty() || rules.is_empty() {
        return Ok(TokenBatchOutcome::Applied { entries, applied });
    }
    for entry in &entries {
        if !ranks.contains_key(&entry.controller) {
            return Err(EventError::Invalid(
                "token creation entry controller is not in APNAP order",
            ));
        }
    }

    loop {
        let mut candidates = Vec::new();
        let mut lookup = BTreeMap::<Application, &TokenReplacementRuleRef>::new();
        for &seat in apnap {
            let path = EventPath {
                root: root_event,
                members: vec![seat.0],
            };
            for rule_ref in rules {
                if !rule_applies_to_seat(rule_ref, is_effect, seat, &entries) {
                    continue;
                }
                let application = Application {
                    event: path.clone(),
                    rule: RuleOccurrence::Artifact {
                        provider: rule_ref.provider,
                        ability: rule_ref.ability.clone(),
                    },
                };
                if applied.contains(&application) {
                    continue;
                }
                if lookup.insert(application.clone(), rule_ref).is_some() {
                    return Err(EventError::Invalid(
                        "replacement repeats an applicable rule occurrence",
                    ));
                }
                candidates.push(Candidate {
                    application,
                    affected: seat,
                    class: ReplacementClass::Other,
                    optional: matches!(
                        rule_ref.rule.effect,
                        TokenReplacementEffect::ChooseCreatureDefinition
                    ),
                    shared_use: None,
                });
            }
        }

        let Some(offer) = next_offer_for_resume(
            ReplacementResumeKind::TokenCreation,
            root_event,
            candidates,
            apnap,
            &applied,
        )?
        else {
            return Ok(TokenBatchOutcome::Applied { entries, applied });
        };

        let first = offer.choices[0].clone();
        let Some(rule_ref) = lookup.get(&first.application).copied() else {
            return Err(EventError::Invalid(
                "token replacement offer references an unknown rule",
            ));
        };
        let actor = offer.actor;

        match &rule_ref.rule.effect {
            TokenReplacementEffect::ChooseCreatureDefinition => {
                let Some(decision) = creature_choices.get(&first.application) else {
                    return Ok(TokenBatchOutcome::NeedsCreatureChoice {
                        offer,
                        entries,
                        applied,
                    });
                };
                applied.insert(first.application);
                if let Some(choice) = decision {
                    let spec = creature_choice_token_spec(*choice);
                    for entry in &mut entries {
                        if entry.controller == actor
                            && entry_matches_token_filter(entry, &rule_ref.rule.filter)
                        {
                            entry.descriptor = TokenDescriptor::Replaced(spec.clone());
                            entry.card_types = spec.card_types.clone();
                            entry.subtypes = spec.subtypes.clone();
                        }
                    }
                }
            }
            TokenReplacementEffect::MultiplyQuantity { multiplier } => {
                applied.insert(first.application);
                for entry in &mut entries {
                    if entry.controller == actor
                        && entry_matches_token_filter(entry, &rule_ref.rule.filter)
                    {
                        entry.count = entry
                            .count
                            .checked_mul(*multiplier)
                            .ok_or(EventError::Invalid("token creation quantity overflow"))?;
                    }
                }
            }
            TokenReplacementEffect::AddTokens { quantity, token } => {
                applied.insert(first.application);
                let add_count = match quantity {
                    TokenReplacementQuantity::Fixed(n) => *n,
                    TokenReplacementQuantity::MatchPendingCreation => {
                        let mut sum = 0u32;
                        for entry in &entries {
                            if entry.controller == actor
                                && entry_matches_token_filter(entry, &rule_ref.rule.filter)
                            {
                                sum = sum
                                    .checked_add(entry.count)
                                    .ok_or(EventError::Invalid("token creation quantity overflow"))?;
                            }
                        }
                        sum
                    }
                };
                if add_count > 0 {
                    entries.push(TokenBatchEntry {
                        controller: actor,
                        descriptor: TokenDescriptor::Replaced(token.clone()),
                        count: add_count,
                        card_types: token.card_types.clone(),
                        subtypes: token.subtypes.clone(),
                    });
                }
            }
            TokenReplacementEffect::ReplaceDefinition { definition } => {
                applied.insert(first.application);
                for entry in &mut entries {
                    if entry.controller == actor
                        && entry_matches_token_filter(entry, &rule_ref.rule.filter)
                    {
                        entry.descriptor = TokenDescriptor::Replaced(definition.clone());
                        entry.card_types = definition.card_types.clone();
                        entry.subtypes = definition.subtypes.clone();
                    }
                }
            }
            TokenReplacementEffect::ReplacePredefinedArtifactSet => {
                applied.insert(first.application);
                let clue = predefined_artifact_token_spec("clue")?;
                let food = predefined_artifact_token_spec("food")?;
                let treasure = predefined_artifact_token_spec("treasure")?;
                let mut next_entries = Vec::with_capacity(entries.len() + 2);
                for entry in entries {
                    if entry.controller == actor
                        && entry_matches_token_filter(&entry, &rule_ref.rule.filter)
                        && is_predefined_clue_food_treasure(&entry)
                    {
                        for spec in [&clue, &food, &treasure] {
                            next_entries.push(TokenBatchEntry {
                                controller: actor,
                                descriptor: TokenDescriptor::Replaced(spec.clone()),
                                count: entry.count,
                                card_types: spec.card_types.clone(),
                                subtypes: spec.subtypes.clone(),
                            });
                        }
                    } else {
                        next_entries.push(entry);
                    }
                }
                entries = next_entries;
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn rule(id: u64) -> RuleOccurrence {
        RuleOccurrence::Modifier { id: ModifierId(id) }
    }

    fn candidate(root: u64, members: Vec<u16>, actor: SeatId, id: u64) -> Candidate {
        Candidate {
            application: Application {
                event: EventPath {
                    root: EventId(root),
                    members,
                },
                rule: rule(id),
            },
            affected: actor,
            class: ReplacementClass::Other,
            optional: false,
            shared_use: None,
        }
    }

    #[test]
    fn resume_kind_tags_roundtrip_and_reject_unknown() {
        let mut seen = BTreeSet::new();
        for kind in ReplacementResumeKind::ALL {
            assert!(seen.insert(kind.tag()));
            assert_eq!(ReplacementResumeKind::from_tag(kind.tag()).unwrap(), kind);
        }
        assert_eq!(seen.len(), ReplacementResumeKind::ALL.len());
        assert!(ReplacementResumeKind::from_tag("unregistered_resume").is_err());
        assert!(ReplacementResumeKind::DrawDredgeMill.is_draw_resume());
        assert!(ReplacementResumeKind::TurnStartSkip.is_turn_skip_resume());
        assert!(ReplacementResumeKind::StateBasedZoneChange.is_state_based_resume());
        assert!(ReplacementResumeKind::StateBasedZoneChange.is_entry_resume());
        assert!(!ReplacementResumeKind::StateBasedDestruction.is_entry_resume());
        assert!(ReplacementResumeKind::SemanticIntentCompletion.allows_completed_choice());
        assert!(ReplacementResumeKind::ManaPayment.allows_damage_proposal_ids());
        assert!(ReplacementResumeKind::CombatDamage.is_damage_resume());
        assert!(!ReplacementResumeKind::FaceUpCopy.is_draw_resume());
        assert_eq!(
            order_affected_events(
                [candidate(50, vec![], SeatId(1), 1), candidate(51, vec![], SeatId(0), 2)],
                &[SeatId(0), SeatId(1)],
            )
            .unwrap(),
            vec![
                EventPath { root: EventId(51), members: vec![] },
                EventPath { root: EventId(50), members: vec![] },
            ]
        );
    }

    #[test]
    fn resume_validation_enforces_root_event_cr616_classes_and_actor() {
        let [a, b] = [SeatId(0), SeatId(1)];
        let bad_class = Candidate {
            class: ReplacementClass::EntersCopy,
            ..candidate(20, vec![], a, 1)
        };
        assert!(
            next_offer_for_resume(
                ReplacementResumeKind::TurnStartSkip,
                EventId(20),
                [bad_class.clone()],
                &[a, b],
                &BTreeSet::new(),
            )
            .is_err()
        );
        assert!(
            next_offer_for_resume(
                ReplacementResumeKind::FaceUpCopy,
                EventId(20),
                [bad_class],
                &[a, b],
                &BTreeSet::new(),
            )
            .unwrap()
            .is_some()
        );
        assert!(
            next_offer_for_resume(
                ReplacementResumeKind::DrawDiscardOrMill,
                EventId(99),
                [candidate(20, vec![], a, 2)],
                &[a, b],
                &BTreeSet::new(),
            )
            .is_err()
        );

        let valid = candidate(21, vec![], b, 3);
        let target =
            ReplacementResumeTarget::new(ReplacementResumeKind::SpecialDiscard, EventId(21), a)
                .unwrap();
        assert!(
            target
                .validate_against_candidates(&[valid.clone()], &[a, b])
                .is_err()
        );
        let mut target =
            ReplacementResumeTarget::new(ReplacementResumeKind::SpecialDiscard, EventId(21), b)
                .unwrap();
        let offer = target
            .validate_against_candidates(&[valid.clone()], &[a, b])
            .unwrap()
            .unwrap();
        let chosen = offer.forced().unwrap().clone();
        target.accept_and_advance(&offer, chosen).unwrap();
        assert!(
            target
                .validate_against_candidates(&[valid], &[a, b])
                .unwrap()
                .is_none()
        );
    }

    #[test]
    fn parent_then_actual_rewritten_child_uses_new_actor() {
        let [a, b, c] = [SeatId(0), SeatId(1), SeatId(2)];
        let parent = candidate(8, vec![], b, 2);
        let child = candidate(8, vec![0], a, 7);
        let before = next_offer(
            [child.clone(), parent.clone()],
            &[a, b, c],
            &BTreeSet::new(),
        )
        .unwrap()
        .unwrap();
        assert_eq!(before.actor, b);
        assert_eq!(before.forced().unwrap().application, parent.application);
        let after = next_offer(
            [
                Candidate {
                    affected: c,
                    ..child
                },
                parent.clone(),
            ],
            &[a, b, c],
            &BTreeSet::from([parent.application]),
        )
        .unwrap()
        .unwrap();
        assert_eq!(after.actor, c);
        let mut foreign = after.forced().unwrap().clone();
        foreign.actor = a;
        assert!(!after.accepts(&foreign));
    }

    #[test]
    fn shared_one_shot_keeps_both_events_optional_decline_and_class_precedence() {
        let [a, b] = [SeatId(0), SeatId(1)];
        let one = Candidate {
            optional: true,
            shared_use: Some(rule(1)),
            ..candidate(11, vec![], a, 1)
        };
        let two = Candidate {
            shared_use: Some(rule(1)),
            ..candidate(13, vec![], a, 1)
        };
        let other_actor = Candidate {
            shared_use: Some(rule(1)),
            ..candidate(15, vec![], b, 1)
        };
        let offer = next_offer(
            [two.clone(), one.clone(), other_actor.clone()],
            &[a, b],
            &BTreeSet::new(),
        )
        .unwrap()
        .unwrap();
        assert_eq!(offer.actor, a);
        assert_eq!(offer.choices.len(), 3);
        assert!(offer.forced().is_none());
        assert!(
            offer
                .choices
                .iter()
                .any(|choice| choice.application == two.application)
        );
        assert!(
            offer
                .choices
                .iter()
                .any(|choice| choice.choice == ReplacementChoice::Decline)
        );
        assert!(
            !offer
                .choices
                .iter()
                .any(|choice| choice.application == other_actor.application)
        );

        let self_replacement = Candidate {
            class: ReplacementClass::SelfReplacement,
            ..candidate(11, vec![], a, 2)
        };
        let earlier = next_offer(
            [one, two, self_replacement.clone()],
            &[a, b],
            &BTreeSet::new(),
        )
        .unwrap()
        .unwrap();
        assert_eq!(
            earlier.forced().unwrap().application,
            self_replacement.application
        );
    }

    fn token_rule(
        id: u64,
        controller: SeatId,
        filter: TokenReplacementFilter,
        effect: TokenReplacementEffect,
    ) -> TokenReplacementRuleRef {
        TokenReplacementRuleRef {
            provider: ObjectRef {
                id: crate::game::state::ObjectId(id),
                incarnation: 0,
            },
            provider_controller: controller,
            ability: AbilityId::from(format!("static:front:n{id}")),
            rule: TokenCreationReplacementRule { filter, effect },
        }
    }

    #[test]
    fn token_creation_doublers_stack_scope_and_do_not_reapply() {
        let [a, b] = [SeatId(0), SeatId(1)];
        let adrix = token_rule(
            1,
            a,
            TokenReplacementFilter {
                controller: TokenReplacementController::SourceController,
                types_all: Vec::new(),
                subtypes_all: Vec::new(),
                effect_generated: false,
            },
            TokenReplacementEffect::MultiplyQuantity { multiplier: 2 },
        );
        let doubling_season = token_rule(
            2,
            a,
            TokenReplacementFilter {
                controller: TokenReplacementController::SourceController,
                types_all: Vec::new(),
                subtypes_all: Vec::new(),
                effect_generated: true,
            },
            TokenReplacementEffect::MultiplyQuantity { multiplier: 2 },
        );
        let ojer_taq = token_rule(
            3,
            a,
            TokenReplacementFilter {
                controller: TokenReplacementController::SourceController,
                types_all: vec![CardType::Creature],
                subtypes_all: Vec::new(),
                effect_generated: false,
            },
            TokenReplacementEffect::MultiplyQuantity { multiplier: 3 },
        );
        let primal_vigor = token_rule(
            4,
            a,
            TokenReplacementFilter {
                controller: TokenReplacementController::Any,
                types_all: Vec::new(),
                subtypes_all: Vec::new(),
                effect_generated: false,
            },
            TokenReplacementEffect::MultiplyQuantity { multiplier: 2 },
        );

        let batch = vec![
            TokenBatchEntry {
                controller: a,
                descriptor: TokenDescriptor::Original(0),
                count: 2,
                card_types: vec![CardType::Creature],
                subtypes: vec!["soldier".to_string()],
            },
            TokenBatchEntry {
                controller: b,
                descriptor: TokenDescriptor::Original(1),
                count: 2,
                card_types: vec![CardType::Creature],
                subtypes: vec!["goblin".to_string()],
            },
        ];
        let rules = vec![adrix, doubling_season, ojer_taq, primal_vigor];
        let TokenBatchOutcome::Applied { entries, .. } = apply_token_creation_replacements(
            EventId(10),
            true,
            batch.clone(),
            &rules,
            &[a, b],
            &BTreeSet::new(),
            &BTreeMap::new(),
        )
        .unwrap() else {
            panic!("expected applied");
        };
        // Seat A: 2 * 2 (adrix) * 2 (doubling season) * 3 (ojer taq) * 2 (primal vigor) = 48.
        assert_eq!(entries[0].count, 48);
        // Seat B: only primal vigor applies -> 2 * 2 = 4.
        assert_eq!(entries[1].count, 4);

        // Non-effect creation skips Doubling Season (effect_generated: true).
        let TokenBatchOutcome::Applied { entries, .. } = apply_token_creation_replacements(
            EventId(11),
            false,
            batch,
            &rules,
            &[a, b],
            &BTreeSet::new(),
            &BTreeMap::new(),
        )
        .unwrap() else {
            panic!("expected applied");
        };
        assert_eq!(entries[0].count, 24);
        assert_eq!(entries[1].count, 4);
    }

    #[test]
    fn token_creation_additional_definition_manufactor_and_choice() {
        let [a, b] = [SeatId(0), SeatId(1)];
        let treasure = predefined_artifact_token_spec("treasure").unwrap();
        let xorn = token_rule(
            1,
            a,
            TokenReplacementFilter {
                controller: TokenReplacementController::SourceController,
                types_all: Vec::new(),
                subtypes_all: vec!["treasure".to_string()],
                effect_generated: false,
            },
            TokenReplacementEffect::AddTokens {
                quantity: TokenReplacementQuantity::Fixed(1),
                token: treasure.clone(),
            },
        );
        let TokenBatchOutcome::Applied { entries, .. } = apply_token_creation_replacements(
            EventId(20),
            true,
            vec![TokenBatchEntry {
                controller: a,
                descriptor: TokenDescriptor::Original(0),
                count: 2,
                card_types: vec![CardType::Artifact],
                subtypes: vec!["treasure".to_string()],
            }],
            &[xorn],
            &[a, b],
            &BTreeSet::new(),
            &BTreeMap::new(),
        )
        .unwrap() else {
            panic!("expected applied");
        };
        // Xorn adds exactly 1 Treasure and does not reapply to its own output.
        assert_eq!(entries.len(), 2);
        assert_eq!(entries[0].count, 2);
        assert_eq!(entries[1].count, 1);
        assert_eq!(entries[1].descriptor, TokenDescriptor::Replaced(treasure));

        // Academy Manufactor expands 2 Treasures into 2 Clues + 2 Foods + 2 Treasures.
        let manufactor = token_rule(
            2,
            a,
            TokenReplacementFilter {
                controller: TokenReplacementController::SourceController,
                types_all: Vec::new(),
                subtypes_all: Vec::new(),
                effect_generated: false,
            },
            TokenReplacementEffect::ReplacePredefinedArtifactSet,
        );
        let TokenBatchOutcome::Applied { entries, .. } = apply_token_creation_replacements(
            EventId(21),
            true,
            vec![TokenBatchEntry {
                controller: a,
                descriptor: TokenDescriptor::Original(0),
                count: 2,
                card_types: vec![CardType::Artifact],
                subtypes: vec!["treasure".to_string()],
            }],
            &[manufactor],
            &[a, b],
            &BTreeSet::new(),
            &BTreeMap::new(),
        )
        .unwrap() else {
            panic!("expected applied");
        };
        assert_eq!(entries.len(), 3);
        assert_eq!(entries[0].subtypes, vec!["clue"]);
        assert_eq!(entries[1].subtypes, vec!["food"]);
        assert_eq!(entries[2].subtypes, vec!["treasure"]);
        assert!(entries.iter().all(|entry| entry.count == 2));

        // Jinnie Fay pauses with NeedsCreatureChoice, applies Dog, or declines cleanly.
        let jinnie = token_rule(
            3,
            a,
            TokenReplacementFilter {
                controller: TokenReplacementController::SourceController,
                types_all: Vec::new(),
                subtypes_all: Vec::new(),
                effect_generated: false,
            },
            TokenReplacementEffect::ChooseCreatureDefinition,
        );
        let pending = apply_token_creation_replacements(
            EventId(22),
            true,
            vec![TokenBatchEntry {
                controller: a,
                descriptor: TokenDescriptor::Original(0),
                count: 3,
                card_types: vec![CardType::Artifact],
                subtypes: vec!["treasure".to_string()],
            }],
            std::slice::from_ref(&jinnie),
            &[a, b],
            &BTreeSet::new(),
            &BTreeMap::new(),
        )
        .unwrap();
        let TokenBatchOutcome::NeedsCreatureChoice { offer, .. } = pending else {
            panic!("expected NeedsCreatureChoice");
        };
        let app = offer.choices[0].application.clone();
        let TokenBatchOutcome::Applied { entries, .. } = apply_token_creation_replacements(
            EventId(22),
            true,
            vec![TokenBatchEntry {
                controller: a,
                descriptor: TokenDescriptor::Original(0),
                count: 3,
                card_types: vec![CardType::Artifact],
                subtypes: vec!["treasure".to_string()],
            }],
            std::slice::from_ref(&jinnie),
            &[a, b],
            &BTreeSet::new(),
            &BTreeMap::from([(app.clone(), Some(TokenCreatureChoice::Dog))]),
        )
        .unwrap() else {
            panic!("expected applied");
        };
        assert_eq!(entries[0].count, 3);
        assert_eq!(entries[0].card_types, vec![CardType::Creature]);
        assert_eq!(entries[0].subtypes, vec!["dog"]);

        let TokenBatchOutcome::Applied { entries, .. } = apply_token_creation_replacements(
            EventId(22),
            true,
            vec![TokenBatchEntry {
                controller: a,
                descriptor: TokenDescriptor::Original(0),
                count: 3,
                card_types: vec![CardType::Artifact],
                subtypes: vec!["treasure".to_string()],
            }],
            &[jinnie],
            &[a, b],
            &BTreeSet::new(),
            &BTreeMap::from([(app, None)]),
        )
        .unwrap() else {
            panic!("expected declined");
        };
        assert_eq!(entries[0].descriptor, TokenDescriptor::Original(0));
    }

    #[test]
    fn token_creation_doubler_and_chatterfang_preserve_order_and_divine_visitation() {
        let [a, b] = [SeatId(0), SeatId(1)];
        let squirrel = TokenReplacementSpec {
            name: "Squirrel Token".to_string(),
            card_types: vec![CardType::Creature],
            subtypes: vec!["squirrel".to_string()],
            colors: vec![ManaColor::Green],
            keywords: Vec::new(),
            power: Some(1),
            toughness: Some(1),
            ability_profile: None,
        };
        let angel = TokenReplacementSpec {
            name: "Angel Token".to_string(),
            card_types: vec![CardType::Creature],
            subtypes: vec!["angel".to_string()],
            colors: vec![ManaColor::White],
            keywords: vec![Keyword::Flying, Keyword::Vigilance],
            power: Some(4),
            toughness: Some(4),
            ability_profile: None,
        };
        let doubler = token_rule(
            1,
            a,
            TokenReplacementFilter {
                controller: TokenReplacementController::SourceController,
                types_all: Vec::new(),
                subtypes_all: Vec::new(),
                effect_generated: false,
            },
            TokenReplacementEffect::MultiplyQuantity { multiplier: 2 },
        );
        let chatterfang = token_rule(
            2,
            a,
            TokenReplacementFilter {
                controller: TokenReplacementController::SourceController,
                types_all: Vec::new(),
                subtypes_all: Vec::new(),
                effect_generated: false,
            },
            TokenReplacementEffect::AddTokens {
                quantity: TokenReplacementQuantity::MatchPendingCreation,
                token: squirrel,
            },
        );
        let visitation = token_rule(
            3,
            a,
            TokenReplacementFilter {
                controller: TokenReplacementController::SourceController,
                types_all: vec![CardType::Creature],
                subtypes_all: Vec::new(),
                effect_generated: false,
            },
            TokenReplacementEffect::ReplaceDefinition {
                definition: angel.clone(),
            },
        );

        let TokenBatchOutcome::Applied { entries, .. } = apply_token_creation_replacements(
            EventId(30),
            true,
            vec![TokenBatchEntry {
                controller: a,
                descriptor: TokenDescriptor::Original(0),
                count: 1,
                card_types: vec![CardType::Artifact],
                subtypes: vec!["food".to_string()],
            }],
            &[doubler, chatterfang, visitation],
            &[a, b],
            &BTreeSet::new(),
            &BTreeMap::new(),
        )
        .unwrap() else {
            panic!("expected applied");
        };
        // Rule 1 doubles 1 Food -> 2 Foods.
        // Rule 2 adds 2 Squirrels (matching pending count 2).
        // Rule 3 turns the 2 Squirrel creature tokens into 2 4/4 Angel tokens; Food unchanged.
        assert_eq!(entries.len(), 2);
        assert_eq!(entries[0].count, 2);
        assert_eq!(entries[0].subtypes, vec!["food"]);
        assert_eq!(entries[1].count, 2);
        assert_eq!(entries[1].descriptor, TokenDescriptor::Replaced(angel));
    }

    #[test]
    fn cr616_classes_order_strictly_before_apnap_and_rule_tiebreaks() {
        let [a, b] = [SeatId(0), SeatId(1)];
        let ordered_classes = [
            ReplacementClass::SelfReplacement,
            ReplacementClass::EntersControl,
            ReplacementClass::EntersCopy,
            ReplacementClass::EntersBackFace,
            ReplacementClass::Other,
        ];
        for pair in ordered_classes.windows(2) {
            let earlier = Candidate {
                class: pair[0],
                ..candidate(30, vec![], a, 99)
            };
            let later = Candidate {
                class: pair[1],
                ..candidate(30, vec![], a, 1)
            };
            let offer = next_offer([later, earlier.clone()], &[a, b], &BTreeSet::new())
                .unwrap()
                .unwrap();
            assert_eq!(offer.forced().unwrap().application, earlier.application);
        }

        // Across distinct events in the same class, APNAP decides who chooses first.
        let seat_b = candidate(40, vec![], b, 1);
        let seat_a = candidate(41, vec![], a, 2);
        let offer = next_offer([seat_b, seat_a.clone()], &[a, b], &BTreeSet::new())
            .unwrap()
            .unwrap();
        assert_eq!(offer.actor, a);
        assert_eq!(offer.forced().unwrap().application, seat_a.application);
    }
}
