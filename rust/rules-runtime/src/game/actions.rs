//! Native priority legality and commitment for casting, land plays and activations.

mod activation;
mod activation_requirements;
mod cast_costs;
mod cast_paths;
mod declaration;
mod funding;
mod land_entry;
mod modal_targets;
mod object_payment;
mod payment;
mod resolution_payment;
mod resources;
mod targets;

pub use super::artifacts::cost::PaidCostReceipt;
pub(crate) use activation::{can_ignore_ordinary_mana, creature_can_attack_or_use_tap};
pub(crate) use cast_paths::validate_cast_method_receipt;
pub use cast_paths::{OfferedCastRoute, offered_cast_route};
pub use declaration::offers_paid_kicker;
pub(crate) use land_entry::{LandAnnouncement, PendingLandPlay, commit_land_play};
pub(crate) use modal_targets::{bound_ability_body, surviving_targets};
pub use modal_targets::{mode_id, mode_target_index, offered_modal_branches};
pub use payment::{PaymentQuote, QuotedManaPrice};
pub(crate) use resolution_payment::{
    ResolutionManaRequest, ResolutionPaymentAnswer, commit_resolution_mana, resolution_mana_quote,
    resolution_mana_slots,
};
pub use targets::{TargetContext, target_index, target_is_legal};
pub(crate) use targets::{
    announced_targets, announced_trigger_targets, count_legal_targets, trigger_target_slots,
};

use super::artifacts::cost::PaidGrantedPlay;
use super::artifacts::{AbilityKind, ActivationResult, CardDefinition, Catalog, TargetRequirement};
use super::events::{
    DepartureDemand, EventKind, ZoneProgress, ZoneProposal, commit_permitted_zone_change,
    move_zone, prepare_zone_change,
};
use super::layers::CharacteristicRead;
use super::scheduler::{ProgramRef, StackKind, StackObject};
use super::state::{Card, ManaPool, ObjectRef, Player, SeatId, State, Zone};
use super::wire::{
    Action, ChoiceSlot, ChoiceValue, Error, ErrorCode, ErrorContext, Offer, OfferId, Selection,
    Target,
};
use cast_costs::{cast_quotes, offered_quote};
use payment::{PaymentWindow, Price};
use resources::SpendScope;
use std::collections::BTreeSet;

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
    pub paid_cost: Option<PaidCostReceipt>,
    pub(crate) pending_land: Option<PendingLandPlay>,
}

