//! Thin forwarding shim over `np_rules_scheduler_flows::child_cast`.

use np_rules_scheduler_flows::child_cast as fl;
pub use np_rules_state_data::scheduler::child_cast::{ChildAuthority, ChildMana, ChildQuote, ChildSelections};
pub use fl::ChildRequest;
pub(crate) use super::ChildQuoteExt;
pub(crate) use np_rules_scheduler_flows::child_cast::{ChildManaExt, ChildSelectionsExt};

use super::FLOWS;
use crate::game::artifacts::Catalog;
use crate::game::events::EventId;
use crate::game::scheduler::{NativeDecisionReceipt, StackEntry, Work};
use crate::game::state::{ObjectRef, SeatId, StackId, State, Zone};
use crate::game::wire::{Error, Offer, Selection};

pub(crate) fn accepted(state: &State, entry: &StackEntry, grant: &NativeDecisionReceipt) -> bool {
    fl::accepted(state, entry, grant)
}
pub(crate) fn is_parent(state: &State, entry: &StackEntry) -> bool {
    fl::is_parent(state, entry)
}
pub(crate) fn is_cipher_child(state: &State, child: &StackEntry) -> bool {
    fl::is_cipher_child(state, child)
}
pub(crate) fn is_closed_cohort_parent(state: &State, parent: &StackEntry) -> bool {
    fl::is_closed_cohort_parent(state, parent)
}
pub(crate) fn suspend_creature_cast(state: &State, catalog: &Catalog, receipt: EventId) -> Result<Option<(EventId, ObjectRef, SeatId)>, Error> {
    fl::suspend_creature_cast(&FLOWS, state, catalog, receipt)
}
pub(crate) fn validate_receipt(state: &State, catalog: &Catalog, entry: &StackEntry, origin: Zone) -> Result<(), Error> {
    fl::validate_receipt(&FLOWS, state, catalog, entry, origin)
}
pub(crate) fn validates_foreign_resolution_cast(state: &State, catalog: &Catalog, source: ObjectRef, actor: SeatId) -> bool {
    fl::validates_foreign_resolution_cast(&FLOWS, state, catalog, source, actor)
}
pub(crate) fn declare(state: &State, catalog: &Catalog, parent: &StackEntry, request: ChildRequest) -> Result<Option<Offer>, Error> {
    fl::declare(&FLOWS, state, catalog, parent, request).map(|o| o.map(|c| c.offer))
}
pub(crate) fn cast_declared(state: &mut State, catalog: &Catalog, parent: &StackEntry, request: ChildRequest, selection: &Selection, grant: &NativeDecisionReceipt) -> Result<(), Error> {
    fl::cast_declared(&FLOWS, state, catalog, parent, request, selection, grant)
}
pub(crate) fn quote_declared(state: &State, catalog: &Catalog, parent: &StackEntry, request: ChildRequest, prefix: &Selection) -> Result<crate::game::actions::PaymentQuote, Error> {
    fl::quote_declared(&FLOWS, state, catalog, parent, request, prefix).map(super::flows_host::quote_to_rt)
}
pub(crate) fn validate_history(state: &State, catalog: &Catalog) -> Result<(), Error> {
    fl::validate_history(&FLOWS, state, catalog)
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::actions;
    use crate::game::artifacts::ManaCost;
    use crate::game::artifacts::cast_permissions::CastMethod;
    use crate::game::artifacts::action_targets::{DamageShare, DeclaredTargetGroup};
    use crate::game::artifacts::cost::{CostDeclaration, ModeId};
    use crate::game::scheduler::SchedulerEvent;
    use crate::game::state::ObjectId;
    use crate::game::wire::DecisionId;
    use np_rules_scheduler_flows::child_cast::{
        is_terminal_nonmodal, price_matches, same_incarnation_step,
    };
    #[test]
    fn child_parent_cursor_requires_exact_terminal_nonmodal_instruction() {
        assert!(is_terminal_nonmodal(false, 0, 1));
        assert!(is_terminal_nonmodal(false, 2, 3));
        assert!(!is_terminal_nonmodal(false, 1, 3));
        assert!(!is_terminal_nonmodal(true, 2, 3));
        assert!(!is_terminal_nonmodal(false, 0, 0));
        assert!(!is_terminal_nonmodal(false, usize::MAX, 0));
    }

    #[test]
    fn printed_child_seals_modal_group_and_damage_declarations() {
        use crate::game::artifacts::action_targets::TargetGroupId;
        let mut declaration = CostDeclaration {
            declared_modes: vec![ModeId(0), ModeId(2)],
            target_groups: vec![DeclaredTargetGroup {
                group: TargetGroupId(1),
                count: 1,
                controllers: vec![SeatId(1)],
            }],
            damage_shares: vec![DamageShare {
                group: TargetGroupId(1),
                occurrence: 0,
                amount: 3,
            }],
            ..Default::default()
        };
        let choices = ChildSelections::from_declaration(&declaration);
        let saved = serde_json::to_vec(&choices).unwrap();
        let restored: ChildSelections = serde_json::from_slice(&saved).unwrap();
        assert!(restored.matches(&declaration));
        declaration.declared_modes.swap(0, 1);
        assert!(!restored.matches(&declaration));
        declaration.declared_modes.swap(0, 1);
        declaration.target_groups[0].count = 2;
        assert!(!restored.matches(&declaration));
        declaration.target_groups[0].count = 1;
        declaration.damage_shares[0].amount = 4;
        assert!(!restored.matches(&declaration));
        declaration.damage_shares[0].amount = 3;
        declaration.kicker_paid = true;
        assert!(!restored.matches(&declaration));
    }

    #[test]
    fn child_quote_roundtrip_preserves_origin_parent_price_and_subject() {
        let q = ChildQuote {
            parent: StackId(9),
            announcement: EventId(18),
            instruction: 1,
            actor: SeatId(1),
            source: ObjectRef {
                id: ObjectId(77),
                incarnation: 3,
            },
            origin: Zone::Hand,
            limit: 4,
            ability: "fixture:spell".into(),
            price: actions::QuotedManaPrice {
                generic: 2,
                colored: [0; 6],
            },
            spent: [0, 0, 0, 0, 0, 2],
            authority: ChildAuthority::Existing,
            mana: ChildMana::Free,
            announced_x: None,
            targets: Vec::new(),
            selections: ChildSelections::default(),
            default_destination: None,
        };
        let event = SchedulerEvent::ResolutionCastCommitted {
            child: StackId(10),
            decision: DecisionId(23),
            revision: 24,
            quote: Box::new(q.clone()),
        };
        let saved = serde_json::to_value(&event).unwrap();
        assert_eq!(
            serde_json::from_value::<SchedulerEvent>(saved.clone()).unwrap(),
            event
        );
        let mut forged = saved;
        forged["quote"]["extra_method"] = serde_json::json!("overload");
        assert!(serde_json::from_value::<SchedulerEvent>(forged).is_err());
    }
    #[test]
    fn child_alternative_price_retains_fixed_mana_and_requires_exact_x_declaration() {
        let base = ManaCost {
            generic: 2,
            colored: [0, 0, 0, 1, 0, 0],
        };
        let fixed = ChildMana::Alternative { base, x_units: 0 };
        assert_eq!(fixed.base(), base);
        assert_eq!(fixed.method(), CastMethod::Printed);
        assert!(fixed.admits_x(None));
        assert!(!fixed.admits_x(Some(0)));
        let variable = ChildMana::Alternative { base, x_units: 1 };
        assert!(variable.admits_x(Some(0)));
        assert!(variable.admits_x(Some(7)));
        assert!(!variable.admits_x(None));
        assert!(ChildMana::Free.admits_x(Some(0)));
        assert!(!ChildMana::Free.admits_x(Some(1)));
    }

    #[test]
    fn child_receipt_price_requires_colored_costs_and_exact_tax() {
        let price = actions::QuotedManaPrice {
            generic: 2,
            colored: [1, 0, 0, 0, 0, 0],
        };
        assert!(price_matches(price, [1, 0, 0, 0, 0, 2]));
        assert!(!price_matches(price, [0, 0, 0, 0, 0, 3]));
        assert!(!price_matches(price, [1, 0, 0, 0, 0, 1]));
        assert!(!price_matches(price, [1, 0, 0, 0, 0, 3]));
    }
    #[test]
    fn child_receipt_cannot_cross_a_blink_or_a_different_physical_card() {
        let object = |id, incarnation| ObjectRef {
            id: ObjectId(id),
            incarnation,
        };
        assert!(same_incarnation_step(object(1, 1), object(1, 2)));
        assert!(!same_incarnation_step(object(1, 1), object(1, 3)));
        assert!(!same_incarnation_step(object(1, 1), object(2, 2)));
        assert!(!same_incarnation_step(object(1, u32::MAX), object(1, 0)));
    }
}
