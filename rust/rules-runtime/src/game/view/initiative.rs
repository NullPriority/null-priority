//! Narrow initiative signals for offline pilots. Every source must be
//! visible to the actor. The rules engine still adjudicates all damage.
use super::{
    AbilityKind, Action, CardType, Catalog, CharacteristicRead, Error, MatchContext, Observation,
    OfferId, Operation, State, Viewer, active_source_abilities,
};
use crate::game::artifacts::{ActivationResult, CardLayout, RecipientRef, TriggerEvent};
use crate::game::layers::predicates::matches_with_state;
use std::collections::BTreeMap;

#[derive(Default, Clone, Debug)]
pub(crate) struct Initiative {
    pub accelerant: bool,
    pub immediate_mana: u32,
    pub payoff_ready: bool,
    pub amplifier: bool,
    pub recurring: bool,
    pub haste: bool,
    pub bodies: u32,
}

/// Printed values bound the actor's visible demand. Do not inspect a
/// library, an opponent's hand, a future land drop or the registered list.
pub(crate) fn mana_demand(catalog: &Catalog, obs: &Observation) -> Option<u32> {
    let d = obs.decision.as_ref()?;
    if obs.viewer != Viewer::Seat(d.actor)
        || !obs.stack.is_empty()
        || !d.offers.iter().any(|o| {
            matches!(o.action, Action::Activate { .. })
                && obs.offer_advice(o.id).is_some_and(|a| a.sacrifice_source)
                && matches!(obs.offer_effects(o.id), Some([Operation::Draw { .. }]))
        })
    {
        return None;
    }
    let me = obs.player(d.actor)?;
    Some(
        me.hand
            .iter()
            .chain(&me.command)
            .filter(|c| {
                !c.face_down && c.owner == d.actor && !c.card_types.contains(&CardType::Land)
            })
            .filter_map(|c| catalog.card(c.definition.as_deref()?))
            .filter(|def| def.layout == CardLayout::Single && def.mana_cost.is_some())
            .map(crate::game::layers::printed_mana_value)
            .max()
            .unwrap_or(0),
    )
}

pub(crate) fn populate(
    catalog: &Catalog,
    state: &State,
    obs: &mut Observation,
    adaptive: bool,
) -> Result<(), Error> {
    let Some(d) = &obs.decision else {
        return Ok(());
    };
    let seat = d.actor;
    if obs.viewer != Viewer::Seat(seat) {
        return Ok(());
    }
    if adaptive {
        if d.offers.iter().any(|o| o.action == Action::DeclareBlockers) {
            return blocking_damage(catalog, state, obs);
        }
        // Determine role from this player's own revealed commander and
        // public permanents, never from a registered deck or card name.
        let Some(player) = obs.player(seat) else {
            return Ok(());
        };
        obs.damage_plan = player
            .command
            .iter()
            .chain(&player.battlefield)
            .any(|card| {
                !card.phased_out
                    && !card.face_down
                    && card.controller == seat
                    && card
                        .definition
                        .as_deref()
                        .and_then(|id| catalog.card(id))
                        .is_some_and(|def| {
                            def.damage_rules()
                                .any(|rule| rule.closed_addition().is_some())
                        })
            })
            || !obs.damage_estimates.is_empty();
        if !obs.damage_plan {
            return Ok(());
        }
    }
    if d.offers
        .iter()
        .any(|o| o.action == Action::DeclareAttackers)
    {
        return before_attacks(catalog, state, obs, seat);
    }
    if !obs.stack.is_empty() || obs.turn.active != seat {
        return Ok(());
    }
    let mut hints = BTreeMap::<OfferId, Initiative>::new();
    for o in &d.offers {
        let Action::Cast { source, .. } = o.action else {
            continue;
        };
        let Some(card) = obs.visible_card(source) else {
            continue;
        };
        if card.face_down
            || card.controller != seat
            || !o.choices.iter().all(|s| s.min == 0 || s.id == "payment")
        {
            continue;
        }
        let Some(def) = card.definition.as_ref().and_then(|id| catalog.card(id)) else {
            continue;
        };
        if def.layout != CardLayout::Single || def.token || def.abilities.len() > 64 {
            continue;
        }
        let mut hint = Initiative::default();
        let Some(effects) = obs.offer_effects(o.id) else {
            continue;
        };
        if let [
            Operation::CreateToken {
                count,
                recipient: None,
                ..
            },
        ] = effects
        {
            hint.bodies = *count;
        } else if !effects.is_empty() {
            continue;
        }
        hint.haste = card.keywords.contains(&super::Keyword::Haste);
        for ability in &def.abilities {
            match &ability.kind {
                AbilityKind::Activated { activation }
                    if matches!(activation.result, ActivationResult::Mana(_))
                        && activation.cost.tap_source
                        && !activation.cost.sacrifice_source
                        && !activation.cost.costs_mana() =>
                {
                    hint.accelerant = true;
                    if let ActivationResult::Mana(crate::game::artifacts::ManaOutput::FixedBundle(
                        bundle,
                    )) = &activation.result
                        && !activation.cost.has_non_mana_payment()
                        && (!def.card_types.contains(&CardType::Creature) || hint.haste)
                    {
                        hint.immediate_mana = hint
                            .immediate_mana
                            .max(bundle.iter().copied().fold(0u32, u32::saturating_add));
                    }
                }
                AbilityKind::DamageRule { rule } if rule.closed_addition().is_some() => {
                    hint.amplifier = true
                }
                AbilityKind::Triggered {
                    event: TriggerEvent::SpellCast { .. } | TriggerEvent::Attacked { .. },
                } if matches!(
                    ability.instructions.as_slice(),
                    [Operation::Draw { .. }
                        | Operation::CreateToken { .. }
                        | Operation::DamageTo {
                            recipient: RecipientRef::DeclaredAttack,
                            ..
                        }]
                ) =>
                {
                    hint.recurring = true;
                    if let AbilityKind::Triggered { event } = &ability.kind {
                        hint.payoff_ready |= follow_up(catalog, state, obs, source, event)?;
                    }
                }
                _ => {}
            }
        }
        if hint.accelerant || hint.amplifier || hint.recurring || hint.haste || hint.bodies != 0 {
            hints.insert(o.id, hint);
        }
    }
    obs.initiative = hints;
    Ok(())
}

