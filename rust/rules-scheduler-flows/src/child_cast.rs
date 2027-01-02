//! ADR 0172: one casting action inside the terminal instruction of a checked parent.
//! No free play grant enters State. The effect owns the pending private choice;
//! the accepted native reply is checked before the scheduler retires the parent.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

pub use np_rules_state_data::scheduler::child_cast::{ChildMana, ChildAuthority, ChildSelections, ChildQuote};

use super::{
    NativeDecisionReceipt, SchedulerEvent, StackEntry, StackKind, StackObject, invalid_state,
    stack, turn,
};
use crate::game::artifacts::{
    Catalog, ManaCost, Operation,
    action_targets::{DamageShare, DeclaredTargetGroup},
    cast_permissions::CastMethod,
    cost::{CostDeclaration, ModeId},
};
use crate::game::events::{EventId, EventKind};
use crate::game::state::{FaceState, ManaPool, ObjectRef, SeatId, StackId, State, Zone};
use crate::game::wire::{Action, DecisionId, Error, Offer, Selection, Target};
use crate::game::events;
use crate::host::{ChildProposal, PaymentQuote, ReplyCompleteness, SchedulerFlowsHost};
use serde::{Deserialize, Serialize};


pub trait ChildManaExt: Sized {
    fn method(self) -> CastMethod;
    fn base(self) -> ManaCost;
    fn face(self) -> FaceState;
    fn printed_symbol(self) -> Option<crate::game::artifacts::cost::PrintedSymbolPayment>;
    fn permits_foreign_exile(self) -> bool;
    fn is_printed_face(self) -> bool;
    fn admits_x(self, announced_x: Option<u32>) -> bool;
}

impl ChildManaExt for ChildMana {
    fn method(self) -> CastMethod {
        match self {
            Self::Free | Self::FreeDeclaration { .. } | Self::TopLibraryDeclaration { .. } | Self::ExileCohortDeclaration { .. } | Self::SiegeBack => CastMethod::WithoutManaCost,
            Self::Alternative { .. } => CastMethod::Printed,
            Self::PrintedFace { method, .. } => method,
        }
    }
    fn base(self) -> ManaCost {
        match self {
            Self::Free | Self::FreeDeclaration { .. } | Self::TopLibraryDeclaration { .. } | Self::ExileCohortDeclaration { .. } | Self::SiegeBack => ManaCost {
                generic: 0,
                colored: [0; 6],
            },
            Self::Alternative { base, .. } | Self::PrintedFace { base, .. } => base,
        }
    }
    fn face(self) -> FaceState {
        match self {
            Self::PrintedFace { face, .. } | Self::FreeDeclaration { face }
            | Self::TopLibraryDeclaration { face } | Self::ExileCohortDeclaration { face } => face,
            Self::SiegeBack => FaceState::Back,
            _ => FaceState::Front,
        }
    }
    fn printed_symbol(self) -> Option<crate::game::artifacts::cost::PrintedSymbolPayment> {
        match self {
            Self::PrintedFace { symbol, .. } => symbol,
            _ => None,
        }
    }
    fn permits_foreign_exile(self) -> bool {
        matches!(self, Self::SiegeBack | Self::ExileCohortDeclaration { .. })
    }
    fn is_printed_face(self) -> bool {
        matches!(self, Self::PrintedFace { .. })
    }
    fn admits_x(self, announced_x: Option<u32>) -> bool {
        match self {
            Self::Free | Self::FreeDeclaration { .. } | Self::TopLibraryDeclaration { .. } | Self::ExileCohortDeclaration { .. } | Self::SiegeBack => announced_x.unwrap_or(0) == 0,
            Self::Alternative { x_units: 0, .. } | Self::PrintedFace { x_units: 0, .. } => {
                announced_x.is_none()
            }
            Self::Alternative { .. } | Self::PrintedFace { .. } => announced_x.is_some(),
        }
    }
}


#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ChildRequest {
    pub source: ObjectRef,
    pub origin: Zone,
    pub limit: u32,
    pub authority: ChildAuthority,
}

pub struct ChildOffer {
    pub actor: SeatId,
    pub offer: Offer,
}


pub trait ChildSelectionsExt: Sized {
    fn from_declaration(declaration: &CostDeclaration) -> Self;
    fn matches(&self, declaration: &CostDeclaration) -> bool;
    fn is_empty(&self) -> bool;
}

impl ChildSelectionsExt for ChildSelections {
    fn from_declaration(declaration: &CostDeclaration) -> Self {
        Self {
            kicker_paid: declaration.kicker_paid,
            entwine_paid: declaration.entwine_paid,
            mode: declaration.mode,
            declared_modes: declaration.declared_modes.clone(),
            target_groups: declaration.target_groups.clone(),
            damage_shares: declaration.damage_shares.clone(),
            objects: declaration.objects.clone(),
            addons: declaration.addons.clone(),
            printed_symbol: declaration.printed_symbol,
        }
    }
    fn matches(&self, declaration: &CostDeclaration) -> bool {
        self.kicker_paid == declaration.kicker_paid
            && self.entwine_paid == declaration.entwine_paid
            && self.mode == declaration.mode
            && self.declared_modes == declaration.declared_modes
            && self.target_groups == declaration.target_groups
            && self.damage_shares == declaration.damage_shares
            && self.objects == declaration.objects
            && self.addons == declaration.addons
            && self.printed_symbol == declaration.printed_symbol
    }
    fn is_empty(&self) -> bool {
        !self.kicker_paid
            && !self.entwine_paid
            && self.mode.is_none()
            && self.declared_modes.is_empty()
            && self.target_groups.is_empty()
            && self.damage_shares.is_empty()
            && self.objects.is_empty()
            && self.addons.is_empty()
            && self.printed_symbol.is_none()
    }
}


pub trait ChildQuoteExt: Sized {
    fn mana(&self) -> ChildMana;
    fn cohort_exposure(&self) -> Option<EventId>;
    fn request(&self) -> ChildRequest;
    fn cipher_creation_event(
        &self,
        host: &dyn SchedulerFlowsHost,
        catalog: &Catalog,
        state: &State,
    ) -> Result<Option<EventId>, Error>;
    fn permits_foreign_exile_placement(
        &self,
        host: &dyn SchedulerFlowsHost,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        actor: SeatId,
    ) -> bool;
    fn validate_arrival(
        &self,
        host: &dyn SchedulerFlowsHost,
        catalog: &Catalog,
        state: &State,
        arrival: EventId,
        successor: ObjectRef,
    ) -> Result<(), Error>;
    fn parent_id(&self) -> StackId;
    fn matches_parent(&self, parent: &StackEntry) -> bool;
    fn permits_placement(
        &self,
        state: &State,
        object: &StackObject,
        declaration: &CostDeclaration,
    ) -> bool;
}

