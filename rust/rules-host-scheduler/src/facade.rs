//! Generic forwarding facades over [`np_rules_scheduler_core`] and
//! [`np_rules_scheduler_flows`], parameterized by `C: SchedulerHostCallbacks`.
//!
//! Keeps `np-rules-native`'s `game::scheduler` thin while centralizing
//! forwarding wrappers and host-binding extension trait definitions in
//! `np-rules-host-scheduler`.

use std::fmt::Display;

use crate::{SchedulerAdapter, SchedulerHostCallbacks};
use np_rules_state_data::wire::{Error, ErrorCode};

pub fn invalid_state(error: impl Display) -> Error {
    Error::new(ErrorCode::InvalidState, error.to_string())
}

pub mod cascade {
    use super::{SchedulerAdapter, SchedulerHostCallbacks};
    use np_rules_scheduler_flows::cascade as c;
    use np_rules_scheduler_flows::host::Work;
    use np_rules_state_data::artifacts::Catalog;
    use np_rules_state_data::events::{EventError, EventId, Trigger};
    use np_rules_state_data::scheduler::{NativeDecisionReceipt, StackEntry};
    use np_rules_state_data::state::{SeatId, StackId, State};
    use np_rules_state_data::wire::{Error, Offer, Selection};

    pub use c::{is_program, is_trigger, DECLINE_SLOT, PROGRAM};

    #[inline]
    pub fn discover<C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, state: &mut State, catalog: &Catalog, cast: EventId) -> Result<(), EventError> {
        c::discover(host, state, catalog, cast)
    }
    #[inline]
    pub fn validate_trigger<C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, state: &State, catalog: &Catalog, trigger: &Trigger) -> Result<(), EventError> {
        c::validate_trigger(host, state, catalog, trigger)
    }
    #[inline]
    pub fn decision_offers<C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, state: &State, catalog: &Catalog, parent: StackId, scan: EventId, actor: SeatId) -> Result<Vec<Offer>, Error> {
        c::decision_offers(host, state, catalog, parent, scan, actor)
    }
    #[inline]
    pub fn resolve<C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, catalog: &Catalog, state: &mut State, entry: &StackEntry) -> Result<Work, Error> {
        c::resolve(host, catalog, state, entry)
    }
    #[inline]
    pub fn respond<C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, state: &mut State, catalog: &Catalog, parent: StackId, scan: EventId, offer: &Offer, selection: &Selection, grant: &NativeDecisionReceipt) -> Result<Work, Error> {
        c::respond(host, state, catalog, parent, scan, offer, selection, grant)
    }
    #[inline]
    pub fn validate_history<C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, state: &State, catalog: &Catalog) -> Result<(), Error> {
        c::validate_history(host, state, catalog)
    }
    #[inline]
    pub fn validate_stack<C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error> {
        c::validate_stack(host, state, catalog, entry)
    }
}

pub mod copied_choices {
    use super::{SchedulerAdapter, SchedulerHostCallbacks};
    use np_rules_scheduler_flows::copied_choices as cc;
    use np_rules_state_data::artifacts::Catalog;
    use np_rules_state_data::events::{EventId, ZoneArrival};
    use np_rules_state_data::scheduler::StackEntry;
    use np_rules_state_data::state::{SeatId, State};
    use np_rules_state_data::wire::{Error, Target};

    pub use cc::{has_original_choices, recorded_x, stored_copy};
    pub use np_rules_state_data::scheduler::copied_choices::Choices;

    #[inline]
    pub fn announced_x<C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, catalog: &Catalog, state: &State, entry: &StackEntry) -> Option<u32> {
        cc::announced_x(host, catalog, state, entry)
    }
    #[inline]
    pub fn valid_original<C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, state: &State, catalog: &Catalog, entry: &StackEntry) -> bool {
        cc::valid_original(host, state, catalog, entry)
    }
    #[inline]
    pub fn checked<'a, C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, catalog: &Catalog, state: &'a State, entry: &StackEntry, arrival: Option<&ZoneArrival>) -> Option<(EventId, &'a Choices)> {
        cc::checked(host, catalog, state, entry, arrival)
    }
    #[inline]
    pub fn paid_or_inherited_gift<C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, catalog: &Catalog, state: &State, entry: &StackEntry) -> Result<Option<SeatId>, Error> {
        cc::paid_or_inherited_gift(host, catalog, state, entry)
    }
    #[inline]
    pub fn choices_to_copy<C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, catalog: &Catalog, state: &State, original: &StackEntry, controller: SeatId, replacements: Option<&[Target]>) -> Result<Option<(EventId, Choices)>, Error> {
        cc::choices_to_copy(host, catalog, state, original, controller, replacements)
    }
}

