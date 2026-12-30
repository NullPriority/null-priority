//! One current and prospective characteristic evaluator for admitted object predicates.

mod continuity;
mod facts;
mod forms;
mod hand_limit;
mod influence;
mod keyword_order;
mod modifiers;
mod phasing;
mod predicates;
mod quantities;
mod soulbond;
mod state_marks;
#[cfg(test)]
mod tests;

use serde::{Deserialize, Serialize};

use super::artifacts::{CardDefinition, Catalog, Keyword};
use super::state::Card;
use super::wire::{Error, ErrorCode};

pub use continuity::{SourceContinuityHistory, SourceContinuitySnapshot, SourceTransition};
pub use influence::{InfluenceOrigin, InfluenceSnapshot, InfluenceTurn};
pub use phasing::{
    LayersRuleModes, PhaseReturn, PhaseStatusUpdate, PhasingLifecycle, PhasingRecord,
    plan_departed_phasing_ready,
    plan_departure_phase_in, plan_phase_in, plan_phase_out, plan_untap_phasing,
};
pub use facts::{
    CastingSubject, CharacteristicFacts, casting_characteristics, current_characteristics,
    effective_creature, printed_mana_value,
};
pub(crate) use facts::{CharacteristicRead, activation_available, active_source_abilities, granted_equips};
pub(crate) use hand_limit::{HandLimit, hand_limit};
pub use modifiers::{
    Duration, Modifier, TimedModifier, add_declaration_restriction_until_end_of_turn,
    add_until_end_of_turn, add_until_end_of_turn_set, expire_end_of_turn, prune_stale_modifiers,
    remove_keywords_until_end_of_turn_set, validate_journal,
};
pub(crate) use predicates::matches_any;
pub use predicates::{MatchContext, matches, matches_source_facts, select_battlefield};
pub use quantities::{
    ReadStage, public_condition_holds, read_quantity, read_quantity_wide, read_source_stat,
    read_target_stat,
};
pub use state_marks::{PermanentStatusChange, PermanentStatuses};
pub use soulbond::{PreparedSoulbond, SoulbondMember, SoulbondPair};
pub(crate) use soulbond::{
    expired_soulbond_pairs, live_soulbond_partner, prepare_soulbond, soulbond_candidates,
    validate_soulbond_book,
};

/// Original V1 pack value, converted after verifying that wire's digest.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RecipientSelector {
    ControlledCreatures,
    OtherControlledCreatures,
    AllCreatures,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct StaticModifier {
    pub selector: RecipientSelector,
    pub modifier: Modifier,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct EffectiveCreature {
    pub power: i32,
    pub toughness: i32,
    pub keywords: Vec<Keyword>,
}

impl EffectiveCreature {
    pub fn has_keyword(&self, keyword: Keyword) -> bool {
        self.keywords.contains(&keyword)
    }
}

fn definition<'a>(catalog: &'a Catalog, card: &Card) -> Result<&'a CardDefinition, Error> {
    catalog.card(&card.definition).ok_or_else(|| {
        Error::new(
            ErrorCode::InvalidState,
            format!(
                "live object has an unknown card definition: {}",
                card.definition
            ),
        )
    })
}