impl ChildQuoteExt for ChildQuote {
    fn mana(&self) -> ChildMana {
        self.mana
    }
    fn cohort_exposure(&self) -> Option<EventId> {
        match self.authority {
            ChildAuthority::Runestone { exposure, .. }
            | ChildAuthority::TopLibrary { exposure, .. } => Some(exposure),
            _ => None,
        }
    }
    fn request(&self) -> ChildRequest {
        ChildRequest {
            source: self.source,
            origin: self.origin,
            limit: self.limit,
            authority: self.authority,
        }
    }
    fn cipher_creation_event(
        &self,
        host: &dyn SchedulerFlowsHost,
        catalog: &Catalog,
        state: &State,
    ) -> Result<Option<EventId>, Error> {
        let ChildAuthority::Cipher { link, .. } = self.authority else { return Ok(None) };
        host.cipher_copy_creation_event(
            state, self.announcement, self.parent, self.actor, link.subject, self.source,
        )
            .ok_or_else(|| invalid_state("Cipher child lacks its exact copy creation"))
            .map(Some)
    }
    fn permits_foreign_exile_placement(
        &self,
        host: &dyn SchedulerFlowsHost,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        actor: SeatId,
    ) -> bool {
        self.source == source
            && self.actor == actor && self.origin == Zone::Exile
            && state.scheduler.pending.is_none()
            && match (self.authority, self.mana) {
                (ChildAuthority::SiegeDefeat { .. }, ChildMana::SiegeBack) =>
                    siege_back_is_exact(host, state, catalog, source, &self.ability),
                (ChildAuthority::TopLibrary { face, .. }, ChildMana::ExileCohortDeclaration { face: chosen }) =>
                    face == chosen,
                _ => false,
            }
            && stack(state).iter().any(|parent| {
                self.matches_parent(parent)
                    && check_parent(host, state, catalog, parent, self.request())
                        .is_ok_and(|proof| proof == Some((self.announcement, actor, self.mana)))
            })
    }
    fn validate_arrival(
        &self,
        host: &dyn SchedulerFlowsHost,
        catalog: &Catalog,
        state: &State,
        arrival: EventId,
        successor: ObjectRef,
    ) -> Result<(), Error> {
        let creation = self.cipher_creation_event(host, catalog, state)?;
        if !same_incarnation_step(self.source, successor)
            || creation.is_some_and(|event| event >= arrival
                || !events::event_at(state, arrival).is_some_and(|row| row.cause == Some(event)))
            || !events::departure(state, self.source).is_some_and(|d| {
                d.before.object == self.source
                    && d.before.origin == self.origin
                    && (d.before.owner == self.actor
                        || self.origin == Zone::Exile && self.mana.permits_foreign_exile())
                    && d.before.physical.is_none()
                        == matches!(self.authority, ChildAuthority::Cipher { .. })
                    && d.event == arrival
                    && d.arrival == successor
                    && d.destination == Zone::Stack
            })
            || !matches!(events::event_at(state, arrival).map(|row| &row.kind),
                Some(EventKind::ZoneChanged {origin, destination: Zone::Stack, to: Some(actual), ..})
                    if *origin == self.origin && *actual == successor)
        {
            return Err(invalid_state(
                "Child lost its exact private departure and public arrival",
            ));
        }
        Ok(())
    }
    fn parent_id(&self) -> StackId {
        self.parent
    }
    fn matches_parent(&self, parent: &StackEntry) -> bool {
        parent.id == self.parent
            && parent.targets_checked
            && parent.public_announcement == Some(self.announcement)
            && parent.instruction == self.instruction
    }
    fn permits_placement(
        &self,
        state: &State,
        object: &StackObject,
        declaration: &CostDeclaration,
    ) -> bool {
        turn(state).priority.is_none()
            && state.scheduler.passes.is_empty()
            && if let Some(exposure) = self.cohort_exposure() {
                stack(state).iter().any(|entry| {
                    self.matches_parent(entry) && holds_cohort_suffix(state, entry, exposure)
                })
            } else {
                stack(state)
                    .last()
                    .is_some_and(|entry| self.matches_parent(entry))
            }
            && object.controller == self.actor
            && object.program.ability.as_ref() == Some(&self.ability)
            && object
                .source
                .is_some_and(|spell| same_incarnation_step(self.source, spell))
            && declaration.cast_method == self.mana.method()
            && object.targets == self.targets
            && self.selections.matches(declaration)
            && declaration.resolution_parent == Some(self.parent)
            && declaration.play_permission.is_none()
            && declaration.announced_x == self.announced_x
            && self.mana.admits_x(self.announced_x)
    }
}

pub fn same_incarnation_step(prior: ObjectRef, spell: ObjectRef) -> bool {
    prior.id == spell.id && prior.incarnation.checked_add(1) == Some(spell.incarnation)
}

pub fn is_terminal_nonmodal(has_modes: bool, index: usize, instructions: usize) -> bool {
    !has_modes && index.checked_add(1) == Some(instructions)
}

fn terminal_instruction<'a>(
    catalog: &'a Catalog,
    ability: Option<&str>,
    index: usize,
) -> Result<(&'a Operation, crate::game::artifacts::InstructionPath), Error> {
    use crate::game::artifacts::instruction_path::{InstructionBranch, InstructionPath};
    let ability = ability
        .and_then(|id| catalog.ability(id))
        .ok_or_else(|| invalid_state("Resolving parent lost its authored ability"))?;
    if !is_terminal_nonmodal(ability.has_mode_shape(), index, ability.instructions.len()) {
        return Err(Error::unsupported(
            "resolution.child_cast",
            "resolving instruction",
            "requires a terminal nonmodal instruction",
        ));
    }
    let root = InstructionPath::flat(index)
        .ok_or_else(|| invalid_state("terminal cast has no authored instruction path"))?;
    match ability.terminal_optional_death_discover(index) {
        Some(discover) => Ok((discover, root.child(InstructionBranch::Optional, 0)
            .ok_or_else(|| invalid_state("terminal optional Discover has no authored child"))?)),
        None => Ok((&ability.instructions[index], root)),
    }
}

fn operation<'a>(catalog: &'a Catalog, ability: Option<&str>, index: usize) -> Result<&'a Operation, Error> {
    Ok(terminal_instruction(catalog, ability, index)?.0)
}

