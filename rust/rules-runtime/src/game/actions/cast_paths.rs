//! Bind legal source origins and their alternative base prices to issued offers.

use super::PriorityContext;
use super::cast_costs::{can_pay_escape_graveyard_cost, validate_escape_graveyard_cost};
use crate::game::artifacts::cast_permissions::{
    AlternativeCastCondition, CastMethod, CastPermission, CastRestriction, FlashCondition,
};
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, CardDefinition, CardType, Catalog, ManaColor, ManaCost,
};
use crate::game::events::{EventKind, journal};
use crate::game::layers::CharacteristicRead;
use crate::game::scheduler::{
    SchedulerEvent, StackEntry, StackKind, Step, active_player, turn, upkeep_completed,
};
use crate::game::state::{
    Card, CommanderDesignationId, ObjectRef, PermittedPlayPrice, PlayPermissionId, Player, SeatId,
    State, Zone,
};
use crate::game::wire::{Action, ChoiceSlot, ChoiceValue, Error, ErrorCode, Offer};
use std::collections::BTreeSet;

const CAST_METHOD_SLOT: &str = "cast_method";

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum OfferedCastRoute {
    Printed,
    PrintedPublicZone,
    GrantedPrinted,
    Flashback,
    Escape,
    Evoke,
    Bestow,
    Madness,
    Spectacle,
    Foretell,
    Plot,
    Warp,
    AlternativeFixedMana,
    WithoutManaCost,
    Overload,
    GrantedOverload,
}

impl OfferedCastRoute {
    const ALL_NON_PRINTED: [Self; 15] = [
        Self::PrintedPublicZone,
        Self::GrantedPrinted,
        Self::Flashback,
        Self::Escape,
        Self::Evoke,
        Self::Bestow,
        Self::Madness,
        Self::Spectacle,
        Self::Foretell,
        Self::Plot,
        Self::Warp,
        Self::AlternativeFixedMana,
        Self::WithoutManaCost,
        Self::Overload,
        Self::GrantedOverload,
    ];

    fn alias(self) -> &'static str {
        match self {
            Self::Printed => "printed",
            Self::PrintedPublicZone => "printed_public_zone",
            Self::GrantedPrinted => "granted_printed",
            Self::Flashback => "flashback",
            Self::Escape => "escape",
            Self::Evoke => "evoke",
            Self::Bestow => "bestow",
            Self::Madness => "madness",
            Self::Spectacle => "spectacle",
            Self::Foretell => "foretell",
            Self::Plot => "plot",
            Self::Warp => "warp",
            Self::AlternativeFixedMana => "alternative_fixed_mana",
            Self::WithoutManaCost => "without_mana_cost",
            Self::Overload => "overload",
            Self::GrantedOverload => "granted_overload",
        }
    }

    pub(super) fn slot(self) -> Option<ChoiceSlot> {
        (self != Self::Printed).then(|| ChoiceSlot {
            id: CAST_METHOD_SLOT.into(),
            min: 0,
            max: 1,
            options: vec![ChoiceValue::Option {
                id: self.alias().into(),
            }],
        })
    }
}

/// Decode the issued route for clients and authoritative offer consumption.
pub fn offered_cast_route(offer: &Offer) -> Option<OfferedCastRoute> {
    if !matches!(offer.action, Action::Cast { .. }) {
        return None;
    }
    let Some(slot) = offer
        .choices
        .iter()
        .find(|slot| slot.id == CAST_METHOD_SLOT)
    else {
        return Some(OfferedCastRoute::Printed);
    };
    let [ChoiceValue::Option { id }] = slot.options.as_slice() else {
        return None;
    };
    OfferedCastRoute::ALL_NON_PRINTED
        .into_iter()
        .find(|route| route.alias() == id)
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) enum OriginAuthority {
    Ordinary,
    Commander(CommanderDesignationId),
    PrintedPublicZone,
    Flashback,
    Escape,
    AlternateCost,
    GrantedExile(PlayPermissionId),
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) struct CastPath<'a> {
    pub method: CastMethod,
    pub authority: OriginAuthority,
    pub base: ManaCost,
    pub alternate_ability: Option<&'a str>,
}

impl CastPath<'_> {
    pub fn offered_route(self) -> OfferedCastRoute {
        match (self.method, self.authority) {
            (CastMethod::Flashback, _) => OfferedCastRoute::Flashback,
            (CastMethod::Escape, _) => OfferedCastRoute::Escape,
            (CastMethod::Evoke, _) => OfferedCastRoute::Evoke,
            (CastMethod::Bestow, _) => OfferedCastRoute::Bestow,
            (CastMethod::Madness, _) => OfferedCastRoute::Madness,
            (CastMethod::Spectacle, _) => OfferedCastRoute::Spectacle,
            (CastMethod::Foretell, _) => OfferedCastRoute::Foretell,
            (CastMethod::Plot, _) => OfferedCastRoute::Plot,
            (CastMethod::Warp, _) => OfferedCastRoute::Warp,
            (CastMethod::AlternativeFixedMana, _) => OfferedCastRoute::AlternativeFixedMana,
            (CastMethod::WithoutManaCost, _) => OfferedCastRoute::WithoutManaCost,
            (CastMethod::Overload, OriginAuthority::GrantedExile(_)) => {
                OfferedCastRoute::GrantedOverload
            }
            (CastMethod::Overload, _) => OfferedCastRoute::Overload,
            (CastMethod::Printed, OriginAuthority::PrintedPublicZone) => {
                OfferedCastRoute::PrintedPublicZone
            }
            (CastMethod::Printed, OriginAuthority::GrantedExile(_)) => {
                OfferedCastRoute::GrantedPrinted
            }
            (CastMethod::Printed, _) => OfferedCastRoute::Printed,
        }
    }

    pub fn commander(self) -> Option<CommanderDesignationId> {
        match self.authority {
            OriginAuthority::Commander(id) => Some(id),
            _ => None,
        }
    }

    pub fn permission(self) -> Option<PlayPermissionId> {
        match self.authority {
            OriginAuthority::GrantedExile(id) => Some(id),
            _ => None,
        }
    }
}

fn current_turn_events(state: &State) -> impl Iterator<Item = &EventKind> {
    journal(state)
        .iter()
        .rev()
        .take_while(|event| !matches!(event.kind, EventKind::Scheduler(SchedulerEvent::TurnBegan { .. })))
        .map(|event| &event.kind)
}

fn life_loss_event_seat(kind: &EventKind) -> Option<SeatId> {
    match kind {
        EventKind::LifeLost { seat, amount, .. }
        | EventKind::EntryLifePaid { seat, amount }
        | EventKind::ActivationLifePaid { seat, amount, .. }
            if *amount > 0 =>
        {
            Some(*seat)
        }
        EventKind::LifeChanged { seat, delta } if *delta < 0 => Some(*seat),
        _ => None,
    }
}

