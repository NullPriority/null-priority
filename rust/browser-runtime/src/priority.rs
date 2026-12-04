use wasm_bindgen::prelude::*;

#[wasm_bindgen(js_name = selectedPriorityStop)]
pub fn selected_priority_stop(
    phase: String,
    step: String,
    first_strike: bool,
    damage_step: f64,
    selected: Vec<String>,
    next_is_mine: bool,
    has_attackers: bool,
    stop_ids: Vec<String>,
    stop_labels: Vec<String>,
) -> Option<String> {
    if stop_ids.len() != stop_labels.len() {
        return None;
    }
    let is_selected = |id: &str| selected.iter().any(|selected_id| selected_id == id);
    if selected.is_empty() {
        return Some(String::new());
    }
    if step == "end_step" && next_is_mine && is_selected("before_my_turn") {
        return Some("End step before your turn".into());
    }

    let current_step = if step == "combat_damage" && first_strike && damage_step == 1.0 {
        "first_strike_damage"
    } else {
        &step
    };
    let is_combat = phase == "combat";
    let all_combat = is_combat && is_selected("combat");
    let option = stop_ids
        .iter()
        .position(|id| id == current_step)
        .or_else(|| {
            if !is_combat {
                stop_ids.iter().position(|id| id == &phase)
            } else {
                None
            }
        });
    if let Some(index) = option {
        let id = &stop_ids[index];
        if (is_selected(id) || all_combat)
            && (id != "declare_attackers" || has_attackers || all_combat)
        {
            return Some(stop_labels[index].clone());
        }
    }
    Some(if all_combat {
        "Combat".into()
    } else {
        String::new()
    })
}

#[wasm_bindgen(js_name = turnYieldProgress)]
pub fn turn_yield_progress(
    scope_game: String,
    scope_seat: String,
    started_turn: f64,
    game: String,
    turn: f64,
    active_seat: String,
) -> String {
    if scope_game != game || turn < started_turn {
        "inactive"
    } else if turn > started_turn && active_seat == scope_seat {
        "returned"
    } else {
        "passing"
    }
    .into()
}

#[wasm_bindgen(js_name = priorityActivityHold)]
pub fn priority_activity_hold(
    old_stack: Vec<String>,
    new_stack: Vec<String>,
    old_graveyard: String,
    new_graveyard: String,
    old_graveyard_stack: Vec<String>,
    new_graveyard_stack: Vec<String>,
    hold_stack: bool,
    hold_graveyard: bool,
) -> String {
    if hold_graveyard
        && (new_graveyard != old_graveyard
            || new_graveyard_stack
                .iter()
                .any(|item| !old_graveyard_stack.contains(item)))
    {
        "Graveyard activity"
    } else if hold_stack && new_stack.iter().any(|item| !old_stack.contains(item)) {
        "New object on the stack"
    } else {
        ""
    }
    .into()
}
