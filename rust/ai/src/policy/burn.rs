//! Ranking for single-target fixed damage from information the acting seat sees.
//! Numbers express local opportunity cost relative to passing (0), deploying
//! a permanent (about 60) or playing a land (90). The command's actual outcome
//! still belongs to the damage, prevention and replacement rules.

use super::{
    Action, CardType, CardView, Keyword, Observation, Offer, SeatId, Target, combat_status,
};
use _np_rules_native::game::{artifacts::Operation, scheduler::Step};

/// Outer None delegates an unrelated effect to the existing policy. Inner
/// None is a deliberate refusal to spend a card or choose that target.
pub(super) fn offer_score(
    view: &Observation,
    seat: SeatId,
    offer: &Offer,
    slot_index: usize,
    target: Target,
) -> Option<Option<i32>> {
    let Action::Cast { source, .. } = offer.action else {
        return None;
    };
    let [
        Operation::Damage {
            target: index,
            amount,
        },
    ] = view.offer_effects(offer.id)?
    else {
        return None;
    };
    if usize::from(*index) != slot_index {
        return None;
    }
    let score = damage_score(view, seat, target, *amount);
    // Save the instant until we know what we drew and what opponents do.
    // Don't miss lethal or a response to a spell on the stack.
    if view.turn.active == seat
        && matches!(view.turn.step, Step::Upkeep | Step::Draw)
        && view.stack.is_empty()
        && score.is_some_and(|value| value < 100)
        && view
            .visible_card(source)
            .is_some_and(|card| card.card_types.contains(&CardType::Instant))
    {
        return Some(None);
    }
    Some(score)
}

/// Label the actual comparison, before paying the cost of the offer. The
/// disjoint score bands below distinguish defensive and response windows.
pub(super) fn reason(target: Target, score: i32) -> &'static str {
    match target {
        Target::Player { .. } if score == 200 => "damage_finish",
        Target::Player { .. } if score <= 25 => "damage_spare_mana",
        Target::Player { .. } => "damage_pressure",
        _ if score >= 102 => "damage_stop_attacker",
        _ if score >= 91 => "damage_respond_to_support",
        _ => "damage_removal",
    }
}

pub(super) fn damage_score(
    view: &Observation,
    seat: SeatId,
    target: Target,
    amount: u32,
) -> Option<i32> {
    if amount == 0 || view.player(seat)?.eliminated {
        return None;
    }
    // A second removal spell pointed at the same creature usually trades
    // two cards for one. Player damage, in contrast, is cumulative.
    if let Target::Player { seat: opponent } = target {
        let player = view.player(opponent)?;
        if opponent == seat || player.eliminated || player.life <= 0 {
            return None;
        }
        let life = u32::try_from(player.life).ok()?;
        if amount >= life {
            return Some(200);
        }
        let remaining = life - amount;
        let duel = view.players.iter().filter(|p| !p.eliminated).count() == 2;
        // Preserve early burn as removal. In a race, convert spare damage
        // into reach; compare opposing life totals even when both exceed 30.
        if remaining <= amount.max(3) {
            return Some((if duel { 68 } else { 48 }) - remaining.min(10) as i32);
        }
        let overflowing = view.turn.active == seat
            && matches!(view.turn.step, Step::PostcombatMain | Step::End)
            && view.player(seat)?.hand_count > 7;
        if duel && remaining <= 10 || overflowing {
            return Some(25 - remaining.min(20) as i32);
        }
        return None;
    }

    let Target::Object { object } = target else {
        return None;
    };
    let card = super::battlefield_card(view, object)?;
    let (phased_out, marked) = combat_status(card);
    if card.controller == seat
        || phased_out
        || !card.card_types.contains(&CardType::Creature)
        || card.keywords.contains(&Keyword::Indestructible)
        || view
            .stack
            .iter()
            .any(|entry| entry.controller == seat && entry.targets.contains(&target))
    {
        return None;
    }
    let toughness = u32::try_from(card.toughness?).ok()?;
    let needed = toughness.saturating_sub(marked);
    if needed == 0 || amount < needed {
        return None;
    }

    let target_attacks_us = view
        .attacks
        .iter()
        .any(|a| a.attacker == object && a.defender == seat && a.permanent.is_none());
    let being_equipped_or_pumped = view
        .stack
        .iter()
        .any(|s| s.controller == card.controller && s.targets.contains(&target));
    let threat = threat_value(card);
    if target_attacks_us
        && matches!(
            view.turn.step,
            Step::DeclareAttackers | Step::DeclareBlockers
        )
    {
        return Some(102 + threat);
    }
    if being_equipped_or_pumped {
        return Some(91 + threat / 4);
    }
    // Removing a blocker *after* declaration doesn't generally make the
    // attacker unblocked. Prefer to clear a path while that is possible.
    let before_blocks = view.turn.active == seat
        && matches!(
            view.turn.step,
            Step::PrecombatMain | Step::BeginningCombat | Step::DeclareAttackers
        );
    let possible_blocker =
        before_blocks && !card.tapped && !card.keywords.contains(&Keyword::Decayed);
    let incentive = if possible_blocker { 7 } else { 0 };
    if threat < 8 && !possible_blocker {
        return None;
    }
    Some(42 + threat + incentive)
}

