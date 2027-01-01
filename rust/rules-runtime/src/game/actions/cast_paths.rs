//! Bind legal source origins and their alternative base prices to issued offers.

use super::PriorityContext;
use super::cast_costs::{can_pay_escape_graveyard_cost, validate_escape_graveyard_cost};
use crate::game::artifacts::cast_permissions::{
    AlternativeCastCondition, CastMethod, CastPermission, CastRestriction, CombatWindowTurn,
    FlashCondition, TopOfLibraryFilter,
};
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, CardDefinition, CardFaceRef, CardLayout, CardType, Catalog,
    Keyword, ManaColor, ManaCost,
};
use crate::game::combat::CombatEvent;
use crate::game::effects::cast_permissions::{
    CastRuleWorld, SpellCastHistoryEvent, SpellQueryView, StaticCastCondition, StaticCastRule,
    StaticCastRuleKind, StaticPlayerRestrictionKind, cast_prohibition, cast_timing_query,
};
use crate::game::events::{DamageTarget, EventKind, journal};
use crate::game::layers::{CharacteristicRead, current_characteristics, printed_mana_value};
use crate::game::scheduler::{
    SchedulerEvent, StackEntry, StackKind, Step, active_player, stack, turn, upkeep_completed,
};
use crate::game::state::{
    AttachmentTarget, Card, CommanderDesignationId, ExileLinkLifetime, FaceState, ObjectRef,
    PermittedPlayPrice, PlayPermissionId, Player, SeatId, State, Zone,
};
use crate::game::wire::{Action, ChoiceSlot, ChoiceValue, Error, ErrorCode, Offer};
use std::collections::{BTreeMap, BTreeSet};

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
    WebSlinging,
    GraveyardDiscard,
    WithoutManaCost,
    Overload,
    GrantedOverload,
    Cleave,
    GrantedCleave,
}

