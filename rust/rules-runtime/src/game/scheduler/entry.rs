//! Authorization adapter for a single Events-owned battlefield entry fork.

use super::{
    EFFECT_CHOICE_OFFER, NativeDecisionReceipt, SchedulerEvent, StackKind, invalid_state, live,
    stack,
};
use crate::game::actions::{LandAnnouncement, PendingLandPlay};
use crate::game::artifacts::{Catalog, ManaColor};
use crate::game::events::{
    self, EventId, EventKind, ZoneChoice, ZoneChoiceKind, ZoneContinuation, ZoneSelection,
};
use crate::game::state::{ObjectRef, SeatId, StackId, State, Zone};
use crate::game::wire::{
    Action, ChoiceSlot, ChoiceValue, DecisionId, Error, ErrorCode, Offer, Selection,
};
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub(super) enum EntryResume {
    Land {
        announcement: LandAnnouncement,
        original_decision: DecisionId,
        accepted_revision: u64,
        land_plays_before: u32,
        intent: EventId,
    },
    Spell {
        stack: StackId,
        source: ObjectRef,
        instruction: usize,
    },
    TurnDraw {
        actor: SeatId,
        turn_sequence: u64,
        step_occurrence: u64,
        beginning: EventId,
    },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct EntryFrame {
    pub(super) resume: EntryResume,
    pub(super) zone: ZoneContinuation,
}

impl EntryFrame {
    pub(super) fn from_land(
        state: &mut State,
        pending: PendingLandPlay,
        grant: NativeDecisionReceipt,
    ) -> Result<Self, Error> {
        let announcement = pending.announcement;
        if announcement.actor != grant.actor() {
            return Err(invalid_state("Land entry changed its acting pilot"));
        }
        let land_plays_before = state.player(announcement.actor)?.land_plays_remaining;
        let intent = events::emit(
            state,
            EventKind::Scheduler(SchedulerEvent::LandEntryAccepted {
                actor: announcement.actor,
                source: announcement.source,
                permission: announcement.permission,
                decision: grant.decision(),
                revision: grant.revision(),
                land_plays: land_plays_before,
            }),
        )?;
        Ok(Self {
            resume: EntryResume::Land {
                announcement,
                original_decision: grant.decision(),
                accepted_revision: grant.revision(),
                land_plays_before,
                intent,
            },
            zone: pending.continuation,
        })
    }

    /// The stored zone basis and the outer acknowledged action must both
    /// remain exact before an actor can receive or consume its offer.
    pub(super) fn validate(
        &self,
        catalog: &Catalog,
        state: &State,
        actor: SeatId,
    ) -> Result<(), Error> {
        let choice = self.zone.choice();
        let [proposal] = self.zone.proposals() else {
            return Err(invalid_state(
                "Entry choice no longer owns exactly one arrival",
            ));
        };
        if choice.actor != actor || !live(state, actor) || choice.object != proposal.object {
            return Err(invalid_state(
                "Saved entry does not match its affected actor or arrival",
            ));
        }
        if !matches!(self.resume, EntryResume::TurnDraw { .. })
            && (proposal.destination != Zone::Battlefield
                || matches!(choice.kind, ZoneChoiceKind::CommanderDestination))
        {
            return Err(invalid_state("Saved entry changed its battlefield arrival"));
        }
        match &self.resume {
            EntryResume::Land {
                announcement,
                original_decision,
                accepted_revision,
                land_plays_before,
                intent,
            } => {
                let turn = super::turn(state);
                let actor = announcement.actor;
                let accepted = events::event_at(state, *intent).is_some_and(|row| {
                    matches!(
                        &row.kind,
                        EventKind::Scheduler(SchedulerEvent::LandEntryAccepted {
                            actor: owner, source, permission, decision, revision, land_plays,
                        }) if (*owner, *source, *permission, decision, revision, land_plays)
                            == (announcement.actor, announcement.source, announcement.permission,
                                original_decision, accepted_revision, land_plays_before)
                    )
                });
                if announcement.source != proposal.object
                    || proposal.origin
                        != if announcement.permission.is_some() {
                            Zone::Exile
                        } else {
                            Zone::Hand
                        }
                    || announcement.permission.is_none() && proposal.owner != actor
                    || turn.active != actor
                    || !super::policies::clock_step(state).main_phase()
                    || !stack(state).is_empty()
                    || !live(state, actor)
                    || original_decision.0 == 0
                    || original_decision.0 >= state.scheduler.next_decision
                    || *accepted_revision == 0
                    || *accepted_revision > state.revision()
                    || !accepted
                    || *land_plays_before == 0
                    || state.player(actor)?.land_plays_remaining != *land_plays_before
                {
                    return Err(invalid_state(
                        "Saved land entry lost its original authorized action",
                    ));
                }
            }
            EntryResume::Spell {
                stack: id,
                source,
                instruction,
            } => {
                let entry = stack(state)
                    .last()
                    .ok_or_else(|| invalid_state("Entry choice lost its resolving spell"))?;
                if entry.id != *id
                    || entry.object.kind != StackKind::Spell
                    || !entry.targets_checked
                    || entry.instruction != *instruction
                    || entry.object.source != Some(*source)
                    || *source != proposal.object
                    || proposal.origin != Zone::Stack
                {
                    return Err(invalid_state("Saved entry changed its resolving spell"));
                }
            }
            EntryResume::TurnDraw {
                actor,
                turn_sequence,
                step_occurrence,
                beginning,
            } => {
                let turn = super::turn(state);
                let event = events::journal(state).iter().rev().find(|row| {
                    matches!(
                        row.kind,
                        EventKind::Scheduler(SchedulerEvent::StepBegan { .. })
                    )
                });
                if *actor != choice.actor
                    || *actor != proposal.owner
                    || *actor != turn.active
                    || turn.number != *turn_sequence
                    || turn.step != super::Step::Draw
                    || state.scheduler.step_occurrence != *step_occurrence
                    || !stack(state).is_empty()
                    || proposal.origin != Zone::Library
                    || proposal.destination != Zone::Hand
                    || state.objects_in(*actor, Zone::Library).last() != Some(&proposal.object.id)
                    || !matches!(event.map(|row| (row.id, &row.kind)), Some((id, EventKind::Scheduler(SchedulerEvent::StepBegan { active, step: super::Step::Draw }))) if id == *beginning && active == actor)
                {
                    return Err(invalid_state(
                        "Saved draw choice changed its actual draw step",
                    ));
                }
                events::validate_draw_continuation(
                    state,
                    catalog,
                    *actor,
                    Some(*beginning),
                    &self.zone,
                )?;
                return Ok(());
            }
        }
        events::validate_zone_continuation(state, catalog, &self.zone)?;
        Ok(())
    }

    pub(super) fn offer(&self) -> Result<Offer, Error> {
        Ok(Offer {
            id: EFFECT_CHOICE_OFFER,
            action: Action::Choose,
            choices: vec![zone_choice_slot(self.zone.choice())?],
        })
    }

    pub(super) fn authorized_prompt<'a>(
        &'a self,
        catalog: &Catalog,
        state: &State,
        viewer: SeatId,
    ) -> Result<Option<(crate::game::wire::OfferId, &'a ZoneChoice)>, Error> {
        let choice = self.zone.choice();
        if choice.actor != viewer
            || !live(state, viewer)
            || matches!(choice.kind, ZoneChoiceKind::CommanderDestination)
        {
            return Ok(None);
        }
        self.validate(catalog, state, viewer)?;
        Ok(Some((EFFECT_CHOICE_OFFER, choice)))
    }
}

