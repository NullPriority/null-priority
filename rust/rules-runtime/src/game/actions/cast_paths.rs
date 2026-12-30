//! Bind legal source origins and their alternative base prices to issued offers.

use super::PriorityContext;
use crate::game::artifacts::cast_permissions::{CastMethod, CastPermission, CastRestriction};
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, CardDefinition, CardType, Catalog, ManaCost,
};
use crate::game::scheduler::{StackEntry, StackKind, Step, active_player, turn, upkeep_completed};
use crate::game::state::{
    Card, CommanderDesignationId, PermittedPlayPrice, PlayPermissionId, Player, State, Zone,
};
use crate::game::wire::{Action, ChoiceSlot, ChoiceValue, Error, ErrorCode, Offer};

const CAST_METHOD_SLOT: &str = "cast_method";

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum OfferedCastRoute {
    Printed,
    PrintedPublicZone,
    GrantedPrinted,
    Flashback,
    WithoutManaCost,
    Overload,
    GrantedOverload,
}

impl OfferedCastRoute {
    fn alias(self) -> &'static str {
        match self {
            Self::Printed => "printed",
            Self::PrintedPublicZone => "printed_public_zone",
            Self::GrantedPrinted => "granted_printed",
            Self::Flashback => "flashback",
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
    [
        OfferedCastRoute::PrintedPublicZone,
        OfferedCastRoute::GrantedPrinted,
        OfferedCastRoute::Flashback,
        OfferedCastRoute::WithoutManaCost,
        OfferedCastRoute::Overload,
        OfferedCastRoute::GrantedOverload,
    ]
    .into_iter()
    .find(|route| route.alias() == id)
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) enum OriginAuthority {
    Ordinary,
    Commander(CommanderDesignationId),
    PrintedPublicZone,
    Flashback,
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
        matches!(permission,CastPermission::RestrictedWindow{window}
        if !restricted_window_permits(state, player.id, *window))
    }) {
        return Ok(Vec::new());
    }
    if state.config().strict_timing
        && !context.sorcery_timing()
        && !definition.has_type(CardType::Instant)
        && !permissions().any(|rule| matches!(rule, CastPermission::PrintedFlash))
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
            Zone::Hand => paths.push(printed(OriginAuthority::Ordinary)),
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
    actor: crate::game::state::SeatId,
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
            crate::game::events::EventKind::SpellCast {source: announced, default_destination: Some(recorded), ..}
            if *announced==source && *recorded==destination))
        {
            return Err(invalid("Stack spell changed its committed default destination"));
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
            || method == CastMethod::Flashback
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

    let has_permission = |condition: fn(&CastPermission) -> bool| {
        printed.abilities.iter().any(|definition| {
            matches!(&definition.kind, AbilityKind::CastPermission { permission }
                     if condition(permission))
        })
    };
    let valid = match (method, origin) {
        (CastMethod::Flashback, Zone::Graveyard) => {
            has_permission(|permission| matches!(permission, CastPermission::Flashback { .. }))
        }
        (CastMethod::Flashback | CastMethod::WithoutManaCost, _) => false,
        (_, Zone::Hand) => true,
        (_, Zone::Command) => card.commander.is_some(),
        (_, Zone::Graveyard) => has_permission(|permission| {
            matches!(permission, CastPermission::PrintedPublicZones { zones }
                     if zones.contains(&Zone::Graveyard))
        }),
        (_, Zone::Exile) => has_permission(|permission| {
            matches!(permission, CastPermission::PrintedPublicZones { zones }
                     if zones.contains(&Zone::Exile))
        }),
        _ => false,
    };
    valid
        .then_some(())
        .ok_or_else(|| invalid("Cast method does not authorize its committed origin"))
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
) -> Option<(crate::game::state::ObjectRef, crate::game::state::ManaPool)> {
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
