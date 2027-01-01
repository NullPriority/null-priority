//! Authorization adapter for a single Events-owned battlefield entry fork.

use super::{
    EFFECT_CHOICE_OFFER, NativeDecisionReceipt, SchedulerEvent, StackKind, invalid_state, live,
    stack,
};
use crate::game::actions::{LandAnnouncement, PendingLandPlay};
use crate::game::artifacts::{
    AbilityKind, CardDefinition, CardType, CastPermission, Catalog, Keyword, ManaColor,
    TopOfLibraryFilter,
};
use crate::game::effects::action_permission_rules::{
    can_play_forest_from_own_graveyard,
    has_battlefield_top_library_land_action_permission,
};
use crate::game::effects::static_permissions::{
    StaticActionPermission, StaticPermissionSource, can_play_land_from_own_graveyard,
};
use crate::game::events::{
    self, EventId, EventKind, ZoneChoice, ZoneChoiceKind, ZoneContinuation, ZoneProposal,
    ZoneSelection,
};
use crate::game::layers::{CharacteristicRead, active_source_abilities};
use crate::game::state::{ObjectRef, SeatId, SiegeMode, StackId, State, Zone};
use crate::game::wire::{
    Action, ChoiceSlot, ChoiceValue, DecisionId, Error, ErrorCode, Offer, Selection, Target,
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
        #[serde(default, skip_serializing_if = "super::miracle::zero_u32")]
        remaining: u32,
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
                validate_land_resume_permission(catalog, state, announcement, proposal)?;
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
                if let Some(enchant) = super::execution::spell_aura_enchant(catalog, state, entry) {
                    if proposal.controller != Some(entry.object.controller)
                        || self.zone.options() != &crate::game::events::ZoneOptions::default()
                        || !matches!(super::execution::prepare_aura_spell_placement(catalog, state, entry, &enchant)?,
                            crate::game::attachments::AuraEntryProgress::Attach(_))
                    {
                        return Err(invalid_state("Saved Aura entry lost its chosen recipient or normal entry options"));
                    }
                }
                if crate::game::actions::sneak::is_cast(entry)
                    && self.zone.options() != &crate::game::actions::sneak::resolution_options(
                        state, entry, *source,
                    )?
                {
                    return Err(invalid_state("Saved Sneak entry changed its tapped arrival"));
                }
            }
            EntryResume::TurnDraw {
                actor,
                turn_sequence,
                step_occurrence,
                beginning,
                remaining,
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
                    || *remaining > events::effective_draw_amount(state, catalog, *actor, 1)?.saturating_sub(1)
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
        ZoneChoiceKind::EntryPayLife { amount } if *amount > 0 => life_options()
            .into_iter()
            .map(|(id, _)| ChoiceValue::Option { id: id.to_owned() })
            .collect(),
        ZoneChoiceKind::EntryColor { colors } if !colors.is_empty() => {
            let mut options = Vec::with_capacity(colors.len());
            let mut seen = Vec::with_capacity(colors.len());
            for &color in colors {
                let id = color_id(color)
                    .ok_or_else(|| invalid_state("Entry designates a color, not colorless mana"))?;
                if seen.contains(&id) {
                    return Err(invalid_state("Entry choice duplicated an offered color"));
                }
                seen.push(id);
                options.push(ChoiceValue::Option { id: id.to_owned() });
            }
            options
        }
        ZoneChoiceKind::EntrySiegeMode => siege_mode_options()
            .into_iter()
            .map(|(id, _)| ChoiceValue::Option { id: id.to_owned() })
            .collect(),
        ZoneChoiceKind::EntryOptionalCounters { .. } => optional_counters_options()
            .into_iter()
            .map(|(id, _)| ChoiceValue::Option { id: id.to_owned() })
            .collect(),
        ZoneChoiceKind::EntryKeywordCounter { options } => options.iter()
            .map(|keyword| ChoiceValue::Option { id: keyword.name().replace(' ', "_") })
            .collect(),
        ZoneChoiceKind::EntryRiot { .. } => riot_options()
            .into_iter()
            .map(|(id, _)| ChoiceValue::Option { id: id.to_owned() })
            .collect(),
        ZoneChoiceKind::EntryTribute { .. } => tribute_options()
            .into_iter()
            .map(|(id, _)| ChoiceValue::Option { id: id.to_owned() })
            .collect(),
        ZoneChoiceKind::EntryReadAhead { chapters }
            if !chapters.is_empty()
                && chapters[0] > 0
                && !chapters.windows(2).any(|pair| pair[0] >= pair[1]) =>
        {
            chapters
                .iter()
                .map(|chapter| ChoiceValue::Option {
                    id: chapter.to_string(),
                })
                .collect()
        }
        ZoneChoiceKind::EntryCreatureType { options } if options.is_empty() => {
            vec![ChoiceValue::NonEmptyText]
        }
        ZoneChoiceKind::EntryCreatureType { options } => {
            let mut values = Vec::with_capacity(options.len());
            let mut seen: Vec<String> = Vec::with_capacity(options.len());
            for option in options {
                let normalized = option.trim();
                if normalized.is_empty()
                    || normalized.chars().count() > 256
                    || normalized.chars().any(char::is_control)
                {
                    return Err(invalid_state("Entry creature type option is invalid"));
                }
                if seen
                    .iter()
                    .any(|prior| prior.eq_ignore_ascii_case(normalized))
                {
                    return Err(invalid_state("Entry choice duplicated a creature type"));
                }
                seen.push(normalized.to_owned());
                values.push(ChoiceValue::Option {
                    id: normalized.to_owned(),
                });
            }
            values
        }
        ZoneChoiceKind::EntryPlayer { candidates }
        | ZoneChoiceKind::EntryOpponent { candidates }
            if !candidates.is_empty() =>
        {
            let mut values = Vec::with_capacity(candidates.len());
            let mut seen = Vec::with_capacity(candidates.len());
            for &seat in candidates {
                if seen.contains(&seat) {
                    return Err(invalid_state("Entry choice duplicated an offered player"));
                }
                seen.push(seat);
                values.push(ChoiceValue::Target {
                    target: Target::Player { seat },
                });
            }
            values
        }
        ZoneChoiceKind::EntryLandSacrifice { candidates } if !candidates.is_empty() =>
            candidates.iter().map(|&object| ChoiceValue::CostObject { object }).collect(),
        ZoneChoiceKind::RevealFromHand { candidates } => {
            let mut values = Vec::with_capacity(candidates.len() + 1);
            let mut seen = Vec::with_capacity(candidates.len());
            for &object in candidates {
                if seen.contains(&object) {
                    return Err(invalid_state("Entry choice duplicated an offered card"));
                }
                seen.push(object);
                values.push(ChoiceValue::CostObject { object });
            }
            values.push(ChoiceValue::Option {
                id: "decline".to_owned(),
            });
            values
        }
        _ => return Err(invalid_state("Entry choice has an empty domain")),
    };
    Ok(ChoiceSlot {
        id: slot_id(&choice.kind).to_owned(),
        min: 1,
        max: 1,
        options,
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
    match &choice.kind {
        ZoneChoiceKind::EntryCreatureType { options } if options.is_empty() => {
            let value = super::choices::exact_single_value(reply, &slot.id)
                .map_err(|_| invalid_reply())?;
            if !slot.accepts(value) {
                return Err(invalid_reply());
            }
            let ChoiceValue::Text { text } = value else {
                return Err(invalid_reply());
            };
            let normalized = text.trim();
            if normalized.is_empty()
                || normalized.chars().count() > 256
                || normalized.chars().any(char::is_control)
            {
                return Err(invalid_reply());
            }
            Ok(ZoneSelection::ChooseCreatureType {
                creature_type: normalized.to_owned(),
            })
        }
        ZoneChoiceKind::EntryPlayer { candidates } => {
            let value = super::choices::exact_single_value(reply, &slot.id)
                .map_err(|_| invalid_reply())?;
            if !slot.accepts(value) {
                return Err(invalid_reply());
            }
            match value {
                ChoiceValue::Target {
                    target: Target::Player { seat },
                } if candidates.contains(seat) => Ok(ZoneSelection::ChoosePlayer { seat: *seat }),
                _ => Err(invalid_reply()),
            }
        }
        ZoneChoiceKind::EntryOpponent { candidates } => {
            let value = super::choices::exact_single_value(reply, &slot.id)
                .map_err(|_| invalid_reply())?;
            if !slot.accepts(value) {
                return Err(invalid_reply());
            }
            match value {
                ChoiceValue::Target {
                    target: Target::Player { seat },
                } if candidates.contains(seat) => Ok(ZoneSelection::ChooseOpponent { seat: *seat }),
                _ => Err(invalid_reply()),
            }
        }
        ZoneChoiceKind::EntryLandSacrifice { candidates } => {
            let value = super::choices::exact_single_value(reply, &slot.id).map_err(|_| invalid_reply())?;
            match value {
                ChoiceValue::CostObject { object } if candidates.contains(object) =>
                    Ok(ZoneSelection::SacrificeLand { object: *object }),
                _ => Err(invalid_reply()),
            }
        }
        ZoneChoiceKind::RevealFromHand { candidates } => {
            let value = super::choices::exact_single_value(reply, &slot.id)
                .map_err(|_| invalid_reply())?;
            if !slot.accepts(value) {
                return Err(invalid_reply());
            }
            match value {
                ChoiceValue::Option { id } if id == "decline" => {
                    Ok(ZoneSelection::RevealFromHand { object: None })
                }
                ChoiceValue::CostObject { object } if candidates.contains(object) => {
                    Ok(ZoneSelection::RevealFromHand {
                        object: Some(*object),
                    })
                }
                _ => Err(invalid_reply()),
            }
        }
        kind => {
            let id =
                super::choices::exact_option_id(reply, &slot.id).map_err(|_| invalid_reply())?;
            if !slot.accepts(&ChoiceValue::Option { id: id.to_owned() }) {
                return Err(invalid_reply());
            }
            match kind {
                ZoneChoiceKind::EntryPayLife { .. } => life_options()
                    .into_iter()
                    .find_map(|(candidate, answer)| (candidate == id).then_some(answer)),
                ZoneChoiceKind::EntryColor { colors } => colors
                    .iter()
                    .copied()
                    .find(|&color| color_id(color) == Some(id))
                    .map(|color| ZoneSelection::ChooseColor { color }),
                ZoneChoiceKind::EntrySiegeMode => siege_mode_options()
                    .into_iter()
                    .find_map(|(candidate, answer)| (candidate == id).then_some(answer)),
                ZoneChoiceKind::EntryOptionalCounters { .. } => optional_counters_options()
                    .into_iter()
                    .find_map(|(candidate, answer)| (candidate == id).then_some(answer)),
                ZoneChoiceKind::EntryKeywordCounter { options } => options.iter().copied()
                    .find(|keyword| keyword.name().replace(' ', "_") == id)
                    .map(|counter| ZoneSelection::EnterWithKeywordCounter { counter }),
                ZoneChoiceKind::EntryRiot { .. } => riot_options()
                    .into_iter()
                    .find_map(|(candidate, answer)| (candidate == id).then_some(answer)),
                ZoneChoiceKind::EntryTribute { .. } => tribute_options()
                    .into_iter()
                    .find_map(|(candidate, answer)| (candidate == id).then_some(answer)),
                ZoneChoiceKind::EntryReadAhead { chapters } => id
                    .parse::<u8>()
                    .ok()
                    .filter(|chosen| chapters.binary_search(chosen).is_ok())
                    .map(|chapter| ZoneSelection::ChooseReadAheadChapter { chapter }),
                ZoneChoiceKind::EntryCreatureType { options } => options
                    .iter()
                    .map(|option| option.trim())
                    .find(|&allowed| allowed == id)
                    .map(|creature_type| ZoneSelection::ChooseCreatureType {
                        creature_type: creature_type.to_owned(),
                    }),
                ZoneChoiceKind::CommanderDestination
                | ZoneChoiceKind::EntryPlayer { .. }
                | ZoneChoiceKind::EntryOpponent { .. }
                | ZoneChoiceKind::EntryLandSacrifice { .. }
                | ZoneChoiceKind::RevealFromHand { .. } => None,
            }
            .ok_or_else(invalid_reply)
        }
    }
}

fn slot_id(kind: &ZoneChoiceKind) -> &'static str {
    match kind {
        ZoneChoiceKind::CommanderDestination => "replacement",
        ZoneChoiceKind::EntryPayLife { .. } => "entry_life",
        ZoneChoiceKind::EntryColor { .. } => "entry_color",
        ZoneChoiceKind::EntrySiegeMode => "siege_mode",
        ZoneChoiceKind::EntryOptionalCounters { .. } => "entry_optional_counters",
        ZoneChoiceKind::EntryKeywordCounter { .. } => "entry_keyword_counter",
        ZoneChoiceKind::EntryRiot { .. } => "entry_riot",
        ZoneChoiceKind::EntryTribute { .. } => "entry_tribute",
        ZoneChoiceKind::EntryReadAhead { .. } => "entry_read_ahead",
        ZoneChoiceKind::EntryCreatureType { .. } => "entry_creature_type",
        ZoneChoiceKind::EntryPlayer { .. } => "entry_player",
        ZoneChoiceKind::EntryOpponent { .. } => "entry_opponent",
        ZoneChoiceKind::EntryLandSacrifice { .. } => "entry_land_sacrifice",
        ZoneChoiceKind::RevealFromHand { .. } => "reveal_from_hand",
    }
}

