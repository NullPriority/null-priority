//! Bounded strategic candidates for each live quote field.
//!
//! The transaction still owns allowed overlap between roles, requirement
//! order, declared branches and terminal legality. This code receives only
//! one exact slot from its current read-only quote, never engine state.

use _np_rules_native::game::wire::{ChoiceInput, ChoiceSlot, ChoiceValue};

const MAX_CANDIDATES: usize = 12;
const MAX_ALTERNATIVES: usize = 4;
const MAX_SELECTED_VALUES: usize = 16;

/// Repetition is supplied by the typed declaration owner for this exact slot.
/// Choices in another slot or old prefix do not act as a global exclusion.
#[derive(Clone, Copy, Eq, PartialEq)]
pub(super) enum Repetition {
    Distinct,
    Permitted,
}

/// Propose value lists for only the quoted role. The caller must send each
/// complete candidate prefix to QuoteWalk; none of these alternatives
/// represents an accepted choice or a completed mana payment.
pub(super) fn slot_extensions(
    slot: &ChoiceSlot,
    count: usize,
    repetition: Repetition,
    value: impl Fn(&ChoiceValue, usize) -> Option<i32>,
) -> Vec<ChoiceInput> {
    if count > MAX_SELECTED_VALUES
        || !(usize::from(slot.min)..=usize::from(slot.max)).contains(&count)
    {
        return Vec::new();
    }
    if count == 0 {
        return vec![ChoiceInput {
            slot: slot.id.clone(),
            values: Vec::new(),
        }];
    }

    let ordered = |position| {
        let mut rows: Vec<_> = slot
            .options
            .iter()
            .filter_map(|choice| Some((value(choice, position)?, choice)))
            .collect();
        // Stable ties inherit the current issuer's order without using raw IDs.
        rows.sort_by_key(|(score, _)| std::cmp::Reverse(*score));
        rows.truncate(MAX_CANDIDATES);
        rows
    };
    let ranked: Vec<_> = (0..count).map(ordered).collect();
    let mut alternatives: Vec<_> = Vec::new();
    for &(_, first) in ranked[0].iter().take(MAX_ALTERNATIVES) {
        let mut picked = vec![first.clone()];
        for domain in ranked.iter().skip(1) {
            let Some(&(_, next)) = domain.iter().find(|&&(_, choice)| {
                repetition == Repetition::Permitted || !picked.contains(choice)
            }) else {
                break;
            };
            picked.push(next.clone());
        }
        if picked.len() == count
            && !alternatives
                .iter()
                .any(|input: &ChoiceInput| input.values == picked)
        {
            alternatives.push(ChoiceInput {
                slot: slot.id.clone(),
                values: picked,
            });
        }
    }
    alternatives
}

/// Numeric variants remain inside the current quoted domain. A closer actual
/// lower bound can still succeed when a preferred allocation conflicts later.
pub(super) fn quoted_numbers(slot: &ChoiceSlot, preferred: Option<u32>) -> Vec<ChoiceInput> {
    if slot.min > 1 || slot.max != 1 {
        return Vec::new();
    }
    let mut options = Vec::new();
    let desired = preferred.or_else(|| {
        slot.options.iter().find_map(|choice| match choice {
            ChoiceValue::NumberRange { suggested, .. } => *suggested,
            _ => None,
        })
    });
    for choice in &slot.options {
        match choice {
            ChoiceValue::Number { value } => options.push(*value),
            ChoiceValue::NumberRange {
                minimum,
                maximum,
                suggested,
            } if minimum <= maximum => {
                if let Some(wanted) = desired {
                    options.push(wanted.clamp(*minimum, *maximum));
                }
                if let Some(suggestion) =
                    suggested.filter(|value| (*minimum..=*maximum).contains(value))
                {
                    options.push(suggestion);
                }
                options.push(*minimum);
                options.push(*maximum);
            }
            _ => {}
        }
    }
    options.sort_by_key(|value| (desired.map_or(0, |wanted| value.abs_diff(wanted)), *value));
    options.dedup();
    options
        .into_iter()
        .take(MAX_ALTERNATIVES)
        .map(|value| ChoiceInput {
            slot: slot.id.clone(),
            values: vec![ChoiceValue::Number { value }],
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    use _np_rules_native::game::state::{ObjectId, ObjectRef};

    fn object(raw: u64) -> ChoiceValue {
        ChoiceValue::CostObject {
            object: ObjectRef {
                id: ObjectId(raw),
                incarnation: 1,
            },
        }
    }

    #[test]
    fn distinct_role_candidates_keep_legal_alternatives_for_fresh_quote() {
        let a = object(91);
        let b = object(11);
        let c = object(47);
        let slot = ChoiceSlot {
            id: "paid_role".into(),
            min: 2,
            max: 2,
            options: vec![a.clone(), b.clone(), c.clone()],
        };
        let ranked = slot_extensions(&slot, 2, Repetition::Distinct, |choice, _| {
            Some(if choice == &a {
                8
            } else if choice == &b {
                6
            } else {
                4
            })
        });
        assert_eq!(ranked[0].values, [a.clone(), b.clone()]);
        assert_eq!(ranked[1].values, [b, a]);
        assert_eq!(ranked.len(), 3);
    }

    #[test]
    fn permit_repeated_announced_subject_only_for_the_exact_authorized_slot_rule() {
        let a = object(5);
        let slot = ChoiceSlot {
            id: "typed_repeatable".into(),
            min: 2,
            max: 2,
            options: vec![a.clone()],
        };
        assert!(slot_extensions(&slot, 2, Repetition::Distinct, |_, _| Some(2)).is_empty());
        assert_eq!(
            slot_extensions(&slot, 2, Repetition::Permitted, |_, _| Some(2))[0].values,
            [a.clone(), a]
        );
    }
}
