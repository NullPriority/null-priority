//! Priority legality and payment for the admitted native action families.

mod payment;

use super::artifacts::{
    AbilityDefinition, AbilityKind, CardDefinition, CardType, Catalog, Keyword, TargetRequirement,
};
use super::events::{EventError, EventKind, publish_zone_change};
use super::layers::{EffectiveCreature, effective_creature};
use super::scheduler::{ProgramRef, StackKind, StackObject};
use super::state::{
    Card, CommanderDesignationId, ManaPool, ObjectRef, Player, SeatId, State, Zone,
};
use super::wire::{
    Action, ChoiceSlot, ChoiceValue, Error, ErrorCode, Offer, OfferId, Selection, Target,
};
use payment::{FundingSource, Price};

#[derive(Clone, Copy, Debug)]
pub struct PriorityContext {
    pub is_active_player: bool,
    pub in_main_phase: bool,
    pub stack_is_empty: bool,
}

impl PriorityContext {
    fn sorcery_timing(self) -> bool {
        self.is_active_player && self.in_main_phase && self.stack_is_empty
    }
}

pub struct ActionOutcome {
    pub stack: Option<StackObject>,
    pub events: Vec<EventKind>,
}

impl ActionOutcome {
    fn complete(event: EventKind) -> Self {
        Self {
            stack: None,
            events: vec![event],
        }
    }
}

fn event_error(error: EventError) -> Error {
    let code = match error {
        EventError::Unsupported(_) => ErrorCode::UnsupportedCapability,
        _ => ErrorCode::InvalidState,
    };
    Error::new(code, error.to_string())
}

fn reject(message: &str) -> Error {
    Error::new(ErrorCode::IllegalAction, message)
}

fn definition<'a>(catalog: &'a Catalog, card: &Card) -> Result<&'a CardDefinition, Error> {
    catalog.card(&card.definition).ok_or_else(|| {
        Error::new(
            ErrorCode::InvalidArtifact,
            format!("Missing native definition for {}", card.definition),
        )
    })
}

fn live_player(state: &State, seat: SeatId) -> Result<&Player, Error> {
    state
        .player(seat)
        .ok()
        .filter(|player| player.in_game)
        .ok_or_else(|| reject("The acting seat is no longer in the game"))
}

fn can_play_land(
    player: &Player,
    context: PriorityContext,
    card: &Card,
    definition: &CardDefinition,
) -> bool {
    context.sorcery_timing()
        && player.land_plays_remaining > 0
        && card.zone == Zone::Hand
        && card.owner == player.id
        && card.physical.is_some()
        && !card.face_down
        && definition.has_type(CardType::Land)
}

struct CastQuote<'a> {
    ability: &'a AbilityDefinition,
    price: Price,
    commander: Option<CommanderDesignationId>,
}

fn cast_quote<'a>(
    player: &Player,
    context: PriorityContext,
    card: &Card,
    definition: &'a CardDefinition,
) -> Result<Option<CastQuote<'a>>, Error> {
    if card.owner != player.id
        || card.physical.is_none()
        || card.face_down
        || definition.has_type(CardType::Land)
        || (!definition.has_type(CardType::Instant) && !context.sorcery_timing())
    {
        return Ok(None);
    }
    let commander = match card.zone {
        Zone::Hand => None,
        Zone::Command if card.commander.is_some() => card.commander,
        _ => return Ok(None),
    };
    let prior_casts = commander
        .and_then(|id| player.commander_casts.get(&id))
        .copied()
        .unwrap_or_default();
    if prior_casts == u32::MAX {
        return Err(Error::new(
            ErrorCode::InvalidState,
            "Commander cast count overflow",
        ));
    }
    let ability = definition
        .spell_ability()
        .ok_or_else(|| Error::new(ErrorCode::InvalidArtifact, "Missing native spell program"))?;
    let cost = definition
        .mana_cost
        .as_ref()
        .ok_or_else(|| Error::new(ErrorCode::InvalidArtifact, "Missing native spell price"))?;
    Ok(Some(CastQuote {
        ability,
        price: Price::new(cost, prior_casts),
        commander,
    }))
}

