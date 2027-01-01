//! Strategic comparisons for known cards and then only already-issued offers.

use super::super::actions::target_index;
use super::super::artifacts::{CardType, Keyword, Operation};
use super::super::scheduler::Step;
use super::super::state::SeatId;
use super::super::view::{CardView, Observation};
use super::super::wire::{Action, ChoiceValue, ManaModeId, Offer, Target};
use super::{choices, interaction};

pub(super) fn cast_score(
    view: &Observation,
    seat: SeatId,
    offer: &Offer,
    tactical: bool,
) -> Option<i32> {
    let Action::Cast { source, .. } = offer.action else {
        return None;
    };
    let price = choice_penalty(view, seat, offer, tactical);
    if let Some(score) = offered_target_value(view, seat, offer, tactical).ok()? {
        return Some(score - price);
    }
    if tactical && interaction::unvalued_group_modifier(view, offer) {
        return None;
    }
    if !view.stack.is_empty() {
        return Some(-10);
    }
    let value = view.visible_card(source).map_or(0, card_value);
    Some(60 + value - price)
}

pub(super) fn extended_cast_score(
    view: &Observation,
    seat: SeatId,
    offer: &Offer,
    factorized: bool,
) -> Option<i32> {
    extended_grant_value(view, seat, offer, factorized)
        .or_else(|| contextual_cast_score(view, seat, offer))
        .or_else(|| {
            let Action::Cast { source, .. } = offer.action else {
                return None;
            };
            let card = view.visible_card(source)?;
            let permanent = card.card_types.iter().any(|kind| {
                matches!(
                    kind,
                    CardType::Creature
                        | CardType::Artifact
                        | CardType::Enchantment
                        | CardType::Planeswalker
                        | CardType::Battle
                )
            });
            let actual_kicker = offer.choices.iter().any(|slot| {
                slot.id == "kicker"
                    && (super::option(slot, "base").is_some()
                        || super::option(slot, "pay").is_some())
            });
            if permanent
                && actual_kicker
                && view
                    .offer_effects(offer.id)
                    .is_some_and(<[Operation]>::is_empty)
            {
                // The base permanent supplies a payoff even when any paid entry
                // effect belongs to its separate triggered ability.
                cast_score(view, seat, offer, true)
            } else {
                None
            }
        })
}

pub(super) fn extended_grant_value(
    view: &Observation,
    seat: SeatId,
    offer: &Offer,
    factorized: bool,
) -> Option<i32> {
    let ordered = view.offer_effects(offer.id)?;
    if !ordered.iter().any(|effect| {
        matches!(
            effect,
            Operation::ShuffleTargetIntoOwnerLibrary { .. }
                | Operation::Reanimate { .. }
                | Operation::ReanimateTargets { .. }
                | Operation::TapTarget { .. }
                | Operation::Regenerate { .. }
                | Operation::CreateTokenCopy { .. }
                | Operation::Transform { target: Some(_), .. }
                | Operation::GrantDeclarationRestriction { .. }
                | Operation::LifeBatch { .. }
                | Operation::ChooseCardsApnap { .. }
                | Operation::OfferOptionalManaPayment { .. }
        ) || factorized
            && matches!(
                effect,
                Operation::CounterUnlessPaid { .. } | Operation::UntapTarget { .. }
            )
    }) {
        return None;
    }

    let value = offer
        .choices
        .iter()
        .filter_map(|slot| Some((target_index(&slot.id)?, slot)))
        .flat_map(|(index, slot)| slot.options.iter().map(move |choice| (index, choice)))
        .filter_map(|(index, choice)| match choice {
            ChoiceValue::Target { target } => {
                extended_target_score(view, seat, offer, index, *target, factorized)
            }
            _ => None,
        })
        .max()?;
    Some(value - choice_penalty(view, seat, offer, true))
}

pub(super) fn extended_target_score(
    view: &Observation,
    seat: SeatId,
    offer: &Offer,
    index: usize,
    target: Target,
    factorized: bool,
) -> Option<i32> {
    let operations = view.offer_effects(offer.id)?;
    operations
        .iter()
        .take(super::MAX_ADVICE_OPERATIONS)
        .filter(|operation| operation.target_slots().contains(&index))
        .filter_map(|operation| {
            if factorized {
                score_factorized_effect(view, seat, offer, operation, target)
            } else {
                score_extended_effect(view, seat, offer, operation, target)
            }
        })
        .max()
}

