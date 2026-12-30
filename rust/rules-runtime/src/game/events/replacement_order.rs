//! Shared chooser ordering. Domain owners supply only actually applicable
//! typed rule applications for the current rewritten tree. Domain mutation
//! reducers are not repeated here.

use super::{EventError, EventId, ModifierId};
use crate::game::artifacts::AbilityId;
use crate::game::state::{ObjectRef, SeatId};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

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
            if selected.application.event.root.0 == 0
                || !applied.insert(selected.application.clone())
            {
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
    let ranks: BTreeMap<_, _> = apnap
        .iter()
        .copied()
        .enumerate()
        .map(|(index, seat)| (seat, index))
        .collect();
    if ranks.len() != apnap.len() {
        return Err(EventError::Invalid(
            "replacement APNAP order repeats a seat",
        ));
    }
    let mut unique = BTreeSet::new();
    let mut by_event = BTreeMap::<EventPath, Vec<Candidate>>::new();
    for candidate in candidates {
        if candidate.application.event.root.0 == 0 || !ranks.contains_key(&candidate.affected) {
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
}
