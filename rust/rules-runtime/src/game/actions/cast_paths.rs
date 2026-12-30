//! Bind legal source origins and their alternative base prices to issued offers.

use super::PriorityContext;
use super::cast_costs::validate_escape_graveyard_cost;
use crate::game::artifacts::cast_permissions::{
    AlternativeCastCondition, CastMethod, CastPermission, CastRestriction,
};
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, CardDefinition, CardType, Catalog, ManaCost,
};
use crate::game::events::{EventKind, journal};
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

fn opponent_lost_life_this_turn(state: &State, actor: SeatId) -> bool {
    current_turn_events(state).any(|kind| {
        let seat = match kind {
            EventKind::LifeLost { seat, amount, .. }
            | EventKind::EntryLifePaid { seat, amount }
            | EventKind::ActivationLifePaid { seat, amount, .. }
                if *amount > 0 =>
            {
                *seat
            }
            EventKind::LifeChanged { seat, delta } if *delta < 0 => *seat,
            _ => return false,
        };
        seat != actor && state.player(seat).is_ok_and(|player| player.in_game)
    })
}

fn controller_cast_another_spell_this_turn(state: &State, actor: SeatId) -> bool {
    current_turn_events(state).any(|kind| matches!(kind, EventKind::SpellCast { seat, .. } if *seat == actor))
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

pub(super) fn source_paths<'a>(
    state: &State,
    player: &Player,
    context: PriorityContext,
    card: &Card,
    definition: &'a CardDefinition,
) -> Result<Vec<CastPath<'a>>, Error> {
    if card.physical.is_none()
        || card.face_down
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
    if state.config().strict_timing
        && !context.sorcery_timing()
        && !definition.has_type(CardType::Instant)
        && !permissions().any(CastPermission::grants_flash_timing)
    {
        return Ok(Vec::new());
    }

    let printed_price = definition
        .mana_cost
        .ok_or_else(|| Error::new(ErrorCode::InvalidArtifact, "Missing native spell price"))?;
    let printed = |authority| CastPath {
        method: CastMethod::Printed,
        authority,
        base: printed_price,
        alternate_ability: None,
    };

    let mut paths = Vec::new();
    if card.owner == player.id {
        match card.zone {
            Zone::Hand => {
                paths.push(printed(OriginAuthority::Ordinary));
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
                        // Evoke, Bestow, and Warp stay fail-closed until their external
                        // ETB-sacrifice / Aura-layer / end-step-exile hooks are wired.
                        _ => {}
                    }
                }
            }
            Zone::Command => {
                if let Some(designation) = card.commander {
                    paths.push(printed(OriginAuthority::Commander(designation)));
                }
            }
            Zone::Graveyard | Zone::Exile => {
                for rule in permissions() {
                    match rule {
                        CastPermission::PrintedPublicZones { zones }
                            if zones.contains(&card.zone) =>
                        {
                            paths.push(printed(OriginAuthority::PrintedPublicZone));
                        }
                        CastPermission::Flashback { mana } if card.zone == Zone::Graveyard => {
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
                        } if card.zone == Zone::Graveyard => {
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
                        // Madness, Foretell, and Plot require exile-designation tracking
                        // in State before offering from exile (fail closed).
                        _ => {}
                    }
                }
            }
            _ => {}
        }
    }

    if card.zone == Zone::Exile {
        if let Some(grant) = state.play_permission(player.id, card.reference()) {
            let authority = OriginAuthority::GrantedExile(grant.id);
            paths.push(printed(authority));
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
    Ok(paths)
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
            find_permission(|p| matches!(p, CastPermission::Flashback { .. })).is_some()
        }
        (CastMethod::Escape, Zone::Graveyard) => {
            validate_escape_cast_receipt(state, catalog, printed, entry, ability, paid, source, actor)?
        }
        (CastMethod::Spectacle | CastMethod::AlternativeFixedMana, Zone::Hand) => {
            validate_alternate_permission_receipt(printed, method, ability, paid, source, actor)?
        }
        // Evoke, Bestow, Warp, Madness, Foretell, and Plot remain fail-closed
        // until their external state/ETB/Aura/end-step hooks are wired.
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

fn can_pay_escape_graveyard_cost(
    state: &State,
    actor: SeatId,
    source: ObjectRef,
    exile_other_count: u16,
) -> bool {
    let needed = usize::from(exile_other_count);
    if needed == 0 {
        return false;
    }
    let mut candidates = Vec::with_capacity(needed);
    for &id in state.objects_in(actor, Zone::Graveyard) {
        if id == source.id {
            continue;
        }
        let Some(card) = state.card(id) else {
            continue;
        };
        if card.zone == Zone::Graveyard
            && card.owner == actor
            && card.physical.is_some()
            && !card.face_down
            && card.known_to.contains(&actor)
        {
            candidates.push(card.reference());
            if candidates.len() == needed {
                break;
            }
        }
    }
    validate_escape_graveyard_cost(state, actor, source, exile_other_count, &candidates).is_ok()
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
        attributed_total += units;
        if treasure {
            amount += units;
        }
    }
    Ok((attributed_total == spent_total).then_some(amount))
}