fn opponent_lost_life_this_turn(state: &State, actor: SeatId) -> bool {
    current_turn_events(state).any(|kind| {
        life_loss_event_seat(kind).is_some_and(|seat| {
            seat != actor && state.player(seat).is_ok_and(|player| player.in_game)
        })
    })
}

fn any_player_lost_life_this_turn(state: &State) -> bool {
    current_turn_events(state).any(|kind| life_loss_event_seat(kind).is_some())
}

fn controller_cast_another_spell_this_turn(state: &State, actor: SeatId) -> bool {
    current_turn_events(state).any(|kind| matches!(kind, EventKind::SpellCast { seat, .. } if *seat == actor))
}

fn flash_condition_permits(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    condition: FlashCondition,
) -> Result<bool, Error> {
    if !state.player(actor).is_ok_and(|player| player.in_game) {
        return Ok(false);
    }
    let active = active_player(state);
    match condition {
        FlashCondition::YourTurn => {
            Ok(active == actor && state.player(actor).is_ok_and(|player| player.in_game))
        }
        FlashCondition::NotYourTurn | FlashCondition::OpponentTurn => {
            Ok(active != actor && state.player(active).is_ok_and(|player| player.in_game))
        }
        FlashCondition::CastAnotherSpellThisTurn => {
            Ok(controller_cast_another_spell_this_turn(state, actor))
        }
        FlashCondition::LifeLostThisTurn => Ok(any_player_lost_life_this_turn(state)),
        FlashCondition::OpponentControlsCreature => {
            let frame = CharacteristicRead::new(state, catalog);
            for permanent in state.battlefield().filter(|perm| {
                perm.controller != actor
                    && !perm.phased_out
                    && state
                        .player(perm.controller)
                        .is_ok_and(|player| player.in_game)
            }) {
                if frame
                    .current(permanent.reference())?
                    .as_ref()
                    .is_some_and(|facts| facts.has_type(CardType::Creature))
                {
                    return Ok(true);
                }
            }
            Ok(false)
        }
    }
}

fn alternative_condition_permits(
    state: &State,
    actor: SeatId,
    condition: AlternativeCastCondition,
) -> bool {
    if !state.player(actor).is_ok_and(|player| player.in_game) {
        return false;
    }
    let active = active_player(state);
    match condition {
        AlternativeCastCondition::Always => true,
        AlternativeCastCondition::OpponentLostLife => opponent_lost_life_this_turn(state, actor),
        AlternativeCastCondition::ControllerCastAnotherSpell => {
            controller_cast_another_spell_this_turn(state, actor)
        }
        AlternativeCastCondition::NotYourTurn => {
            active != actor && state.player(active).is_ok_and(|player| player.in_game)
        }
        AlternativeCastCondition::YourTurn => active == actor,
    }
}

/// Exhaustive, card-name-free disposition for every structured `CastPermission` variant.
#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) enum CastPermissionDisposition {
    /// Timing grant, prohibition, or counter protection evaluated before route generation.
    TimingOrProtection,
    /// Route handled directly by `source_paths` when its origin/condition/designation is live.
    LiveRoute,
    /// Payment-cost keyword or static Affinity reduction (CR 702.41/702.51/702.66/702.126).
    PaymentModifier,
    /// Fail-closed until the named external lifecycle/replacement/face-down hook is wired.
    RequiresExternalHook(&'static str),
}

#[allow(dead_code)]
pub(super) fn cast_permission_disposition(
    permission: &CastPermission,
) -> CastPermissionDisposition {
    match permission {
        CastPermission::PrintedFlash
        | CastPermission::FlashWithCondition { .. }
        | CastPermission::CannotBeCountered
        | CastPermission::RestrictedWindow { .. } => CastPermissionDisposition::TimingOrProtection,
        CastPermission::Flashback { .. }
        | CastPermission::Escape { .. }
        | CastPermission::Spectacle { .. }
        | CastPermission::AlternativeFixedMana { .. }
        | CastPermission::PrintedPublicZones { .. }
        | CastPermission::Madness { .. }
        | CastPermission::Foretell { .. }
        | CastPermission::Plot { .. }
        | CastPermission::Warp { .. } => CastPermissionDisposition::LiveRoute,
        CastPermission::Evoke { .. } => {
            CastPermissionDisposition::RequiresExternalHook("evoke_etb_sacrifice")
        }
        CastPermission::Bestow { .. } => {
            CastPermissionDisposition::RequiresExternalHook("bestow_aura_layer")
        }
        CastPermission::Convoke
        | CastPermission::Delve
        | CastPermission::Improvise
        | CastPermission::Assist
        | CastPermission::Affinity { .. } => CastPermissionDisposition::PaymentModifier,
        CastPermission::Emerge { .. } => {
            CastPermissionDisposition::RequiresExternalHook("emerge_sacrifice_mv_discount")
        }
        CastPermission::Suspend { .. } => {
            CastPermissionDisposition::RequiresExternalHook("suspend_time_counter_lifecycle")
        }
        CastPermission::Buyback { .. } => {
            CastPermissionDisposition::RequiresExternalHook("buyback_stack_exit_return")
        }
        CastPermission::Dash { .. } => {
            CastPermissionDisposition::RequiresExternalHook("dash_haste_and_end_step_return")
        }
        CastPermission::Blitz { .. } => {
            CastPermissionDisposition::RequiresExternalHook("blitz_haste_draw_end_step_sac")
        }
        CastPermission::Retrace => {
            CastPermissionDisposition::RequiresExternalHook("retrace_land_discard_cost")
        }
        CastPermission::JumpStart => {
            CastPermissionDisposition::RequiresExternalHook("jump_start_discard_and_exile")
        }
        CastPermission::Rebound => {
            CastPermissionDisposition::RequiresExternalHook("rebound_next_upkeep_cast")
        }
        CastPermission::Aftermath => {
            CastPermissionDisposition::RequiresExternalHook("aftermath_split_exile_return")
        }
        CastPermission::Mayhem { .. } => {
            CastPermissionDisposition::RequiresExternalHook("mayhem_discarded_this_turn")
        }
        CastPermission::Morph { .. } => {
            CastPermissionDisposition::RequiresExternalHook("morph_face_down_cast")
        }
        CastPermission::Megamorph { .. } => {
            CastPermissionDisposition::RequiresExternalHook("megamorph_face_down_cast")
        }
        CastPermission::Sneak { .. } => {
            CastPermissionDisposition::RequiresExternalHook("sneak_unblocked_attacker_bounce")
        }
        CastPermission::Disguise { .. } => {
            CastPermissionDisposition::RequiresExternalHook("disguise_face_down_cast")
        }
        CastPermission::Cloak { .. } => {
            CastPermissionDisposition::RequiresExternalHook("cloak_face_down_cast")
        }
        CastPermission::PlayFromTopOfLibrary { .. } => {
            CastPermissionDisposition::RequiresExternalHook("top_of_library_cast_origin")
        }
        CastPermission::CastFromExile { .. } => {
            CastPermissionDisposition::RequiresExternalHook("printed_exile_grant_window")
        }
        CastPermission::AlternateCostWithObjectCost { .. } => {
            CastPermissionDisposition::RequiresExternalHook("alternate_object_cost_payment")
        }
    }
}

