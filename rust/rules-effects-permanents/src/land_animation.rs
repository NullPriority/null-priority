//! Admission and resolution of a land's own temporary creature form.

#[allow(unused_imports)]
use crate::ext_prelude::*;

use super::{EffectProgress, completed, invalid_state};
use crate::artifacts::{CardType, Catalog, Keyword, ManaColor, instruction::LandAnimationBase};
use crate::host::{EffectsPermanentsHost, LayerDuration};
use crate::scheduler::StackEntry;
use crate::state::{FaceState, SeatId, State, Zone};
use crate::wire::{Error, Target};

pub use np_card_program::vocabulary::land_animation::admit;

pub fn execute(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, base: LandAnimationBase, color: ManaColor, subtype: &str, keywords: &[Keyword]) -> Result<EffectProgress, Error> {
    let Some(source) = host.live_battlefield_source(state, entry) else { return Ok(completed(false)); };
    let base = match base {
        LandAnimationBase::PaidX => {
            let paid = host.paid_announced_x(state, catalog, entry)?;
            if paid == 0 { return Err(invalid_state("paid source land animation cannot announce zero")); }
            paid
        }
        LandAnimationBase::GreatestOwnedCommanderManaValue => greatest_owned_commander_mana_value(host, state, catalog, entry.object.controller)?,
    };
    let base = i32::try_from(base).map_err(|_| invalid_state("land animation base exceeds signed range"))?;
    let changed = host.set_source_characteristics_for_duration(state, catalog, source, Some(base), Some(base), Some(vec![CardType::Creature]), Some(vec![color]), Some(vec![subtype.into()]), keywords.to_vec(), true, true, false, LayerDuration::UntilEndOfTurn)?;
    Ok(completed(changed))
}

fn greatest_owned_commander_mana_value(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, owner: SeatId) -> Result<u32, Error> {
    let mut greatest = 0;
    for card in state.cards().filter(|c| c.owner == owner && c.commander.is_some() && c.zone != Zone::Outside) {
        let amount = if card.face_down { 0 }
        else if matches!(card.zone, Zone::Battlefield | Zone::Stack) && !card.phased_out {
            host.current_characteristics(state, catalog, card.reference())?.and_then(|f| f.mana_value)
                .ok_or_else(|| invalid_state("live commander lacks a mana value"))?
        } else {
            let definition = catalog.card(&card.definition).ok_or_else(|| invalid_state("owned commander has no registered definition"))?;
            let face = if card.zone == Zone::Battlefield { card.face_state } else { FaceState::Front };
            host.printed_mana_value_for_face(definition, face, card.zone)
        };
        greatest = greatest.max(amount);
    }
    Ok(greatest)
}

pub use np_card_program::vocabulary::land_animation::admits_combat_step;
pub use np_card_program::vocabulary::land_animation::admit_announced;

pub fn execute_announced(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, amount: &crate::artifacts::quantity::AmountExpr, subtype: &str, keywords: &[Keyword]) -> Result<EffectProgress, Error> {
    let subject = match host.bound_target_group(entry, 0)? {
        [] => return Ok(completed(false)),
        [Target::Object { object }] => *object,
        _ => return Err(invalid_state("targeted land animation changed its declared cohort")),
    };
    if host.legal_target_object(state, catalog, entry, 0)? != Some(subject) { return Ok(completed(false)); }
    let base = host.signed_amount(state, catalog, entry, amount)?;
    let changed = host.set_source_characteristics_for_duration(state, catalog, subject, Some(base), Some(base), Some(vec![CardType::Creature]), None, Some(vec![subtype.into()]), keywords.to_vec(), true, false, false, LayerDuration::UntilEndOfTurn)?;
    Ok(completed(changed))
}