pub mod dungeon_disclosure {
    pub use np_rules_scheduler_core::scheduler::dungeon_disclosure::*;
}

pub mod miracle {
    use super::{SchedulerAdapter, SchedulerHostCallbacks};
    use np_card_program::artifacts::AbilityDefinition;
    use np_rules_scheduler_flows::miracle as m;
    use np_rules_state_data::artifacts::Catalog;
    use np_rules_state_data::events::{EventError, EventId, Trigger};
    use np_rules_state_data::scheduler::StackEntry;
    use np_rules_state_data::state::{ObjectRef, SeatId, State};

    pub use m::{is_permission, revealed, RevealExt2, DECLINE, REVEAL};
    pub use np_rules_state_data::scheduler::miracle::{Reveal, TurnReveal};

    #[inline]
    pub fn permission<'a, C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, catalog: &'a Catalog, definition: &str) -> Option<&'a AbilityDefinition> {
        m::permission(host, catalog, definition)
    }
    #[inline]
    pub fn public_hand_source<C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, state: &State, catalog: &Catalog, source: ObjectRef) -> bool {
        m::public_hand_source(host, state, catalog, source)
    }
    #[inline]
    pub fn request<C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, state: &State, catalog: &Catalog, actor: SeatId, draw: EventId) -> Option<Reveal> {
        m::request(host, state, catalog, actor, draw)
    }
    #[inline]
    pub fn validate_trigger<C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, state: &State, catalog: &Catalog, trigger: &Trigger) -> Result<(), EventError> {
        m::validate_trigger(host, state, catalog, trigger)
    }
    #[inline]
    pub fn is_entry<C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, catalog: &Catalog, entry: &StackEntry) -> bool {
        m::is_entry(host, catalog, entry)
    }
}

pub mod policies {
    use super::{SchedulerAdapter, SchedulerHostCallbacks};
    use np_rule_kernel::priority::yield_policy::{Step, WindowTime};
    use np_rules_scheduler_core::scheduler::policies as p;
    use np_rules_state_data::state::{SeatId, State};
    use np_rules_state_data::wire::Error;

    pub use p::{
        active_yield_for_seat, fork_timeline, priority_auto_pass_empty, ActiveYieldView,
        PriorityBoundary, PriorityEdit, PriorityEditReceipt, PriorityHoldView, PriorityStatus,
        PriorityWindowOutcome,
    };

    #[inline]
    pub fn clock_step<C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, state: &State) -> Step {
        p::clock_step(host, state)
    }
    #[inline]
    pub fn edit_priority<C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, state: &mut State, actor: SeatId, edit: &PriorityEdit) -> Result<PriorityEditReceipt, Error> {
        p::edit_priority(host, state, actor, edit)
    }
    #[inline]
    pub fn manual_active_main<C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, state: &State, actor: SeatId) -> bool {
        p::manual_active_main(host, state, actor)
    }
    #[inline]
    pub fn priority_status<C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, state: &State, actor: SeatId) -> Result<PriorityStatus, Error> {
        p::priority_status(host, state, actor)
    }
    #[inline]
    pub fn priority_window_clock<C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, state: &State) -> WindowTime {
        p::priority_window_clock(host, state)
    }
}

pub mod suspend {
    use super::{SchedulerAdapter, SchedulerHostCallbacks};
    use np_card_program::artifacts::AbilityDefinition;
    use np_rules_scheduler_flows::suspend as s;
    use np_rules_state_data::artifacts::Catalog;
    use np_rules_state_data::events::{EventError, EventId, Trigger};
    use np_rules_state_data::state::{ObjectRef, SeatId, State};
    use np_rules_state_data::wire::Error;

