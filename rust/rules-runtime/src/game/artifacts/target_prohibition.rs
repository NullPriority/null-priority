//! Thin runtime shim forwarding target-prohibition evaluation to `np-rules-sba-artifacts`.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use crate::game::actions::TargetContext;
use crate::game::artifacts::AbilityKind;
#[cfg(test)]
use crate::game::artifacts::{CardType, ManaColor};
use crate::game::layers::{CharacteristicFacts, CharacteristicRead, active_source_abilities};
use crate::game::state::{Card, ObjectRef, State};
#[cfg(test)]
use crate::game::state::{AttachmentTarget, SeatId, Zone};
use crate::game::wire::Error;
use np_rules_sba_artifacts::artifacts::target_prohibition::{
    TargetProhibitionCallbacks, TargetProhibitionContext,
};

pub use np_rules_sba_artifacts::artifacts::target_prohibition::{
    TargetProhibitionAffected, TargetProhibitionControllerRelation,
    TargetProhibitionRestriction, TargetProhibitionRestrictionExt, TargetProhibitionRule,
    TargetProhibitionSourceKind,
};

struct FrameTargetProhibitionCallbacks<'a, 'b> {
    frame: &'a CharacteristicRead<'b>,
}

impl TargetProhibitionCallbacks for FrameTargetProhibitionCallbacks<'_, '_> {
    fn current_characteristics(
        &self,
        object: ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, Error> {
        self.frame.current(object)
    }

    fn active_target_prohibitions(
        &self,
        source: ObjectRef,
    ) -> Result<Vec<TargetProhibitionRule>, Error> {
        let Some(abilities) = active_source_abilities(self.frame, source)? else {
            return Ok(Vec::new());
        };
        Ok(abilities
            .programs
            .into_iter()
            .filter_map(|ability| match &ability.kind {
                AbilityKind::TargetProhibition { rule } => Some(rule.clone()),
                _ => None,
            })
            .collect())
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
    np_rules_sba_artifacts::artifacts::target_prohibition::blocked_by_target_prohibitions(
        state,
        &FrameTargetProhibitionCallbacks { frame },
        TargetProhibitionContext {
            actor: context.actor,
            source: context.source,
            source_stack: context.source_stack,
        },
        target_card,
        target_facts,
        source_facts,
    )
}

/// Returns `true` when an active battlefield Aura/permanent with
/// `excludes_other_auras` prohibits `candidate_aura` from enchanting `target_object`
/// (CR 303.4, e.g. Anti-Magic Aura).
pub fn excludes_other_auras_for(
    frame: &CharacteristicRead<'_>,
    target_object: ObjectRef,
    candidate_aura: ObjectRef,
) -> Result<bool, Error> {
    np_rules_sba_artifacts::artifacts::target_prohibition::excludes_other_auras_for(
        frame.state(),
        &FrameTargetProhibitionCallbacks { frame },
        target_object,
        candidate_aura,
    )
}
#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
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
