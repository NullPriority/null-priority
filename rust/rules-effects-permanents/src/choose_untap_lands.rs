//! Interactive untargeted land untap choice for `Operation::ChooseUntapLands`
//! (CR 115.1a, CR 608.2d, CR 608.2f, CR 701.26b).
//!
//! Most variants offer the resolving controller up to `maximum` live face-up
//! lands. A scheduled upkeep gives the committed active player one mandatory
//! choice among the lands they control. Chosen lands are untapped atomically through
//! `events::commit_ordinary_taps` (handling CR 122.1d stun counter replacement
//! and observer publishing). Already-untapped lands remain legal choices,
//! matching CR / `quorune/semantic_choices/untargeted_untap.py`.

pub use np_rules_state_data::effects::choose_untap_lands::ChooseUntapLandsChoice;
use std::collections::BTreeSet;
use super::{EffectProgress, completed, effect_error, invalid_state};
use crate::artifacts::{CardType, Catalog, UntapLandsControllerScope};
use crate::events::{CommittedTapCause, EventKind, TriggerContext};
use crate::host::EffectsPermanentsHost;
use crate::scheduler::{SchedulerEvent, StackEntry, Step};
use crate::state::{Card, ObjectRef, SeatId, State, Zone};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};

pub const CHOOSE_UNTAP_LANDS_SLOT: &str = "choose_untap_lands";
pub const MAX_CHOOSE_UNTAP_LANDS: u32 = 10;