    pub use s::{is_permission, valid_live_count, DECLINE_SLOT};

    #[inline]
    pub fn permission<'a, C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, catalog: &'a Catalog, definition: &str) -> Option<&'a AbilityDefinition> {
        s::permission(host, catalog, definition)
    }
    #[inline]
    pub fn finish_exile<C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, catalog: &Catalog, state: &mut State, actor: SeatId, source: ObjectRef, cause: EventId) -> Result<(), Error> {
        s::finish_exile(host, catalog, state, actor, source, cause)
    }
    #[inline]
    pub fn hand_timing<C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, catalog: &Catalog, state: &State, actor: SeatId, source: ObjectRef) -> Result<bool, Error> {
        s::hand_timing(host, catalog, state, actor, source)
    }
    #[inline]
    pub fn upkeep_candidates<C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, state: &State, actor: SeatId) -> Vec<(ObjectRef, u32)> {
        s::upkeep_candidates(host, state, actor)
    }
    #[inline]
    pub fn validate_trigger<C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, state: &State, catalog: &Catalog, trigger: &Trigger) -> Result<(), EventError> {
        s::validate_trigger(host, state, catalog, trigger)
    }
}

pub mod retarget_groups {
    pub use np_rules_scheduler_core::scheduler::retarget_groups::latest;
}

pub mod stack_exile {
    use super::{SchedulerAdapter, SchedulerHostCallbacks};
    use np_card_program::artifacts::Operation;
    use np_rules_scheduler_flows::stack_exile as se;
    use np_rules_state_data::artifacts::Catalog;
    use np_rules_state_data::scheduler::StackEntry;
    use np_rules_state_data::state::State;
    use np_rules_state_data::wire::Error;

    #[inline]
    pub fn counter_opponents_stack_abilities<C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<bool, Error> {
        se::counter_opponents_stack_abilities(host, state, catalog, entry)
    }
    #[inline]
    pub fn exile_stack_spells<C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &Operation) -> Result<bool, Error> {
        se::exile_stack_spells(host, state, catalog, entry, operation)
    }
}

pub mod types {
    pub use np_rules_scheduler_core::scheduler::types::*;
}

pub mod yield_lifetime {
    pub use np_rules_scheduler_core::scheduler::yield_lifetime::*;
}

pub mod top {
    use super::{SchedulerAdapter, SchedulerHostCallbacks};
    use np_card_program::artifacts::Operation;
    use np_rules_scheduler_core::host::{
        AuthorizedLibraryPrompt, AuthorizedPrivatePrompt, OpeningDrawReason, PaymentQuote,
        TombPrompt,
    };
    use np_rules_scheduler_core::scheduler as co;
    use np_rules_state_data::artifacts::Catalog;
    use np_rules_state_data::events::{Event, ZoneChoice};
    use np_rules_state_data::state::{SeatId, State};
    use np_rules_state_data::wire::{
        Command, Decision, Error, OfferId, PaymentQuoteRequest, Transition,
    };

    pub use co::{
        decision_kind, decision_owner, decision_role, miracle_reveal_source,
        pending_trigger_frames, priority_pass_count, stack, validate_command_header,
        StagedResponse,
    };

