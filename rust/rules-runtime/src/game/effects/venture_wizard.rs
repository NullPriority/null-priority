//! Mad Mage: reveal only actual hand arrivals, then offer one immediate free child cast.
//! No play-permission ledger entry survives the room. Rebuild the authorized list
//! from the same draw movements on restore, including after draw replacements.
use super::dungeon::{DungeonId, DungeonRoomRef};
use super::{
    EffectProgress, PendingInstruction, completed, draws, effect_error, invalid_state,
    pending_effect,
};
use crate::game::artifacts::{Catalog, Operation};
use crate::game::events::{self, DrawReason, EventId, EventKind, ExileFace};
use crate::game::scheduler::{NativeDecisionReceipt, SchedulerEvent, StackEntry, StackKind, child_cast};
use crate::game::state::{FaceState, ObjectRef, SeatId, StackId, State, Zone};
use crate::game::wire::{Action, ChoiceSlot, ChoiceValue, Error, ErrorCode, Offer, OfferId, Selection, Target, Viewer};
use serde::{Deserialize, Serialize};

const ROOM: DungeonRoomRef = DungeonRoomRef::new(DungeonId::MadMage, 8);
const SLOT: &str = "captured_draw_cast";

pub(super) fn is_room(catalog: &Catalog, entry: &StackEntry) -> bool {
    entry.object.kind == StackKind::TriggeredAbility
        && entry.instruction == 0
        && catalog.dungeon_room(ROOM).is_some_and(|(card, ability)| {
            card.id == entry.object.program.card
                && entry.object.program.ability.as_ref() == Some(&ability.id)
                && ability.instructions == [Operation::DungeonMadWizardLair]
        })
}

fn announcement(state: &State, parent: StackId) -> Option<(EventId, SeatId, ObjectRef)> {
    let mut rows = events::journal(state).iter().filter_map(|row| {
        let EventKind::Scheduler(SchedulerEvent::StackAdded {
            stack,
            controller,
            disclosure: Some(public),
        }) = &row.kind
        else {
            return None;
        };
        let EventKind::DungeonEntered {
            owner,
            visit,
            source,
            ..
        } = &events::event_at(state, row.cause?)?.kind
        else {
            return None;
        };
        if *stack != parent
            || owner != controller
            || *source != public.source
            || visit.room != ROOM
            || visit.incarnation == 0
            || Some(public.program.card.as_str()) != ROOM.dungeon.ordinary_oracle_id()
            || public.program.ability.as_ref()
                != Some(&format!(
                    "{}:room:front:{}",
                    public.program.card, ROOM.index
                ))
        {
            return None;
        }
        Some((row.id, *controller, public.source))
    });
    let result = rows.next()?;
    rows.next().is_none().then_some(result)
}