/// Prefer visible, hard-to-intercept threats. This is a forecast before
/// actual damage replacement, not a change to the authorized amount.
pub(super) fn pressure(
    view: &Observation,
    seat: SeatId,
    offer: &Offer,
    target: Target,
) -> Option<(i32, &'static str)> {
    let [Operation::Damage { amount, .. }] = view.offer_effects(offer.id)? else {
        return None;
    };
    let bonus = view.damage_estimates().get(&offer.id).copied().unwrap_or(0);
    let estimated = amount.saturating_add(bonus);
    let me = view.player(seat)?;
    let base = damage_score(view, seat, target, estimated)?;
    if let Target::Player { .. } = target {
        if base == 200 {
            return Some((
                base,
                if bonus > 0 && damage_score(view, seat, target, *amount) != Some(200) {
                    "amplified_finish"
                } else {
                    "damage_finish"
                },
            ));
        }
    }
    let vulnerable = me.battlefield.iter().all(|b| {
        b.tapped
            || b.phased_out()
            || !b.card_types.contains(&CardType::Creature)
            || !(b.keywords.contains(&Keyword::Flying) || b.keywords.contains(&Keyword::Reach))
    });
    if let Target::Object { object } = target {
        let card = super::battlefield_card(view, object)?;
        let flying = card.keywords.contains(&Keyword::Flying);
        let urgent = flying && vulnerable && !card.keywords.contains(&Keyword::Defender);
        // A creature attacking us is worth removing even if a different
        // opponent has a dangerous threat for their following turn.
        if base >= 102 {
            return Some((base + if urgent { 25 } else { 0 }, "damage_stop_attacker"));
        }
        if urgent {
            let power = card.power.unwrap_or(0).clamp(0, 32);
            let double = card.keywords.contains(&Keyword::DoubleStrike);
            let hit = power * if double { 2 } else { 1 };
            if hit >= me.life && hit > 0 {
                return Some((126 + hit.min(22), "cover_lethal_flyer"));
            }
            if hit >= 2 && me.life <= 12 {
                return Some((96 + hit, "cover_air_pressure"));
            }
        }
        if bonus > 0 && damage_score(view, seat, target, *amount).is_none() {
            return Some((base + 6, "amplified_removal"));
        }
        if vulnerable
            && !flying
            && base < 68
            && view.stack.is_empty()
            && !view.attacks.iter().any(|a| a.attacker == object)
            && view.players.iter().any(|player| {
                player.seat != seat
                    && !player.eliminated
                    && player.battlefield.iter().any(|c| {
                        c.keywords.contains(&Keyword::Flying)
                            && c.power.unwrap_or(0) > 0
                            && !c.phased_out()
                    })
            })
        {
            return None;
        }
        if urgent && base < 91 {
            return Some((base + 16, "cover_flyer"));
        }
    }
    if view.turn.active == seat
        && matches!(view.turn.step, Step::Upkeep | Step::Draw)
        && view.stack.is_empty()
        && base < 100
    {
        return None;
    }
    Some((base, reason(target, base)))
}

/// Keep V8's resource discipline with the narrowest high-confidence
/// adjustments for current modifiers and a visible unanswered air attack.
pub(super) fn initiative(
    view: &Observation,
    seat: SeatId,
    offer: &Offer,
    target: Target,
) -> Option<(i32, &'static str)> {
    let [Operation::Damage { amount, .. }] = view.offer_effects(offer.id)? else {
        return None;
    };
    let adjusted =
        amount.saturating_add(view.damage_estimates().get(&offer.id).copied().unwrap_or(0));
    if let Some((points, label)) = pressure(view, seat, offer, target) {
        if matches!(
            label,
            "amplified_finish"
                | "damage_finish"
                | "damage_stop_attacker"
                | "cover_lethal_flyer"
                | "damage_respond_to_support"
        ) {
            return Some((points, label));
        }
    }
    let Action::Cast { source, .. } = offer.action else {
        return None;
    };
    let instant = view
        .visible_card(source)?
        .card_types
        .contains(&CardType::Instant);
    let own = view.turn.active == seat;
    if own
        && matches!(view.turn.step, Step::Upkeep | Step::Draw)
        && view.stack.is_empty()
        && instant
    {
        return None;
    }
    let value = damage_score(view, seat, target, adjusted)?;
    if let Target::Object { object } = target {
        let card = super::battlefield_card(view, object)?;
        if card.keywords.contains(&Keyword::Flying)
            && card.power.unwrap_or(0) >= 2
            && view.player(seat)?.battlefield.iter().all(|c| {
                c.tapped
                    || !c.card_types.contains(&CardType::Creature)
                    || !c
                        .keywords
                        .iter()
                        .any(|k| matches!(k, Keyword::Flying | Keyword::Reach))
            })
        {
            return Some((value + 10, "exposed_air_lane"));
        }
        if adjusted > *amount && damage_score(view, seat, target, *amount).is_none() {
            return Some((value, "amplified_removal"));
        }
    }
    Some((value, reason(target, value)))
}

