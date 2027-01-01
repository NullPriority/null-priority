//! Propose an extension to an issued price prefix. Scheduler still owns the full reply.

use _np_rules_native::game::actions::{
    PaymentQuote, mode_id, mode_target_index, requires_declaration_quote, target_index,
};
use _np_rules_native::game::artifacts::cost::ModeId;
use _np_rules_native::game::artifacts::instruction_path::EffectCondition;
use _np_rules_native::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
use _np_rules_native::game::artifacts::{Keyword, Operation};
use _np_rules_native::game::combat::creature_damage::CreatureDamageMode;
use _np_rules_native::game::state::SeatId;
use _np_rules_native::game::view::Observation;
use _np_rules_native::game::wire::{
    Action, ChoiceInput, ChoiceSlot, ChoiceValue, Decision, Error, ErrorCode, Offer,
    PaymentQuoteRequest, Selection, Target,
};
use super::{
    MAX_ADVICE_OPERATIONS, PilotError, PolicyStop, announcement_choices, choices, priority,
};

const MAX_QUOTE_CALLS: usize = 32;
const MAX_SLOT_BRANCHES: usize = 4;
const MAX_PAIR_PARTNERS: usize = 12;
const MAX_PREFIX_FIELDS: usize = 16;

#[derive(Default)]
pub(super) struct QuoteBudget {
    calls: usize,
}

impl QuoteBudget {
    pub(super) fn calls(&self) -> usize {
        self.calls
    }

    fn consume(&mut self) -> Result<(), PilotError> {
        if self.calls >= MAX_QUOTE_CALLS {
            return Err(PolicyStop::WorkLimit.into());
        }
        self.calls += 1;
        Ok(())
    }
}

pub(super) fn nonprinted_route(offer: &Offer) -> bool {
    use _np_rules_native::game::actions::{OfferedCastRoute, offered_cast_route};

    offered_cast_route(offer).is_some_and(|route| route != OfferedCastRoute::Printed)
}

pub(super) fn select_resolution_payment(
    view: &Observation,
    seat: SeatId,
    decision: &Decision,
    offer: &Offer,
    budget: &mut QuoteBudget,
    quote: &mut impl FnMut(&PaymentQuoteRequest) -> Result<PaymentQuote, Error>,
) -> Result<Option<Selection>, PilotError> {
    let mut request = PaymentQuoteRequest {
        expected_revision: decision.revision,
        decision_id: decision.id,
        offer_id: offer.id,
        prefix: Selection::default(),
    };
    budget.consume()?;
    let opening = quote(&request).map_err(PilotError::Observation)?;
    let [slot] = opening.next.as_slice() else {
        return Ok(None);
    };
    if opening.can_finish || slot.id != "resolution_payment" || slot.min != 1 || slot.max != 1 {
        return Ok(None);
    }

    let retained_value = view
        .stack
        .last()
        .filter(|stack| stack.controller == seat)
        .and_then(|stack| stack.source)
        .and_then(|object| super::battlefield_card(view, object))
        .filter(|card| card.controller == seat)
        .map_or(0, |card| {
            let urgent_blocker = !card.tapped
                && card.power.is_some_and(|power| power > 0)
                && view.player(seat).is_some_and(|player| player.life <= 8);
            priority::card_value(card) + if urgent_blocker { 5 } else { 0 }
        });

    if retained_value > 0
        && let Some(pay) = super::option(slot, "pay")
        && let Some(candidate) = super::continuations::singleton(slot, pay)
    {
        request.prefix = candidate;
        budget.consume()?;
        match quote(&request) {
            Ok(bound) => {
                if bound.can_finish
                    && bound.price.is_some_and(|price| {
                        let total = price
                            .colored
                            .into_iter()
                            .map(u64::from)
                            .sum::<u64>()
                            .saturating_add(price.generic);
                        u64::try_from(retained_value)
                            .is_ok_and(|value| value >= total.saturating_mul(3))
                    })
                {
                    return Ok(Some(request.prefix));
                }
            }
            Err(error) if error.code == ErrorCode::InvalidSelection => {}
            Err(error) => return Err(PilotError::Observation(error)),
        }
    }

    let Some(decline) = super::option(slot, "decline")
        .and_then(|choice| super::continuations::singleton(slot, choice))
    else {
        return Ok(None);
    };
    request.prefix = decline;
    budget.consume()?;
    let final_quote = quote(&request).map_err(PilotError::Observation)?;
    Ok(final_quote.can_finish.then_some(request.prefix))
}

pub(super) fn requires_quote(offer: &Offer) -> bool {
    matches!(offer.action, Action::Cast { .. } | Action::Activate { .. })
        && requires_declaration_quote(offer)
}

pub(super) fn requires_factorized_quote(offer: &Offer) -> bool {
    use _np_rules_native::game::actions::DeclarationSlot;

    matches!(
        offer.action,
        Action::Cast { .. } | Action::Activate { .. } | Action::ChooseTriggerTargets { .. }
    ) && offer.choices.iter().any(|slot| {
        matches!(
            declaration_slot_with_mode(&slot.id).map(|(_, role)| role),
            Some(
                DeclarationSlot::Mode
                    | DeclarationSlot::TargetGroup(_)
                    | DeclarationSlot::DamageShare { .. }
                    | DeclarationSlot::Addon(_)
                    | DeclarationSlot::PriceOption
            )
        )
    })
}

pub(super) fn strategic_score(
    view: &Observation,
    seat: SeatId,
    offer: &Offer,
) -> Option<Option<i32>> {
    let mut modes = offer
        .choices
        .iter()
        .flat_map(|slot| &slot.options)
        .filter_map(mode_id)
        .peekable();
    if modes.peek().is_some() {
        return Some(
            modes
                .take(MAX_SLOT_BRANCHES)
                .filter_map(|mode| branch_value(view, seat, offer, Some(mode)))
                .max(),
        );
    }
    (offer
        .choices
        .iter()
        .any(|slot| matches!(slot.id.as_str(), "x" | "kicker"))
        || program(view, offer, None).is_some_and(|effects| {
            effects
                .iter()
                .any(|operation| matches!(operation, Operation::CreaturePowerDamage { .. }))
        }))
    .then(|| branch_value(view, seat, offer, None))
}