/// Explicit external-subsystem readiness flags for alternate cast routes that
/// require state/effect/layer hooks outside `game/actions`.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub(super) struct AlternateCastHooks {
    pub evoke_etb_sacrifice: bool,
    pub bestow_aura_layer: bool,
    pub warp_end_step_exile: bool,
    pub madness_exile_designation: bool,
    pub foretell_exile_designation: bool,
    pub plot_exile_designation: bool,
}

impl AlternateCastHooks {
    /// Derive live hook readiness from committed `State` exile designations.
    /// Hand-origin `Evoke` (ETB sacrifice), `Bestow` (Aura layer), and `Warp`
    /// (end-step exile trigger) stay `false` until those external subsystems are
    /// wired; exile-origin `Madness`, `Foretell`, `Plot`, and `Warp` read
    /// `State::has_live_*` designations directly.
    pub(super) fn from_state(state: &State, actor: SeatId, card: &Card) -> Self {
        let object = card.reference();
        Self {
            evoke_etb_sacrifice: false,
            bestow_aura_layer: false,
            warp_end_step_exile: card.zone == Zone::Exile && state.has_live_warped(actor, object),
            madness_exile_designation: state.has_live_madness(actor, object),
            foretell_exile_designation: state.has_live_foretold(actor, object),
            plot_exile_designation: state.has_live_plotted(actor, object),
        }
    }
}

/// Evaluate whether an exile-origin alternate cast (`Madness`, `Foretell`, `Plot`,
/// `Warp`) is legally castable given its live designation hook, face orientation,
/// and timing rules.
pub(super) fn alternate_exile_path_ready<'a>(
    context: PriorityContext,
    card: &Card,
    actor: SeatId,
    permission: &CastPermission,
    hooks: AlternateCastHooks,
) -> Option<CastPath<'a>> {
    if card.zone != Zone::Exile || card.owner != actor || card.physical.is_none() {
        return None;
    }
    match permission {
        CastPermission::Madness { mana } if !card.face_down && hooks.madness_exile_designation => {
            Some(CastPath {
                method: CastMethod::Madness,
                authority: OriginAuthority::AlternateCost,
                base: *mana,
                alternate_ability: None,
            })
        }
        // CR 702.143a: Foretold cards are exiled face down and known to their owner.
        CastPermission::Foretell { mana }
            if card.face_down
                && card.known_to.contains(&actor)
                && hooks.foretell_exile_designation =>
        {
            Some(CastPath {
                method: CastMethod::Foretell,
                authority: OriginAuthority::AlternateCost,
                base: *mana,
                alternate_ability: None,
            })
        }
        // CR 702.170a: Casting a plotted card is sorcery-speed only.
        CastPermission::Plot { mana }
            if !card.face_down && hooks.plot_exile_designation && context.sorcery_timing() =>
        {
            Some(CastPath {
                method: CastMethod::Plot,
                authority: OriginAuthority::AlternateCost,
                base: *mana,
                alternate_ability: None,
            })
        }
        // Warped cards exiled face up may be cast from exile during the same turn.
        CastPermission::Warp { mana } if !card.face_down && hooks.warp_end_step_exile => {
            Some(CastPath {
                method: CastMethod::Warp,
                authority: OriginAuthority::AlternateCost,
                base: *mana,
                alternate_ability: None,
            })
        }
        _ => None,
    }
}

/// Evaluate whether a hand-origin alternate cast (`Evoke`, `Bestow`, `Warp`)
/// is legally offerable given its explicit external hook flags.
pub(super) fn alternate_hand_path_ready<'a>(
    card: &Card,
    actor: SeatId,
    permission: &CastPermission,
    hooks: AlternateCastHooks,
) -> Option<CastPath<'a>> {
    if card.zone != Zone::Hand || card.owner != actor || card.physical.is_none() || card.face_down {
        return None;
    }
    match permission {
        CastPermission::Evoke {
            mana,
            extended_mana: None,
        } if hooks.evoke_etb_sacrifice => Some(CastPath {
            method: CastMethod::Evoke,
            authority: OriginAuthority::AlternateCost,
            base: *mana,
            alternate_ability: None,
        }),
        CastPermission::Bestow { mana } if hooks.bestow_aura_layer => Some(CastPath {
            method: CastMethod::Bestow,
            authority: OriginAuthority::AlternateCost,
            base: *mana,
            alternate_ability: None,
        }),
        CastPermission::Warp { mana } if hooks.warp_end_step_exile => Some(CastPath {
            method: CastMethod::Warp,
            authority: OriginAuthority::AlternateCost,
            base: *mana,
            alternate_ability: None,
        }),
        _ => None,
    }
}

/// Reusable CR 702.51 (Convoke), CR 702.66 (Delve), CR 702.126 (Improvise), and
/// CR 702.41 (Affinity) payment contribution validated against a live read frame.
#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub(super) struct AdditionalCastDiscount {
    pub generic_reduction: i64,
    pub colored_reduction: [u32; 6],
}

