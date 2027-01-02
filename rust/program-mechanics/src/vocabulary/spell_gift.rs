//! Immutable spell gift program contracts.

use crate::artifacts::AbilityDefinition;
use crate::artifacts::AbilityKind;
use crate::artifacts::CardType;
use crate::artifacts::MechanicsCatalog;
use crate::artifacts::ManaColor;
use crate::artifacts::Operation;
use crate::artifacts::cost::CostSpec;
use crate::artifacts::cost::GiftCostSpec;
use crate::artifacts::cost::GiftKind;
use crate::artifacts::instruction::DelayedScheduleTiming;
use crate::artifacts::instruction::LinkedBlinkSubject;
use crate::artifacts::instruction::LinkedExileSubject;
use np_game_types::object::ExileLinkLifetime;

pub fn fish_token(ability: &AbilityDefinition) -> Option<&str> {
    if !LinkedBlinkSubject::AnnouncedNontokenCreature.matches_source(ability)
        || !matches!(ability.kind, AbilityKind::Spell)
        || ability.costs.as_ref() != Some(&CostSpec {
            gift: Some(GiftCostSpec { kind: GiftKind::Fish }), ..Default::default()
        })
    {
        return None;
    }
    match ability.instructions.as_slice() {
        [
            Operation::CreatePromisedToken { token },
            Operation::LinkedExileSetup {
                lifetime: ExileLinkLifetime::LinkedSourceEffect,
                subject: LinkedExileSubject::DelayedBlinkSet { selection: LinkedBlinkSubject::AnnouncedNontokenCreature },
            },
            Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::LinkedReturnNextEndStep,
                bind_source: true, object_binding: None, ..
            },
        ] => Some(token),
        _ => None,
    }
}

pub fn admitted(catalog: &impl MechanicsCatalog, ability: &AbilityDefinition, token: &str) -> bool {
    catalog.schema_version() == 6 && fish_token(ability) == Some(token)
        && catalog.token(token).is_some_and(|definition| {
            definition.card_types == [CardType::Creature] && definition.subtypes == ["fish"]
            && definition.colors == [ManaColor::Blue] && !definition.legendary
            && definition.power == Some(1) && definition.toughness == Some(1)
            && definition.abilities.is_empty() && definition.keywords.is_empty()
        })
}