pub(crate) fn zone_choice_slot(choice: &ZoneChoice) -> Result<ChoiceSlot, Error> {
    let options = match &choice.kind {
        ZoneChoiceKind::CommanderDestination => return Ok(super::choices::zone_replacement_slot()),
        ZoneChoiceKind::EntryPayLife { amount } if *amount > 0 => life_options().into(),
        ZoneChoiceKind::EntryColor { colors } if !colors.is_empty() => {
            let mut options = Vec::with_capacity(colors.len());
            for &color in colors {
                let id = color_id(color)
                    .ok_or_else(|| invalid_state("Entry designates a color, not colorless mana"))?;
                if options.iter().any(|(prior, _)| *prior == id) {
                    return Err(invalid_state("Entry choice duplicated an offered color"));
                }
                options.push((id, ZoneSelection::ChooseColor { color }));
            }
            options
        }
        _ => return Err(invalid_state("Entry choice has an empty domain")),
    };
    Ok(ChoiceSlot {
        id: slot_id(&choice.kind).to_owned(),
        min: 1,
        max: 1,
        options: options
            .into_iter()
            .map(|(id, _)| ChoiceValue::Option { id: id.to_owned() })
            .collect(),
    })
}

pub(crate) fn decode_zone_choice(
    choice: &ZoneChoice,
    reply: &Selection,
) -> Result<ZoneSelection, Error> {
    if matches!(choice.kind, ZoneChoiceKind::CommanderDestination) {
        return super::choices::decode_zone_replacement(reply);
    }
    let slot = zone_choice_slot(choice)?;
    let [input] = reply.choices.as_slice() else {
        return Err(invalid_reply());
    };
    let [selected @ ChoiceValue::Option { id }] = input.values.as_slice() else {
        return Err(invalid_reply());
    };
    if slot.id != input.slot || !slot.accepts(selected) {
        return Err(invalid_reply());
    }
    match &choice.kind {
        ZoneChoiceKind::EntryPayLife { .. } => life_options()
            .into_iter()
            .find_map(|(candidate, answer)| (candidate == id.as_str()).then_some(answer)),
        ZoneChoiceKind::EntryColor { colors } => colors
            .iter()
            .copied()
            .find(|&color| color_id(color) == Some(id.as_str()))
            .map(|color| ZoneSelection::ChooseColor { color }),
        ZoneChoiceKind::CommanderDestination => None,
    }
    .ok_or_else(invalid_reply)
}