impl AdditionalCastDiscount {
    /// Validate and sum Convoke taps (CR 702.51): each distinct untapped
    /// controlled creature (summoning sickness does NOT block Convoke) reduces
    /// either `{1}` generic or 1 mana of one of its colors.
    #[allow(dead_code)]
    pub(super) fn validate_convoke(
        frame: &CharacteristicRead<'_>,
        actor: SeatId,
        spell_source: ObjectRef,
        choices: &[(ObjectRef, Option<ManaColor>)],
    ) -> Result<Self, Error> {
        let mut seen = BTreeSet::new();
        let mut discount = Self::default();
        for &(creature, chosen_color) in choices {
            if creature.id == spell_source.id {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "A spell cannot tap itself to pay Convoke",
                ));
            }
            if !seen.insert(creature.id) {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "Convoke requires distinct creatures",
                ));
            }
            let card = frame.state().object(creature)?;
            if card.zone != Zone::Battlefield
                || card.controller != actor
                || card.phased_out
                || card.tapped
            {
                return Err(Error::new(
                    ErrorCode::IllegalAction,
                    "Convoke requires untapped creatures controlled by the caster",
                ));
            }
            let Some(facts) = frame.current(creature)? else {
                return Err(Error::new(
                    ErrorCode::IllegalAction,
                    "Convoke creature characteristics are unavailable",
                ));
            };
            if !facts.has_type(CardType::Creature) {
                return Err(Error::new(
                    ErrorCode::IllegalAction,
                    "Only creatures may be tapped to pay Convoke",
                ));
            }
            match chosen_color {
                None => {
                    discount.generic_reduction = discount.generic_reduction.saturating_add(1);
                }
                Some(color) => {
                    if color == ManaColor::Colorless || !facts.colors.contains(&color) {
                        return Err(Error::new(
                            ErrorCode::IllegalAction,
                            "Convoke colored payment must match one of the tapped creature's colors",
                        ));
                    }
                    let slot = &mut discount.colored_reduction[color.index()];
                    *slot = slot.checked_add(1).ok_or_else(|| {
                        Error::new(ErrorCode::InvalidState, "Convoke color reduction overflow")
                    })?;
                }
            }
        }
        Ok(discount)
    }

    /// Validate and sum Delve exiles (CR 702.66): distinct known face-up cards
    /// from the caster's own graveyard (excluding the spell being cast) reduce
    /// strictly **generic** mana by `{1}` each.
    #[allow(dead_code)]
    pub(super) fn validate_delve(
        state: &State,
        actor: SeatId,
        spell_source: ObjectRef,
        exiles: &[ObjectRef],
    ) -> Result<Self, Error> {
        let mut seen = BTreeSet::new();
        for &candidate in exiles {
            if candidate.id == spell_source.id {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "Delve cannot exile the spell being cast",
                ));
            }
            if !seen.insert(candidate.id) {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "Delve requires distinct graveyard cards",
                ));
            }
            if !super::cast_costs::escape_candidate_is_valid(state, actor, spell_source, candidate)
            {
                return Err(Error::new(
                    ErrorCode::IllegalAction,
                    "Delve requires known face-up cards from the caster's own graveyard",
                ));
            }
        }
        Ok(Self {
            generic_reduction: i64::try_from(exiles.len()).unwrap_or(i64::MAX),
            colored_reduction: [0; 6],
        })
    }

    /// Validate and sum Improvise taps (CR 702.126): distinct untapped
    /// controlled artifacts reduce strictly **generic** mana by `{1}` each.
    #[allow(dead_code)]
    pub(super) fn validate_improvise(
        frame: &CharacteristicRead<'_>,
        actor: SeatId,
        spell_source: ObjectRef,
        artifacts: &[ObjectRef],
    ) -> Result<Self, Error> {
        let mut seen = BTreeSet::new();
        for &artifact in artifacts {
            if artifact.id == spell_source.id {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "A spell cannot tap itself to pay Improvise",
                ));
            }
            if !seen.insert(artifact.id) {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "Improvise requires distinct artifacts",
                ));
            }
            let card = frame.state().object(artifact)?;
            if card.zone != Zone::Battlefield
                || card.controller != actor
                || card.phased_out
                || card.tapped
            {
                return Err(Error::new(
                    ErrorCode::IllegalAction,
                    "Improvise requires untapped artifacts controlled by the caster",
                ));
            }
            let Some(facts) = frame.current(artifact)? else {
                return Err(Error::new(
                    ErrorCode::IllegalAction,
                    "Improvise artifact characteristics are unavailable",
                ));
            };
            if !facts.has_type(CardType::Artifact) {
                return Err(Error::new(
                    ErrorCode::IllegalAction,
                    "Only artifacts may be tapped to pay Improvise",
                ));
            }
        }
        Ok(Self {
            generic_reduction: i64::try_from(artifacts.len()).unwrap_or(i64::MAX),
            colored_reduction: [0; 6],
        })
    }

    /// CR 702.41 Affinity generic cost reduction from matching controlled permanents.
    pub(super) fn affinity_reduction(matching_permanents: u64, per_permanent: u16) -> Self {
        let units = i64::try_from(matching_permanents).unwrap_or(i64::MAX);
        Self {
            generic_reduction: units.saturating_mul(i64::from(per_permanent)),
            colored_reduction: [0; 6],
        }
    }

    /// Evaluate CR 702.41 Affinity generic reduction against a live read frame.
    pub(super) fn affinity_for_predicate(
        frame: &CharacteristicRead<'_>,
        actor: SeatId,
        spell_source: ObjectRef,
        predicate: &crate::game::artifacts::ObjectPredicate,
    ) -> Result<Self, Error> {
        let context = crate::game::layers::MatchContext {
            controller: actor,
            source: Some(spell_source),
        };
        let mut matching = 0u64;
        for permanent in frame
            .state()
            .battlefield()
            .filter(|card| card.controller == actor && !card.phased_out)
        {
            if frame
                .current(permanent.reference())?
                .as_ref()
                .is_some_and(|facts| crate::game::layers::matches(facts, predicate, context))
            {
                matching = matching.saturating_add(1);
            }
        }
        Ok(Self::affinity_reduction(matching, 1))
    }
}

pub(super) fn validate_overload_receipt(
    ability: &AbilityDefinition,
    paid: Option<&crate::game::artifacts::cost::PaidCostReceipt>,
    source: ObjectRef,
    actor: SeatId,
) -> Result<bool, Error> {
    let invalid = |detail| Error::new(ErrorCode::InvalidState, detail);
    let AbilityKind::OverloadedSpell { mana } = ability.kind else {
        return Ok(false);
    };
    let Some(paid) = paid else {
        return Ok(true);
    };
    if paid.payer != actor
        || paid.announced_source.id != source.id
        || paid.announced_source.incarnation.checked_add(1) != Some(source.incarnation)
    {
        return Err(invalid(
            "Overload cast receipt does not bind its actor and spell incarnation",
        ));
    }
    validate_alternate_colored_mana(&mana, ability, paid, "Overload")?;
    Ok(true)
}

