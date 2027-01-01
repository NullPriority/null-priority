pub(crate) use super::cast_paths::{resolution_paid_spell_faces, resolution_spell_faces};
use super::*;
use crate::game::artifacts::{AbilityDefinition, CardLayout, CardType};
use crate::game::scheduler::child_cast::{ChildMana, ChildQuote, ChildSelections};
use crate::game::wire::ChoiceInput;

pub(crate) struct Proposal {
    pub offer: Offer,
    pub price: QuotedManaPrice,
    pub spend: ManaPool,
    pub selection: Selection,
    pub targets: Vec<Target>,
    pub announced_x: Option<u32>,
    pub selections: ChildSelections,
    pub default_destination: Option<Zone>,
}

struct Candidate<'a> {
    quote: cast_costs::CastQuote<'a>,
    offer: Offer,
    target_slots: usize,
}

fn unsupported(reason: &str) -> Error {
    Error::unsupported("resolution.child_cast", "resolving spell", reason)
}

pub(crate) fn supports_declarations(ability: &AbilityDefinition) -> bool {
    use crate::game::artifacts::target_plan::is_distinct_tap_state_pair;
    use crate::game::artifacts::{Operation, TargetGroup};

    let cipher_pair = ability.targets.is_empty()
        && ability.target_groups.as_slice() == TargetGroup::distinct_permanent_pair().as_slice()
        && matches!(ability.instructions.last(), Some(Operation::EncodeCipher))
        && is_distinct_tap_state_pair(&ability.instructions);
    !ability.has_mode_shape()
        && (ability.target_groups.is_empty() || cipher_pair)
        && supports_price(ability, false)
}

pub(crate) fn supports_miracle_declarations(ability: &AbilityDefinition) -> bool {
    use crate::game::artifacts::action_targets::{TargetCount, TargetGroup};
    if supports_declarations(ability) {
        return true;
    }
    let [group] = ability.target_groups.as_slice() else {
        return false;
    };
    !ability.has_mode_shape()
        && ability.targets.is_empty()
        && ability.costs.as_ref().is_some_and(|cost| cost.x_units > 0)
        && supports_price(ability, false)
        && matches!(
            group.count,
            TargetCount::AnnouncedX {
                minimum: 0,
                coefficient: 1,
                up_to: false
            }
        )
        && *group == TargetGroup::new(group.id, group.requirement.clone(), group.count)
}

fn supports_price(ability: &AbilityDefinition, ordinary_mana_choices: bool) -> bool {
    ability.costs.as_ref().is_none_or(|cost| {
        cost.objects.is_empty()
            && cost.kicker_object.is_none()
            && cost.payment_modifiers.is_empty()
            && cost.random_discard == 0
            && !cost.announced_x_objects
            && !cost.has_announced_x_life()
            && cost.gift.is_none()
            && (ordinary_mana_choices || (cost.kicker.is_none() && cost.entwine.is_none()))
            && cost.addons.is_empty()
            && cost.conspire.is_empty()
            && cost.casualty.is_empty()
            && cost.replicate.is_none()
            && cost.bargain.is_none()
            && cost.paid_entry_copy.is_none()
            && cost.mode_mana_prices.is_none()
            && cost.escalate.is_none()
    })
}

pub(crate) fn runestone_symbols(
    ability: &AbilityDefinition,
    method: CastMethod,
) -> Result<Vec<Option<crate::game::artifacts::cost::PrintedSymbolPayment>>, Error> {
    let costs = ability.costs.as_ref();
    if method != CastMethod::Printed {
        return Ok(vec![None]);
    }
    if costs.and_then(|cost| cost.extended_mana.as_ref()).is_none_or(|mana| mana.is_empty()) {
        return Ok(vec![None]);
    }
    if costs.and_then(|cost| cost.extended_mana.as_ref()).is_some_and(|mana| mana.has_snow()) {
        return Err(unsupported("Runestone lacks a replayable snow-spend quote"));
    }
    super::printed_symbol::branches(costs)
        .map(|branches| branches.into_iter().map(Some).collect())
        .ok_or_else(|| unsupported("Runestone needs a replayable printed-symbol payment"))
}

pub(crate) fn matches_runestone_symbol(
    offer: &Offer,
    symbol: Option<crate::game::artifacts::cost::PrintedSymbolPayment>,
) -> bool {
    super::printed_symbol::matches_offer(offer, symbol)
}

