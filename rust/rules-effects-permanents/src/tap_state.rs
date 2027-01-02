//! Execute `Operation::SetPublicTapState` through `events::commit_ordinary_taps`.

use super::{EffectProgress, completed, effect_error, invalid_state};
use crate::artifacts::{CardType, Catalog, CombatStateFilter, ControllerRelation, ControllerSeatBinding, ObjectPredicate, instruction::UntapSnapshotScope};
use crate::compat::CharacteristicFactsAccessExt as _;
use crate::events::CommittedTapCause;
use crate::host::{EffectsPermanentsHost, MatchContext};
use crate::scheduler::StackEntry;
use crate::state::{State, Zone};
use crate::wire::{Error, Target};
use np_card_program::vocabulary::attachment_events::AttachedPlayerAttackReward;

pub fn tap_selection_while_source_remains_tapped(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate) -> Result<EffectProgress, Error> {
    let selected = host.select_battlefield(state, catalog, predicate, MatchContext { controller: entry.object.controller, source: entry.object.source })?;
    let mut changed = !host.commit_public_tap_state_snapshot(state, catalog, &selected, true).map_err(|e| effect_error(entry, e))?.is_empty();
    if let Some(source) = host.live_battlefield_source(state, entry) && state.object(source).is_ok_and(|c| c.tapped) && !selected.is_empty() {
        for object in selected { changed |= host.lock_untap_while_source_tapped(state, object, source).map_err(|e| effect_error(entry, e))?; }
    }
    Ok(completed(changed))
}

pub fn execute(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate, tapped: bool, exclude_source: bool, target_player: Option<u8>) -> Result<EffectProgress, Error> {
    if host.entry_attached_player_attack_reward(state, catalog, entry)? == Some(AttachedPlayerAttackReward::UntapNonland) {
        let seat = if predicate.controller_seat.is_some() {
            if host.opponent_attacking_attached_player(state, catalog, entry, AttachedPlayerAttackReward::UntapNonland)? { Some(entry.object.controller) } else { None }
        } else { Some(entry.object.controller) };
        let Some(seat) = seat else { return Ok(completed(false)) };
        let mut objects = Vec::new();
        for card in state.battlefield().filter(|c| c.tapped && !c.phased_out) {
            let reference = card.reference();
            if host.current_characteristics(state, catalog, reference).map_err(|e| effect_error(entry, e))?.is_some_and(|f| f.controller == seat && !f.has_type(CardType::Land)) {
                objects.push(reference);
            }
        }
        let emitted = host.commit_public_tap_state_snapshot(state, catalog, &objects, false).map_err(|e| effect_error(entry, e))?;
        return Ok(completed(!emitted.is_empty()));
    }
    if predicate.controller_seat == Some(ControllerSeatBinding::DefendingPlayer) {
        let objects = host.defending_creature_selection(state, catalog, entry, predicate)?;
        let emitted = host.commit_public_tap_state_snapshot(state, catalog, &objects, tapped).map_err(|e| effect_error(entry, e))?;
        return Ok(completed(!emitted.is_empty()));
    }
    let target_seat = match target_player {
        Some(slot) => match host.current_bound_target(state, entry, usize::from(slot))? {
            None => return Ok(completed(false)),
            Some(Target::Player { seat }) => Some(seat),
            Some(_) => return Err(invalid_state("set_public_tap_state target_player needs a player target")),
        },
        None => None,
    };
    let contextual = predicate.controller_seat == Some(ControllerSeatBinding::ContextPlayer);
    let target_seat = if contextual {
        let player = host.grouped_player_hit(state, entry)?;
        if !state.player(player)?.in_game { return Ok(completed(false)); }
        Some(player)
    } else { target_seat };
    let mut predicate = predicate.clone();
    if contextual { predicate.controller_seat = None; }
    let predicate = &predicate;
    let source = host.live_battlefield_source(state, entry);
    let context = MatchContext { controller: entry.object.controller, source };
    let only_source = predicate == &ObjectPredicate { zones: vec![Zone::Battlefield], is_source: true, ..Default::default() };
    let mut objects = Vec::new();
    for card in state.battlefield() {
        if card.zone != Zone::Battlefield || card.phased_out || (card.face_down && !(only_source && target_seat.is_none())) { continue; }
        let reference = card.reference();
        if (exclude_source && source == Some(reference)) || card.tapped == tapped { continue; }
        if only_source && target_seat.is_none() { if source == Some(reference) { objects.push(reference); } continue; }
        let Some(facts) = host.current_characteristics(state, catalog, reference).map_err(|e| effect_error(entry, e))? else { continue; };
        if target_seat.is_some_and(|seat| facts.controller != seat) { continue; }
        if host.matches_with_state(state, catalog, card, &facts, predicate, context) { objects.push(reference); }
    }
    if objects.is_empty() { return Ok(completed(false)); }
    let emitted = host.commit_ordinary_taps(state, catalog, &objects, tapped, CommittedTapCause::Effect).map_err(|e| effect_error(entry, e))?;
    Ok(completed(!emitted.is_empty()))
}