/// The potential payoff must be supported by disclosed cards. These are
/// sequencing hints, not a prediction of payment or guaranteed resolution.
fn follow_up(
    catalog: &Catalog,
    state: &State,
    obs: &Observation,
    source: super::ObjectRef,
    event: &TriggerEvent,
) -> Result<bool, Error> {
    use crate::game::artifacts::{ControllerRelation, ObjectPredicate};
    use crate::game::state::Zone;
    let Some(seat) = obs.decision.as_ref().map(|d| d.actor) else {
        return Ok(false);
    };
    let Some(actor) = obs.player(seat) else {
        return Ok(false);
    };
    Ok(match event {
        TriggerEvent::SpellCast { predicate } => {
            let known = ObjectPredicate {
                zones: vec![Zone::Stack],
                controller: ControllerRelation::ContextController,
                types_any: predicate.types_any.clone(),
                subtypes_any: predicate.subtypes_any.clone(),
                ..ObjectPredicate::default()
            };
            predicate == &known
                && actor
                    .hand
                    .iter()
                    .filter(|c| c.reference != source && !c.face_down)
                    .filter_map(|c| catalog.card(c.definition.as_ref()?))
                    .any(|def| {
                        def.layout == CardLayout::Single
                            && !def.card_types.contains(&CardType::Land)
                            && (predicate.types_any.is_empty()
                                || predicate
                                    .types_any
                                    .iter()
                                    .any(|t| def.card_types.contains(t)))
                            && (predicate.subtypes_any.is_empty()
                                || predicate.subtypes_any.iter().any(|t| {
                                    def.subtypes.iter().any(|s| s.eq_ignore_ascii_case(t))
                                }))
                    })
        }
        TriggerEvent::Attacked { predicate } => {
            if obs.turn.step != crate::game::scheduler::Step::PrecombatMain {
                return Ok(false);
            }
            let read = CharacteristicRead::new(state, catalog);
            for c in &actor.battlefield {
                if c.controller != seat
                    || c.tapped
                    || c.phased_out
                    || c.face_down
                    || !c.card_types.contains(&CardType::Creature)
                    || c.keywords.contains(&super::Keyword::Defender)
                    || !(c.controlled_since_turn_start
                        || c.keywords.contains(&super::Keyword::Haste))
                {
                    continue;
                }
                if let Some(facts) = read.current(c.reference)?
                    && let Ok(actual) = state.object(c.reference)
                    && matches_with_state(
                        state,
                        catalog,
                        actual,
                        &facts,
                        predicate,
                        MatchContext {
                            controller: seat,
                            source: Some(source),
                        },
                    )
                {
                    return Ok(true);
                }
            }
            false
        }
        _ => false,
    })
}