impl OfferedCastRoute {
    const ALL_NON_PRINTED: [Self; 19] = [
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
        Self::WebSlinging,
        Self::GraveyardDiscard,
        Self::WithoutManaCost,
        Self::Overload,
        Self::GrantedOverload,
        Self::Cleave,
        Self::GrantedCleave,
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
            Self::WebSlinging => "web_slinging",
            Self::GraveyardDiscard => "graveyard_discard",
            Self::WithoutManaCost => "without_mana_cost",
            Self::Overload => "overload",
            Self::GrantedOverload => "granted_overload",
            Self::Cleave => "cleave",
            Self::GrantedCleave => "granted_cleave",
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
    GrantedGraveyard,
    GrantedFreeCast(Option<CommanderDesignationId>),
    ResolutionFreeCast(Option<CommanderDesignationId>),
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) struct CastPath<'a> {
    pub method: CastMethod,
    pub authority: OriginAuthority,
    pub base: ManaCost,
    pub alternate_ability: Option<&'a str>,
    pub face: FaceState,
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
            (CastMethod::WebSlinging, _) => OfferedCastRoute::WebSlinging,
            (CastMethod::GraveyardDiscard, _) => OfferedCastRoute::GraveyardDiscard,
            (CastMethod::WithoutManaCost, _) => OfferedCastRoute::WithoutManaCost,
            (CastMethod::Overload, OriginAuthority::GrantedExile(_)) => {
                OfferedCastRoute::GrantedOverload
            }
            (CastMethod::Overload, _) => OfferedCastRoute::Overload,
            (CastMethod::Cleave, OriginAuthority::GrantedExile(_)) => {
                OfferedCastRoute::GrantedCleave
            }
            (CastMethod::Cleave, _) => OfferedCastRoute::Cleave,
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
            OriginAuthority::GrantedFreeCast(id) | OriginAuthority::ResolutionFreeCast(id) => id,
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

pub(super) fn life_loss_event_seat(kind: &EventKind) -> Option<SeatId> {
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

fn life_gain_event_seat(kind: &EventKind) -> Option<SeatId> {
    match kind {
        EventKind::LifeGained { seat, amount, .. } if *amount > 0 => Some(*seat),
        EventKind::LifeChanged { seat, delta } if *delta > 0 => Some(*seat),
        _ => None,
    }
}

fn opponent_gained_life_this_turn(state: &State, actor: SeatId) -> bool {
    current_turn_events(state).any(|kind| {
        life_gain_event_seat(kind).is_some_and(|seat| {
            seat != actor && state.player(seat).is_ok_and(|player| player.in_game)
        })
    })
}

fn opponent_met_event_count_this_turn<F>(
    state: &State,
    actor: SeatId,
    threshold: usize,
    mut seat_of: F,
) -> bool
where
    F: FnMut(&EventKind) -> Option<SeatId>,
{
    let mut counts = BTreeMap::<SeatId, usize>::new();
    for kind in current_turn_events(state) {
        let Some(seat) = seat_of(kind) else {
            continue;
        };
        if seat == actor || !state.player(seat).is_ok_and(|player| player.in_game) {
            continue;
        }
        let count = counts.entry(seat).or_insert(0);
        *count = count.saturating_add(1);
        if *count >= threshold {
            return true;
        }
    }
    false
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

fn cast_condition_holds(
    state: &State, catalog: &Catalog, actor: SeatId, source: ObjectRef,
    condition: &crate::game::artifacts::quantity::PublicCondition,
) -> Result<bool, Error> {
    if catalog.schema_version() < 6 {
        return Ok(false);
    }
    crate::game::layers::public_condition_holds(
        state, catalog, condition,
        crate::game::layers::MatchContext { controller: actor, source: Some(source) },
        None,
    )
}

fn differently_named_creature_died(state: &State, excluded_name: &str) -> bool {
    current_turn_events(state).any(|event| matches!(event,
        EventKind::ZoneChanged {
            origin: Zone::Battlefield, destination: Zone::Graveyard,
            from: Some(old), to: Some(new), details: Some(details), ..
        } if old.id == new.id && old.incarnation.checked_add(1) == Some(new.incarnation)
            && details.before.as_ref().is_some_and(|facts| {
                facts.reference == *old && facts.zone == Zone::Battlefield
                    && facts.has_type(CardType::Creature)
                    && !facts.name.eq_ignore_ascii_case(excluded_name)
            })
    ))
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
        FlashCondition::ControllerPowerFour => {
            use crate::game::artifacts::quantity::{EffectiveStat, NumericComparison, PublicCondition};
            crate::game::layers::public_condition_holds(
                state, catalog, &PublicCondition::ControllerCreatureNumericExists {
                    characteristic: EffectiveStat::Power,
                    comparison: NumericComparison::AtLeast,
                    value: 4, exclude_source: false,
                }, crate::game::layers::MatchContext { controller: actor, source: None }, None,
            )
        }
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
    catalog: &Catalog,
    actor: SeatId,
    condition: &AlternativeCastCondition,
) -> Result<bool, Error> {
    if !state.player(actor).is_ok_and(|player| player.in_game) {
        return Ok(false);
    }
    let active = active_player(state);
    match condition {
        AlternativeCastCondition::Always => Ok(true),
        AlternativeCastCondition::OpponentLostLife => {
            Ok(opponent_lost_life_this_turn(state, actor))
        }
        AlternativeCastCondition::ControllerCastAnotherSpell => {
            Ok(controller_cast_another_spell_this_turn(state, actor))
        }
        AlternativeCastCondition::NotYourTurn => {
            Ok(active != actor && state.player(active).is_ok_and(|player| player.in_game))
        }
        AlternativeCastCondition::YourTurn => Ok(active == actor),
        AlternativeCastCondition::ControlledCommander => Ok(state.battlefield().any(|card| {
            card.controller == actor
                && !card.phased_out
                && !card.face_down
                && card.commander.is_some()
        })),
        AlternativeCastCondition::ControlsBasicLandType { subtype } => {
            for card in state.battlefield() {
                if card.zone != Zone::Battlefield
                    || card.phased_out
                    || card.controller != actor
                {
                    continue;
                }
                if let Some(facts) = current_characteristics(state, catalog, card.reference())?
                    && facts.controller == actor
                    && facts
                        .subtypes
                        .iter()
                        .any(|s| s.eq_ignore_ascii_case(subtype))
                {
                    return Ok(true);
                }
            }
            Ok(false)
        }
        AlternativeCastCondition::LandPair {
            basic_land_type,
            opponent_basic_land_type,
        } => {
            let mut has_own = false;
            let mut has_opponent = false;
            for card in state.battlefield() {
                if card.zone != Zone::Battlefield || card.phased_out {
                    continue;
                }
                let is_actor = card.controller == actor;
                let is_live_opponent = card.controller != actor
                    && state
                        .player(card.controller)
                        .is_ok_and(|player| player.in_game);
                if (!is_actor || has_own) && (!is_live_opponent || has_opponent) {
                    continue;
                }
                if let Some(facts) = current_characteristics(state, catalog, card.reference())? {
                    if !has_own
                        && is_actor
                        && facts.controller == actor
                        && facts
                            .subtypes
                            .iter()
                            .any(|s| s.eq_ignore_ascii_case(basic_land_type))
                    {
                        has_own = true;
                    }
                    if !has_opponent
                        && is_live_opponent
                        && facts.controller != actor
                        && state
                            .player(facts.controller)
                            .is_ok_and(|player| player.in_game)
                        && facts
                            .subtypes
                            .iter()
                            .any(|s| s.eq_ignore_ascii_case(opponent_basic_land_type))
                    {
                        has_opponent = true;
                    }
                    if has_own && has_opponent {
                        return Ok(true);
                    }
                }
            }
            Ok(false)
        }
        AlternativeCastCondition::Freerunning => Ok(current_turn_events(state).any(|kind| {
            let EventKind::Damage {
                source,
                target,
                dealt,
                combat: true,
                combat_source,
                ..
            } = kind
            else {
                return false;
            };
            if *dealt == 0
                || source.controller != actor
                || !matches!(target, DamageTarget::Player(_))
            {
                return false;
            }
            let is_assassin = combat_source.as_ref().is_some_and(|facts| {
                facts.creature
                    && facts
                        .subtypes
                        .iter()
                        .any(|s| s.eq_ignore_ascii_case("Assassin"))
            });
            let is_commander = source.keywords.commander.is_some()
                || source.object.is_some_and(|obj| {
                    state
                        .card(obj.id)
                        .is_some_and(|card| card.commander.is_some())
                });
            is_assassin || is_commander
        })),
        AlternativeCastCondition::MinimumBattlefieldCreatures {
            minimum_creature_count,
        } => {
            let needed = usize::try_from(*minimum_creature_count).unwrap_or(usize::MAX);
            if needed == 0 {
                return Ok(false);
            }
            let frame = CharacteristicRead::new(state, catalog);
            let mut count = 0usize;
            for card in state.battlefield() {
                if card.zone != Zone::Battlefield || card.phased_out {
                    continue;
                }
                if frame
                    .current(card.reference())?
                    .as_ref()
                    .is_some_and(|facts| facts.has_type(CardType::Creature))
                {
                    count = count.saturating_add(1);
                    if count >= needed {
                        return Ok(true);
                    }
                }
            }
            Ok(false)
        }
        AlternativeCastCondition::AtLeastFourAttackingCreatures => {
            Ok(state.combat().attacks().count() >= 4)
        }
        AlternativeCastCondition::AtLeastThreeAttackingCreatures => {
            Ok(state.combat().attacks().count() >= 3)
        }
        AlternativeCastCondition::ExactlyOneAttackingCreature => {
            Ok(state.combat().attacks().count() == 1)
        }
        AlternativeCastCondition::OpponentGainedLife => {
            Ok(opponent_gained_life_this_turn(state, actor))
        }
        AlternativeCastCondition::OpponentDrewThree => {
            Ok(opponent_met_event_count_this_turn(state, actor, 3, |kind| {
                match kind {
                    EventKind::CardDrawn { seat, .. } => Some(*seat),
                    _ => None,
                }
            }))
        }
        AlternativeCastCondition::OpponentCastThreeSpells => {
            Ok(opponent_met_event_count_this_turn(state, actor, 3, |kind| {
                match kind {
                    EventKind::SpellCast { seat, .. } => Some(*seat),
                    _ => None,
                }
            }))
        }
        AlternativeCastCondition::OpponentCreatureArrivals => {
            Ok(opponent_met_event_count_this_turn(state, actor, 2, |kind| {
                match kind {
                    EventKind::ZoneChanged {
                        destination: Zone::Battlefield,
                        entry: Some(facts),
                        ..
                    } if facts.has_type(CardType::Creature) => Some(facts.controller),
                    _ => None,
                }
            }))
        }
        AlternativeCastCondition::OpponentGraveyardArrivals => {
            Ok(opponent_met_event_count_this_turn(state, actor, 3, |kind| {
                match kind {
                    EventKind::ZoneChanged {
                        destination: Zone::Graveyard, to: Some(card), details: Some(details), ..
                    } if !details.token => state.retained_object_owner(card.id),
                    _ => None,
                }
            }))
        }
        AlternativeCastCondition::DamagedByTwoCreatures => {
            let mut creatures = BTreeSet::new();
            Ok(current_turn_events(state).any(|event| {
                let EventKind::Damage {
                    source, target: DamageTarget::Player(player), dealt, combat_source, ..
                } = event else { return false; };
                *player == actor && *dealt > 0
                    && combat_source.as_ref().map_or(source.protection_creature == Some(true), |f| f.creature)
                    && source.object.is_some_and(|object| creatures.insert(object))
                    && creatures.len() >= 2
            }))
        }
        AlternativeCastCondition::ProwlRogue => Ok(current_turn_events(state).any(|event| {
            matches!(event, EventKind::Damage {
                source, target: DamageTarget::Player(_), dealt, combat: true,
                combat_source: Some(facts), ..
            } if source.controller == actor && *dealt > 0 && facts.creature
                && (facts.all_creature_types || facts.subtypes.iter().any(|s| s.eq_ignore_ascii_case("rogue"))))
        })),
        AlternativeCastCondition::OpponentLandArrivals => {
            Ok(opponent_met_event_count_this_turn(state, actor, 2, |kind| {
                match kind {
                    EventKind::ZoneChanged {
                        destination: Zone::Battlefield,
                        entry: Some(facts),
                        ..
                    } if facts.has_type(CardType::Land) => Some(facts.controller),
                    _ => None,
                }
            }))
        }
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
        | CastPermission::FlashIf { .. }
        | CastPermission::FlashWithCondition { .. }
        | CastPermission::CannotBeCountered
        | CastPermission::RestrictedWindow { .. } => CastPermissionDisposition::TimingOrProtection,
        CastPermission::Flashback { .. }
        | CastPermission::Escape { .. }
        | CastPermission::Spectacle { .. }
        | CastPermission::AlternativeFixedMana { .. }
        | CastPermission::GraveyardIf { .. }
        | CastPermission::GraveyardAfterDifferentNameDeath
        | CastPermission::GraveyardDiscard { .. }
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
        CastPermission::AlternateCostWithObjectCost { .. }
            if permission.web_slinging_term().is_some() => CastPermissionDisposition::LiveRoute,
        CastPermission::AlternateCostWithObjectCost { .. } => {
            CastPermissionDisposition::RequiresExternalHook("alternate_object_cost_payment")
        }
        CastPermission::Prototype { .. } => {
            CastPermissionDisposition::RequiresExternalHook("prototype_alt_characteristics_cast")
        }
        CastPermission::Mutate { .. } => {
            CastPermissionDisposition::RequiresExternalHook("mutate_merged_permanent_stack")
        }
        CastPermission::BeamMeUp { .. } => {
            CastPermissionDisposition::RequiresExternalHook("beam_me_up_exile_cast")
        }
        CastPermission::Harmonize { .. } => {
            CastPermissionDisposition::RequiresExternalHook("harmonize_graveyard_tap_discount")
        }
        CastPermission::Offering { .. } => {
            CastPermissionDisposition::RequiresExternalHook("offering_sacrifice_mv_discount")
        }
        CastPermission::Disturb { .. } => {
            CastPermissionDisposition::RequiresExternalHook("disturb_transformed_back_face_cast")
        }
        CastPermission::Impending { .. } => {
            CastPermissionDisposition::RequiresExternalHook("impending_time_counter_lifecycle")
        }
        CastPermission::EvokeHandExile { .. } => {
            CastPermissionDisposition::RequiresExternalHook("evoke_hand_exile_etb_sacrifice")
        }
        CastPermission::SourceOnceOwnTurn { .. } => {
            CastPermissionDisposition::RequiresExternalHook("source_once_own_turn_grant")
        }
        CastPermission::BattlefieldAltCostGrant { .. } => {
            CastPermissionDisposition::RequiresExternalHook("battlefield_alt_cost_grant")
        }
        CastPermission::ClassicFlashCleanup => {
            CastPermissionDisposition::RequiresExternalHook("classic_flash_cleanup_sacrifice")
        }
        CastPermission::ManaSurchargeFlash { .. } => {
            CastPermissionDisposition::RequiresExternalHook("mana_surcharge_flash_cost")
        }
        CastPermission::TapPermanentsFlash { .. } => {
            CastPermissionDisposition::RequiresExternalHook("tap_permanents_flash_cost")
        }
        CastPermission::CommanderTargetFlash => {
            CastPermissionDisposition::RequiresExternalHook("commander_target_flash_check")
        }
    }
}

fn card_has_supertype(definition: &CardDefinition, supertype: &str) -> bool {
    if supertype.eq_ignore_ascii_case("legendary") {
        definition.legendary
    } else if supertype.eq_ignore_ascii_case("basic") {
        definition.basic
    } else if supertype.eq_ignore_ascii_case("snow") {
        definition.snow
    } else if supertype.eq_ignore_ascii_case("world") {
        definition.world
    } else {
        false
    }
}

/// Evaluate whether a card definition satisfies a `TopOfLibraryFilter`,
/// including all `TopOfLibraryFilter::Filtered` fields (`types_all`,
/// `types_any`, `subtypes_all`, `subtypes_any`, `supertypes_all`,
/// `keywords_all`, `keywords_any`, `allow_lands`, `exclude_lands`, `historic`).
/// Fails closed if `filter.validate()` rejects the filter or if an unknown
/// supertype is requested.
#[allow(dead_code)]
pub(super) fn top_of_library_filter_matches_card(
    filter: &TopOfLibraryFilter,
    definition: &CardDefinition,
) -> bool {
    if filter.validate().is_err() {
        return false;
    }
    let is_land = definition.has_type(CardType::Land);
    match filter {
        TopOfLibraryFilter::Any => true,
        TopOfLibraryFilter::Lands => is_land,
        TopOfLibraryFilter::NoncreatureOrSpider =>
            crate::game::artifacts::cast_permissions::is_noncreature_or_spider_spell(
                &definition.card_types, &definition.subtypes, &definition.keywords,
            ),
        TopOfLibraryFilter::Nonland | TopOfLibraryFilter::Spell => !is_land,
        TopOfLibraryFilter::CardType { card_type } => definition.has_type(*card_type),
        TopOfLibraryFilter::Filtered {
            types_all,
            types_any,
            subtypes_all,
            subtypes_any,
            supertypes_all,
            keywords_all,
            keywords_any,
            allow_lands,
            exclude_lands,
            historic,
        } => {
            if is_land && (*exclude_lands || !*allow_lands) {
                return false;
            }
            if !types_all.iter().all(|ty| definition.has_type(*ty)) {
                return false;
            }
            if !types_any.is_empty() && !types_any.iter().any(|ty| definition.has_type(*ty)) {
                return false;
            }
            if !subtypes_all.iter().all(|req| {
                definition
                    .subtypes
                    .iter()
                    .any(|sub| sub.eq_ignore_ascii_case(req))
            }) {
                return false;
            }
            if !subtypes_any.is_empty()
                && !subtypes_any.iter().any(|req| {
                    definition
                        .subtypes
                        .iter()
                        .any(|sub| sub.eq_ignore_ascii_case(req))
                })
            {
                return false;
            }
            if !supertypes_all
                .iter()
                .all(|req| card_has_supertype(definition, req))
            {
                return false;
            }
            if !keywords_all
                .iter()
                .all(|kw| definition.keywords.contains(kw))
            {
                return false;
            }
            if !keywords_any.is_empty()
                && !keywords_any
                    .iter()
                    .any(|kw| definition.keywords.contains(kw))
            {
                return false;
            }
            if *historic {
                let is_historic = definition.legendary
                    || definition.has_type(CardType::Artifact)
                    || definition
                        .subtypes
                        .iter()
                        .any(|sub| sub.eq_ignore_ascii_case("saga"));
                if !is_historic {
                    return false;
                }
            }
            true
        }
    }
}

/// Gate `CastPermission::Flashback` route generation on `life_payment`.
/// When `life_payment == 0`, the existing mana-only flashback route is live.
/// When `life_payment > 0` (*Deep Analysis* cycle), requires schema v6,
/// payable life under CR 119.4, and a cast-commit hook in `game/actions.rs`
/// that deducts the life cost and seals its event into
/// `PaidCostReceipt.activation_price.life_payment`. Until that hook lands,
/// positive life-payment flashback routes stay fail-closed so life costs are
/// never dropped.
fn flashback_route_ready(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    life_payment: u32,
) -> Result<bool, Error> {
    if life_payment == 0 {
        return Ok(true);
    }
    if catalog.schema_version() < 6
        || life_payment > i32::MAX as u32
        || !crate::game::events::can_pay_life_with_catalog(state, catalog, actor, life_payment).map_err(Error::from)?
    {
        return Ok(false);
    }
    Ok(true)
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
                face: FaceState::Front,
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
                face: FaceState::Front,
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
                face: FaceState::Front,
            })
        }
        // Warped cards exiled face up may be cast from exile during the same turn.
        CastPermission::Warp { mana } if !card.face_down && hooks.warp_end_step_exile => {
            Some(CastPath {
                method: CastMethod::Warp,
                authority: OriginAuthority::AlternateCost,
                base: *mana,
                alternate_ability: None,
                face: FaceState::Front,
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
            face: FaceState::Front,
        }),
        CastPermission::Bestow { mana } if hooks.bestow_aura_layer => Some(CastPath {
            method: CastMethod::Bestow,
            authority: OriginAuthority::AlternateCost,
            base: *mana,
            alternate_ability: None,
            face: FaceState::Front,
        }),
        CastPermission::Warp { mana } if hooks.warp_end_step_exile => Some(CastPath {
            method: CastMethod::Warp,
            authority: OriginAuthority::AlternateCost,
            base: *mana,
            alternate_ability: None,
            face: FaceState::Front,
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

pub(super) fn validate_cleave_receipt(
    ability: &AbilityDefinition,
    paid: Option<&crate::game::artifacts::cost::PaidCostReceipt>,
    source: ObjectRef,
    actor: SeatId,
) -> Result<bool, Error> {
    let invalid = |detail| Error::new(ErrorCode::InvalidState, detail);
    let AbilityKind::CleavedSpell { mana } = ability.kind else {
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
            "Cleave cast receipt does not bind its actor and spell incarnation",
        ));
    }
    validate_alternate_colored_mana(&mana, ability, paid, "Cleave")?;
    Ok(true)
}

fn permanent_linked_exile_names(
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
) -> BTreeSet<String> {
    let mut names = BTreeSet::new();
    for link in state.all_exile_links() {
        if link.source != source || link.lifetime != ExileLinkLifetime::LinkedSourceEffect {
            continue;
        }
        let Ok(exiled) = state.object(link.subject) else {
            continue;
        };
        if exiled.zone != Zone::Exile || exiled.face_down {
            continue;
        }
        if let Some(def) = catalog.card(&exiled.definition)
            && !def.name.trim().is_empty()
        {
            names.insert(def.name.clone());
        }
    }
    names
}

fn primary_face_ref(definition: &CardDefinition) -> CardFaceRef<'_> {
    CardFaceRef {
        name: &definition.name,
        card_types: &definition.card_types,
        legendary: definition.legendary,
        basic: definition.basic,
        snow: definition.snow,
        world: definition.world,
        subtypes: &definition.subtypes,
        power: definition.power,
        toughness: definition.toughness,
        keywords: &definition.keywords,
        colors: &definition.colors,
        mana_cost: definition.mana_cost,
        aura_enchant: definition.aura_enchant.as_ref(),
        saga_final_chapter: definition.saga_final_chapter,
        abilities: &definition.abilities,
    }
}

fn secondary_face_ref(definition: &CardDefinition) -> Option<CardFaceRef<'_>> {
    definition.secondary_face.as_ref().map(|face| CardFaceRef {
        name: &face.name,
        card_types: &face.card_types,
        legendary: face.legendary,
        basic: face.basic,
        snow: face.snow,
        world: face.world,
        subtypes: &face.subtypes,
        power: face.power,
        toughness: face.toughness,
        keywords: &face.keywords,
        colors: &face.colors,
        mana_cost: face.mana_cost,
        aura_enchant: face.aura_enchant.as_ref(),
        saga_final_chapter: face.saga_final_chapter,
        abilities: &face.abilities,
    })
}