/// The printed-price child uses ordinary object, Kicker and repeatable-mana
/// declarations. Complex adjuncts with independent placement are still closed.
fn supports_runestone_price(ability: &AbilityDefinition) -> bool {
    let object_receipt = |term: &ObjectCost| matches!(term,
        ObjectCost::Sacrifice { .. } | ObjectCost::Discard | ObjectCost::DiscardMultiple { .. }
            | ObjectCost::TapOther { .. } | ObjectCost::TapMultiple { .. }
            | ObjectCost::ExileFromGraveyard { .. } | ObjectCost::Selected { .. });
    ability.costs.as_ref().is_none_or(|cost| {
        cost.objects.iter().all(object_receipt)
            && cost.kicker_object.as_deref().is_none_or(object_receipt)
            && cost.random_discard == 0
            && !cost.announced_x_objects
            && !cost.has_announced_x_life()
            && cost.gift.is_none()
            && cost.conspire.is_empty()
            && cost.casualty.is_empty()
            && cost.replicate.is_none()
            && cost.bargain.is_none()
            && cost.paid_entry_copy.is_none()
            && cost.mode_mana_prices.is_none()
            && cost.escalate.is_none()
    })
}

fn candidate<'a>(
    state: &State,
    catalog: &'a Catalog,
    actor: SeatId,
    source: ObjectRef,
    context: PriorityContext,
    limit: u32,
    mana: ChildMana,
) -> Result<Option<Candidate<'a>>, Error> {
    let player = live_player(state, actor)?;
    let card = state.object(source)?;
    let printed = definition(catalog, card)?;
    if (card.owner != actor && !(card.zone == Zone::Exile && mana.permits_foreign_exile()))
        || card.face_down
        || card.phased_out
        || (card.physical.is_none()
            && !(mana == ChildMana::Free
                && card.kind == crate::game::state::ObjectKind::Copy
                && card.zone == Zone::Exile
                && state.copied_token_form(source).is_some()))
        || state.synthetic_token_form(source).is_some()
    {
        return Ok(None);
    }
    let declare_free_face = matches!(mana, ChildMana::FreeDeclaration { .. } | ChildMana::TopLibraryDeclaration { .. }
        | ChildMana::ExileCohortDeclaration { .. } | ChildMana::SiegeBack);
    if !mana.is_printed_face()
        && !declare_free_face
        && (printed.layout != CardLayout::Single || printed.secondary_face.is_some())
    {
        return Err(unsupported("child cast needs a proposed face choice"));
    }
    if !mana.is_printed_face()
        && (printed.has_type(CardType::Land)
            || crate::game::layers::printed_mana_value(printed) > limit)
    {
        return Ok(None);
    }
    let mut quotes = cast_costs::quotes_for_window(
        state,
        catalog,
        player,
        context,
        card,
        printed,
        &[],
        Some(mana),
    )?;
    let Some(quote) = quotes.pop() else {
        return Ok(None);
    };
    if !quotes.is_empty()
        || quote.path.method != mana.method()
        || !matches!(
            quote.path.authority,
            cast_paths::OriginAuthority::ResolutionFreeCast(_)
        )
    {
        return Err(reject("Child needs exactly one resolution-only price"));
    }
    let frame = CharacteristicRead::new(state, catalog);
    let target_context = TargetContext::announcing(actor, source);
    if mana.is_printed_face() || declare_free_face || matches!(mana, ChildMana::Alternative { .. }) {
        if declare_free_face
            && quote
                .ability
                .costs
                .as_ref()
                .is_some_and(|price| price.x_min != 0)
        {
            return Ok(None);
        }
        let supported = if mana.is_printed_face() {
            supports_runestone_price(quote.ability.as_ref())
        } else if declare_free_face {
            supports_price(quote.ability.as_ref(), true)
        } else {
            supports_miracle_declarations(quote.ability.as_ref())
        };
        let unsupported_buyback = cast_costs::buyback_price(catalog.schema_version(), printed, quote.path.face)
            .is_some_and(|price| !mana.is_printed_face() || price.life() != 0
                || !price.object_spec().objects.is_empty() || price.object_spec().random_discard != 0);
        if !supported
            || unsupported_buyback
            || !splice::offer_splice_slots(&frame, actor, source, printed, quote.path.face)?
                .slots
                .is_empty()
        {
            return Err(unsupported(
                "Child requires an unsupported additional price or replacement declaration",
            ));
        }
        let funding = funding::discover(state, catalog, player)?;
        let mut offers = Vec::new();
        super::append_cast_offers(
            state,
            catalog,
            player,
            context,
            card,
            printed,
            &frame,
            &funding,
            Some(mana),
            &mut offers,
        )?;
        let Some(mut offer) = offers.pop() else {
            return Ok(None);
        };
        if declare_free_face {
            // The resolving permission fixes X, including for modal target pricing.
            offer.choices.retain(|slot| slot.id != declaration::X_SLOT);
        }
        if !offers.is_empty()
            || !matches!(&offer.action, Action::Cast { ability, .. } if *ability == quote.ability.id)
        {
            return Err(reject("Child face has an ambiguous ordinary declaration"));
        }
        return Ok(Some(Candidate {
            quote,
            offer,
            target_slots: 0,
        }));
    }
    let Some(mut choices) =
        modal_targets::offer_ability_targets(&frame, target_context, quote.ability.as_ref())?
    else {
        return Ok(None);
    };
    let target_slots = choices.len();
    let cost = quote.ability.costs.as_ref();
    if let Some(cost) = cost {
        if let Some(reason) = spell_cost_blocker(cost, quote.path.prepared_hybrid(), quote.printed_symbol.is_some())? {
            return Err(unsupported(reason));
        }
        if mana == ChildMana::Free && cost.x_min != 0 {
            return Ok(None);
        }
    }
    if !supports_declarations(quote.ability.as_ref())
        || !splice::offer_splice_slots(&frame, actor, source, printed, quote.path.face)?
            .slots
            .is_empty()
    {
        return Err(unsupported(
            "child cast requires a modal, grouped-target, or splice declaration",
        ));
    }
    let funding = funding::discover(state, catalog, player)?;
    let ceiling = addon_target_ceiling(&frame, target_context, quote.ability.as_ref())?;
    let modifiers = quote.payment_modifiers(state, actor);
    let modifier_slots = object_payment::offer_modifier_slots(&frame, actor, source, &modifiers)?;
    let generic_capacity = max_modifier_generic_discount(&modifier_slots);
    let mut prices = declaration::offer(
        state, &quote, player, catalog, &funding, ceiling, generic_capacity, false, true,
    )?;
    super::convoke::augment_offer(state, catalog, player, &quote, &funding, &modifier_slots, &mut prices)?;
    let Some(prices) = prices else { return Ok(None); };
    if prices
        .declaration
        .iter()
        .any(|slot| slot.id != declaration::X_SLOT && !super::colored_life::is_slot(&slot.id))
    {
        return Err(unsupported(
            "child cast requires an additional price choice",
        ));
    }
    choices.extend(prices.declaration.into_iter()
        .filter(|slot| mana != ChildMana::Free || super::colored_life::is_slot(&slot.id)));
    choices.extend(modifier_slots);
    choices.extend(prices.payment);
    let offer = Offer {
        id: OfferId(0),
        action: Action::Cast {
            source,
            ability: quote.ability.id.clone(),
        },
        choices,
    };
    Ok(Some(Candidate {
        quote,
        offer,
        target_slots,
    }))
}

