//! Mad Mage: reveal only actual hand arrivals, then offer one immediate free child cast.
//! No play-permission ledger entry survives the room. Rebuild the authorized list
//! from the same draw movements on restore, including after draw replacements.

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::effects::venture_wizard::{WizardOffer};

use super::dungeon::{DungeonId, DungeonRoomRef};
use super::{
    EffectProgress, PendingInstruction, completed, effect_error, invalid_state,
    pending_effect,
};
use crate::host::{ChildAuthority, ChildRequest, EffectsRulesHost};
use np_card_program::artifacts::Operation;
use np_rules_state_data::artifacts::Catalog;
use crate::event_reads as events;
use np_rules_state_data::events::{EventId, EventKind, ExileFace};
use np_rules_state_data::scheduler::{NativeDecisionReceipt, StackEntry, StackKind};
use np_rules_state_data::state::{FaceState, ObjectRef, SeatId, StackId, State, Zone};
use np_rules_state_data::wire::{Action, ChoiceSlot, ChoiceValue, Error, ErrorCode, Offer, OfferId, Selection, Target, Viewer};
use serde::{Deserialize, Serialize};

const ROOM: DungeonRoomRef = DungeonRoomRef::new(DungeonId::MadMage, 8);
const SLOT: &str = "captured_draw_cast";

pub fn is_room(catalog: &Catalog, entry: &StackEntry) -> bool {
    entry.object.kind == StackKind::TriggeredAbility
        && entry.instruction == 0
        && catalog.dungeon_room(ROOM).is_some_and(|(card, ability)| {
            card.id == entry.object.program.card
                && entry.object.program.ability.as_ref() == Some(&ability.id)
                && ability.instructions == [Operation::DungeonMadWizardLair]
        })
}

pub fn disclosed_copy(
    host: &dyn EffectsRulesHost,
    state: &State, catalog: &Catalog, entry: &StackEntry, _source: ObjectRef,
) -> bool {
    is_room(catalog, entry)
        && host.dungeon_announcement(state, entry.id).is_some_and(|(_, _, _, copied)| copied)
}

pub fn frame(
    host: &dyn EffectsRulesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<EventId, Error> {
    let bad = || invalid_state("Mad Wizard requires the exact public room trigger");
    let (id, entered, controller, copied) = host.dungeon_announcement(state, entry.id).ok_or_else(bad)?;
    let origin_valid = if copied {
        entry.trigger_occurrence.is_none() && entry.trigger_declaration.is_none()
            && matches!(entry.trigger_context, np_rules_state_data::events::TriggerContext::None)
    } else {
        entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == entered)
    };
    if catalog.schema_version() != 6 || !is_room(catalog, entry)
        || entry.public_announcement != Some(id) || entry.is_copy != copied
        || entry.object.controller != controller
        || !entry.targets_checked || !entry.object.targets.is_empty()
        || !entry.reflexive_body.is_empty() || entry.paid_cost.is_some()
        || entry.action_announcement.is_some() || !origin_valid
    {
        return Err(bad());
    }
    Ok(id)
}

// Movement IDs are the causes of the actual public draw occurrences. Neither
// the library predecessor nor a generic hand scan is a legal cast domain.
pub fn captured(
    host: &dyn EffectsRulesHost,
    state: &State,
    actor: SeatId,
    cause: EventId,
) -> Result<(usize, Vec<ExileFace>), Error> {
    let mut attempts = 0;
    let mut faces = Vec::new();
    for movement in crate::event_reads::events_after(state, cause).iter().filter(|row| {
        row.cause == Some(cause)
            && matches!(row.kind, EventKind::ZoneChanged { origin: Zone::Library, .. })
    }) {
        attempts += 1;
        let mut draws = crate::event_reads::events_after(state, movement.id)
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
        let (object, definition, reason) = host.owner_draw_object(state, actor, event.id)
            .ok_or_else(|| invalid_state("draw lost its private movement proof"))?;
        if draws.next().is_some()
            || reason != Some(cause)
            || faces
                .iter()
                .any(|face: &ExileFace| face.object == object)
        {
            return Err(invalid_state("ambiguous drawn-card identity"));
        }
        faces.push(ExileFace {
            object,
            definition,
        });
    }
    Ok((attempts, faces))
}