pub(super) fn score_factorized_effect(
    view: &Observation,
    seat: SeatId,
    offer: &Offer,
    operation: &Operation,
    target: Target,
) -> Option<i32> {
    match operation {
        Operation::CounterUnlessPaid {
            target: index,
            price,
        } => {
            let Target::Stack { stack } = target else {
                return None;
            };
            let item = view
                .stack
                .iter()
                .find(|entry| entry.id == stack && entry.controller != seat)?;
            let opponent = view.player(item.controller)?;
            let units = super::mana_cost_units(*price);
            let floating = opponent.mana.into_iter().fold(0u32, u32::saturating_add);
            let baseline = score_effect(
                view,
                seat,
                offer,
                &Operation::CounterStackTarget {
                    target: *index,
                    destination:
                        crate::game::artifacts::instruction::CounterTargetDestination::Graveyard,
                },
                target,
            )?;
            Some(baseline - if floating >= units { 8 } else { 0 })
        }
        Operation::UntapTarget { .. } => {
            let card = friendly_object(view, seat, target)?;
            card.tapped.then_some(25 + card_value(card))
        }
        _ => score_extended_effect(view, seat, offer, operation, target),
    }
}

pub(super) fn score_extended_effect(
    view: &Observation,
    seat: SeatId,
    offer: &Offer,
    operation: &Operation,
    target: Target,
) -> Option<i32> {
    use super::super::artifacts::instruction::RecipientRef;
    use super::super::artifacts::private_selection::ApnapAction;
    use super::super::combat::declaration_rules::DeclarationRestriction;

    match operation {
        Operation::LifeBatch { batch } => {
            if !matches!(batch.losers, RecipientRef::AnnouncedTarget { .. }) {
                return None;
            }
            let Target::Player { seat: opponent } = target else {
                return None;
            };
            let player = view.player(opponent).filter(|player| player.seat != seat)?;
            return Some(40 + 30i32.saturating_sub(player.life).clamp(0, 30));
        }
        Operation::ChooseCardsApnap { selection } => {
            let Target::Player { seat: affected } = target else {
                return None;
            };
            let player = view.player(affected)?;
            return match selection.action {
                ApnapAction::Discard | ApnapAction::Sacrifice | ApnapAction::Exile
                    if affected != seat =>
                {
                    let pressure = match selection.action {
                        ApnapAction::Discard => player.hand_count.min(10) as i32,
                        _ => player.battlefield.len().min(10) as i32,
                    };
                    Some(30 + pressure)
                }
                ApnapAction::ReturnToHand if affected == seat => Some(20),
                _ => None,
            };
        }
        Operation::OfferOptionalManaPayment { payer, .. } => {
            if !matches!(
                payer,
                RecipientRef::AnnouncedTarget { .. } | RecipientRef::TargetController { .. }
            ) {
                return None;
            }
            let Target::Player { seat: opponent } = target else {
                return None;
            };
            return (opponent != seat).then_some(20);
        }
        _ => {}
    }

    let Target::Object { object } = target else {
        return None;
    };
    match operation {
        Operation::ShuffleTargetIntoOwnerLibrary { .. } => {
            // An opposing permanent can leave through this authorized exile-like
            // interaction even when indestructible. Price its owner’s replacement
            // reveal conservatively from public board pressure, not unknown cards.
            let card = opposing_object(view, seat, target)?;
            let value = card_value(card);
            (value >= 8).then_some(25 + value)
        }
        Operation::Reanimate { .. } | Operation::ReanimateTargets { .. } => {
            let owner = view.player(seat)?;
            let card = owner
                .graveyard
                .iter()
                .find(|card| card.reference == object)?;
            card.card_types
                .contains(&CardType::Creature)
                .then_some(40 + card_value(card))
        }
        Operation::CreateTokenCopy { .. } => {
            let card = friendly_object(view, seat, target)?;
            Some(40 + card_value(card))
        }
        Operation::Transform { target: Some(_), .. } => {
            let card = friendly_object(view, seat, target)?;
            Some(20 + card_value(card))
        }
        Operation::GrantDeclarationRestriction { restriction, .. } => {
            let hostile = matches!(
                restriction,
                DeclarationRestriction::CantAttack
                    | DeclarationRestriction::CantBlock
                    | DeclarationRestriction::BlockOnly { .. }
                    | DeclarationRestriction::SourceBlockPair { .. }
                    | DeclarationRestriction::RequiresAnotherAttacker
                    | DeclarationRestriction::CantAttackOrBlockUnlessPowerAtLeast { .. }
                    | DeclarationRestriction::CantAttackOrBlockUnless { .. }
                    | DeclarationRestriction::AttackEachCombatIfAble
            );
            if hostile {
                let card = opposing_object(view, seat, target)?;
                Some(25 + card_value(card))
            } else {
                let card = friendly_object(view, seat, target)?;
                Some(25 + card_value(card))
            }
        }
        Operation::TapTarget { .. } => {
            let card = opposing_object(view, seat, target)?;
            if card.tapped {
                return None;
            }
            Some(16 + card_value(card))
        }
        Operation::Regenerate { .. } => {
            use super::super::artifacts::recipient::RegenerationPolicy;
            let card = friendly_object(view, seat, target)?;
            if card.keywords.contains(&Keyword::Indestructible) {
                return None;
            }
            let threatened = view
                .stack_target_advice()
                .iter()
                .rev()
                .take(128)
                .any(|advice| {
                    advice.controller != seat
                        && advice.target == target
                        && advice
                            .operations
                            .iter()
                            .take(super::MAX_ADVICE_OPERATIONS)
                            .any(|op| {
                                op.target_slot() == Some(advice.operand)
                                    && match op {
                                        Operation::Destroy { .. } => true,
                                        Operation::DestructionBatch { batch } => {
                                            batch.regeneration == RegenerationPolicy::Allowed
                                        }
                                        _ => false,
                                    }
                            })
                });
            threatened.then_some(80 + card_value(card))
        }
        _ => score_effect(view, seat, offer, operation, target),
    }
}

