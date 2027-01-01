//! ADR 0172: one casting action inside the terminal instruction of a checked parent.
//! No free play grant enters State. The effect owns the pending private choice;
//! the accepted native reply is checked before the scheduler retires the parent.
use super::{
    NativeDecisionReceipt, SchedulerEvent, StackEntry, StackKind, StackObject, invalid_state,
    placement, stack, turn,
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
use crate::game::{actions, effects, events};
pub(crate) use actions::child_cast::supports_declarations;
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub(crate) enum ChildMana {
    #[default]
    Free,
    #[serde(rename = "discover_declaration")]
    FreeDeclaration {
        face: FaceState,
    },
    SiegeBack,
    Alternative {
        base: ManaCost,
        x_units: u16,
    },
    PrintedFace {
        face: FaceState,
        base: ManaCost,
        x_units: u16,
    },
}

impl ChildMana {
    pub(crate) fn method(self) -> CastMethod {
        match self {
            Self::Free | Self::FreeDeclaration { .. } | Self::SiegeBack => CastMethod::WithoutManaCost,
            Self::Alternative { .. } | Self::PrintedFace { .. } => CastMethod::Printed,
        }
    }
    pub(crate) fn base(self) -> ManaCost {
        match self {
            Self::Free | Self::FreeDeclaration { .. } | Self::SiegeBack => ManaCost {
                generic: 0,
                colored: [0; 6],
            },
            Self::Alternative { base, .. } | Self::PrintedFace { base, .. } => base,
        }
    }
    pub(crate) fn face(self) -> FaceState {
        match self {
            Self::PrintedFace { face, .. } | Self::FreeDeclaration { face } => face,
            Self::SiegeBack => FaceState::Back,
            _ => FaceState::Front,
        }
    }

    pub(crate) fn is_printed_face(self) -> bool {
        matches!(self, Self::PrintedFace { .. })
    }

    fn admits_x(self, announced_x: Option<u32>) -> bool {
        match self {
            Self::Free | Self::FreeDeclaration { .. } | Self::SiegeBack => announced_x.unwrap_or(0) == 0,
            Self::Alternative { x_units: 0, .. } | Self::PrintedFace { x_units: 0, .. } => {
                announced_x.is_none()
            }
            Self::Alternative { .. } | Self::PrintedFace { .. } => announced_x.is_some(),
        }
    }
}

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub(crate) enum ChildAuthority {
    #[default]
    Existing,
    Suspend,
    DiscoverDeclaration {
        face: FaceState,
    },
    Cascade {
        scan: EventId,
    },
    BoundedHand,
    WizardDeclaration { face: FaceState },
    Miracle {
        reveal: EventId,
    },
    Runestone {
        exposure: EventId,
        #[serde(default)]
        face: FaceState,
    },
    SiegeDefeat { arrival: EventId },
    Cipher {
        link: crate::game::state::ExileLink,
        damage: EventId,
    },
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ChildRequest {
    pub(crate) source: ObjectRef,
    pub(crate) origin: Zone,
    pub(crate) limit: u32,
    pub(crate) authority: ChildAuthority,
}

pub(crate) struct ChildOffer {
    pub(crate) actor: SeatId,
    pub(crate) offer: Offer,
}

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ChildSelections {
    #[serde(default)]
    kicker_paid: bool,
    #[serde(default)]
    entwine_paid: bool,
    mode: Option<ModeId>,
    declared_modes: Vec<ModeId>,
    target_groups: Vec<DeclaredTargetGroup>,
    damage_shares: Vec<DamageShare>,
}

impl ChildSelections {
    pub(crate) fn from_declaration(declaration: &CostDeclaration) -> Self {
        Self {
            kicker_paid: declaration.kicker_paid,
            entwine_paid: declaration.entwine_paid,
            mode: declaration.mode,
            declared_modes: declaration.declared_modes.clone(),
            target_groups: declaration.target_groups.clone(),
            damage_shares: declaration.damage_shares.clone(),
        }
    }

    fn matches(&self, declaration: &CostDeclaration) -> bool {
        self.kicker_paid == declaration.kicker_paid
            && self.entwine_paid == declaration.entwine_paid
            && self.mode == declaration.mode
            && self.declared_modes == declaration.declared_modes
            && self.target_groups == declaration.target_groups
            && self.damage_shares == declaration.damage_shares
    }

    fn is_empty(&self) -> bool {
        !self.kicker_paid
            && !self.entwine_paid
            && self.mode.is_none()
            && self.declared_modes.is_empty()
            && self.target_groups.is_empty()
            && self.damage_shares.is_empty()
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ChildQuote {
    parent: StackId,
    announcement: EventId,
    instruction: usize,
    actor: SeatId,
    source: ObjectRef,
    origin: Zone,
    limit: u32,
    ability: String,
    price: actions::QuotedManaPrice,
    spent: ManaPool,
    #[serde(default)]
    authority: ChildAuthority,
    #[serde(default)]
    mana: ChildMana,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    announced_x: Option<u32>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    targets: Vec<Target>,
    #[serde(default, skip_serializing_if = "ChildSelections::is_empty")]
    selections: ChildSelections,
}

impl ChildQuote {
    pub(crate) fn mana(&self) -> ChildMana {
        self.mana
    }

    fn runestone_exposure(&self) -> Option<EventId> {
        match self.authority {
            ChildAuthority::Runestone { exposure, .. } => Some(exposure),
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

    pub(crate) fn cipher_creation_event(&self, state: &State) -> Result<Option<EventId>, Error> {
        let ChildAuthority::Cipher { link, .. } = self.authority else { return Ok(None) };
        effects::cipher::copy_creation_event(
            state, self.announcement, self.parent, self.actor, link.subject, self.source,
        ).map(Some).ok_or_else(|| invalid_state("Cipher child lacks its exact copy creation"))
    }

    pub(crate) fn permits_siege_placement(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        actor: SeatId,
    ) -> bool {
        self.source == source
            && self.actor == actor
            && self.mana == ChildMana::SiegeBack
            && matches!(self.authority, ChildAuthority::SiegeDefeat { .. })
            && state.scheduler.pending.is_none()
            && stack(state).last().is_some_and(|parent| {
                self.matches_parent(parent)
                    && check_parent(state, catalog, parent, self.request())
                        .is_ok_and(|proof| proof == Some((self.announcement, actor, self.mana)))
            })
            && siege_back_is_exact(state, catalog, source, &self.ability)
    }

    pub(crate) fn validate_arrival(
        &self,
        state: &State,
        arrival: EventId,
        successor: ObjectRef,
    ) -> Result<(), Error> {
        let creation = self.cipher_creation_event(state)?;
        if !same_incarnation_step(self.source, successor)
            || creation.is_some_and(|event| event >= arrival
                || !events::event_at(state, arrival).is_some_and(|row| row.cause == Some(event)))
            || !events::departure(state, self.source).is_some_and(|d| {
                d.before.object == self.source
                    && d.before.origin == self.origin
                    && (d.before.owner == self.actor
                        || matches!(self.authority, ChildAuthority::SiegeDefeat { .. }))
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

    pub(crate) fn parent_id(&self) -> StackId {
        self.parent
    }
    fn matches_parent(&self, parent: &StackEntry) -> bool {
        parent.id == self.parent
            && parent.targets_checked
            && parent.public_announcement == Some(self.announcement)
            && parent.instruction == self.instruction
    }

    pub(crate) fn permits_placement(
        &self,
        state: &State,
        object: &StackObject,
        declaration: &CostDeclaration,
    ) -> bool {
        turn(state).priority.is_none()
            && state.scheduler.passes.is_empty()
            && if let Some(exposure) = self.runestone_exposure() {
                stack(state).iter().any(|entry| {
                    self.matches_parent(entry) && holds_runestone_suffix(state, entry, exposure)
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

fn same_incarnation_step(prior: ObjectRef, spell: ObjectRef) -> bool {
    prior.id == spell.id && prior.incarnation.checked_add(1) == Some(spell.incarnation)
}

fn is_terminal_nonmodal(has_modes: bool, index: usize, instructions: usize) -> bool {
    !has_modes && index.checked_add(1) == Some(instructions)
}

fn operation<'a>(
    catalog: &'a Catalog,
    ability: Option<&str>,
    index: usize,
) -> Result<&'a Operation, Error> {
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
    Ok(&ability.instructions[index])
}

fn authority(
    state: &State,
    op: &Operation,
    parent: StackId,
    announcement: EventId,
    instruction: usize,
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
            let seat = effects::discover::authorized_exile_hit(
                state,
                parent,
                announcement,
                instruction,
                source,
                limit,
            )?;
            (!matches!(op, Operation::Discover { .. }) || seat == controller).then_some(seat)
        }
        Operation::DungeonMadWizardLair
            if origin == Zone::Hand
                && limit == u32::MAX
                && effects::venture_wizard::was_free_cast_source(state, parent, source) =>
        {
            Some(controller)
        }
        _ => None,
    }
}

fn declared_authority(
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
            let op = operation(catalog, ability, cursor)?;
            let actor = authority(
                state,
                op,
                parent,
                announcement,
                cursor,
                controller,
                request.source,
                request.origin,
                request.limit,
            )
            .ok_or_else(invalid)?;
            Ok((actor, ChildMana::Free))
        }
        ChildAuthority::DiscoverDeclaration { face } => {
            let op = operation(catalog, ability, cursor)?;
            if !matches!(
                op,
                Operation::Discover { .. }
                    | Operation::ShuffleTargetIntoLibraryThenOwnerDiscovers { .. }
            ) {
                return Err(invalid());
            }
            let actor = authority(
                state,
                op,
                parent,
                announcement,
                cursor,
                controller,
                request.source,
                request.origin,
                request.limit,
            )
            .ok_or_else(invalid)?;
            Ok((actor, ChildMana::FreeDeclaration { face }))
        }
        ChildAuthority::WizardDeclaration { face } => {
            let op = operation(catalog, ability, cursor)?;
            if !matches!(op, Operation::DungeonMadWizardLair) {
                return Err(invalid());
            }
            let actor = authority(
                state, op, parent, announcement, cursor, controller,
                request.source, request.origin, request.limit,
            ).ok_or_else(invalid)?;
            Ok((actor, ChildMana::FreeDeclaration { face }))
        }
        ChildAuthority::BoundedHand => {
            let op = operation(catalog, ability, cursor)?;
            if !effects::bounded_hand_cast::permits_child(
                state,
                catalog,
                op,
                controller,
                announcement,
                request,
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
                    state, catalog, announcement, parent, controller, request.source, arrival,
                ) =>
        {
            Ok((controller, ChildMana::SiegeBack))
        }
        ChildAuthority::Suspend
            if cursor == 0
                && request.origin == Zone::Exile
                && request.limit == u32::MAX
                && super::suspend::valid_cast_parent(
                    state,
                    catalog,
                    announcement,
                    request.source,
                    controller,
                ) =>
        {
            Ok((controller, ChildMana::Free))
        }
        ChildAuthority::Runestone { exposure, face }
            if cursor == 0 && request.origin == Zone::Exile && request.limit == u32::MAX =>
        {
            let price = super::runestone::printed_cast_price(
                state,
                catalog,
                parent,
                announcement,
                controller,
                exposure,
                request.source,
                face,
            )?;
            Ok((controller, price))
        }
        ChildAuthority::Cascade { scan }
            if cursor == 0
                && request.origin == Zone::Exile
                && ability == Some(super::cascade::PROGRAM)
                && super::cascade::valid_child(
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
                && effects::cipher::valid_child(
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
    state: &State,
    catalog: &Catalog,
    parent: &StackEntry,
    request: ChildRequest,
) -> Result<Option<(EventId, SeatId, ChildMana)>, Error> {
    let live_parent = match request.authority {
        ChildAuthority::Runestone { exposure, .. } => {
            holds_runestone_suffix(state, parent, exposure)
                && super::runestone::unspent(state, exposure, request.source)
        }
        _ => stack(state).last() == Some(parent),
    };
    if catalog.schema_version() != 6
        || !actions::uses_native_prepayment_placement(state)
        || !events::has_event_time(state)
        || !parent.targets_checked
        || !live_parent
        || turn(state).priority.is_some()
        || !state.scheduler.passes.is_empty()
        || (parent.is_copy && !matches!(request.authority, ChildAuthority::Runestone { .. }))
        || !parent.reflexive_body.is_empty()
        || parent
            .paid_cost
            .as_ref()
            .is_some_and(|p| !p.declaration.splice_paid.is_empty())
        || parent.previous_effect_result.is_some()
        || parent.object.kind == StackKind::Spell
            && actions::spell_default_destination(catalog, parent)? == Zone::Battlefield
    {
        return Err(Error::unsupported(
            "resolution.child_cast",
            "resolving parent",
            "unsupported resolution cursor or timing profile",
        ));
    }
    placement::validate_public_announcement(catalog, state, parent)?;
    let announcement = parent
        .public_announcement
        .ok_or_else(|| invalid_state("No committed parent announcement"))?;
    let (actor, mana) = declared_authority(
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
        effects::venture_wizard::validate_free_cast(state, catalog, parent, request.source)?;
    }
    if state.object(request.source)?.zone != request.origin || !state.player(actor)?.in_game {
        return Err(invalid_state("Child source or player changed"));
    }
    if super::choices::stack_has_split_second(catalog, state)
        || super::execution::granted_split_second_active(catalog, state)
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
    p: &actions::child_cast::Proposal,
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
    })
}

pub(crate) fn declare(
    state: &State,
    catalog: &Catalog,
    parent: &StackEntry,
    request: ChildRequest,
) -> Result<Option<ChildOffer>, Error> {
    let Some((_, actor, mana)) = check_parent(state, catalog, parent, request)? else {
        return Ok(None);
    };
    let context = super::choices::priority_context(state, actor);
    Ok(actions::child_cast::declared_offer(
        state,
        catalog,
        actor,
        request.source,
        context,
        request.limit,
        mana,
    )?
    .map(|offer| ChildOffer { actor, offer }))
}

pub(crate) fn quote_declared(
    state: &State,
    catalog: &Catalog,
    parent: &StackEntry,
    request: ChildRequest,
    prefix: &Selection,
) -> Result<actions::PaymentQuote, Error> {
    let Some((_, actor, mana)) = check_parent(state, catalog, parent, request)? else {
        return Err(invalid_state("Child declaration is no longer available"));
    };
    let context = super::choices::priority_context(state, actor);
    let offer = actions::child_cast::declared_offer(
        state,
        catalog,
        actor,
        request.source,
        context,
        request.limit,
        mana,
    )?
    .ok_or_else(|| invalid_state("Child declaration is no longer available"))?;
    super::replies::validate_reply(catalog, &offer, prefix, super::replies::ReplyCompleteness::Prefix)?;
    actions::quote_payment_for_window(state, catalog, &actor, context, &offer, prefix, Some(mana))
}

pub(crate) fn cast_declared(
    state: &mut State,
    catalog: &Catalog,
    parent: &StackEntry,
    request: ChildRequest,
    selection: &Selection,
    grant: &NativeDecisionReceipt,
) -> Result<(), Error> {
    let Some((announcement, actor, mana)) = check_parent(state, catalog, parent, request)? else {
        return Err(invalid_state("Child declaration is no longer available"));
    };
    let context = super::choices::priority_context(state, actor);
    let offer = actions::child_cast::declared_offer(
        state,
        catalog,
        actor,
        request.source,
        context,
        request.limit,
        mana,
    )?
    .ok_or_else(|| invalid_state("Child declaration is no longer available"))?;
    if !grant.seals_child_reply(state, actor, &offer.choices, selection)
        || matches!(
            request.authority,
            ChildAuthority::Suspend
                | ChildAuthority::SiegeDefeat { .. }
                | ChildAuthority::DiscoverDeclaration { .. }
                | ChildAuthority::WizardDeclaration { .. }
                | ChildAuthority::BoundedHand
                | ChildAuthority::Runestone { .. }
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
    super::replies::validate_reply(
        catalog,
        &offer,
        selection,
        super::replies::ReplyCompleteness::Complete,
    )?;
    let p = actions::child_cast::selected(
        state,
        catalog,
        actor,
        request.source,
        context,
        request.limit,
        mana,
        selection,
    )?
    .ok_or_else(|| invalid_state("Child no longer has a payable legal declaration"))?;
    let q = sealed_quote(parent, request, announcement, actor, mana, &p)?;
    commit(state, catalog, parent, q, p)
}

fn proposal(
    state: &State,
    catalog: &Catalog,
    parent: &StackEntry,
    source: ObjectRef,
    origin: Zone,
    limit: u32,
) -> Result<Option<(ChildQuote, actions::child_cast::Proposal)>, Error> {
    let request = ChildRequest {
        source,
        origin,
        limit,
        authority: ChildAuthority::Existing,
    };
    let Some((announcement, actor, mana)) = check_parent(state, catalog, parent, request)? else {
        return Ok(None);
    };
    let context = super::choices::priority_context(state, actor);
    let Some(p) = actions::child_cast::propose(state, catalog, actor, source, context, limit)?
    else {
        return Ok(None);
    };
    Ok(Some((
        sealed_quote(parent, request, announcement, actor, mana, &p)?,
        p,
    )))
}

pub(crate) fn quote(
    state: &State,
    catalog: &Catalog,
    parent: &StackEntry,
    source: ObjectRef,
    origin: Zone,
    limit: u32,
) -> Result<Option<ChildQuote>, Error> {
    Ok(proposal(state, catalog, parent, source, origin, limit)?.map(|(q, _)| q))
}

pub(crate) fn available(
    state: &State,
    catalog: &Catalog,
    parent: &StackEntry,
    source: ObjectRef,
    origin: Zone,
    limit: u32,
) -> Result<bool, Error> {
    Ok(quote(state, catalog, parent, source, origin, limit)?.is_some())
}

pub(crate) fn cast(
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
    let (q, p) = proposal(state, catalog, parent, source, origin, limit)?
        .ok_or_else(|| invalid_state("Child cast no longer available"))?;
    commit(state, catalog, parent, q, p)
}

fn commit(
    state: &mut State,
    catalog: &Catalog,
    parent: &StackEntry,
    q: ChildQuote,
    p: actions::child_cast::Proposal,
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
                    && (q.runestone_exposure().is_none() || quote.runestone_exposure() != q.runestone_exposure()
                        || quote.source == q.source))
    }) {
        return Err(invalid_state("The parent or decision has already cast a child"));
    }
    let context = super::choices::priority_context(state, q.actor);
    let outcome = actions::child_cast::commit(state, catalog, q.actor, context, &p, &q)?;
    if outcome.pending_land.is_some()
        || outcome.stack.is_some()
        || outcome.note.is_some()
        || outcome.paid_cost.as_ref().is_none_or(|paid| {
            paid.mana_spent != q.spent
                || paid.announced_source != q.source
                || paid.declaration.announced_x != q.announced_x
                || paid.declaration.cast_method != q.mana.method()
                || !q.selections.matches(&paid.declaration)
        })
    {
        return Err(invalid_state("Child payment changed during commitment"));
    }
    let child = outcome
        .provisional_cast
        .as_ref()
        .ok_or_else(|| invalid_state("Child lacks placement"))?
        .id();
    placement::publish_action(
        catalog,
        state,
        outcome.stack,
        outcome.events,
        outcome.paid_cost,
        outcome.note,
        outcome.provisional_cast,
        outcome.wards,
    )?;
    let Some((spell, ancestors)) = stack(state).split_last() else {
        return Err(invalid_state("Child lost its parent"));
    };
    let checked_parent = if let Some(exposure) = q.runestone_exposure() {
        let Some(index) = ancestors.iter().position(|candidate| candidate == parent) else {
            return Err(invalid_state("Runestone child lost its parent"));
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
    let record = SchedulerEvent::ResolutionCastCommitted {
        child,
        decision,
        revision: state.revision(),
        quote: Box::new(q),
    };
    events::emit_caused(state, cast, EventKind::Scheduler(record))?;
    Ok(())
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
    suffix.len() <= 2
        && suffix.windows(2).all(|pair| pair[0].id < pair[1].id)
        && suffix.iter().all(|child| {
            child.id > parent.id
                && child.object.kind == StackKind::Spell
                && !child.targets_checked
                && committed(state, child).is_some_and(|(_, _, _, quote)| {
                    quote.matches_parent(parent) && quote.runestone_exposure() == Some(exposure)
                })
        })
}

pub(super) fn holds_runestone_suffix(
    state: &State,
    parent: &StackEntry,
    exposure: EventId,
) -> bool {
    stack(state)
        .iter()
        .position(|candidate| candidate == parent)
        .is_some_and(|index| checked_suffix(state, parent, exposure, &stack(state)[index + 1..]))
}

pub(super) fn spent_runestone_source(state: &State, exposure: EventId, source: ObjectRef) -> bool {
    events::events_after(state, exposure).iter().any(|event| {
        matches!(&event.kind, EventKind::Scheduler(SchedulerEvent::ResolutionCastCommitted { quote, .. })
            if quote.source == source && quote.runestone_exposure() == Some(exposure))
    })
}

pub(super) fn is_closed_runestone_parent(state: &State, parent: &StackEntry) -> bool {
    let Some((_, _, _, quote)) = stack(state)
        .last()
        .and_then(|child| committed(state, child))
    else {
        return false;
    };
    let Some(exposure) = quote.runestone_exposure() else {
        return false;
    };
    holds_runestone_suffix(state, parent, exposure)
        && super::runestone::sealed_close(state, parent.id, exposure, exposure).is_some_and(
            |closed| {
                events::event_time(state, closed)
                    .is_some_and(|time| time.revision == state.revision())
            },
        )
}

pub(super) fn is_parent(state: &State, entry: &StackEntry) -> bool {
    let [.., parent, child] = stack(state) else {
        return false;
    };
    parent == entry
        && !child.targets_checked
        && child.object.kind == StackKind::Spell
        && committed(state, child).is_some_and(|(_, decision, revision, q)| {
            decision.0 == state.scheduler.next_decision
                && revision == state.revision()
                && q.runestone_exposure().is_none()
                && q.matches_parent(parent)
        })
}

pub(super) fn accepted(state: &State, entry: &StackEntry, grant: &NativeDecisionReceipt) -> bool {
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
pub(super) fn validate_history(state: &State, catalog: &Catalog) -> Result<(), Error> {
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
                !effects::siege_defeat::back_spell(definition).is_some_and(|spell| spell.id == *ability)
            } else if q.mana.is_printed_face() || matches!(q.mana, ChildMana::FreeDeclaration { .. }) {
                !actions::child_cast::resolution_spell_faces(definition).iter().any(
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
                            && q.validate_arrival(state, arrival, *source).is_ok())))
        { return Err(fail()) }
        let normal = q.runestone_exposure().is_none();
        let once = if normal {
            parents.insert(q.parent)
        } else {
            played.insert((q.parent, q.source))
        };
        if catalog.schema_version() != 6
            || !actions::uses_native_prepayment_placement(state)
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
            || !q.mana.admits_x(q.announced_x)
            || !same_incarnation_step(q.source, *source)
            || !price_matches(q.price, q.spent)
            || crate::game::layers::printed_mana_value(definition) > q.limit
            || declared_authority(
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
        if (matches!(q.authority, ChildAuthority::DiscoverDeclaration { .. })
            || q.authority == ChildAuthority::Existing
                && q.origin == Zone::Exile
                && !q.targets.is_empty())
            && !effects::discover::validates_declared_settlement(
                state, q.parent, q.source, q.limit, row.id,
            )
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

fn siege_back_is_exact(state: &State, catalog: &Catalog, source: ObjectRef, ability: &str) -> bool {
    state
        .object(source)
        .ok()
        .filter(|card| card.physical.is_some() && !card.face_down)
        .and_then(|card| catalog.card(&card.definition))
        .and_then(effects::siege_defeat::back_spell)
        .is_some_and(|back| back.id == ability)
}

pub(crate) fn validates_foreign_siege_stack_card(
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
        matches!(quote.authority, ChildAuthority::SiegeDefeat { .. })
            && quote.mana == ChildMana::SiegeBack
            && siege_back_is_exact(state, catalog, source, &quote.ability)
            && events::departure(state, quote.source).is_some_and(|departure| {
                quote
                    .validate_arrival(state, departure.event, source)
                    .is_ok()
            })
            && validate_receipt(state, catalog, child, Zone::Exile).is_ok()
    })
}

pub(super) fn is_cipher_child(state: &State, child: &StackEntry) -> bool {
    committed(state, child)
        .is_some_and(|(_, _, _, quote)| matches!(quote.authority, ChildAuthority::Cipher { .. }))
}

pub(crate) fn validate_receipt(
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
        || !actions::uses_native_prepayment_placement(state)
        || *parent != q.parent
        || q.parent >= child.id
        || q.announcement >= cast
        || cast >= added
        || added >= at
        || origin != q.origin
        || !same_incarnation_step(q.source, source)
        || state.face_state(source) != Some(q.mana.face())
        || q.actor != child.object.controller
        || q.ability != paid.ability
        || paid.declaration.resolution_parent != Some(*parent)
        || q.spent != paid.mana_spent
        || q.source != paid.announced_source
        || paid.declaration.announced_x != q.announced_x
        || paid.declaration.cast_method != q.mana.method()
        || !q.selections.matches(&paid.declaration)
        || !q.mana.admits_x(q.announced_x)
        || !paid.declaration.splice_paid.is_empty()
        || child.object.program.ability.as_ref() != Some(&q.ability)
        || decision.0 == 0
        || decision.0 > state.scheduler.next_decision
        || time.revision != revision
        || revision > state.revision()
        || events::event_time(state, cast) != Some(time)
        || crate::game::layers::printed_mana_value(printed) > q.limit
        || declared_authority(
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

fn parent_history_matches(
    state: &State,
    q: &ChildQuote,
    after: EventId,
    revision: u64,
    controller: SeatId,
    source: ObjectRef,
) -> bool {
    let close = match q.runestone_exposure() {
        Some(exposure) => match super::runestone::sealed_close(state, q.parent, exposure, after) {
            Some(event) => Some(event),
            None => {
                return super::runestone::pending_parent(state, exposure, q.parent)
                    && stack(state).iter().any(|parent| {
                        q.matches_parent(parent) && holds_runestone_suffix(state, parent, exposure)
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

fn price_matches(price: actions::QuotedManaPrice, spent: ManaPool) -> bool {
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