fn authority(
    host: &dyn SchedulerFlowsHost,
    catalog: &Catalog,
    state: &State,
    op: &Operation,
    parent: StackId,
    announcement: EventId,
    path: &crate::game::artifacts::InstructionPath,
    controller: SeatId,
    source: ObjectRef,
    origin: Zone,
    limit: u32,
) -> Option<SeatId> {
    match op {
        Operation::Discover {
            amount: crate::game::artifacts::quantity::AmountExpr::Fixed(n), ..
        } if u32::try_from(*n).ok() != Some(limit) => None,
        Operation::Discover { .. }
        | Operation::ShuffleTargetIntoLibraryThenOwnerDiscovers { .. }
            if origin == Zone::Exile =>
        {
            let seat = host.discover_authorized_exile_hit(state, parent, announcement, path, source, limit)?;
            (!matches!(op, Operation::Discover { .. }) || seat == controller).then_some(seat)
        }
        Operation::DungeonMadWizardLair
            if origin == Zone::Hand
                && limit == u32::MAX
                && host.venture_wizard_was_free_cast_source(state, parent, announcement, source) =>
        {
            Some(controller)
        }
        _ => None,
    }
}

fn declared_authority(
    host: &dyn SchedulerFlowsHost,
    state: &State,
    catalog: &Catalog,
    announcement: EventId,
    parent: StackId,
    controller: SeatId,
    ability: Option<&str>,
    cursor: usize,
    request: ChildRequest,
) -> Result<(SeatId, ChildMana), Error> {
    let invalid = || invalid_state("Child authority differs from the exact resolving parent");
    match request.authority {
        ChildAuthority::Existing => {
            let (op, path) = terminal_instruction(catalog, ability, cursor)?;
            let actor = authority(
                host,
                catalog,
                state,
                op,
                parent,
                announcement,
                &path,
                controller,
                request.source,
                request.origin,
                request.limit,
            )
            .ok_or_else(invalid)?;
            Ok((actor, ChildMana::Free))
        }
        ChildAuthority::DiscoverDeclaration { face } => {
            let (op, path) = terminal_instruction(catalog, ability, cursor)?;
            if !matches!(
                op,
                Operation::Discover { .. }
                    | Operation::ShuffleTargetIntoLibraryThenOwnerDiscovers { .. }
            ) {
                return Err(invalid());
            }
            let actor = authority(
                host,
                catalog,
                state,
                op,
                parent,
                announcement,
                &path,
                controller,
                request.source,
                request.origin,
                request.limit,
            )
            .ok_or_else(invalid)?;
            Ok((actor, ChildMana::FreeDeclaration { face }))
        }
        ChildAuthority::WizardDeclaration { face } => {
            let (op, path) = terminal_instruction(catalog, ability, cursor)?;
            if !matches!(op, Operation::DungeonMadWizardLair) {
                return Err(invalid());
            }
            let actor = authority(
                host, catalog, state, op, parent, announcement, &path, controller,
                request.source, request.origin, request.limit,
            ).ok_or_else(invalid)?;
            Ok((actor, ChildMana::FreeDeclaration { face }))
        }
        ChildAuthority::BoundedHand => {
            let op = operation(catalog, ability, cursor)?;
            if !host.bounded_hand_cast_permits_child(
                state,
                catalog,
                op,
                controller,
                announcement,
                request.source,
                request.origin,
                request.limit,
                request.authority,
            ) {
                return Err(invalid());
            }
            Ok((controller, ChildMana::Free))
        }
        ChildAuthority::SiegeDefeat { arrival }
            if cursor == 0
                && request.origin == Zone::Exile
                && request.limit == u32::MAX
                && super::siege::valid_cast_parent(
                    host, state, catalog, announcement, parent, controller, request.source, arrival,
                ) =>
        {
            Ok((controller, ChildMana::SiegeBack))
        }
        ChildAuthority::Suspend
            if cursor == 0
                && request.origin == Zone::Exile
                && request.limit == u32::MAX
                && super::suspend::valid_cast_parent(
                    host,
                    state,
                    catalog,
                    announcement,
                    request.source,
                    controller,
                ) =>
        {
            Ok((controller, ChildMana::Free))
        }
        ChildAuthority::TopLibrary { exposure, face }
            if cursor == 0 && matches!(request.origin, Zone::Library | Zone::Exile)
                && super::top_library_cast::valid_child(
                    host, state, catalog, parent, announcement, controller, exposure, request, face,
                ) =>
        {
            let mana = if request.origin == Zone::Exile {
                ChildMana::ExileCohortDeclaration { face }
            } else {
                ChildMana::TopLibraryDeclaration { face }
            };
            Ok((controller, mana))
        }
        ChildAuthority::Runestone { exposure, face, method, symbol }
            if cursor == 0 && request.origin == Zone::Exile && request.limit == u32::MAX =>
        {
            let price = super::runestone::printed_cast_price(
                host,
                state,
                catalog,
                parent,
                announcement,
                controller,
                exposure,
                request.source,
                face,
                method,
                symbol,
            )?;
            Ok((controller, price))
        }
        ChildAuthority::Cascade { scan }
            if cursor == 0
                && request.origin == Zone::Exile
                && ability == Some(super::cascade::PROGRAM)
                && super::cascade::valid_child(
                    host,
                    state,
                    catalog,
                    announcement,
                    parent,
                    controller,
                    scan,
                    request,
                ) =>
        {
            Ok((controller, ChildMana::Free))
        }
        ChildAuthority::Cipher { link, damage }
            if cursor == 0
                && request.origin == Zone::Exile
                && request.limit == u32::MAX
                && host.cipher_valid_child(
                    state,
                    catalog,
                    announcement,
                    parent,
                    controller,
                    link,
                    damage,
                    request.source,
                ) =>
        {
            Ok((controller, ChildMana::Free))
        }
        ChildAuthority::Miracle { reveal }
            if cursor == 0 && request.origin == Zone::Hand && request.limit == u32::MAX =>
        {
            let price = super::miracle::child_price(
                host,
                state,
                catalog,
                announcement,
                parent,
                controller,
                reveal,
                request.source,
                ability,
            )
            .ok_or_else(invalid)?;
            Ok((controller, price))
        }
        _ => Err(invalid()),
    }
}