pub(super) fn contextual_cast_score(
    view: &Observation,
    seat: SeatId,
    offer: &Offer,
) -> Option<i32> {
    if let Some(group) = interaction::group_modifier_score(view, seat, offer) {
        return group.map(|value| value - choice_penalty(view, seat, offer, true));
    }
    if let Some(price_adjusted) = super::paid_intent::strategic_score(view, seat, offer) {
        return price_adjusted.map(|value| value - choice_penalty(view, seat, offer, true));
    }
    cast_score(view, seat, offer, true)
}

pub(super) fn activation_score(
    view: &Observation,
    seat: SeatId,
    offer: &Offer,
    already_floated: bool,
    tactical: bool,
) -> Option<i32> {
    if tactical {
        let advice = view.offer_advice(offer.id)?;
        // Optional mana has no separate payoff proof in this decision. Preserve
        // the issued sources for a payable cast/activate via the normal planner.
        if advice.is_mana {
            return None;
        }
        let price = choice_penalty(view, seat, offer, true);
        if let Some(value) = offered_target_value(view, seat, offer, true).ok()? {
            let equip = view.offer_effects(offer.id).is_some_and(|effects| {
                effects
                    .iter()
                    .any(|effect| matches!(effect, Operation::AttachSource { .. }))
            });
            return Some(value + if equip { 40 } else { 0 } - price);
        }
    }
    if !view.stack.is_empty() {
        return None;
    }
    let player = view.player(seat)?;
    if choices::has_mana_output(offer) {
        // Ordinary offered casts already account for legal funding. Only
        // consider a single explicit colored mode for unfinished development.
        let useful = view
            .offer_advice(offer.id)
            .is_some_and(|advice| advice.is_mana)
            && !already_floated
            && seat == view.turn.active
            && view.turn.step == Step::PrecombatMain
            && player.mana.iter().all(|amount| *amount == 0)
            && player
                .hand
                .iter()
                .any(|card| !card.card_types.contains(&CardType::Land))
            && offer
                .choices
                .iter()
                .flat_map(|slot| &slot.options)
                .any(|value| {
                    matches!(
                        value,
                        ChoiceValue::ManaOutput {
                            mode: ManaModeId::Color(_) | ManaModeId::Bundle(_)
                        }
                    )
                });
        return useful.then_some(5);
    }
    let effects = view.offer_effects(offer.id)?;
    if effects
        .iter()
        .any(|effect| matches!(effect, Operation::AttachSource { .. }))
    {
        let benefit = offered_target_value(view, seat, offer, tactical).ok()??;
        return Some(40 + benefit - mana_penalty(view, offer));
    }
    let benefit = effects
        .iter()
        .filter_map(|effect| match effect {
            Operation::Draw { amount }
                if *amount != 0
                    && player.hand_count <= 3
                    && player.library_count > *amount as usize =>
            {
                Some(25)
            }
            Operation::GainLife { amount } if *amount != 0 && player.life <= 8 => Some(30),
            _ => None,
        })
        .max()?;
    Some(benefit - choice_penalty(view, seat, offer, tactical))
}