fn operative(operations: &[Operation]) -> Option<Vec<&Operation>> {
    if operations.len() > MAX_ADVICE_OPERATIONS {
        return None;
    }
    let mut pending: Vec<_> = operations.iter().rev().collect();
    let mut leaves = Vec::new();
    let mut visited = 0;
    while let Some(operation) = pending.pop() {
        visited += 1;
        if visited + pending.len() > MAX_ADVICE_OPERATIONS {
            return None;
        }
        if let Operation::Sequence { body } = operation {
            if visited + pending.len() + body.len() > MAX_ADVICE_OPERATIONS {
                return None;
            }
            pending.extend(body.iter().rev());
        } else {
            leaves.push(operation);
        }
    }
    Some(leaves)
}

fn program<'a>(
    view: &'a Observation,
    offer: &Offer,
    mode: Option<ModeId>,
) -> Option<Vec<&'a Operation>> {
    operative(match mode {
        Some(mode) => view.mode_effects(offer.id, mode)?,
        None => view.offer_effects(offer.id)?,
    })
}

fn target_slot_for(slot: &str, mode: Option<ModeId>) -> Option<usize> {
    if let Some(mode) = mode {
        let (branch, index) = mode_target_index(slot)?;
        (mode == branch).then_some(index)
    } else {
        target_index(slot)
    }
}

fn branch_value(
    view: &Observation,
    seat: SeatId,
    offer: &Offer,
    mode: Option<ModeId>,
) -> Option<i32> {
    let program = program(view, offer, mode)?;
    let player = view.player(seat)?;
    let best_direct = program
        .iter()
        .filter_map(|operation| match operation {
            Operation::Draw { amount }
                if *amount > 0 && (*amount as usize) < player.library_count =>
            {
                Some(48 - player.hand_count.min(6) as i32)
            }
            Operation::GainLife { amount } if *amount > 0 && player.life <= 8 => Some(35),
            Operation::CreateToken {
                count,
                recipient: None,
                ..
            } if *count > 0 => Some(55),
            Operation::CreateTokenAmount {
                amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                recipient: None,
                ..
            } => Some(52),
            Operation::CreateTokenDynamicPT {
                power_expr,
                toughness_expr,
                recipient: None,
                ..
            } if power_expr.as_ref() == Some(&AmountExpr::Captured(BoundAmountRef::AnnouncedX))
                || toughness_expr.as_ref() == Some(&AmountExpr::Captured(BoundAmountRef::AnnouncedX)) => {
                Some(52)
            }
            _ => None,
        })
        .max();
    let best_target = offer
        .choices
        .iter()
        .filter_map(|slot| target_slot_for(&slot.id, mode).map(|index| (slot, index)))
        .flat_map(|(slot, index)| {
            slot.options.iter().filter_map(move |choice| {
                let ChoiceValue::Target { target } = choice else {
                    return None;
                };
                Some((index, *target))
            })
        })
        .filter_map(|(index, target)| {
            tactical_target_value(view, seat, offer, &program, index, target).or_else(|| {
                pair_offer_score(view, seat, offer, mode, &program, None, index, target)
            })
        })
        .max();
    best_direct.into_iter().chain(best_target).max()
}

fn tactical_target_value(
    view: &Observation,
    seat: SeatId,
    offer: &Offer,
    program: &[&Operation],
    index: usize,
    target: Target,
) -> Option<i32> {
    program
        .iter()
        .filter(|effect| effect.target_slots().contains(&index))
        .filter_map(|operation| {
            if matches!(
                operation,
                Operation::DamageAmount {
                    amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                    ..
                }
            ) {
                return x_target_info(view, seat, target).map(|(value, _)| value);
            }
            if matches!(operation, Operation::DestructionBatch { .. }) {
                let single = Operation::Destroy {
                    target: u8::try_from(index).ok()?,
                };
                return priority::score_effect(view, seat, offer, &single, target);
            }
            priority::score_effect(view, seat, offer, operation, target)
        })
        .max()
}

fn pair_offer_score(
    view: &Observation,
    seat: SeatId,
    offer: &Offer,
    selected_mode: Option<ModeId>,
    operations: &[&Operation],
    selected: Option<&Selection>,
    index: usize,
    target: Target,
) -> Option<i32> {
    operations
        .iter()
        .filter_map(|operation| {
            let Operation::CreaturePowerDamage {
                source,
                recipient,
                mode,
            } = operation
            else {
                return None;
            };
            let source = usize::from(*source);
            let recipient = usize::from(*recipient);
            let partner = if index == source {
                recipient
            } else if index == recipient {
                source
            } else {
                return None;
            };
            let slot = offer
                .choices
                .iter()
                .find(|slot| target_slot_for(&slot.id, selected_mode) == Some(partner))?;
            let values = selected
                .and_then(|selection| selection.choices.iter().find(|input| input.slot == slot.id))
                .map_or(slot.options.as_slice(), |input| input.values.as_slice());
            values
                .iter()
                .take(MAX_PAIR_PARTNERS)
                .filter_map(|choice| {
                    let ChoiceValue::Target { target: other } = choice else {
                        return None;
                    };
                    let (striker, defender) = if index == source {
                        (target, *other)
                    } else {
                        (*other, target)
                    };
                    let (Target::Object { object: striker }, Target::Object { object: defender }) =
                        (striker, defender)
                    else {
                        return None;
                    };
                    let own = super::battlefield_card(view, striker)
                        .filter(|card| card.controller == seat)?;
                    let enemy = super::battlefield_card(view, defender)
                        .filter(|card| card.controller != seat)?;
                    let lethal =
                        |from: &_np_rules_native::game::view::CardView, to: &_np_rules_native::game::view::CardView| {
                            let damage = i64::from(from.power.unwrap_or(0));
                            damage > 0
                                && !to.keywords.contains(&Keyword::Indestructible)
                                && view
                                    .protection_blocks_creature_damage(from.reference, to.reference)
                                    == Some(false)
                                && (from.keywords.contains(&Keyword::Deathtouch)
                                    || to.toughness.is_some_and(|toughness| {
                                        damage + i64::from(to.marked_damage) >= i64::from(toughness)
                                    }))
                        };
                    if !lethal(own, enemy) {
                        return None;
                    }
                    let trade = *mode == CreatureDamageMode::Fight && lethal(enemy, own);
                    let benefit = priority::card_value(enemy)
                        - if trade {
                            priority::card_value(own) + 5
                        } else {
                            0
                        };
                    (benefit > 0).then_some(45 + benefit)
                })
                .max()
        })
        .max()
}