fn check_parent(
    host: &dyn SchedulerFlowsHost,
    state: &State,
    catalog: &Catalog,
    parent: &StackEntry,
    request: ChildRequest,
) -> Result<Option<(EventId, SeatId, ChildMana)>, Error> {
    let live_parent = match request.authority {
        ChildAuthority::TopLibrary { exposure, .. } => {
            holds_cohort_suffix(state, parent, exposure)
                && super::top_library_cast::child_is_available(state, exposure, request.source)
        }
        ChildAuthority::Runestone { exposure, .. } => {
            holds_runestone_suffix(state, parent, exposure)
                && super::runestone::unspent(state, exposure, request.source)
        }
        _ => stack(state).last() == Some(parent),
    };
    let copied_parent_is_bound = matches!(request.authority, ChildAuthority::Runestone { .. }
        | ChildAuthority::TopLibrary { .. })
        || (matches!(request.authority, ChildAuthority::WizardDeclaration { .. } | ChildAuthority::Existing)
            && parent.object.source.is_some_and(|source|
                host.venture_wizard_disclosed_copy(state, catalog, parent, source)));
    if catalog.schema_version() != 6
        || !host.uses_native_prepayment_placement(state)
        || !events::has_event_time(state)
        || !parent.targets_checked
        || !live_parent
        || turn(state).priority.is_some()
        || !state.scheduler.passes.is_empty()
        || (parent.is_copy && !copied_parent_is_bound)
        || !parent.reflexive_body.is_empty()
        || parent
            .paid_cost
            .as_ref()
            .is_some_and(|p| !p.declaration.splice_paid.is_empty())
        || parent.previous_effect_result.is_some()
        || parent.object.kind == StackKind::Spell
            && host.spell_default_destination(catalog, parent)? == Zone::Battlefield
    {
        return Err(Error::unsupported(
            "resolution.child_cast",
            "resolving parent",
            "unsupported resolution cursor or timing profile",
        ));
    }
    host.validate_public_announcement(catalog, state, parent)?;
    let announcement = parent
        .public_announcement
        .ok_or_else(|| invalid_state("No committed parent announcement"))?;
    let (actor, mana) = declared_authority(
        host,
        state,
        catalog,
        announcement,
        parent.id,
        parent.object.controller,
        parent.object.program.ability.as_deref(),
        parent.instruction,
        request,
    )?;
    if matches!(request.authority, ChildAuthority::Existing | ChildAuthority::WizardDeclaration { .. })
        && matches!(
            operation(
                catalog,
                parent.object.program.ability.as_deref(),
                parent.instruction
            )?,
            Operation::DungeonMadWizardLair
        )
    {
        host.venture_wizard_validate_free_cast(state, catalog, parent, request.source)?;
    }
    if state.object(request.source)?.zone != request.origin || !state.player(actor)?.in_game {
        return Err(invalid_state("Child source or player changed"));
    }
    if host.stack_has_split_second(catalog, state)
        || host.granted_split_second_active(catalog, state, parent)
    {
        return Ok(None);
    }
    Ok(Some((announcement, actor, mana)))
}

fn sealed_quote(
    parent: &StackEntry,
    request: ChildRequest,
    announcement: EventId,
    actor: SeatId,
    mana: ChildMana,
    p: &ChildProposal,
) -> Result<ChildQuote, Error> {
    let Action::Cast { ability, .. } = &p.offer.action else {
        return Err(invalid_state("Child quote is not a spell"));
    };
    Ok(ChildQuote {
        parent: parent.id,
        announcement,
        instruction: parent.instruction,
        actor,
        source: request.source,
        origin: request.origin,
        limit: request.limit,
        ability: ability.clone(),
        price: p.price,
        spent: p.spend,
        authority: request.authority,
        mana,
        announced_x: p.announced_x,
        targets: p.targets.clone(),
        selections: p.selections.clone(),
        default_destination: p.default_destination,
    })
}

pub fn declare(
    host: &dyn SchedulerFlowsHost,
    state: &State,
    catalog: &Catalog,
    parent: &StackEntry,
    request: ChildRequest,
) -> Result<Option<ChildOffer>, Error> {
    let Some((_, actor, mana)) = check_parent(host, state, catalog, parent, request)? else {
        return Ok(None);
    };
    Ok(host.child_cast_declared_offer(
        state,
        catalog,
        actor,
        request.source,
        request.limit,
        &mana,
    )?
    .map(|offer| ChildOffer { actor, offer }))
}

pub fn quote_declared(
    host: &dyn SchedulerFlowsHost,
    state: &State,
    catalog: &Catalog,
    parent: &StackEntry,
    request: ChildRequest,
    prefix: &Selection,
) -> Result<PaymentQuote, Error> {
    let Some((_, actor, mana)) = check_parent(host, state, catalog, parent, request)? else {
        return Err(invalid_state("Child declaration is no longer available"));
    };
    let offer = host.child_cast_declared_offer(
        state,
        catalog,
        actor,
        request.source,
        request.limit,
        &mana,
    )?
    .ok_or_else(|| invalid_state("Child declaration is no longer available"))?;
    host.validate_reply(catalog, &offer, prefix, ReplyCompleteness::Prefix)?;
    host.quote_payment_for_window(catalog, state, actor, &offer, prefix, Some(mana))
}

pub fn cast_declared(
    host: &dyn SchedulerFlowsHost,
    state: &mut State,
    catalog: &Catalog,
    parent: &StackEntry,
    request: ChildRequest,
    selection: &Selection,
    grant: &NativeDecisionReceipt,
) -> Result<(), Error> {
    let Some((announcement, actor, mana)) = check_parent(host, state, catalog, parent, request)? else {
        return Err(invalid_state("Child declaration is no longer available"));
    };
    let offer = host.child_cast_declared_offer(
        state,
        catalog,
        actor,
        request.source,
        request.limit,
        &mana,
    )?
    .ok_or_else(|| invalid_state("Child declaration is no longer available"))?;
    if !host.seals_child_reply(state, grant, actor, &offer.choices, selection)
        || matches!(
            request.authority,
            ChildAuthority::Suspend
                | ChildAuthority::SiegeDefeat { .. }
                | ChildAuthority::DiscoverDeclaration { .. }
                | ChildAuthority::WizardDeclaration { .. }
                | ChildAuthority::BoundedHand
                | ChildAuthority::Runestone { .. }
                | ChildAuthority::TopLibrary { .. }
                | ChildAuthority::Cascade { .. }
                | ChildAuthority::Miracle { .. }
        ) && !grant.matches_child_action(&offer.action)
        || request.authority == ChildAuthority::Existing
            && matches!(
                operation(
                    catalog,
                    parent.object.program.ability.as_deref(),
                    parent.instruction
                )?,
                Operation::Discover { .. }
                    | Operation::ShuffleTargetIntoLibraryThenOwnerDiscovers { .. }
            )
            && !grant.matches_child_action(&offer.action)
    {
        return Err(invalid_state(
            "Child declaration differs from the authenticated scheduler reply",
        ));
    }
    host.validate_reply(
        catalog,
        &offer,
        selection,
        ReplyCompleteness::Complete,
    )?;
    let p = host.child_cast_selected(
        state,
        catalog,
        actor,
        request.source,
        request.limit,
        &mana,
        selection,
    )?
    .ok_or_else(|| invalid_state("Child no longer has a payable legal declaration"))?;
    let q = sealed_quote(parent, request, announcement, actor, mana, &p)?;
    commit(host, state, catalog, parent, q, p)
}