fn offered_target_value(
    view: &Observation,
    seat: SeatId,
    offer: &Offer,
    tactical: bool,
) -> Result<Option<i32>, ()> {
    let mut targets = None;
    for slot in &offer.choices {
        let Some(index) = target_index(&slot.id) else {
            continue;
        };
        let score = slot
            .options
            .iter()
            .filter_map(|value| match value {
                ChoiceValue::Target { target } => {
                    target_score(view, seat, offer, index, *target, tactical)
                }
                _ => None,
            })
            .max();
        if slot.min != 0 && score.is_none() {
            return Err(());
        }
        if let Some(score) = score {
            targets = Some(targets.unwrap_or(0i32).saturating_add(score));
        }
    }
    Ok(targets)
}

fn choice_penalty(view: &Observation, seat: SeatId, offer: &Offer, tactical: bool) -> i32 {
    let mana = mana_penalty(view, offer);
    if !tactical {
        return mana;
    }
    let extra_objects: i32 = offer
        .choices
        .iter()
        .filter(|slot| choices::is_cost_object(slot))
        .filter_map(|slot| choices::cost_objects(view, seat, slot))
        .flatten()
        .filter_map(|value| match value {
            ChoiceValue::CostObject { object } => Some(choices::cost_value(view, seat, object)),
            _ => None,
        })
        .sum();
    let source = match offer.action {
        Action::Activate { source, .. } => view.visible_card(source),
        _ => None,
    };
    let source_cost = source
        .zip(view.offer_advice(offer.id))
        .map_or(0, |(card, advice)| {
            if advice.sacrifice_source {
                15 + card_value(card)
            } else if advice.tap_source {
                card.power.unwrap_or(0).clamp(0, 8)
            } else {
                0
            }
        });
    mana.saturating_add(extra_objects)
        .saturating_add(source_cost)
}

fn mana_penalty(view: &Observation, offer: &Offer) -> i32 {
    view.offer_advice(offer.id)
        .and_then(|advice| advice.mana_cost)
        .map_or(0, |(colored, generic)| {
            let demand = colored.into_iter().map(u64::from).sum::<u64>() + generic.min(20);
            i32::try_from(demand.min(20)).unwrap_or(20)
        })
}

pub(super) fn target_score(
    view: &Observation,
    seat: SeatId,
    offer: &Offer,
    slot_index: usize,
    target: Target,
    tactical: bool,
) -> Option<i32> {
    if tactical {
        return interaction::target_score(view, seat, offer, slot_index, target);
    }
    let effects = view.offer_effects(offer.id)?;
    let mut matching = effects
        .iter()
        .filter(|effect| effect.target_slot() == Some(slot_index));
    let score = score_effect(view, seat, offer, matching.next()?, target)?;
    matching.try_fold(score, |total, effect| {
        Some(total.saturating_add(score_effect(view, seat, offer, effect, target)?))
    })
}