fn life_options() -> [(&'static str, ZoneSelection); 2] {
    [
        ("pay_life", ZoneSelection::PayLife),
        ("enter_tapped", ZoneSelection::EnterTapped),
    ]
}

fn siege_mode_options() -> [(&'static str, ZoneSelection); 2] {
    [
        (
            "khans",
            ZoneSelection::ChooseSiegeMode {
                mode: SiegeMode::Khans,
            },
        ),
        (
            "dragons",
            ZoneSelection::ChooseSiegeMode {
                mode: SiegeMode::Dragons,
            },
        ),
    ]
}

fn optional_counters_options() -> [(&'static str, ZoneSelection); 2] {
    [
        ("put_counters", ZoneSelection::EnterWithCounters),
        ("decline", ZoneSelection::DeclineEntryCounters),
    ]
}

fn riot_options() -> [(&'static str, ZoneSelection); 2] {
    [
        ("plus_one", ZoneSelection::EnterWithCounters),
        (
            "haste",
            ZoneSelection::EnterWithKeyword {
                keyword: Keyword::Haste,
            },
        ),
    ]
}

fn tribute_options() -> [(&'static str, ZoneSelection); 2] {
    [
        ("pay_tribute", ZoneSelection::EnterWithCounters),
        ("decline", ZoneSelection::DeclineEntryCounters),
    ]
}

fn color_id(color: ManaColor) -> Option<&'static str> {
    ["W", "U", "B", "R", "G"].get(color.index()).copied()
}

fn top_of_library_filter_allows_land(filter: &TopOfLibraryFilter) -> bool {
    filter.allows_lands()
}

fn printed_allows_own_graveyard_land_play(printed: &CardDefinition) -> bool {
    printed.abilities.iter().any(|ability| {
        matches!(
            &ability.kind,
            AbilityKind::CastPermission {
                permission: CastPermission::PrintedPublicZones { zones, requires_max_speed: false }
            } if zones.contains(&Zone::Graveyard)
        )
    })
}

fn has_battlefield_top_library_land_permission(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
) -> Result<bool, Error> {
    let frame = CharacteristicRead::new(state, catalog);
    for card in state.battlefield() {
        if card.controller != actor
            || card.phased_out
            || card.face_down
            || state.synthetic_token_form(card.reference()).is_some()
        {
            continue;
        }
        let Some(active) = active_source_abilities(&frame, card.reference())? else {
            continue;
        };
        if active.programs.iter().any(|program| {
            crate::game::layers::component_ability_active(
                state,
                card,
                active.registry_owner,
                &program.id,
            ) && match &program.kind {
                AbilityKind::CastPermission {
                    permission: CastPermission::PlayFromTopOfLibrary { filter },
                } => top_of_library_filter_allows_land(filter),
                AbilityKind::StaticActionPermission {
                    permission: StaticActionPermission::LookAndPlayOwnLibraryTopLands,
                } => true,
                _ => false,
            }
        }) {
            return Ok(true);
        }
    }
    Ok(false)
}

fn collect_own_graveyard_land_permissions(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
) -> Result<Vec<StaticPermissionSource>, Error> {
    let frame = CharacteristicRead::new(state, catalog);
    let mut sources = Vec::new();
    for card in state.battlefield() {
        if card.controller != actor
            || card.phased_out
            || card.face_down
            || state.synthetic_token_form(card.reference()).is_some()
        {
            continue;
        }
        let Some(active) = active_source_abilities(&frame, card.reference())? else {
            continue;
        };
        for program in active.programs {
            if !crate::game::layers::component_ability_active(
                state,
                card,
                active.registry_owner,
                &program.id,
            ) {
                continue;
            }
            if matches!(
                &program.kind,
                AbilityKind::StaticActionPermission {
                    permission: StaticActionPermission::LandPlayOwnGraveyard
                }
            ) {
                sources.push(StaticPermissionSource {
                    source: card.reference(),
                    controller: card.controller,
                    permission: StaticActionPermission::LandPlayOwnGraveyard,
                });
            }
        }
    }
    Ok(sources)
}

fn validate_land_resume_permission(
    catalog: &Catalog,
    state: &State,
    announcement: &LandAnnouncement,
    proposal: &ZoneProposal,
) -> Result<(), Error> {
    let actor = announcement.actor;
    let card = state
        .object(announcement.source)
        .map_err(|_| invalid_state("Saved land entry lost its source card"))?;
    if card.zone != proposal.origin
        || card.owner != proposal.owner
        || card.physical.is_none()
        || card.face_down
        || card.phased_out
    {
        return Err(invalid_state(
            "Saved land entry card is no longer eligible to be played",
        ));
    }
    let printed = catalog
        .card(&card.definition)
        .ok_or_else(|| invalid_state("Saved land entry card definition is missing"))?;
    if !printed.has_type(CardType::Land) {
        return Err(invalid_state(
            "Saved land entry source is no longer a land",
        ));
    }
    if let Some(permission_id) = announcement.permission {
        match proposal.origin {
            Zone::Exile => {}
            Zone::Graveyard if proposal.owner == actor => {}
            Zone::Library if proposal.owner == actor => {
                // Hidden-info invariant: never reveal library order or other cards
                // when rejecting a stale top-of-library land entry.
                if state.top_of_library(actor) != Some(announcement.source) {
                    return Err(invalid_state(
                        "Saved library land entry is no longer the top card of its owner's library",
                    ));
                }
            }
            _ => {
                return Err(invalid_state(
                    "Saved land entry lost its original authorized action",
                ));
            }
        }
        state
            .prepare_play_permission(actor, announcement.source, permission_id)
            .map_err(|_| invalid_state("Saved land entry lost its scoped play permission"))?;
        return Ok(());
    }
    if proposal.owner != actor {
        return Err(invalid_state(
            "Saved land entry lost its original authorized action",
        ));
    }
    match proposal.origin {
        Zone::Hand => Ok(()),
        Zone::Graveyard => {
            if printed_allows_own_graveyard_land_play(printed)
                || (catalog.schema_version() >= 6 && crate::game::effects::static_permissions::may_play_own_discarded_land(
                    state, printed, actor, announcement.source,
                ))
            {
                return Ok(());
            }
            let static_permissions = collect_own_graveyard_land_permissions(state, catalog, actor)?;
            if can_play_land_from_own_graveyard(
                state,
                catalog,
                actor,
                announcement.source,
                &static_permissions,
            ) || can_play_forest_from_own_graveyard(state, catalog, actor, announcement.source)?
            {
                Ok(())
            } else {
                Err(invalid_state(
                    "Saved graveyard land entry lost its active permission",
                ))
            }
        }
        Zone::Library => {
            // Hidden-info invariant: never reveal library order or other cards
            // when rejecting a stale top-of-library land entry.
            if state.top_of_library(actor) != Some(announcement.source) {
                return Err(invalid_state(
                    "Saved library land entry is no longer the top card of its owner's library",
                ));
            }
            if has_battlefield_top_library_land_permission(state, catalog, actor)?
                || has_battlefield_top_library_land_action_permission(state, catalog, actor)?
            {
                Ok(())
            } else {
                Err(invalid_state(
                    "Saved library land entry lost its active top-of-library permission",
                ))
            }
        }
        _ => Err(invalid_state(
            "Saved land entry lost its original authorized action",
        )),
    }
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
            colors: vec![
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

    #[test]
    fn optional_counters_choice_roundtrips_and_rejects_invalid_options() {
        let held = choice(ZoneChoiceKind::EntryOptionalCounters {
            counter: crate::game::artifacts::CounterKind::PlusOnePlusOne,
            amount: 1,
        });
        let slot = zone_choice_slot(&held).unwrap();
        assert_eq!("entry_optional_counters", slot.id);
        assert_eq!(
            vec![
                ChoiceValue::Option {
                    id: "put_counters".into()
                },
                ChoiceValue::Option {
                    id: "decline".into()
                },
            ],
            slot.options
        );
        assert_eq!(
            ZoneSelection::EnterWithCounters,
            decode_zone_choice(&held, &reply("entry_optional_counters", "put_counters")).unwrap()
        );
        assert_eq!(
            ZoneSelection::DeclineEntryCounters,
            decode_zone_choice(&held, &reply("entry_optional_counters", "decline")).unwrap()
        );
        assert!(decode_zone_choice(&held, &reply("entry_optional_counters", "haste")).is_err());
        assert!(decode_zone_choice(&held, &reply("entry_tribute", "put_counters")).is_err());
        assert!(decode_zone_choice(&held, &Selection::default()).is_err());
    }

    #[test]
    fn keyword_counter_choice_requires_one_authorized_keyword() {
        use crate::game::artifacts::instruction::CounterKeyword::{Flying, FirstStrike};
        let held = choice(ZoneChoiceKind::EntryKeywordCounter { options: [Flying, FirstStrike] });
        let slot = zone_choice_slot(&held).unwrap();
        assert_eq!(slot.id, "entry_keyword_counter");
        assert_eq!(slot.options.len(), 2);
        assert_eq!(decode_zone_choice(&held, &reply(&slot.id, "first_strike")).unwrap(),
            ZoneSelection::EnterWithKeywordCounter { counter: FirstStrike });
        assert!(decode_zone_choice(&held, &reply(&slot.id, "haste")).is_err());
        assert!(decode_zone_choice(&held, &reply(&slot.id, "decline")).is_err());
        assert!(decode_zone_choice(&held, &Selection::default()).is_err());
    }

    #[test]
    fn riot_choice_roundtrips_and_rejects_invalid_options() {
        let held = choice(ZoneChoiceKind::EntryRiot { amount: 1, provider: None });
        let slot = zone_choice_slot(&held).unwrap();
        assert_eq!("entry_riot", slot.id);
        assert_eq!(
            vec![
                ChoiceValue::Option {
                    id: "plus_one".into()
                },
                ChoiceValue::Option { id: "haste".into() },
            ],
            slot.options
        );
        assert_eq!(
            ZoneSelection::EnterWithCounters,
            decode_zone_choice(&held, &reply("entry_riot", "plus_one")).unwrap()
        );
        assert_eq!(
            ZoneSelection::EnterWithKeyword {
                keyword: Keyword::Haste
            },
            decode_zone_choice(&held, &reply("entry_riot", "haste")).unwrap()
        );
        assert!(decode_zone_choice(&held, &reply("entry_riot", "decline")).is_err());
        assert!(decode_zone_choice(&held, &reply("entry_optional_counters", "haste")).is_err());
        assert!(decode_zone_choice(&held, &Selection::default()).is_err());
    }

    #[test]
    fn tribute_choice_roundtrips_and_rejects_invalid_options() {
        let held = choice(ZoneChoiceKind::EntryTribute { amount: 1 });
        let slot = zone_choice_slot(&held).unwrap();
        assert_eq!("entry_tribute", slot.id);
        assert_eq!(
            vec![
                ChoiceValue::Option {
                    id: "pay_tribute".into()
                },
                ChoiceValue::Option {
                    id: "decline".into()
                },
            ],
            slot.options
        );
        assert_eq!(
            ZoneSelection::EnterWithCounters,
            decode_zone_choice(&held, &reply("entry_tribute", "pay_tribute")).unwrap()
        );
        assert_eq!(
            ZoneSelection::DeclineEntryCounters,
            decode_zone_choice(&held, &reply("entry_tribute", "decline")).unwrap()
        );
        assert!(decode_zone_choice(&held, &reply("entry_tribute", "put_counters")).is_err());
        assert!(decode_zone_choice(&held, &reply("entry_optional_counters", "decline")).is_err());
        assert!(decode_zone_choice(&held, &Selection::default()).is_err());
    }

    mod land_resume_tests {
        use super::*;
        use crate::game::artifacts::entry::EntryRule;
        use crate::game::artifacts::{
            AbilityDefinition, ActivationSpec, CardProvenance, ManaCost, fixture_ability,
            fixture_catalog_v6,
        };
        use crate::game::events::ZoneProgress;
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        const SHOCK_LAND: &str = "50000000-0000-0000-0000-000000000001";
        const PLAIN_LAND: &str = "50000000-0000-0000-0000-000000000002";
        const CRUCIBLE: &str = "50000000-0000-0000-0000-000000000003";
        const TOP_LANDS: &str = "50000000-0000-0000-0000-000000000004";

        fn card_def(
            id: &str,
            name: &str,
            types: Vec<CardType>,
            abilities: Vec<AbilityDefinition>,
        ) -> CardDefinition {
            let pin = "5".repeat(64);
            let is_land = types.contains(&CardType::Land);
            CardDefinition {
                layout: Default::default(),
                secondary_face: None,
                id: id.into(),
                name: name.into(),
                card_types: types,
                world: false,
                legendary: false,
                snow: false,
                basic: false,
                token: false,
                subtypes: Vec::new(),
                power: None,
                toughness: None,
                keywords: Vec::new(),
                colors: Vec::new(),
                color_identity: if is_land {
                    vec![ManaColor::Green]
                } else {
                    Vec::new()
                },
                mana_cost: (!is_land).then_some(ManaCost {
                    generic: 3,
                    colored: [0; 6],
                }),
                aura_enchant: None,
                abilities,
                source: CardProvenance {
                    oracle_source_hash: pin.clone(),
                    rulings_source_hash: pin.clone(),
                    card_program_fingerprint: pin,
                    commander_legal: true,
                },
                saga_final_chapter: None,
            }
        }

        fn fixture_catalog() -> Catalog {
            fixture_catalog_v6(vec![
                card_def(
                    SHOCK_LAND,
                    "Shock Land",
                    vec![CardType::Land],
                    vec![
                        fixture_ability(
                            format!("{SHOCK_LAND}:mana"),
                            AbilityKind::Activated {
                                activation: ActivationSpec::from_v1(ManaColor::Green),
                            },
                            Vec::new(),
                            Vec::new(),
                        ),
                        fixture_ability(
                            format!("{SHOCK_LAND}:entry"),
                            AbilityKind::Entry {
                                rule: EntryRule::TappedUnlessLifePaid { amount: 2 },
                            },
                            Vec::new(),
                            Vec::new(),
                        ),
                    ],
                ),
                card_def(
                    PLAIN_LAND,
                    "Plain Land",
                    vec![CardType::Land],
                    vec![fixture_ability(
                        format!("{PLAIN_LAND}:mana"),
                        AbilityKind::Activated {
                            activation: ActivationSpec::from_v1(ManaColor::Green),
                        },
                        Vec::new(),
                        Vec::new(),
                    )],
                ),
                card_def(
                    CRUCIBLE,
                    "Crucible Enabler",
                    vec![CardType::Artifact],
                    vec![
                        fixture_ability(
                            format!("{CRUCIBLE}:spell"),
                            AbilityKind::Spell,
                            Vec::new(),
                            Vec::new(),
                        ),
                        fixture_ability(
                            format!("{CRUCIBLE}:gy-lands"),
                            AbilityKind::StaticActionPermission {
                                permission: StaticActionPermission::LandPlayOwnGraveyard,
                            },
                            Vec::new(),
                            Vec::new(),
                        ),
                    ],
                ),
                card_def(
                    TOP_LANDS,
                    "Top Library Land Enabler",
                    vec![CardType::Enchantment],
                    vec![
                        fixture_ability(
                            format!("{TOP_LANDS}:spell"),
                            AbilityKind::Spell,
                            Vec::new(),
                            Vec::new(),
                        ),
                        fixture_ability(
                            format!("{TOP_LANDS}:top"),
                            AbilityKind::CastPermission {
                                permission: CastPermission::PlayFromTopOfLibrary {
                                    filter: TopOfLibraryFilter::Lands,
                                },
                            },
                            Vec::new(),
                            Vec::new(),
                        ),
                    ],
                ),
            ])
            .unwrap()
        }

        fn fixture_card(definition: &str, owner: SeatId, zone: Zone) -> FixtureCard {
            FixtureCard {
                definition: definition.into(),
                owner,
                controller: owner,
                zone,
                tapped: false,
                commander: false,
            }
        }

        fn hold_land_frame(
            catalog: &Catalog,
            state: &mut State,
            actor: SeatId,
            source: ObjectRef,
        ) -> EntryFrame {
            if state.revision() == 0 {
                state.advance_revision().unwrap();
            }
            state.scheduler.turn = crate::game::scheduler::TurnState {
                number: 1,
                active: actor,
                step: crate::game::scheduler::Step::PrecombatMain,
                priority: Some(actor),
                direction: crate::game::scheduler::Direction::Forward,
            };
            state.scheduler.next_decision = 2;
            let proposal =
                ZoneProposal::for_object(state, source, Zone::Battlefield, Some(actor)).unwrap();
            let ZoneProgress::Awaiting(continuation) =
                events::prepare_zone_change(state, catalog, vec![proposal]).unwrap()
            else {
                panic!("expected shock land entry choice continuation");
            };
            let original_decision = DecisionId(1);
            let accepted_revision = state.revision();
            let land_plays_before = state.player(actor).unwrap().land_plays_remaining;
            let intent = events::emit(
                state,
                EventKind::Scheduler(SchedulerEvent::LandEntryAccepted {
                    actor,
                    source,
                    permission: None,
                    decision: original_decision,
                    revision: accepted_revision,
                    land_plays: land_plays_before,
                }),
            )
            .unwrap();
            EntryFrame {
                resume: EntryResume::Land {
                    announcement: LandAnnouncement {
                        actor,
                        source,
                        permission: None,
                    },
                    original_decision,
                    accepted_revision,
                    land_plays_before,
                    intent,
                },
                zone: continuation,
            }
        }

        #[test]
        fn graveyard_land_resume_revalidates_static_permission() {
            let catalog = fixture_catalog();
            let p0 = SeatId(0);
            let p1 = SeatId(1);
            let mut state = State::from_fixture(
                &catalog,
                Fixture {
                    game_id: "entry-resume-gy".into(),
                    seed: 1,
                    first_player: p0,
                    config: GameConfig::default(),
                    players: vec![
                        FixturePlayer {
                            label: "A".into(),
                            life: 40,
                        },
                        FixturePlayer {
                            label: "B".into(),
                            life: 40,
                        },
                    ],
                    cards: vec![
                        fixture_card(CRUCIBLE, p0, Zone::Battlefield),
                        fixture_card(SHOCK_LAND, p0, Zone::Graveyard),
                    ],
                },
            )
            .unwrap();
            let crucible = state
                .card(state.objects_in(p0, Zone::Battlefield)[0])
                .unwrap()
                .reference();
            let land = state
                .card(state.objects_in(p0, Zone::Graveyard)[0])
                .unwrap()
                .reference();

            let frame = hold_land_frame(&catalog, &mut state, p0, land);
            assert!(frame.validate(&catalog, &state, p0).is_ok());
            assert!(
                frame
                    .authorized_prompt(&catalog, &state, p1)
                    .unwrap()
                    .is_none()
            );
            assert!(
                frame
                    .authorized_prompt(&catalog, &state, p0)
                    .unwrap()
                    .is_some()
            );

            // Phasing out or removing the Crucible enabler fails closed on resume.
            state.object_mut(crucible).unwrap().phased_out = true;
            let phased_err = frame.validate(&catalog, &state, p0).unwrap_err();
            assert_eq!(phased_err.code, ErrorCode::InvalidState);

            state.object_mut(crucible).unwrap().phased_out = false;
            assert!(frame.validate(&catalog, &state, p0).is_ok());

            state.move_object(crucible, Zone::Graveyard, Some(p0)).unwrap();
            let removed_err = frame.validate(&catalog, &state, p0).unwrap_err();
            assert_eq!(removed_err.code, ErrorCode::InvalidState);
            assert!(frame.authorized_prompt(&catalog, &state, p0).is_err());
        }

        #[test]
        fn library_top_land_resume_requires_permission_and_top_position_without_leaks() {
            let catalog = fixture_catalog();
            let p0 = SeatId(0);
            let p1 = SeatId(1);
            let mut state = State::from_fixture(
                &catalog,
                Fixture {
                    game_id: "entry-resume-lib".into(),
                    seed: 2,
                    first_player: p0,
                    config: GameConfig::default(),
                    players: vec![
                        FixturePlayer {
                            label: "A".into(),
                            life: 40,
                        },
                        FixturePlayer {
                            label: "B".into(),
                            life: 40,
                        },
                    ],
                    cards: vec![
                        fixture_card(TOP_LANDS, p0, Zone::Battlefield),
                        fixture_card(SHOCK_LAND, p0, Zone::Library),
                        fixture_card(PLAIN_LAND, p0, Zone::Hand),
                    ],
                },
            )
            .unwrap();
            let enabler = state
                .card(state.objects_in(p0, Zone::Battlefield)[0])
                .unwrap()
                .reference();
            let top_land = state.top_of_library(p0).unwrap();
            let hand_land = state
                .card(state.objects_in(p0, Zone::Hand)[0])
                .unwrap()
                .reference();

            let frame = hold_land_frame(&catalog, &mut state, p0, top_land);
            assert!(frame.validate(&catalog, &state, p0).is_ok());
            // Hidden-info invariant: opponent never sees the top-of-library entry prompt.
            assert!(
                frame
                    .authorized_prompt(&catalog, &state, p1)
                    .unwrap()
                    .is_none()
            );
            assert!(
                frame
                    .authorized_prompt(&catalog, &state, p0)
                    .unwrap()
                    .is_some()
            );

            // Losing the top-of-library enabler fails closed.
            state.object_mut(enabler).unwrap().phased_out = true;
            let perm_err = frame.validate(&catalog, &state, p0).unwrap_err();
            assert_eq!(perm_err.code, ErrorCode::InvalidState);

            // Restoring the enabler restores validity while card stays on top.
            state.object_mut(enabler).unwrap().phased_out = false;
            assert!(frame.validate(&catalog, &state, p0).is_ok());

            // Putting another card on top of the library fails closed without leaking IDs.
            let displaced_by = state.move_object(hand_land, Zone::Library, Some(p0)).unwrap();
            let moved_err = frame.validate(&catalog, &state, p0).unwrap_err();
            assert_eq!(moved_err.code, ErrorCode::InvalidState);
            assert!(!moved_err.detail.contains(&displaced_by.id.0.to_string()));
            assert!(!moved_err.detail.contains(&top_land.id.0.to_string()));
            assert!(frame.authorized_prompt(&catalog, &state, p0).is_err());
        }
    }
}
