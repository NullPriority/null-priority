//! Source-correlated Awaken program shape and its two persistent land results.

use super::{AbilityDefinition, AbilityId, AbilityKind, CardType, ControllerRelation, CounterKind,
    Keyword, ManaCost, ObjectPredicate, Operation, TargetRequirement};
use np_game_types::object::Zone;
use np_game_types::error::{Error, ErrorCode};

pub fn paid_program(
    normal: &AbilityDefinition, id: AbilityId, mana: ManaCost, count: u32,
) -> Result<AbilityDefinition, Error> {
    if normal.kind != AbilityKind::Spell || normal.has_mode_shape() || normal.costs.is_some()
        || normal.instructions.is_empty() || !normal.target_groups.is_empty()
        || normal.targets.len() > 1 || count == 0 || id == normal.id
    {
        return Err(Error::new(ErrorCode::InvalidArtifact,
            "Awaken requires one exact ordinary spell and its added land"));
    }
    let slot = normal.targets.len() as u8;
    let mut paid=normal.clone();
    paid.id=id;
    paid.kind=AbilityKind::AwakenedSpell { mana, normal_ability:normal.id.clone(), count };
    // Two fixed target clauses may select the same permanent. Flat slots do
    // not impose distinctness and remain available to the spell-copy owner.
    paid.targets.push(TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], types_any: vec![CardType::Land],
            controller: ControllerRelation::ContextController, ..Default::default()
        },
    });
    paid.instructions.extend([
        Operation::AddCounters {target:slot,kind:CounterKind::PlusOnePlusOne,count},
        Operation::ModifyTargetCharacteristics {
            target:slot,until_controller_next_turn:false,derived_base:None,persistent:true,
            base_power:Some(0),base_toughness:Some(0),card_types:Some(vec![CardType::Creature]),
            colors:None,subtypes:Some(vec!["elemental".into()]),keywords:vec![Keyword::Haste],
            retain_types:true,retain_creature_subtypes:true,remove_all_abilities:false,
        }
    ]);
    Ok(paid)
}

pub(crate) fn validates_pair(normal: &AbilityDefinition, paid: &AbilityDefinition) -> bool {
    matches!(&paid.kind, AbilityKind::AwakenedSpell { mana, normal_ability, count }
        if normal_ability == &normal.id
            && paid_program(normal,paid.id.clone(),*mana,*count).is_ok_and(|expected| expected == *paid))
}