pub fn execute_tap_lands_and_empty_mana(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, target: u8) -> Result<EffectProgress, Error> {
    let seat = match host.current_bound_target(state, entry, usize::from(target))? {
        Some(Target::Player { seat }) => seat,
        None => return Ok(completed(false)),
        Some(_) => return Err(invalid_state("tap and empty mana requires a player target")),
    };
    let mut lands = Vec::new();
    for card in state.battlefield().filter(|c| !c.phased_out && !c.tapped) {
        let object = card.reference();
        if host.current_characteristics(state, catalog, object).map_err(|e| effect_error(entry, e))?.is_some_and(|f| f.controller == seat && f.has_type(CardType::Land)) { lands.push(object); }
    }
    if !lands.is_empty() { host.commit_ordinary_taps(state, catalog, &lands, true, CommittedTapCause::Effect).map_err(|e| effect_error(entry, e))?; }
    host.empty_mana_pool(state, seat).map_err(|e| effect_error(entry, e))?;
    Ok(completed(true))
}

pub fn execute_untap_snapshot(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate, target_player: Option<u8>, use_target_player_untap: bool) -> Result<EffectProgress, Error> {
    let target_seat = match target_player {
        Some(slot) => match host.current_bound_target(state, entry, usize::from(slot))? {
            Some(Target::Player { seat }) => Some(seat),
            Some(_) => return Err(invalid_state("tap snapshot requires its player target")),
            None => return Ok(completed(false)),
        },
        None => None,
    };
    let named_untap = if use_target_player_untap { Some(target_seat.ok_or_else(|| invalid_state("tap snapshot lost its designated untap seat"))?) } else { None };
    let mut predicate = predicate.clone();
    let controller = if let Some(seat) = target_seat { predicate.controller = ControllerRelation::ContextController; seat } else { entry.object.controller };
    let objects = host.select_battlefield(state, catalog, &predicate, MatchContext { controller, source: host.live_battlefield_source(state, entry) })?;
    let changes: Vec<_> = objects.iter().copied().filter(|o| state.object(*o).is_ok_and(|c| !c.tapped)).collect();
    if !changes.is_empty() { host.commit_public_tap_state_snapshot(state, catalog, &changes, true).map_err(|e| effect_error(entry, e))?; }
    for &object in &objects {
        (if let Some(seat) = named_untap { host.prohibit_actor_untap(state, object, seat) } else { host.prohibit_next_untap(state, object, 1) }).map_err(|e| effect_error(entry, e))?;
    }
    Ok(completed(!objects.is_empty()))
}

pub fn execute_freeze_snapshot(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, scope: UntapSnapshotScope) -> Result<EffectProgress, Error> {
    let mut predicate = ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() };
    let target = match scope {
        UntapSnapshotScope::AttackingCreatures => { predicate.types_all = vec![CardType::Creature]; predicate.combat_state = Some(CombatStateFilter::Attacking); None }
        UntapSnapshotScope::TargetPlayerLands | UntapSnapshotScope::TargetOpponentCreaturesAndLands => {
            let Some(Target::Player { seat }) = host.current_bound_target(state, entry, 0)? else { return Ok(completed(false)); };
            predicate.controller = ControllerRelation::ContextController;
            predicate.types_any = if scope == UntapSnapshotScope::TargetPlayerLands { vec![CardType::Land] } else { vec![CardType::Creature, CardType::Land] };
            Some(seat)
        }
    };
    let objects = host.select_battlefield(state, catalog, &predicate, MatchContext { controller: target.unwrap_or(entry.object.controller), source: None })?;
    for &object in &objects {
        (if let Some(seat) = target { host.prohibit_actor_untap(state, object, seat) } else { host.prohibit_next_untap(state, object, 1) }).map_err(|e| effect_error(entry, e))?;
    }
    Ok(completed(!objects.is_empty()))
}

pub fn tap_target_for_mana_value(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<EffectProgress, Error> {
    let Some(object) = host.legal_bound_object(state, catalog, entry, 0)? else { return Ok(completed(false)); };
    if host.commit_public_tap_state_snapshot(state, catalog, &[object], true).map_err(|e| effect_error(entry, e))?.is_empty() { return Ok(completed(false)); }
    let amount = host.mana_value_of(state, catalog, object)?.ok_or_else(|| invalid_state("tapped creature lost its mana value"))?;
    if amount > 0 { host.produce_fixed_effect_mana(state, catalog, entry, entry.object.controller, [0, 0, 0, 0, 0, amount]).map_err(|e| effect_error(entry, e))?; }
    Ok(completed(true))
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn taps_all_opponent_creatures_and_skips_own_and_noncreatures() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn untaps_own_permanents_and_leaves_opponents_tapped() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn exclude_source_keeps_live_battlefield_source_unchanged() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn tap_snapshot_keeps_already_tapped_members_and_distinguishes_untap_owners() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn target_player_affects_only_targeted_seat_in_multiplayer() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn untap_removes_stun_counter_instead_of_untapping_cr_122_1d() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn already_in_target_state_is_noop_and_emits_no_tap_events() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn skips_phased_out_permanents() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn target_player_rejects_non_player_and_respects_opponent_predicate() {}

}