fn x_target_info(view: &Observation, seat: SeatId, target: Target) -> Option<(i32, u32)> {
    match target {
        Target::Player { seat: opponent } if opponent != seat => {
            let life = u32::try_from(view.player(opponent)?.life).ok()?;
            (life > 0 && life <= 5).then_some((160, life))
        }
        Target::Object { object } => {
            let card = super::battlefield_card(view, object)?;
            if card.controller == seat || card.keywords.contains(&Keyword::Indestructible) {
                return None;
            }
            let health = i64::from(card.toughness?) - i64::from(card.marked_damage);
            Some((
                45 + priority::card_value(card),
                u32::try_from(health.max(1)).ok()?,
            ))
        }
        _ => None,
    }
}

pub(super) fn select(
    view: &Observation,
    seat: SeatId,
    decision: &Decision,
    offer: &Offer,
    extended: bool,
    factorized: bool,
    budget: &mut QuoteBudget,
    quote: &mut impl FnMut(&PaymentQuoteRequest) -> Result<PaymentQuote, Error>,
) -> Result<Option<Selection>, PilotError> {
    let mut walk = QuoteWalk {
        view,
        seat,
        offer,
        extended,
        factorized,
        budget,
        quote,
    };
    walk.visit(
        PaymentQuoteRequest {
            expected_revision: decision.revision,
            decision_id: decision.id,
            offer_id: offer.id,
            prefix: Selection::default(),
        },
        None,
    )
}

struct QuoteWalk<'a, Query> {
    view: &'a Observation,
    seat: SeatId,
    offer: &'a Offer,
    extended: bool,
    factorized: bool,
    budget: &'a mut QuoteBudget,
    quote: &'a mut Query,
}