fn threat_value(card: &CardView) -> i32 {
    let has = |keyword| i32::from(card.keywords.contains(&keyword));
    let power = card.power.unwrap_or(0).clamp(0, 12);
    let evasion = has(Keyword::Flying) + has(Keyword::Menace) + has(Keyword::Trample);
    let value = 5 * power
        + card.toughness.unwrap_or(0).clamp(0, 8)
        + 5 * evasion
        + 4 * has(Keyword::FirstStrike)
        + 7 * has(Keyword::Deathtouch)
        + 9 * has(Keyword::Lifelink)
        + 12 * has(Keyword::DoubleStrike)
        + 12 * has(Keyword::Infect);
    value.min(40)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::policy::{Policy, PolicyVersion};
    use crate::policy::test_support::{fixture_ability, fixture_catalog_v6, fixture_land_definition};
    use _np_rules_native::game::{
        Command, Game, Viewer,
        artifacts::{
            AbilityKind, ManaColor, ManaCost, TargetRequirement,
        },
        combat::AttackAssignment,
        state::{Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, Zone},
        wire::Selection,
    };
    use std::sync::Arc;

    const A: SeatId = SeatId(0);
    const B: SeatId = SeatId(1);
    const C: SeatId = SeatId(2);

    fn scenario(first_life: i32, with_threat: bool) -> Game {
        let land = fixture_land_definition("65000000-0000-4000-8000-000000000071", "Mountain");
        let bolt_id = "65000000-0000-4000-8000-000000000072";
        let creature_id = "65000000-0000-4000-8000-000000000073";
        let spell = |id: &str, name, ty, targets, operations| {
            let mut card = fixture_land_definition(id, name);
            card.basic = false;
            card.subtypes.clear();
            card.card_types = vec![ty];
            card.mana_cost = Some(ManaCost {
                generic: 1,
                colored: [0; 6],
            });
            card.colors = vec![ManaColor::Red];
            card.abilities = vec![fixture_ability(
                format!("{id}:spell"),
                AbilityKind::Spell,
                targets,
                operations,
            )];
            card
        };
        let bolt = spell(
            bolt_id,
            "Spark",
            CardType::Instant,
            vec![TargetRequirement::AnyTarget],
            vec![Operation::Damage {
                target: 0,
                amount: 3,
            }],
        );
        let mut threat = spell(creature_id, "Threat", CardType::Creature, vec![], vec![]);
        threat.subtypes = vec!["Dragon".into()];
        threat.power = Some(3);
        threat.toughness = Some(3);
        threat.keywords = vec![Keyword::Flying];
        let catalog = Arc::new(fixture_catalog_v6(vec![land.clone(), bolt, threat]).unwrap());
        let card = |id: &str, owner, zone| FixtureCard {
            definition: id.into(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        };
        let mut cards = vec![
            card(land.id.as_str(), A, Zone::Battlefield),
            card(bolt_id, A, Zone::Hand),
        ];
        if with_threat {
            cards.push(card(creature_id, C, Zone::Battlefield));
        }
        Game::from_checked_fixture(
            catalog,
            Fixture {
                game_id: "four-seat-damage".into(),
                first_player: A,
                seed: 104,
                config: GameConfig::default(),
                players: [40, first_life, 40, 40]
                    .into_iter()
                    .enumerate()
                    .map(|(i, life)| FixturePlayer {
                        label: format!("P{i}"),
                        life,
                    })
                    .collect(),
                cards,
            },
        )
        .unwrap()
    }

    fn play(game: &mut Game, version: &str) -> Option<Target> {
        let mut policy = Policy::with_version(A, 104, PolicyVersion::from_id(version).unwrap());
        policy.enable_decision_trace();
        let (command, _, issued) = game.submit_pilot_recorded(A, &mut policy).unwrap().unwrap();
        let trace = policy.take_decision_trace().unwrap();
        let chosen = &issued.offers[trace.chosen_index];
        assert_eq!(chosen.id, command.offer_id);
        if chosen.action == Action::Pass {
            return None;
        }
        assert!(matches!(chosen.action, Action::Cast { .. }));
        let choice = command
            .selection
            .choices
            .iter()
            .find(|c| c.slot == "target_0")
            .unwrap();
        let [_np_rules_native::game::wire::ChoiceValue::Target { target }] = choice.values.as_slice() else {
            panic!("expected one target")
        };
        Some(*target)
    }

    #[test]
    fn removes_a_threat_before_chipping_a_high_life_opponent() {
        // Same action context as a 40-life face target competing with a live flyer.
        assert_eq!(
            play(&mut scenario(40, true), "bounded-combat-v7"),
            Some(Target::Player { seat: B })
        );
        let mut game = scenario(40, true);
        let object = game
            .observe(Viewer::Seat(A))
            .unwrap()
            .player(C)
            .unwrap()
            .battlefield[0]
            .reference;
        assert_eq!(
            play(&mut game, "bounded-strategy-v8"),
            Some(Target::Object { object })
        );
        for _ in 0..4 {
            let seat = game.decision_owner().unwrap();
            let issued = game.observe(Viewer::Seat(seat)).unwrap().decision.unwrap();
            let pass = issued
                .offers
                .iter()
                .find(|offer| offer.action == Action::Pass)
                .unwrap();
            game.submit(&Command {
                pilot: seat,
                expected_revision: issued.revision,
                decision_id: issued.id,
                offer_id: pass.id,
                selection: Selection::default(),
            })
            .unwrap();
        }
        let view = game.observe(Viewer::Seat(A)).unwrap();
        assert_eq!(view.player(B).unwrap().life, 40);
        assert_eq!(view.player(C).unwrap().graveyard.len(), 1);
        assert!(view.player(C).unwrap().battlefield.is_empty());
    }

    #[test]
    fn preserves_a_finishing_shot_but_holds_early_damage_without_a_threat() {
        assert_eq!(
            play(&mut scenario(3, true), "bounded-strategy-v8"),
            Some(Target::Player { seat: B })
        );
        assert_eq!(play(&mut scenario(40, false), "bounded-strategy-v8"), None);
    }

    #[test]
    fn real_loss_positions_favor_removal_without_forgetting_a_finisher() {
        // Nominal damage and visible characteristics at a17:1010 and a45:1194.
        // Include a32:1058 as the inverse, with damage sufficient to finish.
        for (life, remaining, power, toughness, damage) in [(3, 25, 5, 4, 4), (1, 24, 3, 2, 2)] {
            let mut view = scenario(remaining, true).observe(Viewer::Seat(A)).unwrap();
            view.players[0].life = life;
            let card = &mut view.players[2].battlefield[0];
            card.power = Some(power);
            card.toughness = Some(toughness);
            if power == 5 {
                card.keywords.clear();
            }
            let object = Target::Object {
                object: card.reference,
            };
            let player = Target::Player { seat: B };
            let removal = damage_score(&view, A, object, damage).unwrap();
            assert_eq!(reason(object, removal), "damage_removal");
            assert_eq!(damage_score(&view, A, player, damage), None);
            view.players[1].life = 3;
            let finisher = damage_score(&view, A, player, 3).unwrap();
            assert_eq!(reason(player, finisher), "damage_finish");
            assert!(finisher > removal);
        }
    }

    #[test]
    fn current_toughness_and_actual_defender_matter() {
        let mut view = scenario(40, true).observe(Viewer::Seat(A)).unwrap();
        let attacker = view.player(C).unwrap().battlefield[0].reference;
        let target = Target::Object { object: attacker };
        assert_eq!(damage_score(&view, A, target, 2), None);
        assert_eq!(damage_score(&view, C, target, 3), None);
        assert_eq!(damage_score(&view, A, Target::Player { seat: A }, 99), None);
        view.turn.step = Step::DeclareAttackers;
        view.attacks.push(AttackAssignment {
            attacker,
            defender: B,
            permanent: None,
        });
        let third_party = damage_score(&view, A, target, 3).unwrap();
        view.attacks[0].defender = A;
        let blocking = damage_score(&view, A, target, 3).unwrap();
        assert!(blocking > third_party);
        assert_eq!(reason(target, blocking), "damage_stop_attacker");
        view.players[2].battlefield[0]
            .keywords
            .push(Keyword::Indestructible);
        assert_eq!(damage_score(&view, A, target, 99), None);
    }
}
