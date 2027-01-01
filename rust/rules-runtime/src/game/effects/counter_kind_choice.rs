//! Offer and commit one adjustment for each kind of counter on a revalidated target.

use super::{EffectProgress, bindings, cause, completed, invalid_state};
use crate::game::artifacts::{Catalog, CounterKind};
use crate::game::events::{CounterDirection, ResolvedCounterLeg};
use crate::game::scheduler::StackEntry;
use crate::game::state::{ObjectRef, SeatId, State};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection};
use serde::{Deserialize, Serialize};

const SLOT: &str = "adjust_counter_kinds";

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(super) enum Rule {
    #[default]
    Each,
    One,
    OptionalTime,
}
impl Rule {
    pub(super) fn for_operation(operation: &crate::game::artifacts::Operation) -> Self {
        match operation {
            crate::game::artifacts::Operation::AdjustOneTargetCounter { time_only_optional: true } => Self::OptionalTime,
            crate::game::artifacts::Operation::AdjustOneTargetCounter { time_only_optional: false } => Self::One,
            _ => Self::Each,
        }
    }
    fn is_each(&self) -> bool { *self == Self::Each }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct CounterKindChoice {
    pub(super) actor: SeatId,
    target: ObjectRef,
    kinds: Vec<CounterKind>,
    #[serde(default, skip_serializing_if = "Rule::is_each")]
    rule: Rule,
}

fn option(kind: CounterKind, add: bool) -> ChoiceValue {
    let verb = if add { "add" } else { "remove" };
    ChoiceValue::Option {
        id: format!("{verb}:{}", kind.name()),
    }
}

impl CounterKindChoice {
    pub(super) fn read(
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        rule: Rule,
    ) -> Result<Option<Self>, Error> {
        if !entry.targets_checked {
            return Err(invalid_state(
                "counter kind choice requires resolution preflight",
            ));
        }
        let Some(target) = bindings::legal_target_object(state, catalog, entry, 0)? else {
            return Ok(None);
        };
        let card = state.object(target)?;
        let kinds = card
            .counters
            .iter()
            .filter(|(name, count)| **count > 0 && (rule != Rule::OptionalTime || name.as_str() == "time"))
            .map(|(name, _)| {
                CounterKind::for_name(name)
                    .ok_or_else(|| invalid_state("target has an unrepresented counter kind"))
            })
            .collect::<Result<Vec<_>, _>>()?;
        if kinds.is_empty() {
            return Ok(None);
        }
        Ok(Some(Self {
            actor: entry.object.controller,
            target,
            kinds, rule,
        }))
    }

    pub(super) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        rule: Rule,
    ) -> Result<(), Error> {
        if Self::read(state, catalog, entry,rule)?.as_ref() != Some(self) {
            return Err(invalid_state(
                "counter kind choice differs from its current target",
            ));
        }
        Ok(())
    }

    pub(super) fn slot(&self) -> Result<ChoiceSlot, Error> {
        let count = u16::try_from(self.kinds.len())
            .map_err(|_| invalid_state("too many counter kinds to adjust"))?;
        let options = self
            .kinds
            .iter()
            .flat_map(|&kind| [option(kind, true), option(kind, false)])
            .collect();
        Ok(ChoiceSlot {
            id: SLOT.into(),
            min: match self.rule { Rule::Each => count, Rule::One => 1, Rule::OptionalTime => 0 },
            max: if self.rule == Rule::Each { count } else { 1 },
            options,
        })
    }

    pub(super) fn resolve(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        actor: SeatId,
        selection: &Selection,
    ) -> Result<EffectProgress, Error> {
        self.validate(state, catalog, entry,self.rule)?;
        let invalid = || {
            Error::new(
                ErrorCode::InvalidSelection,
                if self.rule == Rule::Each { "choose one adjustment for each counter kind" }
                else { "choose an offered single-counter adjustment" },
            )
        };
        if actor != self.actor {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "counter kind choice belongs to the controller",
            ));
        }
        if self.rule == Rule::OptionalTime && selection.choices.is_empty() {
            return Ok(completed(false));
        }
        let [slot] = selection.choices.as_slice() else {
            return Err(invalid());
        };
        if self.rule != Rule::Each {
            if slot.slot != SLOT { return Err(invalid()); }
            let [chosen] = slot.values.as_slice() else {
                if self.rule == Rule::OptionalTime && slot.values.is_empty() { return Ok(completed(false)); }
                return Err(invalid());
            };
            let (kind,add) = self.kinds.iter().copied().find_map(|kind|
                [true,false].into_iter().find(|&add| option(kind,add)==*chosen).map(|add|(kind,add)))
                .ok_or_else(invalid)?;
            return Ok(completed(super::commit_counter_legs(state,catalog,entry,vec![ResolvedCounterLeg {
                object:self.target,counter:kind,amount:1,
                direction:if add {CounterDirection::Place} else {CounterDirection::Remove},cause:cause(entry),
            }])?));
        }
        if slot.slot != SLOT || slot.values.len() != self.kinds.len() {
            return Err(invalid());
        }
        let mut legs = Vec::with_capacity(self.kinds.len());
        for kind in self.kinds {
            let mut directions = [true, false]
                .into_iter()
                .filter(|direction| slot.values.contains(&option(kind, *direction)));
            let add = directions.next().ok_or_else(invalid)?;
            if directions.next().is_some() {
                return Err(invalid());
            }
            legs.push(ResolvedCounterLeg {
                object: self.target,
                counter: kind,
                direction: if add {
                    CounterDirection::Place
                } else {
                    CounterDirection::Remove
                },
                amount: 1,
                cause: cause(entry),
            });
        }
        Ok(completed(super::commit_counter_legs(
            state, catalog, entry, legs,
        )?))
    }
}