pub(super) fn source_paths<'a>(
    state: &State,
    catalog: &Catalog,
    player: &Player,
    context: PriorityContext,
    card: &Card,
    definition: &'a CardDefinition,
) -> Result<Vec<CastPath<'a>>, Error> {
    let hooks = AlternateCastHooks::from_state(state, player.id, card);
    let is_live_foretold = card.zone == Zone::Exile
        && card.owner == player.id
        && card.face_down
        && card.known_to.contains(&player.id)
        && hooks.foretell_exile_designation;
    if card.physical.is_none()
        || (card.face_down && !is_live_foretold)
        || definition.has_type(CardType::Land)
        || !matches!(
            card.zone,
            Zone::Hand | Zone::Command | Zone::Graveyard | Zone::Exile
        )
    {
        return Ok(Vec::new());
    }

    let permissions = || {
        definition
            .abilities
            .iter()
            .filter_map(|ability| match &ability.kind {
                AbilityKind::CastPermission { permission } => Some(permission),
                _ => None,
            })
    };
    if permissions().any(|permission| {
        matches!(permission, CastPermission::RestrictedWindow { window }
            if !restricted_window_permits(state, player.id, *window))
    }) {
        return Ok(Vec::new());
    }
    let mut allow_ordinary_timing = true;
    if state.config().strict_timing
        && !context.sorcery_timing()
        && !definition.has_type(CardType::Instant)
    {
        let mut grants_flash = false;
        for permission in permissions() {
            if permission.grants_flash_timing() {
                grants_flash = true;
                break;
            }
            if let Some(condition) = permission.flash_condition()
                && flash_condition_permits(state, catalog, player.id, condition)?
            {
                grants_flash = true;
                break;
            }
        }
        allow_ordinary_timing = grants_flash;
    }
    let can_cast_madness_now = card.zone == Zone::Exile
        && card.owner == player.id
        && !card.face_down
        && hooks.madness_exile_designation
        && permissions().any(|permission| matches!(permission, CastPermission::Madness { .. }));
    let can_cast_rebound_now = card.zone == Zone::Exile
        && card.owner == player.id
        && !card.face_down
        && state.has_live_rebound(player.id, card.reference());
    if !allow_ordinary_timing && !can_cast_madness_now && !can_cast_rebound_now {
        return Ok(Vec::new());
    }

    let printed = |authority| printed_cast_path(definition.mana_cost, authority);

    let mut paths = Vec::new();
    if card.owner == player.id {
        match card.zone {
            Zone::Hand => {
                if let Some(path) = printed(OriginAuthority::Ordinary) {
                    paths.push(path);
                }
                for rule in permissions() {
                    match rule {
                        CastPermission::Spectacle { mana }
                            if alternative_condition_permits(
                                state,
                                player.id,
                                AlternativeCastCondition::OpponentLostLife,
                            ) =>
                        {
                            paths.push(CastPath {
                                method: CastMethod::Spectacle,
                                authority: OriginAuthority::AlternateCost,
                                base: *mana,
                                alternate_ability: None,
                            });
                        }
                        CastPermission::AlternativeFixedMana { mana, condition }
                            if alternative_condition_permits(state, player.id, *condition) =>
                        {
                            paths.push(CastPath {
                                method: CastMethod::AlternativeFixedMana,
                                authority: OriginAuthority::AlternateCost,
                                base: *mana,
                                alternate_ability: None,
                            });
                        }
                        other => {
                            if let Some(path) =
                                alternate_hand_path_ready(card, player.id, other, hooks)
                            {
                                paths.push(path);
                            }
                        }
                    }
                }
            }
            Zone::Command => {
                if let Some(designation) = card.commander
                    && let Some(path) = printed(OriginAuthority::Commander(designation))
                {
                    paths.push(path);
                }
            }
            Zone::Graveyard | Zone::Exile => {
                for rule in permissions() {
                    match rule {
                        CastPermission::PrintedPublicZones { zones }
                            if allow_ordinary_timing
                                && !card.face_down
                                && zones.contains(&card.zone) =>
                        {
                            if let Some(path) = printed(OriginAuthority::PrintedPublicZone) {
                                paths.push(path);
                            }
                        }
                        CastPermission::Flashback { mana }
                            if !card.face_down && card.zone == Zone::Graveyard =>
                        {
                            paths.push(CastPath {
                                method: CastMethod::Flashback,
                                authority: OriginAuthority::Flashback,
                                base: *mana,
                                alternate_ability: None,
                            });
                        }
                        CastPermission::Escape {
                            mana,
                            exile_other_count,
                        } if !card.face_down && card.zone == Zone::Graveyard => {
                            if rule
                                .escape_exile_term()
                                .is_some_and(|term| term.is_escape_graveyard_exile())
                                && can_pay_escape_graveyard_cost(
                                    state,
                                    player.id,
                                    card.reference(),
                                    *exile_other_count,
                                )
                            {
                                paths.push(CastPath {
                                    method: CastMethod::Escape,
                                    authority: OriginAuthority::Escape,
                                    base: *mana,
                                    alternate_ability: None,
                                });
                            }
                        }
                        other if card.zone == Zone::Exile => {
                            if let Some(path) =
                                alternate_exile_path_ready(context, card, player.id, other, hooks)
                                && (allow_ordinary_timing || path.method == CastMethod::Madness)
                            {
                                paths.push(path);
                            }
                        }
                        _ => {}
                    }
                }
            }
            _ => {}
        }
    }

    if (allow_ordinary_timing || can_cast_rebound_now)
        && card.zone == Zone::Exile
        && !card.face_down
    {
        if let Some(grant) = state.play_permission(player.id, card.reference()) {
            let authority = OriginAuthority::GrantedExile(grant.id);
            if !can_cast_rebound_now
                && let Some(path) = printed(authority)
            {
                paths.push(path);
            }
            if grant.price == PermittedPlayPrice::PrintedOrWithoutBaseManaCost {
                paths.push(CastPath {
                    method: CastMethod::WithoutManaCost,
                    authority,
                    base: ManaCost {
                        generic: 0,
                        colored: [0; 6],
                    },
                    alternate_ability: None,
                });
            }
        }
    }

    if allow_ordinary_timing {
        if let Some((base, ability)) =
            definition
                .abilities
                .iter()
                .find_map(|program| match program.kind {
                    AbilityKind::OverloadedSpell { mana } => Some((mana, program.id.as_str())),
                    _ => None,
                })
        {
            let alternates: Vec<_> = paths
                .iter()
                .filter(|path| path.method == CastMethod::Printed)
                .map(|path| CastPath {
                    method: CastMethod::Overload,
                    authority: path.authority,
                    base,
                    alternate_ability: Some(ability),
                })
                .collect();
            paths.extend(alternates);
        }
    }
    Ok(paths)
}

fn printed_cast_path(
    mana_cost: Option<ManaCost>,
    authority: OriginAuthority,
) -> Option<CastPath<'static>> {
    mana_cost.map(|base| CastPath {
        method: CastMethod::Printed,
        authority,
        base,
        alternate_ability: None,
    })
}

pub(crate) fn restricted_window_permits(
    state: &State,
    actor: SeatId,
    window: CastRestriction,
) -> bool {
    if !state.player(actor).is_ok_and(|player| player.in_game) {
        return false;
    }
    let active = active_player(state);
    let opponent = active != actor && state.player(active).is_ok_and(|player| player.in_game);
    match window {
        CastRestriction::DeclareAttackers { require_attacked } => {
            turn(state).step == Step::DeclareAttackers
                && crate::game::combat::declared_attacked_players(state)
                    .is_some_and(|seats| !require_attacked || seats.contains(&actor))
        }
        CastRestriction::OpponentTurn => opponent,
        CastRestriction::DuringOpponentUpkeep => opponent && turn(state).step == Step::Upkeep,
        CastRestriction::AfterOpponentUpkeep => opponent && upkeep_completed(state) == Some(true),
    }
}