fn proposal(
    host: &dyn SchedulerFlowsHost,
    state: &State,
    catalog: &Catalog,
    parent: &StackEntry,
    source: ObjectRef,
    origin: Zone,
    limit: u32,
) -> Result<Option<(ChildQuote, ChildProposal)>, Error> {
    let request = ChildRequest {
        source,
        origin,
        limit,
        authority: ChildAuthority::Existing,
    };
    let Some((announcement, actor, mana)) = check_parent(host, state, catalog, parent, request)? else {
        return Ok(None);
    };
    let Some(p) = host.child_cast_propose(state, catalog, actor, source, limit)?
    else {
        return Ok(None);
    };
    Ok(Some((
        sealed_quote(parent, request, announcement, actor, mana, &p)?,
        p,
    )))
}

pub fn quote(
    host: &dyn SchedulerFlowsHost,
    state: &State,
    catalog: &Catalog,
    parent: &StackEntry,
    source: ObjectRef,
    origin: Zone,
    limit: u32,
) -> Result<Option<ChildQuote>, Error> {
    Ok(proposal(host, state, catalog, parent, source, origin, limit)?.map(|(q, _)| q))
}

pub fn available(
    host: &dyn SchedulerFlowsHost,
    state: &State,
    catalog: &Catalog,
    parent: &StackEntry,
    source: ObjectRef,
    origin: Zone,
    limit: u32,
) -> Result<bool, Error> {
    Ok(quote(host, state, catalog, parent, source, origin, limit)?.is_some())
}

pub fn cast(
    host: &dyn SchedulerFlowsHost,
    state: &mut State,
    catalog: &Catalog,
    parent: &StackEntry,
    source: ObjectRef,
    origin: Zone,
    limit: u32,
    selection: &Selection,
) -> Result<(), Error> {
    if !selection.choices.is_empty()
        || state.scheduler.pending.is_some()
        || state.scheduler.next_decision == 0
    {
        return Err(invalid_state(
            "Child requires the accepted private resolution reply",
        ));
    }
    let (q, p) = proposal(host, state, catalog, parent, source, origin, limit)?
        .ok_or_else(|| invalid_state("Child cast no longer available"))?;
    commit(host, state, catalog, parent, q, p)
}

fn commit(
    host: &dyn SchedulerFlowsHost,
    state: &mut State,
    catalog: &Catalog,
    parent: &StackEntry,
    q: ChildQuote,
    p: ChildProposal,
) -> Result<(), Error> {
    if state.scheduler.pending.is_some() || state.scheduler.next_decision == 0 {
        return Err(invalid_state(
            "Child requires a consumed scheduler decision",
        ));
    }
    let decision = DecisionId(state.scheduler.next_decision);
    if events::events_after(state, q.announcement).iter().any(|event| {
        matches!(&event.kind,
            EventKind::Scheduler(SchedulerEvent::ResolutionCastCommitted { decision: prior, quote, .. })
                if *prior == decision || quote.parent == q.parent
                    && (q.cohort_exposure().is_none() || quote.cohort_exposure() != q.cohort_exposure()
                        || quote.source == q.source))
    }) {
        return Err(invalid_state("The parent or decision has already cast a child"));
    }
    let paid = host.child_cast_commit(state, catalog, q.actor, &p, &q)?;
    if paid.as_ref().is_none_or(|paid| {
        paid.mana_spent != q.spent
            || paid.announced_source != q.source
            || paid.declaration.announced_x != q.announced_x
            || paid.declaration.cast_method != q.mana.method()
            || !q.selections.matches(&paid.declaration)
            || q.default_destination.is_some_and(|zone| paid.default_destination != Some(zone))
    }) {
        return Err(invalid_state("Child payment changed during commitment"));
    }
    let child = stack(state)
        .last()
        .ok_or_else(|| invalid_state("Child lost its placement"))?
        .id;
    let Some((spell, ancestors)) = stack(state).split_last() else {
        return Err(invalid_state("Child lost its parent"));
    };
    let checked_parent = if let Some(exposure) = q.cohort_exposure() {
        let Some(index) = ancestors.iter().position(|candidate| candidate == parent) else {
            return Err(invalid_state("Cohort child lost its parent"));
        };
        checked_suffix(state, parent, exposure, &ancestors[index + 1..])
    } else {
        ancestors.last() == Some(parent)
    };
    if !checked_parent
        || spell.id != child
        || spell.object.kind != StackKind::Spell
        || spell.targets_checked
    {
        return Err(invalid_state(
            "Unexpected additional placement during child cast",
        ));
    }
    let cast = spell
        .action_announcement
        .ok_or_else(|| invalid_state("Child cast receipt missing"))?;
    let suspend_creature = q.authority == ChildAuthority::Suspend
        && catalog.card_for_ability(&q.ability).is_some_and(|definition|
            definition.has_type(crate::game::artifacts::CardType::Creature));
    let record = SchedulerEvent::ResolutionCastCommitted {
        child,
        decision,
        revision: state.revision(),
        quote: Box::new(q),
    };
    let receipt = host.emit_caused_event(state, cast, EventKind::Scheduler(record))?;
    if suspend_creature {
        host.install_suspend_creature_haste(state, catalog, receipt)?;
    }
    Ok(())
}

/// Resolve the actual Suspend child and its cast, including after battlefield entry.
pub fn suspend_creature_cast(
    host: &dyn SchedulerFlowsHost,
    state: &State,
    catalog: &Catalog,
    receipt: EventId,
) -> Result<Option<(EventId, ObjectRef, SeatId)>, Error> {
    let invalid = || invalid_state("Suspend haste lacks its authorized creature cast");
    let row = events::event_at(state, receipt).ok_or_else(invalid)?;
    let EventKind::Scheduler(SchedulerEvent::ResolutionCastCommitted { quote, .. }) = &row.kind
    else { return Err(invalid()); };
    let cast = row.cause.ok_or_else(invalid)?;
    let Some(EventKind::SpellCast { seat, source, origin: Zone::Exile, ability, facts: Some(facts), .. }) =
        events::event_at(state, cast).map(|event| &event.kind)
    else { return Err(invalid()); };
    if cast >= receipt || quote.authority != ChildAuthority::Suspend || quote.mana != ChildMana::Free
        || quote.origin != Zone::Exile || quote.actor != *seat || quote.ability != *ability
        || !same_incarnation_step(quote.source, *source) || facts.reference != *source
        || facts.zone != Zone::Stack || facts.controller != *seat
        || !super::suspend::valid_cast_parent(host, state, catalog, quote.announcement, quote.source, quote.actor)
    {
        return Err(invalid());
    }
    Ok(facts.has_type(crate::game::artifacts::CardType::Creature).then_some((cast, *source, *seat)))
}

