//! Pure arbitration of an already stabilized priority window.
//!
//! This kernel chooses when to ask a pilot. The Game owns legality, pass
//! commitment, stack resolution and continuation. A record adapter can use
//! the same result without serializing native choices through legacy JSON.

use super::yield_policy::{
    ControlScope, OpenGrant, Phase, Step, WindowTime, YieldConsent, YieldInvalidation, YieldPolicy,
    YieldWindow,
};

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum RequestError {
    ForeignPilot,
    StaleAuthority,
    StaleRevision,
    StaleDecision,
    StaleWindow,
}

/// Both values come from scoped grants. The external adapter verifies the
/// credential and binds the caller's revision and decision to its issued stamp.
/// Manual passes remain available in a held window.
pub fn validate_request<S: Eq, D: Eq>(
    current: &OpenGrant<S, D>,
    request: &OpenGrant<S, D>,
) -> Result<(), RequestError> {
    if current.scope.seat != request.scope.seat || current.scope.actor != request.scope.actor {
        return Err(RequestError::ForeignPilot);
    }
    if current.scope != request.scope {
        return Err(RequestError::StaleAuthority);
    }
    if current.issued_at.revision != request.issued_at.revision {
        return Err(RequestError::StaleRevision);
    }
    if current.decision != request.decision {
        return Err(RequestError::StaleDecision);
    }
    if current.issued_at != request.issued_at || current.active_player != request.active_player {
        return Err(RequestError::StaleWindow);
    }
    Ok(())
}

/// Action meaning supplied by the owner of the authorized offer. A waiver
/// key includes the exact source incarnation, ability and relevant choice
/// domains. The kernel never rebuilds or filters the actual offer payload.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum OfferMeaning<I> {
    Pass,
    Concede,
    OrdinaryMana,
    Meaningful,
    WaivableActivation(I),
    Unknown,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct OfferFact<O, I> {
    pub id: O,
    pub meaning: OfferMeaning<I>,
}