fn castable_faces(definition: &CardDefinition) -> Vec<(FaceState, CardFaceRef<'_>)> {
    let mut faces = vec![(FaceState::Front, primary_face_ref(definition))];
    if matches!(
        definition.layout,
        CardLayout::ModalDfc | CardLayout::Split | CardLayout::Adventure
    ) && let Some(secondary) = secondary_face_ref(definition)
        && secondary.mana_cost.is_some()
    {
        faces.push((FaceState::Back, secondary));
    }
    faces
}

fn mana_cost_value(cost: Option<ManaCost>) -> u32 {
    cost.map_or(0, |cost| {
        u32::from(cost.generic) + cost.colored.into_iter().map(u32::from).sum::<u32>()
    })
}

fn spell_query_enchant_spec(face: CardFaceRef<'_>) -> Option<String> {
    use crate::game::artifacts::attachment::PlayerEnchant;

    let aura = face.aura_enchant?;
    match (&aura.predicate, aura.player) {
        (None, Some(PlayerEnchant::Any)) => Some("player".to_owned()),
        (None, Some(PlayerEnchant::Opponent)) => Some("opponent".to_owned()),
        (Some(predicate), None) => {
            if predicate.subtypes_any.len() == 1 && predicate.types_all.len() <= 1 {
                Some(predicate.subtypes_any[0].clone())
            } else if predicate.types_all.len() == 1 && predicate.subtypes_any.is_empty() {
                let name = match predicate.types_all[0] {
                    CardType::Land => "land",
                    CardType::Creature => "creature",
                    CardType::Artifact => "artifact",
                    CardType::Enchantment => "enchantment",
                    CardType::Instant => "instant",
                    CardType::Sorcery => "sorcery",
                    CardType::Planeswalker => "planeswalker",
                    CardType::Battle => "battle",
                    CardType::Kindred => "kindred",
                };
                Some(name.to_owned())
            } else {
                None
            }
        }
        _ => None,
    }
}

fn build_spell_query_view(
    card: &Card,
    definition: &CardDefinition,
    face_state: FaceState,
    face: CardFaceRef<'_>,
    is_live_foretold: bool,
) -> SpellQueryView {
    // Foretold cards sit face down in exile, but CR 702.143a casts them with printed facts.
    let face_down = card.face_down && !is_live_foretold;
    let mana_value_per_x = if face_down {
        0
    } else {
        face.spell_ability()
            .and_then(|ab| ab.costs.as_ref())
            .map_or(0, |cost| u32::from(cost.x_units))
    };
    let base_mana_value = if face_down {
        0
    } else {
        match definition.layout {
            CardLayout::Transform | CardLayout::Flip => mana_cost_value(definition.mana_cost),
            CardLayout::ModalDfc | CardLayout::Split => mana_cost_value(face.mana_cost),
            CardLayout::Adventure => {
                if face_state == FaceState::Back {
                    mana_cost_value(face.mana_cost)
                } else {
                    mana_cost_value(definition.mana_cost)
                }
            }
            CardLayout::Single | CardLayout::Prepare => printed_mana_value(definition),
        }
    };
    SpellQueryView {
        printed_name: definition.name.clone(),
        announced_face_name: (face_state == FaceState::Back).then(|| face.name.to_owned()),
        face_down,
        types: face.card_types.iter().copied().collect(),
        subtypes: face.subtypes.iter().cloned().collect(),
        colors: face.colors.iter().copied().collect(),
        legendary: face.legendary,
        origin_zone: card.zone,
        base_mana_value,
        mana_value_per_x,
        enchant_spec: if face_down {
            None
        } else {
            spell_query_enchant_spec(face)
        },
        effective_power: if face_down { None } else { face.power },
        alternate_rules_names: BTreeSet::new(),
    }
}

fn collect_active_cast_static_rules(
    state: &State,
    catalog: &Catalog,
    context: PriorityContext,
    actor: SeatId,
) -> Option<CastRuleWorld> {
    let mut rules: Vec<StaticCastRule> = Vec::new();
    let mut needs_land_counts = false;
    let mut frame: Option<CharacteristicRead<'_>> = None;

    for perm in state.battlefield() {
        if perm.phased_out
            || perm.face_down
            || !state
                .player(perm.controller)
                .is_ok_and(|player| player.in_game)
        {
            continue;
        }
        let Some(def) = catalog.card(&perm.definition) else {
            continue;
        };
        let mut specs = def.cast_static_rules().peekable();
        if specs.peek().is_none() {
            continue;
        }
        let source = perm.reference();
        let source_attached_player = match perm.attached_to {
            Some(AttachmentTarget::Player(seat)) => Some(seat),
            _ => None,
        };
        let mut cached_attached_creature: Option<bool> = None;
        let mut cached_linked_exile: Option<BTreeSet<String>> = None;

        for spec in specs {
            let source_attached_creature = if spec.player_restriction
                == Some(StaticPlayerRestrictionKind::SourceAttachedCreatureAllPlayers)
            {
                *cached_attached_creature.get_or_insert_with(|| match perm.attached_to {
                    Some(AttachmentTarget::Object(target)) => {
                        let reader =
                            frame.get_or_insert_with(|| CharacteristicRead::new(state, catalog));
                        reader
                            .current(target)
                            .ok()
                            .flatten()
                            .is_some_and(|facts| facts.has_type(CardType::Creature))
                    }
                    _ => false,
                })
            } else {
                false
            };
            // `StaticCastRuleSpec` has no explicit linked-exile flag; only attach
            // `LinkedSourceEffect` exile names on plain `Always` cast prohibitions.
            let linked_exile_names = if spec.kind == StaticCastRuleKind::CastProhibition
                && spec.condition == StaticCastCondition::Always
                && spec.origin_zones.is_empty()
                && !spec.chosen_name
                && spec.player_restriction.is_none()
            {
                cached_linked_exile
                    .get_or_insert_with(|| permanent_linked_exile_names(state, catalog, source))
                    .clone()
            } else {
                BTreeSet::new()
            };
            if spec.condition == StaticCastCondition::CasterLandManaValueLimit {
                needs_land_counts = true;
            }
            // Note: `Card` does not yet store a chosen card name, so `source_chosen_name` stays empty.
            rules.push(spec.bind(
                source,
                perm.controller,
                perm.tapped,
                String::new(),
                source_attached_player,
                source_attached_creature,
                linked_exile_names,
            ));
        }
    }

    if rules.is_empty() {
        return None;
    }

    let active_seats: BTreeSet<SeatId> = state
        .players()
        .iter()
        .filter(|player| player.in_game)
        .map(|player| player.id)
        .collect();
    let mut sorcery_timing_seats = BTreeSet::new();
    if context.sorcery_timing() && active_seats.contains(&actor) {
        sorcery_timing_seats.insert(actor);
    }

    let intrinsic_split_second_active = stack(state).iter().any(|entry| {
        entry.object.kind == StackKind::Spell
            && catalog
                .card(&entry.object.program.card)
                .is_some_and(|card| card.keywords.contains(&Keyword::SplitSecond))
    });

    let mut spell_cast_history = Vec::new();
    let mut attacked_players_this_turn = BTreeSet::new();
    for kind in current_turn_events(state) {
        match kind {
            EventKind::SpellCast {
                seat,
                source,
                facts,
                announced_x,
                ..
            } => {
                let types = if let Some(f) = facts {
                    f.types.iter().copied().collect()
                } else if let Ok(obj) = state.object(*source)
                    && let Some(def) = catalog.card(&obj.definition)
                {
                    def.card_types.iter().copied().collect()
                } else {
                    BTreeSet::new()
                };
                let mana_value = facts
                    .as_ref()
                    .and_then(|f| f.mana_value)
                    .or_else(|| {
                        let obj = state.object(*source).ok()?;
                        let def = catalog.card(&obj.definition)?;
                        let base = printed_mana_value(def);
                        let per_x = def
                            .spell_ability()
                            .and_then(|ab| ab.costs.as_ref())
                            .map_or(0, |cost| u32::from(cost.x_units));
                        Some(base.saturating_add(per_x.saturating_mul(announced_x.unwrap_or(0))))
                    })
                    .unwrap_or(0);
                spell_cast_history.push(SpellCastHistoryEvent {
                    actor: *seat,
                    object: *source,
                    types,
                    mana_value,
                });
            }
            EventKind::Combat(CombatEvent::AttackersDeclared {
                player, attackers, ..
            }) if !attackers.is_empty() => {
                attacked_players_this_turn.insert(*player);
            }
            _ => {}
        }
    }
    spell_cast_history.reverse();

    let mut land_counts: BTreeMap<SeatId, u32> = BTreeMap::new();
    if needs_land_counts {
        for &seat in &active_seats {
            land_counts.insert(seat, 0);
        }
        let reader = frame.get_or_insert_with(|| CharacteristicRead::new(state, catalog));
        for perm in state.battlefield() {
            if perm.phased_out || !active_seats.contains(&perm.controller) {
                continue;
            }
            if reader
                .current(perm.reference())
                .ok()
                .flatten()
                .is_some_and(|facts| facts.has_type(CardType::Land))
                && let Some(count) = land_counts.get_mut(&perm.controller)
            {
                *count = count.saturating_add(1);
            }
        }
    }

    Some(CastRuleWorld {
        rules,
        active_seats,
        active_player: active_player(state),
        step: turn(state).step,
        intrinsic_split_second_active,
        spell_cast_history,
        attacked_players_this_turn,
        sorcery_timing_seats,
        land_counts,
    })
}