fn committed<'a>(
    state: &'a State,
    child: &StackEntry,
) -> Option<(EventId, DecisionId, u64, &'a ChildQuote)> {
    let cast = child.action_announcement?;
    let mut receipts = events::events_after(state, cast).iter().filter_map(|row| {
        if let EventKind::Scheduler(SchedulerEvent::ResolutionCastCommitted {
            child: id,
            decision,
            revision,
            quote,
        }) = &row.kind
            && *id == child.id
            && row.cause == Some(cast)
        {
            Some((row.id, *decision, *revision, quote.as_ref()))
        } else {
            None
        }
    });
    let result = receipts.next()?;
    receipts.next().is_none().then_some(result)
}

fn checked_suffix(
    state: &State,
    parent: &StackEntry,
    exposure: EventId,
    suffix: &[StackEntry],
) -> bool {
    let quota = super::top_library_cast::quota(state, exposure).unwrap_or(2);
    suffix.len() <= quota
        && suffix.windows(2).all(|pair| pair[0].id < pair[1].id)
        && suffix.iter().all(|child| {
            child.id > parent.id
                && child.object.kind == StackKind::Spell
                && !child.targets_checked
                && committed(state, child).is_some_and(|(_, _, _, quote)| {
                    quote.matches_parent(parent) && quote.cohort_exposure() == Some(exposure)
                })
        })
}

pub fn holds_runestone_suffix(
    state: &State,
    parent: &StackEntry,
    exposure: EventId,
) -> bool {
    super::top_library_cast::quota(state, exposure).is_none()
        && holds_cohort_suffix(state, parent, exposure)
}

pub fn holds_cohort_suffix(
    state: &State,
    parent: &StackEntry,
    exposure: EventId,
) -> bool {
    stack(state)
        .iter()
        .position(|candidate| candidate == parent)
        .is_some_and(|index| checked_suffix(state, parent, exposure, &stack(state)[index + 1..]))
}

pub fn spent_runestone_source(state: &State, exposure: EventId, source: ObjectRef) -> bool {
    events::events_after(state, exposure).iter().any(|event| {
        matches!(&event.kind, EventKind::Scheduler(SchedulerEvent::ResolutionCastCommitted { quote, .. })
            if quote.source == source && quote.cohort_exposure() == Some(exposure))
    })
}

pub fn is_closed_cohort_parent(state: &State, parent: &StackEntry) -> bool {
    let Some((_, _, _, quote)) = stack(state)
        .last()
        .and_then(|child| committed(state, child))
    else {
        return false;
    };
    let Some(exposure) = quote.cohort_exposure() else {
        return false;
    };
    holds_cohort_suffix(state, parent, exposure)
        && cohort_close(state, parent.id, exposure, exposure).is_some_and(
            |closed| {
                events::event_time(state, closed)
                    .is_some_and(|time| time.revision == state.revision())
            },
        )
}

pub fn is_parent(state: &State, entry: &StackEntry) -> bool {
    let [.., parent, child] = stack(state) else {
        return false;
    };
    parent == entry
        && !child.targets_checked
        && child.object.kind == StackKind::Spell
        && committed(state, child).is_some_and(|(_, decision, revision, q)| {
            decision.0 == state.scheduler.next_decision
                && revision == state.revision()
                && q.cohort_exposure().is_none()
                && q.matches_parent(parent)
        })
}

pub fn accepted(state: &State, entry: &StackEntry, grant: &NativeDecisionReceipt) -> bool {
    stack(state)
        .last()
        .and_then(|child| committed(state, child))
        .is_some_and(|(_, decision, revision, q)| {
            q.matches_parent(entry)
                && q.actor == grant.actor()
                && decision == grant.decision()
                && revision == grant.revision()
        })
}

