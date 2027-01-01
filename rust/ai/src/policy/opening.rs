//! V15 keeps V13 after the opening decisions. A multiplayer free redraw
//! can improve an unproductive seven. Spend one card only on an extreme hand.
use super::Assessment;
use _np_rules_native::game::view::OpeningPlan;

pub(super) fn assess(plan: &OpeningPlan, taken: u8) -> Assessment {
    if taken >= 2 {
        return Assessment::skip("redraw_limit");
    }
    let free = u32::from(taken) < plan.free_redraws;
    // In a duel, price the first missed draw separately. On the draw,
    // keep a one-land hand with a turn-one play if redrawing costs a card.
    // Do not pay a second card for curve quality alone.
    if plan.duel {
        return match plan.lands {
            0 => Assessment::fixed(110, "landless_hand"),
            _ if taken > 0 && !free => Assessment::skip("duel_preserve_cards"),
            1 if free || plan.skips_first_draw || !plan.one_drop => {
                Assessment::fixed(105, "duel_mana_shortfall")
            }
            6.. => Assessment::fixed(105, "duel_flood"),
            _ => Assessment::skip("duel_keep"),
        };
    }
    if taken > 0 && u32::from(taken) > plan.free_redraws && plan.lands > 0 {
        return Assessment::skip("preserve_cards");
    }
    match plan.lands {
        0 => Assessment::fixed(110, "landless_hand"),
        1 if free || !plan.early_development => Assessment::fixed(105, "one_land_opener"),
        6.. => Assessment::fixed(105, "flooded_opener"),
        2 | 5 if free && !plan.early_development => Assessment::fixed(103, "no_early_development"),
        _ => Assessment::skip("keep_curve"),
    }
}

/// A free seven in multiplayer can be spent on a hand with a plan
/// through turn three. Never change duel policy or spend an extra card.
pub(super) fn development(plan: &OpeningPlan, taken: u8) -> Option<Assessment> {
    if plan.duel || taken != 0 || plan.free_redraws == 0 || !(1..=5).contains(&plan.lands) {
        return None;
    }
    if plan.fast_mana && plan.lands >= 2 && (plan.deployable_creatures > 0 || plan.cheap_commander)
    {
        return Some(Assessment::skip("fast_mana_with_follow_up"));
    }
    if plan.lands == 5 {
        return Some(Assessment::fixed(104, "free_redraw_low_material"));
    }
    if plan.lands == 2 && !plan.cheap_commander && plan.cheap_permanents < 2 {
        return Some(Assessment::fixed(104, "free_redraw_thin_curve"));
    }
    if (3..=4).contains(&plan.lands)
        && !plan.cheap_commander
        && plan.cheap_permanents == 0
        && plan.deployable_creatures == 0
    {
        return Some(Assessment::fixed(104, "free_redraw_no_board"));
    }
    None
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn development_spends_only_a_free_multiplayer_redraw() {
        let mut plan = OpeningPlan {
            lands: 2,
            free_redraws: 1,
            cheap_permanents: 1,
            ..OpeningPlan::default()
        };
        assert_eq!(development(&plan, 0).unwrap().value, Some(104));
        assert!(development(&plan, 1).is_none());
        plan.duel = true;
        assert!(development(&plan, 0).is_none());
        plan.duel = false;
        plan.free_redraws = 0;
        assert!(development(&plan, 0).is_none());
        plan.free_redraws = 1;
        plan.cheap_commander = true;
        assert!(development(&plan, 0).is_none());
        plan.lands = 5;
        assert_eq!(development(&plan, 0).unwrap().value, Some(104));
        plan.fast_mana = true;
        assert!(development(&plan, 0).unwrap().value.is_none());
    }

    #[test]
    fn duel_short_on_mana_distinguishes_play_draw_and_custom_rules() {
        let mut plan = OpeningPlan {
            lands: 1,
            early_development: true,
            one_drop: true,
            duel: true,
            ..OpeningPlan::default()
        };
        let redraw = |p: &OpeningPlan| assess(p, 0).value.is_some_and(|v| v > 100);
        assert!(!redraw(&plan));
        plan.skips_first_draw = true;
        assert!(redraw(&plan));
        plan.skips_first_draw = false;
        plan.one_drop = false;
        assert!(redraw(&plan));
        plan.one_drop = true;
        plan.free_redraws = 1;
        assert!(redraw(&plan));
        plan.lands = 2;
        plan.one_drop = false;
        plan.early_development = false;
        assert!(!redraw(&plan));
        plan.duel = false;
        assert!(redraw(&plan));
        plan.free_redraws = 0;
        assert!(!redraw(&plan));
    }

    #[test]
    fn free_redraw_prices_the_curve_but_paid_redraw_requires_an_extreme() {
        for lands in 0..=7 {
            for early_development in [true, false] {
                let plan = OpeningPlan {
                    lands,
                    early_development,
                    free_redraws: 1,
                    ..OpeningPlan::default()
                };
                let redraw = |n| assess(&plan, n).value.is_some_and(|v| v > 100);
                assert_eq!(
                    redraw(0),
                    match lands {
                        2 | 5 => !early_development,
                        3 | 4 => false,
                        _ => true,
                    }
                );
                assert_eq!(
                    redraw(1),
                    lands == 0 || lands >= 6 || (lands == 1 && !early_development)
                );
                assert!(!redraw(2));
            }
        }
    }
}
