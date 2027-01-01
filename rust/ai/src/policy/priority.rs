//! Strategic comparisons for known cards and then only already-issued offers.

use _np_rules_native::game::actions::target_index;
use _np_rules_native::game::artifacts::{CardType, Keyword, Operation};
use _np_rules_native::game::scheduler::Step;
use _np_rules_native::game::state::SeatId;
use _np_rules_native::game::view::{CardView, Observation};
use _np_rules_native::game::wire::{Action, ChoiceValue, ManaModeId, Offer, Target};
use super::{choices, interaction};
use serde::Serialize;

/// The actual terms used to rank an offer. The benefit is the estimate from the
/// indicated strategy before choice penalties. All values come from the
/// acting seat's observation and describe the ranking before resolution.
#[derive(Clone, Copy, Debug, Serialize, PartialEq, Eq)]
pub(super) struct PriorityScore {
    pub(super) total: i32,
    pub(super) reason: &'static str,
    base: i32,
    benefit: i32,
    mana_penalty: i32,
    objects_penalty: i32,
    source_penalty: i32,
}

#[derive(Clone, Copy, Default)]
struct Penalties {
    mana: i32,
    objects: i32,
    source: i32,
}

impl Penalties {
    fn score(self, reason: &'static str, base: i32, benefit: i32) -> PriorityScore {
        let price = self
            .mana
            .saturating_add(self.objects)
            .saturating_add(self.source);
        PriorityScore {
            total: base + benefit - price,
            reason,
            base,
            benefit,
            mana_penalty: self.mana,
            objects_penalty: self.objects,
            source_penalty: self.source,
        }
    }
}

pub(super) fn strategic_price(
    view: &Observation,
    seat: SeatId,
    offer: &Offer,
    reason: &'static str,
    benefit: i32,
) -> PriorityScore {
    choice_penalty(view, seat, offer, true).score(reason, 0, benefit)
}

/// A spell which improves future actions is most valuable before paying for
/// those actions. Only refine already-valued development on an empty stack.
pub(super) fn development(
    view: &Observation,
    seat: SeatId,
    offer: &Offer,
    base: Option<PriorityScore>,
    tempo: bool,
) -> Option<PriorityScore> {
    let base = base?;
    if base.reason != "cast_card_value" || !view.stack.is_empty() || view.turn.active != seat {
        return Some(base);
    }
    let Some(hint) = view.initiative().get(&offer.id) else {
        return Some(base);
    };
    let me = view.player(seat)?;
    let lands = me
        .battlefield
        .iter()
        .filter(|c| c.card_types.contains(&CardType::Land))
        .count();
    // A discount on a future turn cannot rescue the current board. For
    // the tempo pilot force early ramp only for a positive immediate return.
    let accelerates = hint.accelerant && (!tempo || hint.immediate_mana > base.mana_penalty as u32);
    let payoff = hint.recurring && (!tempo || hint.payoff_ready);
    let (tag, weight) = if accelerates && lands <= 4 && me.hand_count > 1 {
        ("early_acceleration", 82)
    } else if payoff && me.hand_count > 0 && me.library_count > 3 {
        ("establish_cast_or_attack_payoff", 80)
    } else if hint.amplifier {
        ("establish_damage_bonus", 79)
    } else if !tempo && hint.haste && view.turn.step == Step::PrecombatMain {
        ("immediate_body", 72 + base.benefit.clamp(0, 10))
    } else if hint.bodies >= 2
        && (!tempo
            || me
                .battlefield
                .iter()
                .filter(|card| card.card_types.contains(&CardType::Creature))
                .count()
                < 2)
    {
        (
            "develop_multiple_bodies",
            61 + 3 * hint.bodies.min(5) as i32,
        )
    } else {
        return Some(base);
    };
    if weight <= base.base.saturating_add(base.benefit) {
        return Some(base);
    }
    Some(strategic_price(view, seat, offer, tag, weight))
}

pub(super) fn cast_score(
    view: &Observation,
    seat: SeatId,
    offer: &Offer,
    tactical: bool,
) -> Option<PriorityScore> {
    let Action::Cast { source, .. } = offer.action else {
        return None;
    };
    let price = choice_penalty(view, seat, offer, tactical);
    if let Some(score) = offered_target_value(view, seat, offer, tactical).ok()? {
        return Some(price.score("cast_target_value", 0, score));
    }
    if tactical && interaction::unvalued_group_modifier(view, offer) {
        return None;
    }
    if !view.stack.is_empty() {
        return Some(Penalties::default().score("cast_nonempty_stack", -10, 0));
    }
    let value = view.visible_card(source).map_or(0, card_value);
    Some(price.score("cast_card_value", 60, value))
}