impl ActionOutcome {
    fn complete(event: EventKind) -> Self {
        Self {
            stack: None,
            events: vec![event],
            paid_cost: None,
            pending_land: None,
        }
    }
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
    state: &State,
    player: &Player,
    catalog: &Catalog,
    price: Price,
    scope: SpendScope,
    sources: &'a [funding::FundingGroup],
) -> Result<PaymentWindow<'a>, Error> {
    let restricted = if catalog.schema_version() >= 4 {
        state.restricted_mana_pool(player.id).map_err(Error::from)?
    } else {
        [0; 6]
    };
    PaymentWindow::with_scope(
        player.mana,
        restricted,
        scope,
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
    if let Some(source) = activation::undo_source(state, catalog, *actor)? {
        add_offer(&mut offers, Action::UndoMana { source }, Vec::new())?;
    }
    let additional_zones = catalog.schema_version() >= 5;
    let own_zones: &[Zone] = if additional_zones {
        &[Zone::Hand, Zone::Command, Zone::Graveyard, Zone::Exile]
    } else {
        &[Zone::Hand, Zone::Command]
    };
    let own_sources = own_zones
        .iter()
        .flat_map(|&zone| state.objects_in(*actor, zone).iter().copied());
    let granted_sources = additional_zones
        .then(|| state.play_permission_sources(*actor))
        .into_iter()
        .flatten();
    let mut seen = BTreeSet::new();
    for id in own_sources.chain(granted_sources.map(|ref_| ref_.id)) {
        if additional_zones && !seen.insert(id) {
            continue;
        }
        let card = state
            .card(id)
            .ok_or_else(|| Error::new(ErrorCode::InvalidState, "Casting-zone object is missing"))?;
        let printed = definition(catalog, card)?;
        let source = card.reference();
        if land_entry::eligible_land_play(state, player, context, card, printed).is_some() {
            add_offer(&mut offers, Action::PlayLand { source }, Vec::new())?;
            continue;
        }
        for quote in cast_quotes(state, catalog, player, context, card, printed)? {
            let Some(prices) = declaration::offer(state, &quote, player, catalog, &funding)? else {
                continue;
            };
            let context = TargetContext::announcing(*actor, source);
            let target_options = if quote.ability.modes.is_empty() {
                targets::target_slots_in(&frame, context, quote.ability)?
            } else {
                modal_targets::offer(&frame, context, &quote.ability.modes)?
            };
            let Some(mut choices) = target_options else {
                continue;
            };
            if let Some(cost) = quote.ability.costs.as_ref() {
                let Some(additional) = object_payment::offer_slots(&frame, *actor, source, cost)?
                else {
                    continue;
                };
                choices.extend(additional);
            }
            choices.extend(quote.path.offered_route().slot());
            choices.extend(prices.declaration);
            choices.extend(prices.payment);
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
    for &id in state
        .objects_in(*actor, Zone::Battlefield)
        .iter()
        .chain(if catalog.schema_version() >= 4 {
            state.objects_in(*actor, Zone::Hand)
        } else {
            &[]
        })
        .chain(if additional_zones {
            state.objects_in(*actor, Zone::Graveyard)
        } else {
            &[]
        })
    {
        let card = state.card(id).ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidState,
                "Activation source object is missing",
            )
        })?;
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
    let (announcement, progress) =
        land_entry::prepare_land_play(state, catalog, actor, context, source)?;
    match progress {
        ZoneProgress::Complete(ready) => Ok(ActionOutcome::complete(commit_land_play(
            state,
            catalog,
            context,
            announcement,
            ready,
        )?)),
        ZoneProgress::Awaiting(continuation) => Ok(ActionOutcome {
            stack: None,
            events: Vec::new(),
            paid_cost: None,
            pending_land: Some(PendingLandPlay {
                announcement,
                continuation,
            }),
        }),
    }
}