impl<Query: FnMut(&PaymentQuoteRequest) -> Result<PaymentQuote, Error>> QuoteWalk<'_, Query> {
    fn visit(
        &mut self,
        request: PaymentQuoteRequest,
        price_ceiling: Option<u64>,
    ) -> Result<Option<Selection>, PilotError> {
        self.budget.consume()?;
        let quoted = match (self.quote)(&request) {
            Ok(quoted) => quoted,
            Err(error) if error.code == ErrorCode::InvalidSelection => return Ok(None),
            Err(error) => return Err(PilotError::Observation(error)),
        };
        if let Some(limit) = price_ceiling
            && (quoted
                .price
                .as_ref()
                .is_some_and(|price| quoted_units(price) > limit)
                || quoted.can_finish && quoted.price.is_none())
        {
            return Ok(None);
        }
        if request.prefix.choices.len() >= MAX_PREFIX_FIELDS {
            return if quoted.can_finish {
                Ok(self.acceptable(&request.prefix).then_some(request.prefix))
            } else {
                Err(PolicyStop::WorkLimit.into())
            };
        }
        let eligible = |slot: &&ChoiceSlot| {
            !request
                .prefix
                .choices
                .iter()
                .any(|choice| choice.slot == slot.id)
        };
        let projected;
        let next = if self.factorized {
            projected = quoted
                .next
                .iter()
                .filter_map(|slot| {
                    use _np_rules_native::game::actions::QuotedSlotDomain;
                    match quoted
                        .updates
                        .iter()
                        .find(|update| update.slot == slot.id)
                        .map(|update| &update.domain)
                    {
                        Some(QuotedSlotDomain::Inactive) => None,
                        Some(QuotedSlotDomain::Constrained { min, max, options }) => {
                            Some(ChoiceSlot {
                                id: slot.id.clone(),
                                min: *min,
                                max: *max,
                                options: options.clone(),
                            })
                        }
                        Some(QuotedSlotDomain::Unchanged) | None => Some(slot.clone()),
                    }
                })
                .collect::<Vec<_>>();
            projected.as_slice()
        } else {
            quoted.next.as_slice()
        };
        let mut unfinished = next.iter().filter(eligible);
        let optional_kicker = unfinished.clone().find(|slot| slot.id == "kicker");
        if let Some(slot) = optional_kicker
            && let Some(value) = paid_kicker(slot, true)
        {
            if self.extended
                && let Some(margin) =
                    super::continuations::kicked_entry_margin(self.view, self.seat, self.offer)
                && let Some(base) = quoted.price.as_ref()
                && let Some(complete) = self.extend(
                    &request,
                    slot,
                    vec![value.clone()],
                    Some(quoted_units(base).saturating_add(margin)),
                )?
            {
                return Ok(Some(complete));
            }
            if self.kicker_is_useful()
                && let Some(complete) = self.extend(&request, slot, vec![value], price_ceiling)?
            {
                return Ok(Some(complete));
            }
        }
        if quoted.can_finish {
            return Ok(self.acceptable(&request.prefix).then_some(request.prefix));
        }
        let required_x = self
            .factorized
            .then(|| {
                unfinished.clone().find(|slot| {
                    slot.min > 0
                        && _np_rules_native::game::actions::declaration_slot(&slot.id)
                            == Some(_np_rules_native::game::actions::DeclarationSlot::X)
                })
            })
            .flatten();
        let Some(slot) = required_x.or_else(|| unfinished.find(|slot| slot.min > 0)) else {
            return Ok(None);
        };
        for values in self.preferred(slot, &request.prefix, &quoted) {
            if let Some(complete) = self.extend(&request, slot, values, price_ceiling)? {
                return Ok(Some(complete));
            }
        }
        Ok(None)
    }

    fn extend(
        &mut self,
        request: &PaymentQuoteRequest,
        slot: &ChoiceSlot,
        values: Vec<ChoiceValue>,
        price_ceiling: Option<u64>,
    ) -> Result<Option<Selection>, PilotError> {
        if !(usize::from(slot.min)..=usize::from(slot.max)).contains(&values.len())
            || values.iter().any(|value| !slot.accepts(value))
        {
            return Ok(None);
        }
        let mut next = request.clone();
        next.prefix.choices.push(ChoiceInput {
            slot: slot.id.clone(),
            values,
        });
        self.visit(next, price_ceiling)
    }

    fn preferred(
        &self,
        slot: &ChoiceSlot,
        prefix: &Selection,
        quote: &PaymentQuote,
    ) -> Vec<Vec<ChoiceValue>> {
        if self.factorized
            && let Some((scoped_mode, role)) = declaration_slot_with_mode(&slot.id)
            && let Some(values) = self.factorized_values(slot, scoped_mode, role, prefix, quote)
        {
            return values;
        }
        let selected_mode = declaration_slot_with_mode(&slot.id)
            .and_then(|(mode, _)| mode)
            .or_else(|| mode_target_index(&slot.id).map(|(mode, _)| mode))
            .or_else(|| selected_mode(prefix));
        match slot.id.as_str() {
            "x" => {
                let useful = self.x_floor();
                [
                    announced_x(slot, useful),
                    announced_x(slot, 1),
                    announced_x(slot, 0),
                ]
                .into_iter()
                .flatten()
                .fold(Vec::<Vec<_>>::new(), |mut options, value| {
                    if !options.iter().any(|existing| existing.contains(&value)) {
                        options.push(vec![value]);
                    }
                    options
                })
            }
            "payment" => super::option(slot, "auto")
                .map(|value| vec![vec![value]])
                .unwrap_or_default(),
            "price_option" => slot
                .options
                .iter()
                .filter(|value| matches!(value, ChoiceValue::Option { .. }))
                .take(MAX_SLOT_BRANCHES)
                .map(|value| vec![value.clone()])
                .collect(),
            "mode" => {
                let mut modes: Vec<_> = slot
                    .options
                    .iter()
                    .filter_map(|choice| {
                        let mode = mode_id(choice)?;
                        let value =
                            branch_value(self.view, self.seat, self.offer, Some(mode)).unwrap_or(0);
                        Some((value, choice))
                    })
                    .collect();
                modes.sort_by_key(|(value, _)| std::cmp::Reverse(*value));
                let choices: Vec<_> = modes
                    .into_iter()
                    .take(MAX_SLOT_BRANCHES.max(usize::from(slot.min)))
                    .map(|(_, choice)| choice.clone())
                    .collect();
                distinct_prefixes(&choices, usize::from(slot.min))
            }
            "crew_tap" | "saddle_tap" if choices::is_cost_object(slot) => {
                let mut options = slot.options.clone();
                options.sort_by_key(|value| match value {
                    ChoiceValue::CostObject { object } => {
                        let power = self
                            .view
                            .visible_card(*object)
                            .and_then(|card| card.power)
                            .unwrap_or(0);
                        (
                            power <= 0,
                            std::cmp::Reverse(power),
                            choices::cost_value(self.view, self.seat, *object),
                        )
                    }
                    _ => (true, std::cmp::Reverse(0), i32::MAX),
                });
                let mut attempts = Vec::new();
                let min_count = usize::from(slot.min).max(1);
                let max_count = usize::from(slot.max).min(options.len());
                for count in min_count..=max_count {
                    if attempts.len() >= MAX_SLOT_BRANCHES {
                        break;
                    }
                    let mut picked = Vec::with_capacity(count);
                    for choice in &options {
                        if picked.len() == count {
                            break;
                        }
                        if !picked.contains(choice) {
                            picked.push(choice.clone());
                        }
                    }
                    if picked.len() == count {
                        attempts.push(picked);
                    }
                }
                attempts
            }
            _ if choices::is_cost_object(slot) => {
                let mut options = slot.options.clone();
                options.sort_by_key(|value| match value {
                    ChoiceValue::CostObject { object } => {
                        choices::cost_value(self.view, self.seat, *object)
                    }
                    _ => i32::MAX,
                });
                if self.factorized {
                    return announcement_choices::slot_extensions(
                        slot,
                        usize::from(slot.min),
                        announcement_choices::Repetition::Distinct,
                        |value, _| match value {
                            ChoiceValue::CostObject { object } => {
                                Some(-choices::cost_value(self.view, self.seat, *object))
                            }
                            _ => None,
                        },
                    )
                    .into_iter()
                    .map(|entry| entry.values)
                    .collect();
                }
                distinct_prefixes(&options, usize::from(slot.min))
            }
            _ if let Some(index) = target_slot_for(&slot.id, selected_mode) => {
                let program = program(self.view, self.offer, selected_mode).unwrap_or_default();
                let mut options: Vec<_> = slot
                    .options
                    .iter()
                    .filter_map(|value| {
                        let ChoiceValue::Target { target } = value else {
                            return None;
                        };
                        let score = tactical_target_value(
                            self.view, self.seat, self.offer, &program, index, *target,
                        )
                        .or_else(|| {
                            self.extended
                                .then(|| {
                                    program
                                        .iter()
                                        .filter(|effect| effect.target_slots().contains(&index))
                                        .filter_map(|effect| {
                                            if self.factorized {
                                                priority::score_factorized_effect(
                                                    self.view, self.seat, self.offer, effect,
                                                    *target,
                                                )
                                            } else {
                                                priority::score_extended_effect(
                                                    self.view, self.seat, self.offer, effect,
                                                    *target,
                                                )
                                            }
                                        })
                                        .max()
                                })
                                .flatten()
                        })
                        .or_else(|| {
                            pair_offer_score(
                                self.view,
                                self.seat,
                                self.offer,
                                selected_mode,
                                &program,
                                Some(prefix),
                                index,
                                *target,
                            )
                        })
                        .or_else(|| {
                            selected_mode
                                .is_none()
                                .then(|| {
                                    priority::target_score(
                                        self.view, self.seat, self.offer, index, *target, true,
                                    )
                                })
                                .flatten()
                        })?;
                        Some((score, value.clone()))
                    })
                    .collect();
                options.sort_by_key(|(score, _)| std::cmp::Reverse(*score));
                let values: Vec<_> = options.into_iter().map(|(_, value)| value).collect();
                let mut prefixes = distinct_prefixes(&values, usize::from(slot.min));
                if prefixes.is_empty()
                    && matches!(self.offer.action, Action::ChooseTriggerTargets { .. })
                    && slot.min > 0
                {
                    let legal: Vec<_> = slot
                        .options
                        .iter()
                        .filter(|value| matches!(value, ChoiceValue::Target { .. }))
                        .cloned()
                        .collect();
                    prefixes = distinct_prefixes(&legal, usize::from(slot.min));
                }
                prefixes
            }
            _ => super::forced_value(slot)
                .map(|value| vec![vec![value]])
                .unwrap_or_default(),
        }
    }

    fn factorized_values(
        &self,
        slot: &ChoiceSlot,
        scoped_mode: Option<ModeId>,
        role: _np_rules_native::game::actions::DeclarationSlot,
        prefix: &Selection,
        quote: &PaymentQuote,
    ) -> Option<Vec<Vec<ChoiceValue>>> {
        use _np_rules_native::game::actions::DeclarationSlot;
        use _np_rules_native::game::artifacts::allocated_damage::AllocatedDamage;
        use super::announcement_choices::{Repetition, quoted_numbers, slot_extensions};

        let effects = match scoped_mode {
            Some(mode) => program(self.view, self.offer, Some(mode)).unwrap_or_default(),
            None => self.active_operations(prefix),
        };
        let allocated = |group| {
            effects.iter().find_map(|effect| match effect {
                Operation::AllocatedDamage { allocation }
                    if allocation_group(allocation) == Some(group) =>
                {
                    Some(allocation)
                }
                _ => None,
            })
        };
        let values = |choices: Vec<ChoiceInput>| {
            Some(choices.into_iter().map(|choice| choice.values).collect())
        };
        if slot.min > slot.max {
            return values(Vec::new());
        }

        match role {
            DeclarationSlot::Mode => values(slot_extensions(
                slot,
                usize::from(slot.min),
                Repetition::Distinct,
                |option, _| {
                    let mode = mode_id(option)?;
                    Some(branch_value(self.view, self.seat, self.offer, Some(mode)).unwrap_or(0))
                },
            )),
            DeclarationSlot::TargetGroup(group) => {
                let damage = allocated(group);
                let amount = match damage {
                    Some(AllocatedDamage::Split { total, .. }) => Some(*total),
                    Some(
                        AllocatedDamage::SplitAmount {
                            total: AmountExpr::Fixed(value),
                            ..
                        }
                        | AllocatedDamage::MultiKickerEach {
                            amount: AmountExpr::Fixed(value),
                            ..
                        }
                        | AllocatedDamage::EachTarget {
                            amount: AmountExpr::Fixed(value),
                            ..
                        },
                    ) => u32::try_from(*value).ok(),
                    Some(
                        AllocatedDamage::SplitAmount {
                            total: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                            ..
                        }
                        | AllocatedDamage::MultiKickerEach {
                            amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                            ..
                        }
                        | AllocatedDamage::EachTarget {
                            amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                            ..
                        },
                    ) => declared_number(prefix, DeclarationSlot::X),
                    _ => None,
                };
                // Prefer targets not already picked in other target groups in this prefix
                // so `globally_distinct` and `different_from_groups` succeed on the first try
                // while keeping reused targets as fallback when reuse is legal.
                let already_chosen: std::collections::BTreeSet<Target> = prefix
                    .choices
                    .iter()
                    .filter(|input| {
                        input.slot != slot.id
                            && matches!(
                                declaration_slot_with_mode(&input.slot),
                                Some((mode, DeclarationSlot::TargetGroup(_))) if mode == scoped_mode
                            )
                    })
                    .flat_map(|input| &input.values)
                    .filter_map(|value| match value {
                        ChoiceValue::Target { target } => Some(*target),
                        _ => None,
                    })
                    .collect();
                let rough_target = |option: &ChoiceValue| {
                    let ChoiceValue::Target { target } = option else {
                        return None;
                    };
                    let base = if damage.is_some() {
                        if let Some((merit, needed)) = x_target_info(self.view, self.seat, *target)
                            && amount.is_none_or(|bound| needed <= bound)
                        {
                            merit
                        } else if matches!(target, Target::Player { seat } if *seat != self.seat) {
                            8
                        } else {
                            -10
                        }
                    } else {
                        0
                    };
                    let distinct_bonus = if already_chosen.contains(target) {
                        0
                    } else {
                        100
                    };
                    Some(base.saturating_add(distinct_bonus))
                };
                let minimum = usize::from(slot.min);
                let count = if let Some(AllocatedDamage::Split { total, .. }) = damage {
                    // Budget only currently visible lethal doses. The authority
                    // still supplies every allowed occurrence and exact share.
                    let mut costs = Vec::new();
                    for value in &slot.options {
                        if let ChoiceValue::Target { target } = value
                            && let Some((_, needed)) = x_target_info(self.view, self.seat, *target)
                            && needed <= *total
                        {
                            costs.push(needed);
                        }
                    }
                    costs.sort_unstable();
                    let mut remaining = *total;
                    let useful = costs
                        .into_iter()
                        .take_while(|cost| {
                            if *cost > remaining {
                                return false;
                            }
                            remaining -= *cost;
                            true
                        })
                        .count();
                    useful.clamp(minimum, usize::from(slot.max))
                } else {
                    minimum
                };
                let mut sequences =
                    slot_extensions(slot, count, Repetition::Distinct, |candidate, _| {
                        rough_target(candidate)
                    });
                if count != minimum {
                    sequences.extend(slot_extensions(
                        slot,
                        minimum,
                        Repetition::Distinct,
                        |candidate, _| rough_target(candidate),
                    ));
                }
                values(sequences)
            }
            DeclarationSlot::DamageShare { group, occurrence } => {
                let target = prefix
                    .choices
                    .iter()
                    .find(|input| {
                        declaration_slot_with_mode(&input.slot)
                            == Some((scoped_mode, DeclarationSlot::TargetGroup(group)))
                    })
                    .and_then(|input| input.values.get(usize::from(occurrence)))
                    .and_then(|value| {
                        let ChoiceValue::Target { target } = value else {
                            return None;
                        };
                        Some(*target)
                    });
                let remaining = quote
                    .next
                    .iter()
                    .filter(|offered| {
                        matches!(
                            declaration_slot_with_mode(&offered.id),
                            Some((mode, DeclarationSlot::DamageShare { group: id, .. }))
                                if mode == scoped_mode && id == group
                        )
                    })
                    .count();
                let preferred = if remaining == 1 && allocated(group).is_some() {
                    // The live quote's upper bound is the full remainder for
                    // the final missing occurrence in a fixed-total allocation.
                    highest_number(slot)
                } else {
                    target
                        .and_then(|target| x_target_info(self.view, self.seat, target))
                        .map(|(_, needed)| needed)
                };
                values(quoted_numbers(slot, preferred))
            }
            DeclarationSlot::Addon(addon) => {
                let desired = effects.iter().find_map(|effect| {
                    let Operation::AllocatedDamage {
                        allocation: AllocatedDamage::MultiKickerEach { group, kicker_slot, .. }
                    } = effect
                    else { return None; };
                    if *kicker_slot != addon { return None; }
                    let x = declared_number(prefix, DeclarationSlot::X)?;
                    let group_slot = self.offer.choices.iter().find(|candidate| {
                        _np_rules_native::game::actions::declaration_slot(&candidate.id) == Some(DeclarationSlot::TargetGroup(*group))
                    })?;
                    let profitable = group_slot.options.iter().filter(|value| {
                        matches!(value, ChoiceValue::Target { target }
                            if x_target_info(self.view, self.seat, *target).is_some_and(|(_, need)| need <= x))
                    }).take(3).count();
                    Some(if profitable >= 2 { 1 } else { 0 })
                });
                values(quoted_numbers(slot, Some(desired.unwrap_or(0))))
            }
            DeclarationSlot::PriceOption => values(slot_extensions(
                slot,
                usize::from(slot.min),
                Repetition::Distinct,
                |candidate, _| matches!(candidate, ChoiceValue::Option { .. }).then_some(0),
            )),
            _ => None,
        }
    }

    fn active_operations<'b>(&'b self, prefix: &Selection) -> Vec<&'b Operation> {
        let modes = selected_modes(prefix);
        if modes.is_empty() {
            return program(self.view, self.offer, None).unwrap_or_default();
        }
        modes
            .into_iter()
            .flat_map(|mode| program(self.view, self.offer, Some(mode)).unwrap_or_default())
            .take(MAX_ADVICE_OPERATIONS)
            .collect()
    }

    fn x_floor(&self) -> u32 {
        let Some(effects) = program(self.view, self.offer, None) else {
            return 0;
        };
        let announced = AmountExpr::Captured(BoundAmountRef::AnnouncedX);
        if self.factorized
            && let Some(group) =
                effects.iter().find_map(|effect| {
                    match effect {
            Operation::AllocatedDamage {
                allocation:
                    _np_rules_native::game::artifacts::allocated_damage::AllocatedDamage::MultiKickerEach {
                        group,
                        amount,
                        ..
                    },
            } if amount == &announced => Some(*group),
            _ => None,
        }
                })
        {
            let potential = self.offer.choices.iter().find(|slot| {
                _np_rules_native::game::actions::declaration_slot(&slot.id)
                    == Some(_np_rules_native::game::actions::DeclarationSlot::TargetGroup(group))
            });
            return potential
                .into_iter()
                .flat_map(|slot| &slot.options)
                .filter_map(|value| match value {
                    ChoiceValue::Target { target } => x_target_info(self.view, self.seat, *target),
                    _ => None,
                })
                .max_by_key(|(value, _)| *value)
                .map_or(1, |(_, health)| health);
        }
        if effects.iter().any(|operation| {
            matches!(
                operation,
                Operation::CreateTokenAmount { amount, .. } if amount == &announced
            ) || matches!(
                operation,
                Operation::CreateTokenDynamicPT {
                    amount,
                    power_expr,
                    toughness_expr,
                    ..
                } if amount == &announced
                    || power_expr.as_ref() == Some(&announced)
                    || toughness_expr.as_ref() == Some(&announced)
            )
        }) {
            return 2;
        }
        self.offer
            .choices
            .iter()
            .filter_map(|slot| target_index(&slot.id).map(|index| (slot, index)))
            .filter(|(_, index)| {
                effects.iter().any(|operation| {
                    matches!(operation, Operation::DamageAmount { amount, target }
                    if amount == &announced && usize::from(*target) == *index)
                })
            })
            .flat_map(|(slot, _)| &slot.options)
            .filter_map(|choice| match choice {
                ChoiceValue::Target { target } => x_target_info(self.view, self.seat, *target),
                _ => None,
            })
            .max_by_key(|(score, _)| *score)
            .map_or(1, |(_, health)| health)
    }

    fn acceptable(&self, selection: &Selection) -> bool {
        let Some(x) = selection.choices.iter().find_map(|input| {
            match (input.slot.as_str(), input.values.as_slice()) {
                ("x", [ChoiceValue::Number { value }]) => Some(*value),
                _ => None,
            }
        }) else {
            return true;
        };
        let announced = AmountExpr::Captured(BoundAmountRef::AnnouncedX);
        if self.factorized && x > 0
            && self.active_operations(selection).iter().any(|effect| {
                let Operation::AllocatedDamage {
                    allocation: _np_rules_native::game::artifacts::allocated_damage::AllocatedDamage::MultiKickerEach {
                        group, amount, ..
                    },
                } = effect else { return false };
                amount == &announced && selection.choices.iter()
                    .filter(|input| _np_rules_native::game::actions::declaration_slot(&input.slot)
                        == Some(_np_rules_native::game::actions::DeclarationSlot::TargetGroup(*group)))
                    .flat_map(|input| &input.values)
                    .any(|value| matches!(value, ChoiceValue::Target { target }
                        if x_target_info(self.view, self.seat, *target).is_some_and(|(_, required)| x >= required)
                        || matches!(target, Target::Player { seat } if *seat != self.seat)))
            })
        {
            return true;
        }
        let modes = selected_modes(selection);
        let branches: Vec<Option<ModeId>> = if modes.is_empty() {
            vec![None]
        } else {
            modes.into_iter().map(Some).collect()
        };
        branches.into_iter().any(|mode| {
            program(self.view, self.offer, mode).is_some_and(|effects| {
                effects.iter().any(|operation| match operation {
                    Operation::CreateTokenAmount {
                        amount,
                        recipient: None,
                        ..
                    } => amount == &announced && x > 0,
                    Operation::CreateTokenDynamicPT {
                        amount,
                        power_expr,
                        toughness_expr,
                        recipient: None,
                        ..
                    } => {
                        (amount == &announced
                            || power_expr.as_ref() == Some(&announced)
                            || toughness_expr.as_ref() == Some(&announced))
                            && x > 0
                    }
                    Operation::AllocatedDamage {
                        allocation:
                            _np_rules_native::game::artifacts::allocated_damage::AllocatedDamage::SplitAmount {
                                group,
                                total,
                            },
                    } if total == &announced && x > 0 => selection
                        .choices
                        .iter()
                        .filter(|input| {
                            declaration_slot_with_mode(&input.slot)
                                == Some((
                                    mode,
                                    _np_rules_native::game::actions::DeclarationSlot::TargetGroup(*group),
                                ))
                        })
                        .flat_map(|input| &input.values)
                        .any(|choice| matches!(choice, ChoiceValue::Target { .. })),
                    Operation::AllocatedDamage {
                        allocation:
                            _np_rules_native::game::artifacts::allocated_damage::AllocatedDamage::EachTarget {
                                group,
                                amount,
                            },
                    } if amount == &announced && x > 0 => selection
                        .choices
                        .iter()
                        .filter(|input| {
                            declaration_slot_with_mode(&input.slot)
                                == Some((
                                    mode,
                                    _np_rules_native::game::actions::DeclarationSlot::TargetGroup(*group),
                                ))
                        })
                        .flat_map(|input| &input.values)
                        .any(|choice| matches!(choice, ChoiceValue::Target { .. })),
                    Operation::DamageAmount { amount, target } if amount == &announced => {
                        selection
                            .choices
                            .iter()
                            .filter(|input| {
                                target_slot_for(&input.slot, mode) == Some(usize::from(*target))
                            })
                            .flat_map(|input| &input.values)
                            .any(|choice| {
                                matches!(choice, ChoiceValue::Target { target }
                                    if x_target_info(self.view, self.seat, *target)
                                        .is_some_and(|(_, required)| x >= required))
                            })
                    }
                    _ => false,
                })
            })
        })
    }

    fn kicker_is_useful(&self) -> bool {
        let Some(player) = self.view.player(self.seat) else {
            return false;
        };
        program(self.view, self.offer, None).is_some_and(|operations| {
            operations
                .iter()
                .take(MAX_ADVICE_OPERATIONS)
                .any(|operation| {
                    let Operation::Conditional {
                        condition: EffectCondition::PaidKicker,
                        then_body,
                        ..
                    } = operation
                    else {
                        return false;
                    };
                    then_body
                        .iter()
                        .take(MAX_ADVICE_OPERATIONS)
                        .any(|effect| match effect {
                            Operation::Draw { amount } => {
                                *amount > 0
                                    && player.hand_count <= 3
                                    && (*amount as usize) < player.library_count
                            }
                            Operation::CreateToken {
                                count,
                                recipient: None,
                                ..
                            } => *count > 0,
                            Operation::GainLife { amount } => *amount > 0 && player.life <= 8,
                            _ => false,
                        })
                })
        })
    }
}