/// Only active public sources can increase the damage facing a blocker.
/// A positive fixed addition applies to *each* nonzero assignment.
fn blocking_damage(catalog: &Catalog, state: &State, obs: &mut Observation) -> Result<(), Error> {
    let read = CharacteristicRead::new(state, catalog);
    let mut estimates = BTreeMap::new();
    for p in &obs.players {
        if p.eliminated
            || !obs
                .attacks
                .iter()
                .any(|a| p.battlefield.iter().any(|c| c.reference == a.attacker))
        {
            continue;
        }
        let mut boosts = Vec::new();
        for body in &p.battlefield {
            if body.face_down || body.phased_out || body.controller != p.seat {
                continue;
            }
            let Some(active) = active_source_abilities(&read, body.reference)? else {
                continue;
            };
            for ability in active.programs {
                if let AbilityKind::DamageRule { rule } = &ability.kind
                    && let Some(bonus) = rule.closed_addition()
                {
                    boosts.push(bonus);
                    if boosts.len() > 16 {
                        return Ok(());
                    }
                }
            }
        }
        if boosts.is_empty() {
            continue;
        }
        for body in &p.battlefield {
            if body.face_down || body.phased_out || body.controller != p.seat {
                continue;
            }
            let bonus = boosts
                .iter()
                .filter(|(color, _)| body.colors.contains(color))
                .map(|(_, n)| i64::from(*n))
                .sum();
            estimates.insert(body.reference, (bonus, 0));
        }
    }
    obs.attack_estimates = estimates;
    Ok(())
}

fn before_attacks(
    catalog: &Catalog,
    state: &State,
    obs: &mut Observation,
    seat: super::SeatId,
) -> Result<(), Error> {
    let Some(me) = obs.player(seat) else {
        return Ok(());
    };
    if me.battlefield.len() > 128 {
        return Ok(());
    }
    let frame = CharacteristicRead::new(state, catalog);
    let mut bonuses = Vec::new();
    let mut on_attack = Vec::new();
    for permanent in me
        .battlefield
        .iter()
        .filter(|c| c.controller == seat && !c.face_down && !c.phased_out)
    {
        let Some(active) = active_source_abilities(&frame, permanent.reference)? else {
            continue;
        };
        for ability in active.programs {
            match &ability.kind {
                AbilityKind::DamageRule { rule } => {
                    if let Some(bonus) = rule.closed_addition() {
                        bonuses.push(bonus);
                    }
                }
                AbilityKind::Triggered {
                    event: TriggerEvent::Attacked { predicate },
                } if ability.targets.is_empty() => {
                    if let [
                        Operation::DamageTo {
                            amount,
                            recipient: RecipientRef::DeclaredAttack,
                        },
                    ] = ability.instructions.as_slice()
                    {
                        on_attack.push((permanent, predicate, *amount));
                    }
                }
                _ => {}
            }
            if bonuses.len() > 16 || on_attack.len() > 16 {
                return Ok(());
            }
        }
    }
    if bonuses.is_empty() && on_attack.is_empty() {
        return Ok(());
    }
    let extra = |c: &super::CardView| {
        bonuses
            .iter()
            .filter(|(color, _)| c.colors.contains(color))
            .map(|(_, amount)| i64::from(*amount))
            .sum::<i64>()
    };
    let mut estimates = BTreeMap::new();
    for body in me.battlefield.iter().filter(|card| {
        card.controller == seat
            && !card.phased_out
            && !card.face_down
            && card.card_types.contains(&CardType::Creature)
    }) {
        let mut direct = 0i64;
        if !on_attack.is_empty()
            && let Some(facts) = frame.current(body.reference)?
            && let Ok(actual) = state.object(body.reference)
        {
            for (source, condition, amount) in &on_attack {
                if matches_with_state(
                    state,
                    catalog,
                    actual,
                    &facts,
                    condition,
                    MatchContext {
                        controller: seat,
                        source: Some(source.reference),
                    },
                ) {
                    direct += i64::from(*amount) + extra(source);
                }
            }
        }
        estimates.insert(body.reference, (extra(body), direct));
    }
    obs.attack_estimates = estimates;
    Ok(())
}
