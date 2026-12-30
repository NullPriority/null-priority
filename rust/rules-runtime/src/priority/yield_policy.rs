//! Typed lifetime of a pilot's explicit priority yield.
//!
//! The record codec retains historical wire aliases and exact digest encodings.
//! The live owner supplies equivalent typed stamps and authenticated seat context.

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
#[cfg_attr(feature = "native-game", derive(serde::Deserialize, serde::Serialize))]
#[cfg_attr(feature = "native-game", serde(rename_all = "snake_case"))]
pub enum Phase {
    Opening,
    Beginning,
    PrecombatMain,
    Combat,
    PostcombatMain,
    Ending,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
#[cfg_attr(feature = "native-game", derive(serde::Deserialize, serde::Serialize))]
#[cfg_attr(feature = "native-game", serde(rename_all = "snake_case"))]
pub enum Step {
    Opening,
    Untap,
    Upkeep,
    Draw,
    PrecombatMain,
    BeginningCombat,
    DeclareAttackers,
    DeclareBlockers,
    FirstStrikeDamage,
    CombatDamage,
    EndCombat,
    PostcombatMain,
    End,
    Cleanup,
}

impl Step {
    pub fn phase(self) -> Phase {
        match self {
            Self::Opening => Phase::Opening,
            Self::Untap | Self::Upkeep | Self::Draw => Phase::Beginning,
            Self::PrecombatMain => Phase::PrecombatMain,
            Self::BeginningCombat
            | Self::DeclareAttackers
            | Self::DeclareBlockers
            | Self::FirstStrikeDamage
            | Self::CombatDamage
            | Self::EndCombat => Phase::Combat,
            Self::PostcombatMain => Phase::PostcombatMain,
            Self::End | Self::Cleanup => Phase::Ending,
        }
    }

