//! Snapshot creature cohorts and propagate the selected combat abilities together.
use super::{EffectProgress, completed, effect_error, invalid_state};
use crate::artifacts::continuous::{GrantedAbility, HexproofQuality};
use crate::artifacts::instruction::CombatKeywordSuite;
use crate::artifacts::{CardType, Catalog, Keyword};
use crate::compat::CharacteristicFactsAccessExt as _;
use crate::events::{EventKind};
use crate::host::{EffectsPermanentsHost, Modifier};
use crate::scheduler::{SchedulerEvent, StackEntry};
use crate::state::State;
use crate::wire::Error;

fn shared(suite: CombatKeywordSuite, keyword: Keyword) -> bool {
    use CombatKeywordSuite::*;
    use Keyword::*;
    match keyword {
        Flying | FirstStrike | DoubleStrike | Trample | Vigilance => true,
        Deathtouch | Haste | Hexproof | Indestructible | Lifelink | Menace | Reach | Skulk => suite == BeginningCombat,
        Fear | Plainswalk | Islandwalk | Swampwalk | Mountainwalk | Forestwalk => suite == Upkeep,
        keyword => suite == Upkeep && keyword.is_qualified_landwalk(),
    }
}

pub fn execute(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, suite: CombatKeywordSuite) -> Result<EffectProgress, Error> {
    if !entry.trigger_occurrence.is_some_and(|r| matches!(host.event_at(state, r.cause).map(|row| &row.kind),
        Some(EventKind::Scheduler(SchedulerEvent::StepBegan { step, .. })) if *step == suite.step()))
    { return Err(invalid_state("combat keyword sharing needs its original step receipt")); }
    let mut recipients = Vec::new();
    let mut modifier = Modifier::default();
    for card in state.battlefield().filter(|c| !c.phased_out) {
        let reference = card.reference();
        let Some(facts) = host.current_characteristics(state, catalog, reference).map_err(|e| effect_error(entry, e))?
            .filter(|f| f.controller == entry.object.controller && f.has_type(CardType::Creature))
        else { continue; };
        recipients.push(reference);
        for keyword in facts.keywords {
            if shared(suite, keyword) && !modifier.keywords.contains(&keyword) { modifier.keywords.push(keyword); }
        }
        match suite {
            CombatKeywordSuite::Upkeep => for q in facts.protection { if !modifier.protection.contains(&q) { modifier.protection.push(q); } },
            CombatKeywordSuite::BeginningCombat => {
                let colors = facts.hexproof_from.into_iter().map(|color| HexproofQuality::Color { color });
                for quality in facts.hexproof_from_qualities.into_iter().chain(colors) {
                    let ability = GrantedAbility::HexproofFrom { quality };
                    if !modifier.granted_abilities.contains(&ability) { modifier.granted_abilities.push(ability); }
                }
            }
        }
    }
    if modifier.is_empty() { return Ok(completed(false)); }
    host.add_until_end_of_turn_set(state, catalog, &recipients, modifier)?;
    Ok(completed(true))
}
