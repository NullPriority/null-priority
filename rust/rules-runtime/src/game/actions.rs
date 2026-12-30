//! Native priority legality and commitment for casting, land plays and activations.

mod activation;
mod cast_costs;
mod funding;
mod payment;
mod targets;

pub(crate) use activation::creature_can_attack_or_use_tap;
pub use payment::PaymentQuote;
pub use targets::{TargetContext, target_index, target_is_legal};
pub(crate) use targets::{announced_targets, target_slots};

use super::artifacts::{
    AbilityKind, ActivationResult, CardDefinition, CardType, Catalog, TargetRequirement,
};
use super::events::{EventError, EventKind, ZoneProposal, move_zone};
use super::layers::CharacteristicRead;
use super::scheduler::{ProgramRef, StackKind, StackObject};
use super::state::{Card, ManaPool, ObjectRef, Player, SeatId, State, Zone};
use super::wire::{
    Action, ChoiceSlot, ChoiceValue, Error, ErrorCode, Offer, OfferId, Selection, Target,
};
use cast_costs::cast_quote;
use payment::{PaymentWindow, Price};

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
    printed: &CardDefinition,
) -> bool {
    context.sorcery_timing()
        && player.land_plays_remaining > 0
        && card.zone == Zone::Hand
        && card.owner == player.id
        && card.physical.is_some()
        && !card.face_down
        && printed.has_type(CardType::Land)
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

fn spell_payment<'a>(
    player: &Player,
    catalog: &Catalog,
    price: Price,
    sources: &'a [funding::FundingGroup],
) -> Result<PaymentWindow<'a>, Error> {
    PaymentWindow::new(
        player.mana,
        price,
        sources,
        None,
        catalog.schema_version() == 1,
    )
}

/// Build complete legal offers for the current priority actor.
pub(crate) fn priority_offers(
    state: &State,
    catalog: &Catalog,
    actor: &SeatId,
    context: PriorityContext,
) -> Result<Vec<Offer>, Error> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("actions.offers");
    let player = live_player(state, *actor)?;
    let funding = funding::discover(state, catalog, player)?;
    let frame = CharacteristicRead::new(state, catalog);
    let mut offers = Vec::new();
    for zone in [Zone::Hand, Zone::Command] {
        for &id in state.objects_in(*actor, zone) {
            let card = state.card(id).ok_or_else(|| {
                Error::new(ErrorCode::InvalidState, "Casting-zone object is missing")
            })?;
            let printed = definition(catalog, card)?;
            let source = card.reference();
            if can_play_land(player, context, card, printed) {
                add_offer(&mut offers, Action::PlayLand { source }, Vec::new())?;
                continue;
            }
            let Some(quote) = cast_quote(state, catalog, player, context, card, printed)? else {
                continue;
            };
            let payment = spell_payment(player, catalog, quote.price, &funding)?;
            if !payment.payable() {
                continue;
            }
            let Some(mut choices) = targets::target_slots_in(
                &frame,
                TargetContext::announcing(*actor, source),
                quote.ability,
            )?
            else {
                continue;
            };
            choices.extend(payment.slots()?);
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
    for &id in state.objects_in(*actor, Zone::Battlefield) {
        let card = state
            .card(id)
            .ok_or_else(|| Error::new(ErrorCode::InvalidState, "Battlefield object is missing"))?;
        for ability in &definition(catalog, card)?.abilities {
            if let Some(choices) =
                activation::offer_choices(&frame, player, context, card, ability, &funding)?
            {
                add_offer(
                    &mut offers,
                    Action::Activate {
                        source: card.reference(),
                        ability: ability.id.clone(),
                    },
                    choices,
                )?;
            }
        }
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

/// Compatibility entry point for existing non-stack target callers.
pub fn is_legal_target(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    requirement: &TargetRequirement,
    target: &Target,
) -> Result<bool, Error> {
    target_is_legal(
        state,
        catalog,
        TargetContext {
            actor,
            source: None,
            source_stack: None,
        },
        requirement,
        target,
    )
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
    let proposal = ZoneProposal::for_object(state, source, Zone::Battlefield, Some(actor))
        .map_err(event_error)?;
    state.spend_land_play(actor).map_err(super::state_error)?;
    let land = move_zone(state, catalog, proposal)
        .map_err(event_error)?
        .object;
    Ok(ActionOutcome::complete(EventKind::LandPlayed {
        seat: actor,
        land,
    }))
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
    let quote = cast_quote(state, catalog, player, context, card, definition)?
        .filter(|quote| quote.ability.id == ability)
        .ok_or_else(|| reject("The selected spell cannot be cast in this window"))?;
    let targets = announced_targets(
        state,
        catalog,
        TargetContext::announcing(actor, source),
        quote.ability,
        selection,
    )?;
    let fuel = funding::discover(state, catalog, player)?;
    let plan = spell_payment(player, catalog, quote.price, &fuel)?.plan(selection)?;

    let movement =
        ZoneProposal::for_object(state, source, Zone::Stack, Some(actor)).map_err(event_error)?;
    let spell = move_zone(state, catalog, movement)
        .map_err(event_error)?
        .object;
    let spent = activation::commit_payment(state, catalog, actor, plan)?;
    if let Some(commander) = quote.commander {
        state
            .record_commander_cast(actor, commander)
            .map_err(super::state_error)?;
    }
    Ok(ActionOutcome {
        stack: Some(StackObject {
            controller: actor,
            kind: StackKind::Spell,
            source: Some(spell),
            program: ProgramRef {
                card: definition.id.clone(),
                ability: Some(quote.ability.id.clone()),
            },
            targets: targets.clone(),
        }),
        events: vec![EventKind::SpellCast {
            seat: actor,
            source: spell,
            origin,
            ability: quote.ability.id.clone(),
            targets,
            spent,
            facts: None,
        }],
    })
}

/// Consume the scheduler's current, shape-checked offer under the Game transaction.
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
            activation::activate(state, catalog, *actor, context, *source, ability, selection)
        }
        Action::Cast { source, ability } => {
            cast(state, catalog, *actor, context, *source, ability, selection)
        }
        _ => Err(reject(
            "The selected offer is not a native casting, land or activation action",
        )),
    }
}

