//! Thin binding exposing `np-rules-host-scheduler`'s [`SchedulerAdapter`] as
//! `RuntimeSchedulerFlowsHost`, plus conversion helpers used by `scheduler.rs`
//! and `child_cast.rs`.

use np_rules_host_scheduler::SchedulerAdapter;
use np_rules_scheduler_flows::host::{PaymentQuote, QuoteDomainUpdate, QuotedSlotDomain, Work};

use super::core_host::RuntimeSchedulerCallbacks;
use crate::game::{
    actions::{self, PaymentQuote as RtPaymentQuote, QuotedSlotDomain as RtQuotedSlotDomain},
    scheduler::Work as RtWork,
};

pub(crate) type RuntimeSchedulerFlowsHost = SchedulerAdapter<RuntimeSchedulerCallbacks>;
#[allow(non_upper_case_globals)]
pub(crate) const RuntimeSchedulerFlowsHost: RuntimeSchedulerFlowsHost =
    SchedulerAdapter(RuntimeSchedulerCallbacks);

pub(super) fn work_from_rt(work: RtWork) -> Work {
    match work {
        RtWork::Issue(seat, kind) => Work::Issue(seat, kind),
        RtWork::Priority(seat) => Work::Priority(seat),
        RtWork::OpenRound => Work::OpenRound,
        RtWork::ContinueOpening => Work::ContinueOpening,
        RtWork::BeginTurn { fixture } => Work::BeginTurn { fixture },
        RtWork::Enter(step) => Work::Enter(step),
        RtWork::Resolve => Work::Resolve,
        RtWork::DamageAssignments => Work::DamageAssignments,
        RtWork::Check(after) => Work::Check(after),
        RtWork::PlaceWaiting { resume, recheck } => Work::PlaceWaiting { resume, recheck },
        RtWork::PlaceBatch { triggers, resume } => Work::PlaceBatch { triggers, resume },
        RtWork::Done => Work::Done,
    }
}

pub(super) fn work_to_rt(work: Work) -> RtWork {
    match work {
        Work::Issue(seat, kind) => RtWork::Issue(seat, kind),
        Work::Priority(seat) => RtWork::Priority(seat),
        Work::OpenRound => RtWork::OpenRound,
        Work::ContinueOpening => RtWork::ContinueOpening,
        Work::BeginTurn { fixture } => RtWork::BeginTurn { fixture },
        Work::Enter(step) => RtWork::Enter(step),
        Work::Resolve => RtWork::Resolve,
        Work::DamageAssignments => RtWork::DamageAssignments,
        Work::Check(after) => RtWork::Check(after),
        Work::PlaceWaiting { resume, recheck } => RtWork::PlaceWaiting { resume, recheck },
        Work::PlaceBatch { triggers, resume } => RtWork::PlaceBatch { triggers, resume },
        Work::Done => RtWork::Done,
    }
}

pub(super) fn quote_from_rt(quote: RtPaymentQuote) -> PaymentQuote {
    PaymentQuote {
        next: quote.next,
        can_finish: quote.can_finish,
        price: quote.price,
        updates: quote
            .updates
            .into_iter()
            .map(|u| QuoteDomainUpdate {
                slot: u.slot,
                domain: match u.domain {
                    RtQuotedSlotDomain::Unchanged => QuotedSlotDomain::Unchanged,
                    RtQuotedSlotDomain::Inactive => QuotedSlotDomain::Inactive,
                    RtQuotedSlotDomain::Constrained { min, max, options } => {
                        QuotedSlotDomain::Constrained { min, max, options }
                    }
                },
            })
            .collect(),
    }
}

pub(super) fn quote_to_rt(quote: PaymentQuote) -> RtPaymentQuote {
    RtPaymentQuote {
        next: quote.next,
        can_finish: quote.can_finish,
        price: quote.price,
        updates: quote
            .updates
            .into_iter()
            .map(|u| actions::QuoteDomainUpdate {
                slot: u.slot,
                domain: match u.domain {
                    QuotedSlotDomain::Unchanged => RtQuotedSlotDomain::Unchanged,
                    QuotedSlotDomain::Inactive => RtQuotedSlotDomain::Inactive,
                    QuotedSlotDomain::Constrained { min, max, options } => {
                        RtQuotedSlotDomain::Constrained { min, max, options }
                    }
                },
            })
            .collect(),
    }
}
