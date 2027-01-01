//! Snapshot creature cohorts and propagate the selected combat abilities together.

use super::{EffectProgress, completed, effect_error, invalid_state};
use crate::game::artifacts::continuous::{GrantedAbility, HexproofQuality};
use crate::game::artifacts::instruction::CombatKeywordSuite;
use crate::game::artifacts::{CardType, Catalog, Keyword};
use crate::game::events::{self, EventKind};
use crate::game::layers::{self, Modifier};
use crate::game::scheduler::{SchedulerEvent, StackEntry};
use crate::game::state::State;
use crate::game::wire::Error;

fn shared(suite: CombatKeywordSuite, keyword: Keyword) -> bool {
    use CombatKeywordSuite::*;
    use Keyword::*;
    match keyword {
        Flying | FirstStrike | DoubleStrike | Trample | Vigilance => true,
        Deathtouch | Haste | Hexproof | Indestructible | Lifelink | Menace | Reach | Skulk =>
            suite == BeginningCombat,
        Fear | Plainswalk | Islandwalk | Swampwalk | Mountainwalk | Forestwalk => suite == Upkeep,
        keyword => suite == Upkeep && keyword.is_qualified_landwalk(),
    }
}

pub(super) fn execute(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    suite: CombatKeywordSuite,
) -> Result<EffectProgress, Error> {
    if !entry.trigger_occurrence.is_some_and(|receipt| {
        matches!(events::event_at(state, receipt.cause).map(|row| &row.kind),
            Some(EventKind::Scheduler(SchedulerEvent::StepBegan { step, .. })) if *step == suite.step())
    }) {
        return Err(invalid_state("combat keyword sharing needs its original step receipt"));
    }
    let mut recipients = Vec::new();
    let mut modifier = Modifier::default();
    for card in state.battlefield().filter(|card| !card.phased_out) {
        let reference = card.reference();
        let Some(facts) = layers::current_characteristics(state, catalog, reference)
            .map_err(|error| effect_error(entry, error))?
            .filter(|facts| facts.controller == entry.object.controller && facts.has_type(CardType::Creature))
        else {
            continue;
        };
        recipients.push(reference);
        for keyword in facts.keywords {
            if shared(suite, keyword) && !modifier.keywords.contains(&keyword) {
                modifier.keywords.push(keyword);
            }
        }
        match suite {
            CombatKeywordSuite::Upkeep => {
                for quality in facts.protection {
                    if !modifier.protection.contains(&quality) {
                        modifier.protection.push(quality);
                    }
                }
            }
            CombatKeywordSuite::BeginningCombat => {
                let colors = facts.hexproof_from.into_iter().map(|color| HexproofQuality::Color { color });
                for quality in facts.hexproof_from_qualities.into_iter().chain(colors) {
                    let ability = GrantedAbility::HexproofFrom { quality };
                    if !modifier.granted_abilities.contains(&ability) {
                        modifier.granted_abilities.push(ability);
                    }
                }
            }
        }
    }
    if modifier.is_empty() {
        return Ok(completed(false));
    }
    layers::add_until_end_of_turn_set(state, catalog, &recipients, modifier)?;
    Ok(completed(true))
}