fn declaration_slot_with_mode(
    slot: &str,
) -> Option<(Option<ModeId>, _np_rules_native::game::actions::DeclarationSlot)> {
    if let Some(role) = _np_rules_native::game::actions::declaration_slot(slot) {
        return Some((None, role));
    }
    let (mode, rest) = slot.strip_prefix("mode_")?.split_once('_')?;
    let parsed = mode.parse::<u16>().ok()?;
    if mode != parsed.to_string() {
        return None;
    }
    let role = _np_rules_native::game::actions::declaration_slot(rest)?;
    Some((Some(ModeId(parsed)), role))
}

fn allocation_group(
    allocation: &_np_rules_native::game::artifacts::allocated_damage::AllocatedDamage,
) -> Option<_np_rules_native::game::artifacts::action_targets::TargetGroupId> {
    use _np_rules_native::game::artifacts::allocated_damage::AllocatedDamage;

    match allocation {
        AllocatedDamage::Split { group, .. }
        | AllocatedDamage::SplitAmount { group, .. }
        | AllocatedDamage::SplitByAnnouncedX { group, .. }
        | AllocatedDamage::MultiKickerEach { group, .. }
        | AllocatedDamage::EachTarget { group, .. } => Some(*group),
        AllocatedDamage::FixedTargetRoles { .. } => None,
    }
}