/// The control-duration test shared by attack declarations and tap-symbol costs.
pub(crate) fn creature_can_attack_or_use_tap(
    state: &State,
    actor: SeatId,
    card: &Card,
    creature: &EffectiveCreature,
) -> Result<bool, Error> {
    let player = live_player(state, actor)?;
    Ok(card.controller == actor
        && (card.control_timestamp < player.last_turn_started_at
            || creature.has_keyword(Keyword::Haste)))
}

fn mana_source(
    state: &State,
    catalog: &Catalog,
    player: &Player,
    card: &Card,
) -> Result<Option<FundingSource>, Error> {
    if card.zone != Zone::Battlefield
        || card.controller != player.id
        || card.tapped
        || card.phased_out
        || card.face_down
    {
        return Ok(None);
    }
    let definition = definition(catalog, card)?;
    let mut modes = definition
        .abilities
        .iter()
        .filter_map(|ability| match ability.kind {
            AbilityKind::Mana { output } => Some((&ability.id, output)),
            _ => None,
        });
    let Some((ability, color)) = modes.next() else {
        return Ok(None);
    };
    if modes.next().is_some() {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "A source with more than one mana ability requires grouped funding choices",
        ));
    }
    if player.mana[color.index()] == u32::MAX {
        return Ok(None);
    }
    if definition.has_type(CardType::Creature) {
        let creature = effective_creature(state, catalog, card.reference())?.ok_or_else(|| {
            Error::new(ErrorCode::InvalidState, "Missing creature characteristics")
        })?;
        if !creature_can_attack_or_use_tap(state, player.id, card, &creature)? {
            return Ok(None);
        }
    }
    Ok(Some(FundingSource {
        object: card.reference(),
        ability: ability.clone(),
        color,
    }))
}

fn funding_sources(
    state: &State,
    catalog: &Catalog,
    player: &Player,
) -> Result<Vec<FundingSource>, Error> {
    let mut sources = Vec::new();
    for &id in state.objects_in(player.id, Zone::Battlefield) {
        let card = state
            .card(id)
            .ok_or_else(|| Error::new(ErrorCode::InvalidState, "Battlefield object is missing"))?;
        if let Some(source) = mana_source(state, catalog, player, card)? {
            sources.push(source);
        }
    }
    Ok(sources)
}

/// Test the current identity and legality of an announced recipient.
pub fn is_legal_target(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    requirement: &TargetRequirement,
    target: &Target,
) -> Result<bool, Error> {
    match target {
        Target::Player { seat } => Ok(matches!(
            requirement,
            TargetRequirement::AnyTarget | TargetRequirement::Player
        ) && state.player(*seat).is_ok_and(|player| player.in_game)),
        Target::Object { object } => {
            if matches!(requirement, TargetRequirement::Player) {
                return Ok(false);
            }
            let Some(card) = state.card(object.id).filter(|card| {
                card.reference() == *object && card.zone == Zone::Battlefield && !card.phased_out
            }) else {
                return Ok(false);
            };
            if let Some(creature) = effective_creature(state, catalog, *object)? {
                return Ok(card.controller == actor || !creature.has_keyword(Keyword::Hexproof));
            }
            let definition = definition(catalog, card)?;
            Ok(matches!(requirement, TargetRequirement::AnyTarget)
                && (definition.has_type(CardType::Planeswalker)
                    || definition.has_type(CardType::Battle)))
        }
        Target::Stack { .. } => Ok(false),
    }
}

fn target_slot_id(index: usize) -> String {
    format!("target_{index}")
}

