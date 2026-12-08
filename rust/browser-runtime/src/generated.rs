#![allow(unused_parens, dead_code, non_snake_case)]
use wasm_bindgen::prelude::*;

fn ascii_lower(value: String) -> Option<String> {
    value.is_ascii().then(|| value.to_ascii_lowercase())
}
fn ascii_upper(value: String) -> Option<String> {
    value.is_ascii().then(|| value.to_ascii_uppercase())
}
fn js_whitespace(point: char) -> bool {
    matches!(point, '\u{9}'..='\u{d}' | ' ' | '\u{a0}' | '\u{1680}'
        | '\u{2000}'..='\u{200a}' | '\u{2028}' | '\u{2029}' | '\u{202f}'
        | '\u{205f}' | '\u{3000}' | '\u{feff}')
}
fn js_array_item<T: Clone>(values: &[T], index: f64) -> Option<T> {
    if index >= 0.0 && index.fract() == 0.0 { values.get(index as usize).cloned() } else { None }
}
fn js_slice<T: Clone>(values: Vec<T>, start: f64, end: Option<f64>) -> Vec<T> {
    let len = values.len();
    let position = |value: f64| {
        if value < 0.0 { (len as f64 + value.trunc()) as usize } else { (value as usize).min(len) }
    };
    let start = position(start);
    let end = end.map_or(len, position).max(start);
    values[start..end].to_vec()
}

pub fn browser_be3e26149c3594ebef(js_status: String) -> Option<String> {
    if (js_status.clone() == String::from("active")) {
        return Some(String::from("Playing"));
    }
    if (js_status.clone() == String::from("paused")) {
        return Some(String::from("Paused"));
    }
    if (js_status.clone() == String::from("waiting")) {
        return Some(String::from("Delayed view warming"));
    }
    if (js_status.clone() == String::from("complete")) {
        return Some(String::from("Complete"));
    }
    return Some(String::from("Ended"));
}
pub fn browser_a7c82c42af97ec9cb2(js_profile: String) -> Option<String> {
    if (js_profile.clone() == String::from("commander_duel")) {
        return Some(String::from("Commander duel"));
    }
    if (js_profile.clone() == String::from("commander_multiplayer")) {
        return Some(String::from("Commander table"));
    }
    return Some(String::from("Commander"));
}
pub fn browser_01c2008a8f81a55c1e(js_block: String) -> Option<String> {
    return Some((if (js_block.clone() == String::from("game_rules_build_required")) { String::from("Original rules build required") } else { String::from("Saved game unavailable") }));
}
pub fn browser_92e2cd4b9200354309(js_captured: Vec<String>, js_current: Vec<String>) -> Option<bool> {
    let js_offset = (((js_captured).len() as f64) - ((js_current).len() as f64));
    return Some(((js_offset >= 0_f64) && { let mut matched = true; for (index, js_item) in js_current.iter().cloned().enumerate() {
        let js_index = index as f64; if !((js_array_item(&(js_captured), (js_offset + js_index))? == js_item.clone())) { matched = false; break; } } matched }));
}
pub fn browser_59d54446dd9c0a187a(js_seats: Vec<String>, js_ownSeat: String) -> Option<Vec<String>> {
    let js_ordered = { let mut array = { let mut array = Vec::new(); array.extend(js_seats.clone()); array };
      array.sort_by(|left, right| left.encode_utf16().cmp(right.encode_utf16())); array };
    let js_own = { let array = &js_ordered; let needle = js_ownSeat.clone();
        array.iter().position(|item| item == &needle).map_or(-1.0, |index| index as f64) };
    return Some((if (js_own < 0_f64) { js_ordered.clone() } else { { let mut array = Vec::new(); array.extend(js_slice(js_ordered.clone(), (js_own + 1_f64), None)); array.extend(js_slice(js_ordered.clone(), 0_f64, Some((js_own + 1_f64)))); array } }));
}
pub fn browser_b2b2b142db03551222(js_kind: String) -> Option<bool> {
    return Some({ let array = { let mut array = Vec::new(); array.push(String::from("mulligan.bottom")); array.push(String::from("cleanup.discard")); array.push(String::from("state.legend")); array.push(String::from("trigger.order")); array.push(String::from("combat.damage")); array }; let needle = js_kind.clone();
      array.iter().any(|item| item == &needle) });
}
pub fn browser_d5b89aa8a050135945(js_guestId: String) -> Option<String> {
    return Some((String::from("quorune:table-settings-draft:") + &(js_guestId.clone())));
}
#[wasm_bindgen(js_name = statusLabel)]
pub fn export_browser_be3e26149c3594ebef(js_status: String) -> Option<String> {
    browser_be3e26149c3594ebef(js_status)
}
#[wasm_bindgen(js_name = roomFormat)]
pub fn export_browser_a7c82c42af97ec9cb2(js_profile: String) -> Option<String> {
    browser_a7c82c42af97ec9cb2(js_profile)
}
#[wasm_bindgen(js_name = gameOpenBlockLabel)]
pub fn export_browser_01c2008a8f81a55c1e(js_block: String) -> Option<String> {
    browser_01c2008a8f81a55c1e(js_block)
}
#[wasm_bindgen(js_name = remainsOfCapturedStack)]
pub fn export_browser_92e2cd4b9200354309(js_captured: Vec<String>, js_current: Vec<String>) -> Option<bool> {
    browser_92e2cd4b9200354309(js_captured, js_current)
}
#[wasm_bindgen(js_name = orderedTableSeats)]
pub fn export_browser_59d54446dd9c0a187a(js_seats: Vec<String>, js_ownSeat: String) -> Option<Vec<String>> {
    browser_59d54446dd9c0a187a(js_seats, js_ownSeat)
}
#[wasm_bindgen(js_name = isMandatorySelection)]
pub fn export_browser_b2b2b142db03551222(js_kind: String) -> Option<bool> {
    browser_b2b2b142db03551222(js_kind)
}
#[wasm_bindgen(js_name = draftKey)]
pub fn export_browser_d5b89aa8a050135945(js_guestId: String) -> Option<String> {
    browser_d5b89aa8a050135945(js_guestId)
}