pub(super) fn extended_cast_score(
    view: &Observation,
    seat: SeatId,
    offer: &Offer,
    factorized: bool,
) -> Option<PriorityScore> {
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
) -> Option<PriorityScore> {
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
                | Operation::Transform {
                    target: Some(_),
                    ..
                }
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
    Some(choice_penalty(view, seat, offer, true).score("extended_target_value", 0, value))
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
                        _np_rules_native::game::artifacts::instruction::CounterTargetDestination::Graveyard,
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
    use _np_rules_native::game::artifacts::instruction::RecipientRef;
    use _np_rules_native::game::artifacts::private_selection::ApnapAction;
    use _np_rules_native::game::combat::declaration_rules::DeclarationRestriction;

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
        Operation::Transform {
            target: Some(_), ..
        } => {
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
            use _np_rules_native::game::artifacts::recipient::RegenerationPolicy;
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
) -> Option<PriorityScore> {
    if let Some(group) = interaction::group_modifier_score(view, seat, offer) {
        return group.map(|value| {
            choice_penalty(view, seat, offer, true).score("cast_group_modifier", 0, value)
        });
    }
    if let Some(price_adjusted) = super::paid_intent::strategic_score(view, seat, offer) {
        return price_adjusted.map(|value| {
            choice_penalty(view, seat, offer, true).score("cast_paid_branch", 0, value)
        });
    }
    cast_score(view, seat, offer, true)
}

/// A draw activation can permanently remove a current mana source. Keep
/// it through the draw step and while it bridges a visible funding gap.
/// Restrict this estimate to an independent mana ability actually offered.
pub(super) fn retain_mana_source(
    view: &Observation,
    seat: SeatId,
    offer: &Offer,
) -> Option<&'static str> {
    let demand = view.high_mana_demand()?;
    let Action::Activate { source, .. } = offer.action else {
        return None;
    };
    if !view.offer_advice(offer.id)?.sacrifice_source
        || !matches!(view.offer_effects(offer.id),Some([Operation::Draw{amount}]) if *amount>0)
        || !view.decision.as_ref()?.offers.iter().any(|o| {
            matches!(o.action,Action::Activate{source:s,..} if s==source)
                && view
                    .offer_advice(o.id)
                    .is_some_and(|a| a.is_mana && !a.sacrifice_source)
        })
    {
        return None;
    }
    if view.turn.active == seat && matches!(view.turn.step, Step::Upkeep | Step::Draw) {
        return Some("wait_for_natural_draw");
    }
    let me = view.player(seat)?;
    let lands = me
        .battlefield
        .iter()
        .filter(|c| c.card_types.contains(&CardType::Land) && !c.phased_out())
        .count();
    if (demand as usize) > lands && (demand as usize) <= lands + 3 {
        return Some("retain_mana_for_visible_spell");
    }
    None
}

pub(super) fn activation_score(
    view: &Observation,
    seat: SeatId,
    offer: &Offer,
    already_floated: bool,
    tactical: bool,
) -> Option<PriorityScore> {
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
            return Some(if equip {
                price.score("activate_equip", 40, value)
            } else {
                price.score("activate_target_value", 0, value)
            });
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
        return useful.then(|| Penalties::default().score("activate_colored_mana", 5, 0));
    }
    let effects = view.offer_effects(offer.id)?;
    if effects
        .iter()
        .any(|effect| matches!(effect, Operation::AttachSource { .. }))
    {
        let benefit = offered_target_value(view, seat, offer, tactical).ok()??;
        let price = Penalties {
            mana: mana_penalty(view, offer),
            ..Penalties::default()
        };
        return Some(price.score("activate_equip", 40, benefit));
    }
    let (benefit, reason) = effects
        .iter()
        .filter_map(|effect| match effect {
            Operation::Draw { amount }
                if *amount != 0
                    && player.hand_count <= 3
                    && player.library_count > *amount as usize =>
            {
                Some((25, "activate_draw_low_hand"))
            }
            Operation::GainLife { amount } if *amount != 0 && player.life <= 8 => {
                Some((30, "activate_gain_low_life"))
            }
            _ => None,
        })
        .max_by_key(|&(benefit, _)| benefit)?;
    Some(choice_penalty(view, seat, offer, tactical).score(reason, 0, benefit))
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