fn target_slots(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    ability: &AbilityDefinition,
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    let mut slots = Vec::with_capacity(ability.targets.len());
    for (index, requirement) in ability.targets.iter().enumerate() {
        let candidates = state
            .live_seats()
            .map(|seat| Target::Player { seat })
            .chain(state.battlefield().map(|card| Target::Object {
                object: card.reference(),
            }));
        let mut options = Vec::new();
        for target in candidates {
            if is_legal_target(state, catalog, actor, requirement, &target)? {
                options.push(ChoiceValue::Target { target });
            }
        }
        if options.is_empty() {
            return Ok(None);
        }
        slots.push(ChoiceSlot {
            id: target_slot_id(index),
            min: 1,
            max: 1,
            options,
        });
    }
    Ok(Some(slots))
}

fn add_offer(
    offers: &mut Vec<Offer>,
    action: Action,
    choices: Vec<ChoiceSlot>,
) -> Result<(), Error> {
    let id = u32::try_from(offers.len() + 1)
        .ok()
        .filter(|id| *id < u32::MAX)
        .ok_or_else(|| Error::new(ErrorCode::InvalidState, "Priority offer ID space exhausted"))?;
    offers.push(Offer {
        id: OfferId(id),
        action,
        choices,
    });
    Ok(())
}

/// Build complete legal offers for the current priority actor.
pub(crate) fn priority_offers(
    state: &State,
    catalog: &Catalog,
    actor: &SeatId,
    context: PriorityContext,
) -> Result<Vec<Offer>, Error> {
    let player = live_player(state, *actor)?;
    let funding = funding_sources(state, catalog, player)?;
    let potential = payment::potential_pool(player.mana, &funding);
    let mut offers = Vec::new();
    for zone in [Zone::Hand, Zone::Command] {
        for &id in state.objects_in(*actor, zone) {
            let card = state.card(id).ok_or_else(|| {
                Error::new(ErrorCode::InvalidState, "Casting-zone object is missing")
            })?;
            let definition = definition(catalog, card)?;
            let source = card.reference();
            if can_play_land(player, context, card, definition) {
                add_offer(&mut offers, Action::PlayLand { source }, Vec::new())?;
                continue;
            }
            let Some(quote) = cast_quote(player, context, card, definition)? else {
                continue;
            };
            if !payment::payable(potential, quote.price) {
                continue;
            }
            let Some(mut choices) = target_slots(state, catalog, *actor, quote.ability)? else {
                continue;
            };
            choices.extend(payment::payment_slots(quote.price, potential, &funding)?);
            add_offer(
                &mut offers,
                Action::Cast {
                    source,
                    ability: quote.ability.id.clone(),
                },
                choices,
            )?;
        }
    }
    for source in funding {
        add_offer(
            &mut offers,
            Action::Activate {
                source: source.object,
                ability: source.ability,
            },
            Vec::new(),
        )?;
    }
    Ok(offers)
}

fn choice_values<'a>(selection: &'a Selection, slot: &str) -> &'a [ChoiceValue] {
    selection
        .choices
        .iter()
        .find(|entry| entry.slot == slot)
        .map_or(&[], |entry| entry.values.as_slice())
}

fn announced_targets(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    ability: &AbilityDefinition,
    selection: &Selection,
) -> Result<Vec<Target>, Error> {
    let mut targets = Vec::with_capacity(ability.targets.len());
    for (index, requirement) in ability.targets.iter().enumerate() {
        let [ChoiceValue::Target { target }] = choice_values(selection, &target_slot_id(index))
        else {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Each announced target slot requires one target",
            ));
        };
        if !is_legal_target(state, catalog, actor, requirement, target)? {
            return Err(reject("An announced target is no longer legal"));
        }
        targets.push(*target);
    }
    Ok(targets)
}

fn tap_for_mana(
    state: &mut State,
    actor: SeatId,
    source: FundingSource,
) -> Result<EventKind, Error> {
    state
        .set_tapped(source.object, true)
        .map_err(super::state_error)?;
    Ok(EventKind::ManaAdded {
        seat: actor,
        source: source.object,
        ability: source.ability,
        color: source.color,
        amount: 1,
    })
}