    #[inline]
    pub fn initialize<C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, catalog: &Catalog, state: &mut State) -> Result<(), Error> {
        co::initialize(host, catalog, state)
    }
    #[inline]
    pub fn initialize_fixture<C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, catalog: &Catalog, state: &mut State) -> Result<(), Error> {
        co::initialize_fixture(host, catalog, state)
    }
    #[inline]
    pub fn decision<C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, catalog: &Catalog, state: &State) -> Result<Option<Decision>, Error> {
        co::decision(host, catalog, state)
    }
    #[inline]
    pub fn optional_effect_body<'a, C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, catalog: &'a Catalog, state: &State, seat: SeatId) -> Option<(OfferId, &'a [Operation])> {
        co::optional_effect_body(host, catalog, state, seat)
    }
    #[inline]
    pub fn entry_prompt<'a, C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, catalog: &Catalog, state: &'a State, viewer: SeatId) -> Result<Option<(OfferId, &'a ZoneChoice)>, Error> {
        co::entry_prompt(host, catalog, state, viewer)
    }
    #[inline]
    pub fn library_prompt<C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, catalog: &Catalog, state: &State, viewer: SeatId) -> Result<Option<(OfferId, AuthorizedLibraryPrompt)>, Error> {
        co::library_prompt(host, catalog, state, viewer)
    }
    #[inline]
    pub fn tomb_prompt<C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, catalog: &Catalog, state: &State, viewer: SeatId) -> Result<Option<TombPrompt>, Error> {
        co::tomb_prompt(host, catalog, state, viewer)
    }
    #[inline]
    pub fn private_selection_prompt<C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, catalog: &Catalog, state: &State, viewer: SeatId) -> Result<Option<(OfferId, AuthorizedPrivatePrompt)>, Error> {
        co::private_selection_prompt(host, catalog, state, viewer)
    }
    #[inline]
    pub fn quote_payment<C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, catalog: &Catalog, state: &State, actor: SeatId, request: &PaymentQuoteRequest) -> Result<PaymentQuote, Error> {
        co::quote_payment(host, catalog, state, actor, request)
    }
    #[inline]
    pub fn submit<C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, catalog: &Catalog, state: &mut State, command: &Command) -> Result<Transition<Event>, Error> {
        co::submit(host, catalog, state, command)
    }
    #[inline]
    pub fn submit_issued<C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, catalog: &Catalog, state: &mut State, command: &Command, issued: &Decision) -> Result<Transition<Event>, Error> {
        co::submit_issued(host, catalog, state, command, issued)
    }
    #[inline]
    pub fn stage_response<C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, catalog: &Catalog, state: &mut State, command: &Command) -> Result<StagedResponse, Error> {
        co::stage_response(host, catalog, state, command)
    }
    #[inline]
    pub fn draw_opening<C: SchedulerHostCallbacks>(host: &SchedulerAdapter<C>, catalog: &Catalog, state: &mut State, seat: SeatId, count: usize, reason: OpeningDrawReason) -> Result<(), Error> {
        co::draw_opening(host, catalog, state, seat, count, reason)
    }
}