fn declared_number(
    selection: &Selection,
    role: _np_rules_native::game::actions::DeclarationSlot,
) -> Option<u32> {
    let input = selection
        .choices
        .iter()
        .find(|entry| _np_rules_native::game::actions::declaration_slot(&entry.slot) == Some(role))?;
    match input.values.as_slice() {
        [ChoiceValue::Number { value }] => Some(*value),
        _ => None,
    }
}

fn highest_number(slot: &ChoiceSlot) -> Option<u32> {
    slot.options
        .iter()
        .filter_map(|option| match option {
            ChoiceValue::Number { value } => Some(*value),
            ChoiceValue::NumberRange { maximum, .. } => Some(*maximum),
            _ => None,
        })
        .max()
}

fn quoted_units(price: &_np_rules_native::game::actions::QuotedManaPrice) -> u64 {
    price
        .colored
        .into_iter()
        .map(u64::from)
        .sum::<u64>()
        .saturating_add(price.generic)
}

fn selected_modes(selection: &Selection) -> Vec<ModeId> {
    selection
        .choices
        .iter()
        .find(|input| input.slot == "mode")
        .into_iter()
        .flat_map(|input| input.values.iter().filter_map(mode_id))
        .collect()
}

fn selected_mode(selection: &Selection) -> Option<ModeId> {
    selected_modes(selection).into_iter().next()
}