pub(crate) fn validate_cast_method_receipt(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    ability: &AbilityDefinition,
    origin: Zone,
) -> Result<(), Error> {
    let invalid = |detail| Error::new(ErrorCode::InvalidState, detail);
    if entry.object.kind != StackKind::Spell {
        return Err(invalid("Cast receipt needs an actual stack spell"));
    }
    let source = entry
        .object
        .source
        .ok_or_else(|| invalid("Cast lost its exact stack source"))?;
    let card = state.object(source)?;
    let actor = entry.object.controller;
    let printed = catalog
        .card(&card.definition)
        .ok_or_else(|| invalid("Cast source lost its printed program"))?;
    let paid = entry.paid_cost.as_ref();
    if let Some(receipt) = paid {
        receipt.validate_for(ability.costs.as_ref())?;
        if catalog.schema_version() >= 6
            && let Some(cost) = ability.costs.as_ref()
        {
            for addon in &cost.addons {
                receipt.checked_addon_count(Some(cost), addon.slot)?;
            }
        }
        if catalog.schema_version() >= 6
            && let Some(occurrence) = entry
                .action_announcement
                .and_then(|event| crate::game::events::event_at(state, event))
            && let EventKind::SpellCast { addons, .. } = &occurrence.kind
            && *addons != receipt.declaration.addons
        {
            return Err(invalid(
                "Stack spell changed its committed repeatable addon declaration",
            ));
        }
    }
    if state.rules_profile().edition() == crate::game::rules_profile::RulesEdition::StateAuthority {
        if paid.is_some_and(|receipt| receipt.intrinsic_counter_prohibition)
            != printed_counter_prohibition(printed)
        {
            return Err(invalid(
                "Stack spell changed its printed counter prohibition",
            ));
        }
        let destination = paid
            .and_then(|receipt| receipt.default_destination)
            .ok_or_else(|| invalid("Cast lost its actual successful resolution destination"))?;
        let occurrence = entry
            .action_announcement
            .and_then(|event| crate::game::events::event_at(state, event));
        if !occurrence.is_some_and(|event| matches!(&event.kind,
            EventKind::SpellCast { source: announced, default_destination: Some(recorded), .. }
            if *announced == source && *recorded == destination))
        {
            return Err(invalid(
                "Stack spell changed its committed default destination",
            ));
        }
    }
    let method = paid.map_or(CastMethod::Printed, |receipt| {
        receipt.declaration.cast_method
    });
    let permission = paid.and_then(|receipt| receipt.declaration.play_permission);
    let grant = paid.and_then(|receipt| receipt.granted_play.as_ref());

    if card.zone != Zone::Stack
        || card.controller != actor
        || (catalog.schema_version() >= 5 && paid.is_none())
        || (method == CastMethod::Overload)
            != matches!(ability.kind, AbilityKind::OverloadedSpell { .. })
        || (catalog.schema_version() < 5
            && (method != CastMethod::Printed || !matches!(origin, Zone::Hand | Zone::Command)))
    {
        return Err(invalid(
            "Stack spell does not match its committed cast method",
        ));
    }

    if let Some(grant) = grant {
        if origin != Zone::Exile
            || permission != Some(grant.permission.id())
            || grant.permission.actor() != actor
            || paid.is_none_or(|receipt| receipt.announced_source != grant.permission.object())
            || method.is_printed_permission_method()
            || method == CastMethod::WithoutManaCost
                && grant.permission.price() != PermittedPlayPrice::PrintedOrWithoutBaseManaCost
        {
            return Err(invalid(
                "Stack spell differs from the consumed play permission",
            ));
        }
        crate::game::events::validate_permitted_zone_arrival(
            state,
            &grant.permission,
            grant.arrival,
            source,
        )?;
        return Ok(());
    }
    if permission.is_some() || method == CastMethod::WithoutManaCost || card.owner != actor {
        return Err(invalid("Cast lacks its committed public-zone authority"));
    }

    let find_permission = |condition: fn(&CastPermission) -> bool| {
        printed.abilities.iter().find_map(|def| match &def.kind {
            AbilityKind::CastPermission { permission } if condition(permission) => Some(permission),
            _ => None,
        })
    };
    let valid = match (method, origin) {
        (CastMethod::Flashback, Zone::Graveyard) => {
            if find_permission(|p| matches!(p, CastPermission::Flashback { .. })).is_none() {
                false
            } else if paid.is_some() {
                validate_alternate_permission_receipt(printed, method, ability, paid, source, actor)?
            } else {
                true
            }
        }
        (CastMethod::Escape, Zone::Graveyard) => {
            validate_escape_cast_receipt(state, catalog, printed, entry, ability, paid, source, actor)?
        }
        (CastMethod::Spectacle | CastMethod::AlternativeFixedMana, Zone::Hand) => {
            validate_alternate_permission_receipt(printed, method, ability, paid, source, actor)?
        }
        (CastMethod::Overload, Zone::Hand) => {
            validate_overload_receipt(ability, paid, source, actor)?
        }
        (CastMethod::Overload, Zone::Command) => {
            card.commander.is_some() && validate_overload_receipt(ability, paid, source, actor)?
        }
        (CastMethod::Overload, Zone::Graveyard | Zone::Exile) => {
            printed.abilities.iter().any(|def| {
                matches!(
                    &def.kind,
                    AbilityKind::CastPermission {
                        permission: CastPermission::PrintedPublicZones { zones }
                    } if zones.contains(&origin)
                )
            }) && validate_overload_receipt(ability, paid, source, actor)?
        }
        (CastMethod::Madness | CastMethod::Foretell | CastMethod::Plot | CastMethod::Warp, Zone::Exile) => {
            validate_alternate_permission_receipt(printed, method, ability, paid, source, actor)?
        }
        // Evoke, Bestow, and hand-origin Warp remain fail-closed until their
        // external ETB-sacrifice / Aura-layer / end-step-exile hooks are wired.
        (m, _) if m.is_printed_permission_method() || m == CastMethod::WithoutManaCost => false,
        (_, Zone::Hand) => true,
        (_, Zone::Command) => card.commander.is_some(),
        (_, Zone::Graveyard) => find_permission(|p| {
            matches!(p, CastPermission::PrintedPublicZones { zones }
                if zones.contains(&Zone::Graveyard))
        })
        .is_some(),
        (_, Zone::Exile) => find_permission(|p| {
            matches!(p, CastPermission::PrintedPublicZones { zones }
                if zones.contains(&Zone::Exile))
        })
        .is_some(),
        _ => false,
    };
    valid
        .then_some(())
        .ok_or_else(|| invalid("Cast method does not authorize its committed origin"))
}

fn validate_alternate_colored_mana(
    mana: &ManaCost,
    ability: &AbilityDefinition,
    paid: &crate::game::artifacts::cost::PaidCostReceipt,
    label: &str,
) -> Result<(), Error> {
    let mut after_base = [0u32; 6];
    for (remaining, (&spent, &base)) in after_base
        .iter_mut()
        .zip(paid.mana_spent.iter().zip(mana.colored.iter()))
    {
        *remaining = spent.checked_sub(u32::from(base)).ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidState,
                format!("{label} cast paid less colored mana than its alternate cost requires"),
            )
        })?;
    }
    crate::game::artifacts::cost::validate_required_colored_mana(
        after_base,
        &paid.declaration,
        ability.costs.as_ref(),
    )
}