    pub fn main_phase(self) -> bool {
        matches!(self, Self::PrecombatMain | Self::PostcombatMain)
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
#[cfg_attr(feature = "native-game", derive(serde::Deserialize, serde::Serialize))]
pub struct TurnClock {
    pub turn_sequence: u64,
    /// Monotonic within the turn, including inserted and repeated steps.
    pub step_occurrence: u64,
    pub step: Step,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
#[cfg_attr(feature = "native-game", derive(serde::Deserialize, serde::Serialize))]
pub struct WindowTime {
    pub revision: u64,
    pub event_sequence: u64,
    pub opportunity_sequence: u64,
    pub turn: TurnClock,
    pub priority_epoch: u64,
}

impl WindowTime {
    fn no_later_than(self, other: Self) -> bool {
        let turn_is_ordered = self.turn.turn_sequence < other.turn.turn_sequence
            || (self.turn.turn_sequence == other.turn.turn_sequence
                && (self.turn.step_occurrence < other.turn.step_occurrence
                    || self.turn == other.turn));
        self.revision <= other.revision
            && self.event_sequence <= other.event_sequence
            && self.opportunity_sequence <= other.opportunity_sequence
            && self.priority_epoch <= other.priority_epoch
            && turn_is_ordered
    }

    fn records_response_to(self, issued: Self) -> bool {
        issued.revision.checked_add(1) == Some(self.revision)
            && issued.event_sequence <= self.event_sequence
            && issued.opportunity_sequence == self.opportunity_sequence
            && issued.priority_epoch == self.priority_epoch
            && issued.turn == self.turn
    }
}

/// Match-local authority. The adapter authenticates the actor and seals these
/// generations using the match owner, never a player-provided lease.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
#[cfg_attr(feature = "native-game", derive(serde::Deserialize, serde::Serialize))]
pub struct ControlScope<S> {
    pub seat: S,
    pub actor: S,
    pub timeline_generation: u64,
    pub occupant_generation: u64,
    pub control_generation: u64,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
#[cfg_attr(feature = "native-game", derive(serde::Deserialize, serde::Serialize))]
pub struct OpenGrant<S, D> {
    pub scope: ControlScope<S>,
    pub decision: D,
    pub active_player: Option<S>,
    pub issued_at: WindowTime,
}

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
#[cfg_attr(feature = "native-game", derive(serde::Deserialize, serde::Serialize))]
pub struct ChangeEpochs {
    pub stack: u64,
    pub public: u64,
    pub draw: u64,
    pub action: u64,
}

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
#[cfg_attr(feature = "native-game", derive(serde::Deserialize, serde::Serialize))]
#[cfg_attr(feature = "native-game", serde(rename_all = "snake_case"))]
pub enum YieldMode {
    #[default]
    None,
    UntilPublicChange,
    UntilMyTurn,
    AutoIfNoResponse,
}

/// The 22 legacy declarations with typed scope values and signatures.
/// The record codec owns exact old null/absence and alias representation.
#[derive(Clone, Debug, Eq, PartialEq)]
#[cfg_attr(feature = "native-game", derive(serde::Deserialize, serde::Serialize))]
#[cfg_attr(feature = "native-game", serde(default, deny_unknown_fields))]
pub struct YieldPolicy<S, A, T> {
    pub mode: YieldMode,
    pub created_revision: u64,
    pub created_event_sequence: u64,
    pub created_stack_change_epoch: u64,
    pub created_public_change_epoch: u64,
    pub created_draw_epoch: u64,
    pub created_action_change_epoch: u64,
    pub created_turn_sequence: u64,
    pub created_priority_epoch: u64,
    pub created_active_player: Option<S>,
    pub created_phase: Option<Phase>,
    pub created_step: Option<Step>,
    pub created_land_plays_remaining: Option<usize>,
    pub action_signature: Option<A>,
    pub stack_signature: Option<T>,
    // Kept for v3 continuity. Current stock policy checks the stamped epochs
    // and signatures, regardless of these pre-existing compatibility fields.
    pub expires_turn_sequence: Option<u64>,
    pub expires_on_stack_change: bool,
    pub expires_on_hand_change: bool,
    pub expires_on_battlefield_change: bool,
    pub stop_phase: Option<Phase>,
    pub stop_step: Option<YieldStopStep>,
    pub note: String,
}

impl<S, A, T> Default for YieldPolicy<S, A, T> {
    fn default() -> Self {
        Self {
            mode: YieldMode::None,
            created_revision: 0,
            created_event_sequence: 0,
            created_stack_change_epoch: 0,
            created_public_change_epoch: 0,
            created_draw_epoch: 0,
            created_action_change_epoch: 0,
            created_turn_sequence: 0,
            created_priority_epoch: 0,
            created_active_player: None,
            created_phase: None,
            created_step: None,
            created_land_plays_remaining: None,
            action_signature: None,
            stack_signature: None,
            expires_turn_sequence: None,
            expires_on_stack_change: true,
            expires_on_hand_change: true,
            expires_on_battlefield_change: true,
            stop_phase: None,
            stop_step: None,
            note: String::new(),
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
#[cfg_attr(feature = "native-game", derive(serde::Deserialize, serde::Serialize))]
#[cfg_attr(feature = "native-game", serde(rename_all = "snake_case"))]
pub enum YieldStopStep {
    Exact(Step),
    /// Historical "combat_damage" was the logical step for either pass.
    EitherCombatDamage,
}

impl YieldStopStep {
    pub(crate) fn phase(self) -> Phase {
        match self {
            Self::Exact(step) => step.phase(),
            Self::EitherCombatDamage => Phase::Combat,
        }
    }

    pub(crate) fn matches(self, current: Step) -> bool {
        match self {
            Self::Exact(step) => step == current,
            Self::EitherCombatDamage => {
                matches!(current, Step::FirstStrikeDamage | Step::CombatDamage)
            }
        }
    }
}

pub(crate) fn is_valid_stop(phase: Phase, step: Option<YieldStopStep>) -> bool {
    if phase == Phase::Opening {
        return false;
    }
    step.is_none_or(|stop| {
        stop.phase() == phase && !matches!(stop, YieldStopStep::Exact(Step::Opening | Step::Untap))
    })
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct YieldStop {
    pub phase: Phase,
    pub step: Option<YieldStopStep>,
}

#[cfg(feature = "native-game")]
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct YieldExpiry {
    pub turn_sequence: Option<u64>,
    pub on_stack_change: bool,
    pub on_hand_change: bool,
    pub on_battlefield_change: bool,
    pub stop_phase: Option<Phase>,
    pub stop_step: Option<YieldStopStep>,
}

/// Scope and clocks are supplied by the actual Game or verified record owner.
pub struct YieldWindow<'a, S, A, T> {
    pub scope: ControlScope<S>,
    pub time: WindowTime,
    pub active_player: Option<S>,
    pub holder_on_active_turn: bool,
    pub epochs: ChangeEpochs,
    pub land_plays_remaining: usize,
    pub action_signature: &'a A,
    pub stack_signature: &'a T,
}

#[derive(Clone, Debug, Eq, PartialEq)]
#[cfg_attr(feature = "native-game", derive(serde::Deserialize, serde::Serialize))]
#[cfg_attr(feature = "native-game", serde(deny_unknown_fields))]
pub struct YieldConsent<S, D, A, T> {
    issuer: OpenGrant<S, D>,
    installed_at: WindowTime,
    policy: YieldPolicy<S, A, T>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum YieldError {
    WrongScope,
    StaleClock,
    BadStop,
    InactivePolicy,
    UnboundPolicy,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
#[cfg_attr(feature = "native-game", derive(serde::Deserialize, serde::Serialize))]
#[cfg_attr(feature = "native-game", serde(rename_all = "snake_case"))]
pub enum YieldInvalidation {
    Authority,
    Phase,
    Stack,
    Draw,
    ActionChange,
    PublicChange,
    HandChange,
    TurnExpired,
}

impl<S: Copy + Eq, D: Copy, A: Eq, T: Eq> YieldConsent<S, D, A, T> {
    /// Capture the basis after accepting a priority response and before
    /// applying its pass. A plain pass with no yield can clear the consent.
    pub fn issue(
        issuer: OpenGrant<S, D>,
        window: &YieldWindow<'_, S, A, T>,
        mode: YieldMode,
        stop: Option<YieldStop>,
        note: String,
    ) -> Result<Self, YieldError>
    where
        A: Clone,
        T: Clone,
    {
        if mode == YieldMode::None {
            return Err(YieldError::InactivePolicy);
        }
        if issuer.scope != window.scope {
            return Err(YieldError::WrongScope);
        }
        if !window.time.records_response_to(issuer.issued_at)
            || window.active_player != issuer.active_player
        {
            return Err(YieldError::StaleClock);
        }
        let time = window.time;
        let policy = YieldPolicy {
            mode,
            created_revision: time.revision,
            created_event_sequence: time.event_sequence,
            created_stack_change_epoch: window.epochs.stack,
            created_public_change_epoch: window.epochs.public,
            created_draw_epoch: window.epochs.draw,
            created_action_change_epoch: window.epochs.action,
            created_turn_sequence: time.turn.turn_sequence,
            created_priority_epoch: time.priority_epoch,
            created_active_player: window.active_player,
            created_phase: Some(time.turn.step.phase()),
            created_step: Some(time.turn.step),
            created_land_plays_remaining: Some(window.land_plays_remaining),
            action_signature: Some(window.action_signature.clone()),
            stack_signature: Some(window.stack_signature.clone()),
            stop_phase: stop.map(|stop| stop.phase),
            stop_step: stop.and_then(|stop| stop.step),
            note,
            ..YieldPolicy::default()
        };
        Self::from_restored(issuer, time, policy, window)
    }

    /// The caller supplies the authenticated historical issuer and exact
    /// installation boundary. Preserved wire fields cannot provide that proof.
    pub fn from_restored(
        issuer: OpenGrant<S, D>,
        installed_at: WindowTime,
        policy: YieldPolicy<S, A, T>,
        current: &YieldWindow<'_, S, A, T>,
    ) -> Result<Self, YieldError> {
        let consent = Self {
            issuer,
            installed_at,
            policy,
        };
        consent.validate_restored(current)?;
        Ok(consent)
    }

    pub fn policy(&self) -> &YieldPolicy<S, A, T> {
        &self.policy
    }

    #[cfg(feature = "native-game")]
    pub(crate) fn issuer(&self) -> &OpenGrant<S, D> {
        &self.issuer
    }

    #[cfg(feature = "native-game")]
    pub(crate) fn apply_lifetime_terms(
        mut self,
        window: &YieldWindow<'_, S, A, T>,
        expiry: YieldExpiry,
    ) -> Result<Self, YieldError> {
        if expiry
            .turn_sequence
            .is_some_and(|turn| turn <= self.policy.created_turn_sequence)
            || expiry.stop_phase == Some(Phase::Opening)
        {
            return Err(YieldError::BadStop);
        }
        self.policy.expires_turn_sequence = expiry.turn_sequence;
        self.policy.expires_on_stack_change = expiry.on_stack_change;
        self.policy.expires_on_hand_change = expiry.on_hand_change;
        self.policy.expires_on_battlefield_change = expiry.on_battlefield_change;
        self.policy.stop_phase = expiry.stop_phase;
        self.policy.stop_step = expiry.stop_step;
        self.validate_restored(window)?;
        Ok(self)
    }

    pub fn validate_restored(&self, current: &YieldWindow<'_, S, A, T>) -> Result<(), YieldError> {
        let policy = &self.policy;
        let installed = self.installed_at;
        if self.issuer.scope != current.scope {
            return Err(YieldError::WrongScope);
        }
        if !installed.records_response_to(self.issuer.issued_at)
            || !installed.no_later_than(current.time)
            || policy.created_stack_change_epoch > current.epochs.stack
            || policy.created_draw_epoch > current.epochs.draw
            || policy.created_action_change_epoch > current.epochs.action
            || policy.created_public_change_epoch > current.epochs.public
        {
            return Err(YieldError::StaleClock);
        }
        if policy.mode == YieldMode::None {
            return Err(YieldError::InactivePolicy);
        }
        if policy.stop_phase == Some(Phase::Opening)
            || policy
                .expires_turn_sequence
                .is_some_and(|turn| turn <= policy.created_turn_sequence)
            || policy.stop_step.is_some_and(|step| {
                !policy
                    .stop_phase
                    .is_some_and(|phase| is_valid_stop(phase, Some(step)))
            })
        {
            return Err(YieldError::BadStop);
        }
        if policy.created_revision != installed.revision
            || policy.created_event_sequence != installed.event_sequence
            || policy.created_turn_sequence != installed.turn.turn_sequence
            || policy.created_priority_epoch != installed.priority_epoch
            || policy.created_active_player != self.issuer.active_player
            || policy.created_active_player.is_none()
            || policy.created_phase != Some(installed.turn.step.phase())
            || policy.created_step != Some(installed.turn.step)
            || policy.created_land_plays_remaining.is_none()
            || policy.action_signature.is_none()
            || policy.stack_signature.is_none()
        {
            return Err(YieldError::UnboundPolicy);
        }
        Ok(())
    }

    pub fn invalidation(
        &self,
        window: &YieldWindow<'_, S, A, T>,
        meaningful: bool,
    ) -> Option<YieldInvalidation> {
        if self.validate_restored(window).is_err() {
            return Some(YieldInvalidation::Authority);
        }
        self.policy.invalidation(window, meaningful)
    }
}

impl<S: Eq, A: Eq, T: Eq> YieldPolicy<S, A, T> {
    /// Returns true once the turn sequence has reached or passed an explicit expiry turn.
    pub fn turn_expired(&self, current_turn: u64) -> bool {
        self.expires_turn_sequence
            .is_some_and(|turn| current_turn >= turn)
    }

    /// Returns true when `step` satisfies the policy's configured stop phase/step.
    pub fn matches_stop(&self, step: Step) -> bool {
        self.stop_phase == Some(step.phase())
            && self.stop_step.is_none_or(|stop| stop.matches(step))
    }

    /// The authenticated record edge can compare a verified historical yield
    /// instance using the same typed precedence as a live admitted consent.
    pub fn invalidation(
        &self,
        window: &YieldWindow<'_, S, A, T>,
        meaningful: bool,
    ) -> Option<YieldInvalidation> {
        if self.mode == YieldMode::None {
            return None;
        }
        let policy = self;

        if policy.turn_expired(window.time.turn.turn_sequence) {
            return Some(YieldInvalidation::TurnExpired);
        }
        let phase = window.time.turn.step.phase();
        let step = window.time.turn.step;
        let reached_stop = policy.matches_stop(step);
        let changed_main = step.main_phase()
            && (policy.created_phase != Some(phase) || policy.created_step != Some(step));
        if reached_stop
            || (window.holder_on_active_turn
                && (policy.mode == YieldMode::UntilMyTurn
                    || policy.created_active_player != window.active_player
                    || policy.created_turn_sequence != window.time.turn.turn_sequence
                    || policy.created_priority_epoch != window.time.priority_epoch
                    || changed_main))
        {
            return Some(YieldInvalidation::Phase);
        }
        if policy.stack_signature.as_ref() != Some(window.stack_signature)
            || policy.created_stack_change_epoch != window.epochs.stack
        {
            return Some(YieldInvalidation::Stack);
        }
        if policy.created_draw_epoch != window.epochs.draw {
            return Some(YieldInvalidation::Draw);
        }
        if policy.created_action_change_epoch != window.epochs.action {
            return Some(YieldInvalidation::ActionChange);
        }
        if policy.created_public_change_epoch != window.epochs.public {
            return Some(YieldInvalidation::PublicChange);
        }
        if policy.created_land_plays_remaining != Some(window.land_plays_remaining)
            || policy.action_signature.as_ref() != Some(window.action_signature)
            || (policy.mode == YieldMode::AutoIfNoResponse && meaningful)
        {
            return Some(YieldInvalidation::ActionChange);
        }
        None
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn test_window<'a>(
        seat: u8,
        active: u8,
        step: Step,
        turn_sequence: u64,
    ) -> YieldWindow<'a, u8, (), ()> {
        YieldWindow {
            scope: ControlScope {
                seat,
                actor: seat,
                timeline_generation: 1,
                occupant_generation: 1,
                control_generation: 1,
            },
            time: WindowTime {
                revision: 2,
                event_sequence: 4,
                opportunity_sequence: 1,
                turn: TurnClock {
                    turn_sequence,
                    step_occurrence: 1,
                    step,
                },
                priority_epoch: 1,
            },
            active_player: Some(active),
            holder_on_active_turn: seat == active,
            epochs: ChangeEpochs::default(),
            land_plays_remaining: 0,
            action_signature: &(),
            stack_signature: &(),
        }
    }

    fn test_grant(seat: u8, active: u8, step: Step, turn_sequence: u64) -> OpenGrant<u8, u64> {
        OpenGrant {
            scope: ControlScope {
                seat,
                actor: seat,
                timeline_generation: 1,
                occupant_generation: 1,
                control_generation: 1,
            },
            decision: 1,
            active_player: Some(active),
            issued_at: WindowTime {
                revision: 1,
                event_sequence: 3,
                opportunity_sequence: 1,
                turn: TurnClock {
                    turn_sequence,
                    step_occurrence: 1,
                    step,
                },
                priority_epoch: 1,
            },
        }
    }

    #[test]
    fn rejects_opening_phase_stop_even_without_stop_step() {
        let grant = test_grant(2, 1, Step::Upkeep, 1);
        let window = test_window(2, 1, Step::Upkeep, 1);
        let err = YieldConsent::issue(
            grant,
            &window,
            YieldMode::UntilPublicChange,
            Some(YieldStop {
                phase: Phase::Opening,
                step: None,
            }),
            String::new(),
        )
        .unwrap_err();
        assert_eq!(err, YieldError::BadStop);
    }

    #[test]
    fn either_combat_damage_and_upkeep_stops_match_precisely() {
        let grant = test_grant(2, 1, Step::PrecombatMain, 1);
        let window = test_window(2, 1, Step::PrecombatMain, 1);
        let combat = YieldConsent::issue(
            grant,
            &window,
            YieldMode::UntilPublicChange,
            Some(YieldStop {
                phase: Phase::Combat,
                step: Some(YieldStopStep::EitherCombatDamage),
            }),
            String::new(),
        )
        .unwrap();
        let combat_window = |step: Step, occurrence: u64| {
            let mut w = test_window(2, 1, step, 1);
            w.time.turn.step_occurrence = occurrence;
            w
        };
        assert_eq!(
            combat.invalidation(&combat_window(Step::FirstStrikeDamage, 2), false),
            Some(YieldInvalidation::Phase)
        );
        assert_eq!(
            combat.invalidation(&combat_window(Step::CombatDamage, 3), false),
            Some(YieldInvalidation::Phase)
        );
        assert_eq!(
            combat.invalidation(&combat_window(Step::DeclareBlockers, 2), false),
            None
        );
        assert_eq!(
            combat.invalidation(&combat_window(Step::EndCombat, 4), false),
            None
        );

        let upkeep = YieldConsent::issue(
            grant,
            &window,
            YieldMode::UntilPublicChange,
            Some(YieldStop {
                phase: Phase::Beginning,
                step: Some(YieldStopStep::Exact(Step::Upkeep)),
            }),
            String::new(),
        )
        .unwrap();
        assert_eq!(
            upkeep.invalidation(&combat_window(Step::Upkeep, 2), false),
            Some(YieldInvalidation::Phase)
        );
        assert_eq!(
            upkeep.invalidation(&combat_window(Step::Draw, 3), false),
            None
        );
    }

    #[test]
    fn turn_expiry_and_monotonic_step_occurrence_are_enforced() {
        let grant = test_grant(2, 1, Step::Upkeep, 2);
        let window = test_window(2, 1, Step::Upkeep, 2);
        let consent = YieldConsent::issue(
            grant,
            &window,
            YieldMode::UntilPublicChange,
            None,
            String::new(),
        )
        .unwrap();

        // Reject restoring a policy whose expiry turn is not strictly after creation turn.
        let mut bad_policy = consent.policy().clone();
        bad_policy.expires_turn_sequence = Some(2);
        assert_eq!(
            YieldConsent::from_restored(grant, window.time, bad_policy, &window).unwrap_err(),
            YieldError::BadStop
        );

        // Valid expiry turn fires TurnExpired at or after that turn, not before.
        let mut expiring_policy = consent.policy().clone();
        expiring_policy.expires_turn_sequence = Some(4);
        let expiring =
            YieldConsent::from_restored(grant, window.time, expiring_policy, &window).unwrap();
        let at_turn = |turn_seq: u64, occ: u64, step: Step| {
            let mut w = test_window(2, 1, step, turn_seq);
            w.time.turn.step_occurrence = occ;
            w
        };
        assert_eq!(expiring.invalidation(&at_turn(3, 1, Step::Upkeep), false), None);
        assert_eq!(
            expiring.invalidation(&at_turn(4, 1, Step::Upkeep), false),
            Some(YieldInvalidation::TurnExpired)
        );
        assert_eq!(
            expiring.invalidation(&at_turn(5, 1, Step::Upkeep), false),
            Some(YieldInvalidation::TurnExpired)
        );

        // Backwards step_occurrence within the same turn fails clock validation.
        let mut earlier_occ = test_window(2, 1, Step::Upkeep, 2);
        earlier_occ.time.turn.step_occurrence = 0;
        assert_eq!(
            consent.validate_restored(&earlier_occ).unwrap_err(),
            YieldError::StaleClock
        );
        // Same occurrence with a different step fails clock validation.
        let mut diff_step_same_occ = test_window(2, 1, Step::Draw, 2);
        diff_step_same_occ.time.turn.step_occurrence = 1;
        assert_eq!(
            consent.validate_restored(&diff_step_same_occ).unwrap_err(),
            YieldError::StaleClock
        );
        // Strictly higher step_occurrence passes clock validation.
        assert!(
            consent
                .validate_restored(&at_turn(2, 2, Step::Draw))
                .is_ok()
        );
    }
}