fn distinct_prefixes(options: &[ChoiceValue], count: usize) -> Vec<Vec<ChoiceValue>> {
    // Existing announced targets are distinct within each slot. Authority
    // alone decides how selections in separate groups interact.
    let mut prefixes = Vec::new();
    for start in 0..options.len().min(MAX_SLOT_BRANCHES) {
        let mut values = Vec::new();
        for choice in &options[start..] {
            if values.len() == count {
                break;
            }
            if !values.contains(choice) {
                values.push(choice.clone());
            }
        }
        if values.len() == count {
            prefixes.push(values);
        }
    }
    prefixes
}

/// Smallest actually advertised X that meets the current scoped strategic threshold.
/// The caller requests a fresh actor/revision-bound quote for the resulting prefix.
pub(super) fn announced_x(slot: &ChoiceSlot, useful_floor: u32) -> Option<ChoiceValue> {
    if slot.id != "x" || slot.min != 1 || slot.max != 1 {
        return None;
    }
    let chosen = slot
        .options
        .iter()
        .filter_map(|choice| match choice {
            ChoiceValue::Number { value } if *value >= useful_floor => Some(*value),
            ChoiceValue::NumberRange {
                minimum, maximum, ..
            } => {
                let price = useful_floor.max(*minimum);
                (price <= *maximum).then_some(price)
            }
            _ => None,
        })
        .min()?;
    Some(ChoiceValue::Number { value: chosen })
}