impl<I> OfferMeaning<I> {
    fn is_meaningful(&self) -> bool {
        !matches!(self, Self::Pass | Self::Concede | Self::OrdinaryMana)
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
#[cfg_attr(feature = "native-game", derive(serde::Deserialize, serde::Serialize))]
#[cfg_attr(feature = "native-game", serde(rename_all = "snake_case"))]
pub enum HoldStop {
    Phase(Phase),
    Step(Step),
    BeforeOwnTurn,
}

#[derive(Clone, Debug, Eq, PartialEq)]
#[cfg_attr(feature = "native-game", derive(serde::Deserialize, serde::Serialize))]
#[cfg_attr(feature = "native-game", serde(deny_unknown_fields))]
pub struct SeatStops<S> {
    pub active_seat: S,
    pub stops: Vec<HoldStop>,
}

#[derive(Clone, Debug, Eq, PartialEq)]
#[cfg_attr(feature = "native-game", derive(serde::Deserialize, serde::Serialize))]
#[cfg_attr(feature = "native-game", serde(deny_unknown_fields))]
pub struct ActivationWaiver<I> {
    pub turn_sequence: u64,
    pub offers: Vec<I>,
}

#[derive(Clone, Debug, Eq, PartialEq)]
#[cfg_attr(feature = "native-game", derive(serde::Deserialize, serde::Serialize))]
#[cfg_attr(feature = "native-game", serde(deny_unknown_fields))]
pub struct PassTurn<I> {
    pub resume_after_turn: u64,
    /// True only if the authenticated pilot explicitly confirmed this intent.
    pub concede_on_return: bool,
    pub activation_waiver: Option<ActivationWaiver<I>>,
}

#[derive(Clone, Debug, Eq, PartialEq)]
#[cfg_attr(feature = "native-game", derive(serde::Deserialize, serde::Serialize))]
#[cfg_attr(feature = "native-game", serde(deny_unknown_fields))]
pub struct HoldSettings<S, I> {
    pub scope: ControlScope<S>,
    pub preserve_empty: bool,
    pub stops: Vec<HoldStop>,
    pub seat_stops: Vec<SeatStops<S>>,
    pub pass_turn: Option<PassTurn<I>>,
}

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub enum ManualMain {
    #[default]
    Disabled,
    /// Historical stock still permits a matching explicit yield.
    AllowExplicitYield,
    Hold,
}

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct WindowRules {
    pub auto_pass_empty: bool,
    pub manual_main: ManualMain,
}

pub enum NextTurn<'a, S> {
    Known(&'a [S]),
    Uncertain,
    NoTurn,
}

pub enum WindowBoundary<'a, S, D> {
    /// The scheduler has settled internal work and generated a legal catalog.
    Ready {
        members: &'a [S],
    },
    Pending(&'a OpenGrant<S, D>),
}

pub struct WindowFacts<'a, S, D, O, I, A, T> {
    pub boundary: WindowBoundary<'a, S, D>,
    pub position: YieldWindow<'a, S, A, T>,
    pub active_turn_members: &'a [S],
    pub next_turn: NextTurn<'a, S>,
    pub stack_waiting: bool,
    pub offers: &'a [OfferFact<O, I>],
}

pub enum YieldInput<'a, S, D, A, T> {
    None,
    Current(&'a YieldConsent<S, D, A, T>),
    /// The native game supplies a checked result from its committed event
    /// history. The common planner still verifies the issuing authority.
    #[cfg(feature = "native-game")]
    CheckedNative {
        consent: &'a YieldConsent<S, D, A, T>,
        invalidation: Option<YieldInvalidation>,
        stop: bool,
    },
    /// For a verified legacy priority owner, after decoding its scoped
    /// policy and exact catalog signatures. The live Game uses Current.
    VerifiedLegacy(&'a YieldPolicy<S, A, T>),
}

pub struct WindowPolicies<'a, S, D, I, A, T> {
    pub rules: WindowRules,
    pub holds: Option<&'a HoldSettings<S, I>>,
    pub yielded: YieldInput<'a, S, D, A, T>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum WindowError {
    StaleGrant(RequestError),
    InvalidRoster,
    InvalidBoundary,
    InvalidOffers,
    StaleHoldScope,
    InvalidHolds,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum IssueReason {
    GroupDecision,
    HeldStop,
    ManualMain,
    UnknownOffer,
    MeaningfulOffer,
    ExplicitPass,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Disposition<D> {
    KeepDecision(D),
    Issue(IssueReason),
    AutoEmpty,
    ConsentedYield,
    WaivedActivations,
    /// The Game must commit the separately confirmed self-concession through
    /// its usual authority and mandatory departure owner.
    DeferredConcession,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct WindowPlan<D> {
    pub outcome: Disposition<D>,
    pub yield_invalidation: Option<YieldInvalidation>,
    pub matched_hold: bool,
    pub manual_active_main: bool,
}

pub fn plan_window<S: Copy + Eq, D: Copy + Eq, O: Eq, I: Eq, A: Eq, T: Eq>(
    facts: &WindowFacts<'_, S, D, O, I, A, T>,
    policies: WindowPolicies<'_, S, D, I, A, T>,
) -> Result<WindowPlan<D>, WindowError> {
    let position = &facts.position;
    let members = match &facts.boundary {
        WindowBoundary::Ready { members } => *members,
        WindowBoundary::Pending(current) => {
            // A policy cannot consume a pending payment, replacement, or
            // another choice, even when the domain has only one option.
            if current.issued_at.event_sequence > position.time.event_sequence {
                return Err(WindowError::StaleGrant(RequestError::StaleWindow));
            }
            validate_request(
                current,
                &OpenGrant {
                    scope: position.scope,
                    decision: current.decision,
                    active_player: position.active_player,
                    issued_at: WindowTime {
                        event_sequence: current.issued_at.event_sequence,
                        ..position.time
                    },
                },
            )
            .map_err(WindowError::StaleGrant)?;
            return Ok(WindowPlan {
                outcome: Disposition::KeepDecision(current.decision),
                yield_invalidation: None,
                matched_hold: false,
                manual_active_main: false,
            });
        }
    };
    if position.time.turn.turn_sequence == 0
        || position.active_player.is_none()
        || matches!(position.time.turn.step, Step::Opening | Step::Untap)
    {
        return Err(WindowError::InvalidBoundary);
    }
    if members.first() != Some(&position.scope.seat)
        || repeated(members)
        || repeated(facts.active_turn_members)
        || facts.active_turn_members.is_empty()
        || !position
            .active_player
            .is_some_and(|active| facts.active_turn_members.contains(&active))
        || position.holder_on_active_turn
            != facts.active_turn_members.contains(&position.scope.seat)
    {
        return Err(WindowError::InvalidRoster);
    }
    validate_offers(facts.offers)?;

    let manual = position.holder_on_active_turn
        && position.time.turn.step.main_phase()
        && !facts.stack_waiting
        && policies.rules.manual_main != ManualMain::Disabled;
    if members.len() > 1 {
        // A scalar policy cannot waive a teammate's grant.
        return Ok(WindowPlan {
            outcome: Disposition::Issue(IssueReason::GroupDecision),
            yield_invalidation: None,
            matched_hold: false,
            manual_active_main: manual,
        });
    }

    let (held, matched_pass_turn) = if let Some(holds) = policies.holds {
        if holds.scope != position.scope {
            return Err(WindowError::StaleHoldScope);
        }
        validate_holds(holds, position.time.turn.turn_sequence)?;
        let pass_turn = holds.pass_turn.as_ref();
        let returned = pass_turn.is_some_and(|pass| returned_turn(facts, pass));
        if returned
            && position.scope.seat == position.scope.actor
            && pass_turn.is_some_and(|pass| pass.concede_on_return)
        {
            return Ok(WindowPlan {
                outcome: Disposition::DeferredConcession,
                yield_invalidation: None,
                matched_hold: true,
                manual_active_main: manual,
            });
        }
        let preserve = holds.preserve_empty
            || returned
            || holds.stops.iter().any(|&stop| matches_stop(facts, stop))
            || holds.seat_stops.iter().any(|seat| {
                facts.active_turn_members.contains(&seat.active_seat)
                    && seat.stops.iter().any(|&stop| matches_stop(facts, stop))
            });
        (preserve, pass_turn)
    } else {
        (false, None)
    };

    let meaningful = facts
        .offers
        .iter()
        .any(|offer| offer.meaning.is_meaningful());
    let unknown = facts
        .offers
        .iter()
        .any(|offer| matches!(offer.meaning, OfferMeaning::Unknown));
    let (has_yield, yield_invalidation, reached_yield_stop) = match policies.yielded {
        YieldInput::None => (false, None, false),
        YieldInput::Current(consent) => (true, consent.invalidation(position, meaningful), false),
        #[cfg(feature = "native-game")]
        YieldInput::CheckedNative {
            consent,
            invalidation,
            stop,
        } => match consent.validate_restored(position) {
            Ok(()) => (true, invalidation, stop),
            Err(_) => (true, Some(YieldInvalidation::Authority), false),
        },
        YieldInput::VerifiedLegacy(policy) => (
            policy.mode != super::yield_policy::YieldMode::None,
            policy.invalidation(position, meaningful),
            false,
        ),
    };
    let can_yield = has_yield && yield_invalidation.is_none();
    let outcome = if held || reached_yield_stop {
        Disposition::Issue(IssueReason::HeldStop)
    } else if unknown {
        Disposition::Issue(IssueReason::UnknownOffer)
    } else if policies.rules.auto_pass_empty && !meaningful && !manual {
        Disposition::AutoEmpty
    } else if can_yield && (!manual || policies.rules.manual_main == ManualMain::AllowExplicitYield)
    {
        Disposition::ConsentedYield
    } else if !manual
        && !facts.stack_waiting
        && position.scope.seat == position.scope.actor
        && matched_pass_turn
            .and_then(|pass| pass.activation_waiver.as_ref())
            .is_some_and(|waiver| {
                waiver.turn_sequence == position.time.turn.turn_sequence
                    && all_meaningful_offers_waived(facts.offers, waiver)
            })
    {
        Disposition::WaivedActivations
    } else if manual {
        Disposition::Issue(IssueReason::ManualMain)
    } else if meaningful {
        Disposition::Issue(IssueReason::MeaningfulOffer)
    } else {
        Disposition::Issue(IssueReason::ExplicitPass)
    };
    Ok(WindowPlan {
        outcome,
        yield_invalidation,
        matched_hold: held || reached_yield_stop,
        manual_active_main: manual,
    })
}

fn validate_offers<O: Eq, I>(offers: &[OfferFact<O, I>]) -> Result<(), WindowError> {
    if offers
        .iter()
        .filter(|offer| matches!(offer.meaning, OfferMeaning::Pass))
        .count()
        != 1
        || offers
            .iter()
            .enumerate()
            .any(|(i, offer)| offers[..i].iter().any(|prior| prior.id == offer.id))
    {
        return Err(WindowError::InvalidOffers);
    }
    Ok(())
}

pub fn validate_holds<S: Eq, I: Eq>(
    holds: &HoldSettings<S, I>,
    current_turn: u64,
) -> Result<(), WindowError> {
    if !valid_stop_list(&holds.stops)
        || holds.seat_stops.iter().enumerate().any(|(i, seat)| {
            seat.stops.contains(&HoldStop::BeforeOwnTurn)
                || !valid_stop_list(&seat.stops)
                || holds.seat_stops[..i]
                    .iter()
                    .any(|prior| prior.active_seat == seat.active_seat)
        })
    {
        return Err(WindowError::InvalidHolds);
    }
    if let Some(pass) = &holds.pass_turn {
        if pass.resume_after_turn == 0 || pass.resume_after_turn > current_turn {
            return Err(WindowError::InvalidHolds);
        }
        if let Some(waiver) = &pass.activation_waiver
            && (waiver.turn_sequence < pass.resume_after_turn
                || waiver.turn_sequence > current_turn
                || waiver.offers.is_empty()
                || waiver.offers.len() > 64
                || repeated(&waiver.offers))
        {
            return Err(WindowError::InvalidHolds);
        }
    }
    Ok(())
}

fn valid_stop_list(stops: &[HoldStop]) -> bool {
    !repeated(stops)
        && stops.iter().all(|stop| {
            !matches!(
                stop,
                HoldStop::Phase(Phase::Opening) | HoldStop::Step(Step::Opening | Step::Untap)
            )
        })
}

fn repeated<T: Eq>(items: &[T]) -> bool {
    items
        .iter()
        .enumerate()
        .any(|(i, item)| items[..i].contains(item))
}

fn returned_turn<S: Eq, D, O, I, A, T>(
    facts: &WindowFacts<'_, S, D, O, I, A, T>,
    pass: &PassTurn<I>,
) -> bool {
    facts.position.time.turn.turn_sequence > pass.resume_after_turn
        && facts
            .active_turn_members
            .contains(&facts.position.scope.actor)
}

fn matches_stop<S: Eq, D, O, I, A, T>(
    facts: &WindowFacts<'_, S, D, O, I, A, T>,
    stop: HoldStop,
) -> bool {
    let step = facts.position.time.turn.step;
    match stop {
        HoldStop::Phase(phase) => phase == step.phase(),
        HoldStop::Step(boundary) => boundary == step,
        HoldStop::BeforeOwnTurn => {
            step == Step::End
                && match &facts.next_turn {
                    NextTurn::Known(members) => members.contains(&facts.position.scope.actor),
                    NextTurn::Uncertain => true,
                    NextTurn::NoTurn => false,
                }
        }
    }
}

fn is_unique_waivable_key<O, I: Eq>(offers: &[OfferFact<O, I>], key: &I) -> bool {
    offers
        .iter()
        .filter(|offer| {
            matches!(&offer.meaning, OfferMeaning::WaivableActivation(other) if other == key)
        })
        .count()
        == 1
}

fn all_meaningful_offers_waived<O, I: Eq>(
    offers: &[OfferFact<O, I>],
    waiver: &ActivationWaiver<I>,
) -> bool {
    let mut meaningful = offers
        .iter()
        .filter(|offer| offer.meaning.is_meaningful())
        .peekable();
    meaningful.peek().is_some()
        && meaningful.all(|offer| {
            let OfferMeaning::WaivableActivation(ref key) = offer.meaning else {
                return false;
            };
            waiver.offers.contains(key) && is_unique_waivable_key(offers, key)
        })
}

/// Seal only activation IDs explicitly waived on this authorized Pass. The
/// command owner still commits the Pass and installs the resulting consent
/// together in its transaction.
pub fn capture_pass_turn_waiver<S: Eq, D: Eq, O: Eq, I: Eq + Clone>(
    current: &OpenGrant<S, D>,
    request: &OpenGrant<S, D>,
    holds: &HoldSettings<S, I>,
    offers: &[OfferFact<O, I>],
    pass_id: &O,
    ignored: &[O],
) -> Result<Option<ActivationWaiver<I>>, WindowError> {
    validate_request(current, request).map_err(WindowError::StaleGrant)?;
    let turn_sequence = current.issued_at.turn.turn_sequence;
    validate_holds(holds, turn_sequence)?;
    if current.scope != holds.scope || current.scope.seat != current.scope.actor {
        return Err(WindowError::StaleHoldScope);
    }
    validate_offers(offers)?;
    if !offers
        .iter()
        .any(|offer| &offer.id == pass_id && matches!(offer.meaning, OfferMeaning::Pass))
        || ignored.len() > 64
        || repeated(ignored)
    {
        return Err(WindowError::InvalidOffers);
    }
    if ignored.is_empty() {
        return Ok(None);
    }
    if holds.pass_turn.is_none() {
        return Err(WindowError::InvalidHolds);
    }
    let mut keys = Vec::with_capacity(ignored.len());
    for id in ignored {
        let Some(key) = offers.iter().find_map(|offer| match &offer.meaning {
            OfferMeaning::WaivableActivation(key) if &offer.id == id => Some(key),
            _ => None,
        }) else {
            return Err(WindowError::InvalidOffers);
        };
        if keys.contains(key) || !is_unique_waivable_key(offers, key) {
            return Err(WindowError::InvalidOffers);
        }
        keys.push(key.clone());
    }
    Ok(Some(ActivationWaiver {
        turn_sequence,
        offers: keys,
    }))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::priority::yield_policy::{ChangeEpochs, TurnClock};

    #[test]
    fn administrative_event_keeps_exact_issued_pending_grant() {
        let scope = ControlScope {
            seat: 1_u8,
            actor: 1,
            timeline_generation: 2,
            occupant_generation: 3,
            control_generation: 4,
        };
        let issued_at = WindowTime {
            revision: 7,
            event_sequence: 11,
            opportunity_sequence: 5,
            turn: TurnClock {
                turn_sequence: 2,
                step_occurrence: 3,
                step: Step::PrecombatMain,
            },
            priority_epoch: 4,
        };
        let grant = OpenGrant {
            scope,
            decision: 17_u64,
            active_player: Some(1),
            issued_at,
        };
        let mut facts: WindowFacts<'_, u8, u64, u32, (), (), ()> = WindowFacts {
            boundary: WindowBoundary::Pending(&grant),
            position: YieldWindow {
                scope,
                time: WindowTime {
                    event_sequence: 12,
                    ..issued_at
                },
                active_player: Some(1),
                holder_on_active_turn: true,
                epochs: ChangeEpochs::default(),
                land_plays_remaining: 0,
                action_signature: &(),
                stack_signature: &(),
            },
            active_turn_members: &[1],
            next_turn: NextTurn::NoTurn,
            stack_waiting: false,
            offers: &[],
        };
        let policies = || WindowPolicies {
            rules: WindowRules::default(),
            holds: None,
            yielded: YieldInput::None,
        };
        assert_eq!(
            Disposition::KeepDecision(17),
            plan_window(&facts, policies()).unwrap().outcome
        );
        assert_eq!(11, grant.issued_at.event_sequence);
        facts.position.time.event_sequence = 10;
        assert_eq!(
            Err(WindowError::StaleGrant(RequestError::StaleWindow)),
            plan_window(&facts, policies())
        );
        facts.position.time.event_sequence = 12;
        facts.position.time.revision = 8;
        assert_eq!(
            Err(WindowError::StaleGrant(RequestError::StaleRevision)),
            plan_window(&facts, policies())
        );
    }

    #[test]
    fn ready_window_rejects_empty_or_mismatched_active_turn_roster() {
        let scope = ControlScope {
            seat: 2_u8,
            actor: 2,
            timeline_generation: 1,
            occupant_generation: 1,
            control_generation: 1,
        };
        let time = WindowTime {
            revision: 1,
            event_sequence: 1,
            opportunity_sequence: 1,
            turn: TurnClock {
                turn_sequence: 1,
                step_occurrence: 1,
                step: Step::Upkeep,
            },
            priority_epoch: 1,
        };
        let offers = [OfferFact {
            id: 1_u32,
            meaning: OfferMeaning::Pass,
        }];
        let policies = || WindowPolicies {
            rules: WindowRules::default(),
            holds: None,
            yielded: YieldInput::None,
        };
        let empty_active: WindowFacts<'_, u8, u64, u32, (), (), ()> = WindowFacts {
            boundary: WindowBoundary::Ready { members: &[2] },
            position: YieldWindow {
                scope,
                time,
                active_player: Some(1),
                holder_on_active_turn: false,
                epochs: ChangeEpochs::default(),
                land_plays_remaining: 0,
                action_signature: &(),
                stack_signature: &(),
            },
            active_turn_members: &[],
            next_turn: NextTurn::NoTurn,
            stack_waiting: false,
            offers: &offers,
        };
        assert_eq!(
            Err(WindowError::InvalidRoster),
            plan_window(&empty_active, policies())
        );
        let missing_active = WindowFacts {
            active_turn_members: &[3],
            ..empty_active
        };
        assert_eq!(
            Err(WindowError::InvalidRoster),
            plan_window(&missing_active, policies())
        );
    }

    #[test]
    fn deferred_concession_only_fires_for_self_not_controlled_seat() {
        let own_scope = ControlScope {
            seat: 1_u8,
            actor: 1,
            timeline_generation: 1,
            occupant_generation: 1,
            control_generation: 1,
        };
        let controlled_scope = ControlScope {
            seat: 2_u8,
            actor: 1,
            timeline_generation: 1,
            occupant_generation: 1,
            control_generation: 1,
        };
        let time = WindowTime {
            revision: 3,
            event_sequence: 5,
            opportunity_sequence: 2,
            turn: TurnClock {
                turn_sequence: 2,
                step_occurrence: 1,
                step: Step::Upkeep,
            },
            priority_epoch: 1,
        };
        let offers = [OfferFact {
            id: 1_u32,
            meaning: OfferMeaning::Pass,
        }];
        let make_holds = |scope| HoldSettings {
            scope,
            preserve_empty: false,
            stops: Vec::new(),
            seat_stops: Vec::new(),
            pass_turn: Some(PassTurn {
                resume_after_turn: 1,
                concede_on_return: true,
                activation_waiver: None,
            }),
        };
        let own_facts: WindowFacts<'_, u8, u64, u32, u8, (), ()> = WindowFacts {
            boundary: WindowBoundary::Ready { members: &[1] },
            position: YieldWindow {
                scope: own_scope,
                time,
                active_player: Some(1),
                holder_on_active_turn: true,
                epochs: ChangeEpochs::default(),
                land_plays_remaining: 0,
                action_signature: &(),
                stack_signature: &(),
            },
            active_turn_members: &[1],
            next_turn: NextTurn::NoTurn,
            stack_waiting: false,
            offers: &offers,
        };
        let own_holds = make_holds(own_scope);
        let own_plan = plan_window(
            &own_facts,
            WindowPolicies {
                rules: WindowRules::default(),
                holds: Some(&own_holds),
                yielded: YieldInput::None,
            },
        )
        .unwrap();
        assert_eq!(own_plan.outcome, Disposition::DeferredConcession);
        assert!(own_plan.matched_hold);

        // Controlled seat (Mindslaver) must NOT trigger self-concession; it holds instead.
        let ctrl_facts: WindowFacts<'_, u8, u64, u32, u8, (), ()> = WindowFacts {
            boundary: WindowBoundary::Ready { members: &[2] },
            position: YieldWindow {
                scope: controlled_scope,
                time,
                active_player: Some(1),
                holder_on_active_turn: false,
                epochs: ChangeEpochs::default(),
                land_plays_remaining: 0,
                action_signature: &(),
                stack_signature: &(),
            },
            active_turn_members: &[1],
            next_turn: NextTurn::NoTurn,
            stack_waiting: false,
            offers: &offers,
        };
        let ctrl_holds = make_holds(controlled_scope);
        let ctrl_plan = plan_window(
            &ctrl_facts,
            WindowPolicies {
                rules: WindowRules::default(),
                holds: Some(&ctrl_holds),
                yielded: YieldInput::None,
            },
        )
        .unwrap();
        assert_eq!(ctrl_plan.outcome, Disposition::Issue(IssueReason::HeldStop));
        assert!(ctrl_plan.matched_hold);
    }