pub(super) fn frame(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<EventId, Error> {
    let bad = || invalid_state("Mad Wizard requires the exact public room trigger");
    let (id, actor, source) = announcement(state, entry.id).ok_or_else(bad)?;
    if catalog.schema_version() != 6
        || !is_room(catalog, entry)
        || entry.public_announcement != Some(id)
        || !state.object(source).is_ok_and(|card| {
            card.zone == Zone::Command
                && card.definition == entry.object.program.card
                && card.owner == actor
        })
        || entry.object.controller != actor
        || entry.object.source != Some(source)
        || !entry.targets_checked
        || !entry.object.targets.is_empty()
        || entry.is_copy
        || !entry.reflexive_body.is_empty()
        || entry.paid_cost.is_some()
        || entry.trigger_occurrence.map(|receipt| receipt.cause)
            != events::event_at(state, id).and_then(|row| row.cause)
    {
        return Err(bad());
    }
    Ok(id)
}

// Movement IDs are the causes of the actual public draw occurrences. Neither
// the library predecessor nor a generic hand scan is a legal cast domain.
pub(super) fn captured(
    state: &State,
    actor: SeatId,
    cause: EventId,
) -> Result<(usize, Vec<ExileFace>), Error> {
    let mut attempts = 0;
    let mut faces = Vec::new();
    for movement in events::events_after(state, cause).iter().filter(|row| {
        row.cause == Some(cause) && events::departures::is_library_departure_for(state, row, actor)
    }) {
        attempts += 1;
        let mut draws = events::events_after(state, movement.id)
            .iter()
            .filter(|row| {
                row.cause == Some(movement.id) && matches!(row.kind, EventKind::CardDrawn { .. })
            });
        if !matches!(
            movement.kind,
            EventKind::ZoneChanged {
                destination: Zone::Hand,
                ..
            }
        ) {
            if draws.next().is_some() {
                return Err(invalid_state("replaced movement carried a draw"));
            }
            continue;
        }
        let event = draws
            .next()
            .ok_or_else(|| invalid_state("hand arrival lacks its draw"))?;
        let actual = events::owner_draw_occurrence(state, &Viewer::Seat(actor), event.id)
            .ok_or_else(|| invalid_state("draw lost its private movement proof"))?;
        if draws.next().is_some()
            || actual.reason != DrawReason::Occurrence(Some(cause))
            || faces
                .iter()
                .any(|face: &ExileFace| face.object == actual.object)
        {
            return Err(invalid_state("ambiguous drawn-card identity"));
        }
        faces.push(ExileFace {
            object: actual.object,
            definition: actual.definition,
        });
    }
    Ok((attempts, faces))
}

fn reveal_matches(state: &State, actor: SeatId, cause: EventId, faces: &[ExileFace]) -> bool {
    let mut reveals = events::events_after(state, cause).iter().filter_map(|row| {
        if row.cause != Some(cause) {
            return None;
        }
        if let EventKind::HandRevealed { owner, contents } = &row.kind {
            Some((row.id, *owner, contents))
        } else {
            None
        }
    });
    let Some((id, owner, contents)) = reveals.next() else {
        return false;
    };
    !faces.is_empty()
        && owner == actor
        && contents.as_slice() == faces
        && reveals.next().is_none()
        && !events::events_after(state, id).iter().any(|row| {
            row.cause == Some(cause)
                && events::departures::is_library_departure_for(state, row, actor)
        })
}

pub(crate) fn was_free_cast_source(state: &State, parent: StackId, source: ObjectRef) -> bool {
    let Some((cause, actor, _)) = announcement(state, parent) else {
        return false;
    };
    captured(state, actor, cause).is_ok_and(|(_, faces)| {
        faces.iter().any(|face| face.object == source)
            && reveal_matches(state, actor, cause, &faces)
    })
}

fn checked_faces(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Vec<ExileFace>, Error> {
    let cause = frame(state, catalog, entry)?;
    let actor = entry.object.controller;
    let (attempts, faces) = captured(state, actor, cause)?;
    let expected =
        events::effective_draw_amount_before_attempts(state, catalog, actor, 3, faces.len())
            .map_err(|error| effect_error(entry, error))? as usize;
    let short = state.top_of_library(actor).is_none()
        && state.player(actor).is_ok_and(|p| p.attempted_empty_draw);
    let prohibited = attempts < expected && !short
        && matches!(events::prepare_draw_one(state, catalog, actor, Some(cause))
            .map_err(|error| effect_error(entry, error))?, events::DrawProgress::Prohibited);
    if attempts > expected
        || (attempts < expected && !short && !prohibited)
        || !faces.iter().all(|face| {
            state.object(face.object).is_ok_and(|card| {
                card.zone == Zone::Hand && card.owner == actor && card.definition == face.definition
            })
        })
    {
        return Err(invalid_state(
            "draw count or revealed hand incarnations changed",
        ));
    }
    Ok(faces)
}

pub(crate) fn validate_free_cast(
    state: &State,
    catalog: &Catalog,
    parent: &StackEntry,
    source: ObjectRef,
) -> Result<(), Error> {
    let faces = checked_faces(state, catalog, parent)?;
    if !faces.iter().any(|face| face.object == source)
        || !reveal_matches(
            state,
            parent.object.controller,
            frame(state, catalog, parent)?,
            &faces,
        )
    {
        return Err(invalid_state(
            "free cast was not among this room's revealed hand arrivals",
        ));
    }
    Ok(())
}

pub(super) fn start(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<EffectProgress, Error> {
    frame(state, catalog, entry)?;
    draws::start(state, catalog, entry, entry.object.controller, 3)
}

fn eligible(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    faces: &[ExileFace],
) -> Result<Vec<ObjectRef>, Error> {
    let mut result = Vec::new();
    for face in faces {
        if child_cast::available(state, catalog, entry, face.object, Zone::Hand, u32::MAX)? {
            result.push(face.object);
        }
    }
    Ok(result)
}

fn child_request(source: ObjectRef, face: FaceState) -> child_cast::ChildRequest {
    child_cast::ChildRequest {
        source, limit: u32::MAX, origin: Zone::Hand,
        authority: child_cast::ChildAuthority::WizardDeclaration { face },
    }
}

fn declared_candidates(
    state: &State, catalog: &Catalog, entry: &StackEntry, faces: &[ExileFace],
) -> Result<Vec<Offer>, Error> {
    let mut offers = Vec::new();
    for card in faces {
        let definition = catalog.card(&card.definition)
            .ok_or_else(|| invalid_state("Mad Wizard revealed an unknown definition"))?;
        for (face, _, _) in crate::game::actions::child_cast::resolution_spell_faces(definition) {
            if let Some(child) = child_cast::declare(state, catalog, entry, child_request(card.object, face))? {
                if child.actor != entry.object.controller
                    || offers.iter().any(|offered: &Offer| offered.action == child.offer.action)
                {
                    return Err(invalid_state("Mad Wizard cast offer changed its owner or face"));
                }
                offers.push(child.offer);
            }
        }
    }
    Ok(offers)
}

pub(super) fn finish_draws(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<EffectProgress, Error> {
    let cause = frame(state, catalog, entry)?;
    let faces = checked_faces(state, catalog, entry)?;
    if faces.is_empty() {
        return Ok(completed(true));
    }
    let actor = entry.object.controller;
    events::publish_hand_disclosure(
        state,
        Some(cause),
        EventKind::HandRevealed {
            owner: actor,
            contents: faces.clone(),
        },
    )
    .map_err(|error| effect_error(entry, error))?;
    let declarations = declared_candidates(state, catalog, entry, &faces)?;
    if declarations.is_empty() {
        return Ok(completed(true));
    }
    Ok(pending_effect(
        entry,
        PendingInstruction::WizardCast {
            request: WizardOffer { candidates: Vec::new(), declarations },
        },
    ))
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct WizardOffer {
    candidates: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    declarations: Vec<Offer>,
}

impl WizardOffer {
    pub(super) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        let faces = checked_faces(state, catalog, entry)?;
        let exact_offers = if self.declarations.is_empty() {
            !self.candidates.is_empty() && self.candidates == eligible(state, catalog, entry, &faces)?
        } else {
            self.candidates.is_empty() && self.declarations == declared_candidates(state, catalog, entry, &faces)?
        };
        if !exact_offers || !reveal_matches(
                state,
                entry.object.controller,
                frame(state, catalog, entry)?,
                &faces,
            )
        {
            return Err(invalid_state(
                "Mad Wizard cast domain no longer matches the reveal",
            ));
        }
        Ok(())
    }
    pub(super) fn declared_offers(
        &self, state: &State, catalog: &Catalog, entry: &StackEntry,
    ) -> Result<Vec<Offer>, Error> {
        self.validate(state, catalog, entry)?;
        let mut offers = self.declarations.clone();
        for (i, offer) in offers.iter_mut().enumerate() {
            offer.id = OfferId(i as u32 + 1);
        }
        Ok(offers)
    }

    fn request_for(state: &State, catalog: &Catalog, action: &Action)
        -> Result<child_cast::ChildRequest, Error>
    {
        let Action::Cast { source, ability } = action else {
            return Err(invalid_state("Mad Wizard expects a cast of its revealed card"));
        };
        let definition = catalog.card(&state.object(*source)?.definition)
            .ok_or_else(|| invalid_state("Mad Wizard lost the revealed definition"))?;
        let mut matching = crate::game::actions::child_cast::resolution_spell_faces(definition)
            .into_iter().filter(|(_, spell, _)| spell.id == *ability);
        let (face, _, _) = matching.next().ok_or_else(|| invalid_state("Mad Wizard lost the selected face"))?;
        if matching.next().is_some() {
            return Err(invalid_state("Mad Wizard cast face is ambiguous"));
        }
        Ok(child_request(*source, face))
    }

    pub(super) fn quote_declared(
        &self, state: &State, catalog: &Catalog, entry: &StackEntry, offer: &Offer, prefix: &Selection,
    ) -> Result<crate::game::actions::PaymentQuote, Error> {
        if !self.declared_offers(state, catalog, entry)?.contains(offer) {
            return Err(invalid_state("Mad Wizard cast is outside its saved declaration"));
        }
        child_cast::quote_declared(state, catalog, entry, Self::request_for(state, catalog, &offer.action)?, prefix)
    }

    pub(super) fn slot(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        self.validate(state, catalog, entry)?;
        let mut options = self
            .candidates
            .iter()
            .map(|&object| ChoiceValue::Target {
                target: Target::Object { object },
            })
            .collect::<Vec<_>>();
        options.push(ChoiceValue::Option {
            id: "decline".into(),
        });
        Ok(ChoiceSlot {
            id: SLOT.into(),
            min: 1,
            max: 1,
            options,
        })
    }
    fn decode(&self, selection: &Selection) -> Result<Option<ObjectRef>, Error> {
        let bad = || {
            Error::new(
                ErrorCode::InvalidSelection,
                "expected one revealed card or decline",
            )
        };
        let [choice] = selection.choices.as_slice() else {
            return Err(bad());
        };
        if choice.slot != SLOT {
            return Err(bad());
        }
        match choice.values.as_slice() {
            [ChoiceValue::Option { id }] if id == "decline" => Ok(None),
            [
                ChoiceValue::Target {
                    target: Target::Object { object },
                },
            ] if self.candidates.contains(object) => Ok(Some(*object)),
            _ => Err(bad()),
        }
    }
    pub(super) fn resume(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        grant: &NativeDecisionReceipt,
        selection: &Selection,
    ) -> Result<EffectProgress, Error> {
        self.validate(state, catalog, entry)?;
        if grant.actor() != entry.object.controller {
            return Err(invalid_state("wrong revealed cast pilot"));
        }
        if let Some(offer) = self.declarations.iter().find(|offer| grant.matches_child_action(&offer.action)) {
            let request = Self::request_for(state, catalog, &offer.action)?;
            child_cast::cast_declared(state, catalog, entry, request, selection, grant)?;
            return Ok(completed(true));
        }
        if let Some(source) = self.decode(selection)? {
            validate_free_cast(state, catalog, entry, source)?;
            child_cast::cast(
                state,
                catalog,
                entry,
                source,
                Zone::Hand,
                u32::MAX,
                &Selection {
                    choices: Vec::new(),
                },
            )?;
        }
        Ok(completed(true))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::state::ObjectId;
    use crate::game::wire::ChoiceInput;

    #[test]
    fn captured_draw_choice_rejects_other_incarnations_and_extra_fields() {
        let one = ObjectRef {
            id: ObjectId(1),
            incarnation: 1,
        };
        let other = ObjectRef {
            id: ObjectId(2),
            incarnation: 1,
        };
        let old = ObjectRef {
            id: one.id,
            incarnation: 0,
        };
        let offer = WizardOffer {
            candidates: vec![one], declarations: Vec::new(),
        };
        let sealed = serde_json::to_vec(&offer).unwrap();
        let restored: WizardOffer = serde_json::from_slice(&sealed).unwrap();
        let select = |values| Selection {
            choices: vec![ChoiceInput {
                slot: SLOT.into(),
                values,
            }],
        };
        let pick = |object| ChoiceValue::Target {
            target: Target::Object { object },
        };
        assert_eq!(
            restored.decode(&select(vec![pick(one)])).unwrap(),
            Some(one)
        );
        assert_eq!(
            restored
                .decode(&select(vec![ChoiceValue::Option {
                    id: "decline".into()
                }]))
                .unwrap(),
            None
        );
        for bad in [
            vec![],
            vec![pick(other)],
            vec![pick(old)],
            vec![pick(one), pick(one)],
        ] {
            assert!(restored.decode(&select(bad)).is_err());
        }
        assert_eq!(serde_json::to_vec(&restored).unwrap(), sealed);
        for op in ["dungeon_mad_wizard_lair", "dungeon_runestone_caverns"] {
            assert!(
                serde_json::from_value::<Operation>(serde_json::json!({"op":op,"extra":1}))
                    .is_err()
            );
        }
    }
}