fn cast(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    context: PriorityContext,
    source: ObjectRef,
    ability: &str,
    offer: &Offer,
    selection: &Selection,
) -> Result<ActionOutcome, Error> {
    let player = live_player(state, actor)?;
    let card = state
        .object(source)
        .map_err(|_| reject("Spell source is stale"))?;
    let origin = card.zone;
    let definition = definition(catalog, card)?;
    let quote = offered_quote(state, catalog, player, context, card, ability, offer)?
        .ok_or_else(|| reject("The selected spell cannot be cast in this window"))?;
    let target_context = TargetContext::announcing(actor, source);
    let (mode, targets) = if quote.ability.modes.is_empty() {
        (
            None,
            announced_targets(state, catalog, target_context, quote.ability, selection)?,
        )
    } else {
        let selected = modal_targets::declare(
            state,
            catalog,
            target_context,
            &quote.ability.modes,
            selection,
        )?;
        (Some(selected.mode), selected.targets)
    };
    let fuel = funding::discover(state, catalog, player)?;
    let terms = declaration::Terms::read(quote.ability.costs.as_ref(), selection, true)?;
    let mut declaration = object_payment::declare(
        &CharacteristicRead::new(state, catalog),
        actor,
        source,
        quote.ability.costs.as_ref(),
        selection,
        terms,
    )?;
    declaration.mode = mode;
    declaration.cast_method = quote.path.method;
    declaration.play_permission = quote.path.permission();
    let plan = spell_payment(
        state,
        player,
        catalog,
        terms.checked_price(&quote)?,
        quote.spend_scope,
        &fuel,
    )?
    .plan(selection)?;

    state.clear_mana_reversibility(actor).map_err(Error::from)?;
    let movement =
        ZoneProposal::for_object(state, source, Zone::Stack, Some(actor)).map_err(Error::from)?;
    let (spell, granted_play) = if let Some(id) = quote.path.permission() {
        let prepared = state.prepare_play_permission(actor, source, id)?;
        let ZoneProgress::Complete(ready) = prepare_zone_change(state, catalog, vec![movement])?
        else {
            return Err(reject(
                "The spell's exile departure cannot require an entry choice",
            ));
        };
        let consumed = state.consume_play_permission(prepared)?;
        let arrivals = commit_permitted_zone_change(state, catalog, ready, consumed)?;
        let [arrival] = arrivals.as_slice() else {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Exile cast did not move the exact granted source",
            ));
        };
        if arrival.previous != source || arrival.destination != Zone::Stack {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Exile cast source did not arrive on the stack",
            ));
        }
        (
            arrival.object,
            Some(PaidGrantedPlay {
                permission: consumed,
                arrival: arrival.event,
            }),
        )
    } else {
        (move_zone(state, catalog, movement)?.object, None)
    };
    let spent = activation::commit_payment(state, catalog, actor, plan)?;
    let objects = object_payment::commit(
        state,
        catalog,
        actor,
        source,
        quote.ability,
        &declaration,
        DepartureDemand::default(),
    )?;
    let kicker_paid = catalog.schema_version() >= 5 && declaration.kicker_paid;
    let paid_cost = (catalog.schema_version() >= 3).then(|| PaidCostReceipt {
        payer: actor,
        announced_source: source,
        ability: quote.ability.id.clone(),
        declaration,
        mana_spent: spent,
        objects,
        source_damage: None,
        source_payment: None,
        counter: None,
        granted_play,
    });
    if let Some(commander) = quote.path.commander() {
        state
            .record_commander_cast(actor, commander)
            .map_err(Error::from)?;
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
            kicker_paid,
        }],
        paid_cost,
        pending_land: None,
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
    let result = match &offer.action {
        Action::PlayLand { source } => play_land(state, catalog, *actor, context, *source),
        Action::UndoMana { source } => activation::undo(state, catalog, *actor, *source),
        Action::Activate { source, ability } => {
            activation::activate(state, catalog, *actor, context, *source, ability, selection)
        }
        Action::Cast { source, ability } => cast(
            state, catalog, *actor, context, *source, ability, offer, selection,
        ),
        _ => Err(reject(
            "The selected offer is not a native casting, land or activation action",
        )),
    };
    result.map_err(|error| {
        let (source, ability) = match &offer.action {
            Action::PlayLand { source } | Action::UndoMana { source } => (Some(*source), None),
            Action::Cast { source, ability } | Action::Activate { source, ability } => {
                (Some(*source), Some(ability.clone()))
            }
            _ => (None, None),
        };
        error.with_context(ErrorContext {
            source,
            ability,
            controller: Some(*actor),
            ..ErrorContext::default()
        })
    })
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
    let mut required: Vec<_> = offer
        .choices
        .iter()
        .filter(|slot| {
            (target_index(&slot.id).is_some()
                || slot.id == activation::OUTPUT_SLOT
                || object_payment::is_slot(&slot.id)
                || slot.id == declaration::X_SLOT
                || slot.id == modal_targets::MODE_SLOT)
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
            let quote = offered_quote(state, catalog, player, context, card, ability, offer)?
                .ok_or_else(|| reject("Spell is no longer available"))?;
            let mode_ready = modal_targets::extend_required(
                state,
                catalog,
                TargetContext::announcing(*actor, *source),
                &quote.ability.modes,
                prefix,
                &mut required,
            )?;
            if !mode_ready || required.iter().any(|slot| slot.id == declaration::X_SLOT) {
                return Ok(PaymentQuote {
                    next: required,
                    can_finish: false,
                    price: None,
                });
            }
            let complete = required.is_empty();
            if choice_values(prefix, declaration::KICKER_SLOT).is_empty() {
                required.extend(
                    offer
                        .choices
                        .iter()
                        .filter(|slot| slot.id == declaration::KICKER_SLOT)
                        .cloned(),
                );
            }
            let terms = declaration::Terms::read(quote.ability.costs.as_ref(), prefix, false)?;
            let fuel = funding::discover(state, catalog, player)?;
            spell_payment(
                state,
                player,
                catalog,
                terms.checked_price(&quote)?,
                quote.spend_scope,
                &fuel,
            )?
            .quote(prefix, &offer.choices, required, complete)
        }
        Action::Activate { source, ability } => {
            let card = state
                .object(*source)
                .map_err(|_| reject("Activation source is stale"))?;
            let entry = definition(catalog, card)?
                .abilities
                .iter()
                .find(|entry| entry.id == *ability)
                .ok_or_else(|| reject("Ability is no longer available"))?;
            let AbilityKind::Activated { activation: spec } = &entry.kind else {
                return Err(reject("Ability is no longer available"));
            };
            if !activation::available(state, catalog, player, card, spec, Some(context))? {
                return Err(reject("Ability is no longer usable"));
            }
            if matches!(spec.result, ActivationResult::Mana(_)) && !spec.cost.costs_mana() {
                return Ok(PaymentQuote {
                    next: required,
                    can_finish: complete,
                    price: None,
                });
            }
            if !modal_targets::extend_required(
                state,
                catalog,
                TargetContext::announcing(*actor, *source),
                &entry.modes,
                prefix,
                &mut required,
            )? {
                return Ok(PaymentQuote {
                    next: required,
                    can_finish: false,
                    price: None,
                });
            }
            let complete = required.is_empty();
            let fuel = funding::discover(state, catalog, player)?;
            activation::window(state, player, catalog, card, spec, &fuel)?.quote(
                prefix,
                &offer.choices,
                required,
                complete,
            )
        }
        _ => Err(reject("This action has no payment quote")),
    }
}

