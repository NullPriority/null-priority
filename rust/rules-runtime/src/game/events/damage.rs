//! Thin shim forwarding to np_rules_events_domains::damage.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;
pub use np_rules_events_domains::damage::{DamageBasisExt, DamageProgress};
#[allow(unused_imports)]
use super::{CommittedTapCause, DepartureCause, DepartureDemand, DepartureReceipt, DrawFacts, DrawMode, Event, EventError, EventId, EventKind, LibraryActionKind, PaidDepartureKind, Subscription, Timing, Trigger, TriggerContext, TriggerId, TriggerReceiptId, TriggerSpec, ZoneArrival, ZoneContinuation, ZoneDraft, ZoneOptions, ZoneProgress, ZoneProposal};
#[allow(unused_imports)]
use crate::game::artifacts::{
    AbilityDefinition, AbilityId, CardDefinition, CardId, CardType, Catalog, CounterKind,
    ManaBundle, ManaColor, ManaCost, ManaRetention, ManaSpendRestriction, ObjectPredicate,
};
#[allow(unused_imports)]
use crate::game::combat::{AttackDeclaration, AttackRecipient, DeclaredBlockPair};
#[allow(unused_imports)]
use crate::game::layers::CharacteristicFacts;
#[allow(unused_imports)]
use crate::game::scheduler::{StackEntry, Step};
#[allow(unused_imports)]
use crate::game::state::{Card, ManaPool, ManaSourceLot, ObjectRef, RoomDoor, SeatId, StackId, State, Zone};
#[allow(unused_imports)]
use std::collections::{BTreeMap, BTreeSet};

pub use np_rules_state_data::events::damage::{CombatDamageSourceFacts, CounterRemovalSpec, DamageContinuation, DamageKeywords, DamageModifier, DamageModifierEffect, DamageProposal, DamageProtectionFacts, DamageScope, DamageSource, DamageTarget, DynamicShieldFilter, ModifierId, NewDamageModifier, PreventionAftermath, PreventionAmount, ReplacementChoice, ReplacementOption, ReplacementSelection, SourceColors};
pub use np_rules_events_domains::damage::{DamageOutcome, DamageProtectionFactsExt, SourceColorsExt, DamageSourceExt, NewDamageModifierExt, ModifierStateExt, DamageContinuationExt, DamageDraft};
pub use np_rules_events_domains::damage::damage_outcome;
pub use np_rules_events_domains::damage::validate_damage_outcomes;
pub use np_rules_events_domains::damage::register_damage_modifier;
pub use np_rules_events_domains::damage::prohibit_prevention_this_turn;
pub use np_rules_events_domains::damage::expire_damage_modifiers;

pub fn prepare_damage_with_catalog(state: &State, catalog: &Catalog, proposals: Vec<DamageProposal>) -> Result<DamageProgress, EventError> {
    np_rules_events_domains::damage::prepare_damage_with_catalog(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, proposals)
}
pub fn validate_damage_continuation_with_catalog(state: &State, catalog: &Catalog, suspended: &DamageContinuation) -> Result<(), EventError> {
    np_rules_events_domains::damage::validate_damage_continuation_with_catalog(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, suspended)
}
pub fn resume_damage_with_catalog(state: &State, catalog: &Catalog, mut suspended: DamageContinuation, selection: ReplacementSelection) -> Result<DamageProgress, EventError> {
    np_rules_events_domains::damage::resume_damage_with_catalog(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, suspended, selection)
}
pub fn commit_damage_with_catalog(state: &mut State, catalog: &Catalog, draft: DamageDraft) -> Result<(), EventError> {
    np_rules_events_domains::damage::commit_damage_with_catalog(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, draft)
}
pub fn commit_damage_with_catalog_cause(state: &mut State, catalog: &Catalog, draft: DamageDraft, cause: Option<EventId>) -> Result<(), EventError> {
    np_rules_events_domains::damage::commit_damage_with_catalog_cause(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, draft, cause)
}
pub fn commit_combat_damage(state: &mut State, catalog: &Catalog, draft: DamageDraft) -> Result<Vec<EventId>, EventError> {
    np_rules_events_domains::damage::commit_combat_damage(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, draft)
}

#[cfg(test)]
mod aftermath_tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;

    #[test]
    fn create_tokens_aftermath_requires_matching_aftermath_token() {
        let missing = NewDamageModifier {
            scope: DamageScope::Target(DamageTarget::Player(SeatId(0))),
            effect: DamageModifierEffect::Prevent {
                amount: PreventionAmount::All,
                aftermath: Some(PreventionAftermath::CreateTokens {
                    controller: SeatId(0),
                    per_damage: 1,
                }),
            },
            label: "Inkshield".into(),
            expires_after_turn: Some(1),
            combat: Some(true),
            application_group: None,
            source: None,
            scope_filter: None,
            aftermath_token: None,
        };
        assert!(missing.validate().is_err());

        let zero_factor = NewDamageModifier {
            aftermath_token: Some("tok:inkling".into()),
            effect: DamageModifierEffect::Prevent {
                amount: PreventionAmount::All,
                aftermath: Some(PreventionAftermath::CreateTokens {
                    controller: SeatId(0),
                    per_damage: 0,
                }),
            },
            ..missing.clone()
        };
        assert!(zero_factor.validate().is_err());

        let stray_token = NewDamageModifier {
            effect: DamageModifierEffect::Prevent {
                amount: PreventionAmount::All,
                aftermath: None,
            },
            aftermath_token: Some("tok:inkling".into()),
            ..missing.clone()
        };
        assert!(stray_token.validate().is_err());

        let valid = NewDamageModifier {
            aftermath_token: Some("tok:inkling".into()),
            ..missing
        };
        assert!(valid.validate().is_ok());
    }

    #[test]
    fn reflect_to_source_creature_or_controller_allows_prevent_all() {
        let source = DamageSource {
            object: None,
            controller: SeatId(0),
            keywords: DamageKeywords::default(),
            colors: SourceColors::default(),
            protection_creature: Some(false),
        };
        let valid = NewDamageModifier {
            scope: DamageScope::Any,
            effect: DamageModifierEffect::Prevent {
                amount: PreventionAmount::All,
                aftermath: Some(PreventionAftermath::ReflectToSourceCreatureOrController {
                    source,
                    per_damage: 1,
                }),
            },
            label: "Comeuppance".into(),
            expires_after_turn: Some(1),
            combat: None,
            application_group: Some("$stack:1".into()),
            source: None,
            scope_filter: None,
            aftermath_token: None,
        };
        assert!(valid.validate().is_ok());

        let zero_factor = NewDamageModifier {
            effect: DamageModifierEffect::Prevent {
                amount: PreventionAmount::All,
                aftermath: Some(PreventionAftermath::ReflectToSourceCreatureOrController {
                    source,
                    per_damage: 0,
                }),
            },
            ..valid
        };
        assert!(zero_factor.validate().is_err());
    }
}