pub(super) fn score_effect(
    view: &Observation,
    seat: SeatId,
    offer: &Offer,
    operation: &Operation,
    target: Target,
) -> Option<i32> {
    match operation {
        Operation::Damage { amount, .. } => damage_score(view, seat, target, *amount),
        Operation::ReturnToHand { .. } | Operation::Exile { .. } | Operation::Destroy { .. } => {
            let card = opposing_object(view, seat, target)?;
            if matches!(operation, Operation::Destroy { .. })
                && card.keywords.contains(&Keyword::Indestructible)
            {
                return None;
            }
            let pressure = view
                .attacks
                .iter()
                .any(|attack| attack.attacker == card.reference && attack.defender == seat);
            // Keep removal available when only a negligible target is shown.
            let threat = card_value(card);
            (pressure || threat >= 6).then_some(35 + threat + 35 * i32::from(pressure))
        }
        Operation::ModifyTarget {
            modifier,
            condition: None,
            ..
        } => buff_score(
            view,
            seat,
            target,
            modifier.power,
            modifier.toughness,
            &modifier.keywords,
        ),
        Operation::AddCounters { count, .. } if *count != 0 => {
            let card = friendly_object(view, seat, target)?;
            Some(35 + card_value(card))
        }
        Operation::AddCountersAmount { .. } => {
            let card = friendly_object(view, seat, target)?;
            Some(35 + card_value(card))
        }
        Operation::CounterStackTarget { .. } => {
            let Target::Stack { stack } = target else {
                return None;
            };
            let item = view
                .stack
                .iter()
                .find(|item| item.id == stack && item.controller != seat)?;
            let threatening = item.targets.iter().any(|target| match target {
                Target::Player { seat: affected } => *affected == seat,
                Target::Object { object } => view
                    .visible_card(*object)
                    .is_some_and(|card| card.controller == seat),
                Target::Stack { stack } => view
                    .stack
                    .iter()
                    .any(|entry| entry.id == *stack && entry.controller == seat),
            });
            Some(if threatening { 95 } else { 55 })
        }
        Operation::AttachSource { .. } if matches!(offer.action, Action::Activate { .. }) => {
            equipment_score(view, seat, offer, target)
        }
        Operation::AttachSource { .. } => {
            let card = friendly_object(view, seat, target)?;
            Some(33 + card_value(card))
        }
        _ => None,
    }
}

fn equipment_score(view: &Observation, seat: SeatId, offer: &Offer, target: Target) -> Option<i32> {
    if view.turn.active != seat || view.turn.step != Step::PrecombatMain {
        return None;
    }
    let advice = view.equipment_advice(offer.id)?;
    if advice.power < 0 || advice.toughness < 0 || (advice.power == 0 && advice.toughness == 0) {
        return None;
    }
    let candidate = friendly_object(view, seat, target)?;
    if advice.attached == Some(candidate.reference) {
        return None;
    }
    let useful = carrier_benefit(view, seat, candidate, advice.power, advice.toughness, false)?;
    let existing = if let Some(attached) = advice.attached {
        let current = view.visible_card(attached)?;
        if current.controller != seat {
            0
        } else {
            carrier_benefit(view, seat, current, advice.power, advice.toughness, true)?
        }
    } else {
        0
    };
    // A small improvement is not worth paying to relocate already useful equipment.
    let improvement = useful.saturating_sub(existing);
    (improvement >= 4).then_some(improvement)
}

