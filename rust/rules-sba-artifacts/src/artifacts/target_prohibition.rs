//! Evaluate authored target-prohibition rules against live runtime facts.

use super::CardType;
use np_game_catalog::wire::Error;
use np_rules_layers::{CharacteristicFacts, CharacteristicFactsExt as _};
use np_rules_state_data::scheduler::StackKind;
use np_rules_state_data::state::{AttachmentTarget, Card, ObjectRef, SeatId, StackId, State, Zone};

pub use np_card_program::artifacts::target_prohibition::{
    TargetProhibitionAffected, TargetProhibitionControllerRelation,
    TargetProhibitionRestriction, TargetProhibitionRule, TargetProhibitionSourceKind,
};

/// Minimal read-only callback surface for target-prohibition evaluation.
pub trait TargetProhibitionCallbacks {
    fn current_characteristics(
        &self,
        object: ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, Error>;
    fn active_target_prohibitions(
        &self,
        source: ObjectRef,
    ) -> Result<Vec<TargetProhibitionRule>, Error>;
}

/// Targeting source identity decoupled from `rules-runtime::game::actions`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct TargetProhibitionContext {
    pub actor: SeatId,
    pub source: Option<ObjectRef>,
    pub source_stack: Option<StackId>,
}

pub trait TargetProhibitionRestrictionExt: Sized {
    /// Returns whether this restriction applies to the target described by
    /// `(target_ref, target_controller, target_zone, target_facts)` given the
    /// rule's battlefield source `(rule_source_ref, rule_source_controller, rule_source_attached_to)`.
    #[allow(clippy::too_many_arguments)]
    fn affects(
        &self,
        rule_source_ref: ObjectRef,
        rule_source_controller: SeatId,
        rule_source_attached_to: Option<AttachmentTarget>,
        target_ref: ObjectRef,
        target_controller: SeatId,
        target_zone: Zone,
        target_facts: &CharacteristicFacts,
    ) -> bool;

    /// Returns whether this restriction blocks a targeting spell or ability with the
    /// given controller, stack kind, and optional source characteristics.
    fn matches_source(
        &self,
        rule_controller: SeatId,
        actor: SeatId,
        source_kind: TargetProhibitionSourceKind,
        source_facts: Option<&CharacteristicFacts>,
    ) -> bool;
}

impl TargetProhibitionRestrictionExt for TargetProhibitionRestriction {
    /// Returns whether this restriction applies to the target described by
    /// `(target_ref, target_controller, target_zone, target_facts)` given the
    /// rule's battlefield source `(rule_source_ref, rule_source_controller, rule_source_attached_to)`.
    #[allow(clippy::too_many_arguments)]
    fn affects(
        &self,
        rule_source_ref: ObjectRef,
        rule_source_controller: SeatId,
        rule_source_attached_to: Option<AttachmentTarget>,
        target_ref: ObjectRef,
        target_controller: SeatId,
        target_zone: Zone,
        target_facts: &CharacteristicFacts,
    ) -> bool {
        match self.affected {
            TargetProhibitionAffected::Source => {
                target_zone == Zone::Battlefield && target_ref == rule_source_ref
            }
            TargetProhibitionAffected::AttachedCreature => {
                target_zone == Zone::Battlefield
                    && rule_source_attached_to == Some(AttachmentTarget::Object(target_ref))
                    && target_facts.has_type(CardType::Creature)
            }
            TargetProhibitionAffected::GraveyardCards => target_zone == Zone::Graveyard,
            TargetProhibitionAffected::ControlledCreatures => {
                target_zone == Zone::Battlefield
                    && target_controller == rule_source_controller
                    && target_facts.has_type(CardType::Creature)
            }
            TargetProhibitionAffected::Creatures => {
                target_zone == Zone::Battlefield && target_facts.has_type(CardType::Creature)
            }
        }
    }