fn reveal_matches(state: &State, actor: SeatId, cause: EventId, faces: &[ExileFace]) -> bool {
    let mut reveals = crate::event_reads::events_after(state, cause).iter().filter_map(|row| {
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
        && !crate::event_reads::events_after(state, id).iter().any(|row| {
            row.cause == Some(cause)
                && matches!(row.kind, EventKind::ZoneChanged { origin: Zone::Library, .. })
        })
}

pub fn was_free_cast_source(
    host: &dyn EffectsRulesHost,
    state: &State, parent: StackId, announcement: EventId, source: ObjectRef,
) -> bool {
    let Some((id, _, actor, _)) = host.dungeon_announcement(state, parent) else {
        return false;
    };
    if id != announcement { return false; }
    captured(host, state, actor, id).is_ok_and(|(_, faces)| {
        faces.iter().any(|face| face.object == source)
            && reveal_matches(state, actor, id, &faces)
    })
}

fn checked_faces(
    host: &dyn EffectsRulesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Vec<ExileFace>, Error> {
    let cause = frame(host, state, catalog, entry)?;
    let actor = entry.object.controller;
    let (attempts, faces) = captured(host, state, actor, cause)?;
    if attempts > 3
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

pub fn validate_free_cast(
    host: &dyn EffectsRulesHost,
    state: &State,
    catalog: &Catalog,
    parent: &StackEntry,
    source: ObjectRef,
) -> Result<(), Error> {
    let faces = checked_faces(host, state, catalog, parent)?;
    if !faces.iter().any(|face| face.object == source)
        || !reveal_matches(
            state,
            parent.object.controller,
            frame(host, state, catalog, parent)?,
            &faces,
        )
    {
        return Err(invalid_state(
            "free cast was not among this room's revealed hand arrivals",
        ));
    }
    Ok(())
}

pub fn start(
    host: &dyn EffectsRulesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<EffectProgress, Error> {
    frame(host, state, catalog, entry)?;
    host.draws_start(state, catalog, entry, entry.object.controller, 3)
}

fn eligible(
    host: &dyn EffectsRulesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    faces: &[ExileFace],
) -> Result<Vec<ObjectRef>, Error> {
    let mut result = Vec::new();
    for face in faces {
        if host.child_cast_declare(state, catalog, entry, child_request(face.object, FaceState::Front))?.is_some() {
            result.push(face.object);
        }
    }
    Ok(result)
}

fn child_request(source: ObjectRef, face: FaceState) -> ChildRequest {
    ChildRequest {
        source,
        origin: Zone::Hand,
        limit: u32::MAX,
        authority: ChildAuthority::WizardDeclaration { face },
    }
}

fn declared_candidates(
    host: &dyn EffectsRulesHost, state: &State, catalog: &Catalog, entry: &StackEntry, faces: &[ExileFace],
) -> Result<Vec<Offer>, Error> {
    let mut offers = Vec::new();
    for card in faces {
        if let Some(offer) = host.child_cast_declare(state, catalog, entry, child_request(card.object, FaceState::Front))? {
            if offers.iter().any(|offered: &Offer| offered.action == offer.action) {
                return Err(invalid_state("Mad Wizard cast offer changed its owner or face"));
            }
            offers.push(offer);
        }
    }
    Ok(offers)
}

pub fn finish_draws(
    host: &dyn EffectsRulesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<EffectProgress, Error> {
    let cause = frame(host, state, catalog, entry)?;
    let faces = checked_faces(host, state, catalog, entry)?;
    if faces.is_empty() {
        return Ok(completed(true));
    }
    let actor = entry.object.controller;
    host.emit_caused(
        state,
        cause,
        EventKind::HandRevealed {
            owner: actor,
            contents: faces.clone(),
        },
    )
    .map_err(|error| effect_error(entry, error))?;
    let declarations = declared_candidates(host, state, catalog, entry, &faces)?;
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


pub trait WizardOfferExt: Sized {
    fn request_for(state: &State, catalog: &Catalog, action: &Action)
        -> Result<ChildRequest, Error>;
    fn validate(
        &self,
        host: &dyn EffectsRulesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn declared_offers(
        &self, host: &dyn EffectsRulesHost, state: &State, catalog: &Catalog, entry: &StackEntry,
    ) -> Result<Vec<Offer>, Error>;
    fn slot(
        &self,
        host: &dyn EffectsRulesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error>;
    fn decode(&self, selection: &Selection) -> Result<Option<ObjectRef>, Error>;
    fn resume(
        self,
        host: &dyn EffectsRulesHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        grant: &NativeDecisionReceipt,
        selection: &Selection,
    ) -> Result<EffectProgress, Error>;
}

impl WizardOfferExt for WizardOffer {
    fn validate(
        &self,
        host: &dyn EffectsRulesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        let faces = checked_faces(host, state, catalog, entry)?;
        let exact_offers = if self.declarations.is_empty() {
            !self.candidates.is_empty() && self.candidates == eligible(host, state, catalog, entry, &faces)?
        } else {
            self.candidates.is_empty() && self.declarations == declared_candidates(host, state, catalog, entry, &faces)?
        };
        if !exact_offers || !reveal_matches(
                state,
                entry.object.controller,
                frame(host, state, catalog, entry)?,
                &faces,
            )
        {
            return Err(invalid_state(
                "Mad Wizard cast domain no longer matches the reveal",
            ));
        }
        Ok(())
    }
    fn declared_offers(
        &self, host: &dyn EffectsRulesHost, state: &State, catalog: &Catalog, entry: &StackEntry,
    ) -> Result<Vec<Offer>, Error> {
        self.validate(host, state, catalog, entry)?;
        let mut offers = self.declarations.clone();
        for (i, offer) in offers.iter_mut().enumerate() {
            offer.id = OfferId(i as u32 + 1);
        }
        Ok(offers)
    }
    fn request_for(state: &State, _catalog: &Catalog, action: &Action)
        -> Result<ChildRequest, Error>
    {
        let Action::Cast { source, .. } = action else {
            return Err(invalid_state("Mad Wizard expects a cast of its revealed card"));
        };
        let _card = state.object(*source)?;
        Ok(child_request(*source, FaceState::Front))
    }
    fn slot(
        &self,
        host: &dyn EffectsRulesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        self.validate(host, state, catalog, entry)?;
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
    fn resume(
        self,
        host: &dyn EffectsRulesHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        grant: &NativeDecisionReceipt,
        selection: &Selection,
    ) -> Result<EffectProgress, Error> {
        self.validate(host, state, catalog, entry)?;
        if grant.actor() != entry.object.controller {
            return Err(invalid_state("wrong revealed cast pilot"));
        }
        if let Some(offer) = self.declarations.iter().find(|offer| grant.matches_child_action(&offer.action)) {
            let request = Self::request_for(state, catalog, &offer.action)?;
            host.child_cast_cast_declared(state, catalog, entry, request, selection, grant)?;
            return Ok(completed(true));
        }
        if let Some(source) = self.decode(selection)? {
            validate_free_cast(host, state, catalog, entry, source)?;
            host.child_cast_cast_declared(
                state,
                catalog,
                entry,
                child_request(source, FaceState::Front),
                &Selection { choices: Vec::new() },
                grant,
            )?;
        }
        Ok(completed(true))
    }
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::ext_prelude::*;
    use super::*;
    use np_rules_state_data::state::ObjectId;
    use np_rules_state_data::wire::ChoiceInput;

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
