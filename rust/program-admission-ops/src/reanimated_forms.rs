use crate::AdmissionCatalog;
use np_program_mechanics::artifacts::{
    AbilityDefinition, AbilityKind, CardType, ObjectPredicate, Operation, TargetRequirement, TriggerEvent,
    action_targets::{TargetCount, TargetGroup, TargetGroupId},
    instruction::ReanimatedForm,
};
use np_game_types::object::Zone;

pub fn target_matches(requirement: &TargetRequirement, form: ReanimatedForm, spell: bool) -> bool {
    let base = ObjectPredicate { zones: vec![Zone::Graveyard], ..Default::default() };
    let creature = ObjectPredicate { types_any: vec![CardType::Creature], ..base.clone() };
    match (form, spell, requirement) {
        (ReanimatedForm::BlackZombie, true,
            TargetRequirement::Object { predicate } | TargetRequirement::AnyGraveyard {
                predicate, maximum_mana_value: None,
            }) => *predicate == creature,
        (ReanimatedForm::BlackZombie | ReanimatedForm::Phyrexian, false,
            TargetRequirement::OwnGraveyard { predicate, maximum_mana_value: None }) => *predicate == creature,
        (ReanimatedForm::FlyingSpiritCreature, false,
            TargetRequirement::OwnGraveyard { predicate, maximum_mana_value: Some(3) }) => {
            let alternatives = [CardType::Artifact, CardType::Creature, CardType::Enchantment].map(|kind| {
                ObjectPredicate {
                    types_all: vec![kind],
                    subtypes_none: if kind == CardType::Enchantment { vec!["aura".into()] } else { vec![] },
                    ..base.clone()
                }
            });
            predicate.any_of.len() == alternatives.len()
                && alternatives.iter().all(|branch| predicate.any_of.contains(branch))
                && *predicate == ObjectPredicate { any_of: predicate.any_of.clone(), ..base }
        }
        _ => false,
    }
}

pub fn admits(
    catalog: &impl AdmissionCatalog, ability: &AbilityDefinition, targets: &[TargetRequirement],
    instructions: &[Operation], groups: &[TargetGroup], slot: u8, form: ReanimatedForm,
) -> bool {
    if catalog.schema_version() != 6 || slot != 0 || ability.has_mode_shape()
        || instructions != [Operation::ReanimateWithForm { target: slot, form }]
    {
        return false;
    }
    let self_attack = matches!(ability.kind, AbilityKind::Triggered { event: TriggerEvent::SelfAttacked });
    match form {
        ReanimatedForm::BlackZombie => {
            let spell = ability.kind == AbilityKind::Spell;
            let loyalty = matches!(&ability.kind, AbilityKind::Activated { activation }
                if activation.cost.loyalty_delta == Some(-3)
                    && activation.result == np_program_mechanics::artifacts::ActivationResult::Stack);
            (spell || loyalty) && groups.is_empty()
                && matches!(targets, [target] if target_matches(target, form, spell))
        }
        ReanimatedForm::Phyrexian => {
            self_attack && ability.targets.is_empty() && ability.target_groups.is_empty() && groups.is_empty()
                && matches!(targets, [target] if target_matches(target, form, false))
                && instructions != ability.instructions
        }
        ReanimatedForm::FlyingSpiritCreature => {
            self_attack && targets.is_empty()
                && matches!(groups, [group] if target_matches(&group.requirement, form, false)
                    && matches!(group.count, TargetCount::UpTo(1) | TargetCount::Range { minimum: 0, maximum: 1 })
                    && *group == TargetGroup::new(TargetGroupId(0), group.requirement.clone(), group.count.clone()))
        }
    }
}