fn choice_penalty(view: &Observation, seat: SeatId, offer: &Offer, tactical: bool) -> Penalties {
    let mana = mana_penalty(view, offer);
    if !tactical {
        return Penalties {
            mana,
            ..Penalties::default()
        };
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
    Penalties {
        mana,
        objects: extra_objects,
        source: source_cost,
    }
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::policy::test_support::{fixture_ability, fixture_catalog_v6, fixture_land_definition};
    use _np_rules_native::game::{
        Game,
        artifacts::{
            AbilityKind, ActivationResult, ActivationSpec, ManaColor, ManaCost,
        },
        state::{Fixture, FixtureCard, FixturePlayer, GameConfig, Zone},
    };
    use std::sync::Arc;

    const SEAT: SeatId = SeatId(0);

    fn offers(life: i32) -> Observation {
        let land = fixture_land_definition("65000000-0000-4000-8000-000000000081", "Mountain");
        let id = "65000000-0000-4000-8000-000000000082";
        let mut creature = fixture_land_definition(id, "Priority witness");
        creature.card_types = vec![CardType::Creature];
        creature.basic = false;
        creature.subtypes = vec!["Goblin".into()];
        creature.power = Some(2);
        creature.toughness = Some(3);
        creature.colors = vec![ManaColor::Red];
        creature.mana_cost = Some(ManaCost {
            generic: 1,
            colored: [0; 6],
        });
        let mut activation = ActivationSpec::from_v1(ManaColor::Red);
        activation.result = ActivationResult::Stack;
        activation.cost.tap_source = false;
        activation.cost.sacrifice_source = true;
        activation.cost.mana.generic = 1;
        creature.abilities = vec![
            fixture_ability(format!("{id}:spell"), AbilityKind::Spell, vec![], vec![]),
            fixture_ability(
                format!("{id}:activate"),
                AbilityKind::Activated { activation },
                vec![],
                vec![Operation::GainLife { amount: 2 }],
            ),
        ];
        let cards = [
            (&land, Zone::Battlefield),
            (&creature, Zone::Battlefield),
            (&creature, Zone::Hand),
        ]
        .into_iter()
        .map(|(card, zone)| FixtureCard {
            definition: card.id.clone(),
            owner: SEAT,
            controller: SEAT,
            zone,
            tapped: false,
            commander: false,
        })
        .collect();
        let catalog = Arc::new(fixture_catalog_v6(vec![land, creature]).unwrap());
        let game = Game::from_checked_fixture(
            catalog,
            Fixture {
                game_id: "priority".into(),
                seed: 21,
                first_player: SEAT,
                config: GameConfig::default(),
                players: ["A", "B"]
                    .into_iter()
                    .map(|label| FixturePlayer {
                        label: label.into(),
                        life,
                    })
                    .collect(),
                cards,
            },
        )
        .unwrap();
        game.observe_pilot(SEAT, _np_rules_native::game::pilot::PilotAdvice {
            action: true, ..Default::default()
        }).unwrap()
    }

    #[test]
    fn cast_reports_visible_material_and_actual_mana_demand() {
        let view = offers(8);
        let cast = view
            .decision
            .as_ref()
            .unwrap()
            .offers
            .iter()
            .find(|o| matches!(o.action, Action::Cast { .. }))
            .unwrap();
        // Base 60 plus two power twice and three toughness, less one mana.
        let expected = PriorityScore {
            total: 66,
            reason: "cast_card_value",
            base: 60,
            benefit: 7,
            mana_penalty: 1,
            objects_penalty: 0,
            source_penalty: 0,
        };
        assert_eq!(cast_score(&view, SEAT, cast, false), Some(expected));
        assert_eq!(contextual_cast_score(&view, SEAT, cast), Some(expected));
        assert_eq!(extended_cast_score(&view, SEAT, cast, true), Some(expected));
    }

    #[test]
    fn tactical_cost_breakdown_counts_the_selected_object_only() {
        let view = offers(8);
        let mut cast = view
            .decision
            .as_ref()
            .unwrap()
            .offers
            .iter()
            .find(|o| matches!(o.action, Action::Cast { .. }))
            .unwrap()
            .clone();
        // Isolate ranking from command admission by adding one synthetic slot.
        // Sacrificing the 2/3 costs seven points. The land would cost twenty.
        let options = view
            .player(SEAT)
            .unwrap()
            .battlefield
            .iter()
            .map(|card| ChoiceValue::CostObject {
                object: card.reference,
            })
            .collect::<Vec<_>>();
        assert_eq!(options.len(), 2);
        cast.choices.push(_np_rules_native::game::wire::ChoiceSlot {
            id: "object_cost".into(),
            min: 1,
            max: 1,
            options,
        });
        let score = cast_score(&view, SEAT, &cast, true).unwrap();
        assert_eq!(
            serde_json::to_value(score).unwrap(),
            serde_json::json!({
                "reason": "cast_card_value", "base": 60, "benefit": 7,
                "mana_penalty": 1, "objects_penalty": 7, "source_penalty": 0, "total": 59
            })
        );
        assert_eq!(cast_score(&view, SEAT, &cast, false).unwrap().total, 66);
    }

    #[test]
    fn activation_explains_sacrifice_and_does_not_rank_life_gain_above_threshold() {
        for life in [8, 9] {
            let view = offers(life);
            let activation = view.decision.as_ref().unwrap().offers.iter().find(|o| {
                matches!(&o.action, Action::Activate { ability, .. } if ability.ends_with(":activate"))
            }).unwrap();
            let score = |tactical| activation_score(&view, SEAT, activation, false, tactical);
            if life == 9 {
                assert!(score(true).is_none());
                assert!(score(false).is_none());
            } else {
                let tactical = score(true).unwrap();
                assert_eq!(tactical.reason, "activate_gain_low_life");
                assert_eq!((tactical.base, tactical.benefit), (0, 30));
                assert_eq!((tactical.mana_penalty, tactical.objects_penalty), (1, 0));
                assert_eq!((tactical.source_penalty, tactical.total), (22, 7));
                let legacy = score(false).unwrap();
                assert_eq!((legacy.source_penalty, legacy.total), (0, 29));
            }
        }
    }
}
