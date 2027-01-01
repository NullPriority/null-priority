//! Closed artifact shape for a spell's quoted tap-to-return ability.

use super::{
    AbilityDefinition, AbilityKind, ActivationAccess, ActivationCost, ActivationResult,
    ActivationSpec, ActivationTiming, CardType, ManaCost, ObjectPredicate, Operation,
    TargetRequirement,
};
use np_game_types::object::Zone;
use np_game_types::error::{Error, ErrorCode};

pub fn bounce(id: String) -> AbilityDefinition {
    AbilityDefinition {
        id,
        kind: AbilityKind::Activated {
            activation: ActivationSpec {
                access: ActivationAccess::BattlefieldController,
                timing: ActivationTiming::Priority,
                cost: ActivationCost {
                    mana: ManaCost {
                        generic: 0,
                        colored: [0; 6],
                    },
                    tap_source: true,
                    untap_source: false,
                    sacrifice_source: false,
                    exile_source: false,
                    discard_source: false,
                    life_payment: 0,
                    energy_payment: 0,
                    loyalty_delta: None,
                    crew_power: None,
                    selected_cost: None,
                    station: None,
                },
                result: ActivationResult::Stack,
                spend_restriction: None,
                requirements: Default::default(),
            },
        },
        targets: vec![TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_none: vec![CardType::Land],
                ..ObjectPredicate::default()
            },
        }],
        instructions: vec![Operation::ReturnToHand { target: 0 }],
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        target_groups: Vec::new(),
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
    }
}

pub(crate) fn validate_bounce(ability: &AbilityDefinition) -> Result<(), Error> {
    if !ability.id.is_empty() && bounce(ability.id.clone()) == *ability {
        Ok(())
    } else {
        Err(Error::new(
            ErrorCode::InvalidArtifact,
            "temporary bounce lacks its exact tap cost or target",
        ))
    }
}

pub fn bound_bounce(spell: &AbilityDefinition) -> Option<&AbilityDefinition> {
    let [Operation::GrantTemporaryBounceActivation { ability }] = spell.instructions.as_slice()
    else {
        return None;
    };
    let prefix = spell.id.strip_suffix(":spell:front")?;
    let line = ability
        .id
        .strip_prefix(&format!("{prefix}:ability:granted:front:n"))?;
    let line = line.parse::<u32>().ok().filter(|line| *line > 0)?;
    let creature = TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_any: vec![CardType::Creature],
            ..ObjectPredicate::default()
        },
    };
    (ability.id == format!("{prefix}:ability:granted:front:n{line}")
        && matches!(spell.kind, AbilityKind::Spell)
        && !spell.has_mode_shape()
        && spell.target_groups.is_empty()
        && (spell.targets == [TargetRequirement::Creature] || spell.targets == [creature])
        && validate_bounce(ability).is_ok())
    .then_some(ability.as_ref())
}