fn play_land(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    context: PriorityContext,
    source: ObjectRef,
) -> Result<ActionOutcome, Error> {
    let player = live_player(state, actor)?;
    let card = state
        .object(source)
        .map_err(|_| reject("Land source is stale"))?;
    if !can_play_land(player, context, card, definition(catalog, card)?) {
        return Err(reject("The selected land cannot be played in this window"));
    }
    state.spend_land_play(actor).map_err(super::state_error)?;
    let land = state
        .move_object(source, Zone::Battlefield, Some(actor))
        .map_err(super::state_error)?;
    publish_zone_change(state, catalog, source, Zone::Hand, land).map_err(event_error)?;
    Ok(ActionOutcome::complete(EventKind::LandPlayed {
        seat: actor,
        land,
    }))
}

fn activate_mana(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    ability: &str,
) -> Result<ActionOutcome, Error> {
    let player = live_player(state, actor)?;
    let card = state
        .object(source)
        .map_err(|_| reject("Mana source is stale"))?;
    let source = mana_source(state, catalog, player, card)?
        .filter(|source| source.ability == ability)
        .ok_or_else(|| reject("The selected mana ability is no longer usable"))?;
    let mut pool: ManaPool = player.mana;
    pool[source.color.index()] += 1;
    let event = tap_for_mana(state, actor, source)?;
    state.set_mana(actor, pool).map_err(super::state_error)?;
    Ok(ActionOutcome::complete(event))
}

fn cast(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    context: PriorityContext,
    source: ObjectRef,
    ability: &str,
    selection: &Selection,
) -> Result<ActionOutcome, Error> {
    let player = live_player(state, actor)?;
    let card = state
        .object(source)
        .map_err(|_| reject("Spell source is stale"))?;
    let origin = card.zone;
    let definition = definition(catalog, card)?;
    let quote = cast_quote(player, context, card, definition)?
        .filter(|quote| quote.ability.id == ability)
        .ok_or_else(|| reject("The selected spell cannot be cast in this window"))?;
    let targets = announced_targets(state, catalog, actor, quote.ability, selection)?;
    let funding = funding_sources(state, catalog, player)?;
    let plan = payment::plan(player.mana, quote.price, &funding, selection)?;

    let spell = state
        .move_object(source, Zone::Stack, Some(actor))
        .map_err(super::state_error)?;
    publish_zone_change(state, catalog, source, origin, spell).map_err(event_error)?;
    let mut events = Vec::with_capacity(plan.sources.len() + 1);
    for funding_source in plan.sources {
        events.push(tap_for_mana(state, actor, funding_source)?);
    }
    state
        .set_mana(actor, plan.remaining)
        .map_err(super::state_error)?;
    if let Some(commander) = quote.commander {
        state
            .record_commander_cast(actor, commander)
            .map_err(super::state_error)?;
    }
    events.push(EventKind::SpellCast {
        seat: actor,
        source: spell,
        origin,
        ability: quote.ability.id.clone(),
        targets: targets.clone(),
        spent: plan.spent,
    });
    Ok(ActionOutcome {
        stack: Some(StackObject {
            controller: actor,
            kind: StackKind::Spell,
            source: Some(spell),
            program: ProgramRef {
                card: definition.id.clone(),
                ability: Some(quote.ability.id.clone()),
            },
            targets,
        }),
        events,
    })
}

/// Consume an offer selected and shape-checked by the scheduler in its transaction.
pub(crate) fn apply_priority_offer(
    state: &mut State,
    catalog: &Catalog,
    actor: &SeatId,
    context: PriorityContext,
    offer: &Offer,
    selection: &Selection,
) -> Result<ActionOutcome, Error> {
    match &offer.action {
        Action::PlayLand { source } => play_land(state, catalog, *actor, context, *source),
        Action::Activate { source, ability } => {
            activate_mana(state, catalog, *actor, *source, ability)
        }
        Action::Cast { source, ability } => {
            cast(state, catalog, *actor, context, *source, ability, selection)
        }
        _ => Err(reject(
            "The selected offer is not a native casting, land or activation action",
        )),
    }
}

#[cfg(test)]
mod tests;