fn exile_price_permits(price: PermittedPlayPrice, method: CastMethod) -> bool {
    match price {
        PermittedPlayPrice::WithoutBaseManaCostOnly => method == CastMethod::WithoutManaCost,
        PermittedPlayPrice::PrintedPlusGenericTax { .. }
        | PermittedPlayPrice::PrintedAnyColor
        | PermittedPlayPrice::Printed => {
            matches!(method, CastMethod::Printed | CastMethod::Cleave | CastMethod::Overload)
        }
        PermittedPlayPrice::PrintedOrWithoutBaseManaCost => matches!(
            method, CastMethod::Printed | CastMethod::Cleave | CastMethod::Overload | CastMethod::WithoutManaCost
        ),
    }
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
    let is_own_top_library = card.zone == Zone::Library
        && card.owner == player.id
        && !card.face_down
        && state.top_of_library(player.id) == Some(card.reference());
    if card.physical.is_none()
        || (card.face_down && !is_live_foretold)
        || (!matches!(
            card.zone,
            Zone::Hand | Zone::Command | Zone::Graveyard | Zone::Exile
        ) && !is_own_top_library)
    {
        return Ok(Vec::new());
    }

    let static_rule_world = collect_active_cast_static_rules(state, catalog, context, player.id);
    let mut paths = Vec::new();
    for (face_state, face) in castable_faces(definition) {
        if face.has_type(CardType::Land) {
            continue;
        }
        let permissions = || {
            face.abilities
                .iter()
                .filter_map(|ability| match &ability.kind {
                    AbilityKind::CastPermission { permission } => Some(permission),
                    _ => None,
                })
        };
        if permissions().any(|permission| {
            matches!(permission, CastPermission::RestrictedWindow { window }
                if !restricted_window_permits(state, catalog, player.id, window))
        }) {
            continue;
        }
        let static_spell_view = static_rule_world
            .as_ref()
            .map(|_| build_spell_query_view(card, definition, face_state, face, is_live_foretold));
        if state.casting_locked_for_face(player.id, face.has_type(CardType::Creature)) {
            continue;
        }
        if let (Some(world), Some(spell_view)) = (&static_rule_world, &static_spell_view) {
            let x_unannounced = spell_view.mana_value_per_x > 0;
            if cast_prohibition(world, player.id, spell_view, None, x_unannounced).is_some() {
                continue;
            }
        }
        let mut allow_ordinary_timing = true;
        if state.config().strict_timing
            && !context.sorcery_timing()
            && !face.has_type(CardType::Instant)
        {
            let mut grants_flash = false;
            for permission in permissions() {
                if permission.grants_flash_timing() {
                    grants_flash = true;
                    break;
                }
                if let CastPermission::FlashIf { condition } = permission
                    && cast_condition_holds(state, catalog, player.id, card.reference(), condition)?
                {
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
            if !grants_flash
                && let (Some(world), Some(spell_view)) = (&static_rule_world, &static_spell_view)
            {
                grants_flash = cast_timing_query(world, player.id, spell_view);
            }
            if !grants_flash {
                grants_flash = face.has_type(CardType::Creature)
                    && crate::game::layers::owned_creature_flash(state, catalog, card)?;
            }
            if !grants_flash {
                grants_flash = state.temporary_cast_timing_allows_spell(player.id, definition);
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
        let resolution_graveyard_grant = (card.zone == Zone::Graveyard && !card.face_down)
            .then(|| state.resolution_graveyard_cast(player.id, card.reference()))
            .flatten();
        let resolution_free_grant =
            (matches!(card.zone, Zone::Hand | Zone::Command) && !card.face_down)
                .then(|| state.resolution_free_cast(player.id, card.reference()))
                .flatten();
        if !allow_ordinary_timing
            && !can_cast_madness_now
            && !can_cast_rebound_now
            && !resolution_graveyard_grant.is_some_and(|grant| !grant.obey_timing_rules)
            && resolution_free_grant.is_none()
        {
            continue;
        }

        let printed = |authority| printed_cast_path_for_face(face.mana_cost, authority, face_state);
        let face_start = paths.len();
        if card.owner == player.id
            && (allow_ordinary_timing || can_cast_madness_now || can_cast_rebound_now)
        {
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
                                    catalog,
                                    player.id,
                                    &AlternativeCastCondition::OpponentLostLife,
                                )? =>
                            {
                                paths.push(CastPath {
                                    method: CastMethod::Spectacle,
                                    authority: OriginAuthority::AlternateCost,
                                    base: *mana,
                                    alternate_ability: None,
                                    face: face_state,
                                });
                            }
                            CastPermission::AlternateCostWithObjectCost { mana, .. }
                                if catalog.schema_version() >= 6
                                    && rule.web_slinging_term().is_some()
                                    && definition.secondary_face.is_none()
                                    && definition.has_type(CardType::Creature)
                                    && definition.spell_ability().is_some_and(|s| s.costs.is_none())
                                    && permissions().filter(|p| p.web_slinging_term().is_some()).count() == 1 =>
                            {
                                paths.push(CastPath {
                                    method: CastMethod::WebSlinging,
                                    authority: OriginAuthority::AlternateCost,
                                    base: *mana,
                                    alternate_ability: None,
                                    face: face_state,
                                });
                            }
                            CastPermission::AlternativeFixedMana { mana, condition }
                                if alternative_condition_permits(
                                    state, catalog, player.id, condition,
                                )? =>
                            {
                                paths.push(CastPath {
                                    method: CastMethod::AlternativeFixedMana,
                                    authority: OriginAuthority::AlternateCost,
                                    base: *mana,
                                    alternate_ability: None,
                                    face: face_state,
                                });
                            }
                            other => {
                                if let Some(mut path) =
                                    alternate_hand_path_ready(card, player.id, other, hooks)
                                {
                                    path.face = face_state;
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
                            CastPermission::GraveyardIf { .. }
                            | CastPermission::GraveyardAfterDifferentNameDeath
                                if catalog.schema_version() >= 6
                                    && allow_ordinary_timing
                                    && card.zone == Zone::Graveyard
                                    && !card.face_down
                                    && face_state == FaceState::Front =>
                            {
                                let permitted = match rule {
                                    CastPermission::GraveyardIf { condition } => cast_condition_holds(
                                        state, catalog, player.id, card.reference(), condition,
                                    )?,
                                    _ => differently_named_creature_died(state, &definition.name),
                                };
                                if permitted && let Some(path) = printed(OriginAuthority::PrintedPublicZone) {
                                    paths.push(path);
                                }
                            }
                            CastPermission::GraveyardDiscard { .. }
                                if catalog.schema_version() >= 6
                                    && card.zone == Zone::Graveyard
                                    && definition.secondary_face.is_none()
                                    && definition.spell_ability().is_some_and(|s| s.costs.is_none())
                                    && permissions().filter(|p| matches!(p, CastPermission::GraveyardDiscard { .. })).count() == 1 =>
                            {
                                if let Some(mut path) = printed(OriginAuthority::PrintedPublicZone) {
                                    path.method = CastMethod::GraveyardDiscard;
                                    paths.push(path);
                                }
                            }
                            CastPermission::Flashback { mana, life_payment }
                                if !card.face_down
                                    && card.zone == Zone::Graveyard
                                    && flashback_route_ready(
                                        state,
                                        catalog,
                                        player.id,
                                        *life_payment,
                                    )? =>
                            {
                                paths.push(CastPath {
                                    method: CastMethod::Flashback,
                                    authority: OriginAuthority::Flashback,
                                    base: *mana,
                                    alternate_ability: None,
                                    face: face_state,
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
                                        face: face_state,
                                    });
                                }
                            }
                            other if card.zone == Zone::Exile => {
                                if let Some(mut path) = alternate_exile_path_ready(
                                    context, card, player.id, other, hooks,
                                ) && (allow_ordinary_timing || path.method == CastMethod::Madness)
                                {
                                    path.face = face_state;
                                    paths.push(path);
                                }
                            }
                            _ => {}
                        }
                    }
                }
                Zone::Library if allow_ordinary_timing && is_own_top_library => {
                    if crate::game::effects::action_permission_rules::has_battlefield_top_library_spell_permission(
                        state, catalog, player.id, face,
                    )? && let Some(path) = printed(OriginAuthority::PrintedPublicZone)
                    {
                        paths.push(path);
                    }
                    if state.has_library_top_life_play_turn(player.id) {
                        let life_cost = printed_mana_value(definition);
                        if crate::game::events::can_pay_life_with_catalog(
                            state, catalog, player.id, life_cost,
                        )
                        .map_err(Error::from)?
                        {
                            paths.push(CastPath {
                                method: CastMethod::WithoutManaCost,
                                authority: OriginAuthority::PrintedPublicZone,
                                base: ManaCost {
                                    generic: 0,
                                    colored: [0; 6],
                                },
                                alternate_ability: None,
                                face: face_state,
                            });
                        }
                    }
                }
                _ => {}
            }
        }

        // A grant adds an origin, never a price waiver or timing exception.
        // Keep the one-use and exact resolution grants available independently.
        if allow_ordinary_timing && catalog.schema_version() >= 6 && card.zone == Zone::Graveyard
            && state.can_play_from_graveyard_this_turn(player.id, card.reference(), definition)
            && !paths[face_start..].iter().any(|path| path.method == CastMethod::Printed
                && path.authority == OriginAuthority::PrintedPublicZone)
            && let Some(path) = printed(OriginAuthority::PrintedPublicZone)
        {
            paths.push(path);
        }

        if allow_ordinary_timing
            && card.zone == Zone::Graveyard
            && card.owner == player.id
            && !card.face_down
            && face.has_type(CardType::Creature)
            && state.has_one_owned_graveyard_creature_cast(player.id)
            && let Some(path) = printed(OriginAuthority::GrantedGraveyard)
        {
            paths.push(path);
        }

        if allow_ordinary_timing
            && card.zone == Zone::Exile
            && !card.face_down
            && face.has_type(CardType::Creature)
            && state
                .linked_exile_creature_cast_source(player.id, card.reference())
                .is_some()
            && let Some(path) = printed(OriginAuthority::PrintedPublicZone)
        {
            paths.push(path);
        }

        if (allow_ordinary_timing || can_cast_rebound_now)
            && card.zone == Zone::Exile
            && !card.face_down
        {
            if let Some(grant) = state.play_permission(player.id, card.reference()) {
                let authority = OriginAuthority::GrantedExile(grant.id);
                if !can_cast_rebound_now
                    && exile_price_permits(grant.price, CastMethod::Printed)
                    && let Some(path) = printed(authority)
                {
                    // Permission tax is an increase on the chosen base, including
                    // an alternate base. Apply it in the shared quote calculation.
                    paths.push(path);
                }
                if exile_price_permits(grant.price, CastMethod::WithoutManaCost) {
                    paths.push(CastPath {
                        method: CastMethod::WithoutManaCost,
                        authority,
                        base: ManaCost {
                            generic: 0,
                            colored: [0; 6],
                        },
                        alternate_ability: None,
                        face: face_state,
                    });
                }
            }
        }

        if let Some(gy_grant) = resolution_graveyard_grant {
            if gy_grant.without_mana_cost {
                paths.push(CastPath {
                    method: CastMethod::WithoutManaCost,
                    authority: OriginAuthority::GrantedGraveyard,
                    base: ManaCost {
                        generic: 0,
                        colored: [0; 6],
                    },
                    alternate_ability: None,
                    face: face_state,
                });
            } else if let Some(path) = printed(OriginAuthority::GrantedGraveyard) {
                paths.push(path);
            }
        }

        // A price waiver alone cannot authorize casting from another zone.
        let commander = (card.zone == Zone::Command)
            .then_some(card.commander)
            .flatten();
        let free_authority = if resolution_free_grant.is_some() {
            Some(OriginAuthority::ResolutionFreeCast(commander))
        } else if allow_ordinary_timing
            && card.owner == player.id
            && (card.zone == Zone::Hand || commander.is_some())
            && !card.face_down
            && state.has_live_next_spell_free_grants(player.id)
            && crate::game::layers::casting_characteristics(
                state,
                catalog,
                crate::game::layers::CastingSubject {
                    source: card.reference(),
                    actor: player.id,
                    origin: card.zone,
                },
            )
            .ok()
            .is_some_and(|facts| state.has_next_spell_free_cast(player.id, &facts))
        {
            Some(OriginAuthority::GrantedFreeCast(commander))
        } else {
            None
        };
        if let Some(authority) = free_authority {
            paths.push(CastPath {
                method: CastMethod::WithoutManaCost,
                authority,
                base: ManaCost {
                    generic: 0,
                    colored: [0; 6],
                },
                alternate_ability: None,
                face: face_state,
            });
        }

        if allow_ordinary_timing && card.zone != Zone::Library {
            if let Some((base, ability)) =
                face.abilities
                    .iter()
                    .find_map(|program| match program.kind {
                        AbilityKind::OverloadedSpell { mana } => {
                            Some((mana, program.id.as_str()))
                        }
                        _ => None,
                    })
            {
                let alternates: Vec<_> = paths[face_start..]
                    .iter()
                    .filter(|path| path.method == CastMethod::Printed)
                    .map(|path| CastPath {
                        method: CastMethod::Overload,
                        authority: path.authority,
                        base,
                        alternate_ability: Some(ability),
                        face: face_state,
                    })
                    .collect();
                paths.extend(alternates);
            }
            if let Some((base, ability)) =
                face.abilities
                    .iter()
                    .find_map(|program| match program.kind {
                        AbilityKind::CleavedSpell { mana } => Some((mana, program.id.as_str())),
                        _ => None,
                    })
            {
                let alternates: Vec<_> = paths[face_start..]
                    .iter()
                    .filter(|path| path.method == CastMethod::Printed)
                    .map(|path| CastPath {
                        method: CastMethod::Cleave,
                        authority: path.authority,
                        base,
                        alternate_ability: Some(ability),
                        face: face_state,
                    })
                    .collect();
                paths.extend(alternates);
            }
        }
    }
    Ok(paths)
}

#[cfg(test)]
fn printed_cast_path(
    mana_cost: Option<ManaCost>,
    authority: OriginAuthority,
) -> Option<CastPath<'static>> {
    printed_cast_path_for_face(mana_cost, authority, FaceState::Front)
}

fn printed_cast_path_for_face(
    mana_cost: Option<ManaCost>,
    authority: OriginAuthority,
    face: FaceState,
) -> Option<CastPath<'static>> {
    mana_cost.map(|base| CastPath {
        method: CastMethod::Printed,
        authority,
        base,
        alternate_ability: None,
        face,
    })
}