    /// Returns whether this restriction blocks a targeting spell or ability with the
    /// given controller, stack kind, and optional source characteristics.
    fn matches_source(
        &self,
        rule_controller: SeatId,
        actor: SeatId,
        source_kind: TargetProhibitionSourceKind,
        source_facts: Option<&CharacteristicFacts>,
    ) -> bool {
        if !self.kinds.contains(&source_kind) {
            return false;
        }
        let relation_ok = match self.controller_relation {
            TargetProhibitionControllerRelation::Any => true,
            TargetProhibitionControllerRelation::ActingOpponent
            | TargetProhibitionControllerRelation::SourceOpponent => actor != rule_controller,
        };
        if !relation_ok {
            return false;
        }
        if !self.needs_source_facts() {
            return true;
        }
        let Some(facts) = source_facts else {
            return false;
        };
        if !self.colors_any.is_empty()
            && !facts.colors.iter().any(|color| self.colors_any.contains(color))
        {
            return false;
        }
        if !self.colors_none.is_empty()
            && facts
                .colors
                .iter()
                .any(|color| self.colors_none.contains(color))
        {
            return false;
        }
        if !self
            .types_all
            .iter()
            .all(|required| facts.has_type(*required))
        {
            return false;
        }
        if !self.subtypes_all.iter().all(|required| {
            facts
                .subtypes
                .iter()
                .any(|sub| sub.eq_ignore_ascii_case(required))
        }) {
            return false;
        }
        true
    }
}

fn classify_targeting_source_kind(
    state: &State,
    context: TargetProhibitionContext,
) -> Option<TargetProhibitionSourceKind> {
    if let Some(stack_id) = context.source_stack {
        let entry = state.scheduler.stack.iter().find(|entry| entry.id == stack_id)?;
        return match entry.object.kind {
            StackKind::Spell => Some(TargetProhibitionSourceKind::Spell),
            StackKind::ActivatedAbility | StackKind::TriggeredAbility => {
                Some(TargetProhibitionSourceKind::Ability)
            }
        };
    }
    let source_ref = context.source?;
    let source_card = state.object(source_ref).ok()?;
    if source_card.zone == Zone::Battlefield {
        Some(TargetProhibitionSourceKind::Ability)
    } else {
        Some(TargetProhibitionSourceKind::Spell)
    }
}

/// Returns `true` when any active battlefield permanent's `AbilityKind::TargetProhibition`
/// rule prohibits `context` from targeting `target_card` (CR 601.2c).
pub fn blocked_by_target_prohibitions(
    state: &State,
    callbacks: &impl TargetProhibitionCallbacks,
    context: TargetProhibitionContext,
    target_card: &Card,
    target_facts: &CharacteristicFacts,
    source_facts: Option<&CharacteristicFacts>,
) -> Result<bool, Error> {
    if !matches!(target_card.zone, Zone::Battlefield | Zone::Graveyard) {
        return Ok(false);
    }
    let Some(source_kind) = classify_targeting_source_kind(state, context) else {
        return Ok(false);
    };
    for permanent in state.battlefield() {
        let source_ref = permanent.reference();
        let rules = callbacks.active_target_prohibitions(source_ref)?;
        for rule in rules {
            for restriction in &rule.restrictions {
                if !restriction.affects(
                    source_ref,
                    permanent.controller,
                    permanent.attached_to,
                    target_card.reference(),
                    target_card.controller,
                    target_card.zone,
                    target_facts,
                ) {
                    continue;
                }
                if restriction.matches_source(
                    permanent.controller,
                    context.actor,
                    source_kind,
                    source_facts,
                ) {
                    return Ok(true);
                }
            }
        }
    }
    Ok(false)
}

/// Returns `true` when an active battlefield Aura/permanent with
/// `excludes_other_auras` prohibits `candidate_aura` from enchanting `target_object`
/// (CR 303.4, e.g. Anti-Magic Aura).
pub fn excludes_other_auras_for(
    state: &State,
    callbacks: &impl TargetProhibitionCallbacks,
    target_object: ObjectRef,
    candidate_aura: ObjectRef,
) -> Result<bool, Error> {
    let Ok(target_card) = state.object(target_object) else {
        return Ok(false);
    };
    let Some(target_facts) = callbacks.current_characteristics(target_object)? else {
        return Ok(false);
    };
    for permanent in state.battlefield() {
        let source_ref = permanent.reference();
        if source_ref == candidate_aura {
            continue;
        }
        let rules = callbacks.active_target_prohibitions(source_ref)?;
        for rule in rules {
            if rule.restrictions.iter().any(|r| {
                r.excludes_other_auras
                    && r.affects(
                        source_ref,
                        permanent.controller,
                        permanent.attached_to,
                        target_card.reference(),
                        target_card.controller,
                        target_card.zone,
                        &target_facts,
                    )
            }) {
                return Ok(true);
            }
        }
    }
    Ok(false)
}