/// Offers and their independent target/output choices are already authorized by the scheduler.
pub(crate) fn quote_payment(
    state: &State,
    catalog: &Catalog,
    actor: &SeatId,
    context: PriorityContext,
    offer: &Offer,
    prefix: &Selection,
) -> Result<PaymentQuote, Error> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("actions.quote");
    let player = live_player(state, *actor)?;
    let required: Vec<_> = offer
        .choices
        .iter()
        .filter(|slot| {
            (target_index(&slot.id).is_some() || slot.id == activation::OUTPUT_SLOT)
                && choice_values(prefix, &slot.id).len() < usize::from(slot.min)
        })
        .cloned()
        .collect();
    let complete = required.is_empty();
    match &offer.action {
        Action::Cast { source, ability } => {
            let card = state
                .object(*source)
                .map_err(|_| reject("Spell source is stale"))?;
            let quote = cast_quote(
                state,
                catalog,
                player,
                context,
                card,
                definition(catalog, card)?,
            )?
            .filter(|quote| quote.ability.id == *ability)
            .ok_or_else(|| reject("Spell is no longer available"))?;
            let fuel = funding::discover(state, catalog, player)?;
            spell_payment(player, catalog, quote.price, &fuel)?.quote(
                prefix,
                &offer.choices,
                required,
                complete,
            )
        }
        Action::Activate { source, ability } => {
            let card = state
                .object(*source)
                .map_err(|_| reject("Activation source is stale"))?;
            let spec = definition(catalog, card)?
                .abilities
                .iter()
                .find(|entry| entry.id == *ability)
                .and_then(|entry| match &entry.kind {
                    AbilityKind::Activated { activation } => Some(activation),
                    _ => None,
                })
                .ok_or_else(|| reject("Ability is no longer available"))?;
            if !activation::available(state, catalog, player, card, spec, Some(context))? {
                return Err(reject("Ability is no longer usable"));
            }
            if matches!(spec.result, ActivationResult::Mana(_)) {
                return Ok(PaymentQuote {
                    next: required,
                    can_finish: complete,
                });
            }
            let fuel = funding::discover(state, catalog, player)?;
            activation::window(player, catalog, card, spec, &fuel)?.quote(
                prefix,
                &offer.choices,
                required,
                complete,
            )
        }
        _ => Err(reject("This action has no payment quote")),
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct ActionAdvice {
    pub is_mana: bool,
    pub mana_cost: Option<(ManaPool, u64)>,
}

/// Only computed for an already-issued offer and its actor.
pub(crate) fn offer_advice(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    context: PriorityContext,
    offer: &Offer,
) -> Result<Option<ActionAdvice>, Error> {
    let player = live_player(state, actor)?;
    match &offer.action {
        Action::Cast { source, ability } => {
            let card = state.object(*source).map_err(super::state_error)?;
            Ok(cast_quote(
                state,
                catalog,
                player,
                context,
                card,
                definition(catalog, card)?,
            )?
            .filter(|quote| quote.ability.id == *ability)
            .map(|quote| ActionAdvice {
                is_mana: false,
                mana_cost: Some(quote.price.advice()),
            }))
        }
        Action::Activate { source, ability } => {
            let card = state.object(*source).map_err(super::state_error)?;
            Ok(definition(catalog, card)?
                .abilities
                .iter()
                .find(|entry| entry.id == *ability)
                .and_then(|entry| match &entry.kind {
                    AbilityKind::Activated { activation } => Some(ActionAdvice {
                        is_mana: matches!(activation.result, ActivationResult::Mana(_)),
                        mana_cost: Some(Price::new(&activation.cost.mana, 0).advice()),
                    }),
                    _ => None,
                }))
        }
        _ => Ok(None),
    }
}

#[cfg(test)]
mod tests;