fn opponent_life_lost_this_turn(state: &State, actor: SeatId) -> u32 {
    current_turn_events(state).fold(0u32, |total, kind| {
        let (seat, loss) = match kind {
            EventKind::LifeLost { seat, amount, .. }
            | EventKind::EntryLifePaid { seat, amount }
            | EventKind::ActivationLifePaid { seat, amount, .. }
                if *amount > 0 =>
            {
                (*seat, *amount)
            }
            EventKind::LifeChanged { seat, delta } if *delta < 0 => (*seat, delta.unsigned_abs()),
            _ => return total,
        };
        if seat != actor && state.player(seat).is_ok_and(|player| player.in_game) {
            total.saturating_add(loss)
        } else {
            total
        }
    })
}

fn any_creature_died_this_turn(state: &State) -> bool {
    current_turn_events(state).any(|kind| {
        matches!(
            kind,
            EventKind::ZoneChanged {
                origin: Zone::Battlefield,
                destination: Zone::Graveyard,
                details: Some(details),
                ..
            } if details
                .before
                .as_ref()
                .is_some_and(|facts| facts.has_type(CardType::Creature))
        )
    })
}

fn controller_spell_casts_this_turn(
    state: &State,
    actor: SeatId,
    color: Option<ManaColor>,
) -> usize {
    current_turn_events(state)
        .filter(|kind| match kind {
            EventKind::SpellCast { seat, facts, .. } if *seat == actor => match color {
                None => true,
                Some(req) => facts.as_ref().is_some_and(|f| f.colors.contains(&req)),
            },
            _ => false,
        })
        .count()
}

fn controller_battlefield_count<F>(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    mut matches_facts: F,
) -> usize
where
    F: FnMut(&crate::game::layers::CharacteristicFacts) -> bool,
{
    let frame = CharacteristicRead::new(state, catalog);
    let mut count = 0usize;
    for card in state.battlefield() {
        if card.zone != Zone::Battlefield || card.phased_out || card.controller != actor {
            continue;
        }
        if let Ok(Some(facts)) = frame.current(card.reference())
            && facts.controller == actor
            && matches_facts(&facts)
        {
            count = count.saturating_add(1);
        }
    }
    count
}