/// Generates the 7 host-binding `pub(crate) trait ...Ext` shims in
/// `np-rules-native`'s `game::scheduler` module, binding the caller's
/// zero-sized `CORE` and `FLOWS` adapters without repeating signatures.
#[macro_export]
macro_rules! define_scheduler_ext_traits {
    ($core:expr, $flows:expr, $work_to_rt:path) => {
        pub(crate) trait NativeDecisionReceiptExt: Sized {
            fn matches_child_action(&self, action: &super::wire::Action) -> bool;
            fn seals_child_reply(&self, state: &State, actor: SeatId, slots: &[super::wire::ChoiceSlot], selection: &super::wire::Selection) -> bool;
            fn actor(&self) -> SeatId;
            fn revision(&self) -> u64;
            fn decision(&self) -> DecisionId;
            fn seal_optional_effect(self, state: &mut State, entry: &StackEntry, path: &super::artifacts::InstructionPath) -> Result<Self, Error>;
            fn seal_repeated_effect_choice(&self, state: &mut State, entry: &StackEntry, path: &super::artifacts::InstructionPath, slot: super::wire::ChoiceSlot, selection: &super::wire::Selection) -> Result<(), Error>;
            fn validate_optional_effect(&self, state: &State, entry: &StackEntry, path: &super::artifacts::InstructionPath) -> Result<(), Error>;
            fn can_seal(&self, state: &State, entry: &StackEntry, path: &super::artifacts::InstructionPath) -> bool;
            fn committed_reply<'a>(&self, state: &'a State, entry: &StackEntry, path: &super::artifacts::InstructionPath) -> Option<&'a EventKind>;
            fn seal_tomb_reply(self, state: &mut State, entry: &StackEntry, path: &super::artifacts::InstructionPath, selected: &[super::state::ObjectRef]) -> Result<(), Error>;
            fn seal_effect_objects(self, state: &mut State, entry: &StackEntry, path: &super::artifacts::InstructionPath, selected: &[super::state::ObjectRef]) -> Result<Self, Error>;
            fn committed_effect_objects_event(&self, state: &State, entry: &StackEntry, path: &super::artifacts::InstructionPath, selected: &[super::state::ObjectRef]) -> Result<events::EventId, Error>;
            fn validate_effect_objects(&self, state: &State, entry: &StackEntry, path: &super::artifacts::InstructionPath, selected: &[super::state::ObjectRef]) -> Result<(), Error>;
            fn validate_effect_objects_reply(&self, reply: Option<&EventKind>, entry: &StackEntry, path: &super::artifacts::InstructionPath, selected: &[super::state::ObjectRef]) -> Result<(), Error>;
        }

        impl NativeDecisionReceiptExt for NativeDecisionReceipt {
            fn matches_child_action(&self, action: &super::wire::Action) -> bool {
                np_rules_scheduler_core::scheduler::NativeDecisionReceiptExt::matches_child_action(self, action)
            }
            fn seals_child_reply(&self, state: &State, actor: SeatId, slots: &[super::wire::ChoiceSlot], selection: &super::wire::Selection) -> bool {
                np_rules_scheduler_core::scheduler::NativeDecisionReceiptExt::seals_child_reply(self, state, actor, slots, selection)
            }
            fn actor(&self) -> SeatId { np_rules_scheduler_core::scheduler::NativeDecisionReceiptExt::actor(self) }
            fn revision(&self) -> u64 { np_rules_scheduler_core::scheduler::NativeDecisionReceiptExt::revision(self) }
            fn decision(&self) -> DecisionId { np_rules_scheduler_core::scheduler::NativeDecisionReceiptExt::decision(self) }
            fn seal_optional_effect(self, state: &mut State, entry: &StackEntry, path: &super::artifacts::InstructionPath) -> Result<Self, Error> {
                np_rules_scheduler_core::scheduler::NativeDecisionReceiptExt::seal_optional_effect(self, &$core, state, entry, path)
            }
            fn seal_repeated_effect_choice(&self, state: &mut State, entry: &StackEntry, path: &super::artifacts::InstructionPath, slot: super::wire::ChoiceSlot, selection: &super::wire::Selection) -> Result<(), Error> {
                np_rules_scheduler_core::scheduler::NativeDecisionReceiptExt::seal_repeated_effect_choice(self, &$core, state, entry, path, slot, selection)
            }
            fn validate_optional_effect(&self, state: &State, entry: &StackEntry, path: &super::artifacts::InstructionPath) -> Result<(), Error> {
                np_rules_scheduler_core::scheduler::NativeDecisionReceiptExt::validate_optional_effect(self, state, entry, path)
            }
            fn can_seal(&self, state: &State, entry: &StackEntry, path: &super::artifacts::InstructionPath) -> bool {
                np_rules_scheduler_core::scheduler::NativeDecisionReceiptExt::can_seal(self, state, entry, path)
            }
            fn committed_reply<'a>(&self, state: &'a State, entry: &StackEntry, path: &super::artifacts::InstructionPath) -> Option<&'a EventKind> {
                np_rules_scheduler_core::scheduler::NativeDecisionReceiptExt::committed_reply(self, state, entry, path)
            }
            fn seal_tomb_reply(self, state: &mut State, entry: &StackEntry, path: &super::artifacts::InstructionPath, selected: &[super::state::ObjectRef]) -> Result<(), Error> {
                np_rules_scheduler_core::scheduler::NativeDecisionReceiptExt::seal_tomb_reply(self, &$core, state, entry, path, selected)
            }
            fn seal_effect_objects(self, state: &mut State, entry: &StackEntry, path: &super::artifacts::InstructionPath, selected: &[super::state::ObjectRef]) -> Result<Self, Error> {
                np_rules_scheduler_core::scheduler::NativeDecisionReceiptExt::seal_effect_objects(self, &$core, state, entry, path, selected)
            }
            fn committed_effect_objects_event(&self, state: &State, entry: &StackEntry, path: &super::artifacts::InstructionPath, selected: &[super::state::ObjectRef]) -> Result<events::EventId, Error> {
                np_rules_scheduler_core::scheduler::NativeDecisionReceiptExt::committed_effect_objects_event(self, state, entry, path, selected)
            }
            fn validate_effect_objects(&self, state: &State, entry: &StackEntry, path: &super::artifacts::InstructionPath, selected: &[super::state::ObjectRef]) -> Result<(), Error> {
                np_rules_scheduler_core::scheduler::NativeDecisionReceiptExt::validate_effect_objects(self, state, entry, path, selected)
            }
            fn validate_effect_objects_reply(&self, reply: Option<&EventKind>, entry: &StackEntry, path: &super::artifacts::InstructionPath, selected: &[super::state::ObjectRef]) -> Result<(), Error> {
                np_rules_scheduler_core::scheduler::NativeDecisionReceiptExt::validate_effect_objects_reply(self, reply, entry, path, selected)
            }
        }

        pub(crate) trait ChildQuoteExt: Sized {
            fn mana(&self) -> child_cast::ChildMana;
            fn cohort_exposure(&self) -> Option<events::EventId>;
            fn request(&self) -> child_cast::ChildRequest;
            fn cipher_creation_event(&self, catalog: &Catalog, state: &State) -> Result<Option<events::EventId>, Error>;
            fn permits_foreign_exile_placement(&self, state: &State, catalog: &Catalog, source: super::state::ObjectRef, actor: SeatId) -> bool;
            fn validate_arrival(&self, catalog: &Catalog, state: &State, arrival: events::EventId, successor: super::state::ObjectRef) -> Result<(), Error>;
            fn parent_id(&self) -> super::state::StackId;
            fn matches_parent(&self, parent: &StackEntry) -> bool;
            fn permits_placement(&self, state: &State, object: &StackObject, declaration: &super::artifacts::cost::CostDeclaration) -> bool;
        }

        impl ChildQuoteExt for child_cast::ChildQuote {
            fn mana(&self) -> child_cast::ChildMana { np_rules_scheduler_flows::child_cast::ChildQuoteExt::mana(self) }
            fn cohort_exposure(&self) -> Option<events::EventId> { np_rules_scheduler_flows::child_cast::ChildQuoteExt::cohort_exposure(self) }
            fn request(&self) -> child_cast::ChildRequest { np_rules_scheduler_flows::child_cast::ChildQuoteExt::request(self) }
            fn cipher_creation_event(&self, catalog: &Catalog, state: &State) -> Result<Option<events::EventId>, Error> {
                np_rules_scheduler_flows::child_cast::ChildQuoteExt::cipher_creation_event(self, &$flows, catalog, state)
            }
            fn permits_foreign_exile_placement(&self, state: &State, catalog: &Catalog, source: super::state::ObjectRef, actor: SeatId) -> bool {
                np_rules_scheduler_flows::child_cast::ChildQuoteExt::permits_foreign_exile_placement(self, &$flows, state, catalog, source, actor)
            }
            fn validate_arrival(&self, catalog: &Catalog, state: &State, arrival: events::EventId, successor: super::state::ObjectRef) -> Result<(), Error> {
                np_rules_scheduler_flows::child_cast::ChildQuoteExt::validate_arrival(self, &$flows, catalog, state, arrival, successor)
            }
            fn parent_id(&self) -> super::state::StackId { np_rules_scheduler_flows::child_cast::ChildQuoteExt::parent_id(self) }
            fn matches_parent(&self, parent: &StackEntry) -> bool { np_rules_scheduler_flows::child_cast::ChildQuoteExt::matches_parent(self, parent) }
            fn permits_placement(&self, state: &State, object: &StackObject, declaration: &super::artifacts::cost::CostDeclaration) -> bool {
                np_rules_scheduler_flows::child_cast::ChildQuoteExt::permits_placement(self, state, object, declaration)
            }
        }

        pub(crate) trait ChoicesExt: Sized {
            fn same_selection(&self, prior: &Self) -> bool;
            fn from_paid(catalog: &Catalog, paid: &super::artifacts::cost::PaidCostReceipt) -> Self;
        }

        impl ChoicesExt for copied_choices::Choices {
            fn same_selection(&self, prior: &Self) -> bool {
                np_rules_scheduler_flows::copied_choices::ChoicesExt::same_selection(self, prior)
            }
            fn from_paid(catalog: &Catalog, paid: &super::artifacts::cost::PaidCostReceipt) -> Self {
                np_rules_scheduler_flows::copied_choices::ChoicesExt::from_paid(&$flows, catalog, paid)
            }
        }

        pub(crate) trait EntryFrameExt: Sized {
            fn from_land(state: &mut State, pending: actions::PendingLandPlay, grant: NativeDecisionReceipt) -> Result<Self, Error>;
            fn validate(&self, catalog: &Catalog, state: &State, actor: SeatId) -> Result<(), Error>;
            fn offer(&self) -> Result<Offer, Error>;
            fn authorized_prompt<'a>(&'a self, catalog: &Catalog, state: &State, viewer: SeatId) -> Result<Option<(OfferId, &'a events::ZoneChoice)>, Error>;
        }

        impl EntryFrameExt for np_rules_state_data::scheduler::entry::EntryFrame {
            fn from_land(state: &mut State, pending: actions::PendingLandPlay, grant: NativeDecisionReceipt) -> Result<Self, Error> {
                let fp = np_rules_scheduler_flows::host::PendingLandPlay { announcement: pending.announcement, continuation: pending.continuation };
                np_rules_scheduler_flows::entry::EntryFrameExt::from_land(&$flows, state, fp, grant)
            }
            fn validate(&self, catalog: &Catalog, state: &State, actor: SeatId) -> Result<(), Error> {
                np_rules_scheduler_flows::entry::EntryFrameExt::validate(self, &$flows, catalog, state, actor)
            }
            fn offer(&self) -> Result<Offer, Error> { np_rules_scheduler_flows::entry::EntryFrameExt::offer(self) }
            fn authorized_prompt<'a>(&'a self, catalog: &Catalog, state: &State, viewer: SeatId) -> Result<Option<(OfferId, &'a events::ZoneChoice)>, Error> {
                np_rules_scheduler_flows::entry::EntryFrameExt::authorized_prompt(self, &$flows, catalog, state, viewer)
            }
        }

        pub(crate) trait ResumeExt: Sized {
            fn boundary(self, state: &State) -> super::state::ManaClearBoundary;
            fn finish(self, state: &mut State, catalog: &Catalog) -> Result<Work, Error>;
        }

        impl ResumeExt for np_rules_state_data::scheduler::mana_retention::Resume {
            fn boundary(self, state: &State) -> super::state::ManaClearBoundary {
                np_rules_scheduler_flows::mana_retention::ResumeExt::boundary(self, state)
            }
            fn finish(self, state: &mut State, catalog: &Catalog) -> Result<Work, Error> {
                np_rules_scheduler_flows::mana_retention::ResumeExt::finish(self, &$flows, catalog, state).map($work_to_rt)
            }
        }

        pub(crate) trait RevealExt: Sized {
            fn slot(self, state: &State, catalog: &Catalog, actor: SeatId) -> Result<super::wire::ChoiceSlot, Error>;
            fn respond(self, state: &mut State, catalog: &Catalog, actor: SeatId, selection: &super::wire::Selection) -> Result<(), Error>;
        }

        impl RevealExt for miracle::Reveal {
            fn slot(self, state: &State, catalog: &Catalog, actor: SeatId) -> Result<super::wire::ChoiceSlot, Error> {
                np_rules_scheduler_flows::miracle::RevealExt::slot(self, &$flows, state, catalog, actor)
            }
            fn respond(self, state: &mut State, catalog: &Catalog, actor: SeatId, selection: &super::wire::Selection) -> Result<(), Error> {
                let dummy = Offer { id: OfferId(0), action: super::wire::Action::Choose, choices: Vec::new() };
                np_rules_scheduler_flows::miracle::RevealExt::respond(self, &$flows, state, catalog, actor, &dummy, selection)
            }
        }

        pub(crate) trait TurnRevealExt: Sized {
            fn validate(self, state: &State, catalog: &Catalog, actor: SeatId) -> Result<(), Error>;
        }

        impl TurnRevealExt for miracle::TurnReveal {
            fn validate(self, state: &State, catalog: &Catalog, actor: SeatId) -> Result<(), Error> {
                np_rules_scheduler_flows::miracle::TurnRevealExt::validate(self, &$flows, state, catalog, actor)
            }
        }
    };
}
