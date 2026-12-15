//! Static object queries over facts already authorized by the rules owner.

use crate::battlefield::{Plan, Row, matches};
use std::collections::BTreeSet;

#[cfg_attr(feature = "python", derive(pyo3::FromPyObject), pyo3(from_item_all))]
pub struct StaticQuery {
    pub plan: Plan,
    pub owner: Option<String>,
    pub controller: Option<String>,
    pub nonowner_control: bool,
    pub excluded_controllers: Vec<String>,
    pub commander: Option<bool>,
    pub token: Option<bool>,
    pub tapped: Option<bool>,
    pub known_to_actor: Option<bool>,
    pub exclude_ref: Option<String>,
    pub mana_value_max: Option<f64>,
    pub minimum_color_count: Option<usize>,
    pub keywords_all: Vec<String>,
    pub keywords_none: Vec<String>,
    pub numeric: Option<(u8, bool, i64)>,
    pub state: Option<(u16, u16)>,
    pub counters: Option<(bool, Option<String>, u64)>,
    pub receiver_union: Vec<(Plan, Option<String>)>,
}

#[cfg_attr(feature = "python", derive(pyo3::FromPyObject), pyo3(from_item_all))]
pub struct ObjectFacts {
    pub row: Row,
    pub owner: String,
    pub controller: String,
    pub reference: String,
    pub commander: bool,
    pub token: bool,
    pub tapped: bool,
    pub known_to_actor: bool,
    pub mana_value: f64,
    pub keyword_types: Vec<String>,
    pub power: Option<i64>,
    pub toughness: Option<i64>,
    pub state_flags: Option<u16>,
    pub counters: Option<Vec<(String, u64)>>,
    pub counter_total: Option<u128>,
}

pub fn accepts(facts: &ObjectFacts, query: &StaticQuery) -> bool {
    if !matches(&facts.row, &query.plan)
        || query
            .owner
            .as_ref()
            .is_some_and(|value| *value != facts.owner)
        || query
            .controller
            .as_ref()
            .is_some_and(|value| *value != facts.controller)
        || (query.nonowner_control
            && (facts.owner.is_empty()
                || facts.controller.is_empty()
                || facts.owner == facts.controller))
        || query.excluded_controllers.contains(&facts.controller)
        || query
            .commander
            .is_some_and(|value| value != facts.commander)
        || query.token.is_some_and(|value| value != facts.token)
        || query.tapped.is_some_and(|value| value != facts.tapped)
        || query
            .known_to_actor
            .is_some_and(|value| value != facts.known_to_actor)
        || query.exclude_ref.as_ref() == Some(&facts.reference)
        || query.mana_value_max.is_some_and(|value| {
            !matches!(
                facts.mana_value.partial_cmp(&value),
                Some(std::cmp::Ordering::Less | std::cmp::Ordering::Equal)
            )
        })
        || !query
            .keywords_all
            .iter()
            .all(|value| facts.keyword_types.contains(value))
        || query
            .keywords_none
            .iter()
            .any(|value| facts.keyword_types.contains(value))
        || (!query.receiver_union.is_empty()
            && !query.receiver_union.iter().any(|(plan, exclude_ref)| {
                matches(&facts.row, plan) && exclude_ref.as_ref() != Some(&facts.reference)
            }))
    {
        return false;
    }
    query
        .minimum_color_count
        .is_none_or(|minimum| facts.row.4.iter().collect::<BTreeSet<_>>().len() >= minimum)
        && query
            .numeric
            .is_none_or(|predicate| matches_numeric(facts.power, facts.toughness, predicate))
        && query.state.is_none_or(|(required, excluded)| {
            facts
                .state_flags
                .is_some_and(|flags| flags & required == required && flags & excluded == 0)
        })
        && query
            .counters
            .as_ref()
            .is_none_or(|(absence, name, minimum)| {
                let count = if let Some(name) = name {
                    facts.counters.as_ref().map(|counters| {
                        counters
                            .iter()
                            .find(|(counter, _)| counter == name)
                            .map_or(0, |(_, count)| u128::from(*count))
                    })
                } else {
                    facts.counter_total
                };
                count.is_some_and(|count| {
                    if *absence {
                        count == 0
                    } else {
                        count >= u128::from(*minimum)
                    }
                })
            })
}

pub(crate) fn matches_numeric(
    power: Option<i64>,
    toughness: Option<i64>,
    (kind, at_least, threshold): (u8, bool, i64),
) -> bool {
    let threshold = i128::from(threshold);
    let permits = |value: i128| {
        if at_least {
            value >= threshold
        } else {
            value <= threshold
        }
    };
    let power = power.map(i128::from);
    let toughness = toughness.map(i128::from);
    match kind {
        0 => power.is_some_and(permits),
        1 => toughness.is_some_and(permits),
        2 => power.is_some_and(permits) || toughness.is_some_and(permits),
        3 => power.zip(toughness).is_some_and(|(a, b)| permits(a + b)),
        4 => !at_least && power == Some(threshold) && toughness == Some(threshold),
        _ => false,
    }
}

pub fn select(rows: &[ObjectFacts], query: &StaticQuery) -> Vec<usize> {
    rows.iter()
        .enumerate()
        .filter_map(|(index, facts)| accepts(facts, query).then_some(index))
        .collect()
}
