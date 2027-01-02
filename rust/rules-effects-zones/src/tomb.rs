//! Tomb of Annihilation. CR 101.4 choices precede the simultaneous movement.
//! Oubliette finishes its discard before computing any permanent eligibility.

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::effects::tomb::{Offer, Stage, TombRequest};

use crate::compat::{
    cause, completed, decode_selection_cards, effect_error, invalid_state, pending_effect,
    EffectProgress, SELECTION_CARDS,
};
use crate::host::{CharacteristicRead, DepartureDemand, EffectsZonesHost, ZoneProgress};
use np_card_program::artifacts::instruction::TombChoiceRoom;
use np_card_program::artifacts::instruction_path::InstructionPath;
use np_card_program::artifacts::{CardType, Operation};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::effects::PendingInstruction;
use np_rules_state_data::events::zone::{ZoneChoice, ZoneContinuation, ZoneOptions, ZoneProposal};
use np_rules_state_data::events::EventKind;
use np_rules_state_data::scheduler::{NativeDecisionReceipt, SchedulerEvent, StackEntry, StackKind};
use np_rules_state_data::state::{ObjectRef, SeatId, State, Zone};
use np_rules_state_data::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};

pub(super) use np_card_program::vocabulary::dungeon::tomb_room_reference as room_reference;

#[derive(Clone, Debug)]
pub struct TombPrompt {
    pub title: &'static str,
    pub prior: Vec<(SeatId, bool, Option<ObjectRef>)>,
}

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
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    seat: SeatId,
) -> Result<Vec<(ObjectRef, u8)>, Error> {
    let read = CharacteristicRead::new(host, state, catalog);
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
    host: &dyn EffectsZonesHost,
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
        || host.path_operation_at(catalog, entry, path)? != &(Operation::TombChoice { room })
    {
        return Err(invalid_state(
            "Tomb choice does not match the resolving room",
        ));
    }
    Ok(())
}