pub(crate) fn declared_offer(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    context: PriorityContext,
    limit: u32,
    mana: ChildMana,
) -> Result<Option<Offer>, Error> {
    Ok(candidate(state, catalog, actor, source, context, limit, mana)?.map(|c| c.offer))
}

pub(crate) fn propose(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    context: PriorityContext,
    limit: u32,
) -> Result<Option<Proposal>, Error> {
    let Some(candidate) = candidate(
        state,
        catalog,
        actor,
        source,
        context,
        limit,
        ChildMana::Free,
    )?
    else {
        return Ok(None);
    };
    if candidate.target_slots != 0 {
        return Err(unsupported("child cast requires a target declaration"));
    }
    plan(
        state,
        catalog,
        actor,
        source,
        context,
        ChildMana::Free,
        candidate,
        &Selection::default(),
    )
}

pub(crate) fn selected(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    context: PriorityContext,
    limit: u32,
    mana: ChildMana,
    selection: &Selection,
) -> Result<Option<Proposal>, Error> {
    let Some(candidate) = candidate(state, catalog, actor, source, context, limit, mana)? else {
        return Ok(None);
    };
    plan(
        state, catalog, actor, source, context, mana, candidate, selection,
    )
}

fn plan(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    context: PriorityContext,
    mana: ChildMana,
    candidate: Candidate<'_>,
    selection: &Selection,
) -> Result<Option<Proposal>, Error> {
    let Candidate { quote, offer, .. } = candidate;
    let mut selection = selection.clone();
    let costs = quote.ability.costs.as_ref();
    if matches!(
        mana,
        ChildMana::Free | ChildMana::FreeDeclaration { .. } | ChildMana::TopLibraryDeclaration { .. }
        | ChildMana::ExileCohortDeclaration { .. }
    ) && costs.is_some_and(|cost| cost.x_units > 0)
    {
        selection.choices.push(ChoiceInput {
            slot: declaration::X_SLOT.into(),
            values: vec![ChoiceValue::Number { value: 0 }],
        });
    }
    let terms = declaration::Terms::read(costs, &selection, true)?;
    let announced_x = terms.announced_x;
    declaration::validate_x_limit(state, costs, announced_x)?;
    let frame = CharacteristicRead::new(state, catalog);
    let (modes, targets, groups) = modal_targets::declare_ability_targets_with_entwine(
        state,
        catalog,
        &frame,
        TargetContext::announcing(actor, source),
        quote.ability.as_ref(),
        terms.addon.as_slice(),
        terms.entwine_paid,
        &selection,
    )?;
    let mut declaration = object_payment::declare(&frame, actor, source, costs, &selection, terms)?;
    declaration.printed_symbol = quote.printed_symbol;
    modal_targets::record_modes(&mut declaration, quote.ability.as_ref(), modes);
    if let Some(groups) = groups {
        declaration.target_groups = groups.groups;
        declaration.damage_shares = groups.shares;
    }
    let player = live_player(state, actor)?;
    let card = state.object(source)?;
    let printed = definition(catalog, card)?;
    let quote = if targets.is_empty() {
        quote
    } else {
        cast_costs::quotes_for_window(
            state,
            catalog,
            player,
            context,
            card,
            printed,
            &targets,
            Some(mana),
        )?
        .into_iter()
        .find(|priced| priced.ability.id == quote.ability.id)
        .ok_or_else(|| reject("Child quote changed after its target declaration"))?
    };
    let modifiers = quote.payment_modifiers(state, actor);
    let payments = read_modifier_payments(&frame, actor, source, &modifiers, &selection)?;
    let life = super::colored_life::Plan::read(state, catalog, actor, &quote, &selection)?;
    let buyback = declaration::read_buyback(
        cast_costs::buyback_price(catalog.schema_version(), printed, quote.path.face)
            .filter(|price| price.for_quote(&quote) && offer.choices.iter().any(|slot| slot.id == declaration::BUYBACK_SLOT)),
        &selection,
    )?;
    let destination = if buyback.is_some() && quote.default_destination == Zone::Graveyard {
        Zone::Hand
    } else {
        quote.default_destination
    };
    let mut extra = Vec::new();
    extra.extend(object_payment::additional_mana(quote.ability.costs.as_ref(), &selection)?);
    extra.extend(buyback.map(|price| price.mana));
    let price = terms.checked_price_with_life_reductions(&quote, &extra, &payments.discount, life.reductions())?;
    if price.snow() != 0 {
        return Err(unsupported(
            "child cast lacks a replayable snow-spend quote",
        ));
    }
    let funding = funding::discover(state, catalog, player)?;
    let funding = reserve_modifier_objects(&funding, &payments);
    let window = spell_payment(
        state,
        player,
        catalog,
        price,
        quote.spend_scope.with_kicked(terms.kicker_paid),
        &funding,
    )?;
    if !window.payable() {
        return Ok(None);
    }
    let plan = window.plan(&selection)?;
    let (colored, generic) = price.advice();
    Ok(Some(Proposal {
        offer,
        price: QuotedManaPrice { generic, colored },
        spend: plan.spent,
        selection,
        targets,
        announced_x,
        selections: ChildSelections::from_declaration(&declaration),
        default_destination: mana.is_printed_face().then_some(destination),
    }))
}

pub(crate) fn commit(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    context: PriorityContext,
    proposal: &Proposal,
    child: &ChildQuote,
) -> Result<ActionOutcome, Error> {
    let Action::Cast { source, ability } = &proposal.offer.action else {
        return Err(reject("Expected a child spell"));
    };
    super::cast(
        state,
        catalog,
        actor,
        context,
        *source,
        ability,
        &proposal.offer,
        &proposal.selection,
        Some(child),
    )
}
