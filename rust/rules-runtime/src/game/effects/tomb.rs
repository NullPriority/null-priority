//! Tomb of Annihilation. CR 101.4 choices precede the simultaneous movement.
//! Oubliette finishes its discard before computing any permanent eligibility.
use super::dungeon::{DungeonId, DungeonRoomRef};
use super::{
    EffectProgress, PendingInstruction, cause, completed, effect_error, invalid_state, path,
    pending_effect,
};
use crate::game::artifacts::instruction::TombChoiceRoom;
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::{CardType, Catalog, Operation};
use crate::game::events::{
    self, EventId, EventKind, ZoneChoice, ZoneContinuation, ZoneOptions, ZoneProgress, ZoneProposal,
};
use crate::game::layers::CharacteristicRead;
use crate::game::scheduler::{self, NativeDecisionReceipt, StackEntry, StackKind, replies};
use crate::game::state::{ObjectRef, SeatId, StackId, State, Zone};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use serde::{Deserialize, Serialize};

pub(super) fn room_reference(room: TombChoiceRoom) -> DungeonRoomRef {
    DungeonRoomRef::new(
        DungeonId::Tomb,
        match room {
            TombChoiceRoom::VeilsOfFear => 1,
            TombChoiceRoom::SandfallCell => 2,
            TombChoiceRoom::Oubliette => 3,
        },
    )
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
enum Stage {
    Payment,
    Discard,
    Sacrifices { discard: Option<EventId> },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct TombRequest {
    stack: StackId,
    path: InstructionPath,
    room: TombChoiceRoom,
    stage: Stage,
    order: Vec<SeatId>,
    picks: Vec<Option<ObjectRef>>,
    actor: SeatId,
    movement: Option<ZoneContinuation>,
}

/// Only the payment decision is visible for a hand selection, never its identity.
#[derive(Clone, Debug)]
pub(crate) struct TombPrompt {
    pub title: &'static str,
    pub prior: Vec<(SeatId, bool, Option<ObjectRef>)>,
}

struct Offer {
    cards: Vec<ObjectRef>,
    required: bool,
}

// Match the three roles using subsets. Each object may add only one role.
// Compress by type mask so a wide battlefield does not create a Cartesian product.
fn maximum(counts: &[usize; 8], wanted: u8) -> u32 {
    let mut reachable = [false; 8];
    reachable[0] = true;
    for (mask, count) in counts.iter().enumerate().skip(1) {
        for _ in 0..(*count).min(3) {
            for taken in (0..8).rev() {
                if !reachable[taken] {
                    continue;
                }
                for bit in [1, 2, 4] {
                    if mask & usize::from(wanted) & bit != 0 {
                        reachable[taken | bit] = true;
                    }
                }
            }
        }
    }
    (0u8..8)
        .filter(|set| reachable[usize::from(*set)])
        .map(u8::count_ones)
        .max()
        .unwrap_or(0)
}

fn role_offer(eligible: &[(ObjectRef, u8)], role: usize) -> Offer {
    let bit = 1u8 << role;
    let remaining = 7u8 & !(bit - 1);
    let later = remaining & !bit;
    let mut counts = [0usize; 8];
    for &(_, mask) in eligible {
        counts[usize::from(mask)] += 1;
    }
    let best = maximum(&counts, remaining);
    let required = maximum(&counts, later) < best;
    let mut viable = [false; 8];
    for mask in 1u8..8 {
        let i = usize::from(mask);
        if mask & bit != 0 && counts[i] > 0 {
            counts[i] -= 1;
            viable[i] = 1 + maximum(&counts, later) == best;
            counts[i] += 1;
        }
    }
    let cards = eligible
        .iter()
        .filter(|(_, mask)| viable[usize::from(*mask)])
        .map(|(r, _)| *r)
        .collect();
    Offer { cards, required }
}

fn candidates(
    state: &State,
    catalog: &Catalog,
    seat: SeatId,
) -> Result<Vec<(ObjectRef, u8)>, Error> {
    let read = CharacteristicRead::new(state, catalog);
    let mut out = Vec::new();
    for card in state
        .battlefield()
        .filter(|c| c.controller == seat && !c.phased_out)
    {
        let object = card.reference();
        let Some(facts) = read.current(object)? else {
            continue;
        };
        let mask = u8::from(facts.has_type(CardType::Creature))
            | (u8::from(facts.has_type(CardType::Artifact)) << 1)
            | (u8::from(facts.has_type(CardType::Land)) << 2);
        if mask != 0 {
            out.push((object, mask));
        }
    }
    Ok(out)
}

fn hand(state: &State, seat: SeatId) -> Result<Vec<ObjectRef>, Error> {
    state
        .objects_in(seat, Zone::Hand)
        .iter()
        .map(|id| {
            state
                .card(*id)
                .filter(|c| c.owner == seat && c.zone == Zone::Hand)
                .map(|c| c.reference())
                .ok_or_else(|| invalid_state("invalid Tomb hand index"))
        })
        .collect()
}

fn verify_frame(
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    room: TombChoiceRoom,
) -> Result<(), Error> {
    let (card, ability) = catalog
        .dungeon_room(room_reference(room))
        .ok_or_else(|| invalid_state("missing Tomb room definition"))?;
    if catalog.schema_version() < 6
        || !entry.targets_checked
        || entry.object.kind != StackKind::TriggeredAbility
        || entry.object.program.card != card.id
        || entry.object.program.ability.as_ref() != Some(&ability.id)
        || !entry.object.targets.is_empty()
        || !entry.reflexive_body.is_empty()
        || (!entry.is_copy && cause(entry).is_none())
        || !path.children().is_empty()
        || path::operation_at(catalog, entry, path)? != &(Operation::TombChoice { room })
    {
        return Err(invalid_state(
            "Tomb choice does not match the resolving room",
        ));
    }
    Ok(())
}

pub(super) fn begin(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: InstructionPath,
    room: TombChoiceRoom,
) -> Result<EffectProgress, Error> {
    verify_frame(catalog, entry, &path, room)?;
    let controller = entry.object.controller;
    let (stage, order) = if room == TombChoiceRoom::Oubliette {
        (Stage::Discard, vec![controller])
    } else {
        (Stage::Payment, scheduler::apnap_order(state))
    };
    TombRequest {
        stack: entry.id,
        path,
        room,
        stage,
        order,
        picks: vec![],
        actor: controller,
        movement: None,
    }
    .advance(state, catalog, entry)
}

impl TombRequest {
    pub(super) fn path(&self) -> &InstructionPath {
        &self.path
    }
    pub(super) fn actor(&self) -> SeatId {
        self.actor
    }
    pub(super) fn held_zone_choice(&self) -> Option<&ZoneChoice> {
        self.movement.as_ref().map(ZoneContinuation::choice)
    }
    fn discarding(&self) -> bool {
        self.stage == Stage::Discard || self.room == TombChoiceRoom::VeilsOfFear
    }
    pub(super) fn prompt(&self) -> Option<TombPrompt> {
        if self.movement.is_some() {
            return None;
        }
        let (title, prior) = match self.stage {
            Stage::Payment => {
                let title = if self.discarding() {
                    "Discard a card or lose 2 life"
                } else {
                    "Sacrifice a creature, artifact, or land or lose 2 life"
                };
                let prior = self
                    .order
                    .iter()
                    .copied()
                    .zip(self.picks.iter().copied())
                    .map(|(seat, card)| {
                        (
                            seat,
                            card.is_some(),
                            if self.discarding() { None } else { card },
                        )
                    })
                    .collect();
                (title, prior)
            }
            Stage::Discard => ("Discard a card", vec![]),
            Stage::Sacrifices { .. } => (
                *[
                    "Sacrifice a creature",
                    "Sacrifice an artifact",
                    "Sacrifice a land",
                ]
                .get(self.picks.len())?,
                vec![],
            ),
        };
        Some(TombPrompt { title, prior })
    }

    fn offer(&self, state: &State, catalog: &Catalog, index: usize) -> Result<Offer, Error> {
        let seat = self.order[index];
        if self.discarding() {
            let cards = hand(state, seat)?;
            return Ok(Offer {
                required: self.stage == Stage::Discard && !cards.is_empty(),
                cards,
            });
        }
        let mut eligible = candidates(state, catalog, seat)?;
        if self.stage == Stage::Payment {
            return Ok(Offer {
                cards: eligible.into_iter().map(|(r, _)| r).collect(),
                required: false,
            });
        }
        eligible.retain(|(r, _)| !self.picks[..index].contains(&Some(*r)));
        Ok(role_offer(&eligible, index))
    }

    fn proposals(&self, state: &State, entry: &StackEntry) -> Result<Vec<ZoneProposal>, Error> {
        self.picks
            .iter()
            .flatten()
            .map(|object| {
                let proposal = ZoneProposal::for_object(state, *object, Zone::Graveyard, None)
                    .map_err(|e| effect_error(entry, e))?;
                if self.discarding() {
                    proposal
                        .with_discard_actor(entry.object.controller)
                        .map_err(|e| effect_error(entry, e))
                } else {
                    Ok(proposal)
                }
            })
            .collect()
    }

    fn options(entry: &StackEntry) -> ZoneOptions {
        ZoneOptions {
            cause: cause(entry),
            ..Default::default()
        }
    }

    pub(super) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        verify_frame(catalog, entry, &self.path, self.room)?;
        let controller = entry.object.controller;
        let expected = match (self.room, self.stage) {
            (TombChoiceRoom::VeilsOfFear | TombChoiceRoom::SandfallCell, Stage::Payment) => {
                scheduler::apnap_order(state)
            }
            (TombChoiceRoom::Oubliette, Stage::Discard) => vec![controller],
            (TombChoiceRoom::Oubliette, Stage::Sacrifices { discard }) => {
                if discard.is_none() && !hand(state, controller)?.is_empty() {
                    return Err(invalid_state("Oubliette cannot skip a possible discard"));
                }
                vec![controller; 3]
            }
            _ => return Err(invalid_state("Tomb phase mismatch")),
        };
        if self.stack != entry.id || self.order != expected || self.picks.len() > expected.len() {
            return Err(invalid_state(
                "Tomb continuation frame or APNAP order changed",
            ));
        }
        let mut accepted = events::journal(state)
            .iter()
            .filter_map(|event| match &event.kind {
                EventKind::Scheduler(scheduler::SchedulerEvent::EffectObjectsAccepted {
                    actor,
                    stack,
                    path,
                    objects,
                    ..
                }) if *stack == entry.id && path == &self.path => {
                    Some((*actor, objects.as_slice()))
                }
                _ => None,
            });
        if let Stage::Sacrifices {
            discard: Some(disclosure),
        } = self.stage
        {
            let Some((actor, [card])) = accepted.next() else {
                return Err(invalid_state("Oubliette discard lacks an accepted choice"));
            };
            let receipt = events::departure(state, *card)
                .ok_or_else(|| invalid_state("Oubliette discard lacks its departure"))?;
            if actor != controller || receipt.before.origin != Zone::Hand
                || receipt.before.owner != controller
                || !events::event_at(state, disclosure).is_some_and(|event|
                    event.cause == cause(entry) && matches!(&event.kind,
                        EventKind::EffectDiscarded { actor, owner, members }
                            if *actor == controller && *owner == controller && members.as_slice() == [receipt.event]))
            {
                return Err(invalid_state("Oubliette discard differs from its selected card"));
            }
        }
        for (i, pick) in self.picks.iter().enumerate() {
            let offer = self.offer(state, catalog, i)?;
            if !offer.cards.is_empty() && accepted.next() != Some((self.order[i], pick.as_slice()))
            {
                return Err(invalid_state("Tomb choices differ from accepted replies"));
            }
            if pick.map_or(offer.required, |object| !offer.cards.contains(&object)) {
                return Err(invalid_state("Tomb choice cannot be reconstructed"));
            }
        }
        if accepted.next().is_some() {
            return Err(invalid_state("Tomb continuation omitted a reply"));
        }
        if let Some(movement) = &self.movement {
            if self.actor != movement.choice().actor
                || self.picks.len() != self.order.len()
                || self.proposals(state, entry)?.as_slice() != movement.proposals()
                || movement.options() != &Self::options(entry)
            {
                return Err(invalid_state("Tomb replacement lost its original choices"));
            }
            events::validate_zone_continuation(state, catalog, movement)
                .map_err(|e| effect_error(entry, e))?;
        } else if self.order.get(self.picks.len()) != Some(&self.actor)
            || self
                .offer(state, catalog, self.picks.len())?
                .cards
                .is_empty()
        {
            return Err(invalid_state("Tomb choice has no active eligible player"));
        }
        Ok(())
    }

    pub(super) fn slot(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        self.validate(state, catalog, entry)?;
        if let Some(choice) = self.held_zone_choice() {
            return scheduler::zone_choice_slot(choice);
        }
        let offer = self.offer(state, catalog, self.picks.len())?;
        Ok(ChoiceSlot {
            id: replies::SELECTION_CARDS.into(),
            min: u16::from(offer.required),
            max: 1,
            options: offer
                .cards
                .into_iter()
                .map(|object| ChoiceValue::Target {
                    target: Target::Object { object },
                })
                .collect(),
        })
    }

    pub(super) fn resume(
        mut self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        grant: NativeDecisionReceipt,
    ) -> Result<EffectProgress, Error> {
        if grant.actor() != self.actor {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "another player owns this Tomb decision",
            ));
        }
        self.validate(state, catalog, entry)?;
        if let Some(movement) = self.movement.take() {
            let answer = scheduler::decode_zone_choice(movement.choice(), selection)?;
            let progress = events::resume_zone_change(state, catalog, movement, answer)
                .map_err(|e| effect_error(entry, e))?;
            return self.commit(state, catalog, entry, Some(progress));
        }
        let offer = self.offer(state, catalog, self.picks.len())?;
        let pick = replies::decode_selection_cards(
            selection,
            &offer.cards,
            usize::from(offer.required),
            1,
        )?;
        grant.seal_tomb_reply(state, entry, &self.path, &pick)?;
        self.picks.push(pick.first().copied());
        self.advance(state, catalog, entry)
    }

    fn pending(self, entry: &StackEntry) -> EffectProgress {
        pending_effect(entry, PendingInstruction::Tomb { request: self })
    }

    fn advance(
        mut self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<EffectProgress, Error> {
        while let Some(&seat) = self.order.get(self.picks.len()) {
            if !self
                .offer(state, catalog, self.picks.len())?
                .cards
                .is_empty()
            {
                self.actor = seat;
                return Ok(self.pending(entry));
            }
            self.picks.push(None);
        }
        let proposals = self.proposals(state, entry)?;
        let progress = if proposals.is_empty() {
            None
        } else {
            Some(
                events::prepare_zone_with_options(state, catalog, proposals, Self::options(entry))
                    .map_err(|e| effect_error(entry, e))?,
            )
        };
        self.commit(state, catalog, entry, progress)
    }

    fn commit(
        mut self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        progress: Option<ZoneProgress>,
    ) -> Result<EffectProgress, Error> {
        let arrivals = match progress {
            Some(ZoneProgress::Awaiting(movement)) => {
                self.actor = movement.choice().actor;
                self.movement = Some(movement);
                return Ok(self.pending(entry));
            }
            Some(ZoneProgress::Complete(draft)) => if self.discarding() {
                events::commit_zone_change(state, catalog, draft)
            } else {
                let demands = self
                    .picks
                    .iter()
                    .flatten()
                    .copied()
                    .map(|object| (object, events::departures::DepartureDemand::default()))
                    .collect();
                events::commit_effect_sacrifices(state, catalog, draft, demands)
            }
            .map_err(|e| effect_error(entry, e))?,
            None => vec![],
        };
        let mut discard = None;
        if self.discarding() {
            for (seat, pick) in self.order.iter().zip(&self.picks) {
                if let Some(object) = pick {
                    let arrival = arrivals
                        .iter()
                        .find(|row| row.previous == *object)
                        .ok_or_else(|| invalid_state("missing Tomb discard arrival"))?;
                    discard = events::publish_effect_discard(
                        state,
                        catalog,
                        entry.object.controller,
                        *seat,
                        std::slice::from_ref(arrival),
                        cause(entry),
                    )
                    .map_err(|e| effect_error(entry, e))?;
                }
            }
        }
        match self.stage {
            Stage::Discard => {
                self.stage = Stage::Sacrifices { discard };
                self.order = vec![entry.object.controller; 3];
                self.picks.clear();
                self.advance(state, catalog, entry)
            }
            Stage::Sacrifices { discard } => {
                Ok(completed(discard.is_some() || !arrivals.is_empty()))
            }
            Stage::Payment => {
                let mut losses = Vec::new();
                for (seat, pick) in self.order.iter().zip(&self.picks) {
                    if pick.is_none() {
                        let resolved = events::resolve_life_loss(state, catalog, *seat, 2, false)
                            .map_err(|e| effect_error(entry, e))?;
                        if resolved.gain != 0 {
                            return Err(invalid_state("unsupported Tomb life conversion"));
                        }
                        if resolved.loss > 0 {
                            losses.push((*seat, resolved.loss));
                        }
                    }
                }
                if !losses.is_empty() {
                    events::lose_life_batch(state, catalog, &losses, None, cause(entry))
                        .map_err(|e| effect_error(entry, e))?;
                }
                Ok(completed(!arrivals.is_empty() || !losses.is_empty()))
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::state::ObjectId;

    fn object(n: u64) -> ObjectRef {
        ObjectRef {
            id: ObjectId(n),
            incarnation: 1,
        }
    }

    #[test]
    fn oubliette_all_three_object_role_masks_match_exhaustive_assignments() {
        for a in 1u8..8 {
            for b in 1u8..8 {
                for c in 1u8..8 {
                    let masks = [a, b, c];
                    let mut best = 0;
                    let mut allowed = [false; 4];
                    for i in 0..4 {
                        for j in 0..4 {
                            for k in 0..4 {
                                let assignment = [i, j, k];
                                if assignment.iter().enumerate().any(|(role, &index)| {
                                    index != 3
                                        && (masks[index] & (1 << role) == 0
                                            || assignment[..role].contains(&index))
                                }) {
                                    continue;
                                }
                                let used = assignment.iter().filter(|&&index| index != 3).count();
                                if used > best {
                                    best = used;
                                    allowed = [false; 4];
                                }
                                if used == best {
                                    allowed[i] = true;
                                }
                            }
                        }
                    }
                    let all = [(object(1), a), (object(2), b), (object(3), c)];
                    let offer = role_offer(&all, 0);
                    assert_eq!(offer.required, !allowed[3], "{masks:?}");
                    for i in 0..3 {
                        assert_eq!(offer.cards.contains(&all[i].0), allowed[i], "{masks:?}");
                    }
                }
            }
        }
    }

    #[test]
    fn oubliette_leaves_a_role_vacant_only_when_maximum_is_preserved() {
        let (ornithopter, citadel, creature) = (object(1), object(2), object(3));
        let offer = role_offer(&[(ornithopter, 3), (creature, 1), (citadel, 4)], 0);
        assert_eq!(offer.cards, vec![creature]);
        assert!(offer.required);
        let offer = role_offer(&[(citadel, 6)], 1);
        assert_eq!(offer.cards, vec![citadel]);
        assert!(!offer.required);
        assert!(role_offer(&[(citadel, 6)], 2).required);
    }

    #[test]
    fn tomb_prompt_redacts_previous_hand_cards_but_shows_public_sacrifices() {
        let mut request = TombRequest {
            stack: StackId(3),
            path: InstructionPath::flat(0).unwrap(),
            room: TombChoiceRoom::VeilsOfFear,
            stage: Stage::Payment,
            order: vec![SeatId(0), SeatId(1), SeatId(2)],
            picks: vec![Some(object(1)), None],
            actor: SeatId(2),
            movement: None,
        };
        assert_eq!(
            request.prompt().unwrap().prior,
            vec![(SeatId(0), true, None), (SeatId(1), false, None)]
        );
        request.room = TombChoiceRoom::SandfallCell;
        assert_eq!(
            request.prompt().unwrap().prior[0],
            (SeatId(0), true, Some(object(1)))
        );
        assert_eq!(
            serde_json::from_slice::<TombRequest>(&serde_json::to_vec(&request).unwrap()).unwrap(),
            request
        );
    }
}