pub fn begin(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: InstructionPath,
    room: TombChoiceRoom,
) -> Result<EffectProgress, Error> {
    verify_frame(host, catalog, entry, &path, room)?;
    let controller = entry.object.controller;
    let (stage, order) = if room == TombChoiceRoom::Oubliette {
        (Stage::Discard, vec![controller])
    } else {
        (Stage::Payment, host.apnap_order(state))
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
    .advance(host, state, catalog, entry)
}

pub trait TombRequestExt: Sized {
    fn path(&self) -> &InstructionPath;
    fn actor(&self) -> SeatId;
    fn held_zone_choice(&self) -> Option<&ZoneChoice>;
    fn discarding(&self) -> bool;
    fn prompt(&self) -> Option<TombPrompt>;
    fn offer(
        &self,
        host: &dyn EffectsZonesHost,
        state: &State,
        catalog: &Catalog,
        index: usize,
    ) -> Result<Offer, Error>;
    fn proposals(&self, state: &State, entry: &StackEntry) -> Result<Vec<ZoneProposal>, Error>;
    fn options(entry: &StackEntry) -> ZoneOptions;
    fn validate(
        &self,
        host: &dyn EffectsZonesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn slot(
        &self,
        host: &dyn EffectsZonesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error>;
    fn resume(
        self,
        host: &dyn EffectsZonesHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        grant: NativeDecisionReceipt,
    ) -> Result<EffectProgress, Error>;
    fn pending(self, host: &dyn EffectsZonesHost, entry: &StackEntry) -> EffectProgress;
    fn advance(
        self,
        host: &dyn EffectsZonesHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<EffectProgress, Error>;
    fn commit(
        self,
        host: &dyn EffectsZonesHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        progress: Option<ZoneProgress>,
    ) -> Result<EffectProgress, Error>;
}

impl TombRequestExt for TombRequest {
    fn path(&self) -> &InstructionPath {
        &self.path
    }
    fn actor(&self) -> SeatId {
        self.actor
    }
    fn held_zone_choice(&self) -> Option<&ZoneChoice> {
        self.movement.as_ref().map(ZoneContinuation::choice)
    }
    fn discarding(&self) -> bool {
        self.stage == Stage::Discard || self.room == TombChoiceRoom::VeilsOfFear
    }
    fn prompt(&self) -> Option<TombPrompt> {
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
    fn offer(
        &self,
        host: &dyn EffectsZonesHost,
        state: &State,
        catalog: &Catalog,
        index: usize,
    ) -> Result<Offer, Error> {
        let seat = self.order[index];
        if self.discarding() {
            let cards = hand(state, seat)?;
            return Ok(Offer {
                required: self.stage == Stage::Discard && !cards.is_empty(),
                cards,
            });
        }
        let mut eligible = candidates(host, state, catalog, seat)?;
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
    fn validate(
        &self,
        host: &dyn EffectsZonesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        verify_frame(host, catalog, entry, &self.path, self.room)?;
        let controller = entry.object.controller;
        let expected = match (self.room, self.stage) {
            (TombChoiceRoom::VeilsOfFear | TombChoiceRoom::SandfallCell, Stage::Payment) => {
                host.apnap_order(state)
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
        let mut accepted = host.journal(state).iter().filter_map(|event| match &event.kind {
            EventKind::Scheduler(SchedulerEvent::EffectObjectsAccepted {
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
            let receipt = host
                .departure(state, *card)
                .ok_or_else(|| invalid_state("Oubliette discard lacks its departure"))?;
            if actor != controller
                || receipt.before.origin != Zone::Hand
                || receipt.before.owner != controller
                || !host.event_at(state, disclosure).is_some_and(|event| {
                    event.cause == cause(entry)
                        && matches!(
                            &event.kind,
                            EventKind::EffectDiscarded {
                                actor,
                                owner,
                                members,
                            } if *actor == controller
                                && *owner == controller
                                && members.as_slice() == [receipt.event]
                        )
                })
            {
                return Err(invalid_state(
                    "Oubliette discard differs from its selected card",
                ));
            }
        }
        for (i, pick) in self.picks.iter().enumerate() {
            let offer = self.offer(host, state, catalog, i)?;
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
            host.validate_zone_continuation(state, catalog, movement)
                .map_err(|e| effect_error(entry, e))?;
        } else if self.order.get(self.picks.len()) != Some(&self.actor)
            || self
                .offer(host, state, catalog, self.picks.len())?
                .cards
                .is_empty()
        {
            return Err(invalid_state("Tomb choice has no active eligible player"));
        }
        Ok(())
    }
    fn slot(
        &self,
        host: &dyn EffectsZonesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        self.validate(host, state, catalog, entry)?;
        if let Some(choice) = self.held_zone_choice() {
            return host.zone_choice_slot(choice);
        }
        let offer = self.offer(host, state, catalog, self.picks.len())?;
        Ok(ChoiceSlot {
            id: SELECTION_CARDS.into(),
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
    fn resume(
        mut self,
        host: &dyn EffectsZonesHost,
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
        self.validate(host, state, catalog, entry)?;
        if let Some(movement) = self.movement.take() {
            let answer = host.decode_zone_choice(movement.choice(), selection)?;
            let progress = host
                .resume_zone_change(state, catalog, movement, answer)
                .map_err(|e| effect_error(entry, e))?;
            return self.commit(host, state, catalog, entry, Some(progress));
        }
        let offer = self.offer(host, state, catalog, self.picks.len())?;
        let pick = decode_selection_cards(
            selection,
            &offer.cards,
            usize::from(offer.required),
            1,
        )?;
        host.seal_tomb_reply(grant, state, entry, &self.path, &pick)?;
        self.picks.push(pick.first().copied());
        self.advance(host, state, catalog, entry)
    }
    fn pending(self, host: &dyn EffectsZonesHost, entry: &StackEntry) -> EffectProgress {
        pending_effect(host, entry, PendingInstruction::Tomb { request: self })
    }
    fn advance(
        mut self,
        host: &dyn EffectsZonesHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<EffectProgress, Error> {
        while let Some(&seat) = self.order.get(self.picks.len()) {
            if !self
                .offer(host, state, catalog, self.picks.len())?
                .cards
                .is_empty()
            {
                self.actor = seat;
                return Ok(self.pending(host, entry));
            }
            self.picks.push(None);
        }
        let proposals = self.proposals(state, entry)?;
        let progress = if proposals.is_empty() {
            None
        } else {
            Some(
                host.prepare_zone_with_options(state, catalog, proposals, Self::options(entry))
                    .map_err(|e| effect_error(entry, e))?,
            )
        };
        self.commit(host, state, catalog, entry, progress)
    }
    fn commit(
        mut self,
        host: &dyn EffectsZonesHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        progress: Option<ZoneProgress>,
    ) -> Result<EffectProgress, Error> {
        let arrivals = match progress {
            Some(ZoneProgress::Awaiting(movement)) => {
                self.actor = movement.choice().actor;
                self.movement = Some(movement);
                return Ok(self.pending(host, entry));
            }
            Some(ZoneProgress::Complete(draft)) => if self.discarding() {
                host.commit_zone_change(state, catalog, draft)
            } else {
                let demands = self
                    .picks
                    .iter()
                    .flatten()
                    .copied()
                    .map(|object| (object, DepartureDemand::default()))
                    .collect();
                host.commit_effect_sacrifices(state, catalog, draft, demands)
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
                    discard = host
                        .publish_effect_discard(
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
                self.advance(host, state, catalog, entry)
            }
            Stage::Sacrifices { discard } => {
                Ok(completed(discard.is_some() || !arrivals.is_empty()))
            }
            Stage::Payment => {
                let mut losses = Vec::new();
                for (seat, pick) in self.order.iter().zip(&self.picks) {
                    if pick.is_none() {
                        let resolved = host
                            .resolve_life_loss(state, catalog, *seat, 2, false)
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
                    host.lose_life_batch(state, catalog, &losses, None, cause(entry))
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
    use np_rules_state_data::state::ObjectId;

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
                    let eligible = vec![(object(1), a), (object(2), b), (object(3), c)];
                    let mut best = 0;
                    let mut role0_viable = [false; 3];
                    for r0 in 0..4 {
                        for r1 in 0..4 {
                            for r2 in 0..4 {
                                let picks = [r0, r1, r2];
                                let used: Vec<_> = picks.iter().copied().filter(|&p| p < 3).collect();
                                let mut uniq = used.clone();
                                uniq.sort_unstable();
                                uniq.dedup();
                                if uniq.len() != used.len() {
                                    continue;
                                }
                                let ok = |role: usize, p: usize| {
                                    p < 3 && (eligible[p].1 & (1 << role)) != 0
                                };
                                let count = usize::from(ok(0, r0))
                                    + usize::from(ok(1, r1))
                                    + usize::from(ok(2, r2));
                                if count > best {
                                    best = count;
                                    role0_viable = [false; 3];
                                }
                                if count == best && ok(0, r0) {
                                    role0_viable[r0] = true;
                                }
                            }
                        }
                    }
                    let offer = role_offer(&eligible, 0);
                    for i in 0..3 {
                        assert_eq!(offer.cards.contains(&object(i as u64 + 1)), role0_viable[i]);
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
        let req_discard = TombRequest {
            stack: np_rules_state_data::state::StackId(1),
            path: InstructionPath::flat(0).unwrap(),
            room: TombChoiceRoom::VeilsOfFear,
            stage: Stage::Payment,
            order: vec![SeatId(0), SeatId(1)],
            picks: vec![Some(object(9))],
            actor: SeatId(1),
            movement: None,
        };
        let p = req_discard.prompt().unwrap();
        assert_eq!(p.prior, vec![(SeatId(0), true, None)]);

        let req_sac = TombRequest {
            room: TombChoiceRoom::SandfallCell,
            ..req_discard
        };
        let p = req_sac.prompt().unwrap();
        assert_eq!(p.prior, vec![(SeatId(0), true, Some(object(9)))]);
    }
}
