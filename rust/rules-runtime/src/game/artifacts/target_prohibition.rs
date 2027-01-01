//! Evaluate authored target-prohibition rules against live runtime facts.

use crate::game::actions::TargetContext;
use crate::game::artifacts::{AbilityKind, CardType};
#[cfg(test)]
use crate::game::artifacts::ManaColor;
use crate::game::layers::{CharacteristicFacts, CharacteristicRead, active_source_abilities};
use crate::game::scheduler::{StackKind, stack};
use crate::game::state::{AttachmentTarget, Card, ObjectRef, SeatId, State, Zone};
use crate::game::wire::Error;

pub use np_card_program::artifacts::target_prohibition::{
    TargetProhibitionAffected, TargetProhibitionControllerRelation,
    TargetProhibitionRestriction, TargetProhibitionRule, TargetProhibitionSourceKind,
};

pub trait TargetProhibitionRestrictionExt {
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
    context: TargetContext,
) -> Option<TargetProhibitionSourceKind> {
    if let Some(stack_id) = context.source_stack {
        let entry = stack(state).iter().find(|entry| entry.id == stack_id)?;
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
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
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
        let Some(abilities) = active_source_abilities(frame, source_ref)? else {
            continue;
        };
        for ability in abilities.programs {
            let AbilityKind::TargetProhibition { rule } = &ability.kind else {
                continue;
            };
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
    frame: &CharacteristicRead<'_>,
    target_object: ObjectRef,
    candidate_aura: ObjectRef,
) -> Result<bool, Error> {
    let state = frame.state();
    let Ok(target_card) = state.object(target_object) else {
        return Ok(false);
    };
    let Some(target_facts) = frame.current(target_object)? else {
        return Ok(false);
    };
    for permanent in state.battlefield() {
        let source_ref = permanent.reference();
        if source_ref == candidate_aura {
            continue;
        }
        let Some(abilities) = active_source_abilities(frame, source_ref)? else {
            continue;
        };
        for ability in abilities.programs {
            let AbilityKind::TargetProhibition { rule } = &ability.kind else {
                continue;
            };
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::state::ObjectId;

    fn obj_ref(id: u64) -> ObjectRef {
        ObjectRef {
            id: ObjectId(id),
            incarnation: 0,
        }
    }

    fn dummy_facts(
        reference: ObjectRef,
        controller: u8,
        types: Vec<CardType>,
        subtypes: Vec<&str>,
        colors: Vec<ManaColor>,
    ) -> CharacteristicFacts {
        CharacteristicFacts {
            reference,
            zone: Zone::Battlefield,
            controller: SeatId(u16::from(controller)),
            name: String::new(),
            types,
            subtypes: subtypes.into_iter().map(str::to_string).collect(),
            all_creature_types: false,
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            colors,
            mana_value: None,
            power: None,
            toughness: None,
            keywords: Vec::new(),
            protection: Vec::new(),
            hexproof_from: Vec::new(),
            hexproof_from_qualities: Vec::new(),
            toxic_value: 0,
            declaration_rules: Vec::new(),
            band_qualities: Vec::new(),
        }
    }


    #[test]
    fn target_prohibition_matches_source_qualities_and_relations() {
        let rule_source = obj_ref(1);
        let gy_card = obj_ref(2);
        let opp_creature = obj_ref(3);
        let own_creature = obj_ref(4);

        let creature_facts =
            dummy_facts(own_creature, 0, vec![CardType::Creature], vec![], vec![]);
        let nongreen_spell =
            dummy_facts(obj_ref(10), 1, vec![CardType::Instant], vec![], vec![ManaColor::Black]);
        let green_spell =
            dummy_facts(obj_ref(11), 1, vec![CardType::Instant], vec![], vec![ManaColor::Green]);
        let aura_spell =
            dummy_facts(obj_ref(12), 1, vec![CardType::Enchantment], vec!["aura"], vec![ManaColor::White]);
        let artifact_ability =
            dummy_facts(obj_ref(13), 1, vec![CardType::Artifact], vec![], vec![]);

        // Ground Seal: graveyard only, any spell or ability
        let ground_seal = TargetProhibitionRestriction {
            schema_version: 1,
            affected: TargetProhibitionAffected::GraveyardCards,
            controller_relation: TargetProhibitionControllerRelation::Any,
            kinds: vec![
                TargetProhibitionSourceKind::Ability,
                TargetProhibitionSourceKind::Spell,
            ],
            colors_any: Vec::new(),
            colors_none: Vec::new(),
            types_all: Vec::new(),
            subtypes_all: Vec::new(),
            excludes_other_auras: false,
        };
        assert!(ground_seal.affects(
            rule_source,
            SeatId(0),
            None,
            gy_card,
            SeatId(1),
            Zone::Graveyard,
            &creature_facts,
        ));
        assert!(!ground_seal.affects(
            rule_source,
            SeatId(0),
            None,
            own_creature,
            SeatId(0),
            Zone::Battlefield,
            &creature_facts,
        ));
        assert!(ground_seal.matches_source(SeatId(0), SeatId(0), TargetProhibitionSourceKind::Spell, None));
        assert!(ground_seal.matches_source(SeatId(0), SeatId(1), TargetProhibitionSourceKind::Ability, None));

        // Gaea's Revenge: nongreen spells
        let gaea_spell = TargetProhibitionRestriction {
            schema_version: 1,
            affected: TargetProhibitionAffected::Source,
            controller_relation: TargetProhibitionControllerRelation::Any,
            kinds: vec![TargetProhibitionSourceKind::Spell],
            colors_any: Vec::new(),
            colors_none: vec![ManaColor::Green],
            types_all: Vec::new(),
            subtypes_all: Vec::new(),
            excludes_other_auras: false,
        };
        assert!(gaea_spell.affects(
            rule_source,
            SeatId(0),
            None,
            rule_source,
            SeatId(0),
            Zone::Battlefield,
            &creature_facts,
        ));
        assert!(!gaea_spell.affects(
            rule_source,
            SeatId(0),
            None,
            opp_creature,
            SeatId(1),
            Zone::Battlefield,
            &creature_facts,
        ));
        assert!(gaea_spell.matches_source(
            SeatId(0),
            SeatId(1),
            TargetProhibitionSourceKind::Spell,
            Some(&nongreen_spell),
        ));
        assert!(!gaea_spell.matches_source(
            SeatId(0),
            SeatId(1),
            TargetProhibitionSourceKind::Spell,
            Some(&green_spell),
        ));

        // Fiendslayer Paladin: black or red spells opponents control
        let fiendslayer = TargetProhibitionRestriction {
            schema_version: 1,
            affected: TargetProhibitionAffected::Source,
            controller_relation: TargetProhibitionControllerRelation::ActingOpponent,
            kinds: vec![TargetProhibitionSourceKind::Spell],
            colors_any: vec![ManaColor::Black, ManaColor::Red],
            colors_none: Vec::new(),
            types_all: Vec::new(),
            subtypes_all: Vec::new(),
            excludes_other_auras: false,
        };
        assert!(fiendslayer.matches_source(
            SeatId(0),
            SeatId(1),
            TargetProhibitionSourceKind::Spell,
            Some(&nongreen_spell),
        ));
        assert!(!fiendslayer.matches_source(
            SeatId(0),
            SeatId(0),
            TargetProhibitionSourceKind::Spell,
            Some(&nongreen_spell),
        ));

        // Bartel Runeaxe / Tetsuo Umezawa: Aura spells
        let no_auras = TargetProhibitionRestriction {
            schema_version: 1,
            affected: TargetProhibitionAffected::Source,
            controller_relation: TargetProhibitionControllerRelation::Any,
            kinds: vec![TargetProhibitionSourceKind::Spell],
            colors_any: Vec::new(),
            colors_none: Vec::new(),
            types_all: Vec::new(),
            subtypes_all: vec!["aura".to_string()],
            excludes_other_auras: false,
        };
        assert!(no_auras.matches_source(
            SeatId(0),
            SeatId(1),
            TargetProhibitionSourceKind::Spell,
            Some(&aura_spell),
        ));
        assert!(!no_auras.matches_source(
            SeatId(0),
            SeatId(1),
            TargetProhibitionSourceKind::Spell,
            Some(&nongreen_spell),
        ));

        // Artifact Ward: abilities from artifact sources
        let artifact_ward = TargetProhibitionRestriction {
            schema_version: 1,
            affected: TargetProhibitionAffected::AttachedCreature,
            controller_relation: TargetProhibitionControllerRelation::Any,
            kinds: vec![TargetProhibitionSourceKind::Ability],
            colors_any: Vec::new(),
            colors_none: Vec::new(),
            types_all: vec![CardType::Artifact],
            subtypes_all: Vec::new(),
            excludes_other_auras: false,
        };
        assert!(artifact_ward.matches_source(
            SeatId(0),
            SeatId(1),
            TargetProhibitionSourceKind::Ability,
            Some(&artifact_ability),
        ));
        assert!(!artifact_ward.matches_source(
            SeatId(0),
            SeatId(1),
            TargetProhibitionSourceKind::Spell,
            Some(&artifact_ability),
        ));
    }
}