fn carrier_benefit(
    view: &Observation,
    seat: SeatId,
    creature: &CardView,
    bonus_power: i32,
    bonus_toughness: i32,
    already_attached: bool,
) -> Option<i32> {
    let power = creature.power?;
    let toughness = creature.toughness?;
    let (before_power, before_toughness, after_power, after_toughness) = if already_attached {
        (
            power.saturating_sub(bonus_power),
            toughness.saturating_sub(bonus_toughness),
            power,
            toughness,
        )
    } else {
        (
            power,
            toughness,
            power.saturating_add(bonus_power),
            toughness.saturating_add(bonus_toughness),
        )
    };
    if creature.tapped {
        return Some(0);
    }
    let opponent_rows = view
        .players
        .iter()
        .filter(|player| player.seat != seat && !player.eliminated);
    let road_to_damage = opponent_rows.clone().map(|opponent| {
        let blocker_toughness = opponent
            .battlefield
            .iter()
            .filter(|card| !card.tapped)
            .filter_map(|card| card.toughness)
            .max();
        (opponent.life, blocker_toughness)
    });
    let attack = if before_power > 0
        && after_power > before_power
        && !creature.keywords.contains(&Keyword::Defender)
    {
        road_to_damage
            .map(|(life, blocker)| {
                if blocker.is_none() && before_power < life && after_power >= life {
                    70
                } else if blocker.is_none()
                    && attacks_to_win(life, after_power) < attacks_to_win(life, before_power)
                {
                    12
                } else if blocker
                    .is_some_and(|toughness| before_power < toughness && after_power >= toughness)
                {
                    9
                } else {
                    0
                }
            })
            .max()
            .unwrap_or(0)
    } else {
        0
    };
    let defense = if after_toughness > before_toughness
        && opponent_rows
            .flat_map(|player| &player.battlefield)
            .filter_map(|card| card.power)
            .any(|power| before_toughness <= power && power < after_toughness)
    {
        8
    } else {
        0
    };
    let benefit = attack + defense;
    Some(if benefit > 0 {
        benefit + before_toughness.clamp(0, 6)
    } else {
        0
    })
}

fn attacks_to_win(life: i32, power: i32) -> u32 {
    (life.max(0) as u32).div_ceil(power.max(1) as u32)
}

fn damage_score(view: &Observation, seat: SeatId, target: Target, amount: u32) -> Option<i32> {
    if amount == 0 {
        return None;
    }
    let damage = i32::try_from(amount).unwrap_or(i32::MAX);
    if let Target::Player { seat: opponent } = target {
        let life = view
            .player(opponent)
            .filter(|player| player.seat != seat)?
            .life;
        if damage >= life {
            return Some(160);
        }
        return Some(40 + 30i32.saturating_sub(life).clamp(0, 30));
    }
    let card = opposing_object(view, seat, target)?;
    if card.keywords.contains(&Keyword::Indestructible) || damage < card.toughness? {
        return None;
    }
    let attacks_me = view
        .attacks
        .iter()
        .any(|attack| attack.attacker == card.reference && attack.defender == seat);
    Some(25 + card_value(card) + 40 * i32::from(attacks_me))
}

fn buff_score(
    view: &Observation,
    seat: SeatId,
    target: Target,
    power: i32,
    toughness: i32,
    keywords: &[Keyword],
) -> Option<i32> {
    if power < 0 || toughness < 0 || (power == 0 && toughness == 0 && keywords.is_empty()) {
        return None;
    }
    let card = friendly_object(view, seat, target)?;
    let under_removal = keywords
        .iter()
        .any(|keyword| matches!(keyword, Keyword::Hexproof | Keyword::Indestructible))
        && view
            .stack
            .iter()
            .any(|item| item.controller != seat && item.targets.contains(&target));
    if under_removal {
        return Some(85 + card_value(card));
    }
    if view.turn.step != Step::DeclareBlockers {
        return None;
    }
    let attacking = view
        .attacks
        .iter()
        .any(|attack| attack.attacker == card.reference);
    let blocking = view
        .blocks
        .iter()
        .any(|block| block.blocker == card.reference);
    if !attacking && !blocking {
        return None;
    }
    Some(50 + card_value(card) + power.clamp(0, 12) + toughness.clamp(0, 12))
}

fn opposing_object(view: &Observation, seat: SeatId, target: Target) -> Option<&CardView> {
    let Target::Object { object } = target else {
        return None;
    };
    view.visible_card(object)
        .filter(|card| card.controller != seat)
}

fn friendly_object(view: &Observation, seat: SeatId, target: Target) -> Option<&CardView> {
    let Target::Object { object } = target else {
        return None;
    };
    view.visible_card(object)
        .filter(|card| card.controller == seat)
}

pub(super) fn card_value(card: &CardView) -> i32 {
    let power = card.power.unwrap_or(0).clamp(0, 12);
    let toughness = card.toughness.unwrap_or(0).clamp(0, 12);
    power * 2 + toughness + i32::try_from(card.keywords.len().min(8)).unwrap_or(8)
}