/// A saved decision cannot be replayed as two children, or survive as a
/// priority grant. This is checked even after a child has left the stack.
pub fn validate_history(host: &dyn SchedulerFlowsHost, state: &State, catalog: &Catalog) -> Result<(), Error> {
    use std::collections::BTreeSet;
    let mut decisions = BTreeSet::new();
    let mut parents = BTreeSet::new();
    let mut played = BTreeSet::new();
    let mut children = BTreeSet::new();
    for row in events::journal(state) {
        let EventKind::Scheduler(SchedulerEvent::ResolutionCastCommitted {
            child,
            decision,
            revision,
            quote: q,
        }) = &row.kind
        else {
            continue;
        };
        let fail = || invalid_state("Invalid resolving cast history");
        let at = row.cause.ok_or_else(fail)?;
        let Some(EventKind::SpellCast {
            seat,
            source,
            origin,
            ability,
            spent,
            kicker_paid,
            announced_x,
            addons,
            default_destination,
            targets,
            ..
        }) = events::event_at(state, at).map(|event| &event.kind)
        else {
            return Err(fail());
        };
        let parent = events::event_at(state, q.announcement).ok_or_else(fail)?;
        let EventKind::Scheduler(SchedulerEvent::StackAdded {
            stack,
            controller,
            disclosure: Some(info),
        }) = &parent.kind
        else {
            return Err(fail());
        };
        let definition = catalog.card_for_ability(ability).ok_or_else(fail)?;
        let parent_ability = info.program.ability.as_deref().ok_or_else(fail)?;
        if ((!matches!(q.authority, ChildAuthority::Cascade { .. })
                && catalog.card_for_ability(parent_ability).is_none_or(|def|def.id!=info.program.card))
                || (matches!(q.authority, ChildAuthority::Cascade { .. })
                    && parent_ability != super::cascade::PROGRAM))
            || if q.mana == ChildMana::SiegeBack {
                !host.siege_back_spell(definition).is_some_and(|spell| spell.id == *ability)
            } else if q.mana.is_printed_face() {
                !host.resolution_paid_spell_faces(definition).iter().any(
                    |(face, spell, _, method)| *face == q.mana.face()
                        && spell.id == *ability && *method == q.mana.method(),
                )
            } else if matches!(q.mana, ChildMana::FreeDeclaration { .. } | ChildMana::TopLibraryDeclaration { .. }
                | ChildMana::ExileCohortDeclaration { .. }) {
                !host.resolution_spell_faces(definition).iter().any(
                    |(face, spell, _)| *face == q.mana.face() && spell.id == *ability,
                )
            } else {
                definition.spell_ability().is_none_or(|spell| spell.id != *ability)
                    || definition.layout != crate::game::artifacts::CardLayout::Single
                    || definition.secondary_face.is_some()
                    || definition.has_type(crate::game::artifacts::CardType::Land)
            }
            || !events::events_after(state,parent.id).iter().take_while(|r|r.id<at).any(|r|
                matches!(&r.kind,EventKind::Scheduler(SchedulerEvent::SpellPlaced{stack,actor,source:placed})
                    if *stack==*child && actor==seat && placed==source
                        && r.cause.is_some_and(|arrival| arrival > parent.id && arrival < r.id
                            && q.validate_arrival(host, catalog, state, arrival, *source).is_ok())))
        { return Err(fail()) }
        if let ChildAuthority::TopLibrary { exposure, .. } = q.authority
            && (exposure >= at || !super::top_library_cast::quota(state, exposure).is_some_and(|quota|
                exposed_children(state, exposure, Some(row.id)).count() < quota)
                || super::top_library_cast::sealed_close(state, q.parent, exposure, exposure)
                    .is_some_and(|close| close <= row.id)
                || !super::top_library_cast::historical_election_allows(state, exposure, q.source, row.id))
        {
            return Err(fail());
        }
        let normal = q.cohort_exposure().is_none();
        let once = if normal {
            parents.insert(q.parent)
        } else {
            played.insert((q.parent, q.source))
        };
        if catalog.schema_version() != 6
            || !host.uses_native_prepayment_placement(state)
            || decision.0 == 0
            || decision.0 > state.scheduler.next_decision
            || !decisions.insert(decision.0)
            || !once
            || !children.insert(*child)
            || q.parent != *stack
            || *child <= q.parent
            || child.0 > state.scheduler.next_stack
            || q.announcement >= at
            || at >= row.id
            || *revision > state.revision()
            || !events::event_time(state, at).is_some_and(|time| {
                time.revision == *revision && events::event_time(state, row.id) == Some(time)
            })
            || q.ability != *ability
            || *origin != q.origin
            || *seat != q.actor
            || *spent != q.spent
            || *targets != q.targets
            || *kicker_paid != q.selections.kicker_paid
            || *announced_x != q.announced_x
            || addons != &q.selections.addons
            || q.default_destination.is_some_and(|zone| *default_destination != Some(zone))
            || q.mana.printed_symbol() != q.selections.printed_symbol
            || !q.mana.admits_x(q.announced_x)
            || !same_incarnation_step(q.source, *source)
            || !price_matches(q.price, q.spent)
            || host.printed_mana_value(definition) > q.limit
            || declared_authority(
                host,
                state,
                catalog,
                q.announcement,
                q.parent,
                *controller,
                info.program.ability.as_deref(),
                q.instruction,
                q.request(),
            )? != (q.actor, q.mana)
            || !events::events_after(state, at)
                .iter()
                .take_while(|e| e.id < row.id)
                .any(|e| {
                    e.cause == Some(at)
                        && matches!(&e.kind,EventKind::Scheduler(SchedulerEvent::StackAdded{
                    stack,controller,disclosure:Some(child_info)
                }) if *stack==*child && *controller==q.actor && child_info.source==*source
                    && child_info.program.ability.as_ref()==Some(ability))
                })
            || !parent_history_matches(state, q, row.id, *revision, *controller, info.source)
        {
            return Err(fail());
        }
        if q.mana.is_printed_face() {
            let mut symbols = events::events_after(state, q.announcement).iter()
                .take_while(|event| event.id < at)
                .filter_map(|event| match &event.kind {
                    EventKind::PrintedManaSymbolPaid { spell, actor, ability: program, payment }
                        if spell == source && *actor == q.actor && program == ability => Some(*payment),
                    _ => None,
                });
            if symbols.next() != q.selections.printed_symbol || symbols.next().is_some()
                || q.default_destination.is_none() && (q.mana.method() != CastMethod::Printed
                    || q.selections.printed_symbol.is_some() || !q.selections.objects.is_empty()
                    || !q.selections.addons.is_empty())
            {
                return Err(fail());
            }
            let paid_objects = &q.selections.objects;
            let mut chosen = std::collections::BTreeSet::new();
            for choice in paid_objects {
                if !chosen.insert((choice.slot, choice.occurrence, choice.object)) {
                    return Err(fail());
                }
                let moved = events::departure(state, choice.object).is_some_and(|receipt| {
                    receipt.event < at && events::event_time(state, receipt.event) == events::event_time(state, at)
                        && match &receipt.cause {
                            events::DepartureCause::SelectedPaidCost { payer, ability: program, cost_slot, occurrence, .. } =>
                                *payer == q.actor && program == ability && *cost_slot == choice.slot && *occurrence == choice.occurrence,
                            events::DepartureCause::PaidCost { payer, ability: program, cost_slot, .. } =>
                                *payer == q.actor && program == ability && *cost_slot == choice.slot && choice.occurrence == 0,
                            _ => false,
                        }
                });
                let tapped = events::events_after(state, q.announcement).iter().take_while(|event| event.id < at).any(|event| {
                    events::event_time(state, event.id) == events::event_time(state, at)
                        && host.validate_selected_tap_payment_event(
                            state, event.id, choice.object, q.actor, ability, choice.slot, choice.occurrence,
                        ).is_ok()
                });
                if !moved && !tapped {
                    return Err(fail());
                }
            }
        }
        if (matches!(q.authority, ChildAuthority::DiscoverDeclaration { .. })
            || q.authority == ChildAuthority::Existing
                && q.origin == Zone::Exile
                && !q.targets.is_empty())
            && !host.discover_validates_declared_settlement(state, q.parent, q.source, q.limit, row.id)
        {
            return Err(fail());
        }
        if q.origin == Zone::Command
            && !matches!(parent.cause.and_then(|id|events::event_at(state,id)).map(|e|&e.kind),
            Some(EventKind::Damage{source,target:events::DamageTarget::Player(_),combat:true,dealt:1..,..})
                if source.object==Some(info.source))
        {
            return Err(fail());
        }
    }
    for item in super::stack(state) {
        if children.contains(&item.id)
            != item
                .paid_cost
                .as_ref()
                .is_some_and(|paid| paid.declaration.resolution_parent.is_some())
        {
            return Err(invalid_state("Child history and active cast disagree"));
        }
    }
    Ok(())
}

fn siege_back_is_exact(host: &dyn SchedulerFlowsHost, state: &State, catalog: &Catalog, source: ObjectRef, ability: &str) -> bool {
    state
        .object(source)
        .ok()
        .filter(|card| card.physical.is_some() && !card.face_down)
        .and_then(|card| catalog.card(&card.definition))
        .and_then(|def| host.siege_back_spell(def))
        .is_some_and(|back| back.id == ability)
}