fn validate_alternate_permission_receipt(
    printed: &CardDefinition,
    method: CastMethod,
    ability: &AbilityDefinition,
    paid: Option<&crate::game::artifacts::cost::PaidCostReceipt>,
    source: ObjectRef,
    actor: SeatId,
) -> Result<bool, Error> {
    let invalid = |detail| Error::new(ErrorCode::InvalidState, detail);
    let Some(permission) = printed.abilities.iter().find_map(|def| match &def.kind {
        AbilityKind::CastPermission { permission } if permission.cast_method() == Some(method) => {
            Some(permission)
        }
        _ => None,
    }) else {
        return Ok(false);
    };
    let Some(mana) = permission.alternate_mana_cost() else {
        return Ok(false);
    };
    let paid = paid.ok_or_else(|| invalid("Alternate cast lacks its paid-cost receipt"))?;
    if paid.declaration.play_permission.is_some()
        || paid.payer != actor
        || paid.announced_source.id != source.id
        || paid.announced_source.incarnation.checked_add(1) != Some(source.incarnation)
    {
        return Err(invalid(
            "Alternate cast receipt does not bind its actor and spell incarnation",
        ));
    }
    validate_alternate_colored_mana(&mana, ability, paid, "Alternate cast")?;
    Ok(true)
}

/// Fail-closed pre-payment validator for Escape graveyard casting (CR 702.138a),
/// combining `SelectedCost::is_escape_graveyard_exile` with
/// `cast_costs::validate_escape_graveyard_cost`.
#[allow(dead_code)]
pub(crate) fn validate_escape_offer_payment(
    state: &State,
    actor: SeatId,
    source: ObjectRef,
    permission: &CastPermission,
    chosen_exiles: &[ObjectRef],
) -> Result<(), Error> {
    let exile_term = permission
        .escape_exile_term()
        .filter(|term| term.is_escape_graveyard_exile())
        .ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidArtifact,
                "Escape cast requires a valid graveyard exile cost",
            )
        })?;
    exile_term.validate_escape_exile()?;
    validate_escape_graveyard_cost(state, actor, source, exile_term.count, chosen_exiles)
}

#[allow(clippy::too_many_arguments)]
fn validate_escape_cast_receipt(
    state: &State,
    catalog: &Catalog,
    printed: &CardDefinition,
    entry: &StackEntry,
    ability: &AbilityDefinition,
    paid: Option<&crate::game::artifacts::cost::PaidCostReceipt>,
    source: ObjectRef,
    actor: SeatId,
) -> Result<bool, Error> {
    let invalid = |detail| Error::new(ErrorCode::InvalidState, detail);
    let Some(permission @ CastPermission::Escape { mana, .. }) =
        printed.abilities.iter().find_map(|def| match &def.kind {
            AbilityKind::CastPermission {
                permission: permission @ CastPermission::Escape { .. },
            } => Some(permission),
            _ => None,
        })
    else {
        return Ok(false);
    };
    let exile_term = permission
        .escape_exile_term()
        .filter(|term| term.is_escape_graveyard_exile())
        .ok_or_else(|| invalid("Escape permission lacks a valid graveyard exile cost"))?;
    exile_term
        .validate_escape_exile()
        .map_err(|_| invalid("Escape permission lacks a valid graveyard exile cost"))?;
    let paid = paid.ok_or_else(|| invalid("Escape cast lacks its paid-cost receipt"))?;
    if paid.declaration.play_permission.is_some()
        || paid.payer != actor
        || paid.announced_source.id != source.id
        || paid.announced_source.incarnation.checked_add(1) != Some(source.incarnation)
    {
        return Err(invalid(
            "Escape receipt does not bind its actor and spell incarnation",
        ));
    }
    validate_alternate_colored_mana(mana, ability, paid, "Escape")?;
    let expected = usize::from(exile_term.count);
    let mut seen = BTreeSet::new();
    let mut verified_exiles = 0usize;
    for paid_obj in &paid.objects {
        if paid_obj.tap_paid {
            return Err(invalid("Escape exile payment cannot be a tap payment"));
        }
        if paid_obj.object.id == source.id || paid_obj.object.id == paid.announced_source.id {
            return Err(invalid(
                "Escape cannot exile the spell card being cast to pay its own cost",
            ));
        }
        if !seen.insert(paid_obj.object.id) {
            return Err(invalid(
                "Escape exile payment requires distinct graveyard cards",
            ));
        }
        if catalog.schema_version() >= 5
            && entry
                .action_announcement
                .is_some_and(|action_id| paid_obj.departure_event >= action_id)
        {
            return Err(invalid(
                "Escape exile departure must precede spell announcement",
            ));
        }
        let receipt = crate::game::events::paid_selected_departure(
            state,
            paid_obj.object,
            paid_obj.departure_event,
            actor,
            &paid.ability,
            paid_obj.slot,
            paid_obj.occurrence,
            crate::game::events::PaidDepartureKind::Exile,
        )
        .map_err(|_| invalid("Escape exile payment lacks its verified exile departure"))?;
        if receipt.before.origin != Zone::Graveyard
            || receipt.before.owner != actor
            || receipt.before.physical.is_none()
            || receipt.destination != Zone::Exile
        {
            return Err(invalid(
                "Escape exile payment must exile a physical card from the actor's own graveyard",
            ));
        }
        verified_exiles += 1;
    }
    if verified_exiles != expected {
        return Err(invalid(
            "Escape cast receipt does not verify the exact count of exiled graveyard cards",
        ));
    }
    Ok(true)
}

pub(super) fn printed_counter_prohibition(card: &CardDefinition) -> bool {
    card.abilities.iter().any(|ability| {
        matches!(
            ability.kind,
            AbilityKind::CastPermission {
                permission: CastPermission::CannotBeCountered
            }
        )
    })
}

/// Countering is an effect result, not a targeting restriction. A protected
/// spell remains a legal target and retains its exact stack entry when a
/// counter attempt reaches this committed prohibition.
pub(crate) fn sealed_counter_prohibition(entry: &StackEntry) -> bool {
    entry.object.kind == StackKind::Spell
        && entry
            .paid_cost
            .as_ref()
            .is_some_and(|paid| paid.intrinsic_counter_prohibition)
}

/// The actual six-color final cast payment, scoped to the original physical
/// spell incarnation. A copy or an ability has no original cast payment.
pub fn spell_mana_spent(
    entry: &StackEntry,
) -> Option<(ObjectRef, crate::game::state::ManaPool)> {
    if entry.object.kind != StackKind::Spell {
        return None;
    }
    let source = entry.object.source?;
    let payment = entry.paid_cost.as_ref()?;
    (payment.announced_source.id == source.id
        && payment.announced_source.incarnation.checked_add(1) == Some(source.incarnation)
        && payment.payer == entry.object.controller
        && entry.object.program.ability.as_deref() == Some(payment.ability.as_str()))
    .then_some((source, payment.mana_spent))
}