pub(crate) fn restricted_window_permits(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    window: &CastRestriction,
) -> bool {
    let Ok(actor_player) = state.player(actor) else {
        return false;
    };
    if !actor_player.in_game {
        return false;
    }
    let active = active_player(state);
    let opponent = active != actor && state.player(active).is_ok_and(|player| player.in_game);
    let step = turn(state).step;
    match window {
        CastRestriction::DeclareAttackers { require_attacked } => {
            step == Step::DeclareAttackers
                && crate::game::combat::declared_attacked_players(state)
                    .is_some_and(|seats| !*require_attacked || seats.contains(&actor))
        }
        CastRestriction::OpponentTurn => opponent,
        CastRestriction::DuringOpponentUpkeep => opponent && step == Step::Upkeep,
        CastRestriction::AfterOpponentUpkeep => opponent && upkeep_completed(state) == Some(true),
        CastRestriction::ControllerTurn => active == actor,
        CastRestriction::CombatWindow { turn: window_turn } => {
            step.is_combat()
                && match window_turn {
                    CombatWindowTurn::Any => true,
                    CombatWindowTurn::Controller => active == actor,
                    CombatWindowTurn::Opponent => opponent,
                }
        }
        CastRestriction::CombatBeforeBlockers => {
            matches!(step, Step::BeginningCombat | Step::DeclareAttackers)
        }
        CastRestriction::CombatAfterBlockers => {
            matches!(
                step,
                Step::DeclareBlockers | Step::CombatDamage | Step::EndCombat
            )
        }
        CastRestriction::DeclareBlockersStep => step == Step::DeclareBlockers,
        CastRestriction::FirstCombatBeforeAttackers => {
            step.phase_index() <= Step::BeginningCombat.phase_index()
                && !current_turn_events(state).any(|kind| {
                    matches!(
                        kind,
                        EventKind::Combat(CombatEvent::AttackersDeclared { .. })
                    )
                })
        }
        CastRestriction::AnyCreatureDiedThisTurn => any_creature_died_this_turn(state),
        CastRestriction::ControllerSpellCastThisTurn { color, amount } => {
            controller_spell_casts_this_turn(state, actor, *color) >= usize::from(*amount)
        }
        CastRestriction::OpponentLostLifeThisTurn { amount } => {
            opponent_life_lost_this_turn(state, actor) >= *amount
        }
        CastRestriction::ExcludeFirstOwnTurns { max_excluded } => {
            actor_player.turns_begun > u64::from(*max_excluded)
        }
        CastRestriction::ControllerControlsBattlefieldSubtype { subtype, amount } => {
            controller_battlefield_count(state, catalog, actor, |facts| {
                facts
                    .subtypes
                    .iter()
                    .any(|s| s.eq_ignore_ascii_case(subtype))
            }) >= usize::from(*amount)
        }
        CastRestriction::ControllerControlsBattlefieldSnowLand { amount } => {
            controller_battlefield_count(state, catalog, actor, |facts| {
                facts.snow && facts.has_type(CardType::Land)
            }) >= usize::from(*amount)
        }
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
        let priced = crate::game::artifacts::cast_permissions::priced_spell(
            printed, ability, receipt.declaration.cast_method,
        )?;
        receipt.validate_for(priced.costs.as_ref())?;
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
        || (method == CastMethod::Cleave)
            != matches!(ability.kind, AbilityKind::CleavedSpell { .. })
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
            || !exile_price_permits(grant.permission.price(), method)
        {
            return Err(invalid(
                "Stack spell differs from the consumed play permission",
            ));
        }
        // A play permission establishes the zone of origin, not payment.
        // Use exactly the same alternate-price checks as hand-origin casts.
        match method {
            CastMethod::Cleave => {
                if !validate_cleave_receipt(ability, paid, source, actor)? {
                    return Err(invalid("Granted cleave lacks its alternate program"));
                }
            }
            CastMethod::Overload => {
                if !validate_overload_receipt(ability, paid, source, actor)? {
                    return Err(invalid("Granted overload lacks its alternate program"));
                }
            }
            _ => {}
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
        (CastMethod::GraveyardDiscard, Zone::Graveyard) if catalog.schema_version() >= 6 => {
            let paid = paid.ok_or_else(|| invalid("Missing graveyard discard receipt"))?;
            let mana = printed.mana_cost.ok_or_else(|| invalid("Missing printed mana cost"))?;
            validate_alternate_colored_mana(&mana, ability, paid, "Graveyard discard")?;
            let mut seen = BTreeSet::new();
            for choice in &paid.objects {
                let receipt = crate::game::events::paid_selected_departure(
                    state, choice.object, choice.departure_event, actor, &ability.id,
                    choice.slot, choice.occurrence,
                    crate::game::events::PaidDepartureKind::Discard,
                ).map_err(|_| invalid("Graveyard discard lacks a paid hand departure"))?;
                if choice.tap_paid || choice.object.id == source.id || !seen.insert(choice.object.id)
                    || entry.action_announcement.is_none_or(|event| choice.departure_event >= event)
                    || receipt.before.origin != Zone::Hand || receipt.before.owner != actor
                    || receipt.before.physical.is_none()
                {
                    return Err(invalid("Invalid graveyard discard payment"));
                }
            }
            card.owner == actor && paid.payer == actor && paid.ability == ability.id
                && paid.declaration.play_permission.is_none()
                && paid.announced_source.id == source.id
                && paid.announced_source.incarnation.checked_add(1) == Some(source.incarnation)
        }
        (CastMethod::Flashback, Zone::Graveyard) => {
            if let Some(permission) =
                find_permission(|p| matches!(p, CastPermission::Flashback { .. }))
            {
                let life_payment = permission.flashback_life_payment();
                if life_payment > 0 {
                    if !validate_alternate_permission_receipt(
                        printed, method, ability, paid, source, actor,
                    )? {
                        false
                    } else {
                        validate_flashback_life_payment_event(
                            state,
                            catalog,
                            entry.action_announcement,
                            ability,
                            paid,
                            actor,
                            life_payment,
                        )?;
                        true
                    }
                } else if paid.is_some() {
                    if paid.is_some_and(|p| p.activation_price.is_some())
                        && !ability
                            .costs
                            .as_ref()
                            .is_some_and(crate::game::artifacts::cost::CostSpec::has_announced_x_life)
                    {
                        false
                    } else {
                        validate_alternate_permission_receipt(
                            printed, method, ability, paid, source, actor,
                        )?
                    }
                } else {
                    true
                }
            } else {
                false
            }
        }
        (CastMethod::Escape, Zone::Graveyard) => {
            validate_escape_cast_receipt(state, catalog, printed, entry, ability, paid, source, actor)?
        }
        (CastMethod::WebSlinging, Zone::Hand) if catalog.schema_version() >= 6 => {
            let paid = paid.ok_or_else(|| invalid("Missing Web-slinging payment"))?;
            let [choice] = paid.objects.as_slice() else {
                return Err(invalid("Web-slinging requires one paid return"));
            };
            let departure = crate::game::events::paid_selected_departure(
                state, choice.object, choice.departure_event, actor, &ability.id,
                choice.slot, choice.occurrence,
                crate::game::events::PaidDepartureKind::ReturnToOwnerHand,
            ).map_err(|_| invalid("Web-slinging lacks its paid return event"))?;
            !choice.tap_paid
                && card.owner == actor
                && choice.object.id != source.id
                && entry.action_announcement.is_some_and(|event| choice.departure_event < event)
                && departure.before.origin == Zone::Battlefield
                && departure.before.controller == actor
                && departure.destination == Zone::Hand
                && departure.facts.tapped_before_return == Some(true)
                && departure.effective().is_some_and(|facts| {
                    facts.reference == choice.object && facts.has_type(CardType::Creature)
                })
                && validate_alternate_permission_receipt(
                    printed, method, ability, Some(paid), source, actor,
                )?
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
        (CastMethod::Cleave, Zone::Hand) => {
            validate_cleave_receipt(ability, paid, source, actor)?
        }
        (CastMethod::Cleave, Zone::Command) => {
            card.commander.is_some() && validate_cleave_receipt(ability, paid, source, actor)?
        }
        (CastMethod::Cleave, Zone::Graveyard | Zone::Exile) => {
            printed.abilities.iter().any(|def| {
                matches!(
                    &def.kind,
                    AbilityKind::CastPermission {
                        permission: CastPermission::PrintedPublicZones { zones }
                    } if zones.contains(&origin)
                )
            }) && validate_cleave_receipt(ability, paid, source, actor)?
        }
        (CastMethod::Madness | CastMethod::Foretell | CastMethod::Plot | CastMethod::Warp, Zone::Exile) => {
            validate_alternate_permission_receipt(printed, method, ability, paid, source, actor)?
        }
        // Evoke, Bestow, and hand-origin Warp remain fail-closed until their
        // external ETB-sacrifice / Aura-layer / end-step-exile hooks are wired.
        (m, _) if m.is_printed_permission_method() || m == CastMethod::WithoutManaCost => false,
        (_, Zone::Hand) => true,
        (_, Zone::Command) => card.commander.is_some(),
        // Conditions authorize announcement. Once the spell is cast, another
        // player may remove the qualifying permanent or graveyard cards.
        (CastMethod::Printed, Zone::Graveyard)
            if catalog.schema_version() >= 6 && find_permission(|p| matches!(
                p, CastPermission::GraveyardIf { .. } | CastPermission::GraveyardAfterDifferentNameDeath
            )).is_some() =>
        {
            paid.is_some_and(|receipt| {
                receipt.payer == actor && receipt.ability == ability.id
                    && receipt.announced_source.id == source.id
                    && receipt.announced_source.incarnation.checked_add(1) == Some(source.incarnation)
                    && entry.action_announcement.is_some_and(|id|
                        crate::game::events::event_at(state, id).is_some_and(|row| matches!(
                            &row.kind, EventKind::SpellCast {
                                origin: Zone::Graveyard, seat, source: announced, spent, ..
                            } if *seat == actor && *announced == source && *spent == receipt.mana_spent
                        )))
            })
        }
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
        (_, Zone::Library) => {
            catalog.schema_version() >= 6
                && method == CastMethod::Printed
                && entry.action_announcement.is_some_and(|event_id| {
                    crate::game::events::event_at(state, event_id).is_some_and(|event| {
                        matches!(
                            &event.kind,
                            EventKind::SpellCast {
                                seat,
                                source: announced,
                                origin: Zone::Library,
                                ..
                            } if *seat == actor && *announced == source
                        )
                    })
                })
        }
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

fn validate_flashback_life_payment_event(
    state: &State,
    catalog: &Catalog,
    action_announcement: Option<crate::game::events::EventId>,
    ability: &AbilityDefinition,
    paid: Option<&crate::game::artifacts::cost::PaidCostReceipt>,
    actor: SeatId,
    life_payment: u32,
) -> Result<(), Error> {
    let invalid = |detail| Error::new(ErrorCode::InvalidState, detail);
    if life_payment == 0 {
        return Ok(());
    }
    if catalog.schema_version() < 6 {
        return Err(invalid(
            "Flashback life payment requires schema version 6",
        ));
    }
    if life_payment > i32::MAX as u32 {
        return Err(invalid("Flashback life payment exceeds i32 range"));
    }
    let paid =
        paid.ok_or_else(|| invalid("Flashback life payment lacks its paid-cost receipt"))?;
    let life_event_id = paid
        .activation_price
        .and_then(|price| price.life_payment)
        .filter(|event| event.0 != 0)
        .ok_or_else(|| {
            invalid("Flashback life payment lacks a committed life-payment event")
        })?;
    if action_announcement.is_some_and(|action_id| life_event_id >= action_id) {
        return Err(invalid(
            "Flashback life payment must precede spell announcement",
        ));
    }
    let event = crate::game::events::event_at(state, life_event_id)
        .ok_or_else(|| invalid("Flashback life payment event is missing from journal"))?;
    let paid_amount: Option<u32> = match &event.kind {
        EventKind::LifeChanged { seat, delta } if *seat == actor && *delta < 0 => {
            u32::try_from(-i64::from(*delta)).ok()
        }
        EventKind::LifeLost { seat, amount, .. } if *seat == actor => Some(*amount),
        EventKind::EntryLifePaid { seat, amount } if *seat == actor => Some(*amount),
        _ => None,
    };
    let Some(paid_amount) = paid_amount else {
        return Err(invalid(
            "Flashback life payment event does not record a life payment by the actor",
        ));
    };
    let ability_fixed_life = ability
        .costs
        .as_ref()
        .map_or(Ok(0u32), |cost| cost.checked_life_payment_total())?;
    let ability_x_life_count = ability.costs.as_ref().map_or(0usize, |cost| {
        cost.objects
            .iter()
            .filter(|term| {
                matches!(term, crate::game::artifacts::cost::ObjectCost::AnnouncedXLife)
            })
            .count()
    });
    let ability_x_life = if ability_x_life_count == 0 {
        0u32
    } else {
        let announced_x = paid.declaration.announced_x.ok_or_else(|| {
            invalid("Flashback cast lacks announced_x for combined AnnouncedXLife cost")
        })?;
        let count = u32::try_from(ability_x_life_count)
            .map_err(|_| invalid("AnnouncedXLife cost count overflow"))?;
        announced_x
            .checked_mul(count)
            .ok_or_else(|| invalid("AnnouncedXLife life payment total overflow"))?
    };
    let expected = life_payment
        .checked_add(ability_fixed_life)
        .and_then(|total| total.checked_add(ability_x_life))
        .ok_or_else(|| invalid("Combined Flashback life payment total overflow"))?;
    if paid_amount != expected {
        return Err(invalid(
            "Flashback life payment event does not match required life payment amount",
        ));
    }
    Ok(())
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
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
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
    fn alternate_payment_rejects_missing_colored_pip_and_changed_source() {
        let seat = SeatId(0);
        let mana = ManaCost { generic: 2, colored: [0, 1, 0, 0, 0, 0] };
        let ability = crate::game::artifacts::fixture_ability(
            "test:alternate", AbilityKind::CleavedSpell { mana }, vec![], vec![],
        );
        let source = ObjectRef { incarnation: 2, ..obj(5) };
        let mut receipt = PaidCostReceipt {
            payer: seat, announced_source: obj(5), ability: ability.id.clone(),
            declaration: CostDeclaration { cast_method: CastMethod::Cleave, ..Default::default() },
            mana_spent: [0, 1, 0, 0, 0, 4],
            spent_sources: vec![], default_destination: Some(Zone::Graveyard),
            intrinsic_counter_prohibition: false, objects: vec![],
            source_damage: None, source_payment: None, counter: None,
            activation_price: None, granted_play: None,
        };
        assert!(validate_cleave_receipt(&ability, Some(&receipt), source, seat).unwrap());
        assert!(validate_cleave_receipt(&ability, Some(&receipt), obj(5), seat).is_err());
        receipt.mana_spent = [0, 0, 0, 0, 0, 5];
        assert!(validate_cleave_receipt(&ability, Some(&receipt), source, seat).is_err());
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
            CastPermission::Buyback {
                mana,
                additional_costs: Vec::new(),
            },
            CastPermission::Dash { mana },
            CastPermission::Blitz { mana },
            CastPermission::Retrace,
            CastPermission::JumpStart,
            CastPermission::Rebound,
            CastPermission::Aftermath,
            CastPermission::Mayhem { mana: Some(mana) },
            CastPermission::Morph {
                mana,
                additional_costs: Vec::new(),
            },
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
    fn exile_free_only_grant_rejects_paid_and_alternative_receipts() {
        let free = PermittedPlayPrice::WithoutBaseManaCostOnly;
        assert!(exile_price_permits(free, CastMethod::WithoutManaCost));
        for method in [CastMethod::Printed, CastMethod::Overload, CastMethod::Cleave, CastMethod::Flashback] {
            assert!(!exile_price_permits(free, method));
        }
        let flexible = PermittedPlayPrice::PrintedAnyColor;
        assert!(exile_price_permits(flexible, CastMethod::Printed));
        assert!(!exile_price_permits(flexible, CastMethod::WithoutManaCost));
        let taxed = PermittedPlayPrice::PrintedPlusGenericTax { generic: 2 };
        for method in [CastMethod::Printed, CastMethod::Overload, CastMethod::Cleave] {
            assert!(exile_price_permits(taxed, method));
        }
        assert!(!exile_price_permits(taxed, CastMethod::WithoutManaCost));
        let either = PermittedPlayPrice::PrintedOrWithoutBaseManaCost;
        assert!(exile_price_permits(either, CastMethod::Printed));
        assert!(exile_price_permits(either, CastMethod::WithoutManaCost));
        assert!(!exile_price_permits(PermittedPlayPrice::Printed, CastMethod::WithoutManaCost));
    }

    #[test]
    fn free_cast_routes_preserve_commander_tax_designation() {
        let designation = CommanderDesignationId(crate::game::state::PhysicalCardId(9));
        for authority in [
            OriginAuthority::GrantedFreeCast(Some(designation)),
            OriginAuthority::ResolutionFreeCast(Some(designation)),
        ] {
            let path = CastPath {
                method: CastMethod::WithoutManaCost,
                authority,
                base: ManaCost {
                    generic: 0,
                    colored: [0; 6],
                },
                alternate_ability: None,
                face: FaceState::Front,
            };
            assert_eq!(path.commander(), Some(designation));
            assert_eq!(path.offered_route(), OfferedCastRoute::WithoutManaCost);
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

    #[test]
    fn alternative_cast_conditions_accept_and_reject_adjacent() {
        use crate::game::artifacts::{CardProvenance, fixture_catalog};
        use crate::game::events::{
            CombatDamageSourceFacts, DamageKeywords, DamageSource, SourceColors, emit,
        };
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        let alice = SeatId(0);
        let bob = SeatId(1);
        let carol = SeatId(2);
        let pin = "1".repeat(64);
        let bear_id = "00000000-0000-0000-0000-000000000201";
        let land_id = "00000000-0000-0000-0000-000000000202";
        let bear_def = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: bear_id.into(),
            name: "Bear".into(),
            card_types: vec![CardType::Creature],
            legendary: true,
            basic: false,
            token: false,
            snow: false,
            world: false,
            subtypes: vec!["Bear".into()],
            power: Some(2),
            toughness: Some(2),
            keywords: Vec::new(),
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{bear_id}:spell"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin.clone(),
                commander_legal: true,
            },
            saga_final_chapter: None,
        };
        let land_def = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: land_id.into(),
            name: "Forest".into(),
            card_types: vec![CardType::Land],
            legendary: false,
            basic: true,
            token: false,
            snow: false,
            world: false,
            subtypes: vec!["Forest".into()],
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: vec![ManaColor::Green],
            mana_cost: None,
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{land_id}:mana"),
                kind: AbilityKind::Activated {
                    activation: crate::game::artifacts::activation::ActivationSpec {
                        access: crate::game::artifacts::activation::ActivationAccess::BattlefieldController,
                        timing: crate::game::artifacts::activation::ActivationTiming::Priority,
                        cost: crate::game::artifacts::activation::ActivationCost {
                            mana: ManaCost { generic: 0, colored: [0; 6] },
                            tap_source: true,
                            untap_source: false,
                            sacrifice_source: false,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            energy_payment: 0,
                            selected_cost: None,
                            station: None,
                        },
                        result: crate::game::artifacts::activation::ActivationResult::Mana(
                            crate::game::artifacts::activation::ManaOutput::FixedBundle([0, 0, 0, 0, 1, 0]),
                        ),
                        spend_restriction: None,
                        requirements: Default::default(),
                    },
                },
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        };
        let catalog = fixture_catalog(vec![bear_def, land_def]).expect("catalog");
        let make_state = |creature_count: usize, commander_seat: Option<SeatId>| {
            let mut cards = Vec::new();
            for i in 0..creature_count {
                cards.push(FixtureCard {
                    definition: bear_id.into(),
                    owner: alice,
                    controller: alice,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: commander_seat.is_some() && i == 0,
                });
            }
            cards.push(FixtureCard {
                definition: land_id.into(),
                owner: bob,
                controller: bob,
                zone: Zone::Battlefield,
                tapped: false,
                commander: false,
            });
            State::from_fixture(
                &catalog,
                Fixture {
                    game_id: "w7ab-alt-cond".into(),
                    seed: 7,
                    first_player: alice,
                    config: GameConfig::default(),
                    players: vec![
                        FixturePlayer {
                            label: "Alice".into(),
                            life: 40,
                        },
                        FixturePlayer {
                            label: "Bob".into(),
                            life: 40,
                        },
                        FixturePlayer {
                            label: "Carol".into(),
                            life: 40,
                        },
                    ],
                    cards,
                },
            )
            .expect("state")
        };

        // MinimumBattlefieldCreatures: 12 rejects, 13 accepts (lands excluded).
        let state_12 = make_state(12, None);
        let state_13 = make_state(13, None);
        let min_13 = AlternativeCastCondition::MinimumBattlefieldCreatures {
            minimum_creature_count: 13,
        };
        assert!(!alternative_condition_permits(&state_12, &catalog, alice, &min_13).unwrap());
        assert!(alternative_condition_permits(&state_13, &catalog, alice, &min_13).unwrap());
        assert!(
            !alternative_condition_permits(
                &state_13,
                &catalog,
                alice,
                &AlternativeCastCondition::MinimumBattlefieldCreatures {
                    minimum_creature_count: 0,
                },
            )
            .unwrap()
        );

        // Freerunning: non-assassin/non-commander, dealt==0, noncombat, and opponent combat
        // damage all reject; Assassin combat damage and commander combat damage accept.
        let mut s = make_state(1, Some(alice));
        let cmd_ref = s.battlefield().find(|c| c.commander.is_some()).unwrap().reference();
        let land_ref = s.battlefield().find(|c| c.controller == bob).unwrap().reference();
        let bear_facts = current_characteristics(&s, &catalog, cmd_ref).unwrap().unwrap();
        let land_facts = current_characteristics(&s, &catalog, land_ref).unwrap().unwrap();
        let damage_event = |controller: SeatId,
                            object: Option<ObjectRef>,
                            dealt: u32,
                            combat: bool,
                            subtype: Option<&str>,
                            cmd_kw: Option<CommanderDesignationId>| {
            EventKind::Damage {
                source: DamageSource {
                    object,
                    controller,
                    keywords: DamageKeywords {
                        commander: cmd_kw,
                        ..DamageKeywords::default()
                    },
                    colors: SourceColors::default(),
                    protection_creature: None,
                },
                target: DamageTarget::Player(bob),
                attempted: dealt,
                dealt,
                combat,
                assigned_target: None,
                combat_source: subtype.map(|st| CombatDamageSourceFacts {
                    goaded: false,
                    creature: true,
                    subtypes: vec![st.into()],
                    all_creature_types: false,
                }),
                affected: None,
                equipment: Vec::new(),
            }
        };
        {
            let mut trial = s.clone();
            let damage = AlternativeCastCondition::DamagedByTwoCreatures;
            let prowl = AlternativeCastCondition::ProwlRogue;
            for _ in 0..2 {
                emit(&mut trial, damage_event(alice, Some(cmd_ref), 1, true, Some("Rogue"), None)).unwrap();
            }
            assert!(alternative_condition_permits(&trial, &catalog, alice, &prowl).unwrap());
            assert!(!alternative_condition_permits(&trial, &catalog, bob, &prowl).unwrap());
            assert!(!alternative_condition_permits(&trial, &catalog, bob, &damage).unwrap());
            emit(&mut trial, damage_event(alice, Some(land_ref), 0, true, Some("Bear"), None)).unwrap();
            assert!(!alternative_condition_permits(&trial, &catalog, bob, &damage).unwrap());
            let mut ping = damage_event(alice, Some(land_ref), 1, false, None, None);
            if let EventKind::Damage { source, .. } = &mut ping {
                source.protection_creature = Some(true);
            }
            emit(&mut trial, ping).unwrap();
            assert!(alternative_condition_permits(&trial, &catalog, bob, &damage).unwrap());
            emit(&mut trial, EventKind::Scheduler(SchedulerEvent::TurnBegan {
                active: bob, number: 2,
            })).unwrap();
            assert!(!alternative_condition_permits(&trial, &catalog, bob, &damage).unwrap());
            assert!(!alternative_condition_permits(&trial, &catalog, alice, &prowl).unwrap());
        }
        // Non-Assassin non-commander, noncombat, dealt == 0, and opponent Assassin all fail.
        emit(&mut s, damage_event(alice, None, 2, true, Some("Bear"), None)).unwrap();
        emit(&mut s, damage_event(alice, None, 0, true, Some("Assassin"), None)).unwrap();
        emit(&mut s, damage_event(alice, None, 2, false, Some("Assassin"), None)).unwrap();
        emit(&mut s, damage_event(bob, None, 2, true, Some("Assassin"), None)).unwrap();
        assert!(
            !alternative_condition_permits(&s, &catalog, alice, &AlternativeCastCondition::Freerunning)
                .unwrap()
        );
        // Assassin combat damage to a player enables Freerunning; TurnBegan resets it.
        emit(&mut s, damage_event(alice, None, 1, true, Some("Assassin"), None)).unwrap();
        assert!(
            alternative_condition_permits(&s, &catalog, alice, &AlternativeCastCondition::Freerunning)
                .unwrap()
        );
        emit(
            &mut s,
            EventKind::Scheduler(SchedulerEvent::TurnBegan {
                active: bob,
                number: 2,
            }),
        )
        .unwrap();
        assert!(
            !alternative_condition_permits(&s, &catalog, alice, &AlternativeCastCondition::Freerunning)
                .unwrap()
        );
        // Commander combat damage enables Freerunning via state.card(obj.id).commander.
        emit(&mut s, damage_event(alice, Some(cmd_ref), 1, true, Some("Dog"), None)).unwrap();
        assert!(
            alternative_condition_permits(&s, &catalog, alice, &AlternativeCastCondition::Freerunning)
                .unwrap()
        );

        // OpponentGainedLife: self gain & zero/negative delta reject; opponent gain accepts.
        emit(
            &mut s,
            EventKind::Scheduler(SchedulerEvent::TurnBegan {
                active: alice,
                number: 3,
            }),
        )
        .unwrap();
        emit(
            &mut s,
            EventKind::LifeGained {
                seat: alice,
                amount: 3,
                source: None,
            },
        )
        .unwrap();
        emit(&mut s, EventKind::LifeChanged { seat: bob, delta: -2 }).unwrap();
        emit(
            &mut s,
            EventKind::LifeGained {
                seat: bob,
                amount: 0,
                source: None,
            },
        )
        .unwrap();
        assert!(
            !alternative_condition_permits(
                &s,
                &catalog,
                alice,
                &AlternativeCastCondition::OpponentGainedLife,
            )
            .unwrap()
        );
        emit(&mut s, EventKind::LifeChanged { seat: bob, delta: 1 }).unwrap();
        assert!(
            alternative_condition_permits(
                &s,
                &catalog,
                alice,
                &AlternativeCastCondition::OpponentGainedLife,
            )
            .unwrap()
        );

        // OpponentDrewThree: 2 by bob + 2 by carol rejects; 3rd by bob accepts.
        for seat in [bob, bob, carol, carol, alice, alice, alice] {
            emit(&mut s, EventKind::CardDrawn { seat, facts: None }).unwrap();
        }
        assert!(
            !alternative_condition_permits(
                &s,
                &catalog,
                alice,
                &AlternativeCastCondition::OpponentDrewThree,
            )
            .unwrap()
        );
        emit(
            &mut s,
            EventKind::CardDrawn {
                seat: bob,
                facts: None,
            },
        )
        .unwrap();
        assert!(
            alternative_condition_permits(
                &s,
                &catalog,
                alice,
                &AlternativeCastCondition::OpponentDrewThree,
            )
            .unwrap()
        );

        // OpponentCastThreeSpells: 2 rejects, 3 accepts.
        let spell_event = |seat: SeatId| EventKind::SpellCast {
            seat,
            source: cmd_ref,
            origin: Zone::Hand,
            ability: "spell".into(),
            targets: Vec::new(),
            spent: [0; 6],
            spent_sources: Vec::new(),
            kicker_paid: false,
            warped: false,
            announced_x: None,
            addons: Vec::new(),
            default_destination: None,
            facts: None,
        };
        emit(&mut s, spell_event(bob)).unwrap();
        emit(&mut s, spell_event(bob)).unwrap();
        assert!(
            !alternative_condition_permits(
                &s,
                &catalog,
                alice,
                &AlternativeCastCondition::OpponentCastThreeSpells,
            )
            .unwrap()
        );
        emit(&mut s, spell_event(bob)).unwrap();
        assert!(
            alternative_condition_permits(
                &s,
                &catalog,
                alice,
                &AlternativeCastCondition::OpponentCastThreeSpells,
            )
            .unwrap()
        );

        // OpponentCreatureArrivals & OpponentLandArrivals: 1 rejects, 2 accepts (controller-scoped).
        let mut bob_creature_facts = bear_facts;
        bob_creature_facts.controller = bob;
        let mut bob_land_facts = land_facts;
        bob_land_facts.controller = bob;
        let arrive = |facts| EventKind::ZoneChanged {
            from: None,
            origin: Zone::Hand,
            to: None,
            destination: Zone::Battlefield,
            entry: Some(facts),
            details: None,
        };
        emit(&mut s, arrive(bob_creature_facts.clone())).unwrap();
        assert!(
            !alternative_condition_permits(
                &s,
                &catalog,
                alice,
                &AlternativeCastCondition::OpponentCreatureArrivals,
            )
            .unwrap()
        );
        emit(&mut s, arrive(bob_creature_facts)).unwrap();
        assert!(
            alternative_condition_permits(
                &s,
                &catalog,
                alice,
                &AlternativeCastCondition::OpponentCreatureArrivals,
            )
            .unwrap()
        );
        emit(&mut s, arrive(bob_land_facts.clone())).unwrap();
        assert!(
            !alternative_condition_permits(
                &s,
                &catalog,
                alice,
                &AlternativeCastCondition::OpponentLandArrivals,
            )
            .unwrap()
        );
        emit(&mut s, arrive(bob_land_facts)).unwrap();
        assert!(
            alternative_condition_permits(
                &s,
                &catalog,
                alice,
                &AlternativeCastCondition::OpponentLandArrivals,
            )
            .unwrap()
        );
    }

    #[test]
    fn flashback_life_payment_fails_closed_in_source_paths_and_validates_receipt_events() {
        use crate::game::artifacts::activation_requirements::{PaidActivationPrice, PriceOptionId};
        use crate::game::artifacts::{
            CapabilityProfile, CardProvenance, Operation, fixture_catalog_v6,
        };
        use crate::game::events::{EventId, emit};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        let alice = SeatId(0);
        let bob = SeatId(1);
        let pin = "2".repeat(64);
        let free_id = "00000000-0000-0000-0000-000000000301";
        let paid_id = "00000000-0000-0000-0000-000000000302";
        let mana = ManaCost {
            generic: 1,
            colored: [0, 1, 0, 0, 0, 0],
        };
        let make_flashback_card = |id: &str, name: &str, life_payment: u32| CardDefinition {
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Sorcery],
            legendary: false,
            basic: false,
            token: false,
            snow: false,
            world: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: vec![ManaColor::Blue],
            color_identity: vec![ManaColor::Blue],
            mana_cost: Some(ManaCost {
                generic: 3,
                colored: [0, 1, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![
                AbilityDefinition {
                    id: format!("{id}:spell"),
                    kind: AbilityKind::Spell,
                    targets: Vec::new(),
                    instructions: vec![Operation::Draw { amount: 1 }],
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
                AbilityDefinition {
                    id: format!("{id}:flashback"),
                    kind: AbilityKind::CastPermission {
                        permission: CastPermission::Flashback { mana, life_payment },
                    },
                    targets: Vec::new(),
                    instructions: Vec::new(),
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
            ],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin.clone(),
                commander_legal: true,
            },
            saga_final_chapter: None,
            layout: Default::default(),
            secondary_face: None,
        };
        let free_def = make_flashback_card(free_id, "Zero Life Flashback", 0);
        let paid_def = make_flashback_card(paid_id, "Deep Analysis Shape", 3);
        let v5_catalog = Catalog::from_lowered_card(
            free_def.clone(),
            Vec::new(),
            5,
            CapabilityProfile::CommanderReview,
        )
        .expect("v5 catalog");
        let v6_catalog =
            fixture_catalog_v6(vec![free_def.clone(), paid_def.clone()]).expect("v6 catalog");
        let make_state = |catalog: &Catalog, life: i32, card_defs: Vec<&str>| {
            State::from_fixture(
                catalog,
                Fixture {
                    game_id: "w8f-flashback-life".into(),
                    seed: 11,
                    first_player: alice,
                    config: GameConfig::default(),
                    players: vec![
                        FixturePlayer {
                            label: "Alice".into(),
                            life,
                        },
                        FixturePlayer {
                            label: "Bob".into(),
                            life: 40,
                        },
                    ],
                    cards: card_defs
                        .into_iter()
                        .map(|def| FixtureCard {
                            definition: def.into(),
                            owner: alice,
                            controller: alice,
                            zone: Zone::Graveyard,
                            tapped: false,
                            commander: false,
                        })
                        .collect(),
                },
            )
            .expect("state")
        };
        let ctx = PriorityContext {
            is_active_player: true,
            in_main_phase: true,
            stack_is_empty: true,
        };

        let mut turn_play = make_state(&v6_catalog, 40, vec![free_id]);
        turn_play.scheduler.turn.number = 1;
        turn_play.scheduler.turn.active = alice;
        turn_play.scheduler.turn.step = crate::game::scheduler::Step::PrecombatMain;
        turn_play.grant_graveyard_play_with_exile(alice).unwrap();
        let has_printed = |state: &State, actor: SeatId, context| {
            let object = state.card(state.objects_in(alice, Zone::Graveyard)[0]).unwrap();
            source_paths(state, &v6_catalog, state.player(actor).unwrap(), context, object, &free_def)
                .unwrap().iter().any(|path| path.method == CastMethod::Printed
                    && path.authority == OriginAuthority::PrintedPublicZone
                    && Some(path.base) == free_def.mana_cost)
        };
        assert!(has_printed(&turn_play, alice, ctx));
        assert!(!has_printed(&turn_play, bob, ctx));
        assert!(!has_printed(&turn_play, alice, PriorityContext { stack_is_empty: false, ..ctx }));
        turn_play.expire_play_permissions_at_cleanup(alice, 1);
        assert!(!has_printed(&turn_play, alice, ctx));

        // Zero-life flashback stays live in both v5 and v6.
        let s_v5 = make_state(&v5_catalog, 40, vec![free_id]);
        let alice_v5 = s_v5.player(alice).unwrap();
        let free_card_v5 = s_v5.card(s_v5.objects_in(alice, Zone::Graveyard)[0]).unwrap();
        let free_paths_v5 =
            source_paths(&s_v5, &v5_catalog, alice_v5, ctx, free_card_v5, &free_def).unwrap();
        assert_eq!(free_paths_v5.len(), 1);
        assert_eq!(free_paths_v5[0].method, CastMethod::Flashback);

        // Positive life-payment flashback stays fail-closed in source_paths
        // until actions.rs commits the life payment (zero dropped life costs).
        let mut s_v6 = make_state(&v6_catalog, 40, vec![free_id, paid_id]);
        let alice_v6 = s_v6.player(alice).unwrap();
        let gy_ids = s_v6.objects_in(alice, Zone::Graveyard);
        let free_card_v6 = s_v6.card(gy_ids[0]).unwrap();
        let paid_card_v6 = s_v6.card(gy_ids[1]).unwrap();
        assert_eq!(
            source_paths(&s_v6, &v6_catalog, alice_v6, ctx, free_card_v6, &free_def)
                .unwrap()
                .len(),
            1
        );
        assert!(
            !source_paths(&s_v6, &v6_catalog, alice_v6, ctx, paid_card_v6, &paid_def)
                .unwrap()
                .is_empty()
        );
        assert!(flashback_route_ready(&s_v6, &v6_catalog, alice, 0).unwrap());
        assert!(!flashback_route_ready(&s_v6, &v5_catalog, alice, 3).unwrap());
        assert!(flashback_route_ready(&s_v6, &v6_catalog, alice, 3).unwrap());

        let s_low = make_state(&v6_catalog, 2, vec![paid_id]);
        assert!(!flashback_route_ready(&s_low, &v6_catalog, alice, 3).unwrap());

        // Receipt event validation rejects missing/mismatched/late/foreign events
        // and accepts an exact prior life payment by the actor under v6.
        let spell_ab = &paid_def.abilities[0];
        let mut receipt = PaidCostReceipt {
            payer: alice,
            announced_source: obj(10),
            ability: spell_ab.id.clone(),
            declaration: CostDeclaration {
                cast_method: CastMethod::Flashback,
                ..CostDeclaration::default()
            },
            mana_spent: [0, 1, 0, 0, 0, 1],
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
        assert!(
            validate_flashback_life_payment_event(
                &s_v6, &v6_catalog, None, spell_ab, None, alice, 0
            )
            .is_ok()
        );
        assert!(
            validate_flashback_life_payment_event(
                &s_v6,
                &v5_catalog,
                None,
                spell_ab,
                Some(&receipt),
                alice,
                3
            )
            .is_err()
        );
        assert!(
            validate_flashback_life_payment_event(
                &s_v6, &v6_catalog, None, spell_ab, None, alice, 3
            )
            .is_err()
        );
        assert!(
            validate_flashback_life_payment_event(
                &s_v6,
                &v6_catalog,
                None,
                spell_ab,
                Some(&receipt),
                alice,
                3
            )
            .is_err()
        );
        let wrong_amount = emit(&mut s_v6, EventKind::LifeChanged { seat: alice, delta: -2 })
            .expect("emit wrong amount");
        let wrong_actor = emit(&mut s_v6, EventKind::LifeChanged { seat: bob, delta: -3 })
            .expect("emit wrong actor");
        let good_event = emit(&mut s_v6, EventKind::LifeChanged { seat: alice, delta: -3 })
            .expect("emit good payment");
        for bad_id in [wrong_amount, wrong_actor] {
            receipt.activation_price = Some(PaidActivationPrice {
                option: PriceOptionId(0),
                life_payment: Some(bad_id),
            });
            assert!(
                validate_flashback_life_payment_event(
                    &s_v6,
                    &v6_catalog,
                    None,
                    spell_ab,
                    Some(&receipt),
                    alice,
                    3
                )
                .is_err()
            );
        }
        receipt.activation_price = Some(PaidActivationPrice {
            option: PriceOptionId(0),
            life_payment: Some(good_event),
        });
        assert!(
            validate_flashback_life_payment_event(
                &s_v6,
                &v6_catalog,
                Some(good_event),
                spell_ab,
                Some(&receipt),
                alice,
                3
            )
            .is_err()
        );
        assert!(
            validate_flashback_life_payment_event(
                &s_v6,
                &v6_catalog,
                Some(EventId(good_event.0 + 1)),
                spell_ab,
                Some(&receipt),
                alice,
                3
            )
            .is_ok()
        );
    }

    #[test]
    fn top_of_library_filter_matches_all_filtered_fields_and_legacy_variants() {
        use crate::game::artifacts::CardProvenance;

        let pin = "3".repeat(64);
        let make_card = |id: &str,
                         types: Vec<CardType>,
                         subtypes: Vec<&str>,
                         keywords: Vec<Keyword>,
                         legendary: bool,
                         snow: bool| CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: id.into(),
            card_types: types,
            legendary,
            basic: false,
            token: false,
            snow,
            world: false,
            subtypes: subtypes.into_iter().map(Into::into).collect(),
            power: None,
            toughness: None,
            keywords,
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: None,
            aura_enchant: None,
            abilities: Vec::new(),
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin.clone(),
                commander_legal: true,
            },
            saga_final_chapter: None,
        };
        let forest = make_card("forest", vec![CardType::Land], vec!["Forest"], vec![], false, false);
        let snow_land =
            make_card("snow_land", vec![CardType::Land], vec!["Forest"], vec![], false, true);
        let snow_creature = make_card(
            "snow_bear",
            vec![CardType::Creature],
            vec!["Bear"],
            vec![],
            false,
            true,
        );
        let flash_wizard = make_card(
            "flash_wiz",
            vec![CardType::Creature],
            vec!["Human", "Wizard"],
            vec![Keyword::Flash],
            false,
            false,
        );
        let flyer_angel = make_card(
            "flyer",
            vec![CardType::Creature],
            vec!["Angel"],
            vec![Keyword::Flying, Keyword::Flash],
            false,
            false,
        );
        let party_land = make_card(
            "party_land",
            vec![CardType::Land, CardType::Creature],
            vec!["Cleric"],
            vec![Keyword::Flying],
            false,
            false,
        );
        let artifact = make_card("relic", vec![CardType::Artifact], vec![], vec![], false, false);
        let legend =
            make_card("legend", vec![CardType::Creature], vec!["Human"], vec![], true, false);
        let saga =
            make_card("saga", vec![CardType::Enchantment], vec!["Saga"], vec![], false, false);
        let vanilla =
            make_card("vanilla", vec![CardType::Creature], vec!["Beast"], vec![], false, false);

        // Legacy variants.
        assert!(top_of_library_filter_matches_card(&TopOfLibraryFilter::Any, &forest));
        assert!(top_of_library_filter_matches_card(&TopOfLibraryFilter::Lands, &forest));
        assert!(!top_of_library_filter_matches_card(&TopOfLibraryFilter::Lands, &vanilla));
        assert!(!top_of_library_filter_matches_card(&TopOfLibraryFilter::Nonland, &forest));
        assert!(top_of_library_filter_matches_card(&TopOfLibraryFilter::Spell, &vanilla));
        assert!(top_of_library_filter_matches_card(
            &TopOfLibraryFilter::CardType {
                card_type: CardType::Artifact,
            },
            &artifact
        ));

        // Errant and Giada: keywords_any (flash or flying), lands disallowed by default.
        let errant = TopOfLibraryFilter::Filtered {
            types_all: vec![],
            types_any: vec![],
            subtypes_all: vec![],
            subtypes_any: vec![],
            supertypes_all: vec![],
            keywords_all: vec![],
            keywords_any: vec![Keyword::Flash, Keyword::Flying],
            allow_lands: false,
            exclude_lands: false,
            historic: false,
        };
        assert!(top_of_library_filter_matches_card(&errant, &flash_wizard));
        assert!(top_of_library_filter_matches_card(&errant, &flyer_angel));
        assert!(!top_of_library_filter_matches_card(&errant, &party_land));
        assert!(!top_of_library_filter_matches_card(&errant, &vanilla));

        // keywords_all + subtypes_all + types_all + types_any.
        let strict = TopOfLibraryFilter::Filtered {
            types_all: vec![CardType::Creature],
            types_any: vec![CardType::Creature, CardType::Artifact],
            subtypes_all: vec!["human".into(), "wizard".into()],
            subtypes_any: vec![],
            supertypes_all: vec![],
            keywords_all: vec![Keyword::Flash],
            keywords_any: vec![],
            allow_lands: false,
            exclude_lands: true,
            historic: false,
        };
        assert!(top_of_library_filter_matches_card(&strict, &flash_wizard));
        assert!(!top_of_library_filter_matches_card(&strict, &flyer_angel));

        // Nalia de'Arnise: subtypes_any + exclude_lands.
        let nalia = TopOfLibraryFilter::Filtered {
            types_all: vec![CardType::Creature],
            types_any: vec![],
            subtypes_all: vec![],
            subtypes_any: vec![
                "cleric".into(),
                "rogue".into(),
                "warrior".into(),
                "wizard".into(),
            ],
            supertypes_all: vec![],
            keywords_all: vec![],
            keywords_any: vec![],
            allow_lands: false,
            exclude_lands: true,
            historic: false,
        };
        assert!(top_of_library_filter_matches_card(&nalia, &flash_wizard));
        assert!(!top_of_library_filter_matches_card(&nalia, &party_land));
        assert!(!top_of_library_filter_matches_card(&nalia, &vanilla));

        // Isu the Abominable: supertypes_all: ["snow"] + allow_lands: true.
        let isu = TopOfLibraryFilter::Filtered {
            types_all: vec![],
            types_any: vec![],
            subtypes_all: vec![],
            subtypes_any: vec![],
            supertypes_all: vec!["snow".into()],
            keywords_all: vec![],
            keywords_any: vec![],
            allow_lands: true,
            exclude_lands: false,
            historic: false,
        };
        assert!(top_of_library_filter_matches_card(&isu, &snow_land));
        assert!(top_of_library_filter_matches_card(&isu, &snow_creature));
        assert!(!top_of_library_filter_matches_card(&isu, &forest));
        assert!(!top_of_library_filter_matches_card(&isu, &vanilla));

        // Crystal Skull / Benjamin Sisko: historic (artifact, legendary, or Saga).
        let historic = TopOfLibraryFilter::Filtered {
            types_all: vec![],
            types_any: vec![],
            subtypes_all: vec![],
            subtypes_any: vec![],
            supertypes_all: vec![],
            keywords_all: vec![],
            keywords_any: vec![],
            allow_lands: false,
            exclude_lands: false,
            historic: true,
        };
        assert!(top_of_library_filter_matches_card(&historic, &artifact));
        assert!(top_of_library_filter_matches_card(&historic, &legend));
        assert!(top_of_library_filter_matches_card(&historic, &saga));
        assert!(!top_of_library_filter_matches_card(&historic, &vanilla));

        // Invalid filters (empty and contradictory land flags) fail closed.
        let invalid_empty = TopOfLibraryFilter::Filtered {
            types_all: vec![],
            types_any: vec![],
            subtypes_all: vec![],
            subtypes_any: vec![],
            supertypes_all: vec![],
            keywords_all: vec![],
            keywords_any: vec![],
            allow_lands: false,
            exclude_lands: false,
            historic: false,
        };
        let invalid_both = TopOfLibraryFilter::Filtered {
            types_all: vec![],
            types_any: vec![],
            subtypes_all: vec![],
            subtypes_any: vec![],
            supertypes_all: vec![],
            keywords_all: vec![],
            keywords_any: vec![],
            allow_lands: true,
            exclude_lands: true,
            historic: false,
        };
        assert!(!top_of_library_filter_matches_card(&invalid_empty, &vanilla));
        assert!(!top_of_library_filter_matches_card(&invalid_both, &forest));
    }
}