    #[test]
    fn pending_window_rejects_step_occurrence_jump_and_invalid_waiver_bounds() {
        let scope = ControlScope {
            seat: 1_u8,
            actor: 1,
            timeline_generation: 1,
            occupant_generation: 1,
            control_generation: 1,
        };
        let issued_at = WindowTime {
            revision: 1,
            event_sequence: 1,
            opportunity_sequence: 1,
            turn: TurnClock {
                turn_sequence: 1,
                step_occurrence: 2,
                step: Step::PrecombatMain,
            },
            priority_epoch: 1,
        };
        let grant = OpenGrant {
            scope,
            decision: 9_u64,
            active_player: Some(1),
            issued_at,
        };
        let jumped_facts: WindowFacts<'_, u8, u64, u32, u8, (), ()> = WindowFacts {
            boundary: WindowBoundary::Pending(&grant),
            position: YieldWindow {
                scope,
                time: WindowTime {
                    turn: TurnClock {
                        step_occurrence: 3,
                        ..issued_at.turn
                    },
                    ..issued_at
                },
                active_player: Some(1),
                holder_on_active_turn: true,
                epochs: ChangeEpochs::default(),
                land_plays_remaining: 0,
                action_signature: &(),
                stack_signature: &(),
            },
            active_turn_members: &[1],
            next_turn: NextTurn::NoTurn,
            stack_waiting: false,
            offers: &[],
        };
        assert_eq!(
            Err(WindowError::StaleGrant(RequestError::StaleWindow)),
            plan_window(
                &jumped_facts,
                WindowPolicies {
                    rules: WindowRules::default(),
                    holds: None,
                    yielded: YieldInput::None,
                },
            )
        );

        let future_resume = HoldSettings::<u8, u8> {
            scope,
            preserve_empty: false,
            stops: Vec::new(),
            seat_stops: Vec::new(),
            pass_turn: Some(PassTurn {
                resume_after_turn: 5,
                concede_on_return: false,
                activation_waiver: None,
            }),
        };
        assert_eq!(Err(WindowError::InvalidHolds), validate_holds(&future_resume, 4));
    }
}