/// The normal un-kicked branch omits the optional field. An unoffered paid
/// branch cannot be chosen solely because the effect would benefit.
pub(super) fn paid_kicker(slot: &ChoiceSlot, useful: bool) -> Option<ChoiceValue> {
    if !useful || slot.id != "kicker" || slot.min != 0 || slot.max != 1 {
        return None;
    }
    let [
        ChoiceValue::Option { id: base },
        ChoiceValue::Option { id: paid },
    ] = slot.options.as_slice()
    else {
        return None;
    };
    if base == "base" && paid == "pay" {
        Some(slot.options[1].clone())
    } else if base == "pay" && paid == "base" {
        Some(slot.options[0].clone())
    } else {
        None
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn x_uses_only_an_issued_feasible_interval() {
        let slot = ChoiceSlot {
            id: "x".into(),
            min: 1,
            max: 1,
            options: vec![
                ChoiceValue::NumberRange {
                    minimum: 0,
                    maximum: 2,
                    suggested: None,
                },
                ChoiceValue::Number { value: 5 },
            ],
        };
        assert_eq!(
            announced_x(&slot, 0),
            Some(ChoiceValue::Number { value: 0 })
        );
        assert_eq!(
            announced_x(&slot, 1),
            Some(ChoiceValue::Number { value: 1 })
        );
        assert_eq!(
            announced_x(&slot, 3),
            Some(ChoiceValue::Number { value: 5 })
        );
        assert_eq!(announced_x(&slot, 6), None);
    }

    #[test]
    fn kicker_requires_both_an_issued_paid_branch_and_visible_usefulness() {
        let mut slot = ChoiceSlot {
            id: "kicker".into(),
            min: 0,
            max: 1,
            options: vec![ChoiceValue::Option { id: "base".into() }],
        };
        assert_eq!(paid_kicker(&slot, true), None);
        slot.options.push(ChoiceValue::Option { id: "pay".into() });
        assert_eq!(paid_kicker(&slot, false), None);
        assert_eq!(paid_kicker(&slot, true), Some(slot.options[1].clone()));
    }
}