pub trait ChooseUntapLandsChoiceExt: Sized {
    fn prepare(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, maximum: u32, controller_scope: UntapLandsControllerScope) -> Result<Option<Self>, Error>;
    fn actor(&self) -> SeatId;
    fn maximum(&self) -> u32;
    fn controller_scope(&self) -> UntapLandsControllerScope;
    fn validate(&self, host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error>;
    fn slot(&self, host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<ChoiceSlot, Error>;
    fn resolve(&self, host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, selection: &Selection, actor: SeatId) -> Result<EffectProgress, Error>;
    fn decode_selection(&self, selection: &Selection, actor: SeatId) -> Result<Vec<ObjectRef>, Error>;
}

impl ChooseUntapLandsChoiceExt for ChooseUntapLandsChoice {
    fn prepare(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, maximum: u32, controller_scope: UntapLandsControllerScope) -> Result<Option<Self>, Error> {
        if maximum == 0 || maximum > MAX_CHOOSE_UNTAP_LANDS { return Err(invalid_state("choose_untap_lands maximum must be in 1..=10")); }
        let actor = acting_player(host, state, entry, controller_scope)?;
        if !state.player(actor).is_ok_and(|p| p.in_game) {
            return if controller_scope == UntapLandsControllerScope::ScheduledUpkeepPlayer { Ok(None) }
                else { Err(invalid_state("choose_untap_lands controller is no longer in the game")) };
        }
        let candidates = eligible_lands(host, state, catalog, entry, actor, controller_scope)?;
        if candidates.is_empty() { return Ok(None); }
        Ok(Some(Self { actor, maximum, controller_scope, candidates }))
    }
    fn actor(&self) -> SeatId { self.actor }
    fn maximum(&self) -> u32 { self.maximum }
    fn controller_scope(&self) -> UntapLandsControllerScope { self.controller_scope }
    fn validate(&self, host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error> {
        if self.maximum == 0 || self.maximum > MAX_CHOOSE_UNTAP_LANDS { return Err(invalid_state("choose_untap_lands maximum must be in 1..=10")); }
        if acting_player(host, state, entry, self.controller_scope)? != self.actor || !state.player(self.actor).is_ok_and(|p| p.in_game) {
            return Err(invalid_state("choose_untap_lands lost its original controller"));
        }
        if eligible_lands(host, state, catalog, entry, self.actor, self.controller_scope)? != self.candidates {
            return Err(invalid_state("choose_untap_lands offer differs from current eligible lands"));
        }
        Ok(())
    }
    fn slot(&self, host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<ChoiceSlot, Error> {
        self.validate(host, state, catalog, entry)?;
        let cap = (self.maximum as usize).min(self.candidates.len());
        let maximum = u16::try_from(cap).map_err(|_| invalid_state("choose_untap_lands choice exceeds its reply bound"))?;
        Ok(ChoiceSlot {
            id: CHOOSE_UNTAP_LANDS_SLOT.to_owned(),
            min: u16::from(self.controller_scope == UntapLandsControllerScope::ScheduledUpkeepPlayer),
            max: maximum,
            options: self.candidates.iter().copied().map(|object| ChoiceValue::Target { target: Target::Object { object } }).collect(),
        })
    }
    fn resolve(&self, host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, selection: &Selection, actor: SeatId) -> Result<EffectProgress, Error> {
        if actor != self.actor { return Err(Error::new(ErrorCode::ForeignPilot, "only the resolving controller may choose lands to untap")); }
        self.validate(host, state, catalog, entry)?;
        let selected = self.decode_selection(selection, actor)?;
        if selected.is_empty() { return Ok(completed(false)); }
        for &object in &selected {
            let card = state.object(object)?;
            if !eligible_land_form(card, self.controller_scope) { return Err(invalid_state("chosen land is no longer a live face-up permanent on the battlefield")); }
            let Some(facts) = host.current_characteristics(state, catalog, object).map_err(|e| effect_error(entry, e))?
            else { return Err(invalid_state("chosen land has no current battlefield characteristics")); };
            if !facts.types.contains(&CardType::Land) { return Err(invalid_state("chosen permanent is no longer a land")); }
            if self.controller_scope != UntapLandsControllerScope::Any && facts.controller != self.actor {
                return Err(invalid_state("chosen land is no longer controlled by the resolving player"));
            }
        }
        let emitted = host.commit_ordinary_taps(state, catalog, &selected, false, CommittedTapCause::Effect).map_err(|e| effect_error(entry, e))?;
        Ok(completed(!emitted.is_empty()))
    }
    fn decode_selection(&self, selection: &Selection, actor: SeatId) -> Result<Vec<ObjectRef>, Error> {
        let invalid = |msg: &'static str| Error::new(ErrorCode::InvalidSelection, msg);
        if actor != self.actor { return Err(Error::new(ErrorCode::ForeignPilot, "only the resolving controller may choose lands to untap")); }
        let values = match selection.choices.as_slice() {
            [] => &[][..],
            [choice] if choice.slot == CHOOSE_UNTAP_LANDS_SLOT => choice.values.as_slice(),
            _ => return Err(invalid("expected a single choose_untap_lands choice slot")),
        };
        if self.controller_scope == UntapLandsControllerScope::ScheduledUpkeepPlayer && values.len() != 1 {
            return Err(invalid("scheduled land untap requires exactly one land"));
        }
        if values.len() > self.maximum as usize { return Err(invalid("cannot choose more lands than the effect maximum")); }
        let mut chosen = BTreeSet::new();
        for value in values {
            match value {
                ChoiceValue::Target { target: Target::Object { object } } => {
                    if self.candidates.binary_search(object).is_err() { return Err(invalid("chosen object is not an eligible battlefield land")); }
                    if !chosen.insert(*object) { return Err(invalid("duplicate land selected for choose_untap_lands")); }
                }
                _ => return Err(invalid("choose_untap_lands selection accepts only permanent object targets")),
            }
        }
        Ok(chosen.into_iter().collect())
    }
}

fn eligible_land_form(card: &Card, scope: UntapLandsControllerScope) -> bool {
    card.zone == Zone::Battlefield && !card.phased_out && (!card.face_down || scope == UntapLandsControllerScope::ScheduledUpkeepPlayer)
}

fn acting_player(host: &dyn EffectsPermanentsHost, state: &State, entry: &StackEntry, scope: UntapLandsControllerScope) -> Result<SeatId, Error> {
    if scope != UntapLandsControllerScope::ScheduledUpkeepPlayer { return Ok(entry.object.controller); }
    let TriggerContext::ActualStep { event, turn, .. } = entry.trigger_context else { return Err(invalid_state("scheduled land untap requires its upkeep trigger")); };
    if !entry.trigger_occurrence.is_some_and(|r| r.cause == event) || !host.event_time(state, event).is_some_and(|s| s.turn_sequence == turn) {
        return Err(invalid_state("scheduled land untap changed its actual step"));
    }
    let Some(EventKind::Scheduler(SchedulerEvent::StepBegan { active, step: Step::Upkeep })) = host.event_at(state, event).map(|r| &r.kind)
    else { return Err(invalid_state("scheduled land untap lacks its committed upkeep")); };
    Ok(*active)
}

fn eligible_lands(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, actor: SeatId, controller_scope: UntapLandsControllerScope) -> Result<Vec<ObjectRef>, Error> {
    let mut lands = Vec::new();
    for card in state.battlefield() {
        if !eligible_land_form(card, controller_scope) { continue; }
        let reference = card.reference();
        let Some(facts) = host.current_characteristics(state, catalog, reference).map_err(|e| effect_error(entry, e))? else { continue; };
        if !facts.types.contains(&CardType::Land) { continue; }
        if controller_scope != UntapLandsControllerScope::Any && facts.controller != actor { continue; }
        lands.push(reference);
    }
    lands.sort_unstable();
    lands.dedup();
    Ok(lands)
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn scheduled_untap_requires_one_land_from_the_actual_upkeep_player() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn untap_fewer_than_maximum_untaps_only_selected() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn untap_full_maximum_any_scope_untaps_own_and_opponent_lands() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn controller_scope_excludes_and_rejects_opponent_land() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn duplicate_selection_rejected_without_mutating() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn exceeding_maximum_rejected_without_mutating() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn phased_out_land_and_non_land_excluded_and_rejected() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn empty_choice_allowed_and_foreign_pilot_rejected() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn untouched_untapped_land_remains_eligible_and_no_lands_returns_none() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn serde_roundtrip_and_operation_validation() {}

}