pub fn validates_foreign_resolution_cast(
    host: &dyn SchedulerFlowsHost,
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    actor: SeatId,
) -> bool {
    let mut entries = stack(state)
        .iter()
        .filter(|entry| entry.object.source == Some(source));
    let Some(child) = entries.next() else {
        return false;
    };
    if entries.next().is_some()
        || child.object.kind != StackKind::Spell
        || child.object.controller != actor
        || !child.paid_cost.as_ref().is_some_and(|paid| paid.payer == actor)
    {
        return false;
    }
    committed(state, child).is_some_and(|(_, _, _, quote)| {
        (matches!(quote.authority, ChildAuthority::SiegeDefeat { .. })
            && quote.mana == ChildMana::SiegeBack
            && siege_back_is_exact(host, state, catalog, source, &quote.ability)
            || matches!(quote.authority, ChildAuthority::TopLibrary { .. })
                && matches!(quote.mana, ChildMana::ExileCohortDeclaration { .. }))
            && events::departure(state, quote.source).is_some_and(|departure| {
                quote
                    .validate_arrival(host, catalog, state, departure.event, source)
                    .is_ok()
            })
            && validate_receipt(host, state, catalog, child, Zone::Exile).is_ok()
    })
}

pub fn is_cipher_child(state: &State, child: &StackEntry) -> bool {
    committed(state, child)
        .is_some_and(|(_, _, _, quote)| matches!(quote.authority, ChildAuthority::Cipher { .. }))
}

pub fn validate_receipt(
    host: &dyn SchedulerFlowsHost,
    state: &State,
    catalog: &Catalog,
    child: &StackEntry,
    origin: Zone,
) -> Result<(), Error> {
    let fail = || invalid_state("Child cast does not match a committed resolving instruction");
    let (at, decision, revision, q) = committed(state, child).ok_or_else(fail)?;
    let source = child.object.source.ok_or_else(fail)?;
    let paid = child.paid_cost.as_ref().ok_or_else(fail)?;
    let cast = child.action_announcement.ok_or_else(fail)?;
    let added = child.public_announcement.ok_or_else(fail)?;
    let Some(EventKind::Scheduler(SchedulerEvent::StackAdded {
        stack: parent,
        controller,
        disclosure: Some(parent_info),
    })) = events::event_at(state, q.announcement).map(|e| &e.kind)
    else {
        return Err(fail());
    };
    let printed = catalog.card(&child.object.program.card).ok_or_else(fail)?;
    let time = events::event_time(state, at).ok_or_else(fail)?;
    if catalog.schema_version() != 6
        || !host.uses_native_prepayment_placement(state)
        || *parent != q.parent
        || q.parent >= child.id
        || q.announcement >= cast
        || cast >= added
        || added >= at
        || origin != q.origin
        || !same_incarnation_step(q.source, source)
        || host.face_state(state, source).ok() != Some(q.mana.face())
        || q.actor != child.object.controller
        || q.ability != paid.ability
        || paid.declaration.resolution_parent != Some(*parent)
        || q.spent != paid.mana_spent
        || q.source != paid.announced_source
        || paid.declaration.announced_x != q.announced_x
        || paid.declaration.cast_method != q.mana.method()
        || !q.selections.matches(&paid.declaration)
        || q.default_destination.is_some_and(|zone| paid.default_destination != Some(zone))
        || !q.mana.admits_x(q.announced_x)
        || !paid.declaration.splice_paid.is_empty()
        || child.object.program.ability.as_ref() != Some(&q.ability)
        || decision.0 == 0
        || decision.0 > state.scheduler.next_decision
        || time.revision != revision
        || revision > state.revision()
        || events::event_time(state, cast) != Some(time)
        || host.printed_mana_value(printed) > q.limit
        || declared_authority(
            host,
            state,
            catalog,
            q.announcement,
            *parent,
            *controller,
            parent_info.program.ability.as_deref(),
            q.instruction,
            q.request(),
        )? != (q.actor, q.mana)
        || !price_matches(q.price, q.spent)
    {
        return Err(fail());
    }
    if !parent_history_matches(state, q, at, revision, *controller, parent_info.source) {
        return Err(fail());
    }
    Ok(())
}

fn cohort_close(state: &State, parent: StackId, exposure: EventId, after: EventId) -> Option<EventId> {
    if super::top_library_cast::quota(state, exposure).is_some() {
        super::top_library_cast::sealed_close(state, parent, exposure, after)
    } else {
        super::runestone::sealed_close(state, parent, exposure, after)
    }
}

pub fn exposed_children(
    state: &State, exposure: EventId, through: Option<EventId>,
) -> impl Iterator<Item = ObjectRef> + '_ {
    events::events_after(state, exposure).iter().take_while(move |row|
        through.is_none_or(|bound| row.id < bound)).filter_map(move |row| match &row.kind {
        EventKind::Scheduler(SchedulerEvent::ResolutionCastCommitted { quote, .. })
            if quote.cohort_exposure() == Some(exposure) => Some(quote.source),
        _ => None,
    })
}

fn parent_history_matches(
    state: &State,
    q: &ChildQuote,
    after: EventId,
    revision: u64,
    controller: SeatId,
    source: ObjectRef,
) -> bool {
    let close = match q.cohort_exposure() {
        Some(exposure) => match cohort_close(state, q.parent, exposure, after) {
            Some(event) => Some(event),
            None => {
                let pending = if super::top_library_cast::quota(state, exposure).is_some() {
                    super::top_library_cast::pending_parent(state, exposure, q.parent)
                } else {
                    super::runestone::pending_parent(state, exposure, q.parent)
                };
                return pending && stack(state).iter().any(|parent| {
                    q.matches_parent(parent) && holds_cohort_suffix(state, parent, exposure)
                });
            }
        },
        None => None,
    };
    let mut conclusions = events::events_after(state, q.announcement)
        .iter()
        .filter_map(|row| match &row.kind {
            EventKind::Scheduler(SchedulerEvent::StackConcluded { conclusion })
                if conclusion.stack == q.parent =>
            {
                Some((row, conclusion))
            }
            _ => None,
        });
    let Some((row, conclusion)) = conclusions.next() else {
        return false;
    };
    conclusions.next().is_none()
        && row.id > close.unwrap_or(after)
        && (close.is_some() || events::event_time(state, row.id).is_some_and(|time| time.revision == revision))
        && conclusion.announcement == Some(q.announcement)
        && conclusion.controller == controller
        && conclusion.source == Some(source)
        && row.cause.is_some_and(|id| {
            id > close.unwrap_or(after)
                && matches!(events::event_at(state,id).map(|e|&e.kind),
                    Some(EventKind::Scheduler(SchedulerEvent::StackResolved{stack})) if *stack==q.parent)
        })
}

pub fn price_matches(price: np_rules_state_data::actions::payment::QuotedManaPrice, spent: ManaPool) -> bool {
    let mut excess = 0u64;
    for (actual, required) in spent.into_iter().zip(price.colored) {
        let Some(rest) = actual.checked_sub(required) else {
            return false;
        };
        excess += u64::from(rest);
    }
    excess == price.generic
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::state::ObjectId;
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
            price: np_rules_state_data::actions::payment::QuotedManaPrice {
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
        let price = np_rules_state_data::actions::payment::QuotedManaPrice {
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
