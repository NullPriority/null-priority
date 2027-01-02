//! Only the active chooser's hand and revealed commander inform this estimate.
//! Printed mana value is a curve signal, not an assertion that a cast is legal.
#[allow(unused_imports)]
// ext_prelude replaced by ViewHost

use super::{Action, CardType, Catalog, ObjectRef, Observation, Operation, State, Viewer};
use crate::host::ViewHost;
use np_rules_state_data::artifacts::{AbilityKind, ActivationResult, CardLayout, ManaOutput};

#[derive(Clone, Debug, Default)]
pub struct OpeningPlan {
    pub lands: usize,
    pub early_development: bool,
    pub cheap_commander: bool,
    pub cheap_permanents: usize,
    pub deployable_creatures: usize,
    pub fast_mana: bool,
    pub one_drop: bool,
    pub duel: bool,
    pub skips_first_draw: bool,
    pub free_redraws: u32,
    pub bottom: Option<ObjectRef>,
}

pub fn estimate(
    host: &dyn ViewHost,
    catalog: &Catalog,
    state: &State,
    view: &Observation,
) -> Option<OpeningPlan> {
    if view.turn.step != np_rules_state_data::scheduler::Step::Opening {
        return None;
    }
    let d = view.decision.as_ref()?;
    if !d
        .offers
        .iter()
        .any(|o| o.action == Action::Mulligan || o.choices.iter().any(|s| s.id == "bottom"))
        || view.viewer != Viewer::Seat(d.actor)
        || view.players.len() < 2
    {
        return None;
    }
    let player = view.player(d.actor)?;
    if player.hand.len() != 7 {
        return None;
    }
    let seats = view.players.len();
    let mut plan = OpeningPlan {
        duel: seats == 2,
        skips_first_draw: host.starting_player(state) == d.actor
            && !host.effective_first_player_draws(state, seats),
        free_redraws: host.effective_free_mulligans(state, seats),
        ..OpeningPlan::default()
    };
    let mut spare = None;
    let mut slowest = None;
    for (card, in_hand) in player.hand.iter().map(|c| (c, true)).chain(
        player
            .command
            .iter()
            .filter(|c| !c.face_down)
            .map(|c| (c, false)),
    ) {
        if card.face_down || card.owner != d.actor {
            return None;
        }
        let def = catalog.card(card.definition.as_deref()?)?;
        if def.layout != CardLayout::Single || def.token {
            return None;
        }
        if card.card_types.contains(&CardType::Land) {
            if in_hand {
                plan.lands += 1;
                spare = Some(card.reference);
            }
            continue;
        }
        def.mana_cost?;
        let cost = host.printed_mana_value(def);
        let develops = card.card_types.iter().any(|t| {
            matches!(
                t,
                CardType::Creature
                    | CardType::Artifact
                    | CardType::Enchantment
                    | CardType::Planeswalker
            )
        }) || def.abilities.iter().any(|a| {
            matches!(
                a.instructions.as_slice(),
                [Operation::CreateToken {
                    recipient: None,
                    ..
                }]
            )
        });
        if in_hand {
            plan.cheap_permanents += usize::from(cost <= 2 && develops);
            plan.deployable_creatures += usize::from(
                cost <= 3
                    && (card.card_types.contains(&CardType::Creature)
                        || def.abilities.iter().any(|a| {
                            matches!(
                                a.instructions.as_slice(),
                                [Operation::CreateToken {
                                    recipient: None,
                                    ..
                                }]
                            )
                        })),
            );
            // Only an unconditional, color-independent mana-positive
            // artifact qualifies. No pricing based on future draws.
            if cost <= 1
                && card.card_types.contains(&CardType::Artifact)
                && !card.card_types.contains(&CardType::Creature)
                && def.mana_cost?.colored == [0; 6]
            {
                plan.fast_mana |= def.abilities.iter().any(|a| {
                    let AbilityKind::Activated { activation } = &a.kind else {
                        return false;
                    };
                    let ActivationResult::Mana(ManaOutput::FixedBundle(mana)) = &activation.result
                    else {
                        return false;
                    };
                    a.instructions.is_empty()
                        && a.costs.is_none()
                        && activation.requirements.is_empty()
                        && activation.spend_restriction.is_none()
                        && activation.cost.tap_source
                        && !activation.cost.sacrifice_source
                        && !activation.cost.exile_source
                        && !activation.cost.discard_source
                        && !activation.cost.costs_mana()
                        && !activation.cost.has_non_mana_payment()
                        && mana.iter().copied().fold(0u32, u32::saturating_add) > cost
                });
            }
        } else {
            plan.cheap_commander |= cost <= 2 && develops;
        }
        plan.one_drop |= cost <= 1 && develops;
        plan.early_development |= cost <= 2 && develops;
        if in_hand && slowest.is_none_or(|(price, _)| cost > price) {
            slowest = Some((cost, card.reference));
        }
    }
    plan.bottom = if plan.lands >= 4 {
        spare
    } else {
        slowest.map(|(_, id)| id)
    };
    Some(plan)
}