/// Indicates that policy should walk the authenticated dependent quote.
pub fn requires_declaration_quote(offer: &Offer) -> bool {
    offer.choices.iter().any(|slot| {
        matches!(
            slot.id.as_str(),
            declaration::X_SLOT | declaration::KICKER_SLOT | modal_targets::MODE_SLOT
        ) || object_payment::is_slot(&slot.id)
            || slot.id.starts_with("restrict_")
    }) || offer
        .choices
        .iter()
        .filter(|slot| target_index(&slot.id).is_some())
        .count()
        > 1
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct ActionAdvice {
    pub is_mana: bool,
    pub tap_source: bool,
    pub sacrifice_source: bool,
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
            let card = state.object(*source).map_err(Error::from)?;
            Ok(
                offered_quote(state, catalog, player, context, card, ability, offer)?.map(
                    |quote| ActionAdvice {
                        is_mana: false,
                        tap_source: false,
                        sacrifice_source: false,
                        mana_cost: Some(quote.price.advice()),
                    },
                ),
            )
        }
        Action::Activate { source, ability } => {
            let card = state.object(*source).map_err(Error::from)?;
            Ok(definition(catalog, card)?
                .abilities
                .iter()
                .find(|entry| entry.id == *ability)
                .and_then(|entry| match &entry.kind {
                    AbilityKind::Activated { activation } => Some(ActionAdvice {
                        is_mana: matches!(activation.result, ActivationResult::Mana(_)),
                        tap_source: activation.cost.tap_source,
                        sacrifice_source: activation.cost.sacrifice_source,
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