fn slot_id(kind: &ZoneChoiceKind) -> &'static str {
    match kind {
        ZoneChoiceKind::CommanderDestination => "replacement",
        ZoneChoiceKind::EntryPayLife { .. } => "entry_life",
        ZoneChoiceKind::EntryColor { .. } => "entry_color",
    }
}

fn life_options() -> [(&'static str, ZoneSelection); 2] {
    [
        ("pay_life", ZoneSelection::PayLife),
        ("enter_tapped", ZoneSelection::EnterTapped),
    ]
}

fn color_id(color: ManaColor) -> Option<&'static str> {
    ["W", "U", "B", "R", "G"].get(color.index()).copied()
}

fn invalid_reply() -> Error {
    Error::new(
        ErrorCode::InvalidSelection,
        "Reply does not match the held entry choice",
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::state::ObjectId;
    use crate::game::wire::ChoiceInput;

    fn choice(kind: ZoneChoiceKind) -> ZoneChoice {
        ZoneChoice {
            actor: SeatId(1),
            object: ObjectRef {
                id: ObjectId(1),
                incarnation: 2,
            },
            destination: Zone::Battlefield,
            kind,
        }
    }

    fn reply(slot: &str, option: &str) -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: slot.into(),
                values: vec![ChoiceValue::Option { id: option.into() }],
            }],
        }
    }

    #[test]
    fn a_held_color_accepts_its_exact_offer_only() {
        let held = choice(ZoneChoiceKind::EntryColor {
            colors: [
                ManaColor::White,
                ManaColor::Blue,
                ManaColor::Black,
                ManaColor::Red,
                ManaColor::Green,
            ],
        });
        assert_eq!(
            ZoneSelection::ChooseColor {
                color: ManaColor::Blue
            },
            decode_zone_choice(&held, &reply("entry_color", "U")).unwrap()
        );
        assert!(decode_zone_choice(&held, &reply("entry_color", "C")).is_err());
        assert!(decode_zone_choice(&held, &reply("entry_life", "U")).is_err());
    }

    #[test]
    fn a_life_choice_requires_one_reply_and_preserves_the_old_commander_slot() {
        let held = choice(ZoneChoiceKind::EntryPayLife { amount: 2 });
        assert_eq!(
            ZoneSelection::EnterTapped,
            decode_zone_choice(&held, &reply("entry_life", "enter_tapped")).unwrap()
        );
        assert!(decode_zone_choice(&held, &Selection::default()).is_err());
        assert!(decode_zone_choice(&held, &reply("replacement", "command")).is_err());
        let commander = choice(ZoneChoiceKind::CommanderDestination);
        assert_eq!("replacement", zone_choice_slot(&commander).unwrap().id);
    }
}