/// Actual final units produced by a Treasure and spent on the original live
/// spell. Intermediate input to a mana ability is never spell payment.
pub fn spell_treasure_mana_spent(state: &State, entry: &StackEntry) -> Result<Option<u64>, Error> {
    if !super::uses_native_mana_receipts(state)
        || spell_mana_spent(entry).is_none()
        || !crate::game::scheduler::stack(state).contains(entry)
    {
        return Ok(None);
    }
    let paid = entry.paid_cost.as_ref().ok_or_else(|| {
        Error::new(
            ErrorCode::InvalidState,
            "Physical spell has no committed mana receipt",
        )
    })?;
    let portions = entry
        .action_announcement
        .and_then(|id| crate::game::events::final_mana_sources(state, id))
        .filter(|portions| *portions == paid.spent_sources.as_slice())
        .ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidState,
                "Original cast lacks its verified mana spending occurrence",
            )
        })?;
    let spent_total = paid.mana_spent.iter().copied().map(u64::from).sum::<u64>();
    let mut amount = 0u64;
    let mut attributed_total = 0u64;
    for portion in portions {
        let Some(production) = portion.production_event else {
            // A historical attributed lot without original publication is unknown.
            return Ok(None);
        };
        let treasure =
            crate::game::events::mana_was_produced_by_treasure(state, production, portion.source)
                .ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidState,
                    "Paid mana origin no longer binds its source publication",
                )
            })?;
        let units = portion.amounts.iter().copied().map(u64::from).sum::<u64>();
        attributed_total = attributed_total.checked_add(units).ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidState,
                "Attributed mana total overflow",
            )
        })?;
        if treasure {
            amount = amount.checked_add(units).ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidState,
                    "Treasure mana total overflow",
                )
            })?;
        }
    }
    Ok((attributed_total == spent_total).then_some(amount))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::cost::{CostDeclaration, PaidCostReceipt};
    use crate::game::state::ObjectId;

    fn obj(id: u64) -> ObjectRef {
        ObjectRef {
            id: ObjectId(id),
            incarnation: 1,
        }
    }

    #[test]
    fn affinity_and_alternate_colored_mana_enforce_generic_only_rules() {
        let aff = AdditionalCastDiscount::affinity_reduction(4, 1);
        assert_eq!(aff.generic_reduction, 4);
        assert_eq!(aff.colored_reduction, [0; 6]);

        let huge = AdditionalCastDiscount::affinity_reduction(u64::MAX, u16::MAX);
        assert_eq!(huge.generic_reduction, i64::MAX);

        let ability = AbilityDefinition {
            id: "test:spell".into(),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            target_groups: Vec::new(),
        };
        let alt_mana = ManaCost {
            generic: 1,
            colored: [0, 2, 0, 0, 0, 0],
        };
        let mut receipt = PaidCostReceipt {
            payer: SeatId(0),
            announced_source: obj(5),
            ability: "test:spell".into(),
            declaration: CostDeclaration::default(),
            mana_spent: [0, 2, 0, 0, 0, 1],
            spent_sources: Vec::new(),
            default_destination: Some(Zone::Graveyard),
            intrinsic_counter_prohibition: false,
            objects: Vec::new(),
            source_damage: None,
            source_payment: None,
            counter: None,
            activation_price: None,
            granted_play: None,
        };
        assert!(validate_alternate_colored_mana(&alt_mana, &ability, &receipt, "Test").is_ok());

        receipt.mana_spent = [0, 1, 0, 0, 0, 2];
        assert!(validate_alternate_colored_mana(&alt_mana, &ability, &receipt, "Test").is_err());
    }

    #[test]
    fn alternate_cast_hooks_fail_closed_when_external_subsystems_are_unwired() {
        let hooks = AlternateCastHooks::default();
        assert!(!hooks.evoke_etb_sacrifice);
        assert!(!hooks.bestow_aura_layer);
        assert!(!hooks.warp_end_step_exile);
        assert!(!hooks.madness_exile_designation);
        assert!(!hooks.foretell_exile_designation);
        assert!(!hooks.plot_exile_designation);
    }

    #[test]
    fn cast_permission_disposition_classifies_all_variants_without_wildcards() {
        use crate::game::artifacts::ObjectPredicate;

        let mana = ManaCost {
            generic: 1,
            colored: [0, 1, 0, 0, 0, 0],
        };
        assert_eq!(
            cast_permission_disposition(&CastPermission::Madness { mana }),
            CastPermissionDisposition::LiveRoute
        );
        assert_eq!(
            cast_permission_disposition(&CastPermission::Foretell { mana }),
            CastPermissionDisposition::LiveRoute
        );
        assert_eq!(
            cast_permission_disposition(&CastPermission::Plot { mana }),
            CastPermissionDisposition::LiveRoute
        );
        assert_eq!(
            cast_permission_disposition(&CastPermission::Warp { mana }),
            CastPermissionDisposition::LiveRoute
        );
        for perm in [
            CastPermission::Convoke,
            CastPermission::Delve,
            CastPermission::Improvise,
            CastPermission::Assist,
            CastPermission::Affinity {
                quality: "artifacts".into(),
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Artifact],
                    ..ObjectPredicate::default()
                },
            },
        ] {
            assert_eq!(
                cast_permission_disposition(&perm),
                CastPermissionDisposition::PaymentModifier
            );
        }
        for perm in [
            CastPermission::Evoke {
                mana,
                extended_mana: None,
            },
            CastPermission::Bestow { mana },
            CastPermission::Emerge {
                mana,
                sacrifice_type: CardType::Creature,
            },
            CastPermission::Suspend {
                mana,
                time_counters: 3,
            },
            CastPermission::Buyback { mana },
            CastPermission::Dash { mana },
            CastPermission::Blitz { mana },
            CastPermission::Retrace,
            CastPermission::JumpStart,
            CastPermission::Rebound,
            CastPermission::Aftermath,
            CastPermission::Mayhem { mana: Some(mana) },
            CastPermission::Morph { mana },
            CastPermission::Megamorph { mana },
            CastPermission::Disguise {
                mana,
                extended_mana: None,
            },
            CastPermission::Cloak { mana },
        ] {
            assert!(matches!(
                cast_permission_disposition(&perm),
                CastPermissionDisposition::RequiresExternalHook(_)
            ));
        }
    }

    #[test]
    fn printed_cast_path_omits_absent_mana_cost_and_includes_zero() {
        assert!(printed_cast_path(None, OriginAuthority::Ordinary).is_none());

        let zero = ManaCost {
            generic: 0,
            colored: [0; 6],
        };
        let path = printed_cast_path(Some(zero), OriginAuthority::Ordinary)
            .expect("{0} spell must offer Printed cast path");
        assert_eq!(path.method, CastMethod::Printed);
        assert_eq!(path.authority, OriginAuthority::Ordinary);
        assert_eq!(path.base, zero);
        assert_eq!(path.alternate_ability, None);
    }
}
